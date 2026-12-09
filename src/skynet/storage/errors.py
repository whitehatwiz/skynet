"""Exceptions raised by the storage layer.

All storage failures derive from :class:`StorageError`. Argument validation problems (naive
cutoffs, bad limits) are reported with ``ValueError`` / ``ContractValidationError`` instead,
because they are caller mistakes rather than storage conditions.
"""


class StorageError(Exception):
    """Base class for every storage-layer failure."""


class DatabaseNotFoundError(StorageError):
    """``Database.open`` was asked for a file that does not exist (it never creates one)."""


class DatabaseClosedError(StorageError):
    """The database handle has been closed."""


class DatabaseBusyError(StorageError):
    """The database stayed locked for longer than the configured busy timeout."""


class SchemaVersionError(StorageError):
    """The database schema is unsupported: newer, older than required, or not a Skynet database."""


class MigrationError(StorageError):
    """A schema migration failed (and was rolled back) or the migration set is inconsistent."""


class SerializationError(StorageError):
    """A contract value cannot be represented in the stored format."""


class CorruptRecordError(StorageError):
    """A stored record is malformed, inconsistent with its columns, or fails validation."""


class UnsupportedRecordFormatError(CorruptRecordError):
    """A stored record declares a serialization format this code does not understand."""


class ConflictError(StorageError):
    """A different record already exists under the same immutable identity."""


class ConsistencyError(StorageError):
    """A record would violate a cross-record rule (for example overlapping listing intervals)."""


class MissingReferenceError(StorageError):
    """A record refers to an instrument, strategy version or signal that is not stored."""
