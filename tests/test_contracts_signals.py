import dataclasses
from datetime import timedelta
from decimal import ROUND_UP, Decimal, localcontext

import pytest

from contract_factories import IST, T0, make_signal, make_strategy
from skynet.contracts import (
    ContractValidationError,
    MarketDataField,
    PositionContext,
    ResearchHorizon,
    RiskStatus,
    SignalCandidate,
    SignalClassification,
    StrategyParameters,
    StrategyValidationStatus,
    StrategyVersion,
)

C = SignalClassification
V = StrategyValidationStatus

# ----------------------------------------------------------- StrategyParameters


def test_parameters_order_independent_and_hashable() -> None:
    a = StrategyParameters.from_mapping({"b": 2, "a": 1})
    b = StrategyParameters.from_mapping({"a": 1, "b": 2})
    assert a == b and hash(a) == hash(b) and a.fingerprint == b.fingerprint
    assert a.entries == (("a", 1), ("b", 2))


def test_parameters_fingerprint_is_deterministic_and_value_sensitive() -> None:
    base = StrategyParameters.from_mapping({"window": 20})
    assert base.fingerprint == StrategyParameters.from_mapping({"window": 20}).fingerprint
    assert base.fingerprint.startswith("sha256:") and len(base.fingerprint) == 71
    assert base.fingerprint != StrategyParameters.from_mapping({"window": 21}).fingerprint
    assert base.fingerprint != StrategyParameters.from_mapping({"windows": 20}).fingerprint


def test_parameter_value_types_are_distinguished() -> None:
    prints = {
        StrategyParameters.from_mapping({"k": value}).fingerprint
        for value in (1, "1", True, Decimal("1.5"), "1.5")
    }
    assert len(prints) == 5


def test_decimal_parameter_canonicalization() -> None:
    one = StrategyParameters.from_mapping({"k": Decimal("1.0")})
    other = StrategyParameters.from_mapping({"k": Decimal("1.00")})
    assert one.fingerprint == other.fingerprint
    zero = StrategyParameters.from_mapping({"k": Decimal("0")})
    assert zero.fingerprint == StrategyParameters.from_mapping({"k": Decimal("-0.00")}).fingerprint
    assert StrategyParameters.from_mapping({"k": Decimal("1E+2")}).fingerprint == (
        StrategyParameters.from_mapping({"k": Decimal("100")}).fingerprint
    )


@pytest.mark.parametrize("bad", [1.5, None, [1], {"a": 1}, Decimal("NaN"), Decimal("Infinity")])
def test_invalid_parameter_values_rejected(bad: object) -> None:
    with pytest.raises(ContractValidationError, match="StrategyParameters"):
        StrategyParameters.from_mapping({"k": bad})  # type: ignore[dict-item]


@pytest.mark.parametrize("key", ["", " ", "a b", None, 3])
def test_invalid_parameter_keys_rejected(key: object) -> None:
    with pytest.raises(ContractValidationError, match="StrategyParameters"):
        StrategyParameters(entries=((key, 1),))  # type: ignore[arg-type]


def test_parameter_structure_errors() -> None:
    with pytest.raises(ContractValidationError, match="duplicate parameter key"):
        StrategyParameters(entries=(("a", 1), ("a", 2)))
    with pytest.raises(ContractValidationError, match="pair"):
        StrategyParameters(entries=(("a", 1, 2),))  # type: ignore[arg-type]
    with pytest.raises(ContractValidationError, match="Mapping"):
        StrategyParameters.from_mapping([("a", 1)])  # type: ignore[arg-type]
    with pytest.raises(ContractValidationError, match="tuple of pairs"):
        StrategyParameters(entries="ab")  # type: ignore[arg-type]


def test_parameters_cannot_be_mutated_through_source_or_copy() -> None:
    source = {"window": 20}
    params = StrategyParameters.from_mapping(source)
    source["window"] = 99
    source["new"] = 1
    assert params.as_dict() == {"window": 20}
    copy = params.as_dict()
    copy["window"] = 5
    assert params.as_dict() == {"window": 20}
    with pytest.raises(dataclasses.FrozenInstanceError):
        params.entries = ()  # type: ignore[misc]
    assert isinstance(params.entries, tuple)


