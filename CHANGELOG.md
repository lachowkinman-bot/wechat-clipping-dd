# Changelog

## Unreleased (0.2.0 development) - 2026-12-18

- v5 reuse layer P0: v4 baseline snapshot + three draft schemas + schema validator.
- `scripts/baseline_v4.py`: read-only v4 baseline snapshot (`--write` / `--check`), X-clean boundary guard.
- `scripts/schema_check.py`: zero-dependency JSON Schema subset validator (`$ref`, type, enum, const, pattern, required, additionalProperties, oneOf, ...).
- `schemas/dd_spec.schema.json`, `schemas/reuse_spec.schema.json`, `schemas/graph.schema.json`: v5 draft contracts (compact DD spec, reuse asset card spec, graph node/edge record).
- `tests/schema_samples.py`: valid/invalid sample instances for the three draft schemas.
- `evals/run_evals.py`: E9 (schema accept/reject, 24 checks) + E10 (baseline snapshot write/check/drift/X clean, 9 checks); suite now 10/10 PASS.
- v5 reuse layer P1 (mechanical base, pack v1 frozen):
- `scripts/article_pack.py`: zero-token compact pack — frontmatter, headings, paragraphs with 1-based line ranges/ids (P/H), numbers, dates, quotes, code blocks (fence coverage), tables, links (meaningful), images; deterministic output cached by source sha256 + pack_version; hard 12k-char pack.md budget; `--slice`/`--para` lookup for long articles; explicit X prune.
- `scripts/evidence_registry.py`: wraps probe.json/source.json into stable `EV-<sha1(url)[:12]>` evidence IDs with status/HTTP/Wayback/access records (`_work/<slug>.evidence.json`); `--live` delegates to dd_pipeline probe.
- `scripts/spec_lint.py`: schema + semantic lint for dd_spec / reuse_spec / graph(JSONL) — verdict/evidence/blocked binding/channels/axis rules, evidence registry referential integrity, source_sha vs manifest, reuse rights evidence rules, graph dangling-edge check, X-reference rejection, targeted fix hints.
- `tests/fixtures.py`: `build_pack_vault()` (normal w/ code+table+links, missing frontmatter, 120-paragraph long text, no-link, X-secret).
- `evals/run_evals.py`: E11 (article_pack, 15 checks) + E12 (evidence_registry + spec_lint, 16 checks); suite now 12/12 PASS.

## 0.1.0 - 2026-12-15

- 首个版本：可续跑公众号剪藏批量尽调技能。
- `dd_pipeline.py`：全量 triage（增量 `--diff`、保留 done/processing/skipped 与去重标注）、prepare/probe/extract/seed、gate、checkpoint。
- `build_report.py`：从紧凑 spec 生成 7 节报告与可复算 `_data/*.json`。
- `dedup.py`：同一 canonical URL / sha256 / 高相似正文的通用去重，`--apply` 安全应用（pending→skipped，done 保留审计）。
- `periodic_review.py`：每批复盘（进度、质量门、去重、X 排除、源不可变）。
- `dd_eval.py`：输出级评测分数卡 + 基线回归（metrics 复算、轴一致性、blocked 绑定、溯源规则等）。
- `handoff_gen.py`：确定性交接块（snapshot_id、计数、Evals、签核边界）。
- `workflow_audit.py`：七项长期运营闭环逐项审计。
- `batch_close.py`：checkpoint → 复盘 → Eval → 交接 → 审计的固定收尾。
- `evals/` 夹具用例：canonical URL、正文相似、增量 triage、去重、metrics 复算、handoff、工作流审计冒烟。
