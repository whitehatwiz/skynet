"""Versioned, transactional schema migrations.

Schema version is stored twice and cross-checked: ``PRAGMA user_version`` (cheap to read) and a
``schema_migrations`` table recording each applied migration's version, name and a SHA-256
checksum of its statements. ``PRAGMA application_id`` marks the file as a Skynet database so an
unrelated SQLite file is never adopted.

Each migration runs in its own ``BEGIN IMMEDIATE`` transaction; any failure rolls that migration
back completely. Migrations are lists of single statements (never ``executescript``, which would
commit implicitly). Statement text is composed only from constants in this module.
"""

import hashlib
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass

from skynet.storage.errors import MigrationError, SchemaVersionError

#: ``PRAGMA application_id`` value: ASCII "SKYN".
APPLICATION_ID = 0x534B594E

_INT64_MAX = 9223372036854775807  # stands in for "open-ended" in interval-overlap triggers


@dataclass(frozen=True, slots=True)
class Migration:
    version: int
    name: str
    statements: tuple[str, ...]

    @property
    def checksum(self) -> str:
        digest = hashlib.sha256("\n;\n".join(self.statements).encode("utf-8"))
        return digest.hexdigest()


def _append_only(table: str, key_columns: Sequence[str]) -> tuple[str, ...]:
    """Triggers making ``table`` insert-only, including against ``INSERT OR REPLACE``.

    ``BEFORE INSERT`` fires before conflict resolution, so a replace/ignore of an existing key is
    rejected here regardless of ``recursive_triggers``.
    """
    same_key = " AND ".join(f"t.{c} IS NEW.{c}" for c in key_columns)
    return (
        f"CREATE TRIGGER {table}_no_update BEFORE UPDATE ON {table} "
        f"BEGIN SELECT RAISE(ABORT, 'skynet: {table} is append-only'); END",
        f"CREATE TRIGGER {table}_no_delete BEFORE DELETE ON {table} "
        f"BEGIN SELECT RAISE(ABORT, 'skynet: {table} is append-only'); END",
        f"CREATE TRIGGER {table}_no_replace BEFORE INSERT ON {table} "
        f"WHEN EXISTS (SELECT 1 FROM {table} AS t WHERE {same_key}) "
        f"BEGIN SELECT RAISE(ABORT, 'skynet: {table} record already exists'); END",
    )


def _guard(name: str, table: str, condition: str, message: str) -> str:
    return (
        f"CREATE TRIGGER {name} BEFORE INSERT ON {table} WHEN {condition} "
        f"BEGIN SELECT RAISE(ABORT, 'skynet: {message}'); END"
    )


_OVERLAP = (
    f"r.valid_from_us < COALESCE(NEW.valid_to_us, {_INT64_MAX}) "
    f"AND COALESCE(r.valid_to_us, {_INT64_MAX}) > NEW.valid_from_us"
)

