"""
Company names as people write them, from the names the market-data feeds file.

Nasdaq (the screener list and the quote pages) names the security, not the company: "Alphabet Inc. Class C Capital
Stock", "SAP SE ADS", "ASML Holding N.V. New York Registry Shares", "Duke Energy Corporation (Holding Company)",
"American International Group Inc. New", "Coca-Cola Company (The)". tidy() keeps the company: "Alphabet Inc.",
"SAP SE", "ASML Holding N.V.", "Duke Energy Corporation", "American International Group Inc.", "The Coca-Cola
Company". Tencent's quote feed files the same kind of name and also capitalises every word ("Jp Morgan Chase & Co.",
"At&T Inc.", "Kkr & Co. Inc.", "Mccormick & Company"): feed_name() mends that as well. A few names no rule can mend are
fixed by hand in NAME_FIXES.

Used by the screener's lists (and so the heat map and the factor lab) and the server-rendered stock pages' titles.
same_company() tells the share classes of one company apart from other companies (heat map tiles, quote page peers).

No imports beyond the standard library.
"""
import re

# What describes the security rather than the company, from where it starts to the end of the name. Nasdaq sometimes
# drops the space before it ("Iron Mountain Incorporated (Delaware)Common Stock REIT").
_TAIL = re.compile(
    r"(?:\s+|(?<=\)))(?:(?:Class|Series) [A-Z](?:-\d)?\s+)?(?:"
    r"Common Stock|Capital Stock|Common Shares?|Ordinary Shares?|"
    r"(?:American |Global )?Deposit[ao]ry (?:Shares?|Receipts?)|Shares of Beneficial Interest|"
    r"(?:New York|NY) Registry Shares?|(?:Sponsored|Sponosred|Unsponsored)\b|"
    r"(?:Common )?(?:Subordinate |Limited |Multiple |Restricted )?(?:Non[- ]?)?Voting Shares?|Sub\. Vot|Non[- ]Voting|"
    r"(?:Shares )?Representing (?:Limited|LLC)|Shares(?=\s*$)|Common(?=\s*$)"
    r")\b.*$", re.I)
_ADR = re.compile(r"\s+(?:Class [A-Z](?:-\d)? )?AD[RS]s?$")  # "SAP SE ADS", "Nomura Holdings Inc ADR" (capitals only)
_NEW = re.compile(r"\s+(?:New|NEW)$")                       # Nasdaq's mark for a company formed anew: "Inc. New"
_PAREN = re.compile(r"\s*\([^()]*\)$")                      # "(Holding Company)", "(DE)", "(REIT)", "(Spain)", "(NEW)"
_OPEN_PAREN = re.compile(r"\s*\([^)]*$")                    # what the tail leaves of "ADR (representing Ten Class B Common Shares)"
_THE = re.compile(r"^(.+?),?\s*\(The\)(.*)$")              # "Coca-Cola Company (The)" -> "The Coca-Cola Company"
_TWICE = re.compile(r"^(.{6,}?)\s+\1$")                     # "Brookfield Renewable Corporation Brookfield Renewable Corporation"

# Names the feeds give to another security of the company: Nasdaq and Tencent both name BNS, the Bank of Nova Scotia's
# common shares, after one of its preferred issues. Keyed by the tidied name, so a corrected feed needs nothing here.
NAME_FIXES = {
    "Bank Nova Scotia Halifax Pfd 3": "The Bank of Nova Scotia",
}


_INITIALS = re.compile(r"(?:^|[\s.])[A-Za-z]\.$")          # "N.V.", "S.A.", "L.P.": that period belongs to the letters


def tidy(name: str, period: bool = True) -> str:
    """The company's name without the security's description, in single spaces. period=False drops a closing period
    after a word, as the screener's lists show names ("Apple Inc"), but not after initials ("ASML Holding N.V.").
    Falls back to the name as given when nothing would be left."""
    name = " ".join((name or "").split())
    m = _THE.match(name)
    out = f"The {m.group(1)}{m.group(2)}" if m else name
    while True:
        before = out
        for rule in (_TAIL, _OPEN_PAREN, _PAREN, _ADR, _NEW):
            out = rule.sub("", out).rstrip(" ,")
        if out == before:
            break
    m = _TWICE.match(out)
    if m:
        out = m.group(1)
    out = NAME_FIXES.get(out.rstrip("."), out) or name
    return out if period else without_period(out)


