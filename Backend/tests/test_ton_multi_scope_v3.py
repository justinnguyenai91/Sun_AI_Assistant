# -*- coding: utf-8 -*-
"""KHOAN-TON-SCHEMA-AP-V3-V1 (M2): multi-value scope in the ticket round.

(a) ticket_adapter._build_frame: a scope key declared multi_value in the
ontology keeps every stated ticket item as one list (ticket order,
duplicates removed) with one nguyen_van per kept value; a single stated
value stays a single string, and a key without multi_value keeps the old
behaviour (the later item overwrites the earlier one). The list then
flows through the existing validator (hieu_cau._pham_vi) and scope
mapping (frame_scope_params) to the plan scope.

(b) ticket_schema.build_ticket_schema: pham_vi.gia_tri is a string enum,
the union of every ontology scope value code (ontology order, "" first),
plus the ticket-only scope key values declared in ontology
khung.phieu.pham_vi_them_gia_tri (xuoi/nguoc for huong_truy_vet, co
for cung_lo). One type per field, no anyOf. V4: no value is typed in
code any more; the enum is generated from the ontology alone.

(c) prompt_spec.yaml R3.5 now tells the model to add one pham_vi item
per stated value (same khoa), each with its own nguyen_van; the word
"array" is gone from the rule.

(d) The AP V1 anyOf in select_schema is gone: every scope key there is
a plain string enum again (checked in test_ton_schema_multi_value).

Pure Python, no network / LLM / DB. Expectations come from the de-bai
and from the ontology doc read here, never from copying product tables.
Run: python tests/test_ton_multi_scope_v3.py (from Backend).
Last line "DAT - 0 loi / N ca"."""
import copy
import io
import json
import os
import sys

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false", "REDIS_ENABLED": "false"})

from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner.hieu_cau import _pham_vi  # noqa: E402
from app.planner.ticket_schema import build_ticket_schema, ticket_stats  # noqa: E402
from app.planner.tool_selector import frame_scope_params  # noqa: E402
from app.yaml_chat import nap_chat  # noqa: E402

LOI = []
CA = [0]


def check(name, cond, extra=""):
    CA[0] += 1
    if not cond:
        LOI.append(name)
        print("LOI", name, extra)


def _load_yaml(name):
    with open(os.path.join(BACKEND, "app", "config", name), encoding="utf-8") as f:
        return yaml.safe_load(f)


TOOLS_DOC = _load_yaml("tools.yaml")
ONTOLOGY_DOC = _load_yaml("ontology.yaml")
KHUNG = ONTOLOGY_DOC.get("khung") or {}
PHAM_VI = KHUNG.get("pham_vi") or {}


def ticket(**over):
    base = {
        "loai_cau": "du_lieu", "cong_cu": "ton_kho", "chi_so": [], "y_dinh": "",
        "nha_may": "", "nha_may_nguyen_van": "",
        "thoi_gian": {"kieu": "khong_co", "nguyen_van": "", "don_vi": "",
                      "vi_tri": "", "so_nguyen_van": "", "ngay_nguyen_van": "",
                      "thang_nguyen_van": "", "nam_nguyen_van": "", "bat_dau": "",
                      "ket_thuc": "", "gio_bat_dau_nguyen_van": "",
                      "gio_ket_thuc_nguyen_van": "", "ca_nguyen_van": "",
                      "tu_nguyen_van": "", "den_nguyen_van": ""},
        "doi_tuong": [], "pham_vi": [], "chia_theo": [],
        "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
        "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
        "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
        "tham_chieu": "khong", "thieu": [],
        "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": [],
    }
    base.update(over)
    return base


def scope(khoa, gia_tri, nguyen_van):
    return {"khoa": khoa, "gia_tri": gia_tri, "nguyen_van": nguyen_van}


def frame_pham_vi(out):
    return (out.get("khung") or {}).get("pham_vi") or {}

# ---------------------------------------------------------------- (a) adapter
_t2 = ticket(pham_vi=[scope("nguon_ton", "tren_line", "tren line"),
                      scope("nguon_ton", "ncc", "o nha cung cap")])
_pv2 = frame_pham_vi(ta.to_legacy_obj(_t2))
check("a: two nguon_ton items become one list in ticket order",
      (_pv2.get("nguon_ton") or {}).get("gia_tri") == ["tren_line", "ncc"],
      json.dumps(_pv2, ensure_ascii=False))
check("a: the set of stated sources is {tren_line, ncc}",
      set((_pv2.get("nguon_ton") or {}).get("gia_tri") or []) == {"tren_line", "ncc"})
check("a: nguyen_van stays one span per kept value",
      (_pv2.get("nguon_ton") or {}).get("nguyen_van") == ["tren line", "o nha cung cap"],
      json.dumps(_pv2, ensure_ascii=False))

_t3 = ticket(pham_vi=[scope("nguon_ton", "tren_line", "tren line"),
                      scope("nguon_ton", "ncc", "o nha cung cap"),
                      scope("nguon_ton", "tren_line", "tren line nua")])
