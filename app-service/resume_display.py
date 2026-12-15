"""Which approved bullets show on the intern's resume, and in what order (PLAN.md Phase 16, step 16H).

The intern picks lines and their order, never the words: this route takes bullet ids only. A hidden bullet stays
stored, sealed and approved; it is only left off the resume, the PDF code and new job applications, and the company's
copy says how many of the approved lines are shown. With no choice saved, every approved line shows in report order,
and a line approved after the choice was saved shows at the end.
"""
import json
import re
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from db import database
from student_auth import student
from resume_bullets import approved_bullets
from alumni import is_alumni
from audit import AUDIT_INSERT

router = APIRouter()
SIMILAR = 0.6        # share of content words two lines have in common to be grouped as similar
MAX_IDS = 1000
SMALL = set('''a an and the of to in on for with at by from into as or was were is are be been this that these those
my our their his her its it i we they under over during each all also'''.split())


def content_words(text):
    """Content words, with a plain -s, -ed or -ing ending and a final -e taken off, so "Filed invoices" and "filing invoice" match."""
    found = set()
    for word in re.findall(r'[a-z0-9]+', (text or '').lower()):
        if word in SMALL or len(word) < 2:
            continue
        for ending in ('ing', 'ed', 's'):
            if word.endswith(ending) and len(word) - len(ending) >= 3:
                word = word[:-len(ending)]
                break
        if word.endswith('e') and len(word) >= 4:   # "invoice" and "invoic(ed)", "update" and "updat(ed)"
            word = word[:-1]
        found.add(word)
    return found


def similar(one, two):
    if not one or not two:
        return False
    return len(one & two) / len(one | two) >= SIMILAR


def groups(bullets):
    """A group number for each bullet that is similar to at least one other; None for the rest. Numbers start at 1."""
    words = [content_words(item['text']) for item in bullets]
    parent = list(range(len(bullets)))

    def root(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for first in range(len(bullets)):
        for second in range(first + 1, len(bullets)):
            if similar(words[first], words[second]):
                parent[root(second)] = root(first)
    sizes = {}
    for index in range(len(bullets)):
        sizes[root(index)] = sizes.get(root(index), 0) + 1
    numbers, result = {}, []
    for index in range(len(bullets)):
        key = root(index)
        result.append(numbers.setdefault(key, len(numbers) + 1) if sizes[key] > 1 else None)
    return result


def load_choice(cursor, student_id):
    cursor.execute('SELECT payload FROM resume_bullet_display WHERE student_id=%s', (student_id,))
    row = cursor.fetchone()
    if not row:
        return [], set()
    payload = json.loads(row['payload']) if isinstance(row['payload'], (str, bytes)) else row['payload']
    return [int(item) for item in payload.get('order', [])], {int(item) for item in payload.get('hidden', [])}


def arrange(bullets, order, hidden):
    """The approved bullets in the intern's order, each with hidden True or False. Unknown ids in the choice are ignored."""
    place = {bullet_id: index for index, bullet_id in enumerate(order)}
    ranked = sorted(enumerate(bullets), key=lambda pair: (place.get(pair[1]['id'], len(place)), pair[0]))
    return [dict(item, hidden=item['id'] in hidden) for _index, item in ranked]


def shown_bullets(cursor, student_id):
    """(the lines that show, in order; how many approved lines there are). Needs a dictionary cursor."""
    bullets = arrange(approved_bullets(cursor, [student_id]), *load_choice(cursor, student_id))
    return [item for item in bullets if not item['hidden']], len(bullets)


def verified_skills(items):
    """The O*NET skills named by these approved lines, each once (any case), in the lines' order."""
    seen, skills = set(), []
    for item in items:
        for skill in item.get('skills') or []:
            if skill.lower() not in seen:
                seen.add(skill.lower())
                skills.append(skill)
    return skills


def task_titles(cursor, task_ids):
    if not task_ids:
        return {}
    cursor.execute('SELECT id,payload FROM classwork_tasks WHERE id IN (' + ','.join(['%s'] * len(task_ids)) + ')', tuple(task_ids))
    titles = {}
    for row in cursor.fetchall():
        payload = json.loads(row['payload']) if isinstance(row['payload'], (str, bytes)) else row['payload']
        titles[row['id']] = payload.get('title', '')
    return titles


def listing(cursor, student_id):
    bullets = arrange(approved_bullets(cursor, [student_id]), *load_choice(cursor, student_id))
    titles = task_titles(cursor, sorted({item['taskId'] for item in bullets}))
    numbers = groups(bullets)
    return {'bullets': [dict(id=item['id'], text=item['text'], taskId=item['taskId'], taskTitle=titles.get(item['taskId'], ''),
                             hidden=item['hidden'], group=number) for item, number in zip(bullets, numbers)],
            'shown': sum(1 for item in bullets if not item['hidden']), 'total': len(bullets)}


class DisplayChoice(BaseModel):
    # Ids only: there is no field for words, and any other field is refused.
    model_config = ConfigDict(extra='forbid')
    order: Annotated[list[int], Field(max_length=MAX_IDS)]
    hidden: Annotated[list[int], Field(max_length=MAX_IDS)] = []


@router.get('/api/student/resume-bullets/display')
def display(account=Depends(student)):
    with database() as connection:
        return listing(connection.cursor(dictionary=True), account['id'])


@router.get('/api/student/match-profile')
def match_profile(account=Depends(student)):
    """Stage 2 (alumni): the skills of the approved lines they show join their self-declared skills for job matching.
    Stage 1 (interns) matches on self-declared skills only, so no verified skills are given."""
    if not is_alumni(account):
        return {'stage': 1, 'verifiedSkills': [], 'lines': 0}
    with database() as connection:
        shown, _ = shown_bullets(connection.cursor(dictionary=True), account['id'])
    return {'stage': 2, 'verifiedSkills': verified_skills(shown), 'lines': len(shown)}


@router.put('/api/student/resume-bullets/display')
def choose(body: DisplayChoice, account=Depends(student)):
    if len(set(body.order)) != len(body.order):
        raise HTTPException(400, 'A line is listed twice.')
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT id FROM student_accounts WHERE id=%s FOR UPDATE', (account['id'],))   # one choice at a time per intern
        cursor.fetchone()
        current = {item['id'] for item in approved_bullets(cursor, [account['id']])}
        if set(body.order) != current or not set(body.hidden) <= current:
            raise HTTPException(409, 'Your verified lines changed since this page was opened. Reload the page and choose again.')
        hidden = sorted(set(body.hidden))
        cursor.execute('INSERT INTO resume_bullet_display (student_id,payload,updated_at) VALUES (%s,%s,UTC_TIMESTAMP()) '
                       'ON DUPLICATE KEY UPDATE payload=VALUES(payload),updated_at=VALUES(updated_at)',
                       (account['id'], json.dumps({'order': body.order, 'hidden': hidden})))
        cursor.execute(AUDIT_INSERT, (account['class_code'], 'student', account['id'], account['id'], 'resume-display',
                                      f'Chose the verified resume lines to show: {len(current) - len(hidden)} of {len(current)}', 'Success'))
        return listing(cursor, account['id'])
