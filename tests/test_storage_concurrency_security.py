"""Concurrent writers, crash recovery and hostile-input handling."""

import subprocess
import sys
import threading
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from contract_factories import (
    T0,
    make_bar,
    make_coverage,
    make_instrument,
    make_signal,
    make_strategy,
    make_update,
)
from skynet.contracts import StrategyParameters
from skynet.storage import (
    BarRepository,
    ConflictError,
    ConsistencyError,
    CoverageRepository,
    Database,
    InsertStatus,
    InstrumentRepository,
    MarketUpdateRepository,
    OutcomeRepository,
    OutcomeStatus,
    ResearchOutcome,
    SignalRepository,
    StrategyRepository,
)
from storage_support import seed_reference_data, table_count

MIN = timedelta(minutes=1)
WORKERS = 8


def run_concurrently(db_path: Path, work: Any, count: int = WORKERS) -> list[Any]:
    """Run ``work(index, database)`` in ``count`` threads, each with its own connection."""
    barrier = threading.Barrier(count)
    results: list[Any] = [None] * count

    def target(index: int) -> None:
        with Database.open(db_path) as database:
            barrier.wait()
            try:
                results[index] = work(index, database)
            except BaseException as exc:  # noqa: BLE001 - returned to the test for inspection
                results[index] = exc

    threads = [threading.Thread(target=target, args=(i,)) for i in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


# ------------------------------------------------------------------- concurrent writers


def test_concurrent_conflicting_bar_writes_admit_exactly_one(db: Database, db_path: Path) -> None:
    seed_reference_data(db)

    def work(index: int, database: Database) -> Any:
        close = Decimal("100.00") + Decimal(index) / 100
        return BarRepository(database).insert(make_bar(close=close, high=Decimal("200")))

    results = run_concurrently(db_path, work)
    winners = [r for r in results if r is InsertStatus.INSERTED]
    losers = [r for r in results if isinstance(r, ConflictError)]
    assert len(winners) == 1 and len(losers) == WORKERS - 1, results
    assert table_count(db_path, "bars") == 1
    stored = BarRepository(db).get("synthetic-feed", "bar-1", 1)
    assert (
        stored is not None
        and stored.close
        == Decimal("100.00")
        + Decimal([i for i, r in enumerate(results) if r is InsertStatus.INSERTED][0]) / 100
    )


def test_concurrent_identical_writes_are_idempotent(db: Database, db_path: Path) -> None:
    seed_reference_data(db)

    def work(index: int, database: Database) -> Any:
        return SignalRepository(database).insert(make_signal())

    results = run_concurrently(db_path, work)
    assert sorted(map(str, results)) == sorted(
        [InsertStatus.INSERTED.value] + [InsertStatus.UNCHANGED.value] * (WORKERS - 1)
    ), results
    assert table_count(db_path, "signals") == 1


def test_concurrent_overlapping_listings_cannot_both_be_stored(db: Database, db_path: Path) -> None:
    def work(index: int, database: Database) -> Any:
        start = T0 + index * MIN  # all open-ended, so every pair overlaps
        return InstrumentRepository(database).insert(make_instrument(listing_valid_from=start))

    results = run_concurrently(db_path, work)
    assert sum(r is InsertStatus.INSERTED for r in results) == 1, results
    assert all(isinstance(r, ConsistencyError) for r in results if r is not InsertStatus.INSERTED)
    assert table_count(db_path, "instrument_records") == 1


def test_concurrent_symbol_claims_by_different_instruments(db: Database, db_path: Path) -> None:
    def work(index: int, database: Database) -> Any:
        return InstrumentRepository(database).insert(
            make_instrument(instrument_id=f"inst-{index}", isin=None)  # same symbol, same time
        )

    results = run_concurrently(db_path, work)
    assert sum(r is InsertStatus.INSERTED for r in results) == 1, results
    assert table_count(db_path, "listings") == 1  # losers' listing rows rolled back


def test_concurrent_strategy_definition_conflicts(db: Database, db_path: Path) -> None:
    def work(index: int, database: Database) -> Any:
        params = StrategyParameters.from_mapping({"window": index})
        return StrategyRepository(database).insert(make_strategy(parameters=params))

    results = run_concurrently(db_path, work)
    assert sum(r is InsertStatus.INSERTED for r in results) == 1, results
    assert all(isinstance(r, ConflictError) for r in results if r is not InsertStatus.INSERTED)


def test_concurrent_writers_to_different_records_all_succeed(db: Database, db_path: Path) -> None:
    seed_reference_data(db)

    def work(index: int, database: Database) -> Any:
        return MarketUpdateRepository(database).insert(make_update(update_id=f"u{index}"))

    assert all(r is InsertStatus.INSERTED for r in run_concurrently(db_path, work))
    assert table_count(db_path, "market_updates") == WORKERS


# ---------------------------------------------------------------------- crash recovery


def test_killed_writer_leaves_committed_data_intact(db: Database, db_path: Path) -> None:
    seed_reference_data(db)
    MarketUpdateRepository(db).insert(make_update(update_id="committed"))
    db.close()
    script = (
        "import os, sys\n"
        "from datetime import UTC, datetime\n"
        "from skynet.storage import Database\n"
        "db = Database.open(sys.argv[1])\n"
        "db._execute('BEGIN IMMEDIATE')\n"
        "db._execute(\"INSERT INTO listings (instrument_id, exchange) VALUES ('crash', 'NSE')\")\n"
        "os._exit(0)\n"  # no commit, no close: abrupt process death mid-transaction
    )
    completed = subprocess.run(
        [sys.executable, "-I", "-c", script, str(db_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    with Database.open(db_path) as reopened:
        assert MarketUpdateRepository(reopened).get("synthetic-feed", "committed") is not None
        assert reopened._execute("SELECT count(*) FROM listings").fetchone()[0] == 1
        assert reopened._execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert InstrumentRepository(reopened).insert(
            make_instrument(instrument_id="after", trading_symbol="AFTER")
        ) is (InsertStatus.INSERTED)


def test_restart_recovery_across_every_family(db_path: Path) -> None:
    with Database.initialize(db_path) as db:
        seed_reference_data(db)
        MarketUpdateRepository(db).insert(make_update())
        BarRepository(db).insert(make_bar())
        CoverageRepository(db).insert(make_coverage())
        SignalRepository(db).insert(make_signal())
        outcome = ResearchOutcome(
            outcome_id="o1",
            signal_id="sig-1",
            evaluated_at=make_signal().generated_at + MIN,
            status=OutcomeStatus.SUPPORTED,
            notes="n",
            evidence_ref="e",
        )
        OutcomeRepository(db).insert(outcome)
    with Database.open(db_path) as db:
        assert InstrumentRepository(db).get_listing_at("inst-0001", T0) == make_instrument()
        assert StrategyRepository(db).get("synthetic-strategy", "v1") == make_strategy()
        assert MarketUpdateRepository(db).get("synthetic-feed", "upd-1") == make_update()
        assert BarRepository(db).get("synthetic-feed", "bar-1", 1) == make_bar()
        assert CoverageRepository(db).list_assessed_by("inst-0001", T0 + MIN).items == (
            make_coverage(),
        )
        assert SignalRepository(db).get("sig-1") == make_signal()
        assert OutcomeRepository(db).get("o1") == outcome


# ------------------------------------------------------------------------ hostile input

HOSTILE = [
    "x';DROP-TABLE-bars;--",
    "x');DELETE-FROM-signals;--",
    "'OR'1'='1",
    '"quoted"',
    "a%b_c*d",
    "semi;colon",
    "back\\slash",
    "unicode-ʼ-’-‘",
    "x'--",
]


@pytest.mark.parametrize("hostile", HOSTILE)
def test_sql_metacharacters_in_identifiers_are_inert(
    db: Database, db_path: Path, hostile: str
) -> None:
    InstrumentRepository(db).insert(make_instrument(instrument_id=hostile, trading_symbol=hostile))
    StrategyRepository(db).insert(make_strategy(strategy_id=hostile, version_id=hostile))
    MarketUpdateRepository(db).insert(
        make_update(update_id=hostile, source_id=hostile, instrument_id=hostile)
    )
    BarRepository(db).insert(make_bar(bar_id=hostile, source_id=hostile, instrument_id=hostile))
    CoverageRepository(db).insert(make_coverage(instrument_id=hostile, source_id=hostile))
    SignalRepository(db).insert(
        make_signal(
            signal_id=hostile,
            instrument_id=hostile,
            strategy_id=hostile,
            strategy_version_id=hostile,
            rationale=f"note '; DROP TABLE signals; -- {hostile}",
        )
    )
    OutcomeRepository(db).insert(
        ResearchOutcome(
            outcome_id=hostile,
            signal_id=hostile,
            evaluated_at=make_signal().generated_at,
            status=OutcomeStatus.INCONCLUSIVE,
            notes=f"'; DELETE FROM signals; -- {hostile}",
            evidence_ref=hostile,
        )
    )
    # exact round trip, and no other row is matched by the hostile text
    assert InstrumentRepository(db).get_listing_at(hostile, T0) == make_instrument(
        instrument_id=hostile, trading_symbol=hostile
    )
    assert SignalRepository(db).get(hostile) is not None
    assert SignalRepository(db).get("x") is None
    assert (
        SignalRepository(db)
        .list_generated_by(make_signal().generated_at, instrument_id=hostile, strategy_id=hostile)
        .items[0]
        .signal_id
        == hostile
    )
    assert MarketUpdateRepository(db).list_received_by(hostile, T0 + MIN, source_id=hostile).items
    assert OutcomeRepository(db).list_for_signal(hostile).items
    assert BarRepository(db).list_available_by(hostile, T0 + 2 * MIN, source_id=hostile).items
    assert CoverageRepository(db).latest_assessed_by(hostile, hostile, T0 + MIN) is not None
    for table in ("bars", "signals", "signal_outcomes", "instrument_records", "market_updates"):
        assert table_count(db_path, table) == 1


def test_hostile_text_cannot_widen_a_lookup(db: Database) -> None:
    seed_reference_data(db)
    MarketUpdateRepository(db).insert(make_update())
    repo = MarketUpdateRepository(db)
    assert repo.list_received_by("'OR'1'='1", T0 + MIN).items == ()
    assert repo.list_received_by("inst-0001", T0 + MIN, source_id="'OR'1'='1").items == ()
    assert repo.get("synthetic-feed'OR'1'='1", "upd-1") is None
    assert repo.list_received_by(
        "inst-0001", T0 + MIN, cursor=(0, "';DROP-TABLE-market_updates;--", "x")
    ).items
    assert table_count(Path(db.path), "market_updates") == 1


def test_identifiers_with_whitespace_or_control_characters_never_reach_sql(db: Database) -> None:
    from skynet.contracts import ContractValidationError

    for bad in ("a b", "a\nb", "a\x00b", "", " "):
        with pytest.raises(ContractValidationError):
            SignalRepository(db).get(bad)
        with pytest.raises(ContractValidationError):
            MarketUpdateRepository(db).list_received_by(bad, T0)


def test_no_public_arbitrary_sql_entry_point_on_repositories(db: Database) -> None:
    for repo in (
        InstrumentRepository(db),
        MarketUpdateRepository(db),
        BarRepository(db),
        CoverageRepository(db),
        StrategyRepository(db),
        SignalRepository(db),
        OutcomeRepository(db),
    ):
        names = [n for n in dir(repo) if not n.startswith("_")]
        assert not any(
            n
            in (
                "execute",
                "executemany",
                "executescript",
                "query",
                "sql",
                "raw",
                "connection",
                "cursor",
            )
            for n in names
        ), names


def test_storage_package_has_no_dynamic_code_or_network_paths() -> None:
    root = Path(__file__).resolve().parents[1] / "src" / "skynet" / "storage"
    text = " ".join(p.read_text(encoding="utf-8") for p in sorted(root.glob("*.py")))
    for forbidden in (
        "pickle",
        "marshal",
        "eval(",
        "exec(",
        ".executescript(",
        "import socket",
        "import urllib",
        "import requests",
        "import http",
        "os.environ",
        "getpass",
    ):
        assert forbidden not in text, forbidden
    for name in ("repositories.py", "ledger.py", "database.py", "codec.py"):
        source = (root / name).read_text(encoding="utf-8")
        for forbidden in ("OR REPLACE", "OR IGNORE", "REPLACE INTO", "ON CONFLICT"):
            assert forbidden not in source, (name, forbidden)
