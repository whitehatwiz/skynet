"""Deterministic, versioned, strictly validated serialization of the contract families.

Stored form (format version 1) is canonical JSON text with sorted keys, compact separators and
ASCII-only output::

    {"data": {...}, "format": 1, "kind": "Bar"}

Value representations (see docs/storage.md):

* timestamps: JSON integers, microseconds since 1970-01-01T00:00:00Z (exact; no floats);
* ``Decimal``: the exact ``str()`` form (sign, digits and exponent are all preserved, so
  ``1.10`` and ``1.1`` stay different), independent of the active ``decimal`` context;
* enums: the member value string;
* missing values: JSON ``null`` (never confused with ``0``, ``false`` or ``""``);
* strategy parameters: ``{"k": key, "t": type, "v": value}`` with ``t`` one of ``bool``,
  ``int``, ``decimal``, ``str`` so the four types stay distinct.

Decoding never executes anything: it parses JSON, checks the exact key set and every value's
type, rebuilds the contract through its validating constructor, then re-encodes it and requires
the result to equal the stored text. Anything else raises :class:`CorruptRecordError`.
"""

import json
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import Enum
from typing import Any

from skynet.contracts import (
    Bar,
    BarStatus,
    ContractValidationError,
    Coverage,
    CoverageReason,
    CoverageStatus,
    Currency,
    DataQualityReason,
    DataQualityStatus,
    EligibilityStatus,
    Exchange,
    Instrument,
    MarketDataField,
    MarketSession,
    MarketUpdate,
    PositionContext,
    ResearchHorizon,
    RiskStatus,
    SignalCandidate,
    SignalClassification,
    StrategyParameters,
    StrategyValidationStatus,
    StrategyVersion,
)
from skynet.storage.errors import (
    CorruptRecordError,
    SerializationError,
    UnsupportedRecordFormatError,
)
from skynet.storage.outcomes import OutcomeStatus, ResearchOutcome

FORMAT_VERSION = 1

MAX_INT64 = 2**63 - 1
MIN_INT64 = -(2**63)
#: Longest accepted ``Decimal`` text. Contracts impose no precision limit; storage does.
MAX_DECIMAL_TEXT_LENGTH = 512
#: Longest accepted integer strategy parameter, in decimal digits.
MAX_PARAMETER_INT_DIGITS = 1000

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_ONE_MICROSECOND = timedelta(microseconds=1)
_DECIMAL_TEXT = re.compile(r"-?[0-9]+(\.[0-9]+)?(E[+-][0-9]+)?")
_INT_TEXT = re.compile(r"-?[0-9]+")

# --------------------------------------------------------------------------- time and numbers


def to_micros(moment: datetime) -> int:
    """Exact microseconds since the Unix epoch for a timezone-aware datetime."""
    return (moment - _EPOCH) // _ONE_MICROSECOND


def from_micros(value: int) -> datetime:
    """Inverse of :func:`to_micros`; always returns a UTC datetime."""
    return _EPOCH + timedelta(microseconds=value)


def _decimal_to_text(value: Decimal) -> str:
    text = str(value)
    if len(text) > MAX_DECIMAL_TEXT_LENGTH:
        raise SerializationError(f"Decimal needs more than {MAX_DECIMAL_TEXT_LENGTH} characters")
    if not _DECIMAL_TEXT.fullmatch(text) or Decimal(text).as_tuple() != value.as_tuple():
        raise SerializationError(f"Decimal {text!r} cannot be represented exactly")
    return text


def _decimal_from_text(text: Any) -> Decimal:
    if (
        type(text) is not str
        or len(text) > MAX_DECIMAL_TEXT_LENGTH
        or not _DECIMAL_TEXT.fullmatch(text)
    ):
        raise CorruptRecordError(f"invalid Decimal text {text!r}")
    try:
        value = Decimal(text)  # exact: string construction ignores the active context
    except ArithmeticError:
        raise CorruptRecordError(f"invalid Decimal text {text!r}") from None
    # A context that does not trap InvalidOperation could turn bad text into NaN; guard anyway.
    if not value.is_finite() or str(value) != text:
        raise CorruptRecordError(f"Decimal text is not canonical: {text!r}")
    return value


