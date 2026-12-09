# Local SQLite persistence and decision ledger (SKY-001C)

Status: implemented in `src/skynet/storage/`; verified only by synthetic unit tests on temporary databases. No feed, strategy, risk engine, replay engine or order component exists. Nothing here shows that any stored observation is real, correct, complete or live. Real-money trading remains disabled.

Standard-library `sqlite3` only. No ORM, no new dependency. Requires SQLite 3.37 or newer (`STRICT` tables; this also covers the row-value comparisons used for pagination). The check happens when a database is opened.

## Modules

| Module | Role |
|---|---|
| `database.py` | `Database`: owns one connection; `initialize`, `open`, `close`, `transaction`. |
| `migrations.py` | Versioned schema, migration runner, schema verification. |
| `codec.py` | Deterministic serialization of the contract families. |
| `repositories.py` | Insert and point-in-time retrieval for instruments, market updates, bars, coverage and strategy versions. |
| `ledger.py` | Append-only signal and outcome repositories. |
| `outcomes.py` | `ResearchOutcome` and `OutcomeStatus` (a small contract defined beside the ledger, so the baseline `skynet.contracts` package is unchanged). |
| `errors.py` | `StorageError` hierarchy. |

```python
from skynet.storage import Database, InstrumentRepository, SignalRepository

with Database.initialize("data/skynet.db") as db:        # creates/migrates; never resets
    InstrumentRepository(db).insert(instrument)           # INSERTED or UNCHANGED, or raises
    page = SignalRepository(db).list_generated_by(cutoff, limit=500)
```

## Database lifecycle

* `Database.initialize(path, *, busy_timeout_ms=5000, wal=True, migrations=MIGRATIONS)` creates the file if absent and migrates to the latest schema. It is idempotent. The parent directory must already exist (it is never created).
* `Database.open(path)` opens an **existing** file and requires the schema to be exactly the supported version. It never creates a file and never migrates. An older schema raises `SchemaVersionError` (call `initialize`); a newer one raises `SchemaVersionError` and the file is left untouched.
* `":memory:"` is accepted by `initialize` only (a private, throw-away database; it cannot be reopened).
* A `Database` owns its connection. Close it with `close()` or a `with` block; `close()` is idempotent, rolls back any uncommitted work and later calls raise `DatabaseClosedError`. A handle belongs to the thread that created it (the `sqlite3` default); other threads or processes open their own handle on the same file.
* The database path is configurable by the caller. No default location is defined and no database file is part of the source tree (`*.db`, `*.sqlite`, `*.sqlite3` are git-ignored).
* An existing file that is not a SQLite database, or a SQLite file that holds other tables but no Skynet schema, is **refused untouched** (`StorageError` / `SchemaVersionError`). Skynet never adopts, resets or deletes an existing database. An empty (zero-byte) file is treated as new. "Refused untouched" is literal: the file's bytes, its journal mode and the surrounding directory are unchanged (see *Initialization order* below).

### Connection settings (every connection)

| Setting | Value |
|---|---|
| `foreign_keys` | `ON`, verified after setting (otherwise the open fails). |
| `busy_timeout` | `busy_timeout_ms` (default 5000, allowed 0 to 60000). A write that cannot get the lock in time raises `DatabaseBusyError`. |
| `synchronous` | `FULL`. |
| Transactions | The `sqlite3` module runs in autocommit mode (`isolation_level=None`); every write is an explicit `BEGIN IMMEDIATE`. |
| Journal mode | WAL requested at `initialize` for file databases. `Database.journal_mode` reports what SQLite actually granted. |

### Initialization order

`Database.initialize` performs persistent changes only after the database has been accepted:

