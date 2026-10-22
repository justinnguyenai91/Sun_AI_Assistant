# -*- coding: utf-8 -*-
"""Kiem thu job nap mes_raw (G9.2): ten DB, xoay vong, manifest, loc nha may.

Chay:  python tests/test_load_raw.py      (tu thu muc Backend). Khong goi Groq / MES.
Phan (b) can Docker va image sun-postgres: tao container tam `sun_test_<ngau nhien>`, dump va
nap ben trong no, xong `docker rm -f -v` dung ten do. Khong dung toi sun_dw, sun_postgres hay _data.
"""
import io
import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import drive_fetch as df  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

logging.basicConfig(level=logging.WARNING, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
IMAGE = "dthausdockerhub/aichatbox:sun-postgres"
ENV_KEYS = ("DW_PG_EXEC", "DW_PG_USER", "DW_BACKUP_DIR_IN_PG", "DW_RESTORE_JOBS", "DW_KEEP")


def check(name, cond):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name)


# Moi lenh psql lot ra ngoai trong phan thuan phai roi vao container KHONG ton tai, khong bao gio
# vao sun_dw mac dinh cua _exec_prefix()
_ENV0 = {k: os.environ.get(k) for k in ENV_KEYS}
NOWHERE = "sun_test_khong_ton_tai_" + secrets.token_hex(4)
os.environ["DW_PG_EXEC"] = "docker exec -i " + NOWHERE


def restore_env(saved):
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


# --------------------------------------------------------------------------- (a) phan thuan
check("ten DB TMS", lr.db_name("TMS", "TMS_backup_2026-09-18_2210.sql") == "raw_tms_20260918")
check("ten DB DJVN", lr.db_name("DJVN", "DJVN_backup_2026-09-18_2230.sql") == "raw_djvn_20260918")
check("ngay sai -> None", lr.db_name("TMS", "TMS_backup_2026-13-40_2210.sql") is None)
check("khong phai backup -> None", lr.db_name("TMS", "readme.sql") is None)
check("nguon la -> None", lr.db_name("FAC02", "FAC02_backup_2026-09-18_2210.sql") is None)

TRAPS = ["tms_review", "djvn_review", "raw_tms_2026091", "raw_tms_20260918_x", "sun_mes", "postgres",
         "sun_dw", "template1", "raw_fac02_20260101", "RAW_TMS_20200101", "raw_tms_20200101 ",
         "xraw_tms_20200101"]
names = TRAPS + ["raw_tms_20260915", "raw_tms_20260916", "raw_tms_20260917", "raw_tms_20260918",
                 "raw_djvn_20260917", "raw_djvn_20260918", "raw_tms_20260910_loading"]
drop = lr.pick_drop(names, 3)
check("pick_drop: dung ban cu + loading", sorted(drop) == ["raw_tms_20260910_loading", "raw_tms_20260915"])
check("pick_drop: bay khong bao gio bi chon", not set(drop) & set(TRAPS))
check("pick_drop: chi co bay -> rong", lr.pick_drop(TRAPS, 1) == [])
drop1 = lr.pick_drop(names, 1)
check("pick_drop keep=1", sorted(drop1) == ["raw_djvn_20260917", "raw_tms_20260910_loading", "raw_tms_20260915",
                                              "raw_tms_20260916", "raw_tms_20260917"])
check("pick_drop keep=0 van giu 1", "raw_tms_20260918" not in lr.pick_drop(names, 0))
for bad in TRAPS:
    try:
        lr.drop_db(bad)
        check("drop_db phai tu choi %r" % bad, False)
    except lr.LoadError:
        pass
check("newest_db", lr.newest_db(names, "TMS") == "raw_tms_20260918" and lr.newest_db(TRAPS, "TMS") is None)
# \d cua re khop chu so Unicode: ten gia "raw_tms_2026091８" khong duoc thanh DB raw
for bad in ("raw_tms_2026091８", "raw_tms_２０２６０９１８", "raw_djvn_20260918_loading８"):
    check("chu so Unicode khong phai DB raw %r" % bad, lr.parse_raw(bad) is None)
check("newest_db bo ten chu so Unicode", lr.newest_db(["raw_tms_20260917", "raw_tms_2026091８"], "TMS")
      == "raw_tms_20260917")
check("db_name bo ngay chu so Unicode", lr.db_name("TMS", "TMS_backup_2026-09-1８_2210.sql") is None)

check("LIVE chi TMS/DJVN", lr.LIVE == {"TMS": "FAC01", "DJVN": "DJVN1"})
check("CORE_TABLES khong trung", len(set(lr.CORE_TABLES)) == len(lr.CORE_TABLES))
# 55 cua tai lieu + t_model_process_defect (B03c) + 16 bang duyet 21/09 (B03t) + t_md_uom (B03y)
# + t_label, t_label_detail (B03e3c, duyet 23/09) + 14 bang nhan/nguoi/sua chua (B27a, duyet 23/09)
# + t_stock_movement_adjustment_history (B04k, duyet 29/09) + t_period_closing, t_md_period_closing (B09a, duyet 30/09)
# + t_serial_label_verification, t_serial_label_verification_scan (B10b-0c, chu SP H17=a 08/10)
# + t_md_work_form, t_md_detail_time, t_md_stock, t_md_zone (MHM, chu SP duyet 22/10: cay Ca + cay Kho cho KG)
check("CORE_TABLES 98 ten", len(lr.CORE_TABLES) == 98)
check("B09a: hai bang ky dong so trong CORE_TABLES, loc nha may, khong *_history",
      {"t_period_closing", "t_md_period_closing"} <= set(lr.CORE_TABLES)
      and not {"t_period_closing", "t_md_period_closing"} & lr.NO_FACTORY_FILTER
      and "t_period_closing_history" not in lr.CORE_TABLES)
# B03y: bang TEN don vi (khong phai t_md_unit_id), co i_factory_code o ca hai dump -> loc nha may
check("t_md_uom trong CORE_TABLES", "t_md_uom" in lr.CORE_TABLES)
check("t_md_uom khong nam trong NO_FACTORY_FILTER", "t_md_uom" not in lr.NO_FACTORY_FILTER)
check("khong nap t_md_unit_id (bang ID, khong co ten)", "t_md_unit_id" not in lr.CORE_TABLES)
# Dung muc "Khong nap o G9": cam _history va bang nhan (tien to) — tru dung cac bang chu san pham
# duyet 23/09 (B03e3c: vat tu theo nhan; B27a: dot 1 nhan + con nguoi). t_inspection_gr_label_result
# la ket qua kiem nhap theo nhan, khong phai bang nhan nen khong bi chan
LABEL_23_09 = {"t_label", "t_label_detail"}
# B27a: dung tap da duyet — them mot bang nhan/HR khac (vd t_serial_label_verification) phai sua test
B27A = {
    "t_serial_label", "t_serial_label_detail", "t_serial_label_construction",
    "t_box_label", "t_box_label_detail", "t_box_label_detail_package", "t_box_label_production_detail",
    "t_intertrade_label", "t_intertrade_label_detail",
    "t_hr_employee", "t_hr_department", "t_md_employee_info", "t_md_daily_workforce_info",
    "t_process_defect_repair",
}
check("B27a: 14 bang", len(B27A) == 14)
check("B27a: ca 14 bang nam trong CORE_TABLES", B27A <= set(lr.CORE_TABLES))
# B04k: ngoai le DUY NHAT cua luat *_history (chu SP duyet 29/09) — nhap SX RETURN chi nam o bang nay.
# Them *_history khac phai qua chu SP va sua test nay.
B04K = {"t_stock_movement_adjustment_history"}
check("*_history trong CORE_TABLES chi dung t_stock_movement_adjustment_history",
      {t for t in lr.CORE_TABLES if t.endswith("_history")} == B04K)
check("B04k: bang history loc nha may (khong nam trong NO_FACTORY_FILTER)", not (B04K & set(lr.NO_FACTORY_FILTER)))
check("bang nhan trong CORE_TABLES chi dung {t_label, t_label_detail}",
      {t for t in lr.CORE_TABLES if t.startswith("t_label")} == LABEL_23_09)
_NHAN_TIEN_TO = ("t_box_label", "t_serial_label", "t_intertrade_label")
# B10b-0c (chu SP H17=a 08/10): them DUNG hai bang xac nhan lap rap; t_serial_label_verification_result* van cam
B10B0C = {"t_serial_label_verification", "t_serial_label_verification_scan"}
# MHM (chu SP duyet 22/10, mo hinh mien M8): 4 bang danh muc cay Ca + cay Kho, loc nha may, khong *_history
MHM = {"t_md_work_form", "t_md_detail_time", "t_md_stock", "t_md_zone"}
check("MHM: 4 bang trong CORE_TABLES, loc nha may (khong NO_FACTORY_FILTER), khong *_history",
      MHM <= set(lr.CORE_TABLES) and not (MHM & set(lr.NO_FACTORY_FILTER))
      and not [t for t in lr.CORE_TABLES if t.endswith("_history") and t[:-len("_history")] in MHM])
check("t_box_label*/t_serial_label*/t_intertrade_label* trong CORE_TABLES dung tap B27a + B10b-0c", {
    t for t in lr.CORE_TABLES if t.startswith(_NHAN_TIEN_TO)} == {t for t in B27A | B10B0C if t.startswith(_NHAN_TIEN_TO)})
check("B10b-0c: hai bang loc nha may (khong NO_FACTORY_FILTER)", not (B10B0C & set(lr.NO_FACTORY_FILTER)))
check("bang HR/nguoi trong CORE_TABLES dung tap B27a", {
    t for t in lr.CORE_TABLES if t.startswith("t_hr_") or "employee" in t or "workforce" in t} == {
    "t_hr_employee", "t_hr_department", "t_md_employee_info", "t_md_daily_workforce_info"})
check("t_label/t_label_detail loc nha may (khong nam trong NO_FACTORY_FILTER)",
      not (LABEL_23_09 & set(lr.NO_FACTORY_FILTER)))
# DDL hai dump (pg_restore -s 23/09) deu co i_factory_code -> phai loc nha may, khong duoc thoat loc
check("B27a: khong bang nao nam trong NO_FACTORY_FILTER", not (B27A & set(lr.NO_FACTORY_FILTER)))
NEW_21_09 = (
    "t_stock_closing_report_closing_qty", "t_line_stock_report_closing",
    "t_supplier_stock_report_closing", "t_maintenance_stock_closing_report_closing_qty",
    "t_md_good_receipt_plan", "t_md_good_issue_plan", "t_md_purchase_gr_plan",
    "t_md_production_gr_plan", "t_md_production_gi_plan", "t_md_shipping_gi_plan", "t_md_bin",
    "t_maintenance_equipment", "t_inspection_gr_plan_result", "t_inspection_gr_label_result",
    "t_md_gr_planning", "t_common_code",
)
check("16 bang duyet 21/09", len(set(NEW_21_09)) == 16)
check("16 bang duyet 21/09 nam trong CORE_TABLES", not [t for t in NEW_21_09 if t not in lr.CORE_TABLES])
# (tester B03t) muc "Khong nap o G9" cua docs/kho-du-lieu-MES.md: tien to/ten cam ngoai nhan + _history
_CAM_TIEN_TO = ("t_equipment_raw_data_", "t_interface_data", "qrtz_", "document_")
_CAM_TEN = {"email_record", "data_directory_error_log", "t_hr_overtime", "t_key_material_price",
            "t_material_costing", "t_md_sales_price"}
check("CORE_TABLES khong co bang cam (raw_data/interface/qrtz/document/HR/gia)", not [
    t for t in lr.CORE_TABLES if t.startswith(_CAM_TIEN_TO) or t in _CAM_TEN])
