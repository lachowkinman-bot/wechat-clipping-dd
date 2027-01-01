# 可复现安装与产出（Reproducibility）

目标：其他用户从 GitHub 安装同一版本后，能复现同一质量门槛的尽调产出。质量由**门禁与证据规则**
保证，而不是由某个模型的随机输出保证。

## 1. 获取与安装

```bash
# 源码包（tag / release asset）
git clone https://github.com/lachowkinman-bot/wechat-clipping-dd.git
cd wechat-clipping-dd
git checkout v0.4.0-beta   # 或下载对应 release 的源码 zip
python scripts/env_probe.py --json
python -I evals/run_evals.py   # 期望 RESULT: 34/34 PASS
```

- Python 3.8+，标准库必需；网络探测与原文解析需要 `requests`、`PyYAML`。
- 可选 Node.js：仅 `skill_pipeline.py` 的 longform-to-skill vendor 步骤与图谱 vendor 脚本需要。
- 无需 GPU；本技能不做模型推理。

把技能目录接入 agent 的 skills 路径（例如 `~/.claude/skills/`、`~/.codex/skills/`、
OpenCode 的 skills 目录），或直接在仓库内运行脚本。

## 2. 准备尽调库

```bash
export DD_ROOT=/path/to/Clippings       # Windows PowerShell: $env:DD_ROOT="$HOME\Clippings"
python scripts/dd_pipeline.py triage --diff
python scripts/dd_pipeline.py next --n 5
```

允许目录：`Inbox`、`MTF`、`OverseasRules`、`ZIXUN` 与根目录 `*.md`。被排除的目录严格零读取、
零引用、零修改。

## 3. 跑一批

```bash
# 每篇：prepare → probe → extract → seed
#      → article_pack.py + evidence_registry.py
#      → dd_spec_v5 + reuse_spec_v5
#      → spec_lint.py → build_report.py → gate → note → reuse_build.py
python scripts/route_task.py --task batch --json     # T3 批次路由
python scripts/batch_close.py --root "$DD_ROOT"
python scripts/baseline_v4.py --root "$DD_ROOT" --write --rebase --reason "..."
python scripts/handoff_gen.py --root "$DD_ROOT" --write
python scripts/handoff_gen.py --root "$DD_ROOT" --check
```

零增量 `triage --diff` 在 0.3.1 起字节幂等（保留 `_manifest.generated_at`），可在收尾后安全复跑；
任何写入 manifest 的步骤之后如自动块 stale，重跑 `handoff_gen.py --write` 即可。

批次运维细节（并发边界、staging、X 壳页、常见 lint 错误、Windows 文件锁、成本账本）见
`batch-operations.md`。

## 4. 完整验收

```bash
python scripts/dd_eval.py --root "$DD_ROOT" --json
python scripts/workflow_audit.py --root "$DD_ROOT" --json     # 11/11 PASS
python scripts/reuse_eval.py --root "$DD_ROOT" --json         # 8/8
python scripts/graph_eval.py --root "$DD_ROOT" --json         # 10/10
python scripts/methodology_layer.py check --root "$DD_ROOT" --json
python scripts/methodology_layer.py queue --root "$DD_ROOT" --json
python scripts/methodology_layer.py benchmark-eval --root "$DD_ROOT" --json
python scripts/verification_v2.py report --root "$DD_ROOT" --json
python -I evals/run_evals.py                                   # 34/34
python scripts/review_packet.py --root "$DD_ROOT" --json       # 确定性自审 packet
python scripts/plan_lint.py --root "$DD_ROOT" --require-tag --check-handoff
python scripts/baseline_v4.py --root "$DD_ROOT" --check --json
python scripts/handoff_gen.py --root "$DD_ROOT" --check
python scripts/goal_verify.py --root "$DD_ROOT" --new-user --json   # 新用户验收（无作者 P0-P6 依赖）
python scripts/goal_verify.py --root "$DD_ROOT" --json               # 作者 vault 自动进入作者 DoD 模式
```

验收通过的标准：队列 `pending=0`、`processing=0`、`blocked=0`、
`unique_done == unique_total`；`triage --diff` 为 0；各套件全 PASS；`manual_review_status`
仍为真实 `pending`。

## 5. 哪些是确定性的，哪些不是

- **确定性**：triage/dedup/sha、metrics 复算、schema 校验、blocked 绑定、report 结构、
  成本账本字段、基线快照、handoff 块、eval 套件。
- **依赖外部网络**：原文可访问性、外链 HTTP 状态、Wayback 快照、验证码/登录壳页。同样的 URL
  在不同时间可能得到不同状态；因此必须记录真实状态与降级等级，而不是假定成功。
- **依赖内容判断**：三轴评级、摘要、复用卡文字。不同执行者可能措辞不同，但必须满足同一组硬规则：
  单源不得事实轴绿；无法判定必须绑定 blocked 与真实 attempts；不得伪造访问。

## 6. 可复现产出的最低检查单

- [ ] `VERSION` 与 release/tag 一致，`CHANGELOG` 有对应条目。
- [ ] `python -I evals/run_evals.py` 全 PASS。
- [ ] 每篇 dd_spec ≤ 8,192 B，批次总计 ≤ 60,000 B。
- [ ] 每批成本行齐全且不超预算。
- [ ] `workflow_audit` 11/11、`reuse_eval` 8/8、`graph_eval` 10/10。
- [ ] `methodology_layer.py check` 全过；`verification_v2.py report` 无伪造的 `human_approved`；`benchmark-eval` 通过且 `human_review_status=pending` 如实保留。
- [ ] `baseline_v4 --check` OK、`handoff_gen --check` fresh。
- [ ] `goal_verify` 全过，`manual_review_status` 未被伪造。

## 7. 发布包内容

GitHub release（tag `v0.4.0-beta`，待真人 reviewer 签核后才发 `0.4.0` final）包含：GitHub 自动生成的源码 zip/tar.gz，以及附加的
`clipping-dd-0.4.0-beta.zip`（校验和 `clipping-dd-0.4.0-beta.zip.sha256`）。安装后先跑 env_probe 与 evals，
再按本文件连接自己的剪藏库；发布资产只含代码/文档/合成夹具，不含任何真实剪藏或第三方正文。
