"""What the basket bets on against the index, and the evidence study's small sums."""
import math

import numpy as np
import pytest

pytest.importorskip("pandas", minversion="1.0")
from research import evidence_study as es  # noqa: E402
from research import exposure as ex  # noqa: E402
from research.risk_model import STYLES  # noqa: E402


def setup(n=40):
    rng = np.random.default_rng(3)
    labels = np.array(["Energy", "Tech"])
    codes = np.array([k % 2 for k in range(n)])
    X = np.zeros((n, 2 + len(STYLES)))
    X[np.arange(n), codes] = 1.0
    X[:, 2:] = rng.normal(size=(n, len(STYLES)))
    A = rng.normal(size=(X.shape[1], X.shape[1])) * 0.02
    F = A @ A.T + np.eye(X.shape[1]) * 1e-5
    D = np.full(n, 0.006)
    b = np.linspace(4, 1, n)
    b /= b.sum()
    return X, F, D, b, codes, labels, np.array([f"S{k:02d}" for k in range(n)])


def test_a_basket_that_is_the_index_has_no_gap():
    X, F, D, b, codes, labels, tickers = setup()
    out = ex.describe(X, F, D, b.copy(), b, np.arange(len(b)), codes, labels, tickers)
    assert out["risk"]["tracking_error"] == 0 and out["risk"]["beta"] == 1.0
    assert out["active_share"] == 0 and all(s["active"] == 0 for s in out["sectors"])
    assert all(v == 0 for v in out["styles"].values())


def test_an_equal_weight_basket_is_read_against_the_index():
    X, F, D, b, codes, labels, tickers = setup()
    w = np.zeros(len(b))
    held = [11, 13, 15, 17, 20, 22, 38, 39]                   # five Tech names and three Energy, none of the ten largest
    w[held] = 1 / len(held)
    out = ex.describe(X, F, D, w, b, np.arange(len(b)), codes, labels, tickers)
    sec = {s["sector"]: s for s in out["sectors"]}
    assert sec["Tech"]["names"] == 5 and sec["Energy"]["names"] == 3
    assert round(sec["Tech"]["active"] + sec["Energy"]["active"], 1) == 0          # both fully invested
    r = out["risk"]
    assert abs(r["from_sectors"] + r["from_styles"] + r["from_stocks"] - 100) <= 1.5
    assert abs(sum(r["by_style"].values()) - r["from_styles"]) <= 3                # rounding of five parts
    vf, vs, per, e = ex.active_risk(X, F, D, w - b)
    assert math.isclose(per.sum(), vf) and math.isclose(r["tracking_error"], round(math.sqrt((vf + vs) * 12) * 100, 1))
    assert out["giants"]["held"] == 0 and out["giants"]["tickers"][0] == "S00"
    assert out["giants"]["index_weight"] == round(float(np.sort(b)[-10:].sum()) * 100, 1)
    assert out["names"] == 8 and out["active_share"] > 60
    assert sum(p["risk_share"] for p in out["positions"]) <= 101                   # the top positions' shares of the whole


def test_fewer_names_is_the_gap_between_the_short_list_and_the_whole_basket():
    X, F, D, b, codes, labels, tickers = setup()
    held = list(range(5, 35))                                   # 30 names, best-ranked first
    out = ex.fewer_names(X, F, D, held, sizes=(10, 20, 30, 50))
    assert set(out) == {"10", "20"}                             # nothing for a list as long as the basket, or longer
    assert out["10"] > out["20"] > 0                            # the fewer the names, the further from the basket
    # with no common factors the gap is the stocks' own risk alone: own variance x (1/n - 1/N), yearly
    Z = np.zeros_like(X)
    own = ex.fewer_names(Z, F, D, held, sizes=(10,))["10"]
    assert math.isclose(own, round(math.sqrt(0.006 * (1 / 10 - 1 / 30) * 12) * 100, 1))
    w = np.zeros(len(b))
    w[held] = 1 / len(held)
    assert ex.yearly_gap(X, F, D, w, w) == 0


def test_active_stats_and_the_range_around_them():
    rng = np.random.default_rng(1)
    index = rng.normal(0.008, 0.04, 120)
    model = index + 0.002 + rng.normal(0, 0.02, 120)
    s = es.active_stats(model, index)
    a = model - index
    assert s["months"] == 120 and math.isclose(s["tracking_error"], round(float(np.std(a, ddof=1) * math.sqrt(12)) * 100, 2))
    assert math.isclose(s["half_width_95"], round(1.96 * s["tracking_error"] / math.sqrt(10), 2), abs_tol=0.011)
    assert math.isclose(s["mean_active"], round(float(a.mean()) * 1200, 2))
    assert s["information_ratio"] == round(s["mean_active"] / s["tracking_error"], 2)


def test_relative_drawdown_finds_the_stretch_behind():
    months = [20200131 + 100 * k for k in range(8)]              # labels only
    index = np.zeros(8)
    model = np.array([0.10, -0.05, -0.05, -0.10, 0.02, 0.30, -0.01, 0.0])
    d = es.relative_drawdown(model, index, months)
    # high after January, low after April: 0.95 * 0.95 * 0.90 - 1 = -18.8%; February is the first month of the fall
    assert d["depth"] == -18.8 and d["months"] == 3 and d["from"] == "2020-02" and d["to"] == "2020-04"
    assert d["recovered"] == "2020-06" and d["longest_behind_months"] == 4 and d["open"] is True and d["now"] == -1.0
    flat = es.relative_drawdown(np.full(6, 0.01), np.zeros(6), months[:6])
    assert flat["depth"] == 0 and flat["open"] is False and flat["longest_behind_months"] == 0


def test_rolling_gap_and_years_to_know():
    index = np.full(24, 0.01)
    model = np.concatenate([np.full(12, 0.02), np.full(12, 0.0)])
    r = es.rolling_gap(model, index, 12)
    assert r["windows"] == 13 and r["best"] > 0 > r["worst"] and 0 < r["behind_pct"] < 100
    assert math.isclose(r["best"], ((1.02 ** 12) - (1.01 ** 12)) * 100, abs_tol=0.06)
    assert es.rolling_gap(model, index, 36) is None
    assert es.years_to_know(8.0, 2.0) == 64 and es.years_to_know(8.0, 4.0) == 16 and es.years_to_know(8.0, 0) is None
