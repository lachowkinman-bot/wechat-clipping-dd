#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verification_v2.py - v0.4 skill verification ledger.

Separates:
  candidate -> auto_verified (or auto_verified_legacy for migrated v0.3 records)
  -> human_approved (only with a real reviewer name + timestamp)

Legacy `_skills/<name>/skill_record.json` is never rewritten by migration.
The v2 ledger lives in `_skills/_evidence/<name>/verification_v2.json`.
"""
import argparse
import datetime
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from common import dd_dir, dump_json, load_json, resolve_root  # noqa: E402

SCHEMA = "dd_verification_v2_v1"
STATUSES = ("candidate", "auto_verified", "auto_verified_legacy", "human_approved", "rejected")


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def attribution_from_spec(spec):
    """Return Account/Author/Article attribution from reuse_spec.graph.entities."""
    out = {"account": "", "author": "", "article": ""}
    if not isinstance(spec, dict):
        return out
    for e in ((spec.get("graph") or {}).get("entities") or []):
        if not isinstance(e, dict):
            continue
        typ = str(e.get("type") or "")
        name = str(e.get("name") or "").strip()
        if typ == "Account" and name and not out["account"]:
            out["account"] = name
        elif typ == "Author" and name and not out["author"]:
            out["author"] = name
        elif typ == "Article" and name and not out["article"]:
            out["article"] = name
    return out


def find_spec(root, name, slug=None):
    dd = dd_dir(root)
    specs = dd / "_reuse" / "_specs"
    if not specs.is_dir():
        return None
    if slug:
        p = specs / (slug + ".json")
        if p.exists():
            return load_json(p)
    for p in sorted(specs.glob("*.json")):
        spec = load_json(p) or {}
        for c in spec.get("skill_candidates") or []:
            if c.get("suggested_name") == name:
                return spec
    return None


def auto_gates_from_record(record):
    g = record.get("gates") or {}
    fp = g.get("final_package") or {}
    return {
        "pipeline_verify": bool(g.get("pipeline_verify")),
        "final_package_pass": bool(fp) and all(
            (fp.get(k) or {}).get("pass") is True for k in ("lint", "ground_check", "license_scan")),
        "ab_relative_gain": (record.get("ab") or {}).get("relative_gain"),
        "redundancy_warning": (record.get("ab") or {}).get("redundancy_warning"),
    }


def build_verification(root, name, status, record, spec=None, reviewer=None, reviewed_at=None, notes=None,
                       legacy=False):
    if status not in STATUSES:
        raise ValueError("invalid verification status: %s" % status)
    if spec is None:
        slug = ((record or {}).get("source") or {}).get("slug")
        spec = find_spec(root, name, slug)
    attr = attribution_from_spec(spec)
    human = {"status": "pending", "reviewer": None, "reviewed_at": None}
    if status == "human_approved":
        if not reviewer or not reviewed_at:
            raise ValueError("human_approved requires reviewer and reviewed_at")
        human = {"status": "approved", "reviewer": reviewer, "reviewed_at": reviewed_at}
    return {
        "schema": SCHEMA,
        "name": name,
        "status": status,
        "legacy_record_status": (record or {}).get("status") if legacy else None,
        "source_slug": (spec or {}).get("slug") or ((record or {}).get("source") or {}).get("slug"),
        "auto_gates": auto_gates_from_record(record or {}),
        "human_approval": human,
        "attribution": attr,
        "notes": notes or "",
        "updated_at": now(),
    }


def cmd_migrate(args):
    root = Path(args.root).resolve()
    dd = dd_dir(root)
    migrated = skipped = 0
    names = []
    for rp in sorted((dd / "_skills").glob("*/skill_record.json")) if (dd / "_skills").is_dir() else []:
        record = load_json(rp) or {}
        name = record.get("name") or rp.parent.name
        ev = dd / "_skills" / "_evidence" / name
        ev.mkdir(parents=True, exist_ok=True)
        v2p = ev / "verification_v2.json"
        if v2p.exists():
            skipped += 1
            continue
        if record.get("status") == "rejected":
            status = "rejected"
        elif record.get("status") == "verified":
            status = "auto_verified_legacy"
        else:
            continue
        v2 = build_verification(root, name, status, record, legacy=True)
        dump_json(v2p, v2)
        if any(v2.get("attribution", {}).values()):
            dump_json(ev / "attribution.json", v2["attribution"])
        migrated += 1
        names.append(name)
    out = {"schema": "dd_verification_v2_migrate_v1", "root": str(root),
           "migrated": migrated, "skipped": skipped, "names": names}
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print("verification_v2 migrate: migrated=%d skipped=%d" % (migrated, skipped))
    return 0


def cmd_report(args):
    root = Path(args.root).resolve()
    evroot = dd_dir(root) / "_skills" / "_evidence"
    counts = {}
    items = []
    for vp in sorted(evroot.glob("*/verification_v2.json")) if evroot.is_dir() else []:
        v = load_json(vp) or {}
        st = v.get("status") or "unknown"
        counts[st] = counts.get(st, 0) + 1
        items.append({"name": v.get("name") or vp.parent.name, "status": st,
                      "human_approval": (v.get("human_approval") or {}).get("status")})
    out = {"schema": "dd_verification_v2_report_v1", "root": str(root),
           "total": len(items), "counts": counts, "items": items}
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print("verification_v2 report: total=%d counts=%s" % (len(items), counts))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="verification_v2 skill ledger")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("migrate")
    p1.add_argument("--root", required=True)
    p1.add_argument("--json", action="store_true")
    p1.set_defaults(func=cmd_migrate)
    p2 = sub.add_parser("report")
    p2.add_argument("--root", required=True)
    p2.add_argument("--json", action="store_true")
    p2.set_defaults(func=cmd_report)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
