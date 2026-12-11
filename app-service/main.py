from datetime import date, datetime, timedelta, timezone
import json
import logging
import math
import os
import secrets
from uuid import uuid4
from fastapi import FastAPI, Depends, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from session_cookies import session_token, set_session, clear_session
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
import mysql.connector
from field_crypto import KeyMissing
from db import database
from security import verify_password, token_hash
from student_auth import router as student_router, lookup_router as class_code_router, STUDENT_QUERY, public_student, student, LookupLimiter, client_address
from localtime import today
from coordinator_auth import router as coordinator_router, COORDINATOR_QUERY, public_coordinator, coordinator
from managed_partners import router as managed_partners_router, managed_company, record
from partner_auth import router as partner_router, PARTNER_QUERY, public_partner, partner
from student_resume import router as resume_router
from applications import router as applications_router
from placements import router as placements_router
from attendance import router as attendance_router
from attendance_holidays import router as attendance_holidays_router
from tasks import router as tasks_router
from reports import router as reports_router
from resume_bullets import router as resume_bullets_router
from placement_stages import router as placement_stages_router
from notifications import router as notifications_router
import audit
from audit import router as audit_router
from vault_letters import router as vault_letters_router
from alumni import router as alumni_router, INTERN_POSTING, ALUMNI_POSTING, is_alumni, is_internship
from agreements import router as agreements_router
from vault_requests import router as vault_requests_router
from resume_codes import router as resume_codes_router
from resume_corrections import router as resume_corrections_router
from resume_display import router as resume_display_router
from program_hours import router as program_hours_router
from report_checks import router as report_checks_router
import production
from email_codes import router as email_codes_router
from deletion_requests import router as deletion_requests_router

# Development conveniences (any localhost origin, the interactive API pages) stay off unless IC_ENV=development,
# so a server that sets nothing is the safe one. start-local.cmd sets it for local work.
DEVELOPMENT = os.getenv('IC_ENV', '').strip().lower() == 'development'
production.check_or_stop()  # IC_ENV=production refuses to start with an unsafe or incomplete setup
log = logging.getLogger('internconnect.app')
app = FastAPI(title='InternConnect App API', **({} if DEVELOPMENT else {'docs_url': None, 'redoc_url': None, 'openapi_url': None}))
app.include_router(student_router)
app.include_router(class_code_router)
app.include_router(coordinator_router)
app.include_router(partner_router)
app.include_router(resume_router)
app.include_router(applications_router)
app.include_router(placements_router)
app.include_router(attendance_router)
app.include_router(attendance_holidays_router)
app.include_router(tasks_router)
app.include_router(reports_router)
app.include_router(resume_bullets_router)
app.include_router(placement_stages_router)
app.include_router(notifications_router)
app.include_router(audit_router)
app.include_router(vault_letters_router)
app.include_router(alumni_router)
app.include_router(agreements_router)
app.include_router(vault_requests_router)
app.include_router(managed_partners_router)
app.include_router(resume_codes_router)
app.include_router(resume_corrections_router)
app.include_router(resume_display_router)
app.include_router(program_hours_router)
app.include_router(report_checks_router)
app.include_router(email_codes_router)
app.include_router(deletion_requests_router)
app.add_middleware(CORSMiddleware,
    allow_origins=[x.strip() for x in os.getenv('IC_APP_ALLOWED_ORIGINS', '').split(',') if x.strip()],
    allow_origin_regex=r'^https?://(localhost|127\.0\.0\.1)(:\d+)?$' if DEVELOPMENT else None,
    allow_methods=['GET', 'POST', 'PUT', 'DELETE'], allow_headers=['Content-Type', 'Authorization'],
    allow_credentials=True)  # the pages send the HttpOnly session cookie (session_cookies.py)
