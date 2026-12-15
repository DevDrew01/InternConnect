"""Resume bullets drafted from approved accomplishment reports, decided by the coordinator, then locked.

The AI service drafts them (rule-based, from the report's own words). Drafting runs after a report is approved
and again whenever the coordinator opens the task, so a report approved while the AI service was down is not lost.
A bullet reaches the intern's resume only when the coordinator approves it; a decided bullet cannot change
(a correction withdraws it and may add a new bullet instead, resume_corrections.py).
Risky wording is marked (resume_warnings.py): some of it must be removed, some needs one tick and some a short reason. What was
warned about, ticked and explained is stored with the approval and sealed (resume_seals.py).
Sentences the AI service left out are kept with the reason; the coordinator may turn one into a pending bullet.
"""
import json
import logging
import os
from typing import Annotated
from http.client import HTTPException as ProtocolError
from urllib.request import Request, urlopen
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
import mysql.connector
from db import database
from coordinator_auth import coordinator
from audit import record_report
from resume_seals import FINE, check, seal
from resume_warnings import clean, find, needs_tick, plain, same_words
from localtime import local_date

router = APIRouter()
log = logging.getLogger(__name__)

AI_URL = os.getenv('IC_AI_URL', 'http://127.0.0.1:8000').rstrip('/')
AI_TIMEOUT_SECONDS = 5   # shorter than the pages wait for an answer
# Optional grammar pass by the local model (ai-service/resume_model.py). About 10 s a line on the development PC, so it
# only runs in the background after a report is approved. Set IC_RESUME_MODEL=1 for both services.
MODEL_ON = os.getenv('IC_RESUME_MODEL', '').strip() == '1'
MODEL_TIMEOUT_SECONDS = 300
_writing = set()   # reports being worded now, so a page load does not save the rule lines first
MAX_BULLETS = 8
MAX_CHARS = 500
MAX_SKIPPED = 301   # every sentence the AI service reads from one report, and one line saying the rest was not read
MAX_REPORTS_PER_REQUEST = 25   # drafting is quick, but one request should not run without limit


def ask_ai(path, body, timeout=AI_TIMEOUT_SECONDS):
    request = Request(AI_URL + path, json.dumps(body).encode(), {'Content-Type': 'application/json'})
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read())


def request_drafts(report):
    return ask_ai('/api/resume/draft', {'report': report})


def new_skills(text, report):
    """Skills an edit names that its report does not. None when the AI service cannot say."""
    try:
        answer = ask_ai('/api/resume/new-skills', {'text': text, 'report': report})
        skills = answer['skills']
        if answer['skills_available'] is not True or not isinstance(skills, list) or not all(isinstance(skill, str) for skill in skills):
            raise ValueError('Unexpected skills answer.')
        return skills
    except (OSError, ProtocolError, ValueError, KeyError, TypeError):
        log.warning('The skills of an edited bullet could not be checked.', exc_info=True)
        return None


def checked_drafts(result):
    """(method, [(source, bullet, skills)], [(source, reason, skills)]) from the AI service's answer. Raises ValueError on anything odd."""
    method, items, left_out = result['method'], result['bullets'], result.get('skipped', [])
    if not isinstance(method, str) or not isinstance(items, list) or len(items) > MAX_BULLETS or not isinstance(left_out, list) \
            or len(left_out) > MAX_SKIPPED:
        raise ValueError('Unexpected drafting answer.')
    drafts = []
    for item in items:
        source, bullet, skills = item['source'], item['bullet'], item['skills']
        if not (isinstance(source, str) and isinstance(bullet, str) and bullet.strip() and len(bullet) <= MAX_CHARS
                and isinstance(skills, list) and all(isinstance(skill, str) for skill in skills)):
            raise ValueError('Unexpected drafted bullet.')
        drafts.append((source[:2000], bullet.strip(), skills[:50]))
    skipped = []
    for item in left_out:
        source, reason, skills = item['source'], item['reason'], item['skills']
        if not (isinstance(source, str) and source.strip() and isinstance(reason, str) and isinstance(skills, list)
                and all(isinstance(skill, str) for skill in skills)):
            raise ValueError('Unexpected left-out sentence.')
        skipped.append((source[:2000], reason[:30], skills[:50]))
    return method[:30], drafts, skipped


