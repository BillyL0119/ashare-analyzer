"""今日大事: the checks on the model's answer, the plain version and the schedule (services/daily_events.py)."""
from datetime import datetime

from services import daily_events as D

FACTS = [("F1", "S&P 500 +0.73% to 7398.22", {}), ("F2", "Best sector Technology +1.68%; worst sector Utilities -0.92%", {}),
         ("M1", "SNAP (Snap Inc.) +9.07% at 5.84", {"ticker": "SNAP"}),
         ("N1", "[CNBC] Nvidia names new compliance chief", {})]
TOPICS = {"nyse": {"desc": "the stock market", "lg": "/a-lg.webp", "sm": "/a-sm.webp"},
          "fed": {"desc": "the Fed", "lg": "/b-lg.webp", "sm": "/b-sm.webp", "sectors": []}}


def event(**over):
    e = {"facts": ["F1"], "kind": "market", "ticker": None, "topic": "nyse",
         "zh": {"title": "标普 500 上涨 0.73%", "text": "科技板块涨得最多。这说明投资者更看好成长股。"},
         "en": {"title": "S&P 500 up 0.73%", "text": "Technology rose the most. Investors favoured growth."},
         "ja": {"title": "S&P500が0.73%上昇", "text": "テクノロジーが最も上昇しました。"},
         "ko": {"title": "S&P 500 0.73% 상승", "text": "기술 업종이 가장 많이 올랐습니다."},
         "fr": {"title": "Le S&P 500 gagne 0,73 %", "text": "La technologie a le plus progressé."}}
    e.update(over)
    return e


def test_a_clean_answer_passes():
    out = D.validate({"events": [event(), event(facts=["M1"], kind="company", ticker="snap"), event(), event()]}, FACTS, TOPICS)
    assert out and len(out) == 4
    assert out[1]["ticker"] == "SNAP" and out[0]["topic"] == "nyse"


def test_numbers_not_in_the_facts_are_refused():
    bad = event(en={"title": "S&P 500 up 2.5%", "text": "A big day."})
    assert D.validate({"events": [bad, event(), event(), event()]}, FACTS, TOPICS) is None


def test_unknown_fact_ids_wrong_script_and_advice_are_refused():
    assert D.validate({"events": [event(facts=["X9"]), event(), event(), event()]}, FACTS, TOPICS) is None
    wrong_script = event(fr={"title": "标普上涨", "text": "中文"})
    assert D.validate({"events": [wrong_script, event(), event(), event()]}, FACTS, TOPICS) is None
    advice = event(en={"title": "S&P 500 up 0.73%", "text": "You should buy tech now."})
    assert D.validate({"events": [advice, event(), event(), event()]}, FACTS, TOPICS) is None
    assert D.validate({"events": [event(), event()]}, FACTS, TOPICS) is None            # fewer than four


def test_a_ticker_must_come_from_the_facts():
    names = {"TSLA": "Tesla, Inc.", "NVDA": "NVIDIA Corporation", "F": "Ford Motor Company"}.get
    facts = FACTS + [("N2", "[BBC] Ford to end car production in Germany", {})]
    out = D.validate({"events": [event(ticker="TSLA"), event(facts=["N1"], ticker="NVDA"), event(facts=["N2"], ticker="F"),
                                 event(facts=["N2"], ticker="GM")]}, facts, TOPICS, name_of=names)
    assert out[0]["ticker"] is None                     # Tesla is not in the cited facts
    assert out[1]["ticker"] == "NVDA"                   # "Nvidia" is named in the cited headline
    assert out[2]["ticker"] == "F"                      # Ford -> F
    assert out[3]["ticker"] is None                     # GM's name is not in the cited facts


def test_plain_version_needs_no_model():
    ov = {"indices": [{"name": "S&P 500", "pct": 0.73, "price": 7398.22}],
          "sectors": [{"name": "Technology", "pct": 1.68}, {"name": "Utilities", "pct": -0.92}],
          "gainers": [{"symbol": "SNAP", "name": "Snap", "pct": 9.07, "price": 5.84}, {"symbol": "HOOD", "name": "Robinhood", "pct": 8.3, "price": 75}],
          "losers": [{"symbol": "MSFT", "name": "Microsoft", "pct": -2.9, "price": 472}]}
    out = D.plain_events(FACTS, ov)
    assert [e["kind"] for e in out] == ["market", "company", "company", "company"]
    assert out[0]["zh"]["title"] == "标普 500 +0.73%" and "科技" in out[0]["zh"]["text"]
    assert out[3]["ticker"] == "MSFT" and all(e[lang]["title"] for e in out for lang in D.LANGS)


def test_schedule_builds_once_after_each_close():
    ny = D.ET
    assert D.due(datetime(2026, 12, 1, 12, 0, tzinfo=ny), None) is True                    # nothing yet
    built_morning = {"built_at": datetime(2026, 12, 1, 9, 0, tzinfo=ny).isoformat()}
    assert D.due(datetime(2026, 12, 1, 12, 0, tzinfo=ny), built_morning) is False           # before today's close
    assert D.due(datetime(2026, 12, 1, 16, 30, tzinfo=ny), built_morning) is True           # after it
    built_evening = {"built_at": datetime(2026, 12, 1, 16, 25, tzinfo=ny).isoformat()}
    assert D.due(datetime(2026, 12, 2, 10, 0, tzinfo=ny), built_evening) is False           # next morning


def test_numbers_in_other_units_are_the_same_number():
    facts = FACTS + [("N2", "[CNBC] Job openings rose to 7.74 million; deals worth $2.14 billion", {})]
    zh = {"title": "职位空缺升至774万个", "text": "交易金额约21.4亿美元。"}
    out = D.validate({"events": [event(facts=["N2"], zh=zh), event(), event(), event()]}, facts, TOPICS)
    assert out is not None
    wrong = {"title": "职位空缺升至775万个", "text": "交易金额约21.4亿美元。"}
    assert D.validate({"events": [event(facts=["N2"], zh=wrong), event(), event(), event()]}, facts, TOPICS) is None


def test_the_model_is_asked_once_to_fix_a_number():
    import json as _json

    bad = {"events": [event(en={"title": "S&P 500 up 21%", "text": "A big day."}), event(), event(), event()]}
    good = {"events": [event(), event(), event(), event()]}

    class Fake:
        def __init__(self):
            self.calls = []
            self.chat = self
            self.completions = self

        def create(self, **kw):
            self.calls.append(kw["messages"])
            content = _json.dumps(bad if len(self.calls) == 1 else good)
            return type("R", (), {"choices": [type("C", (), {"message": type("M", (), {"content": content})()})()]})()

    fake = Fake()
    out = D.ask_model(FACTS, {"state": "closed"}, TOPICS, client=fake)
    assert out and len(fake.calls) == 2
    assert "21" in fake.calls[1][-1]["content"]          # the second request says which number to fix
