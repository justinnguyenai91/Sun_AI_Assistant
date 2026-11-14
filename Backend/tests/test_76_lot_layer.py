# -*- coding: utf-8 -*-
"""KHOAN-76 V2 (7.6) — lot data layer acceptance, calling app.dw.truy_vet_lot DIRECTLY
(no HTTP), plus static checks on core_98_kg_tt.sql / core_98_lot.sql / build_core.

Expectations are hand-derived from the task rules (kho-du-lieu-MES section 1 Q2 +
DO-4-1, GS E160/E200/E202/E203/E204), NOT from the product code:
  * the lot of a product-label node (kg_tt_node nhan_sp) = its label's lot_no; the
    print batch's lot_no only when the label's is empty; both empty -> NULL. The
    material-label branch (nhan_vt) keeps its raw lot_no, untouched;
  * the thin fact_serial_lot holds ONLY (factory, label_id, lot_source, lot_date,
    lot_seq, well_formed) — no serial / lot_no / model_code copies;
  * "same lot" = same lot_no AND same model_code (model read at query time from
    the node's production order);
  * lot = YYMMDD (actual day) + sequence; sequences 1,2,9 -> jump flag with the
    real list [1,2,9]; 1,2,3 -> no flag; a jump is a warning, never missing goods;
  * a malformed lot is kept verbatim with the malformed flag, never a date;
  * a serial with no label node -> lot_of returns None, no error.
The kg_tt_node / fact_serial_lot / model rows below are written by hand from those
rules (lot_date / lot_seq / well_formed / lot_source / model computed by hand here,
not by the code under test). Fixture names / codes / serials are fake (E54).

Run:  python tests/test_76_lot_layer.py   (from Backend). No DB, no Docker.
"""
import io
import os
import re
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

# kg_tt_node nhan_sp rows: node_id (= label_id), code (= serial), lot_no AFTER the
# kg_tt lot rule (label lot first, print-batch lot only when the label's is empty).
NODES = [
    {"factory": "FAC01", "node_id": 101, "code": "LOT-A1", "lot_no": "26090501"},   # label lot present
    {"factory": "FAC01", "node_id": 102, "code": "LOT-A1B", "lot_no": "26090501"},  # same PO, 2nd serial
    {"factory": "FAC01", "node_id": 103, "code": "LOT-A2", "lot_no": "26090502"},   # label empty -> batch lot
    {"factory": "FAC01", "node_id": 104, "code": "LOT-A9", "lot_no": "26090509"},   # seq jump 1,2,9
    {"factory": "FAC01", "node_id": 105, "code": "LOT-B1", "lot_no": "26090501"},   # same lot_no, other model
    {"factory": "FAC01", "node_id": 106, "code": "LOT-C1", "lot_no": "26090501"},
    {"factory": "FAC01", "node_id": 107, "code": "LOT-C2", "lot_no": "26090502"},
    {"factory": "FAC01", "node_id": 108, "code": "LOT-C3", "lot_no": "26090503"},   # MOD-C: 1,2,3 contiguous
    {"factory": "FAC01", "node_id": 109, "code": "LOT-BAD1", "lot_no": "AB12345"},   # not YYMMDD+seq
    {"factory": "FAC01", "node_id": 110, "code": "LOT-BAD2", "lot_no": "26133201"},  # month 13: invalid date
    {"factory": "FAC01", "node_id": 111, "code": "LOT-NONE", "lot_no": None},      # no lot on label or batch
]

# fact_serial_lot thin rows by label_id: (lot_source, lot_date, lot_seq, well_formed),
# hand-computed from the node lot above (YYMMDD + seq; malformed -> no date / seq).
THIN = {
    101: ("label", D5, 1, True), 102: ("label", D5, 1, True),
    103: ("label_detail", D5, 2, True), 104: ("label", D5, 9, True),
    105: ("label", D5, 1, True), 106: ("label", D5, 1, True),
    107: ("label", D5, 2, True), 108: ("label", D5, 3, True),
    109: ("label", None, None, False), 110: ("label", None, None, False),
    111: (None, None, None, False),
}

# model_code of each node's production order (print batch -> PO -> model), by hand.
MODELS = {101: "MOD-A", 102: "MOD-A", 103: "MOD-A", 104: "MOD-A", 105: "MOD-B",
          106: "MOD-C", 107: "MOD-C", 108: "MOD-C", 109: "MOD-A", 110: "MOD-A", 111: "MOD-A"}

