import dataclasses
from datetime import timedelta
from decimal import Decimal

import pytest

from contract_factories import IST, T0, make_bar, make_update
from skynet.contracts import (
    BarStatus,
    ContractValidationError,
    DataQualityReason,
    DataQualityStatus,
    MarketSession,
)

R = DataQualityReason
FLAGGED = DataQualityStatus.FLAGGED

# ---------------------------------------------------------------- MarketUpdate


def test_update_valid_construction_and_defaults() -> None:
    upd = make_update()
    assert upd.source_sequence is None and upd.last_traded_quantity is None
    assert upd.best_bid is None and upd.best_ask is None
    assert upd.quality_status is DataQualityStatus.OK and upd.quality_reasons == ()
    assert upd.identity_key == ("synthetic-feed", "upd-1")


def test_update_full_construction() -> None:
    upd = make_update(
        source_sequence=42,
        last_traded_quantity=10,
        best_bid=Decimal("100.05"),
        best_ask=Decimal("100.15"),
        session=MarketSession.PRE_OPEN,
    )
    assert (upd.source_sequence, upd.last_traded_quantity) == (42, 10)
    assert upd.best_bid < upd.best_ask


def test_update_decimal_precision_preserved() -> None:
    upd = make_update(last_price=Decimal("1234.567890"), best_bid=Decimal("0.000001"))
    assert str(upd.last_price) == "1234.567890"
    assert str(upd.best_bid) == "0.000001"


def test_update_timestamps_normalized_and_naive_rejected() -> None:
    upd = make_update(event_timestamp=T0.astimezone(IST), received_at=T0.astimezone(IST))
    assert upd.event_timestamp.utcoffset() == timedelta(0)
    assert upd.event_timestamp == T0
    with pytest.raises(ContractValidationError, match="MarketUpdate.received_at"):
        make_update(received_at=T0.replace(tzinfo=None))
    with pytest.raises(ContractValidationError, match="MarketUpdate.event_timestamp"):
        make_update(event_timestamp=T0.replace(tzinfo=None))


def test_update_missing_event_timestamp_must_be_flagged_and_never_backfilled() -> None:
    with pytest.raises(ContractValidationError, match="MISSING_EVENT_TIMESTAMP"):
        make_update(event_timestamp=None)
    with pytest.raises(ContractValidationError, match="MISSING_EVENT_TIMESTAMP"):
        make_update(event_timestamp=None, quality_status=FLAGGED, quality_reasons=(R.SEQUENCE_GAP,))
    upd = make_update(
        event_timestamp=None, quality_status=FLAGGED, quality_reasons=(R.MISSING_EVENT_TIMESTAMP,)
    )
    assert upd.event_timestamp is None
    assert upd.received_at == T0 + timedelta(milliseconds=5)


def test_event_equal_to_receipt_is_fine_but_event_after_receipt_needs_flag() -> None:
    assert make_update(event_timestamp=T0, received_at=T0)
    late = T0 + timedelta(microseconds=1)
    with pytest.raises(ContractValidationError, match="EVENT_AFTER_RECEIPT"):
        make_update(event_timestamp=late, received_at=T0)
    flagged = make_update(
        event_timestamp=late,
        received_at=T0,
        quality_status=FLAGGED,
        quality_reasons=(R.EVENT_AFTER_RECEIPT,),
    )
    assert flagged.event_timestamp > flagged.received_at  # anomaly retained, not discarded


def test_missing_volume_is_distinct_from_zero_volume() -> None:
    missing = make_update(cumulative_volume=None)
    zero = make_update(cumulative_volume=0)
    assert missing.cumulative_volume is None
    assert zero.cumulative_volume == 0 and zero.cumulative_volume is not None
    assert missing != zero


def test_missing_price_allowed_and_nothing_is_inferred() -> None:
    upd = make_update(last_price=None, cumulative_volume=None)
    assert upd.last_price is None and upd.cumulative_volume is None
    assert upd.last_traded_quantity is None and upd.best_bid is None


def test_price_and_volume_fields_are_required_explicitly() -> None:
    with pytest.raises(TypeError):
        make_update_without("last_price")
    with pytest.raises(TypeError):
        make_update_without("cumulative_volume")
    with pytest.raises(TypeError):
        make_update_without("event_timestamp")


