# -*- coding: utf-8 -*-
"""Validate the 42211 allocation on real ETF history over the common live window."""

from __future__ import annotations

import json
import math
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from metrics import longest_drawdown_years, max_drawdown, num, pct  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "cache" / "yahoo_etf"
OUT = ROOT / "outputs"

TICKERS = ["QQQ", "IEF", "GLD", "GNR", "SCHD"]
WEIGHTS = {"QQQ": 0.40, "IEF": 0.20, "GLD": 0.20, "GNR": 0.10, "SCHD": 0.10}
PROXY_STRATEGY = "Target_42211"


def ensure_dirs() -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)


def yahoo_chart_url(ticker: str) -> str:
    query = urllib.parse.urlencode(
        {
            "period1": 0,
            "period2": 9999999999,
            "interval": "1mo",
            "events": "history",
            "includeAdjustedClose": "true",
        }
    )
    return f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?{query}"


def fetch_yahoo_monthly(ticker: str) -> pd.Series:
    path = CACHE / f"{ticker.lower()}_chart_1mo.json"
    if path.exists() and path.stat().st_size > 0:
        raw = json.loads(path.read_text(encoding="utf-8"))
    else:
        req = urllib.request.Request(yahoo_chart_url(ticker), headers={"User-Agent": "Mozilla/5.0"})
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    text = resp.read().decode("utf-8")
                path.write_text(text, encoding="utf-8")
                raw = json.loads(text)
                break
            except Exception as exc:
                last_error = exc
                time.sleep(2 + 2 * attempt)
        else:
            raise RuntimeError(f"Failed to fetch Yahoo chart data for {ticker}") from last_error

    result = raw.get("chart", {}).get("result", [])
    if not result:
        err = raw.get("chart", {}).get("error")
        raise RuntimeError(f"Yahoo chart data missing for {ticker}: {err}")
    block = result[0]
    timestamps = block.get("timestamp") or []
    adj = block.get("indicators", {}).get("adjclose", [{}])[0].get("adjclose") or []
    if len(timestamps) != len(adj):
        raise RuntimeError(f"Timestamp/adjclose length mismatch for {ticker}")

    idx = pd.to_datetime(timestamps, unit="s", utc=True).tz_convert(None)
    s = pd.Series(adj, index=idx, name=ticker, dtype="float64").dropna().sort_index()
    # Yahoo monthly bars are dated around month open; convert to month end so all
    # sources align on monthly returns rather than timestamp convention.
    s.index = s.index.to_period("M").to_timestamp("M")
    s = s[~s.index.duplicated(keep="last")]
    return s


def load_real_etf_prices() -> pd.DataFrame:
    data = {ticker: fetch_yahoo_monthly(ticker) for ticker in TICKERS}
    prices = pd.concat(data.values(), axis=1).sort_index()
    return prices


def common_returns(prices: pd.DataFrame) -> pd.DataFrame:
    common = prices.dropna(how="any").copy()
    # Dropping missing prices before differencing would splice a return across
    # the gap as if the months were adjacent. Verify the retained window is
    # actually contiguous and drop any return computed over a break.
    ordinals = pd.Series(common.index.to_period("M").astype("int64"), index=common.index)
    broken = ordinals.diff() > 1
    returns = common.pct_change()
    if broken.any():
        print(
            f"  warning: {int(broken.sum())} month gap(s) inside the common price window; "
            "returns spanning a gap are dropped"
        )
        returns = returns[~broken.to_numpy()]
    return returns.dropna(how="any")


def load_proxy_returns() -> pd.Series:
    path = OUT / "monthly_returns.csv"
    df = pd.read_csv(path, encoding="utf-8-sig").rename(columns={"Unnamed: 0": "date"})
    df["date"] = pd.to_datetime(df["date"]).dt.to_period("M").dt.to_timestamp("M")
    return df.set_index("date")[PROXY_STRATEGY].astype(float).rename("Proxy_42211")


