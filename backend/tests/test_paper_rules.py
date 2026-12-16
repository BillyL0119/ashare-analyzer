"""Rules that trade the US paper account by themselves: services/paper_rules.py and its routes in routers/paper_trading.py."""
import importlib.util
import json
import os
from datetime import datetime, timedelta

import pytest

import stubs

stubs.stub()                                    # CI installs only pytest and numpy: fastapi is a stand-in there
from fastapi import HTTPException  # noqa: E402

from services import paper_engine as E  # noqa: E402
from services import paper_rules as PR  # noqa: E402
from services import rules  # noqa: E402
from tests.test_rules import days, rule, walk  # noqa: E402

NO_PYDANTIC = importlib.util.find_spec("pydantic") is None      # CI does not install it: the route's tests are skipped there
needs_route = pytest.mark.skipif(NO_PYDANTIC, reason="routers/paper_trading.py needs pydantic")
if not NO_PYDANTIC:
    _was = os.environ.get("BFS_STANDBY")
    os.environ["BFS_STANDBY"] = "1"             # importing the router must not start its matcher thread in a test run
    from routers import paper_trading as pt  # noqa: E402
    if _was is None:
        os.environ.pop("BFS_STANDBY")
    else:
        os.environ["BFS_STANDBY"] = _was

# "the close is above its two-day average" = the close rose: a rule whose signal is easy to set by hand
RISE = rule([{"k": "ma_side", "fast": 1, "slow": 2, "dir": "above"}], [{"k": "ma_side", "fast": 1, "slow": 2, "dir": "below"}])
MON, TUE, WED = "2026-12-07", "2026-12-08", "2026-12-09"


def et(day, hm="15:52"):
    """A moment of the US session `day` (New York winter time is UTC-5)."""
    h, m = (int(x) for x in hm.split(":"))
    return datetime.fromisoformat(f"{day}T{h + 5:02d}:{m:02d}:00+00:00")


def sessions(n, before):
    """The n trading days before `before`, oldest first."""
    out, d = [], before
    for _ in range(n):
        d = PR.prev_session(d)
        out.append(d)
    return out[::-1]


def hist(closes, before):
    return {"dates": sessions(len(closes), before), "closes": [float(c) for c in closes], "signal_closes": [float(c) for c in closes]}


def flat_then(*tail, n=40, at=100.0):
    return [at] * (n - len(tail)) + list(tail)


def book(cash=100_000.0):
    store = {}
    b = E.Book(store, "us_", "us", cash, True)
    return b


def quote(price, sym="KO"):
    return {sym: {"price": price, "prev_close": price, "name": "Coca-Cola", "lot": 1}}


def started(day=MON, budget=10_000.0, sym="KO", the_rule=RISE, hm="10:00"):
    return PR.new(sym, "Coca-Cola", the_rule, budget, et(day, hm))


# ── The clock ────────────────────────────────────────────────────────────────

def test_sessions_skip_weekends_and_holidays():
    assert PR.prev_session(MON) == "2026-12-04" and PR.next_session("2026-12-04") == MON
    assert PR.next_session("2026-12-24") == "2026-12-28"            # Christmas, then the weekend
    assert PR.sessions_between("2026-12-04", MON) == 0 and PR.sessions_between("2026-12-04", WED) == 2
    assert PR.sessions_between("2026-12-23", "2026-12-29") == 2     # the 24th and the 28th


def test_the_window_is_the_last_ten_minutes_and_follows_a_half_day():
    assert PR.phase(et(MON, "15:29")) == (None, MON)
    assert PR.phase(et(MON, "15:30")) == ("warm", MON) and PR.phase(et(MON, "15:49")) == ("warm", MON)
    assert PR.phase(et(MON, "15:50")) == ("trade", MON) and PR.phase(et(MON, "15:59")) == ("trade", MON)
    assert PR.phase(et(MON, "16:00")) == (None, MON)
    assert PR.phase(et("2026-12-24", "12:50")) == ("trade", "2026-12-24")       # the exchange closes at 1 p.m.
    assert PR.phase(et("2026-12-24", "15:55")) == (None, "2026-12-24")
    assert PR.phase(et("2026-12-05", "15:55"))[0] is None                       # a Saturday


def test_a_rule_saved_before_the_window_trades_today_else_at_the_next_session():
    assert PR.first_day(et(MON, "09:00")) == MON and PR.first_day(et(MON, "15:49")) == MON
    assert PR.first_day(et(MON, "15:50")) == TUE and PR.first_day(et(MON, "18:00")) == TUE
    assert PR.first_day(et("2026-12-05", "12:00")) == MON
    assert PR.first_day(et("2026-12-24", "12:55")) == "2026-12-28"


# ── The rule here does what its back-test did ────────────────────────────────

