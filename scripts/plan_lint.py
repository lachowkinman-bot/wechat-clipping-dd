#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Planning consistency gate for the v5 reuse layer.

Checks that the planning documents, the persisted config, the phase status,
the batch plans, the frozen v4 baseline and the skill version agree with each
other. It is meant to run at the start and end of every phase, so that the
"plan says X, artifacts say Y" drift that this gate was created for cannot
silently return.

Usage:
  python plan_lint.py --root <vault>
  python plan_lint.py --root <vault> --skill-dir <skill repo> --require-tag --check-handoff
  python plan_lint.py --root <vault> --json

Exit code 0 only when every check passes. No third-party dependencies.
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

PLAN_VERSION_RE = re.compile(r"文档编号：\s*(DD-REUSE-PLAN-v[0-9A-Za-z.\-]+)")
VERSION_RE = re.compile(r"^(\d+\.\d+\.\d+(?:-[0-9A-Za-z.\-]+)?)$")
DEFAULT_SKILL_DIR = str(Path(__file__).resolve().parent.parent)


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def run(cmd, timeout=120):
    return subprocess.run([str(c) for c in cmd], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout,
                          env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))


def main(argv=None):
    ap = argparse.ArgumentParser(description="planning consistency gate")
    ap.add_argument("--root", default=os.environ.get("DD_ROOT") or os.getcwd())
    ap.add_argument("--skill-dir", default=os.environ.get("WCDD_SKILL_DIR") or DEFAULT_SKILL_DIR)
    ap.add_argument("--require-tag", action="store_true", help="require git tag v<VERSION> at HEAD")
    ap.add_argument("--check-handoff", action="store_true", help="also require handoff_gen --check to pass")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.root)
    dd = root / "_DD_Reports"
    meta = dd / "_meta"
    checks = []

    def add(cid, name, ok, evidence):
        checks.append({"id": cid, "name": name, "ok": bool(ok), "evidence": str(evidence)[:400]})

    # ---------- load inputs ----------
    plan_p = dd / "_REUSE_WORKFLOW_PLAN.md"
    cfg_p = meta / "workflow_config.json"
    st_p = meta / "phase_status.json"
    plan_text = plan_p.read_text(encoding="utf-8") if plan_p.exists() else ""
    cfg = load(cfg_p) if cfg_p.exists() else {}
    status = load(st_p) if st_p.exists() else {}
    man_p = dd / "_manifest.json"
    man = load(man_p) if man_p.exists() else {"items": []}

    # ---------- V: plan version consistency ----------
    m = PLAN_VERSION_RE.search(plan_text)
    plan_ver = m.group(1) if m else None
    vers = [plan_ver, cfg.get("plan_version"), status.get("plan_version")]
    add("PL-1", "plan doc / config / phase_status carry the same plan version",
        bool(plan_ver) and len(set(vers)) == 1, " doc=%r config=%r status=%r" % tuple(vers))
    add("PL-2", "config has schema and version", bool(cfg.get("schema")) and bool(cfg.get("version")),
        "schema=%r version=%r" % (cfg.get("schema"), cfg.get("version")))

    # ---------- A: declared artifact paths exist ----------
    missing = []
    for k, v in sorted((cfg.get("artifacts") or {}).items()):
        if not (root / v).exists():
            missing.append("%s=%s" % (k, v))
    add("PL-3", "every artifact path declared in config exists", not missing,
        "missing: " + "; ".join(missing) if missing else "%d paths ok" % len(cfg.get("artifacts") or {}))

    # ---------- S: phase status matches evidence ----------
    phases = status.get("phases") or {}
    active = status.get("active_phase")
    add("PL-4", "active phase is declared", active in phases, "active=%r phases=%s" % (active, sorted(phases)))
    bad_evidence = []
    for ph, st in sorted(phases.items()):
        if st != "completed":
            continue
        vp = meta / "verify" / ("%s_VERIFY.json" % ph)
        ok = False
        if vp.exists():
            try:
                ok = bool(load(vp).get("all_pass"))
            except Exception:  # noqa: BLE001
                ok = False
        if not ok:
            bad_evidence.append("%s(verify=%s all_pass=%s)" % (ph, vp.exists(), ok))
    add("PL-5", "every completed phase has an all_pass verify record", not bad_evidence,
        "; ".join(bad_evidence) if bad_evidence else "%d completed phases" % sum(1 for v in phases.values() if v == "completed"))

    # ---------- B: batch plans are explicit and non-overlapping ----------
    bp_dir = meta / "batch_plans"
    manifest_slugs = {it.get("slug") for it in man.get("items", [])}
    batch_problems = []
    batch_slugs = {}
    for bp in sorted(bp_dir.glob("*.json")) if bp_dir.exists() else []:
        try:
            b = load(bp)
        except Exception as e:  # noqa: BLE001
            batch_problems.append("%s unreadable: %s" % (bp.name, e))
            continue
        slugs = b.get("slugs") or []
        batch_slugs[bp.stem] = set(slugs)
        if not slugs:
            batch_problems.append("%s has no slugs" % bp.name)
        for s in slugs:
            if s not in manifest_slugs:
                archived = (dd / (s + ".dd.md")).exists() and (dd / "_data" / (s + ".json")).exists()
                if not archived:
                    batch_problems.append("%s: slug not in manifest: %s" % (bp.name, s[:40]))
        if b.get("policy") not in ("v4", "v5"):
            batch_problems.append("%s: policy must be v4 or v5" % bp.name)
    b45 = batch_slugs.get("b45")
    add("PL-6", "batch 45 plan exists with 5 explicit slugs and v4 policy",
        bool(b45) and len(b45) == 5 and (load(bp_dir / "b45.json").get("policy") == "v4" if (bp_dir / "b45.json").exists() else False),
        "b45=%d slugs" % len(b45) if b45 else "missing")
    overlap = []
    names = sorted(batch_slugs)
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            inter = batch_slugs[names[i]] & batch_slugs[names[j]]
            if inter:
                overlap.append("%s∩%s=%d" % (names[i], names[j], len(inter)))
    add("PL-7", "batch plans do not overlap (archived report/data allowed for renamed/deleted source slugs)",
        not overlap and not batch_problems,
        "; ".join(overlap + batch_problems) if (overlap or batch_problems) else "%d batch plans" % len(batch_slugs))

    # ---------- F: frozen v4 data baseline still recomputes ----------
    bv = dd / "_tools" / "baseline_v4.py"
    if not bv.exists():
        bv = Path(args.skill_dir) / "scripts" / "baseline_v4.py"
    r = run([sys.executable, bv, "--root", root, "--skill-dir", args.skill_dir, "--check"])
    add("PL-8", "frozen v4 data baseline recomputes (tooling drift ignored)", r.returncode == 0,
        (r.stdout or r.stderr or "").strip().splitlines()[0] if (r.stdout or r.stderr) else "no output")

    # ---------- X: excluded directory never referenced as data ----------
    x_items = [it.get("path") for it in man.get("items", [])
               if any(part.lower() == "x" for part in Path(str(it.get("path", ""))).parts)]
    snap_p = meta / "baseline_v4_snapshot.json"
    snap_x = load(snap_p).get("frozen", {}).get("boundary", {}).get("x_refs") if snap_p.exists() else None
    add("PL-9", "X boundary clean (manifest + baseline)", not x_items and snap_x == 0,
        "manifest_x=%d baseline_x=%r" % (len(x_items), snap_x))

    # ---------- I: workflow identity and artifact isolation ----------
    ident = cfg.get("workflow_identity") or {}

    def _norm(p):
        return os.path.normcase(os.path.abspath(str(p))) if p else ""

    root_in_x = any(part.lower() == "x" for part in Path(root).parts)
    ident_ok = (ident.get("workflow_id") == "wechat-clipping-dd"
                and _norm(ident.get("root")) == _norm(root)
                and Path(str(ident.get("skill_dir") or "")).name == "wechat-clipping-dd"
                and "X" in (ident.get("excluded_dirs") or [])
                and not root_in_x)
    add("PL-13", "workflow identity is wechat-clipping-dd and matches this root/skill", ident_ok,
        "id=%r root_match=%s skill=%r excluded=%r root_in_x=%s" % (
            ident.get("workflow_id"), _norm(ident.get("root")) == _norm(root),
            Path(str(ident.get("skill_dir") or "")).name, ident.get("excluded_dirs"), root_in_x))
    bad_paths = []
    for k, v in sorted((cfg.get("artifacts") or {}).items()):
        rel = str(v).replace("\\", "/")
        low = rel.lower()
        if not rel.startswith("_DD_Reports/") or low.startswith("_dd_reports/x/") or "/x/" in low:
            bad_paths.append("%s=%s" % (k, v))
    add("PL-14", "all v5 artifacts stay inside this workflow's _DD_Reports (no X)", not bad_paths,
        "; ".join(bad_paths) if bad_paths else "%d paths isolated" % len(cfg.get("artifacts") or {}))

    # ---------- V3: version sealing ----------
    sk = Path(args.skill_dir)
    ver = (sk / "VERSION").read_text(encoding="utf-8").strip() if (sk / "VERSION").exists() else ""
    changelog = (sk / "CHANGELOG.md").read_text(encoding="utf-8") if (sk / "CHANGELOG.md").exists() else ""
    heads = re.findall(r"^##\s+(\S+)", changelog, re.M)
    sealed = bool(VERSION_RE.match(ver)) and ver in [h.split(" - ")[0].lstrip("v") for h in heads]
    add("PL-10", "skill VERSION is semver and appears in CHANGELOG", sealed,
        "VERSION=%r changelog_heads=%s" % (ver, heads[:4]))
    if args.require_tag:
        tag = "v" + ver
        rt = run(["git", "-C", sk, "tag", "--points-at", "HEAD"])
        tags = rt.stdout.split()
        add("PL-11", "git tag v<VERSION> points at HEAD", rt.returncode == 0 and tag in tags,
            "want=%s got=%s" % (tag, tags[:5]))

    # ---------- H: handoff auto block fresh ----------
    if args.check_handoff:
        hg = sk / "scripts" / "handoff_gen.py"
        rh = run([sys.executable, hg, "--root", root, "--check"])
        add("PL-12", "handoff auto block is fresh", rh.returncode == 0 and "fresh" in ((rh.stdout or "") + (rh.stderr or "")).lower(),
            ((rh.stdout or "") + (rh.stderr or "")).strip().splitlines()[-1] if (rh.stdout or rh.stderr) else "no output")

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
