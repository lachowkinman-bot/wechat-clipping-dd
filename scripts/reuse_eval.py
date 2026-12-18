#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""reuse_eval.py - hard checks for the v5 reuse asset layer.

Checks:
  - prescreen covers 100% unique source articles (status != skipped and count_as_unique is not False)
  - 100% unique articles have _reuse/<slug>.md + _data/<slug>.reuse.json
  - full cards validate against schemas/reuse_spec.schema.json; assets>=1; rights rules
    (direct_commercial_ok/attribution_required require spdx + license_evidence_url)
  - stubs have schema reuse_stub_v1 with required fields
  - every unique done article with prescreen grade high/medium has a FULL card (calibrated threshold)
  - batch 46 live-pilot slugs (if _meta/batch_plans/b46.json exists) have FULL cards
  - no X directory references in any reuse card/json
  - _REUSE_INDEX.md exists and _data/_reuse_index.json == recomputed index (rows+counts)

Usage: python reuse_eval.py --root <vault> [--json]
Exit 0 only if all checks pass.
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import dd_dir, load_json, load_manifest, resolve_root  # noqa: E402
from schema_check import Validator, load_schema  # noqa: E402
from reuse_index import compute_index, unique_items  # noqa: E402

X_REF_RE = re.compile(r"Clippings[\\/]X(?:[\\/]|$)|(?:^|[\\/])X[\\/]")


