"""Programa de 5S: auditorias cruzadas mobile-first + planos de ação + ranking.
Run locally: uvicorn app.main:app --reload
"""
from __future__ import annotations
import io
import os
import re
import secrets
import time
import uuid
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from typing import Optional
from urllib.parse import urlencode, quote
import httpx

from fastapi import FastAPI, Depends, HTTPException, Request, UploadFile, File
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import text, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware
from PIL import Image, UnidentifiedImageError

from .checklists import AREAS, AUDIT_TYPES, SENSOS, SCORING
from .models import Base, SessionLocal, User, Team, Audit, Answer, Action, Registration, ProgramPortrait, engine, utcnow, NO_PLAN_DUE, plan_due, action_display_status
from .ranking import rankings, month_range, period_range, previous_rank_period
from . import seatalk_login
from .sheets import is_configured, sync_records, sync_ranking

SESSION_SECRET = os.getenv("SESSION_SECRET", "")
if not SESSION_SECRET or len(SESSION_SECRET) < 32:
    raise RuntimeError("Configure SESSION_SECRET (mínimo 32 caracteres) no Railway / .env")

app = FastAPI(title="Programa de 5S", docs_url=None, redoc_url=None)
BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = Path(os.getenv('UPLOAD_DIR','/data/uploads')).resolve()
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
app.mount('/static', StaticFiles(directory=str(BASE_DIR/'static')), name='static')

OPERATIONAL_AREAS = {
    'Inbound': ('Inbound', ('T1','T2','T3')),
    'Outbound': ('Outbound', ('T1','T2','T3')),
    'Esteira A': ('Processamento', ('T1','T2','T3','T5')),
    'Esteira B': ('Processamento', ('T1','T2','T3','T5')),
    'Esteira C': ('Processamento', ('T1','T2','T3','T5')),
    'Termoplástica': ('Processamento', ('T1','T2','T3','T5')),
    'Ilha de Tinta': ('Processamento', ('T1','T2','T3','T5')),
    'First Mile': ('Inbound', ('T4',)),
}

def seed_operational_teams():
    with SessionLocal() as db:
        for area,(macro,shifts) in OPERATIONAL_AREAS.items():
            for shift in shifts:
                if db.query(Team).filter_by(name=area,macro_area=macro,shift=shift).first():
                    continue
                try:
                    with db.begin_nested():
                        db.add(Team(name=area,macro_area=macro,shift=shift,leader_name='',active=True))
                        db.flush()
                except IntegrityError:
                    # Another worker may have created the same team.
                    pass
        db.commit()

@app.on_event('startup')
def initialize():
    Base.metadata.create_all(bind=engine)
    # Additive migration: preserve registrations already in production.
    with engine.begin() as conn:
        if engine.dialect.name == 'postgresql':
            conn.execute(text('ALTER TABLE registrations_5s ADD COLUMN IF NOT EXISTS requested_role VARCHAR(20)'))
        elif 'requested_role' not in {c['name'] for c in inspect(conn).get_columns('registrations_5s')}:
            conn.execute(text('ALTER TABLE registrations_5s ADD COLUMN requested_role VARCHAR(20)'))
    seed_operational_teams()
    # Contas administrativas são criadas no primeiro login Google verificado,
    # conforme GOOGLE_ADMIN_EMAILS. Não existem senhas locais.

@app.middleware('http')
async def csrf_protection(request:Request, call_next):
    if request.url.path.startswith('/api/') and request.method in ('POST','PUT','PATCH','DELETE'):
        expected=request.session.get('csrf')
        supplied=request.headers.get('X-CSRF-Token')
        if not expected or not supplied or not secrets.compare_digest(expected,supplied):
            return JSONResponse(status_code=403,content={'detail':'Sessão expirada ou token de proteção ausente.'})
    return await call_next(request)

# Session middleware must be OUTERMOST; CSRF accesses request.session.
app.add_middleware(SessionMiddleware, secret_key=SESSION_SECRET, same_site="lax",
                   https_only=True, max_age=60*60*12)

def get_db():
    db=SessionLocal()
    try: yield db
    finally: db.close()

def current_user(request:Request, db:Session=Depends(get_db)):
    uid=request.session.get('uid')
    if not uid: raise HTTPException(401,'Faça login para continuar.')
    user=db.get(User,uid)
    if not user or not user.active: raise HTTPException(401,'Acesso não autorizado.')
    return user

def require_admin(user:User):
    if user.role!='admin': raise HTTPException(403,'Acesso restrito à coordenação.')

def clean_string(value, limit=200):
    return (value or '').strip()[:limit]

def local_today():return datetime.now(ZoneInfo("America/Sao_Paulo")).date()

def to_iso(v):return v.isoformat() if v is not None else None

def serialize_user(u):
    return {'id':u.id,'name':u.name,'email':u.email,'role':u.role,'macro_area':u.macro_area,
            'team_id':u.team_id,'active':u.active}

def serialize_team(t, db):
    p=db.get(User,t.prefeito_id) if t.prefeito_id else None
    return {'id':t.id,'name':t.name,'macro_area':t.macro_area,'shift':t.shift,
            'leader_name':t.leader_name,'prefeito_id':t.prefeito_id,'prefeito_name':p.name if p else None,
            'active':t.active}

