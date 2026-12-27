"""Grader entry point for the Selat Unda Forex Desk entry.

Trading happens on the entrant's own machine (python/main.py). The
sandbox run only needs the signed bind receipt, so this copies
PREDICTED.json from the checkout into the output folder unchanged.
Running it twice leaves the same bytes in place.

Python 3.13, standard library only, no network, no secrets.
"""
import os
import shutil
from pathlib import Path


def receipt_paths() -> tuple[Path, Path]:
    checkout = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    output = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    return checkout / "PREDICTED.json", output / "PREDICTED.json"


def main() -> int:
    source, destination = receipt_paths()
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    size = destination.stat().st_size
    print(f"bind receipt copied: {source} -> {destination} ({size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
