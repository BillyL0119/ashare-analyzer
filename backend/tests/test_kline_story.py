"""The chart story: the facts of a stretch, their sentences, what an AI text must pass, the route. No network."""
import importlib.util
from datetime import date, datetime, timedelta

import pytest

import stubs

stubs.stub()                                    # CI installs only pytest and numpy: fastapi is a stand-in there
from fastapi import HTTPException  # noqa: E402

from services import kline_story as ks  # noqa: E402

NO_PYDANTIC = importlib.util.find_spec("pydantic") is None      # CI does not install it: the route's tests are skipped there
needs_route = pytest.mark.skipif(NO_PYDANTIC, reason="routers/quote_story.py needs pydantic")
if not NO_PYDANTIC:
    from routers import quote_story as route  # noqa: E402


def weekdays(n, first=date(2024, 1, 1)):
    out, d = [], first
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def make_bars(closes, days=None, volumes=None):
    """Bars whose open is the close before (the first: its own close), high close + 1, low close - 1."""
    days = days or weekdays(len(closes))
    out = []
    for k, c in enumerate(closes):
        o = closes[k - 1] if k else c
        out.append((days[k], o, max(o, c) + 1, min(o, c) - 1, c, (volumes[k] if volumes else 1000)))
    return out


# A stretch of ten days inside thirty: up to 110, down to 99 (a 10% fall on closes), back to 104.5
CLOSES = [100.0] * 10 + [100, 102, 104, 110, 108, 103, 99, 101, 104, 104.5] + [104.5] * 10
DAYS = weekdays(30)
BARS = make_bars(CLOSES, DAYS)
A, B = DAYS[10], DAYS[19]
MARKET = make_bars([400.0] * 10 + [400, 404, 405, 407, 406, 401, 398.6, 400, 402, 404] + [404.0] * 10, DAYS)


def test_stretch_change_runs_from_first_open_to_last_close():
    f = ks.build(BARS, A, B, MARKET)
    assert (f["start"], f["end"], f["days"]) == (A, B, 10)
    assert f["open"] == 100.0 and f["close"] == 104.5 and f["change"] == 4.5
    assert f["market"] == 1.0                                         # 400 (open) -> 404 (close)
    assert f["high"] == {"price": 111.0, "date": DAYS[13]} and f["low"] == {"price": 98.0, "date": DAYS[16]}
    assert f["from_high"] == round((104.5 / 111 - 1) * 100, 1)


def test_dates_outside_trading_days_snap_inwards_and_short_stretches_are_none():
    sat = (date.fromisoformat(DAYS[9]) + timedelta(days=1)).isoformat()      # the Saturday before A
    assert date.fromisoformat(sat).weekday() == 5
    f = ks.build(BARS, sat, B)
    assert f["start"] == A and f["days"] == 10
    assert ks.build(BARS, DAYS[10], DAYS[13]) is None                  # four days
    assert ks.build(BARS, DAYS[10], DAYS[14])["days"] == 5


def test_deepest_fall_is_on_closes_and_small_ones_are_not_told():
    f = ks.build(BARS, A, B)
    assert f["fall"] == {"pct": -10.0, "from": {"price": 110.0, "date": DAYS[13]}, "to": {"price": 99.0, "date": DAYS[16]}}
    calm = make_bars([100.0] * 10 + [100, 101, 102, 101, 102, 103, 104, 103, 104, 105] + [105.0] * 10, DAYS)
    assert ks.build(calm, A, B)["fall"] is None                        # the deepest is about 1%


