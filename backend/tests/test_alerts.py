"""Account watchlist, price alerts, earnings reminders and browser push (services/alerts.py, webpush.py, routers/me.py)."""
import json
from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("cryptography")
from cryptography.hazmat.primitives import hashes  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature  # noqa: E402

from services import alerts, user_data, webpush  # noqa: E402

UTC = timezone.utc
US_OPEN = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)        # Tuesday 10:00 in New York
SUB = {"endpoint": "https://fcm.googleapis.com/fcm/send/abc123",
       "keys": {"p256dh": "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
                "auth": "BTBZMqHH6r4Tts7J_aSIgg"}}


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    user_data.set_dir(str(tmp_path / "accounts"))
    monkeypatch.setattr(webpush, "_DIR", str(tmp_path / "push"))
    monkeypatch.setattr(webpush, "_KEY_PATH", str(tmp_path / "push" / "vapid.json"))
    monkeypatch.setattr(webpush, "_key", None)
    monkeypatch.setattr(webpush, "_jwt_cache", {})
    monkeypatch.setattr(alerts, "_ma_memo", {"day": None, "series": {}, "events": {}, "tries": {}, "tried_at": {}})
    sent = []
    monkeypatch.setattr(webpush, "send", lambda sub, msg, **kw: sent.append((sub["endpoint"], msg)) or "ok")
    yield sent


# ── Push encryption and signing ──────────────────────────────────────────────

def test_encryption_matches_rfc8291_example():
    sender = ec.derive_private_key(int.from_bytes(webpush.unb64u("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"),
                                   ec.SECP256R1())
    out = webpush.encrypt(b"When I grow up, I want to be a watermelon", SUB["keys"]["p256dh"], SUB["keys"]["auth"],
                          salt=webpush.unb64u("DGv6ra1nlYgDCS1FRnbzlw"), sender=sender)
    assert webpush.b64u(out) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27ml"
        "mlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPT"
        "pK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")


def test_vapid_header_is_a_valid_es256_jwt(tmp_path):
    h = webpush.vapid_header("https://fcm.googleapis.com/fcm/send/abc")
    t, k = h[len("vapid t="):].split(", k=")
    head, claims, sig = t.split(".")
    assert json.loads(webpush.unb64u(claims)) | {"exp": 0} == {"aud": "https://fcm.googleapis.com", "exp": 0,
                                                              "sub": webpush.SUBJECT}
    pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), webpush.unb64u(k))
    raw = webpush.unb64u(sig)
    pub.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
               f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))
    # the key is kept: a second process (or a restart) reads the same one
    first = webpush.public_key()
    webpush._key = None
    assert webpush.public_key() == first == k
    assert (tmp_path / "push" / "vapid.json").stat().st_mode & 0o077 == 0


def test_only_push_service_endpoints_are_accepted():
    ok = ["https://fcm.googleapis.com/fcm/send/x", "https://updates.push.services.mozilla.com/wpush/v2/x",
          "https://web.push.apple.com/QG", "https://wns2-par02p.notify.windows.com/w/?token=x"]
    bad = ["http://fcm.googleapis.com/x", "https://fcm.googleapis.com.evil.com/x", "https://127.0.0.1/x",
           "https://user:pw@fcm.googleapis.com/x", "https://fcm.googleapis.com:8443/x", "https://evilnotify.windows.com/x",
           "https://example.com/", "javascript:alert(1)", None]
    assert all(webpush.allowed_endpoint(u) for u in ok)
    assert not any(webpush.allowed_endpoint(u) for u in bad)
    assert webpush.clean_subscription(SUB) == SUB
    assert webpush.clean_subscription({**SUB, "keys": {"p256dh": "AAAA", "auth": SUB["keys"]["auth"]}}) is None
    assert webpush.clean_subscription({**SUB, "endpoint": "https://example.com/push"}) is None


# ── Watchlists and alerts ────────────────────────────────────────────────────

def test_clean_watchlist():
    items = [{"code": "aapl", "name": "Apple", "market": "us"}, {"code": "AAPL", "name": "dup", "market": "us"},
             {"code": "600519", "name": "贵州茅台"}, {"code": "700", "name": "腾讯", "market": "hk"},
             {"code": "7203", "market": "jp"}, {"code": "<script>", "market": "us"}, "junk", {"code": "BRK.B", "market": "us"}]
    assert alerts.clean_watchlist(items) == [
        {"code": "AAPL", "name": "Apple", "market": "us"}, {"code": "600519", "name": "贵州茅台", "market": "cn"},
        {"code": "00700", "name": "腾讯", "market": "hk"}, {"code": "7203", "name": "7203", "market": "jp"},
        {"code": "BRK.B", "name": "BRK.B", "market": "us"}]
    assert len(alerts.clean_watchlist([{"code": f"{i:06d}"} for i in range(300)])) == alerts.MAX_WATCH


