# -*- coding: utf-8 -*-
"""Generate a research-grade report from portfolio backtest outputs."""

from __future__ import annotations

import html
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from metrics import num, pct  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
REPORT_HTML = OUT / "research_report.html"
REPORT_MD = OUT / "research_brief.md"

TARGET = "Target_42211"
DISPLAY = {
    "Target_42211": "42211 Target",
    "TLT_version": "TLT bond variant",
    "No_bond": "No-bond variant",
    "US_market_60_40": "US market 60/40",
    "US_market": "US market",
    "Golden_20_each": "Golden 20 each",
}
WEIGHTS = {
    "QQQM_proxy": 0.40,
    "IEF_synth": 0.20,
    "Gold": 0.20,
    "SCHD_proxy": 0.10,
    "GNR_proxy": 0.10,
}


def money_multiple(x: float | None) -> str:
    if x is None or not np.isfinite(x):
        return "n/a"
    return f"{x:.1f}x"


def load_outputs() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    metrics = pd.read_csv(OUT / "metrics_raw.csv", encoding="utf-8-sig").rename(columns={"Unnamed: 0": "strategy"})
    monthly = pd.read_csv(OUT / "monthly_returns.csv", encoding="utf-8-sig").rename(columns={"Unnamed: 0": "date"})
    assets = pd.read_csv(OUT / "asset_monthly_returns.csv", encoding="utf-8-sig").rename(columns={"Unnamed: 0": "date"})
    annual = pd.read_csv(OUT / "annual_returns.csv", encoding="utf-8-sig").rename(columns={"Unnamed: 0": "year"})
    crisis = pd.read_csv(OUT / "crisis_returns.csv", encoding="utf-8-sig")

    monthly["date"] = pd.to_datetime(monthly["date"])
    monthly = monthly.set_index("date")
    assets["date"] = pd.to_datetime(assets["date"])
    assets = assets.set_index("date")
    annual["year"] = annual["year"].astype(str)
    return metrics, monthly, assets, annual, crisis


def equity_curves(monthly: pd.DataFrame) -> pd.DataFrame:
    return (1 + monthly).cumprod()


def drawdowns(equity: pd.DataFrame) -> pd.DataFrame:
    return equity / equity.cummax() - 1


def rolling_cagr(monthly: pd.DataFrame, months: int) -> pd.DataFrame:
    return (1 + monthly).rolling(months).apply(np.prod, raw=True) ** (12 / months) - 1


def safe_float(row: pd.Series, col: str) -> float:
    value = row[col]
    if pd.isna(value):
        return float("nan")
    return float(value)


def strategy_row(metrics: pd.DataFrame, strategy: str) -> pd.Series:
    return metrics.loc[metrics["strategy"] == strategy].iloc[0]


def line_svg(series: dict[str, pd.Series], width: int = 900, height: int = 300, log_scale: bool = True) -> str:
    pad_l, pad_r, pad_t, pad_b = 58, 18, 18, 42
    all_values = pd.concat(series.values()).dropna()
    if log_scale:
        all_values = np.log(all_values[all_values > 0])
    ymin, ymax = float(all_values.min()), float(all_values.max())
    if math.isclose(ymin, ymax):
        ymax = ymin + 1
    dates = next(iter(series.values())).index
    xmin, xmax = dates.min().value, dates.max().value

    def xy(date, val):
        yval = math.log(val) if log_scale else val
        x = pad_l + (date.value - xmin) / (xmax - xmin) * (width - pad_l - pad_r)
        y = pad_t + (ymax - yval) / (ymax - ymin) * (height - pad_t - pad_b)
        return x, y

    colors = ["#0f766e", "#2563eb", "#7c3aed", "#dc2626", "#d97706", "#475569"]
    paths = []
    legend = []
    for idx, (name, s) in enumerate(series.items()):
        pts = [xy(d, float(v)) for d, v in s.dropna().items() if v > 0]
        if not pts:
            continue
        d = "M " + " L ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        color = colors[idx % len(colors)]
        paths.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2.4"/>')
        legend.append(
            f'<span class="legend-item"><i style="background:{color}"></i>{html.escape(name)}</span>'
        )

    grid = []
    for frac in [0, 0.25, 0.5, 0.75, 1]:
        y = pad_t + frac * (height - pad_t - pad_b)
        grid.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{width-pad_r}" y2="{y:.1f}" stroke="#e5e7eb"/>')

    return f"""
    <div class="svg-wrap">
      <svg viewBox="0 0 {width} {height}" role="img">
        {''.join(grid)}
        <line x1="{pad_l}" y1="{height-pad_b}" x2="{width-pad_r}" y2="{height-pad_b}" stroke="#94a3b8"/>
        <line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{height-pad_b}" stroke="#94a3b8"/>
        {''.join(paths)}
      </svg>
      <div class="legend">{''.join(legend)}</div>
    </div>
    """


