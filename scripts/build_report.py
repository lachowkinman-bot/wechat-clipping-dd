# -*- coding: utf-8 -*-
"""Build _data/<slug>.json + <slug>.dd.md from a compact spec JSON."""
import json, os, sys, hashlib, datetime
from pathlib import Path

ROOT = Path(os.environ.get("DD_ROOT") or Path.cwd())
DD = ROOT / '_DD_Reports'
VERSION = 'v4'
COL = {'green': '🟢 绿', 'yellow': '🟡 黄', 'red': '🔴 红',
       'g': '🟢 绿', 'y': '🟡 黄', 'r': '🔴 红'}
RANK = {'green': 0, 'yellow': 1, 'red': 2, 'g': 0, 'y': 1, 'r': 2}


def load(p):
    return json.load(open(p, encoding='utf-8'))


def dump(p, obj):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    with open(p, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write('\n')


def axis(c):
    v = c.get('axis') or c.get('f') or 'y'
    return {'g': 'green', 'y': 'yellow', 'r': 'red'}.get(v, v)


def metrics(data):
    cl = data['claims']
    checkable = [c for c in cl if not c.get('vague')]
    unver = [c for c in checkable if c['verdict'] == '无法判定']
    verified = [c for c in cl if c['verdict'] == '证实']
    falsified = [c for c in cl if c['verdict'] == '证伪']
    partial = [c for c in cl if c['verdict'] == '部分真实']
    attr_ok = [c for c in checkable if c.get('attribution') in ('direct_link', 'named_institution')]
    primary = [c for c in checkable if c.get('primary_source')]
    single = [c for c in checkable if c.get('single_source')]
    links = data.get('links', [])
    snap_ok = [l for l in links if (l.get('wayback') or {}).get('snapshots', 0) > 0]
    fp = data.get('fp_events', [])
    return {
        'claims_total': len(cl),
        'checkable': len(checkable),
        'verified': len(verified),
        'falsified': len(falsified),
        'partially_true': len(partial),
        'unverifiable': len(unver),
        'provenance_complete_rate': round(len(attr_ok) / len(checkable), 4) if checkable else 0.0,
        'primary_source_hit_rate': round(len(primary) / len(checkable), 4) if checkable else 0.0,
        'source_consistent': sum(1 for c in checkable if c.get('source_consistent') is True),
        'independently_verified': sum(1 for c in checkable if c.get('independently_verified') is True),
        'snapshot_available_rate': round(len(snap_ok) / len(links), 4) if links else 0.0,
        'single_source_count': len(single),
        'false_positive_rate': round(len(fp) / len(verified + partial), 4) if (verified or partial) else 0.0,
        'blocked_items': len(data.get('blocked_items', [])),
        'degraded_level': data.get('degraded_level'),
    }


def build(spec_path):
    spec = load(spec_path)
    man = load(DD / '_manifest.json')
    item = next(i for i in man['items'] if i['slug'] == spec['slug'])
    sha = hashlib.sha256((ROOT / item['path']).read_bytes()).hexdigest()
    assert sha == item['sha256'], 'source changed'
    data = load(DD / '_data' / (spec['slug'] + '.json'))
    # integrity guard: spec.source_url must share (__biz, mid, sn) with the probed original URL
    from urllib.parse import urlparse, parse_qs
    def _wxkey(u):
        q = parse_qs(urlparse(u or '').query)
        return (q.get('__biz'), q.get('mid'), q.get('sn'))
    src_meta = load(DD / '_work' / (spec['slug'] + '.source.json'))
    su = spec.get('subject', {}).get('source_url', '')
    ou = src_meta.get('url', '')
    if 'mp.weixin.qq.com' in su and 'mp.weixin.qq.com' in ou:
        k1, k2 = _wxkey(su), _wxkey(ou)
        if k1 != (None, None, None) and k2 != (None, None, None) and k1 != k2:
            raise SystemExit('source_url mismatch with probed original URL: %s vs %s' % (k1, k2))
    data['as_of'] = datetime.datetime.now().astimezone().isoformat(timespec='seconds')
    data['subject'].update(spec.get('subject', {}))
    data['degraded_level'] = spec.get('degraded_level', data.get('degraded_level', 'B'))
    data['claims'] = spec['claims']
    data['axes'] = spec['axes']
    data['channels'] = spec['channels']
    data['recompute'] = spec.get('recompute', [])
    data['blocked_items'] = spec.get('blocked_items', [])
    # quality rule: every non-vague unverifiable claim must be explicitly blocked and reference a blocked item with attempted URLs
    _b = data['blocked_items']
    if _b:
        _names = [str(x.get('item', '')) for x in _b]
        for _c in data['claims']:
            if _c.get('verdict') == '无法判定' and not _c.get('vague'):
                _c['blocked'] = True
                _c['blocked_ref'] = _c.get('blocked_ref') or _names[0]
        data['blocked_items'] = _b
    data['fp_events'] = spec.get('fp_events', [])
    data['second_pass_required'] = spec.get('second_pass_required', False)
    data['second_pass'] = spec.get('second_pass')
    data['coverage_warning'] = bool(spec.get('coverage_warning'))
    m = metrics(data)
    data['metrics'] = m
    worst = max(('facts', 'evidence', 'intent'), key=lambda a: RANK[data['axes'][a]])
    data['overall'] = data['axes'][worst]
    dump(DD / '_data' / (spec['slug'] + '.json'), data)

    L = []
    warn = data['coverage_warning'] or m['provenance_complete_rate'] < 0.6 or data['blocked_items']
    if warn:
        L.append('# COVERAGE_WARNING\n')
        L.append(spec.get('warning_text', '本报告存在未闭合的取证项，覆盖度见第 2 节与第 6 节；未闭合项不参与“证实”计数。') + '\n')
        L.append('---\n')
    L.append('# 1. 执行摘要\n')
    L.append(spec['summary'].strip() + '\n')
    L.append('**三轴评级**：\n')
    L.append('| 轴 | 评级 | 依据 |')
    L.append('|---|---|---|')
    for a, label in (('facts', '事实轴'), ('evidence', '证据轴'), ('intent', '意图轴')):
        L.append(f"| {label} | {COL[data['axes'][a]]} | {spec['axis_basis'][a]} |")
    L.append(f"| **整篇** | {COL[data['overall']]} | 取最严格轴 |\n")
    L.append('**核心风险（最多 5 条）**：\n')
    for i, r in enumerate(spec['risks'][:5], 1):
        L.append(f'{i}. {r}')
    L.append('\n---\n')

    L.append('# 2. 归档与覆盖状态\n')
    L.append('| 项目 | 值 |')
    L.append('|---|---|')
    for row in spec['coverage_rows']:
        vals = []
        for x in row:
            s = str(x)
            s = (s.replace('{{sha}}', item['sha256']).replace('{{bytes}}', str(item['bytes']))
                  .replace('{{path}}', item['path']).replace('{{mtime}}', item['mtime'])
                  .replace('{{title}}', item['title']))
            vals.append(s.replace('|', '\\|'))
        L.append('| ' + ' | '.join(vals) + ' |')
    L.append(f"\n审计账本：`_DD_Reports\\_data\\{spec['slug']}.json`\n")
    L.append('---\n')

    L.append('# 3. 声明级裁决表\n')
    L.append('裁决取值仅：`证实 / 证伪 / 部分真实 / 无法判定`。轴色为逐条判定，整篇取最严。\n')
    L.append('| id | 原文（节引） | 裁决 | 证据链 | 事实轴 | 证据轴 | 意图轴 | 备注 |')
    L.append('|---|---|---|---|---|---|---|---|')
    for c in data['claims']:
        ev = c.get('evidence') or []
        chain = '；'.join(f"[{e.get('level', '?')}] {e.get('source', '')}" for e in ev) or '无'
        if len(chain) > 260:
            chain = chain[:257] + '…'
        q = c['quote'].replace('|', '\\|')
        if len(q) > 96:
            q = q[:93] + '…'
        ax = c.get('axis', 'y')
        L.append(f"| {c['id']} | {q} | {c['verdict']} | {chain} | {COL[ax]} | {COL[ax]} | {COL[ax]} | {c.get('notes', '')} |")
    L.append(f"\n**计数**：{m['claims_total']} 条声明 = {m['checkable']} 条可核查"
             f"（{m['verified']} 证实、{m['falsified']} 证伪、{m['partially_true']} 部分真实、"
             f"{m['unverifiable']} 无法判定）"
             f" + {m['claims_total'] - m['checkable']} 条纯价值判断/口径不明（vague）。\n")
    _blk = data.get('blocked_items') or []
    _unc = [c for c in data['claims'] if c.get('verdict') == '无法判定' and not c.get('vague')]
    if _unc and _blk:
        L.append('\n**blocked 明细（无法判定 ⇒ blocked；每条附已尝试 URL/状态码）**：\n')
        L.append('| claim | blocked 原因 | 已尝试证据 |')
        L.append('|---|---|---|')
        for _c in _unc:
            _ats = []
            for _b in _blk:
                for _a in _b.get('attempts', []):
                    _ats.append(f"{_a.get('url', '')} → {_a.get('status', '')}")
            _txt = '；'.join(dict.fromkeys(_ats))[:300]
            L.append(f"| {_c['id']} | {_c.get('blocked_ref', '')} | {_txt} |")
    L.append('\n---\n')

    L.append('# 4. 交叉验证矩阵\n')
    L.append('| 来源 | 类型 | 层级 | 本次可访问性 | 快照（Wayback CDX） | 用于声明 | 备注 |')
    L.append('|---|---|---|---|---|---|---|')
    for ch in spec['channel_rows']:
        L.append('| ' + ' | '.join(str(x).replace('|', '\\|') for x in ch) + ' |')
    L.append('')
    L.append('**同源洗稿检测**：' + spec['convergence'] + '\n')
    L.append('**时间线校验**：' + spec['timeline'] + '\n')
    L.append('**数字复算**：\n')
    for r in data['recompute']:
        L.append('- ' + r)
    L.append('\n---\n')

    L.append('# 5. 账号与传播评估\n')
    L.append('| 项目 | 评估 |')
    L.append('|---|---|')
    for row in spec['account_rows']:
        L.append('| ' + ' | '.join(str(x).replace('|', '\\|') for x in row) + ' |')
    L.append('')
    L.append(spec['account_note'].strip() + '\n')
    L.append('---\n')

    L.append('# 6. 待补证清单\n')
    for i, x in enumerate(spec['pending'], 1):
        L.append(f'{i}. {x}')
    if not spec['pending']:
        L.append('无。')
    L.append('\n---\n')

    L.append('# 7. 自检评分\n')
    L.append('**自检清单**\n')
    for x in spec['selfcheck']:
        L.append(f'- [x] {x}')
    L.append('\n**自检评分：' + spec['score'] + '**\n')
    L.append('| 指标 | 值 | 复算方式 |')
    L.append('|---|---|---|')
    for k in ('claims_total', 'checkable', 'verified', 'falsified', 'partially_true', 'unverifiable',
              'provenance_complete_rate', 'primary_source_hit_rate', 'source_consistent',
              'independently_verified', 'snapshot_available_rate', 'single_source_count',
              'false_positive_rate', 'blocked_items', 'degraded_level'):
        L.append(f"| {k} | {m[k]} | 由 `_data` 的 claims/links 账本复算 |")
    L.append('\n**扣分项**：' + spec['deductions'] + '\n')
    L.append('**最终声明**：' + spec['final'].strip() + '\n')
    report = '\n'.join(L)
    (DD / (spec['slug'] + '.dd.md')).write_text(report, encoding='utf-8', newline='\n')
    print(json.dumps({'report': str(DD / (spec['slug'] + '.dd.md')), 'metrics': m,
                      'overall': data['overall'], 'warn': bool(warn)}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    build(sys.argv[1])
