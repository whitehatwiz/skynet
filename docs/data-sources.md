# Data source catalogue

All entries are candidates, not approved integrations. Public availability does not establish automated access, storage or redistribution rights. Verify terms, pricing, authentication, quotas, historical coverage, latency and permitted retention before enabling adapters.

| Source | Use | Initial access investigation |
|---|---|---|
| [NSE](https://www.nseindia.com/) / [NSE MCP](https://www.nseindia.com/nse-mcp) | Market data and filings | Verify official interface, permitted bulk coverage and cost |
| [BSE](https://www.bseindia.com/) | Filings and BSE-exclusive listings | Verify permitted APIs/feeds |
| [Zerodha MCP](https://github.com/zerodha/kite-mcp-server) | Broker market data | Check entitlement, read-only tools, cost; no trading |
| [RBI](https://www.rbi.org.in/) | Monetary and banking indicators | Official releases and permitted datasets |
| [SEBI](https://www.sebi.gov.in/) | Rules and enforcement | Official releases |
| [PIB](https://pib.gov.in/) | Policy events | Permitted official feeds |
| [MOSPI](https://www.mospi.gov.in/) | GDP, CPI, IIP | Release dates and revisions |
| [DGFT](https://www.dgft.gov.in/) | Trade policy | Official notifications |
| [India Budget](https://www.indiabudget.gov.in/) | Fiscal policy | Budget documents |
| [IMD](https://mausam.imd.gov.in/) | Weather and monsoon | Verify API and usage conditions |
| [NSDL](https://www.fpi.nsdl.co.in/) | Foreign investment | Publication cadence and definitions |
| [CCI](https://www.cci.gov.in/) | Competition and approvals | Official orders |
| [GeM](https://gem.gov.in/) | Procurement | Verify accessible award data and usage |
| [GDELT](https://www.gdeltproject.org/) | Global event discovery | Pilot data access; underlying article rights separate |
| Company investor relations | Annual reports, earnings | Terms and as-of versions |
| Licensed news/broker feeds | Live news and prices | Deferred pending budget and rights |

## Provider approval record
Record owner, endpoint, licence/terms URL and date, permission scope, quotas, freshness, costs, retention, attribution, coverage, failure mode and approved status. Unknown means disabled. Never bypass paywalls, access controls or quotas.

## Adapter requirements
Stable source IDs, source/publication/availability/ingestion timestamps, content hash, schema version, permitted evidence pointer, retries/backoff, rate limits, explicit missing/stale status. Cache only permitted content with TTL and invalidation. Keep durable derived research only as permitted. Use synthetic fixtures until a source is approved. Measure source-to-ingestion delay and coverage; no claim of live data until measured.

## Official documentation review — 2026-11-30

| Candidate | Documented capability | Decision |
|---|---|---|
| [Upstox Analytics Token](https://upstox.com/developer/api-documentation/announcements/analytics-token/) | Free, read-only, one-year credential; market data, historical, fundamentals, news and WebSocket categories | First feasibility test; no account/token created |
| [Upstox usage policy](https://upstox.com/developer/api-documentation/api-usage-policy/) | Private analysis, local storage, long-term retention, ML research and personal paper trading allowed; redistribution prohibited | Private local use only; clarify external AI processing and derived outputs before sending provider data to models |
| [Upstox feed V3](https://upstox.com/developer/api-documentation/v3/get-market-data-feed/) | Standard two connections; up to 5000 instrument keys in LTPC mode; full mode limits differ | Verify instrument entitlement, combined limits, latency, reconnection and gaps; never infer full market coverage |
| [Angel One SmartAPI](https://smartapi.angelone.in/faq) | Advertises free historical data and live WebSocket | Alternative; verify account requirements and data rights |
| [NSE MCP](https://www.nseindia.in/nse-mcp) | Bhavcopy: 3500+ equities, five years, daily refresh, up to three months of history per call; separate CM Market Live interface; no key/sign-up advertised | Informational research only; no unrestricted streaming assumption; no training/fine-tuning rights granted |
| [NSE reports](https://www.nseindia.in/all-reports) | Public daily bhavcopy and security files | Verify automated acquisition and retention rights before ingestion |
| [Zerodha MCP](https://zerodha.com/products/mcp/) | Free interactive assistant integration; market and account functions | Read-only allowlist only; verify quotas and usage rights |
| [Kite Connect](https://zerodha.com/products/api/) | INR 500/month live and historical data plan; free personal API excludes these | Paid fallback; disabled |
| [GDELT](https://gdeltproject.org/data.html) | Global knowledge graph refreshed every 15 minutes | Event discovery pilot; test India relevance; publisher rights separate |

NSE MCP endpoints documented: https://mcp.nseindia.in/bhavcopy/cm/mcp and https://mcp.nseindia.in/cmmkt/mcp . NSE disclaimer restricts commercial use and does not grant training or fine-tuning permission. See [data usage policy](https://betanseapi.nseindia.com/static/market-data/nse-data-policy) and [non-display data](https://www.nseindia.com/static/market-data/non-display-data). Public access is not blanket permission.

All findings are documentation-level only. No authentication, endpoint tests, bulk download or load tests performed. No source is approved for automated production use yet.

## Market-first feasibility priorities (2026-12-09)
Keep Upstox Analytics as initial candidate per prior documentation; evaluate Angel One and DhanHQ as alternatives subject to fresh official terms and costs. Zerodha MCP and NSE MCP are on-demand research candidates, not presumed continuous streams. Compare coverage and modes for actual price, cumulative volume and depth fields; missing fields disable dependent strategies. Measure exchange-to-receipt delay, gaps, reconnect and entitlement. No new provider approved, no paid fallback enabled. DhanHQ documentation: https://dhanhq.co/docs/v2/live-market-feed/ .
