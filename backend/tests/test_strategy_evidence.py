"""Evidence from many stocks (services/strategy_evidence.py): the crossover and same-sector pairs on a made-up market."""
import numpy as np

from services import strategy_evidence as ev


def world(n_days=1700, seed=2):
    """SPY plus 12 stocks in 3 sectors. In sector A stocks come in tied pairs (one random walk plus a reverting gap).
    Sector B's three share a common factor but each wanders off on its own (they move together, the gap never
    closes). Sector C's are unrelated walks: no peers at all. One stock has a long gap and must be left out."""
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
    factor = rng.standard_normal(n_days) * 0.012
    for sec in ("B", "C"):
        for k in range(3):
            moves = rng.standard_normal(n_days) * 0.015 if sec == "C" else factor + rng.standard_normal(n_days) * 0.012
            cols.append(30 * np.exp(np.cumsum(moves)))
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


def test_crossover_reads_the_quoted_prices_when_it_has_them():
    w, _ = world()
    cash = [0.0001] * len(w["dates"])
    same = ev.build_ma(w["dates"], w["symbols"], w["closes"], cash)
    again = ev.build_ma(w["dates"], w["symbols"], w["closes"], cash, prices=w["closes"])
    assert again["stocks"] == same["stocks"]                               # read from the same series: nothing changes
    rising = np.cumprod(np.full(w["closes"].shape, 1.0004), axis=0)        # a quoted price that never crosses down
    held = ev.build_ma(w["dates"], w["symbols"], w["closes"], cash, prices=rising)
    for sym, rows in held["stocks"].items():
        for rule, hold, dd_rule, dd_hold in rows["5y"]:
            assert abs(rule - hold) < 0.5 and abs(dd_rule - dd_hold) < 0.5, sym   # always invested = buying and holding


def test_pairs_are_chosen_on_the_first_half_only_and_traded_half_year_by_half_year():
    w, sectors = world()
    n = len(w["dates"])
    p = ev.build_pairs(w["dates"], w["symbols"], w["closes"], sectors, [0.0001] * n)
    tied = {("A0X", "A0Y"), ("A1X", "A1Y"), ("A2X", "A2Y")}
    assert p["stocks"] == 11 and p["split"] == w["dates"][850] and p["periods"] == 7
    assert p["skipped"] == {"same_company": 0, "no_partner": 2}       # C0 and C1 have no peer; C2 has a hole in its prices
    top = {(r["a"], r["b"]): r for r in p["top"]}
    assert set(top) >= tied and 5 <= p["pairs"] == len(top) <= 6      # the tied pairs find each other; B's pair up too
    assert all(r["periods"] == 7 and 0 <= r["passed"] <= 7 for r in top.values())
    assert p["tests"] == p["pairs"] * 7 == p["cells"]["passed"]["n"] + p["cells"]["failed"]["n"]
    assert p["tests_passed"] == p["cells"]["passed"]["n"] == sum(row["passed"] for row in p["by_period"]) >= 3
    assert p["expected_by_luck"] == round(0.05 * p["tests"]) and 0 < p["pass_rate"] < 100
    assert sum(top[k]["passed"] for k in tied) > sum(r["passed"] for k, r in top.items() if k not in tied)   # the test finds the tied ones
    assert p["pass_again"]["n"] > 0 and 0 <= p["pass_again"]["share"] <= 100
    assert [row["from"][5:7] for row in p["by_period"]] == ["07", "01"] * 3 + ["07"]    # calendar half-years after the split
    for row in p["by_period"]:                                        # about 130 days of cash at 0.01% a day
        assert row["from"] >= w["dates"][850] and (1.25 < row["cash"] < 1.36 or row is p["by_period"][-1])
    grown = np.prod([1 + row["strict"] / 100 for row in p["by_period"]]) - 1
    assert abs(grown * 100 - p["portfolio"]["strict"]) < 0.11 and p["portfolio"]["cash"] > 8
    c = p["cells"]["passed"]
    assert c["traded"] > 50 and c["mean_traded"] > 0 and 0 <= c["positive"] <= 100       # truly tied pairs pay on new data
    assert p["pair"]["strict"]["profitable"] == 100.0 and p["portfolio"]["strict"] > p["portfolio"]["cash"]
    assert p["pair"]["every"]["n"] == p["pairs"] and p["pair"]["strict"]["n"] + p["pair"]["never_passed"] == p["pairs"]
    assert p["settings"]["learn_days"] == 252 and p["settings"]["trade_days"] == 126
    # changing only the SECOND half of a stock must not change which partner it gets
    cols = {s: w["closes"][:, j] for j, s in enumerate(w["symbols"]) if s in sectors and s != "C2"}
    before, _, _ = ev.choose_pairs(cols, sectors, 850)
    later = dict(cols)
    later["B1"] = np.concatenate([cols["B1"][:850], cols["B1"][850:][::-1]])
    assert ev.choose_pairs(later, sectors, 850)[0] == before and set(before) >= tied


