"""The desk's support and resistance as served and as told (services/level_story.py), and the many-stock record
(services/level_evidence.py). No network: the AI is a stand-in."""
import re
from datetime import date, timedelta

import numpy as np
import pytest

from services import kline_story as ks
from services import level_evidence as E
from services import level_story as S
from services import levels as L


def bars(n=900, seed=1, start="2020-01-01", scale=100.0):
    rng = np.random.default_rng(seed)
    c = scale * np.exp(np.cumsum(rng.normal(0, 0.012, n)))
    o = np.concatenate(([c[0]], c[:-1]))
    h = np.maximum(o, c) * np.exp(np.abs(rng.normal(0, 0.005, n)))
    l = np.minimum(o, c) * np.exp(-np.abs(rng.normal(0, 0.005, n)))
    d0 = date.fromisoformat(start)
    return [[(d0 + timedelta(days=i)).isoformat(), float(o[i]), float(h[i]), float(l[i]), float(c[i]), 1000.0] for i in range(n)]


def a_series(n=900, seed=1, kind="us", code="TEST", interval="1d", **kw):
    return {"inst": f"{kind}:{code}", "kind": kind, "code": code, "zh": kw.get("zh", code), "en": kw.get("en", code), "interval": interval,
            "bars": bars(n, seed, scale=kw.get("scale", 100.0)), "forming": kw.get("forming", False)}


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    S._views.clear()
    S._kept.clear()
    monkeypatch.setattr(E, "load", lambda: None)


def test_view_rounds_prices_the_way_the_page_writes_them():
    v = S.view(a_series())
    assert v["inst"] == "us:TEST" and v["decimals"] == 2 and v["kind"] == "us" and v["pooled"] is None
    assert v["close"] == round(v["close"], 2) and v["atr"] == round(v["atr"], 2)
    for x in v["levels"]:
        assert x["price"] == round(x["price"], 2) and x["lo"] <= x["price"] <= x["hi"]
    sides = [x["side"] for x in v["levels"]]
    assert sides == sorted(sides, key=lambda s: s != "resistance")                # resistance first: highest price first
    assert [x["price"] for x in v["levels"]] == sorted((x["price"] for x in v["levels"]), reverse=True)
    assert sum(1 for s in sides if s == "support") <= S.SHOWN and sum(1 for s in sides if s == "resistance") <= S.SHOWN
    assert v["found"]["support"] >= sum(1 for s in sides if s == "support")
    if v["control"] is not None:                                                   # halfway between the two nearest, to the cent
        below = max(x["price"] for x in v["levels"] if x["side"] == "support")
        above = min(x["price"] for x in v["levels"] if x["side"] == "resistance")
        assert v["control"] == round(v["control"], 2) and below < v["control"] < above
        assert abs(v["control"] - (below + above) / 2) <= 0.011
    assert v["history"]["both"]["verdict"] in {"few", "same", "more", "less"} and v["method"]["version"] == L.VERSION
    assert S.view(a_series()) is v                                                 # kept for the same bars


def test_a_small_coin_keeps_its_own_decimals_and_a_five_rounds_up():
    v = S.view(a_series(kind="crypto", code="DOGE", scale=0.05, zh="狗狗币", en="Dogecoin"))
    assert v["decimals"] == 6 and v["close"] < 1
    assert S.price_decimals([["d", 1.5, 2.25, 1.125, 2.0]]) == 3 and S.price_decimals([["d", 10, 11, 9, 10]]) == 2
    assert S._half_up(100.125, 2) == 100.13 and S._half_up(2.5, 0) == 3.0 and S._half_up(-0.125, 2) == -0.13


def test_the_pooled_record_is_attached_for_us_daily_only(monkeypatch):
    monkeypatch.setattr(E, "load", lambda: {"marker": 1})
    assert S.view(a_series())["pooled"] == {"marker": 1}
    assert S.view(a_series(interval="1wk", n=400))["pooled"] is None
    assert S.view(a_series(kind="fut", code="GC"))["pooled"] is None


