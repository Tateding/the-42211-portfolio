# The 42211 Portfolio

Tate designed 42211 for investors who want to keep 60% in equities but are willing to give up some upside for a smaller loss in a prolonged bear market. The five digits give the target weights in ten-percentage-point increments.

![40% QQQ, 20% IEF, 20% GLD, 10% GNR and 10% SCHD](docs/42211/allocation.svg)

**The hardest ten years began in February 1999.** An investor who held through January 2009 would have seen $10,000 grow to about $11,391 in purchasing power under the 42211 model. Over those same months, a conventional 60/40 mix ended near $9,147 and broad US stocks near $6,448.

These are historical simulations using monthly proxies. The [ETF tracker](#after-publication) starts in July 2026.

## Portfolio rules

The [Permanent Portfolio](https://portfoliocharts.com/portfolios/permanent-portfolio/) reserves half its capital for cash and long Treasuries. The [All Seasons allocation](https://portfoliocharts.com/portfolios/all-seasons-portfolio/) also relies heavily on long bonds. 42211 takes a different route. It keeps 20% in intermediate Treasuries and 20% in gold, leaving room for a larger equity position.

Within equities, two dollars go to the Nasdaq-100 for every dollar split between resource producers and dividend stocks. All three holdings can fall together in a stock market selloff. The resource allocation also brings company-specific risks that commodity futures would avoid.

The model rebalances monthly, reinvests distributions and uses no leverage or market signals.

| Weight | Reference fund | Role and exposure |
| ---: | --- | --- |
| 40% | QQQ / QQQM | Nasdaq-100 companies drive growth and concentrate exposure in large growth stocks. |
| 20% | IEF | Intermediate US Treasuries limit sensitivity to interest rates relative to long bonds. |
| 20% | GLD | Gold provides exposure outside corporate earnings and bond coupons. |
| 10% | GNR | Resource producers participate in commodity cycles while retaining equity risk. |
| 10% | SCHD | Dividend-paying US companies diversify the equity allocation across styles. |

## Growth and drawdown

From March 1977 through May 2026, 42211 compounded at **6.97% after inflation**. It earned 0.67 percentage points more per year than 60/40 and suffered a drawdown 3.30 points deeper. Against US stocks, it gave up 1.41 points of annual return and reduced the maximum drawdown by 17.78 points.

![Real compound returns versus maximum drawdown](docs/42211/tradeoffs.svg)

| Monthly rebalanced model | Real CAGR | Worst 10-year real CAGR | Max drawdown |
| --- | ---: | ---: | ---: |
| US stocks | 8.38% | −4.98% | −50.31% |
| **42211** | **6.97%** | **1.31%** | **−32.53%** |
| US 60/40 | 6.30% | −1.18% | −29.23% |
| Golden Butterfly | 6.02% | 2.09% | −18.16% |
| All Weather variant | 5.20% | 1.56% | −28.65% |
| Permanent Portfolio | 4.42% | 0.85% | −17.83% |

March 1977 through May 2026, the common period for all models. Drawdowns use nominal USD month-end wealth. Returns use US CPI. The [benchmark definitions](backtest.py) use the US market for stocks and resource equities for the All Weather commodity sleeve. These substitutions affect the comparisons.

## How much did the entry date matter?

42211 finished ahead of the Golden Butterfly in **71.9% of twenty-year periods**. Against US stocks, it finished ahead in only 35.5%. Investors who held through long equity rallies paid a substantial opportunity cost for the gold and Treasury positions.

![Percentage of matched periods in which 42211 finished ahead of each benchmark](docs/42211/horizons.svg)

The 60/40 comparison changes with the horizon. Despite a higher full-period return, 42211 led in just 44.3% of ten-year windows. Counting wins gives a narrow victory the same weight as a large one. Fund a portfolio just before the dot-com crash, for instance, and the size of the difference becomes clear.

![Rolling ten-year returns after inflation](docs/42211/decades.svg)

The lowest annualized real return for 42211 was **+1.31%**. Golden Butterfly had a higher minimum of +2.09%. Each point moves the starting date forward one month, so adjacent observations share 119 months of returns. The 472 windows describe historical experience and cannot be treated as independent trials.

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

