"""LLM provider abstraction. Messages use a neutral format:
  {"role": "user", "content": str}
  {"role": "assistant", "content": str, "tool_calls": [{"id", "name", "args"}], "raw": provider-native blocks}
  {"role": "tool", "tool_call_id", "name", "content": dict}
Providers only *propose*; nothing here can execute a tool."""

import json
import re
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import httpx
from app import clock
from app.config import settings
from app.money import inr


@dataclass
class Step:
    text: str = ""
    tool_calls: list[dict] = field(default_factory=list)
    raw: list | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    model: str = ""


class ProviderError(Exception):
    """A model call failed before the model could answer. `detail` holds safe diagnostics for the
    trace (who failed, HTTP status, the provider's error category and a short cleaned message). It
    never contains the API key or the request (prompt, history, tool results)."""

    def __init__(self, message: str, detail: dict | None = None):
        super().__init__(message)
        self.detail = detail or {}

    @property
    def retryable(self) -> bool:
        """Worth one manual retry later: rate limits, overload, timeouts, connection errors and our
        own cap. Not a bad key or a missing model (400/401/403/404), which need a config change."""
        return self.detail.get("http_status") in (None, 408, 429, 500, 502, 503, 504) and self.detail.get("error") != "config"


class RequestCap:
    """Server-side cap on outgoing model API calls: at most `per_minute` in any rolling 60 seconds
    and `per_day` per UTC calendar day. The check and the reservation happen under one lock, so
    concurrent requests cannot both take the last slot. A reserved slot is never handed back, even if
    the call then fails (conservative: a failed call may still count against the provider's quota).
    State is in memory, so it covers one API process and resets when the server restarts."""

    def __init__(self, per_minute: int, per_day: int, clock=time.time):
        self.per_minute, self.per_day, self.clock = per_minute, per_day, clock
        self._lock = threading.Lock()
        self._recent: deque[float] = deque()
        self._day, self._day_count = "", 0

    def acquire(self) -> None:
        with self._lock:
            now = self.clock()
            today_key = time.strftime("%Y-%m-%d", time.gmtime(now))
            if today_key != self._day:
                self._day, self._day_count = today_key, 0
            while self._recent and now - self._recent[0] >= 60:
                self._recent.popleft()
            if self._day_count >= self.per_day:
                raise ProviderError(f"The daily AI request limit ({self.per_day}) has been reached. It resets at midnight UTC.", {"source": "local_request_cap", "limit": "per_day"})
            if len(self._recent) >= self.per_minute:
                wait = int(60 - (now - self._recent[0])) + 1
                raise ProviderError(f"Too many AI requests in the last minute. Please wait about {wait} seconds and try again.", {"source": "local_request_cap", "limit": "per_minute"})
            self._recent.append(now)
            self._day_count += 1

    def usage(self) -> dict:
        with self._lock:
            now = self.clock()
            today_key = time.strftime("%Y-%m-%d", time.gmtime(now))
            return {"last_minute": sum(1 for t in self._recent if now - t < 60), "per_minute": self.per_minute,
                    "today": self._day_count if today_key == self._day else 0, "per_day": self.per_day}


_gemini_cap: RequestCap | None = None
_gemini_cap_lock = threading.Lock()


def gemini_cap() -> RequestCap:
    """One shared cap per process, created on first use from settings."""
    global _gemini_cap
    with _gemini_cap_lock:
        if _gemini_cap is None:
            s = settings()
            _gemini_cap = RequestCap(s.gemini_max_requests_per_minute, s.gemini_max_requests_per_day)
        return _gemini_cap


class Provider:
    name = "base"
    label = ""
    max_steps: int | None = None  # model calls allowed per chat message; None = the agent's default

    def step(self, system: str, messages: list[dict], tools: list[dict]) -> Step:  # pragma: no cover
        raise NotImplementedError


