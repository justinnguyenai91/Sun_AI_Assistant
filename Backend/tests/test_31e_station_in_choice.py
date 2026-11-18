"""3.1e (GS E188/E190): a machine choice list names each machine's station.

Real chain 12/11: "how many serials passed plasma 1" listed four codes with only an
equipment name shared by three of them, so the user could not tell which station each
one was. The catalogue now carries the station name (core.dim_org) and the list shows
code, station and equipment name. Fixture names are made up (E54).
"""
import asyncio
import os
import sys

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

from app.adapters import dem_serial_service as dss  # noqa: E402
from app.adapters import dw_reader  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.planner import thuc_the as tt  # noqa: E402

_FAILS = []
_COUNT = [0]


def check(name, ok, detail=""):
    _COUNT[0] += 1
    print(("DAT  " if ok else "SAI  ") + name + ("" if ok else " -> %r" % (detail,)))
    if not ok:
        _FAILS.append(name)


def _row(code, name, station):
    return {"factory": "FAC01", "equipment_code": code, "equipment_name": name,
            "equipment_class_name": "Cleaner", "line_id": 1, "state": "RUNNING", "workstation_name": station}


_DM = [
    _row("ZZ-901-0001", "QX01-010", "Foam wash M/C"),
    _row("ZZ-902-0001", "QX01-010", "Foam wash M/C"),
    _row("ZZ-903-0001", "QX01-030", "Foam wash M/C"),
    _row("ZZ-904-0001", "QX01-040", None),
]

# --- the catalogue query carries the station and keeps its old pins ---------------------
sql = tt.SQL_DANH_MUC_MAY
check("sql selects workstation_name from core.dim_org", "workstation_name" in sql and "core.dim_org" in sql, sql)
check("sql keeps DISTINCT ON (equipment_code) and the RUNNING order",
      "DISTINCT ON (equipment_code)" in sql and "'RUNNING'" in sql, sql)
check("sql stays parameterised on factory", "factory = $1" in sql, sql)

# --- a choice carries the station --------------------------------------------------------
opts = tt._lua_chon(_DM, [0, 1, 2, 3])
check("choice keeps the station name", [o.get("station") for o in opts] ==
      ["Foam wash M/C", "Foam wash M/C", "Foam wash M/C", ""], opts)
check("choice keeps code and equipment name", [(o["ma"], o["ten"]) for o in opts][0] == ("ZZ-901-0001", "QX01-010"), opts)

# --- one list line per option ------------------------------------------------------------
check("line: code, station, equipment name",
      dss._choice_line({"ma": "ZZ-901-0001", "ten": "QX01-010", "station": "Foam wash M/C"})
      == "• **ZZ-901-0001** — Foam wash M/C (QX01-010)")
check("line: no station keeps the old shape",
      dss._choice_line({"ma": "ZZ-904-0001", "ten": "QX01-040", "station": ""}) == "• **ZZ-904-0001** — QX01-040")
check("line: station equal to the name is not repeated",
      dss._choice_line({"ma": "A1", "ten": "Foam wash M/C", "station": "foam wash m/c"}) == "• **A1** — Foam wash M/C")
check("line: no station key (KG / older option) keeps the old shape",
      dss._choice_line({"ma": "M1", "ten": "May 1"}) == "• **M1** — May 1")

# --- end to end through giai_may: the ask-back lists stations (KG off -> catalogue) ------


async def _no_kg(fac):
    raise RuntimeError("kg off in this test")


async def _nap(fac):
    return list(_DM)


async def _quyen(fac_api):
    return []


def _tim_ambiguous(text, fac, dm, nha_may_co_quyen=None):
    return {"chon": None, "mo_ho": tt._lua_chon(dm, list(range(len(dm)))), "nhieu": [],
            "khong_thay": False, "goi_y_nha_may": []}


_orig = (dw_reader.kg_index, tt.nap_danh_muc_may, tt.tim_may, tt.nha_may_co_quyen)
dw_reader.kg_index, tt.nap_danh_muc_may, tt.tim_may, tt.nha_may_co_quyen = _no_kg, _nap, _tim_ambiguous, _quyen
try:
    try:
        asyncio.run(dss.giai_may("foam wash 1", "FAC01", ["foam wash 1"]))
        check("giai_may ambiguous -> HoiLai nhieu_may", False, "no exception")
    except dss.HoiLai as e:
        check("giai_may ambiguous -> HoiLai nhieu_may", e.ly_do == "nhieu_may", e.ly_do)
        for lang in ("vi", "en", "ko"):
            txt = ktl.cau(e.ma, lang, **e.tham_so)
            check("ask-back %s lists every station" % lang,
                  txt.count("Foam wash M/C") == 3 and "• **ZZ-904-0001** — QX01-040" in txt, txt)
            check("ask-back %s keeps the equipment name" % lang, "(QX01-030)" in txt, txt)
finally:
    dw_reader.kg_index, tt.nap_danh_muc_may, tt.tim_may, tt.nha_may_co_quyen = _orig

print("%s — %d loi / %d ca" % ("HONG" if _FAILS else "DAT", len(_FAILS), _COUNT[0]))
sys.exit(1 if _FAILS else 0)
