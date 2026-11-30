# Intelligence skills catalogue
Planned capabilities, not implemented. A skill is a versioned procedure with input/output schemas, allowed tools, evidence requirements, abstention rules and tests. An orchestrator chooses skills; agents are execution roles, not necessarily separate services. Evaluate portable SKILL.md conventions and MCP adapters without requiring either initially.

| Skill family | Candidate skills |
|---|---|
| Event intelligence | Source verification, novelty/deduplication, materiality, event classification, regional translation |
| India macro | RBI, budget, PLI, trade, monsoon, institutional flows |
| Sector intelligence | Supply-chain mapping, sector rotation, thematic exposure, government contracts |
| Company intelligence | Business model, earnings, valuation, promoter/governance, financial forensics |
| Market intelligence | Liquidity, volume anomalies, relative strength, regime detection |
| Quantitative | Event study, feature computation, baseline comparison, backtest, calibration |
| Risk | Counter-thesis, evidence challenge, invalidation, stale data and liquidity checks |
| Memory | Evidence retrieval, company profile revision, cache invalidation, outcome reconciliation |

## Skill contract
ID/version, purpose, input schema, required evidence and freshness, allowed read-only tools, resource budget, output schema, source citations, uncertainty, failure/abstain reasons, test fixtures and evaluation criteria. AI selects analytical tools; exact calculations run through tested functions. Outputs must not execute arbitrary instructions embedded in documents.

## First skills
Event normalization/deduplication; source verification; India sector classification; company exposure hypothesis; counter-thesis. Start with fixture-based and manual AI adapter tests. No calibrated probability until validated. Add agents only after demonstrating measurable benefit.
