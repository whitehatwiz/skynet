"""Helpers for storage tests. All records are synthetic; databases live in pytest temp dirs."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from contract_factories import make_instrument, make_strategy
from skynet.storage import (
    Database,
    InstrumentRepository,
    StrategyRepository,
)


def seed_reference_data(db: Database) -> None:
    """Store the default synthetic instrument and strategy used by the factories."""
    InstrumentRepository(db).insert(make_instrument())
    StrategyRepository(db).insert(make_strategy())


@contextmanager
def raw_connection(path: Path, *, foreign_keys: bool = True) -> Iterator[sqlite3.Connection]:
    """A plain sqlite3 connection, standing in for any non-repository writer."""
    connection = sqlite3.connect(path, isolation_level=None)
    connection.execute(f"PRAGMA foreign_keys = {'ON' if foreign_keys else 'OFF'}")
    try:
        yield connection
    finally:
        connection.close()


def table_count(path: Path, table: str) -> int:
    with raw_connection(path) as connection:
        return int(connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0])