def test_new_alert_direction_and_checks():
    a = alerts.new_alert({"market": "us", "code": "AAPL", "kind": "price", "value": 250}, live_price=230)
    assert (a["kind"], a["value"], a["ref"], a["active"]) == ("above", 250, 230, True)
    b = alerts.new_alert({"market": "us", "code": "AAPL", "kind": "price", "value": 200, "ref": 230}, live_price=None)
    assert b["kind"] == "below"
    for body, price, code in [
        ({"market": "us", "code": "AAPL", "kind": "price", "value": 230.05}, 230, "at_price"),
        ({"market": "us", "code": "AAPL", "kind": "price", "value": 9000}, 230, "too_far"),
        ({"market": "us", "code": "AAPL", "kind": "price", "value": 250}, None, "no_price"),
        ({"market": "us", "code": "AAPL", "kind": "move", "value": 0.5}, None, "bad_value"),
        ({"market": "xx", "code": "AAPL", "kind": "move", "value": 5}, None, "bad_stock"),
        ({"market": "cn", "code": "AAPL", "kind": "move", "value": 5}, None, "bad_stock"),
    ]:
        with pytest.raises(alerts.AlertError) as e:
            alerts.new_alert(body, live_price=price)
        assert e.value.code == code
    doc = {}
    alerts.add_alert(doc, a)
    with pytest.raises(alerts.AlertError):
        alerts.add_alert(doc, dict(a, id="other"))          # the same alert twice


def test_price_alert_fires_once_and_move_alert_once_a_day():
    up = alerts.new_alert({"market": "us", "code": "AAPL", "kind": "price", "value": 250}, live_price=230)
    move = alerts.new_alert({"market": "us", "code": "AAPL", "kind": "move", "value": 5}, None)
    q = {"price": 251.2, "pct": 5.4, "day": "2026-12-01"}
    assert alerts.triggered(up, q) and alerts.triggered(move, q)
    n = alerts.fire(up, q, US_OPEN)
    assert (n["kind"], n["price"], up["active"]) == ("above", 251.2, False)
    assert not alerts.triggered(up, {**q, "price": 260})
    alerts.fire(move, q, US_OPEN)
    assert move["active"] and not alerts.triggered(move, {**q, "pct": 6})                  # same day: once
    assert alerts.triggered(move, {**q, "pct": -7.0, "day": "2026-12-02"})                # next day: again
    assert not alerts.triggered(move, {**q, "pct": 2.0, "day": "2026-12-02"})
    assert alerts.quote_day("20261201150003") == alerts.quote_day("2026/12/01 16:08:00") == "2026-12-01"


def test_check_prices_only_in_trading_hours_and_notifies(store):
    uid = "0123456789abcdef"
    up = alerts.new_alert({"market": "us", "code": "AAPL", "kind": "price", "value": 250}, live_price=230)
    hk = alerts.new_alert({"market": "hk", "code": "00700", "kind": "move", "value": 3}, None)
    user_data.update(uid, lambda d: (alerts.add_alert(d, up), alerts.add_alert(d, hk), alerts.add_push(d, SUB),
                                     d.__setitem__("lang", "zh")))
    asked = []

    def quotes(m, codes):
        asked.append((m, sorted(codes)))
        return {"AAPL": {"price": 252.0, "pct": 1.2, "day": "2026-12-01"}} if m == "us" else {}
    sat = datetime(2026, 12, 5, 15, 0, tzinfo=UTC)
    assert alerts.check_prices(sat, quotes) == 0 and asked == []                        # weekend: nothing asked
    assert alerts.check_prices(US_OPEN, quotes) == 1
    assert asked == [("us", ["AAPL"])]                                                   # Hong Kong is closed then
    doc = user_data.read(uid)
    assert doc["inbox"][0]["kind"] == "above" and alerts.unread(doc) == 1
    assert store == [(SUB["endpoint"], {"title": "AAPL 涨到了 $252.00", "body": "你设的提醒：涨到 $250.00。今天 +1.20%。",
                                        "url": "/stock/us/AAPL", "tag": "above-us-AAPL"})]
    assert alerts.check_prices(US_OPEN, quotes) == 0                                     # fired once only


# ── Moving-average alerts ────────────────────────────────────────────────────

def ET(day, hour, minute=0):
    """New York wall time in December (UTC-5) as a UTC datetime."""
    return datetime(2026, 12, day, tzinfo=UTC) + timedelta(hours=hour + 5, minutes=minute)