def without_period(name: str) -> str:
    """"Apple Inc." -> "Apple Inc", as the screener's lists show names; a period after initials stays ("N.V.")."""
    if name.endswith(".") and not _INITIALS.search(name):
        return name.rstrip(". ") or name
    return name


# Tencent's feed capitalises every word. Words that are really written in capitals or in lower case:
_KEEP = {"Dr", "Mr", "Mrs", "Ms", "St", "Jr", "Sr", "Ltd", "Plc", "Pty", "Bhd", "Hldg", "Hldgs", "Grp", "Mgmt", "Svcs",
         "Pfd", "Mfg", "Intl", "Natl", "Ctr", "Bros", "Cv"}
_CAPS = {"Etf", "Etfs", "Usd", "Reit", "Reits", "Adr", "Ads", "Esg", "Us", "Uk"}
_SMALL = {"Of", "And", "For", "The", "In", "On", "At", "De", "Du", "Des", "La", "Le", "Y", "Et"}
_WORD = re.compile(r"[A-Za-z][A-Za-z&']*")


def _case(word: str, first: bool) -> str:
    if "&" in word and len(word) <= 5 and word.replace("&", "").isalpha():
        return word.upper()                                         # At&T, S&p
    if word in _CAPS or (2 <= len(word) <= 4 and word.isalpha() and word not in _KEEP
                         and word[0].isupper() and word[1:].islower() and not re.search(r"[aeiouyAEIOUY]", word)):
        return word.upper()                                         # Etf, Jp, Kkr, Spdr, Qqq
    if not first and word in _SMALL:
        return word.lower()                                         # Bank Of New York
    if len(word) > 3 and word.startswith("Mc") and word[2].islower():
        return "Mc" + word[2].upper() + word[3:]                    # Mccormick
    return word


def feed_name(name: str) -> str:
    """A name from Tencent's quote feed, tidied and in the capitals people use ("Mccormick & Company, Incorporated"
    -> "McCormick & Company, Incorporated", "Jp Morgan Chase & Co." -> "JP Morgan Chase & Co.")."""
    out = tidy(name)
    if out in NAME_FIXES.values():
        return out
    pieces, first = [], True
    for part in re.split(r"(\s+)", out):
        if part and not part.isspace():
            part = _WORD.sub(lambda m, f=first: _case(m.group(0), f and m.start() == 0), part)
            first = False
        pieces.append(part)
    return "".join(pieces)


# ── several listings of one company ──────────────────────────────────────────────────────────────────────────────────

_CLASS = re.compile(r"\b(?:class|series)\s+[a-z]\b")


def name_words(name: str) -> list:
    """The words of a name in lower case, without "Class B" or "Series A" and a leading "The"."""
    words = re.findall(r"[a-z0-9&]+", _CLASS.sub(" ", str(name or "").lower()))
    return words[1:] if words[:1] == ["the"] else words


def _shares(r: dict):
    return r["market_cap"] / r["price"] if r.get("market_cap") and r.get("price") else None


def same_company(a: dict, b: dict) -> bool:
    """Whether two rows of the screener's list (name, market_cap, price) are listings of one company: GOOGL and GOOG,
    FOXA and FOX, BRK.B and BRK.A, LEN and LEN.B ("Lennar Corporation Class B"). One name is the start of the other,
    and Nasdaq gives every class the whole company at the listing's own price: either all its shares at that price, so
    market cap over price is the same count (FOX and FOXA 566.3M), or its shares in that class's terms, so the market
    caps are the same (BRK.A and BRK.B $1.22T). Funds of one family can show the same count (BlackRock's MUC, MHD and
    MUJ on 2026-12-16) but not the same name."""
    x, y = name_words(a.get("name")), name_words(b.get("name"))
    n = min(len(x), len(y))
    if not n or x[:n] != y[:n]:
        return False
    sa, sb = _shares(a), _shares(b)
    ca, cb = a.get("market_cap"), b.get("market_cap")
    return bool(sa and sb and abs(sa - sb) <= 1e-3 * max(sa, sb)) or bool(ca and cb and abs(ca - cb) <= 1e-2 * max(ca, cb))
