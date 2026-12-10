"""Pytest root conftest.

Provides a lightweight ``MetaTrader5`` stub so that ``config.settings`` (which
hard-imports ``mt5`` at module load) can be imported in this offline/CI
environment where the real MetaTrader5 package is unavailable (it is a
Windows-only, non-PyPI distribution).
"""

import sys
import types

_MT5_STUB = types.ModuleType("MetaTrader5")
_MT5_STUB.TIMEFRAME_M1 = 1
_MT5_STUB.TIMEFRAME_M3 = 3
_MT5_STUB.TIMEFRAME_M5 = 5
_MT5_STUB.TIMEFRAME_M15 = 15
_MT5_STUB.TIMEFRAME_M30 = 30
_MT5_STUB.TIMEFRAME_H1 = 16385
_MT5_STUB.TIMEFRAME_H2 = 16387
_MT5_STUB.TIMEFRAME_H4 = 16388
_MT5_STUB.TIMEFRAME_D1 = 16408
_MT5_STUB.TIMEFRAME_W1 = 16409
_MT5_STUB.TIMEFRAME_MN1 = 16415
_MT5_STUB.TIMEFRAME_MN = 16415
sys.modules.setdefault("MetaTrader5", _MT5_STUB)
