"""Graduates ask for an alumni account; their coordinator checks school records and approves (PLAN.md Phase 7A/7B).

A person is alumni only when their student_alumni row is approved. The account itself stays an ordinary student
account, so sign-in works as before and old records stay readable.
"""
from datetime import date
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, field_validator
import mysql.connector
from db import database
from security import hash_password
from student_auth import StudentRegistration, student, signup_rate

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
