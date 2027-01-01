# 迁移与回滚（0.2.x → 0.4.x）

## 兼容性

- **v0.4.0-beta（minor，sidecar）**：新增 `methodology_layer.py`（`methodology_spec_v1`、证据库、队列、
  golden benchmark v2、组件评分卡）与 `verification_v2.py`（`auto_verified` / `human_approved` 账本）；
  `skill_pipeline.py finalize` 写 verification v2 并在有图谱产物时刷新 graph/audit/handoff；
  `batch_close.py` 在存在 v5 reuse specs 时刷新方法论层；`route_task.py` 支持 `--skill-depth`。
  旧 v4 报告、v5 reuse_spec、旧 `skill_record.json` 保持只读；旧 `verified` 迁移为
  `auto_verified_legacy`，不重写旧记录。无 `0.4.0` final，真人 reviewer 未签核前保持 beta。
- **v0.3.0（minor）**：新增 `env_probe.py`、`route_task.py`、`review_packet.py`；`goal_verify.py` 分作者 DoD
  与新用户验收两种模式；`article_pack` 缓存键增加 `schema_version`；`common.dump_json` 原子写 + Windows
  锁重试；`batch_close` 增加 `pipeline.lock`。既有 v4 报告、`_data/<slug>.json`、成本账本、原剪藏保持只读兼容，
  无需迁移旧报告。
- **v0.3.2（patch，兼容）**：修正 `dd_pipeline.py triage` 零增量幂等比较未按 `-risk,path` 排序的问题（真实库重复 triage 不再改写 `generated_at`）；E3 夹具新增高风险 `z_risky.md` 以防回归；无 schema/报告/账本变更。
- **v0.3.1（patch，兼容）**：`spec_lint` 要求非 vague `无法判定` 的 `blocked_ref` 逐字等于
  `blocked_items[].item` 文本（id-only 由“仅告警/放行”变为拒收；历史已通过 gate 的 spec 均使用 item 文本，
  不重写旧报告/账本）；零增量 `triage` 保留 `_manifest.generated_at`（字节幂等）；文档拆分为英文
  `README.md` + 中文 `README.zh-CN.md`，新增 `COPYRIGHT.md` 与 `references/copyright-safety.md`。
- 旧缓存：`_work/<slug>.pack.json` 缺 `schema_version` 时首次运行自动重建（不删除原始剪藏）。
- 版本/路径：脚本不再写死作者绝对路径；`--skill-dir` 缺省为脚本所在技能目录，`VERSION` 动态读取。

## 升级步骤

1. 备份当前技能目录：复制到版本化备份目录（例：`wechat-clipping-dd.bak-0.2.1/`）。
2. 解压/检出新版本源码包，先跑 `python -I evals/run_evals.py`（期望 34/34 PASS）。
3. 在测试 vault 跑 `env_probe.py --json` → 合成夹具端到端 → `review_packet.py`。
4. 同步 `_DD_Reports/_tools/` 中技能脚本副本；跑 `goal_verify.py --new-user`（新 vault）或作者模式。
5. 若使用成本账本/图/复用层，执行 `reuse_build.py` / `graph_build.py` 增量重建（幂等）。

## 回滚步骤（演练见 CHANGELOG 0.3.0）

1. 将当前技能目录移开或删除；恢复备份目录或检出上一个 tag（如 `v0.2.1`）。
2. 旧版缓存无需回滚（新版仅重建 pack）；若 workspace `_tools` 已同步，复制备份里的 `scripts/` 回
   `_DD_Reports/_tools/` 并对 `baseline_v4 --check` 检查。
3. 跑 `python -I evals/run_evals.py` 与 `python scripts/workflow_audit.py --root <vault>` 确认返回旧版全 PASS。
4. 不重写历史报告/账本；`baseline`/`handoff` 若因工具变化出现 tooling diff，仅记录不强改 frozen 层。

## 破坏性变更策略

若未来需要改 `dd_spec_v5`/`reuse_spec_v5` 字段或报告 7 节结构：必须提供迁移脚本、备份/回滚步骤、旧产物只读
兼容层，并在 CHANGELOG 标 BREAKING 与迁移说明；未确认前不得覆盖旧 tag 或推送破坏性版本。
