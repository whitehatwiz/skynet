import sqlite3
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from contract_factories import make_instrument, make_signal, make_strategy
from skynet.contracts import ContractValidationError, RiskStatus, SignalClassification
from skynet.storage import (
    ConflictError,
    ConsistencyError,
    CorruptRecordError,
    Database,
    InsertStatus,
    InstrumentRepository,
    MissingReferenceError,
    OutcomeRepository,
    OutcomeStatus,
    ResearchOutcome,
    SignalRepository,
    StrategyRepository,
)
from storage_support import raw_connection, seed_reference_data, table_count

MIN = timedelta(minutes=1)
GENERATED = make_signal().generated_at


def make_outcome(**overrides: Any) -> ResearchOutcome:
    fields: dict[str, Any] = {
        "outcome_id": "out-1",
        "signal_id": "sig-1",
        "evaluated_at": GENERATED + 10 * MIN,
        "status": OutcomeStatus.INCONCLUSIVE,
    }
    fields.update(overrides)
    return ResearchOutcome(**fields)


@pytest.fixture
def ledger_db(db: Database) -> Database:
    seed_reference_data(db)
    SignalRepository(db).insert(make_signal())
    return db


# ------------------------------------------------------------------------ outcome record


def test_outcome_contract_validation() -> None:
    ok = make_outcome(notes="n", evidence_ref="ev")
    assert ok.identity_key == ("out-1",)
    with pytest.raises(ContractValidationError, match="ResearchOutcome.evaluated_at"):
        make_outcome(evaluated_at=GENERATED.replace(tzinfo=None))
    with pytest.raises(ContractValidationError, match="status"):
        make_outcome(status="SUPPORTED")
    with pytest.raises(ContractValidationError, match="notes"):
        make_outcome(notes="   ")
    with pytest.raises(ContractValidationError, match="evidence_ref"):
        make_outcome(evidence_ref="has space")
    with pytest.raises(ContractValidationError, match="outcome_id"):
        make_outcome(outcome_id="")
    with pytest.raises(AttributeError):
        ok.status = OutcomeStatus.SUPPORTED  # type: ignore[misc]


def test_outcome_statuses_are_descriptive_only() -> None:
    names = {s.name for s in OutcomeStatus}
    assert names == {
        "SUPPORTED",
        "NOT_SUPPORTED",
        "INCONCLUSIVE",
        "INVALIDATED",
        "EXPIRED",
        "DATA_UNAVAILABLE",
    }
    fields = set(ResearchOutcome.__dataclass_fields__)
    assert fields == {"outcome_id", "signal_id", "evaluated_at", "status", "notes", "evidence_ref"}


# ---------------------------------------------------------------------------- signals


def test_signal_round_trip_idempotence_and_conflict(db: Database) -> None:
    seed_reference_data(db)
    repo = SignalRepository(db)
    signal = make_signal(
        classification=SignalClassification.BUY_CANDIDATE,
        invalidation_condition="breaks support",
        probability=Decimal("0.60"),
        calibration_ref="cal-1",
        risk_status=RiskStatus.REJECTED,
        risk_reason="size",
        evidence_refs=("e1", "e2"),
    )
    assert repo.insert(signal) is InsertStatus.INSERTED
    assert repo.insert(signal) is InsertStatus.UNCHANGED
    assert repo.get("sig-1") == signal
    with pytest.raises(ConflictError):
        repo.insert(make_signal(rationale="rewritten history"))
    with pytest.raises(ConflictError):
        repo.insert(
            make_signal(
                probability=Decimal("0.6"),
                calibration_ref="cal-1",
                classification=SignalClassification.BUY_CANDIDATE,
                invalidation_condition="breaks support",
                risk_status=RiskStatus.REJECTED,
                risk_reason="size",
                evidence_refs=("e1", "e2"),
            )
        )  # equal value, different precision
    assert repo.get("sig-1") == signal
    assert repo.get("nope") is None


def test_signal_requires_instrument_and_strategy_version(db: Database, db_path: Path) -> None:
    repo = SignalRepository(db)
    with pytest.raises(MissingReferenceError, match="instrument"):
        repo.insert(make_signal())
    InstrumentRepository(db).insert(make_instrument())
    with pytest.raises(MissingReferenceError, match="strategy version"):
        repo.insert(make_signal())
    StrategyRepository(db).insert(make_strategy(version_id="v1"))
    with pytest.raises(MissingReferenceError, match="strategy version"):
        repo.insert(make_signal(strategy_version_id="v2"))
    assert table_count(db_path, "signals") == 0
    assert repo.insert(make_signal()) is InsertStatus.INSERTED


def test_signals_generated_by_cutoff_exclude_the_future(db: Database) -> None:
    seed_reference_data(db)
    repo = SignalRepository(db)
    for i in range(5):
        at = GENERATED + i * MIN
        repo.insert(
            make_signal(
                signal_id=f"s{i}", generated_at=at, data_cutoff_at=at, expires_at=at + 30 * MIN
            )
        )
    got = repo.list_generated_by(GENERATED + 2 * MIN).items
    assert [s.signal_id for s in got] == ["s0", "s1", "s2"]
    assert repo.list_generated_by(GENERATED - MIN).items == ()
    just_before = GENERATED + 2 * MIN - timedelta(microseconds=1)
    assert [s.signal_id for s in repo.list_generated_by(just_before).items] == ["s0", "s1"]


