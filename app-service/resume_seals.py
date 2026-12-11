"""Tamper evidence for approved resume bullets (thesis: content hash plus audit log).

When a bullet is approved, a SHA-256 hash of what was stored is saved beside it and written to the audit trail.
A check recomputes the hash: a bullet that was changed, added or removed outside the app no longer matches, is
reported and is kept off the resume. This reveals changes; it does not prevent them, and someone able to rewrite
the bullet, its seal and the audit entry together could still hide one.

Since step 16F a coordinator may withdraw or replace an approved bullet. The bullet itself is never changed: a
correction record says who withdrew it, when and why, and is hashed and logged the same way. A bullet whose correction
matches reads 'withdrawn', which is not a problem; a correction added, changed or removed behind the app's back is.
"""
import hashlib
import json
import re
from audit import record_report

FIELDS = 'id,student_id,task_id,report_version,position,source_text,final_text,skills,status,decided_by,decided_at'
LOG_PATTERN = 'Resume bullet #%[sha256:%'          # SQL LIKE
LOG_ENTRY = re.compile(r'Resume bullet #(\d+) [^\[]*\[sha256:([0-9a-f]{64})\]')
CORRECTION_PATTERN = 'Resume bullet #%[correction sha256:%'
CORRECTION_ENTRY = re.compile(r'Resume bullet #(\d+) [^\[]*\[correction sha256:([0-9a-f]{64})\]')
CORRECTIONS = 'bullet_id,action,new_bullet_id,reason,decided_by,decided_at,content_hash'
HIDING = ('withdrawn', 'replaced')   # corrections that take an approved bullet off the resume
FINE = ('intact', 'withdrawn')       # states that are not a problem


