"""/api/moves: a code no feed knows is a 404 ("no such stock"), a failed source a 503. No network."""
import pytest

import stubs
stubs.stub()

from services import move_reasons as M  # noqa: E402


def test_unknown_code_is_404_and_a_failed_source_503(monkeypatch):
    pytest.importorskip("pydantic")             # the route's request body; CI installs only pytest and numpy
    from routers import move_reasons as R
    monkeypatch.setattr(M, "big_moves", lambda market, sym: (_ for _ in ()).throw(M.UnknownSymbol(sym)))
    with pytest.raises(R.HTTPException) as e:
        R.moves("cn", "999999")
    assert e.value.status_code == 404
    monkeypatch.setattr(M, "big_moves", lambda market, sym: (_ for _ in ()).throw(RuntimeError("down")))
    with pytest.raises(R.HTTPException) as e:
        R.moves("us", "AAPL")
    assert e.value.status_code == 503


def test_cn_prices_missing_ask_the_quote_feed(monkeypatch):
    class Resp:
        def __init__(self, text):
            self.content = text.encode("gbk")

        def json(self):
            return {"data": {"sh999999": {"day": []}}}
    asked = []
    monkeypatch.setattr(M.requests, "get", lambda url, **kw: asked.append(url) or Resp('v_pv_none_match="1";'))
    import sys
    import types
    fake = types.SimpleNamespace(get_stock_history=lambda *a, **k: None, sina_daily_closes=lambda *a, **k: {})
    monkeypatch.setitem(sys.modules, "services.stock_service", fake)
    with pytest.raises(M.UnknownSymbol):
        M._cn_closes("sh999999")
    assert asked[-1].endswith("q=sh999999,sz999999,bj999999")
    # a Beijing code is put under sh (_cn_code) where the feed does not know it; it is known under bj, so a missing
    # history is "not available right now" and never "no such stock"
    bj = 'v_bj920799="62~艾融软件~920799~28.76~28.58~28.75~47666";'
    monkeypatch.setattr(M.requests, "get", lambda url, **kw: Resp(bj if "bj920799" in url else 'v_pv_none_match="1";'))
    with pytest.raises(RuntimeError):
        M._cn_closes(M._cn_code("920799"))
    monkeypatch.setattr(M.requests, "get", lambda url, **kw: (_ for _ in ()).throw(OSError("offline")))
    with pytest.raises(RuntimeError):
        M._cn_closes("sh600519")