def make_update_without(field: str) -> object:
    from skynet.contracts import MarketUpdate

    kwargs = {
        "update_id": "u",
        "instrument_id": "i",
        "source_id": "s",
        "event_timestamp": T0,
        "received_at": T0,
        "last_price": Decimal(1),
        "cumulative_volume": 1,
        "session": MarketSession.REGULAR,
    }
    del kwargs[field]
    return MarketUpdate(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize("field", ["last_price", "best_bid", "best_ask"])
@pytest.mark.parametrize(
    "bad",
    [Decimal(0), Decimal("-0.01"), -5, Decimal("NaN"), Decimal("Infinity"), 1.5, "10", True],
)
def test_update_invalid_prices_rejected(field: str, bad: object) -> None:
    with pytest.raises(ContractValidationError, match=f"MarketUpdate.{field}"):
        make_update(**{field: bad})


@pytest.mark.parametrize("field", ["cumulative_volume", "last_traded_quantity", "source_sequence"])
@pytest.mark.parametrize("bad", [-1, 1.5, "5", Decimal(5), True, False, float("nan")])
def test_update_invalid_integers_rejected(field: str, bad: object) -> None:
    with pytest.raises(ContractValidationError, match=f"MarketUpdate.{field}"):
        make_update(**{field: bad})


def test_update_zero_quantities_are_genuine_values() -> None:
    upd = make_update(cumulative_volume=0, last_traded_quantity=0, source_sequence=0)
    assert (upd.cumulative_volume, upd.last_traded_quantity, upd.source_sequence) == (0, 0, 0)


def test_cumulative_volume_and_last_quantity_are_independent() -> None:
    upd = make_update(cumulative_volume=500, last_traded_quantity=999)
    assert upd.last_traded_quantity > upd.cumulative_volume  # no cross-field inference


@pytest.mark.parametrize("field", ["update_id", "instrument_id", "source_id"])
@pytest.mark.parametrize("bad", ["", " ", None, 7])
def test_update_blank_identifiers_rejected(field: str, bad: object) -> None:
    with pytest.raises(ContractValidationError, match=f"MarketUpdate.{field}"):
        make_update(**{field: bad})


def test_update_invalid_session_and_quality_enums_rejected() -> None:
    with pytest.raises(ContractValidationError, match="MarketUpdate.session"):
        make_update(session="REGULAR")
    with pytest.raises(ContractValidationError, match="MarketUpdate.session"):
        make_update(session=None)
    with pytest.raises(ContractValidationError, match="quality_status"):
        make_update(quality_status="OK")
    with pytest.raises(ContractValidationError, match=r"quality_reasons\[0\]"):
        make_update(quality_status=FLAGGED, quality_reasons=("SEQUENCE_GAP",))
    with pytest.raises(ContractValidationError, match="quality_reasons"):
        make_update(quality_status=FLAGGED, quality_reasons="SEQUENCE_GAP")


def test_every_session_value_is_accepted() -> None:
    for session in MarketSession:
        assert make_update(session=session).session is session


def test_quality_status_reason_consistency() -> None:
    with pytest.raises(ContractValidationError, match="must be empty when status is OK"):
        make_update(quality_reasons=(R.SEQUENCE_GAP,))
    for status in (DataQualityStatus.FLAGGED, DataQualityStatus.UNUSABLE):
        with pytest.raises(ContractValidationError, match="required when status"):
            make_update(quality_status=status)
        assert make_update(quality_status=status, quality_reasons=(R.DUPLICATE_SUSPECTED,))
    with pytest.raises(ContractValidationError, match="duplicates"):
        make_update(quality_status=FLAGGED, quality_reasons=(R.SEQUENCE_GAP, R.SEQUENCE_GAP))


def test_crossed_book_is_flagged_not_silently_accepted_or_discarded() -> None:
    kwargs = {"best_bid": Decimal("101"), "best_ask": Decimal("100")}
    with pytest.raises(ContractValidationError, match="CROSSED_BOOK"):
        make_update(**kwargs)
    upd = make_update(**kwargs, quality_status=FLAGGED, quality_reasons=(R.CROSSED_BOOK,))
    assert upd.best_bid > upd.best_ask


def test_locked_book_and_single_sided_book_are_fine() -> None:
    assert make_update(best_bid=Decimal("100"), best_ask=Decimal("100"))
    assert make_update(best_bid=Decimal("100"))
    assert make_update(best_ask=Decimal("100"))


def test_observable_feed_anomalies_can_be_recorded() -> None:
    for reason in (
        R.SEQUENCE_GAP,
        R.SEQUENCE_REGRESSION,
        R.VOLUME_REGRESSION,
        R.DUPLICATE_SUSPECTED,
    ):
        upd = make_update(quality_status=FLAGGED, quality_reasons=(reason,))
        assert reason in upd.quality_reasons


def test_update_immutable_and_hashable() -> None:
    upd = make_update(quality_status=FLAGGED, quality_reasons=[R.SEQUENCE_GAP])
    assert isinstance(upd.quality_reasons, tuple)
    with pytest.raises(dataclasses.FrozenInstanceError):
        upd.last_price = Decimal(1)  # type: ignore[misc]
    assert hash(upd) == hash(make_update(quality_status=FLAGGED, quality_reasons=(R.SEQUENCE_GAP,)))


def test_update_list_input_cannot_be_mutated_afterwards() -> None:
    reasons = [R.SEQUENCE_GAP]
    upd = make_update(quality_status=FLAGGED, quality_reasons=reasons)
    reasons.append(R.CROSSED_BOOK)
    assert upd.quality_reasons == (R.SEQUENCE_GAP,)


def test_update_duplicate_identity_semantics() -> None:
    a = make_update()
    same = make_update()
    conflicting = make_update(last_price=Decimal("100.20"))
    other_source = make_update(source_id="other-feed")
    assert a == same and a.identity_key == same.identity_key
    assert a != conflicting and a.identity_key == conflicting.identity_key  # detectable conflict
    assert a.identity_key != other_source.identity_key  # ids are namespaced by source


# ------------------------------------------------------------------------- Bar


def test_bar_valid_construction() -> None:
    bar = make_bar()
    assert bar.is_complete and bar.status is BarStatus.COMPLETE
    assert bar.revision == 1
    assert bar.identity_key == ("synthetic-feed", "bar-1", 1)
    assert str(bar.low) == "99.75"


def test_bar_timestamps_normalized_and_naive_rejected() -> None:
    bar = make_bar(
        interval_start=T0.astimezone(IST),
        interval_end=(T0 + timedelta(minutes=1)).astimezone(IST),
        available_at=(T0 + timedelta(minutes=2)).astimezone(IST),
    )
    for stamp in (bar.interval_start, bar.interval_end, bar.available_at):
        assert stamp.utcoffset() == timedelta(0)
    for field in ("interval_start", "interval_end", "available_at"):
        value = getattr(make_bar(), field).replace(tzinfo=None)
        with pytest.raises(ContractValidationError, match=f"Bar.{field}"):
            make_bar(**{field: value})


def test_bar_interval_ordering_boundaries() -> None:
    with pytest.raises(ContractValidationError, match="strictly before"):
        make_bar(interval_end=T0)
    with pytest.raises(ContractValidationError, match="strictly before"):
        make_bar(interval_end=T0 - timedelta(seconds=1))
    assert make_bar(interval_end=T0 + timedelta(microseconds=1), available_at=T0 + timedelta(1))


def test_completed_bar_availability_boundaries() -> None:
    end = T0 + timedelta(minutes=1)
    assert make_bar(available_at=end).available_at == end  # exactly at the end is allowed
    with pytest.raises(ContractValidationError, match="before interval_end"):
        make_bar(available_at=end - timedelta(microseconds=1))


def test_incomplete_bar_is_explicit_and_may_be_available_mid_interval() -> None:
    mid = T0 + timedelta(seconds=30)
    partial = make_bar(status=BarStatus.INCOMPLETE, available_at=mid)
    assert not partial.is_complete and partial.status is BarStatus.INCOMPLETE
    assert partial != make_bar(available_at=T0 + timedelta(minutes=1))
    assert make_bar(status=BarStatus.INCOMPLETE, available_at=T0)  # boundary: at start
    with pytest.raises(ContractValidationError, match="before interval_start"):
        make_bar(status=BarStatus.INCOMPLETE, available_at=T0 - timedelta(microseconds=1))


def test_bar_status_is_required_and_validated() -> None:
    for bad in ("COMPLETE", None, True):
        with pytest.raises(ContractValidationError, match="Bar.status"):
            make_bar(status=bad)


def test_bar_point_in_time_availability() -> None:
    bar = make_bar()
    assert not bar.is_available_at(bar.available_at - timedelta(microseconds=1))
    assert bar.is_available_at(bar.available_at)
    with pytest.raises(ContractValidationError, match="timezone-aware"):
        bar.is_available_at(T0.replace(tzinfo=None))


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"high": Decimal("99.00")}, "high"),  # below open/close
        ({"high": Decimal("100.99")}, "high"),  # just below close
        ({"low": Decimal("100.10")}, "low"),  # above open
        ({"low": Decimal("101.60")}, "high"),  # above high (high check fires first)
        ({"open": Decimal("102"), "high": Decimal("101.5")}, "high"),
        ({"close": Decimal("99.00")}, "low"),  # close below low
    ],
)
def test_impossible_ohlc_rejected(overrides: dict[str, Decimal], field: str) -> None:
    with pytest.raises(ContractValidationError, match=f"Bar.{field}"):
        make_bar(**overrides)


