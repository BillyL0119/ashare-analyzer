"""The desk's strategy board (services/strategy_board.py): the money of a pattern of days, the luck boards (the same
days in another order, the rules run again), the board of a market with nothing to find and of one that trends,
the coin window, the file and the page of entries the route serves. No network."""
import json
from datetime import date, timedelta

import numpy as np
import pytest

from services import rules
from services import strategy_board as B
from services import strategy_evidence as ev

FEE = (0.001, 0.002)                       # not the same each way, so a buy taken for a sell would show


def walks(T=900, S=7, seed=5, drift=0.0004, shared=0.0):
    rng = np.random.default_rng(seed)
    common = rng.normal(0, shared, (T, 1)) if shared else 0
    return 100 * np.exp(np.cumsum(common + rng.normal(drift, 0.02, (T, S)), axis=0))


def days_from(n, start="2019-01-01"):
    d0 = date.fromisoformat(start)
    return [(d0 + timedelta(days=i)).isoformat() for i in range(n)]


def test_the_money_of_a_pattern_of_days_is_the_engines():
    """growth() is what fast_many makes of the same days, to the last digit: both halves, the fees on the right
    days, interest on idle cash."""
    C, start = walks(), B._start()
    cash = list(np.random.default_rng(1).uniform(0.00005, 0.0002, len(C)))
    for rule in (ev.CLASSIC[0][2], ev.CLASSIC[-2][2]):                 # a crossover and RSI
        _, held = rules.positions(C, rule, start)
        inp, w = held[start:], C[start:]
        n = len(inp)
        mid = (n - 1) // 2
        lc = np.log1p(np.asarray(cash[start + 1: start + n]))
        L1, L2 = B.growth(inp, np.log(w[1:] / w[:-1]) - lc[:, None], lc, FEE, mid)
        eq = rules.fast_many(C, held, start, FEE, cash, paths=True)["equity"]
        assert inp.any() and not inp.all() and L1.shape == L2.shape == (C.shape[1],)
        assert np.allclose(np.log(eq[mid]), L1, atol=1e-10) and np.allclose(np.log(eq[-1] / eq[mid]), L2, atol=1e-10)


def test_another_order_keeps_every_day_and_keeps_it_in_its_half():
    got = list(B.orders(11, 5, 4, seed=1))
    assert len(got) == 4 and any((a != b).any() for a, b in zip(got, got[1:]))
    for order in got:
        assert sorted(order[:5]) == [0, 1, 2, 3, 4] and sorted(order[5:]) == [5, 6, 7, 8, 9, 10]
    assert all((a == b).all() for a, b in zip(got, B.orders(11, 5, 4, seed=1)))            # the seed decides them
    assert any((a != b).any() for a, b in zip(got, B.orders(11, 5, 4, seed=2)))


def test_standing_is_measured_against_the_other_rows_and_a_tie_counts_for_half():
    table = np.array([[3.0, 1.0, 5.0], [1.0, 1.0, 4.0], [2.0, 1.0, 5.0]])
    assert B._standing(table).tolist() == [[100.0, 50.0, 75.0], [0.0, 50.0, 0.0], [50.0, 50.0, 75.0]]
    assert B._standing(np.array([[1.0, 2.0]])).tolist() == [[0.0, 0.0]]                    # nothing to stand against


def test_trades_are_counted_when_sold_and_won_when_sold_for_more_than_was_paid():
    w = np.array([[10.0], [11.0], [12.0], [9.0], [9.0], [8.0], [8.5]])
    inp = np.array([[True], [True], [False], [True], [True], [False], [True]])         # in at 10, out at 12; in at 9, out at 8; in again
    eq = rules.fast_many(w, inp, 0, FEE, None, paths=True)["equity"]
    closed, won = B.trades_of(eq, inp, FEE)
    assert closed.tolist() == [2] and won.tolist() == [1]              # the third trade is still open: not counted
    flat = np.array([[10.0], [10.0], [10.0]])
    eq = rules.fast_many(flat, np.array([[True], [False], [False]]), 0, FEE, None, paths=True)["equity"]
    assert B.trades_of(eq, np.array([[True], [False], [False]]), FEE)[1].tolist() == [0]    # sold at the price paid: the fees make it a loss


