"""The research record: the trial log sorted into experiments, repeats told from new candidates."""
from research import trial_log as tl


def _log():
    risk = [n for e in tl.EXPERIMENTS if e["key"] == "risk_layer" for n in e["names"]]
    first = [{"name": n, "result": {"cagr": 9.0, "max_drawdown": -50.0}} for n in risk]
    again = [{"name": n, "result": {"cagr": 9.4 if "trend" not in n else 8.9, "max_drawdown": -57.7 if "trend" not in n else -31.1}} for n in risk]
    return first + [
        {"name": "dev index + trend rule", "result": {"cagr": 7.83, "max_drawdown": -16.6}},
        {"name": "dev index + trend rule (T-bill cash)", "result": {"cagr": 7.97, "max_drawdown": -16.5}},
    ] + again + [{"name": "something tried later", "result": {"cagr": 1.0}}]


def test_runs_repeats_and_candidates_are_counted_apart():
    out = tl.build(_log(), 27, 7)
    assert out["runs"] == 19 and out["candidates"] == 7 + 1 + 1 and out["repeats"] == 10
    rows = {r["key"]: r for r in out["experiments"]}
    assert list(rows) == ["risk_layer", "index_trend"]                      # only what the log holds, in the table's order
    # seven risk controls; the rule without any of them is the baseline, a candidate counted elsewhere
    assert rows["risk_layer"]["runs"] == 16 and rows["risk_layer"]["candidates"] == 7 and rows["risk_layer"]["repeats"] == 9
    # the same rule with cash earning interest is the earlier candidate measured again, not a second idea
    assert rows["index_trend"]["runs"] == 2 and rows["index_trend"]["candidates"] == 1
    assert out["factors"] == {"tested": 27, "in_use": 7}


def test_figures_come_from_the_last_run_of_a_name():
    rows = {r["key"]: r for r in tl.build(_log())["experiments"]}
    f = rows["risk_layer"]["figures"]
    assert f["base"] == 9.4 and f["trend"] == 8.9 and f["trend_drop"] == -31.1     # the corrected run, not the first
    assert rows["index_trend"]["figures"] == {"cagr": 7.97, "drop": -16.5}
    assert rows["risk_layer"]["verdict"] == "partly" and rows["index_trend"]["verdict"] == "replaced"


def test_a_trial_nobody_has_described_still_shows():
    out = tl.build(_log())
    assert out["unassigned"] == ["something tried later"] and "factors" not in out


def test_a_missing_or_odd_log_gives_no_block_and_no_crash():
    assert tl.build(None) is None and tl.build([]) is None and tl.build({"a": 1}) is None
    out = tl.build([{"name": "dev optimiser enhanced", "result": "not a dict"}, "junk", {"name": "dev optimiser enhanced", "result": {"active": True}}])
    row = out["experiments"][0]
    assert out["runs"] == 2 and row["key"] == "optimiser" and row["candidates"] == 1
    assert row["figures"] == {"enhanced": None, "concentrated": None}             # a flag is not a figure


def test_every_experiment_has_a_known_verdict_and_names_nobody_else_claims():
    seen = set()
    for e in tl.EXPERIMENTS:
        assert e["verdict"] in ("not_adopted", "partly", "replaced", "info")
        assert not seen & set(e["names"]) and set(e.get("same_as", ())) <= set(e["names"])
        assert all(name in e["names"] for name, _ in e["figures"].values())
        seen |= set(e["names"])
