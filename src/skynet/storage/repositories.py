"""Insert and point-in-time retrieval interfaces for the contract families.

Rules shared by every repository:

* Records are immutable. ``insert`` returns :attr:`InsertStatus.INSERTED` for a new record,
  :attr:`InsertStatus.UNCHANGED` when an *identical* record already exists, and raises
  :class:`ConflictError` when a different record holds the same identity. There is no
  update, delete or replace path.
* Each insert is one ``BEGIN IMMEDIATE`` transaction containing every check and the write(s).
* All values reach SQL as bound parameters; SQL text is built only from module constants.
* Reads rebuild records through the codec and compare the stored key columns with the decoded
  record, so a tampered or inconsistent row raises :class:`CorruptRecordError`.
* Time-bounded queries take an explicit cutoff (inclusive) and never consult the system clock.
  List queries are bounded by ``limit`` and paginate with a keyset cursor.
"""

import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from skynet.contracts import (
    Bar,
    BarStatus,
    Coverage,
    Instrument,
    MarketUpdate,
    StrategyVersion,
)
from skynet.contracts.validation import require_identifier, require_utc
from skynet.storage.codec import FORMAT_VERSION, decode, encode, to_micros
from skynet.storage.database import Database
from skynet.storage.errors import (
    ConflictError,
    ConsistencyError,
    CorruptRecordError,
    MissingReferenceError,
)

DEFAULT_PAGE_SIZE = 1_000
MAX_PAGE_SIZE = 10_000

Cursor = tuple[int | str, ...]


class InsertStatus(StrEnum):
    INSERTED = "INSERTED"
    UNCHANGED = "UNCHANGED"  # an identical record already existed; nothing was written


@dataclass(frozen=True, slots=True)
class Page[T]:
    """One bounded page of results in deterministic order.

    ``next_cursor`` is ``None`` on the last page; otherwise pass it as ``cursor=`` to the same
    query to continue strictly after the last returned item.
    """

    items: tuple[T, ...]
    next_cursor: Cursor | None


# ---------------------------------------------------------------------------------- helpers


def _check_limit(limit: Any) -> int:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_PAGE_SIZE:
        raise ValueError(f"limit must be an int between 1 and {MAX_PAGE_SIZE}")
    return limit


def _check_cursor(cursor: Any, types: tuple[type, ...]) -> Cursor | None:
    if cursor is None:
        return None
    if (
        type(cursor) is not tuple
        or len(cursor) != len(types)
        or any(type(part) is not kind for part, kind in zip(cursor, types, strict=True))
    ):
        raise ValueError("cursor must be a value previously returned as next_cursor")
    return cursor


def _identifier(field: str, value: Any) -> str:
    return require_identifier(field, value)


def _placeholders(count: int) -> str:
    return ", ".join("?" * count)


def _insert_sql(table: str, columns: Sequence[str]) -> str:
    names = [*columns, "format_version", "payload"]
    return f"INSERT INTO {table} ({', '.join(names)}) VALUES ({_placeholders(len(names))})"


def _translate_integrity(exc: sqlite3.IntegrityError, what: str) -> Exception:
    message = str(exc)
    if "FOREIGN KEY" in message:
        return MissingReferenceError(f"{what}: a referenced record does not exist")
    return ConsistencyError(f"{what}: rejected by database constraint ({message})")


