"""Student registration and session records; batches are provisioned by the server admin."""
from collections import defaultdict, deque
import os
import re
import threading
import time
import unicodedata
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from session_cookies import session_token, clear_session
from pydantic import BaseModel, Field, field_validator
import mysql.connector
from db import database
from security import hash_password, token_hash
from school_settings import hours_by_class

router = APIRouter(prefix='/api/auth/student')
lookup_router = APIRouter()
STUDENT_QUERY = ('SELECT a.*,b.program,b.school,b.theme,b.status AS batch_status,al.state AS alumni_state,al.graduation_year '
                 'FROM student_accounts a JOIN student_batches b ON b.code=a.class_code '
                 'LEFT JOIN student_alumni al ON al.student_id=a.id ')
# Any ordinary address: name@domain.tld, with any top-level domain (.com.ph, .org, .net, .ph ...).
# Plain ASCII only: emoji, accents, full-width letters, zero-width or direction-changing characters would let two
# look-alike addresses become two accounts, and mail services cannot deliver to them. No dot at either end of the part
# before the @ and no two dots in a row.
EMAIL_PATTERN = re.compile(r"(?!\.)(?!.*\.\.)[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}(?<!\.)@"
                           r'(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,}')
EMAIL_MESSAGE = 'Use a valid email address with letters, numbers and . _ - + only (no emoji or accents).'
HIDDEN_CHARACTERS = {'Cc', 'Cf', 'Cs', 'Co', 'Cn', 'Zl', 'Zp'}   # control, invisible, direction-changing, unassigned


def plain_text(value):
    """Names are shown on many screens, so a name never needs angle brackets. Refusing them stops a sign-up name from being read as markup."""
    if '<' in value or '>' in value:
        raise ValueError('Do not use the characters < or > here.')
    if any(unicodedata.category(character) in HIDDEN_CHARACTERS for character in value):
        raise ValueError('Remove hidden or control characters (emoji and accents are fine).')
    return value


CLASS_CODE_PATTERN = re.compile(r'[A-Za-z0-9_-]{1,100}')
BATCH_QUERY = ('SELECT b.code,b.program,b.school,b.theme,b.status,o.coordinator_id,a.name AS coordinator,a.status AS coordinator_status '
               'FROM student_batches b LEFT JOIN coordinator_batches o ON o.class_code=b.code '
               'LEFT JOIN coordinator_accounts a ON a.id=o.coordinator_id WHERE b.code=%s')
CLOSED_CODE = 'Invalid or inactive class code. Ask your OJT coordinator for the correct code.'


def open_batch(cursor, code, need_coordinator=False, lock=False):
    """The batch a new account may join, or None. A batch whose coordinator is still waiting for approval is not open."""
    cursor.execute(BATCH_QUERY + (' FOR UPDATE' if lock else ''), (code,))
    batch = cursor.fetchone()
    if not batch or batch.get('status') != 'active':
        return None
    if batch.get('coordinator_id') is not None and batch.get('coordinator_status') != 'active':
        return None
    if need_coordinator and batch.get('coordinator_id') is None:
        return None
    return batch


class LookupLimiter:
    """Per-address limit on one kind of request (class code lookups, sign-ups, failed sign-ins ...). Counts live in this process only."""
    def __init__(self, limit=30, window=600):
        self.limit, self.window, self.hits, self.lock = limit, window, defaultdict(deque), threading.Lock()

    def _prune(self, hits, now):
        while hits and hits[0] <= now - self.window:
            hits.popleft()

    def _sweep(self, now):
        # Addresses that stopped coming would otherwise stay in memory for ever.
        if len(self.hits) > 5000:
            for key in list(self.hits):
                self._prune(self.hits[key], now)
                if not self.hits[key]:
                    del self.hits[key]

    def allow(self, key, now=None):
        """Count this request and say whether it is within the limit."""
        now = time.monotonic() if now is None else now
        with self.lock:
            self._sweep(now)
            hits = self.hits[key]
            self._prune(hits, now)
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True

    def blocked(self, key, now=None):
        """Whether the address is already at its limit, without counting anything."""
        now = time.monotonic() if now is None else now
        with self.lock:
            hits = self.hits.get(key)
            if not hits:
                return False
            self._prune(hits, now)
            return len(hits) >= self.limit

    def record(self, key, now=None):
        """Count one event (such as a failed sign-in) for the address."""
        now = time.monotonic() if now is None else now
        with self.lock:
            self._sweep(now)
            hits = self.hits[key]
            self._prune(hits, now)
            hits.append(now)


