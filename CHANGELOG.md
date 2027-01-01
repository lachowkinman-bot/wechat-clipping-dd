# Changelog

## 0.4.0-beta - 2027-01-01

v0.4 methodology & skill-lifecycle layer (beta: automated gates pass; real human review remains `pending` per Q14):

- **P-1 component selection**: `references/component-selection.md` + `_meta/component_scorecard.json` (fixed commits/licences from read-only GitHub API check on 2026-12-26); `methodology_layer.py component-check` enforces licence evidence, adoption mode and weighted scorecard. Cangjie-Skill, Teacher-to-Skills, Distilly, AREX-Skill, xskill and sybil skill-distill are adapted as designs; pydstl (no root LICENSE file) and SkillRL stay design/research-only.
- **Methodology contract v1** (`methodology_layer.py build/check`): `C/π/T/R` non-empty contract, `archetype`, `L1/L2/L3` distillability per asset, `distill_depth` mapped to existing T0–T3 budgets; teaching archetype adds `diagnose/practice/rubric/release`; 5 synthetic copyright-clean teaching fixtures validate mechanics (not real-course efficacy); sidecar `_methodology/<slug>.json`, `_data/_methodology_index.json`, `_METHODOLOGY_INDEX.md`.
- **Local evidence store** (`methodology_layer.py evidence/query`): SQLite evidence DB of rewritten asset metadata only (no source text, no external vector DB/embedding dependency, no X access), deterministic keyword retrieval and lightweight clusters.
- **Candidate queue + golden benchmark** (`queue`, `benchmark-init`, `benchmark-eval`): `priority/backlog/concept_only/reject/verified` buckets; 60-case (30+30) benchmark with 20% holdout, provisional auto labels and `human_review_status=pending`; recall/false-priority/three-run-consistency metrics.
- **Verification v2** (`verification_v2.py`, `skill_pipeline.py finalize`): legacy `skill_record.json` left byte-identical; new ledger `verification_v2.json` with `candidate → auto_verified → human_approved`; `auto_verified_legacy` migration; attribution Account/Author inherited from `reuse_spec.graph`; `human_approved` requires real `--reviewer-name` + `--reviewed-at`; finalize triggers graph/audit/handoff refresh when vault artifacts exist.
- **Batch close integration**: `batch_close.py` refreshes methodology build/check, evidence store and skill queue when v5 specs exist.
- **Skill depth routing**: `route_task.py --task skill --skill-depth quick|standard|deep` maps to T1/T2/T3.
- **Tests**: E17 extended; E29–E34 added (component scorecard, verification v2, methodology contract, evidence store, queue+benchmark, skill depth routing); full suite **34/34 PASS**.
- **Docs**: README/README.zh-CN/SKILL/references updated; release remains `0.4.0-beta` until a real reviewer completes the 12-case blind sample + skill sign-off required by the agreed Q7/Q14 gate.

## 0.3.2 - 2026-12-26

Patch fix for the 0.3.1 zero-diff triage idempotence (found during batches 188–189 verification on the live vault):

- **Fix `dd_pipeline.py triage` idempotence ordering**: 0.3.1 compared `old["items"]` (stored sorted by `-risk, path`) with freshly built `items` (still in path order), so the equality was false on real vaults whenever risk order differed from path order — repeated zero-diff triage still rewrote `generated_at`. Now both sides compare `ordered_items` (sorted by `-risk, path`). Before: zero-diff real-vault triage changed `manifest.generated_at` and bytes each run; after: byte-identical manifest and stable `generated_at` (verified on live vault: repeated triage hash unchanged).
- **Regression strengthened**: E3 fixture now includes `Inbox/z_risky.md` (high risk, path-last) so fresh items order differs from sorted order; golden `triage.first_total` 2→3. Without the fix E3 fails (idempotence checks), with the fix 17/17 checks; all evals **28/28 PASS**.
- Docs: README.md / README.zh-CN.md version and release asset updated to `0.3.2` / `clipping-dd-0.3.2.zip`; `references/script-manifests.md` and `references/reproducibility.md` bumped; `_tools` copy synced; no spec/report schema changes.

