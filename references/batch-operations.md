# 批次运维手册（Batch operations）

本文沉淀长队列（数十至上百批）实际运行中反复出现的操作模式与故障处置。规则与阈值仍以脚本为准；
这里只记录“怎么把批次跑稳、跑完、可恢复”。

## 1. 并发与收尾边界

- **准备可以并行，收尾必须串行。** 同一时间只允许一个 `batch_close.py`（或一个关闭进程），
  否则 `_manifest.json`、`_state.json`、成本账本、复用索引会互相覆盖。
- 多个批次同时准备时，`prepare/probe/extract/seed` 可以并行，但 `gate → note → reuse_build →
  成本账本 → batch_close → baseline → handoff` 必须按批次顺序执行。
- 每批完成后立即 `baseline_v4.py --write --rebase --reason "<证据>"` 与 `handoff_gen.py --write --check`，再进入下一批。
- **每批固定收尾顺序**：`batch_close.py` → `baseline_v4.py --write --rebase --reason "..."` → `handoff_gen.py --write` → `plan_lint.py --require-tag --check-handoff` → `goal_verify.py`。合法新增 done 会让 frozen 基线漂移，必须带 reason 换代并归档上一代到 `_meta/archive/`；不得用 `--update-baseline` 掩盖硬失败。
- **0.3.1 起零增量 triage 字节幂等**：无 new/changed/removed 且 items/counts 不变时，`_manifest.json` 的 `generated_at` 与字节保持不变（E3 回归），重复 `triage --diff` 不再让 handoff 变 stale 或触发基线漂移；仍有增量时先处理完再进入终局验收（`triage --diff` 放在 `handoff_gen --write` 之前，或之后重跑 handoff）。

## 2. 目录与 staging

| 用途 | 路径 | 说明 |
|---|---|---|
| 正式复用 spec | `_DD_Reports/_reuse/_specs/<slug>.json` | `reuse_build.py` 实际读取的目录（注意下划线） |
| 临时 staging | `_DD_Reports/_meta/b<N>_reuse_specs/<slug>.json` | 并行准备时先写这里，收尾前再同步到 `_specs` |
| dd spec | `_DD_Reports/_meta/b<N>_specs/<slug>.dd_spec.json` | 每批独立目录 |
| 批次计划 | `_DD_Reports/_meta/batch_plans/b<N>.json` | 显式 5 个 slug、`policy: v5`、批次不重叠 |

不要把复用 spec 写到 `_reuse/specs/`（无下划线）或 `_reuse/` 根目录；这会造成“lint 通过但
`reuse_eval` 找不到卡”的假完成。

## 3. X（推特）页面与降级 B

`x.com` 返回 HTTP 200 但只有登录/JS 壳时：

1. 不绕过登录、验证码或 Cookie 注入。
2. 保留真实的 `url/final_url/http/fetched_at`，把 `_work/<slug>.source.json` 覆盖为
   `parse_ok:false`、`text:""`、`text_chars:0`、`deleted:false`、`content_found:false`，
   title/account/author/published 留空（X 平台），然后重跑 `seed`。
3. `dd_spec_v5` 标 `degraded_level: "B"`；C01–C05 全部 `无法判定`，逐条绑定同一个
   `blocked_items[0].item`；channels 四类均 `attempted:true`，wechat 记为
   “非微信平台，未做微信检索”。
4. 可以基于本地剪藏写摘要，但必须明说“仅本地剪藏”，不得把壳页 200 当成可读原文。
5. Wayback 快照数按 probe 实际记录；外部链接的快照不等于原帖快照。

## 4. `dd_spec_v5` / `reuse_spec_v5` 常见 lint 拒绝与修复