def _check_int64(name: str, value: int) -> int:
    if not MIN_INT64 <= value <= MAX_INT64:
        raise SerializationError(f"{name} is outside the signed 64-bit range")
    return value


# ----------------------------------------------------------------------------- encoding side


def _enc_time(name: str, value: datetime | None) -> int | None:
    return None if value is None else _check_int64(name, to_micros(value))


def _enc_dec(value: Decimal | None) -> str | None:
    return None if value is None else _decimal_to_text(value)


def _enc_int(name: str, value: int | None) -> int | None:
    return None if value is None else _check_int64(name, value)


def _enc_enums(values: tuple[Enum, ...]) -> list[str]:
    return [member.value for member in values]


def _enc_parameters(parameters: StrategyParameters) -> list[dict[str, Any]]:
    encoded: list[dict[str, Any]] = []
    for key, value in parameters.entries:
        if isinstance(value, bool):
            kind, text = "bool", value
        elif isinstance(value, int):
            too_big = abs(value).bit_length() > 3400 or (
                len(str(value).lstrip("-")) > MAX_PARAMETER_INT_DIGITS
            )
            if too_big:
                raise SerializationError(
                    f"parameter {key!r} has more than {MAX_PARAMETER_INT_DIGITS} digits"
                )
            kind, text = "int", str(value)
        elif isinstance(value, Decimal):
            kind, text = "decimal", _decimal_to_text(value)
        else:
            kind, text = "str", value
        encoded.append({"k": key, "t": kind, "v": text})
    return encoded


def _instrument_data(r: Instrument) -> dict[str, Any]:
    return {
        "instrument_id": r.instrument_id,
        "exchange": r.exchange.value,
        "trading_symbol": r.trading_symbol,
        "currency": r.currency.value,
        "listing_valid_from": _enc_time("listing_valid_from", r.listing_valid_from),
        "listing_valid_to": _enc_time("listing_valid_to", r.listing_valid_to),
        "eligibility": r.eligibility.value,
        "isin": r.isin,
        "company_id": r.company_id,
    }


def _update_data(r: MarketUpdate) -> dict[str, Any]:
    return {
        "update_id": r.update_id,
        "instrument_id": r.instrument_id,
        "source_id": r.source_id,
        "event_timestamp": _enc_time("event_timestamp", r.event_timestamp),
        "received_at": _enc_time("received_at", r.received_at),
        "source_sequence": _enc_int("source_sequence", r.source_sequence),
        "last_price": _enc_dec(r.last_price),
        "cumulative_volume": _enc_int("cumulative_volume", r.cumulative_volume),
        "last_traded_quantity": _enc_int("last_traded_quantity", r.last_traded_quantity),
        "best_bid": _enc_dec(r.best_bid),
        "best_ask": _enc_dec(r.best_ask),
        "session": r.session.value,
        "quality_status": r.quality_status.value,
        "quality_reasons": _enc_enums(r.quality_reasons),
    }


def _bar_data(r: Bar) -> dict[str, Any]:
    return {
        "bar_id": r.bar_id,
        "instrument_id": r.instrument_id,
        "source_id": r.source_id,
        "interval_start": _enc_time("interval_start", r.interval_start),
        "interval_end": _enc_time("interval_end", r.interval_end),
        "available_at": _enc_time("available_at", r.available_at),
        "open": _enc_dec(r.open),
        "high": _enc_dec(r.high),
        "low": _enc_dec(r.low),
        "close": _enc_dec(r.close),
        "volume": _enc_int("volume", r.volume),
        "status": r.status.value,
        "revision": _enc_int("revision", r.revision),
    }


def _coverage_data(r: Coverage) -> dict[str, Any]:
    return {
        "instrument_id": r.instrument_id,
        "source_id": r.source_id,
        "assessed_at": _enc_time("assessed_at", r.assessed_at),
        "last_event_at": _enc_time("last_event_at", r.last_event_at),
        "last_receipt_at": _enc_time("last_receipt_at", r.last_receipt_at),
        "status": r.status.value,
        "reasons": _enc_enums(r.reasons),
    }