def test_biggest_days_carry_the_market_and_how_much_of_the_move_it_accounts_for():
    f = ks.build(BARS, A, B, MARKET)
    up, down = f["up"], f["down"]
    assert up["date"] == DAYS[13] and up["pct"] == round((110 / 104 - 1) * 100, 2)
    assert up["market"] == round((407 / 405 - 1) * 100, 2) and up["with_market"] == "none"      # +0.49 against +5.77
    assert down["date"] == DAYS[15] and down["pct"] == round((103 / 108 - 1) * 100, 2)
    assert down["market"] == round((401 / 406 - 1) * 100, 2) and down["with_market"] == "part"  # -1.23 against -4.63
    with_it = make_bars([400.0] * 13 + [420.0] + [420.0] * 16, DAYS)
    assert ks.build(BARS, A, B, with_it)["up"]["with_market"] == "most"
    against = make_bars([400.0] * 13 + [390.0] + [390.0] * 16, DAYS)
    assert ks.build(BARS, A, B, against)["up"]["with_market"] == "none"   # the market fell that day
    assert ks.build(BARS, A, B)["up"]["market"] is None                    # no market series


def test_filing_after_the_close_belongs_to_the_next_trading_day():
    assert ks.filing_day(datetime(2024, 1, 18, 9, 0), DAYS) == "2024-01-18"
    assert ks.filing_day(datetime(2024, 1, 17, 16, 30), DAYS) == "2024-01-18"
    assert ks.filing_day(datetime(2024, 1, 13, 10, 0), DAYS) == "2024-01-15"      # a Saturday -> the Monday
    assert ks.filing_day(datetime(2030, 1, 1, 10, 0), DAYS) is None


def test_records_of_the_biggest_days():
    assert DAYS[13] == "2024-01-18" and DAYS[15] == "2024-01-22"
    filings = [(datetime(2024, 1, 17, 16, 30), "8-K", ["2.02", "9.01"], "u"), (datetime(2023, 6, 1, 9, 0), "10-Q", [], "u")]
    news = [("2024-01-21", "Big fall expected", "u", "Wire"), ("2024-01-22", "It fell", "u", None), ("2024-01-22", "Third", "u", "X"),
            ("2023-12-01", "Old", "u", "X")]
    f = ks.build(BARS, A, B, MARKET, filings=filings, fomc={"2024-01-22", "2023-01-01"}, news=news)
    up, down = f["up"], f["down"]
    assert [x["form"] for x in up["filings"]] == ["8-K"] and up["filings"][0]["items"] == ["earnings results"]
    assert up["filings"][0]["items_zh"] == ["发布业绩"] and not up["fomc"] and up["news"] == []
    assert down["fomc"] and down["filings"] == []
    # a headline of the day or of the days since the trading day before it (a weekend's news); two at most
    assert [h["title"] for h in down["news"]] == ["Big fall expected", "It fell"]
    assert f["kept_from"] == {"filings": "2023-06-01", "fomc": "2023-01-01", "news": "2023-12-01"}
    assert f["earnings"] == [{"date": DAYS[13], "pct": up["pct"], "market": up["market"]}] and f["earnings_count"] == 1


def test_nothing_on_record_says_only_what_the_records_can_show():
    day = {"date": "2024-01-18"}
    all_three = {"kept_from": {"filings": "2023-06-01", "fomc": "2023-01-01", "news": "2023-12-01"}}
    assert ks._nothing(day, all_three, False).startswith("Nothing is on record here for that day")
    # a record that begins later cannot show that nothing happened
    late_news = {"kept_from": {"filings": "2023-06-01", "fomc": "2023-01-01", "news": "2024-03-01"}}
    assert ks._nothing(day, late_news, False) == ("No company filing or Federal Reserve decision is on record for that day; "
                                                   "the headlines kept here begin after that day, so they cannot show whether there was one.")
    assert ks._nothing(day, late_news, True) == "当天没有公司公告和美联储决议的记录；这里保存的新闻是从那天以后才开始的，看不出当天有没有。"
    nothing_yet = {"kept_from": {"filings": "2024-02-01", "fomc": "2024-02-01", "news": "2024-03-01"}}
    assert ks._nothing(day, nothing_yet, False) == ("The company filings, Federal Reserve decision days and headlines kept here begin "
                                                     "after that day, so they cannot show whether there was one.")
    assert ks._nothing(day, nothing_yet, True) == "这里保存的公司公告、美联储决议和新闻是从那天以后才开始的，看不出当天有没有。"
    # ... nor can one that holds nothing for the ticker
    fund = {"kept_from": {"filings": None, "fomc": "2023-01-01", "news": None}}
    assert ks._nothing(day, fund, False) == ("No Federal Reserve decision is on record for that day; no company filings or headlines "
                                              "could be found here for this ticker, so whether there were any that day cannot be told.")
    assert ks._nothing(day, fund, True) == "当天没有美联储决议的记录；这里查不到这个代码的公司公告和新闻，看不出当天有没有。"
    # the fund that stands for the market: company filings and headlines are beside the point
    assert ks._nothing(day, {**fund, "is_market": True}, False) == "No Federal Reserve decision is on record for that day."
    assert ks._nothing(day, {"kept_from": {"filings": None, "fomc": None, "news": None}, "is_market": True}, False) == ""
    # the Fed's calendar missing: nothing is claimed about it
    no_fed = {"kept_from": {"filings": "2023-06-01", "fomc": None, "news": "2023-12-01"}}
    assert ks._nothing(day, no_fed, False) == "No company filing or headline is on record for that day."


