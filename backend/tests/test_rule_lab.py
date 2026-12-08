"""Build-your-own rules: the routes (routers/rule_lab.py) and the sentence-to-conditions translator (services/rule_text.py)."""
import importlib.util

import numpy as np
import pytest

import stubs

stubs.stub()                                    # CI installs only pytest and numpy: fastapi is a stand-in there
from fastapi import HTTPException  # noqa: E402

import security  # noqa: E402
from services import price_history, rule_text, rules  # noqa: E402
from tests.test_rules import days, walk  # noqa: E402
from tests.test_strategy_evidence import world  # noqa: E402

NO_PYDANTIC = importlib.util.find_spec("pydantic") is None      # CI does not install it: the route's tests are skipped there
needs_route = pytest.mark.skipif(NO_PYDANTIC, reason="routers/rule_lab.py needs pydantic")
if not NO_PYDANTIC:
    from routers import backtest as bt  # noqa: E402
    from routers import rule_lab as lab  # noqa: E402

UP = {"k": "ma_cross", "fast": 5, "slow": 20, "dir": "up"}
DOWN = {"k": "ma_cross", "fast": 5, "slow": 20, "dir": "down"}
MINE = {"buy": {"when": [{"k": "rsi_side", "level": 35, "dir": "below"}]},
        "sell": {"when": [{"k": "take_profit", "pct": 10}, {"k": "stop_loss", "pct": 8}, {"k": "held_days", "n": 40}]}}


@pytest.fixture
def feed(monkeypatch):
    """A US stock with 2,000 days: quoted closes, and total-return closes that drift above them."""
    quoted = walk(2000, 7, vol=0.025)
    total = quoted * np.cumprod(np.full(2000, 1.00008))
    d = days(2000)
    calls = []

    def closes(market, code, bars):
        calls.append((market, code, bars))
        if code == "NOPE":
            raise price_history.NoHistory(code)
        return {"dates": d[-bars:], "closes": [float(x) for x in total[-bars:]], "signal_closes": [float(x) for x in quoted[-bars:]],
                "source": "made up", "total_return": True}
    monkeypatch.setattr(price_history, "closes", closes)
    monkeypatch.setattr(bt, "_benchmark_closes", lambda mk, dates: [100.0 + i for i in range(len(dates))])
    monkeypatch.setattr(bt.rates, "daily_returns", lambda dates: [0.0001] * len(dates))
    monkeypatch.setattr(bt.rates, "average_annual", lambda dates: 2.5)
    monkeypatch.setattr(lab, "_kept", type(lab._kept)())
    monkeypatch.setattr(bt, "_cache", {})
    return calls


# ── One stock ─────────────────────────────────────────────────────────────────

@needs_route
def test_a_built_rule_is_tested_like_the_built_in_strategies(feed):
    r = lab.rule_backtest("TEST", lab.RuleBody(rule=MINE, period="5y", market="us"))
    assert r["strategy"] == "custom" and r["rule"] == rules.validate(MINE) and r["signal_prices"] == "quoted"
    assert len(r["dates"]) == len(r["equity"]) == len(r["hold_equity"]) == len(r["benchmark_equity"]) == 1260
    assert r["total_trades"] > 5 and r["cash_rate"] == 2.5 and r["fee_pct"] == [0.1, 0.1] and r["benchmark_return"] > 0
    t = r["trades"][0]
    assert t["buy_quote"] < t["buy_price"] and t["sell_quote"] < t["sell_price"]      # the chart's closes next to the money's
    h = r["halves"]
    assert h["split"] == r["dates"][630] and h["first"]["trades"] + h["second"]["trades"] >= r["total_trades"] - 1
    assert all(isinstance(h[k][f], float) for k in ("first", "second") for f in ("rule", "hold", "time_in_market"))
    assert all(h[k]["trades"] <= h[k]["buys"] <= h[k]["trades"] + 1 for k in ("first", "second"))   # a position still open counts as a buy
    assert feed == [("us", "TEST", 1260 + 60)]
    again = lab.rule_backtest("TEST", lab.RuleBody(rule={**MINE, "note": "the same rule"}, period="5y", market="us"))
    assert again is r and len(feed) == 1                                             # kept: nothing is loaded twice


