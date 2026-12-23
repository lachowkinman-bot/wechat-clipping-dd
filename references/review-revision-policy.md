# Review-Revision 契约（无第三方审计时的交付复核）

每次交付生成 **review packet**：`python scripts/review_packet.py --root <vault> --json`，输出
`_DD_Reports/_meta/review_packet.md` 与 `.json`。其他用户只需技能源码 + 公开产物即可重做，不依赖作者机器、
第三方模型或私有 `_meta`。

## Packet 必备内容

1. 证据索引：manifest/state、7 节报告、`_data`、`_attempts`、`_reuse`、`_graph`、audit、handoff、成本账本。
2. 复现命令：evals、env_probe、dd_eval、workflow_audit、reuse_eval、graph_eval、baseline、handoff、goal_verify。
3. 环境锁：`env_probe.py` 的 `env-report.json`；缺失标 `NOT_COLLECTED(原因)`。
4. 自审结果：确定性检查（队列清零、报告/账本齐、人工 pending 未被伪造、环境报告、handoff）。
5. 风险样本：优先降级 B / blocked，再取最近完成项。
6. 交叉评审记录：无独立评审时写 `not_performed`；不得写“第三方已审计”或伪造 PASS。
7. 修订记录：最近 goal_log/CHANGELOG 条目。

## 复核阶梯

| 阶梯 | 方法 | 允许的表述 |
|---|---|---|
| L0 确定性自审 | 规则检查、计数/哈希、引用绑定、schema | 「自审（确定性）·未达独立审计强度」，降低置信度 |
| L1 隔离复核 | 新上下文/新进程按清单抽样重查 | 记录抽样范围与结果，仍非独立第三方 |
| L2 双模型/双人交叉 | 可用时执行，记录 reviewer/时间/一致性 | 如实记录模型/人员，限额/拒绝写 blocked |
| L3 真人 HIL | 真人签核 | 只有真人签核后 `manual_review_status` 才可变 approved |

默认只有 L0；`review_packet.py` 明确标注 `independent_audit:false` 与 `cross_review.status=not_performed`。
不可用/限额/拒绝必须如实记录；`manual_review_status` 保持 `pending`，除非真人明确签核。

## 修订流程

发现 finding → 写失败用例（`evals/run_evals.py`）→ 最小修复 → 全 PASS → before/after 写入 CHANGELOG →
升版/发布候选。规则一次只改一个判定字段或矩阵行；禁止一次改多项无法归因。
