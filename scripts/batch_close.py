#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Close one DD batch: checkpoint -> review -> eval -> handoff -> workflow audit.

Every step is run for real; a failing step is reported and makes the script exit 1.
The checkpoint can be skipped while a batch is still in progress.
P6 extends the close with incremental reuse/graph refresh (reuse_prescreen -> reuse_build ->
reuse_index -> graph_build -> graph_eval) when the scripts and manifest are present.

Usage: python batch_close.py --root <vault> [--no-checkpoint] [--quiet]
"""
import argparse, os, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import dd_dir, resolve_root

HERE = Path(__file__).resolve().parent
PY = sys.executable
ENV = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")


def run(name, cmd, quiet=False):
    try:
        r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=ENV, timeout=1800)
        out = ((r.stdout or "") + (r.stderr or "")).strip()
        status = "OK" if r.returncode == 0 else "FAIL(rc=%d)" % r.returncode
        print("[%s] %s" % (status, name))
        if out and not quiet:
            print("\n".join(out.splitlines()[-12:]))
        return r.returncode
    except Exception as e:
        print("[FAIL] %s: %s" % (name, e))
        return 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--no-checkpoint", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    root = resolve_root(args.root)
    lock = dd_dir(root) / "_meta" / "pipeline.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, ("pid=%d started=%s\n" % (os.getpid(), time.strftime("%Y-%m-%dT%H:%M:%S%z"))).encode("utf-8"))
        os.close(fd)
    except FileExistsError:
        print("[FAIL] pipeline lock exists: %s (another close/gate writer is running; wait or remove only if stale)" % lock)
        return 1
    try:
        return _close_locked(args, root)
    finally:
        try:
            lock.unlink()
        except OSError:
            pass


def _close_locked(args, root):
    rcs = {}
    pipeline = dd_dir(root) / "_tools" / "dd_pipeline.py"
    if not args.no_checkpoint:
        if pipeline.exists():
            rcs["checkpoint"] = run("checkpoint", [PY, pipeline, "checkpoint"], args.quiet)
        else:
            print("[SKIP] checkpoint: %s not found" % pipeline)
    rcs["review"] = run("periodic review", [PY, HERE / "periodic_review.py", "--root", root, "--quiet"], args.quiet)
    rcs["eval"] = run("dd eval", [PY, HERE / "dd_eval.py", "--root", root, "--quiet"], args.quiet)
    # P6: incremental reuse + graph refresh before handoff/audit (best-effort; skipped if not installed in this vault)
    for name, script, extra in (
            ("reuse prescreen", "reuse_prescreen.py", ["--root", root, "--json"]),
            ("reuse build", "reuse_build.py", ["--root", root, "--json"]),
            ("reuse index", "reuse_index.py", ["--root", root, "--json"]),
            ("graph build", "graph_build.py", ["--root", root, "--json"]),
            ("graph eval", "graph_eval.py", ["--root", root, "--json"])):
        sp = HERE / script
        if sp.exists() and (dd_dir(root) / "_manifest.json").exists():
            rcs[name] = run(name, [PY, sp] + extra, args.quiet)
        else:
            print("[SKIP] %s: %s not found" % (name, sp))
    # v0.4 methodology sidecar refresh (best-effort; only when v5 reuse specs exist)
    specdir = dd_dir(root) / "_reuse" / "_specs"
    if specdir.is_dir() and any(specdir.glob("*.json")):
        for name, sub in (
                ("methodology build", ["build", "--root", str(root), "--json"]),
                ("methodology check", ["check", "--root", str(root), "--json"]),
                ("evidence store", ["evidence", "--root", str(root), "--json"]),
                ("skill queue", ["queue", "--root", str(root), "--json"])):
            sp = HERE / "methodology_layer.py"
            if sp.exists():
                rcs[name] = run(name, [PY, sp] + sub, args.quiet)
    rcs["handoff"] = run("handoff write", [PY, HERE / "handoff_gen.py", "--root", root, "--write"], args.quiet)
    rcs["audit"] = run("workflow audit", [PY, HERE / "workflow_audit.py", "--root", root], args.quiet)
    bad = {k: v for k, v in rcs.items() if v != 0}
    print("\nbatch_close: %s" % ("ALL OK" if not bad else "FAILED: %s" % bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
