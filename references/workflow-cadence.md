# 运营节奏与交接契约

## 节奏

| 周期 | 动作 | 入口 | 逾期规则 |
|---|---|---|---|
| 每批 | 5 篇尽调 → gate → note → checkpoint → 复盘 → Eval → 交接 → 审计 | `batch_close.py` | 未收尾不得开下一批 |
| 每周 | 增量 `triage --diff`、`dedup.py` 扫描、生成交接快照 | `dd_pipeline.py triage --diff`、`dedup.py`、`handoff_gen.py --write` | 交接超过 7 天写入待办 |
| 每月 | 全量复盘 + 工作流 review-revision + Eval 全量重跑 | `periodic_review.py`、`workflow_audit.py`、`dd_eval.py` | 超过 31 天视为逾期 |
| 每季度 | 技能迭代评审：规则保留/修订/废弃、用例回归、升版 | `evals/run_evals.py`、`CHANGELOG.md`、git tag | 超过 92 天视为逾期 |
| 事件触发 | Eval FAIL、来源缺失、新风险模式、人工签核被推翻、用户重启 | 立即审计 | 阻断交付直到修复 |

## 交接快照（`_HANDOFF.md` 自动块必须包含）

- 时间 / Owner / `snapshot_id`
- 数据规模与状态：唯一源文章、唯一完成、处理中、待处理、blocked、skipped
- 本轮变更：新增、去重、重大更新、删除
- Evals：硬性检查、失败文章、回归、平均溯源/一手命中率
- 人工签核：真实 reviewer、时间、approved/rejected/pending（**禁止伪造**）
- 风险与未决项
- 待办：负责人 + 截止时间 + 触发条件
- 下一动作

`handoff_gen.py --check` 必须在交接前返回 0；过期交接视为未交接。

## review-revision 流程

1. 收集证据：最近 triage diff、去重结果、复盘、Eval、签核、交接日志、技能版本。
2. 逐项审计：七项闭环分别 `PASS`/`ATTENTION`，每项附文件路径或命令输出。
3. 形成发现：区分缺口、风险、过时文档、待办；不得把“脚本存在”当成“已运行通过”。
4. 修订：一次只改一个机制；涉及签核时保留真实 reviewer/timestamp。
5. 回测：重跑相关 Eval 与审计；before/after 写入 `_WORKFLOW_CHANGELOG.md`。
6. 交接：更新 `_HANDOFF.md`，标明 snapshot_id、Evals、签核、未决项、下一动作。
7. 技能迭代：若契约变化，新增/更新 `evals/` 用例 → 全 PASS → CHANGELOG → 升版打 tag 推送。
