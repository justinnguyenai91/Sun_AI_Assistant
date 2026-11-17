# -*- coding: utf-8 -*-
"""KHOAN-TRACE-LOT-SQL-V3 — has_defect tra mot lan qua CTE defective MATERIALIZED.

Tren postgres that (container tam, theo mau test_lan_nghi_pham_tester_db.py):
  (a) ket qua cu = moi tren fixture tay: nhieu lo, nhieu model, serial co/khong
      defect, PO co model defect, DJVN line ngoai [ASSB, ARMB]; ky vong viet tay
      tu de bai, khong sao lai code dang kiem (chi OLD_SQL / V1_SQL duoi day la
      ban cu, lam moc so sanh — theo tien le test_build_core_move_rt_nhanh.py);
  (b) EXPLAIN (ANALYZE, BUFFERS) tren fixture TAI HIEN du lieu that: view core
      la UNION ALL hai nhanh (factory la hang so moi nhanh, nhu
      build_sun_core.view_sql), lo dich 1800 nut, 184 PO cung model MOD-A
      cung nha may FAC01 (that: 1822 nut, 184 PO), bang canh ~300k dong (that:
      hang trieu) de quet het canh dat, LIMIT 50 + 500, voi GENERIC plan
      (force_generic_plan — custom plan biet gia tri tham so nen uoc luong
      dung va khong tai hien benh; generic plan cho dung hinh dang S2 do
      that: V1 334.800 vong edge / 1,68M buffer): cau moi khong co join PO x
      lot_nodes truoc khi qua kg_tt_edge (max actual rows <= so nut lo), so
      vong Index Scan kg_tt_edge <= so nut lo, buffer moi < buffer V1;
      buffer moi < phang cu o LIMIT 2000 custom plan (ca lo — so sanh o
      LIMIT 50/500 khong cong bang vi phang cu dung sau LIMIT dong, con
      lot_edges duoc vat chat hoa cho ca lo truoc LIMIT); picked V1 khoi
      phuc tren fixture nay van tich cheo (dot bien (a));
  (c) dot bien: (a) khoi phuc picked V1 -> ke hoach DO; (b),(c) cua V1 giu;
      V3 them: (a2) khoi phuc EXISTS V2 -> ke hoach DO; (b2) bo d.factory
      trong CTE defective -> defect DJVN lot vao FAC01.
  (d) bang V2 (chi ghi nhan): Index Cond cua EXISTS V2 tren view hai nhanh
      chi con label_id (factory la hang so moi nhanh) — khong sua view.
  (e) V3: bang fact_serial_defect DU LON (>= 20k dong, phan lon label ngoai
      lo) + vai serial trong lo dich co defect; test ke hoach: SQL moi khong
      co EXISTS tuong quan, bang defect chi quet 1 lan (loops <= 1) trong khi
      V2 quet theo so dong, buffer LIMIT 500 moi < V2, has_defect dung tung
      serial (co / khong defect, ke ca defect nha may khac).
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
# Bang nguon cua view hai nhanh (nhu core_tms / core_djvn) + lo dich tai hien
# du lieu that (S2 do: 1822 nut, 184 PO cung model).
SRC_F = "tl_src_fac01"
SRC_J = "tl_src_djvn1"
LOT_HARD = "2611139"
N_HARD_NODES = 1800
N_HARD_POS = 184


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


def explain_gen(sql, params):
    """EXPLAIN voi generic plan (plan_cache_mode = force_generic_plan).
    Custom plan biet gia tri tham so nen uoc luong dung va khong tai hien
    duoc benh S2 do that: tren kho that, picked V1 tham do index canh
    335.248 lan (1822 nut x 184 PO) — dung hinh dang generic plan tren
    fixture nay cho (334.800 vong, LIMIT 500). Generic plan cung la che do
    bi quan: server chay cau nay lap di lap lai, ke hoach phai dung voi
    moi lot / model, khong chi lot dich."""
    return "\n".join(lr.psql(
        "SET plan_cache_mode = 'force_generic_plan'; PREPARE p AS %s; "
        "EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) EXECUTE p(%s)" % (
            sql, ", ".join(_lit(x) for x in params)), DB))


def _buffers(plan):
    """Tong buffer: dong Buffers dau tien la cua nut goc (gom ca nut con)."""
    m = re.search(r"shared hit=(\d+)", plan)
    return int(m.group(1)) if m else -1


def _max_rows(plan):
    """So dong that lon nhat cua mot nut JOIN trong EXPLAIN ANALYZE (actual
    rows). Chi tinh nut Join: nut Append / CTE Scan duoc phep giu toan bo
    bang (vd Append canh 1809 dong) ma khong phai tich cheo. Tich cheo PO x
    nut lo hien ra o day: 1800 nut x 184 PO ~ 331k dong o mot nut Join."""
    rows = [int(m.group(2)) for m in re.finditer(
        r"(Hash Join|Nested Loop|Merge Join).*actual time=[\d.]+\.\.[\d.]+ rows=(\d+)", plan)]
    return max(rows) if rows else -1


def _edge_loops(plan):
    """So vong lon nhat cua mot Index Scan tren idx_tl_edge_src (moi vong = mot
    lan di canh). View co 2 nhanh nen moi nut quet toi da 2 nhanh; S2 dem cung
    cach nay (that: 335.248 vong = 1822 nut x 184 PO, so vong cua mot lan
    quet). Di dung thu tu nut -> edge thi <= so nut lo; tich cheo thi gap
    tram lan."""
    loops = []
    for ln in plan.splitlines():
        if "idx_tl_edge_src" in ln:
            m = re.search(r"loops=(\d+)", ln)
            if m:
                loops.append(int(m.group(1)))
    return max(loops) if loops else 0


def _exists_index_cond(plan):
    """Dong Index Cond cua EXISTS fact_serial_defect (None neu khong thay)."""
    lines = plan.splitlines()
    for i, ln in enumerate(lines):
        if "fact_serial_defect" in ln:
            for j in range(i, min(i + 3, len(lines))):
                if "Index Cond:" in lines[j]:
                    return lines[j].strip()
    return None


def _defect_loops(plan):
    """So vong lon nhat cua cac nut quet bang fact_serial_defect. V2: EXISTS
    tuong quan chay mot vong moi dong picked (loops = LIMIT). V3: CTE
    defective vat chat hoa mot lan (loops = 1 moi nhanh view)."""
    loops = []
    for ln in plan.splitlines():
        if "fact_serial_defect" in ln:
            m = re.search(r"loops=(\d+)", ln)
            if m:
                loops.append(int(m.group(1)))
    return max(loops) if loops else 0


def _exec_ms(plan):
    """Thoi gian thuc thi (ms) o dong Execution Time, -1 neu khong thay."""
    m = re.search(r"Execution Time: ([\d.]+) ms", plan)
    return float(m.group(1)) if m else -1.0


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

# SQL V1 (picked: lot_nodes -> edge + PO trong MOT CTE), lay nguyen van tu
# truy_vet_lot.py truoc vong V2 — moc cho dot bien (a): khoi phuc picked V1.
V1_SQL = ("WITH lot_nodes AS MATERIALIZED (SELECT n.node_id, n.code, n.factory "
          "FROM {v}.kg_tt_node n WHERE n.factory = $1::text AND n.node_type = 'nhan_sp' "
          "AND n.lot_no = $2::text), "
          "picked AS MATERIALIZED (SELECT n.node_id, n.code, n.factory, o.po_id, o.line_code, o.po_no "
          "FROM lot_nodes n "
          "JOIN {v}.kg_tt_edge e ON e.factory = n.factory AND e.rel = 'nhan_sp_thuoc_po' "
          "AND e.src_type = 'nhan_sp' AND e.src_id = n.node_id "
          "JOIN {v}.fact_production_order o ON o.factory = n.factory AND o.po_id = e.dst_id "
          "WHERE o.model_code = $3::text ORDER BY n.code LIMIT $4::int) "
          "SELECT p.code, s.workstation_code, s.scan_time_vn, "
          "EXISTS (SELECT 1 FROM {v}.fact_serial_defect d WHERE d.factory = $1::text "
          "AND d.label_id = p.node_id) AS has_defect, p.line_code, p.po_no, "
          "m.model_defect_count, m.model_defect_qty FROM picked p "
          "LEFT JOIN LATERAL (SELECT count(*) AS model_defect_count, "
          "coalesce(sum(f.qty), 0) AS model_defect_qty FROM {v}.fact_defect f "
          "WHERE f.factory = $1::text AND f.po_factory_code = $1::text "
          "AND f.po_id = p.po_id AND f.level = 'product' AND f.register_mode = 'model' "
          "AND f.input_type = 'MANUAL') m ON true "
          "LEFT JOIN LATERAL (SELECT a.workstation_code, a.scan_time_vn "
          "FROM {v}.fact_scan_all_process a WHERE a.factory = $1::text AND a.serial_no = p.code "
          "ORDER BY a.scan_time_vn DESC, a.scan_id DESC LIMIT 1) s ON true "
          "ORDER BY p.code").format(v=V)

# SQL V2 (picked lot_edges + EXISTS tuong quan), lay nguyen van tu
# truy_vet_lot.py truoc vong V3 — moc so sanh buffer / dot bien (a2):
# khoi phuc EXISTS thi ke hoach phai DO tren fixture defect lon.
V2_SQL = ("WITH lot_nodes AS MATERIALIZED (SELECT n.node_id, n.code, n.factory "
          "FROM {v}.kg_tt_node n WHERE n.factory = $1::text AND n.node_type = 'nhan_sp' "
          "AND n.lot_no = $2::text), "
          "lot_edges AS MATERIALIZED (SELECT n.node_id, n.code, n.factory, e.dst_id AS po_id "
          "FROM lot_nodes n "
          "JOIN {v}.kg_tt_edge e ON e.factory = n.factory AND e.rel = 'nhan_sp_thuoc_po' "
          "AND e.src_type = 'nhan_sp' AND e.src_id = n.node_id), "
          "picked AS MATERIALIZED (SELECT n.node_id, n.code, n.factory, o.po_id, o.line_code, o.po_no "
          "FROM lot_edges n "
          "JOIN {v}.fact_production_order o ON o.factory = n.factory AND o.po_id = n.po_id "
          "WHERE o.model_code = $3::text ORDER BY n.code LIMIT $4::int) "
          "SELECT p.code, s.workstation_code, s.scan_time_vn, "
          "EXISTS (SELECT 1 FROM {v}.fact_serial_defect d WHERE d.factory = $1::text "
          "AND d.label_id = p.node_id) AS has_defect, p.line_code, p.po_no, "
          "m.model_defect_count, m.model_defect_qty FROM picked p "
          "LEFT JOIN LATERAL (SELECT count(*) AS model_defect_count, "
          "coalesce(sum(f.qty), 0) AS model_defect_qty FROM {v}.fact_defect f "
          "WHERE f.factory = $1::text AND f.po_factory_code = $1::text "
          "AND f.po_id = p.po_id AND f.level = 'product' AND f.register_mode = 'model' "
          "AND f.input_type = 'MANUAL') m ON true "
          "LEFT JOIN LATERAL (SELECT a.workstation_code, a.scan_time_vn "
          "FROM {v}.fact_scan_all_process a WHERE a.factory = $1::text AND a.serial_no = p.code "
          "ORDER BY a.scan_time_vn DESC, a.scan_id DESC LIMIT 1) s ON true "
          "ORDER BY p.code").format(v=V)


def q(sql):
    return lr.psql(sql, DB)


def tao_bang():
    """Bang nguon hai nha may + view UNION ALL nhu build_sun_core.view_sql:
    factory la HANG SO moi nhanh ('FAC01' / 'DJVN1'), cac cot con lai theo
    ten. Index dung cot nhu san xuat (tren bang nguon)."""
    q("CREATE SCHEMA %s" % V)
    q("CREATE SCHEMA %s" % SRC_F)
    q("CREATE SCHEMA %s" % SRC_J)
    tables = [
        ("kg_tt_node",
         "(factory text, node_type text, node_id bigint, code text, lot_no text)",
         [("idx_tl_node_ftn", "(factory, node_type, node_id)"),
          ("idx_tl_node_code", "(node_type, code)"),
          ("idx_tl_node_tid", "(node_type, node_id)"),
          ("idx_tl_node_lot", "(node_type, lot_no)")],
         "node_type, node_id, code, lot_no"),
        ("kg_tt_edge",
         "(factory text, src_type text, src_id bigint, rel text, dst_type text, dst_id bigint)",
         [("idx_tl_edge_src", "(src_type, src_id)"),
          ("idx_tl_edge_dst", "(dst_type, dst_id)")],
         "src_type, src_id, rel, dst_type, dst_id"),
        ("fact_production_order",
         "(factory text, po_id bigint, po_no text, line_code text, model_code text)",
         [("idx_tl_po_id", "(po_id)")],
         "po_id, po_no, line_code, model_code"),
        ("fact_serial_defect",
         "(factory text, defect_id bigint, label_id bigint)",
         [("idx_tl_sdef", "(factory, label_id)")],
         "defect_id, label_id"),
        ("fact_defect",
         "(factory text, po_factory_code text, po_id bigint, level text, register_mode text, input_type text, qty numeric)",
         [("idx_tl_def_po", "(po_id)")],
         "po_factory_code, po_id, level, register_mode, input_type, qty"),
        ("fact_scan_all_process",
         "(factory text, serial_no text, workstation_code text, scan_time_vn timestamp, scan_id bigint)",
         [("idx_tl_scan_serial", "(serial_no)"),
          ("idx_tl_scan_ft", "(factory, scan_time_vn)")],
         "serial_no, workstation_code, scan_time_vn, scan_id"),
        ("fact_serial_lot",
         "(factory text, label_id bigint, lot_date date, lot_seq integer, well_formed boolean, lot_source text)",
         [("idx_tl_lot_fl", "(factory, label_id)"),
          ("idx_tl_lot_fds", "(factory, lot_date, lot_seq)")],
         "label_id, lot_date, lot_seq, well_formed, lot_source"),
    ]
    for name, cols, idxs, rest in tables:
        for s in (SRC_F, SRC_J):
            q("CREATE TABLE %s.%s %s" % (s, name, cols))
            for iname, idef in idxs:
                q("CREATE INDEX %s ON %s.%s %s" % (iname, s, name, idef))
        q("CREATE VIEW %s.%s AS SELECT 'FAC01'::text AS factory, %s FROM %s.%s "
          "UNION ALL SELECT 'DJVN1'::text AS factory, %s FROM %s.%s"
          % (V, name, rest, SRC_F, name, rest, SRC_J, name))


def seed_small():
    """Seed tay vao bang NGUON theo nha may (view tu doc duoc)."""
    q("INSERT INTO %s.fact_production_order VALUES "
      "('FAC01', 1, 'PO-A', 'L01', 'MOD-A'), ('FAC01', 2, 'PO-T1', 'L01', 'MOD-A'), "
      "('FAC01', 3, 'PO-B', 'L01', 'MOD-B')" % SRC_F)
    q("INSERT INTO %s.fact_production_order VALUES "
      "('DJVN1', 11, 'PO-D1', 'ASSB', 'MOD-A'), ('DJVN1', 12, 'PO-D2', 'ARMB', 'MOD-A'), "
      "('DJVN1', 13, 'PO-DX', 'ZZZ', 'MOD-A')" % SRC_J)
    q("INSERT INTO %s.kg_tt_node VALUES "
      "('FAC01', 'nhan_sp', 101, 'ZZ-D1', '2611131'), ('FAC01', 'nhan_sp', 102, 'ZZ-D2', '2611131'), "
      "('FAC01', 'nhan_sp', 103, 'ZZ-D3', '2611131'), ('FAC01', 'nhan_sp', 104, 'ZZ-D4', '2611131'), "
      "('FAC01', 'nhan_sp', 105, 'AA-X1', '2611132'), ('FAC01', 'po', 999, 'ZZ-PO', '2611131')" % SRC_F)
    q("INSERT INTO %s.kg_tt_node VALUES "
      "('DJVN1', 'nhan_sp', 201, 'DJ-D1', '2611131'), ('DJVN1', 'nhan_sp', 202, 'DJ-D2', '2611131'), "
      "('DJVN1', 'nhan_sp', 203, 'DJ-D3', '2611131'), ('DJVN1', 'nhan_sp', 204, 'DJ-D4', '2611131')" % SRC_J)
    q("INSERT INTO %s.kg_tt_edge VALUES "
      "('FAC01', 'nhan_sp', 101, 'nhan_sp_thuoc_po', 'po', 1), "
      "('FAC01', 'nhan_sp', 102, 'nhan_sp_thuoc_po', 'po', 1), "
      "('FAC01', 'nhan_sp', 103, 'nhan_sp_thuoc_po', 'po', 2), "
      "('FAC01', 'nhan_sp', 104, 'nhan_sp_thuoc_po', 'po', 3), "
      "('FAC01', 'nhan_sp', 105, 'nhan_sp_thuoc_po', 'po', 1)" % SRC_F)
    q("INSERT INTO %s.kg_tt_edge VALUES "
      "('DJVN1', 'nhan_sp', 201, 'nhan_sp_thuoc_po', 'po', 11), "
      "('DJVN1', 'nhan_sp', 202, 'nhan_sp_thuoc_po', 'po', 12), "
      "('DJVN1', 'nhan_sp', 203, 'nhan_sp_thuoc_po', 'po', 13), "
      "('DJVN1', 'nhan_sp', 204, 'nhan_sp_thuoc_po', 'po', 11)" % SRC_J)
    q("INSERT INTO %s.fact_serial_defect VALUES ('FAC01', 9001, 102)" % SRC_F)
    q("INSERT INTO %s.fact_defect VALUES "
      "('FAC01', 'FAC01', 2, 'product', 'model', 'MANUAL', 7), "
      "('FAC01', 'FAC01', 2, 'product', 'serial', 'MANUAL', 100), "
      "('FAC01', 'FAC01', 2, 'serial', 'model', 'MANUAL', 100), "
      "('FAC01', 'FAC01', 2, 'product', 'model', 'AUTO', 100), "
      "('FAC01', 'DJVN1', 2, 'product', 'model', 'MANUAL', 100)" % SRC_F)
    q("INSERT INTO %s.fact_defect VALUES "
      "('DJVN1', 'DJVN1', 12, 'product', 'model', 'MANUAL', 6), "
      "('DJVN1', 'DJVN1', 12, 'product', 'model', 'MANUAL', 14), "
      "('DJVN1', 'DJVN1', 2, 'product', 'model', 'MANUAL', 100)" % SRC_J)
    q("INSERT INTO %s.fact_scan_all_process VALUES "
      "('FAC01', 'ZZ-D1', 'ST-A', '2026-09-05 07:00', 1), "
      "('FAC01', 'ZZ-D1', 'ST-B', '2026-09-05 09:00', 2), "
      "('FAC01', 'ZZ-D1', 'ST-C', '2026-09-05 06:00', 9), "
      "('FAC01', 'ZZ-D2', 'ST-A', '2026-09-05 08:00', 3)" % SRC_F)
    q("INSERT INTO %s.fact_scan_all_process VALUES "
      "('DJVN1', 'ZZ-D1', 'ST-Z', '2026-09-05 23:00', 10), "
      "('DJVN1', 'DJ-D1', 'ST-A', '2026-09-05 07:00', 4)" % SRC_J)
    q("INSERT INTO %s.fact_serial_lot VALUES "
      "('FAC01', 101, '2026-01-05', 1, true, 'label'), "
      "('FAC01', 102, '2026-01-05', 2, true, 'label'), "
      "('FAC01', 103, '2026-01-05', 4, true, 'label'), "
      "('FAC01', 104, '2026-01-05', 9, true, 'label'), "
      "('FAC01', 105, '2026-01-05', 7, false, 'label')" % SRC_F)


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


def seed_hard():
    """Tai hien du lieu that (S2 do lo 2611131: 1822 nut, 184 PO cung model):
    60k nut 'A...' (400 lo khac, khong canh) + 184 PO FAC01 cung model MOD-A
    + lo dich LOT_HARD 1800 nut, moi nut mot canh toi mot trong 184 PO."""
    q("INSERT INTO %s.kg_tt_node (factory, node_type, node_id, code, lot_no) "
      "SELECT 'FAC01', 'nhan_sp', 100000 + k, 'A' || lpad(k::text, 6, '0'), "
      "'LOT-FILL-' || (k %% 400) FROM generate_series(1, 60000) k" % SRC_F)
    q("INSERT INTO %s.fact_production_order (factory, po_id, po_no, line_code, model_code) "
      "SELECT 'FAC01', 1000 + k, 'PO-H' || lpad(k::text, 3, '0'), 'L01', 'MOD-A' "
      "FROM generate_series(0, %d) k" % (SRC_F, N_HARD_POS - 1))
    q("INSERT INTO %s.kg_tt_node (factory, node_type, node_id, code, lot_no) "
      "SELECT 'FAC01', 'nhan_sp', 200000 + k, 'H' || lpad(k::text, 6, '0'), '%s' "
      "FROM generate_series(1, %d) k" % (SRC_F, LOT_HARD, N_HARD_NODES))
    q("INSERT INTO %s.kg_tt_edge (factory, src_type, src_id, rel, dst_type, dst_id) "
      "SELECT 'FAC01', 'nhan_sp', 200000 + k, 'nhan_sp_thuoc_po', 'po', "
      "1000 + (k %% %d) FROM generate_series(1, %d) k" % (SRC_F, N_HARD_POS, N_HARD_NODES))
    # Canh dem: bang canh that co hang trieu dong (moi rel); 300k canh dem
    # (5 canh / nut dem, dst xoay trong 184 PO dich) lam quet het bang canh
    # dat nhu that, de planner khong tron duong quet-het re mat. Cac nut
    # duoc truy van (lo nho + lo dich) van chi co dung 1 canh / nut.
    q("INSERT INTO %s.kg_tt_edge (factory, src_type, src_id, rel, dst_type, dst_id) "
      "SELECT 'FAC01', 'nhan_sp', 100000 + (k %% 60000) + 1, 'nhan_sp_thuoc_po', 'po', "
      "1000 + (k %% %d) FROM generate_series(1, 300000) k" % (SRC_F, N_HARD_POS))
    # Bang defect DU LON (V3): 20k dong FAC01 cho label ngoai lo (300001+,
    # khong nut nao trong lo dich co label nay) + 2 serial trong lo dich
    # co defect that (H000002/H000003, node 200002/200003) + 1 dong DJVN
    # cung label voi H000001 (node 200001) de bat loi bo loc factory.
    q("INSERT INTO %s.fact_serial_defect (factory, defect_id, label_id) "
       "SELECT 'FAC01', 900000 + k, 300000 + k FROM generate_series(1, 20000) k" % SRC_F)
    q("INSERT INTO %s.fact_serial_defect VALUES "
       "('FAC01', 910001, 200002), ('FAC01', 910002, 200003)" % SRC_F)
    q("INSERT INTO %s.fact_serial_defect VALUES ('DJVN1', 920001, 200001)" % SRC_J)


def ca_ke_hoach():
    new = lot.sql_serials_in_lot()
    q("ANALYZE")
    check("cu = moi tren lo dich (limit 500)",
          run(OLD_SQL, [F, LOT_HARD, MODEL, 500]) == run(new, [F, LOT_HARD, MODEL, 500]))
    check("V1 = moi tren lo dich (limit 500)",
          run(V1_SQL, [F, LOT_HARD, MODEL, 500]) == run(new, [F, LOT_HARD, MODEL, 500]))
    check("V2 = moi tren lo dich (limit 500)",
          run(V2_SQL, [F, LOT_HARD, MODEL, 500]) == run(new, [F, LOT_HARD, MODEL, 500]))
    # Fixture defect DU LON (de bai V3): >= 20k dong, phan lon label ngoai lo.
    n_def = int(q("SELECT count(*) FROM %s.fact_serial_defect" % V)[0])
    print("  fact_serial_defect: %s dong" % n_def)
    check("bang defect >= 20000 dong", n_def >= 20000)
    got_hard = dict((r[0], r[3]) for r in run(new, [F, LOT_HARD, MODEL, 500]))
    check("has_defect lo dich: H000001 f / H000002 t / H000003 t / H000004 f",
          got_hard.get("H000001") == "f" and got_hard.get("H000002") == "t"
          and got_hard.get("H000003") == "t" and got_hard.get("H000004") == "f")
    for lim in (50, 500):
        plan_cu = explain_gen(OLD_SQL, [F, LOT_HARD, MODEL, lim])
        plan_v1 = explain_gen(V1_SQL, [F, LOT_HARD, MODEL, lim])
        plan_moi = explain_gen(new, [F, LOT_HARD, MODEL, lim])
        buf_cu, buf_v1, buf_moi = _buffers(plan_cu), _buffers(plan_v1), _buffers(plan_moi)
        print("  LIMIT %s buffer (generic): phang %s / V1 %s / moi %s" % (lim, buf_cu, buf_v1, buf_moi))
        print("  LIMIT %s max rows (generic): phang %s / V1 %s / moi %s"
              % (lim, _max_rows(plan_cu), _max_rows(plan_v1), _max_rows(plan_moi)))
        print("  LIMIT %s vong edge (generic): phang %s / V1 %s / moi %s"
              % (lim, _edge_loops(plan_cu), _edge_loops(plan_v1), _edge_loops(plan_moi)))
        print("  moi plan: %s" % [ln.strip() for ln in plan_moi.splitlines()
                                    if "Scan" in ln or "Join" in ln or "Sort" in ln][:6])
        check("LIMIT %s: ke hoach moi khong Index Scan (node_type, code)" % lim,
              "idx_tl_node_code" not in plan_moi)
        check("LIMIT %s: ke hoach moi dung index (node_type, lot_no)" % lim,
              "idx_tl_node_lot" in plan_moi)
        check("LIMIT %s: khong tich cheo PO x nut (max rows %s <= %s nut)"
              % (lim, _max_rows(plan_moi), N_HARD_NODES),
              0 <= _max_rows(plan_moi) <= N_HARD_NODES)
        check("LIMIT %s: vong quet edge <= so nut (%s <= %s)"
              % (lim, _edge_loops(plan_moi), N_HARD_NODES),
              0 <= _edge_loops(plan_moi) <= N_HARD_NODES)
        check("LIMIT %s: buffer moi < V1 (%s < %s)" % (lim, buf_moi, buf_v1),
              0 <= buf_moi < buf_v1)
        plan_v2 = explain_gen(V2_SQL, [F, LOT_HARD, MODEL, lim])
        buf_v2 = _buffers(plan_v2)
        print("  LIMIT %s buffer (generic): V2 %s / moi %s / thoi gian moi %s ms"
              % (lim, buf_v2, buf_moi, _exec_ms(plan_moi)))
        print("  LIMIT %s vong quet defect: V2 %s / moi %s"
              % (lim, _defect_loops(plan_v2), _defect_loops(plan_moi)))
        print("  moi defect plan: %s" % [ln.strip() for ln in plan_moi.splitlines()
                                          if "fact_serial_defect" in ln or "defective" in ln][:4])
        check("LIMIT %s: SQL moi khong co EXISTS tuong quan" % lim,
              "EXISTS" not in new)
        check("LIMIT %s: bang defect chi quet 1 lan (%s <= 1)" % (lim, _defect_loops(plan_moi)),
              _defect_loops(plan_moi) <= 1)
        check("LIMIT %s: V2 quet defect theo so dong (%s > 1)" % (lim, _defect_loops(plan_v2)),
              _defect_loops(plan_v2) > 1)
        check("LIMIT %s: buffer moi < V2 (%s < %s)" % (lim, buf_moi, buf_v2),
              0 <= buf_moi < buf_v2)
    # So sanh buffer voi phang cu chi cong bang khi ca hai cham du so nut:
    # lot_edges duoc vat chat hoa cho ca 1800 nut truoc LIMIT, con phang cu
    # dung sau LIMIT dong. LIMIT 2000 (qua ca lo) custom plan: moi < cu.
    buf_cu_full = _buffers(explain(OLD_SQL, [F, LOT_HARD, MODEL, 2000]))
    buf_moi_full = _buffers(explain(new, [F, LOT_HARD, MODEL, 2000]))
    print("  LIMIT 2000 buffer (custom): phang %s / moi %s" % (buf_cu_full, buf_moi_full))
    check("LIMIT 2000: buffer moi < phang cu (%s < %s)" % (buf_moi_full, buf_cu_full),
          0 <= buf_moi_full < buf_cu_full)
    # Bang V2 (chi ghi nhan): tren view hai nhanh, factory la hang so moi
    # nhanh nen Index Cond cua EXISTS V2 chi con label_id (S2 do that).
    cond = _exists_index_cond(explain_gen(V2_SQL, [F, LOT_HARD, MODEL, 500]))
    print("  V2 EXISTS fact_serial_defect Index Cond: %s" % cond)
    plan_count = explain(lot.sql_count_serials_in_lot(), [F, LOT_HARD, MODEL])
    plan_seqs = explain(lot.sql_lot_seqs(), [F, MODEL, "2026-01-05"])
    print("  count: buffer %s / max rows %s" % (_buffers(plan_count), _max_rows(plan_count)))
    print("  seqs: buffer %s / max rows %s" % (_buffers(plan_seqs), _max_rows(plan_seqs)))
    check("count khong dung code index", "idx_tl_node_code" not in plan_count)
    check("seqs khong dung code index", "idx_tl_node_code" not in plan_seqs)
    print("  count plan: %s" % [ln.strip() for ln in plan_count.splitlines() if "Scan" in ln][:3])
    print("  seqs plan: %s" % [ln.strip() for ln in plan_seqs.splitlines() if "Scan" in ln][:3])

def ca_dot_bien():
    new = lot.sql_serials_in_lot()
    # (a) khoi phuc picked V1 -> ke hoach DO tren fixture moi: V1 van tich
    # cheo PO x nut (max rows >> so nut) va quet edge gap tram lan.
    check("dot bien (a): SQL hien tai khac picked V1", new != V1_SQL)
    check("dot bien (a): SQL hien tai khac SQL cu", new != OLD_SQL)
    check("dot bien (a2): SQL hien tai khac SQL V2 (EXISTS)", new != V2_SQL)
    plan_v1 = explain_gen(V1_SQL, [F, LOT_HARD, MODEL, 500])
    buf_v1 = _buffers(plan_v1)
    buf_moi = _buffers(explain_gen(new, [F, LOT_HARD, MODEL, 500]))
    print("  dot bien (a): V1 buffer %s / max rows %s / vong edge %s / moi buffer %s"
          % (buf_v1, _max_rows(plan_v1), _edge_loops(plan_v1), buf_moi))
    check("dot bien (a): picked V1 van tich cheo (max rows %s > %s)"
          % (_max_rows(plan_v1), 50 * N_HARD_NODES),
          _max_rows(plan_v1) > 50 * N_HARD_NODES)
    check("dot bien (a): picked V1 ton buffer hon moi (%s > %s)" % (buf_v1, buf_moi),
          buf_v1 > buf_moi)
    # (a2) khoi phuc EXISTS V2 -> tren fixture defect lon, bang defect lai
    # quet theo so dong va ton buffer hon SQL moi.
    plan_v2 = explain_gen(V2_SQL, [F, LOT_HARD, MODEL, 500])
    print("  dot bien (a2): V2 buffer %s / vong defect %s / moi buffer %s"
          % (_buffers(plan_v2), _defect_loops(plan_v2), buf_moi))
    check("dot bien (a2): V2 quet defect theo so dong (%s > 1)" % _defect_loops(plan_v2),
          _defect_loops(plan_v2) > 1)
    check("dot bien (a2): V2 ton buffer hon moi (%s > %s)" % (_buffers(plan_v2), buf_moi),
          _buffers(plan_v2) > buf_moi)
    # (b) bo dieu kien model_code -> serial MOD-B lot vao.
    # $3::text = $3::text: luon dung nhung giu $3 co kieu (TRUE lam PREPARE bao
    # 'could not determine data type of parameter $3').
    mut_b = new.replace("o.model_code = $3::text", "$3::text = $3::text")
    check("dot bien (b): da bo duoc model_code", mut_b != new)
    check("dot bien (b): thieu model_code thi ZZ-D4 (MOD-B) lot vao",
          any(r[0] == "ZZ-D4" for r in run(mut_b, [F, LOT, MODEL, 500])))
    # (b2) bo d.factory = $1 trong CTE defective -> defect nha may khac lot vao:
    # DJVN co dong defect cho label 200001 (H000001) nen H000001 sai thanh True.
    mut_b2 = new.replace("d.factory = $1::text", "$1::text = $1::text")
    check("dot bien (b2): da bo duoc d.factory", mut_b2 != new)
    got_b2 = dict((r[0], r[3]) for r in run(mut_b2, [F, LOT_HARD, MODEL, 500]))
    check("dot bien (b2): bo loc factory thi H000001 (defect DJVN) lot vao True",
          got_b2.get("H000001") == "t")
    # (c) has_defect luon False -> serial co defect that khong con True.
    mut_c = new.replace("(df.label_id IS NOT NULL) AS has_defect",
                        "false AS has_defect")
    check("dot bien (c): da thay duoc has_defect", mut_c != new)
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
        seed_hard()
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