def bar_svg(items: list[tuple[str, float]], width: int = 900, height: int = 280, pct_axis: bool = True) -> str:
    pad_l, pad_r, pad_t, pad_b = 155, 28, 16, 28
    vals = [v for _, v in items]
    vmin, vmax = min(vals + [0]), max(vals + [0])
    if math.isclose(vmin, vmax):
        vmax = vmin + 1
    span = vmax - vmin
    row_h = (height - pad_t - pad_b) / max(len(items), 1)
    zero_x = pad_l + (0 - vmin) / span * (width - pad_l - pad_r)
    bars = [f'<line x1="{zero_x:.1f}" y1="{pad_t}" x2="{zero_x:.1f}" y2="{height-pad_b}" stroke="#94a3b8"/>']
    for i, (name, value) in enumerate(items):
        y = pad_t + i * row_h + row_h * 0.18
        h = row_h * 0.64
        x = pad_l + (min(0, value) - vmin) / span * (width - pad_l - pad_r)
        x2 = pad_l + (max(0, value) - vmin) / span * (width - pad_l - pad_r)
        color = "#0f766e" if value >= 0 else "#dc2626"
        label = pct(value, 1) if pct_axis else num(value, 2)
        bars.append(f'<text x="8" y="{y+h*0.68:.1f}" font-size="12" fill="#334155">{html.escape(name)}</text>')
        bars.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(x2-x,1):.1f}" height="{h:.1f}" rx="3" fill="{color}"/>')
        text_x = x2 + 6 if value >= 0 else x - 46
        bars.append(f'<text x="{text_x:.1f}" y="{y+h*0.68:.1f}" font-size="12" fill="#0f172a">{label}</text>')
    return f'<div class="svg-wrap"><svg viewBox="0 0 {width} {height}" role="img">{"".join(bars)}</svg></div>'


def scatter_svg(metrics: pd.DataFrame, width: int = 640, height: int = 360) -> str:
    pad_l, pad_r, pad_t, pad_b = 58, 28, 24, 48
    xvals = metrics["Annual Vol"].astype(float)
    yvals = metrics["Real CAGR"].astype(float)
    xmin, xmax = float(xvals.min() * 0.9), float(xvals.max() * 1.08)
    ymin, ymax = float(yvals.min() * 0.85), float(yvals.max() * 1.12)
    colors = {
        TARGET: "#0f766e",
        "US_market": "#dc2626",
        "US_market_60_40": "#2563eb",
        "Golden_20_each": "#7c3aed",
        "No_bond": "#d97706",
        "TLT_version": "#0891b2",
    }

    def xy(x, y):
        px = pad_l + (x - xmin) / (xmax - xmin) * (width - pad_l - pad_r)
        py = pad_t + (ymax - y) / (ymax - ymin) * (height - pad_t - pad_b)
        return px, py

    pts = []
    for _, r in metrics.iterrows():
        name = r["strategy"]
        px, py = xy(float(r["Annual Vol"]), float(r["Real CAGR"]))
        radius = 8 if name == TARGET else 6
        pts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{radius}" fill="{colors.get(name, "#64748b")}"/>')
        pts.append(f'<text x="{px+10:.1f}" y="{py+4:.1f}" font-size="11" fill="#334155">{html.escape(DISPLAY.get(name, name))}</text>')

    return f"""
    <div class="svg-wrap">
      <svg viewBox="0 0 {width} {height}" role="img">
        <line x1="{pad_l}" y1="{height-pad_b}" x2="{width-pad_r}" y2="{height-pad_b}" stroke="#94a3b8"/>
        <line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{height-pad_b}" stroke="#94a3b8"/>
        <text x="{width/2-50:.1f}" y="{height-10}" font-size="12" fill="#475569">Annual volatility</text>
        <text x="4" y="18" font-size="12" fill="#475569">Real CAGR</text>
        {''.join(pts)}
      </svg>
    </div>
    """


