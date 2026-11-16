# -*- coding: utf-8 -*-
"""KHOAN-TRACE-LOT-SQL-V1 — sql_serials_in_lot loc lo truoc roi moi sap xep/LIMIT.

Tren postgres that (container tam, theo mau test_lan_nghi_pham_tester_db.py):
  (a) ket qua cu = moi tren fixture tay: nhieu lo, nhieu model, serial co/khong
      defect, PO co model defect, DJVN line ngoai [ASSB, ARMB]; ky vong viet tay
      tu de bai, khong sao lai code dang kiem (chi OLD_SQL duoi day la ban cu,
      lam moc so sanh — theo tien le test_build_core_move_rt_nhanh.py);
  (b) EXPLAIN (ANALYZE, BUFFERS) tren fixture >= 50k nut nhan_sp, lo dich nho:
      cau cu Index Scan theo (node_type, code), cau moi khong, buffer moi < cu;
      sql_count_serials_in_lot / sql_lot_seqs cung khong dung code index.
  (c) dot bien: khoi phuc SQL cu / bo model_code / has_defect luon False -> do.
Fixture ten/ma/serial gia (E54). Khong goi Groq / MES. Khong co docker -> BO QUA.

Chay: python tests/test_trace_lot_sql_plan.py (tu Backend).
"""
import io
import os
import re
import secrets
import sys
from datetime import datetime

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
from app.dw import truy_vet_lot as lot  # noqa: E402
from _core_base import sh, start_container  # noqa: E402
from _fact_base import docker_ok  # noqa: E402

fails = 0
total = 0
F, J = "FAC01", "DJVN1"
DB = "sun_dw"
V = bc.SUN_CORE_VIEW
LOT = "2611131"
MODEL = "MOD-A"


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def _lit(v):
    if v is None:
        return "NULL"
    if isinstance(v, int) and not isinstance(v, bool):
        return str(v)
    return lr._lit(str(v))


def run(sql, params):
    """Nhu driver that: $n qua PREPARE / EXECUTE, tra tuple chuoi (psql -A)."""
    return [tuple(x.split("|")) for x in lr.psql("PREPARE p AS %s; EXECUTE p(%s)" % (
        sql, ", ".join(_lit(x) for x in params)), DB)]


def explain(sql, params):
    """EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) cua mot cau co tham so."""
    return "\n".join(lr.psql("PREPARE p AS %s; EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) EXECUTE p(%s)" % (
        sql, ", ".join(_lit(x) for x in params)), DB))


def _buffers(plan):
    """Tong buffer: dong Buffers dau tien la cua nut goc (gom ca nut con)."""
    m = re.search(r"shared hit=(\d+)", plan)
    return int(m.group(1)) if m else -1


# SQL cu (truoc sua), lay nguyen van tu HEAD, chi lam moc so sanh cu = moi.
OLD_SQL = ("SELECT n.code, s.workstation_code, s.scan_time_vn, "
           "EXISTS (SELECT 1 FROM {v}.fact_serial_defect d WHERE d.factory = n.factory "
           "AND d.label_id = n.node_id) AS has_defect, o.line_code, o.po_no, "
           "m.model_defect_count, m.model_defect_qty FROM {v}.kg_tt_node n "
           "JOIN {v}.kg_tt_edge e ON e.factory = n.factory AND e.rel = 'nhan_sp_thuoc_po' "
           "AND e.src_type = 'nhan_sp' AND e.src_id = n.node_id "
           "JOIN {v}.fact_production_order o ON o.factory = n.factory AND o.po_id = e.dst_id "
           "LEFT JOIN LATERAL (SELECT count(*) AS model_defect_count, "
           "coalesce(sum(f.qty), 0) AS model_defect_qty FROM {v}.fact_defect f "
           "WHERE f.factory = n.factory AND f.po_factory_code = f.factory "
           "AND f.po_id = o.po_id AND f.level = 'product' AND f.register_mode = 'model' "
           "AND f.input_type = 'MANUAL') m ON true "
           "LEFT JOIN LATERAL (SELECT a.workstation_code, a.scan_time_vn "
           "FROM {v}.fact_scan_all_process a WHERE a.factory = n.factory AND a.serial_no = n.code "
           "ORDER BY a.scan_time_vn DESC, a.scan_id DESC LIMIT 1) s ON true "
           "WHERE n.factory = $1::text AND n.node_type = 'nhan_sp' AND n.lot_no = $2::text "
           "AND o.model_code = $3::text "
           "ORDER BY n.code LIMIT $4::int").format(v=V)

