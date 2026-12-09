# Market data and signal contracts (SKY-001B)

Status: implemented in `src/skynet/contracts/`; verified only by synthetic unit tests. Local persistence is implemented in `src/skynet/storage/`; see [storage](storage.md). No feed, strategy, risk engine, replay or order component exists. Nothing here shows that any real market observation is correct, complete or live.

All contracts are standard-library frozen, slotted, keyword-only dataclasses. Construction validates every field at runtime and normalizes timestamps to UTC. Invalid input raises `ContractValidationError` (a `ValueError`) with a message `Contract.field: problem`. Contract validation never reads the system clock.

## Shared rules

| Rule | Behaviour |
|---|---|
| Timestamps | Must be timezone-aware `datetime`. Naive values, dates, strings and epoch numbers are rejected. Accepted values are converted to UTC (same instant). |
| Identifiers | Opaque, case-sensitive `str`; non-blank, at most 128 characters, no whitespace or control characters. Never trimmed or case-folded. |
| Free text | `rationale`, conditions and reasons must be non-blank `str` (at most 2000 characters). Not altered. |
| Prices | `Decimal` (an `int` is converted exactly). Finite and strictly positive. `float`, `str` and `bool` are rejected, never coerced. Values are never rounded: `Decimal("100.10")` stays `100.10`. Unit: INR per share. |
| Quantities, volume, sequence, revision | Strict `int`, minimum 0 (revision minimum 1). `bool`, `float`, `Decimal` and `str` are rejected. Unit: shares. |
| Enums | Contracts accept enum **members** only; a string such as `"NSE"` is rejected. Parse external text deliberately with `Exchange("NSE")` at the boundary. |
| Sequences | Tuples; lists are accepted and copied into tuples. Sets and strings are rejected. Duplicates are rejected. |
| Unavailable vs zero | `None` means the source did not supply the value. `0` is a real value. Fields that may be unavailable have no default and must be passed explicitly (`isin`, `event_timestamp`, `last_price`, `cumulative_volume`, `volume`, `last_event_at`, `last_receipt_at`). |
| Immutability | Records cannot be mutated after construction. Nested containers are tuples or immutable objects. `dataclasses.replace` creates a new, re-validated record. |

### Identifier stability and namespaces

* `instrument_id` is assigned by Skynet and is **not** a provider token or trading symbol. It must remain the same for the life of an exchange listing, including through symbol changes.
* `source_id` names the origin of observations (a feed, adapter or dataset). `update_id` is unique **within** a `source_id`; the global key is `(source_id, update_id)`. The same holds for `bar_id`.
* `strategy_id` + `version_id` identify a strategy definition together. `signal_id` is unique across signals.
* `evidence_refs`, `validation_evidence_refs`, `calibration_ref` are opaque references to evidence held elsewhere. This task creates none.
* Each contract that has one exposes `identity_key`. Two records with equal keys and unequal fields are a **conflicting duplicate**; the contracts make it detectable but do not decide how to resolve it.

## Instrument

An exchange listing of an Indian equity, independent of any data provider.

| Field | Meaning |
|---|---|
| `instrument_id` | Stable Skynet identifier of the exchange listing. |
| `exchange` | `NSE` or `BSE`. |
| `trading_symbol` | Symbol during the validity interval. Not a permanent identifier. |
| `currency` | `INR` (only value defined). |
| `listing_valid_from` / `listing_valid_to` | Half-open interval `[from, to)`; `to` is `None` when open-ended. `from < to` strictly. |
| `eligibility` | `ELIGIBLE`, `INELIGIBLE`, `UNKNOWN`. `UNKNOWN` is not eligibility. |
| `isin` | ISIN or `None` when legitimately unavailable. Format and check digit validated; **not** checked against any registry. |
| `company_id` | Optional provider-independent company identifier. |

Identity model: the listing (`instrument_id`) is separate from the security (`isin`) and the company (`company_id`). An NSE and a BSE listing of one security share an ISIN but are separate instruments with separate ids. A symbol change is a *new record with the same `instrument_id`*, the same exchange and a later, non-overlapping interval, so the security identity is not silently replaced. `identity_key` is `(instrument_id, listing_valid_from)`.

