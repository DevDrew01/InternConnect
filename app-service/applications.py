"""Applications retain the exact saved resume at submission time."""
import json
from datetime import date
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
import mysql.connector
from db import database
from student_auth import student, public_student
from partner_auth import partner
from coordinator_auth import coordinator
from alumni import INTERN_POSTING, ALUMNI_POSTING, is_alumni, is_internship, check_eligible
from resume_display import shown_bullets, verified_skills
from resume_corrections import withdrawn_lines
from managed_partners import managed_company
from audit import record
from localtime import local_date, today

router = APIRouter()
QUERY = 'SELECT a.*,s.email,s.name,s.class_code,s.student_number,b.program,c.name AS company FROM internship_applications a JOIN student_accounts s ON s.id=a.student_id JOIN student_batches b ON b.code=s.class_code JOIN companies c ON c.id=a.company_id '


def decode(value):
    return json.loads(value) if isinstance(value, str) else value


def public_application(row, withdrawn=None):
    resume = decode(row['resume_snapshot'])
    if resume is not None:
        # The copy sent keeps its verified lines; one withdrawn since then says so (PLAN.md Phase 16, step 16F).
        gone = (withdrawn or {}).get(row.get('student_id'), {})
        resume['withdrawn'] = {line: gone[line] for line in resume.get('verified') or [] if line in gone}
    return dict(id=row['id'], job=row['posting_id'], title=row['title'], company=row['company'],
                date=local_date(row['created_at']).isoformat(), status=row['status'],
                internship=bool(row['internship']), email=row['email'], name=row['name'],
                classCode=row['class_code'], program=row['program'], databaseApplication=True,
                resume=resume)


def listed(cursor):
    rows = cursor.fetchall()
    withdrawn = withdrawn_lines(cursor, [row['student_id'] for row in rows]) if rows else {}
    return {'applications': [public_application(row, withdrawn) for row in rows]}


class Apply(BaseModel):
    postingId: str = Field(min_length=1, max_length=64)


@router.post('/api/student/applications', status_code=201)
def apply(body: Apply, account=Depends(student)):
    try:
        with database() as connection:
            cursor = connection.cursor(dictionary=True)
            # Serialize concurrent applications from this student.
            cursor.execute('SELECT id FROM student_accounts WHERE id=%s FOR UPDATE', (account['id'],))
            cursor.fetchone()
            cursor.execute((ALUMNI_POSTING if is_alumni(account) else INTERN_POSTING) + ' AND p.id=%s FOR UPDATE', (account['class_code'], body.postingId))
            posting = cursor.fetchone()
            if not posting or posting['status'] != 'open':
                raise HTTPException(400, 'This posting is no longer available.')
            job = decode(posting['payload'])
            if job.get('deadlineISO') and date.fromisoformat(job['deadlineISO']) < today():
                raise HTTPException(400, 'The application deadline has passed.')
            check_eligible(account, job['type'])
            internship = is_internship(job['type'])
            if internship:
                cursor.execute("SELECT id FROM internship_applications WHERE student_id=%s AND internship=1 AND status IN ('Pending','Accepted') LIMIT 1", (account['id'],))
                if cursor.fetchone():
                    raise HTTPException(409, 'You already have an active internship application.')
            cursor.execute('SELECT payload FROM student_resumes WHERE account_id=%s', (account['id'],))
            saved = cursor.fetchone()
            resume = decode(saved['payload']) if saved else None
            if not resume or not resume.get('savedAt') or not resume.get('hard'):
                raise HTTPException(400, 'Save your resume with at least one technical skill before applying.')
            shown, approved = shown_bullets(cursor, account['id'])   # the intern's choice of lines (PLAN.md Phase 16, step 16H)
            snapshot = dict(resume, profile=public_student(account), verified=[item['text'] for item in shown], verifiedTotal=approved)
            if not internship:   # Stage 2: a job application is ranked on both sections (PLAN.md row 20)
                snapshot['verifiedSkills'] = verified_skills(shown)
            cursor.execute("INSERT INTO internship_applications (student_id,posting_id,company_id,title,internship,resume_snapshot,status,created_at,updated_at) VALUES (%s,%s,%s,%s,%s,%s,'Pending',UTC_TIMESTAMP(),UTC_TIMESTAMP())", (account['id'], body.postingId, posting['company_id'], job['title'], internship, json.dumps(snapshot)))
            record(cursor, account['class_code'], 'student', account['id'], account['id'], f'application-{cursor.lastrowid}', f"Applied to {job['title']}")
    except mysql.connector.IntegrityError as error:
        if error.errno == 1062:
            raise HTTPException(409, 'You already applied to this posting.') from None
        raise
    return {'ok': True}


@router.get('/api/student/applications')
def mine(account=Depends(student)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(QUERY + 'WHERE a.student_id=%s ORDER BY a.created_at,a.id', (account['id'],))
        return listed(cursor)


@router.get('/api/partner/applications')
def company_applications(account=Depends(partner)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(QUERY + 'WHERE a.company_id=%s ORDER BY a.created_at,a.id', (account['company_id'],))
        return listed(cursor)


@router.get('/api/coordinator/applications')
def batch_applications(account=Depends(coordinator)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(QUERY + 'JOIN coordinator_batches o ON o.class_code=s.class_code WHERE o.coordinator_id=%s ORDER BY a.created_at,a.id', (account['id'],))
        return listed(cursor)


class Status(BaseModel):
    status: str = Field(pattern=r'^(Pending|Accepted|Not Selected)$')


def save_decision(cursor, application_id, current, status):
    """Accepted and Not Selected are final, whoever records them. The application row is already locked."""
    if current != 'Pending' and status != current:
        raise HTTPException(409, 'This application already has a final decision. Refresh to see its status.')
    cursor.execute('UPDATE internship_applications SET status=%s,updated_at=UTC_TIMESTAMP() WHERE id=%s', (status, application_id))


@router.put('/api/partner/applications/{application_id}')
def decide(application_id: int, body: Status, account=Depends(partner)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT a.id,a.status,a.student_id,s.class_code FROM internship_applications a JOIN student_accounts s ON s.id=a.student_id '
                       'WHERE a.id=%s AND a.company_id=%s FOR UPDATE', (application_id, account['company_id']))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(404, 'Application not found.')
        save_decision(cursor, application_id, row['status'], body.status)
        if row['status'] != body.status:
            record(cursor, row['class_code'], 'partner', account['id'], row['student_id'], f'application-{application_id}', f'Set the application to {body.status}')
    return {'ok': True}


@router.put('/api/coordinator/applications/{application_id}')
def decide_for_company(application_id: int, body: Status, account=Depends(coordinator)):
    """The coordinator records the decision of a company that has no account."""
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT a.status,a.company_id,a.student_id FROM internship_applications a JOIN student_accounts s ON s.id=a.student_id '
                       'JOIN coordinator_batches o ON o.class_code=s.class_code WHERE a.id=%s AND o.coordinator_id=%s FOR UPDATE', (application_id, account['id']))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(404, 'Application not found.')
        company = managed_company(cursor, row['company_id'], account)
        save_decision(cursor, application_id, row['status'], body.status)
        if row['status'] != body.status:
            record(cursor, company['class_code'], 'coordinator', account['id'], row['student_id'], f'application-{application_id}', f'Recorded {body.status} for {company["name"]}')
    return {'ok': True}