def test_empty_parameters_are_valid() -> None:
    assert StrategyParameters().entries == () and StrategyParameters().fingerprint


# --------------------------------------------------------------- StrategyVersion


def test_strategy_valid_construction_and_unvalidated_default() -> None:
    strategy = make_strategy()
    assert strategy.validation_status is V.UNVALIDATED
    assert strategy.validation_evidence_refs == ()
    assert strategy.identity_key == ("synthetic-strategy", "v1")
    assert strategy.parameter_fingerprint == strategy.parameters.fingerprint


def test_strategy_never_defaults_to_validated() -> None:
    field = {f.name: f for f in dataclasses.fields(StrategyVersion)}["validation_status"]
    assert field.default is V.UNVALIDATED
    assert make_strategy().validation_status not in (V.HISTORICALLY_VALIDATED, V.PAPER_VALIDATED)


@pytest.mark.parametrize("status", [V.HISTORICALLY_VALIDATED, V.PAPER_VALIDATED])
def test_validated_statuses_need_evidence_refs(status: StrategyValidationStatus) -> None:
    with pytest.raises(ContractValidationError, match="validation_evidence_refs"):
        make_strategy(validation_status=status)
    ok = make_strategy(validation_status=status, validation_evidence_refs=("review-001",))
    assert ok.validation_status is status


def test_rejected_and_unvalidated_do_not_need_evidence() -> None:
    assert make_strategy(validation_status=V.REJECTED)
    assert make_strategy(validation_status=V.UNVALIDATED)


def test_strategy_invalid_status_and_enums_rejected() -> None:
    for bad in ("UNVALIDATED", "VALIDATED", None):
        with pytest.raises(ContractValidationError, match="validation_status"):
            make_strategy(validation_status=bad)
    with pytest.raises(ContractValidationError, match="horizon"):
        make_strategy(horizon="INTRADAY")
    with pytest.raises(ContractValidationError, match=r"required_fields\[0\]"):
        make_strategy(required_fields=("LAST_PRICE",))


def test_required_fields_rules() -> None:
    with pytest.raises(ContractValidationError, match="must not be empty"):
        make_strategy(required_fields=())
    with pytest.raises(ContractValidationError, match="duplicates"):
        make_strategy(required_fields=(MarketDataField.LAST_PRICE, MarketDataField.LAST_PRICE))
    listed = make_strategy(required_fields=[MarketDataField.BAR_CLOSE])
    assert listed.required_fields == (MarketDataField.BAR_CLOSE,)


@pytest.mark.parametrize("field", ["strategy_id", "version_id"])
@pytest.mark.parametrize("bad", ["", " ", None, 1])
def test_strategy_blank_identifiers_rejected(field: str, bad: object) -> None:
    with pytest.raises(ContractValidationError, match=f"StrategyVersion.{field}"):
        make_strategy(**{field: bad})


def test_strategy_parameters_must_be_parameters_object_not_dict() -> None:
    with pytest.raises(ContractValidationError, match="StrategyParameters"):
        make_strategy(parameters={"window": 20})


def test_parameter_change_requires_new_identity_and_changes_fingerprint() -> None:
    v1 = make_strategy()
    changed = make_strategy(
        parameters=StrategyParameters.from_mapping({"window": 21, "label": "x"})
    )
    assert v1.identity_key == changed.identity_key  # same key ...
    assert v1.definition_fingerprint != changed.definition_fingerprint  # ... conflict detectable
    assert v1.parameter_fingerprint != changed.parameter_fingerprint
    v2 = dataclasses.replace(changed, version_id="v2")
    assert v2.identity_key != v1.identity_key


def test_definition_fingerprint_ignores_validation_status_and_field_order() -> None:
    base = make_strategy()
    promoted = make_strategy(
        validation_status=V.HISTORICALLY_VALIDATED, validation_evidence_refs=("review-001",)
    )
    assert base.definition_fingerprint == promoted.definition_fingerprint
    reordered = make_strategy(
        required_fields=(MarketDataField.CUMULATIVE_VOLUME, MarketDataField.LAST_PRICE)
    )
    assert base.definition_fingerprint == reordered.definition_fingerprint
    assert (
        base.definition_fingerprint
        != make_strategy(horizon=ResearchHorizon.DAYS_5).definition_fingerprint
    )


