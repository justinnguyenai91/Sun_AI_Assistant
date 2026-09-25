# -*- coding: utf-8 -*-
"""Kiem thu dung mes_core (B03a): hang rao ten DB, SQL danh sach trang, cot cam, doi ban an toan.

Chay:  python tests/test_build_core.py      (tu thu muc Backend). Khong goi Groq / MES.
Phan (b) can Docker va image sun-postgres: tao container tam `sun_test_<ngau nhien>`, nap schema
fixture (tests/fixtures/raw_dim_schema.sql = pg_dump -s cua raw_tms that) + du lieu gia, xong
`docker rm -f -v` dung ten do. Khong dung toi sun_dw, sun_postgres hay _data.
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
import threading
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

logging.basicConfig(level=logging.WARNING, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
IMAGE = "dthausdockerhub/aichatbox:sun-postgres"
ENV_KEYS = ("DW_PG_EXEC", "DW_PG_USER")
FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "raw_dim_schema.sql")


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

check("7 bang dim", len(bc.DIM_TABLES) == 7 and len(set(bc.DIM_TABLES)) == 7)
check("13 bang fact", bc.FACT_TABLES == ("fact_production_order", "fact_production_scan", "fact_loss_time",
                                         "fact_work_calendar", "fact_inspection", "fact_user_action",
                                         "fact_maintenance", "fact_defect",
                                         "fact_stock_month", "fact_stock_move", "fact_stock_onhand",
                                         "fact_line_workforce", "fact_quality_claim"))
check("20 bang tat ca", len(bc.ALL_TABLES) == 20 and len(set(bc.ALL_TABLES)) == 20)
check("danh sach cot cam 30 ten", len(bc.FORBIDDEN_COLUMNS) == 30
      and {"i_tax_address", "i_full_name", "i_unit_price", "i_person_in_charge", "approval_id"} <= bc.FORBIDDEN_COLUMNS)
# B27b: 7 cot rieng tu cua bang nhan su / sua chua (B27a nap vao raw)
check("cot cam co du 7 ten HR/sua chua", {"i_user_last_name", "i_user_sex", "i_user_hire_day", "i_user_enroll_name",
                                          "i_user_enroll_no", "employee_name", "repair_attached_file_pks"}
      <= bc.FORBIDDEN_COLUMNS)
check("EXPECTED_TYPES chi tro bang fact co that",
      all(k.split(".", 1)[0] in bc.FACT_TABLES for k in bc.EXPECTED_TYPES))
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
      files == ["core_00_begin.sql", "core_05_util.sql", "core_10_dim.sql", "core_20_production.sql",
                "core_30_defect.sql", "core_40_loss.sql", "core_50_calendar.sql", "core_60_inspection.sql",
                "core_65_maintenance.sql", "core_70_stock.sql", "core_80_move.sql", "core_90_onhand.sql",
                "core_93_quality_claim.sql", "core_95_user_action.sql",
                "core_97_workforce.sql", "core_99_swap.sql"])
# clean_text() phai co TRUOC file nao goi no (core_30, core_40), va sau file tao schema (core_00)
check("core_05 nam giua core_00 va cac file dung bang",
      files.index("core_05_util.sql") == 1 and files.index("core_05_util.sql") < files.index("core_30_defect.sql")
      and files.index("core_05_util.sql") < files.index("core_40_loss.sql"))
SQL = bc.load_sql()
low = SQL.lower()
check("SQL co du 16 file", len(files) == 16 and all(("-- >>> %s" % f) in SQL for f in files))
code = "\n".join(ln.split("--", 1)[0] for ln in low.splitlines())  # bo chu thich
check("khong SELECT *", not re.search(r"select\s+\*|\w\.\*", code))
for c in sorted(bc.FORBIDDEN_COLUMNS):
    check("SQL khong nhac cot cam %s" % c, not re.search(r"\b%s\b" % re.escape(c), low))
drops = re.findall(r"drop\s+schema\s+(?:if\s+exists\s+)?([a-z_0-9\"]+)", code)
check("DROP SCHEMA chi 2 ten hang %s" % drops, drops and set(drops) <= {bc.SCHEMA, bc.SCHEMA_NEW})
check("DROP khac chi DROP SCHEMA", len(re.findall(r"\bdrop\b", code)) == len(drops))
check("khong ALTER/DELETE/UPDATE/INSERT/TRUNCATE ngoai RENAME schema",
      re.findall(r"\b(alter|delete|update|insert|truncate)\b", code) == ["alter"]
      and "alter schema mes_core_new rename to mes_core" in re.sub(r"\s+", " ", code))
check("khong tu mo/dong transaction trong SQL",
      not re.search(r"^\s*(begin|commit|rollback|end|start\s+transaction)\b", code, re.M))
created = re.findall(r"create\s+table\s+([a-z_0-9.]+)", code)
check("moi bang tao trong mes_core_new %s" % created,
      sorted(created) == sorted("mes_core_new." + t for t in bc.ALL_TABLES))
# fact_defect va fact_stock_move gop hai nhanh UNION ALL -> 18 lan cho 16 bang (fact_stock_month dat factory o
# cau ngoai) -> 20 lan cho 18 bang; B27c + fact_line_workforce -> 21 lan cho 19 bang; B03o fact_quality_claim (factory o
# cau ngoai cua ba nhanh) -> 22 lan cho 20 bang
check("20 bang co cot factory = :'factory'", len(re.findall(r":'factory'::text\s+as\s+factory\b", code)) == 22)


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
check("FORBIDDEN_BY_TABLE du 61 ten", sum(len(v) for v in bc.FORBIDDEN_BY_TABLE.values()) == 61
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
        # B27c: ma nguoi chi duoc doc DUNG MOT LAN, trong count(DISTINCT ...) cua headcount; bo cho do ra roi quet
        check("workforce doc ma nguoi dung mot lan, trong count(distinct)",
              _body.count("i_hr_employee_id") == 1 and "count(distinct w.i_hr_employee_id) as headcount" in _body)
        _body = _body.replace("count(distinct w.i_hr_employee_id) as headcount", "")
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
check("cal loc bang bien psql", [w.strip() for w in re.findall(r"\bwhere\b([^;()]*);", _cal)] == [":cal_filter"])
check("cal nguon la summary, KHONG phai t_md_work_calendar",
      "from public.t_md_work_calendar_summary c" in _cal and not re.search(r"t_md_work_calendar\b(?!_)", _cal)
      and bc.FACT_SOURCE["fact_work_calendar"] == ("t_md_work_calendar_summary", "c"))
# Ca chia nhieu doan: (process, ngay, ca, loai) KHONG duy nhat -> khong duoc DISTINCT/GROUP BY mat doan
check("cal khong gom doan (khong distinct/group by)", not re.search(r"\bdistinct\b|\bgroup\s+by\b", _cal))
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
check("cal khong lay nhat ky nguoi khai", not re.search(r"i_usr_log|i_dte_log", _cal))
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
      and "mes_core_new.clean_text(i.remark) as remark" in _insp and "i.inspection_time::date as date" in _insp)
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
      and "x.ts >= '2026-06-01'::timestamp" in bc._insp_keys_sql("DJVN1") and "x.ts >=" not in bc._insp_keys_sql("FAC01")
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
_wf = re.sub(r"\s+", " ", _code_of("core_97_workforce.sql"))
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
                    r"partner_code AS pc, status AS st, claim_status AS cs, claim_before_go_live AS gl FROM", _qk("FAC01")))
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
      and all(("from public.%s k where :stock_filter" % t) in _stk for t in bc.STOCK_SOURCE.values())
      and _stk.count("where :stock_filter") == 4 and _stk.count("union all") == 3)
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
      and "from wh k where k.rn = 1 or nullif(trim(k.label_no), '') is null" in _stk)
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
         "fact_line_workforce": bc.WF_FILTER}
_DATE = {"fact_production_order": "o.i_plan_date::date", "fact_production_scan": "s.i_scan_date::date",
         "fact_defect": "coalesce(d.defect_date::date, d.defect_time::date)", "fact_loss_time": "l.loss_date::date",
         "fact_work_calendar": "c.work_date::date", "fact_inspection": "i.inspection_time::date",
         "fact_user_action": "u.i_action_date::date", "fact_maintenance": "nullif(trim(p.actual_pm_date), '')::date",
         "fact_line_workforce": "w.i_work_date::date"}
check("go-live: du 9 fact, bieu thuc ngay da chot", bc.FACT_DATE == _DATE and set(_BASE) == set(bc.FACT_DATE))
_sql_of = {"fact_production_order": _prod, "fact_production_scan": _prod, "fact_defect": _def,
           "fact_loss_time": _loss, "fact_work_calendar": _cal, "fact_inspection": _insp, "fact_user_action": _ua,
           "fact_maintenance": _pm, "fact_line_workforce": _wf}
for _t, _e in _DATE.items():
    _col = "plan_date" if _t == "fact_production_order" else "date"
    check("go-live: %s cat theo dung bieu thuc cot %s trong SQL" % (_t, _col), ("%s as %s" % (_e, _col)) in _sql_of[_t])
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
lr.psql = lambda sql, db=None: _seen.append(sql) or ["1"]
try:
    bc._psql("SELECT 1", "raw_djvn_20260920")
finally:
    lr.psql = _psql0
check("--check dat DateStyle ISO, YMD %s" % _seen, len(_seen) == 1 and "SET DateStyle = 'ISO, YMD';" in _seen[0])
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
# -> chi noi bang da gom theo ma (cu, lu); JOIN duy nhat voi danh muc nam TRONG cu (truoc GROUP BY)
check("stock: khong join thang danh muc, chi noi cu/lu (da gom theo ma)",
      re.findall(r"\bjoin\b", _stk) == ["join", "join", "join"]
      and "left join cu on k.scope = 'line' and k.unit = '' and cu.material_code = k.material_code" in _stk
      and "left join lu on k.scope = 'line' and k.unit = '' and lu.material_code = k.material_code" in _stk
      and _stk.count("t_md_material_master") == 1 and _stk.count("join public.") == 1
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
check("move: 2 nguon, bi danh, khoa, ngay da chot",
      bc.MOVE_TABLE == "fact_stock_move" and bc.MOVE_TABLE in bc.FACT_TABLES
      and bc.MOVE_SOURCE == {"GR": ("t_good_receipt_result", "r", "gr_result_id", _GR_DX),
                             "GI": ("t_good_issue_result", "g", "gi_result_id", _GI_DX)}
      and bc.MOVE_TYPES == {"GR": ("purchase", "production"), "GI": ("shipping", "production")})
check("move_filter TMS chi bo DELETED", bc.move_filter("GR", "FAC01") == "r.i_state <> 'DELETED'"
      and bc.move_filter("GI", "FAC01") == "g.i_state <> 'DELETED'")
check("move_filter DJVN = bo DELETED + moc theo ngay cua chinh dong, NULL di qua",
      bc.move_filter("GR", "DJVN1") == "r.i_state <> 'DELETED' AND (%s IS NULL OR %s >= DATE '2026-06-01')"
      % (_GR_DX, _GR_DX)
      and bc.move_filter("GI", "DJVN1") == "g.i_state <> 'DELETED' AND (%s IS NULL OR %s >= DATE '2026-06-01')"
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
      and "where :gi_filter;" in _mv
      and _mv.count(":gr_filter") == 1 and _mv.count(":gi_filter") == 1
      and _GR_DX.lower() + " as mv_date," in _mv and "r.mv_date as date," in _mv and _GI_DX.lower() + "," in _mv
      and _mv.count("union all") == 1)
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
      and "label_id" not in _mv.split("union all", 1)[1])
check("move: qty numeric o ca hai nhanh, move_type theo bang con",
      "then sm.gr_qty::numeric else r.i_good_receipt_qty::numeric end" in _mv and "g.gi_qty::numeric," in _mv
      and "when pu.i_gr_plan_id is not null then 'purchase' when pg.i_gr_plan_id is not null then 'production' end" in _mv
      and "when sh.i_gi_plan_id is not null then 'shipping' when pg.i_gi_plan_id is not null then 'production' end" in _mv)
check("move: vat tu noi theo id bigint (khong i_material_id), don vi qua t_md_uom nhu buoc cu",
      _mv.count("on m.i_material_master_id = p.material_id and m.i_factory_code = p.material_factory_code") == 2
      and "i_material_id" not in _mv
      and _mv.count("on u.i_uom_id = m.i_main_unit and u.i_factory_code = m.main_i_factory_code "
                    "and u.i_state <> 'deleted'") == 2
      and _mv.count("nullif(upper(trim(u.i_code)), '')") == 2)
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
lr.psql = lambda sql, db=None: _seen.append(sql) or ["n|0|0"]
try:
    bc._psql(bc._move_keys_sql("DJVN1"), "raw_djvn_20260920")
finally:
    lr.psql = _psql0
check("move: --check doc lap co moc DJVN, loc DELETED truoc ::date",
      "WHERE x.dt IS NULL OR x.dt >= DATE '2026-06-01'" in _seen[0]
      and "WHERE i_state NOT IN ('DELETED')), gr1 AS MATERIALIZED" in _seen[0]
      and "x.dt >=" not in bc._move_keys_sql("FAC01"))
# B03e2f: phep doc lap chi thay the khi sm co so luong (nhu core_80) va so ca label_no
check("move: --check doc lap thay the khi sm.gr_qty co so, so label_no",
      "gr0.q IS NULL AND sm.id IS NOT NULL AND sm.gq IS NOT NULL" in _seen[0]
      and "kind, src_id, material_code, move_type, round(qty, 6) AS q, date AS dt, qty_source AS qs, label_no AS lab"
          in _seen[0])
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
      _oh.count(":onhand_filter") == 1 and "from public.t_stock_movement s where :onhand_filter )" in _oh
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
      and "WHERE i_state NOT IN ('DELETED')), s AS" in bc._onhand_keys_sql()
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
def sh(args, **kw):
    kw.setdefault("stdin", subprocess.DEVNULL)
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)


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
    # B03f2c: initdb khoi dong lai server -> cho N lan SELECT 1 lien tiep, khong tin mot lan pg_isready
    if not fb.wait_container(cname):
        check("postgres trong %s khong san sang" % cname, False)
        return False
    os.environ.update({"DW_PG_EXEC": "docker exec -i " + cname, "DW_PG_USER": "sun_dw"})
    return True


SENT = "CANHGAC_" + secrets.token_hex(4)
_COLS = {}


def insert(db, table, factory, **vals):
    """Chen mot dong: cot khong truyen -> NOT NULL thi gia tri gia, cot cam thi chuoi canh gac."""
    # Moi DB deu nap cung fixture -> doc cot mot lan (moi lenh docker exec ~1 giay)
    if table not in _COLS:
        _COLS[table] = lr.psql("SELECT column_name || '|' || data_type || '|' || is_nullable FROM "
                               "information_schema.columns WHERE table_schema='public' AND table_name=%s "
                               "ORDER BY ordinal_position" % lr._lit(table), db)
    names, values = [], []
    for row in _COLS[table]:
        c, typ, nullable = row.split("|")
        if c in vals:
            v = vals[c]
            v = "NULL" if v is None else (lr._lit(v) if isinstance(v, str) else str(v))
        elif c == "i_factory_code" or c.endswith("factory_code"):
            v = lr._lit(factory)
        elif c in bc.FORBIDDEN_COLUMNS and typ in ("character varying", "text"):
            v = lr._lit("%s_%s_%s" % (SENT, table, c))
        elif nullable == "YES":
            continue
        elif typ in ("character varying", "text"):
            v = "'x'"
        elif typ.startswith("timestamp"):
            v = "now()"
        elif typ == "boolean":
            v = "false"
        else:
            v = "0"
        names.append(c)
        values.append(v)
    lr.psql("INSERT INTO public.%s (%s) VALUES (%s)" % (lr._q(table), ", ".join(names), ", ".join(values)), db)


def load_fixture(cname, db):
    with open(FIXTURE, "r", encoding="utf-8") as f:
        schema = f.read()
    r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", db, "-X", "-q", "-v", "ON_ERROR_STOP=1",
            "-f", "-"], input=schema, stdin=None)
    check("nap fixture %s: %s" % (db, r.stderr.strip()[-300:]), r.returncode == 0)


def seed(db, fac):
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731
    ins("t_md_factory", factory_id=1, i_name="Nha may", i_state="RUNNING")
    ins("t_md_plant", plant_id=1, factory_id=1, i_code="PL1", i_name="p", i_state="RUNNING")
    ins("t_md_team", team_id=1, plant_id=1, i_code="TM1", i_name="t", i_state="RUNNING")
    ins("t_md_group", group_id=1, team_id=1, i_code="GRP_ORG", i_name="g", i_state="RUNNING")
    ins("t_md_part", part_id=1, group_id=1, i_code="PA1", i_name="pa", i_state="RUNNING")
    # ma line trung (L01 x2) nhu du lieu that; L03 khong co process
    ins("t_md_line", line_id=1, part_id=1, i_code="L01", i_name="Line 1", i_state="RUNNING")
    ins("t_md_line", line_id=2, part_id=1, i_code="L01", i_name="Line 1b", i_state="HIDDEN")
    ins("t_md_line", line_id=3, part_id=1, i_code="L03", i_name="Line 3", i_state="DELETED")
    ins("t_md_process", process_id=10, line_id=1, i_code="P1", name="Proc 1", i_state="RUNNING")
    ins("t_md_process", process_id=11, line_id=1, i_code="P2", name="Proc 2", i_state="RUNNING")
    ins("t_md_process", process_id=12, line_id=2, i_code="P1", name="Proc 1 line 2", i_state="RUNNING")
    ins("t_md_work_station", workstation_id=100, process_id=10, i_code="W1", i_name="ws1", i_state="RUNNING")
    ins("t_md_work_station", workstation_id=101, process_id=10, i_code="W2", i_name="ws2", i_state="DELETED")
    ins("t_md_work_station", workstation_id=102, process_id=12, i_code="W1", i_name="ws3", i_state="RUNNING")
    # nhom thiet bi id 1 trung id nhom to chuc: noi nham equipment_id.i_equipment_group_id se ra EG_SAI
    ins("t_md_equipment_group", i_equipment_group_id=1, i_code="EG_SAI", i_name="sai", i_state="RUNNING")
    ins("t_md_equipment_group", i_equipment_group_id=5, i_code="EG5", i_name="Nhom 5", i_state="RUNNING")
    ins("t_md_equipment_code", i_equipment_code_id=20, i_equipment_group_id=5, i_code="EC20", i_name="ec",
        i_equipment_type="T", i_state="RUNNING")
    # may 30 gan vao line 1 / process 10 / tram 100: fact_loss_time lay line cua MAY (dim_equipment
    # chua co line_code nen core_40 tu noi danh muc)
    ins("t_md_equipment_id", i_equipment_id_id=30, i_equipment_code_id=20, i_equipment_group_id=1,
        i_code="EQ30", i_name="may 30", i_state="RUNNING", i_equipment_line_id=1, i_equipment_process_id=10,
        i_equipment_workstation_id=100)
    ins("t_md_equipment_id", i_equipment_id_id=31, i_equipment_code_id=20, i_equipment_group_id=1,
        i_code="EQ31", i_name="may 31", i_state="DELETED")
    ins("t_md_material_group", i_material_group_id=1, i_code="MG1", i_name="mg", i_state="RUNNING")
    ins("t_md_material_master", i_material_master_id=40, i_material_group_id=1, i_code="M1", i_name="m1",
        i_state="RUNNING")
    ins("t_md_material_master", i_material_master_id=41, i_material_group_id=1, i_code="M1", i_name="m1b",
        i_state="RUNNING")
    ins("t_md_material_master", i_material_master_id=42, i_code="M2", i_name="m2", i_state="HIDDEN")
    # B03y: M5 co don vi danh muc (i_main_unit -> t_md_uom 'Kg ') -> dong ton line rong 7106 lay KG
    ins("t_md_material_master", i_material_master_id=43, i_code="M5", i_name="m5", i_state="RUNNING", i_main_unit=1)
    ins("t_md_uom", i_uom_id=1, i_code="Kg ", i_name="kilogram", i_state="RUNNING")
    ins("t_md_flatting_bom", i_bom_id=50, material_top_model_code_id=40, material_parent_code_id=40,
        material_child_code_id=42, level=1, total_qty=2.5, i_state="RUNNING")
    ins("t_md_flatting_bom", i_bom_id=51, material_top_model_code_id=40, material_parent_code_id=42,
        material_child_code_id=41, level=2, total_qty=5, i_state="RUNNING")
    ins("t_md_bom", i_bom_id=1)
    ins("t_partner_code", i_partner_code_id=60, i_code="PT60", i_national_name="Cong ty A",
        i_english_name="A Co", i_type="D028001", i_trade_type="D029001", i_state="RUNNING")
    ins("t_partner_code", i_partner_code_id=61, i_code="PT61", i_national_name="Cong ty B",
        i_english_name="B Co", i_type="D028002", i_trade_type="D029002", i_state="DELETED")
    ins("t_md_defect_symptom_detail", i_symptom_detail_id=70, i_code="S1", name="xuoc", symptom_class_id=7,
        i_state="RUNNING")
    ins("t_md_defect_symptom_detail", i_symptom_detail_id=71, i_code="S2", name="mop", i_state="HIDDEN")
    ins("t_md_loss_master", loss_master_id=80, loss_item="Hong may", i_state="RUNNING")
    ins("t_loss_cause", loss_cause_id=90, loss_master_id=80, loss_cause="Dut day", i_state="RUNNING")
    ins("t_loss_cause", loss_cause_id=91, loss_cause="Khac", i_state="RUNNING")
    # Bay noi thang: PO.model_id=42 la id dong t_md_bom (vat tu cha 40 = M1); material 42 lai la M2
    ins("t_md_bom", i_bom_id=42, material_parent_code_id=40)
    # Hai PO trung so lenh (nhu raw that) -> giu ca hai, khoa la po_id. 501 HIDDEN: lenh cu da chay
    # that, chi bi an di de khong ai chon nua -> VAN vao kho. 502 DELETED -> KHONG vao kho.
    ins("t_md_production_order", i_prod_order_id=500, i_prod_order_no="PO1", line_id=1, model_id=42,
        i_plan_date="2026-09-17", i_prod_status="D019003", i_po_type="D020001", i_plan_qty=100,
        i_target_qty=90, i_actual_qty=52, i_defect_qty=1, i_state="RUNNING")
    ins("t_md_production_order", i_prod_order_id=501, i_prod_order_no="PO1", line_id=2, model_id=42,
        i_plan_date="2026-09-18", i_prod_status="D019001", i_po_type="D020001", i_plan_qty=10,
        i_actual_qty=0, i_state="HIDDEN")
    ins("t_md_production_order", i_prod_order_id=502, i_prod_order_no="PO2", line_id=1, model_id=42,
        i_plan_date="2026-09-17", i_prod_status="D019001", i_po_type="D020001", i_plan_qty=7,
        i_actual_qty=0, i_state="DELETED")
    scan = lambda sid, **kw: ins("t_production_scan", i_scan_id=sid,  # noqa: E731
                                 **dict(dict(i_prod_order_id=500, workstation_id=100, final_yn="Y",
                                             i_state="RUNNING", i_scan_date="2026-09-17",
                                             i_scan_time="2026-09-17 10:00", scan_type="SERIAL",
                                             i_serial_qty=1, i_shift="D001002"), **kw))
    # ca dem: quet luc 01:30 ngay 18 nhung ngay san xuat la 17
    scan(1000, i_scan_time="2026-09-18 01:30", i_shift="D001001")
    scan(1001, scan_type="MANUAL", i_serial_qty=50, i_shift=None)
    scan(1002, workstation_id=102)  # quet o line 2 (ma L01 trung)
    scan(1003, final_yn="N")
    scan(1004, i_state="DELETED")
    scan(1005, i_cancel_time="2026-09-17 11:00")
    # 1006: quet cua lenh da bi xoa (mat po_no) VA ghi ma ca khong co trong danh muc (nhu D001008 cua
    # TMS that, 1.444 luot) -> phai gom ve ca 1 giong het khi khong ghi ca
    scan(1006, i_prod_order_id=502, i_shift="D001099")
    # Ca lam viec: ma nho nhat (D001001) la ca mac dinh. Ma ca lap nhieu dong nhu raw that (moi kieu
    # lich lam viec mot dong): phep tra ma ca KHONG duoc nhan doi luot quet.
    ins("t_md_shift_info", i_shift_info_id=1, i_code="D001001", i_state="RUNNING")
    ins("t_md_shift_info", i_shift_info_id=2, i_code="D001002", i_state="RUNNING")
    ins("t_md_shift_info", i_shift_info_id=3, i_code="D001002", i_state="HIDDEN")
    # Loi muc san pham (ban thanh pham/thanh pham). So luong nam o hai bang con:
    #  2000 co nhan serial -> serial, qty = so nhan; 2001 co dong model 273 -> model, khong PO,
    #  khong defect_date (lay ngay tu defect_time), ghi o tram cua line 2;
    #  2003 khong co dong con nao -> none, qty 1; 2004 co HAI dong model -> cong lai, khong nhan dong
    ins("t_process_defect", process_defect_id=2000, workstation_id=100, symptom_detail_id=70,
        symptom_detail_code=fac, i_prod_order_plan_id=500, defect_date="2026-09-17",
        defect_time="2026-09-17 09:00", shift="D001002", reason="xuoc vo", register_type="D062001",
        i_state="RUNNING")
    ins("t_serial_process_defect", process_defect_id=2000, label_id=7)
    ins("t_process_defect", process_defect_id=2001, workstation_id=102, symptom_detail_id=70,
        symptom_detail_code=fac, i_prod_order_plan_id=None, defect_date=None,
        defect_time="2026-09-18 01:00", shift=None, register_type="D062002", i_state="RUNNING")
    ins("t_model_process_defect", process_defect_id=2001, defect_qty=273)
    ins("t_process_defect", process_defect_id=2002, workstation_id=100, defect_date="2026-09-17",
        i_state="DELETED")
    # 2003 tro lenh HIDDEN (van noi duoc), 2004 tro lenh DELETED (mat po_no, dem vao defect_po_orphan)
    ins("t_process_defect", process_defect_id=2003, workstation_id=100, i_prod_order_plan_id=501,
        defect_date="2026-09-17", shift="D001001", register_type="D062002", i_state="RUNNING")
    ins("t_process_defect", process_defect_id=2004, workstation_id=100, i_prod_order_plan_id=502,
        defect_date="2026-09-17", shift="D001001", register_type="D062002", i_state="RUNNING")
    ins("t_model_process_defect", process_defect_id=2004, defect_qty=10)
    ins("t_model_process_defect", process_defect_id=2004, defect_qty=5)
    # Loi muc vat tu: so luong co the la phan so; 3001 thieu line/ca nhu raw that
    ins("t_part_defect", part_defect_id=3000, line_id=1, process_id=10, workstation_id=100, material_id=40,
        prod_order_id=500, defect_qty=2.5, i_scrap_qty=1, defect_date="2026-09-17",
        defect_time="2026-09-17 09:30", shift="D001002", defect_reason="R1", defect_detail="vo nhua",
        action="A1", fourmfactor="MAN", i_state="RUNNING")
    ins("t_part_defect", part_defect_id=3001, line_id=None, material_id=40, prod_order_id=None,
        defect_qty=1, defect_date="2026-09-18", shift=None, defect_reason="R2", defect_detail="cong",
        action="A2", fourmfactor="MACHINE", i_state="RUNNING")
    ins("t_part_defect", part_defect_id=3002, line_id=1, defect_qty=99, defect_date="2026-09-17",
        defect_reason="R3", action="A3", i_state="DELETED")
    # Ban bung theo BOM cua chinh 3000: co trong raw nhung KHONG duoc vao kho (se dem lap)
    ins("t_part_defect_by_bom", part_defect_by_bom_id=3500, extract_from_part_defect_id=3000, line_id=1,
        material_id=40, defect_qty=7, defect_date="2026-09-17", defect_reason="R1", action="A1",
        i_state="RUNNING")
    # Dung may / mat thoi gian. loss_time la GIAY. Ba canh cua scope + mot dong DELETED:
    #  4000 dung MAY (co nguyen nhan, co vat tu dang chay), ly do tu go co email + so may -> phai bi che;
    #  4001 dung SAN XUAT (co lenh + tram, khong may), ca dem: bat dau 01:00 ngay 18 ma loss_date la 17;
    #  4002 khong co bang con nao -> scope 'none', thoi luong 0 (raw that co 941 dong nhu vay);
    #  4003 DELETED -> khong vao kho.
    loss = lambda lid, **kw: ins("t_loss_time", loss_time_id=lid,  # noqa: E731
                                 **dict(dict(loss_date="2026-09-17", loss_start_time="2026-09-17 08:00",
                                             loss_end_time="2026-09-17 08:30", loss_time=1800,
                                             loss_type="D031001", shift="D001002", input_type="MANUAL",
                                             reason="may dung", i_state="RUNNING"), **kw))
    loss(4000, loss_cause_id=90, reason="lien he a@b.com hoac 0912345678 gap ca truong")
    ins("t_machine_loss", loss_time_id=4000, i_equipment_id=30, material_id=40)
    loss(4001, loss_start_time="2026-09-18 01:00", loss_end_time="2026-09-18 01:15", loss_time=900,
         input_type="AUTO", loss_cause_id=None, reason=None)
    ins("t_production_loss", loss_time_id=4001, i_prod_order_id=500, workstation_id=100)
    # 4002 ghi ma ca khong co trong danh muc (nhu D001007 cua TMS that) -> gom ve ca 1
    loss(4002, loss_time=0, loss_end_time="2026-09-17 08:00", shift="D001007")
    loss(4003, i_state="DELETED")
    ins("t_machine_loss", loss_time_id=4003, i_equipment_id=30)
    # Lich lam viec (B03f1). work_time/rest_time GIAY. Ca bien:
    #  5000 + 5001 HAI doan cung process/ngay/ca/loai (ca chia quanh gio nghi) -> ca hai phai o lai;
    #  5002 DELETED -> khong vao; 5003 am, 5005 86401 -> is_valid false; 5004 dung 86400 -> VAN hop le;
    #  5006 process khong co trong danh muc -> line NULL (mo coi, chi dem);
    #  5007 HIDDEN (van tinh), i_type NULL nhu lich cu TMS, process 12 -> line 2, ngay 18.
    cal = lambda cid, **kw: ins("t_md_work_calendar_summary", i_work_calendar_summary_id=cid,  # noqa: E731
                                **dict(dict(process_id=10, work_date="2026-09-17", i_shift_code="D001001",
                                            i_type="D045001", work_time=12600, rest_time=1800, over_time=0,
                                            start_time="03:30", end_time="07:30",
                                            i_start_date_time="2026-09-17 03:30", i_end_date_time="2026-09-17 07:30",
                                            over_type_type="N", i_state="RUNNING"), **kw))
    cal(5000)
    cal(5001, work_time=14400, rest_time=0, start_time="07:30", end_time="11:30",
        i_start_date_time="2026-09-17 07:30", i_end_date_time="2026-09-17 11:30")
    cal(5002, i_state="DELETED", work_time=99)
    cal(5003, work_time=-600)
    cal(5004, work_time=86400)
    cal(5005, work_time=86401)
    cal(5006, process_id=999)
    cal(5007, process_id=12, work_date="2026-09-18", i_type=None, i_state="HIDDEN", i_start_date_time=None,
        i_end_date_time=None)
    # Kiem tra nhap kho: 6000 remark co so may -> bi che; 6001 DELETED; 6002 HIDDEN, ng_qty > qty (chi log);
    # 6003 khong co gi ngoai khoa (raw TMS that co 1 dong nhu vay) -> date NULL, van vao kho
    insp = lambda iid, **kw: ins("t_inspection_gr_result", inspection_id=iid,  # noqa: E731
                                 **dict(dict(inspection_time="2026-09-17 09:15", qty=100, sample_qty=10, ng_qty=2,
                                             qc_result="D024002", remark="goi 0912345678", user_id=77,
                                             i_state="RUNNING"), **kw))
    insp(6000)
    insp(6001, i_state="DELETED", qty=999)
    insp(6002, i_state="HIDDEN", qty=3, ng_qty=5, qc_result="D024003", remark=None)
    insp(6003, inspection_time=None, qty=None, sample_qty=None, ng_qty=None, qc_result=None, remark=None)
    #  6004 (B03f2b-2) kiem theo NHAN, cha 6000: nhan 6950 -> chi tiet 6951 -> vat tu 41 (ma M1 TRUNG ma vat tu 40, ten
    #  m1b -> noi theo id, khong theo ma) + NCC 61 cua chi tiet nhan
    insp(6004, qty=5, sample_qty=5, ng_qty=0, qc_result="D024001", remark=None)
    # Ton cuoi ky (B03e1). Kho:
    #  7000 + 7001 CUNG NHAN LB1 cung thang (so luong khac nhau) -> chi giu 7000 (id nho nhat), dem la nhan
    #  trung khac noi dung; 6999 DELETED cung nhan LB1, id nho hon -> bi loc TRUOC, khong gianh cho 7000;
    #  7006 cung nhan LB1 nhung thang khac -> giu, is_latest false; 7003 cung vat tu, don vi NULL -> dong rieng
    #  unit ''; 7004 'Pcs' nhan rong + 7005 ' PCS ' nhan NULL -> khong khu, mot dong PCS src_rows 2;
    #  7007 HIDDEN o kho khac -> van tinh; 7008 thang 2026-05 -> TMS giu, DJVN (moc go-live 2026-06) bo.
    def stk(tbl, sid, **kw):
        # khoa cua ca bon bang = ten bang bo 't_' + '_id'; current_qty 777 de bat nham cot
        base = {tbl[2:] + "_id": sid, "month": "2026-08", "material_id": "40", "material_code": "M1",
                "material_desc": "Vat tu 1", "unit_id": "EA", "closing_qty": 1, "current_qty": 777,
                "lot_no": "LOT1", "i_state": "RUNNING"}
        base.update(kw)
        ins(tbl, **base)
    wh, ln, sp, mt = (bc.STOCK_SOURCE[s] for s in ("warehouse", "line", "supplier", "maintenance"))
    stk(wh, 6999, stock="WH1", closing_qty=999, label_no="LB1", i_state="DELETED")
    stk(wh, 7000, stock="WH1", closing_qty=10, label_no="LB1", bin="B1", zone="Z1")
    stk(wh, 7001, stock="WH1", closing_qty=5, label_no="LB1", material_desc=None)
    # 7009 'LB1 ' (khoang trang thua) la CUNG nhan LB1 -> cung bi bo
    stk(wh, 7009, stock="WH1", closing_qty=50, label_no="LB1 ")
    stk(wh, 7003, stock="WH1", closing_qty=3, unit_id=None)
    stk(wh, 7004, stock="WH1", material_code="M2", material_id="42", material_desc="Vat tu 2", unit_id="Pcs",
        closing_qty=2, label_no="")
    stk(wh, 7005, stock="WH1", material_code="M2", material_id="42", material_desc="Vat tu 2", unit_id=" PCS ",
        closing_qty=4, label_no=None)
    stk(wh, 7006, stock="WH1", month="2026-07", closing_qty=7, label_no="LB1")
    stk(wh, 7007, stock="WH2", closing_qty=1, i_state="HIDDEN")
    stk(wh, 7008, stock="WH1", month="2026-05", closing_qty=100)
    # Line: 7100 + 7101 trung Y HET (raw DJVN that co 28 nhom) -> cong ca hai, dem vao stock_dup;
    # 7102 don vi rong, M1 tren line chi co EA -> lay EA, unit_filled; ton am -> chi log;
    # M4 co EA (08) va KG (07), khong co don vi danh muc -> 7105 rong KHONG doan, giu '';
    # M5 chi co dong rong nhung danh muc ghi 'Kg ' (B03y) -> 7106 lay KG tu danh muc;
    # 7107 don vi la 'BA' -> giu nguyen, chi dem
    stk(ln, 7100, line="L01", production_line="PL1", closing_qty=20)
    stk(ln, 7101, line="L01", production_line="PL1", closing_qty=20)
    stk(ln, 7102, line="L02", unit_id="", closing_qty=-2)
    stk(ln, 7103, line="L01", material_code="M4", unit_id="EA", closing_qty=1)
    stk(ln, 7104, line="L01", material_code="M4", unit_id="kg", month="2026-07", closing_qty=2)
    stk(ln, 7105, line="L01", material_code="M4", unit_id=" ", closing_qty=3)
    stk(ln, 7106, line="L03", material_code="M5", unit_id=None, closing_qty=4)
    stk(ln, 7107, line="L01", material_code="M6", unit_id="Ba", closing_qty=5)
    # Gia cong: moi (thang, vat tu, NCC, NCC san xuat, lo, don vi) chi giu dong ghi SAU CUNG.
    #  7200 (1.5, ghi 31/08) va 7198 (9, ghi 01/09, id NHO hon) cung khoa -> giu 7198 (theo gio ghi, khong theo id);
    #  7201 khac lo, 'kg ' -> giu, cung nhom KG voi 7198; 7203 cung khoa voi 7200 nhung thang 07 -> giu
    stk(sp, 7200, supplier="PT60", unit_id="KG", lot_no="LOTA", closing_qty=1.5, i_dte_log_i="2026-08-31 10:00")
    stk(sp, 7198, supplier="PT60", unit_id=" KG", lot_no="LOTA ", closing_qty=9, i_dte_log_i="2026-09-01 08:00")
    stk(sp, 7201, supplier="PT60", unit_id="kg ", lot_no="LOTB", closing_qty=2.25)
    stk(sp, 7203, supplier="PT60", unit_id="KG", lot_no="LOTA", month="2026-07", closing_qty=4,
        i_dte_log_i="2026-08-31 10:00")
    # Bao tri chot toi 2026-07 (cu hon kho) -> is_latest cua bao tri van la 2026-07
    stk(mt, 7300, stock="MT1", month="2026-07", material_code="M3", closing_qty=4)
    stk(mt, 7301, stock="MT1", month="2026-06", material_code="M3", closing_qty=0)
    # Ton theo nhan (B03e3). Ke hoach nhap 800 -> M5 (don vi danh muc 'Kg ' -> KG), ke hoach xuat 810 -> M1.
    # Dong nhap/xuat o day cung vao fact_stock_move (co bang con -> move_type) nen --check van sach.
    ins("t_md_bin", i_bin_id=1, i_code="B1", i_name="Bin 1", i_state="RUNNING")
    ins("t_md_good_receipt_plan", i_gr_plan_id=800, gr_no="GR800", plan_date="2026-09-01", plan_qty=20,
        gr_type="D020001", material_id=43, i_state="RUNNING")
    ins("t_md_purchase_gr_plan", i_gr_plan_id=800, pur_order_no="PUR800")
    ins("t_md_good_issue_plan", i_gi_plan_id=810, gi_no="GI810", plan_date="2026-09-01", plan_qty=5,
        gi_type="D020005", material_id=40, i_state="RUNNING")
    ins("t_md_production_gi_plan", i_gi_plan_id=810, line_id=1, i_prod_order_id=500)
    ins("t_good_receipt_result", gr_result_id=8000, i_gr_plan_id=800, label_id=9001, label_no="LB9001", bin_id=1,
        i_good_receipt_qty=10, i_good_receipt_date="2026-09-01", i_state="RUNNING")
    # nhan 9003 khong co ke hoach nhap: vat tu lay tu lan xuat DAU TIEN (8100); 8101 xuat sau, van M1
    ins("t_good_issue_result", gi_result_id=8100, i_gi_plan_id=810, label_id=9003, label_no="LBX3", bin_id=1,
        gi_qty=2, i_good_issue_date="2026-09-10", i_state="RUNNING")
    ins("t_good_issue_result", gi_result_id=8101, i_gi_plan_id=810, label_id=9003, label_no="LBX3b", bin_id=1,
        gi_qty=1, i_good_issue_date="2026-09-11", i_state="RUNNING")

    def smv(sid, **kw):
        base = dict(stock_movement_id=sid, label_id=sid, i_gr_plan_id=800, bin_id=1, stock_status="D025001",
                    operation_type="D026001", gr_date="2026-09-01 08:00", gr_qty=10, total_gi_qty=0, stock_qty=10,
                    gr_pic="%s_gr_pic" % SENT, last_gi_pic="%s_last_gi_pic" % SENT, i_state="RUNNING")
        base.update(kw)
        ins("t_stock_movement", **base)
    #  9000 DELETED cung nhan 9001, id nho hon -> bi loc TRUOC, khong gianh cho 9001
    smv(9000, label_id=9001, stock_qty=999, gr_qty=999, i_state="DELETED")
    #  9001: ke hoach nhap -> M5/KG, label_no tu dong nhap, bin B1
    smv(9001)
    #  9006 cung nhan 9001, id LON hon, song -> bi khu (moi nhan mot dong ton)
    smv(9006, label_id=9001, stock_qty=50)
    #  9002 HIDDEN (van tinh), ADJUST: gr - gi = 4 nhung ton 7 -> giu 7 (so MES), chi log
    smv(9002, operation_type="D026006", gr_qty=5, total_gi_qty=1, stock_qty=7.5, i_state="HIDDEN")
    #  9003 khong ke hoach nhap, BLOCKED: vat tu M1 qua lan xuat dau tien, label_no tu dong xuat
    smv(9003, i_gr_plan_id=None, stock_status="D025002", operation_type="D026005", gr_qty=6, total_gi_qty=3,
        stock_qty=3, last_gi_date="2026-09-11 09:00")
    #  9004 khong ke hoach nhap, khong xuat -> khong ra vat tu; nhap truoc moc go-live DJVN -> co before_go_live
    smv(9004, i_gr_plan_id=None, gr_qty=4, stock_qty=4, gr_date="2026-05-15 10:00")
    #  9005 chi co dong DELETED -> khong vao kho
    smv(9005, i_state="DELETED")
    #  9007 (B03e3c): nhan tro chi tiet cua NHA MAY KHAC -> khong di duoc duong nhan, du phong ke hoach nhap 800 (M5)
    smv(9007, stock_qty=2, gr_qty=2)

    # Vat tu theo nhan (B03e3c): label_id -> t_label -> t_label_detail -> danh muc, uu tien hon ke hoach.
    def lab(lid, did, **kw):
        base = dict(label_id=lid, label_detail_id=did, label_no="TL%d" % lid, i_state="RUNNING",
                    re_print_reason="%s_re_print_reason" % SENT)
        base.update(kw)
        ins("t_label", **base)

    def det(did, mid, **kw):
        base = dict(label_detail_id=did, i_material_id=mid, i_state="RUNNING", remark="%s_remark" % SENT,
                    reason="%s_reason" % SENT)
        base.update(kw)
        ins("t_label_detail", **base)
    #  9001 -> M5 (trung ke hoach, don vi KG qua danh muc cua nhan)
    lab(9001, 9101)
    det(9101, 43)
    #  9002: nhan DELETED, chi tiet HIDDEN van ra vat tu; nhan noi M1 KHAC ke hoach 800 (M5) -> lay theo nhan
    lab(9002, 9102, i_state="DELETED")
    det(9102, 40, i_state="HIDDEN")
    #  9003 khong ke hoach nhap: nhan -> M2 (danh muc HIDDEN van dung). Xuat 8100/8101 theo ke hoach 810 la M1 ->
    #  fact_stock_move giu M1, --check chi dem 2 dong GI khac vat tu theo nhan
    lab(9003, 9103)
    det(9103, 42)
    #  9004: nhan khong tro chi tiet -> van thieu vat tu (khong ke hoach nhap)
    lab(9004, None)
    #  9007: nhan tro chi tiet 9107 cua FAC02 (load_raw da loc bo) — chi tiet 9107 cung id o nha may song (M1) KHONG
    #  duoc lay: noi thieu cot nha may se ra M1
    lab(9007, 9107, label_detail_factory_code="FAC02")
    det(9107, 40)
    # Nhat ky thao tac (B03f2a). start_time la UTC, i_action_date la ngay VN do MES ghi. URL / request id mang chuoi
    # canh gac (tham so / thong tin them / dia chi may tu nhan canh gac vi nam trong FORBIDDEN_COLUMNS):
    #  11000 request 23:30 UTC ngay 16 = 06:30 ngay 17 o VN -> date 2026-09-17 (start_time::date se ra 16);
    #  11001 khong gan trang, ms MES 500 nhung end - start 120 ms -> giu 500, chi dem;
    #  11002 ngay 2026-05-31 -> TMS giu, DJVN bo (moc go-live);
    #  11003 18:00 UTC ngay 31/05 = 01:00 ngay 01/06 o VN -> DJVN GIU (cat theo start_time::date se mat);
    #  11004 MES ghi ngay 18 nhung start_time + 7 gio la ngay 17 (TMS that 25 dong) -> giu ngay MES, chi dem.
    ua = lambda uid, **kw: ins("t_user_action_log", i_user_action_log_id="00000000-0000-0000-0000-%012d" % uid,  # noqa: E731
                               **dict(dict(i_action_date="2026-09-17", i_start_time_request="2026-09-17 02:00",
                                           i_end_time_request="2026-09-17 02:00:00.120", i_time_request=120,
                                           i_user_id="nv1@dongjin.test", i_page_id="PG1", i_group_page_id="GP1",
                                           i_widget_id="WG1", i_method="GET", i_action_type="SEARCH",
                                           i_url="%s_i_url" % SENT, i_request_id="%s_i_request_id" % SENT,
                                           i_popup_id="PP1", i_table_id="TB1"), **kw))
    ua(11000, i_start_time_request="2026-09-16 23:30", i_end_time_request="2026-09-16 23:30:00.120")
    ua(11001, i_page_id=None, i_time_request=500, i_method="POST", i_action_type="CREATE")
    ua(11002, i_action_date="2026-05-31", i_start_time_request="2026-05-31 03:00",
       i_end_time_request="2026-05-31 03:00:00.120")
    ua(11003, i_action_date="2026-06-01", i_start_time_request="2026-05-31 18:00",
       i_end_time_request="2026-05-31 18:00:00.120")
    ua(11004, i_action_date="2026-09-18", i_user_id="nv2@dongjin.test")
    # Bao tri dinh ky (B03f2b). BAY NOI THANG: bang noi 30 tro MAY 31, bang noi 31 tro MAY 30 — id bang noi trung so id
    # may (nhu raw that: noi maintenance_equipment_id = i_equipment_id_id ra 100 dong deu sai may).
    #  lich 50 RUNNING (noi dung co SDT/email -> bi che), lich 51 DELETED van dung (khong loc trang thai);
    #  bang noi 31 DELETED van dung (TMS that 242 phieu tro bang noi DELETED); bang noi 33 tro may 999 khong co.
    ins("t_pm_schedule", pm_schedule_id=50, plan_id="PLAN50", pm_type="D037001", pm_cycle="D038004",
        pm_content="goi 0912345678 hoac a@b.com", notice_pic="%s_notice_pic" % SENT, i_state="RUNNING")
    ins("t_pm_schedule", pm_schedule_id=51, plan_id="PLAN51", pm_type="D037003", pm_content=None, i_state="DELETED")
    ins("t_maintenance_equipment", maintenance_equipment_id=30, equipment_id=31, pm_schedule_id=50, i_state="RUNNING")
    ins("t_maintenance_equipment", maintenance_equipment_id=31, equipment_id=30, pm_schedule_id=51, i_state="DELETED")
    ins("t_maintenance_equipment", maintenance_equipment_id=33, equipment_id=999, pm_schedule_id=50, i_state="RUNNING")
    pm = lambda pid, **kw: ins("t_pm_result", pm_result_id=pid,  # noqa: E731
                               **dict(dict(pm_no="PM%d" % pid, maintenance_equipment_id=30, actual_pm_date="2026-09-10",
                                           pm_plan_date="2026-09-10", app_status="D018001", i_state="RUNNING",
                                           attached_file_pks="%s_attached_file_pks" % SENT,
                                           attached_file_pks_after="%s_attached_file_pks_after" % SENT,
                                           attached_document_pks="%s_attached_document_pks" % SENT), **kw))
    #  12000 lam xong (i_pm_result true, APPROVED) -> may 31 qua bang noi (noi thang se ra may 30)
    pm(12000, pm_no="PM0001", i_pm_result=True, app_status="D018003", i_maintenance_request_id=7)
    #  12001 chua lam (actual NULL), plan 'Invalid Date' (TMS that id 520/525) -> plan_date NULL, khong ROLLBACK
    pm(12001, maintenance_equipment_id=31, actual_pm_date=None, pm_plan_date="Invalid Date")
    #  12002 + 12008 giong het, ngay 2028 (sau anh chup) -> is_future, pm_no trung giong het (TMS that 25 nhom)
    pm(12002, pm_no="PM0002", actual_pm_date="2028-01-05", pm_plan_date="2028-01-05")
    pm(12008, pm_no="PM0002", actual_pm_date="2028-01-05", pm_plan_date="2028-01-05")
    #  12003 truoc moc go-live DJVN -> TMS giu, DJVN bo
    pm(12003, actual_pm_date="2026-05-20", pm_plan_date="2026-05-20")
    #  12004 DELETED
    pm(12004, i_state="DELETED")
    #  12005 tro bang noi cua nha may khac (DJVN that: id 390 tro FAC01) -> mo coi, equipment NULL, van o lai
    pm(12005, maintenance_equipment_id=178, equipment_factory_code="FAC02", actual_pm_date="2026-09-12",
       pm_plan_date="2026-09-12")
    #  12006 bang noi tro may khong co trong danh muc; actual chuoi rong -> date NULL
    pm(12006, maintenance_equipment_id=33, actual_pm_date="", pm_plan_date="2026-09-13")
    #  12007 HIDDEN (van tinh), trung pm_no voi 12000 nhung khac noi dung
    pm(12007, pm_no="PM0001", actual_pm_date="2026-09-11", pm_plan_date="2026-09-11", i_state="HIDDEN")
    #  12009 plan dung dang nhung ngay khong ton tai -> plan_date NULL, lan dung KHONG ROLLBACK (reviewer B03f2b-1)
    pm(12009, actual_pm_date="2026-09-14", pm_plan_date="2026-02-30")
    # Vat tu / NCC cua lan kiem (B03f2b-2). Ke hoach 6900 nhap MUA (vat tu 40, NCC 60), 6901 nhap SAN XUAT (vat tu 43,
    # don vi KG qua danh muc, khong NCC). 6000 + 6003 + 6001 (DELETED) theo 6900, 6002 theo 6901. 6000 CO THEM dong
    # nhan (nhan 9003 -> M2): co ke hoach thi vat tu theo ke hoach.
    ins("t_md_good_receipt_plan", i_gr_plan_id=6900, gr_no="GR6900", gr_type="D020001", material_id=40,
        remark="%s_gr_remark" % SENT, teco_remark="%s_teco_remark" % SENT, i_state="RUNNING")
    ins("t_md_purchase_gr_plan", i_gr_plan_id=6900, supplier_id=60, pur_order_no="PUR6900")
    ins("t_md_good_receipt_plan", i_gr_plan_id=6901, gr_no="GR6901", gr_type="D020003", material_id=43, i_state="RUNNING")
    ins("t_md_production_gr_plan", i_gr_plan_id=6901, line_id=1)
    for iid, gid in ((6000, 6900), (6001, 6900), (6002, 6901), (6003, 6900)):
        ins("t_inspection_gr_plan_result", inspection_id=iid, i_gr_plan_id=gid,
            attached_file_pks="%s_attached_file_pks" % SENT)
    ins("t_inspection_gr_label_result", inspection_id=6000, gr_plan_inspection_id=6000, label_id=9003)
    ins("t_inspection_gr_label_result", inspection_id=6004, gr_plan_inspection_id=6000, label_id=6950)
    lab(6950, 6951)
    det(6951, 41, i_supplier_id=61)
    # BAY t_md_gr_planning (khong dung): id trung so ke hoach 6900 / 6901, tro vat tu 42 (M2) va NCC 61
    ins("t_md_gr_planning", i_gr_planning_id=6900, i_gr_plan_id=6901, material_id=42, supplier_id=61, i_state="RUNNING")
    ins("t_md_gr_planning", i_gr_planning_id=6901, i_gr_plan_id=6900, material_id=42, supplier_id=61, i_state="RUNNING")
    # Nguoi truc (B27c). i_line_code la MA NHA MAY (nhu raw that). Ma nguoi / cong viec mang chuoi canh gac.
    #  13000 + 13001: nguoi 501 hai ca 12h cung line 1 ngay 17 -> dem 1 nguoi, 2 dong; 13002 nguoi 502 -> line 1 ngay 17
    #  co 2 nguoi / 3 dong; 13003 nguoi 501 CUNG NGAY o line 3 -> line 3 cung dem nguoi do; 13004 DELETED; 13005 truoc
    #  moc go-live -> TMS giu, DJVN bo; 13006 line 3 ngay 18. Line 2 (co luot quet 1002) khong co nguoi truc.
    wf = lambda wid, **kw: ins("t_md_daily_workforce_info", i_daily_workforce_info_id=wid,  # noqa: E731
                               **dict(dict(i_work_date="2026-09-17", i_line_id=1, i_line_code=fac, i_shift="D001004",
                                           i_hr_employee_id=501, i_employee_info_code="%s_ma_nguoi" % SENT,
                                           i_job="%s_i_job" % SENT, process_id=10, i_state="RUNNING"), **kw))
    wf(13000)
    wf(13001, i_shift="D001005")
    wf(13002, i_hr_employee_id=502)
    wf(13003, i_line_id=3)
    wf(13004, i_hr_employee_id=503, i_state="DELETED")
    wf(13005, i_hr_employee_id=503, i_work_date="2026-05-31")
    wf(13006, i_hr_employee_id=504, i_line_id=3, i_work_date="2026-09-18", i_state="HIDDEN")
    # Khieu nai (B03o). Cot cam (tep dinh kem, nguoi lap, nguoi ghi) mang chuoi canh gac. 14000 iqc song, 14001 iqc
    # DELETED, 14002 pqc (ngay sau moc), 14003 market ngay khieu nai truoc moc -> DJVN van GIU (co true), TMS co false
    ins("t_common_code", i_code="D065006", i_group_id="D065000", i_group_name="g", i_code_name="C2", i_state="RUNNING")
    cl = {"attached_file_pks": "%s_attached_file_pks" % SENT, "i_usr_log_i": "%s_i_usr_log_i" % SENT,
          "i_usr_log_u": "%s_i_usr_log_u" % SENT, "user_factory_code": "%s_user_factory_code" % SENT,
          "user_id": 777, "is_send_email": True, "i_state": "RUNNING"}
    ins("t_iqc_defect_report", iqc_defect_report_id=14000, open_claim_date="2026-09-10", ng_qty=2, material_id=40,
        iqc_defect_ng_attached_file_pks="%s_iqc_ng" % SENT, iqc_defect_ok_attached_file_pks="%s_iqc_ok" % SENT, **cl)
    ins("t_iqc_defect_report", iqc_defect_report_id=14001, open_claim_date="2026-09-10",
        **dict(cl, i_state="DELETED"))
    ins("t_pqc_defect", i_pqc_defect_id=14002, i_defect_date="2026-09-11", i_defect_qty=3,
        attached_file_ok_pks="%s_ok" % SENT, attached_file_not_good_pks="%s_ng" % SENT, **cl)
    ins("t_market_defect", market_defect_id=14003, open_claim_date="2026-03-15", ng_qty=1, category="D065006",
        root_cause="goi 0912345678", **cl)


def snapshot(db):
    out = {}
    for t in bc.ALL_TABLES:
        out[t] = lr.psql("SELECT md5(coalesce(string_agg(row_to_json(t)::text, '|' ORDER BY row_to_json(t)::text), ''))"
                         " FROM mes_core.%s t" % t, db)[0]
    return out


def schemas(db):
    return set(lr.psql("SELECT nspname FROM pg_namespace WHERE nspname LIKE 'mes_core%'", db))


def server_secs(q, expr):
    """([ket qua expr], giay do TREN MAY CHU Postgres). B20c: do tu phia test (time.time quanh q) gom ca khoi dong
    `docker exec psql` — khi tang 1 chay ~25 bo song song phan nay moi len vai giay, khong lien quan backtracking.
    CTE MATERIALIZED tinh xong expr truoc khi clock_timestamp() cua dong ngoai duoc doc."""
    rows = q("WITH r AS MATERIALIZED (SELECT (%s) AS v) SELECT v || '|' || extract(epoch FROM clock_timestamp() "
             "- statement_timestamp())::text FROM r" % expr)
    v, secs = rows[0].rsplit("|", 1)
    return [v], float(secs)


# B20c: cac ca khoa/het gio duoi day tung phu thuoc thoi gian tuyet doi (phien doc giu khoa 6-12 s, --check phai
# xong < 15 s, ...). Khi tang 1 chay song song tren 113 (bo nay 950-1.200 s thay vi ~5 phut) lan dung truoc
# buoc swap co the mat hon 10 s -> phien doc da nha khoa, swap thanh cong -> SAI hang loat. Nay phien giu khoa
# giu HOLD_SECS (dai hon moi nguong) va duoc giet chu dong ngay sau phep do; nguong "khong treo" = NO_HANG_SECS:
# du rong cho may ban, van nho hon ro thoi gian ma lan dung/--check se phai cho neu khong co lock_timeout /
# DW_BUILD_TIMEOUT (HOLD_SECS, lock_timeout 600 s, CHECK_STATEMENT_TIMEOUT 120 s).
HOLD_SECS = 300
NO_HANG_SECS = 90


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_bc_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_container(cname):
            return
        dbs = {"TMS": "raw_tms_20260918", "DJVN": "raw_djvn_20260918"}
        for db in list(dbs.values()) + ["tms_review", "raw_tms_20260919_loading", "raw_tms_20260917"]:
            lr.psql("CREATE DATABASE %s" % db)
            load_fixture(cname, db)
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
                                      "||'|'||defect_qty||'|'||status||'|'||po_type FROM mes_core.fact_production_order "
                                      "WHERE po_id=500") == ["L01|2026-09-17|100|90|52|1|D019003|D020001"])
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
                      "material_source,partner_code,partner_name,pur_order_no,state"])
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
                      "maintenance:2026-06:M3:MT1:EA:false:0:1:false,maintenance:2026-07:M3:MT1:EA:false:4:1:true,"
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
                  st.get("move_label_diff") == {"GR": (0, 0), "GI": (2, 0)}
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
                      "pm_content,request_id,state"])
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

        # --check bat: lech so dong, cot cam
        tms = dbs["TMS"]
        insert(tms, "t_partner_code", "FAC01", i_partner_code_id=62, i_code="PT62", i_national_name="c",
               i_english_name="c", i_type="x", i_trade_type="x", i_state="RUNNING")
        check("--check bat lech so dong", bc.main(["--check", "--source", "TMS"]) == 1)
        check("--check DJVN khong anh huong", bc.main(["--check", "--source", "DJVN"]) == 0)
        lr.psql("DELETE FROM public.t_partner_code WHERE i_partner_code_id=62", tms)
        lr.psql("ALTER TABLE mes_core.dim_partner ADD COLUMN i_phone text", tms)
        errs = bc.check_db(tms, "FAC01")
        check("--check bat cot cam %s" % errs, any("i_phone" in e for e in errs))
        check("dung lai xoa cot la", bc.main(["--dest", tmp, "--source", "TMS"]) == 0 and bc.check_db(tms, "FAC01") == [])

        # --check bat fact: kieu cot lech, mat dong, khoa noi NULL
        lr.psql("ALTER TABLE mes_core.fact_production_scan ALTER COLUMN qty TYPE text", tms)
        lr.psql("ALTER TABLE mes_core.fact_production_order ALTER COLUMN plan_date TYPE text", tms)
        errs = bc.check_db(tms, "FAC01")
        check("--check bat kieu qty/plan_date %s" % errs,
              any("fact_production_scan.qty kieu text" in e for e in errs)
              and any("fact_production_order.plan_date kieu text" in e for e in errs))
        check("kieu lech -> main --check 1", bc.main(["--check", "--source", "TMS"]) == 1)
        lr.psql("ALTER TABLE mes_core.fact_production_scan DROP COLUMN scan_time", tms)
        check("--check bat mat cot scan_time", any("scan_time kieu <khong co cot>" in e for e in bc.check_db(tms, "FAC01")))
        bc.main(["--dest", tmp, "--source", "TMS"])
        lr.psql("DELETE FROM mes_core.fact_production_scan WHERE scan_id=1000", tms)
        errs = bc.check_db(tms, "FAC01")
        check("--check bat scan mat dong %s" % errs, any("fact_production_scan 3 dong" in e for e in errs))
        lr.psql("DELETE FROM mes_core.fact_production_order WHERE po_id=501", tms)
        check("--check bat PO mat dong", any("fact_production_order 1 dong" in e for e in bc.check_db(tms, "FAC01")))
        # Scan tai workstation khong co trong danh muc: dong van vao (LEFT JOIN) nhung khoa NULL -> SAI
        insert(tms, "t_production_scan", "FAC01", i_scan_id=1009, i_prod_order_id=500, workstation_id=999,
               final_yn="Y", i_state="RUNNING", i_scan_date="2026-09-17", i_serial_qty=1)
        check("scan workstation la -> dung 0", bc.main(["--dest", tmp, "--source", "TMS"]) == 0)
        errs = bc.check_db(tms, "FAC01")
        check("--check bat khoa NULL %s" % errs, any("line_code NULL 1" in e for e in errs)
              and any("workstation_code NULL 1" in e for e in errs))
        lr.psql("DELETE FROM public.t_production_scan WHERE i_scan_id=1009", tms)
        check("don fact dung lai sach", bc.main(["--dest", tmp, "--source", "TMS"]) == 0
              and bc.check_db(tms, "FAC01") == [])

        # Process mo coi (line khong ton tai): khong vao dim_org, --check van dat nhung dem ra so bi loai
        insert(tms, "t_md_process", "FAC01", process_id=13, line_id=99, i_code="P9", name="mo coi", i_state="DELETED")
        check("process mo coi -> dung 0", bc.main(["--dest", tmp, "--source", "TMS"]) == 0)
        st = {}
        check("process mo coi -> check dat", bc.check_db(tms, "FAC01", st) == [])
        check("process mo coi duoc dem %s" % st, st.get("orphan_process") == 1)
        # Process trung (id, factory) khong workstation -> dong lap -> --check bat
        insert(tms, "t_md_process", "FAC01", process_id=11, line_id=1, i_code="P2", name="lap", i_state="RUNNING")
        bc.main(["--dest", tmp, "--source", "TMS"])
        errs = bc.check_db(tms, "FAC01")
        check("process lap -> --check bat nhan dong %s" % errs, any("nhan dong" in e for e in errs))
        lr.psql("DELETE FROM public.t_md_process WHERE process_id=13 OR (process_id=11 AND name='lap')", tms)
        check("don xong dung lai sach", bc.main(["--dest", tmp, "--source", "TMS"]) == 0
              and bc.check_db(tms, "FAC01") == [])

        # Phien doc giu khoa mes_core lau hon lock_timeout -> build loi ro rang, ban cu nguyen, doc duoc
        # B20c: moi phien giu khoa co mot so giay rieng (HOLD_SECS + k) de nhan dien / giet dung no
        def hold_reader(secs):
            p = subprocess.Popen(["docker", "exec", cname, "psql", "-U", "sun_dw", "-d", tms, "-X", "-q", "-c",
                                  "BEGIN; SELECT count(*) FROM mes_core.dim_org; SELECT pg_sleep(%d); COMMIT;" % secs],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
            # Cho toi khi phien DANG ngu (wait_event PgSleep = da qua SELECT dim_org, dang giu khoa) chu khong chi
            # "da thay cau lenh": may ban thi docker exec mat vai giay moi ket noi, 10 s cu khong du
            for _ in range(240):
                if lr.psql("SELECT count(*) FROM pg_stat_activity WHERE query LIKE '%%pg_sleep(%d)%%' "
                           "AND wait_event = 'PgSleep' AND pid <> pg_backend_pid()" % secs, tms) != ["0"]:
                    break
                time.sleep(0.25)
            return p

        def release(p, secs):
            lr.psql("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE query LIKE '%%pg_sleep(%d)%%' "
                    "AND pid <> pg_backend_pid()" % secs, tms)
            p.wait(60)

        def build_sessions_gone(secs=60):
            # pg_terminate_backend chi gui tin hieu; may ban thi phien thoat cham hon 1 s -> hoi lai toi `secs`
            end = time.time() + secs
            while True:
                n_left = lr.psql("SELECT count(*) FROM pg_stat_activity WHERE application_name LIKE "
                                 "'sun_build_core_%'", tms)
                if n_left == ["0"] or time.time() >= end:
                    return n_left == ["0"]
                time.sleep(0.25)

        env_bt = {k: os.environ.get(k) for k in ("DW_BUILD_LOCK_TIMEOUT", "DW_BUILD_TIMEOUT")}
        try:
            before = snapshot(tms)
            lr.psql("DELETE FROM public.t_loss_cause WHERE loss_cause_id=91", tms)  # thay doi de biet co dung lai
            os.environ["DW_BUILD_LOCK_TIMEOUT"] = "2s"
            # Khoa chi can o buoc swap cuoi (core_99): phien doc phai giu lau hon CA lan dung + 2 s. Truoc giu 12 s ->
            # may ban dung > 10 s, phien doc nha khoa truoc swap -> dung thanh cong -> SAI
            reader = hold_reader(HOLD_SECS)
            t0 = time.time()
            try:
                bc.build_db(tms, "FAC01")
                check("lock_timeout: phai loi khi mes_core bi giu", False)
            except bc.CoreError as e:
                check("lock_timeout: loi ro rang (%s)" % str(e)[-120:], "lock timeout" in str(e))
            dt = time.time() - t0
            check("lock_timeout: khong treo cho phien doc giu %d s (%.1fs < %d s)" % (HOLD_SECS, dt, NO_HANG_SECS),
                  dt < NO_HANG_SECS)
            release(reader, HOLD_SECS)
            check("lock_timeout: ban cu nguyen", snapshot(tms) == before and schemas(tms) == {"mes_core"})

            # application_name dat luc ket noi: phien dung mang ten sun_build_core_* ngay khi dang cho khoa
            os.environ["DW_BUILD_LOCK_TIMEOUT"] = "600s"
            reader = hold_reader(HOLD_SECS + 1)
            res = {}
            th = threading.Thread(target=lambda: res.update(rc=bc.main(["--dest", tmp, "--source", "TMS"])))
            th.start()
            seen = []
            for _ in range(240):  # toi 60 s: may ban main mat vai giay moi toi luc ket noi
                seen = lr.psql("SELECT application_name FROM pg_stat_activity "
                               "WHERE application_name LIKE 'sun_build_core_%'", tms)
                if seen:
                    break
                time.sleep(0.25)
            check("application_name thay khi dang dung %s" % seen,
                  len(seen) == 1 and re.fullmatch(r"sun_build_core_[0-9a-f]{12}", seen[0]))
            # Nha khoa chu dong sau khi da thay ten (truoc: phien doc tu het sau 6 s, co khi truoc ca luc ket noi)
            release(reader, HOLD_SECS + 1)
            th.join(300)
            check("dung xong sau khi phien doc nha khoa", res.get("rc") == 0)
            before = snapshot(tms)

            # --check khi mes_core bi khoa ACCESS EXCLUSIVE -> SAI nhanh (lock_timeout rieng), khong treo.
            # --check chay nhieu truy van truoc khi cham dim_org roi cho CHECK_LOCK_TIMEOUT (10 s): truoc do
            # "< 15 s" chi con 5 s cho may ban. Nguong NO_HANG_SECS van nho hon phien giu khoa (HOLD_SECS) va
            # CHECK_STATEMENT_TIMEOUT (120 s) -> van phan biet duoc "cho toi khi nha khoa"
            locker = subprocess.Popen(["docker", "exec", cname, "psql", "-U", "sun_dw", "-d", tms, "-X", "-q", "-c",
                                       "BEGIN; LOCK TABLE mes_core.dim_org IN ACCESS EXCLUSIVE MODE; "
                                       "SELECT pg_sleep(%d); COMMIT;" % (HOLD_SECS + 2)],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
            for _ in range(240):
                if lr.psql("SELECT count(*) FROM pg_locks l JOIN pg_class c ON c.oid = l.relation "
                           "WHERE c.relname = 'dim_org' AND l.mode = 'AccessExclusiveLock' AND l.granted", tms) != ["0"]:
                    break
                time.sleep(0.25)
            t0 = time.time()
            rc = bc.main(["--check", "--source", "TMS"])
            dt = time.time() - t0
            check("--check khi mes_core bi khoa -> 1 (rc=%s)" % rc, rc == 1)
            check("--check khi mes_core bi khoa khong treo (%.1fs < %d s)" % (dt, NO_HANG_SECS), dt < NO_HANG_SECS)
            release(locker, HOLD_SECS + 2)

            # Tong thoi gian qua DW_BUILD_TIMEOUT (lock_timeout dai) -> loi, phien bi giet, khong COMMIT muon
            os.environ["DW_BUILD_LOCK_TIMEOUT"] = "600s"
            os.environ["DW_BUILD_TIMEOUT"] = "3"
            reader = hold_reader(HOLD_SECS + 3)
            t0 = time.time()
            try:
                bc.build_db(tms, "FAC01")
                check("DW_BUILD_TIMEOUT: phai loi", False)
            except bc.CoreError as e:
                check("DW_BUILD_TIMEOUT: loi ro rang (%s)" % e, "DW_BUILD_TIMEOUT" in str(e))
            dt = time.time() - t0
            # 3 s + mot lan `docker exec psql` giet phien; khong co DW_BUILD_TIMEOUT thi cho 600 s (lock_timeout)
            check("DW_BUILD_TIMEOUT: khong treo (%.1fs < %d s)" % (dt, NO_HANG_SECS), dt < NO_HANG_SECS)
            # Hoi phien dung TRUOC khi nha khoa: con song ma nha khoa thi no COMMIT muon ngay
            check("DW_BUILD_TIMEOUT: phien dung da bi giet", build_sessions_gone())
            release(reader, HOLD_SECS + 3)
            check("DW_BUILD_TIMEOUT: ban cu nguyen, khong COMMIT muon",
                  snapshot(tms) == before and schemas(tms) == {"mes_core"})
            reader = hold_reader(HOLD_SECS + 4)
            check("DW_BUILD_TIMEOUT: main -> 1", bc.main(["--dest", tmp, "--source", "TMS"]) == 1)
            build_sessions_gone()
            release(reader, HOLD_SECS + 4)
        finally:
            restore_env(env_bt)
        check("sau timeout dung lai binh thuong", bc.main(["--dest", tmp, "--source", "TMS"]) == 0
              and lr.psql("SELECT count(*) FROM mes_core.dim_loss_cause", tms) == ["1"])

        # Khoa load_raw dang bi giu -> thoat 1, mes_core khong doi
        tok = lr.acquire_lock(tmp)
        lr.psql("DELETE FROM public.t_loss_cause WHERE loss_cause_id=90", tms)
        check("khoa bi giu -> 1", bc.main(["--dest", tmp, "--source", "TMS"]) == 1)
        check("khoa bi giu -> khong dung lai", lr.psql("SELECT count(*) FROM mes_core.dim_loss_cause", tms) == ["1"])
        lr.release_lock(tmp, tok)

        # Loi giua chung (mat bang raw) -> ROLLBACK: mes_core cu doc duoc, khong con mes_core_new
        before = snapshot(tms)
        lr.psql("DROP TABLE public.t_md_loss_master", tms)
        check("mat bang raw -> 1", bc.main(["--dest", tmp, "--source", "TMS"]) == 1)
        check("sau loi chi con mes_core %s" % schemas(tms), schemas(tms) == {"mes_core"})
        check("sau loi ban cu nguyen", snapshot(tms) == before)
        check("sau loi van du %d bang" % len(bc.ALL_TABLES),
              len(lr.psql("SELECT table_name FROM information_schema.tables WHERE table_schema='mes_core'", tms))
              == len(bc.ALL_TABLES) == 20)
        check("DJVN van dung duoc khi TMS hong", bc.main(["--dest", tmp, "--source", "DJVN"]) == 0)
        check("main ca hai: TMS hong -> 1", bc.main(["--dest", tmp]) == 1)
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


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
        check("container chet -> wait_container False trong < 60 s (%s, %.1f s)" % (ok, dt), ok is False and dt < 60)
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
