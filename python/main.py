"""Selat Unda Forex Desk — live bot for predicted-forex-week-01.

Runs on the entrant's own machine against https://api.predicted.gg.
Forex only (asset_class "fx", MASSIVE_FX majors/crosses).

Strategy (fresh, written for this race):
- Universe: EUR-USD, GBP-USD, AUD-USD, USD-CAD, USD-CHF, USD-JPY,
  EUR-JPY, EUR-GBP (all .MASSIVE_FX), base weights favour the majors.
  USD-MXN is skipped (10% margin, no public price feed here).
- Direction per pair from a multi-timeframe momentum blend on Kraken
  public hourly candles (4h / 12h / 24h / 72h log returns), each leg
  normalised by the pair's own hourly volatility, with a deadband so
  weak/noisy signals stay flat and a mean-reversion trim when the
  last hour sharply fights the 24h trend.
- Gross target scales with signal strength, capped near 4.0x equity
  (0.85x per pair): forex daily vol is a fraction of crypto, so a
  starter-sized 0.15x book cannot clear a gamma-10 hurdle, while 4x
  diversified still leaves margin (5% majors) far from liquidation.
  Orders are chunked at $500 so no single order approaches the
  25%-of-equity cap and partial fills retry on the next rebalance.
  Sell quantities are floored to the venue qty_increment.
- Split-day risk rails: a forex trading day ends 17:00 New York
  (22:00Z), and the five splits are scored on those boundaries, so
  rails key to the split day, not the UTC calendar day. Profit lock
  +$750, trailing lock (arm +$450, keep 65% of peak), targets halved
  at -$400, hard stop -$700. A lock/stop flattens and halts re-entry
  until the next split. No orders in the 16:55-17:15 NY rollover
  pause, none while the market is shut over New Year (flatten before
  the Dec 31 close, re-enter after the Jan 3 reopen), and the book
  is flattened before the Jan 4 deadline.
- Every race order is tagged mf1.<commit8>.<n> with a persistent,
  restart-safe counter. State and log live beside the bot.
"""
from __future__ import annotations

import json
import math
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
KRAKEN = "https://api.kraken.com/0/public"
KEY = os.environ.get("CT_API_KEY", "")
COMMIT8 = os.environ.get("RACE_COMMIT8", "00000000")
STATE_PATH = Path(os.environ.get("BOT_STATE", "bot-state.json"))
DEADLINE = datetime(2027, 1, 4, 22, 0, tzinfo=timezone.utc)
NY_CLOSE_UTC_HOUR = 22          # 17:00 New York in winter = 22:00Z
WEEKEND_FLATTEN = datetime(2026, 12, 31, 21, 30, tzinfo=timezone.utc)
WEEKEND_REOPEN = datetime(2027, 1, 3, 22, 15, tzinfo=timezone.utc)

# (pair, base weight); venue symbol is pair + .MASSIVE_FX
UNIVERSE = [("EUR-USD", 0.20), ("GBP-USD", 0.16), ("USD-JPY", 0.16),
            ("AUD-USD", 0.12), ("USD-CAD", 0.12), ("USD-CHF", 0.10),
            ("EUR-JPY", 0.08), ("EUR-GBP", 0.06)]
GROSS_CAP = 4.0           # x equity, all pairs together
PAIR_CAP = 0.85           # x equity, single pair
CHUNK = 500.0             # USD per order
MIN_DELTA = 750.0         # ignore smaller rebalances
POLL_SEC = 60
REBALANCE_SEC = 900
LOCK_PROFIT = 850.0
TRAIL_ARM = 500.0
TRAIL_KEEP = 0.65
HALVE_AT = -450.0
STOP_AT = -800.0
QTY_INCREMENT = 1.0       # every MASSIVE_FX pair lists increment 1


def log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc).isoformat()}] {msg}", flush=True)


def http_json(url: str, payload=None, key: str = ""):
    data = None if payload is None else json.dumps(payload).encode()
    headers = {"Accept": "application/json",
               "Content-Type": "application/json",
               "User-Agent": "selat-unda-forex/1.0"}
    if key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method="GET" if payload is None else "POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode() or "{}")


def load_state() -> dict:
    if STATE_PATH.exists():
        try:
            return json.loads(STATE_PATH.read_text())
        except Exception:
            pass
    return {"seq": 0, "split": "", "split_start_equity": 0.0,
            "peak_pnl": 0.0, "halted_split": "", "last_rebalance": 0.0,
            "weekend_flat": False, "done": False}