def test_a_day_sentence_without_any_record_words_has_no_loose_space():
    f = ks.build(BARS, A, B, is_market=True)                           # no market series, no records, no Fed calendar
    line = [x for x in ks.sentences(f, "en") if x.startswith("The biggest one-day rise")][0]
    assert line == "The biggest one-day rise was +5.77% on 2024-01-18."


def test_usual_move_and_busiest_day():
    closes = [100 + (k % 2) for k in range(60)]
    vols = [1000] * 60
    vols[40] = 5000
    bars = make_bars(closes, volumes=vols)
    days = [b[0] for b in bars]
    f = ks.build(bars, days[20], days[59])
    assert f["usual"] is not None and 0.9 < f["usual"] < 1.1
    assert f["busiest"] == {"date": days[40], "times": round(5000 / ((39 * 1000 + 5000) / 40), 1)}
    assert ks.build(bars, days[41], days[59])["busiest"] is None        # no day stands out
    assert ks.build(bars, days[50], days[59])["usual"] is None          # fewer than twenty days


def test_averages_and_their_crossings():
    # 260 days creeping up (MA50 above MA200), a slide that pulls MA50 under MA200, then a climb that brings it back
    closes = [100 + k * 0.01 for k in range(260)] + [102.6 - k * 0.5 for k in range(1, 61)] + [72.6 + k * 1.0 for k in range(1, 121)]
    bars = make_bars(closes)
    days = [b[0] for b in bars]
    f = ks.build(bars, days[250], days[-1])
    ma = f["ma"]
    assert ma["ma50"] == round(sum(closes[-50:]) / 50, 2) and ma["ma200"] == round(sum(closes[-200:]) / 200, 2)
    assert ma["above50"] and ma["above200"]
    assert [c["up"] for c in ma["crosses"]] == [False, True] and ma["cross_count"] == 2
    assert ma["crosses"][0]["date"] < ma["crosses"][1]["date"]
    assert ks.build(bars, days[0], days[30])["ma"] is None              # fewer than fifty closes so far
    short = ks.build(bars, days[40], days[60])["ma"]
    assert short["ma200"] is None and short["above200"] is None and short["crosses"] == []


def test_dividends_inside_the_stretch_only():
    divs = [{"ex_date": A, "amount": 0.5}, {"ex_date": DAYS[12], "amount": 0.5}, {"ex_date": B, "amount": 0.25},
            {"ex_date": DAYS[25], "amount": 0.5}, {"ex_date": DAYS[14], "amount": None}]
    f = ks.build(BARS, A, B, dividends=divs)
    assert f["dividends"] == {"count": 2, "total": 0.75, "pct": 0.8}    # the first day's is already in its open
    assert ks.build(BARS, A, B, dividends=[])["dividends"] is None