def trusted_proxies():
    return {item.strip() for item in os.getenv('IC_TRUSTED_PROXIES', '').split(',') if item.strip()}


def client_address(request):
    """The visitor's address. Behind a reverse proxy named in IC_TRUSTED_PROXIES, the last address in X-Forwarded-For
    that is not one of those proxies; a visitor cannot fake it because the proxy appends the real one at the end."""
    if not request or not request.client:
        return 'unknown'
    address = request.client.host
    proxies = trusted_proxies()
    if address in proxies:
        chain = [item.strip() for item in (request.headers.get('x-forwarded-for') or '').split(',') if item.strip()]
        for hop in reversed(chain):
            if hop not in proxies:
                return hop
    return address


lookup_limiter = LookupLimiter()
# A class can sign up together on one school network, so the limit is generous; it only stops scripts.
signup_limiter = LookupLimiter(limit=int(os.getenv('IC_SIGNUP_LIMIT', '40')), window=600)


def signup_rate(request: Request):
    """Dependency of every sign-up route."""
    if not signup_limiter.allow(client_address(request)):
        raise HTTPException(429, 'Too many sign-ups from this address. Wait a few minutes and try again.', headers={'Retry-After': '600'})


@lookup_router.get('/api/auth/class-code/{code}')
def class_code(code: str, request: Request, role: str = 'student'):
    """Public check used on the first sign-up page. Returns only what the person needs to confirm the code."""
    if not lookup_limiter.allow(client_address(request)):
        raise HTTPException(429, 'Too many class code checks. Wait a few minutes and try again.', headers={'Retry-After': '600'})
    code = code.strip()
    if not CLASS_CODE_PATTERN.fullmatch(code):
        raise HTTPException(404, CLOSED_CODE)
    with database() as connection:
        batch = open_batch(connection.cursor(dictionary=True), code, need_coordinator=role == 'partnercompany')
    if not batch:
        raise HTTPException(404, CLOSED_CODE)
    return {'code': batch['code'], 'program': batch['program'], 'school': batch['school'], 'theme': batch.get('theme') or 'sky',
            'coordinator': batch.get('coordinator') or ''}


def public_student(account):
    result = dict(email=account['email'], name=account['name'], role='student',
                  studentNumber=account['student_number'], classCode=account['class_code'],
                  program=account['program'], school=account['school'], theme=account['theme'],
                  schoolEmail=account['school_email'], personalEmail=account['personal_email'],
                  avatar=account['avatar'], status=account['status'], databaseAccount=True)
    alumni = account.get('alumni_state')
    if alumni:   # only the server decides who is alumni, and only once the coordinator approved it
        result.update(graduationYear=account.get('graduation_year'), alumniRequest=alumni == 'pending', alumniState=alumni)
        if alumni == 'approved' and account['status'] == 'active':
            result['status'] = 'alumni'
    return result


# The wording is on the last sign-up page (pages/auth/register-*-3.html). Change the version when the wording changes.
PRIVACY_NOTICE_VERSION = '2026-12-15'


def notice_version():
    """The notice wording version plus a short fingerprint of what the school file adds (controller, contact, years),
    so the audit entry says exactly which notice was accepted."""
    import hashlib
    import school_settings
    s = school_settings.SCHOOL
    mark = hashlib.sha256('|'.join([s['controller'], s['privacyContact'], str(s['retentionYears'])]).encode()).hexdigest()[:8]
    return f'{PRIVACY_NOTICE_VERSION}+{mark}'


def record_consent(cursor, class_code, role, account_id):
    """Keep proof that the new account accepted the privacy notice, in the same transaction as the account."""
    from audit import record   # audit imports the sign-up modules
    record(cursor, class_code, role, account_id, account_id if role == 'student' else 0, f'account-{account_id}',
           f'Accepted the privacy notice of {notice_version()}')


