#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verifier for author DoD (GOAL-WECHAT-DD-V5-P2-P6) and new-user acceptance.

Modes:
  author (auto when _meta/phase_status.json exists, or --author-dod):
    phase/gate status, verify records P0-P6, author config/goal state,
    reuse/graph/skills artifacts, dynamic VERSION+CHANGELOG, tag, _tools sync,
    workflow audit manual_review_status pending; optional suites.
  new-user (auto when no author meta, or --new-user):
    queue zero, unique done == unique total, all unique done have report/data/attempt,
    reuse index/cards, honest manual pending; optional suites: evals, dd_eval,
    workflow_audit, handoff. Does not depend on author phase/goal/P4_VERIFY files.

Usage:
  python goal_verify.py --root <vault> [--skill-dir <skill>] [--json]
                        [--new-user | --author-dod] [--static-only] [--require-tag]
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

PHASES = ["P0", "P1", "P2", "P3", "P4", "P5", "P6"]
GATES = ["G0", "G1", "G2", "G3", "G4", "G5"]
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


def _skill_version(sk):
    p = Path(sk) / "VERSION"
    return p.read_text(encoding="utf-8").strip() if p.exists() else ""


def _manual_pending(dd):
    audit_p = dd / "_WORKFLOW_AUDIT.md"
    audit_t = audit_p.read_text(encoding="utf-8", errors="replace") if audit_p.exists() else ""
    pending = bool(re.search(r"manual_review_status[^a-zA-Z]{1,6}pending", audit_t))
    forged = bool(re.search(r"manual_review_status[^a-zA-Z]{1,6}(approved|signed|verified)", audit_t))
    return pending, forged, audit_p.exists()


def _skill_suites(checks, add, sk, root, tools, skill_evals=True):
    if skill_evals:
        evals_py = sk / "evals" / "run_evals.py"
        r = run([sys.executable, "-I", evals_py])
        tail = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()[-1] if (r.stdout or r.stderr) else ""
        add("GV-09", "skill evals run_evals.py all PASS", r.returncode == 0, tail[:300])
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


def _author_mode(checks, add, sk, root, dd, meta, tools, final_version, args):
    st_p = meta / "phase_status.json"
    st = load(st_p) if st_p.exists() else {}
    phases = st.get("phases") or {}
    gates = st.get("gates") or {}
    bad_ph = [p for p in PHASES if phases.get(p) != "completed"]
    bad_g = [g for g in GATES if gates.get(g) != "passed"]
    add("GV-01", "phase_status: P0-P6 completed and G0-G5 passed", not bad_ph and not bad_g,
        "incomplete_phases=%s incomplete_gates=%s" % (bad_ph, bad_g))
    bad_v = []
    for p in PHASES:
        vp = meta / "verify" / ("%s_VERIFY.json" % p)
        if not vp.exists():
            bad_v.append(p + ":missing"); continue
        try:
            if not load(vp).get("all_pass"):
                bad_v.append(p + ":all_pass=false")
        except Exception as e:  # noqa: BLE001
            bad_v.append("%s:unreadable(%s)" % (p, type(e).__name__))
    add("GV-02", "verify records P0-P6 exist with all_pass=true", not bad_v,
        "; ".join(bad_v) if bad_v else "7/7 all_pass")
    cfg_p = meta / "workflow_config.json"
    cfg = load(cfg_p) if cfg_p.exists() else {}
    missing_cfg = [k for k in ("budgets", "parity_rubric", "sandbox_protocol", "reuse_backfill_rule")
                   if not cfg.get(k)]
    gs_p = meta / "goal_state.json"
    missing_goal = [n for n, p in (("goal_state.json", gs_p), ("GOAL_TASK.md", meta / "GOAL_TASK.md")) if not p.exists()]
    add("GV-03", "workflow_config has M0 contracts and goal state files exist",
        not missing_cfg and not missing_goal, "missing_cfg=%s missing_goal=%s" % (missing_cfg, missing_goal))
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
    ver = _skill_version(sk)
    changelog = (sk / "CHANGELOG.md").read_text(encoding="utf-8") if (sk / "CHANGELOG.md").exists() else ""
    heads = re.findall(r"^##\s+(\S+)", changelog, re.M)
    ver_in_changelog = final_version in [h.split(" - ")[0].lstrip("v") for h in heads]
    add("GV-05", "skill VERSION is sealed at %s and listed in CHANGELOG" % final_version,
        ver == final_version and ver_in_changelog, "VERSION=%r changelog_heads=%s" % (ver, heads[:4]))
    unsynced, synced, historical = [], 0, 0
    if tools.is_dir():
        for p in sorted(tools.glob("*.py")):
            sp = sk / "scripts" / p.name
            if sp.exists():
                if sha(p) != sha(sp):
                    unsynced.append(p.name + ":hash-mismatch")
                else:
                    synced += 1
            elif SPEC_GEN_RE.match(p.name) or p.name in LEGACY_HELPERS:
                historical += 1
            else:
                unsynced.append(p.name + ":no-skill-source")
    add("GV-06", "_tools deployable scripts are byte-identical to skill scripts (v4 historical files exempt)",
        not unsynced and synced > 0, ("; ".join(unsynced) if unsynced else "synced=%d historical=%d" % (synced, historical)))
    pending, forged, audit_exists = _manual_pending(dd)
    add("GV-07", "manual_review_status remains honestly pending (no forged approval)",
        pending and not forged, "pending=%s forged=%s audit_exists=%s" % (pending, forged, audit_exists))
    if args.require_tag:
        rt = run(["git", "-C", sk, "tag", "--points-at", "HEAD"])
        tags = (rt.stdout or "").split()
        add("GV-08", "git tag v%s points at HEAD" % final_version, rt.returncode == 0 and ("v" + final_version) in tags,
            "tags_at_head=%s" % tags[:6])
    if not args.static_only:
        _skill_suites(checks, add, sk, root, tools, skill_evals=True)
        pl = tools / "plan_lint.py"
        r = run([sys.executable, pl, "--root", root, "--skill-dir", sk, "--require-tag", "--check-handoff"])
        tail = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()[-1] if (r.stdout or r.stderr) else ""
        add("GV-10", "plan_lint --require-tag --check-handoff PASS", r.returncode == 0, tail[:300])
        bv = tools / "baseline_v4.py"
        r = run([sys.executable, bv, "--root", root, "--skill-dir", sk, "--check"])
        tail = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()[0] if (r.stdout or r.stderr) else ""
        add("GV-11", "baseline_v4 --check BASELINE OK (current generation)", r.returncode == 0, tail[:300])


