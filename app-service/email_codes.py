"""Emailed sign-up codes (PLAN.md D12, Phase 13; replaces the fixed browser-only code 123456).

1. POST /api/auth/email-code sends a 6-digit code to the address (valid 15 minutes, at most 5 tries).
2. POST /api/auth/email-code/verify checks it and returns a one-time email token (valid 30 minutes).
3. Every sign-up route calls consume() with that token inside its own transaction, so an account is created only for
   an address its owner proved they can read.

IC_EMAIL_MODE decides how codes leave the server:
- smtp: sent through IC_SMTP_HOST (required with IC_ENV=production, production.py);
- console: written to the app API's window, for local work (start-local.cmd sets it);
- off (default when unset): no code is asked for. Only for automated checks on a throwaway database.
Only hashes of codes and tokens are stored.
"""
import hashlib
import logging
import os
import secrets
import smtplib
import ssl
from email.message import EmailMessage

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from db import database
from student_auth import LookupLimiter, client_address, EMAIL_PATTERN

router = APIRouter(prefix='/api/auth/email-code')
log = logging.getLogger('internconnect.email')

CODE_MINUTES = 15
TOKEN_MINUTES = 30
MAX_TRIES = 5
RESEND_SECONDS = 60
PER_EMAIL_PER_HOUR = 5
send_limiter = LookupLimiter(limit=int(os.getenv('IC_EMAIL_CODE_LIMIT', '20')), window=600)


def mode() -> str:
    value = os.getenv('IC_EMAIL_MODE', '').strip().lower()
    return value if value in ('smtp', 'console') else 'off'


def digest(*parts) -> str:
    return hashlib.sha256('\x1f'.join(str(part) for part in parts).encode()).hexdigest()


class CodeRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    email: str = Field(max_length=254)

    @field_validator('email')
    @classmethod
    def valid_email(cls, value):
        value = value.strip().lower()
        if not EMAIL_PATTERN.fullmatch(value):
            raise ValueError('Enter a valid email address.')
        return value


class CodeCheck(CodeRequest):
    code: str = Field(pattern=r'^\s*\d{6}\s*$')


def send_email(to: str, code: str):
    """Send the code; raises on failure so the page can say the email could not be sent."""
    if mode() == 'console':
        log.warning('Sign-up code for %s: %s (IC_EMAIL_MODE=console, local use only)', to, code)
        return
    message = EmailMessage()
    message['From'] = os.getenv('IC_SMTP_FROM', '')
    message['To'] = to
    message['Subject'] = 'Your InternConnect sign-up code'
    message.set_content(f'Your InternConnect sign-up code is {code}.\n\nIt works for {CODE_MINUTES} minutes. '
                        'If you did not start a sign-up, you can ignore this email.\n')
    host, port = os.getenv('IC_SMTP_HOST', ''), int(os.getenv('IC_SMTP_PORT', '587'))
    user, password = os.getenv('IC_SMTP_USER', ''), os.getenv('IC_SMTP_PASSWORD', '')
    context = ssl.create_default_context()
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=15, context=context)
    else:
        server = smtplib.SMTP(host, port, timeout=15)
    with server:
        if port != 465:
            server.starttls(context=context)
        if user:
            server.login(user, password)
        server.send_message(message)


@router.get('/mode')
def code_mode():
    """Whether this server asks for an emailed code; the sign-up page reads it before showing the code field."""
    return {'mode': mode(), 'required': mode() != 'off', 'coordinatorKey': bool(os.getenv('IC_COORDINATOR_SIGNUP_KEY', ''))}


@router.post('')
def send_code(body: CodeRequest, request: Request):
    if mode() == 'off':
        return {'mode': 'off', 'required': False}
    if not send_limiter.allow(client_address(request)):
        raise HTTPException(429, 'Too many codes asked from this address. Wait a few minutes and try again.', headers={'Retry-After': '600'})
    code = f'{secrets.randbelow(1_000_000):06d}'
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT COUNT(*) AS sent, MAX(sent_at) > UTC_TIMESTAMP() - INTERVAL %s SECOND AS recent '
                       'FROM email_codes WHERE email=%s AND sent_at > UTC_TIMESTAMP() - INTERVAL 1 HOUR', (RESEND_SECONDS, body.email))
        row = cursor.fetchone() or {}
        if row.get('recent'):
            raise HTTPException(429, 'A code was just sent. Wait a minute before asking for another.', headers={'Retry-After': str(RESEND_SECONDS)})
        if (row.get('sent') or 0) >= PER_EMAIL_PER_HOUR:
            raise HTTPException(429, 'Too many codes for this email in the last hour. Try again later.', headers={'Retry-After': '3600'})
        cursor.execute('INSERT INTO email_codes (email,code_hash,sent_at,expires_at) VALUES '
                       '(%s,%s,UTC_TIMESTAMP(),UTC_TIMESTAMP() + INTERVAL %s MINUTE)', (body.email, digest(body.email, code), CODE_MINUTES))
    try:
        send_email(body.email, code)
    except Exception as error:  # noqa: BLE001 - any mail failure becomes one clear message
        log.error('Sign-up code email to %s failed: %s', body.email, error)
        raise HTTPException(503, 'The code could not be emailed right now. Try again in a few minutes.') from None
    return {'mode': mode(), 'required': True, 'minutes': CODE_MINUTES}


@router.post('/verify')
def verify_code(body: CodeCheck):
    if mode() == 'off':
        return {'emailToken': ''}
    code = body.code.strip()
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT id, code_hash, attempts FROM email_codes WHERE email=%s AND used_at IS NULL AND token_hash IS NULL '
                       'AND expires_at > UTC_TIMESTAMP() ORDER BY id DESC LIMIT 1 FOR UPDATE', (body.email,))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(400, 'This code has expired. Ask for a new one.')
        if row['attempts'] >= MAX_TRIES:
            raise HTTPException(400, 'Too many wrong codes. Ask for a new one.')
        if not secrets.compare_digest(row['code_hash'], digest(body.email, code)):
            cursor.execute('UPDATE email_codes SET attempts=attempts+1 WHERE id=%s', (row['id'],))
            connection.commit()   # the wrong try counts even though the request fails
            left = MAX_TRIES - row['attempts'] - 1
            raise HTTPException(400, 'Incorrect code.' + (f' {left} tries left.' if left else ' Ask for a new one.'))
        token = secrets.token_urlsafe(32)
        cursor.execute('UPDATE email_codes SET token_hash=%s, token_expires_at=UTC_TIMESTAMP() + INTERVAL %s MINUTE WHERE id=%s',
                       (digest(token), TOKEN_MINUTES, row['id']))
    return {'emailToken': token, 'minutes': TOKEN_MINUTES}


def consume(cursor, email: str, token: str):
    """Inside a sign-up transaction: refuse unless the token proves this email; mark it used (rolled back with the
    sign-up if the account cannot be created)."""
    if mode() == 'off':
        return
    email = (email or '').strip().lower()
    if not token:
        raise HTTPException(400, 'Confirm your email with the code we sent before creating the account.')
    cursor.execute('SELECT id FROM email_codes WHERE token_hash=%s AND email=%s AND used_at IS NULL '
                   'AND token_expires_at > UTC_TIMESTAMP() FOR UPDATE', (digest(token), email))
    row = cursor.fetchone()
    if not row:
        raise HTTPException(400, 'Your email confirmation expired. Ask for a new code.')
    cursor.execute('UPDATE email_codes SET used_at=UTC_TIMESTAMP() WHERE id=%s', (row['id'] if isinstance(row, dict) else row[0],))
