"""Backtest driver: feeds the practice window (kit dataset, Dec 1-4 2026,
288 x 15-min steps) to the real bot subprocess (node main.ts),
one line at a time, then scores its decisions with an exact-integer
replica of the make.fun LedgerEngine (ledger.ts / RULES.txt).

Outputs (next to this script's parent dir):
  trade_log.csv   - every fill + the forced closing sale, in replay order
  equity_curve.csv - equity (pBTC) after each step, plus final F
Prints the score summary. Run: python3 tools/run_backtest.py
"""
import csv
import gzip
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KIT = Path("/tmp/btc-kit/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4-kit/dataset/candles")
UNIVERSE = ["ETH", "SOL", "RAY"]
PBTC = 10 ** 12
START = PBTC


def load_series():
    def load(a):
        with gzip.open(KIT / (a + ".ndjson.gz"), "rt") as f:
            return [json.loads(l) for l in f]
    btc = {r["t"]: r for r in load("BTC")}
    data = {a: load(a) for a in UNIVERSE}
    steps = []
    for k in range(288):
        step = []
        for a in UNIVERSE:
            r = data[a][k]
            b = btc[r["t"]]
            o = int(r["o"]) * PBTC // int(b["o"])
            c = int(r["c"]) * PBTC // int(b["c"])
            h = max(o, c, int(r["h"]) * PBTC // int(b["l"]))
            l = min(o, c, int(r["l"]) * PBTC // int(b["h"]))
            step.append({"asset": a, "t": r["t"], "open": o, "high": h,
                         "low": l, "close": c, "volume": "0"})
        steps.append(step)
    return steps


def after_fee(x):
    return x * 9970 // 10000


def replay(steps, decisions):
    """Exact replica of LedgerEngine.run + scoreOf. decisions: list per step
    of {asset: decision-dict}. Returns (summary, fills, curve)."""
    btc = START
    qty = {a: 0 for a in UNIVERSE}
    latest = {}
    pending = []
    curve = [START]
    fills = []
    trades = 0
    last = len(steps) - 1

    def equity():
        e = btc
        for a, q in qty.items():
            if q > 0:
                e += q * latest[a] // PBTC
        return e

    for k, step in enumerate(steps):
        opens = {c["asset"]: c["open"] for c in step}
        for (asset, side, amount, dk) in pending:
            if asset not in opens:
                continue
            op = opens[asset]
            if side == "buy":
                q = after_fee(amount) * PBTC // op
                if q == 0:
                    continue
                btc -= amount
                qty[asset] += q
                trades += 1
                fills.append({"step": k, "t": step[0]["t"], "asset": asset,
                              "side": "buy", "price_pbtc": op, "qty_1e12": q,
                              "btc_pbtc": amount, "fee_pbtc": amount - after_fee(amount),
                              "decided_step": dk})
            else:
                gross = amount * op // PBTC
                got = after_fee(gross)
                btc += got
                qty[asset] -= amount
                trades += 1
                fills.append({"step": k, "t": step[0]["t"], "asset": asset,
                              "side": "sell", "price_pbtc": op, "qty_1e12": amount,
                              "btc_pbtc": got, "fee_pbtc": gross - got,
                              "decided_step": dk})
        pending = []
        for cd in step:
            latest[cd["asset"]] = cd["close"]
            d = decisions[k][cd["asset"]]
            if d.get("action") == "hold" or k == last:
                continue
            want = equity() * d["pct"] // 100
            if d["action"] == "buy":
                waiting = sum(a for (as_, s, a, _) in pending if s == "buy")
                if want > btc - waiting:
                    continue
                pending.append((cd["asset"], "buy", want, k))
            else:
                selling = sum(a for (as_, s, a, _) in pending
                              if s == "sell" and as_ == cd["asset"])
                left = qty[cd["asset"]] - selling
                if left <= 0:
                    continue
                q = want * PBTC // cd["close"]
                if q == 0:
                    continue
                pending.append((cd["asset"], "sell", min(q, left), k))
        curve.append(equity())
    closes = []
    for a in UNIVERSE:
        q = qty[a]
        if q == 0:
            continue
        gross = q * latest[a] // PBTC
        got = after_fee(gross)
        btc += got
        closes.append({"step": last, "t": steps[last][0]["t"], "asset": a,
                       "side": "close", "price_pbtc": latest[a], "qty_1e12": q,
                       "btc_pbtc": got, "fee_pbtc": gross - got,
                       "decided_step": None})
    curve.append(btc)
    peak = curve[0]
    num, den = 1, 1
    for e in curve:
        peak = max(peak, e)
        if e * den < num * peak:
            num, den = e, peak
    summary = {"final_btc": btc / 1e12, "score_btc": btc * num // den / 1e12,
               "drawdown": (den - num) / den, "trades": trades,
               "fills": len(fills), "closes": len(closes)}
    return summary, fills, closes, curve


def main():
    steps = load_series()
    lines = []
    for step in steps:
        for cd in step:
            lines.append(json.dumps(cd, separators=(",", ":")))
    proc = subprocess.Popen(
        ["node", str(ROOT / "main.ts")],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True)
    decisions = []
    per_step = []
    for step in steps:
        per_step.append({})
    idx = 0
    for k, step in enumerate(steps):
        for cd in step:
            # The wire protocol sends prices as decimal strings, not numbers.
            wire = dict(cd)
            for key in ("open", "high", "low", "close"):
                wire[key] = str(cd[key])
            proc.stdin.write(json.dumps(wire, separators=(",", ":")) + "\n")
            proc.stdin.flush()
            out = proc.stdout.readline()
            idx += 1
            if not out:
                raise RuntimeError(f"bot exited early at line {idx}")
            per_step[k][cd["asset"]] = json.loads(out)
    proc.stdin.close()
    rc = proc.wait(timeout=30)
    err = proc.stderr.read()
    if rc != 0:
        raise RuntimeError(f"bot exited rc={rc}: {err[:2000]}")
    if err:
        print(f"WARNING: bot wrote {len(err)} bytes to stderr", file=sys.stderr)
    assert idx == 864, idx
    summary, fills, closes, curve = replay(steps, per_step)
    with open(ROOT / "trade_log.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["step", "t", "asset", "side",
                                          "price_pbtc", "qty_1e12", "btc_pbtc",
                                          "fee_pbtc", "decided_step"])
        w.writeheader()
        for row in fills + closes:
            w.writerow(row)
    with open(ROOT / "equity_curve.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["curve_index", "equity_pbtc"])
        for i, e in enumerate(curve):
            w.writerow([i, e])
    n_buy = sum(1 for d in per_step for v in d.values() if v.get("action") == "buy")
    n_sell = sum(1 for d in per_step for v in d.values() if v.get("action") == "sell")
    print(f"lines in: {idx}, decisions: buy={n_buy} sell={n_sell} "
          f"hold={864 - n_buy - n_sell}")
    print(f"final BTC : {summary['final_btc']:.6f}")
    print(f"score     : {summary['score_btc']:.6f} BTC "
          f"(final x (1 - worst drawdown))")
    print(f"drawdown  : {summary['drawdown'] * 100:.3f}%")
    print(f"trades    : {summary['trades']} filled "
          f"({summary['fills']} fills in log, {summary['closes']} forced closes)")
    print(f"trade_log.csv rows: {len(fills) + len(closes)}")


if __name__ == "__main__":
    main()