def test_strategy_immutable_and_replace_revalidates() -> None:
    strategy = make_strategy()
    with pytest.raises(dataclasses.FrozenInstanceError):
        strategy.validation_status = V.PAPER_VALIDATED  # type: ignore[misc]
    with pytest.raises(ContractValidationError):
        dataclasses.replace(strategy, validation_status=V.PAPER_VALIDATED)  # no evidence
    assert strategy.validation_status is V.UNVALIDATED


def test_no_real_trading_authorization_is_exposed() -> None:
    names = {f.name for f in dataclasses.fields(StrategyVersion)} | set(dir(StrategyVersion))
    assert not [n for n in names if "trading" in n or "authoriz" in n or "live" in n]


# --------------------------------------------------------------- SignalCandidate


def test_signal_valid_construction_and_defaults() -> None:
    sig = make_signal()
    assert sig.risk_status is RiskStatus.NOT_EVALUATED and not sig.is_risk_cleared
    assert sig.probability is None and sig.calibration_ref is None
    assert sig.evidence_refs == () and sig.invalidation_condition is None


def test_every_classification_constructs_with_suitable_context() -> None:
    for classification in C:
        position = (
            PositionContext.LONG_POSITION
            if classification is C.EXIT_CANDIDATE
            else PositionContext.NO_POSITION
        )
        sig = make_signal(
            classification=classification,
            position_context=position,
            invalidation_condition="synthetic condition",
        )
        assert sig.classification is classification


def test_exit_candidate_requires_existing_long_position() -> None:
    ok = make_signal(
        classification=C.EXIT_CANDIDATE, position_context=PositionContext.LONG_POSITION
    )
    assert ok.classification is C.EXIT_CANDIDATE
    for context in (PositionContext.NO_POSITION, PositionContext.UNKNOWN):
        with pytest.raises(ContractValidationError, match="EXIT_CANDIDATE requires"):
            make_signal(classification=C.EXIT_CANDIDATE, position_context=context)


def test_buy_candidate_does_not_imply_or_require_a_position() -> None:
    sig = make_signal(classification=C.BUY_CANDIDATE, invalidation_condition="falls below X")
    assert sig.position_context is PositionContext.NO_POSITION
    assert not hasattr(sig, "position") and not hasattr(sig, "quantity")


def test_buy_candidate_requires_invalidation_condition() -> None:
    with pytest.raises(ContractValidationError, match="required for BUY_CANDIDATE"):
        make_signal(classification=C.BUY_CANDIDATE)
    with pytest.raises(ContractValidationError, match="invalidation_condition"):
        make_signal(classification=C.BUY_CANDIDATE, invalidation_condition="  ")


def test_invalid_classification_context_and_horizon_rejected() -> None:
    for bad in ("BUY_CANDIDATE", "BUY", "SELL", "SHORT", None):
        with pytest.raises(ContractValidationError, match="classification"):
            make_signal(classification=bad)
    with pytest.raises(ContractValidationError, match="position_context"):
        make_signal(position_context="LONG_POSITION")
    with pytest.raises(ContractValidationError, match="position_context"):
        make_signal(position_context="SHORT_POSITION")
    with pytest.raises(ContractValidationError, match="horizon"):
        make_signal(horizon="DAYS_3")


def test_no_short_or_derivative_vocabulary() -> None:
    assert {m.name for m in C} == {
        "BUY_CANDIDATE",
        "EXIT_CANDIDATE",
        "HOLD",
        "WATCH",
        "AVOID",
        "ABSTAIN",
    }
    assert {m.name for m in PositionContext} == {"NO_POSITION", "LONG_POSITION", "UNKNOWN"}


