#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
dd_pipeline.py - resumable bulk due-diligence pipeline for Obsidian clippings.

Scope :  (Inbox, MTF, OverseasRules, ZIXUN, root *.md)
Exclude: \\X   (hard-pruned in every walker, never read)

Subcommands
  triage            scan allowed dirs, parse frontmatter, hash, score risk, write manifest
  next [--n 5]      list next batch of pending items (risk desc)
  prepare <slug>    build workpack (_work/<slug>.work.json), start attempt log, status=processing
  probe <slug>      probe every external link (direct HTTP + Wayback CDX), cache bodies
  gate <slug>       quality gate; on pass mark done + dd_version
  status            print queue counts
  checkpoint        write _state.json snapshot of progress
  summary           per-batch summary table

Design rules
  * original clippings are read-only; sha256 captured at triage and re-checked at gate
  * no network bypass of captcha/login; such pages are recorded as needs_manual_browser
  * metrics in _data/*.json are recomputed from the claims ledger by `gate`
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path
from urllib.parse import quote, urlparse

import requests
import yaml

ROOT = Path(os.environ.get("DD_ROOT") or Path.cwd())
DD = ROOT / "_DD_Reports"
MANIFEST = DD / "_manifest.json"
STATE = DD / "_state.json"
CACHE = DD / "_cache"
WORK = DD / "_work"
ALLOWED = ["Inbox", "MTF", "OverseasRules", "ZIXUN"]
EXCLUDED = {"x"}  # lower-case compare on path parts
VERSION = "v4"
BATCH_SIZE = int(os.environ.get("BATCH_SIZE", "5"))
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
NOW = lambda: dt.datetime.now().astimezone().isoformat(timespec="seconds")

ASSET_HOSTS = ("pbs.twimg.com", "mmbiz.qpic.cn", "mmbiz.qlogo.cn", "res.wx.qq.com",
               "cdn.nlark.com", "picx.zhimg.com", "images.unsplash.com")
ILLEGAL = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
URL_RE = re.compile(r'https?://[^\s\)\]\>"\'<`*]+')
WX_BLOCK_PAT = ("环境异常", "完成验证", "去验证", "验证码", "安全验证", "访问过于频繁",
                "内容已被删除", "该内容已被发布者删除", "参数错误")


# ---------------------------------------------------------------- helpers
def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_rel(p: Path) -> str:
    return str(p.relative_to(ROOT)).replace("/", "\\")


def sanitize(name: str, maxlen: int = 120) -> str:
    name = ILLEGAL.sub("_", name).strip().strip(".")
    name = re.sub(r"\s+", " ", name)
    if len(name) > maxlen:
        name = name[:maxlen].rstrip(" .") + "-" + hashlib.sha1(name.encode()).hexdigest()[:8]
    return name or "untitled"


def now() -> str:
    return NOW()


def load_json(p: Path, default=None):
    if not p.exists():
        return default
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def dump_json(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, p)


def rel_to_root(p: Path) -> Path:
    return p.resolve().relative_to(ROOT.resolve())


# ---------------------------------------------------------------- scanning
def is_excluded(path: Path) -> bool:
    try:
        rel = rel_to_root(path)
    except ValueError:
        return True
    return any(part.lower() in EXCLUDED for part in rel.parts[:-1])


def walk_allowed():
    """Yield .md files in allowed dirs, hard-pruning X and _DD_Reports."""
    yielded = []
    for name in ALLOWED:
        base = ROOT / name
        if not base.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dp = Path(dirpath)
            keep = []
            for d in dirnames:
                low = d.lower()
                if low in EXCLUDED or low in {"_dd_reports", "_cache", "_work", ".git"}:
                    continue
                child = dp / d
                if is_excluded(child):
                    continue
                keep.append(d)
            dirnames[:] = keep
            for fn in filenames:
                if fn.lower().endswith(".md"):
                    fp = dp / fn
                    if not is_excluded(fp):
                        yielded.append(fp)
    for fp in sorted(ROOT.glob("*.md")):
        if not is_excluded(fp):
            yielded.append(fp)
    return sorted(set(yielded), key=lambda p: safe_rel(p).lower())


# ---------------------------------------------------------------- frontmatter
def split_frontmatter(text: str):
    if text.startswith("\ufeff"):
        text = text.lstrip("\ufeff")
    if not text.startswith("---"):
        return None, text
    m = re.match(r"^---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)", text, re.S)
    if not m:
        return None, text
    raw = m.group(1)
    body = text[m.end():]
    try:
        data = yaml.safe_load(raw)
        if not isinstance(data, dict):
            data = {"_raw": raw, "_parse_error": "not a mapping"}
    except Exception as e:  # noqa: BLE001
        data = {"_raw": raw, "_parse_error": str(e)}
    return data, body


def first_str(v):
    if v is None:
        return ""
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list):
        for x in v:
            s = first_str(x)
            if s:
                return s
        return ""
    s = str(v).strip()
    if s.startswith("["):
        try:
            arr = json.loads(s)
            return first_str(arr)
        except Exception:  # noqa: BLE001
            pass
    return s


def normalize_title(fm: dict, stem: str) -> tuple[str, list]:
    raw = fm.get("title")
    candidates = []
    if isinstance(raw, list):
        candidates = [str(x) for x in raw]
    elif isinstance(raw, str) and raw.strip().startswith("["):
        try:
            arr = json.loads(raw)
            if isinstance(arr, list):
                candidates = [str(x) for x in arr]
        except Exception:  # noqa: BLE001
            candidates = [raw]
    elif raw:
        candidates = [str(raw)]
    clean = [re.sub(r"\s+", " ", c).strip() for c in candidates]
    clean = [c for c in clean if c and c not in {"", "Trending now"}]
    title = clean[0] if clean else stem
    return title, clean


def normalize_date(v):
    s = first_str(v)
    return s


# ---------------------------------------------------------------- links
def clean_url(u: str) -> str:
    u = html.unescape(u).strip()
    u = u.rstrip(".,;:!?，。；：！？、）)]}>\"'")
    return u


def extract_links(text: str) -> list[str]:
    out, seen = [], set()
    for m in URL_RE.finditer(text):
        u = clean_url(m.group(0))
        if not u.startswith("http"):
            continue
        if "www.w3.org/" in u or u in seen:
            continue
        seen.add(u)
        out.append(u)
    return out


def host_of(u: str) -> str:
    try:
        return (urlparse(u).hostname or "").lower()
    except Exception:  # noqa: BLE001
        return ""


def classify_link(u: str) -> str:
    h = host_of(u)
    if "mp.weixin.qq.com" in h:
        return "wechat"
    if h in {"x.com", "twitter.com"} or h.endswith(".x.com"):
        return "x"
    if h in ASSET_HOSTS or "qpic.cn" in h or "twimg.com" in h:
        return "asset"
    if "arxiv.org" in h:
        return "arxiv"
    if h in {"github.com", "raw.githubusercontent.com"} or h.endswith(".github.com"):
        return "github"
    if "doi.org" in h:
        return "doi"
    if "web.archive.org" in h or "archive.today" in h or "archive.ph" in h:
        return "archive"
    return "web"


def meaningful_links(links: list[str]) -> list[str]:
    return [u for u in links if classify_link(u) not in {"asset"}]


# ---------------------------------------------------------------- triage
SUPERLATIVE = re.compile(r"首次|首个|唯一|最大|最强|最全|最狠|彻底|颠覆|震惊|重磅|揭秘|内幕|"
                         r"崩了|崩盘|死了|塌了|危机|骗局|割韭菜|灭顶|血洗|封杀|失控")
COMMERCIAL = re.compile(r"扫码|加微信|课程|训练营|优惠|限时|购买|下单|报名|咨询|合作|"
                        r"私域|社群|会员|付费|订阅|直播|领资料|白皮书下载")
SENSITIVE_DOMAIN = re.compile(r"医疗|医生|药|癌|治疗|手术|疫苗|健康|减肥|血糖|血压|"
                              r"股票|基金|理财|投资|房价|楼市|比特币|加密货币|"
                              r"裁员|失业|移民|签证|法律|诉讼|合规")
NUM_RE = re.compile(r"(?<![\w.])\d[\d,.]*\s*(?:%|％|倍|亿|万|千|pp|个百分点|人|家|篇|项|年|月|日)")


def triage_one(fp: Path) -> dict:
    raw = fp.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    text = raw.decode("utf-8", errors="replace")
    fm, body = split_frontmatter(text)
    fm = fm or {}
    stem = fp.stem
    title, title_parts = normalize_title(fm, stem)
    src = first_str(fm.get("source-url") or fm.get("source") or fm.get("url"))
    author = first_str(fm.get("author"))
    site = first_str(fm.get("site"))
    published = normalize_date(fm.get("published-date") or fm.get("published") or fm.get("created"))
    clipped = normalize_date(fm.get("clipped-on"))
    tags = fm.get("tags")
    if isinstance(tags, str):
        tags = [tags]
    tags = tags if isinstance(tags, list) else []

    links = extract_links(text)
    mlinks = meaningful_links(links)
    platform = "none"
    if src:
        platform = classify_link(src)
        if platform not in {"wechat", "x", "arxiv", "github", "doi", "web"}:
            platform = "web"
    if platform == "none":
        for u in mlinks:
            c = classify_link(u)
            if c != "asset":
                platform = c if c in {"wechat", "x"} else "web"
                break

    rel = safe_rel(fp)
    low = rel.lower()
    kind = "article"
    if "\\inbox\\output\\" in low or low.startswith("inbox\\output\\"):
        kind = "derived_artifact"
    elif ".workbuddy" in low:
        kind = "worklog"
    elif fp.parent == ROOT:
        kind = "root_note"
    elif "\\.trash" in low:
        kind = "trash"
    if kind == "article":
        if len(mlinks) >= 100 and len(body) > 50000:
            kind = "link_directory"
        elif not fm and not src and len(mlinks) == 0:
            kind = "note_snippet"

    body_len = len(body.strip())
    numeric = len(NUM_RE.findall(body))
    pct = body.count("%") + body.count("％")
    imgs = len(re.findall(r"!\[\[.*?\]\]|!\[.*?\]\(.*?\)", body))
    tables = len(re.findall(r"^\s*\|.*\|\s*$", body, re.M))
    heads = len(re.findall(r"^#{1,6}\s", body, re.M))

    score, reasons = 0, []
    def add(n, why):
        nonlocal score
        score += n
        reasons.append(f"{why}(+{n})")

    if kind == "derived_artifact":
        add(5, "derived-output")
    elif kind == "worklog" or kind == "root_note":
        add(10, "non-article")
    if not fm:
        add(25, "no-frontmatter")
    else:
        if not author:
            add(4, "no-author")
        if not site:
            add(3, "no-site")
        if not published:
            add(3, "no-published")
    if platform == "none":
        add(12, "no-source-url")
    elif platform == "x":
        add(2, "x-source")
    if len(mlinks) == 0:
        add(14, "zero-external-links")
    elif len(mlinks) == 1:
        add(4, "single-external-link")
    if numeric >= 15:
        add(12, "high-numeric-density")
    elif numeric >= 7:
        add(8, "medium-numeric-density")
    elif numeric >= 3:
        add(4, "low-numeric-density")
    sup = len(set(SUPERLATIVE.findall(title + "\n" + body[:3000])))
    if sup:
        add(min(16, 4 * sup), "superlative/emotion")
    com = len(set(COMMERCIAL.findall(body)))
    if com >= 4:
        add(12, "commercial-funnel")
    elif com >= 2:
        add(6, "commercial-signal")
    if SENSITIVE_DOMAIN.search(title):
        add(8, "sensitive-domain")
    if body_len < 600:
        add(8, "thin-content")
    elif body_len < 1500:
        add(3, "short-content")
    if imgs >= 8 and body_len < 2500:
        add(6, "image-heavy-low-text")
    if "arxiv.org" in text or "doi.org" in text:
        add(6, "checkable-paper-link")
    if tables >= 3:
        add(4, "tables-present")
    if title_parts and len(title_parts) > 3:
        add(3, "title-is-section-list")
    score = max(0, min(100, score))

    slug = sanitize(stem)
    return {
        "slug": slug,
        "path": rel,
        "dir": rel.split("\\")[0] if "\\" in rel else ".",
        "kind": kind,
        "bytes": len(raw),
        "mtime": dt.datetime.fromtimestamp(fp.stat().st_mtime).astimezone().isoformat(timespec="seconds"),
        "sha256": sha,
        "title": title,
        "title_parts": title_parts[:12],
        "source_url": src,
        "author": author,
        "site": site,
        "published": published,
        "clipped_on": clipped,
        "tags": [str(t) for t in tags],
        "frontmatter": {k: (v if isinstance(v, (str, int, float, bool, list, dict, type(None))) else str(v))
                        for k, v in fm.items() if not str(k).startswith("_")},
        "frontmatter_parse_error": fm.get("_parse_error"),
        "platform": platform,
        "links": mlinks,
        "link_count": len(mlinks),
        "body_chars": body_len,
        "numeric_signals": numeric,
        "percent_signals": pct,
        "images": imgs,
        "tables": tables,
        "headings": heads,
        "risk": {"score": score, "reasons": reasons},
        "status": "pending",
        "dd_version": None,
        "attempts": 0,
        "blocked_reason": None,
        "report": None,
        "data": None,
        "log": None,
        "stale_report": False,
        "notes": [],
    }


def cmd_triage(args):
    files = walk_allowed()
    old = load_json(MANIFEST, {"items": []})
    old_by_path = {it["path"]: it for it in old.get("items", [])}
    items, seen_slugs = [], {}
    adopted, requeued = 0, 0
    new_paths = [safe_rel(fp) for fp in files if safe_rel(fp) not in old_by_path]
    removed_paths = [p for p in old_by_path if p not in {safe_rel(fp) for fp in files}]
    changed_paths = []
    for fp in files:
        it = triage_one(fp)
        slug = it["slug"]
        if slug in seen_slugs:
            slug = sanitize(slug[:96] + "-" + hashlib.sha1(it["path"].encode()).hexdigest()[:8])
            it["slug"] = slug
        seen_slugs[slug] = it["path"]
        prev = old_by_path.get(it["path"])
        if prev:
            # keep progress only when the source file itself is unchanged
            if prev.get("sha256") == it["sha256"] and prev.get("status") in {"done", "blocked", "processing", "pending", "skipped"}:
                for k in ("status", "dd_version", "attempts", "blocked_reason", "report",
                          "data", "log", "stale_report", "notes", "workpack", "finished_at",
                          "duplicate_of", "dedup", "unique_source", "count_as_unique",
                          "dedup_canonical", "duplicates", "skip_reason"):
                    if k in prev:
                        it[k] = prev[k]
            elif prev.get("sha256") != it["sha256"]:
                it["notes"] = ["source-changed-since-last-triage"]
                changed_paths.append(it["path"])
        # adopt legacy .dd.md without version marker -> stale, requeue
        legacy = DD / f"{slug}.dd.md"
        if legacy.exists() and it["status"] != "done":
            it["stale_report"] = True
            it["report"] = str(legacy.relative_to(ROOT))
            old_data = DD / "_data" / f"{slug}.json"
            if old_data.exists():
                it["data"] = str(old_data.relative_to(ROOT))
            it["notes"] = sorted(set(it["notes"] + ["legacy-report-requeued"]))
            requeued += 1
        if it["status"] == "done":
            adopted += 1
            it["report"] = it.get("report") or str((DD / f"{slug}.dd.md").relative_to(ROOT))
            it["data"] = it.get("data") or str((DD / "_data" / f"{slug}.json").relative_to(ROOT))
            it["log"] = it.get("log") or str((DD / "_attempts" / f"{slug}.log").relative_to(ROOT))
        items.append(it)

    # derived artifacts / non-articles stay in manifest but out of the deep queue
    for it in items:
        if it["kind"] in {"derived_artifact", "worklog", "root_note", "link_directory", "note_snippet", "trash"} and it["status"] == "pending":
            it["status"] = "skipped"
            it["blocked_reason"] = f"out_of_scope:{it['kind']}"
            it["notes"] = sorted(set(it["notes"] + ["not-a-source-clipping"]))
    counts = {}
    for it in items:
        counts[it["status"]] = counts.get(it["status"], 0) + 1
    counts["total"] = len(items)
    counts["pending_articles"] = sum(1 for it in items if it["status"] == "pending")
    counts["done"] = sum(1 for it in items if it["status"] == "done")
    counts["blocked"] = sum(1 for it in items if it["status"] == "blocked")
    counts["skipped"] = sum(1 for it in items if it["status"] == "skipped")
    generated_at = now()
    ordered_items = sorted(items, key=lambda x: (-x["risk"]["score"], x["path"].lower()))
    if (old and old.get("schema") == 4 and old.get("dd_version") == VERSION
            and old.get("items") == ordered_items and old.get("counts") == counts):
        # Zero-diff triage is byte-idempotent: keep generated_at so handoff snapshot and
        # baseline fingerprint do not drift on repeated verification runs.
        generated_at = old.get("generated_at") or generated_at
    man = {
        "schema": 4,
        "dd_version": VERSION,
        "generated_at": generated_at,
        "root": str(ROOT),
        "allowed_dirs": ALLOWED,
        "excluded_dirs": ["X"],
        "batch_size": BATCH_SIZE,
        "counts": counts,
        "remaining": counts["pending_articles"],
        "items": ordered_items,
    }
    dump_json(MANIFEST, man)
    diff = {"generated_at": now(), "total_files": len(files), "new": new_paths,
            "changed": sorted(set(changed_paths)), "removed": removed_paths}
    dump_json(WORK / "triage_diff.json", diff)
    print(json.dumps(counts, ensure_ascii=False, indent=2))
    print(f"manifest -> {MANIFEST}  (requeued legacy: {requeued}, adopted done: {adopted})")
    if getattr(args, "diff", False):
        print(f"triage diff: new={len(new_paths)} changed={len(changed_paths)} removed={len(removed_paths)}")
        for k in ("new", "changed", "removed"):
            for p in diff[k][:20]:
                print(f"  {k:>7}  {p}")


# ---------------------------------------------------------------- queue
def cmd_next(args):
    man = load_json(MANIFEST)
    if not man:
        sys.exit("no manifest; run triage first")
    pend = [it for it in man["items"] if it["status"] == "pending"]
    pend.sort(key=lambda x: (-x["risk"]["score"], x["path"].lower()))
    batch = pend[: args.n]
    for it in batch:
        print(f'{it["risk"]["score"]:>3}  {it["slug"]}')
    print(f"-- pending={len(pend)} showing={len(batch)} batch_size={BATCH_SIZE}")
    return batch


def find_item(slug: str) -> dict:
    man = load_json(MANIFEST)
    if not man:
        sys.exit("no manifest")
    for it in man["items"]:
        if it["slug"] == slug:
            return it
    sys.exit(f"slug not found: {slug}")


def save_item(item: dict) -> None:
    man = load_json(MANIFEST)
    for i, it in enumerate(man["items"]):
        if it["slug"] == item["slug"]:
            man["items"][i] = item
            break
    counts = {}
    for it in man["items"]:
        counts[it["status"]] = counts.get(it["status"], 0) + 1
    counts["total"] = len(man["items"])
    counts["pending_articles"] = sum(1 for it in man["items"] if it["status"] == "pending")
    counts["done"] = sum(1 for it in man["items"] if it["status"] == "done")
    counts["blocked"] = sum(1 for it in man["items"] if it["status"] == "blocked")
    counts["skipped"] = sum(1 for it in man["items"] if it["status"] == "skipped")
    man["counts"] = counts
    man["remaining"] = counts["pending_articles"]
    man["generated_at"] = now()
    dump_json(MANIFEST, man)


def ensure_paths(slug: str) -> dict:
    DD.mkdir(exist_ok=True)
    (DD / "_data").mkdir(exist_ok=True)
    (DD / "_attempts").mkdir(exist_ok=True)
    (DD / "_work").mkdir(exist_ok=True)
    CACHE.mkdir(exist_ok=True)
    return {
        "report": DD / f"{slug}.dd.md",
        "data": DD / "_data" / f"{slug}.json",
        "log": DD / "_attempts" / f"{slug}.log",
        "work": DD / "_work" / f"{slug}.work.json",
    }


def log_line(logp: Path, tag: str, msg: str) -> None:
    logp.parent.mkdir(parents=True, exist_ok=True)
    with open(logp, "a", encoding="utf-8", newline="\n") as f:
        f.write(f"[{now()}] {tag} {msg}\n")


# ---------------------------------------------------------------- prepare
def strip_md(text: str) -> str:
    text = re.sub(r"!\[\[.*?\]\]", " ", text)
    text = re.sub(r"!\[.*?\]\(.*?\)", " ", text)
    text = re.sub(r"\[(.*?)\]\(.*?\)", r"\1", text)
    text = re.sub(r"[#>*_`~]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[。！？!?；;])\s*|\n{2,}", text)
    return [p.strip() for p in parts if p.strip()]


def cmd_prepare(args):
    it = find_item(args.slug)
    p = ensure_paths(it["slug"])
    src = ROOT / it["path"]
    if not src.exists():
        sys.exit(f"source missing: {src}")
    sha_now = sha256_file(src)
    if sha_now != it["sha256"]:
        sys.exit(f"source changed since triage: {it['path']} (rerun triage)")
    text = src.read_text(encoding="utf-8", errors="replace")
    fm, body = split_frontmatter(text)
    plain = strip_md(body)
    sents = split_sentences(plain)
    cand = []
    for i, s in enumerate(sents):
        if len(s) < 12:
            continue
        hit = bool(NUM_RE.search(s)) or bool(re.search(r"据|报告|研究|数据显示|调查|论文|白皮书|官方", s))
        if hit:
            cand.append({"idx": i, "text": s[:500]})
    cand = cand[:80]
    work = {
        "slug": it["slug"], "path": it["path"], "sha256": it["sha256"],
        "title": it["title"], "frontmatter": it["frontmatter"],
        "link_count": it["link_count"], "links": it["links"],
        "platform": it["platform"], "risk": it["risk"],
        "body_chars": len(body), "plain_chars": len(plain),
        "claim_candidates": cand,
        "headings": re.findall(r"^#{1,6}\s+(.+)$", body, re.M)[:40],
        "images": it["images"], "tables": it["tables"],
        "prepared_at": now(),
    }
    dump_json(p["work"], work)
    it["status"] = "processing"
    it["attempts"] = int(it.get("attempts") or 0) + 1
    it["blocked_reason"] = None
    it["report"] = str(p["report"].relative_to(ROOT))
    it["data"] = str(p["data"].relative_to(ROOT))
    it["log"] = str(p["log"].relative_to(ROOT))
    it["workpack"] = str(p["work"].relative_to(ROOT))
    save_item(it)
    log_line(p["log"], "PREPARE", f"slug={it['slug']} sha256={it['sha256']} attempt={it['attempts']}")
    log_line(p["log"], "CAPABILITY",
             "python=3.11 requests=2.32.3 yaml=6.0.3 direct_http=enabled wayback_cdx=enabled "
             "browser_automation=not_used captcha_bypass=forbidden")
    print(json.dumps({"workpack": str(p["work"]), "claim_candidates": len(cand),
                      "links": len(it["links"])}, ensure_ascii=False, indent=2))


# ---------------------------------------------------------------- probing
class Probe:
    def __init__(self, logp: Path):
        self.logp = logp
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"})

    def fetch(self, url: str, timeout: int = 25):
        t0 = time.time()
        rec = {"url": url, "accessed_at": now(), "http": None, "status": "error",
               "final": None, "bytes": 0, "content_type": "", "title": "",
               "blocked": False, "error": None, "elapsed_ms": 0, "cache": None,
               "basis": "live"}
        try:
            r = self.session.get(url, timeout=timeout, allow_redirects=True, stream=True)
            body = b""
            for chunk in r.iter_content(65536):
                body += chunk
                if len(body) > 3_000_000:
                    break
            r._content = body
            rec["http"] = r.status_code
            rec["final"] = r.url
            rec["bytes"] = len(body)
            rec["content_type"] = r.headers.get("content-type", "")
            rec["elapsed_ms"] = int((time.time() - t0) * 1000)
            text = body.decode(r.encoding or "utf-8", errors="replace")
            m = re.search(r"<title[^>]*>(.*?)</title>", text, re.S | re.I)
            rec["title"] = html.unescape(re.sub(r"\s+", " ", m.group(1))).strip()[:300] if m else ""
            if r.status_code == 200:
                low = text[:300000]
                if any(p in low for p in WX_BLOCK_PAT):
                    rec["status"] = "needs_manual_browser"
                    rec["blocked"] = True
                else:
                    rec["status"] = "ok"
            elif r.status_code in (401, 403, 429):
                rec["status"] = "access_blocked" if r.status_code != 429 else "throttled"
            elif r.status_code == 404:
                rec["status"] = "not_found"
            else:
                rec["status"] = f"http_{r.status_code}"
            h = hashlib.sha1(url.encode()).hexdigest()[:16]
            CachePath = CACHE / f"{h}.txt"
            CachePath.write_text(text[:3_500_000], encoding="utf-8", errors="replace")
            rec["cache"] = str(CachePath.relative_to(ROOT))
        except requests.exceptions.Timeout:
            rec["status"] = "timeout"
            rec["error"] = "timeout"
        except requests.exceptions.SSLError as e:
            rec["status"] = "tls_error"
            rec["error"] = str(e)[:200]
        except requests.exceptions.ConnectionError as e:
            rec["status"] = "dns_or_conn"
            rec["error"] = str(e)[:200]
        except Exception as e:  # noqa: BLE001
            rec["status"] = "error"
            rec["error"] = f"{type(e).__name__}: {str(e)[:200]}"
        rec["elapsed_ms"] = rec["elapsed_ms"] or int((time.time() - t0) * 1000)
        return rec

    def wayback(self, url: str):
        api = ("https://web.archive.org/cdx/search/cdx?url=" + quote(url, safe="") +
               "&output=json&limit=6&filter=statuscode:200&collapse=digest")
        rec = {"url": api, "target": url, "accessed_at": now(), "status": "error",
               "http": None, "snapshots": 0, "first": None, "last": None, "error": None}
        try:
            r = self.session.get(api, timeout=30)
            rec["http"] = r.status_code
            if r.status_code == 200:
                data = r.json() if r.text.strip() else []
                rows = data[1:] if data and isinstance(data, list) else []
                rec["snapshots"] = len(rows)
                if rows:
                    rec["first"] = rows[0][1]
                    rec["last"] = rows[-1][1]
                rec["status"] = "ok"
            elif r.status_code == 429:
                rec["status"] = "throttled"
            else:
                rec["status"] = f"http_{r.status_code}"
        except Exception as e:  # noqa: BLE001
            rec["error"] = f"{type(e).__name__}: {str(e)[:200]}"
        return rec


def cmd_probe(args):
    it = find_item(args.slug)
    p = ensure_paths(it["slug"])
    links = it["links"]
    probe = Probe(p["log"])
    results = []
    for u in links:
        rec = probe.fetch(u)
        rec["wayback"] = probe.wayback(u)
        results.append(rec)
        log_line(p["log"], "PROBE",
                 f"GET {u} -> {rec['status']} http={rec['http']} bytes={rec['bytes']} "
                 f"final={rec['final']} title={rec['title'][:80]!r} err={rec['error']}")
        log_line(p["log"], "WAYBACK",
                 f"CDX {u} -> {rec['wayback']['status']} http={rec['wayback']['http']} "
                 f"snapshots={rec['wayback']['snapshots']} first={rec['wayback']['first']} "
                 f"last={rec['wayback']['last']} err={rec['wayback']['error']}")
        time.sleep(0.3)
    out = {"slug": it["slug"], "probed_at": now(), "results": results}
    dump_json(WORK / f"{it['slug']}.probe.json", out)
    ok = sum(1 for r in results if r["status"] == "ok")
    blocked = sum(1 for r in results if r["status"] == "needs_manual_browser")
    print(json.dumps({"probed": len(results), "ok": ok, "needs_manual_browser": blocked,
                      "statuses": {s: sum(1 for r in results if r["status"] == s)
                                   for s in sorted({r["status"] for r in results})}},
                     ensure_ascii=False, indent=2))


# ---------------------------------------------------------------- extract
def html_to_text(fragment: str) -> str:
    fragment = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", fragment)
    fragment = re.sub(r"(?i)<br\s*/?>", "\n", fragment)
    fragment = re.sub(r"(?i)</(p|div|li|h[1-6]|tr|section)>", "\n", fragment)
    fragment = re.sub(r"(?s)<[^>]+>", " ", fragment)
    fragment = html.unescape(fragment)
    fragment = re.sub(r"[ \t\u00a0]+", " ", fragment)
    fragment = re.sub(r"\n\s*\n+", "\n\n", fragment)
    return fragment.strip()


