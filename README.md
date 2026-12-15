# wechat-clipping-dd

可续跑的公众号/Obsidian 剪藏批量尽调技能：全量 triage → 风险分批（5 篇/批）→ 七步单篇尽调 →
三轴分级（事实/证据/意图）→ 质量门 → 定期复盘/去重/Evals/交接/工作流 review-revision。

## 安装

把本目录放到技能目录（例如 `~/.agents/skills/wechat-clipping-dd`），或直接使用本仓库。

依赖：Python 3.8+；`dd_pipeline.py` 另需 `requests`、`PyYAML`（probe/解析用）。

## 使用

```bash
export DD_ROOT=/path/to/Clippings      # 或 --root 参数
python scripts/dd_pipeline.py triage --diff
python scripts/dd_pipeline.py next --n 5
# 逐篇 prepare/probe/extract/seed → spec → build_report.py → gate → note
python scripts/dd_pipeline.py checkpoint
python scripts/batch_close.py --root "$DD_ROOT"
```

完整流程见 `SKILL.md`；运营节奏见 `references/workflow-cadence.md`；去重见
`references/dedup-policy.md`；Evals 见 `references/eval-policy.md`。

## 目录

```
SKILL.md                  触发与流程契约
scripts/                  dd_pipeline / build_report / dedup / periodic_review /
                          dd_eval / handoff_gen / workflow_audit / batch_close / common
references/               运营节奏、去重、Eval 策略
evals/                    回归用例（python -I evals/run_evals.py）
tests/                    夹具构造
```

## 安全边界

- 只读原剪藏；不读取被排除的 `X/` 目录。
- 不绕过登录/验证码；不可访问项如实记录为 blocked。
- 人工签核必须由真人完成；自动脚本只负责扫描、留痕和门禁。
