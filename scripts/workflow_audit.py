#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Audit the eleven long-term-operation loops of the clipping DD workflow.

Checks (each must have a mechanism AND recent evidence, not just a file):
  1 new content      incremental triage --diff + fixture test
  2 dedup            generic dedup scan: no actionable duplicate groups
  3 periodic review  periodic_review.py run + _REVIEW.md
  4 skill iteration  SKILL.md + VERSION + CHANGELOG + workflow changelog entry
  5 periodic handoff handoff_gen.py --check + _HANDOFF.md auto block
  6 provenance/Evals dd_eval.py baseline + latest eval with 0 hard failures
  7 review-revision  _WORKFLOW_CHANGELOG.md revision within 31 days
  8 reuse layer      reuse_eval.py 8/8 (or static index artifacts in --no-run) + _REUSE_INDEX.md
  9 skill evidence   >=1 verified _skills/<name>/skill_record.json (gates+AB) + P4_VERIFY all_pass
 10 graph integrity  graph_eval.py 10/10 (or static graph files + P5_VERIFY in --no-run)
 11 token/cost       _meta/reuse_cost_log.jsonl entries with required fields within budgets + <= v4 baseline mean

Writes _DD_Reports/_WORKFLOW_AUDIT.md and appends _work/workflow_review_history.jsonl.
Exit: 0 all PASS, 1 any ATTENTION (strict: always 1 on ATTENTION), 2 error.
"""
import argparse, datetime, hashlib, json, os, re, subprocess, sys
from collections import defaultdict
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import dd_dir, dump_json, load_json, load_manifest, now, resolve_root

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
PY = sys.executable
ENV = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")


def run(cmd, timeout=600, cwd=None):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, env=ENV, cwd=cwd)
        return r.returncode, (r.stdout or "") + (("\n" + r.stderr) if r.stderr.strip() else "")
    except subprocess.TimeoutExpired:
        return 124, "TIMEOUT after %ss" % timeout
    except Exception as e:
        return 2, "%s: %s" % (type(e).__name__, e)


def days_since(iso):
    try:
        d = datetime.datetime.fromisoformat(iso)
        return (datetime.datetime.now().astimezone() - d).total_seconds() / 86400.0
    except Exception:
        return 9999


def parse_review():
    p = dd_dir(ROOT) / "_REVIEW.md"
    if not p.exists(): return None
    t = p.read_text(encoding="utf-8")
    m = re.search(r"## 5\. 复盘结论(.*?)(?:\n## |\Z)", t, re.S)
    sec = m.group(1) if m else ""
    issues, warnings = [], []
    mi = re.search(r"\*\*存在需处理项（\d+）\*\*：(.*?)(?:\n\*\*提示|\Z)", sec, re.S)
    if mi:
        issues = [l[2:].strip() for l in mi.group(1).splitlines() if l.startswith("- ")]
    mw = re.search(r"\*\*提示（\d+）\*\*：(.*)$", sec, re.S)
    if mw:
        warnings = [l[2:].strip() for l in mw.group(1).splitlines() if l.startswith("- ")]
    hit = re.search(r"生成时间：`([^`]+)`", t)
    return {"generated_at": hit.group(1) if hit else None, "issues": issues,
            "warnings": warnings, "passed": "通过" in sec}


def main():
    global ROOT
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-run", action="store_true", help="only inspect files, do not execute checks")
    args = ap.parse_args()
    ROOT = resolve_root(args.root)
    DD = dd_dir(ROOT)
    results = []

    def rec(n, name, ok, evidence, finding="", action=""):
        results.append({"n": n, "capability": name, "status": "PASS" if ok else "ATTENTION",
                        "evidence": evidence, "finding": finding, "action": action})

    # 1 new content
    triage_diff = load_json(DD / "_work" / "triage_diff.json")
    dp = DD / "_tools" / "dd_pipeline.py"
    has_diff = dp.exists() and "--diff" in dp.read_text(encoding="utf-8", errors="replace")
    testp = DD / "_work" / "test_triage_incremental.py"
    test_out = "not run"
    test_ok = False
    if testp.exists() and not args.no_run:
        rc, out = run([PY, str(testp)], timeout=180)
        test_ok = rc == 0 and "ALL PASS" in out
        test_out = "rc=%d %s" % (rc, (out.strip().splitlines() or [""])[-1])
    ev = "triage_diff.json=%s; dd_pipeline --diff=%s; fixture=%s" % (
        "present" if triage_diff else "absent", has_diff, test_out)
    rec(1, "新增内容识别（增量扫描 + diff）", bool(triage_diff) and has_diff and test_ok, ev,
        "" if (triage_diff and has_diff and test_ok) else "增量 diff 或通道测试证据不足",
        "运行 `python _DD_Reports/_tools/dd_pipeline.py triage --diff` 并保留 `_work/triage_diff.json`；修复后重跑测试")

    # 2 dedup
    dedup_p = HERE / "dedup.py"
    dedup_out = "not run"
    dedup_ok = False
    if dedup_p.exists() and not args.no_run:
        rc, out = run([PY, str(dedup_p), "--root", str(ROOT), "--json"], timeout=600)
        try:
            j = json.JSONDecoder().raw_decode(out)[0]; actionable = j.get("actionable", 999)
            dedup_ok = rc == 0 and actionable == 0
            dedup_out = "rc=%d actionable=%s body_proposals=%s already_skipped=%s" % (rc, actionable, j.get("body_proposals"), j.get("already_skipped_duplicates"))
        except Exception:
            dedup_out = "rc=%d unparsable: %s" % (rc, out[:160])
    man = load_json(DD / "_manifest.json", None) or {"items": []}
    pending_dup = [it for it in man["items"] if it.get("status") == "pending" and it.get("duplicate_of")]
    rec(2, "去重（同一 URL/sha/正文转载）", dedup_p.exists() and dedup_ok and not pending_dup,
        "dedup.py=%s; %s; pending_with_duplicate_of=%d" % (dedup_p.exists(), dedup_out, len(pending_dup)),
        "" if (dedup_ok and not pending_dup) else "仍有可执行重复组或待处理项被标重复",
        "运行 `python scripts/dedup.py --root <vault> --apply` 后重跑复盘")

    # 3 periodic review
    rev_p = HERE / "periodic_review.py"
    rev_out = "not run"; rev_ok = False
    if rev_p.exists() and not args.no_run:
        rc, out = run([PY, str(rev_p), "--root", str(ROOT), "--quiet"], timeout=600)
        rev_ok = rc == 0
        rev_out = "rc=%d" % rc
    rev = parse_review()
    rev_age = days_since(rev["generated_at"]) if rev and rev.get("generated_at") else 9999
    rec(3, "定期复盘（每批）", rev_ok and rev is not None and rev_age <= 7,
        "%s; _REVIEW.md=%s; age=%s 天; issues=%d" % (rev_out, rev is not None, round(rev_age, 2) if rev else "n/a", len(rev["issues"]) if rev else -1),
        "" if (rev_ok and rev_age <= 7) else "复盘未运行或超过 7 天",
        "运行 `python scripts/periodic_review.py --root <vault>` 并在交接中记录")

    # 4 skill iteration
    skill_md = SKILL.exists() and (SKILL / "SKILL.md").exists()
    version = (SKILL / "VERSION").read_text(encoding="utf-8").strip() if (SKILL / "VERSION").exists() else ""
    changelog = (SKILL / "CHANGELOG.md").read_text(encoding="utf-8") if (SKILL / "CHANGELOG.md").exists() else ""
    wf_changelog_p = DD / "_WORKFLOW_CHANGELOG.md"
    wf_changelog = wf_changelog_p.read_text(encoding="utf-8") if wf_changelog_p.exists() else ""
    entries = len(re.findall(r"(?m)^##\s", changelog))
    wf_entries = len(re.findall(r"(?m)^##\s", wf_changelog))
    rec(4, "技能迭代（版本 + CHANGELOG + 回测）", skill_md and version and entries >= 1 and wf_entries >= 1,
        "SKILL.md=%s; VERSION=%s; CHANGELOG entries=%d; workflow changelog entries=%d" % (skill_md, version, entries, wf_entries),
        "" if (version and entries and wf_entries) else "技能或工作流缺少版本/变更记录",
        "在 CHANGELOG 与 _WORKFLOW_CHANGELOG.md 记录变更、before/after 与版本，运行 evals 后打 tag")

    # 5 handoff
    hg = HERE / "handoff_gen.py"
    h_out = "not run"; h_ok = False
    if hg.exists() and not args.no_run:
        rc, out = run([PY, str(hg), "--root", str(ROOT), "--check"], timeout=120)
        h_ok = rc == 0
        h_out = "rc=%d %s" % (rc, out.strip()[:120])
    handoff_p = DD / "_HANDOFF.md"
    has_block = handoff_p.exists() and "<!-- DD:AUTO:BEGIN -->" in handoff_p.read_text(encoding="utf-8", errors="replace")
    rec(5, "定期交接（自动快照 + 签核边界）", hg.exists() and h_ok and has_block,
        "%s; auto_block=%s" % (h_out, has_block),
        "" if h_ok else "交接块过期或缺失",
        "运行 `python scripts/handoff_gen.py --root <vault> --write`；人工签核保持 pending 直至真人确认")

    # 6 evals / provenance
    ev_p = HERE / "dd_eval.py"
    ev_dir = DD / "_evals"
    baseline = load_json(ev_dir / "baseline.json")
    latest = None
    if ev_dir.exists():
        cands = sorted([p for p in ev_dir.glob("*.json") if p.name != "baseline.json"])
        latest = load_json(cands[-1]) if cands else None
    ev_ok = bool(ev_p.exists() and baseline and latest and latest.get("hard_failed", 1) == 0
                 and not ((latest.get("baseline") or {}).get("regressions")))
    rec(6, "溯源评估与 Evals", ev_ok,
        "dd_eval.py=%s; baseline=%s; latest=%s; hard_failed=%s; regressions=%s; mean_provenance=%s" % (
            ev_p.exists(), bool(baseline), bool(latest), (latest or {}).get("hard_failed"),
            (latest or {}).get("baseline", {}).get("regressions"), (latest or {}).get("mean_provenance")),
        "" if ev_ok else "Eval 未建基线、未运行或有硬性失败/回归",
        "运行 `python scripts/dd_eval.py --root <vault> --update-baseline`；失败项修复后重跑")

    # 7 review-revision
    last_rev = None
    for m in re.finditer(r"(?m)^##\s+(\d{4}-\d{2}-\d{2})", wf_changelog):
        last_rev = m.group(1)
    rev_age2 = days_since(last_rev + "T00:00:00+08:00") if last_rev else 9999
    rev_issues = rev["issues"] if rev else []
    rec(7, "工作流 review-revision", bool(last_rev) and rev_age2 <= 31 and not any("存在需处理项" in x for x in rev_issues),
        "last revision=%s (%.1f 天前); review issues=%d" % (last_rev, rev_age2 if last_rev else 9999, len(rev_issues)),
        "" if (last_rev and rev_age2 <= 31) else "超过 31 天未修订工作流",
        "在 _WORKFLOW_CHANGELOG.md 记录 findings → actions → before/after，并重跑 audit")

    # 8 reuse layer completeness
    reuse_eval_p = HERE / "reuse_eval.py"
    reuse_ok = False
    reuse_out = "not run"
    if reuse_eval_p.exists() and not args.no_run:
        rc, out = run([PY, str(reuse_eval_p), "--root", str(ROOT), "--json"], timeout=600)
        try:
            j = json.loads(out)
            reuse_ok = rc == 0 and j.get("all_pass") is True
            reuse_out = "rc=%d passed=%s/%s" % (rc, j.get("passed"), j.get("total"))
        except Exception:
            reuse_out = "rc=%d unparsable: %s" % (rc, out[:120])
    else:
        idx_md = (DD / "_REUSE_INDEX.md").exists()
        idx_js = (DD / "_data" / "_reuse_index.json").exists()
        reuse_ok = reuse_eval_p.exists() and idx_md and idx_js
        reuse_out = "static script=%s index_md=%s index_json=%s" % (reuse_eval_p.exists(), idx_md, idx_js)
    rec(8, "复用层完整性", reuse_ok, reuse_out,
        "" if reuse_ok else "复用层评估未通过或缺索引产物",
        "运行 `python scripts/reuse_prescreen.py --root <vault>` → reuse_build → reuse_index → reuse_eval")

    # 9 skill artifact evidence
    skills_dir = DD / "_skills"
    verified = []
    for rp in sorted(skills_dir.glob("*/skill_record.json")) if skills_dir.is_dir() else []:
        r = load_json(rp) or {}
        if r.get("status") != "verified":
            continue
        fp = (r.get("gates") or {}).get("final_package") or {}
        gates_ok = bool((r.get("gates") or {}).get("pipeline_verify")) and all((fp.get(k) or {}).get("pass") is True for k in ("lint", "ground_check", "license_scan"))
        ab = r.get("ab") or {}
        ab_ok = ab.get("redundancy_warning") is False and (ab.get("relative_gain") or 0) >= 15
        ground_out = str(r.get("grounding_location") or "").startswith("_DD_Reports/_skills/_evidence/")
        if gates_ok and ab_ok and ground_out:
            verified.append(r.get("name") or rp.parent.name)
    p4v = load_json(DD / "_meta" / "verify" / "P4_VERIFY.json") or {}
    skill_ok = len(verified) >= 1 and p4v.get("all_pass") is True
    rec(9, "skill 产物证据（三闸门 + A/B + grounding 包外）", skill_ok,
        "verified=%s; P4_VERIFY all_pass=%s" % (verified, p4v.get("all_pass")),
        "" if skill_ok else "无 verified skill 或 P4 验证未通过",
        "运行 `skill_pipeline.py verify/finalize` 并保存 `P4_VERIFY.json`")

    # 10 graph integrity
    graph_eval_p = HERE / "graph_eval.py"
    g_missing = [f for f in ("ontology.md", "nodes.jsonl", "edges.jsonl", "graph.jsonld", "stats.md") if not (DD / "_graph" / f).exists()]
    graph_ok = False
    graph_out = "not run"
    if graph_eval_p.exists() and not args.no_run:
        rc, out = run([PY, str(graph_eval_p), "--root", str(ROOT), "--json"], timeout=600)
        try:
            j = json.loads(out)
            graph_ok = rc == 0 and j.get("all_pass") is True
            graph_out = "rc=%d passed=%s/%s" % (rc, j.get("passed"), j.get("total"))
        except Exception:
            graph_out = "rc=%d unparsable: %s" % (rc, out[:120])
    else:
        p5v = load_json(DD / "_meta" / "verify" / "P5_VERIFY.json") or {}
        graph_ok = graph_eval_p.exists() and not g_missing and p5v.get("all_pass") is True
        graph_out = "static script=%s missing=%s P5_VERIFY=%s" % (graph_eval_p.exists(), g_missing, p5v.get("all_pass"))
    rec(10, "图谱完整性", graph_ok, graph_out,
        "" if graph_ok else "图谱评估未通过或缺图谱产物/P5 验证",
        "运行 `python scripts/graph_build.py --root <vault>` → graph_eval")

    # 11 token/cost regression
    cfg = load_json(DD / "_meta" / "workflow_config.json") or {}
    budgets = cfg.get("budgets") or {}
    max_bytes = int(budgets.get("per_batch_llm_output_bytes_max") or 60000)
    max_calls = int(budgets.get("per_batch_llm_calls_max") or 40)
    max_per = int(budgets.get("per_article_llm_output_bytes_max") or 8192)
    cost_p = DD / "_meta" / "reuse_cost_log.jsonl"
    entries = []
    if cost_p.exists():
        for line in cost_p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                try:
                    entries.append(json.loads(line))
                except Exception:
                    entries.append({"_bad": True})
    issues = []
    groups = defaultdict(list)
    for e in entries:
        for k in ("batch", "slug", "llm_input_chars", "llm_output_chars", "llm_calls", "tool_calls", "basis", "budget_remaining"):
            if k not in e:
                issues.append("missing:" + k)
        groups[e.get("batch")].append(e)
    batch_rows = []
    for b, es in groups.items():
        ob = 0
        for e in es:
            v = e.get("llm_output_bytes")
            if v is None:
                v = int(e.get("spec_bytes") or 0) + int(e.get("reuse_spec_bytes") or 0)
            ob += int(v or 0)
            if e.get("spec_bytes") and int(e["spec_bytes"]) > max_per:
                issues.append("batch%s:spec=%s>%d" % (b, e["spec_bytes"], max_per))
        calls = sum(int(e.get("llm_calls") or 0) for e in es)
        if ob > max_bytes:
            issues.append("batch%s:output=%d>%d" % (b, ob, max_bytes))
        if calls > max_calls:
            issues.append("batch%s:calls=%d>%d" % (b, calls, max_calls))
        batch_rows.append("%s:%dB/%dcalls" % (b, ob, calls))
    p2v = load_json(DD / "_meta" / "verify" / "P2_VERIFY.json") or {}
    baseline_mean = (p2v.get("totals") or {}).get("gate_baseline_bytes")
    mean_per = None
    if entries:
        total_b = sum(int(e.get("llm_output_bytes") or (int(e.get("spec_bytes") or 0) + int(e.get("reuse_spec_bytes") or 0))) for e in entries)
        mean_per = round(total_b / len(entries), 1)
        if baseline_mean and mean_per > float(baseline_mean):
            issues.append("mean=%s>baseline=%s" % (mean_per, baseline_mean))
    cost_ok = bool(entries) and not issues
    rec(11, "Token / 成本回归（预算与基线）", cost_ok,
        "entries=%d batches=%s mean_bytes/article=%s baseline=%s budgets=%dB/%dcalls; issues=%s" % (
            len(entries), ",".join(batch_rows) or "-", mean_per, baseline_mean, max_bytes, max_calls, issues[:4]),
        "" if cost_ok else "成本账本缺失/字段缺失/超预算或高于基线",
        "在 `_meta/reuse_cost_log.jsonl` 按批记录 proxy 成本并保持每批 ≤ 预算")

    passed = sum(1 for r in results if r["status"] == "PASS")
    L = ["# 尽调工作流十一项闭环审计", "",
         "- 生成时间：`%s`" % now(), "- 范围：`%s`（排除 X）" % ROOT,
         "- 结论：**%d/%d PASS**%s" % (passed, len(results), "" if passed == len(results) else "（存在 ATTENTION，阻断“工作流健康”声明）"), "",
         "| # | 能力 | 状态 | 证据 | 发现 | 动作 |", "|---|---|---|---|---|---|"]
    for r in results:
        L.append("| %d | %s | %s | %s | %s | %s |" % (
            r["n"], r["capability"], r["status"], r["evidence"].replace("|", "/")[:220],
            r["finding"].replace("|", "/")[:160], r["action"].replace("|", "/")[:200]))
    L.append("")
    L.append("## 人工签核")
    L.append("")
    L.append("- `manual_review_status`: **pending**（自动审计不能替代人工签核；不得伪造 reviewer/approved）。")
    L.append("")
    L.append("> 节奏：每批 batch_close；每周增量与交接；每月 review-revision；每季度技能迭代评审；Eval FAIL/来源缺失/新风险模式立即审计。")
    (DD / "_WORKFLOW_AUDIT.md").write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")
    hist = DD / "_work" / "workflow_review_history.jsonl"
    hist.parent.mkdir(parents=True, exist_ok=True)
    with open(hist, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"ts": now(), "snapshot": hashlib.sha1(json.dumps(results, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12],
                            "pass": passed, "total": len(results), "results": {r["capability"]: r["status"] for r in results}}, ensure_ascii=False) + "\n")
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=1))
    else:
        print("\n".join(L))
    return 0 if passed == len(results) else 1


ROOT = None
if __name__ == "__main__":
    sys.exit(main())
