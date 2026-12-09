"""Shared fixtures. Databases are always temporary and closed after each test."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from skynet.storage import Database


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "skynet-test.db"


@pytest.fixture
def db(db_path: Path) -> Iterator[Database]:
    database = Database.initialize(db_path)
    try:
        yield database
    finally:
        database.close()
