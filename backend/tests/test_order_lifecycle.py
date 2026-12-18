"""A2: order fulfilment lifecycle.

confirmed -> ready -> collected, ready -> no_show (staff only, stock and slots unchanged);
confirmed -> cancelled (customer or staff, restores stock) is the only transition that changes stock."""

import threading
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from app import db as dbmod
from app.core.tools import CancelArgs, ToolContext, precheck_cancel
from app.models import Inventory, Order, PickupSlot, Product, User
from app.seed import DEMO_PASSWORD
from app.services import bakery as b


def pid(db, sku):
    return db.scalar(select(Product.id).where(Product.sku == sku))


def place(db, user, key="k", sku="WH-LOAF", qty=2):
    order, _ = b.create_order(db, user, [b.Line(pid(db, sku), qty)], b.open_slots(db, user.tenant_id)[0].id, key)
    return order


def snapshot(db, order):
    db.expire_all()
    return db.get(Order, order.id).status, db.get(Inventory, pid(db, "WH-LOAF")).on_hand, db.get(PickupSlot, order.slot_id).booked


def test_happy_path_ready_then_collected_keeps_stock_and_slot(db, users):
    order = place(db, users["alice"])
    _, stock, booked = snapshot(db, order)
    b.set_order_status(db, users["staff"], order.id, "ready")
    assert snapshot(db, order) == ("ready", stock, booked)
    b.set_order_status(db, users["staff"], order.id, "collected")
    assert snapshot(db, order) == ("collected", stock, booked)


def test_no_show_from_ready_keeps_stock(db, users):
    order = place(db, users["alice"])
    _, stock, booked = snapshot(db, order)
    b.set_order_status(db, users["staff"], order.id, "ready")
    b.set_order_status(db, users["staff"], order.id, "no_show")
    assert snapshot(db, order) == ("no_show", stock, booked)


@pytest.mark.parametrize("path,bad", [
    ([], "collected"),                      # confirmed -> collected skips ready
    ([], "no_show"),                        # confirmed -> no_show
    (["ready"], "ready"),                   # ready twice
    (["ready", "collected"], "ready"),      # collected is final
    (["ready", "collected"], "no_show"),
    (["ready", "no_show"], "collected"),    # no_show is final
])
def test_invalid_transitions_are_rejected_without_changes(db, users, path, bad):
    order = place(db, users["alice"])
    for s in path:
        b.set_order_status(db, users["staff"], order.id, s)
    before = snapshot(db, order)
    with pytest.raises(b.BusinessError) as e:
        b.set_order_status(db, users["staff"], order.id, bad)
    assert e.value.code == "invalid_transition"
    assert snapshot(db, order) == before


def test_cancelled_orders_cannot_be_fulfilled(db, users):
    order = place(db, users["alice"])
    b.cancel_order(db, users["alice"], order.id)
    for s in ("ready", "collected", "no_show"):
        with pytest.raises(b.BusinessError) as e:
            b.set_order_status(db, users["staff"], order.id, s)
        assert e.value.code == "invalid_transition"


def test_only_staff_of_the_same_bakery_can_update(db, users):
    order = place(db, users["alice"])
    with pytest.raises(b.BusinessError) as e:
        b.set_order_status(db, users["alice"], order.id, "ready")
    assert e.value.code == "forbidden"
    with pytest.raises(b.BusinessError) as e:
        b.set_order_status(db, users["eve"], order.id, "ready")  # other tenant
    assert e.value.code in ("forbidden", "not_found")
    with pytest.raises(b.BusinessError) as e:
        b.set_order_status(db, users["staff"], order.id, "shipped")
    assert e.value.code == "invalid_status"
    assert snapshot(db, order)[0] == "confirmed"