def serialize_audit(a,include_answers=False):
    result={'id':a.id,'audit_date':to_iso(a.audit_date),'program_week':a.program_week,
            'audit_type':a.audit_type,'macro_area':a.macro_area,'team_id':a.team_id,
            'team':a.team.name,'shift':a.team.shift,'auditor':a.auditor.name,
            'raw_score':a.raw_score,'converted_score':float(a.converted_score),
            'final_score':float(a.final_score),'key_question':a.key_question,'key_ok':a.key_ok,
            'zeroed':a.zeroed,'sync_status':a.sync_status,'sync_error':a.sync_error}
    if include_answers:
        result['answers']=[{'number':x.number,'text':x.text,'score':x.score,'status':x.status,
                            'note':x.note,'evidence':x.evidence} for x in a.answers]
    return result

def serialize_action(a,db=None):
    result_status=action_display_status(a)
    criterion=AREAS[a.team.macro_area]['questions'][a.number-1]
    result_history=[]
    if db is not None:
        history=db.query(Answer,Audit).join(Audit,Answer.audit_id==Audit.id).filter(
            Audit.team_id==a.team_id,Answer.number==a.number,Answer.text==criterion
        ).order_by(Audit.audit_date,Audit.id).all()
        result_history=[{'audit_id':audit.id,'date':to_iso(audit.audit_date),'week':audit.program_week,'status':answer.status} for answer,audit in history]
    failures=[x for x in result_history if x['status']=='Não OK']
    after_close=[x for x in failures if a.completed_at and x['date']>a.completed_at.isoformat()]
    followups=[x for x in result_history if a.completed_at and x['date']>a.completed_at.isoformat()]
    prior=sum(1 for x in failures if x['audit_id']!=a.audit_id and (x['date'],x['audit_id'])<(a.audit.audit_date.isoformat(),a.audit_id))
    effectiveness=('Não eficaz' if after_close else 'Sem novo desvio' if followups else 'Aguardando nova auditoria') if a.completed_at else 'Em tratativa'
    return {'id':a.id,'audit_id':a.audit_id,'number':a.number,'team_id':a.team_id,
            'team':a.team.name,'shift':a.team.shift,'macro_area':a.team.macro_area,
            'registered_at':to_iso(a.registered_at),'deviation':a.deviation,'senso':a.senso,
            'critical':a.critical,'corrective':a.corrective,'prevention':a.prevention,
            'owner':a.team.leader_name or a.owner or 'Líder da área a definir','due_date':to_iso(plan_due(a)),'status':a.status,'display_status':result_status,'criterion':criterion,
            'completed_at':to_iso(a.completed_at),'completion_evidence':a.completion_evidence,
            'recurrent':a.recurrent or prior>0,'occurrences':len(failures),'prior_occurrences':prior,'after_close_failures':len(after_close),'effectiveness':effectiveness,'history':result_history,'sync_status':a.sync_status,'sync_error':a.sync_error}

def google_login_configured():
    return bool(os.getenv('GOOGLE_CLIENT_ID') and os.getenv('GOOGLE_CLIENT_SECRET') and
                os.getenv('APP_PUBLIC_URL', '').startswith('https://'))


def google_admin_emails():
    return {email.strip().lower() for email in os.getenv('GOOGLE_ADMIN_EMAILS', '').split(',') if email.strip()}


SHOPEE_GOOGLE_DOMAINS = frozenset({'shopee.com', 'shopeemobile-external.com'})

def google_allowed_domains():
    configured = {d.strip().lower().lstrip('@') for d in
                  os.getenv('GOOGLE_ALLOWED_DOMAIN', '').split(',') if d.strip()}
    # Compatibility with the previous Railway configuration.
    if not configured or configured == {'shopee.com'}:
        return SHOPEE_GOOGLE_DOMAINS
    return SHOPEE_GOOGLE_DOMAINS.intersection(configured)

def is_allowed_google_email(email):
    local, sep, domain = (email or '').strip().lower().rpartition('@')
    return bool(sep and local and '@' not in local and domain in google_allowed_domains())

def google_redirect_uri():
    return os.environ['APP_PUBLIC_URL'].rstrip('/') + '/auth/google/callback'


@app.get('/api/auth/providers')
def auth_providers():
    return JSONResponse({'google': google_login_configured(), 'password': False, 'sea': seatalk_login.configured()},headers={'Cache-Control':'no-store'})


@app.get('/auth/google/start')
def google_login_start(request: Request):
    if not google_login_configured():
        raise HTTPException(503, 'Login Google não configurado no Railway.')
    state = secrets.token_urlsafe(32)
    request.session.clear()
    request.session['oauth_state'] = state
    request.session['oauth_started'] = time.time()
    params = {
        'client_id': os.environ['GOOGLE_CLIENT_ID'],
        'redirect_uri': google_redirect_uri(),
        'response_type': 'code',
        'scope': 'openid email profile',
        'state': state,
        'access_type': 'online',
        'prompt': 'select_account',
    }
    return RedirectResponse('https://accounts.google.com/o/oauth2/v2/auth?' + urlencode(params), status_code=302)


def fetch_google_claims(code: str) -> dict:
    # ID token verificado: aud, exp, iss, assinatura e email_verified.
    with httpx.Client(timeout=12) as client:
        response = client.post('https://oauth2.googleapis.com/token', data={
            'code': code,
            'client_id': os.environ['GOOGLE_CLIENT_ID'],
            'client_secret': os.environ['GOOGLE_CLIENT_SECRET'],
            'redirect_uri': google_redirect_uri(),
            'grant_type': 'authorization_code',
        })
        response.raise_for_status()
        jwt_token = response.json()['id_token']
    from google.oauth2 import id_token
    from google.auth.transport import requests as google_requests
    return id_token.verify_oauth2_token(jwt_token, google_requests.Request(), os.environ['GOOGLE_CLIENT_ID'])


