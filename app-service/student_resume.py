"""Self-declared resume content, scoped to the authenticated student."""
import base64
import json
import re
import unicodedata
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator, model_validator
from db import database
from student_auth import student

router = APIRouter(prefix='/api/student')
FIELDS = {'ed-name', 'ed-phone', 'ed-email', 'ed-objective', 'ed-workexp',
          'ed-education', 'ed-educationProgram', 'ed-educationSchool', 'ed-coursework',
          'ed-thesisTitle', 'ed-thesisRole', 'ed-volunteer', 'ed-awards'}
FIELDS.update('ed-'+prefix+kind for prefix in ('work','education','project') for kind in ('Start','End'))


# Look-alike letters and digits read as the letter they imitate, so "V3rif1ed" or a Cyrillic "е" cannot pass.
LOOK_ALIKES = str.maketrans({'0': 'o', '1': 'i', '!': 'i', '|': 'i', 'l': 'i', '3': 'e', '4': 'a', '@': 'a', '5': 's', '$': 's', '7': 't', '+': 't',
                             'а': 'a', 'е': 'e', 'ё': 'e', 'о': 'o', 'р': 'p', 'с': 'c', 'у': 'y', 'х': 'x',
                             'і': 'i', 'ї': 'i', 'ј': 'j', 'ѕ': 's', 'ԁ': 'd', 'һ': 'h', 'н': 'h', 'т': 't',
                             'к': 'k', 'м': 'm', 'в': 'b', 'и': 'n', 'ν': 'v', 'ο': 'o', 'ι': 'i', 'ε': 'e',
                             'τ': 't', 'κ': 'k', 'ρ': 'p', 'α': 'a', 'η': 'n', 'ѵ': 'v'})
RESERVED_MESSAGE = ('A section title cannot say "verified", "InternConnect" or "coordinator approved". '
                    "Only the system's own section uses those words.")


def reserved_title(title):
    """Whether a self-declared section title could pass for content the system verified (PLAN.md Phase 16, step 16E)."""
    text = unicodedata.normalize('NFKD', unicodedata.normalize('NFKC', str(title or '')).casefold())
    text = ''.join(char for char in text if not unicodedata.combining(char)).translate(LOOK_ALIKES)
    letters = re.sub(r'[^a-z]', '', text)
    return 'verif' in letters or 'internconnect' in letters or ('coordinator' in letters and 'approv' in letters)


class CustomSection(BaseModel):
    title: str = Field(max_length=200)
    text: str = Field(max_length=10000)

    @field_validator('title')
    @classmethod
    def not_reserved(cls, value):
        if reserved_title(value):
            raise ValueError(RESERVED_MESSAGE)
        return value


