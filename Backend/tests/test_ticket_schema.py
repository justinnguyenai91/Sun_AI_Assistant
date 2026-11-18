# -*- coding: utf-8 -*-
"""M3G-PHIEU1: the shared "phieu hieu cau" ticket schema is generated
from config.

Pure Python, no network / LLM / DB. Expectations come from de-bai.md
and kem/SCHEMA-TONG-0611.md section 2; enum expectations are recomputed
from tools.yaml / ontology.yaml read here with yaml, never from copying
the product module's own lists (except loai_cau, whose 10 values
de-bai prescribes writing in the test from SCHEMA-TONG section 2).
Cases:
  S  schema shape: every object has additionalProperties:false and
     requires all its properties, exactly one type per field, no
     anyOf/oneOf/allOf/$ref, no null type
  T  ticket_stats on the real schema: or_count 0, optional_count 0,
     has_ref False, 3000 <= chars <= 9000
  C  enums match independent sources: loai_cau (10 values),
     cong_cu (live tools + so_man_hinh), chi_so, thoi_gian_kieu,
     doi_tuong_loai, pham_vi_khoa, chia_theo; ticket_enums agrees
     with the schema itself
  M  mutations on a COPY of the schema: +anyOf -> or_count >= 1;
     drop a required field -> optional_count >= 1; +$ref -> has_ref
  D  describe_ticket_format: names every top-level field, <= 1800
     chars, deterministic, follows an enum change in a schema copy
Run: python tests/test_ticket_schema.py (from Backend). Last line
"DAT - 0 loi / N ca"."""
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

from app.ai import phep_tinh as _calc  # noqa: E402
from app.planner import tool_selector  # noqa: E402
from app.planner.factory_registry import LIVE_MAP  # noqa: E402
from app.planner.ticket_schema import (  # noqa: E402
    build_ticket_schema,
    describe_ticket_format,
    ticket_enums,
    ticket_stats,
)

LOI = []
CA = [0]


def check(name, cond):
    CA[0] += 1
    if not cond:
        LOI.append(name)
        print("SAI:", name)


def _load_yaml(name):
    with open(os.path.join(BACKEND, "app", "config", name), encoding="utf-8") as f:
        return yaml.safe_load(f)


TOOLS_DOC = _load_yaml("tools.yaml")
ONTOLOGY_DOC = _load_yaml("ontology.yaml")
KHUNG = ONTOLOGY_DOC.get("khung") or {}
PHIEU = KHUNG.get("phieu") or {}

REAL = build_ticket_schema()
PROPS = REAL.get("properties") or {}

# ---------------------------------------------------------------- S: shape
FORBIDDEN = ("anyOf", "oneOf", "allOf", "$ref")


def _walk(node, fn):
    fn(node)
    if isinstance(node, dict):
        for value in node.values():
            _walk(value, fn)
    elif isinstance(node, list):
        for value in node:
            _walk(value, fn)


shape_bad = []


def _shape(node):
    if isinstance(node, dict):
        if any(k in node for k in FORBIDDEN):
            shape_bad.append("forbidden key in %r" % (node,))
        if "type" in node and (not isinstance(node["type"], str) or node["type"] == "null"):
            shape_bad.append("bad type %r" % (node.get("type"),))
        if isinstance(node.get("enum"), list) and "null" in node["enum"]:
            shape_bad.append("null in enum")
        if node.get("type") == "object":
            if node.get("additionalProperties") is not False:
                shape_bad.append("object without additionalProperties:false")
            props = node.get("properties") or {}
            if set(node.get("required") or []) != set(props):
                shape_bad.append("required != properties for %r" % (sorted(props),))


_walk(REAL, _shape)
check("S1 no forbidden keyword, no null type, every object closed and fully required", shape_bad == [])
if shape_bad:
    print("shape problems:", shape_bad[:5])
TOP_FIELDS = ["loai_cau", "cong_cu", "chi_so", "y_dinh", "nha_may", "nha_may_nguyen_van", "thoi_gian", "doi_tuong", "pham_vi", "chia_theo", "dims_mode", "detail", "sap_xep", "phep_tinh", "hien_thi", "tham_chieu", "thieu", "nguong", "chua_hieu"]
check("S2 top-level fields are exactly the 19 ticket fields (KHOAN-PROMPT-GON-DOT13-V2 E300: detail added after dims_mode)", list(PROPS) == TOP_FIELDS)
check("S3 top level is a closed object requiring all fields", REAL.get("type") == "object" and REAL.get("additionalProperties") is False and list(REAL.get("required") or []) == TOP_FIELDS)