def sessions_before(day: str, closes: list) -> list:
    """History rows whose last one is the session before `day`, one per trading day."""
    from services import us_calendar
    out, d = [], us_calendar.prev_trading_day(day)
    for c in reversed(closes):
        out.append({"date": d.isoformat(), "close": c})
        d = us_calendar.prev_trading_day(d)
    return out[::-1]


def test_sessions_for_moving_average_alerts():
    iso = lambda d: d.isoformat() if d else None                                        # noqa: E731
    assert iso(alerts.closed_session(ET(1, 10))) == "2026-11-30"       # Tuesday morning: Monday is the last close
    assert iso(alerts.closed_session(ET(1, 16, 5))) == "2026-12-01"
    assert alerts.ma_session(ET(1, 10)) is None                        # the market is open
    assert alerts.ma_session(ET(1, 16, 5)) is None                     # just closed: the closing print may still move
    assert iso(alerts.ma_session(ET(1, 16, 10))) == "2026-12-01"
    assert iso(alerts.ma_session(ET(2, 8))) == "2026-12-01"            # before the next open: still Tuesday's close
    assert iso(alerts.ma_session(ET(5, 12))) == iso(alerts.closed_session(ET(5, 12))) == "2026-12-04"    # Saturday
    assert iso(alerts.ma_session(ET(25, 12))) == "2026-12-24"          # Christmas Day
    assert iso(alerts.ma_session(datetime(2026, 11, 30, 13, 0, tzinfo=UTC))) == "2026-11-27"   # Monday 8:00, after Thanksgiving week


def test_new_moving_average_alert():
    a = alerts.new_alert({"market": "us", "code": "aapl", "kind": "ma", "value": 50}, now=ET(1, 10))
    assert (a["kind"], a["value"], a["active"], a["last_day"]) == ("ma", 50, True, "2026-11-30")
    late = alerts.new_alert({"market": "us", "code": "AAPL", "kind": "ma", "value": 200}, now=ET(1, 16, 30))
    assert late["last_day"] == "2026-12-01"                            # that close was made before the alert was
    c = alerts.new_alert({"market": "us", "code": "AAPL", "kind": "cross", "value": 7}, now=ET(1, 10))
    assert (c["kind"], c["value"]) == ("cross", None)
    for body, code in [
        ({"market": "us", "code": "AAPL", "kind": "ma", "value": 20}, "bad_value"),
        ({"market": "us", "code": "AAPL", "kind": "ma"}, "bad_value"),
        ({"market": "cn", "code": "600519", "kind": "ma", "value": 50}, "us_only"),
        ({"market": "hk", "code": "00700", "kind": "cross"}, "us_only"),
    ]:
        with pytest.raises(alerts.AlertError) as e:
            alerts.new_alert(body, now=ET(1, 10))
        assert e.value.code == code
    doc = {}
    alerts.add_alert(doc, a)
    alerts.add_alert(doc, late)                                        # another average: a different alert
    alerts.add_alert(doc, c)
    with pytest.raises(alerts.AlertError):
        alerts.add_alert(doc, dict(c, id="other"))
    assert not alerts.triggered(a, {"price": 1.0, "pct": 9.0, "day": "2026-12-01"})    # live quotes never fire it


NO_SPLITS = lambda sym: []                                                              # noqa: E731


def test_session_closes_must_fit_together():
    day = "2026-12-01"
    hist = lambda sym: sessions_before(day, [100.0] * 59 + [99.0])                      # noqa: E731
    q = {"price": 101.0, "prev_close": 99.0, "day": day}
    dates, closes = alerts.session_closes("AAPL", day, q, hist)
    assert closes[-2:] == [99.0, 101.0] and len(closes) == len(dates) == 61
    assert dates[-2:] == ["2026-11-30", day] and dates == sorted(set(dates))
    assert alerts.session_closes("AAPL", day, {**q, "day": "2026-11-30"}, hist) is None     # the quote is not that close
    assert alerts.session_closes("AAPL", day, {**q, "prev_close": None}, hist) is None
    assert alerts.session_closes("AAPL", day, None, hist) is None
    assert alerts.session_closes("AAPL", day, q, lambda sym: []) is None
    # a 4-for-1 split the history does not show yet: its last close is four times the quote's previous close
    assert alerts.session_closes("AAPL", day, {"price": 25.3, "prev_close": 24.75, "day": day}, hist) is None
    # a history that stops a session early
    assert alerts.session_closes("AAPL", day, q, lambda sym: sessions_before("2026-11-30", [100.0] * 60)) is None
    # today's own bar already in the history is not counted twice
    with_today = lambda sym: hist(sym) + [{"date": day, "close": 101.0}]                    # noqa: E731
    assert alerts.session_closes("AAPL", day, q, with_today) == (dates, closes)
    long = alerts.session_closes("AAPL", day, q, lambda sym: sessions_before(day, [100.0] * 999 + [99.0]))
    assert len(long[0]) == len(long[1]) == alerts.MA_CLOSES
    # days without a usable close are left out, as on the chart
    holes = lambda sym: [{"date": "2020-01-02", "close": None}, {"date": "2020-01-03", "close": 0}] + hist(sym)   # noqa: E731
    assert alerts.session_closes("AAPL", day, q, holes) == (dates, closes)


