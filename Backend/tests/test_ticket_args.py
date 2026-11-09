# -*- coding: utf-8 -*-
"""M3G-DUNG1: tool arguments built from the understanding ticket.

Pure Python, no network / LLM / DB. Expectations come from the task
contract (de-bai.md) and from hand-written tickets, never from copying
product tables or regexes. The lint enums below are built independently
from the live yaml docs plus sentence_kind / factory_registry /
phep_tinh, without going through ticket_args.
Cases:
  T  hand-written tickets: line/model/machine objects via loc_theo_cap,
     nhan/lo/serial -> code, man_hinh, unmapped object notes; scope
     value lookup (mua -> PURCHASE), null scope value, huong_truy_vet
     and cung_lo; group_by keep/drop and so_man_hinh; top-N and sort
     direction; phep_tinh, nguong, hien_thi; missing topic; empty
     ticket; determinism; small hand-built docs prove config-driven
  L  lint: check_routing(independent enums) is empty; every ROUTES
     handler exists and is callable; ROUTES has the 17 outer keys
  M  mutations: delete one ROUTES entry -> missing; add a strange
     entry -> extra; disable the huong_truy_vet handler -> the trace
     ticket loses "huong"
  X  vong 2: cross lint with ticket_schema.ticket_enums() is empty;
     dispatch "" for cong_cu/nha_may is a shared no-op; build with
     cong_cu "" / nha_may "" matches vong 1; deleting the "" cong_cu
     branch -> missing contains 'cong_cu:' (restored after)
Run: python tests/test_ticket_args.py (from Backend). Last line
"DAT - 0 loi / N ca"."""
import io
import itertools
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false", "REDIS_ENABLED": "false"})

import yaml  # noqa: E402
from app.ai import phep_tinh  # noqa: E402
from app.planner import factory_registry, sentence_kind, ticket_schema  # noqa: E402
from app.planner import ticket_args  # noqa: E402
from app.planner.select_schema import _live_tool_entries  # noqa: E402
from app.planner.ticket_args import ROUTES, build_tool_args, check_routing  # noqa: E402

LOI = []
CA = [0]


def check(name, cond):
    CA[0] += 1
    if not cond:
        LOI.append(name)
        print("LOI", name)


def _dedup(values):
    return list(dict.fromkeys(values))


def _load_docs():
    config = os.path.join(BACKEND, "app", "config")
    with open(os.path.join(config, "tools.yaml"), encoding="utf-8") as f:
        tools_doc = yaml.safe_load(f)
    with open(os.path.join(config, "ontology.yaml"), encoding="utf-8") as f:
        ontology_doc = yaml.safe_load(f)
    return tools_doc, ontology_doc


TOOLS_DOC, ONTOLOGY_DOC = _load_docs()


def _enums():
    """Routing enums built from the config sources, not ticket_args."""
    khung = ONTOLOGY_DOC["khung"]
    names = [t["name"] for t in TOOLS_DOC["tools"]]
    group_by = []
    for tool in TOOLS_DOC["tools"]:
        group_by.extend(tool.get("group_by") or [])
    return {
        "loai_cau": list(sentence_kind.SENTENCE_KINDS),
        "cong_cu": _dedup([""] + [t["name"] for t in _live_tool_entries(TOOLS_DOC, True)]
                          + list((khung.get("phieu") or {}).get("cong_cu_them") or [])),
        "chi_so": _dedup(list(ONTOLOGY_DOC["metrics"]) + khung["chi_so_them"]),
        "y_dinh": ["", "theo_doi", "so_sanh", "tim_nguyen_nhan", "bao_cao",
                  "kiem_tra_ke_hoach", "khac"],
        "nha_may": [""] + list(factory_registry.LIVE_MAP) + ["+".join(c) for n in range(2, len(factory_registry.LIVE_MAP) + 1) for c in itertools.combinations(factory_registry.LIVE_MAP, n)],  # KHOAN-B8/H62: combined scope values
        "thoi_gian_kieu": list(khung["thoi_gian_kieu"]),
        "doi_tuong_loai": list(khung["doi_tuong_loai"]) + ["man_hinh"],
        "pham_vi_khoa": list(khung["pham_vi"]) + ["huong_truy_vet", "cung_lo"],
        "chia_theo": _dedup(group_by + list(ONTOLOGY_DOC["dimensions"])),
        "sap_xep_chieu": [""] + list(khung["sap_xep"]),
        "phep_tinh_loai": [""] + list(phep_tinh.LOAI),
        "hien_thi_ten_ma": [""] + list(khung["hien_thi"]["ten_ma"]),
        "hien_thi_bieu_do": [""] + list(khung["hien_thi"]["bieu_do"]),
        "tham_chieu": ["khong", "cau_truoc", "ket_qua_tren_man"],
        "thieu": ["chu_de", "doi_tuong", "nha_may"],
        "nguong_che_do": [""] + list(khung["lenh_nguong"]["che_do"]),
        "chua_hieu_loai": list(khung["chua_hieu_loai"]),
    }


