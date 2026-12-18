#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""reuse_prescreen.py - zero-token prescreen of all unique source articles (v5 reuse layer).

Reads manifest + local clipping text only (never X, never network, never LLM). Deterministic.
Score 0..1 with signals; grade thresholds come from workflow_config.json -> reuse_backfill_rule.potential_thresholds
(high 0.7 / medium 0.4 initial).

Outputs:
  _DD_Reports/_reuse/_prescreen.jsonl   (one JSON per unique source article)
  _DD_Reports/_data/_reuse_prescreen.json (same items + summary counts)

Usage: python reuse_prescreen.py --root <vault> [--json]
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import dd_dir, load_json, load_manifest, read_source, resolve_root  # noqa: E402

METHOD_KW = ["方法论", "框架", "步骤", "流程", "清单", "checklist", "模板", "prompt", "提示词", "原则", "规则", "标准",
             "指标", "决策", "诊断", "playbook", "sop", "工作流", "workflow", "系统", "架构", "教程", "指南",
             "how to", "方法", "模型", "机制", "策略", "打法"]
TEMPLATE_KW = ["模板", "清单", "评分表", "打分表", "rubric", "checklist", "话术", "表格", "问卷", "示例", "案例"]
CODE_KW = ["```", "git clone", "pip install", "npm install", "api", "sdk", "开源", "open source", "github",
           "代码", "脚本", "python", "javascript", "node", "cli"]
REPO_HOSTS = ("github.com", "gitlab.com", "arxiv.org", "huggingface.co", "npmjs.com", "pypi.org")


def unique_items(man):
    return [it for it in man["items"] if it.get("status") != "skipped" and it.get("count_as_unique") is not False]


def prescreen_item(root, item, thresholds):
    slug = item["slug"]
    rec = {"slug": slug, "title": item.get("title") or "", "path": item.get("path") or "",
           "status": item.get("status"), "source_sha": item.get("sha256") or ""}
    if any(part.lower() == "x" for part in Path(str(item.get("path") or "")).parts):
        raise RuntimeError("refusing excluded X path in manifest: %s" % item.get("path"))
    try:
        text = read_source(root, item)
    except Exception as e:  # noqa: BLE001
        rec.update({"score": 0.0, "grade": "none", "error": "%s: %s" % (type(e).__name__, str(e)[:120])})
        return rec
    low = text.lower()
    chars = len(text)
    links = item.get("links") or []
    fences = sum(1 for ln in text.splitlines() if ln.strip().startswith("```") or ln.strip().startswith("~~~")) // 2
    headings = sum(1 for ln in text.splitlines() if re.match(r"^#{1,6}\s+", ln))
    table_rows = sum(1 for ln in text.splitlines() if re.match(r"^\s*\|.*\|\s*$", ln))
    numbers = len(re.findall(r"\d+(?:[.,]\d+)?%?", text))
    method_hits = sorted({kw for kw in METHOD_KW if kw in low})
    template_hits = sorted({kw for kw in TEMPLATE_KW if kw in low})
    code_hits = sorted({kw for kw in CODE_KW if kw in low})
    repo_links = [u for u in links if any(h in u.lower() for h in REPO_HOSTS)]
    score = 0.0
    score += min(0.15, chars / 30000.0 * 0.15)
    score += min(0.25, len(method_hits) / 8.0 * 0.25)
    score += min(0.15, fences / 3.0 * 0.15)
    score += min(0.15, len(repo_links) / 2.0 * 0.15)
    score += min(0.10, len(template_hits) / 4.0 * 0.10)
    score += 0.07 if headings >= 4 else 0.0
    score += 0.05 if table_rows >= 4 else 0.0
    score += min(0.08, numbers / 80.0 * 0.08)
    score = round(min(1.0, score), 4)
    if score >= thresholds["high"]:
        grade = "high"
    elif score >= thresholds["medium"]:
        grade = "medium"
    else:
        grade = "low"
    rec.update({
        "score": score, "grade": grade,
        "signals": {"chars": chars, "links": len(links), "code_fences": fences, "headings": headings,
                    "table_rows": table_rows, "numbers": numbers, "method_hits": method_hits[:12],
                    "template_hits": template_hits[:8], "code_hits": code_hits[:8],
                    "repo_links": len(repo_links)},
        "stub_reason": "zero-token prescreen grade=%s score=%.2f < medium(%.2f); LLM card not requested" % (
            grade, score, thresholds["medium"]) if grade == "low" else "eligible for full reuse card",
    })
    return rec


def main(argv=None):
    ap = argparse.ArgumentParser(description="zero-token reuse prescreen (unique source articles)")
    ap.add_argument("--root", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    root = resolve_root(args.root)
    dd = dd_dir(root)
    man = load_manifest(root)
    cfg = load_json(dd / "_meta" / "workflow_config.json", {}) or {}
    thresholds = (cfg.get("reuse_backfill_rule") or {}).get("potential_thresholds") or {"high": 0.7, "medium": 0.4}
    items = unique_items(man)
    out = [prescreen_item(root, it, thresholds) for it in items]
    counts = {}
    for r in out:
        counts[r["grade"]] = counts.get(r["grade"], 0) + 1
    by_dir = {}
    for r in out:
        d = (r["path"].split("\\")[0] if "\\" in r["path"] else "root")
        by_dir.setdefault(d, {}).setdefault(r["grade"], 0)
        by_dir[d][r["grade"]] += 1
    summary = {"schema": "dd_reuse_prescreen_v1", "scope_unique": len(items), "thresholds": thresholds,
               "counts": counts, "by_dir": by_dir,
               "status_counts": {}, "done_grades": {}}
    for it, r in zip(items, out):
        st = it.get("status") or "?"
        summary["status_counts"][st] = summary["status_counts"].get(st, 0) + 1
        if st == "done":
            summary["done_grades"][r["grade"]] = summary["done_grades"].get(r["grade"], 0) + 1
    reuse = dd / "_reuse"
    reuse.mkdir(parents=True, exist_ok=True)
    with open(reuse / "_prescreen.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for r in out:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(dd / "_data" / "_reuse_prescreen.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump({"schema": "dd_reuse_prescreen_v1", "summary": summary, "items": out}, f, ensure_ascii=False, indent=1)
        f.write("\n")
    res = {"scope_unique": len(items), "counts": counts, "done_grades": summary["done_grades"],
           "by_dir": by_dir, "thresholds": thresholds}
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