# ── sentences ──

def full_facts():
    filings = [(datetime(2024, 1, 17, 16, 30), "8-K", ["2.02"], "u"), (datetime(2023, 6, 1, 9, 0), "10-Q", [], "u")]
    news = [("2024-01-22", "It fell", "u", "Wire"), ("2023-12-01", "Old", "u", "X")]
    divs = [{"ex_date": DAYS[12], "amount": 0.5}]
    return ks.build(BARS, A, B, MARKET, dividends=divs, filings=filings, fomc={"2024-01-22", "2023-01-01"}, news=news)


def test_both_languages_carry_the_same_numbers():
    f = full_facts()
    en, zh = ks.sentences(f, "en"), ks.sentences(f, "zh")
    assert len(en) == len(zh)
    assert ks.numbers("\n".join(zh)) <= ks.numbers("\n".join(en))
    text = " ".join(en)
    assert "From 2024-01-15 to 2024-01-26: 10 trading days." in text
    assert "a change of +4.5%" in text and "the S&P 500 fund (SPY) changed by +1.0%" in text
    assert "The deepest fall on the way, measured on closing prices, was −10.0%" in text
    assert "which does not explain a move of this size" in text and "which accounts for part of the move, not all of it" in text
    assert "form 8-K (earnings results)" in text and "a Federal Reserve interest-rate decision" in text
    assert "the headline “It fell” (Wire)" in text
    assert "1 dividend went ex-dividend in this stretch, 0.50 dollars a share, about 0.5% of the starting price. The price change above does not include it." in text
    assert "An earnings release is on record for 2024-01-18 (SEC form 8-K)" in text
    joined = "".join(zh)
    assert "涨了 4.5%" in joined and "跌了" in joined and "大盘的变动只能解释这次跌幅的一部分" in joined
    assert "美联储公布利率决议" in joined and "新闻标题“It fell”（Wire）" in joined


def test_sentences_for_the_fund_that_is_the_market():
    f = ks.build(BARS, A, B, is_market=True)
    en, zh = ks.sentences(f, "en"), ks.sentences(f, "zh")
    assert "is the one used here to stand for the market" in en[1] and "SPY) changed" not in en[1]
    assert "没有别的大盘数字可比" in zh[1]
    assert "stand for the market" not in ks.sentences(ks.build(BARS, A, B), "en")[1]     # a stock without a market series


def test_tiny_dividend_is_not_called_zero_percent():
    f = ks.build(BARS, A, B, dividends=[{"ex_date": DAYS[12], "amount": 0.01}])
    assert f["dividends"]["pct"] == 0.0
    en, zh = " ".join(ks.sentences(f, "en")), "".join(ks.sentences(f, "zh"))
    assert "less than 0.1% of the starting price" in en and "about 0.0%" not in en
    assert "不到起始价的 0.1%" in zh


def test_filings_that_begin_inside_the_stretch_are_said_to():
    filings = [(datetime(2024, 1, 22, 9, 0), "10-Q", [], "u")]
    f = ks.build(BARS, A, B, filings=filings)
    assert ks.sentences(f, "en")[-1].startswith("Company filings kept here begin on 2024-01-22")


# ── the guard ──

FACTS = ("From 2026-06-23 to 2026-12-04: 116 trading days. The price went from 81.33 to 95.72, a change of +17.7%. "
         "The S&P 500 fund changed by −0.8%. The biggest one-day rise was +5.00% on 2026-07-28. 1,234.50 dollars.")
ALLOWED, PCT = ks.numbers(FACTS), ks.percents(FACTS)


def test_numbers_have_one_spelling():
    assert ks.numbers("5.00% and 5% and 05") == {"5"}
    assert ks.numbers("1,234.50 and 0.80 and 0.0200") == {"1234.5", "0.8", "0.02"}
    assert {"2026", "6", "23", "116", "81.33", "17.7", "0.8", "5", "7", "28", "1234.5", "500"} <= ALLOWED
    assert PCT == {"17.7", "0.8", "5"}
    assert ks.percents("涨了 3.5％，又涨 2 个百分点，rose 4 percent") == {"3.5", "2", "4"}


