"""Placement statuses proven by signed documents (thesis: Applied, Endorsed, Accepted, Deployed, Hours Complete, Completed).

A status is worked out from what is on record, so it cannot be set without its evidence: a signed scan counts
once the coordinator uploaded it or verified the partner's upload. Only Completed is stored, because it is the
coordinator's own decision, and it is refused until the hours and both signed scans are there.
"""
import json
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
import mysql.connector
from db import database
from coordinator_auth import coordinator
from audit import AUDIT_INSERT
from managed_partners import IS_MANAGED
from localtime import local_date
from school_settings import SCHOOL, hours_by_class

router = APIRouter()
REQUIRED_HOURS = SCHOOL['requiredHours']   # school-wide default; each program's value comes from hours_by_class

NEEDS = {'endorsement': 'verified endorsement letter', 'acceptance': 'verified acceptance letter',
         'dtr': 'verified signed DTR', 'evaluation': 'verified supervisor evaluation'}


def credited(item, review):
    """Hours one clock record counts for: none when rejected, or flagged and not yet accepted."""
    if review == 'rejected' or (item['status'] in ('Flagged', 'Outside schedule') and review != 'accepted'):
        return 0
    return item['hours']


def _in_list(ids):
    return ','.join(['%s'] * len(ids))


def credited_hours(cursor, student_ids):
    """{student id: credited hours}. Needs a dictionary cursor."""
    if not student_ids:
        return {}
    cursor.execute(f'SELECT student_id,payload,review FROM student_attendance WHERE student_id IN ({_in_list(student_ids)})', tuple(student_ids))
    hours = {}
    for row in cursor.fetchall():
        item = json.loads(row['payload']) if isinstance(row['payload'], str) else row['payload']
        hours[row['student_id']] = round(hours.get(row['student_id'], 0) + credited(item, row['review']), 2)
    return hours


def verified_documents(cursor, student_ids):
    """{(company id, student id): kinds of signed scans that count}. Needs a dictionary cursor."""
    if not student_ids:
        return {}
    cursor.execute('SELECT d.company_id,d.student_id,d.kind,d.owner_role,v.verified_at FROM vault_letters d '
                   'LEFT JOIN vault_verifications v ON v.letter_id=d.id AND v.version=d.version '
                   f'WHERE d.student_id IN ({_in_list(student_ids)})', tuple(student_ids))
    found = {}
    for row in cursor.fetchall():
        if row['owner_role'] == 'coordinator' or row['verified_at'] is not None:
            found.setdefault((row['company_id'], row['student_id']), set()).add(row['kind'])
    return found


def stage_before_deployment(application_status, documents, managed=False):
    """(status, what is still needed to deploy). Each step needs its own signed scan."""
    missing = [NEEDS[kind] for kind in ('endorsement', 'acceptance') if kind not in documents]
    if application_status != 'Accepted':
        # A company without an account cannot answer here; the coordinator records its decision.
        missing.append("the company's acceptance, recorded by the coordinator" if managed else 'partner acceptance of the application')
    if 'endorsement' not in documents:
        return 'Applied', missing
    return ('Accepted', []) if not missing else ('Endorsed', missing)


def stage_after_deployment(completed, hours, documents, required=REQUIRED_HOURS):
    """(status, what is still needed for the next status). `required` is the program's required hours."""
    if completed:
        return 'Completed', []
    missing = [] if hours >= required else [f'{required} credited hours']
    if 'dtr' not in documents:
        missing.append(NEEDS['dtr'])
    if missing:
        return 'Deployed', missing
    return 'Hours complete', [] if 'evaluation' in documents else [NEEDS['evaluation']]