def load_cash_and_inflation(index: pd.DatetimeIndex) -> tuple[pd.Series, pd.Series]:
    assets = pd.read_csv(OUT / "asset_monthly_returns.csv", encoding="utf-8-sig").rename(columns={"Unnamed: 0": "date"})
    assets["date"] = pd.to_datetime(assets["date"]).dt.to_period("M").dt.to_timestamp("M")
    cash = assets.set_index("date")["Cash_proxy"].astype(float).reindex(index).fillna(0.0)

    cpi_path = ROOT / "data" / "cache" / "fred_CPIAUCSL.csv"
    cpi = pd.read_csv(cpi_path, na_values=".")
    date_col = cpi.columns[0]
    cpi[date_col] = pd.to_datetime(cpi[date_col]).dt.to_period("M").dt.to_timestamp("M")
    value = pd.to_numeric(cpi["CPIAUCSL"], errors="coerce")
    cpi_s = pd.Series(value.values, index=cpi[date_col]).dropna().sort_index()
    inflation = cpi_s.pct_change().reindex(index).fillna(0.0)
    return cash, inflation


def portfolio_return(returns: pd.DataFrame, weights: dict[str, float]) -> pd.Series:
    w = pd.Series(weights, dtype="float64")
    w = w / w.sum()
    return returns[w.index].mul(w, axis=1).sum(axis=1).rename("ETF_42211")


def cagr(r: pd.Series) -> float:
    if len(r) == 0:
        return float("nan")
    return float((1 + r).prod() ** (12 / len(r)) - 1)


def metrics_for(r: pd.Series, cash: pd.Series, inflation: pd.Series) -> dict[str, float | str | int]:
    r = r.dropna()
    cash = cash.reindex(r.index).fillna(0.0)
    inflation = inflation.reindex(r.index).fillna(0.0)
    real = (1 + r) / (1 + inflation) - 1
    excess = r - cash
    vol = float(r.std(ddof=0) * math.sqrt(12))
    # Reported "Annual Vol" is total-return vol, but Sharpe must be scaled by the
    # volatility of the excess return series it is built from.
    excess_vol = float(excess.std(ddof=0) * math.sqrt(12))
    # Downside deviation over the full sample (shortfalls counted as zero), which
    # matches backtest.py so the proxy and ETF layers stay directly comparable.
    downside = float(np.sqrt(np.mean(np.square(np.minimum(excess, 0.0)))) * math.sqrt(12))
    equity = (1 + r).cumprod()
    return {
        "Start": r.index.min().strftime("%Y-%m"),
        "End": r.index.max().strftime("%Y-%m"),
        "Months": int(len(r)),
        "CAGR": cagr(r),
        "Real CAGR": cagr(real),
        "Annual Vol": vol,
        "Sharpe": float(excess.mean() * 12 / excess_vol) if excess_vol else float("nan"),
        "Sortino": float(excess.mean() * 12 / downside) if downside and np.isfinite(downside) else float("nan"),
        "Max Drawdown": max_drawdown(equity),
        "Longest DD Years": longest_drawdown_years(equity),
        "Final Wealth": float(equity.iloc[-1]),
        "Real Final Wealth": float((1 + real).cumprod().iloc[-1]),
        "Best Month": float(r.max()),
        "Worst Month": float(r.min()),
        "Positive Month Rate": float((r > 0).mean()),
    }


