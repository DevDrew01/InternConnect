"""Partner companies that do not use the portal: the coordinator adds them and acts for them.

A company is managed while the coordinator listed it and no partner account of that company is active. Once the
company signs up and is approved, its own account takes over and the coordinator can no longer act for it.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
import mysql.connector
from db import database
from coordinator_auth import coordinator, owned_batch
from student_auth import plain_text
from audit import AUDIT_INSERT

router = APIRouter()

# Both expect the companies table as `c`. Partners added by an administrator have no profile row and count as active.
HAS_ACCOUNT = ('EXISTS(SELECT 1 FROM partner_accounts pa LEFT JOIN partner_profiles pp ON pp.account_id=pa.id '
               "WHERE pa.company_id=c.id AND COALESCE(pp.status,'active')='active')")
IS_MANAGED = f'(EXISTS(SELECT 1 FROM managed_companies mc WHERE mc.company_id=c.id) AND NOT {HAS_ACCOUNT})'
HISTORY = ('(SELECT COUNT(*) FROM internship_applications x WHERE x.company_id=c.id)'
           "+(SELECT COUNT(*) FROM job_postings x WHERE x.company_id=c.id AND x.status='open')"
           '+(SELECT COUNT(*) FROM vault_letters x WHERE x.company_id=c.id)'
           '+(SELECT COUNT(*) FROM company_agreements x WHERE x.company_id=c.id)')
MANAGED = (f'SELECT c.id,c.name,c.class_code,m.industry,m.contact,{HAS_ACCOUNT} AS has_account,{HISTORY} AS history '
           'FROM managed_companies m JOIN companies c ON c.id=m.company_id '
           'JOIN coordinator_batches o ON o.class_code=c.class_code WHERE o.coordinator_id=%s')


class Details(BaseModel):
    industry: str = Field(default='', max_length=150)
    contact: str = Field(default='', max_length=200)

    @field_validator('industry', 'contact')
    @classmethod
    def trimmed(cls, value):
        return plain_text(value.strip())


class NewCompany(Details):
    classCode: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)

    @field_validator('name')
    @classmethod
    def named(cls, value):
        if not value.strip():
            raise ValueError('Type the company name.')
        return plain_text(value.strip())


def public(row):
    return dict(id=row['id'], name=row['name'], classCode=row['class_code'], industry=row['industry'], contact=row['contact'],
                hasAccount=bool(row['has_account']), removable=not row['has_account'] and not row['history'])


def managed_company(cursor, company_id, account):
    """The company, locked, if this coordinator may act for it. Needs a dictionary cursor."""
    cursor.execute(MANAGED + ' AND c.id=%s FOR UPDATE', (account['id'], company_id))
    row = cursor.fetchone()
    if not row:
        raise HTTPException(404, 'This company is not one you manage.')
    if row['has_account']:
        raise HTTPException(409, 'This company has its own account now, so it handles its postings and applications itself.')
    return row


def record(cursor, class_code, account, company_id, action):
    # Same transaction as the change. A company-wide event has no single student, so the subject id is 0.
    cursor.execute(AUDIT_INSERT, (class_code, 'coordinator', account['id'], 0, f'company-{company_id}', action[:200], 'Success'))


@router.get('/api/coordinator/companies')
def listed(account=Depends(coordinator)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(MANAGED + ' ORDER BY c.name,c.id', (account['id'],))
        return {'companies': [public(row) for row in cursor.fetchall()]}


@router.post('/api/coordinator/companies', status_code=201)
def add(body: NewCompany, account=Depends(coordinator)):
    try:
        with database() as connection:
            cursor = connection.cursor(dictionary=True)
            if owned_batch(cursor, body.classCode, account)['status'] != 'active':
                raise HTTPException(400, 'Reopen this batch before adding partners.')
            # An existing row (a sign-up that is still waiting, or one removed earlier) is taken over, not duplicated.
            cursor.execute('INSERT INTO companies (name,class_code) VALUES (%s,%s) ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)', (body.name, body.classCode))
            company_id = cursor.lastrowid
            cursor.execute(f'SELECT c.name,{HAS_ACCOUNT} AS has_account FROM companies c WHERE c.id=%s FOR UPDATE', (company_id,))
            company = cursor.fetchone()
            if company['has_account']:
                raise HTTPException(409, 'This company already uses InternConnect. Its own account manages it.')
            cursor.execute('INSERT INTO managed_companies (company_id,industry,contact,created_by,created_at) VALUES (%s,%s,%s,%s,UTC_TIMESTAMP())',
                           (company_id, body.industry, body.contact, account['id']))
            record(cursor, body.classCode, account, company_id, f'Added partner company without an account: {company["name"]}')
    except mysql.connector.IntegrityError as error:
        if error.errno == 1062:
            raise HTTPException(409, 'This company is already in your directory.') from None
        raise
    return {'id': company_id}


@router.put('/api/coordinator/companies/{company_id}')
def update(company_id: int, body: Details, account=Depends(coordinator)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        company = managed_company(cursor, company_id, account)
        cursor.execute('UPDATE managed_companies SET industry=%s,contact=%s WHERE company_id=%s', (body.industry, body.contact, company_id))
        record(cursor, company['class_code'], account, company_id, f'Updated the details of {company["name"]}')
    return {'ok': True}


@router.delete('/api/coordinator/companies/{company_id}')
def remove(company_id: int, account=Depends(coordinator)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        company = managed_company(cursor, company_id, account)
        if company['history']:
            raise HTTPException(409, 'This company has open postings, applications or files on record, so it stays in the directory.')
        # Only the listing is removed; the company row and any closed postings stay.
        cursor.execute('DELETE FROM managed_companies WHERE company_id=%s', (company_id,))
        record(cursor, company['class_code'], account, company_id, f'Removed {company["name"]} from the directory')
    return {'ok': True}
