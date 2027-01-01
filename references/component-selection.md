# 组件选型与优中选优记录（v0.4.0-beta）

> 日期：2026-12-26（GitHub API 只读核验）；本文件是 P-1 的选型依据。
> 原则：按能力单元复用；许可证一票否决；与现有基线对比；平局保留更简单/本地化方案。
> 评分权重：产出质量 30 / 可复用性 20 / Token 与成本 15 / 自进化 15 / 工程成熟度 10 / 接入成本 10。

## 1. 准入规则

1. 必须能在仓库根目录定位到 `LICENSE`（仅 README 声称许可证不算通过）。
2. 第三方依赖不得包含 GPL/AGPL/非商用限制；必须记录固定 commit、许可证、采用方式。
3. 与现有基线（`longform-to-skill` v1.4.7 + 三闸门 + `eval-skill` + 图形/成本账本）对比；
   只有可独立测试、可降级、跨平台（Windows 优先）的模块才允许代码级采用。
4. `adopt / adapt / vendor` 需 `license_file_verified=true`；否则只能 `design_only` 或 `reject`。
5. 评分卡机器可读文件：`_DD_Reports/_meta/component_scorecard.json`（由 `methodology_layer.py
   component-check` 校验）。

## 2. 只读核验结果（固定 commit）

| 项目 | License | 结论 | 采用方式 | 关键依据 |
|---|---|---|---|---|
| `kangarooking/cangjie-skill` @ `9ebc23b` | MIT | 长内容/书籍首选 | adapt（设计） | 9ebc23b；`capability bundle` 单一事实源、RIA-TV++ 七阶段、本地 `scripts/cangjie.py`、schemas/tests/benchmarks |
| `JuneYaooo/teacher-to-skills` @ `0ca966c` | Apache-2.0 | 教学场景首选 | adapt（设计） | 证据层/老师层/练习层/个人私有学习层分离；诊断-练习-评分-逐步放手 |
| `titanwings/distilly`（原 Colleague.SKILL）@ `0afc45c` | MIT | 岗位/专家首选 | adapt（设计） | Work Skill + Persona 双层、追加材料、自然语言纠错、版本归档/回滚；README 自述仍为 demo，故不直接依赖 |
| `alchaincyf/nuwa-skill` @ `9ea3fb2` | MIT | 公开人物调研参考 | design_only | 调研→提炼→验证、诚实边界；只借研究结构，不做冒充 |
| `VectorSpaceLab/AREX-Skill` @ `ac3fe1a` | Apache-2.0 | 仓库场景首选 | adapt（设计） | 仓库能力族、执行命令、验证/恢复、刷新与图谱路由；后续 P2 独立沙箱接入 |
| `SkillNerds/xskill` @ `d07bdcf` | MIT | 真实反馈进化参考 | design_only | 版本独立、真实流量 canary A/B、体验分淘汰；工程量大，不接其团队服务/遥测 |
| `sybil-solutions/skill-distill` @ `4c3b307` | MIT | 教师-学生验证参考 | design_only | 3 次试验、首次出错定位、人工最终验收；依赖 tmux，Windows 只借规则 |
| `agentsope/SkillAlchemy` @ `3ca46b3` | MIT | 证据准入/深度档参考 | design_only | 隐含需求发现、只准入证据支持的流程；深度档映射到现有 `route_task.py` T0–T3 |
| `AmitPoonia/pydstl` @ `a0ec61f` | README 声称 MIT，仓库无 LICENSE 文件 | **不进入代码复用池** | design_only | 单文件级小库、1 star、重依赖（pydantic-ai/sqlite-vec/sentence-transformers，Python≥3.12）；只借 `add_evidence/retrieve/distill` API 形态，自研轻量证据层 |
| `aiming-lab/SkillRL` @ `4d984d4` | MIT | **研究参考，不进生产依赖** | reject | RL/轨迹研究型代码，运行成本与维护风险高 |

## 3. 落位

- 方法论契约、证据层、队列与 benchmark：`methodology_layer.py`（自研，借鉴 `skill-distillation`
  的 `C/π/T/R`、L1/L2/L3 概念与 SkillAlchemy 的证据准入原则）。
- 状态迁移：`verification_v2.py`（`auto_verified` / `human_approved` / `legacy` 分离，旧 `skill_record.json` 不重写）。
- v0.4.0 稳定承诺：长文/公众号（playbook / technical_tutorial / 多源证据簇）+ 课程/书籍教学；
  `code_repo` / `expert_person` / `session_trace` 仅保留接口与后续版本计划。
- 依赖：核心保持 Python 标准库优先；可选 embedding/本地模型/代码执行器、tmux 都不作为核心依赖。

## 4. 发布边界

- 引擎层可公开（Apache-2.0 + NOTICE + 第三方许可清单）。
- `auto_verified` 仅内部；只有 `human_approved` 且 `reference_only` 合规的技能进入公开 showcase。
- 原始剪藏、`source.txt`、`grounding.json`、反馈日志、学习记录、会话轨迹与私有基准数据永不公开。