# PO line of each node's production order (all FAC01 here, so the DJVN gate never
# applies) and the defect rows of the thin table (none in this fixture).
LINES = {n: "L01" for n in MODELS}
DEFECTS = frozenset()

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
        rows = [n for n in NODES if n["factory"] == p[0] and n["lot_no"] == p[1]
                and ("model_code = $3" not in sql or MODELS[n["node_id"]] == p[2])]
        rows.sort(key=lambda n: n["code"])
        out = []
        for n in rows[:p[3]]:
            mine = [s for s in SCANS if s[1] == p[0] and s[2] == n["code"]]
            last = max(mine, key=lambda s: (s[4], s[0])) if mine else None
            out.append((n["code"], last[3] if last else None, last[4] if last else None,
                        (p[0], n["node_id"]) in DEFECTS, LINES[n["node_id"]],
                        "PO-76", 0, 0))
        return out
    if sql == lot.sql_lot_seqs():
        seqs = sorted({THIN[n["node_id"]][2] for n in NODES if n["factory"] == p[0]
                       and MODELS[n["node_id"]] == p[1] and THIN[n["node_id"]][1] == p[2]
                       and THIN[n["node_id"]][3] and THIN[n["node_id"]][2] is not None})
        return [(s,) for s in seqs]
    if "lot_source" in sql:
        out = []
        for n in NODES:
            if n["factory"] == p[0] and n["code"] == p[1]:
                t = THIN[n["node_id"]]
                out.append((n["factory"], n["code"], n["lot_no"], t[0], MODELS[n["node_id"]],
                            t[1], t[2], t[3]))
        return out
    raise AssertionError("SQL ngoai thu vien truy_vet_lot: %r" % (sql,))


def _out_columns(body):
    """Output column names of the thin table's outer SELECT (paren-aware split)."""
    i = body.find("\nSELECT", body.find("CREATE TABLE"))
    j = body.find("FROM base b", i)
    if i < 0 or j < 0:
        return set()
    sel = body[i + len("\nSELECT"):j]
    parts, depth, cur = [], 0, ""
    for ch in sel:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    parts.append(cur)
    names = set()
    for it in parts:
        it = it.strip()
        if " AS " in it:
            names.add(it.rsplit(" AS ", 1)[1].strip())
        else:
            names.add(it.rsplit(".", 1)[-1].strip())
    return names