def test_signal_timestamps_normalized_and_naive_rejected() -> None:
    sig = make_signal(
        generated_at=(T0 + timedelta(minutes=1)).astimezone(IST),
        data_cutoff_at=T0.astimezone(IST),
        expires_at=(T0 + timedelta(minutes=9)).astimezone(IST),
    )
    for stamp in (sig.generated_at, sig.data_cutoff_at, sig.expires_at):
        assert stamp.utcoffset() == timedelta(0)
    for field in ("generated_at", "data_cutoff_at", "expires_at"):
        value = getattr(make_signal(), field).replace(tzinfo=None)
        with pytest.raises(ContractValidationError, match=f"SignalCandidate.{field}"):
            make_signal(**{field: value})


def test_data_cutoff_boundaries() -> None:
    generated = T0 + timedelta(minutes=1)
    assert make_signal(generated_at=generated, data_cutoff_at=generated)  # equal allowed
    assert make_signal(generated_at=generated, data_cutoff_at=generated - timedelta(days=1))
    with pytest.raises(ContractValidationError, match="must not be after generated_at"):
        make_signal(generated_at=generated, data_cutoff_at=generated + timedelta(microseconds=1))


def test_expiry_boundaries() -> None:
    generated = T0 + timedelta(minutes=1)
    assert make_signal(generated_at=generated, expires_at=generated + timedelta(microseconds=1))
    for expires in (generated, generated - timedelta(seconds=1)):
        with pytest.raises(ContractValidationError, match="must be after generated_at"):
            make_signal(generated_at=generated, expires_at=expires)


def test_is_expired_at_uses_explicit_time_with_inclusive_boundary() -> None:
    sig = make_signal()
    assert not sig.is_expired_at(sig.generated_at)
    assert not sig.is_expired_at(sig.expires_at - timedelta(microseconds=1))
    assert sig.is_expired_at(sig.expires_at)
    assert sig.is_expired_at(sig.expires_at + timedelta(days=1))
    assert sig.is_expired_at(sig.expires_at.astimezone(IST))  # any zone, same instant
    with pytest.raises(ContractValidationError, match="timezone-aware"):
        sig.is_expired_at(sig.expires_at.replace(tzinfo=None))
    with pytest.raises(ContractValidationError, match="must be a datetime"):
        sig.is_expired_at(None)  # type: ignore[arg-type]


def test_expiry_check_is_deterministic() -> None:
    sig = make_signal()
    when = sig.expires_at - timedelta(seconds=1)
    assert {sig.is_expired_at(when) for _ in range(5)} == {False}


def test_risk_defaults_to_not_evaluated_and_only_cleared_is_cleared() -> None:
    assert make_signal().risk_status is RiskStatus.NOT_EVALUATED
    assert make_signal(risk_status=RiskStatus.CLEARED).is_risk_cleared
    for status, reason in (
        (RiskStatus.NOT_EVALUATED, None),
        (RiskStatus.UNKNOWN, None),
        (RiskStatus.REJECTED, "synthetic limit breach"),
    ):
        sig = make_signal(risk_status=status, risk_reason=reason)
        assert not sig.is_risk_cleared


def test_risk_rejected_requires_reason_and_invalid_status_rejected() -> None:
    with pytest.raises(ContractValidationError, match="risk_reason"):
        make_signal(risk_status=RiskStatus.REJECTED)
    with pytest.raises(ContractValidationError, match="risk_reason"):
        make_signal(risk_status=RiskStatus.REJECTED, risk_reason=" ")
    for bad in ("CLEARED", True, None, "OK"):
        with pytest.raises(ContractValidationError, match="risk_status"):
            make_signal(risk_status=bad)


def test_probability_defaults_to_none_and_is_never_generated() -> None:
    field = {f.name: f for f in dataclasses.fields(SignalCandidate)}["probability"]
    assert field.default is None
    assert (
        make_signal(classification=C.BUY_CANDIDATE, invalidation_condition="x").probability is None
    )


def test_probability_with_provenance_valid_including_bounds() -> None:
    for value in (Decimal(0), Decimal("0.5"), Decimal(1), Decimal("0.123456789")):
        sig = make_signal(probability=value, calibration_ref="calib-2026-01")
        assert sig.probability == value and sig.calibration_ref == "calib-2026-01"
    assert (
        str(make_signal(probability=Decimal("0.2500"), calibration_ref="c").probability) == "0.2500"
    )


