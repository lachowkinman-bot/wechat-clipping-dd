# wechat-clipping-dd

**公众号 / Obsidian 剪藏批量尽调与复用智能层技能**（WeChat / Obsidian clipping due diligence,
reuse intelligence, skill distillation, knowledge graph, evals & workflow audit）。

对 Obsidian / 微信剪藏 `.md` 做可续跑、可审计的批量尽调：全量 triage → 风险分批（5 篇/批）→
声明级事实核查（三轴：事实 / 证据 / 意图）→ 7 节报告与质量门 → 溯源 Evals → 去重 / 定期复盘 /
交接 / 11 项工作流审计；并在不改写既有 v4 报告与账本的前提下，叠加 **v5 复用智能层**：
article pack、零 token 复用预筛、复用资产卡与索引、`reuse_spec_v5`、Skill 蒸馏
（固定调用 `longform-to-skill` v1.4.7，三闸门 + A/B 实测）、知识图谱 / 本体 v0.1（JSONL +
JSON-LD + `complements` 裁决）、Token/成本账本与 11 项闭环审计。

- **当前版本**：`0.3.0`（2026-12-23；新增环境探测 `env_probe.py`、任务分级路由 `route_task.py`、确定性自审 `review_packet.py`、新用户验收模式与文档/脚本 manifest 一致性门，缓存键含 `schema_version`，原子写+收尾锁；28 项 Evals）
- **许可证**：Apache License 2.0（见 `LICENSE`、`NOTICE`）
- **Skill 入口**：`SKILL.md`（Claude Code / OpenCode / Agent Skills 兼容；`name: wechat-clipping-dd`）
- **检索关键词 / Topics**：wechat-clipping-dd、公众号剪藏、微信文章尽调、Obsidian Clippings、批量尽调、
  事实核查、三轴、证据轴、溯源、Evals、去重、定期复盘、定期交接、技能迭代、review-revision、
  复用资产卡、复用层、预筛、reuse_spec_v5、dd_spec_v5、Skill 蒸馏、longform-to-skill、知识图谱、
  本体、complements、11 项审计、成本回归、token 治理、due diligence、provenance、knowledge graph

## 核心能力

### v4 尽调底座（冻结兼容）

- **全量 triage 与增量 `--diff`**：`_manifest.json` 记录 slug / sha256 / 链接 / 状态；新增与变更剪藏增量吸收。
- **批次循环（BATCH_SIZE=5）**：`triage → next → prepare/probe/extract/seed → spec → build_report → gate → note → checkpoint → batch_close`。
- **单篇七步**：材料接收建档 → 声明拆解（可验证声明 vs vague）→ 来源溯源 → 跨源交叉验证 →
  账号与传播分析 → 三轴红旗（事实/证据/意图）→ 固定 7 节报告落盘。
- **质量门与账本**：`gate` 重算 metrics、校验 source sha256、7 节完整、blocked 绑定尝试记录；
  `_data/<slug>.json` 为可复算账本；`_attempts/<slug>.log` 记录尝试证据。
- **运维闭环**：`dedup.py`、`periodic_review.py`、`dd_eval.py`（基线回归）、`handoff_gen.py`、
  `workflow_audit.py`、`batch_close.py`。

### v5 复用智能层（P0–P6，sidecar 不覆盖旧报告）

- **紧凑 spec**：`article_pack.py` 生成带缓存的 `pack.json/md`；`dd_spec_v5`（≤ 8,192 B + 语义下限）；
  `spec_lint.py` 校验字段、裁决、三轴、blocked 绑定、X 引用、source sha。
- **复用资产层**：`reuse_prescreen.py` 零 token 预筛（high 0.85 / medium 0.75）→
  `reuse_build.py` 生成 `_reuse/<slug>.md` + `_data/<slug>.reuse.json`（`reuse_spec_v5` 六块 A–F /
  规则 stub）→ `reuse_index.py`（`_REUSE_INDEX.md`）→ `reuse_eval.py`（8 项硬检查）。
- **Skill 蒸馏**：`skill_pipeline.py` 固定调用 `longform-to-skill` v1.4.7（vendor lock + NOTICE）：
  `prepare` → `verify`（lint / ground-check / license-scan 三闸门）→ `eval-skill` A/B 双盲 →
  `finalize`（干净技能包 + `skill_record.json`；`grounding.json`/原文/evals 留在包外证据目录；
  仅当三闸门全过且 A/B 不触发冗余预警才标 `verified`）。
