"""Optional Google Sheets mirror. PostgreSQL is the source of truth.
Works with the user's EXISTING Google Sheets document, using the service account
explicitly shared as Editor. Never auto-converts or modifies sheet structure.
"""
import json
import os
from datetime import datetime, date
from urllib.parse import quote
import httpx
from sqlalchemy.orm import Session
from .models import Audit, Action, RankingSync, Team, utcnow, plan_due, action_display_status
from .ranking import rankings, is_week

SPREADSHEET_ID = os.getenv('GOOGLE_SPREADSHEET_ID', '1MNQjqSDrCFxvznAVWt2whnlDIUEfUO63oRM1LGpRnwQ')
SCOPES = ['https://www.googleapis.com/auth/spreadsheets']


def is_configured():
    return bool(os.getenv('GOOGLE_SERVICE_ACCOUNT_JSON', '').strip() and SPREADSHEET_ID)


def credentials():
    from google.oauth2 import service_account
    from google.auth.transport.requests import Request
    info = json.loads(os.environ['GOOGLE_SERVICE_ACCOUNT_JSON'])
    if info.get('type') != 'service_account':
        raise ValueError('GOOGLE_SERVICE_ACCOUNT_JSON precisa ser credencial de uma conta de serviço')
    creds = service_account.Credentials.from_service_account_info(info, scopes=SCOPES)
    creds.refresh(Request())
    return creds.token


def api(method, endpoint, *, payload=None, params=None, token=None):
    headers = {'Authorization': f'Bearer {token or credentials()}'}
    with httpx.Client(timeout=12) as client:
        result = client.request(method, f'https://sheets.googleapis.com/v4/spreadsheets/{SPREADSHEET_ID}/{endpoint}',
                                headers=headers, json=payload, params=params)
        if result.status_code >= 400:
            raise RuntimeError(f'Google Sheets HTTP {result.status_code}: {result.text[:350]}')
        return result.json()


def sheet_values(tab, cell_range, token):
    a1 = quote(f"'{tab}'!{cell_range}", safe='')
    return api('GET',f'values/{a1}',token=token).get('values',[])


def write_row(tab, row_index, values, token):
    end = chr(64 + len(values))  # supported tables <= 26 columns
    a1 = quote(f"'{tab}'!A{row_index}:{end}{row_index}", safe='')
    api('PUT',f'values/{a1}',token=token,
        params={'valueInputOption':'RAW'},payload={'majorDimension':'ROWS','values':[values]})


def first_empty_in_a(tab, token):
    values = sheet_values(tab,'A2:A10000',token)
    for i,cell in enumerate(values,2):
        if not cell or not str(cell[0]).strip(): return i
    return len(values)+2


def locate_exact(tab, col_range, matching, token):
    vals = sheet_values(tab,col_range,token)
    for i,cell in enumerate(vals,2):
        if cell and str(cell[0]).strip() == matching: return i
    return None


def audit_row(db: Session, audit: Audit, token):
    tab='Controle de Auditorias'
    team=audit.team
    link_base=os.getenv('APP_PUBLIC_URL','').rstrip('/')
    link=f'{link_base}/?audit={audit.id}' if link_base else f'AUDIT-{audit.id}'
    # Search for unique audit link to avoid duplicates after retry/crash.
    target=audit.sheet_row or locate_exact(tab,'L2:L10000',link,token)
    if target is None: target=first_empty_in_a(tab,token)
    related = db.query(Action).filter(Action.audit_id == audit.id).order_by(Action.id).all()
    action = next((a for a in related if a.status!='Concluída'),related[0] if related else None)
    date_text=audit.audit_date.isoformat()
    values=[date_text,f'W{audit.program_week}',audit.macro_area,f'{team.name} / {team.shift}',audit.auditor.name,
            audit.key_question,'OK' if audit.key_ok else 'Não OK',audit.raw_score,
            float(audit.converted_score),float(audit.final_score),'Sim' if audit.zeroed else 'Não',link,
            'Sim' if related else 'Não',(team.leader_name or action.owner) if action else '',plan_due(action).isoformat() if action and plan_due(action) else '',
            action_display_status(action) if action else '']
    write_row(tab,target,values,token)
    audit.sheet_row=target
    audit.sync_status='sincronizado';audit.sync_error=None


