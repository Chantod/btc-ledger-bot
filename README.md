# BTC Ledger — Trade 3 Assets, Keep the Most BTC

Entry for the make.fun bounty
[BTC Ledger: Trade 3 Assets, Keep the Most BTC](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
($50, 3 places paid: 1st $30 / 2nd $14 / 3rd $6; entries close
**Fri Dec 11, 2026, 12:00 UTC**; final replay Dec 11 12:15 UTC – Dec 14
12:00 UTC, 288 × 15-minute steps).

## The bot

`main.ts` — a single-file Node 22+ bot (erasable TypeScript, no imports,
stdlib only). It reads one JSON candle line per 15-minute close on stdin
and writes exactly one decision per line on stdout:
`{"action":"hold"}` | `{"action":"buy","pct":20}` |
`{"action":"sell","pct":100}`. See `STRATEGY.md` for the full strategy.

Strategy in brief: per asset, momentum score = mean log-return over
6 / 24 / 48 candles (1.5 h / 6 h / 12 h). Buy 20% of total holdings when
the score exceeds +1%; sell the whole position when it falls below −1%.
No new buys after step 280. The bot keeps its own exact-integer ledger
(pBTC balances, pending orders) mirroring the replay, so it never sends
an unaffordable buy or a sell of a position it does not hold.

## Verified results (practice window, kit dataset Dec 1–4, 2026)

Run with the kit's own grader:

```
node cli/makefun.mjs grade-local --kit <kit> --bot . --driver process --worktree
```

| metric | value |
|---|---|
| Score (rank key) | **1.028863 BTC** (1,028,863,056,165 pBTC) |
| Final BTC | 1.041527 |
| Worst drawdown | 1.216% |
| Filled trades | 7 (ETH 1, SOL 1, RAY 5) |
| Fees paid | 0.006113 BTC |
| Rejected decisions | 0 of 864 |
| Determinism | L1 regrade reproduced byte for byte |

Full detail, including baselines, stress tests and known defects, is in
`REPORT.md`. The practice window was an uptrend; these numbers do **not**
predict the final window.

## Files

| file | what it is |
|---|---|
| `main.ts` | the entry (the only file the grader runs) |
| `STRATEGY.md` | how the bot decides (required by the bounty rules) |
| `README.md` | this file |
| `REPORT.md` | build report: verified requirements, backtest numbers, tests, defects, submit checklist |
| `LICENSE` | MIT |
| `trade_log.csv` | every fill + forced closing sale from the practice-window backtest |
| `equity_curve.csv` | equity (pBTC) after each step of the practice backtest |
| `tools/run_backtest.py` | driver: feeds the kit dataset to `node main.ts`, scores it with an exact-integer replica of the ledger |
| `tools/main_py_prototype.py` | the Python prototype the TS bot was ported from (identical decisions on all 864 practice lines) |

## Run it yourself

```sh
# practice-window backtest (needs the kit dataset in /tmp/btc-kit, or edit KIT in tools/run_backtest.py)
python3 tools/run_backtest.py

# smoke test: feed it one candle, get one decision
echo '{"asset":"ETH","t":1796084100000,"open":"27900000000000","high":"27900000000000","low":"27900000000000","close":"27900000000000","volume":"0"}' | node main.ts
```

## Status

Built and verified locally, **not submitted**. Submission needs: a public
GitHub repo at one commit (this folder), the transcript bundle of the
sessions that built it, and `node cli/makefun.mjs check` + `submit`
run from the kit directory — see the checklist in `REPORT.md`.
