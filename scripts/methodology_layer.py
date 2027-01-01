#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v0.4 methodology layer: contract, evidence, queue, benchmark, component scorecard.

Sidecar only: reads `_reuse/_specs/*.json`, writes `_DD_Reports/_methodology/`,
`_DD_Reports/_skills/_queue.json`, and benchmark metadata. Standard library only.
"""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from common import dd_dir, dump_json, load_json, resolve_root  # noqa: E402

SCHEMA = "methodology_spec_v1"
ARCHETYPES = ("playbook", "technical_tutorial", "longform_book", "teaching",
              "expert_person", "code_repo", "session_trace", "general")
L_LEVELS = ("L1", "L2", "L3")
DEPTHS = ("quick", "standard", "deep")
L1_KINDS = {"framework", "decision_rule", "checklist", "template", "action_plan",
            "methodology", "code_snippet", "prompt"}
L2_KINDS = {"design_architecture", "operating_logic", "other"}


def now():
    import datetime
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _slug_title(spec):
    return str(spec.get("title") or str(spec.get("slug") or "").split(",")[0]).strip()


def classify_archetype(spec):
    text = " ".join([_slug_title(spec), str(spec.get("one_liner") or "")] +
                    [str(a.get("title") or "") + " " + str(a.get("summary") or "")
                     for a in (spec.get("assets") or [])]).lower()
    cands = spec.get("skill_candidates") or []
    route = (cands[0].get("route") if cands else "") or ""
    if re.search(r"hr|合规|法律|劳动|解雇|签证|骚扰|工时|监管|用工|税务|policy|sop|操作手册|落地手册|playbook", text):
        return "playbook"
    if re.search(r"课程|教学|老师|教师|学习|培训|讲义|teaching|learner", text):
        return "teaching"
    if re.search(r"专家|人物|心智模型|决策启发|创始人|访谈|persona|expert", text):
        return "expert_person"
    if re.search(r"代码库|仓库蒸馏|repo-to-skill|github.*skill|capability famil", text):
        return "code_repo"
    if re.search(r"书籍|读书|长文|播客|视频|book|podcast", text):
        return "longform_book"
    if re.search(r"agent|harness|代码|编程|教程|开发|api|mcp|工具|sdk|stream|sse", text) or route in ("A", "B"):
        if re.search(r"agent|harness|代码|编程|教程|开发|api|mcp|工具|sdk|stream|sse", text):
            return "technical_tutorial"
        return "playbook"
    return "general"


def asset_distillability(asset):
    kind = str(asset.get("kind") or "other").lower()
    summary = str(asset.get("summary") or "").strip()
    if kind in L1_KINDS and summary:
        return "L1"
    return "L2"


def primary_candidate(spec):
    cs = spec.get("skill_candidates") or []
    if not cs:
        return None
    rank = {"A": 0, "B": 1, "C": 2, "E": 3, "F": 4, "D": 5}
    return sorted(cs, key=lambda c: (rank.get(str(c.get("route")), 9),
                                     {"high": 0, "medium": 1, "low": 2}.get(str(c.get("confidence")), 3),
                                     str(c.get("suggested_name") or "")))[0]


def build_spec(spec):
    slug = str(spec.get("slug") or "")
    title = _slug_title(spec)
    one = str(spec.get("one_liner") or "").strip()
    raw_assets = spec.get("assets") or []
    assets = []
    for a in raw_assets:
        assets.append({
            "asset_id": str(a.get("asset_id") or ""),
            "title": str(a.get("title") or ""),
            "kind": str(a.get("kind") or "other"),
            "summary": str(a.get("summary") or ""),
            "distillability": asset_distillability(a),
            "evidence_refs": list(a.get("source_refs") or []),
            "rights_class": str(((a.get("rights") or {}).get("rights_class")) or "reference_rewrite_only"),
        })
    lvls = [a["distillability"] for a in assets]
    if not lvls:
        dist = "L3"
    elif all(x == "L1" for x in lvls):
        dist = "L1"
    else:
        dist = "L2"
    cand = primary_candidate(spec)
    cobj = None
    if cand:
        cobj = {
            "name": str(cand.get("suggested_name") or ""),
            "route": str(cand.get("route") or ""),
            "confidence": str(cand.get("confidence") or ""),
            "status": str(cand.get("status") or "candidate"),
            "stages": list(cand.get("stages") or []),
            "rationale": str(cand.get("rationale") or ""),
        }
    titles = [a["title"] for a in assets if a["title"]]
    steps = []
    if cobj and cobj.get("stages"):
        steps.append("阶段路线：" + " → ".join(cobj["stages"]))
    steps += ["%s：%s" % (a["title"], (a["summary"] or "")[:160]) for a in assets]
    if not steps:
        steps = ["按原文证据复核后再执行；当前仅保留方法论线索。"]
    tflags = ["完成标志：核对「%s」并留存证据" % a["title"]
              for a in assets if a["kind"] in ("checklist", "decision_rule", "template", "action_plan")]
    if not tflags:
        tflags = ["完成标志：逐项核对证据引用并写出可检查的交付物"]
    rflags = []
    if cobj and cobj.get("stages"):
        rflags.append("阶段接口：" + " → ".join(cobj["stages"]))
    rflags.append("复用接口：输入证据/场景 → 输出阶段手册、检查清单与完成标志")
    archetype = classify_archetype(spec)
    depth = "standard" if (cobj and cobj.get("route") in ("A", "B") and
                           cobj.get("confidence") in ("high", "medium")) else "quick"
    refs = []
    for a in assets:
        for r in a["evidence_refs"]:
            if r not in refs:
                refs.append(r)
    out = {
        "schema": SCHEMA,
        "slug": slug,
        "title": title,
        "one_liner": one,
        "archetype": archetype,
        "distillability": dist,
        "distill_depth": depth,
        "contract": {
            "C": (["适用场景：" + one] if one else ["适用场景：" + title]) + ["覆盖资产：" + "、".join(titles)],
            "pi": steps,
            "T": tflags,
            "R": rflags,
        },
        "assets": assets,
        "skill_candidate": cobj,
        "evidence_refs": refs,
        "rights_class": (assets[0]["rights_class"] if assets else "未判定"),
        "draft": True,
    }
    if archetype == "teaching":
        out["teaching_contract"] = {
            "diagnose": ["先问清学习目标、基础、每周可投入时间与一个真实应用场景，再做简短摸底"],
            "practice": ["围绕当前知识点给出 2 道可核对练习；按老师标准逐题点评并纠偏"] +
                        (["围绕资产练习：" + t for t in titles[:3]] if titles else []),
            "rubric": ["按观察点/判断规则/示范一致性评分；记录常见错误与改进点",
                       "原始老师材料与个人学习记录保持私有，不写回技能包"],
            "release": ["隔一段时间复测、换场景仍能应用，并能说出方法边界后才算学会"],
        }
    return out


def spec_files(root):
    return sorted((dd_dir(root) / "_reuse" / "_specs").glob("*.json"))


def cmd_build(args):
    root = Path(args.root).resolve()
    dd = dd_dir(root)
    outdir = dd / "_methodology"
    outdir.mkdir(parents=True, exist_ok=True)
    total = 0
    for p in spec_files(root):
        spec = load_json(p) or {}
        if not isinstance(spec, dict) or not spec.get("slug"):
            continue
        m = build_spec(spec)
        dump_json(outdir / (m["slug"] + ".json"), m)
        total += 1
    index = {}
    docs = [load_json(p) or {} for p in sorted(outdir.glob("*.json")) if p.name != "clusters.json"]
    for m in docs:
        if m.get("schema") != SCHEMA:
            continue
        index[m["slug"]] = {k: m.get(k) for k in
                            ("slug", "title", "archetype", "distillability", "distill_depth",
                             "skill_candidate", "rights_class")}
    idx = {
        "schema": "dd_methodology_index_v1",
        "generated_at": now(),
        "counts": {
            "total": len(index),
            "complete_contract": sum(1 for m in docs if _contract_complete(m)),
            "by_archetype": dict(Counter(m.get("archetype") for m in docs)),
            "by_distillability": dict(Counter(m.get("distillability") for m in docs)),
            "by_depth": dict(Counter(m.get("distill_depth") for m in docs)),
        },
        "items": list(index.values()),
    }
    dump_json(dd / "_data" / "_methodology_index.json", idx)
    md = ["# 方法论契约索引（_METHODOLOGY_INDEX）", "",
          "- 总数：**%d** ｜ 契约完整：**%d**" % (len(index), idx["counts"]["complete_contract"]),
          "- 原型分布：`%s`" % json.dumps(idx["counts"]["by_archetype"], ensure_ascii=False),
          "- 可蒸馏分级：`%s`" % json.dumps(idx["counts"]["by_distillability"], ensure_ascii=False), "",
          "| Slug | 原型 | 分级 | 深度 | Skill 候选 | 候选状态 |", "|---|---|---|---|---|---|"]
    for m in sorted(index.values(), key=lambda x: x["slug"]):
        c = m.get("skill_candidate") or {}
        md.append("| %s | %s | %s | %s | %s | %s |" % (
            m["slug"], m["archetype"], m["distillability"], m["distill_depth"],
            c.get("name") or "—", c.get("status") or "—"))
    (dd / "_METHODOLOGY_INDEX.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    out = {"schema": "dd_methodology_build_v1", "total": len(index),
           "counts": idx["counts"], "outdir": str(outdir)}
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print("methodology build: total=%d complete_contract=%d" %
              (len(index), idx["counts"]["complete_contract"]))
    return 0


def _contract_complete(m):
    c = m.get("contract") or {}
    return all(isinstance(c.get(k), list) and len(c.get(k)) > 0 for k in ("C", "pi", "T", "R"))


def validate_spec(m):
    issues = []
    if m.get("schema") != SCHEMA:
        issues.append("schema != %s" % SCHEMA)
    if m.get("archetype") not in ARCHETYPES:
        issues.append("invalid archetype: %s" % m.get("archetype"))
    if m.get("distillability") not in L_LEVELS:
        issues.append("invalid distillability: %s" % m.get("distillability"))
    if m.get("distill_depth") not in DEPTHS:
        issues.append("invalid distill_depth: %s" % m.get("distill_depth"))
    c = m.get("contract") or {}
    for k in ("C", "pi", "T", "R"):
        if not isinstance(c.get(k), list) or not c.get(k):
            issues.append("contract.%s is empty" % k)
    for a in m.get("assets") or []:
        if a.get("distillability") not in L_LEVELS:
            issues.append("asset %s invalid distillability" % a.get("asset_id"))
        if not a.get("evidence_refs"):
            issues.append("asset %s missing evidence_refs" % a.get("asset_id"))
    if m.get("archetype") == "teaching":
        tc = m.get("teaching_contract") or {}
        for k in ("diagnose", "practice", "rubric", "release"):
            if not isinstance(tc.get(k), list) or not tc.get(k):
                issues.append("teaching_contract.%s is empty" % k)
    if not m.get("evidence_refs") and m.get("assets"):
        issues.append("methodology evidence_refs empty")
    if not m.get("rights_class"):
        issues.append("rights_class empty")
    return issues


def cmd_check(args):
    root = Path(args.root).resolve()
    findings = []
    files = [p for p in sorted((dd_dir(root) / "_methodology").glob("*.json")) if p.name != "clusters.json"]
    docs = [load_json(p) or {} for p in files]
    for p, m in zip(files, docs):
        for issue in validate_spec(m):
            findings.append({"file": p.name, "slug": m.get("slug"), "issue": issue})
    out = {"schema": "dd_methodology_check_v1", "all_pass": not findings,
           "total": len(docs), "findings": findings}
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print("methodology check: %d findings across %d specs" % (len(findings), len(docs)))
    return 0 if not findings else 1


def cmd_component_check(args):
    root = Path(args.root).resolve()
    p = dd_dir(root) / "_meta" / "component_scorecard.json"
    doc = load_json(p) or {}
    findings = []
    if not doc:
        findings.append("missing component_scorecard.json")
    if doc.get("schema") != "dd_component_scorecard_v1":
        findings.append("schema != dd_component_scorecard_v1")
    w = doc.get("weights") or {}
    required_w = ("output_quality", "reusability", "token_cost", "evolution", "engineering", "integration")
    if any(k not in w for k in required_w):
        findings.append("missing weight keys")
    if all(isinstance(w.get(k), (int, float)) for k in required_w) and sum(w[k] for k in required_w) != 100:
        findings.append("weights must sum to 100")
    comps = doc.get("components") or []
    if not comps:
        findings.append("no components")
    allowed_adopt = {"adopt", "adapt", "vendor", "design_only", "reject"}
    for c in comps:
        cid = c.get("id") or "?"
        for k in ("id", "repo", "commit", "license", "license_file_verified", "adoption", "scores", "rationale"):
            if k not in c:
                findings.append("%s missing %s" % (cid, k))
        if not isinstance(c.get("license_file_verified"), bool):
            findings.append("%s license_file_verified must be bool" % cid)
        if c.get("adoption") not in allowed_adopt:
            findings.append("%s invalid adoption" % cid)
        if c.get("adoption") in ("adopt", "adapt", "vendor") and c.get("license_file_verified") is not True:
            findings.append("%s adoption requires verified LICENSE file" % cid)
    out = {"schema": "dd_component_check_v1", "all_pass": not findings,
           "components": len(comps), "findings": findings}
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print("component scorecard check: %d findings" % len(findings))
    return 0 if not findings else 1


def cmd_evidence(args):
    root = Path(args.root).resolve()
    dd = dd_dir(root)
    outdir = dd / "_methodology"
    outdir.mkdir(parents=True, exist_ok=True)
    dbp = outdir / "evidence.db"
    if dbp.exists():
        dbp.unlink()
    con = sqlite3.connect(str(dbp))
    con.execute("CREATE TABLE evidence (id INTEGER PRIMARY KEY AUTOINCREMENT, slug TEXT, asset_id TEXT, "
                "title TEXT, summary TEXT, refs TEXT)")
    rows = 0
    docs = [load_json(p) or {} for p in sorted(outdir.glob("*.json"))]
    for m in docs:
        if m.get("schema") != SCHEMA:
            continue
        assets = m.get("assets") or []
        if not assets:
            con.execute("INSERT INTO evidence(slug,asset_id,title,summary,refs) VALUES(?,?,?,?,?)",
                        (m.get("slug"), "META", m.get("title") or "", m.get("one_liner") or "",
                         json.dumps(m.get("evidence_refs") or [], ensure_ascii=False)))
            rows += 1
        for a in assets:
            con.execute("INSERT INTO evidence(slug,asset_id,title,summary,refs) VALUES(?,?,?,?,?)",
                        (m.get("slug"), a.get("asset_id") or "", a.get("title") or "",
                         a.get("summary") or "", json.dumps(a.get("evidence_refs") or [], ensure_ascii=False)))
            rows += 1
    con.commit()
    con.close()
    clusters = build_clusters(docs)
    dump_json(outdir / "clusters.json", {"schema": "dd_evidence_clusters_v1",
                                         "generated_at": now(), "clusters": clusters})
    out = {"schema": "dd_evidence_store_v1", "db": str(dbp), "rows": rows, "clusters": len(clusters)}
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print("evidence store: rows=%d clusters=%d" % (rows, len(clusters)))
    return 0


def _tokens(text):
    text = text.lower()
    words = set(re.findall(r"[a-z][a-z0-9_+-]{1,}", text))
    cjk = re.findall(r"[\u4e00-\u9fff]+", text)
    grams = set()
    for run in cjk:
        for i in range(len(run) - 1):
            grams.add(run[i:i + 2])
    return words | grams


def build_clusters(docs):
    """Deterministic lightweight clusters from title+one_liner token overlap (no external embedding)."""
    valid = [m for m in docs if m.get("schema") == SCHEMA and m.get("slug")]
    toks = {m["slug"]: _tokens((m.get("title") or "") + " " + (m.get("one_liner") or "")) for m in valid}
    slugs = sorted(toks)
    parent = {s: s for s in slugs}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra
    for i, a in enumerate(slugs):
        for b in slugs[i + 1:]:
            if not toks[a] or not toks[b]:
                continue
            inter = len(toks[a] & toks[b])
            if inter >= 3 and inter / float(len(toks[a] | toks[b])) >= 0.18:
                union(a, b)
    groups = defaultdict(list)
    for s in slugs:
        groups[find(s)].append(s)
    return [{"members": sorted(v), "shared_terms": sorted(set.intersection(*[toks[x] for x in v]))[:12]}
            for v in sorted(groups.values(), key=lambda x: (-len(x), x[0])) if len(v) >= 2]


def cmd_query(args):
    root = Path(args.root).resolve()
    dbp = dd_dir(root) / "_methodology" / "evidence.db"
    if not dbp.exists():
        sys.stderr.write("evidence.db missing; run methodology_layer.py evidence\n")
        return 2
    q = (args.q or "").strip()
    terms = [t for t in re.split(r"\s+", q) if t]
    con = sqlite3.connect(str(dbp))
    con.row_factory = sqlite3.Row
    hits = []
    if terms:
        clauses, vals = [], []
        for t in terms[:5]:
            clauses.append("(title LIKE ? OR summary LIKE ?)")
            vals += ["%" + t + "%", "%" + t + "%"]
        sql = "SELECT slug,asset_id,title,summary,refs FROM evidence WHERE " + " OR ".join(clauses)
        rows = con.execute(sql, vals).fetchall()
        for r in rows:
            title = r["title"] or ""
            summary = r["summary"] or ""
            score = sum((3 if t in title else 0) + (1 if t in summary else 0) for t in terms)
            if score:
                hits.append((score, dict(r)))
        hits.sort(key=lambda x: (-x[0], x[1]["slug"], x[1]["asset_id"]))
    con.close()
    out = {"schema": "dd_evidence_query_v1", "query": q, "hits": [h[1] for h in hits[:args.top]]}
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        for h in out["hits"]:
            print("%s | %s | %s" % (h.get("slug"), h.get("asset_id"), h.get("title")))
    return 0


def _queue_entries(root):
    dd = dd_dir(root)
    docs = [load_json(p) or {} for p in sorted((dd / "_methodology").glob("*.json"))]
    entries = []
    for m in docs:
        if m.get("schema") != SCHEMA:
            continue
        cand = m.get("skill_candidate")
        complete = _contract_complete(m)
        base = {"slug": m.get("slug"), "name": (cand or {}).get("name"),
                "route": (cand or {}).get("route"), "confidence": (cand or {}).get("confidence"),
                "archetype": m.get("archetype"), "distillability": m.get("distillability"),
                "distill_depth": m.get("distill_depth"), "contract_complete": complete}
        if not cand:
            entries.append(dict(base, bucket="reject", reason="no skill candidate")); continue
        st = str(cand.get("status") or "candidate")
        ev = dd / "_skills" / "_evidence" / str(cand.get("name") or "") / "verification_v2.json"
        v2 = load_json(ev) if ev.exists() else None
        if st in ("verified", "auto_verified", "human_approved") or (v2 and (v2 or {}).get("status") in
                                                                     ("auto_verified", "human_approved", "auto_verified_legacy", "verified")):
            entries.append(dict(base, bucket="verified", reason="verified/ledger approved")); continue
        if st == "rejected":
            entries.append(dict(base, bucket="reject", reason="candidate rejected")); continue
        route = str(cand.get("route") or "")
        conf = str(cand.get("confidence") or "")
        if route in ("A", "B") and conf in ("high", "medium") and complete:
            entries.append(dict(base, bucket="priority", reason="A/B + medium/high + complete C/pi/T/R"))
        elif route in ("A", "B"):
            entries.append(dict(base, bucket="backlog", reason="A/B but confidence/contract incomplete"))
        else:
            entries.append(dict(base, bucket="concept_only", reason="route C/E/F/D: concept/insight only"))
    entries.sort(key=lambda e: (e.get("slug") or "", e.get("name") or ""))
    return entries


def cmd_queue(args):
    root = Path(args.root).resolve()
    dd = dd_dir(root)
    entries = _queue_entries(root)
    buckets = {b: [e for e in entries if e["bucket"] == b] for b in
               ("priority", "backlog", "concept_only", "reject", "verified")}
    out = {
        "schema": "dd_skill_queue_v1",
        "generated_at": now(),
        "counts": {k: len(v) for k, v in buckets.items()},
        "priority": buckets["priority"], "backlog": buckets["backlog"],
        "concept_only": buckets["concept_only"], "reject": buckets["reject"],
        "verified": buckets["verified"],
    }
    dump_json(dd / "_skills" / "_queue.json", out)
    md = ["# Skill 候选队列（_SKILL_QUEUE）", "",
          "- 生成：`%s`" % out["generated_at"],
          "- 计数：`%s`" % json.dumps(out["counts"], ensure_ascii=False), "",
          "## priority", "", "| name | slug | route | confidence | archetype |", "|---|---|---|---|---|"]
    for e in buckets["priority"]:
        md.append("| %s | %s | %s | %s | %s |" % (e.get("name"), e.get("slug"), e.get("route"),
                                                   e.get("confidence"), e.get("archetype")))
    md += ["", "## concept_only（仅保留方法资产，不进入 Skill 蒸馏）", ""]
    md += ["- `%s` `%s`" % (e.get("name"), e.get("route")) for e in buckets["concept_only"][:100]]
    (dd / "_SKILL_QUEUE.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    if args.json:
        print(json.dumps({"schema": out["schema"], "counts": out["counts"],
                          "priority": [e["name"] for e in buckets["priority"]]}, ensure_ascii=False, indent=1))
    else:
        print("skill queue: %s" % out["counts"])
    return 0


def cmd_benchmark_init(args):
    root = Path(args.root).resolve()
    dd = dd_dir(root)
    entries = _queue_entries(root)
    size = int(args.size)
    n_pos = size // 2
    n_neg = size - n_pos
    rank = {"A": 0, "B": 1}
    conf_rank = {"high": 0, "medium": 1, "low": 2}
    positives = [e for e in entries if e.get("bucket") in ("priority", "backlog", "verified")
                 and e.get("route") in ("A", "B")]
    positives.sort(key=lambda e: (rank.get(e.get("route"), 9), conf_rank.get(e.get("confidence"), 9),
                                  str(e.get("slug") or "")))
    pos = positives[:n_pos]
    pos_slugs = {e["slug"] for e in pos}
    negatives = [e for e in entries if e.get("slug") not in pos_slugs
                 and e.get("bucket") not in ("priority",)]
    negatives.sort(key=lambda e: hashlib.sha256(str(e.get("slug") or "").encode("utf-8")).hexdigest())
    neg = negatives[:n_neg]
    cases = []
    for e in pos + neg:
        cases.append({
            "id": "G%03d" % (len(cases) + 1),
            "slug": e.get("slug"), "name": e.get("name"),
            "label": "positive" if e in pos else "negative",
            "route": e.get("route"), "confidence": e.get("confidence"),
            "archetype": e.get("archetype"), "split": "train",
        })
    holdout_n = max(1, int(round(len(cases) * 0.2))) if len(cases) >= 2 else 0
    hold_pos_n = min(len(pos), max(1 if pos and holdout_n else 0,
                                    int(round(holdout_n * len(pos) / float(len(cases))))))
    hold_neg_n = min(len(neg), max(0, holdout_n - hold_pos_n))
    if hold_neg_n == 0 and neg and hold_pos_n > 1 and holdout_n >= 2:
        hold_pos_n -= 1
        hold_neg_n = 1
    hold_slugs = set()
    for group, k in ((pos, hold_pos_n), (neg, hold_neg_n)):
        picked = sorted(group, key=lambda e: hashlib.sha256(str(e.get("slug") or "").encode("utf-8")).hexdigest())[:k]
        hold_slugs |= {c["slug"] for c in picked}
    for c in cases:
        if c["slug"] in hold_slugs:
            c["split"] = "holdout"
    doc = {
        "schema": "dd_golden_benchmark_v2",
        "generated_at": now(),
        "size": len(cases),
        "label_basis": "provisional_auto",
        "human_review_status": "pending",
        "holdout_count": sum(1 for c in cases if c["split"] == "holdout"),
        "cases": cases,
    }
    dump_json(dd / "_meta" / "golden_benchmark_v2.json", doc)
    md = ["# Golden Benchmark v2（v0.4）", "",
          "- 样本：**%d**（positive %d / negative %d；holdout %d）" % (
              len(cases), sum(1 for c in cases if c["label"] == "positive"),
              sum(1 for c in cases if c["label"] == "negative"), doc["holdout_count"]),
          "- 标签依据：`provisional_auto`（待真实 reviewer 抽检）",
          "- 人工复核：`pending`", "", "| id | slug | label | split | route |", "|---|---|---|---|---|"]
    for c in cases:
        md.append("| %s | %s | %s | %s | %s |" % (c["id"], c["slug"], c["label"], c["split"], c["route"]))
    (dd / "_meta" / "golden_benchmark_v2.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    out = {"schema": "dd_golden_benchmark_init_v1", "size": len(cases),
           "positives": sum(1 for c in cases if c["label"] == "positive"),
           "negatives": sum(1 for c in cases if c["label"] == "negative"),
           "holdout": doc["holdout_count"]}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


def _queue_signature(entries):
    core = [{k: e.get(k) for k in ("slug", "name", "bucket", "route", "confidence")} for e in entries]
    return hashlib.sha256(json.dumps(core, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def cmd_benchmark_eval(args):
    root = Path(args.root).resolve()
    dd = dd_dir(root)
    bp = dd / "_meta" / "golden_benchmark_v2.json"
    b = load_json(bp)
    if not b:
        sys.stderr.write("missing golden_benchmark_v2.json; run benchmark-init\n")
        return 2
    runs = [_queue_entries(root) for _ in range(3)]
    sigs = [_queue_signature(x) for x in runs]
    consistency = round(len(set(sigs)) == 1 and 1.0 or 0.0, 4)
    by_name = {e.get("name"): e for e in runs[0]}
    cases = b.get("cases") or []

    accepted = ("priority", "verified")

    def metric(subset):
        pos = [c for c in subset if c.get("label") == "positive"]
        neg = [c for c in subset if c.get("label") == "negative"]
        pr = sum(1 for c in pos if (by_name.get(c.get("name"), {}).get("bucket") in accepted))
        fp = sum(1 for c in neg if (by_name.get(c.get("name"), {}).get("bucket") in accepted))
        return {"positive_n": len(pos), "negative_n": len(neg),
                "positive_recall": round(pr / float(len(pos)), 4) if pos else None,
                "false_priority": round(fp / float(len(neg)), 4) if neg else None}
    allm = metric(cases)
    hold = [c for c in cases if c.get("split") == "holdout"]
    holm = metric(hold)
    ok = bool(allm["positive_recall"] is not None and allm["positive_recall"] >= 0.8 and
              allm["false_priority"] is not None and allm["false_priority"] <= 0.10 and consistency == 1.0)
    out = {
        "schema": "dd_golden_benchmark_result_v1",
        "generated_at": now(),
        "pass": ok,
        "metrics": dict(allm, three_run_consistency=consistency,
                        holdout_positive_recall=holm["positive_recall"],
                        holdout_false_priority=holm["false_priority"],
                        holdout_n=len(hold)),
        "human_review_status": "pending",
        "label_basis": b.get("label_basis"),
    }
    dump_json(dd / "_meta" / "golden_benchmark_result.json", out)
    md = ["# Golden Benchmark v2 结果", "",
          "- 通过：**%s**" % str(ok).lower(),
          "- positive recall：**%s**；false priority：**%s**；三跑一致率：**%s**" % (
              out["metrics"]["positive_recall"], out["metrics"]["false_priority"], consistency),
          "- holdout：%d（positive recall=%s, false priority=%s）" % (
              len(hold), holm["positive_recall"], holm["false_priority"]),
          "- 人工核验：`pending`（自动结果不能替代真实 reviewer）"]
    (dd / "_meta" / "golden_benchmark_result.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="v0.4 methodology/evidence/queue/benchmark layer")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("build"); p.add_argument("--root", required=True); p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_build)
    p = sub.add_parser("check"); p.add_argument("--root", required=True); p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_check)
    p = sub.add_parser("component-check"); p.add_argument("--root", required=True); p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_component_check)
    p = sub.add_parser("evidence"); p.add_argument("--root", required=True); p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_evidence)
    p = sub.add_parser("query"); p.add_argument("--root", required=True); p.add_argument("--q", required=True)
    p.add_argument("--top", type=int, default=10); p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_query)
    p = sub.add_parser("queue"); p.add_argument("--root", required=True); p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_queue)
    p = sub.add_parser("benchmark-init"); p.add_argument("--root", required=True)
    p.add_argument("--size", type=int, default=60); p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_benchmark_init)
    p = sub.add_parser("benchmark-eval"); p.add_argument("--root", required=True); p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_benchmark_eval)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
