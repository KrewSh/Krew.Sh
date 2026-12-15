"""Structured, redacted execution trace."""

import re
from typing import Any
from sqlalchemy.orm import Session
from app.models import AuditEvent, ExecutionRun

_SECRET_KEYS = re.compile(r"(pass(word)?|secret|token|api[_-]?key|authorization|cookie)", re.I)
_EMAIL = re.compile(r"([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+)")


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: ("[redacted]" if _SECRET_KEYS.search(str(k)) else redact(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return _EMAIL.sub(r"\1***@\2", value)
    return value


class Trace:
    def __init__(self, db: Session, run: ExecutionRun):
        self.db, self.run = db, run
        self.seq = len(run.__dict__.get("_events", [])) or db.query(AuditEvent).filter(AuditEvent.run_id == run.id).count()

    def event(self, stage: str, status: str, message: str, data: dict | None = None) -> None:
        self.seq += 1
        self.db.add(AuditEvent(run_id=self.run.id, seq=self.seq, stage=stage, status=status, message=message, data=redact(data or {})))
        self.db.flush()
