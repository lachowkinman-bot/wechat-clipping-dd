# Evals

Owner：尽调项目 Owner（本机流水线维护者）。接手者在合并前更新此段。

运行：

```bash
python -I evals/run_evals.py          # human readable
python -I evals/run_evals.py --json   # machine readable
```

用例集即回归集：任何规则/脚本变更必须先新增或更新用例，再全 PASS 合入。用例覆盖：

| ID | 能力 | 断言 |
|---|---|---|
| E1 | canonical URL | 微信短链/长链、X status、普通 URL 归一化 |
| E2 | 正文相似度 | 同文不同排版 ≥0.98；不同文 ≤0.6 |
| E3 | 增量 triage | 新增文件被识别；done 与去重字段跨 triage 保留；改文件重入队；删文件进 removed；X 不进入 manifest |
| E4 | 去重 | 同 URL/同正文转载/同 X URL 分组；`--apply` 后 pending→skipped、done 标注、幂等；X 内容不出现 |
| E5 | metrics 复算 | 合成 claims 账本的指标与期望完全一致 |
| E6 | 交接 | `handoff_gen --write` 后 `--check` 通过，重复运行块内容稳定 |
| E7 | 工作流审计 | 空夹具上不崩溃，七项全部输出且为 ATTENTION（不假报 PASS） |
| E8 | X 边界 | 所有输出中都不出现 `X SECRET` |

基线：`cases-golden.json`。失败即阻断合入；修复后记录 before/after 到 CHANGELOG。
