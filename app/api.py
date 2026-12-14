"""Evidence-X API v0.1: local authenticated investigations, source capture, graph/dossier."""
import hashlib
import os
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .connectors import UpstreamError, gleif_candidates, gleif_import, import_csv, official_document, ted_search
from .db import Claim, ClaimSource, Edge, Entity, Run, Session as DbSession, Source, engine, init_db
from .security_v3 import identify, require_minimum, production_check, CURRENT_ACTOR
from .evidence import add_edge, append_audit, dossier, find_paths, verify_audit


@asynccontextmanager
async def lifespan(app):
    if not os.getenv("EVIDENCE_X_API_KEY") or len(os.environ["EVIDENCE_X_API_KEY"]) < 24:
        raise RuntimeError("Set EVIDENCE_X_API_KEY to a random secret of at least 24 characters")
    production_check(os.getenv("DATABASE_URL", "sqlite:///./evidence_x.db"))
    init_db()
    yield


app = FastAPI(title="EVIDENCE-X", version="0.3.0", lifespan=lifespan,
              description="Source-grounded investigations, NOT a criminal guilt classifier")


def authenticated(x_evidence_key: str | None = Header(default=None)):
    person = identify(x_evidence_key)
    if person is None:
        raise HTTPException(401, "Valid X-Evidence-Key header required")
    return person.actor


def session(_actor: str = Depends(authenticated)):
    with DbSession() as db:
        yield db


class EntityIn(BaseModel):
    name: str = Field(min_length=2, max_length=500)
    kind: Literal["organisation", "person", "authority", "other"]
    country: str | None = Field(default=None, max_length=3)


class EdgeIn(BaseModel):
    from_id: str
    to_id: str
    relation: str = Field(min_length=3, max_length=80)
    source_id: str
    note: str | None = Field(default=None, max_length=2000)


class ClaimIn(BaseModel):
    text: str = Field(min_length=10, max_length=3000)
    subject_id: str | None = None
    note: str | None = None


class CitationIn(BaseModel):
    source_id: str
    stance: Literal["supports", "contradicts", "context"]
    locator: str | None = Field(default=None, max_length=200)
    excerpt: str | None = Field(default=None, max_length=1000)


class TedIn(BaseModel):
    query: str = Field(min_length=4, max_length=250)
    limit: int = Field(default=20, ge=1, le=50)


class DocIn(BaseModel):
    url: str
    external_id: str
    provider: Literal["eu_document", "court_document", "interest_declaration"] = "eu_document"


class CsvIn(BaseModel):
    provider: Literal["eu_fts", "cordis", "funding_tenders", "corporate_register", "other_official"]
    reference_url: str
    id_column: str




@app.get("/health/ready")
def readiness(_actor: str = Depends(authenticated)):
    """Authenticated readiness probe; distinguishes a live process from a migrated deployment."""
    from sqlalchemy import inspect
    from alembic.migration import MigrationContext
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    try:
        with engine.connect() as connection:
            inspector = inspect(connection)
            tables = set(inspector.get_table_names())
            migrated = "alembic_version" in tables
            current = MigrationContext.configure(connection).get_current_revision() if migrated else None
        expected = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
        migrated = bool(migrated and current == expected)
    except Exception:
        migrated = False
    encryption = bool(os.getenv("EVIDENCE_X_EVIDENCE_KEY"))
    database = engine.dialect.name
    ready = database == "postgresql" and migrated and encryption
    return JSONResponse(content={
        "service": "EVIDENCE-X",
        "database": database,
        "schema_migrated": migrated,
        "encryption_configured": encryption,
        "state": "ready_for_controlled_testing_not_public_production" if ready else "not_ready",
    }, status_code=200 if ready else 503)

@app.get("/health")
def health():
    return {"service": "EVIDENCE-X", "status": "ok", "build": "0.3.0", "external_data_verified": False}


@app.get("/", response_class=HTMLResponse)
def home():
    from pathlib import Path
    return Path(__file__).with_name("index.html").read_text(encoding="utf-8")


@app.get("/entities")
def entities(q: str | None = Query(default=None, max_length=150), db: Session = Depends(session)):
    stmt = select(Entity).order_by(Entity.name).limit(100)
    if q:
        stmt = select(Entity).where(Entity.name.ilike(f"%{q}%")).order_by(Entity.name).limit(100)
    return [{"id": e.id, "name": e.name, "kind": e.kind, "lei": e.lei, "country": e.country} for e in db.scalars(stmt)]


