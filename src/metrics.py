# -*- coding: utf-8 -*-
"""Shared numeric helpers for the backtest, ETF validation and report scripts.

max_drawdown / longest_drawdown_years / pct / num used to be copy-pasted across
backtest.py, etf_validation.py and institutional_report.py with minor
inconsistencies (e.g. differing epsilon guards). Import from here instead of
redefining them, so a fix in one place reaches every script.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def max_drawdown(equity: pd.Series) -> float:
    return float((equity / equity.cummax() - 1.0).min())


def longest_drawdown_years(equity: pd.Series) -> float:
    underwater = equity < equity.cummax()
    longest = current = 0
    for flag in underwater:
        current = current + 1 if flag else 0
        longest = max(longest, current)
    return longest / 12.0


def ulcer_index(equity: pd.Series) -> float:
    dd = equity / equity.cummax() - 1.0
    return float(np.sqrt(np.mean(np.square(np.minimum(dd, 0.0)))))


def pct(x: float | None, digits: int = 1) -> str:
    if x is None or not np.isfinite(x):
        return "n/a"
    return f"{x * 100:.{digits}f}%"


def num(x: float | None, digits: int = 2) -> str:
    if x is None or not np.isfinite(x):
        return "n/a"
    return f"{x:.{digits}f}"
