// BTC Ledger bot: multi-horizon momentum, one position per asset, hard exits.
//
// Protocol (agent-fun/btc-ledger/v1): one JSON line in per 15-minute candle
// ({"asset","t","open","high","low","close","volume":"0"}, prices as decimal
// integer strings in pBTC per whole unit), exactly one JSON decision out per
// line: {"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N},
// N a whole number 20..100. No greeting, no output after the last line.
// Node 22+ runs this file as it is (erasable TypeScript, no imports).
// No network, no randomness, fully deterministic.
//
// Strategy (see STRATEGY.md for the full write-up and the numbers):
//   Per asset, keep the history of closes. At each candle compute the
//   momentum score S = mean over horizons (6, 24, 48 candles = 1.5h, 6h, 12h)
//   of ln(close_now / close_{now-h}). Buy 20% of total holdings when S > +1%
//   and the asset is not held; sell 100% when S < -1% and it is held.
//   No new buys after step 280 (last ~2h of the 288-step window) so no order
//   is left to die unfilled on the final step. Exits stay live to the end.
//
// Why this shape: the 15-minute BTC-quoted returns in the practice window are
// noisy and slightly mean-reverting at 1 step (lag-1 autocorrelation -0.13 to
// -0.16 for ETH/SOL), so the house 1-candle momentum baseline churns 440
// trades and scores 0.62. A 0.3% fee per trade plus a 1-step fill lag makes
// fast trading a guaranteed bleed. Requiring the average log-return over
// 1.5h/6h/12h to exceed 1% filters out noise, trades ~7 times per 3 days,
// and caps drawdown by exiting as soon as the same score turns negative.
//
// The bot also keeps its own exact-integer ledger (pBTC balances, quantities
// in 1e-12 units, pending orders) mirroring the replay's rules, so it knows
// what it holds, what is still waiting to fill, and whether a buy is
// affordable -- it never sends an order the replay must reject for
// insufficient BTC, and it never sells a position it does not hold.
// A pending order is settled only when the asset's next line closes exactly
// one step (15 min) later, at that candle's open; otherwise the order was
// rejected (no candle) and the position is unchanged.

const STEP_MS = 15 * 60_000;
const PBTC = 10n ** 12n;
const START_PBTC = PBTC;
const FEE_NUM = 9970n; // afterFee(x) = x * 9970 / 10000  (0.3% fee)

const WINDOWS = [6, 24, 48]; // candles: 1.5h, 6h, 12h
const BUY_THRESHOLD = 0.01; // mean log-return over the windows
const SELL_THRESHOLD = -0.01;
const BUY_PCT = 20; // % of total holdings per entry (the minimum)
const SELL_PCT = 100; // exit the whole position
const FREEZE_AFTER_STEP = 280; // no new buys in the last ~2h of the window

const HOLD = '{"action":"hold"}\n';

function afterFee(x: bigint): bigint {
  return (x * FEE_NUM) / 10000n;
}

type Pending = { side: 'buy' | 'sell'; amount: bigint; t: number };

class Asset {
  closes = new Map<number, bigint>();
  qty = 0n; // 1e-12 units held
  pending: Pending | null = null;

  momentum(t: number): number | null {
    const now = this.closes.get(t);
    if (now === undefined || now <= 0n) return null;
    let total = 0;
    for (const w of WINDOWS) {
      const past = this.closes.get(t - w * STEP_MS);
      if (past === undefined || past <= 0n) return null;
      total += Math.log(Number(now) / Number(past));
    }
    return total / WINDOWS.length;
  }
}

class Bot {
  assets = new Map<string, Asset>();
  btc = START_PBTC; // pBTC cash
  latest = new Map<string, bigint>();
  stepsSeen = new Set<number>();

  asset(name: string): Asset {
    let a = this.assets.get(name);
    if (a === undefined) {
      a = new Asset();
      this.assets.set(name, a);
    }
    return a;
  }

  equity(): bigint {
    let e = this.btc;
    for (const [name, a] of this.assets) {
      if (a.qty > 0n) e += (a.qty * this.latest.get(name)!) / PBTC;
    }
    return e;
  }

