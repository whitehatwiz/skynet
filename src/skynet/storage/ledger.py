"""Immutable decision ledger: stored signals and the outcome evaluations linked to them.

Neither repository offers any way to modify or remove a stored record, and the schema adds
triggers that reject ``UPDATE``, ``DELETE`` and replace-style inserts on these tables. That
guards against accidental application writes. It is **not** a defence against someone with
filesystem or schema access, who can drop the triggers or edit the file; tamper evidence would
need signed or hash-chained records, which is out of scope here.

A signal is research-only: there are no fills, orders, profit or loss, fees or accounting.
"""

from datetime import datetime
from typing import Any

from skynet.contracts import SignalCandidate
from skynet.contracts.validation import require_utc
from skynet.storage.codec import to_micros
from skynet.storage.database import Database
from skynet.storage.errors import ConsistencyError, MissingReferenceError
from skynet.storage.outcomes import ResearchOutcome
from skynet.storage.repositories import (
    DEFAULT_PAGE_SIZE,
    Cursor,
    InsertStatus,
    Page,
    _check_cursor,
    _check_limit,
    _identifier,
    _Repository,
)


class SignalRepository(_Repository[SignalCandidate]):
    """Append-only store of :class:`SignalCandidate` records keyed by ``signal_id``.

    Insert requires the referenced instrument and strategy version to be stored
    (:class:`MissingReferenceError` otherwise). Re-submitting an identical signal is a no-op;
    a different signal under an existing ``signal_id`` raises :class:`ConflictError`.
    """

    _table = "signals"
    _columns = (
        "signal_id",
        "instrument_id",
        "strategy_id",
        "strategy_version_id",
        "classification",
        "generated_at_us",
        "data_cutoff_at_us",
        "expires_at_us",
    )
    _record_type = SignalCandidate

    def _values(self, record: SignalCandidate) -> tuple[Any, ...]:
        return (
            record.signal_id,
            record.instrument_id,
            record.strategy_id,
            record.strategy_version_id,
            record.classification.value,
            to_micros(record.generated_at),
            to_micros(record.data_cutoff_at),
            to_micros(record.expires_at),
        )

    def _key_of(self, record: SignalCandidate) -> Cursor:
        return (to_micros(record.generated_at), record.signal_id)

    def insert(self, record: SignalCandidate) -> InsertStatus:
        if type(record) is not SignalCandidate:
            raise TypeError(f"expected SignalCandidate, got {type(record).__name__}")

        def checks() -> None:
            self._require_instrument(record.instrument_id)
            if not self._exists(
                "SELECT 1 FROM strategy_versions WHERE strategy_id = ? AND version_id = ?",
                (record.strategy_id, record.strategy_version_id),
            ):
                raise MissingReferenceError(
                    f"strategy version ({record.strategy_id!r}, "
                    f"{record.strategy_version_id!r}) is not stored"
                )

        return self._insert(
            record, "signal_id = ?", (record.signal_id,), repr(record.signal_id), checks
        )

    def get(self, signal_id: str) -> SignalCandidate | None:
        return self._fetch_one("signal_id = ?", (_identifier("signal_id", signal_id),))

    def list_generated_by(
        self,
        cutoff: datetime,
        *,
        instrument_id: str | None = None,
        strategy_id: str | None = None,
        strategy_version_id: str | None = None,
        limit: int = DEFAULT_PAGE_SIZE,
        cursor: Cursor | None = None,
    ) -> Page[SignalCandidate]:
        """Signals with ``generated_at <= cutoff``, oldest first by ``(generated_at, signal_id)``.

        ``strategy_version_id`` requires ``strategy_id``. Expiry is not applied: expired signals
        remain part of the record; use ``SignalCandidate.is_expired_at`` with an explicit time.
        """
        limit = _check_limit(limit)
        after = _check_cursor(cursor, (int, str))
        if strategy_version_id is not None and strategy_id is None:
            raise ValueError("strategy_version_id requires strategy_id")
        where = ["generated_at_us <= ?"]
        params: list[Any] = [to_micros(require_utc("cutoff", cutoff))]
        if instrument_id is not None:
            where.append("instrument_id = ?")
            params.append(_identifier("instrument_id", instrument_id))
        if strategy_id is not None:
            where.append("strategy_id = ?")
            params.append(_identifier("strategy_id", strategy_id))
        if strategy_version_id is not None:
            where.append("strategy_version_id = ?")
            params.append(_identifier("strategy_version_id", strategy_version_id))
        if after is not None:
            where.append("(generated_at_us, signal_id) > (?, ?)")
            params.extend(after)
        sql = (
            f"SELECT {self._select()} FROM {self._table} WHERE {' AND '.join(where)} "
            "ORDER BY generated_at_us, signal_id LIMIT ?"
        )
        return self._fetch_page(sql, params, limit)