def cases():
    # --- warehouse build: file order + the thin table file replaces core_94_lot.sql
    names = [os.path.basename(f) for f in bc.sql_files()]
    check("core_98_lot.sql is picked up and core_94_lot.sql is gone",
          "core_98_lot.sql" in names and "core_94_lot.sql" not in names)
    check("thin lot file runs after kg_tt and before the schema swap",
          names.index("core_98_kg_tt.sql") < names.index("core_98_lot.sql") < names.index("core_99_swap.sql"))
    sql = bc.load_sql()
    check("load_sql builds fact_serial_lot", "fact_serial_lot" in sql)
    body = sql.split("-- >>> core_98_lot.sql", 1)[-1].split("-- >>>", 1)[0]
    check("thin table is built from the nhan_sp nodes of kg_tt_node",
          "kg_tt_node" in body and "'nhan_sp'" in body)
    check("thin table columns are exactly the thin set (no serial/lot_no/model copies)",
          _out_columns(body) == {"factory", "label_id", "lot_source", "lot_date", "lot_seq", "well_formed"})
    check("thin table does NOT re-derive the lot (no coalesce expression copied from kg_tt)",
          "coalesce(" not in body.lower())
    check("thin SQL validates the month before building a date",
          "BETWEEN 1 AND 12" in body and "make_date" in body)
    # --- kg_tt_node lot law (GS E203), locked on the core_98_kg_tt.sql text
    tt = sql.split("-- >>> core_98_kg_tt.sql", 1)[-1].split("-- >>>", 1)[0]
    i_sel = tt.find("SELECT 'nhan_sp'")
    i_union = tt.find("UNION ALL", i_sel)
    sp = tt[i_sel:i_union]
    i_label = sp.find("nullif(l.lot_no")
    i_detail = sp.find("nullif(d.lot_no")
    check("kg_tt nhan_sp: label lot first, print-batch lot only as fallback",
          -1 < i_label < i_detail and "coalesce" in sp[:i_label + 40])
    check("kg_tt nhan_sp: both lots empty -> NULL (coalesce of the two nullif)",
          i_label > -1 and i_detail > -1 and "AS lot_no" in sp)
    vt = tt[i_union:tt.find(") n;", i_union)]
    check("kg_tt nhan_vt branch unchanged: raw lot_no, no coalesce / nullif",
          "t.lot_no::text" in vt and "coalesce" not in vt and "nullif" not in vt)
    # --- registration in build_core
    check("fact_serial_lot registered in FACT_TABLES / ALL_TABLES",
          "fact_serial_lot" in bc.FACT_TABLES and "fact_serial_lot" in bc.ALL_TABLES)
    check("fact_serial_lot go-live rule declared (GO_LIVE_OWN)",
          "fact_serial_lot" in bc.GO_LIVE_OWN)
    check("fact_serial_lot key is (factory, label_id)",
          bc.FACT_NOT_NULL.get(bc.LOT_TABLE) == ("factory", "label_id"))
    check("thin column types declared; copied columns no longer declared",
          bc.EXPECTED_TYPES.get("fact_serial_lot.label_id") == frozenset({"bigint"})
          and bc.EXPECTED_TYPES.get("fact_serial_lot.well_formed") == frozenset({"boolean"})
          and bc.EXPECTED_TYPES.get("fact_serial_lot.lot_date") == frozenset({"date"})
          and "fact_serial_lot.serial" not in bc.EXPECTED_TYPES
          and "fact_serial_lot.lot_no" not in bc.EXPECTED_TYPES
          and "fact_serial_lot.model_code" not in bc.EXPECTED_TYPES)
    # --- lot_of
    r = lot.lot_of("FAC01", _run, "LOT-A1")
    check("lot from the label itself", r["lot_no"] == "26090501" and r["lot_source"] == "label")
    check("model read from the node's production order", r["model_code"] == "MOD-A")
    check("well-formed lot parsed: date + seq, no flag",
          r["lot_date"] == D5 and r["lot_seq"] == 1 and r["well_formed"] is True and r["flags"] == [])
    r = lot.lot_of("FAC01", _run, "LOT-A2")
    check("label lot empty -> print batch lot", r["lot_no"] == "26090502" and r["lot_source"] == "label_detail")
    check("serial with no label node -> None, no error", lot.lot_of("FAC01", _run, "NO-SUCH-SERIAL") is None)
    r = lot.lot_of("FAC01", _run, "LOT-BAD1")
    check("malformed lot kept verbatim + malformed, no date/seq",
          r["lot_no"] == "AB12345" and r["flags"] == ["malformed"]
          and r["lot_date"] is None and r["lot_seq"] is None and r["well_formed"] is False)
    r = lot.lot_of("FAC01", _run, "LOT-BAD2")
    check("invalid calendar date (month 13) is malformed, never parsed into a date",
          r["flags"] == ["malformed"] and r["lot_date"] is None)
    r = lot.lot_of("FAC01", _run, "LOT-NONE")
    check("no lot anywhere -> lot None + malformed, source None",
          r["lot_no"] is None and r["lot_source"] is None and r["flags"] == ["malformed"])
    # --- serials_in_lot
    check("serials SQL filters lot AND model and reads nodes + the scan table + the defect table",
          "model_code = $3" in lot.sql_serials_in_lot() and "fact_scan_all_process" in lot.sql_serials_in_lot()
          and "kg_tt_node" in lot.sql_serials_in_lot() and "scan_time_vn" in lot.sql_serials_in_lot()
          and "fact_serial_defect" in lot.sql_serials_in_lot()
          and "fact_defect" in lot.sql_serials_in_lot() and "model_defect_count" in lot.sql_serials_in_lot())
    r = lot.serials_in_lot("FAC01", _run, "26090501", "MOD-A")
    check("same lot + same model: exactly the two MOD-A serials",
          [s["serial"] for s in r["serials"]] == ["LOT-A1", "LOT-A1B"] and r["count"] == 2)
    check("same lot_no but another model is a different lot",
          [s["serial"] for s in lot.serials_in_lot("FAC01", _run, "26090501", "MOD-B")["serials"]] == ["LOT-B1"])
    s1 = r["serials"][0]
    check("last station + VN scan time of the last scan",
          s1["last_workstation_code"] == "ST-B" and s1["last_scan_time_vn"] == datetime(2026, 9, 5, 15, 20))
    s2 = r["serials"][1]
    check("serial never scanned -> station/time None; defect False (no defect row), not unknown",
          s2["last_workstation_code"] is None and s2["last_scan_time_vn"] is None and s2["has_defect"] is False)
    check("supported lot carries no unknown-defect note", r["notes"] == [])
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
