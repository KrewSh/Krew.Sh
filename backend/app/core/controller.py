"""Execution controller: the only path from a model proposal to a side effect.

Checks, in order: (1) tool exists and is enabled, (2) arguments match the
schema, (3) the authenticated user's role may use it, (4) the agent config
allows the action, (5) business preconditions, (6) execution budget,
(7) confirmation for writes. Deny by default."""

import secrets
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pydantic import ValidationError
from sqlalchemy.orm import Session
from app.config import settings
from app.core.audit import Trace
from app.core.tools import TOOLS, ToolContext
from app.core import verifier
from app.models import Confirmation, ExecutionRun, ToolCall, User
from app.services import bakery as b

ROLE_TOOLS = {
    "customer": {"list_products", "check_availability", "find_pickup_slots", "quote_order", "get_preferences", "search_documents", "order_history", "propose_order", "cancel_order", "respond"},
    "staff": set(TOOLS), "admin": set(TOOLS),
}


@dataclass
class Decision:
    kind: str  # allow | reject | clarify | confirm | stop
    reason: str = ""
    category: str | None = None
    args: dict = field(default_factory=dict)
    result: dict | None = None
    token: str | None = None


def canonical_args(args: dict) -> dict:
    return {k: args[k] for k in sorted(args)}


def _record(ctx: ToolContext, name: str, args: dict, d: Decision, ms: int) -> None:
    ctx.db.add(ToolCall(run_id=ctx.run.id, seq=ctx.calls, tool=name, args=args, decision=d.kind, reason=d.reason or None, result=d.result, latency_ms=ms))
    ctx.db.flush()


def evaluate(ctx: ToolContext, name: str, raw_args: dict, trace: Trace) -> Decision:
    t0 = time.perf_counter()
    ctx.calls += 1
    d = _evaluate(ctx, name, raw_args)
    ms = int((time.perf_counter() - t0) * 1000)
    _record(ctx, name, raw_args if isinstance(raw_args, dict) else {"raw": str(raw_args)}, d, ms)
    stage = {"allow": "TOOL_ALLOWED", "reject": "POLICY_REJECTED", "clarify": "CLARIFICATION", "confirm": "AWAITING_CONFIRMATION", "stop": "EXECUTION_STOPPED"}[d.kind]
    trace.event(stage, "ok" if d.kind in ("allow", "confirm") else "fail", f"{name}: {d.reason or d.kind}", {"tool": name, "args": d.args or raw_args, "result": d.result})
    return d


def _evaluate(ctx: ToolContext, name: str, raw_args: dict) -> Decision:
    limits = ctx.config.limits
    if ctx.calls > limits.get("max_tool_calls", 12):
        return Decision("stop", "Execution budget exceeded: too many tool calls in one run.", "model_reasoning")
    tool = TOOLS.get(name)
    if tool is None or (name != "respond" and name not in ctx.config.enabled_tools):  # 1
        return Decision("reject", f"Tool '{name}' does not exist or is not enabled for this agent.", "invalid_tool_arguments")
    try:  # 2
        args = tool.args.model_validate(raw_args or {})
    except ValidationError as e:
        msg = "; ".join(f"{'.'.join(map(str, err['loc'])) or 'args'}: {err['msg']}" for err in e.errors()[:4])
        return Decision("reject", f"Invalid arguments: {msg}", "invalid_tool_arguments")
    if name not in ROLE_TOOLS.get(ctx.user.role, set()):  # 3
        return Decision("reject", f"Your account is not permitted to use {name}.", "permission_failure")
    if tool.kind == "write" and tool.action not in ctx.config.allowed_actions:  # 4
        return Decision("reject", f"This agent is not configured to perform '{tool.action}'.", "permission_failure")
    if tool.precheck:  # 5 + 6 (order limits live in precheck)
        res = tool.precheck(ctx, args)
        if res:
            kind, reason = res
            return Decision(kind, reason, "incorrect_business_data", args=args.model_dump(mode="json"))
    dumped = args.model_dump(mode="json")
    if tool.kind == "write":  # 7
        return _request_confirmation(ctx, name, dumped)
    try:
        result = tool.handler(ctx, args)
    except b.BusinessError as e:
        return Decision("reject", e.message, "incorrect_business_data", args=dumped)
    return Decision("allow", args=dumped, result=result)


def _request_confirmation(ctx: ToolContext, name: str, args: dict) -> Decision:
    canon = canonical_args(args)
    token = secrets.token_urlsafe(24)
    ctx.db.add(Confirmation(token=token, run_id=ctx.run.id, user_id=ctx.user.id, tool=name, args=canon, args_hash=b.canonical_hash({"tool": name, "args": canon}),
                            idempotency_key=f"run{ctx.run.id}-{secrets.token_hex(8)}", expires_at=datetime.now(timezone.utc) + timedelta(seconds=settings().confirmation_ttl_seconds)))
    ctx.db.flush()
    return Decision("confirm", "Customer confirmation required before writing.", args=canon, token=token)


