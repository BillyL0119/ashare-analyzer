"""The weekly publish: a file the quality gate rejects is never uploaded, and the live record is put back."""
import importlib.util
import json
import os
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))


@pytest.fixture
def qp(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("quant_publish", os.path.join(HERE, "..", "tools", "quant_publish.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "BACKEND", str(tmp_path))
    data = tmp_path / "data" / "quant"
    data.mkdir(parents=True)
    (data / "signals.json").write_text(json.dumps({"as_of": "2026-11-27", "week": "good"}))
    (data / "live_state.json").write_text(json.dumps({"started": "2026-11-20", "reviews": 1}))
    return mod, data


def fake_run(data, gate_code, calls):
    def run(cmd, **kw):
        calls.append(cmd)
        if "research.signals" in cmd:                         # the build: a new file, and the live record moves on
            (data / "signals.json").write_text(json.dumps({"as_of": "2026-12-04", "week": "new"}))
            (data / "live_state.json").write_text(json.dumps({"started": "2026-11-20", "reviews": 2}))
        code = gate_code if "research.quality_gate" in cmd else 0
        if kw.get("check") and code:
            raise RuntimeError("step failed")
        return types.SimpleNamespace(returncode=code, stdout="", stderr="")
    return run


def test_a_rejected_file_is_not_uploaded_and_the_record_is_restored(qp, monkeypatch):
    mod, data = qp
    calls = []
    monkeypatch.setattr(mod.subprocess, "run", fake_run(data, 1, calls))
    monkeypatch.setattr(mod.sys, "argv", ["quant_publish.py"])
    with pytest.raises(SystemExit) as e:
        mod.main()
    assert "quality gate failed" in str(e.value)
    assert json.loads((data / "signals.json").read_text())["week"] == "good"
    assert json.loads((data / "live_state.json").read_text())["reviews"] == 1
    assert json.loads((data / "signals.rejected.json").read_text())["week"] == "new"
    assert not any(c[0] in ("scp", "ssh") and "signals.json" in " ".join(c) for c in calls)        # nothing left the Mac


def test_a_file_that_passes_is_archived_and_uploaded(qp, monkeypatch):
    mod, data = qp
    calls = []
    monkeypatch.setattr(mod.subprocess, "run", fake_run(data, 0, calls))
    monkeypatch.setattr(mod.sys, "argv", ["quant_publish.py"])
    mod.main()
    flat = [" ".join(map(str, c)) for c in calls]
    gate = next(i for i, c in enumerate(flat) if "research.quality_gate" in c)
    upload = next(i for i, c in enumerate(flat) if c.startswith("scp") and "signals.json.tmp" in c)
    keep = next(i for i, c in enumerate(flat) if "research.archive" in c)
    assert gate < keep < upload and "--refreshed" not in flat[gate]
    assert json.loads((data / "signals.prev.json").read_text())["week"] == "good"                 # what the gate compared with
    assert json.loads((data / "signals.json").read_text())["week"] == "new"


def test_force_uploads_a_rejected_file_and_refresh_tells_the_gate(qp, monkeypatch):
    mod, data = qp
    calls = []
    monkeypatch.setattr(mod.subprocess, "run", fake_run(data, 1, calls))
    monkeypatch.setattr(mod.sys, "argv", ["quant_publish.py", "--force", "--refresh"])
    mod.main()
    flat = [" ".join(map(str, c)) for c in calls]
    assert any("research.quality_gate --refreshed" in c for c in flat)
    assert any(c.startswith("scp") and "signals.json.tmp" in c for c in flat)