def test_a_recent_split_must_have_reached_the_history():
    day = "2026-12-03"
    # 4-for-1 on Tuesday 12-01. Rewritten: every close is per new share. Not rewritten: the old ones are four times as high
    rewritten = sessions_before(day, [25.0] * 58 + [25.2, 25.4])
    stale = sessions_before(day, [100.0] * 58 + [25.2, 25.4])
    split = [{"date": "2026-12-01", "ratio": 4.0}]
    assert alerts.history_rewritten(rewritten, split) and not alerts.history_rewritten(stale, split)
    assert alerts.history_rewritten(stale, []) and alerts.history_rewritten(stale, None)
    assert alerts.history_rewritten(stale, [{"date": "2026-12-01", "ratio": None}, {"date": None, "ratio": 4.0}])
    # a 1-for-10 reverse split left in: the close jumps tenfold
    reverse = [{"date": "2026-12-01", "ratio": 0.1}]
    assert not alerts.history_rewritten(sessions_before(day, [2.0] * 58 + [20.5, 20.1]), reverse)
    assert alerts.history_rewritten(sessions_before(day, [20.0] * 58 + [20.5, 20.1]), reverse)
    # an old split is not looked at: by then the history has long been rewritten, and a real move is a real move
    old = [{"date": stale[20]["date"], "ratio": 4.0}]
    assert alerts.history_rewritten(stale, old)
    # a real fall of 20% on the day of a rewritten 4-for-1 split is still nearer to "no jump" than to a quarter
    fell = sessions_before(day, [25.0] * 58 + [20.0, 20.2])
    assert alerts.history_rewritten(fell, split)
    q = {"price": 25.5, "prev_close": 25.4, "day": day}
    assert alerts.session_closes("X", day, q, lambda sym: stale, lambda sym: split) is None
    assert alerts.session_closes("X", day, q, lambda sym: rewritten, lambda sym: split) is not None
    assert alerts.session_closes("X", day, q, lambda sym: stale, NO_SPLITS) is not None      # nothing known: judged


