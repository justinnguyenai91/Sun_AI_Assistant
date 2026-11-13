# -*- coding: utf-8 -*-
"""KHOAN-412 V2 — data-layer acceptance, calling app.dw.truy_vet_serial DIRECTLY (no HTTP).

V2 scope (S2 XONG-BO 12/11): (1) E178 — fact_scan_all_process keeps only scan_id +
serial_label_id + lot_no; po / workstation / process / line come from fact_production_scan
joined on scan_id, so the fake warehouse below keeps those ids ONLY in the production-scan
rows and the scan-all rows carry none of them. (2) DJVN support is a DECLARED list
[ASSB, ARMB] in truy_vet_serial.yaml, not a suffix rule: a line ending in 'B' outside the
list is unsupported. (3) The PO count of day D = DISTINCT po_id of the same model with a
scan on day D (VN time); a PO planned on D but scanned on another day does not count, and
a PO planned before D but scanned on D does count (plan_date is never used).
Fixture names / codes / serials are fake (E54).

Run:  python tests/test_412_data_layer.py   (from Backend). No DB, no Docker.
"""
import io
import os
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import truy_vet_serial as tvse  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


D4, D5, D6 = date(2026, 9, 4), date(2026, 9, 5), date(2026, 9, 6)

# fact_scan_all_process rows AFTER E178: no po_id / workstation_id / process_id / line_id.
def _sa(scan_id, fac, serial, when, ws, pr, ln, lot):
    return {"scan_id": scan_id, "factory": fac, "serial_no": serial, "scan_time_vn": when,
            "workstation_code": ws, "process_code": pr, "line_code": ln, "lot_no": lot,
            "scan_type": "SERIAL"}


# fact_production_scan rows: the ONLY place the ids live (joined on scan_id).
def _ps(scan_id, fac, ws_id, pr_id, ln_id, po):
    return {"scan_id": scan_id, "factory": fac, "workstation_id": ws_id, "process_id": pr_id,
            "line_id": ln_id, "po_id": po}


CORE = {
    "scan_all": [
        _sa(1, "FAC01", "DL-TMS-1", datetime(2026, 9, 5, 7, 10), "ST-A", "P1", "CA01", "26090502"),
        _sa(2, "FAC01", "DL-TMS-1", datetime(2026, 9, 5, 15, 20), "ST-B", "P2", "CA01", "26090502"),
        _sa(3, "FAC01", "DL-TMS-4", datetime(2026, 9, 5, 9, 0), "ST-A", "P1", "CA01", "26090504"),
        _sa(4, "FAC01", "DL-OTHER-910", datetime(2026, 9, 5, 9, 30), "ST-A", "P1", "CA01", "26090501"),
        _sa(5, "FAC01", "DL-OTHER-911", datetime(2026, 9, 5, 10, 30), "ST-A", "P1", "CA01", "26090501"),
        _sa(6, "FAC01", "DL-OTHER-912", datetime(2026, 9, 6, 9, 0), "ST-A", "P1", "CA01", "26090501"),
        _sa(7, "DJVN1", "DL-DJ-1", datetime(2026, 9, 5, 9, 0), "ST-J1", "PJ1", "ASSB", "26090501"),
        _sa(8, "DJVN1", "DL-DJ-2", datetime(2026, 9, 5, 9, 0), "ST-J2", "PJ2", "ARMB", "26090501"),
        _sa(9, "DJVN1", "DL-DJ-3", datetime(2026, 9, 5, 9, 0), "ST-J3", "PJ3", "XYZB", "26090501"),
        _sa(10, "DJVN1", "DL-DJ-4", datetime(2026, 9, 5, 9, 0), "ST-J4", "PJ4", "ASSA", "26090501"),
        # V3 (E): a scan just after midnight VN (00:30 on D5 = 17:30 UTC on D4) pins the
        # scan-day rule to scan_time_vn: its PO counts on D5, never on the UTC day.
        _sa(11, "FAC01", "DL-NIGHT-1", datetime(2026, 9, 5, 0, 30), "ST-A", "P1", "CA01", "26090501"),
    ],
    "prod_scan": [
        _ps(1, "FAC01", 101, 201, 11, 900), _ps(2, "FAC01", 102, 202, 11, 900),
        _ps(3, "FAC01", 101, 201, 11, 900), _ps(4, "FAC01", 101, 201, 11, 910),
        _ps(5, "FAC01", 101, 201, 11, 911), _ps(6, "FAC01", 101, 201, 11, 912),
        _ps(7, "DJVN1", 301, 401, 21, 950), _ps(8, "DJVN1", 302, 402, 22, 951),
        _ps(9, "DJVN1", 303, 403, 23, 952), _ps(10, "DJVN1", 304, 404, 24, 953),
        _ps(11, "FAC01", 101, 201, 11, 914),
    ],
    # plan_date is deliberately misleading: 910 planned D4 but scanned D5; 912 planned D5 but
    # scanned D6; 913 planned D5, never scanned. Scan-day count of MOD-T1 on D5 = {900,910,911} = 3,
    # plan-date count would be {900,911,912,913} = 4.
    "pos": {
        900: {"po_no": "PO-D-900", "model_code": "MOD-T1", "line_code": "CA01", "date": D5},
        910: {"po_no": "PO-D-910", "model_code": "MOD-T1", "line_code": "CA01", "date": D4},
        911: {"po_no": "PO-D-911", "model_code": "MOD-T1", "line_code": "CA01", "date": D5},
        912: {"po_no": "PO-D-912", "model_code": "MOD-T1", "line_code": "CA01", "date": D5},
        913: {"po_no": "PO-D-913", "model_code": "MOD-T1", "line_code": "CA01", "date": D5},
        950: {"po_no": "PO-D-950", "model_code": "MOD-J1", "line_code": "ASSB", "date": D5},
        951: {"po_no": "PO-D-951", "model_code": "MOD-J2", "line_code": "ARMB", "date": D5},
        952: {"po_no": "PO-D-952", "model_code": "MOD-J3", "line_code": "XYZB", "date": D5},
        953: {"po_no": "PO-D-953", "model_code": "MOD-J4", "line_code": "ASSA", "date": D5},
        914: {"po_no": "PO-D-914", "model_code": "MOD-N1", "line_code": "CA01", "date": D5},
    },
    "equipment": [
        {"factory": "FAC01", "workstation_id": 101, "equipment_code": "EQ-A", "equipment_name": "May A"},
        {"factory": "DJVN1", "workstation_id": 301, "equipment_code": "EQ-J1", "equipment_name": "May J1"},
        {"factory": "DJVN1", "workstation_id": 302, "equipment_code": "EQ-J2", "equipment_name": "May J2"},
    ],
    "calendar": [],
    "workforce": [
        {"factory": "FAC01", "process_id": 201, "work_date": D5, "shift_code": "D001001", "worker_code": "FAKE001", "worker_name": "Fake Worker One"},
        {"factory": "DJVN1", "process_id": 401, "work_date": D5, "shift_code": "D001001", "worker_code": "FAKE101", "worker_name": "Fake Worker J1"},
        {"factory": "DJVN1", "process_id": 402, "work_date": D5, "shift_code": "D001001", "worker_code": "FAKE102", "worker_name": "Fake Worker J2"},
    ],
}


