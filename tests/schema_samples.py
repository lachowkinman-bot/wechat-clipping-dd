# -*- coding: utf-8 -*-
"""Valid / invalid sample instances for the v5 schema drafts (evals E9)."""
import copy


def _sha(ch):
    return ch * 64


def valid_dd_spec():
    return {
        "schema": "dd_spec_v5",
        "slug": "sample-slug",
        "source_sha": _sha("a"),
        "degraded_level": "A",
        "summary": "这是一段足够长的摘要文本，用来通过最小长度限制的检查。",
        "axes": {"facts": "yellow", "evidence": "yellow", "intent": "green"},
        "axis_basis": {"facts": "C01 多处数字未复算。", "evidence": "1 条可核查声明，direct_link 溯源完整。", "intent": "官方账号可问责。"},
        "risks": ["关键数字未获独立证实"],
        "claims": [{
            "id": "C01",
            "quote": "原文引用一句话。",
            "type": "数字",
            "verdict": "部分真实",
            "axis": "yellow",
            "attribution": "direct_link",
            "primary_source": True,
            "source_consistent": True,
            "independently_verified": False,
            "single_source": True,
            "denominator": "全文 3 处数字",
            "window": "2026-09",
            "evidence_refs": ["EV-0001", "EV-0002"],
            "notes": "可核部分已核。",
        }],
        "channels": {
            "wechat": {"attempted": True, "success": True, "note": "原文 200"},
            "official": {"attempted": True, "success": False, "note": "403"},
            "archive": {"attempted": True, "success": False, "note": "无快照"},
        },
        "convergence": "未发现同源洗稿。",
        "timeline": "发布时间线一致。",
        "recompute": ["3 处数字中 1 处可复算。"],
        "account_note": "官方公众号，可问责。",
        "blocked_items": [],
        "pending": ["待补：原始报告全文。"],
        "selfcheck": ["原文未修改，SHA-256 与 manifest 一致。"],
        "score": "7.5 / 10",
        "deductions": "关键数字未独立证实（−0.5）。",
        "final": "`partial`：核心声明部分真实。",
    }


def valid_reuse_spec():
    return {
        "schema": "reuse_spec_v5",
        "slug": "sample-slug",
        "source_sha": _sha("b"),
        "grade": "medium",
        "one_liner": "一套六步推演框架，可改写为决策清单。",
        "assets": [{
            "asset_id": "A01",
            "kind": "methodology",
            "title": "六步推演框架",
            "summary": "从分化带判断到行动清单的六步框架。",
            "source_refs": ["L12-L20"],
            "rights": {"rights_class": "reference_rewrite_only", "obligations": ["用自己的话重写"]},
            "reuse_mode": "rewrite_reference",
            "effort": "low",
        }],
        "skill_candidates": [{
            "route": "A",
            "confidence": "medium",
            "suggested_name": "spiral-strategy-framework",
            "stages": ["诊断", "推演", "落地"],
            "status": "candidate",
            "rationale": "有步骤与检查清单，可做成操作方法论 skill。",
        }],
        "graph": {
            "entities": [{"type": "Method", "name": "SPIRAL 六步推演", "source_refs": ["L5"]}],
            "relations": [{"type": "extends", "target": "other-slug", "evidence_refs": ["L30-L40"]}],
        },
        "blocked_refs": [],
    }


def valid_graph_node():
    return {
        "record_type": "node",
        "id": "method:spiral",
        "type": "Method",
        "label": "SPIRAL 六步推演",
        "provenance": {
            "source_slug": "sample-slug", "source_sha": _sha("c"), "span": "L12-L20",
            "evidence_ref": "EV-0001", "verdict": "n/a", "confidence": "medium", "version": "v5",
        },
    }


def valid_graph_edge():
    return {
        "record_type": "edge",
        "id": "edge:spiral-extends-other",
        "type": "extends",
        "from": "method:spiral",
        "to": "method:other",
        "provenance": {
            "source_slug": "sample-slug", "source_sha": _sha("c"), "span": "L30-L40",
            "evidence_ref": "EV-0002", "verdict": "部分真实", "confidence": "low", "version": "v5",
        },
    }


def invalid_cases():
    """Returns [(schema_key, case_name, instance), ...] -- every one MUST be rejected."""
    out = []
    dd = valid_dd_spec()

    x = copy.deepcopy(dd); del x["final"]
    out.append(("dd_spec", "dd missing required field final", x))

    x = copy.deepcopy(dd); x["claims"][0]["verdict"] = "maybe"
    out.append(("dd_spec", "dd illegal verdict enum", x))

    x = copy.deepcopy(dd); x["source_sha"] = "abc123"
    out.append(("dd_spec", "dd bad source_sha pattern", x))

    x = copy.deepcopy(dd); x["unexpected"] = 1
    out.append(("dd_spec", "dd additional top-level property", x))

    x = copy.deepcopy(dd); x["channels"] = {"wechat": {"attempted": True, "success": True}}
    out.append(("dd_spec", "dd fewer than 3 channels", x))

    x = copy.deepcopy(dd); x["claims"][0]["evidence_refs"] = ["https://example.com"]
    out.append(("dd_spec", "dd evidence_refs must be evidence ids", x))

    x = copy.deepcopy(dd); x["axes"]["facts"] = "purple"
    out.append(("dd_spec", "dd illegal axis colour", x))

    re_ = valid_reuse_spec()

    x = copy.deepcopy(re_); del x["assets"]
    out.append(("reuse_spec", "reuse missing assets", x))

    x = copy.deepcopy(re_); x["assets"][0]["reuse_mode"] = "free"
    out.append(("reuse_spec", "reuse illegal reuse_mode", x))

    x = copy.deepcopy(re_); x["assets"][0]["source_refs"] = []
    out.append(("reuse_spec", "reuse asset without source_refs", x))

    x = copy.deepcopy(re_); x["assets"][0]["rights"]["rights_class"] = "public_domain"
    out.append(("reuse_spec", "reuse illegal rights_class", x))

    x = copy.deepcopy(re_); x["skill_candidates"][0]["route"] = "Z"
    out.append(("reuse_spec", "reuse illegal skill route", x))

    x = copy.deepcopy(re_); x["skill_candidates"][0]["suggested_name"] = "Bad Name!"
    out.append(("reuse_spec", "reuse bad suggested_name pattern", x))

    x = copy.deepcopy(re_); x["graph"]["relations"][0]["type"] = "related_to"
    out.append(("reuse_spec", "reuse illegal relation type", x))

    gn = valid_graph_node()
    x = copy.deepcopy(gn); del x["provenance"]
    out.append(("graph", "graph node missing provenance", x))

    x = copy.deepcopy(gn); x["attachments"] = []
    out.append(("graph", "graph node additional property", x))

    ge = valid_graph_edge()
    x = copy.deepcopy(ge); x["type"] = "links_to"
    out.append(("graph", "graph edge illegal relation enum", x))

    x = copy.deepcopy(ge); x["provenance"]["confidence"] = "certain"
    out.append(("graph", "graph edge illegal confidence", x))

    x = copy.deepcopy(ge); x["provenance"]["source_sha"] = "zzz"
    out.append(("graph", "graph edge bad source_sha", x))

    x = copy.deepcopy(ge); x["record_type"] = "hyperedge"
    out.append(("graph", "graph bad record_type", x))

    return out
