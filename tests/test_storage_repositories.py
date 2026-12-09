from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from contract_factories import (
    T0,
    make_bar,
    make_coverage,
    make_instrument,
    make_missing_coverage,
    make_strategy,
    make_update,
)
from skynet.contracts import (
    BarStatus,
    ContractValidationError,
    CoverageReason,
    CoverageStatus,
    EligibilityStatus,
    Exchange,
    MarketDataField,
    ResearchHorizon,
    StrategyParameters,
    StrategyValidationStatus,
)
from skynet.storage import (
    MAX_PAGE_SIZE,
    BarRepository,
    ConflictError,
    ConsistencyError,
    CorruptRecordError,
    CoverageRepository,
    Database,
    InsertStatus,
    InstrumentRepository,
    MarketUpdateRepository,
    MissingReferenceError,
    StrategyRepository,
    encode,
)
from storage_support import raw_connection, seed_reference_data, table_count

MIN = timedelta(minutes=1)
SEC = timedelta(seconds=1)
ID = "inst-0001"


@pytest.fixture
def seeded(db: Database) -> Database:
    seed_reference_data(db)
    return db


def tamper(path: Path, table: str, sql: str, params: tuple[object, ...] = ()) -> None:
    """Simulate out-of-band damage: someone with schema access removes triggers, edits a row."""
    with raw_connection(path) as raw:
        for suffix in ("no_update", "no_delete"):
            raw.execute(f"DROP TRIGGER IF EXISTS {table}_{suffix}")
        raw.execute(sql, params)


# ------------------------------------------------------------------------- instruments


def test_instrument_insert_get_and_idempotence(db: Database) -> None:
    repo = InstrumentRepository(db)
    record = make_instrument()
    assert repo.insert(record) is InsertStatus.INSERTED
    assert repo.insert(make_instrument()) is InsertStatus.UNCHANGED
    assert repo.get(ID, T0) == record
    assert repo.get(ID, T0 + SEC) is None
    assert repo.get("other", T0) is None
    assert table_count(Path(db.path), "instrument_records") == 1


@pytest.mark.parametrize(
    "change",
    [
        {"trading_symbol": "OTHER"},
        {"eligibility": EligibilityStatus.INELIGIBLE},
        {"isin": None},
        {"company_id": "co-9"},
        {"listing_valid_to": T0 + timedelta(days=1)},
    ],
)
def test_conflicting_instrument_under_same_identity_is_rejected(
    db: Database, change: dict[str, object]
) -> None:
    repo = InstrumentRepository(db)
    original = make_instrument()
    repo.insert(original)
    with pytest.raises(ConflictError):
        repo.insert(make_instrument(**change))
    assert repo.get(ID, T0) == original  # untouched


def test_listing_valid_at_boundaries_and_symbol_change(db: Database) -> None:
    repo = InstrumentRepository(db)
    change_at = T0 + timedelta(days=30)
    first = make_instrument(listing_valid_to=change_at)
    second = make_instrument(trading_symbol="RENAMED", listing_valid_from=change_at)
    repo.insert(second)  # insertion order must not matter
    repo.insert(first)
    assert repo.get_listing_at(ID, T0 - SEC) is None
    assert repo.get_listing_at(ID, T0) == first
    assert repo.get_listing_at(ID, change_at - timedelta(microseconds=1)) == first
    assert repo.get_listing_at(ID, change_at) == second  # half-open: end excluded
    assert repo.get_listing_at(ID, change_at + timedelta(days=3650)) == second
    assert repo.get_listing_at("unknown", T0) is None
    history = repo.list_history(ID)
    assert history.items == (first, second) and history.next_cursor is None


def test_closed_listing_is_not_valid_after_its_end(db: Database) -> None:
    repo = InstrumentRepository(db)
    repo.insert(make_instrument(listing_valid_to=T0 + MIN))
    assert repo.get_listing_at(ID, T0 + MIN) is None


def test_listing_cannot_change_exchange(db: Database) -> None:
    repo = InstrumentRepository(db)
    repo.insert(make_instrument(listing_valid_to=T0 + MIN))
    with pytest.raises(ConsistencyError, match="BSE"):
        repo.insert(make_instrument(exchange=Exchange.BSE, listing_valid_from=T0 + 2 * MIN))


