"""SQLite connection ownership, configuration and transactions.

A :class:`Database` owns exactly one ``sqlite3`` connection. It is created explicitly with
:meth:`Database.initialize` (create/migrate) or :meth:`Database.open` (existing, verified), and
released with :meth:`Database.close` or a ``with`` block. Nothing is created, reset or deleted
implicitly. A handle belongs to the thread that created it (the ``sqlite3`` default); other
threads or processes open their own handle on the same file.

Every connection enables foreign keys, a bounded busy timeout and ``synchronous=FULL``. WAL
journaling is requested only for file-backed databases at initialization; the mode SQLite
actually granted is reported by :attr:`Database.journal_mode`.
"""

import sqlite3
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Self

from skynet.storage.errors import (
    DatabaseBusyError,
    DatabaseClosedError,
    DatabaseNotFoundError,
    SchemaVersionError,
    StorageError,
)
from skynet.storage.migrations import (
    MIGRATIONS,
    Migration,
    migrate,
    preflight,
    validate_migrations,
    verify_schema,
)

DEFAULT_BUSY_TIMEOUT_MS = 5_000
MAX_BUSY_TIMEOUT_MS = 60_000
MIN_SQLITE_VERSION = (3, 37, 0)  # STRICT tables
MEMORY = ":memory:"