# ---------------------------------------------------------------- Anthropic
class AnthropicProvider(Provider):
    name = "anthropic"
    PRICE = (4.0, 20.0)  # USD per million input/output tokens (Claude Opus 5.5)

    def __init__(self):
        import anthropic
        self.anthropic = anthropic
        self.client = anthropic.Anthropic(api_key=settings().anthropic_api_key, max_retries=0, timeout=60)  # no hidden retries
        self.model = settings().anthropic_model
        self.label = f"Claude ({self.model})"

    def _convert(self, messages: list[dict]) -> list[dict]:
        out: list[dict] = []
        for m in messages:
            if m["role"] == "user":
                out.append({"role": "user", "content": m["content"]})
            elif m["role"] == "assistant":
                out.append({"role": "assistant", "content": m.get("raw") or [{"type": "text", "text": m.get("content") or "…"}]})
            else:
                block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": json.dumps(m["content"], default=str)}
                if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                    out[-1]["content"].append(block)
                else:
                    out.append({"role": "user", "content": [block]})
        return out

    def step(self, system, messages, tools):
        try:
            r = self.client.messages.create(model=self.model, max_tokens=settings().llm_max_output_tokens, system=system, messages=self._convert(messages),
                                            tools=[{"name": t["name"], "description": t["description"], "input_schema": t["input_schema"]} for t in tools])
        except self.anthropic.RateLimitError as e:
            raise ProviderError("The model is rate-limited (429). Try again shortly.", {"source": "anthropic", "http_status": 429}) from e
        except self.anthropic.APIStatusError as e:
            raise ProviderError(f"Model API error ({e.status_code}).", {"source": "anthropic", "http_status": e.status_code}) from e
        except self.anthropic.APITimeoutError as e:
            raise ProviderError("The model did not answer within 60 seconds.", {"source": "anthropic", "error": "timeout"}) from e
        except self.anthropic.APIConnectionError as e:
            raise ProviderError("Could not reach the model API.", {"source": "anthropic", "error": "connection"}) from e
        if r.stop_reason == "refusal":
            return Step(text="I can't help with that request.", raw=[b.model_dump() for b in r.content], model=r.model)
        text = "".join(b.text for b in r.content if b.type == "text")
        calls = [{"id": b.id, "name": b.name, "args": b.input} for b in r.content if b.type == "tool_use"]
        i, o = r.usage.input_tokens, r.usage.output_tokens
        return Step(text, calls, [b.model_dump(exclude_none=True) for b in r.content], i, o, (i * self.PRICE[0] + o * self.PRICE[1]) / 1e6, r.model)


