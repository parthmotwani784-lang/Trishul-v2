"""Symbol mapping, broker suffix mapping, and canonical instrument mapping.

Maps between broker-specific MT5 symbols (which may carry broker suffixes such
as ``.c``, ``.pro``, ``ecn``) and canonical TRISHUL instrument identifiers
(``XAUUSD``, ``EURUSD``, ...). Also maps contract specifications
(tick/point sizes, volume steps, minimum quantities) from broker symbol info.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final

from ...contracts.identity import AccountIdentity
from ...contracts.market import InstrumentSpec
from ...contracts.types import (
    Currency,
    Identifier,
    PositiveDecimal,
    UtcTime,
    utc_datetime,
)
from .errors import MT5Error, MT5ErrorCode, vendor_error


@dataclass(frozen=True, slots=True)
class SymbolMapping:
    """One broker symbol -> canonical instrument mapping.

    Attributes
    ----------
    broker_symbol:
        The symbol as returned by the MT5 terminal (may carry a broker suffix).
    canonical_symbol:
        The TRISHUL canonical instrument identifier (``XAUUSD``, ``EURUSD``, ...).
    instrument_kind:
        Instrument kind string (``fx``, ``spot_metal``, ``index_cfd``).
    quote_currency:
        Quote currency (``USD``, ``JPY``, ...).
    display_pip:
        Canonical display pip (e.g. ``Decimal("0.10")`` for XAUUSD). Independent
        of broker tick size.
    tick_size:
        Broker tick size, if known.
    point_size:
        Broker point size, if known.
    quantity_step:
        Broker volume step, if known.
    minimum_quantity:
        Broker minimum volume, if known.
    """

    broker_symbol: str
    canonical_symbol: Identifier
    instrument_kind: str
    quote_currency: Currency
    display_pip: PositiveDecimal | None = None
    tick_size: PositiveDecimal | None = None
    point_size: PositiveDecimal | None = None
    quantity_step: PositiveDecimal | None = None
    minimum_quantity: PositiveDecimal | None = None


@dataclass(frozen=True, slots=True)
class BrokerSuffixMap:
    """Maps canonical symbols to broker-specific suffixes and vice versa.

    A broker may quote ``XAUUSD.c`` where TRISHUL canonical is ``XAUUSD``.
    The map is built from explicit entries; no guessing is performed.
    """

    suffix_by_canonical: dict[str, str] = field(default_factory=dict)
    canonical_by_suffix: dict[str, str] = field(default_factory=dict)

    def broker_symbol(self, canonical_symbol: str) -> str:
        return self.suffix_by_canonical.get(canonical_symbol, canonical_symbol)

    def canonical_symbol(self, broker_symbol: str) -> str:
        return self.canonical_by_suffix.get(broker_symbol, broker_symbol)

    def add(self, canonical_symbol: str, broker_symbol: str) -> None:
        self.suffix_by_canonical[canonical_symbol] = broker_symbol
        self.canonical_by_suffix[broker_symbol] = canonical_symbol


@dataclass(frozen=True, slots=True)
class CanonicalInstrumentMap:
    """Complete mapping from broker symbols to canonical instrument specs.

    Built from explicit :class:`SymbolMapping` entries plus a
    :class:`BrokerSuffixMap` for suffix translation.
    """

    mappings: tuple[SymbolMapping, ...] = field(default_factory=tuple)
    suffix_map: BrokerSuffixMap = field(default_factory=BrokerSuffixMap)

    def by_broker_symbol(self, broker_symbol: str) -> SymbolMapping | None:
        for m in self.mappings:
            if m.broker_symbol == broker_symbol:
                return m
        # Fall back: try suffix translation
        canonical = self.suffix_map.canonical_symbol(broker_symbol)
        if canonical != broker_symbol:
            for m in self.mappings:
                if m.canonical_symbol == canonical:
                    return m
        return None

    def by_canonical(self, canonical_symbol: str) -> SymbolMapping | None:
        for m in self.mappings:
            if m.canonical_symbol == canonical_symbol:
                return m
        return None

    def add(self, mapping: SymbolMapping) -> None:
        mappings = list(self.mappings)
        if any(m.broker_symbol == mapping.broker_symbol for m in mappings):
            raise MT5Error(MT5ErrorCode.DUPLICATE_REQUEST, f"duplicate broker symbol {mapping.broker_symbol}")
        object.__setattr__(self, "mappings", tuple(mappings + [mapping]))
        self.suffix_map.add(str(mapping.canonical_symbol), mapping.broker_symbol)


def instrument_spec_from_mapping(
    mapping: SymbolMapping,
    account: AccountIdentity | None,
    observed_at: UtcTime | None = None,
    expires_at: UtcTime | None = None,
) -> InstrumentSpec:
    """Build an :class:`InstrumentSpec` from a :class:`SymbolMapping`.

    Raises :class:`MT5Error` if required fields are missing.
    """
    now = utc_datetime(__import__("datetime", fromlist=["datetime"]).datetime.now(__import__("datetime", fromlist=["timezone"]).timezone.utc))
    if observed_at is None:
        observed_at = now
    if expires_at is None:
        from datetime import timedelta

        expires_at = now + timedelta(minutes=5)

    missing: list[str] = []
    if mapping.tick_size is None:
        missing.append("tick_size")
    if mapping.point_size is None:
        missing.append("point_size")
    if mapping.quantity_step is None:
        missing.append("quantity_step")
    if mapping.minimum_quantity is None:
        missing.append("minimum_quantity")
    if missing:
        raise vendor_error(MT5ErrorCode.INVALID_SYMBOL, f"missing spec fields: {', '.join(missing)}")

    return InstrumentSpec(
        schema_version=1,
        instrument_id=Identifier(mapping.canonical_symbol),
        canonical_symbol=Identifier(mapping.canonical_symbol),
        valuation_account=account,
        observed_at=observed_at,
        expires_at=expires_at,
        quote_currency=mapping.quote_currency,
        tick_size=mapping.tick_size,
        point_size=mapping.point_size,
        tick_value=None,
        tick_value_currency=None,
        quantity_step=mapping.quantity_step,
        minimum_quantity=mapping.minimum_quantity,
        display_pip=mapping.display_pip,
    )


PREDEFINED: Final[tuple[SymbolMapping, ...]] = (
    SymbolMapping(
        broker_symbol="XAUUSD",
        canonical_symbol="XAUUSD",
        instrument_kind="spot_metal",
        quote_currency="USD",
        display_pip=Decimal("0.10"),
        tick_size=Decimal("0.01"),
        point_size=Decimal("0.01"),
        quantity_step=Decimal("0.01"),
        minimum_quantity=Decimal("0.01"),
    ),
    SymbolMapping(
        broker_symbol="EURUSD",
        canonical_symbol="EURUSD",
        instrument_kind="fx",
        quote_currency="USD",
        tick_size=Decimal("0.00001"),
        point_size=Decimal("0.00001"),
        quantity_step=Decimal("0.01"),
        minimum_quantity=Decimal("0.01"),
    ),
    SymbolMapping(
        broker_symbol="GBPUSD",
        canonical_symbol="GBPUSD",
        instrument_kind="fx",
        quote_currency="USD",
        tick_size=Decimal("0.00001"),
        point_size=Decimal("0.00001"),
        quantity_step=Decimal("0.01"),
        minimum_quantity=Decimal("0.01"),
    ),
    SymbolMapping(
        broker_symbol="USDJPY",
        canonical_symbol="USDJPY",
        instrument_kind="fx",
        quote_currency="JPY",
        tick_size=Decimal("0.001"),
        point_size=Decimal("0.001"),
        quantity_step=Decimal("0.01"),
        minimum_quantity=Decimal("0.01"),
    ),
)
