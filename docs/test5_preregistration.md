# Early-warning test 5: "Was the option seller paid enough?" (written BEFORE the first run)

Fixed at: 2026-12-10 20:10 UTC, before any code looked at the data. Nothing below may change after the first run;
the result is reported whatever it is.

## Idea (from finance, not from our data)
A trade that SELLS options earns the implied volatility (IV) it sold and loses when the market actually moves
more. If, when it opens, the market's recent real volatility (RV) is already above the IV it is selling, the
seller is "underpaid" for the risk, so that trade should lose more often.

## Rules
- Trades: every finished published trade of an options strategy whose option legs are ALL sold (short).
  Coins with saved IV only (BTC, ETH).
- IV at the open: the newest saved at-the-money IV at or before the open, at most 2 hours old (else the trade is left out).
- RV at the open: standard deviation of the 24 hourly log returns of the candles finished before the open,
  × sqrt(8,760), in % per year (same units as IV). Needs a week of prices before it (as the other tests).
- Warning ("underpaid"): IV < RV. Threshold fixed at 1.0 (IV ÷ RV), the natural line; never tuned.
- Outcome: the trade lost (Delta's published ROI < 0).
- Measure: loss rate with the warning − loss rate without it, all trades pooled.
- Luck test: the warnings are shuffled WITHIN each strategy (keeps each one's loss rate and number of warnings),
  5,000 shuffles, seed 0; p = share of shuffles with a gap at least as big as the real one (one-sided).
- PASSES only if: the gap is above 0 AND p < 0.01. (0.01 = 0.05 ÷ 5, because this is our fifth try:
  with five tries, one would pass at 0.05 by luck alone fairly often.)
- No number if fewer than 20 trades with the warning or 20 without it.
- Also shown, not used to decide: average ROI with and without the warning, and per strategy counts.

## Honest limits
- Written after four failed tests, by the same team; the idea is a textbook one (variance risk premium), and the
  threshold isn't learned, so there is nothing to over-fit, but it is still the fifth look at the same history.
- Options strategies only (5 of 15).
