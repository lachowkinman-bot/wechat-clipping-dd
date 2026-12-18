# dd_spec_v5 Prompt 模板（LLM → 紧凑尽调 spec）

> 用途：P2/P3+ 的 v5 紧凑尽调。LLM 只读紧凑 pack 与证据注册表，输出**一个**符合
> `schemas/dd_spec.schema.json` 的 JSON 对象；脚本负责展开 URL/证据/表格/metrics 并渲染 7 节报告。
> 目标字节：单篇 ≤8,192 B（均值门禁 ≤10,721 B，基线 21,443 B）；语义下限：summary ≥200 字符、每条 claim 的 quote ≥24 字符、axis_basis 各 ≥25、risks 各 ≥16。

## 输入

1. `<slug>.pack.md`（≤12,000 字符；被 `[TRUNCATED]` 的区块必须用 `article_pack.py --slice START-END` 或 `--para Pn` 回查原文，不得只凭截断 pack 猜测）。
2. `<slug>.evidence.json`（证据注册表：只可使用其中的 `EV-xxxxxxxxxxxx` 作为 `evidence_refs`；不得编造 ID 或 URL）。
3. 元数据：`slug` 与 `source_sha`（= manifest 中的 sha256）、`workflow_config.json → parity_rubric.semantic_floors`、`schemas/dd_spec.schema.json`。

## 输出（严格 JSON，无 Markdown 围栏、无解释文字）

顶层必须包含（`additionalProperties:false`）：`schema="dd_spec_v5"`、`slug`、`source_sha`、`degraded_level`（A/B/C）、`summary`（200–1500 字）、`axes`（facts/evidence/intent ∈ green/yellow/red）、`axis_basis`（三轴各 ≥25 字）、`risks`（1–5 条，各 ≥16 字）、`claims`、`channels`（≥3 类 attempted）、`convergence`、`timeline`、`recompute`、`account_note`、`blocked_items`、`pending`、`selfcheck`、`score`（如 `"7.0 / 10"`）、`deductions`、`final`。

每条 claim 必填：`id`（C01、C02…唯一）、`quote`（原文节引，≥24 字符，不得改写原意）、`verdict`（仅 证实 / 证伪 / 部分真实 / 无法判定）、`axis`（green/yellow/red）、`attribution`（direct_link / named_institution / anonymous / none）、`primary_source`、`source_consistent`、`independently_verified`、`single_source`（布尔，缺失按 false 填）、`evidence_refs`（EV id 数组）。可选：`type`、`vague:true`（纯价值判断/口径不明）、`denominator`、`window`、`notes`、`blocked_ref`。

## 规则（必须全部遵守）

1. **裁决与证据**：
   - `证实` / `部分真实` 必须有至少 1 个 `evidence_refs`；`证实` 必须 `source_consistent=true`；
   - `vague:true` 的声明只能是价值判断/口径不明，不是可核查声明；
   - 非 vague 的 `无法判定` 必须 `blocked_ref` 指向 `blocked_items[].item` 的精确字符串，且对应 `blocked_items` 条目必须有 `attempts`（每条含 `url` 或 `command` + `status`；不得空泛 blocked）；
   - 证伪必须有相反证据；不得把单一来源自述写成“证实”的 green 事实轴。
2. **轴规则**：
   - `overall` 由脚本按最严轴计算（不要输出 `overall`）；
   - `facts=green` 不得存在 `single_source=true` 的 `证实`；
   - `evidence=green` 需要可核查声明中 `direct_link`/`named_institution` 比例 ≥0.8；
   - `axes`/`axis_basis`/`risks` 与 claims 的裁决一致。
3. **证据引用**：所有 `evidence_refs` 必须来自 `<slug>.evidence.json` 的真实 `evidence_id`；不得把 URL 原样写进 `evidence_refs`；不得编造访问结果、快照或 reused/false 证据。
4. **禁止引用 `Clippings\X`**（零读取/零引用/零修改）；文本中不得出现 X 目录路径。
5. **字节与语义**：输出 compact JSON（UTF-8，无缩进）；单篇 ≤8,192 B。压缩时优先缩短 `notes`/可选字段与适当节引 quote，**不得**把 summary 压到 <200 字或 quote 压到 <24 字，也不得删除 `pending`/`recompute`/`selfcheck` 列表项或 blocked attempts。
6. **成本纪律**：只依据已给出的 pack + registry 作答；不调用外部抓取/搜索；输出一次成稿；若被 `spec_lint.py` 拒收，只做字段级定向修复一次（`max_schema_repair_retries=1`），不整篇重读。

## 自检（输出前逐项过）

- [ ] JSON 合法、无多余字段、必填字段齐全，`schema="dd_spec_v5"`。
- [ ] 每个 `证实`/`部分真实` 有 `evidence_refs` 且每个 ID 在注册表存在；`证实` 的 `source_consistent=true`。
- [ ] 每个非 vague `无法判定` 有 `blocked_ref`，且在 `blocked_items` 有同名条目 + 非空 attempts（url/command + status）。
- [ ] `channels` ≥3 个 `attempted=true`。
- [ ] 无 `X` 引用；无 URL 写进 `evidence_refs`。
- [ ] `summary` ≥200 字、quote ≥24 字/条、axis_basis ≥25 字、risks ≥16 字；总字节 ≤8,192 B。
