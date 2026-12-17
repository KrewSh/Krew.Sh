"""Regression tests: a pickup time that has already passed on the bakery's clock can never be
booked: not by the bakery service, not through an AI proposal, and not by a confirmation that
went stale between proposal and execution.

Every test freezes the application clock (app.clock.frozen) at a fixed instant, so the results
never depend on the real time. The bakery timezone is the configured default, Asia/Kolkata
(UTC+05:30); 17 Dec 2026 is a Thursday."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import pytest
from sqlalchemy import func, select
from app import clock
from app.config import settings
from app.core import controller
from app.core.agent import run_agent
from app.core.tools import SlotArgs, ToolContext, find_pickup_slots
from app.llm.providers import DeterministicProvider, Provider, Step
from app.models import Agent, AuditEvent, Confirmation, ExecutionRun, Inventory, Order, PickupSlot, Product, ToolCall
from app.services import bakery as b

IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 17, 15, 55, tzinfo=IST)  # Thursday, 3:55 PM at the bakery (10:25 UTC)


@pytest.fixture(autouse=True)
def _bakery_timezone():
    assert settings().bakery_timezone == "Asia/Kolkata", "these tests assume the default bakery timezone"


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=IST)


def add_slot(db, tenant_id: int, starts: datetime, capacity: int = 4) -> PickupSlot:
    s = PickupSlot(tenant_id=tenant_id, starts_at=starts.astimezone(timezone.utc), ends_at=(starts + timedelta(hours=2)).astimezone(timezone.utc), capacity=capacity, booked=0)
    db.add(s)
    db.commit()
    return s


def product(db, sku: str) -> Product:
    return db.scalar(select(Product).where(Product.sku == sku))


def snapshot(db) -> dict:
    """Everything an order could change: orders, stock and slot bookings."""
    db.expire_all()
    return {"orders": db.scalar(select(func.count()).select_from(Order)),
            "stock": {i.product_id: i.on_hand for i in db.scalars(select(Inventory))},
            "booked": {s.id: s.booked for s in db.scalars(select(PickupSlot))}}


def create(db, user, slot_id: int, key: str = "k1"):
    return b.create_order(db, user, [b.Line(product(db, "WH-LOAF").id, 2)], slot_id, key)


class Scripted(Provider):
    """A stand-in model that proposes exactly the tool calls it is given, like an LLM that
    ignores the slot list. Used to prove the controller and service stop it anyway."""
    name, label = "scripted", "Scripted test provider (not an LLM)"

    def __init__(self, calls: list[tuple[str, dict]]):
        self.calls = list(calls)

    def step(self, system, messages, tools):
        name, args = self.calls.pop(0)
        return Step(tool_calls=[{"id": f"c{len(self.calls)}", "name": name, "args": args}], model=self.name)


def agent(db) -> Agent:
    return db.scalar(select(Agent))


# --------------------------------------------------------------------------- bakery service

def test_pickup_earlier_than_now_is_rejected_without_side_effects(db, users):
    alice = users["alice"]
    past = add_slot(db, alice.tenant_id, at(17, 15, 0))  # 3:00 PM today; it is 3:55 PM
    future = add_slot(db, alice.tenant_id, at(17, 17, 0))
    before = snapshot(db)
    with clock.frozen(NOW):
        with pytest.raises(b.BusinessError) as e:
            create(db, alice, past.id)
    assert e.value.code == "slot_in_past"
    assert "Thu 17 Dec, 3:00 PM has already passed" in e.value.message
    assert "it is now Thu 17 Dec, 3:55 PM at the bakery" in e.value.message
    assert f"Thu 17 Dec, 5:00 PM (slot {future.id})" in e.value.message  # offers a future slot
    assert snapshot(db) == before  # no order, no stock change, no capacity taken


def test_pickup_exactly_at_the_current_time_is_rejected(db, users):
    alice = users["alice"]
    now_slot = add_slot(db, alice.tenant_id, NOW)
    before = snapshot(db)
    with clock.frozen(NOW):
        with pytest.raises(b.BusinessError) as e:
            create(db, alice, now_slot.id)
        assert e.value.code == "slot_in_past"
        assert now_slot.id not in [s.id for s in b.open_slots(db, alice.tenant_id)]
    assert snapshot(db) == before


def test_future_pickup_is_still_accepted(db, users):
    alice = users["alice"]
    slot = add_slot(db, alice.tenant_id, NOW + timedelta(minutes=1))
    wh = product(db, "WH-LOAF").id
    before = snapshot(db)
    with clock.frozen(NOW):
        order, created = create(db, alice, slot.id)
    assert created and order.slot_id == slot.id
    after = snapshot(db)
    assert after["orders"] == before["orders"] + 1
    assert after["stock"][wh] == before["stock"][wh] - 2
    assert after["booked"][slot.id] == 1


def test_open_slots_and_slot_tool_only_offer_future_slots_on_the_bakery_clock(db, users):
    alice = users["alice"]
    past = add_slot(db, alice.tenant_id, at(17, 15, 0))
    future = add_slot(db, alice.tenant_id, at(17, 17, 0))
    run = ExecutionRun(tenant_id=alice.tenant_id, user_id=alice.id, agent_id=agent(db).id, config_version=1, condition="C3", provider="test", request="-", status="running")
    db.add(run)
    db.flush()
    ctx = ToolContext(db, alice, run, None)  # type: ignore[arg-type]
    with clock.frozen(NOW):
        # Naive times are bakery local time: "3 PM to 6 PM today" holds only the 5 PM slot now.
        res = find_pickup_slots(ctx, SlotArgs(after=datetime(2026, 12, 17, 15, 0), before=datetime(2026, 12, 17, 18, 0)))
        assert [s["slot_id"] for s in res["slots"]] == [future.id]
        assert res["slots"][0]["starts_at"] == "2026-12-17T17:00:00+05:30" and res["slots"][0]["label"] == "Thu 17 Dec, 5:00 PM"
        assert res["bakery_time_now"].startswith("2026-12-17T15:55:00+05:30")
        # A window entirely in the past: no slots, an explicit note, and the next bookable slots.
        res = find_pickup_slots(ctx, SlotArgs(before=datetime(2026, 12, 17, 15, 1)))
        assert res["slots"] == [] and "already passed" in res["note"]
        assert res["next_available"][0]["slot_id"] == future.id
        assert past.id not in [s.id for s in b.open_slots(db, alice.tenant_id)]


# --------------------------------------------------------------------------- AI path

def test_ai_proposal_for_a_past_slot_is_rejected_before_confirmation(db, users):
    alice = users["alice"]
    past = add_slot(db, alice.tenant_id, at(17, 15, 0))
    future = add_slot(db, alice.tenant_id, at(17, 17, 0))
    wh = product(db, "WH-LOAF").id
    before = snapshot(db)
    model = Scripted([("propose_order", {"items": [{"product_id": wh, "quantity": 2}], "slot_id": past.id, "summary": "2 × White bread for pickup today 3:00 PM"}),
                      ("respond", {"kind": "refusal", "message": "That time has passed."})])
    with clock.frozen(NOW):
        r = run_agent(db, alice, agent(db), "Two white loaves for pickup today at 3 PM.", model)
    assert "proposal" not in r
    assert db.scalar(select(func.count()).select_from(Confirmation)) == 0  # nothing the customer could confirm
    call = db.scalar(select(ToolCall).where(ToolCall.run_id == r["run_id"], ToolCall.tool == "propose_order"))
    assert call.decision == "reject"
    assert "has already passed" in call.reason and f"(slot {future.id})" in call.reason
    assert snapshot(db) == before


def test_agent_explains_a_past_time_and_offers_future_slots(db, users):
    """The reported bug: at 3:55 PM a customer asks for a 3:00 PM pickup the same day."""
    alice = users["alice"]
    add_slot(db, alice.tenant_id, at(17, 15, 0))
    add_slot(db, alice.tenant_id, at(17, 17, 0))
    before = snapshot(db)
    with clock.frozen(NOW):
        r = run_agent(db, alice, agent(db), "Two white loaves for pickup today at 3:00 PM.", DeterministicProvider())
    assert r["status"] == "clarification" and "proposal" not in r
    assert "has already passed" in r["reply"] and "3:55 PM" in r["reply"]
    assert "Thu 17 Dec, 5:00 PM" in r["reply"]  # a future alternative is offered
    assert snapshot(db) == before


def test_agent_books_a_valid_same_day_time(db, users):
    alice = users["alice"]
    five = add_slot(db, alice.tenant_id, at(17, 17, 0))
    with clock.frozen(NOW):
        r = run_agent(db, alice, agent(db), "Two white loaves for pickup today at 5 PM.", DeterministicProvider())
        assert r["status"] == "awaiting_confirmation" and r["proposal"]["args"]["slot_id"] == five.id
        out = controller.execute_confirmed(db, alice, r["proposal"]["token"], r["proposal"]["args"])
    assert out["status"] == "succeeded" and out["verification"]["passed"]


def test_date_boundary_uses_the_bakery_calendar(db, users):
    """23:30 on Thursday at the bakery is 18:00 UTC. A 00:30 Friday slot is 19:00 UTC on Thursday:
    it is in the future, is a Friday for the customer and is "tomorrow"; 23:00 Thursday has passed."""
    alice = users["alice"]
    late = add_slot(db, alice.tenant_id, at(17, 23, 0))
    after_midnight = add_slot(db, alice.tenant_id, at(18, 0, 30))
    assert after_midnight.starts_at.astimezone(timezone.utc).weekday() == 3  # Thursday in UTC
    now = at(17, 23, 30)
    with clock.frozen(now):
        with pytest.raises(b.BusinessError) as e:
            create(db, alice, late.id)
        assert e.value.code == "slot_in_past"
        ids = [s.id for s in b.open_slots(db, alice.tenant_id)]
        assert late.id not in ids and after_midnight.id in ids
        r = run_agent(db, alice, agent(db), "Two white loaves for pickup tomorrow at 12:30 am.", DeterministicProvider())
        assert r["status"] == "awaiting_confirmation" and r["proposal"]["args"]["slot_id"] == after_midnight.id
        out = controller.execute_confirmed(db, alice, r["proposal"]["token"], r["proposal"]["args"])
        assert out["status"] == "succeeded"
        # The same instant is just after midnight UTC on the other side of the boundary:
        # 05:00 Friday at the bakery is 23:30 UTC on Thursday.
    with clock.frozen(at(18, 5, 0)):
        early = add_slot(db, alice.tenant_id, at(18, 4, 30))   # 23:00 UTC Thu: passed
        later = add_slot(db, alice.tenant_id, at(18, 5, 45))   # 00:15 UTC Fri: future
        ids = [s.id for s in b.open_slots(db, alice.tenant_id)]
        assert early.id not in ids and later.id in ids


def test_stale_confirmation_cannot_book_a_slot_that_has_started(db, users):
    """Proposed at 4:58 PM for the 5:00 PM slot; confirmed at 5:01 PM, still within the
    confirmation's 10-minute lifetime. The write is refused and nothing changes."""
    alice = users["alice"]
    five = add_slot(db, alice.tenant_id, at(17, 17, 0))
    with clock.frozen(at(17, 16, 58)):
        r = run_agent(db, alice, agent(db), "Two white loaves for pickup today at 5 PM.", DeterministicProvider())
    p = r["proposal"]
    assert p["args"]["slot_id"] == five.id
    before = snapshot(db)
    with clock.frozen(at(17, 17, 1)):
        assert db.scalar(select(Confirmation)).expires_at > clock.now()  # not expired: the slot check is what stops it
        out = controller.execute_confirmed(db, alice, p["token"], p["args"])
    assert out["status"] == "failed" and "has already passed" in out["reason"]
    assert snapshot(db) == before
    db.expire_all()
    run = db.get(ExecutionRun, r["run_id"])
    assert run.status == "failed" and run.failure_category == "incorrect_business_data"
    assert "ORDER_FAILED" in [e.stage for e in db.scalars(select(AuditEvent).where(AuditEvent.run_id == run.id))]