def _strategy_data(r: StrategyVersion) -> dict[str, Any]:
    return {
        "strategy_id": r.strategy_id,
        "version_id": r.version_id,
        "required_fields": _enc_enums(r.required_fields),
        "horizon": r.horizon.value,
        "parameters": _enc_parameters(r.parameters),
        "validation_status": r.validation_status.value,
        "validation_evidence_refs": list(r.validation_evidence_refs),
    }


def _signal_data(r: SignalCandidate) -> dict[str, Any]:
    return {
        "signal_id": r.signal_id,
        "instrument_id": r.instrument_id,
        "strategy_id": r.strategy_id,
        "strategy_version_id": r.strategy_version_id,
        "classification": r.classification.value,
        "horizon": r.horizon.value,
        "generated_at": _enc_time("generated_at", r.generated_at),
        "data_cutoff_at": _enc_time("data_cutoff_at", r.data_cutoff_at),
        "expires_at": _enc_time("expires_at", r.expires_at),
        "position_context": r.position_context.value,
        "rationale": r.rationale,
        "invalidation_condition": r.invalidation_condition,
        "evidence_refs": list(r.evidence_refs),
        "risk_status": r.risk_status.value,
        "risk_reason": r.risk_reason,
        "probability": _enc_dec(r.probability),
        "calibration_ref": r.calibration_ref,
    }


def _outcome_data(r: ResearchOutcome) -> dict[str, Any]:
    return {
        "outcome_id": r.outcome_id,
        "signal_id": r.signal_id,
        "evaluated_at": _enc_time("evaluated_at", r.evaluated_at),
        "status": r.status.value,
        "notes": r.notes,
        "evidence_ref": r.evidence_ref,
    }


# ----------------------------------------------------------------------------- decoding side


