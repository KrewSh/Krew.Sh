"""Deterministic bakery business logic. No LLM involvement: every number here
is computed from database state inside a transaction."""

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from app import clock
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.money import inr
from app.models import Ingredient, Inventory, Order, OrderItem, PickupSlot, Product, ProductIngredient, ProductionBatch, User

MAX_ITEMS_PER_ORDER = 50


class BusinessError(Exception):
    def __init__(self, code: str, message: str, detail: dict | None = None):
        super().__init__(message)
        self.code, self.message, self.detail = code, message, detail or {}


@dataclass
class Line:
    product_id: int
    quantity: int


def canonical_hash(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def products(db: Session, tenant_id: int, include_inactive: bool = False) -> list[Product]:
    q = select(Product).where(Product.tenant_id == tenant_id).order_by(Product.id)
    if not include_inactive:
        q = q.where(Product.active.is_(True))
    return list(db.scalars(q))


def availability(db: Session, tenant_id: int, product_ids: list[int]) -> dict[int, dict]:
    """Units sellable now: baked stock, further limited by ingredients for any shortfall."""
    out: dict[int, dict] = {}
    for pid in product_ids:
        p = db.get(Product, pid)
        if p is None or p.tenant_id != tenant_id or not p.active:
            out[pid] = {"available": 0, "reason": "unknown product"}
            continue
        inv = db.get(Inventory, pid)
        on_hand = inv.on_hand if inv else 0
        recipe = db.execute(select(ProductIngredient, Ingredient).join(Ingredient).where(ProductIngredient.product_id == pid)).all()
        ingredient_limit = min((int(ing.stock // pi.qty_per_unit) for pi, ing in recipe if pi.qty_per_unit > 0), default=0)
        short = [ing.name for pi, ing in recipe if ing.stock < pi.qty_per_unit]
        out[pid] = {"available": on_hand, "on_hand": on_hand, "ingredient_limit": ingredient_limit, "short_ingredients": short, "name": p.name}
    return out


def quote(db: Session, tenant_id: int, lines: list[Line]) -> dict:
    items, total = [], 0
    for ln in lines:
        p = db.get(Product, ln.product_id)
        if p is None or p.tenant_id != tenant_id or not p.active:
            raise BusinessError("unknown_product", f"Product {ln.product_id} does not exist.")
        if ln.quantity < 1:
            raise BusinessError("invalid_quantity", "Quantities must be at least 1.")
        sub = p.price_cents * ln.quantity
        items.append({"product_id": p.id, "name": p.name, "quantity": ln.quantity, "unit_price_cents": p.price_cents, "subtotal_cents": sub})
        total += sub
    return {"items": items, "total_cents": total}


def open_slots(db: Session, tenant_id: int, after: datetime | None = None, before: datetime | None = None) -> list[PickupSlot]:
    """Bookable slots: free capacity and a start strictly in the future. `after` can narrow
    the window but never reaches back before now. Naive datetimes are bakery local time."""
    q = select(PickupSlot).where(PickupSlot.tenant_id == tenant_id, PickupSlot.booked < PickupSlot.capacity, PickupSlot.starts_at > clock.now())
    if after:
        q = q.where(PickupSlot.starts_at >= clock.as_instant(after))
    if before:
        q = q.where(PickupSlot.starts_at < clock.as_instant(before))
    return list(db.scalars(q.order_by(PickupSlot.starts_at)))


def slot_alternatives(db: Session, tenant_id: int, limit: int = 3) -> str:
    alts = open_slots(db, tenant_id)[:limit]
    return "; ".join(f"{clock.label(s.starts_at)} (slot {s.id})" for s in alts) if alts else "none in the current schedule"


def check_slot_bookable(db: Session, tenant_id: int, slot: PickupSlot | None) -> None:
    """Raises BusinessError unless the slot exists for this tenant, has not started
    (on the bakery clock) and has free capacity. Used before proposing and again,
    under the row lock, when the confirmed order is written."""
    if slot is None or slot.tenant_id != tenant_id:
        raise BusinessError("unknown_slot", "That pickup slot does not exist.")
    now = clock.now()
    if clock.is_past(slot.starts_at, now):
        raise BusinessError(
            "slot_in_past",
            f"The pickup time {clock.label(slot.starts_at)} has already passed (it is now {clock.label(now)} at the bakery), "
            f"so it cannot be booked. Next available pickup slots: {slot_alternatives(db, tenant_id)}.",
            {"slot_id": slot.id, "starts_at": clock.local(slot.starts_at).isoformat(), "now": clock.local(now).isoformat()})
    if slot.booked >= slot.capacity:
        raise BusinessError("slot_full", f"The pickup slot {clock.label(slot.starts_at)} is fully booked. "
                            f"Next available pickup slots: {slot_alternatives(db, tenant_id)}.", {"slot_id": slot.id})


def find_order_by_key(db: Session, user: User, key: str) -> Order | None:
    return db.scalar(select(Order).where(Order.tenant_id == user.tenant_id, Order.user_id == user.id, Order.idempotency_key == key))


def create_order(db: Session, user: User, lines: list[Line], slot_id: int, idempotency_key: str, budget_cents: int | None = None, run_id: int | None = None) -> tuple[Order, bool]:
    """Creates an order in one transaction. Returns (order, created). A repeated
    idempotency key with the same request returns the existing order instead of
    writing twice; with a different request it is rejected."""
    if not lines or sum(ln.quantity for ln in lines) > MAX_ITEMS_PER_ORDER:
        raise BusinessError("invalid_items", f"Orders need 1 to {MAX_ITEMS_PER_ORDER} items.")
    merged: dict[int, int] = {}
    for ln in lines:
        merged[ln.product_id] = merged.get(ln.product_id, 0) + ln.quantity
    request = {"lines": sorted(merged.items()), "slot_id": slot_id}
    rhash = canonical_hash(request)

    existing = find_order_by_key(db, user, idempotency_key)
    if existing:
        if existing.request_hash != rhash:
            raise BusinessError("idempotency_conflict", "This idempotency key was already used for a different order.")
        return existing, False

    try:
        # Lock the slot and inventory rows so concurrent orders cannot oversell.
        slot = db.scalar(select(PickupSlot).where(PickupSlot.id == slot_id).with_for_update())
        # Re-checked here, under the lock and at write time, so a proposal confirmed after
        # its slot has started can never create an order, reserve stock or take capacity.
        check_slot_bookable(db, user.tenant_id, slot)

        q = quote(db, user.tenant_id, [Line(pid, qty) for pid, qty in sorted(merged.items())])
        if budget_cents is not None and q["total_cents"] > budget_cents:
            raise BusinessError("over_budget", f"Total {inr(q['total_cents'])} exceeds the budget of {inr(budget_cents)}.", {"total_cents": q["total_cents"]})

        for pid, qty in sorted(merged.items()):
            inv = db.scalar(select(Inventory).where(Inventory.product_id == pid).with_for_update())
            if inv is None or inv.on_hand < qty:
                name = db.get(Product, pid).name  # type: ignore[union-attr]
                raise BusinessError("insufficient_stock", f"Only {inv.on_hand if inv else 0} × {name} available.", {"product_id": pid, "available": inv.on_hand if inv else 0})
            inv.on_hand -= qty

        order = Order(tenant_id=user.tenant_id, user_id=user.id, slot_id=slot.id, total_cents=q["total_cents"], idempotency_key=idempotency_key, request_hash=rhash, run_id=run_id,
                      items=[OrderItem(product_id=i["product_id"], quantity=i["quantity"], unit_price_cents=i["unit_price_cents"]) for i in q["items"]])
        slot.booked += 1
        db.add(order)
        db.commit()
        return order, True
    except IntegrityError:
        # A concurrent request with the same key won the race: return its order.
        db.rollback()
        existing = find_order_by_key(db, user, idempotency_key)
        if existing and existing.request_hash == rhash:
            return existing, False
        raise
    except BusinessError:
        db.rollback()
        raise


def cancel_order(db: Session, user: User, order_id: int) -> Order:
    """Cancels an order in one transaction, restoring its stock and freeing its slot at most once.

    Rows are locked in the same global order as create_order (the order row, then its pickup
    slot, then inventory rows by product id), so concurrent creates and cancels serialise
    instead of deadlocking. Every locked row is re-read from the database (populate_existing),
    so a stale copy already in this session is never used, and changes are applied to the
    committed values held under the lock. A BusinessError rolls back and releases the locks."""
    locked = {"populate_existing": True}
    try:
        order = db.scalar(select(Order).where(Order.id == order_id).with_for_update().execution_options(**locked))
        if order is None or order.tenant_id != user.tenant_id:
            raise BusinessError("not_found", "Order not found.")
        if order.user_id != user.id and user.role not in ("staff", "admin"):
            raise BusinessError("forbidden", "You can only cancel your own orders.")
        if order.status == "cancelled":
            raise BusinessError("already_cancelled", "Order is already cancelled.")
        if order.status != "confirmed":
            raise BusinessError("not_cancellable", f"Only confirmed orders can be cancelled; this order is {order.status.replace('_', '-')}.")
        slot = db.scalar(select(PickupSlot).where(PickupSlot.id == order.slot_id).with_for_update().execution_options(**locked))
        if slot and clock.is_past(slot.starts_at):
            raise BusinessError("too_late", "Orders cannot be cancelled after pickup has started.")
        for it in sorted(order.items, key=lambda i: i.product_id):
            inv = db.scalar(select(Inventory).where(Inventory.product_id == it.product_id).with_for_update().execution_options(**locked))
            if inv:
                inv.on_hand += it.quantity
        if slot:
            slot.booked = max(0, slot.booked - 1)
        order.status = "cancelled"
        db.commit()
        return order
    except BusinessError:
        db.rollback()
        raise


# Order lifecycle after confirmation. Cancelling (confirmed only) is handled by cancel_order because
# it restores stock; these staff transitions never change stock or slot bookings.
#   confirmed -> ready -> collected
#                ready -> no_show   (goods set aside for the customer are written off)
TRANSITIONS = {"ready": ("confirmed",), "collected": ("ready",), "no_show": ("ready",)}


def set_order_status(db: Session, user: User, order_id: int, new_status: str) -> Order:
    """Staff fulfilment step. The order row is locked, so a concurrent cancellation or a second
    status change is serialised and sees the committed status before deciding."""
    if new_status not in TRANSITIONS:
        raise BusinessError("invalid_status", f"Unknown order status {new_status!r}.")
    try:
        if user.role not in ("staff", "admin"):
            raise BusinessError("forbidden", "Only staff can update order fulfilment.")
        order = db.scalar(select(Order).where(Order.id == order_id).with_for_update().execution_options(populate_existing=True))
        if order is None or order.tenant_id != user.tenant_id:
            raise BusinessError("not_found", "Order not found.")
        if order.status not in TRANSITIONS[new_status]:
            raise BusinessError("invalid_transition", f"An order that is {order.status.replace('_', '-')} cannot be marked {new_status.replace('_', '-')}.")
        order.status = new_status
        db.commit()
        return order
    except BusinessError:
        db.rollback()
        raise


def orders_for(db: Session, user: User, all_in_tenant: bool = False) -> list[Order]:
    q = select(Order).where(Order.tenant_id == user.tenant_id).order_by(Order.created_at.desc())
    if not (all_in_tenant and user.role in ("staff", "admin")):
        q = q.where(Order.user_id == user.id)
    return list(db.scalars(q))


def order_view(db: Session, o: Order) -> dict:
    slot = db.get(PickupSlot, o.slot_id)
    return {
        "id": o.id, "status": o.status, "total_cents": o.total_cents, "created_at": o.created_at, "user_id": o.user_id,
        "slot": {"id": slot.id, "starts_at": slot.starts_at, "ends_at": slot.ends_at} if slot else None,
        "items": [{"product_id": i.product_id, "name": db.get(Product, i.product_id).name, "quantity": i.quantity, "unit_price_cents": i.unit_price_cents} for i in o.items],  # type: ignore[union-attr]
    }


# ---------------------------------------------------------------- ingredients and production
# Lock order used everywhere: ingredient rows (by id), then inventory rows (by product id).
# Orders never lock ingredients, so these functions cannot deadlock with order placement.
MAX_BATCH = 500


def _staff(user: User) -> None:
    if user.role not in ("staff", "admin"):
        raise BusinessError("forbidden", "Only staff can manage ingredients and production.")


def _locked(db: Session, model, *where):
    return db.scalar(select(model).where(*where).with_for_update().execution_options(populate_existing=True))


def adjust_ingredient(db: Session, user: User, ingredient_id: int, delta: float) -> Ingredient:
    """Adds (delivery) or removes (waste, stock-take correction) ingredient stock. Refuses to go below zero."""
    try:
        _staff(user)
        if delta == 0 or abs(delta) > 100_000:
            raise BusinessError("invalid_quantity", "Enter a non-zero amount.")
        ing = _locked(db, Ingredient, Ingredient.id == ingredient_id)
        if ing is None or ing.tenant_id != user.tenant_id:
            raise BusinessError("not_found", "Ingredient not found.")
        new = round(ing.stock + delta, 3)
        if new < 0:
            raise BusinessError("insufficient_ingredient", f"Only {ing.stock:g} {ing.unit} of {ing.name} in stock; cannot remove {abs(delta):g}.")
        ing.stock = new
        db.commit()
        return ing
    except BusinessError:
        db.rollback()
        raise


def batch_requirements(db: Session, batch: ProductionBatch) -> list[dict]:
    """Ingredients needed for a batch, compared with current stock (read-only, for display and checks)."""
    rows = db.execute(select(ProductIngredient, Ingredient).join(Ingredient).where(ProductIngredient.product_id == batch.product_id).order_by(Ingredient.id)).all()
    return [{"ingredient_id": ing.id, "name": ing.name, "unit": ing.unit, "needed": round(pi.qty_per_unit * batch.quantity, 3),
             "in_stock": ing.stock, "enough": ing.stock + 1e-9 >= round(pi.qty_per_unit * batch.quantity, 3)} for pi, ing in rows]


def plan_batch(db: Session, user: User, product_id: int, quantity: int) -> ProductionBatch:
    """Records a production task. Nothing is consumed until it is completed."""
    try:
        _staff(user)
        if not 1 <= quantity <= MAX_BATCH:
            raise BusinessError("invalid_quantity", f"Batch size must be between 1 and {MAX_BATCH}.")
        p = db.get(Product, product_id)
        if p is None or p.tenant_id != user.tenant_id:
            raise BusinessError("unknown_product", "Product not found.")
        if not db.scalar(select(ProductIngredient.ingredient_id).where(ProductIngredient.product_id == product_id).limit(1)):
            raise BusinessError("no_recipe", f"{p.name} has no recipe, so it cannot be produced here.")
        batch = ProductionBatch(tenant_id=user.tenant_id, product_id=product_id, quantity=quantity, status="planned", created_by=user.id)
        db.add(batch)
        db.commit()
        return batch
    except BusinessError:
        db.rollback()
        raise


def complete_batch(db: Session, user: User, batch_id: int) -> ProductionBatch:
    """Bakes a planned batch in one transaction: checks and deducts every recipe ingredient, adds the
    units to product stock and marks the batch completed. If any ingredient is short, nothing changes.
    The batch row is locked, so completing twice (double click, two staff) cannot consume twice."""
    try:
        _staff(user)
        batch = _locked(db, ProductionBatch, ProductionBatch.id == batch_id)
        if batch is None or batch.tenant_id != user.tenant_id:
            raise BusinessError("not_found", "Production task not found.")
        if batch.status != "planned":
            raise BusinessError("not_planned", f"This production task is already {batch.status}.")
        recipe = db.execute(select(ProductIngredient.ingredient_id, ProductIngredient.qty_per_unit)
                            .where(ProductIngredient.product_id == batch.product_id).order_by(ProductIngredient.ingredient_id)).all()
        if not recipe:
            raise BusinessError("no_recipe", "This product has no recipe.")
        short = []
        locked = []
        for ingredient_id, per_unit in recipe:
            ing = _locked(db, Ingredient, Ingredient.id == ingredient_id)
            need = round(per_unit * batch.quantity, 3)
            if ing.stock + 1e-9 < need:
                short.append(f"{ing.name} (need {need:g} {ing.unit}, have {ing.stock:g})")
            locked.append((ing, need))
        if short:
            raise BusinessError("insufficient_ingredient", "Not enough ingredients: " + ", ".join(short) + ".", {"short": short})
        for ing, need in locked:
            ing.stock = max(0.0, round(ing.stock - need, 3))
        inv = _locked(db, Inventory, Inventory.product_id == batch.product_id)
        inv.on_hand += batch.quantity
        batch.status, batch.completed_at = "completed", datetime.now(timezone.utc)
        db.commit()
        return batch
    except BusinessError:
        db.rollback()
        raise


def cancel_batch(db: Session, user: User, batch_id: int) -> ProductionBatch:
    try:
        _staff(user)
        batch = _locked(db, ProductionBatch, ProductionBatch.id == batch_id)
        if batch is None or batch.tenant_id != user.tenant_id:
            raise BusinessError("not_found", "Production task not found.")
        if batch.status != "planned":
            raise BusinessError("not_planned", f"This production task is already {batch.status}.")
        batch.status = "cancelled"
        db.commit()
        return batch
    except BusinessError:
        db.rollback()
        raise


def batch_view(db: Session, batch: ProductionBatch) -> dict:
    p = db.get(Product, batch.product_id)
    req = batch_requirements(db, batch) if batch.status == "planned" else []
    return {"id": batch.id, "product_id": batch.product_id, "product": p.name if p else None, "quantity": batch.quantity, "status": batch.status,
            "created_at": batch.created_at, "completed_at": batch.completed_at, "requirements": req, "can_complete": batch.status == "planned" and all(r["enough"] for r in req)}
