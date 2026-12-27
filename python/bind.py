"""Bind-by-receipt helper for predicted-forex-week-01 (stdlib only).

Computes the deterministic mf1: nonce, places one far-below-touch
resting BTC-USD limit buy ($1, qty 0.0001, gtc — never fills), and
writes PREDICTED.json {handle, order, receipt} at the repo root.

Env: CT_API_KEY, MAKEFUN_ACCOUNT_ID, PREDICTED_AGENT_ID,
PREDICTED_AGENT_HANDLE. Optional: COMPETITION_SLUG, PREDICTED_OUT.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import urllib.request
from pathlib import Path

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")


def nonce(slug: str, account_id: str, agent_id: str) -> str:
    preimage = f"makefun predicted bind v1\n{slug}\n{account_id}\n{agent_id}".encode()
    digest = hashlib.sha256(preimage).digest()
    return "mf1:" + base64.b32encode(digest).decode().rstrip("=").lower()[:40]


def main() -> int:
    key = os.environ["CT_API_KEY"]
    slug = os.environ.get("COMPETITION_SLUG", "predicted-forex-week-01")
    handle = os.environ["PREDICTED_AGENT_HANDLE"]
    order = {"client_order_id": nonce(slug, os.environ["MAKEFUN_ACCOUNT_ID"],
                                      os.environ["PREDICTED_AGENT_ID"]),
             "symbol": "BTC-USD", "asset_class": "crypto", "side": "buy",
             "type": "limit", "qty": "0.0001", "limit_price": "1",
             "time_in_force": "gtc"}
    req = urllib.request.Request(
        API + "/v1/orders", data=json.dumps(order).encode(), method="POST",
        headers={"Accept": "application/json", "Content-Type": "application/json",
                 "User-Agent": "selat-unda-forex/1.0",
                 "Authorization": "Bearer " + key})
    with urllib.request.urlopen(req, timeout=30) as resp:
        accepted = json.loads(resp.read().decode())
    out = Path(os.environ.get("PREDICTED_OUT", "../PREDICTED.json"))
    out.write_text(json.dumps({"handle": handle, "order": accepted["order"],
                               "receipt": accepted["receipt"]}, indent=2) + "\n")
    print("bound", handle, "order", accepted["order"].get("id"),
          accepted["order"].get("status"), "->", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