def test_ranks_and_rank_correlation():
    assert B._ranks([10, 30, 20, 30]).tolist() == [0, 2.5, 1, 2.5]
    assert B.spearman([1, 2, 3, 4], [10, 20, 30, 45]) == pytest.approx(1.0) and B.spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    assert B.spearman([1, 2, 3], [5, 5, 5]) is None and B.spearman([1, 2], [2, 1]) is None
    assert B._where(5, {"lo": 1, "hi": 4}) == "above" and B._where(0, {"lo": 1, "hi": 4}) == "below"
    assert B._where(4, {"lo": 1, "hi": 4}) == "within" and B._where(None, {"lo": 1, "hi": 4}) == "unknown"
    assert B._spread([1, None, float("nan")]) == {"median": 1.0, "lo": 1.0, "hi": 1.0} and B._spread([])["median"] is None


@pytest.fixture(scope="module")
def board():
    """A market with nothing to find: random walks that share a market factor, so rules trade together."""
    T, S, start = 1300, 40, B._start()
    C = walks(T, S, seed=11, drift=0.0002, shared=0.008)
    seen = []
    out = B.run(days_from(T), C, C, [f"S{j:02d}" for j in range(S)], [0.0001] * T, B.FEES["us"], start, boards=40,
                progress=lambda done, of: seen.append((done, of)))
    return out, C, start, seen


def test_the_board_of_a_market_with_nothing_to_find(board):
    out, C, start, seen = board
    n = len(C) - start
    assert out["instruments"] == 40 and out["entries"] == 40 * len(ev.CLASSIC) == len(out["rows"])
    assert out["days"] == n and out["boards"] == 40 and out["run_in"] == start and seen == [(20, 40), (40, 40)]
    assert out["from"] == days_from(len(C))[start] and out["to"] == out["as_of"] == days_from(len(C))[-1]
    assert out["fee_pct"] == [0.1, 0.1] and out["cash"] > 0 and [r["id"] for r in out["rules"]] == [rid for rid, _, _ in ev.CLASSIC]
    c = {name: i for i, name in enumerate(out["columns"])}
    rows = out["rows"]
    assert [r[c["rank"]] for r in rows] == list(range(1, len(rows) + 1))
    assert [r[c["cagr"]] for r in rows] == sorted((r[c["cagr"]] for r in rows), reverse=True)        # ranked by what the rule made a year
    for r in rows:
        assert 0 <= r[c["time"]] <= 100 and r[c["closed"]] <= r[c["buys"]] and r[c["won"]] <= r[c["closed"]]
        assert r[c["pct"]] is None or 0 <= r[c["pct"]] <= 100
    # the first entry, checked against the engine itself
    top = rows[0]
    j, (_, _, rule) = int(top[c["code"]][1:]), ev.CLASSIC[top[c["rule"]]]
    _, held = rules.positions(C[:, [j]], rule, start)
    m = rules.fast_many(C[:, [j]], held, start, B.FEES["us"], [0.0001] * len(C))
    years = B._years(out["from"], out["to"])
    assert top[c["ret"]] == pytest.approx(float(m["total_return"][0]), abs=0.06)
    assert top[c["cagr"]] == pytest.approx(((1 + m["total_return"][0] / 100) ** (1 / years) - 1) * 100, abs=0.06)
    assert top[c["dd"]] == pytest.approx(float(m["max_drawdown"][0]), abs=0.06) and top[c["buys"]] == int(m["buys"][0])
    assert top[c["hold_cagr"]] == pytest.approx(((1 + m["hold_return"][0] / 100) ** (1 / years) - 1) * 100, abs=0.06)
    # nothing to find, and the board says so: its figures sit inside what the luck boards show. Each of the seven is
    # outside one market in ten by construction (tools/strategy_board_size.py counts it), so one of them may be.
    beat, mem, nine = out["beat"], out["memory"], out["of_nine"]
    wheres = [out["top"]["where"], beat["where"], nine["best"]["where"], nine["worst"]["where"],
              mem["timing"]["where"], mem["ret"]["where"], mem["stay"]["where"]]
    assert wheres.count("within") >= 6 and "unknown" not in wheres
    for block in (out["top"], beat, nine["best"], nine["worst"], mem["timing"], mem["ret"], mem["stay"]):
        luck, real = block["luck"], block["real"]
        assert luck["lo"] <= luck["median"] <= luck["hi"]
        assert block["where"] == ("above" if real > luck["hi"] else "below" if real < luck["lo"] else "within")
    assert out["top"]["n"] == B.TOP and beat["defined"] <= out["entries"] and beat["expected"] == round(beat["defined"] * 0.05)
    assert nine["best"]["real"] == max(r["median_pct"] for r in out["by_rule"]) and nine["worst"]["real"] == min(r["median_pct"] for r in out["by_rule"])
    assert sum(r["top100"] for r in out["by_rule"]) == 100 and all(r["n"] <= 40 for r in out["by_rule"])
    assert mem["halves"][0]["to"] == mem["halves"][1]["from"] and mem["stay"]["tenth"] == 36 and mem["stay"]["chance"] == 10.0
    assert [d["group"] for d in mem["deciles"]] == list(range(1, 11)) and sum(d["n"] for d in mem["deciles"]) == out["entries"]
    assert mem["deciles"][0]["first"] > mem["deciles"][-1]["first"]              # the groups are the first half's order
    json.dumps(out)                                                              # the block is plain data