def test_sentences_carry_every_figure_in_both_languages():
    v = S.view(a_series(seed=4))
    en, zh = S.sentences(v, "en"), S.sentences(v, "zh")
    assert len(en) == len(zh) == 6
    assert en[0].startswith("TEST, daily candles to ") and zh[0].startswith("TEST，日线，截至 ")
    big = lambda text: {n for n in ks.numbers(text) if not (n.isdigit() and int(n) <= 10)}  # noqa: E731
    assert big("\n".join(zh)) == big("\n".join(en))                # the same figures, whatever the language ("1 个 ATR" is "one ATR")
    assert ks.percents("\n".join(zh)) == ks.percents("\n".join(en))
    assert "50%" in en[-1] and "50%" in zh[-1]
    nearest = [x for x in v["levels"] if x["side"] == "support"]
    if nearest:
        assert f"{max(x['price'] for x in nearest):,.2f}" in "\n".join(en)
    both = v["history"]["both"]
    assert f"{both['level']['share']:.1f}%" in "\n".join(en) and f"{both['control']['share']:.1f}%" in "\n".join(zh)


def test_sentences_say_so_when_a_side_has_no_level_or_the_series_is_short():
    v = S.view(a_series(n=200, seed=2))
    v = {**v, "levels": [x for x in v["levels"] if x["side"] == "support"]}
    en, zh = "\n".join(S.sentences(v, "en")), "\n".join(S.sentences(v, "zh"))
    assert "No resistance above the close" in en and "上方没有符合条件的价位" in zh
    assert "too short to test" in en and "太短" in zh


def test_sentences_tell_the_pooled_record(monkeypatch):
    cell = lambda t, w, share: {"tests": t + w, "turned": t, "went_on": w, "undecided": 0, "share": share}  # noqa: E731
    pooled = {"stocks": 652, "from": "2018-02-13", "as_of": "2026-12-04", "support": cell(530, 470, 53.0), "resistance": cell(440, 560, 44.0),
              "control_support": cell(520, 480, 52.0), "control_resistance": cell(430, 570, 43.0),
              "both": {"level": cell(970, 1030, 48.5), "control": cell(950, 1050, 47.5), "gap": 1.0},
              "quarters": {"n": 35, "mean_gap": 0.9, "positive": 22, "t": 1.4}, "verdict": "same"}
    monkeypatch.setattr(E, "load", lambda: pooled)
    v = S.view(a_series(seed=6))
    en, zh = S.sentences(v, "en"), S.sentences(v, "zh")
    assert any("652 large US stocks" in s and "t +1.4 (the bar is 2)" in s and "cannot be told from the control lines" in s for s in en)
    assert any("652 只美股大盘股" in s and "t 值 +1.4（门槛是 2）" in s and "分不出差别" in s for s in zh)


FACTS = "Last close 728.08. Nearest support 693.68, 4.7% below, 2.6 ATRs. 57.2% of 180 turned; control 54.7% of 64. About half (50%). 2026-12-04."


def test_check_lets_only_the_given_figures_through():
    allowed, pct = ks.numbers(FACTS), ks.percents(FACTS)
    ok = "The support at 693.68 is 4.7% below the close of 728.08. 57.2% of 180 tests turned, against 54.7% for control lines."
    assert S.check(ok, "en", allowed, pct) is None
    assert "numbers that are not in the facts" in S.check("Support is at 700.00.", "en", allowed, pct)
    assert "numbers that are not in the facts" in S.check("About 60% of tests turned.", "en", allowed, pct)
    assert "numbers that are not in the facts" in S.check("It is 180% sure.", "en", allowed, pct)      # 180 is a count, not a percentage
    assert S.check("Two of 3 tests turned.", "en", allowed, pct) is None                              # small counts are fine
    assert "no forecasts" in S.check("The price will bounce at 693.68.", "en", allowed, pct)
    assert "no forecasts" in S.check("You should buy near 693.68.", "en", allowed, pct)
    assert "no forecasts" in S.check("在 693.68 附近可以抄底。", "zh", allowed, pct)
    assert "no forecasts" in S.check("建议在 693.68 设置止损。", "zh", allowed, pct)
    assert S.check("支撑位 693.68 离收盘价 4.7%，这类价位有 57.2% 的测试回头。", "zh", allowed, pct) is None   # naming support is allowed here
    assert "not in Chinese" in S.check("Support 693.68.", "zh", allowed, pct)
    assert "Chinese characters" in S.check("Support 693.68 支撑", "en", allowed, pct)
    assert "too long" in S.check("a" * 1401, "en", allowed, pct) and S.check("a" * 1400, "en", allowed, pct) is None and "too long" in S.check("字" * 481, "zh", allowed, pct) and "empty" in S.check("", "en", allowed, pct)
    assert "in words" in S.check("百分之五十的测试回头。", "zh", allowed, pct)


