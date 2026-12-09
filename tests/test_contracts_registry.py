"""Registry consistency, identity reconciliation and scale tests (SKY-001B-R1)."""

import dataclasses
from datetime import timedelta

import pytest

from contract_factories import SYNTHETIC_ISIN, T0, make_instrument
from skynet.contracts import (
    ContractValidationError,
    Exchange,
    Instrument,
    require_isin,
    validate_instrument_registry,
)

ISIN_B = "INE009A01021"  # second well-formed fixture ISIN


def _history(**second: object) -> list[Instrument]:
    change = T0 + timedelta(days=30)
    first = make_instrument(trading_symbol="OLD", listing_valid_to=change, isin=None)
    later = make_instrument(trading_symbol="NEW", listing_valid_from=change, **second)
    return [first, later]


def _rec(
    iid: str,
    start: int,
    end: int | None,
    symbol: str = "SYM",
    exchange: Exchange = Exchange.NSE,
) -> Instrument:
    return make_instrument(
        instrument_id=iid,
        trading_symbol=symbol,
        exchange=exchange,
        isin=None,
        listing_valid_from=T0 + timedelta(days=start),
        listing_valid_to=None if end is None else T0 + timedelta(days=end),
    )


# ------------------------------------------------------------ identity consistency


def test_second_fixture_isin_is_well_formed() -> None:
    assert require_isin("isin", ISIN_B) == ISIN_B


def test_unknown_isin_may_later_become_known() -> None:
    validate_instrument_registry(_history(isin=SYNTHETIC_ISIN))
    validate_instrument_registry(list(reversed(_history(isin=SYNTHETIC_ISIN))))


def test_known_isin_followed_by_unknown_is_compatible() -> None:
    first, later = _history(isin=None)
    validate_instrument_registry([dataclasses.replace(first, isin=SYNTHETIC_ISIN), later])


def test_same_known_isin_across_symbol_change_is_fine() -> None:
    first, later = _history(isin=SYNTHETIC_ISIN)
    validate_instrument_registry([dataclasses.replace(first, isin=SYNTHETIC_ISIN), later])


def test_different_known_isin_for_one_listing_id_is_rejected() -> None:
    first, later = _history(isin=ISIN_B)
    conflicting = dataclasses.replace(first, isin=SYNTHETIC_ISIN)
    with pytest.raises(ContractValidationError, match="conflicting known isin"):
        validate_instrument_registry([conflicting, later])
    with pytest.raises(ContractValidationError, match="conflicting known isin"):
        validate_instrument_registry([later, conflicting])


def test_conflict_message_points_at_reconciliation() -> None:
    first, later = _history(isin=ISIN_B)
    with pytest.raises(ContractValidationError, match="identity reconciliation"):
        validate_instrument_registry([dataclasses.replace(first, isin=SYNTHETIC_ISIN), later])


def test_company_id_follows_the_same_conservative_rules() -> None:
    first, later = _history(isin=None, company_id="co-1")
    validate_instrument_registry([first, later])  # unknown then known
    validate_instrument_registry([dataclasses.replace(first, company_id="co-1"), later])
    with pytest.raises(ContractValidationError, match="conflicting known company_id"):
        validate_instrument_registry([dataclasses.replace(first, company_id="co-2"), later])


def test_identity_conflict_is_per_listing_id_not_global() -> None:
    validate_instrument_registry(
        [
            make_instrument(instrument_id="inst-a", isin=SYNTHETIC_ISIN, company_id="co-1"),
            make_instrument(
                instrument_id="inst-b", trading_symbol="OTHER", isin=ISIN_B, company_id="co-2"
            ),
        ]
    )


# ------------------------------------------------------------ interval semantics


def test_nested_intervals_same_listing_are_overlaps() -> None:
    outer, inner = _rec("a", 0, 100, "X"), _rec("a", 10, 20, "Y")
    for order in ([outer, inner], [inner, outer]):
        with pytest.raises(ContractValidationError, match="overlapping"):
            validate_instrument_registry(order)


def test_overlap_is_found_behind_a_non_overlapping_neighbour() -> None:
    # Sorted: [0,100) [50,60) [100,110). Comparing only neighbours after the sort would still
    # catch this, but [0,100) vs [100,110) alone must not mask [50,60).
    records = [_rec("a", 0, 100, "A"), _rec("a", 100, 110, "B"), _rec("a", 50, 60, "C")]
    with pytest.raises(ContractValidationError, match="overlapping"):
        validate_instrument_registry(records)
    # Long interval followed by a short nested one followed by a later start inside the long one.
    nested = [_rec("a", 0, 100, "A"), _rec("a", 10, 20, "B"), _rec("a", 30, 40, "C")]
    with pytest.raises(ContractValidationError, match="overlapping"):
        validate_instrument_registry(nested)