class WorkExperience(BaseModel):
    text: str = Field(min_length=1, max_length=10000)
    position: str = Field(default='', max_length=200)
    company: str | None = Field(default=None, max_length=200)
    location: str = Field(default='', max_length=200)
    bullets: list[str] = Field(default_factory=list, max_length=100)
    start: str = Field(default='', max_length=7)
    end: str = Field(default='', max_length=7)

    @model_validator(mode='after')
    def valid_dates(self):
        if not self.text.strip():
            raise ValueError('Add an experience description.')
        if any(not text.strip() or len(text)>2000 for text in self.bullets):
            raise ValueError('Each experience bullet must contain 1 to 2000 characters.')
        if self.start or self.end:
            if not all(re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', date) for date in (self.start, self.end)) or self.end < self.start:
                raise ValueError('Choose valid experience months in chronological order.')
        return self


class Resume(BaseModel):
    fields: dict[str, str] = Field(default_factory=dict)
    workExperiences: list[WorkExperience] | None = Field(default=None, max_length=50)
    soft: list[str] = Field(default_factory=list, max_length=200)
    hard: list[str] = Field(default_factory=list, max_length=200)
    thesisOn: bool = False
    certsOn: bool = False
    photoOn: bool = False
    certs: list[list[str]] = Field(default_factory=list, max_length=5)
    langs: list[bool | str] = Field(default_factory=list, max_length=30)
    custom: list[CustomSection] = Field(default_factory=list, max_length=30)
    savedAt: str = Field(default='', max_length=100)
    pdf: str = Field(default='', max_length=255)
    pdfData: str = Field(default='', max_length=2000100)

    @field_validator('fields')
    @classmethod
    def editable_fields(cls, value):
        if set(value) - FIELDS or any(len(text) > 10000 for text in value.values()):
            raise ValueError('Invalid resume fields or field too long.')
        for prefix in ('work','education','project'):
            start,end=(value.get('ed-'+prefix+kind,'') for kind in ('Start','End'))
            if start or end:
                if not all(re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',date) for date in (start,end)) or end<start:
                    raise ValueError('Choose valid start and end months in chronological order.')
        return value

    @field_validator('soft', 'hard')
    @classmethod
    def skill_lengths(cls, value):
        if any(not text.strip() or len(text) > 200 for text in value):
            raise ValueError('Skills must contain 1 to 200 characters.')
        return value

    @field_validator('certs')
    @classmethod
    def certifications(cls, value):
        if any(len(row) > 3 or any(len(text) > 200 for text in row) for row in value):
            raise ValueError('Invalid certification.')
        return value

    @field_validator('pdfData')
    @classmethod
    def pdf_content(cls, value):
        if value:
            prefix = 'data:application/pdf;base64,'
            if not value.startswith(prefix):
                raise ValueError('Use a PDF attachment.')
            try:
                decoded = base64.b64decode(value[len(prefix):], validate=True)
            except ValueError:
                raise ValueError('Invalid PDF attachment.') from None
            if len(decoded) > 1500000 or not decoded.startswith(b'%PDF-'):
                raise ValueError('Use a PDF under 1.5 MB.')
        return value


class Photo(BaseModel):
    avatar: str = Field(max_length=1400000)

    @field_validator('avatar')
    @classmethod
    def image(cls, value):
        if not value:
            return value
        prefixes = {'data:image/jpeg;base64,': b'\xff\xd8\xff',
                    'data:image/png;base64,': b'\x89PNG\r\n\x1a\n',
                    'data:image/webp;base64,': b'RIFF'}
        for prefix, signature in prefixes.items():
            if value.startswith(prefix):
                try:
                    decoded = base64.b64decode(value[len(prefix):], validate=True)
                except ValueError:
                    break
                if len(decoded) <= 1048576 and decoded.startswith(signature):
                    if signature == b'RIFF' and decoded[8:12] != b'WEBP':
                        break
                    return value
        raise ValueError('Choose a PNG, JPG or WebP photo under 1 MB.')


RESUME_AUDIT_MINUTES = 30   # the page saves after each change; one entry per sitting keeps the trail readable


@router.put('/resume')
def save_resume(body: Resume, account=Depends(student)):
    from audit import record   # audit imports coordinator_auth, which imports this module
    payload = body.model_dump()
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT payload FROM student_resumes WHERE account_id=%s FOR UPDATE', (account['id'],))
        old = cursor.fetchone()
        cursor.execute('INSERT INTO student_resumes (account_id,payload,updated_at) VALUES (%s,%s,UTC_TIMESTAMP()) ON DUPLICATE KEY UPDATE payload=VALUES(payload),updated_at=UTC_TIMESTAMP()',
                       (account['id'], json.dumps(payload)))
        previous = old and old['payload']
        if isinstance(previous, (str, bytes, bytearray)):
            previous = json.loads(previous)
        if previous != payload:
            cursor.execute("SELECT id FROM audit_events WHERE class_code=%s AND actor_role='student' AND actor_id=%s AND resource_id='resume' "
                           'AND created_at > UTC_TIMESTAMP() - INTERVAL %s MINUTE LIMIT 1', (account['class_code'], account['id'], RESUME_AUDIT_MINUTES))
            if not cursor.fetchone():
                record(cursor, account['class_code'], 'student', account['id'], account['id'], 'resume', 'Saved the self-declared resume')
    return {'ok': True}


@router.put('/profile/photo')
def save_photo(body: Photo, account=Depends(student)):
    with database() as connection:
        connection.cursor().execute('UPDATE student_accounts SET avatar=%s WHERE id=%s', (body.avatar, account['id']))
    return {'ok': True}
