from collections import OrderedDict
from contextlib import asynccontextmanager
from functools import lru_cache
import logging
import os
from pathlib import Path
import threading
import time

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
from sentence_transformers import SentenceTransformer

from matching import cosine_similarity, parse_threshold, rank_embeddings
from onet_skills import load_skill_catalog, normalize_skills
from onet_import import TABLE_COLUMNS
from onet_occupations import OccupationCatalog
from onet_skills import ONET_DATA_DIR
from careers import profile_text, rank_careers
from privacy import clean_skills, remove_identifiers
import resume_model
from resume_drafting import METHOD as DRAFT_METHOD, build_skill_index, new_skills, review_report


MODEL_NAME = 'sentence-transformers/all-MiniLM-L6-v2'
MODEL_PATH = Path(__file__).resolve().parent / 'models' / 'all-MiniLM-L6-v2'
# Similarity cutoff tau for "does this posting match". Development baseline 0.60 until calibrated (PLAN.md Phase 1).
MATCH_THRESHOLD = parse_threshold(os.getenv('IC_MATCH_THRESHOLD'))
# Development conveniences (any localhost origin, the interactive API pages) stay off unless IC_ENV=development,
# so a server that sets nothing is the safe one. start-local.cmd sets it for local work.
DEVELOPMENT = os.getenv('IC_ENV', '').strip().lower() == 'development'
# Build the career index when the service starts (PLAN.md Phase 8); IC_WARM_UP=0 turns it off.
WARM_UP = os.getenv('IC_WARM_UP', '1').strip() != '0'
log = logging.getLogger('internconnect.ai')


@asynccontextmanager
async def lifespan(_app):
    if resume_model.enabled():
        # Loaded here, alone and before any request: loading it while another model loads corrupted it in testing.
        try:
            resume_model.load()
        except Exception:
            log.warning('The resume model could not be loaded; resume lines stay rule-drafted.', exc_info=True)
    if WARM_UP:
        threading.Thread(target=warm_up, name='career-index', daemon=True).start()
    yield


app = FastAPI(title='InternConnect AI Service', lifespan=lifespan, **({} if DEVELOPMENT else {'docs_url': None, 'redoc_url': None, 'openapi_url': None}))
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in os.getenv('IC_AI_ALLOWED_ORIGINS', '').split(',')
        if origin.strip()
    ],
    allow_origin_regex=r'^https?://(localhost|127\.0\.0\.1)(:\d+)?$' if DEVELOPMENT else None,
    allow_methods=['GET', 'POST'],
    allow_headers=['Content-Type'],
)


class MatchRequest(BaseModel):
    student_skills: list[str] = Field(min_length=1)
    required_skills: list[str] = Field(min_length=1)

    @field_validator('student_skills', 'required_skills')
    @classmethod
    def trim_and_check_skills(cls, skills: list[str]) -> list[str]:
        cleaned = clean_skills(skills)   # no identifiers reach the model (D15)
        if not cleaned:
            raise ValueError('Provide at least one non-empty skill.')
        return cleaned


class CareerRequest(BaseModel):
    student_skills: list[str] = Field(min_length=1,max_length=200)
    resume_context: str = Field(default='',max_length=8000)
    limit: int = Field(default=5,ge=1,le=10)

    @field_validator('student_skills')
    @classmethod
    def valid_skills(cls,value):
        if any(len(skill.strip())>200 for skill in value):
            raise ValueError('Provide saved resume skills of up to 200 characters each.')
        cleaned=clean_skills(value)   # no identifiers reach the model (D15)
        if not cleaned:
            raise ValueError('Provide saved resume skills of up to 200 characters each.')
        return cleaned

    @field_validator('resume_context')
    @classmethod
    def context_without_identifiers(cls,value):
        return remove_identifiers(value)


_career_index = None
_career_lock = threading.Lock()


def career_index():
    """The O*NET occupations and their vectors, built once (about 25 s). Start-up builds it in the background
    (warm_up), so the first student who opens the fallback does not wait; a request during the build waits for it."""
    global _career_index
    with _career_lock:
        if _career_index is None:
            occupations=sorted(require_occupation_catalog().occupations.values(),key=lambda item:item['code'])
            if not occupations:
                raise HTTPException(503,'The career catalog is empty. Import the occupation data first.')
            vectors=get_model().encode([profile_text(item) for item in occupations],normalize_embeddings=True,convert_to_numpy=True)
            _career_index=(occupations,vectors)
        return _career_index


# Posting vectors are remembered by their exact skill text (PLAN.md Phase 8): every student of a class sends the same
# open postings, and encoding them again on each request made 20 students at once wait about 14 s. The same text always
# gives the same vector, so scores do not change. Only posting text is kept, never a student's skills.
ENCODING_CACHE_SIZE = max(0, int(os.getenv('IC_ENCODING_CACHE', '2048')))
_posting_vectors: OrderedDict = OrderedDict()
_posting_lock = threading.Lock()


