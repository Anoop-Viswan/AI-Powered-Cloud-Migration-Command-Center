"""Fail on every Python CVE except documented ones that have no fix yet.

Usage: python .github/scripts/pip_audit_gate.py [--findings-out FILE]

A finding is accepted only while ALL of these hold:
  1. it is listed for that package in .github/pip-audit-exceptions.json
  2. the entry has not expired
  3. no fixed version has been released
So an exception cannot quietly outlive its reason. Exit 0 = nothing blocking,
1 = blocking findings, 2 = the audit itself did not run (never treated as clean).
"""

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXCEPTIONS = ROOT / ".github" / "pip-audit-exceptions.json"
AUDIT_CMD = [
    "pip-audit", "-r", str(ROOT / "requirements.txt"),
    "--require-hashes", "--disable-pip", "--format=json",
]


def evaluate(report: dict, exceptions: list[dict], today: dt.date) -> tuple[list[str], list[str]]:
    """Return (blocking, accepted) as sorted, de-duplicated report lines."""
    by_key = {(e["package"], e["id"]): e for e in exceptions}
    blocking, accepted = set(), set()
    for dep in report["dependencies"]:
        for vuln in dep.get("vulns", []):
            line = f"{dep['name']}=={dep['version']}: {vuln['id']}"
            ids = [vuln["id"], *vuln.get("aliases", [])]
            entry = next((by_key[(dep["name"], i)] for i in ids if (dep["name"], i) in by_key), None)
            fixes = vuln.get("fix_versions") or []
            if entry is None:
                blocking.add(f"{line} (fix: {', '.join(fixes) or 'none yet'})")
            elif fixes:
                blocking.add(f"{line} (fix now available: {', '.join(fixes)}; remove the exception)")
            elif today >= dt.date.fromisoformat(entry["expires"]):
                blocking.add(f"{line} (exception expired {entry['expires']}; re-check it)")
            else:
                accepted.add(f"{line} (no fix yet, accepted until {entry['expires']})")
    return sorted(blocking), sorted(accepted)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--findings-out", help="write blocking findings here, one per line")
    args = parser.parse_args()

    proc = subprocess.run(AUDIT_CMD, capture_output=True, text=True)
    try:
        report = json.loads(proc.stdout)
        blocking, accepted = evaluate(
            report, json.loads(EXCEPTIONS.read_text(encoding="utf-8"))["exceptions"], dt.date.today()
        )
    except (ValueError, KeyError) as exc:
        print(f"pip-audit did not produce a usable report ({exc!r}):\n{proc.stderr}", file=sys.stderr)
        blocking, accepted, code = ["pip-audit did not run, see workflow logs"], [], 2
    else:
        code = 1 if blocking else 0

    for line in accepted:
        print(f"ACCEPTED  {line}")
    for line in blocking:
        print(f"BLOCKING  {line}")
    if code == 0:
        print(f"OK: no blocking Python CVEs ({len(accepted)} accepted).")
    if args.findings_out:
        Path(args.findings_out).write_text("".join(f"{b}\n" for b in blocking), encoding="utf-8")
    return code


if __name__ == "__main__":
    sys.exit(main())
