"""Scoped notifications derived from authoritative records, with durable receipts."""
from datetime import timedelta
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from db import database
from student_auth import student
from coordinator_auth import coordinator
from partner_auth import partner
from security import token_hash
from agreements import alerts as agreement_alerts, OWNED_BATCH
from managed_partners import IS_MANAGED
from urllib.parse import quote

router=APIRouter()


class Seen(BaseModel):
    ids: list[str] = Field(min_length=1,max_length=100)


def request_notice(add,row,mine,section,href):
    """A request to change a vault file: the other side is asked, the asker hears the answer."""
    what='an agreement' if row['target']=='agreement' else 'a signed letter'
    where=' ('+row['company']+')' if mine=='coordinator' else ''
    if row['state']=='pending':
        who=row['company'] if mine=='coordinator' else 'The coordinator'
        add('vault-request:'+str(row['id']),'Vault change request',who+' asks to '+row['action']+' '+what+'. Open the vault to answer.',section,href,row['created_at'],row['class_code'])
    else:
        outcome='declined' if row['state']=='declined' else 'approved'
        add('vault-request-result:'+str(row['id'])+':'+outcome,'Vault request answered','Your request to '+row['action']+' '+what+where+' was '+outcome+'.',section,href,row['decided_at'],row['class_code'])


