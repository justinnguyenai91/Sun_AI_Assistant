# -*- coding: utf-8 -*-
"""KHOAN-76 V3 (7.6) — serial -> defect data layer acceptance, calling
app.dw.truy_vet_lot DIRECTLY (no HTTP), plus static checks on
core_98_serial_defect.sql / build_core.

Expectations are hand-derived from the task rules (de-bai KHOAN-76 V3, DDL of
public.t_serial_process_defect, core_30_defect.sql, core_35_po_defect.sql,
DE-4-12), NOT from the product code:
  * the thin fact_serial_defect holds ONLY (factory, defect_id, label_id);
    factory is the LABEL's factory (label_factory_code), defect_id is
    process_defect_id; i_factory_code is the defect event's factory (used by
    core_30 to join t_process_defect) and is NOT copied;
  * a row with label_id NULL is dropped by the build and counted in --check;
  * has_defect is True when the serial has a defect row; None when it has
    none but its PO has model-registered defects in fact_defect (level
    'product', register_mode 'model', input_type 'MANUAL', factory =
    po_factory_code — the core_35 definition); False only when neither
    applies. DJVN registers defects by model, so a DJVN serial with no row
    is never called defect-free while its PO has model defects;
  * the model case carries one note per PO, with the counted n and qty:
    'PO <po_no> has <n> model-registered defects (qty <q>), not
    attributable to a serial';
  * None also for a DJVN line outside the declared list [ASSB, ARMB]
    (truy_vet_serial.yaml, owner 12/11 Q3);
  * (factory, defect_id, label_id) is unique — a duplicate is a --check error.
Fixture names / codes / serials are fake (E54).

Run:  python tests/test_76_serial_defect.py   (from Backend). No DB, no Docker.
"""
import io
import os
import sys
from datetime import datetime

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


# (factory, node_id, code, lot_no, model, line_code) — line_code is the PO line
# of the serial, the same source truy_vet_serial (4.12) uses for its header.
NODES = [
    {"factory": "FAC01", "node_id": 101, "code": "LOT-D1", "lot_no": "26090501", "model": "MOD-A", "line": "L01", "po_id": "PO-A", "po_no": "PO-A"},
    {"factory": "FAC01", "node_id": 102, "code": "LOT-D2", "lot_no": "26090501", "model": "MOD-A", "line": "GL01", "po_id": "PO-A", "po_no": "PO-A"},
    {"factory": "FAC01", "node_id": 103, "code": "LOT-D3", "lot_no": "26090501", "model": "MOD-A", "line": "L01", "po_id": "PO-A", "po_no": "PO-A"},
    {"factory": "FAC01", "node_id": 104, "code": "LOT-T1", "lot_no": "26090501", "model": "MOD-A", "line": "L01", "po_id": "PO-T1", "po_no": "PO-T1"},
    {"factory": "FAC01", "node_id": 105, "code": "LOT-T2", "lot_no": "26090501", "model": "MOD-A", "line": "L01", "po_id": "PO-T1", "po_no": "PO-T1"},
    {"factory": "DJVN1", "node_id": 201, "code": "DJVN-A1", "lot_no": "26090501", "model": "MOD-A", "line": "ASSB", "po_id": "PO-D1", "po_no": "PO-D1"},
    {"factory": "DJVN1", "node_id": 202, "code": "DJVN-A2", "lot_no": "26090501", "model": "MOD-A", "line": "ASSB", "po_id": "PO-D1", "po_no": "PO-D1"},
    {"factory": "DJVN1", "node_id": 203, "code": "DJVN-B1", "lot_no": "26090501", "model": "MOD-A", "line": "ARMB", "po_id": "PO-D1", "po_no": "PO-D1"},
    {"factory": "DJVN1", "node_id": 204, "code": "DJVN-X1", "lot_no": "26090501", "model": "MOD-A", "line": "GL01", "po_id": "PO-D1", "po_no": "PO-D1"},
    {"factory": "DJVN1", "node_id": 205, "code": "DJVN-X2", "lot_no": "26090501", "model": "MOD-A", "line": "GL01", "po_id": "PO-D1", "po_no": "PO-D1"},
    {"factory": "DJVN1", "node_id": 206, "code": "DJVN-M1", "lot_no": "26090501", "model": "MOD-A", "line": "ASSB", "po_id": "PO-D2", "po_no": "PO-D2"},
    {"factory": "DJVN1", "node_id": 207, "code": "DJVN-M2", "lot_no": "26090501", "model": "MOD-A", "line": "ARMB", "po_id": "PO-D2", "po_no": "PO-D2"},
    {"factory": "DJVN1", "node_id": 208, "code": "DJVN-M3", "lot_no": "26090501", "model": "MOD-A", "line": "ASSB", "po_id": "PO-D2", "po_no": "PO-D2"},
]