def encode_with_cache(student_text: str, posting_texts: list[str]):
    """(student vector, [posting vectors]). Only posting texts not seen before are encoded, in one call with the student's."""
    known = {}
    with _posting_lock:
        for text in posting_texts:
            if text in _posting_vectors:
                _posting_vectors.move_to_end(text)
                known[text] = _posting_vectors[text]
    missing = [text for text in dict.fromkeys(posting_texts) if text not in known]
    vectors = get_model().encode([student_text] + missing, normalize_embeddings=True, convert_to_numpy=True)
    if missing:
        with _posting_lock:
            for text, vector in zip(missing, vectors[1:]):
                known[text] = vector
                if ENCODING_CACHE_SIZE:
                    _posting_vectors[text] = vector
                    _posting_vectors.move_to_end(text)
            while len(_posting_vectors) > ENCODING_CACHE_SIZE:
                _posting_vectors.popitem(last=False)
    return vectors[0], [known[text] for text in posting_texts]


def warm_up():
    """Load the model and build the career index in the background at start-up. A failure here is only logged: the
    service still starts, and the first request tries again and reports the problem as before."""
    try:
        started = time.perf_counter()
        career_index()
        log.info('Career index ready in %.1f s', time.perf_counter() - started)
    except Exception as error:  # noqa: BLE001 - missing model or O*NET files must not stop the service
        log.warning('Career index not built at start-up: %s', getattr(error, 'detail', error))


@app.post('/api/match/careers')
def career_matches(request:CareerRequest):
    try:
        occupations,vectors=career_index()
        # Separate skill and narrative embeddings so long skill lists cannot erase resume context.
        texts=['; '.join(request.student_skills)]
        if request.resume_context.strip():
            texts.append(request.resume_context.strip())
        encoded=get_model().encode(texts,normalize_embeddings=True,convert_to_numpy=True)
        vector=encoded.mean(axis=0)
        matches=rank_careers(vector,occupations,vectors,request.student_skills,request.limit)
    except RuntimeError:
        raise HTTPException(503,'The local career model is unavailable. Check the AI service setup.') from None
    return {'model':MODEL_NAME,'source':'O*NET 31.0','score_type':'semantic_alignment',
        'score_note':'Cosine similarity expressed as a percentage. This is not a hiring probability or a qualification assessment.',
        'matches':matches}


class PostingMatch(BaseModel):
    id: str
    required_skills: list[str] = Field(min_length=1)
    onet_soc_code: str | None = Field(default=None, pattern=r'^\d{2}-\d{4}\.\d{2}$')

    @field_validator('id')
    @classmethod
    def trim_posting_id(cls, posting_id: str) -> str:
        cleaned = posting_id.strip()
        if not cleaned:
            raise ValueError('Posting ID must not be empty.')
        return cleaned

    @field_validator('required_skills')
    @classmethod
    def trim_required_skills(cls, skills: list[str]) -> list[str]:
        cleaned = clean_skills(skills)   # no identifiers reach the model (D15)
        if not cleaned:
            raise ValueError('Provide at least one non-empty required skill.')
        return cleaned


class RankRequest(BaseModel):
    student_skills: list[str] = Field(min_length=1)
    postings: list[PostingMatch] = Field(min_length=1)

    @field_validator('postings')
    @classmethod
    def check_unique_ids(cls, postings: list[PostingMatch]) -> list[PostingMatch]:
        if len({posting.id for posting in postings}) != len(postings):
            raise ValueError('Posting IDs must be unique within a rank request.')
        return postings

    @field_validator('student_skills')
    @classmethod
    def trim_student_skills(cls, skills: list[str]) -> list[str]:
        cleaned = clean_skills(skills)   # no identifiers reach the model (D15)
        if not cleaned:
            raise ValueError('Provide at least one non-empty student skill.')
        return cleaned


@lru_cache(maxsize=1)
def get_model() -> SentenceTransformer:
    if not (MODEL_PATH / 'config.json').is_file():
        raise RuntimeError(
            f'Local model files are missing from {MODEL_PATH}. '
            'Run `python download_model.py` once during setup.'
        )
    return SentenceTransformer(str(MODEL_PATH), local_files_only=True)


@lru_cache(maxsize=1)
def get_onet_skill_catalog() -> tuple[str, ...]:
    return tuple(load_skill_catalog())


@lru_cache(maxsize=1)
def get_occupation_catalog() -> OccupationCatalog:
    return OccupationCatalog()


def require_occupation_catalog() -> OccupationCatalog:
    if any(not (ONET_DATA_DIR / name).is_file() for name in TABLE_COLUMNS):
        raise HTTPException(503, 'Import the O*NET ZIP with download_onet_data.py and restart the service.')
    return get_occupation_catalog()


