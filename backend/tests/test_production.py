"""A3: ingredient stock, availability and production tasks.

Completing a planned batch uses its recipe ingredients and adds the units to product stock in one
transaction. Stock can never go negative: the service refuses, and database CHECK constraints
reject any write that would make it negative."""

import threading
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from app import db as dbmod
from app.models import Ingredient, Inventory, PickupSlot, ProductionBatch, Product, User
from app.seed import DEMO_PASSWORD
from app.services import bakery as b


def pid(db, sku):
    return db.scalar(select(Product.id).where(Product.sku == sku))


def ing(db, name):
    db.expire_all()
    return db.scalar(select(Ingredient).where(Ingredient.name == name, Ingredient.tenant_id == db.info["seed"]["tenant_id"]))


def on_hand(db, sku):
    db.expire_all()
    return db.get(Inventory, pid(db, sku)).on_hand


# ------------------------------------------------------------------ ingredient stock

def test_adjust_adds_and_removes_but_never_below_zero(db, users):
    butter = ing(db, "Butter")
    b.adjust_ingredient(db, users["staff"], butter.id, 2.5)
    assert ing(db, "Butter").stock == 6.5
    b.adjust_ingredient(db, users["staff"], butter.id, -1.25)
    assert ing(db, "Butter").stock == 5.25
    with pytest.raises(b.BusinessError) as e:
        b.adjust_ingredient(db, users["staff"], butter.id, -5.26)
    assert e.value.code == "insufficient_ingredient"
    assert ing(db, "Butter").stock == 5.25
    b.adjust_ingredient(db, users["staff"], butter.id, -5.25)  # exactly to zero is allowed
    assert ing(db, "Butter").stock == 0


def test_adjust_rules(db, users):
    butter = ing(db, "Butter")
    for user, delta, code in ((users["alice"], 1, "forbidden"), (users["eve"], 1, "forbidden"), (users["staff"], 0, "invalid_quantity")):
        with pytest.raises(b.BusinessError) as e:
            b.adjust_ingredient(db, user, butter.id, delta)
        assert e.value.code == code
    with pytest.raises(b.BusinessError) as e:
        b.adjust_ingredient(db, users["staff"], 999_999, 1)
    assert e.value.code == "not_found"
    assert ing(db, "Butter").stock == 4.0


def test_database_refuses_negative_stock_even_if_code_tried(db):
    """Safety net below the service layer: CHECK constraints added by the A3 migration."""
    for stmt in (update(Ingredient).values(stock=-1), update(Inventory).values(on_hand=-1)):
        with pytest.raises(IntegrityError):
            db.execute(stmt)
            db.flush()
        db.rollback()