def digest(content):
    return hashlib.sha256(json.dumps(content, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')).hexdigest()


CHECKS = 'bullet_id,warnings,checked,reason'


def content_hash(row, checks=None):
    """SHA-256 of an approved bullet as stored: its words, where they came from and who approved them when.

    Since step 16C an approval also stores what was warned about, what was ticked and the reason for an edit; those are
    part of the hash (version 2). Bullets sealed before that have no such record and keep their version 1 hash."""
    skills = row['skills']
    content = {'bullet': row['id'], 'student': row['student_id'], 'task': row['task_id'], 'reportVersion': row['report_version'],
               'position': row['position'], 'source': row['source_text'], 'text': row['final_text'],
               'skills': json.loads(skills) if isinstance(skills, str) else skills,
               'decidedBy': row['decided_by'], 'decidedAt': row['decided_at'].isoformat() if row['decided_at'] else None}
    if checks:
        listed = lambda value: json.loads(value) if isinstance(value, str) else value
        content |= {'version': 2, 'warnings': listed(checks['warnings']), 'checked': listed(checks['checked']), 'reason': checks['reason']}
    return digest(content)


def correction_hash(row):
    """SHA-256 of a withdrawal or replacement as stored: which bullet, what was done, by whom, when and why."""
    return digest({'bullet': row['bullet_id'], 'action': row['action'], 'newBullet': row['new_bullet_id'], 'reason': row['reason'],
                   'decidedBy': row['decided_by'], 'decidedAt': row['decided_at'].isoformat() if row['decided_at'] else None})


def seal_correction(cursor, bullet_id, role, actor_id):
    """Hash the stored correction of a bullet, keep the hash and write it to the audit trail, in the caller's transaction."""
    cursor.execute(f'SELECT {CORRECTIONS} FROM resume_bullet_corrections WHERE bullet_id=%s', (bullet_id,))
    row = cursor.fetchone()
    value = correction_hash(row)
    cursor.execute('UPDATE resume_bullet_corrections SET content_hash=%s WHERE bullet_id=%s', (value, bullet_id))
    cursor.execute('SELECT task_id,student_id FROM resume_bullets WHERE id=%s', (bullet_id,))
    bullet = cursor.fetchone()
    record_report(cursor, bullet['task_id'], role, actor_id, bullet['student_id'], f'Resume bullet #{bullet_id} {row["action"]} [correction sha256:{value}]')


def seal(cursor, bullet_id, action, role, actor_id):
    """Hash the stored bullet, keep the hash and write it to the audit trail, all in the caller's transaction."""
    cursor.execute(f'SELECT {FIELDS} FROM resume_bullets WHERE id=%s', (bullet_id,))
    row = cursor.fetchone()
    cursor.execute(f'SELECT {CHECKS} FROM resume_bullet_checks WHERE bullet_id=%s', (bullet_id,))
    digest = content_hash(row, cursor.fetchone())
    cursor.execute('INSERT INTO resume_bullet_seals (bullet_id,student_id,task_id,content_hash,sealed_at) VALUES (%s,%s,%s,%s,UTC_TIMESTAMP())',
                   (bullet_id, row['student_id'], row['task_id'], digest))
    record_report(cursor, row['task_id'], role, actor_id, row['student_id'], f'Resume bullet #{bullet_id} {action} [sha256:{digest}]')


def _state(row, sealed, logged, checks):
    if row is None or row['status'] != 'Approved':
        return 'missing'                      # sealed once, now deleted or no longer approved
    if sealed is None:
        return 'seal removed' if logged else 'unsealed'
    if content_hash(row, checks) != sealed['content_hash']:
        return 'changed'
    return 'intact' if logged == {sealed['content_hash']} else 'log mismatch'


def _corrected(state, correction, logged):
    """The state of a bullet once its withdrawal or replacement, if any, is taken into account."""
    if state != 'intact':
        return state                          # the bullet itself is wrong: that is reported first
    hiding = correction is not None and correction['action'] in HIDING
    if not hiding:
        return 'correction removed' if logged else 'intact'
    if not correction['content_hash'] or correction_hash(correction) != correction['content_hash']:
        return 'correction changed'
    return 'withdrawn' if logged == {correction['content_hash']} else 'correction not logged'


def check(cursor, student_ids):
    """Every bullet of these students that is approved, sealed or logged, with its state. Needs a dictionary cursor.

    Returns [{'bulletId', 'studentId', 'taskId', 'state', 'row'}]; 'row' is None when the bullet is gone."""
    if not student_ids:
        return []
    from retention import removed_ids   # interns whose data was removed after 5 years: their emptied lines are not tampering
    gone = removed_ids(cursor, student_ids)
    student_ids = [number for number in student_ids if number not in gone]
    if not student_ids:
        return []
    ids, marks = tuple(student_ids), ','.join(['%s'] * len(student_ids))
    cursor.execute(f'SELECT {FIELDS} FROM resume_bullets WHERE student_id IN ({marks})', ids)
    rows = {row['id']: row for row in cursor.fetchall()}
    marked = ','.join(['%s'] * len(rows))
    checks = {}
    if rows:   # by bullet, not by the student stored here: moving a record to another student must not hide it
        cursor.execute(f'SELECT {CHECKS} FROM resume_bullet_checks WHERE bullet_id IN ({marked})', tuple(rows))
        checks = {item['bullet_id']: item for item in cursor.fetchall()}
    cursor.execute(f'SELECT bullet_id,student_id,task_id,content_hash FROM resume_bullet_seals WHERE student_id IN ({marks})', ids)
    seals = {item['bullet_id']: item for item in cursor.fetchall()}
    corrections = {}
    if rows:
        cursor.execute(f'SELECT {CORRECTIONS} FROM resume_bullet_corrections WHERE bullet_id IN ({marked})', tuple(rows))
        corrections = {item['bullet_id']: item for item in cursor.fetchall()}
    cursor.execute(f'SELECT subject_id,resource_id,action FROM audit_events WHERE subject_id IN ({marks}) AND (action LIKE %s OR action LIKE %s)',
                   ids + (LOG_PATTERN, CORRECTION_PATTERN))
    logged, withdrawals, origin = {}, {}, {}
    for event in cursor.fetchall():
        for pattern, found in ((LOG_ENTRY, logged), (CORRECTION_ENTRY, withdrawals)):
            match = pattern.match(event['action'])
            if match:
                bullet_id = int(match.group(1))
                found.setdefault(bullet_id, set()).add(match.group(2))
                origin[bullet_id] = (event['subject_id'], event['resource_id'])
    wanted = {number for number, row in rows.items() if row['status'] == 'Approved'} | set(seals) | set(logged) | set(withdrawals)
    results = []
    for number in sorted(wanted):
        row, sealed = rows.get(number), seals.get(number)
        student, task = ((row['student_id'], row['task_id']) if row else
                         (sealed['student_id'], sealed['task_id']) if sealed else origin[number])
        state = _corrected(_state(row, sealed, logged.get(number, set()), checks.get(number)), corrections.get(number), withdrawals.get(number, set()))
        results.append({'bulletId': number, 'studentId': student, 'taskId': task, 'row': row, 'correction': corrections.get(number), 'state': state})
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
