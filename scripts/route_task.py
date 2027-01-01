#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic task tier router (T0–T3) for wechat-clipping-dd.

Usage:
  python scripts/route_task.py --task triage --json
  python scripts/route_task.py --task single --body-chars 28000 --risk high --json
  python scripts/route_task.py --task batch --tier T1 --json   # reports mismatch

Tiers change depth/call budget only. No tier may skip evidence checks,
blocked binding or gate.
"""
import argparse
import json
import sys

SCHEMA = "dd_task_route_v1"
T0_TASKS = {"triage", "dedup", "status", "next", "checkpoint", "reuse_index", "reuse_prescreen",
            "graph_build", "handoff", "workflow_audit", "env_probe", "route_task", "list",
            "reuse_eval", "graph_eval", "spec_lint", "baseline_check"}
T3_TASKS = {"batch", "full-queue", "close", "batch_close", "resume"}
T1_TASKS = {"single", "prepare", "probe", "extract", "seed", "pack", "evidence", "spec"}

RECIPES = {
    "T0": ["run deterministic script", "record JSON/MD output", "no LLM call", "on failure checkpoint + report"],
    "T1": ["article_pack + evidence_registry", "dd_spec_v5 <=8192B + reuse_spec_v5", "spec_lint", "build_report", "gate", "note", "reuse_build"],
    "T2": ["article_pack slices (--slice/--para)", "probe every external link + evidence registry", "cross-check at least 3 channels when available", "dd_spec_v5 with explicit blocked items", "isolated review sample", "gate"],
    "T3": ["batch plan (5 explicit slugs)", "prepare/probe/extract/seed", "dual spec + spec_lint", "gate/note/reuse_build", "cost ledger per batch", "batch_close", "baseline/handoff", "workflow_audit"],
}
BUDGET = {
    "T0": {"llm_calls": 0, "llm_output_bytes": 0, "dd_spec_bytes": 0},
    "T1": {"llm_calls": 1, "llm_output_bytes": 8192, "dd_spec_bytes": 8192},
    "T2": {"llm_calls": 2, "llm_output_bytes": 16384, "dd_spec_bytes": 8192},
    "T3": {"llm_calls": 40, "llm_output_bytes": 60000, "dd_spec_bytes": 8192},
}


SKILL_DEPTH_TIERS = {"quick": "T1", "standard": "T2", "deep": "T3"}


def route(task, tier=None, body_chars=0, risk="normal", long_form=False, platform="wechat", skill_depth=None):
    task = (task or "").strip().lower()
    if skill_depth:
        if skill_depth not in SKILL_DEPTH_TIERS:
            raise ValueError("invalid skill_depth: %s" % skill_depth)
        auto = SKILL_DEPTH_TIERS[skill_depth]
        why = "skill distillation depth %s maps to %s budget" % (skill_depth, auto)
    elif task in T0_TASKS:
        auto = "T0"
        why = "mechanical/deterministic task: pure script, LLM=0"
    elif task in T3_TASKS:
        auto = "T3"
        why = "batch/full-queue operation: serial close + audit/baseline/handoff"
    else:
        if long_form or body_chars > 20000 or risk == "high" or platform == "x":
            auto = "T2"
            why = "long-form/high-risk or non-WeChat shell candidate: sliced pack + isolated review"
        else:
            auto = "T1"
            why = "regular single article: compact v5 flow"
    res = {"schema": SCHEMA, "task": task, "auto_tier": auto, "selected_tier": tier or auto,
           "skill_depth": skill_depth,
           "mismatch": bool(tier and tier != auto),
           "mismatch_reason": ("selected %s differs from auto %s: %s" % (tier, auto, why)) if tier and tier != auto else None,
           "llm_required": auto != "T0", "recipe": RECIPES[auto], "budget": BUDGET[auto],
           "guardrails": ["never skip evidence/blocked binding/gate", "budget exhaustion => checkpoint/deferred",
                          "basis=proxy unless real usage is available",
                          "excluded X directory zero-access; gate/blocked rules unchanged"],
           "rationale": why}
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="Deterministic task tier router")
    ap.add_argument("--task", required=True)
    ap.add_argument("--tier", choices=["T0", "T1", "T2", "T3"], default=None)
    ap.add_argument("--body-chars", type=int, default=0)
    ap.add_argument("--risk", choices=["low", "normal", "high"], default="normal")
    ap.add_argument("--long-form", action="store_true")
    ap.add_argument("--platform", default="wechat")
    ap.add_argument("--skill-depth", choices=["quick", "standard", "deep"], default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    r = route(args.task, args.tier, args.body_chars, args.risk, args.long_form, args.platform, args.skill_depth)
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        print("%s -> %s (llm=%s, mismatch=%s)" % (r["task"], r["selected_tier"], r["llm_required"], r["mismatch"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
