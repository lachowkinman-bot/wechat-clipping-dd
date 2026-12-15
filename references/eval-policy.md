# 溯源评估与 Evals 策略

## 两层 Eval

1. **单篇 gate**（`dd_pipeline.py gate`）：结构、blocked 绑定、至少 3 类渠道 attempted、metrics 复算、7 节、源文件未改。
2. **输出级 Eval**（`dd_eval.py`）：对全部 done 产物做事后评测，防止“gate 通过但规则被违反”。

## dd_eval 硬性检查

- report/data/log 存在；`dd_version=v4`；7 节齐全
- 存储 metrics == 从 claims 账本复算的 metrics
- `overall` == 三轴最严；axis/verdict 合法
- 非 vague `无法判定` 绑定 `blocked_ref` 且指向 blocked 明细
- `证实`/`证伪` 必须有 evidence；`证伪` 不得为绿
- 事实轴绿：`single_source_count=0` 且 `independently_verified≥1`
- 证据轴绿：`provenance_complete_rate≥0.8`
- 需要 `COVERAGE_WARNING` 时必须存在
- attempt log 有 `GATE PASS`；源文件 sha256 未变；无 X 路径引用；done 重复不计唯一

警告（不阻断，但进复盘）：证据轴绿但一手命中率 <0.8；证实声明无 primary_source；evidence 条目缺 URL/note；claim 级 single_source 为绿（文章级规则已硬检查）。

## 基线、阈值与回归

- 首次 `--update-baseline` 写入 `_evals/baseline.json`；之后每次与基线比较。
- 任一项变差即回归：硬性失败文章数、未闭合 blocked、缺节、X 引用、源文件被改、metrics 复算失败、Eval 硬性通过率、平均溯源完整率（>0.01）。
- Eval FAIL → 修复 → 重跑全量 → 更新基线 → 在 `_WORKFLOW_CHANGELOG.md` 记 before/after。

## 指标定义

- `provenance_complete_rate = 有 direct_link/named_institution 归因的 checkable / checkable`
- `primary_source_hit_rate = primary_source=true 的 checkable / checkable`
- `source_consistent` / `independently_verified` 分开统计；单一来源 `single_source=true`
- `false_positive_rate = fp_events / (verified+partial)`（只统计判证实后被复核推翻/降级的项）
