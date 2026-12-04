"""Corrections to decided resume bullets (PLAN.md Phase 16, step 16F).

A decided bullet is never edited. The coordinator withdraws or replaces an approved bullet, or reopens a rejected one,
always with a reason. The old bullet stays stored with its seal; a correction record says what happened and, when it
takes a bullet off the resume, is hashed and audited like an approval (resume_seals.py), so the integrity check reads
it as 'withdrawn' and still catches a change made behind the app's back. A replacement or a reopened copy is a new
bullet: a replacement passes the same checks as an edit and is sealed, a reopened copy waits for a decision.
The intern may ask for a correction of their own decided bullet or of a sentence left out of their report, one open
request each. Doing what was asked closes the request; the coordinator may also decline it with an answer.
"""
import json
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
import mysql.connector
from db import database
from student_auth import student
from coordinator_auth import coordinator
from audit import record_report
from resume_bullets import (MAX_CHARS, MIN_REASON, SELECT_BULLET, BulletDecision, approve, close_requests, load,
                            record_approval, usable)
from resume_seals import FINE, HIDING, check, seal_correction
from resume_warnings import clean, plain
from localtime import local_date

router = APIRouter()
MAX_OPEN = 20   # open requests one intern may have at a time


def written(value, what):
    text = clean(value)
    if len(text) < MIN_REASON:
        raise HTTPException(400, f'Write {what}, at least {MIN_REASON} characters.')
    return text


class Why(BaseModel):
    reason: str = Field(max_length=300)


class Replacement(BaseModel):
    text: str = Field(max_length=MAX_CHARS)
    reason: str = Field(max_length=300)
    checked: list[Annotated[str, Field(max_length=600)]] = Field(default=[], max_length=100)


class Ask(BaseModel):
    bulletId: int | None = None
    skippedId: int | None = None
    message: str = Field(max_length=500)

    @model_validator(mode='after')
    def one_target(self):
        if (self.bulletId is None) == (self.skippedId is None):
            raise ValueError('Ask about one bullet or one sentence.')
        return self


class Answer(BaseModel):
    answer: str = Field(max_length=300)


def locked(cursor, bullet_id, coordinator_id, status):
    """The coordinator's own decided bullet, locked for this transaction, that has not been corrected yet."""
    cursor.execute(SELECT_BULLET + ' FOR UPDATE', (bullet_id, coordinator_id))
    bullet = cursor.fetchone()
    if not bullet:
        raise HTTPException(404, 'Resume bullet not found.')
    if bullet['status'] != status:
        raise HTTPException(409, 'Only an approved bullet can be withdrawn or replaced.' if status == 'Approved' else 'Only a rejected bullet can be reopened.')
    cursor.execute('SELECT action FROM resume_bullet_corrections WHERE bullet_id=%s', (bullet_id,))
    if cursor.fetchone():
        raise HTTPException(409, 'This bullet was already corrected.')
    return bullet


def new_copy(cursor, bullet, text, approved_by=None):
    """A new bullet of the same report and sentence: approved with this text, or pending. Returns its id."""
    key = (bullet['task_id'], bullet['student_id'], bullet['report_version'])
    # Locking the draft record gives two requests for the same report different positions.
    cursor.execute('SELECT task_id FROM resume_drafts WHERE task_id=%s AND student_id=%s AND report_version=%s FOR UPDATE', key)
    cursor.fetchone()
    cursor.execute('SELECT COALESCE(MAX(position),-1)+1 AS next FROM resume_bullets WHERE task_id=%s AND student_id=%s AND report_version=%s', key)
    position = cursor.fetchone()['next']
    cursor.execute('SELECT skills FROM resume_bullets WHERE id=%s', (bullet['id'],))
    skills = cursor.fetchone()['skills']
    skills = skills if isinstance(skills, str) else json.dumps(skills)
    if approved_by is None:
        cursor.execute('INSERT INTO resume_bullets (task_id,student_id,report_version,position,source_text,draft,final_text,skills,status,created_at) '
                       "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'Pending',UTC_TIMESTAMP())", key + (position, bullet['source_text'], bullet['draft'], text, skills))
    else:
        cursor.execute('INSERT INTO resume_bullets (task_id,student_id,report_version,position,source_text,draft,final_text,skills,status,created_at,decided_by,decided_at) '
                       "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'Approved',UTC_TIMESTAMP(),%s,UTC_TIMESTAMP())",
                       key + (position, bullet['source_text'], bullet['draft'], text, skills, approved_by))
    return cursor.lastrowid


def correct(cursor, bullet, action, new_id, reason, coordinator_id):
    """Store the correction, close the intern's request about this bullet, and seal or audit the correction."""
    request_id = close_requests(cursor, 'bullet_id', bullet['id'], coordinator_id, reason)
    cursor.execute('INSERT INTO resume_bullet_corrections (bullet_id,action,new_bullet_id,reason,decided_by,decided_at,request_id) '
                   'VALUES (%s,%s,%s,%s,%s,UTC_TIMESTAMP(),%s)', (bullet['id'], action, new_id, reason, coordinator_id, request_id))
    if action in HIDING:
        seal_correction(cursor, bullet['id'], 'coordinator', coordinator_id)
    else:
        record_report(cursor, bullet['task_id'], 'coordinator', coordinator_id, bullet['student_id'], f'Resume bullet #{bullet["id"]} reopened as #{new_id}')


