# Data Sources And Homologous Proxies

The target portfolio is:

```text
QQQ/QQQM 40%
IEF      20%
GLD      20%
GNR      10%
SCHD     10%
```

Because several ETFs have short histories, this project uses long-history
homologous proxies for the main backtest and can later add actual ETF history as
a shorter validation window.

## Long-History Proxy Layer

| Sleeve | ETF idea | Proxy in backtest | Source |
|---|---|---|---|
| Growth equity | QQQ / QQQM | NASDAQ Composite price index | FRED `NASDAQCOM` |
| Intermediate Treasury | IEF | Synthetic 7-10Y Treasury return from DGS10 | FRED `DGS10` |
| Gold | GLD | Monthly gold price | DataHub gold monthly CSV |
| Dividend equity | SCHD | High-dividend-yield stock portfolio | Kenneth French `Portfolios_Formed_on_D-P`, Hi 30 |
| Natural resources | GNR | Natural-resource industry basket | Kenneth French `49_Industry_Portfolios` |
| Cash / RF | Cash | Risk-free monthly series | Kenneth French `F-F_Research_Data_Factors` |
| Inflation | CPI | CPI index | FRED `CPIAUCSL` |

### Measured proxy fidelity (2026-07-25)

Each proxy was measured against its real ETF over the common live window
(~2011-11 to 2026-05). Regenerate with `python src/proxy_fidelity.py`; full
write-up in `outputs/proxy_fidelity.md`.

| Sleeve | corr | annual gap | TE | beta | verdict |
|---|---|---|---|---|---|
| IEF | 0.993 | -0.29% | 0.74% | 0.95 | sound |
| SCHD | 0.942 | -0.21% | 4.69% | 0.97 | acceptable |
| QQQ | 0.985 | **-2.90%** | 3.00% | 0.97 | understates, not fixable |
| GNR | 0.910 | **+3.14%** | 9.75% | 1.11 | overstates, not fixable |
| GLD | **0.679** | +1.03% | 11.86% | **0.52** | **methodology defect** |

Three findings that were tested rather than assumed:

1. **QQQ's -2.9% gap is not a missing-dividend problem.** Ken French large
   growth (`BIG LoBM`, total return, 1926+) was tested as a replacement and
   showed the same ~3% gap with a *worse* fit (corr 0.968, beta 0.83). The gap
   is NASDAQ-100's mega-cap concentration outrunning both the broad Composite
   and large-growth over 2011-2026. Do not "correct" the proxy upward by the
   measured gap -- that hard-codes the assumption that recent mega-cap
   dominance repeats across the whole backtest.
2. **GNR's overstatement is US-vs-global, not basket construction.** A basket
   rebuilt to match GNR's real 1/3 agriculture / 1/3 energy / 1/3 metals
   structure improves shape (corr 0.919, beta 0.98, TE 7.9%) but worsens the
   level (+5.5%), so the original equal-weight basket is kept. Including the
   Gold mining industry is correct and is *not* double-counting the bullion
   sleeve -- real GNR holds gold miners too.
3. **The gold series is a monthly average, not month-end.** Its dates are
   year-month only, its correlation with month-end GLD is 0.68 while its
   correlation with a 2-month-smoothed GLD is 0.88, and its volatility is 24%
   too low (12.2% vs 16.1%). This is the signature of averaging. With gold at
   20% weight, **the proxy layer understates portfolio volatility, drawdown and
   ulcer index.** Read proxy-layer risk as a floor; the ETF-validation layer is
   the authoritative risk figure. Fixing this needs a month-end gold series
   (e.g. LBMA daily resampled to month-end).

Net effect: the return biases partly offset (QQQ understates at 40% weight, GNR
overstates at 10%), which is why the portfolio-level gap is only ~0.7%/yr. The
risk understatement from gold smoothing does **not** offset -- nothing pushes
the other way.

## Actual ETF Validation Layer

Implemented in `src/etf_validation.py` using Yahoo monthly adjusted closes for
`QQQ`, `IEF`, `GLD`, `GNR`, `SCHD` over their common window (2011-11 onward).

The validation layer does not replace the proxy layer. It answers a different
question: "How did the real ETFs behave over their shorter shared live period?"

## Current Official Sources Checked

- FRED has `NASDAQCOM` and Treasury/CPI series CSV endpoints.
- Kenneth French Data Library has 49 Industry Portfolios and dividend-yield
  portfolios.
- Stooq provides downloadable historical market CSVs and is a candidate for the
  actual ETF validation layer.
