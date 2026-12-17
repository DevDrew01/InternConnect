"""School settings from one file, assets/school.json (PLAN.md Phase 11, D18).

The API reads the file once at start-up and refuses to start when a value is missing or invalid, so a wrong file
is found before anyone signs in. The pages read the same file through assets/js/core/school.js. Set IC_SCHOOL_FILE
to use another file (tests, or another school's installation). Times stay Philippine time (UTC+8) in code, and the
GPS accuracy limit stays the IC_GPS_ACCURACY_LIMIT_M setting.

Required hours: each program has a default here; a coordinator may change their own program's value, which is kept
in the program_settings table (program_hours.py). A program with no row uses the default from this file.
"""
import json
import os
import re
from pathlib import Path

DEFAULT_FILE = Path(__file__).resolve().parent.parent / 'assets' / 'school.json'
MIN_HOURS, MAX_HOURS = 1, 2000


class SettingsError(ValueError):
    pass


def _text(data, key, limit=200):
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise SettingsError(f'"{key}" must be a non-empty text of at most {limit} characters.')
    return value.strip()


def _hours(value, where):
    if isinstance(value, bool) or not isinstance(value, int) or not MIN_HOURS <= value <= MAX_HOURS:
        raise SettingsError(f'{where} must be a whole number of hours from {MIN_HOURS} to {MAX_HOURS}.')
    return value


def validate(data):
    """The settings as a clean dict, or SettingsError naming the first problem."""
    if not isinstance(data, dict):
        raise SettingsError('The file must hold one JSON object.')
    domain = _text(data, 'emailDomain', 100).lower()
    if not re.fullmatch(r'[a-z0-9-]+(\.[a-z0-9-]+)+', domain):
        raise SettingsError('"emailDomain" must look like example.edu.ph (no @).')
    logos = data.get('logos')
    if not isinstance(logos, dict):
        raise SettingsError('"logos" must have "left" and "right" image paths.')
    left, right = _text(logos, 'left'), _text(logos, 'right')
    programs = data.get('programs')
    if not isinstance(programs, list) or not programs:
        raise SettingsError('"programs" must list at least one program.')
    clean, names, codes = [], set(), set()
    for number, program in enumerate(programs, start=1):
        if not isinstance(program, dict):
            raise SettingsError(f'Program {number} must be an object with name, code and requiredHours.')
        name, code = _text(program, 'name', 150), _text(program, 'code', 20)
        if name.casefold() in names or code.casefold() in codes:
            raise SettingsError(f'Program {number} repeats a name or code.')
        names.add(name.casefold())
        codes.add(code.casefold())
        clean.append({'name': name, 'code': code, 'requiredHours': _hours(program.get('requiredHours'), f'"{name}" requiredHours')})
    meters = data.get('geofenceMeters')
    if isinstance(meters, bool) or not isinstance(meters, int) or not 10 <= meters <= 5000:
        raise SettingsError('"geofenceMeters" must be a whole number from 10 to 5000.')
    name = _text(data, 'name')
    # Privacy notice (PLAN.md Phase 17B): the school is the data controller; both fields are optional here and
    # required in production (production.school_problems). retentionYears is how long OJT records are kept.
    controller = data.get('controller', name)
    contact = data.get('privacyContact', '')
    if not isinstance(controller, str) or not controller.strip() or len(controller) > 200:
        raise SettingsError('"controller" must be a non-empty text of at most 200 characters.')
    if not isinstance(contact, str) or len(contact) > 200 or '<' in contact + controller or '>' in contact + controller:
        raise SettingsError('"privacyContact" must be text of at most 200 characters, without < or >.')
    years = data.get('retentionYears', 5)
    if isinstance(years, bool) or not isinstance(years, int) or not 1 <= years <= 20:
        raise SettingsError('"retentionYears" must be a whole number of years from 1 to 20.')
    return {'name': name, 'shortName': _text(data, 'shortName', 100), 'emailDomain': domain,
            'controller': controller.strip(), 'privacyContact': contact.strip(), 'retentionYears': years,
            'logos': {'left': left, 'right': right}, 'programs': clean,
            'requiredHours': _hours(data.get('requiredHours'), '"requiredHours"'), 'geofenceMeters': meters}


def load(path=None):
    path = Path(path or os.getenv('IC_SCHOOL_FILE') or DEFAULT_FILE)
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
    except FileNotFoundError:
        raise SettingsError(f'School settings file not found: {path}') from None
    except json.JSONDecodeError as error:
        raise SettingsError(f'School settings file {path} is not valid JSON: {error}') from None
    try:
        return validate(data)
    except SettingsError as error:
        raise SettingsError(f'School settings file {path}: {error}') from None


SCHOOL = load()


def default_hours(program):
    """The file's required hours for a program; the school-wide default for a program the file does not list."""
    for item in SCHOOL['programs']:
        if item['name'] == program:
            return item['requiredHours']
    return SCHOOL['requiredHours']


def _marks(values):
    return ','.join(['%s'] * len(values))


def hours_by_class(cursor, class_codes):
    """{class code: required hours} for the program of each class. Needs a dictionary cursor."""
    codes = sorted({code for code in class_codes if code})
    if not codes:
        return {}
    cursor.execute('SELECT b.code,b.program,ps.required_hours FROM student_batches b LEFT JOIN program_settings ps '
                   f'ON ps.program=b.program WHERE b.code IN ({_marks(codes)})', tuple(codes))
    return {row['code']: row['required_hours'] or default_hours(row['program']) for row in cursor.fetchall()}


def hours_for_program(cursor, program):
    """Required hours for one program: the coordinator's value when set, else the file's default."""
    cursor.execute('SELECT required_hours FROM program_settings WHERE program=%s', (program,))
    row = cursor.fetchone()
    return row['required_hours'] if row else default_hours(program)
