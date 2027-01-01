#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""skill_pipeline.py - fixed-version wrapper around `longform-to-skill` v1.4.7.

Vendored tool: _DD_Reports/_tools/vendor/longform-to-skill (pinned in longform-to-skill.lock.json).
Staging layout:
  _DD_Reports/_skills/_build/<name>/            prepare output (extracted/, distill-pack.md, skill/<name>/ with evals/)
  _DD_Reports/_skills/_evidence/<name>/         grounding.json, source.txt, manifest.json, verify.json, evals/, logs
  _DD_Reports/_skills/<name>/                   final verified package (no grounding.json / source.txt / evals)

Subcommands:
  prepare  --root <vault> --slug <slug> --name <name> [--route A] [--title ...] [--force]
  verify   --root <vault> --name <name> [--slug <slug>] [--with-eval-init]
  finalize --root <vault> --name <name> --slug <slug> --status verified|auto_verified|human_approved|rejected
           [--reviewer-name ...] [--reviewer-model ...] [--reviewed-at ...] [--notes ...] [--rejected-reason ...] [--no-refresh]
  status   --root <vault> --name <name> [--json]
"""
import argparse
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import dd_dir, find_node, load_json, load_manifest  # noqa: E402
from verification_v2 import build_verification, attribution_from_spec  # noqa: E402

NODE = find_node() or "node"

GATE_SCRIPTS = ("lint-skill.mjs", "ground-check.mjs", "license-scan.mjs")


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(p, obj):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def write_text(p, text):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def run_cmd(cmd, cwd=None):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    return subprocess.run([str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env, cwd=str(cwd) if cwd else None)


def paths(root):
    dd = dd_dir(root)
    vendor = dd / "_tools" / "vendor" / "longform-to-skill"
    lock = dd / "_tools" / "vendor" / "longform-to-skill.lock.json"
    return dd, vendor, lock


def vendor_info(root):
    dd, vendor, lock_p = paths(root)
    lock = load_json(lock_p) or {}
    skill_md = vendor / "SKILL.md"
    ver = None
    if skill_md.exists():
        for line in skill_md.read_text(encoding="utf-8", errors="replace").splitlines()[:30]:
            if line.strip().startswith("version:"):
                ver = line.split(":", 1)[1].strip()
                break
    return {"vendor_dir": str(vendor), "lock": lock, "skill_md_version": ver,
            "version_ok": bool(ver and lock.get("version") and ver == lock.get("version")),
            "has_notice": (vendor / "NOTICE").exists(), "has_license": (vendor / "LICENSE").exists(),
            "scripts": {n: (vendor / "scripts" / n).exists() for n in
                        ("pipeline.mjs", "extract-text.mjs", "lint-skill.mjs", "ground-check.mjs",
                         "license-scan.mjs", "eval-skill.mjs", "retrospect.mjs")}}


def build_paths(root, name):
    dd = dd_dir(root)
    return {"build": dd / "_skills" / "_build" / name,
            "src": dd / "_skills" / "_build" / name / "skill" / name,
            "evidence": dd / "_skills" / "_evidence" / name,
            "package": dd / "_skills" / name}


def source_item(root, slug):
    man = load_manifest(root)
    for it in man.get("items", []):
        if it.get("slug") == slug:
            rel = str(it.get("path") or "")
            if rel.split("\\")[0].lower() == "x" or rel.split("/")[0].lower() == "x":
                sys.exit("refusing excluded path (X): %s" % rel)
            return it
    sys.exit("slug not found in manifest: %s" % slug)


def parse_gates(output):
    gates = []
    for line in output.splitlines():
        for name in ("lint-skill.mjs", "ground-check.mjs", "license-scan.mjs",
                     "eval-skill.mjs init", "retrospect.mjs record"):
            if line.strip().startswith(name):
                rest = line.strip()[len(name):].strip()
                parts = rest.split(None, 1)
                code = parts[0] if parts else "?"
                status = "PASS" if code == "0" else ("SKIP" if code == "-" else "FAIL")
                gates.append({"name": name, "code": code, "status": status,
                              "summary": (parts[1] if len(parts) > 1 else "")[:400]})
                break
    return gates


# --------------------------------------------------------------------------- prepare
def cmd_prepare(args):
    root = Path(args.root).resolve()
    dd, vendor, lock_p = paths(root)
    info = vendor_info(root)
    if not info["version_ok"]:
        sys.exit("vendor lock/version mismatch: skill=%s lock=%s" % (info["skill_md_version"], info["lock"].get("version")))
    if not find_node():
        sys.exit("node not found on PATH or common install paths; install Node.js 18+ or mark NOT_COLLECTED (optional for core DD)")
    item = source_item(root, args.slug)
    src_file = (root / str(item["path"]).replace("\\", "/")).resolve()
    if not src_file.exists():
        sys.exit("source file missing: %s" % src_file)
    p = build_paths(root, args.name)
    p["build"].mkdir(parents=True, exist_ok=True)
    p["evidence"].mkdir(parents=True, exist_ok=True)
    cmd = [NODE, vendor / "scripts" / "pipeline.mjs", "prepare", src_file,
           "--out-dir", p["build"], "--name", args.name]
    if args.route:
        cmd += ["--route", args.route]
    if args.title:
        cmd += ["--title", args.title]
    if args.force:
        cmd += ["--force"]
    r = run_cmd(cmd, cwd=root)
    out = (r.stdout or "") + (r.stderr or "")
    write_text(p["evidence"] / "prepare_output.txt", out)
    state_p = p["evidence"] / "pipeline_state.json"
    state = load_json(state_p) or {"schema": "dd_skill_pipeline_v1", "name": args.name, "slug": args.slug, "steps": {}}
    state.update({"schema": "dd_skill_pipeline_v1", "name": args.name, "slug": args.slug,
                  "source_sha256": item.get("sha256"),
                  "source_title": item.get("title"),
                  "vendor": {"version": info["lock"].get("version"), "commit": info["lock"].get("commit"),
                             "license": info["lock"].get("license")},
                  "updated_at": now()})
    state.setdefault("steps", {})["prepare"] = {"rc": r.returncode, "at": now(),
                                                 "build": str(p["build"]), "route": args.route or "auto"}
    write_json(state_p, state)
    summary = {"cmd": "prepare", "rc": r.returncode, "build": str(p["build"]), "evidence": str(p["evidence"]),
               "source_sha256": item.get("sha256")}
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    if r.returncode != 0:
        sys.stderr.write(out[-2000:])
    return 0 if r.returncode == 0 else 1


# --------------------------------------------------------------------------- verify
def cmd_verify(args):
    root = Path(args.root).resolve()
    dd, vendor, _ = paths(root)
    p = build_paths(root, args.name)
    ev = p["evidence"]
    state = load_json(ev / "pipeline_state.json") or {}
    slug = args.slug or state.get("slug")
    if not slug:
        sys.exit("slug unknown; pass --slug or run prepare first")
    item = source_item(root, slug)
    src_file = (root / str(item["path"]).replace("\\", "/")).resolve()
    need = {"manifest": ev / "manifest.json", "source": ev / "source.txt", "grounding": ev / "grounding.json"}
    if not (ev / "manifest.json").exists() and (p["build"] / "_extracted" / "manifest.json").exists():
        need["manifest"] = p["build"] / "_extracted" / "manifest.json"
    if not need["source"].exists() and (p["build"] / "_extracted" / "source.txt").exists():
        need["source"] = p["build"] / "_extracted" / "source.txt"
    for k, v in need.items():
        if not Path(v).exists():
            sys.exit("missing %s for verify: %s" % (k, v))
    cmd = [NODE, vendor / "scripts" / "pipeline.mjs", "verify", p["src"],
           "--manifest", need["manifest"], "--source", need["source"],
           "--grounding", need["grounding"], "--original", src_file]
    if not args.with_eval_init:
        cmd.append("--skip-eval")
    r = run_cmd(cmd, cwd=root)
    out = (r.stdout or "") + (r.stderr or "")
    write_text(ev / "verify_output.txt", out)
    gates = parse_gates(out)
    three = {g["name"]: g["status"] for g in gates if g["name"] in GATE_SCRIPTS}
    all_three = all(three.get(n) == "PASS" for n in GATE_SCRIPTS)
    all_pass = r.returncode == 0 and "ALL PASS" in out and all_three and not any(g["status"] == "FAIL" for g in gates)
    rec = {"schema": "dd_skill_verify_v1", "name": args.name, "slug": slug, "at": now(),
           "cmd": [str(c) for c in cmd], "rc": r.returncode, "gates": gates,
           "three_gates": three, "three_gates_pass": all_three, "all_pass": all_pass,
           "eval_init_skipped": not args.with_eval_init}
    write_json(ev / "verify.json", rec)
    state = load_json(ev / "pipeline_state.json") or {"schema": "dd_skill_pipeline_v1", "name": args.name, "slug": slug, "steps": {}}
    state["slug"] = slug
    state["name"] = args.name
    state.setdefault("source_sha256", item.get("sha256"))
    state.setdefault("source_title", item.get("title"))
    info = vendor_info(root)
    state.setdefault("vendor", {"version": info["lock"].get("version"), "commit": info["lock"].get("commit"),
                                "license": info["lock"].get("license")})
    state.setdefault("steps", {})["verify"] = {"rc": r.returncode, "at": now(), "all_pass": all_pass,
                                               "three_gates_pass": all_three}
    state["updated_at"] = now()
    write_json(ev / "pipeline_state.json", state)
    print(json.dumps({"cmd": "verify", "all_pass": all_pass, "three_gates_pass": all_three,
                      "gates": gates}, ensure_ascii=False, indent=1))
    if not all_pass:
        sys.stderr.write(out[-1500:])
    return 0 if all_pass else 1


# --------------------------------------------------------------------------- wrapper template
WRAPPER_TEMPLATE = '''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Thin convenience wrapper for the {name} skill (generated by skill_pipeline.py).

Usage:
  python wrapper.py info
  python wrapper.py search "<query>" [--top N]
  python wrapper.py stage <0-4>
"""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd = argv[0]
    if cmd == "info":
        rec = json.loads((HERE / "skill_record.json").read_text(encoding="utf-8"))
        print(json.dumps({{k: rec.get(k) for k in ("name", "status", "source", "gates", "ab", "human_confirmation")}},
                         ensure_ascii=False, indent=2))
        return 0
    if cmd == "search":
        if len(argv) < 2:
            sys.stderr.write("search requires a query\\n")
            return 2
        args = [NODE, str(HERE / "scripts" / "search.mjs"), argv[1],
                "--source", str(HERE / "references" / "knowledge.md"),
                "--index", str(HERE / "references" / "index.json")] + argv[2:]
        return subprocess.call(args)
    if cmd == "stage":
        if len(argv) < 2 or not argv[1].isdigit() or not (0 <= int(argv[1]) <= 4):
            sys.stderr.write("stage requires a number 0-4\\n")
            return 2
        p = HERE / "references" / ("stage-%s.md" % argv[1])
        print(p.read_text(encoding="utf-8"))
        return 0
    sys.stderr.write("unknown subcommand: %s\\n" % cmd)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