class RegistrationProfile(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=8, max_length=1024)
    name: str = Field(min_length=1, max_length=150)
    classCode: str = Field(min_length=1, max_length=100, pattern=r'^[A-Za-z0-9_-]+$')
    # Interns and partners get the program from their class code; only coordinators choose one.
    program: str = Field(default='', max_length=150)
    schoolEmail: str = Field(default='', max_length=254)
    personalEmail: str = Field(default='', max_length=254)
    avatar: str = Field(default='', max_length=100000)
    # One-time token from /api/auth/email-code/verify (email_codes.py); ignored when IC_EMAIL_MODE is off.
    emailToken: str = Field(default='', max_length=200)
    consent: bool = Field(default=False, validate_default=True)

    @field_validator('consent')
    @classmethod
    def agreed(cls, value):
        if not value:
            raise ValueError('Agree to the data privacy notice to continue.')
        return value

    @field_validator('email', 'schoolEmail', 'personalEmail')
    @classmethod
    def email_format(cls, value, info):
        value = value.strip().lower()
        if not value and info.field_name != 'email':
            return ''
        if not EMAIL_PATTERN.fullmatch(value):
            raise ValueError(EMAIL_MESSAGE)
        return value

    @field_validator('name', 'classCode')
    @classmethod
    def nonempty(cls, value):
        if not value.strip():
            raise ValueError('This field is required.')
        return plain_text(value.strip())

    @field_validator('program')
    @classmethod
    def program_text(cls, value):
        return plain_text(value)

    @field_validator('password')
    @classmethod
    def strong_password(cls, value):
        if not all(re.search(pattern, value) for pattern in (r'[A-Z]', r'[a-z]', r'[0-9]', r'[^A-Za-z0-9]')):
            raise ValueError('Include uppercase, lowercase, number and special character.')
        return value

    @field_validator('avatar')
    @classmethod
    def avatar_format(cls, value):
        if value and not re.fullmatch(r'data:image/jpeg;base64,[A-Za-z0-9+/=]+', value):
            raise ValueError('Use the profile photo picker.')
        return value


class StudentRegistration(RegistrationProfile):
    studentNumber: str = Field(min_length=1, max_length=100)

    @field_validator('studentNumber')
    @classmethod
    def student_number(cls, value):
        if not value.strip():
            raise ValueError('Student number is required.')
        return plain_text(value.strip())


@router.post('/register', status_code=201, dependencies=[Depends(signup_rate)])
def register(body: StudentRegistration):
    import email_codes
    # Hash before opening a transaction; never store a plaintext password.
    encoded = hash_password(body.password)
    try:
        with database() as connection:
            cursor = connection.cursor(dictionary=True)
            # The class code decides the program, so a mismatch can no longer stop the sign-up.
            if not open_batch(cursor, body.classCode, lock=True):
                raise HTTPException(400, CLOSED_CODE)
            email_codes.consume(cursor, body.email, body.emailToken)   # the owner proved they read this email (D12)
            cursor.execute('INSERT INTO student_accounts (email,password_hash,name,student_number,class_code,school_email,personal_email,avatar,created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,UTC_TIMESTAMP())',
                           (body.email, encoded, body.name, body.studentNumber, body.classCode, body.schoolEmail, body.personalEmail, body.avatar))
            record_consent(cursor, body.classCode, 'student', cursor.lastrowid)
    except mysql.connector.IntegrityError as error:
        if error.errno == 1062:
            raise HTTPException(409, 'This student email is already registered. Sign in instead.') from None
        raise
    return {'message': 'Account created. Your class membership is waiting for approval.', 'status': 'pending'}


def student(token: str = Depends(session_token('student'))):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(STUDENT_QUERY + 'JOIN student_sessions s ON s.account_id=a.id WHERE s.token_hash=%s AND s.expires_at>UTC_TIMESTAMP()', (token_hash(token),))
        account = cursor.fetchone()
    if not account:
        raise HTTPException(401, 'Your session expired. Sign in again.')
    if account['status'] != 'active':
        raise HTTPException(403, 'Your student account is waiting for approval or is inactive.')
    return account


@router.get('/me')
def me(account=Depends(student)):
    import json
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT payload FROM student_resumes WHERE account_id=%s', (account['id'],))
        row = cursor.fetchone()
        required = hours_by_class(cursor, [account['class_code']]).get(account['class_code'])
    payload = row['payload'] if row else None
    return {'requiredHours': required, 'user': public_student(account), 'resume': json.loads(payload) if isinstance(payload, str) else payload}


@router.delete('/session')
def logout(response: Response, request: Request, token: str = Depends(session_token('student'))):
    with database() as connection:
        connection.cursor().execute('DELETE FROM student_sessions WHERE token_hash=%s', (token_hash(token),))
    clear_session(response, 'student', request)
    return {'ok': True}