def test_two_share_classes_are_not_a_pair_and_a_stock_without_a_peer_gets_none():
    rng = np.random.default_rng(4)
    n = 600
    base = rng.standard_normal(n) * 0.012
    walk = lambda r: 40 * np.exp(np.cumsum(r))                                              # noqa: E731
    cols = {
        "GOOG": walk(base + rng.standard_normal(n) * 0.006), "GOOGL": None,
        "PEER": walk(base + rng.standard_normal(n) * 0.006),
        "TWINA": walk(base * 0.5 + rng.standard_normal(n) * 0.009), "TWINB": None,
        "ALONE": walk(rng.standard_normal(n) * 0.02),
    }
    cols["GOOGL"] = cols["GOOG"] * np.exp(np.cumsum(rng.standard_normal(n) * 0.004))          # listed as one company: about 0.9
    cols["TWINB"] = cols["TWINA"] * (1 + rng.standard_normal(n) * 0.0005)                     # not listed, but moves as one
    sectors = {s: "X" for s in cols}
    chosen, lonely, same = ev.choose_pairs(cols, sectors, n)
    assert ("GOOG", "GOOGL") not in chosen and ("TWINA", "TWINB") not in chosen
    assert ("GOOG", "PEER") in chosen and ("GOOGL", "PEER") in chosen
    assert same == 4 and lonely == 1 and not any("ALONE" in k for k in chosen)
    assert all(ev.MIN_CORR <= c <= ev.SAME_CORR for _, c in chosen.values())


def test_file_round_trip_and_one_stocks_view(tmp_path, monkeypatch):
    w, sectors = world()
    monkeypatch.setattr(ev, "PATH", str(tmp_path / "evidence.json"))
    monkeypatch.setattr(ev, "_mem", {"mtime": 0.0, "data": None})
    monkeypatch.setattr(ev.rates, "tbill_by_month", lambda: {"2020-01": 2.0})          # no network in tests
    assert ev.load() is None and ev.stock_view("A0X") == {"ready": False}
    import json
    data = ev.build(w, sectors)
    (tmp_path / "evidence.json").write_text(json.dumps(data))
    assert data["universe"] == {"priced": 12, "today": 11, "past_members": 1, "first_date": w["dates"][0], "sample": None}
    members = {"A0X": [["2015-01-01", None]], "A0Y": [["2015-01-01", "2021-06-30"], ["2023-01-03", None]],
               "B0": [["2015-01-01", "2022-03-31"]], "C2": [["2015-01-01", None]], "GONE": [["2015-01-01", "2019-01-01"]]}
    told = ev.build({**w, "members": members}, sectors)["universe"]["sample"]          # with the index's membership file
    assert told == {"members": 2, "past": 1, "others": 8} and sum(told.values()) == 11  # C2 has no prices: not in the sample
    assert ev.made_of(["A0X", "ZZ"], {}) is None and ev.made_of([], members) == {"members": 0, "past": 0, "others": 0}
    assert data["cash_rate"] == 2.0 and data["version"] == ev.VERSION and data["pairs"]["by_period"][0]["cash"] > 0.9
    v = ev.stock_view("a0x")
    assert v["ready"] and len(v["stock"]["5y"]) == 4 and 0 <= v["stock"]["5y"][0]["percentile"] <= 100
    assert ev.stock_view("NOPE")["stock"] is None and ev.stock_view("NOPE")["windows"]["5y"]["summary"]
    c = ev.classic_view("a0x")                                                         # the report card, and this stock's lines
    ids = [rid for rid, _, _ in ev.CLASSIC]
    assert c["ready"] and [r["id"] for r in c["rules"]] == ids and set(c["windows"]) == {"5y", "all"} and c["years"]
    for name in ("5y", "all"):
        mine = c["stock"][name]
        assert list(mine["rows"]) == ids and mine["hold"] == v["stock"][name][0]["hold"]
        assert all(0 <= line["percentile"] <= 100 and line["dd_rule"] >= 0 for line in mine["rows"].values())
        assert mine["rows"]["ma_5_20"]["percentile"] == v["stock"][name][0]["percentile"]   # ranked as the crossover table ranks it
    assert ev.classic_view("NOPE")["stock"] is None and ev.classic_view("NOPE")["windows"]["5y"]["rows"]["rsi"]["n"] == 11
    (tmp_path / "evidence.json").write_text(json.dumps({**data, "version": ev.VERSION - 1}))   # an older layout is not served
    import os
    os.utime(tmp_path / "evidence.json", (1, 1))
    assert ev.load() is None and ev.stock_view("A0X") == {"ready": False} and ev.classic_view("A0X") == {"ready": False}


