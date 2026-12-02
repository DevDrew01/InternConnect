"""Resume bullets drafted from approved accomplishment reports, decided by the coordinator, then locked.

The AI service drafts them (rule-based, from the report's own words). Drafting runs after a report is approved
and again whenever the coordinator opens the task, so a report approved while the AI service was down is not lost.
A bullet reaches the intern's resume only when the coordinator approves it; a decided bullet cannot change.
"""
import json
import logging
import os
from http.client import HTTPException as ProtocolError
from urllib.request import Request, urlopen
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
import mysql.connector
from db import database
from coordinator_auth import coordinator
from audit import record_report
from resume_seals import check, seal

router = APIRouter()
log = logging.getLogger(__name__)

AI_URL = os.getenv('IC_AI_URL', 'http://127.0.0.1:8000').rstrip('/')
AI_TIMEOUT_SECONDS = 5   # shorter than the pages wait for an answer
MAX_BULLETS = 8
MAX_CHARS = 500
MAX_REPORTS_PER_REQUEST = 25   # drafting is quick, but one request should not run without limit


def request_drafts(report):
    request = Request(AI_URL + '/api/resume/draft', json.dumps({'report': report}).encode(),
                      {'Content-Type': 'application/json'})
    with urlopen(request, timeout=AI_TIMEOUT_SECONDS) as response:
        return json.loads(response.read())


def checked_drafts(result):
    """(method, [(source, bullet, skills)]) from the AI service's answer. Raises ValueError on anything odd."""
    method, items = result['method'], result['bullets']
    if not isinstance(method, str) or not isinstance(items, list) or len(items) > MAX_BULLETS:
        raise ValueError('Unexpected drafting answer.')
    drafts = []
    for item in items:
        source, bullet, skills = item['source'], item['bullet'], item['skills']
        if not (isinstance(source, str) and isinstance(bullet, str) and bullet.strip() and len(bullet) <= MAX_CHARS
                and isinstance(skills, list) and all(isinstance(skill, str) for skill in skills)):
            raise ValueError('Unexpected drafted bullet.')
        drafts.append((source[:2000], bullet.strip(), skills[:50]))
    return method[:30], drafts


def generate(task_id, student_id):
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
        method, drafts = checked_drafts(request_drafts(report['raw']))   # no database connection is held meanwhile
    except (OSError, ProtocolError, ValueError, KeyError, TypeError):
        log.warning('Resume drafting is unavailable for task %s; it will be retried.', task_id, exc_info=True)
        return False
    try:
        with database() as connection:
            cursor = connection.cursor()
            cursor.execute('INSERT INTO resume_drafts (task_id,student_id,report_version,method,bullet_count,created_at) '
                           'VALUES (%s,%s,%s,%s,%s,UTC_TIMESTAMP())', (task_id, student_id, report['version'], method, len(drafts)))
            for position, (source, bullet, skills) in enumerate(drafts):
                cursor.execute('INSERT INTO resume_bullets (task_id,student_id,report_version,position,source_text,draft,final_text,skills,status,created_at) '
                               "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'Pending',UTC_TIMESTAMP())",
                               (task_id, student_id, report['version'], position, source, bullet, bullet, json.dumps(skills)))
    except mysql.connector.IntegrityError as error:
        if error.errno != 1062:   # 1062: another request saved the same drafts first
            raise
    return True