_pv3 = frame_pham_vi(ta.to_legacy_obj(_t3))
check("a: a repeated value is kept once, first span wins",
      (_pv3.get("nguon_ton") or {}).get("gia_tri") == ["tren_line", "ncc"]
      and (_pv3.get("nguon_ton") or {}).get("nguyen_van") == ["tren line", "o nha cung cap"],
      json.dumps(_pv3, ensure_ascii=False))

_t1 = ticket(pham_vi=[scope("nguon_ton", "ncc", "o nha cung cap")])
_pv1 = frame_pham_vi(ta.to_legacy_obj(_t1))
check("a: a single stated value stays a single string",
      (_pv1.get("nguon_ton") or {}).get("gia_tri") == "ncc"
      and (_pv1.get("nguon_ton") or {}).get("nguyen_van") == "o nha cung cap",
      json.dumps(_pv1, ensure_ascii=False))

_tn = ticket(pham_vi=[scope("loai_nhap", "mua", "nhap mua"),
                      scope("loai_nhap", "san_xuat", "nhap san xuat")])
_pvn = frame_pham_vi(ta.to_legacy_obj(_tn))
check("a: a key without multi_value keeps the later item only",
      (_pvn.get("loai_nhap") or {}).get("gia_tri") == "san_xuat"
      and (_pvn.get("loai_nhap") or {}).get("nguyen_van") == "nhap san xuat",
      json.dumps(_pvn, ensure_ascii=False))

# The flag, not the key name, drives the merge: a synthetic multi-value
# key merges, the same key without the flag overwrites.
_syn = {"khung": {"pham_vi": {
    "khoa_moi": {"multi_value": True, "cong_cu": ["ton_kho"],
                 "gia_tri": {"a": "A1", "b": "B1"}},
    "don": {"cong_cu": ["ton_kho"], "gia_tri": {"x": "X1", "y": "Y1"}}}}}
_syn_t = {"pham_vi": [scope("khoa_moi", "a", "a"), scope("khoa_moi", "b", "b"),
                      scope("don", "x", "x"), scope("don", "y", "y")],
          "thoi_gian": {"kieu": "khong_co", "nguyen_van": ""}}
_syn_pv = ta._build_frame(_syn_t, _syn).get("pham_vi") or {}
check("a: the multi_value flag merges a synthetic key too",
      (_syn_pv.get("khoa_moi") or {}).get("gia_tri") == ["a", "b"],
      json.dumps(_syn_pv, ensure_ascii=False))
check("a: the same frame keeps the later item for a plain key",
      (_syn_pv.get("don") or {}).get("gia_tri") == "y",
      json.dumps(_syn_pv, ensure_ascii=False))
_syn_off = copy.deepcopy(_syn)
_syn_off["khung"]["pham_vi"]["khoa_moi"].pop("multi_value")
_syn_pv_off = ta._build_frame(_syn_t, _syn_off).get("pham_vi") or {}
check("a: flag off, the same two items collapse to the later one",
      (_syn_pv_off.get("khoa_moi") or {}).get("gia_tri") == "b",
      json.dumps(_syn_pv_off, ensure_ascii=False))

# The merged frame flows through the validator and the scope mapping.
_cau = "ton tren line va o nha cung cap"
_pv_ok = _pham_vi(_pv2, PHAM_VI, "ton_kho", None, _cau, _cau)
check("a: the validator keeps the merged list",
      (_pv_ok.get("nguon_ton") or {}).get("gia_tri") == ["tren_line", "ncc"],
      json.dumps(_pv_ok, ensure_ascii=False))
_scope = frame_scope_params({"pham_vi": _pv_ok}, "ton_kho").get("_scope", {})
check("a: the list maps to the list of API codes",
      _scope.get("nguon_ton") == ["line-stock-report", "supplier-stock-report"],
      json.dumps(_scope, ensure_ascii=False))


# ---------------------------------------------------------------- (b) schema
REAL = build_ticket_schema()
PROPS = REAL.get("properties") or {}
_GIA_TRI = (PROPS.get("pham_vi") or {}).get("items", {}).get("properties", {}).get("gia_tri", {})
_expected = [""]
for _entry in PHAM_VI.values():
    for _code in ((_entry or {}).get("gia_tri") or {}):
        if str(_code) not in _expected:
            _expected.append(str(_code))
for _values in ((KHUNG.get("phieu") or {}).get("pham_vi_them_gia_tri") or {}).values():
    for _free in (_values or []):
        if str(_free) not in _expected:
            _expected.append(str(_free))
check("b: gia_tri is a string enum, one type, no anyOf",
      _GIA_TRI.get("type") == "string" and "anyOf" not in _GIA_TRI and "oneOf" not in _GIA_TRI,
      json.dumps(_GIA_TRI, ensure_ascii=False))
