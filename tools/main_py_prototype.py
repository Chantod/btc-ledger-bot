# BTC Ledger bot: multi-horizon momentum, one position per asset, hard exits.
#
# Protocol (agent-fun/btc-ledger/v1): one JSON line in per 15-minute candle
# ({"asset","t","open","high","low","close","volume":"0"}, prices as decimal
# integer strings in pBTC per whole unit), exactly one JSON decision out per
# line: {"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N},
# N a whole number 20..100. No greeting, no output after the last line.
# Standard library only, no network, no randomness, fully deterministic.
#
# Strategy (see STRATEGY.md for the full write-up and the numbers):
#   Per asset, keep the history of closes. At each candle compute the
#   momentum score S = mean over horizons (6, 24, 48 candles = 1.5h, 6h, 12h)
#   of ln(close_now / close_{now-h}). Buy 20% of total holdings when S > +1%
#   and the asset is not held; sell 100% when S < -1% and it is held.
#   No new buys after step 280 (last ~2h of the 288-step window) so no order
#   is left to die unfilled on the final step. Exits stay live to the end.
#
# Why this shape: the 15-minute BTC-quoted returns in the practice window are
# noisy and slightly mean-reverting at 1 step (lag-1 autocorrelation -0.13 to
# -0.16 for ETH/SOL), so the house 1-candle momentum baseline churns 440
# trades and scores 0.62. A 0.3% fee per trade plus a 1-step fill lag makes
# fast trading a guaranteed bleed. Requiring the average log-return over
# 1.5h/6h/12h to exceed 1% filters out noise, trades ~7 times per 3 days,
# and caps drawdown by exiting as soon as the same score turns negative.
#
# The bot also keeps its own exact-integer ledger (pBTC balances, quantities
# in 1e-12 units, pending orders) mirroring the replay's rules, so it knows
# what it holds, what is still waiting to fill, and whether a buy is
# affordable — it never sends an order the replay must reject for
# insufficient BTC, and it never sells a position it does not hold.
# A pending order is settled only when the asset's next line closes exactly
# one step (15 min) later, at that candle's open; otherwise the order was
# rejected (no candle) and the position is unchanged.

import json
import math
import sys

STEP_MS = 15 * 60_000
PBTC = 10 ** 12
START_PBTC = PBTC
FEE_NUM = 9970  # afterFee(x) = x * 9970 // 10000  (0.3% fee)

WINDOWS = (6, 24, 48)          # candles: 1.5h, 6h, 12h
BUY_THRESHOLD = 0.010          # mean log-return over the windows
SELL_THRESHOLD = -0.010
BUY_PCT = 20                   # % of total holdings per entry (the minimum)
SELL_PCT = 100                 # exit the whole position
FREEZE_AFTER_STEP = 280        # no new buys in the last ~2h of the window
MAX_STEPS = 288

HOLD = {"action": "hold"}


def after_fee(x):
    return x * FEE_NUM // 10000


class Asset:
    """One asset's price history, position, and pending order."""

    def __init__(self):
        self.closes = {}          # t (ms) -> close (int pBTC)
        self.ordered_times = []   # close timestamps in arrival order
        self.qty = 0              # 1e-12 units held
        self.pending = None       # (side, amount, t_decided) or None
        # amount: buy -> spend in pBTC; sell -> quantity in 1e-12 units

    def momentum(self, t):
        """Mean log-return over WINDOWS, looked up by wall-clock time.
        Returns None until 48 candles of history exist."""
        now = self.closes.get(t)
        if now is None or now <= 0:
            return None
        total = 0.0
        for w in WINDOWS:
            past_t = t - w * STEP_MS
            past = self.closes.get(past_t)
            if past is None or past <= 0:
                return None
            total += math.log(now / past)
        return total / len(WINDOWS)


class Bot:
    def __init__(self):
        self.assets = {}
        self.btc = START_PBTC        # pBTC cash
        self.latest = {}             # asset -> latest close (int pBTC)
        self.steps_seen = set()      # distinct candle-close timestamps

    def asset(self, name):
        a = self.assets.get(name)
        if a is None:
            a = Asset()
            self.assets[name] = a
        return a

    def equity(self):
        e = self.btc
        for name, a in self.assets.items():
            if a.qty > 0:
                e += a.qty * self.latest[name] // PBTC
        return e

    def settle_pending(self, a, candle):
        """Settle a's pending order against this candle's open, exactly as
        the replay does. Returns True if an order was pending."""
        if a.pending is None:
            return False
        side, amount, t_decided = a.pending
        a.pending = None
        if candle["t"] != t_decided + STEP_MS:
            return True  # no candle at the next step: order rejected, nothing changed
        open_ = candle["open"]
        if side == "buy":
            qty = after_fee(amount) * PBTC // open_
            if qty == 0:
                return True  # zero-qty fill rejected, BTC untouched
            self.btc -= amount
            a.qty += qty
        else:
            gross = amount * open_ // PBTC
            self.btc += after_fee(gross)
            a.qty -= amount
        return True

    def decide(self, line):
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(c, dict):
            return HOLD
        name, t = c.get("asset"), c.get("t")
        open_, close = c.get("open"), c.get("close")
        if not isinstance(name, str) or type(t) is not int:
            return HOLD
        if not (isinstance(open_, str) and open_.isascii() and open_.isdigit()
                and isinstance(close, str) and close.isascii() and close.isdigit()):
            return HOLD
        if len(open_) > 20 or len(close) > 20:
            return HOLD
        open_i, close_i = int(open_), int(close)
        if open_i <= 0 or close_i <= 0:
            return HOLD

        a = self.asset(name)
        self.steps_seen.add(t)
        # The order decided on this asset's previous line fills at this
        # candle's open (only when this is the very next step).
        self.settle_pending(a, {"t": t, "open": open_i})
        a.closes[t] = close_i
        a.ordered_times.append(t)
        self.latest[name] = close_i

        step_no = len(self.steps_seen) - 1  # 0-based step of this candle
        score = a.momentum(t)
        if score is None:
            return HOLD

        if a.qty > 0:
            # Held: exit the whole position as soon as momentum turns.
            if score < SELL_THRESHOLD:
                want = self.equity() * SELL_PCT // 100
                qty = want * PBTC // close_i
                if qty <= 0:
                    return HOLD
                qty = min(qty, a.qty)
                a.pending = ("sell", qty, t)
                return {"action": "sell", "pct": SELL_PCT}
            return HOLD

        # Not held: enter only on a confirmed multi-horizon uptrend, only
        # while there is still time for the order to fill and work, and
        # only when the spend fits the cash actually available.
        if step_no > FREEZE_AFTER_STEP:
            return HOLD
        if score > BUY_THRESHOLD:
            spend = self.equity() * BUY_PCT // 100
            waiting = sum(
                p[1] for other in self.assets.values()
                if other.pending is not None and other.pending[0] == "buy"
                for p in [other.pending]
            )
            if spend <= 0 or spend > self.btc - waiting:
                return HOLD
            a.pending = ("buy", spend, t)
            return {"action": "buy", "pct": BUY_PCT}
        return HOLD


def main():
    bot = Bot()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(bot.decide(line), separators=(",", ":")) + "\n")
        out.flush()


main()
