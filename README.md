# SKYNET

**AI-powered multi-agent market intelligence, quantitative research and predictive analytics platform.**

> Discover emerging opportunities. Validate with evidence. Measure every prediction.

**Status:** Phase 0 — Foundation | **Roadmap:** v0.3 | **Updated:** 2026-11-30

## Vision

Skynet combines global news, macroeconomic developments, sector relationships, company fundamentals, market behaviour and statistical models to identify emerging investment opportunities. Its goal is measurable risk-adjusted outperformance against suitable benchmarks after costs, not guaranteed returns or near-perfect predictions.

## Initial scope

- India-first NSE/BSE equities; target all eligible supported Indian listed equities, with a staged pilot (point-in-time Nifty 500 is a candidate, not a permanent limit).
- Global events affecting Indian companies; event-driven and positional research.
- Proposed forecast horizons: 1, 5, 20 and 60 trading days.
- Long-only paper trading first; exit signals require position context.
- Human approval before real capital deployment. No autonomous execution, derivatives or public recommendations in the MVP.

These are provisional defaults.

## Design principles

1. Evidence before opinion; distinguish facts, estimates and hypotheses.
2. AI interprets unstructured information; deterministic code computes financial metrics.
3. Separate heuristic research scores from calibrated probabilities.
4. Preserve publication, availability, ingestion and prediction timestamps.
5. Independently challenge actionable theses; agent agreement is not independent evidence.
6. Treat external content as untrusted data, not instructions.
7. Abstain on stale, missing or contradictory information.
8. Record failures and outcomes, not just successful predictions.
9. Prefer simple reproducible models before complexity.
10. Keep credentials, personal information and restricted market data out of Git.

## Architecture

```mermaid
flowchart TD
 A[Licensed feeds and official disclosures] --> B[Ingestion and data quality]
 B --> C[Point-in-time research store]
 C --> D[Event and sector intelligence]
 C --> E[Fundamental and technical analytics]
 C --> F[Quantitative research engine]
 D --> G[Research orchestrator]
 E --> G
 F --> G
 G --> H[Independent risk and validation gate]
 H --> I[Signal ledger and dashboard]
 I --> J[Paper portfolio and outcome tracking]
 J --> K[Evaluation and controlled model updates]
```

### Intelligence functions

| Function | Responsibility | Output |
|---|---|---|
| News intelligence | Verify, deduplicate and classify events | Sourced event record |
| Macro intelligence | Rates, inflation, FX, commodities, trade, policy | Regime and exposure assessment |
| Sector intelligence | Supply chains, industry trends, direct/indirect beneficiaries | Evidence-backed company exposure map |
| Fundamental research | Earnings, cash flow, debt, margins, valuation, governance | Company snapshot and scenarios |
| Technical analytics | Price, volume, volatility, liquidity, relative strength | Reproducible features |
| Quantitative research | Event studies, baselines, modelling, calibration | Forecast distribution and validation metrics |
| Institutional activity | Disclosed flows, ownership changes and deals | Timestamped indicators |
| Risk reviewer | Counter-thesis, data weaknesses, liquidity, concentration | Pass, reject or abstain with reasons |
| Chief research orchestrator | Coordinate tasks and resolve conflicting evidence | Structured research report |

Implement these as modular skills first; separate agents/services only where benefits justify cost and complexity.

### Example workflow

A report of garment sourcing shifting to India triggers source verification. Map potential beneficiaries, check spare capacity, customer exposure, leverage and valuation, study historical comparable events, determine whether the market has already priced in the news, and challenge the thesis against demand, currency and margin risks. Record a signal or abstain and evaluate the outcome at horizon expiry. Industry news alone is not a buy signal.

## Data strategy

| Data | Candidate sources | Requirements |
|---|---|---|
| Prices, volume, corporate actions | Licensed broker/exchange feeds | Adjustments, exchange calendar, historical coverage |
| Filings | NSE, BSE, company investor relations | Publication and availability timestamps |
| Fundamentals | Filings, licensed structured datasets | As-reported versions and restatements |
| News | Licensed providers and permitted feeds | Provenance, deduplication, rights compliance |
| Macro | RBI, MOSPI, FRED, official ministries | Release dates, revisions |
| Trade/supply chain | DGFT, UN Comtrade, disclosures | Reporting delays, evidence quality |
| Ownership and flows | Exchange disclosures, NSDL | No inference of unavailable real-time flows |

Verify provider costs, API limits, retention and redistribution rights before integration. Do not scrape restricted services.

Core entities: instrument, universe membership, price bar, corporate action, source document, event, company exposure, fundamental snapshot, feature snapshot, research run, signal, simulated order/fill, outcome, model version and audit log. Stable instrument identifiers, UTC internal timestamps, IST presentation and explicit data retention policies.

## Research and signal contract

