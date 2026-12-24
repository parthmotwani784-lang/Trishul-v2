"""MT5 adapter family for TRISHUL V2.

Three operational adapters over a shared MT5 Connector:

- Market Data Adapter  -> BRAHMA
- Account Adapter      -> Multi-Account Manager / Risk Authority / Guardian
- Execution Adapter    -> SHIVA (mock transport only; SimulatedBroker restriction preserved)

All modules use the existing V2 contracts in ``src/trishul/contracts/`` as the wire boundary.
The official MetaTrader5 Python package is NOT imported by default; offline tests use
deterministic mock transport exclusively.
"""

from .connector import BrokerIdentity, MT5Connector, SessionHandle, TerminalIdentity
from .errors import MT5Error, MT5ErrorCode
from .mappings import BrokerSuffixMap, CanonicalInstrumentMap, SymbolMapping
from .transport import (
    ConnectionInfo,
    HealthStatus,
    MockTransport,
    MT5Request,
    MT5Response,
    MT5Transport,
)

__all__ = [
    "MT5Error",
    "MT5ErrorCode",
    "ConnectionInfo",
    "HealthStatus",
    "MT5Request",
    "MT5Response",
    "MT5Transport",
    "MockTransport",
    "MT5Connector",
    "SessionHandle",
    "TerminalIdentity",
    "BrokerIdentity",
    "SymbolMapping",
    "BrokerSuffixMap",
    "CanonicalInstrumentMap",
]

__schema_version__ = 1
