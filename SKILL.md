---
name: wechat-clipping-dd
description: >-
  Use when running or improving resumable bulk due diligence over WeChat/Obsidian
  clippings (.md): building a manifest, triaging risk, deep-DD in batches of five,
  three-axis grading (facts/evidence/intent), claim-level verdicts with blocked
  evidence, provenance audits, dedup, periodic review, handoff snapshots, skill
  iteration and workflow review-revision. Triggers include 公众号剪藏、微信文章尽调、
  Obsidian Clippings、批量尽调、可续跑、三轴、证据轴、溯源、Evals、去重、定期复盘、
  定期交接、技能迭代、review-revision、新增内容、工作流复盘。
compatibility: Python 3.8+ standard library; optional network access for source probing.
metadata:
  requires:
    bins: ["python3 | python"]
    env: ["DD_ROOT (optional: clipping vault root)"]
---

# 公众号剪藏批量尽调（wechat-clipping-dd）

对 Obsidian/微信剪藏 `.md` 做可续跑、可审计的批量尽调。**脚本输出是权威**；本文件只定义流程与
约束，不重复脚本阈值。

## 边界（不可削弱）

- 允许目录：`Inbox`、`MTF`、`OverseasRules`、`ZIXUN` 与根目录 `*.md`。
- **严格排除 `Clippings\X`**：所有遍历器显式剪枝；禁止读取、引用、修改其中任何文件。
- 原剪藏只读；triage 记 sha256，gate/eval 复核未被修改。
- 不绕过登录/验证码/Cookie 注入/代理池；`401/403/429/captcha` 记 `needs_manual_browser` /
  `access_blocked`，只有实际 2xx 且非验证页才算访问成功。
- 单一来源不得判事实轴绿；原文/论文自述不算独立证实。
- 非 vague `无法判定` 必须绑定 `blocked:true` + `blocked_ref`，并附已尝试 URL/命令/状态码。
- 任何“伪造访问、读取 X、修改原剪藏、空泛 blocked、漏 frontmatter、单一来源判全绿”均视为未完成。

## 快速开始

```bash
export DD_ROOT=/path/to/Clippings        # Windows: set DD_ROOT=F:\...\Clippings
python scripts/dd_pipeline.py triage --diff
python scripts/dd_pipeline.py next --n 5
# 每篇：prepare → probe → extract → seed → 写 spec → build_report → gate → note
python scripts/dd_pipeline.py checkpoint
python scripts/batch_close.py --root "$DD_ROOT"    # 复盘 + Eval + 交接 + 七项审计
```

产物：`_DD_Reports/_manifest.json`、`_state.json`、`<slug>.dd.md`、`_data/<slug>.json`、
`_attempts/<slug>.log`、`_work/`、`_evals/`、`_REVIEW.md`、`_HANDOFF.md`、
`_WORKFLOW_AUDIT.md`、`_WORKFLOW_CHANGELOG.md`。

## 单篇七步工作流

1. **材料接收与建档**：解析 YAML frontmatter 全部字段、文件名/路径、正文署名/转载/认证线索；
   记 sha256；探测网络/Wayback/浏览器能力，写降级等级 A/B/C；不可访问项写 `needs_manual_browser`。
2. **声明拆解**：机械提取数字、日期、引述、机构、因果；保留可独立验证的客观声明，纯价值判断
   标 `vague`；每条 checkable 记原文、类型、分母、时间窗、来源归因。
3. **来源溯源**：定位 primary/secondary/tertiary，优先原始发布方；证据必须本次实际 2xx 访问或
   本地可读；所有外链逐条 probe 并写 attempt log。
4. **跨源交叉验证**：至少 3 类独立渠道；分开 `source_consistent` 与 `independently_verified`；
   查 Wayback/CDX；逐项复算数字/百分比/下限/样本量/表格；口径缺失降级。
5. **账号与传播分析**：主体可识别性、作者可问责性、利益披露、标题与机构一致性、未披露商业
   合作、情绪操控、异常传播；无法核实至少意图轴黄。
6. **红旗分级**：三轴各红/黄/绿并附触发声明 ID；事实轴绿=核心声明有独立交叉支持且口径/时间线
   一致；证据轴绿=溯源完整率≥0.8 且原始来源可访问；意图轴绿=无未披露商业关联/情绪操控/署名可
   问责。整篇取最严但保留轴级细分。
7. **输出结论**：固定 7 节（执行摘要/归档与覆盖状态/声明级裁决表/交叉验证矩阵/账号与传播评估/
   待补证清单/自检评分）；`_data` 含可复算指标；`provenance_complete_rate<0.6` 或存在 blocked 时
   顶部 `COVERAGE_WARNING`。

## 批次循环（BATCH_SIZE=5）

`triage → next → 每篇七步 → build_report → gate → note → checkpoint → batch_close`。
每批更新 manifest/state 并输出剩余队列；预算耗尽即 checkpoint。`dd_version=v4` 且 done 跳过，
旧版重入队。全部队列清空才算完成。

## 七项长期运营闭环

| # | 能力 | 机制 | 证据 |
|---|---|---|---|
| 1 | 新增内容识别 | `triage --diff`（new/changed/removed）+ 夹具测试 | `_work/triage_diff.json` |
| 2 | 去重 | `dedup.py`（URL/sha/正文）`--apply`，processing 不动 | `_manifest.json dedup_review` |
| 3 | 定期复盘 | `periodic_review.py` 每批 + `_strict` | `_REVIEW.md`、`review_log.md` |
| 4 | 技能迭代 | 版本 + CHANGELOG + `evals/run_evals.py` 回测 | `VERSION`、`evals/` |
| 5 | 定期交接 | `handoff_gen.py`（snapshot_id、签核边界）`--check` | `_HANDOFF.md` |
| 6 | 溯源评估与 Evals | `dd_eval.py` 输出级分数卡 + 基线回归 | `_evals/latest.md` |
| 7 | 工作流 review-revision | `workflow_audit.py` 七项逐项 PASS/ATTENTION | `_WORKFLOW_AUDIT.md` |

节奏：每批 `batch_close`；每周增量与交接；每月 review-revision；每季度技能迭代评审；事件
（Eval FAIL、来源缺失、新风险模式、用户重启）立即审计并阻断交付。人工签核必须是真实
reviewer/时间，自动任务只负责扫描、留痕、门禁，禁止伪造。

## 脚本

| 脚本 | 作用 |
|---|---|
| `scripts/dd_pipeline.py` | triage/next/prepare/probe/extract/seed/gate/note/checkpoint/status |
| `scripts/build_report.py` | spec → `_data/<slug>.json` + 7 节 `.dd.md` |
| `scripts/dedup.py` | 通用去重扫描/应用 |
| `scripts/periodic_review.py` | 每批复盘 |
| `scripts/dd_eval.py` | 输出级 Evals + 基线回归 |
| `scripts/handoff_gen.py` | 确定性交接块 |
| `scripts/workflow_audit.py` | 七项闭环审计 |
| `scripts/batch_close.py` | 一批的固定收尾 |

## 自检与迭代

改动规则必须走：记录问题 → 最小改动 → 新增/更新 `evals/` 用例 → `python -I evals/run_evals.py`
全 PASS → before/after 对比 → 升版并在 CHANGELOG 记录。禁止无回测变更、禁止覆盖旧版。
