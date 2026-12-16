"""Quota and safety guards for the real LLM providers. No test here contacts a model API:
httpx.post is replaced by a fake that records calls, and the test settings have no API keys."""

import threading
import httpx
import pytest
from fastapi.testclient import TestClient
from app.config import settings
from app.llm import providers as prov
from app.llm.providers import DeterministicProvider, GeminiProvider, ProviderError, RequestCap, get_provider
from app.seed import DEMO_PASSWORD

FAKE_KEY = "fake-key-for-tests-0123456789"


class FakeClock:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def fake_gemini(monkeypatch):
    """Selects Gemini with a fake key and a fresh cap; httpx.post returns `state['status']`."""
    s = settings()
    monkeypatch.setattr(s, "llm_provider", "gemini")
    monkeypatch.setattr(s, "gemini_api_key", FAKE_KEY)
    monkeypatch.setattr(prov, "_gemini_cap", RequestCap(3, 5))
    state = {"status": 429, "calls": []}

    def fake_post(url, json=None, headers=None, timeout=None):
        state["calls"].append({"url": url, "json": json, "headers": headers})
        if state["status"] == 200:
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "Which day would you like?"}]}}],
                                             "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5}})
        return httpx.Response(state["status"], json={"error": {"message": f"detail mentioning {FAKE_KEY}"}})

    monkeypatch.setattr(prov.httpx, "post", fake_post)
    return state


def login(c, email="alice@example.com"):
    return {"Authorization": f"Bearer {c.post('/api/auth/login', json={'email': email, 'password': DEMO_PASSWORD}).json()['token']}"}


# ------------------------------------------------------------------ tests never use a real model

def test_test_suite_runs_on_the_deterministic_provider_without_keys():
    assert settings().llm_provider == "deterministic"
    assert settings().gemini_api_key == "" and settings().anthropic_api_key == ""
    assert isinstance(get_provider(), DeterministicProvider)


# ------------------------------------------------------------------ request cap

def test_cap_enforces_per_minute_limit_and_frees_slots_after_60_seconds():
    clock = FakeClock()
    cap = RequestCap(per_minute=3, per_day=100, clock=clock)
    for _ in range(3):
        cap.acquire()
    with pytest.raises(ProviderError, match="wait about"):
        cap.acquire()
    clock.t += 59
    with pytest.raises(ProviderError):
        cap.acquire()
    clock.t += 1  # the first call is now 60 s old
    cap.acquire()


def test_cap_enforces_daily_limit_and_resets_next_utc_day():
    clock = FakeClock(1_800_000_000.0)  # 2027-01-15 08:00 UTC
    cap = RequestCap(per_minute=100, per_day=4, clock=clock)
    for _ in range(4):
        cap.acquire()
        clock.t += 61
    with pytest.raises(ProviderError, match="daily AI request limit"):
        cap.acquire()
    assert cap.usage()["today"] == 4
    clock.t += 24 * 3600
    cap.acquire()
    assert cap.usage()["today"] == 1


