from __future__ import annotations

import io
import json
import math
import sys
import textwrap
import time
import urllib.request
import zipfile
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from metrics import longest_drawdown_years, max_drawdown, ulcer_index  # noqa: E402

DATA_DIR = ROOT / "data" / "cache"
OUT_DIR = ROOT / "outputs"
START = "1986-01-31"


FRED = {
    "NASDAQCOM": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=NASDAQCOM",
    "DGS10": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10",
    "DGS30": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS30",
    "CPIAUCSL": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CPIAUCSL",
}

KEN_FRENCH = {
    "industry_49": "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/49_Industry_Portfolios_CSV.zip",
    "dividend_yield": "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/Portfolios_Formed_on_D-P_CSV.zip",
    "factors": "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/F-F_Research_Data_Factors_CSV.zip",
    # Small-cap value sleeve, needed by the Golden Butterfly / Swedroe style
    # lazy portfolios. "SMALL HiBM" = small size, high book-to-market.
    "size_bm_6": "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/6_Portfolios_2x3_CSV.zip",
}

GOLD_MONTHLY = "https://datahub.io/core/gold-prices/r/monthly.csv"


PORTFOLIOS: dict[str, dict[str, float]] = {
    "Target_42211": {
        "QQQM_proxy": 0.40,
        "IEF_synth": 0.20,
        "Gold": 0.20,
        "SCHD_proxy": 0.10,
        "GNR_proxy": 0.10,
    },
    "TLT_version": {
        "QQQM_proxy": 0.40,
        "TLT_synth": 0.20,
        "Gold": 0.20,
        "SCHD_proxy": 0.10,
        "GNR_proxy": 0.10,
    },
    "No_bond": {
        "QQQM_proxy": 0.50,
        "Gold": 0.20,
        "SCHD_proxy": 0.15,
        "GNR_proxy": 0.15,
    },
    "US_market_60_40": {
        "US_market": 0.60,
        "IEF_synth": 0.40,
    },
    "US_market": {
        "US_market": 1.00,
    },
    "Golden_20_each": {
        "US_market": 0.20,
        "IEF_synth": 0.20,
        "Gold": 0.20,
        "SCHD_proxy": 0.20,
        "GNR_proxy": 0.20,
    },
}

# Well-known "lazy portfolio" reference allocations, kept separate from
# PORTFOLIOS so the existing six results and every downstream report stay
# byte-identical. These exist to give the target allocation an external
# benchmark rather than only comparing it against its own variants.
#
# Fidelity notes: no international-equity or REIT series is available in this
# data set, so portfolios that genuinely require them (Bogleheads 3-fund, Ivy,
# Core Four) are deliberately NOT included rather than faked with a US-only
# stand-in. What is here can be built honestly from the available sleeves.
LAZY_PORTFOLIOS: dict[str, dict[str, float]] = {
    # Harry Browne, 1981. Equal split across the four macro states.
    "Permanent_Browne": {
        "US_market": 0.25,
        "TLT_synth": 0.25,
        "Gold": 0.25,
        "Cash_proxy": 0.25,
    },
    # Same idea using intermediate rather than long duration; also reaches
    # further back because DGS10 starts in 1962 while DGS30 starts in 1977.
    "Permanent_IEF_variant": {
        "US_market": 0.25,
        "IEF_synth": 0.25,
        "Gold": 0.25,
        "Cash_proxy": 0.25,
    },
    # Tony Robbins' published version of Bridgewater's All Weather idea.
    "All_Weather": {
        "US_market": 0.30,
        "TLT_synth": 0.40,
        "IEF_synth": 0.15,
        "Gold": 0.075,
        "GNR_proxy": 0.075,
    },
    # Tyler / Portfolio Charts. Adds a small-value tilt to the Permanent shape.
    "Golden_Butterfly": {
        "US_market": 0.20,
        "SCV_proxy": 0.20,
        "TLT_synth": 0.20,
        "Cash_proxy": 0.20,
        "Gold": 0.20,
    },
    # Larry Swedroe's "Fat Tails" idea: small equity sleeve with a big factor
    # tilt, most of the book in high-quality bonds.
    "Swedroe_30SCV_70Bond": {
        "SCV_proxy": 0.30,
        "IEF_synth": 0.70,
    },
    # Buffett's instruction for his own estate.
    "Buffett_90_10": {
        "US_market": 0.90,
        "Cash_proxy": 0.10,
    },
}

ALL_PORTFOLIOS: dict[str, dict[str, float]] = {**PORTFOLIOS, **LAZY_PORTFOLIOS}


def ensure_dirs() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    OUT_DIR.mkdir(exist_ok=True)


def _cache_looks_valid(path: Path, data: bytes) -> bool:
    """Reject a cached file that is obviously truncated or an error page.

    'File exists and is non-empty' is not enough: a partial download or an HTML
    error page would otherwise be reused silently on every later run.
    """
    if len(data) < 512:
        return False
    if path.suffix == ".zip":
        return data[:2] == b"PK"
    head = data[:512].lstrip().lower()
    return not (head.startswith(b"<!doctype html") or head.startswith(b"<html"))


def download_bytes(url: str, name: str) -> bytes:
    path = DATA_DIR / name
    if path.exists() and path.stat().st_size > 0:
        cached = path.read_bytes()
        if _cache_looks_valid(path, cached):
            return cached
        print(f"  cache {name} looks corrupt ({len(cached)} bytes); re-downloading")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = resp.read()
            break
        except Exception as exc:
            last_error = exc
            time.sleep(2 + attempt * 3)
    else:
        raise RuntimeError(f"Failed to download {url}") from last_error
    path.write_bytes(data)
    return data


def fred_series(series_id: str) -> pd.Series:
    path = DATA_DIR / f"fred_{series_id}.csv"
    if path.exists() and path.stat().st_size > 0:
        df = pd.read_csv(path, na_values=".")
    else:
        df = pd.read_csv(FRED[series_id], na_values=".")
        df.to_csv(path, index=False)
    date_col = df.columns[0]
    df[date_col] = pd.to_datetime(df[date_col])
    s = pd.to_numeric(df[series_id], errors="coerce")
    s.index = df[date_col]
    return s.dropna().sort_index()


def monthly_last(s: pd.Series) -> pd.Series:
    return s.resample("ME").last().dropna()


def parse_ken_french_zip(url: str, cache_name: str, marker: str) -> pd.DataFrame:
    raw = download_bytes(url, cache_name)
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        text = zf.read(zf.namelist()[0]).decode("latin1")

    lines = text.splitlines()
    marker_idx = next(i for i, line in enumerate(lines) if marker in line)
    header_idx = marker_idx if lines[marker_idx].lstrip().startswith(",") else marker_idx + 1
    end_idx = header_idx + 1
    while end_idx < len(lines):
        first = lines[end_idx].split(",", 1)[0].strip()
        if not (first.isdigit() and len(first) == 6):
            break
        end_idx += 1

    csv_text = "\n".join(lines[header_idx:end_idx])
    df = pd.read_csv(io.StringIO(csv_text))
    first_col = df.columns[0]
    df[first_col] = pd.to_datetime(df[first_col].astype(str), format="%Y%m") + pd.offsets.MonthEnd(0)
    df = df.set_index(first_col)
    df.columns = [c.strip() for c in df.columns]
    df = df.apply(pd.to_numeric, errors="coerce")
    df = df.replace([-99.99, -999.0], np.nan)
    return df / 100.0


def load_factors() -> pd.DataFrame:
    return parse_ken_french_zip(
        KEN_FRENCH["factors"],
        "ken_french_factors.zip",
        "Mkt-RF",
    )


def gold_returns() -> pd.Series:
    raw = download_bytes(GOLD_MONTHLY, "gold_monthly.csv")
    df = pd.read_csv(io.BytesIO(raw))
    df["Date"] = pd.to_datetime(df["Date"]) + pd.offsets.MonthEnd(0)
    price = pd.to_numeric(df["Price"], errors="coerce")
    price.index = df["Date"]
    return price.sort_index().pct_change().rename("Gold")


def synthetic_treasury_returns(yield_series: pd.Series, duration: float, name: str) -> pd.Series:
    y = monthly_last(yield_series).ffill() / 100.0
    dy = y.diff()
    # Duration approximation: carry from starting yield minus price impact from yield change.
    ret = y.shift(1) / 12.0 - duration * dy
    return ret.rename(name)