def test_check_wants_every_distance_measured_from_the_close():
    """The facts give every distance from the last close; the same gap is another percentage of the other price."""
    facts = ("Last close 81.30. Nearest support below the close: 79.39. It is 2.3% below the last close, 0.2 ATRs. "
             "Nearest resistance above the close: 93.50. It is 15.0% above the last close, 1.3 ATRs.")
    allowed, pct = ks.numbers(facts), ks.percents(facts)
    assert S.check("The support at 79.39 is 2.3% below the close; the resistance at 93.50 is 15.0% above it.", "en", allowed, pct) is None
    for text in ("The close of 81.30 sits 15.0% below the nearest resistance at 93.50.", "The close is 2.3% above the support."):
        assert "measures a distance from the level" in S.check(text, "en", allowed, pct)
    for text in ("收盘价在压力位 93.50 下方 15.0%。", "收盘价比最近的支撑高 2.3%。", "收盘价 81.30 在支撑位 79.39 上方 2.3%。"):
        assert "measures a distance from the level" in S.check(text, "zh", allowed, pct)
    for text in ("下方最近支撑 79.39 在收盘价下方 2.3%、合 0.2 个 ATR。", "上方最近的压力 93.50 比收盘价高 15.0%。"):
        assert S.check(text, "zh", allowed, pct) is None
    # a zone the facts do not hold cannot be written at all: its ends are not among the figures
    assert "numbers that are not in the facts" in S.check("The support at 79.39 (zone 76.25 to 84.52).", "en", allowed, pct)


def test_the_verdict_has_to_be_told_in_the_facts_own_words(monkeypatch):
    for key, by_lang in S._ANCHOR.items():                       # the wording sent back to the AI passes its own test
        for lang, (pattern, words) in by_lang.items():
            assert re.search(pattern, words, re.I), (key, lang)
    v = S.view(a_series(seed=4))
    need = S.anchors(v)
    assert len(need["en"]) == len(need["zh"]) == 1 and v["history"]["both"]["verdict"] in {"same", "more", "less", "few"}
    assert S.anchors({**v, "history": None})["en"][0][0] == "too short"
    same = {**v, "history": {**v["history"], "both": {**v["history"]["both"], "verdict": "same", "gap": 1.0}}}
    need = S.anchors(same)
    allowed, pct = ks.numbers("693.68"), set()
    soft = "Support at 693.68 has held well on this history."
    assert S.check(soft, "en", allowed, pct, need["en"]).startswith("it leaves out the verdict the facts give")
    assert "cannot be told from lines drawn anywhere" in S.check(soft, "en", allowed, pct, need["en"])
    assert S.check("On this history the levels cannot be told from lines drawn anywhere.", "en", allowed, pct, need["en"]) is None
    assert "分不出差别" in S.check("支撑位 693.68 在这段历史上守得不错。", "zh", allowed, pct, need["zh"])
    assert S.check("这些价位和随手画的线分不出差别。", "zh", allowed, pct, need["zh"]) is None
    # a view with the many-stock record needs both verdicts; the same wording covers two "same" verdicts
    cell = lambda share: {"tests": 10, "turned": 5, "went_on": 5, "undecided": 0, "share": share}  # noqa: E731
    pooled = {"both": {"level": cell(50.0), "control": cell(50.0), "gap": 0.0}, "quarters": {"n": 36, "t": 0.3}, "verdict": "same"}
    assert len(S.anchors({**same, "pooled": pooled})["en"]) == 1
    more = S.anchors({**same, "pooled": {**pooled, "verdict": "more"}})
    assert [a[0] for a in more["en"]] == ["cannot be told", "beyond chance"] and [a[0] for a in more["zh"]] == ["分不出差别", "超出了运气"]
    few = {**same, "history": {**same["history"], "both": {**same["history"]["both"], "gap": None}}}
    assert S.anchors(few)["en"][0][0] == "too few" and S.anchors(few)["zh"][0][0] == "太少"


