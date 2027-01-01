# clipping-dd（公众号 / Obsidian 剪藏批量尽调与复用智能层）

[English](README.md) | 简体中文

**面向本地 Markdown 剪藏的可续跑、可审计尽调工作流，叠加 v5 复用智能层。**

> 对外名称：**clipping-dd**；仓库与 Skill id `wechat-clipping-dd` 为历史兼容保留（工作流本身不绑定来源平台，可处理任意本地 Markdown 剪藏）。与腾讯、微信等平台无关联、未获背书；详见 [COPYRIGHT.md](COPYRIGHT.md)。

- **当前版本**：`0.4.0-beta`（2027-01-01）—— 34/34 Evals；v0.4 新增方法论契约（`C/π/T/R`）、本地证据层、候选队列 + golden benchmark、verification v2（`auto_verified` / `human_approved`）、组件选型评分卡与 skill 深度路由。因真实人审签核仍为 `pending`，按 Q14 保持 beta。
- **许可证**：Apache License 2.0（见 `LICENSE`、`NOTICE`）。
- **Skill 入口**：`SKILL.md`（Claude Code / Codex / OpenCode / Agent Skills 兼容；`name: wechat-clipping-dd`）。

## 核心能力

### v4 尽调底座（冻结兼容）

- **全量 triage 与增量 `--diff`**：`_manifest.json` 记录 slug / sha256 / 链接 / 状态；新增与变更剪藏增量吸收；零增量重跑字节幂等。
- **批次循环（BATCH_SIZE=5）**：`triage → next → prepare/probe/extract/seed → spec → build_report → gate → note → checkpoint → batch_close`。
- **单篇七步**：材料接收建档 → 声明拆解（可验证声明 vs vague）→ 来源溯源 → 跨源交叉验证 → 账号与传播分析 → 三轴红旗（事实/证据/意图）→ 固定 7 节报告落盘。
- **质量门与账本**：`gate` 重算 metrics、校验 source sha256、7 节完整、blocked 绑定尝试记录；`_data/<slug>.json` 为可复算账本；`_attempts/<slug>.log` 记录尝试证据。
- **运维闭环**：`dedup.py`、`periodic_review.py`、`dd_eval.py`、`handoff_gen.py`、`workflow_audit.py`、`batch_close.py`。

### v5 复用智能层（sidecar，不覆盖旧报告）

- **紧凑 spec**：`article_pack.py` 生成带缓存的 `pack.json/md`；`dd_spec_v5` ≤ 8,192 B 且满足语义下限（summary ≥200 字、quote ≥24 字、axis_basis ≥25 字、risks ≥16 字）；`spec_lint.py` 校验字段、裁决、三轴、`blocked_ref` 逐字等于 item 文本、证据引用与 source sha。
- **复用资产层**：`reuse_prescreen.py` 零 token 预筛（high 0.85 / medium 0.75）→ `reuse_build.py` 生成 `_reuse/<slug>.md` 六块 A–F 与 `_data/<slug>.reuse.json` → `reuse_index.py`（`_REUSE_INDEX.md`）→ `reuse_eval.py`（8 项硬检查）。
- **Skill 蒸馏**：`skill_pipeline.py` 固定调用 `longform-to-skill` v1.4.7：`prepare` → `verify`（lint / ground-check / license-scan 三闸门）→ A/B 双盲 → `finalize`（grounding/source 留包外；三闸门全过且无冗余预警才标 `verified`）。
- **知识图谱 / 本体 v0.1**：`graph_build.py` 产出 `_graph/ontology.md`、`nodes.jsonl`、`edges.jsonl`、`graph.jsonld`、`stats.json`、`stats.md`；`graph_eval.py` 10 项硬检查。
- **11 项闭环审计**：`workflow_audit.py` 在原有 7 项之外增加复用层完整性、Skill 产物证据、图谱完整性、Token/成本回归；`batch_close.py` 自动刷新复用与图谱增量。
- **运行时与治理**：`env_probe.py`、`route_task.py`（T0–T3 + skill-depth 映射）、`review_packet.py`、`goal_verify.py`（作者 DoD / 新用户验收）。

### v0.4 方法论与 Skill 生命周期层（beta）

- `methodology_layer.py`：为每篇复用 spec 生成 `_methodology/<slug>.json`（`C/π/T/R`、archetype、L1/L2/L3、quick/standard/deep 深度）；本地 SQLite evidence 检索与主题簇；`priority/backlog/concept_only/reject/verified` 队列；60 例 golden benchmark（30 正/30 负、20% holdout、标签 `provisional_auto`）；组件评分卡校验。
- `verification_v2.py` + `skill_pipeline.py`：旧 `skill_record.json` 不重写，新增 `verification_v2.json`（`auto_verified_legacy` → `auto_verified` → `human_approved`）；真实人审需 `--reviewer-name` + `--reviewed-at`，否则禁止 `human_approved`；finalize 自动刷新 graph/audit/handoff（若有图谱产物）。
- 参考：`references/component-selection.md`、`references/methodology-layer.md`。