def build_asset_universe() -> pd.DataFrame:
    """Full monthly return panel with NO date filtering and NO cross-asset
    alignment, so each series keeps its own real history.

    Callers that need a rectangular panel (the main backtest) align it
    themselves; callers that evaluate one portfolio at a time (the regime
    analysis, proxy_fidelity.py) should align only the columns they use, so a
    long-history portfolio is not truncated by an unrelated short series.
    """
    nasdaq = monthly_last(fred_series("NASDAQCOM")).pct_change().rename("QQQM_proxy")
    dgs10 = fred_series("DGS10")
    dgs30 = fred_series("DGS30")
    ief = synthetic_treasury_returns(dgs10, 7.5, "IEF_synth")
    tlt = synthetic_treasury_returns(dgs30, 17.5, "TLT_synth")

    dividend = parse_ken_french_zip(
        KEN_FRENCH["dividend_yield"],
        "ken_french_dividend_yield.zip",
        "Value Weight Returns -- Monthly",
    )
    schd = dividend["Hi 30"].rename("SCHD_proxy")

    industry = parse_ken_french_zip(
        KEN_FRENCH["industry_49"],
        "ken_french_49_industry.zip",
        "Average Value Weighted Returns -- Monthly",
    )
    resource_cols = [c for c in ["Mines", "Coal", "Oil", "Gold", "Chems", "Steel"] if c in industry.columns]
    gnr = industry[resource_cols].mean(axis=1).rename("GNR_proxy")

    size_bm = parse_ken_french_zip(
        KEN_FRENCH["size_bm_6"],
        "ken_french_6_2x3.zip",
        "Average Value Weighted Returns -- Monthly",
    )
    scv = size_bm["SMALL HiBM"].rename("SCV_proxy")

    factors = load_factors()
    us_market = (factors["Mkt-RF"] + factors["RF"]).rename("US_market")
    cash = factors["RF"].rename("Cash_proxy")

    return pd.concat(
        [nasdaq, ief, tlt, gold_returns(), schd, gnr, scv, us_market, cash], axis=1, sort=True
    )


def build_asset_returns() -> tuple[pd.DataFrame, pd.Series]:
    universe = build_asset_universe()
    cash = universe["Cash_proxy"]
    assets = universe.loc[pd.Timestamp(START) :]

    # Requiring every series to be present truncates the sample to the shortest
    # one. Report what that costs and which series is binding, so the usable
    # window is a stated fact rather than a silent side effect.
    before = assets.dropna(how="all")
    assets = assets.dropna(how="any")
    if not before.empty and len(assets) < len(before):
        first_valid = {c: before[c].first_valid_index() for c in before.columns}
        binding = max((v, c) for c, v in first_valid.items() if v is not None)
        print(
            f"  aligned window {assets.index.min():%Y-%m}..{assets.index.max():%Y-%m} "
            f"({len(assets)} of {len(before)} months); "
            f"start is bound by {binding[1]} (begins {binding[0]:%Y-%m})"
        )

    rf = cash.reindex(assets.index).fillna(0.0)
    return assets, rf


def inflation_returns(index: pd.DatetimeIndex) -> pd.Series:
    cpi = monthly_last(fred_series("CPIAUCSL")).pct_change().rename("Inflation")
    return cpi.reindex(index).ffill().fillna(0.0)


# Macro regimes. A single 1986-2026 window is dominated by one 40-year
# disinflation/bond-bull regime, which is exactly the environment a bond-heavy
# or duration-sensitive portfolio looks best in. Splitting the history stops a
# single favourable window from carrying the whole conclusion.
REGIMES = {
    "max_window": (None, None),
    "1971-82_stagflation": ("1971-03-31", "1982-12-31"),
    "1983-2021_disinflation": ("1983-01-31", "2021-12-31"),
    "2022+_rate_reset": ("2022-01-31", "2026-05-31"),
    "since_1986_legacy_window": (START, None),
}


def evaluate_portfolio(universe: pd.DataFrame, weights: dict[str, float],
                       start: str | None = None, end: str | None = None) -> dict | None:
    """Metrics for one portfolio, aligning only the assets it actually uses."""
    w = normalize_weights(weights)
    missing = [a for a in w if a not in universe.columns]
    if missing:
        raise KeyError(f"portfolio references missing assets: {missing}")

    sub = universe[list(w)].dropna(how="any")
    if start is not None:
        sub = sub.loc[sub.index >= pd.Timestamp(start)]
    if end is not None:
        sub = sub.loc[sub.index <= pd.Timestamp(end)]
    if len(sub) < 36:
        return None

    r = sum(sub[a] * wt for a, wt in w.items())
    rf = universe["Cash_proxy"].reindex(r.index).fillna(0.0)
    infl = inflation_returns(r.index)
    real_r = (1.0 + r) / (1.0 + infl) - 1.0
    equity = (1.0 + r).cumprod()
    real_equity = (1.0 + real_r).cumprod()
    years = len(r) / 12.0
    excess = r - rf
    excess_vol = excess.std(ddof=0)
    ui = ulcer_index(equity)
    cagr = equity.iloc[-1] ** (1.0 / years) - 1.0
    return {
        "Start": r.index.min().strftime("%Y-%m"),
        "End": r.index.max().strftime("%Y-%m"),
        "Years": round(years, 1),
        "CAGR": cagr,
        "Real CAGR": real_equity.iloc[-1] ** (1.0 / years) - 1.0,
        "Annual Vol": r.std(ddof=0) * np.sqrt(12),
        "Sharpe": excess.mean() / excess_vol * np.sqrt(12) if excess_vol else np.nan,
        "Max Drawdown": max_drawdown(equity),
        "Ulcer Index": ui,
        "UPI": cagr / ui if ui else np.nan,
        "Longest DD Years": longest_drawdown_years(equity),
    }


def regime_table(universe: pd.DataFrame, portfolios: dict[str, dict[str, float]] | None = None) -> pd.DataFrame:
    portfolios = portfolios if portfolios is not None else PORTFOLIOS
    rows = []
    for regime, (start, end) in REGIMES.items():
        for name, weights in portfolios.items():
            m = evaluate_portfolio(universe, weights, start, end)
            if m is None:
                continue
            rows.append({"regime": regime, "portfolio": name, **m})
    return pd.DataFrame(rows).set_index(["regime", "portfolio"])


# Ranking criteria. There is no single "best" ordering -- a portfolio that wins
# on raw return usually loses on pain, and one that wins on pain usually loses
# on growth. Each criterion is scored separately and the disagreement between
# them is the actual output.
RANK_CRITERIA = {
    # pure growth over the longest history each portfolio supports
    "real_cagr": ("Real CAGR", False),
    # return per unit of time-under-water (pain-adjusted growth)
    "upi": ("UPI", False),
    # classic risk-adjusted return
    "sharpe": ("Sharpe", False),
    # shallowest worst loss
    "max_drawdown": ("Max Drawdown", False),
    # shortest time spent below the prior peak
    "longest_dd": ("Longest DD Years", True),
}


def ranking_table(universe: pd.DataFrame, portfolios: dict[str, dict[str, float]] | None = None) -> pd.DataFrame:
    """Rank portfolios on several criteria, plus a regime-robustness score.

    ``worst_regime_real_cagr`` is the minimum real CAGR across the macro
    regimes: a minimax view that asks "how bad was this in the environment it
    liked least", which is the question a single favourable window cannot
    answer.
    """
    portfolios = portfolios if portfolios is not None else ALL_PORTFOLIOS
    full = regime_table(universe, portfolios)

    base = full.xs("max_window", level="regime").copy()

    regime_only = [r for r in REGIMES if r not in ("max_window", "since_1986_legacy_window")]
    worst = (
        full.loc[full.index.get_level_values("regime").isin(regime_only), "Real CAGR"]
        .groupby(level="portfolio")
        .min()
    )
    base["worst_regime_real_cagr"] = worst
    base["regimes_covered"] = (
        full.loc[full.index.get_level_values("regime").isin(regime_only)]
        .groupby(level="portfolio")
        .size()
    )

    for label, (col, ascending) in RANK_CRITERIA.items():
        base[f"rank_{label}"] = base[col].rank(ascending=ascending, method="min").astype(int)
    base["rank_worst_regime"] = base["worst_regime_real_cagr"].rank(ascending=False, method="min").astype(int)

    rank_cols = [c for c in base.columns if c.startswith("rank_")]
    base["rank_mean"] = base[rank_cols].mean(axis=1).round(2)
    return base.sort_values("rank_mean")


def common_window_start(universe: pd.DataFrame,
                        portfolios: dict[str, dict[str, float]] | None = None) -> pd.Timestamp:
    """Latest first-usable month across all portfolios, i.e. the earliest date
    from which every candidate can be compared on identical history."""
    portfolios = portfolios if portfolios is not None else ALL_PORTFOLIOS
    return max(universe[list(w)].dropna(how="any").index.min() for w in portfolios.values())


def common_window_ranking(universe: pd.DataFrame,
                          portfolios: dict[str, dict[str, float]] | None = None,
                          start: str | None = None) -> pd.DataFrame:
    """Rank every portfolio over one identical window.

    ``ranking_table`` lets each portfolio use its own maximum history, which is
    the right way to see a portfolio's own record but is NOT a fair comparison:
    a portfolio whose data only starts in 1977 avoided the 1929 depression by
    construction, while a 1926-start portfolio carries it. Here every candidate
    is measured over exactly the same months.
    """
    portfolios = portfolios if portfolios is not None else ALL_PORTFOLIOS
    begin = pd.Timestamp(start) if start else common_window_start(universe, portfolios)
    rows = {}
    for name, weights in portfolios.items():
        m = evaluate_portfolio(universe, weights, start=str(begin.date()))
        if m is not None:
            rows[name] = m
    df = pd.DataFrame(rows).T
    return df.sort_values("UPI", ascending=False)


def normalize_weights(weights: dict[str, float]) -> dict[str, float]:
    total = sum(weights.values())
    if not math.isclose(total, 1.0, abs_tol=1e-8):
        return {k: v / total for k, v in weights.items()}
    return weights