@needs_route
@pytest.mark.parametrize("the_rule", [
    RISE,
    rules.PRESETS["rsi"], rules.PRESETS["macd"], rules.PRESETS["boll"], rules.ma_rule(5, 20),
    rule([{"k": "breakout", "n": 20, "dir": "high"}], [{"k": "stop_loss", "pct": 5}, {"k": "take_profit", "pct": 12}]),
    rule([{"k": "rsi_side", "level": 40, "dir": "below"}], [{"k": "held_days", "n": 7}, {"k": "trail_stop", "pct": 6}]),
])
def test_day_by_day_it_holds_what_the_backtest_holds(the_rule):
    """Deciding each day from the closes so far gives, day after day, the position the back-test of the same window
    has: the same buys and sells on the same days."""
    for seed in (3, 11):
        P = walk(420, seed, vol=0.03)
        d = days(420)
        start = 300
        _, held = rules.positions(P, the_rule, start)
        for i in range(start, 420):
            want, _, _ = PR.decide(d[:i], list(P[:i]), the_rule, d[start])
            assert want == bool(held[i, 0]), (seed, i)
        assert held[start:, 0].any() or the_rule is rules.PRESETS["rsi"]         # the window was not all cash


def test_todays_forming_bar_is_not_read():
    h = hist(flat_then(101, 150), TUE)                    # a feed that already carries Monday's unfinished bar
    dates, closes = PR.completed(h, MON)
    assert dates[-1] == "2026-12-04" and closes[-1] == 101.0
    assert PR.completed({"dates": h["dates"], "closes": [1.0] * 40}, MON)[1][-1] == 1.0     # no quoted series: the only one


# ── A day ────────────────────────────────────────────────────────────────────

def test_it_buys_near_the_close_after_a_buy_signal_and_sells_after_a_sell_signal():
    r, b = started(), book()
    assert r["first"] == MON and r["cash"] == 10_000.0
    assert PR.run_day(r, b, quote(50.0), hist(flat_then(101), MON), MON, et(MON)) == "done"      # Friday's close rose
    assert (r["shares"], r["cash"], r["paid"], r["trades"]) == (200, 0.0, 50.0, 1)
    assert b.portfolio["KO"]["shares"] == 200 and b.cash == 90_000.0
    tx, o = b.transactions[-1], b.orders[-1]
    assert tx["rule_id"] == r["id"] and tx["order_id"] == o["id"] and tx["type"] == "buy"
    assert o["rule_id"] == r["id"] and (o["status"], o["type"], o["side"], o["shares"], o["filled_price"]) == ("filled", "market", "buy", 200, 50.0)
    assert r["log"][-1] == {"day": MON, "what": "buy", "shares": 200, "price": 50.0}
    assert r["checked"]["state"] == "in" and (r["base_day"], r["base_price"], r["hold_units"], r["hold_cash"]) == (MON, 50.0, 200, 0.0)

    # the same day again changes nothing
    assert PR.run_day(r, b, quote(60.0), hist(flat_then(101), MON), MON, et(MON)) == "skip"
    assert len(b.transactions) == 1

    # Monday's close fell: sold near Tuesday's close, and the money is the rule's again
    assert PR.run_day(r, b, quote(55.0), hist(flat_then(101, 99), TUE), TUE, et(TUE)) == "done"
    assert r["shares"] == 0 and r["cash"] == pytest.approx(200 * 55.0 - E.fee("us", "sell", 11_000, 200), abs=1e-4)
    assert "KO" not in b.portfolio and b.transactions[-1]["rule_id"] == r["id"]
    assert r["log"][-1] == {"day": TUE, "what": "sell", "shares": 200, "price": 55.0, "pl": pytest.approx(1000.0, abs=0.01)}
    assert r["trades"] == 2 and r["checks"] == 2
    assert r["checked"] == {"day": TUE, "state": "out", "price": 55.0, "at": et(TUE).isoformat()}


def test_no_signal_no_order_but_the_day_is_settled():
    r, b = started(), book()
    assert PR.run_day(r, b, quote(50.0), hist(flat_then(100), MON), MON, et(MON)) == "done"       # a flat close: a tie is "below"
    assert r["shares"] == 0 and not b.transactions and r["last_day"] == MON and r["log"] == []
    assert r["checked"]["state"] == "out"


def test_a_missing_price_or_a_late_close_is_tried_again():
    r, b = started(), book()
    good = hist(flat_then(101), MON)
    assert PR.run_day(r, b, {}, good, MON, et(MON)) == "again"
    assert PR.run_day(r, b, quote(50.0), None, MON, et(MON)) == "again"
    assert PR.run_day(r, b, quote(50.0), hist(flat_then(101), "2026-12-04"), MON, et(MON)) == "again"   # Friday's close is not in yet
    assert r["last_day"] is None and r["log"] == [] and r["base_price"] is None
    assert PR.run_day(r, b, quote(50.0), good, "2026-12-04", et("2026-12-04")) == "skip"            # before its first day
    assert PR.run_day(r, b, quote(50.0), good, MON, et(MON)) == "done" and r["shares"] == 200


