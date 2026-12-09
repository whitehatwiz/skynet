"""Shared runtime validation helpers for contract records.

Type hints are not enforced at runtime, so every contract calls these helpers from
``__post_init__``. Helpers never coerce malformed input: they either return a normalized value
(UTC datetime, ``Decimal``, tuple) or raise :class:`ContractValidationError`. Nothing here reads
the system clock.
"""

import functools
import unicodedata
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

MAX_IDENTIFIER_LENGTH = 128
MAX_TEXT_LENGTH = 2000


class ContractValidationError(ValueError):
    """Invalid contract input. ``str(exc)`` is ``"<Contract>.<field>: <problem>"``."""

    def __init__(self, field: str, problem: str) -> None:
        super().__init__(f"{field}: {problem}")
        self.field = field
        self.problem = problem

    def __reduce__(self) -> tuple[type, tuple[str, str]]:
        return (type(self), (self.field, self.problem))


def contract_validator(
    contract_name: str,
) -> Callable[[Callable[[Any], None]], Callable[[Any], None]]:
    """Decorate ``__post_init__`` so errors are prefixed with the contract name."""

    def decorate(fn: Callable[[Any], None]) -> Callable[[Any], None]:
        @functools.wraps(fn)
        def wrapper(self: Any) -> None:
            try:
                fn(self)
            except ContractValidationError as exc:
                raise ContractValidationError(f"{contract_name}.{exc.field}", exc.problem) from None

        return wrapper

    return decorate


def assign(obj: Any, name: str, value: Any) -> None:
    """Set a field on a frozen dataclass during ``__post_init__`` (normalization only)."""
    object.__setattr__(obj, name, value)


def optional[T](
    check: Callable[..., T], field: str, value: Any, *args: Any, **kwargs: Any
) -> T | None:
    """Apply ``check`` unless ``value`` is ``None`` (None means 'unavailable', never zero)."""
    return None if value is None else check(field, value, *args, **kwargs)


# --- text and identifiers -------------------------------------------------------------------


def require_identifier(field: str, value: Any) -> str:
    """Opaque, case-sensitive identifier: non-blank, no whitespace or control characters."""
    if not isinstance(value, str):
        raise ContractValidationError(field, f"must be a str, got {type(value).__name__}")
    if not value.strip():
        raise ContractValidationError(field, "must not be blank")
    if len(value) > MAX_IDENTIFIER_LENGTH:
        raise ContractValidationError(field, f"must be at most {MAX_IDENTIFIER_LENGTH} characters")
    if any(ch.isspace() or unicodedata.category(ch).startswith("C") for ch in value):
        raise ContractValidationError(field, "must not contain whitespace or control characters")
    return value


def require_text(field: str, value: Any) -> str:
    """Free text (rationale, conditions): must be a non-blank str. Not stripped or altered."""
    if not isinstance(value, str):
        raise ContractValidationError(field, f"must be a str, got {type(value).__name__}")
    if not value.strip():
        raise ContractValidationError(field, "must not be blank")
    if len(value) > MAX_TEXT_LENGTH:
        raise ContractValidationError(field, f"must be at most {MAX_TEXT_LENGTH} characters")
    return value


def require_identifier_tuple(
    field: str, values: Any, *, allow_empty: bool = True
) -> tuple[str, ...]:
    items = _as_sequence(field, values, allow_empty)
    checked = tuple(require_identifier(f"{field}[{i}]", v) for i, v in enumerate(items))
    if len(set(checked)) != len(checked):
        raise ContractValidationError(field, "must not contain duplicates")
    return checked


def require_enum_tuple[E: Enum](
    field: str, enum_cls: type[E], values: Any, *, allow_empty: bool = True
) -> tuple[E, ...]:
    items = _as_sequence(field, values, allow_empty)
    checked = tuple(require_enum(f"{field}[{i}]", enum_cls, v) for i, v in enumerate(items))
    if len(set(checked)) != len(checked):
        raise ContractValidationError(field, "must not contain duplicates")
    return checked


def _as_sequence(field: str, values: Any, allow_empty: bool) -> tuple[Any, ...]:
    # str is rejected explicitly (it is iterable); sets are rejected because order is undefined.
    if not isinstance(values, tuple | list):
        raise ContractValidationError(
            field, f"must be a tuple or list, got {type(values).__name__}"
        )
    if not allow_empty and len(values) == 0:
        raise ContractValidationError(field, "must not be empty")
    return tuple(values)


# --- enums ----------------------------------------------------------------------------------


def require_enum[E: Enum](field: str, enum_cls: type[E], value: Any) -> E:
    if not isinstance(value, enum_cls):
        valid = ", ".join(m.name for m in enum_cls)
        raise ContractValidationError(
            field, f"must be a {enum_cls.__name__} member (one of: {valid}), got {value!r}"
        )
    return value


# --- timestamps -----------------------------------------------------------------------------


def require_utc(field: str, value: Any) -> datetime:
    """Require a timezone-aware ``datetime`` and normalize it to UTC. Naive values are rejected."""
    if not isinstance(value, datetime):
        raise ContractValidationError(field, f"must be a datetime, got {type(value).__name__}")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ContractValidationError(field, "must be timezone-aware (naive datetime rejected)")
    try:
        return value.astimezone(UTC)
    except (OverflowError, ValueError) as exc:
        raise ContractValidationError(field, f"cannot be normalized to UTC: {exc}") from None


# --- numbers --------------------------------------------------------------------------------


def require_decimal(field: str, value: Any) -> Decimal:
    """Finite ``Decimal`` (an ``int`` is accepted and converted exactly). Floats, bools and
    strings are rejected rather than coerced. The value is never rounded or quantized."""
    if isinstance(value, bool) or not isinstance(value, Decimal | int):
        hint = " (floats are rejected: use Decimal)" if isinstance(value, float) else ""
        raise ContractValidationError(
            field, f"must be a Decimal or int, got {type(value).__name__}{hint}"
        )
    number = value if isinstance(value, Decimal) else Decimal(value)
    if not number.is_finite():
        raise ContractValidationError(field, "must be finite (NaN and infinity rejected)")
    return number


def require_price(field: str, value: Any) -> Decimal:
    number = require_decimal(field, value)
    if number <= 0:
        raise ContractValidationError(field, "must be positive when present")
    return number


def require_probability(field: str, value: Any) -> Decimal:
    number = require_decimal(field, value)
    if not Decimal(0) <= number <= Decimal(1):
        raise ContractValidationError(field, "must be between 0 and 1 inclusive")
    return number


def require_int(field: str, value: Any, *, minimum: int = 0) -> int:
    """Strict integer: bools, floats, Decimals and strings are rejected."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ContractValidationError(field, f"must be an int, got {type(value).__name__}")
    if value < minimum:
        raise ContractValidationError(field, f"must be >= {minimum}")
    return value