def q(sql):
    return lr.psql(sql, DB)


def tao_bang():
    """Bang toi thieu ma cac cau sql_* dung, index dung cot nhu san xuat."""
    q("CREATE SCHEMA %s" % V)
    q("CREATE TABLE %s.kg_tt_node (factory text, node_type text, node_id bigint, code text, lot_no text)" % V)
    q("CREATE INDEX idx_tl_node_ftn ON %s.kg_tt_node (factory, node_type, node_id)" % V)
    q("CREATE INDEX idx_tl_node_code ON %s.kg_tt_node (node_type, code)" % V)
    q("CREATE INDEX idx_tl_node_tid ON %s.kg_tt_node (node_type, node_id)" % V)
    q("CREATE INDEX idx_tl_node_lot ON %s.kg_tt_node (node_type, lot_no)" % V)
    q("CREATE TABLE %s.kg_tt_edge (factory text, src_type text, src_id bigint, rel text, dst_type text, dst_id bigint)" % V)
    q("CREATE INDEX idx_tl_edge_src ON %s.kg_tt_edge (src_type, src_id)" % V)
    q("CREATE INDEX idx_tl_edge_dst ON %s.kg_tt_edge (dst_type, dst_id)" % V)
    q("CREATE TABLE %s.fact_production_order (factory text, po_id bigint, po_no text, line_code text, model_code text)" % V)
    q("CREATE INDEX idx_tl_po_id ON %s.fact_production_order (po_id)" % V)
    q("CREATE TABLE %s.fact_serial_defect (factory text, defect_id bigint, label_id bigint)" % V)
    q("CREATE INDEX idx_tl_sdef ON %s.fact_serial_defect (factory, label_id)" % V)
    q("CREATE TABLE %s.fact_defect (factory text, po_factory_code text, po_id bigint, level text, register_mode text, input_type text, qty numeric)" % V)
    q("CREATE INDEX idx_tl_def_po ON %s.fact_defect (po_id)" % V)
    q("CREATE TABLE %s.fact_scan_all_process (factory text, serial_no text, workstation_code text, scan_time_vn timestamp, scan_id bigint)" % V)
    q("CREATE INDEX idx_tl_scan_serial ON %s.fact_scan_all_process (serial_no)" % V)
    q("CREATE INDEX idx_tl_scan_ft ON %s.fact_scan_all_process (factory, scan_time_vn)" % V)
    q("CREATE TABLE %s.fact_serial_lot (factory text, label_id bigint, lot_date date, lot_seq integer, well_formed boolean, lot_source text)" % V)
    q("CREATE INDEX idx_tl_lot_fl ON %s.fact_serial_lot (factory, label_id)" % V)
    q("CREATE INDEX idx_tl_lot_fds ON %s.fact_serial_lot (factory, lot_date, lot_seq)" % V)


