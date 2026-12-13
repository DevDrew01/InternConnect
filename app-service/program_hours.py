"""Required internship hours per program, set by the coordinator (PLAN.md Phase 11, D18).

A coordinator reads and changes only the program of their own account. The value applies at once to every intern
of the program, including interns part-way through; hours already credited are never changed. Each change is
audited in every class of the program the coordinator runs, and the program's interns see a notification.
"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from db import database
from audit import AUDIT_INSERT
from coordinator_auth import coordinator
from localtime import local_date
from school_settings import MAX_HOURS, MIN_HOURS, default_hours

router = APIRouter()


class ProgramHours(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    requiredHours: int = Field(ge=MIN_HOURS, le=MAX_HOURS)


def describe(cursor, program):
    cursor.execute('SELECT ps.required_hours,ps.updated_at,c.name FROM program_settings ps '
                   'LEFT JOIN coordinator_accounts c ON c.id=ps.updated_by WHERE ps.program=%s', (program,))
    row = cursor.fetchone()
    return {'program': program, 'requiredHours': row['required_hours'] if row else default_hours(program),
            'defaultHours': default_hours(program), 'updatedBy': row['name'] if row else None,
            'updatedAt': local_date(row['updated_at']).isoformat() if row else None,
            'min': MIN_HOURS, 'max': MAX_HOURS}


@router.get('/api/coordinator/program-hours')
def read(account=Depends(coordinator)):
    with database() as connection:
        return describe(connection.cursor(dictionary=True), account['program'])


@router.put('/api/coordinator/program-hours')
def change(body: ProgramHours, account=Depends(coordinator)):
    program = account['program']
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        before = describe(cursor, program)['requiredHours']
        if before != body.requiredHours:
            cursor.execute('INSERT INTO program_settings (program,required_hours,updated_by,updated_at) VALUES (%s,%s,%s,UTC_TIMESTAMP()) '
                           'ON DUPLICATE KEY UPDATE required_hours=VALUES(required_hours),updated_by=VALUES(updated_by),updated_at=VALUES(updated_at)',
                           (program, body.requiredHours, account['id']))
            cursor.execute('SELECT b.code FROM student_batches b JOIN coordinator_batches o ON o.class_code=b.code '
                           'WHERE o.coordinator_id=%s AND b.program=%s', (account['id'], program))
            for row in cursor.fetchall():
                cursor.execute(AUDIT_INSERT, (row['code'], 'coordinator', account['id'], 0, 'program-hours',
                                              f'Changed required hours for {program} from {before} to {body.requiredHours}', 'Success'))
        return describe(cursor, program)
