"""Provider-neutral exchange-listing identity for Indian equities."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from skynet.contracts.enums import Currency, EligibilityStatus, Exchange
from skynet.contracts.validation import (
    ContractValidationError,
    assign,
    contract_validator,
    optional,
    require_enum,
    require_identifier,
    require_utc,
)

_ISIN_PATTERN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")


def require_isin(field: str, value: Any) -> str:
    """Validate ISIN *format* (ISO 6166: 2 letters, 9 alphanumerics, check digit).

    This checks syntax and the check digit only. It does not confirm that the ISIN exists or
    belongs to the stated company; no exchange or depository registry is consulted. Lowercase is
    rejected, not corrected.
    """
    if not isinstance(value, str):
        raise ContractValidationError(field, f"must be a str, got {type(value).__name__}")
    if not _ISIN_PATTERN.fullmatch(value):
        raise ContractValidationError(field, f"is not a well-formed ISIN: {value!r}")
    digits = "".join(str(int(ch, 36)) for ch in value)
    total = 0
    for position, char in enumerate(reversed(digits)):
        digit = int(char)
        if position % 2 == 1:
            digit = digit * 2
            if digit > 9:
                digit -= 9
        total += digit
    if total % 10 != 0:
        raise ContractValidationError(field, f"has an invalid ISIN check digit: {value!r}")
    return value


@dataclass(frozen=True, slots=True, kw_only=True)
class Instrument:
    """One record of one exchange listing, valid over a half-open interval.

    Identity model:

    * ``instrument_id`` identifies an *exchange listing* (e.g. one company's NSE line). It is
      assigned by Skynet, opaque and must stay the same across symbol changes.
    * ``trading_symbol`` is an attribute of the listing that applies during
      ``[listing_valid_from, listing_valid_to)``. Symbols are never unique forever: a symbol
      change is a new record with the same ``instrument_id`` and a later interval.
    * ``isin`` identifies the security and may be shared by an NSE and a BSE listing, which are
      still separate instruments with separate ``instrument_id`` values. It is ``None`` only when
      legitimately unavailable, and must be passed explicitly.
    * ``company_id`` optionally links to a provider-independent company identifier.

    ``listing_valid_to`` is exclusive; ``None`` means open-ended. Records are validated for
    internal consistency only; nothing is verified against a live exchange registry.
    """

    instrument_id: str
    exchange: Exchange
    trading_symbol: str
    currency: Currency
    listing_valid_from: datetime
    listing_valid_to: datetime | None = None
    eligibility: EligibilityStatus
    isin: str | None
    company_id: str | None = None

    @contract_validator("Instrument")
    def __post_init__(self) -> None:
        assign(self, "instrument_id", require_identifier("instrument_id", self.instrument_id))
        assign(self, "exchange", require_enum("exchange", Exchange, self.exchange))
        assign(self, "trading_symbol", require_identifier("trading_symbol", self.trading_symbol))
        assign(self, "currency", require_enum("currency", Currency, self.currency))
        start = require_utc("listing_valid_from", self.listing_valid_from)
        end = optional(require_utc, "listing_valid_to", self.listing_valid_to)
        if end is not None and not start < end:
            raise ContractValidationError(
                "listing_valid_from/listing_valid_to", "start must be strictly before end"
            )
        assign(self, "listing_valid_from", start)
        assign(self, "listing_valid_to", end)
        assign(
            self, "eligibility", require_enum("eligibility", EligibilityStatus, self.eligibility)
        )
        assign(self, "isin", optional(require_isin, "isin", self.isin))
        assign(self, "company_id", optional(require_identifier, "company_id", self.company_id))

    @property
    def identity_key(self) -> tuple[str, datetime]:
        """Unique per record: ``(instrument_id, listing_valid_from)``."""
        return (self.instrument_id, self.listing_valid_from)

    def is_listed_at(self, when: datetime) -> bool:
        """True if ``when`` lies in ``[listing_valid_from, listing_valid_to)``."""
        moment = require_utc("when", when)
        if moment < self.listing_valid_from:
            return False
        return self.listing_valid_to is None or moment < self.listing_valid_to


def _end_after(start: datetime, end: datetime | None) -> bool:
    """True when an interval ending at ``end`` (None = open-ended) extends past ``start``."""
    return end is None or end > start


def _check_identity_consistency(instrument_id: str, records: list[Instrument]) -> None:
    """Known ISIN / company id must not conflict within one listing id.

    ``None`` means unavailable, not a different identity: it is compatible with any known value,
    so an unknown ISIN may later become known. Two *different known* values require explicit
    identity reconciliation (a future capability) and are rejected here.
    """
    for name in ("isin", "company_id"):
        known = {getattr(r, name) for r in records} - {None}
        if len(known) > 1:
            raise ContractValidationError(
                "instruments",
                f"{instrument_id!r} has conflicting known {name} values "
                f"{sorted(known)}; identity reconciliation is not supported",
            )


def validate_instrument_registry(instruments: Iterable[Instrument]) -> None:
    """Check a supplied set of records for internal consistency in O(n log n) time.

    Records are grouped, sorted by interval start and checked against a running maximum end, so
    there is no all-pairs comparison. Raises :class:`ContractValidationError` if

    * one ``instrument_id`` spans more than one exchange or has overlapping intervals;
    * one ``instrument_id`` carries two different *known* ISINs or two different known
      ``company_id`` values (``None`` is compatible with anything; reconciling a genuine
      identity change is a future capability, not silently accepted here);
    * two different ``instrument_id`` values hold the same ``(exchange, trading_symbol)`` during
      overlapping intervals. Reusing a symbol after the previous holder's interval ends is fine.

    Intervals are half-open ``[from, to)``; ``to=None`` is open-ended. This does not consult any
    live registry.
    """
    records = list(instruments)
    for record in records:
        if not isinstance(record, Instrument):
            raise ContractValidationError("instruments", f"must contain Instrument, got {record!r}")

    by_id: dict[str, list[Instrument]] = {}
    for record in records:
        by_id.setdefault(record.instrument_id, []).append(record)
    for instrument_id, group in by_id.items():
        if any(r.exchange != group[0].exchange for r in group):
            raise ContractValidationError(
                "instruments", f"{instrument_id!r} spans more than one exchange"
            )
        group.sort(key=lambda r: r.listing_valid_from)
        reach = group[0]  # record with the greatest end seen so far (None = infinity)
        for record in group[1:]:
            if _end_after(record.listing_valid_from, reach.listing_valid_to):
                raise ContractValidationError(
                    "instruments", f"{instrument_id!r} has overlapping listing intervals"
                )
            if reach.listing_valid_to is not None and (
                record.listing_valid_to is None or record.listing_valid_to > reach.listing_valid_to
            ):
                reach = record
        _check_identity_consistency(instrument_id, group)

    by_symbol: dict[tuple[Exchange, str], list[Instrument]] = {}
    for record in records:
        by_symbol.setdefault((record.exchange, record.trading_symbol), []).append(record)
    for (exchange, symbol), group in by_symbol.items():
        group.sort(key=lambda r: r.listing_valid_from)
        # Records of one id are already known to be disjoint, so an interval that still reaches
        # past a later start must belong to a different id.
        reach = group[0]
        for record in group[1:]:
            if _end_after(record.listing_valid_from, reach.listing_valid_to):
                raise ContractValidationError(
                    "instruments",
                    f"{exchange.value}:{symbol} is held by {reach.instrument_id!r} and "
                    f"{record.instrument_id!r} at the same time",
                )
            if reach.listing_valid_to is not None and (
                record.listing_valid_to is None or record.listing_valid_to > reach.listing_valid_to
            ):
                reach = record