## 0.3.1 - 2026-12-24

Operational hardening from live batch 187 (5 new clippings) + bilingual docs + copyright/trademark risk controls:

- **`spec_lint.py` blocked_ref parity**: non-vague `无法判定` claims must set `blocked_ref` to the exact `blocked_items[].item` text; id-only refs (`BLK-01`) are now rejected with a targeted hint. Before: lint accepted id-only while `build_report.expand_v5` dropped `id` and `gate` matched item text, so a lint-valid spec failed at gate. E12 extended 16→18 checks.
- **Zero-diff triage byte-idempotent** (`dd_pipeline.py`): when items/counts are unchanged, `_manifest.json.generated_at` and bytes are preserved. Before: a repeated `triage --diff` with `new=0 changed=0 removed=0` still rewrote `generated_at`, making the handoff auto block stale (PL-12) and drifting the frozen baseline; after: repeated verification is harmless (E3 extended 13→17 checks).
- **Sedimented runbook lessons**: `references/dd-spec-prompt.md` adds byte-budget compression order (batch 187 drafts 8,791–10,217 B → 7,177–8,191 B final, all ≤8,192 B, semantic floors kept); `references/batch-operations.md` adds blocked_ref item-text parity, CJK-glued URL 404 handling (record real not_found + pending pure URL; do not edit source/manifest), per-batch close order (`batch_close` → baseline rebase → handoff write/check → plan_lint → goal_verify), and batch 187 cost note (57,989 B / 5 calls ≤ 60,000 B).
- **Copyright / trademark / DMCA-safe posture**: new `references/copyright-safety.md` and `COPYRIGHT.md` (local-only, no scraping/login/paywall/DRM bypass, no content redistribution, non-affiliation with platforms, takedown process, neutral public metadata and release asset naming).
- **Bilingual docs & metadata**: `README.md` is now the English homepage with a link to `README.zh-CN.md`; GitHub description/topics drop platform trademark wording (`wechat` topic removed; neutral `clipping-dd` topics added); release asset uses `clipping-dd-0.3.1.zip`; `SKILL.md` description/refs updated.
- Evals **28/28 PASS** (E3 17/17, E12 18/18); `_tools` copies synced; workspace changes recorded (REV-028); GitHub release `v0.3.1` published with verification. `manual_review_status` remains honestly `pending`.

## 0.3.0 - 2026-12-23

Skill iteration review v3 (minor: new runtime/governance capabilities; no breaking spec/report changes):