@app.post("/entities")
def entity_create(data: EntityIn, db: Session = Depends(session)):
    e = Entity(name=data.name, kind=data.kind, country=data.country)
    db.add(e)
    db.flush()
    append_audit(db, "create_manual_entity", {"entity_id": e.id, "name": e.name}, actor="local_researcher")
    db.commit()
    return {"id": e.id, "state": "unverified_manual_entry"}


@app.get("/sources")
def sources(limit: int = Query(default=100, ge=1, le=100), db: Session = Depends(session)):
    # Stable tie-breaking for sources captured in the same transaction. Select
    # metadata only: listing sources must not load/decrypt their evidence bytes.
    docs = db.execute(select(
        Source.id, Source.provider, Source.external_id, Source.source_url,
        Source.sha256, Source.source_status, Source.retrieved_at,
    ).order_by(Source.retrieved_at.desc(), Source.id).limit(limit)).all()
    return [{"id": d.id, "provider": d.provider, "external_id": d.external_id, "source_url": d.source_url,
             "sha256": d.sha256, "status": d.source_status, "retrieved_at": str(d.retrieved_at)} for d in docs]


@app.get("/sources/{source_id}/verify")
def source_verify(source_id: str, db: Session = Depends(session)):
    s = db.get(Source, source_id)
    if not s:
        raise HTTPException(404, "Unknown source")
    return {"source_id": s.id, "sha256": s.sha256, "current_sha256": hashlib.sha256(s.payload).hexdigest(),
            "integrity_ok": hashlib.sha256(s.payload).hexdigest() == s.sha256,
            "note": "Integrity is not independent proof that the underlying claims are accurate."}


@app.get("/gleif/search")
async def search_gleif(q: str = Query(min_length=2, max_length=150), _=Depends(authenticated)):
    try:
        return await gleif_candidates(q)
    except (UpstreamError, ValueError) as exc:
        raise HTTPException(502 if isinstance(exc, UpstreamError) else 422, str(exc))


@app.post("/ingest/gleif/{lei}")
async def ingest_lei(lei: str, db: Session = Depends(session)):
    try:
        result = await gleif_import(db, lei)
        db.commit()
        return result
    except (UpstreamError, ValueError) as exc:
        db.rollback()
        raise HTTPException(502 if isinstance(exc, UpstreamError) else 422, str(exc))


@app.post("/ingest/ted")
async def ingest_ted(input: TedIn, db: Session = Depends(session)):
    try:
        result = await ted_search(db, input.query, input.limit)
        db.commit()
        return result
    except (UpstreamError, ValueError) as exc:
        db.rollback()
        raise HTTPException(502 if isinstance(exc, UpstreamError) else 422, str(exc))


@app.post("/ingest/document")
async def ingest_document(input: DocIn, db: Session = Depends(session)):
    try:
        result = await official_document(db, input.url, input.external_id, input.provider)
        db.commit()
        return result
    except (UpstreamError, ValueError) as exc:
        db.rollback()
        raise HTTPException(502 if isinstance(exc, UpstreamError) else 422, str(exc))


@app.post("/ingest/csv")
async def ingest_csv(provider: str, reference_url: str, id_column: str, file: UploadFile = File(...), db: Session = Depends(session)):
    try:
        payload = await file.read(8_000_001)
        result = import_csv(db, payload, provider, reference_url, id_column)
        db.commit()
        return result
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc))


@app.post("/edges")
def create_edge(data: EdgeIn, db: Session = Depends(session)):
    try:
        result = add_edge(db, data.from_id, data.to_id, data.relation, data.source_id, note=data.note)
        db.commit()
        return {"id": result.id, "state": result.state, "warning": "Reported relation needs independent confirmation."}
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc))


@app.get("/graph")
def graph(db: Session = Depends(session)):
    ee = db.scalars(select(Entity).limit(500)).all()
    rr = db.scalars(select(Edge).limit(1000)).all()
    return {"nodes": [{"id": e.id, "name": e.name, "kind": e.kind} for e in ee],
            "edges": [{"id": e.id, "source": e.from_id, "target": e.to_id, "relation": e.relation,
                       "evidence": e.source_id, "state": e.state} for e in rr]}


@app.get("/paths")
def paths(a: str, b: str, max_depth: int = Query(4, ge=1, le=6), reviewed_only: bool = False, db: Session = Depends(session)):
    try:
        return {"paths": find_paths(db, a, b, max_depth, reviewed_only)}
    except ValueError as exc:
        raise HTTPException(404, str(exc))


