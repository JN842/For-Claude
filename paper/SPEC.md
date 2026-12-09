# Paper trading spec v1: SET100 quarterly adaptive pairs

Frozen on 9 Dec 2026 (the git commit that adds this file is the time stamp).
Code: `paper_trade.py`; spec hash printed in every report. Any change to the
rules or limits below is a new version and restarts the paper record.

## Rules
| item | value |
|---|---|
| universe | point-in-time SET100, EA / BCPG / PRM excluded, 502 sessions of history |
| pairs | both stocks in the same SET sector |
| hedge | return beta, OLS of daily log changes over 250 sessions before the quarter |
| band | mean and sd of logA - beta logB over the 90 sessions before the quarter, frozen for the quarter |
| screens | reversion t >= 2.5 (250 sessions); two 126-session validation folds, open and close fills, each net > 0 with >= 2 deals |
| selection | rank by the weakest fold Sharpe; max 10 pairs, 2 per stock, 3 per sector; picked once per quarter |
| entry | 1.5 <= abs(z) < 4 at a close, filled at the next close (closing auction); only after the pair has been flat with abs(z) <= 1.25 |
| exit | z back inside +-0.5, abs(z) >= 4, or 20 sessions after entry; all positions closed at the quarter's last session |
| size | 10% of quarter-start NAV gross per pair, half on each leg |
| costs | 10 bp per leg per trade, 3% a year borrow on the short leg |

## Risk limits
| limit | value | action |
|---|---|---|
| gross exposure | <= 100% of NAV (10 pairs x 10%) | by construction |
| one stock | <= 2 pairs | by construction |
| one sector | <= 3 pairs | by construction |
| open loss on one pair | -0.5% of NAV | flagged in the report |
| drawdown from peak | -2.5% of NAV | warning (worst 2022-26 backtest drawdown about -2.5%) |
| drawdown from peak | -4.0% of NAV | no new entries until reviewed (2020-22 stress lost about -7%) |

## What the evidence says (10 bp a leg, 3% borrow)
| test | Sharpe |
|---|---|
| this setting, 2022 - Nov 2026, chosen as the best of 360 | 1.40 |
| Romano-Wolf p across the 360 settings | 0.10 (not significant at 0.05) |
| walk-forward choice of setting, 2022Q3 - Nov 2026 | 0.73 |
| this setting, 2020Q2 - 2022Q2 (not used to pick it) | -1.31 |
| expected live, our judgement | 0.5 - 1.0 |

Net return is small, about 2-3% of NAV a year, because only 4-5 pairs pass
in a typical quarter.

## Review plan
- After each quarter: orders logged before the session they were for (target
  100%), each short leg checked for short-sale eligibility and borrow on the
  day, fills compared with the closing price, P&L against the backtest range
  (worst backtest quarter -1.6% of NAV).
- Two quarters of paper trading check the operations and catch a failure; they
  cannot confirm a Sharpe of 1. At Sharpe 1, about four years of results are
  needed for a t-stat of 2.

## Checks before real money
- short-sale eligibility and uptick rule for each short leg; SBL availability and rate versus the 3% assumed
- dividends owed on short legs (the adjusted prices include them; check the borrow agreement)
- leg size versus the closing-auction volume of each stock
- the SET holiday file `paper/set_holidays.csv` for 2027 (lunar holidays are not in it yet)