## 安全、版权与合规边界（请先读）

- **仅在本地运行**：只读取用户本地合法持有的 Markdown 剪藏，全部输出写回本地 `_DD_Reports/`；不托管、不上传、不抓取、不批量下载、不再分发第三方正文。
- **不绕过限制**：不绕过登录、验证码、付费墙、DRM、Cookie/Token 注入或代理池；`401/403/429/captcha/超时` 如实记 `access_blocked` / `needs_manual_browser`。
- **仓库不含第三方正文**：只提交代码、文档、schema 与合成夹具；不要提交真实剪藏、生成报告、`_cache`、`_data` 业务数据。
- **商标与非关联**：与腾讯、微信、Obsidian 等平台无关联、未获背书；平台名称仅用于说明剪藏来源/触发词；GitHub description/topics 使用中性 `clipping-dd` 表述。
- **用户责任**：公开分享报告前确认权利并删除受版权保护的引文/图片。详见 [COPYRIGHT.md](COPYRIGHT.md) 与 `references/copyright-safety.md`（含投诉/DMCA 处理流程）。

## 快速开始

```bash
# Python 3.8+；探针/解析需要 requests、PyYAML；Node.js 仅用于可选的 skill 蒸馏 vendor 步骤
export DD_ROOT=/path/to/Clippings        # Windows PowerShell: $env:DD_ROOT='<vault path>'
# 或所有命令加 --root

python scripts/env_probe.py --root "$DD_ROOT" --json     # 运行时环境探测 -> _work/env-report.json
python -I evals/run_evals.py                             # 34/34 回归测试

python scripts/dd_pipeline.py triage --diff
python scripts/dd_pipeline.py next --n 5
# 每篇（v5 紧凑流程）：
#   prepare -> probe -> extract -> seed
#   article_pack.py -> evidence_registry.py
#   dd_spec_v5 + reuse_spec_v5 -> spec_lint --strict
#   build_report.py -> gate -> note -> reuse_build.py
python scripts/dd_pipeline.py checkpoint
python scripts/batch_close.py --root "$DD_ROOT"
python scripts/baseline_v4.py --root "$DD_ROOT" --write --rebase --reason "batch N closed"
python scripts/handoff_gen.py --root "$DD_ROOT" --write --check
```

## 目录结构

```text
SKILL.md                   Agent Skills 入口（触发说明、流程契约、许可证与署名）
README.md                  英文主页（GitHub 默认展示）
README.zh-CN.md            中文说明（本文件）
COPYRIGHT.md               版权、商标、非关联与投诉/DMCA 处理政策
LICENSE / NOTICE           Apache-2.0 全文 + 署名与第三方声明
VERSION / CHANGELOG.md     版本 0.4.0-beta 与变更记录
scripts/                   可部署脚本（见下表）
schemas/                   dd_spec / reuse_spec / graph 的 JSON Schema
references/                政策、运维手册、可复现安装、任务路由、script manifest、版权安全等
evals/                     34 项回归评测（E1–E34）与 golden cases
tests/                     合成夹具与样例
```

## 脚本一览（`scripts/`）