@pytest.mark.parametrize(
    ("start", "end"),
    [
        (T0 + timedelta(days=1), T0 + timedelta(days=3)),  # nested
        (T0 - timedelta(days=1), T0 + timedelta(days=1)),  # overlaps start
        (T0 + timedelta(days=9), T0 + timedelta(days=11)),  # overlaps end
        (T0 - timedelta(days=1), None),  # open-ended swallowing it
        (T0 + timedelta(days=9), None),
    ],
)
def test_overlapping_listing_intervals_are_rejected(db: Database, start, end) -> None:  # type: ignore[no-untyped-def]
    repo = InstrumentRepository(db)
    repo.insert(make_instrument(listing_valid_to=T0 + timedelta(days=10)))
    with pytest.raises(ConsistencyError, match="overlapping"):
        repo.insert(make_instrument(listing_valid_from=start, listing_valid_to=end))
    assert table_count(Path(db.path), "instrument_records") == 1


def test_adjacent_intervals_are_allowed(db: Database) -> None:
    repo = InstrumentRepository(db)
    boundary = T0 + timedelta(days=10)
    repo.insert(make_instrument(listing_valid_to=boundary))
    assert repo.insert(make_instrument(listing_valid_from=boundary)) is InsertStatus.INSERTED


def test_open_ended_listing_blocks_later_intervals(db: Database) -> None:
    repo = InstrumentRepository(db)
    repo.insert(make_instrument())  # open-ended
    with pytest.raises(ConsistencyError):
        repo.insert(make_instrument(listing_valid_from=T0 + timedelta(days=500)))


def test_known_isin_and_company_conflicts_are_rejected_but_unknown_is_compatible(
    db: Database,
) -> None:
    repo = InstrumentRepository(db)
    repo.insert(make_instrument(isin=None, company_id=None, listing_valid_to=T0 + MIN))
    later = T0 + MIN
    repo.insert(
        make_instrument(listing_valid_from=later, listing_valid_to=later + MIN, company_id="co-1")
    )
    # a later record may omit what is known, or repeat it
    repo.insert(
        make_instrument(
            listing_valid_from=later + MIN,
            listing_valid_to=later + 2 * MIN,
            isin=None,
            company_id="co-1",
        )
    )
    with pytest.raises(ConsistencyError, match="company_id"):
        repo.insert(make_instrument(listing_valid_from=later + 2 * MIN, company_id="co-other"))
    repo.insert(
        make_instrument(listing_valid_from=later + 2 * MIN, isin="INE002A01018", company_id="co-1")
    )


def test_two_different_known_isins_for_one_listing_are_rejected(db: Database) -> None:
    repo = InstrumentRepository(db)
    repo.insert(make_instrument(listing_valid_to=T0 + MIN))
    with pytest.raises(ConsistencyError, match="isin"):
        repo.insert(make_instrument(listing_valid_from=T0 + MIN, isin="INE009A01021"))


def test_nse_and_bse_listings_may_share_an_isin(db: Database) -> None:
    repo = InstrumentRepository(db)
    repo.insert(make_instrument())
    other = make_instrument(instrument_id="inst-bse", exchange=Exchange.BSE)
    assert repo.insert(other) is InsertStatus.INSERTED


def test_symbol_cannot_be_held_by_two_instruments_at_once_but_may_be_reused_later(
    db: Database, db_path: Path
) -> None:
    repo = InstrumentRepository(db)
    repo.insert(make_instrument(listing_valid_to=T0 + timedelta(days=10)))
    with pytest.raises(ConsistencyError, match="SYNTH"):
        repo.insert(make_instrument(instrument_id="inst-2", isin=None))
    assert repo.get_listing_at("inst-2", T0) is None
    assert table_count(db_path, "listings") == 1  # the rolled-back listing row left no trace
    # same symbol on the other exchange is a different symbol space
    repo.insert(make_instrument(instrument_id="inst-3", exchange=Exchange.BSE, isin=None))
    # reuse after the first holder's interval ended
    reused = make_instrument(
        instrument_id="inst-2", isin=None, listing_valid_from=T0 + timedelta(days=10)
    )
    assert repo.insert(reused) is InsertStatus.INSERTED


