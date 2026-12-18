from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import select, func
from app.models import Inventory, Order, PickupSlot, Product
from app.services import bakery as b


def pid(db, sku):
    return db.scalar(select(Product.id).where(Product.sku == sku))


def slot(db):
    return b.open_slots(db, 1)[0].id


def test_quote_is_deterministic(db):
    q = b.quote(db, 1, [b.Line(pid(db, "WW-LOAF"), 2), b.Line(pid(db, "DIN-ROLL"), 6)])
    assert q["total_cents"] == 2 * 7000 + 6 * 1500


def test_create_order_decrements_stock_and_books_slot(db, users):
    p, s = pid(db, "SD-LOAF"), slot(db)
    order, created = b.create_order(db, users["alice"], [b.Line(p, 2)], s, "k1")
    assert created and order.total_cents == 2 * 18000
    assert db.get(Inventory, p).on_hand == 6
    assert db.get(PickupSlot, s).booked == 1


def test_idempotent_retry_returns_same_order(db, users):
    lines, s = [b.Line(pid(db, "CROIS"), 3)], slot(db)
    o1, c1 = b.create_order(db, users["alice"], lines, s, "same-key")
    o2, c2 = b.create_order(db, users["alice"], lines, s, "same-key")
    assert (c1, c2) == (True, False) and o1.id == o2.id
    assert db.scalar(select(func.count()).select_from(Order)) == 1
    with pytest.raises(b.BusinessError) as e:
        b.create_order(db, users["alice"], [b.Line(pid(db, "CROIS"), 4)], s, "same-key")
    assert e.value.code == "idempotency_conflict"


@pytest.mark.parametrize("case,code", [("stock", "insufficient_stock"), ("budget", "over_budget"), ("full", "slot_full"), ("empty", "invalid_items")])
def test_business_rules_reject_without_side_effects(db, users, case, code):
    p, s = pid(db, "SD-LOAF"), slot(db)
    if case == "full":
        db.get(PickupSlot, s).booked = 4
        db.commit()
    lines = [] if case == "empty" else [b.Line(p, 40 if case == "stock" else 2)]
    with pytest.raises(b.BusinessError) as e:
        b.create_order(db, users["alice"], lines, s, f"k-{case}", budget_cents=500 if case == "budget" else None)
    assert e.value.code == code
    assert db.get(Inventory, p).on_hand == 8
    assert db.scalar(select(func.count()).select_from(Order)) == 0


def test_cancel_restores_stock_and_enforces_ownership(db, users):
    p, s = pid(db, "NUT-ROLL"), slot(db)
    order, _ = b.create_order(db, users["alice"], [b.Line(p, 2)], s, "k")
    with pytest.raises(b.BusinessError) as e:
        b.cancel_order(db, users["bob"], order.id)
    assert e.value.code == "forbidden"
    with pytest.raises(b.BusinessError):
        b.cancel_order(db, users["eve"], order.id)
    b.cancel_order(db, users["staff"], order.id)
    assert db.get(Inventory, p).on_hand == 12 and db.get(Order, order.id).status == "cancelled"


def test_other_tenant_cannot_use_slots_or_products(db, users):
    with pytest.raises(b.BusinessError):
        b.create_order(db, users["eve"], [b.Line(pid(db, "WW-LOAF"), 1)], slot(db), "x")


def test_past_slot_rejected(db, users):
    s = db.get(PickupSlot, slot(db))
    s.starts_at = datetime.now(timezone.utc) - timedelta(hours=1)
    db.commit()
    with pytest.raises(b.BusinessError) as e:
        b.create_order(db, users["alice"], [b.Line(pid(db, "WW-LOAF"), 1)], s.id, "x")
    assert e.value.code == "slot_in_past"
