# Changelog

## 0.1.0 - 2026-12-15

- 首个版本：可续跑公众号剪藏批量尽调技能。
- `dd_pipeline.py`：全量 triage（增量 `--diff`、保留 done/processing/skipped 与去重标注）、prepare/probe/extract/seed、gate、checkpoint。
- `build_report.py`：从紧凑 spec 生成 7 节报告与可复算 `_data/*.json`。
- `dedup.py`：同一 canonical URL / sha256 / 高相似正文的通用去重，`--apply` 安全应用（pending→skipped，done 保留审计）。
- `periodic_review.py`：每批复盘（进度、质量门、去重、X 排除、源不可变）。
- `dd_eval.py`：输出级评测分数卡 + 基线回归（metrics 复算、轴一致性、blocked 绑定、溯源规则等）。
- `handoff_gen.py`：确定性交接块（snapshot_id、计数、Evals、签核边界）。
- `workflow_audit.py`：七项长期运营闭环逐项审计。
- `batch_close.py`：checkpoint → 复盘 → Eval → 交接 → 审计的固定收尾。
- `evals/` 夹具用例：canonical URL、正文相似、增量 triage、去重、metrics 复算、handoff、工作流审计冒烟。