def feed(role,account):
    items,expiring=[],[]
    def add(identity,title,message,section,href,at,batch=""):
        items.append(dict(id=token_hash(identity),title=title,message=message,section=section,href=href,
                          classCode=batch,at=at.isoformat(),date=(at+timedelta(hours=8)).date().isoformat()))
    with database() as connection:
        cursor=connection.cursor(dictionary=True)
        if role=='student':
            cursor.execute("SELECT id,payload,created_at FROM classwork_tasks WHERE class_code=%s AND JSON_UNQUOTE(JSON_EXTRACT(payload,'$.status'))='open' ORDER BY created_at DESC LIMIT 100",(account['class_code'],))
            import json
            for row in cursor.fetchall():
                if account.get('alumni_state')=='approved':   # alumni do not submit classwork
                    break
                task=json.loads(row['payload']) if isinstance(row['payload'],str) else row['payload']
                add('task:'+row['id'],'New task',task['title']+(' - Due '+task['dueDate'] if task.get('dueDate') else ''),'classwork','task-detail.html?task='+row['id'],row['created_at'])
            cursor.execute("SELECT r.*,t.payload FROM narrative_reports r JOIN classwork_tasks t ON t.id=r.task_id WHERE r.student_id=%s ORDER BY r.submitted_at DESC LIMIT 100",(account['id'],))
            for row in cursor.fetchall():
                task=json.loads(row['payload']) if isinstance(row['payload'],str) else row['payload']
                if row['status']!='Pending Review':
                    add('review:'+row['task_id']+':'+str(row['version'])+':'+row['status'],'Report reviewed',task['title']+': '+row['status'],'classwork','task-detail.html?task='+row['task_id'],row['reviewed_at'] or row['submitted_at'])
                if row['score'] is not None:
                    add('grade:'+row['task_id']+':'+str(row['version'])+':'+str(row['score'])+':'+row['grade_feedback'],'Report graded',task['title']+': '+str(row['score'])+' / '+str(task['maxPoints']),'classwork','task-detail.html?task='+row['task_id'],row['reviewed_at'] or row['submitted_at'])
            cursor.execute('SELECT a.id,a.title,a.status,a.updated_at FROM internship_applications a WHERE a.student_id=%s ORDER BY a.updated_at DESC LIMIT 100',(account['id'],))
            for row in cursor.fetchall():
                add('application:'+str(row['id'])+':'+row['status'],'Application update',row['title']+': '+row['status'],'jobs','job-matching.html',row['updated_at'])
            cursor.execute('SELECT confirmed_at,application_id FROM official_placements WHERE student_id=%s',(account['id'],))
            for row in cursor.fetchall():
                add('deployment:'+str(row['application_id']),'Deployment confirmed','Your coordinator confirmed your official placement.','attendance','attendance.html',row['confirmed_at'])
            cursor.execute("SELECT work_date,clock_out,review,JSON_UNQUOTE(JSON_EXTRACT(payload,'$.status')) AS status FROM student_attendance WHERE student_id=%s AND clock_out IS NOT NULL AND JSON_UNQUOTE(JSON_EXTRACT(payload,'$.status')) IN ('Flagged','Outside schedule','Late') ORDER BY work_date DESC LIMIT 100",(account['id'],))
            for row in cursor.fetchall():
                day=row['work_date'].isoformat()
                add('attendance:'+day+':'+row['review'],'Attendance reviewed' if row['review'] else 'Attendance needs attention',
                    day+': '+(row['review'] or row['status'])+'.','attendance','day-log.html?date='+day,row['clock_out'])
            # The coordinator changed the program's required hours (PLAN.md Phase 11).
            cursor.execute('SELECT ps.program,ps.required_hours,ps.updated_at FROM program_settings ps JOIN student_batches b ON b.program=ps.program WHERE b.code=%s',(account['class_code'],))
            for row in cursor.fetchall():
                if account.get('alumni_state')!='approved':
                    add('hours:'+row['program']+':'+str(row['required_hours']),'Required hours changed',
                        f"Your program now requires {row['required_hours']} hours to complete the internship.",'attendance','attendance.html',row['updated_at'])
            # The answer to a finishing intern's alumni request (PLAN.md Phase 7C).
            cursor.execute("SELECT state,decided_at FROM student_alumni WHERE student_id=%s AND source='intern' AND state IN ('approved','rejected') AND decided_at IS NOT NULL",(account['id'],))
            for row in cursor.fetchall():
                add('alumni-decision:'+row['state']+':'+row['decided_at'].isoformat(),'Alumni request answered',
                    'You now have alumni status. Job Matching shows full-time and part-time jobs.' if row['state']=='approved' else 'Your coordinator did not approve your alumni request. You can ask again later.',
                    'jobs','job-matching.html',row['decided_at'])
            # Answers to the intern's resume correction requests (PLAN.md Phase 16, step 16F).
            cursor.execute("SELECT id,task_id,status,decided_at FROM resume_correction_requests WHERE student_id=%s AND status<>'Open' AND decided_at>UTC_TIMESTAMP()-INTERVAL 30 DAY ORDER BY decided_at DESC LIMIT 100",(account['id'],))
            for row in cursor.fetchall():
                add('correction:'+str(row['id'])+':'+row['status'],'Correction request answered',
                    'Your coordinator made the change you asked for.' if row['status']=='Done' else 'Your coordinator answered your correction request.',
                    'classwork','task-detail.html?task='+row['task_id'],row['decided_at'])
        elif role=='coordinator':
            cursor.execute("SELECT r.task_id,r.student_id,r.version,r.submitted_at,s.name,s.class_code FROM narrative_reports r JOIN student_accounts s ON s.id=r.student_id JOIN coordinator_batches o ON o.class_code=s.class_code WHERE o.coordinator_id=%s AND r.status='Pending Review' ORDER BY r.submitted_at DESC LIMIT 100",(account['id'],))
            for row in cursor.fetchall():
                add('submission:'+row['task_id']+':'+str(row['student_id'])+':'+str(row['version']),'Task submitted',row['name']+' submitted a report for review.','classwork','task-detail.html?task='+row['task_id'],row['submitted_at'],row['class_code'])
            cursor.execute("SELECT s.id,s.name,s.created_at,s.class_code,al.graduation_year FROM student_accounts s JOIN coordinator_batches o ON o.class_code=s.class_code LEFT JOIN student_alumni al ON al.student_id=s.id WHERE o.coordinator_id=%s AND s.status='pending' ORDER BY s.created_at DESC LIMIT 100",(account['id'],))
            for row in cursor.fetchall():
                year=row.get('graduation_year')
                add('student-request:'+str(row['id']),'Alumni request' if year else 'Student request',
                    row['name']+(f' (graduated {year}) asked to join as alumni.' if year else ' requested to join your batch.'),'requests','requests.html',row['created_at'],row['class_code'])
            cursor.execute("SELECT s.id,s.name,al.requested_at,s.class_code FROM student_alumni al JOIN student_accounts s ON s.id=al.student_id JOIN coordinator_batches o ON o.class_code=s.class_code "
                           "WHERE o.coordinator_id=%s AND al.source='intern' AND al.state='pending' AND s.status='active' ORDER BY al.requested_at DESC LIMIT 100",(account['id'],))
            for row in cursor.fetchall():
                add('alumni-intern:'+str(row['id'])+':'+row['requested_at'].isoformat(),'Alumni request',row['name']+' finished the internship and asked for alumni status.','requests','requests.html',row['requested_at'],row['class_code'])
            cursor.execute("SELECT s.id,s.name,d.requested_at,s.class_code FROM data_deletion_requests d JOIN student_accounts s ON s.id=d.student_id JOIN coordinator_batches o ON o.class_code=s.class_code "
                           "WHERE o.coordinator_id=%s AND d.state='pending' ORDER BY d.requested_at DESC LIMIT 100",(account['id'],))
            for row in cursor.fetchall():
                add('deletion:'+str(row['id'])+':'+row['requested_at'].isoformat(),'Data deletion request',row['name']+' asked to delete their profile, resume and job-matching data.','requests','requests.html',row['requested_at'],row['class_code'])
            cursor.execute("SELECT a.id,c.name,p.created_at,c.class_code FROM partner_accounts a JOIN partner_profiles p ON p.account_id=a.id JOIN companies c ON c.id=a.company_id JOIN coordinator_batches o ON o.class_code=c.class_code WHERE o.coordinator_id=%s AND p.status='pending' ORDER BY p.created_at DESC LIMIT 100",(account['id'],))
            for row in cursor.fetchall():
                add('partner-request:'+str(row['id']),'Partner request',row['name']+' requested a partner link.','requests','requests.html',row['created_at'],row['class_code'])
            cursor.execute("SELECT a.id,a.title,a.updated_at,s.name,s.class_code FROM internship_applications a JOIN student_accounts s ON s.id=a.student_id JOIN coordinator_batches o ON o.class_code=s.class_code LEFT JOIN official_placements p ON p.application_id=a.id WHERE o.coordinator_id=%s AND a.internship=1 AND a.status='Accepted' AND p.student_id IS NULL ORDER BY a.updated_at DESC LIMIT 100",(account['id'],))
            for row in cursor.fetchall():
                add('accepted:'+str(row['id']),'Placement needs confirmation',row['name']+' was accepted for '+row['title']+'.','placements','placements.html',row['updated_at'],row['class_code'])
            # A company without an account cannot answer its applicants, so the coordinator is told to.
            cursor.execute('SELECT a.id,a.title,a.created_at,s.name,c.name AS company,c.class_code FROM internship_applications a JOIN student_accounts s ON s.id=a.student_id '
                           'JOIN companies c ON c.id=a.company_id JOIN coordinator_batches o ON o.class_code=c.class_code '
                           f"WHERE o.coordinator_id=%s AND a.status='Pending' AND {IS_MANAGED} ORDER BY a.created_at DESC LIMIT 100",(account['id'],))
            for row in cursor.fetchall():
                add('managed-applicant:'+str(row['id']),'Applicant needs your answer',row['name']+' applied for '+row['title']+' at '+row['company']+'.',
                    'partners','directory.html?applicants='+quote(row['company']),row['created_at'],row['class_code'])
            cursor.execute("SELECT r.id,r.target,r.action,r.state,r.created_at,r.decided_at,c.name AS company,c.class_code FROM vault_change_requests r JOIN companies c ON c.id=r.company_id "
                           "JOIN coordinator_batches o ON o.class_code=c.class_code WHERE o.coordinator_id=%s AND ((r.state='pending' AND r.requested_by_role='partner') "
                           "OR (r.requested_by_role='coordinator' AND r.requested_by_id=%s AND r.state IN ('approved','declined','used') AND r.decided_at>UTC_TIMESTAMP()-INTERVAL 30 DAY)) ORDER BY r.id DESC LIMIT 100",(account['id'],account['id']))
            for row in cursor.fetchall():
                request_notice(add,row,'coordinator','partners','directory.html')
            cursor.execute("SELECT q.id,q.task_id,q.created_at,s.name,s.class_code FROM resume_correction_requests q JOIN student_accounts s ON s.id=q.student_id "
                           "JOIN coordinator_batches o ON o.class_code=s.class_code WHERE o.coordinator_id=%s AND q.status='Open' ORDER BY q.created_at DESC LIMIT 100",(account['id'],))
            for row in cursor.fetchall():
                add('correction-request:'+str(row['id']),'Resume correction request',row['name']+' asked for a change to their resume bullets.',
                    'classwork','task-detail.html?task='+row['task_id'],row['created_at'],row['class_code'])
            expiring=agreement_alerts(cursor,OWNED_BATCH,(account['id'],))
            for alert in expiring:
                add(alert['identity'],alert['title'],alert['message'],'partners','directory.html',alert['at'],alert['classCode'])
        else:
            cursor.execute('SELECT a.id,a.posting_id,a.title,a.created_at,s.name FROM internship_applications a JOIN student_accounts s ON s.id=a.student_id WHERE a.company_id=%s ORDER BY a.created_at DESC LIMIT 100',(account['company_id'],))
            for row in cursor.fetchall():
                add('applicant:'+str(row['id']),'New applicant',row['name']+' applied for '+row['title']+'.','postings','postings.html?job='+row['posting_id'],row['created_at'])
            cursor.execute("SELECT r.id,r.target,r.action,r.state,r.created_at,r.decided_at,c.name AS company,c.class_code FROM vault_change_requests r JOIN companies c ON c.id=r.company_id "
                           "WHERE r.company_id=%s AND ((r.state='pending' AND r.requested_by_role='coordinator') OR (r.requested_by_role='partner' AND r.requested_by_id=%s "
                           "AND r.state IN ('approved','declined','used') AND r.decided_at>UTC_TIMESTAMP()-INTERVAL 30 DAY)) ORDER BY r.id DESC LIMIT 100",(account['company_id'],account['id']))
            for row in cursor.fetchall():
                request_notice(add,row,'partner','vault','vault.html')
            expiring=agreement_alerts(cursor,'WHERE c.id=%s',(account['company_id'],),for_partner=True)
            for alert in expiring:
                add(alert['identity'],alert['title'],alert['message'],'vault','vault.html',alert['at'],alert['classCode'])
        # An expiry alert is dated weeks back, so busy feeds must not cut it off.
        keep={token_hash(alert['identity']) for alert in expiring}
        items=sorted(items,key=lambda item:(item['id'] in keep,item['at'],item['id']),reverse=True)[:100]
        items=sorted(items,key=lambda item:(item['at'],item['id']),reverse=True)
        ids=[item['id'] for item in items]
        read=set()
        if ids:
            placeholders=','.join(['%s']*len(ids))
            cursor.execute('SELECT event_id FROM notification_receipts WHERE role=%s AND account_id=%s AND event_id IN ('+placeholders+')',(role,account['id'],*ids))
            read={row['event_id'] for row in cursor.fetchall()}
        for item in items:
            item['unread']=item['id'] not in read
    return {'notifications':items}


def mark(role,account,body):
    if any(len(identity)!=64 or any(char not in '0123456789abcdef' for char in identity) for identity in body.ids):
        from fastapi import HTTPException
        raise HTTPException(422,'Invalid notification identifiers.')
    with database() as connection:
        cursor=connection.cursor()
        for identity in set(body.ids):
            cursor.execute('INSERT INTO notification_receipts (role,account_id,event_id,read_at) VALUES (%s,%s,%s,UTC_TIMESTAMP()) ON DUPLICATE KEY UPDATE event_id=VALUES(event_id)',(role,account['id'],identity))
    return {'ok':True}


def register(role,dependency):
    def get(account=Depends(dependency)):
        return feed(role,account)
    def seen(body:Seen,account=Depends(dependency)):
        return mark(role,account,body)
    router.add_api_route('/api/'+role+'/notifications',get,methods=['GET'])
    router.add_api_route('/api/'+role+'/notifications/read',seen,methods=['POST'])


register('student',student)
register('coordinator',coordinator)
register('partner',partner)