@router.post('/api/coordinator/resume-bullets/{bullet_id}/withdraw')
def withdraw(bullet_id: int, body: Why, account=Depends(coordinator)):
    """Take an approved bullet off the resume. It stays stored and sealed; the withdrawal is sealed too."""
    reason = written(body.reason, 'why the bullet is withdrawn')
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        bullet = locked(cursor, bullet_id, account['id'], 'Approved')
        correct(cursor, bullet, 'withdrawn', None, reason, account['id'])
    return {'ok': True}


@router.post('/api/coordinator/resume-bullets/{bullet_id}/replace', status_code=201)
def replace(bullet_id: int, body: Replacement, account=Depends(coordinator)):
    """Withdraw an approved bullet and approve new text for the same sentence, checked like any edit."""
    reason = written(body.reason, 'why the bullet is replaced')
    bullet, report, left_out = load(bullet_id, account['id'])
    if bullet['status'] != 'Approved':
        raise HTTPException(409, 'Only an approved bullet can be withdrawn or replaced.')
    decision = BulletDecision(status='Approved', text=body.text, checked=body.checked, reason=reason)
    text, warnings = approve(decision, bullet, report, left_out)   # may ask the AI service; no connection is held meanwhile
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        old = locked(cursor, bullet_id, account['id'], 'Approved')
        cursor.execute('SELECT final_text FROM resume_bullets WHERE id=%s', (bullet_id,))
        if plain(text) == plain(cursor.fetchone()['final_text']):
            raise HTTPException(400, 'The new text is the same as the approved bullet. Change it, or withdraw the bullet instead.')
        new_id = new_copy(cursor, old, text, approved_by=account['id'])
        record_approval(cursor, old, new_id, text, warnings, decision, account['id'], f'approved as the replacement of #{bullet_id}')
        correct(cursor, old, 'replaced', new_id, reason, account['id'])
    return {'ok': True, 'bulletId': new_id, 'text': text}


@router.post('/api/coordinator/resume-bullets/{bullet_id}/reopen', status_code=201)
def reopen(bullet_id: int, body: Why, account=Depends(coordinator)):
    """A rejected bullet gets a pending copy that starts from the original draft and needs a new decision."""
    reason = written(body.reason, 'why the bullet is reopened')
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        old = locked(cursor, bullet_id, account['id'], 'Rejected')
        new_id = new_copy(cursor, old, old['draft'])
        correct(cursor, old, 'reopened', new_id, reason, account['id'])
    return {'ok': True, 'bulletId': new_id}


@router.post('/api/coordinator/resume-corrections/{request_id}/decline')
def decline(request_id: int, body: Answer, account=Depends(coordinator)):
    answer = written(body.answer, 'an answer for the intern')
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT q.id,q.task_id,q.student_id,q.status FROM resume_correction_requests q JOIN student_accounts s ON s.id=q.student_id '
                       'JOIN coordinator_batches o ON o.class_code=s.class_code WHERE q.id=%s AND o.coordinator_id=%s FOR UPDATE',
                       (request_id, account['id']))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(404, 'Correction request not found.')
        if row['status'] != 'Open':
            raise HTTPException(409, 'This request was already answered.')
        cursor.execute("UPDATE resume_correction_requests SET status='Declined',open_key=NULL,answer=%s,decided_by=%s,decided_at=UTC_TIMESTAMP() WHERE id=%s",
                       (answer, account['id'], request_id))
        record_report(cursor, row['task_id'], 'coordinator', account['id'], row['student_id'], f'Correction request #{request_id} declined')
    return {'ok': True}


def date_of(value):
    return local_date(value).isoformat() if value else None


