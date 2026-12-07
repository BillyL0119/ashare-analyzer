"""
The admin desk's indicator library: one hundred technical indicators computed from daily, weekly or monthly bars.

Every indicator is a plain function of the bars (open, high, low, close, volume as numpy arrays, NaN where a value
is not known) registered with what the chart needs to draw it: where it goes ("price" = on the candles, "sub" = a
pane of its own), its parameters with their bounds, its lines, the guide levels people read it against, and one
sentence saying what it measures. compute() checks the parameters, runs the function and rounds the result.

Conventions, so that a line here agrees with the same line elsewhere on the site:
  - Simple averages, Bollinger bands (population standard deviation), Wilder's RSI and MACD are the ones the K-line
    view and the back-test use (frontend/src/components/quotepage/kline.js, services/rules.py): MACD's exponential
    averages start on the first close, the MACD line is shown from the slow average's last bar on.
  - Other exponential averages also start on the first known value and are hidden for their first n - 1 bars.
    Wilder's smoothing (ATR, ADX, SMMA) starts on the plain average of its first n values, as Wilder wrote it.
  - The true range of the first bar is unknown (it needs the close before).
  - A value that cannot be computed (a window still filling, a division by zero) is NaN, never a guess.
  - Nothing looks ahead: the value on a bar uses that bar and earlier ones only (tested for every line). The one
    exception is Ichimoku's lagging line, which by definition is the close drawn 26 bars back; its leading spans,
    drawn 26 bars forward, are cut at the last bar.

Volume indicators need volume, and the two measured in money (dollar volume, Amihud) need a volume counted in
units of the thing priced (shares, coins): futures contracts are not that. available() says which ones an
instrument can have.
"""
import math

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view as _win

NAN = np.nan
MAX_PER_CALL = 12


