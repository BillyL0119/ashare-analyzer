"""Japanese listings newer than the monthly JPX list (routers/global_stocks.py). Tencent carries no quote for them for
weeks while FT already has daily candles (669A, listed 2026-12-03, had 9 candles on 12-15 and no Tencent quote): the
quote is then the last daily candle, and the answer says so. A Tencent request that failed is not taken for "no
quote", and a code with no prices anywhere is not asked for again on every poll. No network."""
import pytest

import stubs
stubs.stub()

from routers import global_stocks as gs  # noqa: E402

DAYS = ["2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11",
        "2026-12-14", "2026-12-15"]
CANDLES = [{"date": d, "open": 270.0 - i, "high": 280.0 - i, "low": 260.0 - i, "close": 268.0 - i * 2.5,
            "volume": 1000 * (i + 1)} for i, d in enumerate(DAYS)]
# qt.gtimg.cn on 2026-12-16 for jp669A,jp672A,jp676A,jp7203: one line, Toyota's; the new codes are left out
TENCENT = ('v_jp7203="351~Toyota Motor Corp.~7203.T~3319~3429~3398~19850600~~~~~~~~~~~~~~~~~~~~~~~~2026-12-16 14:30:00'
           '~-110~-3.20793~3400~3306~~19850600~~~~~~~~~390920.4445~Toyota Motor Corp.~~4000~2686~~~~~~~~~~";\n')


class Resp:
    def __init__(self, text="", status=200):
        self.text, self.status_code, self.encoding = text, status, None

    def raise_for_status(self):
        if self.status_code != 200:
            raise RuntimeError(f"HTTP {self.status_code}")


@pytest.fixture
def jp(monkeypatch):
    """FT has candles for 669A and nothing for 672A; Tencent answers as captured unless told to fail."""
    state = {"tencent": "ok", "ft_asked": []}

    def get(url, **kw):
        assert url.startswith("https://qt.gtimg.cn/"), url
        if state["tencent"] == "down":
            raise ConnectionError("tencent down")
        return Resp(TENCENT)

    def ft(code, days):
        state["ft_asked"].append(code)
        return [dict(c) for c in CANDLES] if code == "669A" else []
    monkeypatch.setattr(gs.requests, "get", get)
    monkeypatch.setattr(gs, "_jp_history", ft)
    monkeypatch.setattr(gs, "_hist_cache", {})
    monkeypatch.setattr(gs, "_ft_names", {"669A": "M&A Loyal Advisory Co., Ltd.", "672A": ""})
    monkeypatch.setitem(gs._universe, "jp", [])
    return state


def test_tencent_leaves_new_codes_out_and_says_nothing_failed(jp):
    failed = []
    got = gs.tencent_quotes("jp", ["669A", "7203"], failed=failed)
    assert list(got) == ["7203"] and got["7203"]["price"] == 3319 and failed == []
    jp["tencent"] = "down"
    assert gs.tencent_quotes("jp", ["669A", "7203"], failed=failed) == {} and failed == ["669A", "7203"]


def test_the_last_daily_candle_stands_in_for_a_quote(jp):
    q = gs.quote_from_daily("jp", "669A")
    assert q["from_daily"] and q["time"] == "2026-12-15" and q["price"] == CANDLES[-1]["close"]
    assert q["prev_close"] == CANDLES[-2]["close"] and q["change"] == -2.5
    assert q["change_pct"] == round(-2.5 / CANDLES[-2]["close"] * 100, 2)
    assert q["week52_high"] == 280.0 and q["week52_low"] == 252.0 and q["name_en"] == "M&A Loyal Advisory Co., Ltd."
    assert q["market_cap"] is None and q["pe_ratio"] is None          # not known: left empty, not made up
    assert gs.quote_from_daily("jp", "672A") is None                  # no candles: no price at all


def test_a_code_with_no_prices_anywhere_is_asked_for_again_only_every_five_minutes(jp, monkeypatch):
    clock = [1_000_000.0]
    monkeypatch.setattr(gs.time, "time", lambda: clock[0])
    for _ in range(3):
        assert gs.history("jp", "672A") == []
    assert jp["ft_asked"] == ["672A"]
    clock[0] += 301
    for _ in range(3):
        assert gs.history("jp", "672A") == []
    assert jp["ft_asked"] == ["672A", "672A"]                         # the empty answer is kept again, not dropped


def test_realtime_route(jp):
    fastapi = pytest.importorskip("fastapi")                         # the route object: CI has only a stand-in
    if not hasattr(gs.jp_router, "routes"):
        pytest.skip("fastapi stand-in")
    realtime = next(r.endpoint for r in gs.jp_router.routes if r.path == "/stock/{symbol}/realtime")
    a = realtime("669A")
    assert a["price"] == CANDLES[-1]["close"] and a["from_daily"] is True and a["as_of"] == "2026-12-15"
    assert a["name"] == "M&A Loyal Advisory Co., Ltd." and isinstance(a["change"], float) and a["volume"] == 9000
    assert "from_daily" not in realtime("7203")                       # a live quote says nothing extra
    with pytest.raises(fastapi.HTTPException) as e:
        realtime("672A")
    assert e.value.status_code == 404                                 # nothing anywhere: the page stops asking
    jp["tencent"] = "down"
    with pytest.raises(fastapi.HTTPException) as e:
        realtime("669A")
    assert e.value.status_code == 503                                 # Tencent did not answer: no stand-in, ask again