@app.post("/claims")
def create_claim(data: ClaimIn, db: Session = Depends(session)):
    if data.subject_id and not db.get(Entity, data.subject_id):
        raise HTTPException(404, "Unknown subject")
    obj = Claim(text=data.text, subject_id=data.subject_id, note=data.note)
    db.add(obj)
    db.flush()
    append_audit(db, "create_claim", {"claim_id": obj.id}, actor="local_researcher")
    db.commit()
    return {"id": obj.id, "state": obj.state}


@app.post("/claims/{claim_id}/citations")
def cite_claim(claim_id: str, data: CitationIn, db: Session = Depends(session)):
    if not db.get(Claim, claim_id) or not db.get(Source, data.source_id):
        raise HTTPException(404, "Claim or source not found")
    if db.get(Source, data.source_id).source_status == "user_supplied_unverified" and data.stance == "supports":
        raise HTTPException(422, "Unverified uploaded files cannot be asserted as supporting evidence without independent validation")
    obj = ClaimSource(claim_id=claim_id, source_id=data.source_id, stance=data.stance,
                      locator=data.locator, excerpt=data.excerpt)
    db.add(obj)
    db.flush()
    append_audit(db, "attach_claim_source", {"claim_id": claim_id, "source_id": data.source_id, "stance": data.stance}, actor="local_researcher")
    db.commit()
    return {"id": obj.id, "claim_state": "under_review"}


@app.get("/dossiers/{entity_id}")
def get_dossier(entity_id: str, db: Session = Depends(session)):
    try:
        return dossier(db, entity_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc))


@app.get("/audit/verify")
def audit_check(db: Session = Depends(session)):
    return verify_audit(db)


# Additive official-source and forensic investigation routes; existing API remains compatible.
from .v2_api import router as router_v2, plug_db
plug_db(None)
app.include_router(router_v2)


# RBAC applies to original v0.1/v0.2 routes as well as /v3.
# Static console, health and OpenAPI metadata contain no investigation data.
from fastapi import Request
from starlette.responses import JSONResponse as StarletteJSONResponse

@app.middleware("http")
async def role_firewall(request: Request, call_next):
    path = request.url.path
    if path in ("/", "/eie", "/health", "/docs", "/openapi.json", "/redoc"):
        return await call_next(request)
    principal = identify(request.headers.get("x-evidence-key"))
    if not principal:
        return StarletteJSONResponse({"detail":"Authentication required"}, status_code=401)
    request.state.principal = principal
    level = 'viewer' if request.method in ('GET','HEAD','OPTIONS') else 'investigator'
    if ('/review' in path or path.endswith('/attested.zip')):
        level = 'reviewer'
    if not require_minimum(principal, level):
        return StarletteJSONResponse({"detail":f"{level} role required"},status_code=403)
    token = CURRENT_ACTOR.set(principal.actor)
    try:
        return await call_next(request)
    finally:
        CURRENT_ACTOR.reset(token)

from . import v3_api as v3
v3.register()
app.include_router(v3.router)

# v0.5 official structured ingest; global auth/RBAC firewall remains active.
from . import v5_api as v5
v5.register()
app.include_router(v5.router)

# v0.6 official-source beneficiary and financial continuity review.
from . import v6_api as v6
v6.register()
app.include_router(v6.router)

# v0.12 structured evidence hypotheses; reviewer-gated, no automated verdicts.
from . import v12_api as v12
v12.register()
app.include_router(v12.router)

@app.get('/eie', response_class=HTMLResponse)
def evidence_intelligence_console():
    from pathlib import Path
    return Path(__file__).with_name('eie_console.html').read_text(encoding='utf-8')

# v0.13: source-anchored multilingual candidates, under the existing RBAC firewall.
from . import v13_api
v13_api.register()
app.include_router(v13_api.router)

# v0.14: strict time-scoped contradictory-source leads; human review only.
from . import v14_api as v14
v14.register()
app.include_router(v14.router)

# v0.15: persisted cycle receipts, still behind the existing RBAC firewall.
from . import v15_api as v15
v15.register()
app.include_router(v15.router)

# v0.16: full-document paginated audit with no autonomous factual promotion.
from . import v16_api as v16
v16.register()
app.include_router(v16.router)


# v0.17 persistent scheduled official-source discovery.
from . import v17_api as v17
v17.register()
app.include_router(v17.router)