- **Environment probe** `scripts/env_probe.py`: writes `_DD_Reports/_work/env-report.json` (OS/shell/Python/deps/node/git/gh/network/permissions/path encoding/timezone/first_run) with 0.5s network probe and offline-safe hints; unavailable/offline probes explicitly carry `status: NOT_COLLECTED` (`mode: not_probed` for `WCDD_ENV_NO_NETWORK=1`). E22 added (RED first missing script, GREEN 10/10 checks).
- **Task routing** `scripts/route_task.py`: deterministic T0–T3 tiers, recipe, budgets (T0 LLM=0; T1 8,192 B; T2 16,384 B; T3 40 calls/60,000 B), mismatch reporting, guardrails. `references/task-routing.md`; E24 added.
- **Review packet** `scripts/review_packet.py`: writes `_meta/review_packet.md/.json` with evidence index, repro commands, env lock, deterministic self-review labelled 「自审（确定性）·未达独立审计强度」, risk samples, `cross_review=not_performed`, manual pending; never claims third-party audit. It ingests `_DD_Reports/_meta/golden_benchmark.json` (`dd_golden_benchmark_v1`, `basis=measured_golden_replay`) into `token_report.golden_benchmark`; when absent the field is `NOT_COLLECTED`. Revision records read the tail of `goal_log.jsonl` so latest entries survive logs >60k chars. `references/review-revision-policy.md`; E25 added and extended to 15/15 checks (golden benchmark ingestion + goal_log tail).
- **goal_verify decoupling**: auto-locates skill dir, reads `VERSION` dynamically, splits author DoD (`--author-dod`/auto when phase_status exists) from new-user acceptance (`--new-user`, NU-01..NU-11) which has no P0–P6/goal_state/P4_VERIFY dependency. Removed hardcoded `DEFAULT_SKILL_DIR`/`FINAL_VERSION` from `goal_verify.py`, `baseline_v4.py`, `plan_lint.py`. E23 added (new-user fixture + forged/missing-report negatives).
- **Cache schema_version**: `article_pack.py` adds `schema_version=1` and cache key `source_sha256 + pack_version + schema_version`; stale cache auto-rebuilds. E27 added.
- **Serialization**: `batch_close.py` acquires `_meta/pipeline.lock` (fails fast on concurrent close); `common.dump_json` writes via tmp+`os.replace` with WinError 5/32 retries. E28 added.
- **Rename resilience**: `plan_lint.py` PL-7 now accepts historical batch-plan slugs absent from the manifest only when an archived `<slug>.dd.md` + `_data/<slug>.json` pair remains (for externally renamed/deleted source files); missing archived output still fails. E13 extended (no eval count change). External triage of renamed/new clippings remains canonical (no hand-edited manifest).
- **Docs/manifests**: `references/script-manifests.md` covers all 26 scripts; `evals/README.md` now lists all 28 evals; docs consistency test E26 checks VERSION/CHANGELOG/README/eval table/script manifest/no absolute paths/no stale 20/20. Fixed stale eval counts in batch-operations/reproducibility/README/SKILL.
- **Migration/rollback**: `references/migration-rollback.md` documents 0.2.x→0.3.x compat, backup, upgrade, rollback drill; no historical reports/ledgers modified.
- Evals **21/21 → 28/28** (E22–E28 six new + E21 retained); baseline_v4/plan_lint/goal_verify unaffected for author vault after tool sync. Release candidate `v0.3.0-rc.1` built locally; remote push/tag/release awaits explicit user confirmation.

## 0.2.1 - 2026-12-22

Full-queue operational hardening after a 180-batch run (before/after recorded):

- **Fix `dd_pipeline.py extract`**: the non-WeChat branch wrote `source.json` without a `deleted`
  key, then the summary print raised `KeyError: 'deleted'` and exited 1 even though extraction
  succeeded. `deleted: False` is now initialised for every source; WeChat parsing still overwrites it
  from the page. Before: `rc=1 KeyError deleted`; after: `rc=0`, `parse_ok=true`, text/title kept.
- **E21 added** (`extract non-WeChat page keeps source fields`, 5 checks): a non-WeChat cached page
  must exit 0 and persist `parse_ok`, `deleted`, text and title. Evals **20/20 → 21/21 PASS**
  (RED first: 20/21 with E21 failing `3/5 checks rc=1`; GREEN after the fix: `5/5 checks rc=0`).
- **Fix `goal_verify.py` version seal**: `GV-05`/`GV-08` compared against a hardcoded `0.2.0`, so any
  later release failed its own DoD verifier. The expected version now comes from the skill
  `VERSION` file (help text generic `v<VERSION>`). Before: `VERSION='0.2.1'` → GV-05 FAIL;
  after: 13/13 PASS.
- **New reference `references/batch-operations.md`**: concurrency boundary (preparation can run in
  parallel, close must be sequential), `_reuse/_specs` vs staging directories, X login/JS-shell
  degradation-B procedure, common `spec_lint` rejections and exact fixes (reuse_mode enum,
  source_refs ≤ 12, `P72-P80` ranges, blocked_ref equality, literal excluded path, source_sha),
  Windows `WinError 5` retry, cost-ledger fields, final gate order.
- **New reference `references/reproducibility.md`**: install from tag/release, dependencies,
  batch/full-queue commands, full acceptance suite, deterministic vs network-dependent steps,
  minimum reproducibility checklist, release package contents.
- README/SKILL description updated for batch operations and reproducible installs; references
  indexed. No rule or threshold change; `article_pack`, `spec_lint`, `gate`, `dd_eval` semantics
  unchanged.

## 0.2.0 - 2026-12-18

