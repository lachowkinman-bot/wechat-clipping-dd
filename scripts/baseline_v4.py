#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Baseline snapshot (read-only) for the v4 DD pipeline.

Writes _DD_Reports/_meta/baseline_v4_snapshot.json with two independent layers:

  frozen        v4 data baseline: manifest/state/inventory/reports/data ledgers/
                attempt logs/boundary. This layer must stay stable; --check fails
                on any drift here.
  tooling       point-in-time inventory: tools/spec generators/cost proxy/skill
                package/vendor pin/eval baseline. It is expected to change when
                scripts evolve, so --check reports it as TOOLING INFO without
                failing (use --strict-tooling to fail on it too).

Baseline generations: a snapshot carries `generation`, `parent_sha256`,
`rebase_reason`, `rebased_at`. `--write` creates generation 1 or refreshes the
current generation. `--rebase --reason <text>` (only after a legitimate v4
batch completed) archives the old snapshot to _meta/archive/ and writes the
next generation; --check always compares against the current generation.

Usage:
  python baseline_v4.py --root <vault> --write
  python baseline_v4.py --root <vault> --check
  python baseline_v4.py --root <vault> --check --strict-tooling
  python baseline_v4.py --root <vault> --write --rebase --reason "batch 45 done (v4)"

The snapshot never reads or references the excluded X directory: allowed
directories come from the manifest and any X path raises immediately.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import statistics
import subprocess
import sys
from collections import Counter
from pathlib import Path

SNAPSHOT_NAME = "baseline_v4_snapshot.json"
SCHEMA = "dd_baseline_v4_snapshot_v3"
DEFAULT_SKILL_DIR = r"C:\Users\Kinman\.agents\skills\wechat-clipping-dd"
SPEC_GEN_RE = re.compile(r"^make_b\d+_specs\.py$")
PER_ARTICLE_RE = re.compile(r"^b\d+_i\d+\.py$")


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def _merkle(files, base):
    lines = []
    for p in sorted(files, key=lambda x: Path(x).name):
        lines.append("%s\t%s" % (Path(p).name, sha256_file(p)))
    return hashlib.sha256(("\n".join(lines) + "\n").encode("utf-8")).hexdigest() if lines else None


def _file_stats(files, base):
    sizes = [Path(p).stat().st_size for p in files]
    return {
        "count": len(files),
        "total_bytes": sum(sizes),
        "mean_bytes": round(sum(sizes) / len(sizes)) if sizes else 0,
        "min_bytes": min(sizes) if sizes else 0,
        "max_bytes": max(sizes) if sizes else 0,
        "sha256_merkle": _merkle(files, base),
    }


def _git_head(skill_dir):
    try:
        r = subprocess.run(["git", "-C", str(skill_dir), "rev-parse", "HEAD"],
                           capture_output=True, text=True, timeout=15)
        return r.stdout.strip() if r.returncode == 0 else None
    except Exception:  # noqa: BLE001
        return None


def _is_x_path(p):
    return any(part.lower() == "x" for part in Path(str(p)).parts)