- **知识图谱 / 本体 v0.1**：`graph_build.py` 产出 `_graph/ontology.md`、`nodes.jsonl`、`edges.jsonl`、
  `graph.jsonld`、`stats.json`、`stats.md`；脚本召回 `complements` 候选，LLM 仅在封闭词表内带证据
  裁决；`graph_eval.py` 10 项硬检查（schema、0 悬空、100% provenance、无 X、无裁决矛盾、覆盖、JSON-LD、互补一致性）。
- **11 项闭环审计**：`workflow_audit.py` 在原有 7 项（新增内容 / 去重 / 复盘 / 技能迭代 / 交接 /
  Evals / review-revision）之上增加：复用层完整性、Skill 产物证据、图谱完整性、Token/成本回归；
  `batch_close.py` 在收尾中自动刷新复用与图谱增量并执行 11 项审计。
- **Evals**：`evals/run_evals.py` 共 28 项（E1–E28），覆盖 schema、reuse、skill pipeline、graph、
  11 项审计、`dd_eval` 幂等性、非微信页面 extract、环境探测、新用户验收、任务路由、review packet、
  文档一致性、缓存 schema_version、收尾锁与原子写。
- **运行时与治理**：`env_probe.py` 写环境报告；`route_task.py` 确定性 T0–T3 路由与预算；
  `review_packet.py` 生成带「确定性自审·未达独立审计强度」标签的 review packet；`goal_verify.py`
  自动区分作者 DoD 与新用户验收。

## 快速开始

```bash
# 环境：Python 3.8+；探针/解析需要 requests、PyYAML；可选 Node.js（仅 Skill 蒸馏 / 图谱 vendor 脚本）
export DD_ROOT=/path/to/Clippings        # Windows PowerShell: $env:DD_ROOT='<vault path>'
# 或所有命令加 --root

# 1) 环境探测 + 回归测试（28 项）
python scripts/env_probe.py --root "$DD_ROOT" --json
python -I evals/run_evals.py

# 2) 尽调主流程
python scripts/dd_pipeline.py triage --diff
python scripts/dd_pipeline.py next --n 5
# 每篇：prepare → probe → extract → seed → 写 spec → build_report.py → gate → note
python scripts/dd_pipeline.py checkpoint

# 3) 批次收尾（checkpoint → 复盘 → dd_eval → 复用/图谱增量 → 交接 → 11 项审计）
python scripts/batch_close.py --root "$DD_ROOT"

# 4) v5 复用层 / 图谱 / 审计单独运行
python scripts/reuse_prescreen.py --root "$DD_ROOT" --json
python scripts/reuse_build.py --root "$DD_ROOT" --json
python scripts/reuse_index.py --root "$DD_ROOT" --json
python scripts/reuse_eval.py --root "$DD_ROOT" --json
python scripts/graph_build.py --root "$DD_ROOT" --json
python scripts/graph_eval.py --root "$DD_ROOT" --json
python scripts/workflow_audit.py --root "$DD_ROOT"
```

Skill 蒸馏（接入 `longform-to-skill` v1.4.7）与图谱裁决的详细流程见 `SKILL.md`、
`references/reuse-policy.md`、`references/workflow-cadence.md`、`references/dedup-policy.md`、
`references/eval-policy.md`、`references/task-routing.md`、`references/script-manifests.md`、
`references/review-revision-policy.md`、`references/migration-rollback.md`。

## 可复现安装与发布

- 从 tag/release 获取源码（`v0.3.0`），先运行 `python scripts/env_probe.py --json` 与
  `python -I evals/run_evals.py`（28/28），再指向自己的 `DD_ROOT`。
- GitHub release 附带源码 zip/tar.gz 与可选技能 zip；安装后无需 GPU，仅需 Python 3.8+。
- 完整步骤、确定性边界与最低检查单见 `references/reproducibility.md`；长队列批次运维见
  `references/batch-operations.md`；任务分级路由见 `references/task-routing.md`；
  无第三方审计时的复核契约见 `references/review-revision-policy.md`。

## 目录结构

```
SKILL.md                   Agent Skills 入口（触发说明、流程契约、许可证与署名）
README.md                  本文件（GitHub / API 检索入口）
LICENSE / NOTICE           Apache-2.0 全文 + 版权/署名/第三方工具声明
VERSION / CHANGELOG.md     版本 0.3.0 与阶段变更记录
scripts/                   可部署脚本（见下表）
schemas/                   dd_spec / reuse_spec / graph 的 JSON Schema 草案
references/                复用政策、去重政策、Eval 策略、运营节奏、批次运维、可复现安装、任务路由、脚本 manifest、复核/迁移等参考文档
evals/                     28 项回归评测（E1–E28）与 golden cases
tests/                     夹具构造（fixtures.py）与样例（schema_samples.py）
```