def _check_busy_timeout(value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("busy_timeout_ms must be an int")
    if not 0 <= value <= MAX_BUSY_TIMEOUT_MS:
        raise ValueError(f"busy_timeout_ms must be between 0 and {MAX_BUSY_TIMEOUT_MS}")
    return value


def _is_busy(exc: sqlite3.Error) -> bool:
    return isinstance(exc, sqlite3.OperationalError) and (
        "locked" in str(exc).lower() or "busy" in str(exc).lower()
    )


def _enable_wal(connection: sqlite3.Connection, busy_timeout_ms: int) -> None:
    """Request WAL, which must precede any transaction on the connection.

    SQLite reports the mode it actually granted (it may stay ``delete`` on a filesystem that
    cannot support WAL). Switching mode needs an exclusive lock and, unlike ordinary statements,
    can fail with "locked" immediately instead of waiting, so retry within the busy-timeout
    budget. Skipped when the file is already in WAL mode.
    """
    deadline = time.monotonic() + busy_timeout_ms / 1000
    delay = 0.005
    while str(connection.execute("PRAGMA journal_mode").fetchone()[0]).lower() != "wal":
        try:
            connection.execute("PRAGMA journal_mode = WAL").fetchone()
            return  # whatever mode was granted is reported by Database.journal_mode
        except sqlite3.OperationalError as exc:
            if not _is_busy(exc) or time.monotonic() >= deadline:
                raise
            time.sleep(delay)
            delay = min(delay * 2, 0.1)


class Database:
    """One owned SQLite connection with Skynet's settings and transaction helper."""

    def __init__(
        self,
        connection: sqlite3.Connection,
        *,
        path: str,
        journal_mode: str,
        busy_timeout_ms: int,
        migrations: Sequence[Migration],
    ) -> None:
        self._connection: sqlite3.Connection | None = connection
        self._depth = 0
        self.path = path
        self.journal_mode = journal_mode
        self.busy_timeout_ms = busy_timeout_ms
        self._migrations = tuple(migrations)

    # ------------------------------------------------------------------ construction

    @classmethod
    def initialize(
        cls,
        path: str | Path,
        *,
        busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
        wal: bool = True,
        migrations: Sequence[Migration] = MIGRATIONS,
    ) -> Self:
        """Create the database file if absent and migrate it to the latest schema.

        Idempotent. An existing Skynet database is upgraded in place, never reset. A newer,
        foreign or unversioned non-empty database is refused untouched. The parent directory must
        already exist.
        """
        return cls._connect(
            path, create=True, wal=wal, busy_timeout_ms=busy_timeout_ms, migrations=migrations
        )

    @classmethod
    def open(
        cls,
        path: str | Path,
        *,
        busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
        migrations: Sequence[Migration] = MIGRATIONS,
    ) -> Self:
        """Open an existing database whose schema is exactly the supported version.

        Never creates a file and never migrates. An older schema raises
        :class:`SchemaVersionError` (call :meth:`initialize`); a newer one is rejected.
        """
        return cls._connect(
            path, create=False, wal=False, busy_timeout_ms=busy_timeout_ms, migrations=migrations
        )

    @classmethod
    def _connect(
        cls,
        path: str | Path,
        *,
        create: bool,
        wal: bool,
        busy_timeout_ms: int,
        migrations: Sequence[Migration],
    ) -> Self:
        _check_busy_timeout(busy_timeout_ms)
        validate_migrations(migrations)  # before any file is created or opened
        if sqlite3.sqlite_version_info < MIN_SQLITE_VERSION:
            raise StorageError(
                f"SQLite {sqlite3.sqlite_version} is too old; "
                f"{'.'.join(map(str, MIN_SQLITE_VERSION))} or newer is required"
            )
        if isinstance(path, str) and path == MEMORY:
            if not create:
                raise DatabaseNotFoundError("an in-memory database cannot be reopened")
            target, uri, label = MEMORY, False, MEMORY
        else:
            if not isinstance(path, str | Path) or str(path) == "":
                raise ValueError("path must be a non-empty str or Path")
            file = Path(path).resolve()
            if not file.parent.is_dir():
                raise StorageError(f"directory does not exist: {file.parent}")
            if file.is_dir():
                raise StorageError(f"path is a directory, not a database file: {file}")
            if not create and not file.is_file():
                raise DatabaseNotFoundError(f"database file does not exist: {file}")
            mode = "rwc" if create else "rw"
            target, uri, label = f"{file.as_uri()}?mode={mode}", True, str(file)
        try:
            connection = sqlite3.connect(
                target,
                timeout=busy_timeout_ms / 1000,
                isolation_level=None,  # explicit transactions only
                uri=uri,
            )
        except sqlite3.Error as exc:
            raise StorageError(f"cannot open database {label}: {exc}") from exc
        try:
            return cls._configure(
                connection, label, create, wal and label != MEMORY, busy_timeout_ms, migrations
            )
        except BaseException:
            connection.close()
            raise

    @classmethod
    def _configure(
        cls,
        connection: sqlite3.Connection,
        label: str,
        create: bool,
        wal: bool,
        busy_timeout_ms: int,
        migrations: Sequence[Migration],
    ) -> Self:
        try:
            connection.execute(f"PRAGMA busy_timeout = {int(busy_timeout_ms)}")
            connection.execute("PRAGMA foreign_keys = ON")
            if connection.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
                raise StorageError("SQLite did not enable foreign key enforcement")
            connection.execute("PRAGMA synchronous = FULL")
            if create:
                # Ownership/schema checks are read-only and come first: a database that is
                # about to be rejected must not have its journal mode (or anything else) changed.
                preflight(connection, migrations)
            if wal:
                _enable_wal(connection, busy_timeout_ms)
            if create:
                migrate(connection, migrations)
            else:
                version = verify_schema(connection, migrations)
                if version != migrations[-1].version:
                    raise SchemaVersionError(
                        f"database schema version {version} is older than the required "
                        f"{migrations[-1].version}; run Database.initialize to migrate it"
                    )
            mode = str(connection.execute("PRAGMA journal_mode").fetchone()[0]).lower()
        except sqlite3.Error as exc:
            if _is_busy(exc):
                raise DatabaseBusyError(f"database {label} stayed locked: {exc}") from exc
            raise StorageError(f"cannot use database {label}: {exc}") from exc
        return cls(
            connection,
            path=label,
            journal_mode=mode,
            busy_timeout_ms=busy_timeout_ms,
            migrations=migrations,
        )

    # --------------------------------------------------------------------- lifecycle

    @property
    def closed(self) -> bool:
        return self._connection is None

    def close(self) -> None:
        """Close the connection. Idempotent. An open transaction is rolled back, not committed."""
        connection, self._connection = self._connection, None
        if connection is not None:
            connection.close()  # SQLite rolls back any uncommitted work

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    @property
    def schema_version(self) -> int:
        return int(self._execute("PRAGMA user_version").fetchone()[0])

    # ---------------------------------------------------------------- transactions

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Run a block atomically. Commit on success, roll back on any exception.

        The outermost block takes the write lock immediately (``BEGIN IMMEDIATE``), so a
        read-check-then-write sequence cannot interleave with another connection's write. Nested
        blocks are savepoints: an exception rolls back only the inner block's work.
        """
        connection = self._require()
        if self._depth == 0:
            self._run(connection, "BEGIN IMMEDIATE")
            self._depth = 1
            try:
                yield
            except BaseException:
                self._depth = 0
                self._rollback(connection)
                raise
            self._depth = 0
            try:
                self._run(connection, "COMMIT")
            except BaseException:
                self._rollback(connection)
                raise
        else:
            name = f"skynet_sp_{self._depth}"
            self._run(connection, f"SAVEPOINT {name}")
            self._depth += 1
            try:
                yield
            except BaseException:
                self._depth -= 1
                self._run(connection, f"ROLLBACK TO {name}")
                self._run(connection, f"RELEASE {name}")
                raise
            self._depth -= 1
            self._run(connection, f"RELEASE {name}")

    @staticmethod
    def _rollback(connection: sqlite3.Connection) -> None:
        if connection.in_transaction:
            try:
                connection.execute("ROLLBACK")
            except sqlite3.Error:
                pass  # the original exception is the one worth reporting

    # --------------------------------------------------------- internal SQL access

    def _require(self) -> sqlite3.Connection:
        if self._connection is None:
            raise DatabaseClosedError("database is closed")
        return self._connection

    @staticmethod
    def _run(
        connection: sqlite3.Connection, sql: str, params: Sequence[Any] = ()
    ) -> sqlite3.Cursor:
        try:
            return connection.execute(sql, params)
        except sqlite3.IntegrityError:
            raise  # repositories translate constraint failures into domain errors
        except sqlite3.Error as exc:
            if _is_busy(exc):
                raise DatabaseBusyError(f"database stayed locked: {exc}") from exc
            raise StorageError(f"database error: {exc}") from exc

    def _execute(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Cursor:
        """Package-internal parameterized statement execution (not a public repository API).

        ``sql`` must be composed from constants; every value must travel in ``params``.
        """
        return self._run(self._require(), sql, params)