def reworded(method, drafts):
    """(method, drafts) with the model's grammar fixes where they keep the same words. Unchanged when it cannot help."""
    if not drafts:
        return method, drafts
    try:
        answer = ask_ai('/api/resume/reword', {'sentences': [source for source, _, _ in drafts]}, MODEL_TIMEOUT_SECONDS)
        lines, model = answer['lines'], answer['model']
        if not (isinstance(lines, list) and len(lines) == len(drafts) and all(isinstance(line, str) for line in lines) and isinstance(model, str)):
            raise ValueError('Unexpected rewording answer.')
    except (OSError, ProtocolError, ValueError, KeyError, TypeError):
        log.warning('The resume model did not answer; the rule-drafted lines are kept.', exc_info=True)
        return method, drafts
    result, changed = [], False
    for (source, bullet, skills), line in zip(drafts, lines):
        line = clean(line).rstrip(' .') + '.'
        if line != bullet and len(line) <= MAX_CHARS and same_words(bullet, line):
            bullet, changed = line, True
        result.append((source, bullet, skills))
    return (f'{method}+{model}'[:30] if changed else method), result


def draft_after_approval(task_id, student_id):
    """The background step after a report is approved."""
    if not MODEL_ON:
        return generate(task_id, student_id)
    _writing.add((task_id, student_id))
    try:
        return generate(task_id, student_id, model=True)
    finally:
        _writing.discard((task_id, student_id))


def generate(task_id, student_id, model=False):
    """Draft the bullets of one approved report, once. True when its drafts are saved, now or earlier."""
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT r.raw,r.version,d.report_version AS drafted FROM narrative_reports r '
                       'LEFT JOIN resume_drafts d ON d.task_id=r.task_id AND d.student_id=r.student_id AND d.report_version=r.version '
                       "WHERE r.task_id=%s AND r.student_id=%s AND r.status='Verified'", (task_id, student_id))
        report = cursor.fetchone()
    if not report:
        return False
    if report['drafted'] is not None:
        return True
    try:
        method, drafts, skipped = checked_drafts(request_drafts(report['raw']))   # no database connection is held meanwhile
    except (OSError, ProtocolError, ValueError, KeyError, TypeError):
        log.warning('Resume drafting is unavailable for task %s; it will be retried.', task_id, exc_info=True)
        return False
    if model:
        method, drafts = reworded(method, drafts)
    try:
        with database() as connection:
            cursor = connection.cursor()
            cursor.execute('INSERT INTO resume_drafts (task_id,student_id,report_version,method,bullet_count,created_at) '
                           'VALUES (%s,%s,%s,%s,%s,UTC_TIMESTAMP())', (task_id, student_id, report['version'], method, len(drafts)))
            for position, (source, bullet, skills) in enumerate(drafts):
                cursor.execute('INSERT INTO resume_bullets (task_id,student_id,report_version,position,source_text,draft,final_text,skills,status,created_at) '
                               "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'Pending',UTC_TIMESTAMP())",
                               (task_id, student_id, report['version'], position, source, bullet, bullet, json.dumps(skills)))
            for position, (source, reason, skills) in enumerate(skipped):
                cursor.execute('INSERT INTO resume_skipped (task_id,student_id,report_version,position,source_text,reason,skills,created_at) '
                               'VALUES (%s,%s,%s,%s,%s,%s,%s,UTC_TIMESTAMP())',
                               (task_id, student_id, report['version'], position, source, reason, json.dumps(skills)))
    except mysql.connector.IntegrityError as error:
        if error.errno != 1062:   # 1062: another request saved the same drafts first
            raise
    return True


def approved_bullets(cursor, student_ids):
    """Approved bullets of these students whose seal still matches, in report order. Needs a dictionary cursor."""
    intact = [item['row'] for item in check(cursor, student_ids) if item['state'] == 'intact']
    intact.sort(key=lambda row: (row['task_id'], row['report_version'], row['position']))
    return [dict(id=row['id'], taskId=row['task_id'], studentId=row['student_id'], text=row['final_text'], skills=skill_list(row.get('skills')))
            for row in intact]


