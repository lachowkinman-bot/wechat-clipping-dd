#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""reuse_build.py - render reuse asset cards (_reuse/<slug>.md) + _data/<slug>.reuse.json.

Full card: input reuse_spec_v5 JSON at _reuse/_specs/<slug>.json (LLM-authored per schema).
Rule stub: for items without a full spec, generated from zero-token prescreen (_data/_reuse_prescreen.json).

Markdown card structure (fixed six blocks A-F):
  first line: 复用评级 | 最佳可复用资产 | 代码许可证 | Skill 适配度 | 可组合对象
  A. 可复用方法论  B. 可落地代码/脚本/应用  C. Skill 蒸馏候选
  D. 可参考的设计架构/运行逻辑/行动规划  E. 互补组合与本体映射  F. 权利与证据缺口

Usage: python reuse_build.py --root <vault> [--slug <slug>] [--json]
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import dd_dir, dump_json, load_json, load_manifest, resolve_root  # noqa: E402

A_KINDS = {"methodology", "framework", "checklist", "decision_rule", "other"}
B_KINDS = {"code_repo", "code_snippet", "prompt", "template"}
D_KINDS = {"design_architecture", "operating_logic", "action_plan"}


def unique_items(man):
    return [it for it in man["items"] if it.get("status") != "skipped" and it.get("count_as_unique") is not False]


def _best_asset(spec):
    assets = spec.get("assets") or []
    if not assets:
        return "无"
    order = {"code_repo": 0, "template": 1, "prompt": 2, "code_snippet": 3, "methodology": 4, "framework": 5}
    a = sorted(assets, key=lambda x: (order.get(x.get("kind"), 9), x.get("asset_id", "")))[0]
    return "%s（%s）" % (a.get("title", ""), a.get("kind", ""))


def _license_summary(spec):
    assets = spec.get("assets") or []
    if not assets:
        return "无资产"
    classes = []
    for a in assets:
        r = a.get("rights") or {}
        rc = r.get("rights_class", "?")
        spdx = r.get("spdx")
        classes.append("%s%s" % (rc, ("/" + spdx) if spdx else ""))
    return "；".join(dict.fromkeys(classes))[:160]


def _skill_summary(spec):
    scs = spec.get("skill_candidates") or []
    if not scs:
        return "无候选"
    return "；".join("%s(%s,%s)" % (s.get("suggested_name"), s.get("route"), s.get("status")) for s in scs)[:160]


def _compose_summary(spec):
    rels = (spec.get("graph") or {}).get("relations") or []
    if rels:
        return "；".join("%s→%s" % (r.get("type"), str(r.get("target"))[:24]) for r in rels)[:160]
    ents = (spec.get("graph") or {}).get("entities") or []
    if ents:
        return "实体：" + "；".join(str(e.get("name"))[:24] for e in ents[:3])
    return "无"


def _asset_line(a):
    refs = ",".join(a.get("source_refs") or [])
    r = a.get("rights") or {}
    lic = " / ".join(x for x in (r.get("rights_class"), r.get("spdx"), r.get("license_evidence_url")) if x)
    extra = (" — " + a["artifact_path"]) if a.get("artifact_path") else ""
    return "- **%s** [%s] **%s** — %s（出处：%s；复用模式：%s；权利：%s）%s" % (
        a.get("asset_id", "?"), a.get("kind", "?"), a.get("title", ""), a.get("summary", ""),
        refs, a.get("reuse_mode", "?"), lic or "未判定", extra)