| 报错 | 原因 | 修复 |
|---|---|---|
| `$.assets[n].reuse_mode: value 'reference_rewrite_only' not in enum` | 把 rights_class 填进了 reuse_mode | `reuse_mode` 用 `rewrite_reference`；`rights.rights_class` 才是 `reference_rewrite_only` |
| `$.assets[n].source_refs: array has N items, maxItems 12` | 引用列表过长 | 去重并截断到 ≤12 个 |
| `'P72-P80' does not match pattern` | 引用不支持区间 | 改为单个 `P72`（或 `L14-L30` 仅限 L 区间） |
| `blocked_ref ... does not match any blocked_items item/id` | 修改了 blocked item 文本但没有同步 claims | 让每个 `无法判定` 的 `blocked_ref` 与 `blocked_items[0].item` 逐字相等 |
| `blocked_ref ... matches blocked_items[].id only` | 写了 `BLK-01` 而不是 item 文本（0.3.1 起拒绝；`build_report` 丢弃 id，`gate` 只按 item 文本匹配） | 复制 `blocked_items[0].item` 的完整文本到 `blocked_ref` |
| `dd_spec_v5` 超 8,192 B | summary/notes/attempt note 过长；batch 187 初稿 8,791–10,217 B | 按 `references/dd-spec-prompt.md` 压缩顺序：删可选 notes → summary 收至 200–315 字 → 缩短 axis_basis/risks/notes；不得删 blocked attempts；紧凑 JSON 后复跑 `spec_lint --strict` |
| probe 把 `https://opencode.ai/zh，按…` 整段当 URL 返回 404/not_found | 剪藏 URL 后紧跟中文说明或全角标点，URL 提取吞入中文 | 不改原剪藏/manifest；报告 `pending` 记录纯 URL 待核，blocked/attempts 如实写 404；引用前人工核纯 URL（batch 187 DeepSeek 篇实例） |
| `no_x_reference` 硬失败 | spec/report 里出现被排除目录的字面路径（即使是否定句） | 不写该路径；需要说明时写“X目录” |
| `$.source_sha ... does not match manifest sha256` | 抄错/截断 sha | 从 `_manifest.json` 逐字复制 64 位小写 hex |
| `missing required field 'axis_basis'` | 把说明写进了 `axes` | `axes` 只放 green/yellow/red；说明放 `axis_basis` |

写完每份 spec 后立即单文件 lint，不要等整批写完再查。

## 5. Windows 文件锁与瞬时失败

`gate` 在写 `_manifest.json` 时可能遇到 `PermissionError [WinError 5]`（杀毒/索引/并发进程短暂占用）。
处置：等待 1–2 秒后重试同一命令（最多 3 次）；仍然失败则停止并检查是否有另一个收尾进程在运行。
不要手工编辑 manifest 绕过。

## 6. 成本账本

`_DD_Reports/_meta/reuse_cost_log.jsonl` 每篇一行，字段：

```
ts, batch, slug, llm_input_chars, llm_output_chars, llm_output_bytes,
llm_calls, tool_calls, wall_seconds, basis, spec_bytes, reuse_spec_bytes,
budget_remaining {llm_calls, llm_output_bytes}
```

约束：每批 `llm_output_bytes` 合计 ≤ 60,000，`llm_calls` ≤ 40；单篇 dd_spec ≤ 8,192 B。
追加前先检查该 batch 是否已存在，避免重复记账。

batch 187 实测：5 篇 dd_spec 7,177–8,191 B + reuse_spec 3,339–4,137 B → 57,989 B / 5 calls，贴近 60,000 B 上限；预算紧张时按 `dd-spec-prompt.md` 压缩顺序处理，优先删可选 notes，不得删证据/blocked attempts。

## 7. 终局验收顺序

1. `triage --diff`：new/changed/removed 必须为 0，或全部已吸收处理（0.3.1 起零增量重跑字节幂等，不改 `generated_at`）。
2. `dd_eval.py`：硬失败 0、无基线回归、`x_reference_failures=0`、`unbound_blocked=0`。
3. `workflow_audit.py`：11/11 PASS。
4. `reuse_eval.py`：8/8；`graph_eval.py`：10/10；`run_evals.py`：28/28。
5. 若本批新增 done：`baseline_v4.py --write --rebase --reason "..."` 换代（归档上一代）→ `baseline_v4.py --check`：BASELINE OK。
6. `handoff_gen.py --write` 后再 `--check`：fresh（任何重写 manifest 的步骤之后都要重跑）。
7. `plan_lint.py --require-tag --check-handoff`：14/14。
8. `goal_verify.py`：DoD 全过；`manual_review_status` 仍为真实 `pending`。

若第 1 步吸收了新剪藏，先为它们建新批次并跑完，再回到第 2 步；不要跳过新内容直接宣布完成。
