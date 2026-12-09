# Core intelligence operating workflow
Status: design only. Updated 2026-12-09; see ADR 0002 and roadmap v0.4. India-first, private research, no live orders. Subscription ceiling INR 1999/month; zero incremental spend.

## Operating loops
1. Universe reconciliation: ingest permitted instrument master; deduplicate by ISIN while retaining exchange listings; maintain eligible/excluded counts and reasons.
2. Market observation: update every eligible instrument from entitled feed mode; maintain exchange timestamps, freshness and sequence gaps; reconnect with bounded backoff and reconcile missing intervals. LTPC is not full depth or volume: do not infer unavailable fields.
3. Market-first triggering: deterministic features and versioned strategy hypotheses run on eligible fresh data; route material anomalies to bounded research. Reject stale or incomplete inputs, expire candidates independently of AI, and record all decisions. The following event observation is contextual, not a prerequisite.

3a. Event observation: collect permitted filings, policies and news; retain source and availability timestamps; deduplicate exact documents and cluster related events, preserving independent corroboration.
4. Research scheduling: enqueue material company/sector events, abnormal market behaviour, scheduled fundamental refreshes and overdue coverage. Fairness: age pending jobs, track unprocessed instruments, and reconcile all eligible companies daily; no silent exclusions.
5. Research orchestration: resolve instrument identity, load point-in-time evidence and relevant memory, run event and exposure skills, call tested computational tools for historical/financial checks, generate bull/base/bear thesis; separate risk review challenges evidence. Persist report or abstention before outcome.
6. Outcome loop: at each horizon reconcile actual eligible market outcome and benchmark, fees and limitations; append outcome; evaluate frozen model/skill versions. No automatic production model changes.
7. Operations loop: monitor queue lag, source freshness, gaps, research coverage, quota, spend, errors and expiry. Continue permitted ingestion during AI outage; pause AI on quota exhaustion, resume only when allowed. Expired jobs revalidate evidence before processing.

## State machine
DISCOVERED -> NORMALIZED -> VERIFIED or QUARANTINED -> MAPPED -> QUEUED -> RUNNING -> REVIEW -> RECORDED or ABSTAINED -> OUTCOME_PENDING -> EVALUATED. Failures carry reason, retry deadline and attempt count; terminal failures enter dead-letter review. Idempotency key includes event version, instrument, horizon and skill/model version. Revisions append; never rewrite original forecast. No report can bypass evidence and risk gate.

## Scheduler (provisional local time IST)
Pre-market: reconcile universe/calendar, overnight events, stale profiles. Market hours: permitted stream and event polling, queue on material changes; no fixed claim of feed frequency. After close: reconcile gaps, snapshots and coverage; generate daily research digest. Weekly: sector themes and outstanding stale profiles. Monthly: cost, quality and calibration review. Use actual exchange sessions, holidays and auction rules; store UTC. Start manual CLI; add scheduled jobs only after feasibility and security gates.

## Evidence and memory
Separate source metadata, expiring permitted payload, canonical event, exposure hypothesis, company profile, research run, signal and outcome. Every factual claim references evidence ID and as-of timestamp. Cache key includes source/version, content hash, permission scope, skill/model version and cutoff where relevant. Invalidate on corrections, new material evidence, licence expiry or changed model. Keep permitted derived records; do not retain restricted source payload in immutable ledger. Track missing evidence and contradictory sources. Relationship hypotheses require explicit source support; no inferred customer contracts.

## Coverage and budget metrics
Eligible unique companies and exchange listings; observed count and percent, source-specific coverage, freshness quantiles, latest complete analysis timestamp, overdue count, queue age, abstention and failure counts. Track provider/model, calls, tokens when exposed, latency, cache hits, compute/storage, actual billed and estimated costs separately. Unknown cost is null. Hard zero incremental spend; no paid fallback. Coverage means observation and scheduled assessment, not full LLM re-analysis of each stock on every tick.

## Research gates
- Approved source and purpose, external processing allowed before transmitting any source data.
- Valid instrument identity and timestamps; missing/stale fields trigger explicit downgrade or abstention.
- Corroboration and evidence quality; event impact is a hypothesis until company exposure established.
- Numerical claims computed from validated data; model output schema checked, citations resolved, risk review recorded.
- Forecast probability null until calibrated; no trade recommendations presented as guarantees.
- No broker write tools, paid calls, public distribution or automatic trading.

## First vertical slice
Synthetic policy event -> normalize/dedup -> map two synthetic companies -> fixture/manual research adapter -> counter-thesis -> append report and coverage/usage records -> CLI read. Tests: duplicate replay, source failure, stale evidence, invalid citations, injection, quota exhaustion, crash/restart, ledger immutability, zero-spend enforcement. No real market signals from fixtures. Then approved real source and runtime feasibility spikes, independently.
