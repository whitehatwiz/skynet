import pickle
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from contract_factories import IST, T0
from skynet.contracts import ContractValidationError, Exchange
from skynet.contracts.validation import (
    require_decimal,
    require_enum,
    require_enum_tuple,
    require_identifier,
    require_identifier_tuple,
    require_int,
    require_price,
    require_probability,
    require_text,
    require_utc,
)


def test_naive_datetime_rejected() -> None:
    with pytest.raises(ContractValidationError, match="timezone-aware"):
        require_utc("t", datetime(2026, 1, 1))


def test_aware_datetime_normalized_to_utc() -> None:
    local = datetime(2026, 1, 5, 9, 30, tzinfo=IST)
    result = require_utc("t", local)
    assert result.tzinfo is UTC
    assert result == datetime(2026, 1, 5, 4, 0, tzinfo=UTC)
    assert (result.hour, result.minute) == (4, 0)


def test_utc_input_unchanged_and_microseconds_preserved() -> None:
    stamp = datetime(2026, 1, 5, 4, 0, 0, 123456, tzinfo=UTC)
    assert require_utc("t", stamp) == stamp


@pytest.mark.parametrize("bad", ["2026-01-01T00:00:00Z", 1_700_000_000, None, T0.date()])
def test_non_datetime_rejected(bad: object) -> None:
    with pytest.raises(ContractValidationError, match="must be a datetime"):
        require_utc("t", bad)


def test_utc_overflow_is_reported_as_validation_error() -> None:
    edge = datetime.min.replace(tzinfo=timezone(timedelta(hours=5)))
    with pytest.raises(ContractValidationError, match="UTC"):
        require_utc("t", edge)


@pytest.mark.parametrize("bad", ["", " ", "\t", "a b", " a", "a ", "a\nb", "a\x00b", 5, None, b"a"])
def test_bad_identifiers_rejected(bad: object) -> None:
    with pytest.raises(ContractValidationError):
        require_identifier("id", bad)


def test_identifier_length_boundary() -> None:
    assert require_identifier("id", "a" * 128)
    with pytest.raises(ContractValidationError, match="at most"):
        require_identifier("id", "a" * 129)


def test_identifier_is_case_sensitive_and_unaltered() -> None:
    assert require_identifier("id", "AbC-1_x:y") == "AbC-1_x:y"


def test_text_blank_and_type_rejected() -> None:
    assert require_text("t", "has inner spaces") == "has inner spaces"
    for bad in ("", "   ", None, 3):
        with pytest.raises(ContractValidationError):
            require_text("t", bad)


def test_decimal_precision_preserved() -> None:
    value = Decimal("100.1000")
    result = require_decimal("p", value)
    assert result == value and str(result) == "100.1000"


def test_int_accepted_exactly_as_decimal() -> None:
    assert require_decimal("p", 7) == Decimal(7)


@pytest.mark.parametrize("bad", [1.5, "1.5", True, False, None, [1]])
def test_malformed_decimal_inputs_rejected(bad: object) -> None:
    with pytest.raises(ContractValidationError, match="Decimal or int"):
        require_decimal("p", bad)


def test_float_error_explains_why() -> None:
    with pytest.raises(ContractValidationError, match="floats are rejected"):
        require_decimal("p", 0.1)


@pytest.mark.parametrize("bad", ["NaN", "sNaN", "Infinity", "-Infinity"])
def test_non_finite_decimal_rejected(bad: str) -> None:
    with pytest.raises(ContractValidationError, match="finite"):
        require_decimal("p", Decimal(bad))


def test_price_must_be_positive() -> None:
    assert require_price("p", Decimal("0.0001")) == Decimal("0.0001")
    for bad in (Decimal(0), Decimal("-0"), Decimal("-0.01"), 0, -1):
        with pytest.raises(ContractValidationError, match="positive"):
            require_price("p", bad)


def test_probability_bounds_inclusive() -> None:
    for ok in (Decimal(0), Decimal(1), Decimal("0.5"), 0, 1):
        assert require_probability("p", ok) == Decimal(ok)
    for bad in (Decimal("-0.0001"), Decimal("1.0001"), 2, -1):
        with pytest.raises(ContractValidationError, match="between 0 and 1"):
            require_probability("p", bad)


def test_int_rejects_bool_float_decimal_and_str() -> None:
    assert require_int("q", 0) == 0
    for bad in (True, False, 1.0, Decimal(1), "1", None):
        with pytest.raises(ContractValidationError, match="must be an int"):
            require_int("q", bad)


def test_int_minimum_boundary() -> None:
    assert require_int("q", 1, minimum=1) == 1
    with pytest.raises(ContractValidationError, match=">= 1"):
        require_int("q", 0, minimum=1)
    with pytest.raises(ContractValidationError, match=">= 0"):
        require_int("q", -1)


def test_enum_requires_member_not_string() -> None:
    assert require_enum("e", Exchange, Exchange.NSE) is Exchange.NSE
    for bad in ("NSE", "NYSE", None, 1):
        with pytest.raises(ContractValidationError, match="Exchange member"):
            require_enum("e", Exchange, bad)


def test_enum_tuple_rules() -> None:
    both = require_enum_tuple("e", Exchange, [Exchange.NSE, Exchange.BSE])
    assert both == (Exchange.NSE, Exchange.BSE)
    with pytest.raises(ContractValidationError, match="duplicates"):
        require_enum_tuple("e", Exchange, (Exchange.NSE, Exchange.NSE))
    with pytest.raises(ContractValidationError, match="must not be empty"):
        require_enum_tuple("e", Exchange, (), allow_empty=False)
    for bad in ("NSE", {Exchange.NSE}, Exchange.NSE):
        with pytest.raises(ContractValidationError, match="tuple or list"):
            require_enum_tuple("e", Exchange, bad)


def test_identifier_tuple_rules() -> None:
    assert require_identifier_tuple("e", ["a", "b"]) == ("a", "b")
    with pytest.raises(ContractValidationError, match="duplicates"):
        require_identifier_tuple("e", ("a", "a"))
    with pytest.raises(ContractValidationError, match=r"e\[1\]"):
        require_identifier_tuple("e", ("a", " "))
    with pytest.raises(ContractValidationError, match="tuple or list"):
        require_identifier_tuple("e", "abc")


def test_error_is_value_error_and_picklable() -> None:
    err = ContractValidationError("X.y", "bad")
    assert isinstance(err, ValueError) and str(err) == "X.y: bad"
    clone = pickle.loads(pickle.dumps(err))
    assert (clone.field, clone.problem) == ("X.y", "bad")