# The largest valid request is a deployment with two signed scans of 2 MB each, sent as text. Anything bigger is refused
# before it is read. (A reverse proxy should enforce the same cap in front of the app.)
MAX_REQUEST_BYTES = int(os.getenv('IC_MAX_REQUEST_BYTES', '4700000'))
# Failed sign-ins per network address, on top of the per-email lockout, so one address cannot try many accounts.
login_failures = LookupLimiter(limit=int(os.getenv('IC_LOGIN_FAILURE_LIMIT', '30')), window=600)
postings_limiter = LookupLimiter(limit=120, window=600)


@app.middleware('http')
async def limit_request_size(request, call_next):
    declared = request.headers.get('content-length', '')
    if declared.isdigit() and int(declared) > MAX_REQUEST_BYTES:
        return JSONResponse(status_code=413, content={'detail': 'This request is too large.'})
    return await call_next(request)


SECURITY_HEADERS = {
    'X-Content-Type-Options': 'nosniff',       # the browser must not guess another content type
    'X-Frame-Options': 'DENY',                 # no other site may frame an API response
    'Referrer-Policy': 'no-referrer',
    'Cross-Origin-Resource-Policy': 'same-site',
}


# Defined after the size check so it is the outer layer and the 413 answer carries these headers too.
@app.middleware('http')
async def add_security_headers(request, call_next):
    response = await call_next(request)
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    # Responses carry tokens, resumes and signed scans, so nothing should be kept by a browser or a shared cache.
    response.headers.setdefault('Cache-Control', 'no-store')
    return response


@app.exception_handler(mysql.connector.Error)
async def database_error(request, error):
    # The answer stays general; the server log keeps the MySQL error so a failure under load is not hidden (Phase 8).
    log.warning('Database error on %s %s: %s %s', request.method, request.url.path, getattr(error, 'errno', ''), getattr(error, 'msg', error))
    return JSONResponse(status_code=503, content={'detail': 'Posting database is unavailable. Check server database configuration.'})


@app.exception_handler(KeyMissing)
async def encryption_key_error(request, error):
    log.error('Encryption key problem on %s %s: %s', request.method, request.url.path, error)
    return JSONResponse(status_code=503, content={'detail': 'Stored photos and files cannot be read: the encryption key is missing or wrong. Contact the administrator.'})


@app.exception_handler(RuntimeError)
async def configuration_error(request, error):
    return JSONResponse(status_code=503, content={'detail': 'Posting database is not configured.'})


class Login(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=1024)


class Coordinates(BaseModel):
    lat: float = Field(ge=-90, le=90, allow_inf_nan=False)
    lng: float = Field(ge=-180, le=180, allow_inf_nan=False)
    source: str = 'browser-gps'


