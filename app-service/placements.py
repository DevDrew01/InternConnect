"""Coordinator-confirmed deployments with retained documentary evidence."""
import json
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, model_validator
from db import database
from student_auth import student
from coordinator_auth import coordinator, owned_batch
from partner_auth import partner
from student_resume import Resume, Photo
from placement_stages import deployed_progress, pipeline
from localtime import local_date
from school_settings import SCHOOL
from audit import record

router = APIRouter()
# Thesis Chapter 3 sets the default geofence radius (150 m for St. Jude, D4), kept in assets/school.json with the pages.
DEFAULT_GEOFENCE_M = SCHOOL['geofenceMeters']


class Site(BaseModel):
    lat: float = Field(ge=-90,le=90,allow_inf_nan=False)
    lng: float = Field(ge=-180,le=180,allow_inf_nan=False)
    place: str = Field(min_length=1,max_length=300)
    radius: int = Field(ge=10,le=5000)


class Schedule(BaseModel):
    days: list[int] = Field(min_length=1,max_length=7)
    timeIn: str = Field(pattern=r'^([01]\d|2[0-3]):[0-5]\d$')
    timeOut: str = Field(pattern=r'^([01]\d|2[0-3]):[0-5]\d$')
    grace: int = Field(ge=0,le=60)
    mode: str = Field(pattern=r'^(On-site|Hybrid|Remote)$')
    site: Site | None = None

    @model_validator(mode='after')
    def valid_schedule(self):
        if any(day not in range(7) for day in self.days) or len(set(self.days)) != len(self.days):
            raise ValueError('Select valid work days.')
        if self.timeOut<=self.timeIn:
            raise ValueError('Time out must be later than time in.')
        return self


class Evidence(BaseModel):
    name: str = Field(min_length=1,max_length=255)
    data: str = Field(max_length=2000100)

    @model_validator(mode='after')
    def valid_scan(self):
        if self.data.startswith('data:application/pdf;base64,'):
            Resume(pdfData=self.data)
        else:
            Photo(avatar=self.data)
        if not self.data:
            raise ValueError('Upload a signed document.')
        return self


class Confirm(BaseModel):
    schedule: Schedule
    endorsement: Evidence
    acceptance: Evidence


@router.post('/api/coordinator/applications/{application_id}/deployment',status_code=201)
def confirm(application_id:int,body:Confirm,account=Depends(coordinator)):
    with database() as connection:
        cursor=connection.cursor(dictionary=True)
        cursor.execute('SELECT a.*,s.class_code,s.status AS student_status,j.latitude,j.longitude FROM internship_applications a JOIN student_accounts s ON s.id=a.student_id JOIN job_postings j ON j.id=a.posting_id JOIN coordinator_batches o ON o.class_code=s.class_code WHERE a.id=%s AND o.coordinator_id=%s', (application_id,account['id']))
        application=cursor.fetchone()
        if not application:
            raise HTTPException(404,'Application not found.')
        batch=owned_batch(cursor,application['class_code'],account)
        cursor.execute('SELECT id FROM student_accounts WHERE id=%s FOR UPDATE',(application['student_id'],))
        cursor.fetchone()
        cursor.execute('SELECT status,internship FROM internship_applications WHERE id=%s FOR UPDATE',(application_id,))
        current=cursor.fetchone()
        if batch['status']!='active' or application['student_status']!='active' or not current['internship'] or current['status']!='Accepted':
            raise HTTPException(409,'Only an accepted internship in an active batch can be deployed.')
        cursor.execute('SELECT student_id FROM official_placements WHERE student_id=%s FOR UPDATE',(application['student_id'],))
        if cursor.fetchone():
            raise HTTPException(409,'This student already has an official placement.')
        cursor.execute("SELECT d.kind FROM vault_letters d LEFT JOIN vault_verifications v ON v.letter_id=d.id AND v.version=d.version "
                       "WHERE d.student_id=%s AND d.company_id=%s AND d.owner_role='partner' AND d.kind IN ('endorsement','acceptance') AND v.letter_id IS NULL",
                       (application['student_id'],application.get('company_id')))
        unverified=sorted(row['kind'] for row in cursor.fetchall())
        if unverified:
            raise HTTPException(409,"Verify the partner's "+' and '.join(unverified)+' letter in the vault first.')
        schedule=body.schedule.model_dump()
        if schedule['mode']!='Remote' and not schedule['site']:
            if application.get('latitude') is None or application.get('longitude') is None:
                raise HTTPException(400,'Set the worksite coordinates using the branch location option before deployment.')
            schedule['site']=dict(lat=application['latitude'],lng=application['longitude'],place='Company worksite',radius=DEFAULT_GEOFENCE_M)
        cursor.execute('INSERT INTO official_placements (student_id,application_id,coordinator_id,schedule,endorsement,acceptance,confirmed_at) VALUES (%s,%s,%s,%s,%s,%s,UTC_TIMESTAMP())',
            (application['student_id'],application_id,account['id'],json.dumps(schedule),body.endorsement.model_dump_json(),body.acceptance.model_dump_json()))
        record(cursor,application['class_code'],'coordinator',account['id'],application['student_id'],f"placement-{application['student_id']}",
               f"Confirmed deployment: {application['title']} ({schedule['mode']})")
    return {'ok':True}


