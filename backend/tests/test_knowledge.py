"""Daily knowledge card (/api/knowledge/today): every card can be shown in Chinese and in English.

Category and tags are stored in Chinese; non-Chinese readers saw 宏观经济 and #经济周期 above English text. The
formula and example are stored in English; Chinese readers saw them in English. Each card now carries both.
"""
import re

import pytest

import stubs
stubs.stub()
from routers import knowledge  # noqa: E402

CARDS = knowledge.ECONOMICS_DB + knowledge.FINANCE_DB
HAN = re.compile(r"[一-鿿]")


@pytest.mark.parametrize("item", CARDS, ids=[c["topic_en"] for c in CARDS])
def test_every_card_has_both_languages(item):
    card = knowledge._card(item)
    assert card["category_en"] and not HAN.search(card["category_en"]), item["category"]
    assert len(card["tags_en"]) == len(item["tags"]), [t for t in item["tags"] if t not in knowledge.TAG_EN]
    assert all(t and not HAN.search(t) for t in card["tags_en"])
    # the stored English fields are untouched (the iOS app decodes them)
    for key in ("topic_zh", "topic_en", "category", "content_zh", "content_en", "key_formula", "example", "tags"):
        assert card[key] == item[key]
    assert HAN.search(item["key_formula_zh"]) and HAN.search(item["example_zh"])


def test_today_serves_english_category_and_tags(monkeypatch):
    import datetime
    monkeypatch.setattr(knowledge, "_beijing_date", lambda: datetime.date(2026, 12, 16))
    out = knowledge.knowledge_today()
    assert out["date"] == "2026-12-16"
    for side in ("economics", "finance"):
        card = out[side]
        assert card["category_en"] == knowledge.CATEGORY_EN[card["category"]]
        assert card["tags_en"] == [knowledge.TAG_EN[t] for t in card["tags"]]
        assert card["key_formula_zh"] and card["example_zh"]
