# -*- coding: utf-8 -*-
"""Measure each long-history proxy against the real ETF it stands in for.

The portfolio-level correlation reported by etf_validation.py (0.96) hides
sleeve-level error, because independent sleeve errors partially cancel inside
the weighted sum. This measures every leg on its own so each proxy's bias is a
stated, re-measurable number rather than an assumption.

Run after the ETF cache exists:
    python src/proxy_fidelity.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

import backtest as bt  # noqa: E402
import etf_validation as ev  # noqa: E402

OUT = ROOT / "outputs"

# real ETF ticker -> proxy column name in the long-history universe
PAIRS = {
    "QQQ": "QQQM_proxy",
    "IEF": "IEF_synth",
    "GLD": "Gold",
    "GNR": "GNR_proxy",
    "SCHD": "SCHD_proxy",
}


def measure() -> pd.DataFrame:
    etf_returns = ev.common_returns(ev.load_real_etf_prices())
    universe = bt.build_asset_universe()

    rows = []
    for etf_col, proxy_col in PAIRS.items():
        a = etf_returns[etf_col].dropna()
        b = universe[proxy_col].dropna()
        idx = a.index.intersection(b.index)
        a, b = a.loc[idx], b.loc[idx]

        ann_etf = (1 + a).prod() ** (12 / len(a)) - 1
        ann_proxy = (1 + b).prod() ** (12 / len(b)) - 1
        rows.append(
            {
                "sleeve": etf_col,
                "proxy": proxy_col,
                "months": len(idx),
                "start": idx.min().strftime("%Y-%m"),
                "end": idx.max().strftime("%Y-%m"),
                "corr": a.corr(b),
                "etf_annual": ann_etf,
                "proxy_annual": ann_proxy,
                # positive = proxy overstates this sleeve's return
                "annual_gap": ann_proxy - ann_etf,
                "tracking_error": (a - b).std(ddof=0) * np.sqrt(12),
                # <1 means the proxy moves less than the real ETF
                "beta_to_etf": np.cov(b, a, ddof=0)[0, 1] / np.var(a, ddof=0),
                "vol_ratio": b.std(ddof=0) / a.std(ddof=0),
            }
        )
    return pd.DataFrame(rows).set_index("sleeve")


NOTES = {
    "IEF": "Sound. The constant-duration approximation tracks closely; beta slightly "
           "below 1 implies the assumed 7.5y duration is marginally short.",
    "SCHD": "Acceptable. Ken French high-dividend-yield decile is a value tilt rather "
            "than SCHD's quality screen, but the realised level matches well. The value "
            "premium was much stronger pre-2007 than after, so the pre-2007 history is "
            "likely flattered.",
    "QQQ": "Understates by ~2.9%/yr, and this is NOT primarily a missing-dividend issue: "
           "Ken French large-growth (which does include dividends) shows the same ~3% gap "
           "with a worse fit. The gap is NASDAQ-100's mega-cap concentration outrunning "
           "both the broad Composite and large-growth over 2011-2026. No free long-history "
           "NDX total-return series exists. Do NOT 'correct' the proxy upward by the "
           "measured gap: that would hard-code the assumption that the last 15 years of "
           "mega-cap dominance repeats for the whole backtest.",
    "GNR": "Overstates by ~3%/yr. GNR is a global index; Ken French industries are US-only, "
           "and US equities heavily outperformed international over the overlap window. "
           "Rebuilding the basket to match GNR's real 1/3 agriculture / 1/3 energy / "
           "1/3 metals structure improves shape (corr 0.919, beta 0.98, TE 7.9%) but makes "
           "the level worse (+5.5%), so the current equal-weight basket is retained. "
           "Including the Gold mining industry is correct, not double-counting: real GNR "
           "holds gold miners too.",
    "GLD": "WEAKEST LINK, and a methodology defect rather than an approximation. The "
           "DataHub series is a monthly AVERAGE price (its dates are year-month only), "
           "while every other series is month-end. Averaging smooths the series: gold "
           "volatility comes out ~24% too low, beta to GLD is ~0.5, and correlation with "
           "month-end GLD is only 0.68 while correlation with a 2-month-smoothed GLD is "
           "0.88 -- the signature of averaging. Consequence: with gold at 20% weight, the "
           "proxy layer UNDERSTATES portfolio volatility, drawdown and ulcer index. Treat "
           "the ETF-validation layer as the authoritative risk figure.",
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    df = measure()
    df.to_csv(OUT / "proxy_fidelity.csv", encoding="utf-8-sig")

    lines = [
        "# Proxy Fidelity vs Real ETFs",
        "",
        "Each long-history proxy measured against the ETF it stands in for, over their",
        "common live window. Regenerate with `python src/proxy_fidelity.py`.",
        "",
        "`annual_gap` is proxy minus ETF annualised return: positive means the proxy",
        "overstates that sleeve. `beta_to_etf` below 1 means the proxy moves less than",
        "the real thing.",
        "",
        "| sleeve | proxy | window | corr | ETF ann | proxy ann | gap | TE | beta | vol ratio |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for sleeve, r in df.iterrows():
        lines.append(
            f"| {sleeve} | `{r['proxy']}` | {r['start']}..{r['end']} | {r['corr']:.3f} | "
            f"{r['etf_annual']:.2%} | {r['proxy_annual']:.2%} | {r['annual_gap']:+.2%} | "
            f"{r['tracking_error']:.2%} | {r['beta_to_etf']:.2f} | {r['vol_ratio']:.2f} |"
        )
    lines += ["", "## Per-sleeve assessment", ""]
    for sleeve in df.index:
        lines += [f"### {sleeve}", "", NOTES.get(sleeve, ""), ""]
    lines += [
        "## Net effect on the headline numbers",
        "",
        "The sleeve biases do not all point the same way, so they partly offset:",
        "",
        "- QQQ understated (-2.9% x 40% weight) pulls the proxy portfolio return DOWN",
        "- GNR overstated (+3.1% x 10% weight) pushes it UP",
        "- Gold smoothing pulls measured RISK down without much affecting return",
        "",
        "Return biases roughly cancel (that is why the portfolio-level gap is only",
        "~0.7%/yr), but the risk understatement from gold smoothing does not cancel --",
        "nothing offsets it. Proxy-layer drawdown and ulcer index should be read as a",
        "floor, not an estimate.",
        "",
    ]
    (OUT / "proxy_fidelity.md").write_text("\n".join(lines), encoding="utf-8")

    print(df.to_string())
    print(f"\nWrote {OUT / 'proxy_fidelity.csv'}")
    print(f"Wrote {OUT / 'proxy_fidelity.md'}")


if __name__ == "__main__":
    main()