class _Fields:
    """Strict accessor over one decoded JSON object: exact key set, exact value types."""

    def __init__(self, data: Any, kind: str, keys: tuple[str, ...]) -> None:
        if type(data) is not dict:
            raise CorruptRecordError(f"{kind}: data must be a JSON object")
        if set(data) != set(keys):
            missing = sorted(set(keys) - set(data))
            extra = sorted(set(data) - set(keys))
            raise CorruptRecordError(
                f"{kind}: unexpected fields (missing {missing}, extra {extra})"
            )
        self._data = data
        self._kind = kind

    def _fail(self, name: str, problem: str) -> CorruptRecordError:
        return CorruptRecordError(f"{self._kind}.{name}: {problem}")

    def raw(self, name: str) -> Any:
        return self._data[name]

    def str_(self, name: str, *, nullable: bool = False) -> str | None:
        value = self._data[name]
        if value is None and nullable:
            return None
        if type(value) is not str:
            raise self._fail(name, "must be a string")
        return value

    def req_str(self, name: str) -> str:
        value = self.str_(name)
        assert value is not None
        return value

    def int_(self, name: str, *, nullable: bool = False) -> int | None:
        value = self._data[name]
        if value is None and nullable:
            return None
        if type(value) is not int or not MIN_INT64 <= value <= MAX_INT64:
            raise self._fail(name, "must be a signed 64-bit integer")
        return value

    def time(self, name: str, *, nullable: bool = False) -> datetime | None:
        micros = self.int_(name, nullable=nullable)
        if micros is None:
            return None
        try:
            return from_micros(micros)
        except OverflowError:
            raise self._fail(name, "timestamp is out of range") from None

    def req_time(self, name: str) -> datetime:
        value = self.time(name)
        assert value is not None
        return value

    def decimal(self, name: str, *, nullable: bool = False) -> Decimal | None:
        value = self._data[name]
        if value is None and nullable:
            return None
        try:
            return _decimal_from_text(value)
        except CorruptRecordError as exc:
            raise self._fail(name, str(exc)) from None

    def req_decimal(self, name: str) -> Decimal:
        value = self.decimal(name)
        assert value is not None
        return value

    def enum[E: Enum](self, name: str, enum_cls: type[E]) -> E:
        value = self._data[name]
        if type(value) is not str:
            raise self._fail(name, "must be a string")
        try:
            return enum_cls(value)
        except ValueError:
            raise self._fail(name, f"{value!r} is not a valid {enum_cls.__name__}") from None

    def enums[E: Enum](self, name: str, enum_cls: type[E]) -> tuple[E, ...]:
        items = self._list(name)
        members: list[E] = []
        for item in items:
            if type(item) is not str:
                raise self._fail(name, "must contain strings")
            try:
                members.append(enum_cls(item))
            except ValueError:
                raise self._fail(name, f"{item!r} is not a valid {enum_cls.__name__}") from None
        return tuple(members)

    def strs(self, name: str) -> tuple[str, ...]:
        items = self._list(name)
        if any(type(item) is not str for item in items):
            raise self._fail(name, "must contain strings")
        return tuple(items)

    def parameters(self, name: str) -> StrategyParameters:
        pairs: list[tuple[str, Any]] = []
        for item in self._list(name):
            if type(item) is not dict or set(item) != {"k", "t", "v"}:
                raise self._fail(name, "entries must be {k, t, v} objects")
            key, kind, value = item["k"], item["t"], item["v"]
            if type(key) is not str:
                raise self._fail(name, "parameter key must be a string")
            pairs.append((key, self._parameter_value(name, kind, value)))
        return StrategyParameters(entries=tuple(pairs))

    def _parameter_value(self, name: str, kind: Any, value: Any) -> Any:
        if kind == "bool":
            if type(value) is not bool:
                raise self._fail(name, "bool parameter must be true or false")
            return value
        if kind == "int":
            if (
                type(value) is not str
                or len(value) > MAX_PARAMETER_INT_DIGITS + 1
                or not _INT_TEXT.fullmatch(value)
                or str(int(value)) != value
            ):
                raise self._fail(name, f"invalid int parameter {value!r}")
            return int(value)
        if kind == "decimal":
            try:
                return _decimal_from_text(value)
            except CorruptRecordError as exc:
                raise self._fail(name, str(exc)) from None
        if kind == "str":
            if type(value) is not str:
                raise self._fail(name, "str parameter must be a string")
            return value
        raise self._fail(name, f"unknown parameter type {kind!r}")

    def _list(self, name: str) -> list[Any]:
        value = self._data[name]
        if type(value) is not list:
            raise self._fail(name, "must be a JSON array")
        return value


_INSTRUMENT_KEYS = (
    "instrument_id exchange trading_symbol currency listing_valid_from listing_valid_to "
    "eligibility isin company_id"
).split()
_UPDATE_KEYS = (
    "update_id instrument_id source_id event_timestamp received_at source_sequence last_price "
    "cumulative_volume last_traded_quantity best_bid best_ask session quality_status "
    "quality_reasons"
).split()
_BAR_KEYS = (
    "bar_id instrument_id source_id interval_start interval_end available_at open high low close "
    "volume status revision"
).split()
_COVERAGE_KEYS = (
    "instrument_id source_id assessed_at last_event_at last_receipt_at status reasons"
).split()
_STRATEGY_KEYS = (
    "strategy_id version_id required_fields horizon parameters validation_status "
    "validation_evidence_refs"
).split()
_SIGNAL_KEYS = (
    "signal_id instrument_id strategy_id strategy_version_id classification horizon generated_at "
    "data_cutoff_at expires_at position_context rationale invalidation_condition evidence_refs "
    "risk_status risk_reason probability calibration_ref"
).split()
_OUTCOME_KEYS = "outcome_id signal_id evaluated_at status notes evidence_ref".split()


def _instrument_from(data: Any) -> Instrument:
    f = _Fields(data, "Instrument", tuple(_INSTRUMENT_KEYS))
    return Instrument(
        instrument_id=f.req_str("instrument_id"),
        exchange=f.enum("exchange", Exchange),
        trading_symbol=f.req_str("trading_symbol"),
        currency=f.enum("currency", Currency),
        listing_valid_from=f.req_time("listing_valid_from"),
        listing_valid_to=f.time("listing_valid_to", nullable=True),
        eligibility=f.enum("eligibility", EligibilityStatus),
        isin=f.str_("isin", nullable=True),
        company_id=f.str_("company_id", nullable=True),
    )