_V1: tuple[str, ...] = (
    """CREATE TABLE schema_migrations (
        version INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        checksum TEXT NOT NULL
    ) STRICT""",
    f"PRAGMA application_id = {APPLICATION_ID}",
    # --- listings and instrument records
    """CREATE TABLE listings (
        instrument_id TEXT NOT NULL PRIMARY KEY,
        exchange TEXT NOT NULL,
        UNIQUE (instrument_id, exchange)
    ) STRICT""",
    """CREATE TABLE instrument_records (
        instrument_id TEXT NOT NULL,
        valid_from_us INTEGER NOT NULL,
        valid_to_us INTEGER,
        exchange TEXT NOT NULL,
        trading_symbol TEXT NOT NULL,
        isin TEXT,
        company_id TEXT,
        format_version INTEGER NOT NULL,
        payload TEXT NOT NULL,
        PRIMARY KEY (instrument_id, valid_from_us),
        FOREIGN KEY (instrument_id, exchange) REFERENCES listings (instrument_id, exchange),
        CHECK (valid_to_us IS NULL OR valid_from_us < valid_to_us)
    ) STRICT""",
    "CREATE INDEX idx_instrument_records_symbol "
    "ON instrument_records (exchange, trading_symbol, valid_from_us)",
    # --- market updates
    """CREATE TABLE market_updates (
        source_id TEXT NOT NULL,
        update_id TEXT NOT NULL,
        instrument_id TEXT NOT NULL REFERENCES listings (instrument_id),
        received_at_us INTEGER NOT NULL,
        event_timestamp_us INTEGER,
        format_version INTEGER NOT NULL,
        payload TEXT NOT NULL,
        PRIMARY KEY (source_id, update_id)
    ) STRICT""",
    "CREATE INDEX idx_market_updates_instrument_received "
    "ON market_updates (instrument_id, received_at_us, source_id, update_id)",
    # --- bars (every revision is its own row)
    """CREATE TABLE bars (
        source_id TEXT NOT NULL,
        bar_id TEXT NOT NULL,
        revision INTEGER NOT NULL,
        instrument_id TEXT NOT NULL REFERENCES listings (instrument_id),
        interval_start_us INTEGER NOT NULL,
        interval_end_us INTEGER NOT NULL,
        available_at_us INTEGER NOT NULL,
        status TEXT NOT NULL,
        format_version INTEGER NOT NULL,
        payload TEXT NOT NULL,
        PRIMARY KEY (source_id, bar_id, revision),
        CHECK (revision >= 1),
        CHECK (interval_start_us < interval_end_us)
    ) STRICT""",
    "CREATE INDEX idx_bars_instrument_interval "
    "ON bars (instrument_id, interval_start_us, source_id, bar_id, revision)",
    # --- coverage observations (history is kept; keyed by assessment instant)
    """CREATE TABLE coverage_observations (
        instrument_id TEXT NOT NULL REFERENCES listings (instrument_id),
        source_id TEXT NOT NULL,
        assessed_at_us INTEGER NOT NULL,
        status TEXT NOT NULL,
        format_version INTEGER NOT NULL,
        payload TEXT NOT NULL,
        PRIMARY KEY (instrument_id, source_id, assessed_at_us)
    ) STRICT""",
    "CREATE INDEX idx_coverage_instrument_assessed "
    "ON coverage_observations (instrument_id, assessed_at_us, source_id)",
    # --- strategy versions
    """CREATE TABLE strategy_versions (
        strategy_id TEXT NOT NULL,
        version_id TEXT NOT NULL,
        definition_fingerprint TEXT NOT NULL,
        validation_status TEXT NOT NULL,
        format_version INTEGER NOT NULL,
        payload TEXT NOT NULL,
        PRIMARY KEY (strategy_id, version_id)
    ) STRICT""",
    # --- decision ledger: signals and outcomes
    """CREATE TABLE signals (
        signal_id TEXT NOT NULL PRIMARY KEY,
        instrument_id TEXT NOT NULL REFERENCES listings (instrument_id),
        strategy_id TEXT NOT NULL,
        strategy_version_id TEXT NOT NULL,
        classification TEXT NOT NULL,
        generated_at_us INTEGER NOT NULL,
        data_cutoff_at_us INTEGER NOT NULL,
        expires_at_us INTEGER NOT NULL,
        format_version INTEGER NOT NULL,
        payload TEXT NOT NULL,
        FOREIGN KEY (strategy_id, strategy_version_id)
            REFERENCES strategy_versions (strategy_id, version_id)
    ) STRICT""",
    "CREATE INDEX idx_signals_generated ON signals (generated_at_us, signal_id)",
    "CREATE INDEX idx_signals_instrument_generated "
    "ON signals (instrument_id, generated_at_us, signal_id)",
    "CREATE INDEX idx_signals_strategy_generated "
    "ON signals (strategy_id, strategy_version_id, generated_at_us, signal_id)",
    """CREATE TABLE signal_outcomes (
        outcome_id TEXT NOT NULL PRIMARY KEY,
        signal_id TEXT NOT NULL REFERENCES signals (signal_id),
        evaluated_at_us INTEGER NOT NULL,
        status TEXT NOT NULL,
        format_version INTEGER NOT NULL,
        payload TEXT NOT NULL
    ) STRICT""",
    "CREATE INDEX idx_outcomes_signal_evaluated "
    "ON signal_outcomes (signal_id, evaluated_at_us, outcome_id)",
    # --- append-only protection (accidental-write guard, not a security boundary)
    *_append_only("listings", ("instrument_id",)),
    *_append_only("instrument_records", ("instrument_id", "valid_from_us")),
    *_append_only("market_updates", ("source_id", "update_id")),
    *_append_only("bars", ("source_id", "bar_id", "revision")),
    *_append_only("coverage_observations", ("instrument_id", "source_id", "assessed_at_us")),
    *_append_only("strategy_versions", ("strategy_id", "version_id")),
    *_append_only("signals", ("signal_id",)),
    *_append_only("signal_outcomes", ("outcome_id",)),
    # --- cross-record rules enforced inside the database as a backstop to the repositories
    _guard(
        "instrument_records_no_overlap",
        "instrument_records",
        f"EXISTS (SELECT 1 FROM instrument_records AS r "
        f"WHERE r.instrument_id = NEW.instrument_id AND {_OVERLAP})",
        "overlapping listing interval for one instrument",
    ),
    _guard(
        "instrument_records_symbol_unique_in_time",
        "instrument_records",
        f"EXISTS (SELECT 1 FROM instrument_records AS r WHERE r.exchange = NEW.exchange "
        f"AND r.trading_symbol = NEW.trading_symbol AND r.instrument_id <> NEW.instrument_id "
        f"AND {_OVERLAP})",
        "trading symbol is held by another instrument during this interval",
    ),
    _guard(
        "instrument_records_isin_consistent",
        "instrument_records",
        "NEW.isin IS NOT NULL AND EXISTS (SELECT 1 FROM instrument_records AS r "
        "WHERE r.instrument_id = NEW.instrument_id AND r.isin IS NOT NULL AND r.isin <> NEW.isin)",
        "conflicting known ISIN for one instrument",
    ),
    _guard(
        "instrument_records_company_consistent",
        "instrument_records",
        "NEW.company_id IS NOT NULL AND EXISTS (SELECT 1 FROM instrument_records AS r "
        "WHERE r.instrument_id = NEW.instrument_id AND r.company_id IS NOT NULL "
        "AND r.company_id <> NEW.company_id)",
        "conflicting known company_id for one instrument",
    ),
    _guard(
        "bars_revision_same_interval",
        "bars",
        "EXISTS (SELECT 1 FROM bars AS r WHERE r.source_id = NEW.source_id "
        "AND r.bar_id = NEW.bar_id AND (r.instrument_id <> NEW.instrument_id "
        "OR r.interval_start_us <> NEW.interval_start_us "
        "OR r.interval_end_us <> NEW.interval_end_us))",
        "bar revisions must describe the same instrument and interval",
    ),
    _guard(
        "signal_outcomes_not_before_signal",
        "signal_outcomes",
        "NEW.evaluated_at_us < (SELECT s.generated_at_us FROM signals AS s "
        "WHERE s.signal_id = NEW.signal_id)",
        "outcome evaluated_at precedes the signal generated_at",
    ),
)

