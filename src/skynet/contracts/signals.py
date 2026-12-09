"""Strategy definitions and research-only signal candidates.

Nothing here computes a strategy, evaluates risk, estimates probability or places orders.
"""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, ClassVar

from skynet.contracts.enums import (
    MarketDataField,
    PositionContext,
    ResearchHorizon,
    RiskStatus,
    SignalClassification,
    StrategyValidationStatus,
)
from skynet.contracts.validation import (
    ContractValidationError,
    assign,
    contract_validator,
    optional,
    require_decimal,
    require_enum,
    require_enum_tuple,
    require_identifier,
    require_identifier_tuple,
    require_probability,
    require_text,
    require_utc,
)

ParameterValue = str | int | bool | Decimal


def _canonical_decimal(number: Decimal) -> str:
    """Exact, context-independent canonical text for a finite ``Decimal``.

    Built from ``as_tuple()`` only, so it never rounds and never consults the active Decimal
    context. Trailing zero digits are folded into the exponent, so numerically equal values
    (``1.0``, ``1.00``, ``1E+2`` vs ``100``) share one form. Zero of either sign is ``"0"``.
    Otherwise the text is ``[-]<significant digits>E<exponent>`` (value = digits x 10**exponent),
    so a huge exponent stays a short string rather than being expanded into digits.
    """
    sign, digits, exponent = number.as_tuple()
    text = "".join(map(str, digits))
    significant = text.rstrip("0")
    if not significant:
        return "0"
    exponent += len(text) - len(significant)  # type: ignore[operator]
    return f"{'-' if sign else ''}{significant}E{exponent}"


def _encode_parameter(field: str, value: Any) -> tuple[str, str]:
    """Return an unambiguous ``(type, canonical text)`` pair; floats and None are rejected."""
    if isinstance(value, bool):
        return ("bool", "true" if value else "false")
    if isinstance(value, int):
        try:
            return ("int", str(value))
        except ValueError:  # CPython's int-to-str digit limit
            raise ContractValidationError(field, "integer has too many digits") from None
    if isinstance(value, Decimal):
        return ("decimal", _canonical_decimal(require_decimal(field, value)))
    if isinstance(value, str):
        return ("str", value)
    raise ContractValidationError(
        field, f"must be str, int, bool or Decimal, got {type(value).__name__}"
    )


@dataclass(frozen=True, slots=True)
class StrategyParameters:
    """Immutable, order-independent strategy parameters.

    Build with :meth:`from_mapping`. Entries are stored as a key-sorted tuple of pairs, so the
    object is hashable and cannot be mutated through a retained reference to the source dict.
    Values may be ``str``, ``int``, ``bool`` or ``Decimal`` (floats are rejected as
    non-deterministic). ``fingerprint`` is a SHA-256 of a canonical encoding that keeps value
    types distinct (``1``, ``"1"`` and ``True`` all differ) and treats ``Decimal("1.0")`` and
    ``Decimal("1.00")`` as equal.
    """

    entries: tuple[tuple[str, ParameterValue], ...] = ()

    def __post_init__(self) -> None:
        try:
            if not isinstance(self.entries, tuple | list):
                raise ContractValidationError(
                    "entries", f"must be a tuple of pairs, got {type(self.entries).__name__}"
                )
            pairs: list[tuple[str, ParameterValue]] = []
            for index, pair in enumerate(self.entries):
                if not isinstance(pair, tuple | list) or len(pair) != 2:
                    raise ContractValidationError(
                        f"entries[{index}]", "must be a (key, value) pair"
                    )
                key = require_identifier(f"entries[{index}].key", pair[0])
                _encode_parameter(f"parameters[{key}]", pair[1])
                pairs.append((key, pair[1]))
            keys = [k for k, _ in pairs]
            if len(set(keys)) != len(keys):
                raise ContractValidationError("entries", "duplicate parameter key")
        except ContractValidationError as exc:
            raise ContractValidationError(f"StrategyParameters.{exc.field}", exc.problem) from None
        assign(self, "entries", tuple(sorted(pairs, key=lambda kv: kv[0])))

    @classmethod
    def from_mapping(cls, values: Mapping[str, ParameterValue]) -> "StrategyParameters":
        if not isinstance(values, Mapping):
            raise ContractValidationError(
                "StrategyParameters.values", f"must be a Mapping, got {type(values).__name__}"
            )
        return cls(entries=tuple(values.items()))

    def as_dict(self) -> dict[str, ParameterValue]:
        """A fresh copy; mutating it does not affect this object."""
        return dict(self.entries)

    @property
    def fingerprint(self) -> str:
        payload = [[key, *_encode_parameter(key, value)] for key, value in self.entries]
        return _sha256(payload)


