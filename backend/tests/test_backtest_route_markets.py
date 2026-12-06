"""The back-test route for US / Hong Kong / Japan symbols: prices from services/price_history, market rules, cash
interest, the short option (routers/backtest.py). No network: the price loader and the rate table are replaced."""
import math

import pytest

import stubs
stubs.stub()

from routers import backtest  # noqa: E402
from services import price_history, rates  # noqa: E402


def _days(n):
    out, y, m, d = [], 2017, 1, 2
    while len(out) < n:
        out.append(f"{y}-{m:02d}-{d:02d}")
        d += 1
        if d > 28:
            d, m = 1, m + 1
            if m > 12:
                m, y = 1, y + 1
    return out


@pytest.fixture
def world(monkeypatch):
    n = 2600
    dates = _days(n)
    closes = [50 + 20 * math.sin(i / 90.0) + i * 0.03 for i in range(n)]
    asked = []

    def fake_closes(market, code, bars):
        asked.append((market, code, bars))
        if code == "NOPE":
            raise price_history.NoHistory(code)
        return {"dates": dates[-bars:], "closes": closes[-bars:], "source": "test", "total_return": market != "jp"}
    monkeypatch.setattr(price_history, "closes", fake_closes)
    monkeypatch.setattr(rates, "tbill_by_month", lambda: {"2017-01": 3.0})
    monkeypatch.setattr(backtest, "_cache", {})
    return asked


def test_us_ten_years_with_cash_interest(world):
    r = backtest.backtest("AAPL", "ma", "10y", 50, 200, "us", 0)
    assert world[0] == ("us", "AAPL", 2520 + 205) and ("us", "SPY", len(r["dates"]) + 30) in world
    assert len(r["dates"]) == 2600 - 205 and r["warmup_days"] == 205           # the feed is shorter than 10y + warm-up
    assert r["market"] == "us" and r["cash_rate"] == 3.0 and r["fee_pct"] == [0.1, 0.1] and r["total_return_prices"]
    assert r["benchmark_name_en"] == "S&P 500" and r["benchmark_return"] is not None and len(r["benchmark_equity"]) == len(r["dates"])
    assert r["hold_return"] is not None and len(r["hold_equity"]) == len(r["equity"]) and r["time_short"] == 0.0
    assert not r["short"] and r["borrow_pct"] is None


def test_short_option_is_us_crossover_only(world):
    long_only = backtest.backtest("AAPL", "ma", "5y", 20, 60, "us", 0)
    short = backtest.backtest("AAPL", "ma", "5y", 20, 60, "us", 1)
    assert short["short"] and short["borrow_pct"] == 1.0 and short["time_short"] > 0
    assert any(t["side"] == "short" for t in short["trades"]) and all(t["side"] == "long" for t in long_only["trades"])
    assert not backtest.backtest("AAPL", "rsi", "5y", 5, 20, "us", 1)["short"]           # not for other strategies
    assert not backtest.backtest("00700", "ma", "3y", 5, 20, "hk", 1)["short"]           # nor other markets


def test_hong_kong_and_japan_rules(world):
    hk = backtest.backtest("00700", "ma", "3y", 5, 20, "hk", 0)
    jp = backtest.backtest("7203", "boll", "2y", 5, 20, "jp", 0)
    assert hk["market"] == "hk" and hk["fee_pct"] == [0.2, 0.2] and hk["cash_rate"] is None and not hk["is_cn"]
    assert hk["benchmark_return"] is None and hk["benchmark_name"] is None and len(hk["dates"]) == 756
    assert jp["market"] == "jp" and jp["fee_pct"] == [0.1, 0.1] and not jp["total_return_prices"]
    assert ("hk", "00700", 756 + 25) in world and ("jp", "7203", 504 + 60) in world
    # without a market: digits are an A-share, letters a US ticker, as the old links expect
    assert backtest.backtest("600519", "ma", "1y")["market"] == "cn" and backtest.backtest("msft", "ma", "1y")["market"] == "us"


def test_bad_requests_and_missing_history(world):
    for args, code in ((("AAPL", "ma", "7y"), 400), (("AAPL", "magic", "1y"), 400), (("AAPL", "ma", "1y", 7, 9), 400),
                       (("NOPE", "ma", "1y", 5, 20, "us"), 404)):
        with pytest.raises(backtest.HTTPException) as e:
            backtest.backtest(*args)
        assert e.value.status_code == code
    g = backtest.ma_grid("AAPL", "10y", "us")
    assert len(g["cells"]) == 21 and g["market"] == "us" and g["bars"] == 2600 - 201