def test_the_same_prices_give_the_same_board():
    C, start = walks(720, 4, seed=8), B._start()
    a = B.run(days_from(720), C, C * 0.9, list("ABCD"), None, B.FEES["crypto"], start, boards=6)
    assert a == B.run(days_from(720), C, C * 0.9, list("ABCD"), None, B.FEES["crypto"], start, boards=6)
    with pytest.raises(ValueError):
        B.run(days_from(600), C[:600], C[:600], list("ABCD"), None, B.FEES["crypto"], start)      # too short a window


def trending(T, S, seed):
    """Prices whose daily moves carry a slow drift that comes and goes: the order of the days matters."""
    rng = np.random.default_rng(seed)
    drift = np.zeros((T, S))
    for t in range(1, T):
        drift[t] = 0.97 * drift[t - 1] + rng.normal(0, 0.0015, S)
    return 100 * np.exp(np.cumsum(drift + rng.normal(0, 0.02, (T, S)), axis=0))


def test_on_a_market_that_trends_the_trend_rules_stand_above_their_luck_boards_and_the_dip_buyers_below():
    """The other side of the same test. The luck boards have the same days and the same buy-and-hold result; only
    the trends are gone from them."""
    T, S, start = 1000, 16, B._start()
    C = trending(T, S, seed=4)
    out = B.run(days_from(T), C, C, [f"S{j}" for j in range(S)], None, (0.001, 0.001), start, boards=40)
    family = {r["id"]: r["family"] for r in out["rules"]}
    nine = out["of_nine"]
    assert nine["best"]["where"] == "above" and family[nine["best"]["id"]] == "trend" and nine["best"]["real"] > 90
    assert nine["worst"]["where"] == "below" and family[nine["worst"]["id"]] == "reversal" and nine["worst"]["real"] < 20
    assert out["beat"]["where"] == "above" and out["beat"]["real"] > 3 * out["beat"]["expected"]