def _cal(ln_id, fac="FAC01"):
    return {"factory": fac, "line_id": ln_id, "date": D5, "shift": "D001001",
            "fixed_start_at": datetime(2026, 9, 5, 6, 0), "fixed_end_at": datetime(2026, 9, 5, 14, 0),
            "fixed_is_valid": True, "is_valid": True, "excluded": False, "process_id": None}


CORE["calendar"] = [_cal(11), _cal(21, "DJVN1"), _cal(22, "DJVN1")]
def _joined():
    prod = {(p["factory"], p["scan_id"]): p for p in CORE["prod_scan"]}
    out = []
    for s in CORE["scan_all"]:
        p = prod.get((s["factory"], s["scan_id"]))
        if p is not None:
            out.append((s, p))
    return out


def _run(sql, params):
    """Execute one SQL string of the serial-trace library on CORE (tuples, in SELECT order).
    The scan handler performs the scan_id join itself, from the two separate fixture tables."""
    p = list(params)
    if sql == tvse.sql_scans():
        rows = [(s, pr) for s, pr in _joined() if s["factory"] == p[0] and s["serial_no"] == p[1]]
        rows.sort(key=lambda sp: sp[0]["scan_time_vn"])
        return [(s["scan_time_vn"], pr["workstation_id"], s["workstation_code"], pr["process_id"],
                 s["process_code"], pr["line_id"], s["line_code"], pr["po_id"], s["lot_no"],
                 s["scan_type"]) for s, pr in rows]
    if sql == tvse.sql_po_core():
        po = CORE["pos"].get(p[1])
        return [] if po is None else [(p[1], po["po_no"], po["model_code"], po["line_code"], po["date"])]
    if sql == tvse.sql_equipment():
        return [(e["workstation_id"], e["equipment_code"], e["equipment_name"]) for e in CORE["equipment"]
                if e["factory"] == p[0] and e["workstation_id"] in p[1]]
    if sql == tvse.sql_calendar():
        rows = [c for c in CORE["calendar"] if c["factory"] == p[0] and c["line_id"] == p[1]
                and p[2] <= c["date"] <= p[3]]
        return [(c["date"], c["shift"], c["fixed_start_at"], c["fixed_end_at"], c["fixed_is_valid"],
                 c["is_valid"], c["excluded"], c["line_id"], c["process_id"]) for c in rows]
    if sql == tvse.sql_workforce():
        rows = [w for w in CORE["workforce"] if w["factory"] == p[0] and w["process_id"] in p[1]
                and p[2] <= w["work_date"] <= p[3]]
        return [(w["process_id"], w["work_date"], w["shift_code"], w["worker_code"], w["worker_name"]) for w in rows]
    if "count(DISTINCT" in sql and "fact_production_order" in sql:
        # The day column comes from the SQL itself: scan_time_vn -> VN day; a bare
        # scan_time (UTC mutation) -> the UTC day, 7 hours behind the VN scan time.
        def _day(s):
            if "scan_time_vn" in sql:
                return s["scan_time_vn"].date()
            return (s["scan_time_vn"] - timedelta(hours=7)).date()
        hits = {pr["po_id"] for s, pr in _joined() if s["factory"] == p[0]
                and _day(s) == p[2]
                and CORE["pos"].get(pr["po_id"], {}).get("model_code") == p[1]}
        return [(len(hits),)]
    raise AssertionError("SQL ngoai thu vien truy_vet_serial: %r" % (sql,))


