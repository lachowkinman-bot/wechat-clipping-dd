# 脚本 Manifest（v0.4.0-beta）

所有脚本：Python 3.8+、跨平台、无写死绝对路径、支持 `--root/--json`（适用者）、确定性输出、失败返回非 0。
`common.py` 提供原子 JSON 写入与 Windows 锁重试；`batch_close.py` 以 `_DD_Reports/_meta/pipeline.lock`
保证收尾串行。下表为每个脚本的输入/输出、schema、适用任务、版本、eval 覆盖、benchmark/回退与路由档位。

| 脚本 | 输入 schema → 输出 schema | 适用任务 | 版本 | eval | benchmark / 回退 | 路由 |
|---|---|---|---|---|---|---|
| `article_pack.py` | 剪藏 `.md` → `article_pack_v1`（pack.json/md，含 `schema_version=1`） | 原文紧凑解析与缓存 | 0.3.2 | E11, E27 | ≤12,000 字符；缓存不符 `source_sha256/pack_version/schema_version` 即重建 | T1/T2 |
| `baseline_v4.py` | vault + skill → `dd_baseline_v4_snapshot_v3` | v4 冻结基线快照/代际 rebase | 0.3.2 | E10 | 仅 `--check` 只读；冻结层漂移即失败，回退用 archive 快照 | T0/T3 |
| `batch_close.py` | vault → 收尾日志/`pipeline.lock` | 批收尾串行编排（含 v0.4 methodology 刷新） | 0.4.0-beta | E7, E28 | 锁冲突即失败不半写；有 reuse specs 时刷新 methodology/evidence/queue；失败回退检查 staging/成本账本 | T3 |
| `build_report.py` | `dd_spec_v5`/v4 spec → `<slug>.dd.md` + `_data/<slug>.json` | 7 节报告渲染 | 0.3.2 | E15 | 固定 7 节；schema 不符即报错，重跑幂等 | T1 |
| `common.py` | 工具库 → 公共函数 | 路径/规范化/原子写/锁重试 | 0.3.2 | E1, E2, E28 | 库无 CLI；`dump_json` 失败重试后抛错 | 内部 |
| `dd_eval.py` | vault → `dd_scorecard_v1` JSON/`_evals/latest.md` | 输出级 Evals + 基线回归 | 0.3.2 | E5, E20 | 硬失败/回归即 rc1；幂等不重写快照 | T0/T3 |
| `dd_pipeline.py` | vault/plan → manifest/state/data/work/attempts | triage/next/prepare/probe/extract/seed/gate/note/checkpoint/status | 0.3.2 | E3, E5, E12, E21, E28 | gate 硬门槛；零增量 triage 字节幂等（保留 generated_at）；`extract` 非微信页面保留 `deleted` | T0/T1/T3 |
| `dedup.py` | manifest/clippings → `dedup` JSON + manifest 标注 | URL/sha/正文重复处理 | 0.3.2 | E4 | `--apply` 幂等；X 不进入 | T0 |
| `env_probe.py` | `--root`/环境 → `dd_env_probe_v1` + `_work/env-report.json` | OS/Shell/Python/依赖/Node/网络/权限/时区/git/gh 探测 | 0.3.2 | E22 | 0.5s TCP 探测；无网络标 offline/not_probed，不回退绕过 | T0 |
| `evidence_registry.py` | probe.json → `evidence_registry_v1` | 外链访问/Wayback 登记 EV-id | 0.3.2 | E12 | 不绕过登录/验证码；失败记录 needs_manual_browser/blocked | T1/T2 |
| `goal_verify.py` | vault + skill → `checks[]` JSON | 作者 DoD 或新用户验收（自动/`--new-user`/`--author-dod`） | 0.3.2 | E14, E23 | 新用户模式不依赖 P0–P6；任一 fail 即 rc1 | T0/T3 |
| `graph_build.py` | manifest + `_data` + `_reuse` → `_graph/` | 本体/图谱/JSON-LD/互补裁决落盘 | 0.3.2 | E18 | 0 悬空；输入缺失跳过并报告 | T0/T3 |
| `graph_eval.py` | `_graph/` → `dd_graph_eval_v1` | 图谱 10 项硬检查 | 0.3.2 | E18 | 10/10；不满足即 rc1 | T0/T3 |
| `handoff_gen.py` | vault → `_HANDOFF.md` 自动块 | 确定性交接 | 0.3.2 | E6 | `--write/--check` 幂等；stale 即 rc1 | T0/T3 |
| `periodic_review.py` | vault → `_REVIEW.md` + `review_log.md` | 每批复盘 | 0.3.2 | E7 | 只追加；硬性问题阻断 | T0/T3 |
| `plan_lint.py` | vault + skill → `checks[]` | 作者规划一致性门 | 0.3.2 | E13 | 14/14；`--require-tag/--check-handoff`；作者专用 | T0/T3 |
| `reuse_build.py` | manifest + `reuse_spec_v5`/prescreen → `_reuse/<slug>.md` + `.reuse.json` | 复用卡/规则 stub 构建 | 0.3.2 | E16 | 缺 spec 回退 stub；不改原报告 | T0/T3 |
| `reuse_eval.py` | reuse 产物 → `dd_reuse_eval_v1` | 复用层 8 项硬检查 | 0.3.2 | E16 | 8/8；任一失败 rc1 | T0/T3 |
| `reuse_index.py` | reuse 卡 → `_REUSE_INDEX.md` + JSON | 可复算索引 | 0.3.2 | E16 | 行数/计数可重算；不一致即 rc1 | T0/T3 |
| `reuse_prescreen.py` | manifest/本地文本 → `_prescreen.jsonl` | 零 token 复用预筛 | 0.3.2 | E16 | 阈值 high 0.85/medium 0.75；确定性 | T0 |
| `review_packet.py` | vault → `dd_review_packet_v1` MD/JSON | 交付 review packet（确定性自审） | 0.3.2 | E25 | 缺 env/report 标 NOT_COLLECTED；不声称第三方审计 | T0/T3 |
| `route_task.py` | `--task`/特征 → `dd_task_route_v1` | T0–T3 确定性分级路由；skill-depth 映射 | 0.4.0-beta | E24, E34 | 档位不匹配返回 mismatch 与理由；quick/standard/deep → T1/T2/T3 | T0 |
| `methodology_layer.py` | `_reuse/_specs` → `methodology_spec_v1` / evidence DB / queue / benchmark | v0.4 方法论契约、证据检索、候选队列、基准、组件评分卡校验 | 0.4.0-beta | E29, E31, E32, E33 | 契约 `C/π/T/R` 必须非空；L1/L2/L3 与 archetype 枚举；SQLite 仅存重写资产元数据；benchmark 30+30、20% holdout、human pending | T0/T2 |
| `verification_v2.py` | `_skills/*/skill_record.json` → `verification_v2.json` | Skill 验证账本迁移/报告 | 0.4.0-beta | E30 | 旧 `skill_record.json` 字节不变；legacy → `auto_verified_legacy`；真实人审 `human_approved` 由 skill_pipeline 严格要求 | T0 |
| `schema_check.py` | JSON + schema → errors | JSON Schema 校验 | 0.3.2 | E9, E12 | 校验失败阻断；库无 CLI | 内部 |
| `skill_pipeline.py` | 长文/证据 → `_skills/<name>/skill_record.json` + `verification_v2.json` | longform-to-skill v1.4.7 封装 | 0.4.0-beta | E17, E30 | 三闸门 + A/B；`auto_verified` / `human_approved` 分离；human 必须真实 reviewer name+time；finalize 可自动刷新 graph/audit/handoff | T2 |
| `spec_lint.py` | `dd_spec_v5`/`reuse_spec_v5` → errors | spec 字段/语义/字节/X 引用校验 | 0.3.2 | E9, E12 | 单篇 dd ≤8,192 B；`blocked_ref` 必须等于 `blocked_items[].item` 文本（id-only 拒收）；失败给精确路径 | T1/T2 |
| `workflow_audit.py` | vault → `_WORKFLOW_AUDIT.md` + JSON | 11 项长期运营审计 | 0.3.2 | E7, E19 | 11/11；ATTENTION 即 rc1；保持 manual pending | T0/T3 |

## 准入与回退

- 新脚本必须：Python 3.8+ 标准库优先、跨平台、无绝对路径、`--root/--json`、幂等、确定性、失败用例覆盖、
  在本表与 README 脚本表登记。
- 机械字段/索引/审计 LLM=0；LLM 只用于 T1/T2 内容分析，且限制 dd_spec 字节与批次预算。
- 回退：脚本变更失败时恢复上一版本 `evals/` 全 PASS 的提交；workspace 侧用 baseline archive 快照回滚，
  不改写历史报告与成本账本。
