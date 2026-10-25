"""Persistent evidence and provenance schema. Tested with SQLite; PostgreSQL via DATABASE_URL."""
import os
import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, LargeBinary, String, Text, create_engine, event
from .security_v3 import EncryptedEvidence
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def now():
    return datetime.now(timezone.utc)


def uid():
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class Entity(Base):
    __tablename__ = "entities"
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)  # organisation, person, authority, other
    lei: Mapped[str | None] = mapped_column(String(20), unique=True, nullable=True)
    country: Mapped[str | None] = mapped_column(String(3))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Source(Base):
    __tablename__ = "sources"
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=uid)
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    external_id: Mapped[str] = mapped_column(String(150), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    media_type: Mapped[str] = mapped_column(String(100), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[bytes] = mapped_column(EncryptedEvidence, nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    source_status: Mapped[str] = mapped_column(String(32), default="retrieved")
    # retrieved != verified assertions; hashes attest local bytes, not original truth.
    __table_args__ = (Index("source_provider_external", "provider", "external_id"),)


class Edge(Base):
    __tablename__ = "edges"
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=uid)
    from_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), nullable=False)
    to_id: Mapped[str] = mapped_column(ForeignKey("entities.id"), nullable=False)
    relation: Mapped[str] = mapped_column(String(80), nullable=False)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id"), nullable=False)
    # "reported" describes source claim; "reviewed" requires human verification.
    state: Mapped[str] = mapped_column(String(20), default="reported")
    valid_from: Mapped[str | None] = mapped_column(String(30))
    valid_to: Mapped[str | None] = mapped_column(String(30))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (Index("edges_from_to", "from_id", "to_id"),)


class Claim(Base):
    __tablename__ = "claims"
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=uid)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    subject_id: Mapped[str | None] = mapped_column(ForeignKey("entities.id"))
    state: Mapped[str] = mapped_column(String(30), default="under_review")
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ClaimSource(Base):
    __tablename__ = "claim_sources"
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=uid)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), nullable=False)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id"), nullable=False)
    stance: Mapped[str] = mapped_column(String(20), nullable=False)  # supports / contradicts / context
    locator: Mapped[str | None] = mapped_column(String(200))
    excerpt: Mapped[str | None] = mapped_column(Text)


class Audit(Base):
    __tablename__ = "audit"
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    time: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    actor: Mapped[str] = mapped_column(String(100), nullable=False)
    body_json: Mapped[str] = mapped_column(Text, nullable=False)
    previous_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    entry_hash: Mapped[str] = mapped_column(String(64), nullable=False)


class Run(Base):
    __tablename__ = "ingestion_runs"
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=uid)
    provider: Mapped[str] = mapped_column(String(50))
    query: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24))
    result_count: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


def make_engine(url: str | None = None):
    url = url or os.getenv("DATABASE_URL", "sqlite:///./evidence_x.db")
    eng = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30} if url.startswith("sqlite:") else {}, pool_pre_ping=True)
    if url.startswith("sqlite:"):
        @event.listens_for(eng, "connect")
        def configure(dbapi_conn, _):
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=30000")
            cursor.close()
    return eng


engine = make_engine()
Session = sessionmaker(bind=engine, expire_on_commit=False)


def init_db(eng=None):
    target = eng or engine
    if target.dialect.name == "postgresql":
        # PostgreSQL deployments use `alembic upgrade head`, never implicit DDL.
        from sqlalchemy import inspect
        tables = inspect(target).get_table_names()
        if "alembic_version" not in tables:
            raise RuntimeError("PostgreSQL schema is not migrated: run alembic upgrade head")
        return
    Base.metadata.create_all(bind=target)

# v0.2: additive schema. Existing deployments keep previous records; do not remove/rename tables.
from sqlalchemy import Numeric, UniqueConstraint


class RegistryIdentifier(Base):
    __tablename__ = 'registry_identifiers'
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=uid)
    entity_id: Mapped[str] = mapped_column(ForeignKey('entities.id'), nullable=False)
    namespace: Mapped[str] = mapped_column(String(32), nullable=False)
    value: Mapped[str] = mapped_column(String(100), nullable=False)
    country: Mapped[str] = mapped_column(String(3), nullable=False)
    source_id: Mapped[str] = mapped_column(ForeignKey('sources.id'), nullable=False)
    __table_args__ = (UniqueConstraint('namespace', 'value', 'country', name='unique_registry_identity'),)


class MatchReview(Base):
    __tablename__ = 'match_reviews'
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=uid)
    left_id: Mapped[str] = mapped_column(ForeignKey('entities.id'), nullable=False)
    right_id: Mapped[str] = mapped_column(ForeignKey('entities.id'), nullable=False)
    signals_json: Mapped[str] = mapped_column(Text, nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)  # discovery score, not proof/probability
    state: Mapped[str] = mapped_column(String(24), default='pending')
    source_id: Mapped[str | None] = mapped_column(ForeignKey('sources.id'))
    reviewer_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class FinancialRecord(Base):
    __tablename__ = 'financial_records'
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=uid)
    from_id: Mapped[str] = mapped_column(ForeignKey('entities.id'), nullable=False)
    to_id: Mapped[str] = mapped_column(ForeignKey('entities.id'), nullable=False)
    amount: Mapped[object] = mapped_column(Numeric(20, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    instrument: Mapped[str] = mapped_column(String(32), nullable=False)
    # award, allocation, contract value, declared interest and transfer must never be conflated
    source_id: Mapped[str] = mapped_column(ForeignKey('sources.id'), nullable=False)
    source_locator: Mapped[str] = mapped_column(String(250), nullable=False)
    reference: Mapped[str] = mapped_column(String(150), nullable=False)
    effective_date: Mapped[str | None] = mapped_column(String(10))
    review_state: Mapped[str] = mapped_column(String(24), default='reported')
    __table_args__ = (UniqueConstraint('source_id','reference','instrument','from_id','to_id',name='unique_financial_record'),)