def _stopped(w: dict, syms: list, days: int = 8) -> dict:
    """The same market with these stocks' prices ending `days` sessions early: a price cache nobody refreshed."""
    closes = w["closes"].copy()
    for sym in syms:
        closes[-days:, w["symbols"].index(sym)] = np.nan
    return {**w, "closes": closes}


def test_count_of_stocks_matches_the_build_and_reads_older_files(tmp_path, monkeypatch):
    w, _ = world()
    ma = ev.build_ma(w["dates"], w["symbols"], w["closes"], [0.0001] * len(w["dates"]))
    assert ev.counted(w) == ma["windows"]["5y"]["summary"]["50/200"]["n"] == 11
    assert ev.counted(_stopped(w, ["A0X", "B1"])) == 9                    # prices that stop early: left out
    assert ev.counted(_stopped(w, ["A0X"], days=ev.MAX_GAPS)) == 11       # a few missing days are filled
    assert ev.counted({**w, "prices": _stopped(w, ["C0"])["closes"]}) == 10   # the quoted closes must be there too
    import json
    monkeypatch.setattr(ev, "PATH", str(tmp_path / "evidence.json"))
    assert ev.counted_before() == 0                                       # no file yet
    (tmp_path / "evidence.json").write_text(json.dumps({"version": ev.VERSION - 1, "ma": ma}))
    assert ev.counted_before() == 11                                      # an older layout still says how many it counted
    (tmp_path / "evidence.json").write_text("{not json")
    assert ev.counted_before() == 0


def test_a_build_that_would_count_fewer_stocks_is_not_written(tmp_path, monkeypatch):
    import json
    import pytest
    from routers import factors
    w, sectors = world()
    path = tmp_path / "evidence.json"
    monkeypatch.setattr(ev, "PATH", str(path))
    monkeypatch.setattr(ev, "_mem", {"mtime": 0.0, "data": None})
    monkeypatch.setattr(ev, "_sectors", lambda: sectors)
    monkeypatch.setattr(ev.rates, "tbill_by_month", lambda: {"2020-01": 2.0})
    monkeypatch.setattr(factors, "_world", lambda: w)
    assert ev.refresh() is True                                           # no file: built
    first = path.read_text()
    assert json.loads(first)["ma"]["windows"]["5y"]["summary"]["5/20"]["n"] == 11

    monkeypatch.setattr(factors, "_world", lambda: _stopped(w, ["A0X", "A1Y", "B1"]))
    with pytest.raises(ev.FewerStocks) as err:                            # 8 of 11: the price cache is behind
        ev.refresh(force=True)
    assert (err.value.now, err.value.before) == (8, 11) and "8 stocks" in str(err.value)
    assert path.read_text() == first                                      # the good file stays
    assert ev.refresh() is True and path.read_text() == first             # and a young file is not rebuilt at all

    monkeypatch.setattr(ev, "MAX_DROP", 0.10)
    monkeypatch.setattr(factors, "_world", lambda: _stopped(w, ["B1"]))   # one company gone for good: within the margin
    assert ev.refresh(force=True) is True
    assert json.loads(path.read_text())["ma"]["windows"]["5y"]["summary"]["5/20"]["n"] == 10

    monkeypatch.setattr(factors, "_world", lambda: _stopped(w, ["A0X", "A1Y", "B1", "C0"]))
    with pytest.raises(ev.FewerStocks):
        ev.refresh(force=True)
    assert ev.refresh(force=True, fewer_ok=True) is True                  # said to be right: written
    assert json.loads(path.read_text())["ma"]["windows"]["5y"]["summary"]["5/20"]["n"] == 7
    monkeypatch.setattr(factors, "_world", lambda: None)
    assert ev.refresh(force=True) is False                                # prices not warm yet



