#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""spec_lint.py: lint compact v5 specs (dd_spec / reuse_spec / graph).

Validates schema (schemas/*.schema.json via schema_check.py) and semantic rules:
  - claim ids unique; 证实/部分真实 need evidence_refs; 证实 needs source_consistent
  - non-vague 无法判定 claims must bind blocked_ref to the exact blocked_items[].item text
    (id-only blocked_ref is rejected: build_report drops id and gate matches item text)
  - blocked attempts must carry url or command
  - >=3 channel classes attempted
  - facts green forbids single-source 证实; evidence green needs provenance >= 0.8
  - evidence_refs must exist in _work/<slug>.evidence.json when that registry exists
  - source_sha must equal manifest sha256 when --root resolves the slug
  - reuse assets: direct/attribution rights need spdx + LICENSE evidence URL
  - verified skill candidates need artifact_path
  - graph edges: from/to must resolve to a node in the same file; provenance required
  - X directory references are rejected everywhere

Usage:
  python spec_lint.py <spec.json|.yaml> [--root <vault>] [--kind auto|dd_spec|reuse_spec|graph] [--json]

Exit: 0 valid, 1 invalid, 2 usage/load error. Failures include targeted fix hints.
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import dd_dir, load_json, resolve_root  # noqa: E402
from schema_check import Validator, load_schema  # noqa: E402

X_REF_RE = re.compile(r"Clippings[\\/]X(?:[\\/]|$)|(?:^|[\\/])X[\\/]")
ATTR_OK = {"direct_link", "named_institution"}
VERDICTS = {"证实", "证伪", "部分真实", "无法判定"}


def schema_dir():
    here = Path(__file__).resolve().parent
    for c in (here / "schemas", here.parent / "schemas"):
        if (c / "dd_spec.schema.json").exists():
            return c
    raise SystemExit("schemas/ not found next to spec_lint.py")


def load_documents(path):
    """Load JSON, YAML or JSONL documents. Returns list of objects."""
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    if p.suffix.lower() in (".yaml", ".yml"):
        import yaml
        return [yaml.safe_load(text)]
    try:
        return [json.loads(text)]
    except json.JSONDecodeError:
        docs = []
        for i, line in enumerate(text.splitlines(), 1):
            if line.strip():
                try:
                    docs.append(json.loads(line))
                except json.JSONDecodeError as e:
                    raise SystemExit("bad JSONL line %d: %s" % (i, e))
        if not docs:
            raise SystemExit("empty file: %s" % path)
        return docs


def detect_kind(doc):
    if not isinstance(doc, dict):
        return None
    sch = doc.get("schema")
    if sch == "dd_spec_v5":
        return "dd_spec"
    if sch == "reuse_spec_v5":
        return "reuse_spec"
    if doc.get("record_type") in ("node", "edge"):
        return "graph"
    return None


def _walk_strings(obj, path="$"):
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _walk_strings(v, "%s.%s" % (path, k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk_strings(v, "%s[%d]" % (path, i))


def _x_refs(doc):
    out = []
    for path, s in _walk_strings(doc):
        if X_REF_RE.search(s):
            out.append("%s: X directory reference: %r" % (path, s[:80]))
    return out


class Linter:
    def __init__(self, root=None):
        self.root = Path(root) if root else None
        self.sdir = schema_dir()
        self.schemas = {
            "dd_spec": load_schema(self.sdir / "dd_spec.schema.json"),
            "reuse_spec": load_schema(self.sdir / "reuse_spec.schema.json"),
            "graph": load_schema(self.sdir / "graph.schema.json"),
        }
        self.errors = []
        self.warnings = []
        self.hints = []

    def err(self, msg, hint=None):
        self.errors.append(msg)
        if hint and hint not in self.hints:
            self.hints.append(hint)

    def warn(self, msg):
        self.warnings.append(msg)

    # ---------- shared manifest checks
    def manifest_item(self, doc):
        if not self.root:
            return None
        man = load_json(dd_dir(self.root) / "_manifest.json")
        if not man:
            return None
        return next((it for it in man.get("items", []) if it.get("slug") == doc.get("slug")), None)

    def check_identity(self, doc):
        item = self.manifest_item(doc)
        if item is None:
            if self.root and doc.get("slug"):
                self.warn("slug not found in manifest (sandbox spec?): %s" % str(doc.get("slug"))[:80])
            return
        if doc.get("source_sha") != item.get("sha256"):
            self.err("source_sha does not match manifest sha256 for slug (got %s… want %s…)"
                     % (str(doc.get("source_sha"))[:12], str(item.get("sha256"))[:12]),
                     "set source_sha to the manifest sha256 of the slug (do not edit the source)")


def lint_dd_spec(doc, root=None):
    L = Linter(root)
    errs = Validator(L.schemas["dd_spec"]).validate(doc)
    for e in errs:
        hint = None
        if "missing required field" in e:
            hint = "add the missing top-level/object field required by dd_spec.schema.json"
        elif "not in enum" in e:
            hint = "use only the enum values allowed by dd_spec.schema.json"
        elif "does not match pattern" in e:
            hint = "match the field pattern (C01 / BLK-01 / EV-xxx / 64-hex sha / '7.5 / 10')"
        elif "additional property" in e:
            hint = "remove unknown fields; the v5 dd_spec schema is strict (additionalProperties:false)"
        L.err(e, hint)
    if not isinstance(doc, dict):
        return L
    L.check_identity(doc)
    for path, s in _walk_strings(doc):
        if X_REF_RE.search(s):
            L.err("%s: X directory reference: %r" % (path, s[:80]),
                  "remove references to the excluded X directory")

    claims = doc.get("claims") if isinstance(doc.get("claims"), list) else []
    ids = [c.get("id") for c in claims if isinstance(c, dict)]
    if len(ids) != len(set(ids)):
        L.err("duplicate claim ids: %s" % sorted({i for i in ids if ids.count(i) > 1}),
              "claim ids must be unique (C01, C02, ...)")

    blocked = doc.get("blocked_items") if isinstance(doc.get("blocked_items"), list) else []
    blocked_names = set()
    blocked_ids = set()
    for b in blocked:
        if not isinstance(b, dict):
            continue
        if b.get("item"):
            blocked_names.add(str(b.get("item")))
        if b.get("id"):
            blocked_ids.add(str(b.get("id")))
        for a in b.get("attempts", []) if isinstance(b.get("attempts"), list) else []:
            if isinstance(a, dict) and not a.get("url") and not a.get("command"):
                L.err("blocked item %r: attempt lacks url/command (status=%r)" % (str(b.get("item"))[:40], a.get("status")),
                      "every blocked attempt needs a url or command and a status (no vague blocked)")

    evidence_ids = None
    if root and doc.get("slug"):
        evp = dd_dir(root) / "_work" / (str(doc.get("slug")) + ".evidence.json")
        if evp.exists():
            reg = load_json(evp, {}) or {}
            evidence_ids = {e.get("evidence_id") for e in reg.get("entries", [])}

    checkable = []
    for c in claims:
        if not isinstance(c, dict):
            continue
        cid = c.get("id", "?")
        verdict = c.get("verdict")
        vague = c.get("vague") is True
        refs = c.get("evidence_refs") if isinstance(c.get("evidence_refs"), list) else []
        if not vague:
            checkable.append(c)
        if verdict in ("证实", "部分真实") and not refs:
            L.err("claim %s: verdict %s requires evidence_refs" % (cid, verdict),
                  "add evidence_refs (EV-...) from _work/<slug>.evidence.json or change the verdict")
        if verdict == "证实" and c.get("source_consistent") is not True:
            L.err("claim %s: verdict 证实 requires source_consistent=true" % cid,
                  "a 证实 claim must be source-consistent; otherwise use 部分真实 or 无法判定")
        if verdict == "无法判定" and not vague:
            ref = str(c.get("blocked_ref") or "")
            if not c.get("blocked") and not ref:
                L.err("claim %s: non-vague 无法判定 must set blocked=true and blocked_ref" % cid,
                      "bind blocked:true + blocked_ref to a blocked_items entry with attempted URLs/status")
            elif not blocked:
                L.err("claim %s: non-vague 无法判定 requires a blocked_items entry with attempts" % cid,
                      "add a blocked_items entry with attempts[{url|command, status}]")
            elif ref and ref not in blocked_names:
                if ref in blocked_ids:
                    L.err("claim %s: blocked_ref %r matches blocked_items[].id only; gate matches blocked_items[].item text" % (cid, ref[:40]),
                          "set blocked_ref to the exact blocked_items[].item string (build_report drops id; gate matches item text)")
                else:
                    L.err("claim %s: blocked_ref %r does not match any blocked_items item text" % (cid, ref[:40]),
                          "make blocked_ref exactly equal a blocked_items[].item string (not id)")
        if evidence_ids is not None:
            for r in refs:
                if r not in evidence_ids:
                    L.err("claim %s: evidence_ref %s not found in evidence registry" % (cid, r),
                          "use evidence_id values from _work/<slug>.evidence.json (do not invent ids)")

    chans = doc.get("channels") if isinstance(doc.get("channels"), dict) else {}
    attempted = {k for k, v in chans.items() if isinstance(v, dict) and v.get("attempted") is True}
    if len(attempted) < 3:
        L.err("fewer than 3 channel classes attempted: %s" % sorted(attempted),
              "attempt at least 3 channel classes (wechat/official/archive/media/github/primary)")

    axes = doc.get("axes") if isinstance(doc.get("axes"), dict) else {}
    if axes.get("facts") == "green":
        bad = [c.get("id") for c in claims if isinstance(c, dict)
               and c.get("verdict") == "证实" and c.get("single_source") is True]
        if bad:
            L.err("facts axis green despite single-source 证实 claim(s): %s" % bad,
                  "single-source claim cannot support facts green; downgrade the axis")
    if axes.get("evidence") == "green" and checkable:
        ok = sum(1 for c in checkable if c.get("attribution") in ATTR_OK)
        rate = ok / len(checkable)
        if rate < 0.8:
            L.err("evidence axis green but provenance_complete_rate=%.2f < 0.8" % rate,
                  "evidence green needs provenance_complete_rate >= 0.8 (direct_link/named_institution)")
    return L


def lint_reuse_spec(doc, root=None):
    L = Linter(root)
    for e in Validator(L.schemas["reuse_spec"]).validate(doc):
        hint = None
        if "missing required field" in e:
            hint = "add the missing required field required by reuse_spec.schema.json"
        elif "not in enum" in e:
            hint = "use only enum values allowed by reuse_spec.schema.json (kind/rights_class/reuse_mode/route/status/relation type)"
        elif "does not match pattern" in e:
            hint = "match field patterns (A01 asset_id, source_refs like L12-L20 / P3 / EV-xxx, lowercase skill name)"
        elif "additional property" in e:
            hint = "remove unknown fields; reuse_spec schema is strict"
        L.err(e, hint)
    if not isinstance(doc, dict):
        return L
    L.check_identity(doc)
    for path, s in _walk_strings(doc):
        if X_REF_RE.search(s):
            L.err("%s: X directory reference: %r" % (path, s[:80]),
                  "remove references to the excluded X directory")
    for a in doc.get("assets", []) if isinstance(doc.get("assets"), list) else []:
        if not isinstance(a, dict):
            continue
        aid = a.get("asset_id", "?")
        rights = a.get("rights") if isinstance(a.get("rights"), dict) else {}
        rc = rights.get("rights_class")
        if rc in ("direct_commercial_ok", "attribution_required"):
            if not rights.get("license_evidence_url"):
                L.err("asset %s: rights_class=%s requires license_evidence_url" % (aid, rc),
                      "read the LICENSE text and record its URL; unknown licence -> reference_rewrite_only/blocked")
            if not rights.get("spdx"):
                L.err("asset %s: rights_class=%s requires spdx" % (aid, rc),
                      "record SPDX id (MIT/Apache-2.0/BSD-3-Clause/...) from the LICENSE text")
        if rc == "blocked" and a.get("reuse_mode") != "blocked":
            L.warn("asset %s: rights_class=blocked but reuse_mode=%s" % (aid, a.get("reuse_mode")))
    for sc in doc.get("skill_candidates", []) if isinstance(doc.get("skill_candidates"), list) else []:
        if isinstance(sc, dict) and sc.get("status") == "verified" and not sc.get("artifact_path"):
            L.err("skill candidate %r: status verified requires artifact_path" % sc.get("suggested_name"),
                  "a verified skill must point at its artifact and gates/A-B records")
    return L


def lint_graph(docs, root=None):
    L = Linter(root)
    if not isinstance(docs, list):
        docs = [docs]
    ids = set()
    for i, d in enumerate(docs):
        for e in Validator(L.schemas["graph"]).validate(d):
            L.err("record %d: %s" % (i, e),
                  "graph record must be a valid node/edge with provenance (see graph.schema.json)")
        if isinstance(d, dict) and d.get("record_type") == "node" and d.get("id"):
            ids.add(d["id"])
    for i, d in enumerate(docs):
        if not isinstance(d, dict):
            continue
        if d.get("record_type") == "edge":
            for end in ("from", "to"):
                if ids and d.get(end) not in ids:
                    L.err("record %d edge %s: %s=%r does not resolve to a node in this file"
                          % (i, d.get("id"), end, d.get(end)),
                          "every edge endpoint must be a node id present in nodes.jsonl")
        for path, s in _walk_strings(d, "record %d" % i):
            if X_REF_RE.search(s):
                L.err("%s: X directory reference: %r" % (path, s[:80]))
    return L


def lint_file(path, root=None, kind="auto"):
    docs = load_documents(path)
    if kind == "auto":
        kind = detect_kind(docs[0])
        if kind is None:
            raise SystemExit("cannot detect spec kind from schema/record_type (use --kind)")
    if kind == "dd_spec":
        if len(docs) != 1:
            raise SystemExit("dd_spec must be a single JSON/YAML document")
        L = lint_dd_spec(docs[0], root)
    elif kind == "reuse_spec":
        if len(docs) != 1:
            raise SystemExit("reuse_spec must be a single JSON/YAML document")
        L = lint_reuse_spec(docs[0], root)
    elif kind == "graph":
        L = lint_graph(docs, root)
    else:
        raise SystemExit("unknown kind: %s" % kind)
    return kind, L


def main(argv=None):
    ap = argparse.ArgumentParser(description="Lint compact v5 specs (dd_spec / reuse_spec / graph)")
    ap.add_argument("spec")
    ap.add_argument("--root", default=None)
    ap.add_argument("--kind", default="auto", choices=["auto", "dd_spec", "reuse_spec", "graph"])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true", help="treat warnings as errors")
    args = ap.parse_args(argv)
    root = resolve_root(args.root) if args.root else None
    kind, L = lint_file(args.spec, root=root, kind=args.kind)
    ok = not L.errors and not (args.strict and L.warnings)
    res = {"valid": ok, "kind": kind, "errors": L.errors, "warnings": L.warnings, "hints": L.hints,
           "spec": str(args.spec)}
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        print("spec_lint: %s %s (%d errors, %d warnings)" % (
            "VALID" if ok else "INVALID", kind, len(L.errors), len(L.warnings)))
        for e in L.errors:
            print(" - " + e)
        for w in L.warnings:
            print(" ! " + w)
        for h in L.hints:
            print(" hint: " + h)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
