#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""graph_build.py - build the v5 knowledge graph (_graph/*) from DD data + reuse cards.

Inputs:
  _manifest.json, _data/<slug>.json (v4/v5 DD data), _data/<slug>.reuse.json (reuse_spec_v5 / stub),
  _data/_reuse_prescreen.json, _skills/<name>/skill_record.json,
  optional _graph/complement_decisions.json (LLM adjudications of script-recalled candidates).

Outputs:
  _graph/ontology.md, _graph/nodes.jsonl, _graph/edges.jsonl, _graph/graph.jsonld,
  _graph/stats.json, _graph/stats.md, _graph/complement_candidates.jsonl (script recall)

Usage: python graph_build.py --root <vault> [--json]
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import dd_dir, load_json, load_manifest  # noqa: E402

VERDICTS = ("证实", "证伪", "部分真实", "无法判定", "n/a")
TYPE_PREFIX = {
    "Article": "article", "Claim": "claim", "Source": "source", "Evidence": "evidence",
    "Account": "account", "Author": "author", "Organization": "org", "ProductOrRepo": "product",
    "Method": "method", "CodeAsset": "code", "SkillCandidate": "skillcand", "Skill": "skill",
    "Concept": "concept", "LicenseRecord": "license", "Topic": "topic",
}
EDGE_TYPES = ("cites", "claims", "supports", "refutes", "partially_supports", "mentions", "proposes",
              "uses_tool", "implements", "derives_skill", "licensed_under", "complements",
              "contradicts", "extends", "prerequisite", "same_source", "has_evidence", "blocked_by")
STOP = set("的了是在和与及对为把将从到中被让而或等这那一个我们你他它中上下的之其以及可以能让更最也就都还不没很要会能可用做对把被以于之")


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def h10(s):
    return hashlib.sha1(str(s).encode("utf-8")).hexdigest()[:10]


def norm_name(s):
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def short_label(slug, n=80):
    raw = str(slug)
    s = re.sub(r",\s*-\s*\d{4}-\d{2}-\d{2}T\d{6}[+\-]\d{4}$", "", raw)
    s = re.sub(r"^[,\s]*Conversation[,\s]*", "", s, flags=re.I)
    if not s.strip():
        s = raw.strip() or "untitled"
    return s.strip()[:n]


def norm_title_key(s):
    t = short_label(s, 200)
    t = re.sub(r"[-–—\s]+\d{4}-\d{2}-\d{2}.*$", "", t)
    return re.sub(r"[\s\W_]+", "", t).lower()


def bigrams(text):
    s = re.sub(r"[\s\d\W_]+", "", str(text or ""))
    return {s[i:i + 2] for i in range(len(s) - 1) if not (s[i] in STOP and s[i + 1] in STOP)}


def prov(slug, sha, span, evidence_ref, verdict="n/a", confidence="medium", version="v5"):
    if verdict not in VERDICTS:
        verdict = "无法判定"
    return {"source_slug": slug, "source_sha": sha, "span": str(span)[:100],
            "evidence_ref": str(evidence_ref)[:300], "verdict": verdict,
            "confidence": confidence if confidence in ("high", "medium", "low") else "medium",
            "version": version}


def unique_items(man):
    return [it for it in man.get("items", []) if it.get("status") != "skipped" and it.get("count_as_unique") is not False]


class Graph:
    def __init__(self):
        self.nodes = {}
        self.edges = {}

    def add_node(self, nid, ntype, label, provenance, attrs=None):
        if ntype not in TYPE_PREFIX:
            raise ValueError("unknown node type: " + ntype)
        if not re.match(r"^[a-z]+:[A-Za-z0-9_.:-]+$", nid):
            raise ValueError("bad node id: " + nid)
        if nid in self.nodes:
            n = self.nodes[nid]
            if attrs:
                n.setdefault("attrs", {}).update({k: v for k, v in attrs.items() if v is not None})
            return nid
        rec = {"record_type": "node", "id": nid, "type": ntype, "label": str(label)[:300], "provenance": provenance}
        if attrs:
            rec["attrs"] = attrs
        self.nodes[nid] = rec
        return nid

    def add_edge(self, etype, frm, to, provenance, attrs=None):
        if etype not in EDGE_TYPES:
            raise ValueError("unknown edge type: " + etype)
        eid = "rel:" + h10("%s|%s|%s" % (etype, frm, to))
        if eid in self.edges:
            return eid
        rec = {"record_type": "edge", "id": eid, "type": etype, "from": frm, "to": to, "provenance": provenance}
        if attrs:
            rec["attrs"] = attrs
        self.edges[eid] = rec
        return eid


