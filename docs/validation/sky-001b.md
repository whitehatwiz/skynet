# SKY-001B — Typed market and signal contracts validation

Baseline: `e1ec46aa7e5d932fc133f97ce70c863c5de0c2a5`.

Merged implementation: PR #6, commit `739b0cc48630af2173ed32906a81a033fedac676`; all 15 files match the replacement R1 handoff byte for byte. No new dependencies or baseline source modifications.

Independent review found context-dependent Decimal fingerprints, receipt-only freshness, conflicting listing identities and quadratic registry validation. R1 corrected them, added 35 regression tests and documented semantics. See docs/contracts.md.

Local Windows evidence: Python 3.12.16, uv 0.13.13, 366 passing tests, locked installation, lint/format and CLI checks. Independent Linux source-level execution with staged distribution metadata: Python 3.13.5, 366 passed in 1.99 seconds. GitHub CI run 48253987014 passed locked install, lint, formatting, tests and CLI health before merge.

Reported Windows synthetic registry benchmark (median of seven runs): 500/1000/2500/5000/10000 records took 0.68/1.40/3.76/8.94/17.36 ms. This is local engineer evidence, not independently measured live-market throughput. Registry sorting and grouped interval scans target O(n log n).

Limitations: structural contracts only; corporate-action reconciliation, cross-record persistence checks, actual freshness/risk evaluation, provider validation and live throughput remain unimplemented or unverified. No live data, orders, or real-money trading. Sprint 001 remains open. Next: SKY-001C.
