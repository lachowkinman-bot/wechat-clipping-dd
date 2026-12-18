#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""reuse_index.py - generate _REUSE_INDEX.md + _data/_reuse_index.json (recomputable).

Scans _data/*.reuse.json and _reuse/<slug>.md plus optional _data/<slug>.json (DD axes) and manifest.
Usage: python reuse_index.py --root <vault> [--json]
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import dd_dir, dump_json, load_json, load_manifest, resolve_root  # noqa: E402


def unique_items(man):
    return [it for it in man["items"] if it.get("status") != "skipped" and it.get("count_as_unique") is not False]


def compute_index(root):
    dd = dd_dir(root)
    man = load_manifest(root)
    items = unique_items(man)
    rows = []
    by_slug = {}
    for it in items:
        slug = it["slug"]
        by_slug[slug] = it
        rj = load_json(dd / "_data" / (slug + ".reuse.json"))
        md_p = dd / "_reuse" / (slug + ".md")
        ddj = load_json(dd / "_data" / (slug + ".json")) or {}
        axes = ddj.get("axes") or {}
        row = {"slug": slug, "title": it.get("title") or "", "dir": it.get("dir") or "", "status": it.get("status") or "",
               "reuse_grade": None, "card": "missing", "axes": {k: axes.get(k) for k in ("facts", "evidence", "intent")},
               "overall": ddj.get("overall"), "best_asset": "—", "direct_commercial_assets": 0,
               "skill": "—", "license": "—", "relations": 0, "best_code_link": "—", "md_exists": md_p.exists()}
        if isinstance(rj, dict):
            if rj.get("schema") == "reuse_spec_v5":
                row["card"] = "full"
                row["reuse_grade"] = rj.get("grade")
                assets = rj.get("assets") or []
                if assets:
                    a0 = sorted(assets, key=lambda x: ({"code_repo": 0, "template": 1, "prompt": 2, "code_snippet": 3,
                                                        "methodology": 4, "framework": 5}.get(x.get("kind"), 9), x.get("asset_id", "")))[0]
                    row["best_asset"] = "%s[%s]" % (a0.get("title", ""), a0.get("kind", ""))
                dc = 0
                for a in assets:
                    r = a.get("rights") or {}
                    if r.get("rights_class") == "direct_commercial_ok" and a.get("reuse_mode") in ("direct", "adapt"):
                        dc += 1
                    if row["best_code_link"] == "—":
                        for ref in (a.get("source_refs") or []):
                            if str(ref).startswith("http") and a.get("kind") in ("code_repo", "code_snippet", "template", "prompt"):
                                row["best_code_link"] = str(ref)[:160]
                                break
                row["direct_commercial_assets"] = dc
                lics = []
                for a in assets:
                    r = a.get("rights") or {}
                    s = r.get("spdx") or r.get("rights_class")
                    if s and s not in lics:
                        lics.append(str(s))
                row["license"] = "；".join(lics)[:120] or "未判定"
                scs = rj.get("skill_candidates") or []
                if scs:
                    row["skill"] = "；".join("%s(%s,%s)" % (s.get("suggested_name"), s.get("route"), s.get("status")) for s in scs)[:120]
                rels = (rj.get("graph") or {}).get("relations") or []
                row["relations"] = len(rels)
            elif rj.get("schema") == "reuse_stub_v1":
                row["card"] = "stub"
                row["reuse_grade"] = rj.get("grade")
                row["license"] = "未判定（stub）"
        rows.append(row)
    counts = {"total": len(rows),
              "full": sum(1 for r in rows if r["card"] == "full"),
              "stub": sum(1 for r in rows if r["card"] == "stub"),
              "missing": sum(1 for r in rows if r["card"] == "missing"),
              "by_grade": {}, "by_card_grade": {}}
    for r in rows:
        g = r["reuse_grade"] or "none"
        counts["by_grade"][g] = counts["by_grade"].get(g, 0) + 1
        k = "%s:%s" % (r["card"], g)
        counts["by_card_grade"][k] = counts["by_card_grade"].get(k, 0) + 1
    return {"schema": "dd_reuse_index_v1", "counts": counts, "rows": rows}


def render_md(idx):
    c = idx["counts"]
    L = ["# 复用资产看板（_REUSE_INDEX）", "",
         "> 由 `reuse_index.py` 从 `_data/*.reuse.json` + `_reuse/*.md` + manifest 复算生成；不要手改。",
         "", "## 统计", "",
         "- 唯一源文章：**%d**" % c["total"],
         "- 完整复用资产卡（full）：**%d** ｜ 规则 stub：**%d** ｜ 缺失：**%d**" % (c["full"], c["stub"], c["missing"]),
         "- 复用评级分布：`%s`" % json.dumps(c["by_grade"], ensure_ascii=False),
         "- 卡类型×评级：`%s`" % json.dumps(c["by_card_grade"], ensure_ascii=False),
         "", "> 筛选提示：按 `复用评级` / `卡类型` / `复用状态` / `Skill 状态` 搜索本文表格；计数以 `_data/_reuse_index.json` 为准。", "",
         "## 全部唯一源文章（%d）" % c["total"], "",
         "| 标题 | 路径 | 状态 | DD 三轴(f/e/i) | 整体 | 复用评级 | 卡 | 最佳可复用资产 | 可直接商用资产 | Skill 适配度/状态 | 许可证状态 | 互补/矛盾关系数 | 最佳代码链接 |",
         "|---|---|---|---|---|---|---|---|---:|---|---|---:|---|---|"]

    def esc(x):
        return str(x if x is not None else "—").replace("|", "\\|").replace("\n", " ")[:200]

    for r in idx["rows"]:
        ax = r.get("axes") or {}
        axt = "%s/%s/%s" % (ax.get("facts", "-"), ax.get("evidence", "-"), ax.get("intent", "-"))
        link = "_reuse/%s.md" % r["slug"]
        L.append("| %s | [%s](%s) | %s | %s | %s | %s | %s | %s | %d | %s | %s | %d | %s |" % (
            esc(r["title"] or r["slug"]), esc(r["status"]), esc(link), esc(r["status"]), esc(axt), esc(r["overall"]),
            esc(r["reuse_grade"]), esc(r["card"]), esc(r["best_asset"]), r["direct_commercial_assets"],
            esc(r["skill"]), esc(r["license"]), r["relations"], esc(r["best_code_link"])))
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="build _REUSE_INDEX.md + _data/_reuse_index.json")
    ap.add_argument("--root", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    root = resolve_root(args.root)
    dd = dd_dir(root)
    idx = compute_index(root)
    (dd / "_REUSE_INDEX.md").write_text(render_md(idx), encoding="utf-8", newline="\n")
    dump_json(dd / "_data" / "_reuse_index.json", idx)
    print(json.dumps({"counts": idx["counts"], "rows": len(idx["rows"])}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
