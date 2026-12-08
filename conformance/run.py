"""Run docker-backup-audit against every conformance case.

Written by Claude (Anthropic). Usage: python -I conformance/run.py [PYTHON]
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

CASES = Path(__file__).resolve().parent / "cases"
SECRET = "SuperSecretDbPassw0rd!"


def norm(c: str | None) -> str | None:
    return None if c is None else c.lstrip("/")


def match(f: dict[str, Any], code: str, container: str | None, mount: str | None) -> bool:
    return (f["code"] == code and (container is None or norm(f.get("container")) == container)
            and (mount is None or f.get("mount") == mount))


def check(d: Path, py: str) -> list[str]:
    spec: dict[str, Any] = json.loads((d / "case.json").read_text())
    errs: list[str] = []
    outs = {}
    for mode in ("json", "text"):
        args = [py, "-I", "-m", "docker_backup_audit", *spec["args"]] + (["--json"] if mode == "json" else [])
        p = subprocess.run(args, cwd=d, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
        outs[mode] = p
        if p.returncode != spec["exit"]:
            errs.append(f"{mode}: exit {p.returncode} != {spec['exit']}; stderr: {p.stderr.strip()[-300:]}")
        if SECRET in p.stdout or SECRET in p.stderr:
            errs.append(f"{mode}: output leaks an env secret")
    if spec["exit"] == 3:
        return errs
    try:
        rep = json.loads(outs["json"].stdout)
    except json.JSONDecodeError as e:
        return errs + [f"json output not JSON: {e}"]
    fs: list[dict[str, Any]] = rep.get("findings", [])
    for code, c, m in spec.get("required", []):
        if not any(match(f, code, c, m) for f in fs):
            errs.append(f"missing {code} {c} {m}; got {[(f['code'], f.get('container'), f.get('mount')) for f in fs]}")
    for code, c, m in spec.get("forbidden", []):
        if any(match(f, code, c, m) for f in fs):
            errs.append(f"forbidden {code} {c} {m} present")
    for code, text in spec.get("contains", {}).items():
        msgs = [f["message"] for f in fs if f["code"] == code]
        if not any(text in x for x in msgs):
            errs.append(f"{code}: no message contains {text!r}: {msgs}")
    if "verdict" in spec and rep.get("verdict") != spec["verdict"]:
        errs.append(f"verdict {rep.get('verdict')!r} != {spec['verdict']!r}")
    for k, v in spec.get("summary", {}).items():
        if rep.get("summary", {}).get(k) != v:
            errs.append(f"summary {k}={rep.get('summary', {}).get(k)!r} != {v!r}")
    for f in fs:
        if f.get("severity") not in ("error", "warning", "info") or not f.get("message"):
            errs.append(f"bad finding {f}")
    return errs


def main() -> int:
    py = sys.argv[1] if len(sys.argv) > 1 else sys.executable
    fails = 0
    dirs = sorted(p for p in CASES.iterdir() if (p / "case.json").exists())
    for d in dirs:
        errs = check(d, py)
        print(("FAIL " if errs else "pass ") + d.name)
        for e in errs:
            print("     " + e)
        fails += bool(errs)
    print(f"{len(dirs) - fails}/{len(dirs)} passed")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