  settlePending(a: Asset, t: number, open: bigint): void {
    if (a.pending === null) return;
    const { side, amount, t: tDecided } = a.pending;
    a.pending = null;
    if (t !== tDecided + STEP_MS) return; // no candle next step: rejected
    if (side === 'buy') {
      const qty = (afterFee(amount) * PBTC) / open;
      if (qty === 0n) return; // zero-qty fill rejected, BTC untouched
      this.btc -= amount;
      a.qty += qty;
    } else {
      const gross = (amount * open) / PBTC;
      this.btc += afterFee(gross);
      a.qty -= amount;
    }
  }

  decide(line: string): string {
    let c: unknown;
    try {
      c = JSON.parse(line);
    } catch {
      return HOLD;
    }
    if (c === null || typeof c !== 'object' || Array.isArray(c)) return HOLD;
    const o = c as Record<string, unknown>;
    const name = o.asset;
    const t = o.t;
    const openS = o.open;
    const closeS = o.close;
    if (typeof name !== 'string' || typeof t !== 'number' || !Number.isInteger(t)) return HOLD;
    if (typeof openS !== 'string' || typeof closeS !== 'string') return HOLD;
    if (!/^(0|[1-9][0-9]*)$/.test(openS) || !/^(0|[1-9][0-9]*)$/.test(closeS)) return HOLD;
    if (openS.length > 20 || closeS.length > 20) return HOLD;
    const open = BigInt(openS);
    const close = BigInt(closeS);
    if (open <= 0n || close <= 0n) return HOLD;

    const a = this.asset(name);
    this.stepsSeen.add(t);
    // The order decided on this asset's previous line fills at this
    // candle's open (only when this is the very next step).
    this.settlePending(a, t, open);
    a.closes.set(t, close);
    this.latest.set(name, close);

    const stepNo = this.stepsSeen.size - 1; // 0-based step of this candle
    const score = a.momentum(t);
    if (score === null) return HOLD;

    if (a.qty > 0n) {
      // Held: exit the whole position as soon as momentum turns.
      if (score < SELL_THRESHOLD) {
        const want = (this.equity() * BigInt(SELL_PCT)) / 100n;
        let qty = (want * PBTC) / close;
        if (qty <= 0n) return HOLD;
        if (qty > a.qty) qty = a.qty;
        a.pending = { side: 'sell', amount: qty, t };
        return '{"action":"sell","pct":100}\n';
      }
      return HOLD;
    }

    // Not held: enter only on a confirmed multi-horizon uptrend, only
    // while there is still time for the order to fill and work, and only
    // when the spend fits the cash actually available.
    if (stepNo > FREEZE_AFTER_STEP) return HOLD;
    if (score > BUY_THRESHOLD) {
      const spend = (this.equity() * BigInt(BUY_PCT)) / 100n;
      let waiting = 0n;
      for (const other of this.assets.values()) {
        if (other.pending !== null && other.pending.side === 'buy') waiting += other.pending.amount;
      }
      if (spend <= 0n || spend > this.btc - waiting) return HOLD;
      a.pending = { side: 'buy', amount: spend, t };
      return '{"action":"buy","pct":20}\n';
    }
    return HOLD;
  }
}

// Read lines until end of input, answering each before the next is read,
// split on "\n" alone; an empty line is answered with a hold, like the
// house baselines.
async function* stdinLines(): AsyncGenerator<string> {
  let rest: Buffer = Buffer.alloc(0);
  for await (const chunk of process.stdin as AsyncIterable<Buffer>) {
    rest = rest.length === 0 ? chunk : Buffer.concat([rest, chunk]);
    for (let nl = rest.indexOf(0x0a); nl !== -1; nl = rest.indexOf(0x0a)) {
      yield rest.subarray(0, nl).toString('utf8');
      rest = rest.subarray(nl + 1);
    }
  }
  if (rest.length > 0) yield rest.toString('utf8');
}

const bot = new Bot();
for await (const line of stdinLines()) {
  if (!process.stdout.write(bot.decide(line))) {
    await new Promise<void>((resolve) => process.stdout.once('drain', resolve));
  }
}