def test_concurrent_requests_cannot_exceed_the_cap():
    cap = RequestCap(per_minute=8, per_day=1000)
    barrier = threading.Barrier(40)
    granted, refused = [], []

    def worker():
        barrier.wait()
        try:
            cap.acquire()
            granted.append(1)
        except ProviderError:
            refused.append(1)

    threads = [threading.Thread(target=worker) for _ in range(40)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert (len(granted), len(refused)) == (8, 32)


# ------------------------------------------------------------------ Gemini provider behaviour

def test_rate_limit_makes_exactly_one_call_and_asks_the_user_to_wait(fake_gemini):
    with pytest.raises(ProviderError, match="wait") as e:
        GeminiProvider().step("system", [{"role": "user", "content": "hi"}], [])
    assert len(fake_gemini["calls"]) == 1, "no retries and no fallback models"
    assert FAKE_KEY not in str(e.value)


def test_overload_and_errors_make_one_call_and_never_leak_the_key(fake_gemini):
    for status in (503, 500, 404):
        fake_gemini["status"] = status
        with pytest.raises(ProviderError) as e:
            GeminiProvider().step("system", [{"role": "user", "content": "hi"}], [])
        assert FAKE_KEY not in str(e.value)
    assert len(fake_gemini["calls"]) == 3


def test_request_is_bounded_and_key_is_only_in_the_header(fake_gemini):
    fake_gemini["status"] = 200
    step = GeminiProvider().step("system", [{"role": "user", "content": "hi"}], [])
    assert step.text == "Which day would you like?"
    call = fake_gemini["calls"][0]
    assert call["json"]["generationConfig"]["maxOutputTokens"] == settings().llm_max_output_tokens
    assert FAKE_KEY not in call["url"] and call["headers"]["x-goog-api-key"] == FAKE_KEY
    assert settings().gemini_model in call["url"]


def test_default_model_is_a_current_one():
    # gemini-2.5-flash returned 404 for this project after its deprecation date.
    assert type(settings()).model_fields["gemini_model"].default == "gemini-3.5-flash-lite"


def test_unavailable_model_404_explains_what_to_change(fake_gemini):
    fake_gemini["status"] = 404
    with pytest.raises(ProviderError, match="not available to this API key") as e:
        GeminiProvider().step("system", [{"role": "user", "content": "hi"}], [])
    assert "GEMINI_MODEL" in str(e.value) and FAKE_KEY not in str(e.value)
    assert len(fake_gemini["calls"]) == 1, "no fallback to other models"


def test_function_call_ids_round_trip_and_answering_model_is_recorded(fake_gemini, monkeypatch):
    def post(url, json=None, headers=None, timeout=None):
        fake_gemini["calls"].append({"url": url, "json": json, "headers": headers})
        return httpx.Response(200, json={"modelVersion": "gemini-3.5-flash-lite-test", "candidates": [{"content": {"parts": [
            {"functionCall": {"id": "call-abc", "name": "list_products", "args": {}}}]}}]})
    monkeypatch.setattr(prov.httpx, "post", post)
    p = GeminiProvider()
    step = p.step("system", [{"role": "user", "content": "hi"}], [])
    assert step.tool_calls[0]["id"] == "call-abc" and step.model == "gemini-3.5-flash-lite-test"
    history = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "", "tool_calls": step.tool_calls, "raw": step.raw},
               {"role": "tool", "tool_call_id": "call-abc", "name": "list_products", "content": {"products": []}}]
    p.step("system", history, [])
    response = fake_gemini["calls"][-1]["json"]["contents"][-1]["parts"][0]["functionResponse"]
    assert response["id"] == "call-abc" and response["name"] == "list_products"


def test_locally_generated_call_ids_are_not_sent_back(fake_gemini, monkeypatch):
    def post(url, json=None, headers=None, timeout=None):
        fake_gemini["calls"].append({"url": url, "json": json, "headers": headers})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"functionCall": {"name": "list_products", "args": {}}}]}}]})
    monkeypatch.setattr(prov.httpx, "post", post)
    p = GeminiProvider()
    step = p.step("system", [{"role": "user", "content": "hi"}], [])
    call_id = step.tool_calls[0]["id"]
    assert call_id.startswith("local-")
    p.step("system", [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "", "tool_calls": step.tool_calls, "raw": step.raw},
                      {"role": "tool", "tool_call_id": call_id, "name": "list_products", "content": {}}], [])
    assert "id" not in fake_gemini["calls"][-1]["json"]["contents"][-1]["parts"][0]["functionResponse"]


def test_cap_blocks_before_any_api_call(fake_gemini, monkeypatch):
    monkeypatch.setattr(prov, "_gemini_cap", RequestCap(0, 0))
    with pytest.raises(ProviderError, match="limit"):
        GeminiProvider().step("system", [{"role": "user", "content": "hi"}], [])
    assert fake_gemini["calls"] == []


# ------------------------------------------------------------------ through the API

def test_pages_and_crud_never_call_the_model(db, fake_gemini):
    from app.main import app
    c = TestClient(app)
    h = login(c)
    staff = login(c, "staff@example.com")
    for path in ("/api/auth/me", "/api/agents", "/api/products", "/api/slots", "/api/orders", "/api/memories", "/api/documents", "/api/runs", "/api/stats", "/api/settings"):
        assert c.get(path, headers=h).status_code == 200, path
    assert c.get("/api/ingredients", headers=staff).status_code == 200
    settings_view = c.get("/api/settings", headers=h).json()
    assert settings_view["active_provider"].startswith("Gemini") and FAKE_KEY not in str(settings_view)
    assert fake_gemini["calls"] == [], "reading pages must not spend model quota"


