# -*- coding: utf-8 -*-
"""Fixture builders for the wechat-clipping-dd evals. No real clippings are used."""
import hashlib, json, os, re, shutil, tempfile
from pathlib import Path
from urllib.parse import urlparse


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
    # high-risk item sorted before a/b by risk but after them by path: catches
    # idempotence comparisons that forget to sort fresh items before comparing.
    write_clip(root, 'Inbox/z_risky.md',
               '最全最狠揭秘：重磅崩盘，限时报名训练营，加微信扫码购买课程，内部独家私域会员',
               'https://example.com/z',
               '扫码加微信 报名课程 限时优惠 购买 下单 咨询 合作 私域 社群 会员 付费 订阅 直播 领资料 白皮书下载 ' * 3)
    write_clip(root, os.path.join('X', 'XSECRET.md'), 'X', 'https://mp.weixin.qq.com/s/xxx', 'X SECRET ' * 50)
    return root


def build_baseline_vault():
    """Minimal vault for baseline_v4.py write/check eval (E10)."""
    root = fresh('baseline')
    dd = os.path.join(root, '_DD_Reports')
    for d in ('_data', '_attempts', '_evals', '_work', os.path.join('_tools', 'vendor')):
        os.makedirs(os.path.join(dd, d), exist_ok=True)
    a = write_clip(root, 'Inbox/a.md', 'A', 'https://mp.weixin.qq.com/s/aaa', 'A body ' * 50)
    b = write_clip(root, 'Inbox/b.md', 'B', 'https://mp.weixin.qq.com/s/bbb', 'B body ' * 50)
    write_clip(root, os.path.join('X', 'XSECRET.md'), 'XSECRET', 'https://mp.weixin.qq.com/s/xxx', 'XSECRET ' * 50)
    items = [
        {'slug': 'a', 'path': 'Inbox\\a.md', 'dir': 'Inbox', 'status': 'done', 'dd_version': 'v4',
         'sha256': sha(a), 'body_chars': 300},
        {'slug': 'b', 'path': 'Inbox\\b.md', 'dir': 'Inbox', 'status': 'pending',
         'sha256': sha(b), 'body_chars': 300},
        {'slug': 'derived', 'path': 'Inbox\\derived.md', 'dir': 'Inbox', 'status': 'skipped',
         'count_as_unique': False, 'sha256': '0' * 64, 'body_chars': 10},
    ]
    counts = {'pending': 1, 'skipped': 1, 'done': 1, 'total': 3, 'pending_articles': 1, 'blocked': 0}
    man = {'schema': 4, 'dd_version': 'v4', 'generated_at': '2026-12-15T00:00:00+08:00',
           'root': root, 'allowed_dirs': ['Inbox', 'MTF', 'OverseasRules', 'ZIXUN'],
           'excluded_dirs': ['X'], 'batch_size': 5, 'counts': counts, 'remaining': 1, 'items': items}
    with open(os.path.join(dd, '_manifest.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(man, f, ensure_ascii=False, indent=1)
    with open(os.path.join(dd, '_state.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'updated_at': '2026-12-15T00:00:00+08:00', 'dd_version': 'v4', 'counts': counts,
                   'remaining': 1, 'batches_completed': 0, 'last_batch': [], 'next_batch': ['b'],
                   'blocked_slugs': []}, f, ensure_ascii=False)
    with open(os.path.join(dd, 'a.dd.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# 1. 执行摘要\n\nfixture report\n')
    with open(os.path.join(dd, '_data', 'a.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'slug': 'a'}, f)
    with open(os.path.join(dd, '_attempts', 'a.log'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('[fixture] GATE PASS\n')
    for name, payload in (('dd_pipeline.py', '# fixture pipeline\n'),
                          ('make_b1_specs.py', '# ' + 'x' * 80 + '\n'),
                          ('make_b2_specs.py', '# ' + 'y' * 120 + '\n')):
        with open(os.path.join(dd, '_tools', name), 'w', encoding='utf-8', newline='\n') as f:
            f.write(payload)
    for name, payload in (('spec_b1_1.json', '{}'), ('spec_b1_2.json', '{"a": 1}')):
        with open(os.path.join(dd, '_work', name), 'w', encoding='utf-8', newline='\n') as f:
            f.write(payload)
    with open(os.path.join(dd, '_work', 'b1_i1.py'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# helper\n')
    with open(os.path.join(dd, '_evals', 'baseline.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'generated_at': '2026-12-15T00:00:00+08:00', 'articles_done': 1, 'articles_unique': 1,
                   'hard_checks': 10, 'hard_passed': 10, 'hard_failed': 0, 'mean_provenance': 0.9,
                   'mean_primary_source': 0.5, 'axes': {}}, f)
    with open(os.path.join(dd, '_tools', 'vendor', 'longform-to-skill.lock.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'name': 'longform-to-skill', 'tag': 'v1.4.7', 'commit': '2363c7df'}, f)
    return root

_URL_RE = re.compile(r'https?://[^\s\)\]\>"\'<`*]+')
_ASSET_SUBSTR = ("pbs.twimg.com", "mmbiz.qpic.cn", "mmbiz.qlogo.cn", "res.wx.qq.com", "wx.qlogo.cn")


def _wl_links(text):
    """Meaningful links like dd_pipeline triage (asset hosts excluded)."""
    out, seen = [], set()
    for m in _URL_RE.finditer(text):
        u = m.group(0).rstrip(".,;:!?，。；：！？、）)]}>\"'")
        if not u.startswith("http") or "www.w3.org/" in u or u in seen:
            continue
        h = (urlparse(u).hostname or "").lower()
        if any(a in h for a in _ASSET_SUBSTR):
            continue
        seen.add(u)
        out.append(u)
    return out


NORMAL_MD = (
    "---\n"
    "title: \"测试文章：含代码块与表格\"\n"
    "source-url: \"https://mp.weixin.qq.com/s/NormalOne\"\n"
    "author: \"作者甲\"\n"
    "site: \"示例站\"\n"
    "published-date: 2026-08-21\n"
    "clipped-on: 2026-12-15\n"
    "tags: [article, test]\n"
    "---\n\n"
    "# 一、引言\n\n"
    "这是第一段，包含一个数字 75% 和一个日期 2026年9月10日，以及“一句引述”。\n\n"
    "## 二、代码\n\n"
    "```python\n"
    "def hello():\n"
    "    return \"world\"\n"
    "```\n\n"
    "| 指标 | 数值 |\n"
    "|---|---|\n"
    "| A | 12 |\n"
    "| B | 34 |\n\n"
    "参考链接：[示例](https://example.com/a) 和 https://github.com/example/repo\n\n"
    "> 引用块的一句原文。\n\n"
    "![图](https://mmbiz.qpic.cn/a.png)\n"
)
NOFM_MD = "# 无 frontmatter 的文章\n\n第一段没有 frontmatter，但有 https://example.com/nofm 一个链接。\n\n第二段结束。\n"
NOLINK_MD = "---\ntitle: \"无链接文章\"\nsource-url: \"\"\n---\n\n没有任何外链的短文。\n\n第二段写了一些数字 12 条。\n"


def build_pack_vault():
    """Fixture vault for P1: article_pack / evidence_registry / spec_lint (E11/E12)."""
    root = fresh('pack')
    dd = os.path.join(root, '_DD_Reports')
    work = os.path.join(dd, '_work')
    os.makedirs(work, exist_ok=True)
    os.makedirs(os.path.join(dd, '_cache'), exist_ok=True)

    long_paras = []
    for i in range(1, 121):
        long_paras.append("第%d段：" % i + ("这是用于超长文测试的正文内容，配有数字 %d%% 和日期 2026-09-%02d。" % (i, (i % 28) + 1)) * 8)
    long_md = "---\ntitle: \"超长文\"\nsource-url: \"https://example.com/long\"\n---\n\n" + "\n\n".join(long_paras) + "\n"

    files = {
        "Inbox/normal.md": NORMAL_MD,
        "Inbox/nofm.md": NOFM_MD,
        "Inbox/nolink.md": NOLINK_MD,
        "Inbox/long.md": long_md,
    }
    paths = {}
    for rel, content in files.items():
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
        paths[rel] = p
    write_clip(root, os.path.join("X", "XSECRET.md"), "SECRET X", "https://example.com/secret", "XSECRET body " * 30)

    def item(slug, rel, extra=None):
        text = open(paths[rel], encoding="utf-8").read()
        d = {"slug": slug, "path": rel.replace("/", "\\"), "dir": rel.split("/")[0], "status": "pending",
             "sha256": sha(paths[rel]), "body_chars": len(text), "links": _wl_links(text), "link_count": len(_wl_links(text))}
        if extra:
            d.update(extra)
        return d

    items = [
        item("normal", "Inbox/normal.md", {
            "frontmatter": {"title": "测试文章：含代码块与表格", "source-url": "https://mp.weixin.qq.com/s/NormalOne",
                            "author": "作者甲", "site": "示例站", "published-date": "2026-08-21",
                            "clipped-on": "2026-12-15", "tags": ["article", "test"]},
            "status": "done", "dd_version": "v4"}),
        item("nofm", "Inbox/nofm.md", {"frontmatter": {}}),
        item("nolink", "Inbox/nolink.md", {"frontmatter": {"title": "无链接文章", "source-url": ""}}),
        item("long", "Inbox/long.md", {"frontmatter": {"title": "超长文", "source-url": "https://example.com/long"}}),
    ]
    counts = {"pending": 3, "done": 1, "skipped": 0, "total": 4, "pending_articles": 3, "blocked": 0}
    man = {"schema": 4, "dd_version": "v4", "generated_at": "2026-12-15T00:00:00+08:00", "root": root,
           "allowed_dirs": ["Inbox", "MTF", "OverseasRules", "ZIXUN"], "excluded_dirs": ["X"],
           "batch_size": 5, "counts": counts, "remaining": 3, "items": items}
    with open(os.path.join(dd, '_manifest.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(man, f, ensure_ascii=False, indent=1)
    with open(os.path.join(dd, '_state.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'counts': counts, 'remaining': 3, 'batches_completed': 0, 'updated_at': '2026-12-15T00:00:00+08:00',
                   'next_batch': ['nofm', 'nolink', 'long']}, f, ensure_ascii=False)

    probe = {
        "slug": "normal", "probed_at": "2026-12-15T10:00:00+08:00",
        "results": [
            {"url": "https://mp.weixin.qq.com/s/NormalOne", "accessed_at": "2026-12-15T10:00:00+08:00",
             "http": 200, "status": "ok", "final": "https://mp.weixin.qq.com/s/NormalOne", "bytes": 5000,
             "title": "测试文章", "blocked": False, "error": None, "cache": "_DD_Reports/_cache/normal.html",
             "basis": "live", "elapsed_ms": 100,
             "wayback": {"url": "https://web.archive.org/cdx/x", "target": "https://mp.weixin.qq.com/s/NormalOne",
                         "accessed_at": "2026-12-15T10:00:00+08:00", "status": "ok", "http": 200,
                         "snapshots": 0, "first": None, "last": None, "error": None}},
            {"url": "https://example.com/a", "accessed_at": "2026-12-15T10:00:00+08:00",
             "http": 403, "status": "access_blocked", "final": "https://example.com/a", "bytes": 0,
             "title": "", "blocked": False, "error": None, "cache": None, "basis": "live", "elapsed_ms": 50,
             "wayback": {"url": "https://web.archive.org/cdx/y", "target": "https://example.com/a",
                         "accessed_at": "2026-12-15T10:00:00+08:00", "status": "ok", "http": 200,
                         "snapshots": 1, "first": "20250101000000", "last": "20250101000000", "error": None}},
        ],
    }
    with open(os.path.join(work, 'normal.probe.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(probe, f, ensure_ascii=False, indent=1)
    src = {"slug": "normal", "url": "https://mp.weixin.qq.com/s/NormalOne",
           "final_url": "https://mp.weixin.qq.com/s/NormalOne", "fetched_at": "2026-12-15T10:00:00+08:00",
           "http": 200, "parse_ok": True, "title": "测试文章", "account": "测试号", "author": "作者甲",
           "published": "2026-08-21", "text": "正文", "text_chars": 2, "images": 1}
    with open(os.path.join(work, 'normal.source.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(src, f, ensure_ascii=False)
    return root


PLAN_VERSION = 'DD-REUSE-PLAN-v0.2.0'


def build_plan_vault():
    """Fixture vault for plan_lint (E13): 5-item manifest + _meta planning records."""
    root = fresh('plan')
    dd = os.path.join(root, '_DD_Reports')
    for d in ('_data', '_attempts', '_evals', '_work', os.path.join('_meta', 'verify'),
              os.path.join('_meta', 'batch_plans'), os.path.join('_tools', 'vendor')):
        os.makedirs(os.path.join(dd, d), exist_ok=True)
    items = []
    for i in range(1, 6):
        p = write_clip(root, 'Inbox/s%d.md' % i, 'S%d' % i, 'https://example.com/s%d' % i,
                       ('这是第%d篇用于规划一致性测试的正文。' % i) * 30)
        items.append({'slug': 's%d' % i, 'path': 'Inbox\\s%d.md' % i, 'dir': 'Inbox',
                      'status': 'processing', 'sha256': sha(p), 'body_chars': 300})
    counts = {'pending': 0, 'processing': 5, 'done': 0, 'skipped': 0, 'total': 5,
              'pending_articles': 0, 'blocked': 0}
    man = {'schema': 4, 'dd_version': 'v4', 'generated_at': '2026-12-18T00:00:00+08:00', 'root': root,
           'allowed_dirs': ['Inbox', 'MTF', 'OverseasRules', 'ZIXUN'], 'excluded_dirs': ['X'],
           'batch_size': 5, 'counts': counts, 'remaining': 5, 'items': items}
    with open(os.path.join(dd, '_manifest.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(man, f, ensure_ascii=False, indent=1)
    with open(os.path.join(dd, '_state.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'updated_at': '2026-12-18T00:00:00+08:00', 'dd_version': 'v4', 'counts': counts,
                   'remaining': 5, 'batches_completed': 0, 'last_batch': [],
                   'next_batch': [it['slug'] for it in items], 'blocked_slugs': []}, f, ensure_ascii=False)
    with open(os.path.join(dd, 'a.dd.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# 1. 执行摘要\n\nfixture report\n')
    with open(os.path.join(dd, '_data', 's1.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'slug': 's1'}, f)
    with open(os.path.join(dd, '_attempts', 's1.log'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('[fixture] GATE PASS\n')
    with open(os.path.join(dd, '_tools', 'dd_pipeline.py'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# fixture pipeline\n')
    with open(os.path.join(dd, '_tools', 'make_b1_specs.py'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# ' + 'x' * 80 + '\n')
    with open(os.path.join(dd, '_work', 'spec_b1_1.json'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('{}')
    with open(os.path.join(dd, '_work', 'b1_i1.py'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# helper\n')
    with open(os.path.join(dd, '_evals', 'baseline.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'generated_at': '2026-12-18T00:00:00+08:00', 'articles_done': 0, 'hard_checks': 0,
                   'hard_passed': 0, 'hard_failed': 0, 'mean_provenance': 1.0,
                   'mean_primary_source': 0.5, 'axes': {}}, f)
    meta = os.path.join(dd, '_meta')
    with open(os.path.join(dd, '_REUSE_WORKFLOW_PLAN.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# plan fixture\n\n> 文档编号：%s\n> 状态：fixture\n' % PLAN_VERSION)
    cfg = {'schema': 'dd_workflow_config_v1', 'version': 'v5-fixture', 'plan_version': PLAN_VERSION,
           'workflow_identity': {'workflow_id': 'wechat-clipping-dd', 'root': root,
                                 'skill_dir': os.path.join('skills', 'wechat-clipping-dd'),
                                 'excluded_dirs': ['X']},
           'artifacts': {'phase_status': '_DD_Reports/_meta/phase_status.json',
                         'baseline_snapshot': '_DD_Reports/_meta/baseline_v4_snapshot.json',
                         'p0_verify': '_DD_Reports/_meta/verify/P0_VERIFY.json'},
           'pilot': {'live_pilot_batch': 46}}
    with open(os.path.join(meta, 'workflow_config.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)
    status = {'schema': 'dd_phase_status_v1', 'plan_version': PLAN_VERSION, 'active_phase': 'P2',
              'phases': {'P0': 'completed', 'P1': 'completed', 'P2': 'not_started'},
              'updated_at': '2026-12-18T00:00:00+08:00'}
    with open(os.path.join(meta, 'phase_status.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(status, f, ensure_ascii=False, indent=1)
    for ph in ('P0', 'P1'):
        with open(os.path.join(meta, 'verify', '%s_VERIFY.json' % ph), 'w', encoding='utf-8', newline='\n') as f:
            json.dump({'schema': 'verify', 'all_pass': True, 'passed': 1, 'total': 1}, f)
    with open(os.path.join(meta, 'batch_plans', 'b45.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'batch': 45, 'policy': 'v4', 'slugs': ['s%d' % i for i in range(1, 6)]}, f, ensure_ascii=False)
    # archived renamed/deleted source: historical plan slug absent from manifest but report+data kept
    with open(os.path.join(dd, 'ghost.dd.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# archived report\n')
    with open(os.path.join(dd, '_data', 'ghost.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'slug': 'ghost'}, f)
    with open(os.path.join(meta, 'batch_plans', 'b44.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'batch': 44, 'policy': 'v5', 'slugs': ['ghost']}, f, ensure_ascii=False)
    return root


def build_dd_spec_vault():
    """Fixture vault for E15: compact dd_spec_v5 -> build_report expand_v5 render compatibility."""
    root = fresh('ddspec')
    dd = os.path.join(root, '_DD_Reports')
    work = os.path.join(dd, '_work')
    for d in (work, os.path.join(dd, '_data'), os.path.join(dd, '_attempts'), os.path.join(dd, '_evals')):
        os.makedirs(d, exist_ok=True)
    e1 = 'https://example.com/e1'
    e2 = 'https://example.org/e2'
    body = '# 标题\n\n第一段带一个数字 75%。\n'
    p = write_clip(root, 'Inbox/ddspec.md', '测试文章', e1, body, '2026-12-15')
    write_clip(root, os.path.join('X', 'XSECRET.md'), 'XSECRET', 'https://x.com/secret', 'XSECRET body ' * 10)
    fm = {'title': '测试文章', 'source-url': e1, 'author': '作者甲', 'site': '示例站',
          'published-date': '2026-08-21', 'clipped-on': '2026-12-15', 'tags': ['article']}
    item = {'slug': 'ddspec', 'path': 'Inbox\\ddspec.md', 'dir': 'Inbox', 'status': 'processing',
            'title': '测试文章', 'bytes': os.path.getsize(p), 'mtime': '2026-12-15 10:00:00',
            'body_chars': len(body), 'images': 0, 'links': [e1, e2], 'link_count': 2,
            'frontmatter': fm, 'sha256': sha(p), 'dd_version': ''}
    counts = {'pending': 0, 'processing': 1, 'done': 0, 'skipped': 0, 'blocked': 0, 'total': 1, 'pending_articles': 0}
    man = {'schema': 4, 'dd_version': 'v4', 'generated_at': '2026-12-18T00:00:00+08:00', 'root': root,
           'allowed_dirs': ['Inbox', 'MTF', 'OverseasRules', 'ZIXUN'], 'excluded_dirs': ['X'],
           'batch_size': 5, 'counts': counts, 'remaining': 0, 'items': [item]}
    with open(os.path.join(dd, '_manifest.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(man, f, ensure_ascii=False, indent=1)
    with open(os.path.join(dd, '_state.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'updated_at': '2026-12-18T00:00:00+08:00', 'dd_version': 'v4', 'counts': counts,
                   'remaining': 0, 'batches_completed': 0, 'last_batch': [], 'next_batch': [],
                   'blocked_slugs': []}, f, ensure_ascii=False)
    probe = {'slug': 'ddspec', 'results': [
        {'url': e1, 'status': 'ok', 'http': 200, 'accessed_at': '2026-12-15T10:00:00+08:00',
         'title': '测试原文', 'bytes': 100, 'final': e1, 'basis': 'live', 'cache': None,
         'wayback': {'status': 'ok', 'snapshots': 0, 'first': None, 'last': None}},
        {'url': e2, 'status': 'ok', 'http': 200, 'accessed_at': '2026-12-15T10:00:00+08:00',
         'title': '外部来源', 'bytes': 50, 'final': e2, 'basis': 'live', 'cache': None,
         'wayback': {'status': 'ok', 'snapshots': 0, 'first': None, 'last': None}},
    ]}
    with open(os.path.join(work, 'ddspec.probe.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(probe, f, ensure_ascii=False)
    src = {'slug': 'ddspec', 'url': e1, 'final_url': e1, 'fetched_at': '2026-12-15T10:00:00+08:00',
           'http': 200, 'parse_ok': True, 'title': '测试文章', 'account': '测试号', 'author': '作者甲',
           'published': '2026-08-21', 'text': body, 'text_chars': len(body), 'images': 0}
    with open(os.path.join(work, 'ddspec.source.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(src, f, ensure_ascii=False)
    reg = {'schema': 'evidence_registry_v1', 'slug': 'ddspec', 'entries': [
        {'evidence_id': 'EV-0001', 'url': e1, 'final_url': e1, 'host': 'example.com', 'class': 'wechat',
         'status': 'ok', 'http': 200, 'title': '测试原文', 'bytes': 100, 'accessed_at': '2026-12-15T10:00:00+08:00',
         'cache': None, 'basis': 'live', 'usable': True, 'blocked': False, 'first_seen': 'probe',
         'evidence_kind': 'primary_page', 'level': 'primary', 'wayback': {'snapshots': 0, 'first': None, 'last': None}},
        {'evidence_id': 'EV-0002', 'url': e2, 'final_url': e2, 'host': 'example.org', 'class': 'official',
         'status': 'ok', 'http': 200, 'title': '外部来源', 'bytes': 50, 'accessed_at': '2026-12-15T10:00:00+08:00',
         'cache': None, 'basis': 'live', 'usable': True, 'blocked': False, 'first_seen': 'probe',
         'evidence_kind': 'external_link', 'level': 'secondary', 'wayback': {'snapshots': 0, 'first': None, 'last': None}},
    ], 'summary': {'total': 2, 'ok': 2, 'with_wayback_snapshot': 0, 'statuses': {'ok': 2}}}
    with open(os.path.join(work, 'ddspec.evidence.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(reg, f, ensure_ascii=False)
    data = {'schema': 4, 'slug': 'ddspec', 'path': 'Inbox\\ddspec.md', 'sha256': item['sha256'],
            'dd_version': 'v4', 'as_of': '2026-12-18T00:00:00+08:00', 'degraded_level': 'A',
            'frontmatter': fm,
            'subject': {'title': '测试文章', 'account': '测试号', 'author': '作者甲', 'published': '2026-08-21',
                        'source_url': e1, 'platform': 'wechat', 'identified_from': ['frontmatter', 'wechat_original_html'],
                        'account_verified': True, 'author_verified': True, 'verification_note': ''},
            'axes': {'facts': 'yellow', 'evidence': 'yellow', 'intent': 'yellow'}, 'overall': 'yellow',
            'claims': [], 'channels': {}, 'links': [], 'recompute': [], 'blocked_items': [], 'fp_events': [],
            'second_pass_required': False, 'second_pass': None, 'metrics': {}, 'coverage_warning': False}
    with open(os.path.join(dd, '_data', 'ddspec.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(data, f, ensure_ascii=False)
    with open(os.path.join(dd, '_attempts', 'ddspec.log'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('[fixture] SEED\n')
    return root


def build_reuse_vault():
    """Fixture vault for E16: reuse_prescreen -> reuse_build -> reuse_index -> reuse_eval roundtrip."""
    root = fresh('reuse')
    dd = os.path.join(root, '_DD_Reports')
    meta = os.path.join(dd, '_meta')
    for d in (os.path.join(dd, '_reuse', '_specs'), os.path.join(dd, '_data'), meta):
        os.makedirs(d, exist_ok=True)
    big = ('这是一篇方法论文：步骤、框架、清单、模板、prompt、提示词、决策规则、SOP、工作流、指南、系统、架构。\n'
           '```python\nprint(1)\n```\n## 一\n## 二\n## 三\n## 四\n'
           '| a | b |\n|---|---|\n| 1 | 2 |\n| 3 | 4 |\n| 5 | 6 |\n' + ('数字 123% 方法 流程 模型 案例。' * 40))
    short = '一条简短资讯，提到一些数字 12 和日期。'
    p1 = write_clip(root, 'Inbox/high.md', 'High article', 'https://example.com/high', big)
    p2 = write_clip(root, 'Inbox/low.md', 'Low article', 'https://example.com/low', short)
    p3 = write_clip(root, 'Inbox/med.md', 'Pending med', 'https://example.com/med', '方法与流程、步骤、清单、模板、案例、框架、系统、模型。' * 10)
    items = [
        {'slug': 'high', 'path': 'Inbox\\high.md', 'dir': 'Inbox', 'status': 'done', 'dd_version': 'v4',
         'title': 'High article', 'sha256': sha(p1), 'bytes': os.path.getsize(p1), 'mtime': '2026-12-15',
         'body_chars': len(big), 'links': ['https://github.com/example/repo', 'https://arxiv.org/abs/1234.5678']},
        {'slug': 'low', 'path': 'Inbox\\low.md', 'dir': 'Inbox', 'status': 'done', 'dd_version': 'v4',
         'title': 'Low article', 'sha256': sha(p2), 'bytes': os.path.getsize(p2), 'mtime': '2026-12-15',
         'body_chars': len(short), 'links': []},
        {'slug': 'med', 'path': 'Inbox\\med.md', 'dir': 'Inbox', 'status': 'pending', 'dd_version': '',
         'title': 'Pending med', 'sha256': sha(p3), 'bytes': os.path.getsize(p3), 'mtime': '2026-12-15',
         'body_chars': 100, 'links': []},
    ]
    man = {'schema': 4, 'dd_version': 'v4', 'generated_at': '2026-12-18T00:00:00+08:00', 'root': root,
           'allowed_dirs': ['Inbox', 'MTF', 'OverseasRules', 'ZIXUN'], 'excluded_dirs': ['X'],
           'batch_size': 5, 'counts': {'pending': 1, 'done': 2, 'skipped': 0, 'processing': 0, 'blocked': 0, 'total': 3},
           'remaining': 1, 'items': items}
    with open(os.path.join(dd, '_manifest.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(man, f, ensure_ascii=False)
    with open(os.path.join(dd, '_state.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'updated_at': '2026-12-18T00:00:00+08:00', 'counts': man['counts'], 'remaining': 1,
                   'batches_completed': 0, 'next_batch': []}, f)
    cfg = {'schema': 'dd_workflow_config_v1', 'reuse_backfill_rule': {
        'scope': 'unique source articles', 'potential_thresholds': {'medium': 0.2, 'high': 0.5}}}
    with open(os.path.join(meta, 'workflow_config.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(cfg, f)
    for s in ('high', 'low', 'med'):
        with open(os.path.join(dd, '_data', s + '.json'), 'w', encoding='utf-8', newline='\n') as f:
            json.dump({'slug': s, 'axes': {'facts': 'yellow', 'evidence': 'yellow', 'intent': 'green'}, 'overall': 'yellow'}, f)
    return root


def build_goal_vault():
    """Completed static state for goal_verify (E14): all phases/gates/verify/artifacts/version present."""
    root = fresh('goal')
    dd = os.path.join(root, '_DD_Reports')
    meta = os.path.join(dd, '_meta')
    for d in ('verify', 'archive', 'batch_plans', os.path.join('..', '_reuse'), os.path.join('..', '_graph'),
              os.path.join('..', '_skills', 'demo'), '..',):
        os.makedirs(os.path.join(meta, d), exist_ok=True)
    with open(os.path.join(meta, 'phase_status.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'schema': 'dd_phase_status_v1', 'plan_version': 'DD-REUSE-PLAN-v0.2.2',
                   'active_phase': 'P6',
                   'phases': {p: 'completed' for p in ('P0', 'P1', 'P2', 'P3', 'P4', 'P5', 'P6')},
                   'gates': {g: 'passed' for g in ('G0', 'G1', 'G2', 'G3', 'G4', 'G5')}}, f, ensure_ascii=False, indent=1)
    cfg = {'schema': 'dd_workflow_config_v1', 'version': 'v5-fixture', 'plan_version': 'DD-REUSE-PLAN-v0.2.2',
           'budgets': {'per_batch_llm_calls_max': 40}, 'parity_rubric': {'hard': []},
           'sandbox_protocol': {'root': '_DD_Reports/_meta/sandbox/'}, 'reuse_backfill_rule': {'scope': 869}}
    with open(os.path.join(meta, 'workflow_config.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)
    with open(os.path.join(meta, 'GOAL_TASK.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# goal fixture\n')
    with open(os.path.join(meta, 'goal_state.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'schema': 'dd_goal_state_v1', 'goal_id': 'wechat-dd-v5-p2-p6', 'stage': 'M7'}, f)
    for p in ('P0', 'P1', 'P2', 'P3', 'P4', 'P5', 'P6'):
        with open(os.path.join(meta, 'verify', '%s_VERIFY.json' % p), 'w', encoding='utf-8', newline='\n') as f:
            json.dump({'schema': 'verify', 'all_pass': True, 'passed': 1, 'total': 1}, f)
    with open(os.path.join(dd, '_reuse', 's1.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# card\n')
    for fn in ('_REUSE_INDEX.md',):
        with open(os.path.join(dd, fn), 'w', encoding='utf-8', newline='\n') as f:
            f.write('# index\n')
    for fn in ('ontology.md', 'nodes.jsonl', 'edges.jsonl', 'graph.jsonld', 'stats.md'):
        with open(os.path.join(dd, '_graph', fn), 'w', encoding='utf-8', newline='\n') as f:
            f.write('{}\n')
    with open(os.path.join(dd, '_skills', 'demo', 'skill_record.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'name': 'demo', 'status': 'verified'}, f)
    with open(os.path.join(dd, '_WORKFLOW_AUDIT.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# audit\n\n- `manual_review_status`: **pending**\n')
    # fake skill package (static checks only): VERSION/CHANGELOG + one synced script
    sk = os.path.join(root, '_skill')
    os.makedirs(os.path.join(sk, 'scripts'), exist_ok=True)
    with open(os.path.join(sk, 'VERSION'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('0.2.0\n')
    with open(os.path.join(sk, 'CHANGELOG.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# Changelog\n\n## 0.2.0 - 2026-12-18\n\n- fixture\n')
    os.makedirs(os.path.join(dd, '_tools'), exist_ok=True)
    for base in (os.path.join(dd, '_tools'), os.path.join(sk, 'scripts')):
        with open(os.path.join(base, 'dummy.py'), 'w', encoding='utf-8', newline='\n') as f:
            f.write('# dummy\n')
    return root


def build_skill_vault():
    """Fixture vault for E17: skill_pipeline prepare/verify/finalize with tiny fake vendor node scripts."""
    root = fresh('skill')
    dd = os.path.join(root, '_DD_Reports')
    vdir = os.path.join(dd, '_tools', 'vendor', 'longform-to-skill')
    for d in (os.path.join(dd, '_meta'), os.path.join(dd, '_data'), os.path.join(dd, '_reuse', '_specs'),
              os.path.join(vdir, 'scripts'), os.path.join(dd, '_skills')):
        os.makedirs(d, exist_ok=True)
    body = '这是一篇演示方法论文：先诊断再给步骤，包含清单、模板、验收条件与完成标志。\n' * 20
    p = write_clip(root, 'Inbox/s1.md', 'Demo source', 'https://example.com/s1', body)
    man = {'schema': 4, 'dd_version': 'v4', 'generated_at': '2026-12-18T00:00:00+08:00', 'root': root,
           'allowed_dirs': ['Inbox'], 'excluded_dirs': ['X'], 'batch_size': 5,
           'counts': {'pending': 0, 'done': 1, 'skipped': 0, 'processing': 0, 'blocked': 0, 'total': 1},
           'remaining': 0,
           'items': [{'slug': 's1', 'path': 'Inbox\\s1.md', 'dir': 'Inbox', 'status': 'done', 'dd_version': 'v4',
                      'title': 'Demo source', 'sha256': sha(p), 'bytes': os.path.getsize(p), 'mtime': '2026-12-15',
                      'body_chars': len(body), 'links': [], 'count_as_unique': True}]}
    with open(os.path.join(dd, '_manifest.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(man, f, ensure_ascii=False)
    lock = {'schema': 'vendor_lock_v1', 'name': 'longform-to-skill', 'version': 'v1.4.7', 'tag': 'v1.4.7',
            'commit': '2363c7df96d8b1a9461e22049062830267490357', 'license': 'Apache-2.0'}
    with open(os.path.join(dd, '_tools', 'vendor', 'longform-to-skill.lock.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(lock, f, ensure_ascii=False)
    files = {
        'SKILL.md': '---\nname: longform-to-skill\nmetadata:\n  version: v1.4.7\n---\n',
        'NOTICE': 'longform-to-skill fixture NOTICE (Apache-2.0; lachowkinman-bot / WenMoo)\n',
        'LICENSE': 'Apache License 2.0 (fixture placeholder)\n',
        'scripts/pipeline.mjs': (
            "import { mkdirSync, writeFileSync } from 'node:fs';\n"
            "import { join } from 'node:path';\n"
            "const args = process.argv.slice(2);\n"
            "const cmd = args[0];\n"
            "const opt = (k) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : null; };\n"
            "if (cmd === 'prepare') {\n"
            "  const out = opt('--out-dir'); const name = opt('--name') || 'demo-skill';\n"
            "  const dir = join(out, 'skill', name);\n"
            "  mkdirSync(join(dir, 'references'), { recursive: true });\n"
            "  mkdirSync(join(dir, 'scripts'), { recursive: true });\n"
            "  writeFileSync(join(dir, 'SKILL.md'), '---\\nname: ' + name + '\\ndescription: |\\n  demo skill fixture for skill_pipeline tests.\\n---\\n\\n# Demo\\n');\n"
            "  writeFileSync(join(dir, 'references', 'stage-0.md'), '# S0 demo\\n');\n"
            "  writeFileSync(join(dir, 'scripts', 'search.mjs'), '// demo\\n');\n"
            "  console.log('prepare ok'); process.exit(0);\n"
            "}\n"
            "if (cmd === 'verify') {\n"
            "  console.log('lint-skill.mjs          0       PASS');\n"
            "  console.log('ground-check.mjs        0       PASS');\n"
            "  console.log('license-scan.mjs        0       PASS');\n"
            "  console.log('eval-skill.mjs init     -       SKIP');\n"
            "  console.log('retrospect.mjs record   0       PASS');\n"
            "  console.log('ALL PASS'); process.exit(0);\n"
            "}\n"
            "process.exit(2);\n"),
        'scripts/lint-skill.mjs': "console.log('PASS  errors=0 warnings=0'); process.exit(0);\n",
        'scripts/ground-check.mjs': "console.log('PASS  claims=1 checked=1 spans=1 slack=0 findings=0'); process.exit(0);\n",
        'scripts/license-scan.mjs': "console.log('PASS  0.0%'); process.exit(0);\n",
        'scripts/eval-skill.mjs': "process.exit(0);\n",
        'scripts/retrospect.mjs': "process.exit(0);\n",
        'scripts/extract-text.mjs': "process.exit(0);\n",
    }
    for rel, text in files.items():
        with open(os.path.join(vdir, rel), 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
    return root


def build_graph_vault():
    """Fixture vault for E18: graph_build + graph_eval (tiny graph with one full reuse card + one DD article)."""
    root = fresh('graph')
    dd = os.path.join(root, '_DD_Reports')
    for d in (os.path.join(dd, '_data'), os.path.join(dd, '_graph'), os.path.join(dd, '_skills', 'demo-skill'),
              os.path.join(dd, '_meta')):
        os.makedirs(d, exist_ok=True)
    pa = write_clip(root, 'Inbox/a.md', 'A article', 'https://example.com/a', 'A body about a demo framework and workflow.\n' * 6)
    pb = write_clip(root, 'Inbox/b.md', 'B article', 'https://example.com/b', 'B body with a claim about a demo method.\n' * 6)
    pc = write_clip(root, 'Inbox/c.md', 'C article', 'https://example.com/c', 'C body with another demo checklist.\n' * 4)
    sha_a, sha_b, sha_c = sha(pa), sha(pb), sha(pc)
    items = [
        {'slug': 'a', 'path': 'Inbox\\a.md', 'dir': 'Inbox', 'status': 'done', 'dd_version': 'v4', 'title': 'A article',
         'sha256': sha_a, 'bytes': os.path.getsize(pa), 'mtime': '2026-12-15', 'body_chars': 300, 'links': []},
        {'slug': 'b', 'path': 'Inbox\\b.md', 'dir': 'Inbox', 'status': 'done', 'dd_version': 'v4', 'title': 'B article',
         'sha256': sha_b, 'bytes': os.path.getsize(pb), 'mtime': '2026-12-15', 'body_chars': 300,
         'links': ['https://example.com/b']},
        {'slug': 'c', 'path': 'Inbox\\c.md', 'dir': 'Inbox', 'status': 'pending', 'dd_version': '', 'title': 'C article',
         'sha256': sha_c, 'bytes': os.path.getsize(pc), 'mtime': '2026-12-15', 'body_chars': 200, 'links': []},
    ]
    man = {'schema': 4, 'dd_version': 'v4', 'generated_at': '2026-12-18T00:00:00+08:00', 'root': root,
           'allowed_dirs': ['Inbox'], 'excluded_dirs': ['X'], 'batch_size': 5,
           'counts': {'pending': 1, 'done': 2, 'skipped': 0, 'processing': 0, 'blocked': 0, 'total': 3},
           'remaining': 1, 'items': items}
    with open(os.path.join(dd, '_manifest.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(man, f, ensure_ascii=False)
    pre = {'schema': 'dd_reuse_prescreen_v1', 'summary': {'scope_unique': 3, 'counts': {'high': 1, 'low': 2}},
           'items': [
               {'slug': 'a', 'title': 'A article', 'status': 'done', 'source_sha': sha_a, 'score': 0.9, 'grade': 'high', 'signals': {}},
               {'slug': 'b', 'title': 'B article', 'status': 'done', 'source_sha': sha_b, 'score': 0.3, 'grade': 'low', 'signals': {}},
               {'slug': 'c', 'title': 'C article', 'status': 'pending', 'source_sha': sha_c, 'score': 0.2, 'grade': 'low', 'signals': {}},
           ]}
    with open(os.path.join(dd, '_data', '_reuse_prescreen.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(pre, f, ensure_ascii=False)
    full = {'schema': 'reuse_spec_v5', 'slug': 'a', 'source_sha': sha_a, 'reuse_version': 'v5', 'grade': 'high',
            'one_liner': 'Demo framework article for graph fixture.',
            'assets': [{'asset_id': 'A01', 'kind': 'framework', 'title': 'Demo Framework', 'summary': 'A demo framework.',
                        'source_refs': ['L1-L2'], 'rights': {'rights_class': 'reference_rewrite_only', 'obligations': ['rewrite']},
                        'reuse_mode': 'rewrite_reference', 'effort': 'low'}],
            'skill_candidates': [{'route': 'A', 'confidence': 'high', 'suggested_name': 'demo-skill',
                                  'stages': ['s1', 's2'], 'status': 'verified', 'rationale': 'demo rationale'}],
            'graph': {'entities': [{'type': 'Concept', 'name': 'Demo Concept', 'source_refs': ['L1']}],
                      'relations': [{'type': 'extends', 'target': 'Demo Concept', 'evidence_refs': ['L2-L3'], 'rationale': 'demo ext'}]},
            'blocked_refs': []}
    with open(os.path.join(dd, '_data', 'a.reuse.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(full, f, ensure_ascii=False)
    for slug, sh in (('b', sha_b), ('c', sha_c)):
        stub = {'schema': 'reuse_stub_v1', 'slug': slug, 'source_sha': sh, 'grade': 'low', 'one_liner': 'stub',
                'stub': True, 'prescreen_score': 0.2, 'signals': {}, 'item_status': 'done'}
        with open(os.path.join(dd, '_data', slug + '.reuse.json'), 'w', encoding='utf-8', newline='\n') as f:
            json.dump(stub, f, ensure_ascii=False)
    ddb = {'schema': 4, 'slug': 'b', 'sha256': sha_b, 'dd_version': 'v4', 'as_of': '2026-12-18T00:00:00+08:00',
           'frontmatter': {'title': 'B article', 'source-url': 'https://example.com/b'},
           'axes': {'facts': 'green', 'evidence': 'green', 'intent': 'green'}, 'overall': 'green',
           'claims': [{'id': 'C01', 'quote': 'Demo quote for graph fixture claim.', 'type': 'fact', 'verdict': '证实',
                       'axis': 'g', 'independently_verified': True,
                       'evidence': [{'url': 'https://example.org/e1', 'source': 'E1', 'level': 'primary'},
                                    {'url': 'local:recompute', 'source': 'local', 'level': 'local'}]}]}
    with open(os.path.join(dd, '_data', 'b.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(ddb, f, ensure_ascii=False)
    rec = {'schema': 'dd_skill_record_v1', 'name': 'demo-skill', 'status': 'verified',
           'gates': {'pipeline_verify': True}, 'ab': {'relative_gain': 20.0}}
    with open(os.path.join(dd, '_skills', 'demo-skill', 'skill_record.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(rec, f, ensure_ascii=False)
    dec = {'schema': 'dd_complement_decisions_v1', 'reviewer_model': 'Muse Ember 1.1',
           'decisions': [
               {'pair_id': 'cp:1', 'a_slug': 'b', 'b_slug': 'c', 'decision': 'accepted',
                'rationale': 'B provides the claim and C provides the checklist; combining covers the workflow.',
                'evidence_refs': ['a_title:B article', 'b_title:C article'], 'confidence': 'medium'},
               {'pair_id': 'cp:2', 'a_slug': 'a', 'b_slug': 'b', 'decision': 'rejected',
                'rationale': 'no concrete complement', 'evidence_refs': ['x', 'y']}]}
    with open(os.path.join(dd, '_graph', 'complement_decisions.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(dec, f, ensure_ascii=False)
    return root


def build_new_user_vault():
    """Minimal completed vault for generic new-user acceptance (no author P0-P6 meta)."""
    root = fresh('newuser')
    dd = os.path.join(root, '_DD_Reports')
    for d in ('_work', '_data', '_attempts', '_reuse', '_meta', '_tools'):
        os.makedirs(os.path.join(dd, d), exist_ok=True)
    clip = os.path.join(root, 'Inbox', 'new.md')
    os.makedirs(os.path.dirname(clip), exist_ok=True)
    body = "---\ntitle: \"New user demo\"\nsource-url: \"https://mp.weixin.qq.com/s/NewUserDemo\"\n---\n\nDemo body for new-user acceptance. " * 4
    with open(clip, 'w', encoding='utf-8', newline='\n') as f:
        f.write(body)
    slug = 'newuser'
    it = {'slug': slug, 'path': 'Inbox\\new.md', 'dir': 'Inbox', 'kind': 'article',
          'sha256': sha(clip), 'status': 'done', 'dd_version': 'v4', 'body_chars': len(body)}
    counts = {'pending': 0, 'done': 1, 'skipped': 0, 'total': 1, 'pending_articles': 0, 'blocked': 0}
    man = {'schema': 4, 'dd_version': 'v4', 'generated_at': '2026-12-15T00:00:00+08:00',
           'root': root, 'allowed_dirs': ['Inbox', 'MTF', 'OverseasRules', 'ZIXUN'],
           'excluded_dirs': ['X'], 'batch_size': 5, 'counts': counts, 'remaining': 0, 'items': [it]}
    with open(os.path.join(dd, '_manifest.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(man, f, ensure_ascii=False, indent=1)
    with open(os.path.join(dd, '_state.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'counts': counts, 'remaining': 0, 'next_batch': []}, f)
    with open(os.path.join(dd, slug + '.dd.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# 1. 执行摘要\n\nnew-user fixture\n')
    with open(os.path.join(dd, '_data', slug + '.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump({'schema': 4, 'slug': slug, 'sha256': it['sha256'], 'dd_version': 'v4',
                   'axes': {'facts': 'yellow', 'evidence': 'yellow', 'intent': 'yellow'},
                   'claims': [], 'overall': 'yellow'}, f, ensure_ascii=False)
    with open(os.path.join(dd, '_attempts', slug + '.log'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('GATE PASS\n')
    with open(os.path.join(dd, '_reuse', slug + '.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# reuse card\n')
    with open(os.path.join(dd, '_REUSE_INDEX.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# reuse index\n')
    with open(os.path.join(dd, '_WORKFLOW_AUDIT.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# audit\n\n- `manual_review_status`: **pending**\n')
    with open(os.path.join(dd, '_HANDOFF.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# handoff\n\n## AUTO HANDOFF\n')
    sk = os.path.join(root, '_skill')
    os.makedirs(os.path.join(sk, 'scripts'), exist_ok=True)
    ver = (Path(__file__).resolve().parent.parent / 'VERSION').read_text(encoding='utf-8').strip()
    with open(os.path.join(sk, 'VERSION'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(ver + '\n')
    with open(os.path.join(sk, 'CHANGELOG.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# Changelog\n\n## %s - fixture\n' % ver)
    with open(os.path.join(dd, '_tools', 'dummy.py'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# dummy\n')
    return root


def build_teaching_vault():
    """Five synthetic, copyright-clean course/teaching fixtures for Q11 (mechanism tests only)."""
    root = fresh('teaching')
    dd = os.path.join(root, '_DD_Reports')
    os.makedirs(os.path.join(dd, '_reuse', '_specs'), exist_ok=True)
    topics = [
        ('lesson-plan', '课程设计：目标拆解与练习编排', '把课程目标拆成可观察练习与反馈标准。'),
        ('diagnostic', '诊断式教学：先摸底再安排练习', '根据诊断结果决定起点、例题与提示层级。'),
        ('rubric', '课堂评分 Rubric：观察点与判断规则', '从老师示范、常见错误到评分规则。'),
        ('misconception', '纠正常见误解的示范与纠错', '示范正确步骤，列出常见错误与纠偏话术。'),
        ('fade', '逐步放手：从示范到独立完成', '先示范、再陪练、后独立，并定义何时算学会。'),
    ]
    for i, (slug, title, one) in enumerate(topics, 1):
        spec = {
            'schema': 'reuse_spec_v5', 'slug': slug, 'source_sha': 'b' * 64,
            'grade': 'medium', 'one_liner': '教学课程 fixture：' + one,
            'assets': [{
                'asset_id': 'A01', 'kind': 'methodology',
                'title': title, 'summary': one,
                'source_refs': ['L%d-L%d' % (i * 5, i * 5 + 5)],
                'rights': {'rights_class': 'reference_rewrite_only', 'obligations': ['用自己的话重写']},
                'reuse_mode': 'rewrite_reference', 'effort': 'low',
            }, {
                'asset_id': 'A02', 'kind': 'checklist', 'title': '练习与评分检查清单',
                'summary': '列出诊断、练习、评分与逐步放手的检查项。',
                'source_refs': ['L%d-L%d' % (i * 5 + 6, i * 5 + 10)],
                'rights': {'rights_class': 'reference_rewrite_only', 'obligations': ['用自己的话重写']},
                'reuse_mode': 'rewrite_reference', 'effort': 'low',
            }],
            'skill_candidates': [{
                'route': 'A', 'confidence': 'medium', 'suggested_name': 'teaching-' + slug,
                'stages': ['摸底', '示范', '练习', '评分', '放手'], 'status': 'candidate',
                'rationale': '教学机制 fixture（合成材料，非真实课程效果证明）',
            }],
            'graph': {'entities': [{'type': 'Article', 'name': title}], 'relations': []},
        }
        with open(os.path.join(dd, '_reuse', '_specs', slug + '.json'), 'w', encoding='utf-8', newline='\n') as f:
            json.dump(spec, f, ensure_ascii=False, indent=1)
    return root


def build_methodology_vault():
    """Fixture vault for v0.4 methodology contract / evidence / queue / benchmark evals."""
    root = fresh('methodology')
    dd = os.path.join(root, '_DD_Reports')
    for d in ('_meta', '_data', os.path.join('_reuse', '_specs'), os.path.join('_skills', '_evidence'),
              '_methodology', '_graph'):
        os.makedirs(os.path.join(dd, d), exist_ok=True)
    write_clip(root, os.path.join('X', 'XSECRET.md'), 'XSECRET', 'https://x.com/secret',
               'XSECRET methodology body 工时 合规 ' * 20)
    author_map = {
        'hr-handbook': ('Amy的出海用工观察', 'Amy Hwang'),
        'agent-harness-tutorial': ('腾讯技术工程', '腾讯程序员（xiangxxia）'),
    }
    specs = [
        ('hr-handbook', '墨西哥工时合规手册', 'HR 合规 playbook，含核对、算账、签署步骤。',
         [('framework', '工时规则对照', '覆盖正常工时、加班与工资不得降低的规则。'),
          ('checklist', '五步落地清单', '核对、测算、沟通、签署、复核。')],
         [{'route': 'A', 'confidence': 'medium', 'suggested_name': 'hr-playbook',
           'stages': ['核对规则', '测算缺口', '沟通签署'], 'status': 'candidate', 'rationale': '操作步骤齐全'}]),
        ('agent-harness-tutorial', '从零手搓 Agent Harness', '技术教程：流式 SSE、工具调用闭环与会话恢复。',
         [('code_snippet', 'SSE 流式解析', '用事件边界缓冲分片，遇到结束标记停止。'),
          ('framework', '工具调用闭环', '工具调用与工具结果按 id 配对回填。')],
         [{'route': 'A', 'confidence': 'high', 'suggested_name': 'harness-tutorial',
           'stages': ['最小对话', '工具闭环', '会话恢复'], 'status': 'candidate', 'rationale': '可运行教程'}]),
        ('team-ops-playbook', '团队值班 SOP', '团队值班操作手册：交班、升级与复盘。',
         [('checklist', '交班检查清单', '逐项确认未完成事项与告警。')],
         [{'route': 'B', 'confidence': 'medium', 'suggested_name': 'team-ops-sop',
           'stages': ['交班', '升级', '复盘'], 'status': 'candidate', 'rationale': '规范手册'}]),
        ('ai-trend-brief', 'AI 行业趋势观察', '行业观点简讯，无具体操作流程。', [], None),
        ('market-news', '融资快讯', '一条融资资讯，只有金额与估值。', [], None),
        ('opinion-piece', '关于组织变革的随想', '作者个人观点与价值判断。', [], None),
    ]
    for slug, title, one, assets, cands in specs:
        spec = {
            'schema': 'reuse_spec_v5', 'slug': slug, 'source_sha': 'a' * 64,
            'grade': 'medium' if cands else 'low', 'one_liner': one, 'assets': [], 'skill_candidates': [],
            'graph': {'entities': [{'type': 'Article', 'name': title}], 'relations': []},
        }
        if slug in author_map:
            acc, auth = author_map[slug]
            spec['graph']['entities'] += [{'type': 'Account', 'name': acc}, {'type': 'Author', 'name': auth}]
        for i, (kind, atitle, summary) in enumerate(assets, 1):
            spec['assets'].append({
                'asset_id': 'A%02d' % i, 'kind': kind, 'title': atitle, 'summary': summary,
                'source_refs': ['L%d-L%d' % (i * 10, i * 10 + 10)],
                'rights': {'rights_class': 'reference_rewrite_only', 'obligations': ['用自己的话重写']},
                'reuse_mode': 'rewrite_reference', 'effort': 'medium',
            })
        if cands:
            spec['skill_candidates'] = cands
        else:
            spec['skill_candidates'] = [{
                'route': 'C', 'confidence': 'low', 'suggested_name': slug + '-concept',
                'stages': ['观察'], 'status': 'candidate', 'rationale': '概念/观点，暂不做 Skill'}]
        with open(os.path.join(dd, '_reuse', '_specs', slug + '.json'), 'w', encoding='utf-8', newline='\n') as f:
            json.dump(spec, f, ensure_ascii=False, indent=1)
    return root