def heat_color(value: float) -> str:
    if value >= 0.25:
        return "#0f766e"
    if value >= 0.10:
        return "#14b8a6"
    if value >= 0:
        return "#d9f99d"
    if value >= -0.10:
        return "#fed7aa"
    if value >= -0.20:
        return "#fb923c"
    return "#dc2626"


def annual_heatmap(annual: pd.DataFrame, strategy: str = TARGET) -> str:
    cells = []
    for _, r in annual.iterrows():
        value = float(r[strategy])
        color = heat_color(value)
        cells.append(
            f'<div class="heat-cell" style="background:{color}"><b>{html.escape(str(r["year"]))}</b><span>{pct(value, 1)}</span></div>'
        )
    return f'<div class="heat-grid">{"".join(cells)}</div>'


def table_html(df: pd.DataFrame, columns: list[str], pct_cols: set[str] | None = None) -> str:
    pct_cols = pct_cols or set()
    rows = []
    for _, r in df.iterrows():
        cells = []
        for c in columns:
            value = r[c]
            if c in pct_cols:
                text = pct(float(value), 1)
            elif isinstance(value, float):
                text = num(value, 2)
            else:
                text = str(value)
            cells.append(f"<td>{html.escape(text)}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    head = "".join(f"<th>{html.escape(c)}</th>" for c in columns)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>"


def make_report() -> None:
    metrics, monthly, assets, annual, crisis = load_outputs()
    eq = equity_curves(monthly)
    dd = drawdowns(eq)
    target = strategy_row(metrics, TARGET)
    market = strategy_row(metrics, "US_market")
    golden = strategy_row(metrics, "Golden_20_each")
    sixty = strategy_row(metrics, "US_market_60_40")

    roll10 = rolling_cagr(monthly[[TARGET]], 120)[TARGET].dropna()
    roll20 = rolling_cagr(monthly[[TARGET]], 240)[TARGET].dropna()
    roll30 = rolling_cagr(monthly[[TARGET]], 360)[TARGET].dropna()
    target_dd = dd[TARGET]
    worst_dd_date = target_dd.idxmin()
    worst_years = annual.sort_values(TARGET).head(5)[["year", TARGET]]

    sleeve_contrib = []
    for asset, weight in WEIGHTS.items():
        sleeve_contrib.append((asset.replace("_proxy", "").replace("_synth", ""), float(assets[asset].mean() * 12 * weight)))
    sleeve_contrib = sorted(sleeve_contrib, key=lambda x: x[1], reverse=True)

    crisis_target = crisis[crisis["strategy"] == TARGET][["period", "return"]]
    crisis_items = [(str(r["period"]), float(r["return"])) for _, r in crisis_target.iterrows()]

    risk_table = metrics[["strategy", "Real CAGR", "Annual Vol", "Sharpe", "Max Drawdown", "30Y Real SWR", "Longest DD Years"]].copy()
    risk_table["strategy"] = risk_table["strategy"].map(lambda s: DISPLAY.get(s, s))

    conclusion = (
        "42211 is a credible long-horizon core portfolio in the proxy test: it compounds far above inflation "
        "while cutting the US-market drawdown by roughly 18 percentage points. The price is real: it trails the "
        "pure US market in the strongest equity regimes and still suffers a one-third peak-to-trough loss in bad cycles."
    )
    decision = (
        "Use it only if the mandate is durable wealth building with controlled behavioral pain, not maximum upside. "
        "The portfolio is strongest as a disciplined default allocation; it is weakest if you will abandon it after "
        "multi-year drawdowns or judge it against a bull-market Nasdaq benchmark every year."
    )

    html_text = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>42211 Portfolio Research Report</title>
<style>
:root {{
  --ink:#0f172a; --muted:#64748b; --line:#e2e8f0; --panel:#ffffff;
  --bg:#f8fafc; --accent:#0f766e; --blue:#2563eb; --red:#dc2626;
}}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:var(--bg); color:var(--ink); font-family:Segoe UI, Arial, sans-serif; line-height:1.55; }}
.wrap {{ max-width:1180px; margin:0 auto; padding:32px 24px 64px; }}
.hero {{ padding:34px 0 20px; border-bottom:1px solid var(--line); }}
.kicker {{ color:var(--accent); font-weight:700; text-transform:uppercase; letter-spacing:.08em; font-size:13px; }}
h1 {{ margin:8px 0 10px; font-size:42px; line-height:1.08; letter-spacing:-.02em; }}
h2 {{ margin:38px 0 14px; font-size:24px; }}
h3 {{ margin:22px 0 8px; font-size:17px; }}
p {{ margin:0 0 12px; }}
.lead {{ font-size:18px; max-width:880px; color:#334155; }}
.grid {{ display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:14px; margin:22px 0; }}
.card {{ background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:16px; box-shadow:0 1px 2px rgba(15,23,42,.04); }}
.metric-label {{ color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:.06em; }}
.metric-value {{ font-size:28px; font-weight:750; margin-top:4px; }}
.metric-note {{ color:var(--muted); font-size:13px; margin-top:4px; }}
.two {{ display:grid; grid-template-columns:1.1fr .9fr; gap:16px; align-items:start; }}
.svg-wrap {{ background:#fff; border:1px solid var(--line); border-radius:8px; padding:12px; overflow:hidden; }}
.svg-wrap svg {{ width:100%; height:auto; display:block; }}
.legend {{ margin-top:6px; display:flex; gap:14px; flex-wrap:wrap; color:#475569; font-size:13px; }}
.legend-item i {{ display:inline-block; width:11px; height:11px; border-radius:50%; margin-right:6px; vertical-align:-1px; }}
table {{ width:100%; border-collapse:collapse; background:#fff; border:1px solid var(--line); border-radius:8px; overflow:hidden; }}
th,td {{ padding:10px 11px; border-bottom:1px solid var(--line); text-align:left; font-size:14px; }}
th {{ background:#f1f5f9; color:#334155; font-size:12px; text-transform:uppercase; letter-spacing:.05em; }}
tr:last-child td {{ border-bottom:none; }}
.callout {{ border-left:4px solid var(--accent); background:#ecfdf5; padding:14px 16px; border-radius:6px; }}
.warn {{ border-left-color:#d97706; background:#fffbeb; }}
.heat-grid {{ display:grid; grid-template-columns:repeat(8,minmax(0,1fr)); gap:6px; }}
.heat-cell {{ min-height:54px; border-radius:6px; padding:6px; color:#0f172a; display:flex; flex-direction:column; justify-content:space-between; font-size:12px; }}
.heat-cell span {{ font-weight:700; }}
.foot {{ margin-top:32px; color:var(--muted); font-size:13px; border-top:1px solid var(--line); padding-top:16px; }}
@media (max-width:900px) {{ .grid,.two {{ grid-template-columns:1fr; }} h1 {{ font-size:32px; }} .heat-grid {{ grid-template-columns:repeat(4,1fr); }} }}
</style>
</head>
<body>
<main class="wrap">
  <section class="hero">
    <div class="kicker">Long-horizon proxy backtest</div>
    <h1>42211 Portfolio Research Report</h1>
    <p class="lead">{html.escape(conclusion)}</p>
  </section>

  <section class="grid">
    <div class="card"><div class="metric-label">Real CAGR</div><div class="metric-value">{pct(safe_float(target, "Real CAGR"), 1)}</div><div class="metric-note">Inflation-adjusted, 1986-2026</div></div>
    <div class="card"><div class="metric-label">Max drawdown</div><div class="metric-value">{pct(safe_float(target, "Max Drawdown"), 1)}</div><div class="metric-note">Worst date: {worst_dd_date:%Y-%m}</div></div>
    <div class="card"><div class="metric-label">30Y real SWR</div><div class="metric-value">{pct(safe_float(target, "30Y Real SWR"), 1)}</div><div class="metric-note">Rolling retirement stress metric</div></div>
    <div class="card"><div class="metric-label">Real wealth multiple</div><div class="metric-value">{money_multiple(safe_float(target, "Real Final Wealth"))}</div><div class="metric-note">After CPI adjustment</div></div>
  </section>

  <section class="callout">
    <b>Investment judgement.</b> {html.escape(decision)}
  </section>

  <h2>1. What The Portfolio Is</h2>
  <div class="two">
    <div class="card">
      <p><b>Target allocation:</b> QQQ/QQQM 40%, IEF 20%, GLD 20%, GNR 10%, SCHD 10%.</p>
      <p><b>Research implementation:</b> long-history homologous proxies. This keeps the backtest honest: the report does not splice modern ETF tickers backward into eras when they did not exist.</p>
      <p><b>Mandate:</b> equity-led real compounding with enough diversifiers to reduce catastrophic behavioral pressure.</p>
    </div>
    <div>
      {bar_svg([(k, v) for k, v in WEIGHTS.items()], height=230)}
    </div>
  </div>

  <h2>2. Compounding Path</h2>
  {line_svg({DISPLAY["Target_42211"]: eq[TARGET], DISPLAY["US_market"]: eq["US_market"], DISPLAY["US_market_60_40"]: eq["US_market_60_40"], DISPLAY["Golden_20_each"]: eq["Golden_20_each"]})}

  <h2>3. Pain Profile</h2>
  <div class="two">
    <div>
      {line_svg({"42211 drawdown": dd[TARGET] + 1, "US market drawdown": dd["US_market"] + 1, "60/40 drawdown": dd["US_market_60_40"] + 1}, log_scale=False)}
    </div>
    <div class="card">
      <h3>Interpretation</h3>
      <p>The target portfolio is not a low-volatility product. It can still lose roughly one-third peak-to-trough and can remain underwater for years.</p>
      <p>Its advantage is relative: the drawdown is materially less severe than pure US equities, while real CAGR remains strong.</p>
      <p>That makes it a behavioral compromise, not a magic allocation.</p>
    </div>
  </div>

  <h2>4. Risk / Return Positioning</h2>
  <div class="two">
    <div>{scatter_svg(metrics)}</div>
    <div>{table_html(risk_table, ["strategy", "Real CAGR", "Annual Vol", "Sharpe", "Max Drawdown", "30Y Real SWR", "Longest DD Years"], {"Real CAGR", "Annual Vol", "Max Drawdown", "30Y Real SWR"})}</div>
  </div>

  <h2>5. Crisis Behavior</h2>
  <div class="two">
    <div>{bar_svg(crisis_items, height=260)}</div>
    <div class="card">
      <p>The portfolio's bad periods are concentrated in equity-led crashes and inflation shocks, but the diversifiers change the shape of the loss.</p>
      <p>It was hurt in the dot-com bust, global financial crisis, COVID shock, and 2022 inflation shock. It did not eliminate crisis risk; it reduced and redistributed it.</p>
    </div>
  </div>

  <h2>6. Rolling Return Quality</h2>
  <section class="grid">
    <div class="card"><div class="metric-label">Worst 10Y CAGR</div><div class="metric-value">{pct(float(roll10.min()), 1)}</div><div class="metric-note">Best: {pct(float(roll10.max()), 1)}</div></div>
    <div class="card"><div class="metric-label">Worst 20Y CAGR</div><div class="metric-value">{pct(float(roll20.min()), 1)}</div><div class="metric-note">Best: {pct(float(roll20.max()), 1)}</div></div>
    <div class="card"><div class="metric-label">Worst 30Y CAGR</div><div class="metric-value">{pct(float(roll30.min()), 1)}</div><div class="metric-note">Best: {pct(float(roll30.max()), 1)}</div></div>
    <div class="card"><div class="metric-label">US market max DD</div><div class="metric-value">{pct(safe_float(market, "Max Drawdown"), 1)}</div><div class="metric-note">Target avoided part, not all, of this pain</div></div>
  </section>

  <h2>7. Annual Return Map</h2>
  {annual_heatmap(annual)}
  <h3>Worst target years</h3>
  {table_html(worst_years.rename(columns={TARGET: "Target return"}), ["year", "Target return"], {"Target return"})}

  <h2>8. Sleeve Contribution Approximation</h2>
  <div class="two">
    <div>{bar_svg(sleeve_contrib, height=250)}</div>
    <div class="card">
      <p>This is an approximate contribution view: sleeve weight multiplied by annualized average monthly proxy return. It is useful for intuition, not performance attribution with rebalancing effects.</p>
      <p>Growth equity carries much of the engine. Gold, dividend equity, resources, and Treasuries are there to reshape the path and crisis behavior.</p>
    </div>
  </div>

  <h2>9. Data Standard And Limits</h2>
  <div class="callout warn">
    <p><b>Strict data boundary:</b> this is a long-history proxy report, not a literal ETF-history report. Actual ETF validation should be added as a separate shorter-window layer once a stable source is chosen or manually cached.</p>
    <p><b>Known proxy limits:</b> NASDAQ Composite is broader than QQQ and price-return based; synthetic Treasury returns approximate duration exposure; SCHD and GNR are represented by factor/industry homologues, not exact ETF rules.</p>
  </div>

  <h2>10. Final Conclusion</h2>
  <div class="card">
    <p><b>Verdict:</b> suitable as a serious candidate for a long-term default allocation if you accept proxy uncertainty and can tolerate a roughly one-third drawdown.</p>
    <p><b>Do not use it if:</b> you require maximum bull-market upside, cannot tolerate years of underperformance versus Nasdaq, or would abandon the plan during a 30% drawdown.</p>
    <p><b>Next research step:</b> add actual ETF validation for QQQ/IEF/GLD/GNR/SCHD over their common live period, then compare tracking between real ETFs and the long-history homologues.</p>
  </div>

  <div class="foot">
    Generated from `projects/portfolio_backtest/outputs/*.csv`. Source layer: FRED, Kenneth French Data Library, and gold monthly data cache.
  </div>
</main>
</body>
</html>"""

    REPORT_HTML.write_text(html_text, encoding="utf-8")

    md = f"""# 42211 Portfolio Research Brief

## Verdict

{conclusion}

{decision}

## Key Metrics

- Period: {target["Start"]} to {target["End"]}
- Real CAGR: {pct(safe_float(target, "Real CAGR"), 1)}
- CAGR: {pct(safe_float(target, "CAGR"), 1)}
- Annual volatility: {pct(safe_float(target, "Annual Vol"), 1)}
- Sharpe: {num(safe_float(target, "Sharpe"), 2)}
- Max drawdown: {pct(safe_float(target, "Max Drawdown"), 1)}
- Longest drawdown: {num(safe_float(target, "Longest DD Years"), 2)} years
- 30Y real SWR: {pct(safe_float(target, "30Y Real SWR"), 1)}

## Comparative Read

- Versus US market: lower real CAGR, much shallower max drawdown.
- Versus 60/40: higher real CAGR, somewhat deeper max drawdown.
- Versus Golden 20 each: higher CAGR, lower Sharpe, longer drawdown.

## Data Boundary

This is a long-history homologous proxy test, not exact ETF history. Actual
ETF validation should be a separate shorter-window report.
"""
    REPORT_MD.write_text(md, encoding="utf-8")

    print(f"Wrote {REPORT_HTML}")
    print(f"Wrote {REPORT_MD}")


if __name__ == "__main__":
    make_report()