class _Repository[T]:
    """Shared read/insert plumbing for one table."""

    _table: str
    _columns: tuple[str, ...]
    _record_type: type[T]

    def __init__(self, database: Database) -> None:
        self._db = database

    # -- subclass hooks
    def _values(self, record: T) -> tuple[Any, ...]:
        raise NotImplementedError

    def _key_of(self, record: T) -> Cursor:
        raise NotImplementedError

    # -- reads
    def _select(self, alias: str = "") -> str:
        prefix = f"{alias}." if alias else ""
        names = [*self._columns, "format_version", "payload"]
        return ", ".join(f"{prefix}{name}" for name in names)

    def _rebuild(self, row: Sequence[Any]) -> T:
        record = decode(self._record_type, row[-1])
        expected = (*self._values(record), FORMAT_VERSION)
        if tuple(row[:-1]) != expected:
            raise CorruptRecordError(
                f"{self._record_type.__name__}: stored columns disagree with the payload"
            )
        return record

    def _fetch_one(self, where: str, params: Sequence[Any]) -> T | None:
        sql = f"SELECT {self._select()} FROM {self._table} WHERE {where}"
        row = self._db._execute(sql, params).fetchone()
        return None if row is None else self._rebuild(row)

    def _fetch_page(self, sql: str, params: list[Any], limit: int) -> Page[T]:
        rows = self._db._execute(sql, [*params, limit + 1]).fetchall()
        records = [self._rebuild(row) for row in rows[:limit]]
        more = len(rows) > limit
        return Page(tuple(records), self._key_of(records[-1]) if more else None)

    # -- writes
    def _same_or_conflict(
        self, where: str, params: Sequence[Any], payload: str, identity: str
    ) -> InsertStatus | None:
        """``UNCHANGED`` for an identical stored record, ``None`` if absent, else a conflict."""
        row = self._db._execute(
            f"SELECT payload FROM {self._table} WHERE {where}", params
        ).fetchone()
        if row is None:
            return None
        if row[0] == payload:
            return InsertStatus.UNCHANGED
        raise ConflictError(
            f"{self._record_type.__name__} {identity} already exists with different content; "
            "stored records are immutable"
        )

    def _write(self, record: T, payload: str) -> None:
        self._db._execute(
            _insert_sql(self._table, self._columns),
            (*self._values(record), FORMAT_VERSION, payload),
        )

    def _exists(self, sql: str, params: Sequence[Any]) -> bool:
        return self._db._execute(sql, params).fetchone() is not None

    def _require_instrument(self, instrument_id: str) -> None:
        if not self._exists("SELECT 1 FROM listings WHERE instrument_id = ?", (instrument_id,)):
            raise MissingReferenceError(f"instrument {instrument_id!r} is not stored")

    def _insert(
        self,
        record: T,
        key_where: str,
        key_params: Sequence[Any],
        identity: str,
        checks: Callable[[], None] | None = None,
    ) -> InsertStatus:
        if type(record) is not self._record_type:
            raise TypeError(f"expected {self._record_type.__name__}, got {type(record).__name__}")
        payload = encode(record)
        try:
            with self._db.transaction():
                existing = self._same_or_conflict(key_where, key_params, payload, identity)
                if existing is not None:
                    return existing
                if checks is not None:
                    checks()
                self._write(record, payload)
        except sqlite3.IntegrityError as exc:
            raise _translate_integrity(exc, f"{self._record_type.__name__} {identity}") from exc
        return InsertStatus.INSERTED


# -------------------------------------------------------------------------------- instruments

_INT64_MAX = 9223372036854775807


