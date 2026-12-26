# clipping-dd

English | [简体中文](README.zh-CN.md)

**Resumable, auditable due-diligence workflow for your own local Markdown clippings — with a v5 reuse-intelligence layer.**

> Repository & skill id: `wechat-clipping-dd` (historical identifier kept for compatibility; the workflow is source-agnostic for local Markdown clippings). Public name: **clipping-dd**. Not affiliated with, endorsed by, or sponsored by any platform. See [COPYRIGHT.md](COPYRIGHT.md).

- **Current version**: `0.3.2` (2026-12-26) — 28/28 evals; 0.3.2 fixes zero-diff triage idempotence ordering on real vaults (batches 188–189); 0.3.1 hardening: `blocked_ref` item-text parity, byte-budget guidance, bilingual docs, copyright/trademark-safe public metadata.
- **License**: Apache License 2.0 (`LICENSE`, `NOTICE`).
- **Skill entry**: `SKILL.md` (Claude Code / Codex / OpenCode / Agent Skills compatible; `name: wechat-clipping-dd`).

## What it does

Process local Markdown clippings through an auditable queue: full triage → risk-based batches of five → claim-level fact checking on three axes (facts / evidence / intent) → fixed 7-section report + quality gate → output-level evals, dedup, periodic review, handoff and an 11-item workflow audit.

On top of the frozen v4 report/ledger base, the **v5 reuse intelligence layer** adds (as sidecars, never rewriting old reports):

- compact `article_pack` + `evidence_registry` (evidence IDs and access records);
- `dd_spec_v5` (≤ 8,192 B, semantic floors) and `reuse_spec_v5`;
- zero-token reuse prescreening, reuse asset cards and a recomputable index;
- fixed-version Skill distillation via `longform-to-skill` v1.4.7 (three gates + A/B evaluation);
- knowledge graph / ontology v0.1 (nodes, edges, JSON-LD, `complements` adjudication);
- token/cost ledger, batch-close integration, task routing T0–T3, deterministic review packets and new-user acceptance.

## Safety, copyright & compliance (read first)

- **Local-only**: works on Markdown clippings the user already has locally and lawfully obtained; all outputs stay in the local `_DD_Reports/` vault.
- **No scraping / no bypass**: does not host, upload, crawl or redistribute article content; does not bypass login, CAPTCHA, paywall, DRM, cookie injection or proxy pools. Failed probes are recorded honestly as `access_blocked` / `needs_manual_browser`.
- **No third-party text in this repository**: the repo contains only code, docs, schemas and synthetic fixtures; do not commit real clippings or generated reports.
- **Trademarks**: not affiliated with Tencent, WeChat, Obsidian or any other platform; platform names are used descriptively only. GitHub metadata uses neutral `clipping-dd` wording.
- **User responsibility**: verify rights before sharing reports; reports may contain short quotations. See [COPYRIGHT.md](COPYRIGHT.md) and `references/copyright-safety.md` (takedown/complaint process included).

## Quick start

```bash
# Python 3.8+; requests + PyYAML for probing/parsing; Node.js only for optional skill-distillation vendor steps
export DD_ROOT=/path/to/Clippings        # Windows PowerShell: $env:DD_ROOT='<vault path>'
# or pass --root to commands

python scripts/env_probe.py --root "$DD_ROOT" --json     # runtime probe -> _work/env-report.json
python -I evals/run_evals.py                             # 28/28 regression evals

python scripts/dd_pipeline.py triage --diff
python scripts/dd_pipeline.py next --n 5
# per article (v5 compact flow):
#   prepare -> probe -> extract -> seed
#   article_pack.py -> evidence_registry.py
#   dd_spec_v5 + reuse_spec_v5 -> spec_lint --strict
#   build_report.py -> gate -> note -> reuse_build.py
python scripts/dd_pipeline.py checkpoint
python scripts/batch_close.py --root "$DD_ROOT"          # review, eval, reuse/graph refresh, handoff, 11-item audit
python scripts/baseline_v4.py --root "$DD_ROOT" --write --rebase --reason "batch N closed"
python scripts/handoff_gen.py --root "$DD_ROOT" --write --check
```

## Directory layout

```text
SKILL.md                   Agent Skills entry (triggers, workflow contract, license/attribution)
README.md                  English homepage (this file)
README.zh-CN.md            Chinese README (linked from the homepage)
COPYRIGHT.md               Copyright, trademark, non-affiliation and takedown policy
LICENSE / NOTICE           Apache-2.0 full text + attribution and third-party notices
VERSION / CHANGELOG.md     version 0.3.1 and change history
scripts/                   deployable scripts (see table)
schemas/                   JSON Schema drafts for dd_spec / reuse_spec / graph
references/                reusable policies, runbooks and manifests
evals/                     28 regression evals (E1–E28) and golden cases
tests/                     fixture builders and schema samples
```

## Scripts

