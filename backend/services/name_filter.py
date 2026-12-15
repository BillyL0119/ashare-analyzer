"""
Rude-name check for public names: paper-trading nicknames, contest names, class names.

App Store rule 1.2 asks apps that show other people's text to filter objectionable material (beside report and block,
which the iOS app has). Most users are secondary-school students, so the list leans strict. It only catches the
obvious; reports reach the admin inbox ("用户留言", topic "report") for the rest.

Two kinds of entries:
- SUBSTR: distinctive enough to match anywhere, after squashing spaces, punctuation and look-alike digits
  ("f u c k", "fu*k", "sh1t").
- WORDS: short English words that live inside harmless ones ("ass" in "class", "hell" in "shell"), matched only
  as whole words.
"""
import re

SUBSTR_EN = (
    "fuck", "fck", "bullshit", "shithead", "bitch", "cunt", "dickhead", "pussy", "whore", "slut", "bastard", "asshole",
    "motherf", "nigger", "nigga", "faggot", "retard", "porn", "penis", "vagina", "hitler", "nazi",
    "killyourself", "dumbass", "jackass", "wanker", "twat", "douche",
)
# Names that contain these innocently: Yoshitaka (shit), therapist (rapist), Kyson (kys), Fukuda (fuk), Dickens (dick).
WORDS_EN = ("dick", "shit", "shitty", "rapist", "kys", "ass", "fag", "rape", "sex", "cum", "tits", "nazi", "kkk", "isis", "hoe", "jizz", "dildo", "hell", "sb")
SUBSTR_ZH = (
    "傻逼", "傻b", "煞笔", "沙比", "操你", "草你", "肏", "妈的", "他妈", "尼玛", "你妈", "日你", "狗日", "王八蛋",
    "贱人", "婊子", "去死", "滚蛋", "脑残", "智障", "弱智", "废物", "鸡巴", "屌", "屄", "妓女", "做爱", "色情",
    "约炮", "希特勒", "纳粹",
    # Japanese and Korean basics (the app has both languages)
    "死ね", "殺す", "ばか", "クソ", "시발", "씨발", "병신", "개새끼",
)

_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s", "!": "i"})


def _squash(text: str) -> str:
    t = text.lower().translate(_LEET)
    return re.sub(r"[\s\W_]+", "", t)


def is_rude(text: str) -> bool:
    """True when a public name contains a word from the lists above."""
    if not text:
        return False
    squashed = _squash(text)
    if any(w in squashed for w in SUBSTR_EN) or any(w in squashed for w in SUBSTR_ZH):
        return True
    words = re.findall(r"[a-z]+", text.lower().translate(_LEET))
    return any(w in WORDS_EN for w in words)
