"""Checks on a submitted report, shown to its coordinator before the report is approved (PLAN.md Phase 16, step 16D).

Three notices, none of which blocks, approves or accuses: the report is close to an earlier report (the same intern's
other reports, or a report of another intern in the coordinator's own classes); the intern has no credited attendance
in the days before submitting; or the drafting rules would draft no resume line from it, with the reasons. Only the
coordinator sees them; no intern ever sees another intern's report through this route.

Similarity is the share of three-word runs of content words that two reports have in common, counted against the
shorter report. Small words, words of the task's own title and instructions, and runs that many interns use are left
out, so short common phrases and the task's wording do not count. The limit is a setting that has NOT been set from
real reports yet (PLAN.md: "The similarity limit is set from real reports, not guessed"), and the page says so.
"""
import json
import logging
import os
import re
from datetime import timedelta
from http.client import HTTPException as ProtocolError
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Query
from db import database
from coordinator_auth import coordinator
from placement_stages import credited
from resume_bullets import checked_drafts, request_drafts
from localtime import local_date

router = APIRouter()
log = logging.getLogger(__name__)


def _setting(name, default, kind, low, high):
    try:
        value = kind(os.getenv(name, default))
    except ValueError:
        value = kind(default)
    return min(max(value, low), high)


COPY_LIMIT = _setting('IC_REPORT_COPY_LIMIT', '0.5', float, 0.05, 1.0)   # uncalibrated: to be set from real reports
COPY_LIMIT_CALIBRATED = False
ATTENDANCE_DAYS = _setting('IC_REPORT_ATTENDANCE_DAYS', '14', int, 1, 90)   # the user has not confirmed 14 days yet
RUN = 3              # words in one run
MIN_RUNS = 8         # a shorter report (after small words are taken out) is not compared
MIN_SHARED = 5       # fewer shared runs than this is never a copy
COMMON_SHARE = 0.25  # a run found in more than this share of the other interns' reports is a common phrase
COMMON_MIN_INTERNS = 8   # ... counted only when at least this many interns are compared
MAX_COMPARED = 1000  # most recent reports compared, to bound the work of one request
MAX_SHOWN = 5

SMALL = set('''a about above after again against all also am an and any are as at be been before being below between both but by
can could did do does doing done down during each either even ever every few for from further had has have having he her here
hers him his how i if in into is it its itself just me more most my myself no nor not now of off on once only or other our ours
out over own same she should so some still such than that the their them then there these they this those through to too under
until up us very was we were what when where which while who whom why will with would you your yours today yesterday tomorrow
week weeks day days morning afternoon evening really got get gets lot lots many much well'''.split())


def words(text):
    return [word for word in re.findall(r"[a-z0-9]+(?:'[a-z]+)?", (text or '').lower()) if word not in SMALL and len(word) > 1]


def runs(text, ignore=frozenset()):
    content = words(text)
    return {tuple(content[i:i + RUN]) for i in range(len(content) - RUN + 1)} - ignore


def similarity(mine, other):
    """Share of the shorter report's runs found in the other one. None when either is too short to compare."""
    if len(mine) < MIN_RUNS or len(other) < MIN_RUNS:
        return None
    shared = len(mine & other)
    return shared / min(len(mine), len(other)) if shared >= MIN_SHARED else 0.0


def common_runs(reports):
    """Runs used by many different interns: common phrases, not copying."""
    interns = {}
    for item in reports:
        for run in item['runs']:
            interns.setdefault(run, set()).add(item['student_id'])
    count = len({item['student_id'] for item in reports})
    if count < COMMON_MIN_INTERNS:
        return frozenset()
    return frozenset(run for run, who in interns.items() if len(who) > COMMON_SHARE * count)


def near_copies(raw, student_id, task_ignore, others):
    """Earlier reports close to this one, most similar first; None when this report is too short to compare.
    `others` are dicts with raw, student_id, name, title and submitted_at."""
    for item in others:
        item['runs'] = runs(item['raw'], task_ignore)
    common = common_runs(others)
    mine = runs(raw, task_ignore) - common
    if len(mine) < MIN_RUNS:
        return None
    found = []
    for item in others:
        score = similarity(mine, item['runs'] - common)
        if score is not None and score >= COPY_LIMIT:
            found.append((score, item))
    found.sort(key=lambda pair: -pair[0])
    return [dict(percent=round(score * 100), sameIntern=item['student_id'] == student_id, name=item['name'],
                 taskTitle=item['title'], submitted=local_date(item['submitted_at']).isoformat()) for score, item in found[:MAX_SHOWN]]


