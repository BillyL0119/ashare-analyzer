"""Evidence from many stocks (services/strategy_evidence.py): the crossover and same-sector pairs on a made-up market."""
import numpy as np

from services import strategy_evidence as ev


def world(n_days=1700, seed=2):
    """SPY plus 12 stocks in 3 sectors. In sector A stocks come in tied pairs (one random walk plus a reverting gap);
    the others are unrelated walks. One stock has a long gap and must be left out."""
    rng = np.random.default_rng(seed)
    dates, d = [], np.datetime64("2020-01-01")
    while len(dates) < n_days:
        if np.is_busday(d):
            dates.append(str(d))
        d += 1
    cols, syms, sectors = [np.exp(np.cumsum(rng.standard_normal(n_days) * 0.01))], ["SPY"], {}
    for k in range(3):                                             # sector A: three tied pairs
        common = np.cumsum(rng.standard_normal(n_days) * 0.012)
        for tag in ("X", "Y"):
            gap = np.zeros(n_days)
            for t in range(1, n_days):
                gap[t] = 0.93 * gap[t - 1] + rng.standard_normal() * 0.008
            cols.append(50 * np.exp(common + gap))
            syms.append(f"A{k}{tag}")
            sectors[f"A{k}{tag}"] = "A"
    for sec in ("B", "C"):
        for k in range(3):
            cols.append(30 * np.exp(np.cumsum(rng.standard_normal(n_days) * 0.015)))
            syms.append(f"{sec}{k}")
            sectors[f"{sec}{k}"] = sec
    closes = np.column_stack(cols)
    closes[200:400, syms.index("C2")] = np.nan                     # a long hole: unusable
    closes[900, syms.index("B0")] = np.nan                         # one missing day: filled
    return {"dates": dates, "symbols": syms, "closes": closes, "today": set(syms) - {"C1", "SPY"}}, sectors


def test_crossover_on_every_stock():
    w, _ = world()
    ma = ev.build_ma(w["dates"], w["symbols"], w["closes"], [0.0001] * len(w["dates"]))
    assert ma["presets"] == ["5/20", "10/50", "20/60", "50/200"] and set(ma["windows"]) == {"5y", "all"}
    assert "SPY" not in ma["stocks"] and "C2" not in ma["stocks"] and "B0" in ma["stocks"]
    five = ma["windows"]["5y"]
    assert five["bars"] == 1260 and five["summary"]["50/200"]["n"] == 11
    s = five["summary"]["5/20"]
    assert 0 <= s["beat"] <= 100 and 0 <= s["dd_shallower"] <= 100 and s["median_dd_rule"] > 0
    assert ma["windows"]["all"]["bars"] == 1700 - ev.WARM
    rule, hold, dd_rule, dd_hold = ma["stocks"]["A0X"]["5y"][3]
    assert all(isinstance(v, float) for v in (rule, hold, dd_rule, dd_hold))


def test_pairs_are_chosen_on_the_first_half_only_and_summarised():
    w, sectors = world()
    p = ev.build_pairs(w["dates"], w["symbols"], w["closes"], sectors)
    assert p["stocks"] == 11 and p["split"] == w["dates"][850]
    tied = {("A0X", "A0Y"), ("A1X", "A1Y"), ("A2X", "A2Y")}
    assert {(r["a"], r["b"]) for r in p["strongest"]} >= tied          # the tied pairs find each other and pass
    assert p["learn_pass"] >= 3 and p["still_pass"] >= 2 and p["pairs"] >= 6
    assert p["rule"]["passed"]["n"] >= 3 and p["rule"]["passed"]["profitable"] == 100.0     # truly tied pairs pay on new data
    assert p["rule"]["passed"]["avg_trades"] > p["rule"]["failed"]["avg_trades"]          # and keep giving signals
    assert p["rule"]["all"]["n"] == p["pairs"]
    assert p["expected_by_luck"] == round(0.05 * p["pairs"])
    # changing only the SECOND half of a stock must not change which partner it gets
    later = w["closes"].copy()
    j = w["symbols"].index("B1")
    later[850:, j] = later[850:, j][::-1]
    q = ev.build_pairs(w["dates"], w["symbols"], later, sectors)
    assert {(r["a"], r["b"]) for r in _all_pairs(p)} == {(r["a"], r["b"]) for r in _all_pairs(q)}


def _all_pairs(p):
    return p["strongest"]


def test_file_round_trip_and_one_stocks_view(tmp_path, monkeypatch):
    w, sectors = world()
    monkeypatch.setattr(ev, "PATH", str(tmp_path / "evidence.json"))
    monkeypatch.setattr(ev, "_mem", {"mtime": 0.0, "data": None})
    monkeypatch.setattr(ev.rates, "tbill_by_month", lambda: {"2020-01": 2.0})          # no network in tests
    assert ev.load() is None and ev.stock_view("A0X") == {"ready": False}
    import json
    data = ev.build(w, sectors)
    (tmp_path / "evidence.json").write_text(json.dumps(data))
    assert data["universe"] == {"priced": 12, "today": 11, "past_members": 1, "first_date": w["dates"][0]}
    assert data["cash_rate"] == 2.0
    v = ev.stock_view("a0x")
    assert v["ready"] and len(v["stock"]["5y"]) == 4 and 0 <= v["stock"]["5y"][0]["percentile"] <= 100
    assert ev.stock_view("NOPE")["stock"] is None and ev.stock_view("NOPE")["windows"]["5y"]["summary"]