QUERY='SELECT p.*,s.name,s.email,s.student_number,s.class_code,a.company_id,a.title,c.name AS company FROM official_placements p JOIN student_accounts s ON s.id=p.student_id JOIN internship_applications a ON a.id=p.application_id JOIN companies c ON c.id=a.company_id '


def placement_view(row,state):
    deployed=local_date(row['confirmed_at']).isoformat()
    history=[{'status':'Deployed','date':deployed,'note':'Confirmed by coordinator'}]
    if state['completedAt']:
        history.append({'status':'Completed','date':state['completedAt'],'note':'Confirmed by coordinator'})
    return dict(name=row['name'],email=row['email'],studentNo=row['student_number'],classCode=row['class_code'],
        applicationId=row['application_id'],company=row['company'],position=row['title'],status=state['status'],hours=state['hours'],requiredHours=state['requiredHours'],
        missing=state['missing'],documents=state['documents'],completedAt=state['completedAt'],
        schedule=json.loads(row['schedule']) if isinstance(row['schedule'],str) else row['schedule'],
        deployedAt=deployed,databasePlacement=True,real=True,history=history)


def read_placements(where,args,open_scope=None):
    """Official placements in scope; with `open_scope`, also where the interns still waiting for deployment stand."""
    with database() as connection:
        cursor=connection.cursor(dictionary=True)
        cursor.execute(QUERY+where,args)
        rows=cursor.fetchall()
        progress=deployed_progress(cursor,rows)
        result={'placements':[placement_view(row,progress[row['student_id']]) for row in rows]}
        if open_scope:
            result['pipeline']=pipeline(cursor,open_scope,args)
    return result


@router.get('/api/student/placements')
def mine(account=Depends(student)):
    return read_placements('WHERE p.student_id=%s',(account['id'],),'WHERE a.student_id=%s')


@router.get('/api/student/placement/documents')
def student_documents(account=Depends(student)):
    documents=shared_student_letters(account)
    with database() as connection:
        cursor=connection.cursor(dictionary=True)
        cursor.execute('SELECT endorsement,acceptance FROM official_placements WHERE student_id=%s',(account['id'],))
        row=cursor.fetchone()
    shared_kinds={file['kind'] for file in documents}
    for kind in ('endorsement','acceptance'):
        if kind in shared_kinds or not row or not row.get(kind):
            continue
        scan=json.loads(row[kind]) if isinstance(row[kind],str) else row[kind]
        documents.append(dict(kind=kind,name=scan['name']))
    return {'documents':documents}


def shared_student_letters(account):
    from vault_letters import student_metadata
    return student_metadata(account)


@router.get('/api/student/placement/documents/{kind}')
def student_document(kind:str,account=Depends(student)):
    if kind not in ('endorsement','acceptance'):
        raise HTTPException(404,'Document not found.')
    with database() as connection:
        cursor=connection.cursor(dictionary=True)
        cursor.execute(f'SELECT {kind} AS document FROM official_placements WHERE student_id=%s',(account['id'],))
        row=cursor.fetchone()
    if not row or not row.get('document'):
        raise HTTPException(404,'This letter is not available yet.')
    scan=json.loads(row['document']) if isinstance(row['document'],str) else row['document']
    return JSONResponse({'document':scan},headers={'Cache-Control':'no-store'})


@router.get('/api/coordinator/placements')
def batches(account=Depends(coordinator)):
    scope='JOIN coordinator_batches o ON o.class_code=s.class_code WHERE o.coordinator_id=%s'
    return read_placements(scope,(account['id'],),scope)


@router.get('/api/partner/placements')
def company(account=Depends(partner)):
    return read_placements('WHERE a.company_id=%s',(account['company_id'],))
