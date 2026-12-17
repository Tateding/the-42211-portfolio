# Multi-asset portfolio backtesting

How closely can historical asset series reproduce a portfolio of ETFs that began trading decades later? This project compares the two over their shared history, then uses the proxies to study earlier inflation and interest-rate regimes.

The [reference allocation](config/portfolio_42211.json), `Target_42211`, holds 40% Nasdaq-100 equities (QQQ/QQQM), 20% intermediate US Treasuries (IEF), 20% gold (GLD), 10% natural resource equities (GNR) and 10% dividend equities (SCHD).

## Where the proxies differ

The November 2011–May 2026 comparison uses adjusted monthly prices for QQQ, IEF, GLD, GNR and SCHD. These figures come from the documented historical run. Refreshing the data can extend the window.

| Metric | ETF portfolio | Proxy portfolio |
| --- | ---: | ---: |
| Real compound annual growth rate | 9.0% | 8.3% |
| Maximum drawdown | −20.3% | −18.2% |

Monthly returns had a correlation of **0.96** and annualized tracking error of **3.0%**. Even with that correlation, the proxies understated the deepest drawdown by 2.1 percentage points. The [proxy diagnostics](src/proxy_fidelity.py) compare the individual series. Monthly averaging in the gold proxy smooths price movements and lowers measured volatility.

## How the start date changes the result

For the reference portfolio, the estimated real annual growth rate was **7.2%** from 1986 and **6.3%** over the available 1971–2026 history. The earlier window includes the inflation of the 1970s. The Nasdaq series sets the earliest available date for this allocation.

[backtest.py](backtest.py) compares the reference allocation with six benchmark portfolios, including the Permanent Portfolio, All Weather and Golden Butterfly. The common comparison starts in March 1977 because one benchmark requires a 30-year Treasury series.

| Question | File under `outputs/` |
| --- | --- |
| How did each allocation perform over its available history? | `portfolio_ranking.csv` |
| How do allocations compare over identical months? | `portfolio_ranking_common_window.csv` |
| How did results vary across inflation and rate regimes? | `regime_metrics.csv` |
| What did monthly contributions earn? | `dca_metrics.csv` and `dca_metrics_raw.csv` |

## Cash flows and risk measures

**Lump sum.** The simulation restores target weights each month. Drawdown measures the decline from a previous peak in cumulative portfolio value.

**Monthly contributions.** Each deposit buys assets in target proportions. Existing holdings can drift because the simulation does not sell them to rebalance. The money-weighted return is the annualized internal rate of return on those cash flows. Deposits affect the account balance used to calculate drawdown.

In the 1986–2026 run, the contribution account fell 47.1% from its peak, compared with 32.5% for the rebalanced lump sum. By September 2002 the account had accumulated years of gains, so new deposits offset only a small part of the decline. Cash flows and rebalancing both differ between these simulations.

The Sharpe ratio uses excess-return volatility. Sortino downside deviation includes zero shortfalls for months above the threshold. Annual volatility uses total returns. See the [shared risk metrics](src/metrics.py) and [data sources](docs/data_sources.md).

## Run the analysis

Use Python 3.10 or later from the repository root. The first run needs network access for market data. Downloads are cached in `data/cache/`.

```sh
python -m pip install numpy pandas matplotlib
python backtest.py
python src/institutional_report.py
python src/etf_validation.py
python src/proxy_fidelity.py
```

Open `outputs/research_report.html` for the historical analysis and `outputs/etf_validation_report.html` for the shared ETF window. The validation script also writes monthly returns and metrics to CSV. The historical estimates exclude taxes, currency conversion and brokerage costs.
