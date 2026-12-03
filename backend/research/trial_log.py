"""
The research record: every run in the trial log (data/sharadar/reports/trials.json), sorted into the experiments
it belonged to, with what was decided.

The log itself holds only names and numbers, and it counts every run: a run repeated after an accounting fix
(cash earning the T-bill rate instead of nothing) is in it twice. That is the cautious way to count, but it does
not say how many different things were tried or what became of them. This file says which runs were one
experiment, which names were the same candidate measured again, and the verdict. The figures the desk quotes are
read from the log, never typed here.

A name that fits no experiment is handed back as `unassigned`, so a new trial shows on the desk before anyone
has described it. Numpy-free and pandas-free on purpose: the desk file's builder and the CI tests both use it.

    build(trials, factors_tested, factors_in_use) -> the `research_log` block of signals.json
"""

# verdict: not_adopted | partly (one part kept) | replaced (adopted, later replaced by a better-measured version)
#          | info (shown beside a stock as information; takes no part in the ranking)
# names: the candidates of the experiment, by their names in the log. same_as: names that are an earlier candidate
#        measured again (not a new idea). figures: what the desk's sentence quotes -> (name, key of its result);
#        the LAST run of that name is read (the corrected one).
EXPERIMENTS = (
    {"key": "new_factors", "when": "2026-11-23", "verdict": "not_adopted",
     "names": ("dev walk-forward old 16 A baseline", "dev walk-forward old 16 E +50 names",
               "dev walk-forward old + new A baseline", "dev walk-forward old + new E +50 names"),
     "figures": {"old": ("dev walk-forward old 16 E +50 names", "vs_cap_weight"),
                 "new": ("dev walk-forward old + new E +50 names", "vs_cap_weight")}},
    {"key": "risk_layer", "when": "2026-11-23", "verdict": "partly",
     "names": ("dev risk E (current)", "dev risk + inverse-vol weights", "dev risk + sector cap 25%",
               "dev risk + vol target 15%", "dev risk + trend rule", "dev risk + inv-vol + sector cap",
               "dev risk + inv-vol + sector + trend", "dev risk + inv-vol + sector + vol target"),
     "same_as": ("dev risk E (current)",),          # the rule itself, already counted above as "old 16 E +50 names"
     "figures": {"base": ("dev risk E (current)", "cagr"), "base_drop": ("dev risk E (current)", "max_drawdown"),
                 "trend": ("dev risk + trend rule", "cagr"), "trend_drop": ("dev risk + trend rule", "max_drawdown"),
                 "inv_vol": ("dev risk + inverse-vol weights", "cagr"),
                 "inv_vol_drop": ("dev risk + inverse-vol weights", "max_drawdown"),
                 "vol_target": ("dev risk + vol target 15%", "cagr"),
                 "vol_target_drop": ("dev risk + vol target 15%", "max_drawdown")}},
    {"key": "index_trend", "when": "2026-11-23", "verdict": "replaced",
     "names": ("dev index + trend rule", "dev index + trend rule (T-bill cash)"),
     "same_as": ("dev index + trend rule (T-bill cash)",),
     "figures": {"cagr": ("dev index + trend rule (T-bill cash)", "cagr"),
                 "drop": ("dev index + trend rule (T-bill cash)", "max_drawdown")}},
    {"key": "short_interest", "when": "2026-11-23", "verdict": "info",
     "names": ("short interest study (exploratory)",),
     "figures": {"dev_t": ("short interest study (exploratory)", "large|short_interest|dev 2018-02..2020-10"),
                 "later_t": ("short interest study (exploratory)", "large|short_interest|after 2020-11 (seen)")}},
    {"key": "optimiser", "when": "2026-11-23", "verdict": "not_adopted",
     "names": ("dev optimiser enhanced", "dev optimiser concentrated"),
     "figures": {"enhanced": ("dev optimiser enhanced", "active"), "concentrated": ("dev optimiser concentrated", "active")}},
    {"key": "mid_cap", "when": "2026-11-23", "verdict": "not_adopted",
     "names": ("dev mid-cap model (one-off test)", "dev mid-cap model + trend (one-off test)"),
     "figures": {"gap": ("dev mid-cap model (one-off test)", "vs_mid_index"),
                 "with_trend": ("dev mid-cap model + trend (one-off test)", "vs_mid_index")}},
    {"key": "timing", "when": "2026-12-01", "verdict": "info",
     "names": ("dev timing factor ma_trend (one-off test)", "dev timing factor pair_cheap (one-off test)",
               "dev model E + MA filter (one-off test)", "dev model E + pair filter (one-off test)"),
     "figures": {"ma_t": ("dev timing factor ma_trend (one-off test)", "ic_t"),
                 "pair_t": ("dev timing factor pair_cheap (one-off test)", "ic_t"),
                 "ma_filter": ("dev model E + MA filter (one-off test)", "vs_model_annual"),
                 "pair_filter": ("dev model E + pair filter (one-off test)", "vs_model_annual")}},
    {"key": "size_matched", "when": "2026-12-02", "verdict": "not_adopted",
     "names": ("dev size-matched basket, 5 groups x 10 (one-off test, trial 38)",),
     "figures": {"te": ("dev size-matched basket, 5 groups x 10 (one-off test, trial 38)", "tracking_error"),
                 "te_now": ("dev size-matched basket, 5 groups x 10 (one-off test, trial 38)", "current_tracking_error")}},
)


def _number(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x else None


def build(trials, factors_tested=None, factors_in_use=None):
    """The `research_log` block: the tally of the log and one row per experiment. None when there is no log."""
    if not isinstance(trials, list) or not trials:
        return None
    names = [str(t.get("name")) for t in trials if isinstance(t, dict)]
    last = {}
    for t in trials:
        if isinstance(t, dict):
            last[str(t.get("name"))] = t.get("result")
    known = set()
    rows = []
    for e in EXPERIMENTS:
        mine = set(e["names"])
        known |= mine
        runs = sum(1 for n in names if n in mine)
        if not runs:
            continue
        seen = {n for n in names if n in mine}
        candidates = len(seen - set(e.get("same_as", ())))
        figures = {}
        for k, (name, field) in e["figures"].items():
            res = last.get(name)
            figures[k] = _number(res.get(field)) if isinstance(res, dict) else None
        rows.append({"key": e["key"], "when": e["when"], "verdict": e["verdict"], "runs": runs,
                     "candidates": candidates, "repeats": runs - candidates, "figures": figures})
    unassigned = [n for n in dict.fromkeys(names) if n not in known]
    candidates = sum(r["candidates"] for r in rows) + len(unassigned)
    out = {"runs": len(names), "candidates": candidates, "repeats": len(names) - candidates,
           "experiments": rows, "unassigned": unassigned}
    if _number(factors_tested) is not None and _number(factors_in_use) is not None:
        out["factors"] = {"tested": int(factors_tested), "in_use": int(factors_in_use)}
    return out