def cases():
    # E178 structure: the trace reads ids through the scan_id join; the count never uses plan_date
    check("E178: sql_scans joins fact_production_scan on scan_id",
          "fact_production_scan" in tvse.sql_scans() and "scan_id" in tvse.sql_scans())
    check("PO count: no plan_date, distinct po over scan day",
          "plan_date" not in tvse.sql_po_count() and "count(DISTINCT" in tvse.sql_po_count())
    check("DJVN declared list is exactly [ASSB, ARMB]", list(tvse.DJVN_SUPPORTED_LINES) == ["ASSB", "ARMB"])
    # 1. TMS chain through the join: ids, equipment and worker all resolved
    r = tvse.serial_chain("FAC01", _run, "DL-TMS-1")
    check("1: TMS ok", r["status"] == "ok")
    check("1: two steps in scan order", [b["workstation_code"] for b in r["steps"]] == ["ST-A", "ST-B"])
    check("1: ids come from the production-scan join (ws 101/102, po 900)",
          [b["workstation_id"] for b in r["steps"]] == [101, 102] and r["header"]["po_code"] == "PO-D-900")
    check("1: equipment of the station itself; station without equipment stays None",
          r["steps"][0]["equipment"] == {"code": "EQ-A", "name": "May A"} and r["steps"][1]["equipment"] is None)
    check("1: assigned worker of the shift (FAKE001)",
          r["steps"][0]["shift"]["workers"] == [{"worker_code": "FAKE001", "worker_name": "Fake Worker One"}])
    # 2. PO count by scan day: seq 2 <= 3 -> no warning; seq 4 > 3 -> warning (plan count 4 would hide it)
    check("2: po_count of 2026-09-05 for MOD-T1 is 3 (scan day, distinct)", r["header"]["po_count"] == 3)
    check("2: lot seq 2 within the day count -> lot_mismatch False", r["header"]["lot_mismatch"] is False)
    r4 = tvse.serial_chain("FAC01", _run, "DL-TMS-4")
    check("2: lot seq 4 above the scan-day count 3 -> lot_mismatch True", r4["header"]["lot_mismatch"] is True)
    # 3. DJVN declared list: ASSB and ARMB traced; a 'B'-suffixed line outside the list is not
    r = tvse.serial_chain("DJVN1", _run, "DL-DJ-1")
    check("3: ASSB (in list) traced with its worker", r["status"] == "ok"
          and r["steps"][0]["shift"]["workers"][0]["worker_code"] == "FAKE101")
    r = tvse.serial_chain("DJVN1", _run, "DL-DJ-2")
    check("3: ARMB (in list) traced", r["status"] == "ok" and r["header"]["line_code"] == "ARMB")
    r = tvse.serial_chain("DJVN1", _run, "DL-DJ-3")
    check("3: XYZB ends in B but is NOT in the list -> unsupported", r["status"] == "unsupported")
    r = tvse.serial_chain("DJVN1", _run, "DL-DJ-4")
    check("3: ASSA not in the list -> unsupported", r["status"] == "unsupported")
    # 4. Mutation guard, in-test: emptying the declared list must break the ASSB trace
    saved = tvse.DJVN_SUPPORTED_LINES
    try:
        tvse.DJVN_SUPPORTED_LINES = ()
        r = tvse.serial_chain("DJVN1", _run, "DL-DJ-1")
        check("4: empty DJVN list -> ASSB no longer traced", r["status"] == "unsupported")
    finally:
        tvse.DJVN_SUPPORTED_LINES = saved
    # 5. V3 (E): scan day is scan_time_vn — the 00:30 VN scan counts its PO on D5 (VN),
    # so po_count is 1 and the lot sequence 1 does not exceed it. Counting by the UTC
    # day would give 0 and a false lot warning.
    rn = tvse.serial_chain("FAC01", _run, "DL-NIGHT-1")
    check("5: night scan traced, step time kept in VN time", rn["status"] == "ok"
          and rn["steps"][0]["scan_time_vn"] == datetime(2026, 9, 5, 0, 30))
    check("5: po_count uses scan_time_vn day (1, not the UTC day 0)", rn["header"]["po_count"] == 1)
    check("5: lot seq 1 within the VN-day count -> lot_mismatch False", rn["header"]["lot_mismatch"] is False)


def main():
    cases()
    print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
    sys.exit(1 if fails else 0)


main()