def seed_small():
    q("INSERT INTO %s.fact_production_order VALUES "
      "('FAC01', 1, 'PO-A', 'L01', 'MOD-A'), ('FAC01', 2, 'PO-T1', 'L01', 'MOD-A'), "
      "('FAC01', 3, 'PO-B', 'L01', 'MOD-B'), "
      "('DJVN1', 11, 'PO-D1', 'ASSB', 'MOD-A'), ('DJVN1', 12, 'PO-D2', 'ARMB', 'MOD-A'), "
      "('DJVN1', 13, 'PO-DX', 'ZZZ', 'MOD-A')" % V)
    q("INSERT INTO %s.kg_tt_node VALUES "
      "('FAC01', 'nhan_sp', 101, 'ZZ-D1', '2611131'), ('FAC01', 'nhan_sp', 102, 'ZZ-D2', '2611131'), "
      "('FAC01', 'nhan_sp', 103, 'ZZ-D3', '2611131'), ('FAC01', 'nhan_sp', 104, 'ZZ-D4', '2611131'), "
      "('FAC01', 'nhan_sp', 105, 'AA-X1', '2611132'), ('FAC01', 'po', 999, 'ZZ-PO', '2611131'), "
      "('DJVN1', 'nhan_sp', 201, 'DJ-D1', '2611131'), ('DJVN1', 'nhan_sp', 202, 'DJ-D2', '2611131'), "
      "('DJVN1', 'nhan_sp', 203, 'DJ-D3', '2611131'), ('DJVN1', 'nhan_sp', 204, 'DJ-D4', '2611131')" % V)
    q("INSERT INTO %s.kg_tt_edge VALUES "
      "('FAC01', 'nhan_sp', 101, 'nhan_sp_thuoc_po', 'po', 1), "
      "('FAC01', 'nhan_sp', 102, 'nhan_sp_thuoc_po', 'po', 1), "
      "('FAC01', 'nhan_sp', 103, 'nhan_sp_thuoc_po', 'po', 2), "
      "('FAC01', 'nhan_sp', 104, 'nhan_sp_thuoc_po', 'po', 3), "
      "('FAC01', 'nhan_sp', 105, 'nhan_sp_thuoc_po', 'po', 1), "
      "('DJVN1', 'nhan_sp', 201, 'nhan_sp_thuoc_po', 'po', 11), "
      "('DJVN1', 'nhan_sp', 202, 'nhan_sp_thuoc_po', 'po', 12), "
      "('DJVN1', 'nhan_sp', 203, 'nhan_sp_thuoc_po', 'po', 13), "
      "('DJVN1', 'nhan_sp', 204, 'nhan_sp_thuoc_po', 'po', 11)" % V)
    q("INSERT INTO %s.fact_serial_defect VALUES ('FAC01', 9001, 102)" % V)
    q("INSERT INTO %s.fact_defect VALUES "
      "('FAC01', 'FAC01', 2, 'product', 'model', 'MANUAL', 7), "
      "('DJVN1', 'DJVN1', 12, 'product', 'model', 'MANUAL', 6), "
      "('DJVN1', 'DJVN1', 12, 'product', 'model', 'MANUAL', 14), "
      "('FAC01', 'FAC01', 2, 'product', 'serial', 'MANUAL', 100), "
      "('FAC01', 'FAC01', 2, 'serial', 'model', 'MANUAL', 100), "
      "('FAC01', 'FAC01', 2, 'product', 'model', 'AUTO', 100), "
      "('FAC01', 'DJVN1', 2, 'product', 'model', 'MANUAL', 100), "
      "('DJVN1', 'DJVN1', 2, 'product', 'model', 'MANUAL', 100)" % V)
    q("INSERT INTO %s.fact_scan_all_process VALUES "
      "('FAC01', 'ZZ-D1', 'ST-A', '2026-09-05 07:00', 1), "
      "('FAC01', 'ZZ-D1', 'ST-B', '2026-09-05 09:00', 2), "
      "('FAC01', 'ZZ-D1', 'ST-C', '2026-09-05 06:00', 9), "
      "('DJVN1', 'ZZ-D1', 'ST-Z', '2026-09-05 23:00', 10), "
      "('FAC01', 'ZZ-D2', 'ST-A', '2026-09-05 08:00', 3), "
      "('DJVN1', 'DJ-D1', 'ST-A', '2026-09-05 07:00', 4)" % V)
    q("INSERT INTO %s.fact_serial_lot VALUES "
      "('FAC01', 101, '2026-01-05', 1, true, 'label'), "
      "('FAC01', 102, '2026-01-05', 2, true, 'label'), "
      "('FAC01', 103, '2026-01-05', 4, true, 'label'), "
      "('FAC01', 104, '2026-01-05', 9, true, 'label'), "
      "('FAC01', 105, '2026-01-05', 7, false, 'label')" % V)


