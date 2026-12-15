"""Server-recorded activity; clients cannot create or rewrite audit entries."""
import re
from datetime import timedelta
from fastapi import APIRouter, Depends
from db import database
from coordinator_auth import coordinator

router = APIRouter()


def short_hashes(action):
    """The stored entry keeps the whole hash; the screen shows its first characters."""
    return re.sub(r'\[sha256:([0-9a-f]{12})[0-9a-f]{52}\]', r'[sha256:\1…]', action)


def resource_label(resource_id):
    value=str(resource_id)
    if value.startswith('letter-'):
        return 'Letter '+value[7:]
    if value.startswith('moa-'):
        return 'MOA '+value[4:]
    if value.startswith('company-'):
        return 'Company '+value[8:]
    if value.startswith('application-'):
        return 'Application '+value[12:]
    if value.startswith('attendance-'):
        return 'Attendance '+value[11:]
    if value.startswith('holiday-'):
        return 'Holiday '+value[8:]
    if value.startswith('placement-'):
        return 'Placement '+value[10:]
    if value.startswith('account-'):
        return 'Account '+value[8:]
    if value.startswith('alumni-'):
        return 'Alumni '+value[7:]
    if value.startswith('coordinator-'):
        return 'Coordinator '+value[12:]
    if value.startswith('resume-code-'):
        return 'Resume code '+value[12:]
    if value=='resume-display':
        return 'Resume lines shown'
    if value=='resume':
        return 'Resume'
    if value=='program-hours':
        return 'Required hours'
    if value.startswith('student-'):
        return 'Intern sign-up '+value[8:]
    if value.startswith('partner-'):
        return 'Partner sign-up '+value[8:]
    if value.startswith('batch-'):
        return 'Class '+value[6:]
    if value.startswith('post-'):
        return 'Posting '+value[5:13]
    return 'Task '+value


AUDIT_INSERT=('INSERT INTO audit_events (class_code,actor_role,actor_id,subject_id,resource_id,action,status,created_at) '
              'VALUES (%s,%s,%s,%s,%s,%s,%s,UTC_TIMESTAMP())')


def record(cursor, class_code, role, actor_id, subject_id, resource_id, action, status='Success'):
    """One entry written with the caller's cursor, so a failed audit write rolls the change back too."""
    cursor.execute(AUDIT_INSERT, (class_code, role, actor_id, subject_id or 0, str(resource_id)[:64], str(action)[:200], status))


def record_attendance(cursor, class_code, role, actor_id, student_id, work_date, action, status='Success'):
    # Same transaction as the attendance change: a failed audit write rolls the change back too.
    cursor.execute(AUDIT_INSERT, (class_code, role, actor_id, student_id, 'attendance-'+str(work_date), action, status))


def record_batch_event(cursor, class_code, coordinator_id, resource_id, action, status='Success'):
    # Batch-wide events (holidays) have no single student, so the subject id is 0.
    cursor.execute(AUDIT_INSERT, (class_code, 'coordinator', coordinator_id, 0, resource_id, action, status))


def record_report(cursor, task_id, role, account_id, student_id, action):
    # Use the workflow transaction: a failed audit write rolls back the action too.
    cursor.execute('INSERT INTO audit_events (class_code,actor_role,actor_id,subject_id,resource_id,action,status,created_at) SELECT class_code,%s,%s,%s,id,%s,%s,UTC_TIMESTAMP() FROM classwork_tasks WHERE id=%s',
                   (role, account_id, student_id, action, 'Success', task_id))


@router.get('/api/coordinator/audit')
def activity(class_code: str, account=Depends(coordinator)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT e.* FROM audit_events e WHERE e.class_code=%s AND EXISTS (SELECT 1 FROM coordinator_batches o WHERE o.class_code=e.class_code AND o.coordinator_id=%s) ORDER BY e.id DESC LIMIT 500',
                       (class_code, account['id']))
        return {'entries': [dict(id=row['id'], at=(row['created_at']+timedelta(hours=8)).strftime('%Y-%m-%d %H:%M:%S'),
                    user=row['actor_role'].title()+' #'+str(row['actor_id']),
                    action=short_hashes(row['action'])+' · '+resource_label(row['resource_id'])+(' · Student #'+str(row['subject_id']) if row['subject_id'] else ''),
                    status=row['status']) for row in cursor.fetchall()]}
