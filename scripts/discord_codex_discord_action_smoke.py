#!/usr/bin/env python3
"""Clean-start wrapper for the live Discord action smoke."""

from __future__ import annotations

import runpy
from pathlib import Path


SCRIPT = Path(__file__).resolve().with_name("qwen_codex_discord_action_smoke.py")

if __name__ == "__main__":
    runpy.run_path(str(SCRIPT), run_name="__main__")
