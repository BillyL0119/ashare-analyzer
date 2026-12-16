"""Ex-dividend events on the A-share calendar: cninfo's 派息比例 (CNY per 10 shares) is sometimes a share-count
adjusted figure, 1.999568 for a declared 2 yuan, and was printed as it came. No network."""
import json

import pytest

import stubs
stubs.stub()

from routers import calendar  # noqa: E402


def test_amount_reads_like_the_declared_one():
    assert calendar.dividend_titles(1.999568) == ("分红除权（每10股派2元）", "Ex-dividend (CNY 2 per 10 shares)")
    assert calendar.dividend_titles(4.2) == ("分红除权（每10股派4.2元）", "Ex-dividend (CNY 4.2 per 10 shares)")
    assert calendar.dividend_titles("1.835")[1] == "Ex-dividend (CNY 1.835 per 10 shares)"   # declared to 3 places
    assert calendar.dividend_titles(276.73)[0] == "分红除权（每10股派276.73元）"
    assert calendar.dividend_titles(10.0)[0] == "分红除权（每10股派10元）"


@pytest.mark.parametrize("ratio", [None, "", "nan", float("nan"), 0, -1.5, "--"])
def test_no_amount_gives_the_plain_title(ratio):
    assert calendar.dividend_titles(ratio) == ("分红除权", "Ex-dividend")


def test_a_saved_build_in_the_old_format_is_rebuilt_at_once(tmp_path, monkeypatch):
    path = tmp_path / "calendar.json"
    monkeypatch.setattr(calendar, "_DISK", str(path))
    monkeypatch.setattr(calendar, "_cache_data", None)
    monkeypatch.setattr(calendar, "_cache_ts", 0)

    old = {"events": [{"title": "分红除权（每10股派1.999568元）"}], "updated": "2026-12-15 08:00"}
    path.write_text(json.dumps(old), encoding="utf-8")
    calendar._load_disk()
    assert calendar._cache_data == old          # still answered while the new build runs
    assert calendar._cache_ts == 0              # but out of date whatever the file's age

    path.write_text(json.dumps({**old, "v": calendar._FORMAT}), encoding="utf-8")
    calendar._load_disk()
    assert calendar._cache_ts > 0
