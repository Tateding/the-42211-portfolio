# The 42211 Portfolio

**40% Nasdaq-100 · 20% intermediate Treasuries · 20% gold · 10% natural resource equities · 10% dividend equities**

In the 1977–2026 simulation, 42211 earned **6.97% a year after inflation**. Its deepest month-end loss was **32.53%**, compared with **50.31%** for the broad US stock market. The cost of that smaller drawdown was 1.41 percentage points of annualized real return.

[Portfolio rules](#portfolio-rules) · [Rolling returns](#the-worst-decade) · [ETF tracker](#after-publication) · [Reproduce the figures](#reproduce-the-figures)

![Real compound returns versus maximum drawdown for six portfolios](docs/42211/tradeoffs.svg)

## Portfolio rules

Tate designed 42211 around a question raised by the [Permanent Portfolio](https://portfoliocharts.com/portfolios/permanent-portfolio/) and [All Seasons](https://portfoliocharts.com/portfolios/all-seasons-portfolio/) allocations. How much protection could a portfolio retain with 60% in equities and no dedicated cash or long-duration Treasury position?

The five digits are the weights in units of ten percentage points. The model restores those weights at each month-end, reinvests distributions and uses no leverage or market signals.

| Weight | Reference fund | Role and exposure |
| ---: | --- | --- |
| 40% | QQQ / QQQM | Nasdaq-100 companies drive growth and concentrate exposure in large growth stocks. |
| 20% | IEF | Intermediate US Treasuries limit sensitivity to interest rates relative to long bonds. |
| 20% | GLD | Gold provides exposure outside corporate earnings and bond coupons. |
| 10% | GNR | Resource producers participate in commodity cycles while retaining equity risk. |
| 10% | SCHD | Dividend-paying US companies diversify the equity allocation across styles. |

The defining choice is where the last 20% goes. Resource producers and dividend stocks bring total equity exposure to 60%. Compared with a conventional 60/40 portfolio, gold replaces half the bond allocation and the equity holdings differ substantially.

## The worst decade

The weakest ten-year holding period still compounded at **1.31% above inflation** in the proxy model. That result covers 472 overlapping windows. The Golden Butterfly had a higher floor, while broad US equities earned more over the full period.

![Ten-year rolling real returns of 42211, 60/40 and US stocks](docs/42211/decades.svg)

| Monthly rebalanced model | Real CAGR | Worst 10-year real CAGR | Max drawdown |
| --- | ---: | ---: | ---: |
| US stocks | 8.38% | −4.98% | −50.31% |
| **42211** | **6.97%** | **1.31%** | **−32.53%** |
| US 60/40 | 6.30% | −1.18% | −29.23% |
| Golden Butterfly | 6.02% | 2.09% | −18.16% |
| All Weather variant | 5.20% | 1.56% | −28.65% |
| Permanent Portfolio | 4.42% | 0.85% | −17.83% |

March 1977 through May 2026, the common period for all models. Drawdowns use nominal USD month-end wealth. Returns use US CPI. The [benchmark definitions](backtest.py) use the US market for stocks and resource equities for the All Weather commodity sleeve. These substitutions affect the comparisons.

## What could beat it?

A fixed mix of **30% QQQ, 10% IEF, 30% GLD and 30% SCHD** beat 42211 on all five aggregate measures below. This challenger emerged from a retrospective search of 4,598,126 allocations at one-percentage-point increments. Its selection used the ETF period, so the comparison includes selection bias.

| ETF history, November 2011 to May 2026 | 42211 | Challenger |
| --- | ---: | ---: |
| Real CAGR | 9.00% | 9.58% |
| Annualized volatility | 10.41% | 10.28% |
| Maximum drawdown | −20.34% | −18.93% |
| Sharpe ratio | 1.00 | 1.06 |
| Ulcer Index | 4.20% | 3.77% |

The ranking depends on the starting date. In the March 1990–February 2000 proxy window, 42211 led the challenger by 2.19 percentage points a year before inflation. [Compare all 544 ten-year windows](docs/42211/challenger.csv) using proxies from March 1971 and ETFs from November 2011. Negative values favor 42211.

## After publication

The [initial commit](https://github.com/Tateding/the-42211-portfolio/commit/c15193b5) recorded the five weights on 27 July 2026. Starting at that day's close, the model returned **−5.01%** through 16 December 2026. SPY, an S&P 500 tracker, returned **−5.58%** and QQQ returned **−6.24%**. The 0.57 percentage point lead over SPY covers fewer than five months.

![Cumulative total returns since July 2026 for 42211, SPY and QQQ](docs/42211/tracker.svg)

This [daily model series](docs/42211/tracker.csv) uses Nasdaq closing prices and distributions reinvested on ex-dividend dates. Distribution sources include Nasdaq and Stock Analysis for [SCHD](https://stockanalysis.com/etf/schd/dividend/), [SPY](https://stockanalysis.com/etf/spy/dividend/) and [GNR](https://stockanalysis.com/etf/gnr/dividend/). It excludes taxes, trading costs and account cash flows.

## Reproduce the figures

Run from the repository root with Python 3.10 or later.

```sh
python -m pip install numpy pandas matplotlib
python docs/42211/charts.py
```

The chart script reads the frozen [monthly returns and inflation](docs/42211/history.csv) and daily tracker. To refresh the underlying research with network access, run

```sh
python backtest.py
python src/institutional_report.py
python src/etf_validation.py
python src/proxy_fidelity.py
```

Reports and diagnostic tables appear in `outputs/`. The main backtest starts in 1986. The regime analysis uses each portfolio's available history and the common-window table starts in 1977. The contribution model directs deposits to target weights without selling existing holdings, so its money-weighted returns differ from the lump-sum figures above.

### How much do the proxies matter?

The [long history](docs/data_sources.md) uses Nasdaq Composite price changes, synthetic Treasury returns, monthly-average gold prices, US resource industries and a high-dividend stock portfolio. The Nasdaq series omits dividends and differs from the Nasdaq-100. Averaging gold prices smooths volatility.

For November 2011 through May 2026, the proxy portfolio earned 8.29% real CAGR versus 9.00% for the ETFs. Replacing each proxy as its ETF becomes available changes the March 1971–May 2026 maximum drawdown from 32.53% to **39.55%**. That sensitivity matters when interpreting the historical loss figures.

[Allocation file](config/portfolio_42211.json) · [Risk measures](src/metrics.py) · [ETF validation](src/etf_validation.py)