### 脚本一览（`scripts/`）

| 脚本 | 作用 |
|---|---|
| `dd_pipeline.py` | triage（--diff）/ next / prepare / probe / extract / seed / gate / note / checkpoint / status |
| `build_report.py` | spec → `_data/<slug>.json` + 固定 7 节 `<slug>.dd.md`（兼容 v4/v5） |
| `article_pack.py` | 解析原文生成带缓存紧凑 pack（pack.json/md，剪枝 X） |
| `evidence_registry.py` | 批量 URL probe / Wayback CDX → evidence ID 与访问记录 |
| `spec_lint.py` | `dd_spec_v5` / `reuse_spec_v5` 字段与语义校验（历史兼容） |
| `reuse_prescreen.py` | 零 token 复用预筛（high 0.85 / medium 0.75）→ 卡片/stub 依据 |
| `reuse_build.py` | 渲染 `_reuse/<slug>.md` 六块卡 + `_data/<slug>.reuse.json` |
| `reuse_index.py` | 可复算复用索引 `_REUSE_INDEX.md` / `_data/_reuse_index.json` |
| `reuse_eval.py` | 复用层 8 项硬检查 |
| `skill_pipeline.py` | 固定版本调用 `longform-to-skill`：prepare / verify / finalize / status |
| `graph_build.py` | 导入数据构建 `_graph/`（本体、节点/边 JSONL、JSON-LD、统计、互补候选） |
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
| `route_task.py` | 确定性 T0–T3 任务分级路由与预算 |
| `review_packet.py` | 生成 review packet（证据/命令/环境/确定性自审/风险样本/交叉评审) |
| `schema_check.py` / `common.py` | JSON Schema 校验器 / 公共工具（原子写、锁重试） |

## 评测与验收

- `python -I evals/run_evals.py`：**28/28 PASS**（schema 拒收缺字段/非法值、增量 triage、去重幂等、
  metrics 可复算、X 边界零泄漏、plan consistency、reuse roundtrip、skill pipeline、graph roundtrip、
  11 项审计、dd_eval 幂等、非微信 extract、env_probe、新用户验收、任务路由、review packet、
  文档/脚本 manifest 一致性、缓存 schema_version、收尾锁与原子写）。
- `python scripts/workflow_audit.py --root <vault>`：**11/11 PASS**；`manual_review_status` 保持真实 `pending`。
- `python scripts/goal_verify.py --root <vault>`：作者 DoD 模式 13/13 PASS（或新用户验收 NU 检查）；
  `--new-user` 不依赖作者 P0–P6/goal_state/P4_VERIFY，`--json` 可机器验收。

## 安全与边界

- 只读原剪藏；明确剪枝被排除的 `X/` 目录（零读取、零引用、零修改）。
- 不绕过登录 / 验证码 / 支付墙 / 代理池；`401/403/429/captcha/超时` 记录为 `access_blocked` 或
  `needs_manual_browser`，只有实际 2xx 且非验证页才算访问成功。
- 不伪造访问、证据、评审或人工签核；`blocked` 必须带已尝试 URL / 命令 / 状态码。
- 单一来源不得判事实轴绿；原篇/论文自述不算独立证实。
- 人工签核必须由真人完成；`manual_review_status` 保持 `pending`，自动任务仅负责扫描、留痕与门禁。

## 许可证与署名（Apache-2.0，重要）

本仓库以 **Apache License 2.0** 授权（全文见 `LICENSE`；版权与第三方声明见 `NOTICE`）。
Copyright 2026 **lachowkinman-bot (WenMoo)**。

> **非作者本人用于分发、转载、改编、集成或商业用途时，必须显著注明出处与作者署名**
> （包含作者名与本仓库链接），并保留 `NOTICE` 完整内容。仅标注「Apache-2.0」或「开源授权」
> 不足以满足要求；非商业使用（研究、教学、评估）同样应保留 `NOTICE` 与署名。
> 推荐格式见 `NOTICE`（如 “Based on wechat-clipping-dd by lachowkinman-bot
> (https://github.com/lachowkinman-bot/wechat-clipping-dd)”）。

P4 Skill 蒸馏流程固定调用 **longform-to-skill v1.4.7**（Apache-2.0，作者 lachowkinman-bot / WenMoo，
https://github.com/lachowkinman-bot/longform-to-skill）；其衍生作品同样须保留该工具的 NOTICE 与署名。