TIME_FIELDS = ["kieu", "nguyen_van", "don_vi", "vi_tri", "ngay_tuan", "so_nguyen_van", "ngay_nguyen_van", "thang_nguyen_van", "nam_nguyen_van", "chot", "bat_dau", "ket_thuc", "gio_bat_dau_nguyen_van", "gio_ket_thuc_nguyen_van", "ca_nguyen_van", "tu_nguyen_van", "den_nguyen_van"]
check("S4 thoi_gian is a flat object of 17 string fields", list((PROPS["thoi_gian"].get("properties") or {})) == TIME_FIELDS and all((PROPS["thoi_gian"]["properties"][f].get("type") == "string") for f in TIME_FIELDS))
check("S5 doi_tuong items require loai + nguyen_van", list((PROPS["doi_tuong"]["items"].get("properties") or {})) == ["loai", "nguyen_van"] and PROPS["doi_tuong"]["items"].get("required") == ["loai", "nguyen_van"])
check("S6 pham_vi items require khoa + gia_tri + nguyen_van, both strings", list((PROPS["pham_vi"]["items"].get("properties") or {})) == ["khoa", "gia_tri", "nguyen_van"] and PROPS["pham_vi"]["items"].get("required") == ["khoa", "gia_tri", "nguyen_van"] and PROPS["pham_vi"]["items"]["properties"]["gia_tri"].get("type") == "string" and PROPS["pham_vi"]["items"]["properties"]["nguyen_van"].get("type") == "string")
check("S7 sap_xep / phep_tinh / hien_thi / nguong / chua_hieu shapes", PROPS["sap_xep"]["properties"].get("so_luong_nguyen_van", {}).get("type") == "string" and PROPS["phep_tinh"]["properties"].get("muc_tieu_nguyen_van", {}).get("type") == "string" and PROPS["hien_thi"]["properties"].get("an_cot", {}).get("type") == "array" and PROPS["nguong"]["properties"].get("nguyen_van", {}).get("type") == "array" and PROPS["chua_hieu"]["items"].get("required") == ["nguyen_van", "loai"])

# ---------------------------------------------------------------- T: stats
STATS = ticket_stats(REAL)
print("STATS real ticket schema:", STATS)
check("T1 or_count == 0", STATS["or_count"] == 0)
check("T2 optional_count == 0", STATS["optional_count"] == 0)
check("T3 has_ref is False", STATS["has_ref"] is False)
check("T4 3000 <= chars <= 9000", 3000 <= STATS["chars"] <= 9000)
check("T5 chars matches compact dump", STATS["chars"] == len(json.dumps(REAL, ensure_ascii=False, separators=(",", ":"))))
check("T6 stats counts oneOf too", ticket_stats({"oneOf": [{"type": "string"}, {"type": "integer"}]})["or_count"] == 1)

# ---------------------------------------------------------------- C: enums
ENUMS = ticket_enums()
YAML_TOOLS = [t.get("name") for t in (TOOLS_DOC.get("tools") or []) if isinstance(t, dict) and t.get("name")]
LIVE_TOOLS = [str(t["name"]) for t in tool_selector.tools()]
check("C1 loai_cau is the 10 SCHEMA-TONG section 2 values in order", ENUMS["loai_cau"] == ["du_lieu", "ve_ket_qua", "huong_dan", "chao_hoi", "gop_y", "khai_niem", "hoi_lai", "khai_bao", "lenh_nguong", "ngoai_pham_vi"])
check("C2 cong_cu is live tools + so_man_hinh, empty first", set(ENUMS["cong_cu"]) == {""} | (set(YAML_TOOLS) & set(LIVE_TOOLS)) | {"so_man_hinh"} and ENUMS["cong_cu"][0] == "")
check("C3 chi_so is ontology metrics + chi_so_them", set(ENUMS["chi_so"]) == set(ONTOLOGY_DOC.get("metrics") or {}) | set(KHUNG.get("chi_so_them") or []))
check("C4 thoi_gian_kieu is ontology khung keys", set(ENUMS["thoi_gian_kieu"]) == set(KHUNG.get("thoi_gian_kieu") or {}))
check("C5 doi_tuong_loai is ontology keys + man_hinh", set(ENUMS["doi_tuong_loai"]) == set(KHUNG.get("doi_tuong_loai") or {}) | set(PHIEU.get("doi_tuong_loai_them") or []))
check("C6 pham_vi_khoa is ontology keys + pham_vi_them", set(ENUMS["pham_vi_khoa"]) == set(KHUNG.get("pham_vi") or {}) | set(PHIEU.get("pham_vi_them") or []))
_all_group_by = set()
for _t in (TOOLS_DOC.get("tools") or []):
    _all_group_by |= set(_t.get("group_by") or [])
