#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Goal completion verifier (DoD) for GOAL-WECHAT-DD-V5-P2-P6.

Checks the Goal Task Book definition of done:
  static : phase_status P0-P6 completed / G0-G5 passed; _meta/verify/P0..P6
           all_pass; config budgets/parity_rubric/sandbox_protocol/
           reuse_backfill_rule; reuse/graph/skills artifacts; skill VERSION
           0.2.0 + CHANGELOG; optional git tag; _tools byte-sync; workflow audit
           manual_review_status still pending.
  suites : skill evals, plan_lint --require-tag --check-handoff, baseline_v4
           --check, dd_eval, workflow_audit (11/11 PASS), handoff_gen --check.

Usage:
  python goal_verify.py --root <vault> [--skill-dir <skill>] [--static-only] [--json]

Exit 0 only when every check passes. No third-party dependencies.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

DEFAULT_SKILL_DIR = r"C:\Users\Kinman\.agents\skills\wechat-clipping-dd"
PHASES = ["P0", "P1", "P2", "P3", "P4", "P5", "P6"]
GATES = ["G0", "G1", "G2", "G3", "G4", "G5"]
FINAL_VERSION = "0.2.0"
GRAPH_FILES = ["ontology.md", "nodes.jsonl", "edges.jsonl", "graph.jsonld", "stats.md"]
SPEC_GEN_RE = re.compile(r"^make_b\d+_specs\.py$")
LEGACY_HELPERS = {"dump_texts.py", "fetch_cn.py", "inspect_probe.py", "links.py", "moe_links.py",
                  "pagetext.py", "pdftext.py", "search_bing.py", "sitegrep.py", "stat_sentences.py",
                  "webprobe.py"}


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd, timeout=1800):
    return subprocess.run([str(c) for c in cmd], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout,
                          env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Goal DoD verifier (GOAL-WECHAT-DD-V5-P2-P6)")
    ap.add_argument("--root", default=os.environ.get("DD_ROOT") or os.getcwd())
    ap.add_argument("--skill-dir", default=os.environ.get("WCDD_SKILL_DIR") or DEFAULT_SKILL_DIR)
    ap.add_argument("--static-only", action="store_true", help="skip command suites (fixtures)")
    ap.add_argument("--require-tag", action="store_true", help="require git tag v<VERSION> at HEAD")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.root)
    dd = root / "_DD_Reports"
    meta = dd / "_meta"
    sk = Path(args.skill_dir)
    final_version = (sk / "VERSION").read_text(encoding="utf-8").strip() if (sk / "VERSION").exists() else FINAL_VERSION
    checks = []

    def add(cid, name, ok, evidence):
        checks.append({"id": cid, "name": name, "ok": bool(ok), "evidence": str(evidence)[:500]})

    # ---------- static: phase/gate status ----------
    st_p = meta / "phase_status.json"
    st = load(st_p) if st_p.exists() else {}
    phases = st.get("phases") or {}
    gates = st.get("gates") or {}
    bad_ph = [p for p in PHASES if phases.get(p) != "completed"]
    bad_g = [g for g in GATES if gates.get(g) != "passed"]
    add("GV-01", "phase_status: P0-P6 completed and G0-G5 passed", not bad_ph and not bad_g,
        "incomplete_phases=%s incomplete_gates=%s" % (bad_ph, bad_g))

    # ---------- static: verify records ----------
    bad_v = []
    for p in PHASES:
        vp = meta / "verify" / ("%s_VERIFY.json" % p)
        if not vp.exists():
            bad_v.append(p + ":missing")
            continue
        try:
            v = load(vp)
            if not v.get("all_pass"):
                bad_v.append(p + ":all_pass=false")
        except Exception as e:  # noqa: BLE001
            bad_v.append("%s:unreadable(%s)" % (p, type(e).__name__))
    add("GV-02", "verify records P0-P6 exist with all_pass=true", not bad_v,
        "; ".join(bad_v) if bad_v else "7/7 all_pass")

    # ---------- static: config contract + goal state ----------
    cfg_p = meta / "workflow_config.json"
    cfg = load(cfg_p) if cfg_p.exists() else {}
    missing_cfg = [k for k in ("budgets", "parity_rubric", "sandbox_protocol", "reuse_backfill_rule")
                   if not cfg.get(k)]
    gs_p = meta / "goal_state.json"
    missing_goal = [n for n, p in (("goal_state.json", gs_p), ("GOAL_TASK.md", meta / "GOAL_TASK.md")) if not p.exists()]
    add("GV-03", "workflow_config has M0 contracts and goal state files exist",
        not missing_cfg and not missing_goal,
        "missing_cfg=%s missing_goal=%s" % (missing_cfg, missing_goal))

    # ---------- static: reuse / graph / skills artifacts ----------
    reuse_dir = dd / "_reuse"
    reuse_ok = reuse_dir.is_dir() and any(reuse_dir.glob("*.md"))
    index_ok = (dd / "_REUSE_INDEX.md").exists()
    graph = dd / "_graph"
    g_missing = [f for f in GRAPH_FILES if not (graph / f).exists()]
    skills_dir = dd / "_skills"
    skill_records = list(skills_dir.rglob("skill_record.json")) if skills_dir.is_dir() else []
    verified_records = 0
    for sr in skill_records:
        try:
            t = sr.read_text(encoding="utf-8", errors="replace")
            if '"verified"' in t or "'verified'" in t:
                verified_records += 1
        except Exception:  # noqa: BLE001
            pass
    add("GV-04", "reuse cards / _REUSE_INDEX / _graph artifacts / _skills verified record exist",
        reuse_ok and index_ok and not g_missing and verified_records >= 1,
        "reuse=%s index=%s graph_missing=%s skill_records=%d verified_records=%d" % (
            reuse_ok, index_ok, g_missing, len(skill_records), verified_records))

    # ---------- static: skill version sealed ----------
    ver = (sk / "VERSION").read_text(encoding="utf-8").strip() if (sk / "VERSION").exists() else ""
    changelog = (sk / "CHANGELOG.md").read_text(encoding="utf-8") if (sk / "CHANGELOG.md").exists() else ""
    heads = re.findall(r"^##\s+(\S+)", changelog, re.M)
    ver_in_changelog = final_version in [h.split(" - ")[0].lstrip("v") for h in heads]
    add("GV-05", "skill VERSION is sealed at %s and listed in CHANGELOG" % final_version,
        ver == final_version and ver_in_changelog, "VERSION=%r changelog_heads=%s" % (ver, heads[:4]))

    # ---------- static: _tools byte-sync with skill scripts ----------
    tools = dd / "_tools"
    unsynced = []
    synced = 0
    historical = 0
    if tools.is_dir():
        for p in sorted(tools.glob("*.py")):
            sp = sk / "scripts" / p.name
            if sp.exists():
                if sha(p) != sha(sp):
                    unsynced.append(p.name + ":hash-mismatch")
                else:
                    synced += 1
            elif SPEC_GEN_RE.match(p.name) or p.name in LEGACY_HELPERS:
                historical += 1  # frozen v4 historical evidence, not a deployable skill script
            else:
                unsynced.append(p.name + ":no-skill-source")
    add("GV-06", "_tools deployable scripts are byte-identical to skill scripts (v4 historical files exempt)",
        not unsynced and synced > 0,
        ("; ".join(unsynced) if unsynced else "synced=%d historical=%d" % (synced, historical)))

    # ---------- static: manual review status honest ----------
    audit_p = dd / "_WORKFLOW_AUDIT.md"
    audit_t = audit_p.read_text(encoding="utf-8", errors="replace") if audit_p.exists() else ""
    manual_pending = bool(re.search(r"manual_review_status[^a-zA-Z]{1,6}pending", audit_t))
    forged = bool(re.search(r"manual_review_status[^a-zA-Z]{1,6}(approved|signed|verified)", audit_t))
    add("GV-07", "manual_review_status remains honestly pending (no forged approval)",
        manual_pending and not forged, "pending=%s forged=%s audit_exists=%s" % (manual_pending, forged, audit_p.exists()))

    if args.require_tag:
        rt = run(["git", "-C", sk, "tag", "--points-at", "HEAD"])
        tags = (rt.stdout or "").split()
        add("GV-08", "git tag v%s points at HEAD" % final_version, rt.returncode == 0 and ("v" + final_version) in tags,
            "tags_at_head=%s" % tags[:6])

    # ---------- suites (skipped in static-only fixture mode) ----------
    if not args.static_only:
        evals_py = sk / "evals" / "run_evals.py"
        r = run([sys.executable, "-I", evals_py])
        tail = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()[-1] if (r.stdout or r.stderr) else ""
        add("GV-09", "skill evals run_evals.py all PASS", r.returncode == 0, tail[:300])

        pl = tools / "plan_lint.py"
        r = run([sys.executable, pl, "--root", root, "--skill-dir", sk, "--require-tag", "--check-handoff"])
        tail = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()[-1] if (r.stdout or r.stderr) else ""
        add("GV-10", "plan_lint --require-tag --check-handoff PASS", r.returncode == 0, tail[:300])

        bv = tools / "baseline_v4.py"
        r = run([sys.executable, bv, "--root", root, "--skill-dir", sk, "--check"])
        tail = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()[0] if (r.stdout or r.stderr) else ""
        add("GV-11", "baseline_v4 --check BASELINE OK (current generation)", r.returncode == 0, tail[:300])

        r = run([sys.executable, sk / "scripts" / "dd_eval.py", "--root", root])
        tail = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()[-1] if (r.stdout or r.stderr) else ""
        add("GV-12", "dd_eval: hard failures 0, no baseline regression", r.returncode == 0, tail[:300])

        r = run([sys.executable, sk / "scripts" / "workflow_audit.py", "--root", root])
        out = (r.stdout or "") + (r.stderr or "")
        m = re.search(r"结论：\*\*(\d+)/(\d+) PASS\*\*", out)
        got = (int(m.group(1)), int(m.group(2))) if m else None
        add("GV-13", "workflow_audit 11/11 PASS", r.returncode == 0 and got == (11, 11),
            "conclusion=%s rc=%d" % (got, r.returncode))

        r = run([sys.executable, sk / "scripts" / "handoff_gen.py", "--root", root, "--check"])
        out = (r.stdout or "") + (r.stderr or "")
        add("GV-14", "handoff auto block fresh", r.returncode == 0 and "fresh" in out.lower(),
            out.strip().splitlines()[-1][:200] if out.strip() else "no output")

    passed = sum(1 for c in checks if c["ok"])
    if args.json:
        print(json.dumps({"passed": passed, "total": len(checks), "all_pass": passed == len(checks),
                          "checks": checks}, ensure_ascii=False, indent=1))
    else:
        for c in checks:
            print(("PASS " if c["ok"] else "FAIL ") + c["id"] + " " + c["name"] + " | " + c["evidence"])
        print("RESULT: %d/%d PASS" % (passed, len(checks)))
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