def skill_list(value):
    """The O*NET skills stored with a bullet (JSON text or an already decoded list)."""
    if isinstance(value, (str, bytes, bytearray)):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    return [str(skill) for skill in value if str(skill).strip()] if isinstance(value, list) else []


def close_requests(cursor, column, target_id, coordinator_id, answer):
    """Mark the intern's open correction request about this bullet or sentence as done. Returns its id or None."""
    cursor.execute(f"SELECT id FROM resume_correction_requests WHERE {column}=%s AND status='Open' FOR UPDATE", (target_id,))
    row = cursor.fetchone()
    if not row:
        return None
    cursor.execute("UPDATE resume_correction_requests SET status='Done',open_key=NULL,answer=%s,decided_by=%s,decided_at=UTC_TIMESTAMP() WHERE id=%s",
                   (answer[:300], coordinator_id, row['id']))
    return row['id']


def day(value):
    return local_date(value).isoformat() if value else None


REPORT = 'LEFT JOIN narrative_reports r ON r.task_id=b.task_id AND r.student_id=b.student_id AND r.version=b.report_version LEFT JOIN resume_bullet_checks c ON c.bullet_id=b.id '
OWNED = ('FROM narrative_reports r JOIN student_accounts s ON s.id=r.student_id '
         'JOIN coordinator_batches o ON o.class_code=s.class_code ')


@router.get('/api/coordinator/resume-bullets')
def task_bullets(task_id: str = Query(min_length=1, max_length=64), account=Depends(coordinator)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT r.student_id ' + OWNED +
                       'LEFT JOIN resume_drafts d ON d.task_id=r.task_id AND d.student_id=r.student_id AND d.report_version=r.version '
                       "WHERE r.task_id=%s AND o.coordinator_id=%s AND r.status='Verified' AND d.task_id IS NULL ORDER BY r.reviewed_at",
                       (task_id, account['id']))
        missing = [row['student_id'] for row in cursor.fetchall()]
    waiting = len(missing)
    writing = [student_id for student_id in missing if (task_id, student_id) in _writing]
    for student_id in [each for each in missing if each not in writing][:MAX_REPORTS_PER_REQUEST]:
        if not generate(task_id, student_id):
            break   # the AI service is not answering; do not make the coordinator wait for every report
        waiting -= 1
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT s.email ' + OWNED +
                       'JOIN resume_drafts d ON d.task_id=r.task_id AND d.student_id=r.student_id AND d.report_version=r.version '
                       'WHERE r.task_id=%s AND o.coordinator_id=%s', (task_id, account['id']))
        drafted = [row['email'] for row in cursor.fetchall()]
        being_written = []
        if writing:
            cursor.execute('SELECT email FROM student_accounts WHERE id IN (' + ','.join(['%s'] * len(writing)) + ')', tuple(writing))
            being_written = [row['email'] for row in cursor.fetchall()]
        cursor.execute('SELECT b.*,s.email,r.raw,c.reason AS edit_reason FROM resume_bullets b JOIN student_accounts s ON s.id=b.student_id '
                       'JOIN coordinator_batches o ON o.class_code=s.class_code ' + REPORT +
                                              'WHERE b.task_id=%s AND o.coordinator_id=%s ORDER BY b.student_id,b.report_version,b.position',
                       (task_id, account['id']))
        rows = cursor.fetchall()
        seals = {item['bulletId']: item['state'] for item in check(cursor, sorted({row['student_id'] for row in rows}))}
        corrections = {}
        if rows:
            cursor.execute('SELECT bullet_id,action,new_bullet_id,reason,decided_at FROM resume_bullet_corrections WHERE bullet_id IN ('
                           + ','.join(['%s'] * len(rows)) + ')', tuple(row['id'] for row in rows))
            corrections = {row['bullet_id']: dict(action=row['action'], newBulletId=row['new_bullet_id'], reason=row['reason'], on=day(row['decided_at']))
                           for row in cursor.fetchall()}
        cursor.execute("SELECT q.id,q.bullet_id,q.skipped_id,q.message,q.created_at FROM resume_correction_requests q JOIN student_accounts s ON s.id=q.student_id "
                       "JOIN coordinator_batches o ON o.class_code=s.class_code WHERE q.task_id=%s AND o.coordinator_id=%s AND q.status='Open'",
                       (task_id, account['id']))
        requests = {(row['bullet_id'], row['skipped_id']): dict(id=row['id'], message=row['message'], on=day(row['created_at'])) for row in cursor.fetchall()}
        bullets = [dict(id=row['id'], seal=seals.get(row['id']), email=row['email'], source=row['source_text'], draft=row['draft'], text=row['final_text'],
                        skills=json.loads(row['skills']) if isinstance(row['skills'], str) else row['skills'],
                        warnings=find(clean(row['final_text']), row['raw'] or row['source_text']) if row['status'] == 'Pending' else [],
                        status=row['status'], accuracy=row['accuracy'], clarity=row['clarity'],
                        professionalism=row['professionalism'], editReason=row['edit_reason'] or '',
                        unsupported=None if row['unsupported'] is None else bool(row['unsupported']),
                        correction=corrections.get(row['id']), request=requests.get((row['id'], None)))
                   for row in rows]
        cursor.execute('SELECT k.id,k.source_text,k.reason,s.email FROM resume_skipped k JOIN student_accounts s ON s.id=k.student_id '
                       'JOIN coordinator_batches o ON o.class_code=s.class_code '
                       'WHERE k.task_id=%s AND o.coordinator_id=%s AND k.bullet_id IS NULL ORDER BY k.student_id,k.report_version,k.position',
                       (task_id, account['id']))
        skipped = [dict(id=row['id'], email=row['email'], source=row['source_text'], reason=row['reason'],
                        usable=usable(row), request=requests.get((None, row['id']))) for row in cursor.fetchall()]
    return {'bullets': bullets, 'skipped': skipped, 'drafted': drafted, 'waiting': waiting, 'writing': being_written}


