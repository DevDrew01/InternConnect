"""Graduates ask for an alumni account; their coordinator checks school records and approves (PLAN.md Phase 7A/7B).

A person is alumni only when their student_alumni row is approved. The account itself stays an ordinary student
account, so sign-in works as before and old records stay readable.
"""
from datetime import date
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
import mysql.connector
from db import database
from security import hash_password
from student_auth import StudentRegistration, student, signup_rate
from coordinator_auth import coordinator, owned_batch
from audit import record
from localtime import today as local_today

router = APIRouter()

# Interns see their own class's postings. Alumni see postings of companies in any class of their class's coordinator.
INTERN_POSTING = 'SELECT p.*,c.class_code,c.name AS company FROM job_postings p JOIN companies c ON c.id=p.company_id WHERE c.class_code=%s'
ALUMNI_POSTING = ('SELECT p.*,c.class_code,c.name AS company FROM job_postings p JOIN companies c ON c.id=p.company_id '
                  'JOIN coordinator_batches theirs ON theirs.class_code=c.class_code '
                  'JOIN coordinator_batches mine ON mine.coordinator_id=theirs.coordinator_id WHERE mine.class_code=%s')


# Graduates have no class code. Their request goes to the longest-standing open class of an approved coordinator for
# their program, so a newly registered coordinator never takes over the requests.
PROGRAM_BATCH = ('SELECT b.code FROM student_batches b JOIN coordinator_batches o ON o.class_code=b.code '
                 "JOIN coordinator_accounts a ON a.id=o.coordinator_id WHERE b.program=%s AND b.status='active' AND a.status='active' "
                 'ORDER BY o.created_at,b.code LIMIT 1 FOR UPDATE')
NO_COORDINATOR = 'No OJT coordinator is set up for this program yet. Ask your school.'


class AlumniRegistration(StudentRegistration):
    classCode: str = Field(default='', max_length=100)   # not asked; the server chooses the class
    program: str = Field(min_length=1, max_length=150)
    graduationYear: int = Field(ge=1990, le=2100)
    consent: bool

    @field_validator('program')
    @classmethod
    def program_chosen(cls, value):
        if not value.strip():
            raise ValueError('Choose your program.')
        return value.strip()

    @field_validator('graduationYear')
    @classmethod
    def not_in_the_future(cls, value):
        if value > date.today().year:
            raise ValueError('The graduation year cannot be in the future.')
        return value

    @field_validator('consent')
    @classmethod
    def agreed(cls, value):
        if not value:
            raise ValueError('Agree to the data privacy notice to continue.')
        return value


@router.post('/api/auth/alumni/register', status_code=201, dependencies=[Depends(signup_rate)])
def register(body: AlumniRegistration):
    import email_codes
    # A separate route on purpose: an older server answers 404 instead of silently creating an intern.
    encoded = hash_password(body.password)
    try:
        with database() as connection:
            cursor = connection.cursor(dictionary=True)
            # A coordinator has to check a graduate against school records, so the program needs one.
            cursor.execute(PROGRAM_BATCH, (body.program,))
            batch = cursor.fetchone()
            if not batch:
                raise HTTPException(400, NO_COORDINATOR)
            email_codes.consume(cursor, body.email, body.emailToken)   # the owner proved they read this email (D12)
            cursor.execute('INSERT INTO student_accounts (email,password_hash,name,student_number,class_code,school_email,personal_email,avatar,created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,UTC_TIMESTAMP())',
                           (body.email, encoded, body.name, body.studentNumber, batch['code'], body.schoolEmail, body.personalEmail, body.avatar))
            cursor.execute("INSERT INTO student_alumni (student_id,source,state,graduation_year,requested_at) VALUES (%s,'graduate','pending',%s,UTC_TIMESTAMP())",
                           (cursor.lastrowid, body.graduationYear))
    except mysql.connector.IntegrityError as error:
        if error.errno == 1062:
            raise HTTPException(409, 'This email is already registered. Sign in instead.') from None
        raise
    return {'message': 'Account created. Your coordinator must check your school records before you can sign in.', 'status': 'pending'}


def is_alumni(account):
    return account.get('alumni_state') == 'approved'


def intern(account=Depends(student)):
    """For work only current interns do (clocking in, submitting reports). Alumni can still read their records."""
    if is_alumni(account):
        raise HTTPException(403, 'This is for current interns. Alumni can still view their earlier records.')
    return account


def is_internship(job_type):
    return str(job_type).startswith('Internship')


def check_eligible(account, job_type):
    """Interns apply to internships; alumni apply to full-time and part-time jobs."""
    if is_alumni(account) and is_internship(job_type):
        raise HTTPException(403, 'Internships are for current interns. Choose a full-time or part-time job.')
    if not is_alumni(account) and not is_internship(job_type):
        raise HTTPException(403, 'Full-time and part-time jobs are for approved alumni.')