check("C7 chia_theo is group_by of every yaml tool + dimensions", set(ENUMS["chia_theo"]) == _all_group_by | set(ONTOLOGY_DOC.get("dimensions") or {}))
check("C8 y_dinh / tham_chieu / thieu come from khung.phieu", ENUMS["y_dinh"] == [""] + list(PHIEU.get("y_dinh") or []) and ENUMS["tham_chieu"] == list(PHIEU.get("tham_chieu") or []) and ENUMS["thieu"] == list(PHIEU.get("thieu") or []))
# KHOAN-B8 (owner rule H62): nha_may offers the factory SCOPE — empty, each single
# LIVE_MAP key, then every '+'-combination of distinct keys in LIVE_MAP order.
check("C9 nha_may is the scope values of LIVE_MAP, empty first", ENUMS["nha_may"][0] == "" and ENUMS["nha_may"][1:1 + len(LIVE_MAP)] == list(LIVE_MAP) and "+".join(LIVE_MAP) in ENUMS["nha_may"] and all(v == "" or (set(v.split("+")) <= set(LIVE_MAP) and len(set(v.split("+"))) == len(v.split("+"))) for v in ENUMS["nha_may"]))
check("C10 sap_xep / phep_tinh / hien_thi / nguong / chua_hieu enums", ENUMS["sap_xep_chieu"] == [""] + list(KHUNG.get("sap_xep") or []) and ENUMS["phep_tinh_loai"] == [""] + [str(x) for x in _calc.LOAI] and ENUMS["hien_thi_ten_ma"] == [""] + list((KHUNG.get("hien_thi") or {}).get("ten_ma") or []) and ENUMS["hien_thi_bieu_do"] == [""] + list((KHUNG.get("hien_thi") or {}).get("bieu_do") or []) and ENUMS["nguong_che_do"] == [""] + list((KHUNG.get("lenh_nguong") or {}).get("che_do") or []) and ENUMS["chua_hieu_loai"] == list(KHUNG.get("chua_hieu_loai") or []))
_FROM_SCHEMA = {
    "loai_cau": PROPS["loai_cau"]["enum"],
    "cong_cu": PROPS["cong_cu"]["enum"],
    "chi_so": PROPS["chi_so"]["items"]["enum"],
    "y_dinh": PROPS["y_dinh"]["enum"],
    "nha_may": PROPS["nha_may"]["enum"],
    "thoi_gian_kieu": PROPS["thoi_gian"]["properties"]["kieu"]["enum"],
    "doi_tuong_loai": PROPS["doi_tuong"]["items"]["properties"]["loai"]["enum"],
    "pham_vi_khoa": PROPS["pham_vi"]["items"]["properties"]["khoa"]["enum"],
    "chia_theo": PROPS["chia_theo"]["items"]["enum"],
    "sap_xep_chieu": PROPS["sap_xep"]["properties"]["chieu"]["enum"],
    "phep_tinh_loai": PROPS["phep_tinh"]["properties"]["loai"]["enum"],
    "hien_thi_ten_ma": PROPS["hien_thi"]["properties"]["ten_ma"]["enum"],
    "hien_thi_bieu_do": PROPS["hien_thi"]["properties"]["bieu_do"]["enum"],
    "tham_chieu": PROPS["tham_chieu"]["enum"],
    "thieu": PROPS["thieu"]["items"]["enum"],
    "nguong_che_do": PROPS["nguong"]["properties"]["che_do"]["enum"],
    "chua_hieu_loai": PROPS["chua_hieu"]["items"]["properties"]["loai"]["enum"],
}
check("C11 ticket_enums agrees with the schema itself, key by key", ENUMS == _FROM_SCHEMA)
PASSED = build_ticket_schema(TOOLS_DOC, ONTOLOGY_DOC)
check("C12 passed docs: cong_cu covers every yaml tool (no live filter)", set(PASSED["properties"]["cong_cu"]["enum"]) == {""} | set(YAML_TOOLS) | {"so_man_hinh"})

