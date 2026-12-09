# REPORT — BTC Ledger entry (built 9 Dec 2026, not submitted)

## What was built

A single-file Node 22+ trading bot (`main.ts`, erasable TypeScript, no
imports, stdlib only) for the make.fun bounty **"BTC Ledger: Trade 3
Assets, Keep the Most BTC"**, plus `STRATEGY.md`, `README.md`, MIT
`LICENSE`, a practice-window `trade_log.csv` / `equity_curve.csv`, and
the backtest driver in `tools/`. Work folder:
`workspace/makefun/btc-ledger-20261209/`.

**Strategy:** per asset, momentum score = mean log-return of the
BTC-quoted close over horizons 6 / 24 / 48 candles (1.5 h / 6 h / 12 h).
Buy 20% of total holdings when the score exceeds +1% and the asset is
not held; sell 100% when it falls below −1% and it is held. No new buys
after step 280 of 288. The bot keeps its own exact-integer ledger (pBTC
balances, quantities, pending orders) mirroring the replay, so it never
sends an unaffordable buy or a sell of a position it does not hold.
Full rationale in `STRATEGY.md`.

## Bounty requirements verified (from the page + kit, not guessed)

Source: bounty page
https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4
(fetched 9 Dec 2026), `GET /api/competitions/<slug>/requirements`, and
the kit downloaded from `https://make.fun/c/<slug>/kit`
(`RULES.txt`, `competition.yaml`, `protocol.schema.json`, practice
dataset, house baselines, harness source).

