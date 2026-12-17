"""Records kept 5 years after an intern graduates, then their personal data removed (D8, PLAN.md Phase 13D, row 32).

Run on the server by `manage.py retention` (a list only) and `manage.py retention --apply` (monthly, from cron).

The graduation date is the later of an approved alumni graduation year (31 December of that year) and the date the
coordinator marked the placement complete. An intern with neither is never due. When an intern is due, in one
transaction per intern:
- the account keeps its row (other records point at it) but loses its name, emails, student number, photo and password;
- free text the intern wrote (reports, resume, resume lines, correction messages) and every file (time-in photos,
  exact locations, letters, scans, resume codes, application copies) is emptied;
- counts stay: hours, attendance decisions, application and placement statuses, so the class's numbers do not change;
- the audit trail keeps every entry; the intern's name inside an entry becomes "Former intern";
- one audit entry records the removal, and `retention_removals` keeps the intern id and the dates.

`--photos-older-than DAYS` also removes time-in photos and exact locations older than DAYS from everyone's attendance
(the school's data protection officer chooses DAYS; nothing is removed early by default)."""
from datetime import date, timedelta
import json
import secrets

import school_settings
from audit import record
from localtime import today
from security import hash_password

YEARS = school_settings.SCHOOL['retentionYears']   # years after graduation (assets/school.json, default 5)
FORMER = 'Former intern'
REMOVED_FILE = json.dumps({'name': 'removed', 'data': ''})
LOCATION_KEYS = ('photoIn', 'photoOut', 'lat', 'lng', 'latOut', 'lngOut', 'captureCode')

GRADUATION_QUERY = (
    "SELECT s.id,s.class_code,s.name,s.email,s.school_email,s.personal_email,"
    "al.graduation_year,pc.completed_at FROM student_accounts s "
    "LEFT JOIN student_alumni al ON al.student_id=s.id AND al.state='approved' "
    "LEFT JOIN placement_completions pc ON pc.student_id=s.id "
    "LEFT JOIN retention_removals r ON r.student_id=s.id WHERE r.student_id IS NULL")


def graduated_on(row):
    """The later known graduation date of an intern, or None."""
    dates = []
    if row.get('graduation_year'):
        dates.append(date(int(row['graduation_year']), 12, 31))
    if row.get('completed_at'):
        completed = row['completed_at']
        dates.append(completed.date() if hasattr(completed, 'date') else completed)
    return max(dates) if dates else None


def due_on(graduated):
    try:
        return graduated.replace(year=graduated.year + YEARS)
    except ValueError:   # 29 February
        return graduated.replace(year=graduated.year + YEARS, day=28)


def due(cursor, on=None):
    """Interns whose records are due for removal on this date (Philippine date by default)."""
    on = on or today()
    cursor.execute(GRADUATION_QUERY)
    found = []
    for row in cursor.fetchall():
        graduated = graduated_on(row)
        if graduated and due_on(graduated) <= on:
            found.append(dict(row, graduated=graduated))
    return found


def undated(cursor):
    """How many interns kept so far have no graduation date (never due until one is recorded)."""
    cursor.execute(GRADUATION_QUERY)
    return sum(graduated_on(row) is None for row in cursor.fetchall())


def _strip(payload, keys):
    value = json.loads(payload) if isinstance(payload, (str, bytes)) else (payload or {})
    if not isinstance(value, dict):
        return None
    changed = any(key in value for key in keys)
    for key in keys:
        value.pop(key, None)
    return json.dumps(value) if changed else None


