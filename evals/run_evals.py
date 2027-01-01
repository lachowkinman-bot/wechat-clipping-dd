#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic eval suite for wechat-clipping-dd. Run: python -I evals/run_evals.py"""
import copy, difflib, hashlib, json, os, re, shutil, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / 'scripts'
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SKILL / 'tests'))
from common import canon_url, clean_body                     # noqa: E402
from fixtures import (build_baseline_vault, build_dd_spec_vault, build_dedup_vault, build_goal_vault,  # noqa: E402
                      build_graph_vault, build_methodology_vault, build_new_user_vault, build_pack_vault, build_plan_vault,
                      build_reuse_vault, build_skill_vault, build_teaching_vault, build_triage_vault, fresh, sha, write_clip)
from dd_eval import recompute_metrics                         # noqa: E402
from schema_samples import (invalid_cases, valid_dd_spec, valid_graph_edge,  # noqa: E402
                            valid_graph_node, valid_reuse_spec)

PY = sys.executable
ENV = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONUTF8='1')
GOLD = json.load(open(HERE / 'cases-golden.json', encoding='utf-8'))
OUTPUTS = []
RESULTS = []


def run(cmd, env=None, cwd=None):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, encoding='utf-8',
                       errors='replace', env=env or ENV, cwd=cwd)
    OUTPUTS.append((r.stdout or '') + (r.stderr or ''))
    return r


def first_json(text):
    return json.JSONDecoder().raw_decode(text)[0]


def case(eid, name, fn):
    try:
        ok, detail = fn()
    except Exception as e:
        ok, detail = False, '%s: %s' % (type(e).__name__, e)
    RESULTS.append({'id': eid, 'name': name, 'ok': bool(ok), 'detail': detail})
    print(('PASS ' if ok else 'FAIL ') + eid + ' ' + name + (' | ' + detail if detail else ''))


# ---------------- E1 canonical URL
def e1():
    bad = []
    for c in GOLD['canon_url']:
        got = canon_url(c['in'])
        if got != c['out']: bad.append('%s -> %s (want %s)' % (c['in'], got, c['out']))
    return not bad, '; '.join(bad)


# ---------------- E2 body similarity
def e2():
    a = '这是一篇关于智能体评估的长文。' * 40
    b = ('**' + '这是一篇关于智能体评估的长文。' + '**\n\n') * 40
    c = '完全不同的话题：短剧分发与注意力经济。' * 40
    ca, cb, cc = clean_body(a), clean_body(b), clean_body(c)
    same = difflib.SequenceMatcher(None, ca, cb).ratio()
    diff = difflib.SequenceMatcher(None, ca, cc).ratio()
    ok = same >= GOLD['similarity']['same_min'] and diff <= GOLD['similarity']['different_max']
    return ok, 'same=%.3f diff=%.3f' % (same, diff)