def _new_user_mode(checks, add, sk, root, dd, meta, tools, final_version, args):
    man = load(dd / "_manifest.json") if (dd / "_manifest.json").exists() else {"items": []}
    items = man.get("items", [])
    unique = [i for i in items if i.get("status") != "skipped" and i.get("count_as_unique") is not False]
    udone = [i for i in unique if i.get("status") == "done"]
    pending_n = man.get("remaining", man.get("counts", {}).get("pending_articles", 0))
    blocked_n = man.get("counts", {}).get("blocked", 0)
    processing = sum(1 for i in items if i.get("status") == "processing")
    add("NU-01", "queue is closed: pending=0 processing=0 blocked=0",
        pending_n == 0 and processing == 0 and blocked_n == 0,
        "pending=%s processing=%s blocked=%s" % (pending_n, processing, blocked_n))
    add("NU-02", "unique_done == unique_total (non-empty)", bool(unique) and len(udone) == len(unique),
        "%d/%d" % (len(udone), len(unique)))
    miss_r = [i["slug"] for i in udone if not (dd / (i["slug"] + ".dd.md")).exists()]
    miss_d = [i["slug"] for i in udone if not (dd / "_data" / (i["slug"] + ".json")).exists()]
    miss_l = [i["slug"] for i in udone if not (dd / "_attempts" / (i["slug"] + ".log")).exists()]
    add("NU-03", "all unique done have report, _data ledger and attempt log",
        not miss_r and not miss_d and not miss_l,
        "report=%d data=%d attempt=%d missing" % (len(miss_r), len(miss_d), len(miss_l)))
    reuse_ok = (dd / "_REUSE_INDEX.md").exists() and (dd / "_reuse").is_dir() and any((dd / "_reuse").glob("*.md"))
    add("NU-04", "reuse cards and _REUSE_INDEX exist", reuse_ok,
        "index=%s cards=%s" % ((dd / "_REUSE_INDEX.md").exists(), (dd / "_reuse").is_dir()))
    pending, forged, audit_exists = _manual_pending(dd)
    add("NU-05", "manual_review_status remains honestly pending (no forged approval)",
        pending and not forged, "pending=%s forged=%s audit_exists=%s" % (pending, forged, audit_exists))
    ver = _skill_version(sk)
    changelog = (sk / "CHANGELOG.md").read_text(encoding="utf-8") if (sk / "CHANGELOG.md").exists() else ""
    heads = re.findall(r"^##\s+(\S+)", changelog, re.M)
    add("NU-06", "skill VERSION/CHANGELOG readable (dynamic)", bool(ver) and ver in [h.split(" - ")[0].lstrip("v") for h in heads],
        "VERSION=%r" % ver)
    if args.require_tag:
        rt = run(["git", "-C", sk, "tag", "--points-at", "HEAD"])
        tags = (rt.stdout or "").split()
        add("NU-07", "git tag v%s points at HEAD" % final_version, rt.returncode == 0 and ("v" + final_version) in tags,
            "tags_at_head=%s" % tags[:6])
    if not args.static_only:
        evals_py = sk / "evals" / "run_evals.py"
        r = run([sys.executable, "-I", evals_py])
        tail = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()[-1] if (r.stdout or r.stderr) else ""
        add("NU-08", "skill evals run_evals.py all PASS", r.returncode == 0, tail[:300])
        r = run([sys.executable, sk / "scripts" / "dd_eval.py", "--root", root])
        tail = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()[-1] if (r.stdout or r.stderr) else ""
        add("NU-09", "dd_eval: hard failures 0, no baseline regression", r.returncode == 0, tail[:300])
        r = run([sys.executable, sk / "scripts" / "workflow_audit.py", "--root", root])
        out = (r.stdout or "") + (r.stderr or "")
        m = re.search(r"结论：\*\*(\d+)/(\d+) PASS\*\*", out)
        got = (int(m.group(1)), int(m.group(2))) if m else None
        add("NU-10", "workflow_audit 11/11 PASS", r.returncode == 0 and got == (11, 11),
            "conclusion=%s rc=%d" % (got, r.returncode))
        r = run([sys.executable, sk / "scripts" / "handoff_gen.py", "--root", root, "--check"])
        out = (r.stdout or "") + (r.stderr or "")
        add("NU-11", "handoff auto block fresh", r.returncode == 0 and "fresh" in out.lower(),
            out.strip().splitlines()[-1][:200] if out.strip() else "no output")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Verifier for author DoD and new-user acceptance")
    ap.add_argument("--root", default=os.environ.get("DD_ROOT") or os.getcwd())
    ap.add_argument("--skill-dir", default=os.environ.get("WCDD_SKILL_DIR") or None)
    ap.add_argument("--new-user", action="store_true", help="verify generic new-user acceptance (no author meta dependency)")
    ap.add_argument("--author-dod", action="store_true", help="force author GOAL DoD checks (P0-P6/G0-G5)")
    ap.add_argument("--static-only", action="store_true", help="skip command suites (fixtures)")
    ap.add_argument("--require-tag", action="store_true", help="require git tag v<VERSION> at HEAD")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.root)
    dd = root / "_DD_Reports"
    meta = dd / "_meta"
    if args.skill_dir:
        sk = Path(args.skill_dir)
    elif os.environ.get("WCDD_SKILL_DIR"):
        sk = Path(os.environ["WCDD_SKILL_DIR"])
    else:
        sk = Path(__file__).resolve().parent.parent
    final_version = _skill_version(sk)
    tools = dd / "_tools"
    author_mode = (not args.new_user) and (args.author_dod or (meta / "phase_status.json").exists())
    checks = []
    def add(cid, name, ok, evidence):
        checks.append({"id": cid, "name": name, "ok": bool(ok), "evidence": str(evidence)[:500]})
    if author_mode:
        _author_mode(checks, add, sk, root, dd, meta, tools, final_version, args)
    else:
        _new_user_mode(checks, add, sk, root, dd, meta, tools, final_version, args)
    passed = sum(1 for c in checks if c["ok"])
    if args.json:
        print(json.dumps({"mode": "author" if author_mode else "new-user", "version": final_version,
                          "passed": passed, "total": len(checks), "all_pass": passed == len(checks),
                          "checks": checks}, ensure_ascii=False, indent=1))
    else:
        for c in checks:
            print(("PASS " if c["ok"] else "FAIL ") + c["id"] + " " + c["name"] + " | " + c["evidence"])
        print("RESULT: %d/%d PASS" % (passed, len(checks)))
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
