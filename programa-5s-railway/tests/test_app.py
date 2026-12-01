"""Execução local: pytest -q (usa SQLite temporário; sem acessar Google Sheets)."""
import io
import os
import sys
import tempfile
from pathlib import Path

# Environment must exist before importing app.main, since its engine is initialized on import.
TEST_DIR=Path(tempfile.mkdtemp(prefix='programa5s-test-'))
os.environ['DATABASE_URL']='sqlite:///'+str(TEST_DIR/'test.db')
os.environ['SESSION_SECRET']='teste-uma-chave-longa-e-aleatoria-com-64-caracteres-00000000'
os.environ['BOOTSTRAP_EMAIL']='admin@test.local'
os.environ['BOOTSTRAP_PASSWORD']='senha-super-segura-2026'
os.environ['UPLOAD_DIR']=str(TEST_DIR/'uploads')
os.environ['COOKIE_SECURE']='false'
os.environ.pop('GOOGLE_SERVICE_ACCOUNT_JSON',None)

from fastapi.testclient import TestClient
from PIL import Image
from app.main import app
from app.checklists import AREAS


def login(client,email='admin@test.local',password='senha-super-segura-2026'):
    r=client.post('/api/login',json={'email':email,'password':password})
    assert r.status_code==200,r.text
    return {'X-CSRF-Token':r.json()['csrf']}

def post(client,path,data,headers):
    r=client.post(path,json=data,headers=headers)
    assert r.status_code in (200,201),r.text
    return r.json()


def test_critical_rule_cross_audit_and_action_flow():
    with TestClient(app) as client:
        headers=login(client)
        assert client.get('/health').json()['status']=='ok'
        inbound=post(client,'/api/teams',{'name':'Line Haul','macro_area':'Inbound','shift':'T1','leader_name':'Líder A'},headers)
        processing=post(client,'/api/teams',{'name':'Esteira A','macro_area':'Processamento','shift':'T2','leader_name':'Líder B'},headers)
        outbound=post(client,'/api/teams',{'name':'Stage Out','macro_area':'Outbound','shift':'T3','leader_name':'Líder C'},headers)
        post(client,'/api/users',{'name':'Auditor Processamento','email':'auditor@test.local','password':'senha-auditor-123',
                                  'role':'auditor','macro_area':'Processamento'},headers)
        post(client,'/api/users',{'name':'Lider Inbound','email':'lider@test.local','password':'senha-lider-1234',
                                  'role':'lider','macro_area':'Inbound'},headers)
        client.post('/api/logout',headers=headers)
        auditor=login(client,'auditor@test.local','senha-auditor-123')
        answers=[{'number':i,'score':4,'status':'OK','note':'','evidence':None} for i in range(1,11)]
        answers[3]={'number':4,'score':4,'status':'Não OK','note':'Direcionamento incorreto ao grid','evidence':None,
                    'plan':{'senso':'Padronização','critical':True,'deviation':'Volume encaminhado para grid incorreto',
                            'corrective':'Corrigir direcionamento conforme PDA','prevention':'Reforçar orientação',
                            'owner':'Lider Inbound','due_date':'2026-12-04','recurrent':False}}
        doc={'team_id':inbound['id'],'audit_date':'2026-12-01','program_week':5,'audit_type':'oficial','answers':answers}
        own={**doc,'team_id':processing['id']}
        forbidden=client.post('/api/audits',json=own,headers=auditor)
        assert forbidden.status_code==403
        missing_action={**doc,'answers':[dict(x) for x in answers]}
        missing_action['answers'][3].pop('plan',None)
        invalid=client.post('/api/audits',json=missing_action,headers=auditor)
        assert invalid.status_code==422  # every Não OK must have correction owner and deadline
        a=post(client,'/api/audits',doc,auditor)['audit']
        assert a['raw_score']==40 and a['converted_score']==100
        assert a['key_question']==4 and a['zeroed'] and a['final_score']==0
        assert a['sync_status']=='pendente'  # Google credentials aren't configured
        action_list=client.get('/api/actions').json()
        assert len(action_list)==1 and action_list[0]['critical']
        # Completed action requires photo evidence, even from an authorized leader.
        leader=login(client,'lider@test.local','senha-lider-1234')
        no_photo=client.patch('/api/actions/'+str(action_list[0]['id']),
                              json={'status':'Concluída'},headers=leader)
        assert no_photo.status_code==422
        img=Image.new('RGB',(120,80),color='orange');buf=io.BytesIO();img.save(buf,format='PNG')
        uploaded=client.post('/api/upload',files={'file':('evidencia.png',buf.getvalue(),'image/png')},headers=leader)
        assert uploaded.status_code==201,uploaded.text
        path=uploaded.json()['path'];assert Path(os.environ['UPLOAD_DIR'],path).exists()
        done=client.patch('/api/actions/'+str(action_list[0]['id']),
                          json={'status':'Concluída','completion_evidence':path},headers=leader)
        assert done.status_code==200,done.text
        # Ranking uses official final score including zero; no bonus for original raw points.
        rank=client.get('/api/ranking?period=2026-12').json()
        assert len(rank)==1 and rank[0]['average']==0 and rank[0]['zeroed']==1
        # Inbound auditor may evaluate Outbound, but not Inbound; key question differs.
        assert AREAS['Outbound']['key']==7
        assert len(AREAS['Processamento']['questions'])==10
        assert AREAS['Processamento']['key']==10
        # Approved key question preserves normal score; official notes enter the ranking.
        good_answers=[{'number':i,'score':4,'status':'OK','note':'Conforme','evidence':None} for i in range(1,11)]
        auditor=login(client,'auditor@test.local','senha-auditor-123')
        good=post(client,'/api/audits',{**doc,'team_id':outbound['id'],'answers':good_answers},auditor)['audit']
        assert good['key_question']==7 and good['final_score']==100 and not good['zeroed']
        second_rank=client.get('/api/ranking?period=2026-12').json()
        assert second_rank[0]['team']=='Stage Out' and second_rank[0]['average']==100
        assert second_rank[1]['team']=='Line Haul' and second_rank[1]['average']==0


def test_input_validation():
    with TestClient(app) as client:
        h=login(client)
        # Missing CSRF must be rejected.
        r=client.post('/api/teams',json={'name':'Teste','macro_area':'Inbound','shift':'T1'})
        assert r.status_code==403
        # Duplicate teams rejected.
        row={'name':'First Mile','macro_area':'Inbound','shift':'T2'}
        post(client,'/api/teams',row,h)
        dup=client.post('/api/teams',json=row,headers=h)
        assert dup.status_code==409
