# Reuse policy（复用资产层 rubric）

> 适用：wechat-clipping-dd v5 复用智能层（P3+）。规划依据 `_DD_Reports/_REUSE_WORKFLOW_PLAN.md` §3.7、§4.3 P3、§4.4 G3、§8.3；阈值/覆盖以 `_DD_Reports/_meta/workflow_config.json → reuse_backfill_rule` 为准。

## 1. 预筛与评级（zero-token）

- 范围：manifest 中 `status != skipped` 且 `count_as_unique != false` 的全部唯一源文章（当前 886）。
- 脚本：`reuse_prescreen.py` 只读本地剪藏文本 + manifest，不联网、不调 LLM；输出 `_reuse/_prescreen.jsonl` 与 `_data/_reuse_prescreen.json`。
- score∈[0,1]：篇幅(≤0.15) + 方法关键词(≤0.25) + 代码围栏(≤0.15) + 仓库/论文链接(≤0.15) + 模板/清单词(≤0.10) + 标题结构(0.07) + 表格(0.05) + 数字密度(≤0.08)。
- 校准阈值（`REV-018`，§9 校准）：**high ≥ 0.85、medium ≥ 0.75**；其余 low（规则 stub）。
  - 校准证据：初始 0.70/0.40 下 163/220 done 被判高/中潜（关键词普遍命中，失去区分度）；校准后 done 9 篇（high 5 + medium 4）、全部唯一源 38 篇进入 full card 队列。
- 回填规则：
  - **done 中 high/medium** → 必须生成 full `reuse_spec_v5` 复用资产卡；
  - 其余（含 pending/processing 及低潜）→ 规则 stub（`reuse_stub_v1`）+ prescreen 信号，待其批次处理或人工升级；
  - batch 46（v5 live pilot）5 篇 → 必须 full card。

## 2. 复用资产卡（`_reuse/<slug>.md` + `_data/<slug>.reuse.json`）

- 首行固定：`复用评级 | 最佳可复用资产 | 代码许可证 | Skill 适配度 | 可组合对象`。
- 六块：A 可复用方法论 / B 可落地代码·脚本·应用 / C Skill 蒸馏候选 / D 设计架构·运行逻辑·行动规划 / E 互补组合与本体映射 / F 权利与证据缺口。
- full 卡的数据为 `reuse_spec_v5`（`schemas/reuse_spec.schema.json`，additionalProperties:false；由 `reuse_build.py` 渲染模板）。
- 每项资产必须有 `source_refs`（原文 1-based 行号 `L12` / `L12-L30`、段落 `P3`、证据 `EV-*` 或 URL，至少 1 项）与 `rights` 分类；每条资产写清 `reuse_mode`（direct / adapt / rewrite_reference / blocked）。

## 3. 许可与权利（逐资产）

| 对象 | 规则 |
|---|---|
| 文章原文内容 | 默认受版权保护：`rights_class=reference_rewrite_only`、`reuse_mode=rewrite_reference`、obligations 含“用自己的话重写，不逐字复制原文”。仅在明确开放许可（CC BY 等）且有许可原文证据时按许可署名引用。 |
| 被引代码仓库 | 仅接受 MIT / Apache-2.0 / BSD-2/3-Clause / ISC / Unlicense / CC0-1.0；GPL/AGPL/LGPL、无 LICENSE、非商用/仅供学习一律不用（标 blocked / reference_rewrite_only）。必须读取 LICENSE 原文并记 `spdx` + `license_evidence_url`；不信任 GitHub API 字段。 |
| 未知/不确定 | `reference_rewrite_only` 或 `blocked`，绝不 `direct_commercial_ok`。 |
| 合规判定 | `reuse_eval` RE-03 强制：`rights_class ∈ {direct_commercial_ok, attribution_required}` 必须同时有 `spdx` 与 `license_evidence_url`；本策略为工作流元数据规则，不构成法律意见。 |

## 4. Skill 蒸馏候选（`skill_candidates[]`）

- 路由：`longform-to-skill` 路由 A（操作方法论）/ B（技术规范）/ C（思维洞察）/ D（单篇文章）/ E（人文思想）/ F（创作技法）；`confidence` high/medium/low；低置信或 `scopeWarning` 需人工仲裁（H2）。
- `suggested_name`：`^[a-z0-9][a-z0-9-]{1,63}$`；`stages` 1–12 个阶段名；`status` 仅 `candidate/verified/rejected`。
- `verified` 必须同时具备：三闸门（lint / ground-check / license-scan）exit 0、A/B 有实测记录且不触发冗余预警、署名/NOTICE、grounding/source 在技能包外、`artifact_path` 指向 `_skills/<name>/`。不得硬造 `verified`。
- v0.4 起验证状态拆为 `auto_verified` / `human_approved`（侧车 `verification_v2.json`）：自动门禁只产生 `auto_verified`；`human_approved` 必须真实 reviewer name + timestamp；旧 `skill_record.json` 不重写，迁移为 `auto_verified_legacy`。
- 不把纯资讯硬做成 skill。

## 5. 看板与验收

- `reuse_index.py` → `_REUSE_INDEX.md` + `_data/_reuse_index.json`（行/计数可从磁盘复算；不手改）。
- `reuse_eval.py` 硬检查（必须全 PASS）：RE-01 prescreen 覆盖 100% 唯一源；RE-02 全部有卡/stub 文件；RE-03 full 卡 schema+assets+license 证据 / stub schema 合法；RE-04 md 首行+六块；RE-05 done 高/中潜全 full；RE-06 b46 live pilot 全 full；RE-07 无 X 引用；RE-08 索引可复算。
- 人工门 H1（G3）：抽 10 张复用资产卡由真人评审 ≥9/10“一眼看懂”（reviewer/时间/逐张结果记入 `_meta/verify/P3_VERIFY.json`），自动脚本不得代填。

## 6. 失败处理

- schema/规范校验失败：按定向错误修复；同一资产不整篇重读。
- 许可证未知/非白名单：标 `reference_rewrite_only`/`blocked`；不生成可直接商用产物。
- 预筛漏检/误检：记录样本 → 调规则 → 新增 fixture/回归 → 全量回测 → 升版后再跑（§9）。
