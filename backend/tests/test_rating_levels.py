"""Single-stock rating levels (research/rating_study.py) follow the desk rule: top 50, rest of the top 30%, middle, bottom 30%."""
import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("pandas", minversion="1.0")


def test_levels_follow_the_desk_rule():
    from research.rating_study import levels_of
    order = np.arange(1000)[::-1]                       # best first
    lv = levels_of(order, 1000)
    by_rank = [lv[int(j)] for j in order]
    assert by_rank[:50] == ["A"] * 50
    assert set(by_rank[50:300]) == {"B"} and by_rank[300] == "C"
    assert by_rank[699] == "C" and set(by_rank[700:]) == {"D"}


def test_small_universe_keeps_top_50_as_a():
    from research.rating_study import levels_of
    lv = levels_of(np.arange(100), 100)
    assert [lv[j] for j in range(50)] == ["A"] * 50 and lv[50] == "C" and lv[99] == "D"