def _sha256(payload: Any) -> str:
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return "sha256:" + hashlib.sha256(text.encode("ascii")).hexdigest()


_VALIDATED = frozenset(
    {StrategyValidationStatus.HISTORICALLY_VALIDATED, StrategyValidationStatus.PAPER_VALIDATED}
)


@dataclass(frozen=True, slots=True, kw_only=True)
class StrategyVersion:
    """An immutable strategy definition and its validation status.

    ``(strategy_id, version_id)`` is the identity (:attr:`identity_key`). Changing parameters,
    required fields or horizon must mean a new ``version_id``; compare
    :attr:`definition_fingerprint` to detect a different definition reusing an existing key.
    The fingerprint excludes ``validation_status``, because status is evidence about a
    definition, not part of it. Update status by creating a new record
    (``dataclasses.replace``), which is re-validated.

    ``validation_status`` defaults to ``UNVALIDATED``; the contract never promotes a version.
    ``HISTORICALLY_VALIDATED`` and ``PAPER_VALIDATED`` require at least one entry in
    ``validation_evidence_refs`` (opaque references to independently reviewed evidence; none are
    generated here). Neither status authorizes real-money trading: validation is a research
    gate only, and real trading remains disabled and out of scope.
    """

    strategy_id: str
    version_id: str
    required_fields: tuple[MarketDataField, ...]
    horizon: ResearchHorizon
    parameters: StrategyParameters
    validation_status: StrategyValidationStatus = StrategyValidationStatus.UNVALIDATED
    validation_evidence_refs: tuple[str, ...] = ()

    @contract_validator("StrategyVersion")
    def __post_init__(self) -> None:
        assign(self, "strategy_id", require_identifier("strategy_id", self.strategy_id))
        assign(self, "version_id", require_identifier("version_id", self.version_id))
        assign(
            self,
            "required_fields",
            require_enum_tuple(
                "required_fields", MarketDataField, self.required_fields, allow_empty=False
            ),
        )
        assign(self, "horizon", require_enum("horizon", ResearchHorizon, self.horizon))
        if not isinstance(self.parameters, StrategyParameters):
            raise ContractValidationError(
                "parameters",
                "must be a StrategyParameters (use StrategyParameters.from_mapping)",
            )
        status = require_enum("validation_status", StrategyValidationStatus, self.validation_status)
        refs = require_identifier_tuple("validation_evidence_refs", self.validation_evidence_refs)
        assign(self, "validation_status", status)
        assign(self, "validation_evidence_refs", refs)
        if status in _VALIDATED and not refs:
            raise ContractValidationError(
                "validation_evidence_refs", f"required when status is {status.name}"
            )

    @property
    def identity_key(self) -> tuple[str, str]:
        return (self.strategy_id, self.version_id)

    @property
    def parameter_fingerprint(self) -> str:
        return self.parameters.fingerprint

    @property
    def definition_fingerprint(self) -> str:
        return _sha256(
            {
                "strategy_id": self.strategy_id,
                "version_id": self.version_id,
                "required_fields": sorted(f.value for f in self.required_fields),
                "horizon": self.horizon.value,
                "parameters": self.parameters.fingerprint,
            }
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class SignalCandidate:
    """A research or paper-trading candidate. It is never an executable order.

    There is deliberately no quantity, price, side, order type or account field, and
    ``is_executable`` is always ``False``. A ``BUY_CANDIDATE`` does not create a position; the
    contract is long-only with no short selling or derivatives.

    Times (all UTC): ``data_cutoff_at <= generated_at < expires_at``. ``data_cutoff_at`` is the
    latest data the candidate may have used. :meth:`is_expired_at` takes an explicit evaluation
    time and the instant ``expires_at`` itself already counts as expired.

    Rules (enforced): ``EXIT_CANDIDATE`` requires ``position_context == LONG_POSITION``;
    ``BUY_CANDIDATE`` requires an ``invalidation_condition`` (optional for other
    classifications); every signal needs a ``rationale``. ``HOLD`` has no position requirement.

    Risk: ``risk_status`` defaults to ``NOT_EVALUATED``. Only ``CLEARED`` counts as cleared
    (:attr:`is_risk_cleared`); ``NOT_EVALUATED``, ``UNKNOWN`` and ``REJECTED`` never do.
    ``REJECTED`` requires ``risk_reason``. This contract does not evaluate risk; ``CLEARED``
    must only be set by a future deterministic risk gate.

    Probability: ``None`` by default. If given it must be a finite ``Decimal`` (or ``int``) in
    [0, 1] together with ``calibration_ref``, an opaque reference to calibration evidence that
    must already exist. ``calibration_ref`` without a probability is rejected. Skynet does not
    generate probabilities or calibration evidence.
    """

    is_executable: ClassVar[bool] = False

    signal_id: str
    instrument_id: str
    strategy_id: str
    strategy_version_id: str
    classification: SignalClassification
    horizon: ResearchHorizon
    generated_at: datetime
    data_cutoff_at: datetime
    expires_at: datetime
    position_context: PositionContext
    rationale: str
    invalidation_condition: str | None = None
    evidence_refs: tuple[str, ...] = ()
    risk_status: RiskStatus = RiskStatus.NOT_EVALUATED
    risk_reason: str | None = None
    probability: Decimal | None = None
    calibration_ref: str | None = None

    @contract_validator("SignalCandidate")
    def __post_init__(self) -> None:
        assign(self, "signal_id", require_identifier("signal_id", self.signal_id))
        assign(self, "instrument_id", require_identifier("instrument_id", self.instrument_id))
        assign(self, "strategy_id", require_identifier("strategy_id", self.strategy_id))
        assign(
            self,
            "strategy_version_id",
            require_identifier("strategy_version_id", self.strategy_version_id),
        )
        classification = require_enum("classification", SignalClassification, self.classification)
        assign(self, "classification", classification)
        assign(self, "horizon", require_enum("horizon", ResearchHorizon, self.horizon))
        generated = require_utc("generated_at", self.generated_at)
        cutoff = require_utc("data_cutoff_at", self.data_cutoff_at)
        expires = require_utc("expires_at", self.expires_at)
        if cutoff > generated:
            raise ContractValidationError("data_cutoff_at", "must not be after generated_at")
        if not expires > generated:
            raise ContractValidationError("expires_at", "must be after generated_at")
        assign(self, "generated_at", generated)
        assign(self, "data_cutoff_at", cutoff)
        assign(self, "expires_at", expires)
        position = require_enum("position_context", PositionContext, self.position_context)
        assign(self, "position_context", position)
        if (
            classification is SignalClassification.EXIT_CANDIDATE
            and position is not PositionContext.LONG_POSITION
        ):
            raise ContractValidationError(
                "position_context", "EXIT_CANDIDATE requires an existing LONG_POSITION"
            )
        assign(self, "rationale", require_text("rationale", self.rationale))
        invalidation = optional(require_text, "invalidation_condition", self.invalidation_condition)
        if classification is SignalClassification.BUY_CANDIDATE and invalidation is None:
            raise ContractValidationError("invalidation_condition", "required for BUY_CANDIDATE")
        assign(self, "invalidation_condition", invalidation)
        assign(self, "evidence_refs", require_identifier_tuple("evidence_refs", self.evidence_refs))
        risk = require_enum("risk_status", RiskStatus, self.risk_status)
        risk_reason = optional(require_text, "risk_reason", self.risk_reason)
        if risk is RiskStatus.REJECTED and risk_reason is None:
            raise ContractValidationError("risk_reason", "required when risk_status is REJECTED")
        assign(self, "risk_status", risk)
        assign(self, "risk_reason", risk_reason)
        probability = optional(require_probability, "probability", self.probability)
        calibration = optional(require_identifier, "calibration_ref", self.calibration_ref)
        if probability is not None and calibration is None:
            raise ContractValidationError(
                "calibration_ref", "required when probability is supplied"
            )
        if probability is None and calibration is not None:
            raise ContractValidationError(
                "calibration_ref", "must be None when no probability is supplied"
            )
        assign(self, "probability", probability)
        assign(self, "calibration_ref", calibration)

    @property
    def is_risk_cleared(self) -> bool:
        return self.risk_status is RiskStatus.CLEARED

    def is_expired_at(self, evaluation_time: datetime) -> bool:
        """True when ``evaluation_time >= expires_at``. Uses no system clock."""
        return require_utc("evaluation_time", evaluation_time) >= self.expires_at
