"""Synthetic builders for contract tests. All values are invented; nothing is real market data."""

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from skynet.contracts import (
    Bar,
    BarStatus,
    Coverage,
    CoverageReason,
    CoverageStatus,
    Currency,
    EligibilityStatus,
    Exchange,
    Instrument,
    MarketDataField,
    MarketSession,
    MarketUpdate,
    PositionContext,
    ResearchHorizon,
    SignalCandidate,
    SignalClassification,
    StrategyParameters,
    StrategyVersion,
)

T0 = datetime(2026, 1, 5, 4, 0, tzinfo=UTC)  # synthetic instant, not a market-hours claim
IST = timezone(timedelta(hours=5, minutes=30))
SYNTHETIC_ISIN = "INE002A01018"  # well-formed (valid check digit); used purely as a fixture


def make_instrument(**overrides: Any) -> Instrument:
    fields: dict[str, Any] = {
        "instrument_id": "inst-0001",
        "exchange": Exchange.NSE,
        "trading_symbol": "SYNTH",
        "currency": Currency.INR,
        "listing_valid_from": T0,
        "eligibility": EligibilityStatus.ELIGIBLE,
        "isin": SYNTHETIC_ISIN,
    }
    fields.update(overrides)
    return Instrument(**fields)


def make_update(**overrides: Any) -> MarketUpdate:
    fields: dict[str, Any] = {
        "update_id": "upd-1",
        "instrument_id": "inst-0001",
        "source_id": "synthetic-feed",
        "event_timestamp": T0,
        "received_at": T0 + timedelta(milliseconds=5),
        "last_price": Decimal("100.10"),
        "cumulative_volume": 1500,
        "session": MarketSession.REGULAR,
    }
    fields.update(overrides)
    return MarketUpdate(**fields)


def make_bar(**overrides: Any) -> Bar:
    fields: dict[str, Any] = {
        "bar_id": "bar-1",
        "instrument_id": "inst-0001",
        "source_id": "synthetic-feed",
        "interval_start": T0,
        "interval_end": T0 + timedelta(minutes=1),
        "available_at": T0 + timedelta(minutes=1, seconds=1),
        "open": Decimal("100.00"),
        "high": Decimal("101.50"),
        "low": Decimal("99.75"),
        "close": Decimal("101.00"),
        "volume": 1200,
        "status": BarStatus.COMPLETE,
    }
    fields.update(overrides)
    return Bar(**fields)


def make_coverage(**overrides: Any) -> Coverage:
    fields: dict[str, Any] = {
        "instrument_id": "inst-0001",
        "source_id": "synthetic-feed",
        "assessed_at": T0 + timedelta(seconds=10),
        "last_event_at": T0,
        "last_receipt_at": T0 + timedelta(milliseconds=5),
        "status": CoverageStatus.FRESH,
    }
    fields.update(overrides)
    return Coverage(**fields)


def make_missing_coverage(**overrides: Any) -> Coverage:
    fields: dict[str, Any] = {
        "last_event_at": None,
        "last_receipt_at": None,
        "status": CoverageStatus.MISSING,
        "reasons": (CoverageReason.NO_OBSERVATIONS,),
    }
    fields.update(overrides)
    return make_coverage(**fields)


def make_strategy(**overrides: Any) -> StrategyVersion:
    fields: dict[str, Any] = {
        "strategy_id": "synthetic-strategy",
        "version_id": "v1",
        "required_fields": (MarketDataField.LAST_PRICE, MarketDataField.CUMULATIVE_VOLUME),
        "horizon": ResearchHorizon.INTRADAY,
        "parameters": StrategyParameters.from_mapping({"window": 20, "label": "x"}),
    }
    fields.update(overrides)
    return StrategyVersion(**fields)


def make_signal(**overrides: Any) -> SignalCandidate:
    fields: dict[str, Any] = {
        "signal_id": "sig-1",
        "instrument_id": "inst-0001",
        "strategy_id": "synthetic-strategy",
        "strategy_version_id": "v1",
        "classification": SignalClassification.WATCH,
        "horizon": ResearchHorizon.INTRADAY,
        "generated_at": T0 + timedelta(minutes=1),
        "data_cutoff_at": T0 + timedelta(minutes=1),
        "expires_at": T0 + timedelta(minutes=6),
        "position_context": PositionContext.NO_POSITION,
        "rationale": "synthetic rationale",
    }
    fields.update(overrides)
    return SignalCandidate(**fields)
