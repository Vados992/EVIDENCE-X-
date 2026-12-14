"""Canonical-source capture, tamper-evident audit, and conservative graph logic."""
import hashlib
import json
import re
from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from urllib.parse import urlsplit

from sqlalchemy import select, text
from .security_v3 import CURRENT_ACTOR
from sqlalchemy.orm import Session

from .db import Audit, Claim, ClaimSource, Edge, Entity, Source


ALLOWED_DOCUMENT_HOSTS = {
    "eur-lex.europa.eu", "curia.europa.eu", "commission.europa.eu",
    "ec.europa.eu", "eca.europa.eu", "www.eca.europa.eu",
    "publications.europa.eu", "op.europa.eu", "cordis.europa.eu", "www.cordis.europa.eu",
    "ted.europa.eu", "api.ted.europa.eu", "www.gleif.org", "api.gleif.org",
    "europarl.europa.eu", "www.europarl.europa.eu", "data.europa.eu",
    "api.tech.ec.europa.eu", "recherche-entreprises.api.gouv.fr",
    "www.sec.gov", "data.sec.gov", "www.justice.gov", "www.ombudsman.europa.eu",
    "api.company-information.service.gov.uk", "find-and-update.company-information.service.gov.uk",
    "www.boe.es", "registo.justica.gov.pt", "justica.gov.pt",
    "irn.justica.gov.pt", "www.handelsregister.de", "www.unternehmensregister.de",
    "www.bundesanzeiger.de", "www.registradores.org", "sede.registradores.org",
    "www.tribunaldecontas.pt", "www.parlamento.pt", "www.dgs.pt",
    "www.bundestag.de", "www.bundesrechnungshof.de", "www.bundesregierung.de",
    "www.bundesgesundheitsministerium.de", "www.senat.fr", "www.assemblee-nationale.fr",
    "www.ccomptes.fr", "www.sante.gouv.fr", "www.santepubliquefrance.fr",
}


def validate_url(raw: str, allow_external=False) -> str:
    """Reject SSRF vectors for automatic remote document capture."""
    u = urlsplit(raw)
    if u.scheme != "https" or not u.hostname or u.username or u.password or u.port:
        raise ValueError("Only public HTTPS URLs without credentials or explicit ports are allowed")
    host = u.hostname.lower()
    if not allow_external and host not in ALLOWED_DOCUMENT_HOSTS:
        raise ValueError("Host is outside the vetted official-source allowlist")
    if len(raw) > 2048 or any(ord(ch) < 32 for ch in raw):
        raise ValueError("Invalid URL")
    return raw


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def append_audit(db: Session, action: str, body: dict, actor="system"):
    current = CURRENT_ACTOR.get()
    if current != 'system' and actor in ('system', 'local_researcher'):
        actor = current
    if db.get_bind().dialect.name == 'postgresql':
        # Transaction-scoped serialization: prevents competing writers from creating
        # two audit rows with the same previous_hash.
        db.execute(text('SELECT pg_advisory_xact_lock(9054179021)'))
    previous = db.scalars(select(Audit).order_by(Audit.seq.desc()).limit(1)).first()
    before = previous.entry_hash if previous else "0" * 64
    body_json = encode(body)
    # timestamp included in hashed content and saved in row for verification
    stamp = datetime.now(timezone.utc)
    core = encode({"time": stamp.isoformat(), "action": action, "actor": actor, "body": body_json, "prev": before})
    row = Audit(time=stamp, action=action, actor=actor, body_json=body_json, previous_hash=before, entry_hash=digest(core.encode()))
    db.add(row)
    db.flush()
    return row


def verify_audit(db: Session):
    prev = "0" * 64
    for row in db.scalars(select(Audit).order_by(Audit.seq.asc())):
        if row.previous_hash != prev:
            return {"ok": False, "broken_at": row.seq}
        stamp = row.time.replace(tzinfo=timezone.utc) if row.time.tzinfo is None else row.time
        core = encode({"time": stamp.isoformat(), "action": row.action, "actor": row.actor, "body": row.body_json, "prev": prev})
        if row.entry_hash != digest(core.encode()):
            return {"ok": False, "broken_at": row.seq}
        prev = row.entry_hash
    return {"ok": True, "head": prev}


def capture(db: Session, provider: str, external_id: str, url: str, raw: bytes, media_type: str, status="retrieved") -> Source:
    if not raw or len(raw) > 45_000_000:
        raise ValueError("Empty or oversized evidence object")
    validate_url(url)
    sha = digest(raw)
    old = db.scalars(select(Source).where(Source.provider == provider, Source.external_id == external_id, Source.sha256 == sha)).first()
    if old:
        return old
    obj = Source(provider=provider, external_id=external_id[:150], source_url=url, sha256=sha, payload=raw, media_type=media_type, source_status=status)
    db.add(obj)
    db.flush()
    append_audit(db, "capture_source", {"source_id": obj.id, "sha256": sha, "provider": provider, "external_id": external_id})
    return obj


