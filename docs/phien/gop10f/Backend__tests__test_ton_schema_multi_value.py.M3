# -*- coding: utf-8 -*-
"""KHOAN-TON-SCHEMA-AP-V3-V1 (M2): the AP V1 anyOf is removed from the
selection schema.

A scope key declared multi-value in the ontology no longer gets gia_tri
as anyOf(string enum, array of the same enum) in select_schema.py: every
scope key keeps the single string enum there, and several stated values
are written as one ticket item per value (prompt_spec.yaml R3.5). The
validator (hieu_cau._pham_vi) still accepts a list for a multi-value key,
so this file keeps checking the frame path end to end: a stated list
reaches pham_vi as a list and maps to the list of API codes in the plan
scope.

Pure Python, no network / LLM / DB. Expectations come from hand-built
config docs and from the ontology doc itself, never from copying product
tables. Run: python tests/test_ton_schema_multi_value.py (from Backend).
Last line "DAT - 0 loi / N ca"."""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false", "REDIS_ENABLED": "false"})

from app.planner.select_schema import build_select_schema  # noqa: E402
from app.planner.hieu_cau import _pham_vi  # noqa: E402
from app.planner.tool_selector import frame_scope_params  # noqa: E402
from app.yaml_chat import nap_chat  # noqa: E402

LOI = []
CA = [0]


def check(name, cond, extra=""):
    CA[0] += 1
    if not cond:
        LOI.append(name)
        print("LOI", name, extra)


def validate(value, schema):
    """True when value fits the small schema subset used here."""
    if not isinstance(schema, dict):
        return True
    if "anyOf" in schema:
        return any(validate(value, b) for b in schema["anyOf"])
    if "enum" in schema and value not in schema["enum"]:
        return False
    t = schema.get("type")
    if t == "object":
        if not isinstance(value, dict):
            return False
        props = schema.get("properties") or {}
        for req in schema.get("required") or []:
            if req not in value:
                return False
        for key, sub in props.items():
            if key in value and not validate(value[key], sub):
                return False
        return True
    if t == "array":
        return isinstance(value, list) and all(validate(x, schema.get("items") or {}) for x in value)
    if t == "string":
        return isinstance(value, str)
    return True


def tools_doc():
    return {"common_args": {"factory": "factory code"},
            "tools": [{"name": "alpha", "group_by": [], "extra": {}}]}


def ontology_doc(multi_key="da_nguon"):
    pham_vi = {
        multi_key: {"gia_tri": {"a": "A1", "b": "B1", "c": "C1"},
                    "cong_cu": ["alpha"], "multi_value": True},
        "don": {"gia_tri": {"x": "X1", "y": "Y1"}, "cong_cu": ["alpha"]},
        "rong": {"cong_cu": ["alpha"]},
        "da_khong_gia_tri": {"multi_value": True, "cong_cu": ["alpha"]},
    }
    return {"metrics": {}, "dimensions": {}, "khung": {"pham_vi": pham_vi}}


def pham_vi_props(schema):
    return schema["properties"]["khung"]["properties"]["pham_vi"]["properties"]


# ---------------------------------------------------------------- synthetic
syn = build_select_schema(tools_doc(), ontology_doc())
syn_pv = pham_vi_props(syn)
check("multi key: gia_tri is a plain string enum (no anyOf since V3)",
      syn_pv["da_nguon"]["properties"]["gia_tri"] == {"type": "string", "enum": ["a", "b", "c"]},
      json.dumps(syn_pv["da_nguon"], ensure_ascii=False))
check("plain key: gia_tri stays a single string enum",
      syn_pv["don"]["properties"]["gia_tri"] == {"type": "string", "enum": ["x", "y"]})
check("key without values: gia_tri stays a plain string",
      syn_pv["rong"]["properties"]["gia_tri"] == {"type": "string"})
check("multi key without values: plain string",
      syn_pv["da_khong_gia_tri"]["properties"]["gia_tri"] == {"type": "string"})
check("no scope key carries anyOf",
      all("anyOf" not in props["properties"]["gia_tri"] for props in syn_pv.values()),
      json.dumps(syn_pv, ensure_ascii=False))

# The selection schema no longer varies with the flag: with or without
# multi_value every scope key is a plain string enum, and a list never
# fits any of them there (lists live in the ticket/frame path, not here).
_noflag = ontology_doc()
_noflag["khung"]["pham_vi"]["da_nguon"].pop("multi_value")
_noflag_pv = pham_vi_props(build_select_schema(tools_doc(), _noflag))
check("flag off: multi key is still a single string enum",
      _noflag_pv["da_nguon"]["properties"]["gia_tri"] == {"type": "string", "enum": ["a", "b", "c"]})
check("flag off: a list still does not fit the key",
      not validate({"gia_tri": ["a", "b"], "nguyen_van": "a b"}, _noflag_pv["da_nguon"]))
