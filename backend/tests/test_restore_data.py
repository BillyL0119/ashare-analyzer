import importlib.util
import io
import json
import os
import pathlib
import sys
import tarfile

TOOLS = pathlib.Path(__file__).parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
spec = importlib.util.spec_from_file_location("restore_data", TOOLS / "restore_data.py")
rd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rd)
import data_backup as db  # noqa: E402


def make_archive(tmp_path):
    data, dest = tmp_path / "data", tmp_path / "backup"
    (data / "paper_trading").mkdir(parents=True)
    (data / "users.json").write_text('{"u": 1}')
    (data / "paper_trading" / "a.json").write_text('{"cash": 5}')
    db.main(str(data), str(dest))
    return data, dest / "latest.tar.gz"


def test_a_lost_data_folder_comes_back_identical(tmp_path):
    data, archive = make_archive(tmp_path)
    target = tmp_path / "fresh"
    log, refused = rd.restore(str(archive), str(target))
    assert refused == 0
    for rel in ("users.json", "paper_trading/a.json"):
        assert (target / rel).read_bytes() == (data / rel).read_bytes()


def test_existing_files_are_kept_or_moved_aside_never_overwritten(tmp_path):
    data, archive = make_archive(tmp_path)
    target = tmp_path / "live"
    target.mkdir()
    (target / "users.json").write_text('{"newer": true}')
    log, _ = rd.restore(str(archive), str(target))
    assert json.loads((target / "users.json").read_text()) == {"newer": True} and any("kept" in x for x in log)
    rd.restore(str(archive), str(target), force=True)
    assert json.loads((target / "users.json").read_text()) == {"u": 1}
    aside = [p for p in target.iterdir() if p.name.startswith(".pre-restore-")]
    assert len(aside) == 1 and json.loads((aside[0] / "users.json").read_text()) == {"newer": True}
    dry_target = tmp_path / "dry"
    rd.restore(str(archive), str(dry_target), dry=True)
    assert not dry_target.exists()


def test_paths_outside_the_backup_and_broken_json_are_refused(tmp_path):
    evil = tmp_path / "evil.tar.gz"
    with tarfile.open(evil, "w:gz") as tar:
        for name, body in (("../escape.json", b"{}"), ("/etc/passwd", b"x"), ("us_cache/x.json", b"{}"),
                           ("users.json", b"{not json"), ("classes/ok.json", b'{"ok": 1}')):
            info = tarfile.TarInfo(name)
            info.size = len(body)
            tar.addfile(info, io.BytesIO(body))
        link = tarfile.TarInfo("users.json.lnk")
        link.type = tarfile.SYMTYPE
        link.linkname = "/etc/passwd"
        tar.addfile(link)
    target = tmp_path / "t"
    log, refused = rd.restore(str(evil), str(target))
    assert refused == 5 and (target / "classes" / "ok.json").exists()
    assert not (tmp_path / "escape.json").exists() and not (target / "users.json").exists()
    assert not os.path.exists(target / "us_cache")


def test_a_journal_snapshot_folder_is_restored_into_journal(tmp_path):
    snap = tmp_path / "20261126-030000"
    snap.mkdir()
    (snap / "abc.json").write_text('{"entries": [{"id": "x"}]}')
    target = tmp_path / "data"
    log, refused = rd.restore(str(snap), str(target))
    assert refused == 0 and json.loads((target / "journal" / "abc.json").read_text())["entries"][0]["id"] == "x"
