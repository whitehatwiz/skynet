# Sprint 000 — research consolidation and audit handoff
Date 2026-12-09. Status: documentation only. No upstream clone, original test suite, live feed or independently reproduced strategy returns verified. Previous chat benchmarks used synthetic arrays and are not repository or end-to-end results; raw logs unavailable, so rerun rather than treating as acceptance evidence.

## Candidate queue (unverified until pinned source review)
| Repository | Intended evaluation | Provisional disposition |
|---|---|---|
| https://github.com/marketcalls/openalgo | Indian broker adapters, WebSocket, reconnection | Evaluate standalone; AGPL implications require review |
| https://github.com/pkjmesra/PKScreener | technical screening modules | Adapt only after license and correctness checks |
| https://github.com/dharunashokkumar/indie-market-analyst | market-wide scanner/session handling | Reference/adapt |
| https://github.com/nabrahma/ShortCircuit | event-driven signal pipeline | Reference/adapt |
| https://github.com/thecoderpanda/openquant | historical data, costs, calendar | Evaluate |
| https://github.com/loksundar/edgelab | negative results and backtest methodology | Reproduce, reference |
| https://github.com/prakhar728/india-trader-skill | momentum, lead-lag, validation experiments | Reproduce, reference |
| https://github.com/luckyloneranger/backtest-platform | replay and regime adaptation | Evaluate against simple baseline |
| https://github.com/pradeepsiddappa/indian-trading-agent | evidence and risk workflow | Reference only initially |
| https://github.com/shiyu-coder/Kronos | financial time series forecasts | Experimental, benchmark vs naive models |
| https://github.com/manitgupta/nse-mcp | disclosures and deals | Verify provenance and usage rights |
| https://github.com/Nirav846/myra | liquidity and delivery-volume hypotheses | Reference until license verified |
| https://github.com/nautechsystems/nautilus_trader | event-driven engine | Compare adapter complexity |
| https://github.com/QuantConnect/Lean | mature replay engine | Alternative, not default |

These URLs are leads from preliminary research, not a fresh verification of existence, exact license, maintenance or capability. A failed fetch is a recorded blocker, not a reason to invent evidence. Developer-reported returns and negative results are hypotheses to reproduce, not evidence of profitability for Skynet.

## Local audit instructions (Claude Code or authorized runner)
Read README, AGENTS, ADRs and sprint-001 before touching core. ChatGPT identifies pinned public source archives; Claude inspects extracted archives in an isolated research workspace outside the project tree without Git or repository access. Record upstream commit SHA. Inspect manifests, install scripts, workflows, model downloads and licenses before executing; use disposable least-privilege environments with no secrets, bounded resources, no broker access and restricted network. Do not run unknown code on host. Do not push, deploy, pay or trade. Never send private code or restricted market data to external models without permission.
1. Static review: exact files/functions, architecture, dependencies, SPDX/license obligations, release/issue history, data provenance, known vulnerabilities, and suspicious behavior.
2. Execute upstream test commands in isolation; record environment, command, commit, stdout/stderr, exit code, failures/skips and dependency audit timestamp. Do not substitute synthetic tests for upstream tests.
3. Feed tests: mock duplicates, gaps, out-of-order events, stale data, reconnect, session transitions, partial bars and restart. Verify no duplicate signals and no silent loss. Approved read-only live source test is separate; never use trade endpoints.
4. Benchmarks: 100/500/1000/2500 instruments, documented event rate and payload, p50/p95/p99, CPU/RSS, queue depth, dropped events, recovery and end-to-end timing. Repeat with warm/cold runs.
5. Financial tests: reproduce author results only with lawful data; check future leakage, survivorship, corporate actions, multiple testing, realistic next-tradable fills, costs, slippage, capacity and portfolio capital constraints. Chronological split, purging/embargo, locked holdout and prospective paper. Report benchmark excess returns, drawdown, turnover, sample size, uncertainty, failures and all tried variants.
6. Recommend adopt/adapt/reference/reject/blocked with evidence and minimal integration surface. Prefer simple owned contracts before framework adoption. No automatic imports.

Deliver local reports and machine-readable registry with pinned SHA, license, tests, results, evidence paths and disposition. Keep secrets/restricted data out of logs and Git. Share sanitized logs for independent review; preserve reproducibility. Only authorized account commits reviewed changes.

## Strategy registry (all unvalidated)
| ID | Hypothesis | Required evidence/data |
|---|---|---|
| S001 | Time-adjusted relative volume | historical intraday volume by session bucket |
| S002 | Cross-sectional momentum | point-in-time universe, adjusted bars |
| S003 | Sector-relative strength/rotation | historical sector memberships and benchmark |
| S004 | Momentum exhaustion | intraday bars, volume, liquidity |
| S005 | Statistical pairs | synchronized prices, costs, feasible long-only implementation; short leg deferred |
| S006 | Regime adaptation | ex-ante regime features, frozen strategy selection |
| S007 | Volatility compression breakout | completed bars, volatility, liquidity |
| S008 | VWAP reclaim/absorption hypothesis | trade/volume semantics; no identity inference |
| S009 | Opening range breakout | official sessions, completed range, fills |
| S010 | Delivery-volume accumulation hypothesis | dated delivery reports, not live institutional proof |
| S011 | Post-earnings drift | point-in-time announcement and actual availability |
| S012 | Kronos forecast | pinned model/data rights, naive baseline, contamination review |
| S013 | Lead-lag | synchronized timestamps, multiple-testing correction |

For each record strategy version, required fields, horizon, universe, entry/exit and expiry, parameter search, benchmark, cost model, risk rules and test status. No strategy is approved merely by appearing here. No unsupported probability or inferred institutional identity.