def div_by_id(html_text: str, div_id: str) -> str:
    m = re.search(r'<div[^>]*id="%s"[^>]*>' % re.escape(div_id), html_text)
    if not m:
        return ""
    start = m.end()
    depth = 1
    pos = start
    token = re.compile(r"<div\b|</div>", re.I)
    while depth > 0:
        t = token.search(html_text, pos)
        if not t:
            break
        depth += 1 if t.group(0).lower().startswith("<div") else -1
        pos = t.end()
    return html_text[start:pos]


def parse_wechat(html_text: str) -> dict:
    def meta(prop=None, name=None):
        if prop:
            m = re.search(r'<meta[^>]+property="%s"[^>]+content="([^"]*)"' % re.escape(prop), html_text)
        else:
            m = re.search(r'<meta[^>]+name="%s"[^>]+content="([^"]*)"' % re.escape(name), html_text)
        return html.unescape(m.group(1)).strip() if m else ""

    title = meta(prop="og:title") or meta(prop="twitter:title")
    if not title:
        m = re.search(r'id="activity-name"[^>]*>(.*?)</', html_text, re.S)
        title = html_to_text(m.group(1)) if m else ""
    account = ""
    m = re.search(r'id="js_name"[^>]*>(.*?)</(?:a|span)>', html_text, re.S)
    if m:
        account = html_to_text(m.group(1))
    if not account:
        m = re.search(r'var nickname = "(.*?)"', html_text)
        account = html.unescape(m.group(1)) if m else ""
    author = ""
    m = re.search(r'id="js_author_name"[^>]*>(.*?)</', html_text, re.S)
    if m:
        author = html_to_text(m.group(1))
    if not author:
        author = meta(name="author")
    ct = ""
    m = (re.search(r"create_time:\s*'(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2})'", html_text)
         or re.search(r'var ct = "(\d{10})"', html_text)
         or re.search(r"var createTime = '(\d{10})'", html_text))
    if m:
        v = m.group(1)
        ct = v if "-" in v else dt.datetime.fromtimestamp(int(v)).astimezone().isoformat(timespec="seconds")
    desc = meta(name="description") or meta(prop="og:description")
    content = div_by_id(html_text, "js_content")
    text = html_to_text(content)
    deleted = any(k in html_text for k in ("该内容已被发布者删除", "此内容因违规无法查看", "该公众号已迁移"))
    return {"title": title, "account": account, "author": author, "published": ct,
            "description": desc, "text": text, "text_chars": len(text),
            "images": len(re.findall(r"<img\b", content, re.I)), "deleted": deleted,
            "content_found": bool(text)}