def test_check_accepts_the_facts_and_dates_in_words():
    assert ks.check("The price rose 17.7% from 81.33 to 95.72 over 116 trading days; on July 28, 2026 it rose 5%.", "en", ALLOWED) is None
    assert ks.check("股价从 81.33 涨到 95.72，涨了 17.7%；2026 年 7 月 28 日单日涨了 5.00%，两天后回落。", "zh", ALLOWED) is None
    assert ks.check("Two days later it fell; 3 days after that it rose.", "en", ALLOWED) is None       # small bare counts


def test_check_refuses_new_numbers():
    assert "18.5" in ks.check("The price rose 18.5%.", "en", ALLOWED)
    assert "3" in ks.check("It fell 3% the next day.", "en", ALLOWED)            # a small number as a percentage
    assert "9" in ks.check("It cost $9 then.", "en", ALLOWED)                    # ... or as a price
    assert "150" in ks.check("股价可能涨到 150。", "zh", ALLOWED)
    assert ks.check("It rose 17.7% in 13 weeks.", "en", ALLOWED) is not None      # a count above ten must be a fact
    assert ks.check("It cost 9 dollars then.", "en", ALLOWED) and ks.check("当时是 9 美元。", "zh", ALLOWED)


def test_a_percentage_must_be_one_of_the_facts_percentages():
    assert ks.check("It rose 12% by December.", "en", ALLOWED) is None            # without the typed set: 12 is a month
    assert "12%" in ks.check("It rose 12% by December.", "en", ALLOWED, PCT)
    assert "116%" in ks.check("涨了 116%。", "zh", ALLOWED, PCT)
    assert ks.check("It rose 17.7% in 116 days, 5.00% of it on one day.", "en", ALLOWED, PCT) is None
    assert ks.check("17.7 was the change.", "en", ALLOWED, PCT) is None            # a fact's percentage without its sign
    assert "in words" in ks.check("It rose twenty percent.", "en", ALLOWED, PCT)
    assert "in words" in ks.check("涨了百分之二十。", "zh", ALLOWED, PCT)


def test_check_refuses_forecasts_advice_and_levels():
    for text in ("95.72 is a support level.", "The price will rise from here.", "I recommend holding.", "This is a buying opportunity.",
                 "The stock is likely to recover.", "You should buy now.", "There is resistance at 95.72."):
        assert ks.check(text, "en", ALLOWED), text
    for text in ("95.72 是支撑位。", "后市看涨。", "建议继续持有。", "股价有望回升。", "预计会继续上涨。"):
        assert ks.check(text, "zh", ALLOWED), text
    assert ks.check("This is not investment advice. The price rose 17.7%.", "en", ALLOWED) is None    # a disclaimer is not advice
    assert ks.check("股价涨了 17.7%。以上不构成投资建议。", "zh", ALLOWED) is None


def test_check_refuses_words_that_name_a_cause():
    for text in ("The fall was caused by the filing.", "It rose 17.7% because of the earnings.", "The gain was driven by results.",
                 "One big gain can come from the company's own news.", "A stock can swing on its own news.", "It fell due to the report."):
        assert "caused a move" in ks.check(text, "en", ALLOWED), text
    for text in ("财报导致股价大涨。", "股价上涨是因为业绩。", "受财报影响，股价涨了 17.7%。", "业绩利好推动上涨。"):
        assert "caused a move" in ks.check(text, "zh", ALLOWED), text
    # what the facts themselves say stays allowed
    assert ks.check("The market does not explain a move of this size; the filing came on the same day, and the records here show no reason.", "en", ALLOWED) is None
    assert ks.check("大盘的变动解释不了这么大的涨幅，文件与上涨同日，这里看不出原因。", "zh", ALLOWED) is None


