# Portfolio Backtest

Private research-grade backtest project for the target allocation:

```text
QQQ/QQQM 40%
IEF      20%
GLD      20%
GNR      10%
SCHD     10%
```

The current implementation uses long-history homologous proxies so the test can
start well before the ETFs existed.

## Run Core Backtest

From `C:\code\payment`:

```powershell
C:\Users\blodin\miniconda3\python.exe .\projects\portfolio_backtest\backtest.py
```

Outputs are written to:

```text
projects/portfolio_backtest/outputs/
```

### Window choice: `START` is no longer the whole story

`START = "1986-01-31"` is a hardcoded choice, not a data limit. The underlying
series actually reach back much further (Ken French 1926-07, gold 1833, DGS10
1962-01, NASDAQ 1971-02), and the binding constraint for the 42211 sleeves is
NASDAQ at 1971-02 -- so the target portfolio supports 55 years, not 40.

That matters because the extra 15 years contain the only genuine inflation
regime in the sample. On the legacy 1986 window Target_42211 shows 7.2% real
CAGR; over its full 1971-2026 history it shows **6.3%**. Roughly a point of the
headline number came from the start date alone.

`regime_table()` now evaluates every portfolio over several macro regimes,
aligning only the assets each portfolio uses (so a long-history portfolio is not
truncated by an unrelated short series):

```text
outputs/regime_metrics.csv
```

Regimes: `max_window`, `1971-82_stagflation`, `1983-2021_disinflation`,
`2022+_rate_reset`, and `since_1986_legacy_window` for comparability with the
older results. Judge a portfolio across regimes, not on one window.

### Lazy-portfolio benchmarks and ranking

`LAZY_PORTFOLIOS` adds six well-known reference allocations (Permanent Portfolio
and an intermediate-duration variant, All Weather, Golden Butterfly, Swedroe
30/70, Buffett 90/10) so the target is benchmarked against something external
rather than only against its own variants. They are a separate dict from
`PORTFOLIOS`, so every pre-existing result and downstream report is unchanged.

Portfolios genuinely requiring international equity or REITs (Bogleheads
3-fund, Ivy, Core Four) are deliberately **omitted** rather than faked with a
US-only stand-in, since no such series exists in this data set.

Two ranking outputs, because they answer different questions:

```text
outputs/portfolio_ranking.csv                # each portfolio over its own max history
outputs/portfolio_ranking_common_window.csv  # all portfolios over identical history
```

**Use the common-window file for comparisons.** Letting each portfolio use its
own maximum history is not a fair contest: a portfolio whose data starts in
1977 avoided the 1929 depression by construction, while a 1926-start portfolio
carries it. The common window (1977-03, bound by the 30-year Treasury series)
puts every candidate on identical months.

`rank_mean` in the first file averages several criteria, but note that no single
ordering is meaningful on its own -- a portfolio that wins on raw return
generally loses on drawdown and vice versa. The disagreement between criteria is
the output, not a nuisance.

Three biases inflate the gold- and bond-heavy candidates in every window, and
they do not cancel:

1. Gold's proxy is monthly-average, so its volatility is ~24% too low
   (see `outputs/proxy_fidelity.md`). Every 20-25% gold sleeve is flattered.
2. Any window starting 1977 opens at the beginning of gold's $135 -> $850
   repricing, a one-off monetary-regime event.
3. 1977-2026 contains the entire 40-year bond bull market; yields cannot fall
   from today's level the way they fell from 1981's.

The ranking order was checked for robustness by re-running from 1983 (post-gold-peak,
post-Volcker) and from 2000, and is stable across all three windows.

### Two return models: lump sum vs. DCA (定投)

`portfolio_returns()` (the original model, used for the main metrics table)
simulates a lump sum invested once and rebalanced back to target weights every
month. It does **not** model regular monthly contributions.

Added 2026-07-25: `dca_metrics_table()` simulates the actual 定投 practice --
a fixed monthly contribution split across the target weights and used to buy
at that month's price, with no selling to rebalance (only where *new* money
goes is adjusted, matching the rebalancing philosophy already described in
`institutional_report.py`'s narrative). Outputs:

```text
outputs/dca_metrics.csv       # formatted
outputs/dca_metrics_raw.csv   # raw floats
```

Columns:

- `Money-Weighted CAGR` / `Real Money-Weighted CAGR`: the internal rate of
  return on the actual contribution schedule (solved from monthly cashflows),
  not the lump-sum CAGR. It can differ meaningfully from the lump-sum figure
  in either direction depending on when the strong/weak periods fall relative
  to the contribution schedule.
