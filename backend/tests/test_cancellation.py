"""M1.1: safe order cancellation under concurrency.

cancel_order must lock the order, its pickup slot and its inventory rows (in the same global
order as create_order), re-read locked rows from the database, apply every change in one
transaction, and release its locks on failure. Stock and slot capacity are restored at most once.

Concurrency tests use separate sessions (one per simulated request) and real row locks on the
test database."""

import threading
import time
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from app import db as dbmod
from app.models import Inventory, Order, OrderItem, PickupSlot, Product, User
from app.seed import DEMO_PASSWORD, PRODUCTS
from app.services import bakery as b

SEED_ON_HAND = {p[0]: p[6] for p in PRODUCTS}  # sku -> on_hand in the seed snapshot
LOCK_WAIT = 0.5  # seconds a blocked thread is given before the holder releases its lock
JOIN_TIMEOUT = 15


# ------------------------------------------------------------------ helpers

def pid(db, sku: str) -> int:
    return db.scalar(select(Product.id).where(Product.sku == sku, Product.tenant_id == db.info["seed"]["tenant_id"]))


def first_slot(db) -> int:
    return b.open_slots(db, db.info["seed"]["tenant_id"])[0].id


def place(db, user: User, items: dict[str, int], slot_id: int, key: str) -> Order:
    order, created = b.create_order(db, user, [b.Line(pid(db, s), q) for s, q in items.items()], slot_id, key)
    assert created
    return order


def assert_inventory_consistent(db) -> None:
    """Every unit is either on hand or in a confirmed order, and every slot's `booked` counter
    equals its number of confirmed orders. (The M2 ledger will replace this with stricter checks.)"""
    db.expire_all()
    tenant = db.info["seed"]["tenant_id"]
    for sku, initial in SEED_ON_HAND.items():
        p = pid(db, sku)
        on_hand = db.get(Inventory, p).on_hand
        reserved = db.scalar(select(func.coalesce(func.sum(OrderItem.quantity), 0)).join(Order, Order.id == OrderItem.order_id)
                             .where(Order.status == "confirmed", OrderItem.product_id == p))
        assert on_hand + reserved == initial, f"{sku}: on_hand {on_hand} + reserved {reserved} != seeded {initial}"
    for s in db.scalars(select(PickupSlot).where(PickupSlot.tenant_id == tenant)):
        n = db.scalar(select(func.count()).select_from(Order).where(Order.slot_id == s.id, Order.status == "confirmed"))
        assert s.booked == n, f"slot {s.id}: booked {s.booked} != confirmed orders {n}"


def in_new_session(fn):
    """Runs fn(session) in its own session, like a separate HTTP request; returns ('ok', value) or ('error', exc)."""
    s = dbmod.session()
    try:
        return ("ok", fn(s))
    except Exception as e:  # noqa: BLE001 - recorded and asserted by the caller
        return ("error", e)
    finally:
        s.close()


def cancel_as(user_id: int, order_id: int):
    return lambda s: b.cancel_order(s, s.get(User, user_id), order_id).status