def test_the_closing_idea_must_fit_the_direction_of_the_stretch():
    gain_en, fall_en = "A gain over a period can hide a deep fall on the way.", "A modest fall over a stretch can hide a deeper one."
    gain_zh, fall_zh = "一段时间的总体上涨可以掩盖途中很深的回落。", "一段时间的累计跌幅可能掩盖途中更深的回落。"
    assert ks.check(gain_en, "en", ALLOWED, PCT, 17.7) is None and "ended lower" in ks.check(gain_en, "en", ALLOWED, PCT, -0.8)
    assert ks.check(fall_en, "en", ALLOWED, PCT, -0.8) is None and "ended higher" in ks.check(fall_en, "en", ALLOWED, PCT, 17.7)
    assert ks.check(gain_zh, "zh", ALLOWED, PCT, 17.7) is None and "ended lower" in ks.check(gain_zh, "zh", ALLOWED, PCT, -0.8)
    assert ks.check(fall_zh, "zh", ALLOWED, PCT, -0.8) is None and "ended higher" in ks.check(fall_zh, "zh", ALLOWED, PCT, 17.7)
    for change in (None, 0.0, 0.04):                                   # unknown or flat: nothing to contradict
        assert ks.check(gain_en, "en", ALLOWED, PCT, change) is None and ks.check(fall_zh, "zh", ALLOWED, PCT, change) is None
    neutral = "The change from the first day to the last can hide a much deeper fall on the way."
    assert ks.check(neutral, "en", ALLOWED, PCT, -0.8) is None and ks.check(neutral, "en", ALLOWED, PCT, 17.7) is None


def test_write_passes_the_direction_to_the_guard():
    said = {"zh": "股价涨了 17.7%。一段时间的上涨可以掩盖途中的回落。", "en": "The price rose 17.7%. A gain over a period can hide a fall on the way."}
    ask, calls = asker(said)
    assert ks.write(LINES, ask, 17.7) is not None and len(calls) == 1
    ask, calls = asker(said, said)
    assert ks.write(LINES, ask, -17.7) is None and "ended lower" in calls[1][-1]["content"]


def test_check_refuses_empty_long_and_wrong_language():
    assert ks.check("", "en", ALLOWED) == "the text is empty"
    assert "too long" in ks.check("a" * 1051, "en", ALLOWED) and "too long" in ks.check("涨" * 401, "zh", ALLOWED)
    assert ks.check("The price rose.", "zh", ALLOWED) == "the Chinese text is not in Chinese"
    assert ks.check("股价涨了。", "en", ALLOWED) == "the English text has Chinese characters"


def test_tidy_minus_signs_and_chinese_spacing():
    assert ks.tidy("fell -3.6% from 2026-10-06 to 2026-11-20") == "fell −3.6% from 2026-10-06 to 2026-11-20"
    assert ks.tidy("从2026-10-06的779.09跌到689.81，跌了11.5%，MA50在下方", "zh") == "从 2026-10-06 的 779.09 跌到 689.81，跌了 11.5%，MA50 在下方"


def test_parse_reads_two_objects_as_one():
    assert ks.parse('{"zh": "中"}\n{"en": "E"}') == {"zh": "中", "en": "E"}
    assert ks.parse('{"zh": "中", "en": "E"}') == {"zh": "中", "en": "E"}
    assert ks.parse("no json here") is None and ks.parse('{"zh": "中"} trailing {broken') == {"zh": "中"}


# ── writing ──

LINES = {"en": ["From 2026-06-23 to 2026-12-04: 116 trading days.", "The price went from 81.33 to 95.72, a change of +17.7%."],
         "zh": ["2026-06-23 到 2026-12-04，共 116 个交易日。", "股价从 81.33 到 95.72，涨了 17.7%。"]}
GOOD = {"zh": "这一段股价从81.33涨到95.72，涨了17.7%。", "en": "The price rose 17.7%, from 81.33 to 95.72."}
BAD = {"zh": "这一段股价涨了 20%。", "en": "The price rose 20%."}