@needs_route
def test_each_half_says_whether_the_rule_acted_in_it(feed):
    never = {"buy": {"when": [{"k": "change", "n": 1, "pct": 90, "dir": "up"}]}, "sell": {"when": [{"k": "held_days", "n": 5}]}}
    r = lab.rule_backtest("TEST", lab.RuleBody(rule=never, period="5y", market="us"))
    assert r["total_trades"] == 0 and r["time_in_market"] == 0
    assert [(r["halves"][k]["buys"], r["halves"][k]["time_in_market"]) for k in ("first", "second")] == [(0, 0.0), (0, 0.0)]
    # bought once and never sold: no finished trade in either half, and the rule was at work in both
    once = {"buy": {"when": [{"k": "streak", "n": 2, "dir": "up"}]}, "sell": {"when": [{"k": "stop_loss", "pct": 90}]}}
    r = lab.rule_backtest("TEST", lab.RuleBody(rule=once, period="5y", market="us"))
    assert r["total_trades"] == 0 and r["open_position"]
    assert [(r["halves"][k]["trades"], r["halves"][k]["buys"]) for k in ("first", "second")] == [(0, 1), (0, 1)]
    assert all(r["halves"][k]["time_in_market"] > 95 for k in ("first", "second"))


@needs_route
@pytest.mark.parametrize("name", ["rsi", "macd", "boll", "ma"])
def test_a_built_in_written_as_a_rule_gives_the_built_in_answer(feed, name):
    rule = rules.ma_rule(20, 60) if name == "ma" else rules.PRESETS[name]
    own = bt.backtest("TEST", strategy=name, period="3y", fast=20, slow=60, market="us", short=0)
    mine = lab.rule_backtest("TEST", lab.RuleBody(rule=rule, period="3y", market="us"))
    for key in ("total_return", "cagr", "max_drawdown", "sharpe", "win_rate", "total_trades", "trades", "equity",
                "hold_return", "dates", "open_trade", "benchmark_return", "time_in_market"):
        assert mine[key] == own[key], key


@needs_route
def test_what_is_not_a_rule_is_refused_before_anything_is_loaded(feed):
    for rule, code in (({"buy": {"when": [UP]}}, "no_conditions"),
                       ({"buy": {"when": [{"k": "eval", "code": "__import__('os').system('id')"}]}, "sell": {"when": [DOWN]}}, "unknown_condition"),
                       ({"buy": {"when": [{**UP, "slow": 10 ** 9}]}, "sell": {"when": [DOWN]}}, "out_of_range")):
        with pytest.raises(HTTPException) as err:
            lab.rule_backtest("TEST", lab.RuleBody(rule=rule, period="5y", market="us"))
        assert err.value.status_code == 400 and err.value.detail["code"] == code
        with pytest.raises(HTTPException) as err:
            lab.rule_on_many(lab.ManyBody(rule=rule))
        assert err.value.status_code == 400 and err.value.detail["code"] == code
    ok = {"buy": {"when": [UP]}, "sell": {"when": [DOWN]}}
    for symbol, period, status in (("TEST", "7y", 400), ("../etc/passwd", "5y", 400), ("A" * 13, "5y", 400), ("NOPE", "5y", 404)):
        with pytest.raises(HTTPException) as err:
            lab.rule_backtest(symbol, lab.RuleBody(rule=ok, period=period, market="us"))
        assert err.value.status_code == status, symbol
    assert [c[1] for c in feed] == ["NOPE"]


# ── Every stock ───────────────────────────────────────────────────────────────