def cmd_extract(args):
    it = find_item(args.slug)
    p = ensure_paths(it["slug"])
    probe_file = WORK / f"{it['slug']}.probe.json"
    if not probe_file.exists():
        sys.exit("no probe file; run probe first")
    probes = load_json(probe_file, {"results": []})["results"]
    best = next((r for r in probes if r.get("cache") and r.get("status") == "ok"), None)
    if not best:
        sys.exit("no cached accessible page")
    html_text = (ROOT / best["cache"]).read_text(encoding="utf-8", errors="replace")
    src = {"slug": it["slug"], "url": best["url"], "final_url": best["final"],
           "fetched_at": best["accessed_at"], "http": best["http"],
           "evidence_kind": "primary_page", "platform": it["platform"],
           "parse_ok": False, "title": "", "account": "", "author": "",
           "published": "", "text": "", "text_chars": 0, "images": 0, "deleted": False}
    if "mp.weixin.qq.com" in (best["final"] or best["url"]):
        wx = parse_wechat(html_text)
        src.update(wx)
        src["parse_ok"] = wx["content_found"] and not wx["deleted"]
    else:
        m = re.search(r"<title[^>]*>(.*?)</title>", html_text, re.S | re.I)
        src["title"] = html.unescape(re.sub(r"\s+", " ", m.group(1))).strip() if m else ""
        body = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", html_text)
        src["text"] = html_to_text(body)[:200000]
        src["text_chars"] = len(src["text"])
        src["parse_ok"] = bool(src["text"].strip())
    dump_json(WORK / f"{it['slug']}.source.json", src)
    log_line(p["log"], "EXTRACT",
             f"{src['evidence_kind']} url={src['url']} http={src['http']} parse_ok={src['parse_ok']} "
             f"chars={src['text_chars']} account={src['account']!r} author={src['author']!r} "
             f"published={src['published']}")
    print(json.dumps({k: src[k] for k in ("parse_ok", "title", "account", "author", "published",
                                          "text_chars", "images", "deleted")},
                     ensure_ascii=False, indent=2))


