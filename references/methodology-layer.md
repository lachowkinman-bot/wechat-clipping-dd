# v0.4 方法论层与 Skill 生命周期

本层是 v0.4.0-alpha/beta 的 sidecar，不重写 v4 报告、v4 账本或 v5 既有资产卡。

## 1. 方法论契约（`methodology_spec_v1`）

每个有 `reuse_spec_v5` 的文章生成 `_DD_Reports/_methodology/<slug>.json`：

- `archetype`：`playbook` / `technical_tutorial` / `longform_book` / `teaching` /
  `expert_person` / `code_repo` / `session_trace` / `general`；
- `contract.C`：适用条件（触发场景、覆盖资产）；
- `contract.pi`：执行策略（阶段路线、资产动作）；
- `contract.T`：可观察的完成/终止标志；
- `contract.R`：复用接口（阶段接口/输入输出）；
- 每个 asset 附 `distillability`：`L1` 显式规则可蒸馏；`L2` 判断权重/启发式；
  `L3` 证据不足或纯观点，仅保留线索；
- `distill_depth`：`quick` / `standard` / `deep`，映射现有 `route_task.py` T0–T3 预算，不新增第二套预算系统；
- `archetype=teaching` 额外生成 `teaching_contract`：`diagnose`（先摸底）、`practice`（练习）、
  `rubric`（评分/纠偏）、`release`（间隔复测/换场景/说出边界才算学会）；5 个合成课程夹具在
  `tests/fixtures.py::build_teaching_vault`，用于机制验证，不冒充真实课程效果；
- `evidence_refs` 与 `rights_class` 保留，禁止空证据。

`methodology_layer.py build` 生成契约与 `_METHODOLOGY_INDEX.md`；`check` 对契约完整性、L 级、
资产证据引用做硬校验，失败返回非 0。

## 2. 证据层（pydstl API 形态的本地轻量实现）

- `methodology_layer.py evidence` 构建 `_methodology/evidence.db`（SQLite，仅存重写后的资产
  title/summary/refs 与元数据，不存原文正文，不依赖外部数据库/嵌入模型）；
- `query --q <关键词>` 做确定性检索，无第三方依赖、无网络调用；
- `clusters.json` 只用词法 token 重叠生成候选主题簇，供人工/上层合并多源证据；聚类不构成独立证实；
- 不读取排除目录 `X`，不抓取互联网。

## 3. 候选队列与基准

- `queue` 输出 `_skills/_queue.json` / `_SKILL_QUEUE.md`：
  - `priority`：A/B 路由 + high/medium 置信 + `C/π/T/R` 完整 + 未 verified；
  - `backlog`：A/B 但置信度或契约不完整；
  - `concept_only`：C/E/F/D 及观点型文章；
  - `verified`：已通过 `skill_record.json` / `verification_v2.json` 的技能；
  - `reject`：被拒绝或无候选项。
- `benchmark-init --size 60` 冻结 30 正 + 30 负、20% holdout，标签依据 `provisional_auto`，
  `human_review_status=pending`；
- `benchmark-eval` 计算 positive recall、false priority、三跑一致率与 holdout 指标；达不到
  recall ≥0.8 或 false priority ≤0.10 即不通过。

## 4. Skill 生命周期与 `verification_v2`

- `candidate` → `auto_verified`（自动门禁通过）→ `human_approved`（真实 reviewer 签核）；
- 旧 `skill_record.json` 不重写；`verification_v2.py migrate` 把旧 `verified` 记录写成
  `auto_verified_legacy` 侧车，保留原记录字节哈希不变；
- `skill_pipeline.py finalize --status auto_verified` 需要在三闸门 + A/B 不触发冗余预警后运行；
  `--status human_approved` 必须同时提供 `--reviewer-name` 与 `--reviewed-at`，否则拒绝；
- finalize 成功后自动刷新 graph / audit / handoff（若 vault 有图谱/复用产物），并在
  `finalize.json.refresh` 中留痕；`--no-refresh` 可供离线测试；
- 版本与回滚：技能包与证据分离，旧包在更新前保留在 `_skills/_build`/版本证据中；不直接覆盖历史
  记录与原始剪藏。

## 5. v0.4.0-beta 的范围与门禁

- 稳定范围：长文/公众号（playbook、technical_tutorial、多源证据簇）+ 课程/书籍教学；
  `code_repo`、`expert_person`、`session_trace` 仅预留接口，后续 v0.5/v0.6/v0.7 逐版启用。
- 发布节奏：`0.4.0-alpha`（契约/选型/P0）→ `0.4.0-beta`（队列/证据/校准，最高 `auto_verified`）
  → `0.4.0-rc`（60 例基准 + 宿主 smoke + 真人工审）→ `0.4.0` final（必须真人签核）。
- 没有真实 reviewer 时，本版本只能标 `0.4.0-beta`；所有自动结果与人工 pending 必须如实展示。
- 评测固定 model manifest / seed / prompt hash；换模型另开 run，服务不可用记 `inconclusive`，
  禁止静默 fallback 混算。
