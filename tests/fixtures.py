# -*- coding: utf-8 -*-
"""Fixture builders for the wechat-clipping-dd evals. No real clippings are used."""
import hashlib, json, os, shutil, tempfile


def fresh(name):
    root = os.path.join(tempfile.gettempdir(), 'opencode', 'wcdd_eval_' + name)
    if os.path.isdir(root): shutil.rmtree(root)
    for d in ('Inbox', 'ZIXUN', 'MTF', 'OverseasRules', 'X', os.path.join('_DD_Reports', '_work')):
        os.makedirs(os.path.join(root, d), exist_ok=True)
    return root


def write_clip(root, rel, title, url, body, clipped='2026-12-15', key='source-url'):
    fm = ['---', 'title: "%s"' % title, '%s: "%s"' % (key, url), 'clipped-on: %s' % clipped, 'tags: [article]', '---', '']
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(fm) + '\n' + body + '\n')
    return p


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f: h.update(f.read())
    return h.hexdigest()


def build_dedup_vault():
    root = fresh('dedup')
    w1 = 'https://mp.weixin.qq.com/s/CanonicalOne'
    w2 = 'https://mp.weixin.qq.com/s/ReprintTwo'
    w3 = 'https://mp.weixin.qq.com/s/UniqueThree'
    x1 = 'https://x.com/someone/status/1234567890'
    body = ('这是一篇关于智能体评估的长文。' * 40) + '\n\n第二段：同样的正文，不同的剪藏。' + ('更多内容。' * 30)
    unique = '完全不同的一篇文章：讲的是短剧分发和注意力经济。' + ('独特内容。' * 50)
    files = {
        'Inbox/canon.md': write_clip(root, 'Inbox/canon.md', 'Canonical', w1, body, '2026-12-01'),
        'Inbox/dup.md': write_clip(root, 'Inbox/dup.md', 'Duplicate', w1, body, '2026-12-02'),
        'Inbox/reprint.md': write_clip(root, 'Inbox/reprint.md', 'Reprint', w2, body, '2026-12-03'),
        'Inbox/unique.md': write_clip(root, 'Inbox/unique.md', 'Unique', w3, unique, '2026-12-04'),
        'Inbox/x1.md': write_clip(root, 'Inbox/x1.md', 'X one', x1, 'X 正文一。' * 40, '2026-12-05', key='url'),
        'Inbox/x2.md': write_clip(root, 'Inbox/x2.md', 'X two', x1, 'X 正文一。' * 40, '2026-12-06', key='url'),
    }
    write_clip(root, os.path.join('X', 'XSECRET.md'), 'SECRET X', w1, 'X SECRET BODY ' * 40)
    items = []
    for rel, p in files.items():
        items.append({'slug': rel.replace('/', '_').replace('.md', ''), 'path': rel.replace('/', '\\'),
                      'dir': rel.split('/')[0], 'status': 'pending', 'clipped_on': '2026-12-01',
                      'body_chars': os.path.getsize(p), 'sha256': sha(p)})
    by = {it['path'].split('\\')[-1]: it for it in items}
    by['canon.md']['status'] = 'done'; by['canon.md']['dd_version'] = 'v4'
    by['reprint.md']['status'] = 'done'; by['reprint.md']['dd_version'] = 'v4'
    man = {'schema': 4, 'dd_version': 'v4', 'generated_at': '2026-12-15T00:00:00+08:00',
           'counts': {'pending': 4, 'done': 2, 'total': 6, 'pending_articles': 4, 'skipped': 0, 'blocked': 0},
           'remaining': 4, 'items': items}
    with open(os.path.join(root, '_DD_Reports', '_manifest.json'), 'w', encoding='utf-8') as f:
        json.dump(man, f, ensure_ascii=False, indent=1)
    with open(os.path.join(root, '_DD_Reports', '_state.json'), 'w', encoding='utf-8') as f:
        json.dump({'counts': man['counts'], 'remaining': 4, 'batches_completed': 0, 'updated_at': '2026-12-15T00:00:00+08:00',
                   'next_batch': [it['slug'] for it in items[:5]]}, f, ensure_ascii=False)
    return root


def build_triage_vault():
    root = fresh('triage')
    write_clip(root, 'Inbox/a.md', 'A', 'https://mp.weixin.qq.com/s/aaa', 'A body ' * 50)
    write_clip(root, 'Inbox/b.md', 'B', 'https://mp.weixin.qq.com/s/bbb', 'B body ' * 50)
    write_clip(root, os.path.join('X', 'XSECRET.md'), 'X', 'https://mp.weixin.qq.com/s/xxx', 'X SECRET ' * 50)
    return root