1. Validate the migration set (`validate_migrations`: non-empty, versions `1..n`, each with a name and a non-empty tuple of statement strings). This happens before any file is created or opened, so an invalid set creates nothing and takes precedence over every database check.
2. Open the connection and apply non-persistent settings (busy timeout, foreign keys, synchronous).
3. **Read-only preflight** (`preflight`), inside one read transaction so the checks see a single consistent state: the database must be brand new (version 0, application id 0, no objects) or a Skynet database (application id `SKYN`) whose version is not newer than this code and whose recorded migration history matches it. A foreign database, a newer schema or an altered history raises `SchemaVersionError` here.
4. Only then request WAL (a persistent change to the file header).
5. Run the pending migrations, each in its own transaction (which repeats the preflight under the write lock).

Consequence: a database that `initialize` rejects for ownership, schema version or migration history is byte-identical afterwards, still in its original journal mode, with no `-wal`/`-shm` files created. A valid Skynet database in `delete` mode is converted to WAL by `initialize` (unless `wal=False`); that is intended and happens only after validation. A migration whose statements fail at run time is rolled back, but a new empty file may already have been switched to WAL by then. A file that is not a SQLite database is rejected on first read and never written. The checks are read-only, so concurrent initializers do not interfere; the preflight's single read snapshot is what keeps a half-finished initialization by another connection from making a new database look foreign.

**WAL behaviour.** WAL is requested only for file-backed databases at initialization, after the checks above, and is skipped when the file is already in WAL mode. It is not assumed to work everywhere: SQLite keeps the existing mode if it cannot switch (for example on some network or virtual filesystems), and in-memory databases report `memory`. `Database.journal_mode` always reflects the actual mode; `wal=False` keeps the default rollback journal (`delete`). Switching to WAL needs an exclusive lock and can fail immediately with "locked" rather than waiting, so `initialize` retries it within the busy-timeout budget. WAL leaves `-wal` and `-shm` side files beside the database while it is open; copy or move the database only after every handle is closed. Tested here only on a local Windows temporary directory; behaviour on other filesystems is untested.

## Schema and migrations

Schema version is kept in two places and cross-checked on every open:

* `PRAGMA user_version` (the version number);
* the `schema_migrations(version, name, checksum)` table, where `checksum` is the SHA-256 of the migration's statements.

`PRAGMA application_id` is set to `0x534B594E` ("SKYN") so a foreign database is never mistaken for a Skynet one. An altered, missing or unknown migration record makes `open`/`initialize` fail with `SchemaVersionError`.

Each migration runs in its own `BEGIN IMMEDIATE` transaction and is a list of single statements (never `executescript`, which commits implicitly). If any statement fails the migration is rolled back completely, including its `user_version` and history row, and `MigrationError` is raised. Earlier migrations stay applied, so the database is always at a consistent version. Concurrent initializers are serialized by the write lock; whichever waits re-reads the version and skips work already done. Migration versions must run `1..n` without gaps; the whole set is validated before any database is touched.

### Version 1 tables

| Table | Key | Purpose |
|---|---|---|
| `listings` | `instrument_id` (also `UNIQUE(instrument_id, exchange)`) | One row per exchange listing; pins the exchange. |
| `instrument_records` | `(instrument_id, valid_from_us)` | Instrument records; FK `(instrument_id, exchange)` to `listings`. |
| `market_updates` | `(source_id, update_id)` | Market updates; FK `instrument_id`. |
| `bars` | `(source_id, bar_id, revision)` | One row per bar revision; FK `instrument_id`. |
| `coverage_observations` | `(instrument_id, source_id, assessed_at_us)` | Coverage assessments; FK `instrument_id`. |
| `strategy_versions` | `(strategy_id, version_id)` | Strategy definitions. |
| `signals` | `signal_id` | Signals; FK `instrument_id`, FK `(strategy_id, strategy_version_id)`. |
| `signal_outcomes` | `outcome_id` | Outcomes; FK `signal_id`. |

All are `STRICT` tables. Each holds the key and query columns plus `format_version` and `payload` (the canonical serialized record, below). Times are stored as integer microseconds since the Unix epoch (UTC), so ordering and range comparison are exact.

### Indexes and query behaviour