def test_a_built_rule_on_every_stock_matches_the_crossover_and_counts_stocks_that_never_traded():
    from services import rules
    w, _ = world()
    cash = [0.0001] * len(w["dates"])
    ma = ev.build_ma(w["dates"], w["symbols"], w["closes"], cash)
    for k, (fast, slow) in enumerate(ev.be.MA_PRESETS):                    # the crossover written as a rule: same figures
        got = ev.rule_on_stocks(w, rules.ma_rule(fast, slow), cash)
        five = ma["windows"]["5y"]
        assert (got["from"], got["to"], got["bars"]) == (five["from"], five["to"], five["bars"])
        assert got["summary"]["n"] == 11 and "C2" not in got["stocks"] and "SPY" not in got["stocks"]
        for key, val in five["summary"][f"{fast}/{slow}"].items():
            assert got["summary"][key] == val, (fast, slow, key)
        for sym, row in got["stocks"].items():
            assert row[:4] == ma["stocks"][sym]["5y"][k] and len(row) == 5, (sym, fast, slow)
    never = rules.validate({"buy": {"when": [{"k": "change", "n": 1, "pct": 90, "dir": "up"}]},
                            "sell": {"when": [{"k": "held_days", "n": 5}]}})
    got = ev.rule_on_stocks(w, never, cash)
    assert got["summary"]["never_bought"] == 11 and got["summary"]["median_buys"] == 0
    assert got["summary"]["median_time_in_market"] == 0 and got["summary"]["median_rule"] > 0      # cash earned interest
    assert len({row[0] for row in got["stocks"].values()}) == 1            # never in the market: every stock, the same cash
    assert got["summary"]["time"] == 0 and got["summary"]["beat_steady"] == 0 and got["summary"]["median_diff_steady"] == 0   # and so is the steady share
    assert all(row[4] == row[0] for row in got["stocks"].values()) and got["summary"]["dd_shallower_steady"] == 0
    losers = sum(1 for row in got["stocks"].values() if row[1] < row[0])   # it "beats" holding only where holding lost to cash
    assert got["summary"]["beat"] == round(100 * losers / 11, 1)
    slow_rule = rules.validate({"buy": {"when": [{"k": "breakout", "n": 250, "dir": "high"}]},
                                "sell": {"when": [{"k": "trail_stop", "pct": 10}]}})
    got = ev.rule_on_stocks(w, slow_rule, cash)
    assert got["bars"] == 1260 and got["summary"]["n"] == 11               # a longer run-in, the same five years tested
    short = {**w, "dates": w["dates"][:300], "closes": w["closes"][:300]}
    assert ev.rule_on_stocks(short, never, cash[:300]) is None


def test_report_card_lists_the_page_strategies_with_their_usual_numbers():
    from services import rules
    by = {rid: rule for rid, _, rule in ev.CLASSIC}
    assert list(by) == ["ma_5_20", "ma_10_50", "ma_20_60", "ma_50_200", "above_200", "macd", "breakout", "rsi", "boll"]
    for fast, slow in ev.be.MA_PRESETS:                                    # the page's own strategies, as the page runs them
        assert by[f"ma_{fast}_{slow}"] == rules.ma_rule(fast, slow)
    assert (by["rsi"], by["macd"], by["boll"]) == (rules.PRESETS["rsi"], rules.PRESETS["macd"], rules.PRESETS["boll"])
    assert by["above_200"]["buy"]["when"] == [{"k": "ma_side", "fast": 1, "slow": 200, "dir": "above"}]
    assert by["breakout"]["buy"]["when"] == [{"k": "breakout", "n": 20, "dir": "high"}]
    assert by["breakout"]["sell"]["when"] == [{"k": "breakout", "n": 10, "dir": "low"}]
    assert {family for _, family, _ in ev.CLASSIC} == {"trend", "reversal"}
    assert all(rules.validate(rule) == rule for rule in by.values())
    assert max(rules.warm_days(rule) for rule in by.values()) == ev.WARM   # so: the stocks and windows of the crossover table


