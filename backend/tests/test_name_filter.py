"""Rude-name filter for public names (App Store rule 1.2): catches the obvious, spares real names."""
from services.name_filter import is_rude


def test_catches_rude_names():
    for name in ("f u c k", "Sh1t", "傻逼123", "sb", "你妈的", "dumbass", "ASS", "死ね", "Kys", "dickhead"):
        assert is_rude(name), name


def test_spares_real_names():
    for name in ("Yoshitaka", "Classy", "Fukuda", "therapist", "Kyson", "Shell", "Hello", "张三", "Mishita",
                 "Cassie", "巴菲特粉丝", "逼近", "Dickens Fan", "sbrown", "Grass", "用户#1234"):
        assert not is_rude(name), name