def action_row(action: Action, token):
    tab='Planos de Ação'
    target=action.sheet_row or locate_exact(tab,'A2:A10000',str(action.id),token)
    if target is None: target=first_empty_in_a(tab,token)
    values=[action.id,action.registered_at.isoformat(),action.team.macro_area,
            f'{action.team.name} / {action.team.shift}',action.deviation,action.senso,action.number,
            'Sim' if action.critical else 'Não',action.corrective,action.prevention,action.team.leader_name or action.owner,
            plan_due(action).isoformat() if plan_due(action) else '',action_display_status(action),
            action.completed_at.isoformat() if action.completed_at else '',
            action.completion_evidence or '', 'Sim' if action.recurrent else 'Não']
    write_row(tab,target,values,token)
    action.sheet_row=target
    action.sync_status='sincronizado';action.sync_error=None


def sync_records(db:Session, audits=None, actions=None):
    """Best effort, never rolls back operation when Sheets is unavailable."""
    if not is_configured(): return {'configured':False,'message':'Conta de serviço não configurada; dados salvos no banco.'}
    outcome={'configured':True,'audits_ok':0,'actions_ok':0,'errors':[]}
    try: token=credentials()
    except Exception as exc:
        return {'configured':True,'errors':[str(exc)[:500]]}
    for record in (audits if audits is not None else db.query(Audit).filter(Audit.sync_status!='sincronizado').all()):
        try:
            audit_row(db,record,token); db.commit(); outcome['audits_ok']+=1
        except Exception as exc:
            db.rollback(); record=db.get(Audit,record.id)
            record.sync_status='erro';record.sync_error=str(exc)[:500];db.commit();outcome['errors'].append(f'Auditoria {record.id}: {str(exc)[:160]}')
    for record in (actions if actions is not None else db.query(Action).filter(Action.sync_status!='sincronizado').all()):
        try:
            action_row(record,token);db.commit();outcome['actions_ok']+=1
        except Exception as exc:
            db.rollback();record=db.get(Action,record.id)
            record.sync_status='erro';record.sync_error=str(exc)[:500];db.commit();outcome['errors'].append(f'Ação {record.id}: {str(exc)[:160]}')
    return outcome


def sync_ranking(db:Session,period):
    if not is_configured(): return {'configured':False,'message':'Conta de serviço não configurada.'}
    token=credentials();tab='Ranking';count=0
    # RankingSync.period is VARCHAR(7); compact weekly key preserves old monthly records.
    storage_period=period.replace('-W','W') if is_week(period) else period
    for row in rankings(db,period):
        sync = db.query(RankingSync).filter_by(period=storage_period,team_id=row['team_id']).first()
        if not sync:
            sync=RankingSync(period=storage_period,team_id=row['team_id']);db.add(sync);db.flush()
        target=sync.sheet_row
        if target is None:
            # Search composite identity without rewriting unrelated periods.
            existing=sheet_values(tab,'A2:C10000',token)
            for i,cols in enumerate(existing,2):
                if len(cols)>=3 and cols[0]==period and cols[1]==row['macro_area'] and cols[2]==f"{row['team']} / {row['shift']}":
                    target=i;break
        if target is None: target=first_empty_in_a(tab,token)
        values=[period,row['macro_area'],f"{row['team']} / {row['shift']}",row['average'],
                row['previous_average'] if row['previous_average'] is not None else '',
                row['evolution'] if row['evolution'] is not None else '',row['zeroed'],
                row['on_time'] if row['on_time'] is not None else '',
                'Sim' if row['critical_pending'] else 'Não',
                '' if row['eligible_monthly'] is None else 'Sim' if row['eligible_monthly'] else 'Não',
                '' if row['eligible_quarterly'] is None else 'Sim' if row['eligible_quarterly'] else 'Não',row['position']]
        write_row(tab,target,values,token)
        sync.sheet_row=target;sync.synced_at=utcnow();db.commit();count+=1
    return {'configured':True,'rankings_ok':count}
