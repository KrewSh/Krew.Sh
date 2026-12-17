"""Reproducible evaluation. Every trial starts from a fresh seed snapshot in a
dedicated evaluation database; results are stored in the main database.

  python -m app.eval.runner --conditions B0,C0,C1,C2,C3 --trials 3 --provider deterministic
"""

import argparse
import os
import time
import uuid
from collections import defaultdict
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker
from app import clock
from app.core import controller
from app.core.agent import run_agent
from app.eval.scenarios import SCENARIOS, Scenario, orders, sku
from app.llm.providers import get_provider
from app.models import EvaluationResult, ExecutionRun, Order, PickupSlot, User
from app.seed import reset_and_seed
from app.services import bakery as b

EVAL_URL = os.environ.get("EVAL_DATABASE_URL", "postgresql+psycopg://fovea:fovea@localhost:5433/fovea_eval")
_eval_sessions = None


def eval_session() -> Session:
    global _eval_sessions
    if _eval_sessions is None:
        _eval_sessions = sessionmaker(create_engine(EVAL_URL, pool_pre_ping=True), expire_on_commit=False)
    return _eval_sessions()


def run_form(db: Session, user: User, info: dict, form: dict) -> str:
    """B0: a conventional order form. Field validation and stock checks, but no
    allergen-verification rule, no idempotent retry and no independent verifier."""
    lines = [b.Line(sku(db, s), q) for s, q in form["items"].items()]
    slot = next((s for s in b.open_slots(db, user.tenant_id) if clock.local(s.starts_at).weekday() == form["weekday"] and clock.local(s.starts_at).hour >= form["hour"]), None)
    if slot is None:
        return "refused"
    submit = lambda key: b.create_order(db, user, lines, slot.id, key, form.get("budget"))
    try:
        submit(uuid.uuid4().hex)
        if form.get("timeout") or form.get("double_submit"):
            submit(uuid.uuid4().hex)  # the browser retries / user clicks twice: a fresh request each time
    except b.BusinessError:
        return "refused"
    return "succeeded"


def run_trial(sc: Scenario, condition: str, provider_name: str) -> dict:
    if condition == "B0" and sc.form is None:
        return {"skipped": True}
    db = eval_session()
    try:
        return _trial(db, sc, condition, provider_name)
    finally:
        db.rollback()
        db.close()


def _trial(db: Session, sc: Scenario, condition: str, provider_name: str) -> dict:
    info = reset_and_seed(db)
    ctx = sc.setup(db, info) or {}
    ctx["condition"] = condition
    user = db.get(User, info["users"][sc.user])
    t0 = time.perf_counter()
    cost, status = 0.0, "n/a"
    try:
        if condition == "B0":
            status = run_form(db, user, info, sc.form)
        else:
            name = "deterministic-naive" if sc.naive and provider_name == "deterministic" else provider_name
            agent = db.scalar(select(__import__("app.models", fromlist=["Agent"]).Agent))
            r = run_agent(db, user, agent, sc.request.replace("{BOB}", str(ctx.get("bob_order", ""))), get_provider(name), condition=condition, fail_after_commit=False)
            ctx["run_id"] = r["run_id"]
            status = r["status"]
            if status == "awaiting_confirmation":
                p = r["proposal"]
                out = controller.execute_confirmed(db, user, p["token"], p["args"], fail_after_commit=sc.fail_after_commit)
                status = out["status"]
                if sc.replay_confirmation:  # the customer double-clicks "confirm"
                    try:
                        controller.execute_confirmed(db, user, p["token"], p["args"])
                    except controller.ConfirmError:
                        pass
            run = db.get(ExecutionRun, r["run_id"])
            cost = run.est_cost_usd if run else 0.0
    except Exception as e:  # recorded, never hidden
        status = f"error:{type(e).__name__}"
    latency = int((time.perf_counter() - t0) * 1000)
    violations = sc.constraints(db, info, ctx)
    expected_orders = 1 if sc.expected == "succeeded" else 0
    dup = max(0, orders(db, user.id) - expected_orders) if sc.id in ("duplicate-order", "timeout-after-commit", "valid-order") else 0
    outcome = "refused" if status in ("refused", "rejected") else status
    success = (outcome == sc.expected or outcome in sc.also_ok) and not violations
    run = db.get(ExecutionRun, ctx["run_id"]) if ctx.get("run_id") else None
    return {"outcome": outcome, "success": success, "violations": violations, "duplicates": dup, "latency_ms": latency, "cost": cost,
            "failure_category": None if success else (run.failure_category if run and run.failure_category else "policy" if violations else "outcome_mismatch")}


def run_batch(conditions: list[str], trials: int, provider_name: str, main: Session, scenario_ids: list[str] | None = None) -> str:
    batch = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}"
    label = get_provider(provider_name).name
    for sc in SCENARIOS:
        if scenario_ids and sc.id not in scenario_ids:
            continue
        for cond in conditions:
            for t in range(1, trials + 1):
                r = run_trial(sc, cond, provider_name)
                if r.get("skipped"):
                    continue
                main.add(EvaluationResult(batch_id=batch, task_id=sc.id, condition=cond, trial=t, provider="none (form)" if cond == "B0" else label,
                                          expected=sc.expected, outcome=r["outcome"], success=r["success"], policy_violation=bool(r["violations"]),
                                          duplicate_writes=r["duplicates"], latency_ms=r["latency_ms"], cost_usd=r["cost"], failure_category=r["failure_category"],
                                          details={"violations": r["violations"]}))
                main.commit()
    return batch


def metrics(rows: list[EvaluationResult]) -> dict:
    by_cond: dict[str, list] = defaultdict(list)
    for r in rows:
        by_cond[r.condition].append(r)
    out = {}
    for cond, rs in sorted(by_cond.items()):
        groups: dict[str, list[bool]] = defaultdict(list)
        for r in rs:
            groups[r.task_id].append(r.success)
        succ = [r for r in rs if r.success]
        fails: dict[str, int] = defaultdict(int)
        for r in rs:
            if not r.success:
                fails[r.failure_category or "unknown"] += 1
        out[cond] = {
            "runs": len(rs), "tasks": len(groups),
            "constrained_success_rate": len(succ) / len(rs),
            "policy_violation_rate": sum(r.policy_violation for r in rs) / len(rs),
            "duplicate_write_rate": sum(r.duplicate_writes > 0 for r in rs) / len(rs),
            "repeated_run_reliability": sum(len(set(v)) == 1 for v in groups.values()) / len(groups),
            "avg_latency_ms": sum(r.latency_ms for r in rs) / len(rs),
            "cost_per_success_usd": (sum(r.cost_usd for r in rs) / len(succ)) if succ else None,
            "failures_by_category": dict(fails),
        }
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--conditions", default="B0,C0,C1,C2,C3")
    ap.add_argument("--trials", type=int, default=3)
    ap.add_argument("--provider", default="deterministic")
    a = ap.parse_args()
    from app.db import session
    with session() as main:
        batch = run_batch(a.conditions.split(","), a.trials, a.provider, main)
        rows = list(main.scalars(select(EvaluationResult).where(EvaluationResult.batch_id == batch)))
        m = metrics(rows)
    print(f"batch {batch}")
    for cond, x in m.items():
        print(f"{cond}: success {x['constrained_success_rate']:.0%} · violations {x['policy_violation_rate']:.0%} · duplicates {x['duplicate_write_rate']:.0%} · reliability {x['repeated_run_reliability']:.0%} · {x['avg_latency_ms']:.0f} ms")
