---
name: wechat-clipping-dd
description: >-
  Use for resumable bulk due diligence over local Markdown clippings
  (公众号/微信文章/Obsidian clippings): triage --diff (zero-diff
  byte-idempotent), risk batches of five, claim-level fact checking
  (facts/evidence/intent), 7-section reports, quality gates, provenance Evals,
  dedup, periodic review, handoff, skill iteration, workflow review-revision.
  Also covers the v5 reuse layer: article packs, zero-token prescreen, reuse
  cards/index, dd_spec_v5/reuse_spec_v5 (blocked_ref item-text parity),
  longform-to-skill distillation v1.4.7 (3 gates + A/B), knowledge graph /
  ontology v0.1 (JSON-LD, complements), cost ledger, 11-item audit, T0-T3
  routing, env_probe, review packets, reproducible installs; local-only
  copyright-safe posture (no scraping/bypass/redistribution). v0.4 methodology
  layer: methodology_spec_v1 C/π/T/R contract, L1/L2/L3 distillability, local
  evidence store, candidate queue, golden benchmark, verification_v2
  (auto_verified/human_approved), component scorecard, skill-depth routing.
  Triggers: 公众号剪藏、
  微信文章尽调、Obsidian Clippings、批量尽调、可续跑、事实核查、三轴、证据轴、
  溯源、Evals、去重、定期复盘、定期交接、技能迭代、review-revision、复用资产卡、
  复用层、预筛、Skill 蒸馏、知识图谱、本体、互补关系、11 项审计、成本回归、
  token 治理。Apache-2.0; non-author distribution/commercial use must credit
  lachowkinman-bot + repo link.
license: Apache-2.0
compatibility: Python 3.8+ standard library; optional network access for source probing; Node.js only for optional longform-to-skill vendor steps.
metadata:
  requires:
    bins: ["python3 | python"]
    env: ["DD_ROOT (optional: clipping vault root)"]
---

# 公众号剪藏批量尽调（wechat-clipping-dd）

对 Obsidian/微信剪藏 `.md` 做可续跑、可审计的批量尽调，并可叠加 **v5 复用智能层**（复用资产卡、
Skill 蒸馏、知识图谱、11 项闭环审计）。**脚本输出是权威**；本文件只定义流程与约束，不重复脚本阈值。

> 完整脚本清单、快速开始、检索关键词与许可证说明见 `README.md`（英文主页）与 `README.zh-CN.md`（中文）；版权/署名、第三方声明与投诉政策见 `COPYRIGHT.md`、`NOTICE`、`LICENSE`（Apache-2.0）。

## 边界（不可削弱）

- 允许目录：`Inbox`、`MTF`、`OverseasRules`、`ZIXUN` 与根目录 `*.md`。
- **严格排除 `Clippings\X`**：所有遍历器显式剪枝；禁止读取、引用、修改其中任何文件。
- 原剪藏只读；triage 记 sha256，gate/eval 复核未被修改。
- 不绕过登录/验证码/Cookie 注入/代理池；`401/403/429/captcha` 记 `needs_manual_browser` /
  `access_blocked`，只有实际 2xx 且非验证页才算访问成功。
- 单一来源不得判事实轴绿；原文/论文自述不算独立证实。
- 非 vague `无法判定` 必须绑定 `blocked:true` + `blocked_ref`，并附已尝试 URL/命令/状态码；`blocked_ref` 必须**逐字等于 `blocked_items[].item` 文本**（不能用 `BLK-01` id；0.3.1 起 `spec_lint` 直接拒收 id-only，因为 `build_report` 丢弃 id 而 `gate` 按 item 文本匹配）。
- 版权/合规边界：只处理用户本地合法持有的剪藏；仓库不分发原文、不绕过登录/验证码/付费墙/DRM/代理池；公开文档/description/topics/release 使用中性 `clipping-dd` 表述并避免平台商标；详见 `references/copyright-safety.md` 与 `COPYRIGHT.md`。
- 任何“伪造访问、读取 X、修改原剪藏、空泛 blocked、漏 frontmatter、单一来源判全绿”均视为未完成。
- 既有 v4 报告与 `_data/<slug>.json` 账本不重写；v5 新层只做 sidecar（`_reuse/`、`_data/*.reuse.json`、
  `_graph/`、`_skills/`、`_meta/`）。
- 人工签核必须真实：`manual_review_status` 保持 `pending`；自动任务只扫描、留痕、门禁，禁止伪造
  reviewer/approval 或把第三方模型中期核验当作真人签核。

