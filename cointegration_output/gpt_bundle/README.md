# SET100 Quarterly Adaptive reproduction

Target the main return-beta / fast-reversion run in SET100_StatsArb_Quarterly_Adaptive.html.
Expected from 1 July 2022 to 27 November 2026: 1,070 sessions, 18 quarters,
net return +11.6832009438%, annualized daily Sharpe 1.3790614713,
maximum drawdown −2.3255663622%, 104 closed pair trades and one open pair trade.
The no-stock-overlap portfolio is a separate run.

## Reproduce on the locked inputs

1. Use the dates and adjusted columns in the two supplied price panels as given,
   including the pre-trade history and NaN cells. Read full float precision.
   Use the historical SET100 sector assignments in the included rosters.
   Stocks require 502 finite preceding closes and at least 99% preceding opens.
   Exclude EA, BCPG and PRM in all quarters and BANPU in 2026Q3.
   Within a sector, sort stock tickers alphabetically and form all unordered pairs.
2. At each historical validation block's start, use the preceding 250 closes
   for OLS of daily log changes of A on B, with an intercept (249 returns).
   Use beta in log(A) − beta × log(B). Calculate the mean and sample standard
   deviation of this spread from the preceding 90 closes with that same beta.
   Freeze beta, mean and SD for the block. Use the same refit procedure at the
   live quarter start and freeze throughout that quarter. Require positive
   beta and a valid spread normalization.
3. Validate the two consecutive 126-session blocks immediately before the quarter.
   Test next open and next close separately within each block. Each of the four
   replays must be net positive and log at least two closed pair trades.
   Use the minimum of the four annualized daily Sharpe values for ranking.
   For the live beta, regress spread change on lagged spread and an intercept
   across the last 250 price levels up to the cutoff. Require minus the OLS
   t-statistic of the lag coefficient to be at least 2.5.
4. Sort on descending validation Sharpe, then the pair label ascending.
   Pick at most 10 pairs, at most two uses of any one stock and three pairs
   per sector. Give each pair 10% gross of the quarter's starting NAV when
   entering a trade, split 50/50 by notional. Unused capital returns zero.
5. The pair is armed at the start of each quarter and each validation block.
   Enter on a closing signal at 1.5 ≤ |z| < 4 by sending a next-session order.
   Go short A / long B for positive z and long A / short B for negative z.
   After an entry, re-arm only after observing a flat-state close with |z| ≤ 1.
   This re-entry rule applies to both validation and the live simulation.
   While holding, signed z = −side × z, with side = +1 for long A. Signal an
   exit at signed z ≤ 0.5, signed z ≥ 4, or after 20 held sessions, counting
   the fill day as session 1. Signal exits fill the next session.
6. The live simulation uses next-close fills. Size the two legs from the
   fill prices for precise entry notionals. For the next-open validation,
   size using the signal-day closes and transact at the next open.
   Hold share quantities until exit. Charge 10 bps per leg per transaction
   and 3% annualized stock borrow on previous-close short market value per
   elapsed calendar day / 365. Carry last available marks if a quote is
   missing and defer an exit until both legs are priced.
7. Close positions at the final close of each completed quarter or validation
   block and reject new fills on that final session. The incomplete 2026Q4
   is marked through 27 November with open positions carried. Aggregate
   sleeve P&L in fixed 10% slots within each quarter and compound quarterly.
   Compute Sharpe as sqrt(252) times mean divided by sample SD of daily NAV
   returns, including zero-return days, at Rf = 0; initialize NAV at 1.

## Compare the first divergence

Start with 2025Q3 in expected/2025Q3_screen.csv (95 eligible stocks, 307 candidate
pairs). Compare the calendar, stock names and sector labels, four validation
results, t-stat filter, selected pairs, then signal and fill dates.
The diagnostic variants are local counterfactuals; the data and execution
files from the other reproduction were unavailable.