class OutcomeRepository(_Repository[ResearchOutcome]):
    """Append-only store of :class:`ResearchOutcome` records keyed by ``outcome_id``.

    The linked signal must be stored (:class:`MissingReferenceError`) and ``evaluated_at`` must
    not precede the signal's ``generated_at`` (:class:`ConsistencyError`). A signal may have any
    number of outcomes; a correction is simply another outcome with a new ``outcome_id``.
    """

    _table = "signal_outcomes"
    _columns = ("outcome_id", "signal_id", "evaluated_at_us", "status")
    _record_type = ResearchOutcome

    def _values(self, record: ResearchOutcome) -> tuple[Any, ...]:
        return (
            record.outcome_id,
            record.signal_id,
            to_micros(record.evaluated_at),
            record.status.value,
        )

    def _key_of(self, record: ResearchOutcome) -> Cursor:
        return (to_micros(record.evaluated_at), record.outcome_id)

    def insert(self, record: ResearchOutcome) -> InsertStatus:
        if type(record) is not ResearchOutcome:
            raise TypeError(f"expected ResearchOutcome, got {type(record).__name__}")

        def checks() -> None:
            row = self._db._execute(
                "SELECT generated_at_us FROM signals WHERE signal_id = ?", (record.signal_id,)
            ).fetchone()
            if row is None:
                raise MissingReferenceError(f"signal {record.signal_id!r} is not stored")
            if to_micros(record.evaluated_at) < row[0]:
                raise ConsistencyError(
                    f"outcome {record.outcome_id!r} is evaluated before signal "
                    f"{record.signal_id!r} was generated"
                )

        return self._insert(
            record, "outcome_id = ?", (record.outcome_id,), repr(record.outcome_id), checks
        )

    def get(self, outcome_id: str) -> ResearchOutcome | None:
        return self._fetch_one("outcome_id = ?", (_identifier("outcome_id", outcome_id),))

    def list_for_signal(
        self,
        signal_id: str,
        *,
        cutoff: datetime | None = None,
        limit: int = DEFAULT_PAGE_SIZE,
        cursor: Cursor | None = None,
    ) -> Page[ResearchOutcome]:
        """Outcomes of one signal, oldest evaluation first by ``(evaluated_at, outcome_id)``,
        optionally only those with ``evaluated_at <= cutoff``."""
        limit = _check_limit(limit)
        after = _check_cursor(cursor, (int, str))
        where = ["signal_id = ?"]
        params: list[Any] = [_identifier("signal_id", signal_id)]
        if cutoff is not None:
            where.append("evaluated_at_us <= ?")
            params.append(to_micros(require_utc("cutoff", cutoff)))
        if after is not None:
            where.append("(evaluated_at_us, outcome_id) > (?, ?)")
            params.extend(after)
        sql = (
            f"SELECT {self._select()} FROM {self._table} WHERE {' AND '.join(where)} "
            "ORDER BY evaluated_at_us, outcome_id LIMIT ?"
        )
        return self._fetch_page(sql, params, limit)


__all__ = ["Database", "OutcomeRepository", "SignalRepository"]