def asker(*answers):
    calls = []

    def ask(messages):
        calls.append(messages)
        return answers[len(calls) - 1]
    return ask, calls


def test_write_shows_a_text_that_passes():
    ask, calls = asker(GOOD)
    out = ks.write(LINES, ask)
    assert out == {"zh": "这一段股价从 81.33 涨到 95.72，涨了 17.7%。", "en": GOOD["en"]}
    assert len(calls) == 1 and "FACTS (English)" in calls[0][1]["content"] and "−" not in calls[0][1]["content"]


def test_write_asks_once_more_with_the_reason():
    ask, calls = asker(BAD, GOOD)
    assert ks.write(LINES, ask)["en"] == GOOD["en"]
    assert len(calls) == 2 and "numbers that are not in the facts: 20" in calls[1][-1]["content"]
    assert calls[1][2]["role"] == "assistant"


def test_write_gives_up_after_two_refusals_or_no_answer():
    ask, calls = asker(BAD, BAD)
    assert ks.write(LINES, ask) is None and len(calls) == 2
    ask, calls = asker(None)
    assert ks.write(LINES, ask) is None and len(calls) == 1
    ask, calls = asker({"zh": GOOD["zh"]}, {"zh": GOOD["zh"]})          # one language missing is a refusal too
    assert ks.write(LINES, ask) is None and len(calls) == 2


# ── story ──

@pytest.fixture(autouse=True)
def nothing_kept():
    ks._kept.clear()


def records(complete=True, filings=((datetime(2023, 6, 1, 9, 0), "10-Q", [], "u"),)):
    return lambda sym: {"market": MARKET, "dividends": [], "filings": list(filings), "fomc": {"2023-01-01"}, "news": [], "complete": complete}


def retell(messages):
    """A stand-in AI that says the stretch's first fact back in both languages."""
    en, zh = messages[1]["content"].split("\n\nAnswer with")[0].split("\n\nFACTS (Chinese, the same facts)\n")
    return {"en": en.split("\n")[1], "zh": zh.split("\n")[0]}


def test_story_answers_in_the_language_asked_for_and_keeps_the_answer():
    calls = []

    def ask(messages):
        calls.append(1)
        return retell(messages)
    sat = (date.fromisoformat(B) + timedelta(days=1)).isoformat()
    r = ks.story("KO", A, sat, "zh", bars_fn=lambda s: BARS, records_fn=records(), ask=ask)
    assert (r["symbol"], r["start"], r["end"], r["days"], r["lang"]) == ("KO", A, B, 10, "zh")
    assert r["facts"][0].startswith("股价从第一天的开盘价 100.00") and r["text"].startswith("2024-01-15 到 2024-01-26")
    assert not [line for line in r["facts"] if "个交易日" in line]          # the heading's sentence is not repeated
    again = ks.story("KO", A, B, "en", bars_fn=lambda s: BARS, records_fn=records(), ask=ask)     # the same trading days
    assert again["lang"] == "en" and again["text"].startswith("From 2024-01-15 to 2024-01-26") and len(calls) == 1
    assert ks.story("KO", A, B, "fr", bars_fn=lambda s: BARS, records_fn=records(), ask=ask)["lang"] == "en"


def test_story_without_ai_text_still_has_the_facts_and_is_tried_again_soon(monkeypatch):
    clock = {"t": 1000.0}
    monkeypatch.setattr(ks.time, "time", lambda: clock["t"])
    calls = []

    def silent(messages):
        calls.append(1)
        return None
    r = ks.story("KO", A, B, "en", bars_fn=lambda s: BARS, records_fn=records(), ask=silent)
    assert r["text"] is None and len(r["facts"]) >= 4
    ks.story("KO", A, B, "en", bars_fn=lambda s: BARS, records_fn=records(), ask=silent)
    assert len(calls) == 1                                            # kept for a few minutes
    clock["t"] += ks.KEEP_PARTIAL + 1
    ks.story("KO", A, B, "en", bars_fn=lambda s: BARS, records_fn=records(), ask=silent)
    assert len(calls) == 2