def test_ohlc_equality_boundaries_allowed() -> None:
    flat = make_bar(open=Decimal("50"), high=Decimal("50"), low=Decimal("50"), close=Decimal("50"))
    assert flat.high == flat.low
    assert make_bar(high=Decimal("101.00"))  # high == close
    assert make_bar(low=Decimal("100.00"))  # low == open


@pytest.mark.parametrize("field", ["open", "high", "low", "close"])
@pytest.mark.parametrize(
    "bad", [Decimal(0), Decimal("-1"), Decimal("NaN"), Decimal("Infinity"), 1.5, "1", None, True]
)
def test_bar_invalid_prices_rejected(field: str, bad: object) -> None:
    with pytest.raises(ContractValidationError, match=f"Bar.{field}"):
        make_bar(**{field: bad})


def test_bar_volume_missing_vs_zero_and_invalid() -> None:
    assert make_bar(volume=None).volume is None
    assert make_bar(volume=0).volume == 0
    assert make_bar(volume=None) != make_bar(volume=0)
    for bad in (-1, 1.0, "5", True, Decimal(3)):
        with pytest.raises(ContractValidationError, match="Bar.volume"):
            make_bar(volume=bad)


@pytest.mark.parametrize("bad", [0, -1, 1.0, "1", None, True])
def test_bar_invalid_revision_rejected(bad: object) -> None:
    with pytest.raises(ContractValidationError, match="Bar.revision"):
        make_bar(revision=bad)


def test_bar_revisions_remain_identifiable_and_immutable() -> None:
    first = make_bar()
    second = make_bar(revision=2, close=Decimal("100.50"), available_at=T0 + timedelta(hours=1))
    assert first.identity_key != second.identity_key
    assert (first.source_id, first.bar_id) == (second.source_id, second.bar_id)
    assert first.close == Decimal("101.00")  # original untouched
    with pytest.raises(dataclasses.FrozenInstanceError):
        first.revision = 2  # type: ignore[misc]
    revised = dataclasses.replace(first, revision=3)
    assert revised.revision == 3 and first.revision == 1
    with pytest.raises(ContractValidationError):
        dataclasses.replace(first, revision=0)


def test_bar_duplicate_identity_semantics() -> None:
    a = make_bar()
    conflicting = make_bar(volume=1)
    assert a == make_bar()
    assert a != conflicting and a.identity_key == conflicting.identity_key


@pytest.mark.parametrize("field", ["bar_id", "instrument_id", "source_id"])
@pytest.mark.parametrize("bad", ["", "  ", None])
def test_bar_blank_identifiers_rejected(field: str, bad: object) -> None:
    with pytest.raises(ContractValidationError, match=f"Bar.{field}"):
        make_bar(**{field: bad})
