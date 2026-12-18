#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""evidence_registry.py: zero-token evidence registry (evidence ID + access record).

Wraps the existing probe/CDX records produced by dd_pipeline.py probe
(_work/<slug>.probe.json) and the extracted source page (_work/<slug>.source.json)
into stable evidence IDs (EV-<sha1(url)[:12]>) with status, wayback snapshot info
and cache pointer. One URL maps to one evidence_id everywhere.

Usage:
  python evidence_registry.py --root <vault> --slug <slug> [--json]
  python evidence_registry.py --root <vault> --slug <slug> --live   # re-probe when no probe.json

Output: _DD_Reports/_work/<slug>.evidence.json
Exit: 0 ok, 1 no probe record, 2 error.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import dd_dir, dump_json, load_json, resolve_root, sha256_file  # noqa: E402

SCHEMA = "evidence_registry_v1"
ASSET_HOSTS = ("pbs.twimg.com", "mmbiz.qpic.cn", "mmbiz.qlogo.cn", "res.wx.qq.com",
               "wx.qlogo.cn", "cdn.nlark.com")


def evidence_id(url):
    return "EV-" + hashlib.sha1(url.strip().encode("utf-8")).hexdigest()[:12]


def _host(u):
    try:
        return (urlparse(u).hostname or "").lower()
    except Exception:  # noqa: BLE001
        return ""


def classify_link(u):
    h = _host(u)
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


def _wx_key(u):
    try:
        q = parse_qs(urlparse(u).query)
    except Exception:  # noqa: BLE001
        return None
    b = (q.get("__biz") or [None])[0]
    m = (q.get("mid") or [None])[0]
    s = (q.get("sn") or [None])[0]
    return (b, m, s) if (b and m and s) else None


def augment_from_data(reg, data_path):
    """Replay helper: register evidence URLs found in an archived v4 _data ledger that are
    missing from the probe-derived registry (recorded honestly as basis=v4_evidence_ledger)."""
    data = load_json(data_path) or {}
    entries = reg["entries"]
    by_url = {e["url"]: e for e in entries}
    wx_existing = {_wx_key(e["url"]) for e in entries if _wx_key(e["url"])}
    added = 0
    for c in data.get("claims", []) or []:
        for ev in c.get("evidence", []) or []:
            u = (ev.get("url") or "").strip()
            if not u or not u.startswith("http"):
                continue
            if u in by_url:
                if not by_url[u].get("level"):
                    by_url[u]["level"] = ev.get("level")
                continue
            k = _wx_key(u)
            if k and k in wx_existing:
                continue  # same WeChat article already covered by an existing entry
            e = {
                "evidence_id": evidence_id(u), "url": u, "final_url": u, "host": _host(u),
                "class": classify_link(u), "status": "v4_recorded", "http": None,
                "title": ev.get("source", ""), "bytes": 0,
                "accessed_at": ev.get("accessed", ""), "cache": None,
                "basis": "v4_evidence_ledger",
                "wayback": {"status": None, "http": None, "snapshots": 0, "first": None, "last": None},
                "usable": ev.get("level") != "derived", "blocked": False,
                "first_seen": "v4_evidence", "evidence_kind": "v4_recorded",
                "level": ev.get("level") or "secondary",
            }
            entries.append(e)
            by_url[u] = e
            added += 1
    statuses = {}
    for e in entries:
        statuses[e["status"]] = statuses.get(e["status"], 0) + 1
    reg["summary"] = {
        "total": len(entries),
        "ok": sum(1 for e in entries if e["status"] == "ok"),
        "with_wayback_snapshot": sum(1 for e in entries if (e.get("wayback") or {}).get("snapshots", 0) > 0),
        "statuses": statuses,
    }
    reg["augmented_from"] = "v4_evidence_ledger"
    return added


def _entry_from_probe(r):
    url = r.get("url", "")
    wb = r.get("wayback") or {}
    return {
        "evidence_id": evidence_id(url),
        "url": url,
        "final_url": r.get("final"),
        "host": _host(url),
        "class": classify_link(url),
        "status": r.get("status", "error"),
        "http": r.get("http"),
        "title": r.get("title", ""),
        "bytes": r.get("bytes", 0),
        "accessed_at": r.get("accessed_at"),
        "cache": r.get("cache"),
        "basis": r.get("basis", "live"),
        "wayback": {
            "status": wb.get("status"),
            "http": wb.get("http"),
            "snapshots": wb.get("snapshots", 0),
            "first": wb.get("first"),
            "last": wb.get("last"),
        },
        "usable": r.get("status") == "ok",
        "blocked": bool(r.get("blocked")) or r.get("status") in (
            "access_blocked", "throttled", "needs_manual_browser"),
        "first_seen": "probe",
    }


