"""Testes locais usando OAuth Google simulado (nenhuma chamada real ao Google)."""
import io
import os
import tempfile
from datetime import date
from pathlib import Path
from urllib.parse import urlparse, parse_qs

TEST_DIR = Path(tempfile.mkdtemp(prefix='programa5s-google-test-'))
os.environ['DATABASE_URL'] = 'sqlite:///' + str(TEST_DIR/'test.db')
os.environ['SESSION_SECRET'] = 'teste-uma-chave-longa-e-aleatoria-com-64-caracteres-00000000'
os.environ['UPLOAD_DIR'] = str(TEST_DIR/'uploads')
os.environ['GOOGLE_ADMIN_EMAILS'] = 'amom.ferreira@shopee.com,ursula.fragata@shopee.com'
os.environ['GOOGLE_ALLOWED_DOMAIN'] = 'shopee.com'
os.environ['GOOGLE_CLIENT_ID'] = 'test-client.apps.googleusercontent.com'
os.environ['GOOGLE_CLIENT_SECRET'] = 'segredo-test-only'
os.environ['APP_PUBLIC_URL'] = 'https://testserver'
os.environ.pop('GOOGLE_SERVICE_ACCOUNT_JSON', None)

from fastapi.testclient import TestClient
from PIL import Image
import app.main as main
from app.checklists import AREAS


def oauth_login(client, monkeypatch, email, expect_status=302):
    """Faz o fluxo real de state+sessão; substitui SOMENTE validação remota do ID token."""
    monkeypatch.setattr(main, 'fetch_google_claims', lambda code: {
        'email': email, 'email_verified': True, 'name': email.split('@')[0],
        'iss': 'https://accounts.google.com'
    })
    begin = client.get('/auth/google/start', follow_redirects=False)
    assert begin.status_code == 302
    redirect = urlparse(begin.headers['location'])
    assert redirect.netloc == 'accounts.google.com'
    query = parse_qs(redirect.query)
    assert query['redirect_uri'] == ['https://testserver/auth/google/callback']
    finish = client.get('/auth/google/callback', params={'code': 'token-mock','state':query['state'][0]},follow_redirects=False)
    assert finish.status_code == expect_status, finish.text
    if expect_status == 302:
        me = client.get('/api/me')
        assert me.status_code == 200, me.text
        return {'X-CSRF-Token':me.json()['csrf']}


def post(client,path,data,headers):
    r=client.post(path,json=data,headers=headers)
    assert r.status_code in (200,201),r.text
    return r.json()


def test_google_only_and_two_administrators(monkeypatch):
    with TestClient(main.app,base_url='https://testserver') as client:
        assert client.get('/api/auth/providers').json()=={'google':True,'password':False,'sea':False}
        assert client.post('/api/login',json={'email':'x','password':'x'}).status_code in (403,404)
        for email in ('amom.ferreira@shopee.com','ursula.fragata@shopee.com'):
            oauth_login(client,monkeypatch,email)
            user=client.get('/api/me').json()['user']
            assert user['email']==email and user['role']=='admin'
        # Fora da lista não ganha cadastro automaticamente
        monkeypatch.setattr(main,'fetch_google_claims',lambda code:{'email':'desconhecido@shopee.com','email_verified':True,'name':'Novo'})
        start=client.get('/auth/google/start',follow_redirects=False)
        state=parse_qs(urlparse(start.headers['location']).query)['state'][0]
        assert client.get('/auth/google/callback',params={'code':'mock','state':state},follow_redirects=False).status_code==302
        assert client.get('/api/registration/session').json()['pending_login']
        # Conta Google de outro domínio é bloqueada
        oauth_login(client,monkeypatch,'outro@gmail.com',expect_status=403)


