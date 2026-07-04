"""Compatibility shim for the pre-cleanstart router module name.

The product runtime is now `gateway.codex_orchestrator`. Existing tests,
scripts, and older Gateway imports can keep importing `gateway.qwen_codex_router`
while the migration removes Qwen from the critical path.
"""

from gateway import codex_orchestrator as _codex_orchestrator
from gateway.codex_orchestrator import *  # noqa: F401,F403

_latest_ledger_summary = _codex_orchestrator._latest_ledger_summary
