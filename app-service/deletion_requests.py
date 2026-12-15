"""Alumni ask to delete their data; their coordinator approves or holds the request (PLAN.md row 34, D8).

Approving deletes the profile, resume and job-matching data at once: the self-declared resume, its photo and personal
email, the lines chosen for the resume, resume codes, and the resume copies of applications that did not become the
placement. The account is closed (status 'deleted') and its sessions end. The OJT record (name, school email, hours,
attendance, approved reports, signed scans, the placement) stays read-only until 5 years after graduation, when
retention.py removes the rest. A hold needs a reason, which the alumnus sees. An internship that was started must be
marked complete first, so the record that is kept is whole.

Table `data_deletion_requests` (needs `manage.py init`)."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from audit import record
from coordinator_auth import coordinator, owned_batch
from db import database
from retention import due_on, graduated_on
from student_auth import plain_text, student

router = APIRouter()

INCOMPLETE = 'Internship not marked complete'
OPEN_STATES = ('pending', 'held')

REQUEST_QUERY = (
    'SELECT s.id,s.name,s.email,s.student_number,s.class_code,s.status,d.state,d.hold_reason,d.requested_at,d.held_at,d.processed_at,'
    'al.graduation_year,pc.completed_at,(op.student_id IS NOT NULL) AS placed '
    'FROM data_deletion_requests d JOIN student_accounts s ON s.id=d.student_id '
    "LEFT JOIN student_alumni al ON al.student_id=s.id AND al.state='approved' "
    'LEFT JOIN placement_completions pc ON pc.student_id=s.id '
    'LEFT JOIN official_placements op ON op.student_id=s.id ')


class DeletionDecision(BaseModel):
    model_config = ConfigDict(extra='forbid')
    action: str = Field(pattern=r'^(approve|hold|resume)$')
    reason: str = Field(default='', max_length=300)

    @field_validator('reason')
    @classmethod
    def no_markup(cls, value):
        return plain_text(value.strip())


def stamp(value):
    return value.isoformat() + 'Z' if value else None


def keep_until(row):
    graduated = graduated_on(row)
    return due_on(graduated).isoformat() if graduated else None


def gaps(row):
    return [INCOMPLETE] if row['placed'] and not row['completed_at'] else []


def view(row):
    return dict(studentId=row['id'], name=row['name'], email=row['email'], studentNumber=row['student_number'], classCode=row['class_code'],
                state=row['state'], holdReason=row['hold_reason'], requestedAt=stamp(row['requested_at']), heldAt=stamp(row['held_at']),
                processedAt=stamp(row['processed_at']), keepUntil=keep_until(row), gaps=gaps(row))


@router.get('/api/student/deletion-request')
def own_request(account=Depends(student)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(REQUEST_QUERY + 'WHERE s.id=%s', (account['id'],))
        row = cursor.fetchone()
        if row:
            return {'request': view(row), 'keepUntil': keep_until(row)}
        cursor.execute("SELECT al.graduation_year,pc.completed_at FROM student_accounts s LEFT JOIN student_alumni al ON al.student_id=s.id AND al.state='approved' "
                       'LEFT JOIN placement_completions pc ON pc.student_id=s.id WHERE s.id=%s', (account['id'],))
        return {'request': None, 'keepUntil': keep_until(cursor.fetchone() or {})}


@router.post('/api/student/deletion-request', status_code=201)
def ask(account=Depends(student)):
    if account.get('alumni_state') != 'approved':
        raise HTTPException(403, 'Data deletion requests are for alumni. Ask your coordinator for alumni status first.')
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT id FROM student_accounts WHERE id=%s FOR UPDATE', (account['id'],))   # one request at a time
        cursor.fetchone()
        cursor.execute('SELECT state FROM data_deletion_requests WHERE student_id=%s', (account['id'],))
        if cursor.fetchone():
            raise HTTPException(409, 'You already asked. Your coordinator decides the request.')
        cursor.execute("INSERT INTO data_deletion_requests (student_id,state,hold_reason,requested_at) VALUES (%s,'pending','',UTC_TIMESTAMP())", (account['id'],))
        record(cursor, account['class_code'], 'student', account['id'], account['id'], f"deletion-{account['id']}", 'Asked to delete their profile, resume and job-matching data')
    return {'ok': True, 'state': 'pending'}


@router.get('/api/coordinator/deletion-requests')
def class_requests(class_code: str, account=Depends(coordinator)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        owned_batch(cursor, class_code, account)
        cursor.execute(REQUEST_QUERY + 'WHERE s.class_code=%s ORDER BY d.requested_at,s.id', (class_code,))
        return {'requests': [view(row) for row in cursor.fetchall()]}


def delete_profile(cursor, student_id):
    """Delete the profile, resume and job-matching data; the OJT record stays until retention removes it."""
    cursor.execute("UPDATE student_accounts SET avatar='',personal_email='',status='deleted' WHERE id=%s", (student_id,))
    cursor.execute('DELETE FROM student_sessions WHERE account_id=%s', (student_id,))
    cursor.execute("UPDATE student_resumes SET payload='{}' WHERE account_id=%s", (student_id,))
    cursor.execute('DELETE FROM resume_bullet_display WHERE student_id=%s', (student_id,))
    cursor.execute("UPDATE resume_codes SET bullet_lines='[]',withdrawn_at=COALESCE(withdrawn_at,UTC_TIMESTAMP()) WHERE student_id=%s", (student_id,))
    cursor.execute("UPDATE internship_applications SET resume_snapshot='{}' WHERE student_id=%s "
                   'AND id NOT IN (SELECT application_id FROM official_placements WHERE student_id=%s)', (student_id, student_id))


@router.post('/api/coordinator/deletion-requests/{student_id}/decision')
def decide(student_id: int, body: DeletionDecision, account=Depends(coordinator)):
    reason = body.reason
    if body.action == 'hold' and not reason:
        raise HTTPException(400, 'Add a reason for the hold. The alumnus sees it.')
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(REQUEST_QUERY + 'WHERE s.id=%s AND EXISTS (SELECT 1 FROM coordinator_batches o WHERE o.class_code=s.class_code AND o.coordinator_id=%s) '
                       'FOR UPDATE', (student_id, account['id']))
        row = cursor.fetchone()
        if not row or row['state'] not in OPEN_STATES:
            raise HTTPException(409, 'This request was already handled or is no longer available.')
        if body.action == 'resume' and row['state'] != 'held':
            raise HTTPException(409, 'This request is not on hold.')
        if body.action == 'hold':
            cursor.execute("UPDATE data_deletion_requests SET state='held',hold_reason=%s,held_at=UTC_TIMESTAMP(),decided_by=%s WHERE student_id=%s",
                           (reason, account['id'], student_id))
            action, state = f'Put the data deletion request on hold: {reason}', 'held'
        elif body.action == 'resume':
            cursor.execute("UPDATE data_deletion_requests SET state='pending',hold_reason='',held_at=NULL,decided_by=%s WHERE student_id=%s",
                           (account['id'], student_id))
            action, state = 'Removed the hold on the data deletion request', 'pending'
        else:
            if gaps(row):
                raise HTTPException(409, 'Complete the internship on Placements first, so the kept OJT record is whole.')
            delete_profile(cursor, student_id)
            cursor.execute("UPDATE data_deletion_requests SET state='processed',processed_at=UTC_TIMESTAMP(),decided_by=%s WHERE student_id=%s",
                           (account['id'], student_id))
            keep = keep_until(row)
            action = 'Deleted the profile, resume and job-matching data' + (f' (OJT record kept until {keep})' if keep else '')
            state = 'processed'
        record(cursor, row['class_code'], 'coordinator', account['id'], student_id, f'deletion-{student_id}', action[:200],
               'Hold' if state == 'held' else 'Deleted' if state == 'processed' else 'Success')
    return {'ok': True, 'state': state}