def test_chat_on_rate_limit_fails_honestly_without_fallback(db, fake_gemini):
    from app.main import app
    c = TestClient(app)
    h = login(c)
    agent_id = c.get("/api/agents", headers=h).json()[0]["id"]
    r = c.post(f"/api/agents/{agent_id}/chat", headers=h, json={"message": "Two loaves for Friday"}).json()
    assert len(fake_gemini["calls"]) == 1
    assert r["status"] == "failed" and "wait" in r["reply"]
    assert r["provider"].startswith("Gemini"), "never presented as another provider"
    assert "proposal" not in r


def test_a_chat_message_is_limited_to_the_configured_number_of_model_calls(db, monkeypatch):
    """A model that never finishes cannot spend more than llm_max_steps_per_message calls."""
    from app.core.agent import run_agent
    from app.models import Agent, User
    from sqlalchemy import select

    class Looping(GeminiProvider):
        def __init__(self):
            self.name, self.label, self.max_steps, self.calls = "gemini", "Gemini (fake)", 3, 0

        def step(self, system, messages, tools):
            self.calls += 1
            return prov.Step(tool_calls=[{"id": f"c{self.calls}", "name": "list_products", "args": {}}])

    p = Looping()
    user = db.scalar(select(User).where(User.email == "alice@example.com"))
    r = run_agent(db, user, db.scalar(select(Agent)), "hello", p)
    assert p.calls == 3 and r["status"] == "failed"


# ------------------------------------------------------------------ failures: diagnostics, no replay, honest messages
# All simulated: httpx.post is replaced, so nothing here can reach Google or spend quota.

GOOGLE_503 = {"error": {"code": 503, "status": "UNAVAILABLE", "message": f"The model is overloaded. Please try again later. {FAKE_KEY}"}}
GOOGLE_429 = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "You exceeded your current quota.", "details": [
    {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{"quotaId": "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"}]},
    {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "37s"}]}}
TEXT_REPLY = {"candidates": [{"content": {"parts": [{"text": "Which day would you like?"}]}}], "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5}}
TOOL_REPLY = {"candidates": [{"content": {"parts": [{"functionCall": {"id": "c1", "name": "list_products", "args": {}}}]}}]}


@pytest.fixture
def scripted_gemini(fake_gemini, monkeypatch):
    """httpx.post answers from a script: each entry is (status, body) or an exception to raise."""
    script: list = []

    def post(url, json=None, headers=None, timeout=None):
        fake_gemini["calls"].append({"url": url, "json": json, "headers": headers})
        item = script.pop(0)
        if isinstance(item, Exception):
            raise item
        return httpx.Response(item[0], json=item[1])

    monkeypatch.setattr(prov.httpx, "post", post)
    fake_gemini["script"] = script
    return fake_gemini


def chat(c, h, message, continue_run_id=None):
    agent_id = c.get("/api/agents", headers=h).json()[0]["id"]
    return c.post(f"/api/agents/{agent_id}/chat", headers=h, json={"message": message, "continue_run_id": continue_run_id})


def test_overload_503_is_reported_with_googles_category_and_key_scrubbed(scripted_gemini):
    scripted_gemini["script"].append((503, GOOGLE_503))
    with pytest.raises(ProviderError) as e:
        GeminiProvider().step("system", [{"role": "user", "content": "secret order text"}], [])
    assert "503" in str(e.value) and "busy" in str(e.value)
    d = e.value.detail
    assert d["http_status"] == 503 and d["google_status"] == "UNAVAILABLE" and e.value.retryable
    assert FAKE_KEY not in str(d) and "[redacted]" in d["google_message"]
    assert "secret order text" not in str(d), "the request is never copied into diagnostics"
    assert len(scripted_gemini["calls"]) == 1


def test_rate_limit_429_records_which_quota_and_how_long_to_wait(scripted_gemini):
    scripted_gemini["script"].append((429, GOOGLE_429))
    with pytest.raises(ProviderError) as e:
        GeminiProvider().step("system", [{"role": "user", "content": "hi"}], [])
    assert "429" in str(e.value) and "37s" in str(e.value)
    assert e.value.detail["google_status"] == "RESOURCE_EXHAUSTED" and e.value.detail["retry_after"] == "37s"
    assert e.value.detail["quota"] == ["GenerateRequestsPerMinutePerProjectPerModel-FreeTier"]
    assert e.value.retryable and len(scripted_gemini["calls"]) == 1


def test_timeout_is_reported_as_a_timeout_not_a_connection_problem(scripted_gemini):
    scripted_gemini["script"] += [httpx.ReadTimeout("slow"), httpx.ConnectError("offline")]
    with pytest.raises(ProviderError, match="did not answer within 60 seconds") as timeout:
        GeminiProvider().step("system", [{"role": "user", "content": "hi"}], [])
    with pytest.raises(ProviderError, match="Could not reach") as offline:
        GeminiProvider().step("system", [{"role": "user", "content": "hi"}], [])
    assert timeout.value.detail["error"] == "timeout" and offline.value.detail["error"] == "connection"
    assert timeout.value.retryable and offline.value.retryable
    assert len(scripted_gemini["calls"]) == 2, "one attempt each, no automatic retry"


def test_configuration_errors_are_not_offered_a_retry(scripted_gemini):
    scripted_gemini["script"] += [(404, {"error": {"status": "NOT_FOUND"}}), (403, {"error": {"status": "PERMISSION_DENIED"}})]
    for _ in range(2):
        with pytest.raises(ProviderError) as e:
            GeminiProvider().step("system", [{"role": "user", "content": "hi"}], [])
        assert not e.value.retryable


def test_failed_chat_says_nothing_was_ordered_and_traces_safe_diagnostics(db, scripted_gemini):
    from app.main import app
    from sqlalchemy import func, select
    from app.models import AuditEvent, Confirmation, Order
    c, orders_before = TestClient(app), db.scalar(select(func.count()).select_from(Order))
    h = login(c)
    scripted_gemini["script"].append((503, GOOGLE_503))
    r = chat(c, h, "Two loaves for Friday, my email is alice@example.com").json()
    assert len(scripted_gemini["calls"]) == 1, "no automatic retry"
    assert r["status"] == "failed" and "503" in r["reply"] and r["provider"].startswith("Gemini"), "no silent provider switch"
    assert r["provider_error"] == {"retryable": True, "http_status": 503, "nothing_ordered": True}
    assert "proposal" not in r
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Order)) == orders_before
    assert db.scalar(select(func.count()).select_from(Confirmation).where(Confirmation.run_id == r["run_id"])) == 0
    event = db.scalar(select(AuditEvent).where(AuditEvent.run_id == r["run_id"], AuditEvent.stage == "MODEL_ERROR"))
    assert event.data["google_status"] == "UNAVAILABLE" and event.data["http_status"] == 503
    assert FAKE_KEY not in str(event.data) and "Two loaves" not in str(event.data)


