#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""article_pack.py: zero-token compact article pack (pack v1).

Parses one clipping (.md) into structured pack.json + compact pack.md:
frontmatter, headings, paragraphs with line ranges/ids, numbers, dates,
quotes, code blocks, tables, links, images. Explicitly prunes the excluded
X directory. Cached by source sha256; output is deterministic (rerun diff=0).

Usage:
  python article_pack.py --root <vault> --slug <slug> [--force] [--out-dir DIR]
  python article_pack.py --root <vault> --file <path.md> [--out-dir DIR]
  python article_pack.py --root <vault> --slug <slug> --slice 120-180
  python article_pack.py --root <vault> --slug <slug> --para P12

Outputs (default out-dir = <root>/_DD_Reports/_work):
  <slug>.pack.json   structured cache for scripts
  <slug>.pack.md     compact pack for LLM reading (<= PACK_MD_BUDGET chars)
"""
import argparse
import hashlib
import html
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import dd_dir, resolve_root, sha256_file  # noqa: E402

PACK_VERSION = "v1.1"
SCHEMA_VERSION = "1"
SCHEMA = "article_pack_v1"
PACK_MD_BUDGET = 12000
EXCLUDED = {"x"}

URL_RE = re.compile(r'https?://[^\s\)\]\>"\'<`*]+')
TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})\s*([\w.+#-]*)\s*$")
FENCE_CLOSE_RE = re.compile(r"^\s*(`{3,}|~{3,})\s*$")
IMG_MD_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)[^)]*\)")
IMG_WIKI_RE = re.compile(r"!\[\[([^\]]+)\]\]")
NUM_RE = re.compile(
    r"(?<![\w.])\d[\d,.]*\s*(?:%|％|倍|亿|万|千|pp|个百分点|人|家|篇|项|年|月|日|"
    r"美元|元|岁|天|周|小时|分钟|秒|次|名|位|个|种|条|页|份|款|张)")
DATE_RE = re.compile(
    r"(?:19|20)\d{2}\s*[-/.年]\s*(?:1[0-2]|0?[1-9])\s*[-/.月]\s*(?:3[01]|[12]\d|0?[1-9])\s*日?"
    r"|(?:1[0-2]|0?[1-9])\s*月\s*(?:3[01]|[12]\d|0?[1-9])\s*日"
    r"|(?:19|20)\d{2}\s*年")
QUOTE_RE = re.compile(r"“([^“”\n]{2,})”|「([^「」\n]{2,})」|『([^『』\n]{2,})』")

ASSET_HOSTS = ("pbs.twimg.com", "mmbiz.qpic.cn", "mmbiz.qlogo.cn", "res.wx.qq.com",
               "wx.qlogo.cn", "cdn.nlark.com", "mmbiz.qlogo.cn")


def clean_url(u):
    u = html.unescape(u).strip()
    return u.rstrip(".,;:!?，。；：！？、）)]}>\"'")


def host_of(u):
    try:
        return (urlparse(u).hostname or "").lower()
    except Exception:  # noqa: BLE001
        return ""


def classify_link(u):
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


def evidence_id(url):
    return "EV-" + hashlib.sha1(url.strip().encode("utf-8")).hexdigest()[:12]


def is_excluded_path(p):
    return any(part.lower() in EXCLUDED for part in Path(str(p)).parts)


def _json_safe(v):
    return json.loads(json.dumps(v, ensure_ascii=False, default=str))


def split_frontmatter(text):
    """Returns (frontmatter_dict, raw_str_or_None, body_start_index_0based, lines)."""
    if text.startswith("\ufeff"):
        text = text.lstrip("\ufeff")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, None, 0, lines
    end = None
    for i in range(1, min(len(lines), 400)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        return {}, None, 0, lines
    raw = "\n".join(lines[1:end])
    try:
        import yaml
        fm = yaml.safe_load(raw) if raw.strip() else {}
    except Exception as e:  # noqa: BLE001
        fm = {"_raw": raw, "_parse_error": str(e)}
    if fm is None:
        fm = {}
    if not isinstance(fm, dict):
        fm = {"_raw": raw, "_parse_error": "not a mapping"}
    return _json_safe(fm), raw, end + 1, lines


def _split_cells(row):
    s = row.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def parse_body(body_lines, base):
    """Parse body lines (body_lines[0] is source line base+1). Returns blocks dict."""
    headings, paragraphs, code_blocks, tables, quotes = [], [], [], [], []
    i, n = 0, len(body_lines)
    while i < n:
        line = body_lines[i]
        lineno = base + i + 1
        s = line.strip()
        if not s:
            i += 1
            continue
        if FENCE_RE.match(line):
            m = FENCE_RE.match(line)
            fence_char = m.group(1)[0]
            lang = (m.group(2) or "").strip()
            start = lineno
            j = i + 1
            closed = False
            while j < n:
                cm = FENCE_CLOSE_RE.match(body_lines[j])
                if cm and cm.group(1)[0] == fence_char and len(cm.group(1)) >= len(m.group(1)):
                    closed = True
                    break
                j += 1
            end = base + j + 1 if closed else base + n
            code = "\n".join(body_lines[i + 1:j])
            code_blocks.append({
                "id": "CB%d" % (len(code_blocks) + 1), "line_start": start, "line_end": end,
                "lang": lang, "chars": len(code), "closed": closed,
                "preview": code[:160].replace("\n", " ⏎ "),
            })
            i = j + 1 if closed else n
            continue
        hm = HEADING_RE.match(line)
        if hm:
            headings.append({"id": "H%d" % (len(headings) + 1), "level": len(hm.group(1)),
                             "text": hm.group(2).strip(), "line": lineno})
            i += 1
            continue
        if TABLE_ROW_RE.match(line):
            j = i
            while j < n and TABLE_ROW_RE.match(body_lines[j]):
                j += 1
            rows = [body_lines[k] for k in range(i, j)]
            header = _split_cells(rows[0])[:10] if rows else []
            tables.append({
                "id": "TB%d" % (len(tables) + 1), "line_start": lineno, "line_end": base + j,
                "rows": len(rows), "cols": max((len(_split_cells(r)) for r in rows), default=0),
                "header": header,
            })
            i = j
            continue
        if s.startswith(">"):
            j = i
            buf = []
            while j < n and body_lines[j].strip().startswith(">"):
                buf.append(re.sub(r"^\s*>\s?", "", body_lines[j]))
                j += 1
            txt = "\n".join(buf).strip()
            quotes.append({"id": "Q%d" % (len(quotes) + 1), "line": lineno, "text": txt[:400]})
            i = j
            continue
        # normal paragraph / list block: until blank line or block start
        j = i
        buf = []
        while j < n:
            cur = body_lines[j]
            cs = cur.strip()
            if not cs:
                break
            if j > i and (HEADING_RE.match(cur) or FENCE_RE.match(cur) or TABLE_ROW_RE.match(cur)
                          or cs.startswith(">")):
                break
            buf.append(cur)
            j += 1
        txt = "\n".join(buf).strip()
        kind = "list" if re.match(r"^\s*(?:[-*+]|\d+[.)])\s+", buf[0] if buf else "") else "para"
        paragraphs.append({
            "id": "P%d" % (len(paragraphs) + 1), "line_start": lineno, "line_end": base + j,
            "chars": len(txt), "kind": kind, "text": txt,
        })
        i = j
    return {"headings": headings, "paragraphs": paragraphs, "code_blocks": code_blocks,
            "tables": tables, "quotes": quotes}


def extract_links_and_images(lines, base_line_offset_ignored=0):
    """Scan all source lines (1-based) for URLs and images."""
    seen = {}
    order = []
    images = []
    for idx, line in enumerate(lines):
        lineno = idx + 1
        for m in IMG_MD_RE.finditer(line):
            images.append({"line": lineno, "alt": m.group(1)[:80], "src": m.group(2)[:300]})
        for m in IMG_WIKI_RE.finditer(line):
            images.append({"line": lineno, "alt": m.group(1)[:80], "src": ""})
        for m in URL_RE.finditer(line):
            u = clean_url(m.group(0))
            if not u.startswith("http"):
                continue
            if "www.w3.org/" in u:
                continue
            if u not in seen:
                seen[u] = lineno
                order.append(u)
    links = []
    for u in order:
        cls = classify_link(u)
        links.append({"id": "L%d" % (len(links) + 1), "url": u, "line": seen[u],
                      "class": cls, "meaningful": cls != "asset", "eid": evidence_id(u)})
    return links, images


def _find_line(para, needle):
    """Best-effort source line of a substring inside a paragraph."""
    for off, ln in enumerate(para["text"].splitlines()):
        if needle in ln:
            return para["line_start"] + off
    return para["line_start"]


def build_pack(text, slug, path_str, sha, source_bytes):
    fm, fm_raw, base, lines = split_frontmatter(text)
    body_lines = lines[base:]
    body = "\n".join(body_lines)
    parsed = parse_body(body_lines, base)
    paragraphs = parsed["paragraphs"]

    numbers, dates, quotes = [], [], []
    for p in paragraphs:
        txt = p["text"]
        seen = set()
        for m in NUM_RE.finditer(txt):
            raw = m.group(0).strip()
            if raw in seen:
                continue
            seen.add(raw)
            numbers.append({"line": _find_line(p, raw), "para": p["id"], "raw": raw})
        seen_d = set()
        for m in DATE_RE.finditer(txt):
            raw = m.group(0).strip()
            if raw in seen_d:
                continue
            seen_d.add(raw)
            dates.append({"line": _find_line(p, raw), "para": p["id"], "raw": raw})
        for m in QUOTE_RE.finditer(txt):
            q = m.group(1) or m.group(2) or m.group(3)
            quotes.append({"line": _find_line(p, q[:20]), "para": p["id"], "text": q[:300]})
    for q in parsed["quotes"]:
        quotes.append({"line": q["line"], "para": "Q", "text": q["text"][:300]})

    links, images = extract_links_and_images(lines)
    meaningful = [l for l in links if l["meaningful"]]

    fence_lines = sum(1 for l in lines if FENCE_RE.match(l) or FENCE_CLOSE_RE.match(l))
    table_row_lines = sum(1 for l in body_lines if TABLE_ROW_RE.match(l))

    # same contract as triage: drop _raw/_parse_error from the frontmatter dict, keep error separate
    parse_error = fm.get("_parse_error")
    fm_clean = {k: v for k, v in fm.items() if not str(k).startswith("_")}
    title = str(fm_clean.get("title")) if fm_clean.get("title") not in (None, "") else (
        Path(path_str).stem if path_str else slug)

    pack = {
        "schema": SCHEMA,
        "schema_version": SCHEMA_VERSION,
        "pack_version": PACK_VERSION,
        "slug": slug,
        "path": path_str,
        "source_sha256": sha,
        "bytes": source_bytes,
        "frontmatter": fm_clean,
        "frontmatter_parse_error": parse_error,
        "frontmatter_ok": bool(fm_clean) and fm_raw is not None and not parse_error,
        "title": title,
        "stats": {
            "lines_total": len(lines),
            "body_chars": len(body.strip()),
            "paragraphs": len(paragraphs),
            "headings": len(parsed["headings"]),
            "code_blocks": len(parsed["code_blocks"]),
            "code_fence_lines": fence_lines,
            "table_blocks": len(parsed["tables"]),
            "table_row_lines": table_row_lines,
            "links": len(meaningful),
            "links_total": len(links),
            "images": len(images),
            "numbers": len(numbers),
            "dates": len(dates),
            "quotes": len(quotes),
        },
        "headings": parsed["headings"],
        "paragraphs": paragraphs,
        "code_blocks": parsed["code_blocks"],
        "tables": parsed["tables"],
        "links": meaningful,
        "asset_links": [{"url": l["url"], "line": l["line"]} for l in links if not l["meaningful"]],
        "images": images,
        "numbers": numbers,
        "dates": dates,
        "quotes": quotes,
    }
    pack["pack_md"] = render_pack_md(pack, PACK_MD_BUDGET)
    pack["stats"]["pack_md_chars"] = len(pack["pack_md"])
    return pack


def _clip(s, n):
    s = re.sub(r"\s+", " ", str(s)).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def render_pack_md(pack, budget=PACK_MD_BUDGET):
    """Render compact pack.md within a hard character budget."""
    st = pack["stats"]
    out = []
    out.append("PACK %s | %s" % (pack["pack_version"], pack["title"]))
    out.append("slug=%s" % pack["slug"])
    out.append("sha256=%s" % pack["source_sha256"])
    fm = pack.get("frontmatter") or {}
    if fm:
        kv = "; ".join("%s=%s" % (k, _clip(v, 60)) for k, v in list(fm.items())[:12])
        out.append("frontmatter: " + kv)
    elif pack.get("frontmatter_parse_error"):
        out.append("frontmatter: (parse_error; raw in source)")
    else:
        out.append("frontmatter: (none)")
    out.append("stats: lines=%d body_chars=%d paras=%d headings=%d code=%d tables=%d links=%d images=%d numbers=%d dates=%d quotes=%d"
               % (st["lines_total"], st["body_chars"], st["paragraphs"], st["headings"], st["code_blocks"],
                  st["table_blocks"], st["links"], st["images"], st["numbers"], st["dates"], st["quotes"]))
    out.append("[SLICE] fetch full text: article_pack.py --slug <slug> --slice START-END | --para P12")
    head_len = len("\n".join(out)) + 1

    sections = []

    def add(sec_lines, cap):
        if not sec_lines:
            return
        sections.append((sec_lines[:cap], len(sec_lines), cap))

    add(["%s L%d H%d %s" % (h["id"], h["line"], h["level"], _clip(h["text"], 70)) for h in pack["headings"]], 80)
    add(["%s L%d [%s] %s" % (l["id"], l["line"], l["class"], l["url"]) for l in pack["links"]], 60)
    add(["L%d %s %s" % (n["line"], n["para"], n["raw"]) for n in pack["numbers"]], 50)
    add(["L%d %s %s" % (d["line"], d["para"], d["raw"]) for d in pack["dates"]], 20)
    add(["L%d %s %s" % (q["line"], q["para"], _clip(q["text"], 60)) for q in pack["quotes"]], 15)
    add(["%s L%d-%d lang=%s chars=%d %s" % (c["id"], c["line_start"], c["line_end"], c["lang"] or "-", c["chars"], _clip(c["preview"], 60))
         for c in pack["code_blocks"]], 20)
    add(["%s L%d-%d rows=%d cols=%d header=%s" % (t["id"], t["line_start"], t["line_end"], t["rows"], t["cols"], _clip(" | ".join(t["header"]), 60))
         for t in pack["tables"]], 15)
    add(["[%s] L%d-%d %d字: %s" % (p["id"], p["line_start"], p["line_end"], p["chars"], _clip(p["text"], 32))
         for p in pack["paragraphs"]], 100)

    titles = ["[OUTLINE]", "[LINKS]", "[NUMBERS]", "[DATES]", "[QUOTES]", "[CODE]", "[TABLES]", "[PARAS]"]
    used = head_len
    truncated = []
    for (lines, total, cap), title in zip(sections, titles):
        if not lines:
            continue
        room = budget - used - len(title) - 2
        if room <= 0:
            truncated.append(title)
            continue
        block = [title] + lines
        text_block = "\n".join(block)
        if len(text_block) + 1 > room or total > cap:
            # truncate to fit
            kept = []
            acc = len(title) + 1
            for ln in lines:
                if acc + len(ln) + 1 > room:
                    break
                kept.append(ln)
                acc += len(ln) + 1
            if kept:
                tail = "... (+%d more; see pack.json / --slice)" % (total - len(kept))
                if acc + len(tail) + 1 <= room:
                    kept.append(tail)
                out.extend([title] + kept)
                used += acc + (len(tail) + 1 if kept and kept[-1] == tail else 0)
            truncated.append(title + ("" if total <= cap else " capped"))
        else:
            out.extend(block)
            used += len(text_block) + 1
    if truncated:
        out.append("[TRUNCATED] %s" % ", ".join(truncated))
    md = "\n".join(out) + "\n"
    if len(md) > budget:
        md = md[: budget - 20] + "\n...[budget cut]\n"
    return md


def pack_for(root, slug=None, file=None, out_dir=None, force=False):
    root = Path(root)
    if file:
        fp = Path(file)
        if not fp.is_absolute():
            fp = root / fp
        if is_excluded_path(fp) or is_excluded_path(fp.relative_to(root) if fp.is_relative_to(root) else fp):
            raise SystemExit("refusing excluded X path: %s" % fp)
        if not fp.exists():
            raise SystemExit("file not found: %s" % fp)
        source_path = fp
        slug = slug or fp.stem
        rel = str(fp.relative_to(root)) if fp.is_relative_to(root) else str(fp)
    else:
        if not slug:
            raise SystemExit("--slug or --file is required")
        man_p = dd_dir(root) / "_manifest.json"
        if not man_p.exists():
            raise SystemExit("manifest missing: %s" % man_p)
        man = json.loads(man_p.read_text(encoding="utf-8"))
        item = next((it for it in man.get("items", []) if it.get("slug") == slug), None)
        if item is None:
            raise SystemExit("slug not in manifest: %s" % slug)
        pstr = str(item.get("path", ""))
        if is_excluded_path(pstr):
            raise SystemExit("refusing excluded X path: %s" % pstr)
        source_path = root / pstr
        if not source_path.exists():
            raise SystemExit("source missing: %s" % source_path)
        rel = pstr
    sha = sha256_file(source_path)
    out = Path(out_dir) if out_dir else dd_dir(root) / "_work"
    out.mkdir(parents=True, exist_ok=True)
    pj = out / (slug + ".pack.json")
    pm = out / (slug + ".pack.md")
    if not force and pj.exists() and pm.exists():
        try:
            old = json.loads(pj.read_text(encoding="utf-8"))
            if (old.get("source_sha256") == sha and old.get("pack_version") == PACK_VERSION
                    and old.get("schema_version") == SCHEMA_VERSION):
                return old, True
        except Exception:  # noqa: BLE001
            pass
    raw = source_path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    pack = build_pack(text, slug, rel, sha, len(raw))
    pj.write_text(json.dumps(pack, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    pm.write_text(pack["pack_md"], encoding="utf-8", newline="\n")
    return pack, False


def do_slice(root, slug, spec=None, para=None):
    root = Path(root)
    pj = dd_dir(root) / "_work" / (slug + ".pack.json")
    if not pj.exists():
        raise SystemExit("no pack for slug (run article_pack first): %s" % slug)
    pack = json.loads(pj.read_text(encoding="utf-8"))
    if para:
        p = next((x for x in pack["paragraphs"] if x["id"] == para), None)
        if not p:
            raise SystemExit("paragraph not found: %s" % para)
        return p["text"]
    if spec:
        m = re.match(r"^(\d+)-(\d+)$", spec)
        if not m:
            raise SystemExit("--slice must be START-END, e.g. 120-180")
        a, b = int(m.group(1)), int(m.group(2))
        item = next((it for it in [pack] if True), None)
        root_ = root
        man = json.loads((dd_dir(root_) / "_manifest.json").read_text(encoding="utf-8"))
        it = next((x for x in man["items"] if x["slug"] == slug), None)
        if not it or is_excluded_path(it["path"]):
            raise SystemExit("cannot locate source for slug: %s" % slug)
        lines = (root_ / it["path"]).read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join("%d: %s" % (i, lines[i - 1]) for i in range(max(1, a), min(len(lines), b) + 1))
    raise SystemExit("slice needs --slice START-END or --para Pn")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Zero-token compact article pack (pack v1)")
    ap.add_argument("--root", default=None, help="vault root (default: DD_ROOT or cwd)")
    ap.add_argument("--slug", default=None)
    ap.add_argument("--file", default=None, help="pack a single .md path (fixture use)")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--force", action="store_true", help="ignore cached pack")
    ap.add_argument("--slice", dest="slice_spec", default=None, help="print source lines START-END")
    ap.add_argument("--para", default=None, help="print full paragraph text by id (e.g. P12)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    root = resolve_root(args.root)

    if args.slice_spec or args.para:
        if not args.slug:
            ap.error("--slice/--para requires --slug")
        print(do_slice(root, args.slug, spec=args.slice_spec, para=args.para))
        return 0

    pack, cached = pack_for(root, slug=args.slug, file=args.file, out_dir=args.out_dir, force=args.force)
    summary = {"slug": pack["slug"], "cached": cached, "pack_md_chars": pack["stats"]["pack_md_chars"],
               "stats": pack["stats"]}
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=1))
    else:
        print(json.dumps({k: summary[k] for k in ("slug", "cached", "pack_md_chars")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
