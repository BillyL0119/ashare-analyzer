#!/usr/bin/env python3
"""
Put back what tools/data_backup.py (site data) or tools/journal_backup.py / journal_pull.py (investing journal) saved.
Never destroys anything: a file that already exists is left alone, or with --force moved aside first.

    restore_data.py ARCHIVE.tar.gz  TARGET_DATA_DIR            # a site-data archive (e.g. 2026-11-25.tar.gz from the Mac)
    restore_data.py SNAPSHOT_DIR    TARGET_DATA_DIR            # a journal snapshot folder of <hash>.json files
    options: --dry-run (only say what would happen)  --force (move existing files to <target>/.pre-restore-<time>/ first)

TARGET_DATA_DIR is the backend's data folder (/root/ashare-analyzer/backend/data on the server). Only the paths the backup
holds are accepted: nothing outside them, no absolute or ".." paths, no links, and every .json file must parse before it is
written. Prints one line per outcome and a summary; exit status 1 if anything was refused.
"""
import json
import os
import shutil
import sys
import tarfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from data_backup import INCLUDE  # noqa: E402  (the same list the backup uses)


def _safe(name: str) -> bool:
    parts = name.split("/")
    return (not name.startswith("/") and ".." not in parts and parts[0] in INCLUDE and not name.endswith("/"))


def _place(target: str, rel: str, data: bytes, force: bool, dry: bool, stamp: str, log: list) -> bool:
    if rel.endswith(".json"):
        try:
            json.loads(data)
        except ValueError:
            log.append(f"REFUSED  {rel}: not valid JSON")
            return False
    dest = os.path.join(target, rel)
    if os.path.exists(dest):
        if not force:
            log.append(f"kept     {rel}: already exists (use --force to replace it; the old file is moved aside)")
            return True
        aside = os.path.join(target, f".pre-restore-{stamp}", rel)
        if not dry:
            os.makedirs(os.path.dirname(aside), exist_ok=True)
            shutil.move(dest, aside)
        log.append(f"replaced {rel} (old copy in .pre-restore-{stamp}/)")
    else:
        log.append(f"restored {rel}")
    if not dry:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        tmp = dest + ".restoring"
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, dest)
    return True


def restore(source: str, target: str, force: bool = False, dry: bool = False) -> tuple:
    """-> (log lines, number refused)"""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    log, refused = [], 0
    if os.path.isdir(source):                                    # a journal snapshot
        for name in sorted(os.listdir(source)):
            if name.endswith(".json"):
                with open(os.path.join(source, name), "rb") as fh:
                    ok = _place(target, f"journal/{name}", fh.read(), force, dry, stamp, log)
                refused += 0 if ok else 1
        return log, refused
    with tarfile.open(source) as tar:
        for m in tar.getmembers():
            if not m.isfile():
                if not m.isdir():
                    log.append(f"REFUSED  {m.name}: not a regular file")
                    refused += 1
                continue
            if not _safe(m.name):
                log.append(f"REFUSED  {m.name}: not a path this backup holds")
                refused += 1
                continue
            ok = _place(target, m.name, tar.extractfile(m).read(), force, dry, stamp, log)
            refused += 0 if ok else 1
    return log, refused


def main(argv) -> int:
    args = [a for a in argv if not a.startswith("--")]
    if len(args) != 2:
        print(__doc__)
        return 2
    log, refused = restore(args[0], args[1], force="--force" in argv, dry="--dry-run" in argv)
    print("\n".join(log))
    print(f"{len(log) - refused} file(s) handled, {refused} refused" + (" (dry run: nothing written)" if "--dry-run" in argv else ""))
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