def test_cross_audit_key_question_and_action_flow(monkeypatch):
    monkeypatch.setattr(main,'local_today',lambda:date(2026,12,2))
    with TestClient(main.app,base_url='https://testserver') as client:
        headers=oauth_login(client,monkeypatch,'amom.ferreira@shopee.com')
        assert client.get('/health').json()['status']=='ok'
        inbound=post(client,'/api/teams',{'name':'Line Haul','macro_area':'Inbound','shift':'T1','leader_name':'Líder A'},headers)
        processing=next(t for t in client.get('/api/teams').json() if t['name']=='Esteira A' and t['shift']=='T2')
        outbound=post(client,'/api/teams',{'name':'Stage Out','macro_area':'Outbound','shift':'T3','leader_name':'Líder C'},headers)
        post(client,'/api/users',{'name':'Auditor Processamento','email':'auditor@shopee.com',
                                  'role':'auditor','macro_area':'Processamento'},headers)
        post(client,'/api/users',{'name':'Líder Inbound','email':'lider@shopee.com',
                                  'role':'lider','macro_area':'Inbound','team_id':inbound['id']},headers)
        client.post('/api/logout',headers=headers)
        auditor=oauth_login(client,monkeypatch,'auditor@shopee.com')
        answers=[{'number':i,'score':4,'status':'OK','note':'','evidence':None} for i in range(1,11)]
        answers[3]={'number':4,'score':4,'status':'Não OK','note':'Direcionamento incorreto ao grid','evidence':None,
                    'plan':{'senso':'Padronização','critical':True,'deviation':'Volume encaminhado para grid incorreto',
                            'corrective':'Corrigir direcionamento conforme PDA','prevention':'Reforçar orientação',
                            'owner':'Lider Inbound','due_date':'2026-12-04','recurrent':False}}
        doc={'team_id':inbound['id'],'audit_date':'2026-12-01','program_week':5,'audit_type':'cruzada','answers':answers}
        assert client.get('/api/meta').json()['audit_types']==['diagnostico','cruzada']
        for old_type in ('preparatoria','oficial'):
            assert client.post('/api/audits',json={**doc,'audit_type':old_type},headers=auditor).status_code==422
        own={**doc,'team_id':processing['id']}
        forbidden=client.post('/api/audits',json=own,headers=auditor)
        assert forbidden.status_code==403
        missing_action={**doc,'answers':[dict(x) for x in answers]}
        missing_action['answers'][3].pop('plan',None)
        invalid=client.post('/api/audits',json=missing_action,headers=auditor)
        assert invalid.status_code==422
        missing_photo=client.post('/api/audits',json=doc,headers=auditor)
        assert missing_photo.status_code==422 and 'foto obrigatória' in missing_photo.json()['detail']
        img=Image.new('RGB',(120,80),color='orange');buf=io.BytesIO();img.save(buf,format='PNG')
        photo=client.post('/api/upload',files={'file':('desvio.png',buf.getvalue(),'image/png')},headers=auditor)
        assert photo.status_code==201,photo.text
        doc['answers'][3]['evidence']=photo.json()['path']
        audit=post(client,'/api/audits',doc,auditor)['audit']
        assert audit['audit_date']=='2026-12-02' and audit['program_week']==49
        assert audit['raw_score']==40 and audit['converted_score']==100
        assert audit['key_question']==4 and audit['zeroed'] and audit['final_score']==0
        assert audit['sync_status']=='pendente'
        actions=client.get('/api/actions').json()
        assert len(actions)==1 and actions[0]['critical']
        assert actions[0]['display_status']=='Plano de ação pendente' and actions[0]['due_date'] is None
        assert not actions[0]['corrective'] and actions[0]['occurrences']==1
        leader=oauth_login(client,monkeypatch,'lider@shopee.com')
        planned=client.patch('/api/actions/'+str(actions[0]['id']),json={'status':'Em andamento','corrective':'Corrigir direcionamento','due_date':main.local_today().isoformat()},headers=leader)
        assert planned.status_code==200,planned.text
        no_photo=client.patch('/api/actions/'+str(actions[0]['id']),json={'status':'Concluída'},headers=leader)
        assert no_photo.status_code==422
        img=Image.new('RGB',(120,80),color='orange');buf=io.BytesIO();img.save(buf,format='PNG')
        uploaded=client.post('/api/upload',files={'file':('evidencia.png',buf.getvalue(),'image/png')},headers=leader)
        assert uploaded.status_code==201,uploaded.text
        image_path=uploaded.json()['path'];assert Path(os.environ['UPLOAD_DIR'],image_path).exists()
        done=client.patch('/api/actions/'+str(actions[0]['id']),json={'status':'Concluída','completion_evidence':image_path},headers=leader)
        assert done.status_code==200,done.text
        rank=client.get('/api/ranking?period=2026-12').json()
        assert len(rank)==1 and rank[0]['average']==0 and rank[0]['zeroed']==1
        assert AREAS['Outbound']['key']==7 and AREAS['Processamento']['key']==10
        good_answers=[{'number':i,'score':4,'status':'OK','note':'Conforme','evidence':None} for i in range(1,11)]
        auditor=oauth_login(client,monkeypatch,'auditor@shopee.com')
        good=post(client,'/api/audits',{**doc,'team_id':outbound['id'],'answers':good_answers},auditor)['audit']
        assert good['key_question']==7 and good['final_score']==100 and not good['zeroed']
        second_rank=client.get('/api/ranking?period=2026-12').json()
        assert second_rank[0]['team']=='Stage Out' and second_rank[0]['average']==100
        assert second_rank[1]['team']=='Line Haul' and second_rank[1]['average']==0


