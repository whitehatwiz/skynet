# ADR 0002 — Market-first intelligence
Date: 2026-12-09. Status: proposed for merge; implementation and provider adoption unverified.
Supersedes the event-first ordering and Codex-only development preference in ADR 0001; retains its security, budget, modularity and provider-neutral constraints.

## Decision
Observe every eligible entitled Indian equity through a permitted streaming feed where feasible. Use deterministic market-state updates and strategy evaluation, with AI research triggered by material anomalies or scheduled fundamental reviews. News and official filings remain contextual evidence, not a required precursor to detection. Long-term research still requires fundamentals. Use the same versioned strategy logic in replay and paper sessions. Real-time BUY_CANDIDATE and position-aware EXIT_CANDIDATE are research signals only; HOLD, WATCH, AVOID and ABSTAIN remain available. No automatic real orders, derivatives or public distribution in MVP.

Start with modular Python, SQLite metadata/ledger and bounded in-memory state; evaluate data storage format only after retention rights and workload measurements. No blanket import of upstream projects. Local Claude Code may inspect, implement and test; ChatGPT provides research, specifications and independent review. Only authorized whitehatwiz/skynet is authoritative. Claude does not push or access real broker credentials; owner/authorized workflow reviews and commits.

## Rationale and alternatives
Price/volume are measurable observations but do not prove institutional identity or predict direction. Market-first reduces broad news ingestion and unnecessary LLM calls. Direct streaming is a candidate for hot path; MCP is a candidate for bounded investigation. No LLM in critical signal expiration, risk or data freshness path. Reject unrestricted scraping, fixed permanent pilot universe, speculative probabilities and live strategy self-promotion. Preserve prior event pipeline as an optional research path.

## Consequences
Need permitted price AND volume for volume strategies; LTPC-only feeds cannot support volume inference. Track venue/session, event and receipt time, gaps, duplicate/out-of-order updates, coverage and source rights. Fail closed on stale data, unresolved gaps or unsupported fields. Reconcile after reconnect. Define per-strategy latency budgets and entry expiry. No guaranteed profitability. Budget remains INR 1999/month inclusive of existing subscription; no incremental expenditure without approval. See sprint-000.md and market-first-roadmap.md.
