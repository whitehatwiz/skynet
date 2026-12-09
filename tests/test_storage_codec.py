import json
from datetime import UTC, datetime, timedelta, timezone
from decimal import ROUND_DOWN, Decimal, InvalidOperation, localcontext
from typing import Any

import pytest

from contract_factories import (
    IST,
    T0,
    make_bar,
    make_coverage,
    make_instrument,
    make_missing_coverage,
    make_signal,
    make_strategy,
    make_update,
)
from skynet.contracts import (
    Bar,
    BarStatus,
    Coverage,
    DataQualityReason,
    DataQualityStatus,
    Instrument,
    MarketDataField,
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
from skynet.storage import (
    FORMAT_VERSION,
    CorruptRecordError,
    OutcomeStatus,
    ResearchOutcome,
    SerializationError,
    UnsupportedRecordFormatError,
    decode,
    encode,
)
from skynet.storage.codec import from_micros, to_micros


def make_outcome(**overrides: Any) -> ResearchOutcome:
    fields: dict[str, Any] = {
        "outcome_id": "out-1",
        "signal_id": "sig-1",
        "evaluated_at": T0 + timedelta(hours=1),
        "status": OutcomeStatus.INCONCLUSIVE,
    }
    fields.update(overrides)
    return ResearchOutcome(**fields)


def every_family() -> list[Any]:
    return [
        make_instrument(),
        make_instrument(
            instrument_id="inst-x",
            listing_valid_to=T0 + timedelta(days=9),
            isin=None,
            company_id="co-1",
        ),
        make_update(),
        make_update(
            event_timestamp=None,
            last_price=None,
            cumulative_volume=None,
            best_bid=Decimal("1.5"),
            best_ask=Decimal("1.25"),
            source_sequence=7,
            last_traded_quantity=0,
            quality_status=DataQualityStatus.FLAGGED,
            quality_reasons=(
                DataQualityReason.MISSING_EVENT_TIMESTAMP,
                DataQualityReason.CROSSED_BOOK,
            ),
        ),
        make_bar(),
        make_bar(volume=None, status=BarStatus.INCOMPLETE, revision=3),
        make_coverage(),
        make_missing_coverage(),
        make_strategy(),
        make_strategy(
            version_id="v2",
            validation_status=StrategyValidationStatus.PAPER_VALIDATED,
            validation_evidence_refs=("evidence-1", "evidence-2"),
        ),
        make_signal(),
        make_signal(
            signal_id="sig-2",
            classification=SignalClassification.BUY_CANDIDATE,
            invalidation_condition="falls below support",
            evidence_refs=("e1",),
            risk_status=RiskStatus.REJECTED,
            risk_reason="too wide",
            probability=Decimal("0.250"),
            calibration_ref="cal-1",
        ),
        make_outcome(),
        make_outcome(notes="later move was small", evidence_ref="ev-9"),
    ]


@pytest.mark.parametrize("record", every_family(), ids=lambda r: type(r).__name__)
def test_round_trip_every_family(record: Any) -> None:
    text = encode(record)
    restored = decode(type(record), text)
    assert restored == record and type(restored) is type(record)
    assert encode(restored) == text  # deterministic and canonical


def test_all_seven_kinds_are_covered() -> None:
    kinds = {type(r) for r in every_family()}
    assert kinds == {
        Instrument,
        MarketUpdate,
        Bar,
        Coverage,
        StrategyVersion,
        SignalCandidate,
        ResearchOutcome,
    }


def test_encoding_is_deterministic_ascii_canonical_json() -> None:
    text = encode(make_signal(rationale="café ₹ 🚀"))
    assert text.isascii() and text == encode(make_signal(rationale="café ₹ 🚀"))
    envelope = json.loads(text)
    assert envelope["format"] == FORMAT_VERSION == 1 and envelope["kind"] == "SignalCandidate"
    assert text == json.dumps(envelope, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    assert decode(SignalCandidate, text).rationale == "café ₹ 🚀"


def test_unsupported_record_types_are_rejected() -> None:
    with pytest.raises(SerializationError):
        encode({"not": "a contract"})
    with pytest.raises(SerializationError):
        decode(dict, "{}")


# ------------------------------------------------------------------------- timestamps


def test_microsecond_precision_and_utc_preserved() -> None:
    moment = datetime(2026, 3, 4, 5, 6, 7, 123457, tzinfo=UTC)
    bar = make_bar(
        interval_start=moment,
        interval_end=moment + timedelta(microseconds=1),
        available_at=moment + timedelta(microseconds=1),
    )
    restored = decode(Bar, encode(bar))
    assert restored.interval_start == moment and restored.interval_start.microsecond == 123457
    assert restored.interval_end - restored.interval_start == timedelta(microseconds=1)
    assert restored.interval_start.utcoffset() == timedelta(0)


def test_non_utc_input_is_normalized_to_same_instant() -> None:
    local = datetime(2026, 1, 5, 9, 30, tzinfo=IST)  # 04:00 UTC
    stored = decode(Instrument, encode(make_instrument(listing_valid_from=local)))
    assert stored.listing_valid_from == T0 and stored.listing_valid_from.tzinfo is UTC
    odd = timezone(timedelta(hours=-3, minutes=-15))
    again = decode(Instrument, encode(make_instrument(listing_valid_from=T0.astimezone(odd))))
    assert again.listing_valid_from == T0


@pytest.mark.parametrize(
    "moment",
    [
        datetime(1, 1, 1, tzinfo=UTC),
        datetime(1969, 12, 31, 23, 59, 59, 999999, tzinfo=UTC),
        datetime(1970, 1, 1, tzinfo=UTC),
        datetime(9999, 12, 31, 23, 59, 59, 999999, tzinfo=UTC),
    ],
)
def test_microsecond_conversion_exact_over_full_datetime_range(moment: datetime) -> None:
    assert from_micros(to_micros(moment)) == moment
    assert -(2**63) <= to_micros(moment) <= 2**63 - 1
    restored = decode(Instrument, encode(make_instrument(listing_valid_from=moment)))
    assert restored.listing_valid_from == moment


# ----------------------------------------------------------------------------- decimals


@pytest.mark.parametrize(
    "text",
    [
        "100.10",
        "100.1",
        "1E+2",
        "100",
        "0.000001",
        "12345678901234567890.123456789012345678901234567890",
    ],
)
def test_decimal_exactness_including_trailing_zeros_and_exponents(text: str) -> None:
    value = Decimal(text)
    restored = decode(Bar, encode(make_bar(open=value, high=value, low=value, close=value)))
    assert restored.open.as_tuple() == value.as_tuple() and str(restored.open) == text


def test_equal_decimals_with_different_representations_stay_distinct() -> None:
    a, b = Decimal("1.10"), Decimal("1.1")
    assert a == b
    ra = decode(Bar, encode(make_bar(open=a, high=a, low=a, close=a)))
    rb = decode(Bar, encode(make_bar(open=b, high=b, low=b, close=b)))
    assert ra.open.as_tuple() != rb.open.as_tuple()


@pytest.mark.parametrize("precision", [1, 2, 5, 28, 200])
@pytest.mark.parametrize("rounding", [ROUND_DOWN, "ROUND_HALF_EVEN", "ROUND_CEILING"])
def test_decimal_precision_independent_of_active_context(precision: int, rounding: str) -> None:
    digits = "9876543210.123456789012345678901234567890123456789"
    value = Decimal(digits)
    bar = make_bar(open=value, high=value, low=value, close=value)
    probability = Decimal("0.3333333333333333333333333333333333")
    signal = make_signal(probability=probability, calibration_ref="cal")
    with localcontext() as ctx:
        ctx.prec = precision
        ctx.rounding = rounding
        bar_text, signal_text = encode(bar), encode(signal)
        restored_bar, restored_signal = decode(Bar, bar_text), decode(SignalCandidate, signal_text)
    assert str(restored_bar.close) == digits
    assert restored_signal.probability == probability
    assert restored_signal.probability.as_tuple() == probability.as_tuple()
    with localcontext() as ctx:  # the same text decodes identically in another context
        ctx.prec = 28
        assert decode(Bar, bar_text) == restored_bar


def test_decoding_is_not_fooled_by_a_context_that_does_not_trap_invalid_operation() -> None:
    text = encode(make_bar())
    bad = text.replace('"open":"100.00"', '"open":"garbage"')
    assert bad != text
    with localcontext() as ctx:
        ctx.traps[InvalidOperation] = False
        with pytest.raises(CorruptRecordError):
            decode(Bar, bad)


def test_oversized_decimal_is_refused_when_writing() -> None:
    huge = Decimal("1." + "1" * 600)
    with pytest.raises(SerializationError):
        encode(make_bar(open=huge, high=huge, low=huge, close=huge))


def test_extreme_exponent_is_stored_exactly() -> None:
    params = StrategyParameters.from_mapping(
        {"big": Decimal("1E+999999"), "tiny": Decimal("1E-999999")}
    )
    restored = decode(StrategyVersion, encode(make_strategy(parameters=params)))
    assert restored.parameters.as_dict() == params.as_dict()
    assert str(restored.parameters.as_dict()["big"]) == "1E+999999"


# ---------------------------------------------------------------------------- parameters


def test_strategy_parameter_types_are_preserved() -> None:
    values = {
        "a_int": 1,
        "b_str": "1",
        "c_true": True,
        "d_dec": Decimal("1"),
        "e_dec": Decimal("1.0"),
        "f_false": False,
        "g_zero": 0,
        "h_neg": -42,
        "i_blank": "",
        "j_negzero": Decimal("-0"),
        "k_expzero": Decimal("0E+5"),
        "l_big": 2**200,
        "m_unicode": "₹ 🚀",
    }
    original = make_strategy(parameters=StrategyParameters.from_mapping(values))
    restored = decode(StrategyVersion, encode(original))
    got = restored.parameters.as_dict()
    assert {k: type(v) for k, v in got.items()} == {k: type(v) for k, v in values.items()}
    for key, value in values.items():
        if isinstance(value, Decimal):
            assert got[key].as_tuple() == value.as_tuple()
        else:
            assert got[key] == value
    assert restored.definition_fingerprint == original.definition_fingerprint


def test_distinct_parameter_types_encode_distinctly() -> None:
    texts = {
        encode(make_strategy(parameters=StrategyParameters.from_mapping({"p": v})))
        for v in (1, "1", True, Decimal(1), Decimal("1.0"))
    }
    assert len(texts) == 5


def test_oversized_integer_parameter_is_refused() -> None:
    params = StrategyParameters.from_mapping({"n": 10**1200})
    with pytest.raises(SerializationError):
        encode(make_strategy(parameters=params))


# ------------------------------------------------------------------ null versus zero/false


def test_missing_values_are_distinct_from_zero() -> None:
    zero = make_update(cumulative_volume=0, last_traded_quantity=0, source_sequence=0)
    null = make_update(cumulative_volume=None, last_traded_quantity=None, source_sequence=None)
    assert encode(zero) != encode(null)
    rz, rn = decode(MarketUpdate, encode(zero)), decode(MarketUpdate, encode(null))
    assert (rz.cumulative_volume, rz.last_traded_quantity, rz.source_sequence) == (0, 0, 0)
    assert (rn.cumulative_volume, rn.last_traded_quantity, rn.source_sequence) == (None, None, None)
    assert decode(Bar, encode(make_bar(volume=0))).volume == 0
    assert decode(Bar, encode(make_bar(volume=None))).volume is None


def test_missing_text_and_probability_are_distinct_from_zero_values() -> None:
    restored = decode(SignalCandidate, encode(make_signal()))
    assert restored.risk_reason is None and restored.invalidation_condition is None
    assert restored.probability is None and restored.calibration_ref is None
    zero = decode(SignalCandidate, encode(make_signal(probability=Decimal(0), calibration_ref="c")))
    assert zero.probability == 0 and zero.probability is not None
    assert decode(Instrument, encode(make_instrument(isin=None))).isin is None


def test_enum_semantics_and_empty_tuples_preserved() -> None:
    record = make_signal(
        position_context=PositionContext.LONG_POSITION,
        classification=SignalClassification.EXIT_CANDIDATE,
    )
    restored = decode(SignalCandidate, encode(record))
    assert restored.classification is SignalClassification.EXIT_CANDIDATE
    assert restored.horizon is ResearchHorizon.INTRADAY and restored.evidence_refs == ()
    fields = (MarketDataField.BAR_OPEN, MarketDataField.LAST_PRICE)
    strategy = decode(StrategyVersion, encode(make_strategy(required_fields=fields)))
    assert strategy.required_fields == fields


# ----------------------------------------------------------------------------- malformed


def mutated(record: Any, change: Any) -> str:
    envelope = json.loads(encode(record))
    change(envelope)
    return json.dumps(envelope, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


BAR = make_bar()


@pytest.mark.parametrize(
    "text",
    [
        "",
        "not json",
        "{",
        "[]",
        "null",
        "42",
        '"text"',
        "{}",
        '{"data":{},"format":1}',
        '{"data":{},"format":1,"kind":"Bar","extra":1}',
    ],
)
def test_garbage_envelopes_are_rejected(text: str) -> None:
    with pytest.raises(CorruptRecordError):
        decode(Bar, text)


@pytest.mark.parametrize("payload", [None, 5, b"{}", ["x"]])
def test_non_text_payload_is_rejected(payload: Any) -> None:
    with pytest.raises(CorruptRecordError):
        decode(Bar, payload)


def test_unsupported_format_version_is_rejected() -> None:
    for version in (0, 2, 99):
        with pytest.raises(UnsupportedRecordFormatError):
            decode(Bar, mutated(BAR, lambda e, v=version: e.update(format=v)))
    for odd in (True, "1", 1.0, None):
        with pytest.raises(CorruptRecordError):
            decode(Bar, mutated(BAR, lambda e, v=odd: e.update(format=v)))


def test_wrong_kind_is_rejected() -> None:
    with pytest.raises(CorruptRecordError, match="kind"):
        decode(Bar, mutated(BAR, lambda e: e.update(kind="Coverage")))
    with pytest.raises(CorruptRecordError):
        decode(Coverage, encode(BAR))


def test_missing_and_extra_fields_are_rejected() -> None:
    with pytest.raises(CorruptRecordError, match="missing"):
        decode(Bar, mutated(BAR, lambda e: e["data"].pop("close")))
    with pytest.raises(CorruptRecordError, match="extra"):
        decode(Bar, mutated(BAR, lambda e: e["data"].update(surprise=1)))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("revision", True),
        ("revision", 1.0),
        ("revision", "1"),
        ("revision", None),
        ("revision", 2**63),
        ("volume", False),
        ("volume", 1.5),
        ("volume", [1]),
        ("interval_start", True),
        ("interval_start", "2026-01-05T04:00:00Z"),
        ("interval_start", 1.5e15),
        ("interval_start", 2**62),
        ("open", 100),
        ("open", 100.5),
        ("open", None),
        ("open", "NaN"),
        ("open", "Infinity"),
        ("open", "1e2"),
        ("open", " 100"),
        ("open", "1_0"),
        ("open", "0100"),
        ("open", "+100"),
        ("open", "100.0.0"),
        ("open", ""),
        ("open", "1E2"),
        ("open", "9" * 600),
        ("status", "DONE"),
        ("status", 1),
        ("status", None),
        ("status", "complete"),
        ("bar_id", 5),
        ("bar_id", None),
    ],
)
def test_wrongly_typed_or_non_canonical_values_are_rejected(field: str, value: Any) -> None:
    with pytest.raises(CorruptRecordError):
        decode(Bar, mutated(BAR, lambda e: e["data"].update({field: value})))


def test_json_floats_constants_and_duplicate_keys_are_rejected() -> None:
    good = encode(BAR)
    with pytest.raises(CorruptRecordError):
        decode(Bar, good.replace('"revision":1', '"revision":1.0'))
    for constant in ("NaN", "Infinity", "-Infinity"):
        with pytest.raises(CorruptRecordError):
            decode(Bar, good.replace('"volume":1200', f'"volume":{constant}'))
    with pytest.raises(CorruptRecordError, match="duplicate"):
        decode(Bar, good.replace('"revision":1', '"revision":1,"revision":2'))


def test_noncanonical_but_valid_json_is_rejected() -> None:
    envelope = json.loads(encode(BAR))
    with pytest.raises(CorruptRecordError, match="canonical"):
        decode(Bar, json.dumps(envelope))  # default separators and key order
    with pytest.raises(CorruptRecordError, match="canonical"):
        decode(Bar, encode(BAR) + " ")


def test_stored_values_that_fail_contract_validation_are_rejected() -> None:
    with pytest.raises(CorruptRecordError, match="validation"):
        decode(Bar, mutated(BAR, lambda e: e["data"].update(high="50.00")))  # high < open
    with pytest.raises(CorruptRecordError, match="validation"):
        decode(Bar, mutated(BAR, lambda e: e["data"].update(revision=0)))
    with pytest.raises(CorruptRecordError):
        decode(
            Instrument,
            mutated(make_instrument(), lambda e: e["data"].update(isin="INE002A01019")),
        )
    with pytest.raises(CorruptRecordError):
        decode(SignalCandidate, mutated(make_signal(), lambda e: e["data"].update(rationale="  ")))
    with pytest.raises(CorruptRecordError):
        decode(
            Coverage,
            mutated(make_coverage(), lambda e: e["data"].update(reasons=["NO_OBSERVATIONS"])),
        )


def test_malformed_parameters_are_rejected() -> None:
    record = make_strategy(parameters=StrategyParameters.from_mapping({"n": 5}))

    def swap(entry: Any) -> Any:
        return lambda e: e["data"].update(parameters=[entry])

    for entry in (
        {"k": "n", "t": "int", "v": 5},  # int must be stored as text
        {"k": "n", "t": "int", "v": "05"},
        {"k": "n", "t": "int", "v": "-0"},
        {"k": "n", "t": "int", "v": "5.0"},
        {"k": "n", "t": "float", "v": "5"},
        {"k": "n", "t": "bool", "v": "true"},
        {"k": "n", "t": "decimal", "v": 5},
        {"k": "n", "t": "str", "v": 5},
        {"k": "n", "t": "int"},
        {"k": 5, "t": "int", "v": "5"},
        {"k": "n", "t": "int", "v": "5", "x": 1},
        ["n", "int", "5"],
    ):
        with pytest.raises(CorruptRecordError):
            decode(StrategyVersion, mutated(record, swap(entry)))
    with pytest.raises(CorruptRecordError):
        decode(StrategyVersion, mutated(record, lambda e: e["data"].update(parameters="x")))
    two = make_strategy(parameters=StrategyParameters.from_mapping({"a": 1, "b": 2}))
    with pytest.raises(CorruptRecordError):  # unsorted entries are not canonical
        decode(StrategyVersion, mutated(two, lambda e: e["data"]["parameters"].reverse()))
    with pytest.raises(CorruptRecordError):  # duplicate key
        decode(
            StrategyVersion,
            mutated(two, lambda e: e["data"]["parameters"].append(e["data"]["parameters"][0])),
        )


def test_malformed_sequences_and_enum_lists_are_rejected() -> None:
    update = make_update(
        quality_status=DataQualityStatus.FLAGGED,
        quality_reasons=(DataQualityReason.SEQUENCE_GAP,),
    )
    for bad in ("SEQUENCE_GAP", [1], ["NOT_A_REASON"], {"a": 1}, None):
        with pytest.raises(CorruptRecordError):
            decode(
                MarketUpdate, mutated(update, lambda e, b=bad: e["data"].update(quality_reasons=b))
            )


def test_encode_rejects_values_outside_signed_64_bit_range() -> None:
    with pytest.raises(SerializationError):
        encode(make_bar(volume=2**63))
    assert decode(Bar, encode(make_bar(volume=2**63 - 1))).volume == 2**63 - 1