| 脚本 | 作用 |
|---|---|
| `dd_pipeline.py` | triage（--diff，零增量字节幂等）/ next / prepare / probe / extract / seed / gate / note / checkpoint / status |
| `build_report.py` | spec → `_data/<slug>.json` + 固定 7 节 `<slug>.dd.md`（v4/v5 兼容） |
| `article_pack.py` | 解析原文生成带缓存紧凑 pack（pack.json/md，剪枝排除目录） |
| `evidence_registry.py` | 批量 URL probe / Wayback CDX → evidence ID 与访问记录 |
| `spec_lint.py` | `dd_spec_v5` / `reuse_spec_v5` 字段与语义校验（含 blocked_ref 逐字等于 item 文本） |
| `reuse_prescreen.py` | 零 token 复用预筛（high 0.85 / medium 0.75） |
| `reuse_build.py` | 渲染 `_reuse/<slug>.md` 六块卡 + `_data/<slug>.reuse.json` |
| `reuse_index.py` | 可复算复用索引 `_REUSE_INDEX.md` / `_data/_reuse_index.json` |
| `reuse_eval.py` | 复用层 8 项硬检查 |
| `skill_pipeline.py` | 固定版本调用 `longform-to-skill`：prepare / verify / finalize / status（写 verification v2；human_approved 必须真人） |
| `methodology_layer.py` | v0.4 方法论契约 `C/π/T/R` + L1/L2/L3、证据 DB/查询、候选队列、golden benchmark、组件评分卡校验 |
| `verification_v2.py` | v0.4 Skill 验证账本：旧记录迁移为 `auto_verified_legacy`、报告计数、不重写旧 `skill_record.json` |
| `graph_build.py` | 构建 `_graph/`（本体、节点/边 JSONL、JSON-LD、统计、互补候选） |
| `graph_eval.py` | 图谱 10 项硬检查 |
| `workflow_audit.py` | 11 项长期运营闭环审计（写 `_WORKFLOW_AUDIT.md`，保持 manual pending） |
| `batch_close.py` | 批次固定收尾（checkpoint → 复盘 → dd_eval → 复用/图谱增量 → 交接 → 11 项审计） |
| `dedup.py` | 去重扫描 / `--apply` |
| `periodic_review.py` | 每批定期复盘（写 `_REVIEW.md`） |
| `dd_eval.py` | 输出级 Evals 分数卡 + 基线回归（幂等快照） |
| `handoff_gen.py` | 确定性交接自动块（`--write/--check`） |
| `baseline_v4.py` | v4 冻结基线快照校验 / 代际 rebase |
| `plan_lint.py` | 规划 / 配置 / 阶段 / 产物一致性校验 |
| `goal_verify.py` | 作者 DoD / 新用户验收总检（自动区分模式，动态读 VERSION） |
| `env_probe.py` | 运行时环境探测并写 `_work/env-report.json` |
| `route_task.py` | 确定性 T0–T3 任务分级路由与预算；`--skill-depth quick|standard|deep` 映射 T1/T2/T3 |
| `review_packet.py` | 生成 review packet（证据/命令/环境/确定性自审/风险样本/交叉评审） |
| `schema_check.py` / `common.py` | JSON Schema 校验器 / 公共工具（原子写、锁重试） |

## 评测与验收

- `python -I evals/run_evals.py`：**34/34 PASS**（E1–E34；E3 含零增量 triage 字节幂等，E12 含 blocked_ref item 文本一致性，E29–E34 覆盖组件选型、verification v2、方法论契约、证据层、队列+benchmark、skill-depth 路由）。
- `python scripts/workflow_audit.py --root "$DD_ROOT"`：**11/11 PASS**；`manual_review_status` 保持真实 `pending`。
- `python scripts/goal_verify.py --root "$DD_ROOT" --skill-dir <skill dir> --new-user --require-tag`：新用户验收不依赖作者 P0–P6/goal_state。
- `plan_lint --require-tag --check-handoff`：14/14；`baseline_v4 --check`：BASELINE OK；`handoff_gen --check`：fresh。

## 可复现安装与发布

- 从 tag `v0.4.0-beta` / release 资产 `clipping-dd-0.4.0-beta.zip` 获取源码；先跑 `python scripts/env_probe.py --json` 与 `python -I evals/run_evals.py`（34/34），再指向自己的 `DD_ROOT`；`0.4.0` final 需真人 reviewer 签核，未完成前保持 beta。
- 完整步骤、确定性边界与最低检查单见 `references/reproducibility.md`；长队列批次运维见 `references/batch-operations.md`；任务路由见 `references/task-routing.md`；版权风控见 `references/copyright-safety.md`。

## 许可证与署名（Apache-2.0，重要）

Copyright 2026 **lachowkinman-bot (WenMoo)**。本仓库以 **Apache License 2.0** 授权（全文见 `LICENSE`；版权与第三方声明见 `NOTICE`）。

> **非作者本人用于分发、转载、改编、集成或商业用途时，必须显著注明出处与作者署名**（含作者名与本仓库链接），并保留 `NOTICE` 完整内容。仅标注「Apache-2.0」或「开源授权」不足以满足要求；非商业使用（研究、教学、评估）同样应保留 `NOTICE` 与署名。推荐格式见 `NOTICE`，例如：
> “Based on clipping-dd / wechat-clipping-dd by lachowkinman-bot (https://github.com/lachowkinman-bot/wechat-clipping-dd)”。

P4 Skill 蒸馏固定调用 **longform-to-skill v1.4.7**（Apache-2.0，作者 lachowkinman-bot / WenMoo，https://github.com/lachowkinman-bot/longform-to-skill）；其衍生作品同样必须保留其 NOTICE 与署名。

参考文档：`references/reuse-policy.md`、`references/eval-policy.md`、`references/dedup-policy.md`、`references/workflow-cadence.md`、`references/dd-spec-prompt.md`、`references/batch-operations.md`、`references/reproducibility.md`、`references/task-routing.md`、`references/script-manifests.md`、`references/review-revision-policy.md`、`references/migration-rollback.md`、`references/copyright-safety.md`、`references/component-selection.md`、`references/methodology-layer.md`。
