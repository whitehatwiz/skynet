"""Research outcome record: a descriptive, append-only evaluation of one stored signal.

This is deliberately *not* a trading result. There are no fills, prices, quantities, profit or
loss figures, fees or portfolio effects. An outcome only says how a researcher or a future
deterministic evaluator classified a signal at a stated time, with optional notes and one
opaque evidence reference.

Several evaluations of one signal, and corrections of earlier ones, are separate records with
their own ``outcome_id``; stored outcomes are never edited.
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from skynet.contracts.validation import (
    assign,
    contract_validator,
    optional,
    require_enum,
    require_identifier,
    require_text,
    require_utc,
)


class OutcomeStatus(StrEnum):
    """Descriptive research classification of a signal. None of these is a trade result."""

    SUPPORTED = "SUPPORTED"  # later evidence was consistent with the signal's rationale
    NOT_SUPPORTED = "NOT_SUPPORTED"  # later evidence contradicted the signal's rationale
    INCONCLUSIVE = "INCONCLUSIVE"  # evidence did not settle the question
    INVALIDATED = "INVALIDATED"  # the signal's stated invalidation condition occurred
    EXPIRED = "EXPIRED"  # the signal expired without a classification either way
    DATA_UNAVAILABLE = "DATA_UNAVAILABLE"  # the data needed to evaluate was not available


@dataclass(frozen=True, slots=True, kw_only=True)
class ResearchOutcome:
    """One immutable evaluation of one signal.

    ``(outcome_id)`` is the identity. ``evaluated_at`` is an explicit UTC time supplied by the
    caller (never the system clock); the ledger requires it not to precede the signal's
    ``generated_at``. ``notes`` and ``evidence_ref`` are optional; ``None`` means not supplied.
    """

    outcome_id: str
    signal_id: str
    evaluated_at: datetime
    status: OutcomeStatus
    notes: str | None = None
    evidence_ref: str | None = None

    @contract_validator("ResearchOutcome")
    def __post_init__(self) -> None:
        assign(self, "outcome_id", require_identifier("outcome_id", self.outcome_id))
        assign(self, "signal_id", require_identifier("signal_id", self.signal_id))
        assign(self, "evaluated_at", require_utc("evaluated_at", self.evaluated_at))
        assign(self, "status", require_enum("status", OutcomeStatus, self.status))
        assign(self, "notes", optional(require_text, "notes", self.notes))
        assign(
            self, "evidence_ref", optional(require_identifier, "evidence_ref", self.evidence_ref)
        )

    @property
    def identity_key(self) -> tuple[str]:
        return (self.outcome_id,)
