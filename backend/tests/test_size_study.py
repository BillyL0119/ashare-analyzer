"""The size-matched basket's machinery (research/size_study.py), on made-up data only: the real run happens once."""
import numpy as np
import pytest

pytest.importorskip("pandas", minversion="1.0")
from research import size_study as S  # noqa: E402
from research.portfolio_study import simulate  # noqa: E402


class FakeBook:
    def __init__(self, months, ic):
        self.month, self.ic = months, ic


def world(n=160, n_months=40, seed=5):
    """A small market: a few giants, persistent scores, one stock that stops trading, two factors with a past."""
    rng = np.random.default_rng(seed)
    mc = np.exp(rng.normal(3, 1.4, n))
    mc[:3] *= 60                                                 # three giants
    codes = rng.integers(0, 4, n)
    base_a, base_b = rng.normal(size=n), rng.normal(size=n)
    months = []
    for k in range(n_months):
        month = (2005 + k // 12) * 10000 + (k % 12 + 1) * 100 + 28
        mc = mc * np.exp(rng.normal(0, 0.06, n))
        later = rng.normal(0.01, 0.08, n)
        large = np.ones(n, bool)
        if k >= 11:
            large[7] = False                                     # gone: no return after month 10
            later[7] = np.nan
        signed = {"a": base_a + 0.3 * rng.normal(size=n), "b": base_b + 0.3 * rng.normal(size=n), "size": -np.log(mc)}
        signed["a"][5] = np.nan                                  # one stock the model can never score
        signed["b"][5] = np.nan
        months.append((month, large, large, signed, later))
    past = [20000100 + i for i in range(1, 41)]
    books = {("large", "a"): FakeBook(past, list(0.05 + 0.01 * rng.normal(size=40))),
             ("large", "b"): FakeBook(past, list(0.04 + 0.01 * rng.normal(size=40)))}
    return books, months, codes


def test_groups_cut_the_index_into_equal_slices_of_value():
    rng = np.random.default_rng(1)
    mc = np.exp(rng.normal(3, 1.5, 400))
    member = np.ones(400, bool)
    member[:10] = False
    mc[20], mc[21] = np.nan, 0.0
    g = S.size_groups(mc, member, 5)
    assert (g[:10] == -1).all() and g[20] == -1 and g[21] == -1
    ok = g >= 0
    assert set(g[ok]) == {0, 1, 2, 3, 4}
    order = np.argsort(-mc[ok])
    assert (np.diff(g[ok][order]) >= 0).all()                    # bigger companies never sit in a later group
    w = mc[ok] / mc[ok].sum()
    biggest = w.max()
    for k in range(5):
        assert abs(w[g[ok] == k].sum() - 0.2) <= biggest         # each group is a fifth of the value, give or take one stock
    counts = [int((g == k).sum()) for k in range(5)]
    assert counts == sorted(counts)                              # few giants, many small ones


def test_pick_keeps_holdings_in_the_keep_zone_and_fills_with_the_best():
    order = [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]                       # best score first
    assert S.pick(order, set(), 3, 0.5) == [9, 8, 7]
    assert S.pick(order, {3, 0}, 3, 0.5) == [9, 8, 7]            # held but outside the best half: replaced
    assert S.pick(order, {5, 0}, 3, 0.5) == [5, 9, 8]            # held and still in the best half: stays
    assert S.pick(order, {5, 6, 7, 8}, 3, 0.5) == [8, 7, 6]      # more holdings in the zone than places: the best of them
    assert S.pick(order, {5}, 3, 0) == [9, 8, 7]                 # no keep rule
    assert S.pick(order[:2], {1}, 3, 0.3) == [9, 8]              # fewer names than places: all of them
    assert S.pick([], {1}, 3, 0.3) == []


def test_targets_give_every_group_the_same_money():
    books, months, codes = world()
    month, _, large, signed, _ = months[0]
    score = signed["a"] + signed["b"]
    mc = np.exp(-signed["size"])
    w, sizes = S.targets(score, mc, large, set(), 5, 10, 0.3)
    g = S.size_groups(mc, large, 5)
    assert abs(sum(w.values()) - 1) < 1e-12 and 5 not in w       # the unscorable stock is never held
    for k in range(5):
        names = [h for h in w if g[h] == k]
        companies, held = sizes[k]
        assert companies == int((g == k).sum()) and held == len(names) <= 10
        assert abs(sum(w[h] for h in names) - 0.2) < 1e-12
        assert len({round(w[h], 12) for h in names}) == 1        # equal amounts inside a group
        scorable = int(((g == k) & np.isfinite(score)).sum())
        assert held == min(10, scorable)                         # a small group is held whole
    assert sizes[0][1] < 10                                      # the giants' group here has fewer than ten


def test_one_group_reproduces_the_current_rule_month_for_month():
    books, months, codes = world()
    for cost in (0.001, 0.016):
        a, ta = simulate(books, months, codes, sector_neutral=True, ic_weights=True, every=3, keep_pct=0.3, n_names=20,
                         trend=False, cash_flags=[False] * len(months), drift=True, cost_rate=cost)
        b, tb = S.simulate_matched(books, months, codes, n_groups=1, per_group=20, keep_pct=0.3, every=3, cost_rate=cost)
        assert [m for m, _ in a] == [m for m, _ in b]
        assert np.allclose([r for _, r in a], [r for _, r in b], atol=1e-12) and np.allclose(ta, tb, atol=1e-12)


def test_the_matched_basket_starts_every_review_with_a_fifth_in_each_group():
    books, months, codes = world()
    log, info = [], []
    series, turns = S.simulate_matched(books, months, codes, n_groups=5, per_group=10, log=log, info=info)
    assert len(series) == len(months) and len(info) == len(turns) == 14          # a review every third month
    by_month = {m: (hl, w) for m, hl, w in log}
    for (month, sizes), (_, _, large, signed, _) in zip(info, months[::3]):
        hl, w = by_month[month]
        g = S.size_groups(np.exp(-signed["size"]), large, 5)
        for k in range(5):
            assert abs(sum(x for h, x in zip(hl, w) if g[h] == k) - 0.2) < 1e-9
        assert all(held <= 10 for _, held in sizes)
    assert all(7 not in hl for m, hl, _ in log if m >= months[11][0])            # the stock that stopped is gone
    assert abs(turns[0] - 0.5) < 1e-12 and all(0 <= t <= 1 for t in turns)       # the first purchase, then partial changes
    # between reviews the weights drift with prices and no cost is charged
    m1, hl1, w1 = log[1]
    later0 = months[0][4]
    hl0, w0 = by_month[months[0][0]]
    grown = {h: x * (1 + later0[h]) for h, x in zip(hl0, w0)}
    tot = sum(grown.values())
    assert all(abs(x - grown[h] / tot) < 1e-12 for h, x in zip(hl1, w1))


def test_the_rule_is_judged_as_written():
    cur = {"tracking_error": 8.0, "cagr": 9.6, "max_drawdown": -58.0, "relative_drawdown": {"depth": -40.0}}
    mat = {"tracking_error": 5.0, "cagr": 9.3, "max_drawdown": -55.0, "relative_drawdown": {"depth": -20.0}}
    mix = {"cagr": 9.4, "relative_drawdown": {"depth": -27.0}}
    rows = S.judge(cur, mat, mix, {"matched": 8.0, "mix": 8.3})
    assert [x["ok"] for x in rows] == [True, True, True, True]
    assert [x["ok"] for x in S.judge(cur, {**mat, "tracking_error": 6.5}, mix, {"matched": 8.0, "mix": 8.3})] == [False, True, True, True]
    assert [x["ok"] for x in S.judge(cur, mat, mix, {"matched": 7.5, "mix": 8.3})][1] is False        # fails at the broker's cost
    assert [x["ok"] for x in S.judge(cur, {**mat, "cagr": 8.8}, mix, {"matched": 8.0, "mix": 8.3})][1] is False
    assert [x["ok"] for x in S.judge(cur, {**mat, "relative_drawdown": {"depth": -27.0}}, mix, {"matched": 8.0, "mix": 8.3})][2] is False
    assert [x["ok"] for x in S.judge(cur, {**mat, "max_drawdown": -60.1}, mix, {"matched": 8.0, "mix": 8.3})][3] is False
    assert [x["ok"] for x in S.judge(cur, {**mat, "max_drawdown": -60.0}, mix, {"matched": 8.0, "mix": 8.3})][3] is True
    assert S.mix_share(5.0, 8.0) == 0.625 and S.mix_share(9.0, 8.0) == 1.0


def test_the_desk_gets_the_result_but_not_the_basket_that_was_not_adopted(monkeypatch):
    from research import signals as sg
    path = {"cagr": 9.6, "tracking_error": 7.7, "max_drawdown": -57.4, "relative_drawdown": {"depth": -40.4},
            "rolling": {"36": {"behind_pct": 34.0}}, "one_way_turnover_per_year": 53.0}
    report = {"ran_at": "2026-12-02 19:08", "trial": 38, "period": "2005-01 .. 2020-10", "passed": False,
              "candidate": {"groups": 5, "per_group": 10, "keep_pct": 0.3}, "index": {"cagr": 9.1, "max_drawdown": -51.7},
              "current": path, "matched": {**path, "tracking_error": 4.6}, "mix": {**path, "one_way_turnover_per_year": None, "share_in_basket": 59.2},
              "at_broker_cost": {"current": 7.9, "matched": 7.87, "mix": 8.47, "matched_turnover": 59.6},
              "rule": [{"name": "a", "ok": True}, {"name": "b", "ok": False}, {"name": "c", "ok": True}, {"name": "d", "ok": True}],
              "returns_apart": {"matched_vs_current": {"per_year": -0.45, "t": -0.33}, "matched_vs_mix": {"per_year": 0.1, "t": 0.11}},
              "risk_model_view": {"current": {"size_exposure": -1.05}, "matched": {"size_exposure": -0.03}},
              "today": {"names": 42, "groups": [{"group": 1, "held": ["AAA", "BBB"]}], "risk": {"tracking_error": 5.7}}}
    monkeypatch.setattr(sg, "load_report", lambda name: report if name == "size_study.json" else None)
    out = sg.size_test()
    assert out["passed"] is False and out["trial"] == 38 and out["ran_at"] == "2026-12-02"
    assert [x["key"] for x in out["rule"]] == ["te", "return", "behind", "drop"] and [x["ok"] for x in out["rule"]] == [True, False, True, True]
    assert out["limits"] == {"te_cut": 25.0, "return_slack": 0.5, "drop_slack": 2.0}
    assert out["mix"]["share_in_basket"] == 59.2 and out["current"]["deepest_behind"] == -40.4 and out["matched"]["tracking_error"] == 4.6
    assert out["today"] == {"names": 42, "tracking_error": 5.7}
    assert "AAA" not in str(out) and "groups" not in out["today"]                 # no list of what it would hold
    # the validation table's figure for the same rule (an earlier data download) rides along, so the card can say why
    # two tables on one page differ; without an audited table there is nothing to explain
    assert "audited" not in out
    val = {"audited_at": "2026-11-24", "dev": {"model (step E)": {"cagr": 9.23}}}
    assert sg.size_test(val)["audited"] == {"cagr": 9.23, "at": "2026-11-24"}
    assert "audited" not in sg.size_test({"dev": {"model (step E)": {"cagr": 9.23}}})
    assert "audited" not in sg.size_test({"audited_at": "2026-11-24", "dev": {}})
    monkeypatch.setattr(sg, "load_report", lambda name: {"trial": 38})            # a damaged report: no block, no crash
    assert sg.size_test() is None
    monkeypatch.setattr(sg, "load_report", lambda name: None)
    assert sg.size_test() is None and sg.costs() is None


def test_the_cost_block_is_the_points_lost_to_a_conversion_fee(monkeypatch):
    from research import signals as sg
    report = {"ran_at": "2026-12-01 01:15", "costs_per_one_way_trade": {"usd": 0.001, "cad": 0.016},
              "trend_split": {"dev": {"usd": [8.2, -20.0], "cad": [6.2, -21.4]},
                              "holdout": {"switched_per_year": 1.36, "usd": [11.5, -15.6], "cad": [9.3, -19.5]}},
              "model_E": {"dev": {"usd": {"cagr": 9.63}, "cad": {"cagr": 7.9}},
                          "holdout": {"usd": {"cagr": 19.2}, "cad": {"cagr": 17.59}}, "one_way_turnover_per_year_pct": 51.4}}
    monkeypatch.setattr(sg, "load_report", lambda name: report if name == "broker_cost.json" else None)
    out = sg.costs()
    assert out["per_trade_pct"] == {"assumed": 0.1, "with_conversion": 1.6} and out["measured_at"] == "2026-12-01"
    assert out["model"] == {"turnover": 51.4, "dev": 1.73, "holdout": 1.61}
    assert out["trend"] == {"switched_per_year": 1.36, "dev": 2.0, "holdout": 2.2}
    monkeypatch.setattr(sg, "load_report", lambda name: {"model_E": {}})
    assert sg.costs() is None