def approved_bullets(cursor, student_ids):
    """Approved bullets of these students whose seal still matches, in report order. Needs a dictionary cursor."""
    intact = [item['row'] for item in check(cursor, student_ids) if item['state'] == 'intact']
    intact.sort(key=lambda row: (row['task_id'], row['report_version'], row['position']))
    return [dict(taskId=row['task_id'], studentId=row['student_id'], text=row['final_text']) for row in intact]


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
    for student_id in missing[:MAX_REPORTS_PER_REQUEST]:
        if not generate(task_id, student_id):
            break   # the AI service is not answering; do not make the coordinator wait for every report
        waiting -= 1
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT s.email ' + OWNED +
                       'JOIN resume_drafts d ON d.task_id=r.task_id AND d.student_id=r.student_id AND d.report_version=r.version '
                       'WHERE r.task_id=%s AND o.coordinator_id=%s', (task_id, account['id']))
        drafted = [row['email'] for row in cursor.fetchall()]
        cursor.execute('SELECT b.*,s.email FROM resume_bullets b JOIN student_accounts s ON s.id=b.student_id '
                       'JOIN coordinator_batches o ON o.class_code=s.class_code '
                       'WHERE b.task_id=%s AND o.coordinator_id=%s ORDER BY b.student_id,b.report_version,b.position',
                       (task_id, account['id']))
        rows = cursor.fetchall()
        seals = {item['bulletId']: item['state'] for item in check(cursor, sorted({row['student_id'] for row in rows}))}
        bullets = [dict(id=row['id'], seal=seals.get(row['id']), email=row['email'], source=row['source_text'], draft=row['draft'], text=row['final_text'],
                        skills=json.loads(row['skills']) if isinstance(row['skills'], str) else row['skills'],
                        status=row['status'], accuracy=row['accuracy'], clarity=row['clarity'],
                        professionalism=row['professionalism'],
                        unsupported=None if row['unsupported'] is None else bool(row['unsupported']))
                   for row in rows]
    return {'bullets': bullets, 'drafted': drafted, 'waiting': waiting}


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
                for item in results if item['state'] != 'intact']
    return {'checked': len(results), 'problems': problems}


class BulletDecision(BaseModel):
    status: str = Field(pattern=r'^(Approved|Rejected)$')
    text: str | None = Field(default=None, max_length=MAX_CHARS)
    accuracy: int | None = Field(default=None, ge=1, le=5)
    clarity: int | None = Field(default=None, ge=1, le=5)
    professionalism: int | None = Field(default=None, ge=1, le=5)
    unsupported: bool = False   # the draft claimed something its report does not say

    @model_validator(mode='after')
    def approved_text_is_not_empty(self):
        if self.status == 'Approved' and self.text is not None and not self.text.strip():
            raise ValueError('An approved bullet needs text.')
        return self


@router.put('/api/coordinator/resume-bullets/{bullet_id}')
def decide_bullet(bullet_id: int, body: BulletDecision, account=Depends(coordinator)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT b.id,b.task_id,b.student_id,b.draft,b.status FROM resume_bullets b '
                       'JOIN student_accounts s ON s.id=b.student_id JOIN coordinator_batches o ON o.class_code=s.class_code '
                       'WHERE b.id=%s AND o.coordinator_id=%s FOR UPDATE', (bullet_id, account['id']))
        bullet = cursor.fetchone()
        if not bullet:
            raise HTTPException(404, 'Resume bullet not found.')
        if bullet['status'] != 'Pending':
            raise HTTPException(409, 'This bullet was already decided and is locked.')
        text = bullet['draft']
        if body.status == 'Approved' and body.text is not None:
            text = ' '.join(body.text.split())
        edited = text != bullet['draft']
        if body.status == 'Approved' and body.unsupported and not edited:
            raise HTTPException(400, 'Edit the bullet to remove the unsupported claim, or reject it.')
        cursor.execute('UPDATE resume_bullets SET status=%s,final_text=%s,accuracy=%s,clarity=%s,professionalism=%s,unsupported=%s,'
                       'decided_by=%s,decided_at=UTC_TIMESTAMP() WHERE id=%s',
                       (body.status, text, body.accuracy, body.clarity, body.professionalism, body.unsupported, account['id'], bullet_id))
        if body.status == 'Approved':
            seal(cursor, bullet_id, 'edited and approved' if edited else 'approved', 'coordinator', account['id'])
        else:
            record_report(cursor, bullet['task_id'], 'coordinator', account['id'], bullet['student_id'], f'Resume bullet #{bullet_id} rejected')
    return {'ok': True, 'status': body.status, 'text': text}
