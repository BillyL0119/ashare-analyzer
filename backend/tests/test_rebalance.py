from services import rebalance as RB


def _ranking(n=10, keep=6):
    return [{"rank": i + 1, "ticker": f"S{i + 1}", "keep": i < keep, "top": i < 3, "name": f"Stock {i + 1}"} for i in range(n)]


PRICES = {f"S{i}": 10.0 * i for i in range(1, 11)}


def test_start_buys_top_n_in_equal_amounts():
    res = RB.plan(ranking=_ranking(), held={}, prices=PRICES, budget=3000, parts_in=5, parts_n=5, mode="start", n_names=3)
    buys = {r["ticker"]: r for r in res["rows"]}
    assert set(buys) == {"S1", "S2", "S3"}
    assert all(r["action"] == "buy_new" for r in buys.values())
    assert buys["S1"]["target_shares"] == 100 and buys["S2"]["target_shares"] == 50
    assert res["per_name"] == 1000 and 0 <= res["cash_after"] < 0.05       # fractions rounded down to 0.001 share


def test_trend_parts_scale_the_stock_money():
    res = RB.plan(ranking=_ranking(), held={}, prices=PRICES, budget=3000, parts_in=4, parts_n=5, mode="start", n_names=3)
    assert res["stock_money"] == 2400 and res["per_name"] == 800 and abs(res["cash_after"] - 600) < 0.05


def test_whole_shares_round_down_and_flag_names_out_of_reach():
    res = RB.plan(ranking=_ranking(), held={}, prices={"S1": 30.0, "S2": 700.0}, budget=1000, parts_in=1, parts_n=1,
                  mode="start", n_names=2, fractional=False)
    rows = {r["ticker"]: r for r in res["rows"]}
    assert rows["S1"]["target_shares"] == 16                      # floor(500 / 30)
    assert rows["S2"]["action"] == "cannot_afford"
    assert any(w["code"] == "cannot_afford" for w in res["warnings"])
    assert any(w["code"] == "fewer_names" for w in res["warnings"])
    assert {"code": "fewer_names", "n": 2} in res["warnings"]     # no estimate given: the plain warning


def test_the_fewer_names_warning_carries_the_desk_estimate_when_there_is_one():
    kw = dict(ranking=_ranking(), held={}, prices={"S1": 30.0, "S2": 70.0}, budget=1000, parts_in=1, parts_n=1, mode="start")
    assert {"code": "fewer_names", "n": 2, "gap": 6} in RB.plan(**kw, n_names=2, fewer_gap=6)["warnings"]
    assert {"code": "fewer_names", "n": 2} in RB.plan(**kw, n_names=2, fewer_gap=0)["warnings"]
    assert not any(w["code"] == "fewer_names" for w in RB.plan(**kw, n_names=50, fewer_gap=6)["warnings"])


def test_review_keeps_top30_sells_the_rest_and_fills_from_the_top():
    # held: S5 (still in top 30%), S9 (dropped out), X (no longer in the ranking at all)
    prices = {**PRICES, "X": 20.0}
    held = {"S5": 20, "S9": 10, "X": 5}
    res = RB.plan(ranking=_ranking(), held=held, prices=prices, budget=3000, parts_in=1, parts_n=1, mode="review", n_names=3)
    rows = {r["ticker"]: r for r in res["rows"]}
    assert rows["S9"]["action"] == "sell_all" and rows["S9"]["reason"] == "dropped"
    assert rows["X"]["action"] == "sell_all" and rows["X"]["reason"] == "unranked"
    assert rows["S5"]["reason"] == "kept"
    assert {t for t, r in rows.items() if r["action"] == "buy_new"} == {"S1", "S2"}
    assert rows["S5"]["target_shares"] == 20                        # 1000 / 50: already there, so hold
    assert rows["S5"]["action"] == "hold"


def test_between_reviews_only_the_trend_share_changes():
    held = {"S1": 50, "S9": 10}                                      # values 500 and 900
    res = RB.plan(ranking=_ranking(), held=held, prices=PRICES, budget=1400, parts_in=4, parts_n=5, mode="between", n_names=50)
    rows = {r["ticker"]: r for r in res["rows"]}
    assert rows["S9"]["reason"] == "dropped_wait"                    # sold only at the next review
    assert rows["S9"]["action"] == "trim" and rows["S9"]["target_shares"] == 8.0
    assert rows["S1"]["target_shares"] == 40.0                       # same 0.8 factor, no swap
    assert not any(r["action"] in ("buy_new", "sell_all") for r in res["rows"])


def test_small_differences_are_not_traded():
    held = {"S1": 10.1, "S2": 5}                                     # 101 and 100 against 100 each
    res = RB.plan(ranking=_ranking(), held=held, prices=PRICES, budget=201, parts_in=1, parts_n=1, mode="between")
    assert all(r["action"] == "hold" for r in res["rows"]) and res["trades"] == 0


def test_missing_price_is_reported_not_traded():
    res = RB.plan(ranking=_ranking(), held={}, prices={"S1": 10.0}, budget=200, parts_in=1, parts_n=1, mode="start", n_names=2)
    rows = {r["ticker"]: r for r in res["rows"]}
    assert rows["S2"]["action"] == "no_price"
    assert any(w["code"] == "no_price" for w in res["warnings"])


def test_parts_now_reads_checked_days_and_lists_changes():
    split = {"parts_n": 3, "parts": [{"part": 0, "last_invested": True}, {"part": 1, "last_invested": True},
                                     {"part": 2, "last_invested": False}]}
    live = {"parts": [{"part": 0, "invested": False, "changes": True, "trade_on": "2026-12-01"}, {"part": 1}, {"part": 2}]}
    t = RB.parts_now(split, live)
    assert t["parts_in"] == 1 and t["parts_n"] == 3
    assert t["pending"] == [{"part": 0, "to": "cash", "trade_on": "2026-12-01", "close_call": False}]


def test_choose_mode():
    assert RB.choose_mode(False, None) == "start"
    assert RB.choose_mode(True, 30) == "between"
    assert RB.choose_mode(True, 91) == "review"
    assert RB.choose_mode(True, 30, force_review=True) == "review"


def test_new_money_between_reviews_skips_names_leaving_at_the_next_review():
    held = {"S1": 10, "S9": 10}                                      # S1 kept (100), S9 dropped (900)
    res = RB.plan(ranking=_ranking(), held=held, prices=PRICES, budget=2000, parts_in=1, parts_n=1, mode="between")
    rows = {r["ticker"]: r for r in res["rows"]}
    assert rows["S9"]["action"] == "hold"
    assert rows["S1"]["action"] == "add" and rows["S1"]["target_shares"] == 110.0     # (2000 - 900) / 10


def test_whole_only_tickers_and_conversion_fee():
    res = RB.plan(ranking=_ranking(), held={}, prices={"S1": 30.0, "S2": 40.0}, budget=1000, parts_in=1, parts_n=1,
                  mode="start", n_names=2, whole_only=["s2"], fx_pct=1.5)
    rows = {r["ticker"]: r for r in res["rows"]}
    assert rows["S1"]["target_shares"] == 16.666 and not rows["S1"]["whole_only"]      # fraction allowed
    assert rows["S2"]["target_shares"] == 12 and rows["S2"]["whole_only"]              # floor(500 / 40)
    assert res["fx"] == {"pct": 1.5, "cost": round(res["buys"] * 0.015, 2)}
    assert RB.plan(ranking=_ranking(), held={}, prices=PRICES, budget=100, parts_in=1, parts_n=1, mode="start",
                   n_names=1)["fx"] is None