def test_moving_average_alert_is_judged_once_after_the_close(store):
    kid, sis = "0123456789abcdef", "fedcba9876543210"
    made = alerts.new_alert({"market": "us", "code": "AAPL", "kind": "ma", "value": 50}, now=ET(1, 10))
    short = alerts.new_alert({"market": "us", "code": "NEWCO", "kind": "cross"}, now=ET(1, 10))
    user_data.update(kid, lambda d: (alerts.add_alert(d, made), alerts.add_alert(d, short), alerts.add_push(d, SUB),
                                     d.__setitem__("lang", "zh")))
    past = {"AAPL": [100.0] * 59 + [99.0], "NEWCO": [10.0] * 30}        # AAPL closed under its average on Monday
    asked = []

    def history(sym):
        return sessions_before(history.day, past[sym])

    def quotes(symbols):
        asked.append(sorted(symbols))
        return {s: {"price": quotes.price[s], "prev_close": past[s][-1], "day": history.day} for s in symbols}

    history.day, quotes.price = "2026-12-01", {"AAPL": 101.0, "NEWCO": 10.5}
    assert alerts.check_prices(ET(1, 10), lambda m, codes: asked.append(codes) or {}) == 0 and asked == []
    assert alerts.check_ma(ET(1, 10), quotes, history, NO_SPLITS) == 0 and asked == []            # the market is open
    assert alerts.check_ma(ET(1, 16, 5), quotes, history, NO_SPLITS) == 0 and asked == []         # closed five minutes ago
    assert alerts.check_ma(ET(1, 16, 12), quotes, history, NO_SPLITS) == 1
    assert asked == [["AAPL", "NEWCO"]]
    doc = user_data.read(kid)
    note = doc["inbox"][0]
    assert (note["kind"], note["dir"], note["value"], note["price"], note["ma"], note["day"]) == \
        ("ma", "up", 50, 101.0, 100.0, "2026-12-01")
    assert store == [(SUB["endpoint"], {
        "title": "AAPL 收盘站上 50 日均线", "body": "收盘 $101.00，50 日均线 $100.00。你设的提醒：收盘价穿过 50 日均线。",
        "url": "/stock/us/AAPL?chart=k", "tag": "ma50-us-AAPL"})]
    kept = {a["code"]: a for a in doc["alerts"]}
    assert kept["AAPL"]["active"] and kept["AAPL"]["last_day"] == "2026-12-01" and kept["AAPL"]["fired_price"] == 101.0
    assert kept["NEWCO"]["last_day"] == "2026-12-01" and "fired" not in kept["NEWCO"]  # judged: too young to cross
    assert alerts.check_ma(ET(1, 16, 14), quotes, history, NO_SPLITS) == 0 and len(asked) == 1    # nothing left to judge

    # the sister sets the same alert that evening: Tuesday's close was made before her alert was
    hers = alerts.new_alert({"market": "us", "code": "AAPL", "kind": "ma", "value": 50}, now=ET(1, 19))
    user_data.update(sis, lambda d: alerts.add_alert(d, hers))
    assert alerts.check_ma(ET(1, 19, 2), quotes, history, NO_SPLITS) == 0 and user_data.read(sis).get("inbox") is None

    # Wednesday: still above the line, nothing to say. Thursday: the close falls through it, both hear
    past["AAPL"].append(101.0); past["NEWCO"].append(10.5)
    history.day, quotes.price = "2026-12-02", {"AAPL": 102.0, "NEWCO": 10.6}
    assert alerts.check_ma(ET(2, 16, 12), quotes, history, NO_SPLITS) == 0
    assert {a["last_day"] for a in user_data.read(kid)["alerts"]} == {"2026-12-02"}
    past["AAPL"].append(102.0); past["NEWCO"].append(10.6)
    history.day, quotes.price = "2026-12-03", {"AAPL": 90.0, "NEWCO": 10.7}
    assert alerts.check_ma(ET(3, 16, 12), quotes, history, NO_SPLITS) == 2
    assert store[-1][1]["title"] == "AAPL 收盘跌破 50 日均线"
    assert user_data.read(sis)["inbox"][0]["dir"] == "down"


def test_moving_average_alert_waits_when_the_closes_do_not_fit(store):
    uid = "0123456789abcdef"
    a = alerts.new_alert({"market": "us", "code": "SPLT", "kind": "ma", "value": 50}, now=ET(1, 10))
    user_data.update(uid, lambda d: alerts.add_alert(d, a))
    asked = []

    def quotes(symbols):
        asked.append(sorted(symbols))
        return {"SPLT": {"price": 25.3, "prev_close": 24.75, "day": "2026-12-01"}}      # split 4 for 1 today
    history = lambda sym: sessions_before("2026-12-01", [100.0] * 59 + [99.0])          # noqa: E731
    at = lambda minutes: ET(1, 16, 12) + timedelta(minutes=minutes)                     # noqa: E731
    # tried at once, then after 15, 30, 60, 120 and 240 minutes, and not in between
    for minutes, tries in [(0, 1), (2, 1), (14, 1), (16, 2), (40, 2), (47, 3), (100, 3), (108, 4), (229, 5),
                           (460, 5), (470, 6), (480, 6), (900, 6)]:
        assert alerts.check_ma(at(minutes), quotes, history, NO_SPLITS) == 0
        assert len(asked) == tries, minutes
    doc = user_data.read(uid)
    assert doc["alerts"][0]["last_day"] == "2026-11-30" and doc.get("inbox") is None    # nothing claimed, still waiting