def _ticket(**overrides):
    ticket = {
        "loai_cau": "du_lieu", "cong_cu": "", "chi_so": [], "y_dinh": "",
        "nha_may": "", "nha_may_nguyen_van": "",
        "thoi_gian": {"kieu": "khong_co"}, "doi_tuong": [], "pham_vi": [],
        "chia_theo": [], "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
        "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
        "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
        "tham_chieu": "khong", "thieu": [],
        "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": [],
    }
    ticket.update(overrides)
    return ticket


def _obj(loai, nguyen_van):
    return {"loai": loai, "nguyen_van": nguyen_van}


def _scope(khoa, gia_tri):
    return {"khoa": khoa, "gia_tri": gia_tri, "nguyen_van": gia_tri}

# --- T: hand-written tickets ---

out = build_tool_args(_ticket(cong_cu="san_luong", nha_may="TMS",
    chi_so=["actual_production_qty"], doi_tuong=[_obj("line", "CA01")],
    chia_theo=["line"]))
check("T1 line object", out == {"tool": "san_luong",
    "args": {"factory": "TMS", "lineCode": "CA01",
             "chi_so": ["actual_production_qty"], "group_by": ["line"]},
    "missing": [], "notes": []})

out = build_tool_args(_ticket(cong_cu="san_luong", doi_tuong=[
    _obj("model", "M1"), _obj("may", "TMS-012-0001"), _obj("cong_doan", "CD1")]))
check("T2 model/machine/process", out["args"].get("modelCode") == "M1"
    and out["args"].get("equipmentCode") == "TMS-012-0001"
    and out["args"].get("processCode") == "CD1")

out = build_tool_args(_ticket(cong_cu="dem_serial", doi_tuong=[
    _obj("nhan", "TEM1"), _obj("lo", "LOT9"), _obj("serial", "SN1"),
    _obj("man_hinh", "MH-01"), _obj("tram", "TRAM1"), _obj("cua_toi", "x")]))
check("T3 code/screen/unmapped", out["args"].get("code") == "SN1"
    and out["args"].get("man_hinh") == "MH-01"
    and "unmapped_object:tram" in out["notes"]
    and "unmapped_object:cua_toi" in out["notes"])

out = build_tool_args(_ticket(cong_cu="nhap_kho", pham_vi=[
    _scope("loai_nhap", "mua"), _scope("loai_kiem_tra", "iqc")]))
check("T4 scope lookup", out["args"].get("loai_nhap") == "PURCHASE"
    and out["args"].get("loai_kiem_tra") == "IQC")

out = build_tool_args(_ticket(cong_cu="san_luong",
    pham_vi=[_scope("ca", "ca_ngay")]))
check("T5a null scope value", "ca" not in out["args"]
    and out["notes"] == ["scope_no_value:ca"])
out = build_tool_args(_ticket(cong_cu="san_luong", pham_vi=[_scope("ca", "ca_1")]))
check("T5b scope value", out["args"].get("ca") == "D001001")

trace = _ticket(cong_cu="truy_vet", nha_may="TMS", doi_tuong=[_obj("serial", "SN1")],
    pham_vi=[_scope("huong_truy_vet", "xuoi"), _scope("cung_lo", "co")])
out = build_tool_args(trace)
check("T6 trace", out["args"].get("code") == "SN1"
    and out["args"].get("huong") == "xuoi"
    and out["args"].get("cung_lo") == "co"
    and out["args"].get("factory") == "TMS")

out = build_tool_args(_ticket(cong_cu="san_luong", chia_theo=["line", "symptom"]))
check("T7a group_by keep/drop", out["args"].get("group_by") == ["line"]
    and out["notes"] == ["dropped_dimension:symptom"])
out = build_tool_args(_ticket(cong_cu="so_man_hinh", chia_theo=["line"]))
check("T7b so_man_hinh drops all", out["tool"] == "so_man_hinh"
    and "group_by" not in out["args"]
    and out["notes"] == ["dropped_dimension:line"])

out = build_tool_args(_ticket(cong_cu="loi",
    sap_xep={"chieu": "giam", "so_luong_nguyen_van": "top 5"}))
check("T8 top", out["args"].get("top") == 5 and out["args"].get("sap_xep") == "giam")

out = build_tool_args(_ticket(cong_cu="san_luong",
    phep_tinh={"loai": "tong", "muc_tieu_nguyen_van": "san luong"},
    nguong={"che_do": "ke_lai", "nguyen_van": ["vuot 100"]},
    hien_thi={"ten_ma": "ten", "bieu_do": "bar", "an_cot": []}))
check("T9 calc/threshold/display", out["args"].get("phep_tinh") ==
    {"loai": "tong", "muc_tieu": "san luong"}
    and out["args"].get("lenh_nguong") == {"che_do": "ke_lai", "nguyen_van": ["vuot 100"]}
    and out["args"].get("hien_thi") == {"ten_ma": "ten", "bieu_do": "bar", "an_cot": []})