def deployed_progress(cursor, rows):
    """{student id: dict(status, missing, hours, requiredHours, documents, completedAt)} for official placement rows (with class_code)."""
    ids = [row['student_id'] for row in rows]
    if not ids:
        return {}
    hours, documents = credited_hours(cursor, ids), verified_documents(cursor, ids)
    required = hours_by_class(cursor, [row.get('class_code') for row in rows])
    cursor.execute(f'SELECT student_id,completed_at FROM placement_completions WHERE student_id IN ({_in_list(ids)})', tuple(ids))
    completed = {row['student_id']: row['completed_at'] for row in cursor.fetchall()}
    progress = {}
    for row in rows:
        number = row['student_id']
        mine = documents.get((row['company_id'], number), set())
        needed = required.get(row.get('class_code'), REQUIRED_HOURS)
        status, missing = stage_after_deployment(number in completed, hours.get(number, 0), mine, needed)
        progress[number] = dict(status=status, missing=missing, hours=hours.get(number, 0), requiredHours=needed, documents=sorted(mine),
                                completedAt=local_date(completed[number]).isoformat() if number in completed else None)
    return progress


OPEN_APPLICATIONS = ('SELECT a.id,a.status,a.student_id,a.company_id,a.title,s.email,s.name,s.student_number,s.class_code,c.name AS company,'
                     f'{IS_MANAGED} AS managed '
                     'FROM internship_applications a JOIN student_accounts s ON s.id=a.student_id JOIN companies c ON c.id=a.company_id '
                     'LEFT JOIN official_placements p ON p.student_id=a.student_id ')


def pipeline(cursor, scope, args):
    """Where each not yet deployed intern stands. `scope` is a join and WHERE clause limiting whose applications are read."""
    cursor.execute(OPEN_APPLICATIONS + scope + " AND a.internship=1 AND a.status IN ('Pending','Accepted') AND p.student_id IS NULL "
                   'ORDER BY a.created_at,a.id', args)
    latest = {row['student_id']: row for row in cursor.fetchall()}
    documents = verified_documents(cursor, sorted(latest))
    result = []
    for row in latest.values():
        mine = documents.get((row['company_id'], row['student_id']), set())
        managed = bool(row.get('managed'))
        status, missing = stage_before_deployment(row['status'], mine, managed)
        result.append(dict(email=row['email'], applicationId=row['id'], company=row['company'], status=status, missing=missing,
                           partnerAccepted=row['status'] == 'Accepted', managed=managed, documents=sorted(mine)))
    return result


class Completion(BaseModel):
    email: str = Field(min_length=3, max_length=254)


@router.post('/api/coordinator/placements/complete', status_code=201)
def complete(body: Completion, account=Depends(coordinator)):
    try:
        with database() as connection:
            cursor = connection.cursor(dictionary=True)
            cursor.execute('SELECT p.student_id,a.company_id,s.class_code FROM official_placements p '
                           'JOIN internship_applications a ON a.id=p.application_id JOIN student_accounts s ON s.id=p.student_id '
                           'JOIN coordinator_batches o ON o.class_code=s.class_code WHERE s.email=%s AND o.coordinator_id=%s FOR UPDATE',
                           (body.email.strip().lower(), account['id']))
            placement = cursor.fetchone()
            if not placement:
                raise HTTPException(404, 'Deployed intern not found in your classes.')
            progress = deployed_progress(cursor, [placement])[placement['student_id']]
            if progress['status'] == 'Completed':
                raise HTTPException(409, 'This internship is already marked completed.')
            if progress['missing']:
                raise HTTPException(409, 'Not ready to complete. Still needed: ' + ', '.join(progress['missing']) + '.')
            student = placement['student_id']
            cursor.execute('INSERT INTO placement_completions (student_id,completed_by,completed_at) VALUES (%s,%s,UTC_TIMESTAMP())',
                           (student, account['id']))
            cursor.execute(AUDIT_INSERT, (placement['class_code'], 'coordinator', account['id'], student, f'placement-{student}',
                                          'Marked internship completed', 'Success'))
    except mysql.connector.IntegrityError as error:
        if error.errno == 1062:
            raise HTTPException(409, 'This internship is already marked completed.') from None
        raise
    return {'ok': True}
