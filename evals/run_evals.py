#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic eval suite for wechat-clipping-dd. Run: python -I evals/run_evals.py"""
import difflib, json, os, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / 'scripts'
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SKILL / 'tests'))
from common import canon_url, clean_body                     # noqa: E402
from fixtures import build_dedup_vault, build_triage_vault, fresh, write_clip  # noqa: E402
from dd_eval import recompute_metrics                         # noqa: E402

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
    checks = [r.returncode == 0, man['counts']['total'] == GOLD['triage']['first_total'],
              len(diff['new']) == GOLD['triage']['first_total'],
              not any(it['path'].lower().startswith('x\\') for it in man['items'])]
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
    return ok, 'write=%d check=%d stable=%s' % (r1.returncode, r2.returncode, t1 == t2)


# ---------------- E7 workflow audit smoke (must not fake PASS)
def e7():
    root = fresh('audit')
    r = run([PY, SCRIPTS / 'workflow_audit.py', '--root', root, '--no-run', '--json'])
    res = first_json(r.stdout)
    statuses = {x['status'] for x in res}
    ok = r.returncode == 1 and len(res) == 7 and statuses == {'ATTENTION'}
    return ok, 'rc=%d rows=%d statuses=%s' % (r.returncode, len(res), sorted(statuses))


# ---------------- E8 X boundary
def e8():
    leak = [o for o in OUTPUTS if 'XSECRET' in o]
    return not leak, '%d outputs leaked XSECRET' % len(leak)


case('E1', 'canonical URL', e1)
case('E2', 'body similarity', e2)
case('E3', 'incremental triage', e3)
case('E4', 'dedup apply/idempotent', e4)
case('E5', 'metrics recompute', e5)
case('E6', 'handoff determinism', e6)
case('E7', 'workflow audit smoke', e7)
case('E8', 'X boundary', e8)

passed = sum(1 for x in RESULTS if x['ok'])
print('\nRESULT: %d/%d PASS' % (passed, len(RESULTS)))
if '--json' in sys.argv:
    print(json.dumps(RESULTS, ensure_ascii=False, indent=1))
sys.exit(0 if passed == len(RESULTS) else 1)