def render_full_card(spec, title):
    grade, one = spec.get("grade", "low"), spec.get("one_liner", "")
    first = "复用评级：%s | 最佳可复用资产：%s | 代码许可证：%s | Skill 适配度：%s | 可组合对象：%s" % (
        grade, _best_asset(spec), _license_summary(spec), _skill_summary(spec), _compose_summary(spec))
    L = ["# 复用资产卡：%s" % title, "", first, "",
         "> slug: `%s` ｜ source_sha: `%s` ｜ schema: reuse_spec_v5 ｜ reuse_version: %s" % (
             spec.get("slug", ""), spec.get("source_sha", ""), spec.get("reuse_version", "v5")), "",
         "**一句话**：%s" % one, ""]
    assets = spec.get("assets") or []
    for head, kinds in (("## A. 可复用方法论", A_KINDS), ("## B. 可落地代码/脚本/应用", B_KINDS),
                        ("## D. 可参考的设计架构/运行逻辑/行动规划", D_KINDS)):
        L.append(head)
        rows = [a for a in assets if a.get("kind") in kinds]
        if rows:
            L.extend(_asset_line(a) for a in rows)
        else:
            L.append("- （无）")
        L.append("")
    L.append("## C. Skill 蒸馏候选")
    scs = spec.get("skill_candidates") or []
    if scs:
        for s in scs:
            L.append("- route=%s / confidence=%s / name=`%s` / status=%s / stages=%s — %s%s" % (
                s.get("route"), s.get("confidence"), s.get("suggested_name"), s.get("status"),
                "→".join(s.get("stages") or []), s.get("rationale", ""),
                ("（artifact: %s）" % s.get("artifact_path")) if s.get("artifact_path") else ""))
    else:
        L.append("- （无候选）")
    L.append("")
    L.append("## E. 互补组合与本体映射")
    g = spec.get("graph") or {}
    ents = g.get("entities") or []
    rels = g.get("relations") or []
    if ents:
        for e in ents:
            L.append("- 实体：%s `%s`（refs: %s）" % (e.get("type"), e.get("name"), ",".join(e.get("source_refs") or [])))
    if rels:
        for r in rels:
            L.append("- 关系：**%s** → `%s`（evidence: %s）%s" % (
                r.get("type"), r.get("target"), ",".join(r.get("evidence_refs") or []),
                (" — " + r.get("rationale", "")) if r.get("rationale") else ""))
    if not ents and not rels:
        L.append("- （无图实体/关系）")
    L.append("")
    L.append("## F. 权利与证据缺口")
    for a in assets:
        r = a.get("rights") or {}
        L.append("- %s 权利：%s%s；复用模式：%s；义务：%s" % (
            a.get("asset_id"), r.get("rights_class"),
            ("（spdx=%s；evidence=%s）" % (r.get("spdx"), r.get("license_evidence_url"))) if r.get("license_evidence_url") or r.get("spdx") else "",
            a.get("reuse_mode"), "；".join(r.get("obligations") or []) or "无"))
    if not assets:
        L.append("- 无资产权利记录")
    blocked = spec.get("blocked_refs") or []
    if blocked:
        for b in blocked:
            L.append("- 证据缺口（blocked_ref）：%s" % b)
    else:
        L.append("- blocked_refs：无")
    L.append("")
    return "\n".join(L)


def render_stub_card(item, ps):
    slug = item["slug"]
    score = ps.get("score", 0.0)
    grade = ps.get("grade", "low")
    one = "规则 stub：pre-screen %.2f（%s），未触发 LLM 复用精读；如后续需要可升级为完整复用资产卡。" % (score, grade)
    first = "复用评级：%s | 最佳可复用资产：规则 stub（未 LLM 精读） | 代码许可证：未判定 | Skill 适配度：无候选 | 可组合对象：未评估" % grade
    sig = ps.get("signals") or {}
    L = ["# 复用资产卡（规则 stub）：%s" % (item.get("title") or slug), "", first, "",
         "> slug: `%s` ｜ source_sha: `%s` ｜ schema: reuse_stub_v1（prescreen-only stub）" % (slug, item.get("sha256", "")), "",
         "**一句话**：%s" % one, "",
         "- pre-screen：score=%s grade=%s；chars=%s；code_fences=%s；repo_links=%s；template_hits=%s；method_hits=%s" % (
             score, grade, sig.get("chars"), sig.get("code_fences"), sig.get("repo_links"),
             sig.get("template_hits"), len(sig.get("method_hits") or [])), "",
         "## A. 可复用方法论", "- 规则 stub：未达 high/medium 阈值，不调用 LLM。", "",
         "## B. 可落地代码/脚本/应用", "- 规则 stub：未评估。", "",
         "## C. Skill 蒸馏候选", "- 规则 stub：无候选。", "",
         "## D. 可参考的设计架构/运行逻辑/行动规划", "- 规则 stub：未评估。", "",
         "## E. 互补组合与本体映射", "- 规则 stub：未评估。", "",
         "## F. 权利与证据缺口", "- 规则 stub：权利未判定；证据缺口见 `_data/_reuse_prescreen.json` 信号。", ""]
    return "\n".join(L)


