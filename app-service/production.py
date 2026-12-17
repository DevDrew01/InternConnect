"""Settings a real server must have before the app API starts (PLAN.md Phase 13, D20).

Only with IC_ENV=production: a missing or unsafe setting stops the API at start-up with a list of what to fix, so a
server is never half set up. Local runs (start-local.cmd sets IC_ENV=development) and tests are not affected.
"""
import os
from urllib.parse import urlparse

MIN_SECRET = 32


def production(env=None) -> bool:
    return (env if env is not None else os.environ).get('IC_ENV', '').strip().lower() == 'production'


def problems(env=None) -> list[str]:
    """Plain-language list of what is wrong with a production configuration; empty when it is ready."""
    env = env if env is not None else os.environ
    found = []
    if len(env.get('IC_CAPTURE_SECRET', '')) < MIN_SECRET:
        found.append(f'IC_CAPTURE_SECRET must be a random value of at least {MIN_SECRET} characters (camera photo codes).')
    key = env.get('IC_DATA_KEY', '').strip()
    try:
        from cryptography.fernet import Fernet
        Fernet(key.encode())
    except Exception:
        found.append('IC_DATA_KEY must be a key made by manage.py generate-data-key (it encrypts stored photos, attendance coordinates and scanned files; keep a copy apart from backups).')
    user = env.get('IC_DB_USER', '').strip()
    if not user or user.lower() == 'root':
        found.append('IC_DB_USER must be a limited database account, not root.')
    if not env.get('IC_DB_PASSWORD', ''):
        found.append('IC_DB_PASSWORD must be set.')
    origins = [item.strip() for item in env.get('IC_APP_ALLOWED_ORIGINS', '').split(',') if item.strip()]
    if any(urlparse(item).scheme != 'https' for item in origins):
        found.append('IC_APP_ALLOWED_ORIGINS may list only https:// addresses.')
    if not [item for item in env.get('IC_TRUSTED_PROXIES', '').split(',') if item.strip()]:
        found.append('IC_TRUSTED_PROXIES must name the reverse proxy address (for example 127.0.0.1), so sign-in limits '
                     'count each visitor instead of the proxy.')
    if env.get('IC_EMAIL_MODE', '').strip().lower() != 'smtp':
        found.append('IC_EMAIL_MODE must be smtp, with IC_SMTP_HOST, IC_SMTP_FROM and the account settings, so sign-up '
                     'codes are really emailed.')
    elif not env.get('IC_SMTP_HOST', '').strip() or not env.get('IC_SMTP_FROM', '').strip():
        found.append('IC_SMTP_HOST and IC_SMTP_FROM must be set for email.')
    if not env.get('IC_COORDINATOR_SIGNUP_KEY', '') or len(env.get('IC_COORDINATOR_SIGNUP_KEY', '')) < 12:
        found.append('IC_COORDINATOR_SIGNUP_KEY must be set (at least 12 characters) and given only to real coordinators.')
    return found


def school_problems(school) -> list[str]:
    """What the school's settings file must say before real people sign up (PLAN.md Phase 17B)."""
    found = []
    if not (school.get('privacyContact') or '').strip():
        found.append('assets/school.json must name a "privacyContact" (who people ask about their data, for example the '
                     'data protection officer\'s email); the privacy notice shows it.')
    return found


def check_or_stop(env=None):
    """Raise at start-up when IC_ENV=production and something is missing."""
    if production(env):
        import school_settings   # reads IC_SCHOOL_FILE, which the same env may name
        found = problems(env) + school_problems(school_settings.SCHOOL)
        if found:
            raise RuntimeError('The app API is not ready for production:\n- ' + '\n- '.join(found))
