import dataclasses
from datetime import timedelta

import pytest

from contract_factories import IST, SYNTHETIC_ISIN, T0, make_instrument
from skynet.contracts import (
    ContractValidationError,
    Currency,
    EligibilityStatus,
    Exchange,
    Instrument,
    require_isin,
    validate_instrument_registry,
)


def test_valid_construction_and_defaults() -> None:
    inst = make_instrument()
    assert inst.exchange is Exchange.NSE and inst.currency is Currency.INR
    assert inst.listing_valid_to is None and inst.company_id is None
    assert inst.isin == SYNTHETIC_ISIN


def test_isin_is_nullable_but_must_be_explicit() -> None:
    assert make_instrument(isin=None).isin is None
    with pytest.raises(TypeError):
        Instrument(  # type: ignore[call-arg]
            instrument_id="i",
            exchange=Exchange.NSE,
            trading_symbol="S",
            currency=Currency.INR,
            listing_valid_from=T0,
            eligibility=EligibilityStatus.UNKNOWN,
        )


@pytest.mark.parametrize(
    "bad",
    ["", "ine002a01018", "INE002A0101", "INE002A010188", "INE002A01019", "IN-002A01018", 5],
)
def test_malformed_isin_rejected(bad: object) -> None:
    with pytest.raises(ContractValidationError):
        require_isin("isin", bad)


def test_blank_isin_string_is_not_treated_as_none() -> None:
    with pytest.raises(ContractValidationError, match="Instrument.isin"):
        make_instrument(isin="")


@pytest.mark.parametrize("field", ["instrument_id", "trading_symbol"])
@pytest.mark.parametrize("bad", ["", "  ", None, 3, "a b"])
def test_required_identifiers_rejected(field: str, bad: object) -> None:
    with pytest.raises(ContractValidationError, match=f"Instrument.{field}"):
        make_instrument(**{field: bad})


def test_blank_company_id_rejected_but_none_allowed() -> None:
    assert make_instrument(company_id="co-1").company_id == "co-1"
    with pytest.raises(ContractValidationError, match="company_id"):
        make_instrument(company_id=" ")


@pytest.mark.parametrize("bad", ["NYSE", "nse", "", None, 1])
def test_invalid_exchange_rejected(bad: object) -> None:
    with pytest.raises(ContractValidationError, match="Instrument.exchange"):
        make_instrument(exchange=bad)


def test_invalid_currency_and_eligibility_rejected() -> None:
    with pytest.raises(ContractValidationError, match="currency"):
        make_instrument(currency="USD")
    with pytest.raises(ContractValidationError, match="eligibility"):
        make_instrument(eligibility="ELIGIBLE")


def test_symbols_with_exchange_punctuation_are_allowed() -> None:
    assert make_instrument(trading_symbol="M&M").trading_symbol == "M&M"
    assert make_instrument(trading_symbol="BAJAJ-AUTO").trading_symbol == "BAJAJ-AUTO"


def test_naive_listing_timestamps_rejected() -> None:
    with pytest.raises(ContractValidationError, match="timezone-aware"):
        make_instrument(listing_valid_from=T0.replace(tzinfo=None))
    with pytest.raises(ContractValidationError, match="timezone-aware"):
        make_instrument(listing_valid_to=(T0 + timedelta(days=1)).replace(tzinfo=None))


def test_listing_timestamps_normalized_to_utc() -> None:
    inst = make_instrument(listing_valid_from=T0.astimezone(IST))
    assert inst.listing_valid_from.utcoffset() == timedelta(0)
    assert inst.listing_valid_from == T0


def test_listing_interval_ordering_boundaries() -> None:
    assert make_instrument(listing_valid_to=T0 + timedelta(microseconds=1))
    with pytest.raises(ContractValidationError, match="strictly before"):
        make_instrument(listing_valid_to=T0)
    with pytest.raises(ContractValidationError, match="strictly before"):
        make_instrument(listing_valid_to=T0 - timedelta(seconds=1))