@app.get('/auth/google/callback')
def google_login_callback(request: Request, db: Session = Depends(get_db)):
    expected = request.session.pop('oauth_state', None)
    started = request.session.pop('oauth_started', 0)
    received = request.query_params.get('state')
    if not expected or not received or not secrets.compare_digest(expected, received) or not 0 <= time.time()-started <= 600:
        return RedirectResponse('/?browser=1&auth_error=' + quote('Sessão de login expirada. Clique em Entrar com Google neste navegador para tentar novamente.'), status_code=303)
    if request.query_params.get('error'):
        return RedirectResponse('/?auth_error=' + quote('Autenticação Google cancelada.'), status_code=302)
    code = request.query_params.get('code')
    if not code or not google_login_configured():
        raise HTTPException(400, 'Autenticação Google não disponível.')
    try:
        claims = fetch_google_claims(code)
    except (ValueError, KeyError, httpx.HTTPError) as exc:
        raise HTTPException(401, 'Não foi possível confirmar a identidade Google.') from exc
    if not claims.get('email_verified'):
        raise HTTPException(403, 'É necessário utilizar um e-mail verificado.')
    return RedirectResponse(complete_verified_login(request, db, claims), status_code=302)

def complete_verified_login(request:Request, db:Session, claims:dict):
    # Call only after provider-side identity verification.
    email = str(claims.get('email', '')).strip().lower()
    if not is_allowed_google_email(email):
        raise HTTPException(403, 'Use uma conta @shopee.com ou @shopeemobile-external.com autorizada.')
    # Apenas os e-mails declarados em GOOGLE_ADMIN_EMAILS entram como
    # coordenação sem cadastro prévio. Demais pessoas precisam ser cadastradas.
    admin_emails = google_admin_emails()
    user = db.query(User).filter_by(email=email, active=True).first()
    if user is None:
        if db.query(User).filter_by(email=email).first():
            raise HTTPException(403, 'Conta desativada. Solicite acesso à coordenação do 5S.')
        if email not in admin_emails:
            request.session.clear()
            request.session['registration_email'] = email
            request.session['registration_name'] = clean_string(claims.get('name'), 140)
            request.session['csrf'] = secrets.token_urlsafe(32)
            return '/?cadastro=1'
        user = User(name=clean_string(claims.get('name') or 'Coordenação 5S', 140),
                    email=email, password_hash='google_oauth_only', role='admin', macro_area=None)
        db.add(user)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            user = db.query(User).filter_by(email=email, active=True).first()
            if user is None:
                raise HTTPException(403, 'Conta não habilitada.')
    elif email in admin_emails and user.role != 'admin':
        # Se um dos administradores já estiver cadastrado no banco com outro
        # perfil, respeite a lista explícita de administradores autorizados.
        user.role = 'admin'
        db.commit()
    request.session.clear()
    request.session['uid'] = user.id
    request.session['csrf'] = secrets.token_urlsafe(32)
    return '/'

@app.get('/auth/seatalk/native/challenge')
def seatalk_native_challenge(request:Request):
    if not seatalk_login.configured():
        raise HTTPException(503,'Login SeaTalk ainda não configurado.')
    challenge=secrets.token_urlsafe(32)
    request.session['sea_state']=challenge
    request.session['sea_started']=time.time()
    return JSONResponse({'state':challenge},headers={'Cache-Control':'no-store'})

class SeaLoginBody(BaseModel):
    state:str=Field(min_length=1,max_length=128)
    token:str=Field(min_length=1,max_length=8192)

@app.post('/auth/seatalk/native')
def seatalk_native_login(body:SeaLoginBody,request:Request,db:Session=Depends(get_db)):
    origin=os.getenv('APP_PUBLIC_URL','').rstrip('/')
    if not origin or request.headers.get('Origin')!=origin or not request.headers.get('Content-Type','').lower().startswith('application/json'):
        raise HTTPException(403,'Origem da autenticação inválida.')
    expected=request.session.pop('sea_state',None)
    started=request.session.pop('sea_started',0)
    if not seatalk_login.configured() or not expected or not secrets.compare_digest(expected,body.state) or not 0<=time.time()-started<=300:
        raise HTTPException(400,'Tentativa expirada. Tente entrar novamente.')
    try:
        claims=seatalk_login.employee_from_sso(body.token)
    except (ValueError,KeyError,TypeError,RuntimeError,httpx.HTTPError):
        raise HTTPException(503,'Não foi possível validar a conta SeaTalk. Tente novamente ou consulte a coordenação.') from None
    redirect=complete_verified_login(request,db,claims)
    return JSONResponse({'redirect':redirect},headers={'Cache-Control':'no-store'})

@app.get('/')
@app.get('/sea')
@app.get('/sea/v2')
def index():
    return FileResponse(BASE_DIR/'static'/'index.html',headers={'Cache-Control':'no-store, no-cache, must-revalidate, max-age=0','Pragma':'no-cache','Expires':'0'})

@app.get('/manifest.webmanifest')
def manifest(): return FileResponse(BASE_DIR/'static'/'manifest.webmanifest',media_type='application/manifest+json')