'''


def run_gates_on_package(root, name, package, ev):
    dd, vendor, _ = paths(root)
    state = load_json(ev / "pipeline_state.json") or {}
    slug = state.get("slug")
    item = source_item(root, slug) if slug else None
    src_file = (root / str(item["path"]).replace("\\", "/")).resolve() if item else None
    manifest = ev / "manifest.json" if (ev / "manifest.json").exists() else ev.parent.parent / "_build" / name / "_extracted" / "manifest.json"
    source = ev / "source.txt" if (ev / "source.txt").exists() else ev.parent.parent / "_build" / name / "_extracted" / "source.txt"
    grounding = ev / "grounding.json"
    out = {}

    def cap(key, cmd):
        r = run_cmd(cmd, cwd=root)
        txt = (r.stdout or "") + (r.stderr or "")
        (ev / ("final_%s_output.txt" % key)).write_text(txt, encoding="utf-8")
        return {"rc": r.returncode, "pass": r.returncode == 0, "tail": txt.strip().splitlines()[-1][:300] if txt.strip() else ""}

    out["lint"] = cap("lint", [NODE, vendor / "scripts" / "lint-skill.mjs", package])
    if manifest.exists() and source.exists() and grounding.exists():
        out["ground_check"] = cap("ground_check", [NODE, vendor / "scripts" / "ground-check.mjs",
                                                   "--source", source, "--grounding", grounding, "--manifest", manifest])
    else:
        out["ground_check"] = {"rc": 2, "pass": False, "tail": "missing manifest/source/grounding in evidence"}
    if src_file is not None:
        out["license_scan"] = cap("license_scan", [NODE, vendor / "scripts" / "license-scan.mjs",
                                                   "--original", src_file, "--target", package])
    else:
        out["license_scan"] = {"rc": 2, "pass": False, "tail": "missing source file"}
    return out


def refresh_after_finalize(root, name):
    """Refresh graph/audit/handoff after a successful finalize when the vault has graph artifacts."""
    dd = dd_dir(root)
    graph_ready = (dd / "_graph" / "ontology.md").exists() and (dd / "_reuse" / "_specs").is_dir()
    if not graph_ready:
        return {"status": "skipped", "reason": "graph/reuse artifacts not present"}
    steps = [
        ("graph_build", [sys.executable, str(Path(__file__).with_name("graph_build.py")), "--root", root, "--json"]),
        ("graph_eval", [sys.executable, str(Path(__file__).with_name("graph_eval.py")), "--root", root, "--json"]),
        ("handoff", [sys.executable, str(Path(__file__).with_name("handoff_gen.py")), "--root", root, "--write"]),
        ("workflow_audit", [sys.executable, str(Path(__file__).with_name("workflow_audit.py")), "--root", root]),
    ]
    out = {"status": "ok", "steps": {}}
    for key, cmd in steps:
        r = run_cmd(cmd, cwd=root)
        out["steps"][key] = {"rc": r.returncode}
        if r.returncode != 0:
            out["status"] = "failed"
            out["steps"][key]["tail"] = ((r.stdout or "") + (r.stderr or ""))[-300:]
    return out


# --------------------------------------------------------------------------- finalize
def cmd_finalize(args):
    root = Path(args.root).resolve()
    dd, vendor, lock_p = paths(root)
    p = build_paths(root, args.name)
    ev = p["evidence"]
    src, pkg = p["src"], p["package"]
    state = load_json(ev / "pipeline_state.json") or {}
    v = load_json(ev / "verify.json") or {}
    human_approved = args.status == "human_approved"
    if human_approved and (not getattr(args, "reviewer_name", None) or not getattr(args, "reviewed_at", None)):
        sys.exit("cannot mark human_approved: --reviewer-name and --reviewed-at are required (real human reviewer only)")
    if args.status in ("verified", "auto_verified", "human_approved"):
        if not v.get("all_pass"):
            sys.exit("cannot mark verified: verify.json all_pass is not true")
        bench_p = ev / "evals" / "benchmark.json"
        if not bench_p.exists():
            bench_p = src / "evals" / "benchmark.json"
        if not bench_p.exists():
            sys.exit("cannot mark verified: missing evals/benchmark.json (run A/B first)")
        bench = load_json(bench_p) or {}
        if bench.get("redundancy_warning") is not False:
            sys.exit("cannot mark verified: A/B redundancy_warning is not false (relative_gain=%s)"
                     % ((bench.get("blind") or {}).get("relative_gain")))
        if not (bench.get("blind") or {}).get("relative_gain"):
            sys.exit("cannot mark verified: A/B blind comparison missing")
    # assemble clean package (no evals / grounding / original source)
    if pkg.exists():
        shutil.rmtree(pkg)
    pkg.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src / "SKILL.md", pkg / "SKILL.md")
    for sub in ("references", "scripts"):
        sd = src / sub
        if sd.exists():
            shutil.copytree(sd, pkg / sub, ignore=shutil.ignore_patterns("source.txt", "__pycache__", "*.pyc"))
    # evidence copies
    ev.mkdir(parents=True, exist_ok=True)
    if (src / "evals").exists() and not (ev / "evals").exists():
        shutil.copytree(src / "evals", ev / "evals")
    # attribution + lock + wrapper
    shutil.copy2(vendor / "NOTICE", pkg / "NOTICE")
    shutil.copy2(lock_p, pkg / "vendor.lock.json")
    write_text(pkg / "wrapper.py", WRAPPER_TEMPLATE.format(name=args.name))
    # gates on the clean package
    gate_res = run_gates_on_package(root, args.name, pkg, ev)
    if args.status in ("verified", "auto_verified", "human_approved") and not all(g.get("pass") for g in gate_res.values()):
        sys.exit("final package gates failed: %s" % json.dumps({k: g.get("tail") for k, g in gate_res.items()},
                                                               ensure_ascii=False))
    # reuse spec candidate status
    spec_out = None
    spec = None
    if args.slug:
        spec_p = dd / "_reuse" / "_specs" / (args.slug + ".json")
        spec = load_json(spec_p)
        if isinstance(spec, dict):
            changed = False
            for sc in spec.get("skill_candidates") or []:
                if sc.get("suggested_name") == args.name:
                    sc["status"] = "rejected" if args.status == "rejected" else "verified"
                    if args.status != "rejected":
                        sc["artifact_path"] = "_skills/%s" % args.name
                    changed = True
            if changed:
                write_json(spec_p, spec)
                rb = run_cmd([sys.executable, str(Path(__file__).with_name("reuse_build.py")),
                              "--root", root, "--slug", args.slug, "--json"], cwd=root)
                ri = run_cmd([sys.executable, str(Path(__file__).with_name("reuse_index.py")),
                              "--root", root, "--json"], cwd=root)
                spec_out = {"spec": str(spec_p), "reuse_build_rc": rb.returncode, "reuse_index_rc": ri.returncode}
    bench_p = ev / "evals" / "benchmark.json"
    bench = load_json(bench_p) or {}
    files = []
    for f in sorted(pkg.rglob("*")):
        if f.is_file():
            files.append({"path": f.relative_to(pkg).as_posix(), "bytes": f.stat().st_size, "sha256": sha256_file(f)})
    record = {
        "schema": "dd_skill_record_v1",
        "name": args.name,
        "title": state.get("source_title"),
        "status": "rejected" if args.status == "rejected" else "verified",
        "created_at": now(),
        "source": {"slug": args.slug or state.get("slug"), "sha256": state.get("source_sha256"),
                   "title": state.get("source_title")},
        "route": {"vendor_route": "A", "method": "操作方法论", "decided_by": "pipeline-prepare+operator"},
        "vendor": {"name": "longform-to-skill", "version": (state.get("vendor") or {}).get("version"),
                   "commit": (state.get("vendor") or {}).get("commit"),
                   "license": (state.get("vendor") or {}).get("license"),
                   "notice": "NOTICE", "lock": "vendor.lock.json"},
        "grounding_location": "_DD_Reports/_skills/_evidence/%s/grounding.json" % args.name,
        "source_location": "_DD_Reports/_skills/_evidence/%s/source.txt" % args.name,
        "evidence_dir": "_DD_Reports/_skills/_evidence/%s" % args.name,
        "gates": {"pipeline_verify": v.get("all_pass"), "gates": v.get("gates"),
                  "final_package": gate_res},
        "ab": {"relative_gain": (bench.get("blind") or {}).get("relative_gain"),
               "redundancy_warning": bench.get("redundancy_warning"),
               "win_rate": (bench.get("blind") or {}).get("win_rate"),
               "assertion": bench.get("assertion"),
               "pass_rate_delta": bench.get("pass_rate_delta"),
               "trigger": bench.get("trigger"),
               "benchmark": "_DD_Reports/_skills/_evidence/%s/evals/benchmark.json" % args.name},
        "human_confirmation": {"reviewer_model": args.reviewer_model, "reviewed_at": args.reviewed_at,
                               "human_in_loop_required": True, "human_post_hoc_status": "pending"},
        "notes": args.notes or "",
        "rejected_reason": args.rejected_reason or None,
        "files": files,
        "wrapper": "wrapper.py",
    }
    write_json(pkg / "skill_record.json", record)
    write_json(ev / "skill_record.json", record)
    v2_status = "rejected" if args.status == "rejected" else (
        "human_approved" if args.status == "human_approved" else "auto_verified")
    v2 = build_verification(
        root, args.name, v2_status, record, spec=spec,
        reviewer=getattr(args, "reviewer_name", None) if human_approved else None,
        reviewed_at=args.reviewed_at if human_approved else None,
        notes=args.notes or "")
    write_json(ev / "verification_v2.json", v2)
    if any((v2.get("attribution") or {}).values()):
        write_json(ev / "attribution.json", v2["attribution"])
    refresh = {"status": "skipped", "reason": "--no-refresh or rejected"}
    if args.status != "rejected" and not getattr(args, "no_refresh", False):
        refresh = refresh_after_finalize(root, args.name)
    fin = {"schema": "dd_skill_finalize_v1", "name": args.name, "slug": args.slug or state.get("slug"),
           "status": v2_status, "legacy_status": record["status"], "at": now(), "package": str(pkg),
           "files": len(files), "final_gates": gate_res, "reuse_spec": spec_out,
           "ab_relative_gain": record["ab"]["relative_gain"],
           "redundancy_warning": record["ab"]["redundancy_warning"],
           "verification_v2": str(ev / "verification_v2.json"), "refresh": refresh}
    write_json(ev / "finalize.json", fin)
    print(json.dumps(fin, ensure_ascii=False, indent=1))
    return 0 if refresh.get("status") in ("ok", "skipped") else 1


def cmd_status(args):
    root = Path(args.root).resolve()
    p = build_paths(root, args.name)
    ev = p["evidence"]
    out = {"name": args.name,
           "state": load_json(ev / "pipeline_state.json"),
           "verify": {k: (load_json(ev / "verify.json") or {}).get(k) for k in ("all_pass", "three_gates", "at")},
           "benchmark": None, "record": None}
    bp = ev / "evals" / "benchmark.json"
    if not bp.exists():
        bp = p["src"] / "evals" / "benchmark.json"
    if bp.exists():
        b = load_json(bp) or {}
        out["benchmark"] = {"relative_gain": (b.get("blind") or {}).get("relative_gain"),
                            "redundancy_warning": b.get("redundancy_warning"),
                            "assertion": b.get("assertion"), "pass_rate_delta": b.get("pass_rate_delta")}
    rp = p["package"] / "skill_record.json"
    if rp.exists():
        r = load_json(rp) or {}
        out["record"] = {"status": r.get("status"), "files": len(r.get("files") or [])}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="wechat-clipping-dd skill pipeline (longform-to-skill v1.4.7 wrapper)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("prepare")
    p1.add_argument("--root", required=True)
    p1.add_argument("--slug", required=True)
    p1.add_argument("--name", required=True)
    p1.add_argument("--route", default=None)
    p1.add_argument("--title", default=None)
    p1.add_argument("--force", action="store_true")
    p1.set_defaults(func=cmd_prepare)
    p2 = sub.add_parser("verify")
    p2.add_argument("--root", required=True)
    p2.add_argument("--name", required=True)
    p2.add_argument("--slug", default=None)
    p2.add_argument("--with-eval-init", action="store_true")
    p2.set_defaults(func=cmd_verify)
    p3 = sub.add_parser("finalize")
    p3.add_argument("--root", required=True)
    p3.add_argument("--name", required=True)
    p3.add_argument("--slug", default=None)
    p3.add_argument("--status", choices=["verified", "auto_verified", "human_approved", "rejected"], default="verified")
    p3.add_argument("--reviewer-name", default=None)
    p3.add_argument("--reviewer-model", default=None)
    p3.add_argument("--reviewed-at", default=None)
    p3.add_argument("--notes", default=None)
    p3.add_argument("--rejected-reason", default=None)
    p3.add_argument("--no-refresh", action="store_true")
    p3.set_defaults(func=cmd_finalize)
    p4 = sub.add_parser("status")
    p4.add_argument("--root", required=True)
    p4.add_argument("--name", required=True)
    p4.add_argument("--json", action="store_true")
    p4.set_defaults(func=cmd_status)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