check("CORE_TABLES ten thuong dang t_[a-z0-9_]", not [
    t for t in lr.CORE_TABLES if not isinstance(t, str) or re.fullmatch(r"t_[a-z0-9_]+", t) is None])
# B09a: hai bang ky dong so (chu SP duyet 30/09) — cac phep dem theo dot cu bo chung ra
B09A = {"t_period_closing", "t_md_period_closing"}
check("16 bang moi doi chu ky so voi 56 ten cu",
      lr.tables_sig([t for t in lr.CORE_TABLES if t not in NEW_21_09]) != lr.tables_sig(lr.CORE_TABLES)
      and len([t for t in lr.CORE_TABLES
               if t not in NEW_21_09 and t != "t_md_uom" and t not in LABEL_23_09 and t not in B27A
               and t not in B04K and t not in B09A and t not in B10B0C and t not in MHM]) == 56)
check("B27a doi chu ky so voi 75 ten truoc do",
      len([t for t in lr.CORE_TABLES if t not in B27A and t not in B04K and t not in B09A and t not in B10B0C and t not in MHM]) == 75
      and lr.tables_sig([t for t in lr.CORE_TABLES if t not in B27A and t not in B04K and t not in B09A
                         and t not in B10B0C and t not in MHM])
      != lr.tables_sig([t for t in lr.CORE_TABLES if t not in B04K and t not in B09A and t not in B10B0C and t not in MHM]))
# B04k: them bang doi chu ky -> DB raw 89 bang cu tu nap lai o lan chay sau, khong can --force
check("B04k doi chu ky so voi 89 ten truoc do",
      len([t for t in lr.CORE_TABLES if t not in B04K and t not in B09A and t not in B10B0C and t not in MHM]) == 89
      and lr.tables_sig([t for t in lr.CORE_TABLES if t not in B04K and t not in B09A and t not in B10B0C and t not in MHM])
      != lr.tables_sig([t for t in lr.CORE_TABLES if t not in B09A and t not in B10B0C and t not in MHM]))
# B09a: cung vay — DB raw 90 bang (truoc 30/09) tu nap lai o lan chay sau (rui ro da biet: nap lai toan bo raw)
check("B09a doi chu ky so voi 90 ten truoc do",
      len([t for t in lr.CORE_TABLES if t not in B09A and t not in B10B0C and t not in MHM]) == 90
      and lr.tables_sig([t for t in lr.CORE_TABLES if t not in B09A and t not in B10B0C and t not in MHM])
      != lr.tables_sig([t for t in lr.CORE_TABLES if t not in B10B0C and t not in MHM]))
# B10b-0c: cung vay — DB raw 92 bang (truoc 08/10) tu nap lai o lan chay sau (job dem, khong can --force)
check("B10b-0c doi chu ky so voi 92 ten truoc do",
      len([t for t in lr.CORE_TABLES if t not in B10B0C and t not in MHM]) == 92
      and lr.tables_sig([t for t in lr.CORE_TABLES if t not in B10B0C and t not in MHM])
      != lr.tables_sig([t for t in lr.CORE_TABLES if t not in MHM]))
# MHM: cung vay — DB raw 94 bang (truoc 22/10) tu nap lai o lan chay sau (job dem, khong can --force)
check("MHM doi chu ky so voi 94 ten truoc do",
      len([t for t in lr.CORE_TABLES if t not in MHM]) == 94
      and lr.tables_sig([t for t in lr.CORE_TABLES if t not in MHM]) != lr.tables_sig(lr.CORE_TABLES))
check("chi t_common_code trong 16 bang moi la khong loc",
      set(NEW_21_09) & set(lr.NO_FACTORY_FILTER) == {"t_common_code"})

GOOD = {"name": "TMS_backup_2026-09-18_2210.sql", "id": "1abc", "size": 10, "complete": True}
check("manifest tot", lr.source_entry({"files": {"TMS": GOOD}}, "TMS")[0] is GOOD)
for label, m in [
    ("manifest rong", {}),
    ("manifest None", None),
    ("files la list", {"files": []}),
    ("entry la chuoi", {"files": {"TMS": "x"}}),
    ("incomplete", {"files": {"TMS": dict(GOOD, complete=False)}}),
    ("complete la chuoi", {"files": {"TMS": dict(GOOD, complete="true")}}),
    ("ten co ..", {"files": {"TMS": dict(GOOD, name="../TMS_backup_2026-09-18_2210.sql")}}),
    ("ten co khoang trang", {"files": {"TMS": dict(GOOD, name="a b_backup_2026-09-18_2210.sql")}}),
    ("ten khong ngay", {"files": {"TMS": dict(GOOD, name="TMS.sql")}}),
    ("thieu id", {"files": {"TMS": dict(GOOD, id=None)}}),
    ("nguon khac", {"files": {"DJVN": GOOD}}),
]:
    e, why = lr.source_entry(m, "TMS")
    check("bo qua: " + label, e is None and why)

TOC = """;
; Archive created at 2026-09-18 22:10:00
215; 1259 16390 TABLE public t_md_factory postgres
216; 1259 16391 TABLE public t_md_line postgres
217; 1259 16392 TABLE other t_md_plant postgres
4100; 0 16390 TABLE DATA public t_md_factory postgres
300; 1259 16400 SEQUENCE public t_md_line_id_seq postgres
"""
check("parse_toc", lr.parse_toc(TOC) == {"t_md_factory", "t_md_line"})

tmp = tempfile.mkdtemp(prefix="sun_test_lr_")
try:
    check("load_manifest thieu -> rong", lr.read_load_manifest(tmp)["dbs"] == {})
    with open(os.path.join(tmp, lr.LOAD_MANIFEST_NAME), "w", encoding="utf-8") as f:
        f.write("{hong")
    check("load_manifest hong -> rong", lr.read_load_manifest(tmp)["dbs"] == {})
    lr.write_load_manifest(tmp, {"dbs": {"raw_tms_20260918": {"status": "ok"}, "x": "rac"}})
    check("load_manifest ghi/doc", list(lr.read_load_manifest(tmp)["dbs"]) == ["raw_tms_20260918"])
    check("khong con .tmp", not os.path.exists(os.path.join(tmp, lr.LOAD_MANIFEST_NAME + ".tmp")))
finally:
    shutil.rmtree(tmp, ignore_errors=True)


# --------------------------------------------------------------------------- (a2) ca co tinh lam hong
# Ten bay: khong bao gio duoc DROP (ca pick_drop lan drop_db)
TRAPS2 = ["raw_tms_20260918 ", "RAW_TMS_20260918", "raw_tms_20260918;drop database sun_mes",
          "raw_tms_20261399", "raw_other_20260918", "raw_tms_20260918\n", "raw_tms_20260918_loading\n",
          'raw_tms_20260918"; DROP DATABASE sun_mes; --', "raw_djvn_00000000", "raw_tms_20260230"]
real3 = ["raw_tms_20260916", "raw_tms_20260917", "raw_tms_20260918"]
d2 = lr.pick_drop(TRAPS2 + real3, 3)
check("a2 pick_drop: bay khong bi chon %r" % d2, not set(d2) & set(TRAPS2))
check("a2 pick_drop: ngay khong ton tai khong day ban that ra %r" % d2, d2 == [])
check("a2 newest_db khong chon ngay khong ton tai: %r" % lr.newest_db(TRAPS2 + real3, "TMS"),
      lr.newest_db(TRAPS2 + real3, "TMS") == "raw_tms_20260918")
for bad in TRAPS2:
    try:
        lr.drop_db(bad)  # lot rao -> psql vao container NOWHERE -> LoadError "docker thoat"
        check("a2 drop_db phai tu choi %r" % bad, False)
    except lr.LoadError as e:
        check("a2 drop_db phai tu choi bang rao ten (khong phai nho docker loi) %r" % bad, "tu choi" in str(e))
# _q: ten co ky tu dieu khien/ngoac kep khong duoc lot vao SQL
for bad in ("t_md_line\n", 't_md_line"', "t_md_line; drop", "T_MD_LINE", ""):
    try:
        lr._q(bad)
        check("a2 _q phai tu choi %r" % bad, False)
    except lr.LoadError:
        pass
# TOC doc hai: ten bang la chi bi bo qua, chi hang so CORE_TABLES di vao -t / SQL
EVIL_TOC = ('215; 1259 16390 TABLE public t_md_line";DROP postgres\n'
            "216; 1259 16391 TABLE public t_md_line$x postgres\n"
            "217; 1259 16392 TABLE public t_md_factory postgres\n")
evil = lr.parse_toc(EVIL_TOC)
check("a2 TOC doc hai chi con bang loi hop le", [t for t in lr.CORE_TABLES if t in evil] == ["t_md_factory"])
# Xoay vong: dung keep / it hon / keep 0, am, chu -> khong bao gio xoa het
check("a2 dung 3 ban keep=3 -> khong xoa", lr.pick_drop(real3, 3) == [])
check("a2 it hon keep -> khong xoa", lr.pick_drop(real3[:1], 3) == [])
for k in (0, -1, -100):
    check("a2 keep=%d van giu ban moi nhat" % k, lr.pick_drop(real3, k) == ["raw_tms_20260917", "raw_tms_20260916"])
try:
    lr.pick_drop(real3, "abc")
    check("a2 keep='abc' phai loi truoc khi chon", False)
except (ValueError, TypeError):
    pass
check("a2 qua nam 31/12 -> 01/01", lr.pick_drop(["raw_tms_20261231", "raw_tms_20270101"], 1) == ["raw_tms_20261231"])
for v in ("0", "-2", "abc", "", "  "):
    os.environ["DW_KEEP"] = v
    check("a2 DW_KEEP=%r -> 3" % v, lr.env_int("DW_KEEP", 3) == 3)
os.environ.pop("DW_KEEP", None)

# (g) DW_PG_EXEC hong -> main thoat 1, khong nem exception
tmp = tempfile.mkdtemp(prefix="sun_test_lr_")
try:
    with open(os.path.join(tmp, df.MANIFEST_NAME), "w", encoding="utf-8") as f:
        json.dump({"files": {"TMS": dict(GOOD)}}, f)
    for label, exe in (("container khong ton tai", "docker exec -i " + NOWHERE),
                       ("chuong trinh khong ton tai", "sun_test_khong_co_lenh_nay_" + secrets.token_hex(3)),
                       ("thieu dau nhay", 'docker exec -i "' + NOWHERE)):
        os.environ["DW_PG_EXEC"] = exe
        for argv in (["--dest", tmp, "--source", "TMS"], ["--dest", tmp, "--check"]):
            try:
                rc = lr.main(argv)
                check("g %s %s -> thoat 1 (rc=%r)" % (label, argv[-1], rc), rc == 1)
            except BaseException as e:  # noqa: BLE001
                check("g %s %s -> khong duoc nem %s: %s" % (label, argv[-1], type(e).__name__, e), False)
    check("g khong tao DB nao trong load_manifest",
          lr.read_load_manifest(tmp)["dbs"] == {} or all(
              v.get("status") != "ok" for v in lr.read_load_manifest(tmp)["dbs"].values()))
finally:
    os.environ["DW_PG_EXEC"] = "docker exec -i " + NOWHERE
    shutil.rmtree(tmp, ignore_errors=True)

