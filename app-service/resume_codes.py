"""Verification codes printed on an exported resume (PLAN.md Phase 16, step 16E).

The intern's page asks for a code when it builds the PDF. The code stores the coordinator-approved lines of that
moment, so a signed-in partner or coordinator who types the code sees the true lines, whatever the PDF now says.
A code is random (60 bits), says nothing about the intern, and can be withdrawn by the intern.
"""
import json
import os
import re
import secrets
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from db import database
from student_auth import student, LookupLimiter, client_address
from partner_auth import partner
from coordinator_auth import coordinator
from resume_bullets import approved_bullets
from resume_display import shown_bullets
from audit import AUDIT_INSERT
from localtime import local_date

router = APIRouter()
ALPHABET = '23456789ABCDEFGHJKLMNPQRSTUVWXYZ'   # no 0, 1, I or O, so the code can be read off paper
LENGTH = 12
DAILY_LIMIT = 30                                # codes an intern may make in 24 hours
# Checks per signed-in account and per address. Codes cannot be guessed at this rate (32**12 possible codes).
check_limiter = LookupLimiter(limit=int(os.getenv('IC_RESUME_CODE_CHECK_LIMIT', '20')), window=600)
NOT_FOUND = 'No resume has this code. Check the letters on the PDF, or ask the intern for it again.'


def new_code():
    return ''.join(secrets.choice(ALPHABET) for _ in range(LENGTH))


def shown(code):
    return '-'.join(code[start:start + 4] for start in range(0, LENGTH, 4))


def clean(text):
    """The code as stored, or '' when the typed text cannot be a code."""
    code = re.sub(r'[\s\-]', '', str(text or '')).upper()
    return code if len(code) == LENGTH and all(char in ALPHABET for char in code) else ''


def stored_lines(value):
    return json.loads(value) if isinstance(value, (str, bytes)) else value


class CodeText(BaseModel):
    code: str = Field(min_length=1, max_length=40)


def audit(cursor, row, role, actor_id, action):
    cursor.execute(AUDIT_INSERT, (row['class_code'], role, actor_id, row['student_id'], f'resume-code-{row["id"]}', action[:200], 'Success'))


@router.post('/api/student/resume-codes', status_code=201)
def issue(account=Depends(student)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT id FROM student_accounts WHERE id=%s FOR UPDATE', (account['id'],))   # one code at a time per intern
        cursor.fetchone()
        cursor.execute('SELECT COUNT(*) AS made FROM resume_codes WHERE student_id=%s AND created_at>UTC_TIMESTAMP()-INTERVAL 1 DAY', (account['id'],))
        if (cursor.fetchone() or {}).get('made', 0) >= DAILY_LIMIT:
            raise HTTPException(429, 'You made many resume codes today. Use one you already have, or try again tomorrow.')
        chosen, approved = shown_bullets(cursor, account['id'])   # the lines the intern chose to show (16H)
        lines = [dict(id=item['id'], taskId=item['taskId'], text=item['text']) for item in chosen]
        while True:
            code = new_code()
            cursor.execute('SELECT id FROM resume_codes WHERE code=%s', (code,))
            if not cursor.fetchone():
                break
        cursor.execute('INSERT INTO resume_codes (code,student_id,bullet_lines,created_at) VALUES (%s,%s,%s,UTC_TIMESTAMP())', (code, account['id'], json.dumps(lines)))
        row = dict(id=cursor.lastrowid, student_id=account['id'], class_code=account['class_code'])
        audit(cursor, row, 'student', account['id'], f'Made resume code ending {code[-4:]} with {len(lines)} of {approved} verified line(s)')
        cursor.execute('SELECT created_at FROM resume_codes WHERE id=%s', (row['id'],))
        made = cursor.fetchone()
    return {'code': shown(code), 'issuedOn': local_date(made['created_at']).isoformat(), 'lines': [line['text'] for line in lines], 'approved': approved}


@router.get('/api/student/resume-codes')
def mine(account=Depends(student)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT code,bullet_lines,created_at,withdrawn_at FROM resume_codes WHERE student_id=%s ORDER BY created_at DESC,id DESC LIMIT 100', (account['id'],))
        rows = cursor.fetchall()
    return {'codes': [dict(code=shown(row['code']), issuedOn=local_date(row['created_at']).isoformat(),
                           withdrawnOn=local_date(row['withdrawn_at']).isoformat() if row['withdrawn_at'] else None,
                           lines=len(stored_lines(row['bullet_lines']))) for row in rows]}


@router.post('/api/student/resume-codes/withdraw')
def withdraw(body: CodeText, account=Depends(student)):
    code = clean(body.code)
    if not code:
        raise HTTPException(404, 'You have no resume code like this.')
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT c.id,c.student_id,c.withdrawn_at,s.class_code FROM resume_codes c JOIN student_accounts s ON s.id=c.student_id '
                       'WHERE c.code=%s AND c.student_id=%s FOR UPDATE', (code, account['id']))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(404, 'You have no resume code like this.')
        if not row['withdrawn_at']:
            cursor.execute('UPDATE resume_codes SET withdrawn_at=UTC_TIMESTAMP() WHERE id=%s', (row['id'],))
            audit(cursor, row, 'student', account['id'], f'Withdrew resume code ending {code[-4:]}')
    return {'ok': True}


def look_up(body, request, role, account, owned_by=None):
    """What a signed-in partner or coordinator sees for a typed code. A coordinator only sees codes of their own interns."""
    for key in (f'{role}:{account["id"]}', 'address:' + client_address(request)):
        if not check_limiter.allow(key):
            raise HTTPException(429, 'Too many code checks. Wait a few minutes and try again.')
    code = clean(body.code)
    if not code:
        raise HTTPException(404, NOT_FOUND)
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        query = ('SELECT c.id,c.student_id,c.bullet_lines,c.created_at,c.withdrawn_at,s.name,s.class_code,b.program,b.school FROM resume_codes c '
                 'JOIN student_accounts s ON s.id=c.student_id JOIN student_batches b ON b.code=s.class_code ')
        if owned_by is None:
            cursor.execute(query + 'WHERE c.code=%s', (code,))
        else:
            cursor.execute(query + 'JOIN coordinator_batches o ON o.class_code=s.class_code WHERE c.code=%s AND o.coordinator_id=%s', (code, owned_by))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(404, NOT_FOUND)
        issued = local_date(row['created_at']).isoformat()
        if row['withdrawn_at']:
            audit(cursor, row, role, account['id'], f'Checked withdrawn resume code ending {code[-4:]}')
            return {'state': 'withdrawn', 'issuedOn': issued, 'withdrawnOn': local_date(row['withdrawn_at']).isoformat()}
        current = {item['id'] for item in approved_bullets(cursor, [row['student_id']])}
        audit(cursor, row, role, account['id'], f'Checked resume code ending {code[-4:]}')
    return {'state': 'valid', 'issuedOn': issued, 'name': row['name'], 'program': row['program'], 'school': row['school'],
            'lines': [dict(text=line['text'], current=line['id'] in current) for line in stored_lines(row['bullet_lines'])]}


@router.post('/api/partner/resume-codes/check')
def partner_check(body: CodeText, request: Request, account=Depends(partner)):
    return look_up(body, request, 'partner', account)


@router.post('/api/coordinator/resume-codes/check')
def coordinator_check(body: CodeText, request: Request, account=Depends(coordinator)):
    return look_up(body, request, 'coordinator', account, owned_by=account['id'])
