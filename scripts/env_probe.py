#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Runtime environment probe for wechat-clipping-dd.

Usage:
  python scripts/env_probe.py --json [--root <vault>]

Writes <root>/_DD_Reports/_work/env-report.json when the vault has
_DD_Reports, otherwise <root>/_work/env-report.json. Standard library only;
optional tools (node/git/gh/requests/PyYAML) are reported as absent/unknown
without failing. Network probe is a 0.5s TCP connect and never bypasses proxy
settings; set WCDD_ENV_NO_NETWORK=1 to skip it.
"""
import argparse
import importlib.util
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import find_node  # noqa: E402

SCHEMA = "dd_env_probe_v1"


def _tool(args, timeout=4):
    exe = shutil.which(args[0])
    if not exe:
        return {"available": False, "path": None, "version": None, "error": "not_found",
                "status": "NOT_COLLECTED"}
    try:
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
        out = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()
        return {"available": r.returncode == 0, "path": exe,
                "version": out[0][:120] if out else None,
                "error": None if r.returncode == 0 else "rc=%d" % r.returncode,
                "status": "OK" if r.returncode == 0 else "NOT_COLLECTED"}
    except Exception as e:  # noqa: BLE001
        return {"available": False, "path": exe, "version": None,
                "error": type(e).__name__, "status": "NOT_COLLECTED"}


def _module(name):
    try:
        return {"installed": importlib.util.find_spec(name) is not None}
    except Exception:  # noqa: BLE001
        return {"installed": False}


def _network():
    if os.environ.get("WCDD_ENV_NO_NETWORK"):
        return {"available": None, "mode": "not_probed", "status": "NOT_COLLECTED",
                "note": "WCDD_ENV_NO_NETWORK=1"}
    proxy = {k: bool(os.environ.get(k)) for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")}
    t0 = time.time()
    try:
        s = socket.create_connection(("1.1.1.1", 53), timeout=0.5)
        s.close()
        return {"available": True, "mode": "tcp_probe_ok", "status": "OK", "endpoint": "1.1.1.1:53",
                "proxy_env_present": proxy, "elapsed_ms": int((time.time() - t0) * 1000)}
    except Exception as e:  # noqa: BLE001
        return {"available": False, "mode": "offline_or_blocked", "status": "NOT_COLLECTED",
                "endpoint": "1.1.1.1:53", "proxy_env_present": proxy, "error": type(e).__name__,
                "elapsed_ms": int((time.time() - t0) * 1000)}


def probe(root):
    root = Path(root).resolve()
    dd = root / "_DD_Reports"
    out_dir = (dd / "_work") if dd.is_dir() else (root / "_work")
    report_path = out_dir / "env-report.json"
    first_run = not report_path.exists()
    report = {
        "schema": SCHEMA,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "root": str(root),
        "first_run": first_run,
        "os": {"system": platform.system(), "release": platform.release(),
               "version": platform.version(), "machine": platform.machine()},
        "shell": {"family": "powershell" if os.name == "nt" else os.environ.get("SHELL", "sh"),
                  "executable": os.environ.get("COMSPEC") or os.environ.get("SHELL"),
                  "platform": os.name},
        "python": {"version": platform.python_version(), "implementation": platform.python_implementation(),
                   "executable": sys.executable, "utf8_mode": bool(sys.flags.utf8_mode)},
        "dependencies": {"requests": _module("requests"), "yaml": _module("yaml")},
        "node": _tool([find_node() or "node", "--version"]),
        "git": _tool(["git", "--version"]),
        "gh": _tool(["gh", "--version"]),
        "network": _network(),
        "permissions": {"root_writable": os.access(root, os.W_OK),
                        "vault_detected": dd.is_dir(),
                        "work_dir_writable": os.access(out_dir if out_dir.exists() else root, os.W_OK)},
        "path_encoding": {"filesystem": sys.getfilesystemencoding(),
                          "preferred": "utf-8",
                          "note": "Windows paths are handled via pathlib; set PYTHONUTF8=1 for console output."},
        "timezone": {"name": time.tzname[0] if time.tzname else None,
                     "utc_offset_seconds": -(time.altzone if time.daylight else time.timezone)},
        "report_path": str(report_path),
    }
    report["support_hints"] = _hints(report)
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(report_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return report


def _hints(r):
    hints = []
    if not r["permissions"]["root_writable"]:
        hints.append("root is not writable; copy the vault to a writable directory")
    if not r["dependencies"]["requests"]["installed"]:
        hints.append("requests not installed: python -m pip install requests")
    if not r["dependencies"]["yaml"]["installed"]:
        hints.append("PyYAML not installed: python -m pip install PyYAML")
    if not r["node"]["available"]:
        hints.append("Node.js missing: optional; only skill distillation/graph vendor steps need it")
    if r["network"]["available"] is False:
        hints.append("network unavailable/blocked: offline mode records needs_manual_browser instead of bypass")
    if not r["git"]["available"]:
        hints.append("git missing: optional; needed only for tag/release checks")
    return hints


def main(argv=None):
    ap = argparse.ArgumentParser(description="Environment probe (writes env-report.json)")
    ap.add_argument("--root", default=os.environ.get("DD_ROOT") or os.getcwd())
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    rep = probe(args.root)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        print("env probe: %s %s / Python %s / network=%s / report=%s" % (
            rep["os"]["system"], rep["os"]["release"], rep["python"]["version"],
            rep["network"]["available"], rep["report_path"]))
        for h in rep["support_hints"]:
            print(" - " + h)
    return 0


if __name__ == "__main__":
    sys.exit(main())