def run_concurrently(fns: list) -> list:
    """Starts all callables at the same moment (barrier) in separate threads and sessions."""
    barrier = threading.Barrier(len(fns))
    results: list = [None] * len(fns)

    def worker(i, fn):
        barrier.wait()
        results[i] = in_new_session(fn)

    threads = [threading.Thread(target=worker, args=(i, fn)) for i, fn in enumerate(fns)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(JOIN_TIMEOUT)
    assert not any(t.is_alive() for t in threads), "a worker is stuck (possible deadlock)"
    return results


# ---------------------------------------------- concurrent / duplicate cancellation

@pytest.mark.parametrize("round_", range(5))
def test_concurrent_cancellations_restore_stock_exactly_once(db, users, round_):
    order = place(db, users["alice"], {"WH-LOAF": 2, "CROIS": 3}, first_slot(db), f"conc-{round_}")
    staff, alice = users["staff"].id, users["alice"].id
    results = run_concurrently([cancel_as(alice if i % 2 else staff, order.id) for i in range(8)])

    ok = [r for r in results if r[0] == "ok"]
    errors = [r[1] for r in results if r[0] == "error"]
    assert len(ok) == 1, results
    assert all(isinstance(e, b.BusinessError) and e.code == "already_cancelled" for e in errors), errors
    assert_inventory_consistent(db)
    db.expire_all()
    assert db.get(Inventory, pid(db, "WH-LOAF")).on_hand == SEED_ON_HAND["WH-LOAF"]
    assert db.get(Inventory, pid(db, "CROIS")).on_hand == SEED_ON_HAND["CROIS"]
    assert db.get(PickupSlot, order.slot_id).booked == 0


def test_stale_session_cannot_restore_stock_twice(db, users):
    """A request whose session already holds a stale copy of the order (status 'confirmed') must
    see the committed cancellation once it acquires the lock, not act on its stale copy."""
    order = place(db, users["alice"], {"WH-LOAF": 2}, first_slot(db), "stale")
    stale = dbmod.session()
    try:
        stale.get(Order, order.id)  # identity map now holds status='confirmed'
        stale_alice = stale.get(User, users["alice"].id)
        assert in_new_session(cancel_as(users["alice"].id, order.id)) == ("ok", "cancelled")
        with pytest.raises(b.BusinessError) as e:
            b.cancel_order(stale, stale_alice, order.id)
        assert e.value.code == "already_cancelled"
    finally:
        stale.close()
    assert_inventory_consistent(db)


def test_duplicate_sequential_requests_change_nothing(db, users):
    order = place(db, users["alice"], {"SD-LOAF": 3}, first_slot(db), "dup")
    b.cancel_order(db, users["alice"], order.id)
    db.expire_all()
    after_first = (db.get(Inventory, pid(db, "SD-LOAF")).on_hand, db.get(PickupSlot, order.slot_id).booked)
    for _ in range(3):
        with pytest.raises(b.BusinessError) as e:
            b.cancel_order(db, users["alice"], order.id)
        assert e.value.code == "already_cancelled"
    db.expire_all()
    assert (db.get(Inventory, pid(db, "SD-LOAF")).on_hand, db.get(PickupSlot, order.slot_id).booked) == after_first == (SEED_ON_HAND["SD-LOAF"], 0)
    assert_inventory_consistent(db)


def test_duplicate_rest_requests_return_409_and_restore_once(db, users):
    order = place(db, users["alice"], {"DIN-ROLL": 4}, first_slot(db), "rest")
    from app.main import app
    client = TestClient(app)
    token = client.post("/api/auth/login", json={"email": "alice@example.com", "password": DEMO_PASSWORD}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    first = client.post(f"/api/orders/{order.id}/cancel", headers=headers)
    second = client.post(f"/api/orders/{order.id}/cancel", headers=headers)
    assert first.status_code == 200 and first.json()["status"] == "cancelled"
    assert second.status_code == 409 and second.json()["detail"] == "Order is already cancelled."
    assert_inventory_consistent(db)


# -------------------------------------- lost updates against concurrent writers

@pytest.mark.parametrize("target", ["inventory", "slot"])
def test_cancel_waits_for_a_concurrent_writer_and_keeps_its_change(db, users, target):
    """Simulates an in-flight create_order that has locked and changed the inventory row (or the
    slot row) but not yet committed. cancel_order must wait for that lock and then apply its change
    on top of the committed value, not overwrite it with a value computed from an older read."""
    p, s = pid(db, "WH-LOAF"), first_slot(db)
    order = place(db, users["alice"], {"WH-LOAF": 2}, s, f"writer-{target}")
    db.expire_all()
    on_hand_before, booked_before = db.get(Inventory, p).on_hand, db.get(PickupSlot, s).booked

    writer = dbmod.session()
    try:
        if target == "inventory":
            row = writer.scalar(select(Inventory).where(Inventory.product_id == p).with_for_update())
            row.on_hand -= 1
        else:
            row = writer.scalar(select(PickupSlot).where(PickupSlot.id == s).with_for_update())
            row.booked += 1
        writer.flush()  # change written and row locked, transaction still open

        result: dict = {}
        t = threading.Thread(target=lambda: result.update(r=in_new_session(cancel_as(users["alice"].id, order.id))))
        t.start()
        time.sleep(LOCK_WAIT)
        blocked = t.is_alive()
        writer.commit()
    finally:
        writer.close()
    t.join(JOIN_TIMEOUT)
    assert not t.is_alive()
    assert blocked, "cancel_order did not wait for the concurrent writer's lock"
    assert result["r"] == ("ok", "cancelled"), result

    db.expire_all()
    if target == "inventory":
        assert db.get(Inventory, p).on_hand == on_hand_before - 1 + 2  # writer's -1 kept, cancel's +2 applied
    else:
        assert db.get(PickupSlot, s).booked == booked_before + 1 - 1  # writer's +1 kept, cancel's -1 applied


@pytest.mark.parametrize("round_", range(3))
def test_concurrent_creates_and_cancels_keep_inventory_consistent(db, users, round_):
    """Cancels and new orders for the same product and slot race each other. No deadlock, no lost
    update: afterwards stock and slot counters exactly match the confirmed orders."""
    s = first_slot(db)
    db.get(PickupSlot, s).capacity = 50  # capacity is not under test here
    db.commit()
    existing = [place(db, users["alice"], {"WH-LOAF": 1, "CROIS": 2}, s, f"pre-{round_}-{i}") for i in range(4)]
    alice = users["alice"].id
    crois, wh = pid(db, "CROIS"), pid(db, "WH-LOAF")  # resolved here: sessions must not be shared across threads

    def create(i):
        return lambda sess: b.create_order(sess, sess.get(User, alice), [b.Line(crois, 2), b.Line(wh, 1)], s, f"new-{round_}-{i}")[0].status

    results = run_concurrently([cancel_as(alice, o.id) for o in existing] + [create(i) for i in range(4)])
    unexpected = [r[1] for r in results if r[0] == "error" and not isinstance(r[1], b.BusinessError)]
    assert not unexpected, f"unexpected errors (e.g. deadlocks): {unexpected}"
    assert all(r == ("ok", "cancelled") for r in results[:4]), results[:4]
    assert all(r == ("ok", "confirmed") for r in results[4:]), results[4:]
    assert_inventory_consistent(db)


# ------------------------------------------ business rules and transaction scope

def _order_lock_is_free(order_id: int) -> bool:
    s = dbmod.session()
    try:
        s.execute(select(Order.id).where(Order.id == order_id).with_for_update(nowait=True))
        return True
    except OperationalError:
        return False
    finally:
        s.rollback()
        s.close()


def test_rejected_cancellations_change_nothing_and_release_locks(db, users):
    s = first_slot(db)
    order = place(db, users["alice"], {"NUT-ROLL": 2}, s, "rules")
    for user, code in ((users["bob"], "forbidden"), (users["eve"], "not_found")):
        with pytest.raises(b.BusinessError) as e:
            b.cancel_order(db, user, order.id)
        assert e.value.code == code
        assert _order_lock_is_free(order.id), f"order row still locked after a {code} rejection"
    with pytest.raises(b.BusinessError) as e:
        b.cancel_order(db, users["alice"], 999_999)
    assert e.value.code == "not_found"

    slot_row = db.get(PickupSlot, s)
    slot_row.starts_at = slot_row.starts_at.replace(year=2000)  # pickup has started
    db.commit()
    with pytest.raises(b.BusinessError) as e:
        b.cancel_order(db, users["staff"], order.id)
    assert e.value.code == "too_late"
    assert _order_lock_is_free(order.id), "order row still locked after a too_late rejection"

    db.expire_all()
    assert db.get(Order, order.id).status == "confirmed"
    assert db.get(Inventory, pid(db, "NUT-ROLL")).on_hand == SEED_ON_HAND["NUT-ROLL"] - 2
    assert db.get(PickupSlot, s).booked == 1
    assert_inventory_consistent(db)


def test_successful_cancellation_commits_all_changes_together(db, users):
    s = first_slot(db)
    order = place(db, users["alice"], {"WW-LOAF": 2, "DIN-ROLL": 5}, s, "atomic")
    b.cancel_order(db, users["alice"], order.id)
    # Read from an independent session: everything is committed, nothing half-applied.
    check = dbmod.session()
    try:
        assert check.get(Order, order.id).status == "cancelled"
        assert check.get(Inventory, pid(db, "WW-LOAF")).on_hand == SEED_ON_HAND["WW-LOAF"]
        assert check.get(Inventory, pid(db, "DIN-ROLL")).on_hand == SEED_ON_HAND["DIN-ROLL"]
        assert check.get(PickupSlot, s).booked == 0
    finally:
        check.close()
    assert _order_lock_is_free(order.id)