class Posting(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    type: str = Field(pattern=r'^(Internship|Full-time|Part-time) · (Onsite|Hybrid|Remote)$')
    course: str = Field(min_length=1, max_length=150)
    location: str = Field(min_length=1, max_length=500)
    coordinates: Coordinates | None = None
    salary: str = Field(default='', max_length=300)
    description: str = Field(default='', max_length=10000)
    requirements: list[str] = Field(default_factory=list, max_length=100)
    skills: list[list[str]] = Field(min_length=1, max_length=100)
    deadlineISO: str = ''
    deadline: str = Field(default='', max_length=300)
    status: str = Field(default='open', pattern=r'^(open|closed)$')
    onet_soc_code: str | None = Field(default=None, pattern=r'^\d{2}-\d{4}\.\d{2}$')

    @field_validator('title', 'course', 'location')
    @classmethod
    def nonempty(cls, value):
        if not value.strip():
            raise ValueError('This field must not be blank.')
        return value.strip()

    @field_validator('skills')
    @classmethod
    def skill_names(cls, rows):
        if any(not row or not row[0].strip() or len(row[0]) > 150 for row in rows):
            raise ValueError('Every skill needs a nonempty name of at most 150 characters.')
        return [[row[0].strip()] for row in rows]

    @field_validator('deadlineISO')
    @classmethod
    def deadline_date(cls, value):
        if value:
            date.fromisoformat(value)
        return value


def posting_json(row):
    payload = json.loads(row['payload']) if isinstance(row['payload'], str) else row['payload']
    return {**payload, 'id': row['id'], 'company': row['company'],
            'coordinates': {'lat': row['latitude'], 'lng': row['longitude'], 'source': (payload.get('coordinates') or {}).get('source', 'browser-gps')} if row['latitude'] is not None and row['longitude'] is not None else None,
            'status': row['status'], 'postedAt': row['posted_at'].isoformat()}


@app.get('/health')
def health():
    with database() as connection:
        cursor = connection.cursor()
        # Check every implemented storage boundary, without loading user records.
        # These identifiers are fixed server constants, never request input.
        for table in ('audit_events', 'companies', 'partner_accounts', 'posting_sessions', 'job_postings',
                      'student_batches', 'student_accounts', 'student_sessions',
                      'coordinator_accounts', 'coordinator_batches', 'coordinator_sessions',
                      'login_attempts', 'partner_profiles', 'student_resumes', 'internship_applications', 'official_placements', 'student_attendance', 'attendance_holidays', 'attendance_absences', 'attendance_attempts', 'classwork_tasks', 'narrative_reports', 'resume_drafts', 'resume_bullets', 'resume_bullet_seals', 'resume_skipped', 'resume_bullet_checks', 'resume_codes', 'resume_bullet_corrections', 'resume_correction_requests', 'resume_bullet_display', 'program_settings', 'notification_receipts', 'vault_letters', 'student_alumni', 'vault_verifications', 'placement_completions', 'company_agreements', 'managed_companies', 'vault_change_requests', 'email_codes', 'retention_removals', 'data_deletion_requests'):
            cursor.execute(f'SELECT * FROM {table} LIMIT 0')
            cursor.fetchall()
    return {'status': 'ok', 'database': 'mysql'}


def authenticate(body: Login, role: str | None = None, request: Request | None = None):
    rejection = None
    address = client_address(request) if request else None
    if address and login_failures.blocked(address):
        raise HTTPException(429, {'message': 'Too many failed attempts from this address.', 'retry_after': 600}, headers={'Retry-After': '600'})
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        email = body.email.strip().lower()
        attempt_key = token_hash('login:' + email)
        cursor.execute('DELETE FROM login_attempts WHERE updated_at<UTC_TIMESTAMP()-INTERVAL 1 DAY')
        # The row lock serializes simultaneous attempts for the same email.
        cursor.execute('INSERT INTO login_attempts (attempt_key,failures,updated_at) VALUES (%s,0,UTC_TIMESTAMP()) ON DUPLICATE KEY UPDATE attempt_key=VALUES(attempt_key)', (attempt_key,))
        cursor.execute('SELECT failures,blocked_until,UTC_TIMESTAMP() AS now FROM login_attempts WHERE attempt_key=%s FOR UPDATE', (attempt_key,))
        attempt = cursor.fetchone()
        now = attempt['now']
        if attempt['blocked_until'] and attempt['blocked_until'] > now:
            retry = math.ceil((attempt['blocked_until'] - now).total_seconds())
            rejection = HTTPException(429, {'message': 'Too many failed attempts.', 'retry_after': retry}, headers={'Retry-After': str(retry)})
        else:
            queries = {
                'student': STUDENT_QUERY + 'WHERE a.email=%s',
                'coordinator': COORDINATOR_QUERY + 'WHERE a.email=%s ORDER BY o.created_at,o.class_code LIMIT 1',
                'partnercompany': PARTNER_QUERY + 'WHERE a.email=%s',
            }
            matches = []
            for candidate_role in ([role] if role else queries):
                cursor.execute(queries[candidate_role], (email,))
                candidate = cursor.fetchone()
                encoded = candidate['password_hash'] if candidate else 'pbkdf2_sha256$invalid$' + '0' * 64
                if verify_password(body.password, encoded) and candidate:
                    matches.append((candidate_role, candidate))
            if not matches:
                if address:
                    login_failures.record(address)
                failures = 1 if attempt['blocked_until'] else attempt['failures'] + 1
                blocked_until = now + timedelta(minutes=5) if failures >= 5 else None
                cursor.execute('UPDATE login_attempts SET failures=%s,blocked_until=%s,updated_at=UTC_TIMESTAMP() WHERE attempt_key=%s', (failures, blocked_until, attempt_key))
                rejection = (HTTPException(429, {'message': 'Too many failed attempts.', 'retry_after': 300}, headers={'Retry-After': '300'}) if blocked_until else
                             HTTPException(401, {'message': 'Invalid email or password.', 'remaining_attempts': 5 - failures}))
            else:
                cursor.execute('DELETE FROM login_attempts WHERE attempt_key=%s', (attempt_key,))
                role, account = matches[0]
                if len(matches) == 1 and role == 'coordinator' and account['status'] == 'pending':
                    # Saved while sign-ups still needed approval: let them in at their next sign-in.
                    cursor.execute("UPDATE coordinator_accounts SET status='active' WHERE id=%s AND status='pending'", (account['id'],))
                    account['status'] = 'active'
                if len(matches) > 1:
                    rejection = HTTPException(409, 'These credentials match multiple account types. Please contact your coordinator to use a separate email for each account.')
                elif account['status'] != 'active':
                    rejection = HTTPException(403, 'Your account is waiting for approval or is inactive.')
                else:
                    token = secrets.token_urlsafe(32)
                    table = {'student': 'student_sessions', 'coordinator': 'coordinator_sessions', 'partnercompany': 'posting_sessions'}[role]
                    cursor.execute(f'DELETE FROM {table} WHERE expires_at<=UTC_TIMESTAMP()')
                    cursor.execute(f'INSERT INTO {table} (token_hash,account_id,expires_at) VALUES (%s,%s,%s)', (token_hash(token), account['id'], now + timedelta(hours=8)))
    # Raise only after committing failed attempts; the DB context rolls back on errors.
    if rejection:
        raise rejection
    if role == 'student':
        user = public_student(account)
    elif role == 'coordinator':
        user = public_coordinator(account)
    else:
        user = public_partner(account)
    return {'token': token, 'user': user}


def signed_in(result, request, response):
    """The browser gets the token as an HttpOnly cookie; the body keeps it for scripts that send it as a bearer header."""
    if response is not None:
        set_session(response, result['user']['role'], result['token'], request)
    return result


@app.post('/api/auth/login')
def unified_login(body: Login, request: Request = None, response: Response = None):
    return signed_in(authenticate(body, None, request), request, response)


@app.post('/api/auth/partner/login')
def login(body: Login, request: Request = None, response: Response = None):
    return signed_in(authenticate(body, 'partnercompany', request), request, response)


@app.post('/api/auth/student/login')
def student_login(body: Login, request: Request = None, response: Response = None):
    return signed_in(authenticate(body, 'student', request), request, response)


@app.post('/api/auth/coordinator/login')
def coordinator_login(body: Login, request: Request = None, response: Response = None):
    return signed_in(authenticate(body, 'coordinator', request), request, response)


@app.get('/api/partner/me')
def partner_profile(account=Depends(partner)):
    return {'user': public_partner(account)}


@app.delete('/api/auth/partner/session')
def logout(response: Response, request: Request, token: str = Depends(session_token('partnercompany'))):
    with database() as connection:
        connection.cursor().execute('DELETE FROM posting_sessions WHERE token_hash=%s', (token_hash(token),))
    clear_session(response, 'partnercompany', request)
    return {'ok': True}


@app.get('/api/postings')
def open_postings(class_code: str, request: Request = None):
    if request and not postings_limiter.allow(client_address(request)):
        raise HTTPException(429, 'Too many requests. Wait a few minutes and try again.', headers={'Retry-After': '600'})
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute("SELECT p.*,c.name AS company FROM job_postings p JOIN companies c ON c.id=p.company_id WHERE c.class_code=%s AND p.status='open' ORDER BY p.posted_at DESC,p.id", (class_code,))
        return {'postings': [posting_json(row) for row in cursor.fetchall()]}


@app.get('/api/student/postings')
def student_postings(account=Depends(student)):
    """Interns see their class's open postings; alumni see their coordinator's open full-time and part-time jobs."""
    alumni = is_alumni(account)
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute((ALUMNI_POSTING if alumni else INTERN_POSTING) + " AND p.status='open' ORDER BY p.posted_at DESC,p.id", (account['class_code'],))
        postings = [posting_json(row) for row in cursor.fetchall()]
    if alumni:
        postings = [posting for posting in postings if not is_internship(posting.get('type', ''))]
    return {'postings': postings}


@app.get('/api/partner/postings')
def own_postings(account=Depends(partner)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT p.*,c.name AS company FROM job_postings p JOIN companies c ON c.id=p.company_id WHERE p.company_id=%s ORDER BY p.posted_at DESC,p.id', (account['company_id'],))
        return {'postings': [posting_json(row) for row in cursor.fetchall()]}


def insert_posting(cursor, company_id, body):
    posting_id = 'post-' + uuid4().hex
    cursor.execute('INSERT INTO job_postings (id,company_id,payload,latitude,longitude,status,posted_at) VALUES (%s,%s,%s,%s,%s,%s,%s)', (posting_id, company_id, body.model_dump_json(), body.coordinates.lat if body.coordinates else None, body.coordinates.lng if body.coordinates else None, body.status, today()))
    return posting_id


def change_posting(cursor, company_id, posting_id, body):
    cursor.execute('SELECT id FROM job_postings WHERE id=%s AND company_id=%s FOR UPDATE', (posting_id, company_id))
    if not cursor.fetchone():
        raise HTTPException(404, 'Posting not found.')
    cursor.execute('UPDATE job_postings SET payload=%s,latitude=%s,longitude=%s,status=%s WHERE id=%s AND company_id=%s', (body.model_dump_json(), body.coordinates.lat if body.coordinates else None, body.coordinates.lng if body.coordinates else None, body.status, posting_id, company_id))


@app.post('/api/partner/postings', status_code=201)
def create_posting(body: Posting, account=Depends(partner)):
    with database() as connection:
        cursor = connection.cursor()
        posting_id = insert_posting(cursor, account['company_id'], body)
        audit.record(cursor, account['class_code'], 'partner', account['id'], 0, posting_id, f'Posted {body.title}')
    return {'id': posting_id}


@app.put('/api/partner/postings/{posting_id}')
def update_posting(posting_id: str, body: Posting, account=Depends(partner)):
    with database() as connection:
        cursor = connection.cursor()
        change_posting(cursor, account['company_id'], posting_id, body)
        audit.record(cursor, account['class_code'], 'partner', account['id'], 0, posting_id, f'Saved the {body.status} posting {body.title}')
    return {'id': posting_id}


# The coordinator posts for companies that have no account (managed_partners.py decides which those are).
@app.get('/api/coordinator/companies/{company_id}/postings')
def managed_postings(company_id: int, account=Depends(coordinator)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        managed_company(cursor, company_id, account)
        cursor.execute('SELECT p.*,c.name AS company FROM job_postings p JOIN companies c ON c.id=p.company_id WHERE p.company_id=%s ORDER BY p.posted_at DESC,p.id', (company_id,))
        return {'postings': [posting_json(row) for row in cursor.fetchall()]}


@app.post('/api/coordinator/companies/{company_id}/postings', status_code=201)
def create_managed_posting(company_id: int, body: Posting, account=Depends(coordinator)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        company = managed_company(cursor, company_id, account)
        posting_id = insert_posting(cursor, company_id, body)
        record(cursor, company['class_code'], account, company_id, f'Posted {body.title} for {company["name"]}')
    return {'id': posting_id}


@app.put('/api/coordinator/companies/{company_id}/postings/{posting_id}')
def update_managed_posting(company_id: int, posting_id: str, body: Posting, account=Depends(coordinator)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        company = managed_company(cursor, company_id, account)
        change_posting(cursor, company_id, posting_id, body)
        record(cursor, company['class_code'], account, company_id, f'Saved the {body.status} posting {body.title} for {company["name"]}')
    return {'id': posting_id}