| Index | Serves |
|---|---|
| `instrument_records (exchange, trading_symbol, valid_from_us)` | symbol-in-use check. The primary key serves `get_listing_at` and `list_history`. |
| `market_updates (instrument_id, received_at_us, source_id, update_id)` | `list_received_by` (range scan in output order). |
| `bars (instrument_id, interval_start_us, source_id, bar_id, revision)` | `list_available_by`; the primary key serves the per-bar "latest revision known by cutoff" subquery and `list_revisions`. |
| `coverage_observations (instrument_id, assessed_at_us, source_id)` | `list_assessed_by`; the primary key serves `latest_assessed_by`. |
| `signals (generated_at_us, signal_id)`, `(instrument_id, generated_at_us, signal_id)`, `(strategy_id, strategy_version_id, generated_at_us, signal_id)` | `list_generated_by` with and without filters. |
| `signal_outcomes (signal_id, evaluated_at_us, outcome_id)` | `list_for_signal`. |

`bars` is scanned in `(instrument_id, interval_start)` order and filtered by `available_at`, so a very old cutoff over a long history still walks the instrument's bar index; every query is bounded by `limit`, which is the protection against unbounded memory use. No benchmark of query speed or scale has been measured.

## Serialization format (version 1)

Every stored record's `payload` is canonical JSON: sorted keys, compact separators, ASCII only:

```json
{"data": {...}, "format": 1, "kind": "Bar"}
```

| Value | Representation |
|---|---|
| Timestamp | JSON integer: microseconds since 1970-01-01T00:00:00Z, computed with exact `timedelta` arithmetic (no floats). Decoded values are UTC. Whole `datetime` range (year 1 to 9999) fits in signed 64 bits. Offset-aware inputs are normalized to UTC by the contracts before storage; the original offset is not kept (it is not part of the contract). |
| `Decimal` | The exact `str()` form: sign, every digit and the exponent are preserved, so `1.10`, `1.1` and `1E+2` vs `100` remain distinct representations. Independent of the active `decimal` context (string construction is exact; decoding also guards against a context that would turn bad text into NaN). |
| Enum | Member value string. |
| Missing value | JSON `null`. Distinct from `0`, `false` and `""`. |
| Integers | JSON integers within signed 64 bits. |
| Tuples | JSON arrays; order preserved (so reordered `quality_reasons` is a different record). |
| Strategy parameters | Array of `{"k": key, "t": "bool" \| "int" \| "decimal" \| "str", "v": value}`, already key-sorted. `bool` is a JSON boolean; `int` is decimal text; `decimal` is `Decimal` text; `str` is a string. `1`, `"1"`, `True`, `Decimal(1)` and `Decimal("1.0")` therefore encode differently. |

### Supported value ranges

* Integer fields (volume, sequence, revision, quantities): 0 to 2^63-1 (contracts are non-negative); decoder accepts the signed 64-bit range then the contract validates its own minimum. A larger value raises `SerializationError`.
* `Decimal` text: at most 512 characters (about 500 significant digits). Larger values raise `SerializationError` on write. The exponent text must be an explicit sign plus digits. NaN and infinity are never storable (contracts reject them).
* Integer strategy parameters: at most 1000 digits.
* Identifiers and free text keep the contract limits (128 and 2000 characters). Free text is stored only inside the ASCII-escaped payload.
* Timestamps: any timezone-aware `datetime` the contracts accept.

### Decoding is strict

`decode` never executes anything (no pickle, no eval). It parses JSON rejecting floats, `NaN`/`Infinity` and duplicate keys; requires the exact envelope and exact key set; checks the type of every value (a JSON `true` is not an integer); requires canonical `Decimal` and integer text; rebuilds the record through the validating contract constructor; then **re-encodes it and requires the result to equal the stored text**. Anything else raises `CorruptRecordError` (`UnsupportedRecordFormatError` for another format version). Repositories additionally compare the key columns with the decoded record, so a row whose columns and payload disagree is reported, not returned.

## Identity and conflict semantics

Each `insert` returns `InsertStatus.INSERTED` (new) or `InsertStatus.UNCHANGED` (an identical record is already stored; nothing written), or raises:

* `ConflictError`: a *different* record already holds the same immutable identity (compared byte for byte on the canonical payload, so `Decimal("1.10")` versus `Decimal("1.1")` conflicts);
* `ConsistencyError`: a cross-record rule would be violated;
* `MissingReferenceError`: a referenced record is not stored.

No repository has an update, delete, replace or upsert operation and no SQL uses `INSERT OR REPLACE`, `OR IGNORE` or `ON CONFLICT`.

| Family | Identity | Extra rules enforced |
|---|---|---|
| Instrument | `(instrument_id, listing_valid_from)` | One `instrument_id` has one exchange (`listings`). Validity intervals of one id must not overlap (half-open; adjacent is allowed; open-ended extends to infinity). Two different **known** ISINs or company ids under one id are refused (`None` is compatible with anything). A symbol (`exchange`, `trading_symbol`) cannot be held by two ids at once; reuse after the earlier holder's interval ends is allowed. These mirror `validate_instrument_registry`. |
| MarketUpdate | `(source_id, update_id)` | `instrument_id` must be stored. |
| Bar | `(source_id, bar_id, revision)` | Instrument must be stored. All revisions of one `(source_id, bar_id)` must have the same instrument and interval. Revisions are never overwritten and need not be consecutive. |
| Coverage | `(instrument_id, source_id, assessed_at)` | Instrument must be stored. History is kept: later assessments append; two different verdicts for the same instant conflict. (The contract defines no identity key; this one is a storage decision.) |
| StrategyVersion | `(strategy_id, version_id)` | Any difference, definition **or** validation status, under an existing key is a `ConflictError`. |
| SignalCandidate | `signal_id` | Instrument and `(strategy_id, strategy_version_id)` must be stored. |
| ResearchOutcome | `outcome_id` | Signal must be stored; `evaluated_at >= signal.generated_at`. |

**Strategy validation status.** Rejecting a changed record under the same strategy/version identity is deliberate for this task. Append-only validation-status transitions (for example an events table keyed by strategy version) are **future work**; until then a status change needs a new `version_id`. Strategy history is never rewritten.

**Instrument records carry valid time only.** There is no "recorded at" for an instrument record, so a record inserted later that describes an earlier interval is visible to queries about that earlier time. Corporate-action and security-identity reconciliation remain future work, as stated in `docs/contracts.md`.

## Transaction boundaries

* Every `insert` is exactly one `BEGIN IMMEDIATE` transaction containing the identity check, all reference/consistency checks and the write(s) (for instruments, also the `listings` row). Any exception rolls the whole transaction back; a refused instrument leaves no `listings` row.
* `BEGIN IMMEDIATE` takes the write lock before the first check, so two connections cannot interleave a check and a write. The database also enforces the same rules itself (primary keys, foreign keys, and `BEFORE INSERT` triggers for overlap, symbol, ISIN/company, bar-revision and outcome-time rules), so a writer that bypasses the repositories cannot violate them either, provided it enables foreign keys.
* `Database.transaction()` lets a caller group several inserts atomically. Blocks nest as savepoints: an exception in an inner block rolls back only that block; an exception reaching the outer block rolls back everything.
* Reads are single statements; a paginated read is not one snapshot across pages. Restarts are safe: an uncommitted or killed writer leaves only committed data (tested by closing mid-transaction and by terminating a subprocess mid-transaction).

## Point-in-time retrieval

All cutoffs are explicit timezone-aware datetimes and **inclusive**; a naive datetime raises `ContractValidationError`. No query reads the system clock. All list queries take `limit` (1 to 10,000, default 1,000) and return a `Page(items, next_cursor)`; pass `next_cursor` back as `cursor=` to continue strictly after the last item. Ordering is deterministic and uses SQLite's byte-wise text comparison.