@router.get('/api/student/resume-bullets')
def mine(task_id: str = Query(min_length=1, max_length=64), account=Depends(student)):
    """The intern's own bullets and left-out sentences of one report, and their correction requests. No drafting reasons:
    those are notes for the coordinator, not advice on what to write (PLAN.md Phase 16, rule 4)."""
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT id,final_text,status FROM resume_bullets WHERE task_id=%s AND student_id=%s ORDER BY report_version,position',
                       (task_id, account['id']))
        rows = cursor.fetchall()
        states = {item['bulletId']: item['state'] for item in check(cursor, [account['id']])}
        corrections = {}
        if rows:
            cursor.execute('SELECT bullet_id,action,decided_at FROM resume_bullet_corrections WHERE bullet_id IN (' + ','.join(['%s'] * len(rows)) + ')',
                           tuple(row['id'] for row in rows))
            corrections = {row['bullet_id']: row for row in cursor.fetchall()}
        cursor.execute('SELECT id,source_text,reason FROM resume_skipped WHERE task_id=%s AND student_id=%s AND bullet_id IS NULL ORDER BY report_version,position',
                       (task_id, account['id']))
        sentences = [row for row in cursor.fetchall() if usable(row)]
        cursor.execute('SELECT id,bullet_id,skipped_id,message,status,answer,created_at,decided_at FROM resume_correction_requests '
                       'WHERE student_id=%s AND task_id=%s ORDER BY created_at DESC,id DESC', (account['id'], task_id))
        requests = cursor.fetchall()
    open_for = {(row['bullet_id'], row['skipped_id']) for row in requests if row['status'] == 'Open'}

    def shown(row):
        correction = corrections.get(row['id'])
        if correction:
            return {'withdrawn': 'Withdrawn', 'replaced': 'Replaced', 'reopened': 'Reopened'}[correction['action']]
        if row['status'] == 'Approved':
            return 'Approved' if states.get(row['id']) in FINE else 'Kept off'
        return {'Rejected': 'Not added', 'Pending': 'Waiting'}.get(row['status'], row['status'])
    bullets = []
    for row in rows:
        status, asked = shown(row), (row['id'], None) in open_for
        bullets.append(dict(id=row['id'], text=row['final_text'], status=status, correctedOn=date_of((corrections.get(row['id']) or {}).get('decided_at')),
                            asked=asked, canAsk=status in ('Approved', 'Not added') and not asked))
    return {'bullets': bullets,
            'sentences': [dict(id=row['id'], text=' '.join(row['source_text'].split()), asked=(None, row['id']) in open_for,
                               canAsk=(None, row['id']) not in open_for) for row in sentences],
            'requests': [dict(id=row['id'], bulletId=row['bullet_id'], sentenceId=row['skipped_id'], message=row['message'], status=row['status'],
                              answer=row['answer'], askedOn=date_of(row['created_at']), answeredOn=date_of(row['decided_at'])) for row in requests]}


@router.post('/api/student/resume-corrections', status_code=201)
def ask(body: Ask, account=Depends(student)):
    message = written(body.message, 'what should change')
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT id FROM student_accounts WHERE id=%s FOR UPDATE', (account['id'],))   # one request at a time per intern
        cursor.fetchone()
        cursor.execute("SELECT COUNT(*) AS waiting FROM resume_correction_requests WHERE student_id=%s AND status='Open'", (account['id'],))
        if cursor.fetchone()['waiting'] >= MAX_OPEN:
            raise HTTPException(429, 'You have many requests waiting. Wait for your coordinator to answer them first.')
        if body.bulletId is not None:
            cursor.execute('SELECT id,task_id,status FROM resume_bullets WHERE id=%s AND student_id=%s', (body.bulletId, account['id']))
            target = cursor.fetchone()
            if not target:
                raise HTTPException(404, 'Resume bullet not found.')
            if target['status'] not in ('Approved', 'Rejected'):
                raise HTTPException(409, 'Your coordinator has not decided this bullet yet.')
            cursor.execute('SELECT action FROM resume_bullet_corrections WHERE bullet_id=%s', (body.bulletId,))
            if cursor.fetchone():
                raise HTTPException(409, 'This bullet was already corrected.')
            key, about = f'bullet:{body.bulletId}', f'resume bullet #{body.bulletId}'
        else:
            cursor.execute('SELECT id,task_id,source_text,reason,bullet_id FROM resume_skipped WHERE id=%s AND student_id=%s', (body.skippedId, account['id']))
            target = cursor.fetchone()
            if not target:
                raise HTTPException(404, 'Sentence not found.')
            if target['bullet_id'] is not None:
                raise HTTPException(409, 'This sentence is already a bullet.')
            if not usable(target):
                raise HTTPException(409, 'This part of the report cannot become one bullet.')
            key, about = f'sentence:{body.skippedId}', 'a sentence left out of the report'
        try:
            cursor.execute('INSERT INTO resume_correction_requests (student_id,task_id,bullet_id,skipped_id,message,open_key,created_at) '
                           'VALUES (%s,%s,%s,%s,%s,%s,UTC_TIMESTAMP())', (account['id'], target['task_id'], body.bulletId, body.skippedId, message, key))
        except mysql.connector.IntegrityError as error:
            if error.errno != 1062:
                raise
            raise HTTPException(409, 'You already asked about this. Wait for your coordinator to answer.') from None
        request_id = cursor.lastrowid
        record_report(cursor, target['task_id'], 'student', account['id'], account['id'], f'Correction request #{request_id} sent about {about}')
    return {'ok': True, 'id': request_id}


def withdrawn_lines(cursor, student_ids):
    """{student id: {text: date}} of bullets taken off the resume by a correction that checks out, when no approved
    bullet of the same student has the same text. Marks the copies already sent with applications."""
    results = check(cursor, sorted(set(student_ids)))
    current = {(item['studentId'], item['row']['final_text']) for item in results if item['state'] == 'intact'}
    lines = {}
    for item in results:
        if item['state'] == 'withdrawn' and (item['studentId'], item['row']['final_text']) not in current:
            lines.setdefault(item['studentId'], {})[item['row']['final_text']] = date_of(item['correction']['decided_at'])
    return lines
