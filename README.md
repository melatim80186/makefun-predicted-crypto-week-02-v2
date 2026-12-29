# Fade the Extreme — predicted-crypto-week-02 (V2)

[![make.fun](https://make.fun/badge/predicted-crypto-week-02.svg)](https://make.fun/bounty/predicted-crypto-week-02)
[![rank](https://make.fun/badge/predicted-crypto-week-02/melatim80186/makefun-predicted-crypto-week-02-v2/rank.svg)](https://make.fun/bounty/predicted-crypto-week-02)
[![reward](https://make.fun/badge/predicted-crypto-week-02/melatim80186/makefun-predicted-crypto-week-02-v2/reward.svg)](https://make.fun/bounty/predicted-crypto-week-02)

One concentrated perpetual fade per UTC day on predicted.gg:

- Pick the coin with the strongest 24h volatility-normalized momentum
  (23-coin Hyperliquid universe, hourly candles).
- Trade **against** the extreme move at 4.0x gross notional, in
  20%-of-equity chunks tagged `mf1.<commit8>.<n>`.
- Bank the day at **+5%** equity, disaster-stop at **-15%**, flatten
  before UTC midnight (and 30 minutes before the race deadline).
- One clean decision per daily MPPM scoring split; positions are
  reconciled against the venue on every tick.

Why fade with a wide disaster stop: walk-forward backtests over 208 days
of hourly data (MPPM gamma=10 over the remaining splits) showed tight
stops destroy the right tail — extreme movers often push further before
reverting — while a high profit-lock plus a wide disaster stop kept the
best probability of clearing the paid bar. Median outcome is deeply
negative; this is a right-tail design for a winner-takes-most board.

`bot.py` is the live bot (stdlib only, runs on the entrant's machine);
`main.py` is the sandbox entrypoint copying `PREDICTED.json` to `/output`.
