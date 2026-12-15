"""Encryption of stored photos, scanned files and attendance coordinates (PLAN.md row 33).

Only chosen fields inside a stored record are encrypted (an attendance photo, where an intern timed in and out,
a vault file or an agreement file); names, dates and hours stay readable so every SQL filter keeps working. A
protected value is the text `enc1:` followed by a Fernet token (AES-128-CBC with an HMAC); a protected number
starts `encn1:` so it comes back as a number. Without `IC_DATA_KEY` nothing is
encrypted and the app behaves as before; a value saved before a key was set still reads as it is, and
`manage.py encrypt-existing` protects such values. A protected value cannot be read without the key.

`IC_DATA_KEY` is one Fernet key (`manage.py generate-data-key` makes one). Lose it and the protected photos,
coordinates and scans are gone for good: keep a copy apart from the database backups.
"""
import json
import os

from cryptography.fernet import Fernet, InvalidToken

PREFIX = 'enc1:'
NUMBER_PREFIX = 'encn1:'


class KeyMissing(RuntimeError):
    """A protected value was met but no key is set, or the key is the wrong one."""


def _fernet():
    key = os.getenv('IC_DATA_KEY', '').strip()
    if not key:
        return None
    try:
        return Fernet(key.encode())
    except (ValueError, TypeError):
        raise KeyMissing('IC_DATA_KEY is not a valid key (make one with manage.py generate-data-key).')


def enabled():
    return bool(os.getenv('IC_DATA_KEY', '').strip())


def new_key():
    return Fernet.generate_key().decode()


def is_protected(value):
    return isinstance(value, str) and value.startswith((PREFIX, NUMBER_PREFIX))


def protect(value):
    """Encrypt a text or a number. Empty values, values already protected and a missing key are returned unchanged."""
    number = isinstance(value, (int, float)) and not isinstance(value, bool)
    if not number and (not isinstance(value, str) or not value or is_protected(value)):
        return value
    fernet = _fernet()
    if fernet is None:
        return value
    text = json.dumps(value) if number else value
    return (NUMBER_PREFIX if number else PREFIX) + fernet.encrypt(text.encode()).decode()


def reveal(value):
    """The original text or number of a protected value; anything else is returned unchanged."""
    if not is_protected(value):
        return value
    fernet = _fernet()
    if fernet is None:
        raise KeyMissing('This record is encrypted but IC_DATA_KEY is not set.')
    prefix = NUMBER_PREFIX if value.startswith(NUMBER_PREFIX) else PREFIX
    try:
        text = fernet.decrypt(value[len(prefix):].encode()).decode()
        return json.loads(text) if prefix == NUMBER_PREFIX else text
    except InvalidToken:
        raise KeyMissing('This record could not be decrypted: IC_DATA_KEY is not the key it was saved with.')


def protect_keys(record, keys):
    """A copy of a dict with the named fields protected."""
    copy = dict(record)
    for key in keys:
        if key in copy:
            copy[key] = protect(copy[key])
    return copy


def reveal_keys(record, keys):
    """A copy of a dict with the named fields revealed."""
    copy = dict(record)
    for key in keys:
        if key in copy:
            copy[key] = reveal(copy[key])
    return copy


def _as_dict(value):
    return json.loads(value) if isinstance(value, str) else value


def encrypt_existing(cursor):
    """Protect every photo, coordinate and file saved before a key was set. Safe to repeat: protected values are skipped.
    Needs a dictionary cursor. Returns the number of rows changed per table."""
    if not enabled():
        raise KeyMissing('Set IC_DATA_KEY first (manage.py generate-data-key makes one).')
    done = {'attendance': 0, 'vault files': 0, 'agreements': 0}
    cursor.execute('SELECT student_id,work_date,payload FROM student_attendance')
    for row in cursor.fetchall():
        old = _as_dict(row['payload'])
        new = protect_keys(old, ATTENDANCE_KEYS)
        if new != old:
            cursor.execute('UPDATE student_attendance SET payload=%s WHERE student_id=%s AND work_date=%s',
                           (json.dumps(new), row['student_id'], row['work_date']))
            done['attendance'] += 1
    cursor.execute('SELECT id,payload,history FROM vault_letters')
    for row in cursor.fetchall():
        old, old_history = _as_dict(row['payload']), _as_dict(row['history']) or []
        new = protect_keys(old, FILE_KEYS)
        new_history = [dict(item, file=protect_keys(item['file'], FILE_KEYS)) if isinstance(item.get('file'), dict) else item
                       for item in old_history]
        if new != old or new_history != old_history:
            cursor.execute('UPDATE vault_letters SET payload=%s,history=%s WHERE id=%s',
                           (json.dumps(new), json.dumps(new_history), row['id']))
            done['vault files'] += 1
    cursor.execute('SELECT id,payload FROM company_agreements')
    for row in cursor.fetchall():
        old = _as_dict(row['payload'])
        new = protect_keys(old, FILE_KEYS)
        if new != old:
            cursor.execute('UPDATE company_agreements SET payload=%s WHERE id=%s', (json.dumps(new), row['id']))
            done['agreements'] += 1
    return done


FILE_KEYS = ('data',)
PHOTO_KEYS = ('photoIn', 'photoOut')
LOCATION_KEYS = ('lat', 'lng', 'latOut', 'lngOut')
ATTENDANCE_KEYS = PHOTO_KEYS + LOCATION_KEYS


def protect_file_json(text):
    """A stored file record (JSON text with name and data) with its data protected, as JSON text."""
    return json.dumps(protect_keys(json.loads(text), FILE_KEYS))


def reveal_file(record):
    """A stored file record (dict or JSON text) with its data revealed, as a dict."""
    value = json.loads(record) if isinstance(record, str) else record
    return reveal_keys(value, FILE_KEYS)