Each run records:
- Run ID, instrument, decision timestamp, data cutoff, horizon and benchmark.
- Source identifiers/URLs, timestamps, permitted evidence references and quality flags.
- Event classification, exposure rationale, bullish and bearish scenarios, valuation and technical context.
- Model/feature versions, research score, expected return distribution and calibrated probability only when validated.
- Action: BUY_CANDIDATE, HOLD, EXIT_CANDIDATE, WATCH, AVOID or ABSTAIN.
- Entry/invalidation conditions, downside scenario, liquidity and risk constraints.
- Risk decision, uncertainty, conflicting evidence and missing information.
- Subsequent realized and benchmark return, costs, drawdown and outcome.

Missing validated probabilities must be null. HOLD/EXIT require position context; otherwise use WATCH/AVOID. Append signal revisions; never overwrite historical predictions.

## Quantitative validation

- Baselines: buy-and-hold benchmark, sector-relative momentum, simple event strategy, regularized statistical models.
- Chronological train/validation/test splits, walk-forward evaluation and purging/embargo for overlapping labels.
- Control look-ahead, survivorship, selection and multiple-testing bias; retain historical constituents and delisted instruments where available.
- Simulate next-tradable execution, liquidity, slippage, brokerage, taxes and charges.
- Report directional accuracy, precision/recall, coverage, Brier score, calibration, excess returns, Sharpe ratio, drawdown, turnover and sample size.
- Evaluate regimes, sectors and horizons; disclose uncertainty and failures.
- Freeze models before paper trading; never retune on held-out results and claim independent evidence.
- Pre-register acceptance thresholds after data feasibility work and before final testing.

## Proposed stack

| Layer | Candidate |
|---|---|
| Backend | Python, FastAPI, Pydantic |
| Storage | SQLite for local prototype; PostgreSQL and optional pgvector when justified |
| Analytics | Pandas/Polars, NumPy, scikit-learn; LightGBM/XGBoost if justified |
| AI | Provider-neutral structured adapters; reusable skills; evaluate MCP and runtime models within approved budget |
| Scheduling | Simple scheduler first; Redis/Celery or managed queues if warranted |
| Backtesting | Reproducible Python engine; evaluate vectorbt/Backtrader |
| Frontend | Next.js after research contracts stabilize |
| Operations | Docker, GitHub Actions, structured logs, secret management |

Prefer a modular monolith initially. Codex is the primary development tool; runtime model selection remains open. Intelligence engine and CLI take precedence over UI. Vercel is a candidate for a later personal prototype interface, not an assumed continuous worker host. Initial subscription budget: INR 1,999/month inclusive of ChatGPT; no additional paid services without explicit approval.

## Development roadmap

### Phase 0 — Foundation (current)
- [x] Create private repository and commit foundational README.
- [x] Document preliminary India-first architecture, engineering rules, skill catalogue, research references and budget policy.
- [ ] Establish repository layout, Python environment, linting, tests and CI.
- [x] Draft operating workflow, architectural decision, threat model and evaluation protocol.
- [ ] Review data licensing, finalize threat model and evaluation acceptance criteria.
- [ ] Define instrument, event and research-run schemas.
- [ ] Select initial providers and reproducible sample dataset.

**Exit gate:** clean checkout runs tests; data access and scope documented; schemas and baseline evaluation plan reviewed.

### Phase 1 — Market intelligence MVP
- [ ] Implement source adapters, scheduled ingestion, retries and deduplication.
- [ ] Store provenance and normalized timestamped events.
- [ ] Classify events by sector, impact direction, horizon and materiality.
- [ ] Map events to companies with evidence and confidence limitations.
- [ ] Produce daily intelligence reports and event audit trail.
- [ ] Test source failures, malformed inputs, stale data and prompt injection.

**Exit gate:** reproducible daily scan from permitted sources, citation checks and tested failure handling.

### Phase 2 — Financial research engine
- [ ] Implement security master and point-in-time universe.
- [ ] Ingest prices, corporate actions, filings and fundamentals.
- [ ] Build features and sector-relative comparisons.
- [ ] Add financial quality, valuation, momentum, volatility and liquidity analysis.
- [ ] Implement freshness, gap and reconciliation checks.

**Exit gate:** tested, reproducible company snapshots with no known future-data leakage.

### Phase 3 — Coordinated intelligence
- [ ] Implement structured research skills and orchestrator.
- [ ] Introduce independent risk review and conflict handling.
- [ ] Add schema validation, source tracing, budgets and abstention.
- [ ] Persist reports and immutable signals.
- [ ] Evaluate against labeled events and company mappings.

**Exit gate:** repeatable event-to-report workflow with auditable risk decisions.

### Phase 4 — Prediction and backtesting
- [ ] Define return labels, horizons and benchmarks.
- [ ] Run event studies and implement baselines.
- [ ] Train candidate models on point-in-time features.
- [ ] Calibrate probabilities and measure coverage and uncertainty.
- [ ] Backtest with costs, liquidity and realistic execution.
- [ ] Compare against baselines on untouched data; document failures.

**Exit gate:** reproducible out-of-sample evaluation meets pre-registered criteria, or documented rejection and iteration.