# (h) B05s: han phia client cua lr._run/lr.psql. "psql" gia = python ngu (giong pg_sleep treo), khong can docker.
_q = __import__("shlex").quote
try:
    os.environ["DW_PG_EXEC"] = "%s -c %s" % (_q(sys.executable), _q("import time; time.sleep(30)"))
    t0 = time.time()
    try:
        lr.psql("SELECT pg_sleep(30)", "raw_x", timeout=1)
        check("h psql treo qua han phai LoadError", False)
    except lr.LoadError as e:
        dt = time.time() - t0
        check("h qua han -> LoadError nhanh (%.1f s): %s" % (dt, e), dt < 10 and "han phia client" in str(e)
              and str(e).startswith("psql "))
    os.environ["DW_PG_EXEC"] = "%s -c %s" % (_q(sys.executable), _q("import time; time.sleep(1.5); print('ok')"))
    t0 = time.time()
    got = lr.psql("SELECT 1", "raw_x")
    check("h mac dinh khong han -> cho xong %s (%.1f s)" % (got, time.time() - t0), got == ["ok"])
    check("h han du lon -> tra ket qua", lr.psql("SELECT 1", "raw_x", timeout=60) == ["ok"])
    check("h _run mac dinh khong han (pg_restore/nap dai)",
          __import__("inspect").signature(lr._run).parameters["timeout"].default is None
          and __import__("inspect").signature(lr.psql).parameters["timeout"].default is None)
finally:
    os.environ["DW_PG_EXEC"] = "docker exec -i " + NOWHERE

# (r4) khoa chay song song
tmp = tempfile.mkdtemp(prefix="sun_test_lr_")
try:
    lock = os.path.join(tmp, lr.LOCK_NAME)
    tok = lr.acquire_lock(tmp)
    check("r4 lay khoa lan 1 -> token", isinstance(tok, str) and tok)
    with open(lock, "r", encoding="utf-8") as f:
        body = f.read()
    check("r4 khoa ghi pid + token", ("pid=%d" % os.getpid()) in body and ("token=%s " % tok) in body)
    check("r4 khoa dang giu -> lan 2 bi tu choi", lr.acquire_lock(tmp) is None)
    lr.release_lock(tmp, "token-cua-nguoi-khac")
    check("r4 release sai token -> khong go", os.path.exists(lock))
    with open(os.path.join(tmp, df.MANIFEST_NAME), "w", encoding="utf-8") as f:
        json.dump({"files": {"TMS": dict(GOOD)}}, f)
    res = lr.run(tmp, sources=("TMS",))
    check("r4 run khi co khoa -> locked, khong nap %s" % res, res.get("locked") and not res["ok"] and not res["sources"])
    check("r4 ben thua khong go khoa cua ben kia", os.path.exists(lock))
    check("r4 main khi co khoa -> thoat 1", lr.main(["--dest", tmp, "--source", "TMS"]) == 1)
    lr.release_lock(tmp, tok)
    check("r4 go khoa dung token", not os.path.exists(lock))
    # khoa mo coi > 6 gio -> chiem lai
    with open(lock, "w", encoding="utf-8") as f:
        f.write("pid=1 at=2020-01-01T00:00:00\n")
    old = time.time() - lr.LOCK_STALE_SECS - 60
    os.utime(lock, (old, old))
    tok = lr.acquire_lock(tmp)
    check("r4 khoa mo coi -> chiem lai", bool(tok))
    check("r4 khoa moi la cua minh", lr.lock_is_mine(tmp, tok))
    check("r4 khong de lai file .stale", [n for n in os.listdir(tmp) if ".stale." in n] == [])
    # touch_lock lam moi mtime khoa dang giu (lan nap > 6 gio khong bi coi la mo coi)
    os.utime(lock, (old, old))
    lr._HELD.update(dest=tmp, token=tok)
    lr.touch_lock()
    lr._HELD.update(dest=None, token=None)
    check("r4 touch_lock lam moi mtime", time.time() - os.path.getmtime(lock) < 60)
    check("r4 khoa da lam moi -> ben khac khong chiem", lr.acquire_lock(tmp) is None and lr.lock_is_mine(tmp, tok))
    lr.release_lock(tmp, tok)
    # run tu go khoa ca khi kho loi (container khong ton tai)
    res = lr.run(tmp, sources=("TMS",))
    check("r4 run loi van go khoa", not res["ok"] and not os.path.exists(lock))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# (r5) _old: chi DROP khi ban chinh con; mo coi thi tra ve
check("r5 _old co ban chinh -> DROP", lr.pick_drop(["raw_tms_20260918", "raw_tms_20260918_old"], 3)
      == ["raw_tms_20260918_old"])
check("r5 _old mo coi -> khong DROP", lr.pick_drop(["raw_tms_20260918_old"], 3) == [])
check("r5 _old mo coi -> khoi phuc", lr.pick_restore(["raw_tms_20260918_old", "tms_review"]) == ["raw_tms_20260918_old"])
check("r5 _old co ban chinh -> khong khoi phuc", lr.pick_restore(["raw_tms_20260918", "raw_tms_20260918_old"]) == [])
check("r5 _old ngay gia -> bo qua", lr.pick_restore(["raw_tms_20261399_old"]) == []
      and lr.pick_drop(["raw_tms_20261399_old", "raw_tms_20261399"], 1) == [])
check("r5 _old khong tinh vao ban giu", lr.newest_db(["raw_tms_20260918_old", "raw_tms_20260917"], "TMS")
      == "raw_tms_20260917")
for a, b in (("tms_review", "raw_tms_20260918"), ("raw_tms_20260918", "tms_review"),
             ("raw_tms_20260918\n", "raw_tms_20260918_old")):
    try:
        lr.rename_db(a, b)
        check("r5 rename_db phai tu choi %r -> %r" % (a, b), False)
    except lr.LoadError as e:
        check("r5 rename_db tu choi bang hang rao %r" % (a,), "tu choi" in str(e))

# (u) tap bang khong loc nha may: chi dung ten da xac nhan, nam trong bang loi
check("u NO_FACTORY_FILTER chi ten da xac nhan",
      set(lr.NO_FACTORY_FILTER) == {"t_user_action_log", "t_common_code"})
check("u NO_FACTORY_FILTER thuoc CORE_TABLES", set(lr.NO_FACTORY_FILTER) <= set(lr.CORE_TABLES))

# (r6) muc nguon phai tro file cua chinh nguon do
for src, nm in (("TMS", "DJVN_backup_2026-09-18_2230.sql"), ("DJVN", "TMS_backup_2026-09-18_2210.sql"),
                ("TMS", "tms_backup_2026-09-18_2210.sql"), ("TMS", "TMSX_backup_2026-09-18_2210.sql")):
    e, why = lr.source_entry({"files": {src: dict(GOOD, name=nm)}}, src)
    check("r6 %s tro %s -> tu choi" % (src, nm), e is None and why)
e, why = lr.source_entry({"files": {"DJVN": dict(GOOD, name="DJVN_backup_2026-09-18_2230.sql")}}, "DJVN")
check("r6 DJVN dung ten -> nhan", e is not None and why is None)

# (an) B03q: ANALYZE phai chay tren _loading SAU moi DELETE loc nha may va TRUOC RENAME.
# Gia lr.psql/lr._run bang ham ghi loi goi: khong can Docker, bat duoc ca dat ANALYZE sai cho.
_calls = []
_AN_TABLES = ("t_md_factory", "t_md_line", "t_user_action_log")


class _P:
    returncode = 0
    stderr = ""

    def __init__(self, out=""):
        self.stdout = out


def _fake_psql(sql, db="postgres"):
    _calls.append((sql, db))
    if sql.startswith("SELECT datname"):
        return ["raw_tms_20260918"]  # co ban cu -> di ca duong _old
    if "information_schema" in sql:
        return [t for t in _AN_TABLES if not (t in lr.NO_FACTORY_FILTER and "columns" in sql)]
    if sql.startswith("WITH d AS (DELETE"):
        return ["1"]
    if sql.startswith("SELECT count(*)"):
        return ["2"]
    return []


def _fake_run(args, check=True):
    _calls.append((" ".join(args[:2]), None))
    if args[:2] == ["pg_restore", "-l"]:
        return _P("".join("%d; 1259 1 TABLE public %s postgres\n" % (i, t) for i, t in enumerate(_AN_TABLES)))
    return _P()


_orig = (lr.psql, lr._run)
lr.psql, lr._run = _fake_psql, _fake_run
an_rec = {}
try:
    lr.load_source("TMS", {"name": "TMS_backup_2026-09-18_2210.sql"}, an_rec, tables=_AN_TABLES)
except Exception as e:  # noqa: BLE001
    check("an load_source gia khong duoc nem %s: %s" % (type(e).__name__, e), False)
finally:
    lr.psql, lr._run = _orig
sqls = [s for s, _ in _calls]
i_an = [i for i, (s, db) in enumerate(_calls) if s == "ANALYZE"]
i_del = [i for i, s in enumerate(sqls) if s.startswith("WITH d AS (DELETE")]
i_cnt = [i for i, s in enumerate(sqls) if s.startswith("SELECT count(*)")]
i_ren = [i for i, s in enumerate(sqls) if s.startswith("ALTER DATABASE")]
check("an ANALYZE dung 1 lan %s" % i_an, len(i_an) == 1)
if len(i_an) == 1 and i_del and i_ren:
    check("an ANALYZE tren raw_tms_20260918_loading %r" % (_calls[i_an[0]],),
          _calls[i_an[0]][1] == "raw_tms_20260918_loading")
    check("an ANALYZE sau moi DELETE va dem dong", i_an[0] > max(i_del + i_cnt))
    check("an ANALYZE truoc moi RENAME", i_an[0] < min(i_ren))
check("an 2 DELETE (bang khong loc bi bo qua) %s" % i_del, len(i_del) == 2)
check("an 2 RENAME (_old + ban chinh) %s" % i_ren, len(i_ren) == 2)
check("an analyze_secs la so >= 0 %r" % an_rec.get("analyze_secs"),
      isinstance(an_rec.get("analyze_secs"), (int, float)) and an_rec["analyze_secs"] >= 0)


# (an2) sun-tester B03q: ca co tinh lam hong quanh ANALYZE (gia psql/_run nhu (an)).
def _an_case(source, fname, dbs, deleted="1", analyze_fails=False, tables=_AN_TABLES):
    """Chay load_source voi psql gia. Tra (calls, rec, loi_nem_ra)."""
    calls = []

    def fpsql(sql, db="postgres"):
        calls.append((sql, db))
        if sql.startswith("SELECT datname"):
            return list(dbs)
        if "information_schema" in sql:
            return [t for t in tables if not (t in lr.NO_FACTORY_FILTER and "columns" in sql)]
        if sql.startswith("WITH d AS (DELETE"):
            return [deleted]
        if sql.startswith("SELECT count(*)"):
            return ["2"]
        if sql == "ANALYZE" and analyze_fails:
            raise lr.LoadError("psql thoat 2: ERROR: could not resize shared memory segment")
        return []

    def frun(args, check=True):
        calls.append((" ".join(args[:2]), None))
        if args[:2] == ["pg_restore", "-l"]:
            return _P("".join("%d; 1259 1 TABLE public %s postgres\n" % (i, t) for i, t in enumerate(tables)))
        return _P()

    saved = (lr.psql, lr._run)
    lr.psql, lr._run = fpsql, frun
    rec, err = {}, None
    try:
        lr.load_source(source, {"name": fname}, rec, tables=tables)
    except Exception as e:  # noqa: BLE001
        err = e
    finally:
        lr.psql, lr._run = saved
    return calls, rec, err


def _idx(calls, pred):
    return [i for i, (s, db) in enumerate(calls) if pred(s, db)]


# an2a: ANALYZE loi -> load_source nem LoadError (run() bat duoc), KHONG RENAME/DROP nao sau do:
# ban chinh cu con nguyen, _loading chua thong ke khong bao gio thanh ban chinh.
c, r, err = _an_case("TMS", "TMS_backup_2026-09-18_2210.sql", ["raw_tms_20260918"], analyze_fails=True)
i_an = _idx(c, lambda s, db: s == "ANALYZE")
check("an2a ANALYZE loi -> nem LoadError (%r)" % (err,), isinstance(err, lr.LoadError))
check("an2a ANALYZE loi -> khong ALTER/DROP DATABASE nao sau ANALYZE",
      len(i_an) == 1 and not [s for s, _ in c[i_an[0] + 1:] if s.startswith(("ALTER DATABASE", "DROP DATABASE"))])