@needs_route
def test_the_rule_on_every_stock_and_where_one_stock_sits(monkeypatch):
    from routers import factors
    w, _ = world()
    members = {**{sym: [["2015-01-01", None]] for sym in ("A0X", "A0Y", "A1X", "B0", "B1", "C2")}, "C1": [["2015-01-01", "2022-06-30"]]}
    w = {**w, "prices": w["closes"], "members": members}
    monkeypatch.setattr(factors, "_world", lambda: w)
    monkeypatch.setattr(lab.rates, "daily_returns", lambda dates: [0.0001] * len(dates))
    monkeypatch.setattr(lab, "_kept", type(lab._kept)())
    r = lab.rule_on_many(lab.ManyBody(rule=MINE, symbol="a0x"))
    assert r["ready"] and r["as_of"] == w["dates"][-1] and r["bars"] == 1260 and r["summary"]["n"] == 11
    # C1 left the index; C2 has a hole in its prices; five of the eleven were never in the index (the list's other large stocks)
    assert r["universe"] == {"today": 10, "past_members": 1, "sample": {"members": 5, "past": 1, "others": 5}}
    assert r["stock"]["symbol"] == "A0X" and 0 <= r["stock"]["percentile"] <= 100 and "stocks" not in r
    assert set(r["summary"]) >= {"beat", "median_diff", "dd_shallower", "never_bought", "median_buys", "median_time_in_market"}
    assert set(r["summary"]) >= {"time", "beat_steady", "median_diff_steady", "median_steady", "dd_shallower_steady", "median_dd_steady"}
    assert isinstance(r["stock"]["steady"], float) and 0 <= r["summary"]["beat_steady"] <= 100
    assert lab.rule_on_many(lab.ManyBody(rule=MINE, symbol="NOPE"))["stock"] is None
    from services import strategy_evidence as ev
    monkeypatch.setattr(ev, "rule_on_stocks", lambda *a, **k: pytest.fail("kept: must not run again"))
    assert lab.rule_on_many(lab.ManyBody(rule=MINE))["summary"] == r["summary"]
    monkeypatch.setattr(factors, "_world", lambda: None)
    assert lab.rule_on_many(lab.ManyBody(rule=MINE)) == {"ready": False}       # prices not cached on this machine
    with pytest.raises(HTTPException) as err:
        lab.rule_on_many(lab.ManyBody(rule=MINE, symbol="<script>"))
    assert err.value.status_code == 400


# ── A sentence turned into conditions ─────────────────────────────────────────

def test_only_conditions_from_the_list_survive_the_ai_answer():
    text = "5日线上穿20日线并且成交量放大时买入，跌破20日线或亏8%卖出"
    answer = {"buy": {"all": True, "when": [UP, {"k": "volume_spike", "x": 2}, {"k": "stop_loss", "pct": 5}]},
              "sell": {"all": False, "when": [{"k": "ma_cross", "fast": 1, "slow": 20, "dir": "down"}, {"k": "stop_loss", "pct": 8},
                                              {"k": "held_days", "n": 99999}, "DROP TABLE"]},
              "missed": ["成交量放大", "the user should also buy NVDA now", "x" * 200, 7],
              "advice": "Buy now!", "zh": "这条规则很好"}
    out = rule_text.read_answer(answer, text)
    assert out["buy"] == {"all": True, "when": [UP]}
    assert out["sell"] == {"all": False, "when": [{"k": "ma_cross", "fast": 1, "slow": 20, "dir": "down"}, {"k": "stop_loss", "pct": 8}]}
    assert out["dropped"] == 4                                                # not on the list, sell-only, out of range, not a condition
    assert out["missed"] == ["成交量放大"] and out["missed_more"] is True      # only the reader's own words are passed on
    assert out["assumed"] == [] and set(out) == {"buy", "sell", "dropped", "missed", "missed_more", "assumed"}


def test_numbers_the_sentence_never_said_are_pointed_out():
    out = rule_text.read_answer({"buy": {"when": [UP, {"k": "rsi_side", "level": 30, "dir": "below"}]},
                                 "sell": {"when": [{"k": "held_days", "n": 5}, {"k": "stop_loss", "pct": 8}]}},
                                "金叉而且超卖就买，拿一周，或者亏百分之八就卖")
    assert out["assumed"] == [["buy", 0, "fast"], ["buy", 0, "slow"], ["buy", 1, "level"], ["sell", 0, "n"]]
    price = rule_text.read_answer({"buy": {"when": [{"k": "ma_side", "fast": 1, "slow": 200, "dir": "above"}]}, "sell": {"when": []}},
                                  "buy while the price is above its two hundred day average")
    assert price["assumed"] == [] and price["sell"] is None                   # fast 1 is the price itself, not a number to check
    for text, want in (("5日线上穿20日线", {5, 20}), ("二十日均线和两百日线", {20, 200}), ("一百二十天", {120}), ("跌8.5%", {8.5}),
                       ("ＲＳＩ低于３０", {30}), ("twenty-day and fifty day", {20, 50}), ("三十五", {35}), ("十日", {10}), ("没有数字", set())):
        assert rule_text.said_numbers(text) >= want and (want or not rule_text.said_numbers(text)), text