def test_report_card_agrees_with_the_crossover_table_and_with_a_rule_run_alone():
    w, _ = world()
    cash = [0.0001] * len(w["dates"])
    ma = ev.build_ma(w["dates"], w["symbols"], w["closes"], cash)
    card = ev.build_classic(w["dates"], w["symbols"], w["closes"], cash)
    assert [(r["id"], r["family"], r["rule"]) for r in card["rules"]] == list(ev.CLASSIC)
    assert set(card["stocks"]) == set(ma["stocks"]) and "SPY" not in card["stocks"] and "C2" not in card["stocks"]
    for name in ("5y", "all"):
        win, old = card["windows"][name], ma["windows"][name]
        assert (win["from"], win["to"], win["bars"], win["n"]) == (old["from"], old["to"], old["bars"], 11)
        assert abs(win["cash"] - ((1.0001 ** (win["bars"] - 1) - 1) * 100)) < 0.06
        for k, (fast, slow) in enumerate(ev.be.MA_PRESETS):               # two engines, one answer
            row, was = win["rows"][f"ma_{fast}_{slow}"], old["summary"][f"{fast}/{slow}"]
            for mine, theirs in (("n", "n"), ("beat", "beat"), ("median_diff", "median_diff"), ("dd_shallower", "dd_shallower")):
                assert row[mine] == was[theirs], (name, fast, slow, mine)
            assert [row["median"][0], row["median"][2]] == [was["median_rule"], was["median_hold"]]
            assert [row["avg"][0], row["avg"][2]] == [was["avg_rule"], was["avg_hold"]]
            assert [row["median_dd"][0], row["median_dd"][2]] == [was["median_dd_rule"], was["median_dd_hold"]]
            for sym, cell in card["stocks"].items():
                rule, dd_rule, _, _ = cell[name]["rows"][k]
                assert [rule, cell[name]["hold"][0], dd_rule, cell[name]["hold"][1]] == ma["stocks"][sym][name][k], (sym, name, fast, slow)
    five = card["windows"]["5y"]
    for k, (rid, _, rule) in enumerate(ev.CLASSIC):                       # and the route a reader's own rule takes
        alone = ev.rule_on_stocks(w, rule, cash)
        row = five["rows"][rid]
        assert (alone["from"], alone["to"], alone["bars"]) == (five["from"], five["to"], five["bars"])
        for key in ("n", "beat", "median_diff", "dd_shallower", "never_bought", "median_buys"):
            assert alone["summary"][key] == row[key], (rid, key)
        for key, mine in (("time", "time"), ("beat_steady", "beat_steady"), ("median_diff_steady", "median_diff_steady"), ("dd_shallower_steady", "dd_shallower_steady")):
            assert alone["summary"][key] == row[mine], (rid, key)
        assert [alone["summary"]["median_steady"], alone["summary"]["avg_steady"], alone["summary"]["median_dd_steady"]] == [row["median"][1], row["avg"][1], row["median_dd"][1]]
        for sym, (rule_ret, hold_ret, dd_rule, dd_hold, steady_ret) in alone["stocks"].items():
            cell = card["stocks"][sym]["5y"]
            assert [rule_ret, hold_ret, dd_rule, dd_hold, steady_ret] == [cell["rows"][k][0], cell["hold"][0], cell["rows"][k][1], cell["hold"][1], cell["rows"][k][2]], (rid, sym)
        assert 0 < row["time"] < 100 and 0 <= row["beat_steady"] <= 100 and 0 <= row["dd_shallower_steady"] <= 100
        assert len(row["median"]) == len(row["avg"]) == len(row["median_dd"]) == 3 and row["median_dd"][1] > 0


