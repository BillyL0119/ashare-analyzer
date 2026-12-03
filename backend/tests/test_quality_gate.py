"""The check before the desk file is uploaded: a normal week passes, a broken download does not."""
import copy

from research import quality_gate as qg

SECTORS = ["Tech", "Energy", "Health", "Banks", "Shops", "Power"]


def make(as_of="2026-11-27", n=960, shift=0):
    rows = []
    for k in range(n):
        j = (k + shift) % n                      # shift > 0 rotates who is at the top
        rows.append({"rank": k + 1, "ticker": f"T{j:04d}", "sector": SECTORS[j % len(SECTORS)], "mcap_bn": 50.0,
                     "top": k < 50, "keep": k < 288, "metrics": {"pe": 15.0, "fcf_yield": 4.0, "roe": 12.0},
                     **({"risk": {"tail_share": 2.0}} if k < 50 else {})})
    live = {"started": "2026-11-20", "as_of": as_of, "reviews": [{"date": "2026-11-20", "bought": ["A"], "sold": []}],
            "series": [{"date": "2026-11-20", "model": 100.0, "index": 100.0}, {"date": as_of, "model": 101.0, "index": 100.5}]}
    return {"as_of": as_of, "ranking": rows, "trend": {"split": {"fraction_now": 0.6}}, "validation": {"x": 1}, "rating": {"x": 1},
            "portfolio_risk": {"x": 1}, "live": live, "exposure": {"x": 1}, "evidence": {"x": 1}}


def names(result, key="problems"):
    return [c["name"] for c in result[key]]


def test_a_normal_week_passes():
    old, new = make("2026-11-27"), make("2026-12-04", shift=3)        # three names rotate out of the top 50
    r = qg.check(new, old, today="2026-12-05", refreshed=True)
    assert r["problems"] == [] and r["warnings"] == []
    by = {c["name"]: c["detail"] for c in r["checks"]}
    assert by["top 50"].startswith("3 of 50 replaced") and "0.981 over 960 stocks" in by["ranking"]
    s = qg.summary(r)
    assert s["passed"] == s["total"] and s["compared_with"] == "2026-11-27"


def test_the_first_file_needs_no_predecessor():
    r = qg.check(make(), None, today="2026-11-28")
    assert r["problems"] == []


def test_data_that_did_not_advance_after_a_download_is_blocked():
    old = make("2026-11-27")
    stale = qg.check(make("2026-11-27"), old, today="2026-12-12", refreshed=True)       # two weeks old after a "fresh" download
    assert names(stale) == ["date"]
    assert qg.check(make("2026-11-27"), old, today="2026-12-12", refreshed=False)["problems"] == []   # a rebuild of the same data
    back = qg.check(make("2026-11-20"), old, today="2026-11-28")
    assert "date" in names(back)


def test_a_shrunken_universe_is_blocked():
    r = qg.check(make("2026-12-04", n=700), make("2026-11-27"), today="2026-12-05")
    assert "universe" in names(r)


def test_a_reshuffled_top_fifty_is_blocked():
    r = qg.check(make("2026-12-04", shift=400), make("2026-11-27"), today="2026-12-05")
    assert {"top 50", "ranking"} <= set(names(r))


def test_the_ranking_checks_need_two_files_close_in_time():
    r = qg.check(make("2027-02-05", shift=400), make("2026-11-27"), today="2027-02-06")
    assert "top 50" not in [c["name"] for c in r["checks"]]            # ten weeks apart: turnover says nothing


def test_a_block_that_vanished_is_blocked():
    new = make("2026-12-04")
    new["rating"] = None
    assert names(qg.check(new, make("2026-11-27"), today="2026-12-05")) == ["shape"]
    first = make()
    first["evidence"] = None                                             # a block no earlier file had is not required
    assert qg.check(first, None, today="2026-11-28")["problems"] == []


def test_blank_fundamentals_and_missing_risk_are_blocked():
    new = make("2026-12-04")
    for row in new["ranking"][100:160]:
        row["metrics"] = {"pe": None, "fcf_yield": None, "roe": None}
    assert "blanks" in names(qg.check(new, make("2026-11-27"), today="2026-12-05"))
    new = make("2026-12-04")
    del new["ranking"][7]["risk"]
    assert "blanks" in names(qg.check(new, make("2026-11-27"), today="2026-12-05"))


def test_a_total_market_value_jump_is_blocked():
    new = make("2026-12-04")
    for row in new["ranking"]:
        row["mcap_bn"] = 50_000.0                                       # dollars read as thousands
    assert "size" in names(qg.check(new, make("2026-11-27"), today="2026-12-05"))


def test_the_live_record_may_not_be_rewritten():
    old, new = make("2026-11-27"), make("2026-12-04")
    new["live"]["started"] = "2026-12-04"
    assert "record" in names(qg.check(new, old, today="2026-12-05"))
    new = make("2026-12-04")
    new["live"]["reviews"] = [{"date": "2026-11-20", "bought": ["B"], "sold": []}]
    assert "record" in names(qg.check(new, old, today="2026-12-05"))
    new = make("2026-12-04")
    new["live"]["reviews"].append({"date": "2026-12-04", "bought": ["C"], "sold": ["A"]})          # a new review is fine
    assert qg.check(new, old, today="2026-12-05")["problems"] == []


def test_a_revised_past_value_is_a_warning_only():
    old = make("2026-11-27")
    old["live"]["series"].insert(1, {"date": "2026-11-24", "model": 100.4, "index": 100.2})
    new = copy.deepcopy(old)
    new["as_of"] = new["live"]["as_of"] = "2026-12-04"
    new["live"]["series"][1]["model"] = 102.0
    r = qg.check(new, old, today="2026-12-05")
    assert r["problems"] == [] and names(r, "warnings") == ["record values"]


def test_main_writes_the_tally_and_fails_on_a_problem(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(qg, "DATA", str(tmp_path))
    (tmp_path / "signals.prev.json").write_text(json.dumps(make("2026-11-27")))
    (tmp_path / "signals.json").write_text(json.dumps(make("2026-11-27")))
    assert qg.main([]) == 0
    assert json.loads((tmp_path / "signals.json").read_text())["quality"]["passed"] >= 9
    (tmp_path / "signals.json").write_text(json.dumps(make("2026-11-27", n=500)))
    assert qg.main([]) == 1
