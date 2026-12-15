"""Coordinator identities and ownership of batches and student join requests."""
import os
import secrets
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from session_cookies import session_token, clear_session
from pydantic import BaseModel, Field, field_validator
import mysql.connector
from db import database
from security import hash_password, token_hash
from student_auth import RegistrationProfile, STUDENT_QUERY, public_student, plain_text, signup_rate, record_consent
from localtime import local_date
from student_resume import Photo
from school_settings import hours_for_program

router = APIRouter()
COORDINATOR_QUERY = ('SELECT a.*,o.class_code FROM coordinator_accounts a '
                     'LEFT JOIN coordinator_batches o ON o.coordinator_id=a.id ')


def public_coordinator(account):
    return dict(email=account['email'], name=account['name'], role='coordinator',
                classCode=account.get('class_code') or '', program=account['program'],
                school=account['school'], theme=account['theme'], schoolEmail=account['school_email'],
                personalEmail=account['personal_email'], avatar=account['avatar'],
                status=account['status'], databaseAccount=True)


class CoordinatorRegistration(RegistrationProfile):
    program: str = Field(min_length=1, max_length=150)   # a coordinator's batch takes its program from here
    school: str = Field(min_length=1, max_length=200)
    theme: str = Field(default='sky', pattern=r'^(sky|emerald|rose)$')
    # Asked for when the server sets IC_COORDINATOR_SIGNUP_KEY (required in production): only people the school gave it
    # to can open a coordinator account and a class.
    signupKey: str = Field(default='', max_length=200)

    @field_validator('school', 'program')
    @classmethod
    def school_name(cls, value, info):
        if not value.strip():
            raise ValueError('School is required.' if info.field_name == 'school' else 'Program is required.')
        return plain_text(value.strip())


def set_coordinator_active(cursor, email, active):
    """manage.py deactivate-coordinator / reactivate-coordinator (PLAN.md Phase 13). A deactivated coordinator cannot sign
    in, their sessions end at once, and their classes accept no new sign-ups (open_batch needs an active coordinator).
    No record is removed except their open sessions; each change is in the audit trail of each of their classes."""
    cursor.execute('SELECT id,name,status FROM coordinator_accounts WHERE email=%s FOR UPDATE', (email.strip().lower(),))
    found = cursor.fetchone()
    if not found:
        raise ValueError('No coordinator found for this email.')
    wanted, current = ('active', 'inactive') if active else ('inactive', 'active')
    if found['status'] != current:
        raise ValueError(f"This coordinator is {found['status']}, so they cannot be {'reactivated' if active else 'deactivated'}.")
    cursor.execute('UPDATE coordinator_accounts SET status=%s WHERE id=%s', (wanted, found['id']))
    if not active:
        cursor.execute('DELETE FROM coordinator_sessions WHERE account_id=%s', (found['id'],))
    from audit import record
    cursor.execute('SELECT class_code FROM coordinator_batches WHERE coordinator_id=%s', (found['id'],))
    for row in cursor.fetchall():
        record(cursor, row['class_code'], 'system', 0, 0, f"coordinator-{found['id']}",
               ('Reactivated' if active else 'Deactivated') + f" coordinator {found['name']} (server command)")
    return found['name']


def reject_pending(cursor, email):
    """Remove a coordinator sign-up that was never approved, so the email and class code can be used again.
    Only while pending, and only while their batches are still empty, exactly like rejecting a student or partner.
    Returns (name, class codes). Raises ValueError and changes nothing otherwise."""
    from audit import AUDIT_INSERT   # audit imports this module, so import it only when needed
    cursor.execute('SELECT id,name,status FROM coordinator_accounts WHERE email=%s FOR UPDATE', (email.strip().lower(),))
    found = cursor.fetchone()
    if not found or found['status'] != 'pending':
        raise ValueError('No pending coordinator found for this email. Approved coordinators cannot be rejected.')
    cursor.execute('SELECT class_code FROM coordinator_batches WHERE coordinator_id=%s FOR UPDATE', (found['id'],))
    codes = [row['class_code'] for row in cursor.fetchall()]
    for code in codes:
        for table, column in (('student_accounts', 'class_code'), ('companies', 'class_code')):
            cursor.execute(f'SELECT COUNT(*) AS count FROM {table} WHERE {column}=%s', (code,))
            if cursor.fetchone()['count']:
                raise ValueError(f'Batch {code} already has interns or partner companies. Nothing was removed.')
    for code in codes:
        cursor.execute(AUDIT_INSERT, (code, 'administrator', 0, found['id'], f"coordinator-{found['id']}", 'Rejected coordinator sign-up', 'Deleted'))
    cursor.execute('DELETE FROM coordinator_sessions WHERE account_id=%s', (found['id'],))
    cursor.execute('DELETE FROM coordinator_batches WHERE coordinator_id=%s', (found['id'],))
    for code in codes:
        cursor.execute('DELETE FROM student_batches WHERE code=%s', (code,))
    cursor.execute('DELETE FROM coordinator_accounts WHERE id=%s', (found['id'],))
    return found['name'], codes


