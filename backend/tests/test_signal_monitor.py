"""The weekly archive of the ranking and the live check of the signal against what the stocks then did."""
import numpy as np

from research import archive, signal_monitor as sm


def ranking(as_of, n=120, reverse=False):
    order = list(range(n))[::-1] if reverse else list(range(n))
    return {"as_of": as_of, "generated_at": as_of + "T10:00:00", "trend": {"split": {"fraction_now": 0.6}},
            "ranking": [{"rank": k + 1, "ticker": f"S{j:03d}", "sector": "Tech", "top": k < 50, "keep": k < 60} for k, j in enumerate(order)]}


def test_spearman_matches_known_values_and_handles_ties():
    a = np.arange(40.0)
    assert sm.spearman(a, a * 3 + 1) == 1.0
    assert round(sm.spearman(a, -a), 6) == -1.0
    assert sm.spearman(a[:10], a[:10]) is None                         # too few stocks to mean anything
    b = np.array([1.0] * 20 + [2.0] * 20)
    assert 0.8 < sm.spearman(a, b) < 0.9                               # two tied groups: average ranks
    assert sm.spearman(a, np.ones(40)) is None


def test_archive_keeps_the_first_file_of_a_date(tmp_path):
    first = archive.save(ranking("2026-11-27"), str(tmp_path))
    assert first and archive.save(ranking("2026-11-27", reverse=True), str(tmp_path)) is None
    archive.save(ranking("2026-11-20"), str(tmp_path))
    kept = archive.load_all(str(tmp_path))
    assert [a["as_of"] for a in kept] == ["2026-11-20", "2026-11-27"]
    assert kept[1]["rows"][0] == ["S000", 1, "A", "Tech"] and kept[1]["invested_share"] == 0.6
    levels = [r[2] for r in kept[1]["rows"]]
    assert levels.count("A") == 50 and levels.count("B") == 10 and levels[84] == "D" and levels[83] == "C"
    (tmp_path / "ranking_2026-12-04.json.gz").write_bytes(b"not a gzip file")
    assert len(archive.load_all(str(tmp_path))) == 2                    # a broken file is skipped, not fatal


def test_steps_do_not_overlap():
    arch = [{"as_of": d} for d in ("2026-11-27", "2026-12-04", "2026-12-11", "2026-12-26", "2027-01-02", "2027-01-23", "2027-01-30")]
    steps = sm.steps_of(arch)
    assert [(a["as_of"], b["as_of"]) for a, b in steps] == [("2026-11-27", "2026-12-26"), ("2026-12-26", "2027-01-23")]
    assert sm.steps_of(arch[:3]) == []


def test_live_ic_reads_the_published_ranking_against_what_happened():
    n = 120
    tickers = [f"S{j:03d}" for j in range(n)]
    dates = ["2026-11-27", "2026-12-04", "2026-12-28", "2027-01-29"]
    adj = np.ones((4, n))
    adj[2] = 1 + (n - np.arange(n)) / 1000.0            # the best-ranked stock rose most in the first step
    adj[3] = adj[2] * (1 + np.arange(n) / 1000.0)       # and least in the second
    adj[2, 5] = np.nan                                  # one stock stopped trading: it keeps its last price
    kept = [archive.compact(ranking(d)) for d in dates[:1] + dates[2:]]
    out = sm.build(kept, dates, tickers, adj, backtest={"mean": 0.014, "sd": 0.106})
    first, second = out["steps"]
    assert 0.94 < first["ic"] < 0.97            # perfect but for the one that stopped (counted at its last price: no gain)
    assert second["ic"] < -0.999 and second["stocks"] == n - 1          # it has no price to start the second step from
    assert first["stocks"] == n and first["levels"]["A"] > 0 > first["levels"]["D"]
    assert out["archives"] == 3 and out["positive"] == 1 and abs(out["mean_ic"]) < 0.03
    assert abs(out["z_vs_backtest"]) < 2 and out["backtest"]["sd"] == 0.106


def test_nothing_to_report_before_the_first_month():
    out = sm.build([archive.compact(ranking("2026-11-27"))], ["2026-11-27"], ["S000"], np.ones((1, 1)), backtest=None)
    assert out["steps"] == [] and out["mean_ic"] is None and out["first"] == "2026-11-27"
    assert sm.build([], [], [], np.ones((0, 0)))["first"] is None
