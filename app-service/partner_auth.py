"""Partner registration and batch-owned approval; legacy provisioned accounts stay active."""
from fastapi import APIRouter, Depends, HTTPException
from session_cookies import session_token
from pydantic import Field, field_validator
import mysql.connector
from db import database
from security import hash_password, token_hash
from student_auth import RegistrationProfile, open_batch, CLOSED_CODE, plain_text, signup_rate, record_consent
from localtime import local_date
from coordinator_auth import coordinator, owned_batch, Decision
from student_resume import Photo
from audit import record

router = APIRouter()
# Real industries, not school programs. The sign-up page offers the same list (assets/js/auth/registration-account.js).
INDUSTRIES = ('Information Technology', 'Business Services', 'Banking and Finance', 'Hospitality and Tourism',
              'Food and Beverage', 'Retail', 'Manufacturing', 'Healthcare', 'Education', 'Government',
              'Media and Communications', 'Construction and Real Estate', 'Logistics and Transport', 'Other')
PARTNER_QUERY = ('SELECT a.*,c.name AS company,c.class_code, '
                 "COALESCE(p.status,'active') AS status,COALESCE(p.category,'') AS category, "
                 "COALESCE(p.avatar,'') AS avatar,p.created_at,COALESCE(b.theme,'sky') AS theme "
                 'FROM partner_accounts a JOIN companies c ON c.id=a.company_id '
                 'LEFT JOIN partner_profiles p ON p.account_id=a.id '
                 'LEFT JOIN student_batches b ON b.code=c.class_code ')


def public_partner(row):
    return dict(email=row['email'], name=row['name'], company=row['company'],
                classCode=row['class_code'], category=row.get('category', ''),
                avatar=row.get('avatar', ''), status=row['status'], role='partnercompany',
                theme=row.get('theme') or 'sky', sharedPostings=True, databaseAccount=True)


def partner(token: str = Depends(session_token('partnercompany'))):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(PARTNER_QUERY + 'JOIN posting_sessions s ON s.account_id=a.id WHERE s.token_hash=%s AND s.expires_at>UTC_TIMESTAMP()', (token_hash(token),))
        account = cursor.fetchone()
    if not account:
        raise HTTPException(401, 'Your session expired. Sign in again.')
    if account['status'] != 'active':
        raise HTTPException(403, 'Your partner account is waiting for approval or is inactive.')
    return account


class PartnerRegistration(RegistrationProfile):
    company: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=150)

    @field_validator('company', 'category')
    @classmethod
    def required_text(cls, value, info):
        if not value.strip():
            raise ValueError('This field is required.')
        if info.field_name == 'category' and value.strip() not in INDUSTRIES:
            raise ValueError('Choose an industry from the list.')
        return plain_text(value.strip())


@router.post('/api/auth/partner/register', status_code=201, dependencies=[Depends(signup_rate)])
def register(body: PartnerRegistration):
    import email_codes
    encoded = hash_password(body.password)
    try:
        with database() as connection:
            cursor = connection.cursor(dictionary=True)
            # Partners are approved by the batch's coordinator, so the batch must have an approved one.
            if not open_batch(cursor, body.classCode, need_coordinator=True, lock=True):
                raise HTTPException(400, CLOSED_CODE)
            email_codes.consume(cursor, body.email, body.emailToken)   # the owner proved they read this email (D12)
            cursor.execute('INSERT INTO companies (name,class_code) VALUES (%s,%s) ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)', (body.company, body.classCode))
            company_id = cursor.lastrowid
            cursor.execute('INSERT INTO partner_accounts (email,name,password_hash,company_id) VALUES (%s,%s,%s,%s)', (body.email, body.name, encoded, company_id))
            account_id = cursor.lastrowid
            cursor.execute('INSERT INTO partner_profiles (account_id,category,avatar,status,created_at) VALUES (%s,%s,%s,\'pending\',UTC_TIMESTAMP())', (account_id, body.category, body.avatar))
            record_consent(cursor, body.classCode, 'partner', account_id)
    except mysql.connector.IntegrityError as error:
        if error.errno == 1062:
            raise HTTPException(409, 'This company email is already registered. Sign in instead.') from None
        raise
    return {'status': 'pending', 'message': 'Account created. Your coordinator must approve it before you can sign in.'}


@router.put('/api/partner/profile/photo')
def save_photo(body: Photo, account=Depends(partner)):
    with database() as connection:
        # Partners added by an administrator may have no profile row yet; they are already active.
        connection.cursor().execute("INSERT INTO partner_profiles (account_id,category,avatar,status,created_at) VALUES (%s,'',%s,'active',UTC_TIMESTAMP()) "
                                    'ON DUPLICATE KEY UPDATE avatar=VALUES(avatar)', (account['id'], body.avatar))
    return {'ok': True}


@router.get('/api/coordinator/partners')
def partners(account=Depends(coordinator)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        listed = PARTNER_QUERY.replace('SELECT a.*,', 'SELECT a.*,EXISTS(SELECT 1 FROM managed_companies m WHERE m.company_id=a.company_id) AS managed,', 1)
        cursor.execute(listed + 'JOIN coordinator_batches o ON o.class_code=c.class_code WHERE o.coordinator_id=%s', (account['id'],))
        rows = cursor.fetchall()
    # Typing an existing company name joins that company, so the coordinator sees how many other accounts share it,
    # and whether approving would hand over a company the coordinator has been managing.
    per_company, in_use = {}, set()
    for row in rows:
        per_company[row['company_id']] = per_company.get(row['company_id'], 0) + 1
        if row['status'] == 'active':
            in_use.add(row['company_id'])
    return {'partners': [dict(public_partner(row), requestedAt=local_date(row['created_at']).isoformat() if row['created_at'] else '',
                              sameCompanyAccounts=per_company[row['company_id']] - 1,
                              joinsManaged=bool(row.get('managed')) and row['status'] == 'pending' and row['company_id'] not in in_use)
                         for row in rows]}


@router.post('/api/coordinator/batches/{code}/partners/decision')
def decide_partner(code: str, body: Decision, account=Depends(coordinator)):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        batch = owned_batch(cursor, code, account)
        if body.action == 'approve' and batch['status'] != 'active':
            raise HTTPException(400, 'Reopen this batch before approving partners.')
        cursor.execute(PARTNER_QUERY + 'WHERE a.email=%s AND c.class_code=%s FOR UPDATE', (body.email.strip().lower(), code))
        row = cursor.fetchone()
        if not row or row['status'] != 'pending':
            raise HTTPException(409, 'This request was already handled or is no longer available.')
        record(cursor, code, 'coordinator', account['id'], 0, f"partner-{row['id']}",
               f"{'Approved' if body.action == 'approve' else 'Rejected'} partner sign-up ({row['company']})", 'Success' if body.action == 'approve' else 'Deleted')
        if body.action == 'approve':
            cursor.execute("UPDATE partner_profiles SET status='active' WHERE account_id=%s", (row['id'],))
        else:
            cursor.execute('DELETE FROM posting_sessions WHERE account_id=%s', (row['id'],))
            cursor.execute('DELETE FROM partner_profiles WHERE account_id=%s', (row['id'],))
            cursor.execute('DELETE FROM partner_accounts WHERE id=%s', (row['id'],))
    return {'ok': True}
