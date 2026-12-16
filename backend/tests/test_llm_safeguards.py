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