def test_the_same_share_held_all_along_is_what_going_in_and_out_at_random_averages_to():
    from services import rules
    rng = np.random.default_rng(7)
    n, fee = 260, (0.001, 0.001)
    w = 40 * np.exp(np.cumsum(rng.standard_normal((n, 3)) * 0.02, axis=0))
    idle = np.full(n - 1, 0.0002)
    assert np.allclose(ev._steady(w, 1.0, idle, fee), w / w[0] / (1 + fee[0]))             # all of it in the stock: buying and holding
    assert np.allclose(ev._steady(w, 0.0, idle, fee)[-1], np.prod(1 + idle))               # none of it: cash
    free, paid = ev._steady(w, 0.5, idle, (0, 0)), ev._steady(w, 0.5, idle, fee)
    assert free[0].tolist() == [1, 1, 1] and np.allclose(paid[0], 0.5 + 0.5 / 1.001)
    assert (paid[-1] < free[-1]).all() and (paid[-1] > free[-1] * 0.995).all()             # bringing it back to half costs little
    # a coin that says "in" on half of the days, tossed again every day, 20,000 times over: before fees its average is the mix
    trials = 20000
    for j in range(3):
        col = np.repeat(w[:, j:j + 1], trials, axis=1)
        coin = rng.random((n, trials)) < 0.5
        m = rules.fast_many(col, coin, 0, (0, 0), [0.0] + idle.tolist())
        assert abs((1 + m["total_return"].mean() / 100) / free[-1, j] - 1) < 0.01, j
    always = rules.fast_many(w, np.ones((n, 3), dtype=bool), 0, fee, [0.0] + idle.tolist(), paths=True)
    assert np.allclose(always["equity"], always["hold_equity"]) and np.allclose(always["hold_equity"], ev._steady(w, 1.0, idle, fee))


def test_report_card_year_by_year(monkeypatch):
    days = ["2020-12-31", "2021-01-04", "2021-01-05", "2021-01-06", "2022-01-03"]
    monkeypatch.setattr(ev, "MIN_YEAR_DAYS", 2)
    assert ev._year_spans(days) == [("2021", 1, 3)]                         # a year the window only touches is left out
    assert ev._year_spans(days[1:]) == [("2021", 0, 2)]
    monkeypatch.undo()

    w, _ = world()
    n = len(w["dates"])
    cash = [0.0001] * n
    start = ev.WARM
    days = w["dates"][start:]
    up = np.cumprod(np.full(w["closes"].shape, 1.0004), axis=0)            # quoted closes that never stop rising: always invested
    card = ev.build_classic(w["dates"], w["symbols"], w["closes"], cash, prices=up)
    years = card["years"]
    assert [y["year"] for y in years] == ["2021", "2022", "2023", "2024", "2025", "2026"]      # 2020 has under 120 days of the window
    assert [y["partial"] for y in years] == [False] * 5 + [True] and all(set(y["gap"]) == {rid for rid, _, _ in ev.CLASSIC} for y in years)
    usable = [j for j, sym in enumerate(w["symbols"]) if sym in card["stocks"] and sym != "B0"]   # B0 has a filled day
    for y in years:
        i, j = days.index(y["from"]), days.index(y["to"])
        assert y["days"] == j - i + 1 and days[i][:4] == days[j][:4] == y["year"] and (j + 1 == len(days) or days[j + 1][:4] != y["year"])
        seg = w["closes"][start:]
        held = seg[j, usable] / seg[i - 1, usable] - 1                     # from the close before the year's first session
        b0 = w["symbols"].index("B0")
        col = seg[:, b0].copy()
        col[np.isnan(col)] = col[np.where(np.isnan(col))[0] - 1]
        every = np.append(held, col[j] / col[i - 1] - 1)
        assert abs(y["hold"] - every.mean() * 100) < 0.06, y["year"]
        for rid in ("ma_5_20", "ma_50_200", "above_200"):                   # always in: no gap to holding in any year
            assert y["gap"][rid] == 0, (y["year"], rid)
    down = np.cumprod(np.full(w["closes"].shape, 0.9996), axis=0)          # never above an average: cash all the way
    idle_card = ev.build_classic(w["dates"], w["symbols"], w["closes"], cash, prices=down)
    for y, was in zip(idle_card["years"], years):
        assert y["hold"] == was["hold"]
        cash_made = (1.0001 ** y["days"] - 1) * 100
        assert abs(y["gap"]["ma_20_60"] - (cash_made - y["hold"])) < 0.11, y["year"]
    row = idle_card["windows"]["all"]["rows"]["ma_20_60"]
    assert row["time"] == 0 and row["never_bought"] == 11 and row["beat_steady"] == 0 and row["median_diff_steady"] == 0   # the mix with nothing in stocks is cash too
    row = card["windows"]["all"]["rows"]["ma_20_60"]
    assert row["time"] == 100 and row["beat"] == 0 and row["median_diff"] == 0 and row["beat_steady"] == 0