@app.get('/health')
def health(db:Session=Depends(get_db)):
    try:db.execute(text('SELECT 1'));return {'status':'ok'}
    except Exception as exc: raise HTTPException(503,'Banco indisponível') from exc

@app.get('/api/me')
def me(request:Request,user:User=Depends(current_user)):
    return {'user':serialize_user(user),'csrf':request.session.get('csrf'),'sheets_configured':is_configured(),
            'program_name':'Programa de 5S · 5S','google_login':google_login_configured()}

@app.post('/api/logout')
def logout(request:Request,user:User=Depends(current_user)):
    request.session.clear();return {'ok':True}

def registration_identity(request: Request):
    email = request.session.get('registration_email')
    if not is_allowed_google_email(email):
        raise HTTPException(403, 'Entre com sua conta Google @shopee.com ou @shopeemobile-external.com.')
    return email

def registration_json(r):
    # The existing registration column stores the selected operational area.
    # Older rows used a macroarea and are retained for coordinator review.
    area=r.macro_area
    macro=OPERATIONAL_AREAS[area][0] if area in OPERATIONAL_AREAS else area
    return {'id':r.id,'email':r.email,'name':r.name,'area':area,'macro_area':macro,
            'shift':r.shift,'manager':r.manager,'requested_role':r.requested_role,'status':r.status}

@app.get('/api/registration/session')
def registration_session(request: Request, db: Session = Depends(get_db)):
    email = request.session.get('registration_email')
    if not email:
        return {'pending_login':False}
    if not is_allowed_google_email(email):
        request.session.clear()
        return {'pending_login':False}
    user = db.query(User).filter_by(email=email,active=True).first()
    if user:
        request.session.clear()
        request.session['uid'] = user.id
        request.session['csrf'] = secrets.token_urlsafe(32)
        return {'pending_login':False}
    r = db.query(Registration).filter_by(email=email).first()
    return {'pending_login':True,'email':email,'name':request.session.get('registration_name',''),
            'csrf':request.session.get('csrf'),'registration':registration_json(r) if r else None,
            'operational_areas':{name:list(shifts) for name,(_,shifts) in OPERATIONAL_AREAS.items()}}

class RegistrationBody(BaseModel):
    name: str = Field(min_length=2,max_length=140)
    requested_role: str
    area: str
    shift: str
    manager: str = Field(min_length=2,max_length=140)

@app.post('/api/registration')
def register(body:RegistrationBody,request:Request,db:Session=Depends(get_db)):
    email=registration_identity(request)
    if body.requested_role not in ('supervisor','lider','prefeito'):
        raise HTTPException(422,'Selecione Supervisor, Líder ou Prefeito.')
    if body.area not in OPERATIONAL_AREAS or body.shift not in OPERATIONAL_AREAS[body.area][1]:
        raise HTTPException(422,'Selecione uma área e turno válidos.')
    if len(body.name.strip())<2 or len(body.manager.strip())<2:
        raise HTTPException(422,'Informe nome e gestor.')
    if db.query(User).filter_by(email=email).first():
        raise HTTPException(409,'Conta já cadastrada. Entre novamente.')
    r=db.query(Registration).filter_by(email=email).first()
    if r and r.status=='aprovado':
        raise HTTPException(409,'Cadastro já aprovado. Entre novamente.')
    if not r:
        r=Registration(email=email)
        db.add(r)
    r.name=body.name.strip();r.macro_area=body.area
    r.shift=body.shift;r.manager=body.manager.strip();r.requested_role=body.requested_role;r.status='pendente'
    try: db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Cadastro já enviado. Atualize a página.')
    return registration_json(r)

APPROVAL_ROLES = {
    'admin': ('supervisor','lider','prefeito','auditor'),
    'supervisor': ('lider','prefeito'),
    'lider': ('prefeito',),
}

def registration_teams(r,db):
    q=db.query(Team).filter_by(active=True,shift=r.shift)
    if r.macro_area in OPERATIONAL_AREAS:
        return q.filter_by(name=r.macro_area,macro_area=OPERATIONAL_AREAS[r.macro_area][0]).all()
    return q.filter_by(macro_area=r.macro_area).all()

def approval_teams(user,r,db):
    allowed=APPROVAL_ROLES.get(user.role,())
    if not allowed:return []
    candidates=registration_teams(r,db)
    if user.role=='admin':return candidates
    # Only the requested lower-level profile, never an escalation.
    if r.requested_role not in allowed or not user.team_id:return []
    origin=db.get(Team,user.team_id)
    if not origin or not origin.active or origin.macro_area!=user.macro_area:return []
    if user.role=='lider':return [t for t in candidates if t.id==origin.id]
    return [t for t in candidates if t.macro_area==origin.macro_area and t.shift==origin.shift]

def require_approver(user):
    if user.role not in APPROVAL_ROLES:raise HTTPException(403,'Sem permissão para aprovar cadastros.')

@app.get('/api/registrations')
def registrations(db:Session=Depends(get_db),user:User=Depends(current_user)):
    require_approver(user)
    result=[]
    for r in db.query(Registration).order_by(Registration.id.desc()).all():
        if user.role!='admin' and r.status!='pendente':continue
        eligible=approval_teams(user,r,db)
        if user.role!='admin' and not eligible:continue
        result.append({**registration_json(r),'eligible_team_ids':[t.id for t in eligible],
                       'allowed_roles':list(APPROVAL_ROLES[user.role]) if user.role=='admin' else [r.requested_role]})
    return result

