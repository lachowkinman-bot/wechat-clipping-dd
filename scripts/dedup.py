#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generic duplicate detection / application for the clipping DD queue.

A duplicate is the same source content clipped more than once:
  * same canonical source URL (WeChat / X / any URL)
  * same sha256 of the clipping file
  * same normalized body prefix and high body similarity (reprints, re-clips)

Rules:
  * never modifies the original .md clippings
  * never reads the excluded X/ directory
  * a canonical item is chosen by: done > processing > pending, then earliest
    clipped-on date, then longest body
  * pending duplicates become skipped (skip_reason=duplicate_of:<canonical>)
  * done duplicates keep their report for audit but get duplicate_of and
    count_as_unique=false
  * processing duplicates are never auto-applied

Usage:
  python dedup.py --root <vault> [--apply] [--json] [--similarity 0.85] [--include-body]
Exit codes: 0 ok, 1 unannotated duplicates remain (scan mode), 2 error.
"""
import argparse, collections, difflib, json, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (ALLOWED, EXCLUDED, canon_url, clean_body, dump_json, load_manifest,
                    now, read_source, resolve_root, source_items, source_urls)


def build_records(root):
    man = load_manifest(root)
    recs = []
    for it in source_items(man):
        parts = str(it["path"]).split("\\")
        if parts[0].lower() in EXCLUDED:
            raise RuntimeError("manifest contains excluded path: " + it["path"])
        if parts[0] not in ALLOWED and len(parts) > 1:
            continue
        md = read_source(root, it)
        cb = clean_body(md)
        urls = source_urls(md)
        recs.append({"item": it, "slug": it["slug"], "status": it["status"], "dir": it.get("dir"),
                     "date": it.get("clipped_on") or "", "chars": it.get("body_chars") or 0,
                     "sha": it.get("sha256") or "", "urls": urls,
                     "canon": [canon_url(u) for u in urls if canon_url(u)],
                     "cb": cb, "pre": cb[:80], "duplicate_of": it.get("duplicate_of")})
    return man, recs


def scan(recs, similarity=0.85, include_body=True):
    """Return connected components of duplicate edges (same URL / sha / similar body)."""
    parent = {r["slug"]: r["slug"] for r in recs}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb: parent[rb] = ra

    meta = []  # (kind, key, members, ratio)
    by_url, by_sha, by_pre = collections.defaultdict(list), collections.defaultdict(list), collections.defaultdict(list)
    for r in recs:
        for c in set(r["canon"]): by_url[c].append(r)
        if r["sha"]: by_sha[r["sha"]].append(r)
        if include_body and len(r["pre"]) >= 60: by_pre[r["pre"]].append(r)
    for c, g in by_url.items():
        if len(g) > 1:
            for x in g[1:]: union(g[0]["slug"], x["slug"])
            meta.append(("same_url", c, g, None))
    for h, g in by_sha.items():
        if len(g) > 1:
            for x in g[1:]: union(g[0]["slug"], x["slug"])
            meta.append(("same_sha256", h, g, None))
    if include_body:
        for p, g in by_pre.items():
            if len(g) < 2: continue
            best = None
            for a in range(len(g)):
                for b in range(a + 1, len(g)):
                    ratio = difflib.SequenceMatcher(None, g[a]["cb"][:6000], g[b]["cb"][:6000]).quick_ratio()
                    if ratio >= similarity:
                        union(g[a]["slug"], g[b]["slug"])
                        best = max(best or 0, ratio)
            if best is not None:
                meta.append(("similar_body", p[:40], g, best))
    comps = collections.OrderedDict()
    for r in recs:
        comps.setdefault(find(r["slug"]), []).append(r)
    out = []
    prio = {"same_url": 0, "same_sha256": 1, "similar_body": 2}
    for root, members in comps.items():
        if len(members) < 2: continue
        slugs = {x["slug"] for x in members}
        kinds = [x for x in meta if slugs & {y["slug"] for y in x[2]}]
        kinds.sort(key=lambda x: prio[x[0]])
        k = kinds[0] if kinds else ("similar_body", "", members, None)
        out.append({"kind": k[0], "key": k[1], "members": members, "ratio": k[3]})
    return out


def choose_canonical(members):
    prio = {"done": 0, "processing": 1, "pending": 2, "blocked": 3, "skipped": 4}
    return sorted(members, key=lambda x: (prio.get(x["status"], 9), x["date"] or "9999", -x["chars"], x["slug"]))[0]


def classify(groups):
    out = []
    for g in groups:
        c = choose_canonical(g["members"])
        dups = [x for x in g["members"] if x["slug"] != c["slug"]]
        annotated = all(x["duplicate_of"] == c["slug"] for x in dups)
        out.append({"kind": g["kind"], "key": g["key"], "ratio": g["ratio"], "canonical": c,
                    "duplicates": dups, "annotated": annotated})
    return out


def apply_groups(groups, root):
    man = load_manifest(root)
    by_slug = {it["slug"]: it for it in man["items"]}
    stats = collections.Counter()
    ts = now()
    for g in groups:
        c = by_slug[g["canonical"]["slug"]]
        c["dedup_canonical"] = True
        c.setdefault("duplicates", [])
        for drec in g["duplicates"]:
            d = by_slug[drec["slug"]]
            if d["slug"] not in c["duplicates"]: c["duplicates"].append(d["slug"])
            if d["status"] == "processing":
                stats["processing_skipped"] += 1
                continue
            d["duplicate_of"] = c["slug"]
            d["dedup"] = {"kind": g["kind"], "canonical": c["slug"], "ratio": g["ratio"], "deduped_at": ts}
            d["unique_source"] = False
            if d["status"] == "pending":
                d["status"] = "skipped"
                d["skip_reason"] = "duplicate_of:" + c["slug"]
                stats["pending_to_skipped"] += 1
            elif d["status"] == "done":
                d["count_as_unique"] = False
                stats["done_annotated"] += 1
            else:
                stats["other_annotated"] += 1
            notes = d.setdefault("notes", [])
            if not isinstance(notes, list): notes = d["notes"] = [str(notes)]
            tag = "duplicate_of:" + c["slug"]
            if tag not in notes: notes.append(tag)
    cnt = collections.Counter(it["status"] for it in man["items"])
    man["counts"] = {"skipped": cnt.get("skipped", 0), "done": cnt.get("done", 0), "processing": cnt.get("processing", 0),
                     "pending": cnt.get("pending", 0), "total": len(man["items"]),
                     "pending_articles": cnt.get("pending", 0), "blocked": cnt.get("blocked", 0)}
    man["remaining"] = cnt.get("pending", 0)
    prev = man.get("dedup_review") or {}
    man["dedup_review"] = {"updated_at": ts, "groups": prev.get("groups", 0) + len(groups),
                           "last_run_groups": len(groups),
                           "pending_to_skipped": prev.get("pending_to_skipped", 0) + stats.get("pending_to_skipped", 0),
                           "done_annotated": prev.get("done_annotated", 0) + stats.get("done_annotated", 0)}
    dump_json(root / "_DD_Reports" / "_manifest.json", man)
    return stats, man


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--similarity", type=float, default=0.85)
    ap.add_argument("--include-body", action="store_true", default=True)
    ap.add_argument("--no-body", dest="include_body", action="store_false")
    args = ap.parse_args()
    root = resolve_root(args.root)
    man, recs = build_records(root)
    groups = classify(scan(recs, args.similarity, args.include_body))
    # body-similarity groups are proposals only: template-heavy marketing pages can
    # look alike while being different articles, so they are never auto-applied.
    actionable = [g for g in groups if not g["annotated"] and g["kind"] in ("same_url", "same_sha256")]
    body_props = [g for g in groups if not g["annotated"] and g["kind"] == "similar_body"]
    unannotated = actionable + body_props
    skipped_dups = sum(1 for it in man["items"] if it.get("status") == "skipped" and str(it.get("skip_reason", "")).startswith("duplicate_of:"))
    summary = {"root": str(root), "scanned": len(recs), "groups": len(groups),
               "unannotated": len(unannotated), "actionable": len(actionable), "body_proposals": len(body_props),
               "kinds": dict(collections.Counter(g["kind"] for g in groups)),
               "already_skipped_duplicates": skipped_dups,
               "pending_dups": sum(1 for g in actionable for d in g["duplicates"] if d["status"] == "pending"),
               "done_dups": sum(1 for g in actionable for d in g["duplicates"] if d["status"] == "done")}
    if args.apply:
        stats, man2 = apply_groups(actionable, root)
        summary["applied"] = dict(stats)
        summary["counts"] = man2["counts"]
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=1))
        print()
        print(json.dumps([{"kind": g["kind"], "canonical": g["canonical"]["slug"], "duplicates": [d["slug"] for d in g["duplicates"]],
                           "statuses": [(d["status"]) for d in g["duplicates"]]} for g in groups], ensure_ascii=False, indent=1))
    else:
        print("root: %s" % root)
        print("scanned source items: %d" % len(recs))
        print("duplicate groups: %d (%s)" % (len(groups), summary["kinds"]))
        print("unannotated groups: %d (actionable %d, body proposals %d; pending dups %d, done dups %d; already skipped duplicates %d)" % (
            len(unannotated), len(actionable), len(body_props), summary["pending_dups"], summary["done_dups"], skipped_dups))
        for g in groups[:40]:
            print("  [%s%s] %s" % (g["kind"], " annotated" if g["annotated"] else "", g["canonical"]["slug"][:80]))
            for d in g["duplicates"]:
                print("      dup (%s): %s" % (d["status"], d["slug"][:80]))
        if args.apply:
            print("applied: %s" % summary["applied"])
            print("counts: %s" % summary["counts"])
    if not args.apply and actionable:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
