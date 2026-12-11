"""Signed partner agreements (MOA/MOU), the date each is valid until, and the expiry alerts they raise."""
import json
from datetime import date, datetime, time, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from db import database
import field_crypto
from coordinator_auth import coordinator
from partner_auth import partner
from placements import Evidence
from vault_letters import company_scope
from audit import AUDIT_INSERT

router = APIRouter()
# The directory page has always called an agreement "expiring soon" this many days ahead.
WARNING_DAYS = 90
LOCAL = timedelta(hours=8)   # Philippine time; dates are stored without a zone, times in UTC

SUMMARY = ('SELECT c.id AS company_id,c.name AS company,c.class_code,a.id AS agreement_id,a.valid_until,a.owner_role,'
           'a.uploaded_at,a.verified_at FROM companies c LEFT JOIN company_agreements a ON a.company_id=c.id ')
COLUMNS = ("SELECT a.id,a.company_id,a.valid_until,a.owner_role,a.owner_id,a.uploaded_at,a.verified_at,"
           "JSON_UNQUOTE(JSON_EXTRACT(a.payload,'$.name')) AS name,c.name AS company,c.class_code")
FROM = ' FROM company_agreements a JOIN companies c ON c.id=a.company_id '
OWNED_BATCH = 'JOIN coordinator_batches o ON o.class_code=c.class_code WHERE o.coordinator_id=%s'


class AgreementUpload(BaseModel):
    company: str = Field(min_length=1, max_length=200)
    classCode: str = Field(min_length=1, max_length=100)
    validUntil: date
    file: Evidence

    @field_validator('validUntil')
    @classmethod
    def plausible(cls, value):
        # A past date is allowed: an agreement that has already ended can still be recorded.
        if not date(2000, 1, 1) <= value <= today() + timedelta(days=365 * 20):
            raise ValueError('Check the date the agreement is valid until.')
        return value


def today():
    return (datetime.now(timezone.utc) + LOCAL).date()


def counts(row):
    """The coordinator's own upload counts at once; a partner's upload counts once the coordinator verifies it."""
    return row['owner_role'] == 'coordinator' or row['verified_at'] is not None


def standing(valid_until, on):
    if valid_until is None:
        return 'No MOA date', None
    days = (valid_until - on).days
    return ('Expired' if days < 0 else 'Expiring Soon' if days <= WARNING_DAYS else 'Active'), days


def summaries(cursor, where, args, on=None):
    """One entry per company. The latest date among the agreements that count is the company's expiry date."""
    on = on or today()
    cursor.execute(SUMMARY + where + ' ORDER BY c.id,a.id', args)
    found = {}
    for row in cursor.fetchall():
        item = found.setdefault(row['company_id'], dict(companyId=row['company_id'], company=row['company'], classCode=row['class_code'],
                                                        validUntil=None, since=None, documents=0, waiting=0))
        if row['agreement_id'] is None:
            continue
        item['documents'] += 1
        if not counts(row):
            item['waiting'] += 1
        elif item['validUntil'] is None or row['valid_until'] > item['validUntil']:
            item.update(validUntil=row['valid_until'], since=row['verified_at'] or row['uploaded_at'])
    for item in found.values():
        item['status'], item['daysLeft'] = standing(item['validUntil'], on)
    return list(found.values())


def alerts(cursor, where, args, for_partner=False, on=None):
    """Companies whose agreement has ended or ends within the warning window, as notification entries."""
    result = []
    for item in summaries(cursor, where, args, on):
        if item['status'] not in ('Expiring Soon', 'Expired'):
            continue
        end, days, expired = item['validUntil'], item['daysLeft'], item['status'] == 'Expired'
        whose = 'Your MOA with the school' if for_partner else item['company'] + "'s MOA"
        if expired:
            message = f'{whose} ended on {end.isoformat()}.'
        else:
            left = 'ends today' if days == 0 else f'{days} day{"" if days == 1 else "s"} left'
            message = f'{whose} is valid until {end.isoformat()} ({left}).'
        if item['waiting']:
            message += ' An uploaded agreement is waiting for verification.'
        # Dated when this stage began, so the entry keeps its place; a new stage is a new unread entry.
        began = end + timedelta(days=1) if expired else end - timedelta(days=WARNING_DAYS)
        at = max(datetime.combine(began, time.min) - LOCAL, item['since'])
        result.append(dict(identity=f'moa:{item["companyId"]}:{end.isoformat()}:{"expired" if expired else "soon"}',
                           title='MOA expired' if expired else 'MOA expiring soon', message=message, at=at, classCode=item['classCode']))
    return result