def test_a_session_that_could_not_be_judged_is_covered_by_the_next(store):
    uid = "0123456789abcdef"
    a = alerts.new_alert({"market": "us", "code": "AAPL", "kind": "ma", "value": 50}, now=ET(1, 10))
    b = alerts.new_alert({"market": "us", "code": "MSFT", "kind": "ma", "value": 50}, now=ET(1, 10))
    user_data.update(uid, lambda d: (alerts.add_alert(d, a), alerts.add_alert(d, b)))
    past = {"AAPL": [100.0] * 59 + [99.0], "MSFT": [100.0] * 59 + [99.0]}               # both under the line on Monday
    nothing = lambda symbols: {}                                                        # noqa: E731
    history = lambda sym: sessions_before(history.day, past[sym])                       # noqa: E731
    # Tuesday: AAPL closes above its line and stays there; MSFT goes above and comes back. No quotes that evening.
    history.day = "2026-12-01"
    assert alerts.check_ma(ET(1, 16, 12), nothing, history, NO_SPLITS) == 0
    assert {x["last_day"] for x in user_data.read(uid)["alerts"]} == {"2026-11-30"}
    past["AAPL"].append(102.0); past["MSFT"].append(102.0)
    history.day = "2026-12-02"
    quotes = lambda symbols: {"AAPL": {"price": 103.0, "prev_close": 102.0, "day": "2026-12-02"},     # noqa: E731
                              "MSFT": {"price": 98.0, "prev_close": 102.0, "day": "2026-12-02"}}
    assert alerts.check_ma(ET(2, 16, 12), quotes, history, NO_SPLITS) == 1
    doc = user_data.read(uid)
    assert [(n["code"], n["dir"], n["price"], n["day"]) for n in doc["inbox"]] == [("AAPL", "up", 103.0, "2026-12-02")]
    assert {x["last_day"] for x in doc["alerts"]} == {"2026-12-02"}
    # Thursday is an ordinary day again: one session back
    past["AAPL"].append(103.0); past["MSFT"].append(98.0)
    history.day = "2026-12-03"
    quotes3 = lambda symbols: {"AAPL": {"price": 104.0, "prev_close": 103.0, "day": "2026-12-03"},    # noqa: E731
                               "MSFT": {"price": 101.0, "prev_close": 98.0, "day": "2026-12-03"}}
    assert alerts.check_ma(ET(3, 16, 12), quotes3, history, NO_SPLITS) == 1
    assert user_data.read(uid)["inbox"][0]["code"] == "MSFT" and user_data.read(uid)["inbox"][0]["dir"] == "up"


def test_golden_cross_alert(store):
    uid = "0123456789abcdef"
    a = alerts.new_alert({"market": "us", "code": "AAPL", "name": "Apple", "kind": "cross"}, now=ET(1, 10))
    user_data.update(uid, lambda d: (alerts.add_alert(d, a), alerts.add_push(d, SUB)))
    # a long fall, then a rise: find the close at which the 50-day average first tops the 200-day one
    from services import ma_signals
    closes = [200.0 - 0.3 * i for i in range(260)]
    closes += [closes[-1] + 1.5 * i for i in range(1, 200)]
    hit = next(i for i in range(260, len(closes)) if ma_signals.at_close(closes[: i + 1])["cross"])
    before, price = closes[:hit], closes[hit]
    history = lambda sym: sessions_before("2026-12-01", before)                         # noqa: E731
    quotes = lambda symbols: {"AAPL": {"price": price, "prev_close": before[-1], "day": "2026-12-01"}}   # noqa: E731
    assert alerts.check_ma(ET(1, 16, 12), quotes, history, NO_SPLITS) == 1
    note = user_data.read(uid)["inbox"][0]
    assert (note["kind"], note["dir"], note["price"]) == ("cross", "golden", price) and note["ma50"] > note["ma200"]
    msg = store[-1][1]
    assert msg["title"] == "AAPL: golden cross" and msg["tag"] == "cross-us-AAPL"
    assert msg["body"].startswith("The 50-day average ($") and "rose above the 200-day average" in msg["body"]
    assert msg["url"] == "/stock/us/AAPL?chart=k"


def test_a_missed_round_is_made_up_before_the_next_open(store):
    uid = "0123456789abcdef"
    a = alerts.new_alert({"market": "us", "code": "AAPL", "kind": "ma", "value": 50}, now=ET(1, 10))
    user_data.update(uid, lambda d: alerts.add_alert(d, a))
    history = lambda sym: sessions_before("2026-12-01", [100.0] * 59 + [101.0])         # noqa: E731
    early = lambda symbols: {"AAPL": {"price": 97.0, "prev_close": 101.0, "day": "2026-12-02"}}   # noqa: E731
    assert alerts.check_ma(ET(2, 8), early, history, NO_SPLITS) == 0              # the quote has moved on to Wednesday
    assert user_data.read(uid)["alerts"][0]["last_day"] == "2026-11-30"
    monday = lambda symbols: {"AAPL": {"price": 97.0, "prev_close": 101.0, "day": "2026-12-01"}}  # noqa: E731
    assert alerts.check_ma(ET(2, 8, 20), monday, history, NO_SPLITS) == 1         # Tuesday's close, judged on Wednesday morning
    assert user_data.read(uid)["inbox"][0]["dir"] == "down"


