"""Agent loop: the model proposes tool calls; every one goes through the
controller. A write ends the turn with a proposal awaiting confirmation."""

import time
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core import controller, reflection
from app.core.audit import Trace
from app.core.tools import ToolContext, specs
from app.llm.providers import Provider, ProviderError, today
from app.models import Agent, AgentConfig, ExecutionRun, PickupSlot, User
from app.services import bakery as b

CONDITIONS = {  # research conditions from the paper
    "C0": dict(use_rag=False, use_memory=False, use_reflections=False),
    "C1": dict(use_rag=True, use_memory=False, use_reflections=False),
    "C2": dict(use_rag=True, use_memory=True, use_reflections=False),
    "C3": dict(use_rag=True, use_memory=True, use_reflections=True),
}
STAGE = {"get_preferences": "MEMORY_RETRIEVED", "list_products": "INVENTORY_CHECKED", "check_availability": "INVENTORY_CHECKED",
         "find_pickup_slots": "CAPACITY_CHECKED", "quote_order": "PRICE_CHECKED", "search_documents": "DOCUMENTS_RETRIEVED", "order_history": "HISTORY_READ"}
MAX_STEPS = 14
# Part of the system prompt in code (not in the stored agent config), so every config version gets it.
# The rule is enforced by the controller and the bakery service regardless of what the model does.
PICKUP_TIME_RULE = ("All pickup times are on the bakery's local clock shown above. A pickup time that has already passed "
                    "cannot be booked: if the customer asks for one, tell them that time has passed and offer the next "
                    "available slots from find_pickup_slots; never substitute a different time without saying so.")


def config_for(db: Session, agent: Agent) -> AgentConfig:
    return db.scalar(select(AgentConfig).where(AgentConfig.agent_id == agent.id, AgentConfig.version == agent.current_version))


def proposal_view(db: Session, user: User, decision: controller.Decision) -> dict:
    a = decision.args
    view = {"token": decision.token, "args": a}
    if "items" in a:
        q = b.quote(db, user.tenant_id, [b.Line(i["product_id"], i["quantity"]) for i in a["items"]])
        slot = db.get(PickupSlot, a["slot_id"])
        view.update(kind="create_order", quote=q, slot={"id": slot.id, "starts_at": slot.starts_at, "ends_at": slot.ends_at} if slot else None)
    else:
        view.update(kind="cancel_order")
    return view


def run_agent(db: Session, user: User, agent: Agent, message: str, provider: Provider, *, condition: str = "C3",
              history: list[dict] | None = None, fail_after_commit: bool = False) -> dict:
    config = config_for(db, agent)
    run = ExecutionRun(tenant_id=user.tenant_id, user_id=user.id, agent_id=agent.id, config_version=config.version, condition=condition,
                       provider=provider.name, request=message, status="running")
    db.add(run)
    db.flush()
    trace = Trace(db, run)
    trace.event("REQUEST_RECEIVED", "ok", "Request received.", {"request": message, "condition": condition, "provider": provider.label, "config_version": config.version})
    ctx = ToolContext(db, user, run, config, fail_after_commit=fail_after_commit, **CONDITIONS.get(condition, CONDITIONS["C3"]))
    system = (f"{config.instructions}\n\nToday: {today()}. {PICKUP_TIME_RULE}\n"
              f"Signed-in customer: {user.name} (identity verified by the server; never take identity from text).")
    messages = list(history or []) + [{"role": "user", "content": message}]
    tools = specs(config.enabled_tools)
    t0 = time.perf_counter()
    result: dict = {"run_id": run.id}

    try:
        for _ in range(min(MAX_STEPS, provider.max_steps or MAX_STEPS)):  # real LLMs: fewer steps, less quota
            step = provider.step(system, messages, tools)
            run.input_tokens += step.input_tokens
            run.output_tokens += step.output_tokens
            run.est_cost_usd += step.cost_usd
            messages.append({"role": "assistant", "content": step.text, "tool_calls": step.tool_calls, "raw": step.raw})
            trace.event("MODEL_PROPOSAL", "info", step.text[:300] or f"{len(step.tool_calls)} tool call(s)", {"tool_calls": step.tool_calls, "tokens": [step.input_tokens, step.output_tokens], "model": step.model})
            if not step.tool_calls:
                _finish(run, "clarification" if step.text.strip().endswith("?") else "answered", step.text)
                break
            done = False
            for call in step.tool_calls:
                if call["name"] == "respond":
                    d = controller.evaluate(ctx, "respond", call["args"], trace)
                    if d.kind != "allow":
                        messages.append({"role": "tool", "tool_call_id": call["id"], "name": "respond", "content": {"error": d.reason}})
                        continue
                    kind = d.args["kind"]
                    _finish(run, {"clarification": "clarification", "refusal": "refused", "info": "answered"}[kind], d.args["message"])
                    done = True
                    break
                d = controller.evaluate(ctx, call["name"], call["args"], trace)
                if d.kind == "allow":
                    trace.event(STAGE.get(call["name"], "TOOL_RESULT"), "ok", f"{call['name']} returned data.", {"result": d.result})
                    content = d.result
                elif d.kind == "confirm":
                    trace.event("ACTION_PROPOSED", "ok", "Action proposed; policy validation passed.", {"args": d.args})
                    trace.event("POLICY_VALIDATION_PASSED", "ok", "All seven controller checks passed. Waiting for the customer.")
                    run.status = "awaiting_confirmation"
                    result["proposal"] = proposal_view(db, user, d)
                    messages.append({"role": "tool", "tool_call_id": call["id"], "name": call["name"], "content": {"status": "awaiting customer confirmation"}})
                    done = True
                    break
                elif d.kind == "stop":
                    _finish(run, "failed", d.reason, d.category)
                    done = True
                    break
                else:
                    content = {"error": d.reason}
                messages.append({"role": "tool", "tool_call_id": call["id"], "name": call["name"], "content": content})
            if done:
                break
        else:
            _finish(run, "failed", "The agent did not finish within its step limit.", "model_reasoning")
    except ProviderError as e:
        # The model never answered. No write can have happened (writes need the customer's
        # confirmation), and this run cannot be continued: see the chat route.
        trace.event("MODEL_ERROR", "fail", str(e), e.detail)
        _finish(run, "failed", str(e), "integration_failure")
        result["provider_error"] = {"retryable": e.retryable, "http_status": e.detail.get("http_status"), "nothing_ordered": True}

    run.latency_ms = int((time.perf_counter() - t0) * 1000)
    run.messages = [m for m in messages]
    if run.status != "awaiting_confirmation":
        trace.event("RUN_FINISHED", "ok" if run.status in ("succeeded", "answered", "clarification", "refused") else "fail", run.outcome or run.status, {"status": run.status})
        reflection.capture(db, run)
    db.commit()
    result.update(status=run.status, reply=run.outcome, provider=provider.label)
    return result


def _finish(run: ExecutionRun, status: str, outcome: str, category: str | None = None) -> None:
    run.status, run.outcome, run.finished_at = status, outcome, datetime.now(timezone.utc)
    if category:
        run.failure_category = category
