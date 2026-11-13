# -*- coding: utf-8 -*-
"""KHOAN-76 (7.6) — lot data layer acceptance, calling app.dw.truy_vet_lot DIRECTLY
(no HTTP), plus static registration checks on core_94_lot.sql / build_core.

Expectations are hand-derived from the task rules (kho-du-lieu-MES section 1 Q2 +
DO-4-1, GS E160/E200), NOT from the product code:
  * a serial's lot = its label's lot_no; the print batch's lot_no only when the
    label's is empty;
  * "same lot" = same lot_no AND same model_code;
  * lot = YYMMDD (actual day) + sequence; sequences 1,2,9 -> jump flag with the real
    list [1,2,9]; 1,2,3 -> no flag; a jump is a warning, never missing goods;
  * a malformed lot is kept verbatim with the khong_dung_dang flag, never a date;
  * a serial with no label -> lot_of returns None, no error.
The fact_serial_lot rows below are written by hand from those rules (their lot_date /
lot_seq / well_formed values are computed by hand here, not by the code under test).
Fixture names / codes / serials are fake (E54).

Run:  python tests/test_76_lot_layer.py   (from Backend). No DB, no Docker.
"""
import io
import os
import sys
from datetime import date, datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import truy_vet_lot as lot  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


D5 = date(2026, 9, 5)

# fact_serial_lot rows: (factory, serial, lot_no, lot_source, model_code, lot_date,
# lot_seq, well_formed) — hand-computed from the raw story in the comments.
def _lr(serial, lot_no, source, model, day, seq, wf):
    return {"factory": "FAC01", "serial": serial, "lot_no": lot_no, "lot_source": source,
            "model_code": model, "lot_date": day, "lot_seq": seq, "well_formed": wf}


LOTS = [
    _lr("LOT-A1", "26090501", "label", "MOD-A", D5, 1, True),        # label lot present
    _lr("LOT-A1B", "26090501", "label", "MOD-A", D5, 1, True),       # same PO, 2nd serial
    _lr("LOT-A2", "26090502", "label_detail", "MOD-A", D5, 2, True),  # label empty -> batch lot
    _lr("LOT-A9", "26090509", "label", "MOD-A", D5, 9, True),        # seq jump 1,2,9
    _lr("LOT-B1", "26090501", "label", "MOD-B", D5, 1, True),        # same lot_no, other model
    _lr("LOT-C1", "26090501", "label", "MOD-C", D5, 1, True),
    _lr("LOT-C2", "26090502", "label", "MOD-C", D5, 2, True),
    _lr("LOT-C3", "26090503", "label", "MOD-C", D5, 3, True),        # MOD-C: 1,2,3 contiguous
    _lr("LOT-BAD1", "AB12345", "label", "MOD-A", None, None, False),   # not YYMMDD+seq
    _lr("LOT-BAD2", "26133201", "label", "MOD-A", None, None, False),  # month 13: invalid date
    _lr("LOT-NONE", None, None, "MOD-A", None, None, False),         # no lot on label or batch
]

# fact_scan_all_process rows: (scan_id, factory, serial_no, workstation_code, scan_time_vn)
SCANS = [
    (1, "FAC01", "LOT-A1", "ST-A", datetime(2026, 9, 5, 7, 0)),
    (2, "FAC01", "LOT-A1", "ST-B", datetime(2026, 9, 5, 15, 20)),  # last station of LOT-A1
    (3, "FAC01", "LOT-A2", "ST-A", datetime(2026, 9, 5, 8, 0)),
    (4, "FAC01", "LOT-B1", "ST-A", datetime(2026, 9, 5, 9, 0)),
]


def _run(sql, params):
    """Execute one SQL string of the lot library on the hand-written rows above
    (tuples, in SELECT order). The serials handler performs the last-scan pick itself."""
    p = list(params)
    if "fact_scan_all_process" in sql:
        # The model condition comes from the SQL itself: a mutation dropping it must
        # leak the other model's serial into the result and turn the case red.
        rows = [r for r in LOTS if r["factory"] == p[0] and r["lot_no"] == p[1]
                and ("model_code" not in sql or r["model_code"] == p[2])]
        rows.sort(key=lambda r: r["serial"])
        out = []
        for r in rows[:p[3]]:
            mine = [s for s in SCANS if s[1] == p[0] and s[2] == r["serial"]]
            last = max(mine, key=lambda s: (s[4], s[0])) if mine else None
            out.append((r["serial"], last[3] if last else None, last[4] if last else None))
        return out
    if "lot_source" in sql:
        return [(r["factory"], r["serial"], r["lot_no"], r["lot_source"], r["model_code"],
                 r["lot_date"], r["lot_seq"], r["well_formed"])
                for r in LOTS if r["factory"] == p[0] and r["serial"] == p[1]]
    if sql == lot.sql_lot_seqs():
        seqs = sorted({r["lot_seq"] for r in LOTS if r["factory"] == p[0]
                       and r["model_code"] == p[1] and r["lot_date"] == p[2]
                       and r["well_formed"] and r["lot_seq"] is not None})
        return [(s,) for s in seqs]
    raise AssertionError("SQL ngoai thu vien truy_vet_lot: %r" % (sql,))


