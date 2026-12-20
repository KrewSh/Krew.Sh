# Krew.sh: project plan

## Existing implementation
None. Greenfield repository built from `FOVEA_MASTER_IMPLEMENTATION_SPEC.md`.

## Principle
**The model proposes. The controller authorises. The service executes. The verifier confirms.**

## Architecture
```
frontend (React, Vite, TS, Tailwind, shadcn-style components, Recharts)
   │  JWT bearer
backend (FastAPI)
   ├─ api/          HTTP routes (auth, agents, chat, memory, business, runs, eval, settings)
   ├─ llm/          provider abstraction: Anthropic (Claude tool use), Gemini, deterministic local provider
   ├─ core/
   │   ├─ agent.py       agent loop: LLM ↔ tools, every call routed through the controller
   │   ├─ tools.py       typed tool registry (Pydantic args, read/write, confirmation)
   │   ├─ controller.py  7 pre-execution checks, deny-by-default, confirmations, idempotency
   │   ├─ verifier.py    reads persisted order and checks it against the goal
   │   ├─ audit.py       structured, redacted execution trace
   │   ├─ memory.py      user-scoped memory with validity
   │   ├─ rag.py         ingestion, chunking, embeddings, pgvector search filtered before ranking
   │   └─ reflection.py  failure classification and reviewed reflections
   ├─ services/bakery.py deterministic business logic in DB transactions
   └─ eval/             15 scenarios × conditions B0, C0–C3, metrics from stored runs
PostgreSQL 17 + pgvector
```

## Key decisions
- **Identity never comes from the model.** Tools receive `user`/`tenant` from the authenticated session; tool argument schemas do not even contain user or tenant fields.
- **Confirmation binding.** A write proposal yields a confirmation bound to a SHA-256 hash of the exact canonical arguments, with a 10-minute expiry and single use.
- **Idempotency.** Every write carries an idempotency key; the order table has a unique `(tenant, user, key)` constraint. On a timeout the controller looks the key up before any retry.
- **Embeddings.** A provider-backed embedding is optional; the default is a deterministic 256-d hashing embedding so retrieval works offline and is reproducible. Eligibility filters (tenant, owner, visibility) are SQL `WHERE` clauses applied before `ORDER BY embedding <=> query`.
- **Deterministic test provider.** Without an API key, a clearly labelled rule-based provider drives the same tool loop. It is used for reproducible evaluation; real-LLM results are reported separately and only when actually run.
- **Sync SQLAlchemy 2.0 + psycopg 3.** Simple, transactional, adequate for a prototype.
- **No LoRA/DPO, no multi-agent orchestration** (C4/C5 documented as extensions).

## Phases
0. Inspect, plan (this file) · 1. Foundation · 2. Bakery services · 3. AI integration · 4. Krew.sh core · 5. Memory & retrieval · 6. Frontend · 7. Evaluation & security · 8. Docs

## Potential blockers
- Real-LLM evaluation needs an API key; deterministic results are labelled as such.
- Docker Desktop memory on the development machine is limited; containers are kept small.