@lru_cache(maxsize=1)
def get_skill_index():
    return build_skill_index(get_onet_skill_catalog())


class ReportRequest(BaseModel):
    report: str = Field(min_length=1, max_length=30000)

    @field_validator('report')
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError('Provide the report text.')
        return value


@app.post('/api/resume/draft')
def draft_resume(request: ReportRequest) -> dict:
    """Draft resume bullets from one approved report. Rule-based: no language model and nothing invented."""
    catalog = get_onet_skill_catalog()
    return {'method': DRAFT_METHOD, 'onet_version': '31.0', 'skills_available': bool(catalog),
            **review_report(request.report, get_skill_index())}


class EditRequest(ReportRequest):
    text: str = Field(min_length=1, max_length=500)


class RewordRequest(BaseModel):
    sentences: list[str] = Field(min_length=1, max_length=8)

    @field_validator('sentences')
    @classmethod
    def not_too_long(cls, values: list[str]) -> list[str]:
        if any(not value.strip() or len(value) > 2000 for value in values):
            raise ValueError('Provide sentences of up to 2000 characters each.')
        return values


@app.post('/api/resume/reword')
def reword_sentences(request: RewordRequest) -> dict:
    """Grammar suggestions from the local model (IC_RESUME_MODEL=1). The app service decides which to use."""
    if not resume_model.enabled():
        return {'enabled': False, 'model': resume_model.MODEL_NAME, 'lines': []}
    try:
        lines = resume_model.reword(request.sentences)
    except (RuntimeError, OSError, MemoryError) as error:
        log.warning('The resume model could not run.', exc_info=True)
        raise HTTPException(503, 'The resume model is not available.') from error
    return {'enabled': True, 'model': resume_model.MODEL_NAME, 'lines': lines}


@app.post('/api/resume/new-skills')
def edited_skills(request: EditRequest) -> dict:
    """The skills an edited bullet names that its report does not."""
    return {'skills_available': bool(get_onet_skill_catalog()), 'skills': new_skills(request.text, request.report, get_skill_index())}


@app.get('/health')
def health() -> dict[str, str]:
    return {'status': 'ok'}


@app.get('/api/onet/status')
def onet_status() -> dict:
    missing = [name for name in TABLE_COLUMNS if not (ONET_DATA_DIR / name).is_file()]
    return {
        'version': '31.0', 'ready': not missing, 'missing_files': missing,
        'skill_terms': len(set(get_onet_skill_catalog())),
        'occupations': len(get_occupation_catalog().occupations) if not missing else 0,
    }


@app.get('/api/onet/occupations')
def search_occupations(query: str = Query(min_length=1, max_length=150), limit: int = Query(default=10, ge=1, le=50)) -> dict:
    return {'version': '31.0', 'occupations': require_occupation_catalog().search(query, limit)}


@app.get('/api/onet/occupations/{code}')
def occupation_details(code: str) -> dict:
    occupation = require_occupation_catalog().get(code)
    if occupation is None:
        raise HTTPException(404, 'Unknown O*NET-SOC occupation code.')
    return {'version': '31.0', 'occupation': occupation}


@app.post('/api/match/score')
def score_match(request: MatchRequest) -> dict[str, float | str]:
    catalog = get_onet_skill_catalog()
    student_skills = normalize_skills(request.student_skills, catalog)
    required_skills = normalize_skills(request.required_skills, catalog)
    student_text = '; '.join(student_skills)
    job_text = '; '.join(required_skills)
    vectors = get_model().encode(
        [student_text, job_text],
        normalize_embeddings=True,
        convert_to_numpy=True,
    )
    score = cosine_similarity(vectors[0], vectors[1])
    return {'model': MODEL_NAME, 'similarity': round(score, 6)}


@app.post('/api/match/rank')
def rank_matches(request: RankRequest) -> dict[str, object]:
    contexts = {}
    for posting in request.postings:
        if posting.onet_soc_code:
            occupation = require_occupation_catalog().get(posting.onet_soc_code)
            if occupation is None:
                raise HTTPException(422, f'Unknown O*NET-SOC code: {posting.onet_soc_code}')
            contexts[posting.id] = {'code': occupation['code'], 'title': occupation['title']}
    catalog = get_onet_skill_catalog()
    student_skills = normalize_skills(request.student_skills, catalog)
    student_vector, posting_vectors = encode_with_cache('; '.join(student_skills), [
        '; '.join(normalize_skills(posting.required_skills, catalog))
        for posting in request.postings
    ])
    postings = [
        (posting.id, embedding)
        for posting, embedding in zip(request.postings, posting_vectors)
    ]
    matches = rank_embeddings(student_vector, postings, MATCH_THRESHOLD)
    for match in matches:
        if match['posting_id'] in contexts:
            match['onet_occupation'] = contexts[match['posting_id']]
    return {'model': MODEL_NAME, 'threshold': MATCH_THRESHOLD, 'matches': matches}