class InstrumentRepository(_Repository[Instrument]):
    """Listing records. One ``instrument_id`` is one exchange listing over time.

    Besides immutability, an insert is refused (:class:`ConsistencyError`) when it would give
    one ``instrument_id`` a second exchange, overlapping validity intervals, or a second known
    ISIN / company id, or give a symbol to two instruments at the same time. This mirrors
    ``validate_instrument_registry``. Records carry only *valid time*: a record inserted later
    that describes an earlier interval is visible to queries about that earlier time.
    """

    _table = "instrument_records"
    _columns = (
        "instrument_id",
        "valid_from_us",
        "valid_to_us",
        "exchange",
        "trading_symbol",
        "isin",
        "company_id",
    )
    _record_type = Instrument

    def _values(self, record: Instrument) -> tuple[Any, ...]:
        return (
            record.instrument_id,
            to_micros(record.listing_valid_from),
            None if record.listing_valid_to is None else to_micros(record.listing_valid_to),
            record.exchange.value,
            record.trading_symbol,
            record.isin,
            record.company_id,
        )

    def _key_of(self, record: Instrument) -> Cursor:
        return (record.instrument_id, to_micros(record.listing_valid_from))

    def insert(self, record: Instrument) -> InsertStatus:
        if type(record) is not Instrument:
            raise TypeError(f"expected Instrument, got {type(record).__name__}")
        start = to_micros(record.listing_valid_from)
        end = None if record.listing_valid_to is None else to_micros(record.listing_valid_to)
        end_or_inf = _INT64_MAX if end is None else end

        def checks() -> None:
            listing = self._db._execute(
                "SELECT exchange FROM listings WHERE instrument_id = ?", (record.instrument_id,)
            ).fetchone()
            if listing is None:
                self._db._execute(
                    "INSERT INTO listings (instrument_id, exchange) VALUES (?, ?)",
                    (record.instrument_id, record.exchange.value),
                )
            elif listing[0] != record.exchange.value:
                raise ConsistencyError(
                    f"instrument {record.instrument_id!r} is stored on {listing[0]} and cannot "
                    f"also be listed on {record.exchange.value}"
                )
            if self._exists(
                "SELECT 1 FROM instrument_records WHERE instrument_id = ? "
                "AND valid_from_us < ? AND COALESCE(valid_to_us, ?) > ?",
                (record.instrument_id, end_or_inf, _INT64_MAX, start),
            ):
                raise ConsistencyError(
                    f"instrument {record.instrument_id!r} has an overlapping listing interval"
                )
            for column, value in (("isin", record.isin), ("company_id", record.company_id)):
                if value is not None and self._exists(
                    f"SELECT 1 FROM instrument_records WHERE instrument_id = ? "
                    f"AND {column} IS NOT NULL AND {column} <> ?",
                    (record.instrument_id, value),
                ):
                    raise ConsistencyError(
                        f"instrument {record.instrument_id!r} already has a different known "
                        f"{column}; identity reconciliation is not supported"
                    )
            holder = self._db._execute(
                "SELECT instrument_id FROM instrument_records WHERE exchange = ? "
                "AND trading_symbol = ? AND instrument_id <> ? "
                "AND valid_from_us < ? AND COALESCE(valid_to_us, ?) > ? LIMIT 1",
                (
                    record.exchange.value,
                    record.trading_symbol,
                    record.instrument_id,
                    end_or_inf,
                    _INT64_MAX,
                    start,
                ),
            ).fetchone()
            if holder is not None:
                raise ConsistencyError(
                    f"{record.exchange.value}:{record.trading_symbol} is held by "
                    f"{holder[0]!r} during this interval"
                )

        return self._insert(
            record,
            "instrument_id = ? AND valid_from_us = ?",
            (record.instrument_id, start),
            f"({record.instrument_id!r}, {record.listing_valid_from.isoformat()})",
            checks,
        )

    def get(self, instrument_id: str, listing_valid_from: datetime) -> Instrument | None:
        """The record with this exact identity key, or ``None``."""
        return self._fetch_one(
            "instrument_id = ? AND valid_from_us = ?",
            (
                _identifier("instrument_id", instrument_id),
                to_micros(require_utc("listing_valid_from", listing_valid_from)),
            ),
        )

    def get_listing_at(self, instrument_id: str, at: datetime) -> Instrument | None:
        """The listing record valid at ``at`` (``from <= at < to``), or ``None``.

        Non-overlap guarantees at most one match.
        """
        moment = to_micros(require_utc("at", at))
        return self._fetch_one(
            "instrument_id = ? AND valid_from_us <= ? AND COALESCE(valid_to_us, ?) > ? "
            "ORDER BY valid_from_us DESC LIMIT 1",
            (_identifier("instrument_id", instrument_id), moment, _INT64_MAX, moment),
        )

    def list_history(
        self, instrument_id: str, *, limit: int = DEFAULT_PAGE_SIZE, cursor: Cursor | None = None
    ) -> Page[Instrument]:
        """All records of one listing ordered by ``listing_valid_from``."""
        _identifier("instrument_id", instrument_id)
        limit = _check_limit(limit)
        after = _check_cursor(cursor, (str, int))
        where, params = "instrument_id = ?", [instrument_id]
        if after is not None:
            where += " AND valid_from_us > ?"
            params.append(after[1])
        sql = (
            f"SELECT {self._select()} FROM {self._table} WHERE {where} "
            "ORDER BY valid_from_us LIMIT ?"
        )
        return self._fetch_page(sql, params, limit)


# ----------------------------------------------------------------------------- market updates