def test_earnings_reminder_evening_before(store):
    uid = "fedcba9876543210"
    user_data.update(uid, lambda d: d.update(watchlist={"items": [
        {"code": "AAPL", "name": "Apple", "market": "us"}, {"code": "MSFT", "name": "Microsoft", "market": "us"},
        {"code": "600519", "name": "贵州茅台", "market": "cn"}]}, lang="en", push=[SUB]))
    rows = lambda d: [{"symbol": "AAPL", "name": "Apple Inc.", "timing": "after_close"},          # noqa: E731
                      {"symbol": "XOM", "name": "Exxon", "timing": "before_open"}]
    before = datetime(2026, 12, 1, 21, 0, tzinfo=UTC)                                    # 16:00 New York
    evening = datetime(2026, 12, 1, 23, 0, tzinfo=UTC)                                   # 18:00 New York
    assert alerts.send_earnings(before, rows) == 0
    assert alerts.send_earnings(evening, rows) == 1
    assert alerts.send_earnings(evening, rows) == 0                                      # once per stock and day
    note = user_data.read(uid)["inbox"][0]
    assert note["day"] == "2026-12-02" and [i["code"] for i in note["items"]] == ["AAPL"]
    assert store[-1][1]["title"] == "Earnings tomorrow: AAPL"
    assert store[-1][1]["body"] == "AAPL after the close."
    # a stock added later the same evening still gets its reminder; turning reminders off stops them
    rows2 = lambda d: rows(d) + [{"symbol": "MSFT", "name": "Microsoft", "timing": None}]       # noqa: E731
    assert alerts.send_earnings(evening, rows2) == 1
    user_data.update(uid, lambda d: d.update(settings={"earnings": False}, earn=None))
    assert alerts.send_earnings(evening, rows2) == 0
    # Friday evening reminds about Monday
    fri = datetime(2026, 12, 4, 23, 0, tzinfo=UTC)
    user_data.update(uid, lambda d: d.update(settings={}))
    alerts.send_earnings(fri, rows)
    assert store[-1][1]["title"] == "Earnings on Monday: AAPL"


def test_message_wording():
    n = {"kind": "move", "market": "cn", "code": "600519", "name": "贵州茅台", "value": 5.0, "price": 1688.5, "pct": -5.32}
    assert alerts.message(n, "zh")["title"] == "贵州茅台 (600519) 今天下跌 5.3%"
    assert alerts.message(n, "en")["body"] == "Now ¥1,688.50. Your alert: a move of 5% or more in a day."
    jp = {"kind": "below", "market": "jp", "code": "7203", "name": "Toyota", "value": 2800, "price": 2795, "pct": None}
    assert alerts.message(jp, "en")["title"] == "Toyota (7203) fell to ¥2,795"
    ma = {"kind": "ma", "dir": "down", "market": "us", "code": "NVDA", "name": "NVIDIA", "value": 200, "price": 131.2,
          "ma": 133.4567, "day": "2026-12-01"}
    assert alerts.message(ma, "en") == {
        "title": "NVDA closed below its 200-day average", "url": "/stock/us/NVDA?chart=k", "tag": "ma200-us-NVDA",
        "body": "Close $131.20, 200-day average $133.46. Your alert: the close crosses the 200-day average."}
    assert alerts.message({**ma, "dir": "up"}, "zh")["title"] == "NVDA 收盘站上 200 日均线"
    x = {"kind": "cross", "dir": "golden", "market": "us", "code": "NVDA", "name": "NVIDIA", "value": None, "price": 131.2,
         "ma50": 120.5, "ma200": 120.1, "day": "2026-12-01"}
    assert alerts.message(x, "zh") == {
        "title": "NVDA 出现金叉", "body": "50 日均线（$120.50）升到了 200 日均线（$120.10）上方。收盘 $131.20。",
        "url": "/stock/us/NVDA?chart=k", "tag": "cross-us-NVDA"}
    assert alerts.message({**x, "dir": "death"}, "en") == {
        "title": "NVDA: death cross", "url": "/stock/us/NVDA?chart=k", "tag": "cross-us-NVDA",
        "body": "The 50-day average ($120.50) fell below the 200-day average ($120.10). Close $131.20."}
    # a close a fraction of a cent over its average is not worded as "$5.02 above $5.02"
    # (frontend/src/components/alerts/alertText.test.js checks the site words these the same way)
    near = {"kind": "ma", "dir": "up", "market": "us", "code": "SIRI", "value": 50, "price": 5.02, "ma": 5.0166}
    assert alerts.message(near, "en")["body"].startswith("Close $5.020, 50-day average $5.017.")
    assert alerts.message({**near, "ma": 5.01996}, "zh")["body"].startswith("收盘 $5.0200，50 日均线 $5.0200。")   # nothing closer to show
    tight = {**x, "ma50": 20.1234, "ma200": 20.1229}
    assert "（$20.1234）升到了 200 日均线（$20.1229）上方" in alerts.message(tight, "zh")["body"]
    assert alerts.money_apart("us", 131.2, 133.4567) == ("$131.20", "$133.46")
    assert alerts.money_apart("us", None, 5.0) == ("—", "$5.00") and alerts.money_apart("us", None, None) == ("—", "—")
    assert alerts.money("us", 1234.5, 3) == "$1,234.500"


