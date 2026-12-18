#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""graph_eval.py - hard checks for the v5 knowledge graph (_graph/*).

Checks:
  GR-01 outputs exist (ontology.md, nodes.jsonl, edges.jsonl, graph.jsonld, stats.md, stats.json)
  GR-02 every node/edge record validates against schemas/graph.schema.json
  GR-03 0 dangling edges, unique IDs, no self loops
  GR-04 100% provenance coverage with required fields + valid evidence anchor
  GR-05 no X directory references in graph files / provenance slugs
  GR-06 stats.json recomputable from JSONL; stats.md & ontology.md complete (15 node types, 18 edge types)
  GR-07 all unique manifest articles covered by Article nodes (provenance.source_slug)
  GR-08 no edge contradicts DD verdicts (claims/supports/partially_supports/refutes consistency)
  GR-09 graph.jsonld valid JSON-LD with @context, @graph count matches JSONL
  GR-10 complements: >=20 cross-article edges, each with rationale + >=2 evidence_refs, decisions file consistent

Usage: python graph_eval.py --root <vault> [--json]
Exit 0 only if all checks pass.
"""
import argparse
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import dd_dir, load_json, load_manifest, resolve_root  # noqa: E402
from schema_check import Validator, load_schema  # noqa: E402
from reuse_index import unique_items  # noqa: E402

NODE_TYPES = ["Article", "Claim", "Source", "Evidence", "Account", "Author", "Organization", "ProductOrRepo",
              "Method", "CodeAsset", "SkillCandidate", "Skill", "Concept", "LicenseRecord", "Topic"]
EDGE_TYPES = ["cites", "claims", "supports", "refutes", "partially_supports", "mentions", "proposes",
              "uses_tool", "implements", "derives_skill", "licensed_under", "complements", "contradicts",
              "extends", "prerequisite", "same_source", "has_evidence", "blocked_by"]
VERDICTS = ("证实", "证伪", "部分真实", "无法判定", "n/a")
ANCHOR_RE = re.compile(r"^(https?://|EV-|span:|sha256:|_skills/|_DD_Reports/)")
X_REF_RE = re.compile(r"Clippings[\\/]X(?:[\\/]|$)|(?:^|[\\/])X[\\/]|\bXSECRET\b")


def read_jsonl(p):
    out = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="knowledge graph hard checks")
    ap.add_argument("--root", default=None)
    ap.add_argument("--min-complements", type=int, default=20)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    root = resolve_root(args.root)
    dd = dd_dir(root)
    gdir = dd / "_graph"
    man = load_manifest(root)
    items = unique_items(man)
    schema = load_schema(Path(__file__).resolve().parent.parent / "schemas" / "graph.schema.json")
    validator = Validator(schema)
    checks = []

    def add(cid, name, ok, ev):
        checks.append({"id": cid, "name": name, "ok": bool(ok), "evidence": str(ev)[:500]})

    files = ["ontology.md", "nodes.jsonl", "edges.jsonl", "graph.jsonld", "stats.md", "stats.json"]
    missing = [f for f in files if not (gdir / f).exists()]
    add("GR-01", "graph outputs exist (ontology.md, nodes.jsonl, edges.jsonl, graph.jsonld, stats.md, stats.json)",
        not missing, "missing=%s" % missing)
    nodes, edges, stats, jsonld = [], [], {}, {}
    if (gdir / "nodes.jsonl").exists():
        nodes = read_jsonl(gdir / "nodes.jsonl")
    if (gdir / "edges.jsonl").exists():
        edges = read_jsonl(gdir / "edges.jsonl")
    stats = load_json(gdir / "stats.json", {}) or {}
    jsonld = load_json(gdir / "graph.jsonld", {}) or {}

    # GR-02 schema
    bad = []
    for rec in nodes + edges:
        errs = validator.validate(rec)
        if errs:
            bad.append("%s:%s" % (rec.get("id"), errs[0][:80] if isinstance(errs[0], str) else str(errs[0])[:80]))
            if len(bad) >= 8:
                break
    add("GR-02", "all nodes/edges validate against graph.schema.json (closed types, required provenance)",
        nodes and edges and not bad, "nodes=%d edges=%d invalid=%d %s" % (len(nodes), len(edges), len(bad), bad[:3]))

    # GR-03 referential integrity
    ids = [n.get("id") for n in nodes]
    dup = [k for k, v in Counter(ids).items() if v > 1]
    eids = [e.get("id") for e in edges]
    dup_e = [k for k, v in Counter(eids).items() if v > 1]
    nset = set(ids)
    dangling = [e for e in edges if e.get("from") not in nset or e.get("to") not in nset]
    selfl = [e for e in edges if e.get("from") == e.get("to")]
    add("GR-03", "0 dangling edges, unique node/edge IDs, no self loops",
        not dup and not dup_e and not dangling and not selfl,
        "dup_nodes=%d dup_edges=%d dangling=%d self_loops=%d" % (len(dup), len(dup_e), len(dangling), len(selfl)))

    # GR-04 provenance
    miss_prov = []
    bad_anchor = []
    for rec in nodes + edges:
        p = rec.get("provenance") or {}
        for k in ("source_slug", "source_sha", "span", "evidence_ref", "verdict", "confidence", "version"):
            if not p.get(k):
                miss_prov.append("%s:%s" % (rec.get("id"), k))
        if p.get("verdict") not in VERDICTS:
            miss_prov.append("%s:verdict=%s" % (rec.get("id"), p.get("verdict")))
        er = str(p.get("evidence_ref") or "")
        if not ANCHOR_RE.match(er):
            bad_anchor.append("%s:%s" % (rec.get("id"), er[:40]))
    add("GR-04", "100% nodes/edges carry provenance and valid evidence anchor (http/EV-/span:/sha256:/_skills/)",
        not miss_prov and not bad_anchor,
        "missing=%d bad_anchor=%d %s" % (len(miss_prov), len(bad_anchor), (miss_prov + bad_anchor)[:3]))

    # GR-05 X references
    xhits = []
    for f in files:
        p = gdir / f
        if not p.exists():
            continue
        txt = p.read_text(encoding="utf-8", errors="replace")
        if X_REF_RE.search(txt):
            xhits.append(f)
    for rec in nodes + edges:
        sl = str((rec.get("provenance") or {}).get("source_slug") or "")
        if X_REF_RE.search(sl):
            xhits.append(rec.get("id"))
    add("GR-05", "no X directory references in graph files or provenance",
        not xhits, "hits=%d %s" % (len(xhits), xhits[:4]))

    # GR-06 stats recomputable + ontology completeness
    nbt = Counter(n.get("type") for n in nodes)
    ebt = Counter(e.get("type") for e in edges)
    stats_ok = (stats.get("nodes_total") == len(nodes) and stats.get("edges_total") == len(edges)
                and stats.get("nodes_by_type") == dict(sorted(nbt.items()))
                and stats.get("edges_by_type") == dict(sorted(ebt.items()))
                and stats.get("dangling_edges") == 0 and stats.get("provenance_coverage") == 1.0)
    stats_md = (gdir / "stats.md").read_text(encoding="utf-8", errors="replace") if (gdir / "stats.md").exists() else ""
    onto = (gdir / "ontology.md").read_text(encoding="utf-8", errors="replace") if (gdir / "ontology.md").exists() else ""
    ont_ok = all(t in onto for t in NODE_TYPES) and all(t in onto for t in EDGE_TYPES) and "provenance" in onto
    md_ok = ("**%d**" % len(nodes) in stats_md) and ("**%d**" % len(edges) in stats_md)
    add("GR-06", "stats.json recomputable from JSONL; stats.md totals match; ontology.md lists 15 node + 18 edge types",
        stats_ok and ont_ok and md_ok,
        "stats_ok=%s ont_ok=%s md_ok=%s nodes=%d edges=%d" % (stats_ok, ont_ok, md_ok, len(nodes), len(edges)))

    # GR-07 article coverage
    art_slugs = {n.get("provenance", {}).get("source_slug") for n in nodes if n.get("type") == "Article"}
    need = {it["slug"] for it in items}
    miss_slugs = sorted(need - art_slugs)
    add("GR-07", "all unique manifest articles covered by Article nodes (886/886)",
        not miss_slugs and len(art_slugs & need) == len(need),
        "covered=%d/%d missing=%d %s" % (len(art_slugs & need), len(need), len(miss_slugs), miss_slugs[:2]))

    # GR-08 verdict consistency
    nby = {n["id"]: n for n in nodes}
    bad_v = []
    for e in edges:
        et = e.get("type")
        v = (e.get("provenance") or {}).get("verdict")
        if et == "claims":
            cn = nby.get(e.get("to")) or {}
            if (cn.get("attrs") or {}).get("verdict") != v:
                bad_v.append(e["id"] + ":claims-verdict")
        elif et == "supports" and v not in ("证实", "部分真实"):
            bad_v.append(e["id"] + ":supports:" + str(v))
        elif et == "partially_supports" and v != "部分真实":
            bad_v.append(e["id"] + ":partially:" + str(v))
        elif et == "refutes" and v != "证伪":
            bad_v.append(e["id"] + ":refutes:" + str(v))
    add("GR-08", "no edge contradicts DD verdicts (claims edge verdict == claim verdict; supports/refutes match)",
        not bad_v, "violations=%d %s" % (len(bad_v), bad_v[:3]))

    # GR-09 jsonld
    gid_ok = isinstance(jsonld.get("@context"), dict) and "dd" in (jsonld.get("@context") or {})
    graph_list = jsonld.get("@graph") if isinstance(jsonld.get("@graph"), list) else []
    ids_ld = {str(x.get("@id", "")).replace("urn:dd:", "") for x in graph_list if isinstance(x, dict)}
    all_ids = nset | set(eids)
    add("GR-09", "graph.jsonld valid JSON-LD (@context + @graph ids == JSONL node+edge ids)",
        gid_ok and len(graph_list) == len(nodes) + len(edges) and ids_ld == all_ids,
        "context_ok=%s graph_n=%d expected=%d ids_match=%s" % (gid_ok, len(graph_list), len(nodes) + len(edges), ids_ld == all_ids))

    # GR-10 complements
    comps = [e for e in edges if e.get("type") == "complements"]
    cross = [e for e in comps if (e.get("attrs") or {}).get("origin") == "complement_decision"]
    bad_comp = [e["id"] for e in cross if not (e.get("attrs") or {}).get("rationale")
                or len((e.get("attrs") or {}).get("evidence_refs") or []) < 2]
    dec = load_json(gdir / "complement_decisions.json", {}) or {}
    acc_n = sum(1 for d in (dec.get("decisions") or []) if d.get("decision") == "accepted")
    reviews = []
    for d in dec.get("decisions") or []:
        for k in ("pair_id", "a_slug", "b_slug", "decision", "rationale"):
            if not d.get(k):
                reviews.append(d.get("pair_id") or "?")
    add("GR-10", ">=%d cross-article complements with rationale + >=2 evidence_refs; decisions file consistent" % args.min_complements,
        len(cross) >= args.min_complements and not bad_comp and acc_n == len(cross) and not reviews and bool(dec.get("reviewer_model")),
        "complements_total=%d cross=%d accepted_decisions=%d bad=%d reviews_issues=%d model=%s" % (
            len(comps), len(cross), acc_n, len(bad_comp), len(reviews), dec.get("reviewer_model")))

    all_pass = all(c["ok"] for c in checks)
    out = {"schema": "dd_graph_eval_v1", "checks": checks,
           "passed": sum(1 for c in checks if c["ok"]), "total": len(checks), "all_pass": all_pass,
           "counts": {"nodes": len(nodes), "edges": len(edges), "nodes_by_type": dict(sorted(nbt.items())),
                      "edges_by_type": dict(sorted(ebt.items())), "cross_article_complements": len(cross)}}
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        for c in checks:
            print(("PASS " if c["ok"] else "FAIL ") + c["id"] + " " + c["name"] + " | " + c["evidence"])
        print("RESULT: %d/%d PASS" % (out["passed"], out["total"]))
    return 0 if all_pass else 1


if __name__ == "__main__":
    sys.exit(main())