def test_write_asks_again_once_and_gives_up_after_a_second_refusal():
    lines = {"en": [FACTS], "zh": ["最新收盘价 728.08。下方最近的支撑 693.68，低 4.7%，合 2.6 个 ATR。180 次里 57.2% 回头，对照线 64 次里 54.7%。大约一半（50%）。2026-12-04。"]}
    good = {"zh": "支撑位 693.68 在收盘价 728.08 下方 4.7%。", "en": "The support at 693.68 is 4.7% below the close of 728.08."}
    bad = {"zh": "价格将会在 693.68 反弹。", "en": "The price will bounce at 693.68."}
    asked = []

    def ask_with(answers):
        def ask(messages):
            asked.append(messages)
            return answers.pop(0)
        return ask
    assert S.write(lines, ask_with([good])) == {"zh": "支撑位 693.68 在收盘价 728.08 下方 4.7%。", "en": good["en"]}
    assert len(asked) == 1 and asked[0][0]["role"] == "system" and "FACTS (English)" in asked[0][1]["content"]
    asked.clear()
    assert S.write(lines, ask_with([bad, good]))["en"] == good["en"]
    assert len(asked) == 2 and "cannot be shown" in asked[1][-1]["content"]
    assert S.write(lines, ask_with([bad, bad])) is None
    assert S.write(lines, lambda m: None) is None
    # the verdict the view needs is asked for the same way: once more with the reason, then no text
    need = {"en": [S._ANCHOR["same"]["en"]], "zh": [S._ANCHOR["same"]["zh"]]}
    told = {"zh": good["zh"] + "这些价位和随手画的线分不出差别。", "en": good["en"] + " The levels cannot be told from lines drawn anywhere."}
    asked.clear()
    assert S.write(lines, ask_with([good, told]), need)["en"] == told["en"]
    assert len(asked) == 2 and "leaves out the verdict" in asked[1][-1]["content"]
    assert S.write(lines, ask_with([good, good]), need) is None


def test_story_keeps_an_answer_for_the_same_bars_and_serves_the_language_asked_for():
    calls = []

    s = a_series(seed=8)
    need = S.anchors(S.view(s))                                   # the stand-in says the verdict this series needs
    said = {"zh": "这些价位只是过去回头的地方：" + need["zh"][0][1] + "。", "en": "These levels are where the price turned before: " + need["en"][0][1] + "."}

    def ask(messages):
        calls.append(1)
        return said
    zh = S.story(s, "zh", ask)
    assert zh["text"] == said["zh"] and zh["lang"] == "zh" and zh["stamp"] == S.view(s)["stamp"]
    assert S.story(s, "en", ask)["text"] == said["en"] and len(calls) == 1
    assert S.story(a_series(seed=9), "en", lambda m: None)["text"] is None


def history(n, seed):
    return [{"date": b[0], "open": b[1], "high": b[2], "low": b[3], "close": b[4], "volume": b[5]} for b in bars(n, seed)]


def test_many_stocks_are_added_up_and_stale_or_short_ones_left_out():
    stocks = [(f"S{i}", history(1400, 20 + i)) for i in range(6)]
    stocks.append(("SHORT", history(300, 40)))                                     # under the minimum: not counted at all
    stocks.append(("GONE", history(1300, 41)))                                     # stops 100 days before the others: left out
    out = E.build(stocks)
    assert out["stocks"] == 6 and out["left_out"] == 1 and out["version"] == L.VERSION
    assert out["as_of"] == stocks[0][1][-1]["date"] and out["from"] >= stocks[0][1][L.START]["date"]
    one = [L.record(L.walk(*list(zip(*[[r["high"], r["low"], r["close"]] for r in rows])))) for _, rows in stocks[:6]]
    for key in ("support", "resistance", "control_support", "control_resistance"):
        assert out[key]["tests"] == sum(r[key]["tests"] for r in one) and out[key]["turned"] == sum(r[key]["turned"] for r in one)
    assert out["both"]["level"]["tests"] == out["support"]["tests"] + out["resistance"]["tests"]
    assert sum(y["level_n"] for y in out["years"]) == out["both"]["level"]["turned"] + out["both"]["level"]["went_on"]
    assert out["verdict"] in {"few", "same", "more", "less"} and out["by_stock"]["n"] <= 6
    assert out["quarters"]["n"] == 0 and out["quarters"]["t"] is None and out["verdict"] == "few"   # six stocks: no quarter is full enough
    assert out["bars"] == {"min_quarter": 200, "min_quarters": 8, "t": 2.0, "min_stock": 30}
    lv, ct = out["both"]["level"]["share"], out["both"]["control"]["share"]
    assert out["both"]["gap"] == pytest.approx(lv - ct, abs=1e-9)                   # the gap a reader gets by subtracting


