"""
"Is this stock cheap because of unusual profits?" flags for the desk's ranking (shown, never used in the score).

The rule ranks stocks by profit and cash-flow yields over the last four quarters. A company whose last four quarters
were far above its own normal (a cyclical peak, a one-time gain, a temporary payment) looks cheap on those numbers and
stops looking cheap if profits fall back. These flags only point that out; the rule itself is unchanged, so no history
is being fitted. All figures are as reported (Sharadar ARQ quarters filed on or before the desk's date).

Flags (thresholds fixed by judgement, not tuned):
  margin_jump    operating margin over the last 4 quarters is at least 5 points and 1.3x above its average over
                 the 12 quarters before
  profit_jump    net income over the last 4 quarters is at least +50% above the middle of the three years before
                 (all three profitable), while revenue grew < 15% on the year before
  below_line     net income above operating income (gains outside the business: asset sales, tax items)
  cash_spike     free cash flow over the last 4 quarters is at least 2x its average yearly level over the 3 years
                 before (and that level was positive)
"""
import os

import numpy as np
import pandas as pd

COMPACT = os.path.join(os.path.dirname(__file__), "..", "data", "sharadar", "compact")
COLS = ["ticker", "dimension", "datekey", "reportperiod", "revenue", "opinc", "netinc", "fcf"]


def _r(x, d=1):
    return None if x is None or not np.isfinite(x) else round(float(x), d)


def flags_for(q: pd.DataFrame) -> list:
    """q: one company's ARQ quarters (reportperiod, revenue, opinc, netinc, fcf), oldest first, already cut at the
    desk's date. Returns [{code, ...numbers}]."""
    q = q.drop_duplicates("reportperiod", keep="last").tail(16)
    out = []
    if len(q) < 8:
        return out
    last, prev = q.iloc[-4:], q.iloc[-8:-4]          # last four quarters, the four before
    rev, op, ni, fcf = (float(last[c].sum(min_count=4)) for c in ("revenue", "opinc", "netinc", "fcf"))
    if len(q) >= 16:
        hist = q.iloc[-16:-4]
        h_rev, h_op = hist["revenue"].sum(min_count=12), hist["opinc"].sum(min_count=12)
        if np.isfinite(rev) and rev > 0 and np.isfinite(op) and np.isfinite(h_rev) and h_rev > 0 and np.isfinite(h_op):
            m_now, m_norm = op / rev * 100, h_op / h_rev * 100
            if m_norm > 0 and m_now - m_norm >= 5 and m_now >= 1.3 * m_norm:
                out.append({"code": "margin_jump", "now": _r(m_now), "normal": _r(m_norm)})
        h_fcf = hist["fcf"].sum(min_count=12) / 3
        if np.isfinite(fcf) and np.isfinite(h_fcf) and h_fcf > 0 and fcf >= 2 * h_fcf:
            out.append({"code": "cash_spike", "now_bn": _r(fcf / 1e9, 2), "normal_bn": _r(h_fcf / 1e9, 2)})
    if len(q) >= 16:
        # against the middle of the three years before (one bad year, e.g. a write-off, does not make a "jump")
        past = [float(q.iloc[-4 * k - 4: -4 * k]["netinc"].sum(min_count=4)) for k in (1, 2, 3)]
        p_rev = float(prev["revenue"].sum(min_count=4))
        if all(np.isfinite(past + [ni, rev, p_rev])) and min(past) > 0 and p_rev > 0:
            normal = float(np.median(past))
            g_ni, g_rev = (ni / normal - 1) * 100, (rev / p_rev - 1) * 100
            if g_ni >= 50 and g_rev < 15:
                out.append({"code": "profit_jump", "profit_growth": _r(g_ni, 0), "revenue_growth": _r(g_rev, 0)})
    if np.isfinite(ni) and np.isfinite(op) and ni > 0 and ni > op:
        out.append({"code": "below_line", "net_bn": _r(ni / 1e9, 2), "operating_bn": _r(op / 1e9, 2)})
    return out


def load(tickers, as_of: int) -> dict:
    """{ticker: [flags]} for the given tickers, from filings made on or before as_of (YYYYMMDD)."""
    f = pd.read_csv(os.path.join(COMPACT, "fundamentals.csv.gz"), usecols=COLS)
    f = f[(f.dimension == "ARQ") & f.ticker.isin(set(tickers))]
    cut = f"{str(as_of)[:4]}-{str(as_of)[4:6]}-{str(as_of)[6:]}"
    f = f[f.datekey <= cut].sort_values(["ticker", "reportperiod", "datekey"])
    out = {}
    for t, q in f.groupby("ticker", sort=False):
        fl = flags_for(q)
        if fl:
            out[t] = fl
    return out