def line_svg(series: dict[str, pd.Series], width: int = 900, height: int = 300) -> str:
    pad_l, pad_r, pad_t, pad_b = 58, 18, 18, 42
    values = pd.concat(series.values()).dropna()
    values = np.log(values[values > 0])
    ymin, ymax = float(values.min()), float(values.max())
    dates = next(iter(series.values())).index
    xmin, xmax = dates.min().value, dates.max().value

    def xy(date, val):
        yv = math.log(float(val))
        x = pad_l + (date.value - xmin) / (xmax - xmin) * (width - pad_l - pad_r)
        y = pad_t + (ymax - yv) / (ymax - ymin) * (height - pad_t - pad_b)
        return x, y

    colors = ["#0f766e", "#2563eb", "#dc2626"]
    parts = []
    legend = []
    for i, (name, s) in enumerate(series.items()):
        pts = [xy(d, v) for d, v in s.dropna().items() if v > 0]
        d = "M " + " L ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        color = colors[i % len(colors)]
        parts.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2.5"/>')
        legend.append(f'<span><i style="background:{color}"></i>{name}</span>')
    return f"""<div class="chart"><svg viewBox="0 0 {width} {height}">
      <line x1="{pad_l}" y1="{height-pad_b}" x2="{width-pad_r}" y2="{height-pad_b}" stroke="#94a3b8"/>
      <line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{height-pad_b}" stroke="#94a3b8"/>
      {''.join(parts)}
    </svg><div class="legend">{''.join(legend)}</div></div>"""


def bar_svg(items: list[tuple[str, float]], width: int = 760, height: int = 230) -> str:
    pad_l, pad_r, pad_t, pad_b = 150, 25, 16, 26
    vals = [v for _, v in items]
    vmin, vmax = min(vals + [0]), max(vals + [0])
    span = vmax - vmin if vmax != vmin else 1
    zero = pad_l + (0 - vmin) / span * (width - pad_l - pad_r)
    row_h = (height - pad_t - pad_b) / max(1, len(items))
    parts = [f'<line x1="{zero:.1f}" y1="{pad_t}" x2="{zero:.1f}" y2="{height-pad_b}" stroke="#94a3b8"/>']
    for i, (name, value) in enumerate(items):
        y = pad_t + i * row_h + row_h * 0.2
        h = row_h * 0.6
        x = pad_l + (min(0, value) - vmin) / span * (width - pad_l - pad_r)
        x2 = pad_l + (max(0, value) - vmin) / span * (width - pad_l - pad_r)
        color = "#0f766e" if value >= 0 else "#dc2626"
        parts.append(f'<text x="8" y="{y+h*.68:.1f}" font-size="12" fill="#334155">{name}</text>')
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(1,x2-x):.1f}" height="{h:.1f}" rx="3" fill="{color}"/>')
        parts.append(f'<text x="{(x2+6 if value>=0 else x-50):.1f}" y="{y+h*.68:.1f}" font-size="12">{pct(value,1)}</text>')
    return f'<div class="chart"><svg viewBox="0 0 {width} {height}">{"".join(parts)}</svg></div>'


