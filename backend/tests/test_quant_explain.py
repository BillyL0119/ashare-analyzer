"""AI reading of the quant desk: facts come only from the file; answers with new numbers or promises are dropped."""
import json
from types import SimpleNamespace

from services import quant_explain as qe

SIG = {
    "as_of": "2026-11-20", "generated_at": "x", "universe": {"size": 984},
    "trend": {"above": False, "gap_pct": -5.5},
    "config": {"chosen_factors": ["fcf_yield", "roe"], "top_n": 50, "keep_pct": 0.3},
    "ranking": [{"rank": 1, "ticker": "THC", "name": "Tenet Healthcare Corp", "sector": "Healthcare", "top": True},
                {"rank": 2, "ticker": "VST", "name": "Vistra Corp", "sector": "Utilities", "top": True}],
    "validation": {"dev_period": "2005-01 .. 2020-10", "candidates": ["index", "model (step E)"],
                   "dev": {"index": {"cagr": 8.97, "max_drawdown": -49.8},
                           "model (step E)": {"cagr": 9.39, "max_drawdown": -57.7}},
                   "holdout": {"index": {"cagr": 13.65, "max_drawdown": -25.2},
                               "model (step E)": {"cagr": 18.54, "max_drawdown": -22.3, "vs_cap_weight": 4.89,
                                                  "t_vs_cap_weight": 1.13}}},
}


def _sections(lang_cjk, extra=""):
    t = "大盘" if lang_cjk else "Market"
    body = ("指数在均线下方 5.5%，按趋势规则下个月持有现金。" if lang_cjk
            else "The index is 5.5% below its average; the trend rule says hold cash.") + extra
    return [{"title": t, "body": body}] * 5


def _client(payload):
    msg = SimpleNamespace(content=json.dumps(payload))
    resp = SimpleNamespace(choices=[SimpleNamespace(message=msg)])
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kw: resp)))


def test_facts_hold_only_file_data():
    f = qe.facts(SIG)
    assert "5.5% below" in f and "hold cash" in f and "THC (Tenet Healthcare Corp" in f
    assert "18.5% a year" in f and "t-statistic 1.1" in f and "would also hold cash" in f


def test_good_answer_passes():
    out = qe.generate(SIG, client=_client({"zh": _sections(True), "en": _sections(False)}))
    assert out and len(out["zh"]) == 5 and out["as_of"] == "2026-11-20"


def test_invented_number_is_rejected():
    assert qe.generate(SIG, client=_client({"zh": _sections(True, "预计明年上涨 37%。"), "en": _sections(False)})) is None


def test_promise_is_rejected():
    assert qe.generate(SIG, client=_client({"zh": _sections(True, "买这些稳赚。"), "en": _sections(False)})) is None
    assert qe.generate(SIG, client=_client({"zh": _sections(True), "en": _sections(False, " We guarantee gains.")})) is None


def test_wrong_language_is_rejected():
    assert qe.generate(SIG, client=_client({"zh": _sections(False), "en": _sections(False)})) is None


def test_the_newer_cards_reach_the_reading_only_when_their_blocks_are_there():
    assert qe.desk_facts(SIG) == []                                  # an older file: nothing added, nothing breaks
    sig = {**SIG,
           "exposure": {"giants": {"index_weight": 34.8, "held": 0}, "risk": {"tracking_error": 12.2, "bias": 1.1}},
           "evidence": {"periods": {"holdout": {"half_width_95": 8.12}}, "years_to_know": [{"edge": 1.0, "years": 288.0}, {"edge": 2.0, "years": 72.0}]},
           "costs": {"per_trade_pct": {"assumed": 0.1, "with_conversion": 1.6}, "model": {"dev": 1.73, "holdout": 1.61},
                     "trend": {"dev": 2.0, "holdout": 2.2}},
           "size_test": {"trial": 38, "passed": False, "current": {"tracking_error": 7.72}, "matched": {"tracking_error": 4.57}}}
    bet, sure, cost = qe.desk_facts(sig)                             # the one-off trial stays on its card
    assert "34.8% of its money in its 10 largest" in bet and "hold none of them" in bet and "within about 13 points" in bet
    assert "about two thirds of the time" in bet
    assert "+4.9 points a year" in sure and "from -3.2 to +13.0" in sure and "about 72 years" in sure
    assert "assume 0.1% a trade" in cost and "another 1.5% each time" in cost and "1.6 to 1.7 more points" in cost and "2.0 to 2.2 more" in cost
    text = qe.facts(sig)
    assert text.index("What the model's top 50 bet on") < text.index("Tested results") < text.index("How sure the record is")
    ok = _sections(False, " The picks hold none of the index's 10 largest companies; a conversion fee takes 1.6 to 1.7 points a year.")
    assert qe.generate(sig, client=_client({"zh": _sections(True), "en": ok}))
    assert qe.generate(SIG, client=_client({"zh": _sections(True), "en": ok})) is None      # those numbers are not in the old file
    assert qe.cache_key(sig).startswith("v12:")


def test_the_instructions_speak_to_the_reader_and_pin_the_two_ratio_sentences():
    assert "as 'you'" in qe.SYSTEM and " he " not in qe.SYSTEM and " his " not in qe.SYSTEM
    assert "大约三分之二的年份" in qe.SYSTEM and "最差的 5% 的年份" in qe.SYSTEM
    assert "Chinese sections ONLY" in qe.SYSTEM and "no Chinese characters" in qe.SYSTEM      # the first try put the
    # Chinese sentence into the English sections too; the language check refused the answer both times


def test_a_section_that_runs_over_is_asked_for_again_not_cut_mid_sentence():
    long = _sections(False, " The trend rule says hold cash." * 60)                  # about 1900 characters
    assert len(long[0]["body"]) > qe.MAX_BODY
    assert qe.generate(SIG, client=_client({"zh": _sections(True), "en": long})) is None
    fits = _sections(False, " The trend rule says hold cash." * 40)                  # about 1300: kept whole
    out = qe.generate(SIG, client=_client({"zh": _sections(True), "en": fits}))
    assert out and out["en"][0]["body"] == fits[0]["body"]
    titled = [{"title": "T" * (qe.MAX_TITLE + 1), "body": "The index is 5.5% below its average."}] * 5
    assert qe.generate(SIG, client=_client({"zh": _sections(True), "en": titled})) is None