# (factory, label_id) pairs present in the thin table, by hand: 103 is defective
# only at DJVN1, so the FAC01 serial with the same label_id stays clean.
DEFECTS = {("FAC01", 101), ("FAC01", 104), ("DJVN1", 103), ("DJVN1", 201), ("DJVN1", 203),
           ("DJVN1", 204), ("DJVN1", 208)}

# Model-registered defects of each PO in fact_defect, by hand: (n rows, sum qty).
# PO-A / PO-D1 have none; PO-T1 has 1 row qty 7; PO-D2 has 3 rows qty 4+6+10=20.
MODEL_DEFECTS = {("FAC01", "PO-T1"): (1, 7), ("DJVN1", "PO-D2"): (3, 20)}

SCANS = [
    (1, "FAC01", "LOT-D1", "ST-A", datetime(2026, 9, 5, 7, 0)),
    (2, "FAC01", "LOT-D3", "ST-A", datetime(2026, 9, 5, 8, 0)),
    (3, "DJVN1", "DJVN-A1", "ST-A", datetime(2026, 9, 5, 7, 0)),
    (4, "DJVN1", "DJVN-B1", "ST-A", datetime(2026, 9, 5, 8, 0)),
    (5, "DJVN1", "DJVN-X1", "ST-A", datetime(2026, 9, 5, 9, 0)),
    (6, "FAC01", "LOT-T1", "ST-A", datetime(2026, 9, 5, 10, 0)),
    (7, "FAC01", "LOT-T2", "ST-A", datetime(2026, 9, 5, 11, 0)),
    (8, "DJVN1", "DJVN-M1", "ST-A", datetime(2026, 9, 5, 10, 0)),
    (9, "DJVN1", "DJVN-M2", "ST-A", datetime(2026, 9, 5, 11, 0)),
    (10, "DJVN1", "DJVN-M3", "ST-A", datetime(2026, 9, 5, 12, 0)),
]


def _model_counts(sql, factory, po_id):
    """Model-registered defects of one PO, mirroring the SQL under test: the
    counts come from MODEL_DEFECTS only when the SQL keys them by factory AND
    PO (a mutation dropping either key counts another PO / factory instead).
    KHOAN-TRACE-LOT-SQL-V1: the lot-first SQL keys the model branch by the $1
    factory constant and p.po_id from the picked CTE — same keys, new spelling."""
    if "f.register_mode = 'model'" not in sql:
        return (0, 0)
    if "f.po_id = p.po_id" not in sql:
        other = [v for (f, p), v in MODEL_DEFECTS.items() if f == factory and p != po_id]
        return other[0] if other else (0, 0)
    if "f.factory = $1::text" not in sql or "f.po_factory_code = $1::text" not in sql:
        other = [v for (f, p), v in MODEL_DEFECTS.items() if f != factory]
        return other[0] if other else (0, 0)
    return MODEL_DEFECTS.get((factory, po_id), (0, 0))


def _run(sql, params):
    """Execute the serials SQL on the hand-written rows above (tuples, in
    SELECT order). The defect flag comes from the DEFECTS set, keyed by
    (factory, label_id) exactly like the defective set in the SQL under test; the
    model counts come from MODEL_DEFECTS via _model_counts above."""
    p = list(params)
    if "fact_serial_defect" in sql:
        rows = [n for n in NODES if n["factory"] == p[0] and n["lot_no"] == p[1]
                and ("model_code = $3" not in sql or n["model"] == p[2])]
        rows.sort(key=lambda n: n["code"])
        out = []
        for n in rows[:p[3]]:
            mine = [s for s in SCANS if s[1] == p[0] and s[2] == n["code"]]
            last = max(mine, key=lambda s: (s[4], s[0])) if mine else None
            mn, mq = _model_counts(sql, p[0], n["po_id"])
            out.append((n["code"], last[3] if last else None, last[4] if last else None,
                        (p[0], n["node_id"]) in DEFECTS, n["line"], n["po_no"], mn, mq))
        return out
    raise AssertionError("SQL ngoai thu vien truy_vet_lot: %r" % (sql,))