class ApprovalBody(BaseModel):
    role: str
    team_id: Optional[int] = None

@app.post('/api/registrations/{rid}/approve')
def approve_registration(rid:int,body:ApprovalBody,db:Session=Depends(get_db),user:User=Depends(current_user)):
    require_approver(user)
    if body.role not in APPROVAL_ROLES[user.role]:
        raise HTTPException(403,'Não é permitido aprovar esse perfil.')
    r=db.query(Registration).filter_by(id=rid).with_for_update().first()
    if not r or r.status!='pendente':
        raise HTTPException(404,'Solicitação pendente não encontrada.')
    if user.role!='admin' and body.role!=r.requested_role:
        raise HTTPException(403,'A função solicitada não pode ser alterada por este perfil.')
    eligible=approval_teams(user,r,db)
    if not eligible:
        raise HTTPException(403,'Solicitação fora da sua hierarquia, área ou turno.')
    t=next((team for team in eligible if team.id==body.team_id),None) if body.team_id else (eligible[0] if len(eligible)==1 else None)
    if not t:
        raise HTTPException(422,'Selecione uma equipe autorizada para esta solicitação.')
    if db.query(User).filter_by(email=r.email).first():
        raise HTTPException(409,'Já existe usuário com este e-mail.')
    new_user=User(name=r.name,email=r.email,password_hash='google_oauth_only',
                role=body.role,macro_area=t.macro_area,team_id=t.id,active=True)
    db.add(new_user)
    r.status='aprovado'
    # Preserve existing leadership and prefect assignments.
    if not t.leader_name and body.role in ('lider','prefeito'):
        t.leader_name=r.name if body.role=='lider' else r.manager
    if body.role=='prefeito' and not t.prefeito_id:
        db.flush()
        t.prefeito_id=new_user.id
    try:db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Solicitação já processada.')
    return {'ok':True}

@app.post('/api/registrations/{rid}/reject')
def reject_registration(rid:int,db:Session=Depends(get_db),user:User=Depends(current_user)):
    require_approver(user)
    r=db.query(Registration).filter_by(id=rid).with_for_update().first()
    if not r or r.status!='pendente':raise HTTPException(404,'Solicitação pendente não encontrada.')
    if user.role!='admin' and not approval_teams(user,r,db):
        raise HTTPException(403,'Solicitação fora da sua hierarquia, área ou turno.')
    r.status='recusado';db.commit()
    return {'ok':True}

# Portraits are stored separately from audit evidence and require a valid session.
PROGRAM_PEOPLE = frozenset({'ursula','amom'})

@app.get('/api/about')
def about_metadata(db:Session=Depends(get_db),user:User=Depends(current_user)):
    return {'portraits':{p.person:to_iso(p.updated_at) for p in db.query(ProgramPortrait).all()}}

@app.get('/api/about/portrait/{person}')
def about_portrait(person:str,db:Session=Depends(get_db),user:User=Depends(current_user)):
    if person not in PROGRAM_PEOPLE:raise HTTPException(404)
    row=db.get(ProgramPortrait,person)
    if not row:raise HTTPException(404)
    return Response(content=row.content,media_type='image/jpeg',headers={'Cache-Control':'private, no-store'})

@app.post('/api/about/portrait/{person}')
async def set_about_portrait(person:str,file:UploadFile=File(...),db:Session=Depends(get_db),user:User=Depends(current_user)):
    require_admin(user)
    if person not in PROGRAM_PEOPLE:raise HTTPException(404)
    if file.content_type not in {'image/jpeg','image/png','image/webp'}:raise HTTPException(422,'Envie uma foto JPG, PNG ou WebP.')
    raw=await file.read(8*1024*1024+1)
    if len(raw)>8*1024*1024:raise HTTPException(413,'Foto acima de 8 MB.')
    try:
        from PIL import ImageOps
        with Image.open(io.BytesIO(raw)) as img:
            if img.width*img.height>25_000_000:raise ValueError('Imagem muito grande')
            portrait=ImageOps.exif_transpose(img).convert('RGB')
            portrait.thumbnail((640,640))
            out=io.BytesIO()
            portrait.save(out,format='JPEG',quality=88,optimize=True)
    except (UnidentifiedImageError,ValueError,OSError,Image.DecompressionBombError):
        raise HTTPException(422,'Imagem inválida.')
    row=db.get(ProgramPortrait,person)
    if not row:
        row=ProgramPortrait(person=person,content=out.getvalue())
        db.add(row)
    else:row.content=out.getvalue()
    row.updated_at=utcnow()
    db.commit()
    return {'ok':True,'version':to_iso(row.updated_at)}

@app.get('/api/meta')
def meta(user:User=Depends(current_user)):
    return {'areas':AREAS,'sensos':SENSOS,'scale':SCORING,'audit_types':AUDIT_TYPES,
            'criteria_status':'propostos, pendentes de validação formal com liderança/HSE'}

@app.get('/api/teams')
def teams(db:Session=Depends(get_db),user:User=Depends(current_user)):
    return [serialize_team(t,db) for t in db.query(Team).order_by(Team.macro_area,Team.name,Team.shift).all()]

class TeamBody(BaseModel):
    name:str=Field(min_length=2,max_length=110)
    macro_area:str
    shift:str
    leader_name:str=''
    prefeito_id:Optional[int]=None
    active:bool=True


