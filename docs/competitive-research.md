# Competitive research catalogue
Status: preliminary references from prior research; not a code audit or adoption approval. Recheck upstream existence, current licence, dependencies, maintenance, data rights and reproducibility before reuse. Do not interpret vendor claims as validated returns.

| Reference | Idea to evaluate | Adoption approach |
|---|---|---|
| [TradingAgents](https://github.com/TauricResearch/TradingAgents) | Analyst roles, bull/bear debate, risk review | Study orchestration; avoid duplicate correlated reasoning |
| [Anthropic financial services](https://github.com/anthropics/financial-services) | Domain skills, tool boundaries | Study portable workflow structure; verify repository and licence |
| [Claude Trading Skills](https://github.com/tradermonty/claude-trading-skills) | Reusable research procedures | Review individual skills and India applicability |
| [CC Equity Research](https://github.com/prof-little-bear/cc-equity-research) | Thematic and supply-chain research | Candidate for methodology review |
| [MarketBrief](https://github.com/yukipanpan/marketbrief) | Scheduled intelligence and distribution | Evaluate deduplication and failure recovery |
| [FinRobot](https://github.com/AI4Finance-Foundation/FinRobot) | Financial tools and document analysis | Evaluate report workflows |
| [OpenBB](https://github.com/OpenBB-finance/OpenBB) | Provider abstraction | Check India coverage and provider licences |
| [Qlib](https://github.com/microsoft/qlib) | Quantitative evaluation | Compare with simpler baselines |
| [RD-Agent](https://github.com/microsoft/RD-Agent) | Automated experimentation | Sandbox; no self-promotion of models |
| [FinMem](https://arxiv.org/abs/2311.13743) | Layered financial memory | Evaluate retrieval and retention |
| [RavenPack](https://www.ravenpack.com/) | Event taxonomy, relevance, novelty | Architectural inspiration only |
| [AI Hedge Fund](https://github.com/virattt/ai-hedge-fund) | Analyst workflows and risk | Study decision traceability |
| [AI-Trader](https://github.com/HKUDS/AI-Trader) | Prospective evaluation | Study contamination controls |
| [Fincept Terminal](https://github.com/Fincept-Corporation/FinceptTerminal) | Integrated financial research | Review copyleft implications before any reuse |
| [FinStack MCP](https://github.com/finstacklabs/finstack-mcp) | India-oriented data tools | Verify endpoints and rights |
| [NSE Research MCP](https://github.com/sanjeev0291/nse-research-mcp) | Indian disclosures | Verify access mechanism and terms |
| [India Market MCP](https://github.com/kcodweb/india-market-mcp) | Indian market tools | Verify data provenance |
| [GDELT](https://www.gdeltproject.org/) | Global event discovery | Pilot relevance, latency and noise |

## Evaluation queue
First inspect TradingAgents, Anthropic financial services, Qlib, FinMem, and official NSE data interfaces. Record pinned commit/version, SPDX licence and compatibility, dependencies, test results, source rights, latency, cost and adopt/adapt/reject rationale. No code imported, licences independently verified or benchmarks reproduced in this document. Build our own minimal contracts before choosing a framework.

## Targeted upstream review — 2026-11-30
- [TradingAgents graph setup](https://github.com/TauricResearch/TradingAgents/blob/main/tradingagents/graph/setup.py) and [graph execution](https://github.com/TauricResearch/TradingAgents/blob/main/tradingagents/graph/trading_graph.py): parallel analyst branches, bounded tool/debate rounds and coordinated synthesis. Adapt bounded execution and checkpoint ideas, not the full dependency graph. Our first workflow uses a single orchestrator and explicit persisted states.
- [Anthropic financial services](https://github.com/anthropics/financial-services) and its [skill creator](https://github.com/anthropics/financial-services/tree/main/plugins/vertical-plugins/financial-analysis/skills/skill-creator): separate financial verticals, skills, connectors and references. Adapt the skill contract pattern; no copying without licence verification.
- [FinMem paper](https://arxiv.org/abs/2311.13743): layered memory, profiling and decision modules. Adopt separated cache, working hypotheses and durable evidence; reject unvalidated memory-driven trading scores.
- [Qlib](https://github.com/microsoft/qlib) and [licence](https://github.com/microsoft/qlib/blob/main/LICENSE): modular quantitative workflows and point-in-time support; MIT licence documented. Defer dependency until baseline evaluation needs warrant it; separately review data rights.
Review based on publicly indexed upstream documentation and selected source-file descriptions, not full local checkout or execution. No external source code incorporated, no comparative benchmarks or pinned dependency audit. See ADR 0001 for decisions.

## Market-first research queue (2026-12-09)
See [Sprint 000](sprint-000.md) for 14 additional candidate repositories, strategy registry and executable audit requirements. No upstream adoption or financial results independently verified.