# ---------------------------------------------------------------- gate
REQUIRED_SECTIONS = [
    "# 1. 执行摘要", "# 2. 归档与覆盖状态", "# 3. 声明级裁决表",
    "# 4. 交叉验证矩阵", "# 5. 账号与传播评估", "# 6. 待补证清单", "# 7. 自检评分",
]
VERDICTS = {"证实", "证伪", "部分真实", "无法判定"}
AXES = {"red", "yellow", "green"}
CHANNEL_CLASSES = {"primary", "official", "github", "media", "archive", "wechat"}


def recompute(data: dict) -> dict:
    claims = data.get("claims", [])
    checkable = [c for c in claims if not c.get("vague")]
    unver = [c for c in checkable if c.get("verdict") == "无法判定"]
    verified = [c for c in claims if c.get("verdict") == "证实"]
    falsified = [c for c in claims if c.get("verdict") == "证伪"]
    partial = [c for c in claims if c.get("verdict") == "部分真实"]
    attr_ok = [c for c in checkable if (c.get("source_attribution") or c.get("attribution")) in {"direct_link", "named_institution"}]
    primary = [c for c in checkable if c.get("primary_source")]
    single = [c for c in checkable if c.get("single_source") is True]
    snap = data.get("links", [])
    snap_ok = [l for l in snap if (l.get("wayback") or {}).get("snapshots", 0) > 0]
    fp = data.get("fp_events", [])
    metrics = {
        "claims_total": len(claims),
        "checkable": len(checkable),
        "verified": len(verified),
        "falsified": len(falsified),
        "partially_true": len(partial),
        "unverifiable": len(unver),
        "provenance_complete_rate": round(len(attr_ok) / len(checkable), 4) if checkable else 0.0,
        "primary_source_hit_rate": round(len(primary) / len(checkable), 4) if checkable else 0.0,
        "source_consistent": sum(1 for c in checkable if c.get("source_consistent") is True),
        "independently_verified": sum(1 for c in checkable if c.get("independently_verified") is True),
        "snapshot_available_rate": round(len(snap_ok) / len(snap), 4) if snap else 0.0,
        "single_source_count": len(single),
        "false_positive_rate": round(len(fp) / len(verified + partial), 4) if (verified or partial) else 0.0,
        "blocked_items": len(data.get("blocked_items", [])),
        "degraded_level": data.get("degraded_level"),
    }
    return metrics


