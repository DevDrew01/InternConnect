"""Tamper evidence for approved resume bullets (thesis: content hash plus audit log).

When a bullet is approved, a SHA-256 hash of what was stored is saved beside it and written to the audit trail.
A check recomputes the hash: a bullet that was changed, added or removed outside the app no longer matches, is
reported and is kept off the resume. This reveals changes; it does not prevent them, and someone able to rewrite
the bullet, its seal and the audit entry together could still hide one.
"""
import hashlib
import json
import re
from audit import record_report

FIELDS = 'id,student_id,task_id,report_version,position,source_text,final_text,skills,status,decided_by,decided_at'
LOG_PATTERN = 'Resume bullet #%[sha256:%'          # SQL LIKE
LOG_ENTRY = re.compile(r'Resume bullet #(\d+) [^\[]*\[sha256:([0-9a-f]{64})\]')


def content_hash(row):
    """SHA-256 of an approved bullet as stored: its words, where they came from and who approved them when."""
    skills = row['skills']
    content = {'bullet': row['id'], 'student': row['student_id'], 'task': row['task_id'], 'reportVersion': row['report_version'],
               'position': row['position'], 'source': row['source_text'], 'text': row['final_text'],
               'skills': json.loads(skills) if isinstance(skills, str) else skills,
               'decidedBy': row['decided_by'], 'decidedAt': row['decided_at'].isoformat() if row['decided_at'] else None}
    return hashlib.sha256(json.dumps(content, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')).hexdigest()


def seal(cursor, bullet_id, action, role, actor_id):
    """Hash the stored bullet, keep the hash and write it to the audit trail, all in the caller's transaction."""
    cursor.execute(f'SELECT {FIELDS} FROM resume_bullets WHERE id=%s', (bullet_id,))
    row = cursor.fetchone()
    digest = content_hash(row)
    cursor.execute('INSERT INTO resume_bullet_seals (bullet_id,student_id,task_id,content_hash,sealed_at) VALUES (%s,%s,%s,%s,UTC_TIMESTAMP())',
                   (bullet_id, row['student_id'], row['task_id'], digest))
    record_report(cursor, row['task_id'], role, actor_id, row['student_id'], f'Resume bullet #{bullet_id} {action} [sha256:{digest}]')


def _state(row, sealed, logged):
    if row is None or row['status'] != 'Approved':
        return 'missing'                      # sealed once, now deleted or no longer approved
    if sealed is None:
        return 'seal removed' if logged else 'unsealed'
    if content_hash(row) != sealed['content_hash']:
        return 'changed'
    return 'intact' if logged == {sealed['content_hash']} else 'log mismatch'


def check(cursor, student_ids):
    """Every bullet of these students that is approved, sealed or logged, with its state. Needs a dictionary cursor.

    Returns [{'bulletId', 'studentId', 'taskId', 'state', 'row'}]; 'row' is None when the bullet is gone."""
    if not student_ids:
        return []
    ids, marks = tuple(student_ids), ','.join(['%s'] * len(student_ids))
    cursor.execute(f'SELECT {FIELDS} FROM resume_bullets WHERE student_id IN ({marks})', ids)
    rows = {row['id']: row for row in cursor.fetchall()}
    cursor.execute(f'SELECT bullet_id,student_id,task_id,content_hash FROM resume_bullet_seals WHERE student_id IN ({marks})', ids)
    seals = {item['bullet_id']: item for item in cursor.fetchall()}
    cursor.execute(f'SELECT subject_id,resource_id,action FROM audit_events WHERE subject_id IN ({marks}) AND action LIKE %s', ids + (LOG_PATTERN,))
    logged, origin = {}, {}
    for event in cursor.fetchall():
        match = LOG_ENTRY.match(event['action'])
        if match:
            bullet_id = int(match.group(1))
            logged.setdefault(bullet_id, set()).add(match.group(2))
            origin[bullet_id] = (event['subject_id'], event['resource_id'])
    wanted = {number for number, row in rows.items() if row['status'] == 'Approved'} | set(seals) | set(logged)
    results = []
    for number in sorted(wanted):
        row, sealed = rows.get(number), seals.get(number)
        student, task = ((row['student_id'], row['task_id']) if row else
                         (sealed['student_id'], sealed['task_id']) if sealed else origin[number])
        results.append({'bulletId': number, 'studentId': student, 'taskId': task, 'row': row,
                        'state': _state(row, sealed, logged.get(number, set()))})
    return results


def all_students(cursor):
    cursor.execute('SELECT student_id FROM resume_bullets UNION SELECT student_id FROM resume_bullet_seals '
                   'UNION SELECT subject_id FROM audit_events WHERE action LIKE %s', (LOG_PATTERN,))
    return sorted(row['student_id'] for row in cursor.fetchall())


def seal_unsealed(cursor):
    """One-time step for bullets approved before sealing existed. Bullets that were ever sealed are left alone,
    so this cannot be used to re-seal changed text. Returns the bullet ids sealed."""
    waiting = [item['bulletId'] for item in check(cursor, all_students(cursor)) if item['state'] == 'unsealed']
    for bullet_id in waiting:
        seal(cursor, bullet_id, 'sealed after approval', 'administrator', 0)
    return waiting