def test_instrument_queries_validate_arguments(db: Database) -> None:
    repo = InstrumentRepository(db)
    naive = T0.replace(tzinfo=None)
    with pytest.raises(ContractValidationError):
        repo.get_listing_at(ID, naive)
    with pytest.raises(ContractValidationError):
        repo.get(ID, naive)
    with pytest.raises(ContractValidationError):
        repo.get_listing_at("has space", T0)
    with pytest.raises(TypeError):
        repo.insert(make_bar())  # type: ignore[arg-type]


# --------------------------------------------------------------------- market updates


def test_market_update_insert_idempotence_and_conflict(seeded: Database) -> None:
    repo = MarketUpdateRepository(seeded)
    update = make_update()
    assert repo.insert(update) is InsertStatus.INSERTED
    assert repo.insert(make_update()) is InsertStatus.UNCHANGED
    assert repo.get("synthetic-feed", "upd-1") == update
    with pytest.raises(ConflictError):
        repo.insert(make_update(last_price=Decimal("100.11")))
    with pytest.raises(ConflictError):
        repo.insert(make_update(last_price=Decimal("100.1")))  # equal value, different precision
    assert repo.get("synthetic-feed", "upd-1") == update


def test_update_ids_are_scoped_to_their_source(seeded: Database) -> None:
    repo = MarketUpdateRepository(seeded)
    repo.insert(make_update(source_id="feed-a"))
    assert repo.insert(make_update(source_id="feed-b", last_price=Decimal("9"))) is (
        InsertStatus.INSERTED
    )


def test_market_update_requires_known_instrument(db: Database, db_path: Path) -> None:
    with pytest.raises(MissingReferenceError, match="inst-0001"):
        MarketUpdateRepository(db).insert(make_update())
    assert table_count(db_path, "market_updates") == 0


def test_updates_received_by_cutoff_exclude_future_data(seeded: Database) -> None:
    repo = MarketUpdateRepository(seeded)
    for i in range(5):
        repo.insert(make_update(update_id=f"u{i}", event_timestamp=T0, received_at=T0 + i * SEC))
    # event time is early but receipt is late: must stay invisible before it was received
    repo.insert(make_update(update_id="late", event_timestamp=T0, received_at=T0 + 100 * SEC))
    got = repo.list_received_by(ID, T0 + 2 * SEC).items
    assert [u.update_id for u in got] == ["u0", "u1", "u2"]
    assert repo.list_received_by(ID, T0 - SEC).items == ()
    assert [u.update_id for u in repo.list_received_by(ID, T0 + 100 * SEC).items][-1] == "late"
    inclusive = repo.list_received_by(ID, T0 + 100 * SEC - timedelta(microseconds=1)).items
    assert "late" not in [u.update_id for u in inclusive]


def test_updates_are_scoped_by_instrument_and_optional_source(seeded: Database) -> None:
    InstrumentRepository(seeded).insert(make_instrument(instrument_id="inst-2", trading_symbol="B"))
    repo = MarketUpdateRepository(seeded)
    repo.insert(make_update(update_id="a1", source_id="a"))
    repo.insert(make_update(update_id="b1", source_id="b"))
    repo.insert(make_update(update_id="x1", instrument_id="inst-2"))
    end = T0 + MIN
    assert [u.update_id for u in repo.list_received_by(ID, end).items] == ["a1", "b1"]
    assert [u.update_id for u in repo.list_received_by(ID, end, source_id="b").items] == ["b1"]
    assert [u.update_id for u in repo.list_received_by("inst-2", end).items] == ["x1"]


