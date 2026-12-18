#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Minimal JSON Schema (subset) validator for the wechat-clipping-dd v5 schemas.

Zero third-party dependencies. Supported keywords (the subset used by
schemas/*.schema.json):
  $ref (#/$defs/...), type, const, enum, pattern, minLength, maxLength,
  minimum, maximum, minItems, maxItems, items, minProperties, maxProperties,
  required, properties, additionalProperties, propertyNames,
  oneOf, anyOf, allOf, not

Usage:
  python schema_check.py <schema.json> <data.json> [--json]

Exit code: 0 = valid, 1 = invalid, 2 = usage/schema error.
"""
import argparse
import json
import re
import sys
from pathlib import Path


def _is_type(value, t):
    if t == "object":
        return isinstance(value, dict)
    if t == "array":
        return isinstance(value, list)
    if t == "string":
        return isinstance(value, str)
    if t == "boolean":
        return isinstance(value, bool)
    if t == "null":
        return value is None
    if t == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if t == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return True


def _json_equal(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_json_equal(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(_json_equal(x, y) for x, y in zip(a, b))
    return a == b


def _short(v, n=80):
    s = json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v
    return s if len(s) <= n else s[: n - 1] + "…"


class Validator:
    """Validate an instance against a schema (local $ref only)."""

    def __init__(self, schema):
        self.root = schema

    def _resolve(self, ref):
        if not isinstance(ref, str) or not ref.startswith("#/"):
            raise ValueError("unsupported $ref: %r" % (ref,))
        node = self.root
        for part in ref[2:].split("/"):
            part = part.replace("~1", "/").replace("~0", "~")
            node = node[int(part)] if isinstance(node, list) else node[part]
        return node

    def validate(self, instance, schema=None, path="$"):
        if schema is None:
            schema = self.root
        if schema is True or schema == {}:
            return []
        if schema is False:
            return ["%s: schema is false (nothing allowed)" % path]
        errs = []
        if "$ref" in schema:
            errs.extend(self.validate(instance, self._resolve(schema["$ref"]), path))
        if "type" in schema:
            types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
            if not any(_is_type(instance, t) for t in types):
                errs.append("%s: expected type %s, got %s" % (path, "/".join(types), type(instance).__name__))
                return errs
        if "const" in schema and not _json_equal(instance, schema["const"]):
            errs.append("%s: expected const %r, got %r" % (path, schema["const"], _short(instance)))
        if "enum" in schema and not any(_json_equal(instance, e) for e in schema["enum"]):
            errs.append("%s: value %r not in enum %s" % (path, _short(instance), _short(schema["enum"], 140)))
        if isinstance(instance, str):
            if "minLength" in schema and len(instance) < schema["minLength"]:
                errs.append("%s: string shorter than minLength %s" % (path, schema["minLength"]))
            if "maxLength" in schema and len(instance) > schema["maxLength"]:
                errs.append("%s: string longer than maxLength %s" % (path, schema["maxLength"]))
            if "pattern" in schema and re.search(schema["pattern"], instance) is None:
                errs.append("%s: %r does not match pattern %s" % (path, _short(instance, 60), schema["pattern"]))
        if _is_type(instance, "number"):
            if "minimum" in schema and instance < schema["minimum"]:
                errs.append("%s: %s < minimum %s" % (path, instance, schema["minimum"]))
            if "maximum" in schema and instance > schema["maximum"]:
                errs.append("%s: %s > maximum %s" % (path, instance, schema["maximum"]))
        if isinstance(instance, list):
            if "minItems" in schema and len(instance) < schema["minItems"]:
                errs.append("%s: array has %d items, minItems %s" % (path, len(instance), schema["minItems"]))
            if "maxItems" in schema and len(instance) > schema["maxItems"]:
                errs.append("%s: array has %d items, maxItems %s" % (path, len(instance), schema["maxItems"]))
            if "items" in schema:
                for i, item in enumerate(instance):
                    errs.extend(self.validate(item, schema["items"], "%s[%d]" % (path, i)))
        if isinstance(instance, dict):
            for req in schema.get("required", []):
                if req not in instance:
                    errs.append("%s: missing required field '%s'" % (path, req))
            if "minProperties" in schema and len(instance) < schema["minProperties"]:
                errs.append("%s: object has %d properties, minProperties %s" % (path, len(instance), schema["minProperties"]))
            if "maxProperties" in schema and len(instance) > schema["maxProperties"]:
                errs.append("%s: object has %d properties, maxProperties %s" % (path, len(instance), schema["maxProperties"]))
            props = schema.get("properties", {})
            for k, v in instance.items():
                if k in props:
                    errs.extend(self.validate(v, props[k], "%s.%s" % (path, k)))
                else:
                    ap = schema.get("additionalProperties", True)
                    if ap is False:
                        errs.append("%s: additional property not allowed: '%s'" % (path, k))
                    elif isinstance(ap, dict):
                        errs.extend(self.validate(v, ap, "%s.%s" % (path, k)))
            if "propertyNames" in schema:
                for k in instance:
                    errs.extend(self.validate(k, schema["propertyNames"], "%s.<key:%s>" % (path, k)))
        for sub in schema.get("allOf", []):
            errs.extend(self.validate(instance, sub, path))
        if "anyOf" in schema:
            if not any(not self.validate(instance, sub, path) for sub in schema["anyOf"]):
                errs.append("%s: anyOf matched no branch" % path)
        if "oneOf" in schema:
            oks, branch_errs = [], []
            for i, sub in enumerate(schema["oneOf"]):
                e = self.validate(instance, sub, path)
                if e:
                    branch_errs.append((i, e))
                else:
                    oks.append(i)
            if len(oks) != 1:
                if not oks:
                    firsts = "; ".join("branch %d: %s" % (i, e[0]) for i, e in branch_errs[:4])
                    errs.append("%s: oneOf matched no branch (%s)" % (path, firsts))
                else:
                    errs.append("%s: oneOf matched %d branches %s" % (path, len(oks), oks))
        if "not" in schema:
            if not self.validate(instance, schema["not"], path):
                errs.append("%s: matches a 'not' schema" % path)
        return errs


def load_schema(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def validate_instance(instance, schema, schema_dir=None):
    """Validate an in-memory instance. Returns a list of error strings."""
    return Validator(schema).validate(instance)


def validate_file(schema_path, data_path):
    return validate_instance(json.loads(Path(data_path).read_text(encoding="utf-8")), load_schema(schema_path))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Minimal JSON Schema validator (wechat-clipping-dd v5 subset)")
    ap.add_argument("schema")
    ap.add_argument("data")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        errs = validate_file(args.schema, args.data)
    except Exception as e:  # noqa: BLE001
        print("ERROR: %s: %s" % (type(e).__name__, e), file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"valid": not errs, "errors": errs}, ensure_ascii=False, indent=1))
    elif errs:
        print("INVALID (%d)" % len(errs))
        for e in errs:
            print(" - " + e)
    else:
        print("VALID")
    return 0 if not errs else 1


if __name__ == "__main__":
    sys.exit(main())