def test_concurrent_removals_cannot_overdraw(db, users):
    """Ten simultaneous removals of 1 kg from 4 kg of butter: exactly four succeed."""
    butter_id, staff_id = ing(db, "Butter").id, users["staff"].id
    barrier, out = threading.Barrier(10), []

    def worker():
        barrier.wait()
        s = dbmod.session()
        try:
            b.adjust_ingredient(s, s.get(User, staff_id), butter_id, -1)
            out.append("ok")
        except b.BusinessError as e:
            out.append(e.code)
        finally:
            s.close()

    threads = [threading.Thread(target=worker) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(15)
    assert out.count("ok") == 4 and out.count("insufficient_ingredient") == 6
    assert ing(db, "Butter").stock == 0


# ------------------------------------------------------------------ production

def test_seeded_planned_batch_and_requirements(db):
    batch = db.scalar(select(ProductionBatch))
    view = b.batch_view(db, batch)
    assert view["product"] == "Croissant" and view["quantity"] == 24 and view["status"] == "planned"
    needed = {r["name"]: r["needed"] for r in view["requirements"]}
    assert needed == {"Wheat flour": 1.44, "Butter": 0.72, "Eggs": 4.8}
    assert view["can_complete"] is True


def test_complete_uses_ingredients_and_adds_stock(db, users):
    batch = b.plan_batch(db, users["staff"], pid(db, "SD-LOAF"), 5)   # 0.6 flour + 0.1 starter per loaf
    flour, starter, loaves = ing(db, "Wheat flour").stock, ing(db, "Sourdough starter").stock, on_hand(db, "SD-LOAF")
    assert batch.status == "planned" and on_hand(db, "SD-LOAF") == loaves  # planning consumes nothing
    b.complete_batch(db, users["staff"], batch.id)
    assert ing(db, "Wheat flour").stock == round(flour - 3.0, 3)
    assert ing(db, "Sourdough starter").stock == round(starter - 0.5, 3)
    assert on_hand(db, "SD-LOAF") == loaves + 5
    db.expire_all()
    done = db.get(ProductionBatch, batch.id)
    assert done.status == "completed" and done.completed_at is not None


def test_short_ingredient_blocks_completion_and_changes_nothing(db, users):
    batch = b.plan_batch(db, users["staff"], pid(db, "NUT-ROLL"), 100)  # needs 3 kg hazelnuts, 2 kg in stock
    view = b.batch_view(db, batch)
    assert view["can_complete"] is False and [r["name"] for r in view["requirements"] if not r["enough"]] == ["Hazelnuts"]
    before = (ing(db, "Wheat flour").stock, ing(db, "Hazelnuts").stock, on_hand(db, "NUT-ROLL"))
    with pytest.raises(b.BusinessError) as e:
        b.complete_batch(db, users["staff"], batch.id)
    assert e.value.code == "insufficient_ingredient" and "Hazelnuts" in e.value.message
    assert (ing(db, "Wheat flour").stock, ing(db, "Hazelnuts").stock, on_hand(db, "NUT-ROLL")) == before
    db.expire_all()
    assert db.get(ProductionBatch, batch.id).status == "planned"
    # After a delivery the same task can be completed.
    b.adjust_ingredient(db, users["staff"], ing(db, "Hazelnuts").id, 1.0)
    b.complete_batch(db, users["staff"], batch.id)
    assert ing(db, "Hazelnuts").stock == 0 and on_hand(db, "NUT-ROLL") == before[2] + 100


def test_batch_lifecycle_rules(db, users):
    batch = b.plan_batch(db, users["staff"], pid(db, "WH-LOAF"), 2)
    b.cancel_batch(db, users["staff"], batch.id)
    for fn in (b.complete_batch, b.cancel_batch):
        with pytest.raises(b.BusinessError) as e:
            fn(db, users["staff"], batch.id)
        assert e.value.code == "not_planned"
    done = b.plan_batch(db, users["staff"], pid(db, "WH-LOAF"), 2)
    b.complete_batch(db, users["staff"], done.id)
    with pytest.raises(b.BusinessError) as e:
        b.complete_batch(db, users["staff"], done.id)
    assert e.value.code == "not_planned"
    for args, code in (((users["alice"], pid(db, "WH-LOAF"), 2), "forbidden"), ((users["staff"], pid(db, "WH-LOAF"), 0), "invalid_quantity"),
                       ((users["staff"], pid(db, "WH-LOAF"), b.MAX_BATCH + 1), "invalid_quantity"), ((users["staff"], 999_999, 2), "unknown_product")):
        with pytest.raises(b.BusinessError) as e:
            b.plan_batch(db, *args)
        assert e.value.code == code
    with pytest.raises(b.BusinessError) as e:
        b.complete_batch(db, users["eve"], done.id)
    assert e.value.code == "forbidden"


def test_double_completion_consumes_once(db, users):
    """Two staff click Complete at the same moment: one completes, the other is refused."""
    batch = b.plan_batch(db, users["staff"], pid(db, "WH-LOAF"), 10)
    flour, loaves, staff_id = ing(db, "Wheat flour").stock, on_hand(db, "WH-LOAF"), users["staff"].id
    barrier, out = threading.Barrier(2), []

    def worker():
        barrier.wait()
        s = dbmod.session()
        try:
            out.append(b.complete_batch(s, s.get(User, staff_id), batch.id).status)
        except b.BusinessError as e:
            out.append(e.code)
        finally:
            s.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(15)
    assert sorted(out) == ["completed", "not_planned"]
    assert ing(db, "Wheat flour").stock == round(flour - 5.0, 3) and on_hand(db, "WH-LOAF") == loaves + 10


def test_production_and_orders_run_concurrently_without_deadlock(db, users):
    """Completing batches and placing orders on the same product at the same time."""
    p = pid(db, "DIN-ROLL")
    slot_id = b.open_slots(db, users["alice"].tenant_id)[0].id
    db.execute(update(PickupSlot).where(PickupSlot.id == slot_id).values(capacity=50))  # capacity is not under test
    db.commit()
    batches = [b.plan_batch(db, users["staff"], p, 5).id for _ in range(4)]
    start = on_hand(db, "DIN-ROLL")
    staff_id, alice_id = users["staff"].id, users["alice"].id
    barrier, out = threading.Barrier(8), []

    def run(fn):
        barrier.wait()
        s = dbmod.session()
        try:
            out.append(fn(s))
        except Exception as e:  # noqa: BLE001 - asserted below
            out.append(e)
        finally:
            s.close()

    fns = [lambda s, i=i: b.complete_batch(s, s.get(User, staff_id), i).status for i in batches] + \
          [lambda s, k=k: b.create_order(s, s.get(User, alice_id), [b.Line(p, 3)], slot_id, f"prod-race-{k}")[0].status for k in range(4)]
    threads = [threading.Thread(target=run, args=(f,)) for f in fns]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert out.count("completed") == 4 and out.count("confirmed") == 4, out
    assert on_hand(db, "DIN-ROLL") == start + 4 * 5 - 4 * 3


# ------------------------------------------------------------------ API

def test_api_ingredients_and_production(db, users):
    from app.main import app
    c = TestClient(app)

    def login(email):
        return {"Authorization": f"Bearer {c.post('/api/auth/login', json={'email': email, 'password': DEMO_PASSWORD}).json()['token']}"}

    staff, alice = login("staff@example.com"), login("alice@example.com")
    rows = {r["name"]: r for r in c.get("/api/ingredients", headers=staff).json()}
    assert rows["Butter"]["status"] == "low" and rows["Wheat flour"]["status"] == "ok" and "Croissant" in rows["Butter"]["used_by"]
    assert c.get("/api/ingredients", headers=alice).status_code == 403
    assert c.get("/api/production", headers=alice).status_code == 403

    butter = rows["Butter"]["id"]
    r = c.post(f"/api/ingredients/{butter}/adjust", headers=staff, json={"delta": 3})
    assert r.status_code == 200 and r.json()["stock"] == 7.0 and r.json()["status"] == "ok"
    assert c.post(f"/api/ingredients/{butter}/adjust", headers=staff, json={"delta": -100}).status_code == 409
    assert c.patch(f"/api/ingredients/{butter}", headers=staff, json={"stock": -1}).status_code == 422
    r = c.patch(f"/api/ingredients/{butter}", headers=staff, json={"reorder_level": 8})
    assert r.status_code == 200 and r.json()["status"] == "low"

    seeded = c.get("/api/production", headers=staff).json()[0]
    crois = c.get("/api/products", headers=staff).json()
    crois_before = next(p["on_hand"] for p in crois if p["sku"] == "CROIS")
    r = c.post(f"/api/production/{seeded['id']}/complete", headers=staff)
    assert r.status_code == 200 and r.json()["status"] == "completed"
    assert next(p["on_hand"] for p in c.get("/api/products", headers=staff).json() if p["sku"] == "CROIS") == crois_before + 24
    assert c.post(f"/api/production/{seeded['id']}/complete", headers=staff).status_code == 409

    nut = pid(db, "NUT-ROLL")
    r = c.post("/api/production", headers=staff, json={"product_id": nut, "quantity": 100})
    assert r.status_code == 200 and r.json()["can_complete"] is False
    assert c.post(f"/api/production/{r.json()['id']}/complete", headers=staff).status_code == 409
    assert c.post(f"/api/production/{r.json()['id']}/cancel", headers=staff).json()["status"] == "cancelled"
    assert c.post("/api/production", headers=staff, json={"product_id": nut, "quantity": 0}).status_code == 422
    assert c.post("/api/production", headers=alice, json={"product_id": nut, "quantity": 1}).status_code == 403
    listed = c.get("/api/production", headers=staff).json()
    assert [x["status"] for x in listed] == ["cancelled", "completed"]