def build_one(root, item, ps):
    dd = dd_dir(root)
    slug = item["slug"]
    spec_p = dd / "_reuse" / "_specs" / (slug + ".json")
    if spec_p.exists():
        spec = load_json(spec_p)
        if not isinstance(spec, dict) or spec.get("schema") != "reuse_spec_v5":
            raise SystemExit("invalid reuse spec schema: %s" % spec_p)
        if spec.get("slug") != slug:
            raise SystemExit("reuse spec slug mismatch: %s" % spec_p)
        if spec.get("source_sha") != item.get("sha256"):
            raise SystemExit("reuse spec source_sha mismatch: %s" % spec_p)
        md = render_full_card(spec, item.get("title") or slug)
        dump_json(dd / "_data" / (slug + ".reuse.json"), spec)
        (dd / "_reuse" / (slug + ".md")).write_text(md, encoding="utf-8", newline="\n")
        return "full"
    stub = {"schema": "reuse_stub_v1", "slug": slug, "source_sha": item.get("sha256", ""),
            "grade": ps.get("grade", "low"), "one_liner": "规则 stub（zero-token prescreen %.2f/%s）" % (ps.get("score", 0.0), ps.get("grade", "low")),
            "stub": True, "prescreen_score": ps.get("score", 0.0), "signals": ps.get("signals", {}),
            "item_status": item.get("status")}
    md = render_stub_card(item, ps)
    dump_json(dd / "_data" / (slug + ".reuse.json"), stub)
    (dd / "_reuse" / (slug + ".md")).write_text(md, encoding="utf-8", newline="\n")
    return "stub"


def main(argv=None):
    ap = argparse.ArgumentParser(description="render reuse cards (full specs or prescreen stubs)")
    ap.add_argument("--root", default=None)
    ap.add_argument("--slug", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    root = resolve_root(args.root)
    dd = dd_dir(root)
    man = load_manifest(root)
    psd = load_json(dd / "_data" / "_reuse_prescreen.json")
    if not psd or not isinstance(psd.get("items"), list):
        raise SystemExit("missing _data/_reuse_prescreen.json; run reuse_prescreen.py first")
    ps_by = {r["slug"]: r for r in psd["items"]}
    (dd / "_reuse").mkdir(parents=True, exist_ok=True)
    (dd / "_reuse" / "_specs").mkdir(parents=True, exist_ok=True)
    items = unique_items(man)
    if args.slug:
        items = [it for it in items if it["slug"] == args.slug]
        if not items:
            raise SystemExit("slug not in unique source items: %s" % args.slug)
    counts = {"full": 0, "stub": 0}
    errs = []
    for it in items:
        try:
            counts[build_one(root, it, ps_by.get(it["slug"], {}))] += 1
        except SystemExit as e:
            errs.append("%s: %s" % (it["slug"], e))
    out = {"built": sum(counts.values()), "counts": counts, "errors": errs[:10], "n_errors": len(errs)}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if not errs else 1


if __name__ == "__main__":
    sys.exit(main())
