"""Session tokens in HttpOnly cookies (QA finding M2, 2026-12-03).

The browser keeps the session token in a cookie that page scripts cannot read, so an injected script cannot steal it.
Scripts and tools (e2e_check.py, check_api.py) may still send the same token as `Authorization: Bearer ...`.
Each role has its own cookie, so the routes of one role never read another role's session.
"""
import os
from fastapi import HTTPException, Request, Response

COOKIES = {'student': 'ic_student_session', 'coordinator': 'ic_coordinator_session', 'partnercompany': 'ic_partner_session'}
SESSION_SECONDS = 8 * 3600


def development():
    return os.getenv('IC_ENV', '').strip().lower() == 'development'


def bearer_token(request):
    scheme, _, value = (request.headers.get('authorization') or '').partition(' ')
    return value.strip() if scheme.lower() == 'bearer' and value.strip() else ''


def session_token(role):
    """A dependency that returns the caller's token for this role: the bearer header first, then the role's cookie."""
    def read(request: Request):
        token = bearer_token(request) or request.cookies.get(COOKIES[role], '')
        if not token:
            raise HTTPException(401, 'Sign in to continue.')
        return token
    read.__name__ = 'session_token_' + role
    return read


def secure(request):
    """Cookies need HTTPS everywhere except a development run on plain HTTP (localhost)."""
    if request is None:
        return not development()
    forwarded = (request.headers.get('x-forwarded-proto') or '').split(',')[0].strip().lower()
    return request.url.scheme == 'https' or forwarded == 'https' or not development()


def set_session(response: Response, role, token, request=None):
    """Sign this browser in as `role`; signing in ends any session of another role in the same browser."""
    for other, name in COOKIES.items():
        if other != role:
            clear_cookie(response, name, request)
    response.set_cookie(COOKIES[role], token, max_age=SESSION_SECONDS, httponly=True, samesite='strict',
                        secure=secure(request), path='/')


def clear_session(response: Response, role, request=None):
    clear_cookie(response, COOKIES[role], request)


def clear_cookie(response, name, request=None):
    response.delete_cookie(name, path='/', httponly=True, samesite='strict', secure=secure(request))