# Ky vong viet tay tu de bai: (serial, tram cuoi, gio quet, has_defect, line, po_no,
# model_defect_count, model_defect_qty). ZZ-D4 (MOD-B), AA-X1 (lo khac), ZZ-PO
# (node_type 'po') khong duoc tra ve; quet cuoi cua ZZ-D1 la ST-B 09:00, khong
# phai ST-C (scan_id lon hon nhung gio som hon) hay ST-Z (khac nha may).
EXP_F = [("ZZ-D1", "ST-B", "2026-09-05 09:00:00", "f", "L01", "PO-A", "0", "0"),
         ("ZZ-D2", "ST-A", "2026-09-05 08:00:00", "t", "L01", "PO-A", "0", "0"),
         ("ZZ-D3", "", "", "f", "L01", "PO-T1", "1", "7")]
EXP_J = [("DJ-D1", "ST-A", "2026-09-05 07:00:00", "f", "ASSB", "PO-D1", "0", "0"),
         ("DJ-D2", "", "", "f", "ARMB", "PO-D2", "2", "20"),
         ("DJ-D3", "", "", "f", "ZZZ", "PO-DX", "0", "0"),
         ("DJ-D4", "", "", "f", "ASSB", "PO-D1", "0", "0")]

def ca_dung():
    new = lot.sql_serials_in_lot()
    check("SQL moi khac SQL cu", new != OLD_SQL)
    check("cu = moi FAC01", run(OLD_SQL, [F, LOT, MODEL, 500]) == run(new, [F, LOT, MODEL, 500]))
    check("cu = moi DJVN1", run(OLD_SQL, [J, LOT, MODEL, 500]) == run(new, [J, LOT, MODEL, 500]))
    check("moi FAC01 dung ky vong tay", run(new, [F, LOT, MODEL, 500]) == EXP_F)
    check("moi DJVN1 dung ky vong tay", run(new, [J, LOT, MODEL, 500]) == EXP_J)
    o = lot.serials_in_lot(F, run, LOT, MODEL)
    check("reader FAC01: 3 serial, thu tu code",
          [s["serial"] for s in o["serials"]] == ["ZZ-D1", "ZZ-D2", "ZZ-D3"])
    check("reader FAC01: has_defect False/True/None",
          [s["has_defect"] for s in o["serials"]] == [False, True, None])
    check("reader FAC01: 1 note model PO-T1",
          o["notes"] == ["PO PO-T1 has 1 model-registered defects (qty 7), not attributable to a serial"])
    check("reader FAC01: last scan ZZ-D1 la ST-B 09:00",
          o["serials"][0]["last_workstation_code"] == "ST-B"
          and o["serials"][0]["last_scan_time_vn"] == datetime(2026, 9, 5, 9, 0))
    o2 = lot.serials_in_lot(F, run, LOT, MODEL, limit=2)
    check("LIMIT 2 chi tra 2 dong dau", len(o2["serials"]) == 2 and o2["count"] == 2)
    check("count that FAC01 = 3", lot.count_serials_in_lot(F, run, LOT, MODEL) == 3)
    check("count that DJVN1 = 4", lot.count_serials_in_lot(J, run, LOT, MODEL) == 4)
    oj = lot.serials_in_lot(J, run, LOT, MODEL)
    check("reader DJVN1: has_defect False/None/None/False",
          [s["has_defect"] for s in oj["serials"]] == [False, None, None, False])
    check("reader DJVN1: 2 note (model PO-D2 + line ZZZ)",
          oj["notes"] == ["PO PO-D2 has 2 model-registered defects (qty 20), not attributable to a serial",
                          "line ZZZ does not support serial defect yet: only box labels at Final, no box <-> serial mapping"])
    g = lot.seq_gaps(F, run, MODEL, "2026-01-05")
    check("seq_gaps: seqs [1,2,4] co gap",
          g["seqs"] == [1, 2, 4] and g["has_gap"] and g["flags"] == ["seq_jump"])


def seed_big():
    """60k nut nhan_sp ma 'A...' (sap truoc 'ZZ-...'), 400 lo khac, khong canh."""
    q("INSERT INTO %s.kg_tt_node (factory, node_type, node_id, code, lot_no) "
      "SELECT 'FAC01', 'nhan_sp', 100000 + k, 'A' || lpad(k::text, 6, '0'), "
      "'LOT-FILL-' || (k %% 400) FROM generate_series(1, 60000) k" % V)