def check_team_payload(payload:TeamBody,db):
    if payload.macro_area not in AREAS: raise HTTPException(422,'Macroárea inválida.')
    if payload.shift not in ('T1','T2','T3','T4','T5','Outro'): raise HTTPException(422,'Turno inválido.')
    if payload.prefeito_id:
        prefeito=db.get(User,payload.prefeito_id)
        if not prefeito or prefeito.role!='prefeito' or prefeito.macro_area!=payload.macro_area:
            raise HTTPException(422,'Prefeito deve estar cadastrado na mesma macroárea.')

@app.post('/api/teams',status_code=201)
def create_team(body:TeamBody,db:Session=Depends(get_db),user:User=Depends(current_user)):
    require_admin(user);check_team_payload(body,db)
    team=Team(name=body.name.strip(),macro_area=body.macro_area,shift=body.shift,
              leader_name=clean_string(body.leader_name,140),prefeito_id=body.prefeito_id,active=body.active)
    db.add(team)
    try:db.commit()
    except IntegrityError: db.rollback();raise HTTPException(409,'Essa área/equipe/turno já está cadastrada.')
    return serialize_team(team,db)

@app.put('/api/teams/{team_id}')
def update_team(team_id:int,body:TeamBody,db:Session=Depends(get_db),user:User=Depends(current_user)):
    require_admin(user);check_team_payload(body,db)
    obj=db.get(Team,team_id)
    if not obj:raise HTTPException(404,'Equipe não encontrada.')
    obj.name=body.name.strip();obj.macro_area=body.macro_area;obj.shift=body.shift
    obj.leader_name=clean_string(body.leader_name,140);obj.prefeito_id=body.prefeito_id;obj.active=body.active
    try:db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'Equipe duplicada.')
    return serialize_team(obj,db)

@app.get('/api/users')
def users(db:Session=Depends(get_db),user:User=Depends(current_user)):
    return [serialize_user(u) for u in db.query(User).order_by(User.name).all()]

class UserBody(BaseModel):
    name:str=Field(min_length=2,max_length=140)
    email:str=Field(min_length=4,max_length=180)
    role:str
    macro_area:Optional[str]=None
    team_id:Optional[int]=None

@app.post('/api/users',status_code=201)
def create_user(body:UserBody,db:Session=Depends(get_db),user:User=Depends(current_user)):
    require_admin(user)
    if body.role not in ('admin','auditor','lider','prefeito','supervisor'):raise HTTPException(422,'Perfil inválido.')
    if body.macro_area and body.macro_area not in AREAS:raise HTTPException(422,'Macroárea inválida.')
    if body.role!='admin' and not body.macro_area:raise HTTPException(422,'Macroárea obrigatória para este perfil.')
    if body.team_id:
        team=db.get(Team,body.team_id)
        if not team or team.macro_area != body.macro_area:raise HTTPException(422,'Equipe incompatível com macroárea.')
    user2=User(name=body.name.strip(),email=body.email.strip().lower(),role=body.role,
               macro_area=body.macro_area or None,team_id=body.team_id,password_hash='google_oauth_only')
    db.add(user2)
    try:db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'E-mail já cadastrado.')
    return serialize_user(user2)

class UserUpdate(BaseModel):
    active:Optional[bool]=None
    macro_area:Optional[str]=None
    team_id:Optional[int]=None

@app.patch('/api/users/{uid}')
def update_user(uid:int,body:UserUpdate,db:Session=Depends(get_db),user:User=Depends(current_user)):
    require_admin(user)
    obj=db.get(User,uid)
    if not obj:raise HTTPException(404,'Usuário não encontrado')
    changes=body.model_fields_set
    if 'active' in changes:
        if obj.id==user.id and body.active is False:raise HTTPException(422,'Não é possível desativar seu próprio usuário.')
        obj.active=body.active
    if 'macro_area' in changes:
        if body.macro_area and body.macro_area not in AREAS:raise HTTPException(422,'Macroárea inválida')
        obj.macro_area=body.macro_area
    if 'team_id' in changes:
        if body.team_id:
            team=db.get(Team,body.team_id)
            if not team or team.macro_area!=obj.macro_area:raise HTTPException(422,'Equipe inválida')
        obj.team_id=body.team_id
    db.commit();return serialize_user(obj)

@app.post('/api/upload',status_code=201)
async def upload(file:UploadFile=File(...),user:User=Depends(current_user)):
    allowed={'image/jpeg','image/png','image/webp'}
    if file.content_type not in allowed: raise HTTPException(422,'Envie uma foto JPG, PNG ou WebP.')
    raw=await file.read(8*1024*1024+1)
    if len(raw)>8*1024*1024:raise HTTPException(413,'Foto acima de 8 MB.')
    try:
        img=Image.open(io.BytesIO(raw));img.verify()
        img=Image.open(io.BytesIO(raw));img=img.convert('RGB')
        img.thumbnail((1800,1800))
    except (UnidentifiedImageError,ValueError,OSError):raise HTTPException(422,'Arquivo de imagem inválido.')
    name=f'{uuid.uuid4().hex}.jpg'
    img.save(UPLOAD_DIR/name,format='JPEG',quality=82,optimize=True)
    return {'path':name,'url':f'/api/uploads/{name}'}

@app.get('/api/uploads/{name}')
def media(name:str,user:User=Depends(current_user)):
    if not re.fullmatch(r'[a-f0-9]{32}\.jpg',name):raise HTTPException(404)
    path=UPLOAD_DIR/name
    if not path.is_file():raise HTTPException(404,'Evidência não localizada. Confira o volume persistente.')
    return FileResponse(path,media_type='image/jpeg',headers={'Cache-Control':'private, max-age=600'})