def cmd_seed(args):
    it = find_item(args.slug)
    p = ensure_paths(it["slug"])
    src = load_json(WORK / f"{it['slug']}.source.json", {})
    probe = load_json(WORK / f"{it['slug']}.probe.json", {"results": []})
    links = []
    for r in probe.get("results", []):
        links.append({
            "url": r["url"], "status": r["status"], "http": r["http"],
            "final": r.get("final"), "bytes": r.get("bytes"), "title": r.get("title", ""),
            "accessed_at": r.get("accessed_at"), "basis": r.get("basis", "live"),
            "cache": r.get("cache"),
            "wayback": {"status": (r.get("wayback") or {}).get("status"),
                        "snapshots": (r.get("wayback") or {}).get("snapshots", 0),
                        "first": (r.get("wayback") or {}).get("first"),
                        "last": (r.get("wayback") or {}).get("last")},
        })
    data = {
        "schema": 4, "slug": it["slug"], "path": it["path"], "sha256": it["sha256"],
        "dd_version": VERSION, "as_of": now(),
        "degraded_level": "A" if any(l["status"] == "ok" for l in links) else "B",
        "capability": {"network": "direct_http+wayback_cdx", "browser_automation": "not_used",
                       "captcha_bypass": "forbidden", "search_engine": "websearch_402_bing_unusable",
                       "direct_domains_tested": sorted({host_of(l["url"]) for l in links if host_of(l["url"])})},
        "frontmatter": it["frontmatter"],
        "subject": {
            "title": src.get("title") or it["title"],
            "account": src.get("account", ""), "author": src.get("author", ""),
            "published": src.get("published", ""), "source_url": it["source_url"],
            "platform": it["platform"],
            "identified_from": ["frontmatter", "wechat_original_html"],
            "account_verified": bool(src.get("account")), "author_verified": bool(src.get("author")),
            "verification_note": "",
        },
        "axes": {"facts": "yellow", "evidence": "yellow", "intent": "yellow"},
        "overall": "yellow",
        "claims": [], "channels": {}, "links": links, "recompute": [],
        "blocked_items": [], "fp_events": [], "second_pass_required": False,
        "second_pass": None, "metrics": {},
    }
    dump_json(p["data"], data)
    log_line(p["log"], "SEED", f"data skeleton written links={len(links)} degraded={data['degraded_level']}")
    print(json.dumps({"data": str(p["data"]), "links": len(links), "degraded": data["degraded_level"]},
                     ensure_ascii=False, indent=2))