def test_a_rule_that_never_leaves_the_market_has_no_timing_and_one_that_ignores_prices_has_an_ordinary_one():
    T, S, start = 760, 12, 30
    C = walks(T, S, seed=4, drift=0.0)
    always, clock = {"always": 1}, {"clock": 1}                          # stand-ins for rules.positions

    def positions(P, rule, start):
        held = np.zeros(P.shape, dtype=bool)
        held[start:] = True if rule is always else (np.arange(len(P) - start) % 40 < 20)[:, None]      # in for twenty days, out for twenty
        return None, held
    real = rules.positions
    rules.positions = positions
    try:
        out = B.run(days_from(T), C, C, [f"S{j}" for j in range(S)], None, (0.001, 0.001), start,
                    rule_list=(("always", "x", always), ("clock", "x", clock)), boards=30)
    finally:
        rules.positions = real
    by = {r["id"]: r for r in out["by_rule"]}
    c = {name: i for i, name in enumerate(out["columns"])}
    # every luck board has the same days in each half, so holding all the way through makes the same on all of them
    assert by["always"]["n"] == 0 and by["always"]["median_pct"] is None and out["beat"]["defined"] == S == by["clock"]["n"]
    for r in out["rows"]:
        if r[c["rule"]] == 0:
            assert r[c["pct"]] is None and r[c["cagr"]] == pytest.approx(r[c["luck_cagr"]], abs=0.05) and r[c["time"]] == 100
            assert r[c["cagr"]] == pytest.approx(r[c["hold_cagr"]], abs=0.05)
    assert 15 < by["clock"]["median_pct"] < 85 and out["of_nine"]["best"]["id"] == "clock" and out["cash"] is None


def coin_history(n, seed, until="2026-12-06"):
    last = date.fromisoformat(until)
    c = 50 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0.0005, 0.03, n)))
    return {date.fromordinal(last.toordinal() - n + 1 + i).isoformat(): float(c[i]) for i in range(n)}


def test_the_coin_board_takes_five_years_and_leaves_out_a_coin_listed_too_recently(monkeypatch):
    from services import desk_markets as dm
    monkeypatch.setattr(B, "BOARDS", 6)
    need = B.CRYPTO_DAYS + B._start()
    closes = {code: coin_history(need + 300, k) for k, code in enumerate(list(dm.COIN)[:7])}
    closes["SUI"] = coin_history(900, 99)                                 # listed too recently for the window
    hole = closes["ETH"]
    for d in sorted(hole)[-400:-380]:
        del hole[d]                                                       # twenty days missing inside the window: left out too
    gap = closes["BNB"]
    del gap[sorted(gap)[-100]]                                            # one missing day is filled with the day before
    out = B.crypto_market(closes)
    assert out["market"] == "crypto" and out["days"] == B.CRYPTO_DAYS and out["to"] == "2026-12-06" and out["cash"] is None
    assert out["instruments"] == 6 and set(out["left_out"]) >= {"SUI", "ETH"} and "BNB" in out["names"] and out["names"]["BTC"]["zh"] == "比特币"
    assert out["entries"] == 6 * len(ev.CLASSIC) and out["cash_rule"] == "none" and out["sample"] is None
    assert B.crypto_market({code: v for code, v in list(closes.items())[:3]}) is None      # too few coins for a board


def a_world(T=900, S=30):
    C = walks(T, S, seed=7)
    symbols = ["SPY"] + [f"T{j:02d}" for j in range(S - 1)]
    late = C.copy()
    late[:50, 5] = np.nan                                                 # prices that start inside the window: not on the board
    return {"dates": days_from(T, "2022-01-01"), "symbols": symbols, "closes": late, "prices": late * 0.97,
            "members": {"T00": [["2010-01-01", None]], "T01": [["2010-01-01", "2023-01-01"]]}}