## 快速开始

```bash
export DD_ROOT=/path/to/Clippings        # Windows: set DD_ROOT=<vault path>
python scripts/env_probe.py --json       # 运行时环境探测（_work/env-report.json）
python -I evals/run_evals.py             # 34 项回归（E1–E34）
python scripts/dd_pipeline.py triage --diff
python scripts/dd_pipeline.py next --n 5
# v4 每篇：prepare → probe → extract → seed → 写 spec → build_report → gate → note
# v5 紧凑批次：article_pack → evidence_registry → dd_spec_v5 + reuse_spec_v5 → spec_lint →
#             build_report → gate → note → reuse_build
python scripts/dd_pipeline.py checkpoint
python scripts/batch_close.py --root "$DD_ROOT"    # 复盘 + Eval + 复用/图谱增量 + 交接 + 11 项审计
python scripts/baseline_v4.py --root "$DD_ROOT" --write --rebase --reason "batch N closed"
python scripts/handoff_gen.py --root "$DD_ROOT" --write --check
```

产物：`_DD_Reports/_manifest.json`、`_state.json`、`<slug>.dd.md`、`_data/<slug>.json`、
`_attempts/<slug>.log`、`_work/`、`_evals/`、`_REVIEW.md`、`_HANDOFF.md`、`_WORKFLOW_AUDIT.md`、
`_WORKFLOW_CHANGELOG.md`；v5 侧：`_reuse/<slug>.md`、`_data/<slug>.reuse.json`、`_REUSE_INDEX.md`、
`_graph/{ontology.md,nodes.jsonl,edges.jsonl,graph.jsonld,stats.md}`、`_skills/<name>/`、
`_skills/_evidence/<name>/`、`_meta/`。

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

**每批固定收尾（0.3.1）**：`batch_close` → `baseline_v4 --write --rebase --reason "..."` → `handoff_gen --write/--check` → `plan_lint --require-tag --check-handoff` → `goal_verify`。零增量 `triage --diff` 字节幂等（不改 `_manifest.generated_at`），重复校验不再使 handoff stale 或基线漂移；有增量时必须先处理完再进入终局验收。
`dd_spec_v5` 初稿超 8,192 B 时按 `references/dd-spec-prompt.md` 压缩顺序处理（删可选 notes → summary 200–315 字 → 缩短 axis_basis/risks/notes；不得删 blocked attempts/证据引用）。

## v5 复用智能层（sidecar，不改 v4）

1. **紧凑 spec**：`article_pack.py` 生成 pack；`dd_spec_v5` ≤ 8,192 B 且满足语义下限（summary/quote/
   axis_basis/risks），`spec_lint.py` 校验；`evidence_registry.py` 生成 evidence ID 与访问记录。
2. **复用资产卡**：`reuse_prescreen.py`（零 token；阈值 high 0.85 / medium 0.75）→
   `reuse_build.py`（`_reuse/<slug>.md` 首行五要点 + A–F 六块；`reuse_spec_v5` 优先，其余规则 stub）→
   `reuse_index.py`（`_REUSE_INDEX.md` 可复算）→ `reuse_eval.py`（8 项硬检查）。
3. **Skill 蒸馏**：`skill_pipeline.py` 固定版本调用 `longform-to-skill` v1.4.7：
   `prepare` → `verify`（lint / ground-check / license-scan 三闸门）→ `eval-skill` A/B 双盲 →
   `finalize`（干净技能包 + `skill_record.json`；grounding/source 留包外证据目录；v0.4 起同时写
   `verification_v2.json`：三闸门全过且 A/B 不触发冗余预警才可 `auto_verified`，真实 reviewer
   签核才可 `human_approved`；旧 `verified` 迁移为 `auto_verified_legacy`）。
4. **知识图谱 / 本体 v0.1**：`graph_build.py` 产出 `_graph/ontology.md`、`nodes.jsonl`、`edges.jsonl`、
   `graph.jsonld`、`stats.json`、`stats.md`；脚本召回 `complements` 候选，LLM 仅按封闭词表带证据
   裁决；仅 accepted 且有 rationale + ≥2 evidence_refs 的候选落边；`graph_eval.py` 10 项硬检查。