def cmd_metrics(args):
    it = find_item(args.slug)
    p = ensure_paths(it["slug"])
    data = load_json(p["data"])
    if data is None:
        sys.exit("no data file")
    m = recompute(data)
    data["metrics"] = m
    rank = {"green": 0, "yellow": 1, "red": 2}
    axes = data.get("axes", {})
    if all(axes.get(a) in rank for a in ("facts", "evidence", "intent")):
        worst = max(("facts", "evidence", "intent"), key=lambda a: rank[axes[a]])
        data["overall"] = axes[worst]
    data["coverage_warning"] = bool(m["provenance_complete_rate"] < 0.6 or data.get("blocked_items"))
    data["updated_at"] = now()
    dump_json(p["data"], data)
    log_line(p["log"], "METRICS", json.dumps(m, ensure_ascii=False))
    print(json.dumps({"metrics": m, "overall": data.get("overall"),
                      "coverage_warning": data["coverage_warning"]}, ensure_ascii=False, indent=2))


def cmd_gate(args):
    it = find_item(args.slug)
    p = ensure_paths(it["slug"])
    errs, warns = [], []
    if not p["report"].exists():
        errs.append("report missing")
    if not p["data"].exists():
        errs.append("data missing")
    if not p["log"].exists():
        errs.append("attempt log missing")
    if errs:
        print("GATE FAIL\n- " + "\n- ".join(errs)); sys.exit(1)
    report = p["report"].read_text(encoding="utf-8", errors="replace")
    data = load_json(p["data"], {})
    src = ROOT / it["path"]
    if sha256_file(src) != it["sha256"]:
        errs.append("source sha256 changed (original modified?)")
    for s in REQUIRED_SECTIONS:
        if s not in report:
            errs.append(f"missing section {s}")
    if "COVERAGE_WARNING" in report and not report.lstrip().startswith("# COVERAGE_WARNING"):
        warns.append("COVERAGE_WARNING not at top")
    m = recompute(data)
    given = data.get("metrics", {})
    for k, v in m.items():
        if isinstance(v, float):
            if k not in given or abs(float(given.get(k, -1)) - v) > 0.0005:
                errs.append(f"metric {k}: report/data={given.get(k)} recomputed={v}")
        else:
            if k in {"degraded_level"}:
                continue
            if k not in given or given.get(k) != v:
                errs.append(f"metric {k}: data={given.get(k)} recomputed={v}")
    claims = data.get("claims", [])
    ids = [c.get("id") for c in claims]
    if len(ids) != len(set(ids)):
        errs.append("duplicate claim ids")
    for c in claims:
        if c.get("verdict") not in VERDICTS:
            errs.append(f"bad verdict {c.get('id')}: {c.get('verdict')}")
        if c.get("verdict") in {"证实", "部分真实"} and not c.get("evidence"):
            errs.append(f"verdict {c.get('verdict')} without evidence: {c.get('id')}")
        if c.get("verdict") == "证实" and c.get("source_consistent") is not True:
            errs.append(f"证实 claim not source_consistent: {c.get('id')}")
    axes = data.get("axes", {})
    for a in ("facts", "evidence", "intent"):
        if axes.get(a) not in AXES:
            errs.append(f"axis {a} invalid: {axes.get(a)}")
    overall = data.get("overall")
    rank = {"green": 0, "yellow": 1, "red": 2}
    if axes and all(axes.get(a) in rank for a in ("facts", "evidence", "intent")):
        worst = max(("facts", "evidence", "intent"), key=lambda a: rank[axes[a]])
        if overall != axes[worst]:
            errs.append(f"overall must equal worst axis {worst}={axes[worst]}, got {overall}")
        if axes["facts"] == "green" and any(c.get("single_source") for c in claims if c.get("verdict") == "证实"):
            errs.append("facts green despite single-source claim")
        if any(c.get("time_inversion") for c in claims):
            if axes["facts"] != "red":
                errs.append("time inversion present but facts axis not red")
    # every external link probed
    probe_file = WORK / f"{it['slug']}.probe.json"
    probed = load_json(probe_file, {"results": []})["results"]
    probed_urls = {r["url"] for r in probed}
    missing = [u for u in it["links"] if u not in probed_urls]
    if missing:
        errs.append(f"{len(missing)} external links without probe record: {missing[:3]}")
    # channels >= 3 classes attempted
    chans = data.get("channels", {})
    attempted = {k for k, v in chans.items() if isinstance(v, dict) and v.get("attempted")}
    if len(attempted) < 3:
        errs.append(f"fewer than 3 channel classes attempted: {sorted(attempted)}")
    if not data.get("channels"):
        errs.append("channels section missing")
    # blocked evidence
    for b in data.get("blocked_items", []):
        if not b.get("attempts"):
            errs.append(f"blocked item without attempts: {b.get('item')}")
        for a in b.get("attempts", []):
            if not a.get("url") and not a.get("command"):
                errs.append(f"blocked attempt lacks url/command: {b.get('item')}")
    _bnames = {str(b.get("item", "")) for b in data.get("blocked_items", [])}
    for c in claims:
        if c.get("verdict") == "无法判定" and not c.get("vague"):
            if c.get("blocked") is not True or str(c.get("blocked_ref", "")) not in _bnames:
                errs.append(f"unverifiable claim not bound to a blocked item with attempts: {c.get('id')}")
    # coverage warning rules
    if m["provenance_complete_rate"] < 0.6 and not report.lstrip().startswith("# COVERAGE_WARNING"):
        errs.append("provenance<0.6 requires COVERAGE_WARNING at top")
    if data.get("blocked_items") and not report.lstrip().startswith("# COVERAGE_WARNING"):
        errs.append("blocked_items require COVERAGE_WARNING at top")
    # frontmatter parsed & subject path recorded
    if not data.get("subject"):
        errs.append("subject block missing")
    if data.get("sha256") != it["sha256"]:
        errs.append("data.sha256 mismatch")
    # second-pass requirement
    if data.get("second_pass_required") and not data.get("second_pass"):
        errs.append("second_pass_required but no second_pass record")
    if errs:
        print("GATE FAIL")
        for e in errs:
            print(" -", e)
        it["status"] = "processing"
        it["notes"] = sorted(set(it.get("notes", []) + ["gate-fail"]))
        save_item(it)
        sys.exit(1)
    it["status"] = "done"
    it["dd_version"] = VERSION
    it["finished_at"] = now()
    it["report"] = str(p["report"].relative_to(ROOT))
    it["data"] = str(p["data"].relative_to(ROOT))
    it["log"] = str(p["log"].relative_to(ROOT))
    it["blocked_reason"] = None if not data.get("blocked_items") else "; ".join(
        str(b.get("item")) for b in data.get("blocked_items", []))[:500]
    save_item(it)
    log_line(p["log"], "GATE", f"PASS dd_version={VERSION} claims={m['claims_total']} "
                               f"verified={m['verified']} partial={m['partially_true']} "
                               f"unverifiable={m['unverifiable']} degraded={m['degraded_level']}")
    print("GATE PASS")
    print(json.dumps(m, ensure_ascii=False, indent=2))