def public(item):
    return {key: value.isoformat() if isinstance(value, date) else value for key, value in item.items() if key != 'since'}


def document(row, role, account):
    own = role == row['owner_role'] and account['id'] == row['owner_id']
    verified = counts(row)
    return dict(id=row['id'], name=row['name'], company=row['company'], validUntil=row['valid_until'].isoformat(),
                owner='hr' if row['owner_role'] == 'partner' else 'coordinator',
                uploadedAt=(row['uploaded_at'] + LOCAL).date().isoformat(), verified=verified,
                canVerify=role == 'coordinator' and not verified, own=own,
                canDelete=own and (role == 'coordinator' or not verified))


def scoped(cursor, agreement_id, role, account, columns=COLUMNS):
    if role == 'partner':
        where, args = 'a.company_id=%s', (account['company_id'],)
    else:
        where, args = 'EXISTS(SELECT 1 FROM coordinator_batches o WHERE o.class_code=c.class_code AND o.coordinator_id=%s)', (account['id'],)
    cursor.execute(columns + FROM + 'WHERE a.id=%s AND ' + where, (agreement_id, *args))
    row = cursor.fetchone()
    if not row:
        raise HTTPException(404, 'Agreement not found.')
    return row


def record(cursor, row, role, account, agreement_id, action):
    # Same transaction as the change. A company-wide event has no single student, so the subject id is 0.
    cursor.execute(AUDIT_INSERT, (row['class_code'], role, account['id'], 0, 'moa-' + str(agreement_id), action[:200], 'Success'))


def list_agreements(role, account, company, code):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        owned = company_scope(cursor, role, account, company, code)
        cursor.execute(COLUMNS + FROM + 'WHERE a.company_id=%s ORDER BY a.valid_until,a.id', (owned['id'],))
        return {'agreements': [document(row, role, account) for row in cursor.fetchall()]}


def upload_agreement(body, role, account):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        company = company_scope(cursor, role, account, body.company, body.classCode)
        if role == 'partner':
            # One partner upload waits at a time; the company row is locked so two uploads cannot both pass.
            cursor.execute('SELECT id FROM companies WHERE id=%s FOR UPDATE', (company['id'],))
            cursor.fetchone()
            cursor.execute("SELECT id FROM company_agreements WHERE company_id=%s AND owner_role='partner' AND verified_at IS NULL FOR UPDATE", (company['id'],))
            if cursor.fetchone():
                raise HTTPException(409, 'An agreement is already waiting for the coordinator. Delete it first to send a different one.')
        cursor.execute('INSERT INTO company_agreements (company_id,valid_until,payload,owner_role,owner_id,uploaded_at) VALUES (%s,%s,%s,%s,%s,UTC_TIMESTAMP())',
                       (company['id'], body.validUntil, field_crypto.protect_file_json(body.file.model_dump_json()), role, account['id']))
        agreement_id = cursor.lastrowid
        record(cursor, company, role, account, agreement_id, f'Uploaded MOA valid until {body.validUntil.isoformat()} for {company["name"]}')
    return {'id': agreement_id}


def read_agreement(agreement_id, role, account):
    with database() as connection:
        row = scoped(connection.cursor(dictionary=True), agreement_id, role, account, 'SELECT a.payload')
    file = field_crypto.reveal_file(row['payload'])
    return JSONResponse({'document': file}, headers={'Cache-Control': 'no-store'})


