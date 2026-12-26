"""Tests for the Python CVE gate and the exceptions it is allowed to honour."""

import datetime as dt
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("pip_audit_gate", ROOT / ".github/scripts/pip_audit_gate.py")
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)

TODAY = dt.date(2027, 1, 1)
EXC = [{"package": "orjson", "id": "PYSEC-1", "expires": "2027-01-24"}]


def _report(name="orjson", vid="PYSEC-1", fixes=(), aliases=()):
    vuln = {"id": vid, "fix_versions": list(fixes), "aliases": list(aliases)}
    return {"dependencies": [{"name": name, "version": "1.0", "vulns": [vuln]}]}


def test_listed_unfixed_cve_is_accepted():
    blocking, accepted = gate.evaluate(_report(), EXC, TODAY)
    assert blocking == [] and len(accepted) == 1


def test_exception_matches_by_alias():
    assert gate.evaluate(_report(vid="CVE-9", aliases=["PYSEC-1"]), EXC, TODAY)[0] == []


@pytest.mark.parametrize(
    "report, today, expected",
    [
        (_report(vid="PYSEC-2"), TODAY, "none yet"),
        (_report(name="other"), TODAY, "none yet"),
        (_report(fixes=["1.1"]), TODAY, "fix now available: 1.1"),
        (_report(), dt.date(2027, 1, 24), "expired"),
    ],
    ids=["unlisted-cve", "listed-id-on-other-package", "fix-released", "expired"],
)
def test_everything_else_blocks(report, today, expected):
    blocking, accepted = gate.evaluate(report, EXC, today)
    assert accepted == [] and expected in blocking[0]


def test_audit_that_did_not_run_is_not_treated_as_clean(monkeypatch, tmp_path):
    crashed = subprocess.CompletedProcess([], 1, stdout="", stderr="network down")
    monkeypatch.setattr(gate.subprocess, "run", lambda *a, **k: crashed)
    out = tmp_path / "findings.txt"
    monkeypatch.setattr("sys.argv", ["gate", "--findings-out", str(out)])
    assert gate.main() == 2
    assert "did not run" in out.read_text()


def test_exceptions_file_is_complete():
    for e in json.loads(gate.EXCEPTIONS.read_text(encoding="utf-8"))["exceptions"]:
        assert e["reason"] and e["package"] and e["id"]
        dt.date.fromisoformat(e["expires"])
