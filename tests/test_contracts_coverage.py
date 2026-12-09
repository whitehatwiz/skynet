import dataclasses
from datetime import timedelta

import pytest

from contract_factories import IST, T0, make_coverage, make_missing_coverage
from skynet.contracts import ContractValidationError, CoverageReason, CoverageStatus

R = CoverageReason
S = CoverageStatus


def test_fresh_valid_construction() -> None:
    cov = make_coverage()
    assert cov.status is S.FRESH and cov.reasons == ()


def test_fresh_requires_an_observation() -> None:
    with pytest.raises(ContractValidationError, match="FRESH requires an observation"):
        make_coverage(last_receipt_at=None, last_event_at=None)
    with pytest.raises(ContractValidationError, match="FRESH requires an observation"):
        make_coverage(last_receipt_at=None)  # event time alone is not enough


def test_fresh_requires_both_event_and_receipt_timestamps() -> None:
    assert make_coverage().status is S.FRESH
    with pytest.raises(ContractValidationError, match="FRESH requires a known source event time"):
        make_coverage(last_event_at=None)  # receipt-only observation is not FRESH
    with pytest.raises(ContractValidationError, match="FRESH requires an observation"):
        make_coverage(last_receipt_at=None)  # event time alone is not FRESH either


def test_receipt_only_observation_is_representable_as_degraded() -> None:
    cov = make_coverage(
        last_event_at=None, status=S.DEGRADED, reasons=(R.MISSING_EVENT_TIMESTAMPS,)
    )
    assert cov.last_event_at is None and cov.last_receipt_at is not None
    assert cov.status is not S.FRESH


def test_event_and_receipt_times_are_independent_summaries() -> None:
    # No ordering is enforced: they need not describe the same observation.
    later_event = make_coverage(last_event_at=T0 + timedelta(seconds=5), last_receipt_at=T0)
    assert later_event.last_event_at > later_event.last_receipt_at
    assert make_coverage(last_event_at=T0, last_receipt_at=T0).status is S.FRESH


def test_fresh_cannot_carry_reasons() -> None:
    with pytest.raises(ContractValidationError, match="empty when status is FRESH"):
        make_coverage(reasons=(R.STALE_EVENT_TIME,))


def test_missing_is_never_fresh_and_needs_reasons() -> None:
    cov = make_missing_coverage()
    assert cov.status is S.MISSING and cov.last_receipt_at is None
    with pytest.raises(ContractValidationError, match="required when status is MISSING"):
        make_coverage(last_event_at=None, last_receipt_at=None, status=S.MISSING)
    with pytest.raises(ContractValidationError, match="MISSING means nothing was observed"):
        make_coverage(status=S.MISSING, reasons=(R.NO_OBSERVATIONS,))
    with pytest.raises(ContractValidationError, match="MISSING means nothing was observed"):
        make_missing_coverage(last_event_at=T0)


def test_stale_requires_reason_and_prior_observation() -> None:
    assert make_coverage(status=S.STALE, reasons=(R.STALE_RECEIPT_TIME,))
    assert make_coverage(status=S.STALE, reasons=(R.STALE_EVENT_TIME,), last_receipt_at=None)
    assert make_coverage(status=S.STALE, reasons=(R.STALE_RECEIPT_TIME,), last_event_at=None)
    with pytest.raises(ContractValidationError, match="required when status is STALE"):
        make_coverage(status=S.STALE)
    with pytest.raises(ContractValidationError, match="STALE requires a prior observation"):
        make_coverage(
            status=S.STALE,
            reasons=(R.STALE_EVENT_TIME,),
            last_event_at=None,
            last_receipt_at=None,
        )


@pytest.mark.parametrize("status", [S.UNSUPPORTED, S.DEGRADED])
def test_unsupported_and_degraded_require_reasons(status: CoverageStatus) -> None:
    with pytest.raises(ContractValidationError, match=f"required when status is {status.name}"):
        make_coverage(status=status)


def test_unsupported_and_degraded_valid_with_matching_reasons() -> None:
    unsupported = make_missing_coverage(status=S.UNSUPPORTED, reasons=(R.NOT_ENTITLED,))
    assert unsupported.status is S.UNSUPPORTED
    degraded = make_coverage(status=S.DEGRADED, reasons=(R.SEQUENCE_GAP, R.PARTIAL_FIELDS))
    assert degraded.reasons == (R.SEQUENCE_GAP, R.PARTIAL_FIELDS)


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        (S.STALE, R.NO_OBSERVATIONS),
        (S.DEGRADED, R.STALE_EVENT_TIME),
        (S.UNSUPPORTED, R.SEQUENCE_GAP),
        (S.MISSING, R.NOT_ENTITLED),
    ],
)
def test_reason_must_belong_to_status_group(status: CoverageStatus, reason: CoverageReason) -> None:
    with pytest.raises(ContractValidationError, match=f"not valid for status {status.name}"):
        make_missing_coverage(status=status, reasons=(reason,))


