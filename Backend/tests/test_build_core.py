# -*- coding: utf-8 -*-
"""Kiem thu dung mes_core (B03a): hang rao ten DB, SQL danh sach trang, cot cam, doi ban an toan.

Chay:  python tests/test_build_core.py      (tu thu muc Backend). Khong goi Groq / MES.
Phan (b) can Docker va image sun-postgres: tao container tam `sun_test_<ngau nhien>`, nap schema
fixture (tests/fixtures/raw_dim_schema.sql = pg_dump -s cua raw_tms that) + du lieu gia, xong
`docker rm -f -v` dung ten do. Khong dung toi sun_dw, sun_postgres hay _data.

B20d: bo nay mat 1.139-1.159 s (~77% tran 25 phut) khi tang 1 chay song song -> phan --check / khoa / het gio /
loi giua chung tach sang test_build_core_khoa.py (ca giu nguyen); nen docker (container, seed, insert, snapshot)
chuyen sang _core_base.py dung chung.
"""
import inspect
import io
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

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

logging.basicConfig(level=logging.WARNING, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
ENV_KEYS = ("DW_PG_EXEC", "DW_PG_USER")


n_checks = 0  # so check() thuc chay, in o dong cuoi (B03z: doi chieu khi tach/doi bo, khong mat ca)


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# Lenh psql lot ra ngoai trong phan thuan roi vao container KHONG ton tai, khong bao gio vao sun_dw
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
check("guard nhan ban chinh", bc.guard_db("raw_tms_20260918") == "raw_tms_20260918")
for bad in ("tms_review", "djvn_review", "sun_mes", "sun_dw", "postgres", "raw_tms_20260918_loading",
            "raw_djvn_20260918_old", "raw_tms_20260918\n", "raw_tms_20261399", "RAW_TMS_20260918", None, ""):
    try:
        bc.guard_db(bad)
        check("guard phai tu choi %r" % (bad,), False)
    except bc.CoreError as e:
        check("guard tu choi bang rao ten %r" % (bad,), "tu choi" in str(e))
    try:
        bc.build_db(bad, "FAC01")  # lot rao -> psql vao NOWHERE -> loi "psql thoat", khong phai "tu choi"
        check("build_db phai tu choi %r" % (bad,), False)
    except bc.CoreError as e:
        check("build_db tu choi truoc khi goi psql %r" % (bad,), "tu choi" in str(e))

# B09a: + dim_period (khong nam trong DIM_SOURCE: loc DONE / moc go-live, so dong != raw)
check("8 bang dim", len(bc.DIM_TABLES) == 8 and len(set(bc.DIM_TABLES)) == 8
      and "dim_period" in bc.DIM_TABLES and "dim_period" not in bc.DIM_SOURCE)
# B08: +6 bang gop theo ngay facts_daily_* (core_98)
# B09c2a: + fact_stock_period
# B10b-0c: + fact_serial_verification (nam trong FACT_SOURCE nen dung sau fact_maintenance)
check("25 bang fact (KHOAN-412: + fact_shift_workforce; KHOAN-76 V2: + fact_serial_lot; KHOAN-76 V3: + fact_serial_defect)", bc.FACT_TABLES == ("fact_production_order", "fact_production_scan", "fact_loss_time",
                                         "fact_work_calendar", "fact_inspection", "fact_user_action",
                                         "fact_maintenance", "fact_serial_verification", "fact_defect",
                                         "fact_stock_month", "fact_stock_period", "fact_stock_move",
                                         "fact_stock_onhand",
                                         "fact_line_workforce", "fact_shift_workforce", "fact_quality_claim", "fact_line_work_minutes",
                                         "fact_serial_lot", "fact_serial_defect",
                                         "facts_daily_output", "facts_daily_po", "facts_daily_defect",
                                         "facts_daily_loss", "facts_daily_move", "facts_daily_line_oee"))
# B10b-0c: + fact_serial_verification (bang moi, 31 -> 32); B10b-1a: + kg_tt_node, kg_tt_edge (-> 34)
check("38 bang tat ca (B08: + 6 facts_daily_*, B06: + kg_node, kg_edge o cuoi, B09a: + dim_period, B09c2a: "
      "+ fact_stock_period, B10b-0c: + fact_serial_verification, LEAD-44: + fact_scan_all_process, "
      "KHOAN-412: + fact_shift_workforce, KHOAN-76 V2: + fact_serial_lot, KHOAN-76 V3: + fact_serial_defect)",
      len(bc.ALL_TABLES) == 38 and len(set(bc.ALL_TABLES)) == 38 and bc.ALL_TABLES[-2:] == ("kg_node", "kg_edge"))
check("danh sach cot cam 30 ten", len(bc.FORBIDDEN_COLUMNS) == 30
      and {"i_tax_address", "i_full_name", "i_unit_price", "i_person_in_charge", "approval_id"} <= bc.FORBIDDEN_COLUMNS)
# B27b: 7 cot rieng tu cua bang nhan su / sua chua (B27a nap vao raw)
check("cot cam co du 7 ten HR/sua chua", {"i_user_last_name", "i_user_sex", "i_user_hire_day", "i_user_enroll_name",
                                          "i_user_enroll_no", "employee_name", "repair_attached_file_pks"}
      <= bc.FORBIDDEN_COLUMNS)
# LEAD-44: EXPECTED_TYPES co them khoa cua fact_scan_all_process (bc.SCAN_ALL_TABLES) — bang fact nguon (i)
check("EXPECTED_TYPES chi tro bang fact / graph co that",
      all(k.split(".", 1)[0] in bc.FACT_TABLES + bc.SCAN_ALL_TABLES + bc.KG_TABLES for k in bc.EXPECTED_TYPES))
check("scan qty/date/shift bat buoc khac NULL",
      {"qty", "date", "shift"} <= set(bc.FACT_NOT_NULL["fact_production_scan"]))
check("defect khoa nguon bat buoc khac NULL",
      set(bc.FACT_NOT_NULL["fact_defect"]) == {"level", "register_mode", "qty", "source_table", "src_id"})
check("loss: khoa/thoi gian/is_valid bat buoc khac NULL, may/line KHONG bat buoc",
      set(bc.FACT_NOT_NULL["fact_loss_time"]) == {"src_id", "scope", "date", "shift", "minutes",
                                                  "start_time", "end_time", "is_valid"})
check("loss: 2 ly do loai dong, is_valid la boolean",
      bc.LOSS_INVALID_REASONS == ("minutes_am", "qua_24_gio")
      and bc.EXPECTED_TYPES["fact_loss_time.is_valid"] == {"boolean"})
check("loss: minutes numeric, hai moc la timestamp",
      bc.EXPECTED_TYPES["fact_loss_time.minutes"] == {"numeric"}
      and "timestamp without time zone" in bc.EXPECTED_TYPES["fact_loss_time.start_time"]
      and bc.EXPECTED_TYPES["fact_loss_time.date"] == {"date"})
check("loss: 3 scope da chot", bc.LOSS_SCOPES == ("machine", "production", "none"))
# Chu san pham 20/09: 'machine' = mot may dung, 'production' = ca line dung han (nguyen nhan rong,
# co ca line lam tay khong may) -> hai loai khac han nhau, khong duoc gop thanh mot con so
check("loss: core_40 ghi ro machine khac production",
      all(s in open(os.path.join(bc.SQL_DIR, "core_40_loss.sql"), encoding="utf-8").read().lower()
          for s in ("mot may dung", "ca line dung han", "khong duoc cong hai loai")))
check("loss: nguon la t_loss_time, bi danh l.", bc.FACT_SOURCE["fact_loss_time"] == ("t_loss_time", "l")
      and bc.LOSS_FILTER.startswith("l."))
# B03z: FACT_SOURCE chi (bang raw, bi danh) — bo loc luon lay tu fact_filter (co moc go-live)
check("FACT_SOURCE moi fact dung 2 phan tu (bang, bi danh)", all(len(v) == 2 for v in bc.FACT_SOURCE.values()))
check("hai nguon loi, level da chot", bc.DEFECT_SOURCE == {"t_process_defect": "product", "t_part_defect": "part"}
      and bc.DEFECT_MODES == {"serial", "model", "none"})
check("t_part_defect_by_bom khong phai nguon cua kho", "t_part_defect_by_bom" not in bc.DEFECT_SOURCE)
check("dieu kien loc co bi danh (tranh cot i_state nhap nhang)",
      bc.SCAN_FILTER.startswith("s.") and bc.DEFECT_FILTER.startswith("d.") and bc.PO_FILTER.startswith("o.")
      and bc.CAL_FILTER.startswith("c.") and bc.INSP_FILTER.startswith("i.") and bc.STOCK_FILTER.startswith("k."))
_FILTERS = (bc.PO_FILTER, bc.SCAN_FILTER, bc.DEFECT_FILTER, bc.LOSS_FILTER, bc.CAL_FILTER, bc.INSP_FILTER,
            bc.STOCK_FILTER)
# HIDDEN = an de khong chon khi tao moi, du lieu qua khu van phai tinh -> chi bo DELETED
check("bang su kien chi bo DELETED, giu HIDDEN", bc.STATE_LIVE == "i_state <> 'DELETED'"
      and all(bc.STATE_LIVE in f for f in _FILTERS) and not any("RUNNING" in f for f in _FILTERS))
check("scan van giu final_yn/chua huy", "final_yn = 'Y'" in bc.SCAN_FILTER and "i_cancel_time IS NULL" in bc.SCAN_FILTER)
# B08e2 (chu SP 30/09): chi luot reflect = 'Y' nhu API; '= Y' chu khong '<> N' de NULL cung bi loai
check("scan chi tinh i_reflect = 'Y' (nhu API)", "s.i_reflect = 'Y'" in bc.SCAN_FILTER
      and "<> 'N'" not in bc.SCAN_FILTER)
check("po_no/model_code khong con la khoa bat buoc cua scan",
      not {"po_no", "model_code"} & set(bc.FACT_NOT_NULL["fact_production_scan"]))
check("DATE_HINT la lenh dan-la-chay cho ca 7 cot ngay (ca work_date cua lich, ngay nhap/xuat)",
      all(("public.%s" % t) in bc.DATE_HINT and c in bc.DATE_HINT for t, _k, c in bc.DATE_COLS)
      and ("t_md_work_calendar_summary", "i_work_calendar_summary_id", "work_date") in bc.DATE_COLS
      and ("t_good_receipt_result", "gr_result_id", "i_good_receipt_date") in bc.DATE_COLS
      and ("t_good_issue_result", "gi_result_id", "i_good_issue_date") in bc.DATE_COLS
      # B03f2a: ngay VN cua nhat ky thao tac cung la chuoi ep ::date
      and ("t_user_action_log", "i_user_action_log_id", "i_action_date") in bc.DATE_COLS
      # B03f2b: ngay lam thuc te cua phieu PM
      and ("t_pm_result", "pm_result_id", "actual_pm_date") in bc.DATE_COLS
      # B27c: ngay lam cua nguoi truc
      and ("t_md_daily_workforce_info", "i_daily_workforce_info_id", "i_work_date") in bc.DATE_COLS
      and bc.DATE_HINT.count("docker exec -i sun_dw psql") == 14
      and "^[0-9]{4}-[0-9]{2}-[0-9]{2}$" in bc.DATE_HINT)
# B03e1: bon bang ton co cot thang 'YYYY-MM' -> lenh tim dung regex THANG, va regex do la dung chuoi
# core_70 dung de chan (lech nhau thi lenh goi y khong tim ra dong lam hong lan dung)
check("DATE_HINT co 4 cot thang cua bang ton, dung MONTH_RX",
      [t for t, _k, _c in bc.MONTH_COLS] == list(bc.STOCK_SOURCE.values())
      and all(("public.%s WHERE month !~ '%s'" % (t, bc.MONTH_RX)) in bc.DATE_HINT for t, _k, _c in bc.MONTH_COLS)
      and ("month ~ '%s'" % bc.MONTH_RX) in open(os.path.join(bc.SQL_DIR, "core_70_stock.sql"), encoding="utf-8").read())
for v, ok in (("2026-08", True), ("2026-12", True), ("2026-01", True), ("2026-13", False), ("2026-00", False),
              ("2026-8", False), ("2026/08", False), (" 2026-08", False), ("2026-08 ", False), ("", False)):
    check("MONTH_RX %r -> %s" % (v, ok), (re.search(bc.MONTH_RX, v) is not None) == ok)
for m in ('ERROR:  invalid input syntax for type date: ""', 'ERROR:  date/time field value out of range: "03/04/2026"'):
    check("nhan ra loi ngay %r" % m, bc.DATE_ERR_RX.search(m) is not None)
check("loi khac khong gan goi y ngay", bc.DATE_ERR_RX.search('ERROR:  relation "x" does not exist') is None)
_lt0 = os.environ.get("DW_BUILD_LOCK_TIMEOUT")
for v, want in (("", "30s"), ("5s", "5s"), ("500ms", "500ms"), ("2min", "2min"), ("0", "30s"),
                ("5s'; DROP SCHEMA public; --", "30s"), ("５s", "30s"), ("5s\n", "5s"), ("5 s", "30s"), ("abc", "30s")):
    os.environ["DW_BUILD_LOCK_TIMEOUT"] = v
    check("lock_timeout %r -> %r (duoc %r)" % (v, want, bc.lock_timeout()), bc.lock_timeout() == want)
restore_env({"DW_BUILD_LOCK_TIMEOUT": _lt0})
for bad in ("raw_tms_2026091８", "raw_tms_２０２６０９１８", "raw_djvn_2026O918"):
    check("chu so Unicode/ky tu la khong phai DB raw %r" % bad, lr.parse_raw(bad) is None)
check("newest_db khong chon ten chu so Unicode",
      lr.newest_db(["raw_tms_20260918", "raw_tms_2026091９"], "TMS") == "raw_tms_20260918")
files = [os.path.basename(f) for f in bc.sql_files()]
check("file SQL theo thu tu %s" % files,
      files == ["core_00_begin.sql", "core_05_util.sql", "core_10_dim.sql", "core_12_period.sql", "core_20_production.sql",
                "core_21_scan_all.sql",  # LEAD-44: bang quet moi cong doan (nguon (i))
                "core_30_defect.sql", "core_35_po_defect.sql", "core_40_loss.sql", "core_50_calendar.sql", "core_55_line_minutes.sql",
                "core_60_inspection.sql",
                "core_65_maintenance.sql", "core_70_stock.sql", "core_75_stock_period.sql", "core_80_move.sql",
                "core_90_onhand.sql",
                "core_93_quality_claim.sql", "core_95_user_action.sql",
                "core_96_serial_verification.sql",  # B10b-0c: xac nhan lap rap
                "core_97_workforce.sql", "core_98_facts_daily.sql", "core_98_kg.sql", "core_98_kg_n1.sql", "core_98_kg_n2.sql",
                "core_98_kg_n3.sql", "core_98_kg_n4.sql", "core_98_kg_n5.sql", "core_98_kg_n6.sql", "core_98_kg_n7.sql",
                "core_98_kg_tt.sql",  # B10b-1a: graph thuc the PO/GI
                "core_98_lot.sql",  # KHOAN-76 V2: bang mong serial -> lot
                "core_98_serial_defect.sql",  # KHOAN-76 V3: bang mong serial -> loi
                "core_99_swap.sql"])
# clean_text() phai co TRUOC file nao goi no (core_30, core_40), va sau file tao schema (core_00)
check("core_05 nam giua core_00 va cac file dung bang",
      files.index("core_05_util.sql") == 1 and files.index("core_05_util.sql") < files.index("core_30_defect.sql")
      and files.index("core_05_util.sql") < files.index("core_40_loss.sql"))
SQL = bc.load_sql()
low = SQL.lower()
check("SQL co du 34 file (B08 core_98_facts_daily, B06 core_98_kg, B37 core_98_kg_n1, B38 core_98_kg_n2, B39 "
      "core_98_kg_n3, B40a core_98_kg_n4, B40b core_98_kg_n5, B40c core_98_kg_n6, B40d1 core_98_kg_n7 sau core_98_kg, "
      "B09a core_12_period, B09c2a core_75_stock_period, B10b-0c core_96_serial_verification, B10b-1a core_98_kg_tt "
      "sau n7, LEAD-44 core_21_scan_all sau core_20, KHOAN-76 V3 core_98_serial_defect sau core_98_lot)",
      len(files) == 34  # 33 tren base (da co lot) + 1 file moi V3; pin 32 loi thoi tu V2
      and files.index("core_98_kg.sql") + 1 == files.index("core_98_kg_n1.sql") == files.index("core_98_kg_n2.sql") - 1
      == files.index("core_98_kg_n3.sql") - 2 == files.index("core_98_kg_n4.sql") - 3
      == files.index("core_98_kg_n5.sql") - 4 == files.index("core_98_kg_n6.sql") - 5
      == files.index("core_98_kg_n7.sql") - 6 == files.index("core_98_kg_tt.sql") - 7
      == files.index("core_99_swap.sql") - 10  # KHOAN-76 V2 lot + V3 serial_defect chen giua kg_tt va swap
      and all(("-- >>> %s" % f) in SQL for f in files))
code = "\n".join(ln.split("--", 1)[0] for ln in low.splitlines())  # bo chu thich
check("khong SELECT *", not re.search(r"select\s+\*|\w\.\*", code))
for c in sorted(bc.FORBIDDEN_COLUMNS):
    check("SQL khong nhac cot cam %s" % c, not re.search(r"\b%s\b" % re.escape(c), low))
drops = re.findall(r"drop\s+schema\s+(?:if\s+exists\s+)?([a-z_0-9\"]+)", code)
check("DROP SCHEMA chi 2 ten hang %s" % drops, drops and set(drops) <= {bc.SCHEMA, bc.SCHEMA_NEW})
check("DROP khac chi DROP SCHEMA", len(re.findall(r"\bdrop\b", code)) == len(drops))
# B31b: ngoai le duy nhat — core_35 UPDATE defect_qty cua fact_production_order trong mes_core_new (bang vua tao
# trong cung transaction, cot phai co fact_defect moi tinh duoc)
_upd = re.findall(r"\bupdate\s+([a-z_0-9.]+)", code)
# B37: them MOT INSERT — core_98_kg_n1 chen canh luot quet vao kg_edge vua tao (cung transaction) cua core_98_kg;
# B38: + 3 INSERT canh loi (core_98_kg_n2); B39: + 4 INSERT canh dung may (core_98_kg_n3); B40a: + 2 INSERT canh xuat
# kho (core_98_kg_n4); B40b: + 2 INSERT canh NCC -> vat tu (core_98_kg_n5); B40c: + 2 INSERT khieu nai / bao tri (n6);
# B40d1: + 1 INSERT canh dat mua (n7)
_ins = re.findall(r"\binsert\s+into\s+([a-z_0-9.]+)", code)
check("khong ALTER/DELETE/UPDATE/INSERT/TRUNCATE ngoai RENAME schema, 2 UPDATE cua core_35, 15 INSERT kg_edge %s %s"
      % (_upd, _ins),
      re.findall(r"\b(alter|delete|update|insert|truncate)\b", code) == ["update", "update"] + ["insert"] * 15 + ["alter"]
      and _upd == ["mes_core_new.fact_production_order"] * 2 and _ins == ["mes_core_new.kg_edge"] * 15
      and "insert into mes_core_new.kg_edge" in open(os.path.join(bc.SQL_DIR, "core_98_kg_n1.sql"),
                                                    encoding="utf-8").read().lower()
      and open(os.path.join(bc.SQL_DIR, "core_98_kg_n2.sql"), encoding="utf-8").read().lower().count(
          "insert into mes_core_new.kg_edge") == 3
      and open(os.path.join(bc.SQL_DIR, "core_98_kg_n3.sql"), encoding="utf-8").read().lower().count(
          "insert into mes_core_new.kg_edge") == 4
      and open(os.path.join(bc.SQL_DIR, "core_98_kg_n4.sql"), encoding="utf-8").read().lower().count(
          "insert into mes_core_new.kg_edge") == 2
      and open(os.path.join(bc.SQL_DIR, "core_98_kg_n5.sql"), encoding="utf-8").read().lower().count(
          "insert into mes_core_new.kg_edge") == 2
      and open(os.path.join(bc.SQL_DIR, "core_98_kg_n6.sql"), encoding="utf-8").read().lower().count(
          "insert into mes_core_new.kg_edge") == 2
      and open(os.path.join(bc.SQL_DIR, "core_98_kg_n7.sql"), encoding="utf-8").read().lower().count(
          "insert into mes_core_new.kg_edge") == 1
      and len(re.findall(r"\bupdate\b", "\n".join(ln.split("--", 1)[0] for ln in open(
          os.path.join(bc.SQL_DIR, "core_35_po_defect.sql"), encoding="utf-8").read().lower().splitlines()))) == 2
      and "alter schema mes_core_new rename to mes_core" in re.sub(r"\s+", " ", code))
check("khong tu mo/dong transaction trong SQL",
      not re.search(r"^\s*(begin|commit|rollback|end|start\s+transaction)\b", code, re.M))
created = re.findall(r"create\s+table\s+([a-z_0-9.]+)", code)
check("moi bang tao trong mes_core_new %s" % created,
      sorted(created) == sorted("mes_core_new." + t for t in bc.ALL_TABLES))
# fact_defect va fact_stock_move gop hai nhanh UNION ALL -> 18 lan cho 16 bang (fact_stock_month dat factory o
# cau ngoai) -> 20 lan cho 18 bang; B27c + fact_line_workforce -> 21 lan cho 19 bang; B03o fact_quality_claim (factory o
# cau ngoai cua ba nhanh) -> 22 lan cho 20 bang; B03v fact_line_work_minutes -> 23 lan cho 21 bang; B08 +6 facts_daily_*
# -> 29 lan cho 27 bang; B06 kg_node + kg_edge (factory o cau ngoai) -> 31 lan cho 29 bang; B37 INSERT canh luot quet
# vao kg_edge (core_98_kg_n1) -> 32 lan; B38 3 INSERT canh loi (core_98_kg_n2) -> 35 lan; B39 4 INSERT canh dung may
# (core_98_kg_n3) -> 39 lan; B40a 2 INSERT canh xuat kho (core_98_kg_n4) -> 41 lan; B40b 2 INSERT canh NCC
# (core_98_kg_n5) -> 43 lan; B09a dim_period (core_12_period) -> 44 lan cho 30 bang; B40c 2 INSERT canh khieu nai /
# bao tri (core_98_kg_n6) -> 46 lan; B40d1 1 INSERT canh dat mua (core_98_kg_n7) -> +1; B10b-0c fact_serial_verification
# (core_96, bang moi) -> +1; B10b-1a kg_tt_node, kg_tt_edge (core_98_kg_tt, hai bang moi) -> +2
# KHOAN-76 V2: fact_serial_lot (core_98_lot) -> +1 = 53 (pin 52 loi thoi tu V2); KHOAN-76 V3: fact_serial_defect
# -> +0 (factory lay tu label_factory_code::text, khong phai :'factory'::text)
check("35 bang co cot factory = :'factory'", len(re.findall(r":'factory'::text\s+as\s+factory\b", code)) == 53)


# B27b: quyen doc nam o GRANT_TAIL (build_core.py), khong o core_*.sql; khong GRANT gi tren public / cho PUBLIC
_gt = re.sub(r"\s+", " ", "\n".join(ln.split("--", 1)[0] for ln in bc.GRANT_TAIL.lower().splitlines())).strip()
_grants = re.findall(r"\bgrant\b([^;]*);", _gt)
check("GRANT_TAIL chi GRANT tren mes_core cho sun_reader %s" % _grants,
      bc.READER_ROLE == "sun_reader" and len(_grants) == 2
      and all(" in schema mes_core to sun_reader" in g or g.strip() == "usage on schema mes_core to sun_reader"
              for g in _grants)
      and not any("public" in g for g in _grants))
check("GRANT_TAIL thu quyen PUBLIC tren raw",
      "revoke all on all tables in schema public from public;" in _gt
      and "revoke usage on schema public from public;" in _gt)
# B27b vong 3: thu quyen cap thang cho sun_reader tren raw (ca quyen cot), REASSIGN chu so huu TRUOC moi GRANT
check("GRANT_TAIL thu quyen sun_reader tren public va REASSIGN truoc GRANT",
      "revoke all on schema public from sun_reader;" in _gt
      and "revoke all on all tables in schema public from sun_reader;" in _gt
      and 0 <= _gt.find("reassign owned by sun_reader to current_user;") < _gt.find("grant "))
check("GRANT_TAIL khong ALTER DEFAULT PRIVILEGES, khong tu COMMIT",
      # BEGIN trong khoi DO (B27d, large object) la khoi PL/pgSQL, khong phai mo transaction -> chi cam "begin;"
      "default privileges" not in _gt and not re.search(r"\b(commit|rollback)\b|\bbegin\s*;|start\s+transaction", _gt))
check("core_*.sql khong GRANT/REVOKE (quyen chi o GRANT_TAIL)", not re.search(r"\b(grant|revoke)\b", code))


def _code_of(name):
    with open(os.path.join(bc.SQL_DIR, name), "r", encoding="utf-8") as fh:
        return "\n".join(ln.split("--", 1)[0] for ln in fh.read().lower().splitlines())


# B03e2c: cot cam rieng tung bang — chi quet CODE (bo chu thich) cua dung file tao bang do: chu thich phai
# duoc ghi ten cot khong lay, va `remark` hop le o bang khac (fact_inspection)
check("FORBIDDEN_BY_TABLE chi tro bang co that", set(bc.FORBIDDEN_BY_TABLE) <= set(bc.ALL_TABLES))
check("FORBIDDEN_BY_TABLE khong trung danh sach chung",
      not any(v & bc.FORBIDDEN_COLUMNS for v in bc.FORBIDDEN_BY_TABLE.values()))
# B03e3c: +3 van ban tu do cua bang nhan (re_print_reason cua t_label, remark/reason cua t_label_detail)
# B03f2a: +6 ten cua nhat ky thao tac (URL, MAC, request id — chu san pham 21/09)
# B03f2b: +7 ten cua phieu PM (tep dinh kem, phong ban, nguoi nhan thong bao, nguoi ghi); B03f2b-2: +5 cua lan kiem
# B27c: +10 ma nguoi / phong ban / cong viec / nguoi ghi dong cua nguoi truc; B03o: +10 cua khieu nai
# B10b-0c: +2 nguoi ghi (i_usr_log_i/u) cua xac nhan lap rap
# B10b-1a: +5 cua nut nhan kg_tt_node (van ban tu do cua nhan / dot in + nguoi ghi)
check("FORBIDDEN_BY_TABLE du 90 ten (KHOAN-412: + 22 cua fact_shift_workforce)", sum(len(v) for v in bc.FORBIDDEN_BY_TABLE.values()) == 90
      and {"i_usr_log_i", "i_usr_log_u"} == bc.FORBIDDEN_BY_TABLE.get("fact_serial_verification")
      and {"re_print_reason", "remark", "reason", "i_usr_log_i", "i_usr_log_u"}
      == bc.FORBIDDEN_BY_TABLE.get("kg_tt_node")
      and {"attached_file_pks", "attached_file_ok_pks", "attached_file_not_good_pks", "iqc_defect_ng_attached_file_pks",
           "iqc_defect_ok_attached_file_pks", "user_id", "user_factory_code", "i_usr_log_i", "i_usr_log_u",
           "is_send_email"} == bc.FORBIDDEN_BY_TABLE.get("fact_quality_claim")
      and {"i_hr_employee_id", "hr_employee_id", "employee_id", "i_employee_info_code", "i_employee_info_id",
           "i_hr_department_id", "i_job", "user_id", "i_usr_log_i", "i_usr_log_u"}
      == bc.FORBIDDEN_BY_TABLE.get("fact_line_workforce")
      and {"attached_file_pks", "attached_file_pks_after", "attached_document_pks", "department_id", "notice_pic",
           "i_usr_log_i", "i_usr_log_u"} == bc.FORBIDDEN_BY_TABLE.get("fact_maintenance")
      and "approval_id" in bc.FORBIDDEN_COLUMNS
      and {"i_url", "url", "url_pattern", "mac", "mac_address", "i_request_id"}
      == bc.FORBIDDEN_BY_TABLE.get("fact_user_action")
      and {"i_param", "additional_info", "i_remote_address"} <= bc.FORBIDDEN_COLUMNS
      and {"gr_pic", "last_gi_pic", "i_usr_log_i", "i_usr_log_u", "re_print_reason", "remark", "reason"}
      == bc.FORBIDDEN_BY_TABLE.get("fact_stock_onhand")
      and {"currency", "exchangerate", "i_exchange_rate", "i_nat_currency", "html_content", "remark", "teco_remark",
           "i_usr_log_i", "i_usr_log_u", "i_remark"} == bc.FORBIDDEN_BY_TABLE.get("fact_stock_move")
      and {"html_content", "attached_file_pks", "loss_pic_id", "cm_pic_id", "i_usr_log_i", "i_usr_log_u"}
      == bc.FORBIDDEN_BY_TABLE.get("fact_loss_time"))
for _t, _cols in sorted(bc.FORBIDDEN_BY_TABLE.items()):
    _own = [os.path.basename(f) for f in bc.sql_files()
            if re.search(r"create\s+table\s+mes_core_new\.%s\b" % re.escape(_t), _code_of(os.path.basename(f)))]
    check("dung 1 file SQL tao %s %s" % (_t, _own), len(_own) == 1)
    _body = _code_of(_own[0]) if len(_own) == 1 else ""
    if _t == "fact_line_workforce":
        # KHOAN-412: core_97 con tao fact_shift_workforce o cuoi file — phan cua fact_line_workforce chi tinh den do
        _body = _body.split("create table mes_core_new.fact_shift_workforce")[0]
        # B27c: ma nguoi chi duoc doc DUNG MOT LAN, trong count(DISTINCT ...) cua headcount; bo cho do ra roi quet
        check("workforce doc ma nguoi dung mot lan, trong count(distinct)",
              _body.count("i_hr_employee_id") == 1 and "count(distinct w.i_hr_employee_id) as headcount" in _body)
        _body = _body.replace("count(distinct w.i_hr_employee_id) as headcount", "")
    if _t == "fact_shift_workforce":
        # core_97 tao ca fact_line_workforce o phan dau file — phan cua bang nay chi tinh tu cau CREATE cua no
        _body = _body.split("create table mes_core_new.fact_shift_workforce", 1)[-1]
        # KHOAN-412 (E169): khoa noi nhan su + dung hai cot nguoi da duyet (i_code -> worker_code,
        # i_name -> worker_name) + ma danh muc line/process kieu fact_line_workforce; bo cac diem doc do ra roi quet
        check("shift workforce doc khoa noi + 2 cot nguoi da duyet, dung cac diem do",
              "e.i_hr_employee_id = w.i_hr_employee_id" in _body and "e.i_code" in _body
              and "as worker_code" in _body and "e.i_name" in _body and "as worker_name" in _body)
        _body = _body.replace("e.i_hr_employee_id = w.i_hr_employee_id", "")
        _body = _body.replace("w.i_hr_employee_id is not null", "")  # loc dong co nguoi, khong ra cot
        _body = _body.replace("e.i_code", "").replace("e.i_name", "").replace("min(i_code) as i_code", "")
        _body = _body.replace("ln.i_code", "").replace("p.i_code", "")
    for _c in sorted(_cols):
        check("%s khong lay cot cam rieng %s" % (_t, _c),
              len(_own) == 1 and not re.search(r"\b%s\b" % re.escape(_c), _body))

check("dim khong loc state", not re.search(r"\bwhere\b", _code_of("core_10_dim.sql")))
_prod = re.sub(r"\s+", " ", _code_of("core_20_production.sql"))
# WHERE cuoi cau lenh (khong tinh WHERE cua truy van con trong coalesce shift)
_wheres = [w.strip() for w in re.findall(r"\bwhere\b([^;()]*);", _prod)]
check("PO va scan deu loc bang bien psql %s" % _wheres, _wheres == [":po_filter", ":scan_filter"])
check("scan qty tu i_serial_qty (sum, khong dem dong)", "s.i_serial_qty::numeric as qty" in _prod)
check("scan date tu i_scan_date, khong tu i_scan_time", "s.i_scan_date::date as date" in _prod
      and not re.search(r"i_scan_time\s*::\s*date|date\s*\(\s*s\.i_scan_time", _prod))
check("scan shift co mac dinh tu t_md_shift_info + co cot shift_defaulted",
      "coalesce(sh.i_code, (select min(i_code) from public.t_md_shift_info where i_state = 'running' "
      "and i_factory_code = :'factory'))" in _prod
      and "(sh.i_code is null) as shift_defaulted" in _prod)
# Ma ca la (co ghi nhung khong co trong danh muc nha may do) cung gom ve ca 1 nhu khi khong ghi ca
check("scan tra ma ca qua danh muc (DISTINCT de khong nhan dong)",
      "left join (select distinct i_code, i_factory_code from public.t_md_shift_info where i_state <> 'deleted') sh "
      "on sh.i_code = s.i_shift "
      "and sh.i_factory_code = s.i_factory_code" in _prod)
_def = re.sub(r"\s+", " ", _code_of("core_30_defect.sql"))
check("defect loc bang bien psql o ca 2 nhanh", _def.count("where :defect_filter") == 2
      and "where :defect_filter union all" in _def and "where :defect_filter; create index" in _def)
check("defect khong dung t_part_defect_by_bom", "t_part_defect_by_bom" not in _def)
check("defect khong lay danh tinh nguoi", not re.search(r"leader_|setter_", _def))
check("defect qty product: dem nhan serial, cong defect_qty cua model, khong co thi 1",
      "sp.n::numeric" in _def and "mo.defect_qty::numeric" in _def and "else 1::numeric end as qty" in _def
      and "d.defect_qty::numeric as qty" in _def)
check("defect dem nhan serial theo nhan KHAC NHAU, dong khong nhan thi dem dong",
      "count(distinct label_id) + count(*) filter (where label_id is null) as n" in _def)
check("defect gom bang con bang group by (khong nhan dong, khong exists)",
      _def.count("group by process_defect_id, i_factory_code) ") == 2 and "exists" not in _def
      and "public.t_serial_process_defect" in _def and "public.t_model_process_defect" in _def)
check("defect lay line cua tram ghi loi", "public.t_process_defect d" in _def
      and "w.workstation_id = d.workstation_id" in _def and "l.line_id = d.line_id" in _def)
check("defect: chu tu go di qua clean_text o ca hai nhanh",
      _def.count("mes_core_new.clean_text(") == 2 and "clean_text(d.reason) as reason_text" in _def
      and "clean_text(d.defect_detail) as reason_text" in _def)
_util = re.sub(r"\s+", " ", _code_of("core_05_util.sql"))
check("core_05 chi tao mot ham immutable, khong tao bang",
      "create function mes_core_new.clean_text(t text) returns text" in _util
      and "immutable strict" in _util and "create table" not in _util)
check("clean_text che email + so may va cat 200 ky tu",
      "[email]" in _util and "[so-dien-thoai]" in _util and "200)" in _util)
# B03r: ranh gioi so may phai chan ca chu cai (ma PO, serial) chu khong chi chu so
check("clean_text so may: ranh gioi chan chu so + chu cai, 84 co/khong '+'",
      "(?<![0-9[:alpha:]])" in _util and "(?![0-9[:alpha:]])" in _util and "[+]?84" in _util)
_loss = re.sub(r"\s+", " ", _code_of("core_40_loss.sql"))
check("loss loc bang bien psql", [w.strip() for w in re.findall(r"\bwhere\b([^;()]*);", _loss)] == [":loss_filter"])
# loss_time la GIAY: tinh lai tu (end - start) se ra khac so MES tu bao o 1,3% dong
check("loss minutes = loss_time/60, KHONG tinh tu hai moc",
      "l.loss_time::numeric / 60 as minutes" in _loss
      and not re.search(r"loss_end_time\s*-\s*l?\.?loss_start_time", _loss))
check("loss date tu loss_date (ca dem), khong tu moc bat dau",
      "l.loss_date::date as date" in _loss and "loss_start_time as start_time" in _loss
      and not re.search(r"loss_start_time\s*::\s*date", _loss))
check("loss co du 3 scope va noi hai bang con da group by",
      "then 'machine'" in _loss and "then 'production'" in _loss and "else 'none' end as scope" in _loss
      and _loss.count("group by loss_time_id, i_factory_code) ") == 2)
check("loss tu noi danh muc line/process/tram (dim_equipment chua co line_code)",
      "public.t_md_line eql" in _loss and "public.t_md_work_station pws" in _loss
      and "coalesce(eql.i_code, pwl.i_code) as line_code" in _loss)
check("loss KHONG lay cot anh/tep/nguoi phu trach",
      not re.search(r"html_content|attached_file_pks|loss_pic_id|cm_pic_id", _loss))
check("loss reason di qua clean_text", "mes_core_new.clean_text(l.reason) as reason_text" in _loss)
# Dong sai do MES (am / dai hon 24 gio) VAN o lai bang, chi bi danh dau: khong xoa, khong kep
check("loss danh dau dong sai thay vi xoa",
      "(l.loss_time >= 0 and l.loss_time <= 86400) as is_valid" in _loss
      and "then 'minutes_am'::text" in _loss and "then 'qua_24_gio'::text end as invalid_reason" in _loss
      and not re.search(r"\bdelete\b|\bhaving\b", _loss))
check("loss gom ma ca la ve ca 1 giong scan",
      "coalesce(sh.i_code, (select min(i_code) from public.t_md_shift_info where i_state = 'running' "
      "and i_factory_code = :'factory'))" in _loss and "(sh.i_code is null) as shift_defaulted" in _loss
      and "left join (select distinct i_code, i_factory_code from public.t_md_shift_info where i_state <> 'deleted') sh "
      "on sh.i_code = l.shift"
      in _loss)
# B03f1: lich lam viec (mau so OEE) va kiem tra nhap kho
_cal = re.sub(r"\s+", " ", _code_of("core_50_calendar.sql"))
_cal_all = re.sub(r"\s+", " ", open(os.path.join(bc.SQL_DIR, "core_50_calendar.sql"), encoding="utf-8").read().lower())
# B03v3: bang dung bang MOT cau CTE (chia bo, noi ban khai) -> :cal_filter nam o CTE goc c0, dung mot lan
check("cal loc bang bien psql", _cal.count(":cal_filter") == 1 and "where :cal_filter ), rc as (" in _cal
      and "from public.t_md_work_calendar_summary c left join" in _cal)
# B03v3: t_md_work_calendar (ban khai) CHI de biet bo doan do ban khai nao sinh -> khung ca; dong van tu summary
check("cal nguon la summary, t_md_work_calendar chi de noi ban khai",
      "from public.t_md_work_calendar_summary c" in _cal
      and len(re.findall(r"t_md_work_calendar\b(?!_)", _cal)) == 3
      and "left join public.t_md_work_calendar w on w.process_id = p.process_id" in _cal
      and "left join public.t_md_work_calendar w on w.i_work_calendar_id = b.batch" in _cal
      and bc.FACT_SOURCE["fact_work_calendar"] == ("t_md_work_calendar_summary", "c"))
# Ca chia nhieu doan: (process, ngay, ca, loai) KHONG duy nhat -> khong duoc DISTINCT/GROUP BY mat doan. B03v3: gom
# chi o CTE phu (bo doan, ban khai, ca khai lap, mau form 11), ket qua noi lai MOT-MOT theo rid cua dong goc
_cal_out = _cal[_cal.rindex("select c7.factory"):]
_cal_out = _cal_out[:_cal_out.index(";") + 1]
check("cal khong gom doan (cau ngoai khong distinct/group by, noi lai theo rid)",
      not re.search(r"\bdistinct\b|\bgroup\s+by\b|\bjoin\b", _cal_out) and _cal_out.rstrip().endswith("from c7;")
      and "row_number() over () as rid" in _cal and "from c0 join fx on fx.rid = c0.rid )" in _cal
      and "left join fr on" in _cal and "left join keep k on" in _cal and "left join pa on" in _cal)
check("cal so phut tu giay cua MES", "c.work_time::numeric / 60 as minutes" in _cal
      and "c.rest_time::numeric / 60 as rest_minutes" in _cal and "c.over_time::numeric / 60 as over_minutes" in _cal)
check("cal date tu work_date, shift/i_type nguyen ban", "c.work_date::date as date" in _cal
      and "c.i_shift_code as shift" in _cal and "c.i_type as calendar_type" in _cal)
check("cal danh dau dong sai giong loss (86400 van hop le)",
      "(c.work_time::numeric >= 0 and c.work_time::numeric <= 86400) as is_valid" in _cal
      and "then 'minutes_am'::text" in _cal and "then 'qua_24_gio'::text end as invalid_reason" in _cal
      and bc.CAL_INVALID_REASONS == bc.LOSS_INVALID_REASONS)
check("cal noi line qua process", "p.process_id = c.process_id and p.i_factory_code = c.pr_i_factory_code" in _cal
      and "l.line_id = p.line_id and l.i_factory_code = p.line_i_factory_code" in _cal)
# Lich o muc PROCESS: cong moi process cua line la nhan mau so OEE -> phai ghi ro trong SQL
check("cal ghi ro lich muc process, cong theo line se nhan mau so",
      "muc process" in _cal_all and "nhan mau so oee" in _cal_all)
# B03v3: i_dte_log_i (gio ghi doan / ban khai) chi dung ben trong de chia bo, khong ra cot
check("cal khong lay nhat ky nguoi khai",
      not re.search(r"i_usr_log|i_dte_log_u", _cal) and not re.search(r"log_i|\bwt\b|\brid\b", _cal_out))
check("cal: khoa/ngay/ca/phut/is_valid bat buoc, calendar_type va line_code KHONG",
      {"src_id", "date", "shift", "minutes", "is_valid"} <= set(bc.FACT_NOT_NULL["fact_work_calendar"])
      and not {"calendar_type", "line_code"} & set(bc.FACT_NOT_NULL["fact_work_calendar"])
      and bc.EXPECTED_TYPES["fact_work_calendar.minutes"] == {"numeric"}
      and bc.EXPECTED_TYPES["fact_work_calendar.is_valid"] == {"boolean"})
_insp = re.sub(r"\s+", " ", _code_of("core_60_inspection.sql"))
check("insp loc bang bien psql", [w.strip() for w in re.findall(r"\bwhere\b([^;()]*);", _insp)] == [":insp_filter"]
      and bc.FACT_SOURCE["fact_inspection"] == ("t_inspection_gr_result", "i"))
check("insp cot so luong numeric, qc_result giu ma, remark qua clean_text",
      "i.qty::numeric as qty" in _insp and "i.sample_qty::numeric as sample_qty" in _insp
      and "i.ng_qty::numeric as ng_qty" in _insp and "i.qc_result," in _insp
      and "mes_core_new.clean_text(i.remark) as remark" in _insp and "(i.inspection_time + interval '7 hours')::date as date" in _insp)
check("insp khong lay danh tinh nguoi kiem", not re.search(r"user_id|user_factory_code|i_usr_log", _insp))
check("insp khoa + vat tu bat buoc, ngay/so luong KHONG (raw that co dong thieu)",
      bc.FACT_NOT_NULL["fact_inspection"] == ("src_id", "material_code"))
# B03f2b-2: vat tu / NCC qua ke hoach nhap (hoac nhan khi khong co ke hoach), noi theo id kem nha may
check("insp duong ke hoach: ket qua ke hoach -> ke hoach nhap -> bang con -> NCC",
      "left join public.t_inspection_gr_plan_result pr on pr.inspection_id = i.inspection_id "
      "and pr.i_factory_code = i.i_factory_code" in _insp
      and "left join public.t_md_good_receipt_plan p on p.i_gr_plan_id = pr.i_gr_plan_id "
          "and p.i_factory_code = pr.gr_plan_factory_code" in _insp
      and "left join public.t_md_purchase_gr_plan pu on pu.i_gr_plan_id = p.i_gr_plan_id" in _insp
      and "left join public.t_md_production_gr_plan pg on pg.i_gr_plan_id = p.i_gr_plan_id" in _insp)
check("insp duong nhan chi khi khong co ke hoach, vat tu/NCC chon theo loai tren khoa id",
      "left join public.t_inspection_gr_label_result lr on lr.inspection_id = i.inspection_id "
      "and lr.i_factory_code = i.i_factory_code and pr.inspection_id is null" in _insp
      and "on m.i_material_master_id = case when pr.inspection_id is not null then p.material_id "
          "else d.i_material_id end" in _insp
      and "on pt.i_partner_code_id = case when pr.inspection_id is not null then pu.supplier_id "
          "else d.i_supplier_id end" in _insp
      and not re.search(r"m\.i_code\s*=", _insp))
check("insp khong dung t_md_gr_planning, khong lay tep/duyet/ghi chu ke hoach/nguoi",
      "t_md_gr_planning" not in _insp and not re.search(r"attached|approval|teco_remark|p\.remark|user_id|i_usr_log", _insp)
      and len(re.findall(r"\bjoin\b", _insp)) == len(re.findall(r"\bleft join\b", _insp)) == 10)
check("insp cot cam rieng (remark cua lan kiem hop le)",
      bc.FORBIDDEN_BY_TABLE["fact_inspection"] == {"attached_file_pks", "teco_remark", "user_id", "i_usr_log_i",
                                                   "i_usr_log_u"}
      and "remark" not in bc.FORBIDDEN_BY_TABLE["fact_inspection"] and bc.INSP_KINDS == ("plan", "label"))
_ic = bc._insp_keys_sql.__code__
check("insp: --check doc lap khong dung fact_filter / INSP_FILTER / FACT_DATE / core_60 %s" % (_ic.co_names,),
      not {"fact_filter", "_fact_go_live", "go_live_cond", "INSP_FILTER", "STATE_LIVE", "FACT_DATE", "FACT_SOURCE",
           "load_sql", "SQL_DIR"} & set(_ic.co_names)
      and not any("core_60" in c or "insp_filter" in c.lower() or "::date" in c
                  for c in _ic.co_consts if isinstance(c, str) and c != bc._insp_keys_sql.__doc__)
      and "i_state NOT IN ('DELETED')" in bc._insp_keys_sql("FAC01")
      # B40b vong 2: moc 00:00 VN = 17:00 UTC hom truoc
      and "x.ts >= '2026-06-01'::timestamp - interval '7 hours'" in bc._insp_keys_sql("DJVN1") and "x.ts >=" not in bc._insp_keys_sql("FAC01")
      # B03f2c: so ca loai lan kiem, ke hoach, lan kiem cha, vat tu (id/ten/don vi), so don mua
      and all(re.search(r"c AS \(SELECT [^)]*\b%s\b" % c, bc._insp_keys_sql("FAC01"))
              for c in ("inspect_kind", "plan_id", "parent_src_id", "unit", "material_id", "material_name",
                        "pur_order_no"))
      and bc.EXPECTED_TYPES["fact_inspection.material_id"] == {"bigint"}
      and bc.EXPECTED_TYPES["fact_inspection.plan_id"] == {"bigint"}
      and bc.EXPECTED_TYPES["fact_inspection.parent_src_id"] == {"bigint"})
# B03f2c: cho Postgres test san sang that (initdb khoi dong lai server) — logic cho khong can docker
import _fact_base as fb  # noqa: E402
_seq = []


def _fake(results):
    it = iter(results)
    return lambda: (_seq.append(1), next(it, ("err", "")))[1]


for _res, _want, _n in (
        # ok, roi server tat de khoi dong lai, roi ok 3 lan lien tiep -> san sang sau 6 lan hoi
        ([("ok", ""), ("err", "FATAL:  the database system is shutting down"), ("ok", ""), ("ok", ""), ("ok", "")],
         True, 5),
        ([("err", "starting up"), ("ok", ""), ("ok", ""), ("ok", "")], True, 4),
        ([("ok", ""), ("err", "shutting down")] * 20, False, None),
        # container da dung/chet -> dung ngay, khong hoi het 240 lan (tester B03f2c: 245 s)
        ([("err", "starting up"), ("dead", "exited")] + [("ok", "")] * 5, False, 2)):
    _seq.clear()
    _wait = getattr(fb, "wait_pg_ready", None)
    _got = _wait(_fake(_res), need=3, tries=50, pause=0) if _wait else "<khong co wait_pg_ready>"
    check("wait_pg_ready %s -> %s (%d lan hoi)" % ([r[0] for r in _res][:6], _got, len(_seq)),
          _got == _want and (_n is None or len(_seq) == _n))
# B03f2a: nhat ky thao tac
_ua = re.sub(r"\s+", " ", _code_of("core_95_user_action.sql"))
check("ua loc bang bien psql", [w.strip() for w in re.findall(r"\bwhere\b([^;()]*);", _ua)] == [":ua_filter"]
      and bc.FACT_SOURCE["fact_user_action"] == ("t_user_action_log", "u")
      and bc.UA_FILTER == "u.i_user_action_log_id IS NOT NULL" and "i_state" not in bc.UA_FILTER)
# Ngay VN do MES ghi, KHONG start_time::date (UTC: request 17..23 gio UTC la ngay hom sau o VN)
check("ua date tu i_action_date, start_time giu nguyen UTC, ms la so MES",
      "u.i_action_date::date as date" in _ua and "u.i_start_time_request as start_time" in _ua
      and not re.search(r"i_start_time_request\s*::\s*date|i_start_time_request\s*\+", _ua)
      and "u.i_time_request as ms" in _ua and "i_end_time_request" not in _ua)
check("ua cot da chot (email nguoi dung, trang, widget, method, action)",
      all(("u.%s as %s" % kv) in _ua for kv in (("i_user_action_log_id", "src_id"), ("i_user_id", "user_id"),
                                                ("i_page_id", "page_id"), ("i_group_page_id", "group_page_id"),
                                                ("i_widget_id", "widget_id"), ("i_method", "method"),
                                                ("i_action_type", "action_type"))))
# Chu san pham 21/09: khong URL, khong MAC; khong tham so / thong tin them / dia chi may / request id / popup / table
check("ua khong lay URL/MAC/tham so/dia chi may/request id",
      not re.search(r"url|mac|i_param|additional_info|i_remote_address|i_request_id|i_popup_id|i_table_id", _ua))
check("ua index theo ngay va nguoi dung", "create index on mes_core_new.fact_user_action (date);" in _ua
      and "create index on mes_core_new.fact_user_action (user_id);" in _ua)
check("ua khoa/ngay/nguoi/moc bat buoc, page_id KHONG (TMS NULL 76%)",
      bc.FACT_NOT_NULL["fact_user_action"] == ("src_id", "date", "user_id", "start_time")
      and bc.EXPECTED_TYPES["fact_user_action.date"] == {"date"}
      and bc.EXPECTED_TYPES["fact_user_action.ms"] == {"bigint"}
      and "timestamp without time zone" in bc.EXPECTED_TYPES["fact_user_action.start_time"])
# Phep tinh lai doc lap: khong muon bo loc / bieu thuc ngay / SQL cua lan dung; khong in email ra log
_uc = bc._ua_keys_sql.__code__
check("ua: --check doc lap khong dung fact_filter / UA_FILTER / FACT_DATE / core_95 %s" % (_uc.co_names,),
      not {"fact_filter", "_fact_go_live", "go_live_cond", "UA_FILTER", "FACT_DATE", "FACT_SOURCE", "load_sql",
           "SQL_DIR"} & set(_uc.co_names)
      and not any("core_95" in c or "ua_filter" in c.lower() for c in _uc.co_consts
                  if isinstance(c, str) and c != bc._ua_keys_sql.__doc__))
check("ua: --check khong in email (cot hien thi khong co em/user_id)",
      "em" not in [c.strip() for c in re.findall(r"_show_cols\(\"([^\"]*)\"\)", inspect.getsource(bc._ua_keys_sql))[0]
                   .split(",")])
# B03f2b: bao tri dinh ky (phieu PM)
_pm = re.sub(r"\s+", " ", _code_of("core_65_maintenance.sql"))
check("pm loc bang bien psql", [w.strip() for w in re.findall(r"\bwhere\b([^;()]*);", _pm)] == [":pm_filter"]
      and bc.FACT_SOURCE["fact_maintenance"] == ("t_pm_result", "p") and bc.PM_FILTER == "p.i_state <> 'DELETED'"
      and bc.PM_TABLE == "fact_maintenance")
# May qua BANG NOI (id bang noi != id may: noi thang ra sai may o 100% dong trung so, raw 20/09)
check("pm may qua bang noi t_maintenance_equipment, khoa kem nha may",
      "left join public.t_maintenance_equipment me on me.maintenance_equipment_id = p.maintenance_equipment_id "
      "and me.i_factory_code = p.equipment_factory_code" in _pm
      and "left join public.t_md_equipment_id eq on eq.i_equipment_id_id = me.equipment_id "
          "and eq.i_factory_code = me.equipment_factory_code" in _pm
      and "me.equipment_id," in _pm and "eq.i_code as equipment_code" in _pm
      and not re.search(r"i_equipment_id_id\s*=\s*p\.", _pm))
check("pm line qua may, lich qua bang noi, moi buoc LEFT JOIN",
      "left join public.t_md_line eql on eql.line_id = eq.i_equipment_line_id "
      "and eql.i_factory_code = eq.line_i_factory_code" in _pm
      and "left join public.t_pm_schedule sc on sc.pm_schedule_id = me.pm_schedule_id "
          "and sc.i_factory_code = me.pm_schedule_factory_code" in _pm
      and len(re.findall(r"\bjoin\b", _pm)) == len(re.findall(r"\bleft join\b", _pm)) == 4)
# Bang noi co dong DELETED ma phieu song van tro vao (TMS 242 phieu) -> khong loc trang thai o me/may/lich/line
check("pm khong loc trang thai bang noi/may/lich/line", not re.search(r"\b(me|eq|eql|sc)\.i_state\b", _pm))
check("pm ngay: actual rong -> NULL, plan chi ep khi dung dang, is_future theo ngay anh chup",
      "nullif(trim(p.actual_pm_date), '')::date as date" in _pm
      and "case when p.pm_plan_date ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' and pg_input_is_valid(p.pm_plan_date, 'date') "
          "then p.pm_plan_date::date end as plan_date" in _pm
      and "(nullif(trim(p.actual_pm_date), '')::date > :'as_of'::date) as is_future" in _pm
      and "(p.i_pm_result is true) as done" in _pm)
check("pm cot da chot, pm_content qua clean_text",
      all(s in _pm for s in ("p.pm_result_id as src_id", "p.pm_no,", "p.app_status,", "p.maintenance_equipment_id,",
                             "eq.i_name as equipment_name", "eql.i_code as line_code", "me.pm_schedule_id,",
                             "sc.plan_id as plan_code", "sc.pm_type,", "sc.pm_cycle,",
                             "mes_core_new.clean_text(sc.pm_content) as pm_content",
                             "p.i_maintenance_request_id as request_id", "p.i_state as state")))
check("pm index ngay va may", "create index on mes_core_new.fact_maintenance (date);" in _pm
      and "create index on mes_core_new.fact_maintenance (equipment_id);" in _pm)
check("pm khong lay tep/duyet/phong ban/nguoi", not re.search(r"attached|approval|department|notice|i_usr_log", _pm))
check("pm: chi khoa bat buoc, kieu ngay",
      bc.FACT_NOT_NULL["fact_maintenance"] == ("src_id",)
      and bc.EXPECTED_TYPES["fact_maintenance.date"] == {"date"}
      and bc.EXPECTED_TYPES["fact_maintenance.plan_date"] == {"date"})
_pmc = bc._pm_keys_sql.__code__
check("pm: --check doc lap khong dung fact_filter / PM_FILTER / FACT_DATE / core_65 %s" % (_pmc.co_names,),
      not {"fact_filter", "_fact_go_live", "go_live_cond", "PM_FILTER", "STATE_LIVE", "FACT_DATE", "FACT_SOURCE",
           "load_sql", "SQL_DIR"} & set(_pmc.co_names)
      and not any("core_65" in c or "pm_filter" in c.lower() or "nullif" in c.lower()
                  for c in _pmc.co_consts if isinstance(c, str) and c != bc._pm_keys_sql.__doc__)
      and "FROM public.t_maintenance_equipment" in bc._pm_keys_sql("FAC01", "2026-09-20")
      and "i_state NOT IN ('DELETED')" in bc._pm_keys_sql("FAC01", "2026-09-20")
      and "x.d >= DATE '2026-06-01'" in bc._pm_keys_sql("DJVN1", "2026-09-20")
      and "x.d >=" not in bc._pm_keys_sql("FAC01", "2026-09-20")
      # (reviewer B03f2b-1) ngay khong ton tai + so ca cot cua core, is_future theo ngay anh chup
      and "pg_input_is_valid(w.pd, 'date')" in bc._pm_keys_sql("FAC01", "2026-09-20")
      and "w.d > DATE '2026-09-20'" in bc._pm_keys_sql("FAC01", "2026-09-20")
      and all(re.search(r"c AS \(SELECT [^)]*\b%s\b" % c, bc._pm_keys_sql("FAC01", "2026-09-20"))
              for c in ("is_future", "line_code", "plan_code", "pm_cycle", "app_status", "request_id")))
# B27c: nguoi truc theo line x ngay
_wf = re.sub(r"\s+", " ", _code_of("core_97_workforce.sql").split("create table mes_core_new.fact_shift_workforce")[0])  # KHOAN-412: chi phan fact_line_workforce
_wf_all = re.sub(r"\s+", " ", open(os.path.join(bc.SQL_DIR, "core_97_workforce.sql"), encoding="utf-8").read().lower())
check("wf: nguon, bi danh, loc bang bien psql",
      bc.WF_TABLE == "fact_line_workforce" and bc.WF_SOURCE == ("t_md_daily_workforce_info", "w")
      and bc.WF_FILTER == "w.i_state <> 'DELETED'" and "fact_line_workforce" not in bc.FACT_SOURCE
      and "from public.t_md_daily_workforce_info w" in _wf and _wf.count(":wf_filter") == 1
      and "where :wf_filter group by w.i_line_id, w.i_work_date::date;" in _wf)
# Khoa gom = (line, ngay) -> moi (factory, line_id, date) dung mot dong; KHONG theo ca (chu san pham 24/09)
check("wf: gom theo line x ngay, khong theo ca; ca chi de xem",
      "group by w.i_line_id, w.i_work_date::date;" in _wf and not re.search(r"group by[^;]*i_shift", _wf)
      and "string_agg(distinct w.i_shift, ',' order by w.i_shift) as shifts" in _wf
      and "khong quy doi 12h <-> 8h" in _wf_all)
check("wf: headcount DISTINCT nguoi, src_rows dem dong",
      "count(distinct w.i_hr_employee_id) as headcount" in _wf and "count(*) as src_rows" in _wf)
# i_line_code la MA NHA MAY; danh muc gom theo khoa truoc khi noi (trung khoa se nhan doi src_rows)
check("wf: line noi (line_id, i_factory_code) = (i_line_id, i_line_code) qua danh muc da gom",
      "left join (select line_id, i_factory_code, min(i_code) as i_code from public.t_md_line group by line_id, "
      "i_factory_code) ln on ln.line_id = w.i_line_id and ln.i_factory_code = w.i_line_code" in _wf
      and len(re.findall(r"\bjoin\b", _wf)) == 1 and "min(ln.i_code) as line_code" in _wf)
check("wf: cot da chot, khong cot nguoi / phong ban / cong viec / process",
      re.findall(r"\bas (\w+)", _wf.split(" as select ", 1)[-1].split("from public.t_md_daily_workforce_info")[0])
      == ["factory", "line_id", "line_code", "date", "headcount", "src_rows", "shifts"]
      and not re.search(r"i_job|department|employee_info|process_id|workstation_id|i_usr_log", _wf))
check("wf: index (line_id, date)", "create index on mes_core_new.fact_line_workforce (line_id, date);" in _wf)
check("wf: NOT NULL khoa + so dem, kieu cot",
      bc.FACT_NOT_NULL["fact_line_workforce"] == ("line_id", "date", "headcount", "src_rows")
      and bc.EXPECTED_TYPES["fact_line_workforce.date"] == {"date"}
      and bc.EXPECTED_TYPES["fact_line_workforce.line_id"] == {"bigint"}
      and bc.EXPECTED_TYPES["fact_line_workforce.headcount"] == {"bigint"}
      and bc.EXPECTED_TYPES["fact_line_workforce.src_rows"] == {"bigint"})
_wc = bc._wf_keys_sql.__code__
check("wf: --check doc lap khong dung fact_filter / WF_FILTER / FACT_DATE / core_97 %s" % (_wc.co_names,),
      not {"fact_filter", "_fact_go_live", "go_live_cond", "WF_FILTER", "WF_SOURCE", "STATE_LIVE", "FACT_DATE",
           "load_sql", "SQL_DIR"} & set(_wc.co_names)
      and not any("core_97" in c or "wf_filter" in c.lower() or "count(DISTINCT" in c
                  for c in _wc.co_consts if isinstance(c, str) and c != bc._wf_keys_sql.__doc__)
      and "WHERE i_state NOT IN ('DELETED')" in bc._wf_keys_sql("FAC01")
      # ma line: danh muc lay mot dong moi khoa bang DISTINCT ON, khong GROUP BY + min nhu core_97
      and "SELECT DISTINCT ON (line_id, i_factory_code)" in bc._wf_keys_sql("FAC01")
      and "GROUP BY line_id" not in bc._wf_keys_sql("FAC01")
      and "string_agg(DISTINCT" not in bc._wf_keys_sql("FAC01")
      and re.search(r"c AS \(SELECT [^)]*\bline_code\b[^)]*\bshifts\b", bc._wf_keys_sql("FAC01"))
      and "x.d >= DATE '2026-06-01'" in bc._wf_keys_sql("DJVN1") and "x.d >=" not in bc._wf_keys_sql("FAC01")
      and "SELECT DISTINCT w.l, w.d, w.e FROM w" in bc._wf_keys_sql("FAC01"))
# B03o: khieu nai / bao loi chat luong — ba bang raw gop, khoa (source, src_id), KHONG cat moc go-live (phuong an C)
_qc = re.sub(r"\s+", " ", _code_of("core_93_quality_claim.sql"))
_qc_all = re.sub(r"\s+", " ", open(os.path.join(bc.SQL_DIR, "core_93_quality_claim.sql"), encoding="utf-8").read().lower())
check("qc: ba nguon, bi danh, khoa",
      bc.CLAIM_TABLE == "fact_quality_claim" and bc.CLAIM_TABLE in bc.FACT_TABLES
      and bc.CLAIM_SOURCE == {"iqc": ("t_iqc_defect_report", "iq", "iqc_defect_report_id"),
                              "pqc": ("t_pqc_defect", "pq", "i_pqc_defect_id"),
                              "market": ("t_market_defect", "mk", "market_defect_id")}
      and bc.CLAIM_TABLE not in bc.FACT_SOURCE)
check("qc: bo loc chi DELETED + nha may, KHONG moc go-live ca o DJVN",
      bc.claim_filter("iqc", "FAC01") == "iq.i_state <> 'DELETED' AND iq.i_factory_code = 'FAC01'"
      and bc.claim_filter("market", "DJVN1") == "mk.i_state <> 'DELETED' AND mk.i_factory_code = 'DJVN1'"
      and bc.claim_filter("pqc", "DJVN1") == "pq.i_state <> 'DELETED' AND pq.i_factory_code = 'DJVN1'"
      and not any("2026" in bc.claim_filter(s, "DJVN1") for s in bc.CLAIM_SOURCE))
for _a in (("xyz", "FAC01"), ("iqc", "FAC02"), ("iqc", "")):
    try:
        bc.claim_filter(*_a)
        check("qc: claim_filter phai tu choi %r" % (_a,), False)
    except bc.CoreError:
        check("qc: claim_filter tu choi %r" % (_a,), True)
check("qc: moc chi de gan co: DJVN 2026-06-01, FAC01 rong",
      bc.claim_go_live("DJVN1") == "2026-06-01" and bc.claim_go_live("FAC01") == "")
try:
    bc.claim_go_live("FAC02")
    check("qc: claim_go_live phai tu choi ma la", False)
except bc.CoreError:
    check("qc: claim_go_live tu choi ma la", True)
check("qc: moi nhanh loc bang bien psql cua chinh no, dung mot lan",
      all(_qc.count(":claim_%s_filter" % s) == 1 for s in bc.CLAIM_SOURCE)
      and "from public.t_iqc_defect_report iq left join" in _qc and "where :claim_iqc_filter union all" in _qc
      and "from public.t_pqc_defect pq left join" in _qc and "where :claim_pqc_filter union all" in _qc
      and "from public.t_market_defect mk left join" in _qc and "where :claim_market_filter )" in _qc
      and _qc.count(" union all ") == 2)
check("qc: co = ngay khieu nai < moc, date NULL -> false; moc KHONG o bo loc nao",
      "coalesce(dt.d < nullif(:'claim_go_live', '')::date, false) as claim_before_go_live" in _qc
      and _qc.count(":'claim_go_live'") == 1 and "dt.d as date" in _qc)
# Bieu thuc bo khoang trang hai dau cua core_93 (chr(92) = dau \: giu nguyen chuoi thoat \u00a0 trong SQL)
_bs = chr(92)
_ws = "[[:space:]" + _bs + "u00a0" + _bs + "u3000]"
_ws_rx = "'^%s+|%s+$'" % (_ws, _ws)
check("qc: ngay chuoi chi ep kieu khi dung dang va co that (sai dang -> NULL, khong ROLLBACK)",
      _qc.count("pg_input_is_valid(") == 4 and len(re.findall(r"::date", _qc)) == 5
      # B03o2: o toan khoang trang (ca tab, xuong dong, NBSP, U+3000) cung la "chua nhap" -> bo moi khoang trang hai
      # dau truoc nullif de lay ngay du phong (btrim() chi bo dau cach)
      and "coalesce(nullif(regexp_replace(iq.open_claim_date, %s, '', 'g'), ''), iq.checking_date) as date_s"
      % _ws_rx in _qc
      and "coalesce(nullif(regexp_replace(mk.completion_date, %s, '', 'g'), ''), mk.processing_date)" % _ws_rx in _qc)
check("qc: moi cot chu qua clean_text, dung ten cot",
      all(("mes_core_new.clean_text(b.%s) as %s" % (bc.lr._q(c) if c in ("when", "where") else c,
                                                    bc.lr._q(c) if c in ("when", "where") else c)) in _qc
          for c in bc.CLAIM_TEXT_COLS)
      and _qc.count("clean_text(") == len(bc.CLAIM_TEXT_COLS) == 21 and bc.CLAIM_TEXT_MAX == 200
      and re.search(r"\n\s*%d\)\n\$fn\$" % bc.CLAIM_TEXT_MAX,
                    open(os.path.join(bc.SQL_DIR, "core_05_util.sql"), encoding="utf-8").read()))
check("qc: danh muc ma gom theo i_code truoc khi noi, 6 ten ma",
      "cc as ( select i_code, min(i_code_name) as code_name from public.t_common_code group by i_code )" in _qc
      and len(re.findall(r"left join cc c_\w+ on c_\w+\.i_code = b\.\w+", _qc)) == 6
      and all(("%s_name" % c) in _qc for c in ("partner_type", "category", "status", "claim_status", "factor_4m",
                                              "caused_by")))
check("qc: vat tu / doi tac noi theo id kem nha may",
      "m.i_material_master_id = iq.material_id and m.i_factory_code = iq.material_factory_code" in _qc
      and "mp.i_material_master_id = iq.part_id and mp.i_factory_code = iq.part_factory_code" in _qc
      and "m.i_material_master_id = pq.i_material_defect_id and m.i_factory_code = pq.i_material_defect_factory_code" in _qc
      and "m.i_material_master_id = mk.material_master_id and m.i_factory_code = mk.material_factory_code" in _qc
      and "pt.i_partner_code_id = mk.partner_code_id and pt.i_factory_code = mk.partner_factory_code" in _qc
      and not re.search(r"\bon \w+\.i_code = (iq|pq|mk)\.", _qc))
check("qc: ghi ro khong cong ng_qty giua source, claim_no khong phai khoa, luat C",
      "khong duoc cong ng_qty giua cac source" in _qc_all and "khong phai khoa" in _qc_all
      and "phuong an c" in _qc_all and "khong cat theo moc go-live djvn" in _qc_all)
check("qc: index (date), (source, src_id)",
      "create index on mes_core_new.fact_quality_claim (date);" in _qc
      and "create index on mes_core_new.fact_quality_claim (source, src_id);" in _qc)
check("qc: NOT NULL khoa + co, kieu cot",
      bc.FACT_NOT_NULL["fact_quality_claim"] == ("source", "src_id", "claim_before_go_live")
      and bc.EXPECTED_TYPES["fact_quality_claim.claim_before_go_live"] == {"boolean"}
      and all(bc.EXPECTED_TYPES["fact_quality_claim.%s" % c] == {"date"}
              for c in ("date", "claim_date", "due_date", "close_date"))
      and all(bc.EXPECTED_TYPES["fact_quality_claim.%s" % c] == {"numeric"}
              for c in ("ng_qty", "inspection_qty", "lot_qty", "production_qty")))
# Luat moc go-live khai bao tuong minh: moi fact dung mot nhom; khieu nai la ngoai le (khong cat), KHONG lot
check("qc: moi fact nam trong DUNG MOT nhom luat moc, khieu nai o nhom luat rieng",
      set(bc.GO_LIVE_CUT) | set(bc.GO_LIVE_OWN) == set(bc.FACT_TABLES)
      and not set(bc.GO_LIVE_CUT) & set(bc.GO_LIVE_OWN)
      and bc.CLAIM_TABLE in bc.GO_LIVE_OWN and "phuong an C" in bc.GO_LIVE_OWN[bc.CLAIM_TABLE]
      and bc.CLAIM_TABLE not in bc.FACT_DATE and bc.CLAIM_TABLE not in bc._FACT_BASE)
_qk = bc._claim_keys_sql
check("qc: --check doc lap khong dung claim_filter / CLAIM_SOURCE / STATE_LIVE / core_93 %s" % (_qk.__code__.co_names,),
      not {"claim_filter", "claim_go_live", "CLAIM_SOURCE", "STATE_LIVE", "fact_filter", "go_live_cond", "load_sql",
           "SQL_DIR"} & set(_qk.__code__.co_names)
      and not {"claim_filter", "CLAIM_SOURCE", "STATE_LIVE", "load_sql"} & set(bc._check_claim.__code__.co_names)
      and ":claim_" not in _qk("DJVN1") and "coalesce(nullif" not in _qk("DJVN1")
      and _qk("FAC01").count("WHERE i_state NOT IN ('DELETED') AND i_factory_code = 'FAC01'") == 3
      and "SIMILAR TO" in _qk("FAC01") and " ~ '" not in _qk("FAC01")
      and "ELSE x.d < DATE '2026-06-01' END AS gl" in _qk("DJVN1") and "false AS gl" in _qk("FAC01")
      and re.search(r"c AS \(SELECT source AS s, src_id AS id, date AS d, ng_qty AS q, material_code AS mc, "
                    r"partner_code AS pc, status AS st, claim_status AS cs, claim_before_go_live AS gl, "
                    # B40c: + partner_id cuoi CTE c; B40c2: + part_id (linh kien iqc)
                    r"partner_id AS pa, part_id AS pk FROM", _qk("FAC01")))
# B05c vong 3: --check cot chu khieu nai = phep kiem chat: moi o core bang clean_text(o raw cung (source, src_id)),
# khong regex so may rieng, khong heuristic bo duoi so; doi ten cot raw -> core viet tay (doc lap core_93)
_ckc = inspect.getsource(bc._check_claim)
check("qc: --check chu = core so voi clean_text(raw), khong con CLAIM_PHONE_RX / CLAIM_EMAIL_RX / CLAIM_CUT_TAIL_RX",
      not hasattr(bc, "CLAIM_PHONE_RX") and not hasattr(bc, "CLAIM_EMAIL_RX") and not hasattr(bc, "CLAIM_CUT_TAIL_RX")
      and "x.v IS DISTINCT FROM {s}.clean_text(x.rv)" in _ckc and "_CLAIM_TEXT_RENAME" in _ckc
      and "LEFT JOIN r ON r.s = c.source AND r.id = c.src_id::text" in _ckc
      and sorted(set(bc._CLAIM_TEXT_RENAME.values()) | {c for *_x, tx in bc._CLAIM_RAW for c in tx
                                                         if c not in bc._CLAIM_TEXT_RENAME}) == sorted(bc.CLAIM_TEXT_COLS))
# B03e1: ton cuoi ky
_stk = re.sub(r"\s+", " ", _code_of("core_70_stock.sql"))
_stk_all = re.sub(r"\s+", " ", open(os.path.join(bc.SQL_DIR, "core_70_stock.sql"), encoding="utf-8").read().lower())
check("stock: 4 nguon, moi nhanh loc bang bien psql",
      bc.STOCK_SOURCE == {"warehouse": "t_stock_closing_report_closing_qty", "line": "t_line_stock_report_closing",
                          "supplier": "t_supplier_stock_report_closing",
                          "maintenance": "t_maintenance_stock_closing_report_closing_qty"}
      and all(re.search(r"from public\.%s k (left join dm on [^()]*? )?where :stock_filter" % t, _stk)
              for t in bc.STOCK_SOURCE.values())
      and _stk.count("where :stock_filter") == 4 and _stk.count("union all") == 3)
# B09c2b2: kho + bao tri lay ma danh muc qua material_id (CTE dm, cung luat doi_chieu_ky._DM_MA / core_75), line +
# gia cong giu chuoi raw; STOCK_DM_SCOPES (--check) phai bang danh sach nhanh o core_70
_dmj = "left join dm on dm.i_material_id = k.material_id and dm.i_factory_code = :'factory'"
check("stock: STOCK_DM_SCOPES = kho + bao tri, dung %d nhanh noi dm, line/gia cong giu k.material_code"
      % _stk.count(_dmj),
      bc.STOCK_DM_SCOPES == ("warehouse", "maintenance") and _stk.count(_dmj) == len(bc.STOCK_DM_SCOPES)
      and "'warehouse'::text as scope, k.month, k.material_id, coalesce(dm.code, 'id:' || k.material_id, '-') "
          "as material_code" in _stk
      and "'maintenance'::text, k.month, k.material_id, coalesce(dm.code, 'id:' || k.material_id, '-')," in _stk
      and "'supplier'::text, k.month, k.material_id, k.material_code," in _stk
      and bc.STOCK_DM_CODE % "x" == "coalesce(dm.ma, 'id:' || x, '-')"
      and "upper(" not in _stk.split("with dm as (", 1)[1].split("), wh as (", 1)[0]
      and "count(distinct i_code) filter (where i_state <> 'deleted') = 1" in _stk)
check("stock: --check dem khoa / tinh lai nhom kho + bao tri theo ma danh muc (_DM_MA qua _stock_dm_join)",
      "STOCK_DM_SCOPES" in bc._raw_stock_sql.__code__.co_names
      and "STOCK_DM_SCOPES" in bc._stock_keys_sql.__code__.co_names
      and "_stock_dm_join" in bc._stock_keys_sql.__code__.co_names
      and "_DM_MA" in inspect.getsource(bc._stock_dm_join))
check("stock: noi dung cot tung scope (stock/line/supplier/stock)",
      "'warehouse'::text as scope" in _stk and "k.stock as location" in _stk
      and bc.STOCK_LOCATION == {"warehouse": "stock", "line": "line", "supplier": "supplier", "maintenance": "stock"}
      and re.search(r"'line'::text, k\.month, k\.material_id, k\.material_code, k\.material_desc, k\.line,", _stk)
      and re.search(r"'supplier'::text, .*?, k\.supplier, upper\(trim\(coalesce\(k\.unit_id", _stk)
      and re.search(r"'maintenance'::text, .*?, k\.stock, upper\(trim\(coalesce\(k\.unit_id", _stk))
# Don vi trong khoa: bo ra thi cong kg voi cai (DJVN 504 nhom co hai don vi). Chi gom cach viet
# (upper/trim), khong gop don vi khac nhau (chu san pham 21/09)
check("stock: khoa gom co don vi da chuan hoa cach viet o ca 4 nhanh",
      "group by scope, month, material_code, location, unit )" in _stk
      # 4 nhanh + khoa khu trung gia cong (B03z)
      and _stk.count("upper(trim(coalesce(k.unit_id, '')))") == 5
      and "upper(trim(coalesce(k.unit_id, ''))) as unit" in _stk)
# Don vi rong o ton line (B03y, chu san pham 21/09): danh muc -> don vi DUY NHAT cua vat tu tren cac
# dong line khac -> rong; ca hai deu noi qua bang da gom theo ma
check("stock: suy don vi line tu don vi duy nhat cua vat tu",
      bc.STOCK_UNIT_FILL_SCOPES == ("line",)
      and "where scope = 'line' and unit <> '' group by material_code having count(distinct unit) = 1" in _stk
      and "coalesce(cu.unit, lu.unit, k.unit) as unit" in _stk
      and "(cu.unit is not null or lu.unit is not null) as unit_filled" in _stk
      and "bool_or(unit_filled) as unit_filled" in _stk)
# Danh muc: khoa ngoai (i_main_unit, main_i_factory_code) -> t_md_uom; khong dung bang ID t_md_unit_id;
# bo DELETED (giu HIDDEN); gom theo i_code, chi ma co MOT don vi
check("stock: buoc danh muc noi dung khoa ngoai t_md_uom, gom theo ma",
      "from public.t_md_material_master m join public.t_md_uom u on u.i_uom_id = m.i_main_unit "
      "and u.i_factory_code = m.main_i_factory_code" in _stk
      # B03z: uom DELETED cung bo (ca s8g cua stock_hong)
      and "where m.i_state <> 'deleted' and u.i_state <> 'deleted' and trim(u.i_code) <> '' group by m.i_code "
          "having count(distinct upper(trim(u.i_code))) = 1" in _stk
      and "min(upper(trim(u.i_code))) as unit" in _stk
      and "t_md_unit_id" not in _stk and "i_unit_id_id" not in _stk and "hidden" not in _stk)
# B03e2i: _check_move goi thieu nha may thi dem t_label trung (loc i_factory_code) lang le ra 0 -> factory bat buoc;
# moi cho goi trong build_core deu truyen du bon doi so
_cm = inspect.signature(bc._check_move).parameters["factory"]
_cm_calls = re.findall(r"_check_move\(([^)]*)\)", inspect.getsource(bc).split("def _check_move", 1)[0]
                       + inspect.getsource(bc).split("def _check_move", 1)[1].split("\n", 1)[1])
check("move: _check_move bat buoc factory (khong mac dinh) %s / goi %s" % (_cm.default, _cm_calls),
      _cm.default is inspect.Parameter.empty and _cm_calls and all(len(c.split(",")) == 4 for c in _cm_calls))
# B05e: cung ly do voi _check_move — _check_claim / _check_workforce loc raw theo nha may; goi thieu factory thi
# phep tinh lai doc lap lay "" -> so raw lech hoac lang le ra 0
_bc_src = inspect.getsource(bc)
for _fn, _nargs in (("_check_claim", 4), ("_check_workforce", 5)):
    _p = inspect.signature(getattr(bc, _fn)).parameters["factory"]
    _head, _body = _bc_src.split("def %s(" % _fn, 1)
    _calls = re.findall(r"%s\(([^)]*)\)" % _fn, _head + _body.split("\n", 1)[1])
    check("B05e: %s bat buoc factory (khong mac dinh) %s / goi %s" % (_fn, _p.default, _calls),
          _p.default is inspect.Parameter.empty and _calls
          and all(len(c.split(",")) == _nargs and c.split(",")[-1].strip() == "factory" for c in _calls))
# B03e2i: log canh bao dong thieu ngay/so luong cua _check_move khong qua 120 ky tu moi dong
check("move: dong ma _check_move <= 120 ky tu %s"
      % [ln for ln in inspect.getsource(bc._check_move).splitlines() if len(ln) > 120 and "B03e2e" in ln],
      not [ln for ln in inspect.getsource(bc._check_move).splitlines() if len(ln) > 120 and "B03e2e" in ln])
# B03z: mot cach viet "khong DELETED" (`<>`, i_state NULL cung bo) o ca core_70 lan --check; IS DISTINCT FROM
# giu dong NULL -> hai ben lech nhau ma khong ai thay
_chk_src = inspect.getsource(bc._raw_stock_sql) + inspect.getsource(bc._stock_keys_sql)
check("stock: khong con IS DISTINCT FROM 'DELETED' trong suy don vi (core_70 + --check)",
      "is distinct from 'deleted'" not in _stk_all and "IS DISTINCT FROM 'DELETED'" not in _chk_src
      and "uo.i_state <> 'DELETED'" in inspect.getsource(bc._raw_stock_sql)
      and "uo.i_state NOT IN ('DELETED')" in inspect.getsource(bc._stock_keys_sql))
# Phep tinh lai doc lap cua --check khong duoc muon SQL/bo loc cua lan dung (neu khong thi lech cung nhau)
_kc = bc._stock_keys_sql.__code__
check("stock: --check doc lap khong dung stock_filter / khoa khu trung / core_70 %s" % (_kc.co_names,),
      not {"stock_filter", "STOCK_SUPPLIER_DEDUP_KEY", "STOCK_FILTER", "STATE_LIVE", "load_sql", "_raw_stock_sql",
           "SQL_DIR"} & set(_kc.co_names)
      and not any("row_number" in c for c in _kc.co_consts if isinstance(c, str) and c != bc._stock_keys_sql.__doc__))
_pc = bc._check_po_go_live.__code__
check("go-live: kiem PO doc lap khong dung fact_filter / SCAN_FILTER / ANY(ARRAY) %s" % (_pc.co_names,),
      not {"fact_filter", "_fact_go_live", "go_live_cond", "PO_FILTER", "SCAN_FILTER", "STATE_LIVE"} & set(_pc.co_names)
      and not any("ANY" in c for c in _pc.co_consts if isinstance(c, str) and c != bc._check_po_go_live.__doc__))
# Nhan kho khong the trung trong mot nha may: giu dong id nho nhat moi (thang, nhan); dong khong nhan giu het
check("stock: khu nhan trung o kho, loc truoc khu sau",
      bc.STOCK_LABEL_SCOPES == ("warehouse",)
      and "row_number() over (partition by k.month, trim(k.label_no) order by k.stock_closing_report_closing_qty_id) "
          "as rn from public.t_stock_closing_report_closing_qty k where :stock_filter" in _stk
      and "from wh k left join dm on dm.i_material_id = k.material_id and dm.i_factory_code = :'factory' "
          "where k.rn = 1 or nullif(trim(k.label_no), '') is null" in _stk)
# Gia cong: moi khoa giu dong ghi SAU CUNG; loc truoc khu sau; --check viet lai cung khoa
check("stock: khu trung gia cong, giu dong ghi sau cung",
      "partition by k.month, k.material_code, k.supplier, k.production_supplier, coalesce(trim(k.lot_no), ''), "
      "upper(trim(coalesce(k.unit_id, ''))) order by k.i_dte_log_i desc, k.supplier_stock_report_closing_id desc) as rn "
      "from public.t_supplier_stock_report_closing k where :stock_filter" in _stk
      and "from sp k where k.rn = 1" in _stk
      # B03z: lo/don vi NULL va '' la mot (cot unit cua core da gom '' tu truoc)
      and bc.STOCK_SUPPLIER_DEDUP_KEY == ("k.month", "k.material_code", "k.supplier", "k.production_supplier",
                                          "coalesce(trim(k.lot_no), '')", "upper(trim(coalesce(k.unit_id, '')))")
      and bc.STOCK_DEDUP_SCOPES == ("warehouse", "supplier"))
# Moc go-live: mot hang so, di vao SQL qua stock_filter(nha may), --check dung cung ham
check("stock: moc go-live DJVN 2026-06, TMS khong moc",
      bc.GO_LIVE_MONTH == {"DJVN1": "2026-06"} and bc.stock_filter("FAC01") == bc.STOCK_FILTER
      and bc.stock_filter("DJVN1") == bc.STOCK_FILTER + " AND (k.month IS NULL OR NOT (k.month ~ '%s' AND k.month "
                                                         "< '2026-06'))" % bc.MONTH_RX)
_gl0 = dict(bc.GO_LIVE_MONTH)
# 202606 (so, khong phai chuoi): B03z stock_filter di qua go_live_date -> CoreError nhu fact, khong TypeError
for bad in ("2026-6", "2026-06'; DROP SCHEMA public; --", "", "2026-13", 202606):
    bc.GO_LIVE_MONTH["DJVN1"] = bad
    try:
        got = bc.stock_filter("DJVN1")
        check("stock_filter moc sai %r phai tu choi (hoac bo qua neu rong): %r" % (bad, got), bad == "" and got == bc.STOCK_FILTER)
    except bc.CoreError:
        check("stock_filter moc sai %r -> CoreError" % bad, bad != "")
bc.GO_LIVE_MONTH.clear()
bc.GO_LIVE_MONTH.update(_gl0)
# B03x: moc go-live cho moi fact su kien. TMS: bo loc Y NHU CU (khong moc); DJVN: bo loc cu + moc theo
# ngay cua chinh dong, ngay NULL di qua; bieu thuc ngay phai trung cot `date` trong SQL.
_BASE = {"fact_production_order": bc.PO_FILTER, "fact_production_scan": bc.SCAN_FILTER,
         "fact_defect": bc.DEFECT_FILTER, "fact_loss_time": bc.LOSS_FILTER, "fact_work_calendar": bc.CAL_FILTER,
         "fact_inspection": bc.INSP_FILTER, "fact_user_action": bc.UA_FILTER, "fact_maintenance": bc.PM_FILTER,
         "fact_line_workforce": bc.WF_FILTER, "fact_serial_verification": bc.SV_FILTER,
         "fact_scan_all_process": bc.SCAN_ALL_FILTER,
         "fact_shift_workforce": bc.WF_FILTER}  # LEAD-44: + fact_scan_all_process (10 -> 11); KHOAN-412: + fact_shift_workforce (-> 12)
# B10b-0c: + fact_serial_verification (fact moi, 9 -> 10)
_sv = re.sub(r"\s+", " ", _code_of("core_96_serial_verification.sql"))
_sa = re.sub(r"\s+", " ", _code_of("core_21_scan_all.sql"))
_DATE = {"fact_production_order": "o.i_plan_date::date", "fact_production_scan": "s.i_scan_date::date",
         "fact_defect": "coalesce(d.defect_date::date, d.defect_time::date)", "fact_loss_time": "l.loss_date::date",
         "fact_work_calendar": "c.work_date::date", "fact_inspection": "(i.inspection_time + interval '7 hours')::date",
         "fact_user_action": "u.i_action_date::date", "fact_maintenance": "nullif(trim(p.actual_pm_date), '')::date",
         "fact_line_workforce": "w.i_work_date::date", "fact_shift_workforce": "w.i_work_date::date",
         "fact_serial_verification": "(v.i_dte_log_i + interval '7 hours')::date",
         "fact_scan_all_process": "(s.i_scan_time + interval '7 hours')::date"}
check("go-live: du 12 fact, bieu thuc ngay da chot", bc.FACT_DATE == _DATE and set(_BASE) == set(bc.FACT_DATE))
_sql_of = {"fact_production_order": _prod, "fact_production_scan": _prod, "fact_defect": _def,
           "fact_loss_time": _loss, "fact_work_calendar": _cal, "fact_inspection": _insp, "fact_user_action": _ua,
           "fact_maintenance": _pm, "fact_line_workforce": _wf, "fact_serial_verification": _sv,
           "fact_scan_all_process": _sa, "fact_shift_workforce": _wf_all}
for _t, _e in _DATE.items():
    _col = "plan_date" if _t == "fact_production_order" else "work_date" if _t == "fact_shift_workforce" else "date"  # KHOAN-412: cot ngay cua fact_shift_workforce ten work_date
    # LEAD-44: fact_scan_all_process giu moc thoi gian day du trong cot scan_time_vn; FACT_DATE chi ep ::date
    # khi so moc go-live, nen bieu thuc trong SQL la ban chua ep ngay cua cung mot bieu thuc.
    _e_sql = "(s.i_scan_time + interval '7 hours')" if _t == "fact_scan_all_process" else _e
    _col_sql = "scan_time_vn" if _t == "fact_scan_all_process" else _col
    check("go-live: %s cat theo dung bieu thuc cot %s trong SQL" % (_t, _col), ("%s as %s" % (_e_sql, _col_sql)) in _sql_of[_t])
    check("go-live: TMS %s giu bo loc cu" % _t, bc.fact_filter(_t, "FAC01") == _BASE[_t])
    _dj = bc.fact_filter(_t, "DJVN1")
    _mark = "(%s IS NULL OR %s >= DATE '2026-06-01'" % (_e, _e)
    check("go-live: DJVN %s = bo loc cu + moc, NULL di qua: %s" % (_t, _dj), _dj.startswith(_BASE[_t] + " AND " + _mark))
    if _t != "fact_production_order":
        check("go-live: DJVN %s chi co moc" % _t, _dj == _BASE[_t] + " AND " + _mark + ")")
_po = bc.fact_filter("fact_production_order", "DJVN1")
check("go-live: PO giu neu co quet hop le tu moc (phuong an B) %s" % _po,
      _po == bc.PO_FILTER + " AND (o.i_plan_date::date IS NULL OR o.i_plan_date::date >= DATE '2026-06-01' OR "
      "o.i_prod_order_id = ANY (ARRAY(SELECT DISTINCT s.i_prod_order_id FROM public.t_production_scan s WHERE "
      "s.i_prod_order_id IS NOT NULL AND s.i_prod_order_factory_code = 'DJVN1' AND " + bc.SCAN_FILTER
      + " AND s.i_scan_date::date >= DATE '2026-06-01')))")
check("go-live: go_live_cond khong moc -> rong", bc.go_live_cond("FAC01", "x.d") == ""
      and bc.go_live_cond("DJVN1", "x.d") == "(x.d IS NULL OR x.d >= DATE '2026-06-01')")
try:
    bc.fact_filter("fact_stock_month", "DJVN1")
    check("go-live: fact_filter bang la phai CoreError", False)
except bc.CoreError:
    pass
for bad in ("2026-6", "2026-06'; DROP SCHEMA public; --", "2026-13", "2026-06-01", 202606):
    bc.GO_LIVE_MONTH["DJVN1"] = bad
    for _t in bc.FACT_DATE:
        try:
            got = bc.fact_filter(_t, "DJVN1")
            check("fact_filter moc sai %r phai CoreError: %r" % (bad, got), False)
        except bc.CoreError:
            pass
    check("TMS khong bi moc sai cua DJVN keo theo", bc.fact_filter("fact_production_scan", "FAC01") == bc.SCAN_FILTER)
bc.GO_LIVE_MONTH.clear()
bc.GO_LIVE_MONTH.update(_gl0)
# Bo loc doc bien LUC GOI (test (i7) fact_hong xoa PO_FILTER... de ep loi cu phap)
_keep = bc.LOSS_FILTER
bc.LOSS_FILTER = ""
check("fact_filter doc bien luc goi", bc.fact_filter("fact_loss_time", "FAC01") == "")
bc.LOSS_FILTER = _keep
# --check dung cung DateStyle voi lan dung (::date tren chuoi raw trong bo loc)
_seen = []
_psql0 = lr.psql
_kw = []
lr.psql = lambda sql, db=None, **kw: _seen.append(sql) or _kw.append(kw) or ["1"]
try:
    bc._psql("SELECT 1", "raw_djvn_20260920")
finally:
    lr.psql = _psql0
check("--check dat DateStyle ISO, YMD %s" % _seen, len(_seen) == 1 and "SET DateStyle = 'ISO, YMD';" in _seen[0])
# B05s: duong -c cua --check cung co han phia client (khong treo job dem)
check("--check duong -c truyen han client %s" % _kw, _kw == [{"timeout": bc.CHECK_CLIENT_TIMEOUT}])
# B05s: bien psql (stdin noi suy, -c khong) -> di -c; ep kieu ::, ':=' cua DO, gio '12:30' khong bi bat
for _sql, _want in (("SELECT :x", True), ("SELECT :'x'", True), ('SELECT :"x"', True), ("SELECT :{?x}", True),
                    ("SELECT ':abc'", True),  # bat thua trong chuoi: chi ton mot tien trinh, ket qua van dung
                    ("SELECT 1::bigint, 'a'::text", False), ("DO $$DECLARE x int; BEGIN x := 1; END$$", False),
                    ("SELECT '12:30'::time", False), ("SELECT x::\"char\"", False), ("SELECT 1", False)):
    check("PSQL_VAR_RX %r -> %s" % (_sql, _want), bool(bc.PSQL_VAR_RX.search(_sql)) is _want)
# B05s tester: ca pha PSQL_VAR_RX. True = di -c (bat thua chap nhan: chu thich/dollar-quote/chuoi psql khong noi
# suy); False = di phien stdin, chi dung khi psql cung KHONG noi suy (sau ':' la so / ':' / '=' / het chuoi).
for _sql, _want in (("SELECT 1 -- :x", True), ("SELECT 1 /* :x */", True), ("SELECT $$ :x $$", True),
                    ("SELECT $t$ :'x' $t$", True), ("SELECT (ARRAY[1,2,3])[1:2]", False),
                    ("SELECT (ARRAY[1,2,3])[:2]", False), ("SELECT (ARRAY[1,2,3])[2:]", False),
                    ("SELECT a[1:n] FROM t", True), ("SELECT a[:n] FROM t", True),
                    ("SELECT 'a':: text", False), ("SELECT 'a' ::text", False),
                    ("SELECT '{\"a\":1}'::jsonb", False), ("SELECT '{\"a\":\"b\"}'::jsonb", True),
                    ("SELECT '{\"a\": \"b\"}'::jsonb", False), ("SELECT to_char(now(), 'HH24:MI')", True),
                    ("", False), (":", False), ("SELECT 1:", False), ("SELECT :_x", True),
                    ("SELECT :{x}", False), ("SELECT :{?x}", True), ("SELECT :\u0111", False),
                    ("SELECT '\ud55c:\uad6d'", False), ("SELECT 'H\u00e0 N\u1ed9i:x'", True),
                    ("SELECT x FROM t WHERE y := 1", False), ("SELECT 1\n:x", True)):
    check("B05s tester PSQL_VAR_RX %r -> %s" % (_sql, _want), bool(bc.PSQL_VAR_RX.search(_sql)) is _want)
check("stock: closing_qty (khong current_qty), numeric, dem src_rows",
      "sum(closing_qty) as closing_qty" in _stk and "count(*) as src_rows" in _stk
      and _stk.count("k.closing_qty::numeric") == 4 and "k.closing_qty::numeric as closing_qty" in _stk
      and "current_qty" not in _stk)
check("stock: is_latest theo tung scope",
      "(month_start = max(month_start) over (partition by scope)) as is_latest" in _stk)
check("stock: thang kiem regex truoc ::date, chuoi sai -> loi",
      "case when month ~ '^[0-9]{4}-(0[1-9]|1[0-2])$' then (month || '-01')::date" in _stk
      and "else ('thang-sai:' || month)::date end as month_start" in _stk)
# Danh muc vat tu/doi tac trung ma lam phinh dong (TMS kho 156.456 -> 167.166)
# -> chi noi bang da gom theo ma (cu, lu); JOIN duy nhat voi danh muc nam TRONG cu (truoc GROUP BY).
# B09c2b2: them dm (danh muc da gom theo i_material_id, moi id mot dong) noi o nhanh kho + bao tri -> khong nhan dong
check("stock: khong join thang danh muc, chi noi cu/lu (da gom theo ma) va dm (da gom theo i_material_id)",
      re.findall(r"\bjoin\b", _stk) == ["join"] * 5 and _stk.count("left join dm on") == 2
      and "from public.t_md_material_master group by i_material_id, i_factory_code )" in _stk
      and "left join cu on k.scope = 'line' and k.unit = '' and cu.material_code = k.material_code" in _stk
      and "left join lu on k.scope = 'line' and k.unit = '' and lu.material_code = k.material_code" in _stk
      and _stk.count("t_md_material_master") == 2 and _stk.count("join public.") == 1
      and "dim_material" not in _stk and "t_partner_code" not in _stk)
# lot_no / i_dte_log_i chi duoc dung lam khoa/thu tu khu trung gia cong (dung mot lan moi cot), khong ra cot.
# Cot dau ra da kiem bang information_schema o phan Docker.
check("stock: khong lay bin/zone/nguoi ghi; lot/gio ghi chi trong khoa khu trung gia cong",
      not re.search(r"\bbin\b|\bzone\b|i_usr_log|i_dte_log_u", _stk)
      and len(re.findall(r"lot_no", _stk)) == 1 and len(re.findall(r"i_dte_log_i", _stk)) == 1)
check("stock: SQL ghi ro khong cong khac scope", "khong duoc cong khac scope" in _stk_all)
check("stock: NOT NULL/kieu cot",
      bc.FACT_NOT_NULL["fact_stock_month"] == ("scope", "month_start", "material_code", "unit", "unit_filled",
                                               "closing_qty", "src_rows", "is_latest")
      and bc.EXPECTED_TYPES["fact_stock_month.closing_qty"] == {"numeric"}
      and bc.EXPECTED_TYPES["fact_stock_month.month_start"] == {"date"}
      and bc.EXPECTED_TYPES["fact_stock_month.is_latest"] == {"boolean"}
      and bc.EXPECTED_TYPES["fact_stock_month.unit_filled"] == {"boolean"})
for a, b, want in (("1.5", "1.5000001", False), ("1.5", "1.500002", True), ("NaN", "NaN", False),
                   ("NaN", "1", True), ("Infinity", "Infinity", False), ("<NULL>", "0", True), ("0", "0", False)):
    check("_qty_differs(%r, %r) -> %s" % (a, b, want), bc._qty_differs(a, b) == want)
# B03e2a: nhap/xuat theo nhan
_mv = re.sub(r"\s+", " ", _code_of("core_80_move.sql"))
# B03e2b: nhap thieu so luong lay ngay tu sm (UTC + 7 gio), xuat thieu ngay lay ngay VN cua luc ghi
_GR_DX = ("CASE WHEN r.i_good_receipt_qty IS NULL AND sm.stock_movement_id IS NOT NULL AND sm.gr_qty IS NOT NULL "
          "THEN (sm.gr_date + interval '7 hours')::date ELSE r.i_good_receipt_date::date END")
_GI_DX = "coalesce(g.i_good_issue_date::date, (g.i_dte_log_i + interval '7 hours')::date)"
# B04k: nhap SX RETURN tu bang lich su, gio UTC + 7 ra ngay VN
_RT_DX = "(h.process_time + interval '7 hours')::date"
# B09c2b6: moi nhanh them dieu kien bo nhan / dot in DELETED (build_core.label_live) o cuoi phan khong moc
_RT_BASE = ("h.i_state <> 'DELETED' AND h.operation_type IN ('D026012', 'D026013') AND h.i_gr_plan_id IS NOT NULL"
            " AND " + bc.label_live("h"))
_GR_BASE = "r.i_state <> 'DELETED' AND " + bc.label_live("r")
_GI_BASE = "g.i_state <> 'DELETED' AND " + bc.label_live("g")
check("move: 3 nguon, bi danh, khoa, ngay da chot",
      bc.MOVE_TABLE == "fact_stock_move" and bc.MOVE_TABLE in bc.FACT_TABLES
      and bc.MOVE_SOURCE == {"GR": ("t_good_receipt_result", "r", "gr_result_id", _GR_DX),
                             "GI": ("t_good_issue_result", "g", "gi_result_id", _GI_DX),
                             "RT": ("t_stock_movement_adjustment_history", "h", "stock_mov_adj_his_id", _RT_DX)}
      and bc.MOVE_TYPES == {"GR": ("purchase", "production"), "GI": ("shipping", "production"),
                            "RT": ("purchase", "production")}
      and bc.MOVE_RT_OPS == ("D026012", "D026013") and bc.MOVE_RT_CANCEL == "D026013")
check("move_filter RT: chi RETURN/CANCEL RETURN co phieu, TMS khong moc, DJVN moc theo ngay VN cua process_time",
      bc.move_filter("RT", "FAC01") == _RT_BASE
      and bc.move_filter("RT", "DJVN1") == _RT_BASE + " AND (%s IS NULL OR %s >= DATE '2026-06-01')" % (_RT_DX, _RT_DX)
      and bc._move_from("RT", "DJVN1") == 'public."t_stock_movement_adjustment_history" h')
check("move_filter TMS chi bo DELETED (+ nhan chet)", bc.move_filter("GR", "FAC01") == _GR_BASE
      and bc.move_filter("GI", "FAC01") == _GI_BASE)
check("move_filter DJVN = bo DELETED + moc theo ngay cua chinh dong, NULL di qua",
      bc.move_filter("GR", "DJVN1") == _GR_BASE + " AND (%s IS NULL OR %s >= DATE '2026-06-01')"
      % (_GR_DX, _GR_DX)
      and bc.move_filter("GI", "DJVN1") == _GI_BASE + " AND (%s IS NULL OR %s >= DATE '2026-06-01')"
      % (_GI_DX, _GI_DX))
# B03e2b: FROM cua nhanh nhap noi sm GIONG core_80 (cung onhand_filter, rn = 1, nhan + nha may); xuat khong noi
check("move: _move_from nhap noi sm qua onhand_filter, xuat khong",
      bc._move_from("GI", "DJVN1") == 'public."t_good_issue_result" g'
      and "FROM public.t_stock_movement s WHERE %s) sm ON sm.label_id = r.label_id AND sm.label_factory_code = "
          "r.label_factory_code AND sm.rn = 1" % bc.onhand_filter("DJVN1") in bc._move_from("GR", "DJVN1")
      and "row_number() OVER (PARTITION BY s.label_id ORDER BY s.stock_movement_id) AS rn" in bc._move_from("GR", "FAC01"))
for _k in ("XX", "gr", None):
    try:
        bc.move_filter(_k, "FAC01")
        check("move_filter kind la %r phai CoreError" % (_k,), False)
    except bc.CoreError:
        pass
bc.GO_LIVE_MONTH["DJVN1"] = "2026-6"
try:
    bc.move_filter("GR", "DJVN1")
    check("move_filter moc sai phai CoreError", False)
except bc.CoreError:
    pass
bc.GO_LIVE_MONTH.clear()
bc.GO_LIVE_MONTH.update(_gl0)
check("move: moi nhanh loc bang bien psql, ngay trung MOVE_SOURCE",
      "on tl.label_id = r.label_id and tl.i_factory_code = r.label_factory_code where :gr_filter )" in _mv
      and "where :gi_filter union all" in _mv and "where :rt_filter;" in _mv
      and _mv.count(":gr_filter") == 1 and _mv.count(":gi_filter") == 1 and _mv.count(":rt_filter") == 1
      and _GR_DX.lower() + " as mv_date," in _mv and "r.mv_date as date," in _mv and _GI_DX.lower() + "," in _mv
      and _RT_DX.lower() + "," in _mv and _mv.count("union all") == 2)
# B04k: RT giu dau (khong abs), khong khu nhan, nguon so luong rieng, so nhan tu t_label
_mv_rt = _mv.split("union all")[2]
check("move: nhanh RT giu dau qty, khong khu nhan, qty_source adj_history",
      "h.stock_qty_change::numeric, 'adj_history'::text," in _mv_rt and "abs(" not in _mv_rt
      and "row_number" not in _mv_rt and "distinct" not in _mv_rt and "tl.label_no," in _mv_rt
      and "on tl.label_id = h.label_id and tl.i_factory_code = h.label_factory_code" in _mv_rt
      and "p.gr_type," in _mv_rt and "p.gr_no," in _mv_rt
      and "from public.t_stock_movement_adjustment_history h" in _mv_rt)
# B03e2b: sm = t_stock_movement qua CUNG onhand_filter voi core_90, khu nhan (id nho nhat) sau loc, noi rn = 1 theo
# nhan + nha may; ngay/so luong/so nhan cung MOT dieu kien thay the; qty_source o ca hai nhanh
check("move: sm loc truoc khu sau, noi theo nhan + nha may",
      "with sm as ( select s.stock_movement_id, s.label_id, s.label_factory_code, s.gr_date, s.gr_qty, row_number() "
      "over (partition by s.label_id order by s.stock_movement_id) as rn from public.t_stock_movement s where "
      ":onhand_filter )" in _mv
      and "left join sm on sm.label_id = r.label_id and sm.label_factory_code = r.label_factory_code and sm.rn = 1"
      in _mv and _mv.count(":onhand_filter") == 1)
check("move: thieu so luong -> ngay/qty/so nhan tu sm + t_label, qty_source",
      _mv.count("case when r.i_good_receipt_qty is null and sm.stock_movement_id is not null and sm.gr_qty is not null "
                "then") == 3
      and "then sm.gr_qty::numeric else r.i_good_receipt_qty::numeric end as mv_qty," in _mv
      and "then tl.label_no else r.label_no end as mv_label_no," in _mv
      and "case when r.i_good_receipt_qty is not null then 'result' when sm.stock_movement_id is not null and "
          "sm.gr_qty is not null then 'stock_movement' end::text as qty_source," in _mv
      and "r.mv_qty as qty, r.qty_source," in _mv and "r.mv_label_no as label_no," in _mv
      and "g.gi_qty::numeric, case when g.gi_qty is not null then 'result' end::text," in _mv)
# Nhan nhap khong trung: loc (CTE co :gr_filter) TRUOC, khu SAU; nhan NULL khong khu
check("move: khu nhan nhap trung sau khi loc, giu id nho nhat",
      "row_number() over (partition by r.label_id order by r.gr_result_id) as rn from public.t_good_receipt_result r "
      "left join sm" in _mv and "where r.rn = 1 or r.label_id is null union all" in _mv
      and "label_id" not in _mv.split("union all")[1])
check("move: qty numeric o ca hai nhanh, move_type theo bang con",
      "then sm.gr_qty::numeric else r.i_good_receipt_qty::numeric end" in _mv and "g.gi_qty::numeric," in _mv
      and "when pu.i_gr_plan_id is not null then 'purchase' when pg.i_gr_plan_id is not null then 'production' end" in _mv
      and "when sh.i_gi_plan_id is not null then 'shipping' when pg.i_gi_plan_id is not null then 'production' end" in _mv
      and _mv.count("when pu.i_gr_plan_id is not null then 'purchase' when pg.i_gr_plan_id is not null then 'production' "
                    "end") == 2)
check("move: vat tu noi theo id bigint (khong i_material_id), don vi qua t_md_uom nhu buoc cu",
      _mv.count("on m.i_material_master_id = p.material_id and m.i_factory_code = p.material_factory_code") == 3
      and "i_material_id" not in _mv
      and _mv.count("on u.i_uom_id = m.i_main_unit and u.i_factory_code = m.main_i_factory_code "
                    "and u.i_state <> 'deleted'") == 3
      and _mv.count("nullif(upper(trim(u.i_code)), '')") == 3)
check("move: khong lay gia/ty gia/duyet/html/ghi chu/nguoi ghi",
      not re.search(r"exchangerate|\bcurrency\b|i_exchange_rate|i_nat_currency|approval|html_content|remark|i_usr_log|"
                    r"i_unit_price|i_person_in_charge", _mv))
check("move: NOT NULL vat tu/move_type, KHONG date/qty (dong nhap thieu ngay la that, cho B03e2b)",
      bc.FACT_NOT_NULL["fact_stock_move"] == ("src_id", "kind", "move_type", "material_code")
      and bc.EXPECTED_TYPES["fact_stock_move.qty"] == {"numeric"}
      and bc.EXPECTED_TYPES["fact_stock_move.date"] == {"date"}
      and bc.EXPECTED_TYPES["fact_stock_move.qty_source"] == {"text"})
_mc = bc._move_keys_sql.__code__
check("move: --check doc lap khong dung move_filter / moc chung / STATE_LIVE / core_80 %s" % (_mc.co_names,),
      not {"move_filter", "go_live_cond", "_fact_go_live", "fact_filter", "STATE_LIVE", "load_sql", "SQL_DIR",
           "_move_raw_count_sql", "_move_from", "onhand_filter", "MOVE_SOURCE"} & set(_mc.co_names)
      and not any("row_number" in c for c in _mc.co_consts if isinstance(c, str) and c != bc._move_keys_sql.__doc__))
_seen = []
lr.psql = lambda sql, db=None, **kw: _seen.append(sql) or ["n|0|0"]
try:
    bc._psql(bc._move_keys_sql("DJVN1"), "raw_djvn_20260920")
finally:
    lr.psql = _psql0
check("move: --check doc lap co moc DJVN, loc DELETED truoc ::date",
      "WHERE x.dt IS NULL OR x.dt >= DATE '2026-06-01'" in _seen[0]
      # B09c2b6: + anti-join nhan / dot in DELETED (dlab) viet tay
      and "WHERE i_state NOT IN ('DELETED') AND NOT EXISTS (SELECT 1 FROM dlab WHERE dlab.lab = z.label_id AND "
          "dlab.lf = z.label_factory_code)), gr1 AS MATERIALIZED" in _seen[0]
      and "x.dt >=" not in bc._move_keys_sql("FAC01"))
# B03e2f: phep doc lap chi thay the khi sm co so luong (nhu core_80) va so ca label_no
check("move: --check doc lap thay the khi sm.gr_qty co so, so label_no",
      "gr0.q IS NULL AND sm.id IS NOT NULL AND sm.gq IS NOT NULL" in _seen[0]
      and "kind, src_id, material_code, move_type, round(qty, 6) AS q, date AS dt, qty_source AS qs, label_no AS lab"
          in _seen[0])
# B04k: nhanh RT cua phep doc lap viet tay ma thao tac, ngay VN bang AT TIME ZONE, co moc DJVN
check("move: --check doc lap co nhanh RT viet tay",
      "FROM public.t_stock_movement_adjustment_history z WHERE i_state NOT IN ('DELETED') AND operation_type IN "
      "('D026012', 'D026013') AND i_gr_plan_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dlab" in _seen[0]
      and "(rt0.pt AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Ho_Chi_Minh')::date" in _seen[0]
      and "UNION ALL SELECT 'RT'::text, rt.id," in _seen[0] and _seen[0].count("x.dt >= DATE '2026-06-01'") == 3)
# B03e3: ton theo nhan (anh chup t_stock_movement)
_oh = re.sub(r"\s+", " ", _code_of("core_90_onhand.sql"))
check("onhand: nguon, bang, ma trang thai",
      bc.ONHAND_TABLE == "fact_stock_onhand" and bc.ONHAND_TABLE in bc.FACT_TABLES
      and bc.ONHAND_SOURCE == ("t_stock_movement", "s", "stock_movement_id")
      and bc.ONHAND_STATUS == {"D025001": "NORMAL", "D025002": "BLOCKED"} and bc.ONHAND_BLOCKED == "D025002")
# Anh chup ton hom nay: KHONG cat moc go-live o ca hai nha may (nhan nhap truoc moc con ton la hang that)
check("onhand_filter chi bo DELETED, ca hai nha may, khong moc",
      bc.onhand_filter("FAC01") == "s.i_state <> 'DELETED'" and bc.onhand_filter("DJVN1") == "s.i_state <> 'DELETED'")
for _f in ("FAC02", "", None, "DJVN1'; --"):
    try:
        bc.onhand_filter(_f)
        check("onhand_filter nha may la %r phai CoreError" % (_f,), False)
    except bc.CoreError:
        pass
check("onhand_go_live: DJVN moc, TMS rong", bc.onhand_go_live("DJVN1") == "2026-06-01" and bc.onhand_go_live("FAC01") == "")
for _f in ("FAC02", "", None, "DJVN1'; --"):
    try:
        bc.onhand_go_live(_f)
        check("onhand_go_live nha may la %r phai CoreError" % (_f,), False)
    except bc.CoreError:
        pass
check("as_of lay tu ten DB raw", bc.as_of_date("raw_tms_20260920") == "2026-09-20"
      and bc.as_of_date("raw_djvn_20260918") == "2026-09-18")
try:
    bc.as_of_date("tms_review")
    check("as_of_date ten la phai CoreError", False)
except bc.CoreError:
    pass
check("onhand: mot bo loc psql, khu nhan sau loc (row_number id nho nhat), nhan NULL giu",
      _oh.count(":onhand_filter") == 1
      # B09c2b6: bo nhan / dot in DELETED cung o buoc loc, truoc khu nhan
      and "from public.t_stock_movement s where :onhand_filter and :label_live_s )" in _oh
      and "row_number() over (partition by s.label_id order by s.stock_movement_id) as rn" in _oh
      and "from s where s.rn = 1 or s.label_id is null" in _oh)
check("onhand: so ton cua MES, numeric; blocked theo ONHAND_BLOCKED; as_of + co truoc moc qua bien psql",
      "s1.stock_qty::numeric as stock_qty" in _oh and "s1.gr_qty::numeric as gr_qty" in _oh
      and "s1.total_gi_qty::numeric as total_gi_qty" in _oh
      # B03e3c: ma BLOCKED qua bien psql (cung hang so voi --check), khong viet cung trong SQL
      and "(s1.stock_status = :'onhand_blocked') as blocked" in _oh
      and "'%s'" % bc.ONHAND_BLOCKED.lower() not in _oh
      and ":'as_of'::date as as_of" in _oh
      and "coalesce(s1.gr_date < nullif(:'onhand_go_live', '')::date, false) as before_go_live" in _oh
      and not re.search(r"gr_qty\s*-\s*s1?\.total_gi_qty", _oh))
check("onhand: vat tu theo nhan (t_label -> t_label_detail -> danh muc, khoa kem nha may), du phong ke hoach nhap",
      "left join public.t_label l on l.label_id = s1.label_id and l.i_factory_code = s1.label_factory_code" in _oh
      and "left join public.t_label_detail d on d.label_detail_id = l.label_detail_id "
          "and d.i_factory_code = l.label_detail_factory_code" in _oh
      and "left join public.t_md_material_master ml on ml.i_material_master_id = d.i_material_id "
          "and ml.i_factory_code = d.i_material_factory_code" in _oh
      and "and ml.i_material_master_id is null left join public.t_md_material_master m" in _oh
      and "when ml.i_material_master_id is not null then 't_label' when m.i_material_master_id is not null "
          "then 'gr_plan' end" in _oh
      and "coalesce(ml.i_code, m.i_code) as material_code" in _oh
      and not re.search(r"\binner\s+join\b|(?<!left )\bjoin public\.", _oh))
check("onhand: khong con duong ke hoach xuat (gi1/gi_plan)",
      "gi1" not in _oh and "gi_plan" not in _oh and "t_md_good_issue_plan" not in _oh)
# nhu core_80: nhan/chi tiet/danh muc giu moi trang thai (nhan DELETED van ra vat tu cua dong ton song)
check("onhand: khong loc i_state o nhan/chi tiet/danh muc",
      not re.search(r"\b(l|d|ml|m)\.i_state\b", _oh))
check("onhand: khong lay nguoi nhap/xuat/ghi, van ban tu do cua nhan",
      not re.search(r"gr_pic|last_gi_pic|i_usr_log|re_print_reason|\bremark\b|\breason\b", _oh))
check("onhand: NOT NULL (khong material_code), kieu cot",
      bc.FACT_NOT_NULL["fact_stock_onhand"] == ("src_id", "stock_qty", "as_of", "blocked", "before_go_live")
      and bc.EXPECTED_TYPES["fact_stock_onhand.stock_qty"] == {"numeric"}
      and bc.EXPECTED_TYPES["fact_stock_onhand.as_of"] == {"date"}
      and bc.EXPECTED_TYPES["fact_stock_onhand.blocked"] == {"boolean"}
      and bc.EXPECTED_TYPES["fact_stock_onhand.before_go_live"] == {"boolean"})
_ok = bc._onhand_keys_sql.__code__
check("onhand: --check doc lap khong dung onhand_filter / STATE_LIVE / core_90 %s" % (_ok.co_names,),
      not {"onhand_filter", "STATE_LIVE", "ONHAND_SOURCE", "_onhand_raw_sql", "load_sql", "SQL_DIR"} & set(_ok.co_names)
      and not any("row_number" in c for c in _ok.co_consts if isinstance(c, str) and c != bc._onhand_keys_sql.__doc__)
      # B09c2b6: them anti-join nhan / dot in DELETED (dz) viet tay
      and "WHERE m.i_state NOT IN ('DELETED') AND dz.lab IS NULL), s AS" in bc._onhand_keys_sql()
      # B03e3c: vat tu theo nhan tinh lai bang JOIN + GROUP BY rieng, khong dung chung doan noi cua phan chi log
      and not {"_LABEL_MAT_JOIN", "_LABEL_MISS_CASE"} & set(_ok.co_names)
      # (tester B03e3c) doc core_90 bang duong dan tu dung (os.path.dirname(__file__)) lot qua co_names -> chan ca
      # chuoi hang (ke ca ham long ben trong)
      and not any("core_90" in c for c in _ok.co_consts if isinstance(c, str))
      and not any("core_90" in c for k in _ok.co_consts if hasattr(k, "co_consts")
                  for c in k.co_consts if isinstance(c, str))
      and "GROUP BY t.label_id, t.i_factory_code" in bc._onhand_keys_sql()
      and "material_source" in bc._onhand_keys_sql() and "t_good_issue" not in bc._onhand_keys_sql()
      # (tester B03e3c t5/t6) id / ten / don vi vat tu cung nam trong phep EXCEPT
      and all(re.search(r"c AS \(SELECT [^)]*\b%s\b" % c, bc._onhand_keys_sql())
              for c in ("material_id", "material_name", "unit")))
# Bien psql cua lan dung: bo loc/moc/ngay anh chup di qua -v, khong ghep vao SQL
_args = []
_run0 = bc.subprocess.run


class _P:
    returncode, stdout, stderr = 0, "", ""


bc.subprocess.run = lambda args, **kw: _args.append(args) or _P()
try:
    bc._psql_script("SELECT 1", "raw_djvn_20260920", "DJVN1")
    bc._psql_script("SELECT 1", "raw_tms_20260918", "FAC01")
finally:
    bc.subprocess.run = _run0
check("onhand: _psql_script truyen -v onhand_filter / onhand_go_live / as_of %s" % (_args,),
      len(_args) == 2 and "onhand_filter=s.i_state <> 'DELETED'" in _args[0] and "onhand_go_live=2026-06-01" in _args[0]
      and "as_of=2026-09-20" in _args[0] and "onhand_go_live=" in _args[1] and "as_of=2026-09-18" in _args[1]
      and all("onhand_blocked=%s" % bc.ONHAND_BLOCKED in a for a in _args))
check("wf: _psql_script truyen -v wf_filter = fact_filter (DJVN co moc, TMS khong)",
      "wf_filter=" + bc.fact_filter("fact_line_workforce", "DJVN1") in _args[0]
      and "DATE '2026-06-01'" in bc.fact_filter("fact_line_workforce", "DJVN1")
      and "wf_filter=w.i_state <> 'DELETED'" in _args[1])

try:
    bc._psql_script("SELECT 1", "raw_tms_20260918", "FAC02")
    check("_psql_script phai tu choi nha may la", False)
except bc.CoreError as e:
    check("_psql_script tu choi nha may la", "nha may" in str(e))
try:
    bc._psql_script("SELECT 1", "raw_tms_20260918", "FAC01")
    check("_psql_script vao container khong ton tai phai loi", False)
except bc.CoreError:
    pass

tmp = tempfile.mkdtemp(prefix="sun_test_bc_")
try:
    check("main --check khi kho hong -> 1", bc.main(["--check"]) == 1)
    check("main dung khi kho hong -> 1", bc.main(["--dest", tmp]) == 1)
    check("main loi van go khoa", not os.path.exists(os.path.join(tmp, lr.LOCK_NAME)))
    tok = lr.acquire_lock(tmp)
    check("main khi load_raw.lock bi giu -> 1", bc.main(["--dest", tmp]) == 1)
    check("khong go khoa cua ben kia", lr.lock_is_mine(tmp, tok))
    lr.release_lock(tmp, tok)
finally:
    shutil.rmtree(tmp, ignore_errors=True)


# --------------------------------------------------------------------------- (b) Docker
# Nen docker (container, seed hai nha may, insert co canh gac, snapshot) o _core_base.py — dung chung voi
# test_build_core_khoa.py (B20d tach)
from _fact_base import docker_ok  # noqa: E402
from _core_base import (IMAGE, SENT, load_fixture, schemas, seed, server_secs, sh, snapshot,  # noqa: E402
                        start_container)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_bc_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_container(cname, check):
            return
        dbs = {"TMS": "raw_tms_20260918", "DJVN": "raw_djvn_20260918"}
        for db in list(dbs.values()) + ["tms_review", "raw_tms_20260919_loading", "raw_tms_20260917"]:
            lr.psql("CREATE DATABASE %s" % db)
            load_fixture(cname, db, check)
        for src, db in dbs.items():
            seed(db, lr.LIVE[src])

        # _psql_script: SQL di qua stdin, bien factory toi duoc psql
        out = bc._psql_script("SELECT 'nha_may=' || :'factory';", dbs["TMS"], "FAC01")
        check("_psql_script qua stdin: %r" % out.strip(), "nha_may=FAC01" in out)

        check("dung lan 1 -> 0", bc.main(["--dest", tmp]) == 0)
        check("--check -> 0", bc.main(["--check"]) == 0)
        check("khoa da go", not os.path.exists(os.path.join(tmp, lr.LOCK_NAME)))
        for src, db in dbs.items():
            fac = lr.LIVE[src]
            check("%s chi co mes_core %s" % (db, schemas(db)), schemas(db) == {"mes_core"})
            check("%s check_db rong" % db, bc.check_db(db, fac) == [])
            q = lambda s: lr.psql(s, db)  # noqa: E731
            check("%s dim_org 5 dong" % db, q("SELECT count(*) FROM mes_core.dim_org") == ["5"])
            check("%s line ma trung giu ca hai" % db,
                  q("SELECT count(DISTINCT line_id) FROM mes_core.dim_org WHERE line_code='L01'") == ["2"])
            check("%s line khong process van co dong" % db,
                  q("SELECT count(*) FROM mes_core.dim_org WHERE line_id=3 AND process_id IS NULL") == ["1"])
            check("%s cay to chuc" % db, q("SELECT DISTINCT factory||'|'||factory_name||'|'||plant_code||'|'||team_code"
                                           "||'|'||group_code||'|'||part_code FROM mes_core.dim_org")
                  == ["%s|Nha may|PL1|TM1|GRP_ORG|PA1" % fac])
            check("%s state giu HIDDEN/DELETED" % db,
                  q("SELECT string_agg(DISTINCT line_state, ',' ORDER BY line_state) FROM mes_core.dim_org")
                  == ["DELETED,HIDDEN,RUNNING"]
                  and q("SELECT state FROM mes_core.dim_org WHERE workstation_id=101") == ["DELETED"])
            check("%s nhom thiet bi qua equipment_code" % db,
                  q("SELECT string_agg(equipment_group_code, ',' ORDER BY equipment_id) FROM mes_core.dim_equipment")
                  == ["EG5,EG5"])
            check("%s material 4 dong, ma trung giu" % db,
                  q("SELECT count(*), count(DISTINCT material_code) FROM mes_core.dim_material") == ["4|3"])
            check("%s bom ma vat tu" % db, q("SELECT top_code||parent_code||child_code||level||'|'||total_qty "
                                             "FROM mes_core.dim_bom ORDER BY bom_id") == ["M1M1M21|2.5", "M1M2M12|5"])
            check("%s partner 2 dong" % db, q("SELECT count(*) FROM mes_core.dim_partner") == ["2"])
            check("%s loss_item" % db, q("SELECT coalesce(loss_item,'-') FROM mes_core.dim_loss_cause ORDER BY 1")
                  == ["-", "Hong may"])
            check("%s factory dung nha may" % db,
                  all(q("SELECT count(*) FROM mes_core.%s WHERE factory <> %s" % (t, lr._lit(fac))) == ["0"]
                      for t in bc.ALL_TABLES))
            # Canh gac: raw co chuoi CANHGAC_* trong cot cam, mes_core khong duoc co
            n_raw = int(q("SELECT count(*) FROM public.t_partner_code WHERE i_account_number LIKE %s"
                          % lr._lit(SENT + "%"))[0])
            check("%s raw co chuoi canh gac (%d)" % (db, n_raw), n_raw == 2)
            for t in bc.ALL_TABLES:
                hit = q("SELECT count(*) FROM mes_core.%s t WHERE row_to_json(t)::text LIKE %s" % (t, lr._lit("%" + SENT + "%")))
                check("%s.%s khong lot chuoi canh gac" % (db, t), hit == ["0"])
            cols = q("SELECT table_name || '|' || column_name FROM information_schema.columns "
                     "WHERE table_schema='mes_core'")
            # B03e2d: kiem ca cot cam chung lan cot cam rieng tung bang, khong phan biet hoa/thuong/khoang trang
            _bad = [tc for tc in cols
                    for _tb, _cl in [tc.split("|", 1)]
                    if _cl.strip().lower() in bc.FORBIDDEN_COLUMNS
                    or _cl.strip().lower() in bc.FORBIDDEN_BY_TABLE.get(_tb, ())]
            check("%s khong cot cam %s" % (db, _bad), cols and not _bad)
            # B03o: khieu nai ba nguon, bo DELETED, KHONG cat moc (DJVN giu dong thang 03, co true), ma co ten
            check("%s khieu nai: 3 nguon, bo DELETED, giu dong truoc moc gan co" % db,
                  q("SELECT string_agg(source || ':' || src_id || ':' || date || ':' || claim_before_go_live || ':' "
                    "|| coalesce(material_code, '-') || ':' || coalesce(category_name, '-') || ':' || ng_qty, ',' "
                    "ORDER BY source, src_id) FROM mes_core.fact_quality_claim")
                  == ["iqc:14000:2026-09-10:false:M1:-:2,market:14003:2026-03-15:%s:-:C2:1,pqc:14002:2026-09-11:false:-:-:3"
                      % ("true" if fac == "DJVN1" else "false")]
                  and q("SELECT root_cause FROM mes_core.fact_quality_claim WHERE src_id = 14003")
                  == ["goi [so-dien-thoai]"])
            # Fact
            check("%s PO giu ca 2 dong trung so lenh, giu HIDDEN, bo DELETED" % db,
                  q("SELECT string_agg(po_id||':'||po_no||':'||state, ',' ORDER BY po_id) FROM mes_core.fact_production_order")
                  == ["500:PO1:RUNNING,501:PO1:HIDDEN"])
            check("%s PO DELETED co trong raw nhung khong vao kho" % db,
                  q("SELECT count(*) FROM public.t_md_production_order WHERE i_prod_order_id=502") == ["1"]
                  and q("SELECT count(*) FROM mes_core.fact_production_order WHERE po_id=502") == ["0"]
                  and q("SELECT sum(plan_qty) FROM mes_core.fact_production_order") == ["110"])
            check("%s PO model_code qua bom (khong noi thang material 42=M2)" % db,
                  q("SELECT string_agg(DISTINCT model_code, ',') FROM mes_core.fact_production_order") == ["M1"])
            check("%s PO cot" % db, q("SELECT line_code||'|'||plan_date||'|'||plan_qty||'|'||target_qty||'|'||actual_qty"
                                      "||'|'||defect_qty||'|'||mes_defect_qty||'|'||status||'|'||po_type "
                                      "FROM mes_core.fact_production_order "
                                      "WHERE po_id=500") == ["L01|2026-09-17|100|90|52|1|9|D019003|D020001"])
            # B31b: 501 chi co loi 2003 input_type NULL (khong MANUAL) -> 0, khong NULL
            check("%s PO defect_qty = loi MANUAL (500: 1, 501: 0), mes_defect_qty giu so MES" % db,
                  q("SELECT string_agg(po_id||':'||defect_qty||':'||coalesce(mes_defect_qty::text, '-'), ',' "
                    "ORDER BY po_id) FROM mes_core.fact_production_order") == ["500:1:9,501:0:-"])
            check("%s scan loc N/DELETED/huy -> 4 dong" % db,
                  q("SELECT string_agg(scan_id::text, ',' ORDER BY scan_id) FROM mes_core.fact_production_scan")
                  == ["1000,1001,1002,1006"])
            check("%s scan sum(qty)=52 (MANUAL 50, khong dem dong)" % db,
                  q("SELECT sum(qty) FROM mes_core.fact_production_scan WHERE po_id=500") == ["52"])
            check("%s scan ca dem: date tu i_scan_date" % db,
                  q("SELECT date||'|'||scan_time::date FROM mes_core.fact_production_scan WHERE scan_id=1000")
                  == ["2026-09-17|2026-09-18"])
            check("%s scan line tai noi quet" % db,
                  q("SELECT string_agg(scan_id||':'||line_id||':'||line_code||':'||workstation_code||':'||process_code, ','"
                    " ORDER BY scan_id) FROM mes_core.fact_production_scan")
                  == ["1000:1:L01:W1:P1,1001:1:L01:W1:P1,1002:2:L01:W1:P1,1006:1:L01:W1:P1"])
            # 1001 khong ghi ca, 1006 ghi ma ca la (D001099) -> ca hai deu gom ve ca 1 va danh dau
            check("%s scan po_no/model_code/shift (thieu ca hoac ma ca la -> D001001, PO da xoa -> trong)" % db,
                  q("SELECT string_agg(coalesce(po_no,'-')||':'||coalesce(model_code,'-')||':'||coalesce(shift,'-')"
                    "||':'||shift_defaulted, ',' ORDER BY scan_id) FROM mes_core.fact_production_scan")
                  == ["PO1:M1:D001001:false,PO1:M1:D001001:true,PO1:M1:D001002:false,-:-:D001001:true"])
            check("%s ma ca lap trong danh muc khong nhan doi luot quet" % db,
                  q("SELECT count(*) FROM public.t_md_shift_info WHERE i_code='D001002'") == ["2"]
                  and q("SELECT count(*) FROM mes_core.fact_production_scan WHERE shift='D001002'") == ["1"])
            # Loi: 4 dong muc san pham + 2 dong muc vat tu, by_bom va dong DELETED khong vao
            check("%s defect 6 dong, dung 2 nguon, cach dang ky theo bang con" % db,
                  q("SELECT string_agg(source_table||':'||src_id||':'||level||':'||register_mode||':'||qty, ',' "
                    "ORDER BY src_id) FROM mes_core.fact_defect")
                  == ["t_process_defect:2000:product:serial:1,t_process_defect:2001:product:model:273,"
                      "t_process_defect:2003:product:none:1,t_process_defect:2004:product:model:15,"
                      "t_part_defect:3000:part:model:2.5,t_part_defect:3001:part:model:1"])
            # B04: input_type chep nguyen tu t_process_defect (NULL giu NULL), muc part luon NULL
            check("%s defect input_type theo raw, part NULL" % db,
                  q("SELECT string_agg(src_id||':'||coalesce(input_type,'-'), ',' ORDER BY src_id) "
                    "FROM mes_core.fact_defect") == ["2000:MANUAL,2001:AUTO,2003:-,2004:-,3000:-,3001:-"])
            check("%s defect input_type kieu text" % db,
                  q("SELECT data_type FROM information_schema.columns WHERE table_schema='mes_core' "
                    "AND table_name='fact_defect' AND column_name='input_type'") == ["text"])
            check("%s defect 2 dong model cua cung mot loi -> cong lai, khong nhan dong" % db,
                  q("SELECT count(*) FROM public.t_model_process_defect WHERE process_defect_id=2004") == ["2"]
                  and q("SELECT count(*) FROM mes_core.fact_defect WHERE src_id=2004") == ["1"])
            check("%s defect KHONG lay t_part_defect_by_bom (raw co 1 dong)" % db,
                  q("SELECT count(*) FROM public.t_part_defect_by_bom") == ["1"]
                  and q("SELECT count(*) FROM mes_core.fact_defect WHERE src_id=3500") == ["0"])
            check("%s defect qty theo level (khong cong chung)" % db,
                  q("SELECT string_agg(level||'='||sum, ',' ORDER BY level) FROM (SELECT level, sum(qty) "
                    "FROM mes_core.fact_defect GROUP BY level) t") == ["part=3.5,product=290"])
            check("%s defect scrap_qty: product 0, part tu i_scrap_qty" % db,
                  q("SELECT string_agg(coalesce(scrap_qty::text,'-'), ',' ORDER BY src_id) "
                    "FROM mes_core.fact_defect") == ["0,0,0,0,1,-"])
            check("%s defect line theo tram ghi loi" % db,
                  q("SELECT string_agg(src_id||':'||coalesce(line_id::text,'-')||':'||coalesce(line_code,'-')||':'"
                    "||coalesce(workstation_code,'-'), ',' ORDER BY src_id) FROM mes_core.fact_defect")
                  == ["2000:1:L01:W1,2001:2:L01:W1,2003:1:L01:W1,2004:1:L01:W1,3000:1:L01:W1,3001:-:-:-"])
            check("%s defect ngay: defect_date, thieu thi lay defect_time" % db,
                  q("SELECT string_agg(src_id||':'||date, ',' ORDER BY src_id) FROM mes_core.fact_defect")
                  == ["2000:2026-09-17,2001:2026-09-18,2003:2026-09-17,2004:2026-09-17,"
                      "3000:2026-09-17,3001:2026-09-18"])
            check("%s defect PO/model chi khi co lenh" % db,
                  q("SELECT string_agg(src_id||':'||coalesce(po_no,'-')||':'||coalesce(model_code,'-'), ',' "
                    "ORDER BY src_id) FROM mes_core.fact_defect")
                  == ["2000:PO1:M1,2001:-:-,2003:PO1:M1,2004:-:-,3000:PO1:M1,3001:-:-"])
            check("%s defect trieu chung chi o muc san pham" % db,
                  q("SELECT string_agg(coalesce(symptom_code,'-'), ',' ORDER BY src_id) FROM mes_core.fact_defect")
                  == ["S1,S1,-,-,-,-"])
            check("%s defect vat tu/nguyen nhan chi o muc vat tu (linh kien)" % db,
                  q("SELECT string_agg(coalesce(part_material_code,'-')||':'||coalesce(cause_code,'-')||':'"
                    "||coalesce(action_code,'-')||':'||coalesce(fourm_code,'-'), ',' ORDER BY src_id) "
                    "FROM mes_core.fact_defect")
                  == ["-:-:-:-,-:-:-:-,-:-:-:-,-:-:-:-,M1:R1:A1:MAN,M1:R2:A2:MACHINE"])
            check("%s defect GIU shift NULL (khong mac dinh nhu scan)" % db,
                  q("SELECT count(*) FROM mes_core.fact_defect WHERE shift IS NULL") == ["2"])
            # Dung may: ba canh cua scope, so phut lay tu loss_time (GIAY) chu khong tu hai moc
            check("%s loss 3 dong, dung scope, bo DELETED" % db,
                  q("SELECT string_agg(src_id||':'||scope||':'||(minutes::float8)::text, ',' ORDER BY src_id) "
                    "FROM mes_core.fact_loss_time") == ["4000:machine:30,4001:production:15,4002:none:0"])
            check("%s loss dong may: may/line/tram/vat tu/nguyen nhan" % db,
                  q("SELECT equipment_code||'|'||equipment_name||'|'||line_code||'|'||process_code||'|'"
                    "||workstation_code||'|'||material_code||'|'||cause_name||'|'||loss_item||'|'||loss_type"
                    "||'|'||input_type FROM mes_core.fact_loss_time WHERE src_id=4000")
                  == ["EQ30|may 30|L01|P1|W1|M1|Dut day|Hong may|D031001|MANUAL"])
            check("%s loss dong san xuat: co lenh + tram, khong co may" % db,
                  q("SELECT coalesce(equipment_code,'-')||'|'||line_code||'|'||workstation_code||'|'||po_id"
                    "||'|'||po_no||'|'||model_code||'|'||coalesce(cause_name,'-')||'|'||input_type "
                    "FROM mes_core.fact_loss_time WHERE src_id=4001") == ["-|L01|W1|500|PO1|M1|-|AUTO"])
            check("%s loss dong khong bang con: khong may, khong lenh" % db,
                  q("SELECT coalesce(equipment_code,'-')||coalesce(line_code,'-')||coalesce(po_id::text,'-')"
                    "||coalesce(cause_name,'-')||coalesce(reason_text,'-') FROM mes_core.fact_loss_time "
                    "WHERE src_id=4002") == ["----may dung"])
            check("%s loss ca dem: date tu loss_date, khong tu moc bat dau" % db,
                  q("SELECT date||'|'||start_time::date||'|'||end_time::date FROM mes_core.fact_loss_time "
                    "WHERE src_id=4001") == ["2026-09-17|2026-09-18|2026-09-18"])
            check("%s loss dong DELETED co trong raw nhung khong vao kho" % db,
                  q("SELECT count(*) FROM public.t_loss_time WHERE i_state='DELETED'") == ["1"]
                  and q("SELECT count(*) FROM mes_core.fact_loss_time WHERE src_id=4003") == ["0"])
            check("%s loss che lien lac trong chu tu go" % db,
                  q("SELECT reason_text FROM mes_core.fact_loss_time WHERE src_id=4000")
                  == ["lien he [email] hoac [so-dien-thoai] gap ca truong"])
            check("%s clean_text cat 200 ky tu, giu NULL la NULL" % db,
                  q("SELECT length(mes_core.clean_text(repeat('x', 500)))||':'"
                    "||coalesce(mes_core.clean_text(NULL), '<NULL>')") == ["200:<NULL>"])
            # B03r: so may tach nhom / co 84 phai bi che; so lieu (so luong, ngay, ma PO, serial,
            # so thap phan) KHONG duoc che — che nham la mat so lieu that trong ly do loi
            ct = lambda s: q("SELECT mes_core.clean_text('%s')" % s.replace("'", "''"))[0]  # noqa: E731
            for s in ("0912 345 678", "0912.345.678", "0912-345-678", "84912345678", "+84 912 345 678"):
                check("%s clean_text che so may %r (%s)" % (db, s, ct("goi " + s + " nhe")),
                      ct("goi " + s + " nhe") == "goi [so-dien-thoai] nhe")
            for s in ("PO20260917001", "20260917", "12345678", "SN0912345678A", "value[1.0912345678E9]"):
                check("%s clean_text KHONG che %r (%s)" % (db, s, ct("ma " + s)), ct("ma " + s) == "ma " + s)
            # so may vat qua ky tu thu 200: che truoc cat sau -> khong lot mot chu so nao
            # (dau cach truoc so: dinh lien chu cai thi la ma/serial, co y khong che)
            r = ct("x" * 189 + " 0912 345 678 het")
            check("%s clean_text so may vat 200 ky tu -> khong lot chu so (%r)" % (db, r[-15:]),
                  len(r) == 200 and not re.search(r"[0-9]", r) and r.startswith("x" * 189 + " [so-"))
            # B03r kiem thu doc lap: dinh dang so may hay gap o VN + so lieu KHONG phai so may
            for s, want in (
                    ("0312345678", "[so-dien-thoai]"), ("0512 345 678", "[so-dien-thoai]"),
                    ("0712.345.678", "[so-dien-thoai]"), ("0812-345-678", "[so-dien-thoai]"),
                    ("024 3812 3456", "[so-dien-thoai]"), ("02438123456", "[so-dien-thoai]"),
                    ("84-912-345-678", "[so-dien-thoai]"), ("0912345678 dau", "[so-dien-thoai] dau"),
                    ("cuoi 0912345678", "cuoi [so-dien-thoai]"), ("goi (0912345678).", "goi ([so-dien-thoai])."),
                    ("chị Hà: 0912.345.678!", "chị Hà: [so-dien-thoai]!"),
                    ("0912345678 hoặc 0987654321", "[so-dien-thoai] hoặc [so-dien-thoai]"),
                    ("(+84) 912 345 678", "[so-dien-thoai]"), ("(+84)912345678", "[so-dien-thoai]"),
                    ("(024) 3812 3456", "[so-dien-thoai]"),
                    ("0912345678,0987654321", "[so-dien-thoai],[so-dien-thoai]"),
                    ("0.912345678", "0.912345678"), ("1.0912345678", "1.0912345678"),
                    ("0912345678.5", "0912345678.5"), ("-12345678", "-12345678"),
                    ("2026-09-17 0912", "2026-09-17 0912"), ("0912345678901", "0912345678901"),
                    ("091234567", "091234567"), ("01.09.2026 08:00", "01.09.2026 08:00"),
                    ("SL 84 150 200 300", "SL 84 150 200 300")):
                got = ct(s)
                check("%s clean_text (tester) %r -> %r (ra %r)" % (db, s, want, got), got == want)
            # B03r vong 2: nhom so phia sau (khong che ca khoi), 84 + dau mang khong co, dinh chu Viet, tab/cach doi
            for s, want in (("0912 345 678 999", "0912 345 678 999"), ("84 100 200 300", "84 100 200 300"),
                            ("dat 84 120 350 400 pcs", "dat 84 120 350 400 pcs"),
                            ("+84 (0) 912 345 678", "[so-dien-thoai]"), ("ệ0912345678", "ệ0912345678"),
                            ("goi 0912  345\t678 nhe", "goi [so-dien-thoai] nhe"),
                            ("0912345678 0987654321", "[so-dien-thoai] [so-dien-thoai]"),
                            ("goi 0912345678 2 lan", "goi [so-dien-thoai] 2 lan")):
                got = ct(s)
                check("%s clean_text (vong 2) %r -> %r (ra %r)" % (db, s, want, got), got == want)
            r = ct("ệ" * 189 + " 0912 345 678 het")
            check("%s clean_text vat 200 ky tu nhieu byte -> khong lot chu so (%r)" % (db, r[-15:]),
                  len(r) == 200 and not re.search(r"[0-9]", r))
            check("%s clean_text chuoi rong giu rong" % db,
                  q("SELECT '<'||mes_core.clean_text('')||'>'") == ["<>"])
            # B03r vong 2 (tester): ngoac le/lech, 84 + so ban, thap phan dai, tab
            for s, want in (("(0912345678", "([so-dien-thoai]"), ("(+84 912 345 678", "([so-dien-thoai]"),
                            ("(84) 912 345 678", "[so-dien-thoai]"), ("(024)3812 3456", "[so-dien-thoai]"),
                            ("+84 24 3812 3456", "[so-dien-thoai]"), ("84 28 3812 3456", "[so-dien-thoai]"),
                            ("ĐT:(+84)912.345.678.", "ĐT:[so-dien-thoai]."),
                            ("0912345678  0987654321", "[so-dien-thoai]  [so-dien-thoai]"),
                            ("0.0912345678", "0.0912345678"), ("0912345678,5", "0912345678,5"),
                            ("12345678.0912345678", "12345678.0912345678"),
                            ("2026-09-17 0912 345 678", "2026-09-17 [so-dien-thoai]"),
                            # LOI: so 10 chu so VIET LIEN khong the la mot phan cua day so tach nhom ->
                            # nhom 3-4 chu so phia sau la so luong rieng, van phai che so may
                            ("0912345678 123 cai", "[so-dien-thoai] 123 cai"),
                            ("goi 0912345678 1000 cai", "goi [so-dien-thoai] 1000 cai")):
                got = ct(s)
                check("%s clean_text (tester v2) %r -> %r (ra %r)" % (db, s, want, got), got == want)
            # B03r vong 3: so VIET LIEN che bat ke phia sau; do dai theo dau mang (2 = so ban 10 chu so,
            # 3/5/7/8/9 = di dong 9 chu so sau 0/84)
            for s, want in (("0912345678-123", "[so-dien-thoai]-123"),
                            ("lien he 0912345678 150 pcs", "lien he [so-dien-thoai] 150 pcs"),
                            ("0912345678 2026 bao", "[so-dien-thoai] 2026 bao"),
                            ("so 0912345678 1234 cai", "so [so-dien-thoai] 1234 cai"),
                            ("84912345678 999", "[so-dien-thoai] 999"),
                            ("84 250 300 400", "84 250 300 400"), ("SL 84 250 300 400", "SL 84 250 300 400"),
                            ("0212345678", "0212345678"), ("02838123456", "[so-dien-thoai]"),
                            ("05.09.2026 08:00", "05.09.2026 08:00"), ("02.09.2026 08:00", "02.09.2026 08:00")):
                got = ct(s)
                check("%s clean_text (vong 3) %r -> %r (ra %r)" % (db, s, want, got), got == want)
            # B03r vong 4: so tach nhom + ",<mot chu so>" van la thap phan/so luong -> khong che
            check("%s clean_text (vong 4) 'goi 0912.345.678,2 lan' giu nguyen" % db,
                  ct("goi 0912.345.678,2 lan") == "goi 0912.345.678,2 lan")
            # B03r vong 5: khoa hanh vi that. "1.2.0912345678" (cham-cham) khong vao nhanh "phay sau so thap
            # phan cham" -> KHONG che (thieu co chu dich: coi nhu phan le cua "2.0912345678"); "0912345678,5 kg"
            # la so thap phan phay -> khong che (ngoai le ghi trong kho-du-lieu-MES.md)
            for s in ("1.2.0912345678", "0912345678,5 kg"):
                check("%s clean_text (vong 5) %r giu nguyen (ra %r)" % (db, s, ct(s)), ct(s) == s)
            # B05c: di dong Han Quoc (010-xxxx-xxxx, +82 10-...) phai che; ma lo / ma vat tu / URL noi bo (chu so
            # trong id Google Sheets, gid) KHONG che — link giu nguyen theo chu san pham 25/09 (B03o3)
            for s, want in (("goi 010-1234-5678 nhe", "goi [so-dien-thoai] nhe"),
                            ("goi 01012345678 nhe", "goi [so-dien-thoai] nhe"),
                            ("goi 010 1234 5678 nhe", "goi [so-dien-thoai] nhe"),
                            ("goi 010.1234.5678", "goi [so-dien-thoai]"),
                            ("+82 10-1234-5678", "[so-dien-thoai]"), ("+82-10-1234-5678", "[so-dien-thoai]"),
                            ("(+82) 10 1234 5678", "[so-dien-thoai]"), ("+821012345678", "[so-dien-thoai]"),
                            ("+82 010-1234-5678", "[so-dien-thoai]"),
                            ("고객 클레임 010-1234-5678", "고객 클레임 [so-dien-thoai]"),
                            ("01012345678 999", "[so-dien-thoai] 999"),
                            ("010-1234-5678, 010-8765-4321", "[so-dien-thoai], [so-dien-thoai]"),
                            ("LOT-010-2026", "LOT-010-2026"), ("LOT-010-2026-0001", "LOT-010-2026-0001"),
                            ("lot 010-2026-0001-A", "lot 010-2026-0001-A"), ("MAT01012345678", "MAT01012345678"),
                            ("PN_01012345678", "PN_01012345678"), ("010123456789", "010123456789"),
                            ("010 1234 5678 999", "010 1234 5678 999"), ("1.01012345678", "1.01012345678"),
                            ("https://docs.google.com/spreadsheets/d/1Xy0101234567890AbC_d-010-1234-5678/edit#gid=01012345678",
                             "https://docs.google.com/spreadsheets/d/1Xy0101234567890AbC_d-010-1234-5678/edit#gid=01012345678"),
                            ("https://docs.google.com/spreadsheets/d/01012345678/edit",
                             "https://docs.google.com/spreadsheets/d/01012345678/edit")):
                got = ct(s)
                check("%s clean_text (B05c) %r -> %r (ra %r)" % (db, s, want, got), got == want)
            r = ct("x" * 189 + "\t0912\t345\t678 het")
            check("%s clean_text vat 200 ky tu voi tab -> khong lot chu so (%r)" % (db, r[-15:]),
                  len(r) == 200 and not re.search(r"[0-9]", r))
            # B03r vong 3 (tester doc lap): mot lenh psql cho ca lo (moi docker exec ~1 giay)
            import json
            _v3t = (
                # LOI: so may TACH NHOM noi voi so may khac bang dau phay khong cach -> lot ca hai; so
                # VIET LIEN dung truoc ",0987.654.321" cung lot (trai luat "viet lien che bat ke phia sau")
                ("0912.345.678,0987.654.321", "[so-dien-thoai],[so-dien-thoai]"),
                ("0912 345 678,0987 654 321", "[so-dien-thoai],[so-dien-thoai]"),
                ("0912-345-678,0987-654-321", "[so-dien-thoai],[so-dien-thoai]"),
                ("0912.345.678,0987654321", "[so-dien-thoai],[so-dien-thoai]"),
                ("0912345678,0987.654.321", "[so-dien-thoai],[so-dien-thoai]"),
                ("028.3812.3456,0912.345.678", "[so-dien-thoai],[so-dien-thoai]"),
                # dang VN thuc te: phai che
                ("Liên hệ anh Nam 0912.345.678 để xử lý", "Liên hệ anh Nam [so-dien-thoai] để xử lý"),
                ("028 3812 3456", "[so-dien-thoai]"), ("+84-28-3812-3456", "[so-dien-thoai]"),
                ("(028) 3812-3456", "[so-dien-thoai]"), ("+84 (0) 28 3812 3456", "[so-dien-thoai]"),
                ("091 234 5678", "[so-dien-thoai]"), ("(+84)-912-345-678", "[so-dien-thoai]"),
                ("0912.345.678;0987.654.321", "[so-dien-thoai];[so-dien-thoai]"),
                ("0912345678/0987654321", "[so-dien-thoai]/[so-dien-thoai]"),
                ("0912 345 678 - 0987 654 321", "[so-dien-thoai] - [so-dien-thoai]"),
                ("연락처 0912345678", "연락처 [so-dien-thoai]"), ("TEL:+84-912-345-678", "TEL:[so-dien-thoai]"),
                ("0912 345 678 09:30", "[so-dien-thoai] 09:30"),
                ("0912 345 678 12345 pcs", "[so-dien-thoai] 12345 pcs"),
                ("((0912345678))", "(([so-dien-thoai]))"), ("(+84)(0)912345678", "[so-dien-thoai]"),
                # so lieu / chu dinh: KHONG che
                ("Hotline: 1900 1234", "Hotline: 1900 1234"), ("Hotline 1800 588 888", "Hotline 1800 588 888"),
                ("전화0912345678", "전화0912345678"), ("0912345678ạ", "0912345678ạ"),
                ("31/12/2026-01/01/2027", "31/12/2026-01/01/2027"), ("20261231 20270101", "20261231 20270101"),
                ("300 250 400", "300 250 400"), ("0 300 250 400", "0 300 250 400"),
                ("1.0912345678E9", "1.0912345678E9"), ("qty 1.234.567.890", "qty 1.234.567.890"),
                ("0.912.345.678", "0.912.345.678"), ("12,345,678", "12,345,678"),
                ("09.12.2026 08:00", "09.12.2026 08:00"), ("0912 345 678.5", "0912 345 678.5"),
                ("x 0912345678.5 y", "x 0912345678.5 y"), ("+840912345678", "+840912345678"),
                ("0912 345 678", "0912 345 678"), ("0912 34 56 78", "0912 34 56 78"),
                ("", ""))
            _v3g = json.loads(q("SELECT json_agg(mes_core.clean_text(x) ORDER BY i) FROM unnest(ARRAY[%s]::text[]) "
                                "WITH ORDINALITY AS t(x, i)" % ",".join("'%s'" % s.replace("'", "''")
                                                                        for s, _ in _v3t))[0])
            for (s, want), got in zip(_v3t, _v3g):
                check("%s clean_text (tester v3) %r -> %r (ra %r)" % (db, s, want, got), got == want)
            # ranh gioi 200: so may ket thuc dung ky tu 200 / vat qua 200
            for pre in ("x" * 189 + " ", "x" * 190 + " ", "ệ" * 180 + "."):
                r = ct(pre + "0912345678")
                check("%s clean_text so may o bien 200 (%d ky tu dau) -> khong lot chu so (%r)"
                      % (db, len(pre), r[-12:]),
                      len(r) == min(200, len(pre) + 15) and not re.search(r"[0-9]", r))
            # hieu nang: chuoi 10.000 ky tu nhieu chu so/dau tach khong duoc bung no backtracking
            _perf, _pt = server_secs(q, "length(mes_core.clean_text(repeat('0912 ', 2500)))::text||':'||length("
                                        "mes_core.clean_text(repeat('(+84) (0) ', 1000)))||':'||length(mes_core."
                                        "clean_text(repeat(E'0\\t ', 3333)))||':'||length(mes_core.clean_text("
                                        "repeat('1234567890', 1000)))")
            check("%s clean_text 4 chuoi 10k ky tu < 5 giay tren may chu (%.2fs, %s)" % (db, _pt, _perf),
                  _pt < 5 and _perf == ["200:200:200:200"])
            # B03r vong 4 (tester doc lap): hai bien moi cua <L>/<E> quanh dau phay/cham
            _v4t = (
                # LOI: nhanh lookbehind moi (?<=[0-9]<S>[0-9]{1,8}[.,]) nhan ca "so luong + cach + phan
                # nguyen thap phan" -> che nham phan le cua so thap phan dung sau mot so khac
                ("300 1.0912345678", "300 1.0912345678"), ("0.5 1.0912345678", "0.5 1.0912345678"),
                ("2026-09-17 1.0912345678", "2026-09-17 1.0912345678"), ("5 5,0912345678", "5 5,0912345678"),
                # phai che
                ("1.5,0912.345.678", "1.5,[so-dien-thoai]"), ("qty 12.5,0912345678", "qty 12.5,[so-dien-thoai]"),
                ("0912345678,0987654321,0977777777", "[so-dien-thoai],[so-dien-thoai],[so-dien-thoai]"),
                ("0912.345.678,0987.654.321,0977.777.777", "[so-dien-thoai],[so-dien-thoai],[so-dien-thoai]"),
                (",0912345678", ",[so-dien-thoai]"), ("0912345678,", "[so-dien-thoai],"),
                ("0912 345 678,5 3", "[so-dien-thoai],5 3"),
                # KHONG che
                ("12,345,678.0912345678", "12,345,678.0912345678"), ("1.234.567,890", "1.234.567,890"),
                ("-1.0912345678", "-1.0912345678"), ("x1.0912345678", "x1.0912345678"),
                ("3 1.0912345678E9", "3 1.0912345678E9"), ("5,0912345678", "5,0912345678"),
                ("0912345678,0", "0912345678,0"), ("1,0912.345.678", "1,0912.345.678"),
                ("12,0912 345 678", "12,0912 345 678"), ("0912.345.678,12 pcs", "0912.345.678,12 pcs"),
                ("0,5.0912345678", "0,5.0912345678"))
            _v4g = json.loads(q("SELECT json_agg(mes_core.clean_text(x) ORDER BY i) FROM unnest(ARRAY[%s]::text[]) "
                                "WITH ORDINALITY AS t(x, i)" % ",".join("'%s'" % s.replace("'", "''")
                                                                        for s, _ in _v4t))[0])
            for (s, want), got in zip(_v4t, _v4g):
                check("%s clean_text (tester v4) %r -> %r (ra %r)" % (db, s, want, got), got == want)
            _perf, _pt = server_secs(q, "length(mes_core.clean_text(repeat('0912.', 2500)))::text||':'||length("
                                        "mes_core.clean_text(repeat('1.', 5000)))||':'||length(mes_core.clean_text("
                                        "repeat('678,0987 ', 1111)))||':'||length(mes_core.clean_text("
                                        "repeat('5 5,', 2500)))")
            check("%s clean_text (v4) 4 chuoi 10k ky tu < 5 giay tren may chu (%.2fs, %s)" % (db, _pt, _perf),
                  _pt < 5 and _perf == ["200:200:200:200"])
            # B03r vong 5 (tester doc lap): nhanh (b) "thap phan cham + phay" cua <L>
            _v5t = (("1.5,1.0912345678", "1.5,1.0912345678"), ("1.5, 1.0912345678", "1.5, 1.0912345678"),
                    ("1.5,1,0912345678", "1.5,1,0912345678"), ("1.5,0912345678.5", "1.5,0912345678.5"),
                    ("3.14,0912345678kg", "3.14,0912345678kg"), ("2,5.0912345678", "2,5.0912345678"),
                    ("1.5,0912345678,2.5", "1.5,[so-dien-thoai],2.5"), ("1.5,0912 345 678", "1.5,[so-dien-thoai]"),
                    ("17.09.2026,0912345678", "17.09.2026,[so-dien-thoai]"))
            _v5g = json.loads(q("SELECT json_agg(mes_core.clean_text(x) ORDER BY i) FROM unnest(ARRAY[%s]::text[]) "
                                "WITH ORDINALITY AS t(x, i)" % ",".join("'%s'" % s.replace("'", "''")
                                                                        for s, _ in _v5t))[0])
            for (s, want), got in zip(_v5t, _v5g):
                check("%s clean_text (tester v5) %r -> %r (ra %r)" % (db, s, want, got), got == want)
            # Ba dong deu hop le (ke ca 4002 dung 0 phut): khong dong nao bi danh dau loai
            check("%s loss ba dong deu is_valid" % db,
                  q("SELECT string_agg(src_id||':'||is_valid||':'||coalesce(invalid_reason,'-'), ',' "
                    "ORDER BY src_id) FROM mes_core.fact_loss_time")
                  == ["4000:true:-,4001:true:-,4002:true:-"])
            check("%s loss ma ca la gom ve ca 1, ca dung thi giu nguyen" % db,
                  q("SELECT string_agg(src_id||':'||shift||':'||shift_defaulted, ',' ORDER BY src_id) "
                    "FROM mes_core.fact_loss_time") == ["4000:D001002:false,4001:D001002:false,4002:D001001:true"]
                  and q("SELECT shift FROM public.t_loss_time WHERE loss_time_id=4002") == ["D001007"])
            check("%s loss khong lay anh/tep/nguoi phu trach" % db,
                  q("SELECT count(*) FROM information_schema.columns WHERE table_schema='mes_core' AND "
                    "table_name='fact_loss_time' AND column_name IN ('html_content', 'attached_file_pks', "
                    "'loss_pic_id', 'cm_pic_id')") == ["0"])
            check("%s fact_defect khong co cot danh tinh nguoi" % db,
                  q("SELECT count(*) FROM information_schema.columns WHERE table_schema='mes_core' "
                    "AND table_name='fact_defect' AND (column_name LIKE 'leader%' OR column_name LIKE 'setter%')")
                  == ["0"])
            st = {}
            check("%s check_db fact dat" % db, bc.check_db(db, fac, st) == [])
            check("%s po_match/ca mac dinh/loi theo level %s" % (db, st),
                  st.get("po_match") == (1, 1) and st.get("scan_shift_defaulted") == 2
                  and st.get("defect_by_level") == {"product": (4, "290"), "part": (2, "3.5")}
                  and st.get("defect_qty_nonpositive") == 0)
            # Dong tro toi lenh DELETED: van giu dong, mat po_no, va PHAI duoc dem ra
            check("%s dem dong tro toi PO da xoa (scan %s / loi %s)"
                  % (db, st.get("scan_po_orphan"), st.get("defect_po_orphan")),
                  st.get("scan_po_orphan") == 1 and st.get("defect_po_orphan") == 1)
            # Cach dang ky dem THEO LEVEL: qty cua product dem san pham, cua part la so vat tu
            # (met/kg) -> gop chung thanh mot so thi khong con don vi nao doc duoc
            check("%s loi theo (level, cach dang ky) %s" % (db, st.get("defect_by_mode")),
                  st.get("defect_by_mode") == {("product", "serial"): (1, "1"), ("product", "model"): (2, "288"),
                                               ("product", "none"): (1, "1"), ("part", "model"): (2, "3.5")})
            check("%s loss theo scope / nguyen nhan / bat thuong %s" % (db, st),
                  st.get("loss_by_scope") == {"machine": 1, "production": 1, "none": 1}
                  and st.get("loss_cause") == (1, 3) and st.get("loss_minutes") == (0, 1, 0, 0)
                  and st.get("loss_overlap") == 0)
            # Mot may dung khac ca line dung -> so phut phai di RIENG tung scope, khong co tong chung
            check("%s loss so phut rieng tung scope %s" % (db, st.get("loss_minutes_by_scope")),
                  st.get("loss_minutes_by_scope") == {"machine": "30.0", "production": "15.0", "none": "0.0"}
                  and "loss_minutes_total" not in st)
            check("%s loss khong dong nao bi loai, 1 lan gom ve ca 1 %s"
                  % (db, (st.get("loss_invalid"), st.get("loss_shift_defaulted"))),
                  st.get("loss_invalid") == {} and st.get("loss_shift_defaulted") == 1)
            # Lich lam viec (B03f1)
            check("%s lich: bo DELETED, giu HIDDEN, giu CA HAI doan cung process/ngay/ca" % db,
                  q("SELECT string_agg(src_id::text, ',' ORDER BY src_id) FROM mes_core.fact_work_calendar")
                  == ["5000,5001,5003,5004,5005,5006,5007"]
                  and q("SELECT count(*) FROM public.t_md_work_calendar_summary WHERE i_state='DELETED'") == ["1"])
            check("%s lich: so phut = giay/60 cua MES, nghi/tang ca rieng" % db,
                  q("SELECT string_agg(src_id||':'||(minutes::float8)::text||':'||(rest_minutes::float8)::text||':'"
                    "||(over_minutes::float8)::text, ',' ORDER BY src_id) FROM mes_core.fact_work_calendar "
                    "WHERE src_id IN (5000, 5001, 5003, 5004)")
                  == ["5000:210:30:0,5001:240:0:0,5003:-10:30:0,5004:1440:30:0"])
            check("%s lich: am/qua 24 gio danh dau, dung 86400 van hop le" % db,
                  q("SELECT string_agg(src_id||':'||is_valid||':'||coalesce(invalid_reason,'-'), ',' ORDER BY src_id) "
                    "FROM mes_core.fact_work_calendar")
                  == ["5000:true:-,5001:true:-,5003:false:minutes_am,5004:true:-,5005:false:qua_24_gio,"
                      "5006:true:-,5007:true:-"])
            check("%s lich: line qua process, mo coi thi NULL, i_type NULL giu NULL" % db,
                  q("SELECT string_agg(src_id||':'||coalesce(line_id::text,'-')||':'||coalesce(line_code,'-')||':'"
                    "||coalesce(process_code,'-')||':'||date||':'||shift||':'||coalesce(calendar_type,'-')||':'||state, ',' "
                    "ORDER BY src_id) FROM mes_core.fact_work_calendar WHERE src_id IN (5000, 5006, 5007)")
                  == ["5000:1:L01:P1:2026-09-17:D001001:D045001:RUNNING,5006:-:-:-:2026-09-17:D001001:D045001:RUNNING,"
                      "5007:2:L01:P1:2026-09-18:D001001:-:HIDDEN"])
            check("%s lich: gio trong ngay va moc day du" % db,
                  q("SELECT start_time||'|'||end_time||'|'||start_at||'|'||end_at FROM mes_core.fact_work_calendar "
                    "WHERE src_id=5001") == ["07:30:00|11:30:00|2026-09-17 07:30:00|2026-09-17 11:30:00"]
                  and q("SELECT count(*) FROM mes_core.fact_work_calendar WHERE src_id=5007 AND start_at IS NULL") == ["1"])
            check("%s lich khong co cot nhat ky nguoi khai" % db,
                  q("SELECT count(*) FROM information_schema.columns WHERE table_schema='mes_core' AND "
                    "table_name='fact_work_calendar' AND column_name LIKE 'i\\_%'") == ["0"])
            check("%s lich: stats %s" % (db, {k: v for k, v in st.items() if k.startswith("calendar")}),
                  st.get("calendar_rows") == 7 and st.get("calendar_invalid") == {"minutes_am": 1, "qua_24_gio": 1}
                  and st.get("calendar_line_orphan") == 1 and st.get("calendar_type_null") == 1
                  and st.get("calendar_multi_segment") == 1 and st.get("calendar_minutes") == (1, 1)
                  and st.get("calendar_line_days") == 2 and st.get("calendar_lines") == 2
                  and st.get("calendar_coverage") == (1, 2))
            # Kiem tra nhap kho
            check("%s kiem tra: bo DELETED, giu HIDDEN va dong trong" % db,
                  q("SELECT string_agg(src_id||':'||coalesce(date::text,'-')||':'||coalesce(qty::text,'-')||':'"
                    "||coalesce(sample_qty::text,'-')||':'||coalesce(ng_qty::text,'-')||':'||coalesce(qc_result,'-')||':'"
                    "||coalesce(remark,'-')||':'||state, ',' ORDER BY src_id) FROM mes_core.fact_inspection")
                  == ["6000:2026-09-17:100:10:2:D024002:goi [so-dien-thoai]:RUNNING,6002:2026-09-17:3:10:5:D024003:-:HIDDEN,"
                      "6003:-:-:-:-:-:-:RUNNING,6004:2026-09-17:5:5:0:D024001:-:RUNNING"])
            # B03f2b-2: vat tu / NCC theo ke hoach, theo nhan khi khong co ke hoach; khong dung t_md_gr_planning
            got = q("SELECT string_agg(concat_ws(':', src_id, inspect_kind, coalesce(parent_src_id::text, '-'), "
                    "coalesce(plan_id::text, '-'), coalesce(plan_no, '-'), coalesce(object_type, '-'), "
                    "coalesce(move_type, '-'), material_id, material_code, material_name, coalesce(unit, '-'), "
                    "material_source, coalesce(partner_code, '-'), coalesce(partner_name, '-'), "
                    "coalesce(pur_order_no, '-')), ',' ORDER BY src_id) FROM mes_core.fact_inspection")
            check("%s kiem tra: vat tu/NCC theo ke hoach, theo nhan khi khong ke hoach, noi theo id %s" % (db, got),
                  got == ["6000:plan:-:6900:GR6900:D020001:purchase:40:M1:m1:-:gr_plan:PT60:Cong ty A:PUR6900,"
                          "6002:plan:-:6901:GR6901:D020003:production:43:M5:m5:KG:gr_plan:-:-:-,"
                          "6003:plan:-:6900:GR6900:D020001:purchase:40:M1:m1:-:gr_plan:PT60:Cong ty A:PUR6900,"
                          "6004:label:6000:-:-:-:-:41:M1:m1b:-:t_label:PT61:Cong ty B:-"])
            check("%s kiem tra: dung cot, khong tep/duyet/ghi chu ke hoach/nguoi" % db,
                  q("SELECT string_agg(column_name, ',' ORDER BY ordinal_position) FROM information_schema.columns "
                    "WHERE table_schema='mes_core' AND table_name='fact_inspection'")
                  == ["factory,src_id,inspection_time,date,qty,sample_qty,ng_qty,qc_result,remark,inspect_kind,"
                      "parent_src_id,plan_id,plan_no,object_type,move_type,material_id,material_code,material_name,unit,"
                      "material_source,partner_code,partner_name,pur_order_no,state,partner_id,first_time,first_date,"
                      "action,app_status,sorted_qty,first_ng"])
            check("%s kiem tra khong co danh tinh nguoi kiem" % db,
                  q("SELECT count(*) FROM information_schema.columns WHERE table_schema='mes_core' AND "
                    "table_name='fact_inspection' AND (column_name LIKE 'user%' OR column_name LIKE 'i\\_usr%')") == ["0"])
            check("%s kiem tra: stats %s" % (db, {k: v for k, v in st.items() if k.startswith("inspection")}),
                  st.get("inspection_by_result") == {"D024001": 1, "D024002": 1, "D024003": 1, "<NULL>": 1}
                  and st.get("inspection_date_null") == 1 and st.get("inspection_ng_gt_qty") == 1
                  and st.get("inspection_kind") == {"plan": 3, "label": 1}
                  and st.get("inspection_material_source") == {"gr_plan": 3, "t_label": 1}
                  and st.get("inspection_key_diff") == (0, 0) and st.get("inspection_purchase_no_partner") == 0
                  and st.get("inspection_by_move") == {"purchase": (2, 2), "production": (1, 0), "<NULL>": (1, 1)}
                  and st.get("inspection_label_drift") == (0, 0, 0))
            # Ton cuoi ky (B03e1)
            # DJVN: dong kho 2026-05 truoc moc go-live -> khong co; TMS cung thang van giu
            wh05 = "" if fac == "DJVN1" else "warehouse:2026-05:M1:WH1:EA:false:100:1:false,"
            check("%s ton: gom dung khoa, bo DELETED, giu HIDDEN, khu nhan trung, don vi chuan hoa/suy, moc go-live, "
                  "is_latest theo scope" % db,
                  q("SELECT string_agg(scope||':'||month||':'||material_code||':'||location||':'||unit||':'||unit_filled"
                    "||':'||closing_qty||':'||src_rows||':'||is_latest, ',' ORDER BY scope COLLATE \"C\", month, "
                    "material_code COLLATE \"C\", location COLLATE \"C\", unit COLLATE \"C\") "
                    "FROM mes_core.fact_stock_month")
                  == ["line:2026-07:M4:L01:KG:false:2:1:false,line:2026-08:M1:L01:EA:false:40:2:true,"
                      "line:2026-08:M1:L02:EA:true:-2:1:true,line:2026-08:M4:L01::false:3:1:true,"
                      "line:2026-08:M4:L01:EA:false:1:1:true,line:2026-08:M5:L03:KG:true:4:1:true,"
                      "line:2026-08:M6:L01:BA:false:5:1:true,"
                      "maintenance:2026-06:id:99:MT1:EA:false:0:1:false,"
                      "maintenance:2026-07:id:99:MT1:EA:false:4:1:true,"
                      "supplier:2026-07:M1:PT60:KG:false:4:1:false,supplier:2026-08:M1:PT60:KG:false:11.25:2:true," + wh05 +
                      "warehouse:2026-07:M1:WH1:EA:false:7:1:false,warehouse:2026-08:M1:WH1::false:3:1:true,"
                      "warehouse:2026-08:M1:WH1:EA:false:10:1:true,warehouse:2026-08:M1:WH2:EA:false:1:1:true,"
                      "warehouse:2026-08:M2:WH1:PCS:false:6:2:true"])
            check("%s ton: month_start, ten/ma vat tu tu raw, factory" % db,
                  q("SELECT month_start||'|'||material_id||'|'||material_name||'|'||factory FROM mes_core.fact_stock_month "
                    "WHERE scope='warehouse' AND material_code='M1' AND unit='EA' AND location='WH1' AND month='2026-08'")
                  == ["2026-08-01|40|Vat tu 1|%s" % fac])
            # Moi tong theo scope. Raw kho khong DELETED = 182; core bo 5 + 50 (7001, 7009 nhan trung) va, o DJVN, 100
            # (7008 truoc moc go-live) -> 127 / 27. Khong co 999 cua dong DELETED.
            check("%s ton: tong closing_qty kho" % db,
                  q("SELECT sum(closing_qty) FROM mes_core.fact_stock_month WHERE scope='warehouse'")
                  == ["27" if fac == "DJVN1" else "127"]
                  and q("SELECT sum(closing_qty) FROM public.t_stock_closing_report_closing_qty "
                        "WHERE i_state <> 'DELETED'") == ["182"])
            check("%s ton: dung cot, khong nhan/lot/bin/zone/current_qty/nhat ky" % db,
                  q("SELECT string_agg(column_name, ',' ORDER BY ordinal_position) FROM information_schema.columns "
                    "WHERE table_schema='mes_core' AND table_name='fact_stock_month'")
                  == ["factory,scope,month,month_start,material_id,material_code,material_name,location,unit,"
                      "unit_filled,closing_qty,src_rows,is_latest"])
            n_wh = 5 if fac == "DJVN1" else 6
            check("%s ton: stats %s" % (db, {k: v for k, v in st.items() if k.startswith("stock")}),
                  st.get("stock_by_scope") == {"warehouse": (n_wh, n_wh + 1, n_wh + 1), "line": (7, 8, 8),
                                               "supplier": (2, 3, 3), "maintenance": (2, 2, 2)}
                  and st.get("stock_latest") == {"warehouse": "2026-08", "line": "2026-08", "supplier": "2026-08",
                                                 "maintenance": "2026-07"}
                  and st.get("stock_nonpositive") == {"warehouse": (0, 0), "line": (1, 0), "supplier": (0, 0),
                                                      "maintenance": (0, 1)}
                  and st.get("stock_unit_empty") == {"warehouse": 1, "line": 1, "supplier": 0, "maintenance": 0}
                  and st.get("stock_unit_filled_rows") == {"warehouse": 0, "line": 2, "supplier": 0, "maintenance": 0}
                  # B03y: 7106 (M5) tu danh muc, 7102 (M1) tu dong line khac
                  and st.get("stock_unit_filled_catalog") == {"warehouse": 0, "line": 1, "supplier": 0,
                                                              "maintenance": 0}
                  and st.get("stock_unit_filled_line") == {"warehouse": 0, "line": 1, "supplier": 0, "maintenance": 0}
                  and st.get("stock_unit_empty_rows") == {"warehouse": 1, "line": 1, "supplier": 0, "maintenance": 0}
                  and st.get("stock_unit_odd") == {"line": {"BA": 1}}
                  and st.get("stock_dup") == {"line": (1, 1, "20"), "maintenance": (0, 0, "0")}
                  # gia cong: 1 nhom trung khoa (7200/7198), bo 1 dong, khac so luong (1.5 vs 9)
                  and st.get("stock_supplier_dup") == (1, 1, 1)
                  # LB1 thang 08: 7000 (10), 7001 (5), 7009 'LB1 ' (50) khac so luong -> dem la nhan trung khac noi dung
                  and st.get("stock_label_dup") == {"warehouse": (1, 2, 1)}
                  and st.get("stock_before_go_live") == ({"warehouse": {"2026-05": 1}} if fac == "DJVN1" else {}))
            # Ton theo nhan (B03e3): 9000/9005 DELETED, 9006 trung nhan 9001 (id lon hon) -> 4 dong
            bgl = "true" if fac == "DJVN1" else "false"
            got = q("SELECT string_agg(concat_ws(':', src_id, label_id, coalesce(label_no, '-'), "
                    "coalesce(plan_id::text, '-'), coalesce(material_id::text, '-'), coalesce(material_code, '-'), "
                    "coalesce(material_name, '-'), coalesce(material_source, '-'), coalesce(unit, '-'), bin_code, bin_name, "
                    "stock_status, blocked::text, operation_type, gr_qty, total_gi_qty, stock_qty, before_go_live::text, "
                    "state, as_of, "
                    "factory), ',' ORDER BY src_id) FROM mes_core.fact_stock_onhand")
            # B03e3c: vat tu theo nhan (9002 nhan DELETED -> M1 khac ke hoach M5; 9003 -> M2 khong con qua lan xuat),
            # 9007 chi tiet nha may khac -> du phong ke hoach nhap; 9004 nhan khong tro chi tiet -> NULL
            check("%s ton nhan: mot dong/nhan song, vat tu theo nhan / du phong ke hoach nhap, so MES %s" % (db, got),
                  got == ["9001:9001:LB9001:800:43:M5:m5:t_label:KG:B1:Bin 1:D025001:false:D026001:10:0:10:false:RUNNING:"
                      "2026-09-18:%s,"
                      "9002:9002:-:800:40:M1:m1:t_label:-:B1:Bin 1:D025001:false:D026006:5:1:7.5:false:HIDDEN:"
                      "2026-09-18:%s,"
                      "9003:9003:LBX3:-:42:M2:m2:t_label:-:B1:Bin 1:D025002:true:D026005:6:3:3:false:RUNNING:"
                      "2026-09-18:%s,"
                      "9004:9004:-:-:-:-:-:-:-:B1:Bin 1:D025001:false:D026001:4:0:4:%s:RUNNING:2026-09-18:%s,"
                      "9007:9007:-:800:43:M5:m5:gr_plan:KG:B1:Bin 1:D025001:false:D026001:2:0:2:false:RUNNING:"
                      "2026-09-18:%s"
                      % (fac, fac, fac, bgl, fac, fac)])
            check("%s ton nhan: gio nhap/xuat giu timestamp" % db,
                  q("SELECT gr_date||'|'||coalesce(last_gi_date::text, '-') FROM mes_core.fact_stock_onhand WHERE src_id=9003")
                  == ["2026-09-01 08:00:00|2026-09-11 09:00:00"])
            check("%s ton nhan: dung cot, khong nguoi nhap/xuat/ghi" % db,
                  q("SELECT string_agg(column_name, ',' ORDER BY ordinal_position) FROM information_schema.columns "
                    "WHERE table_schema='mes_core' AND table_name='fact_stock_onhand'")
                  == ["factory,as_of,src_id,label_id,label_no,plan_id,material_id,material_code,material_name,"
                      "material_source,unit,bin_code,bin_name,stock_status,blocked,operation_type,gr_date,gr_qty,"
                      "total_gi_qty,stock_qty,last_gi_date,before_go_live,state"])
            oh = {k: v for k, v in st.items() if k.startswith("onhand")}
            check("%s ton nhan: stats %s" % (db, oh),
                  st.get("onhand_rows") == (5, 5)
                  # BLOCKED tach rieng; khong co 999/50 cua dong DELETED / nhan trung
                  and st.get("onhand_by_status") == {"D025001": (4, "23.5"), "D025002": (1, "3")}
                  and st.get("onhand_key_diff") == (0, 0) and st.get("onhand_label_dup") == (1, 1)
                  and st.get("onhand_identity") == {"D026006": (1, "-3.5")}
                  and st.get("onhand_material_source") == {"t_label": 3, "gr_plan": 1, "<NULL>": 1}
                  and st.get("onhand_no_material") == (1, 1, "4") and st.get("onhand_no_label") == (0, 0, "0")
                  and st.get("onhand_label_miss") == {"chi_tiet_null": (1, 1, "4"), "chi_tiet_mo_coi": (1, 1, "2")}
                  and "onhand_gi_conflict" not in st
                  and st.get("onhand_before_go_live") == ((1, 1, "4") if fac == "DJVN1" else (0, 0, "0"))
                  # LB9001 khop nhap 10; LBX3: gr 6 khong co dong nhap, total_gi 3 != xuat 2 (8101 mang nhan khac)
                  and st.get("onhand_vs_move") == (2, 2, 1, 1))
            # fact_stock_move giu vat tu theo ke hoach; 8100/8101 (nhan 9003 -> M2, ke hoach 810 -> M1) chi dem
            check("%s nhap/xuat: vat tu theo nhan khac ke hoach chi dem %s" % (db, st.get("move_label_diff")),
                  st.get("move_label_diff") == {"GR": (0, 0), "GI": (2, 0), "RT": (0, 0)}
                  and q("SELECT string_agg(src_id || ':' || material_code, ',' ORDER BY src_id) FROM "
                        "mes_core.fact_stock_move WHERE kind = 'GI'") == ["8100:M1,8101:M1"])
            # Nhat ky thao tac (B03f2a): date = ngay VN cua MES, start_time giu UTC, ms giu so MES; DJVN bo 11002
            ua02 = "" if fac == "DJVN1" else "11002:2026-05-31 03:00:00:2026-05-31:nv1@dongjin.test:PG1:GET:SEARCH:120,"
            got = q("SELECT string_agg(right(src_id::text, 5)||':'||start_time||':'||date||':'||user_id||':'"
                    "||coalesce(page_id,'-')||':'||method||':'||action_type||':'||ms, ',' ORDER BY src_id) "
                    "FROM mes_core.fact_user_action")
            check("%s nhat ky: ngay VN (khong start_time::date), moc go-live theo ngay VN, so MES %s" % (db, got),
                  got == ["11000:2026-09-16 23:30:00:2026-09-17:nv1@dongjin.test:PG1:GET:SEARCH:120,"
                          "11001:2026-09-17 02:00:00:2026-09-17:nv1@dongjin.test:-:POST:CREATE:500," + ua02 +
                          "11003:2026-05-31 18:00:00:2026-06-01:nv1@dongjin.test:PG1:GET:SEARCH:120,"
                          "11004:2026-09-17 02:00:00:2026-09-18:nv2@dongjin.test:PG1:GET:SEARCH:120"])
            check("%s nhat ky: dung cot, khong URL/MAC/tham so/dia chi may/request id" % db,
                  q("SELECT string_agg(column_name, ',' ORDER BY ordinal_position) FROM information_schema.columns "
                    "WHERE table_schema='mes_core' AND table_name='fact_user_action'")
                  == ["factory,src_id,start_time,date,user_id,page_id,group_page_id,widget_id,method,action_type,ms"]
                  and q("SELECT count(*) FROM public.t_user_action_log WHERE i_url LIKE %s AND i_param LIKE %s"
                        % (lr._lit(SENT + "%"), lr._lit(SENT + "%"))) == ["5"])
            um = {"2026-06": 1, "2026-09": 3} if fac == "DJVN1" else {"2026-05": 1, "2026-06": 1, "2026-09": 3}
            check("%s nhat ky: stats %s" % (db, {k: v for k, v in st.items() if k.startswith("ua_")}),
                  st.get("ua_by_month") == um and st.get("ua_raw_by_month") == um and st.get("ua_key_diff") == (0, 0)
                  and st.get("ua_tz_diff") == 1 and st.get("ua_ms_diff") == 1 and st.get("ua_users") == 2
                  and st.get("ua_page_null") == 1
                  and (st.get("fact_before_go_live") or {}).get("fact_user_action/t_user_action_log")
                  == ({"2026-05": 1} if fac == "DJVN1" else None))
            # Bao tri (B03f2b): may qua bang noi (12000 -> may 31, KHONG may 30 trung so), ngay rong/rac -> NULL,
            # is_future theo ngay anh chup 2026-09-18, DJVN bo 12003 (truoc moc)
            pm03 = "" if fac == "DJVN1" else "12003:2026-05-20:2026-05-20:false:false:31:EQ31:-:50:D037001:RUNNING,"
            got = q("SELECT string_agg(concat_ws(':', src_id, coalesce(date::text, '-'), coalesce(plan_date::text, '-'), "
                    "coalesce(is_future::text, '-'), done::text, coalesce(equipment_id::text, '-'), coalesce(equipment_code, '-'), "
                    "coalesce(line_code, '-'), coalesce(pm_schedule_id::text, '-'), coalesce(pm_type, '-'), state), ',' "
                    "ORDER BY src_id) FROM mes_core.fact_maintenance")
            check("%s bao tri: may qua bang noi, ngay, is_future, moc go-live %s" % (db, got),
                  got == ["12000:2026-09-10:2026-09-10:false:true:31:EQ31:-:50:D037001:RUNNING,"
                          "12001:-:-:-:false:30:EQ30:L01:51:D037003:RUNNING,"
                          "12002:2028-01-05:2028-01-05:true:false:31:EQ31:-:50:D037001:RUNNING," + pm03 +
                          "12005:2026-09-12:2026-09-12:false:false:-:-:-:-:-:RUNNING,"
                          "12006:-:2026-09-13:-:false:999:-:-:50:D037001:RUNNING,"
                          "12007:2026-09-11:2026-09-11:false:false:31:EQ31:-:50:D037001:HIDDEN,"
                          "12008:2028-01-05:2028-01-05:true:false:31:EQ31:-:50:D037001:RUNNING,"
                          "12009:2026-09-14:-:false:false:31:EQ31:-:50:D037001:RUNNING"])
            check("%s bao tri: pm_no/app/lich/noi dung da che/request" % db,
                  q("SELECT concat_ws('|', pm_no, app_status, maintenance_equipment_id, plan_code, pm_cycle, pm_content, "
                    "request_id, factory) FROM mes_core.fact_maintenance WHERE src_id = 12000")
                  == ["PM0001|D018003|30|PLAN50|D038004|goi [so-dien-thoai] hoac [email]|7|%s" % fac])
            check("%s bao tri: 0 dong lay may theo id bang noi (bay trung so)" % db,
                  q("SELECT count(*) FROM mes_core.fact_maintenance WHERE equipment_id = maintenance_equipment_id") == ["0"])
            check("%s bao tri: dung cot, khong tep/duyet/phong ban/nguoi" % db,
                  q("SELECT string_agg(column_name, ',' ORDER BY ordinal_position) FROM information_schema.columns "
                    "WHERE table_schema='mes_core' AND table_name='fact_maintenance'")
                  == ["factory,src_id,pm_no,date,plan_date,is_future,done,app_status,maintenance_equipment_id,"
                      "equipment_id,equipment_code,equipment_name,line_code,pm_schedule_id,plan_code,pm_type,pm_cycle,"
                      "pm_content,request_id,state,line_id"])
            check("%s bao tri: stats %s" % (db, {k: v for k, v in st.items() if k.startswith("pm_")}),
                  st.get("pm_key_diff") == (0, 0) and st.get("pm_no_equipment") == (1, 1)
                  and st.get("pm_date_null") == 2 and st.get("pm_done") == 1 and st.get("pm_no_schedule") == 1
                  and st.get("pm_bad_plan_date") == 2 and st.get("pm_future") == 2
                  and st.get("pm_no_dup") == (2, 2) and st.get("pm_same_dup") == (1, 1)
                  and (st.get("fact_before_go_live") or {}).get("fact_maintenance/t_pm_result")
                  == ({"2026-05": 1} if fac == "DJVN1" else None))
            # Nguoi truc (B27c): line x ngay, DISTINCT nguoi, nguoi hai line dem ca hai, DELETED bo, moc go-live DJVN
            wf05 = "" if fac == "DJVN1" else "1:L01:2026-05-31:1:1:D001004,"
            got = q("SELECT string_agg(concat_ws(':', line_id, coalesce(line_code, '-'), date, headcount, src_rows, shifts), "
                    "',' ORDER BY line_id, date) FROM mes_core.fact_line_workforce")
            check("%s nguoi truc: line x ngay, DISTINCT nguoi, nguoi hai line, moc %s" % (db, got),
                  got == [wf05 + "1:L01:2026-09-17:2:3:D001004,D001005,3:L03:2026-09-17:1:1:D001004,"
                          "3:L03:2026-09-18:1:1:D001004"])
            check("%s nguoi truc: chi cot dem, khong cot nguoi" % db,
                  q("SELECT string_agg(column_name, ',' ORDER BY ordinal_position) FROM information_schema.columns "
                    "WHERE table_schema='mes_core' AND table_name='fact_line_workforce'")
                  == ["factory,line_id,line_code,date,headcount,src_rows,shifts"])
            # Do phu: 1000/1001/1006 (line 1 ngay 17, qty 1 + 50 + 1) co nguoi truc, 1002 (line 2) khong
            check("%s nguoi truc: stats %s" % (db, {k: v for k, v in st.items() if k.startswith("wf_")}),
                  st.get("wf_rows") == (3 if fac == "DJVN1" else 4) and st.get("wf_key_diff") == (0, 0)
                  and st.get("wf_src_rows") == (("5", 5) if fac == "DJVN1" else ("6", 6))
                  and st.get("wf_line_code_null") == 0 and st.get("wf_scan_cover") == (3, 4)
                  and st.get("wf_qty_cover") == ("52", "53")
                  and (st.get("fact_before_go_live") or {}).get("fact_line_workforce/t_md_daily_workforce_info")
                  == ({"2026-05": 1} if fac == "DJVN1" else None))
        check("khong dung tms_review", schemas("tms_review") == set())
        check("khong dung _loading", schemas("raw_tms_20260919_loading") == set())
        check("khong dung ban cu hon", schemas("raw_tms_20260917") == set())

        # Dung lai -> giong het
        snap = {db: snapshot(db) for db in dbs.values()}
        check("dung lan 2 -> 0", bc.main(["--dest", tmp]) == 0)
        for db in dbs.values():
            check("%s lan 2 giong lan 1" % db, snapshot(db) == snap[db])

        # B03f2a dot bien nhat ky thao tac (DJVN: co moc go-live)
        dj = dbs["DJVN"]
        # (u1) SQL lay ngay theo start_time::date (UTC) thay vi ngay VN -> --check doc lap phai SAI
        sql_u1 = tempfile.mkdtemp(prefix="sun_test_ua_sql_")
        try:
            for f in bc.sql_files():
                with open(f, encoding="utf-8") as fh:
                    txt = fh.read()
                if os.path.basename(f) == "core_95_user_action.sql":
                    new = txt.replace("u.i_action_date::date           AS date", "u.i_start_time_request::date AS date")
                    check("(u1) da doi bieu thuc ngay trong core_95", new != txt)
                    txt = new
                with open(os.path.join(sql_u1, os.path.basename(f)), "w", encoding="utf-8") as fh:
                    fh.write(txt)
            bc.build_db(dj, "DJVN1", sql_dir=sql_u1)
        finally:
            shutil.rmtree(sql_u1, ignore_errors=True)
        errs = bc.check_db(dj, "DJVN1")
        check("(u1) date = start_time::date -> --check SAI %s" % errs,
              any("fact_user_action lech phep tinh lai doc lap" in e for e in errs)
              and any("fact_user_action con 1 dong ngay truoc moc" in e for e in errs))
        # (u2) lan dung bo moc go-live cua nhat ky (--check van dung fact_filter that) -> SAI
        _ff = bc.fact_filter
        bc.fact_filter = lambda t, f: bc._fact_base(t) if t == "fact_user_action" else _ff(t, f)
        try:
            bc.build_db(dj, "DJVN1")
        finally:
            bc.fact_filter = _ff
        errs = bc.check_db(dj, "DJVN1")
        check("(u2) bo moc go-live -> --check SAI %s" % errs,
              any("fact_user_action lech raw theo thang" in e and "2026-05 core 1 != raw 0" in e for e in errs)
              and any("fact_user_action lech phep tinh lai doc lap" in e for e in errs)
              and any("fact_user_action con 1 dong ngay truoc moc" in e for e in errs))
        # (u3) sua tay core: doi email / ms, them cot URL -> SAI; loi khong duoc in email ra log
        check("(u3) dung lai DJVN sach", bc.main(["--dest", tmp, "--source", "DJVN"]) == 0 and bc.check_db(dj, "DJVN1") == [])
        lr.psql("UPDATE mes_core.fact_user_action SET user_id = 'la@dongjin.test' WHERE right(src_id::text, 5) = '11004'", dj)
        lr.psql("UPDATE mes_core.fact_user_action SET ms = ms + 1 WHERE right(src_id::text, 5) = '11000'", dj)
        lr.psql("ALTER TABLE mes_core.fact_user_action ADD COLUMN url text", dj)
        errs = bc.check_db(dj, "DJVN1")
        check("(u3) sua tay email/ms, cot URL -> SAI %s" % errs,
              any("fact_user_action lech phep tinh lai doc lap" in e and "2 dong chi co o core" in e for e in errs)
              and any("cot cam" in e and "fact_user_action.url" in e for e in errs)
              and not any("@" in e for e in errs))
        check("(u3) dung lai DJVN sach", bc.main(["--dest", tmp, "--source", "DJVN"]) == 0 and bc.check_db(dj, "DJVN1") == [])

        # B03f2b dot bien bao tri. (p1) noi bua maintenance_equipment_id = id may -> --check doc lap phai SAI
        sql_p1 = tempfile.mkdtemp(prefix="sun_test_pm_sql_")
        try:
            for f in bc.sql_files():
                with open(f, encoding="utf-8") as fh:
                    txt = fh.read()
                if os.path.basename(f) == "core_65_maintenance.sql":
                    new = txt.replace("ON eq.i_equipment_id_id = me.equipment_id AND eq.i_factory_code = me.equipment_factory_code",
                                      "ON eq.i_equipment_id_id = p.maintenance_equipment_id "
                                      "AND eq.i_factory_code = p.equipment_factory_code")
                    check("(p1) da doi phep noi may trong core_65", new != txt)
                    txt = new
                with open(os.path.join(sql_p1, os.path.basename(f)), "w", encoding="utf-8") as fh:
                    fh.write(txt)
            bc.build_db(dj, "DJVN1", sql_dir=sql_p1)
        finally:
            shutil.rmtree(sql_p1, ignore_errors=True)
        errs = bc.check_db(dj, "DJVN1")
        check("(p1) noi bua id bang noi = id may -> --check SAI %s" % errs,
              any("fact_maintenance lech phep tinh lai doc lap" in e for e in errs))
        # (p2) sua tay may / xoa phieu / them cot tep dinh kem -> SAI
        check("(p2) dung lai DJVN sach", bc.main(["--dest", tmp, "--source", "DJVN"]) == 0 and bc.check_db(dj, "DJVN1") == [])
        lr.psql("UPDATE mes_core.fact_maintenance SET equipment_id = 30 WHERE src_id = 12000", dj)
        lr.psql("DELETE FROM mes_core.fact_maintenance WHERE src_id = 12007", dj)
        lr.psql("ALTER TABLE mes_core.fact_maintenance ADD COLUMN attached_file_pks text", dj)
        errs = bc.check_db(dj, "DJVN1")
        check("(p2) sua tay may, xoa phieu, cot tep -> SAI %s" % errs,
              any("fact_maintenance lech phep tinh lai doc lap" in e and "1 dong chi co o core" in e
                  and "2 dong chi co o raw" in e for e in errs)
              and any("fact_maintenance 7 dong != t_pm_result 8 dong" in e for e in errs)
              and any("cot cam" in e and "fact_maintenance.attached_file_pks" in e for e in errs))
        # (p3) chen trung mot phieu (join nhan dong) -> src_id trung
        check("(p3) dung lai DJVN sach", bc.main(["--dest", tmp, "--source", "DJVN"]) == 0 and bc.check_db(dj, "DJVN1") == [])
        lr.psql("INSERT INTO mes_core.fact_maintenance SELECT * FROM mes_core.fact_maintenance WHERE src_id = 12000", dj)
        errs = bc.check_db(dj, "DJVN1")
        check("(p3) phieu nhan dong -> SAI %s" % errs, any("fact_maintenance trung src_id: 1 dong thua" in e for e in errs))
        check("(p3) dung lai DJVN sach", bc.main(["--dest", tmp, "--source", "DJVN"]) == 0 and bc.check_db(dj, "DJVN1") == [])
        # (p4) sua tay cac cot moi duoc so (reviewer): line_code, pm_cycle, app_status, request_id, is_future
        lr.psql("UPDATE mes_core.fact_maintenance SET line_code = 'LX' WHERE src_id = 12001", dj)
        lr.psql("UPDATE mes_core.fact_maintenance SET pm_cycle = 'D038001', app_status = 'D018002' WHERE src_id = 12000", dj)
        lr.psql("UPDATE mes_core.fact_maintenance SET request_id = 99, is_future = true WHERE src_id = 12007", dj)
        errs = bc.check_db(dj, "DJVN1")
        check("(p4) sua tay line/chu ky/duyet/yeu cau/is_future -> SAI %s" % errs,
              any("fact_maintenance lech phep tinh lai doc lap" in e and "3 dong chi co o core" in e for e in errs))
        # (p5) kieu date lech -> bao kieu, --check khong vang loi psql o buoc so doc lap
        lr.psql("ALTER TABLE mes_core.fact_maintenance ALTER COLUMN date TYPE text", dj)
        try:
            errs = bc.check_db(dj, "DJVN1")
            check("(p5) date thanh text -> bao kieu, khong so doc lap %s" % errs,
                  any("fact_maintenance.date kieu text" in e for e in errs)
                  and not any("lech phep tinh lai doc lap" in e and "fact_maintenance" in e for e in errs))
        except bc.CoreError as e:
            check("(p5) date thanh text khong duoc vang CoreError: %s" % str(e)[-200:], False)
        check("(p5) dung lai DJVN sach", bc.main(["--dest", tmp, "--source", "DJVN"]) == 0 and bc.check_db(dj, "DJVN1") == [])

        # B03f2b-2 dot bien kiem nhap kho. (i1) noi danh muc vat tu theo MA (M1 trung ma 40/41) -> phinh dong -> SAI
        sql_i1 = tempfile.mkdtemp(prefix="sun_test_insp_sql_")
        try:
            for f in bc.sql_files():
                with open(f, encoding="utf-8") as fh:
                    txt = fh.read()
                if os.path.basename(f) == "core_60_inspection.sql":
                    new = txt.replace("ON m.i_material_master_id = CASE WHEN pr.inspection_id IS NOT NULL THEN p.material_id "
                                      "ELSE d.i_material_id END",
                                      "ON m.i_code = (SELECT x.i_code FROM public.t_md_material_master x WHERE "
                                      "x.i_material_master_id = CASE WHEN pr.inspection_id IS NOT NULL THEN p.material_id "
                                      "ELSE d.i_material_id END AND x.i_factory_code = i.i_factory_code)")
                    check("(i1) da doi phep noi vat tu trong core_60", new != txt)
                    txt = new
                with open(os.path.join(sql_i1, os.path.basename(f)), "w", encoding="utf-8") as fh:
                    fh.write(txt)
            bc.build_db(dj, "DJVN1", sql_dir=sql_i1)
        finally:
            shutil.rmtree(sql_i1, ignore_errors=True)
        errs = bc.check_db(dj, "DJVN1")
        check("(i1) noi vat tu theo ma -> --check SAI %s" % errs,
              any("fact_inspection lech phep tinh lai doc lap" in e for e in errs)
              and any("fact_inspection trung src_id" in e for e in errs))
        # (i2) sua tay NCC / nguon vat tu / vat tu NULL -> SAI
        check("(i2) dung lai DJVN sach", bc.main(["--dest", tmp, "--source", "DJVN"]) == 0 and bc.check_db(dj, "DJVN1") == [])
        lr.psql("UPDATE mes_core.fact_inspection SET partner_code = 'PT61' WHERE src_id = 6000", dj)
        lr.psql("UPDATE mes_core.fact_inspection SET material_source = 'gr_plan' WHERE src_id = 6004", dj)
        lr.psql("UPDATE mes_core.fact_inspection SET material_code = NULL WHERE src_id = 6002", dj)
        errs = bc.check_db(dj, "DJVN1")
        check("(i2) sua tay NCC/nguon/vat tu -> SAI %s" % errs,
              any("fact_inspection lech phep tinh lai doc lap" in e and "3 dong chi co o core" in e for e in errs)
              and any("fact_inspection.material_code NULL 1" in e for e in errs))
        check("(i2) dung lai DJVN sach", bc.main(["--dest", tmp, "--source", "DJVN"]) == 0 and bc.check_db(dj, "DJVN1") == [])
        # (i3) B03f2c: sua tay inspect_kind / plan_id / unit (cot moi duoc so) -> SAI
        lr.psql("UPDATE mes_core.fact_inspection SET inspect_kind = 'label' WHERE src_id = 6003", dj)
        lr.psql("UPDATE mes_core.fact_inspection SET plan_id = 6901 WHERE src_id = 6000", dj)
        lr.psql("UPDATE mes_core.fact_inspection SET unit = 'EA' WHERE src_id = 6002", dj)
        errs = bc.check_db(dj, "DJVN1")
        check("(i3) sua tay inspect_kind/plan_id/unit -> SAI %s" % errs,
              any("fact_inspection lech phep tinh lai doc lap" in e and "3 dong chi co o core" in e for e in errs))
        check("(i3) dung lai DJVN sach", bc.main(["--dest", tmp, "--source", "DJVN"]) == 0 and bc.check_db(dj, "DJVN1") == [])
        # (i4) B03f2c: kieu cot so sanh lech (material_id thanh text) -> chi bao kieu, khong vang loi psql
        lr.psql("ALTER TABLE mes_core.fact_inspection ALTER COLUMN material_id TYPE text", dj)
        try:
            errs = bc.check_db(dj, "DJVN1")
            check("(i4) material_id thanh text -> bao kieu, khong so doc lap %s" % errs,
                  any("fact_inspection.material_id kieu text" in e for e in errs)
                  and not any("fact_inspection lech phep tinh lai doc lap" in e for e in errs))
        except bc.CoreError as e:
            check("(i4) material_id thanh text khong duoc vang CoreError: %s" % str(e)[-200:], False)
        check("(i4) dung lai DJVN sach", bc.main(["--dest", tmp, "--source", "DJVN"]) == 0 and bc.check_db(dj, "DJVN1") == [])
        session_part(dj, dbs["TMS"])
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


def _count_exec():
    """Dem so tien trinh psql: moi lan mo (lr._run hay phien B05r) goi lr._exec_prefix dung mot lan. n[1] = so lan
    lr.psql theo DB (con lai n[0] - sum la phien B05r)."""
    real, real_psql, n = lr._exec_prefix, lr.psql, [0, {}]

    def wrap():
        n[0] += 1
        return real()

    def psql(sql, db="postgres", **kw):
        n[1][db] = n[1].get(db, 0) + 1
        return real_psql(sql, db, **kw)
    lr._exec_prefix, lr.psql = wrap, psql

    def undo():
        lr._exec_prefix, lr.psql = real, real_psql
    return n, undo


def session_part(dj, other):
    """B05r: check_db giu MOT psql cho DB cua no. `dj` (DJVN) vua dung sach; cay loi tay roi so hai che do."""
    lr.psql("DELETE FROM mes_core.dim_org WHERE ctid IN (SELECT ctid FROM mes_core.dim_org LIMIT 1)", dj)
    lr.psql("UPDATE mes_core.fact_production_scan SET factory = 'XX' WHERE scan_id = 1000", dj)
    lr.psql("ALTER TABLE mes_core.dim_partner ADD COLUMN i_phone text", dj)
    lr.psql("UPDATE mes_core.fact_inspection SET unit = 'EA' WHERE src_id = 6002", dj)
    lr.psql("ALTER TABLE mes_core.fact_inspection ALTER COLUMN material_id TYPE text", dj)
    keep = bc.CHECK_ONE_SESSION
    res = {}
    try:
        for flag in (False, True):
            bc.CHECK_ONE_SESSION = flag
            n, undo = _count_exec()
            st = {}
            t0 = time.time()
            try:
                errs = bc.check_db(dj, "DJVN1", st)
            finally:
                undo()
            # Tien trinh cua rieng DB dang kiem = phien B05r + lr.psql vao DB do (SQL co "\"); lr.psql vao DB khac la
            # _check_reader_acl hoi tung DB co quyen sun_reader (mot cau moi DB, tang theo so DB giu lai)
            own = n[0] - sum(n[1].values()) + n[1].get(dj, 0)
            res[flag] = (errs, st, n[0], own, time.time() - t0)
    finally:
        bc.CHECK_ONE_SESSION = keep
    (e0, s0, n0, o0, t0), (e1, s1, n1, o1, t1) = res[False], res[True]
    print("  B05r DB test: moi cau mot tien trinh %d psql (DB kiem %d) / %.1f s -> mot phien %d psql (DB kiem %d) / "
          "%.1f s" % (n0, o0, t0, n1, o1, t1))
    check("B05r check_db mot phien: DB kiem <= 5 tien trinh psql (%d), tong <= 1/5 truoc (%d / %d)" % (o1, n1, n0),
          o1 <= 5 and n0 >= 5 * n1)
    check("B05r cay loi -> check_db SAI %s" % e1, len(e1) >= 4 and any("i_phone" in e for e in e1)
          and any("factory khac" in e for e in e1) and any("fact_inspection.material_id kieu text" in e for e in e1))
    check("B05r errs giong het hai che do (%d / %d loi)" % (len(e0), len(e1)), e0 == e1)
    check("B05r stats giong het hai che do (%d / %d khoa)" % (len(s0), len(s1)), s0 == s1 and s1)
    check("B05r xong check_db khong con phien", bc._SESSION[0] is None)

    n, undo = _count_exec()
    keep_to = bc.CHECK_CLIENT_TIMEOUT
    try:
        with bc._check_session(dj) as s:
            check("B05r phien mo", s is not None and bc._SESSION[0] is s)
            check("B05r dong rong bi bo nhu lr.psql", bc._psql("SELECT '' UNION ALL SELECT 'x' UNION ALL SELECT ''", dj)
                  == ["x"] == lr.psql("SELECT '' UNION ALL SELECT 'x' UNION ALL SELECT ''", dj))
            n[0] -= 1  # lr.psql doi chieu o dong tren
            big = bc._psql("SELECT g FROM generate_series(1, 200000) g", dj)
            check("B05r ket qua lon doc du (%d dong)" % len(big), len(big) == 200000 and big[-1] == "200000")
            # Moi cau nhu phien moi: SET cua cau truoc (CAL_CHECK_PLAN) khong lan sang cau sau
            bc._psql("SET enable_nestloop = off; SELECT 1", dj)
            got = bc._psql("SHOW enable_nestloop", dj) + bc._psql("SHOW statement_timeout", dj) \
                + bc._psql("SHOW lock_timeout", dj) + bc._psql("SHOW DateStyle", dj)
            check("B05r moi cau reset + head %s" % got, got == ["on", "2min", "10s", "ISO, YMD"])
            # Cau de lai BEGIN khong COMMIT -> ROLLBACK truoc cau sau (khong keo transaction/ghi sang), khong WARNING
            err0 = os.fstat(s.err.fileno()).st_size
            check("B05r BEGIN bo ngo van tra ket qua",
                  bc._psql("BEGIN; CREATE TEMP TABLE b05r_txn (x int); SELECT 5", dj) == ["5"])
            got = bc._psql("SELECT now() = statement_timestamp()", dj) \
                + bc._psql("SELECT count(*) FROM pg_class WHERE relname = 'b05r_txn'", dj)
            check("B05r BEGIN bo ngo -> da ROLLBACK, cau sau ngoai transaction %s" % got, got == ["t", "0"])
            err = os.pread(s.err.fileno(), 1 << 20, err0).decode("utf-8", "replace")
            check("B05r khong WARNING rac tu ROLLBACK/kiem transaction %r" % err[-200:], "WARNING" not in err)
            # Loi SQL giua chung -> CoreError nhu duong cu, cau sau van chay (phien mo lai)
            try:
                bc._psql("SELECT 1/0", dj)
                check("B05r loi SQL phai CoreError", False)
            except bc.CoreError as e:
                check("B05r loi SQL -> CoreError ro rang: %s" % str(e)[-120:],
                      "division by zero" in str(e) and "psql thoat" in str(e))
            check("B05r cau sau loi van chay", bc._psql("SELECT 42", dj) == ["42"])
            check("B05r sau loi mo lai dung mot phien (%d tien trinh)" % n[0], n[0] == 2)
            # SQL co "\" (vd E'\t' cua _check_claim) -> di duong -c, khong qua stdin psql
            check("B05r SQL co dau \\ van dung", bc._psql("SELECT E'a\\tb' = 'a' || chr(9) || 'b'", dj) == ["t"])
            check("B05r DB khac trong phien -> tien trinh rieng", bc._psql("SELECT current_database()", other)
                  == [other] and n[0] == 4)
            # B05s: hai duong (stdin phien / -c) cho cung ket qua voi ':abc' trong chuoi, ep kieu ::, ':=' cua DO
            for sql, want in (("SELECT ':abc' AS v", [":abc"]), ("SELECT 1::bigint + 1", ["2"]),
                              ("DO $$DECLARE x int; BEGIN x := 1; END$$; SELECT '12:30'::time", ["12:30:00"])):
                a, b = s.query(sql), lr.psql(bc._check_head() + sql, dj)
                check("B05s %r: phien %s = -c %s = %s" % (sql, a, b, want), a == b == want == bc._psql(sql, dj))
            check("B05s phien khong bi dong sau cac cau tren", s.p is not None)
            # B05s tester: ca pha hai duong. b05r_txn DA la bien psql trong phien (\gset cua _TXN_GUARD) -> neu stdin
            # noi suy trong chu thich/dollar-quote/chuoi thi ket qua phien se khac -c.
            for sql, want in (("SELECT 1 AS v -- :b05r_txn", ["1"]), ("SELECT 1 AS v /* :'b05r_txn' */", ["1"]),
                              ("SELECT $$ :b05r_txn $$ AS v", [" :b05r_txn "]),
                              ("SELECT $q$:'b05r_txn'$q$ AS v", [":'b05r_txn'"]),
                              ("SELECT ':b05r_txn' AS v", [":b05r_txn"]),
                              ("SELECT (ARRAY[1,2,3])[1:2]", ["{1,2}"]), ("SELECT (ARRAY[1,2,3])[:2]", ["{1,2}"]),
                              ("SELECT (ARRAY[1,2,3])[2:]", ["{2,3}"]), ("SELECT 'a':: text", ["a"]),
                              ("SELECT '{\"a\":1}'::jsonb ->> 'a'", ["1"]),
                              ("SELECT '{\"a\":\"b\"}'::jsonb ->> 'a'", ["b"]),
                              ("SELECT 'x' AS \"a:b\"", ["x"]), ("SELECT to_char(time '12:30', 'HH24:MI')", ["12:30"]),
                              ("SELECT 'H\u00e0 N\u1ed9i:\ud55c\uad6d' AS v", ["H\u00e0 N\u1ed9i:\ud55c\uad6d"])):
                a, b = s.query(sql), lr.psql(bc._check_head() + sql, dj)
                c = bc._psql(sql, dj)
                check("B05s tester %r: phien %s = -c %s = _psql %s = %s" % (sql, a, b, c, want), a == b == c == want)
            check("B05s tester phien van mo sau ca pha", s.p is not None)
            # B05s: duong -c (SQL co dang bien psql) cung co han phia client
            bc.CHECK_CLIENT_TIMEOUT = 3
            t0 = time.time()
            try:
                bc._psql("SELECT pg_sleep(20), ':abc'", dj)
                check("B05s -c treo phai CoreError", False)
            except bc.CoreError as e:
                dt = time.time() - t0
                check("B05s -c han client -> CoreError sau %.1f s: %s" % (dt, str(e)[-100:]),
                      "han phia client" in str(e) and dt < 3 + 10)
            bc.CHECK_CLIENT_TIMEOUT = keep_to
            # Han phia client: cau treo (pg_sleep dai hon han) -> giet phien, CoreError, khong treo
            bc.CHECK_CLIENT_TIMEOUT = 3
            t0 = time.time()
            try:
                bc._psql("SELECT pg_sleep(60)", dj)
                check("B05r cau treo phai CoreError", False)
            except bc.CoreError as e:
                dt = time.time() - t0
                check("B05r han client -> CoreError sau %.1f s: %s" % (dt, str(e)[-100:]),
                      "han phia client" in str(e) and dt < 3 + bc.KILL_WAIT_SECS + 5)
            bc.CHECK_CLIENT_TIMEOUT = keep_to
            check("B05r sau han client phien mo lai", bc._psql("SELECT 7", dj) == ["7"])
    finally:
        undo()
        bc.CHECK_CLIENT_TIMEOUT = keep_to
    check("B05r ra khoi with -> dong phien", bc._SESSION[0] is None and s.p is None)


def dead_container_part():
    """B03f2c vong 2: container thieu POSTGRES_PASSWORD thoat ngay -> wait_container phai tra False nhanh (< 60 s,
    B20c), khong hoi du 240 lan."""
    cname = "sun_test_" + secrets.token_hex(5)
    try:
        r = sh(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw", IMAGE])
        if r.returncode != 0:
            check("docker run (khong mat khau): " + r.stderr.strip(), False)
            return
        time.sleep(2)
        t0 = time.time()
        ok = fb.wait_container(cname)
        dt = time.time() - t0
        # B20c: la mot lan `docker inspect`, may ban (tang 1 song song) co the mat vai giay; loi can bat la hoi du
        # 240 lan (>= 240 s) -> nguong 60 s van phan biet ro, khong con phu thuoc do tre cua docker CLI
        # B05o: 60 s van hong gia 67,3 s / 69,9 s khi tang 1 chay song song tren 113 (may dung chung ~45
        # container) -> 180 s, van duoi han 240 s cua loi hoi du nen van bat duoc loi that
        check("container chet -> wait_container False trong < 180 s (%s, %.1f s)" % (ok, dt), ok is False and dt < 180)
    finally:
        sh(["docker", "rm", "-f", "-v", cname])


if docker_ok():
    dead_container_part()
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)

restore_env(_ENV0)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
