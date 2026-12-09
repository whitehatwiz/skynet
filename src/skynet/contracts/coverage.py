"""Per-instrument observation coverage record."""

from dataclasses import dataclass
from datetime import datetime

from skynet.contracts.enums import CoverageReason, CoverageStatus
from skynet.contracts.validation import (
    ContractValidationError,
    assign,
    contract_validator,
    optional,
    require_enum,
    require_enum_tuple,
    require_identifier,
    require_utc,
)

_R = CoverageReason
_REASONS_BY_STATUS: dict[CoverageStatus, frozenset[CoverageReason]] = {
    CoverageStatus.FRESH: frozenset(),
    CoverageStatus.MISSING: frozenset({_R.NO_OBSERVATIONS, _R.SUBSCRIPTION_NOT_ESTABLISHED}),
    CoverageStatus.STALE: frozenset({_R.STALE_EVENT_TIME, _R.STALE_RECEIPT_TIME}),
    CoverageStatus.UNSUPPORTED: frozenset(
        {_R.UNSUPPORTED_INSTRUMENT, _R.UNSUPPORTED_FIELD, _R.NOT_ENTITLED}
    ),
    CoverageStatus.DEGRADED: frozenset(
        {
            _R.SEQUENCE_GAP,
            _R.DATA_QUALITY_FLAGGED,
            _R.PARTIAL_FIELDS,
            _R.MISSING_EVENT_TIMESTAMPS,
            _R.RECONNECT_UNRECONCILED,
        }
    ),
}


@dataclass(frozen=True, slots=True, kw_only=True)
class Coverage:
    """What was observed for one instrument from one source, as assessed at ``assessed_at``.

    This is a *record of an assessment someone else made*; the contract computes nothing. It
    defines no freshness threshold, runs no monitor and says nothing about whether a provider or
    feed is operational: ``FRESH`` only states that the assessor judged the observations current.

    ``last_event_at`` / ``last_receipt_at`` are ``None`` when never observed (or, for the event
    time, when the source supplied none). Neither may be later than ``assessed_at``. They are
    independent summaries: the contract does not guarantee that they describe the same
    observation, so no ordering between them is enforced.

    Status consistency (enforced):

    * ``FRESH``: no reasons, and **both** ``last_event_at`` and ``last_receipt_at`` known.
      Missing data is never fresh; a receipt without a known source event time is not FRESH
      (use ``DEGRADED`` with ``MISSING_EVENT_TIMESTAMPS``).
    * ``MISSING``: no observation at all (both timestamps ``None``) and at least one MISSING reason.
    * ``STALE``: something was observed and at least one STALE reason; ``STALE_EVENT_TIME``
      requires ``last_event_at`` and ``STALE_RECEIPT_TIME`` requires ``last_receipt_at``.
    * ``UNSUPPORTED`` / ``DEGRADED``: at least one reason from that status's own group.

    Every reason must belong to the group of the record's status. The groups are listed beside
    the members of :class:`~skynet.contracts.enums.CoverageReason`.
    """

    instrument_id: str
    source_id: str
    assessed_at: datetime
    last_event_at: datetime | None
    last_receipt_at: datetime | None
    status: CoverageStatus
    reasons: tuple[CoverageReason, ...] = ()

    @contract_validator("Coverage")
    def __post_init__(self) -> None:
        assign(self, "instrument_id", require_identifier("instrument_id", self.instrument_id))
        assign(self, "source_id", require_identifier("source_id", self.source_id))
        assessed = require_utc("assessed_at", self.assessed_at)
        event = optional(require_utc, "last_event_at", self.last_event_at)
        receipt = optional(require_utc, "last_receipt_at", self.last_receipt_at)
        for name, stamp in (("last_event_at", event), ("last_receipt_at", receipt)):
            if stamp is not None and stamp > assessed:
                raise ContractValidationError(name, "must not be later than assessed_at")
        status = require_enum("status", CoverageStatus, self.status)
        reasons = require_enum_tuple("reasons", CoverageReason, self.reasons, allow_empty=True)
        assign(self, "assessed_at", assessed)
        assign(self, "last_event_at", event)
        assign(self, "last_receipt_at", receipt)
        assign(self, "status", status)
        assign(self, "reasons", reasons)

        allowed = _REASONS_BY_STATUS[status]
        if status is CoverageStatus.FRESH:
            if reasons:
                raise ContractValidationError("reasons", "must be empty when status is FRESH")
            if receipt is None:
                raise ContractValidationError(
                    "last_receipt_at", "FRESH requires an observation (last_receipt_at)"
                )
            if event is None:
                raise ContractValidationError(
                    "last_event_at",
                    "FRESH requires a known source event time; use DEGRADED with "
                    "MISSING_EVENT_TIMESTAMPS when it is unavailable",
                )
            return
        if not reasons:
            raise ContractValidationError("reasons", f"required when status is {status.name}")
        stray = [r.name for r in reasons if r not in allowed]
        if stray:
            raise ContractValidationError(
                "reasons", f"{', '.join(stray)} not valid for status {status.name}"
            )
        observed = event is not None or receipt is not None
        if status is CoverageStatus.MISSING and observed:
            raise ContractValidationError(
                "status", "MISSING means nothing was observed, but a timestamp is set"
            )
        if status is CoverageStatus.STALE and not observed:
            raise ContractValidationError(
                "status", "STALE requires a prior observation; use MISSING when none exists"
            )
        if CoverageReason.STALE_EVENT_TIME in reasons and event is None:
            raise ContractValidationError(
                "reasons", "STALE_EVENT_TIME requires last_event_at to be known"
            )
        if CoverageReason.STALE_RECEIPT_TIME in reasons and receipt is None:
            raise ContractValidationError(
                "reasons", "STALE_RECEIPT_TIME requires last_receipt_at to be known"
            )