def build_snapshot(root, skill_dir=None, created_at=None):
    root = Path(root)
    dd = root / "_DD_Reports"
    man_p = dd / "_manifest.json"
    st_p = dd / "_state.json"
    if not man_p.exists():
        raise SystemExit("manifest missing: %s" % man_p)
    if not st_p.exists():
        raise SystemExit("state missing: %s" % st_p)
    man = _load(man_p)
    state = _load(st_p)
    items = man.get("items", [])

    # boundary guard: never include the excluded X directory
    x_paths = [it.get("path") for it in items if _is_x_path(it.get("path", ""))]
    if x_paths:
        raise SystemExit("X boundary violated: manifest contains X paths: %s" % x_paths[:3])

    by_status = dict(sorted(Counter(it.get("status") for it in items).items()))
    unique = [it for it in items if it.get("status") != "skipped" and it.get("count_as_unique") is not False]
    unique_done = [it for it in unique if it.get("status") == "done"]
    unique_by_dir = dict(sorted(Counter(it.get("dir") or "root" for it in unique).items()))
    unique_done_by_dir = dict(sorted(Counter(it.get("dir") or "root" for it in unique_done).items()))
    items_fp = hashlib.sha256("\n".join(
        "%s|%s|%s|%s" % (it.get("slug"), it.get("path"), it.get("sha256"), it.get("status"))
        for it in sorted(items, key=lambda x: x.get("slug") or "")).encode("utf-8")).hexdigest()

    reports = sorted(dd.glob("*.dd.md"))
    cov = 0
    for p in reports:
        t = p.read_text(encoding="utf-8", errors="replace").lstrip()
        if t.startswith("# COVERAGE_WARNING"):
            cov += 1
    rstats = _file_stats(reports, dd)
    rstats["coverage_warning_count"] = cov

    data_dir = dd / "_data"
    data_files = sorted(p for p in data_dir.glob("*.json")
                        if not p.name.startswith("_") and not p.name.endswith(".reuse.json")) if data_dir.exists() else []
    attempts_dir = dd / "_attempts"
    log_files = sorted(attempts_dir.glob("*.log")) if attempts_dir.exists() else []

    tools_dir = dd / "_tools"
    tool_py = sorted(tools_dir.glob("*.py")) if tools_dir.exists() else []
    sg = [p for p in tool_py if SPEC_GEN_RE.match(p.name)]
    sg_sizes = [p.stat().st_size for p in sg]
    sg_max = max(sg, key=lambda p: p.stat().st_size) if sg else None

    work = dd / "_work"
    spec_jsons = sorted(work.glob("spec_b*_*.json")) if work.exists() else []
    spec_sizes = [p.stat().st_size for p in spec_jsons]
    helper_py = sorted(p for p in work.glob("*.py") if PER_ARTICLE_RE.match(p.name)) if work.exists() else []
    helper_sizes = [p.stat().st_size for p in helper_py]
    done_items = [it for it in items if it.get("status") == "done"]
    body_chars = [int(it.get("body_chars") or 0) for it in done_items]

    # skill package (versioned source of truth; hashes only, read-only)
    skill = {"present": False}
    if skill_dir:
        sd = Path(skill_dir)
        if sd.is_dir():
            scripts = sorted((sd / "scripts").glob("*.py"))
            schemas = sorted((sd / "schemas").glob("*.json")) if (sd / "schemas").exists() else []
            evals = sorted(p for p in (sd / "evals").glob("*") if p.is_file()) if (sd / "evals").exists() else []
            skill = {
                "present": True,
                "path": str(sd),
                "name": sd.name,
                "version": (sd / "VERSION").read_text(encoding="utf-8").strip() if (sd / "VERSION").exists() else None,
                "git_head": _git_head(sd),
                "scripts_sha256": {p.name: sha256_file(p) for p in scripts},
                "schemas_sha256": {p.name: sha256_file(p) for p in schemas},
                "evals_sha256": {p.name: sha256_file(p) for p in evals},
            }

    lock_p = tools_dir / "vendor" / "longform-to-skill.lock.json"
    vendor = {"present": False}
    if lock_p.exists():
        vendor = {"present": True, "lock_sha256": sha256_file(lock_p), "lock": _load(lock_p)}

    eb_p = dd / "_evals" / "baseline.json"
    evalb = {"present": False}
    if eb_p.exists():
        b = _load(eb_p)
        keys = ["articles_done", "articles_unique", "articles_with_hard_failures", "hard_checks",
                "hard_passed", "hard_failed", "warn_checks", "warn_failed", "gate_pass_rate",
                "eval_pass_rate", "metrics_recompute_failures", "unbound_blocked", "missing_sections",
                "x_reference_failures", "source_changed", "mean_provenance", "median_provenance",
                "mean_primary_source", "axes"]
        evalb = {"present": True, "sha256": sha256_file(eb_p), "generated_at": b.get("generated_at"),
                 "metrics": {k: b.get(k) for k in keys}}

    now = created_at or datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    frozen = {
        "manifest": {
            "sha256": sha256_file(man_p),
            "generated_at": man.get("generated_at"),
            "dd_version": man.get("dd_version"),
            "root": man.get("root"),
            "allowed_dirs": man.get("allowed_dirs"),
            "excluded_dirs": man.get("excluded_dirs"),
            "batch_size": man.get("batch_size"),
            "counts": man.get("counts"),
            "remaining": man.get("remaining"),
            "items_total": len(items),
            "items_fingerprint": items_fp,
        },
        "state": {
            "sha256": sha256_file(st_p),
            "updated_at": state.get("updated_at"),
            "dd_version": state.get("dd_version"),
            "counts": state.get("counts"),
            "remaining": state.get("remaining"),
            "batches_completed": state.get("batches_completed"),
            "last_batch": state.get("last_batch"),
            "next_batch": state.get("next_batch"),
            "blocked_slugs": state.get("blocked_slugs"),
        },
        "inventory": {
            "items_total": len(items),
            "by_status": by_status,
            "unique_source_articles": len(unique),
            "unique_done": len(unique_done),
            "done_duplicate_reports": by_status.get("done", 0) - len(unique_done),
            "unique_by_dir": unique_by_dir,
            "unique_done_by_dir": unique_done_by_dir,
        },
        "reports": rstats,
        "data_ledgers": _file_stats(data_files, dd),
        "attempt_logs": _file_stats(log_files, dd),
        "boundary": {
            "allowed_dirs": man.get("allowed_dirs"),
            "excluded_dirs": man.get("excluded_dirs"),
            "x_refs": len(x_paths),
        },
    }
    tooling = {
        "note": "point-in-time inventory; expected to change as scripts evolve; not part of the frozen data baseline",
        "tools": {
            "python_files_count": len(tool_py),
            "sha256": {p.name: sha256_file(p) for p in tool_py},
        },
        "spec_generators": {
            "pattern": "make_b*_specs.py",
            "count": len(sg),
            "total_bytes": sum(sg_sizes),
            "mean_bytes": round(sum(sg_sizes) / len(sg_sizes)) if sg_sizes else 0,
            "max_name": sg_max.name if sg_max else None,
            "max_bytes": sg_max.stat().st_size if sg_max else 0,
        },
        "cost_proxy": {
            "spec_json_files": {
                "count": len(spec_jsons),
                "total_bytes": sum(spec_sizes),
                "mean_bytes": round(sum(spec_sizes) / len(spec_sizes)) if spec_sizes else 0,
                "median_bytes": round(statistics.median(spec_sizes)) if spec_sizes else 0,
                "min_bytes": min(spec_sizes) if spec_sizes else 0,
                "max_bytes": max(spec_sizes) if spec_sizes else 0,
            },
            "per_article_script_files": {
                "glob": "b*_i*.py",
                "count": len(helper_py),
                "total_bytes": sum(helper_sizes),
                "mean_bytes": round(sum(helper_sizes) / len(helper_sizes)) if helper_sizes else 0,
            },
            "done_body_chars": {
                "n": len(body_chars),
                "sum": sum(body_chars),
                "mean": round(statistics.mean(body_chars)) if body_chars else 0,
                "median": round(statistics.median(body_chars)) if body_chars else 0,
            },
        },
        "skill": skill,
        "longform_to_skill": vendor,
        "eval_baseline": evalb,
    }
    return {
        "schema": SCHEMA,
        "created_at": now,
        "root": str(root),
        "dd_version": man.get("dd_version"),
        "frozen": frozen,
        "tooling": tooling,
    }