class MarketUpdateRepository(_Repository[MarketUpdate]):
    _table = "market_updates"
    _columns = ("source_id", "update_id", "instrument_id", "received_at_us", "event_timestamp_us")
    _record_type = MarketUpdate

    def _values(self, record: MarketUpdate) -> tuple[Any, ...]:
        return (
            record.source_id,
            record.update_id,
            record.instrument_id,
            to_micros(record.received_at),
            None if record.event_timestamp is None else to_micros(record.event_timestamp),
        )

    def _key_of(self, record: MarketUpdate) -> Cursor:
        return (to_micros(record.received_at), record.source_id, record.update_id)

    def insert(self, record: MarketUpdate) -> InsertStatus:
        if type(record) is not MarketUpdate:
            raise TypeError(f"expected MarketUpdate, got {type(record).__name__}")
        return self._insert(
            record,
            "source_id = ? AND update_id = ?",
            (record.source_id, record.update_id),
            f"({record.source_id!r}, {record.update_id!r})",
            lambda: self._require_instrument(record.instrument_id),
        )

    def get(self, source_id: str, update_id: str) -> MarketUpdate | None:
        return self._fetch_one(
            "source_id = ? AND update_id = ?",
            (_identifier("source_id", source_id), _identifier("update_id", update_id)),
        )

    def list_received_by(
        self,
        instrument_id: str,
        cutoff: datetime,
        *,
        source_id: str | None = None,
        limit: int = DEFAULT_PAGE_SIZE,
        cursor: Cursor | None = None,
    ) -> Page[MarketUpdate]:
        """Observations Skynet *received* at or before ``cutoff``, oldest first.

        Order: ``(received_at, source_id, update_id)``. ``event_timestamp`` is ignored for
        visibility: an update stamped earlier but received after ``cutoff`` is excluded.
        """
        _identifier("instrument_id", instrument_id)
        limit = _check_limit(limit)
        after = _check_cursor(cursor, (int, str, str))
        where = ["instrument_id = ?", "received_at_us <= ?"]
        params: list[Any] = [instrument_id, to_micros(require_utc("cutoff", cutoff))]
        if source_id is not None:
            where.append("source_id = ?")
            params.append(_identifier("source_id", source_id))
        if after is not None:
            where.append("(received_at_us, source_id, update_id) > (?, ?, ?)")
            params.extend(after)
        sql = (
            f"SELECT {self._select()} FROM {self._table} WHERE {' AND '.join(where)} "
            "ORDER BY received_at_us, source_id, update_id LIMIT ?"
        )
        return self._fetch_page(sql, params, limit)


# ------------------------------------------------------------------------------------- bars

_BAR_ORDER = "ORDER BY b.interval_start_us, b.source_id, b.bar_id LIMIT ?"