check("an2a ANALYZE loi -> khong ghi analyze_secs %r" % r.get("analyze_secs"), "analyze_secs" not in r)
check("an2a ANALYZE loi -> rec van co tables (loc da xong)", isinstance(r.get("tables"), dict))

# an2b: nhanh KHONG co ban cu (lan nap dau): 1 RENAME duy nhat _loading -> ban chinh, ANALYZE truoc no
c, r, err = _an_case("DJVN", "DJVN_backup_2026-09-18_2230.sql", [])
i_an = _idx(c, lambda s, db: s == "ANALYZE")
i_ren = _idx(c, lambda s, db: s.startswith("ALTER DATABASE"))
check("an2b khong ban cu: khong nem (%r)" % (err,), err is None)
check("an2b khong ban cu: 1 RENAME %s" % i_ren, len(i_ren) == 1
      and '"raw_djvn_20260918_loading" RENAME TO "raw_djvn_20260918"' in c[i_ren[0]][0] if i_ren else False)
check("an2b khong ban cu: ANALYZE 1 lan tren raw_djvn_20260918_loading truoc RENAME",
      len(i_an) == 1 and c[i_an[0]][1] == "raw_djvn_20260918_loading" and i_ren and i_an[0] < i_ren[0])
check("an2b khong DROP ban chinh/ _old nao", not _idx(c, lambda s, db: s.startswith("DROP DATABASE")))

# an2c: DJVN khong co dong nha may la (DELETE xoa 0 dong) -> ANALYZE van chay (khong phu thuoc so xoa)
c, r, err = _an_case("DJVN", "DJVN_backup_2026-09-18_2230.sql", ["raw_djvn_20260918"], deleted="0")
i_an = _idx(c, lambda s, db: s == "ANALYZE")
check("an2c xoa 0 dong: khong nem (%r), ANALYZE dung 1 lan %s" % (err, i_an), err is None and len(i_an) == 1)
check("an2c xoa 0 dong: deleted=0 moi bang", all(v["deleted"] == 0 for v in r.get("tables", {}).values()))

# an2d: ANALYZE KHONG bao gio chay tren DB dich/_old/postgres — chi `_loading`; va con _old
# mo coi tu lan truoc (dbs co ca ban chinh lan _old) thi van ANALYZE truoc moi DROP/RENAME.
c, r, err = _an_case("TMS", "TMS_backup_2026-09-18_2210.sql", ["raw_tms_20260918", "raw_tms_20260918_old"])
i_an = _idx(c, lambda s, db: s == "ANALYZE")
i_ddl = _idx(c, lambda s, db: s.startswith(("ALTER DATABASE", "DROP DATABASE")))
check("an2d co _old mo coi: khong nem (%r)" % (err,), err is None)
check("an2d moi ANALYZE deu tren _loading %s" % [c[i] for i in i_an],
      i_an and all(c[i][1] == "raw_tms_20260918_loading" for i in i_an))
check("an2d ANALYZE truoc DROP _old / moi RENAME", i_an and i_ddl and i_an[0] < min(i_ddl))

# an2e: chi co bang khong loc (t_user_action_log) -> 0 DELETE nhung van ANALYZE truoc RENAME
c, r, err = _an_case("TMS", "TMS_backup_2026-09-18_2210.sql", [], tables=("t_user_action_log",))
i_an = _idx(c, lambda s, db: s == "ANALYZE")
i_ren = _idx(c, lambda s, db: s.startswith("ALTER DATABASE"))
check("an2e chi bang khong loc: khong nem (%r), 0 DELETE, ANALYZE 1 lan truoc RENAME" % (err,),
      err is None and not _idx(c, lambda s, db: s.startswith("WITH d AS")) and len(i_an) == 1
      and i_ren and i_an[0] < i_ren[0])

# (sig) B03l: chu ky danh sach bang
S0 = lr.tables_sig(("t_md_line", "t_md_factory"))
check("sig 16 hex %r" % S0, len(S0) == 16 and all(ch in "0123456789abcdef" for ch in S0))
check("sig dao thu tu/trung/list/tuple/set -> cung",
      {lr.tables_sig(x) for x in (["t_md_factory", "t_md_line"], ("t_md_line", "t_md_line", "t_md_factory"),
                                  {"t_md_factory", "t_md_line"}, frozenset({"t_md_line", "t_md_factory"}))} == {S0})
check("sig them 1 bang -> khac", lr.tables_sig(("t_md_line", "t_md_factory", "t_md_plant")) != S0)
check("sig bot 1 bang -> khac", lr.tables_sig(("t_md_line",)) != S0)
# On dinh giua cac phien ban Python / lan chay: tinh tay tu dinh nghia
import hashlib  # noqa: E402
check("sig on dinh = sha256('t_md_factory\\nt_md_line')[:16]",
      S0 == hashlib.sha256("t_md_factory\nt_md_line".encode("utf-8")).hexdigest()[:16])
check("sig CORE_TABLES on dinh", lr.tables_sig(lr.CORE_TABLES) == lr.tables_sig(sorted(lr.CORE_TABLES, reverse=True)))


# (sig2) quyet dinh bo qua / nap lai cua _run_locked, gia psql/_run va load_source (khong Docker)
def _sig_case(old_rec, force=False, tables=_AN_TABLES):
    """Tra (trang_thai, so lan goi load_source, ban ghi manifest sau, result)."""
    t = tempfile.mkdtemp(prefix="sun_test_lr_")
    loads = []

    def fpsql(sql, db="postgres"):
        if sql.startswith("SELECT datname"):
            return ["raw_tms_20260918"]
        return []

    def fload(source, entry, rec, tables=lr.CORE_TABLES):
        loads.append(tuple(tables))
        rec["toc_tables"] = list(tables)

    saved = (lr.psql, lr._run, lr.load_source)
    lr.psql, lr._run, lr.load_source = fpsql, _fake_run, fload
    try:
        with open(os.path.join(t, df.MANIFEST_NAME), "w", encoding="utf-8") as fh:
            json.dump({"files": {"TMS": dict(GOOD)}}, fh)
        if old_rec is not None:
            lr.write_load_manifest(t, {"dbs": {"raw_tms_20260918": old_rec}})
        res = lr.run(t, sources=("TMS",), tables=tables, keep=3, force=force)
        rec = lr.read_load_manifest(t)["dbs"].get("raw_tms_20260918") or {}
        return res["sources"].get("TMS"), len(loads), rec, res
    finally:
        lr.psql, lr._run, lr.load_source = saved
        shutil.rmtree(t, ignore_errors=True)


_OLD = {"status": "ok", "id": GOOD["id"], "started_at": "2026-01-01T00:00:00", "tables_sig": lr.tables_sig(_AN_TABLES)}
st, n, rec, res = _sig_case(_OLD)
check("sig2 khop -> da_co, khong nap (%s, %d)" % (st, n), st == "da_co" and n == 0 and not res["reloaded"])
check("sig2 khop -> giu ban ghi cu", rec.get("started_at") == "2026-01-01T00:00:00")
st, n, rec, res = _sig_case(dict(_OLD, tables_sig="0000000000000000"))
check("sig2 lech -> nap_xong 1 lan (%s, %d)" % (st, n), st == "nap_xong" and n == 1)
check("sig2 lech -> ghi chu ky moi + tables_n %s" % {k: rec.get(k) for k in ("tables_sig", "tables_n")},
      rec.get("tables_sig") == lr.tables_sig(_AN_TABLES) and rec.get("tables_n") == len(_AN_TABLES))
check("sig2 lech -> reloaded %s" % res["reloaded"], res["reloaded"] == ["raw_tms_20260918"])
old_nosig = dict(_OLD)
old_nosig.pop("tables_sig")
st, n, rec, res = _sig_case(old_nosig)
check("sig2 thieu chu ky -> nap lai (%s, %d)" % (st, n), st == "nap_xong" and n == 1
      and rec.get("tables_sig") == lr.tables_sig(_AN_TABLES))
st, n, rec, res = _sig_case(_OLD, force=True)
check("sig2 force -> nap lai du khop (%s, %d)" % (st, n), st == "nap_xong" and n == 1
      and rec.get("started_at") != "2026-01-01T00:00:00" and res["reloaded"] == ["raw_tms_20260918"])
st, n, rec, res = _sig_case(_OLD, tables=_AN_TABLES + ("t_md_plant",))
check("sig2 them bang vao tables -> nap lai (%s, %d)" % (st, n), st == "nap_xong" and n == 1
      and rec.get("tables_n") == len(_AN_TABLES) + 1)
st, n, rec, res = _sig_case(None)
check("sig2 lan dau (khong ban ghi) -> nap, khong tinh la nap lai", st == "nap_xong" and n == 1 and not res["reloaded"])
st, n, rec, res = _sig_case(dict(_OLD, id="id-khac"))
check("sig2 id khac -> nap, khong tinh la nap lai", st == "nap_xong" and n == 1 and not res["reloaded"])
# --force va --check loai tru nhau: argparse thoat 2 truoc khi dung toi kho
try:
    lr.main(["--force", "--check"])
    check("sig2 --force --check phai bi tu choi", False)
except SystemExit as e:
    check("sig2 --force --check -> argparse thoat 2 (%r)" % e.code, e.code == 2)


# (sig3) sun-tester B03l: ca co tinh lam hong (gia psql/_run/load_source, khong Docker)
GOOD_DJVN = {"name": "DJVN_backup_2026-09-18_2210.sql", "id": "2def", "size": 10, "complete": True}
_SIG_T = lr.tables_sig(_AN_TABLES)


def _sig3(t, old_dbs, force=False, tables=_AN_TABLES, sources=("TMS",), fail=False,
          dbs=("raw_tms_20260918", "raw_djvn_20260918")):
    """Chay run() tren thu muc tam `t` (giu qua nhieu lan goi). Tra (result, so lan load_source, manifest dbs)."""
    loads = []

    def fpsql(sql, db="postgres"):
        if sql.startswith("SELECT datname"):
            return list(dbs)
        return []

    def fload(source, entry, rec, tables=lr.CORE_TABLES):
        loads.append(source)
        rec["toc_tables"] = list(tables)
        if fail:
            raise lr.LoadError("pg_restore thoat 1: gia lap dump hong")

    saved = (lr.psql, lr._run, lr.load_source)
    lr.psql, lr._run, lr.load_source = fpsql, _fake_run, fload
    try:
        with open(os.path.join(t, df.MANIFEST_NAME), "w", encoding="utf-8") as fh:
            json.dump({"files": {"TMS": dict(GOOD), "DJVN": dict(GOOD_DJVN)}}, fh)
        if old_dbs is not None:
            lr.write_load_manifest(t, {"dbs": old_dbs})
        res = lr.run(t, sources=sources, tables=tables, keep=3, force=force)
        return res, len(loads), lr.read_load_manifest(t)["dbs"]
    finally:
        lr.psql, lr._run, lr.load_source = saved


def _tmp3():
    return tempfile.mkdtemp(prefix="sun_test_lr_")


# (1) nap lai CUNG file ma load_source hong: ban ghi cu (ca chu ky cu) giu nguyen, lan sau van thu lai
_OLD3 = {"status": "ok", "id": GOOD["id"], "started_at": "2026-01-01T00:00:00", "tables_sig": "0000000000000000",
         "tables_n": 1, "toc_tables": ["t_md_line"]}
