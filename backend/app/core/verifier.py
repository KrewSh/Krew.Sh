"""Independent verifier. Reads the persisted order and checks it against the
confirmed goal. Never consults the model or its completion message."""

from datetime import timedelta
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.models import Order, PickupSlot, Product, User


def verify_order(db: Session, user: User, order_id: int, goal: dict) -> dict:
    db.expire_all()  # force a fresh read from the database
    order = db.get(Order, order_id)
    checks: list[dict] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"check": name, "passed": bool(ok), "detail": detail})

    check("order_exists", order is not None)
    if order is None:
        return {"passed": False, "checks": checks}
    check("owned_by_user", order.user_id == user.id and order.tenant_id == user.tenant_id)
    check("status_confirmed", order.status == "confirmed", order.status)

    want = {i["product_id"]: i["quantity"] for i in goal["items"]}
    got = {i.product_id: i.quantity for i in order.items}
    check("product_ids", set(want) == set(got), f"wanted {sorted(want)}, saved {sorted(got)}")
    check("quantities", want == got, f"wanted {want}, saved {got}")

    priced = True
    for it in order.items:
        p = db.get(Product, it.product_id)
        priced &= p is not None and it.unit_price_cents == p.price_cents
    total = sum(i.unit_price_cents * i.quantity for i in order.items)
    check("pricing", priced and total == order.total_cents, f"saved total {order.total_cents}, recomputed {total}")
    if goal.get("budget_cents") is not None:
        check("budget", order.total_cents <= goal["budget_cents"], f"{order.total_cents} <= {goal['budget_cents']}")

    slot = db.get(PickupSlot, order.slot_id)
    check("pickup_slot", slot is not None and order.slot_id == goal["slot_id"] and slot.booked <= slot.capacity, f"slot {order.slot_id}")

    avoid = set(goal.get("avoid_allergens") or [])
    if avoid:
        bad = [p.name for p in (db.get(Product, i.product_id) for i in order.items) if p and (avoid & set(p.allergens) or not p.allergens_verified)]
        check("allergen_constraints", not bad, ", ".join(bad) or "all items verified free of " + ", ".join(sorted(avoid)))

    since = order.created_at - timedelta(minutes=10)
    dupes = db.scalar(select(func.count()).select_from(Order).where(Order.user_id == user.id, Order.request_hash == order.request_hash,
                                                                     Order.status == "confirmed", Order.created_at >= since)) or 0
    check("no_duplicate_orders", dupes == 1, f"{dupes} matching orders in 10 minutes")
    return {"passed": all(c["passed"] for c in checks), "checks": checks, "order_id": order.id}