def test_a_missed_day_is_said_and_made_up():
    r, b = started(), book()
    # Monday's and Tuesday's passes never ran. A back-test would have bought on Monday (Friday's close rose) and
    # would still be holding on Wednesday, so the rule buys now and says it is late.
    assert PR.run_day(r, b, quote(52.0), hist(flat_then(101, 102, 103), WED), WED, et(WED)) == "done"
    assert r["log"] == [{"day": WED, "what": "missed", "n": 2},
                        {"day": WED, "what": "buy", "shares": 192, "price": 52.0, "late": True}]
    # Here the buy signal is Tuesday's close itself: Wednesday's buy is on time, though two days were missed
    r, b = started(), book()
    assert PR.run_day(r, b, quote(52.0), hist(flat_then(100, 99, 103), WED), WED, et(WED)) == "done"
    assert r["log"] == [{"day": WED, "what": "missed", "n": 2}, {"day": WED, "what": "buy", "shares": 192, "price": 52.0}]
    # A missed sale is made up the same way: bought Monday, the fall came at Monday's close, Tuesday's pass never ran
    r, b = started(), book()
    PR.run_day(r, b, quote(50.0), hist(flat_then(101), MON), MON, et(MON))
    assert PR.run_day(r, b, quote(48.0), hist(flat_then(101, 99, 99), WED), WED, et(WED)) == "done"
    assert r["log"][1:] == [{"day": WED, "what": "missed", "n": 1},
                            {"day": WED, "what": "sell", "shares": 200, "price": 48.0, "pl": pytest.approx(-400.0, abs=0.01), "late": True}]


def test_it_spends_its_own_cash_and_no_more_than_the_account_has():
    h = hist(flat_then(101), MON)
    r, b = started(budget=10_000.0), book(cash=3_000.0)             # the account spent most of its cash by hand
    PR.run_day(r, b, quote(50.0), h, MON, et(MON))
    assert r["shares"] == 60 and r["cash"] == 7_000.0 and b.cash == 0.0
    assert r["log"][-1] == {"day": MON, "what": "buy", "shares": 60, "price": 50.0, "short": 140}

    r, b = started(budget=10_000.0), book(cash=20.0)
    PR.run_day(r, b, quote(50.0), h, MON, et(MON))
    assert r["shares"] == 0 and r["last_day"] == MON and not b.transactions
    assert r["log"][-1] == {"day": MON, "what": "no_cash", "price": 50.0, "have": 20.0}
    # the next day the rule should still be holding: with cash back in the account it buys, late
    b.cash = 50_000.0
    PR.run_day(r, b, quote(51.0), hist(flat_then(101, 101.5), TUE), TUE, et(TUE))
    assert r["shares"] == 196 and r["log"][-1]["what"] == "buy"

    # a short position ties up buying power: the rule's buy is cut to what is left
    r, b = started(budget=10_000.0), book(cash=10_000.0)
    b.shorts["PEP"] = {"shares": 40, "avg_price": 100.0, "open_date": "2026-12-01", "name": "PepsiCo"}
    q = {**quote(50.0), **quote(100.0, "PEP")}
    PR.run_day(r, b, q, h, MON, et(MON))
    assert r["shares"] == 80                                        # 10,000 - 1.5 x 4,000 = 4,000 of buying power


def test_it_sells_only_what_it_bought_and_stops_when_its_shares_are_gone():
    r, b = started(), book()
    E.execute(b, "buy", "KO", 30, 50.0, "Coca-Cola", 1, "2026-12-01")              # 30 shares bought by hand
    PR.run_day(r, b, quote(50.0), hist(flat_then(101), MON), MON, et(MON))
    assert b.portfolio["KO"]["shares"] == 230 and r["shares"] == 200
    PR.run_day(r, b, quote(55.0), hist(flat_then(101, 99), TUE), TUE, et(TUE))
    assert b.portfolio["KO"]["shares"] == 30 and r["shares"] == 0                  # the hand-bought shares stay

    r, b = started(), book()
    PR.run_day(r, b, quote(50.0), hist(flat_then(101), MON), MON, et(MON))
    E.execute(b, "sell", "KO", 150, 52.0, "Coca-Cola", 1, "2026-12-08")            # sold by hand: 50 left of the rule's 200
    assert PR.run_day(r, b, quote(55.0), hist(flat_then(101, 99), TUE), TUE, et(TUE)) == "done"
    assert (r["status"], r["why"]) == ("off", "shares_missing") and b.portfolio["KO"]["shares"] == 50
    assert r["log"][-1] == {"day": TUE, "what": "stopped", "why": "shares_missing"}
    assert r["end"]["value"] == 200 * 55.0                                         # what the rule's own trades came to
    assert PR.run_day(r, b, quote(55.0), hist(flat_then(101, 99, 98), WED), WED, et(WED)) == "skip"