def test_touching_boundaries_allowed_but_identical_start_is_not() -> None:
    validate_instrument_registry([_rec("a", 0, 10, "A"), _rec("a", 10, 20, "B")])
    validate_instrument_registry([_rec("a", 10, 20, "B"), _rec("a", 0, 10, "A")])
    with pytest.raises(ContractValidationError, match="overlapping"):
        validate_instrument_registry([_rec("a", 0, 10, "A"), _rec("a", 0, 5, "B")])
    with pytest.raises(ContractValidationError, match="overlapping"):
        validate_instrument_registry([_rec("a", 0, 10, "A"), _rec("a", 0, 10, "A")])


def test_open_ended_interval_blocks_all_later_records() -> None:
    validate_instrument_registry([_rec("a", 0, 10, "A"), _rec("a", 10, None, "B")])
    with pytest.raises(ContractValidationError, match="overlapping"):
        validate_instrument_registry([_rec("a", 0, None, "A"), _rec("a", 1000, 1001, "B")])
    with pytest.raises(ContractValidationError, match="overlapping"):
        validate_instrument_registry([_rec("a", 5, None, "A"), _rec("a", 0, 6, "B")])
    with pytest.raises(ContractValidationError, match="overlapping"):
        validate_instrument_registry([_rec("a", 0, None, "A"), _rec("a", 5, None, "B")])


def test_symbol_holder_overlap_detection() -> None:
    validate_instrument_registry([_rec("a", 0, 10), _rec("b", 10, 20), _rec("c", 20, None)])
    for records in (
        [_rec("a", 0, 10), _rec("b", 9, 20)],
        [_rec("a", 0, 100), _rec("b", 10, 20)],  # nested
        [_rec("a", 0, None), _rec("b", 500, 501)],  # open-ended
        [_rec("a", 0, 10), _rec("b", 0, 10)],  # identical boundaries
        [_rec("a", 0, 100), _rec("b", 100, 101), _rec("c", 50, 60)],  # behind a neighbour
    ):
        with pytest.raises(ContractValidationError, match="same time"):
            validate_instrument_registry(records)


def test_symbol_reuse_by_a_listing_after_its_own_earlier_use_is_allowed() -> None:
    validate_instrument_registry(
        [_rec("a", 0, 10, "S"), _rec("a", 10, 20, "T"), _rec("a", 20, 30, "S")]
    )


def test_multiple_exchanges_are_validated_independently() -> None:
    validate_instrument_registry(
        [
            _rec("nse-1", 0, None, "SYM", Exchange.NSE),
            _rec("bse-1", 0, None, "SYM", Exchange.BSE),
            _rec("bse-2", 0, None, "OTHER", Exchange.BSE),
        ]
    )
    with pytest.raises(ContractValidationError, match="BSE:SYM"):
        validate_instrument_registry(
            [
                _rec("bse-1", 0, None, "SYM", Exchange.BSE),
                _rec("bse-2", 5, 6, "SYM", Exchange.BSE),
                _rec("nse-1", 0, None, "SYM", Exchange.NSE),
            ]
        )


def test_registry_accepts_iterators_and_does_not_mutate_input() -> None:
    records = [_rec("a", 10, 20, "B"), _rec("a", 0, 10, "A")]
    validate_instrument_registry(iter(records))
    assert [r.trading_symbol for r in records] == ["B", "A"]


# ------------------------------------------------------------------------ scale


def test_large_valid_registry_passes_in_any_order() -> None:
    records = []
    for i in range(3000):
        iid = f"inst-{i}"
        exchange = Exchange.NSE if i % 2 == 0 else Exchange.BSE
        records.append(_rec(iid, 0, 50, f"S{i}", exchange))
        records.append(_rec(iid, 50, None, f"T{i}", exchange))
        if i % 10 == 0:  # reuse the retired symbol after its previous holder's interval ended
            records.append(_rec(f"reuse-{i}", 50, None, f"S{i}", exchange))
    validate_instrument_registry(records)
    validate_instrument_registry(list(reversed(records)))


def test_large_registry_with_one_late_violation_is_detected() -> None:
    records = [_rec(f"inst-{i}", 0, None, f"S{i}") for i in range(5000)]
    records.append(_rec("intruder", 10, 20, "S4999"))
    with pytest.raises(ContractValidationError, match="same time"):
        validate_instrument_registry(records)
    records[-1] = _rec("inst-777", 10, 20, "OTHER")
    with pytest.raises(ContractValidationError, match="overlapping"):
        validate_instrument_registry(records)