MIGRATIONS: tuple[Migration, ...] = (Migration(1, "initial schema", _V1),)
LATEST_VERSION = MIGRATIONS[-1].version


def validate_migrations(migrations: Sequence[Migration]) -> None:
    """Reject an unusable migration set: it needs no database and changes nothing.

    Versions must be unique integers running contiguously from 1, and each migration must have
    a name and a non-empty tuple of statement strings.
    """
    if not migrations:
        raise MigrationError("no migrations supplied")
    for expected, migration in enumerate(migrations, start=1):
        if not isinstance(migration, Migration):
            raise MigrationError(f"migration {expected} is not a Migration")
        if type(migration.version) is not int or not isinstance(migration.name, str):
            raise MigrationError(f"migration {expected} has an invalid version or name")
        statements = migration.statements
        if (
            not isinstance(statements, tuple)
            or not statements
            or not all(isinstance(s, str) and s.strip() for s in statements)
        ):
            raise MigrationError(
                f"migration {expected} must have a non-empty tuple of statement strings"
            )
        if migration.version != expected:
            raise MigrationError(
                f"migration versions must run 1..n without gaps; found {migration.version} "
                f"where {expected} was expected"
            )


@contextmanager
def _read_snapshot(connection: sqlite3.Connection) -> Iterator[None]:
    """Make the checks inside the block see one consistent database state.

    Version, application id and object count are separate statements; without a read
    transaction a concurrent initializer could commit between them and make a half-created
    database look foreign. Writes nothing; a no-op when a transaction is already open.
    """
    if connection.in_transaction:
        yield
        return
    connection.execute("BEGIN")
    try:
        yield
    finally:
        if connection.in_transaction:
            connection.execute("ROLLBACK")


def read_version(connection: sqlite3.Connection) -> int:
    return int(connection.execute("PRAGMA user_version").fetchone()[0])


def _read_application_id(connection: sqlite3.Connection) -> int:
    return int(connection.execute("PRAGMA application_id").fetchone()[0])