Final v5 reuse-intelligence release (P0–P6, G0–G5 passed; evals 20/20):

- P6: `workflow_audit.py` expanded to **11 checks** (+ reuse layer completeness `reuse_eval 8/8`, skill artifact evidence `skill_record + P4_VERIFY`, graph integrity `graph_eval 10/10`, token/cost regression vs budgets & v4 baseline mean); `batch_close.py` wires incremental reuse/graph refresh (reuse_prescreen → reuse_build → reuse_index → graph_build → graph_eval) into the close before handoff/audit; E7 updated to 11 rows; **E19** added (checks 8–11 positive + 4 negatives); evals **20/20 PASS**; real audit **11/11 PASS**.
- P5: `graph_build.py` / `graph_eval.py` (10 checks) + E18; `_graph/` 4018 nodes / 3595 edges / 0 dangling / 100% provenance / 886 coverage / 47 cross-article complements (Muse Ember 1.1 adjudication) + `DERIVES_SKILL` edge; H3 Hy4 flash 19/20 (95%, HIL post-hoc pending).
- P4: `skill_pipeline.py` (prepare/verify/finalize around longform-to-skill v1.4.7) + E17; verified skill `_skills/hermes-agent-full-setup/` (3 gates exit 0; A/B assertion 90% vs 25%; blind win 100%, gain 46.3%, no redundancy warning; grounding/source outside package; NOTICE + vendor lock).
- P3: `reuse_prescreen.py` / `reuse_build.py` / `reuse_index.py` / `reuse_eval.py` (8 checks) + E16; 886 unique cards (14 full + 872 stubs); batch 46 live pilot 5/5 gate PASS.
- P2: dd_spec_v5 sandbox replay 5/5, mean 8,097 B (-62.24% vs 21,443 B gate baseline), parity hard-consistent 5/5; E15.
- Idempotent `dd_eval.py`: repeated runs with an unchanged scorecard reuse the latest snapshot timestamp instead of writing a new timestamped file (transient `baseline.present/updated` flags ignored in the signature), keeping the handoff auto block and 11-item audit fresh across repeated eval runs (E20; REV-024/REV-027).
- Post-hoc follow-ups (REV-019): H1/H2/H3 recorded as third-party interim reviews (`human_in_loop_required=true`); real Human-in-the-loop post-hoc review and `manual_review_status` remain pending; H4 git push executed with explicit user approval after acceptance.
- Docs & licensing sync (REV-026): `README.md` rewritten for v5 (capabilities, 23-script table, 20 evals, 11-item audit, quick start, search keywords); `SKILL.md` frontmatter `description` updated (964 chars, lint-skill errors=0) with reuse/skill/graph/audit triggers + `license: Apache-2.0`; added `LICENSE` (Apache-2.0 full text) and `NOTICE` requiring non-author distribution/adaptation/commercial use to prominently credit `lachowkinman-bot` + repo link and preserve NOTICE; GitHub repo description/topics synced via `gh` for API/CLI searchability.

## 0.2.0-beta.4 - 2026-12-18

- P5 knowledge graph layer complete (G5 passed):
- `scripts/graph_build.py`: builds `_graph/` from manifest (886 unique sources), DD data (`_data/<slug>.json`: Article/Source/Claim/Evidence), full reuse cards (Method/CodeAsset/LicenseRecord/SkillCandidate/entities/relations) and verified skills (`DERIVES_SKILL` edge); deterministic `complements` candidate recall (full-card top pairs + whole-corpus bigram pairs + series/same-product cluster pairs); writes `ontology.md` (15 node types, 18 edge types, provenance, adjudication flow), `nodes.jsonl`, `edges.jsonl`, `graph.jsonld`, `stats.json`, `stats.md`, `complement_candidates.jsonl`; only accepted decisions with rationale + >=2 evidence_refs become `complements` edges.
- `scripts/graph_eval.py`: 10 hard checks (GR-01..GR-10): outputs, schema validity, 0 dangling/unique IDs/no self loops, 100% provenance + anchors, no X, stats recomputable + ontology completeness, 886/886 article coverage, no DD verdict contradictions, JSON-LD counts, complements >=20 + decision consistency.
- `tests/fixtures.py` `build_graph_vault()` + E18 (12 checks incl. missing-decisions and dangling-edge negatives); evals 18/18 PASS.
- P5 artifacts: `_graph/` (4018 nodes, 3595 edges, 0 dangling, 47 cross-article + 4 spec `complements`), `P5_VERIFY.json` 8/8, `P5_H3_REVIEW.json` (Hy4 flash 19/20 = 95% >= 90%; HIL post-hoc pending), `_meta/graph_review/`.