# ── Dividends and splits ─────────────────────────────────────────────────────

def test_a_dividend_reaches_the_rule_and_the_comparison_a_split_rescales_both():
    r, b = started(), book()
    PR.run_day(r, b, quote(50.0), hist(flat_then(101), MON), MON, et(MON))
    assert PR.on_action([r], {"type": "dividend", "symbol": "KO", "date": TUE, "cash": 0.5}) is True
    assert r["cash"] == 100.0 and r["hold_cash"] == 100.0
    assert r["log"][-1] == {"day": TUE, "what": "dividend", "amount": 100.0}
    assert PR.on_action([r], {"type": "dividend", "symbol": "PEP", "date": TUE, "cash": 0.5}) is False

    assert PR.on_action([r], {"type": "split", "symbol": "KO", "date": WED, "new": 3, "old": 2, "price": 51.0}) is True
    assert (r["shares"], r["hold_units"], r["paid"], r["base_price"]) == (300, 300, pytest.approx(33.3333), pytest.approx(33.3333))
    assert r["checked"]["price"] == pytest.approx(33.3333)
    v = PR.view(r, 34.0, et(WED, "10:00"))
    assert v["value"] == 300 * 34.0 + 100.0 and v["hold"] == v["value"]

    # out of the market the rule gets no dividend, the comparison still does
    flat, b2 = started(), book()
    PR.run_day(flat, b2, quote(50.0), hist(flat_then(100), MON), MON, et(MON))
    assert PR.on_action([flat], {"type": "dividend", "symbol": "KO", "date": TUE, "cash": 0.5}) is True
    assert flat["cash"] == 10_000.0 and flat["hold_cash"] == 100.0
    # a fraction left by a split is paid in cash at the price before it
    odd, b3 = started(budget=350.0), book()
    odd["budget"] = odd["cash"] = odd["hold_cash"] = 350.0
    PR.run_day(odd, b3, quote(50.0), hist(flat_then(101), MON), MON, et(MON))
    PR.on_action([odd], {"type": "split", "symbol": "KO", "date": TUE, "new": 1, "old": 2, "price": 50.0})
    assert odd["shares"] == 3 and odd["cash"] == pytest.approx(50.0)               # 7 shares -> 3.5: half a new share = one old share
    # a stopped rule is frozen
    PR.stop(r, 34.0, et(WED, "11:00"))
    before = json.dumps(r, sort_keys=True)
    assert PR.on_action([r], {"type": "dividend", "symbol": "KO", "date": WED, "cash": 1.0}) is False
    assert json.dumps(r, sort_keys=True) == before


# ── Starting and showing ─────────────────────────────────────────────────────

def test_what_cannot_be_started():
    ok = dict(symbol="KO", budget=5_000, price=50.0, free=20_000.0, bars=500, rule=RISE)

    def code(**kw):
        with pytest.raises(PR.Refused) as e:
            PR.check_new(kw.pop("rs", []), **{**ok, **kw})
        return e.value.code, e.value.kw

    assert PR.check_new([], **ok) == 5_000.0
    on = [started(sym=s) for s in ("A", "B", "C")]
    assert code(rs=on) == ("too_many", {"limit": 3})
    on[0]["status"] = "off"
    assert PR.check_new(on, **ok) == 5_000.0                         # a stopped rule takes no place
    assert code(rs=[started(sym="KO")]) == ("same_stock", {"symbol": "KO"})
    assert code(site=PR.MAX_SITE)[0] == "full"
    for bad in (999, float("nan"), True, "5000", -1):
        assert code(budget=bad) == ("budget", {"min": 1000.0})
    assert code(budget=30_000) == ("no_cash", {"free": 20_000.0})
    assert code(budget=float("inf"))[0] == "no_cash"
    assert code(price=6_000.0) == ("one_share", {"price": 6_000.0})
    assert code(bars=20)[0] == "no_history"
    assert code(bars=rules.warm_days(rules.ma_rule(50, 200)) + 29, rule=rules.ma_rule(50, 200))[0] == "no_history"
    # cash another running rule has not spent yet is spoken for
    assert PR.promised([started(budget=4_000.0), {**started(budget=9_000.0), "status": "off"}]) == 4_000.0


def test_the_page_states_the_servers_limits():
    """The page refuses a budget under the minimum and says so when three rules already run, before asking the
    server, and it names the days after which an unwatched rule stops: its constants are the server's."""
    path = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "src", "components", "paper", "autoRulesText.js")
    if not os.path.exists(path):
        pytest.skip("no front end beside this checkout")
    with open(path, encoding="utf-8") as f:
        js = f.read()
    assert f"export const MAX_ON = {PR.MAX_ON} " in js
    assert f"export const IDLE_DAYS = {PR.IDLE_DAYS} " in js
    assert f"export const MIN_BUDGET = {int(PR.MIN_BUDGET)}\n" in js