def usable(row):
    """A left-out sentence the coordinator may turn into a bullet: a real sentence that fits in one."""
    return row['reason'] != 'too many' and len(' '.join(row['source_text'].split())) <= MAX_CHARS


@router.post('/api/coordinator/resume-skipped/{skipped_id}/bullet', status_code=201)
def use_skipped(skipped_id: int, account=Depends(coordinator)):
    """Turn one left-out sentence into a pending bullet that starts as the exact sentence. It still needs a decision."""
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT k.* FROM resume_skipped k JOIN student_accounts s ON s.id=k.student_id '
                       'JOIN coordinator_batches o ON o.class_code=s.class_code WHERE k.id=%s AND o.coordinator_id=%s FOR UPDATE',
                       (skipped_id, account['id']))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(404, 'Sentence not found.')
        if row['bullet_id'] is not None:
            raise HTTPException(409, 'This sentence is already a bullet.')
        if not usable(row):
            raise HTTPException(400, 'This sentence is too long for one bullet.')
        key = (row['task_id'], row['student_id'], row['report_version'])
        # Locking the draft record gives two requests for the same report different positions.
        cursor.execute('SELECT task_id FROM resume_drafts WHERE task_id=%s AND student_id=%s AND report_version=%s FOR UPDATE', key)
        cursor.fetchone()
        cursor.execute('SELECT COALESCE(MAX(position),-1)+1 AS next FROM resume_bullets WHERE task_id=%s AND student_id=%s AND report_version=%s', key)
        position = cursor.fetchone()['next']
        text = ' '.join(row['source_text'].split())
        skills = row['skills'] if isinstance(row['skills'], str) else json.dumps(row['skills'])
        cursor.execute('INSERT INTO resume_bullets (task_id,student_id,report_version,position,source_text,draft,final_text,skills,status,created_at) '
                       "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'Pending',UTC_TIMESTAMP())", key + (position, row['source_text'], text, text, skills))
        bullet_id = cursor.lastrowid
        cursor.execute('UPDATE resume_skipped SET bullet_id=%s WHERE id=%s', (bullet_id, skipped_id))
        close_requests(cursor, 'skipped_id', skipped_id, account['id'], 'The sentence was added as a bullet for your coordinator to decide.')
        record_report(cursor, row['task_id'], 'coordinator', account['id'], row['student_id'],
                      f'Left-out report sentence used as resume bullet #{bullet_id}')
    return {'ok': True, 'bulletId': bullet_id}


