#!/usr/bin/env python3
"""Clean-start wrapper for the live Discord Codex worker smoke."""

from __future__ import annotations

import runpy
import sys
from pathlib import Path


SCRIPT = Path(__file__).resolve().with_name("qwen_codex_discord_worker_smoke.py")

if __name__ == "__main__":
    sys.argv[0] = str(Path(__file__).resolve())
    runpy.run_path(str(SCRIPT), run_name="__main__")