def main(argv=None):
    ap = argparse.ArgumentParser(description="reuse layer hard checks")
    ap.add_argument("--root", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    root = resolve_root(args.root)
    dd = dd_dir(root)
    man = load_manifest(root)
    items = unique_items(man)
    by = {it["slug"]: it for it in items}
    schema = load_schema(Path(__file__).resolve().parent.parent / "schemas" / "reuse_spec.schema.json")
    psd = load_json(dd / "_data" / "_reuse_prescreen.json") or {}
    ps_items = psd.get("items") or []
    ps_by = {r["slug"]: r for r in ps_items}
    checks = []

    def add(cid, name, ok, ev):
        checks.append({"id": cid, "name": name, "ok": bool(ok), "evidence": str(ev)[:500]})

    add("RE-01", "prescreen covers 100% unique source articles", len(ps_items) == len(items) and set(ps_by) == set(by),
        "prescreen=%d unique=%d missing=%d" % (len(ps_items), len(items), len(set(by) - set(ps_by))))
    miss_md, miss_json = [], []
    for slug in by:
        if not (dd / "_reuse" / (slug + ".md")).exists():
            miss_md.append(slug)
        if not (dd / "_data" / (slug + ".reuse.json")).exists():
            miss_json.append(slug)
    add("RE-02", "100% unique articles have card/stub md + _data/<slug>.reuse.json", not miss_md and not miss_json,
        "missing_md=%d missing_json=%d" % (len(miss_md), len(miss_json)))

    bad_full = []
    full_count = 0
    for slug, it in by.items():
        rj = load_json(dd / "_data" / (slug + ".reuse.json"))
        if not isinstance(rj, dict):
            bad_full.append(slug + ":unreadable")
            continue
        if rj.get("schema") == "reuse_spec_v5":
            full_count += 1
            errs = Validator(schema).validate(rj)
            if errs:
                bad_full.append("%s:schema:%s" % (slug, errs[0]))
                continue
            if rj.get("slug") != slug or rj.get("source_sha") != it.get("sha256"):
                bad_full.append(slug + ":slug/sha-mismatch")
            if not rj.get("assets"):
                bad_full.append(slug + ":no-assets")
            for a in rj.get("assets") or []:
                r = a.get("rights") or {}
                rc = r.get("rights_class")
                if rc in ("direct_commercial_ok", "attribution_required"):
                    if not r.get("spdx") or not r.get("license_evidence_url"):
                        bad_full.append("%s:%s:missing-license-evidence" % (slug, a.get("asset_id")))
        elif rj.get("schema") == "reuse_stub_v1":
            if rj.get("slug") != slug or rj.get("stub") is not True or rj.get("grade") not in ("low", "none", "medium", "high"):
                bad_full.append(slug + ":bad-stub")
        else:
            bad_full.append(slug + ":bad-schema")
    add("RE-03", "all reuse JSON valid (full=reuse_spec_v5 valid + assets + license evidence; stub=reuse_stub_v1)",
        not bad_full, "; ".join(bad_full[:6]) if bad_full else "full=%d ok" % full_count)

    bad_md = []
    for slug in by:
        p = dd / "_reuse" / (slug + ".md")
        if not p.exists():
            continue
        t = p.read_text(encoding="utf-8", errors="replace")
        if "复用评级：" not in t or "最佳可复用资产：" not in t or "代码许可证：" not in t or "Skill 适配度：" not in t or "可组合对象：" not in t:
            bad_md.append(slug + ":first-line")
            continue
        for h in ("## A. 可复用方法论", "## B. 可落地代码/脚本/应用", "## C. Skill 蒸馏候选",
                  "## D. 可参考的设计架构/运行逻辑/行动规划", "## E. 互补组合与本体映射", "## F. 权利与证据缺口"):
            if h not in t:
                bad_md.append(slug + ":missing:" + h[:4])
                break
    add("RE-04", "all reuse md cards have first-line fields + six blocks A-F", not bad_md, "; ".join(bad_md[:6]))

    req = [s for s, it in by.items() if it.get("status") == "done" and (ps_by.get(s, {}).get("grade") in ("high", "medium"))]
    not_full = []
    for s in req:
        rj = load_json(dd / "_data" / (s + ".reuse.json")) or {}
        if rj.get("schema") != "reuse_spec_v5":
            not_full.append(s)
    add("RE-05", "every done high/medium prescreen article has full reuse card", not not_full,
        "required=%d full=%d missing_full=%s" % (len(req), len(req) - len(not_full), not_full[:5]))

    b46p = dd / "_meta" / "batch_plans" / "b46.json"
    b46 = load_json(b46p) if b46p.exists() else None
    not_b46 = []
    if b46:
        for s in b46.get("slugs") or []:
            rj = load_json(dd / "_data" / (s + ".reuse.json")) or {}
            if rj.get("schema") != "reuse_spec_v5":
                not_b46.append(s)
    add("RE-06", "batch 46 live-pilot slugs have full reuse cards", (not b46) or not not_b46,
        "b46=%d missing_full=%s" % (len((b46 or {}).get("slugs") or []), not_b46[:5]))

    xrefs = []
    for slug in by:
        for p in (dd / "_reuse" / (slug + ".md"), dd / "_data" / (slug + ".reuse.json")):
            if p.exists():
                t = p.read_text(encoding="utf-8", errors="replace")
                if X_REF_RE.search(t):
                    xrefs.append(p.name)
    add("RE-07", "X directory zero references in reuse cards/json", not xrefs, "x_refs=%d %s" % (len(xrefs), xrefs[:4]))

    fresh = compute_index(root)
    stored = load_json(dd / "_data" / "_reuse_index.json") or {}
    md_ok = (dd / "_REUSE_INDEX.md").exists()
    same = stored.get("rows") == fresh["rows"] and stored.get("counts") == fresh["counts"]
    add("RE-08", "_REUSE_INDEX.md exists and _reuse_index.json is recomputable (rows+counts identical)",
        md_ok and same, "md=%s same=%s rows=%d" % (md_ok, same, len(fresh["rows"])))

    passed = sum(1 for c in checks if c["ok"])
    out = {"schema": "dd_reuse_eval_v1", "checks": checks, "passed": passed, "total": len(checks),
           "all_pass": passed == len(checks), "counts": fresh["counts"]}
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        for c in checks:
            print(("PASS " if c["ok"] else "FAIL ") + c["id"] + " " + c["name"] + " | " + c["evidence"])
        print("RESULT: %d/%d PASS" % (passed, len(checks)))
        print("counts:", json.dumps(fresh["counts"], ensure_ascii=False))
    return 0 if out["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