@router.get('/api/coordinator/resume-integrity')
def integrity(account=Depends(coordinator)):
    """Verify every sealed or approved bullet of the coordinator's own classes."""
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT s.id,s.email FROM student_accounts s JOIN coordinator_batches o ON o.class_code=s.class_code '
                       'WHERE o.coordinator_id=%s', (account['id'],))
        emails = {row['id']: row['email'] for row in cursor.fetchall()}
        results = check(cursor, sorted(emails))
    problems = [dict(bulletId=item['bulletId'], email=emails.get(item['studentId'], ''), taskId=item['taskId'], problem=item['state'])
                for item in results if item['state'] not in FINE]
    return {'checked': len(results), 'problems': problems}


class BulletDecision(BaseModel):
    status: str = Field(pattern=r'^(Approved|Rejected)$')
    text: str | None = Field(default=None, max_length=MAX_CHARS)
    accuracy: int | None = Field(default=None, ge=1, le=5)
    clarity: int | None = Field(default=None, ge=1, le=5)
    professionalism: int | None = Field(default=None, ge=1, le=5)
    unsupported: bool = False   # the draft claimed something its report does not say
    checked: list[Annotated[str, Field(max_length=600)]] = Field(default=[], max_length=100)   # the warnings the coordinator ticked, by key
    reason: str = Field(default='', max_length=300)   # why an edit is right

    @model_validator(mode='after')
    def approved_text_is_not_empty(self):
        if self.status == 'Approved' and self.text is not None and not self.text.strip():
            raise ValueError('An approved bullet needs text.')
        return self


# The kinds of warning, as the coordinator and the audit trail read them.
NAMES = {'phone': 'phone number', 'email': 'email address', 'id': 'ID number', 'number': 'number not in the report',
         'claim': 'claim not in the report', 'skill': 'skill not in the report', 'new word': 'new word', 'removed': 'limiting word taken out',
         'left out': 'left-out sentence edited', 'leadership': 'leadership word', 'result': 'results word', 'name': 'likely name', 'run-on': 'long sentence'}


def report_text(cursor, bullet):
    """The report a bullet came from, or only its source sentence when that version is no longer stored."""
    cursor.execute('SELECT raw FROM narrative_reports WHERE task_id=%s AND student_id=%s AND version=%s',
                   (bullet['task_id'], bullet['student_id'], bullet['report_version']))
    row = cursor.fetchone()
    return row['raw'] if row else bullet['source_text']


MIN_REASON = 10
SELECT_BULLET = ('SELECT b.id,b.task_id,b.student_id,b.report_version,b.source_text,b.draft,b.status FROM resume_bullets b '
                 'JOIN student_accounts s ON s.id=b.student_id JOIN coordinator_batches o ON o.class_code=s.class_code '
                 'WHERE b.id=%s AND o.coordinator_id=%s')


def load(bullet_id, coordinator_id):
    """(bullet, its report, whether it comes from a left-out sentence), for the coordinator's own classes."""
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(SELECT_BULLET, (bullet_id, coordinator_id))
        bullet = cursor.fetchone()
        if not bullet:
            raise HTTPException(404, 'Resume bullet not found.')
        report = report_text(cursor, bullet)
        cursor.execute('SELECT id FROM resume_skipped WHERE bullet_id=%s', (first_bullet(cursor, bullet_id),))
        return bullet, report, cursor.fetchone() is not None


def first_bullet(cursor, bullet_id):
    """The bullet a replacement or a reopened copy started from, so a copy of a left-out sentence is still treated as one."""
    for _ in range(100):
        cursor.execute('SELECT bullet_id FROM resume_bullet_corrections WHERE new_bullet_id=%s', (bullet_id,))
        row = cursor.fetchone()
        if not row:
            break
        bullet_id = row['bullet_id']
    return bullet_id


def edit_warnings(text, bullet, report, left_out):
    """(warnings, whether the skills could be checked). Asks the AI service only about a real edit; holds no connection."""
    skills = new_skills(text, report) if text and plain(text) != plain(bullet['draft']) else []
    return find(text, report, bullet['draft'], skills or (), left_out), skills is not None


class BulletText(BaseModel):
    text: str = Field(max_length=MAX_CHARS)