- `Account Value Max Drawdown`: drawdown of the running account balance. This
  is **not** directly comparable to the lump-sum `Max Drawdown` in a fixed
  direction -- a crash early in the schedule (small balance, contributions
  keep buying the dip) can look shallower than the lump-sum figure, while a
  crash after decades of compounding (balance dominated by past gains, same
  as a mature lump sum) can look just as deep or deeper. For Target_42211
  1986-2026, the DCA account drawdown (-47.1%) is actually *deeper* than the
  lump-sum figure (-32.5%), because the worst drawdown month (2002-09, tail of
  the dot-com crash) hit an account that had already compounded to 3.4x total
  contributions -- effectively a mature position by then, not a thin one.

Use the lump-sum table to judge whether the allocation itself is sound long
term; use the DCA table to judge what your actual contribution-based
experience would have looked like.

## Run Research Report

After the core backtest outputs exist:

```powershell
C:\Users\blodin\miniconda3\python.exe .\projects\portfolio_backtest\src\institutional_report.py
```

Main report:

```text
projects/portfolio_backtest/outputs/research_report.html
```

Short brief:

```text
projects/portfolio_backtest/outputs/research_brief.md
```

Data caches are written to:

```text
projects/portfolio_backtest/data/cache/
```

## Run Actual ETF Validation

This validates the target allocation over the common live ETF window using
monthly adjusted prices for `QQQ`, `IEF`, `GLD`, `GNR`, and `SCHD`.

```powershell
C:\Users\blodin\miniconda3\python.exe .\projects\portfolio_backtest\src\etf_validation.py
```

Validation outputs:

```text
projects/portfolio_backtest/outputs/etf_validation_report.html
projects/portfolio_backtest/outputs/etf_validation_brief.md
projects/portfolio_backtest/outputs/etf_validation_metrics.csv
projects/portfolio_backtest/outputs/etf_validation_returns.csv
```

Yahoo monthly chart JSON is cached under:

```text
projects/portfolio_backtest/data/cache/yahoo_etf/
```

## Important Files

- `backtest.py` - current executable backtest.
- `src/institutional_report.py` - clean research report generator with
  judgement language and inline visualizations.
- `src/etf_validation.py` - actual ETF common-window validation.
- `config/portfolio_42211.json` - target allocation.
- `docs/data_sources.md` - data-source and proxy design.
- `docs/original_README.md` - original project notes before migration.
- `src/proxy_fidelity.py` - measures every proxy against its real ETF and writes
  `outputs/proxy_fidelity.{csv,md}`. Run it whenever a proxy changes.
- `src/metrics.py` - shared `max_drawdown` / `longest_drawdown_years` /
  `ulcer_index` / `pct` / `num`, used by all three scripts above. These used to
  be copy-pasted with small inconsistencies (e.g. `etf_validation.py`'s
  `longest_drawdown_years` rounded to 2 decimals internally, `backtest.py`'s
  did not); consolidating removes that drift risk.

## Metric Definitions

Corrected on 2026-07-25; headline CAGR / drawdown / correlation figures are
unaffected, but Sharpe and Sortino changed slightly:

- **Sharpe** is scaled by the volatility of the *excess* return series. It
  previously divided the mean excess return by total-return volatility, mixing
  two different series.
- **Sortino** uses full-sample downside deviation (shortfalls squared, others
  counted as zero) in both layers. `etf_validation.py` previously used the
  standard deviation of negative months only, so its Sortino was not comparable
  with the proxy backtest it is meant to validate.
- **Annual Vol** remains total-return volatility, which is the correct
  convention for that column.

## Design Rule

Keep two layers separate:

1. Long-history homologous proxy backtest.
2. Shorter actual ETF validation window.

Do not mix them into one fake long ETF history.

## Current Research Verdict

The 42211 proxy portfolio is a credible long-horizon core candidate: it keeps a
strong real CAGR while reducing the US-market max drawdown materially. It is not
a painless portfolio. A roughly one-third drawdown and multi-year underwater
periods remain part of the deal.

Actual ETF validation now passes over the shared `QQQ/IEF/GLD/GNR/SCHD` live
window from 2011-11 to 2026-05:

- Actual ETF 42211 real CAGR: 9.0%
- Actual ETF max drawdown: -20.3%
- Same-window proxy real CAGR: 8.3%
- Same-window proxy max drawdown: -18.2%
- ETF/proxy monthly return correlation: 0.96
- Annualized tracking error: 3.0%

This supports using the long-history proxy report as a strategic first-pass
model. It does not cover tax, FX, brokerage, or personal execution rules.