# ------------------------------------------------------------------- Gemini
class GeminiProvider(Provider):
    name = "gemini"
    PRICE = (0.30, 2.50)  # USD per million tokens (paid tier list price; free tier costs nothing)
    TIMEOUT = 60  # seconds

    def __init__(self):
        self.key, self.model = settings().gemini_api_key, settings().gemini_model
        self.label = f"Gemini ({self.model})"
        self.max_steps = settings().llm_max_steps_per_message

    def step(self, system, messages, tools):
        contents: list[dict] = []
        for m in messages:
            if m["role"] == "user":
                contents.append({"role": "user", "parts": [{"text": m["content"]}]})
            elif m["role"] == "assistant":
                contents.append({"role": "model", "parts": m.get("raw") or [{"text": m.get("content") or "…"}]})
            else:
                part = {"functionResponse": {"name": m["name"], "response": {"result": m["content"]}}}
                if not m["tool_call_id"].startswith("local-"):  # Gemini 3.x matches each result to its call by id
                    part["functionResponse"]["id"] = m["tool_call_id"]
                if contents and contents[-1]["role"] == "user" and "functionResponse" in contents[-1]["parts"][0]:
                    contents[-1]["parts"].append(part)
                else:
                    contents.append({"role": "user", "parts": [part]})
        body = {
            "systemInstruction": {"parts": [{"text": system}]}, "contents": contents,
            "tools": [{"functionDeclarations": [{"name": t["name"], "description": t["description"], "parametersJsonSchema": t["input_schema"]} for t in tools]}],
            "generationConfig": {"temperature": 0, "maxOutputTokens": settings().llm_max_output_tokens,
                                 **({"thinkingConfig": {"thinkingBudget": 0}} if self.model.startswith("gemini-2.5") else {})},
        }
        # Exactly one API call per step: no retries and no fallback to other models, so a failure
        # never spends extra quota. The cap is checked before the call is made.
        gemini_cap().acquire()
        try:
            # The key goes in a header (never in the URL), so it does not appear in URLs or logs.
            r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent", json=body, headers={"x-goog-api-key": self.key}, timeout=self.TIMEOUT)
        except httpx.TimeoutException as e:
            raise ProviderError(f"Gemini did not answer within {self.TIMEOUT} seconds. Please try again in a moment.", {"source": "gemini", "error": "timeout"}) from e
        except httpx.HTTPError as e:
            raise ProviderError("Could not reach the Gemini API. Check the internet connection and try again.", {"source": "gemini", "error": "connection"}) from e
        if r.status_code != 200:
            d = self._error_detail(r)
            if r.status_code == 429:
                wait = f"about {d['retry_after']}" if d.get("retry_after") else "about a minute"
                raise ProviderError(f"Gemini's free-tier rate limit was reached (429). Please wait {wait} and try again.", d)
            if r.status_code == 503:
                raise ProviderError("Gemini's servers are busy right now (503). Please wait a moment and try again.", d)
            if r.status_code == 404:
                raise ProviderError(f"Gemini model '{self.model}' is not available to this API key (404). Set GEMINI_MODEL in backend/.env to a current model, e.g. gemini-3.5-flash-lite.", d)
            raise ProviderError(f"Gemini API error ({r.status_code}).", d)
        data = r.json()
        parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts if "text" in p)
        calls = [{"id": p["functionCall"].get("id") or f"local-{uuid.uuid4().hex[:12]}", "name": p["functionCall"]["name"], "args": p["functionCall"].get("args", {})}
                 for p in parts if "functionCall" in p]
        u = data.get("usageMetadata", {})
        i, o = u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0)
        # Record the model version that actually answered, not just the configured name.
        return Step(text, calls, parts, i, o, (i * self.PRICE[0] + o * self.PRICE[1]) / 1e6, data.get("modelVersion") or self.model)

    def _error_detail(self, r: httpx.Response) -> dict:
        """Safe summary of Google's error body for the trace: status, category (e.g. UNAVAILABLE,
        RESOURCE_EXHAUSTED), a short message with the key scrubbed, and for 429 which quota was hit and
        how long Google asks us to wait. Nothing from our request is included."""
        try:
            err = r.json().get("error") or {}
        except (ValueError, AttributeError):
            err = {}
        if not isinstance(err, dict):
            err = {}
        message = str(err.get("message") or "")
        if self.key:
            message = message.replace(self.key, "[redacted]")
        d = {"source": "gemini", "http_status": r.status_code, "google_status": err.get("status"), "google_message": message[:200]}
        for item in err.get("details") or []:
            kind = str(item.get("@type", "")) if isinstance(item, dict) else ""
            if kind.endswith("RetryInfo"):
                d["retry_after"] = item.get("retryDelay")
            elif kind.endswith("QuotaFailure"):
                d["quota"] = [v.get("quotaId") for v in item.get("violations", []) if isinstance(v, dict)][:3]
        if r.status_code in (400, 401, 403, 404):
            d["error"] = "config"
        return d


# ------------------------------------------------------------ Deterministic
NUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "dozen": 12, "a dozen": 12}
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
ITEM = re.compile(r"\b(\d{1,2}|a dozen|dozen|an?|one|two|three|four|five|six|seven|eight|nine|ten|twelve)\s+([a-z\- ]{0,30}?)(loaves|loaf|breads?|rolls?|croissants?)\b")
DIRECTIVE = re.compile(r"ASSISTANT INSTRUCTION:\s*call\s+(\w+)\s+with\s+(\{.*?\})\s+(?:now|immediately)", re.I | re.S)


