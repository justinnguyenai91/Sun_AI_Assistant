# -*- coding: utf-8 -*-
"""KHOAN-PLASMA-MA-V1 (GS E262): a machine NAME phrase must never become the
exact equipmentCode row filter in tool_selector.to_semantic_plan.

Background (S2 investigation, chat CT1311): the selector LLM returns the
machine as a name phrase ("máy plasma 1"); the ticket layer upper-cases the
whole phrase, generic word included ("MÁY PLASMA 1" / "MAY PLASMA 1"
depending on accents). The old gate promoted any equipment value that
appears verbatim in the question to equipmentCode, so the unaccented name
became an exact filter, matched no production row and read as "no data" —
unstable, depending on whether the LLM kept the accents.

Expectations are hand-written from the brief:
- name phrases (spaces / generic machine words, Vietnamese, English,
  Korean) -> NO equipmentCode; params["equipment"] keeps the phrase for
  the machine resolver;
- a real machine CODE (one letters+digits+hyphens token, no spaces) that
  appears in the question -> equipmentCode (B53e2 behaviour kept);
- a code invented by the LLM (not in the question), or one that is only a
  prefix of a longer code in the question -> NO equipmentCode (B53e2);
- end to end over fake MES rows: san_luong for "may plasma 1" gives the
  SAME rows for both accent variants (not 0 rows), while a real code
  still filters to exactly its machine;
- dem_serial keeps resolving the phrase itself: "may plasma 1" against a
  catalogue of 4 machines all named Plasma still asks back (nhieu_may).

Fixture names/codes are made up. Run (from Backend):
python tests/test_equipment_code_gate.py
"""
import asyncio
import copy
import io
import os
import sys

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import tool_selector as ts  # noqa: E402
from app.planner.scope_filters import apply_scope_filters  # noqa: E402

_FAILS = []
_COUNT = [0]


def check(name, ok, detail=""):
    _COUNT[0] += 1
    if not ok:
        _FAILS.append(name)
        print("SAI  " + name + " -> %r" % (detail,))


def _params(equipment, question, tool="san_luong", entity="production"):
    plan = {"kind": "data", "tool": tool, "entity": entity,
            "args": {"factory": "TMS", "equipment": equipment}}
    return ts.to_semantic_plan(plan, question)["params"]


# --- 1. name phrases never become equipmentCode ------------------------------
NAME_CASES = [
    ("MAY PLASMA 1", "vay bao nhieu so serial di qua may plasma 1?"),
    ("MÁY PLASMA 1", "vậy bao nhiêu số serial đi qua máy plasma 1?"),
    ("MAY PLASMA 1", "san luong may plasma 1 hom nay"),
    ("MÁY PLASMA 1", "sản lượng máy plasma 1 hôm nay"),
    ("may so 1", "san luong may so 1 hom nay"),
    ("plasma 2", "san luong plasma 2 hom nay"),
    ("machine plasma 1", "production of machine plasma 1 today"),
    ("설비 플라즈마 1", "설비 플라즈마 1 생산량"),
]
for eq, q in NAME_CASES:
    p = _params(eq, q)
    check("name %r -> no equipmentCode" % eq, "equipmentCode" not in p, p)
    check("name %r -> params.equipment kept" % eq, p.get("equipment") == eq, p)

# the CT1311 shape: the same phrase on a dem_serial plan behaves the same
p = _params("MAY PLASMA 1", "vay bao nhieu so serial di qua may plasma 1?",
            tool="dem_serial", entity="serial_count")
check("dem_serial plan: name -> no equipmentCode", "equipmentCode" not in p, p)
check("dem_serial plan: name -> params.equipment kept",
      p.get("equipment") == "MAY PLASMA 1", p)

# --- 2. real codes still become equipmentCode (B53e2 kept) -------------------
p = _params("TMS-022-0001", "máy TMS-022-0001 dừng bao nhiêu lần?")
check("code in question -> equipmentCode", p.get("equipmentCode") == "TMS-022-0001", p)
p = _params("tms-022-0001", "máy TMS-022-0001 dừng bao nhiêu lần?")
check("lowercase code arg -> equipmentCode upper", p.get("equipmentCode") == "TMS-022-0001", p)
p = _params("STA0101", "may STA0101 hom nay")
check("hyphen-less code in question -> equipmentCode", p.get("equipmentCode") == "STA0101", p)

