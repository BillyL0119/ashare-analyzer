"""Hong Kong / Japan price routes when the history source fails (routers/global_stocks.py). A failed source is not "no
prices": nothing is kept for it, the next request asks again, an older copy is used if there is one, and the routes
answer 503, so the page keeps its error with Retry and goes on polling the quote. No prices means the source answered
with none and Tencent has no quote either; an empty answer for a code Tencent quotes is the source's failure too. Only
a code with no prices that is a real listing, too new for any, carries code "no_prices" on its 404 (the page then says
so, without a Retry); a delisted or unknown code gets the plain 404. No network."""
import json

import pytest

import stubs
stubs.stub()

from routers import global_stocks as gs  # noqa: E402

CANDLES = [{"date": f"2026-12-{d:02d}", "open": 340.0, "high": 345.0, "low": 338.0, "close": 300.0 + d, "volume": 1000}
           for d in (10, 11, 14, 15, 16)]
# what FT's search knows on 2026-12-16: the new listings, not the delisted Toshiba (6502) or the TOPIX ETF (1306)
FT_NAMES = {"672A": "Ginza Corporation", "669A": "M&A Loyal Advisory Co., Ltd.", "7203": "Toyota Motor Corp"}
# FT's chart API for 672A on 2026-12-16 (shortened)
FT_400 = {"Status": 0, "StatusString": "Unable to successfully retrieve any valid price or event data for XID: "
                                       "1128635482 . Error Message:  (For Price Errors, look up MDF Status Codes ...)",
          "MDFStatusDetail": ""}


class Resp:
    def __init__(self, status=200, payload=None):
        self.status_code, self._payload = status, payload
        self.text = json.dumps(payload) if payload is not None else ""

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def body(resp):
    """The JSON of a JSONResponse (fastapi's renders it into .body; the CI stand-in keeps .content)."""
    return json.loads(resp.body) if hasattr(resp, "body") else resp.content


class Routes:
    """APIRouter stand-in that keeps each endpoint by its path, so the routes are called as they are, with fastapi or
    with CI's stand-in for it."""
    def __init__(self, *a, **kw):
        self.by_path = {}

    def get(self, path, **kw):
        def keep(fn):
            self.by_path[path] = fn
            return fn
        return keep


def routes(monkeypatch, market):
    monkeypatch.setattr(gs, "APIRouter", Routes)
    return gs.make_router(market).by_path


@pytest.fixture
def src(monkeypatch):
    """Both history sources, told to fail or to answer with the candles set here. Tencent quotes the codes in
    "quoted" (none by default: the new listings have no quote) and fails while "tencent_down"."""
    state = {"down": False, "asked": [], "candles": {}, "quoted": set(), "tencent_down": False}

    def fetch(code, days):
        state["asked"].append(code)
        if state["down"]:
            raise ConnectionError("read timed out")
        return [dict(c) for c in state["candles"].get(code, [])]

    def quotes(market, codes, timeout=6, failed=None):
        if state["tencent_down"]:
            if failed is not None:
                failed.extend(codes)
            return {}
        return {c: {"code": c, "price": 342.4, "time": ""} for c in codes if c in state["quoted"]}

    monkeypatch.setattr(gs, "_hk_history", fetch)
    monkeypatch.setattr(gs, "_jp_history", fetch)
    monkeypatch.setattr(gs, "tencent_quotes", quotes)
    monkeypatch.setattr(gs, "_hist_cache", {})
    monkeypatch.setattr(gs, "_ft_name_for", lambda code: FT_NAMES.get(code, ""))
    monkeypatch.setitem(gs._universe, "hk", [{"code": "00700"}, {"code": "02800"}, {"code": "02999"}])
    monkeypatch.setitem(gs._universe, "jp", [{"code": "7203"}, {"code": "1306"}])
    return state


@pytest.fixture
def clock(monkeypatch):
    now = [1_000_000.0]
    monkeypatch.setattr(gs.time, "time", lambda: now[0])
    return now


def test_a_failed_source_is_not_kept_and_is_asked_again(src, clock):
    src["candles"]["00700"] = CANDLES
    src["down"] = True
    assert gs.history("hk", "00700") == []                          # the other callers still get a list
    with pytest.raises(gs.HistoryUnavailable):
        gs.history("hk", "00700", strict=True)
    assert ("hk", "00700") not in gs._hist_cache                    # not five minutes of "no data"
    src["down"] = False
    assert gs.history("hk", "00700", strict=True) == CANDLES        # back as soon as the source is
    assert src["asked"] == ["00700"] * 3


def test_an_outage_answers_with_the_last_copy_kept(src, clock):
    src["candles"]["7203"] = CANDLES
    assert gs.history("jp", "7203", strict=True) == CANDLES
    clock[0] += gs._HIST_TTL + 1
    src["down"] = True
    assert gs.history("jp", "7203", strict=True) == CANDLES         # older, but prices: not an error


def test_no_prices_anywhere_is_kept_for_five_minutes(src, clock):
    for _ in range(3):
        assert gs.history("jp", "672A", strict=True) == []
    assert src["asked"] == ["672A"]
    clock[0] += 301
    assert gs.history("jp", "672A", strict=True) == [] and src["asked"] == ["672A", "672A"]