def _update_from(data: Any) -> MarketUpdate:
    f = _Fields(data, "MarketUpdate", tuple(_UPDATE_KEYS))
    return MarketUpdate(
        update_id=f.req_str("update_id"),
        instrument_id=f.req_str("instrument_id"),
        source_id=f.req_str("source_id"),
        event_timestamp=f.time("event_timestamp", nullable=True),
        received_at=f.req_time("received_at"),
        source_sequence=f.int_("source_sequence", nullable=True),
        last_price=f.decimal("last_price", nullable=True),
        cumulative_volume=f.int_("cumulative_volume", nullable=True),
        last_traded_quantity=f.int_("last_traded_quantity", nullable=True),
        best_bid=f.decimal("best_bid", nullable=True),
        best_ask=f.decimal("best_ask", nullable=True),
        session=f.enum("session", MarketSession),
        quality_status=f.enum("quality_status", DataQualityStatus),
        quality_reasons=f.enums("quality_reasons", DataQualityReason),
    )


def _bar_from(data: Any) -> Bar:
    f = _Fields(data, "Bar", tuple(_BAR_KEYS))
    return Bar(
        bar_id=f.req_str("bar_id"),
        instrument_id=f.req_str("instrument_id"),
        source_id=f.req_str("source_id"),
        interval_start=f.req_time("interval_start"),
        interval_end=f.req_time("interval_end"),
        available_at=f.req_time("available_at"),
        open=f.req_decimal("open"),
        high=f.req_decimal("high"),
        low=f.req_decimal("low"),
        close=f.req_decimal("close"),
        volume=f.int_("volume", nullable=True),
        status=f.enum("status", BarStatus),
        revision=f.int_("revision"),
    )


def _coverage_from(data: Any) -> Coverage:
    f = _Fields(data, "Coverage", tuple(_COVERAGE_KEYS))
    return Coverage(
        instrument_id=f.req_str("instrument_id"),
        source_id=f.req_str("source_id"),
        assessed_at=f.req_time("assessed_at"),
        last_event_at=f.time("last_event_at", nullable=True),
        last_receipt_at=f.time("last_receipt_at", nullable=True),
        status=f.enum("status", CoverageStatus),
        reasons=f.enums("reasons", CoverageReason),
    )


def _strategy_from(data: Any) -> StrategyVersion:
    f = _Fields(data, "StrategyVersion", tuple(_STRATEGY_KEYS))
    return StrategyVersion(
        strategy_id=f.req_str("strategy_id"),
        version_id=f.req_str("version_id"),
        required_fields=f.enums("required_fields", MarketDataField),
        horizon=f.enum("horizon", ResearchHorizon),
        parameters=f.parameters("parameters"),
        validation_status=f.enum("validation_status", StrategyValidationStatus),
        validation_evidence_refs=f.strs("validation_evidence_refs"),
    )


def _signal_from(data: Any) -> SignalCandidate:
    f = _Fields(data, "SignalCandidate", tuple(_SIGNAL_KEYS))
    return SignalCandidate(
        signal_id=f.req_str("signal_id"),
        instrument_id=f.req_str("instrument_id"),
        strategy_id=f.req_str("strategy_id"),
        strategy_version_id=f.req_str("strategy_version_id"),
        classification=f.enum("classification", SignalClassification),
        horizon=f.enum("horizon", ResearchHorizon),
        generated_at=f.req_time("generated_at"),
        data_cutoff_at=f.req_time("data_cutoff_at"),
        expires_at=f.req_time("expires_at"),
        position_context=f.enum("position_context", PositionContext),
        rationale=f.req_str("rationale"),
        invalidation_condition=f.str_("invalidation_condition", nullable=True),
        evidence_refs=f.strs("evidence_refs"),
        risk_status=f.enum("risk_status", RiskStatus),
        risk_reason=f.str_("risk_reason", nullable=True),
        probability=f.decimal("probability", nullable=True),
        calibration_ref=f.str_("calibration_ref", nullable=True),
    )