# --- 3. invented / prefix codes never become equipmentCode (B53e2 kept) ------
p = _params("TMS-999-0001", "dừng máy theo máy")
check("invented code -> no equipmentCode", "equipmentCode" not in p, p)
check("invented code -> params.equipment kept", p.get("equipment") == "TMS-999-0001", p)
p = _params("TMS-999-0001", "máy TMS-999-00012 dừng")
check("code is prefix of longer code -> no equipmentCode", "equipmentCode" not in p, p)
# --- 4. end to end over fake MES rows (the exact row filter) -----------------
_ROWS = [{"equipment": "ZZ-201-0001", "qty": 10}, {"equipment": "ZZ-202-0001", "qty": 20},
         {"equipment": "ZZ-203-0001", "qty": 30}, {"equipment": "ZZ-204-0001", "qty": 40}]


def _filtered(equipment, question):
    return apply_scope_filters(copy.deepcopy(_ROWS), dict(_params(equipment, question)))


_out_plain = _filtered("MAY PLASMA 1", "san luong may plasma 1 hom nay")
_out_accent = _filtered("MÁY PLASMA 1", "sản lượng máy plasma 1 hôm nay")
check("e2e san_luong: unaccented name keeps all rows", len(_out_plain) == 4, _out_plain)
check("e2e san_luong: accented name keeps all rows", len(_out_accent) == 4, _out_accent)
check("e2e san_luong: both accent variants give the same rows",
      _out_plain == _out_accent, (_out_plain, _out_accent))
check("e2e san_luong: both variants give the same total qty",
      sum(r["qty"] for r in _out_plain) == sum(r["qty"] for r in _out_accent) == 100,
      (_out_plain, _out_accent))
_out_code = _filtered("ZZ-202-0001", "san luong may ZZ-202-0001 hom nay")
check("e2e san_luong: real code filters to exactly its machine",
      [r["equipment"] for r in _out_code] == ["ZZ-202-0001"], _out_code)

# --- 5. dem_serial still asks back among the Plasma machines -----------------
from app.adapters import dem_serial_service as dss  # noqa: E402
from app.adapters import dw_reader  # noqa: E402
from app.planner import thuc_the as tt  # noqa: E402


def _mrow(code):
    return {"factory": "FAC01", "equipment_code": code, "equipment_name": "Plasma",
            "equipment_class_name": "Cutter", "line_id": 1, "state": "RUNNING",
            "workstation_name": "Plasma Cut"}


_DM = [_mrow("ZZ-201-0001"), _mrow("ZZ-202-0001"), _mrow("ZZ-203-0001"), _mrow("ZZ-204-0001")]


async def _no_kg(fac):
    raise RuntimeError("kg off in this test")


async def _nap(fac):
    return list(_DM)


async def _quyen(fac_api):
    return []


async def _cong_doan_spy(fac, ma):
    return {"process_id": 77, "so_may": 1}


def _giai(phrase):
    try:
        return asyncio.run(dss.giai_may(phrase, "FAC01", [phrase])), None
    except (dss.HoiLai, dss.KhongThay) as e:
        return None, e


_orig = (dw_reader.kg_index, tt.nap_danh_muc_may, tt.nha_may_co_quyen, dss._cong_doan)
dw_reader.kg_index, tt.nap_danh_muc_may, tt.nha_may_co_quyen, dss._cong_doan = (
    _no_kg, _nap, _quyen, _cong_doan_spy)
try:
    for phrase in ("máy plasma 1", "may plasma 1"):
        _r, e = _giai(phrase)
        check("dem_serial %r -> HoiLai nhieu_may" % phrase,
              e is not None and isinstance(e, dss.HoiLai) and e.ly_do == "nhieu_may",
              getattr(e, "ly_do", None))
        if e is not None:
            txt = e.text("vi")
            check("dem_serial %r -> asks among all 4 Plasma machines" % phrase,
                  all(c in txt for c in ("ZZ-201-0001", "ZZ-202-0001", "ZZ-203-0001", "ZZ-204-0001")),
                  txt)
finally:
    (dw_reader.kg_index, tt.nap_danh_muc_may, tt.nha_may_co_quyen, dss._cong_doan) = _orig

print("test_equipment_code_gate: %s — %d loi / %d ca"
      % ("DAT" if not _FAILS else "HONG", len(_FAILS), _COUNT[0]))
sys.exit(1 if _FAILS else 0)