def _user_object_count(connection: sqlite3.Connection) -> int:
    row = connection.execute(
        "SELECT count(*) FROM sqlite_master WHERE name NOT LIKE 'sqlite\\_%' ESCAPE '\\'"
    ).fetchone()
    return int(row[0])


def verify_schema(
    connection: sqlite3.Connection, migrations: Sequence[Migration] = MIGRATIONS
) -> int:
    """Check a database already carries a supported Skynet schema and return its version.

    Raises :class:`SchemaVersionError` for a foreign database, an unsupported newer version, or a
    migration history that does not match this code (altered or unknown migrations).
    """
    validate_migrations(migrations)
    with _read_snapshot(connection):
        return _verify(connection, migrations)


def _verify(connection: sqlite3.Connection, migrations: Sequence[Migration]) -> int:
    version = read_version(connection)
    if version == 0:
        raise SchemaVersionError("database has no Skynet schema (schema version 0)")
    if _read_application_id(connection) != APPLICATION_ID:
        raise SchemaVersionError("database is not a Skynet database (application id mismatch)")
    latest = migrations[-1].version
    if version > latest:
        raise SchemaVersionError(
            f"database schema version {version} is newer than the supported version {latest}; "
            "refusing to open it with older code"
        )
    try:
        rows = connection.execute(
            "SELECT version, name, checksum FROM schema_migrations ORDER BY version"
        ).fetchall()
    except sqlite3.DatabaseError as exc:
        raise SchemaVersionError(f"migration history is unreadable: {exc}") from exc
    expected = [(m.version, m.name, m.checksum) for m in migrations[:version]]
    if [tuple(r) for r in rows] != expected:
        raise SchemaVersionError(
            "recorded migration history does not match this version of Skynet "
            "(a migration was altered, removed or is unknown)"
        )
    return version


def preflight(connection: sqlite3.Connection, migrations: Sequence[Migration] = MIGRATIONS) -> int:
    """Read-only check that ``migrate`` may touch this database; returns its current version.

    Accepts a brand-new empty database (version 0) or a Skynet database whose version is not
    newer than ``migrations`` and whose recorded history matches them. Raises
    :class:`SchemaVersionError` / :class:`MigrationError` otherwise. Performs no write and
    changes no persistent setting, so callers run it before anything such as enabling WAL.
    """
    validate_migrations(migrations)
    with _read_snapshot(connection):
        version = read_version(connection)
        if version == 0:
            if _read_application_id(connection) != 0 or _user_object_count(connection) != 0:
                raise SchemaVersionError(
                    "database is not empty but has no Skynet schema; refusing to adopt or modify it"
                )
        else:
            verify_schema(connection, migrations)  # also rejects newer versions
    return version


def migrate(connection: sqlite3.Connection, migrations: Sequence[Migration] = MIGRATIONS) -> int:
    """Bring a database up to the latest migration; return the resulting version.

    A brand-new (empty) database is initialized. An older Skynet database is upgraded one
    migration at a time. A newer, foreign or non-empty unversioned database is refused untouched.
    The connection must be in autocommit mode (``isolation_level=None``).
    """
    version = preflight(connection, migrations)
    for migration in migrations:
        if migration.version <= version:
            continue
        _apply(connection, migration)
    return verify_schema(connection, migrations)


def _apply(connection: sqlite3.Connection, migration: Migration) -> None:
    try:
        connection.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as exc:
        raise MigrationError(f"cannot start migration {migration.version}: {exc}") from exc
    try:
        # Another process may have migrated while we waited for the write lock.
        current = read_version(connection)
        if current >= migration.version:
            connection.execute("ROLLBACK")
            return
        if current != migration.version - 1:
            raise MigrationError(
                f"expected schema version {migration.version - 1} before migration "
                f"{migration.version}, found {current}"
            )
        for statement in migration.statements:
            connection.execute(statement)
        connection.execute(
            "INSERT INTO schema_migrations (version, name, checksum) VALUES (?, ?, ?)",
            (migration.version, migration.name, migration.checksum),
        )
        connection.execute(f"PRAGMA user_version = {int(migration.version)}")
        connection.execute("COMMIT")
    except BaseException as exc:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        if isinstance(exc, MigrationError | KeyboardInterrupt | SystemExit):
            raise
        raise MigrationError(
            f"migration {migration.version} ({migration.name}) failed and was rolled back: {exc}"
        ) from exc