class BatchCreate(BaseModel):
    code: str = Field(min_length=1, max_length=100, pattern=r'^[A-Za-z0-9_-]+$')
    term: str = Field(min_length=1, max_length=150)

    @field_validator('code', 'term')
    @classmethod
    def nonempty(cls, value):
        if not value.strip():
            raise ValueError('This field is required.')
        return plain_text(value.strip())


class BatchUpdate(BaseModel):
    term: str | None = Field(default=None, min_length=1, max_length=150)
    status: str | None = Field(default=None, pattern=r'^(active|closed|archived)$')

    @field_validator('term')
    @classmethod
    def term_text(cls, value):
        return value if value is None else plain_text(value)


def coordinator(token: str = Depends(session_token('coordinator'))):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT a.* FROM coordinator_accounts a JOIN coordinator_sessions s ON s.account_id=a.id WHERE s.token_hash=%s AND s.expires_at>UTC_TIMESTAMP()', (token_hash(token),))
        account = cursor.fetchone()
    if not account:
        raise HTTPException(401, 'Your session expired. Sign in again.')
    if account['status'] != 'active':
        raise HTTPException(403, 'Your coordinator account is inactive.')
    return account


def owned_batch(cursor, code, account):
    cursor.execute('SELECT b.* FROM student_batches b JOIN coordinator_batches o ON o.class_code=b.code WHERE b.code=%s AND o.coordinator_id=%s FOR UPDATE', (code, account['id']))
    batch = cursor.fetchone()
    if not batch:
        raise HTTPException(404, 'Batch not found.')
    return batch


@router.post('/api/auth/coordinator/register', status_code=201, dependencies=[Depends(signup_rate)])
def register(body: CoordinatorRegistration):
    import email_codes
    expected = os.getenv('IC_COORDINATOR_SIGNUP_KEY', '')
    if expected and not secrets.compare_digest(body.signupKey.strip().encode(), expected.encode()):
        raise HTTPException(403, 'The coordinator sign-up key is wrong. Ask the system administrator for it.')
    encoded = hash_password(body.password)
    try:
        with database() as connection:
            cursor = connection.cursor()
            # No approval step (the user removed it on 2026-11-30); the sign-up key above decides who may sign up.
            email_codes.consume(cursor, body.email, body.emailToken)   # the owner proved they read this email (D12)
            cursor.execute('INSERT INTO coordinator_accounts (email,password_hash,name,program,school,theme,school_email,personal_email,avatar,status,created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,\'active\',UTC_TIMESTAMP())',
                           (body.email, encoded, body.name, body.program, body.school, body.theme, body.schoolEmail, body.personalEmail, body.avatar))
            account_id = cursor.lastrowid
            cursor.execute('INSERT INTO student_batches (code,program,school,theme) VALUES (%s,%s,%s,%s)', (body.classCode, body.program, body.school, body.theme))
            cursor.execute('INSERT INTO coordinator_batches (class_code,coordinator_id,created_at) VALUES (%s,%s,UTC_TIMESTAMP())', (body.classCode, account_id))
            record_consent(cursor, body.classCode, 'coordinator', account_id)
    except mysql.connector.IntegrityError as error:
        if error.errno == 1062:
            raise HTTPException(409, 'This email or class code is already registered. Use a new class code, or sign in.') from None
        raise
    return {'message': 'Account and batch created. You can now sign in.', 'status': 'active'}