class BarRepository(_Repository[Bar]):
    """Bar revisions. Every revision is a separate row; nothing is overwritten.

    All revisions of one ``(source_id, bar_id)`` must share instrument and interval
    (:class:`ConsistencyError` otherwise); revisions need not be consecutive.
    """

    _table = "bars"
    _columns = (
        "source_id",
        "bar_id",
        "revision",
        "instrument_id",
        "interval_start_us",
        "interval_end_us",
        "available_at_us",
        "status",
    )
    _record_type = Bar

    def _values(self, record: Bar) -> tuple[Any, ...]:
        return (
            record.source_id,
            record.bar_id,
            record.revision,
            record.instrument_id,
            to_micros(record.interval_start),
            to_micros(record.interval_end),
            to_micros(record.available_at),
            record.status.value,
        )

    def _key_of(self, record: Bar) -> Cursor:
        return (to_micros(record.interval_start), record.source_id, record.bar_id)

    def insert(self, record: Bar) -> InsertStatus:
        if type(record) is not Bar:
            raise TypeError(f"expected Bar, got {type(record).__name__}")

        def checks() -> None:
            self._require_instrument(record.instrument_id)
            if self._exists(
                "SELECT 1 FROM bars WHERE source_id = ? AND bar_id = ? AND "
                "(instrument_id <> ? OR interval_start_us <> ? OR interval_end_us <> ?)",
                (
                    record.source_id,
                    record.bar_id,
                    record.instrument_id,
                    to_micros(record.interval_start),
                    to_micros(record.interval_end),
                ),
            ):
                raise ConsistencyError(
                    f"bar ({record.source_id!r}, {record.bar_id!r}) revisions must describe "
                    "the same instrument and interval"
                )

        return self._insert(
            record,
            "source_id = ? AND bar_id = ? AND revision = ?",
            (record.source_id, record.bar_id, record.revision),
            f"({record.source_id!r}, {record.bar_id!r}, revision {record.revision})",
            checks,
        )

    def get(self, source_id: str, bar_id: str, revision: int) -> Bar | None:
        if isinstance(revision, bool) or not isinstance(revision, int):
            raise ValueError("revision must be an int")
        return self._fetch_one(
            "source_id = ? AND bar_id = ? AND revision = ?",
            (_identifier("source_id", source_id), _identifier("bar_id", bar_id), revision),
        )

    def list_revisions(
        self,
        source_id: str,
        bar_id: str,
        *,
        cutoff: datetime | None = None,
        limit: int = DEFAULT_PAGE_SIZE,
        cursor: Cursor | None = None,
    ) -> Page[Bar]:
        """Every stored revision of one bar in revision order, optionally only those known by
        ``cutoff`` (``available_at <= cutoff``). Includes INCOMPLETE revisions."""
        limit = _check_limit(limit)
        after = _check_cursor(cursor, (int,))
        where = ["source_id = ?", "bar_id = ?"]
        params: list[Any] = [_identifier("source_id", source_id), _identifier("bar_id", bar_id)]
        if cutoff is not None:
            where.append("available_at_us <= ?")
            params.append(to_micros(require_utc("cutoff", cutoff)))
        if after is not None:
            where.append("revision > ?")
            params.append(after[0])
        sql = (
            f"SELECT {self._select()} FROM {self._table} WHERE {' AND '.join(where)} "
            "ORDER BY revision LIMIT ?"
        )
        return self._fetch_page(sql, params, limit)

    def list_available_by(
        self,
        instrument_id: str,
        cutoff: datetime,
        *,
        source_id: str | None = None,
        completed_only: bool = True,
        limit: int = DEFAULT_PAGE_SIZE,
        cursor: Cursor | None = None,
    ) -> Page[Bar]:
        """For each bar, the latest revision known at ``cutoff`` (``available_at <= cutoff``),
        ordered by ``(interval_start, source_id, bar_id)``.

        Future revisions are never returned. With ``completed_only`` (the default) only
        ``COMPLETE`` revisions are considered, so a bar that is still partial at ``cutoff`` is
        absent rather than presented as a finished observation, and an earlier complete revision
        is not replaced by a later partial one. Set it to ``False`` to see the latest revision
        of any status; check ``Bar.is_complete`` before treating one as final.
        """
        _identifier("instrument_id", instrument_id)
        limit = _check_limit(limit)
        after = _check_cursor(cursor, (int, str, str))
        cutoff_us = to_micros(require_utc("cutoff", cutoff))
        where = ["b.instrument_id = ?", "b.available_at_us <= ?"]
        params: list[Any] = [instrument_id, cutoff_us]
        inner = "x.source_id = b.source_id AND x.bar_id = b.bar_id AND x.available_at_us <= ?"
        inner_params: list[Any] = [cutoff_us]
        if completed_only:
            where.append("b.status = ?")
            params.append(BarStatus.COMPLETE.value)
            inner += " AND x.status = ?"
            inner_params.append(BarStatus.COMPLETE.value)
        if source_id is not None:
            where.append("b.source_id = ?")
            params.append(_identifier("source_id", source_id))
        if after is not None:
            where.append("(b.interval_start_us, b.source_id, b.bar_id) > (?, ?, ?)")
            params.extend(after)
        where.append(f"b.revision = (SELECT MAX(x.revision) FROM bars AS x WHERE {inner})")
        params.extend(inner_params)
        sql = f"SELECT {self._select('b')} FROM bars AS b WHERE {' AND '.join(where)} {_BAR_ORDER}"
        return self._fetch_page(sql, params, limit)


# --------------------------------------------------------------------------------- coverage