def test_signal_expiry_is_not_a_visibility_rule(db: Database) -> None:
    seed_reference_data(db)
    repo = SignalRepository(db)
    repo.insert(make_signal())
    late = GENERATED + timedelta(days=30)
    (signal,) = repo.list_generated_by(late).items
    assert signal.is_expired_at(late)  # still stored and returned; the caller decides


def test_signal_filters_ordering_and_pagination(db: Database) -> None:
    seed_reference_data(db)
    InstrumentRepository(db).insert(make_instrument(instrument_id="inst-2", trading_symbol="B"))
    StrategyRepository(db).insert(make_strategy(version_id="v2"))
    StrategyRepository(db).insert(make_strategy(strategy_id="other", version_id="v1"))
    repo = SignalRepository(db)
    spec = [
        ("c", "inst-0001", "synthetic-strategy", "v1", 0),
        ("a", "inst-0001", "synthetic-strategy", "v2", 0),  # same instant: ordered by id
        ("b", "inst-2", "other", "v1", 0),
        ("d", "inst-2", "synthetic-strategy", "v1", 5),
    ]
    for signal_id, instrument, strategy, version, offset in spec:
        at = GENERATED + offset * MIN
        repo.insert(
            make_signal(
                signal_id=signal_id,
                instrument_id=instrument,
                strategy_id=strategy,
                strategy_version_id=version,
                generated_at=at,
                data_cutoff_at=at,
                expires_at=at + 30 * MIN,
            )
        )
    end = GENERATED + 60 * MIN
    assert [s.signal_id for s in repo.list_generated_by(end).items] == ["a", "b", "c", "d"]
    assert [s.signal_id for s in repo.list_generated_by(end, instrument_id="inst-2").items] == [
        "b",
        "d",
    ]
    assert [
        s.signal_id
        for s in repo.list_generated_by(
            end, strategy_id="synthetic-strategy", strategy_version_id="v1"
        ).items
    ] == ["c", "d"]
    with pytest.raises(ValueError, match="strategy_id"):
        repo.list_generated_by(end, strategy_version_id="v1")
    page = repo.list_generated_by(end, limit=3)
    assert [s.signal_id for s in page.items] == ["a", "b", "c"] and page.next_cursor
    assert [
        s.signal_id for s in repo.list_generated_by(end, limit=3, cursor=page.next_cursor).items
    ] == ["d"]


# ---------------------------------------------------------------------------- outcomes


def test_outcome_insert_idempotence_and_conflict(ledger_db: Database) -> None:
    repo = OutcomeRepository(ledger_db)
    outcome = make_outcome(notes="looked fine", evidence_ref="ev-1")
    assert repo.insert(outcome) is InsertStatus.INSERTED
    assert repo.insert(make_outcome(notes="looked fine", evidence_ref="ev-1")) is (
        InsertStatus.UNCHANGED
    )
    for change in (
        {"notes": "edited"},
        {"status": OutcomeStatus.SUPPORTED},
        {"evaluated_at": GENERATED + 11 * MIN},
        {"evidence_ref": None},
    ):
        fields = {"notes": "looked fine", "evidence_ref": "ev-1", **change}
        with pytest.raises(ConflictError):
            repo.insert(make_outcome(**fields))
    assert repo.get("out-1") == outcome


def test_outcome_requires_a_stored_signal(ledger_db: Database, db_path: Path) -> None:
    with pytest.raises(MissingReferenceError, match="sig-404"):
        OutcomeRepository(ledger_db).insert(make_outcome(signal_id="sig-404"))
    assert table_count(db_path, "signal_outcomes") == 0


def test_outcome_evaluation_time_must_not_precede_signal_generation(
    ledger_db: Database, db_path: Path
) -> None:
    repo = OutcomeRepository(ledger_db)
    with pytest.raises(ConsistencyError, match="before signal"):
        repo.insert(make_outcome(evaluated_at=GENERATED - timedelta(microseconds=1)))
    assert table_count(db_path, "signal_outcomes") == 0
    # equal to generation time is consistent
    assert repo.insert(make_outcome(evaluated_at=GENERATED)) is InsertStatus.INSERTED