def _out_columns(body):
    """Output column names of the thin table's outer SELECT."""
    i = body.find("SELECT", body.find("CREATE TABLE"))
    j = body.find("FROM public", i)
    sel = body[i + len("SELECT"):j]
    names = set()
    for it in sel.split(","):
        it = it.strip()
        names.add(it.rsplit(" AS ", 1)[1].strip() if " AS " in it else it.rsplit(".", 1)[-1].strip())
    return names


def _stub_psql(n_core, n_dup, n_raw, n_drop):
    """Stand-in for bc._psql: canned counts for the three --check queries."""
    def _fake(sql, db):
        if "public.t_serial_process_defect" in sql:
            if "label_id IS NULL" in sql:
                return ["%d" % n_drop]
            return ["%d" % n_raw]
        if "fact_serial_defect" in sql:
            return ["%d|%d" % (n_core, n_dup)]
        raise AssertionError("SQL la: %r" % (sql,))
    return _fake


def cases():
    names = [os.path.basename(f) for f in bc.sql_files()]
    check("core_98_serial_defect.sql picked up, after lot, before swap",
          "core_98_serial_defect.sql" in names
          and names.index("core_98_lot.sql") < names.index("core_98_serial_defect.sql")
          < names.index("core_99_swap.sql"))
    sql = bc.load_sql()
    body = sql.split("-- >>> core_98_serial_defect.sql", 1)[-1].split("-- >>>", 1)[0]
    check("thin table reads t_serial_process_defect", "t_serial_process_defect" in body)
    check("thin table columns are exactly (factory, defect_id, label_id)",
          _out_columns(body) == {"factory", "defect_id", "label_id"})
    check("factory key is the label factory (label_factory_code), not the defect factory",
          "label_factory_code::text AS factory" in body and "label_factory_code = :'factory'" in body)
    check("label_id NULL rows are dropped", "label_id IS NOT NULL" in body)
    check("raw duplicates collapse (DISTINCT on the thin key)", "SELECT DISTINCT" in body)
    check("one index, for lookup by (factory, label_id)",
          body.count("CREATE INDEX") == 1 and "(factory, label_id)" in body)
    check("no defect details copied (they come via defect_id at read time)",
          "defect_qty" not in body and "symptom" not in body and "defect_date" not in body)
    check("fact_serial_defect registered in FACT_TABLES / ALL_TABLES",
          bc.SERIAL_DEFECT_TABLE == "fact_serial_defect"
          and "fact_serial_defect" in bc.FACT_TABLES and "fact_serial_defect" in bc.ALL_TABLES)
    check("fact_serial_defect go-live rule declared, not in the cut set",
          "fact_serial_defect" in bc.GO_LIVE_OWN and "fact_serial_defect" not in bc.GO_LIVE_CUT)
    check("fact_serial_defect key is (factory, defect_id, label_id)",
          bc.FACT_NOT_NULL.get(bc.SERIAL_DEFECT_TABLE) == ("factory", "defect_id", "label_id"))
    check("thin column types declared",
          bc.EXPECTED_TYPES.get("fact_serial_defect.factory") == frozenset({"character varying", "text"})
          and bc.EXPECTED_TYPES.get("fact_serial_defect.defect_id") == frozenset({"bigint"})
          and bc.EXPECTED_TYPES.get("fact_serial_defect.label_id") == frozenset({"bigint"}))
    s = lot.sql_serials_in_lot()
    check("serials SQL reads the defect flag from the thin table (defective set)",
          "fact_serial_defect" in s and "defective AS MATERIALIZED" in s
          and "INTERSECT" in s)
    check("defective set is keyed by factory AND label_id (no cross-factory leak)",
          "d.factory = $1::text" in s and "SELECT node_id FROM picked" in s
          and "df.label_id = p.node_id" in s)
    check("serials SQL reads the PO line (DJVN support gate)", "o.line_code" in s)
    check("serials SQL reads the PO model-defect aggregate from fact_defect",
          "fact_defect" in s and "model_defect_count" in s and "model_defect_qty" in s
          and "o.po_no" in s)
    check("model branch is keyed by factory AND PO (no cross-PO / cross-factory leak)",
          "f.factory = $1::text" in s and "f.po_factory_code = $1::text" in s
          and "f.po_id = p.po_id" in s)
    check("model branch counts only product MANUAL model-registered defects",
          "f.level = 'product'" in s and "f.register_mode = 'model'" in s
          and "f.input_type = 'MANUAL'" in s)
    check("model-defect note format (PO, counted n and qty)",
          lot.MODEL_DEFECT_NOTE == "PO %s has %d model-registered defects (qty %s), not attributable to a serial")
    r = lot.serials_in_lot("FAC01", _run, "26090501", "MOD-A")
    by = {x["serial"]: x for x in r["serials"]}
    check("serial with a defect row -> True", by["LOT-D1"]["has_defect"] is True)
    check("serial with no defect row -> False (real, not unknown)", by["LOT-D2"]["has_defect"] is False)
    check("line gate is DJVN-only: FAC01 serial on line GL01 still gets a real False",
          by["LOT-D2"]["has_defect"] is False)
    check("same label_id defective in another factory stays False here", by["LOT-D3"]["has_defect"] is False)
    check("serial with a defect row on a PO with model defects -> True (row wins)",
          by["LOT-T1"]["has_defect"] is True)
    check("serial with no defect row on a PO with model defects -> None, not False",
          by["LOT-T2"]["has_defect"] is None)
    check("model-defect note carries the counted n and qty, once per PO",
          r["notes"] == ["PO PO-T1 has 1 model-registered defects (qty 7), not attributable to a serial"])
    r = lot.serials_in_lot("DJVN1", _run, "26090501", "MOD-A")
    by = {x["serial"]: x for x in r["serials"]}
    check("DJVN ASSB serial with defect -> True", by["DJVN-A1"]["has_defect"] is True)
    check("DJVN ASSB serial without defect -> False", by["DJVN-A2"]["has_defect"] is False)
    check("DJVN ARMB serial with defect -> True", by["DJVN-B1"]["has_defect"] is True)
    check("DJVN serial with no defect row on a PO with model defects -> None, not False",
          by["DJVN-M1"]["has_defect"] is None and by["DJVN-M2"]["has_defect"] is None)
    check("DJVN serial with a defect row on a PO with model defects -> True (row wins)",
          by["DJVN-M3"]["has_defect"] is True)
    check("DJVN unsupported line -> None, not False",
          by["DJVN-X1"]["has_defect"] is None and by["DJVN-X2"]["has_defect"] is None)
    check("unsupported line noted once per line",
          len([n for n in r["notes"] if "GL01" in n]) == 1 and "does not support" in " ".join(r["notes"]))
    check("DJVN model-defect note carries the counted n and qty, once per PO",
          len([n for n in r["notes"] if n.startswith("PO PO-D2")]) == 1
          and "PO PO-D2 has 3 model-registered defects (qty 20), not attributable to a serial" in r["notes"])


def check_cases():
    """--check logic with a stubbed bc._psql (no DB): counts match -> clean;
    duplicate key / count mismatch -> error; NULL label_id rows counted."""
    real = bc._psql
    try:
        bc._psql = _stub_psql(3, 0, 3, 0)
        st = {}
        check("--check clean: counts match, no dropped label",
              bc._check_serial_defect("db", set(), st, "FAC01") == []
              and st.get("serial_defect_dropped_null_label") == 0)
        bc._psql = _stub_psql(3, 1, 3, 0)
        check("--check duplicate key is an error",
              any("duplicate" in e for e in bc._check_serial_defect("db", set(), {}, "FAC01")))
        bc._psql = _stub_psql(3, 0, 4, 0)
        check("--check core/raw count mismatch is an error",
              bc._check_serial_defect("db", set(), {}, "FAC01") != [])
        bc._psql = _stub_psql(3, 0, 3, 2)
        st = {}
        check("--check NULL label_id rows are counted, not an error",
              bc._check_serial_defect("db", set(), st, "FAC01") == []
              and st.get("serial_defect_dropped_null_label") == 2)
    finally:
        bc._psql = real


def main():
    cases()
    check_cases()
    print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
    sys.exit(1 if fails else 0)


main()
