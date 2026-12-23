# -*- coding: utf-8 -*-
"""Shared helpers for the wechat-clipping-dd pipeline. Standard library only."""
import json, os, re, sys, datetime, urllib.parse, shutil
from pathlib import Path


def find_node():
    """Locate node on PATH or common install paths (Windows/macOS/Linux)."""
    exe = shutil.which("node")
    if exe:
        return exe
    candidates = []
    if os.name == "nt":
        candidates += [r"C:\Program Files\nodejs\node.exe", r"C:\Program Files (x86)\nodejs\node.exe"]
        la = os.environ.get("LOCALAPPDATA")
        if la:
            candidates.append(os.path.join(la, "Programs", "nodejs", "node.exe"))
    else:
        candidates += ["/usr/local/bin/node", "/usr/bin/node", "/opt/homebrew/bin/node"]
    for c in candidates:
        if os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None

ALLOWED = ["Inbox", "MTF", "OverseasRules", "ZIXUN"]
EXCLUDED = {"x"}
SECTION_HEADERS = [
    "# 1. 执行摘要", "# 2. 归档与覆盖状态", "# 3. 声明级裁决表",
    "# 4. 交叉验证矩阵", "# 5. 账号与传播评估", "# 6. 待补证清单", "# 7. 自检评分",
]


def resolve_root(arg=None):
    if arg:
        return Path(arg).resolve()
    if os.environ.get("DD_ROOT"):
        return Path(os.environ["DD_ROOT"]).resolve()
    return Path.cwd().resolve()


def dd_dir(root):
    return Path(root) / "_DD_Reports"


def load_json(p, default=None):
    p = Path(p)
    if not p.exists():
        return default
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def dump_json(p, obj):
    """Atomic JSON write with Windows lock retry (WinError 5/32)."""
    import time
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, indent=1) + "\n"
    tmp = p.with_name(p.name + ".tmp.%d" % os.getpid())
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    last = None
    for delay in (0, 0.2, 0.5, 1.0, 2.0):
        if delay:
            time.sleep(delay)
        try:
            os.replace(tmp, p)
            return
        except OSError as e:  # WinError 5/32 and transient AV/indexer locks
            last = e
    try:
        os.unlink(tmp)
    except OSError:
        pass
    raise last


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def load_manifest(root):
    m = load_json(dd_dir(root) / "_manifest.json")
    if not m:
        sys.exit("no manifest at %s; run dd_pipeline.py triage first" % (dd_dir(root) / "_manifest.json"))
    return m


def source_items(man):
    return [it for it in man["items"] if it.get("status") != "skipped"]


def read_source(root, item):
    parts = str(item["path"]).split("\\")
    if parts[0].lower() in EXCLUDED:
        raise RuntimeError("refusing to read excluded path: " + item["path"])
    if parts[0] not in ALLOWED and len(parts) > 1:
        raise RuntimeError("path outside allowed dirs: " + item["path"])
    return (Path(root) / item["path"]).read_text(encoding="utf-8", errors="replace")


def clean_body(md):
    """Strip frontmatter, wiki links, images, tags, URLs and punctuation for similarity."""
    b = re.sub(r"(?s)^---.*?---", "", md)
    b = re.sub(r"\[\[[^\]]*\]\]", "", b)
    b = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", b)
    b = re.sub(r"<[^>]+>", "", b)
    b = re.sub(r"https?://\S+", "", b)
    return re.sub(r"[\s#*>`\-_\[\]()（）|:：,，.。!！?？\"“”'‘’、；;]", "", b)


def source_urls(md):
    """Identity URLs of the clipping itself (not links merely referenced in the body).

    Priority: frontmatter source-url/source/url -> trailing 原文链接 -> first WeChat URL.
    Shared reference links in the body must never make two different articles look
    like duplicates, so body URLs are only used as a last resort.
    """
    out = []
    for key in ("source-url", "source", "url"):
        m = re.search(r'(?m)^\s*"%s"?\s*:\s*"?(https?://[^"\s]+)' % re.escape(key), md)
        if m: out.append(m.group(1).strip())
    m = re.search(r'原文链接\]\((https?://[^)]+)\)', md)
    if m: out.append(m.group(1).strip())
    if not out:
        m = re.search(r'https?://mp\.weixin\.qq\.com/[^\s\)\]"\'<>]+', md)
        if m: out.append(m.group(0))
        m = re.search(r'https?://(?:www\.)?x\.com/[A-Za-z0-9_]+/status/\d+', md)
        if m: out.append(m.group(0))
    seen, res = set(), []
    for u in out:
        if u not in seen:
            seen.add(u); res.append(u)
    return res


def canon_url(u):
    if not u: return ""
    u = u.strip()
    m = re.search(r'https?://(?:www\.)?x\.com/([^/]+)/status/(\d+)', u)
    if m: return "x:%s/%s" % (m.group(1).lower(), m.group(2))
    m = re.search(r'https?://mp\.weixin\.qq\.com/s/([A-Za-z0-9_\-]+)', u)
    if m: return "wechat:s/" + m.group(1)
    if "mp.weixin.qq.com" in u:
        q = dict(re.findall(r"[?&](__biz|mid|idx|sn)=([^&#]+)", u))
        if q.get("__biz") and q.get("mid") and q.get("idx"):
            return "wechat:%s:%s:%s:%s" % (q.get("__biz"), q.get("mid"), q.get("idx"), q.get("sn", ""))
    try:
        p = urllib.parse.urlparse(u)
    except Exception:
        return u.lower()
    host = (p.netloc or "").lower().replace("www.", "")
    path = (p.path or "").rstrip("/").lower()
    keep = [(k, v) for k, v in urllib.parse.parse_qsl(p.query)
            if k.lower() not in ("utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "spm", "from", "isappinstalled", "share_token")]
    query = urllib.parse.urlencode(sorted(keep))
    return "%s%s%s" % (host, path, ("?" + query) if query else "")


def sha256_file(p):
    import hashlib
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