def test_probability_requires_calibration_provenance_and_vice_versa() -> None:
    with pytest.raises(ContractValidationError, match="calibration_ref"):
        make_signal(probability=Decimal("0.6"))
    with pytest.raises(ContractValidationError, match="calibration_ref"):
        make_signal(calibration_ref="calib-1")
    with pytest.raises(ContractValidationError, match="calibration_ref"):
        make_signal(probability=Decimal("0.6"), calibration_ref=" ")


@pytest.mark.parametrize(
    "bad",
    [
        Decimal("-0.0001"),
        Decimal("1.0001"),
        2,
        -1,
        Decimal("NaN"),
        Decimal("Infinity"),
        0.5,
        "0.5",
        True,
        False,
    ],
)
def test_invalid_probability_rejected(bad: object) -> None:
    with pytest.raises(ContractValidationError, match="SignalCandidate.probability"):
        make_signal(probability=bad, calibration_ref="calib-1")


def test_rationale_and_identifiers_required() -> None:
    for bad in ("", "  ", None, 5):
        with pytest.raises(ContractValidationError, match="rationale"):
            make_signal(rationale=bad)
    for field in ("signal_id", "instrument_id", "strategy_id", "strategy_version_id"):
        for bad in ("", " ", None):
            with pytest.raises(ContractValidationError, match=f"SignalCandidate.{field}"):
                make_signal(**{field: bad})


def test_evidence_refs_validated_and_frozen() -> None:
    refs = ["ev-1", "ev-2"]
    sig = make_signal(evidence_refs=refs)
    refs.append("ev-3")
    assert sig.evidence_refs == ("ev-1", "ev-2")
    with pytest.raises(ContractValidationError, match="duplicates"):
        make_signal(evidence_refs=("ev-1", "ev-1"))
    with pytest.raises(ContractValidationError, match=r"evidence_refs\[0\]"):
        make_signal(evidence_refs=("",))
    with pytest.raises(ContractValidationError, match="tuple or list"):
        make_signal(evidence_refs="ev-1")


def test_signal_is_research_only_and_not_an_order() -> None:
    sig = make_signal(classification=C.BUY_CANDIDATE, invalidation_condition="x")
    assert SignalCandidate.is_executable is False and sig.is_executable is False
    names = {f.name for f in dataclasses.fields(SignalCandidate)}
    forbidden = {
        "quantity",
        "qty",
        "price",
        "limit_price",
        "side",
        "order_type",
        "account",
        "broker",
    }
    assert not names & forbidden
    assert not [n for n in names if "order" in n or "execut" in n]
    assert not [n for n in dir(SignalCandidate) if "order" in n.lower() and not n.startswith("__")]


def test_signal_immutable_equality_and_replace_revalidates() -> None:
    sig = make_signal()
    with pytest.raises(dataclasses.FrozenInstanceError):
        sig.risk_status = RiskStatus.CLEARED  # type: ignore[misc]
    assert sig == make_signal() and hash(sig) == hash(make_signal())
    cleared = dataclasses.replace(sig, risk_status=RiskStatus.CLEARED)
    assert cleared.is_risk_cleared and not sig.is_risk_cleared
    with pytest.raises(ContractValidationError):
        dataclasses.replace(sig, classification=C.EXIT_CANDIDATE)  # no long position


def test_duplicate_signal_id_semantics() -> None:
    a = make_signal()
    b = make_signal(rationale="different rationale")
    assert a.signal_id == b.signal_id and a != b


# ------------------------------------------- exact Decimal fingerprinting (SKY-001B-R1)

A_DIGITS = "1.234567890123456789012345678901"
B_DIGITS = "1.234567890123456789012345678902"


def _fp(value: object) -> str:
    return StrategyParameters.from_mapping({"k": value}).fingerprint  # type: ignore[dict-item]


def test_regression_distinct_30_digit_decimals_have_distinct_fingerprints() -> None:
    assert _fp(Decimal(A_DIGITS)) != _fp(Decimal(B_DIGITS))


