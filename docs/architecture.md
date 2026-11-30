# Intelligence-first architecture
Status: Phase 0 design; not implemented. README governs phase gates. Target all supported Indian equities; use staged pilots and expose coverage gaps.

## Boundaries
- Acquisition adapters: permitted feeds, polling/streaming as supported, source timestamps, quotas and failure status.
- Knowledge store: SQLite initially for local prototype; migrate to PostgreSQL when concurrency/scale warrants. Short-lived permitted news cache, working hypotheses, durable company profiles and append-only decision/outcome records. Model relationships in tables before graph infrastructure.
- Intelligence core: provider-neutral model adapter, skill registry, tool registry and orchestrator. AI decides which research tools to call; deterministic functions calculate exact metrics. Independent counter-thesis and evidence gates.
- Scheduler: idempotent jobs, retries, priority and coverage reconciliation. Track every supported instrument even when no material event exists. No claim of continuous monitoring until measured. Separate market-wide lightweight updates from depth of research, with explicit stale flags.
- Evaluation: point-in-time datasets, simple baselines, walk-forward testing, calibrated probabilities only if validated; immutable prospective ledger.
- Interfaces: CLI first, then minimal API/UI after contracts stabilize; dashboard is not required for intelligence execution. Next.js/Vercel is a candidate for later UI, not a continuous worker host.
- Observability: run IDs, source freshness, queue lag, coverage, errors and cost ledger. No secrets/restricted payloads in logs.

## Data flow
Permitted source -> normalized event -> dedup/cache -> verified evidence -> India exposure mapping -> company research -> counter-thesis -> report or abstain -> append-only research record -> outcome evaluation.

## Initial contracts (design targets)
Instrument: stable ID, ISIN, exchange symbols, listing intervals, eligibility.
SourceDocument: source ID, URL, published/available/ingested timestamps, hash, retention policy.
Event: event ID, evidence references, type, geography, materiality, version.
Exposure: company ID, event ID, direction hypothesis, mechanism, evidence, uncertainty.
ResearchRun: run ID, data cutoff, skill/model versions, status, evidence, cost and limitations.
Signal: research classification, horizon, rationale, invalidation, risk decision, probability nullable.
Coverage: instrument ID, last update timestamps, missing/stale reasons.
Usage: run ID, provider, units, cost and pricing version.

## Sprint 001
Create Python package, pyproject, lockfile, Ruff/pytest config, CI, .gitignore and safe .env.example; CLI health check and tests. Then define typed contracts, synthetic fixtures and local persistence. Acceptance: clean checkout installs, lint/format/tests pass, CLI runs, no credentials or paid APIs needed. Next slice: synthetic event -> dedup -> research adapter -> stored report with provenance and cost record; explicitly label simulated results. Actual sources require approval per data catalogue.

## Open decisions
Runtime model/provider, hardware, source rights, measured latency, exact pilot universe, persistence migration and evaluation thresholds. No deployments or paid services yet.