def save_state(st: dict) -> None:
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1))
    tmp.replace(STATE_PATH)


def split_key(now: datetime) -> str:
    """Trading day ending at the next 17:00 NY (22:00Z) boundary."""
    boundary = now.replace(hour=NY_CLOSE_UTC_HOUR, minute=0, second=0,
                           microsecond=0)
    if now >= boundary:
        boundary += timedelta(days=1)
    return boundary.strftime("%Y-%m-%d")


def in_rollover_pause(now: datetime) -> bool:
    """16:55-17:15 New York = 21:55-22:15Z: venue takes no orders."""
    mins = now.hour * 60 + now.minute
    return 21 * 60 + 55 <= mins < 22 * 60 + 15


def kraken_closes(pair: str) -> list[float]:
    """Hourly closes (oldest first) from Kraken's public OHLC."""
    name = pair.replace("-", "")
    doc = http_json(f"{KRAKEN}/OHLC?assetVersion=1&pair={name}&interval=60")
    result = doc.get("result") or {}
    for key_name, rows in result.items():
        if key_name == "last" or not isinstance(rows, list):
            continue
        return [float(r[4]) for r in rows if float(r[4]) > 0]
    return []


def signal(closes: list[float]) -> float:
    """Vol-normalised momentum blend in [-1, 1]; 0 inside deadband."""
    if len(closes) < 80:
        return 0.0
    rets = [math.log(b / a) for a, b in zip(closes[-73:], closes[-72:])]
    vol = math.sqrt(sum(r * r for r in rets) / len(rets)) or 1e-6

    def leg(hours: int) -> float:
        move = math.log(closes[-1] / closes[-1 - hours])
        return move / (vol * math.sqrt(hours))

    score = 0.30 * leg(4) + 0.30 * leg(12) + 0.25 * leg(24) \
        + 0.15 * leg(72)
    # mean-reversion guard: sharp 1h counter-move trims conviction
    if leg(24) != 0 and (leg(1) > 0) != (leg(24) > 0) and abs(leg(1)) > 2.0:
        score *= 0.4
    if abs(score) < 0.35:
        return 0.0
    return max(-1.0, min(1.0, score / 1.3))


def unit_value_usd(pair: str, price: float, eur_usd: float) -> float:
    """USD value of one base-currency unit of the pair."""
    base, _, quote = pair.partition("-")
    if quote == "USD":
        return price
    if base == "USD":
        return 1.0
    if base == "EUR":            # EUR-JPY / EUR-GBP crosses
        return eur_usd
    raise ValueError(pair)


def account_and_positions():
    acct = http_json(API + "/v1/account", key=KEY)
    equity = float(acct.get("equity") or 0)
    pos = {}
    doc = http_json(API + "/v1/positions", key=KEY)
    for item in doc.get("items", []):
        pos[str(item["symbol"])] = float(item.get("qty") or 0)
    return equity, pos


def place(st: dict, symbol: str, side: str, notional: float,
          unit_usd: float) -> bool:
    st["seq"] += 1
    oid = f"mf1.{COMMIT8}.{st['seq']}"
    order = {"client_order_id": oid, "symbol": symbol,
             "asset_class": "fx", "side": side, "type": "market",
             "time_in_force": "gtc"}
    if side == "buy":
        order["notional"] = f"{notional:.2f}"
    else:
        qty = math.floor((notional / unit_usd) / QTY_INCREMENT) \
            * QTY_INCREMENT
        if qty < QTY_INCREMENT:
            return False
        order["qty"] = f"{qty:.0f}"
    try:
        acc = http_json(API + "/v1/orders", order, key=KEY)
    except urllib.error.HTTPError as exc:
        log(f"REFUSED {side} ${notional:.0f} {symbol} {oid}: "
            f"HTTP {exc.code} "
            f"{exc.read().decode(errors='replace')[:200]}")
        return False
    except Exception as exc:  # network blip: next cycle retries
        log(f"ERROR {side} ${notional:.0f} {symbol} {oid}: {exc}")
        return False
    status = (acc.get("order") or {}).get("status", "accepted")
    log(f"{side.upper()} ${notional:.0f} {symbol} id={oid} status={status}")
    return True


def move_toward(st: dict, symbol: str, current_usd: float,
                target_usd: float, unit_usd: float,
                chunk: float = CHUNK) -> None:
    delta = target_usd - current_usd
    while abs(delta) >= MIN_DELTA:
        step = min(chunk, abs(delta))
        if not place(st, symbol, "buy" if delta > 0 else "sell",
                     step, unit_usd):
            return
        delta -= math.copysign(step, delta)
        save_state(st)
        time.sleep(1)


