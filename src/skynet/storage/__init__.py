"""Local SQLite persistence for Skynet's typed contracts and the immutable decision ledger.

Standard-library ``sqlite3`` only. See docs/storage.md. Nothing here connects to a feed, broker
or network service, and no real market data is stored by the code itself.
"""

from skynet.storage.codec import FORMAT_VERSION, decode, encode
from skynet.storage.database import Database
from skynet.storage.errors import (
    ConflictError,
    ConsistencyError,
    CorruptRecordError,
    DatabaseBusyError,
    DatabaseClosedError,
    DatabaseNotFoundError,
    MigrationError,
    MissingReferenceError,
    SchemaVersionError,
    SerializationError,
    StorageError,
    UnsupportedRecordFormatError,
)
from skynet.storage.ledger import OutcomeRepository, SignalRepository
from skynet.storage.migrations import LATEST_VERSION, MIGRATIONS, Migration
from skynet.storage.outcomes import OutcomeStatus, ResearchOutcome
from skynet.storage.repositories import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    BarRepository,
    CoverageRepository,
    InsertStatus,
    InstrumentRepository,
    MarketUpdateRepository,
    Page,
    StrategyRepository,
)

__all__ = [
    "DEFAULT_PAGE_SIZE",
    "FORMAT_VERSION",
    "LATEST_VERSION",
    "MAX_PAGE_SIZE",
    "MIGRATIONS",
    "BarRepository",
    "ConflictError",
    "ConsistencyError",
    "CorruptRecordError",
    "CoverageRepository",
    "Database",
    "DatabaseBusyError",
    "DatabaseClosedError",
    "DatabaseNotFoundError",
    "InsertStatus",
    "InstrumentRepository",
    "MarketUpdateRepository",
    "Migration",
    "MigrationError",
    "MissingReferenceError",
    "OutcomeRepository",
    "OutcomeStatus",
    "Page",
    "ResearchOutcome",
    "SchemaVersionError",
    "SerializationError",
    "SignalRepository",
    "StorageError",
    "StrategyRepository",
    "UnsupportedRecordFormatError",
    "decode",
    "encode",
]