def test_csrf_and_team_validation(monkeypatch):
    with TestClient(main.app,base_url='https://testserver') as client:
        headers=oauth_login(client,monkeypatch,'ursula.fragata@shopee.com')
        row={'name':'First Mile','macro_area':'Inbound','shift':'T2'}
        assert client.post('/api/teams',json=row).status_code==403
        post(client,'/api/teams',row,headers)
        assert client.post('/api/teams',json=row,headers=headers).status_code==409


def test_external_google_registration(monkeypatch):
    # The existing Railway value remains compatible, without widening to Gmail.
    monkeypatch.setenv('GOOGLE_ALLOWED_DOMAIN','shopee.com')
    assert main.is_allowed_google_email('user@shopee.com')
    assert main.is_allowed_google_email('user@shopeemobile-external.com')
    assert not main.is_allowed_google_email('user@shopee.com.example.org')
    assert not main.is_allowed_google_email('user@gmail.com')
    monkeypatch.setenv('GOOGLE_ALLOWED_DOMAIN','shopee.com,shopeemobile-external.com')
    with TestClient(main.app,base_url='https://testserver') as client:
        email='external-registration-test@shopeemobile-external.com'
        monkeypatch.setattr(main,'fetch_google_claims',lambda code:{
            'email':email,'email_verified':True,'name':'External Test'})
        start=client.get('/auth/google/start',follow_redirects=False)
        state=parse_qs(urlparse(start.headers['location']).query)['state'][0]
        callback=client.get('/auth/google/callback',params={'code':'mock','state':state},follow_redirects=False)
        assert callback.status_code==302,callback.text
        assert callback.headers['location']=='/?cadastro=1'
        session=client.get('/api/registration/session').json()
        assert session['pending_login'] and session['email']==email
        result=post(client,'/api/registration',{'name':'External Test','requested_role':'supervisor','area':'First Mile','shift':'T4','manager':'Gestor Teste'},{'X-CSRF-Token':session['csrf']})
        assert result['status']=='pendente'
        assert result['requested_role']=='supervisor'
        assert client.get('/api/me').status_code==401


def test_hierarchical_approval(monkeypatch):
    from app.models import User, Team, Registration, SessionLocal
    with TestClient(main.app,base_url='https://testserver') as client:
        with SessionLocal() as db:
            a=db.query(Team).filter_by(name='Esteira A',shift='T1').one()
            b=db.query(Team).filter_by(name='Esteira B',shift='T1').one()
            c=db.query(Team).filter_by(name='Esteira A',shift='T2').one()
            for role,t in [('supervisor',a),('lider',a),('prefeito',a)]:
                db.add(User(name='Teste '+role,email='hier-'+role+'@shopee.com',password_hash='google_oauth_only',role=role,macro_area=t.macro_area,team_id=t.id,active=True))
            rows=[]
            for k,role,t in [('s','supervisor',a),('l','lider',b),('p','prefeito',a),('o','prefeito',c),('q','prefeito',b)]:
                r=Registration(email='hier-request-'+k+'@shopee.com',name='Teste '+k,macro_area=t.name,shift=t.shift,manager='Teste gestor',requested_role=role,status='pendente')
                db.add(r);rows.append(r)
            db.commit()
            ids={k:r.id for k,r in zip(['s','l','p','o','q'],rows)}
            team_a,team_b,team_c=a.id,b.id,c.id
        def approve(k,role,team,headers):
            return client.post('/api/registrations/'+str(ids[k])+'/approve',json={'role':role,'team_id':team},headers=headers)
        def visible():
            return {r['id'] for r in client.get('/api/registrations').json() if r['status']=='pendente'}
        h=oauth_login(client,monkeypatch,'hier-supervisor@shopee.com')
        assert ids['l'] in visible() and ids['p'] in visible() and ids['s'] not in visible() and ids['o'] not in visible()
        assert approve('s','supervisor',team_a,h).status_code==403
        assert approve('o','prefeito',team_c,h).status_code==403
        assert approve('l','lider',team_b,h).status_code==200
        h=oauth_login(client,monkeypatch,'hier-lider@shopee.com')
        assert ids['p'] in visible() and ids['q'] not in visible()
        assert approve('q','prefeito',team_b,h).status_code==403
        assert approve('p','lider',team_a,h).status_code==403
        assert approve('p','prefeito',team_a,h).status_code==200
        h=oauth_login(client,monkeypatch,'hier-prefeito@shopee.com')
        assert client.get('/api/registrations').status_code==403
        assert approve('q','prefeito',team_b,h).status_code==403
        h=oauth_login(client,monkeypatch,'amom.ferreira@shopee.com')
        assert approve('s','supervisor',team_a,h).status_code==200
        assert approve('o','prefeito',team_c,h).status_code==200
