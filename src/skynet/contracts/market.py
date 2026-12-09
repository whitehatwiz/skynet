"""Normalized market observations: ``MarketUpdate`` (tick-level) and ``Bar`` (OHLCV interval)."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from skynet.contracts.enums import (
    BarStatus,
    DataQualityReason,
    DataQualityStatus,
    MarketSession,
)
from skynet.contracts.validation import (
    ContractValidationError,
    assign,
    contract_validator,
    optional,
    require_enum,
    require_enum_tuple,
    require_identifier,
    require_int,
    require_price,
    require_utc,
)


@dataclass(frozen=True, slots=True, kw_only=True)
class MarketUpdate:
    """One normalized observation for one instrument from one source.

    Identity: ``update_id`` is unique within ``source_id`` only; the global key is
    ``(source_id, update_id)`` (:attr:`identity_key`). ``instrument_id`` uses Skynet's namespace
    (see :class:`~skynet.contracts.instruments.Instrument`), not the provider's.

    Unavailable vs zero: ``None`` always means *the source did not supply this*. ``0`` is a
    genuine value (for example no shares traded yet). A feed carrying only last price cannot
    support volume; its ``cumulative_volume`` stays ``None``. Nothing here infers volume, quantity
    or timestamps from other fields.

    Volume semantics:

    * ``cumulative_volume`` is the running total traded in the current session up to this
      update (units: shares). It resets at a session boundary. Do not add successive values.
    * ``last_traded_quantity`` is the size of the single most recent trade (units: shares),
      an increment, not a total. The two are independent fields and neither implies the other.

    Timestamps: ``event_timestamp`` is the source's own time and is ``None`` only when the
    source supplied none; that case must be flagged ``MISSING_EVENT_TIMESTAMP`` and is never
    filled from ``received_at``. ``received_at`` is when Skynet received the update.

    Feed anomalies are representable but never silent. If ``event_timestamp`` is later than
    ``received_at`` the record must carry ``EVENT_AFTER_RECEIPT``; if ``best_bid`` exceeds
    ``best_ask`` it must carry ``CROSSED_BOOK``. Prices are ``Decimal`` in INR per share and
    must be positive when present. No price bands or trading hours are enforced.
    """

    update_id: str
    instrument_id: str
    source_id: str
    event_timestamp: datetime | None
    received_at: datetime
    source_sequence: int | None = None
    last_price: Decimal | None
    cumulative_volume: int | None
    last_traded_quantity: int | None = None
    best_bid: Decimal | None = None
    best_ask: Decimal | None = None
    session: MarketSession
    quality_status: DataQualityStatus = DataQualityStatus.OK
    quality_reasons: tuple[DataQualityReason, ...] = ()

    @contract_validator("MarketUpdate")
    def __post_init__(self) -> None:
        assign(self, "update_id", require_identifier("update_id", self.update_id))
        assign(self, "instrument_id", require_identifier("instrument_id", self.instrument_id))
        assign(self, "source_id", require_identifier("source_id", self.source_id))
        event = optional(require_utc, "event_timestamp", self.event_timestamp)
        received = require_utc("received_at", self.received_at)
        assign(self, "event_timestamp", event)
        assign(self, "received_at", received)
        assign(
            self,
            "source_sequence",
            optional(require_int, "source_sequence", self.source_sequence, minimum=0),
        )
        assign(self, "last_price", optional(require_price, "last_price", self.last_price))
        assign(
            self,
            "cumulative_volume",
            optional(require_int, "cumulative_volume", self.cumulative_volume, minimum=0),
        )
        assign(
            self,
            "last_traded_quantity",
            optional(require_int, "last_traded_quantity", self.last_traded_quantity, minimum=0),
        )
        bid = optional(require_price, "best_bid", self.best_bid)
        ask = optional(require_price, "best_ask", self.best_ask)
        assign(self, "best_bid", bid)
        assign(self, "best_ask", ask)
        assign(self, "session", require_enum("session", MarketSession, self.session))
        status = require_enum("quality_status", DataQualityStatus, self.quality_status)
        reasons = require_enum_tuple(
            "quality_reasons", DataQualityReason, self.quality_reasons, allow_empty=True
        )
        assign(self, "quality_status", status)
        assign(self, "quality_reasons", reasons)

        if status is DataQualityStatus.OK and reasons:
            raise ContractValidationError("quality_reasons", "must be empty when status is OK")
        if status is not DataQualityStatus.OK and not reasons:
            raise ContractValidationError(
                "quality_reasons", f"required when status is {status.name}"
            )
        if event is None:
            _require_flag(
                reasons, DataQualityReason.MISSING_EVENT_TIMESTAMP, "event_timestamp is None"
            )
        elif event > received:
            _require_flag(reasons, DataQualityReason.EVENT_AFTER_RECEIPT, "event is after receipt")
        if bid is not None and ask is not None and bid > ask:
            _require_flag(reasons, DataQualityReason.CROSSED_BOOK, "best_bid exceeds best_ask")

    @property
    def identity_key(self) -> tuple[str, str]:
        """``(source_id, update_id)``; two records with equal keys but unequal fields conflict."""
        return (self.source_id, self.update_id)


def _require_flag(
    reasons: tuple[DataQualityReason, ...], needed: DataQualityReason, condition: str
) -> None:
    if needed not in reasons:
        raise ContractValidationError("quality_reasons", f"{condition}: must include {needed.name}")


@dataclass(frozen=True, slots=True, kw_only=True)
class Bar:
    """One normalized OHLCV interval snapshot (a single *revision* of a bar).

    Identity: ``(source_id, bar_id)`` names the interval; ``(source_id, bar_id, revision)``
    (:attr:`identity_key`) names one revision. Revisions start at 1 and a correction is a new
    record with a higher revision; existing records are never edited. Two records with the same
    key but different fields indicate a conflicting duplicate.

    Interval ``[interval_start, interval_end)`` is half-open and ``interval_start < interval_end``.
    ``available_at`` is when this revision became known to Skynet and underpins point-in-time
    use: consumers must not use a bar before ``available_at`` (see :meth:`is_available_at`).

    ``status`` is explicit. ``COMPLETE`` means the interval has ended and values are final *for
    this revision*; its ``available_at`` must not precede ``interval_end``. ``INCOMPLETE`` is a
    partial snapshot and must never be treated as a finalized historical observation; it can only
    be available once the interval has started. Prices are ``Decimal`` INR, finite and positive
    with ``low <= open, close <= high``. ``volume`` is shares traded within the interval only
    (not cumulative); ``None`` means unavailable, ``0`` means genuinely nothing traded. This
    contract performs no aggregation.
    """

    bar_id: str
    instrument_id: str
    source_id: str
    interval_start: datetime
    interval_end: datetime
    available_at: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int | None
    status: BarStatus
    revision: int = 1

    @contract_validator("Bar")
    def __post_init__(self) -> None:
        assign(self, "bar_id", require_identifier("bar_id", self.bar_id))
        assign(self, "instrument_id", require_identifier("instrument_id", self.instrument_id))
        assign(self, "source_id", require_identifier("source_id", self.source_id))
        start = require_utc("interval_start", self.interval_start)
        end = require_utc("interval_end", self.interval_end)
        available = require_utc("available_at", self.available_at)
        if not start < end:
            raise ContractValidationError(
                "interval_start/interval_end", "start must be strictly before end"
            )
        assign(self, "interval_start", start)
        assign(self, "interval_end", end)
        assign(self, "available_at", available)

        open_, high, low, close = (
            require_price("open", self.open),
            require_price("high", self.high),
            require_price("low", self.low),
            require_price("close", self.close),
        )
        if high < max(open_, low, close):
            raise ContractValidationError("high", "must be >= open, low and close")
        if low > min(open_, high, close):
            raise ContractValidationError("low", "must be <= open, high and close")
        assign(self, "open", open_)
        assign(self, "high", high)
        assign(self, "low", low)
        assign(self, "close", close)
        assign(self, "volume", optional(require_int, "volume", self.volume, minimum=0))

        status = require_enum("status", BarStatus, self.status)
        assign(self, "status", status)
        if status is BarStatus.COMPLETE and available < end:
            raise ContractValidationError(
                "available_at", "a COMPLETE bar cannot be available before interval_end"
            )
        if status is BarStatus.INCOMPLETE and available < start:
            raise ContractValidationError(
                "available_at", "a bar cannot be available before interval_start"
            )
        assign(self, "revision", require_int("revision", self.revision, minimum=1))

    @property
    def is_complete(self) -> bool:
        return self.status is BarStatus.COMPLETE

    @property
    def identity_key(self) -> tuple[str, str, int]:
        """``(source_id, bar_id, revision)``."""
        return (self.source_id, self.bar_id, self.revision)

    def is_available_at(self, as_of: datetime) -> bool:
        """Point-in-time check using an explicitly supplied timestamp."""
        return require_utc("as_of", as_of) >= self.available_at