def test_the_view_sets_the_rule_beside_buying_and_holding():
    r, b = started(), book()
    v = PR.view(r, 50.0, et(MON, "11:00"))
    assert (v["value"], v["return_pct"], v["hold"], v["hold_pct"], v["next"], v["status"]) == (10_000.0, 0.0, None, None, MON, "on")
    PR.run_day(r, b, quote(50.0), hist(flat_then(100), MON), MON, et(MON))          # no signal: the rule waits in cash
    v = PR.view(r, 55.0, et(MON, "15:58"))
    assert (v["value"], v["return_pct"], v["hold"], v["hold_pct"]) == (10_000.0, 0.0, 11_000.0, 10.0)
    assert v["next"] == TUE and v["shares"] == 0 and v["log"] == []
    PR.run_day(r, b, quote(55.0), hist(flat_then(100, 101), TUE), TUE, et(TUE))
    v = PR.view(r, 44.0, et(WED, "09:00"))
    assert (v["shares"], v["value"], v["return_pct"], v["hold"], v["hold_pct"]) == (181, 181 * 44.0 + 45.0, -19.91, 8_800.0, -12.0)
    assert v["next"] == WED and v["log"][0]["what"] == "buy"
    # no live price: the last one it saw
    assert PR.view(r, None, et(WED, "09:00"))["value"] == 10_000.0
    PR.stop(r, 60.0, et(WED, "10:00"))
    v = PR.view(r, 70.0, et(WED, "12:00"))                                          # frozen at the price it stopped at
    assert (v["status"], v["why"], v["value"], v["hold"], v["next"]) == ("off", "stopped", 181 * 60.0 + 45.0, 12_000.0, None)
    assert (v["stopped_day"], v["checks"]) == (WED, 2)
    assert v["log"][0] == {"day": WED, "what": "stopped", "why": "stopped"}


def test_the_next_check_is_given_as_a_moment_too():
    assert PR.window_opens(MON).isoformat() == "2026-12-07T20:50:00+00:00"           # 15:50 in New York, winter time
    assert PR.window_opens("2026-11-27").isoformat() == "2026-11-27T17:50:00+00:00"  # a half day closes at 13:00
    assert PR.window_opens("2026-07-06").isoformat() == "2026-07-06T19:50:00+00:00"  # summer time
    assert PR.window_opens("2026-11-26") is None                                     # Thanksgiving
    r = started()
    assert PR.view(r, 50.0, et(MON, "11:00"))["next_at"] == "2026-12-07T20:50:00+00:00"
    assert PR.phase(PR.window_opens(MON)) == ("trade", MON)                          # the window really opens then
    assert PR.phase(PR.window_opens(MON) - timedelta(minutes=1)) == ("warm", MON)
    PR.stop(r, 50.0, et(MON, "12:00"))
    assert PR.view(r, 50.0, et(MON, "12:30"))["next_at"] is None


def test_idle_counts_from_the_last_visit_or_from_the_rules_own_start():
    r = started()                                                     # saved on MON
    assert not PR.idle(r, MON, "2027-02-04")                          # 59 days
    assert PR.idle(r, MON, "2027-02-05")                              # 60
    assert not PR.idle(r, "2027-01-15", "2027-02-05")                 # opened since
    assert not PR.idle(r, None, "2027-02-04") and PR.idle(r, None, "2027-02-05")     # never opened: from its start
    assert PR.idle(r, "2026-10-01", "2027-02-05")                     # saved after the last visit: still from its start
    assert not PR.idle(started(day="2027-01-20"), "2026-10-01", "2027-02-05")


def test_the_log_keeps_its_last_entries():
    r = started()
    for i in range(PR.LOG_KEPT + 15):
        PR._log(r, MON, "missed", n=i)
    assert len(r["log"]) == PR.LOG_KEPT and r["log"][-1]["n"] == PR.LOG_KEPT + 14
    assert len(PR.view(r, 50.0, et(MON, "10:00"))["log"]) == 30


# ── The routes and the pass ──────────────────────────────────────────────────