def drop_agreement(cursor, row, role, account, guard=''):
    """Remove an agreement whose delete was allowed. `guard` is an extra condition that must still hold."""
    cursor.execute('DELETE FROM company_agreements WHERE id=%s' + guard, (row['id'],))
    if cursor.rowcount != 1:
        raise HTTPException(409, 'This agreement changed or was already removed. Refresh the vault.')
    cursor.execute("UPDATE vault_change_requests SET state='void' WHERE target='agreement' AND target_id=%s AND state IN ('pending','approved')", (row['id'],))
    record(cursor, row, role, account, row['id'], f'Deleted MOA valid until {row["valid_until"].isoformat()} for {row["company"]}')


def delete_agreement(agreement_id, role, account):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        row = scoped(cursor, agreement_id, role, account)
        if row['owner_role'] != role or row['owner_id'] != account['id']:
            raise HTTPException(403, 'Only the uploader can delete this agreement. Ask the other side to approve the deletion.')
        kept = 'A verified agreement is kept. Ask the coordinator to approve its deletion, or upload the renewed MOA as a new document.'
        if role == 'partner' and row['verified_at'] is not None:
            raise HTTPException(409, kept)
        # The condition is repeated in the delete: the coordinator may verify the file in between.
        drop_agreement(cursor, row, role, account, ' AND verified_at IS NULL' if role == 'partner' else '')
    return {'ok': True}


def verify_agreement(agreement_id, account):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        row = scoped(cursor, agreement_id, 'coordinator', account)
        if counts(row):
            raise HTTPException(409, 'This agreement already counts.')
        cursor.execute('UPDATE company_agreements SET verified_by=%s,verified_at=UTC_TIMESTAMP() WHERE id=%s AND verified_at IS NULL', (account['id'], agreement_id))
        if cursor.rowcount != 1:
            raise HTTPException(409, 'This agreement changed. Refresh the vault.')
        record(cursor, row, 'coordinator', account, agreement_id, f'Verified MOA valid until {row["valid_until"].isoformat()} for {row["company"]}')
    return {'ok': True}


@router.get('/api/coordinator/agreements')
def coordinator_summaries(account=Depends(coordinator)):
    with database() as connection:
        return {'companies': [public(item) for item in summaries(connection.cursor(dictionary=True), OWNED_BATCH, (account['id'],))]}


@router.get('/api/partner/agreements')
def partner_summary(account=Depends(partner)):
    with database() as connection:
        return {'companies': [public(item) for item in summaries(connection.cursor(dictionary=True), 'WHERE c.id=%s', (account['company_id'],))]}


@router.get('/api/coordinator/vault/agreements')
def coordinator_list(company: str, class_code: str, account=Depends(coordinator)):
    return list_agreements('coordinator', account, company, class_code)


@router.get('/api/partner/vault/agreements')
def partner_list(company: str, class_code: str, account=Depends(partner)):
    return list_agreements('partner', account, company, class_code)


@router.post('/api/coordinator/vault/agreements', status_code=201)
def coordinator_upload(body: AgreementUpload, account=Depends(coordinator)):
    return upload_agreement(body, 'coordinator', account)


@router.post('/api/partner/vault/agreements', status_code=201)
def partner_upload(body: AgreementUpload, account=Depends(partner)):
    return upload_agreement(body, 'partner', account)


@router.post('/api/coordinator/vault/agreements/{agreement_id}/verify')
def coordinator_verify(agreement_id: int, account=Depends(coordinator)):
    return verify_agreement(agreement_id, account)


@router.get('/api/coordinator/vault/agreements/{agreement_id}')
def coordinator_read(agreement_id: int, account=Depends(coordinator)):
    return read_agreement(agreement_id, 'coordinator', account)


@router.get('/api/partner/vault/agreements/{agreement_id}')
def partner_read(agreement_id: int, account=Depends(partner)):
    return read_agreement(agreement_id, 'partner', account)


@router.delete('/api/coordinator/vault/agreements/{agreement_id}')
def coordinator_delete(agreement_id: int, account=Depends(coordinator)):
    return delete_agreement(agreement_id, 'coordinator', account)


@router.delete('/api/partner/vault/agreements/{agreement_id}')
def partner_delete(agreement_id: int, account=Depends(partner)):
    return delete_agreement(agreement_id, 'partner', account)
