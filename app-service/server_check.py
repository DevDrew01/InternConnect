"""Check a server's settings before real people use it (PLAN.md Phase 17D).

`manage.py check-production` reads the settings of every school copy kept under one folder (default
/etc/internconnect, one sub-folder per school with app.env and school.json) and reports, in plain words, what is wrong.
Nothing is changed. With --database it also looks in each school's database for the local test accounts.

One school's secrets and database must never be another's, and a copied St. Jude file must not stand in for a new
school's own, so the checks compare the copies with each other as well as checking each one alone.
"""
import json
from pathlib import Path

import production
import school_settings

SHIPPED_FILE = school_settings.DEFAULT_FILE
SHIPPED_FOLDER = 'stjude'   # the one folder allowed to use the school file that ships with the project
MUST_DIFFER = ('IC_DB_NAME', 'IC_DB_USER', 'IC_DATA_KEY', 'IC_CAPTURE_SECRET', 'IC_COORDINATOR_SIGNUP_KEY', 'IC_PORT',
               'IC_APP_ALLOWED_ORIGINS')
SECRETS = ('IC_DATA_KEY', 'IC_CAPTURE_SECRET', 'IC_COORDINATOR_SIGNUP_KEY', 'IC_DB_PASSWORD', 'IC_SMTP_PASSWORD')
DEV_EMAIL_LIKE = 'dev.%@example.com'


def read_env(path) -> dict:
    """KEY=VALUE lines of an environment file; comments and blank lines are skipped."""
    values = {}
    for line in Path(path).read_text(encoding='utf-8-sig').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
            value = value[1:-1]
        values[key.strip()] = value
    return values


def find_copies(folder) -> list[dict]:
    """[{name, env, school_file}] for each sub-folder of `folder` that holds an app.env."""
    copies = []
    if not Path(folder).is_dir():
        return copies
    for child in sorted(Path(folder).iterdir()):
        env_file = child / 'app.env'
        if child.is_dir() and env_file.is_file():
            env = read_env(env_file)
            copies.append({'name': child.name, 'env': env,
                           'school_file': Path(env.get('IC_SCHOOL_FILE') or child / 'school.json')})
    return copies


def _same_school_file(path) -> bool:
    try:
        return json.loads(Path(path).read_text(encoding='utf-8-sig')) == json.loads(SHIPPED_FILE.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return False


def copy_problems(copy) -> list[str]:
    """What is wrong with one school's settings, each line starting with the school's folder name."""
    name, env = copy['name'], copy['env']
    found = list(production.problems({**env, 'IC_ENV': 'production'}))
    if env.get('IC_ENV', '').strip().lower() != 'production':
        found.append('IC_ENV must be production.')
    if not env.get('IC_PORT', '').strip().isdigit():
        found.append('IC_PORT must be the port this school\'s app API listens on (a number, different for every school).')
    try:
        school = school_settings.load(copy['school_file'])
    except school_settings.SettingsError as error:
        found.append(str(error))
    else:
        found.extend(production.school_problems(school))
        if name != SHIPPED_FOLDER and _same_school_file(copy['school_file']):
            found.append(f'school.json is St. Jude\'s file. Write this school\'s own name, programs, logos, email ending '
                         f'and privacy contact (only the "{SHIPPED_FOLDER}" copy may use it).')
    return [f'{name}: {line}' for line in found]


def clashes(copies) -> list[str]:
    """Settings that two schools share but must not."""
    found = []
    for key in MUST_DIFFER:
        seen = {}
        for copy in copies:
            value = copy['env'].get(key, '').strip()
            if not value:
                continue
            if value in seen:
                shown = value if key not in SECRETS else 'the same value'
                found.append(f"{seen[value]} and {copy['name']} share {key} ({shown}); every school needs its own.")
            else:
                seen[value] = copy['name']
    names = {}
    for copy in copies:
        try:
            school = school_settings.load(copy['school_file'])
        except school_settings.SettingsError:
            continue   # already reported by copy_problems
        for label, value in (('name', school['name']), ('controller', school['controller'])):
            other = names.setdefault((label, value), copy['name'])
            if other != copy['name']:
                found.append(f"{other} and {copy['name']} have the same school {label} in school.json.")
    return found


def dev_account_problems(cursor, name) -> list[str]:
    """Local test accounts (dev.*@example.com) must not exist on a server."""
    found = []
    for table, label in (('student_accounts', 'intern'), ('coordinator_accounts', 'coordinator'), ('partner_accounts', 'partner')):
        cursor.execute(f'SELECT COUNT(*) AS n FROM {table} WHERE email LIKE %s', (DEV_EMAIL_LIKE,))
        count = cursor.fetchone()['n']
        if count:
            found.append(f'{name}: {count} local test {label} account(s) ({DEV_EMAIL_LIKE}) exist; remove them before real use.')
    return found


def run(folder, with_database=False) -> list[str]:
    copies = find_copies(folder)
    if not copies:
        return [f'No school copies found in {folder} (each school needs a folder with app.env).']
    found = []
    for copy in copies:
        found.extend(copy_problems(copy))
    found.extend(clashes(copies))
    if with_database:
        import os
        from db import database
        for copy in copies:
            saved = {key: os.environ.get(key) for key in copy['env']}
            os.environ.update(copy['env'])
            try:
                with database() as connection:
                    found.extend(dev_account_problems(connection.cursor(dictionary=True), copy['name']))
            except Exception as error:   # a school whose database cannot be reached is a finding, not a crash
                found.append(f"{copy['name']}: the database could not be checked ({type(error).__name__}).")
            finally:
                for key, value in saved.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value
    return found