def _outcome_from(data: Any) -> ResearchOutcome:
    f = _Fields(data, "ResearchOutcome", tuple(_OUTCOME_KEYS))
    return ResearchOutcome(
        outcome_id=f.req_str("outcome_id"),
        signal_id=f.req_str("signal_id"),
        evaluated_at=f.req_time("evaluated_at"),
        status=f.enum("status", OutcomeStatus),
        notes=f.str_("notes", nullable=True),
        evidence_ref=f.str_("evidence_ref", nullable=True),
    )


# ------------------------------------------------------------------------------- public API

_KINDS: dict[type, tuple[str, Callable[[Any], dict[str, Any]], Callable[[Any], Any]]] = {
    Instrument: ("Instrument", _instrument_data, _instrument_from),
    MarketUpdate: ("MarketUpdate", _update_data, _update_from),
    Bar: ("Bar", _bar_data, _bar_from),
    Coverage: ("Coverage", _coverage_data, _coverage_from),
    StrategyVersion: ("StrategyVersion", _strategy_data, _strategy_from),
    SignalCandidate: ("SignalCandidate", _signal_data, _signal_from),
    ResearchOutcome: ("ResearchOutcome", _outcome_data, _outcome_from),
}


def _dump(kind: str, data: dict[str, Any]) -> str:
    envelope = {"data": data, "format": FORMAT_VERSION, "kind": kind}
    return json.dumps(envelope, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def encode[T](record: T) -> str:
    """Serialize a contract instance to canonical text. Deterministic for equal records."""
    entry = _KINDS.get(type(record))
    if entry is None:
        raise SerializationError(f"unsupported record type {type(record).__name__}")
    kind, to_data, _ = entry
    return _dump(kind, to_data(record))


def _reject_constant(name: str) -> Any:
    raise ValueError(f"non-finite JSON constant {name}")


def _reject_float(text: str) -> Any:
    raise ValueError(f"floating-point JSON number {text}")


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def decode[T](record_type: type[T], text: Any) -> T:
    """Rebuild and validate a contract from stored text, or raise :class:`CorruptRecordError`."""
    entry = _KINDS.get(record_type)
    if entry is None:
        raise SerializationError(f"unsupported record type {record_type.__name__}")
    kind, _, from_data = entry
    if type(text) is not str:
        raise CorruptRecordError(f"{kind}: stored payload must be text")
    try:
        envelope = json.loads(
            text,
            parse_float=_reject_float,
            parse_constant=_reject_constant,
            object_pairs_hook=_no_duplicates,
        )
    except (ValueError, RecursionError) as exc:
        raise CorruptRecordError(f"{kind}: payload is not valid JSON ({exc})") from None
    if type(envelope) is not dict or set(envelope) != {"data", "format", "kind"}:
        raise CorruptRecordError(f"{kind}: payload envelope is malformed")
    if type(envelope["format"]) is not int:
        raise CorruptRecordError(f"{kind}: payload format must be an integer")
    if envelope["format"] != FORMAT_VERSION:
        raise UnsupportedRecordFormatError(
            f"{kind}: serialization format {envelope['format']} is not supported "
            f"(this version reads {FORMAT_VERSION})"
        )
    if envelope["kind"] != kind:
        raise CorruptRecordError(f"{kind}: payload declares kind {envelope['kind']!r}")
    try:
        record = from_data(envelope["data"])
    except ContractValidationError as exc:
        raise CorruptRecordError(f"{kind}: stored values fail validation: {exc}") from exc
    # Canonical round-trip: rejects non-canonical but parseable text and silent normalization.
    try:
        canonical = _dump(kind, _KINDS[type(record)][1](record))
    except SerializationError as exc:
        raise CorruptRecordError(f"{kind}: stored values cannot be re-encoded: {exc}") from exc
    if canonical != text:
        raise CorruptRecordError(f"{kind}: payload is not in canonical form")
    return record  # type: ignore[no-any-return]
