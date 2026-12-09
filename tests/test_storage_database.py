import sqlite3
import threading
from pathlib import Path
from typing import Any

import pytest

from contract_factories import T0, make_bar, make_instrument
from skynet.storage import (
    LATEST_VERSION,
    MIGRATIONS,
    BarRepository,
    Database,
    DatabaseBusyError,
    DatabaseClosedError,
    DatabaseNotFoundError,
    InstrumentRepository,
    Migration,
    MigrationError,
    SchemaVersionError,
    StorageError,
)
from skynet.storage.migrations import APPLICATION_ID, verify_schema
from storage_support import raw_connection, seed_reference_data, table_count

V2_OK = Migration(2, "add scratch table", ("CREATE TABLE scratch (a INTEGER) STRICT",))
V2_BAD = Migration(
    2,
    "failing migration",
    (
        "CREATE TABLE half_done (a INTEGER) STRICT",
        "INSERT INTO table_that_does_not_exist VALUES (1)",
    ),
)

# ----------------------------------------------------------------- initialization


def test_fresh_initialization_creates_schema(db_path: Path) -> None:
    assert not db_path.exists()
    with Database.initialize(db_path) as db:
        assert db.schema_version == LATEST_VERSION == 1
        assert db.path == str(db_path.resolve())
        tables = {r[0] for r in db._execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {
        "listings",
        "instrument_records",
        "market_updates",
        "bars",
        "coverage_observations",
        "strategy_versions",
        "signals",
        "signal_outcomes",
        "schema_migrations",
    } <= tables
    with raw_connection(db_path) as raw:
        assert raw.execute("PRAGMA application_id").fetchone()[0] == APPLICATION_ID
        rows = raw.execute("SELECT version, name, checksum FROM schema_migrations").fetchall()
    assert rows == [(1, MIGRATIONS[0].name, MIGRATIONS[0].checksum)]


def test_repeated_initialization_is_idempotent_and_keeps_data(db_path: Path) -> None:
    with Database.initialize(db_path) as db:
        seed_reference_data(db)
    for _ in range(3):
        with Database.initialize(db_path) as db:
            assert db.schema_version == 1
    assert table_count(db_path, "schema_migrations") == 1
    assert table_count(db_path, "instrument_records") == 1


def test_initialize_accepts_empty_existing_file(db_path: Path) -> None:
    db_path.write_bytes(b"")
    with Database.initialize(db_path) as db:
        assert db.schema_version == 1


def test_open_requires_existing_file_and_never_creates(db_path: Path) -> None:
    with pytest.raises(DatabaseNotFoundError):
        Database.open(db_path)
    assert not db_path.exists()


def test_open_existing_database(db_path: Path) -> None:
    Database.initialize(db_path).close()
    with Database.open(db_path) as db:
        assert db.schema_version == 1


def test_missing_parent_directory_and_directory_path_are_rejected(tmp_path: Path) -> None:
    with pytest.raises(StorageError):
        Database.initialize(tmp_path / "missing" / "x.db")
    assert not (tmp_path / "missing").exists()
    with pytest.raises(StorageError):
        Database.initialize(tmp_path)


def test_path_with_spaces_and_unusual_characters(tmp_path: Path) -> None:
    folder = tmp_path / "dir with spaces #1 & more"
    folder.mkdir()
    with Database.initialize(folder / "my db%20.sqlite") as db:
        assert db.schema_version == 1
    assert (folder / "my db%20.sqlite").is_file()


@pytest.mark.parametrize("value", ["", None, 5])
def test_invalid_path_rejected(value: object) -> None:
    with pytest.raises((ValueError, TypeError, StorageError)):
        Database.initialize(value)  # type: ignore[arg-type]


@pytest.mark.parametrize("value", [-1, 60_001, True, 1.5, "5"])
def test_busy_timeout_is_bounded(db_path: Path, value: object) -> None:
    with pytest.raises(ValueError):
        Database.initialize(db_path, busy_timeout_ms=value)  # type: ignore[arg-type]
    assert not db_path.exists()


def test_in_memory_database_works_but_cannot_be_reopened() -> None:
    with Database.initialize(":memory:") as db:
        assert db.journal_mode == "memory"
        InstrumentRepository(db).insert(make_instrument())
    with pytest.raises(DatabaseNotFoundError):
        Database.open(":memory:")


# -------------------------------------------------------------- journaling and pragmas


def test_wal_requested_for_file_database_and_actual_mode_reported(db_path: Path) -> None:
    with Database.initialize(db_path) as db:
        with raw_connection(db_path) as raw:
            actual = str(raw.execute("PRAGMA journal_mode").fetchone()[0]).lower()
        assert db.journal_mode == actual
        assert db.journal_mode == "wal"  # local temp directories support WAL


def test_wal_can_be_declined(db_path: Path) -> None:
    with Database.initialize(db_path, wal=False) as db:
        assert db.journal_mode == "delete"


def test_connection_settings(db: Database) -> None:
    assert db._execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert db._execute("PRAGMA busy_timeout").fetchone()[0] == db.busy_timeout_ms == 5000
    assert db._execute("PRAGMA synchronous").fetchone()[0] == 2  # FULL


def test_foreign_keys_enforced_on_every_connection(db_path: Path) -> None:
    with Database.initialize(db_path) as first:
        pass
    for _ in range(2):  # second handle must be configured independently
        with Database.open(db_path) as db:
            assert db._execute("PRAGMA foreign_keys").fetchone()[0] == 1
            with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
                db._execute(
                    "INSERT INTO market_updates (source_id, update_id, instrument_id, "
                    "received_at_us, event_timestamp_us, format_version, payload) "
                    "VALUES ('s', 'u', 'no-such-instrument', 0, NULL, 1, '{}')"
                )
    assert first.closed


def test_foreign_key_enforced_for_other_connections_with_pragma(
    db: Database, db_path: Path
) -> None:
    with raw_connection(db_path) as raw, pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        raw.execute(
            "INSERT INTO signal_outcomes (outcome_id, signal_id, evaluated_at_us, status, "
            "format_version, payload) VALUES ('o', 'missing', 0, 'EXPIRED', 1, '{}')"
        )


# --------------------------------------------------------------------- schema versions


def test_newer_schema_version_is_rejected_and_left_untouched(db_path: Path) -> None:
    Database.initialize(db_path).close()
    with raw_connection(db_path) as raw:
        raw.execute("PRAGMA user_version = 99")
    for opener in (Database.open, Database.initialize):
        with pytest.raises(SchemaVersionError, match="newer"):
            opener(db_path)
    with raw_connection(db_path) as raw:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == 99
    assert table_count(db_path, "schema_migrations") == 1


def test_older_schema_requires_explicit_initialize_to_migrate(db_path: Path) -> None:
    Database.initialize(db_path, migrations=(MIGRATIONS[0],)).close()
    two = (MIGRATIONS[0], V2_OK)
    with pytest.raises(SchemaVersionError, match="older"):
        Database.open(db_path, migrations=two)
    with raw_connection(db_path) as raw:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == 1  # open did not migrate
    with Database.initialize(db_path, migrations=two) as db:
        assert db.schema_version == 2
    with Database.open(db_path, migrations=two) as db:
        assert db.schema_version == 2


def test_upgrade_preserves_existing_data(db_path: Path) -> None:
    with Database.initialize(db_path, migrations=(MIGRATIONS[0],)) as db:
        seed_reference_data(db)
        BarRepository(db).insert(make_bar())
    with Database.initialize(db_path, migrations=(MIGRATIONS[0], V2_OK)) as db:
        assert BarRepository(db).get("synthetic-feed", "bar-1", 1) == make_bar()


def test_code_older_than_database_rejects_it(db_path: Path) -> None:
    Database.initialize(db_path, migrations=(MIGRATIONS[0], V2_OK)).close()
    with pytest.raises(SchemaVersionError, match="newer"):
        Database.open(db_path)


def test_altered_migration_history_is_rejected(db_path: Path) -> None:
    Database.initialize(db_path).close()
    with raw_connection(db_path) as raw:
        raw.execute("UPDATE schema_migrations SET checksum = 'tampered'")
    with pytest.raises(SchemaVersionError, match="migration history"):
        Database.open(db_path)


def test_foreign_database_is_never_adopted(db_path: Path) -> None:
    with raw_connection(db_path) as raw:
        raw.execute("CREATE TABLE someone_elses (x INTEGER)")
        raw.execute("INSERT INTO someone_elses VALUES (42)")
    for opener in (Database.open, Database.initialize):
        with pytest.raises(SchemaVersionError):
            opener(db_path)
    with raw_connection(db_path) as raw:
        names = [r[0] for r in raw.execute("SELECT name FROM sqlite_master")]
        assert names == ["someone_elses"]
        assert raw.execute("SELECT x FROM someone_elses").fetchone() == (42,)


def test_non_sqlite_file_is_rejected_unchanged(db_path: Path) -> None:
    content = b"this is not a database, it is a precious note " * 20
    db_path.write_bytes(content)
    with pytest.raises(StorageError):
        Database.initialize(db_path)
    assert db_path.read_bytes() == content


@pytest.mark.parametrize("versions", [(2,), (1, 3), (1, 1)])
def test_migration_versions_must_be_contiguous(db_path: Path, versions: tuple[int, ...]) -> None:
    migrations = tuple(Migration(v, f"m{v}", ("SELECT 1",)) for v in versions)
    with pytest.raises(MigrationError):
        Database.initialize(db_path, migrations=migrations)


# ---------------------------------------------------------------- migration failure


def test_failed_first_migration_rolls_back_completely(db_path: Path) -> None:
    broken = Migration(1, "broken", (*MIGRATIONS[0].statements[:6], "INSERT INTO nope VALUES (1)"))
    with pytest.raises(MigrationError, match="rolled back"):
        Database.initialize(db_path, migrations=(broken,))
    with raw_connection(db_path) as raw:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == 0
        assert raw.execute("PRAGMA application_id").fetchone()[0] == 0
        assert raw.execute("SELECT count(*) FROM sqlite_master").fetchone()[0] == 0
    with Database.initialize(db_path) as db:  # the half-attempt left nothing behind
        assert db.schema_version == 1


def test_failed_later_migration_rolls_back_only_itself(db_path: Path) -> None:
    with pytest.raises(MigrationError):
        Database.initialize(db_path, migrations=(MIGRATIONS[0], V2_BAD))
    with raw_connection(db_path) as raw:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == 1
        names = {r[0] for r in raw.execute("SELECT name FROM sqlite_master")}
        assert "half_done" not in names and "bars" in names
        assert raw.execute("SELECT count(*) FROM schema_migrations").fetchone()[0] == 1
    with Database.open(db_path, migrations=(MIGRATIONS[0],)) as db:  # still a valid v1 database
        assert db.schema_version == 1


def test_concurrent_initialization_migrates_once(db_path: Path) -> None:
    barrier = threading.Barrier(4)
    errors: list[BaseException] = []

    def worker() -> None:
        try:
            barrier.wait()
            Database.initialize(db_path).close()
        except BaseException as exc:  # noqa: BLE001 - collected and asserted below
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert table_count(db_path, "schema_migrations") == 1
    with raw_connection(db_path) as raw:
        assert verify_schema(raw) == 1


# --------------------------------------------------------- lifecycle and transactions


def test_close_is_idempotent_and_blocks_use(db_path: Path) -> None:
    db = Database.initialize(db_path)
    repo = InstrumentRepository(db)
    db.close()
    db.close()
    assert db.closed
    with pytest.raises(DatabaseClosedError):
        repo.insert(make_instrument())
    with pytest.raises(DatabaseClosedError):
        repo.get("inst-0001", T0)


def test_context_manager_closes(db_path: Path) -> None:
    with Database.initialize(db_path) as db:
        assert not db.closed
    assert db.closed


def test_close_and_reopen_preserves_records(db_path: Path) -> None:
    with Database.initialize(db_path) as db:
        InstrumentRepository(db).insert(make_instrument())
    with Database.open(db_path) as db:
        assert InstrumentRepository(db).get("inst-0001", T0) == make_instrument()


def test_transaction_commits_on_success_and_rolls_back_on_error(db: Database) -> None:
    repo = InstrumentRepository(db)
    with db.transaction():
        repo.insert(make_instrument(instrument_id="keep", trading_symbol="KEEP"))
    with pytest.raises(RuntimeError), db.transaction():
        repo.insert(make_instrument(instrument_id="drop", trading_symbol="DROP"))
        raise RuntimeError("boom")
    assert repo.get("keep", T0) is not None
    assert repo.get("drop", T0) is None
    assert not db._require().in_transaction


def test_nested_transaction_rolls_back_only_the_inner_block(db: Database) -> None:
    repo = InstrumentRepository(db)
    with db.transaction():
        repo.insert(make_instrument(instrument_id="outer", trading_symbol="OUT"))
        with pytest.raises(RuntimeError), db.transaction():
            repo.insert(make_instrument(instrument_id="inner", trading_symbol="IN"))
            raise RuntimeError("inner failure")
        repo.insert(make_instrument(instrument_id="after", trading_symbol="AFT"))
    assert repo.get("outer", T0) and repo.get("after", T0)
    assert repo.get("inner", T0) is None


def test_outer_failure_discards_committed_inner_savepoints(db: Database) -> None:
    repo = InstrumentRepository(db)
    with pytest.raises(RuntimeError), db.transaction():
        repo.insert(make_instrument(instrument_id="a", trading_symbol="A"))
        repo.insert(make_instrument(instrument_id="b", trading_symbol="B"))
        raise RuntimeError("late failure")
    assert repo.get("a", T0) is None and repo.get("b", T0) is None


def test_failed_repository_insert_leaves_no_partial_write(db: Database, db_path: Path) -> None:
    repo = InstrumentRepository(db)
    repo.insert(make_instrument())
    with pytest.raises(StorageError):  # new listing row would be written before the symbol clash
        repo.insert(make_instrument(instrument_id="inst-2", trading_symbol="SYNTH"))
    assert table_count(db_path, "listings") == 1
    assert table_count(db_path, "instrument_records") == 1


def test_busy_database_raises_bounded_error(db_path: Path) -> None:
    Database.initialize(db_path).close()
    with raw_connection(db_path) as holder:
        holder.execute("BEGIN IMMEDIATE")
        with Database.open(db_path, busy_timeout_ms=0) as db:
            with pytest.raises(DatabaseBusyError):
                InstrumentRepository(db).insert(make_instrument())
            assert db._depth == 0
        holder.execute("ROLLBACK")
    with Database.open(db_path) as db:
        assert InstrumentRepository(db).insert(make_instrument())


def test_uncommitted_work_is_lost_on_close(db_path: Path) -> None:
    db = Database.initialize(db_path)
    seed_reference_data(db)
    db._execute("BEGIN IMMEDIATE")
    db._execute("INSERT INTO listings (instrument_id, exchange) VALUES ('ghost', 'NSE')")
    db.close()
    with Database.open(db_path) as reopened:
        assert InstrumentRepository(reopened).get("ghost", T0) is None
        assert reopened._execute("SELECT count(*) FROM listings").fetchone()[0] == 1


# ------------------------------------------- rejected databases are left untouched (R1)


def snapshot(path: Path) -> tuple[str, str, list[str]]:
    """(file SHA-256, journal mode, directory listing) of a closed local database."""
    import hashlib

    with raw_connection(path) as raw:
        mode = str(raw.execute("PRAGMA journal_mode").fetchone()[0]).lower()
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return digest, mode, sorted(p.name for p in path.parent.iterdir())


def make_foreign(path: Path) -> None:
    with raw_connection(path) as raw:
        raw.execute("CREATE TABLE someone_elses (x INTEGER)")
        raw.execute("INSERT INTO someone_elses VALUES (42)")


def make_newer(path: Path) -> None:
    Database.initialize(path, wal=False).close()
    with raw_connection(path) as raw:
        raw.execute("PRAGMA user_version = 99")


def make_altered_history(path: Path) -> None:
    Database.initialize(path, wal=False).close()
    with raw_connection(path) as raw:
        raw.execute("UPDATE schema_migrations SET checksum = 'tampered'")


def make_unowned_with_skynet_tables(path: Path) -> None:
    Database.initialize(path, wal=False).close()
    with raw_connection(path) as raw:
        raw.execute("PRAGMA application_id = 12345")


@pytest.mark.parametrize(
    "build",
    [make_foreign, make_newer, make_altered_history, make_unowned_with_skynet_tables],
    ids=["foreign", "newer-schema", "altered-history", "wrong-application-id"],
)
def test_initialize_leaves_rejected_database_byte_identical_in_delete_mode(
    db_path: Path, build: Any
) -> None:
    build(db_path)
    before = snapshot(db_path)
    assert before[1] == "delete"
    with pytest.raises(SchemaVersionError):
        Database.initialize(db_path)  # default arguments: wal=True
    assert snapshot(db_path) == before  # same hash, still DELETE mode, no -wal/-shm files


def test_rejected_foreign_database_keeps_its_contents(db_path: Path) -> None:
    make_foreign(db_path)
    with pytest.raises(SchemaVersionError):
        Database.initialize(db_path)
    with raw_connection(db_path) as raw:
        assert raw.execute("SELECT x FROM someone_elses").fetchall() == [(42,)]
        assert [r[0] for r in raw.execute("SELECT name FROM sqlite_master")] == ["someone_elses"]


def test_non_sqlite_file_is_preserved_byte_for_byte(db_path: Path) -> None:
    import hashlib

    db_path.write_bytes(b"not a database, just notes " * 40)
    before = (
        hashlib.sha256(db_path.read_bytes()).hexdigest(),
        sorted(p.name for p in db_path.parent.iterdir()),
    )
    with pytest.raises(StorageError):
        Database.initialize(db_path)
    after = (
        hashlib.sha256(db_path.read_bytes()).hexdigest(),
        sorted(p.name for p in db_path.parent.iterdir()),
    )
    assert after == before


INVALID_MIGRATION_SETS: list[tuple[Migration, ...]] = [
    (),
    (Migration(2, "starts at two", ("SELECT 1",)),),
    (Migration(1, "a", ("SELECT 1",)), Migration(3, "gap", ("SELECT 1",))),
    (Migration(1, "a", ("SELECT 1",)), Migration(1, "duplicate", ("SELECT 1",))),
    (Migration(1, "no statements", ()),),
    (Migration(1, "blank statement", ("  ",)),),
    (Migration(1, "list statements", ["SELECT 1"]),),  # type: ignore[arg-type]
    ("not a migration",),  # type: ignore[assignment]
]


@pytest.mark.parametrize("migrations", INVALID_MIGRATION_SETS)
def test_invalid_migration_definitions_are_rejected_before_any_file_is_touched(
    db_path: Path, migrations: tuple[Migration, ...]
) -> None:
    with pytest.raises(MigrationError):
        Database.initialize(db_path, migrations=migrations)
    assert not db_path.exists()  # not even an empty file was created
    make_foreign(db_path)
    before = snapshot(db_path)
    with pytest.raises(MigrationError):  # definitions are checked before ownership is
        Database.initialize(db_path, migrations=migrations)
    assert snapshot(db_path) == before


def test_empty_database_still_initializes_and_gets_wal(db_path: Path) -> None:
    db_path.write_bytes(b"")
    with Database.initialize(db_path) as db:
        assert db.schema_version == 1 and db.journal_mode == "wal"
    assert snapshot(db_path)[1] == "wal"


def test_existing_supported_database_in_delete_mode_initializes_and_keeps_data(
    db_path: Path,
) -> None:
    with Database.initialize(db_path, wal=False) as db:
        seed_reference_data(db)
    assert snapshot(db_path)[1] == "delete"
    with Database.initialize(db_path) as db:  # valid Skynet file: WAL may now be enabled
        assert db.journal_mode == "wal" and db.schema_version == 1
        assert InstrumentRepository(db).get("inst-0001", T0) == make_instrument()


def test_supported_older_schema_in_delete_mode_is_still_migrated(db_path: Path) -> None:
    with Database.initialize(db_path, wal=False, migrations=(MIGRATIONS[0],)) as db:
        seed_reference_data(db)
    with Database.initialize(db_path, migrations=(MIGRATIONS[0], V2_OK)) as db:
        assert db.schema_version == 2
        assert InstrumentRepository(db).get("inst-0001", T0) == make_instrument()


def test_wal_is_requested_only_after_validation_succeeds(db_path: Path) -> None:
    broken = Migration(1, "broken", (*MIGRATIONS[0].statements[:6], "INSERT INTO nope VALUES (1)"))
    with pytest.raises(MigrationError):
        Database.initialize(db_path, migrations=(broken,))  # empty file we own: may be WAL
    with Database.initialize(db_path) as db:  # and it still initializes afterwards
        assert db.schema_version == 1


def test_concurrent_first_time_initialization_ends_in_wal_with_one_history_row(
    db_path: Path,
) -> None:
    barrier = threading.Barrier(6)
    errors: list[BaseException] = []

    def worker() -> None:
        try:
            barrier.wait()
            with Database.initialize(db_path) as db:
                assert db.schema_version == 1
        except BaseException as exc:  # noqa: BLE001 - collected and asserted below
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert snapshot(db_path)[1] == "wal"
    assert table_count(db_path, "schema_migrations") == 1


def test_concurrent_initialization_of_a_foreign_database_changes_nothing(db_path: Path) -> None:
    make_foreign(db_path)
    before = snapshot(db_path)
    barrier = threading.Barrier(4)
    outcomes: list[BaseException | None] = []

    def worker() -> None:
        barrier.wait()
        try:
            Database.initialize(db_path).close()
            outcomes.append(None)
        except BaseException as exc:  # noqa: BLE001 - inspected below
            outcomes.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(outcomes) == 4 and all(isinstance(o, SchemaVersionError) for o in outcomes)
    assert snapshot(db_path) == before