def make_report() -> None:
    ensure_dirs()
    prices = load_real_etf_prices()
    etf_asset_returns = common_returns(prices)
    etf_port = portfolio_return(etf_asset_returns, WEIGHTS)
    proxy = load_proxy_returns().reindex(etf_port.index).dropna()
    etf_port = etf_port.reindex(proxy.index)
    aligned = pd.DataFrame({"ETF_42211": etf_port, "Proxy_42211": proxy}).dropna()
    cash, inflation = load_cash_and_inflation(aligned.index)

    metrics = {
        "ETF_42211": metrics_for(aligned["ETF_42211"], cash, inflation),
        "Proxy_42211_same_window": metrics_for(aligned["Proxy_42211"], cash, inflation),
    }
    mdf = pd.DataFrame(metrics).T
    tracking = aligned["ETF_42211"] - aligned["Proxy_42211"]
    corr = float(aligned["ETF_42211"].corr(aligned["Proxy_42211"]))
    tracking_error = float(tracking.std(ddof=0) * math.sqrt(12))
    annualized_gap = float((aligned["ETF_42211"].mean() - aligned["Proxy_42211"].mean()) * 12)

    prices.to_csv(OUT / "etf_validation_prices.csv", encoding="utf-8-sig")
    etf_asset_returns.to_csv(OUT / "etf_validation_asset_returns.csv", encoding="utf-8-sig")
    aligned.to_csv(OUT / "etf_validation_returns.csv", encoding="utf-8-sig")
    mdf.to_csv(OUT / "etf_validation_metrics.csv", encoding="utf-8-sig")

    eq = (1 + aligned).cumprod()
    dd = eq / eq.cummax() - 1
    crisis_items = [
        ("COVID shock", aligned.loc["2020-02-29":"2020-03-31", "ETF_42211"].add(1).prod() - 1),
        ("2022 inflation", aligned.loc["2022-01-31":"2022-10-31", "ETF_42211"].add(1).prod() - 1),
        ("2025-2026", aligned.loc["2025-01-31":, "ETF_42211"].add(1).prod() - 1),
    ]
    etf = mdf.loc["ETF_42211"]
    prox = mdf.loc["Proxy_42211_same_window"]
    verdict = (
        "The real ETF validation supports the proxy thesis over the shared live window "
        "if the goal is broad behavior, not perfect tracking. The ETF basket and proxy "
        f"portfolio have monthly return correlation of {corr:.2f}, with annualized tracking "
        f"error of {pct(tracking_error, 1)}."
    )
    if float(etf["Real CAGR"]) >= float(prox["Real CAGR"]) - 0.01 and float(etf["Max Drawdown"]) > float(prox["Max Drawdown"]) - 0.08:
        judgement = "Validation result: pass. The actual ETF basket is close enough to keep using the long-history proxy report as a strategic first-pass model."
    else:
        judgement = "Validation result: mixed. The proxy report remains useful, but the live ETF basket differs enough to treat the long-history findings cautiously."

    rows = []
    for name, row in mdf.iterrows():
        rows.append(
            "<tr>"
            f"<td>{name}</td><td>{row['Start']} to {row['End']}</td><td>{pct(float(row['CAGR']),1)}</td>"
            f"<td>{pct(float(row['Real CAGR']),1)}</td><td>{pct(float(row['Annual Vol']),1)}</td>"
            f"<td>{num(float(row['Sharpe']),2)}</td><td>{pct(float(row['Max Drawdown']),1)}</td>"
            f"<td>{row['Months']}</td></tr>"
        )

    html_text = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>42211 ETF Validation</title>