def cases():
    # --- warehouse build: the new core file is loaded and registered like the others
    names = [os.path.basename(f) for f in bc.sql_files()]
    check("core_94_lot.sql is picked up by build_core.sql_files", "core_94_lot.sql" in names)
    sql = bc.load_sql()
    check("load_sql builds fact_serial_lot", "fact_serial_lot" in sql)
    body = sql.split("core_94_lot.sql", 1)[-1].split("-- >>>", 1)[0]
    check("lot SQL joins the serial label on (label_id, factory)",
          "t_serial_label" in body and "sl.label_id = lb.label_id" in body)
    i_label = body.find("nullif(lb.lot_no")
    i_detail = body.find("nullif(ld.lot_no")
    check("lot SQL: label lot first, batch lot only as fallback (coalesce order)",
          -1 < i_label < i_detail and "coalesce" in body[:i_label + 40])
    check("lot SQL validates the month before building a date",
          "BETWEEN 1 AND 12" in body and "make_date" in body)
    check("fact_serial_lot registered in FACT_TABLES / ALL_TABLES",
          "fact_serial_lot" in bc.FACT_TABLES and "fact_serial_lot" in bc.ALL_TABLES)
    check("fact_serial_lot go-live rule declared (GO_LIVE_OWN)",
          "fact_serial_lot" in bc.GO_LIVE_OWN)
    check("fact_serial_lot column types declared",
          bc.EXPECTED_TYPES.get("fact_serial_lot.well_formed") == frozenset({"boolean"})
          and bc.EXPECTED_TYPES.get("fact_serial_lot.lot_date") == frozenset({"date"}))
    # --- lot_of
    r = lot.lot_of("FAC01", _run, "LOT-A1")
    check("lot from the label itself", r["lot_no"] == "26090501" and r["lot_source"] == "label")
    check("well-formed lot parsed: date + seq, no flag",
          r["lot_date"] == D5 and r["lot_seq"] == 1 and r["well_formed"] is True and r["flags"] == [])
    r = lot.lot_of("FAC01", _run, "LOT-A2")
    check("label lot empty -> print batch lot", r["lot_no"] == "26090502" and r["lot_source"] == "label_detail")
    check("serial with no label -> None, no error", lot.lot_of("FAC01", _run, "NO-SUCH-SERIAL") is None)
    r = lot.lot_of("FAC01", _run, "LOT-BAD1")
    check("malformed lot kept verbatim + khong_dung_dang, no date/seq",
          r["lot_no"] == "AB12345" and r["flags"] == ["khong_dung_dang"]
          and r["lot_date"] is None and r["lot_seq"] is None and r["well_formed"] is False)
    r = lot.lot_of("FAC01", _run, "LOT-BAD2")
    check("invalid calendar date (month 13) is malformed, never parsed into a date",
          r["flags"] == ["khong_dung_dang"] and r["lot_date"] is None)
    r = lot.lot_of("FAC01", _run, "LOT-NONE")
    check("no lot anywhere -> lot None + khong_dung_dang, source None",
          r["lot_no"] is None and r["lot_source"] is None and r["flags"] == ["khong_dung_dang"])
    # --- serials_in_lot
    check("serials SQL filters lot AND model and reads the scan table",
          "model_code = $3" in lot.sql_serials_in_lot() and "fact_scan_all_process" in lot.sql_serials_in_lot()
          and "scan_time_vn" in lot.sql_serials_in_lot())
    r = lot.serials_in_lot("FAC01", _run, "26090501", "MOD-A")
    check("same lot + same model: exactly the two MOD-A serials",
          [s["serial"] for s in r["serials"]] == ["LOT-A1", "LOT-A1B"] and r["count"] == 2)
    check("same lot_no but another model is a different lot",
          [s["serial"] for s in lot.serials_in_lot("FAC01", _run, "26090501", "MOD-B")["serials"]] == ["LOT-B1"])
    s1 = r["serials"][0]
    check("last station + VN scan time of the last scan",
          s1["last_workstation_code"] == "ST-B" and s1["last_scan_time_vn"] == datetime(2026, 9, 5, 15, 20))
    s2 = r["serials"][1]
    check("serial never scanned -> station/time None; defect unknown (None), not invented",
          s2["last_workstation_code"] is None and s2["last_scan_time_vn"] is None and s2["has_defect"] is None)
    r = lot.serials_in_lot("FAC01", _run, "26090501", "MOD-A", limit=1)
    check("limit honoured", r["count"] == 1 and r["serials"][0]["serial"] == "LOT-A1" and r["limit"] == 1)
    # --- seq_gaps
    r = lot.seq_gaps("FAC01", _run, "MOD-A", D5)
    check("seqs 1,2,9 -> real list + jump flag (warning only)",
          r["seqs"] == [1, 2, 9] and r["has_gap"] is True and r["flags"] == ["seq_jump"])
    check("a jump is not reported as an error / missing goods",
          "error" not in r and "missing" not in r and r.get("status") in (None, "ok"))
    r = lot.seq_gaps("FAC01", _run, "MOD-C", D5)
    check("seqs 1,2,3 -> no flag", r["seqs"] == [1, 2, 3] and r["has_gap"] is False and r["flags"] == [])
    r = lot.seq_gaps("FAC01", _run, "MOD-B", D5)
    check("single seq 1 -> no flag", r["seqs"] == [1] and r["has_gap"] is False)


def main():
    cases()
    print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
    sys.exit(1 if fails else 0)


main()