def test_regression_fingerprint_is_independent_of_decimal_context() -> None:
    value = Decimal(A_DIGITS)
    baseline = _fp(value)
    for prec in (1, 5, 28, 100):
        with localcontext() as ctx:
            ctx.prec = prec
            ctx.rounding = ROUND_UP
            assert _fp(value) == baseline
            assert _fp(Decimal(B_DIGITS)) != baseline
    assert StrategyParameters.from_mapping({"k": value}).fingerprint == baseline


def test_fingerprint_and_definition_fingerprint_stable_across_contexts() -> None:
    strategy = make_strategy(parameters=StrategyParameters.from_mapping({"k": Decimal(A_DIGITS)}))
    before = (strategy.parameter_fingerprint, strategy.definition_fingerprint)
    with localcontext() as ctx:
        ctx.prec = 3
        assert (strategy.parameter_fingerprint, strategy.definition_fingerprint) == before


@pytest.mark.parametrize(
    "variants",
    [
        ("1", "1.0", "1.000000", "1E0", "10E-1"),
        ("100", "1E+2", "1.00E+2", "100.00", "0.1E3"),
        ("0.5", "0.50", "0.500000", "5E-1", "50E-2"),
        ("-2.5", "-2.50", "-25E-1"),
    ],
)
def test_equivalent_decimal_representations_share_a_fingerprint(variants: tuple[str, ...]) -> None:
    assert len({_fp(Decimal(v)) for v in variants}) == 1


def test_signed_zero_and_zero_exponents_are_consistent() -> None:
    zeros = ("0", "-0", "0.0", "-0.000", "0E+5", "-0E-9", "0E+999999")
    assert len({_fp(Decimal(z)) for z in zeros}) == 1
    assert _fp(Decimal("0")) != _fp(Decimal("1E-999999"))
    assert _fp(Decimal("0")) != _fp(Decimal("-1E-999999"))


def test_sign_and_scale_of_nonzero_values_remain_distinct() -> None:
    values = ["1", "-1", "10", "0.1", "1E-5", "1E5", "-1E5", "12", "1.2", "0.12", "1.0000001"]
    assert len({_fp(Decimal(v)) for v in values}) == len(values)


def test_huge_exponents_are_not_expanded_and_remain_distinct() -> None:
    big = Decimal("1E+999999")
    other = Decimal("1E+999998")
    text = StrategyParameters.from_mapping({"k": big})
    assert _fp(big) != _fp(other) != _fp(Decimal("1E-999999"))
    assert len(text.fingerprint) == 71  # fixed-size digest; no huge intermediate string
    from skynet.contracts.signals import _canonical_decimal

    assert _canonical_decimal(big) == "1E999999"
    assert _canonical_decimal(Decimal("-1.5E-999999")) == "-15E-1000000"
    assert _canonical_decimal(Decimal("100")) == "1E2"
    assert _canonical_decimal(Decimal("0E+500")) == "0"


def test_decimal_encoding_keeps_type_distinct_from_int_bool_str() -> None:
    prints = {_fp(Decimal(1)), _fp(1), _fp(True), _fp("1"), _fp("1E0"), _fp("true")}
    assert len(prints) == 6
    assert _fp(Decimal("0")) != _fp(0) != _fp(False) != _fp("0")


def test_huge_int_parameter_is_a_validation_error_not_a_crash() -> None:
    with pytest.raises(ContractValidationError, match="too many digits"):
        StrategyParameters.from_mapping({"k": 10**5000})


def test_fingerprint_known_vector_is_stable() -> None:
    # Guards the documented canonical encoding against accidental change.
    assert (
        _fp(Decimal("1.50")) == StrategyParameters.from_mapping({"k": Decimal("15E-1")}).fingerprint
    )
    import hashlib
    import json

    payload = json.dumps([["k", "decimal", "15E-1"]], sort_keys=True, separators=(",", ":"))
    assert _fp(Decimal("1.5")) == "sha256:" + hashlib.sha256(payload.encode()).hexdigest()
