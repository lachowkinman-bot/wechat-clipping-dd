# 任务分级路由与 Token 治理（T0–T3）

路由由 `scripts/route_task.py --task <task> --json` 确定性给出。档位只改变覆盖深度与调用量，
**任何档位都不得跳过证据链、blocked 绑定、gate 或 X 排除**。调用前先 `env_probe.py` 探测环境，
再分级；预算触达即 checkpoint / deferred，不得静默半写。

| 档位 | 适用任务 | 执行配方 | 调用/字节预算 | 失败回退 |
|---|---|---|---|---|
| **T0** 机械任务 | triage、dedup、status、next、checkpoint、reuse prescreen/build/index/eval、graph build/eval、spec_lint、handoff、baseline --check、workflow_audit、env_probe、route_task | 纯脚本、LLM=0；输出 JSON/MD 并留痕 | 0 calls / 0 B | 修复输入后重跑；不改 manifest |
| **T1** 常规单篇 | 普通公众号/剪藏单篇 | v5 紧凑：article_pack → evidence_registry → dd_spec_v5 + reuse_spec_v5 → spec_lint → build_report → gate → note → reuse_build | 1 call / ≤8,192 B dd_spec | 拆成 T2；checkpoint |
| **T2** 长文/高风险 | body_chars > 20,000、`--long-form`、`risk=high`、X 壳页候选、多外链争议文 | pack 切片 `--slice/--para`；逐条 probe 外链与交叉证据；blocked 明细；隔离复核抽样（确定性或新上下文）；gate 不放宽 | ≤2 calls / ≤16,384 B；dd_spec ≤8,192 B | 标 degraded B + blocked；人工复核 |
| **T3** 批次/全量 | batch_close、full-queue、resume、批量 `prepare/probe/extract/seed`、`--skill-depth deep` | 5 篇/批显式 plan；准备可并行，`gate→note→reuse_build→成本账本→batch_close→baseline→handoff` 串行加锁；增量复用/图谱/方法论层；断点续跑 | 40 calls / 60,000 B per batch；mean ≤ v4 baseline 21,443 B | 停止并 checkpoint；输出阻断原因 |

### Skill 蒸馏深度档

- `--task skill --skill-depth quick|standard|deep` → T1/T2/T3；`quick` 只做单源资产卡与轻量验证，
  `standard` 走当前 longform-to-skill 三闸门 + A/B，`deep` 才启用多源证据/额外验证且必须显式 opt-in 并单独入账。
- 任何深度档都不能跳过证据/grounding/三闸门；深度档只是预算与允许的额外证据工作，不是降低门禁的理由。

## 探测 → 分级 → 路由 → 预算 → 回退

1. **探测**：`python scripts/env_probe.py --json` 写 `_work/env-report.json`；无网络时离线记录真实
   `needs_manual_browser`/blocked，不绕过。
2. **分级**：`route_task.py` 输出 `auto_tier`；若执行者选了不匹配的 `--tier`，返回 `mismatch:true`
   并说明理由，须在 review packet 记 finding。
3. **路由**：按上表 recipe 执行；T0 禁止 LLM。
4. **缓存/摘要/切片**：pack 缓存键 = `source_sha256 + pack_version + schema_version`；超长文用
   `--slice/--para` 回查，不得只读截断 pack。
5. **预算**：以 `workflow_config.json` 为准（每批 ≤60,000 B/40 calls，单篇 dd_spec ≤8,192 B，
   pack ≤12,000 字符，均值 ≤ v4 基线）；`_meta/reuse_cost_log.jsonl` 记录 bytes/calls/耗时/成功率
   与 `basis=proxy|real`。
6. **失败回退**：预算/门禁失败即 checkpoint 并报告；不允许静默半写或跳过 gate。

## Golden 对比与 token-report

- 同组 golden 任务使用相同输入夹具，分别跑旧流程/新流程，记录 `llm_output_bytes`、`llm_calls`、
  `wall_seconds`、缓存命中与 gate 通过率；写入 review packet 与 CHANGELOG。
- 实测产物写入 `_DD_Reports/_meta/golden_benchmark.json`（schema `dd_golden_benchmark_v1`，含
  `basis=measured_golden_replay`、fixture 字节、每版本 cold/warm 的 wall_seconds/tool_calls/cache_hits/
  success_rate/gate_pass 与 budget 对比）；`review_packet.py` 自动摄入为
  `token_report.golden_benchmark`。无该文件时该字段标 `NOT_COLLECTED`，不得伪造。
- 区分字段：本地实测（wall/tool_calls/cache/success/gate/artifact bytes）为 real local；golden fixture
  输出字节是固定夹具代理（未调用在线 LLM 时真实 API usage 仍为 `NOT_COLLECTED`）；生产账本 `basis=proxy`
  仍单独保留，不得把 proxy 当作真实 token。
- 无实测收益、超预算或候选相对基线 token/调用回归时必须回退；golden 夹具相对 v4 基线的字节下降
  作为 fixture-based 实测对比，不夸大为在线计费 token 下降。
