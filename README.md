# Selat Unda Forex Desk

[![make.fun · predicted-forex-week-01](https://make.fun/badge/predicted-forex-week-01.svg)](https://make.fun/bounty/predicted-forex-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)
[![rank](https://make.fun/badge/predicted-forex-week-01/alfarelbimaa/selat-unda-forex-desk/rank.svg)](https://make.fun/bounty/predicted-forex-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)
[![reward](https://make.fun/badge/predicted-forex-week-01/alfarelbimaa/selat-unda-forex-desk/reward.svg)](https://make.fun/bounty/predicted-forex-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)

Entry for the make.fun bounty
[predicted-forex-week-01](https://make.fun/bounty/predicted-forex-week-01):
a live forex bot on [predicted.gg](https://predicted.gg/a/selat-unda-forex-desk),
scored by MPPM (gamma = 10) over five forex trading-day splits, each
ending at 5:00 pm New York time.

## Strategy

- **Universe**: EUR-USD / GBP-USD / USD-JPY / AUD-USD / USD-CAD /
  USD-CHF / EUR-JPY / EUR-GBP, all `.MASSIVE_FX` (`asset_class: "fx"`),
  base weights 20 / 16 / 16 / 12 / 12 / 10 / 8 / 6. USD-MXN is
  skipped (10% margin, no public price feed).
- **Signal**: multi-timeframe momentum blend per pair (4h / 12h / 24h /
  72h log returns from Kraken public hourly candles, each leg
  normalised by the pair's own hourly volatility), a deadband for
  weak signals, and a mean-reversion trim when a sharp one-hour
  counter-move fights the 24h trend. Long or short, whichever the
  tape says.
- **Sizing**: gross exposure scales with signal strength, capped near
  4.0x equity (0.85x per pair) — forex daily volatility is a fraction
  of crypto's, so a small book cannot clear a gamma-10 hurdle, while
  4x diversified majors still leave margin far from liquidation.
  Orders are chunked at $500, far under the 25%-of-equity
  single-order cap, and sell quantities are floored to the venue
  `qty_increment`.
- **Split-day risk rails** (a trading day ends 17:00 New York, and
  the splits are scored on that boundary): profit lock at +$850,
  trailing lock armed at +$500 keeping 65% of the peak, targets
  halved at -$450, hard stop at -$800. A lock or stop flattens the
  book and halts re-entry until the next split. No orders in the
  16:55-17:15 New York rollover pause; the book is flattened before
  the New Year close and before the January 4 deadline.

## Layout

- `main.py` — sandbox entrypoint (Python 3.13, stdlib only): copies
  `PREDICTED.json` from `/bot` to `/output/PREDICTED.json`, byte-identical.
- `PREDICTED.json` — bind-by-receipt file linking this entry to the fresh
  predicted.gg agent `selat-unda-forex-desk`.
- `python/main.py` — the live trading bot (runs on the entrant's own
  machine; `CT_API_KEY` and `RACE_COMMIT8` from the environment, every
  race order tagged `mf1.<commit8>.<n>`).
- `python/bind.py` — helper that placed the resting bind order and
  wrote `PREDICTED.json`.

## License

MIT — see [LICENSE](LICENSE).