* **Prize:** $50 USDC in escrow, 3 places paid (1st $30 / 2nd $14 /
  3rd $6). **Entries close Fri Dec 11, 2026, 12:00 UTC** (the page
  shows this; the listing summary the task quoted said "7:00 PM" with
  no timezone — the page's 12:00 UTC is the authoritative deadline).
* **The brief's "14 assets" is not what is graded.** The kit records
  only **ETH, SOL and RAY** (plus BTC as the quote currency, whose own
  line is never sent). The bot trades exactly those three.
* **Format:** one JSON line in per 15-min candle
  (`{"asset","t","open","high","low","close","volume":"0"}`, prices as
  decimal integer strings in pBTC per whole unit); exactly one decision
  out per line (`hold` | `buy`/`sell` with integer `pct` 20–100).
  Anything else counts as a hold.
* **Money:** start 1.0 BTC paper; every trade pays a **0.3% fee** and
  fills at the **next candle's open**; every trade at least **20% of
  total holdings**; an order on the last step never fills.
* **Scoring:** score = final BTC × (1 − worst drawdown), computed from
  exact integers and floored once. Places by score, then final BTC,
  then earlier receipt. **An entry with no filled trade ranks below
  every entry that traded and takes no prize.**
* **Final replay:** candles closing Dec 11 12:15 UTC – Dec 14 12:00 UTC,
  288 steps, recorded after entries close. Practice window (the kit
  dataset): Dec 1 00:15 UTC – Dec 4 00:00 UTC, 288 steps.
* **Limits:** no network, 1 CPU, 512 MB, 300 s wall budget for the
  bot's own time; >1 MiB stderr, exiting early, or answering twice
  fails the run; both runs must give identical decisions.
* **Entry contents:** entrypoint at repo root (`main.ts` or `main.py`),
  an OSI-approved `LICENSE`, a `STRATEGY.md` at the root, and the
  transcript bundle of the AI sessions that built the repo.

## Backtest numbers (honest)

Practice window = kit dataset, Dec 1–4 2026, 288 steps, 864 lines.
Verified two independent ways that agree to the pBTC: (a) my own
exact-integer replica of `LedgerEngine` driving the bot subprocess,
(b) the kit's official grader
`grade-local --kit . --bot . --driver process --worktree`.

| metric | this bot | hold | house momentum baseline | diversified B&H 33/33/33 |
|---|---|---|---|---|
| Final BTC | **1.041527** | 1.000000 | 0.78797 | 1.08086 |
| Score | **1.028863** | 1.000000 | 0.62089 | 1.05438 |
| Worst drawdown | 1.216% | 0.00% | 21.20% | 2.45% |
| Filled trades | 7 | 0 | 440 | 3 |
| Fees paid | 0.006113 BTC | 0 | ~0.13 BTC equiv. | 0.0018 BTC |

Official grader output (verbatim figures): score **1028863056165 pBTC**,
final **1041527485015 pBTC**, worst drawdown **12159 millionths**,
7 trades (ETH 1, SOL 1, RAY 5), **0 of 864 decisions rejected**, bar met,
"L1 regrade reproduced byte for byte". The 7 fills are in
`trade_log.csv` (5 buys, 2 sells, 3 positions held to the forced
closing sale at step 287).

**Stress tests** (same exact-integer replica; these use modified copies
of the practice window, not new market data):

* **Mirrored downtrend** (every log-return sign-flipped): this bot
  **0.97503**, hold 1.00000, diversified B&H 0.82315. The bot loses
  2.5% where buy-and-hold loses 17.7%.
* **Shuffled returns** (trend destroyed, same marginals): this bot
  **0.99–1.04** across two shuffle constructions — no blow-up, no
  fee bleed (7–13 trades).
* **Split halves:** equity 0.995 at step 144, 1.041 at the end; first-half
  drawdown 0.93%, second-half 1.22%. No half carries the result.

**Parameter sensitivity:** the chosen parameters (windows 6/24/48,
thresholds ±1%, buy 20%) were the best *worst case* across
practice/mirror/shuffle, not the best practice number. Neighbours are
close (e.g. thresholds ±0.8%: practice 1.02696 / mirror 0.97503;
±1.2%: 1.02117 / 0.96663), so the result is not a knife-edge fit — but
it is still tuned on one 3-day window, and the final window is unseen.
**Practice numbers do not predict the final score.** If Dec 11–14
trends down vs BTC, the honest expectation is a score slightly below
1.0 (small whipsaw losses); if it trends up, the bot should capture
part of the move after its 12 h warm-up.

## How it was tested

1. **Strategy search first, in a replica:** ~40 candidate strategies
   (house momentum, EMA crossovers, Donchian, multi-horizon momentum,
   buy-and-hold variants, several thresholds/sizes) were run through an
   exact-integer replica of the ledger on the practice window, plus
   mirror/shuffle stress tests, before any entry code was written.
2. **Real-bot backtest:** `tools/run_backtest.py` feeds the kit dataset
   to the actual `node main.ts` subprocess line by line and scores the
   decisions with the replica — final 1.041527 / score 1.028863.
3. **Official kit grader:** `grade-local --driver process --worktree`
   reproduced the same score to the pBTC, 0 rejected decisions,
   deterministic regrade. (Docker driver unavailable on this machine —
   no Docker; process driver used instead. The server grades in its
   Node 22.23.4 image; this machine runs Node v24.22.1, which is why
   `result_sha256` will differ on the server. The bot uses no
   version-dependent behaviour.)
4. **Prototype cross-check:** the bot was first written in Python, then
   ported to TypeScript. Both produce **byte-identical decisions on all
   864 practice lines**. The Python version is kept at
   `tools/main_py_prototype.py`.
5. **Determinism:** two runs of the bot on the same input give identical
   output; all 864 decision lines are valid JSON with `pct` in [20,100];
   stderr is empty.
6. **Edge cases, all passing:** empty input (exit 0, no output);
   malformed lines (non-JSON, missing keys, non-numeric prices → hold,
   stays in lockstep); missing-asset steps (862 of 864 lines delivered
   with RAY dropped at step 100 and SOL at step 200 → 862 answers, no
   crash, pending orders correctly treated as rejected); runtime ~0.2 s
   for the whole window (budget is 300 s).

## Known defects (honest)

* **12-hour warm-up:** no trade is possible in the first 48 candles.
  If the final window's whole move happens in the first 12 h, the bot
  misses it and scores ≈1.0 minus any later whipsaw.
* **Only 3 assets exist** in this bounty despite the "14 assets" title;
  diversification is thin and the three are correlated (0.49–0.78).
* **Fixed 20% entries:** the bot cannot scale into a very strong trend
  (33% was tested: better practice score, worse mirrored score).
* **No volatility filter:** a sharp spike that lifts all three horizons
  above +1% can trigger an entry just before a reversal. The 1%
  average threshold and the −1% exit mitigate this; they do not
  eliminate it.
* **Three positions were held to the forced close** in the practice run
  (bought steps 228–230, never exited). The same can happen in the
  final: the forced sale is at the latest close with the fee, i.e. the
  same as holding to the end, but it means the bot can finish fully
  exposed to the last candle.
* **Per-asset time lookup:** if a candle is missing, the momentum
  lookup for that horizon returns "no score" and the bot holds. Safe,
  but it can delay an exit by one step after a gap.
* **No transcript bundle yet** — grade-local reports the entry as
  "eligible ranked yes, prize no (no_transcripts)". The transcripts
  are a submission-time requirement, not a code defect.
* **Repo is not yet on GitHub** and has no `.makefun/owner.json`.

## What is needed to submit (for the main agent, via the user's Chrome)

1. Create a **new public GitHub repo** (e.g. `Chantod/btc-ledger-bot`)
   from this folder *after* the competition opened (Dec 4) — the folder
   is new, so that holds. Commit `main.ts`, `STRATEGY.md`, `README.md`,
   `LICENSE`, `REPORT.md`, `trade_log.csv`, `equity_curve.csv`,
   `tools/`. Keep the commit to the files listed; do not add wallet
   files or credentials.
2. If the GitHub owner is not the GitHub login linked to the make.fun
   account, add `.makefun/owner.json` with
   `{"wallet": "<base58 address>"}` in the first commit (check at
   submit time; the kit's `check` will say).
3. Bundle the transcripts of the sessions that built this entry with
   the kit CLI (`node cli/makefun.mjs bundle --repo <repo> ...`) — the
   build sessions are this subagent's session plus the parent's; the
   parent agent must attach usage rows per the kit's Muse-app rules
   (a subagent cannot attach its own rows).
4. Run `node cli/makefun.mjs check --kit <kit> --repo <repo>
   --transcripts transcripts.tar.gz` and fix anything it flags.
5. Submit with `node cli/makefun.mjs submit --competition
   u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4 --repo-url
   <url> --commit <sha> ...` **before Fri Dec 11, 2026, 12:00 UTC**,
   from the user's own Chrome / connected account as instructed.
   Do **not** pay any entry fee (this bounty lists none) and do not
   connect a wallet beyond the submission signing the main agent
   already handles.
6. After submitting, the entry is graded on the practice window as it
   arrives; the final replay (Dec 11–14) decides the places. Nothing
   further can be done to the bot after the deadline.

## Files delivered

* `workspace/makefun/btc-ledger-20261209/main.ts` — the bot
* `workspace/makefun/btc-ledger-20261209/STRATEGY.md` — strategy (required)
* `workspace/makefun/btc-ledger-20261209/README.md`
* `workspace/makefun/btc-ledger-20261209/REPORT.md` — this file
* `workspace/makefun/btc-ledger-20261209/LICENSE` — MIT
* `workspace/makefun/btc-ledger-20261209/trade_log.csv` — 10 rows (7 fills + 3 forced closes)
* `workspace/makefun/btc-ledger-20261209/equity_curve.csv` — 290 equity points
* `workspace/makefun/btc-ledger-20261209/tools/run_backtest.py` — backtest driver
* `workspace/makefun/btc-ledger-20261209/tools/main_py_prototype.py` — Python prototype