t3 = _tmp3()
try:
    res, n, m = _sig3(t3, {"raw_tms_20260918": dict(_OLD3)}, fail=True)
    r = m.get("raw_tms_20260918") or {}
    check("sig3-1 lech + hong -> loi, 1 lan nap (%s, %d)" % (res["sources"], n),
          res["sources"] == {"TMS": "loi"} and n == 1 and not res["ok"])
    check("sig3-1 lech + hong -> giu chu ky CU %r (khong ghi chu ky moi)" % r.get("tables_sig"),
          r.get("tables_sig") == "0000000000000000" and r.get("tables_n") == 1 and r.get("status") == "ok"
          and r.get("started_at") == "2026-01-01T00:00:00" and r.get("last_error"))
    check("sig3-1 lech + hong -> khong tinh reloaded %s" % res["reloaded"], res["reloaded"] == [])
    res, n, m = _sig3(t3, None)  # lan sau, load_source da lanh, KHONG ghi lai manifest
    check("sig3-1 lan sau van thu lai (khong da_co) (%s, %d)" % (res["sources"], n),
          res["sources"] == {"TMS": "nap_xong"} and n == 1 and res["reloaded"] == ["raw_tms_20260918"])
    check("sig3-1 lan sau ghi chu ky moi, bo last_error",
          m["raw_tms_20260918"].get("tables_sig") == _SIG_T and not m["raw_tms_20260918"].get("last_error"))
finally:
    shutil.rmtree(t3, ignore_errors=True)
t3 = _tmp3()
try:
    res, n, m = _sig3(t3, {"raw_tms_20260918": dict(_OLD3, tables_sig=_SIG_T)}, force=True, fail=True)
    r = m.get("raw_tms_20260918") or {}
    check("sig3-1 force + hong cung file -> loi, giu ban ghi cu (%s, %r)" % (res["sources"], r.get("started_at")),
          res["sources"] == {"TMS": "loi"} and n == 1 and r.get("status") == "ok"
          and r.get("started_at") == "2026-01-01T00:00:00" and r.get("tables_sig") == _SIG_T
          and res["reloaded"] == [])
    res, n, m = _sig3(t3, None, force=True, fail=True)
    check("sig3-1 force + hong lan 2 -> van thu lai (%s, %d)" % (res["sources"], n),
          res["sources"] == {"TMS": "loi"} and n == 1)
    res, n, m = _sig3(t3, None)
    check("sig3-1 sau force hong, khong force + chu ky khop -> da_co (DB cu con dung) %s" % res["sources"],
          res["sources"] == {"TMS": "da_co"} and n == 0)
finally:
    shutil.rmtree(t3, ignore_errors=True)
# Ban ghi cu loi (status error) + cung id + hong lan nua -> khong duoc thanh 'ok'
t3 = _tmp3()
try:
    res, n, m = _sig3(t3, {"raw_tms_20260918": dict(_OLD3, status="error", tables_sig=_SIG_T)}, fail=True)
    r = m.get("raw_tms_20260918") or {}
    check("sig3-1 ban ghi cu status=error + hong -> van error, co chu ky moi nhung khong ok %s"
          % {k: r.get(k) for k in ("status", "tables_sig")}, r.get("status") == "error")
    res, n, m = _sig3(t3, None)
    check("sig3-1 ban ghi error -> lan sau thu lai (%s, %d)" % (res["sources"], n),
          res["sources"] == {"TMS": "nap_xong"} and n == 1)
finally:
    shutil.rmtree(t3, ignore_errors=True)

# (2) manifest hong: tables_sig khong phai chuoi -> khong crash, coi la lech, nap lai
for bad in (None, 0, 123, 1.5, [], [_SIG_T], {"sig": _SIG_T}, True, "", _SIG_T.upper(), " " + _SIG_T):
    t3 = _tmp3()
    try:
        try:
            res, n, m = _sig3(t3, {"raw_tms_20260918": dict(_OLD3, tables_sig=bad)})
            check("sig3-2 tables_sig=%r -> nap lai (%s, %d)" % (bad, res["sources"], n),
                  res["sources"] == {"TMS": "nap_xong"} and n == 1 and res["reloaded"] == ["raw_tms_20260918"]
                  and m["raw_tms_20260918"].get("tables_sig") == _SIG_T)
        except Exception as e:  # noqa: BLE001
            check("sig3-2 tables_sig=%r khong duoc nem %s: %s" % (bad, type(e).__name__, e), False)
    finally:
        shutil.rmtree(t3, ignore_errors=True)
# tables_n lech nhung chu ky khop -> van da_co (chu ky la nguon su that)
t3 = _tmp3()
try:
    res, n, m = _sig3(t3, {"raw_tms_20260918": dict(_OLD3, tables_sig=_SIG_T, tables_n="xx")})
    check("sig3-2 tables_n rac, chu ky khop -> da_co %s" % res["sources"], res["sources"] == {"TMS": "da_co"})
finally:
    shutil.rmtree(t3, ignore_errors=True)

# (3) tables rong / trung hoa-thuong
S_EMPTY = lr.tables_sig(())
check("sig3-3 tables rong -> 16 hex, khac chu ky 1 bang", len(S_EMPTY) == 16 and S_EMPTY != lr.tables_sig(("t_md_line",)))
check("sig3-3 list rong == tuple rong == set rong", lr.tables_sig([]) == lr.tables_sig(set()) == S_EMPTY)
check("sig3-3 hoa-thuong la 2 bang khac (pg_restore -t phan biet)",
      lr.tables_sig(("T_MD_LINE", "t_md_line")) != lr.tables_sig(("t_md_line",)))
check("sig3-3 tables la generator -> dung 1 lan van dung",
      lr.tables_sig(x for x in _AN_TABLES) == _SIG_T)
t3 = _tmp3()
try:
    res, n, m = _sig3(t3, None, tables=())
    r = m.get("raw_tms_20260918") or {}
    check("sig3-3 run tables rong -> khong nem, tables_n 0 %s" % {k: r.get(k) for k in ("tables_sig", "tables_n")},
          r.get("tables_n") == 0 and r.get("tables_sig") == S_EMPTY)
    res, n, m = _sig3(t3, None, tables=_AN_TABLES)
    check("sig3-3 tu rong -> du bang: nap lai %s" % res["sources"], res["sources"] == {"TMS": "nap_xong"} and n == 1)
    dup = ("t_md_line", "t_md_factory", "t_md_line", "t_user_action_log", "t_md_factory")
    res, n, m = _sig3(t3, None, tables=dup)
    check("sig3-3 cung tap bang nhung trung ten -> da_co %s" % res["sources"], res["sources"] == {"TMS": "da_co"})
    check("sig3-3 tables_n dem ten da khu trung %r" % m["raw_tms_20260918"].get("tables_n"),
          m["raw_tms_20260918"].get("tables_n") == len(_AN_TABLES))
finally:
    shutil.rmtree(t3, ignore_errors=True)

# (4) --force chi mot nguon: nguon kia khong bi nap, lan sau van da_co
t3 = _tmp3()
try:
    both = {"raw_tms_20260918": dict(_OLD3, tables_sig=_SIG_T),
            "raw_djvn_20260918": dict(_OLD3, id=GOOD_DJVN["id"], tables_sig=_SIG_T, source="DJVN")}
    res, n, m = _sig3(t3, both, force=True, sources=("TMS",))
    check("sig3-4 force --source TMS -> chi TMS nap (%s, %d)" % (res["sources"], n),
          res["sources"] == {"TMS": "nap_xong"} and n == 1 and res["reloaded"] == ["raw_tms_20260918"])
    check("sig3-4 ban ghi DJVN khong doi", m.get("raw_djvn_20260918") == both["raw_djvn_20260918"])
    res, n, m = _sig3(t3, None, sources=("TMS", "DJVN"))
    check("sig3-4 lan sau khong force -> ca hai da_co (%s, %d)" % (res["sources"], n),
          res["sources"] == {"TMS": "da_co", "DJVN": "da_co"} and n == 0)
    res = None
    try:
        saved_run = lr.run
        seen = {}
        lr.run = lambda dest, sources=("TMS", "DJVN"), **kw: (seen.update(sources=sources, **kw)
                                                             or {"ok": True, "sources": {}, "dropped": []})
        rc = lr.main(["--dest", t3, "--force", "--source", "DJVN"])
    finally:
        lr.run = saved_run
    check("sig3-4 main --force --source DJVN -> run(sources=['DJVN'], force=True) %s rc=%r" % (seen, rc),
          list(seen.get("sources") or []) == ["DJVN"] and seen.get("force") is True and rc == 0)
finally:
    shutil.rmtree(t3, ignore_errors=True)


# (B05) manifest tro file cu hon DW_KEEP ban dang giu -> bo qua (khong nap roi DROP ngay), khong tinh loi
t3 = _tmp3()
try:
    newer = ("raw_tms_20260919", "raw_tms_20260920", "raw_tms_20260921", "raw_djvn_20260918", "tms_review")
    res, n, m = _sig3(t3, None, dbs=newer)
    check("b05 file 18/09, dang giu 3 ban moi hon (keep=3) -> cu_bo_qua, 0 lan nap (%s, %d)" % (res["sources"], n),
          res["sources"] == {"TMS": "cu_bo_qua"} and n == 0 and res["ok"] and "raw_tms_20260918" not in m)
    check("b05 manifest ghi last_run (nguon, reloaded) %s" % lr.read_load_manifest(t3).get("last_run"),
          (lr.read_load_manifest(t3).get("last_run") or {}).get("sources") == {"TMS": "cu_bo_qua"}
          and lr.read_load_manifest(t3)["last_run"].get("reloaded") == [])
    # Chi 2 ban moi hon (keep=3) -> van nap: 18/09 la ban thu ba duoc giu
    res, n, m = _sig3(t3, None, dbs=newer[1:])
    check("b05 chi 2 ban moi hon -> van nap (%s, %d)" % (res["sources"], n), res["sources"] == {"TMS": "nap_xong"} and n == 1)
    # Ban _loading / _old moi hon khong tinh la ban dang giu
    t4 = _tmp3()
    try:
        res, n, m = _sig3(t4, None, dbs=("raw_tms_20260919_loading", "raw_tms_20260920_old", "raw_tms_20260921",
                                         "raw_tms_20260922"))
    finally:
        shutil.rmtree(t4, ignore_errors=True)
    check("b05 _loading/_old khong tinh -> van nap (%s)" % res["sources"], res["sources"] == {"TMS": "nap_xong"})
    # DB da co san (cu hon keep nhung chua bi xoay vong) -> khong ap luat nay, di theo luong cu
    res, n, m = _sig3(t3, None, dbs=newer + ("raw_tms_20260918",))
    check("b05 DB 18/09 da co -> khong cu_bo_qua (%s)" % res["sources"], res["sources"].get("TMS") != "cu_bo_qua")
finally:
    shutil.rmtree(t3, ignore_errors=True)


# (5) check() khi manifest tro DB da bi rotate / DB moi nhat khong co ban ghi
def _check3(t, lm_dbs, dbs, tables=_AN_TABLES):
    def fpsql(sql, db="postgres"):
        if sql.startswith("SELECT datname"):
            return list(dbs)
        if "information_schema" in sql:
            return list(_AN_TABLES)
        if sql.startswith("SELECT count(*)"):
            return ["0"]
        return []

    saved = lr.psql
    lr.psql = fpsql
    try:
        lr.write_load_manifest(t, {"dbs": lm_dbs})
        return lr.check(t, ("TMS",), tables)
    except Exception as e:  # noqa: BLE001
        return "NEM %s: %s" % (type(e).__name__, e)
    finally:
        lr.psql = saved


