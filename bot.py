"""Fade-the-Extreme: one concentrated perpetual fade per UTC day.

Strategy (walk-forward selected, see repo README): pick the coin with the
strongest 24h volatility-normalized momentum, trade AGAINST it at 4.0x gross
notional, bank the day at +5% equity, disaster-stop at -15%, flatten before
UTC midnight. One clean decision per daily scoring split.

Runs on the entrant's machine against predicted.gg; prices from the public
Hyperliquid info API. Standard library only. Environment: CT_API_KEY,
RACE_COMMIT8, STATE_FILE.
"""

import json
import math
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

API = os.environ.get("CT_API_URL", "https://api.predicted.gg").rstrip("/")
HL = "https://api.hyperliquid.xyz/info"
KEY = os.environ.get("CT_API_KEY", "")
COMMIT8 = os.environ.get("RACE_COMMIT8", "dev00000")
STATE_FILE = os.environ.get("STATE_FILE", "bot-state.json")
UA = "fade-the-extreme-v2"

UNIVERSE = ["ADA", "APT", "ARB", "AVAX", "BCH", "BTC", "DOGE", "ENA", "ETH",
            "HYPE", "INJ", "LINK", "LTC", "NEAR", "OP", "SEI", "SOL", "SUI",
            "TAO", "WIF", "XMR", "XRP", "ZEC"]
GROSS = 4.0
CHUNK = 0.20
LOCK = 0.05
DISASTER = -0.15
ENTRY_LAST_HOUR = 20
FLATTEN_HOUR = 23
DEADLINE = datetime(2027, 1, 4, 21, 30, tzinfo=timezone.utc)


def http_json(url, payload=None, auth=False, tries=3):
    last = None
    for attempt in range(tries):
        headers = {"Accept": "application/json", "User-Agent": UA}
        data = None
        if payload is not None:
            data = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"
        if auth:
            headers["Authorization"] = "Bearer " + KEY
        req = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            body = exc.read().decode(errors="replace")
            if exc.code in (400, 401, 403, 404, 409, 422):
                raise RuntimeError(f"HTTP {exc.code} {url}: {body[:300]}") from exc
            last = RuntimeError(f"HTTP {exc.code} {url}: {body[:200]}")
        except Exception as exc:  # reset / truncated / timeout: retry
            last = exc
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"fetch failed {url}: {last}")


def load_state():
    try:
        with open(STATE_FILE) as fh:
            return json.load(fh)
    except Exception:
        return {"counter": 0, "date": None, "phase": "idle",
                "day_start_equity": None, "symbol": None, "side": None}


def save_state(state):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(state, fh, indent=2)
    os.replace(tmp, STATE_FILE)


def account():
    return http_json(API + "/v1/account", auth=True)


def positions():
    data = http_json(API + "/v1/positions", auth=True)
    return data.get("items", [])


def send_order(state, symbol, side, effect, notional=None, qty=None):
    state["counter"] += 1
    cid = f"mf1.{COMMIT8}.{state['counter']}"
    save_state(state)
    body = {"client_order_id": cid, "symbol": symbol, "asset_class": "crypto",
            "side": side, "type": "market", "time_in_force": "day",
            "position_effect": effect}
    if qty is not None:
        body["qty"] = f"{qty:.8f}"
    else:
        body["notional"] = f"{notional:.2f}"
    print(f"ORDER {cid} {side} {symbol} effect={effect} "
          f"notional={body.get('notional')} qty={body.get('qty')}", flush=True)
    return http_json(API + "/v1/orders", payload=body, auth=True)


def flatten_all(state, held, equity=100000.0):
    for pos in held:
        qty = abs(float(pos.get("qty", 0)))
        if qty <= 0:
            continue
        side = "sell" if float(pos.get("qty", 0)) > 0 else "buy"
        value = abs(float(pos.get("market_value") or pos.get("cost_basis") or 0))
        # keep every close order under the venue's 25%-of-equity order cap
        chunks = max(1, math.ceil(value / (0.22 * equity))) if value else 1
        chunks = max(1, min(24, chunks))
        for _ in range(chunks):
            send_order(state, pos["symbol"], side, "close", qty=qty / chunks)
    print("flattened", len(held), "positions", flush=True)