@router.post('/api/coordinator/resume-bullets/{bullet_id}/check')
def check_bullet(bullet_id: int, body: BulletText, account=Depends(coordinator)):
    """The warnings an edited bullet would have. Saves nothing."""
    bullet, report, left_out = load(bullet_id, account['id'])
    text = clean(body.text)
    warnings, skills_checked = edit_warnings(text, bullet, report, left_out)
    return {'text': text, 'warnings': warnings, 'skillsChecked': skills_checked}


def approve(body, bullet, report, left_out):
    """(text to approve, its warnings), or a refusal."""
    text = bullet['draft']
    if body.text is not None:
        text = clean(body.text)
        if not text:
            raise HTTPException(400, 'An approved bullet needs text.')
    if body.unsupported and plain(text) == plain(bullet['draft']):
        raise HTTPException(400, 'Edit the bullet to remove the unsupported claim, or reject it.')
    warnings, skills_checked = edit_warnings(clean(text), bullet, report, left_out)
    if not skills_checked:
        raise HTTPException(503, 'The AI service is not available, so the skills in this edit cannot be checked. Try again later, or approve the draft without changes.')
    blocked = sorted({NAMES[item['kind']] for item in warnings if item['blocks']})
    if blocked:
        raise HTTPException(400, 'Remove this before approving: ' + ', '.join(blocked) + '.')
    if any(needs_tick(item) and item['key'] not in body.checked for item in warnings):
        raise HTTPException(400, 'Compare the highlighted words with the report, tick the box, then approve.')
    if (body.unsupported or any(item['needsReason'] for item in warnings)) and len(clean(body.reason)) < MIN_REASON:
        raise HTTPException(400, f'Write a short reason for the edit, at least {MIN_REASON} characters.')
    return text, warnings


@router.put('/api/coordinator/resume-bullets/{bullet_id}')
def decide_bullet(bullet_id: int, body: BulletDecision, account=Depends(coordinator)):
    bullet, report, left_out = load(bullet_id, account['id'])
    locked = HTTPException(409, 'This bullet was already decided and is locked.')
    if bullet['status'] != 'Pending':
        raise locked
    text, warnings = approve(body, bullet, report, left_out) if body.status == 'Approved' else (bullet['draft'], [])
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(SELECT_BULLET + ' FOR UPDATE', (bullet_id, account['id']))
        current = cursor.fetchone()
        if not current or current['status'] != 'Pending':
            raise locked
        cursor.execute('UPDATE resume_bullets SET status=%s,final_text=%s,accuracy=%s,clarity=%s,professionalism=%s,unsupported=%s,'
                       'decided_by=%s,decided_at=UTC_TIMESTAMP() WHERE id=%s',
                       (body.status, text, body.accuracy, body.clarity, body.professionalism, body.unsupported, account['id'], bullet_id))
        if body.status == 'Approved':
            record_approval(cursor, bullet, bullet_id, text, warnings, body, account['id'], 'approved' if text == bullet['draft'] else 'edited and approved')
        else:
            record_report(cursor, bullet['task_id'], 'coordinator', account['id'], bullet['student_id'], f'Resume bullet #{bullet_id} rejected')
    return {'ok': True, 'status': body.status, 'text': text}


def record_approval(cursor, bullet, bullet_id, text, warnings, body, coordinator_id, action):
    """Store what was warned about, ticked and explained for an approved bullet, audit it, then seal the bullet."""
    note = lambda words: record_report(cursor, bullet['task_id'], 'coordinator', coordinator_id, bullet['student_id'], f'Resume bullet #{bullet_id} {words}')
    explained = [item for item in warnings if item['needsReason']]
    reason = clean(body.reason) if explained or body.unsupported else ''
    ticked = [item['key'] for item in warnings if needs_tick(item)]
    cursor.execute('INSERT INTO resume_bullet_checks (bullet_id,warnings,checked,reason) VALUES (%s,%s,%s,%s)',
                   (bullet_id, json.dumps([item['key'] for item in warnings]), json.dumps(ticked), reason))
    kinds = lambda items: ', '.join(sorted({NAMES[item['kind']] for item in items}))
    if ticked:
        note('warnings checked: ' + kinds(item for item in warnings if needs_tick(item)))
    if reason:
        note('edit explained: ' + (kinds(explained) or 'unsupported claim removed'))
    seal(cursor, bullet_id, action, 'coordinator', coordinator_id)