t3 = _tmp3()
try:
    good_rec = dict(_OLD3, tables_sig=_SIG_T, toc_tables=list(_AN_TABLES))
    r = _check3(t3, {"raw_tms_20260918": good_rec}, ["raw_tms_20260918"])
    check("sig3-5 doi chung: ban ghi dung -> DAT (%r)" % r, r is True)
    r = _check3(t3, {"raw_tms_20260918": good_rec}, ["raw_tms_20260915"])
    check("sig3-5 manifest tro DB da rotate, DB con lai khong ban ghi -> SAI khong nem (%r)" % r, r is False)
    r = _check3(t3, {"raw_tms_20260918": good_rec}, [])
    check("sig3-5 khong con DB raw nao -> SAI (%r)" % r, r is False)
    r = _check3(t3, {"raw_tms_20260918": good_rec,
                     "raw_tms_20260915": dict(good_rec, tables_sig="0000000000000000")}, ["raw_tms_20260915"])
    check("sig3-5 DB con lai co ban ghi chu ky cu -> SAI (%r)" % r, r is False)
    r = _check3(t3, {"raw_tms_20260918": dict(good_rec, tables_sig=123)}, ["raw_tms_20260918"])
    check("sig3-5 check tables_sig la so -> SAI khong nem (%r)" % r, r is False)
    r = _check3(t3, {"raw_tms_20260918": dict(good_rec, tables_sig=None)}, ["raw_tms_20260918"])
    check("sig3-5 check tables_sig null -> SAI (%r)" % r, r is False)
finally:
    shutil.rmtree(t3, ignore_errors=True)


# --------------------------------------------------------------------------- (b) Docker
def sh(args, **kw):
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          stdin=subprocess.DEVNULL, **kw)


def docker_ok():
    try:
        if sh(["docker", "version", "--format", "{{.Server.Version}}"], timeout=20).returncode != 0:
            return False
        return sh(["docker", "image", "inspect", IMAGE], timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def start_container(cname):
    r = sh(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw",
            "-e", "POSTGRES_PASSWORD=" + secrets.token_hex(12), "-e", "POSTGRES_DB=sun_dw", IMAGE])
    if r.returncode != 0:
        check("docker run: " + r.stderr.strip(), False)
        return False
    # Server tam cua initdb chi nghe unix socket -> doi tcp san sang moi la server that; B03f2c: them N lan SELECT 1
    # lien tiep (may tai nang, mot lan OK van co the roi dung luc server tat de khoi dong lai)
    from _fact_base import wait_container
    if not wait_container(cname):
        check("postgres trong %s khong san sang" % cname, False)
        return False
    os.environ.update({"DW_PG_EXEC": "docker exec -i " + cname, "DW_PG_USER": "sun_dw",
                       "DW_BACKUP_DIR_IN_PG": "/backups", "DW_RESTORE_JOBS": "2"})
    sh(["docker", "exec", cname, "mkdir", "-p", "/backups"])
    return True


def main_tables(tables, argv):
    """main() voi CORE_TABLES tam la `tables`: --check so chu ky voi CORE_TABLES, test nap danh sach con."""
    saved = lr.CORE_TABLES
    lr.CORE_TABLES = tuple(tables)
    try:
        return lr.main(argv)
    finally:
        lr.CORE_TABLES = saved


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_lr_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_container(cname):
            return

        # Nguon: 3 bang loi tron nha may + 1 bang ngoai danh sach + 1 bang loi khong co trong dump
        lr.psql("CREATE DATABASE src")
        lr.psql("CREATE DATABASE tms_review")
        mix = "('FAC01'),('FAC01'),('FAC01'),('DJVN1'),('DJVN1'),('TEST'),(NULL)"
        for t in ("t_md_factory", "t_md_line", "t_production_scan", "t_md_line_history"):
            lr.psql("CREATE TABLE %s (id serial, i_factory_code varchar(20)); "
                    "INSERT INTO %s (i_factory_code) VALUES %s" % (t, t, mix), "src")
        for f in ("TMS_backup_2026-09-18_2210.sql", "DJVN_backup_2026-09-18_2230.sql"):
            r = sh(["docker", "exec", cname, "pg_dump", "-U", "sun_dw", "-Fc", "-d", "src", "-f", "/backups/" + f])
            check("pg_dump " + f, r.returncode == 0)
        # Ban ngay 20 co them bang loi thieu cot nha may -> ca nguon phai hong
        lr.psql("CREATE TABLE t_md_team (id int)", "src")
        sh(["docker", "exec", cname, "pg_dump", "-U", "sun_dw", "-Fc", "-d", "src", "-f",
            "/backups/TMS_backup_2026-09-20_2210.sql"])

        tables = ("t_md_factory", "t_md_line", "t_production_scan", "t_md_plant", "t_md_team")

        def manifest(files):
            with open(os.path.join(tmp, df.MANIFEST_NAME), "w", encoding="utf-8") as fh:
                json.dump({"files": files}, fh)

        manifest({"TMS": {"name": "TMS_backup_2026-09-18_2210.sql", "id": "id18", "complete": True},
                  "DJVN": {"name": "DJVN_backup_2026-09-18_2230.sql", "id": "dj18", "complete": True}})
        res = lr.run(tmp, tables=tables, keep=3)
        check("lan 1 ok %s" % res, res["ok"] and res["sources"] == {"TMS": "nap_xong", "DJVN": "nap_xong"})
        for db, live in (("raw_tms_20260918", "FAC01"), ("raw_djvn_20260918", "DJVN1")):
            have = lr.public_tables(db)
            check("%s du bang loi co trong dump" % db, have == {"t_md_factory", "t_md_line", "t_production_scan"})
            check("%s khong co bang ngoai danh sach" % db, "t_md_line_history" not in have)
            for t in have:
                rows = lr.psql("SELECT coalesce(i_factory_code,'<null>') FROM %s" % t, db)
                check("%s.%s chi con %s: %s" % (db, t, live, rows),
                      rows and set(rows) == {live} and len(rows) == (3 if live == "FAC01" else 2))
        lm = lr.read_load_manifest(tmp)
        rec = lm["dbs"].get("raw_tms_20260918") or {}
        check("manifest missing", rec.get("missing") == ["t_md_plant", "t_md_team"])
        check("manifest so dong", rec.get("tables", {}).get("t_md_line") == {"deleted": 4, "kept": 3})
        # B03q: ANALYZE tay da chay (bang 7 dong duoi nguong autoanalyze 50 dong -> khong nham),
        # va chay SAU DELETE: thong ke chi con nha may song, khong NULL. Truoc DELETE, MCV se co
        # ca FAC01 lan DJVN1 (moi gia tri lap >= 2 lan) va null_frac > 0.
        for db, live in (("raw_tms_20260918", "FAC01"), ("raw_djvn_20260918", "DJVN1")):
            never = lr.psql("SELECT relname FROM pg_stat_user_tables WHERE last_analyze IS NULL", db)
            check("B03q %s moi bang da ANALYZE (chua: %s)" % (db, never), never == [])
            st = lr.psql("SELECT coalesce(most_common_vals::text,'-') || ' ' || null_frac FROM pg_stats "
                         "WHERE schemaname='public' AND tablename='t_production_scan' "
                         "AND attname='i_factory_code'", db)
            check("B03q %s pg_stats chi con %s, null_frac 0: %s" % (db, live, st),
                  st == ["{%s} 0" % live])
        check("B03q manifest analyze_secs >= 0 %r" % rec.get("analyze_secs"),
              isinstance(rec.get("analyze_secs"), (int, float)) and rec["analyze_secs"] >= 0)
        check("B03l manifest co chu ky + tables_n %s" % {k: rec.get(k) for k in ("tables_sig", "tables_n")},
              rec.get("tables_sig") == lr.tables_sig(tables) and rec.get("tables_n") == len(tables))
        check("check DAT", lr.check(tmp, tables=tables) is True)
        check("main --check thoat 0", main_tables(tables, ["--dest", tmp, "--check"]) == 0)
        check("B03l check theo CORE_TABLES -> SAI (nap theo danh sach con)", lr.check(tmp) is False)

        res = lr.run(tmp, tables=tables, keep=3)
        check("chay lai -> bo qua", res["sources"] == {"TMS": "da_co", "DJVN": "da_co"})
        check("chay lai giu started_at", lr.read_load_manifest(tmp)["dbs"]["raw_tms_20260918"].get("started_at")
              == rec.get("started_at"))

        # B03l: doi danh sach bang -> tu nap lai; --force; manifest cu khong chu ky
        def raw_dbs():
            return sorted(d for d in lr.list_dbs() if lr.parse_raw(d))

        def tms_rec():
            return lr.read_load_manifest(tmp)["dbs"].get("raw_tms_20260918") or {}

        both_ok = {"TMS": "nap_xong", "DJVN": "nap_xong"}
        both_skip = {"TMS": "da_co", "DJVN": "da_co"}
        res = lr.run(tmp, tables=tables, keep=3)
        check("B03l (i) cung tables -> da_co %s" % res["sources"], res["sources"] == both_skip)
        # t_md_line_history co trong dump nhung chua nam trong tables
        tables2 = tables + ("t_md_line_history",)
        res = lr.run(tmp, tables=tables2, keep=3)
        r2 = tms_rec()
        check("B03l (ii) them bang -> nap_xong %s" % res["sources"], res["sources"] == both_ok)
        check("B03l (ii) chu ky moi %r" % r2.get("tables_sig"),
              r2.get("tables_sig") == lr.tables_sig(tables2) and r2.get("tables_n") == len(tables2))
        check("B03l (ii) toc_tables co bang moi", "t_md_line_history" in (r2.get("toc_tables") or []))
        check("B03l (ii) DB co bang moi", "t_md_line_history" in lr.public_tables("raw_tms_20260918"))
        check("B03l (ii) reloaded %s" % res.get("reloaded"),
              sorted(res.get("reloaded") or []) == ["raw_djvn_20260918", "raw_tms_20260918"])
        check("B03l check theo tables cu -> SAI", lr.check(tmp, tables=tables) is False)
        check("B03l check theo tables moi -> DAT", lr.check(tmp, tables=tables2) is True)
        check("B03l main --check chu ky lech -> thoat 1", main_tables(tables, ["--dest", tmp, "--check"]) == 1)
        res = lr.run(tmp, tables=tables2, keep=3)
        check("B03l (iii) chay lai -> da_co %s" % res["sources"], res["sources"] == both_skip)
        before, started = raw_dbs(), tms_rec().get("started_at")
        time.sleep(1.1)  # started_at chinh xac toi giay
        res = lr.run(tmp, tables=tables2, keep=3, force=True)
        after = lr.list_dbs()
        check("B03l (iv) force -> nap_xong %s" % res["sources"], res["sources"] == both_ok)
        check("B03l (iv) force doi started_at", tms_rec().get("started_at") != started)
        check("B03l (iv) force khong sot _old/_loading",
              not [d for d in after if d.endswith(("_old", "_loading"))])
        check("B03l (iv) force giu so ban %s -> %s" % (before, raw_dbs()), raw_dbs() == before)
        # (v) manifest cu (truoc B03l) khong co chu ky -> nap lai dung mot lan
        lm = lr.read_load_manifest(tmp)
        for v in lm["dbs"].values():
            v.pop("tables_sig", None)
        lr.write_load_manifest(tmp, lm)
        res = lr.run(tmp, tables=tables, keep=3)
        check("B03l (v) thieu chu ky -> nap lai %s" % res["sources"], res["sources"] == both_ok)
        check("B03l (v) sau nap co chu ky tables", tms_rec().get("tables_sig") == lr.tables_sig(tables))
        res = lr.run(tmp, tables=tables, keep=3)
        check("B03l (v) lan sau -> da_co %s" % res["sources"], res["sources"] == both_skip)
        check("B03l (v) DB tro ve danh sach cu", "t_md_line_history" not in lr.public_tables("raw_tms_20260918"))
        # (vi) --force va --check loai tru nhau
        try:
            lr.main(["--dest", tmp, "--force", "--check"])
            check("B03l (vi) --force --check phai bi tu choi", False)
        except SystemExit as e:
            check("B03l (vi) --force --check -> thoat 2 (%r)" % e.code, e.code == 2)

        # Gia lap 4 ngay + bay: chi raw_tms_20260915 va _loading cu bi DROP
        for d in ("raw_tms_20260915", "raw_tms_20260916", "raw_tms_20260917", "raw_tms_20260918_x",
                  "raw_tms_20260910_loading"):
            lr.psql('CREATE DATABASE "%s"' % d)
        res = lr.run(tmp, tables=tables, keep=3)
        dbs = set(lr.list_dbs())
        check("xoay vong DROP dung %s" % res["dropped"],
              sorted(res["dropped"]) == ["raw_tms_20260910_loading", "raw_tms_20260915"])
        check("DB ngoai kho van con", {"tms_review", "raw_tms_20260918_x", "src", "sun_dw", "postgres"} <= dbs)
        check("giu 3 ban TMS", {"raw_tms_20260916", "raw_tms_20260917", "raw_tms_20260918"} <= dbs)

        # Ban moi (id khac) co bang thieu cot nha may -> nguon hong, DB cu khong bi dung
        manifest({"TMS": {"name": "TMS_backup_2026-09-20_2210.sql", "id": "id20", "complete": True}})
        res = lr.run(tmp, sources=("TMS", "DJVN"), tables=tables, keep=3)
        check("thieu cot -> loi, DJVN bo qua %s" % res,
              not res["ok"] and res["sources"] == {"TMS": "loi", "DJVN": "bo_qua"})
        dbs = set(lr.list_dbs())
        check("khong tao raw_tms_20260920", "raw_tms_20260920" not in dbs)
        check("_loading hong da don", "raw_tms_20260920_loading" not in dbs)
        err = (lr.read_load_manifest(tmp)["dbs"].get("raw_tms_20260920") or {}).get("error") or ""
        check("loi ghi ten bang: %s" % err, "t_md_team" in err)

        # Them dong nha may la vao DB moi nhat -> --check phai SAI
        # id ghi tay: pg_restore -t khong nap DEFAULT nextval (ghi chu B03)
        lr.psql("INSERT INTO t_md_line (id, i_factory_code) VALUES (999, 'FAC02')", "raw_djvn_20260918")
        check("check phat hien dong la", lr.check(tmp, ("DJVN",), tables) is False)
        check("main --check thoat 1", main_tables(tables, ["--dest", tmp, "--check", "--source", "DJVN"]) == 1)
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


