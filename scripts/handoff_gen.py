#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate / verify the automatic handoff block in _DD_Reports/_HANDOFF.md.

The block is deterministic: its timestamp comes from the data files, not from the
clock, so `--check` only fails when something actually changed and the handoff was
not regenerated. Existing manual notes are preserved; only the marked block is
replaced.

Usage:
  python handoff_gen.py --root <vault> [--write|--check|--print]
Exit: 0 ok/fresh, 1 stale (--check), 2 error.
"""
import argparse, hashlib, json, os, re, sys
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import dd_dir, load_json, load_manifest, now, resolve_root

BEGIN = "<!-- DD:AUTO:BEGIN -->"
END = "<!-- DD:AUTO:END -->"


def latest_eval(DD):
    ev = sorted((DD / "_evals").glob("*.json")) if (DD / "_evals").exists() else []
    ev = [p for p in ev if p.name != "baseline.json"]
    return load_json(ev[-1]) if ev else None


def build_block(root):
    DD = dd_dir(root)
    man = load_manifest(root)
    st = load_json(DD / "_state.json", {}) or {}
    ev = latest_eval(DD)
    counts = man.get("counts") or {}
    dedup = man.get("dedup_review") or {}
    items = man["items"]
    done = [it for it in items if it["status"] == "done"]
    uniq_done = [it for it in done if not it.get("duplicate_of")]
    proc = [it for it in items if it["status"] == "processing"]
    pend = [it for it in items if it["status"] == "pending"]
    uniq_src = [it for it in items if it["status"] != "skipped" and not it.get("duplicate_of")]
    snapshot_src = "%s|%s|%s|%s" % (man.get("generated_at"), st.get("updated_at"), (ev or {}).get("generated_at"), counts)
    snapshot = "dd-" + hashlib.sha1(snapshot_src.encode()).hexdigest()[:12]
    ts = max([x for x in [man.get("generated_at"), st.get("updated_at"), (ev or {}).get("generated_at")] if x] or [now()])
    nextb = st.get("next_batch") or [it["slug"] for it in sorted(pend, key=lambda x: (-(x.get("risk") or {}).get("score", 0), x["path"].lower()))[:5]]
    lines = [BEGIN]
    lines.append("> **最新交接（自动生成 %s）**" % ts)
    lines.append("> - Owner：尽调项目 Owner（本机流水线维护者）；snapshot_id：`%s`" % snapshot)
    lines.append("> - 状态：**进行中，未完成**；唯一源文章 %d，唯一完成 %d，处理中 %d，待处理 %d，blocked %d。" % (
        len(uniq_src), len(uniq_done), len(proc), len(pend), counts.get("blocked", 0)))
    lines.append("> - 计数：`total %d / done %d（含重复报告 %d）/ pending %d / processing %d / skipped %d / blocked %d`；`_state.json` batches=%s remaining=%s。" % (
        counts.get("total", len(items)), counts.get("done", len(done)), len(done) - len(uniq_done), counts.get("pending", len(pend)),
        counts.get("processing", len(proc)), counts.get("skipped", 0), counts.get("blocked", 0), st.get("batches_completed"), st.get("remaining")))
    lines.append("> - 去重：已合并 %s 组；累计转 skipped 的重复 %s 条；已完成重复报告保留审计、不计唯一完成。" % (
        dedup.get("groups", 0), dedup.get("pending_to_skipped", 0)))
    if ev:
        lines.append("> - Evals：硬性检查 %d/%d 通过；有硬性失败文章 %d；Gate 日志通过率 %.4f；平均溯源 %.4f；平均一手来源 %.4f。" % (
            ev.get("hard_passed", 0), ev.get("hard_checks", 0), ev.get("articles_with_hard_failures", -1),
            ev.get("gate_pass_rate", 0), ev.get("mean_provenance", 0), ev.get("mean_primary_source", 0)))
        lines.append("> - Eval 回归：%s" % ("；".join(ev["baseline"].get("regressions") or []) or "无"))
    else:
        lines.append("> - Evals：尚未运行（`dd_eval.py`）。")
    lines.append("> - 定期复盘：`_DD_Reports/_REVIEW.md`（每批 checkpoint 后运行 `periodic_review.py`）。")
    lines.append("> - 人工签核：**pending**（自动任务不替代人工签核；不得伪造 reviewer/approved）。")
    lines.append("> - 待办/未决：见 `_REVIEW.md` §5 与 `_WORKFLOW_AUDIT.md`；连续两次同一待办升级为阻断项。")
    lines.append("> - 下一批（5 篇）：%s" % "；".join("`%s`" % s for s in nextb))
    lines.append("> - 下一动作：`python _DD_Reports/_work/b40_prep.py > _DD_Reports/_work/next_prep.out` → 逐篇 prepare/probe/extract/seed → spec → build_report → gate → note → `batch_close.py`。")
    lines.append(END)
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--print", dest="do_print", action="store_true")
    args = ap.parse_args()
    root = resolve_root(args.root)
    p = dd_dir(root) / "_HANDOFF.md"
    block = build_block(root)
    if args.check:
        if not p.exists():
            print("HANDOFF missing"); return 1
        t = p.read_text(encoding="utf-8")
        m = re.search(re.escape(BEGIN) + r"(.*?)" + re.escape(END), t, re.S)
        if not m:
            print("HANDOFF has no auto block"); return 1
        cur = BEGIN + m.group(1) + END
        if cur.strip() != block.strip():
            print("HANDOFF auto block is stale; run handoff_gen.py --write"); return 1
        print("HANDOFF auto block fresh"); return 0
    if args.write:
        t = p.read_text(encoding="utf-8") if p.exists() else "# 交接文档\n"
        if BEGIN in t and END in t:
            t = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END), lambda _: block, t, flags=re.S)
        else:
            # insert after the leading manual block, before the initial-handoff line if present
            marker = "> 初始交接时间"
            if marker in t:
                t = t.replace(marker, block + "\n\n" + marker, 1)
            else:
                t = t.rstrip() + "\n\n" + block + "\n"
        p.write_text(t, encoding="utf-8", newline="\n")
        print("wrote auto handoff block to %s" % p)
        return 0
    print(block)
    return 0


if __name__ == "__main__":
    sys.exit(main())
