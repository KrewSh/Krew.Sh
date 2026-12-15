"""User-scoped memory. Only active, unexpired records owned by the
authenticated user are ever returned; withdrawal and expiry are enforced
here, not by the model."""

from datetime import datetime, timezone
from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from app.models import Memory, User


def active_filter(user: User, scope: str | None = None):
    now = datetime.now(timezone.utc)
    cond = (Memory.user_id == user.id) & (Memory.tenant_id == user.tenant_id) & (Memory.status == "active") & or_(Memory.expires_at.is_(None), Memory.expires_at > now)
    if scope:
        cond = cond & Memory.scope.in_(["global", scope])
    return cond


def recall(db: Session, user: User, scope: str = "bakery-ordering") -> list[Memory]:
    return list(db.scalars(select(Memory).where(active_filter(user, scope)).order_by(Memory.importance.desc(), Memory.id)))


def get_owned(db: Session, user: User, memory_id: int) -> Memory | None:
    mem = db.get(Memory, memory_id)
    return mem if mem and mem.user_id == user.id and mem.tenant_id == user.tenant_id else None


def status_of(mem: Memory) -> str:
    if mem.status != "active":
        return mem.status
    if mem.expires_at and mem.expires_at <= datetime.now(timezone.utc):
        return "expired"
    return "active"
