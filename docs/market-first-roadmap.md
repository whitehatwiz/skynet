# Roadmap v0.4 — Market-first
Status: accepted direction, 2026-12-09. Sprint 000, SKY-001A and SKY-001B merged; remaining executable milestones pending. Existing Phase 0 foundation gate remains mandatory. Prior roadmap in Git history remains available; this document governs sequencing after merge.

| Sprint | Scope | Exit gate |
|---|---|---|
| 000 | Consolidate research and decision records | Reviewed docs and audit plan merged; no code or profit claims |
| 001 | Minimal Python package, uv lock, Ruff, pytest, CI, CLI and typed contracts | Clean checkout installs, lint/format/tests pass; synthetic replay and ledger reproducible |
| 002 | Upstream due diligence and read-only provider feasibility | Pinned commit/license/test evidence; approved rights/entitlements; measured feed coverage and quality; select minimal components or explicitly reject |
| 003 | Market Radar | Replay then permitted streaming, coverage reconciliation, freshness and gaps; benchmark at 100/500/1000/2500 instruments; demonstrate recovery |
| 004 | Strategy engine and historical validation | Versioned strategies, point-in-time datasets, cost-aware walk-forward and locked holdout; preregister acceptance criteria; reject failed strategies |
| 005 | Targeted research and signal fusion | AI evidence tracing, counter-thesis, abstention, time budgets, immutable signals; no AI required for expiry/risk checks |
| 006 | Live paper trading and reporting | Prospectively recorded fills, outcomes, costs, risk and failures over predefined observation period; no real orders |
| 007 | Production/portfolio review | Regulatory, data rights, operational and security review; separate explicit authorization for any real trading or spend |

## Scope
NSE/BSE equities progressively, every eligible entitled listing tracked with coverage gaps; long-only paper portfolio, intraday and 1/5/20/60 trading-day research horizons. Pilot is not final universe. No derivatives, real execution, public signals, new paid services or production deployment. Existing event/macro/fundamental capabilities remain secondary and can run independently.
Risk controls and cost modelling start with Sprint 001 contracts and precede any simulated actionable signal; do not defer protection until after paper trading.

## Proposed engineering targets (not measured)
Scanner batch p99 <100 ms and qualifying signal <1 s from receipt for supported strategies; separately record exchange-to-receipt delay and completed-bar availability. No stale/duplicate actionable signals in test cases; deterministic replay equality; explicit gap and recovery status. Pre-register actual workload and thresholds after provider feasibility. No inference of feed completeness from subscription counts.

## Strategy promotion
Research hypothesis -> implementation -> replay tests -> chronological validation -> frozen holdout -> prospective paper -> review. Reject or quarantine on evidence failure. Version parameters, features, dataset, cost model and acceptance rules; never retune on holdout and call it independent. Require human review before promotion. No profit ceiling or target return asserted.

## Next action
Verify the local SKY-001B baseline, then execute SKY-001C SQLite persistence and immutable decision ledger using local Claude Code. Sprint 002 audit may proceed separately in an isolated workspace, but no upstream dependency enters core before review.