def docker_adv():
    """Ca co tinh lam hong (c)(d)(e)(f): cung ngay/khac id, ma nha may ban, nap do, --check."""
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_lr_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    tables = ("t_md_factory", "t_md_line")
    try:
        if not start_container(cname):
            return
        for d in ("tms_review", "djvn_review", "sun_mes"):
            lr.psql("CREATE DATABASE %s" % d)

        def dump(src, f):
            r = sh(["docker", "exec", cname, "pg_dump", "-U", "sun_dw", "-Fc", "-d", src, "-f", "/backups/" + f])
            check("pg_dump " + f, r.returncode == 0)

        def manifest(files):
            with open(os.path.join(tmp, df.MANIFEST_NAME), "w", encoding="utf-8") as fh:
                json.dump({"files": files}, fh)

        def rows(db, t, where=""):
            return int(lr.psql("SELECT count(*) FROM %s %s" % (t, where), db)[0])

        # src_a: 3 dong FAC01; src_b: 5 dong FAC01 + ma nha may ban; char(10) de xem bpchar
        lr.psql("CREATE DATABASE src_a")
        lr.psql("CREATE DATABASE src_b")
        for src, n in (("src_a", 3), ("src_b", 5)):
            lr.psql("CREATE TABLE t_md_line (id int, i_factory_code varchar(20)); "
                    "CREATE TABLE t_md_factory (id int, i_factory_code char(10)); "
                    "INSERT INTO t_md_line SELECT g, 'FAC01' FROM generate_series(1,%d) g; "
                    "INSERT INTO t_md_factory SELECT g, 'FAC01' FROM generate_series(1,%d) g; "
                    "INSERT INTO t_md_line SELECT g, 'FAC02' FROM generate_series(100, 30100) g" % (n, n), src)
        lr.psql("INSERT INTO t_md_line VALUES (901,'FAC01 '),(902,' FAC01'),(903,'fac01'),(904,''),(905,NULL); "
                "INSERT INTO t_md_factory VALUES (901,'FAC01 '),(904,''),(905,NULL)", "src_b")
        dump("src_a", "TMS_backup_2026-09-18_2210.sql")
        dump("src_b", "TMS_backup_2026-09-18_2300.sql")
        dump("src_b", "TMS_backup_2026-09-19_2210.sql")
        dump("src_a", "TMS_backup_2026-09-21_2210.sql")
        # Dump bi cat cut (tai do / dia day): TOC con nguyen, du lieu thieu
        sh(["docker", "exec", cname, "sh", "-c",
            "head -c $(( $(stat -c %s /backups/TMS_backup_2026-09-18_2300.sql) * 6 / 10 )) "
            "/backups/TMS_backup_2026-09-18_2300.sql > /backups/TMS_backup_2026-09-18_2330.sql"])

        # (c1) nap A
        manifest({"TMS": {"name": "TMS_backup_2026-09-18_2210.sql", "id": "idA", "complete": True}})
        res = lr.run(tmp, sources=("TMS",), tables=tables, keep=3)
        check("c1 nap A %s" % res, res["ok"] and rows("raw_tms_20260918", "t_md_line") == 3)
        # (c2) cung ngay, khac id (ban 23:00) -> thay ban cu
        manifest({"TMS": {"name": "TMS_backup_2026-09-18_2300.sql", "id": "idB", "complete": True}})
        res = lr.run(tmp, sources=("TMS",), tables=tables, keep=3)
        check("c2 cung ngay khac id -> nap lai %s" % res, res["sources"] == {"TMS": "nap_xong"})
        n_line = rows("raw_tms_20260918", "t_md_line")
        check("c2 DB thay bang ban B (5 dong FAC01 dung, thay %d)" % n_line, n_line == 5)
        # (d) ghi nhan: varchar 'FAC01 ' / ' FAC01' / 'fac01' / '' / NULL bi xoa; char(10) 'FAC01 ' giu (bpchar)
        kept_line = lr.psql("SELECT id FROM t_md_line WHERE id > 900 ORDER BY 1", "raw_tms_20260918")
        kept_fac = lr.psql("SELECT id FROM t_md_factory WHERE id > 900 ORDER BY 1", "raw_tms_20260918")
        print("  ghi nhan (d): varchar ban con %s; char(10) ban con %s" % (kept_line, kept_fac))
        check("d varchar 'FAC01 '/''/NULL/'fac01' bi xoa (hanh vi hien tai)", kept_line == [])
        check("d char(10) 'FAC01 ' giu (bpchar bo khoang trang cuoi)", kept_fac == ["901"])
        stats = lr.read_load_manifest(tmp)["dbs"]["raw_tms_20260918"]["tables"]["t_md_line"]
        check("d so dong manifest khop DB %s" % stats, stats == {"deleted": 30001 + 5, "kept": 5})
        check("d check DAT sau nap", lr.check(tmp, ("TMS",), tables) is True)

        # (e1) cung ngay, id C, dump cat cut -> loi; DB ban B giu nguyen, _loading da don
        manifest({"TMS": {"name": "TMS_backup_2026-09-18_2330.sql", "id": "idC", "complete": True}})
        res = lr.run(tmp, sources=("TMS",), tables=tables, keep=3)
        dbs = set(lr.list_dbs())
        check("e1 dump cat cut -> loi %s" % res, res["sources"] == {"TMS": "loi"} and not res["ok"])
        check("e1 DB cu con nguyen 5 dong", "raw_tms_20260918" in dbs and rows("raw_tms_20260918", "t_md_line") == 5)
        check("e1 _loading dở da don", "raw_tms_20260918_loading" not in dbs)
        rec = lr.read_load_manifest(tmp)["dbs"]["raw_tms_20260918"]
        check("e1 manifest van tro ban B ok %s" % {k: rec.get(k) for k in ("id", "status")},
              rec.get("id") == "idB" and rec.get("status") == "ok" and rec.get("last_error"))
        check("e1 nap hong giu chu ky cu cua ban B %r" % rec.get("tables_sig"),
              rec.get("tables_sig") == lr.tables_sig(tables) and rec.get("tables_n") == len(tables))
        # Nap lai do --force hong: van giu ban ghi cu (ca chu ky), DB cu nguyen
        res = lr.run(tmp, sources=("TMS",), tables=tables, keep=3, force=True)
        rec2 = lr.read_load_manifest(tmp)["dbs"]["raw_tms_20260918"]
        check("e1 force + dump cat cut -> loi, giu ban ghi cu %s" % res["sources"],
              res["sources"] == {"TMS": "loi"} and rec2.get("id") == "idB" and rec2.get("status") == "ok"
              and rec2.get("tables_sig") == lr.tables_sig(tables) and not res.get("reloaded")
              and rows("raw_tms_20260918", "t_md_line") == 5)
        # sun-tester B03l: nap lai CUNG file (id idB) nhung file tren dia da bi cat cut -> same_file that su
        manifest({"TMS": {"name": "TMS_backup_2026-09-18_2330.sql", "id": "idB", "complete": True}})
        res = lr.run(tmp, sources=("TMS",), tables=tables, keep=3)
        check("e1t cung id + chu ky khop, khong force -> da_co (khong dung toi file hong) %s" % res["sources"],
              res["sources"] == {"TMS": "da_co"})
        res = lr.run(tmp, sources=("TMS",), tables=tables, keep=3, force=True)
        r3 = lr.read_load_manifest(tmp)["dbs"]["raw_tms_20260918"]
        dbs = set(lr.list_dbs())
        check("e1t force cung file hong -> loi, DB cu 5 dong, khong _loading/_old %s" % res["sources"],
              res["sources"] == {"TMS": "loi"} and rows("raw_tms_20260918", "t_md_line") == 5
              and not [d for d in dbs if d.startswith("raw_tms_20260918_")])
        check("e1t force hong -> ban ghi cu giu nguyen chu ky %s" % {k: r3.get(k) for k in ("id", "status", "tables_sig")},
              r3.get("id") == "idB" and r3.get("status") == "ok" and r3.get("tables_sig") == lr.tables_sig(tables)
              and r3.get("started_at") == rec.get("started_at") and not res.get("reloaded"))
        # Chu ky lech (doi CORE_TABLES) + cung file hong -> loi, giu chu ky cu, lan sau VAN thu lai
        tables_x = tables + ("t_md_line_history",)
        for k in (1, 2):
            res = lr.run(tmp, sources=("TMS",), tables=tables_x, keep=3)
            r3 = lr.read_load_manifest(tmp)["dbs"]["raw_tms_20260918"]
            check("e1t lech + cung file hong lan %d -> loi (khong da_co) %s" % (k, res["sources"]),
                  res["sources"] == {"TMS": "loi"})
            check("e1t lech + hong lan %d -> chu ky van la cu %r" % (k, r3.get("tables_sig")),
                  r3.get("tables_sig") == lr.tables_sig(tables) and r3.get("status") == "ok")
        check("e1t check theo tables moi -> SAI (chua nap duoc)", lr.check(tmp, ("TMS",), tables_x) is False)
        manifest({"TMS": {"name": "TMS_backup_2026-09-18_2330.sql", "id": "idC", "complete": True}})
        check("e1 --check van DAT tren ban cu", lr.check(tmp, ("TMS",), tables) is True)

        # (c3) khac ngay, cung id voi ban B -> van nap DB ngay moi
        manifest({"TMS": {"name": "TMS_backup_2026-09-19_2210.sql", "id": "idB", "complete": True}})
        res = lr.run(tmp, sources=("TMS",), tables=tables, keep=3)
        check("c3 khac ngay cung id -> nap %s" % res, res["sources"] == {"TMS": "nap_xong"}
              and "raw_tms_20260919" in lr.list_dbs() and "raw_tms_20260918" in lr.list_dbs())

        # (e2) _loading do lan truoc chet giua chung (co rac) + manifest 'loading' -> lan sau don, nap lai sach
        lr.psql("CREATE DATABASE raw_tms_20260921_loading")
        lr.psql("CREATE TABLE t_md_line (id int, i_factory_code varchar(20)); "
                "INSERT INTO t_md_line VALUES (777,'RAC')", "raw_tms_20260921_loading")
        lm = lr.read_load_manifest(tmp)
        lm["dbs"]["raw_tms_20260921"] = {"id": "idD", "status": "loading", "file": "TMS_backup_2026-09-21_2210.sql"}
        lr.write_load_manifest(tmp, lm)
        manifest({"TMS": {"name": "TMS_backup_2026-09-21_2210.sql", "id": "idD", "complete": True}})
        res = lr.run(tmp, sources=("TMS",), tables=tables, keep=3)
        dbs = set(lr.list_dbs())
        check("e2 nap lai sau _loading do %s" % res, res["sources"] == {"TMS": "nap_xong"})
        check("e2 khong con _loading", not [d for d in dbs if d.endswith("_loading")])
        check("e2 khong mang rac 777 sang DB chinh",
              rows("raw_tms_20260921", "t_md_line", "WHERE id=777") == 0 and rows("raw_tms_20260921", "t_md_line") == 3)
        # (b) keep=3 dung 3 ban -> khong DROP gi, DB ngoai kho con nguyen
        check("b dung 3 ban -> giu ca 3", {"raw_tms_20260918", "raw_tms_20260919", "raw_tms_20260921"} <= dbs)
        check("b DB ngoai kho con nguyen", {"tms_review", "djvn_review", "sun_mes", "src_a", "src_b"} <= dbs)
        # (e3) _loading mo coi cua ngay khac (khong co DB chinh) -> bi don, KHONG bi RENAME thanh DB chinh
        lr.psql("CREATE DATABASE raw_tms_20260925_loading")
        res = lr.run(tmp, sources=("TMS",), tables=tables, keep=3)
        dbs = set(lr.list_dbs())
        check("e3 _loading mo coi bi DROP %s" % res["dropped"], "raw_tms_20260925_loading" not in dbs)
        check("e3 khong thanh DB chinh", "raw_tms_20260925" not in dbs)

        # (f) --check phat hien: '' / NULL / 'FAC01 ' / bang bi xoa sau khi nap
        for label, sql in (("rong ''", "INSERT INTO t_md_line VALUES (991,'')"),
                           ("NULL", "INSERT INTO t_md_line VALUES (992,NULL)"),
                           ("'FAC01 '", "INSERT INTO t_md_line VALUES (993,'FAC01 ')"),
                           ("'DJVN1'", "INSERT INTO t_md_factory VALUES (994,'DJVN1')")):
            lr.psql(sql, "raw_tms_20260921")
            check("f --check SAI khi chen dong %s" % label, lr.check(tmp, ("TMS",), tables) is False)
            lr.psql("DELETE FROM t_md_line WHERE id > 990; DELETE FROM t_md_factory WHERE id > 990",
                    "raw_tms_20260921")
        check("f sach lai -> DAT", lr.check(tmp, ("TMS",), tables) is True)
        lr.psql("DROP TABLE t_md_factory", "raw_tms_20260921")
        check("f --check SAI khi mat bang", lr.check(tmp, ("TMS",), tables) is False)
        check("f main --check thoat 1", main_tables(tables, ["--dest", tmp, "--check", "--source", "TMS"]) == 1)

        # (b) keep=1 xoay vong: chi giu raw_tms_20260921, DB ngoai kho khong bi dong
        res = lr.run(tmp, sources=("TMS",), tables=tables, keep=1)
        dbs = set(lr.list_dbs())
        check("b keep=1 DROP dung %s" % res["dropped"], sorted(res["dropped"]) == ["raw_tms_20260918", "raw_tms_20260919"])
        check("b keep=1 con ban moi nhat", "raw_tms_20260921" in dbs)
        check("b keep=1 DB ngoai kho con", {"tms_review", "djvn_review", "sun_mes", "sun_dw", "postgres"} <= dbs)
        check("b manifest bo ban ghi DB da DROP",
              not {"raw_tms_20260918", "raw_tms_20260919"} & set(lr.read_load_manifest(tmp)["dbs"]))
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