class PlanBody(BaseModel):
    # Compatibility with old clients: only classification and deviation are used.
    senso:str
    critical:bool=False
    deviation:str=''
    corrective:str=''
    prevention:str=''
    owner:str=''
    due_date:Optional[date]=None
    recurrent:bool=False

class AnswerBody(BaseModel):
    number:int=Field(ge=1,le=10)
    score:int=Field(ge=0,le=4)
    status:str
    note:str=''
    evidence:Optional[str]=None
    plan:Optional[PlanBody]=None

class AuditBody(BaseModel):
    team_id:int
    # Legacy clients may still send these fields; the server determines both.
    audit_date:Optional[date]=None
    program_week:Optional[int]=None
    audit_type:str
    answers:list[AnswerBody]


def validate_evidence_path(path):
    if path is None or path=='':return None
    if not re.fullmatch(r'[a-f0-9]{32}\.jpg',path) or not (UPLOAD_DIR/path).is_file():
        raise HTTPException(422,'Evidência inválida ou indisponível.')
    return path

@app.post('/api/audits',status_code=201)
def create_audit(body:AuditBody,db:Session=Depends(get_db),user:User=Depends(current_user)):
    if not user.macro_area and user.role!='admin':raise HTTPException(403,'Cadastre a macroárea de origem do auditor antes de auditar.')
    team=db.get(Team,body.team_id)
    if not team or not team.active:raise HTTPException(422,'Equipe não encontrada ou inativa.')
    if team.macro_area==user.macro_area or (user.team_id and user.team_id==team.id):
        raise HTTPException(403,'Auditoria cruzada: não é permitido avaliar a própria macroárea/equipe.')
    if body.audit_type not in AUDIT_TYPES:raise HTTPException(422,'Tipo de auditoria inválido.')
    if len(body.answers)!=10 or {x.number for x in body.answers}!=set(range(1,11)):
        raise HTTPException(422,'É obrigatório responder às 10 perguntas, sem duplicatas.')
    qmap={x.number:x for x in body.answers}
    key=AREAS[team.macro_area]['key']
    for answer in body.answers:
        if answer.status not in ('OK','Não OK'):raise HTTPException(422,f'Pergunta {answer.number}: status inválido')
        validate_evidence_path(answer.evidence)
        if answer.status=='Não OK':
            if not answer.plan:raise HTTPException(422,f'Pergunta {answer.number}: classifique o desvio.')
            if answer.plan.senso not in SENSOS:raise HTTPException(422,f'Pergunta {answer.number}: senso inválido')
            if not answer.evidence:
                raise HTTPException(422,f'Pergunta {answer.number}: foto obrigatória para Não OK.')
        if answer.plan and answer.plan.senso not in SENSOS:
            raise HTTPException(422,f'Pergunta {answer.number}: senso inválido')
    raw=sum(x.score for x in body.answers)
    converted=raw*2.5
    key_ok=qmap[key].status=='OK'
    audit_date=local_today()
    program_week=audit_date.isocalendar().week
    a=Audit(audit_date=audit_date,program_week=program_week,audit_type=body.audit_type,
            macro_area=team.macro_area,team_id=team.id,auditor_id=user.id,key_question=key,
            key_ok=key_ok,raw_score=raw,converted_score=converted,final_score=converted if key_ok else 0,
            zeroed=not key_ok)
    db.add(a);db.flush()
    for answer in sorted(body.answers,key=lambda x:x.number):
        db.add(Answer(audit_id=a.id,number=answer.number,text=AREAS[team.macro_area]['questions'][answer.number-1],
                      score=answer.score,status=answer.status,note=clean_string(answer.note,3000),evidence=answer.evidence))
        if answer.status=='Não OK':
            p=answer.plan
            criterion=AREAS[team.macro_area]['questions'][answer.number-1]
            prior=db.query(Answer).join(Audit,Answer.audit_id==Audit.id).filter(
                Audit.team_id==team.id,Audit.id!=a.id,Answer.number==answer.number,
                Answer.text==criterion,Answer.status=='Não OK',
                Audit.audit_date<=audit_date).first()
            db.add(Action(audit_id=a.id,number=answer.number,team_id=team.id,
                          registered_at=audit_date,deviation=clean_string(p.deviation or answer.note or criterion,3000),senso=p.senso,
                          critical=p.critical,corrective='',prevention='',
                          owner=team.leader_name or 'Líder da área a definir',due_date=NO_PLAN_DUE,
                          status='Pendente',recurrent=bool(prior)))
    db.commit()
    a=db.get(Audit,a.id)
    sync=sync_records(db,audits=[a],actions=db.query(Action).filter_by(audit_id=a.id).all())
    return {'audit':serialize_audit(a,True),'sync':sync}

@app.get('/api/audits')
def audits(db:Session=Depends(get_db),user:User=Depends(current_user)):
    data=db.query(Audit).order_by(Audit.audit_date.desc(),Audit.id.desc()).limit(250).all()
    return [serialize_audit(a) for a in data]

@app.get('/api/audits/{aid}')
def get_audit(aid:int,db:Session=Depends(get_db),user:User=Depends(current_user)):
    obj=db.get(Audit,aid)
    if not obj:raise HTTPException(404,'Auditoria não encontrada')
    result=serialize_audit(obj,True)
    result['actions']=[serialize_action(a,db) for a in db.query(Action).filter_by(audit_id=aid).order_by(Action.number).all()]
    return result

