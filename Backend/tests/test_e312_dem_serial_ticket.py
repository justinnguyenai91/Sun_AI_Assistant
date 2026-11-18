# -*- coding: utf-8 -*-
"""KHOAN-E312-M2-DEM-SERIAL-SUA-V1: dem_serial resolves the machine ONLY from
the ticket frame's object phrases (khung.doi_tuong[*].nguyen_van, read through
the real hieu_cau.kiem_khung, never a hand-built frame dict).

- doi_tuong names a machine -> that machine runs, even when the question
  also names another machine in passing;
- no doi_tuong + group_by line -> the whole-factory aggregate ticket
  (H64: _validate asks for no machine);
- no doi_tuong, no group_by -> ask back for the machine (requires_one may);
- the question text is never scanned for a machine: a question naming a
  real machine, with no frame phrase, still asks back (KG and catalogue
  both unconsulted).

Fixture names/codes are made up (E54). Run (from Backend):
python tests/test_e312_dem_serial_ticket.py
"""
import asyncio
import os
import sys

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

from app.adapters import dem_serial_service as dss  # noqa: E402
from app.adapters import dw_reader  # noqa: E402
from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import kg_station_resolver as kg  # noqa: E402
from app.planner import thuc_the as tt  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

_FAILS = []
_COUNT = [0]


def check(name, ok, detail=""):
    _COUNT[0] += 1
    print(("DAT  " if ok else "SAI  ") + name + ("" if ok else " -> %r" % (detail,)))
    if not ok:
        _FAILS.append(name)


def _row(code, name, station):
    return {"factory": "FAC01", "equipment_code": code, "equipment_name": name,
            "equipment_class_name": "Press", "line_id": 1, "state": "RUNNING",
            "workstation_name": station}


_DM = [
    _row("ZZ-201-0001", "Alpha Press", "Alpha Line"),
    _row("ZZ-202-0001", "Beta Cure", "Beta Line"),
]

# KG index holding ONLY Beta Cure: the real resolver would pick it single.
_KG_BETA = {"factory": "FAC01", "version": "e312-test", "nodes": [
    {"node_type": "work_station", "node_id": 100, "code": "WS-BETA-1",
     "name": "Beta Line", "state": "RUNNING", "aliases": []},
    {"node_type": "equipment_id", "node_id": 200, "code": "ZZ-202-0001",
     "name": "Beta Cure", "state": "RUNNING", "aliases": []},
], "edges": [
    {"src_type": "work_station", "src_id": 100, "rel": "chua",
     "dst_type": "equipment_id", "dst_id": 200},
]}

_MES = {"cong_doan": 0, "kg_calls": 0}


async def _no_kg(fac):
    raise RuntimeError("kg off in this test")


async def _kg_beta(fac):
    _MES["kg_calls"] += 1
    return _KG_BETA


async def _nap(fac):
    return list(_DM)


async def _quyen(fac_api):
    return []


async def _cong_doan_spy(fac, ma):
    _MES["cong_doan"] += 1
    return {"process_id": 77, "so_may": 1}


def _ticket(question, nguyen_van=None, group_by=None):
    """Real ticket -> real frame via hieu_cau.kiem_khung. Returns (obj, frame)."""
    khung = {"loai_cau": "data"}
    if nguyen_van is not None:
        khung["doi_tuong"] = [{"nguyen_van": nguyen_van, "loai": "may"}]
    args = {}
    if group_by:
        args["group_by"] = list(group_by)
    obj = {"kind": "data", "tool": "dem_serial", "args": args, "khung": khung}
    return obj, hc.kiem_khung(obj, question, {})


def _phrases(frame):
    return [str(d.get("nguyen_van") or "").strip()
            for d in ((frame or {}).get("doi_tuong") or []) if isinstance(d, dict)]


def _validate_missing(obj, frame, question):
    out = ts._validate({"kind": "data", "tool": "dem_serial",
                        "args": dict(obj.get("args") or {}),
                        "missing": list(obj.get("missing") or []),
                        "khung": frame},
                       {"factory_code": "FAC01", "history": []}, frame, question)
    return (out or {}).get("missing") or []


# --- (A) doi_tuong names a machine -> that machine runs ---------------------
Q1 = "how many serials did Alpha Press record today, also asking about Beta Cure"
Q1B = "Alpha Press: how many serials today"
_obj1, _fr1 = _ticket(Q1, "Alpha Press")
check("frame keeps doi_tuong Alpha Press with Beta Cure in the question",
      _phrases(_fr1) == ["Alpha Press"], _fr1)
_obj1b, _fr1b = _ticket(Q1B, "Alpha Press")
check("reworded question keeps the same frame phrase",
      _phrases(_fr1b) == ["Alpha Press"], _fr1b)

_orig = (dw_reader.kg_index, tt.nap_danh_muc_may, tt.nha_may_co_quyen, dss._cong_doan)
dw_reader.kg_index, tt.nap_danh_muc_may, tt.nha_may_co_quyen, dss._cong_doan = (
    _no_kg, _nap, _quyen, _cong_doan_spy)