def docker_swap():
    """(r5) Doi ban an toan: chet giua 2 lan RENAME -> lan sau tra _old ve; _old thua -> DROP."""
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_lr_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    tables = ("t_md_line",)
    try:
        if not start_container(cname):
            return
        lr.psql("CREATE DATABASE tms_review")
        lr.psql("CREATE DATABASE src")
        lr.psql("CREATE TABLE t_md_line (id int, i_factory_code varchar(20)); "
                "INSERT INTO t_md_line SELECT g, 'FAC01' FROM generate_series(1,3) g", "src")
        sh(["docker", "exec", cname, "pg_dump", "-U", "sun_dw", "-Fc", "-d", "src", "-f",
            "/backups/TMS_backup_2026-09-18_2210.sql"])
        lr.psql("INSERT INTO t_md_line VALUES (4, 'FAC01'), (5, 'TEST')", "src")
        sh(["docker", "exec", cname, "pg_dump", "-U", "sun_dw", "-Fc", "-d", "src", "-f",
            "/backups/TMS_backup_2026-09-18_2300.sql"])

        def manifest(name, fid):
            with open(os.path.join(tmp, df.MANIFEST_NAME), "w", encoding="utf-8") as fh:
                json.dump({"files": {"TMS": {"name": name, "id": fid, "complete": True}}}, fh)

        def n_rows():
            return int(lr.psql("SELECT count(*) FROM t_md_line", "raw_tms_20260918")[0])

        manifest("TMS_backup_2026-09-18_2210.sql", "idA")
        res = lr.run(tmp, sources=("TMS",), tables=tables, keep=3)
        check("r5 nap A %s" % res, res["sources"] == {"TMS": "nap_xong"} and n_rows() == 3)

        # Gia lap chet sau RENAME ban chinh -> _old, truoc khi _loading thanh ban chinh
        lr.psql("ALTER DATABASE raw_tms_20260918 RENAME TO raw_tms_20260918_old")
        lr.psql("CREATE DATABASE raw_tms_20260918_loading")
        res = lr.run(tmp, sources=("TMS",), tables=tables, keep=3)
        dbs = set(lr.list_dbs())
        check("r5 _old mo coi -> khoi phuc, bo qua nap %s" % res,
              res.get("restored") == ["raw_tms_20260918"] and res["sources"] == {"TMS": "da_co"})
        check("r5 ban chinh ve lai du 3 dong", "raw_tms_20260918" in dbs and n_rows() == 3)
        check("r5 khong con _old/_loading", not {"raw_tms_20260918_old", "raw_tms_20260918_loading"} & dbs)

        # _old thua khi ban chinh con -> DROP khi xoay vong
        lr.psql("CREATE DATABASE raw_tms_20260918_old")
        res = lr.run(tmp, sources=("TMS",), tables=tables, keep=3)
        check("r5 _old thua bi DROP %s" % res["dropped"], res["dropped"] == ["raw_tms_20260918_old"])

        # Nap ban moi cung ngay: di qua _old, cuoi cung chi con ban moi
        manifest("TMS_backup_2026-09-18_2300.sql", "idB")
        res = lr.run(tmp, sources=("TMS",), tables=tables, keep=3)
        dbs = set(lr.list_dbs())
        check("r5 nap B thay A %s" % res, res["sources"] == {"TMS": "nap_xong"} and n_rows() == 4)
        check("r5 sau doi ban khong con _old", "raw_tms_20260918_old" not in dbs)
        check("r5 DB ngoai kho con", {"tms_review", "src"} <= dbs)
        check("r5 khoa da go", not os.path.exists(os.path.join(tmp, lr.LOCK_NAME)))

        # (u) t_user_action_log khong co cot nha may (nhu dump that 19/09) -> giu nguyen, khong loc
        lr.psql("CREATE DATABASE src2")
        lr.psql("CREATE TABLE t_md_line (id int, i_factory_code varchar(20)); "
                "INSERT INTO t_md_line VALUES (1,'FAC01'),(2,'FAC01'),(3,'TEST'); "
                "CREATE TABLE t_user_action_log (id int, i_user_id varchar(20), i_url text); "
                "INSERT INTO t_user_action_log SELECT g, 'u' || g, '/p' FROM generate_series(1,4) g", "src2")
        sh(["docker", "exec", cname, "pg_dump", "-U", "sun_dw", "-Fc", "-d", "src2", "-f",
            "/backups/TMS_backup_2026-09-22_2210.sql"])
        manifest("TMS_backup_2026-09-22_2210.sql", "idU")
        ut = ("t_md_line", "t_user_action_log", "t_md_team")
        res = lr.run(tmp, sources=("TMS",), tables=ut, keep=3)
        check("u action_log khong cot nha may -> nap ok %s" % res, res["ok"] and res["sources"] == {"TMS": "nap_xong"})
        n_log = int(lr.psql("SELECT count(*) FROM t_user_action_log", "raw_tms_20260922")[0])
        n_line = int(lr.psql("SELECT count(*) FROM t_md_line", "raw_tms_20260922")[0])
        check("u action_log giu du 4 dong (%d), t_md_line van loc (%d)" % (n_log, n_line), n_log == 4 and n_line == 2)
        st = lr.read_load_manifest(tmp)["dbs"]["raw_tms_20260922"]["tables"]
        check("u manifest ghi khong_loc %s" % st.get("t_user_action_log"),
              st.get("t_user_action_log") == {"filter": "khong_loc", "deleted": 0, "kept": 4})
        check("u manifest t_md_line van loc %s" % st.get("t_md_line"), st.get("t_md_line") == {"deleted": 1, "kept": 2})
        check("u --check DAT (bo qua dong la o action_log)", lr.check(tmp, ("TMS",), ut) is True)
        lr.psql("DROP TABLE t_user_action_log", "raw_tms_20260922")
        check("u --check van bat mat bang action_log", lr.check(tmp, ("TMS",), ut) is False)

        # Bang KHAC thieu cot nha may -> van hong ca nguon
        lr.psql("CREATE TABLE t_md_team (id int); INSERT INTO t_md_team VALUES (1)", "src2")
        sh(["docker", "exec", cname, "pg_dump", "-U", "sun_dw", "-Fc", "-d", "src2", "-f",
            "/backups/TMS_backup_2026-09-23_2210.sql"])
        manifest("TMS_backup_2026-09-23_2210.sql", "idV")
        res = lr.run(tmp, sources=("TMS",), tables=ut, keep=3)
        err = (lr.read_load_manifest(tmp)["dbs"].get("raw_tms_20260923") or {}).get("error") or ""
        check("u bang khac thieu cot -> loi %s" % res, res["sources"] == {"TMS": "loi"} and not res["ok"])
        check("u loi chi ten t_md_team, khong ten action_log: %s" % err,
              "t_md_team" in err and "t_user_action_log" not in err)
        check("u khong tao raw_tms_20260923", "raw_tms_20260923" not in lr.list_dbs())
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


if docker_ok():
    docker_part()
    docker_adv()
    docker_swap()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)

restore_env(_ENV0)
print("%s — %d loi" % ("DAT" if fails == 0 else "CO LOI", fails))
sys.exit(1 if fails else 0)