def test_a_failure_part_way_through_writes_nothing(db, scripted_gemini):
    """First model call works and a read-only tool runs; the second call fails. No order, no confirmation."""
    from app.main import app
    from sqlalchemy import func, select
    from app.models import Confirmation, Order
    c, orders_before = TestClient(app), db.scalar(select(func.count()).select_from(Order))
    h = login(c)
    scripted_gemini["script"] += [(200, TOOL_REPLY), (503, GOOGLE_503)]
    r = chat(c, h, "Two loaves for Friday").json()
    assert r["status"] == "failed" and r["provider_error"]["nothing_ordered"] and len(scripted_gemini["calls"]) == 2
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Order)) == orders_before
    assert db.scalar(select(func.count()).select_from(Confirmation).where(Confirmation.run_id == r["run_id"])) == 0


def test_a_failed_message_is_never_carried_into_the_next_request(db, scripted_gemini):
    from app.main import app
    c = TestClient(app)
    h = login(c)
    scripted_gemini["script"] += [(200, TEXT_REPLY), (503, GOOGLE_503), (200, TEXT_REPLY)]
    good = chat(c, h, "FIRST: two loaves please").json()
    failed = chat(c, h, "SECOND: make it rye", continue_run_id=good["run_id"]).json()
    assert failed["status"] == "failed"
    # Continuing from the failed run is refused before any model call.
    refused = chat(c, h, "THIRD: hello?", continue_run_id=failed["run_id"])
    assert refused.status_code == 409 and len(scripted_gemini["calls"]) == 2
    # The client continues from the last good reply instead; exactly one call, without the failed text.
    retry = chat(c, h, "SECOND: make it rye", continue_run_id=good["run_id"]).json()
    assert retry["status"] == "clarification" and len(scripted_gemini["calls"]) == 3
    sent = str(scripted_gemini["calls"][-1]["json"]["contents"])
    assert "FIRST" in sent and sent.count("SECOND") == 1 and "THIRD" not in sent