| Query | Meaning | Order |
|---|---|---|
| `InstrumentRepository.get_listing_at(instrument_id, at)` | The record with `from <= at < to`. | n/a |
| `InstrumentRepository.list_history(instrument_id)` | All records of one listing. | `valid_from` |
| `MarketUpdateRepository.list_received_by(instrument_id, cutoff, source_id=None)` | `received_at <= cutoff`. `event_timestamp` is ignored: an update stamped earlier but received later is excluded. | `(received_at, source_id, update_id)` |
| `BarRepository.list_available_by(instrument_id, cutoff, source_id=None, completed_only=True)` | For each bar, the highest revision with `available_at <= cutoff`. With `completed_only` only `COMPLETE` revisions count, so an unfinished interval is absent rather than shown as final, and a later partial revision never replaces an earlier complete one. `completed_only=False` returns the latest revision of any status. | `(interval_start, source_id, bar_id)` |
| `BarRepository.list_revisions(source_id, bar_id, cutoff=None)` | Stored revisions (including `INCOMPLETE`), optionally known by `cutoff`. | `revision` |
| `CoverageRepository.latest_assessed_by(instrument_id, source_id, cutoff)` / `list_assessed_by(...)` | `assessed_at <= cutoff`. | `(assessed_at, source_id)` |
| `SignalRepository.list_generated_by(cutoff, instrument_id=None, strategy_id=None, strategy_version_id=None)` | `generated_at <= cutoff`. Expiry is not a visibility rule; use `SignalCandidate.is_expired_at` with an explicit time. | `(generated_at, signal_id)` |
| `OutcomeRepository.list_for_signal(signal_id, cutoff=None)` | Outcomes, optionally `evaluated_at <= cutoff`. | `(evaluated_at, outcome_id)` |

"Latest revision" means the highest `revision` number among those known by the cutoff. The contracts do not require a later revision to be available later, and this layer does not either.

## Decision ledger

`SignalRepository` and `OutcomeRepository` are insert-and-read only. A `ResearchOutcome` has `outcome_id`, `signal_id`, `evaluated_at` (explicit, UTC), `status` (`SUPPORTED`, `NOT_SUPPORTED`, `INCONCLUSIVE`, `INVALIDATED`, `EXPIRED`, `DATA_UNAVAILABLE`), optional `notes` (non-blank text) and optional `evidence_ref` (opaque identifier). It is descriptive and research-only: no fills, prices, quantities, profit or loss, fees, brokerage or portfolio accounting. A re-evaluation or correction is a separate outcome with a new `outcome_id`; stored outcomes are never edited, and there is no link field marking one as superseding another (mention the earlier id in `notes` if needed).

### Append-only guarantees and limits

Every table has triggers rejecting `UPDATE`, `DELETE` and any insert whose key already exists (which also stops `INSERT OR REPLACE` / `OR IGNORE` regardless of `recursive_triggers`). Tests confirm this from a separate plain `sqlite3` connection.

These controls protect against **accidental application writes**. They do **not** protect against a malicious or careless administrator: anyone with filesystem or schema access can drop the triggers, edit or replace the file, or open it with foreign keys off. There is no encryption, signing or hash chain, so tampering is not provably detectable. The one partial safeguard is that reads re-validate and cross-check every row, so many out-of-band edits surface as `CorruptRecordError`.

## Security notes

* Every value is a bound parameter. SQL text is built only from module constants (table, column and clause fragments); `Database._execute` is package-internal and no repository exposes SQL execution.
* Identifiers are validated by the contracts' rules before use as parameters; hostile text (quotes, semicolons, SQL fragments) is stored and matched as plain data (tested).
* The package imports no network, subprocess, pickle or credential facilities and stores no secrets. It stores whatever contract records it is given; supplying real or restricted market data is the caller's responsibility and outside this task.
* No encryption, remote database or enterprise infrastructure is provided.

## Limitations and future work

* No benchmarks, retention, compaction, backup or vacuum policy.
* Append-only validation-status transitions for strategies (rejected as conflicts today).
* Corporate-action and security-identity reconciliation; instrument transaction-time (recorded-at) history.
* The serialization guarantees apply to format version 1 only; a future format version needs an explicit read migration, and old readers reject it.
* Verified on Windows with Python 3.12 and SQLite 3.54 only; other platforms are untested here.