class CoverageRepository(_Repository[Coverage]):
    """Coverage assessments. History is kept; the identity is
    ``(instrument_id, source_id, assessed_at)``, so two different verdicts for the same
    instant conflict while later assessments simply append."""

    _table = "coverage_observations"
    _columns = ("instrument_id", "source_id", "assessed_at_us", "status")
    _record_type = Coverage

    def _values(self, record: Coverage) -> tuple[Any, ...]:
        return (
            record.instrument_id,
            record.source_id,
            to_micros(record.assessed_at),
            record.status.value,
        )

    def _key_of(self, record: Coverage) -> Cursor:
        return (to_micros(record.assessed_at), record.source_id)

    def insert(self, record: Coverage) -> InsertStatus:
        if type(record) is not Coverage:
            raise TypeError(f"expected Coverage, got {type(record).__name__}")
        return self._insert(
            record,
            "instrument_id = ? AND source_id = ? AND assessed_at_us = ?",
            (record.instrument_id, record.source_id, to_micros(record.assessed_at)),
            f"({record.instrument_id!r}, {record.source_id!r}, {record.assessed_at.isoformat()})",
            lambda: self._require_instrument(record.instrument_id),
        )

    def latest_assessed_by(
        self, instrument_id: str, source_id: str, cutoff: datetime
    ) -> Coverage | None:
        """The most recent assessment with ``assessed_at <= cutoff``, or ``None``."""
        return self._fetch_one(
            "instrument_id = ? AND source_id = ? AND assessed_at_us <= ? "
            "ORDER BY assessed_at_us DESC LIMIT 1",
            (
                _identifier("instrument_id", instrument_id),
                _identifier("source_id", source_id),
                to_micros(require_utc("cutoff", cutoff)),
            ),
        )

    def list_assessed_by(
        self,
        instrument_id: str,
        cutoff: datetime,
        *,
        source_id: str | None = None,
        limit: int = DEFAULT_PAGE_SIZE,
        cursor: Cursor | None = None,
    ) -> Page[Coverage]:
        """Assessments at or before ``cutoff``, oldest first by ``(assessed_at, source_id)``."""
        _identifier("instrument_id", instrument_id)
        limit = _check_limit(limit)
        after = _check_cursor(cursor, (int, str))
        where = ["instrument_id = ?", "assessed_at_us <= ?"]
        params: list[Any] = [instrument_id, to_micros(require_utc("cutoff", cutoff))]
        if source_id is not None:
            where.append("source_id = ?")
            params.append(_identifier("source_id", source_id))
        if after is not None:
            where.append("(assessed_at_us, source_id) > (?, ?)")
            params.extend(after)
        sql = (
            f"SELECT {self._select()} FROM {self._table} WHERE {' AND '.join(where)} "
            "ORDER BY assessed_at_us, source_id LIMIT ?"
        )
        return self._fetch_page(sql, params, limit)


# --------------------------------------------------------------------------------- strategies


class StrategyRepository(_Repository[StrategyVersion]):
    """Strategy definitions keyed by ``(strategy_id, version_id)``.

    Any difference from the stored record under the same key, definition *or* validation
    status, is a :class:`ConflictError`. Append-only validation-status transitions are future
    work; today a new status needs a new ``version_id``. Strategy history is never rewritten.
    """

    _table = "strategy_versions"
    _columns = ("strategy_id", "version_id", "definition_fingerprint", "validation_status")
    _record_type = StrategyVersion

    def _values(self, record: StrategyVersion) -> tuple[Any, ...]:
        return (
            record.strategy_id,
            record.version_id,
            record.definition_fingerprint,
            record.validation_status.value,
        )

    def _key_of(self, record: StrategyVersion) -> Cursor:
        return (record.strategy_id, record.version_id)

    def insert(self, record: StrategyVersion) -> InsertStatus:
        if type(record) is not StrategyVersion:
            raise TypeError(f"expected StrategyVersion, got {type(record).__name__}")
        return self._insert(
            record,
            "strategy_id = ? AND version_id = ?",
            (record.strategy_id, record.version_id),
            f"({record.strategy_id!r}, {record.version_id!r})",
        )

    def get(self, strategy_id: str, version_id: str) -> StrategyVersion | None:
        return self._fetch_one(
            "strategy_id = ? AND version_id = ?",
            (_identifier("strategy_id", strategy_id), _identifier("version_id", version_id)),
        )

    def list_versions(
        self,
        strategy_id: str | None = None,
        *,
        limit: int = DEFAULT_PAGE_SIZE,
        cursor: Cursor | None = None,
    ) -> Page[StrategyVersion]:
        """Stored versions ordered by ``(strategy_id, version_id)`` (byte-wise text order)."""
        limit = _check_limit(limit)
        after = _check_cursor(cursor, (str, str))
        where: list[str] = []
        params: list[Any] = []
        if strategy_id is not None:
            where.append("strategy_id = ?")
            params.append(_identifier("strategy_id", strategy_id))
        if after is not None:
            where.append("(strategy_id, version_id) > (?, ?)")
            params.extend(after)
        clause = f" WHERE {' AND '.join(where)}" if where else ""
        sql = (
            f"SELECT {self._select()} FROM {self._table}{clause} "
            "ORDER BY strategy_id, version_id LIMIT ?"
        )
        return self._fetch_page(sql, params, limit)