| Script | Purpose |
|---|---|
| `dd_pipeline.py` | triage (`--diff`, zero-diff byte-idempotent) / next / prepare / probe / extract / seed / gate / note / checkpoint / status |
| `build_report.py` | spec → `_data/<slug>.json` + fixed 7-section `<slug>.dd.md` (v4/v5 compatible) |
| `article_pack.py` | compact cached article pack (pack.json/md; prunes excluded dirs) |
| `evidence_registry.py` | external URL probe / Wayback CDX → stable evidence IDs and access records |
| `spec_lint.py` | `dd_spec_v5` / `reuse_spec_v5` field and semantic validation (incl. blocked_ref item-text parity) |
| `reuse_prescreen.py` | zero-token reuse prescreen (high 0.85 / medium 0.75) |
| `reuse_build.py` | render `_reuse/<slug>.md` six-block cards + `_data/<slug>.reuse.json` |
| `reuse_index.py` | recomputable `_REUSE_INDEX.md` / `_data/_reuse_index.json` |
| `reuse_eval.py` | 8 hard checks for the reuse layer |
| `skill_pipeline.py` | fixed-version `longform-to-skill` wrapper: prepare / verify / finalize / status |
| `graph_build.py` | build `_graph/` (ontology, nodes/edges JSONL, JSON-LD, stats, complements candidates) |
| `graph_eval.py` | 10 hard checks for the graph |
| `workflow_audit.py` | 11-item closed-loop audit (writes `_WORKFLOW_AUDIT.md`; keeps manual pending) |
| `batch_close.py` | batch close (checkpoint → review → dd_eval → reuse/graph refresh → handoff → audit) with pipeline lock |
| `dedup.py` | URL/sha/body duplicate scan and `--apply` |
| `periodic_review.py` | per-batch review (`_REVIEW.md`) |
| `dd_eval.py` | output-level scorecard + baseline regression (idempotent snapshots) |
| `handoff_gen.py` | deterministic handoff block (`--write` / `--check`) |
| `baseline_v4.py` | frozen v4 baseline snapshot check / generation rebase |
| `plan_lint.py` | plan/config/phase/artifact consistency checks |
| `goal_verify.py` | author DoD / new-user acceptance verifier (auto mode selection) |
| `env_probe.py` | runtime environment probe → `_work/env-report.json` |
| `route_task.py` | deterministic T0–T3 task tier routing and budgets |
| `review_packet.py` | deterministic review packet with evidence index, repro commands, risk samples |
| `schema_check.py` / `common.py` | JSON Schema validator / shared helpers (atomic writes, lock retries) |

## Evals, gates & acceptance

- `python -I evals/run_evals.py`: **28/28 PASS** (schema rejection, incremental triage incl. zero-diff byte-idempotence, dedup, metrics recompute, excluded-dir boundary, plan consistency, reuse roundtrip, skill pipeline, graph roundtrip, 11-item audit, dd_eval idempotence, non-WeChat extraction, env probe, new-user acceptance, task routing, review packet, docs/manifest consistency, cache `schema_version`, close lock + atomic write).
- `python scripts/workflow_audit.py --root "$DD_ROOT"`: **11/11 PASS**; `manual_review_status` stays honestly `pending`.
- `python scripts/goal_verify.py --root "$DD_ROOT" --skill-dir <skill dir> --new-user --require-tag`: new-user acceptance without author-only P0–P6 meta.
- `python scripts/plan_lint.py --root "$DD_ROOT" --require-tag --check-handoff`: 14/14; `baseline_v4 --check`: BASELINE OK; `handoff_gen --check`: fresh.

Operational lessons from live batches are codified in `references/batch-operations.md`, `references/dd-spec-prompt.md` and `references/copyright-safety.md`.

## Reproducibility & releases

- Use tag `v0.3.2` or the matching release asset `clipping-dd-0.3.2.zip`; run `python scripts/env_probe.py --json` and `python -I evals/run_evals.py` (28/28), then point `DD_ROOT` at your vault.
- Deterministic vs network-dependent steps and the minimum acceptance checklist are in `references/reproducibility.md`; long-queue operations are in `references/batch-operations.md`; task routing is in `references/task-routing.md`.

## License & attribution (Apache-2.0, important)

Copyright 2026 **lachowkinman-bot (WenMoo)**. Licensed under the Apache License 2.0 (`LICENSE`; notices in `NOTICE`).

> **Non-author distribution, redistribution, adaptation, integration or commercial use must prominently credit the author and link to this repository** (e.g. “Based on clipping-dd / wechat-clipping-dd by lachowkinman-bot (https://github.com/lachowkinman-bot/wechat-clipping-dd)”) and retain the full `NOTICE`. Marking only “Apache-2.0” is not enough; non-commercial use (research, teaching, evaluation) must also retain `NOTICE` and attribution.

Skill distillation calls **longform-to-skill v1.4.7** (Apache-2.0, author lachowkinman-bot / WenMoo, https://github.com/lachowkinman-bot/longform-to-skill); derivative works must retain its notice and attribution.

Reference docs: `references/reuse-policy.md`, `references/eval-policy.md`, `references/dedup-policy.md`, `references/workflow-cadence.md`, `references/dd-spec-prompt.md`, `references/batch-operations.md`, `references/reproducibility.md`, `references/task-routing.md`, `references/script-manifests.md`, `references/review-revision-policy.md`, `references/migration-rollback.md`, `references/copyright-safety.md`.