def test_rates_table():
    table = rates.parse("observation_date,TB3MS\n2024-01-01,5.22\n2024-02-01,5.24\n2024-03-01,.\n")
    assert table == {"2024-01": 5.22, "2024-02": 5.24}
    d = rates.daily_returns(["2023-12-29", "2024-01-02", "2024-02-01", "2024-06-03"], table)
    assert d[0] == d[1] and d[2] == d[3] > d[1] > 0                      # before the table: its first month; after: the latest
    assert abs((1 + d[1]) ** 252 - 1.0522) < 1e-9
    assert rates.daily_returns(["2024-01-02"], {}) == [0.0] and rates.average_annual(["2024-01-02"] * 5, table) == 5.22


def test_price_history_keeps_the_longest_answer(monkeypatch):
    calls = []

    def loader(code, bars):
        calls.append(bars)
        n = min(bars, 900)                                               # this feed has 900 days at most
        return {"dates": [f"d{i:04d}" for i in range(n)], "closes": [float(i + 1) for i in range(n)], "source": "t", "total_return": True}
    monkeypatch.setattr(price_history, "_cache", {})
    monkeypatch.setitem(price_history._LOADERS, "us", loader)
    a = price_history.closes("us", "X", 300)
    assert len(a["dates"]) == 300 and a["closes"][-1] == 300.0
    assert len(price_history.closes("us", "X", 200)["dates"]) == 200 and calls == [300]          # served from the cache
    assert len(price_history.closes("us", "X", 2000)["dates"]) == 900 and calls == [300, 2000]    # asked for more: fetched again
    assert len(price_history.closes("us", "X", 2500)["dates"]) == 900 and calls == [300, 2000]    # it has no more to give
    with pytest.raises(price_history.NoHistory):
        price_history.closes("xx", "X", 100)


def test_us_rules_read_the_quoted_closes(world, monkeypatch):
    plain = backtest.backtest("AAPL", "ma", "5y", 5, 20, "us", 0)
    assert plain["signal_prices"] == "same"                               # this feed has one series
    n = 2600
    dates = _days(n)
    paid = [50 * 1.0004 ** i for i in range(n)]                           # with dividends: a steady rise, never a cross
    quoted = [50 + 20 * math.sin(i / 90.0) for i in range(n)]             # what the chart shows: waves

    def both(market, code, bars):
        return {"dates": dates[-bars:], "closes": paid[-bars:], "signal_closes": quoted[-bars:], "source": "test", "total_return": True}
    monkeypatch.setattr(price_history, "closes", both)
    monkeypatch.setattr(backtest, "_cache", {})
    r = backtest.backtest("KO", "ma", "5y", 5, 20, "us", 0)
    assert r["signal_prices"] == "quoted" and r["total_trades"] >= 2      # the waves trade (two full waves in five years);
    monkeypatch.setattr(price_history, "closes", lambda m, c, b: {k: v for k, v in both(m, c, b).items() if k != "signal_closes"})
    monkeypatch.setattr(backtest, "_cache", {})
    assert backtest.backtest("KO", "ma", "5y", 5, 20, "us", 0)["total_trades"] == 0     # the rising series alone would not
    monkeypatch.setattr(price_history, "closes", both)
    monkeypatch.setattr(backtest, "_cache", {})
    assert all(t["pnl"] > 0 for t in r["trades"])                         # and every holding earned on the rising prices
    at = dict(zip(dates, zip(paid, quoted)))
    for t in r["trades"] + ([r["open_trade"]] if r["open_trade"] else []):    # a trade shows the prices of its two days as quoted
        assert t["buy_quote"] == round(at[t["buy_date"]][1], 4) and t["buy_price"] == round(at[t["buy_date"]][0], 4)
        if "sell_date" in t:
            assert t["sell_quote"] == round(at[t["sell_date"]][1], 4)
    assert all("buy_quote" not in t for t in plain["trades"])             # one series: its own prices are the quoted ones
    for strategy in ("rsi", "macd", "boll"):
        assert backtest.backtest("KO", strategy, "5y", 5, 20, "us", 0)["signal_prices"] == "quoted"
    grid = backtest.ma_grid("KO", "5y", "us")
    assert max(c["trades"] for c in grid["cells"]) >= 2


def test_price_history_cuts_the_quoted_closes_with_the_rest(monkeypatch):
    def loader(code, bars):
        return {"dates": [f"d{i:04d}" for i in range(500)], "closes": [float(i + 1) for i in range(500)],
                "signal_closes": [float(i) for i in range(500)], "source": "t", "total_return": True}
    monkeypatch.setattr(price_history, "_cache", {})
    monkeypatch.setitem(price_history._LOADERS, "us", loader)
    a = price_history.closes("us", "X", 100)
    assert len(a["signal_closes"]) == len(a["closes"]) == 100 and a["signal_closes"][-1] == 499.0 and a["closes"][-1] == 500.0