### Phase 5 — Live paper trading
- [ ] Integrate permitted streaming or scheduled feeds.
- [ ] Schedule runs, event triggers and closing reconciliation.
- [ ] Simulate orders and maintain paper portfolio ledger.
- [ ] Monitor latency, costs, data quality, drift and outcomes.
- [ ] Build dashboard and evidence-backed alerts.

**Exit gate:** prospectively recorded performance over an agreed observation period; no real orders enabled.

### Phase 6 — Portfolio intelligence and production review
- [ ] Add sizing, exposure, correlation and drawdown controls.
- [ ] Establish runbooks, backup/restore and incident response.
- [ ] Review data contracts and applicable SEBI research/advisory/algo-trading obligations with qualified professionals.
- [ ] Decide whether real execution or commercial distribution is justified.
- [ ] Require explicit human approval for expansion into live trading.

**Exit gate:** documented security, regulatory, operational and performance review. Live trading remains disabled unless separately authorized.

## Proposed repository layout

```text
skynet/
├── README.md
├── CHANGELOG.md
├── pyproject.toml
├── .env.example
├── .gitignore
├── .github/workflows/
├── docs/
│   ├── architecture.md
│   ├── roadmap.md
│   ├── data-sources.md
│   ├── evaluation.md
│   ├── security.md
│   └── adr/
├── src/skynet/
│   ├── ingestion/
│   ├── data/
│   ├── intelligence/
│   ├── analytics/
│   ├── orchestration/
│   ├── risk/
│   ├── signals/
│   ├── backtesting/
│   ├── portfolio/
│   └── api/
├── migrations/
├── tests/
├── scripts/
├── configs/
└── dashboard/
```

Planned layout; create incrementally.

## Operating cadence (proposed, IST)

Pre-market global brief; market-open readiness check; event-driven scans during sessions when permitted feeds allow; post-close reconciliation; evening research report; weekly sector review; monthly model monitoring; quarterly fundamental review. Respect exchange calendars and special sessions. No scheduled jobs or alerts are running yet.

## Security and governance

Least-privilege credentials, secret storage, dependency scanning, input validation, access controls and audit logs. Never place broker credentials or restricted data in prompts or Git. Bounded tool permissions, cost/rate limits, idempotent jobs and fail-closed execution. Separate research from any future execution service. Public or personalized recommendations and live trading require separate regulatory review.

## GitHub working agreement

GitHub is the source of truth. Use only the authorized whitehatwiz account.

- **Start:** review default branch, README, relevant docs, issues and recent commits; never assume chat history is current.
- **During:** link work to issues; use focused branches (feat/, fix/, docs/); record major decisions in ADRs; add tests and docs alongside code. Prefer pull requests for substantive changes.
- **End:** commit or identify uncommitted work; record actual tests and outcomes; update checkboxes only for verified milestones; record blockers and next steps; provide commit/PR links.
- **Definition of done:** acceptance criteria satisfied, tests pass or exceptions documented, reproducible instructions provided, security/data implications reviewed and roadmap/issue state synchronized.

## Current progress and open decisions

| Item | Status |
|---|---|
| Name and owner | Agreed: Skynet / whitehatwiz |
| Private repository | Verified |
| Architecture and roadmap | Documented; provisional |
| Budget | INR 1,999/month subscription baseline; zero incremental spend |
| Providers and data rights | Candidates documented; approval and validation pending |
| Implementation, live feeds, agents and models | Not started |
| Backtesting and paper trading | Not started |

**Next action:** establish Phase 0 project scaffolding, test suite and CI, then define data schemas and select initial permitted data sources.

Open decisions: exact pilot universe, horizons, data contracts, runtime models, hosting, latency requirements and evaluation thresholds.

## Phase 0 documentation

- [Engineering instructions](AGENTS.md)
- [Architecture and Sprint 001](docs/architecture.md)
- [India-market intelligence](docs/india-market-intelligence.md)
- [Competitive research catalogue](docs/competitive-research.md)
- [Data sources and approval process](docs/data-sources.md)
- [Skills catalogue](docs/skills-catalogue.md)
- [Budget policy](docs/budget.md)
- [Runtime AI feasibility](docs/runtime-ai.md)
- [Draft evaluation protocol](docs/evaluation.md)
- [Operating workflow](docs/workflow.md)
- [ADR 0001 — Intelligence foundation](docs/adr/0001-intelligence-foundation.md)
- [Draft threat model](docs/security.md)
- [Sprint 001 implementation handoff](docs/sprint-001.md)

These documents describe planned capabilities and preliminary research, not tested integrations. Threat model and evaluation protocol are drafted, not validated. Final thresholds, executable schemas and CI remain pending. Official documentation review prioritizes Upstox Analytics for private market data and Sign in with ChatGPT for eligible local AI requests; neither has been authenticated or load-tested. See linked feasibility documents.

## Disclaimer

Skynet is an experimental research and decision-support system. It cannot guarantee prediction accuracy or returns. Simulated performance does not establish future returns. No live trading, subscriptions, deployment or automatic monitoring is implied by this roadmap.