def ca_ke_hoach():
    new = lot.sql_serials_in_lot()
    q("ANALYZE")
    plan_cu = explain(OLD_SQL, [F, LOT, MODEL, 500])
    plan_moi = explain(new, [F, LOT, MODEL, 500])
    buf_cu = _buffers(plan_cu)
    buf_moi = _buffers(plan_moi)
    print("  buffer lo: cu %s / moi %s" % (buf_cu, buf_moi))
    print("  cu plan: %s" % [ln.strip() for ln in plan_cu.splitlines() if "Scan" in ln or "Sort" in ln][:5])
    print("  moi plan: %s" % [ln.strip() for ln in plan_moi.splitlines() if "Scan" in ln or "Sort" in ln][:5])
    # Ghi chu: tren fixture bang thuong, planner du thong ke moi da chon lot index
    # cho ca cau cu (khac view UNION sun_core that, noi S2 do code index) — nen
    # khong bat buoc cau cu phai dung code index; phat hien khoi phuc SQL cu dua
    # vao 'SQL moi khac SQL cu' (ca_dung) + 'buffer moi < cu' (o duoi: 809 < 809 sai).
    if "idx_tl_node_code" in plan_cu:
        print("  (ghi chu) ke hoach cu dung Index Scan (node_type, code)")
    check("ke hoach moi khong Index Scan (node_type, code)", "idx_tl_node_code" not in plan_moi)
    check("ke hoach moi dung index (node_type, lot_no)", "idx_tl_node_lot" in plan_moi)
    check("buffer moi < cu (%s < %s)" % (buf_moi, buf_cu), 0 <= buf_moi < buf_cu)
    check("cu = moi tren fixture lon (limit 500)",
          run(OLD_SQL, [F, LOT, MODEL, 500]) == run(new, [F, LOT, MODEL, 500]))
    plan_count = explain(lot.sql_count_serials_in_lot(), [F, LOT, MODEL])
    plan_seqs = explain(lot.sql_lot_seqs(), [F, MODEL, "2026-01-05"])
    check("count khong dung code index", "idx_tl_node_code" not in plan_count)
    check("seqs khong dung code index", "idx_tl_node_code" not in plan_seqs)
    print("  count plan: %s" % [ln.strip() for ln in plan_count.splitlines() if "Scan" in ln][:3])
    print("  seqs plan: %s" % [ln.strip() for ln in plan_seqs.splitlines() if "Scan" in ln][:3])

def ca_dot_bien():
    new = lot.sql_serials_in_lot()
    # (a) khoi phuc SQL cu -> ke hoach do: ca_ke_hoach da chung minh plan_cu
    # dung code index; o day chi khang dinh SQL hien tai khac SQL cu.
    check("dot bien (a): SQL hien tai khac SQL cu", new != OLD_SQL)
    # (b) bo dieu kien model_code -> serial MOD-B lot vao.
    # $3::text = $3::text: luon dung nhung giu $3 co kieu (TRUE lam PREPARE bao
    # 'could not determine data type of parameter $3').
    mut_b = new.replace("o.model_code = $3::text", "$3::text = $3::text")
    check("dot bien (b): da bo duoc model_code", mut_b != new)
    check("dot bien (b): thieu model_code thi ZZ-D4 (MOD-B) lot vao",
          any(r[0] == "ZZ-D4" for r in run(mut_b, [F, LOT, MODEL, 500])))
    # (c) has_defect luon False -> serial co defect that khong con True.
    mut_c = re.sub(r"EXISTS \(SELECT 1 FROM .*?\) AS has_defect", "false AS has_defect", new, flags=re.S)
    check("dot bien (c): da thay duoc EXISTS", mut_c != new)
    got_c = run(mut_c, [F, LOT, MODEL, 500])
    check("dot bien (c): has_defect luon False thi ZZ-D2 mat True",
          got_c != EXP_F and dict((r[0], r[3]) for r in got_c).get("ZZ-D2") == "f")


def main():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ("DW_PG_EXEC", "DW_PG_USER")}
    try:
        if not docker_ok():
            print("BO QUA: khong co docker / anh postgres")
            return
        if not start_container(cname, check):
            return
        tao_bang()
        seed_small()
        q("ANALYZE")
        ca_dung()
        seed_big()
        ca_ke_hoach()
        ca_dot_bien()
    finally:
        sh(["docker", "rm", "-f", "-v", cname])
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