5. **成本与门禁**：`_meta/reuse_cost_log.jsonl` 记录 proxy 成本（每批 ≤ 60,000 B / 40 calls；单篇
   dd_spec ≤ 8,192 B；均值不高于 v4 基线）；`batch_close.py` 在收尾中自动刷新复用与图谱增量。

## v0.4 方法论与 Skill 生命周期层（sidecar，beta）

1. **方法论契约**：`methodology_layer.py build/check` 为每个 `reuse_spec_v5` 生成
   `_DD_Reports/_methodology/<slug>.json`（`methodology_spec_v1`）：`C/π/T/R`、`archetype`、
   资产级 `L1/L2/L3`、`distill_depth`（quick/standard/deep 映射 T1/T2/T3）；禁止空契约。
2. **本地证据层**：`methodology_layer.py evidence/query` 用标准库 SQLite 建重写资产元数据索引；
   不存原文、不接外部向量库/嵌入服务；`clusters.json` 仅作主题候选；严格不读 `X`。
3. **候选队列 + 基准**：`queue` 输出 `priority/backlog/concept_only/reject/verified`；
   `benchmark-init --size 60` 输出 30 正 + 30 负、20% holdout、`provisional_auto` 标签并保持
   `human_review_status=pending`；`benchmark-eval` 计算 recall/false priority/三跑一致率。
4. **验证账本**：`verification_v2.py` 把旧 `skill_record.json` 迁移为 `auto_verified_legacy` 侧车
   （不重写旧记录）；`skill_pipeline.py finalize --status auto_verified` 走三闸门+A/B；
   `human_approved` 必须真实 `--reviewer-name` + `--reviewed-at`，否则拒绝。
5. **组件选型**：`references/component-selection.md` + 组件评分卡；只按能力单元复用许可证明确的
   设计/模块，不整包引入；pydstl/SkillRL 不进代码复用池。
6. **发布门**：无真人 reviewer 签核时最高 `0.4.0-beta`；`0.4.0` final 需 60 例基准 + 宿主 smoke +
   真实 reviewer 12 例抽检/技能签核。详见 `references/methodology-layer.md`。

## 十一项长期运营闭环

| # | 能力 | 机制 | 证据 |
|---|---|---|---|
| 1 | 新增内容识别 | `triage --diff`（new/changed/removed）+ 夹具测试 | `_work/triage_diff.json` |
| 2 | 去重 | `dedup.py`（URL/sha/正文）`--apply`，processing 不动 | `_manifest.json dedup_review` |
| 3 | 定期复盘 | `periodic_review.py` 每批 + `_strict` | `_REVIEW.md`、`review_log.md` |
| 4 | 技能迭代 | 版本 + CHANGELOG + `evals/run_evals.py` 回测 | `VERSION`、`evals/` |
| 5 | 定期交接 | `handoff_gen.py`（snapshot_id、签核边界）`--check` | `_HANDOFF.md` |
| 6 | 溯源评估与 Evals | `dd_eval.py` 输出级分数卡 + 基线回归（幂等快照） | `_evals/latest.md` |
| 7 | 工作流 review-revision | 变更记录 + 31 天内修订 | `_WORKFLOW_CHANGELOG.md` |
| 8 | 复用层完整性 | `reuse_eval.py` 8 项硬检查 | `_REUSE_INDEX.md`、`_data/_reuse_index.json` |
| 9 | Skill 产物证据 | verified `skill_record.json`（三闸门 + A/B）+ grounding 包外 + P4 验证 | `_skills/<name>/skill_record.json` |
| 10 | 图谱完整性 | `graph_eval.py` 10 项硬检查（0 悬空 / 100% provenance / 无矛盾） | `_graph/`、P5 验证 |
| 11 | Token / 成本回归 | 成本账本字段、批次预算、单篇上限与 v4 基线均值 | `_meta/reuse_cost_log.jsonl` |

节奏：每批 `batch_close`；每周增量与交接；每月 review-revision；每季度技能迭代评审；事件
（Eval FAIL、来源缺失、新风险模式、用户重启）立即审计并阻断交付。人工签核必须是真实
reviewer/时间，自动任务只负责扫描、留痕、门禁，禁止伪造。

## 脚本