check("b: gia_tri enum is the union of ontology scope values in ontology order",
      _GIA_TRI.get("enum") == _expected,
      json.dumps(_GIA_TRI.get("enum"), ensure_ascii=False))
check("b: the union covers every ontology scope key's values",
      all(str(_c) in (_GIA_TRI.get("enum") or [])
          for _e in PHAM_VI.values() for _c in ((_e or {}).get("gia_tri") or {})),
      json.dumps(_GIA_TRI.get("enum"), ensure_ascii=False))
check("b: the ticket-only free values stay accepted (trace tickets)",
      all(_v in (_GIA_TRI.get("enum") or []) for _v in ("xuoi", "nguoc", "co")))
check("b: enum tail is the V3 tail, same values and order (V3 == V4)",
      (_GIA_TRI.get("enum") or [])[-3:] == ["xuoi", "nguoc", "co"],
      json.dumps(_GIA_TRI.get("enum"), ensure_ascii=False))
# The ticket-only values follow the fake ontology too: drop one, it
# goes; add one, it appears. No value is typed in code any more.
_mut_them_drop = copy.deepcopy(ONTOLOGY_DOC)
_mut_them_drop["khung"]["phieu"]["pham_vi_them_gia_tri"]["huong_truy_vet"] = ["xuoi"]
_drop_them_enum = build_ticket_schema(TOOLS_DOC, _mut_them_drop)["properties"]["pham_vi"]["items"]["properties"]["gia_tri"].get("enum") or []
check("b: dropping 'nguoc' from the fake ontology drops it from the enum",
      "nguoc" not in _drop_them_enum and "xuoi" in _drop_them_enum,
      json.dumps(_drop_them_enum, ensure_ascii=False))
_mut_them_add = copy.deepcopy(ONTOLOGY_DOC)
_mut_them_add["khung"]["phieu"]["pham_vi_them_gia_tri"]["huong_truy_vet"] = ["xuoi", "nguoc", "moi_huong_xyz"]
_add_them_enum = build_ticket_schema(TOOLS_DOC, _mut_them_add)["properties"]["pham_vi"]["items"]["properties"]["gia_tri"].get("enum") or []
check("b: adding a value to the fake ontology adds it to the enum",
      "moi_huong_xyz" in _add_them_enum,
      json.dumps(_add_them_enum, ensure_ascii=False))
check("b: the whole ticket schema still has no or-branch",
      ticket_stats(REAL)["or_count"] == 0)

# The enum follows the ontology: add a value, it appears; drop one, it goes.
_mut_add = copy.deepcopy(ONTOLOGY_DOC)
_mut_add["khung"]["pham_vi"]["nguon_ton"]["gia_tri"]["moi_xyz"] = "X1"
_add_enum = build_ticket_schema(TOOLS_DOC, _mut_add)["properties"]["pham_vi"]["items"]["properties"]["gia_tri"].get("enum") or []
check("b: adding an ontology value adds it to the enum", "moi_xyz" in _add_enum,
      json.dumps(_add_enum, ensure_ascii=False))
_mut_drop = copy.deepcopy(ONTOLOGY_DOC)
_mut_drop["khung"]["pham_vi"]["nguon_ton"]["gia_tri"].pop("ncc")
_drop_enum = build_ticket_schema(TOOLS_DOC, _mut_drop)["properties"]["pham_vi"]["items"]["properties"]["gia_tri"].get("enum") or []
check("b: dropping an ontology value drops it from the enum", "ncc" not in _drop_enum,
      json.dumps(_drop_enum, ensure_ascii=False))

# ---------------------------------------------------------------- (c) prompt
with open(os.path.join(BACKEND, "app", "config", "prompt_spec.yaml"), encoding="utf-8") as _f:
    _spec = nap_chat(_f) or {}


def _find_rule(node):
    if isinstance(node, dict):
        if node.get("id") == "R3.5":
            return node.get("text") or ""
        for _v in node.values():
            _hit = _find_rule(_v)
            if _hit:
                return _hit
    elif isinstance(node, list):
        for _v in node:
            _hit = _find_rule(_v)
            if _hit:
                return _hit
    return ""


_r35 = _find_rule(_spec)
check("c: R3.5 states one pham_vi item per stated value",
      _r35 == "Fill a scope value when the message states one from the chosen tool's scope list (`pham_vi`). "
               "Infer from meaning: loai_nhap supplier=mua, production=san_xuat; loai_doi_tac customer=khach_hang, supplier-return=nha_cung_cap, internal=noi_bo; unstated empty. "
               "Fill `hien_thi` only when this message asks. "
               "A multi-value scope key with several values stated gets one pham_vi item per value (same khoa), each with its own nguyen_van.",
      _r35)
check("c: R3.5 no longer uses the word array", "array" not in _r35.lower(), _r35)

print(("DAT — 0 loi / %d ca" % CA[0]) if not LOI else ("HONG — %d loi / %d ca: %s" % (len(LOI), CA[0], LOI[:8])))
sys.exit(1 if LOI else 0)