# ── The routes ───────────────────────────────────────────────────────────────

@pytest.fixture
def client(monkeypatch):
    pytest.importorskip("fastapi.testclient")
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from routers import me
    from services import auth
    monkeypatch.setattr(auth, "verify_token", lambda tok: {"id": tok, "email": f"{tok}@x.com"} if tok else None)
    monkeypatch.setattr(alerts, "live_price", lambda m, c: 230.0)
    app = FastAPI()
    app.include_router(me.router, prefix="/api/me")
    tc = TestClient(app)
    tc.as_user = lambda name: {"Authorization": f"Bearer {name}"}
    return tc


def test_routes_watchlist_alerts_and_push(client, store):
    kid, sis = client.as_user("kid"), client.as_user("sister")
    assert client.get("/api/me/watchlist").status_code == 401
    assert client.get("/api/me/watchlist", headers=kid).json()["exists"] is False
    r = client.post("/api/me/watchlist", headers=kid, json={"items": [{"code": "nvda", "name": "NVIDIA", "market": "us"}]})
    assert r.json()["items"] == [{"code": "NVDA", "name": "NVIDIA", "market": "us"}]
    w = client.get("/api/me/watchlist", headers=kid).json()
    assert w["exists"] and w["items"][0]["code"] == "NVDA"
    assert client.get("/api/me/watchlist", headers=sis).json()["exists"] is False       # accounts are separate

    a = client.post("/api/me/alerts", headers=kid, json={"market": "us", "code": "NVDA", "name": "NVIDIA",
                                                         "kind": "price", "value": 250}).json()
    assert a["kind"] == "above"
    assert client.post("/api/me/alerts", headers=kid, json={"market": "us", "code": "NVDA", "kind": "price",
                                                            "value": 230.01}).json()["detail"] == "at_price"
    v = client.get("/api/me/alerts?lang=zh", headers=kid).json()
    assert [x["id"] for x in v["alerts"]] == [a["id"]] and v["settings"] == {"earnings": True} and v["push_key"]
    assert client.post("/api/me/alerts/settings", headers=kid, json={"earnings": False}).status_code == 200
    m = client.post("/api/me/alerts", headers=kid, json={"market": "us", "code": "NVDA", "name": "NVIDIA", "kind": "ma",
                                                         "value": 200}).json()
    assert (m["kind"], m["value"], m["active"]) == ("ma", 200, True) and m["last_day"]
    assert client.post("/api/me/alerts", headers=kid, json={"market": "us", "code": "NVDA", "kind": "cross"}).json()["kind"] == "cross"
    r = client.post("/api/me/alerts", headers=kid, json={"market": "cn", "code": "600519", "kind": "ma", "value": 50})
    assert r.status_code == 422 and r.json()["detail"] == "us_only"
    for x in client.get("/api/me/alerts", headers=kid).json()["alerts"]:
        if x["kind"] in ("ma", "cross"):
            assert client.delete(f"/api/me/alerts/{x['id']}", headers=kid).status_code == 200
    assert client.delete(f"/api/me/alerts/{a['id']}", headers=sis).status_code == 404   # not hers
    assert client.delete(f"/api/me/alerts/{a['id']}", headers=kid).status_code == 200

    # one browser belongs to one account: registering it for the sister removes it from the kid
    assert client.post("/api/me/push", headers=kid, json={"subscription": SUB}).status_code == 200
    assert client.post("/api/me/push", headers=kid, json={"subscription": {"endpoint": "https://evil.example/x",
                                                                           "keys": SUB["keys"]}}).status_code == 422
    assert client.post("/api/me/push", headers=sis, json={"subscription": SUB}).status_code == 200
    assert client.get("/api/me/alerts", headers=kid).json()["devices"] == 0
    assert client.get("/api/me/alerts", headers=sis).json()["devices"] == 1
    for _ in range(5):
        assert client.post("/api/me/push/test", headers=sis, json={"endpoint": SUB["endpoint"]}).json() == {"result": "ok"}
    assert client.post("/api/me/push/test", headers=sis, json={"endpoint": SUB["endpoint"]}).status_code == 429
    assert store[0][1]["title"] == "Notifications are on"
    assert client.post("/api/me/push/remove", headers=sis, json={"endpoint": SUB["endpoint"]}).status_code == 200
    assert client.get("/api/me/alerts", headers=sis).json()["devices"] == 0