# Finishing interns (PLAN.md Phase 7C). The request is stored like a graduate's (student_alumni, source 'intern'), but
# the account is already active, so a rejection only marks the row and the intern can ask again later.
NOT_FINISHED = ('Finish your internship first. Your coordinator marks it complete once your required hours, '
                'the verified DTR and the signed supervisor evaluation are in.')


class InternAlumniRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    graduationYear: int | None = Field(default=None, ge=1990, le=2100)   # left out: this year (Philippine time)


class AlumniDecision(BaseModel):
    model_config = ConfigDict(extra='forbid')
    action: str = Field(pattern=r'^(approve|reject)$')


def manila_year():
    return local_today().year


def finished(cursor, student_id):
    """The placement was marked complete, which already needed the hours, a verified DTR and a verified evaluation."""
    cursor.execute('SELECT completed_at FROM placement_completions WHERE student_id=%s', (student_id,))
    return cursor.fetchone() is not None


@router.post('/api/student/alumni-request', status_code=201)
def ask_for_alumni(body: InternAlumniRequest, account=Depends(student)):
    if body.graduationYear is None:
        body.graduationYear = manila_year()
    if body.graduationYear > manila_year() + 1:
        raise HTTPException(400, 'Choose your graduation year: this year, next year or an earlier year.')
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT s.id,s.status,al.state,al.source FROM student_accounts s LEFT JOIN student_alumni al ON al.student_id=s.id WHERE s.id=%s FOR UPDATE', (account['id'],))
        row = cursor.fetchone()
        if not row or row['status'] != 'active':
            raise HTTPException(403, 'Your account is not active.')
        if row['state'] == 'approved':
            raise HTTPException(409, 'You already have alumni status.')
        if row['state'] == 'pending':
            raise HTTPException(409, 'Your alumni request is already waiting for your coordinator.')
        if not finished(cursor, account['id']):
            raise HTTPException(409, NOT_FINISHED)
        if row['state']:   # asked before and was rejected
            cursor.execute("UPDATE student_alumni SET source='intern',state='pending',graduation_year=%s,requested_at=UTC_TIMESTAMP(),decided_at=NULL,decided_by=NULL WHERE student_id=%s",
                           (body.graduationYear, account['id']))
        else:
            cursor.execute("INSERT INTO student_alumni (student_id,source,state,graduation_year,requested_at) VALUES (%s,'intern','pending',%s,UTC_TIMESTAMP())",
                           (account['id'], body.graduationYear))
        record(cursor, account['class_code'], 'student', account['id'], account['id'], f"alumni-{account['id']}", f'Asked for alumni status (graduation {body.graduationYear})')
    return {'ok': True, 'state': 'pending'}


INTERN_REQUESTS = ('SELECT s.id,s.name,s.email,s.student_number,s.class_code,b.program,al.graduation_year,al.requested_at,pc.completed_at '
                   'FROM student_alumni al JOIN student_accounts s ON s.id=al.student_id JOIN student_batches b ON b.code=s.class_code '
                   'LEFT JOIN placement_completions pc ON pc.student_id=s.id '
                   "WHERE al.source='intern' AND al.state='pending' AND s.status='active' ")


@router.get('/api/coordinator/alumni-requests')
def intern_requests(class_code: str, account=Depends(coordinator)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        owned_batch(cursor, class_code, account)
        cursor.execute(INTERN_REQUESTS + 'AND s.class_code=%s ORDER BY al.requested_at,s.id', (class_code,))
        return {'requests': [dict(id=row['id'], name=row['name'], email=row['email'], studentNumber=row['student_number'],
                                  classCode=row['class_code'], program=row['program'], graduationYear=row['graduation_year'],
                                  requestedAt=row['requested_at'].isoformat() + 'Z', completed=row['completed_at'] is not None)
                             for row in cursor.fetchall()]}


@router.post('/api/coordinator/alumni-requests/{student_id}/decision')
def decide_intern_request(student_id: int, body: AlumniDecision, account=Depends(coordinator)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(INTERN_REQUESTS.replace('SELECT ', 'SELECT al.state,', 1) +
                       'AND s.id=%s AND EXISTS (SELECT 1 FROM coordinator_batches o WHERE o.class_code=s.class_code AND o.coordinator_id=%s) FOR UPDATE',
                       (student_id, account['id']))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(409, 'This request was already handled or is no longer available.')
        if body.action == 'approve':
            if not finished(cursor, student_id):
                raise HTTPException(409, 'This internship is not marked complete yet. Complete it on Placements first.')
            if row['graduation_year'] > manila_year():
                raise HTTPException(409, f"{row['name']} graduates in {row['graduation_year']}. Approve the request from then on.")
        state = 'approved' if body.action == 'approve' else 'rejected'
        cursor.execute('UPDATE student_alumni SET state=%s,decided_at=UTC_TIMESTAMP(),decided_by=%s WHERE student_id=%s', (state, account['id'], student_id))
        record(cursor, row['class_code'], 'coordinator', account['id'], student_id, f'alumni-{student_id}',
               'Approved finishing intern as alumni' if state == 'approved' else 'Rejected alumni request', 'Success')
    return {'ok': True, 'state': state}