| 脚本 | 作用 |
|---|---|
| `scripts/dd_pipeline.py` | triage/next/prepare/probe/extract/seed/gate/note/checkpoint/status |
| `scripts/build_report.py` | spec → `_data/<slug>.json` + 7 节 `.dd.md`（v4/v5 兼容） |
| `scripts/article_pack.py` | 原文解析与带缓存紧凑 pack（pack.json/md） |
| `scripts/evidence_registry.py` | 批量 URL probe / Wayback CDX → evidence ID |
| `scripts/spec_lint.py` | `dd_spec_v5` / `reuse_spec_v5` 校验 |
| `scripts/reuse_prescreen.py` | 零 token 复用预筛 |
| `scripts/reuse_build.py` | 复用资产卡 + `_data/<slug>.reuse.json` |
| `scripts/reuse_index.py` | `_REUSE_INDEX.md` / 可复算索引 JSON |
| `scripts/reuse_eval.py` | 复用层 8 项硬检查 |
| `scripts/skill_pipeline.py` | longform-to-skill 固定版本封装（prepare/verify/finalize/status；写 verification v2） |
| `scripts/methodology_layer.py` | v0.4 方法论契约、证据库、候选队列、基准、组件评分卡校验 |
| `scripts/verification_v2.py` | v0.4 Skill 验证账本迁移/报告（不重写旧 skill_record） |
| `scripts/graph_build.py` | 图谱 / 本体 / JSON-LD / 互补候选 |
| `scripts/graph_eval.py` | 图谱 10 项硬检查 |
| `scripts/dedup.py` | 通用去重扫描/应用 |
| `scripts/periodic_review.py` | 每批复盘 |
| `scripts/dd_eval.py` | 输出级 Evals + 基线回归（幂等） |
| `scripts/handoff_gen.py` | 确定性交接块 |
| `scripts/workflow_audit.py` | 十一项闭环审计 |
| `scripts/batch_close.py` | 一批的固定收尾（含复用/图谱增量刷新） |
| `scripts/baseline_v4.py`、`scripts/plan_lint.py`、`scripts/goal_verify.py` | 基线快照、一致性检查、总验收 |
| `scripts/common.py`、`scripts/schema_check.py` | 公共工具与 JSON Schema 校验器 |

参考文档：`references/reuse-policy.md`（复用与许可决策）、`references/eval-policy.md`（评测与门禁）、
`references/dedup-policy.md`（去重口径）、`references/workflow-cadence.md`（运营节奏）、
`references/dd-spec-prompt.md`（`dd_spec_v5` 撰写约束）、`references/batch-operations.md`
（长队列批次运维与常见 lint 错误）、`references/reproducibility.md`（安装、验收与确定性边界）、
`references/task-routing.md`（T0–T3 路由与预算）、`references/script-manifests.md`（脚本 manifest）、
`references/review-revision-policy.md`（确定性自审与交叉评审阶梯）、`references/migration-rollback.md`
（迁移/回滚）、`references/copyright-safety.md`（版权/商标/DMCA 风险与公开仓库规则）、
`references/component-selection.md`、`references/methodology-layer.md`。

## 自检与迭代

改动规则必须走：记录问题 → 最小改动 → 新增/更新 `evals/` 用例 → `python -I evals/run_evals.py`
全 PASS（当前 34/34）→ before/after 对比 → 升版并在 CHANGELOG 记录 → 同步部署副本。禁止无回测
变更、禁止覆盖旧版。

## 许可证与署名（Apache-2.0，重要）

本技能以 **Apache License 2.0** 授权（全文见 `LICENSE`；版权、署名与第三方工具声明见 `NOTICE`）。
Copyright 2026 **lachowkinman-bot (WenMoo)**；仓库：https://github.com/lachowkinman-bot/wechat-clipping-dd 。

- **非作者本人**（含公司、组织、机构、团队或个人）将本技能、其修改或衍生作品用于**分发、转载、
  改编、集成或商业用途**时，必须在产品界面、文档、README、发行说明或随附文件中**显著注明出处与
  作者署名**（含作者名与本仓库链接），并保留 `NOTICE` 完整内容。
- 仅标注「Apache-2.0」或「开源授权」概括不足以满足要求；非商业使用（研究、教学、评估）同样应
  保留 `NOTICE` 与署名。推荐格式见 `NOTICE`，例如：
  “Based on wechat-clipping-dd by lachowkinman-bot
  (https://github.com/lachowkinman-bot/wechat-clipping-dd)”。
- P4 Skill 蒸馏固定调用 `longform-to-skill` v1.4.7（Apache-2.0，作者 lachowkinman-bot / WenMoo，
  https://github.com/lachowkinman-bot/longform-to-skill）；其衍生作品同样必须保留其 NOTICE 与署名。