def payload_of(value):
    return json.loads(value) if isinstance(value, str) else value


def recent_hours(cursor, student_id, submitted_at):
    """Credited hours in the ATTENDANCE_DAYS days up to the day the report was submitted (Philippine dates)."""
    last = local_date(submitted_at)
    first = last - timedelta(days=ATTENDANCE_DAYS)
    cursor.execute('SELECT payload,review FROM student_attendance WHERE student_id=%s AND work_date BETWEEN %s AND %s', (student_id, first, last))
    hours = sum(credited(payload_of(row['payload']), row['review']) for row in cursor.fetchall())
    return dict(days=ATTENDANCE_DAYS, start=first.isoformat(), end=last.isoformat(), hours=round(hours, 2))


def draft_preview(raw):
    """What the drafting rules would make of the report, without saving anything. None when the AI service cannot say."""
    try:
        method, drafts, skipped = checked_drafts(request_drafts(raw))
    except (OSError, ProtocolError, ValueError, KeyError, TypeError):
        log.warning('Draft preview unavailable.', exc_info=True)
        return None
    reasons = {}
    for _source, reason, _skills in skipped:
        reasons[reason] = reasons.get(reason, 0) + 1
    return dict(method=method, count=len(drafts),
                reasons=[dict(reason=reason, count=count) for reason, count in sorted(reasons.items(), key=lambda pair: -pair[1])])


@router.get('/api/coordinator/tasks/{task_id}/report-checks')
def report_checks(task_id: str, email: Annotated[str, Query(min_length=3, max_length=254)], account=Depends(coordinator)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute('SELECT t.payload FROM classwork_tasks t JOIN coordinator_batches o ON o.class_code=t.class_code '
                       'WHERE t.id=%s AND o.coordinator_id=%s', (task_id, account['id']))
        task = cursor.fetchone()
        if not task:
            raise HTTPException(404, 'Task not found.')
        cursor.execute('SELECT r.student_id,r.raw,r.status,r.version,r.submitted_at FROM narrative_reports r JOIN student_accounts s ON s.id=r.student_id '
                       'WHERE r.task_id=%s AND s.email=%s', (task_id, email.strip().lower()))
        report = cursor.fetchone()
        if not report:
            raise HTTPException(404, 'Report not found.')
        # The same intern's other reports, and every report of the interns in this coordinator's classes.
        cursor.execute('SELECT r.student_id,r.raw,r.submitted_at,s.name,t.payload FROM narrative_reports r '
                       'JOIN student_accounts s ON s.id=r.student_id JOIN classwork_tasks t ON t.id=r.task_id '
                       'WHERE NOT (r.task_id=%s AND r.student_id=%s) AND (r.student_id=%s OR s.class_code IN '
                       '(SELECT class_code FROM coordinator_batches WHERE coordinator_id=%s)) '
                       'ORDER BY r.submitted_at DESC LIMIT %s', (task_id, report['student_id'], report['student_id'], account['id'], MAX_COMPARED))
        others = [dict(row, title=payload_of(row['payload']).get('title', '')) for row in cursor.fetchall()]
        attendance = recent_hours(cursor, report['student_id'], report['submitted_at'])
    task = payload_of(task['payload'])
    task_ignore = frozenset(runs(task.get('title', '') + '\n' + task.get('instructions', '')))
    copies = near_copies(report['raw'], report['student_id'], task_ignore, others)
    drafts = draft_preview(report['raw'])   # no database connection is held meanwhile

    notices = []
    for copy in copies or []:
        who = 'this intern’s own report' if copy['sameIntern'] else copy['name'] + '’s report'
        notices.append(dict(kind='copy', text=f"About {copy['percent']}% of this report matches {who} for “{copy['taskTitle']}” (submitted {copy['submitted']})."))
    if attendance['hours'] <= 0:
        notices.append(dict(kind='attendance', text=f"No credited attendance from {attendance['start']} to {attendance['end']}, "
                                                    f"the {ATTENDANCE_DAYS} days before this report was submitted."))
    if drafts is not None and drafts['count'] == 0:
        notices.append(dict(kind='drafts', text='The drafting rules would draft no resume line from this report.'))
    return dict(status=report['status'], version=report['version'], notices=notices, copies=copies or [],
                comparedReports=len(others), tooShortToCompare=copies is None, attendance=attendance, drafts=drafts,
                settings=dict(copyLimitPercent=round(COPY_LIMIT * 100), copyLimitCalibrated=COPY_LIMIT_CALIBRATED,
                              attendanceDays=ATTENDANCE_DAYS))