def upsert_lei(db: Session, lei: str, name: str, country: str | None = None):
    if not re.fullmatch(r"[A-Z0-9]{20}", lei):
        raise ValueError("Invalid LEI format")
    existing = db.scalars(select(Entity).where(Entity.lei == lei)).first()
    if existing:
        return existing
    e = Entity(id=f"lei:{lei}", lei=lei, name=name[:500], country=country, kind="organisation")
    db.add(e)
    db.flush()
    append_audit(db, "create_entity", {"entity_id": e.id, "lei": lei})
    return e


def add_edge(db: Session, from_id: str, to_id: str, relation: str, source_id: str, state="reported", note=None):
    if from_id == to_id:
        raise ValueError("Self-link not allowed")
    if state not in ("reported", "reviewed", "disputed", "rejected"):
        raise ValueError("Invalid evidence state")
    if not db.get(Entity, from_id) or not db.get(Entity, to_id) or not db.get(Source, source_id):
        raise ValueError("Unknown graph endpoint or evidence source")
    old = db.scalars(select(Edge).where(Edge.from_id == from_id, Edge.to_id == to_id, Edge.relation == relation, Edge.source_id == source_id)).first()
    if old:
        return old
    edge = Edge(from_id=from_id, to_id=to_id, relation=relation[:80], source_id=source_id, state=state, note=note)
    db.add(edge)
    db.flush()
    append_audit(db, "create_edge", {"edge_id": edge.id, "source_id": source_id, "state": state})
    return edge


def find_paths(db: Session, start: str, finish: str, max_depth=4, reviewed_only=False):
    if not db.get(Entity, start) or not db.get(Entity, finish):
        raise ValueError("Unknown entity ID")
    if start == finish:
        return []
    max_depth = max(1, min(max_depth, 6))
    # Undirected adjacency is for discovery; edge direction remains in the dossier.
    adj = {}
    edges = db.scalars(select(Edge)).all()
    for e in edges:
        if e.state == "rejected" or (reviewed_only and e.state != "reviewed"):
            continue
        adj.setdefault(e.from_id, []).append((e.to_id, e))
        adj.setdefault(e.to_id, []).append((e.from_id, e))
    results = []
    todo = deque([(start, [start], [])])
    while todo and len(results) < 30:
        node, nodes, chain = todo.popleft()
        if len(chain) >= max_depth:
            continue
        for nxt, edge in adj.get(node, []):
            if nxt in nodes:
                continue
            step = {"edge_id": edge.id, "from_id": edge.from_id, "to_id": edge.to_id,
                    "relation": edge.relation, "state": edge.state, "source_id": edge.source_id,
                    "direction": "forward" if node == edge.from_id else "reverse"}
            if nxt == finish:
                results.append({"entities": nodes + [nxt], "steps": chain + [step],
                                "warning": "A graph path is NOT evidence of improper influence, causation or wrongdoing."})
            else:
                todo.append((nxt, nodes + [nxt], chain + [step]))
    return results


def dossier(db: Session, entity_id: str):
    entity = db.get(Entity, entity_id)
    if entity is None:
        raise ValueError("Entity not found")
    edges = db.scalars(select(Edge).where((Edge.from_id == entity_id) | (Edge.to_id == entity_id))).all()
    claims = db.scalars(select(Claim).where(Claim.subject_id == entity_id)).all()
    evidence = sorted({x.source_id for x in edges} | {x.source_id for c in claims for x in db.scalars(select(ClaimSource).where(ClaimSource.claim_id == c.id))})
    sources = [db.get(Source, x) for x in evidence]
    return {"generated_utc": datetime.now(timezone.utc).isoformat(),
            "notice": "Evidence inventory only; allegations and graph paths do not establish criminal liability.",
            "entity": {"id": entity.id, "name": entity.name, "kind": entity.kind, "lei": entity.lei},
            "relationships": [{"id": e.id, "from_id": e.from_id, "to_id": e.to_id, "relation": e.relation, "state": e.state, "source_id": e.source_id, "note": e.note} for e in edges],
            "claims": [{"id": c.id, "text": c.text, "state": c.state, "note": c.note,
                         "citations": [{"source_id": x.source_id, "stance": x.stance, "locator": x.locator, "excerpt": x.excerpt} for x in db.scalars(select(ClaimSource).where(ClaimSource.claim_id == c.id))]} for c in claims],
            "sources": [{"id": s.id, "provider": s.provider, "external_id": s.external_id, "source_url": s.source_url, "sha256": s.sha256, "retrieved_at": str(s.retrieved_at), "status": s.source_status} for s in sources],
            "audit": verify_audit(db)}