def test_update_ordering_is_deterministic_with_ties(seeded: Database) -> None:
    repo = MarketUpdateRepository(seeded)
    same_time = T0 + SEC
    ids = [("s2", "b"), ("s1", "z"), ("s1", "a"), ("s2", "a")]
    for source, update in ids:  # insertion order differs from key order
        repo.insert(make_update(source_id=source, update_id=update, received_at=same_time))
    repo.insert(
        make_update(
            source_id="s9", update_id="first", received_at=T0 + 1 * timedelta(microseconds=1)
        )
    )
    order = [(u.source_id, u.update_id) for u in repo.list_received_by(ID, T0 + MIN).items]
    assert order == [("s9", "first"), ("s1", "a"), ("s1", "z"), ("s2", "a"), ("s2", "b")]
    assert order == [(u.source_id, u.update_id) for u in repo.list_received_by(ID, T0 + MIN).items]


def test_updates_paginate_without_loss_or_repeat(seeded: Database) -> None:
    repo = MarketUpdateRepository(seeded)
    for i in range(25):
        repo.insert(make_update(update_id=f"u{i:02d}", received_at=T0 + (i // 3) * SEC))
    seen: list[str] = []
    cursor = None
    pages = 0
    while True:
        page = repo.list_received_by(ID, T0 + MIN, limit=10, cursor=cursor)
        assert len(page.items) <= 10
        seen.extend(u.update_id for u in page.items)
        pages += 1
        if page.next_cursor is None:
            break
        cursor = page.next_cursor
    assert pages == 3 and seen == [f"u{i:02d}" for i in range(25)]
    exact = repo.list_received_by(ID, T0 + MIN, limit=25)
    assert len(exact.items) == 25 and exact.next_cursor is None


@pytest.mark.parametrize("limit", [0, -1, MAX_PAGE_SIZE + 1, True, 1.5, "10", None])
def test_limit_is_validated(seeded: Database, limit: object) -> None:
    with pytest.raises(ValueError):
        MarketUpdateRepository(seeded).list_received_by(ID, T0, limit=limit)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "cursor", [(), (1,), ("a", "b", "c"), [1, "a", "b"], (True, "a", "b"), "x"]
)
def test_cursor_is_validated(seeded: Database, cursor: object) -> None:
    with pytest.raises(ValueError, match="cursor"):
        MarketUpdateRepository(seeded).list_received_by(ID, T0, cursor=cursor)  # type: ignore[arg-type]


def test_naive_cutoff_is_rejected_and_clock_is_never_consulted(seeded: Database) -> None:
    repo = MarketUpdateRepository(seeded)
    with pytest.raises(ContractValidationError):
        repo.list_received_by(ID, T0.replace(tzinfo=None))
    repo.insert(make_update())
    # a cutoff far before "now" (2026 vs the real clock) behaves purely from the argument
    assert repo.list_received_by(ID, T0 - timedelta(days=400)).items == ()


# ------------------------------------------------------------------------------- bars


def test_bar_insert_idempotence_and_conflict_preserve_original(seeded: Database) -> None:
    repo = BarRepository(seeded)
    bar = make_bar()
    assert repo.insert(bar) is InsertStatus.INSERTED
    assert repo.insert(make_bar()) is InsertStatus.UNCHANGED
    with pytest.raises(ConflictError):
        repo.insert(make_bar(close=Decimal("101.01")))
    assert repo.get("synthetic-feed", "bar-1", 1) == bar
    assert repo.get("synthetic-feed", "bar-1", 2) is None
    with pytest.raises(ValueError):
        repo.get("synthetic-feed", "bar-1", True)  # type: ignore[arg-type]


def test_bar_revisions_are_preserved_not_overwritten(seeded: Database, db_path: Path) -> None:
    repo = BarRepository(seeded)
    first = make_bar()
    correction = make_bar(revision=2, close=Decimal("100.80"), available_at=T0 + 10 * MIN)
    repo.insert(first)
    repo.insert(correction)
    assert table_count(db_path, "bars") == 2
    assert repo.get("synthetic-feed", "bar-1", 1) == first
    assert repo.get("synthetic-feed", "bar-1", 2) == correction
    both = repo.list_revisions("synthetic-feed", "bar-1")
    assert both.items == (first, correction)
    only_first = repo.list_revisions("synthetic-feed", "bar-1", cutoff=T0 + 5 * MIN)
    assert only_first.items == (first,)


def test_latest_revision_by_cutoff_never_exposes_future_revisions(seeded: Database) -> None:
    repo = BarRepository(seeded)
    first = make_bar(available_at=T0 + MIN + SEC)
    second = make_bar(revision=2, close=Decimal("100.5"), available_at=T0 + 10 * MIN)
    repo.insert(second)  # inserted first on purpose
    repo.insert(first)
    before_any = repo.list_available_by(ID, T0 + MIN)
    assert before_any.items == ()
    assert repo.list_available_by(ID, T0 + MIN + SEC).items == (first,)
    assert repo.list_available_by(ID, T0 + 10 * MIN - timedelta(microseconds=1)).items == (first,)
    assert repo.list_available_by(ID, T0 + 10 * MIN).items == (second,)
    assert repo.list_available_by(ID, T0 + 999 * MIN).items == (second,)


def test_late_arriving_bar_is_invisible_even_if_its_interval_has_ended(seeded: Database) -> None:
    repo = BarRepository(seeded)
    late = make_bar(available_at=T0 + 60 * MIN)  # interval ended at T0+1min
    repo.insert(late)
    assert repo.list_available_by(ID, T0 + 30 * MIN).items == ()
    assert repo.list_available_by(ID, T0 + 60 * MIN).items == (late,)


def test_incomplete_bars_are_not_returned_as_completed_observations(seeded: Database) -> None:
    repo = BarRepository(seeded)
    partial = make_bar(status=BarStatus.INCOMPLETE, available_at=T0 + 30 * SEC, volume=None)
    repo.insert(partial)
    cutoff = T0 + 5 * MIN  # interval ended long ago but only a partial snapshot is known
    assert repo.list_available_by(ID, cutoff).items == ()
    assert repo.list_available_by(ID, cutoff, completed_only=False).items == (partial,)
    assert not partial.is_complete


def test_later_partial_revision_does_not_replace_a_complete_one(seeded: Database) -> None:
    repo = BarRepository(seeded)
    complete = make_bar()
    partial_later = make_bar(
        revision=2, status=BarStatus.INCOMPLETE, available_at=T0 + 5 * MIN, volume=None
    )
    repo.insert(complete)
    repo.insert(partial_later)
    assert repo.list_available_by(ID, T0 + 9 * MIN).items == (complete,)
    assert repo.list_available_by(ID, T0 + 9 * MIN, completed_only=False).items == (partial_later,)


def test_bar_queries_order_filter_and_paginate(seeded: Database) -> None:
    repo = BarRepository(seeded)
    for i in range(7):
        start = T0 + i * MIN
        repo.insert(
            make_bar(
                bar_id=f"b{i}",
                source_id="s2" if i % 2 else "s1",
                interval_start=start,
                interval_end=start + MIN,
                available_at=start + MIN,
            )
        )
    end = T0 + 60 * MIN
    every = repo.list_available_by(ID, end).items
    assert [b.bar_id for b in every] == [f"b{i}" for i in range(7)]
    assert [b.bar_id for b in repo.list_available_by(ID, end, source_id="s2").items] == [
        "b1",
        "b3",
        "b5",
    ]
    assert [b.bar_id for b in repo.list_available_by(ID, T0 + 3 * MIN).items] == ["b0", "b1", "b2"]
    just_before = T0 + 3 * MIN - timedelta(microseconds=1)
    assert [b.bar_id for b in repo.list_available_by(ID, just_before).items] == ["b0", "b1"]
    collected, cursor = [], None
    while True:
        page = repo.list_available_by(ID, end, limit=3, cursor=cursor)
        assert len(page.items) <= 3
        collected += [b.bar_id for b in page.items]
        if page.next_cursor is None:
            break
        cursor = page.next_cursor
    assert collected == [f"b{i}" for i in range(7)]
    revs = repo.list_revisions("s1", "b0", limit=1)
    assert len(revs.items) == 1 and revs.next_cursor is None


def test_revisions_must_describe_the_same_instrument_and_interval(seeded: Database) -> None:
    InstrumentRepository(seeded).insert(make_instrument(instrument_id="inst-2", trading_symbol="B"))
    repo = BarRepository(seeded)
    repo.insert(make_bar())
    other_interval = make_bar(
        revision=2, interval_start=T0 + MIN, interval_end=T0 + 2 * MIN, available_at=T0 + 3 * MIN
    )
    with pytest.raises(ConsistencyError, match="same instrument and interval"):
        repo.insert(other_interval)
    with pytest.raises(ConsistencyError):
        repo.insert(make_bar(revision=2, instrument_id="inst-2"))
    assert repo.insert(make_bar(revision=4, close=Decimal("100.9"))) is InsertStatus.INSERTED


def test_bar_requires_known_instrument(db: Database, db_path: Path) -> None:
    with pytest.raises(MissingReferenceError):
        BarRepository(db).insert(make_bar())
    assert table_count(db_path, "bars") == 0


# ---------------------------------------------------------------------------- coverage


def test_coverage_history_is_preserved(seeded: Database, db_path: Path) -> None:
    repo = CoverageRepository(seeded)
    t1, t2, t3 = T0 + 10 * SEC, T0 + 20 * SEC, T0 + 30 * SEC
    fresh = make_coverage(assessed_at=t1)
    missing = make_missing_coverage(assessed_at=t2)
    stale = make_coverage(
        assessed_at=t3,
        status=CoverageStatus.STALE,
        reasons=(CoverageReason.STALE_RECEIPT_TIME,),
    )
    for record in (stale, fresh, missing):
        assert repo.insert(record) is InsertStatus.INSERTED
    assert table_count(db_path, "coverage_observations") == 3
    assert repo.list_assessed_by(ID, t3).items == (fresh, missing, stale)
    assert repo.list_assessed_by(ID, t2).items == (fresh, missing)
    assert repo.latest_assessed_by(ID, "synthetic-feed", t2) == missing
    assert repo.latest_assessed_by(ID, "synthetic-feed", t3 + MIN) == stale
    assert repo.latest_assessed_by(ID, "synthetic-feed", t1 - SEC) is None
    assert repo.latest_assessed_by(ID, "other-feed", t3) is None


def test_coverage_duplicate_and_conflict(seeded: Database) -> None:
    repo = CoverageRepository(seeded)
    repo.insert(make_coverage())
    assert repo.insert(make_coverage()) is InsertStatus.UNCHANGED
    with pytest.raises(ConflictError):
        repo.insert(make_missing_coverage(assessed_at=make_coverage().assessed_at))


def test_coverage_future_assessments_are_excluded_and_ordering_is_stable(
    seeded: Database,
) -> None:
    repo = CoverageRepository(seeded)
    for source in ("s3", "s1", "s2"):
        repo.insert(make_coverage(source_id=source, assessed_at=T0 + 10 * SEC))
    repo.insert(make_coverage(source_id="s1", assessed_at=T0 + 99 * SEC))
    got = repo.list_assessed_by(ID, T0 + 50 * SEC).items
    assert [c.source_id for c in got] == ["s1", "s2", "s3"]
    assert [
        c.source_id for c in repo.list_assessed_by(ID, T0 + 50 * SEC, source_id="s2").items
    ] == ["s2"]
    page = repo.list_assessed_by(ID, T0 + 200 * SEC, limit=2)
    assert len(page.items) == 2 and page.next_cursor is not None
    rest = repo.list_assessed_by(ID, T0 + 200 * SEC, limit=2, cursor=page.next_cursor)
    assert len(rest.items) == 2 and rest.next_cursor is None


def test_coverage_requires_known_instrument(db: Database) -> None:
    with pytest.raises(MissingReferenceError):
        CoverageRepository(db).insert(make_coverage())


# -------------------------------------------------------------------------- strategies


def test_strategy_insert_idempotent_and_listed_in_order(db: Database) -> None:
    repo = StrategyRepository(db)
    for strategy, version in (("s2", "v1"), ("s1", "v2"), ("s1", "v1")):
        repo.insert(make_strategy(strategy_id=strategy, version_id=version))
    assert repo.insert(make_strategy(strategy_id="s1", version_id="v1")) is InsertStatus.UNCHANGED
    assert [(s.strategy_id, s.version_id) for s in repo.list_versions().items] == [
        ("s1", "v1"),
        ("s1", "v2"),
        ("s2", "v1"),
    ]
    assert [s.version_id for s in repo.list_versions("s1").items] == ["v1", "v2"]
    page = repo.list_versions(limit=2)
    assert repo.list_versions(limit=2, cursor=page.next_cursor).items[0].strategy_id == "s2"
    assert repo.get("s1", "v2") == make_strategy(strategy_id="s1", version_id="v2")
    assert repo.get("s1", "v9") is None


@pytest.mark.parametrize(
    "change",
    [
        {"parameters": StrategyParameters.from_mapping({"window": 21, "label": "x"})},
        {"parameters": StrategyParameters.from_mapping({"window": "20", "label": "x"})},
        {"parameters": StrategyParameters.from_mapping({"window": 20, "label": "x", "n": 1})},
        {"horizon": ResearchHorizon.DAYS_5},
        {"required_fields": (MarketDataField.BAR_CLOSE,)},
    ],
)
def test_conflicting_strategy_definition_is_rejected(
    db: Database, change: dict[str, object]
) -> None:
    repo = StrategyRepository(db)
    original = make_strategy()
    repo.insert(original)
    with pytest.raises(ConflictError, match="immutable"):
        repo.insert(make_strategy(**change))
    assert repo.get("synthetic-strategy", "v1") == original


def test_changed_validation_status_is_rejected_and_history_not_rewritten(db: Database) -> None:
    repo = StrategyRepository(db)
    original = make_strategy()
    repo.insert(original)
    promoted = make_strategy(
        validation_status=StrategyValidationStatus.HISTORICALLY_VALIDATED,
        validation_evidence_refs=("review-1",),
    )
    assert promoted.definition_fingerprint == original.definition_fingerprint
    with pytest.raises(ConflictError):
        repo.insert(promoted)
    assert repo.get("synthetic-strategy", "v1").validation_status is (  # type: ignore[union-attr]
        StrategyValidationStatus.UNVALIDATED
    )
    # the supported route: a new version id
    assert (
        repo.insert(
            make_strategy(
                version_id="v1.1",
                validation_status=StrategyValidationStatus.HISTORICALLY_VALIDATED,
                validation_evidence_refs=("review-1",),
            )
        )
        is InsertStatus.INSERTED
    )


# -------------------------------------------------------------- corrupt stored records


def test_row_with_malformed_payload_is_reported_not_returned(
    seeded: Database, db_path: Path
) -> None:
    repo = BarRepository(seeded)
    repo.insert(make_bar())
    tamper(db_path, "bars", "UPDATE bars SET payload = ?", ("{not json",))
    with pytest.raises(CorruptRecordError):
        repo.get("synthetic-feed", "bar-1", 1)
    with pytest.raises(CorruptRecordError):
        repo.list_available_by(ID, T0 + 9 * MIN)


def test_row_whose_columns_disagree_with_payload_is_reported(
    seeded: Database, db_path: Path
) -> None:
    repo = BarRepository(seeded)
    repo.insert(make_bar())
    tamper(db_path, "bars", "UPDATE bars SET available_at_us = available_at_us - 1")
    with pytest.raises(CorruptRecordError, match="columns disagree"):
        repo.get("synthetic-feed", "bar-1", 1)


def test_row_with_unsupported_format_is_reported(seeded: Database, db_path: Path) -> None:
    repo = MarketUpdateRepository(seeded)
    repo.insert(make_update())
    tamper(db_path, "market_updates", "UPDATE market_updates SET format_version = 2")
    with pytest.raises(CorruptRecordError):
        repo.get("synthetic-feed", "upd-1")


def test_row_whose_payload_is_a_different_valid_record_is_reported(
    seeded: Database, db_path: Path
) -> None:
    repo = StrategyRepository(seeded)
    repo.insert(make_strategy(version_id="v9"))
    tamper(
        db_path,
        "strategy_versions",
        "UPDATE strategy_versions SET payload = ? WHERE version_id = 'v9'",
        (encode(make_strategy(version_id="v8")),),
    )
    with pytest.raises(CorruptRecordError):
        repo.get("synthetic-strategy", "v9")