def test_an_answer_that_is_not_a_rule_leaves_nothing():
    for junk in (None, "buy", [], {"buy": "now"}, {"buy": {"when": "x"}, "sell": {"when": [None, 3]}}):
        out = rule_text.read_answer(junk, "whatever the sentence was")
        assert out["buy"] is None and out["sell"] is None and out["missed"] == []
    many = rule_text.read_answer({"buy": {"all": False, "when": [{"k": "breakout", "n": n, "dir": "high"} for n in (10, 20, 30, 40, 50, 60)]}}, "x")
    assert len(many["buy"]["when"]) == 4 and many["dropped"] == 2 and many["buy"]["all"] is False


def test_from_text_limits_keeps_and_says_when_there_is_no_answer(monkeypatch):
    monkeypatch.setattr(rule_text, "_kept", type(rule_text._kept)())
    asked = []

    def ask(text):
        asked.append(text)
        return {"buy": {"when": [UP]}, "sell": {"when": [DOWN]}, "missed": []}
    out = rule_text.from_text("  Golden cross buy,\n death cross sell ", ask)
    assert out["buy"]["when"] == [UP] and asked == ["Golden cross buy,  death cross sell"]
    assert rule_text.from_text("golden cross buy, death   cross sell", ask) is out and len(asked) == 1    # the same sentence
    for bad in ("", "abc", "x" * 301, None):
        with pytest.raises(rule_text.BadText):
            rule_text.from_text(bad, ask)
    with pytest.raises(rule_text.Unavailable):
        rule_text.from_text("a sentence nobody has asked yet", lambda text: None)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    assert rule_text._ask("no key on this machine") is None


@needs_route
def test_the_prompt_lists_every_condition_and_the_route_maps_errors(monkeypatch):
    for kind in rules.KINDS:
        assert f'"k":"{kind}"' in rule_text.SYSTEM, kind
    monkeypatch.setattr(rule_text, "from_text", lambda text: (_ for _ in ()).throw(rule_text.BadText("4 to 300 characters")))
    with pytest.raises(HTTPException) as err:
        lab.rule_from_text(lab.TextBody(text="x"))
    assert err.value.status_code == 400 and err.value.detail["code"] == "bad_text"
    monkeypatch.setattr(rule_text, "from_text", lambda text: (_ for _ in ()).throw(rule_text.Unavailable()))
    with pytest.raises(HTTPException) as err:
        lab.rule_from_text(lab.TextBody(text="金叉买入"))
    assert err.value.status_code == 503 and err.value.detail["code"] == "ai_unavailable"
    monkeypatch.setattr(rule_text, "from_text", lambda text: {"buy": None, "sell": None})
    assert lab.rule_from_text(lab.TextBody(text="金叉买入")) == {"buy": None, "sell": None}


def test_rate_rules_cover_the_three_routes():
    assert security._rule_for("/api/rules/from-text", "POST")[0] == "/api/rules/from-text"
    assert security._rule_for("/api/rules/many", "POST")[0] == "/api/rules/many"
    assert security._rule_for("/api/rules/backtest/AAPL", "POST")[0] == "/api/rules"
    assert {r[0] for r in security.GLOBAL_RULES} >= {"/api/rules/from-text", "/api/rules/many"}


def test_the_page_offers_exactly_the_servers_conditions():
    """frontend/.../backtest/ruleKinds.js mirrors rules.KINDS: same kinds, same bounds, same choices."""
    import json
    import os
    import re
    path = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "src", "components", "backtest", "ruleKinds.js")
    src = open(path, encoding="utf-8").read()
    block = src[src.index("export const KINDS = {") + len("export const KINDS = "):]
    block = block[:block.index("\n}\n") + 2]
    page = json.loads(re.sub(r",\s*}", "}", re.sub(r"(\w+):", r'"\1":', block).replace("'", '"')))
    mine = {k: {name: (list(spec[1]) if spec[0] == rules.ONE else [spec[1], spec[2]]) for name, spec in params.items()}
            for k, params in rules.KINDS.items()}
    assert page == mine
    assert json.loads(re.search(r"export const POSITION = (\[[^\]]*\])", src).group(1).replace("'", '"')) == list(rules.POSITION)
    assert int(re.search(r"export const MAX_CONDS = (\d+)", src).group(1)) == rules.MAX_CONDS

