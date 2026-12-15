"""Document retrieval. Eligibility (tenant, visibility, ownership) is applied
in SQL *before* similarity ranking, so restricted chunks are never candidates.
Live facts (stock, prices) are never answered from here: they come from the
bakery services."""

import hashlib
import math
import re
from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from app.models import EMBED_DIM, Document, DocumentChunk, User

_WORD = re.compile(r"[a-zäöüß0-9]+")


def embed(text: str) -> list[float]:
    """Deterministic hashing embedding (unigrams + bigrams, signed). Offline,
    reproducible and good enough for short policy documents; a provider
    embedding can replace it behind this function."""
    words = _WORD.findall(text.lower())
    feats = words + [f"{a}_{b}" for a, b in zip(words, words[1:])]
    vec = [0.0] * EMBED_DIM
    for f in feats:
        h = int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "big")
        vec[h % EMBED_DIM] += 1.0 if (h >> 32) & 1 else -1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def chunk(text: str, size: int = 400, overlap: int = 60) -> list[str]:
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    chunks, cur = [], ""
    for s in sentences:
        if len(cur) + len(s) > size and cur:
            chunks.append(cur.strip())
            cur = cur[-overlap:]
        cur += " " + s
    if cur.strip():
        chunks.append(cur.strip())
    return chunks


def ingest(db: Session, tenant_id: int, title: str, body: str, visibility: str = "public", owner_user_id: int | None = None, source: str = "upload") -> Document:
    if visibility not in ("public", "staff", "private"):
        raise ValueError("visibility must be public, staff or private")
    if visibility == "private" and owner_user_id is None:
        raise ValueError("private documents need an owner")
    doc = Document(tenant_id=tenant_id, owner_user_id=owner_user_id, title=title, visibility=visibility, source=source)
    for i, c in enumerate(chunk(body)):
        doc.chunks.append(DocumentChunk(tenant_id=tenant_id, owner_user_id=owner_user_id, visibility=visibility, idx=i, content=c, embedding=embed(f"{title}. {c}")))
    db.add(doc)
    db.flush()
    return doc


def eligible(user: User):
    """SQL filter for chunks this user may see."""
    vis = [DocumentChunk.visibility == "public", (DocumentChunk.visibility == "private") & (DocumentChunk.owner_user_id == user.id)]
    if user.role in ("staff", "admin"):
        vis.append(DocumentChunk.visibility == "staff")
    return (DocumentChunk.tenant_id == user.tenant_id) & or_(*vis)


def search(db: Session, user: User, query: str, k: int = 3) -> list[dict]:
    q = embed(query)
    rows = db.execute(
        select(DocumentChunk, Document.title, DocumentChunk.embedding.cosine_distance(q).label("dist"))
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(eligible(user))
        .order_by("dist")
        .limit(k)
    ).all()
    return [{"document": title, "chunk_id": c.id, "visibility": c.visibility, "score": round(1 - float(d), 3), "text": c.content} for c, title, d in rows]