<style>
body{{margin:0;background:#f8fafc;color:#0f172a;font-family:Segoe UI,Arial,sans-serif;line-height:1.55}}
.wrap{{max-width:1100px;margin:0 auto;padding:34px 24px 64px}}h1{{font-size:40px;margin:6px 0 10px}}h2{{margin-top:34px}}
.k{{color:#0f766e;font-weight:700;text-transform:uppercase;letter-spacing:.08em;font-size:13px}}.lead{{font-size:18px;color:#334155;max-width:850px}}
.grid{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:22px 0}}.card{{background:white;border:1px solid #e2e8f0;border-radius:8px;padding:16px}}
.lab{{color:#64748b;text-transform:uppercase;letter-spacing:.06em;font-size:12px}}.val{{font-size:28px;font-weight:750;margin-top:4px}}
table{{width:100%;border-collapse:collapse;background:white;border:1px solid #e2e8f0}}th,td{{padding:10px;border-bottom:1px solid #e2e8f0;text-align:left}}th{{background:#f1f5f9;color:#334155;font-size:12px;text-transform:uppercase}}
.call{{border-left:4px solid #0f766e;background:#ecfdf5;padding:14px 16px;border-radius:6px;margin:18px 0}}.warn{{border-left-color:#d97706;background:#fffbeb}}
.chart{{background:white;border:1px solid #e2e8f0;border-radius:8px;padding:12px;margin:12px 0}}.chart svg{{width:100%;height:auto;display:block}}.legend{{display:flex;gap:14px;flex-wrap:wrap;font-size:13px;color:#475569}}.legend i{{display:inline-block;width:11px;height:11px;border-radius:50%;margin-right:6px;vertical-align:-1px}}
@media(max-width:850px){{.grid{{grid-template-columns:1fr}}h1{{font-size:30px}}}}
</style></head><body><main class="wrap">
<div class="k">Actual ETF common-window validation</div>
<h1>42211 ETF Validation</h1>
<p class="lead">{verdict}</p>
<div class="call"><b>{judgement}</b></div>
<section class="grid">
<div class="card"><div class="lab">ETF real CAGR</div><div class="val">{pct(float(etf['Real CAGR']),1)}</div></div>
<div class="card"><div class="lab">ETF max drawdown</div><div class="val">{pct(float(etf['Max Drawdown']),1)}</div></div>
<div class="card"><div class="lab">Proxy same-window real CAGR</div><div class="val">{pct(float(prox['Real CAGR']),1)}</div></div>
<div class="card"><div class="lab">Monthly correlation</div><div class="val">{num(corr,2)}</div></div>
</section>
<h2>Actual ETF vs Proxy Equity Curve</h2>
{line_svg({'Actual ETF 42211': eq['ETF_42211'], 'Proxy 42211 same window': eq['Proxy_42211']})}
<h2>Drawdown Path</h2>
{line_svg({'Actual ETF drawdown index': dd['ETF_42211'] + 1, 'Proxy drawdown index': dd['Proxy_42211'] + 1})}
<h2>Metrics</h2>
<table><thead><tr><th>Portfolio</th><th>Window</th><th>CAGR</th><th>Real CAGR</th><th>Vol</th><th>Sharpe</th><th>Max DD</th><th>Months</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
<h2>Selected Stress Windows</h2>
{bar_svg([(k, float(v)) for k, v in crisis_items])}
<h2>Interpretation</h2>
<div class="card">
<p>The actual ETF basket is the investable version of the idea. The proxy basket is the long-history research model. This report checks whether the two behave similarly during the common ETF live window.</p>
<p>The important read is not whether every month matches. It is whether return level, drawdown, and correlation are close enough for the long-history proxy study to remain useful.</p>
<p>ETF validation starts at {etf['Start']} because SCHD is the limiting sleeve in the current ticker set.</p>
</div>
<div class="call warn"><b>Boundary:</b> this is still not an execution-cost study. It excludes tax, FX, brokerage, rebalancing frictions, and personal cashflow timing by design.</div>
</main></body></html>"""
    (OUT / "etf_validation_report.html").write_text(html_text, encoding="utf-8")

    brief = f"""# 42211 Real ETF Validation

## Verdict

{verdict}

{judgement}

## Common Window

- Start: {etf['Start']}
- End: {etf['End']}
- Months: {int(etf['Months'])}

## Actual ETF 42211

- CAGR: {pct(float(etf['CAGR']), 1)}
- Real CAGR: {pct(float(etf['Real CAGR']), 1)}
- Annual volatility: {pct(float(etf['Annual Vol']), 1)}
- Sharpe: {num(float(etf['Sharpe']), 2)}
- Max drawdown: {pct(float(etf['Max Drawdown']), 1)}

## Proxy 42211 Same Window

- CAGR: {pct(float(prox['CAGR']), 1)}
- Real CAGR: {pct(float(prox['Real CAGR']), 1)}
- Annual volatility: {pct(float(prox['Annual Vol']), 1)}
- Sharpe: {num(float(prox['Sharpe']), 2)}
- Max drawdown: {pct(float(prox['Max Drawdown']), 1)}

## Tracking

- Monthly return correlation: {num(corr, 2)}
- Annualized tracking error: {pct(tracking_error, 1)}
- Annualized average return gap: {pct(annualized_gap, 1)}

## Boundary

This is actual ETF common-window validation only. It intentionally does not
include tax, FX, brokerage, rebalancing frictions, or personal execution rules.
"""
    (OUT / "etf_validation_brief.md").write_text(brief, encoding="utf-8")
    print("Wrote ETF validation outputs")
    print(mdf.to_string())
    print(f"correlation={corr:.3f} tracking_error={tracking_error:.4f} annualized_gap={annualized_gap:.4f}")


if __name__ == "__main__":
    make_report()