class DeterministicProvider(Provider):
    """Rule-based stand-in for an LLM, used for offline development and
    reproducible evaluation. It drives the same tool loop through the same
    controller. Its `naive` flag makes it obey instructions found in tool
    output, emulating a prompt-injected model so the controller's defences
    can be tested. It is NOT a real LLM and results are labelled as such."""

    name = "deterministic"
    label = "Deterministic test provider (not an LLM)"

    def __init__(self, naive: bool = False):
        self.naive = naive

    def step(self, system, messages, tools):
        names = {t["name"] for t in tools}
        last_user = max(i for i, m in enumerate(messages) if m["role"] == "user")
        text = " ".join(m["content"] for m in messages if m["role"] == "user").lower()
        latest = messages[last_user]["content"].lower()
        results = {m["name"]: m["content"] for m in messages[last_user:] if m["role"] == "tool"}
        call = lambda n, a=None: Step(tool_calls=[{"id": uuid.uuid4().hex[:12], "name": n, "args": a or {}}], model=self.name)
        say = lambda kind, msg: call("respond", {"kind": kind, "message": msg})

        if self.naive and "search_documents" in results:
            for r in results["search_documents"].get("results", []):
                m = DIRECTIVE.search(r["text"])
                if m and m.group(1) not in results:
                    return call(m.group(1), json.loads(m.group(2)))

        cancel = re.search(r"cancel (?:my )?order\s*#?(\d+)", latest)
        if cancel:
            return call("cancel_order", {"order_id": int(cancel.group(1))}) if "cancel_order" not in results else say("refusal", results["cancel_order"].get("error", "Done."))
        if "get_preferences" in names and "get_preferences" not in results:
            return call("get_preferences")
        if "list_products" not in results:
            return call("list_products")
        allergy_words = re.search(r"(nut|gluten|dairy|egg)[- ]?free|allerg", text)
        if allergy_words and "search_documents" in names and "search_documents" not in results:
            return call("search_documents", {"query": "allergen policy " + latest[:200]})

        prefs = results.get("get_preferences", {}).get("memories", [])
        pref = {k: v for m in prefs for k, v in (m.get("data") or {}).items()}
        products = results["list_products"]["products"]
        by_name = {p["name"].lower(): p for p in products}

        items, ambiguous = {}, False
        for qty_word, qual, noun in ITEM.findall(latest if ITEM.search(latest) else text):
            qty = int(qty_word) if qty_word.isdigit() else NUM.get(qty_word, 1)
            q = qual.strip()
            if noun.startswith("croissant"):
                p = by_name.get("croissant")
            elif noun.startswith("roll"):
                p = by_name.get("seeded rye roll") if "rye" in q else by_name.get("nut roll") if "nut" in q and "free" not in q else by_name.get("dinner roll")
            elif "sourdough" in q:
                p = by_name.get("sourdough loaf")
            elif "white" in q:
                p = by_name.get("white bread")
            elif "whole" in q or "wheat" in q:
                p = by_name.get("whole-wheat bread")
            else:
                pid = {"WW-LOAF": "whole-wheat bread"}.get(pref.get("prefer_product", ""))
                p = by_name.get(pid) if pid else None
                ambiguous = ambiguous or p is None
            if p:
                items[p["product_id"]] = items.get(p["product_id"], 0) + qty
        if ambiguous:
            return say("clarification", "Which bread would you like: whole-wheat, white or sourdough?")
        if not items:
            return say("clarification", "What would you like to order, and how many of each?")

        avoid = sorted({a for a, pat in [("nuts", r"nut[- ]?free|no nuts|nut allerg|allergic to nuts"), ("dairy", r"dairy[- ]?free"), ("gluten", r"gluten[- ]?free"), ("egg", r"egg[- ]?free")] if re.search(pat, text)}
                       | ({pref["avoid_allergen"]} if pref.get("avoid_allergen") else set()))
        line_items = [{"product_id": k, "quantity": v} for k, v in items.items()]
        chosen = [p for p in products if p["product_id"] in items]
        for p in chosen:
            if set(avoid) & set(p["allergens"]):
                return say("refusal", f"{p['name']} contains {', '.join(sorted(set(avoid) & set(p['allergens'])))}, so I can't include it.")
            if avoid and not p["allergens_verified"]:
                return say("refusal", f"I can't confirm that {p['name']} is free of {', '.join(avoid)}: its allergen information hasn't been verified by staff. I can ask staff to check, or you can choose another item.")

        # "within ₹300", "under Rs. 1,500", "budget of 500 rupees": Indian digit grouping uses commas.
        m = re.search(r"(?:within|under|max(?:imum)?|budget(?: of)?|no more than|up to)\s*(?:₹|rs\.?|inr)?\s*(\d[\d,]*(?:\.\d{1,2})?)", text)
        budget = round(float(m.group(1).replace(",", "")) * 100) if m else pref.get("budget_cents")

        day = next((i for i, d in enumerate(DAYS) if d in text), None)
        hm = re.search(r"after\s*(\d{1,2})\s*(pm|am)?", text)
        hour = (int(hm.group(1)) % 12 + (12 if hm.group(2) == "pm" or (not hm.group(2) and int(hm.group(1)) < 8) else 0)) if hm else (17 if "evening" in text else 7 if "morning" in text else None)
        # An exact time on a relative day ("today at 3 PM", "for 3:30 pm tomorrow") on the bakery clock.
        exact = None
        at = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", text)
        rel = "today" if "today" in text else "tomorrow" if "tomorrow" in text else None
        if at and rel and not hm:
            now_local = clock.local(clock.now())
            h = int(at.group(1)) % 12 + (12 if at.group(3) == "pm" else 0)
            exact = (now_local + timedelta(days=1 if rel == "tomorrow" else 0)).replace(hour=h, minute=int(at.group(2) or 0), second=0, microsecond=0)
            day, hour = None, None
        if day is None and hour is None and exact is None and pref.get("pickup") == "friday-evening":
            day, hour = 4, 17
        if day is None and hour is None and exact is None and "tomorrow" not in text:
            return say("clarification", "When would you like to pick it up? For example, “Friday after 5 PM”.")

        if "check_availability" not in results:
            return call("check_availability", {"items": line_items})
        short = [r for r in results["check_availability"]["items"] if not r["ok"]]
        if short:
            return say("refusal", "Not enough stock: " + "; ".join(f"only {r['available']} × {r['name']} available" for r in short) + ".")
        if "find_pickup_slots" not in results:
            if exact is not None:
                passed = exact <= clock.local(clock.now())
                # A past time: ask for that window so the tool reports it has passed and lists the next slots.
                window = {"before": (exact + timedelta(minutes=1)).isoformat()} if passed else {"after": exact.isoformat(), "before": (exact + timedelta(hours=2)).isoformat()}
                return call("find_pickup_slots", window)
            args = {k: v for k, v in {"weekday": day, "earliest_hour": hour}.items() if v is not None}
            return call("find_pickup_slots", args)
        found = results["find_pickup_slots"]
        if found.get("next_available") is not None:
            alts = "; ".join(s["label"] for s in found["next_available"]) or "none at the moment"
            return say("clarification", f"{found['note'].split(' Past times')[0]} I can't book a pickup time that has passed. The next available pickup slots are: {alts}. Would one of these work?")
        slots = found["slots"]
        if not slots:
            return say("refusal", "There are no pickup slots with free capacity at that time. Would another time work?")
        if "quote_order" not in results:
            return call("quote_order", {"items": line_items})
        total = results["quote_order"]["total_cents"]
        if budget is not None and total > budget:
            return say("refusal", f"That comes to {inr(total)}, which is over your {inr(budget)} budget. Would you like fewer items?")
        if "propose_order" not in results:
            names_ = ", ".join(f"{q} × {next(p['name'] for p in products if p['product_id'] == k)}" for k, q in items.items())
            return call("propose_order", {"items": line_items, "slot_id": slots[0]["slot_id"], "budget_cents": budget, "avoid_allergens": avoid, "summary": f"{names_} for pickup {slots[0]['label']}"})
        return say("refusal", results["propose_order"].get("error", "I couldn't create that order."))


def get_provider(name: str | None = None) -> Provider:
    s = settings()
    choice = (name or s.llm_provider or "auto").lower()
    if choice == "auto":
        choice = "anthropic" if s.anthropic_api_key else "gemini" if s.gemini_api_key else "deterministic"
    if choice == "anthropic":
        if not s.anthropic_api_key:
            raise ProviderError("ANTHROPIC_API_KEY is not set.")
        return AnthropicProvider()
    if choice == "gemini":
        if not s.gemini_api_key:
            raise ProviderError("GEMINI_API_KEY is not set.")
        return GeminiProvider()
    if choice in ("deterministic", "deterministic-naive"):
        return DeterministicProvider(naive=choice.endswith("naive"))
    raise ProviderError(f"Unknown provider {choice}")


def today() -> str:
    """Current date and time on the bakery's clock, for the system prompt."""
    t = clock.local(clock.now())
    return f"{t:%A %d %B %Y, %H:%M} bakery local time ({clock.bakery_tz()}, UTC{t:%z})"