def make_evidence_ref(claim, cid):
    ev = claim.get("evidence") or []
    for e in ev:
        if isinstance(e, dict) and isinstance(e.get("url"), str) and e["url"].startswith(("http://", "https://")):
            return str(e["url"])
    return "span:claim:%s" % cid


def claim_confidence(claim):
    v = claim.get("verdict")
    if v in ("证实", "证伪") and claim.get("independently_verified"):
        return "high"
    if v in ("证实", "证伪", "部分真实"):
        return "medium"
    return "low"


def build_candidates(root, dd, items, full_by_slug, prescreen_by_slug):
    """Deterministic script-side recall for complements: shared char-bigram overlap across sources.

    Text = title + (full reuse card text) or (DD first claim quotes) or (prescreen method hits).
    Writes _graph/complement_candidates.jsonl (top 60 pairs with profiles for LLM adjudication).
    """
    docs = {}
    gists = {}
    for it in items:
        s = it["slug"]
        title = short_label(it.get("title") or s, 100)
        if s in full_by_slug:
            d = full_by_slug[s]
            txt = " ".join([title, d.get("one_liner", "")] +
                           [a.get("title", "") + " " + a.get("summary", "") for a in d.get("assets", [])] +
                           [sc.get("suggested_name", "") + " " + sc.get("rationale", "") for sc in d.get("skill_candidates", [])] +
                           [e.get("name", "") for e in (d.get("graph") or {}).get("entities", [])])
            gists[s] = {"title": title, "grade": d.get("grade"), "kind": "full_reuse",
                        "gist": (d.get("one_liner") or "")[:280],
                        "assets": [a.get("title") for a in (d.get("assets") or [])][:6],
                        "entities": ["%s:%s" % (e.get("type"), e.get("name")) for e in ((d.get("graph") or {}).get("entities") or [])][:8]}
        else:
            ddj = load_json(dd / "_data" / (s + ".json"), None)
            parts = [title]
            if ddj:
                qs = [re.sub(r"\s+", " ", str(c.get("quote") or ""))[:110] for c in (ddj.get("claims") or [])[:4]]
                parts += qs
                gists[s] = {"title": title, "grade": (prescreen_by_slug.get(s) or {}).get("grade") or "low",
                            "kind": "dd_claims", "gist": " | ".join(qs)[:320], "assets": [], "entities": []}
            else:
                sig = (prescreen_by_slug.get(s) or {}).get("signals") or {}
                parts += (sig.get("method_hits") or [])[:8]
                gists[s] = {"title": title, "grade": (prescreen_by_slug.get(s) or {}).get("grade") or "low",
                            "kind": "stub", "gist": title, "assets": [], "entities": []}
            txt = " ".join(parts)
        docs[s] = bigrams(txt)
    slugs = list(docs)
    tkeys = {s: norm_title_key(s) for s in slugs}
    rows = []
    for i in range(len(slugs)):
        for j in range(i + 1, len(slugs)):
            a, b = slugs[i], slugs[j]
            if tkeys[a] == tkeys[b]:
                continue  # duplicate/repost pair, not a complement candidate
            A, B = docs[a], docs[b]
            inter = A & B
            if len(inter) < 20:
                continue
            jac = len(inter) / max(1, len(A | B))
            if jac > 0.55:
                continue  # near-duplicate text, adjudicate as same_source not complements
            rows.append((a, b, jac, len(inter), sorted(inter)[:20]))
    # slot A: top 30 among full reuse cards (rich profiles: assets/entities/one_liner)
    full_slugs = set(full_by_slug)
    rows_full = [r for r in rows if r[0] in full_slugs and r[1] in full_slugs]
    rows_full.sort(key=lambda r: (-r[2], -r[3], r[0], r[1]))
    # slot B: top 30 across all sources (excludes pairs already in slot A)
    picked = {(r[0], r[1]) for r in rows_full[:30]}
    rows_all = [r for r in rows if (r[0], r[1]) not in picked]
    rows_all.sort(key=lambda r: (-r[2], -r[3], r[0], r[1]))
    merged = rows_full[:30] + rows_all[:30]
    pair_set = {(a, b) for a, b, *_ in merged}
    # slot C (targeted recall): multi-part series siblings + same-product clusters (different angles)
    extra = []

    def base_key(t):
        b = re.sub(r"[（(]\s*(?:上|下|中|上篇|下篇|中篇|一|二|三|四|五|六|七|八|九|十|\d+)\s*(?:/\s*\d+)?\s*[)）]", "", t)
        b = re.sub(r"[【\[]\s*(?:上|下|中|上篇|下篇|一|二|三|四|五|\d+)\s*[】\]]", "", b)
        b = re.sub(r"(?:上篇|下篇|中篇|上|下|中|Part\s*\d+|P\d+|第[一二三四五六七八九十\d]+[篇讲部分])$", "", b)
        b = re.sub(r"[\s_\-—:：·]+$", "", b)
        return b.strip().lower()

    series = defaultdict(list)
    title_of = {}
    for it in items:
        t = short_label(it.get("title") or it["slug"], 140)
        title_of[it["slug"]] = t
        bk = base_key(t)
        if bk and bk != norm_title_key(it["slug"]):
            series[bk].append(it["slug"])
    for g in series.values():
        g = sorted(dict.fromkeys(g))
        if 2 <= len(g) <= 4:
            for i in range(len(g)):
                for j in range(i + 1, len(g)):
                    a, b = sorted([g[i], g[j]])
                    if (a, b) not in pair_set:
                        extra.append((a, b, "series"))
    for kw in ("DeepSeek Harness", "WorkBuddy", "Obsidian", "Claude Code", "Codex", "Loop Engineering",
               "Graph Engineering", "Pi Agent", "Skills", "FDE 智能体", "国家用工指南", "出海用工"):
        hits = [it["slug"] for it in items if kw.lower() in title_of.get(it["slug"], "").lower()]
        if not (2 <= len(hits) <= 45):
            continue
        cands = []
        for i in range(len(hits)):
            for j in range(i + 1, len(hits)):
                a, b = sorted([hits[i], hits[j]])
                if (a, b) in pair_set or tkeys.get(a) == tkeys.get(b):
                    continue
                A, B = docs.get(a, set()), docs.get(b, set())
                inter = len(A & B)
                if inter < 10:
                    continue
                jac = inter / max(1, len(A | B))
                if jac > 0.55:
                    continue
                cands.append((jac, inter, a, b))
        cands.sort(key=lambda r: (-r[0], -r[1], r[2], r[3]))
        for jac, inter, a, b in cands[:6]:
            if (a, b) not in pair_set and all(e[0] != a or e[1] != b for e in extra):
                extra.append((a, b, "product:" + kw))
    for a, b, why in extra[:45]:
        A, B = docs.get(a, set()), docs.get(b, set())
        jac = len(A & B) / max(1, len(A | B))
        merged.append((a, b, jac, len(A & B), sorted(A & B)[:20], why))
    cand = []
    for item in merged:
        if len(item) == 5:
            a, b, jac, inter_n, shared = item
            why = None
        else:
            a, b, jac, inter_n, shared, why = item
        r = {"pair_id": "cp:" + h10(a + "|" + b), "a_slug": a, "b_slug": b,
             "jaccard": round(jac, 4), "shared_count": inter_n, "shared_terms": shared}
        if why:
            r["recall_reason"] = why
        for side in ("a", "b"):
            s = r[side + "_slug"]
            gi = gists.get(s, {})
            r[side + "_title"] = gi.get("title") or short_label(s, 80)
            r[side + "_grade"] = gi.get("grade")
            r[side + "_kind"] = gi.get("kind")
            r[side + "_gist"] = gi.get("gist", "")
            r[side + "_assets"] = gi.get("assets", [])
            r[side + "_entities"] = gi.get("entities", [])
        cand.append(r)
    p = dd / "_graph" / "complement_candidates.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        for r in cand:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return cand


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    dd = dd_dir(root)
    graph_dir = dd / "_graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    man = load_manifest(root)
    items = unique_items(man)
    prescreen = load_json(dd / "_data" / "_reuse_prescreen.json", {}) or {}
    pre_by = {x["slug"]: x for x in prescreen.get("items", [])}
    full_by = {}
    reuse_by = {}
    for it in items:
        rj = load_json(dd / "_data" / (it["slug"] + ".reuse.json"), None)
        if isinstance(rj, dict):
            reuse_by[it["slug"]] = rj
            if rj.get("schema") == "reuse_spec_v5":
                full_by[it["slug"]] = rj

    cands = build_candidates(root, dd, items, full_by, pre_by)
    decisions_p = graph_dir / "complement_decisions.json"
    decisions = load_json(decisions_p, {}) or {}
    accepted = {}
    known_slugs = {it["slug"] for it in items}
    for d in decisions.get("decisions", []) if isinstance(decisions, dict) else []:
        if d.get("decision") == "accepted" and d.get("a_slug") in known_slugs and d.get("b_slug") in known_slugs:
            accepted[(d["a_slug"], d["b_slug"])] = d

    g = Graph()
    stats_extra = Counter()
    # ---- 1) Article nodes (+ Source nodes for original url)
    for it in items:
        slug, sha = it["slug"], it.get("sha256") or ""
        ddj = load_json(dd / "_data" / (slug + ".json"), None)
        rj = reuse_by.get(slug, {})
        grade = (rj.get("grade") if rj.get("schema") == "reuse_spec_v5" else None) or pre_by.get(slug, {}).get("grade") or "low"
        aid = "article:" + h10(slug)
        g.add_node(aid, "Article", short_label(it.get("title") or slug, 120),
                   prov(slug, sha, "全文", "sha256:" + sha[:16], "n/a", "high" if ddj else "medium", "v5"),
                   {"status": it.get("status"), "dir": it.get("dir"), "reuse_grade": grade,
                    "has_dd": bool(ddj), "has_full_reuse": slug in full_by,
                    "prescreen_score": pre_by.get(slug, {}).get("score")})
        # original url -> Source node + cites edge
        url = None
        if ddj:
            fm = ddj.get("frontmatter") or {}
            url = fm.get("source-url") or fm.get("source_url")
        if not url:
            links = it.get("links") or []
            url = next((x for x in links if isinstance(x, str) and x.startswith("http")), None)
        if url:
            sid = "source:" + h10(url)
            g.add_node(sid, "Source", str(url)[:300], prov(slug, sha, "frontmatter", str(url), "n/a", "medium"),
                       {"kind": "article_origin_url"})
            g.add_edge("cites", aid, sid, prov(slug, sha, "frontmatter", str(url), "n/a", "medium"))
        # ---- 2) Claims + Evidence from DD data
        if ddj:
            for c in ddj.get("claims") or []:
                cid = c.get("id") or "C?"
                if not re.match(r"^[A-Za-z0-9_.-]+$", str(cid)):
                    cid = "C" + h10(cid)
                cid_full = "%s|%s" % (slug, cid)
                cnode = "claim:" + h10(cid_full)
                v = c.get("verdict") if c.get("verdict") in VERDICTS else "无法判定"
                conf = claim_confidence(c)
                evref = make_evidence_ref(c, c.get("id") or cid)
                span = "claim:%s" % (c.get("id") or cid)
                quote = re.sub(r"\s+", " ", str(c.get("quote") or ""))[:88]
                g.add_node(cnode, "Claim", ("%s %s" % (c.get("id") or cid, quote))[:300],
                           prov(slug, sha, span, evref, v, conf),
                           {"verdict": v, "type": c.get("type"), "axis": c.get("axis"),
                            "quote": str(c.get("quote") or "")[:400], "claim_id": c.get("id")})
                g.add_edge("claims", aid, cnode, prov(slug, sha, span, evref, v, conf))
                for e in c.get("evidence") or []:
                    if not isinstance(e, dict) or not e.get("url"):
                        continue
                    u = str(e["url"])
                    if not u.startswith(("http://", "https://")):
                        continue
                    enode = "evidence:" + h10(u)
                    g.add_node(enode, "Evidence", str(e.get("source") or u)[:200],
                               prov(slug, sha, "evidence:" + str(c.get("id") or cid), u, v, "medium"),
                               {"url": u, "level": e.get("level"), "accessed": e.get("accessed")})
                    g.add_edge("has_evidence", cnode, enode, prov(slug, sha, "evidence:" + str(c.get("id") or cid), u, v, "medium"))

    # ---- 3) Full reuse specs: assets, skill candidates, entities, relations
    skill_records = {}
    sdir = dd / "_skills"
    if sdir.exists():
        for p in sdir.glob("*/skill_record.json"):
            r = load_json(p, {}) or {}
            if r.get("name") and r.get("status"):
                skill_records[r["name"]] = r
    spec_entities = defaultdict(list)
    for slug, rj in full_by.items():
        it = next(i for i in items if i["slug"] == slug)
        sha = it.get("sha256") or rj.get("source_sha") or ""
        aid = "article:" + h10(slug)
        conf = "high" if rj.get("grade") == "high" else ("medium" if rj.get("grade") == "medium" else "low")
        for a in rj.get("assets") or []:
            kind = a.get("kind")
            atype = "CodeAsset" if kind in ("code_repo", "code_snippet", "template", "prompt") else "Method"
            anode = ("code:" if atype == "CodeAsset" else "method:") + h10(slug + "|" + str(a.get("asset_id")))
            refs = a.get("source_refs") or []
            span = str(refs[0])[:100] if refs else "asset:%s" % a.get("asset_id")
            evref = "span:%s" % (span if span.startswith("L") or span.startswith("http") else "asset:%s" % a.get("asset_id"))
            g.add_node(anode, atype, str(a.get("title") or "")[:300],
                       prov(slug, sha, span, evref, "n/a", conf),
                       {"asset_id": a.get("asset_id"), "kind": kind, "summary": str(a.get("summary") or "")[:500],
                        "reuse_mode": a.get("reuse_mode"),
                        "rights_class": (a.get("rights") or {}).get("rights_class"), "origin": "reuse_asset"})
            g.add_edge("proposes", aid, anode, prov(slug, sha, span, evref, "n/a", conf),
                       {"asset_id": a.get("asset_id"), "origin": "reuse_asset"})
            rights = a.get("rights") or {}
            spdx = rights.get("spdx")
            leu = rights.get("license_evidence_url")
            if rights.get("rights_class") in ("direct_commercial_ok", "attribution_required") and (spdx or leu):
                lid = "license:" + h10(str(spdx) + "|" + str(leu))
                g.add_node(lid, "LicenseRecord", ("%s %s" % (spdx or "", leu or ""))[:200],
                           prov(slug, sha, span, str(leu or "span:" + span), "n/a", conf),
                           {"spdx": spdx, "evidence_url": leu, "obligations": rights.get("obligations") or []})
                g.add_edge("licensed_under", anode, lid, prov(slug, sha, span, str(leu or "span:" + span), "n/a", conf))
        for sc in rj.get("skill_candidates") or []:
            name = sc.get("suggested_name") or ""
            if not name:
                continue
            scn = "skillcand:" + h10(name)
            st = sc.get("status") or "candidate"
            refs = []
            for a in (rj.get("assets") or [])[:2]:
                refs += a.get("source_refs") or []
            span = str(refs[0])[:100] if refs else "skill_candidate:%s" % name
            evref = "span:" + (span if span.startswith("L") else "skill_candidate:" + name)
            sconf = sc.get("confidence") if sc.get("confidence") in ("high", "medium", "low") else conf
            g.add_node(scn, "SkillCandidate", name[:300], prov(slug, sha, span, evref, "n/a", sconf),
                       {"status": st, "route": sc.get("route"), "rationale": str(sc.get("rationale") or "")[:400],
                        "stages": sc.get("stages") or [], "artifact_path": sc.get("artifact_path")})
            g.add_edge("proposes", aid, scn, prov(slug, sha, span, evref, "n/a", sconf), {"origin": "skill_candidate"})
            if name in skill_records and skill_records[name].get("status") == "verified":
                sknode = "skill:" + h10(name)
                evp = "_skills/%s/skill_record.json" % name
                g.add_node(sknode, "Skill", name[:300], prov(slug, sha, "skill_record", evp, "n/a", "high"),
                           {"status": "verified", "artifact_path": "_skills/%s" % name,
                            "gates_pass": (skill_records[name].get("gates") or {}).get("pipeline_verify"),
                            "ab_relative_gain": (skill_records[name].get("ab") or {}).get("relative_gain")})
                g.add_edge("derives_skill", aid, sknode, prov(slug, sha, "skill_record", evp, "n/a", "high"),
                           {"skill": name, "origin": "verified_skill"})
                stats_extra["derives_skill"] += 1
        # entities from spec graph
        e_nodes = {}
        for e in (rj.get("graph") or {}).get("entities") or []:
            et, name = e.get("type"), str(e.get("name") or "")
            if not name:
                continue
            if et == "Article" and (name == slug or name in slug or short_label(slug, 40)[:12] in name):
                e_nodes[name] = aid
                continue
            if et == "SkillCandidate":
                eid = "skillcand:" + h10(name)
                sc_match = next((s for s in (rj.get("skill_candidates") or []) if s.get("suggested_name") == name), None)
                e_nodes[name] = eid
                g.add_node(eid, "SkillCandidate", name[:300], prov(slug, sha, "graph_entity", "span:%s" % ((e.get("source_refs") or ["entity"])[0])[:80], "n/a", conf),
                           {"status": (sc_match or {}).get("status") or "candidate", "origin": "graph_entity",
                            "route": (sc_match or {}).get("route")})
                g.add_edge("mentions", aid, eid, prov(slug, sha, "graph_entity", "span:%s" % ((e.get("source_refs") or ["entity"])[0])[:80], "n/a", conf))
                continue
            prefix = TYPE_PREFIX.get(et, "concept")
            eid = prefix + ":" + h10("%s|%s" % (et, norm_name(name)))
            if eid == aid:
                e_nodes[name] = aid
                continue
            refs = e.get("source_refs") or []
            sref = str(refs[0])[:80] if refs else "entity"
            evref = "span:" + sref if sref.startswith("L") else (sref if sref.startswith("EV-") else "span:" + sref)
            g.add_node(eid, et if et in TYPE_PREFIX else "Concept", name[:300],
                       prov(slug, sha, sref, evref, "n/a", conf),
                       {"origin": "graph_entity", "source_refs": refs[:6]})
            e_nodes[name] = eid
            if et != "Claim":
                g.add_edge("mentions", aid, eid, prov(slug, sha, sref, evref, "n/a", conf), {"origin": "graph_entity"})
            spec_entities[slug].append(e)
        for r in (rj.get("graph") or {}).get("relations") or []:
            rtype, target = r.get("type"), str(r.get("target") or "")
            if rtype not in EDGE_TYPES or not target:
                continue
            tid = e_nodes.get(target)
            if not tid:
                tid = "concept:" + h10("Concept|" + norm_name(target))
                g.add_node(tid, "Concept", target[:300], prov(slug, sha, "graph_relation", "span:relation", "n/a", conf),
                           {"origin": "graph_relation_target"})
            refs = r.get("evidence_refs") or []
            sref = str(refs[0])[:100] if refs else "relation"
            evref = "span:" + sref if sref.startswith("L") else "span:relation"
            g.add_edge(rtype, aid, tid, prov(slug, sha, sref, evref, "n/a", conf),
                       {"rationale": str(r.get("rationale") or "")[:400], "evidence_refs": refs[:8], "origin": "spec_relation"})

    # ---- 4) approved complement decisions (cross-article)
    comp_edges = 0
    for (aslug, bslug), d in accepted.items():
        it = next(i for i in items if i["slug"] == aslug)
        sha = it.get("sha256") or ""
        aid = "article:" + h10(aslug)
        bid = "article:" + h10(bslug)
        refs = d.get("evidence_refs") or []
        sref = str(refs[0])[:100] if refs else "cross-article"
        if not sref.startswith(("L", "http")):
            sref = "cross-article"
        evref = "span:" + sref if sref.startswith("L") else ("span:cross-article:" + h10(aslug + "|" + bslug))
        g.add_edge("complements", aid, bid,
                   prov(aslug, sha, sref, evref, "n/a", d.get("confidence") if d.get("confidence") in ("high", "medium", "low") else "medium"),
                   {"rationale": d.get("rationale"), "a_slug": aslug, "b_slug": bslug,
                    "evidence_refs": refs[:8], "origin": "complement_decision",
                    "reviewer_model": d.get("reviewer_model"), "reviewed_at": d.get("reviewed_at")})
        comp_edges += 1

    # ---- 5) validate + write
    nodes = list(g.nodes.values())
    edges = list(g.edges.values())
    dangling = [e["id"] for e in edges if e["from"] not in g.nodes or e["to"] not in g.nodes]
    nodes.sort(key=lambda x: x["id"])
    edges.sort(key=lambda x: x["id"])
    with open(graph_dir / "nodes.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for n in nodes:
            f.write(json.dumps(n, ensure_ascii=False) + "\n")
    with open(graph_dir / "edges.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for e in edges:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    context = {
        "dd": "https://wechat-clipping-dd.local/ontology#",
        "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
        "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
        "xsd": "http://www.w3.org/2001/XMLSchema#",
        "label": "rdfs:label",
        "from": {"@id": "dd:from", "@type": "@id"},
        "to": {"@id": "dd:to", "@type": "@id"},
        "provenance": "dd:provenance",
        "attrs": "dd:attrs",
    }
    ld_graph = []
    for rec in nodes + edges:
        if rec["record_type"] == "node":
            item = {"@id": "urn:dd:" + rec["id"], "@type": "dd:" + rec["type"], "label": rec["label"],
                    "provenance": rec["provenance"]}
        else:
            item = {"@id": "urn:dd:" + rec["id"], "@type": "dd:" + rec["type"],
                    "from": {"@id": "urn:dd:" + rec["from"]}, "to": {"@id": "urn:dd:" + rec["to"]},
                    "provenance": rec["provenance"]}
        if rec.get("attrs"):
            item["attrs"] = rec["attrs"]
        ld_graph.append(item)
    jsonld = {"@context": context, "@graph": ld_graph}
    with open(graph_dir / "graph.jsonld", "w", encoding="utf-8", newline="\n") as f:
        json.dump(jsonld, f, ensure_ascii=False, indent=1)
        f.write("\n")
    nbt = Counter(n["type"] for n in nodes)
    ebt = Counter(e["type"] for e in edges)
    comp_total = ebt.get("complements", 0)
    stats = {
        "schema": "dd_graph_stats_v1", "generated_at": now(),
        "nodes_total": len(nodes), "edges_total": len(edges),
        "nodes_by_type": dict(sorted(nbt.items())), "edges_by_type": dict(sorted(ebt.items())),
        "unique_sources": len(items), "articles_with_dd": sum(1 for n in nodes if n["type"] == "Article" and (n.get("attrs") or {}).get("has_dd")),
        "articles_with_full_reuse": sum(1 for n in nodes if n["type"] == "Article" and (n.get("attrs") or {}).get("has_full_reuse")),
        "verified_skills": nbt.get("Skill", 0),
        "provenance_coverage": 1.0 if all(n.get("provenance") and e.get("provenance") for n in nodes for e in edges) and
        all(all((x.get("provenance") or {}).get(k) for k in ("source_slug", "source_sha", "span", "evidence_ref", "verdict", "confidence", "version"))
            for x in nodes + edges) else 0.0,
        "dangling_edges": len(dangling),
        "cross_article_complements": comp_edges,
        "complements_total": comp_total,
        "complement_candidates": len(cands),
        "complement_accepted": len(accepted),
        "complement_decisions_file": "_graph/complement_decisions.json" if decisions_p.exists() else None,
    }
    with open(graph_dir / "stats.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)
        f.write("\n")
    write_stats_md(graph_dir, stats, nbt, ebt)
    write_ontology(graph_dir)
    if args.json:
        print(json.dumps(stats, ensure_ascii=False, indent=1))
    else:
        print("GRAPH BUILT nodes=%d edges=%d dangling=%d complements=%d (cross-article=%d) candidates=%d accepted=%d" % (
            len(nodes), len(edges), len(dangling), comp_total, comp_edges, len(cands), len(accepted)))
    return 0 if not dangling else 1


def write_stats_md(graph_dir, stats, nbt, ebt):
    L = ["# 知识图谱统计（v5 P5）", "",
         "- 生成时间：%s" % stats["generated_at"],
         "- 唯一源文章：%d（含 DD 数据 %d；含 full reuse 卡 %d）" % (stats["unique_sources"], stats["articles_with_dd"], stats["articles_with_full_reuse"]),
         "- 节点总数：**%d**；边总数：**%d**；悬空边：**%d**；provenance 覆盖：**%.0f%%**" % (
             stats["nodes_total"], stats["edges_total"], stats["dangling_edges"], stats["provenance_coverage"] * 100),
         "- verified skills：%d；complements 边：%d（跨文章 %d）" % (stats["verified_skills"], stats["complements_total"], stats["cross_article_complements"]),
         "- complement 候选：%d；LLM 裁决通过：%d" % (stats["complement_candidates"], stats["complement_accepted"]), "",
         "## 节点类型", "", "| 类型 | 数量 |", "|---|---|"]
    for k, v in sorted(nbt.items(), key=lambda x: (-x[1], x[0])):
        L.append("| %s | %d |" % (k, v))
    L += ["", "## 边类型", "", "| 类型 | 数量 |", "|---|---|"]
    for k, v in sorted(ebt.items(), key=lambda x: (-x[1], x[0])):
        L.append("| %s | %d |" % (k, v))
    L += ["", "> 规范源为 `_graph/nodes.jsonl` + `_graph/edges.jsonl`；`graph.jsonld`、`stats.json`、本文件均由 `graph_build.py` 从同一数据重算。",
          "> 互补候选由脚本按 char-bigram 重叠召回（`complement_candidates.jsonl`），仅经 LLM 带证据裁决通过的候选才写入 `complements` 边（`complement_decisions.json`）。", ""]
    (graph_dir / "stats.md").write_text("\n".join(L), encoding="utf-8", newline="\n")


def write_ontology(graph_dir):
    text = """# 知识图谱本体 v0.1（DD-Reuse Graph Ontology）

> 作用域：`_DD_Reports/_graph/`。规范源是 `nodes.jsonl` + `edges.jsonl`；`graph.jsonld` 定义 `@context` 等价导出；`ontology.md` 由 `graph_build.py` 重建。
> 版本：`v5`（每条 provenance.version 记录 schema 版本）。

## 1. 设计原则

- 核心本体只保留跨领域稳定类（Claim / Evidence / Method / CodeAsset / Skill 等）；领域概念（咨询、Agent、推荐系统等）作为 `Concept`/`Topic` 实体或标签，不硬塞成单一树。
- **每条节点/边必带 provenance**：`source_slug`、`source_sha`、`span`（或 quote_ref）、`evidence_ref`、`verdict`、`confidence`、`version`。无证据不连边。
- 边词表是**封闭集合**；`complements` 等语义判断只允许 LLM 在固定词表内、基于脚本召回候选与证据裁决，脚本负责召回与校验。
- 不引用排除目录 `X`；与 DD 裁决矛盾的关系不落图（`supports` 只能用于证实/部分真实，`refutes` 只能用于证伪）。

## 2. 节点类（15）

| 类型 | ID 前缀 | 说明 | 关键 attrs |
|---|---|---|---|
| Article | `article:` | 唯一源文章（886 篇唯一源） | status, dir, reuse_grade, has_dd, has_full_reuse |
| Claim | `claim:` | DD 声明（来自 `_data/<slug>.json`） | verdict, type, axis, quote, claim_id |
| Source | `source:` | 文章原文 URL（frontmatter source-url） | kind |
| Evidence | `evidence:` | 声明引用的外部证据 URL | url, level, accessed |
| Account | `account:` | 公众号/账号实体 | origin |
| Author | `author:` | 作者实体 | origin |
| Organization | `org:` | 机构/公司实体 | origin |
| ProductOrRepo | `product:` | 产品/开源仓库实体 | origin |
| Method | `method:` | 方法论/框架/清单（reuse 资产 kind=methodology/framework/checklist/decision_rule/other 或实体） | asset_id, kind, rights_class, origin |
| CodeAsset | `code:` | 代码仓库/片段/模板/提示词（kind=code_repo/code_snippet/template/prompt） | asset_id, kind, reuse_mode |
| SkillCandidate | `skillcand:` | Skill 蒸馏候选（reuse spec skill_candidates） | status, route, rationale, stages, artifact_path |
| Skill | `skill:` | 已验收技能（`_skills/<name>/skill_record.json` status=verified） | status, artifact_path, gates_pass, ab_relative_gain |
| Concept | `concept:` | 领域概念/方法节点 | origin |
| LicenseRecord | `license:` | 许可证证据记录（direct_commercial_ok / attribution_required 才建） | spdx, evidence_url, obligations |
| Topic | `topic:` | 主题/领域标签 | origin |

> 节点 ID：`<prefix>:<10位 sha1>`，确定性、可重算；`graph_eval.py` 校验 ID 正则与唯一性。

## 3. 边类型（18，封闭词表）

`cites`、`claims`、`supports`、`refutes`、`partially_supports`、`mentions`、`proposes`、`uses_tool`、`implements`、`derives_skill`、`licensed_under`、`complements`、`contradicts`、`extends`、`prerequisite`、`same_source`、`has_evidence`、`blocked_by`。

当前构建器使用的主要语义：
- `Article -claims-> Claim`；`Claim -has_evidence-> Evidence`；`Article -cites-> Source`（原文 URL）。
- `Article -proposes-> Method/CodeAsset`（reuse 资产）；`Article -proposes-> SkillCandidate`；`Article -mentions-> 实体`。
- `Article -derives_skill-> Skill`（仅 verified skill；`skillcand` 同步保留 status=verified）。
- `CodeAsset -licensed_under-> LicenseRecord`（仅可商用/需署名且有许可证证据）。
- `Article -complements-> Article`（跨文章互补；仅来自 `complement_decisions.json` 的 accepted 决策）。
- `Article -extends/prerequisite/complements/...-> 实体`（来自 reuse spec `graph.relations`）。

## 4. 互补关系裁决流程

1. 脚本召回：`graph_build.py` 对全部 full reuse 卡按 char-bigram Jaccard 计算候选，写 `_graph/complement_candidates.jsonl`（top 40 对，附双方 one-liner/资产/实体）。
2. LLM 裁决：只允许在封闭词表 `complements` 内，对每个候选给出 `accepted`/`rejected`，accepted 必须带 `rationale` 与 `evidence_refs`（引用原文行区间/资产标题），写入 `_graph/complement_decisions.json`（含 reviewer_model / reviewed_at / human_in_loop_required=true）。
3. 脚本落图：仅 accepted 候选生成 `complements` 边（`attrs.origin=complement_decision`），provenance 记录 source_slug/sha 与证据锚点。
4. 人工门 H3：抽 20 条跨文章 `complements` 复核精确率 ≥90%（Goal 执行期由第三方模型中期核验，HIL 事后核验待办）。

## 5. 导出与增量

- `graph.jsonld`：`@context` 定义 `dd:` 本体前缀与 `from`/`to`/`provenance`/`attrs` 映射；`@graph` 中节点与边一一对应 JSONL。
- 所有产物由 `graph_build.py` 一次重算；`graph_eval.py` 校验 schema、0 悬空边、provenance 覆盖、计数一致、无 X、无与 DD 裁决矛盾。
- 增量：新批次完成后重跑 `graph_build.py` 即自动纳入新 Article/Claim/Evidence；`complement_decisions.json` 保留人工/LLM 裁决历史，可复算。
"""
    (graph_dir / "ontology.md").write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    sys.exit(main())