def test_every_reason_belongs_to_exactly_one_status() -> None:
    from skynet.contracts.coverage import _REASONS_BY_STATUS

    owners = [s for s, reasons in _REASONS_BY_STATUS.items() for _ in reasons]
    assert len(owners) == len(set(R)) == sum(len(r) for r in _REASONS_BY_STATUS.values())
    assert set().union(*_REASONS_BY_STATUS.values()) == set(R)


def test_timestamps_normalized_and_naive_rejected() -> None:
    cov = make_coverage(
        assessed_at=(T0 + timedelta(seconds=10)).astimezone(IST), last_event_at=T0.astimezone(IST)
    )
    assert cov.assessed_at.utcoffset() == timedelta(0)
    assert cov.last_event_at == T0
    for field in ("assessed_at", "last_event_at", "last_receipt_at"):
        value = getattr(make_coverage(), field).replace(tzinfo=None)
        with pytest.raises(ContractValidationError, match=f"Coverage.{field}"):
            make_coverage(**{field: value})


def test_observation_cannot_be_later_than_assessment() -> None:
    assessed = T0 + timedelta(seconds=10)
    assert make_coverage(assessed_at=assessed, last_event_at=assessed, last_receipt_at=assessed)
    after = assessed + timedelta(microseconds=1)
    with pytest.raises(ContractValidationError, match="last_event_at"):
        make_coverage(assessed_at=assessed, last_event_at=after)
    with pytest.raises(ContractValidationError, match="last_receipt_at"):
        make_coverage(assessed_at=assessed, last_receipt_at=after)


def test_invalid_enum_inputs_rejected() -> None:
    with pytest.raises(ContractValidationError, match="Coverage.status"):
        make_coverage(status="FRESH")
    with pytest.raises(ContractValidationError, match=r"reasons\[0\]"):
        make_coverage(status=S.STALE, reasons=("STALE_EVENT_TIME",))
    with pytest.raises(ContractValidationError, match="duplicates"):
        make_coverage(status=S.STALE, reasons=(R.STALE_EVENT_TIME, R.STALE_EVENT_TIME))


@pytest.mark.parametrize("field", ["instrument_id", "source_id"])
@pytest.mark.parametrize("bad", ["", " ", None])
def test_blank_identifiers_rejected(field: str, bad: object) -> None:
    with pytest.raises(ContractValidationError, match=f"Coverage.{field}"):
        make_coverage(**{field: bad})


def test_immutable_and_list_input_frozen() -> None:
    reasons = [R.STALE_EVENT_TIME]
    cov = make_coverage(status=S.STALE, reasons=reasons)
    reasons.append(R.STALE_RECEIPT_TIME)
    assert cov.reasons == (R.STALE_EVENT_TIME,)
    with pytest.raises(dataclasses.FrozenInstanceError):
        cov.status = S.FRESH  # type: ignore[misc]


def test_coverage_makes_no_operational_claim() -> None:
    names = {f.name for f in dataclasses.fields(make_coverage())}
    assert not names & {"operational", "healthy", "connected", "latency_ms", "threshold"}
    assert S.FRESH.value == "FRESH" and "OPERATIONAL" not in S.__members__


def test_stale_reason_requires_the_matching_timestamp() -> None:
    with pytest.raises(ContractValidationError, match="STALE_EVENT_TIME requires last_event_at"):
        make_coverage(status=S.STALE, reasons=(R.STALE_EVENT_TIME,), last_event_at=None)
    with pytest.raises(ContractValidationError, match="STALE_RECEIPT_TIME requires last_receipt"):
        make_coverage(status=S.STALE, reasons=(R.STALE_RECEIPT_TIME,), last_receipt_at=None)
    both = make_coverage(status=S.STALE, reasons=(R.STALE_EVENT_TIME, R.STALE_RECEIPT_TIME))
    assert both.status is S.STALE


def test_missing_and_unsupported_never_fresh_even_with_no_timestamps() -> None:
    for status, reason in ((S.MISSING, R.NO_OBSERVATIONS), (S.UNSUPPORTED, R.NOT_ENTITLED)):
        cov = make_coverage(
            status=status, reasons=(reason,), last_event_at=None, last_receipt_at=None
        )
        assert cov.status is not S.FRESH