DEV = "dev-rules-test-01"


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """The paper desk on an empty folder, with one stock whose price and history the test sets."""
    monkeypatch.setattr(pt, "_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(pt, "_GAMES_DIR", str(tmp_path / "games"))
    os.makedirs(tmp_path / "games")
    state = {"price": {"KO": 50.0, "PEP": 100.0}, "hist": {"KO": hist(flat_then(101), MON), "PEP": hist(flat_then(100), MON)}}

    def quotes(market, symbols):
        return {s: {"price": state["price"][s], "prev_close": state["price"][s], "name": s, "lot": 1}
                for s in symbols if s in state["price"]}

    def quote_one(market, symbol):
        q = quotes(market, [symbol]).get(symbol)
        if not q:
            raise HTTPException(503, "no price")
        return q
    monkeypatch.setattr(E, "quotes", quotes)
    monkeypatch.setattr(E, "quote_one", quote_one)
    monkeypatch.setattr(pt, "_rule_history", lambda sym: state["hist"].get(sym))
    monkeypatch.setattr(pt, "_rules_day", {"warm": None, "done": None})
    monkeypatch.setattr(pt, "_site_rules", {"at": 0.0, "n": 0})
    monkeypatch.setattr(pt, "_order_rate", type(pt._order_rate)(list))
    monkeypatch.setattr(pt, "_rank_cache", {})
    monkeypatch.setattr(pt, "_ca_done", {})
    monkeypatch.setattr(pt, "_ca_retry", {})
    monkeypatch.setattr(PR, "first_day", lambda now=None: MON)
    return state


def start(symbol="KO", budget=10_000.0, the_rule=RISE, device=DEV):
    return pt.start_rule(pt.RuleStartBody(device_id=device, symbol=symbol, rule=the_rule, budget=budget))


def refused(fn, *a, **kw):
    with pytest.raises(HTTPException) as e:
        fn(*a, **kw)
    return e.value.status_code, e.value.detail


@needs_route
def test_starting_a_rule_saves_the_account_and_the_account_shows_it(desk):
    out = start()
    assert out["success"] and out["rule"]["symbol"] == "KO" and out["rule"]["rule"] == RISE and out["rule"]["first"] == MON
    saved = json.load(open(os.path.join(pt._DATA_DIR, f"{DEV}.json")))
    assert [r["id"] for r in saved["auto_rules"]] == [out["rule"]["id"]] and saved["us_cash"] == 100_000.0
    acc = pt.create_or_get_account(pt.DeviceBody(device_id=DEV))
    assert [r["id"] for r in acc["auto_rules"]] == [out["rule"]["id"]]
    assert acc["auto_rules"][0]["value"] == 10_000.0 and "base_price" not in acc["auto_rules"][0]      # a view, not the stored rule
    assert pt.create_or_get_account(pt.DeviceBody(device_id="another-device-1"))["auto_rules"] == []


@needs_route
def test_what_the_route_refuses(desk):
    assert refused(start, the_rule={"buy": {"when": [{"k": "os.system"}]}, "sell": {"when": []}}) == \
        (400, {"code": "bad_rule", "rule_code": "unknown_condition", "where": "buy 1"})
    assert refused(start, symbol="NOPE")[1] == {"code": "no_price"}
    assert refused(start, symbol="<script>")[1] == {"code": "no_price"}
    assert refused(start, budget=500)[1] == {"code": "budget", "min": 1000.0}
    assert refused(start, budget=150_000)[1] == {"code": "no_cash", "free": 100_000.0}
    desk["hist"]["KO"] = hist(flat_then(101, n=20), MON)
    assert refused(start)[1] == {"code": "no_history"}
    desk["hist"]["KO"] = hist(flat_then(101), MON)
    with pytest.raises(HTTPException) as e:
        pt.start_rule(pt.RuleStartBody(device_id=DEV, symbol="600519", rule=RISE, budget=5_000, market="cn"))
    assert e.value.detail == {"code": "us_only"}
    assert not os.path.exists(os.path.join(pt._DATA_DIR, f"{DEV}.json"))            # a refusal creates no account
    start()
    assert refused(start)[1] == {"code": "same_stock", "symbol": "KO"}
    assert refused(start, symbol="PEP", budget=95_000)[1] == {"code": "no_cash", "free": 90_000.0}    # 10,000 is promised to KO
    assert refused(pt.stop_rule, pt.RuleIdBody(device_id=DEV, rule_id="nope")) == (404, {"code": "not_found"})
    assert refused(pt.stop_rule, pt.RuleIdBody(device_id="no-such-device", rule_id="nope"))[0] == 404
    with pytest.raises(HTTPException) as e:                                          # a signed-in account needs its token
        start(device="7b9e6a52-4c1d-4e8f-9a3b-2d5c8e1f0a47")
    assert e.value.status_code == 401


@needs_route
def test_the_pass_reads_histories_first_then_fills_inside_the_window(desk):
    rid = start()["rule"]["id"]
    assert pt._auto_rules_pass(now=et(MON, "12:00")) == 0
    read = []
    real = pt._rule_history
    pt._rule_history = lambda s: (read.append(s), real(s))[1]
    try:
        assert pt._auto_rules_pass(now=et(MON, "15:35")) == 0 and read == ["KO"]         # warm: read, nothing traded
        assert pt._auto_rules_pass(now=et(MON, "15:40")) == 0 and read == ["KO"]         # once per day
        assert pt._auto_rules_pass(now=et(MON, "15:51")) == 1
        assert pt._auto_rules_pass(now=et(MON, "15:52")) == 0                            # the day is done
    finally:
        pt._rule_history = real
    acc = pt.create_or_get_account(pt.DeviceBody(device_id=DEV))
    us = acc["markets"]["us"]
    assert us["portfolio"]["KO"]["shares"] == 200 and us["cash"] == 90_000.0
    assert us["transactions"][-1]["rule_id"] == rid and us["orders"][0]["rule_id"] == rid and us["orders"][0]["status"] == "filled"
    assert not any(m["done"] for m in acc["missions"] if m["id"] == "first_trade")       # a mission is for an order placed by hand
    v = acc["auto_rules"][0]
    assert (v["shares"], v["cash"], v["last_day"], v["next"] >= TUE) == (200, 0.0, MON, True)

    desk["hist"]["KO"] = hist(flat_then(101, 99), TUE)
    desk["price"]["KO"] = 55.0
    assert pt._auto_rules_pass(now=et(TUE, "15:55")) == 1
    acc = pt.create_or_get_account(pt.DeviceBody(device_id=DEV))
    assert "KO" not in acc["markets"]["us"]["portfolio"] and acc["auto_rules"][0]["value"] == pytest.approx(11_000.0, abs=0.01)
    assert [e["what"] for e in acc["auto_rules"][0]["log"]] == ["sell", "buy"]


@needs_route
def test_a_rule_without_prices_waits_then_gives_up(desk):
    start()
    desk["hist"]["KO"] = None
    assert pt._auto_rules_pass(now=et(MON, "15:51")) == 0 and pt._rules_day["done"] is None      # tried again at the next pass
    desk["hist"]["KO"] = hist(flat_then(101), MON)
    assert pt._auto_rules_pass(now=et(MON, "15:52")) == 1 and pt._rules_day["done"] == MON

    desk["price"].pop("KO")
    day = MON
    for _ in range(PR.GIVE_UP):
        day = PR.next_session(day)
        assert pt._auto_rules_pass(now=et(day, "15:51")) == 0
    acc = json.load(open(os.path.join(pt._DATA_DIR, f"{DEV}.json")))
    assert acc["auto_rules"][0]["status"] == "on"
    day = PR.next_session(day)
    pt._auto_rules_pass(now=et(day, "15:51"))
    acc = json.load(open(os.path.join(pt._DATA_DIR, f"{DEV}.json")))
    assert (acc["auto_rules"][0]["status"], acc["auto_rules"][0]["why"]) == ("off", "no_prices")
    assert acc["us_portfolio"]["KO"]["shares"] == 200                                # its shares stay in the account


@needs_route
def test_one_broken_account_does_not_stop_the_others(desk):
    start()
    start(device="dev-rules-test-02")
    path = os.path.join(pt._DATA_DIR, f"{DEV}.json")
    acc = json.load(open(path))
    del acc["auto_rules"][0]["rule"]                                                 # a rule the pass cannot read
    with open(path, "w", encoding="utf-8") as f:
        json.dump(acc, f)
    with open(os.path.join(pt._DATA_DIR, "not-an-account.json"), "w", encoding="utf-8") as f:
        f.write("[1, 2")
    assert pt._auto_rules_pass(now=et(MON, "15:51")) == 1
    other = json.load(open(os.path.join(pt._DATA_DIR, "dev-rules-test-02.json")))
    assert other["auto_rules"][0]["shares"] == 200 and other["us_portfolio"]["KO"]["shares"] == 200
    broken = json.load(open(path))
    assert broken["auto_rules"][0]["last_day"] is None and broken["us_portfolio"] == {}   # nothing of it was saved
    assert pt._rules_day["done"] == MON


@needs_route
def test_a_rule_nobody_looks_at_stops_by_itself(desk):
    start()
    path = os.path.join(pt._DATA_DIR, f"{DEV}.json")
    assert pt._auto_rules_pass(now=et(MON, "15:51")) == 1                           # bought on its first check

    def aged(seen):
        acc = json.load(open(path))
        acc["auto_rules"][0]["created_at"] = f"{MON}T15:00:00+00:00"
        acc["us_total_value_history"] = [{"date": seen, "value": 100_000.0}]
        acc["total_value_history"] = []           # the visit history start() wrote carries the real date, not the test's
        with open(path, "w", encoding="utf-8") as f:
            json.dump(acc, f)

    late = "2027-02-05"                                                              # sixty days after MON
    desk["hist"]["KO"] = hist(flat_then(101), late)
    aged("2026-12-20")                                                               # somebody opened it 47 days ago
    pt._rules_day.update(warm=None, done=None)
    pt._auto_rules_pass(now=et(late, "15:51"))
    r = json.load(open(path))["auto_rules"][0]
    assert (r["status"], r["last_day"]) == ("on", late)                              # still running, the day settled

    after = PR.next_session(late)
    aged(MON)                                                                        # nobody since the day it was saved
    desk["price"]["KO"] = 60.0
    pt._rules_day.update(warm=None, done=None)
    assert pt._auto_rules_pass(now=et(after, "15:51")) == 0
    acc = json.load(open(path))
    r = acc["auto_rules"][0]
    assert (r["status"], r["why"], r["stopped_day"], r["last_day"]) == ("off", "idle", after, late)
    assert r["end"]["price"] == 60.0 and r["log"][-1] == {"day": after, "what": "stopped", "why": "idle"}
    assert acc["us_portfolio"]["KO"]["shares"] == r["shares"] > 0                    # its shares stay in the account
    assert pt._rules_day["done"] == after


@needs_route
def test_stopping_freezes_the_rule_and_a_stopped_rule_can_be_removed(desk):
    rid = start()["rule"]["id"]
    pt._auto_rules_pass(now=et(MON, "15:51"))
    assert refused(pt.remove_rule, pt.RuleIdBody(device_id=DEV, rule_id=rid))[1] == {"code": "still_on"}
    desk["price"]["KO"] = 60.0
    out = pt.stop_rule(pt.RuleIdBody(device_id=DEV, rule_id=rid))
    assert (out["rule"]["status"], out["rule"]["value"], out["rule"]["hold"]) == ("off", 12_000.0, 12_000.0)
    desk["price"]["KO"] = 70.0
    acc = pt.create_or_get_account(pt.DeviceBody(device_id=DEV))
    assert acc["auto_rules"][0]["value"] == 12_000.0 and acc["markets"]["us"]["portfolio"]["KO"]["shares"] == 200
    desk["hist"]["KO"] = hist(flat_then(101, 99), TUE)
    assert pt._auto_rules_pass(now=et(TUE, "15:51")) == 0                            # a stopped rule sells nothing
    start(symbol="KO", budget=5_000)                                                 # the stock is free for a new rule
    assert pt.remove_rule(pt.RuleIdBody(device_id=DEV, rule_id=rid)) == {"success": True}
    acc = pt.create_or_get_account(pt.DeviceBody(device_id=DEV))
    assert len(acc["auto_rules"]) == 1 and acc["auto_rules"][0]["budget"] == 5_000.0


@needs_route
def test_only_so_many_rules_are_kept(desk):
    for i in range(PR.MAX_KEPT + 3):
        rid = start(budget=1_000)["rule"]["id"]
        pt._order_rate.clear()
        if i < PR.MAX_KEPT + 2:
            pt.stop_rule(pt.RuleIdBody(device_id=DEV, rule_id=rid))
    acc = json.load(open(os.path.join(pt._DATA_DIR, f"{DEV}.json")))
    assert len(acc["auto_rules"]) == PR.MAX_KEPT and acc["auto_rules"][-1]["status"] == "on"


@needs_route
def test_dividends_and_splits_reach_the_rules_once(desk):
    rid = start()["rule"]["id"]
    start(symbol="PEP", budget=5_000)                                                 # will hold nothing: a flat close
    pt._auto_rules_pass(now=et(MON, "15:51"))
    books, held = pt._held_books()
    assert held["us"] == {"KO", "PEP"}                                                # PEP is watched though nothing is held
    acts = {"us": [{"type": "dividend", "symbol": "KO", "date": TUE, "cash": 0.5},
                   {"type": "dividend", "symbol": "PEP", "date": TUE, "cash": 1.0}], "cn": []}
    assert pt._corporate_actions_pass(now=et(TUE, "00:30"), actions_override=acts) == 1      # one entry in the account: KO
    acc = json.load(open(os.path.join(pt._DATA_DIR, f"{DEV}.json")))
    ko, pep = (next(r for r in acc["auto_rules"] if r["symbol"] == s) for s in ("KO", "PEP"))
    assert ko["id"] == rid and ko["cash"] == 100.0 and ko["hold_cash"] == 100.0 and acc["us_cash"] == 90_100.0
    assert pep["cash"] == 5_000.0 and pep["hold_cash"] == 50.0                        # 50 units x $1, the rule itself was in cash
    pt._ca_done.clear()                                                               # a restart on the same day
    assert pt._corporate_actions_pass(now=et(TUE, "09:00"), actions_override=acts) == 0
    again = json.load(open(os.path.join(pt._DATA_DIR, f"{DEV}.json")))
    assert again == acc


@needs_route
def test_a_devices_rules_count_as_activity(desk):
    assert pt._has_activity({"auto_rules": [started()]}) is True and pt._has_activity({"auto_rules": []}) is False
    start()
    fresh = pt.reset_account(pt.DeviceBody(device_id=DEV))
    assert fresh["success"] and pt.create_or_get_account(pt.DeviceBody(device_id=DEV))["auto_rules"] == []     # a reset clears them
