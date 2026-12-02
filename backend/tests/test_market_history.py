"""A century of market returns for the Monte Carlo's market part (services/market_history.py). No network."""
import io
import zipfile

import numpy as np
import pytest

from services import market_history as mh

SAMPLE = """This file was created by using the 202609 CRSP database.

,Mkt-RF,SMB,HML,RF
19260701,    0.09,   -0.23,   -0.28,    0.01
19260702,    0.45,   -0.34,   -0.03,    0.01
19871019,  -17.44,   -0.50,    1.20,    0.03
20260930,   -0.26,    0.32,   -0.88,    0.01
20261001,   99.00,    0.00,    0.00,    0.01
2026,   12.00,    1.00,    1.00,    4.00

Copyright 2026 Eugene F. Fama and Kenneth R. French
"""


def test_the_library_file_is_read_as_total_market_log_returns():
    days, r = mh.parse(SAMPLE.encode("latin-1"))
    assert days == ["1926-07-01", "1926-07-02", "1987-10-19", "2026-09-30"]          # the 99% day and the yearly row are not days
    assert r[0] == pytest.approx(np.log1p(0.0010)) and r[2] == pytest.approx(np.log1p(-0.1741))   # market minus bills, plus bills
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as z:
        z.writestr("F-F_Research_Data_Factors_daily.csv", SAMPLE)
    assert mh.parse(packed.getvalue())[0] == days                                     # the zip as downloaded reads the same


def test_a_callers_own_market_series_gets_the_century_in_front(tmp_path, monkeypatch):
    monkeypatch.setattr(mh, "PATH", str(tmp_path / "us_market_daily.csv"))
    monkeypatch.setattr(mh, "_mem", {"mtime": None, "days": None, "returns": None})
    own = np.array([0.01, -0.02, 0.005])
    assert mh.load() is None and len(mh.before("2020-01-01")) == 0
    assert mh.extend("2020-01-02", own) is not None and list(mh.extend("2020-01-02", own)) == list(own)   # no file: unchanged
    monkeypatch.setattr(mh, "MIN_DAYS", 3)
    with open(mh.PATH, "w", encoding="utf-8") as f:
        f.write("date,log_return\n2019-12-27,0.001\n2019-12-30,-0.002\n2019-12-31,0.003\n2020-01-02,0.5\n2020-01-03,0.5\n")
    days, r = mh.load()
    assert days[0] == "2019-12-27" and len(r) == 5
    assert list(mh.before("2020-01-02")) == [0.001, -0.002, 0.003] and len(mh.before("1990-01-01")) == 0
    long = mh.extend("2020-01-02", own)                              # the caller's days stay last, the file's overlap is dropped
    assert list(long) == [0.001, -0.002, 0.003, 0.01, -0.02, 0.005]
    assert list(mh.before("2020-01-02", since="2019-12-30")) == [-0.002, 0.003]       # a memory that starts at a chosen day
    assert list(mh.extend("2020-01-02", own, since="2019-12-31")) == [0.003, 0.01, -0.02, 0.005]
    assert list(mh.extend("2020-01-02", own, since="2021-01-01")) == list(own)
    with open(mh.PATH, "w", encoding="utf-8") as f:                  # a broken download (too short) is not used
        f.write("date,log_return\n2019-12-31,0.003\n")
    import os
    os.utime(mh.PATH, (5, 5))
    assert mh.load() is None and list(mh.extend("2020-01-02", own)) == list(own)