@router.get('/api/coordinator/state')
def state(account=Depends(coordinator)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT b.*,o.term,o.created_at FROM student_batches b JOIN coordinator_batches o ON o.class_code=b.code WHERE o.coordinator_id=%s ORDER BY o.created_at,b.code', (account['id'],))
        batches = cursor.fetchall()
        cursor.execute(STUDENT_QUERY + 'JOIN coordinator_batches o ON o.class_code=a.class_code WHERE o.coordinator_id=%s', (account['id'],))
        students = [dict(public_student(row), requestedAt=local_date(row['created_at']).isoformat()) for row in cursor.fetchall()]
        required = hours_for_program(cursor, account['program'])
    account['class_code'] = batches[0]['code'] if batches else ''
    return {'requiredHours': required, 'user': public_coordinator(account), 'batches': [dict(code=b['code'], program=b['program'], school=b['school'], theme=b['theme'], status=b['status'], term=b['term'], createdAt=local_date(b['created_at']).isoformat(), coordinator=account['email']) for b in batches], 'students': students}


@router.put('/api/coordinator/profile/photo')
def save_photo(body: Photo, account=Depends(coordinator)):
    with database() as connection:
        connection.cursor().execute('UPDATE coordinator_accounts SET avatar=%s WHERE id=%s', (body.avatar, account['id']))
    return {'ok': True}


@router.delete('/api/auth/coordinator/session')
def logout(response: Response, request: Request, token: str = Depends(session_token('coordinator'))):
    with database() as connection:
        connection.cursor().execute('DELETE FROM coordinator_sessions WHERE token_hash=%s', (token_hash(token),))
    clear_session(response, 'coordinator', request)
    return {'ok': True}


@router.post('/api/coordinator/batches', status_code=201)
def create_batch(body: BatchCreate, account=Depends(coordinator)):
    try:
        with database() as connection:
            cursor = connection.cursor()
            cursor.execute('INSERT INTO student_batches (code,program,school,theme) VALUES (%s,%s,%s,%s)', (body.code, account['program'], account['school'], account['theme']))
            cursor.execute('INSERT INTO coordinator_batches (class_code,coordinator_id,term,created_at) VALUES (%s,%s,%s,UTC_TIMESTAMP())', (body.code, account['id'], body.term))
            from audit import record
            record(cursor, body.code, 'coordinator', account['id'], 0, f'batch-{body.code}', f'Created the class ({body.term})')
    except mysql.connector.IntegrityError as error:
        if error.errno == 1062:
            raise HTTPException(409, 'This class code is already registered.') from None
        raise
    return {'code': body.code}


@router.put('/api/coordinator/batches/{code}')
def update_batch(code: str, body: BatchUpdate, account=Depends(coordinator)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        batch = owned_batch(cursor, code, account)
        from audit import record
        if body.term is not None:
            if not body.term.strip():
                raise HTTPException(400, 'Batch name is required.')
            cursor.execute('UPDATE coordinator_batches SET term=%s WHERE class_code=%s', (body.term.strip(), code))
            if body.term.strip() != batch.get('term'):
                record(cursor, code, 'coordinator', account['id'], 0, f'batch-{code}', f'Renamed the class to {body.term.strip()}')
        if body.status:
            cursor.execute('UPDATE student_batches SET status=%s WHERE code=%s', (body.status, code))
            if body.status != batch.get('status'):
                record(cursor, code, 'coordinator', account['id'], 0, f'batch-{code}', f'Set the class to {body.status}')
    return {'ok': True}


@router.delete('/api/coordinator/batches/{code}')
def delete_batch(code: str, account=Depends(coordinator)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        # Lock the coordinator too, so concurrent deletes cannot remove their last batch.
        cursor.execute('SELECT id FROM coordinator_accounts WHERE id=%s FOR UPDATE', (account['id'],))
        cursor.fetchone()
        owned_batch(cursor, code, account)
        cursor.execute('SELECT COUNT(*) AS count FROM coordinator_batches WHERE coordinator_id=%s', (account['id'],))
        if cursor.fetchone()['count'] <= 1:
            raise HTTPException(400, 'Keep at least one batch.')
        cursor.execute('SELECT COUNT(*) AS count FROM student_accounts WHERE class_code=%s', (code,))
        if cursor.fetchone()['count']:
            raise HTTPException(400, 'This batch contains students. Archive it to preserve records.')
        cursor.execute('SELECT COUNT(*) AS count FROM companies WHERE class_code=%s', (code,))
        if cursor.fetchone()['count']:
            raise HTTPException(400, 'This batch contains partner companies. Archive it to preserve records.')
        cursor.execute('DELETE FROM coordinator_batches WHERE class_code=%s', (code,))
        cursor.execute('DELETE FROM student_batches WHERE code=%s', (code,))
    return {'ok': True}


class Decision(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    action: str = Field(pattern=r'^(approve|reject)$')


@router.post('/api/coordinator/batches/{code}/students/decision')
def decide_student(code: str, body: Decision, account=Depends(coordinator)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        batch = owned_batch(cursor, code, account)
        if body.action == 'approve' and batch['status'] != 'active':
            raise HTTPException(400, 'Reopen this batch before approving students.')
        cursor.execute('SELECT a.id,a.status,al.state AS alumni_state FROM student_accounts a LEFT JOIN student_alumni al ON al.student_id=a.id '
                       'WHERE a.email=%s AND a.class_code=%s FOR UPDATE', (body.email.strip().lower(), code))
        student = cursor.fetchone()
        if not student or student['status'] != 'pending':
            raise HTTPException(409, 'This request was already handled or is no longer available.')
        graduate = student.get('alumni_state') == 'pending'
        from audit import record
        outcome = 'Success' if body.action == 'approve' else 'Deleted'
        if graduate:
            # One decision covers both, so approving a graduate request can never create an intern.
            record(cursor, code, 'coordinator', account['id'], student['id'], f"alumni-{student['id']}",
                   'Approved graduate as alumni' if body.action == 'approve' else 'Rejected graduate sign-up', outcome)
        else:
            record(cursor, code, 'coordinator', account['id'], student['id'], f"student-{student['id']}",
                   'Approved intern sign-up' if body.action == 'approve' else 'Rejected intern sign-up', outcome)
        if body.action == 'approve':
            cursor.execute("UPDATE student_accounts SET status='active' WHERE id=%s", (student['id'],))
            if graduate:
                cursor.execute("UPDATE student_alumni SET state='approved',decided_at=UTC_TIMESTAMP(),decided_by=%s WHERE student_id=%s", (account['id'], student['id']))
        else:
            if student.get('alumni_state'):
                cursor.execute('DELETE FROM student_alumni WHERE student_id=%s', (student['id'],))
            cursor.execute('DELETE FROM student_sessions WHERE account_id=%s', (student['id'],))
            cursor.execute('DELETE FROM student_accounts WHERE id=%s', (student['id'],))
    return {'ok': True}
