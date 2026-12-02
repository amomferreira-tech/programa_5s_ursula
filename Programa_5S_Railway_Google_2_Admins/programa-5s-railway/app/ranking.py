from collections import defaultdict
from datetime import date, datetime
from zoneinfo import ZoneInfo
from sqlalchemy.orm import Session
from .models import Audit, Action, Team

RANKED_TYPES = {"oficial", "cruzada"}

def previous_period(period):
    y, m = (int(v) for v in period.split("-"))
    return f"{y-1}-12" if m == 1 else f"{y}-{m-1:02d}"

def month_range(period):
    y, m = (int(v) for v in period.split("-"))
    start = date(y, m, 1)
    stop = date(y+1,1,1) if m==12 else date(y,m+1,1)
    return start, stop

def rankings(db: Session, period: str):
    start, stop = month_range(period)
    teams = db.query(Team).filter(Team.active.is_(True)).all()
    audits = db.query(Audit).filter(Audit.audit_date < stop).all()
    actions = db.query(Action).all()
    rows=[]
    previous = previous_period(period)
    prev_start, prev_stop = month_range(previous)
    for team in teams:
        present = [a for a in audits if a.team_id == team.id and start <= a.audit_date < stop and a.audit_type in RANKED_TYPES]
        if not present: continue
        avg = round(sum(float(a.final_score) for a in present) / len(present), 2)
        older = [a for a in audits if a.team_id==team.id and prev_start <= a.audit_date < prev_stop and a.audit_type in RANKED_TYPES]
        reference = [a for a in audits if a.team_id==team.id and a.audit_date < start and a.audit_type=="diagnostico"]
        if older:
            baseline = round(sum(float(a.final_score) for a in older) / len(older),2)
        elif reference:
            # last available diagnostic baseline
            baseline = float(max(reference,key=lambda a:(a.audit_date,a.id)).final_score)
        else: baseline = None
        all_actions = [a for a in actions if a.team_id == team.id]
        due = [a for a in all_actions if a.due_date and start <= a.due_date < stop]
        timely = sum(1 for a in due if a.completed_at and a.completed_at <= a.due_date)
        on_time = round(100*timely/len(due),2) if due else None
        critical_pending = any(a.critical and a.status != "Concluída" for a in all_actions)
        months = [period, previous, previous_period(previous)]
        month_avgs=[]
        for p in months:
            s,e=month_range(p)
            matches=[a for a in audits if a.team_id==team.id and s <= a.audit_date < e and a.audit_type in RANKED_TYPES]
            if matches: month_avgs.append(sum(float(a.final_score) for a in matches)/len(matches))
        # Only a closed calendar quarter (Mar/Jun/Sep/Dec) is eligible for quarterly award.
        quarterly = start.month % 3 == 0 and datetime.now(ZoneInfo("America/Sao_Paulo")).date() >= stop and len(month_avgs)==3 and sum(month_avgs)/3 >=90 and not critical_pending
        rows.append({
            "team_id":team.id, "team":team.name, "shift":team.shift, "macro_area":team.macro_area,
            "period":period, "average":avg, "previous_average":baseline,
            "evolution":round(avg-baseline,2) if baseline is not None else None,
            "zeroed":sum(a.zeroed for a in present), "audits":len(present),
            "on_time":on_time, "critical_pending":critical_pending,
            "eligible_monthly":avg>=80,  # criteria for maior evolução; monthly champion is by highest average
            "eligible_quarterly":quarterly,
        })
    rows.sort(key=lambda x: (-x['average'], x['zeroed'], -(x['on_time'] if x['on_time'] is not None else -1), x['team'].casefold()))
    for i,row in enumerate(rows,1): row['position']=i
    return rows
