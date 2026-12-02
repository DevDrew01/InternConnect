"""Changing a vault file that the uploader's side controls needs the other side's approval.

The coordinator and the partner company are each other's other party. Whoever cannot edit or delete a file
directly can ask; the other side approves or declines. An approved delete happens at once. An approved edit lets the
requester replace the file one time, after which that replacement belongs to them (and, for a partner, waits for the
coordinator's verification like any partner upload).
"""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from db import database
from coordinator_auth import coordinator
from partner_auth import partner
from vault_letters import company_scope, scoped_file, audit as letter_audit, drop_letter, LABELS
from agreements import scoped as scoped_agreement, drop_agreement, record as agreement_record

router = APIRouter()
OTHER_SIDE = {'coordinator': 'partner', 'partner': 'coordinator'}
WORDS = {'edit': 'edit', 'delete': 'delete'}


class NewRequest(BaseModel):
    target: Literal['letter', 'agreement']
    id: int = Field(ge=1)
    action: Literal['edit', 'delete']


class Answer(BaseModel):
    decision: Literal['approve', 'decline']


def target_row(cursor, target, target_id, role, account):
    return scoped_file(cursor, target_id, role, account) if target == 'letter' else scoped_agreement(cursor, target_id, role, account)


def changes_directly(target, row, role, account):
    """Whether this account may already edit or delete the file without asking."""
    own = row['owner_role'] == role and row['owner_id'] == account['id']
    if target == 'letter':
        return own
    return own and (role == 'coordinator' or row['verified_at'] is None)   # an agreement is deleted, never edited


def label(target, row):
    return 'MOA' if target == 'agreement' else LABELS.get(row['kind'], row['kind'])


def record(cursor, target, row, role, account, action):
    if target == 'letter':
        letter_audit(cursor, row, role, account, row['student_id'], row['id'], action)
    else:
        agreement_record(cursor, row, role, account, row['id'], action)


def create_request(body, role, account):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        row = target_row(cursor, body.target, body.id, role, account)
        if body.target == 'agreement' and body.action == 'edit':
            raise HTTPException(422, 'A signed agreement is not edited. Upload the renewed one instead.')
        if changes_directly(body.target, row, role, account):
            raise HTTPException(409, 'You uploaded this file, so you can change it yourself.')
        # Locking the company serializes two identical requests.
        cursor.execute('SELECT id FROM companies WHERE id=%s FOR UPDATE', (row['company_id'],))
        cursor.fetchone()
        cursor.execute("SELECT id FROM vault_change_requests WHERE target=%s AND target_id=%s AND action=%s AND requested_by_role=%s AND requested_by_id=%s "
                       "AND state IN ('pending','approved')", (body.target, body.id, body.action, role, account['id']))
        if cursor.fetchone():
            raise HTTPException(409, 'You already asked for this.')
        cursor.execute("INSERT INTO vault_change_requests (company_id,target,target_id,action,requested_by_role,requested_by_id,state,created_at) "
                       "VALUES (%s,%s,%s,%s,%s,%s,'pending',UTC_TIMESTAMP())", (row['company_id'], body.target, body.id, body.action, role, account['id']))
        number = cursor.lastrowid
        record(cursor, body.target, row, role, account, f'Asked to {body.action} the {label(body.target, row)}')
    return {'id': number}


def list_requests(role, account, company, code):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        owned = company_scope(cursor, role, account, company, code)
        cursor.execute("SELECT id,target,target_id,action,state,requested_by_role,requested_by_id FROM vault_change_requests "
                       "WHERE company_id=%s AND state IN ('pending','approved') ORDER BY id", (owned['id'],))
        return {'requests': [dict(id=row['id'], target=row['target'], targetId=row['target_id'], action=row['action'], state=row['state'],
                                  requestedBy='hr' if row['requested_by_role'] == 'partner' else 'coordinator',
                                  byMe=row['requested_by_role'] == role and row['requested_by_id'] == account['id'],
                                  canDecide=row['state'] == 'pending' and OTHER_SIDE[row['requested_by_role']] == role)
                             for row in cursor.fetchall()]}


def answer_request(request_id, body, role, account):
    with database() as connection:
        cursor = connection.cursor(dictionary=True)
        if role == 'partner':
            scope, args = ' AND r.company_id=%s', (account['company_id'],)
        else:
            scope, args = ' AND EXISTS(SELECT 1 FROM coordinator_batches o WHERE o.class_code=c.class_code AND o.coordinator_id=%s)', (account['id'],)
        cursor.execute('SELECT r.* FROM vault_change_requests r JOIN companies c ON c.id=r.company_id WHERE r.id=%s' + scope + ' FOR UPDATE', (request_id, *args))
        asked = cursor.fetchone()
        if not asked:
            raise HTTPException(404, 'Request not found.')
        if asked['state'] != 'pending':
            raise HTTPException(409, 'This request was already answered.')
        if OTHER_SIDE[asked['requested_by_role']] != role:
            raise HTTPException(403, 'The other side answers this request.')
        row = target_row(cursor, asked['target'], asked['target_id'], role, account)
        who = 'partner' if asked['requested_by_role'] == 'partner' else 'coordinator'
        cursor.execute('UPDATE vault_change_requests SET state=%s,decided_at=UTC_TIMESTAMP(),decided_by=%s WHERE id=%s',
                       ('declined' if body.decision == 'decline' else 'approved', account['id'], request_id))
        if body.decision == 'approve' and asked['action'] == 'delete':
            if asked['target'] == 'letter':
                drop_letter(cursor, row, role, account)
            else:
                drop_agreement(cursor, row, role, account)
            # The delete voided every request for the file; this one is recorded as carried out.
            cursor.execute("UPDATE vault_change_requests SET state='used' WHERE id=%s", (request_id,))
        record(cursor, asked['target'], row, role, account,
               f'{"Approved" if body.decision == "approve" else "Declined"} the request of the {who} to {WORDS[asked["action"]]} the {label(asked["target"], row)}')
    return {'ok': True}


def register(role, dependency):
    def ask(body: NewRequest, account=Depends(dependency)):
        return create_request(body, role, account)

    def listed(company: str, class_code: str, account=Depends(dependency)):
        return list_requests(role, account, company, class_code)

    def decide(request_id: int, body: Answer, account=Depends(dependency)):
        return answer_request(request_id, body, role, account)

    router.add_api_route(f'/api/{role}/vault/requests', ask, methods=['POST'], status_code=201)
    router.add_api_route(f'/api/{role}/vault/requests', listed, methods=['GET'])
    router.add_api_route(f'/api/{role}/vault/requests/{{request_id}}/decision', decide, methods=['POST'])


register('coordinator', coordinator)
register('partner', partner)
