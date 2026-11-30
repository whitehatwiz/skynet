# India-first intelligence requirements

Target Indian listed equities on NSE and BSE; global developments are inputs to India-specific research, not a separate foreign trading universe. Pilot with a manageable subset (Nifty 500 is a candidate, not a permanent limit). Expand to all eligible supported equities including BSE-only and SME where data and liquidity permit. Track excluded instruments and reasons. No live execution or derivatives in MVP.

## Coverage
Use ISIN and exchange-specific identifiers, track symbol changes, dual listings, listing/delisting dates, point-in-time index membership, suspensions, corporate actions, trading calendars, special sessions and liquidity. Preserve historical universe rather than reconstructing from today's stocks. Track last price, filing, research and event processing times by instrument; distinguish missing, stale and unsupported.

## India-specific intelligence
- RBI policy, INR, domestic liquidity, banking and NBFC exposure.
- Union/state budgets, government capex, PLI, tenders and confirmed contract awards.
- SEBI actions, promoter holdings/pledges, related-party transactions, auditor changes.
- FPI/DII disclosures, distinguish reporting periods and provisional/final values.
- Monsoon, agriculture, rural demand, energy imports, commodity prices, GST and industrial production.
- DGFT trade policies, tariffs, FTAs, China+1 and supply chains.
- Regional-language news: retain original source and translation uncertainty.
- SME/microcap coverage: stricter liquidity, governance and manipulation checks; abstain when inadequate.

## Example
A sourcing shift triggers an event with source timestamps and geography. Map likely Indian garment exporters, verify actual customer/capacity exposure, input costs and pricing power, and compare sector-relative market behaviour. Record contradictory evidence and no-signal cases. Never infer a company contract from industry news.

## Acceptance
Pilot includes deduplicated cross-listed company records, timestamped evidence, coverage report and known gaps. All market-wide claims must quantify actual eligible universe, scanned count and freshness. Real-time is a measured latency property, not a marketing label.