def build_registry(root, slug, live=False):
    root = Path(root)
    dd = dd_dir(root)
    man = load_json(dd / "_manifest.json")
    if man is None:
        raise SystemExit("manifest missing")
    item = next((it for it in man["items"] if it.get("slug") == slug), None)
    if item is None:
        raise SystemExit("slug not in manifest: %s" % slug)
    if any(part.lower() == "x" for part in Path(str(item.get("path", ""))).parts):
        raise SystemExit("refusing excluded X path")
    work = dd / "_work"
    probe_p = work / (slug + ".probe.json")

    if not probe_p.exists() and live:
        pipe = dd / "_tools" / "dd_pipeline.py"
        if not pipe.exists():
            pipe = Path(__file__).resolve().parent / "dd_pipeline.py"
        r = subprocess.run([sys.executable, str(pipe), "probe", slug], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", cwd=str(root))
        if r.returncode != 0:
            print("probe failed: " + (r.stdout or r.stderr or "")[:300], file=sys.stderr)

    if not probe_p.exists():
        print("no probe record for slug: %s (run dd_pipeline.py probe first)" % slug, file=sys.stderr)
        return None

    probe = load_json(probe_p, {"results": []}) or {"results": []}
    entries = [_entry_from_probe(r) for r in probe.get("results", [])]
    by_url = {e["url"]: e for e in entries}

    src_p = work / (slug + ".source.json")
    source = load_json(src_p) if src_p.exists() else None
    if source:
        u = source.get("url") or source.get("final_url") or ""
        if u and u not in by_url:
            e = {
                "evidence_id": evidence_id(u),
                "url": u,
                "final_url": source.get("final_url"),
                "host": _host(u),
                "class": classify_link(u),
                "status": "ok" if source.get("http") == 200 and source.get("parse_ok") else "unparsed",
                "http": source.get("http"),
                "title": source.get("title", ""),
                "bytes": 0,
                "accessed_at": source.get("fetched_at"),
                "cache": None,
                "basis": "extract",
                "wayback": {"status": None, "http": None, "snapshots": 0, "first": None, "last": None},
                "usable": bool(source.get("parse_ok")),
                "blocked": False,
                "first_seen": "source",
            }
            entries.append(e)
            by_url[u] = e
        # enrich the entry matching the extracted source page
        if u in by_url:
            by_url[u]["evidence_kind"] = "primary_page"
            by_url[u]["source_text_chars"] = source.get("text_chars", 0)
            by_url[u]["account"] = source.get("account", "")
            by_url[u]["published"] = source.get("published", "")
    for e in entries:
        e.setdefault("evidence_kind", "external_link")

    statuses = {}
    for e in entries:
        statuses[e["status"]] = statuses.get(e["status"], 0) + 1
    reg = {
        "schema": SCHEMA,
        "slug": slug,
        "source_sha": item.get("sha256") or (sha256_file(root / item["path"]) if (root / item["path"]).exists() else None),
        "generated_from": str(probe_p.relative_to(root)).replace("\\", "/"),
        "probed_at": probe.get("probed_at"),
        "entries": entries,
        "summary": {
            "total": len(entries),
            "ok": sum(1 for e in entries if e["status"] == "ok"),
            "with_wayback_snapshot": sum(1 for e in entries if (e.get("wayback") or {}).get("snapshots", 0) > 0),
            "statuses": statuses,
        },
    }
    out = work / (slug + ".evidence.json")
    dump_json(out, reg)
    return reg


def main(argv=None):
    ap = argparse.ArgumentParser(description="Evidence registry (EV-id + access record) for one clipping")
    ap.add_argument("--root", default=None)
    ap.add_argument("--slug", required=True)
    ap.add_argument("--live", action="store_true", help="run probe first when no probe.json exists")
    ap.add_argument("--augment-from", default=None,
                    help="replay helper: add missing evidence URLs from an archived v4 _data JSON ledger")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    root = resolve_root(args.root)
    reg = build_registry(root, args.slug, live=args.live)
    if reg is None:
        return 1
    if args.augment_from:
        added = augment_from_data(reg, args.augment_from)
        dump_json(dd_dir(root) / "_work" / (args.slug + ".evidence.json"), reg)
        if not args.json:
            print("augmented +%d evidence entries from v4 ledger" % added)
    if args.json:
        print(json.dumps(reg["summary"], ensure_ascii=False, indent=1))
    else:
        print("evidence: %d entries, ok=%d, wayback_snapshots=%d -> %s"
              % (reg["summary"]["total"], reg["summary"]["ok"], reg["summary"]["with_wayback_snapshot"],
                 (dd_dir(root) / "_work" / (args.slug + ".evidence.json")).name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