def portfolio_returns(assets: pd.DataFrame) -> pd.DataFrame:
    result = {}
    for name, weights in PORTFOLIOS.items():
        w = normalize_weights(weights)
        missing = [asset for asset in w if asset not in assets.columns]
        if missing:
            raise KeyError(f"{name} references missing assets: {missing}")
        result[name] = sum(assets[asset] * weight for asset, weight in w.items())
    return pd.DataFrame(result, index=assets.index)


def _solve_monthly_irr(cashflows: list[float]) -> float | None:
    """Bisection root-find for the monthly money-weighted return of a cashflow
    series (each contribution is a negative outflow, the final period also
    carries the terminal account value as a positive inflow).

    NPV(rate) is monotonically decreasing in rate for this cashflow shape (all
    outflows precede the one inflow), so bisection is safe -- no need for a
    Newton method or an external solver dependency.
    """

    def npv(rate: float) -> float:
        return sum(cf / (1.0 + rate) ** t for t, cf in enumerate(cashflows, start=1))

    # Over a multi-decade monthly series, (1+rate)**t underflows to exactly 0.0
    # in float64 once |rate| approaches 1.0 (e.g. 0.01**485), causing a
    # ZeroDivisionError. +/-50% a month is already an absurdly generous bracket
    # for a real monthly return, so it brackets any plausible root without
    # hitting that underflow.
    lo, hi = -0.5, 0.5
    if npv(lo) * npv(hi) > 0:
        return None
    for _ in range(80):
        mid = (lo + hi) / 2.0
        if npv(lo) * npv(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2.0


def dca_simulation(asset_returns: pd.DataFrame, weights: dict[str, float], monthly_contribution: float = 1000.0) -> dict:
    """Simulate dollar-cost averaging: a fixed contribution every month, split
    across the target weights and used to buy at that month's price. Existing
    shares are never sold to rebalance -- only where *new* money goes is
    adjusted, which matches how this project's own report already describes
    the intended practice ("direct new contributions to the underweight
    sleeve first").

    This is a materially different return profile from portfolio_returns()
    above, which models a lump sum invested on day one and rebalanced monthly
    back to the target weights. Comparing the two side by side is the point.
    """
    w = normalize_weights(weights)
    missing = [a for a in w if a not in asset_returns.columns]
    if missing:
        raise KeyError(f"DCA simulation references missing assets: {missing}")

    idx = asset_returns.index
    price = {a: (1.0 + asset_returns[a].fillna(0.0)).cumprod() for a in w}
    shares = {a: 0.0 for a in w}
    account_values = []
    for t in idx:
        for a, wt in w.items():
            price_t = price[a].loc[t]
            if price_t > 0:
                shares[a] += (monthly_contribution * wt) / price_t
        account_values.append(sum(shares[a] * price[a].loc[t] for a in w))

    account = pd.Series(account_values, index=idx, name="account_value")
    contributed = pd.Series(monthly_contribution, index=idx).cumsum().rename("contributed")

    cashflows = [-monthly_contribution] * len(idx)
    cashflows[-1] += account.iloc[-1]
    monthly_irr = _solve_monthly_irr(cashflows)
    annual_irr = (1.0 + monthly_irr) ** 12 - 1.0 if monthly_irr is not None else float("nan")

    # Drawdown of the account-value curve depends on how much was already
    # invested versus still-uncontributed when the crash hits, so it is not
    # comparable to the lump-sum "Max Drawdown" in a fixed direction: a crash
    # early in the schedule (small balance, contributions keep buying the dip)
    # can look shallower, while a crash after decades of compounding (balance
    # dominated by past gains, same as a mature lump sum) can look just as deep
    # or deeper. Report both; neither substitutes for the other.
    dd = account / account.cummax() - 1.0

    return {
        "Months": len(idx),
        "Total Contributed": float(contributed.iloc[-1]),
        "Final Value": float(account.iloc[-1]),
        "Value / Contributed": float(account.iloc[-1] / contributed.iloc[-1]),
        "Money-Weighted Annual Return": annual_irr,
        "Account Value Max Drawdown": float(dd.min()),
        "account_series": account,
        "contributed_series": contributed,
    }


def dca_metrics_table(assets: pd.DataFrame, inflation: pd.Series, monthly_contribution: float = 1000.0) -> pd.DataFrame:
    """DCA metrics for every portfolio in PORTFOLIOS, nominal and real.

    Real DCA reuses the same real-return deflation as metrics() -- real_r =
    (1+r)/(1+infl)-1 -- and runs the identical simulation on those real returns
    with the same nominal-looking contribution amount, which is equivalent to
    contributing a constant amount of *purchasing power* every month (i.e. the
    contribution grows with inflation in nominal terms). That is the standard
    way to compare a decades-long DCA plan across a period with varying
    inflation.
    """
    aligned_inflation = inflation.reindex(assets.index).fillna(0.0)
    real_assets = (1.0 + assets).div(1.0 + aligned_inflation, axis=0) - 1.0

    rows = {}
    for name, weights in PORTFOLIOS.items():
        nominal = dca_simulation(assets, weights, monthly_contribution)
        real = dca_simulation(real_assets, weights, monthly_contribution)
        rows[name] = {
            "Months": nominal["Months"],
            "Total Contributed": nominal["Total Contributed"],
            "Final Value": nominal["Final Value"],
            "Value / Contributed": nominal["Value / Contributed"],
            "Money-Weighted CAGR": nominal["Money-Weighted Annual Return"],
            "Real Money-Weighted CAGR": real["Money-Weighted Annual Return"],
            "Account Value Max Drawdown": nominal["Account Value Max Drawdown"],
        }
    return pd.DataFrame(rows).T


def format_dca_metrics(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in ["Money-Weighted CAGR", "Real Money-Weighted CAGR", "Account Value Max Drawdown"]:
        out[col] = out[col].map(pct)
    for col in ["Total Contributed", "Final Value"]:
        out[col] = out[col].map(lambda x: f"{x:,.0f}")
    out["Value / Contributed"] = out["Value / Contributed"].map(lambda x: f"{x:.2f}x")
    return out


def safe_withdrawal_rate(monthly_returns: pd.Series, years: int) -> float:
    # Binary-search the fixed real monthly withdrawal rate from initial capital
    # that survives every rolling window. Returns annualized percent of initial capital.
    n = years * 12
    if len(monthly_returns) < n:
        return np.nan
    windows = [monthly_returns.iloc[i : i + n].to_numpy() for i in range(len(monthly_returns) - n + 1)]

    def survives(rate_annual: float) -> bool:
        monthly_withdrawal = rate_annual / 12.0
        for rets in windows:
            value = 1.0
            for r in rets:
                value = value * (1.0 + r) - monthly_withdrawal
                if value <= 0:
                    return False
        return True

    lo, hi = 0.0, 0.20
    for _ in range(40):
        mid = (lo + hi) / 2.0
        if survives(mid):
            lo = mid
        else:
            hi = mid
    return lo


def metrics(returns: pd.DataFrame, rf: pd.Series, inflation: pd.Series) -> pd.DataFrame:
    rows = {}
    for name in returns.columns:
        r = returns[name].dropna()
        aligned_rf = rf.reindex(r.index).fillna(0.0)
        aligned_inflation = inflation.reindex(r.index).fillna(0.0)
        real_r = ((1.0 + r) / (1.0 + aligned_inflation) - 1.0).dropna()
        equity = (1.0 + r).cumprod()
        real_equity = (1.0 + real_r).cumprod()
        years = len(r) / 12.0
        cagr = equity.iloc[-1] ** (1.0 / years) - 1.0
        real_cagr = real_equity.iloc[-1] ** (1.0 / years) - 1.0
        vol = r.std(ddof=0) * np.sqrt(12)
        excess = r - aligned_rf
        downside = np.sqrt(np.mean(np.square(np.minimum(excess, 0.0)))) * np.sqrt(12)
        # Sharpe is defined on the excess return series, so the denominator must
        # be the volatility of the excess return, not of the total return.
        excess_vol = excess.std(ddof=0)
        sharpe = excess.mean() / excess_vol * np.sqrt(12) if excess_vol else np.nan
        sortino = excess.mean() * 12 / downside if downside else np.nan
        mdd = max_drawdown(equity)
        ui = ulcer_index(equity)
        rows[name] = {
            "Start": r.index.min().strftime("%Y-%m"),
            "End": r.index.max().strftime("%Y-%m"),
            "Months": len(r),
            "CAGR": cagr,
            "Real CAGR": real_cagr,
            "Annual Vol": vol,
            "Sharpe": sharpe,
            "Sortino": sortino,
            "Max Drawdown": mdd,
            "Calmar": cagr / abs(mdd) if mdd else np.nan,
            "Ulcer Index": ui,
            "UPI": cagr / ui if ui else np.nan,
            "Longest DD Years": longest_drawdown_years(equity),
            "Final Wealth": equity.iloc[-1],
            "Real Final Wealth": real_equity.iloc[-1],
            "10Y SWR": safe_withdrawal_rate(r, 10),
            "20Y SWR": safe_withdrawal_rate(r, 20),
            "30Y SWR": safe_withdrawal_rate(r, 30),
            "10Y Real SWR": safe_withdrawal_rate(real_r, 10),
            "20Y Real SWR": safe_withdrawal_rate(real_r, 20),
            "30Y Real SWR": safe_withdrawal_rate(real_r, 30),
        }
    return pd.DataFrame(rows).T


def format_metrics(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    pct_cols = [
        "CAGR",
        "Real CAGR",
        "Annual Vol",
        "Max Drawdown",
        "Ulcer Index",
        "10Y SWR",
        "20Y SWR",
        "30Y SWR",
        "10Y Real SWR",
        "20Y Real SWR",
        "30Y Real SWR",
    ]
    for col in pct_cols:
        out[col] = out[col].map(lambda x: "" if pd.isna(x) else f"{x:.2%}")
    for col in ["Sharpe", "Sortino", "Calmar", "UPI", "Longest DD Years", "Final Wealth", "Real Final Wealth"]:
        out[col] = out[col].map(lambda x: "" if pd.isna(x) else f"{x:.2f}")
    return out


def annual_returns(returns: pd.DataFrame) -> pd.DataFrame:
    return returns.groupby(returns.index.year).apply(lambda x: (1.0 + x).prod() - 1.0)


def rolling_cagr(returns: pd.DataFrame, months: int) -> pd.DataFrame:
    return (1.0 + returns).rolling(months).apply(np.prod, raw=True) ** (12.0 / months) - 1.0


def crisis_table(returns: pd.DataFrame) -> pd.DataFrame:
    windows = {
        "1987 Crash": ("1987-08-31", "1987-12-31"),
        "Dot-com Bust": ("2000-03-31", "2002-09-30"),
        "Global Financial Crisis": ("2007-10-31", "2009-02-28"),
        "COVID Shock": ("2020-02-29", "2020-03-31"),
        "2022 Inflation Shock": ("2022-01-31", "2022-10-31"),
    }
    rows = []
    for label, (start, end) in windows.items():
        sub = returns.loc[start:end]
        if sub.empty:
            continue
        total = (1.0 + sub).prod() - 1.0
        for strategy, value in total.items():
            rows.append({"period": label, "strategy": strategy, "return": value})
    return pd.DataFrame(rows)


def attribution_table(assets: pd.DataFrame, returns: pd.DataFrame, portfolio_name: str) -> pd.DataFrame:
    weights = normalize_weights(PORTFOLIOS[portfolio_name])
    rows = []
    for asset, weight in weights.items():
        total_asset_return = (1.0 + assets[asset]).prod() - 1.0
        rows.append(
            {
                "asset": asset,
                "weight": weight,
                "asset_cagr": (1.0 + total_asset_return) ** (12.0 / len(assets[asset].dropna())) - 1.0,
                "weighted_monthly_return": float((assets[asset] * weight).mean() * 12),
            }
        )
    return pd.DataFrame(rows)


def make_json_ready(df: pd.DataFrame, date_index: bool = True) -> list[dict]:
    out = df.copy()
    if date_index:
        out = out.reset_index(names="date")
        out["date"] = pd.to_datetime(out["date"]).dt.strftime("%Y-%m-%d")
    return json.loads(out.replace([np.inf, -np.inf], np.nan).to_json(orient="records"))


def pct(x: float) -> str:
    return "" if pd.isna(x) else f"{x:.1%}"


def report_payload(assets: pd.DataFrame, returns: pd.DataFrame, metrics_df: pd.DataFrame, inflation: pd.Series) -> dict:
    equity = (1.0 + returns).cumprod()
    drawdowns = equity / equity.cummax() - 1.0
    annual = annual_returns(returns)
    rolling_3y = rolling_cagr(returns, 36)
    rolling_5y = rolling_cagr(returns, 60)
    rolling_10y = rolling_cagr(returns, 120)
    corr = assets[["QQQM_proxy", "IEF_synth", "TLT_synth", "Gold", "SCHD_proxy", "GNR_proxy", "US_market"]].corr()
    swr_cols = ["10Y SWR", "20Y SWR", "30Y SWR", "10Y Real SWR", "20Y Real SWR", "30Y Real SWR"]
    swr = metrics_df[swr_cols].reset_index(names="strategy")
    metric_cols = ["CAGR", "Real CAGR", "Annual Vol", "Sharpe", "Sortino", "Max Drawdown", "Calmar", "UPI", "Longest DD Years"]
    comparison_order = ["Target_42211", "TLT_version", "No_bond", "Golden_20_each", "US_market_60_40", "US_market"]
    top = metrics_df.loc[comparison_order, metric_cols]

    return {
        "generated_at": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
        "range": {"start": returns.index.min().strftime("%Y-%m"), "end": returns.index.max().strftime("%Y-%m"), "months": int(len(returns))},
        "metrics": make_json_ready(top, date_index=False),
        "metrics_index": top.reset_index(names="strategy").replace([np.inf, -np.inf], np.nan).to_dict(orient="records"),
        "equity": make_json_ready(equity),
        "drawdowns": make_json_ready(drawdowns),
        "annual_returns": annual.reset_index(names="year").replace([np.inf, -np.inf], np.nan).to_dict(orient="records"),
        "rolling_3y": make_json_ready(rolling_3y.dropna()),
        "rolling_5y": make_json_ready(rolling_5y.dropna()),
        "rolling_10y": make_json_ready(rolling_10y.dropna()),
        "correlation": corr.reset_index(names="asset").replace([np.inf, -np.inf], np.nan).to_dict(orient="records"),
        "crisis": crisis_table(returns).replace([np.inf, -np.inf], np.nan).to_dict(orient="records"),
        "swr": swr.replace([np.inf, -np.inf], np.nan).to_dict(orient="records"),
        "attribution": attribution_table(assets, returns, "Target_42211").to_dict(orient="records"),
        "weights": [{"strategy": p, "asset": a, "weight": w} for p, ws in PORTFOLIOS.items() for a, w in normalize_weights(ws).items()],
        "inflation": make_json_ready(inflation.to_frame("Inflation")),
        "summary": {
            "target_cagr": pct(metrics_df.loc["Target_42211", "CAGR"]),
            "target_real_cagr": pct(metrics_df.loc["Target_42211", "Real CAGR"]),
            "target_dd": pct(metrics_df.loc["Target_42211", "Max Drawdown"]),
            "target_sharpe": f"{metrics_df.loc['Target_42211', 'Sharpe']:.2f}",
            "nobond_cagr": pct(metrics_df.loc["No_bond", "CAGR"]),
            "nobond_dd": pct(metrics_df.loc["No_bond", "Max Drawdown"]),
            "tlt_cagr": pct(metrics_df.loc["TLT_version", "CAGR"]),
            "tlt_dd": pct(metrics_df.loc["TLT_version", "Max Drawdown"]),
            "golden_upi": f"{metrics_df.loc['Golden_20_each', 'UPI']:.2f}",
            "target_upi": f"{metrics_df.loc['Target_42211', 'UPI']:.2f}",
            "golden_cagr": pct(metrics_df.loc["Golden_20_each", "CAGR"]),
            "golden_dd": pct(metrics_df.loc["Golden_20_each", "Max Drawdown"]),
            "market_cagr": pct(metrics_df.loc["US_market", "CAGR"]),
            "market_dd": pct(metrics_df.loc["US_market", "Max Drawdown"]),
        },
    }


def save_charts(returns: pd.DataFrame, metrics_df: pd.DataFrame) -> None:
    plt.rcParams["font.family"] = "Microsoft YaHei"
    plt.rcParams["axes.unicode_minus"] = False

    equity = (1.0 + returns).cumprod()
    ax = equity.plot(figsize=(12, 7), linewidth=1.8)
    ax.set_yscale("log")
    ax.set_title("Equity Curves, log scale")
    ax.set_ylabel("Growth of $1")
    ax.grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(OUT_DIR / "equity_curves.png", dpi=160)
    plt.close()

    dd = equity / equity.cummax() - 1.0
    ax = dd.plot(figsize=(12, 7), linewidth=1.5)
    ax.set_title("Drawdowns")
    ax.set_ylabel("Drawdown")
    ax.yaxis.set_major_formatter(lambda x, _: f"{x:.0%}")
    ax.grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(OUT_DIR / "drawdowns.png", dpi=160)
    plt.close()

    fig, ax = plt.subplots(figsize=(10, 7))
    for name, row in metrics_df.iterrows():
        ax.scatter(row["Annual Vol"], row["CAGR"], s=abs(row["Max Drawdown"]) * 1800 + 50, alpha=0.75)
        ax.annotate(
            f"{name}\nCAGR {row['CAGR']:.1%}, DD {row['Max Drawdown']:.1%}",
            (row["Annual Vol"], row["CAGR"]),
            fontsize=8,
            xytext=(6, 4),
            textcoords="offset points",
        )
    ax.set_title("Return vs Risk, bubble size = max drawdown")
    ax.set_xlabel("Annual volatility")
    ax.set_ylabel("CAGR")
    ax.xaxis.set_major_formatter(lambda x, _: f"{x:.0%}")
    ax.yaxis.set_major_formatter(lambda x, _: f"{x:.0%}")
    ax.grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(OUT_DIR / "risk_return.png", dpi=160)
    plt.close()


def write_proxy_notes(assets: pd.DataFrame) -> None:
    text = f"""# Proxy Notes

Backtest range after intersecting all required sources: {assets.index.min():%Y-%m} to {assets.index.max():%Y-%m}.

## Data Sources

- NASDAQ Composite: FRED `NASDAQCOM`.
- Treasury yields: FRED `DGS10` and `DGS30`.
- Gold: DataHub `gold-prices` monthly CSV, described as World Bank Pink Sheet for modern monthly data.
- Dividend stocks: Kenneth French Data Library, `Portfolios_Formed_on_D-P`, value-weighted `Hi 30`.
- Natural resources: Kenneth French Data Library, `49_Industry_Portfolios`, equal-weighted basket of `Mines`, `Coal`, `Oil`, `Gold`, `Chems`, and `Steel` when available.
- U.S. market and cash: Kenneth French `F-F_Research_Data_Factors`, `Mkt-RF + RF` and `RF`.

## Important Limitations

- `QQQM_proxy` is NASDAQ Composite price return, not Nasdaq-100 total return. This likely understates returns versus a true total-return Nasdaq proxy and may include broader NASDAQ exposure than QQQM.
- `IEF_synth` and `TLT_synth` are approximate constant-duration Treasury total returns. They use monthly yield changes and duration assumptions, not a full bond index curve model.
- `SCHD_proxy` captures high-dividend stocks, but not SCHD's quality, dividend-growth, and index construction filters.
- `GNR_proxy` is U.S. industry total return exposure, not global natural resources.
- No taxes, fund expense ratios, withholding tax, FX effects, Alipay feeder tracking error, bid/ask spreads, or contribution timing are modeled.
"""
    (OUT_DIR / "proxy_notes.md").write_text(textwrap.dedent(text), encoding="utf-8")


def write_metric_audit() -> None:
    text = """# Metric Audit

## Return Construction

- Portfolio returns are monthly rebalanced: each month uses the target weights in `PORTFOLIOS`.
- Asset returns are monthly total-return proxies when available. NASDAQ and gold are price-return proxies.
- Cash uses the Kenneth French monthly risk-free series.

## Metrics

- CAGR: compounded monthly portfolio return annualized over the full observed period.
- Real CAGR: monthly portfolio returns deflated by CPI inflation, then compounded and annualized.
- Annual Vol: standard deviation of monthly returns multiplied by `sqrt(12)`.
- Sharpe: annualized mean monthly excess return divided by annualized monthly volatility.
- Sortino: annualized mean monthly excess return divided by annualized downside semi-deviation of excess returns below zero.
- Max Drawdown: worst peak-to-trough decline in the compounded monthly equity curve.
- Calmar: CAGR divided by absolute max drawdown.
- Ulcer Index: square root of the mean squared drawdown.
- UPI: CAGR divided by Ulcer Index.
- Longest DD Years: longest continuous period below a prior high, measured in monthly observations.
- SWR: fixed annual withdrawal rate from initial capital that survives every rolling window of the given length. The withdrawal is taken as one-twelfth of the annual rate each month.
- Real SWR: the same rolling-window survival test applied to CPI-deflated monthly returns.

## Accuracy Caveats

- The results are suitable for comparing portfolio shapes, not for exact ETF replication.
- Treasury returns are duration approximations, not full bond-index reconstructions.
- SWR values are sensitive to the monthly timing convention, taxes, fees, and whether spending is modeled as real or nominal.
- The 2026 endpoint is limited by the latest shared monthly data source, currently Ken French through 2026-05.
"""
    (OUT_DIR / "metric_audit.md").write_text(textwrap.dedent(text), encoding="utf-8")


def write_interactive_report(payload: dict) -> None:
    data_json = json.dumps(payload, ensure_ascii=False)
    html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>42211 Long-History Portfolio Backtest -- Interactive Report</title>
  <script src="plotly-2.35.2.min.js"></script>
  <style>
    :root {{
      --ink: #17212b;
      --muted: #667085;
      --line: #d8dee7;
      --paper: #f6f7fb;
      --panel: #ffffff;
      --blue: #2563eb;
      --orange: #f59e0b;
      --green: #16a34a;
      --red: #dc2626;
      --purple: #7c3aed;
      --cyan: #0891b2;
      --pink: #db2777;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      color: var(--ink);
      background: var(--paper);
      font-family: "Microsoft YaHei", "Segoe UI", Arial, sans-serif;
      line-height: 1.58;
      overflow-x: hidden;
    }}
    header {{
      background: linear-gradient(135deg, #0f172a 0%, #1f3b73 58%, #17635f 100%);
      color: white;
      padding: 40px 28px 34px;
    }}
    .wrap {{ max-width: 1180px; margin: 0 auto; }}
    .eyebrow {{ color: #b7d7ff; font-size: 13px; letter-spacing: .08em; text-transform: uppercase; }}
    h1 {{ margin: 8px 0 12px; font-size: clamp(30px, 4vw, 54px); line-height: 1.08; letter-spacing: 0; }}
    .lede {{ max-width: 900px; color: #e5edf7; font-size: 18px; }}
    .meta {{ margin-top: 18px; color: #cbd5e1; font-size: 14px; }}
    nav {{
      position: sticky;
      top: 0;
      z-index: 10;
      background: rgba(255,255,255,.94);
      border-bottom: 1px solid var(--line);
      backdrop-filter: blur(10px);
    }}
    nav .wrap {{ display: flex; gap: 10px; overflow-x: auto; padding: 10px 18px; }}
    nav a {{ color: #334155; text-decoration: none; white-space: nowrap; font-size: 14px; padding: 6px 10px; border-radius: 6px; }}
    nav a:hover {{ background: #e8eef8; }}
    main {{ padding: 28px 18px 64px; }}
    section {{ margin: 0 auto 28px; max-width: 1180px; }}
    .panel {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 22px;
      box-shadow: 0 10px 26px rgba(15, 23, 42, .05);
      overflow: hidden;
    }}
    h2 {{ margin: 0 0 12px; font-size: 25px; letter-spacing: 0; }}
    h3 {{ margin: 0 0 10px; font-size: 18px; }}
    p {{ margin: 9px 0; }}
    .summary {{
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 12px;
      margin-top: 18px;
    }}
    .card {{
      background: #fbfcff;
      border: 1px solid #e2e8f0;
      border-radius: 8px;
      padding: 15px;
      min-height: 112px;
    }}
    .label {{ color: var(--muted); font-size: 13px; }}
    .value {{ font-size: 28px; font-weight: 800; margin-top: 3px; }}
    .sub {{ color: var(--muted); font-size: 13px; }}
    .grid2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }}
    .grid2 > * {{ min-width: 0; }}
    .chart {{ width: 100%; height: 500px; }}
    .chart.tall {{ height: 620px; }}
    .chart.short {{ height: 380px; }}
    .controls {{ display: flex; gap: 10px; flex-wrap: wrap; margin: 14px 0; }}
    button {{
      border: 1px solid #cbd5e1;
      background: white;
      color: #334155;
      border-radius: 6px;
      padding: 8px 12px;
      cursor: pointer;
      font: inherit;
    }}
    button.active {{ background: #1f3b73; color: white; border-color: #1f3b73; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
    #metricsTable, #crisisTable {{ max-width: 100%; overflow-x: auto; }}
    #metricsTable table, #crisisTable table {{ min-width: 680px; }}
    th, td {{ padding: 9px 10px; border-bottom: 1px solid #e5e7eb; text-align: right; }}
    th:first-child, td:first-child {{ text-align: left; }}
    th {{ color: #475569; background: #f8fafc; font-weight: 700; }}
    .note {{ color: var(--muted); font-size: 13px; }}
    .callout {{
      border-left: 4px solid var(--blue);
      background: #eef5ff;
      padding: 12px 14px;
      border-radius: 6px;
      margin: 14px 0;
    }}
    .good {{ color: #047857; }}
    .bad {{ color: #b91c1c; }}
    footer {{ max-width: 1180px; margin: 0 auto; color: var(--muted); padding: 0 18px 40px; }}
    @media (max-width: 880px) {{
      .summary, .grid2 {{ grid-template-columns: 1fr; }}
      .chart, .chart.tall {{ height: 420px; }}
      .chart.short {{ height: 360px; }}
      header {{ padding: 32px 20px; }}
      .panel {{ padding: 17px; }}
    }}
  </style>
</head>
<body>
<header>
  <div class="wrap">
    <div class="eyebrow">Portfolio Backtest · 1986-2026</div>
    <h1>The 42211 Portfolio: Not the Highest Return, but an Easier Risk Trade</h1>
    <p class="lede">This interactive report replays the QQQM / IEF / Gold / SCHD / GNR structure using long-history proxy data. The core question is not "which one returns the most" but "is 42211 already good enough, and what risk would it cost to optimize it further".</p>
    <div class="meta">Backtest range: <strong>{payload['range']['start']} to {payload['range']['end']}</strong>, {payload['range']['months']} months; generated {payload['generated_at']}; portfolios assume monthly rebalancing.</div>
  </div>
</header>
<nav>
  <div class="wrap">
    <a href="#summary">Summary</a>
    <a href="#definitions">Portfolio Definitions</a>
    <a href="#metrics">Metrics</a>
    <a href="#growth">Equity &amp; Drawdown</a>
    <a href="#rolling">Rolling Performance</a>
    <a href="#stress">Stress Tests</a>
    <a href="#assets">Asset Relationships</a>
    <a href="#withdrawal">Withdrawal Rates</a>
    <a href="#conclusion">Conclusion</a>
    <a href="#method">Method &amp; Caveats</a>
  </div>
</nav>
<main>
  <section id="summary" class="panel">
    <h2>Executive Summary</h2>
    <p><strong>42211 is not the return-maximizing choice, but it is close to the sustainable one.</strong> Nominal CAGR is <strong>{payload['summary']['target_cagr']}</strong>, real CAGR is <strong>{payload['summary']['target_real_cagr']}</strong>, max drawdown is <strong>{payload['summary']['target_dd']}</strong> -- materially lower risk than pure equity or the no-bond variant.</p>
    <p><strong>The no-bond variant's cost is clear.</strong> Its CAGR is <strong>{payload['summary']['nobond_cagr']}</strong>, but max drawdown widens to <strong>{payload['summary']['nobond_dd']}</strong>. That is not a free return boost -- it is an explicit trade for more psychological strain and a longer recovery.</p>
    <p><strong>The Golden 20 each variant is the best risk-adjusted, but sacrifices growth.</strong> Its CAGR is <strong>{payload['summary']['golden_cagr']}</strong>, max drawdown <strong>{payload['summary']['golden_dd']}</strong>, UPI <strong>{payload['summary']['golden_upi']}</strong>; it suits a more conservative investor, but may not suit a goal that is still in the accumulation stage.</p>
    <p><strong>Swapping IEF for TLT is not a decisive improvement.</strong> The TLT variant's CAGR is <strong>{payload['summary']['tlt_cagr']}</strong>, max drawdown <strong>{payload['summary']['tlt_dd']}</strong> -- close to the IEF version. Long-duration bonds are a viable minor tweak, not a case for switching wholesale.</p>
    <div class="summary">
      <div class="card"><div class="label">Target portfolio CAGR</div><div class="value">{payload['summary']['target_cagr']}</div><div class="sub">Real CAGR {payload['summary']['target_real_cagr']}</div></div>
      <div class="card"><div class="label">Target portfolio max drawdown</div><div class="value">{payload['summary']['target_dd']}</div><div class="sub">Sharpe {payload['summary']['target_sharpe']}</div></div>
      <div class="card"><div class="label">No-bond variant max drawdown</div><div class="value">{payload['summary']['nobond_dd']}</div><div class="sub">Higher return, clearly higher risk</div></div>
      <div class="card"><div class="label">Golden 20 each UPI</div><div class="value">{payload['summary']['golden_upi']}</div><div class="sub">Target portfolio UPI {payload['summary']['target_upi']}</div></div>
    </div>
  </section>

  <section id="definitions" class="panel">
    <h2>What's Actually Being Compared</h2>
    <p><strong>This report compares executable target strategies only -- it does not treat a temporary drift caused by today's price moves as a strategy.</strong> Portfolios assume monthly rebalancing by default; every weight below is a strategic target, not wherever an account happens to have drifted to on a given day.</p>
    <table>
      <thead><tr><th>Portfolio</th><th>Actual composition</th><th>Question it answers</th></tr></thead>
      <tbody>
        <tr><td>42211 Target</td><td>QQQM 40% / IEF 20% / Gold 20% / SCHD 10% / GNR 10%</td><td>Is the core strategy sound over the long run.</td></tr>
        <tr><td>TLT variant</td><td>QQQM 40% / TLT 20% / Gold 20% / SCHD 10% / GNR 10%</td><td>Is swapping intermediate for long-duration bonds worth it.</td></tr>
        <tr><td>No-bond variant</td><td>QQQM 50% / Gold 20% / SCHD 15% / GNR 15%</td><td>Does cutting bonds and raising equity improve things.</td></tr>
        <tr><td>Golden 20 each</td><td>US market 20% / IEF 20% / Gold 20% / High-dividend 20% / Resources 20%</td><td>How a more even, more defensive version performs.</td></tr>
        <tr><td>US market 60/40</td><td>US market 60% / IEF 40%</td><td>The traditional benchmark portfolio.</td></tr>
        <tr><td>US market</td><td>US market 100%</td><td>Pure-equity growth benchmark.</td></tr>
      </tbody>
    </table>
    <p class="note">A real account's current drift is still useful for deciding whether to rebalance, but it should not enter the main backtest ranking -- otherwise "state after a market move" gets misread as "active strategy".</p>
  </section>

  <section id="metrics" class="panel">
    <h2>Risk and Return Are Not a Single Ranking</h2>
    <p><strong>How to read this chart:</strong> the x-axis is annualized volatility, the y-axis is CAGR, and bubble size is max drawdown depth. Further up-left is more comfortable, but no portfolio gets the highest return and the lowest drawdown at once.</p>
    <div id="riskReturn" class="chart short"></div>
    <div class="grid2">
      <div>
        <h3>Core Metrics Table</h3>
        <p class="note">Exact values, for checking the chart's conclusions. Real CAGR and real withdrawal rates are already deflated by CPI.</p>
        <div id="metricsTable"></div>
      </div>
      <div>
        <h3>Metric Radar</h3>
        <p class="note">Each dimension is normalized to 0-1; max drawdown and volatility are inverted so further out is always better.</p>
        <div id="radar" class="chart short"></div>
      </div>
    </div>
  </section>

  <section id="growth" class="panel">
    <h2>The Real Test Is Not the Endpoint, It's Holding On</h2>
    <p><strong>The long-run equity curve shows where the return comes from; the drawdown chart shows how hard it is to hold.</strong> The target portfolio lags pure market and the no-bond variant on long-run growth, but its dips in periods like 2000-2002, 2008 and 2022 are noticeably shallower.</p>
    <div id="equity" class="chart"></div>
    <div id="drawdowns" class="chart"></div>
  </section>

  <section id="rolling" class="panel">
    <h2>Rolling Windows Reveal How Much Is Luck</h2>
    <p><strong>A single full-period CAGR easily hides how much depends on the starting point.</strong> Switching between 3-, 5- and 10-year rolling returns shows how stable each portfolio is across different market regimes. The target portfolio's edge isn't winning every window -- it's that its worst windows are more contained.</p>
    <div class="controls">
      <button data-roll="rolling_3y" class="active">3Y Rolling CAGR</button>
      <button data-roll="rolling_5y">5Y Rolling CAGR</button>
      <button data-roll="rolling_10y">10Y Rolling CAGR</button>
    </div>
    <div id="rollingChart" class="chart"></div>
    <div id="annualHeatmap" class="chart"></div>
  </section>

  <section id="stress" class="panel">
    <h2>Stress-Period Behavior Decides Whether You Quit Midway</h2>
    <p><strong>The no-bond and pure-equity variants look comfortable in booms, but the bill is heavier in stress periods.</strong> The table and chart below isolate a few classic shock windows: 1987, the dot-com bust, the financial crisis, the COVID shock, and the 2022 rate-hike/inflation period.</p>
    <div id="crisisChart" class="chart"></div>
    <div id="crisisTable"></div>
  </section>

  <section id="assets" class="panel">
    <h2>Diversification's Value Comes From Not Falling Together</h2>
    <p><strong>Gold, bonds and resource equities aren't there to go up every day -- they change the portfolio's shape across different macro regimes.</strong> The correlation heatmap shows which assets actually diversify; the attribution chart shows which sleeves drive 42211's long-run return.</p>
    <div class="grid2">
      <div id="corrHeatmap" class="chart"></div>
      <div id="attribution" class="chart"></div>
    </div>
  </section>

  <section id="withdrawal" class="panel">
    <h2>Withdrawal Rates Need to Be Read in Real Purchasing Power</h2>
    <p><strong>Nominal withdrawal rates often look better than they live.</strong> This section shows both nominal SWR and CPI-deflated real SWR side by side. It's meant for comparing portfolio resilience, not as a literal retirement withdrawal promise.</p>
    <div id="swrChart" class="chart"></div>
  </section>

  <section id="conclusion" class="panel">
    <h2>Is 42211 Optimal? It Depends What You're Optimizing For</h2>
    <p><strong>If the goal is the highest long-run terminal value, 42211 is not optimal.</strong> Pure US market and the no-bond variant both post higher full-period CAGR, with the no-bond variant also beating 42211. But that trade buys return with deeper drawdowns and heavier equity exposure: the no-bond variant's max drawdown reaches <strong>{payload['summary']['nobond_dd']}</strong>, and pure US market reaches <strong>{payload['summary']['market_dd']}</strong>.</p>
    <p><strong>If the goal is a more comfortable risk-adjusted ride, 42211 isn't the sole optimum either.</strong> The Golden 20 each variant has better UPI and a shorter longest drawdown, meaning a more evenly defensive portfolio suffers less. But its CAGR is lower than 42211's, so its long-run growth efficiency is also weaker.</p>
    <p><strong>If the goal is balancing growth, defense and sustainability during the accumulation phase, 42211 is a strong compromise.</strong> It keeps QQQM's growth engine, uses IEF and gold to cut tail risk, and adds SCHD/GNR for value, dividends and resource exposure. It doesn't win outright on any single metric, but it has no glaring weakness on most of the ones that matter.</p>
    <div class="callout"><strong>My take:</strong> there is currently no case for a major overhaul of 42211 in the name of "optimizing" it. A better fix is a rule, not a change of conviction: when a sleeve drifts more than 5 percentage points from target, direct new contributions to the underweight sleeve first; only consider selling the winners to rebalance once drift exceeds 8-10 points.</div>
    <p><strong>Minor tweaks worth considering:</strong></p>
    <ul>
      <li>If drawdown resistance and sleep quality matter more to you, cut QQQM from 40% to 35% and add the 5% to gold or IEF combined.</li>
      <li>If long-run growth matters more, keep 40% QQQM; cutting bonds is not recommended given how clearly it raises drawdown.</li>
      <li>If you want to try TLT, swap only part of the bond sleeve to long duration -- e.g. IEF 15% + TLT 5% -- rather than replacing it all at once.</li>
      <li>Holding gold at 15%-20% is a reasonable range; a current unrealized gold loss looks like normal volatility, not on its own a reason to cut the position.</li>
    </ul>
  </section>

  <section id="method" class="panel">
    <h2>Method, Proxies and the Limits of What This Explains</h2>
    <div class="callout"><strong>Read this at the right level:</strong> this report is suited to comparing portfolio structures, not to standing in for an exact ETF replay. It answers "is this 42211 asset exposure sound long-term", not "what a specific fund's historical NAV would actually have been".</div>
    <table>
      <thead><tr><th>Sleeve</th><th>Proxy</th><th>Main limitation</th></tr></thead>
      <tbody>
        <tr><td>QQQM</td><td>FRED NASDAQ Composite</td><td>Not the Nasdaq-100; total-return dividends are understated.</td></tr>
        <tr><td>IEF / TLT</td><td>Synthetic return from 10Y / 30Y US Treasury yields</td><td>A duration approximation, not a full bond-index curve.</td></tr>
        <tr><td>Gold</td><td>DataHub / World Bank monthly gold price</td><td>Does not net out fund fees, FX, or tracking error.</td></tr>
        <tr><td>SCHD</td><td>Ken French high-dividend-yield portfolio</td><td>Lacks SCHD's quality and dividend-growth screens.</td></tr>
        <tr><td>GNR</td><td>Ken French natural-resources industry basket</td><td>US-industry-weighted, not global resource equities.</td></tr>
      </tbody>
    </table>
    <p class="note">Full metric definitions: <code>output/metric_audit.md</code>. Proxy notes: <code>output/proxy_notes.md</code>.</p>
  </section>
</main>
<footer>Data sources: FRED, Kenneth French Data Library, DataHub Gold Prices, World Bank Commodity Markets. Interactive charts render via a local Plotly file -- keep <code>plotly-2.35.2.min.js</code> alongside this file when sharing it.</footer>

<script>
const DATA = {data_json};
const strategies = ["Target_42211","TLT_version","No_bond","Golden_20_each","US_market_60_40","US_market"];
const focusStrategies = ["Target_42211","TLT_version","No_bond","Golden_20_each","US_market"];
const strategyNames = {{
  Target_42211: "42211 Target",
  TLT_version: "TLT variant",
  No_bond: "No-bond variant",
  Golden_20_each: "Golden 20 each",
  US_market_60_40: "US market 60/40",
  US_market: "US market"
}};
const colors = {{
  Target_42211: "#2563eb",
  TLT_version: "#0891b2",
  No_bond: "#16a34a",
  Golden_20_each: "#db2777",
  US_market_60_40: "#7c3aed",
  US_market: "#8c564b"
}};
const pctFmt = v => (v == null || Number.isNaN(v)) ? "" : (v*100).toFixed(1) + "%";
const numFmt = v => (v == null || Number.isNaN(v)) ? "" : Number(v).toFixed(2);
const commonLayout = {{
  paper_bgcolor: "white",
  plot_bgcolor: "white",
  margin: {{l: 55, r: 26, t: 42, b: 52}},
  font: {{family: "Microsoft YaHei, Segoe UI, Arial", color: "#17212b"}},
  legend: {{orientation: "h", y: -0.2}},
  hovermode: "x unified"
}};
const config = {{responsive: true, displayModeBar: true, displaylogo: false}};

function seriesTrace(rows, key, name, mode="lines") {{
  return {{
    x: rows.map(d => d.date),
    y: rows.map(d => d[key]),
    name,
    mode,
    line: {{color: colors[key], width: key === "Target_42211" ? 3 : 2}},
    hovertemplate: "%{{x|%Y-%m}}<br>" + name + ": %{{y:.2%}}<extra></extra>"
  }};
}}

function renderRiskReturn() {{
  const rows = DATA.metrics_index;
  Plotly.newPlot("riskReturn", [{{
    x: rows.map(d => d["Annual Vol"]),
    y: rows.map(d => d["CAGR"]),
    text: rows.map(d => strategyNames[d.strategy]),
    mode: "markers+text",
    textposition: "top center",
    marker: {{
      size: rows.map(d => Math.max(18, Math.abs(d["Max Drawdown"]) * 105)),
      color: rows.map(d => colors[d.strategy]),
      opacity: 0.78,
      line: {{color: "white", width: 1.5}}
    }},
    customdata: rows.map(d => [d["Max Drawdown"], d["Sharpe"], d["Real CAGR"]]),
    hovertemplate: "%{{text}}<br>CAGR %{{y:.2%}}<br>Real CAGR %{{customdata[2]:.2%}}<br>Vol %{{x:.2%}}<br>Max drawdown %{{customdata[0]:.2%}}<br>Sharpe %{{customdata[1]:.2f}}<extra></extra>"
  }}], {{...commonLayout, title: "Return vs risk, bubble size = max drawdown", xaxis: {{tickformat: ".0%", title: "Annualized volatility"}}, yaxis: {{tickformat: ".0%", title: "CAGR"}}}}, config);
}}

function renderMetricsTable() {{
  const rows = DATA.metrics_index;
  const html = `<table><thead><tr><th>Portfolio</th><th>CAGR</th><th>Real CAGR</th><th>Max drawdown</th><th>Sharpe</th><th>UPI</th><th>Longest DD</th></tr></thead><tbody>` +
    rows.map(d => `<tr><td>${{strategyNames[d.strategy]}}</td><td>${{pctFmt(d.CAGR)}}</td><td>${{pctFmt(d["Real CAGR"])}}</td><td class="bad">${{pctFmt(d["Max Drawdown"])}}</td><td>${{numFmt(d.Sharpe)}}</td><td>${{numFmt(d.UPI)}}</td><td>${{numFmt(d["Longest DD Years"])}} yrs</td></tr>`).join("") +
    `</tbody></table>`;
  document.getElementById("metricsTable").innerHTML = html;
}}

function renderRadar() {{
  const rows = DATA.metrics_index;
  const metrics = [
    ["CAGR", false], ["Sharpe", false], ["Sortino", false], ["Calmar", false], ["UPI", false], ["Max Drawdown", true], ["Annual Vol", true]
  ];
  const valsByMetric = Object.fromEntries(metrics.map(([m, inv]) => {{
    const vals = rows.map(d => inv ? -d[m] : d[m]);
    const min = Math.min(...vals), max = Math.max(...vals);
    return [m, vals.map(v => (v - min) / ((max - min) || 1))];
  }}));
  const traces = rows.map((d, idx) => {{
    const r = metrics.map(([m]) => valsByMetric[m][idx]);
    r.push(r[0]);
    const theta = ["CAGR","Sharpe","Sortino","Calmar","UPI","Drawdown resistance","Low volatility","CAGR"];
    return {{type: "scatterpolar", r, theta, fill: "toself", name: strategyNames[d.strategy], line: {{color: colors[d.strategy]}}}};
  }});
  Plotly.newPlot("radar", traces, {{...commonLayout, title: "Normalized composite performance", polar: {{radialaxis: {{visible: false, range: [0,1]}}}}}}, config);
}}

function renderEquity() {{
  const traces = strategies.map(s => ({{
    x: DATA.equity.map(d => d.date),
    y: DATA.equity.map(d => d[s]),
    name: strategyNames[s],
    mode: "lines",
    line: {{color: colors[s], width: s === "Target_42211" ? 3 : 2}},
    hovertemplate: "%{{x|%Y-%m}}<br>%{{y:.2f}}x<extra></extra>"
  }}));
  Plotly.newPlot("equity", traces, {{...commonLayout, title: "Growth of $1 (log scale)", yaxis: {{type: "log", title: "Growth multiple"}}}}, config);
}}

function renderDrawdowns() {{
  const traces = strategies.map(s => seriesTrace(DATA.drawdowns, s, strategyNames[s]));
  Plotly.newPlot("drawdowns", traces, {{...commonLayout, title: "Historical drawdown", yaxis: {{tickformat: ".0%", title: "Drawdown"}}}}, config);
}}

function renderRolling(key="rolling_3y") {{
  const traces = focusStrategies.map(s => seriesTrace(DATA[key], s, strategyNames[s]));
  const title = key === "rolling_3y" ? "3-Year Rolling CAGR" : key === "rolling_5y" ? "5-Year Rolling CAGR" : "10-Year Rolling CAGR";
  Plotly.react("rollingChart", traces, {{...commonLayout, title, yaxis: {{tickformat: ".0%", title: "Rolling CAGR"}}}}, config);
}}

function renderAnnualHeatmap() {{
  const rows = DATA.annual_returns;
  const years = rows.map(d => d.year);
  const z = focusStrategies.map(s => rows.map(d => d[s]));
  Plotly.newPlot("annualHeatmap", [{{
    type: "heatmap",
    x: years,
    y: focusStrategies.map(s => strategyNames[s]),
    z,
    colorscale: [[0, "#b91c1c"], [0.5, "#f8fafc"], [1, "#047857"]],
    zmid: 0,
    colorbar: {{tickformat: ".0%"}},
    hovertemplate: "%{{y}}<br>%{{x}}: %{{z:.1%}}<extra></extra>"
  }}], {{...commonLayout, title: "Annual return heatmap", xaxis: {{dtick: 5}}, yaxis: {{automargin: true}}}}, config);
}}

function renderCrisis() {{
  const periods = [...new Set(DATA.crisis.map(d => d.period))];
  const shown = focusStrategies;
  const traces = shown.map(s => ({{
    type: "bar",
    x: periods,
    y: periods.map(p => (DATA.crisis.find(d => d.period === p && d.strategy === s) || {{}}).return),
    name: strategyNames[s],
    marker: {{color: colors[s]}},
    hovertemplate: "%{{x}}<br>%{{y:.1%}}<extra></extra>"
  }}));
  Plotly.newPlot("crisisChart", traces, {{...commonLayout, title: "Total return over classic stress windows", barmode: "group", yaxis: {{tickformat: ".0%", title: "Window return"}}}}, config);
  let html = `<table><thead><tr><th>Stress window</th>${{shown.map(s => `<th>${{strategyNames[s]}}</th>`).join("")}}</tr></thead><tbody>`;
  for (const p of periods) {{
    html += `<tr><td>${{p}}</td>` + shown.map(s => {{
      const v = (DATA.crisis.find(d => d.period === p && d.strategy === s) || {{}}).return;
      return `<td class="${{v < 0 ? "bad" : "good"}}">${{pctFmt(v)}}</td>`;
    }}).join("") + `</tr>`;
  }}
  html += `</tbody></table>`;
  document.getElementById("crisisTable").innerHTML = html;
}}

function renderCorr() {{
  const assets = DATA.correlation.map(d => d.asset);
  const z = assets.map(a => {{
    const row = DATA.correlation.find(d => d.asset === a);
    return assets.map(b => row[b]);
  }});
  Plotly.newPlot("corrHeatmap", [{{
    type: "heatmap", x: assets, y: assets, z, zmin: -1, zmax: 1,
    colorscale: [[0, "#2563eb"], [0.5, "#f8fafc"], [1, "#dc2626"]],
    hovertemplate: "%{{y}} vs %{{x}}<br>Correlation %{{z:.2f}}<extra></extra>"
  }}], {{...commonLayout, title: "Monthly return correlation between assets", xaxis: {{tickangle: -30}}, yaxis: {{automargin: true}}}}, config);
}}

function renderAttribution() {{
  const rows = DATA.attribution;
  Plotly.newPlot("attribution", [{{
    type: "bar",
    orientation: "h",
    y: rows.map(d => d.asset),
    x: rows.map(d => d.weighted_monthly_return),
    marker: {{color: "#2563eb"}},
    text: rows.map(d => pctFmt(d.weighted_monthly_return)),
    textposition: "auto",
    hovertemplate: "%{{y}}<br>Approx. weighted contribution %{{x:.2%}} / yr<extra></extra>"
  }}], {{...commonLayout, title: "Approximate annualized return contribution to 42211", xaxis: {{tickformat: ".1%", title: "Weight × avg monthly return × 12"}}, yaxis: {{automargin: true}}}}, config);
}}

function renderSWR() {{
  const rows = DATA.swr.filter(d => focusStrategies.includes(d.strategy));
  const labels = rows.map(d => strategyNames[d.strategy]);
  const cols = ["10Y SWR","20Y SWR","30Y SWR","10Y Real SWR","20Y Real SWR","30Y Real SWR"];
  const traces = cols.map(c => ({{
    type: "bar",
    x: labels,
    y: rows.map(d => d[c]),
    name: c,
    hovertemplate: "%{{x}}<br>%{{y:.1%}}<extra></extra>"
  }}));
  Plotly.newPlot("swrChart", traces, {{...commonLayout, title: "Safe withdrawal rate over rolling windows: nominal vs real", barmode: "group", yaxis: {{tickformat: ".0%", title: "Annual withdrawal, % of initial assets"}}}}, config);
}}

document.querySelectorAll("button[data-roll]").forEach(btn => {{
  btn.addEventListener("click", () => {{
    document.querySelectorAll("button[data-roll]").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    renderRolling(btn.dataset.roll);
  }});
}});

renderRiskReturn();
renderMetricsTable();
renderRadar();
renderEquity();
renderDrawdowns();
renderRolling();
renderAnnualHeatmap();
renderCrisis();
renderCorr();
renderAttribution();
renderSWR();
</script>
</body>
</html>
"""
    (OUT_DIR / "interactive_report.html").write_text(html, encoding="utf-8")


def main() -> None:
    ensure_dirs()
    assets, rf = build_asset_returns()
    inflation = inflation_returns(assets.index)
    returns = portfolio_returns(assets)
    metrics_df = metrics(returns, rf, inflation)

    assets.to_csv(OUT_DIR / "asset_monthly_returns.csv", encoding="utf-8-sig")
    returns.to_csv(OUT_DIR / "monthly_returns.csv", encoding="utf-8-sig")
    metrics_df.to_csv(OUT_DIR / "metrics_raw.csv", encoding="utf-8-sig")
    format_metrics(metrics_df).to_csv(OUT_DIR / "metrics.csv", encoding="utf-8-sig")
    annual_returns(returns).to_csv(OUT_DIR / "annual_returns.csv", encoding="utf-8-sig")
    crisis_table(returns).to_csv(OUT_DIR / "crisis_returns.csv", index=False, encoding="utf-8-sig")
    save_charts(returns, metrics_df)
    write_proxy_notes(assets)
    write_metric_audit()
    write_interactive_report(report_payload(assets, returns, metrics_df, inflation))

    dca_df = dca_metrics_table(assets, inflation, monthly_contribution=1000.0)
    dca_df.to_csv(OUT_DIR / "dca_metrics_raw.csv", encoding="utf-8-sig")
    format_dca_metrics(dca_df).to_csv(OUT_DIR / "dca_metrics.csv", encoding="utf-8-sig")

    universe = build_asset_universe()
    regimes = regime_table(universe, ALL_PORTFOLIOS)
    regimes.to_csv(OUT_DIR / "regime_metrics.csv", encoding="utf-8-sig")
    ranking = ranking_table(universe, ALL_PORTFOLIOS)
    ranking.to_csv(OUT_DIR / "portfolio_ranking.csv", encoding="utf-8-sig")
    common = common_window_ranking(universe, ALL_PORTFOLIOS)
    common.to_csv(OUT_DIR / "portfolio_ranking_common_window.csv", encoding="utf-8-sig")

    print(f"Backtest range: {assets.index.min():%Y-%m} to {assets.index.max():%Y-%m}")
    print(format_metrics(metrics_df).to_string())
    print("\nDCA mode (fixed monthly contribution, no sell-side rebalancing):")
    print(format_dca_metrics(dca_df).to_string())

    print("\nTarget_42211 across macro regimes (each using its own max available history):")
    target = regimes.xs("Target_42211", level="portfolio")[
        ["Start", "End", "Years", "Real CAGR", "Max Drawdown", "Ulcer Index", "Longest DD Years"]
    ].copy()
    for col in ["Real CAGR", "Max Drawdown", "Ulcer Index"]:
        target[col] = target[col].map(pct)
    print(target.to_string())

    print("\nRanking incl. lazy-portfolio benchmarks (max window; rank 1 = best on that criterion):")
    show = ranking[[
        "Years", "Real CAGR", "Max Drawdown", "Ulcer Index", "UPI", "Longest DD Years",
        "worst_regime_real_cagr", "rank_real_cagr", "rank_upi", "rank_max_drawdown",
        "rank_worst_regime", "rank_mean",
    ]].copy()
    for col in ["Real CAGR", "Max Drawdown", "Ulcer Index", "worst_regime_real_cagr"]:
        show[col] = show[col].map(pct)
    print(show.to_string())

    print(f"\nCommon-window ranking from {common['Start'].iloc[0]} "
          f"(identical history for every candidate), sorted by UPI:")
    cw = common[["Years", "Real CAGR", "Annual Vol", "Sharpe", "Max Drawdown",
                 "Ulcer Index", "UPI", "Longest DD Years"]].copy()
    for col in ["Real CAGR", "Annual Vol", "Max Drawdown", "Ulcer Index"]:
        cw[col] = cw[col].map(pct)
    for col in ["Sharpe", "UPI", "Longest DD Years"]:
        cw[col] = cw[col].map(lambda x: f"{x:.2f}")
    print(cw.to_string())
    print(f"\nSaved outputs to: {OUT_DIR}")


if __name__ == "__main__":
    main()
