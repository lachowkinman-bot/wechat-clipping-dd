# Evals

Owner：wechat-clipping-dd maintainers。合并/发布前必须更新此表并全 PASS。

运行：

```bash
python -I evals/run_evals.py          # human readable
python -I evals/run_evals.py --json   # machine readable
```

当前 **34/34 PASS**（E1–E34）。用例集即回归集：任何规则/脚本变更必须先新增或更新用例，再全 PASS 合入。

| ID | 能力 | 断言 |
|---|---|---|
| E1 | canonical URL | 微信短链/长链、X status、普通 URL 归一化 |
| E2 | 正文相似度 | 同文不同排版 ≥0.98；不同文 ≤0.6 |
| E3 | 增量 triage | 新增文件识别；done/去重字段保留；改文件重入队；删文件 removed；零增量重跑 manifest 字节与 `generated_at` 不变；X 不进入 manifest |
| E4 | 去重 | 同 URL/同正文转载/同 X URL 分组；`--apply` 幂等；X 不出现 |
| E5 | metrics 复算 | 合成 claims 账本指标与期望一致 |
| E6 | 交接 | `handoff_gen --write` 后 `--check` 通过，重复运行块稳定 |
| E7 | 工作流审计 | 空夹具不崩溃，11 项 ATTENTION，不假报 PASS |
| E8 | X 边界 | 所有输出中不出现 `X SECRET` |
| E9 | v5 schema 草案 | dd_spec / reuse_spec / graph 合法与非法样本 |
| E10 | baseline v4 快照 | 冻结层稳定，工具漂移不使冻结基线失败 |
| E11 | P1 article_pack | 覆盖率、确定性、长文、缺 frontmatter、无外链、X 剪枝 |
| E12 | P1 evidence_registry + spec_lint | 访问记录、EV-id、字段/语义校验与负例；blocked_ref 必须等于 item 文本（id-only 拒收） |
| E13 | plan consistency gate | 版本/路径/状态/批次/基线/版本封印一致 |
| E14 | goal_verify 作者 DoD | 作者静态检查、阶段/verify 缺失失败、伪造人工签核失败、错误 VERSION 失败 |
| E15 | P2 dd_spec_v5 expand + render | 7 节、证据展开、metrics 复算、轴映射、无假 COVERAGE_WARNING、无 X |
| E16 | P3 reuse layer roundtrip | prescreen → build → index → eval 与负例 |
| E17 | P4 skill pipeline | prepare → verify → finalize 与负例冗余阻断 |
| E18 | P5 graph roundtrip | provenance、0 悬空、complements 与负例 |
| E19 | P6 11-item audit | 新增 checks 8–11 正反例 |
| E20 | dd_eval 幂等 | 未改分卡不产生新时间戳快照 |
| E21 | extract 非微信页面 | 保留 `deleted`、`parse_ok`、正文与标题，rc=0 |
| E22 | env_probe | 写 `_work/env-report.json`，字段齐全，首次/再次 first_run 正确，离线可探测 |
| E23 | 新用户 goal_verify 验收 | 无作者 P0–P6 meta 也可验收；伪造人工 pending/缺报告失败 |
| E24 | 任务分级路由 | triage=T0、单篇=T1、长文=T2、批次=T3、错配返回 mismatch、预算/护栏 |
| E25 | review packet | 确定性自审标签、cross_review=not_performed、manual pending、不谎称第三方审计 |
| E26 | 文档一致性 | VERSION/CHANGELOG/README/eval 表/计数、脚本 manifest 全覆盖、无硬编码绝对路径、无过时 20/20 |
| E27 | 缓存 schema_version | pack 含 `schema_version`；旧缓存缺字段自动重建；再次命中缓存 |
| E28 | 收尾锁 + 原子写 | pipeline.lock 阻断并发关闭；`common.dump_json` 原子无残留 tmp |
| E29 | 组件评分卡 | schema/权重和=100/许可证文件核验字段/adoption 枚举；缺字段或未核验 LICENSE 的 adapt 失败 |
| E30 | verification v2 | 旧 `skill_record.json` 字节不变；迁移为 `auto_verified_legacy`；graph 归属作者继承；重复迁移幂等 |
| E31 | 方法论契约 | `C/π/T/R` 完整、archetype、L1/L2/L3、资产证据引用、索引计数；空契约被 check 拒绝；5 个合成 teaching 夹具验证 `diagnose/practice/rubric/release` |
| E32 | 证据层 | SQLite 证据库构建、中文/英文关键词检索命中正确 slug、不包含 X 目录秘密 |
| E33 | 队列 + golden benchmark | priority/concept_only 分桶；30+30 规模参数、20% holdout、human pending；benchmark-eval 通过 |
| E34 | skill 深度路由 | `--skill-depth quick/standard/deep` 映射 T1/T2/T3，并返回 `skill_depth` |

基线：`cases-golden.json`。失败即阻断合入；修复后把 before/after 写入 CHANGELOG。