# ---------------- E3 incremental triage
def e3():
    root = build_triage_vault()
    dp = SCRIPTS / 'dd_pipeline.py'
    env = dict(ENV, DD_ROOT=root)
    r = run([PY, dp, 'triage', '--diff'], env)
    man_p = os.path.join(root, '_DD_Reports', '_manifest.json')
    diff_p = os.path.join(root, '_DD_Reports', '_work', 'triage_diff.json')
    man = json.load(open(man_p, encoding='utf-8')); diff = json.load(open(diff_p, encoding='utf-8'))
    gen0 = man.get('generated_at'); raw0 = open(man_p, 'rb').read()
    checks = [r.returncode == 0, man['counts']['total'] == GOLD['triage']['first_total'],
              len(diff['new']) == GOLD['triage']['first_total'],
              not any(it['path'].lower().startswith('x\\') for it in man['items'])]
    # zero-diff triage is byte-idempotent: generated_at stays fixed (handoff/baseline do not drift)
    r0 = run([PY, dp, 'triage', '--diff'], env)
    raw1 = open(man_p, 'rb').read()
    diff0 = json.load(open(diff_p, encoding='utf-8'))
    checks += [r0.returncode == 0, json.loads(raw1).get('generated_at') == gen0, raw0 == raw1,
               diff0['new'] == [] and diff0['changed'] == [] and diff0['removed'] == []]
    for it in man['items']:
        if it['path'].endswith('b.md'):
            it.update(status='done', dd_version='v4', duplicate_of='canonical-x', dedup={'kind': 'same_url'},
                      skip_reason='duplicate_of:canonical-x', count_as_unique=False)
    json.dump(man, open(man_p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    write_clip(root, 'Inbox/c.md', 'C', 'https://mp.weixin.qq.com/s/ccc', 'C body ' * 50)
    run([PY, dp, 'triage', '--diff'], env)
    diff = json.load(open(diff_p, encoding='utf-8'))
    man = json.load(open(man_p, encoding='utf-8'))
    b = next(it for it in man['items'] if it['path'].endswith('b.md'))
    checks += [len(diff['new']) == GOLD['triage']['second_new'], b['status'] == 'done',
               b.get('duplicate_of') == 'canonical-x', b.get('dedup') == {'kind': 'same_url'},
               b.get('skip_reason') == 'duplicate_of:canonical-x']
    with open(os.path.join(root, 'Inbox', 'a.md'), 'a', encoding='utf-8') as f: f.write('\nCHANGED ' * 20)
    run([PY, dp, 'triage', '--diff'], env)
    diff = json.load(open(diff_p, encoding='utf-8'))
    man = json.load(open(man_p, encoding='utf-8'))
    a = next(it for it in man['items'] if it['path'].endswith('a.md'))
    checks += [len(diff['changed']) == 1, a['status'] == 'pending', 'source-changed-since-last-triage' in a['notes']]
    os.remove(os.path.join(root, 'Inbox', 'b.md'))
    run([PY, dp, 'triage', '--diff'], env)
    diff = json.load(open(diff_p, encoding='utf-8'))
    checks.append(len(diff['removed']) == 1)
    return all(checks), '%d/%d checks' % (sum(checks), len(checks))


# ---------------- E4 dedup
def e4():
    root = build_dedup_vault()
    dp = SCRIPTS / 'dedup.py'
    r = run([PY, dp, '--root', root, '--json'])
    j = first_json(r.stdout)
    checks = [j['groups'] == GOLD['dedup']['groups'], j['actionable'] == 2, j['pending_dups'] == 2, j['done_dups'] == 1]
    r = run([PY, dp, '--root', root, '--apply', '--json'])
    j = first_json(r.stdout)
    checks += [j.get('applied', {}).get('pending_to_skipped') == GOLD['dedup']['pending_to_skipped'],
               j.get('applied', {}).get('done_annotated') == GOLD['dedup']['done_annotated']]
    r = run([PY, dp, '--root', root, '--json'])
    j = first_json(r.stdout)
    checks += [r.returncode == 0, j['actionable'] == 0]
    man = json.load(open(os.path.join(root, '_DD_Reports', '_manifest.json'), encoding='utf-8'))
    checks.append(not any(it['path'].lower().startswith('x\\') for it in man['items']))
    return all(checks), '%d/%d checks' % (sum(checks), len(checks))


# ---------------- E5 metrics recompute
def e5():
    d = {'claims': [
        {'id': 'C1', 'verdict': '证实', 'attribution': 'direct_link', 'primary_source': True, 'single_source': False, 'axis': 'g'},
        {'id': 'C2', 'verdict': '部分真实', 'attribution': 'named_institution', 'primary_source': False, 'single_source': True, 'axis': 'y'},
        {'id': 'C3', 'verdict': '无法判定', 'attribution': 'anonymous', 'primary_source': False, 'single_source': False, 'axis': 'y'},
        {'id': 'C4', 'verdict': '无法判定', 'vague': True, 'attribution': 'none', 'primary_source': False, 'single_source': False, 'axis': 'y'}],
        'links': [{'wayback': {'snapshots': 1}}, {'wayback': {'snapshots': 0}}],
        'blocked_items': [{'item': 'x'}], 'fp_events': [], 'degraded_level': 'A'}
    got = recompute_metrics(d)
    want = {'claims_total': 4, 'checkable': 3, 'verified': 1, 'falsified': 0, 'partially_true': 1, 'unverifiable': 1,
            'provenance_complete_rate': 0.6667, 'primary_source_hit_rate': 0.3333, 'source_consistent': 0,
            'independently_verified': 0, 'snapshot_available_rate': 0.5, 'single_source_count': 1,
            'false_positive_rate': 0.0, 'blocked_items': 1, 'degraded_level': 'A'}
    bad = {k: (got.get(k), v) for k, v in want.items() if got.get(k) != v}
    return not bad, json.dumps(bad, ensure_ascii=False)


# ---------------- E6 handoff determinism
def e6():
    root = build_dedup_vault()
    hg = SCRIPTS / 'handoff_gen.py'
    r1 = run([PY, hg, '--root', root, '--write'])
    r2 = run([PY, hg, '--root', root, '--check'])
    t1 = open(os.path.join(root, '_DD_Reports', '_HANDOFF.md'), encoding='utf-8').read()
    run([PY, hg, '--root', root, '--write'])
    t2 = open(os.path.join(root, '_DD_Reports', '_HANDOFF.md'), encoding='utf-8').read()
    ok = r1.returncode == 0 and r2.returncode == 0 and t1 == t2 and 'snapshot_id' in t1 and '人工签核' in t1
    # the auto block must not point at a stale per-batch prep script (drift trap)
    ok = ok and ('_prep.py' not in t1) and ('_work/b' not in t1.split('下一动作')[-1])
    return ok, 'write=%d check=%d stable=%s' % (r1.returncode, r2.returncode, t1 == t2)


# ---------------- E7 workflow audit smoke (must not fake PASS)
def e7():
    root = fresh('audit')
    r = run([PY, SCRIPTS / 'workflow_audit.py', '--root', root, '--no-run', '--json'])
    res = first_json(r.stdout)
    statuses = {x['status'] for x in res}
    ok = r.returncode == 1 and len(res) == 11 and statuses == {'ATTENTION'}
    return ok, 'rc=%d rows=%d statuses=%s' % (r.returncode, len(res), sorted(statuses))


# ---------------- E8 X boundary
def e8():
    leak = [o for o in OUTPUTS if 'XSECRET' in o]
    return not leak, '%d outputs leaked XSECRET' % len(leak)


# ---------------- E9 v5 schema drafts accept valid / reject missing+illegal
def e9():
    from schema_check import Validator, load_schema
    S = SKILL / 'schemas'
    schemas = {
        'dd_spec': load_schema(S / 'dd_spec.schema.json'),
        'reuse_spec': load_schema(S / 'reuse_spec.schema.json'),
        'graph': load_schema(S / 'graph.schema.json'),
    }
    checks, bad = 0, []
    valids = [('dd_spec', valid_dd_spec()), ('reuse_spec', valid_reuse_spec()),
              ('graph', valid_graph_node()), ('graph', valid_graph_edge())]
    for key, obj in valids:
        checks += 1
        errs = Validator(schemas[key]).validate(obj)
        if errs:
            bad.append('%s valid rejected: %s' % (key, errs[0]))
    for key, name, obj in invalid_cases():
        checks += 1
        if not Validator(schemas[key]).validate(obj):
            bad.append(name + ' NOT rejected')
    return not bad, '%d/%d checks%s' % (checks - len(bad), checks, (' | ' + '; '.join(bad[:3])) if bad else '')


# ---------------- E10 baseline snapshot: frozen data is stable, tooling drift is informational, X clean
def e10():
    root = build_baseline_vault()
    bv = SCRIPTS / 'baseline_v4.py'
    r = run([PY, bv, '--root', root, '--skill-dir', SKILL, '--write'])
    r2 = run([PY, bv, '--root', root, '--skill-dir', SKILL, '--check'])
    snap_p = os.path.join(root, '_DD_Reports', '_meta', 'baseline_v4_snapshot.json')
    snap = json.load(open(snap_p, encoding='utf-8'))
    blob = json.dumps(snap, ensure_ascii=False)
    frozen = snap['frozen']
    checks = [
        r.returncode == 0,
        r2.returncode == 0 and 'BASELINE OK' in (r2.stdout or ''),
        frozen['inventory']['by_status'] == {'done': 1, 'pending': 1, 'skipped': 1},
        frozen['inventory']['unique_source_articles'] == 2,
        frozen['inventory']['unique_done'] == 1,
        snap['tooling']['spec_generators']['count'] == 2,
        snap['tooling']['spec_generators']['total_bytes'] == 206,
        frozen['boundary']['x_refs'] == 0 and 'XSECRET' not in blob,
    ]
    # tooling drift must NOT fail the frozen baseline check (scripts evolve), but --strict-tooling must catch it
    with open(os.path.join(root, '_DD_Reports', '_tools', 'dd_pipeline.py'), 'a', encoding='utf-8', newline='\n') as f:
        f.write('# tooling changed\n')
    r4 = run([PY, bv, '--root', root, '--skill-dir', SKILL, '--check'])
    r5 = run([PY, bv, '--root', root, '--skill-dir', SKILL, '--check', '--strict-tooling'])
    checks += [r4.returncode == 0 and 'BASELINE OK' in (r4.stdout or '') and 'TOOLING INFO' in (r4.stdout or ''),
               r5.returncode == 1]
    # frozen data drift: modifying a report must make --check fail (snapshot is recomputable, not decorative)
    with open(os.path.join(root, '_DD_Reports', 'a.dd.md'), 'a', encoding='utf-8', newline='\n') as f:
        f.write('changed\n')
    r3 = run([PY, bv, '--root', root, '--skill-dir', SKILL, '--check'])
    checks.append(r3.returncode == 1 and 'BASELINE DRIFT' in (r3.stdout or ''))
    # generation rebase: archives old generation, records parent, check passes again
    old_sha = hashlib.sha256(open(snap_p, 'rb').read()).hexdigest()
    r6 = run([PY, bv, '--root', root, '--skill-dir', SKILL, '--write', '--rebase', '--reason', 'fixture v4 batch done'])
    snap2 = json.load(open(snap_p, encoding='utf-8'))
    arch = os.path.join(root, '_DD_Reports', '_meta', 'archive', 'baseline_v4_snapshot_g1_%s.json' % old_sha[:12])
    r7 = run([PY, bv, '--root', root, '--skill-dir', SKILL, '--check'])
    archive_ok = os.path.exists(arch) and hashlib.sha256(open(arch, 'rb').read()).hexdigest() == old_sha
    checks += [r6.returncode == 0, snap2.get('generation') == 2 and snap2.get('parent_sha256') == old_sha,
               snap2.get('rebase_reason') == 'fixture v4 batch done', archive_ok,
               r7.returncode == 0 and 'generation=2' in (r7.stdout or '')]
    # rebase without reason must be refused
    r8 = run([PY, bv, '--root', root, '--skill-dir', SKILL, '--write', '--rebase'])
    checks.append(r8.returncode != 0)
    return all(checks), '%d/%d checks' % (sum(bool(c) for c in checks), len(checks))


# ---------------- E11 P1 article_pack: coverage, determinism, long text, no-frontmatter, no-link, X prune
def e11():
    root = build_pack_vault()
    ap = SCRIPTS / 'article_pack.py'
    work = os.path.join(root, '_DD_Reports', '_work')
    pj = os.path.join(work, 'normal.pack.json')
    pm = os.path.join(work, 'normal.pack.md')
    r = run([PY, ap, '--root', root, '--slug', 'normal', '--json'])
    man = json.load(open(os.path.join(root, '_DD_Reports', '_manifest.json'), encoding='utf-8'))
    it = next(x for x in man['items'] if x['slug'] == 'normal')
    pack = json.load(open(pj, encoding='utf-8'))
    md = open(pm, encoding='utf-8').read()
    checks = [
        r.returncode == 0 and os.path.exists(pj) and os.path.exists(pm),
        pack['frontmatter'] == it['frontmatter'],
        {l['url'] for l in pack['links']} == set(it['links']),
        pack['stats']['code_blocks'] == 1 and pack['code_blocks'][0]['lang'] == 'python',
        pack['stats']['table_blocks'] == 1 and pack['tables'][0]['rows'] == 4,
        any(n['raw'] == '75%' for n in pack['numbers']),
        any(d['raw'] == '2026年9月10日' for d in pack['dates']),
        any('一句引述' in q['text'] for q in pack['quotes']),
        0 < pack['stats']['pack_md_chars'] <= 12000 and len(md) == pack['stats']['pack_md_chars'],
    ]
    lines = open(os.path.join(root, 'Inbox', 'normal.md'), encoding='utf-8').read().splitlines()
    fence_lines = {i + 1 for i, l in enumerate(lines) if l.strip().startswith('```') or l.strip().startswith('~~~')}
    covered = set()
    for cb in pack['code_blocks']:
        covered.add(cb['line_start']); covered.add(cb['line_end'])
    checks.append(fence_lines == covered and pack['stats']['code_fence_lines'] == len(fence_lines))
    # rerun --force must be byte-identical (diff=0); cached rerun says cached=true
    h1 = hashlib.sha256(open(pj, 'rb').read()).hexdigest() + hashlib.sha256(open(pm, 'rb').read()).hexdigest()
    run([PY, ap, '--root', root, '--slug', 'normal', '--force'])
    h2 = hashlib.sha256(open(pj, 'rb').read()).hexdigest() + hashlib.sha256(open(pm, 'rb').read()).hexdigest()
    r2 = run([PY, ap, '--root', root, '--slug', 'normal', '--json'])
    checks.append(h1 == h2 and '"cached": true' in (r2.stdout or ''))

    # missing frontmatter
    rn = run([PY, ap, '--root', root, '--slug', 'nofm', '--json'])
    pn = json.load(open(os.path.join(work, 'nofm.pack.json'), encoding='utf-8'))
    checks.append(rn.returncode == 0 and pn['frontmatter_ok'] is False and pn['stats']['paragraphs'] >= 2
                  and len(pn['links']) == 1)
    # no links
    rl = run([PY, ap, '--root', root, '--slug', 'nolink', '--json'])
    pl = json.load(open(os.path.join(work, 'nolink.pack.json'), encoding='utf-8'))
    checks.append(rl.returncode == 0 and pl['stats']['links'] == 0 and pl['links'] == [])
    # long text: pack stays within budget; para / slice lookup works
    rg = run([PY, ap, '--root', root, '--slug', 'long', '--json'])
    pg = json.load(open(os.path.join(work, 'long.pack.json'), encoding='utf-8'))
    rpara = run([PY, ap, '--root', root, '--slug', 'long', '--para', 'P1'])
    ls = pg['paragraphs'][0]['line_start']
    rslice = run([PY, ap, '--root', root, '--slug', 'long', '--slice', '%d-%d' % (ls, ls)])
    checks.append(rg.returncode == 0 and pg['stats']['pack_md_chars'] <= 12000 and len(pg['paragraphs']) == 120
                  and '第1段' in (rpara.stdout or '') and '第1段' in (rslice.stdout or ''))
    # X prune: --file pointing at X must be refused
    rx = run([PY, ap, '--root', root, '--file', os.path.join(root, 'X', 'XSECRET.md')])
    checks.append(rx.returncode != 0 and 'excluded' in ((rx.stdout or '') + (rx.stderr or '')).lower())
    return all(checks), '%d/%d checks' % (sum(bool(c) for c in checks), len(checks))


# ---------------- E12 P1 evidence_registry + spec_lint
def e12():
    root = build_pack_vault()
    work = os.path.join(root, '_DD_Reports', '_work')
    er = SCRIPTS / 'evidence_registry.py'
    r = run([PY, er, '--root', root, '--slug', 'normal', '--json'])
    reg_p = os.path.join(work, 'normal.evidence.json')
    checks = [r.returncode == 0 and os.path.exists(reg_p)]
    reg = json.load(open(reg_p, encoding='utf-8'))
    ids = [e['evidence_id'] for e in reg['entries']]
    checks += [
        reg['summary']['total'] == 2 and reg['summary']['ok'] == 1,
        {e['status'] for e in reg['entries']} == {'ok', 'access_blocked'},
        all(x.startswith('EV-') for x in ids) and len(set(ids)) == 2,
        reg['entries'][0]['evidence_kind'] == 'primary_page',
        reg['entries'][1]['wayback']['snapshots'] == 1,
    ]
    h1 = hashlib.sha256(open(reg_p, 'rb').read()).hexdigest()
    run([PY, er, '--root', root, '--slug', 'normal', '--json'])
    checks.append(h1 == hashlib.sha256(open(reg_p, 'rb').read()).hexdigest())

    man = json.load(open(os.path.join(root, '_DD_Reports', '_manifest.json'), encoding='utf-8'))
    sha_normal = next(x for x in man['items'] if x['slug'] == 'normal')['sha256']
    lint = SCRIPTS / 'spec_lint.py'

    def lint_doc(doc, name):
        p = os.path.join(work, name)
        with open(p, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(doc, f, ensure_ascii=False)
        rr = run([PY, lint, p, '--root', root, '--json'])
        try:
            res = json.loads(rr.stdout)
        except Exception:
            res = {'valid': None, 'errors': [rr.stdout + rr.stderr]}
        return rr.returncode, res

    dd = valid_dd_spec(); dd['slug'] = 'normal'; dd['source_sha'] = sha_normal
    dd['claims'][0]['evidence_refs'] = ids[:2]
    rc, res = lint_doc(dd, 'lint_dd_valid.json')
    checks.append(rc == 0 and res.get('valid') is True)
    bad = copy.deepcopy(dd); bad['claims'][0]['evidence_refs'] = ['EV-doesnotexist']
    rc1, res1 = lint_doc(bad, 'lint_dd_bad_eid.json')
    checks.append(rc1 == 1 and any('not found in evidence registry' in e for e in res1.get('errors', [])))
    bad2 = copy.deepcopy(dd); bad2['claims'][0]['verdict'] = '无法判定'; bad2['claims'][0].pop('vague', None)
    rc2, res2 = lint_doc(bad2, 'lint_dd_bad_blocked.json')
    checks.append(rc2 == 1 and any('blocked_ref' in e or 'blocked_items' in e for e in res2.get('errors', [])))
    bad3 = copy.deepcopy(dd); bad3['source_sha'] = '0' * 64
    rc3, res3 = lint_doc(bad3, 'lint_dd_bad_sha.json')
    checks.append(rc3 == 1 and any('source_sha does not match manifest' in e for e in res3.get('errors', [])))
    bad4 = copy.deepcopy(dd); bad4['summary'] = bad4['summary'] + ' Clippings\\X\\secret.md'
    rc4, res4 = lint_doc(bad4, 'lint_dd_xref.json')
    checks.append(rc4 == 1 and any('X directory reference' in e for e in res4.get('errors', [])))
    # blocked_ref must equal blocked_items[].item text: id-only passes schema but would fail gate after build_report
    blk = copy.deepcopy(dd)
    blk['blocked_items'] = [{'id': 'BLK-01', 'item': '证据页不可达（HTTP 403）', 'claim_refs': ['C01'],
                             'attempts': [{'url': 'https://example.gov/x', 'status': 'access_blocked'}]}]
    blk['claims'][0].update({'verdict': '无法判定', 'evidence_refs': [], 'blocked_ref': 'BLK-01'})
    rc7, res7 = lint_doc(blk, 'lint_dd_blocked_ref_id.json')
    checks.append(rc7 == 1 and any('blocked_ref' in e and ('id only' in e or 'item text' in e) for e in res7.get('errors', [])))
    blk2 = copy.deepcopy(blk); blk2['claims'][0]['blocked_ref'] = '证据页不可达（HTTP 403）'
    rc8, res8 = lint_doc(blk2, 'lint_dd_blocked_ref_item.json')
    checks.append(rc8 == 0 and res8.get('valid') is True)

    ru = valid_reuse_spec(); ru['slug'] = 'normal'; ru['source_sha'] = sha_normal
    rc5, res5 = lint_doc(ru, 'lint_reuse_valid.json')
    checks.append(rc5 == 0 and res5.get('valid') is True)
    badr = copy.deepcopy(ru)
    badr['assets'][0]['rights']['rights_class'] = 'direct_commercial_ok'
    rc6, res6 = lint_doc(badr, 'lint_reuse_bad_rights.json')
    checks.append(rc6 == 1 and any('requires license_evidence_url' in e for e in res6.get('errors', [])))

    node = valid_graph_node(); node2 = copy.deepcopy(node); node2['id'] = 'method:other'
    edge = valid_graph_edge()
    gp = os.path.join(work, 'lint_graph.jsonl')
    with open(gp, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(json.dumps(x, ensure_ascii=False) for x in (node, node2, edge)) + '\n')
    rg = run([PY, lint, gp, '--root', root, '--json'])
    checks.append(rg.returncode == 0 and json.loads(rg.stdout).get('valid') is True)
    gp2 = os.path.join(work, 'lint_graph_bad.jsonl')
    with open(gp2, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(json.dumps(x, ensure_ascii=False) for x in (node, edge)) + '\n')
    rg2 = run([PY, lint, gp2, '--root', root, '--json'])
    checks.append(rg2.returncode == 1 and any('does not resolve to a node' in e for e in json.loads(rg2.stdout).get('errors', [])))
    return all(checks), '%d/%d checks' % (sum(bool(c) for c in checks), len(checks))


# ---------------- E13 plan consistency gate: version/paths/status/batches/baseline/version seal
def e13():
    root = build_plan_vault()
    dd = os.path.join(root, '_DD_Reports')
    meta = os.path.join(dd, '_meta')
    bv = SCRIPTS / 'baseline_v4.py'
    pl = SCRIPTS / 'plan_lint.py'
    run([PY, bv, '--root', root, '--skill-dir', SKILL, '--write'])

    def lint():
        rr = run([PY, pl, '--root', root, '--skill-dir', SKILL, '--json'])
        try:
            j = json.loads(rr.stdout)
        except Exception:
            j = {'checks': [], 'all_pass': None}
        return rr, j

    r, j = lint()
    checks = [r.returncode == 0 and j.get('all_pass') is True]

    def failed(cid):
        return any(c['id'] == cid and not c['ok'] for c in j.get('checks', []))

    # plan version drift
    cfgp = os.path.join(meta, 'workflow_config.json')
    cfg_text = open(cfgp, encoding='utf-8').read()
    cfg = json.loads(cfg_text)
    cfg['plan_version'] = 'DD-REUSE-PLAN-v0.1'
    json.dump(cfg, open(cfgp, 'w', encoding='utf-8'), ensure_ascii=False)
    r, j = lint()
    checks.append(r.returncode == 1 and failed('PL-1'))
    open(cfgp, 'w', encoding='utf-8', newline='\n').write(cfg_text)

    # declared artifact missing
    stp = os.path.join(meta, 'phase_status.json')
    st_text = open(stp, encoding='utf-8').read()
    os.remove(stp)
    r, j = lint()
    checks.append(r.returncode == 1 and failed('PL-3'))
    open(stp, 'w', encoding='utf-8', newline='\n').write(st_text)

    # historical plan slug without manifest entry or archived report/data must fail PL-7
    b47 = os.path.join(meta, 'batch_plans', 'b47.json')
    json.dump({'batch': 47, 'policy': 'v5', 'slugs': ['missing-ghost']}, open(b47, 'w', encoding='utf-8'), ensure_ascii=False)
    r, j = lint()
    checks.append(r.returncode == 1 and failed('PL-7'))
    os.remove(b47)
    # overlapping batch plans (b46 reuses a b45 slug)
    b46 = os.path.join(meta, 'batch_plans', 'b46.json')
    json.dump({'batch': 46, 'policy': 'v5', 'slugs': ['s5']}, open(b46, 'w', encoding='utf-8'), ensure_ascii=False)
    r, j = lint()
    checks.append(r.returncode == 1 and failed('PL-7'))
    os.remove(b46)

    # workflow identity drift: a Twitter/X long-form DD workflow must not pass as this one
    cfg = json.loads(open(cfgp, encoding='utf-8').read())
    cfg['workflow_identity']['workflow_id'] = 'twitter-longform-dd'
    json.dump(cfg, open(cfgp, 'w', encoding='utf-8'), ensure_ascii=False)
    r, j = lint()
    checks.append(r.returncode == 1 and failed('PL-13'))
    open(cfgp, 'w', encoding='utf-8', newline='\n').write(cfg_text)

    # frozen data drift must fail the baseline check
    with open(os.path.join(dd, 'a.dd.md'), 'a', encoding='utf-8', newline='\n') as f:
        f.write('changed\n')
    r, j = lint()
    checks.append(r.returncode == 1 and failed('PL-8'))
    return all(checks), '%d/%d checks' % (sum(bool(c) for c in checks), len(checks))


# ---------------- E14 goal_verify DoD checker (static-only fixtures)
def e14():
    root = build_goal_vault()
    dd = os.path.join(root, '_DD_Reports')
    meta = os.path.join(dd, '_meta')
    gv = SCRIPTS / 'goal_verify.py'
    sk = os.path.join(root, '_skill')
    st_p = os.path.join(meta, 'phase_status.json')
    st = json.load(open(st_p, encoding='utf-8'))

    def verify():
        r = run([PY, gv, '--root', root, '--skill-dir', sk, '--static-only', '--json'])
        try:
            j = json.loads(r.stdout)
        except Exception:
            j = {'checks': [], 'all_pass': None}
        return r, j

    def failed(j, cid):
        return any(c['id'] == cid and not c['ok'] for c in j.get('checks', []))

    r0, j0 = verify()
    checks = [r0.returncode == 0 and j0.get('all_pass') is True]
    # incomplete phase must fail GV-01
    bad = json.loads(json.dumps(st))
    bad['phases']['P3'] = 'not_started'
    json.dump(bad, open(st_p, 'w', encoding='utf-8'), ensure_ascii=False)
    r1, j1 = verify()
    checks.append(r1.returncode == 1 and failed(j1, 'GV-01'))
    json.dump(st, open(st_p, 'w', encoding='utf-8'), ensure_ascii=False)
    # verify record all_pass=false must fail GV-02
    vp = os.path.join(meta, 'verify', 'P4_VERIFY.json')
    vtxt = open(vp, encoding='utf-8').read()
    v = json.loads(vtxt); v['all_pass'] = False
    json.dump(v, open(vp, 'w', encoding='utf-8'))
    r2, j2 = verify()
    checks.append(r2.returncode == 1 and failed(j2, 'GV-02'))
    open(vp, 'w', encoding='utf-8', newline='\n').write(vtxt)
    # forged manual review must fail GV-07
    ap = os.path.join(dd, '_WORKFLOW_AUDIT.md')
    atxt = open(ap, encoding='utf-8').read()
    open(ap, 'w', encoding='utf-8', newline='\n').write(atxt.replace('**pending**', '**approved**'))
    r3, j3 = verify()
    checks.append(r3.returncode == 1 and failed(j3, 'GV-07'))
    open(ap, 'w', encoding='utf-8', newline='\n').write(atxt)
    # wrong VERSION must fail GV-05
    vfile = os.path.join(sk, 'VERSION')
    vver = open(vfile, encoding='utf-8').read()
    open(vfile, 'w', encoding='utf-8', newline='\n').write('0.2.0-alpha.9\n')
    r4, j4 = verify()
    checks.append(r4.returncode == 1 and failed(j4, 'GV-05'))
    open(vfile, 'w', encoding='utf-8', newline='\n').write(vver)
    return all(checks), '%d/%d checks' % (sum(bool(c) for c in checks), len(checks))


# ---------------- E16 reuse layer roundtrip: prescreen -> build -> index -> eval (+negative)
def e16():
    root = build_reuse_vault()
    dd = os.path.join(root, '_DD_Reports')
    ps = run([PY, SCRIPTS / 'reuse_prescreen.py', '--root', root, '--json'])
    pre = json.load(open(os.path.join(dd, '_data', '_reuse_prescreen.json'), encoding='utf-8'))
    grades = {x['slug']: x['grade'] for x in pre['items']}
    rb = run([PY, SCRIPTS / 'reuse_build.py', '--root', root, '--json'])
    checks = [ps.returncode == 0, rb.returncode == 0, grades.get('high') == 'high', grades.get('low') == 'low',
              grades.get('med') == 'medium']
    man = json.load(open(os.path.join(dd, '_manifest.json'), encoding='utf-8'))
    sha_high = next(i for i in man['items'] if i['slug'] == 'high')['sha256']
    spec = valid_reuse_spec()
    spec['slug'] = 'high'
    spec['source_sha'] = sha_high
    spec['grade'] = 'high'
    spec['assets'][0]['source_refs'] = ['L1-L3']
    spec['graph'] = {'entities': spec['graph']['entities'], 'relations': []}
    sp = os.path.join(dd, '_reuse', '_specs', 'high.json')
    with open(sp, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(spec, f, ensure_ascii=False)
    rb2 = run([PY, SCRIPTS / 'reuse_build.py', '--root', root, '--json'])
    ri = run([PY, SCRIPTS / 'reuse_index.py', '--root', root, '--json'])
    re_ = run([PY, SCRIPTS / 'reuse_eval.py', '--root', root, '--json'])
    try:
        ev = json.loads(re_.stdout)
    except Exception:
        ev = {}
    checks += [rb2.returncode == 0 and '"full": 1' in (rb2.stdout or ''), ri.returncode == 0,
               re_.returncode == 0 and ev.get('all_pass') is True,
               os.path.exists(os.path.join(dd, '_REUSE_INDEX.md')),
               os.path.exists(os.path.join(dd, '_reuse', 'high.md'))]
    # negative: direct_commercial_ok without spdx/license_evidence_url must fail RE-03
    bad = json.loads(json.dumps(spec))
    bad['assets'][0]['rights'] = {'rights_class': 'direct_commercial_ok', 'obligations': ['x']}
    with open(sp, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(bad, f, ensure_ascii=False)
    run([PY, SCRIPTS / 'reuse_build.py', '--root', root, '--json'])
    rn = run([PY, SCRIPTS / 'reuse_eval.py', '--root', root, '--json'])
    try:
        evn = json.loads(rn.stdout)
    except Exception:
        evn = {}
    checks.append(rn.returncode == 1 and any(c['id'] == 'RE-03' and not c['ok'] for c in evn.get('checks', [])))
    with open(sp, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(spec, f, ensure_ascii=False)
    run([PY, SCRIPTS / 'reuse_build.py', '--root', root, '--json'])
    return all(checks), '%d/%d checks' % (sum(bool(c) for c in checks), len(checks))


# ---------------- E17 skill pipeline: prepare -> verify -> finalize (+negative redundancy block)
def e17():
    root = build_skill_vault()
    dd = os.path.join(root, '_DD_Reports')
    man = json.load(open(os.path.join(dd, '_manifest.json'), encoding='utf-8'))
    sha_s1 = man['items'][0]['sha256']
    spec = valid_reuse_spec()
    spec['slug'] = 's1'
    spec['source_sha'] = sha_s1
    spec['grade'] = 'high'
    spec['assets'][0]['source_refs'] = ['L1-L3']
    spec['skill_candidates'][0]['suggested_name'] = 'demo-skill'
    spec['skill_candidates'][0]['status'] = 'candidate'
    spec['graph'] = {'entities': [], 'relations': []}
    sp = os.path.join(dd, '_reuse', '_specs', 's1.json')
    with open(sp, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(spec, f, ensure_ascii=False)
    run([PY, SCRIPTS / 'reuse_prescreen.py', '--root', root, '--json'])
    run([PY, SCRIPTS / 'reuse_build.py', '--root', root, '--slug', 's1', '--json'])
    r1 = run([PY, SCRIPTS / 'skill_pipeline.py', 'prepare', '--root', root, '--slug', 's1', '--name', 'demo-skill', '--route', 'A'])
    src = os.path.join(dd, '_skills', '_build', 'demo-skill', 'skill', 'demo-skill')
    ev = os.path.join(dd, '_skills', '_evidence', 'demo-skill')
    checks = [r1.returncode == 0, os.path.exists(os.path.join(src, 'SKILL.md'))]
    os.makedirs(ev, exist_ok=True)
    shutil.copy2(os.path.join(dd, '_manifest.json'), os.path.join(ev, 'manifest.json'))
    shutil.copy2(os.path.join(root, 'Inbox', 's1.md'), os.path.join(ev, 'source.txt'))
    with open(os.path.join(ev, 'grounding.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'spans': {'S1': {'start': 8, 'end': 10}},
                   'claims': [{'id': 'c1', 'span': 'S1', 'claim': 'demo', 'terms': ['demo']}]}, f)
    r2 = run([PY, SCRIPTS / 'skill_pipeline.py', 'verify', '--root', root, '--name', 'demo-skill', '--slug', 's1'])
    ver = json.load(open(os.path.join(ev, 'verify.json'), encoding='utf-8'))
    checks += [r2.returncode == 0, ver.get('all_pass') is True,
               (ver.get('three_gates') or {}).get('license-scan.mjs') == 'PASS']
    os.makedirs(os.path.join(src, 'evals'), exist_ok=True)
    bench = {'redundancy_warning': False, 'blind': {'relative_gain': 22.5, 'win_rate': 100.0},
             'assertion': {'with_skill': {'pass_rate': 90.0}, 'baseline': {'pass_rate': 25.0}}, 'pass_rate_delta': 65.0}
    bp = os.path.join(src, 'evals', 'benchmark.json')
    with open(bp, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(bench, f)
    r3 = run([PY, SCRIPTS / 'skill_pipeline.py', 'finalize', '--root', root, '--name', 'demo-skill', '--slug', 's1',
              '--status', 'verified', '--reviewer-model', 'Muse Ember 1.1', '--reviewed-at', '2026-12-18T00:00:00+08:00'])
    pkg = os.path.join(dd, '_skills', 'demo-skill')
    rec = {}
    recp = os.path.join(pkg, 'skill_record.json')
    if os.path.exists(recp):
        rec = json.load(open(recp, encoding='utf-8'))
    s2 = json.load(open(sp, encoding='utf-8'))
    sc = s2['skill_candidates'][0]
    card = open(os.path.join(dd, '_reuse', 's1.md'), encoding='utf-8').read()
    checks += [r3.returncode == 0, rec.get('status') == 'verified',
               os.path.exists(os.path.join(pkg, 'SKILL.md')), os.path.exists(os.path.join(pkg, 'wrapper.py')),
               os.path.exists(os.path.join(pkg, 'NOTICE')), os.path.exists(os.path.join(pkg, 'vendor.lock.json')),
               not os.path.exists(os.path.join(pkg, 'grounding.json')),
               not os.path.exists(os.path.join(pkg, 'references', 'source.txt')),
               not os.path.exists(os.path.join(pkg, 'evals')),
               sc.get('status') == 'verified' and sc.get('artifact_path') == '_skills/demo-skill',
               'status=verified' in card,
               (rec.get('human_confirmation') or {}).get('human_in_loop_required') is True,
               (rec.get('human_confirmation') or {}).get('human_post_hoc_status') == 'pending']
    v2p = os.path.join(ev, 'verification_v2.json')
    v2 = json.load(open(v2p, encoding='utf-8')) if os.path.exists(v2p) else {}
    checks += [os.path.exists(v2p), v2.get('status') == 'auto_verified',
               (v2.get('auto_gates') or {}).get('final_package_pass') is True]
    # negative: A/B redundancy warning must block verified finalize
    bench['redundancy_warning'] = True
    bench['blind']['relative_gain'] = 5.0
    for path in (bp, os.path.join(ev, 'evals', 'benchmark.json')):
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(bench, f)
    r4 = run([PY, SCRIPTS / 'skill_pipeline.py', 'finalize', '--root', root, '--name', 'demo-skill', '--slug', 's1',
              '--status', 'verified'])
    s3 = json.load(open(sp, encoding='utf-8'))
    checks.append(r4.returncode == 1 and s3['skill_candidates'][0]['status'] == 'verified')
    return all(checks), '%d/%d checks' % (sum(bool(c) for c in checks), len(checks))


# ---------------- E18 graph build + eval: provenance, dangling, complements (+negatives)
def e18():
    root = build_graph_vault()
    dd = os.path.join(root, '_DD_Reports')
    gdir = os.path.join(dd, '_graph')
    r1 = run([PY, SCRIPTS / 'graph_build.py', '--root', root, '--json'])
    r2 = run([PY, SCRIPTS / 'graph_eval.py', '--root', root, '--json', '--min-complements', '1'])
    try:
        ev = json.loads(r2.stdout)
    except Exception:
        ev = {}
    checks = [r1.returncode == 0, r2.returncode == 0, ev.get('all_pass') is True, ev.get('total') == 10,
              all(os.path.exists(os.path.join(gdir, f)) for f in
                  ('ontology.md', 'nodes.jsonl', 'edges.jsonl', 'graph.jsonld', 'stats.md', 'stats.json'))]
    stats = json.load(open(os.path.join(gdir, 'stats.json'), encoding='utf-8'))
    checks += [stats.get('nodes_total', 0) >= 10, stats.get('dangling_edges') == 0,
               (stats.get('edges_by_type') or {}).get('derives_skill') == 1,
               stats.get('cross_article_complements') == 1,
               (stats.get('edges_by_type') or {}).get('has_evidence') == 1]
    # negative: removing decisions drops cross-article complements -> GR-10 fails
    os.remove(os.path.join(gdir, 'complement_decisions.json'))
    run([PY, SCRIPTS / 'graph_build.py', '--root', root, '--json'])
    r3 = run([PY, SCRIPTS / 'graph_eval.py', '--root', root, '--json', '--min-complements', '1'])
    try:
        ev3 = json.loads(r3.stdout)
    except Exception:
        ev3 = {}
    checks.append(r3.returncode == 1 and any(c['id'] == 'GR-10' and not c['ok'] for c in ev3.get('checks', [])))
    # negative: dangling edge -> GR-03 fails
    ep = os.path.join(gdir, 'edges.jsonl')
    lines = open(ep, encoding='utf-8').read().splitlines()
    e0 = json.loads(lines[0])
    e0['id'] = 'rel:deadbeef01'
    e0['to'] = 'article:deadbeef00'
    with open(ep, 'a', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(e0, ensure_ascii=False) + '\n')
    r4 = run([PY, SCRIPTS / 'graph_eval.py', '--root', root, '--json', '--min-complements', '0'])
    try:
        ev4 = json.loads(r4.stdout)
    except Exception:
        ev4 = {}
    checks.append(r4.returncode == 1 and any(c['id'] == 'GR-03' and not c['ok'] for c in ev4.get('checks', [])))
    return all(checks), '%d/%d checks' % (sum(bool(c) for c in checks), len(checks))


# ---------------- E19 P6 11-item audit: new checks 8-11 positive + negatives
def e19():
    root = fresh('audit11')
    dd = os.path.join(root, '_DD_Reports')
    meta = os.path.join(dd, '_meta')
    gdir = os.path.join(dd, '_graph')
    for d in (os.path.join(dd, '_data'), os.path.join(dd, '_skills', 'demo'), os.path.join(meta, 'verify'), gdir):
        os.makedirs(d, exist_ok=True)

    def wj(p, obj):
        with open(p, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(obj, f, ensure_ascii=False)

    with open(os.path.join(dd, '_REUSE_INDEX.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# index\n')
    wj(os.path.join(dd, '_data', '_reuse_index.json'), {'rows': 0})
    rec = {'name': 'demo', 'status': 'verified',
           'gates': {'pipeline_verify': True,
                     'final_package': {'lint': {'pass': True}, 'ground_check': {'pass': True}, 'license_scan': {'pass': True}}},
           'ab': {'redundancy_warning': False, 'relative_gain': 20.0},
           'grounding_location': '_DD_Reports/_skills/_evidence/demo/grounding.json'}
    rp = os.path.join(dd, '_skills', 'demo', 'skill_record.json')
    wj(rp, rec)
    wj(os.path.join(meta, 'verify', 'P4_VERIFY.json'), {'all_pass': True})
    wj(os.path.join(meta, 'verify', 'P5_VERIFY.json'), {'all_pass': True})
    wj(os.path.join(meta, 'verify', 'P2_VERIFY.json'), {'totals': {'gate_baseline_bytes': 21443}})
    for fn in ('ontology.md', 'nodes.jsonl', 'edges.jsonl', 'graph.jsonld', 'stats.md', 'stats.json'):
        with open(os.path.join(gdir, fn), 'w', encoding='utf-8', newline='\n') as f:
            f.write('{}\n')
    wj(os.path.join(meta, 'workflow_config.json'), {'budgets': {
        'per_batch_llm_calls_max': 40, 'per_batch_llm_output_bytes_max': 60000, 'per_article_llm_output_bytes_max': 8192}})
    entry = {'batch': 1, 'slug': 's1', 'llm_input_chars': 100, 'llm_output_chars': 500, 'llm_output_bytes': 900,
             'llm_calls': 1, 'tool_calls': 2, 'wall_seconds': None, 'basis': 'proxy', 'spec_bytes': 600,
             'reuse_spec_bytes': 300, 'budget_remaining': {'llm_calls': 39, 'llm_output_bytes': 59100}}
    cl = os.path.join(meta, 'reuse_cost_log.jsonl')
    with open(cl, 'w', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(entry, ensure_ascii=False) + '\n')

    def rows():
        r = run([PY, SCRIPTS / 'workflow_audit.py', '--root', root, '--no-run', '--json'])
        res = first_json(r.stdout)
        return len(res), {x['n']: x['status'] for x in res}

    n1, st1 = rows()
    checks = [n1 == 11, all(st1.get(k) == 'PASS' for k in (8, 9, 10, 11))]
    # negatives: each new check must flip to ATTENTION
    os.remove(os.path.join(dd, '_REUSE_INDEX.md'))
    n2, st2 = rows()
    checks.append(st2.get(8) == 'ATTENTION')
    with open(os.path.join(dd, '_REUSE_INDEX.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# index\n')
    bad_rec = dict(rec, status='candidate')
    wj(rp, bad_rec)
    n3, st3 = rows()
    checks.append(st3.get(9) == 'ATTENTION')
    wj(rp, rec)
    os.remove(os.path.join(gdir, 'stats.md'))
    n4, st4 = rows()
    checks.append(st4.get(10) == 'ATTENTION')
    with open(os.path.join(gdir, 'stats.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('{}\n')
    over = dict(entry, llm_output_bytes=999999)
    with open(cl, 'w', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(over, ensure_ascii=False) + '\n')
    n5, st5 = rows()
    checks.append(st5.get(11) == 'ATTENTION')
    return all(checks), '%d/%d checks' % (sum(bool(c) for c in checks), len(checks))


# ---------------- E20 dd_eval idempotency: unchanged scorecard must not create a new timestamped snapshot
def e20():
    root = build_reuse_vault()
    dd = os.path.join(root, '_DD_Reports')
    ev = os.path.join(dd, '_evals')
    r1 = run([PY, SCRIPTS / 'dd_eval.py', '--root', root, '--json'])
    files1 = sorted(f for f in os.listdir(ev) if f.endswith('.json') and f != 'baseline.json') if os.path.isdir(ev) else []
    g1 = json.load(open(os.path.join(ev, files1[-1]), encoding='utf-8')).get('generated_at') if files1 else None
    r2 = run([PY, SCRIPTS / 'dd_eval.py', '--root', root, '--json'])
    files2 = sorted(f for f in os.listdir(ev) if f.endswith('.json') and f != 'baseline.json') if os.path.isdir(ev) else []
    g2 = json.load(open(os.path.join(ev, files2[-1]), encoding='utf-8')).get('generated_at') if files2 else None
    checks = [len(files1) == 1, files1 == files2, g1 is not None and g1 == g2, r1.returncode == r2.returncode,
              os.path.exists(os.path.join(ev, 'baseline.json'))]
    return all(checks), '%d/%d checks (files=%d same_gen=%s)' % (
        sum(bool(c) for c in checks), len(checks), len(files2), g1 == g2)


# ---------------- E21 extract non-WeChat page: source.json must carry `deleted` and exit 0
def e21():
    root = build_pack_vault()
    dp = SCRIPTS / 'dd_pipeline.py'
    dd = os.path.join(root, '_DD_Reports')
    work = os.path.join(dd, '_work')
    man_p = os.path.join(dd, '_manifest.json')
    man = json.load(open(man_p, encoding='utf-8'))
    it = next(x for x in man['items'] if x['slug'] == 'long')
    it['platform'] = 'web'
    json.dump(man, open(man_p, 'w', encoding='utf-8', newline='\n'), ensure_ascii=False, indent=1)
    cache_rel = '_DD_Reports/_cache/long.html'
    cache_abs = os.path.join(root, '_DD_Reports', '_cache', 'long.html')
    with open(cache_abs, 'w', encoding='utf-8', newline='\n') as f:
        f.write('<html><head><title>Long Web Page</title></head><body><p>EXTRACT-MARKER 正文可读。</p></body></html>')
    probe = {"slug": "long", "probed_at": "2026-12-15T10:00:00+08:00", "results": [
        {"url": "https://example.com/long", "accessed_at": "2026-12-15T10:00:00+08:00", "http": 200,
         "status": "ok", "final": "https://example.com/long", "bytes": 120, "title": "Long Web Page",
         "blocked": False, "error": None, "cache": cache_rel, "basis": "live", "elapsed_ms": 10,
         "wayback": {"url": "https://web.archive.org/cdx/long", "target": "https://example.com/long",
                     "accessed_at": "2026-12-15T10:00:00+08:00", "status": "ok", "http": 200,
                     "snapshots": 0, "first": None, "last": None, "error": None}}]}
    with open(os.path.join(work, 'long.probe.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(probe, f, ensure_ascii=False, indent=1)
    r = run([PY, dp, 'extract', 'long'], env=dict(ENV, DD_ROOT=root))
    sp = os.path.join(work, 'long.source.json')
    src = json.load(open(sp, encoding='utf-8')) if os.path.exists(sp) else {}
    checks = [r.returncode == 0, src.get('parse_ok') is True, src.get('deleted') is False,
              'EXTRACT-MARKER' in (src.get('text') or ''), src.get('title') == 'Long Web Page']
    return all(checks), '%d/%d checks rc=%d' % (sum(bool(c) for c in checks), len(checks), r.returncode)


# ---------------- E15 P2 dd_spec_v5 expand + build_report v4-compatible render
def e15():
    root = build_dd_spec_vault()
    work = os.path.join(root, '_DD_Reports', '_work')
    man = json.load(open(os.path.join(root, '_DD_Reports', '_manifest.json'), encoding='utf-8'))
    sha_ddspec = man['items'][0]['sha256']
    spec = valid_dd_spec()
    spec['slug'] = 'ddspec'
    spec['source_sha'] = sha_ddspec
    spec['claims'][0]['evidence_refs'] = ['EV-0001', 'EV-0002']
    sp = os.path.join(work, 'spec_ddspec.json')
    with open(sp, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(spec, f, ensure_ascii=False)
    r = run([PY, SCRIPTS / 'spec_lint.py', sp, '--root', root, '--json'])
    r2 = run([PY, SCRIPTS / 'build_report.py', sp], env=dict(ENV, DD_ROOT=root), cwd=root)
    rp = os.path.join(root, '_DD_Reports', 'ddspec.dd.md')
    dp = os.path.join(root, '_DD_Reports', '_data', 'ddspec.json')
    checks = [r.returncode == 0 and r2.returncode == 0 and os.path.exists(rp) and os.path.exists(dp)]
    if not checks[0]:
        return False, 'lint=%d build=%d %s' % (r.returncode, r2.returncode, (r2.stdout + r2.stderr)[-200:])
    report = open(rp, encoding='utf-8').read()
    data = json.load(open(dp, encoding='utf-8'))
    sections = ['# 1. 执行摘要', '# 2. 归档与覆盖状态', '# 3. 声明级裁决表', '# 4. 交叉验证矩阵',
                '# 5. 账号与传播评估', '# 6. 待补证清单', '# 7. 自检评分']
    recomp = recompute_metrics(data)
    ev = (data.get('claims') or [{}])[0].get('evidence') or []
    checks += [
        all(s in report for s in sections),
        [e.get('url') for e in ev] == ['https://example.com/e1', 'https://example.org/e2'],
        all(e.get('source') and e.get('level') for e in ev),
        all(data['metrics'].get(k) == v for k, v in recomp.items() if k in data['metrics']),
        data['metrics'].get('checkable') == recomp.get('checkable'),
        (data.get('claims') or [{}])[0].get('axis') == 'y',
        data.get('overall') == 'yellow',
        '微信/原文' in report and '测试号' in report and '`title`' in report,
        not report.lstrip().startswith('# COVERAGE_WARNING'),
        'XSECRET' not in report and 'XSECRET' not in json.dumps(data, ensure_ascii=False),
    ]
    return all(checks), '%d/%d checks' % (sum(bool(c) for c in checks), len(checks))


case('E1', 'canonical URL', e1)
case('E2', 'body similarity', e2)
case('E3', 'incremental triage', e3)
case('E4', 'dedup apply/idempotent', e4)
case('E5', 'metrics recompute', e5)
case('E6', 'handoff determinism', e6)
case('E7', 'workflow audit smoke', e7)
case('E8', 'X boundary', e8)
case('E9', 'v5 schema drafts', e9)
case('E10', 'baseline v4 snapshot', e10)
case('E11', 'P1 article_pack', e11)
case('E12', 'P1 evidence_registry + spec_lint', e12)
case('E13', 'plan consistency gate', e13)
case('E14', 'goal_verify DoD checker', e14)
case('E15', 'P2 dd_spec_v5 expand + render', e15)
case('E16', 'P3 reuse layer roundtrip', e16)
case('E17', 'P4 skill pipeline prepare/verify/finalize', e17)
case('E18', 'P5 graph build + eval roundtrip', e18)
case('E19', 'P6 11-item audit new checks 8-11', e19)
case('E20', 'dd_eval idempotent snapshot', e20)
case('E21', 'extract non-WeChat page keeps source fields', e21)


# ---------------- E22 env_probe
def e22():
    root = build_pack_vault()
    ep = SCRIPTS / 'env_probe.py'
    env = dict(ENV, WCDD_ENV_NO_NETWORK='1')
    r = run([PY, ep, '--root', root, '--json'], env=env)
    j = first_json(r.stdout)
    rp = os.path.join(root, '_DD_Reports', '_work', 'env-report.json')
    checks = [r.returncode == 0, j.get('schema') == 'dd_env_probe_v1',
              all(k in j for k in ('os', 'shell', 'python', 'dependencies', 'node', 'git', 'gh',
                                   'network', 'permissions', 'path_encoding', 'timezone', 'first_run')),
              j.get('first_run') is True, os.path.exists(rp),
              j.get('permissions', {}).get('vault_detected') is True,
              j.get('network', {}).get('mode') == 'not_probed',
              j.get('network', {}).get('status') == 'NOT_COLLECTED']
    r2 = run([PY, ep, '--root', root, '--json'], env=env)
    j2 = first_json(r2.stdout)
    checks.append(r2.returncode == 0 and j2.get('first_run') is False)
    rep = json.load(open(rp, encoding='utf-8'))
    checks.append(str(rep.get('python', {}).get('version', '')).startswith('%d.%d' % sys.version_info[:2]))
    return all(checks), '%d/%d checks' % (sum(bool(c) for c in checks), len(checks))


# ---------------- E23 new-user acceptance mode (separate from author DoD)
def e23():
    root = build_new_user_vault()
    sk = os.path.join(root, '_skill')
    gv = SCRIPTS / 'goal_verify.py'
    r = run([PY, gv, '--root', root, '--skill-dir', sk, '--new-user', '--static-only', '--json'])
    j = first_json(r.stdout)
    checks = [r.returncode == 0 and j.get('all_pass') is True and j.get('mode') == 'new-user',
              all(c['ok'] for c in j.get('checks', []))]
    ap = os.path.join(root, '_DD_Reports', '_WORKFLOW_AUDIT.md')
    txt = open(ap, encoding='utf-8').read()
    open(ap, 'w', encoding='utf-8', newline='\n').write(txt.replace('**pending**', '**approved**'))
    r2 = run([PY, gv, '--root', root, '--skill-dir', sk, '--new-user', '--static-only', '--json'])
    j2 = first_json(r2.stdout)
    checks.append(r2.returncode == 1 and any(c['id'] == 'NU-05' and not c['ok'] for c in j2['checks']))
    open(ap, 'w', encoding='utf-8', newline='\n').write(txt)
    rp = os.path.join(root, '_DD_Reports', 'newuser.dd.md')
    os.remove(rp)
    r3 = run([PY, gv, '--root', root, '--skill-dir', sk, '--new-user', '--static-only', '--json'])
    j3 = first_json(r3.stdout)
    checks.append(r3.returncode == 1 and any(c['id'] == 'NU-03' and not c['ok'] for c in j3['checks']))
    return all(checks), '%d/%d checks' % (sum(bool(c) for c in checks), len(checks))


# ---------------- E24 deterministic task routing
def e24():
    rt = SCRIPTS / 'route_task.py'
    def call(args):
        r = run([PY, rt] + args + ['--json'])
        return r.returncode, first_json(r.stdout)
    rc0, a = call(['--task', 'triage'])
    rc1, b = call(['--task', 'single'])
    rc2, c = call(['--task', 'single', '--body-chars', '25000'])
    rc3, d = call(['--task', 'batch'])
    rc4, e = call(['--task', 'triage', '--tier', 'T1'])
    checks = [rc0 == 0 and a['auto_tier'] == 'T0' and a['llm_required'] is False and a['budget']['llm_calls'] == 0,
              rc1 == 0 and b['auto_tier'] == 'T1' and b['budget']['dd_spec_bytes'] == 8192,
              rc2 == 0 and c['auto_tier'] == 'T2' and c['mismatch'] is False,
              rc3 == 0 and d['auto_tier'] == 'T3' and d['budget']['llm_output_bytes'] == 60000 and d['budget']['llm_calls'] == 40,
              rc4 == 0 and e['selected_tier'] == 'T1' and e['mismatch'] is True,
              'gate' in ' '.join(a['guardrails']).lower() and 'blocked' in ' '.join(a['guardrails']).lower()]
    return all(checks), '%d/%d checks' % (sum(bool(c) for c in checks), len(checks))


# ---------------- E25 review packet (deterministic self-review, no fake third-party audit)
def e25():
    root = build_new_user_vault()
    run([PY, SCRIPTS / 'env_probe.py', '--root', root, '--json'], env=dict(ENV, WCDD_ENV_NO_NETWORK='1'))
    r = run([PY, SCRIPTS / 'review_packet.py', '--root', root, '--json'])
    j = first_json(r.stdout)
    pd = os.path.join(root, '_DD_Reports', '_meta')
    mp = os.path.join(pd, 'review_packet.md')
    jp = os.path.join(pd, 'review_packet.json')
    txt = open(mp, encoding='utf-8').read() if os.path.exists(mp) else ''
    checks = [r.returncode == 0 and j.get('self_review', {}).get('passed') is True,
              '确定性' in j.get('self_review', {}).get('label', '') and j['self_review'].get('independent_audit') is False,
              j.get('cross_review', {}).get('status') == 'not_performed',
              j.get('manual_review_status') == 'pending',
              os.path.exists(mp) and os.path.exists(jp),
              '自审（确定性）' in txt and 'not_performed' in txt,
              '第三方已审计' not in txt and '第三方已审计' not in json.dumps(j, ensure_ascii=False),
              isinstance((json.load(open(jp, encoding='utf-8')).get('token_report')), dict)]
    tr0 = json.load(open(jp, encoding='utf-8')).get('token_report', {})
    checks.append(str(tr0.get('golden_benchmark', {}).get('status', '')).startswith('NOT_COLLECTED'))
    # golden benchmark file present -> token_report must ingest measured before/after metrics
    gbf = os.path.join(pd, 'golden_benchmark.json')
    sample = {
        'schema': 'dd_golden_benchmark_v1', 'generated_at': '2026-12-23T00:00:00+08:00',
        'fixture': {'name': 'S1-S5', 'articles': 5, 'golden_spec_bytes': 40485, 'golden_mean_bytes': 8097.0},
        'methodology': {'basis': 'measured_golden_replay', 'live_llm_invoked': False},
        'budget': {'within_budget': True, 'per_batch_llm_output_bytes_max': 60000,
                   'per_article_llm_output_bytes_max': 8192},
        'versions': {
            '0.2.1': {'totals': {'wall_seconds_median': 1.23, 'tool_calls': 40, 'llm_calls': 0,
                                'cache_hits': 5, 'cache_total': 10, 'success_rate': 1.0,
                                'golden_llm_output_bytes': 40485}},
            '0.3.0-rc.1': {'totals': {'wall_seconds_median': 1.20, 'tool_calls': 40, 'llm_calls': 0,
                                      'cache_hits': 5, 'cache_total': 10, 'success_rate': 1.0,
                                      'golden_llm_output_bytes': 40485}},
        },
        'comparison': {'budget_ok': True, 'success_ok': True, 'no_token_regression': True,
                       'benefit_measured': True, 'benefit_vs_v4_baseline_percent': 62.24, 'verdict': 'PASS'},
    }
    json.dump(sample, open(gbf, 'w', encoding='utf-8'), ensure_ascii=False)
    # goal_log >60k chars: latest revision entries must still be read from the tail
    gl = os.path.join(pd, 'goal_log.jsonl')
    with open(gl, 'w', encoding='utf-8', newline='\n') as f:
        for i in range(250):
            f.write(json.dumps({'ts': '2026-01-01T00:00:00+08:00', 'unit': 'old-%04d' % i,
                                'action': 'x' * 300}, ensure_ascii=False) + '\n')
        f.write(json.dumps({'ts': '2026-12-23T00:00:00+08:00', 'unit': 'latest-unit-test',
                            'action': 'tail read'}, ensure_ascii=False) + '\n')
    r2 = run([PY, SCRIPTS / 'review_packet.py', '--root', root, '--json'])
    pkt2 = json.load(open(jp, encoding='utf-8'))
    tr1 = pkt2.get('token_report', {})
    gb = tr1.get('golden_benchmark', {})
    txt2 = open(mp, encoding='utf-8').read()
    checks += [r2.returncode == 0 and gb.get('status') == 'collected',
               gb.get('basis') == 'measured_golden_replay' and gb.get('verdict') == 'PASS',
               all(k in gb.get('versions', {}) for k in ('0.2.1', '0.3.0-rc.1')),
               'Golden benchmark' in txt2 and 'measured_golden_replay' in txt2,
               '第三方已审计' not in txt2,
               'latest-unit-test' in [x.get('unit') for x in pkt2.get('revision_record', [])]]
    return all(checks), '%d/%d checks' % (sum(bool(c) for c in checks), len(checks))


# ---------------- E26 docs consistency: version, eval count/table, script manifests, hardcoded paths
def e26():
    ver = (SKILL / 'VERSION').read_text(encoding='utf-8').strip()
    readme = (SKILL / 'README.md').read_text(encoding='utf-8')
    changelog = (SKILL / 'CHANGELOG.md').read_text(encoding='utf-8')
    skill_md = (SKILL / 'SKILL.md').read_text(encoding='utf-8')
    evals_md = (SKILL / 'evals' / 'README.md').read_text(encoding='utf-8')
    src = (HERE / 'run_evals.py').read_text(encoding='utf-8')
    ids = re.findall(r"case\('(E\d+)'", src)
    n = len(ids)
    checks = [('`%s`' % ver) in readme, ('## %s' % ver) in changelog,
              ('name: wechat-clipping-dd' in skill_md and 'description:' in skill_md),
              all(('| %s |' % eid) in evals_md for eid in ids),
              ('%d/%d' % (n, n)) in evals_md, ('%d/%d' % (n, n)) in readme,
              ('%d/%d' % (n, n)) in (SKILL / 'references' / 'batch-operations.md').read_text(encoding='utf-8'),
              ('%d/%d' % (n, n)) in (SKILL / 'references' / 'reproducibility.md').read_text(encoding='utf-8')]
    scripts = sorted(p.name for p in (SKILL / 'scripts').glob('*.py'))
    manifests = (SKILL / 'references' / 'script-manifests.md').read_text(encoding='utf-8') if (SKILL / 'references' / 'script-manifests.md').exists() else ''
    checks += [bool(manifests) and all(s in manifests for s in scripts),
               all(s in readme for s in scripts),
               (SKILL / 'references' / 'task-routing.md').exists(),
               (SKILL / 'references' / 'review-revision-policy.md').exists(),
               (SKILL / 'references' / 'migration-rollback.md').exists()]
    # hardcoded absolute paths / stale eval counts in non-historical docs/source
    scan_files = [SKILL / 'README.md', SKILL / 'SKILL.md'] + list((SKILL / 'scripts').glob('*.py')) + \
                 list((HERE).glob('*.py')) + list((SKILL / 'references').glob('*.md'))
    bad_paths = []
    stale = []
    for p in scan_files:
        t = p.read_text(encoding='utf-8', errors='replace')
        if re.search(r'C:\\\\Users\\\\|F:\\\\Obsidian', t):
            bad_paths.append(p.name)
        if p.name != 'run_evals.py' and p.parent.name in ('references', 'evals') and '20/20' in t:
            stale.append(p.name)
    checks += [not bad_paths, not stale]
    return all(checks), '%d/%d checks (evals=%d scripts=%d)' % (sum(bool(c) for c in checks), len(checks), n, len(scripts))


# ---------------- E27 article_pack cache key includes schema_version
def e27():
    root = build_pack_vault()
    ap = SCRIPTS / 'article_pack.py'
    pj = os.path.join(root, '_DD_Reports', '_work', 'normal.pack.json')
    r = run([PY, ap, '--root', root, '--slug', 'normal', '--json'])
    pack = json.load(open(pj, encoding='utf-8'))
    checks = [r.returncode == 0, pack.get('schema_version') == '1']
    old = dict(pack)
    old.pop('schema_version', None)
    json.dump(old, open(pj, 'w', encoding='utf-8'))
    r2 = run([PY, ap, '--root', root, '--slug', 'normal', '--json'])
    j2 = first_json(r2.stdout)
    pack2 = json.load(open(pj, encoding='utf-8'))
    checks += [r2.returncode == 0 and j2.get('cached') is False and pack2.get('schema_version') == '1']
    r3 = run([PY, ap, '--root', root, '--slug', 'normal', '--json'])
    checks.append(r3.returncode == 0 and first_json(r3.stdout).get('cached') is True)
    return all(checks), '%d/%d checks' % (sum(bool(c) for c in checks), len(checks))


# ---------------- E28 pipeline lock + atomic json write
def e28():
    root = build_new_user_vault()
    dd = os.path.join(root, '_DD_Reports')
    lock = os.path.join(dd, '_meta', 'pipeline.lock')
    open(lock, 'w', encoding='utf-8', newline='\n').write('pid=1\n')
    r = run([PY, SCRIPTS / 'batch_close.py', '--root', root, '--quiet'])
    out = (r.stdout or '') + (r.stderr or '')
    checks = [r.returncode == 1 and 'pipeline lock exists' in out]
    os.remove(lock)
    # common.dump_json atomic and no tmp left
    from common import dump_json
    p = os.path.join(dd, '_meta', 'atomic-test.json')
    dump_json(p, {'ok': True})
    checks += [os.path.exists(p) and json.load(open(p, encoding='utf-8')) == {'ok': True},
               not [f for f in os.listdir(os.path.dirname(p)) if '.tmp.' in f]]
    return all(checks), '%d/%d checks' % (sum(bool(c) for c in checks), len(checks))


# ---------------- E29 component scorecard validation
def e29():
    root = fresh('component')
    meta = os.path.join(root, '_DD_Reports', '_meta')
    os.makedirs(meta, exist_ok=True)
    p = os.path.join(meta, 'component_scorecard.json')
    doc = {
        'schema': 'dd_component_scorecard_v1',
        'weights': {'output_quality': 30, 'reusability': 20, 'token_cost': 15,
                    'evolution': 15, 'engineering': 10, 'integration': 10},
        'components': [
            {'id': 'cangjie-skill', 'repo': 'kangarooking/cangjie-skill', 'commit': 'abc123',
             'license': 'MIT', 'license_file_verified': True, 'adoption': 'adapt',
             'scores': {'output_quality': 90}, 'total': 85, 'rationale': 'capability bundle + CLI'},
            {'id': 'pydstl', 'repo': 'AmitPoonia/pydstl', 'commit': 'def456',
             'license': 'MIT', 'license_file_verified': False, 'adoption': 'design_only',
             'scores': {'output_quality': 40}, 'total': 30, 'rationale': 'no top-level LICENSE file'},
        ],
    }
    with open(p, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(doc, f, ensure_ascii=False)
    r = run([PY, SCRIPTS / 'methodology_layer.py', 'component-check', '--root', root, '--json'])
    j = first_json(r.stdout) if r.stdout.strip().startswith('{') else {}
    checks = [r.returncode == 0, j.get('all_pass') is True, j.get('components') == 2]
    doc['components'][0].pop('license_file_verified')
    with open(p, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(doc, f, ensure_ascii=False)
    r2 = run([PY, SCRIPTS / 'methodology_layer.py', 'component-check', '--root', root, '--json'])
    checks.append(r2.returncode == 1)
    return all(checks), '%d/%d checks' % (sum(checks), len(checks))


# ---------------- E30 verification_v2 migration and attribution
def e30():
    root = build_skill_vault()
    dd = os.path.join(root, '_DD_Reports')
    pkg = os.path.join(dd, '_skills', 'demo-skill')
    ev = os.path.join(dd, '_skills', '_evidence', 'demo-skill')
    os.makedirs(pkg, exist_ok=True)
    os.makedirs(ev, exist_ok=True)
    rec = {'schema': 'dd_skill_record_v1', 'name': 'demo-skill', 'status': 'verified',
           'gates': {'pipeline_verify': True,
                     'final_package': {'lint': {'pass': True}, 'ground_check': {'pass': True},
                                       'license_scan': {'pass': True}}},
           'ab': {'relative_gain': 22.5, 'redundancy_warning': False}}
    rp = os.path.join(pkg, 'skill_record.json')
    with open(rp, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(rec, f, ensure_ascii=False)
    old_bytes = open(rp, 'rb').read()
    spec = valid_reuse_spec()
    spec['slug'] = 's1'
    spec['skill_candidates'][0]['suggested_name'] = 'demo-skill'
    spec['graph']['entities'] = [{'type': 'Account', 'name': 'Amy的出海用工观察'},
                                 {'type': 'Author', 'name': 'Amy Hwang'}]
    with open(os.path.join(dd, '_reuse', '_specs', 's1.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(spec, f, ensure_ascii=False)
    r = run([PY, SCRIPTS / 'verification_v2.py', 'migrate', '--root', root, '--json'])
    v2p = os.path.join(ev, 'verification_v2.json')
    v2 = json.load(open(v2p, encoding='utf-8')) if os.path.exists(v2p) else {}
    checks = [r.returncode == 0, open(rp, 'rb').read() == old_bytes,
              v2.get('status') == 'auto_verified_legacy',
              (v2.get('attribution') or {}).get('account') == 'Amy的出海用工观察',
              (v2.get('attribution') or {}).get('author') == 'Amy Hwang']
    r2 = run([PY, SCRIPTS / 'verification_v2.py', 'migrate', '--root', root, '--json'])
    j2 = first_json(r2.stdout) if r2.stdout.strip().startswith('{') else {}
    checks += [r2.returncode == 0, j2.get('migrated') == 0, j2.get('skipped') == 1]
    r3 = run([PY, SCRIPTS / 'verification_v2.py', 'report', '--root', root, '--json'])
    j3 = first_json(r3.stdout) if r3.stdout.strip().startswith('{') else {}
    checks += [r3.returncode == 0, (j3.get('counts') or {}).get('auto_verified_legacy') == 1]
    return all(checks), '%d/%d checks' % (sum(checks), len(checks))


# ---------------- E31 methodology contract build/check
def e31():
    root = build_methodology_vault()
    r = run([PY, SCRIPTS / 'methodology_layer.py', 'build', '--root', root, '--json'])
    j = first_json(r.stdout) if r.stdout.strip().startswith('{') else {}
    mp = os.path.join(root, '_DD_Reports', '_methodology', 'hr-handbook.json')
    m = json.load(open(mp, encoding='utf-8')) if os.path.exists(mp) else {}
    contract = m.get('contract') or {}
    checks = [r.returncode == 0, j.get('total') == 6, m.get('schema') == 'methodology_spec_v1',
              m.get('archetype') == 'playbook', m.get('distillability') in ('L1', 'L2', 'L3'),
              all(isinstance(contract.get(k), list) and contract.get(k) for k in ('C', 'pi', 'T', 'R')),
              bool(m.get('assets')) and all(a.get('distillability') in ('L1', 'L2', 'L3') for a in m['assets']),
              (m.get('skill_candidate') or {}).get('name') == 'hr-playbook']
    mp2 = os.path.join(root, '_DD_Reports', '_methodology', 'agent-harness-tutorial.json')
    m2 = json.load(open(mp2, encoding='utf-8')) if os.path.exists(mp2) else {}
    checks.append(m2.get('archetype') == 'technical_tutorial')
    idx = os.path.join(root, '_DD_Reports', '_data', '_methodology_index.json')
    checks.append(os.path.exists(idx) and json.load(open(idx, encoding='utf-8')).get('counts', {}).get('total') == 6)
    rcheck = run([PY, SCRIPTS / 'methodology_layer.py', 'check', '--root', root, '--json'])
    checks.append(rcheck.returncode == 0)
    m['contract']['T'] = []
    with open(mp, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(m, f, ensure_ascii=False)
    rbad = run([PY, SCRIPTS / 'methodology_layer.py', 'check', '--root', root, '--json'])
    checks.append(rbad.returncode == 1)
    # Q11: five synthetic course/teaching fixtures validate teaching scenario mechanics (not real-course efficacy)
    troot = build_teaching_vault()
    rt = run([PY, SCRIPTS / 'methodology_layer.py', 'build', '--root', troot, '--json'])
    tdir = os.path.join(troot, '_DD_Reports', '_methodology')
    tdocs = [json.load(open(os.path.join(tdir, f), encoding='utf-8')) for f in sorted(os.listdir(tdir))
             if f.endswith('.json') and f != 'clusters.json'] if os.path.isdir(tdir) else []
    checks += [rt.returncode == 0, len(tdocs) == 5,
               all(d.get('archetype') == 'teaching' for d in tdocs),
               all(all(isinstance((d.get('teaching_contract') or {}).get(k), list) and
                       (d.get('teaching_contract') or {}).get(k)
                       for k in ('diagnose', 'practice', 'rubric', 'release')) for d in tdocs)]
    rtc = run([PY, SCRIPTS / 'methodology_layer.py', 'check', '--root', troot, '--json'])
    checks.append(rtc.returncode == 0)
    return all(checks), '%d/%d checks' % (sum(checks), len(checks))


# ---------------- E32 evidence store retrieval
def e32():
    root = build_methodology_vault()
    run([PY, SCRIPTS / 'methodology_layer.py', 'build', '--root', root, '--json'])
    r = run([PY, SCRIPTS / 'methodology_layer.py', 'evidence', '--root', root, '--json'])
    j = first_json(r.stdout) if r.stdout.strip().startswith('{') else {}
    db = os.path.join(root, '_DD_Reports', '_methodology', 'evidence.db')
    checks = [r.returncode == 0, os.path.exists(db), j.get('rows', 0) >= 6]
    rq = run([PY, SCRIPTS / 'methodology_layer.py', 'query', '--root', root, '--q', '工时', '--json'])
    q = first_json(rq.stdout) if rq.stdout.strip().startswith('{') else {}
    hits = q.get('hits') or []
    checks += [rq.returncode == 0, bool(hits) and hits[0].get('slug') == 'hr-handbook']
    rq2 = run([PY, SCRIPTS / 'methodology_layer.py', 'query', '--root', root, '--q', 'SSE', '--json'])
    q2 = first_json(rq2.stdout) if rq2.stdout.strip().startswith('{') else {}
    checks.append(bool(q2.get('hits')) and q2['hits'][0].get('slug') == 'agent-harness-tutorial')
    raw = open(db, 'rb').read()
    checks.append(b'XSECRET' not in raw)
    rc_after = run([PY, SCRIPTS / 'methodology_layer.py', 'check', '--root', root, '--json'])
    checks.append(rc_after.returncode == 0)  # clusters.json sidecar must not be treated as a spec
    return all(checks), '%d/%d checks' % (sum(checks), len(checks))


# ---------------- E33 skill queue + golden benchmark
def e33():
    root = build_methodology_vault()
    run([PY, SCRIPTS / 'methodology_layer.py', 'build', '--root', root, '--json'])
    r = run([PY, SCRIPTS / 'methodology_layer.py', 'queue', '--root', root, '--json'])
    j = first_json(r.stdout) if r.stdout.strip().startswith('{') else {}
    qp = os.path.join(root, '_DD_Reports', '_skills', '_queue.json')
    q = json.load(open(qp, encoding='utf-8')) if os.path.exists(qp) else {}
    names = {x.get('name') for x in q.get('priority', [])}
    checks = [r.returncode == 0, q.get('schema') == 'dd_skill_queue_v1',
              {'hr-playbook', 'harness-tutorial', 'team-ops-sop'} <= names,
              len(q.get('concept_only', [])) == 3, len(q.get('priority', [])) == 3]
    rb = run([PY, SCRIPTS / 'methodology_layer.py', 'benchmark-init', '--root', root, '--size', '6', '--json'])
    bp = os.path.join(root, '_DD_Reports', '_meta', 'golden_benchmark_v2.json')
    b = json.load(open(bp, encoding='utf-8')) if os.path.exists(bp) else {}
    cases = b.get('cases') or []
    checks += [rb.returncode == 0, len(cases) == 6,
               sum(1 for x in cases if x.get('label') == 'positive') == 3,
               sum(1 for x in cases if x.get('label') == 'negative') == 3,
               sum(1 for x in cases if x.get('split') == 'holdout') >= 1,
               b.get('human_review_status') == 'pending']
    re_ = run([PY, SCRIPTS / 'methodology_layer.py', 'benchmark-eval', '--root', root, '--json'])
    ev = first_json(re_.stdout) if re_.stdout.strip().startswith('{') else {}
    met = ev.get('metrics') or {}
    checks += [re_.returncode == 0, ev.get('pass') is True,
               met.get('positive_recall') == 1.0, met.get('false_priority') == 0.0,
               met.get('three_run_consistency') == 1.0]
    # verified skills are already accepted positives and must count as recalled in benchmark-eval
    root2 = build_methodology_vault()
    sp = os.path.join(root2, '_DD_Reports', '_reuse', '_specs', 'team-ops-playbook.json')
    s2 = json.load(open(sp, encoding='utf-8'))
    s2['skill_candidates'][0]['status'] = 'verified'
    with open(sp, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(s2, f, ensure_ascii=False)
    run([PY, SCRIPTS / 'methodology_layer.py', 'build', '--root', root2, '--json'])
    run([PY, SCRIPTS / 'methodology_layer.py', 'benchmark-init', '--root', root2, '--size', '6', '--json'])
    rv = run([PY, SCRIPTS / 'methodology_layer.py', 'benchmark-eval', '--root', root2, '--json'])
    ev2 = first_json(rv.stdout) if rv.stdout.strip().startswith('{') else {}
    checks += [rv.returncode == 0, (ev2.get('metrics') or {}).get('positive_recall') == 1.0]
    return all(checks), '%d/%d checks' % (sum(checks), len(checks))


# ---------------- E34 skill depth routing
def e34():
    checks = []
    for depth, tier in (('quick', 'T1'), ('standard', 'T2'), ('deep', 'T3')):
        r = run([PY, SCRIPTS / 'route_task.py', '--task', 'skill', '--skill-depth', depth, '--json'])
        j = first_json(r.stdout) if r.stdout.strip().startswith('{') else {}
        checks += [r.returncode == 0, j.get('skill_depth') == depth, j.get('auto_tier') == tier,
                   j.get('selected_tier') == tier]
    return all(checks), '%d/%d checks' % (sum(checks), len(checks))


case('E22', 'env_probe writes env-report.json', e22)
case('E23', 'new-user goal_verify acceptance mode', e23)
case('E24', 'deterministic task routing T0-T3', e24)
case('E25', 'review packet deterministic self-review', e25)
case('E26', 'docs and script-manifest consistency', e26)
case('E27', 'article_pack cache includes schema_version', e27)
case('E28', 'pipeline lock and atomic JSON write', e28)
case('E29', 'component scorecard validation', e29)
case('E30', 'verification v2 migration and attribution', e30)
case('E31', 'methodology contract build/check', e31)
case('E32', 'evidence store retrieval', e32)
case('E33', 'skill queue and golden benchmark', e33)
case('E34', 'skill depth routing', e34)

passed = sum(1 for x in RESULTS if x['ok'])
print('\nRESULT: %d/%d PASS' % (passed, len(RESULTS)))
if '--json' in sys.argv:
    print(json.dumps(RESULTS, ensure_ascii=False, indent=1))
sys.exit(0 if passed == len(RESULTS) else 1)