def test_an_empty_answer_for_a_code_tencent_quotes_is_a_failure(src, clock):
    """Tencent's K-line answering with no rows for Tencent (00700), say while one of its two feeds is down: 00700
    trades, so this is the source's fault, not a stock with no prices (and not a new listing)."""
    src["quoted"].add("00700")
    assert gs.history("hk", "00700") == []
    with pytest.raises(gs.HistoryUnavailable):
        gs.history("hk", "00700", strict=True)
    assert ("hk", "00700") not in gs._hist_cache
    src["quoted"].clear()
    src["tencent_down"] = True                                      # and when Tencent cannot be asked, it cannot be told
    with pytest.raises(gs.HistoryUnavailable):
        gs.history("hk", "00700", strict=True)
    assert ("hk", "00700") not in gs._hist_cache
    src["tencent_down"] = False
    src["candles"]["00700"] = CANDLES
    assert gs.history("hk", "00700", strict=True) == CANDLES and len(src["asked"]) == 4


def test_the_routes_answer_503_for_an_outage(src):
    src["down"] = True
    with pytest.raises(gs.HTTPException) as e:
        gs._route_history("hk", "00700")
    assert e.value.status_code == 503
    with pytest.raises(gs.HistoryUnavailable):                      # the quote route answers 503 too (below)
        gs.quote_from_daily("jp", "669A")


@pytest.mark.parametrize("market, code, new", [
    ("hk", "02999", True),      # on HKEX's daily list, no trades yet
    ("hk", "99999", False),     # no exchange lists it
    ("jp", "672A", True),       # FT lists it, the monthly JPX list does not yet
    ("jp", "6502", False),      # delisted: on neither
    ("jp", "1306", False),      # on the JPX list since 2001, the sources just do not carry it
    ("jp", "0001", False),
])
def test_only_a_listing_too_new_for_prices_is_called_one(src, market, code, new):
    r = gs._no_data_404(market, code)
    assert r.status_code == 404
    assert body(r) == {"detail": f"No data found for {code}", **({"code": "no_prices"} if new else {})}


def test_no_new_listing_while_the_exchange_list_is_not_loaded(src, monkeypatch):
    monkeypatch.setitem(gs._universe, "jp", [])
    monkeypatch.setitem(gs._universe, "hk", [])
    assert "code" not in body(gs._no_data_404("jp", "672A")) and "code" not in body(gs._no_data_404("hk", "02999"))


def test_ft_says_no_prices_yet_with_a_400_and_anything_else_is_a_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(gs, "_ft_xid", {"672A": "1128635482", "7203": "123", "9984": "456"})
    monkeypatch.setattr(gs, "_FT_XID_PATH", str(tmp_path / "ft_xid.json"))
    answers = {"1128635482": Resp(400, FT_400),
               "123": Resp(503, {"message": "Service Unavailable"}),
               "456": Resp(400, {"Status": 0, "StatusString": "Invalid request"})}
    monkeypatch.setattr(gs.requests, "post", lambda url, json=None, **kw: answers[json["elements"][0]["Symbol"]])
    assert gs._jp_history("672A", 1100) == []
    for code in ("7203", "9984"):                                   # an error, or a 400 that says something else
        with pytest.raises(RuntimeError):
            gs._jp_history(code, 1100)
    monkeypatch.setattr(gs.requests, "get", lambda url, **kw: Resp(502))
    with pytest.raises(RuntimeError):
        gs._jp_history("6502", 1100)                                # FT's search failed: not "FT has no such code"
    monkeypatch.setattr(gs.requests, "get", lambda url, **kw: Resp(200, {"data": {"security": []}}))
    assert gs._jp_history("6502", 1100) == []                       # it answered: it has no such code


def test_stock_routes(src, monkeypatch):
    r = routes(monkeypatch, "hk")
    stock, hist = r["/stock/{symbol}"], r["/stock/{symbol}/history"]
    src["down"] = True
    for route in (stock, hist):
        with pytest.raises(gs.HTTPException) as e:
            route("00700")
        assert e.value.status_code == 503 and e.value.detail == "History source unavailable"
    src["down"] = False
    src["quoted"].add("00700")                                      # the source answers empty for a stock that trades
    with pytest.raises(gs.HTTPException) as e:
        stock("00700")
    assert e.value.status_code == 503
    assert body(stock("02999")) == {"detail": "No data found for 02999", "code": "no_prices"}
    assert body(hist("02999")) == {"detail": "No data found for 02999", "code": "no_prices"}
    assert body(stock("99999")) == {"detail": "No data found for 99999"}
    src["candles"]["00700"] = CANDLES                               # the source is back: prices at once
    assert hist("00700", count=2)["data"] == CANDLES[-2:]


def test_realtime_route_keeps_the_page_polling_through_an_outage(src, monkeypatch):
    realtime = routes(monkeypatch, "jp")["/stock/{symbol}/realtime"]
    src["down"] = True                                              # Tencent answered (no quote), FT did not
    with pytest.raises(gs.HTTPException) as e:
        realtime("669A")
    assert e.value.status_code == 503                               # a 404 would stop the page asking
    src["down"] = False
    with pytest.raises(gs.HTTPException) as e:
        realtime("6502")
    assert e.value.status_code == 404
    src["candles"]["669A"] = CANDLES
    a = realtime("669A")
    assert a["from_daily"] is True and a["as_of"] == "2026-12-16" and a["price"] == CANDLES[-1]["close"]
