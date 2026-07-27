# Portfolio Backtest

This is a reproducible long-history backtest for a 4/2/2/1/1 style portfolio.
It avoids pretending that short-lived ETFs have 40 years of history. Instead,
it uses long public proxies and records those proxy choices explicitly.

## Default Proxies

| Sleeve | Current holding idea | Long-history proxy | Rationale |
|---|---|---|---|
| Growth equity | QQQM | FRED NASDAQ Composite price index | Long daily NASDAQ series back to 1971. Not a perfect Nasdaq-100 total-return proxy; dividends are understated. |
| Intermediate Treasuries | IEF | Synthetic 7-10 year Treasury return from FRED DGS10 | IEF history is too short; yield-duration approximation covers the full period. |
| Gold | Alipay gold ETF feeder | DataHub gold monthly price, sourced from World Bank Pink Sheet for modern data | Monthly spot gold back well before 1986. |
| Dividend equity | SCHD | Ken French high dividend-yield portfolio, value-weighted Hi 30 | Total-return dividend-stock proxy back to 1927. |
| Natural resources | GNR | Ken French natural-resource industry basket | Equal-weighted total-return basket of energy, metals, mining, coal, gold, and chemicals industries. |

The default test window starts at 1986-01 and runs to the latest month shared by
the required sources, usually around the latest Ken French monthly update.

## Run

```powershell
C:\Users\blodin\miniconda3\python.exe .\portfolio_backtest\backtest.py
```

Outputs are written to:

```text
portfolio_backtest/output/
```

Key files:

- `interactive_report.html`: polished interactive frontend report.
- `plotly-2.35.2.min.js`: local Plotly runtime required by the interactive report.
- `metrics.csv`: performance metrics by strategy.
- `metric_audit.md`: metric formulas and accuracy caveats.
- `monthly_returns.csv`: portfolio monthly returns.
- `asset_monthly_returns.csv`: proxy asset monthly returns.
- `proxy_notes.md`: exact data sources and proxy caveats.
- `equity_curves.png`, `drawdowns.png`, `risk_return.png`: charts.

To view the interactive report through a local server:

```powershell
cd C:\code\payment\portfolio_backtest\output
C:\Users\blodin\miniconda3\python.exe -m http.server 8765 --bind 127.0.0.1
```

Then open:

```text
http://127.0.0.1:8765/interactive_report.html
```

## Change Weights

Edit `PORTFOLIOS` in `backtest.py`. The default target portfolio is:

```python
"Target_42211": {
    "QQQM_proxy": 0.40,
    "IEF_synth": 0.20,
    "Gold": 0.20,
    "SCHD_proxy": 0.10,
    "GNR_proxy": 0.10,
}
```

## Caveats

This is a proxy backtest, not a perfect ETF reconstruction:

- NASDAQ Composite is not Nasdaq-100 and is price-return only.
- Synthetic bond returns use duration/yield approximation.
- SCHD is proxied by dividend-yield stocks, not quality/dividend-growth screens.
- GNR is proxied by U.S. industry portfolios, not global natural-resource stocks.
- Taxes, fund fees, withholding, FX, tracking error, and Alipay feeder costs are
  not modeled.