def test_story_with_slow_or_empty_records_is_not_kept_for_a_day(monkeypatch):
    clock = {"t": 1000.0}
    monkeypatch.setattr(ks.time, "time", lambda: clock["t"])
    for rec in (records(complete=False), records(filings=())):
        ks._kept.clear()
        calls = []

        def ask(messages):
            calls.append(1)
            return retell(messages)
        ks.story("KO", A, B, "en", bars_fn=lambda s: BARS, records_fn=rec, ask=ask)
        clock["t"] += ks.KEEP_PARTIAL + 1
        ks.story("KO", A, B, "en", bars_fn=lambda s: BARS, records_fn=rec, ask=ask)
        assert len(calls) == 2
    ks._kept.clear()
    calls = []
    ks.story("KO", A, B, "en", bars_fn=lambda s: BARS, records_fn=records(), ask=lambda m: calls.append(1) or retell(m))
    clock["t"] += ks.KEEP_PARTIAL + 1
    ks.story("KO", A, B, "en", bars_fn=lambda s: BARS, records_fn=records(), ask=lambda m: calls.append(1) or retell(m))
    assert len(calls) == 1                                            # complete: kept for the day


def test_story_tells_the_market_fund_as_the_market():
    seen = {}

    def ask(messages):
        seen["facts"] = messages[1]["content"]
        return retell(messages)
    ks.story("SPY", A, B, "en", bars_fn=lambda s: BARS, records_fn=lambda s: {"market": None, "complete": True}, ask=ask)
    assert "stand for the market" in seen["facts"]


def test_story_errors():
    with pytest.raises(ks.NoHistory):
        ks.story("NOPE", A, B, bars_fn=lambda s: [], records_fn=records(), ask=retell)
    with pytest.raises(ks.TooShort):
        ks.story("KO", DAYS[10], DAYS[12], bars_fn=lambda s: BARS, records_fn=records(), ask=retell)
    with pytest.raises(ks.TooShort):
        ks.story("KO", "2030-01-01", "2030-06-01", bars_fn=lambda s: BARS, records_fn=records(), ask=retell)


# ── the route ──

def body(start=A, end=B, lang="en"):
    return route.StoryBody(start=start, end=end, lang=lang)


@needs_route
def test_route_checks_its_input(monkeypatch):
    monkeypatch.setattr(ks, "story", lambda sym, a, b, lang: {"symbol": sym, "start": a, "end": b, "lang": lang})
    assert route.chart_story("brk-b", body(lang="zh")) == {"symbol": "BRK.B", "start": A, "end": B, "lang": "zh"}
    assert route.chart_story("KO", body(lang="ja"))["lang"] == "en"
    for sym, b in (("KO$", body()), ("KO", body(start="2024-1-5")), ("KO", body(end="2024-02-30")), ("KO", body(start=B, end=A)),
                   ("KO", body(start="x"))):
        with pytest.raises(HTTPException) as e:
            route.chart_story(sym, b)
        assert e.value.status_code == 400


@needs_route
def test_route_maps_the_service_errors(monkeypatch):
    def raises(exc):
        def story(*a):
            raise exc
        return story
    for exc, status in ((ks.NoHistory("X"), 404), (ks.TooShort(), 400), (RuntimeError("boom"), 500)):
        monkeypatch.setattr(ks, "story", raises(exc))
        with pytest.raises(HTTPException) as e:
            route.chart_story("KO", body())
        assert e.value.status_code == status


def test_the_story_path_has_its_own_limits():
    import security
    assert security._rule_for("/api/us/chart-story/KO", "POST")[0] == "/api/us/chart-story"
    assert security._rule_for("/api/us/chart-story/KO", "GET")[0] == "/api/"
    assert [r for r in security.GLOBAL_RULES if r[0] == "/api/us/chart-story"]
