from datetime import datetime, timezone, date
from zoneinfo import ZoneInfo
from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Integer, LargeBinary, Numeric, String, Text, create_engine, UniqueConstraint
from sqlalchemy.orm import declarative_base, relationship, sessionmaker
from sqlalchemy.pool import StaticPool
import os

Base = declarative_base()


def utcnow():
    return datetime.now(timezone.utc)

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    name = Column(String(140), nullable=False)
    email = Column(String(180), unique=True, nullable=False, index=True)
    password_hash = Column(String(260), nullable=False)
    role = Column(String(20), nullable=False, default="auditor")
    macro_area = Column(String(40), nullable=True)
    team_id = Column(Integer, ForeignKey("teams.id"), nullable=True)
    active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)

class Team(Base):
    __tablename__ = "teams"
    id = Column(Integer, primary_key=True)
    name = Column(String(110), nullable=False)
    macro_area = Column(String(40), nullable=False)
    shift = Column(String(12), nullable=False)
    leader_name = Column(String(140), nullable=False, default="")
    prefeito_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    active = Column(Boolean, nullable=False, default=True)
    __table_args__ = (UniqueConstraint("name", "macro_area", "shift", name="uq_team_area_shift"),)

class Audit(Base):
    __tablename__ = "audits"
    id = Column(Integer, primary_key=True)
    audit_date = Column(Date, nullable=False)
    program_week = Column(Integer, nullable=False)
    audit_type = Column(String(20), nullable=False)
    macro_area = Column(String(40), nullable=False)
    team_id = Column(Integer, ForeignKey("teams.id"), nullable=False)
    auditor_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    key_question = Column(Integer, nullable=False)
    key_ok = Column(Boolean, nullable=False)
    raw_score = Column(Integer, nullable=False)
    converted_score = Column(Numeric(6,2), nullable=False)
    final_score = Column(Numeric(6,2), nullable=False)
    zeroed = Column(Boolean, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    sync_status = Column(String(20), nullable=False, default="pendente")
    sync_error = Column(Text, nullable=True)
    sheet_row = Column(Integer, nullable=True)
    team = relationship("Team", foreign_keys=[team_id])
    auditor = relationship("User", foreign_keys=[auditor_id])
    answers = relationship("Answer", back_populates="audit", cascade="all,delete-orphan", order_by="Answer.number")

class Answer(Base):
    __tablename__ = "answers"
    id = Column(Integer, primary_key=True)
    audit_id = Column(Integer, ForeignKey("audits.id", ondelete="CASCADE"), nullable=False)
    number = Column(Integer, nullable=False)
    text = Column(Text, nullable=False)  # snapshot of criterion at time of audit
    score = Column(Integer, nullable=False)
    status = Column(String(10), nullable=False)
    note = Column(Text, nullable=False, default="")
    evidence = Column(String(220), nullable=True)
    audit = relationship("Audit", back_populates="answers")
    __table_args__ = (UniqueConstraint("audit_id", "number", name="uq_answer_per_audit"),)

class Action(Base):
    __tablename__ = "actions"
    id = Column(Integer, primary_key=True)
    audit_id = Column(Integer, ForeignKey("audits.id"), nullable=False)
    number = Column(Integer, nullable=False)
    team_id = Column(Integer, ForeignKey("teams.id"), nullable=False)
    registered_at = Column(Date, nullable=False)
    deviation = Column(Text, nullable=False)
    senso = Column(String(35), nullable=False)
    critical = Column(Boolean, nullable=False, default=False)
    corrective = Column(Text, nullable=False)
    prevention = Column(Text, nullable=False, default="")
    owner = Column(String(140), nullable=False)
    due_date = Column(Date, nullable=False)
    status = Column(String(30), nullable=False, default="Pendente")
    completed_at = Column(Date, nullable=True)
    completion_evidence = Column(String(220), nullable=True)
    recurrent = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    sync_status = Column(String(20), nullable=False, default="pendente")
    sync_error = Column(Text, nullable=True)
    sheet_row = Column(Integer, nullable=True)
    team = relationship("Team")
    audit = relationship("Audit")

# For idempotent monthly ranking writes.
class RankingSync(Base):
    __tablename__ = "ranking_sync"
    id = Column(Integer, primary_key=True)
    period = Column(String(7), nullable=False)
    team_id = Column(Integer, ForeignKey("teams.id"), nullable=False)
    sheet_row = Column(Integer, nullable=True)
    synced_at = Column(DateTime(timezone=True), nullable=True)
    __table_args__ = (UniqueConstraint("period", "team_id", name="uq_ranking_period_team"),)


def make_engine():
    if os.getenv("RAILWAY_ENVIRONMENT") and not os.getenv("DATABASE_URL"):
        raise RuntimeError("Defina DATABASE_URL para o PostgreSQL do Railway. Não use SQLite efêmero em produção.")
    uri = os.getenv("DATABASE_URL", "sqlite:///./5s-dev.db")
    if uri.startswith("postgres://"):
        uri = "postgresql://" + uri[len("postgres://"):]
    opts = {"pool_pre_ping":True}
    if uri.startswith("sqlite"):
        opts["connect_args"] = {"check_same_thread":False}
        if ":memory:" in uri:
            opts["poolclass"] = StaticPool
    return create_engine(uri, **opts)

engine = make_engine()
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)


class Registration(Base):
    __tablename__ = "registrations_5s"
    id = Column(Integer, primary_key=True)
    email = Column(String(180), nullable=False, unique=True, index=True)
    name = Column(String(140), nullable=False)
    macro_area = Column(String(40), nullable=False)
    shift = Column(String(12), nullable=False)
    manager = Column(String(140), nullable=False)
    requested_role = Column(String(20), nullable=True)
    status = Column(String(20), nullable=False, default="pendente")
    created_at = Column(DateTime(timezone=True), default=utcnow)


# Existing databases have a NOT NULL due_date. Pending plans use a sentinel
# internally; it is never exposed to the interface, Sheets or ranking.
NO_PLAN_DUE = date(9999, 12, 31)

def plan_due(a):
    return None if a.due_date == NO_PLAN_DUE else a.due_date

def action_display_status(a, today=None):
    today = today or datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    due = plan_due(a)
    if a.status == 'Concluída':
        return 'Concluída com atraso' if due and a.completed_at and a.completed_at > due else 'Concluída no prazo'
    if not due or not a.corrective.strip():
        return 'Plano de ação pendente'
    return 'Atrasada' if due < today else 'Em andamento'


class ProgramPortrait(Base):
    """Small portraits in the authenticated app, never in public static assets."""
    __tablename__ = "program_portraits"
    person = Column(String(20), primary_key=True)
    content = Column(LargeBinary, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
