#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate a deliverable review packet without claiming third-party audit.

Usage: python scripts/review_packet.py --root <vault> [--json] [--output-dir DIR]

Writes <root>/_DD_Reports/_meta/review_packet.md and .json. The packet contains:
evidence index, reproduction commands, environment lock, deterministic self-review
(explicitly labelled as self-review, not independent audit), risk samples,
cross-review record (not_performed unless a real reviewer record exists) and
revision record. manual_review_status stays pending.
"""
import argparse
import datetime
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import dd_dir, load_json, resolve_root  # noqa: E402

SCHEMA = "dd_review_packet_v1"
SELF_LABEL = "自审（确定性）·未达独立审计强度"


def _read(p, n=12000):
    try:
        return Path(p).read_text(encoding="utf-8", errors="replace")[:n]
    except Exception:  # noqa: BLE001
        return ""


def _read_tail(p, n=60000):
    try:
        return Path(p).read_text(encoding="utf-8", errors="replace")[-n:]
    except Exception:  # noqa: BLE001
        return ""


def _manual_pending(dd):
    t = _read(dd / "_WORKFLOW_AUDIT.md")
    pending = bool(re.search(r"manual_review_status[^a-zA-Z]{1,6}pending", t))
    forged = bool(re.search(r"manual_review_status[^a-zA-Z]{1,6}(approved|signed|verified)", t))
    return pending, forged


def build(root, output_dir=None):
    root = Path(root).resolve()
    dd = dd_dir(root)
    meta = dd / "_meta"
    man = load_json(dd / "_manifest.json", {"items": []}) or {"items": []}
    items = man.get("items", [])
    done = [x for x in items if x.get("status") == "done"]
    unique = [x for x in items if x.get("status") != "skipped" and x.get("count_as_unique") is not False]
    uniq_done = [x for x in unique if x.get("status") == "done"]
    env = load_json(dd / "_work" / "env-report.json", None)
    env_status = "collected" if env else "NOT_COLLECTED (run scripts/env_probe.py --json)"
    pending, forged = _manual_pending(dd)

    # deterministic risk sample: degraded/B or blocked first, then latest 3 done
    samples = []
    for it in done:
        dpath = dd / "_data" / (it["slug"] + ".json")
        d = load_json(dpath, {}) if dpath.exists() else {}
        if d.get("degraded_level") == "B" or d.get("blocked_items"):
            samples.append({"slug": it["slug"], "reason": "degraded_B_or_blocked",
                            "degraded_level": d.get("degraded_level"),
                            "axes": d.get("axes"), "blocked_items": len(d.get("blocked_items") or [])})
        if len(samples) >= 3:
            break
    for it in done[-3:]:
        if it["slug"] not in [s["slug"] for s in samples]:
            dpath = dd / "_data" / (it["slug"] + ".json")
            d = load_json(dpath, {}) if dpath.exists() else {}
            samples.append({"slug": it["slug"], "reason": "recent_done",
                            "degraded_level": d.get("degraded_level"),
                            "axes": d.get("axes"), "blocked_items": len(d.get("blocked_items") or [])})

    checks = []
    def add(cid, name, ok, evidence):
        checks.append({"id": cid, "name": name, "ok": bool(ok), "evidence": str(evidence)[:300]})
    add("RP-01", "queue pending=0 and processing=0",
        man.get("remaining", man.get("counts", {}).get("pending_articles")) == 0 and not any(i.get("status") == "processing" for i in items),
        "counts=%s" % json.dumps(man.get("counts"), ensure_ascii=False))
    add("RP-02", "unique_done == unique_total", len(uniq_done) == len(unique) and bool(unique),
        "%d/%d" % (len(uniq_done), len(unique)))
    reports_missing = [x["slug"] for x in uniq_done if not (dd / (x["slug"] + ".dd.md")).exists()]
    data_missing = [x["slug"] for x in uniq_done if not (dd / "_data" / (x["slug"] + ".json")).exists()]
    add("RP-03", "reports and _data ledgers present for unique done", not reports_missing and not data_missing,
        "report_missing=%d data_missing=%d" % (len(reports_missing), len(data_missing)))
    add("RP-04", "manual_review_status honest pending (not forged)", pending and not forged,
        "pending=%s forged=%s" % (pending, forged))
    add("RP-05", "environment report collected", bool(env), env_status)
    add("RP-06", "handoff auto block present", (dd / "_HANDOFF.md").exists() and "auto" in _read(dd / "_HANDOFF.md").lower(),
        "_HANDOFF.md exists=%s" % (dd / "_HANDOFF.md").exists())
    self_pass = all(c["ok"] for c in checks)
    self_review = {"label": SELF_LABEL, "independent_audit": False, "passed": self_pass,
                   "confidence": "reduced_deterministic_self_review", "checks": checks}

    revision = []
    gl = _read_tail(meta / "goal_log.jsonl", 60000).splitlines()
    for line in gl[-5:]:
        try:
            j = json.loads(line)
            revision.append({"ts": j.get("ts"), "unit": j.get("unit"), "action": j.get("action")})
        except Exception:  # noqa: BLE001
            pass
    chl = _read(Path(__file__).resolve().parent.parent / "CHANGELOG.md", 2000).splitlines()
    version = _read(Path(__file__).resolve().parent.parent / "VERSION").strip()
    # token/cost report from proxy ledger; distinguish missing real-usage fields
    cost_rows = []
    for line in _read(meta / "reuse_cost_log.jsonl", 5_000_000).splitlines():
        if not line.strip():
            continue
        try:
            cost_rows.append(json.loads(line))
        except Exception:  # noqa: BLE001
            pass
    by_batch = {}
    for r in cost_rows:
        b = str(r.get("batch"))
        by_batch[b] = by_batch.get(b, 0) + int(r.get("llm_output_bytes") or 0)
    token_report = {
        "entries": len(cost_rows),
        "batches": len(by_batch),
        "total_llm_output_bytes": sum(int(r.get("llm_output_bytes") or 0) for r in cost_rows),
        "total_llm_calls": sum(int(r.get("llm_calls") or 0) for r in cost_rows),
        "max_batch_bytes": max(by_batch.values()) if by_batch else 0,
        "budget_per_batch_bytes": 60000,
        "budget_per_batch_calls": 40,
        "over_budget_batches": [b for b, v in by_batch.items() if v > 60000],
        "basis_counts": {k: sum(1 for r in cost_rows if r.get("basis") == k)
                         for k in sorted({r.get("basis") for r in cost_rows}) if k},
        "production_ledger_fields_note": "entries/batches/bytes/calls/basis_counts are the append-only production ledger (basis=proxy); measured golden benchmark fields are under golden_benchmark",
        "wall_seconds": "NOT_COLLECTED (null in proxy ledger)" if any(r.get("wall_seconds") is None for r in cost_rows) else "collected",
        "cache_hit_rate": "NOT_COLLECTED (ledger has no cache field)",
        "success_rate": "NOT_COLLECTED (ledger has no per-run success field)",
    }
    # Golden before/after benchmark (measured local run; no live LLM) -> token-report
    gb_path = meta / "golden_benchmark.json"
    golden = {"status": "NOT_COLLECTED (run golden_bench.py to write _DD_Reports/_meta/golden_benchmark.json)"}
    if gb_path.exists():
        try:
            gb = json.loads(_read(gb_path, 2_000_000))
            if not isinstance(gb, dict) or gb.get("schema") != "dd_golden_benchmark_v1":
                golden = {"status": "NOT_COLLECTED (golden_benchmark.json schema mismatch)"}
            else:
                def _slim_batch(b):
                    keys = ("wall_seconds_median", "wall_seconds_trials", "tool_calls", "llm_calls",
                            "cache_hits", "cache_total", "cache_hit_rate", "success_rate", "gate_pass",
                            "golden_llm_output_bytes", "mean_golden_bytes_per_article",
                            "artifact_output_bytes", "over_budget", "steps_ok", "steps_total")
                    return {k: (b or {}).get(k) for k in keys}
                gb_versions = {}
                for label, v in (gb.get("versions") or {}).items():
                    v = v or {}
                    gb_versions[label] = {
                        "reported_version": v.get("reported_version") or label,
                        "cold": _slim_batch(v.get("cold")),
                        "warm": _slim_batch(v.get("warm")),
                        "totals": _slim_batch(v.get("totals")),
                    }
                method = gb.get("methodology") or {}
                golden = {
                    "status": "collected",
                    "path": "_DD_Reports/_meta/golden_benchmark.json",
                    "schema": gb.get("schema"),
                    "generated_at": gb.get("generated_at"),
                    "basis": method.get("basis"),
                    "live_llm_invoked": method.get("live_llm_invoked"),
                    "llm_usage_basis": method.get("llm_usage_basis"),
                    "fixture": gb.get("fixture"),
                    "budget": gb.get("budget"),
                    "comparison": gb.get("comparison"),
                    "versions": gb_versions,
                    "verdict": (gb.get("comparison") or {}).get("verdict"),
                }
        except Exception as e:  # noqa: BLE001
            golden = {"status": "NOT_COLLECTED (unreadable golden_benchmark.json: %s)" % type(e).__name__}
    token_report["golden_benchmark"] = golden

    packet = {
        "schema": SCHEMA,
        "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "root": str(root),
        "skill_version": version,
        "queue": {"total": len(items), "done": len(done), "unique_total": len(unique),
                  "unique_done": len(uniq_done), "skipped": sum(1 for i in items if i.get("status") == "skipped"),
                  "pending": man.get("remaining"), "blocked": man.get("counts", {}).get("blocked", 0)},
        "evidence_index": {
            "manifest": "_DD_Reports/_manifest.json",
            "state": "_DD_Reports/_state.json",
            "reports_dir": "_DD_Reports/<slug>.dd.md",
            "data_dir": "_DD_Reports/_data/<slug>.json",
            "attempts_dir": "_DD_Reports/_attempts/<slug>.log",
            "reuse_index": "_DD_Reports/_REUSE_INDEX.md",
            "graph_dir": "_DD_Reports/_graph/",
            "audit": "_DD_Reports/_WORKFLOW_AUDIT.md",
            "handoff": "_DD_Reports/_HANDOFF.md",
            "cost_log": "_DD_Reports/_meta/reuse_cost_log.jsonl",
        },
        "repro_commands": [
            "python -I evals/run_evals.py",
            "python scripts/env_probe.py --root <vault> --json",
            "python scripts/dd_eval.py --root <vault> --json",
            "python scripts/workflow_audit.py --root <vault> --json",
            "python scripts/reuse_eval.py --root <vault> --json",
            "python scripts/graph_eval.py --root <vault> --json",
            "python scripts/baseline_v4.py --root <vault> --check --json",
            "python scripts/handoff_gen.py --root <vault> --check",
            "python scripts/goal_verify.py --root <vault> --json",
        ],
        "environment_lock": env or {"status": env_status},
        "token_report": token_report,
        "self_review": self_review,
        "risk_samples": samples if samples else [{"note": "NOT_COLLECTED (no done articles)"}],
        "cross_review": {"status": "not_performed",
                         "reason": "no independent reviewer/record configured; deterministic self-review only",
                         "independent_audit": False},
        "manual_review_status": "pending",
        "revision_record": revision,
        "recent_changelog": chl[:12],
    }
    pdir = Path(output_dir) if output_dir else meta
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "review_packet.json").write_text(json.dumps(packet, ensure_ascii=False, indent=1) + "\n",
                                              encoding="utf-8", newline="\n")
    md = []
    md.append("# Review Packet（%s）\n" % version)
    md.append("- 生成时间：%s" % packet["generated_at"])
    md.append("- 队列：%s" % json.dumps(packet["queue"], ensure_ascii=False))
    md.append("- 自审结论：**%s**；标签：**%s**（独立审计：否）" % ("PASS" if self_pass else "FAIL", SELF_LABEL))
    md.append("- 人工签核：manual_review_status 保持 **pending**\n")
    md.append("## 1. 证据索引")
    for k, v in packet["evidence_index"].items():
        md.append("- `%s`: `%s`" % (k, v))
    md.append("\n## 2. 复现命令")
    for c in packet["repro_commands"]:
        md.append("- `%s`" % c)
    md.append("\n## 3. 环境锁")
    md.append("```json")
    md.append(json.dumps(env or {"status": env_status}, ensure_ascii=False, indent=1)[:2500])
    md.append("```")
    md.append("\n## 4. 确定性自审结果")
    for c in checks:
        md.append("- [%s] %s：%s — %s" % ("x" if c["ok"] else " ", c["id"], c["name"], c["evidence"]))
    md.append("\n## 5. 风险样本")
    for s in packet["risk_samples"]:
        md.append("- %s" % json.dumps(s, ensure_ascii=False))
    md.append("\n## 6. 交叉评审记录")
    md.append("- 状态：**not_performed**（未配置独立评审者/评审记录；本包仅确定性自审，未达独立审计强度）")
    md.append("- 独立审计未执行；仅确定性自审，人工签核仍为 pending。")
    md.append("\n## 7. Token / 成本报告")
    md.append("- `%s`" % json.dumps(token_report, ensure_ascii=False))
    if golden.get("status") == "collected":
        cmp_ = golden.get("comparison") or {}
        fx = golden.get("fixture") or {}
        md.append("- Golden benchmark（%s）：verdict=**%s**；fixture=%s（%s 篇，mean=%s B，batch=%s B）；"
                  "budget_ok=%s；benefit_vs_v4_baseline=%s%%；candidate-baseline bytes=%s、llm_calls=%s、"
                  "wall_seconds_median=%s s（ratio %s）；success=%s；cache cold/warm 见 versions.*.cold/warm/totals。" % (
                      golden.get("basis"), golden.get("verdict"), fx.get("name"), fx.get("articles"),
                      fx.get("golden_mean_bytes"), fx.get("golden_spec_bytes"),
                      (golden.get("budget") or {}).get("within_budget"),
                      cmp_.get("benefit_vs_v4_baseline_percent"),
                      cmp_.get("candidate_minus_baseline_golden_bytes_total"),
                      cmp_.get("candidate_minus_baseline_llm_calls"),
                      cmp_.get("candidate_minus_baseline_wall_seconds_median"),
                      cmp_.get("candidate_wall_ratio"),
                      {k: (v.get("totals") or {}).get("success_rate") for k, v in (golden.get("versions") or {}).items()}))
        md.append("- 实测字段（real local）：wall_seconds/tool_calls/cache_hits/cache_hit_rate/success_rate/gate_pass/artifact_output_bytes；"
                  "fixture 字段：golden_llm_output_bytes、llm_calls=0（未调用在线 LLM，live API usage 为 NOT_COLLECTED）；"
                  "production ledger 仍为 basis=proxy。")
    else:
        md.append("- Golden benchmark：%s" % golden.get("status"))
    md.append("- 真实 usage 与 proxy 已区分；缺失的 cache/success/wall_seconds 明确标 NOT_COLLECTED，不臆造。")
    md.append("\n## 8. 修订记录")
    for r in revision:
        md.append("- %s %s: %s" % (r.get("ts"), r.get("unit"), r.get("action")))
    (pdir / "review_packet.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    return packet, str(pdir / "review_packet.md"), str(pdir / "review_packet.json")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Generate review packet (deterministic self-review)")
    ap.add_argument("--root", default=os.environ.get("DD_ROOT") or os.getcwd())
    ap.add_argument("--output-dir", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    packet, mp, jp = build(resolve_root(args.root), args.output_dir)
    if args.json:
        print(json.dumps({"schema": packet["schema"], "self_review": packet["self_review"],
                          "cross_review": packet["cross_review"],
                          "manual_review_status": packet["manual_review_status"],
                          "markdown": mp, "json": jp}, ensure_ascii=False, indent=1))
    else:
        print("self_review=%s (%s) md=%s" % ("PASS" if packet["self_review"]["passed"] else "FAIL",
                                              packet["self_review"]["label"], mp))
    return 0 if packet["self_review"]["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