def remove_student(cursor, student):
    """Remove one intern's personal data. Needs a dictionary cursor, inside a transaction."""
    sid, old_name = student['id'], student['name']
    cursor.execute('SELECT id FROM student_accounts WHERE id=%s FOR UPDATE', (sid,))
    if not cursor.fetchone():
        return False
    cursor.execute('INSERT INTO retention_removals (student_id,graduated_on,removed_at) VALUES (%s,%s,UTC_TIMESTAMP())',
                   (sid, student['graduated']))
    cursor.execute("UPDATE student_accounts SET name=%s,email=%s,password_hash=%s,student_number='',school_email='',"
                   "personal_email='',avatar='',status='removed' WHERE id=%s",
                   (FORMER, f'removed-{sid}@removed.invalid', hash_password(secrets.token_urlsafe(32)), sid))
    cursor.execute('DELETE FROM student_sessions WHERE account_id=%s', (sid,))
    emails = tuple({value for value in (student['email'], student['school_email'], student['personal_email']) if value})
    if emails:
        cursor.execute(f"DELETE FROM email_codes WHERE email IN ({','.join(['%s'] * len(emails))})", emails)
    cursor.execute("UPDATE student_resumes SET payload='{}' WHERE account_id=%s", (sid,))
    cursor.execute("UPDATE internship_applications SET resume_snapshot='{}' WHERE student_id=%s", (sid,))
    cursor.execute('UPDATE official_placements SET endorsement=%s,acceptance=%s WHERE student_id=%s', (REMOVED_FILE, REMOVED_FILE, sid))
    cursor.execute("UPDATE vault_letters SET payload=%s,history='[]' WHERE student_id=%s", (REMOVED_FILE, sid))
    cursor.execute('SELECT work_date,payload,note FROM student_attendance WHERE student_id=%s', (sid,))
    for row in cursor.fetchall():
        payload = _strip(row['payload'], LOCATION_KEYS)
        note = _strip(row['note'], ('reason',)) if row['note'] else None
        if payload or note:
            cursor.execute('UPDATE student_attendance SET payload=COALESCE(%s,payload),note=COALESCE(%s,note) WHERE student_id=%s AND work_date=%s',
                           (payload, note, sid, row['work_date']))
    cursor.execute('SELECT work_date,note FROM attendance_absences WHERE student_id=%s AND note IS NOT NULL', (sid,))
    for row in cursor.fetchall():
        note = _strip(row['note'], ('reason',))
        if note:
            cursor.execute('UPDATE attendance_absences SET note=%s WHERE student_id=%s AND work_date=%s', (note, sid, row['work_date']))
    cursor.execute("UPDATE narrative_reports SET raw='',bullet='' WHERE student_id=%s", (sid,))
    cursor.execute("UPDATE resume_bullets SET source_text='',draft='',final_text='' WHERE student_id=%s", (sid,))
    cursor.execute("UPDATE resume_skipped SET source_text='' WHERE student_id=%s", (sid,))
    cursor.execute("UPDATE resume_correction_requests SET message='' WHERE student_id=%s", (sid,))
    cursor.execute("UPDATE resume_codes SET bullet_lines='[]',withdrawn_at=COALESCE(withdrawn_at,UTC_TIMESTAMP()) WHERE student_id=%s", (sid,))
    if old_name and len(old_name.strip()) >= 3 and old_name != FORMER:   # a very short name could match inside other words
        cursor.execute('UPDATE audit_events SET action=REPLACE(action,%s,%s) WHERE class_code=%s AND subject_id=%s',
                       (old_name, FORMER, student['class_code'], sid))
    record(cursor, student['class_code'], 'system', 0, sid, f'retention-{sid}',
           f'Removed personal data of a former intern ({YEARS} years after graduation on {student["graduated"].isoformat()})')
    return True


def remove_old_photos(cursor, days, on=None):
    """Remove time-in photos and exact locations older than `days` from every intern. Returns the rows changed."""
    cutoff = (on or today()) - timedelta(days=days)
    cursor.execute('SELECT student_id,work_date,payload FROM student_attendance WHERE work_date<%s', (cutoff,))
    changed = 0
    for row in cursor.fetchall():
        payload = _strip(row['payload'], LOCATION_KEYS)
        if payload:
            cursor.execute('UPDATE student_attendance SET payload=%s WHERE student_id=%s AND work_date=%s',
                           (payload, row['student_id'], row['work_date']))
            changed += 1
    return changed


def removed_ids(cursor, student_ids=None):
    """Interns whose data was removed for retention (the resume integrity check leaves them out)."""
    if student_ids is not None:
        if not student_ids:
            return set()
        ids = tuple(student_ids)
        cursor.execute(f"SELECT student_id FROM retention_removals WHERE student_id IN ({','.join(['%s'] * len(ids))})", ids)
    else:
        cursor.execute('SELECT student_id FROM retention_removals')
    return {row['student_id'] if isinstance(row, dict) else row[0] for row in cursor.fetchall()}
