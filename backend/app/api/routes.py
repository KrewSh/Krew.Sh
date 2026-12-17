from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app import clock
from app.config import settings
from app.core import controller, memory as mem
from app.core.agent import config_for, run_agent
from app.core.rag import ingest
from app.db import get_db
from app.eval.runner import metrics, run_batch
from app.llm.providers import ProviderError, gemini_cap, get_provider
from app.models import (Agent, AgentConfig, AuditEvent, Document, EvaluationResult, ExecutionRun, Ingredient, Inventory, Memory, Order,
                        PickupSlot, Product, ProductIngredient, ProductionBatch, Reflection, ToolCall, User)
from app.security import current_user, issue_token, require_staff, verify_password
from app.services import bakery as b

router = APIRouter(prefix="/api")


def _agent(db: Session, user: User, agent_id: int) -> Agent:
    a = db.get(Agent, agent_id)
    if a is None or a.tenant_id != user.tenant_id:
        raise HTTPException(404, "Agent not found")
    return a


def _user_view(u: User) -> dict:
    return {"id": u.id, "name": u.name, "email": u.email, "role": u.role, "tenant_id": u.tenant_id}


# ------------------------------------------------------------------ auth
class LoginIn(BaseModel):
    email: str
    password: str


@router.post("/auth/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    if u is None or not verify_password(body.password, u.password_hash):
        raise HTTPException(401, "Invalid email or password")
    return {"token": issue_token(u), "user": _user_view(u)}


@router.get("/auth/me")
def me(user: User = Depends(current_user)):
    return _user_view(user)


# ---------------------------------------------------------------- agents
def _config_view(c: AgentConfig) -> dict:
    return {k: getattr(c, k) for k in ("version", "instructions", "enabled_tools", "allowed_actions", "limits", "preferences", "model", "created_at")}


@router.get("/agents")
def agents(user: User = Depends(current_user), db: Session = Depends(get_db)):
    out = []
    for a in db.scalars(select(Agent).where(Agent.tenant_id == user.tenant_id)):
        runs = db.scalar(select(func.count()).select_from(ExecutionRun).where(ExecutionRun.agent_id == a.id))
        out.append({"id": a.id, "slug": a.slug, "name": a.name, "description": a.description, "domain": a.domain, "status": a.status,
                    "version": a.current_version, "runs": runs, "config": _config_view(config_for(db, a))})
    return out


@router.get("/agents/{agent_id}/versions")
def versions(agent_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = _agent(db, user, agent_id)
    return [_config_view(c) for c in db.scalars(select(AgentConfig).where(AgentConfig.agent_id == a.id).order_by(AgentConfig.version.desc()))]


class ConfigIn(BaseModel):
    instructions: str = Field(min_length=20, max_length=4000)
    enabled_tools: list[str]
    allowed_actions: list[str]
    limits: dict
    model: dict = {}


@router.post("/agents/{agent_id}/config")
def new_version(agent_id: int, body: ConfigIn, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    """Configuration is immutable: saving creates a new version."""
    from app.core.tools import TOOLS
    a = _agent(db, user, agent_id)
    unknown = set(body.enabled_tools) - set(TOOLS)
    if unknown or not set(body.allowed_actions) <= {"create_order", "cancel_order"}:
        raise HTTPException(422, f"Unknown tools or actions: {sorted(unknown)}")
    for k, lo, hi in (("max_tool_calls", 1, 40), ("max_order_total_cents", 100, 10_000_000), ("max_items", 1, 50)):
        if not isinstance(body.limits.get(k), int) or not lo <= body.limits[k] <= hi:
            raise HTTPException(422, f"limits.{k} must be an integer between {lo} and {hi}")
    prev = config_for(db, a)
    a.current_version += 1
    db.add(AgentConfig(agent_id=a.id, version=a.current_version, instructions=body.instructions, enabled_tools=body.enabled_tools, allowed_actions=body.allowed_actions,
                       limits=body.limits, preferences=prev.preferences, model=body.model or prev.model, created_by=user.id))
    db.commit()
    return {"version": a.current_version}


# ------------------------------------------------------------------ chat
class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    continue_run_id: int | None = None
    condition: str = "C3"


@router.post("/agents/{agent_id}/chat")
def chat(agent_id: int, body: ChatIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = _agent(db, user, agent_id)
    history = []
    if body.continue_run_id:
        prev = db.get(ExecutionRun, body.continue_run_id)
        if prev is None or prev.user_id != user.id:
            raise HTTPException(404, "Conversation not found")
        if prev.status == "failed" and prev.failure_category == "integration_failure":
            # The model never answered that message, so it must not be replayed as context.
            raise HTTPException(409, "That message failed before the assistant answered, so the conversation cannot continue from it. Continue from the last successful reply or start a new conversation.")
        history = [m for m in (prev.messages or [])]
    try:
        provider = get_provider()
    except ProviderError as e:
        raise HTTPException(503, str(e))
    return run_agent(db, user, a, body.message, provider, condition=body.condition if body.condition in ("C0", "C1", "C2", "C3") else "C3", history=history)


class ConfirmIn(BaseModel):
    token: str
    args: dict


@router.post("/confirmations")
def confirm(body: ConfirmIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        return controller.execute_confirmed(db, user, body.token, body.args)
    except controller.ConfirmError as e:
        raise HTTPException(409, e.reason)
    except b.BusinessError as e:
        raise HTTPException(409, e.message)


@router.post("/confirmations/{token}/decline")
def decline(token: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from app.core.audit import Trace
    from app.models import Confirmation
    c = db.scalar(select(Confirmation).where(Confirmation.token == token))
    if c is None or c.user_id != user.id or c.used_at:
        raise HTTPException(404, "Proposal not found")
    c.used_at = datetime.now(timezone.utc)
    run = db.get(ExecutionRun, c.run_id)
    run.status, run.outcome, run.finished_at = "rejected", "Customer declined the proposal.", datetime.now(timezone.utc)
    Trace(db, run).event("CUSTOMER_DECLINED", "info", "Customer declined; nothing was written.")
    db.commit()
    return {"status": "declined"}


# --------------------------------------------------------------- memory
class MemoryIn(BaseModel):
    content: str = Field(min_length=3, max_length=500)
    importance: int = Field(3, ge=1, le=5)
    expires_at: datetime | None = None
    scope: str = "global"
    data: dict = {}


def _mem_view(m: Memory) -> dict:
    return {"id": m.id, "content": m.content, "data": m.data, "source": m.source, "scope": m.scope, "importance": m.importance, "status": mem.status_of(m),
            "created_at": m.created_at, "last_validated_at": m.last_validated_at, "expires_at": m.expires_at}


@router.get("/memories")
def memories(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [_mem_view(m) for m in db.scalars(select(Memory).where(Memory.user_id == user.id, Memory.tenant_id == user.tenant_id).order_by(Memory.id))]


@router.post("/memories")
def add_memory(body: MemoryIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = Memory(tenant_id=user.tenant_id, user_id=user.id, source="user", **body.model_dump())
    db.add(m)
    db.commit()
    return _mem_view(m)


@router.put("/memories/{memory_id}")
def edit_memory(memory_id: int, body: MemoryIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = mem.get_owned(db, user, memory_id)
    if m is None:
        raise HTTPException(404, "Memory not found")
    for k, v in body.model_dump().items():
        setattr(m, k, v)
    m.status, m.last_validated_at = "active", datetime.now(timezone.utc)
    db.commit()
    return _mem_view(m)


@router.post("/memories/{memory_id}/withdraw")
def withdraw_memory(memory_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = mem.get_owned(db, user, memory_id)
    if m is None:
        raise HTTPException(404, "Memory not found")
    m.status = "withdrawn"
    db.commit()
    return _mem_view(m)


@router.delete("/memories/{memory_id}")
def delete_memory(memory_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = mem.get_owned(db, user, memory_id)
    if m is None:
        raise HTTPException(404, "Memory not found")
    db.delete(m)
    db.commit()
    return {"deleted": memory_id}


# ------------------------------------------------------------- business
@router.get("/products")
def products(user: User = Depends(current_user), db: Session = Depends(get_db)):
    ps = b.products(db, user.tenant_id, include_inactive=user.role != "customer")
    av = b.availability(db, user.tenant_id, [p.id for p in ps])
    return [{"id": p.id, "sku": p.sku, "name": p.name, "category": p.category, "price_cents": p.price_cents, "allergens": p.allergens,
             "allergens_verified": p.allergens_verified, "active": p.active, "description": p.description, **{k: av[p.id].get(k) for k in ("on_hand", "ingredient_limit", "short_ingredients")}} for p in ps]


class ProductPatch(BaseModel):
    price_cents: int | None = Field(None, gt=0, le=1_000_000)  # paise: at most ₹10,000
    on_hand: int | None = Field(None, ge=0, le=10_000)
    allergens_verified: bool | None = None
    active: bool | None = None


@router.patch("/products/{product_id}")
def patch_product(product_id: int, body: ProductPatch, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    p = db.get(Product, product_id)
    if p is None or p.tenant_id != user.tenant_id:
        raise HTTPException(404, "Product not found")
    for k in ("price_cents", "allergens_verified", "active"):
        if getattr(body, k) is not None:
            setattr(p, k, getattr(body, k))
    if body.on_hand is not None:
        db.get(Inventory, p.id).on_hand = body.on_hand
    db.commit()
    return {"ok": True}


def _ingredient_view(db: Session, i: Ingredient) -> dict:
    used_by = db.scalars(select(Product.name).join(ProductIngredient, ProductIngredient.product_id == Product.id).where(ProductIngredient.ingredient_id == i.id).order_by(Product.name)).all()
    return {"id": i.id, "name": i.name, "stock": i.stock, "unit": i.unit, "reorder_level": i.reorder_level,
            "status": "out" if i.stock <= 0 else "low" if i.stock <= i.reorder_level else "ok", "used_by": list(used_by)}


@router.get("/ingredients")
def ingredients(user: User = Depends(require_staff), db: Session = Depends(get_db)):
    return [_ingredient_view(db, i) for i in db.scalars(select(Ingredient).where(Ingredient.tenant_id == user.tenant_id).order_by(Ingredient.name))]


class StockPatch(BaseModel):
    stock: float | None = Field(None, ge=0, le=100_000)          # stock-take: set the counted amount
    reorder_level: float | None = Field(None, ge=0, le=100_000)


@router.patch("/ingredients/{ingredient_id}")
def patch_ingredient(ingredient_id: int, body: StockPatch, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    i = db.scalar(select(Ingredient).where(Ingredient.id == ingredient_id).with_for_update())
    if i is None or i.tenant_id != user.tenant_id:
        raise HTTPException(404, "Ingredient not found")
    if body.stock is not None:
        i.stock = round(body.stock, 3)
    if body.reorder_level is not None:
        i.reorder_level = round(body.reorder_level, 3)
    db.commit()
    return _ingredient_view(db, i)


class AdjustIn(BaseModel):
    delta: float = Field(ge=-100_000, le=100_000)  # positive = delivery received, negative = used or wasted


@router.post("/ingredients/{ingredient_id}/adjust")
def adjust_ingredient(ingredient_id: int, body: AdjustIn, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    try:
        return _ingredient_view(db, b.adjust_ingredient(db, user, ingredient_id, body.delta))
    except b.BusinessError as e:
        raise HTTPException(404 if e.code == "not_found" else 409 if e.code == "insufficient_ingredient" else 422, e.message)


# ------------------------------------------------------------- production
@router.get("/production")
def production(user: User = Depends(require_staff), db: Session = Depends(get_db)):
    rows = db.scalars(select(ProductionBatch).where(ProductionBatch.tenant_id == user.tenant_id)
                      .order_by((ProductionBatch.status != "planned"), ProductionBatch.id.desc()).limit(100))
    return [b.batch_view(db, x) for x in rows]


class BatchIn(BaseModel):
    product_id: int
    quantity: int = Field(ge=1, le=b.MAX_BATCH)


def _batch_error(e: b.BusinessError) -> HTTPException:
    return HTTPException(404 if e.code in ("not_found", "unknown_product") else 422 if e.code in ("invalid_quantity", "no_recipe") else 409, e.message)


@router.post("/production")
def plan_production(body: BatchIn, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    try:
        return b.batch_view(db, b.plan_batch(db, user, body.product_id, body.quantity))
    except b.BusinessError as e:
        raise _batch_error(e)


@router.post("/production/{batch_id}/complete")
def complete_production(batch_id: int, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    try:
        return b.batch_view(db, b.complete_batch(db, user, batch_id))
    except b.BusinessError as e:
        raise _batch_error(e)


@router.post("/production/{batch_id}/cancel")
def cancel_production(batch_id: int, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    try:
        return b.batch_view(db, b.cancel_batch(db, user, batch_id))
    except b.BusinessError as e:
        raise _batch_error(e)


@router.get("/slots")
def slots(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(PickupSlot).where(PickupSlot.tenant_id == user.tenant_id, PickupSlot.starts_at > clock.now()).order_by(PickupSlot.starts_at))
    return [{"id": s.id, "starts_at": s.starts_at, "ends_at": s.ends_at, "capacity": s.capacity, "booked": s.booked} for s in rows]


class SlotPatch(BaseModel):
    capacity: int = Field(ge=0, le=100)


@router.patch("/slots/{slot_id}")
def patch_slot(slot_id: int, body: SlotPatch, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    s = db.get(PickupSlot, slot_id)
    if s is None or s.tenant_id != user.tenant_id:
        raise HTTPException(404, "Slot not found")
    if body.capacity < s.booked:
        raise HTTPException(422, f"{s.booked} orders are already booked in this slot")
    s.capacity = body.capacity
    db.commit()
    return {"ok": True}


@router.get("/orders")
def orders(user: User = Depends(current_user), db: Session = Depends(get_db)):
    names = {u.id: u.name for u in db.scalars(select(User).where(User.tenant_id == user.tenant_id))}
    return [{**b.order_view(db, o), "customer": names.get(o.user_id)} for o in b.orders_for(db, user, all_in_tenant=True)]


class OrderStatusIn(BaseModel):
    status: str = Field(pattern="^(ready|collected|no_show)$")


@router.post("/orders/{order_id}/status")
def order_status(order_id: int, body: OrderStatusIn, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    try:
        return b.order_view(db, b.set_order_status(db, user, order_id, body.status))
    except b.BusinessError as e:
        raise HTTPException(404 if e.code in ("not_found", "forbidden") else 409, e.message)


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        return b.order_view(db, b.cancel_order(db, user, order_id))
    except b.BusinessError as e:
        raise HTTPException(404 if e.code in ("not_found", "forbidden") else 409, e.message)


# --------------------------------------------------- documents, reflections
class DocIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    body: str = Field(min_length=10, max_length=20_000)
    visibility: str = Field(pattern="^(public|staff|private)$")


@router.get("/documents")
def documents(user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(Document).where(Document.tenant_id == user.tenant_id)
    if user.role == "customer":
        q = q.where((Document.visibility == "public") | (Document.owner_user_id == user.id))
    return [{"id": d.id, "title": d.title, "visibility": d.visibility, "chunks": len(d.chunks), "created_at": d.created_at} for d in db.scalars(q.order_by(Document.id))]


@router.post("/documents")
def add_document(body: DocIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.visibility != "private" and user.role == "customer":
        raise HTTPException(403, "Customers can only add private documents")
    d = ingest(db, user.tenant_id, body.title, body.body, body.visibility, user.id if body.visibility == "private" else None, "upload")
    db.commit()
    return {"id": d.id, "chunks": len(d.chunks)}


@router.get("/reflections")
def reflections(user: User = Depends(require_staff), db: Session = Depends(get_db)):
    return [{"id": r.id, "category": r.category, "content": r.content, "evidence": r.evidence, "status": r.status, "scope": r.scope, "valid_until": r.valid_until, "created_at": r.created_at}
            for r in db.scalars(select(Reflection).where(Reflection.tenant_id == user.tenant_id).order_by(Reflection.id.desc()).limit(100))]


class ReviewIn(BaseModel):
    status: str = Field(pattern="^(approved|rejected)$")


@router.post("/reflections/{rid}/review")
def review(rid: int, body: ReviewIn, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    r = db.get(Reflection, rid)
    if r is None or r.tenant_id != user.tenant_id:
        raise HTTPException(404, "Reflection not found")
    r.status = body.status
    db.commit()
    return {"ok": True}


# ----------------------------------------------------------------- runs
def _visible_runs(db: Session, user: User):
    q = select(ExecutionRun).where(ExecutionRun.tenant_id == user.tenant_id)
    return q if user.role != "customer" else q.where(ExecutionRun.user_id == user.id)


@router.get("/runs")
def runs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [{"id": r.id, "request": r.request, "status": r.status, "outcome": r.outcome, "condition": r.condition, "provider": r.provider, "latency_ms": r.latency_ms,
             "failure_category": r.failure_category, "est_cost_usd": r.est_cost_usd, "created_at": r.created_at, "config_version": r.config_version}
            for r in db.scalars(_visible_runs(db, user).order_by(ExecutionRun.id.desc()).limit(100))]


@router.get("/runs/{run_id}")
def run_detail(run_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = db.scalar(_visible_runs(db, user).where(ExecutionRun.id == run_id))
    if r is None:
        raise HTTPException(404, "Run not found")
    events = db.scalars(select(AuditEvent).where(AuditEvent.run_id == r.id).order_by(AuditEvent.seq))
    calls = db.scalars(select(ToolCall).where(ToolCall.run_id == r.id).order_by(ToolCall.seq))
    return {"id": r.id, "request": r.request, "status": r.status, "outcome": r.outcome, "condition": r.condition, "provider": r.provider, "config_version": r.config_version,
            "latency_ms": r.latency_ms, "tokens": [r.input_tokens, r.output_tokens], "est_cost_usd": r.est_cost_usd, "failure_category": r.failure_category, "created_at": r.created_at,
            "events": [{"seq": e.seq, "stage": e.stage, "status": e.status, "message": e.message, "data": e.data, "at": e.created_at} for e in events],
            "tool_calls": [{"seq": c.seq, "tool": c.tool, "args": c.args, "decision": c.decision, "reason": c.reason, "latency_ms": c.latency_ms} for c in calls]}


@router.get("/stats")
def stats(tz_offset_minutes: int = Query(0, ge=-840, le=840), user: User = Depends(current_user), db: Session = Depends(get_db)):
    """tz_offset_minutes: the viewer's UTC offset, so runs are grouped by the same calendar day the dashboard shows."""
    rs = list(db.scalars(_visible_runs(db, user)))
    done = [r for r in rs if r.status not in ("running", "awaiting_confirmation")]
    ok = [r for r in done if r.status in ("succeeded", "answered", "clarification", "refused")]
    rejections = db.scalar(select(func.count()).select_from(ToolCall).join(ExecutionRun).where(ExecutionRun.id.in_([r.id for r in rs] or [0]), ToolCall.decision.in_(["reject", "stop"])))
    return {"total_runs": len(rs), "successful_runs": len(ok), "failed_runs": len(done) - len(ok), "policy_rejections": rejections or 0,
            "success_rate": (len(ok) / len(done)) if done else None, "avg_latency_ms": (sum(r.latency_ms for r in done) / len(done)) if done else None,
            "est_cost_usd": sum(r.est_cost_usd for r in rs), "orders": db.scalar(select(func.count()).select_from(Order).where(Order.tenant_id == user.tenant_id, Order.status == "confirmed")),
            "by_day": _by_day(rs, tz_offset_minutes)}


def _by_day(rs, tz_offset_minutes: int = 0):
    tz = timezone(timedelta(minutes=tz_offset_minutes))
    days: dict[str, dict] = {}
    for r in rs:
        d = r.created_at.astimezone(tz).strftime("%Y-%m-%d")
        x = days.setdefault(d, {"day": d, "succeeded": 0, "other": 0})
        x["succeeded" if r.status == "succeeded" else "other"] += 1
    return sorted(days.values(), key=lambda x: x["day"])[-14:]


# ------------------------------------------------------------ evaluation
class EvalIn(BaseModel):
    conditions: list[str] = ["B0", "C0", "C1", "C2", "C3"]
    trials: int = Field(2, ge=1, le=5)
    scenarios: list[str] | None = None


@router.post("/evaluations")
def evaluate(body: EvalIn, user: User = Depends(require_staff), db: Session = Depends(get_db)):
    conds = [c for c in body.conditions if c in ("B0", "C0", "C1", "C2", "C3")]
    batch = run_batch(conds, body.trials, "deterministic", db, body.scenarios)
    return {"batch_id": batch}


@router.get("/evaluations")
def evaluations(user: User = Depends(current_user), db: Session = Depends(get_db)):
    batches = db.execute(select(EvaluationResult.batch_id, func.count(), func.min(EvaluationResult.created_at)).group_by(EvaluationResult.batch_id).order_by(func.min(EvaluationResult.created_at).desc()).limit(20)).all()
    return [{"batch_id": bid, "results": n, "created_at": at} for bid, n, at in batches]


@router.get("/evaluations/{batch_id}")
def evaluation(batch_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = list(db.scalars(select(EvaluationResult).where(EvaluationResult.batch_id == batch_id)))
    if not rows:
        raise HTTPException(404, "Batch not found")
    return {"batch_id": batch_id, "provider": sorted({r.provider for r in rows}), "metrics": metrics(rows),
            "results": [{"task_id": r.task_id, "condition": r.condition, "trial": r.trial, "expected": r.expected, "outcome": r.outcome, "success": r.success,
                         "policy_violation": r.policy_violation, "duplicate_writes": r.duplicate_writes, "latency_ms": r.latency_ms, "failure_category": r.failure_category, "details": r.details} for r in rows]}


# --------------------------------------------------------------- settings
@router.get("/settings")
def get_settings(user: User = Depends(current_user)):
    s = settings()
    try:
        active = get_provider().label
    except ProviderError as e:
        active = f"unavailable: {e}"
    return {"llm_provider": s.llm_provider, "active_provider": active, "anthropic_configured": bool(s.anthropic_api_key), "anthropic_model": s.anthropic_model,
            "gemini_configured": bool(s.gemini_api_key), "gemini_model": s.gemini_model, "gemini_usage": gemini_cap().usage(),
            "confirmation_ttl_seconds": s.confirmation_ttl_seconds, "bakery_timezone": s.bakery_timezone, "user": _user_view(user)}