try:
    _MES["cong_doan"] = 0
    got = asyncio.run(dss.giai_may(Q1, "FAC01", _phrases(_fr1)))
    check("doi_tuong Alpha Press -> Alpha machine chosen, not Beta",
          got.get("ma") == "ZZ-201-0001" and got.get("process_id") == 77, got)
    check("chosen machine reads its process once", _MES["cong_doan"] == 1, _MES)
    got_b = asyncio.run(dss.giai_may(Q1B, "FAC01", _phrases(_fr1b)))
    check("same ticket, reworded question -> same machine",
          got_b.get("ma") == got.get("ma") == "ZZ-201-0001", got_b)
finally:
    dw_reader.kg_index, tt.nap_danh_muc_may, tt.nha_may_co_quyen, dss._cong_doan = _orig

# --- (B) no doi_tuong + group_by line -> whole factory (H64, kept) -----------
Q2 = "how many serials were recorded at TMS today by line"
_obj2, _fr2 = _ticket(Q2, None, ["line"])
check("no-object frame carries no doi_tuong", not _phrases(_fr2), _fr2)
check("group_by line ticket is an aggregate plan",
      ts._aggregate_plan(_obj2.get("args") or {}, _fr2, {}, "dem_serial", Q2) is True)
_miss2 = _validate_missing(_obj2, _fr2, Q2)
check("whole-factory ticket: _validate asks for no machine", "may" not in _miss2, _miss2)

# --- (C) no doi_tuong, no group_by -> ask back for the machine ---------------
Q3 = "how many serials were recorded at TMS today"
_obj3, _fr3 = _ticket(Q3, None)
check("plain no-object ticket is not an aggregate plan",
      ts._aggregate_plan(_obj3.get("args") or {}, _fr3, {}, "dem_serial", Q3) is False)
_obj3m = dict(_obj3, missing=["may"])
_miss3 = _validate_missing(_obj3m, _fr3, Q3)
check("plain no-object ticket: _validate keeps missing may", _miss3 == ["may"], _miss3)

# --- (D) no phrases: the question text is never scanned (E312) ---------------
Q_BETA = "how many serials did Beta Cure record today"
check("control: the real KG resolver would pick Beta Cure single",
      kg.resolve(_KG_BETA, "Beta Cure")["status"] == "single",
      kg.resolve(_KG_BETA, "Beta Cure"))
check("control: the real catalogue matcher picks Beta Cure",
      (tt.tim_may("Beta Cure", "FAC01", _DM) or {}).get("chon", {}).get("ma") == "ZZ-202-0001",
      tt.tim_may("Beta Cure", "FAC01", _DM))
dw_reader.kg_index, tt.nap_danh_muc_may, tt.nha_may_co_quyen, dss._cong_doan = (
    _no_kg, _nap, _quyen, _cong_doan_spy)
try:
    _MES["cong_doan"] = 0
    try:
        asyncio.run(dss.giai_may(Q_BETA, "FAC01"))
        check("no phrases, KG off: question naming Beta Cure -> HoiLai", False, "no exception")
    except dss.HoiLai as e:
        check("no phrases, KG off: question naming Beta Cure -> HoiLai hoi_may",
              e.ly_do == "hoi_may", e.ly_do)
    check("no phrases, KG off: 0 MES process reads", _MES["cong_doan"] == 0, _MES)
    try:
        asyncio.run(dss.giai_may(Q_BETA, "FAC01", []))
        check("empty doi_tuong -> HoiLai", False, "no exception")
    except dss.HoiLai as e:
        check("empty doi_tuong -> HoiLai hoi_may", e.ly_do == "hoi_may", e.ly_do)
finally:
    dw_reader.kg_index, tt.nap_danh_muc_may, tt.nha_may_co_quyen, dss._cong_doan = _orig
_MES["kg_calls"] = 0
_MES["cong_doan"] = 0
dw_reader.kg_index, tt.nap_danh_muc_may, tt.nha_may_co_quyen, dss._cong_doan = (
    _kg_beta, _nap, _quyen, _cong_doan_spy)
try:
    try:
        asyncio.run(dss.giai_may(Q_BETA, "FAC01"))
        check("no phrases, KG on: Beta Cure in question -> HoiLai", False, "no exception")
    except dss.HoiLai as e:
        check("no phrases, KG on: Beta Cure in question -> HoiLai hoi_may",
              e.ly_do == "hoi_may", e.ly_do)
    check("no phrases, KG on: KG index never consulted", _MES["kg_calls"] == 0, _MES)
    check("no phrases, KG on: 0 MES process reads", _MES["cong_doan"] == 0, _MES)
finally:
    dw_reader.kg_index, tt.nap_danh_muc_may, tt.nha_may_co_quyen, dss._cong_doan = _orig

print("%s — %d loi / %d ca" % ("HONG" if _FAILS else "DAT", len(_FAILS), _COUNT[0]))
sys.exit(1 if _FAILS else 0)