out = build_tool_args(_ticket(loai_cau="du_lieu", cong_cu="", thieu=["doi_tuong"]))
check("T10a missing topic", out["tool"] == "" and out["missing"] == ["doi_tuong", "topic"])
out = build_tool_args(_ticket(loai_cau="ve_ket_qua", cong_cu=""))
check("T10b no topic for non-data", out["missing"] == [])

empty = _ticket(loai_cau="chao_hoi")
check("T11 empty/deterministic", build_tool_args(empty) ==
    {"tool": "", "args": {}, "missing": [], "notes": []}
    and build_tool_args(trace) == build_tool_args(trace))

# --- T12: small hand-built docs prove the build is config-driven ---
small_tools = {"tools": [{"name": "x_tool", "group_by": ["line"]}]}
small_ont = {"metrics": {}, "dimensions": {}, "khung": {
    "doi_tuong_loai": {"line": "line"}, "loc_theo_cap": {"line": "lineCode"},
    "pham_vi": {"loai_nhap": {"gia_tri": {"mua": "PURCHASE"}}}}}
out = build_tool_args(_ticket(cong_cu="x_tool", doi_tuong=[_obj("line", "CA01")],
    pham_vi=[_scope("loai_nhap", "mua")], chia_theo=["line", "model"]),
    small_tools, small_ont)
check("T12 config-driven", out["tool"] == "x_tool"
    and out["args"].get("lineCode") == "CA01"
    and out["args"].get("loai_nhap") == "PURCHASE"
    and out["args"].get("group_by") == ["line"]
    and out["notes"] == ["dropped_dimension:model"])

# --- L: lint ---

enums = _enums()
check("L1 lint clean", check_routing(enums) == {"missing": [], "extra": []})
check("L2 outer keys", set(ROUTES) == set(enums))
for _outer, _mapping in ROUTES.items():
    for _value, _name in _mapping.items():
        check("L3 handler " + _outer + ":" + _value,
              callable(vars(ticket_args).get(_name)))

# --- M: mutations (each restores what it changed) ---

_saved = dict(ROUTES["pham_vi_khoa"])
try:
    del ROUTES["pham_vi_khoa"]["huong_truy_vet"]
    check("M1 missing", check_routing(enums) ==
          {"missing": ["pham_vi_khoa:huong_truy_vet"], "extra": []})
finally:
    ROUTES["pham_vi_khoa"] = _saved
try:
    ROUTES["loai_cau"]["la"] = "_route_loai_cau"
    check("M2 extra", check_routing(enums) ==
          {"missing": [], "extra": ["loai_cau:la"]})
finally:
    del ROUTES["loai_cau"]["la"]
_saved_fn = ticket_args._route_pham_vi_huong_truy_vet
try:
    ticket_args._route_pham_vi_huong_truy_vet = lambda ctx, value: None
    check("M3 disabled huong handler",
          "huong" not in build_tool_args(trace)["args"])
finally:
    ticket_args._route_pham_vi_huong_truy_vet = _saved_fn
check("M3 handler restored", build_tool_args(trace)["args"].get("huong") == "xuoi")

# --- X (vong 2): lint cheo voi ticket_schema, dispatch "", dot bien "" ---

schema_enums = ticket_schema.ticket_enums()
check("X1 cross lint schema", check_routing(schema_enums) == {"missing": [], "extra": []})
check("X2 cross outer keys", set(ROUTES) == set(schema_enums))
check("X3 shared no-op handler", ROUTES["cong_cu"].get("") == ROUTES["nha_may"].get("") == "_route_khong_chon"
      and callable(vars(ticket_args).get("_route_khong_chon")))
_ctx = {"tool": "san_luong", "args": {"factory": "TMS"}, "missing": [], "notes": [],
        "chi_so": [], "group_by": []}
ticket_args._dispatch(_ctx, "cong_cu", "")
ticket_args._dispatch(_ctx, "nha_may", "")
check("X4 dispatch empty no-op", _ctx["tool"] == "san_luong" and _ctx["args"] == {"factory": "TMS"})
check("X5 build empty like vong 1", build_tool_args(_ticket(cong_cu="", nha_may=""))
      == {"tool": "", "args": {}, "missing": ["topic"], "notes": []})
_saved_cc = dict(ROUTES["cong_cu"])
try:
    _cc = dict(ROUTES["cong_cu"])
    del _cc[""]
    ROUTES["cong_cu"] = _cc
    check("X6 mutation empty branch missing", "cong_cu:" in check_routing(schema_enums)["missing"])
finally:
    ROUTES["cong_cu"] = _saved_cc
check("X7 restored after mutation", check_routing(schema_enums) == {"missing": [], "extra": []})

print(("DAT — 0 loi / %d ca" % CA[0]) if not LOI else ("HONG — %d loi / %d ca" % (len(LOI), CA[0])))
sys.exit(1 if LOI else 0)
