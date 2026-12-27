"""Sandbox entrypoint for predicted-forex-week-01 (Python 3.13, stdlib only).

Copies PREDICTED.json from the repository root (/bot) to
/output/PREDICTED.json, byte-identical, so the grader can verify the
bind-by-receipt file. Live trading runs on the entrant's own machine
(python/main.py); this sandbox has no network and no secrets.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def main() -> int:
    bot_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    output_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    output_dir.mkdir(parents=True, exist_ok=True)
    src = bot_dir / "PREDICTED.json"
    dst = output_dir / "PREDICTED.json"
    try:
        shutil.copyfile(src, dst)
    except OSError as exc:
        print(f"PREDICTED.json could not be copied from {bot_dir}: {exc}",
              file=sys.stderr)
        return 1
    print(f"copied {src} -> {dst} ({dst.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