def test_is_listed_at_half_open_interval() -> None:
    end = T0 + timedelta(days=10)
    inst = make_instrument(listing_valid_to=end)
    assert not inst.is_listed_at(T0 - timedelta(microseconds=1))
    assert inst.is_listed_at(T0)
    assert inst.is_listed_at(end - timedelta(microseconds=1))
    assert not inst.is_listed_at(end)
    assert make_instrument().is_listed_at(T0 + timedelta(days=36500))
    with pytest.raises(ContractValidationError, match="timezone-aware"):
        inst.is_listed_at(T0.replace(tzinfo=None))


def test_immutable() -> None:
    inst = make_instrument()
    with pytest.raises(dataclasses.FrozenInstanceError):
        inst.trading_symbol = "OTHER"  # type: ignore[misc]
    with pytest.raises((dataclasses.FrozenInstanceError, AttributeError, TypeError)):
        inst.extra = 1  # type: ignore[attr-defined]
    assert not hasattr(inst, "__dict__")


def test_equality_hash_and_replace_revalidates() -> None:
    assert make_instrument() == make_instrument()
    assert len({make_instrument(), make_instrument()}) == 1
    with pytest.raises(ContractValidationError):
        dataclasses.replace(make_instrument(), exchange="NSE")


def test_nse_and_bse_listings_are_independent_even_with_same_isin() -> None:
    nse = make_instrument(instrument_id="inst-nse", exchange=Exchange.NSE)
    bse = make_instrument(instrument_id="inst-bse", exchange=Exchange.BSE, trading_symbol="500001")
    assert nse.isin == bse.isin
    assert nse.instrument_id != bse.instrument_id and nse != bse
    validate_instrument_registry([nse, bse])


def test_symbol_change_keeps_instrument_id() -> None:
    change = T0 + timedelta(days=30)
    old = make_instrument(trading_symbol="OLDSYM", listing_valid_to=change)
    new = make_instrument(trading_symbol="NEWSYM", listing_valid_from=change)
    assert old.instrument_id == new.instrument_id and old.isin == new.isin
    assert old.identity_key != new.identity_key
    validate_instrument_registry([old, new])
    assert old.is_listed_at(change - timedelta(seconds=1)) and not old.is_listed_at(change)
    assert new.is_listed_at(change)


def test_registry_rejects_overlapping_intervals_for_same_listing() -> None:
    a = make_instrument(trading_symbol="A", listing_valid_to=T0 + timedelta(days=10))
    b = make_instrument(trading_symbol="B", listing_valid_from=T0 + timedelta(days=9))
    with pytest.raises(ContractValidationError, match="overlapping"):
        validate_instrument_registry([a, b])


def test_registry_rejects_exact_duplicate_record() -> None:
    with pytest.raises(ContractValidationError, match="overlapping"):
        validate_instrument_registry([make_instrument(), make_instrument()])


def test_registry_rejects_one_id_on_two_exchanges() -> None:
    nse = make_instrument(exchange=Exchange.NSE)
    bse = make_instrument(exchange=Exchange.BSE)
    with pytest.raises(ContractValidationError, match="more than one exchange"):
        validate_instrument_registry([nse, bse])


def test_registry_symbol_reuse_after_end_allowed_but_concurrent_use_is_not() -> None:
    end = T0 + timedelta(days=5)
    first = make_instrument(instrument_id="inst-a", listing_valid_to=end)
    later = make_instrument(instrument_id="inst-b", listing_valid_from=end)
    validate_instrument_registry([first, later])
    concurrent = make_instrument(instrument_id="inst-b", listing_valid_from=end - timedelta(days=1))
    with pytest.raises(ContractValidationError, match="same time"):
        validate_instrument_registry([first, concurrent])


def test_registry_same_symbol_on_different_exchanges_is_fine() -> None:
    validate_instrument_registry(
        [
            make_instrument(instrument_id="inst-a", exchange=Exchange.NSE),
            make_instrument(instrument_id="inst-b", exchange=Exchange.BSE),
        ]
    )


def test_registry_rejects_non_instruments_and_accepts_empty() -> None:
    validate_instrument_registry([])
    with pytest.raises(ContractValidationError):
        validate_instrument_registry([{"instrument_id": "x"}])  # type: ignore[list-item]
