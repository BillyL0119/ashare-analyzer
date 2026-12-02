import importlib.util
import pathlib
from datetime import date

spec = importlib.util.spec_from_file_location("maintenance_check", pathlib.Path(__file__).parent.parent.parent / "tools" / "maintenance_check.py")
mc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mc)


def test_holiday_table_is_flagged_from_november_of_its_last_year():
    years = {2026, 2027, 2028}
    assert mc.check_holidays(date(2027, 11, 30), years) == []
    assert mc.check_holidays(date(2028, 10, 31), years) == []
    assert "2029" in mc.check_holidays(date(2028, 11, 1), years)[0]
    assert "already 2029" in mc.check_holidays(date(2029, 1, 2), years)[0]


def test_membership_and_desk_age():
    assert mc.check_membership(date(2027, 6, 1), "2026-08-18") == []
    assert "days old" in mc.check_membership(date(2027, 9, 1), "2026-08-18")[0]
    assert mc.check_desk(6.5) == [] and "stopped" in mc.check_desk(15)[0] and "never" in mc.check_desk(None)[0]


def test_many_page_errors_are_flagged():
    assert mc.check_errors(20, 3) == [] and mc.check_errors(None, None) == []
    assert "21 page errors" in mc.check_errors(21, 4)[0] and "/admin/errors" in mc.check_errors(21, 4)[0]


def test_the_real_files_load():
    assert max(mc.load_holiday_years()) >= 2028


def test_security_txt_is_reminded_before_it_expires():
    text = "Contact: https://bestfriendstock.com/contact\nExpires: 2027-11-30T00:00:00.000Z\n"
    assert mc.check_security_txt(date(2027, 10, 15), text) == []                       # 46 days left
    assert "expires on 2027-11-30" in mc.check_security_txt(date(2027, 10, 17), text)[0]
    assert "expired on 2027-11-30" in mc.check_security_txt(date(2027, 12, 1), text)[0]
    assert "no Expires" in mc.check_security_txt(date(2027, 1, 1), "Contact: https://example.org\n")[0]
    with open(mc.SECURITY_TXT, encoding="utf-8") as fh:                                # the real file: valid today, with a contact
        real = fh.read()
    assert mc.check_security_txt(date.today(), real) == [] and "\nContact: https://bestfriendstock.com/contact\n" in real


def test_every_route_segment_is_something_nginx_can_match():
    """deploy/nginx/ashare takes the first path segment with [A-Za-z0-9_-]+ and looks for dist/_routes/<segment>/."""
    import os
    import re
    with open(os.path.join(mc.ROOT, "frontend", "src", "routes.js"), encoding="utf-8") as fh:
        js = fh.read()
    paths = re.findall(r":\s*'(/[^']*)'", js)
    assert len(paths) >= 25 and "/admin/quant" in paths and "/time-machine" in paths
    assert all(re.fullmatch(r"/|(/[A-Za-z0-9_-]+)+", p) for p in paths)
    with open(os.path.join(mc.ROOT, "deploy", "nginx", "ashare"), encoding="utf-8") as fh:
        conf = fh.read()
    assert "/_routes/$bfs_seg/index.html" in conf and "error_page 404 /_404.html;" in conf   # the repo copy documents the live file
