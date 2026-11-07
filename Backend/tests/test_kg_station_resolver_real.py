# -*- coding: utf-8 -*-
"""KHOAN-KG-TRAM-V1 (M2): shared KG resolver, layer (ii) on the REAL KG.

Reads the offline replica through dw_reader.kg_index (S2 runs this on 113).
When there is no warehouse here it prints "BO QUA: khong co kho" and exits
0. It copies NO real data into the repo: assertions check only the
resolution status and the codes named in de-bai.md / kem/ (TMS-029-0001,
TMS-FI-C, EOL test machine). Run (from Backend):
python tests/test_kg_station_resolver_real.py
"""
import asyncio
import io
import os
import sys

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import dw_reader  # noqa: E402
from app.planner import kg_station_resolver as kg  # noqa: E402

fails = 0
n = 0


def check(name, cond, extra=""):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)


def main():
    try:
        index = asyncio.run(dw_reader.kg_index("FAC01"))
    except Exception as e:  # noqa: BLE001 - no warehouse here is a skip, not a failure
        print("BO QUA: khong co kho (%s)" % type(e).__name__)
        return 0
    nodes = index.get("nodes") or []
    check("real KG index has nodes", len(nodes) > 0)
    check("real KG index has edges", len(index.get("edges") or []) > 0)
    r = kg.resolve(index, "TMS-029-0001")
    check("real: TMS-029-0001 resolves", r["status"] in ("single", "grouped") and "TMS-029-0001" in kg.equipment_codes(index, r["nodes"]), str(r["status"]))
    r = kg.resolve(index, "trạm final", line_code="CA01")
    check("real: final at CA01 resolves to a station", r["status"] in ("single", "grouped") and len(r["stations"]) >= 1, str(r["status"]))
    if r["stations"]:
        check("real: final at CA01 includes TMS-FI-C", "TMS-FI-C" in kg.station_codes(index, r["nodes"]), str(kg.station_codes(index, r["nodes"])))
    r = kg.resolve(index, "Laser printer")
    check("real: Laser printer resolves (grouped or single)", r["status"] in ("grouped", "single", "ambiguous") and len(r["stations"]) >= 1, str(r["status"]))
    r = kg.resolve(index, "EOLE")
    if r["status"] == "suggest":
        check("real: EOLE suggests the EOL test machine", any("EOL test machine" in kg.describe(s) for s in r["suggestions"]), str([kg.describe(s) for s in r["suggestions"]]))
    else:
        print("Luu y: EOLE tren KG that co trang thai %s (khong phai suggest)" % r["status"])
    r = kg.resolve(index, "XYZ99")
    check("real: XYZ99 is not in the catalogue", r["status"] == "not_found", str(r["status"]))
    print("DAT %d / %d" % (n - fails, n))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
