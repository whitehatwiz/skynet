"""Closed vocabularies used by the contracts.

All enums are ``StrEnum`` so their values are stable, human-readable strings suitable for
later persistence. Contracts accept enum *members* only: a raw string such as ``"NSE"`` is
rejected rather than silently coerced. Parse external text explicitly with ``Exchange("NSE")``
at the system boundary, where an invalid value raises ``ValueError``.
"""

from enum import StrEnum


class Exchange(StrEnum):
    NSE = "NSE"
    BSE = "BSE"


class Currency(StrEnum):
    """Listing currency. Only INR is defined because the contracts model Indian equities."""

    INR = "INR"


class EligibilityStatus(StrEnum):
    """Whether Skynet may consider the listing. ``UNKNOWN`` is never treated as eligible."""

    ELIGIBLE = "ELIGIBLE"
    INELIGIBLE = "INELIGIBLE"
    UNKNOWN = "UNKNOWN"


class MarketSession(StrEnum):
    """Session context reported with an observation. Skynet defines no trading hours."""

    PRE_OPEN = "PRE_OPEN"
    REGULAR = "REGULAR"
    POST_CLOSE = "POST_CLOSE"
    CLOSED = "CLOSED"
    UNKNOWN = "UNKNOWN"


class DataQualityStatus(StrEnum):
    """Quality verdict for one observation. Anomalies are retained and flagged, not dropped."""

    OK = "OK"
    FLAGGED = "FLAGGED"  # usable with caution; see reasons
    UNUSABLE = "UNUSABLE"  # retained for audit; must not drive signals


class DataQualityReason(StrEnum):
    MISSING_EVENT_TIMESTAMP = "MISSING_EVENT_TIMESTAMP"
    EVENT_AFTER_RECEIPT = "EVENT_AFTER_RECEIPT"
    CROSSED_BOOK = "CROSSED_BOOK"
    SEQUENCE_GAP = "SEQUENCE_GAP"
    SEQUENCE_REGRESSION = "SEQUENCE_REGRESSION"
    DUPLICATE_SUSPECTED = "DUPLICATE_SUSPECTED"
    VOLUME_REGRESSION = "VOLUME_REGRESSION"
    STALE_SOURCE_TIMESTAMP = "STALE_SOURCE_TIMESTAMP"
    SOURCE_REPORTED_ANOMALY = "SOURCE_REPORTED_ANOMALY"


class BarStatus(StrEnum):
    INCOMPLETE = "INCOMPLETE"  # partial snapshot of an interval still open or not yet final
    COMPLETE = "COMPLETE"  # interval has ended and values are final for this revision


class CoverageStatus(StrEnum):
    FRESH = "FRESH"
    STALE = "STALE"
    MISSING = "MISSING"
    UNSUPPORTED = "UNSUPPORTED"
    DEGRADED = "DEGRADED"


class CoverageReason(StrEnum):
    # MISSING: nothing has been observed.
    NO_OBSERVATIONS = "NO_OBSERVATIONS"
    SUBSCRIPTION_NOT_ESTABLISHED = "SUBSCRIPTION_NOT_ESTABLISHED"
    # STALE: something was observed, but the caller judged it too old.
    STALE_EVENT_TIME = "STALE_EVENT_TIME"
    STALE_RECEIPT_TIME = "STALE_RECEIPT_TIME"
    # UNSUPPORTED: the source cannot or may not provide this instrument or field.
    UNSUPPORTED_INSTRUMENT = "UNSUPPORTED_INSTRUMENT"
    UNSUPPORTED_FIELD = "UNSUPPORTED_FIELD"
    NOT_ENTITLED = "NOT_ENTITLED"
    # DEGRADED: observations exist but are incomplete or untrustworthy.
    SEQUENCE_GAP = "SEQUENCE_GAP"
    DATA_QUALITY_FLAGGED = "DATA_QUALITY_FLAGGED"
    PARTIAL_FIELDS = "PARTIAL_FIELDS"
    MISSING_EVENT_TIMESTAMPS = "MISSING_EVENT_TIMESTAMPS"
    RECONNECT_UNRECONCILED = "RECONNECT_UNRECONCILED"


class ResearchHorizon(StrEnum):
    """Intended research horizon. ``DAYS_n`` means n trading days."""

    INTRADAY = "INTRADAY"
    DAYS_1 = "DAYS_1"
    DAYS_5 = "DAYS_5"
    DAYS_20 = "DAYS_20"
    DAYS_60 = "DAYS_60"


class MarketDataField(StrEnum):
    """Market-data fields a strategy may require (fields, not provider-specific names)."""

    LAST_PRICE = "LAST_PRICE"
    CUMULATIVE_VOLUME = "CUMULATIVE_VOLUME"
    LAST_TRADED_QUANTITY = "LAST_TRADED_QUANTITY"
    BEST_BID = "BEST_BID"
    BEST_ASK = "BEST_ASK"
    BAR_OPEN = "BAR_OPEN"
    BAR_HIGH = "BAR_HIGH"
    BAR_LOW = "BAR_LOW"
    BAR_CLOSE = "BAR_CLOSE"
    BAR_VOLUME = "BAR_VOLUME"


class StrategyValidationStatus(StrEnum):
    """Evidence-based status of a strategy version. No status authorizes real trading."""

    UNVALIDATED = "UNVALIDATED"
    REJECTED = "REJECTED"
    HISTORICALLY_VALIDATED = "HISTORICALLY_VALIDATED"
    PAPER_VALIDATED = "PAPER_VALIDATED"


class SignalClassification(StrEnum):
    BUY_CANDIDATE = "BUY_CANDIDATE"
    EXIT_CANDIDATE = "EXIT_CANDIDATE"
    HOLD = "HOLD"
    WATCH = "WATCH"
    AVOID = "AVOID"
    ABSTAIN = "ABSTAIN"


class PositionContext(StrEnum):
    """Paper/research position the signal was evaluated against. Long-only; no shorts."""

    NO_POSITION = "NO_POSITION"
    LONG_POSITION = "LONG_POSITION"
    UNKNOWN = "UNKNOWN"


class RiskStatus(StrEnum):
    """Outcome of a (future) deterministic risk gate. Only ``CLEARED`` means cleared."""

    NOT_EVALUATED = "NOT_EVALUATED"
    CLEARED = "CLEARED"
    REJECTED = "REJECTED"
    UNKNOWN = "UNKNOWN"