@pytest.mark.parametrize("status_path", [["ready"], ["ready", "collected"], ["ready", "no_show"]])
def test_fulfilled_orders_cannot_be_cancelled_and_stock_is_not_restored(db, users, status_path):
    order = place(db, users["alice"])
    for s in status_path:
        b.set_order_status(db, users["staff"], order.id, s)
    before = snapshot(db, order)
    for who in ("alice", "staff"):
        with pytest.raises(b.BusinessError) as e:
            b.cancel_order(db, users[who], order.id)
        assert e.value.code == "not_cancellable"
    assert snapshot(db, order) == before


def test_agent_cancel_precheck_rejects_fulfilled_orders(db, users):
    order = place(db, users["alice"])
    ctx = ToolContext(db, users["alice"], None, None)
    assert precheck_cancel(ctx, CancelArgs(order_id=order.id)) is None
    b.set_order_status(db, users["staff"], order.id, "ready")
    db.expire_all()
    decision = precheck_cancel(ctx, CancelArgs(order_id=order.id))
    assert decision is not None and decision[0] == "reject" and "confirmed" in decision[1]


def test_concurrent_ready_and_cancel_exactly_one_wins(db, users):
    """Staff marks the order ready while the customer cancels it. The order row lock serialises
    them: either it is cancelled with stock restored, or it is ready with stock still set aside."""
    p = pid(db, "WH-LOAF")
    seeded = db.get(Inventory, p).on_hand
    for round_ in range(5):
        order = place(db, users["alice"], key=f"race-{round_}")
        staff_id, alice_id = users["staff"].id, users["alice"].id
        barrier, out = threading.Barrier(2), {}

        def run(name, fn):
            barrier.wait()
            s = dbmod.session()
            try:
                out[name] = fn(s)
            except b.BusinessError as e:
                out[name] = e.code
            finally:
                s.close()

        threads = [threading.Thread(target=run, args=("ready", lambda s: b.set_order_status(s, s.get(User, staff_id), order.id, "ready").status)),
                   threading.Thread(target=run, args=("cancel", lambda s: b.cancel_order(s, s.get(User, alice_id), order.id).status))]
        for t in threads:
            t.start()
        for t in threads:
            t.join(15)
        status, stock, _ = snapshot(db, order)
        assert sorted(out.values()) in (["cancelled", "invalid_transition"], ["not_cancellable", "ready"]), out
        if status == "cancelled":
            assert out == {"cancel": "cancelled", "ready": "invalid_transition"}
            assert stock == seeded
        else:
            assert status == "ready" and out == {"ready": "ready", "cancel": "not_cancellable"}
            assert stock == seeded - 2
            b.set_order_status(db, users["staff"], order.id, "collected")
            seeded -= 2  # collected order keeps its stock out of inventory


def test_api_status_endpoint_and_order_list(db, users):
    from app.main import app
    c = TestClient(app)

    def login(email):
        return {"Authorization": f"Bearer {c.post('/api/auth/login', json={'email': email, 'password': DEMO_PASSWORD}).json()['token']}"}

    staff, alice = login("staff@example.com"), login("alice@example.com")
    order = place(db, users["alice"])
    assert c.post(f"/api/orders/{order.id}/status", headers=alice, json={"status": "ready"}).status_code == 403
    assert c.post(f"/api/orders/{order.id}/status", headers=staff, json={"status": "shipped"}).status_code == 422
    assert c.post(f"/api/orders/{order.id}/status", headers=staff, json={"status": "collected"}).status_code == 409
    r = c.post(f"/api/orders/{order.id}/status", headers=staff, json={"status": "ready"})
    assert r.status_code == 200 and r.json()["status"] == "ready"
    assert c.post(f"/api/orders/{order.id}/cancel", headers=alice).status_code == 409
    assert c.post("/api/orders/999999/status", headers=staff, json={"status": "ready"}).status_code == 404
    rows = c.get("/api/orders", headers=staff).json()
    assert rows[0]["id"] == order.id and rows[0]["status"] == "ready" and rows[0]["customer"] == users["alice"].name
    assert [o["id"] for o in c.get("/api/orders", headers=alice).json()] == [order.id]