@app.get('/api/actions')
def actions(db:Session=Depends(get_db),user:User=Depends(current_user)):
    return [serialize_action(a,db) for a in db.query(Action).order_by(Action.due_date,Action.id).limit(500).all()]

class ActionUpdate(BaseModel):
    status:str
    completion_evidence:Optional[str]=None
    prevention:Optional[str]=None
    corrective:Optional[str]=Field(default=None,max_length=3000)
    due_date:Optional[date]=None

@app.patch('/api/actions/{aid}')
def update_action(aid:int,body:ActionUpdate,db:Session=Depends(get_db),user:User=Depends(current_user)):
    a=db.get(Action,aid)
    if not a:raise HTTPException(404,'Ação não encontrada')
    if user.role!='admin' and not (user.role=='lider' and user.team_id==a.team_id):
        raise HTTPException(403,'Somente o líder vinculado à equipe ou a coordenação pode atualizar esta ação.')
    if a.status=='Concluída':
        raise HTTPException(409,'Ação concluída; histórico preservado.')
    if body.status not in ('Em andamento','Concluída'):
        raise HTTPException(422,'Status inválido')
    due=plan_due(a)
    if body.due_date and due and body.due_date!=due:
        raise HTTPException(422,'O prazo original não pode ser alterado.')
    if not due:
        if not body.due_date or body.due_date<local_today() or body.due_date==NO_PLAN_DUE:
            raise HTTPException(422,'Informe um prazo válido, a partir de hoje.')
        a.due_date=body.due_date
    if body.corrective is not None:
        a.corrective=clean_string(body.corrective,3000)
    if len(a.corrective.strip())<3:
        raise HTTPException(422,'Informe a ação corretiva.')
    if body.prevention is not None:a.prevention=clean_string(body.prevention,3000)
    if body.completion_evidence:a.completion_evidence=validate_evidence_path(body.completion_evidence)
    if body.status=='Concluída':
        if not a.completion_evidence:raise HTTPException(422,'Anexe foto de conclusão antes de concluir a ação.')
        a.completed_at=local_today()
    else:a.completed_at=None
    a.status=body.status
    a.owner=a.team.leader_name or (user.name if user.role=='lider' else a.owner)
    a.sync_status='pendente';db.commit()
    sync=sync_records(db,audits=[],actions=[a])
    # Refresh linked audit summary, when available (action status).
    linked=db.get(Audit,a.audit_id)
    if linked: linked.sync_status='pendente';db.commit();sync_records(db,audits=[linked],actions=[])
    return {'action':serialize_action(a,db),'sync':sync}

@app.get('/api/ranking')
def get_ranking(period:Optional[str]=None,db:Session=Depends(get_db),user:User=Depends(current_user)):
    period=period or local_today().strftime('%Y-%m')
    try: period_range(period)
    except (ValueError,TypeError,OverflowError):raise HTTPException(422,'Período deve ser AAAA-MM ou AAAA-Www.')
    return rankings(db,period)

@app.get('/api/ranking/compare')
def compare_ranking(period:str,count:int=5,db:Session=Depends(get_db),user:User=Depends(current_user)):
    if not 2<=count<=12:raise HTTPException(422,'Selecione entre 2 e 12 períodos.')
    try:
        if period_range(period)[1]>local_today():raise ValueError('Período ainda aberto')
        periods=[period]
        for _ in range(count-1):periods.append(previous_rank_period(periods[-1]))
        periods.reverse()
        return {'periods':periods,'results':{p:rankings(db,p) for p in periods}}
    except (ValueError,TypeError,OverflowError):raise HTTPException(422,'Selecione um período encerrado válido.')

@app.get('/api/dashboard')
def dashboard(db:Session=Depends(get_db),user:User=Depends(current_user)):
    all_audits=db.query(Audit).all();all_actions=db.query(Action).all()
    official=[a for a in all_audits if a.audit_type in ('oficial','cruzada')]
    return {'audits':len(all_audits),'official':len(official),
            'average':round(sum(float(a.final_score) for a in official)/len(official),1) if official else None,
            'zeroed':sum(a.zeroed for a in official),
            'pending_actions':sum(a.status!='Concluída' for a in all_actions),
            'critical_pending':sum(a.critical and a.status!='Concluída' for a in all_actions),
            'action_counts':{status:sum(action_display_status(a)==status for a in all_actions) for status in ('Plano de ação pendente','Em andamento','Atrasada','Concluída no prazo','Concluída com atraso')},
            'sheets_configured':is_configured(),
            'sheets_pending':sum(a.sync_status!='sincronizado' for a in all_audits)+sum(a.sync_status!='sincronizado' for a in all_actions)}

@app.post('/api/sync')
def retry_sync(db:Session=Depends(get_db),user:User=Depends(current_user)):
    require_admin(user);return sync_records(db)

@app.post('/api/sync-ranking')
def retry_ranking(period:str,db:Session=Depends(get_db),user:User=Depends(current_user)):
    require_admin(user)
    try:
        if period_range(period)[1]>local_today():raise ValueError('Período ainda aberto')
    except (ValueError,TypeError,OverflowError):raise HTTPException(422,'Selecione um período encerrado válido.')
    try:return sync_ranking(db,period)
    except Exception as exc:raise HTTPException(502,f'Sincronização falhou: {str(exc)[:250]}')
