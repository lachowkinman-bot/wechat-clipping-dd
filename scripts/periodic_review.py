#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Periodic review of the clipping DD queue.

Runs after every batch checkpoint. It re-derives the state from the files on disk
(manifest, reports, data ledgers, attempt logs) instead of trusting the last summary:
  * progress counts (raw / unique after dedup)
  * per-directory queue
  * quality-gate health (7 sections, blocked bindings, versions, metrics)
  * dedup health (unannotated duplicate groups, pending duplicates)
  * X-directory exclusion and source immutability
  * risk distribution and next batch

Writes _DD_Reports/_REVIEW.md and appends one line to _work/review_log.md.
Exit code: 0 pass, 1 issues (2 with --strict when there are warnings).
"""
import argparse, collections, json, os, re, sys
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (ALLOWED, EXCLUDED, SECTION_HEADERS, dd_dir, load_json, load_manifest,
                    now, read_source, resolve_root, sha256_file, source_items)

VERDICTS = {"证实", "证伪", "部分真实", "无法判定"}
AXES = {"green", "yellow", "red"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    root = resolve_root(args.root)
    DD = dd_dir(root)
    man = load_manifest(root)
    st = load_json(DD / "_state.json", {}) or {}
    items = man["items"]
    issues, warnings = [], []

    raw = collections.Counter(it["status"] for it in items)
    non_sk = [it for it in items if it["status"] != "skipped"]
    done = [it for it in non_sk if it["status"] == "done"]
    pend = [it for it in non_sk if it["status"] == "pending"]
    proc = [it for it in non_sk if it["status"] == "processing"]
    done_dup = [it for it in done if it.get("duplicate_of")]
    done_unique = [it for it in done if not it.get("duplicate_of")]
    uniq_src = [it for it in non_sk if not it.get("duplicate_of")]
    skipped_dup = [it for it in items if it["status"] == "skipped" and str(it.get("skip_reason", "")).startswith("duplicate_of:")]

    # ---------- quality checks over every done report
    axes = collections.Counter(); axes_u = collections.Counter(); ver = collections.Counter(); deg = collections.Counter()
    unbound = miss_sec = missing_files = blocked_n = warn_n = fals = xleak = gate_pass = bad_verdict = bad_axis = 0
    nonv4 = []
    recompute_bad = []
    for it in done:
        rp = DD / (it["slug"] + ".dd.md"); dp = DD / "_data" / (it["slug"] + ".json")
        if not (rp.exists() and dp.exists()):
            missing_files += 1; continue
        d = load_json(dp); t = rp.read_text(encoding="utf-8")
        ver[it.get("dd_version")] += 1
        if it.get("dd_version") != "v4": nonv4.append(it["slug"])
        deg[d.get("degraded_level")] += 1
        for a in ("facts", "evidence", "intent"):
            v = (d.get("axes") or {}).get(a)
            if v not in AXES: bad_axis += 1
            axes[a + ":" + str(v)] += 1
            if not it.get("duplicate_of"): axes_u[a + ":" + str(v)] += 1
        if d.get("overall") not in AXES: bad_axis += 1
        axes["overall:" + str(d.get("overall"))] += 1
        if not it.get("duplicate_of"): axes_u["overall:" + str(d.get("overall"))] += 1
        if d.get("blocked_items"): blocked_n += 1
        fals += (d.get("metrics") or {}).get("falsified", 0)
        names = {str(b.get("item", "")) for b in d.get("blocked_items", [])}
        for cl in d.get("claims", []):
            if cl.get("verdict") not in VERDICTS: bad_verdict += 1
            if cl.get("verdict") == "无法判定" and not cl.get("vague"):
                if not (cl.get("blocked") is True and str(cl.get("blocked_ref", "")) in names):
                    unbound += 1
        if "COVERAGE_WARNING" in t: warn_n += 1
        for sec in SECTION_HEADERS:
            if sec not in t: miss_sec += 1
        for line in t.splitlines():
            if ("Clippings\\X" in line or "Clippings/X" in line) and not any(
                    w in line for w in ("未读取", "不读取", "排除", "excluded", "未访问", "未触碰", "不涉及", "未扫描", "不包含", "零读取", "零引用")):
                xleak += 1
        lp = DD / "_attempts" / (it["slug"] + ".log")
        if lp.exists() and "GATE PASS" in lp.read_text(encoding="utf-8", errors="replace"):
            gate_pass += 1

    if missing_files: issues.append("done items missing report/data: %d" % missing_files)
    if unbound: issues.append("unbound blocked claims: %d" % unbound)
    if miss_sec: issues.append("missing report sections: %d" % miss_sec)
    if xleak: issues.append("report lines mentioning X path: %d" % xleak)
    if nonv4: issues.append("non-v4 done items: %d (%s)" % (len(nonv4), nonv4[:3]))
    if bad_verdict: issues.append("invalid verdicts: %d" % bad_verdict)
    if bad_axis: issues.append("invalid axis values: %d" % bad_axis)
    if gate_pass != len(done): warnings.append("GATE PASS found in %d/%d attempt logs" % (gate_pass, len(done)))

    # ---------- dedup health (URL/sha groups among non-skipped items)
    groups = collections.defaultdict(list)
    try:
        for it in non_sk:
            parts = str(it["path"]).split("\\")
            if parts[0].lower() in EXCLUDED:
                issues.append("manifest contains excluded path: " + it["path"]); continue
            md = read_source(root, it)
            for u in _identity_urls(md):
                c = _canon(u)
                if c: groups["url|" + c].append(it)
            if it.get("sha256"): groups["sha|" + it["sha256"]].append(it)
    except Exception as e:
        issues.append("dedup scan error: %s" % e)
    unannotated = []
    for k, g in groups.items():
        if len(g) < 2: continue
        slugs = {x["slug"] for x in g}
        if not any(x.get("duplicate_of") in slugs and x.get("duplicate_of") != x["slug"] for x in g):
            unannotated.append((k, [(x["status"], x["slug"]) for x in g]))
    pend_dup = [it for it in pend if it.get("duplicate_of")]
    if unannotated: issues.append("unannotated duplicate groups: %d" % len(unannotated))
    if pend_dup: issues.append("pending items marked duplicate_of: %d" % len(pend_dup))

    # ---------- X exclusion + source immutability
    xpaths = [it["path"] for it in items if re.match(r"(?i)^X[\\/]", str(it.get("path", "")))]
    if xpaths: issues.append("manifest X paths: %d" % len(xpaths))
    changed_sources = []
    for it in done:
        p = root / it["path"]
        if p.exists() and sha256_file(p) != it.get("sha256"):
            changed_sources.append(it["slug"])
    if changed_sources: issues.append("source files changed since triage: %d" % len(changed_sources))

    # ---------- per directory
    dir_rows = []
    for dr in ALLOWED:
        u = [it for it in uniq_src if it.get("dir") == dr]
        dir_rows.append((dr, len(u), sum(1 for it in u if it["status"] == "done"),
                         sum(1 for it in u if it["status"] == "pending"),
                         sum(1 for it in u if it["status"] == "processing")))

    pend_sorted = sorted(pend, key=lambda x: (-(x.get("risk") or {}).get("score", 0), x["path"].lower()))
    high = sum(1 for it in pend if (it.get("risk") or {}).get("score", 0) >= 60)
    mid = sum(1 for it in pend if 40 <= (it.get("risk") or {}).get("score", 0) < 60)
    low = sum(1 for it in pend if (it.get("risk") or {}).get("score", 0) < 40)

    L = []
    L.append("# 尽调定期复盘（自动生成）")
    L.append("")
    L.append("- 生成时间：`%s`" % now())
    L.append("- 数据源：`_DD_Reports/_manifest.json`、`_state.json`、各 `.dd.md` / `_data/*.json` / `_attempts/*.log`")
    L.append("- 复盘范围：仅 `Inbox / MTF / OverseasRules / ZIXUN` + 根目录剪藏；严格排除 `X`（未读取、未引用）")
    L.append("")
    L.append("## 1. 进度总览（已去重口径）")
    L.append("")
    L.append("| 指标 | 数值 |")
    L.append("|---|---:|")
    L.append("| manifest 总条目 | %d |" % len(items))
    L.append("| 非源/重复跳过（skipped） | %d（非源 %d + 去重 %d） |" % (raw.get("skipped", 0), raw.get("skipped", 0) - len(skipped_dup), len(skipped_dup)))
    L.append("| **唯一源文章队列** | **%d** |" % len(uniq_src))
    L.append("| 已完成（唯一） | %d（%.1f%%） |" % (len(done_unique), 100.0 * len(done_unique) / max(1, len(uniq_src))))
    L.append("| 已完成（含保留重复报告） | %d |" % len(done))
    L.append("| 处理中 | %d |" % len(proc))
    L.append("| 待处理（pending） | %d（%.1f%%） |" % (len(pend), 100.0 * len(pend) / max(1, len(uniq_src))))
    L.append("| blocked | %d |" % raw.get("blocked", 0))
    L.append("| `_state.json` batches / remaining | %s / %s |" % (st.get("batches_completed"), st.get("remaining")))
    L.append("")
    L.append("## 2. 分目录（唯一源文章）")
    L.append("")
    L.append("| 目录 | 唯一源文章 | 已完成 | 待处理 | 处理中 |")
    L.append("|---|---:|---:|---:|---:|")
    for dr, n, du, pu, pru in dir_rows:
        L.append("| %s | %d | %d | %d | %d |" % (dr, n, du, pu, pru))
    L.append("")
    L.append("## 3. 质量门与累计结果")
    L.append("")
    L.append("- 版本：%s；degraded：%s" % (dict(ver), dict(deg)))
    L.append("- 三轴（全部 done %d）：%s" % (len(done), dict(axes)))
    L.append("- 三轴（唯一 done %d）：%s" % (len(done_unique), dict(axes_u)))
    L.append("- 带 blocked：%d；带 COVERAGE_WARNING：%d；falsified 累计：%d；GATE PASS 日志：%d/%d" % (blocked_n, warn_n, fals, gate_pass, len(done)))
    L.append("- 未闭合 blocked 声明：%d；缺 7 节：%d；缺报告/数据：%d；X 路径可疑行：%d；源文件被改：%d" % (unbound, miss_sec, missing_files, xleak, len(changed_sources)))
    L.append("- 去重体检：未标注重复组 %d；pending 中带 duplicate_of %d" % (len(unannotated), len(pend_dup)))
    L.append("")
    L.append("## 4. 待处理风险分布与下一批入口")
    L.append("")
    L.append("- pending 风险分：高(≥60) %d / 中(40–59) %d / 低(<40) %d" % (high, mid, low))
    L.append("- 下一批候选（按风险分，实际以 `_work/_batch.json` 为准）：")
    for it in pend_sorted[:5]:
        L.append("  - [%s] %s" % ((it.get("risk") or {}).get("score"), it["slug"]))
    L.append("")
    L.append("## 5. 复盘结论")
    L.append("")
    if issues:
        L.append("**存在需处理项（%d）**：" % len(issues))
        for x in issues: L.append("- %s" % x)
    else:
        L.append("- **通过**：未发现硬性问题。")
    if warnings:
        L.append("")
        L.append("**提示（%d）**：" % len(warnings))
        for x in warnings: L.append("- %s" % x)
    L.append("")
    L.append("> 复盘节奏：每批 checkpoint 后运行本脚本；每 5 批运行 `dedup.py --root <vault>` 扫描新重复；每批后运行 `dd_eval.py` 与 `handoff_gen.py`。")
    text = "\n".join(L) + "\n"
    (DD / "_REVIEW.md").write_text(text, encoding="utf-8", newline="\n")
    logp = DD / "_work" / "review_log.md"
    logp.parent.mkdir(parents=True, exist_ok=True)
    with open(logp, "a", encoding="utf-8", newline="\n") as f:
        f.write("- %s | uniq_src %d | done %d (uniq %d) | proc %d | pending %d | blocked %d | unbound %d | miss_sec %d | unannotated_dup %d | issues %d | warnings %d\n" % (
            now(), len(uniq_src), len(done), len(done_unique), len(proc), len(pend), raw.get("blocked", 0), unbound, miss_sec,
            len(unannotated), len(issues), len(warnings)))
    if not args.quiet:
        print(text)
    if issues: return 1
    if warnings and args.strict: return 2
    return 0


def _identity_urls(md):
    import common
    return common.source_urls(md)


def _canon(u):
    import common
    return common.canon_url(u)


if __name__ == "__main__":
    sys.exit(main())
