# STRATEGY.md — BTC Ledger bot

## What the bot does, in one paragraph

One position per asset, entered only on a confirmed multi-horizon
uptrend and exited as soon as that trend breaks. Per asset it keeps the
history of closes and, at each 15-minute candle, computes the momentum
score **S = mean over horizons (6, 24, 48 candles = 1.5 h, 6 h, 12 h) of
ln(close_now / close_{now−h})**. It buys **20% of total holdings** when
S > **+1%** and the asset is not held, and sells **100%** of the position
when S < **−1%** and it is held. No new buys after step 280 (the last
~2 h of the 288-step window); exits stay live until the end. That is the
whole strategy — no other signal, no randomness, no look-ahead.

## Why this shape

* **The 15-minute returns are noise at 1 step.** In the practice window
  (Dec 1–4, 2026, the kit dataset) the BTC-quoted log-returns have
  lag-1 autocorrelation of −0.13 (ETH) and −0.16 (SOL): up candles are
  slightly *more* likely to be followed by down candles. The house
  1-candle momentum baseline therefore churns **440 trades**, pays the
  0.3% fee 440 times, fills one step late, and scores **0.62** with a
  21.2% worst drawdown.
* **Fees and the fill lag punish frequency.** Every trade costs 0.3% and
  fills at the *next* candle's open, so a signal must survive at least
  one full candle to be worth anything. Averaging log-returns over 1.5 h,
  6 h and 12 h and demanding a 1% average move filters out the noise:
  the bot trades **7 times per 3 days** on the practice window.
* **The score punishes drawdown as hard as it rewards gains.**
  Score = final BTC × (1 − worst drawdown). A fast exit matters as much
  as a good entry, so the exit uses the *same* score with a symmetric
  −1% threshold instead of waiting for a slow moving-average cross.
* **Position size is the minimum, on purpose.** 20% per asset caps total
  exposure at 60% of holdings, leaves 40% in BTC at all times, and makes
  an `insufficient_btc` rejection arithmetically impossible (the bot
  still checks affordability before every buy). Bigger sizes were tested
  (33%): practice score rose to 1.044 but the mirrored-downtrend score
  fell to 0.959, so 20% was kept for the better worst case.

## The bot's own ledger

The bot mirrors the replay's accounting in exact integers (pBTC
balances, quantities in 1e-12 units, pending orders) so it always knows
what it holds and what is still waiting to fill:

* A pending order settles only when the asset's next line closes exactly
  one step (15 min) later, at that candle's open; otherwise the order
  was rejected (no candle at the next step) and nothing changes.
* A buy is sent only if its spend fits the cash actually available
  after subtracting other buys still waiting to fill.
* A sell is sent only for a position the bot actually holds, and only
  for at most the quantity held.
* Prices are compared and accounted as integers; only the momentum
  score uses floating point (`Math.log` on price ratios), which is
  deterministic for identical inputs.

## What it does not do

* No trading in the first 48 candles (12 h warm-up): the 48-candle
  horizon needs that much history. A move that happens entirely in the
  first 12 h of the final window is missed.
* No entries after step 280, so no order is left to die unfilled on the
  final step. Exits are still allowed.
* No volatility filter, no stop-loss in price terms, no scaling into
  stronger trends, no cross-asset logic (each asset is decided on its
  own history; the three assets are correlated 0.49–0.78, so
  diversification is limited).
* It never trades BTC itself (BTC quoted in BTC is always 1, and the
  replay sends no BTC line) and it never touches the 11 other assets
  named in the brief's title — the kit records only ETH, SOL and RAY
  (see RULES.txt, "What the setup changed against the brief's wording").

## Practice-window result (kit dataset, Dec 1–4, 2026)

Verified with the kit's own grader (`grade-local --driver process`):

| metric | value |
|---|---|
| Final BTC | 1.041527 |
| Score (rank key) | **1.028863 BTC** |
| Worst drawdown | 1.216% |
| Filled trades | 7 (ETH 1, SOL 1, RAY 5) |
| Fees paid | 0.006113 BTC |
| Rejected decisions | 0 of 864 |
| Determinism | L1 regrade reproduced byte for byte |

Context on the same window, measured with an exact-integer replica of
the ledger: hold = 1.000000; house momentum baseline = 0.62089;
diversified buy-and-hold (33/33/33) = 1.05438 — but that buy-and-hold
scores **0.82315** on the sign-flipped (mirrored downtrend) version of
the same window, while this bot scores **0.97503** there. The practice
window was a steady uptrend (+7% to +10% per asset vs BTC); the final
window (Dec 11–14) is a different, unseen 3 days, and practice numbers
do not predict it. The design goal was the best worst case across
uptrend / downtrend / shuffled markets, not the best practice-window
number.
