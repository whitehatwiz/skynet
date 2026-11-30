# ADR 0001 — Intelligence-first, India-only foundation
Date 2026-11-30. Status: accepted design direction; provider adoption conditional.
Context: all eligible NSE/BSE equities, global events only for Indian impact, INR 1999 inclusive of ChatGPT, no incremental spend. Need reproducibility and portable intelligence.

Decisions:
- Codex for development; model-neutral runtime interface. CLI first, minimal UI later. Modular Python core with SQLite, single process initially. No graph database, distributed queue, agent framework or cloud dependency until measured need.
- Upstox Analytics Token first feasibility candidate; read-only market endpoints allowlist, no portfolio or trade access. V3 feed LTPC for broad observation; richer fields only where entitlement allows. See official usage policy and V3 documentation in data-sources.md. Angel One backup candidate; NSE/BSE official disclosures and permitted government sources as evidence. No provider enabled until rights/entitlement confirmed.
- Official Sign in with ChatGPT candidate for eligible local research, not guaranteed on private repository or unattended workload. Confirm eligibility, quota and data rights first. Manual/fixture adapter baseline; evaluate local model only after hardware inventory. No unofficial auth, no automatic paid fallback.
- Use skills and bounded orchestrator with explicit state transitions, independent counter-thesis, versioned evidence, persistent memory and coverage reconciliation. Use deterministic tools for exact calculations selected by AI.
- Evaluate prospective outcomes and simple baselines before complex forecasting.

Alternatives: direct clone of TradingAgents (reject for now: scope and dependency overhead), Qlib full adoption (defer until baseline needs), nine autonomous agents (defer until measurable benefit), Vercel worker hosting (reject assumption of free continuous workers), fixed Nifty 500 permanent universe (reject; pilot only).
Consequences: no real-time guarantee before testing; AI quota may delay analysis; local PC availability limits uptime; external processing rights may constrain AI inputs. Revisit with measured source coverage, research latency, quota and cost.