# ---------------------------------------------------------------- status / checkpoint
def cmd_note(args):
    it = find_item(args.slug)
    p = ensure_paths(it["slug"])
    log_line(p["log"], args.tag, args.message)
    print("logged")


def cmd_status(args):
    man = load_json(MANIFEST)
    if not man:
        sys.exit("no manifest")
    print(json.dumps(man["counts"], ensure_ascii=False, indent=2))
    pend = [it for it in man["items"] if it["status"] == "pending"]
    pend.sort(key=lambda x: (-x["risk"]["score"], x["path"].lower()))
    print("\nnext 10:")
    for it in pend[:10]:
        print(f'  {it["risk"]["score"]:>3}  {it["slug"]}')
    print(f"\nremaining={man['remaining']} generated_at={man['generated_at']}")


def cmd_checkpoint(args):
    man = load_json(MANIFEST)
    state = load_json(STATE, {})
    done = [it for it in man["items"] if it["status"] == "done"]
    blocked = [it for it in man["items"] if it["status"] == "blocked"]
    pending = [it for it in man["items"] if it["status"] == "pending"]
    state.update({
        "updated_at": now(),
        "dd_version": VERSION,
        "counts": man["counts"],
        "remaining": man["remaining"],
        "batches_completed": len(done) // BATCH_SIZE,
        "last_batch": [it["slug"] for it in sorted(done, key=lambda x: x.get("finished_at", ""))[-BATCH_SIZE:]],
        "blocked_slugs": [it["slug"] for it in blocked],
        "next_batch": [it["slug"] for it in sorted(pending, key=lambda x: (-x["risk"]["score"], x["path"].lower()))[:BATCH_SIZE]],
        "resume_command": "python _DD_Reports/_tools/dd_pipeline.py next --n 5",
    })
    dump_json(STATE, state)
    print(json.dumps({k: state[k] for k in ("counts", "remaining", "batches_completed", "next_batch")},
                     ensure_ascii=False, indent=2))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("triage"); sp.add_argument("--diff", action="store_true"); sp.set_defaults(func=cmd_triage)
    sp = sub.add_parser("next"); sp.add_argument("--n", type=int, default=BATCH_SIZE); sp.set_defaults(func=cmd_next)
    sp = sub.add_parser("prepare"); sp.add_argument("slug"); sp.set_defaults(func=cmd_prepare)
    sp = sub.add_parser("probe"); sp.add_argument("slug"); sp.set_defaults(func=cmd_probe)
    sp = sub.add_parser("extract"); sp.add_argument("slug"); sp.set_defaults(func=cmd_extract)
    sp = sub.add_parser("seed"); sp.add_argument("slug"); sp.set_defaults(func=cmd_seed)
    sp = sub.add_parser("metrics"); sp.add_argument("slug"); sp.set_defaults(func=cmd_metrics)
    sp = sub.add_parser("gate"); sp.add_argument("slug"); sp.set_defaults(func=cmd_gate)
    sp = sub.add_parser("note"); sp.add_argument("slug"); sp.add_argument("tag"); sp.add_argument("message"); sp.set_defaults(func=cmd_note)
    sp = sub.add_parser("status"); sp.set_defaults(func=cmd_status)
    sp = sub.add_parser("checkpoint"); sp.set_defaults(func=cmd_checkpoint)
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
