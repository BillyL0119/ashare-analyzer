"""
执行清单: what following the desk's rule would mean for the admin's own account, in shares.

The desk's rule (research/live_track.py, research/trend_split.py):
  stocks   hold the top N of the ranking in equal amounts; every quarter (91+ days since the last review) keep the names
           still in the top 30%, sell the rest and fill up to N from the top; amounts are reset to equal at each review
           and drift in between
  trend    five parts; each part is in stocks or in cash (Treasury bills) by its own monthly check, so the stock share
           of the money is parts in stocks / 5

Pure functions (tested without the network); routers/journal.py supplies holdings, prices and the desk file.

Modes
  start    no holdings from the rule yet: buy the top N
  review   a quarter has passed: swap names and reset the amounts to equal
  between  no swaps; only the trend share is applied (every holding scaled by the same factor), and holdings that
           dropped out of the top 30% are marked for the next review
"""
import math

REVIEW_DAYS = 91

# Brokers the action list knows (fee schedules read 2026-12-01). fx_pct: conversion fee on every buy and every sell of
# a US stock; Wealthsimple charges it in a CAD account, not in a USD account (which costs CA$10 a month instead).
BROKERS = {
    "other": {"fx_pct": 0.0},
    "wealthsimple_usd": {"fx_pct": 0.0, "monthly_fee_cad": 10.0, "dollar_orders": True},
    "wealthsimple_cad": {"fx_pct": 1.5, "dollar_orders": True},
}
MIN_TRADE = 25.0            # dollars: smaller changes are not worth a trade
DRIFT_SHARE = 0.05          # ... nor changes under 5% of one name's target amount
SMALL_PER_NAME = 100.0      # dollars per name below which the warning about too little money appears


def parts_now(split: dict, live: dict) -> dict:
    """How many trend parts are in stocks now. A part whose check day has closed counts with that day's decision (it
    is traded on the next trading day); the others keep their last decision."""
    if not split:
        return {"parts_in": 1, "parts_n": 1, "pending": []}
    by_part = {p["part"]: p for p in (live or {}).get("parts") or []}
    n_in, pending = 0, []
    for p in split.get("parts") or []:
        lv = by_part.get(p["part"]) or {}
        inv = lv["invested"] if lv.get("invested") is not None else p.get("last_invested", True)
        n_in += 1 if inv else 0
        if lv.get("invested") is not None and lv.get("changes"):
            pending.append({"part": p["part"], "to": "stocks" if inv else "cash", "trade_on": lv.get("trade_on"),
                            "close_call": bool(lv.get("close_call"))})
    return {"parts_in": n_in, "parts_n": split.get("parts_n") or len(split.get("parts") or []) or 1, "pending": pending}


def choose_mode(has_holdings: bool, days_since_review, force_review: bool = False) -> str:
    if not has_holdings:
        return "start"
    if force_review or (days_since_review is not None and days_since_review >= REVIEW_DAYS):
        return "review"
    return "between"


def _shares(amount, price, fractional):
    if price is None or price <= 0:
        return 0.0
    raw = amount / price
    return math.floor(raw * 1000) / 1000 if fractional else float(math.floor(raw + 1e-9))