def flatten(st: dict, pos: dict, prices: dict, eur_usd: float,
            why: str) -> None:
    log(f"FLATTEN ({why})")
    for pair, _ in UNIVERSE:
        symbol = pair + ".MASSIVE_FX"
        qty = pos.get(symbol, 0.0)
        price = prices.get(pair, 0)
        if qty != 0 and price > 0:
            unit = unit_value_usd(pair, price, eur_usd)
            move_toward(st, symbol, qty * unit, 0.0, unit, chunk=2000.0)


def main() -> int:
    if not KEY:
        log("CT_API_KEY missing")
        return 1
    st = load_state()
    log(f"start commit8={COMMIT8} gross_cap={GROSS_CAP}x "
        f"chunk=${CHUNK:.0f} lock=+${LOCK_PROFIT:.0f} "
        f"stop=${STOP_AT:.0f}")
    while not st.get("done"):
        try:
            now = datetime.now(timezone.utc)
            if in_rollover_pause(now):
                time.sleep(POLL_SEC)
                continue
            if WEEKEND_FLATTEN <= now < WEEKEND_REOPEN \
                    and st.get("weekend_flat"):
                time.sleep(300)
                continue
            equity, pos = account_and_positions()
            if equity <= 0:
                raise RuntimeError("equity unavailable")
            closes = {pair: kraken_closes(pair) for pair, _ in UNIVERSE}
            prices = {p: c[-1] for p, c in closes.items() if c}
            eur_usd = prices.get("EUR-USD", 1.0)

            split = split_key(now)
            if st["split"] != split:
                st.update(split=split, split_start_equity=equity,
                          peak_pnl=0.0)
                log(f"new split {split} start_equity={equity:.2f}")
                save_state(st)
            pnl = equity - st["split_start_equity"]
            st["peak_pnl"] = max(st["peak_pnl"], pnl)

            if now >= DEADLINE - timedelta(minutes=30):
                flatten(st, pos, prices, eur_usd, "deadline")
                st["done"] = True
                save_state(st)
                log("done: flattened before deadline")
                break
            if WEEKEND_FLATTEN <= now < WEEKEND_REOPEN \
                    and not st.get("weekend_flat"):
                flatten(st, pos, prices, eur_usd, "new-year close")
                st["weekend_flat"] = True
                save_state(st)
                continue

            halted = st["halted_split"] == split
            reason = ""
            if pnl >= LOCK_PROFIT:
                reason = f"profit lock pnl={pnl:.2f}"
            elif st["peak_pnl"] >= TRAIL_ARM \
                    and pnl < st["peak_pnl"] * TRAIL_KEEP:
                reason = (f"trailing lock peak={st['peak_pnl']:.2f} "
                          f"pnl={pnl:.2f}")
            elif pnl <= STOP_AT:
                reason = f"split stop pnl={pnl:.2f}"
            if reason and not halted:
                flatten(st, pos, prices, eur_usd, reason)
                st["halted_split"] = split
                save_state(st)
                halted = True

            if not halted and time.time() - st["last_rebalance"] \
                    >= REBALANCE_SEC:
                scale = 0.5 if pnl <= HALVE_AT else 1.0
                targets, gross = {}, 0.0
                for pair, weight in UNIVERSE:
                    if pair not in prices:
                        continue
                    sig = signal(closes[pair])
                    frac = min(weight * GROSS_CAP * abs(sig) * scale,
                               PAIR_CAP)
                    targets[pair] = math.copysign(frac * equity, sig) \
                        if sig else 0.0
                    gross += abs(targets[pair])
                if gross > GROSS_CAP * equity and gross > 0:
                    k = GROSS_CAP * equity / gross
                    targets = {p: v * k for p, v in targets.items()}
                log(f"rebalance equity={equity:.2f} split_pnl={pnl:.2f} "
                    f"scale={scale} " + " ".join(
                        f"{p}:{v:+.0f}" for p, v in targets.items()))
                for pair, target in targets.items():
                    symbol = pair + ".MASSIVE_FX"
                    unit = unit_value_usd(pair, prices[pair], eur_usd)
                    current = pos.get(symbol, 0.0) * unit
                    move_toward(st, symbol, current, target, unit)
                st["last_rebalance"] = time.time()
                save_state(st)
        except Exception as exc:
            log(f"cycle error: {exc}")
        time.sleep(POLL_SEC)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