## 0.2.0-beta.3 - 2026-12-18

- P4 skill distillation complete (G4 passed; first verified skill `hermes-agent-full-setup`):
- `scripts/skill_pipeline.py`: fixed-version wrapper around `longform-to-skill` v1.4.7:
  - `prepare`: validates vendor lock/version, runs `pipeline.mjs prepare` into `_skills/_build/<name>/`, records `pipeline_state.json`.
  - `verify`: runs `pipeline.mjs verify` (lint / ground-check / license-scan; optional eval init) with evidence matching, saves `verify.json`.
  - `finalize`: assembles clean package `_skills/<name>/` (SKILL.md, references/*, scripts/*, NOTICE, vendor.lock.json, wrapper.py, skill_record.json) WITHOUT grounding.json / source.txt / evals (kept in `_skills/_evidence/<name>/`); re-runs the 3 gates on the clean package; refuses `verified` if A/B redundancy warning or gates fail; updates reuse_spec_v5 candidate status -> verified with `artifact_path` and reruns reuse_build/reuse_index.
- `tests/fixtures.py` `build_skill_vault()` + `evals/run_evals.py` E17 (19 checks) including negative redundancy block (17/17 PASS).
- P4 artifacts: `_skills/hermes-agent-full-setup/` (verified), `_skills/_evidence/hermes-agent-full-setup/` (grounding/source/manifest/evals/failure fixture), `_meta/verify/P4_VERIFY.json` (9/9), `_meta/verify/P4_H2_REVIEW.json` (H2 third-party interim; HIL post-hoc pending).
- A/B: assertion 90% vs 25% (+65pp); blind win rate 100%; relative gain 46.3% (no redundancy warning); trigger recall 100%, false trigger 0%.

## 0.2.0-beta.2 - 2026-12-18

- P3 reuse asset layer complete (G3 passed; 886 unique articles: 14 full cards + 872 rule stubs):
- `scripts/reuse_prescreen.py`: zero-token prescreen (deterministic local text/manifest signals; calibrated thresholds high 0.85 / medium 0.75 per REV-018) → `_reuse/_prescreen.jsonl` + `_data/_reuse_prescreen.json`.
- `scripts/reuse_build.py`: render `_reuse/<slug>.md` (first line five fields + blocks A-F) and `_data/<slug>.reuse.json` from `_reuse/_specs/<slug>.json` (reuse_spec_v5) or rule stub (`reuse_stub_v1`).
- `scripts/reuse_index.py`: `_REUSE_INDEX.md` + `_data/_reuse_index.json` (recomputable rows/counts).
- `scripts/reuse_eval.py`: 8 hard checks (coverage, schema/assets/license evidence, md blocks, done high/medium backfill, b46 live pilot full, X zero, index recomputable, prescreen coverage).
- `references/reuse-policy.md`; `tests/fixtures.py` `build_reuse_vault()`; `evals/run_evals.py` E16 reuse roundtrip + negative license test (16/16 PASS).
- Verification policy REV-019: Goal-phase H1/H2/H3 spot checks use third-party models (hy4-flash/Muse Ember 1.1/SubQ Savant 1.4 Free/Iceman Contributor Free) as interim evidence with `human_in_loop_required=true`; HIL post-hoc review & manual_review_status pending.
- Batch 46 live pilot 5/5: dd_spec_v5 + reuse_spec_v5, gate PASS, full reuse cards; H1 third-party review 10/10 pass.

## 0.2.0-beta.1 - 2026-12-18

- P2 / G2 sealed: P2 sandbox replay PASS (10/10 machine checks; dd_spec mean 8,097 B, -62.24% vs 21,443 B baseline; sandbox gate 5/5 PASS; dd_eval hard_failed=0) and human confirmation of parity soft diffs recorded (`_meta/verify/P2_VERIFY.json`, `P2_PARITY_DIFF.md`). No code change in this release; version marks G2 passed.
- `_meta/phase_status.json`: P2 completed, G2 passed, active_phase P3; next execution stage M2 (v4 batch 45 prerequisite).

## 0.2.0-alpha.6 - 2026-12-18

- P2 compact DD (dd_spec_v5) implementation and render compatibility:
- `scripts/build_report.py`: `_evidence_record` now renders `basis=v4_evidence_ledger` registry entries as an explicit "v4 归档账本引用（本次回放未重访）" note (no fake HTTP status); other entries unchanged.
- `tests/fixtures.py`: `build_dd_spec_vault()` mini-vault for dd_spec render tests.
- `evals/run_evals.py`: E15 P2 dd_spec_v5 expand + build_report render (11 checks: 7 sections, evidence expansion, metrics recompute, axis mapping, generated channel/account/coverage rows, no false COVERAGE_WARNING, no X). Suite now 15/15 PASS.
- `references/dd-spec-prompt.md`: dd_spec_v5 prompt template (restricted JSON contract, evidence_refs rules, blocked binding, byte/semantic floors, selfcheck).
- Workflow-side P2 artifacts (not skill scripts): `_meta/P2_DESIGN.md`, `_meta/tools/p2_replay.py`, `_meta/verify/P2_VERIFY.json`, `_meta/verify/P2_PARITY_DIFF.md`, golden specs `_meta/verify/p2_specs/` + `_meta/golden/`; G2 awaiting human confirmation of soft diffs.

## 0.2.0-alpha.5 - 2026-12-18

- `goal_verify.py` GV-06 corrected: only deployable scripts (those with a same-name skill script) must be byte-identical; frozen v4 historical files in `_tools` (`make_b*_specs.py` + legacy helpers) are explicitly exempt and counted separately.
- Restored the 38 historical spec generators and 11 legacy helper scripts to `_tools` unchanged (they are v4 evidence, not deployable scripts); E14 unchanged.

## 0.2.0-alpha.4 - 2026-12-18

- M0 preflight (plan v0.2.2, REV-012): Goal state machine + baseline generations + goal verifier.
- `scripts/baseline_v4.py`: snapshot schema `dd_baseline_v4_snapshot_v3` with `generation`, `parent_sha256`, `rebase_reason`, `rebased_at`; `--rebase --reason <text>` archives the previous generation to `_meta/archive/baseline_v4_snapshot_g{N}_{hash}.json` and starts generation N+1; `--check` compares the current generation and prints it. E10 expanded to 17 checks (generation/archive/parent/no-reason-refusal).
- `scripts/goal_verify.py`: Goal DoD verifier — phase_status P0-P6 completed & G0-G5 passed; `_meta/verify/P0..P6` all_pass; config budgets/parity_rubric/sandbox_protocol/reuse_backfill_rule + goal files; reuse/index/graph/skills artifacts; VERSION 0.2.0 + CHANGELOG; `_tools` byte-sync; manual_review_status honestly pending; suites: evals, plan_lint, baseline, dd_eval, workflow_audit 11/11, handoff fresh.
- `evals/run_evals.py`: E14 goal_verify static fixtures (complete pass, incomplete phase, failed verify, forged approval, wrong VERSION); suite now 14/14 PASS.
- `tests/fixtures.py`: `build_goal_vault()` fixture.

## 0.2.0-alpha.3 - 2026-12-18

- Workflow isolation: `workflow_config.json` now carries `workflow_identity` (`wechat-clipping-dd`, root, skill dir, `X` excluded, isolation rule).
- `plan_lint.py`: PL-13 (identity matches this root/skill and the root is not under X) and PL-14 (all v5 artifacts stay inside this workflow's `_DD_Reports`, no X path).
- `evals/run_evals.py` E13: regress workflow-identity drift (a `twitter-longform-dd` identity must fail PL-13).

## 0.2.0-alpha.2 - 2026-12-18

- `handoff_gen.py`: the auto handoff block no longer points at a stale per-batch prep script (`b40_prep.py`); it now defers to `_meta/phase_status.json` and `_HANDOFF.md` §5.
- `evals/run_evals.py` E6: regress the drift trap (auto block must not reference `_prep.py` or a `_work/b` next action).

## 0.2.0-alpha.1 - 2026-12-18

- v5 reuse layer P0: v4 baseline snapshot + three draft schemas + schema validator.
- `scripts/baseline_v4.py`: read-only v4 baseline snapshot (`--write` / `--check`), X-clean boundary guard.
- `scripts/schema_check.py`: zero-dependency JSON Schema subset validator (`$ref`, type, enum, const, pattern, required, additionalProperties, oneOf, ...).
- `schemas/dd_spec.schema.json`, `schemas/reuse_spec.schema.json`, `schemas/graph.schema.json`: v5 draft contracts (compact DD spec, reuse asset card spec, graph node/edge record).
- `tests/schema_samples.py`: valid/invalid sample instances for the three draft schemas.
- `evals/run_evals.py`: E9 (schema accept/reject, 24 checks) + E10 (baseline snapshot write/check/drift/X clean).
- v5 reuse layer P1 (mechanical base):
- `scripts/article_pack.py`: zero-token compact pack — frontmatter, headings, paragraphs with 1-based line ranges/ids (P/H), numbers, dates, quotes, code blocks (fence coverage), tables, links (meaningful), images; deterministic output cached by source sha256 + pack_version; hard 12k-char pack.md budget; `--slice`/`--para` lookup for long articles; explicit X prune.
- `scripts/evidence_registry.py`: wraps probe.json/source.json into stable `EV-<sha1(url)[:12]>` evidence IDs with status/HTTP/Wayback/access records (`_work/<slug>.evidence.json`); `--live` delegates to dd_pipeline probe.
- `scripts/spec_lint.py`: schema + semantic lint for dd_spec / reuse_spec / graph(JSONL) — verdict/evidence/blocked binding/channels/axis rules, evidence registry referential integrity, source_sha vs manifest, reuse rights evidence rules, graph dangling-edge check, X-reference rejection, targeted fix hints.
- `tests/fixtures.py`: `build_pack_vault()` (normal w/ code+table+links, missing frontmatter, 120-paragraph long text, no-link, X-secret).
- `evals/run_evals.py`: E11 (article_pack, 15 checks) + E12 (evidence_registry + spec_lint, 16 checks).
- **Correction release (plan v0.2.0)**: `baseline_v4.py` split into `frozen` v4 data baseline (drift-checked) + `tooling` inventory (informational; `--strict-tooling` to fail); snapshot moved to `_DD_Reports/_meta/baseline_v4_snapshot.json`. E10 now regresses "tooling change must not fail the frozen baseline".
- `scripts/plan_lint.py` + E13: planning consistency gate (plan/config/phase_status version agreement, declared artifact paths, completed-phase verify records, explicit non-overlapping batch plans, frozen baseline recompute, X boundary, VERSION/CHANGELOG sealing, optional git tag and handoff freshness).
- `article_pack.py`: `frontmatter_parse_error` now matches the manifest exactly (no `ParserError: ` prefix); `pack_version` v1 → v1.1 to invalidate stale caches.
- `VERSION` sealed at `0.2.0-alpha.1` (git tag `v0.2.0-alpha.1`); eval suite 13/13 PASS.
- **P2 groundwork (unverified, no sandbox replay yet)**: `build_report.py` can expand a compact `dd_spec_v5` (evidence refs expanded from the registry, script-generated coverage/channel/account rows); `evidence_registry.py --augment-from <v4 _data ledger>` registers missing evidence URLs honestly as `basis=v4_evidence_ledger`. These are committed for preservation, not as a completed P2; see `_REUSE_WORKFLOW_PLAN.md` G2.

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
