"""SWR0503 - output-first Indian equity swing-trading research engine.

Decision-support only. This package never executes trades, accesses broker
accounts, or moves capital. See swr0503_foundation_pack_v0.1.0/ for the
governing specification.
"""

from swr0503.domain import SCHEMA_VERSION, TOOL_VERSION

__all__ = ["SCHEMA_VERSION", "TOOL_VERSION"]