def diff_obj(a, b, path="$"):
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b)):
            if k not in a:
                out.append("%s.%s: not in snapshot (recomputed=%r)" % (path, k, str(b[k])[:80]))
            elif k not in b:
                out.append("%s.%s: not recomputed (snapshot=%r)" % (path, k, str(a[k])[:80]))
            else:
                out.extend(diff_obj(a[k], b[k], "%s.%s" % (path, k)))
        return out
    if isinstance(a, list) and isinstance(b, list):
        if a == b:
            return []
        if len(a) != len(b):
            return ["%s: list length snapshot=%d recomputed=%d" % (path, len(a), len(b))]
        out = []
        for i, (x, y) in enumerate(zip(a, b)):
            out.extend(diff_obj(x, y, "%s[%d]" % (path, i)))
        return out
    if a != b or type(a) is not type(b):
        return ["%s: snapshot=%r recomputed=%r" % (path, a, b)]
    return []


def main(argv=None):
    ap = argparse.ArgumentParser(description="v4 baseline snapshot (read-only)")
    ap.add_argument("--root", default=os.environ.get("DD_ROOT") or os.getcwd())
    ap.add_argument("--skill-dir", default=os.environ.get("WCDD_SKILL_DIR") or DEFAULT_SKILL_DIR)
    ap.add_argument("--write", action="store_true", help="write _meta/baseline_v4_snapshot.json")
    ap.add_argument("--check", action="store_true", help="recompute and compare with the stored snapshot")
    ap.add_argument("--rebase", action="store_true",
                    help="start a new baseline generation (requires --write, --reason and an existing snapshot)")
    ap.add_argument("--reason", default="", help="reason recorded on a baseline generation rebase")
    ap.add_argument("--strict-tooling", action="store_true", help="also fail on tooling inventory drift")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if not args.write and not args.check:
        ap.error("choose --write or --check")
    if args.rebase and not args.write:
        ap.error("--rebase requires --write")
    root = Path(args.root)
    dd = root / "_DD_Reports"
    snap_p = dd / "_meta" / SNAPSHOT_NAME
    archive_dir = dd / "_meta" / "archive"
    skill_dir = args.skill_dir or None

    if args.write:
        existing = _load(snap_p) if snap_p.exists() else None
        gen = int(existing.get("generation", 1)) if existing else 1
        parent = existing.get("parent_sha256") if existing else None
        reason = existing.get("rebase_reason") if existing else None
        rebased_at = existing.get("rebased_at") if existing else None
        archived_path = None
        if args.rebase:
            if not existing:
                raise SystemExit("--rebase requires an existing snapshot: %s" % snap_p)
            if not (args.reason or "").strip():
                raise SystemExit("--rebase requires --reason <text>")
            old_sha = sha256_file(snap_p)
            old_gen = int(existing.get("generation", 1))
            archive_dir.mkdir(parents=True, exist_ok=True)
            arch = archive_dir / ("baseline_v4_snapshot_g%d_%s.json" % (old_gen, old_sha[:12]))
            if not arch.exists():
                arch.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + "\n",
                                encoding="utf-8", newline="\n")
            archived_path = str(arch)
            gen = old_gen + 1
            parent = old_sha
            reason = args.reason.strip()
            rebased_at = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        snap = build_snapshot(root, skill_dir=skill_dir)
        snap["generation"] = gen
        snap["parent_sha256"] = parent
        snap["rebase_reason"] = reason
        snap["rebased_at"] = rebased_at
        snap_p.parent.mkdir(parents=True, exist_ok=True)
        snap_p.write_text(json.dumps(snap, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        out = {"written": str(snap_p), "sha256": sha256_file(snap_p),
               "generation": gen, "parent_sha256": parent,
               "archived_previous": archived_path,
               "counts": snap["frozen"]["inventory"]["by_status"],
               "unique_source_articles": snap["frozen"]["inventory"]["unique_source_articles"]}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    # --check
    if not snap_p.exists():
        print("SNAPSHOT MISSING: %s" % snap_p)
        return 1
    stored = _load(snap_p)
    recomputed = build_snapshot(root, skill_dir=skill_dir, created_at=stored.get("created_at"))
    frozen_diffs = diff_obj(stored.get("frozen"), recomputed.get("frozen"), "$.frozen")
    tooling_diffs = diff_obj(stored.get("tooling"), recomputed.get("tooling"), "$.tooling")
    fail = bool(frozen_diffs) or (args.strict_tooling and bool(tooling_diffs))
    if args.json:
        print(json.dumps({"ok": not fail, "generation": stored.get("generation", 1),
                          "frozen_diffs": frozen_diffs[:40], "frozen_total": len(frozen_diffs),
                          "tooling_diffs": tooling_diffs[:40], "tooling_total": len(tooling_diffs)},
                         ensure_ascii=False, indent=1))
    else:
        if frozen_diffs:
            print("BASELINE DRIFT (%d)" % len(frozen_diffs))
            for d in frozen_diffs[:40]:
                print(" - " + d)
        else:
            print("BASELINE OK (%s, generation=%s)" % (snap_p.name, stored.get("generation", 1)))
        if tooling_diffs:
            print("TOOLING INFO (%d) - expected when scripts evolve; not a baseline failure" % len(tooling_diffs))
            for d in tooling_diffs[:10]:
                print(" ~ " + d)
    return 0 if not fail else 1


if __name__ == "__main__":
    sys.exit(main())