class Bars:
    """The bars an indicator reads. `ppy` = bars in a year (252 trading days, 365 for a market that never closes,
    52 weeks, 12 months): only the annualised volatility figures use it."""

    def __init__(self, o, h, l, c, v=None, ppy: float = 252.0):
        f = lambda x: np.asarray([NAN if t is None else t for t in x], dtype=float)  # noqa: E731
        self.o, self.h, self.l, self.c = f(o), f(h), f(l), f(c)
        self.v = f(v) if v is not None else np.full(len(self.c), NAN)
        self.ppy = float(ppy)
        self.has_volume = bool(np.isfinite(self.v).sum() >= max(30, len(self.c) // 2))
        self.vol = np.where(np.isfinite(self.v), self.v, 0.0)          # a day with no figure counts as no volume

    def __len__(self):
        return len(self.c)


# ── Building blocks ───────────────────────────────────────────────────────────

def _first(x):
    k = np.flatnonzero(np.isfinite(x))
    return int(k[0]) if len(k) else None


def _full(x):
    return np.full(len(x), NAN)


def sma(x, n):
    out = _full(x)
    if len(x) >= n:
        out[n - 1:] = _win(x, n).mean(axis=1)
    return out


def rsum(x, n):
    out = _full(x)
    if len(x) >= n:
        out[n - 1:] = _win(x, n).sum(axis=1)
    return out


def rmax(x, n):
    out = _full(x)
    if len(x) >= n:
        out[n - 1:] = _win(x, n).max(axis=1)
    return out


def rmin(x, n):
    out = _full(x)
    if len(x) >= n:
        out[n - 1:] = _win(x, n).min(axis=1)
    return out


def rstd(x, n, ddof=0):
    out = _full(x)
    if len(x) >= n:
        out[n - 1:] = _win(x, n).std(axis=1, ddof=ddof)
    return out


def shift(x, k):
    """x moved k bars later (k > 0) or earlier (k < 0); the bars left empty are NaN."""
    out = _full(x)
    if k == 0:
        return np.asarray(x, dtype=float).copy()
    if abs(k) < len(x):
        if k > 0:
            out[k:] = x[:-k]
        else:
            out[:k] = x[-k:]
    return out


def ema(x, n, alpha=None):
    """Exponential average started on the first known value (NaN before it); a gap keeps the last value."""
    a = alpha if alpha is not None else 2.0 / (n + 1)
    out = _full(x)
    k = _first(x)
    if k is None:
        return out
    out[k] = x[k]
    for i in range(k + 1, len(x)):
        out[i] = x[i] * a + out[i - 1] * (1 - a) if np.isfinite(x[i]) else out[i - 1]
    return out


def warm(x, n):
    """x with the n bars after its first known value hidden: an exponential average is not formed before."""
    out = np.asarray(x, dtype=float).copy()
    k = _first(out)
    if k is not None and n > 0:
        out[k:k + n] = NAN
    return out


def rma(x, n):
    """Wilder's smoothing: the plain average of the first n known values, then (previous * (n - 1) + new) / n."""
    out = _full(x)
    k = _first(x)
    if k is None or len(x) - k < n:
        return out
    out[k + n - 1] = x[k:k + n].mean()
    for i in range(k + n, len(x)):
        out[i] = (out[i - 1] * (n - 1) + x[i]) / n if np.isfinite(x[i]) else out[i - 1]
    return out


def wma(x, n):
    out = _full(x)
    if len(x) >= n:
        w = np.arange(1, n + 1, dtype=float)
        out[n - 1:] = (_win(x, n) * w).sum(axis=1) / w.sum()
    return out


def true_range(b):
    prev = shift(b.c, 1)
    out = np.maximum(b.h - b.l, np.maximum(np.abs(b.h - prev), np.abs(b.l - prev)))
    out[0] = NAN
    return out


def atr(b, n):
    return rma(true_range(b), n)


def linreg(x, n):
    """The straight line fitted to the last n values, for every bar: (its value on the bar, its slope a bar,
    R squared, the standard error of the fit)."""
    end, slope, r2, se = _full(x), _full(x), _full(x), _full(x)
    if len(x) < n or n < 3:
        return end, slope, r2, se
    t = np.arange(n, dtype=float)
    tc = t - t.mean()
    w = _win(x, n)
    ym = w.mean(axis=1)
    dev = w - ym[:, None]
    b_ = (dev * tc).sum(axis=1) / (tc ** 2).sum()
    a_ = ym - b_ * t.mean()
    fit = a_[:, None] + b_[:, None] * t
    sse, syy = ((w - fit) ** 2).sum(axis=1), (dev ** 2).sum(axis=1)
    end[n - 1:], slope[n - 1:] = a_ + b_ * (n - 1), b_
    with np.errstate(divide="ignore", invalid="ignore"):
        r2[n - 1:] = np.where(syy > 0, 1 - sse / syy, NAN)
    se[n - 1:] = np.sqrt(sse / (n - 2))
    return end, slope, r2, se


def rsi_of(x, n):
    """Wilder's RSI of any series (services/rules.rsi, for one column)."""
    out = _full(x)
    k = _first(x)
    if k is None or len(x) - k <= n:
        return out
    d = np.diff(x[k:])
    g, l = np.where(d > 0, d, 0.0), np.where(d < 0, -d, 0.0)
    ag, al = g[:n].mean(), l[:n].mean()
    val = lambda ag, al: 50.0 if ag == 0 and al == 0 else 100.0 if al == 0 else 100 - 100 / (1 + ag / al)  # noqa: E731
    out[k + n] = val(ag, al)
    for i in range(n, len(d)):
        ag, al = (ag * (n - 1) + g[i]) / n, (al * (n - 1) + l[i]) / n
        out[k + i + 1] = val(ag, al)
    return out


def stoch_raw(c, h, l, n):
    hh, ll = rmax(h, n), rmin(l, n)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(hh > ll, 100 * (c - ll) / (hh - ll), NAN)


def streaks(c):
    """Closes up (+) or down (-) in a row, counted on each bar; 0 on an unchanged close."""
    out = np.zeros(len(c))
    for i in range(1, len(c)):
        if c[i] > c[i - 1]:
            out[i] = out[i - 1] + 1 if out[i - 1] > 0 else 1
        elif c[i] < c[i - 1]:
            out[i] = out[i - 1] - 1 if out[i - 1] < 0 else -1
    out[0] = NAN
    return out


# ── The registry ──────────────────────────────────────────────────────────────

REG: dict = {}
CATEGORIES = (("ma", "均线", "Moving averages"), ("band", "通道与止损线", "Channels and stops"),
              ("momentum", "动量与摆动", "Momentum and oscillators"), ("trend", "趋势强度", "Trend strength"),
              ("vol", "波动与风险", "Volatility and risk"), ("volume", "成交量", "Volume"))


# The short label written on the chart and in a pane's title: the code traders use where there is one (the id in
# capitals unless listed here), else a short name. (中文, English)
SHORT = {
    "supersmoother": ("超级平滑线", "SuperSmoother"), "laguerre": ("拉盖尔线", "Laguerre"), "mcginley": ("麦金利线", "McGinley"),
    "boll": ("布林带", "BOLL"), "keltner": ("肯特纳通道", "Keltner"), "donchian": ("唐奇安通道", "Donchian"),
    "envelope": ("包络线", "Envelope"), "stderr_bands": ("标准误差带", "SE bands"), "psar": ("SAR", "SAR"),
    "supertrend": ("SuperTrend", "SuperTrend"), "ichimoku": ("一目均衡表", "Ichimoku"), "chandelier": ("吊灯止损", "Chandelier"),
    "stoch": ("随机指标", "Stoch"), "stochrsi": ("随机 RSI", "StochRSI"), "willr": ("威廉 %R", "%R"),
    "coppock": ("估波曲线", "Coppock"), "fisher": ("费雪变换", "Fisher"), "crsi": ("康纳斯 RSI", "Connors RSI"),
    "pctb": ("%B", "%B"), "zscore": ("Z 分数", "Z-score"), "streak": ("连涨连跌", "Streak"), "prank": ("价格分位", "Percentile"),
    "adx": ("DMI / ADX", "DMI / ADX"), "aroon": ("Aroon", "Aroon"), "vortex": ("Vortex", "Vortex"), "chop": ("震荡指数", "Choppiness"),
    "elder": ("多空力量", "Elder ray"), "qstick": ("QStick", "QStick"), "slope": ("回归斜率", "Slope"), "r2": ("R²", "R²"),
    "mass": ("质量指数", "Mass index"), "hv": ("历史波动率", "Hist. vol"), "parkinson": ("帕金森波动率", "Parkinson"),
    "gk": ("GK 波动率", "Garman–Klass"), "bbw": ("布林带宽", "Bandwidth"), "stdev": ("标准差", "Std dev"),
    "chaikin_vol": ("蔡金波动率", "Chaikin vol"), "ulcer": ("溃疡指数", "Ulcer"), "drawdown": ("回撤", "Drawdown"),
    "amplitude": ("振幅", "Range"), "rr": ("收益风险比", "Return/risk"), "rvol": ("相对成交量", "Rel. volume"), "adl": ("A/D", "A/D"),
    "chaikin_osc": ("蔡金震荡", "Chaikin osc"), "force": ("强力指数", "Force"), "nvi_pvi": ("NVI / PVI", "NVI / PVI"),
    "dvol": ("成交额", "Traded value"), "amihud": ("非流动性", "Amihud"),
}


def ind(id, cat, zh, en, params=(), outs="v:line", guides=(), rng=None, volume=False, money=False, zh_d="", en_d=""):
    """Register an indicator. `params`: (name, default, lowest, highest), whole numbers unless the default is a
    float. `outs`: "key:style[:中文/English]" separated by semicolons, style line | bars | dots, in the order
    the function returns them."""
    lines = []
    for spec in outs.split(";"):
        key, style, *label = spec.split(":")
        zh_l, _, en_l = (label[0] if label else "").partition("/")
        lines.append({"key": key, "style": style, "zh": zh_l, "en": en_l or zh_l})

    def wrap(fn):
        assert id not in REG, id
        short = SHORT.get(id, (id.upper(), id.upper()))
        REG[id] = {"id": id, "cat": cat, "pane": "price" if cat in ("ma", "band") else "sub", "zh": zh, "en": en,
                   "short_zh": short[0], "short_en": short[1],
                   "params": [{"key": k, "default": d, "min": lo, "max": hi, "int": not isinstance(d, float)}
                              for k, d, lo, hi in params],
                   "lines": lines, "guides": list(guides), "range": list(rng) if rng else None,
                   "volume": volume or money, "money": money, "zh_d": zh_d, "en_d": en_d, "fn": fn}
        return fn
    return wrap


def catalogue() -> list:
    """The registry without the functions, in registration order, for the page."""
    return [{k: v for k, v in r.items() if k != "fn"} for r in REG.values()]


def available(spec: dict, has_volume: bool, money_volume: bool) -> bool:
    return (not spec["volume"] or has_volume) and (not spec["money"] or money_volume)


def clean_params(spec: dict, given) -> list:
    """The parameters to use, in order: what was given where it is a number inside the bounds, else the default."""
    out = []
    for i, p in enumerate(spec["params"]):
        v = given[i] if given is not None and i < len(given) else None
        try:
            v = float(v)
            ok = math.isfinite(v) and p["min"] <= v <= p["max"]
        except (TypeError, ValueError):
            ok = False
        v = v if ok else p["default"]
        out.append(int(round(v)) if p["int"] else round(float(v), 4))
    return out


def _round(x, sig=6):
    """A list for JSON: `sig` significant digits, None where the value is not known."""
    x = np.asarray(x, dtype=float)
    out = np.full(len(x), NAN)
    ok = np.isfinite(x)
    nz = ok & (x != 0)
    with np.errstate(divide="ignore", invalid="ignore"):
        mag = np.where(nz, 10.0 ** (sig - 1 - np.floor(np.log10(np.abs(np.where(nz, x, 1.0))))), 1.0)
    out[nz] = np.round(x[nz] * mag[nz]) / mag[nz]
    out[ok & ~nz] = 0.0
    return [None if not math.isfinite(v) else v for v in out.tolist()]


_ID = __import__("re").compile(r"^[a-z0-9_]{1,24}$")


def parse_request(text: str) -> list:
    """'rsi:14;macd:12,26,9;obv' -> [("rsi", ["14"]), ("macd", ["12", "26", "9"]), ("obv", [])]. Only the shape is
    read here: an id that is not registered and a parameter that is not a number are dealt with by compute()."""
    out = []
    for part in (text or "")[:800].split(";"):
        id, _, params = part.strip().partition(":")
        id = id.strip().lower()
        if _ID.match(id):
            out.append((id, [p.strip() for p in params.split(",") if p.strip()][:8]))
    return out


def key_of(id: str, params: list) -> str:
    """How one indicator with its parameters is written: 'macd:12,26,9', 'obv'."""
    return id + (":" + ",".join(f"{p:g}" for p in params) if params else "")


def compute(id: str, b: Bars, given=None) -> dict:
    """{"id", "params", "lines": {key: [values]}} of one indicator on these bars, or None for an unknown id."""
    spec = REG.get(id)
    if spec is None:
        return None
    params = clean_params(spec, given)
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        res = spec["fn"](b, *params)
    res = res if isinstance(res, tuple) else (res,)
    lines = {}
    for line, arr in zip(spec["lines"], res):
        arr = np.asarray(arr, dtype=float)
        arr = np.where(np.isfinite(arr), arr, NAN)
        lines[line["key"]] = _round(arr)
    return {"id": id, "params": params, "lines": lines}


# ── Moving averages ───────────────────────────────────────────────────────────

@ind("sma", "ma", "简单移动平均 SMA", "Simple moving average (SMA)", (("n", 20, 1, 400),),
     zh_d="最近 n 根收盘价的平均数。价格在它上方通常被读作偏强，在下方偏弱。",
     en_d="The average of the last n closes. A price above it is usually read as strength, below it as weakness.")
def _sma(b, n):
    return sma(b.c, n)


@ind("ema", "ma", "指数移动平均 EMA", "Exponential moving average (EMA)", (("n", 20, 1, 400),),
     zh_d="越近的收盘价权重越大的平均线，比同周期的简单均线更贴近最新价格。",
     en_d="An average that weights recent closes more, so it follows the latest price more closely than an SMA of the same length.")
def _ema(b, n):
    return warm(ema(b.c, n), n - 1)


@ind("wma", "ma", "加权移动平均 WMA", "Weighted moving average (WMA)", (("n", 20, 1, 400),),
     zh_d="权重按 1、2、3… 递增的平均线，最新一根权重最大。",
     en_d="An average with weights rising 1, 2, 3… towards the latest bar.")
def _wma(b, n):
    return wma(b.c, n)


@ind("dema", "ma", "双重指数平均 DEMA", "Double exponential average (DEMA)", (("n", 20, 2, 200),),
     zh_d="2 × EMA 减去 EMA 的 EMA，用来减少均线的滞后。",
     en_d="Twice the EMA minus the EMA of the EMA, built to cut the lag of an average.")
def _dema(b, n):
    e1 = ema(b.c, n)
    return warm(2 * e1 - ema(e1, n), 2 * (n - 1))


@ind("tema", "ma", "三重指数平均 TEMA", "Triple exponential average (TEMA)", (("n", 20, 2, 150),),
     zh_d="3 × EMA − 3 × 二次 EMA + 三次 EMA，比 DEMA 滞后更小，也更容易抖动。",
     en_d="3 × EMA − 3 × double EMA + triple EMA: less lag than DEMA, and more jitter.")
def _tema(b, n):
    e1 = ema(b.c, n)
    e2 = ema(e1, n)
    return warm(3 * e1 - 3 * e2 + ema(e2, n), 3 * (n - 1))


@ind("trima", "ma", "三角移动平均 TRIMA", "Triangular moving average (TRIMA)", (("n", 20, 2, 400),),
     zh_d="对简单均线再做一次平均，中间的价格权重最大，线条更平滑。",
     en_d="An average of an average: the middle of the window weighs most, so the line is smoother.")
def _trima(b, n):
    a, c = ((n + 1) // 2, (n + 1) // 2) if n % 2 else (n // 2, n // 2 + 1)
    return sma(sma(b.c, a), c)


@ind("hma", "ma", "赫尔移动平均 HMA", "Hull moving average (HMA)", (("n", 20, 4, 400),),
     zh_d="用两条加权均线的差再平滑一次，转向比普通均线快。",
     en_d="A weighted average of the gap between two weighted averages: it turns faster than an ordinary average.")
def _hma(b, n):
    return wma(2 * wma(b.c, max(1, n // 2)) - wma(b.c, n), max(1, int(round(math.sqrt(n)))))


@ind("kama", "ma", "考夫曼自适应均线 KAMA", "Kaufman adaptive average (KAMA)", (("n", 10, 2, 200), ("fast", 2, 1, 50), ("slow", 30, 2, 200)),
     zh_d="走势干净时跟得快，来回震荡时几乎不动的均线。快慢由“效率比”决定。",
     en_d="An average that follows fast in a clean move and barely moves in chop; its speed comes from the efficiency ratio.")
def _kama(b, n, fast, slow):
    c, out = b.c, _full(b.c)
    if len(c) <= n:
        return out
    change = np.abs(c - shift(c, n))
    noise = rsum(np.abs(np.diff(c, prepend=NAN)), n)
    f, s = 2.0 / (fast + 1), 2.0 / (slow + 1)
    out[n - 1] = c[n - 1]
    for i in range(n, len(c)):
        er = change[i] / noise[i] if noise[i] > 0 else 0.0
        out[i] = out[i - 1] + (er * (f - s) + s) ** 2 * (c[i] - out[i - 1])
    out[n - 1] = NAN
    return out


@ind("zlema", "ma", "零滞后指数平均 ZLEMA", "Zero-lag EMA (ZLEMA)", (("n", 20, 2, 400),),
     zh_d="先把价格往前“补”上半个周期的变化再做 EMA，用来抵消滞后。",
     en_d="An EMA of the price pushed forward by its change over half the window, to offset the lag.")
def _zlema(b, n):
    lag = (n - 1) // 2
    return warm(ema(b.c + (b.c - shift(b.c, lag)), n), n - 1)


@ind("smma", "ma", "威尔德平滑均线 SMMA", "Wilder's smoothed average (SMMA)", (("n", 14, 1, 400),),
     zh_d="威尔德的平滑方法：新值只占 1/n，变化很慢。RSI、ATR 里用的就是它。",
     en_d="Wilder's smoothing: each new value counts for 1/n, so it moves slowly. RSI and ATR are built on it.")
def _smma(b, n):
    return rma(b.c, n)


@ind("vwma", "ma", "成交量加权均线 VWMA", "Volume-weighted average (VWMA)", (("n", 20, 1, 400),), volume=True,
     zh_d="按成交量加权的均线：放量那几天的价格分量更重。",
     en_d="An average weighted by volume: the prices of heavy days count for more.")
def _vwma(b, n):
    return rsum(b.c * b.vol, n) / rsum(b.vol, n)


@ind("vwap", "ma", "滚动成交量加权均价 VWAP", "Rolling VWAP", (("n", 20, 1, 400),), volume=True,
     zh_d="最近 n 根的成交量加权平均价，用（最高 + 最低 + 收盘）÷ 3 代表每根的成交价。",
     en_d="The volume-weighted average price of the last n bars, taking (high + low + close) / 3 as each bar's price.")
def _vwap(b, n):
    return rsum((b.h + b.l + b.c) / 3 * b.vol, n) / rsum(b.vol, n)


@ind("alma", "ma", "阿诺·勒古均线 ALMA", "Arnaud Legoux average (ALMA)", (("n", 9, 2, 200), ("offset", 0.85, 0.0, 1.0), ("sigma", 6.0, 1.0, 20.0)),
     zh_d="权重按钟形曲线分布的均线，偏向最近的价格，兼顾平滑和灵敏。",
     en_d="An average with bell-shaped weights leaning towards recent prices: smooth and still responsive.")
def _alma(b, n, offset, sigma):
    out = _full(b.c)
    if len(b.c) >= n:
        i = np.arange(n, dtype=float)
        w = np.exp(-((i - offset * (n - 1)) ** 2) / (2 * (n / sigma) ** 2))
        out[n - 1:] = (_win(b.c, n) * w).sum(axis=1) / w.sum()
    return out


@ind("t3", "ma", "蒂尔森 T3 均线", "Tillson T3", (("n", 5, 2, 100), ("v", 0.7, 0.0, 1.0)),
     zh_d="连做六次 EMA 再按固定系数组合，很平滑，滞后比同样平滑的均线小。",
     en_d="Six EMAs in a row combined with fixed weights: very smooth, with less lag than an average equally smooth.")
def _t3(b, n, v):
    e = [ema(b.c, n)]
    for _ in range(5):
        e.append(ema(e[-1], n))
    c1, c2 = -v ** 3, 3 * v ** 2 + 3 * v ** 3
    c3, c4 = -6 * v ** 2 - 3 * v - 3 * v ** 3, 1 + 3 * v + v ** 3 + 3 * v ** 2
    return warm(c1 * e[5] + c2 * e[4] + c3 * e[3] + c4 * e[2], 6 * (n - 1))


@ind("lsma", "ma", "线性回归线 LSMA", "Least-squares average (LSMA)", (("n", 25, 3, 400),),
     zh_d="对最近 n 根收盘价拟合一条直线，取直线在最新一根上的值。",
     en_d="The end point of a straight line fitted to the last n closes.")
def _lsma(b, n):
    return linreg(b.c, n)[0]


@ind("mcginley", "ma", "麦金利动态线", "McGinley Dynamic", (("n", 14, 1, 200),),
     zh_d="会自己调速的均线：价格跑得快它就跟得快，尽量不被甩开。",
     en_d="A self-adjusting average: it speeds up when the price runs away from it.")
def _mcginley(b, n):
    c, out = b.c, _full(b.c)
    k = _first(c)
    if k is None:
        return out
    out[k] = c[k]
    for i in range(k + 1, len(c)):
        prev = out[i - 1]
        out[i] = prev + (c[i] - prev) / (n * (c[i] / prev) ** 4) if prev > 0 and c[i] > 0 else prev
    return warm(out, n - 1)


@ind("vidya", "ma", "钱德动态均线 VIDYA", "Chande's VIDYA", (("n", 14, 2, 200), ("cmo", 9, 2, 100)),
     zh_d="用钱德动量指标调节快慢的 EMA：动量大时跟得紧，动量小时走得慢。",
     en_d="An EMA whose speed is set by the Chande momentum oscillator: tight when momentum is strong, slow when it is weak.")
def _vidya(b, n, cmo):
    c, out = b.c, _full(b.c)
    k = np.abs(_cmo(b, cmo)) / 100
    a = 2.0 / (n + 1)
    f = _first(k)
    if f is None:
        return out
    out[f] = c[f]
    for i in range(f + 1, len(c)):
        out[i] = a * k[i] * c[i] + (1 - a * k[i]) * out[i - 1]
    return warm(out, n - 1)


@ind("supersmoother", "ma", "埃勒斯超级平滑线", "Ehlers Super Smoother", (("n", 10, 2, 200),),
     zh_d="埃勒斯的两极滤波器：滤掉比 n 根更短的波动，滞后比同样平滑的均线小。",
     en_d="Ehlers' two-pole filter: it removes swings shorter than n bars with less lag than an average equally smooth.")
def _supersmoother(b, n):
    c, out = b.c, _full(b.c)
    if len(c) < 3:
        return out
    a1 = math.exp(-1.414 * math.pi / n)
    c2 = 2 * a1 * math.cos(1.414 * math.pi / n)
    c3 = -a1 * a1
    c1 = 1 - c2 - c3
    out[0], out[1] = c[0], c[1]
    for i in range(2, len(c)):
        out[i] = c1 * (c[i] + c[i - 1]) / 2 + c2 * out[i - 1] + c3 * out[i - 2]
    return warm(out, n - 1)


@ind("laguerre", "ma", "拉盖尔滤波线", "Laguerre filter", (("gamma", 0.8, 0.0, 0.99),),
     zh_d="埃勒斯的拉盖尔滤波器：只用一个阻尼系数控制平滑程度，系数越大越平滑。",
     en_d="Ehlers' Laguerre filter: one damping factor sets the smoothing, and a larger factor is smoother.")
def _laguerre(b, gamma):
    c, out = b.c, _full(b.c)
    if not len(c):
        return out
    l0 = l1 = l2 = l3 = c[0]
    for i in range(len(c)):
        p0, p1, p2 = l0, l1, l2
        l0 = (1 - gamma) * c[i] + gamma * p0
        l1 = -gamma * l0 + p0 + gamma * p1
        l2 = -gamma * l1 + p1 + gamma * p2
        l3 = -gamma * l2 + p2 + gamma * l3
        out[i] = (l0 + 2 * l1 + 2 * l2 + l3) / 6
    return warm(out, 10)


# ── Channels and stops ────────────────────────────────────────────────────────

@ind("boll", "band", "布林带 BOLL", "Bollinger bands", (("n", 20, 2, 400), ("k", 2.0, 0.1, 10.0)),
     outs="up:line:上轨/Upper;mid:line:中轨/Middle;lo:line:下轨/Lower",
     zh_d="中轨是 n 根均线，上下轨各离它 k 个标准差。带子变窄说明波动变小，价格贴着上轨或下轨说明走得急。",
     en_d="The n-bar average with a band k standard deviations either side. A narrow band means quiet prices; riding a band means a fast move.")
def _boll(b, n, k):
    mid, sd = sma(b.c, n), rstd(b.c, n)
    return mid + k * sd, mid, mid - k * sd


@ind("keltner", "band", "肯特纳通道", "Keltner channels", (("n", 20, 2, 400), ("atr", 10, 1, 200), ("k", 2.0, 0.1, 10.0)),
     outs="up:line:上轨/Upper;mid:line:中轨/Middle;lo:line:下轨/Lower",
     zh_d="中轨是 EMA，上下轨各离它 k 倍 ATR。和布林带相比，宽度变化更平缓。",
     en_d="An EMA with a band k ATRs either side. Its width changes more gently than a Bollinger band's.")
def _keltner(b, n, a, k):
    mid, r = warm(ema(b.c, n), n - 1), atr(b, a)
    return mid + k * r, mid, mid - k * r


@ind("donchian", "band", "唐奇安通道", "Donchian channels", (("n", 20, 1, 400),),
     outs="up:line:上轨/Upper;mid:line:中轨/Middle;lo:line:下轨/Lower",
     zh_d="上轨是最近 n 根的最高价，下轨是最低价。海龟交易法用它判断突破。",
     en_d="The highest high and the lowest low of the last n bars: the breakout channel of the Turtle rules.")
def _donchian(b, n):
    up, lo = rmax(b.h, n), rmin(b.l, n)
    return up, (up + lo) / 2, lo


@ind("envelope", "band", "均线包络线", "Moving-average envelope", (("n", 20, 1, 400), ("pct", 2.5, 0.1, 50.0)),
     outs="up:line:上轨/Upper;mid:line:中轨/Middle;lo:line:下轨/Lower",
     zh_d="在均线上下各画一条固定百分比的线。",
     en_d="Lines a fixed percentage above and below a moving average.")
def _envelope(b, n, pct):
    mid = sma(b.c, n)
    return mid * (1 + pct / 100), mid, mid * (1 - pct / 100)


@ind("stderr_bands", "band", "标准误差带", "Standard error bands", (("n", 21, 3, 400), ("k", 2.0, 0.1, 10.0)),
     outs="up:line:上轨/Upper;mid:line:中轨/Middle;lo:line:下轨/Lower",
     zh_d="中轨是线性回归线，上下轨各离它 k 个回归标准误。带子越窄，说明最近的走势越接近一条直线。",
     en_d="The regression line with a band k standard errors of the fit either side. A narrow band means prices close to a straight line.")
def _stderr_bands(b, n, k):
    mid, _, _, se = linreg(b.c, n)
    return mid + k * se, mid, mid - k * se


@ind("psar", "band", "抛物线转向 SAR", "Parabolic SAR", (("step", 0.02, 0.001, 0.5), ("max", 0.2, 0.01, 1.0)), outs="v:dots",
     zh_d="威尔德的跟踪止损点：上涨时点在价格下方并逐步加速上移，价格碰到它就翻到上方。",
     en_d="Wilder's trailing stop: dots under a rising price that climb faster as the move goes on, and flip above once touched.")
def _psar(b, step, mx):
    h, l, out = b.h, b.l, _full(b.c)
    n = len(h)
    if n < 3:
        return out
    up = h[1] + l[1] >= h[0] + l[0]
    sar = min(l[0], l[1]) if up else max(h[0], h[1])
    ep = max(h[0], h[1]) if up else min(l[0], l[1])
    af = step
    out[1] = sar
    for i in range(2, n):
        sar = sar + af * (ep - sar)
        if up:
            sar = min(sar, l[i - 1], l[i - 2])
            if l[i] < sar:
                up, sar, ep, af = False, max(ep, h[i], h[i - 1]), l[i], step
            elif h[i] > ep:
                ep, af = h[i], min(af + step, mx)
        else:
            sar = max(sar, h[i - 1], h[i - 2])
            if h[i] > sar:
                up, sar, ep, af = True, min(ep, l[i], l[i - 1]), h[i], step
            elif l[i] < ep:
                ep, af = l[i], min(af + step, mx)
        out[i] = sar
    return out


@ind("supertrend", "band", "超级趋势线 SuperTrend", "SuperTrend", (("n", 10, 1, 200), ("k", 3.0, 0.1, 20.0)),
     zh_d="用 ATR 画的趋势跟踪线：线在价格下方算上升趋势，收盘跌破它就翻到价格上方。",
     en_d="A trend line built from ATR: under the price in an uptrend, and it flips above once a close breaks it.")
def _supertrend(b, n, k):
    c, out = b.c, _full(b.c)
    r = atr(b, n)
    mid = (b.h + b.l) / 2
    ub, lb = mid + k * r, mid - k * r
    f = _first(r)
    if f is None:
        return out
    fu, fl, up = ub[f], lb[f], c[f] >= mid[f]
    out[f] = fl if up else fu
    for i in range(f + 1, len(c)):
        nu = ub[i] if ub[i] < fu or c[i - 1] > fu else fu
        nl = lb[i] if lb[i] > fl or c[i - 1] < fl else fl
        up = (c[i] >= nl) if up else (c[i] > nu)
        fu, fl = nu, nl
        out[i] = fl if up else fu
    return out


@ind("ichimoku", "band", "一目均衡表", "Ichimoku", (("tenkan", 9, 1, 100), ("kijun", 26, 2, 200), ("span", 52, 3, 400)),
     outs="tenkan:line:转换线/Tenkan;kijun:line:基准线/Kijun;a:line:先行带 A/Span A;b:line:先行带 B/Span B;chikou:line:迟行线/Chikou",
     zh_d="五条线：转换线和基准线是区间中点，两条先行带画在 26 根之后组成“云”，迟行线是收盘价往回移 26 根。这里不画超出最后一根的那段云。",
     en_d="Five lines: two range midpoints, two leading spans drawn 26 bars ahead (the cloud), and the close moved 26 bars back. The part of the cloud beyond the last bar is not drawn here.")
def _ichimoku(b, tenkan, kijun, span):
    mid = lambda n: (rmax(b.h, n) + rmin(b.l, n)) / 2  # noqa: E731
    t, k = mid(tenkan), mid(kijun)
    return t, k, shift((t + k) / 2, kijun), shift(mid(span), kijun), shift(b.c, -kijun)


@ind("chandelier", "band", "吊灯止损线", "Chandelier exit", (("n", 22, 1, 200), ("k", 3.0, 0.1, 20.0)),
     outs="long:line:多头止损/Long stop;short:line:空头止损/Short stop",
     zh_d="多头止损 = 最近 n 根的最高价减 k 倍 ATR，空头止损 = 最低价加 k 倍 ATR。",
     en_d="The long stop is the highest high of n bars minus k ATRs; the short stop is the lowest low plus k ATRs.")
def _chandelier(b, n, k):
    r = atr(b, n)
    return rmax(b.h, n) - k * r, rmin(b.l, n) + k * r


# ── Momentum and oscillators ──────────────────────────────────────────────────

@ind("rsi", "momentum", "相对强弱指标 RSI", "RSI", (("n", 14, 2, 200),), guides=(70, 30), rng=(0, 100),
     zh_d="最近 n 根里，平均涨幅占涨跌幅之和的比重，0 到 100。高于 70 通常叫超买，低于 30 叫超卖。",
     en_d="The share of average gains in average gains plus losses over n bars, 0 to 100. Above 70 is called overbought, below 30 oversold.")
def _rsi(b, n):
    return rsi_of(b.c, n)


@ind("stoch", "momentum", "随机指标 Stochastic", "Stochastic", (("n", 14, 1, 200), ("smooth", 3, 1, 50), ("d", 3, 1, 50)),
     outs="k:line:%K;d:line:%D", guides=(80, 20), rng=(0, 100),
     zh_d="收盘价在最近 n 根高低区间里的位置，0 是最低、100 是最高，再做平滑。%D 是 %K 的均线。",
     en_d="Where the close sits in the high-low range of the last n bars (0 at the low, 100 at the high), smoothed. %D is an average of %K.")
def _stoch(b, n, smooth, d):
    k = sma(stoch_raw(b.c, b.h, b.l, n), smooth)
    return k, sma(k, d)


@ind("stochrsi", "momentum", "随机 RSI", "Stochastic RSI", (("rsi", 14, 2, 200), ("n", 14, 2, 200), ("k", 3, 1, 50), ("d", 3, 1, 50)),
     outs="k:line:%K;d:line:%D", guides=(80, 20), rng=(0, 100),
     zh_d="把随机指标的算法用在 RSI 上：RSI 在它自己最近 n 根区间里的位置。比 RSI 灵敏得多。",
     en_d="The stochastic formula applied to RSI: where RSI sits in its own range of the last n bars. Far more sensitive than RSI.")
def _stochrsi(b, r, n, k, d):
    x = rsi_of(b.c, r)
    kk = sma(stoch_raw(x, x, x, n), k)
    return kk, sma(kk, d)


@ind("kdj", "momentum", "KDJ", "KDJ", (("n", 9, 1, 200), ("m1", 3, 1, 50), ("m2", 3, 1, 50)),
     outs="k:line:K;d:line:D;j:line:J", guides=(80, 20),
     zh_d="国内软件常用的随机指标：K 是区间位置的平滑值，D 是 K 的平滑值，J = 3K − 2D，会冲出 0 到 100。",
     en_d="The stochastic of Chinese trading software: K smooths the position in the range, D smooths K, and J = 3K − 2D can leave 0 to 100.")
def _kdj(b, n, m1, m2):
    rsv = stoch_raw(b.c, b.h, b.l, n)
    kk, dd = _full(rsv), _full(rsv)
    k = d = 50.0
    for i in range(n - 1, len(rsv)):
        if np.isfinite(rsv[i]):
            k = ((m1 - 1) * k + rsv[i]) / m1
            d = ((m2 - 1) * d + k) / m2
        kk[i], dd[i] = k, d
    return kk, dd, 3 * kk - 2 * dd


@ind("willr", "momentum", "威廉指标 %R", "Williams %R", (("n", 14, 1, 200),), guides=(-20, -80), rng=(-100, 0),
     zh_d="收盘价离最近 n 根最高价有多远，0 是最高、−100 是最低。高于 −20 叫超买，低于 −80 叫超卖。",
     en_d="How far the close is below the highest high of n bars: 0 at the high, −100 at the low. Above −20 is called overbought, below −80 oversold.")
def _willr(b, n):
    return stoch_raw(b.c, b.h, b.l, n) - 100


@ind("cci", "momentum", "顺势指标 CCI", "CCI", (("n", 20, 2, 200),), guides=(100, -100),
     zh_d="典型价格离它的 n 根均线有多远，用平均偏差来折算。超过 +100 或低于 −100 说明价格离均线异常远。",
     en_d="How far the typical price is from its n-bar average, in units of mean deviation. Beyond +100 or −100 the price is unusually far from the average.")
def _cci(b, n):
    tp, out = (b.h + b.l + b.c) / 3, _full(b.c)
    if len(tp) >= n:
        w = _win(tp, n)
        m = w.mean(axis=1)
        mad = np.abs(w - m[:, None]).mean(axis=1)
        out[n - 1:] = np.where(mad > 0, (tp[n - 1:] - m) / (0.015 * mad), NAN)
    return out


def _macd_of(x, fast, slow, signal, pct=False):
    ef, es = ema(x, fast), ema(x, slow)
    raw = 100 * (ef - es) / es if pct else ef - es
    sig = ema(raw, signal)
    dif, dea = raw.copy(), sig.copy()
    dif[:slow - 1] = NAN
    dea[:slow + signal - 2] = NAN
    return dif, dea, dif - dea


@ind("macd", "momentum", "MACD", "MACD", (("fast", 12, 1, 200), ("slow", 26, 2, 400), ("signal", 9, 1, 100)),
     outs="dif:line:DIF;dea:line:DEA;hist:bars:柱/Hist", guides=(0,),
     zh_d="快慢两条 EMA 的差（DIF）、它的平滑线（DEA）和两者之差（柱）。DIF 在 DEA 上方通常读作动量向上。",
     en_d="The gap between a fast and a slow EMA (DIF), its smoothed line (DEA) and their difference (bars). DIF above DEA is usually read as upward momentum.")
def _macd(b, fast, slow, signal):
    return _macd_of(b.c, fast, slow, signal)


@ind("ppo", "momentum", "价格震荡百分比 PPO", "Percentage price oscillator (PPO)", (("fast", 12, 1, 200), ("slow", 26, 2, 400), ("signal", 9, 1, 100)),
     outs="ppo:line:PPO;signal:line:信号线/Signal;hist:bars:柱/Hist", guides=(0,),
     zh_d="和 MACD 一样，只是把差值除以慢线变成百分比，所以不同价位的品种可以直接比较。",
     en_d="MACD with the gap divided by the slow average, so instruments at different price levels can be compared.")
def _ppo(b, fast, slow, signal):
    return _macd_of(b.c, fast, slow, signal, pct=True)


@ind("roc", "momentum", "变动率 ROC", "Rate of change (ROC)", (("n", 12, 1, 400),), guides=(0,),
     zh_d="现在的收盘价比 n 根之前高或低百分之几。",
     en_d="How many percent the close is above or below the close n bars ago.")
def _roc(b, n):
    return 100 * (b.c / shift(b.c, n) - 1)


@ind("mom", "momentum", "动量 MOM", "Momentum (MOM)", (("n", 10, 1, 400),), guides=(0,),
     zh_d="现在的收盘价减去 n 根之前的收盘价，单位是价格。",
     en_d="The close minus the close n bars ago, in price units.")
def _mom(b, n):
    return b.c - shift(b.c, n)


@ind("trix", "momentum", "三重指数平滑 TRIX", "TRIX", (("n", 15, 2, 100), ("signal", 9, 1, 100)),
     outs="trix:line:TRIX;signal:line:信号线/Signal", guides=(0,),
     zh_d="收盘价连做三次 EMA 之后，每根的百分比变化。小波动基本被滤掉，只剩大方向。",
     en_d="The percentage change per bar of a triple-smoothed EMA of the close: small swings are filtered out, the main direction is left.")
def _trix(b, n, signal):
    e3 = ema(ema(ema(b.c, n), n), n)
    t = warm(100 * (e3 / shift(e3, 1) - 1), 3 * (n - 1))
    return t, warm(ema(t, signal), signal - 1)


@ind("tsi", "momentum", "真实强弱指数 TSI", "True strength index (TSI)", (("long", 25, 2, 200), ("short", 13, 1, 100), ("signal", 13, 1, 100)),
     outs="tsi:line:TSI;signal:line:信号线/Signal", guides=(0,),
     zh_d="把每根的涨跌做两次平滑，再除以涨跌绝对值的两次平滑，−100 到 100。正数说明上涨占上风。",
     en_d="Price changes smoothed twice, divided by their absolute size smoothed twice: −100 to 100. Positive means gains dominate.")
def _tsi(b, long, short, signal):
    d = b.c - shift(b.c, 1)
    t = warm(100 * ema(ema(d, long), short) / ema(ema(np.abs(d), long), short), long + short - 2)
    return t, warm(ema(t, signal), signal - 1)


@ind("uo", "momentum", "终极震荡指标 UO", "Ultimate oscillator", (("a", 7, 1, 100), ("b", 14, 2, 200), ("c", 28, 3, 400)),
     guides=(70, 30), rng=(0, 100),
     zh_d="把三个周期的买盘力度按 4 : 2 : 1 加权，0 到 100，用来减少单一周期的假信号。",
     en_d="Buying pressure over three windows weighted 4 : 2 : 1, 0 to 100, meant to cut the false signals of a single window.")
def _uo(b, a, bb, c):
    prev = shift(b.c, 1)
    bp, trr = b.c - np.minimum(b.l, prev), np.maximum(b.h, prev) - np.minimum(b.l, prev)
    avg = lambda n: rsum(bp, n) / rsum(trr, n)  # noqa: E731
    return 100 * (4 * avg(a) + 2 * avg(bb) + avg(c)) / 7


@ind("ao", "momentum", "动量震荡指标 AO", "Awesome oscillator (AO)", (("fast", 5, 1, 100), ("slow", 34, 2, 400)), outs="v:bars", guides=(0,),
     zh_d="（最高 + 最低）÷ 2 的 5 根均线减 34 根均线。柱子在零线上方说明短期比中期强。",
     en_d="The 5-bar average of (high + low) / 2 minus its 34-bar average. Bars above zero mean the short run is stronger than the medium run.")
def _ao(b, fast, slow):
    m = (b.h + b.l) / 2
    return sma(m, fast) - sma(m, slow)


@ind("ac", "momentum", "加速震荡指标 AC", "Accelerator oscillator (AC)", (("n", 5, 1, 100),), outs="v:bars", guides=(0,),
     zh_d="AO 减去它自己的 5 根均线，看动量是在加速还是减速。",
     en_d="AO minus its own 5-bar average: whether momentum is speeding up or slowing down.")
def _ac(b, n):
    a = _ao(b, 5, 34)
    return a - sma(a, n)


def _cmo(b, n):
    d = b.c - shift(b.c, 1)
    up, dn = np.where(d > 0, d, 0.0), np.where(d < 0, -d, 0.0)
    up[0] = dn[0] = NAN
    su, sd = rsum(up, n), rsum(dn, n)
    return np.where(su + sd > 0, 100 * (su - sd) / (su + sd), np.where(np.isfinite(su), 0.0, NAN))


ind("cmo", "momentum", "钱德动量摆动 CMO", "Chande momentum oscillator (CMO)", (("n", 14, 2, 200),), guides=(50, -50), rng=(-100, 100),
    zh_d="最近 n 根里，上涨幅度之和减下跌幅度之和，再除以两者之和，−100 到 100。",
    en_d="Gains minus losses over n bars, divided by gains plus losses: −100 to 100.")(_cmo)


@ind("dpo", "momentum", "去趋势价格震荡 DPO", "Detrended price oscillator (DPO)", (("n", 20, 2, 400),), guides=(0,),
     zh_d="半个周期之前的收盘价减去 n 根均线，把长期趋势去掉，只看围绕均线的波动。",
     en_d="The close of half a window ago minus the n-bar average: the long trend is removed and the swing around the average is left.")
def _dpo(b, n):
    return shift(b.c, n // 2 + 1) - sma(b.c, n)


@ind("kst", "momentum", "确然指标 KST", "Know Sure Thing (KST)", (("signal", 9, 1, 100),),
     outs="kst:line:KST;signal:line:信号线/Signal", guides=(0,),
     zh_d="四个周期（10、15、20、30 根）的变动率各自平滑后按 1 : 2 : 3 : 4 相加，周期越长权重越大。",
     en_d="Rates of change over 10, 15, 20 and 30 bars, each smoothed, added with weights 1 : 2 : 3 : 4, the longest counting most.")
def _kst(b, signal):
    r = lambda n: 100 * (b.c / shift(b.c, n) - 1)  # noqa: E731
    k = sma(r(10), 10) + 2 * sma(r(15), 10) + 3 * sma(r(20), 10) + 4 * sma(r(30), 15)
    return k, sma(k, signal)


@ind("coppock", "momentum", "估波曲线 Coppock", "Coppock curve", (("a", 14, 1, 100), ("b", 11, 1, 100), ("w", 10, 1, 100)), guides=(0,),
     zh_d="两个周期的变动率相加，再做加权平均。原本是给月线设计的长期买入信号：从零线下方向上拐。",
     en_d="Two rates of change added and weight-averaged. Designed for monthly bars as a long-term buy signal: a turn up from below zero.")
def _coppock(b, a, bb, w):
    r = lambda n: 100 * (b.c / shift(b.c, n) - 1)  # noqa: E731
    return wma(r(a) + r(bb), w)


@ind("fisher", "momentum", "费雪变换", "Fisher transform", (("n", 9, 2, 200),),
     outs="fisher:line:Fisher;trigger:line:前一根/Previous bar", guides=(0,),
     zh_d="把价格在区间里的位置变换成接近正态分布的数，转折点会显得很尖。第二条线是前一根的值。",
     en_d="The position of the price in its range transformed to look normally distributed, which sharpens turning points. The second line is the previous bar's value.")
def _fisher(b, n):
    m = (b.h + b.l) / 2
    hh, ll = rmax(m, n), rmin(m, n)
    out, trig = _full(m), _full(m)
    v = f = 0.0
    for i in range(len(m)):
        if not np.isfinite(hh[i]):
            continue
        x = (m[i] - ll[i]) / (hh[i] - ll[i]) if hh[i] > ll[i] else 0.5
        v = min(0.999, max(-0.999, 0.66 * (x - 0.5) + 0.67 * v))
        trig[i] = f
        f = 0.5 * math.log((1 + v) / (1 - v)) + 0.5 * f
        out[i] = f
    return out, trig


@ind("rvgi", "momentum", "相对活力指数 RVGI", "Relative vigor index (RVGI)", (("n", 10, 1, 200),),
     outs="rvgi:line:RVGI;signal:line:信号线/Signal", guides=(0,),
     zh_d="（收盘 − 开盘）除以（最高 − 最低），各自平滑。上涨行情里收盘多在开盘之上，这个比值偏正。",
     en_d="(Close − open) over (high − low), each smoothed. In a rising market closes sit above opens and the ratio leans positive.")
def _rvgi(b, n):
    four = lambda x: (x + 2 * shift(x, 1) + 2 * shift(x, 2) + shift(x, 3)) / 6  # noqa: E731
    r = sma(four(b.c - b.o), n) / sma(four(b.h - b.l), n)
    return r, four(r)


@ind("crsi", "momentum", "康纳斯 RSI", "Connors RSI", (("rsi", 3, 2, 50), ("streak", 2, 2, 50), ("rank", 100, 10, 400)),
     guides=(90, 10), rng=(0, 100),
     zh_d="三个数的平均：3 根 RSI、连涨连跌天数的 RSI、今天涨跌幅在最近 100 天里的排位。用来找很短期的超买超卖。",
     en_d="The mean of three numbers: a 3-bar RSI, an RSI of the up or down streak, and the rank of today's change among the last 100. Built for very short-term extremes.")
def _crsi(b, r, s, rank):
    ch = 100 * (b.c / shift(b.c, 1) - 1)
    pr = _full(b.c)
    if len(ch) > rank + 1:
        w = _win(ch[1:], rank + 1)
        pr[rank + 1:] = (w[:, :-1] < w[:, -1:]).mean(axis=1) * 100
    return (rsi_of(b.c, r) + rsi_of(streaks(b.c), s) + pr) / 3


@ind("bias", "momentum", "乖离率 BIAS", "BIAS (distance from average)", (("n1", 6, 1, 400), ("n2", 12, 1, 400), ("n3", 24, 1, 400)),
     outs="b1:line:BIAS1;b2:line:BIAS2;b3:line:BIAS3", guides=(0,),
     zh_d="收盘价比它的 n 根均线高或低百分之几，三条线对应三个周期。离均线太远时常被读作要往回走。",
     en_d="How many percent the close is above or below its n-bar average, for three lengths. A large distance is often read as a pull back to come.")
def _bias(b, n1, n2, n3):
    return tuple(100 * (b.c - sma(b.c, n)) / sma(b.c, n) for n in (n1, n2, n3))


@ind("psy", "momentum", "心理线 PSY", "Psychological line (PSY)", (("n", 12, 1, 200), ("m", 6, 1, 100)),
     outs="psy:line:PSY;ma:line:均线/Average", guides=(75, 25), rng=(0, 100),
     zh_d="最近 n 根里上涨的天数占百分之几。",
     en_d="The percentage of the last n bars that closed up.")
def _psy(b, n, m):
    up = (b.c > shift(b.c, 1)).astype(float)
    up[0] = NAN
    p = 100 * rsum(up, n) / n
    return p, sma(p, m)


@ind("brar", "momentum", "人气意愿指标 BRAR", "BRAR", (("n", 26, 1, 200),), outs="ar:line:AR;br:line:BR", guides=(100,),
     zh_d="AR 比较开盘价上方和下方的空间，BR 比较昨天收盘价上方和下方的空间。100 表示两边一样大。",
     en_d="AR compares the room above and below the open, BR the room above and below yesterday's close. 100 means the two sides are equal.")
def _brar(b, n):
    prev = shift(b.c, 1)
    ar = 100 * rsum(b.h - b.o, n) / rsum(b.o - b.l, n)
    br = 100 * rsum(np.maximum(0, b.h - prev), n) / rsum(np.maximum(0, prev - b.l), n)
    return ar, br


@ind("cr", "momentum", "能量指标 CR", "CR", (("n", 26, 1, 200),), guides=(100,),
     zh_d="以昨天最高价和最低价的中点为界，比较今天在它上方和下方走了多远，n 根累加。",
     en_d="Taking the midpoint of yesterday's high and low as the line, how far today went above it against how far below, summed over n bars.")
def _cr(b, n):
    mid = shift((b.h + b.l) / 2, 1)
    return 100 * rsum(np.maximum(0, b.h - mid), n) / rsum(np.maximum(0, mid - b.l), n)


@ind("dma", "momentum", "平行线差 DMA", "DMA (difference of averages)", (("short", 10, 1, 200), ("long", 50, 2, 400), ("m", 10, 1, 100)),
     outs="dif:line:DIF;ama:line:AMA", guides=(0,),
     zh_d="短均线减长均线（DIF）和它自己的均线（AMA）。",
     en_d="A short average minus a long one (DIF), and an average of that gap (AMA).")
def _dma(b, short, long, m):
    d = sma(b.c, short) - sma(b.c, long)
    return d, sma(d, m)


def _half_smooth(x):
    out, prev = _full(x), None
    for i in range(len(x)):
        if np.isfinite(x[i]):
            prev = x[i] if prev is None else prev + 0.5 * (x[i] - prev)
        if prev is not None:
            out[i] = prev
    return out


@ind("stc", "momentum", "沙夫趋势周期 STC", "Schaff trend cycle (STC)", (("fast", 23, 2, 200), ("slow", 50, 3, 400), ("cycle", 10, 2, 100)),
     guides=(75, 25), rng=(0, 100),
     zh_d="对 MACD 连做两次随机指标变换，0 到 100。想比 MACD 更早反映趋势的转向。",
     en_d="The stochastic formula applied twice to MACD, 0 to 100, meant to show a turn in trend earlier than MACD does.")
def _stc(b, fast, slow, cycle):
    m = warm(ema(b.c, fast) - ema(b.c, slow), slow - 1)
    d1 = _half_smooth(stoch_raw(m, m, m, cycle))
    return _half_smooth(stoch_raw(d1, d1, d1, cycle))


@ind("smi", "momentum", "随机动量指数 SMI", "Stochastic momentum index (SMI)", (("n", 10, 1, 200), ("smooth", 3, 1, 50), ("signal", 3, 1, 50)),
     outs="smi:line:SMI;signal:line:信号线/Signal", guides=(40, -40), rng=(-100, 100),
     zh_d="收盘价离最近 n 根高低区间中点有多远，−100 到 100，做两次平滑。",
     en_d="How far the close is from the midpoint of the n-bar range, −100 to 100, smoothed twice.")
def _smi(b, n, smooth, signal):
    hh, ll = rmax(b.h, n), rmin(b.l, n)
    two = lambda x: ema(ema(x, smooth), smooth)  # noqa: E731
    s = 100 * two(b.c - (hh + ll) / 2) / (0.5 * two(hh - ll))
    return s, ema(s, signal)


@ind("pctb", "momentum", "布林带位置 %B", "Bollinger %B", (("n", 20, 2, 400), ("k", 2.0, 0.1, 10.0)), guides=(1, 0),
     zh_d="收盘价在布林带里的位置：0 在下轨，1 在上轨，超出就是冲出了带子。",
     en_d="Where the close sits in the Bollinger band: 0 on the lower band, 1 on the upper, beyond them outside the band.")
def _pctb(b, n, k):
    up, _, lo = _boll(b, n, k)
    return (b.c - lo) / (up - lo)


@ind("zscore", "momentum", "价格 Z 分数", "Price z-score", (("n", 20, 2, 400),), guides=(2, -2),
     zh_d="收盘价离 n 根均线有几个标准差。",
     en_d="How many standard deviations the close is from its n-bar average.")
def _zscore(b, n):
    return (b.c - sma(b.c, n)) / rstd(b.c, n)


@ind("imi", "momentum", "日内动量指数 IMI", "Intraday momentum index (IMI)", (("n", 14, 1, 200),), guides=(70, 30), rng=(0, 100),
     zh_d="和 RSI 类似，但比的是每根 K 线收盘和开盘的差：阳线实体之和占全部实体之和的比重。",
     en_d="Like RSI, but on each bar's close against its open: the share of up-bar bodies in all bodies.")
def _imi(b, n):
    g, l = rsum(np.where(b.c > b.o, b.c - b.o, 0.0), n), rsum(np.where(b.c < b.o, b.o - b.c, 0.0), n)
    return np.where(g + l > 0, 100 * g / (g + l), np.where(np.isfinite(g), 50.0, NAN))


@ind("pgo", "momentum", "PGO 震荡指标", "Pretty Good Oscillator (PGO)", (("n", 14, 1, 200),), guides=(3, -3),
     zh_d="收盘价离 n 根均线有几个平均真实波幅。",
     en_d="How many average true ranges the close is from its n-bar average.")
def _pgo(b, n):
    return (b.c - sma(b.c, n)) / warm(ema(true_range(b), n), n - 1)


@ind("streak", "momentum", "连涨连跌天数", "Up and down streak", (), outs="v:bars", guides=(0,),
     zh_d="收盘价已经连续上涨（正数）或下跌（负数）了几根。",
     en_d="How many bars in a row the close has risen (positive) or fallen (negative).")
def _streak(b):
    return streaks(b.c)


@ind("prank", "momentum", "价格分位", "Price percentile", (("n", 252, 5, 400),), guides=(80, 20), rng=(0, 100),
     zh_d="现在的收盘价比之前 n 根里百分之几的收盘价高。100 就是 n 根新高。",
     en_d="The percentage of the previous n closes that today's close is above. 100 is an n-bar high.")
def _prank(b, n):
    out = _full(b.c)
    if len(b.c) > n:
        w = _win(b.c, n + 1)
        out[n:] = (w[:, :-1] < w[:, -1:]).mean(axis=1) * 100
    return out


# ── Trend strength ────────────────────────────────────────────────────────────

@ind("adx", "trend", "趋向指标 DMI / ADX", "DMI / ADX", (("n", 14, 2, 200),),
     outs="pdi:line:+DI;mdi:line:−DI;adx:line:ADX", guides=(25,),
     zh_d="+DI 和 −DI 比较向上和向下的力度，ADX 衡量趋势有多强、不分方向。ADX 高于 25 通常算有趋势。",
     en_d="+DI and −DI compare upward and downward movement; ADX measures how strong the trend is, whichever way. Above 25 is usually called trending.")
def _adx(b, n):
    up, dn = b.h - shift(b.h, 1), shift(b.l, 1) - b.l
    pdm, mdm = np.where((up > dn) & (up > 0), up, 0.0), np.where((dn > up) & (dn > 0), dn, 0.0)
    pdm[0] = mdm[0] = NAN
    trn = rma(true_range(b), n)
    pdi, mdi = 100 * rma(pdm, n) / trn, 100 * rma(mdm, n) / trn
    tot = pdi + mdi
    dx = np.where(np.isfinite(tot), np.where(tot > 0, 100 * np.abs(pdi - mdi) / np.where(tot > 0, tot, 1.0), 0.0), NAN)
    return pdi, mdi, rma(dx, n)


@ind("aroon", "trend", "阿隆指标 Aroon", "Aroon", (("n", 25, 1, 200),), outs="up:line:Aroon Up;down:line:Aroon Down",
     guides=(70, 30), rng=(0, 100),
     zh_d="最近 n 根里，最高价和最低价出现在多久以前：刚创新高是 100，n 根之前是 0。",
     en_d="How long ago the highest high and the lowest low of n bars happened: 100 if just now, 0 if n bars ago.")
def _aroon(b, n):
    up, dn = _full(b.c), _full(b.c)
    if len(b.c) > n:
        up[n:] = 100 * (n - _win(b.h, n + 1)[:, ::-1].argmax(axis=1)) / n
        dn[n:] = 100 * (n - _win(b.l, n + 1)[:, ::-1].argmin(axis=1)) / n
    return up, dn


@ind("vortex", "trend", "涡旋指标 Vortex", "Vortex", (("n", 14, 1, 200),), outs="plus:line:VI+;minus:line:VI−", guides=(1,),
     zh_d="VI+ 量的是今天最高价离昨天最低价多远，VI− 反过来。VI+ 在上说明向上的力量占优。",
     en_d="VI+ measures today's high against yesterday's low, VI− the reverse. VI+ on top means upward movement dominates.")
def _vortex(b, n):
    trs = rsum(true_range(b), n)
    return rsum(np.abs(b.h - shift(b.l, 1)), n) / trs, rsum(np.abs(b.l - shift(b.h, 1)), n) / trs


@ind("chop", "trend", "震荡指数 Choppiness", "Choppiness index", (("n", 14, 2, 200),), guides=(61.8, 38.2), rng=(0, 100),
     zh_d="走势是来回震荡还是单边：越接近 100 越乱，越接近 0 越像一条直线。不分涨跌。",
     en_d="Whether prices chop sideways or trend: near 100 is choppy, near 0 is close to a straight line. It says nothing about direction.")
def _chop(b, n):
    return 100 * np.log10(rsum(true_range(b), n) / (rmax(b.h, n) - rmin(b.l, n))) / math.log10(n)


@ind("elder", "trend", "艾达多空力量", "Elder ray", (("n", 13, 1, 200),), outs="bull:line:多头力量/Bull power;bear:line:空头力量/Bear power", guides=(0,),
     zh_d="多头力量 = 最高价减 EMA，空头力量 = 最低价减 EMA。",
     en_d="Bull power is the high minus an EMA; bear power is the low minus the same EMA.")
def _elder(b, n):
    e = warm(ema(b.c, n), n - 1)
    return b.h - e, b.l - e


@ind("bop", "trend", "多空平衡 BOP", "Balance of power (BOP)", (("n", 14, 1, 200),), guides=(0,),
     zh_d="（收盘 − 开盘）÷（最高 − 最低）的均值：收在高位的阳线多就偏正，收在低位的阴线多就偏负。",
     en_d="The average of (close − open) / (high − low): positive when bars close strong, negative when they close weak.")
def _bop(b, n):
    return sma(np.where(b.h > b.l, (b.c - b.o) / np.where(b.h > b.l, b.h - b.l, 1.0), 0.0), n)


@ind("qstick", "trend", "Q 棒指标 QStick", "QStick", (("n", 8, 1, 200),), guides=(0,),
     zh_d="收盘减开盘的 n 根平均，单位是价格。正数说明阳线占上风。",
     en_d="The n-bar average of close minus open, in price units. Positive means up bars dominate.")
def _qstick(b, n):
    return sma(b.c - b.o, n)


@ind("er", "trend", "效率比 ER", "Efficiency ratio (ER)", (("n", 10, 1, 400),), rng=(0, 1),
     zh_d="n 根下来净走了多远，除以每根涨跌的绝对值之和。1 是一路直走，0 是原地打转。",
     en_d="The net move over n bars divided by the sum of each bar's move. 1 is a straight run, 0 is going nowhere.")
def _er(b, n):
    d = np.abs(b.c - shift(b.c, 1))
    return np.abs(b.c - shift(b.c, n)) / rsum(d, n)


@ind("slope", "trend", "回归斜率", "Regression slope", (("n", 20, 3, 400),), guides=(0,),
     zh_d="最近 n 根收盘价拟合直线的斜率，换算成每根百分之几。",
     en_d="The slope of the line fitted to the last n closes, as a percentage of the price per bar.")
def _slope(b, n):
    return 100 * linreg(b.c, n)[1] / b.c


@ind("r2", "trend", "回归拟合度 R²", "Regression R²", (("n", 20, 3, 400),), rng=(0, 1),
     zh_d="最近 n 根收盘价有多像一条直线：1 完全是直线，0 完全不像。不分涨跌。",
     en_d="How close the last n closes are to a straight line: 1 is a perfect line, 0 is nothing like one. It says nothing about direction.")
def _r2(b, n):
    return linreg(b.c, n)[2]


@ind("mass", "trend", "质量指数 Mass index", "Mass index", (("n", 9, 1, 100), ("sum", 25, 2, 200)), guides=(27, 26.5),
     zh_d="每根高低价差的 EMA 除以它的二次 EMA，累加 25 根。升过 27 再落回 26.5 以下，被读作可能要反转。",
     en_d="An EMA of the high-low range over its double EMA, summed over 25 bars. A rise above 27 and a fall back under 26.5 is read as a possible reversal.")
def _mass(b, n, total):
    e1 = ema(b.h - b.l, n)
    return warm(rsum(e1 / ema(e1, n), total), 2 * (n - 1))


# ── Volatility and risk ───────────────────────────────────────────────────────

@ind("atr", "vol", "平均真实波幅 ATR", "Average true range (ATR)", (("n", 14, 1, 200),),
     zh_d="每根 K 线的真实波幅（算上跳空）的平均值，单位是价格。常用来定止损的距离。",
     en_d="The average true range of a bar (gaps included), in price units. Often used to set how far away a stop goes.")
def _atr(b, n):
    return atr(b, n)


@ind("natr", "vol", "波幅百分比 NATR", "Normalised ATR (NATR)", (("n", 14, 1, 200),),
     zh_d="ATR 除以收盘价，换成百分比，方便不同价位的品种互相比较。",
     en_d="ATR as a percentage of the close, so instruments at different price levels can be compared.")
def _natr(b, n):
    return 100 * atr(b, n) / b.c


@ind("hv", "vol", "历史波动率", "Historical volatility", (("n", 20, 2, 400),),
     zh_d="最近 n 根收益率的标准差，换算成年化百分比。",
     en_d="The standard deviation of the last n returns, as an annual percentage.")
def _hv(b, n):
    return rstd(np.log(b.c / shift(b.c, 1)), n, ddof=1) * math.sqrt(b.ppy) * 100


@ind("parkinson", "vol", "帕金森波动率", "Parkinson volatility", (("n", 20, 2, 400),),
     zh_d="只用每根的最高价和最低价估算的年化波动率，比只看收盘价的算法更省数据；不含跳空。",
     en_d="Annual volatility estimated from each bar's high and low only: it needs less data than a close-to-close figure, and ignores gaps.")
def _parkinson(b, n):
    return np.sqrt(sma(np.log(b.h / b.l) ** 2, n) / (4 * math.log(2))) * math.sqrt(b.ppy) * 100


@ind("gk", "vol", "加曼–克拉斯波动率", "Garman–Klass volatility", (("n", 20, 2, 400),),
     zh_d="用开盘、最高、最低、收盘四个价估算的年化波动率；不含跳空。",
     en_d="Annual volatility estimated from open, high, low and close; it ignores gaps.")
def _gk(b, n):
    x = 0.5 * np.log(b.h / b.l) ** 2 - (2 * math.log(2) - 1) * np.log(b.c / b.o) ** 2
    return np.sqrt(np.maximum(sma(x, n), 0)) * math.sqrt(b.ppy) * 100


@ind("bbw", "vol", "布林带宽度", "Bollinger bandwidth", (("n", 20, 2, 400), ("k", 2.0, 0.1, 10.0)),
     zh_d="布林带上下轨的距离占中轨的百分之几。带宽很窄之后常跟着一段大波动，但不说明方向。",
     en_d="The distance between the Bollinger bands as a percentage of the middle. A very narrow band is often followed by a large move, in either direction.")
def _bbw(b, n, k):
    return 100 * 2 * k * rstd(b.c, n) / sma(b.c, n)


@ind("stdev", "vol", "标准差", "Standard deviation", (("n", 20, 2, 400),),
     zh_d="最近 n 根收盘价的标准差，单位是价格。",
     en_d="The standard deviation of the last n closes, in price units.")
def _stdev(b, n):
    return rstd(b.c, n)


@ind("chaikin_vol", "vol", "蔡金波动率", "Chaikin volatility", (("n", 10, 1, 200), ("roc", 10, 1, 200)), guides=(0,),
     zh_d="每根高低价差的 EMA，和 10 根之前相比变了百分之几。正数说明波动在放大。",
     en_d="The percentage change, over 10 bars, of an EMA of the high-low range. Positive means ranges are widening.")
def _chaikin_vol(b, n, roc):
    e = warm(ema(b.h - b.l, n), n - 1)
    return 100 * (e / shift(e, roc) - 1)


@ind("ulcer", "vol", "溃疡指数 Ulcer", "Ulcer index", (("n", 14, 2, 400),),
     zh_d="最近 n 根里，价格离区间最高收盘价的回撤的均方根。只算下跌，回撤越深越久数值越大。",
     en_d="The root mean square of the drawdown from the highest close of the window. Only falls count: deeper and longer drawdowns give a larger number.")
def _ulcer(b, n):
    mx = rmax(b.c, n)
    return np.sqrt(sma((100 * (b.c - mx) / mx) ** 2, n))


@ind("drawdown", "vol", "回撤", "Drawdown", (("n", 252, 2, 400),), guides=(0,),
     zh_d="现在的收盘价比最近 n 根里的最高收盘价低百分之几。",
     en_d="How many percent the close is below the highest close of the last n bars.")
def _drawdown(b, n):
    return 100 * (b.c / rmax(b.c, n) - 1)


@ind("amplitude", "vol", "振幅", "Daily range", (("n", 10, 1, 200),), outs="amp:bars:振幅/Range;ma:line:均值/Average",
     zh_d="每根的最高价减最低价，占前一根收盘价的百分之几，以及它的 n 根均值。",
     en_d="Each bar's high minus low as a percentage of the previous close, and its n-bar average.")
def _amplitude(b, n):
    a = 100 * (b.h - b.l) / shift(b.c, 1)
    return a, sma(a, n)


@ind("rr", "vol", "滚动收益风险比", "Rolling return-to-risk", (("n", 126, 20, 400),), guides=(0,),
     zh_d="最近 n 根的平均收益除以收益的标准差，再年化（没有减去无风险利率的夏普比率）。",
     en_d="The mean return of the last n bars over their standard deviation, annualised (a Sharpe ratio without the risk-free rate taken off).")
def _rr(b, n):
    r = b.c / shift(b.c, 1) - 1
    return sma(r, n) / rstd(r, n, ddof=1) * math.sqrt(b.ppy)


# ── Volume ────────────────────────────────────────────────────────────────────

def _clv(b):
    return np.where(b.h > b.l, ((b.c - b.l) - (b.h - b.c)) / np.where(b.h > b.l, b.h - b.l, 1.0), 0.0)


@ind("rvol", "volume", "相对成交量", "Relative volume", (("n", 20, 1, 400),), outs="v:bars", guides=(1,), volume=True,
     zh_d="今天的成交量是最近 n 根平均成交量的几倍。",
     en_d="Today's volume as a multiple of the average of the last n bars.")
def _rvol(b, n):
    return b.vol / sma(b.vol, n)


@ind("obv", "volume", "能量潮 OBV", "On-balance volume (OBV)", (), volume=True,
     zh_d="上涨日加上当天成交量，下跌日减去，一路累计。看的是线的方向，不是数值大小。",
     en_d="Volume added on up days and taken off on down days, running total. The direction of the line matters, not its level.")
def _obv(b):
    return np.cumsum(np.sign(np.diff(b.c, prepend=b.c[:1])) * b.vol)


@ind("adl", "volume", "累积派发线 A/D", "Accumulation/distribution line", (), volume=True,
     zh_d="每天按收盘价在当天高低区间里的位置给成交量加权（收在高位记正，收在低位记负），一路累计。",
     en_d="Each day's volume weighted by where the close sits in the day's range (positive near the high, negative near the low), running total.")
def _adl(b):
    return np.cumsum(_clv(b) * b.vol)


@ind("cmf", "volume", "蔡金资金流 CMF", "Chaikin money flow (CMF)", (("n", 20, 1, 400),), guides=(0,), volume=True,
     zh_d="最近 n 根里，按收盘位置加权的成交量占总成交量的比例，−1 到 1。",
     en_d="Volume weighted by the close's position in the range, as a share of all volume over n bars: −1 to 1.")
def _cmf(b, n):
    return rsum(_clv(b) * b.vol, n) / rsum(b.vol, n)


@ind("chaikin_osc", "volume", "蔡金震荡指标", "Chaikin oscillator", (("fast", 3, 1, 100), ("slow", 10, 2, 400)), guides=(0,), volume=True,
     zh_d="累积派发线的快 EMA 减慢 EMA，相当于给 A/D 线做的 MACD。",
     en_d="A fast EMA of the accumulation/distribution line minus a slow one: MACD for the A/D line.")
def _chaikin_osc(b, fast, slow):
    a = _adl(b)
    return warm(ema(a, fast) - ema(a, slow), slow - 1)


@ind("mfi", "volume", "资金流量指数 MFI", "Money flow index (MFI)", (("n", 14, 2, 200),), guides=(80, 20), rng=(0, 100), volume=True,
     zh_d="带成交量的 RSI：把每天的典型价格乘成交量当作资金流，上涨日的资金流占全部的比重。",
     en_d="RSI with volume: each day's typical price times volume is its money flow, and this is the share of it on up days.")
def _mfi(b, n):
    tp = (b.h + b.l + b.c) / 3
    d = tp - shift(tp, 1)
    pos, neg = np.where(d > 0, tp * b.vol, 0.0), np.where(d < 0, tp * b.vol, 0.0)
    pos[0] = neg[0] = NAN
    p, q = rsum(pos, n), rsum(neg, n)
    return np.where(np.isfinite(p + q), np.where(q > 0, 100 - 100 / (1 + p / np.where(q > 0, q, 1.0)), np.where(p > 0, 100.0, 50.0)), NAN)


@ind("force", "volume", "强力指数 Force", "Force index", (("n", 13, 1, 200),), guides=(0,), volume=True,
     zh_d="每天的涨跌额乘成交量，再做 EMA。大涨配大量时数值最大。",
     en_d="Each day's price change times its volume, smoothed with an EMA. Largest when a big move comes on heavy volume.")
def _force(b, n):
    return warm(ema((b.c - shift(b.c, 1)) * b.vol, n), n - 1)


@ind("vroc", "volume", "成交量变动率 VROC", "Volume rate of change", (("n", 14, 1, 400),), guides=(0,), volume=True,
     zh_d="今天的成交量比 n 根之前多或少百分之几。",
     en_d="How many percent today's volume is above or below the volume n bars ago.")
def _vroc(b, n):
    return 100 * (b.vol / shift(b.vol, n) - 1)


@ind("pvt", "volume", "量价趋势 PVT", "Price-volume trend (PVT)", (), volume=True,
     zh_d="每天的成交量乘当天涨跌幅，一路累计。和 OBV 类似，但涨跌越大记得越多。",
     en_d="Each day's volume times its percentage change, running total. Like OBV, but a bigger move counts for more.")
def _pvt(b):
    prev = shift(b.c, 1)
    return np.cumsum(np.where(np.isfinite(prev) & (prev > 0), b.vol * (b.c - prev) / np.where(prev > 0, prev, 1.0), 0.0))


@ind("nvi_pvi", "volume", "负量 / 正量指标 NVI、PVI", "Negative and positive volume index", (), outs="nvi:line:NVI;pvi:line:PVI", volume=True,
     zh_d="NVI 只在缩量的日子跟着价格变，PVI 只在放量的日子变，都从 1000 起算。",
     en_d="NVI follows the price only on days of lower volume, PVI only on days of higher volume. Both start at 1000.")
def _nvi_pvi(b):
    nvi, pvi = np.full(len(b.c), 1000.0), np.full(len(b.c), 1000.0)
    for i in range(1, len(b.c)):
        r = b.c[i] / b.c[i - 1] - 1 if b.c[i - 1] > 0 else 0.0
        nvi[i] = nvi[i - 1] * (1 + r) if b.vol[i] < b.vol[i - 1] else nvi[i - 1]
        pvi[i] = pvi[i - 1] * (1 + r) if b.vol[i] > b.vol[i - 1] else pvi[i - 1]
    return nvi, pvi


@ind("pvo", "volume", "成交量震荡百分比 PVO", "Percentage volume oscillator (PVO)", (("fast", 12, 1, 200), ("slow", 26, 2, 400), ("signal", 9, 1, 100)),
     outs="pvo:line:PVO;signal:line:信号线/Signal;hist:bars:柱/Hist", guides=(0,), volume=True,
     zh_d="成交量的 PPO：成交量的快 EMA 比慢 EMA 高或低百分之几。",
     en_d="PPO of volume: how many percent a fast EMA of volume is above or below a slow one.")
def _pvo(b, fast, slow, signal):
    return _macd_of(b.vol, fast, slow, signal, pct=True)


@ind("vr", "volume", "成交量比率 VR", "Volume ratio (VR)", (("n", 26, 1, 200),), guides=(100,), volume=True,
     zh_d="最近 n 根里，上涨日的成交量和下跌日的成交量之比（平盘日各算一半），100 表示两边一样。",
     en_d="Up-day volume over down-day volume in the last n bars (flat days split in half). 100 means the two are equal.")
def _vr(b, n):
    prev = shift(b.c, 1)
    part = lambda mask: rsum(np.where(np.isfinite(prev), np.where(mask, b.vol, 0.0), NAN), n)  # noqa: E731
    up, dn, flat = part(b.c > prev), part(b.c < prev), part(b.c == prev)
    return 100 * (up + flat / 2) / (dn + flat / 2)


@ind("dvol", "volume", "日均成交额", "Average traded value", (("n", 20, 1, 400),), money=True,
     zh_d="收盘价乘成交量的 n 根均值，也就是平均每天成交多少钱。",
     en_d="The n-bar average of close times volume: how much money changes hands on an average day.")
def _dvol(b, n):
    return sma(b.c * b.vol, n)


@ind("amihud", "volume", "阿米胡德非流动性", "Amihud illiquidity", (("n", 20, 2, 400),), money=True,
     zh_d="平均每 10 亿成交额对应百分之几的价格变动。数值越大，同样的钱越容易把价格推动，流动性越差。",
     en_d="The average percentage price move per 1 billion traded. The larger it is, the more the same money moves the price: poorer liquidity.")
def _amihud(b, n):
    money = b.c * b.vol
    r = np.abs(b.c / shift(b.c, 1) - 1)
    return sma(np.where(money > 0, r / np.where(money > 0, money, 1.0), NAN), n) * 1e11