def plan(*, ranking: list, held: dict, prices: dict, budget: float, parts_in: int, parts_n: int, mode: str,
         n_names: int = 50, fractional: bool = True, whole_only=(), fx_pct: float = 0.0, fewer_gap=None) -> dict:
    """ranking: the desk's rows (rank, ticker, keep, ...) best first; held: {ticker: shares} bought under the rule;
    prices: {ticker: price}; budget: money given to the rule (holdings + cash); whole_only: tickers the broker sells in
    whole shares only (fractional brokers do not offer every stock); fx_pct: conversion fee on each buy and sell;
    fewer_gap: the desk's estimate of how far a year with only n_names lands from a year with all 50 (points), for
    the warning. Returns the target and one row per ticker with the trade (shares and dollars, + buy / − sell)."""
    whole_only = {str(t).upper() for t in whole_only}
    rows_by = {r["ticker"]: r for r in ranking}
    keep = {r["ticker"] for r in ranking if r.get("keep")}
    n_names = max(1, min(int(n_names), 50))
    stock_share = parts_in / parts_n if parts_n else 1.0
    stock_money = max(0.0, budget) * stock_share
    held = {s: sh for s, sh in held.items() if sh > 1e-9}
    now_value = {s: sh * (prices.get(s) or 0) for s, sh in held.items()}

    reason, target_value = {}, {}
    if mode in ("start", "review"):
        kept = sorted((s for s in held if s in keep), key=lambda s: rows_by[s]["rank"])[:n_names] if mode == "review" else []
        names = kept + [r["ticker"] for r in ranking if r["ticker"] not in kept][: n_names - len(kept)]
        per = stock_money / len(names) if names else 0.0
        for s in names:
            target_value[s] = per
            reason[s] = "kept" if s in kept else "top"
        for s in held:
            if s not in target_value:
                target_value[s] = 0.0
                reason[s] = "dropped" if s in rows_by else "unranked"
    else:
        per = stock_money / len(held) if held else 0.0
        total_now = sum(now_value.values())
        scale = stock_money / total_now if total_now > 0 else 0.0
        kept_now = sum(v for s, v in now_value.items() if s in keep)
        out_now = total_now - kept_now
        for s in held:
            reason[s] = "kept" if s in keep else ("dropped_wait" if s in rows_by else "unranked_wait")
            if scale <= 1 or kept_now <= 0:
                target_value[s] = now_value[s] * min(scale, 1.0) if kept_now <= 0 else now_value[s] * scale
            elif s in keep:
                # new money goes only to names the rule still holds; the ones leaving at the next review are not topped up
                target_value[s] = now_value[s] * (stock_money - out_now) / kept_now
            else:
                target_value[s] = now_value[s]

    out, missing = [], []
    for s, tv in target_value.items():
        price = prices.get(s)
        now_sh = held.get(s, 0.0)
        r = rows_by.get(s) or {}
        row = {"ticker": s, "rank": r.get("rank"), "name": r.get("name") or s, "name_zh": r.get("name_zh"),
               "sector": r.get("sector"), "price": price, "now_shares": round(now_sh, 6), "reason": reason[s]}
        if not price:
            row.update(action="no_price", target_shares=round(now_sh, 6), delta_shares=0.0, delta_value=0.0)
            missing.append(s)
            out.append(row)
            continue
        if tv <= 0 and now_sh > 0:
            tgt = 0.0
        else:
            tgt = _shares(tv, price, fractional and s not in whole_only)
        delta = tgt - now_sh
        threshold = max(MIN_TRADE, DRIFT_SHARE * (per or tv))
        if now_sh <= 1e-9 and tgt <= 1e-9:
            action = "cannot_afford" if tv > 0 else "hold"
        elif tgt <= 1e-9:
            action = "sell_all"
        elif now_sh <= 1e-9:
            action = "buy_new"
        elif abs(delta) * price < threshold:
            action, tgt, delta = "hold", now_sh, 0.0
        else:
            action = "add" if delta > 0 else "trim"
        row.update(action=action, target_shares=round(tgt, 6), delta_shares=round(delta, 6),
                   delta_value=round(delta * price, 2), target_value=round(tgt * price, 2),
                   whole_only=s in whole_only or not fractional)
        out.append(row)

    order = {"sell_all": 0, "trim": 1, "buy_new": 2, "add": 3, "cannot_afford": 4, "no_price": 5, "hold": 6}
    out.sort(key=lambda x: (order[x["action"]], x["rank"] or 10 ** 6))
    sells = -sum(x["delta_value"] for x in out if x["delta_value"] < 0)
    buys = sum(x["delta_value"] for x in out if x["delta_value"] > 0)
    stocks_after = sum((x.get("target_value") if x["action"] != "no_price" else now_value.get(x["ticker"], 0)) or 0 for x in out)
    warnings = []
    if mode != "between" and per and per < SMALL_PER_NAME:
        warnings.append({"code": "small_per_name", "per_name": round(per, 2)})
    afford = [x["ticker"] for x in out if x["action"] == "cannot_afford"]
    if afford:
        warnings.append({"code": "cannot_afford", "tickers": afford})
    if missing:
        warnings.append({"code": "no_price", "tickers": missing})
    if n_names < 50:
        warnings.append({"code": "fewer_names", "n": n_names,
                         **({"gap": fewer_gap} if isinstance(fewer_gap, (int, float)) and fewer_gap > 0 else {})})
    fx = {"pct": fx_pct, "cost": round((buys + sells) * fx_pct / 100, 2)} if fx_pct else None
    return {
        "mode": mode, "n_names": n_names, "fractional": fractional, "budget": round(budget, 2), "fx": fx,
        "parts_in": parts_in, "parts_n": parts_n, "stock_money": round(stock_money, 2), "per_name": round(per, 2),
        "rows": out, "trades": sum(1 for x in out if x["delta_shares"]),
        "buys": round(buys, 2), "sells": round(sells, 2),
        "stocks_after": round(stocks_after, 2), "cash_after": round(budget - stocks_after, 2),
        "warnings": warnings,
    }