def test_the_quarterly_verdict(monkeypatch):
    monkeypatch.setattr(E, "MIN_QUARTER", 5)
    out = E.build([(f"S{i}", history(1500, 60 + i)) for i in range(10)])
    q = out["quarters"]
    assert q["n"] >= 8 and q["t"] is not None and 0 <= q["positive"] <= q["n"]
    assert out["verdict"] == ("more" if q["t"] >= 2 else "less" if q["t"] <= -2 else "same")


def test_sentences_hold_when_every_test_went_the_same_way():
    """A short weekly or monthly series can have one decided test of each kind, both turned: the shares are 100%
    and 100%, there is a gap (0.0) and no z. The sentences have to be written all the same."""
    v = dict(S.view(a_series(seed=4)))
    cell = lambda n, t: {"tests": n, "turned": t, "went_on": n - t, "undecided": 0, "share": 100.0 * t / n if n else None}  # noqa: E731
    v["history"] = {"from": "2021-01-01", "to": "2022-01-01", "bars": 60,
                    "support": cell(1, 1), "resistance": cell(0, 0), "control_support": cell(1, 1), "control_resistance": cell(0, 0),
                    "both": {"level": cell(1, 1), "control": cell(1, 1), "gap": 0.0, "z": None, "verdict": "few"}}
    en, zh = "\n".join(S.sentences(v, "en")), "\n".join(S.sentences(v, "zh"))
    assert "100.0% of 1 level test turned and 100.0% of 1 control test, a gap of 0.0 percentage points. Too few decided tests" in en
    assert "(z " not in en and "相差 0.0 个百分点。分出结果的测试太少" in zh and "（z" not in zh
    big = lambda text: {n for n in ks.numbers(text) if not (n.isdigit() and int(n) <= 10)}  # noqa: E731
    assert big(zh) == big(en) and ks.percents(zh) == ks.percents(en)
    # no test was decided at all: no shares, no gap, only the verdict
    v["history"]["both"] = {"level": cell(0, 0), "control": cell(0, 0), "gap": None, "z": None, "verdict": "few"}
    en, zh = S.sentences(v, "en"), S.sentences(v, "zh")
    assert en[-2] == "Too few decided tests to compare the two (at least 30 of each are needed)." and "太少" in zh[-2]
    assert "A turn of one ATR is not a profit" in en[-1] and "not a profit" not in "\n".join(S.sentences({**v, "history": None}, "en"))


def test_the_ai_is_given_the_nearest_levels_and_the_two_sides_together_only():
    """What the table shows in full the AI does not get: with every swing count, date and per-side share among its
    facts it once put a date on the wrong level and wrote a share of the decided tests as a share of all of them."""
    v = S.view(a_series(seed=4))
    en, zh = "\n".join(S.sentences(v, "en")), "\n".join(S.sentences(v, "zh"))
    for x in v["levels"]:
        assert x["last"] not in en and x["last"] not in zh
        if x["lo"] != x["price"]:
            assert f"{x['lo']:,.2f}" not in en and f"{x['lo']:,.2f}" not in zh       # no zone bounds either
    assert "swing high" not in en and "波段高点" not in zh and "Further" not in en and "再远" not in zh
    assert en.count("Nearest ") <= 2 and "Support and resistance together, of the tests that were decided" in en
    assert "支撑和压力两侧合计，分出结果的测试里" in zh and "Control lines sit halfway between support and resistance" in en