`validate_instrument_registry(records)` checks a supplied set for internal consistency, in O(n log n) time and O(n) auxiliary memory (records are grouped by `instrument_id` and by `(exchange, symbol)`, sorted by interval start and checked against a running maximum end; there is no all-pairs comparison). It rejects:

* one `instrument_id` spanning more than one exchange, or with overlapping intervals (nested, identical-start and identical-boundary intervals count as overlaps; an interval that starts exactly when the previous one ends does not; open-ended intervals extend to infinity);
* one `instrument_id` carrying two different **known** ISINs, or two different known `company_id` values;
* two different `instrument_id` values holding the same `(exchange, trading_symbol)` at the same time (reuse after the earlier holder's interval ends is allowed).

**Identity consistency.** `None` for `isin` or `company_id` means "unavailable" and is compatible with any known value, so an unknown ISIN may later become known (and a later record may omit it). Two *different known* values under one listing id are not silently accepted: that needs explicit identity reconciliation. ISINs can legitimately change in the real world (for example after some corporate actions), and this contract does not claim otherwise; **corporate-action and security-identity reconciliation is a future capability**, and until it exists such a change must be modelled deliberately (outside this registry check) rather than slipped into an existing listing id. The check is per listing id; it does not compare ISINs across different listing ids (NSE and BSE listings of one security legitimately share one).

It does not consult an exchange. The contracts make no claim that any instrument is real or currently listed.

```python
nse = Instrument(instrument_id="inst-nse-1", exchange=Exchange.NSE, trading_symbol="SYNTH",
                 currency=Currency.INR, listing_valid_from=start,
                 eligibility=EligibilityStatus.ELIGIBLE, isin="INE002A01018")
```

## MarketUpdate

One normalized observation of one instrument from one source.

| Field | Meaning |
|---|---|
| `update_id`, `instrument_id`, `source_id` | Identifiers; key is `(source_id, update_id)`. |
| `event_timestamp` | Source's own time; `None` only if the source supplied none. |
| `received_at` | When Skynet received it. |
| `source_sequence` | Optional source sequence number (int, minimum 0). |
| `last_price` | Last traded price or `None`. |
| `cumulative_volume` | Session running total in shares, or `None`. |
| `last_traded_quantity` | Optional size of the latest single trade in shares. |
| `best_bid`, `best_ask` | Optional positive prices. |
| `session` | `PRE_OPEN`, `REGULAR`, `POST_CLOSE`, `CLOSED`, `UNKNOWN`. Skynet defines no trading hours. |
| `quality_status`, `quality_reasons` | `OK` / `FLAGGED` / `UNUSABLE` with reasons. Default `OK` and none. |

**Volume semantics.** `cumulative_volume` is a running session total, not an increment; it resets at a session boundary and successive values must not be added. `last_traded_quantity` is an increment: the size of one trade. They are independent and neither is derived from the other, from price, or from price movement. A feed with price only leaves `cumulative_volume = None`; volume is never inferred.

**Missing timestamp.** `event_timestamp = None` is allowed only with `quality_status != OK` including `MISSING_EVENT_TIMESTAMP`; `received_at` is never substituted.

**Anomalies are flagged, not discarded.** Status `OK` requires no reasons; `FLAGGED` and `UNUSABLE` require at least one. Two conditions are *required* to be flagged: `event_timestamp > received_at` (`EVENT_AFTER_RECEIPT`) and `best_bid > best_ask` (`CROSSED_BOOK`). Other reasons (`SEQUENCE_GAP`, `SEQUENCE_REGRESSION`, `DUPLICATE_SUSPECTED`, `VOLUME_REGRESSION`, `STALE_SOURCE_TIMESTAMP`, `SOURCE_REPORTED_ANOMALY`) are recorded as reported by the producer; the contract does not detect them. No price bands are enforced. An update carrying no price, volume or quote is permitted.

```python
MarketUpdate(update_id="u1", instrument_id="inst-nse-1", source_id="synthetic-feed",
             event_timestamp=t, received_at=t + timedelta(milliseconds=5),
             last_price=Decimal("100.10"), cumulative_volume=1500,
             session=MarketSession.REGULAR)
```

## Bar

One revision of a normalized OHLCV interval. No aggregation is implemented.

| Field | Meaning |
|---|---|
| `bar_id`, `instrument_id`, `source_id` | Identifiers. `(source_id, bar_id)` names the interval. |
| `interval_start`, `interval_end` | Half-open `[start, end)`, `start < end`. |
| `available_at` | When this revision became known; basis for point-in-time use. |
| `open`, `high`, `low`, `close` | Positive finite `Decimal`. `high >= open, low, close` and `low <= open, high, close`. |
| `volume` | Shares traded **within the interval** (not cumulative); `None` unavailable, `0` none traded. |
| `status` | `COMPLETE` or `INCOMPLETE`; required, no default. |
| `revision` | Integer from 1 (default 1). |

* `COMPLETE`: `available_at >= interval_end`. Values are final **for that revision**.
* `INCOMPLETE`: a partial snapshot; `available_at >= interval_start`. It must not be used as a finalized historical observation. `Bar.is_complete` makes the distinction explicit.
* Revisions: a correction is a new record with a higher `revision`; `identity_key` is `(source_id, bar_id, revision)`. Earlier records are never edited. The contract does not check that revisions are consecutive or that a later revision is available later.
* `Bar.is_available_at(as_of)` compares against a caller-supplied time.

## Coverage

A recorded assessment of what was observed for one instrument from one source. It is not a monitor: it holds no thresholds, runs nothing and says nothing about whether a provider or feed is operational. `FRESH` means only that the assessor judged the observations current.

Fields: `instrument_id`, `source_id`, `assessed_at`, `last_event_at`, `last_receipt_at` (both nullable, neither later than `assessed_at`), `status`, `reasons`.

| Status | Requirements |
|---|---|
| `FRESH` | No reasons; **both** `last_event_at` and `last_receipt_at` known. A receipt with an unknown source event time is not FRESH; record it as `DEGRADED` with `MISSING_EVENT_TIMESTAMPS`. This is a deliberately conservative rule for the initial contract. |
| `MISSING` | No observation (both timestamps `None`); at least one of `NO_OBSERVATIONS`, `SUBSCRIPTION_NOT_ESTABLISHED`. |
| `STALE` | At least one observation timestamp; at least one of `STALE_EVENT_TIME` (needs `last_event_at`), `STALE_RECEIPT_TIME` (needs `last_receipt_at`). |
| `UNSUPPORTED` | At least one of `UNSUPPORTED_INSTRUMENT`, `UNSUPPORTED_FIELD`, `NOT_ENTITLED`. |
| `DEGRADED` | At least one of `SEQUENCE_GAP`, `DATA_QUALITY_FLAGGED`, `PARTIAL_FIELDS`, `MISSING_EVENT_TIMESTAMPS`, `RECONNECT_UNRECONCILED`. |

Reasons from another status's group are rejected. `last_event_at` and `last_receipt_at` are independent summaries; the contract does not guarantee they describe the same observation, so no ordering between them is enforced and no event time is ever inferred from a receipt time. No freshness threshold or monitor exists.

## StrategyVersion

An immutable strategy *definition* with a validation status. No strategy is implemented.

| Field | Meaning |
|---|---|
| `strategy_id`, `version_id` | Together the identity. |
| `required_fields` | Non-empty, unique `MarketDataField` members. |
| `horizon` | `INTRADAY`, `DAYS_1`, `DAYS_5`, `DAYS_20`, `DAYS_60` (trading days). |
| `parameters` | `StrategyParameters`: key-sorted immutable pairs with `str`/`int`/`bool`/`Decimal` values (floats rejected). Build with `StrategyParameters.from_mapping`. |
| `validation_status` | Default `UNVALIDATED`; also `REJECTED`, `HISTORICALLY_VALIDATED`, `PAPER_VALIDATED`. |
| `validation_evidence_refs` | Required (non-empty) for the two `*_VALIDATED` statuses. |

Fingerprints are `sha256:` + SHA-256 of a canonical JSON encoding (sorted keys, compact separators, ASCII). Each parameter is encoded as `[key, type, text]` with `type` one of `bool`, `int`, `decimal`, `str`, so `1`, `"1"`, `True` and `Decimal(1)` all differ.

Canonical `Decimal` encoding (exact and independent of the active `decimal` context; it never rounds and never calls `normalize()`): take `Decimal.as_tuple()` = (sign, digits, exponent); drop trailing zero digits, adding the number removed to the exponent; zero of either sign (and any exponent) encodes as `"0"`; otherwise the text is `[-]<digits>E<exponent>`, meaning digits x 10^exponent. Examples: `1`, `1.0`, `1.000` and `10E-1` -> `1E0`; `100`, `1E+2` -> `1E2`; `-2.50` -> `-25E-1`; `1E+999999` -> `1E999999` (no digit expansion); `-0` and `0E+5` -> `0`. All significant digits are preserved, so values differing in the 30th digit have different fingerprints. Non-finite Decimals, floats and None are rejected before encoding, and integers beyond Python's integer-to-string digit limit raise a validation error.

 `parameter_fingerprint` covers parameters only. `definition_fingerprint` covers id, version, required fields (order-independent), horizon and parameters, and excludes validation status. The contract cannot stop someone constructing a *different* definition under an existing key, but `identity_key` equal with differing `definition_fingerprint` exposes that conflict; changed parameters must use a new `version_id`.

No default status claims validation, and the contract never promotes a version. **No validation status authorizes real-money trading.** Real trading remains disabled and out of scope; historical validation is a research gate only.

## SignalCandidate

A research or paper-trading candidate. It is not an order: there is no quantity, price, side, order type or account field, and `SignalCandidate.is_executable` is `False`. Long-only; no short selling or derivatives.

| Field | Meaning |
|---|---|
| `signal_id`, `instrument_id`, `strategy_id`, `strategy_version_id` | Identifiers. |
| `classification` | `BUY_CANDIDATE`, `EXIT_CANDIDATE`, `HOLD`, `WATCH`, `AVOID`, `ABSTAIN`. |
| `horizon` | `ResearchHorizon`. |
| `generated_at`, `data_cutoff_at`, `expires_at` | `data_cutoff_at <= generated_at < expires_at`. |
| `position_context` | `NO_POSITION`, `LONG_POSITION`, `UNKNOWN`; required. |
| `rationale` | Required non-blank text. |
| `invalidation_condition` | Required for `BUY_CANDIDATE`; optional otherwise. |
| `evidence_refs` | Optional unique opaque references. |
| `risk_status`, `risk_reason` | Default `NOT_EVALUATED`. `REJECTED` requires a reason. |
| `probability`, `calibration_ref` | Default `None`. See below. |

* `EXIT_CANDIDATE` requires `LONG_POSITION`. A `BUY_CANDIDATE` creates no position and does not require or imply one. `HOLD` has no position requirement.
* `is_expired_at(evaluation_time)` returns `evaluation_time >= expires_at` using only the supplied time (the expiry instant itself is expired).
* Only `CLEARED` is cleared (`is_risk_cleared`). `NOT_EVALUATED`, `UNKNOWN` and `REJECTED` never are. The contract performs no risk evaluation; `CLEARED` is for a future deterministic risk gate.
* `probability` must be a finite `Decimal` (or `int`) in [0, 1] and must come with `calibration_ref`; a `calibration_ref` without a probability is rejected. Skynet generates neither.

## Limitations

* Validation is structural: it cannot tell whether a price is plausible, a bar is correct, an ISIN exists, or an evidence reference resolves.
* No cross-record checks except `validate_instrument_registry`; gaps, duplicates, out-of-order updates, revision ordering and volume regressions are not detected, only representable.
* Serialization and persistence formats are defined in [storage](storage.md). Replay format remains pending. Enums are `StrEnum` so values are stable strings.
* Contracts are defined with INR/NSE/BSE only; other currencies or venues need a deliberate extension.
* `HOLD`, `WATCH`, `AVOID` and `ABSTAIN` have no extra semantic rules beyond the common ones.