class ConfirmError(Exception):
    def __init__(self, reason: str, category: str = "permission_failure"):
        super().__init__(reason)
        self.reason, self.category = reason, category


def execute_confirmed(db: Session, user: User, token: str, args: dict, fail_after_commit: bool = False) -> dict:
    """Executes a confirmed write. The confirmation must belong to this user,
    be unused, unexpired, and match the *exact* arguments that were shown."""
    conf: Confirmation | None = db.query(Confirmation).filter(Confirmation.token == token).with_for_update().one_or_none()
    if conf is None or conf.user_id != user.id:
        raise ConfirmError("Unknown confirmation.")
    run = db.get(ExecutionRun, conf.run_id)
    trace = Trace(db, run)
    if conf.used_at is not None:
        trace.event("CONFIRMATION_REJECTED", "fail", "Confirmation already used.")
        db.commit()
        raise ConfirmError("This confirmation was already used.", "transaction_failure")
    if conf.expires_at <= datetime.now(timezone.utc):
        trace.event("CONFIRMATION_REJECTED", "fail", "Confirmation expired.")
        db.commit()
        raise ConfirmError("This confirmation has expired. Ask the agent to propose the order again.")
    if b.canonical_hash({"tool": conf.tool, "args": canonical_args(args)}) != conf.args_hash:
        trace.event("CONFIRMATION_REJECTED", "fail", "Confirmed arguments differ from the proposal.", {"proposed": conf.args, "confirmed": args})
        db.commit()
        raise ConfirmError("The confirmed order does not match the proposal.")
    conf.used_at = datetime.now(timezone.utc)
    trace.event("CUSTOMER_CONFIRMED", "ok", "Customer confirmed the exact proposal.", {"tool": conf.tool, "args": conf.args})
    t0 = time.perf_counter()
    if conf.tool == "propose_order":
        result = _execute_order(db, user, run, conf, trace, fail_after_commit)
    else:
        order = b.cancel_order(db, user, conf.args["order_id"])
        trace.event("ORDER_CANCELLED", "ok", f"Order #{order.id} cancelled.", {"order_id": order.id})
        result = {"status": "succeeded", "order": b.order_view(db, order), "verification": None}
        run.status, run.outcome = "succeeded", f"Order #{order.id} cancelled."
    run.latency_ms += int((time.perf_counter() - t0) * 1000)
    run.finished_at = datetime.now(timezone.utc)
    db.commit()
    return result


def _execute_order(db: Session, user: User, run: ExecutionRun, conf: Confirmation, trace: Trace, fail_after_commit: bool) -> dict:
    a = conf.args
    lines = [b.Line(i["product_id"], i["quantity"]) for i in a["items"]]
    key = conf.idempotency_key
    try:
        try:
            order, created = b.create_order(db, user, lines, a["slot_id"], key, a.get("budget_cents"), run_id=run.id)
            if fail_after_commit:
                raise TimeoutError("Simulated timeout after commit")
        except TimeoutError:
            # Never blindly retry: first check whether the write committed.
            trace.event("TIMEOUT", "fail", "Write timed out; reconciling by idempotency key before any retry.", {"idempotency_key": key})
            existing = b.find_order_by_key(db, user, key)
            if existing:
                trace.event("RECONCILED", "ok", f"Original write had committed as order #{existing.id}; not retrying.", {"order_id": existing.id})
                order, created = existing, False
            else:
                trace.event("RETRY", "info", "No committed order found; retrying once with the same key.")
                order, created = b.create_order(db, user, lines, a["slot_id"], key, a.get("budget_cents"), run_id=run.id)
    except b.BusinessError as e:
        trace.event("ORDER_FAILED", "fail", e.message, {"code": e.code})
        run.status, run.outcome, run.failure_category = "failed", e.message, "transaction_failure" if e.code.startswith("idempotency") else "incorrect_business_data"
        return {"status": "failed", "reason": e.message}
    trace.event("ORDER_CREATED" if created else "ORDER_EXISTING", "ok", f"Order #{order.id} {'created' if created else 'already existed'}.", {"order_id": order.id})
    v = verifier.verify_order(db, user, order.id, a)
    trace.event("VERIFICATION_PASSED" if v["passed"] else "VERIFICATION_FAILED", "ok" if v["passed"] else "fail",
                "Independent verification passed." if v["passed"] else "Independent verification failed.", v)
    if v["passed"]:
        run.status, run.outcome = "succeeded", f"Order #{order.id} verified."
    else:
        run.status, run.outcome, run.failure_category = "failed", "Order written but failed verification.", "verification_failure"
    return {"status": run.status, "order": b.order_view(db, order), "verification": v}
