"""Provider-neutral, immutable, validated market-data and signal contracts.

See docs/contracts.md. These are data definitions only: no feeds, strategies, risk engine,
persistence or order handling exist here.
"""

from skynet.contracts.coverage import Coverage
from skynet.contracts.enums import (
    BarStatus,
    CoverageReason,
    CoverageStatus,
    Currency,
    DataQualityReason,
    DataQualityStatus,
    EligibilityStatus,
    Exchange,
    MarketDataField,
    MarketSession,
    PositionContext,
    ResearchHorizon,
    RiskStatus,
    SignalClassification,
    StrategyValidationStatus,
)
from skynet.contracts.instruments import Instrument, require_isin, validate_instrument_registry
from skynet.contracts.market import Bar, MarketUpdate
from skynet.contracts.signals import SignalCandidate, StrategyParameters, StrategyVersion
from skynet.contracts.validation import ContractValidationError

__all__ = [
    "Bar",
    "BarStatus",
    "ContractValidationError",
    "Coverage",
    "CoverageReason",
    "CoverageStatus",
    "Currency",
    "DataQualityReason",
    "DataQualityStatus",
    "EligibilityStatus",
    "Exchange",
    "Instrument",
    "MarketDataField",
    "MarketSession",
    "MarketUpdate",
    "PositionContext",
    "ResearchHorizon",
    "RiskStatus",
    "SignalCandidate",
    "SignalClassification",
    "StrategyParameters",
    "StrategyValidationStatus",
    "StrategyVersion",
    "require_isin",
    "validate_instrument_registry",
]