_moved = ontology_doc(multi_key="khoa_khac")
_moved_pv = pham_vi_props(build_select_schema(tools_doc(), _moved))
check("flag moved: the other key is a plain string enum too",
      _moved_pv["khoa_khac"]["properties"]["gia_tri"] == {"type": "string", "enum": ["a", "b", "c"]})
check("flag moved: no key carries anyOf",
      all("anyOf" not in props["properties"]["gia_tri"] for props in _moved_pv.values()))

# The emitted values fit / do not fit the schema as the rule requires.
# Since V3 a list fits no scope key in the selection schema; single
# values fit, unknown values fail.
_multi = syn_pv["da_nguon"]
_plain = syn_pv["don"]
check("multi: a single value fits", validate({"gia_tri": "a", "nguyen_van": "a"}, _multi))
check("multi: a list of values does not fit", not validate({"gia_tri": ["a", "c"], "nguyen_van": "a c"}, _multi))
check("multi: a list with an unknown value fails", not validate({"gia_tri": ["a", "z"], "nguyen_van": "a z"}, _multi))
check("plain: a single value fits", validate({"gia_tri": "x", "nguyen_van": "x"}, _plain))
check("plain: a list fails", not validate({"gia_tri": ["x", "y"], "nguyen_van": "x y"}, _plain))

# ---------------------------------------------------------------- real config
# Before / after for EVERY scope key of the real ontology: the expected
# shape is rebuilt from the ontology doc itself (keys + multi_value flag).
with open(os.path.join(BACKEND, "app", "config", "ontology.yaml"), encoding="utf-8") as _f:
    _ONT = nap_chat(_f) or {}
_DM = (_ONT.get("khung") or {}).get("pham_vi") or {}
_real_pv = pham_vi_props(build_select_schema())
check("real config: every ontology scope key is in the schema",
      set(_real_pv) == set(_DM), json.dumps(sorted(_real_pv), ensure_ascii=False))
for _key, _entry in _DM.items():
    _vals = [str(k) for k in ((_entry or {}).get("gia_tri") or {})]
    _got = _real_pv[_key]["properties"]["gia_tri"]
    if _vals:
        check("real %s: plain string enum, no anyOf" % _key,
              _got == {"type": "string", "enum": _vals}, json.dumps(_got, ensure_ascii=False))
    else:
        check("real %s: no values, plain string" % _key,
              _got == {"type": "string"}, json.dumps(_got, ensure_ascii=False))
check("real config: only nguon_ton is multi-value",
      [k for k, e in _DM.items() if bool((e or {}).get("multi_value"))] == ["nguon_ton"])
check("real nguon_ton: enum keys are the three sources",
      _real_pv["nguon_ton"]["properties"]["gia_tri"]["enum"] == ["tren_line", "ncc", "nxt"])

# ---------------------------------------------------------------- ticket path
# The validator accepts a model-stated list for the multi-value key, and the
# list reaches the plan scope as the list of API codes (frame keeps keys).
_CAU = "Cho biet ton tren line va o nha cung cap thang 9"
_pv = _pham_vi({"nguon_ton": {"gia_tri": ["tren_line", "ncc"],
                              "nguyen_van": "tren line va o nha cung cap"}},
               _DM, "ton_kho", None, _CAU, _CAU)
check("hieu_cau: model-stated list is kept as a list",
      (_pv.get("nguon_ton") or {}).get("gia_tri") == ["tren_line", "ncc"],
      json.dumps(_pv, ensure_ascii=False))
_scope = frame_scope_params({"pham_vi": _pv}, "ton_kho").get("_scope", {})
check("scope: list maps to the list of API codes",
      _scope.get("nguon_ton") == ["line-stock-report", "supplier-stock-report"],
      json.dumps(_scope, ensure_ascii=False))
check("schema: each per-item value fits the real schema",
      validate({"gia_tri": "tren_line", "nguyen_van": "tren line"}, _real_pv["nguon_ton"])
      and validate({"gia_tri": "ncc", "nguyen_van": "o nha cung cap"}, _real_pv["nguon_ton"]))
check("schema: a list no longer fits the real schema (per-item form now)",
      not validate({"gia_tri": ["tren_line", "ncc"], "nguyen_van": "tren line va o nha cung cap"},
                   _real_pv["nguon_ton"]))
_pv1 = _pham_vi({"nguon_ton": {"gia_tri": "ncc", "nguyen_van": "o nha cung cap"}},
                _DM, "ton_kho", None, _CAU, _CAU)
check("hieu_cau: a single stated value stays a single string",
      (_pv1.get("nguon_ton") or {}).get("gia_tri") == "ncc", json.dumps(_pv1, ensure_ascii=False))
check("scope: single value maps to a single API code",
      frame_scope_params({"pham_vi": _pv1}, "ton_kho").get("_scope", {}).get("nguon_ton") == "supplier-stock-report")

print(("DAT — 0 loi / %d ca" % CA[0]) if not LOI else ("HONG — %d loi / %d ca: %s" % (len(LOI), CA[0], LOI[:8])))
sys.exit(1 if LOI else 0)