# M3G-DIEU-PHOI-2 (root cause 1): the time descriptor fields carry enums
# generated from ontology khung.thoi_gian_kieu, so the model is told the
# code values instead of copying the verbatim phrase into them.
_TG = KHUNG.get("thoi_gian_kieu") or {}
_TP = PROPS["thoi_gian"]["properties"]
check("C13 time descriptor fields are enums from ontology thoi_gian_kieu",
      _TP["don_vi"]["enum"] == [""] + list(dict.fromkeys(list((_TG.get("ky_lich") or {}).get("don_vi") or []) + list((_TG.get("gan_day") or {}).get("don_vi") or [])))
      and _TP["vi_tri"]["enum"] == [""] + list(dict.fromkeys(list((_TG.get("ky_lich") or {}).get("vi_tri") or []) + list(((_TG.get("trong_ngay") or {}).get("ngay") or {}).get("vi_tri") or []) + list(((_TG.get("ca") or {}).get("ngay") or {}).get("vi_tri") or [])))
      and _TP["bat_dau"]["enum"] == [""] + list((_TG.get("trong_ngay") or {}).get("bat_dau") or [])
      and _TP["ket_thuc"]["enum"] == [""] + list((_TG.get("trong_ngay") or {}).get("ket_thuc") or [])
      and _TP["chot"]["enum"] == [""] + list((_TG.get("ngay_ten") or {}).get("chot") or []))
_onto_mut = copy.deepcopy(ONTOLOGY_DOC)
_onto_mut["khung"]["thoi_gian_kieu"]["trong_ngay"]["bat_dau"] = ["ma_moi_xyz"]
check("C14 descriptor enum follows an ontology change",
      build_ticket_schema(TOOLS_DOC, _onto_mut)["properties"]["thoi_gian"]["properties"]["bat_dau"]["enum"] == ["", "ma_moi_xyz"])
_onto_mut_dk = copy.deepcopy(ONTOLOGY_DOC)
_onto_mut_dk["khung"]["thoi_gian_kieu"]["ngay_ten"]["chot"] = ["ma_moi_xyz"]
check("C15 chot descriptor enum follows an ontology change",
      build_ticket_schema(TOOLS_DOC, _onto_mut_dk)["properties"]["thoi_gian"]["properties"]["chot"]["enum"] == ["", "ma_moi_xyz"])

# ---------------------------------------------------------------- M: mutations
_mut_any = copy.deepcopy(REAL)
_mut_any["properties"]["loai_cau"]["anyOf"] = [{"type": "string"}, {"type": "integer"}]
check("M1 +anyOf on a copy -> or_count >= 1", ticket_stats(_mut_any)["or_count"] >= 1)
_mut_opt = copy.deepcopy(REAL)
_mut_opt["required"].remove("cong_cu")
check("M2 drop a required field on a copy -> optional_count >= 1", ticket_stats(_mut_opt)["optional_count"] >= 1)
_mut_ref = copy.deepcopy(REAL)
_mut_ref["properties"]["chi_so"]["$ref"] = "#/definitions/chi_so"
check("M3 +$ref on a copy -> has_ref is True", ticket_stats(_mut_ref)["has_ref"] is True)
check("M4 mutations left the real schema clean", ticket_stats(REAL)["or_count"] == 0 and ticket_stats(REAL)["optional_count"] == 0 and ticket_stats(REAL)["has_ref"] is False)

# ---------------------------------------------------------------- D: describe
DESC = describe_ticket_format(REAL)
print("DESC len:", len(DESC))
check("D1 description names every top-level field", all(("\n" + f + ":") in ("\n" + DESC) for f in TOP_FIELDS))
# KHOAN-B16 B5: the description lists EVERY enum value (no "+N more"),
# so it is longer than the old 1800 cap written for truncated enums.
check("D2 description is at most 3000 chars", len(DESC) <= 3000)
check("D3 description is deterministic", describe_ticket_format(REAL) == DESC and describe_ticket_format() == DESC)
_mut_desc = copy.deepcopy(REAL)
_mut_desc["properties"]["loai_cau"]["enum"] = list(_mut_desc["properties"]["loai_cau"]["enum"]) + ["gia_tri_moi_xyz"]
check("D4 description follows an enum change in a schema copy", describe_ticket_format(_mut_desc) != DESC)
_mut_desc2 = copy.deepcopy(REAL)
_mut_desc2["properties"]["thoi_gian"]["properties"]["kieu"]["enum"] = ["kieu_moi_xyz"] + list(_mut_desc2["properties"]["thoi_gian"]["properties"]["kieu"]["enum"][1:])
check("D5 description follows a nested enum change too", describe_ticket_format(_mut_desc2) != DESC)

print(("DAT — 0 loi / %d ca" % CA[0]) if not LOI else ("HONG — %d loi / %d ca: %s" % (len(LOI), CA[0], LOI[:8])))
sys.exit(1 if LOI else 0)