def ranked_candidates(now):
    end_ms = int(now.timestamp() * 1000)
    start_ms = end_ms - 30 * 3600 * 1000
    scored = []
    for coin in UNIVERSE:
        try:
            candles = http_json(HL, payload={
                "type": "candleSnapshot",
                "req": {"coin": coin, "interval": "1h",
                        "startTime": start_ms, "endTime": end_ms}}, tries=2)
        except Exception as exc:
            print("price skip", coin, exc, flush=True)
            continue
        closes = [float(c["c"]) for c in candles if float(c["c"]) > 0]
        if len(closes) < 26:
            continue
        mom = math.log(closes[-1] / closes[-25])
        rets = [math.log(closes[i] / closes[i - 1]) for i in range(len(closes) - 24, len(closes))]
        vol = statistics.pstdev(rets) or 1e-9
        scored.append((abs(mom) / (vol * math.sqrt(24)), coin, mom))
    scored.sort(reverse=True)
    return scored


def enter(state, equity, now):
    for score, coin, mom in ranked_candidates(now):
        symbol = coin + "-PERP.HYPERLIQUID"
        side = "sell" if mom > 0 else "buy"  # fade the extreme move
        n_chunks = int(round(GROSS / CHUNK))
        sent = 0
        try:
            for _ in range(n_chunks):
                send_order(state, symbol, side, "open", notional=CHUNK * equity)
                sent += 1
        except RuntimeError as exc:
            print("entry rejected", symbol, "after", sent, "chunks:", exc, flush=True)
            if sent == 0:
                continue  # symbol not tradable here: next candidate
            break  # partial position stands; reconciled next tick
        state.update({"symbol": symbol, "side": side, "phase": "in"})
        save_state(state)
        print(f"entered {symbol} {side} score={score:.2f} mom24={mom:+.3f} "
              f"chunks={sent}", flush=True)
        return True
    print("no candidate could be entered", flush=True)
    return False


def main():
    if not KEY:
        print("CT_API_KEY missing", file=sys.stderr)
        return 2
    now = datetime.now(timezone.utc)
    today = now.date().isoformat()
    state = load_state()
    acct = account()
    equity = float(acct["equity"])
    held = positions()
    print(f"tick {now.isoformat()} equity={equity:.2f} positions={len(held)} "
          f"state={state.get('date')}/{state.get('phase')} counter={state['counter']}",
          flush=True)

    if state.get("date") != today:
        if held:
            flatten_all(state, held, equity)
            held = positions()
        state.update({"date": today, "phase": "idle",
                      "day_start_equity": equity, "symbol": None, "side": None})
        save_state(state)

    if now >= DEADLINE:
        if held:
            flatten_all(state, held, equity)
        state["phase"] = "done"
        save_state(state)
        print("deadline flatten done", flush=True)
        return 0

    if state["phase"] == "in":
        start = state.get("day_start_equity") or equity
        pnl = equity / start - 1
        print(f"in position day pnl={pnl:+.3%}", flush=True)
        if not held:
            state["phase"] = "done"
            save_state(state)
            print("position gone externally; day done", flush=True)
        elif pnl >= LOCK or pnl <= DISASTER or now.hour >= FLATTEN_HOUR:
            flatten_all(state, held, equity)
            state["phase"] = "done"
            save_state(state)
            print(f"banked/flattened at pnl={pnl:+.3%}", flush=True)
        return 0

    if state["phase"] == "idle":
        if held:
            flatten_all(state, held, equity)
            return 0
        if now.hour > ENTRY_LAST_HOUR:
            print("past entry cutoff; idle until tomorrow", flush=True)
            return 0
        state["day_start_equity"] = equity
        save_state(state)
        if not enter(state, equity, now):
            state["phase"] = "done"
            save_state(state)
        return 0

    print("day done; nothing to do", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
