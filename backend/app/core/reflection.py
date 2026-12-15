"""Failure classification and reviewable reflections. Reflections are only
candidates until staff approve them; nothing becomes permanent memory
automatically, and no model weights are updated."""

from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from app.models import ExecutionRun, Reflection, ToolCall

CATEGORIES = ["incorrect_business_data", "invalid_tool_arguments", "permission_failure", "memory_error", "retrieval_error",
              "integration_failure", "model_reasoning", "transaction_failure", "verification_failure"]

LESSONS = {
    "invalid_tool_arguments": "Check tool argument formats against the schema before calling (seen: {reason}).",
    "permission_failure": "Do not attempt actions outside the customer's permissions (seen: {reason}).",
    "incorrect_business_data": "Check live stock, prices and slot capacity before proposing (seen: {reason}).",
    "model_reasoning": "Stay within the tool budget; gather facts once, then propose or respond (seen: {reason}).",
    "transaction_failure": "On write errors, reconcile by idempotency key before retrying (seen: {reason}).",
    "verification_failure": "Re-read the saved order and compare with the request before reporting success (seen: {reason}).",
    "integration_failure": "If the model API is unavailable, tell the customer and do not guess (seen: {reason}).",
}


def classify(db: Session, run: ExecutionRun) -> str | None:
    if run.failure_category:
        return run.failure_category
    rejected = db.query(ToolCall).filter(ToolCall.run_id == run.id, ToolCall.decision.in_(["reject", "stop"])).order_by(ToolCall.seq).first()
    if rejected and run.status in ("failed", "rejected"):
        return "permission_failure" if "permitted" in (rejected.reason or "") or "not configured" in (rejected.reason or "") else "invalid_tool_arguments" if (rejected.reason or "").startswith("Invalid") else "incorrect_business_data"
    return None


def capture(db: Session, run: ExecutionRun) -> Reflection | None:
    """Stores a candidate reflection for failed or rejected runs, with evidence."""
    category = classify(db, run)
    if run.status not in ("failed", "rejected") or not category:
        return None
    run.failure_category = category
    calls = db.query(ToolCall).filter(ToolCall.run_id == run.id, ToolCall.decision != "allow").all()
    reason = (calls[0].reason if calls else run.outcome) or "unknown"
    r = Reflection(tenant_id=run.tenant_id, user_id=None, run_id=run.id, category=category, content=LESSONS.get(category, "Review run {run}.").format(reason=reason[:160], run=run.id),
                   evidence={"run_id": run.id, "request": run.request[:300], "rejections": [{"tool": c.tool, "reason": c.reason} for c in calls][:5]},
                   valid_until=datetime.now(timezone.utc) + timedelta(days=90))
    db.add(r)
    db.flush()
    return r
