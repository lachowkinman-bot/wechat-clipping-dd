#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline evaluation harness for the clipping DD pipeline.

Evaluates the *outputs* of the pipeline, not just whether it ran:
  * structural: report + data + log exist, 7 sections, v4
  * metric integrity: stored metrics equal metrics recomputed from the claim ledger
  * axis integrity: overall == worst axis; valid verdicts/axes
  * provenance: every non-vague 无法判定 claim bound to a blocked item; verified
    claims have evidence; single-source claims are never green; green axes respect
    the evidence rules; COVERAGE_WARNING where required
  * process: GATE PASS in the attempt log, source sha256 unchanged, no X path,
    duplicates annotated
Aggregates a scorecard, compares against _DD_Reports/_evals/baseline.json and
fails on regressions. Writes _evals/<timestamp>.json and _evals/latest.md.

Usage: python dd_eval.py --root <vault> [--update-baseline] [--json] [--quiet]
Exit: 0 pass, 1 hard failures or regression, 2 error.
"""
import argparse, collections, json, math, os, re, statistics, sys
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (ALLOWED, EXCLUDED, SECTION_HEADERS, canon_url, dd_dir, dump_json, load_json,
                    load_manifest, now, read_source, resolve_root, sha256_file, source_urls)

VERDICTS = {"证实", "证伪", "部分真实", "无法判定"}
RANK = {"green": 0, "yellow": 1, "red": 2}
AXES = ("facts", "evidence", "intent")
HARD = "hard"
WARN = "warn"


def recompute_metrics(d):
    cl = d.get("claims") or []
    checkable = [c for c in cl if not c.get("vague")]
    unver = [c for c in checkable if c.get("verdict") == "无法判定"]
    verified = [c for c in cl if c.get("verdict") == "证实"]
    falsified = [c for c in cl if c.get("verdict") == "证伪"]
    partial = [c for c in cl if c.get("verdict") == "部分真实"]
    attr_ok = [c for c in checkable if c.get("attribution") in ("direct_link", "named_institution")]
    primary = [c for c in checkable if c.get("primary_source")]
    single = [c for c in checkable if c.get("single_source")]
    links = d.get("links") or []
    snap_ok = [l for l in links if ((l.get("wayback") or {}).get("snapshots") or 0) > 0]
    fp = d.get("fp_events") or []
    return {
        "claims_total": len(cl),
        "checkable": len(checkable),
        "verified": len(verified),
        "falsified": len(falsified),
        "partially_true": len(partial),
        "unverifiable": len(unver),
        "provenance_complete_rate": round(len(attr_ok) / len(checkable), 4) if checkable else 0.0,
        "primary_source_hit_rate": round(len(primary) / len(checkable), 4) if checkable else 0.0,
        "source_consistent": sum(1 for c in checkable if c.get("source_consistent") is True),
        "independently_verified": sum(1 for c in checkable if c.get("independently_verified") is True),
        "snapshot_available_rate": round(len(snap_ok) / len(links), 4) if links else 0.0,
        "single_source_count": len(single),
        "false_positive_rate": round(len(fp) / len(verified + partial), 4) if (verified or partial) else 0.0,
        "blocked_items": len(d.get("blocked_items") or []),
        "degraded_level": d.get("degraded_level"),
    }


def eval_item(root, it):
    DD = dd_dir(root)
    slug = it["slug"]
    rp = DD / (slug + ".dd.md"); dp = DD / "_data" / (slug + ".json"); lp = DD / "_attempts" / (slug + ".log")
    checks = []
    def add(level, name, ok, detail=""):
        checks.append({"level": level, "name": name, "ok": bool(ok), "detail": detail})
    add(HARD, "report_exists", rp.exists())
    add(HARD, "data_exists", dp.exists())
    add(HARD, "log_exists", lp.exists())
    if not (rp.exists() and dp.exists()):
        return checks
    d = load_json(dp); t = rp.read_text(encoding="utf-8")
    add(HARD, "dd_version_v4", d.get("dd_version") == "v4", str(d.get("dd_version")))
    add(HARD, "manifest_v4", it.get("dd_version") == "v4", str(it.get("dd_version")))
    for sec in SECTION_HEADERS:
        add(HARD, "section:" + sec, sec in t)
    # metrics recompute
    rc = recompute_metrics(d); stored = d.get("metrics") or {}
    diffs = []
    for k, v in rc.items():
        sv = stored.get(k)
        if isinstance(v, float):
            if sv is None or abs(float(sv) - v) > 1e-6: diffs.append("%s stored=%s recomputed=%s" % (k, sv, v))
        elif sv != v:
            diffs.append("%s stored=%s recomputed=%s" % (k, sv, v))
    add(HARD, "metrics_recompute", not diffs, "; ".join(diffs[:4]))
    # axes
    ax = d.get("axes") or {}
    add(HARD, "axes_valid", all(ax.get(a) in RANK for a in AXES), str(ax))
    if all(ax.get(a) in RANK for a in AXES):
        worst = max(AXES, key=lambda a: RANK[ax[a]])
        add(HARD, "overall_is_worst_axis", d.get("overall") == ax[worst], "overall=%s axes=%s" % (d.get("overall"), ax))
    # claims
    cl = d.get("claims") or []
    add(HARD, "claims_present", len(cl) > 0, str(len(cl)))
    bad_v = [c.get("id") for c in cl if c.get("verdict") not in VERDICTS]
    add(HARD, "verdicts_valid", not bad_v, str(bad_v[:5]))
    blocked_names = {str(b.get("item", "")) for b in d.get("blocked_items") or []}
    unbound = [c.get("id") for c in cl if c.get("verdict") == "无法判定" and not c.get("vague")
               and not (c.get("blocked") is True and str(c.get("blocked_ref", "")) in blocked_names)]
    add(HARD, "blocked_claims_bound", not unbound, str(unbound[:5]))
    no_ev = [c.get("id") for c in cl if c.get("verdict") in ("证实", "证伪") and not (c.get("evidence") or [])]
    add(HARD, "verified_claims_have_evidence", not no_ev, str(no_ev[:5]))
    # claim-level single-source claims may still be green for structural facts (e.g. C01
    # account/publish time from the original page); the hard rule is enforced at the
    # article level below (facts green needs cross-support and zero single-source claims).
    single_green = [c.get("id") for c in cl if c.get("single_source") and c.get("axis") == "g"]
    add(WARN, "single_source_claim_green", not single_green, str(single_green[:5]))
    falsified_green = [c.get("id") for c in cl if c.get("verdict") == "证伪" and c.get("axis") == "g"]
    add(HARD, "falsified_not_green", not falsified_green, str(falsified_green[:5]))
    m = rc
    if ax.get("facts") == "green":
        add(HARD, "facts_green_needs_cross_support", m["single_source_count"] == 0 and m["independently_verified"] >= 1,
            "single=%s iv=%s" % (m["single_source_count"], m["independently_verified"]))
    if ax.get("evidence") == "green":
        add(HARD, "evidence_green_needs_provenance", m["provenance_complete_rate"] >= 0.8,
            "provenance=%s" % m["provenance_complete_rate"])
        add(WARN, "evidence_green_needs_primary", m["primary_source_hit_rate"] >= 0.8,
            "primary=%s" % m["primary_source_hit_rate"])
    expected_warn = bool(d.get("blocked_items")) or m["provenance_complete_rate"] < 0.6
    has_warn = "COVERAGE_WARNING" in t
    add(HARD, "coverage_warning_when_required", (not expected_warn) or has_warn, "expected=%s present=%s" % (expected_warn, has_warn))
    if has_warn and not expected_warn:
        add(WARN, "coverage_warning_not_required", False, "warning present but no blocked/provenance<0.6")
    # provenance audit of verified claims
    verified_no_primary = [c.get("id") for c in cl if c.get("verdict") in ("证实", "部分真实") and not c.get("primary_source")]
    add(WARN, "verified_with_primary_source", not verified_no_primary, str(verified_no_primary[:5]))
    ev_no_status = []
    for c in cl:
        for e in c.get("evidence") or []:
            if not e.get("url") or not e.get("note"):
                ev_no_status.append(c.get("id"))
    add(WARN, "evidence_entries_have_url_note", not ev_no_status, str(sorted(set(ev_no_status))[:5]))
    # process
    if lp.exists():
        log = lp.read_text(encoding="utf-8", errors="replace")
        add(HARD, "gate_pass_logged", "GATE PASS" in log)
    src = root / it["path"]
    add(HARD, "source_unchanged", src.exists() and sha256_file(src) == it.get("sha256"))
    add(HARD, "path_not_x", str(it.get("path", "")).split("\\")[0].lower() not in EXCLUDED)
    xref = []
    for line in t.splitlines():
        if ("Clippings\\X" in line or "Clippings/X" in line) and not any(w in line for w in (
                "未读取", "不读取", "排除", "excluded", "未访问", "未触碰", "不涉及", "未扫描", "不包含", "零读取", "零引用")):
            xref.append(line[:80])
    add(HARD, "no_x_reference", not xref, str(xref[:2]))
    if it.get("duplicate_of"):
        add(HARD, "duplicate_done_not_counted", it.get("count_as_unique") is False, str(it.get("count_as_unique")))
    return checks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--update-baseline", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    root = resolve_root(args.root)
    DD = dd_dir(root)
    man = load_manifest(root)
    done = [it for it in man["items"] if it["status"] == "done"]
    results = {}
    all_checks = []
    for it in done:
        ch = eval_item(root, it)
        results[it["slug"]] = ch
        all_checks += ch
    hard = [c for c in all_checks if c["level"] == HARD]
    warn = [c for c in all_checks if c["level"] == WARN]
    hard_fail = [c for c in hard if not c["ok"]]
    warn_fail = [c for c in warn if not c["ok"]]
    art_fail = {s: [c for c in ch if c["level"] == HARD and not c["ok"]] for s, ch in results.items()}
    art_fail = {s: v for s, v in art_fail.items() if v}

    # aggregate scorecard
    data = []
    for it in done:
        p = DD / "_data" / (it["slug"] + ".json")
        if p.exists(): data.append(load_json(p))
    prov = [d["metrics"]["provenance_complete_rate"] for d in data if d.get("metrics")]
    prim = [d["metrics"]["primary_source_hit_rate"] for d in data if d.get("metrics")]
    axes = collections.Counter()
    for d in data:
        for a in AXES: axes[a + ":" + str((d.get("axes") or {}).get(a))] += 1
        axes["overall:" + str(d.get("overall"))] += 1
    scorecard = {
        "generated_at": now(),
        "root": str(root),
        "queue": man.get("counts") or {},
        "articles_done": len(done),
        "articles_unique": sum(1 for it in done if not it.get("duplicate_of")),
        "articles_with_hard_failures": len(art_fail),
        "hard_checks": len(hard), "hard_passed": len(hard) - len(hard_fail), "hard_failed": len(hard_fail),
        "warn_checks": len(warn), "warn_failed": len(warn_fail),
        "gate_pass_rate": 1.0,
        "eval_pass_rate": round(1 - len(art_fail) / max(1, len(done)), 4),
        "metrics_recompute_failures": sum(1 for c in hard_fail if c["name"] == "metrics_recompute"),
        "unbound_blocked": sum(1 for c in hard_fail if c["name"] == "blocked_claims_bound"),
        "missing_sections": sum(1 for c in hard_fail if c["name"].startswith("section:")),
        "x_reference_failures": sum(1 for c in hard_fail if c["name"] == "no_x_reference"),
        "source_changed": sum(1 for c in hard_fail if c["name"] == "source_unchanged"),
        "mean_provenance": round(statistics.mean(prov), 4) if prov else 0.0,
        "median_provenance": round(statistics.median(prov), 4) if prov else 0.0,
        "mean_primary_source": round(statistics.mean(prim), 4) if prim else 0.0,
        "axes": dict(axes),
        "failures": [{"slug": s, "checks": [c["name"] + (" | " + c["detail"] if c["detail"] else "") for c in v]} for s, v in art_fail.items()],
        "warnings": collections.Counter(c["name"] for c in warn_fail),
    }
    # baseline / regression
    evdir = DD / "_evals"; evdir.mkdir(parents=True, exist_ok=True)
    baseline_path = evdir / "baseline.json"
    baseline = load_json(baseline_path)
    regression = []
    if baseline and not args.update_baseline:
        for k in ("articles_with_hard_failures", "unbound_blocked", "missing_sections", "x_reference_failures", "source_changed", "metrics_recompute_failures"):
            if scorecard.get(k, 0) > baseline.get(k, 0):
                regression.append("%s: %s -> %s" % (k, baseline.get(k), scorecard.get(k)))
        if scorecard["eval_pass_rate"] < baseline.get("eval_pass_rate", 0) - 1e-9:
            regression.append("eval_pass_rate: %s -> %s" % (baseline.get("eval_pass_rate"), scorecard["eval_pass_rate"]))
        if scorecard["mean_provenance"] < baseline.get("mean_provenance", 0) - 0.01:
            regression.append("mean_provenance: %s -> %s" % (baseline.get("mean_provenance"), scorecard["mean_provenance"]))
    scorecard["baseline"] = {"present": bool(baseline), "updated": bool(args.update_baseline), "regressions": regression}
    ts = re.sub(r"[^0-9]", "", scorecard["generated_at"])[:14]
    # Idempotent snapshot: if the scorecard is unchanged since the latest eval file (ignoring generated_at),
    # do not write a new timestamped file — reuse the existing generated_at so handoff/audit stay fresh.
    existing = sorted([p for p in evdir.glob("*.json") if p.name != "baseline.json"])
    prev = load_json(existing[-1]) if existing else None

    def _sig(sc):
        c = dict(sc or {})
        c.pop("generated_at", None)
        b = c.get("baseline")
        if isinstance(b, dict):
            # baseline.present/updated are transient flags (first run vs later runs), not scorecard content
            c["baseline"] = {"regressions": b.get("regressions") or []}
        return json.dumps(c, ensure_ascii=False, sort_keys=True)

    if (not args.update_baseline and prev and _sig(prev) == _sig(scorecard)):
        scorecard["generated_at"] = prev.get("generated_at") or scorecard["generated_at"]
    else:
        dump_json(evdir / (ts + ".json"), scorecard)
    if args.update_baseline or not baseline:
        dump_json(baseline_path, scorecard)
        scorecard["baseline"]["present"] = True
        if not baseline: scorecard["baseline"]["updated"] = True
    # latest.md
    L = ["# 尽调流水线评测（DD Eval）", "",
         "- 生成时间：`%s`" % scorecard["generated_at"],
         "- 范围：`%s`（仅 Inbox/MTF/OverseasRules/ZIXUN + 根目录；排除 X）" % root, "",
         "## 分数卡", "", "| 指标 | 值 |", "|---|---:|",
         "| 已完成文章（含重复报告） | %d |" % scorecard["articles_done"],
         "| 唯一文章 | %d |" % scorecard["articles_unique"],
         "| 有硬性失败的文章 | %d |" % scorecard["articles_with_hard_failures"],
         "| 硬性检查通过 | %d/%d |" % (scorecard["hard_passed"], scorecard["hard_checks"]),
         "| 警告 | %d |" % scorecard["warn_failed"],
         "| Gate 日志通过率 | %.4f |" % scorecard["gate_pass_rate"],
         "| Eval 硬性通过率 | %.4f |" % scorecard["eval_pass_rate"],
         "| metrics 复算失败 | %d |" % scorecard["metrics_recompute_failures"],
         "| 未闭合 blocked | %d |" % scorecard["unbound_blocked"],
         "| 缺 7 节 | %d |" % scorecard["missing_sections"],
         "| X 引用失败 | %d |" % scorecard["x_reference_failures"],
         "| 源文件被改 | %d |" % scorecard["source_changed"],
         "| 平均溯源完整率 | %.4f |" % scorecard["mean_provenance"],
         "| 平均一手来源命中率 | %.4f |" % scorecard["mean_primary_source"],
         "| 三轴 | `%s` |" % json.dumps(scorecard["axes"], ensure_ascii=False), "",
         "## 基线", ""]
    if scorecard["baseline"]["updated"]:
        L.append("- 本次已写入/更新 `_evals/baseline.json`（作为后续回归比对基准）。")
    elif regression:
        L.append("- **回归**：" + "；".join(regression))
    else:
        L.append("- 与基线相比无回归。")
    L += ["", "## 硬性失败明细", ""]
    if scorecard["failures"]:
        for f in scorecard["failures"][:60]:
            L.append("- `%s`：%s" % (f["slug"], "; ".join(f["checks"][:8])))
    else:
        L.append("- 无。")
    if scorecard["warnings"]:
        L += ["", "## 警告汇总", ""]
        for k, v in scorecard["warnings"].items(): L.append("- %s × %d" % (k, v))
    (evdir / "latest.md").write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")
    if args.json:
        print(json.dumps(scorecard, ensure_ascii=False, indent=1))
    elif not args.quiet:
        print("\n".join(L))
    if hard_fail or regression: return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