def test_the_us_board_and_the_page_of_entries_the_route_serves(monkeypatch):
    monkeypatch.setattr(B.rates, "daily_returns", lambda dates: [0.0001] * len(dates))
    monkeypatch.setattr(B, "BOARDS", 8)
    us = B.us_market(a_world())
    assert us["market"] == "us" and us["instruments"] == 28 and us["cash_rule"] == "tbill" and us["signal_prices"] == "quoted"
    assert us["sample"] == {"members": 1, "past": 1, "others": 26}
    codes = {r[2] for r in us["rows"]}
    assert "SPY" not in codes and "T04" not in codes and "T00" in codes
    data = {"version": B.VERSION, "built": "2026-12-07T00:00:00+00:00", "method": B.method(), "markets": {"us": us}}
    v = B.view("us", data=data)
    assert v["ready"] and v["total"] == us["entries"] and len(v["rows"]) == 50 and v["rows"][0]["rank"] == 1 and "columns" not in v
    assert v["method"]["boards"] == 8 == v["boards"] and v["method"]["seed"] == B.SEED and v["method"]["level"] == 95.0
    assert v["method"]["fixed"] == "2026-12-07" and v["markets"] == ["us"] and "shifts" not in v
    assert [r["rank"] for r in B.view("us", offset=50, limit=10, data=data)["rows"]] == list(range(51, 61))
    one = B.view("us", rule="macd", data=data)
    assert one["total"] == 28 and {r["rule"] for r in one["rows"]} == {"macd"} and one["rule"] == "macd"
    assert B.view("us", rule="nonsense", data=data)["rule"] == "all"
    mine = B.view("us", q=" t07 ", data=data)
    assert mine["total"] == len(ev.CLASSIC) and {r["code"] for r in mine["rows"]} == {"T07"} and mine["q"] == "T07"
    lead = [r["cagr"] - r["hold_cagr"] for r in B.view("us", sort="lead", limit=200, data=data)["rows"]]
    assert lead == sorted(lead, reverse=True)
    timing = [r["pct"] for r in B.view("us", sort="timing", limit=200, data=data)["rows"]]
    known = [p for p in timing if p is not None]
    assert known == sorted(known, reverse=True) and timing[:len(known)] == known           # entries without a timing come last
    assert B.view("us", sort="anything", data=data)["sort"] == "cagr" and len(B.view("us", limit=999, data=data)["rows"]) == 200
    assert B.view("crypto", data=data) == {"ready": False, "market": "crypto", "markets": ["us"]}
    assert B.view("us", data={}) == {"ready": False, "market": "us", "markets": []}


def test_the_file_keeps_a_market_that_was_not_built_and_refuses_a_thinner_us_board(monkeypatch, tmp_path):
    import routers.factors as factors
    monkeypatch.setattr(B, "PATH", str(tmp_path / "board.json"))
    monkeypatch.setattr(B, "_mem", {"mtime": 0.0, "data": None})
    monkeypatch.setattr(B, "BOARDS", 6)
    monkeypatch.setattr(B.rates, "daily_returns", lambda dates: [0.0] * len(dates))
    monkeypatch.setattr(factors, "_world", lambda: a_world())
    monkeypatch.setattr(B, "coin_closes", lambda now=None: {})
    assert B.load() is None
    first = B.refresh()
    assert set(first["markets"]) == {"us"} and B.load()["markets"]["us"]["instruments"] == 28 and first["markets"]["us"]["cash_rule"] == "none"
    # the coins alone, later: the US block on disk stays
    from services import desk_markets as dm
    need = B.CRYPTO_DAYS + B._start()
    monkeypatch.setattr(B, "coin_closes", lambda now=None: {code: coin_history(need + 10, k) for k, code in enumerate(list(dm.COIN)[:6])})
    both = B.refresh(us=False)
    assert set(both["markets"]) == {"us", "crypto"} and B.load()["markets"]["us"]["instruments"] == 28
    # a price cache that is behind would drop stocks from the board: nothing is written
    thin = a_world()
    thin["closes"][-10:, 10:20] = np.nan                                  # ten stocks whose prices stop ten days early
    monkeypatch.setattr(factors, "_world", lambda: thin)
    with pytest.raises(B.FewerStocks) as exc:
        B.refresh(crypto=False)
    assert exc.value.now == 18 and exc.value.before == 28 and B.load()["markets"]["us"]["instruments"] == 28
    assert B.refresh(fewer_ok=True, crypto=False)["markets"]["us"]["instruments"] == 18
    assert set(B.load()["markets"]) == {"us", "crypto"}
    # a file of another version is not served
    (tmp_path / "board.json").write_text(json.dumps({"version": B.VERSION + 1, "markets": {}}))
    assert B.load() is None