def test_multiple_evaluations_and_corrections_are_separate_records(
    ledger_db: Database, db_path: Path
) -> None:
    repo = OutcomeRepository(ledger_db)
    first = make_outcome(outcome_id="o-b", evaluated_at=GENERATED + 5 * MIN)
    correction = make_outcome(
        outcome_id="o-a",
        evaluated_at=GENERATED + 5 * MIN,
        status=OutcomeStatus.NOT_SUPPORTED,
        notes="supersedes o-b after data fix",
    )
    later = make_outcome(
        outcome_id="o-c", evaluated_at=GENERATED + 50 * MIN, status=OutcomeStatus.EXPIRED
    )
    for outcome in (later, first, correction):
        repo.insert(outcome)
    assert table_count(db_path, "signal_outcomes") == 3
    assert repo.get("o-b") == first  # the original is untouched by its correction
    listed = repo.list_for_signal("sig-1").items
    assert listed == (correction, first, later)  # (evaluated_at, outcome_id) order
    assert repo.list_for_signal("sig-1", cutoff=GENERATED + 5 * MIN).items == (correction, first)
    assert repo.list_for_signal("sig-1", cutoff=GENERATED).items == ()
    assert repo.list_for_signal("other").items == ()
    page = repo.list_for_signal("sig-1", limit=2)
    assert repo.list_for_signal("sig-1", limit=2, cursor=page.next_cursor).items == (later,)


def test_outcome_read_detects_tampered_row(ledger_db: Database, db_path: Path) -> None:
    repo = OutcomeRepository(ledger_db)
    repo.insert(make_outcome())
    with raw_connection(db_path) as raw:
        raw.execute("DROP TRIGGER signal_outcomes_no_update")
        raw.execute("UPDATE signal_outcomes SET status = 'SUPPORTED'")
    with pytest.raises(CorruptRecordError):
        repo.get("out-1")


# ---------------------------------------------------------------------- immutability


@pytest.mark.parametrize(
    ("table", "update_sql", "key_sql"),
    [
        ("signals", "UPDATE signals SET classification = 'AVOID'", "signal_id = 'sig-1'"),
        (
            "signal_outcomes",
            "UPDATE signal_outcomes SET status = 'SUPPORTED'",
            "outcome_id = 'out-1'",
        ),
        (
            "strategy_versions",
            "UPDATE strategy_versions SET validation_status = 'PAPER_VALIDATED'",
            "version_id = 'v1'",
        ),
        (
            "instrument_records",
            "UPDATE instrument_records SET trading_symbol = 'X'",
            "instrument_id = 'inst-0001'",
        ),
        ("listings", "UPDATE listings SET exchange = 'BSE'", "instrument_id = 'inst-0001'"),
    ],
)
def test_database_rejects_update_and_delete_of_stored_records(
    ledger_db: Database, db_path: Path, table: str, update_sql: str, key_sql: str
) -> None:
    OutcomeRepository(ledger_db).insert(make_outcome())
    before = table_count(db_path, table)
    with raw_connection(db_path) as raw:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            raw.execute(f"{update_sql} WHERE {key_sql}")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            raw.execute(f"DELETE FROM {table} WHERE {key_sql}")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            raw.execute(f"DELETE FROM {table}")
    assert table_count(db_path, table) == before


@pytest.mark.parametrize("verb", ["INSERT OR REPLACE", "INSERT OR IGNORE"])
def test_insert_or_replace_cannot_overwrite_a_signal(
    ledger_db: Database, db_path: Path, verb: str
) -> None:
    repo = SignalRepository(ledger_db)
    original = repo.get("sig-1")
    with (
        raw_connection(db_path) as raw,
        pytest.raises(sqlite3.IntegrityError, match="already exists"),
    ):
        raw.execute(
            f"{verb} INTO signals (signal_id, instrument_id, strategy_id, strategy_version_id, "
            "classification, generated_at_us, data_cutoff_at_us, expires_at_us, format_version, "
            "payload) VALUES ('sig-1', 'inst-0001', 'synthetic-strategy', 'v1', 'AVOID', "
            "0, 0, 1, 1, '{}')"
        )
    assert repo.get("sig-1") == original


def test_recursive_triggers_pragma_does_not_matter_for_replace(
    ledger_db: Database, db_path: Path
) -> None:
    with raw_connection(db_path) as raw:
        raw.execute("PRAGMA recursive_triggers = OFF")
        with pytest.raises(sqlite3.IntegrityError):
            raw.execute(
                "INSERT OR REPLACE INTO listings (instrument_id, exchange) "
                "VALUES ('inst-0001', 'BSE')"
            )


def test_repositories_expose_no_mutating_or_arbitrary_sql_interface() -> None:
    forbidden = (
        "update",
        "delete",
        "remove",
        "replace",
        "upsert",
        "execute",
        "query",
        "sql",
        "raw",
    )
    for cls in (SignalRepository, OutcomeRepository, StrategyRepository, InstrumentRepository):
        public = [n for n in dir(cls) if not n.startswith("_")]
        assert not [n for n in public if any(word in n.lower() for word in forbidden)], (
            cls,
            public,
        )
        assert {"insert", "get"} <= set(public)


def test_append_only_controls_do_not_stop_a_schema_administrator(
    ledger_db: Database, db_path: Path
) -> None:
    """Documented limitation: someone who can alter the schema can remove the guard."""
    with raw_connection(db_path) as raw:
        raw.execute("DROP TRIGGER signals_no_update")
        raw.execute("UPDATE signals SET classification = 'AVOID'")  # now succeeds
    with pytest.raises(CorruptRecordError):  # ...but the damage is detectable on read
        SignalRepository(ledger_db).get("sig-1")
