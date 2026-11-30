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
