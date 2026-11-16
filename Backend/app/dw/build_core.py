# -*- coding: utf-8 -*-
"""B03a..B03f1, B03e1, B03e2a, B03e3, B03f2a, B03f2b, B03x, B27c, B03o, B03v, B03v3, B06, B09a — Dung schema `mes_core` (bang dim_*, fact_*) ben trong DB raw moi nhat cua tung nguon.

  python -m app.dw.build_core                  # dung cho moi nguon (TMS, DJVN)
  python -m app.dw.build_core --source TMS     # chi mot nguon
  python -m app.dw.build_core --check          # kiem mes_core: du bang, khong cot cam, so dong khop raw,
                                               # role sun_reader chi doc duoc mes_core (B27b)

mes_core nam TRONG tung DB raw (khong dblink/fdw): cau hoi doc mot DB la du. SQL nam o
app/dw/sql/core_*.sql, noi theo ten, chay qua `docker exec -i sun_dw psql -f -` trong MOT
transaction: dung mes_core_new -> DROP mes_core -> RENAME. Loi giua chung thi ROLLBACK, ban cu
con nguyen. Dung chung khoa `load_raw.lock` voi load_raw: khong dung trong luc dang nap/doi DB.

Doc lap voi app.settings (giong load_raw).
"""
import argparse
import contextlib
import datetime
import decimal
import glob
import logging
import os
import re
import secrets
import select
import subprocess
import sys
import tempfile
import time

from app.dw import drive_fetch
from app.dw import load_raw as lr
from app.dw import mo_hinh_mien as mhm
from app.planner.factory_registry import validate_source_mapping  # MUSE-BAI57: kiem khoa anh xa theo nguon

log = logging.getLogger("build_core")

SQL_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sql")
SQL_GLOB = "core_*.sql"
# Hai ten hang duy nhat duoc DROP; khong bao gio ghep ten schema tu dau vao
SCHEMA = "mes_core"
SCHEMA_NEW = "mes_core_new"

# Dung that ~20 giay cho ca hai nguon; 30 phut la du rong ma van khong treo vo han
DEFAULT_BUILD_TIMEOUT = 1800
# B20e: han cuoi trong kich ban som hon han client COMMIT_MARGIN giay -> COMMIT xong (va psql thoat) truoc khi client
# het gio, khong co canh "client bao huy nhung may chu da COMMIT"
COMMIT_MARGIN = 2
# Sau khi het gio: giet lai phien theo application_name toi khi khong con phien nao, toi da chung nay giay
KILL_WAIT_SECS = 10
# B05t: han client cho MOI lan hoi pg_terminate_backend trong kill_build. Khong han thi `docker exec psql` treo (ong
# dut, container dung) giu kill_build — va job dem — vo han, KILL_WAIT_SECS chi duoc xet giua hai lan hoi. Cau
# chi gui tin hieu, tuc thi luc may ranh; 60 s rong cho 113 tai nang (check_db 25-36 s/cau luc 60 bo test song song)
# ma ngan hon han --check (CHECK_CLIENT_TIMEOUT 300 s): dang don sau het gio, khong nen keo them 5 phut.
KILL_CLIENT_TIMEOUT = 60
# Nhan trong thong diep cua hai khoi han cuoi (deadline_guards)
GUARD_FIRST = "dau kich ban"
GUARD_LAST = "truoc COMMIT"
DEFAULT_LOCK_TIMEOUT = "30s"
LOCK_TIMEOUT_RX = re.compile(r"[0-9]{1,6}(ms|s|min)", re.ASCII)
# Thong diep Postgres khi ::date gap chuoi rac -> gan them goi y de nguoi van hanh biet tim o dau
DATE_ERR_RX = re.compile(r"invalid input syntax for type date|date/time field value out of range|datestyle",
                         re.IGNORECASE)
# Cot ngay kieu chuoi trong raw -> (bang, khoa, cot ngay). Loi ::date chi noi "dong nao do sai":
# gan luon lenh dan-la-chay de nguoi van hanh thay ngay dong hong, khong phai tu viet truy van.
DATE_COLS = (("t_production_scan", "i_scan_id", "i_scan_date"),
             ("t_md_production_order", "i_prod_order_id", "i_plan_date"),
             ("t_process_defect", "process_defect_id", "defect_date"),
             ("t_part_defect", "part_defect_id", "defect_date"),
             ("t_md_work_calendar_summary", "i_work_calendar_summary_id", "work_date"),
             ("t_good_receipt_result", "gr_result_id", "i_good_receipt_date"),
             ("t_good_issue_result", "gi_result_id", "i_good_issue_date"),
             ("t_user_action_log", "i_user_action_log_id", "i_action_date"),
             # B03f2b: ngay lam thuc te cua phieu PM (pm_plan_date chi ep kieu khi dung dang -> khong lam hong lan dung)
             ("t_pm_result", "pm_result_id", "actual_pm_date"),
             # B27c: ngay lam cua nguoi truc
             ("t_md_daily_workforce_info", "i_daily_workforce_info_id", "i_work_date"))
# Cot THANG 'YYYY-MM' cua bon bang ton cuoi ky (B03e1): core_70 kiem dang bang regex roi moi ::date,
# nen lenh tim dong hong dung dung regex do (khong phai regex ngay o tren). Thang 01..12 nam trong
# regex: '2026-13' cung phai hien trong lenh tim, khong chi nhung chuoi sai dinh dang.
# MONTH_RX phai GIONG HET chuoi trong core_70_stock.sql (test kiem).
MONTH_RX = "^[0-9]{4}-(0[1-9]|1[0-2])$"
MONTH_COLS = (("t_stock_closing_report_closing_qty", "stock_closing_report_closing_qty_id", "month"),
              ("t_line_stock_report_closing", "line_stock_report_closing_id", "month"),
              ("t_supplier_stock_report_closing", "supplier_stock_report_closing_id", "month"),
              ("t_maintenance_stock_closing_report_closing_qty", "maintenance_stock_closing_report_closing_qty_id",
               "month"))
_HINT_LINE = ("  docker exec -i sun_dw psql -U sun_dw -d <db> -Atc \"SELECT %s, %s FROM public.%s "
              "WHERE %s !~ '%s' LIMIT 20\"")
DATE_HINT = "bad-date rows (<db>):\n" + "\n".join(
    [_HINT_LINE % (key, col, tbl, col, "^[0-9]{4}-[0-9]{2}-[0-9]{2}$") for tbl, key, col in DATE_COLS]
    + [_HINT_LINE % (key, col, tbl, col, MONTH_RX) for tbl, key, col in MONTH_COLS])

# Bang dim -> (bang raw nguon, cot id trong dim). So dong dim phai bang so dong raw.
# dim_org rieng: moi line/workstation co mat dung mot lan (xem check_source).
DIM_SOURCE = {
    "dim_equipment": ("t_md_equipment_id", "equipment_id"),
    "dim_material": ("t_md_material_master", "material_id"),
    "dim_bom": ("t_md_flatting_bom", "bom_id"),
    "dim_partner": ("t_partner_code", "partner_id"),
    "dim_defect_symptom": ("t_md_defect_symptom_detail", "symptom_id"),
    "dim_loss_cause": ("t_loss_cause", "loss_cause_id"),
}
# B09a (chu SP 30/09): ky dong so, core_12_period.sql. Khong nam trong DIM_SOURCE: loc DONE / DELETED / moc go-live
# nen so dong != so dong raw; --check tinh lai doc lap (_check_period).
PERIOD_TABLE = "dim_period"
DIM_TABLES = ("dim_org",) + tuple(DIM_SOURCE) + (PERIOD_TABLE,)

# Bang fact -> (bang raw nguon, bi danh trong dieu kien loc). So dong fact phai bang so dong raw qua
# CUNG dieu kien voi SQL: dieu kien = fact_filter(bang, nha may) (bo loc *_FILTER duoi day + moc go-live),
# chi viet o day roi truyen sang psql qua `-v`, SQL chi co `WHERE :scan_filter` -> khong the lech hai ben.
# B03z: bo phan tu thu ba (bo loc cu): de o day thi co nguoi dung nham no thay fact_filter (bo mat moc).
# Dieu kien PHAI co bi danh: trong SQL, scan/defect deu noi voi line/process/workstation von cung co
# cot i_state -> `i_state = ...` tran se la "column reference is ambiguous".
# Trang thai "con tinh" cua BANG SU KIEN. HIDDEN khong phai la da xoa: MES an mot muc di de nguoi
# dung khong chon nham khi tao du lieu MOI (vd line ngung san xuat), con du lieu qua khu da phat sinh
# thi bao cao van phai cong. Chi DELETED moi la "khong ton tai". Bang dim KHONG loc gi ca (con phai
# tra nguoc ma cu), day chi ap cho fact.
# Bo DELETED that su doi so: PO raw 18/09 TMS 3.300 -> 3.292 (bot 8 dong, 8.888 san pham ke hoach),
# DJVN 4.792 -> 4.790 (bot 400).
# B08e2: luot quet chi tinh khi i_reflect = 'Y' — kho loc i_reflect='Y' nhu API (chu SP 30/09): oee_service va
# production-result gui reflect=Y, kho khong loc thi so kho lech so live (raw DJVN 06/2026 299 luot / 5.980 sp
# reflect='N', TMS 9 / 9). '= Y' (khong phai '<> N') de NULL cung bi loai: API khong tra luot khong co co reflect.
STATE_LIVE = "i_state <> 'DELETED'"
# B09c2b6 (chu SP 04/10): nhan (t_label) DELETED HOAC dot in cua nhan (t_label_detail) DELETED -> moi bien dong kho
# cua nhan do coi nhu khong ton tai, du chinh dong la RUNNING: MES bo, Sun cong vao thi lech API (job dem 04/10, K21
# DJVN 07: 19 dong RUNNING cua dot in 121407 / 91949 da DELETED -> 8040-B12 grToWH/adjustDecrease +8000,
# G5591-E12-CCW adjustDecrease +594). Ap cho core_75 (bien dong ky), core_90 (ton tai cho), core_60 (kiem nhap theo
# nhan) va doi_chieu_ky (duong --check / doi chieu API cua core_75). MOT dinh nghia o day, cac noi chi goi ham.
# `= 'DELETED'` (khong `<>`): i_state NULL / HIDDEN cua nhan khong phai "da xoa" -> giu. Dong khong nhan (label_id
# NULL) hoac nhan mo coi khong khop t_label -> giu nhu cu (khong co gi de biet la da xoa).
# Bi danh trong menh de con la xl / xd: bang ngoai khong duoc dat trung hai ten nay.
LABEL_ALIAS_RX = re.compile(r"^[a-z][a-z0-9_]*$")


def label_dead(alias: str) -> str:
    """Dieu kien SQL: dong cua bang `alias` (co label_id + label_factory_code) thuoc nhan DELETED hoac dot in
    DELETED."""
    if not isinstance(alias, str) or not LABEL_ALIAS_RX.match(alias) or alias in ("xl", "xd"):
        raise ValueError("bi danh la: %r" % (alias,))
    return ("EXISTS (SELECT 1 FROM public.t_label xl LEFT JOIN public.t_label_detail xd "
            "ON xd.label_detail_id = xl.label_detail_id AND xd.i_factory_code = xl.label_detail_factory_code "
            "WHERE xl.label_id = {a}.label_id AND xl.i_factory_code = {a}.label_factory_code "
            "AND (xl.i_state = 'DELETED' OR xd.i_state = 'DELETED'))".format(a=alias))


def label_live(alias: str) -> str:
    """Nguoc cua label_dead: dong giu lai (nhan song, khong nhan, hoac nhan mo coi)."""
    return "NOT " + label_dead(alias)


SCAN_FILTER = "s.final_yn = 'Y' AND s.%s AND s.i_cancel_time IS NULL AND s.i_reflect = 'Y'" % STATE_LIVE
# 4.4 round 2 (G4, design kem/thiet-ke-4.4-vong2-g3-g4.md): all-process scan table for source (i).
# Same live/cancel/reflect conditions as SCAN_FILTER; only the final-step filter is dropped, so a
# scan at an intermediate process is kept. The go-live cut reuses fact_filter (FACT_DATE/_FACT_BASE).
SCAN_ALL_TABLE = "fact_scan_all_process"
SCAN_ALL_FILTER = SCAN_FILTER.split(" AND ", 1)[1]  # SCAN_FILTER minus the final-step clause
SCAN_ALL_TABLES = (SCAN_ALL_TABLE,)
DEFECT_FILTER = "d." + STATE_LIVE
PO_FILTER = "o." + STATE_LIVE
LOSS_FILTER = "l." + STATE_LIVE
CAL_FILTER = "c." + STATE_LIVE
# B09c2b6: lan kiem THEO NHAN (khong co dong ke hoach — core_60 chi di duong nhan khi do) cua nhan / dot in DELETED
# -> bo ca lan kiem. Nam trong bo loc (khong viet them vao core_60) de dem dong raw cua --check cung bo dung dong do.
# Raw 03/10: TMS 2 lan kiem theo nhan, DJVN 0 -> 0 lan bi bo.
INSP_FILTER = ("i." + STATE_LIVE + " AND NOT EXISTS (SELECT 1 FROM public.t_inspection_gr_label_result xr "
               "WHERE xr.inspection_id = i.inspection_id AND xr.i_factory_code = i.i_factory_code "
               "AND NOT EXISTS (SELECT 1 FROM public.t_inspection_gr_plan_result xp "
               "WHERE xp.inspection_id = i.inspection_id AND xp.i_factory_code = i.i_factory_code) AND "
               + label_dead("xr") + ")")
# B03f2a: t_user_action_log khong co i_state (va khong co cot nha may) -> khong co gi de bo ngoai moc go-live.
# Van phai la mot dieu kien that (khoa NOT NULL trong DDL, luon dung) de fact_filter ghep "AND moc" nhu fact khac.
UA_FILTER = "u.i_user_action_log_id IS NOT NULL"
# B03f2b: phieu PM. Chi loc phieu; bang noi / lich / may KHONG loc trang thai (xem core_65)
PM_FILTER = "p." + STATE_LIVE
# B27c: nguoi truc theo line x ngay. GOM DONG (moi line x ngay mot dong) nen khong nam trong FACT_SOURCE (so dong
# core != so dong raw): --check so sum(src_rows) voi raw va tinh lai doc lap (_wf_keys_sql).
WF_TABLE = "fact_line_workforce"
WF_SOURCE = ("t_md_daily_workforce_info", "w")
WF_FILTER = "w." + STATE_LIVE
# KHOAN-412 (7.5, GS E169): nguoi duoc phan cong theo process x ngay lam viec x ma ca x nguoi — bang HR
# person DUY NHAT cua mes_core (HR_PERSON_TABLES ben duoi). Cung nguon raw va cung bo loc voi
# fact_line_workforce (core_97 dung chung bien :wf_filter = fact_filter(WF_TABLE)); --check tinh lai
# doc lap rieng (_check_shift_workforce) vi khoa va hai cot nguoi khac han bang gom line x ngay.
SW_TABLE = "fact_shift_workforce"
SW_SOURCE = WF_SOURCE
# KHOAN-76 V2 (7.6, GS E202): THIN serial -> product lot table (core_98_lot.sql, runs AFTER core_98_kg_tt
# because it reads the kg_tt_node just built): only (factory, label_id, lot_source, lot_date, lot_seq, well_formed)
# — serial / lot_no / model are NOT copied (they live in kg_tt_node / the PO edge). Not cut by fact_filter,
# not in FACT_SOURCE / _FACT_BASE; its go-live rule is declared in GO_LIVE_OWN below.
LOT_TABLE = "fact_serial_lot"
# KHOAN-76 V3 (7.6, GS E204): THIN serial -> defect table (core_98_serial_defect.sql): only
# (factory, defect_id, label_id) — factory is the LABEL's factory (label_factory_code), defect_id
# is process_defect_id. No defect details copied (they live in fact_defect, reached via defect_id
# at read time). Not in FACT_SOURCE / _FACT_BASE; its go-live rule is declared in GO_LIVE_OWN below.
SERIAL_DEFECT_TABLE = "fact_serial_defect"
# B10b-0c (chu SP H17=a 08/10, luat H16): lan xac nhan lap rap theo nhan serial (t_serial_label_verification, con
# 1-0..1 t_serial_label_construction / _scan cung khoa (id, nha may)) -> mot dong core moi lan xac nhan. Chi TMS co
# dong; khong phai vat tu nao cung scan nen dong khong scan la that. Bo ca 'DELETED' lan 'DELETE' (ke hoach B10b-0c).
# coalesce: i_state NULL (DDL NOT NULL, nhung schema MES co the doi) KHONG phai da xoa -> giu, de FACT_NOT_NULL(state)
# bao on ao thay vi `NULL NOT IN` loai am tham o CA lan dung LAN lan dem (hai ben cung loai thi so van khop).
SV_TABLE = "fact_serial_verification"
SV_FILTER = "coalesce(v.i_state, '') NOT IN ('DELETED', 'DELETE')"
# Cot *_factory_code cua dong xac nhan: chi --check dem dong lech i_factory_code (khong vao core)
SV_FC_COLS = ("e_pass_verification_factory_code", "material_factory_code", "serial_label_factory_code",
              "serial_label_construction_factory_code", "workstation_i_factory_code")
FACT_SOURCE = {
    "fact_production_order": ("t_md_production_order", "o"),
    "fact_production_scan": ("t_production_scan", "s"),
    "fact_loss_time": ("t_loss_time", "l"),
    "fact_work_calendar": ("t_md_work_calendar_summary", "c"),
    "fact_inspection": ("t_inspection_gr_result", "i"),
    "fact_user_action": ("t_user_action_log", "u"),
    "fact_maintenance": ("t_pm_result", "p"),
    SV_TABLE: ("t_serial_label_verification", "v"),
}
# fact_defect gop hai bang raw (hai cach dang ky loi) nen khong nam trong FACT_SOURCE: --check dem
# rieng tung source_table. Gia tri = level bat buoc cua nguon do.
DEFECT_TABLE = "fact_defect"
DEFECT_SOURCE = {"t_process_defect": "product", "t_part_defect": "part"}
DEFECT_LEVELS = frozenset(DEFECT_SOURCE.values())
# 'none' = loi cong doan khong co dong nao o t_serial_process_defect lan t_model_process_defect:
# van la mot su kien loi that, qty dem 1 (xem core_30_defect.sql)
DEFECT_MODES = frozenset({"serial", "model", "none"})
# B04: gia tri t_process_defect.input_type da gap (raw 20/09 TMS: AUTO 292.425, MANUAL 13.961). Gia tri khac chi log
DEFECT_INPUT_TYPES = frozenset({"AUTO", "MANUAL"})
# fact_loss_time: mot lan dung may / dung san xuat. 'none' = khong co dong nao o t_machine_loss lan
# t_production_loss (raw 20/09: TMS 2 dong) -> van la mot lan dung that, chi khong biet dung o dau.
LOSS_TABLE = "fact_loss_time"
LOSS_SCOPES = ("machine", "production", "none")
# Nguong de log: thoi luong dai hon mot ngay, va lech so voi hieu hai moc thoi gian (giay)
LOSS_LONG_MINUTES = 24 * 60
LOSS_DIFF_SECONDS = 60
# Ly do mot lan dung bi danh dau is_valid = false (core_40_loss.sql). Dong van nam trong bang nhung
# bao cao phai loc: raw 20/09 TMS 144 dong nay chiem 3/4 tong thoi gian dung (55.664 gio -> 13.425).
LOSS_INVALID_REASONS = ("minutes_am", "qua_24_gio")
# fact_work_calendar (B03f1): mau so OEE, MUC PROCESS (khong phai line: cong moi process cua mot line
# se nhan mau so). Cung hai ly do loai dong nhu loss — raw 20/09 DJVN 1.149 dong am + 113 dong > 24 gio.
CAL_TABLE = "fact_work_calendar"
CAL_INVALID_REASONS = LOSS_INVALID_REASONS
# fact_line_work_minutes (B03v): mau so OEE LINE = lich cua process cuoi (final_yn = 'Y') cua line, mot dong moi
# (line, ngay, ca). Dung tu fact_work_calendar -> gom dong, khong nam trong FACT_SOURCE; --check tinh lai doc lap tu raw
# (_line_min_keys_sql). Chu san pham 21/09: KHONG cong lich moi process (raw 20/09 nhan TMS x10,86 / DJVN x6,94).
LINE_MIN_TABLE = "fact_line_work_minutes"
# Mot ca cong lai qua ngan nay phut la khai lap -> co over_24h (core_55), --check chi dem
LINE_MIN_DAY = 24 * 60
# So phut lam tron truoc khi so doc lap: core cong tung doan work_time/60, phep doc lap chia tong -> khac chu so cuoi
LINE_MIN_ROUND = 6
# B03v3: luat sua lich trong kho (chu san pham 26/09, core_50). Moi gia tri fix_rule khac cac ten nay -> --check SAI.
# khai_lap_bo = ca khai lap (giu bo cua ban khai sau cung co khung that, bo khac excluded); tms_d001005_2024 = mau
# 3 doan sai cua form 11 (TMS 2024) dung lai 18:00-06:00; djvn_khung_0000 = bo sinh tu khung 00:00-00:00 dung lai
# theo khung chuan 12 gio.
CAL_FIX_RULES = ("khai_lap_bo", "tms_d001005_2024", "djvn_khung_0000")
# B03v4 vong 3: gia tri fix_rule duy nhat KHONG phai luat sua — co cua ca mo ho (ban khai bi hai lan khai cach nhau
# > CAL_BATCH_GAP_SECS cung nhan). Gio ghi khong du phan biet lan khai nao that nen ca do giu nguyen nhu MES, chi dem.
CAL_AMBIG_RULE = "mo_ho_ban_khai"
# Chi dung cho phep tinh lai DOC LAP o --check (core_50 viet hang rieng trong SQL): hai doan cung ca ghi cach nhau QUA
# so giay nay la hai lan MES sinh lich khac nhau (raw 20/09, do lai B03v4: trong mot lan <= 0,41 giay TMS / 0,17 giay
# DJVN, giua hai lan >= 10,18 giay TMS / >= 3,96 giay DJVN). Cung la nguong B03v4 cho ban khai bi phan hai phia cung
# chon: khoang giua hai phan <= nguong -> ban khai xen giua MOT lan khai, giu ca hai; qua nguong -> ca mo ho.
CAL_BATCH_GAP_SECS = 1
# Ban khai cua mot phan doan: ghi truoc doan dau toi da / sau doan cuoi toi da nay giay (raw 20/09 DJVN khai hang loat
# cham toi 16,7 giay, TMS toi 30,33 giay — 30 giay cu de mo coi 6 phan TMS, tester B03v3 vong 2). Hai phia gap o ca
# lich cu lan lich moi (phan ghep truoc / sau: TMS lich cu 374 / 13.142, lich moi 0 / 15.389, DJVN 27 / 7.709) nen
# khong chia cua so theo doi MES. Chi phep doc lap dung, core_50 viet hang rieng.
CAL_LINK_BEFORE_SECS = 1
CAL_LINK_AFTER_SECS = 60
# Phep tinh lai doc lap noi phan doan <-> ban khai tren khoa (process, ngay, ca, phan) ma planner uoc 1 dong -> chon
# nested loop 74k x 29k dong (TMS raw 20/09: > 10 phut, qua CHECK_STATEMENT_TIMEOUT). Tat nested loop cho rieng phien
# kiem: hash join ~2 giay. Chi la goi y ke hoach, khong doi ket qua.
CAL_CHECK_PLAN = "SET enable_nestloop = off; "
# B38: phep tinh lai canh graph la MOT cau UNION ALL ~15 nhanh (ba nhanh loi lap lai truy van con tren raw) -> uoc chi
# phi cao nen Postgres bat JIT: DJVN 27/09 bien dich 981 ham, 20,9 s cho mot cau chay 1,0 s khi tat JIT. Tat JIT cho
# rieng cau do (RESET ALL moi cau nhu CAL_CHECK_PLAN). Chi la cach chay, khong doi ket qua.
KG_CHECK_PLAN = "SET jit = off; "
# Gio VN = UTC + 7 (lich TMS tu 2025-02, toan bo DJVN, scan_time); lich cu TMS (start_at NULL) da la gio VN
VN_UTC_HOURS = 7
# Khung chuan 12 gio cua hai luat dung lai: (o, phut tu moc bat dau, phut ket thuc, phut nghi cuoi doan) -> 660 phut
CAL_STD_SLOTS = ((1, 0, 270, 30), (2, 270, 510, 30), (3, 510, 720, 0))
# fact_inspection (B03f1): kiem hang truoc khi nhap kho. B03f2b-2: moi lan kiem la theo ke hoach nhap hoac theo nhan
INSP_TABLE = "fact_inspection"
INSP_KINDS = ("plan", "label")
# B40g: ma MES cua ket qua kiem (D024), action sau lan dau NG (D047) va trang thai duyet action (D018) — --check xep lo
# lan dau NG vao bang ket qua cuoi. Ma viet tay, khong doan nghia ma la (ma la roi vao 'khac').
INSP_QC_PLANNED, INSP_QC_PASS, INSP_QC_FAIL = "D024001", "D024002", "D024003"
INSP_ACT_SORTING, INSP_ACT_RETURN, INSP_ACT_SPECIAL = "D047001", "D047002", "D047003"
INSP_APP_REJECTED = "D018004"
# Thu tu uu tien khi xep. B40g3 (luat chu SP 30/09): lo REJECTED / SAVED ma qc_result PASS la da PASS (MES van cho
# nhap) -> xep theo action nhu lo PASS khac (pass_sau_sorting / pass_dac_cach, khong action -> pass tu B40g4); tu_choi_duyet
# chi con lo REJECTED ma qc_result khac PASS (ke ca NULL).
# B40g4: 'pass' = lo PASS khong qua dac cach / sorting da nhap so (khong action, hoac SORTING chua co sorted_qty) — luat 5
# cua chu SP: PASS la PASS, truoc day roi vao 'khac' (DJVN raw 30/09: 3497, 3584). 'khong_dat' = lo kiem theo NHAN ma
# FAIL: nhan khong co dong ke hoach nen khong co action / sorted -> khong bao gio "cho" duoc (de xuat cua kho).
INSP_OUTCOMES = ("tu_choi_duyet", "tra_hang", "pass_dac_cach", "pass_sau_sorting", "pass", "khong_dat", "cho", "khac")
# fact_user_action (B03f2a): nhat ky thao tac. Nguong log: ms (so MES) lech hieu end - start qua 5 ms, va gio lech
# giua ngay VN MES ghi (date) va start_time UTC
UA_TABLE = "fact_user_action"
UA_MS_DIFF = 5
UA_TZ_HOURS = 7
# fact_maintenance (B03f2b): mot phieu bao tri dinh ky (t_pm_result), may qua bang noi t_maintenance_equipment
PM_TABLE = "fact_maintenance"
# fact_stock_month (B03e1): ton cuoi ky, bon bang raw gop mot bang VA GOM DONG (thang x vat tu x noi x
# don vi) -> khong nam trong FACT_SOURCE (so dong core != so dong raw): --check so sum(src_rows) va
# sum(closing_qty) theo scope x thang voi raw. Bi danh `k.` dung chung cho ca bon nhanh UNION ALL.
# Loc DELETED o day doi so that: DJVN kho 314.841/380.221 dong raw la DELETED (MES chot so lai
# nhieu lan), khong loc thi ton gap ~6 lan.
STOCK_TABLE = "fact_stock_month"
STOCK_SOURCE = {
    "warehouse": "t_stock_closing_report_closing_qty",
    "line": "t_line_stock_report_closing",
    "supplier": "t_supplier_stock_report_closing",
    "maintenance": "t_maintenance_stock_closing_report_closing_qty",
}
# Cot "noi" cua tung scope (vao cot location cua core). Chi --check dung: dem so khoa khac nhau trong
# raw de bat GROUP BY thieu/thua cot — tong src_rows/closing_qty van khop khi bo unit khoi khoa.
STOCK_LOCATION = {"warehouse": "stock", "line": "line", "supplier": "supplier", "maintenance": "stock"}
STOCK_FILTER = "k." + STATE_LIVE
# Thang bat dau dung that cua tung nha may (chu san pham 21/09): DJVN trien khai tu 2026-06, thang 03..05
# la du lieu test (nguoi dung nhap trung) -> dong truoc moc KHONG vao mes_core: ton (B03e1, stock_filter)
# va moi fact su kien (B03x, fact_filter). Raw giu nguyen. TMS khong co moc. Muon giu lai thang cu thi
# chi doi hang so nay.
GO_LIVE_MONTH = {"DJVN1": "2026-06"}
# Ngay cua CHINH dong su kien ma moc go-live cat theo — phai GIONG HET bieu thuc cot `date` trong
# core_*.sql (test kiem): cat theo mot ngay khac thi dong "thang 06" trong core co the la dong da bi
# cat ben --check hoac nguoc lai. PO cat theo ngay ke hoach + luat giu PO co quet sau moc (fact_filter).
FACT_DATE = {
    "fact_production_order": "o.i_plan_date::date",
    "fact_production_scan": "s.i_scan_date::date",
    SCAN_ALL_TABLE: "(s.i_scan_time + interval '7 hours')::date",
    "fact_defect": "coalesce(d.defect_date::date, d.defect_time::date)",
    "fact_loss_time": "l.loss_date::date",
    "fact_work_calendar": "c.work_date::date",
    # B40b vong 2: inspection_time la gio UTC -> ngay VN (+7 gio) nhu GI / RT cua MOVE_SOURCE
    "fact_inspection": "(i.inspection_time + interval '7 hours')::date",
    # Ngay GIO VIET NAM do MES ghi; start_time la UTC nen start_time::date lech ngay o request 17..23 gio UTC
    "fact_user_action": "u.i_action_date::date",
    # Ngay lam thuc te; chuoi rong la phieu chua lam -> NULL (di qua moc nhu moi ngay NULL)
    "fact_maintenance": "nullif(trim(p.actual_pm_date), '')::date",
    # B27c: ngay lam cua nguoi truc (DJVN raw 20/09 bat dau 2026-06-01 -> moc chua cat dong nao, van phai co)
    WF_TABLE: "w.i_work_date::date",
    SW_TABLE: "w.i_work_date::date",
    # B10b-0c: ke hoach coi i_dte_log_i la UTC (nhu kiem nhap / dong xuat thieu ngay core_80) -> ngay VN = +7 gio.
    # CHUA DO tren bang nay (B36 do t_production_scan thay i_dte_log_* la gio dia phuong) — xem docs muc fact_serial_
    # verification; doi thi chi doi o day va cot date cua core_96 (test kiem khop).
    SV_TABLE: "(v.i_dte_log_i + interval '7 hours')::date",
}
# Ten BIEN (khong phai gia tri) bo loc cu cua tung fact: fact_filter doc luc goi, nen ai doi/xoa
# PO_FILTER... (test (i7) cua fact_hong) thi SQL lan --check deu thay ngay, khong giu ban chup luc import
_FACT_BASE = {
    "fact_production_order": "PO_FILTER",
    "fact_production_scan": "SCAN_FILTER",
    SCAN_ALL_TABLE: "SCAN_ALL_FILTER",
    "fact_defect": "DEFECT_FILTER",
    "fact_loss_time": "LOSS_FILTER",
    "fact_work_calendar": "CAL_FILTER",
    "fact_inspection": "INSP_FILTER",
    "fact_user_action": "UA_FILTER",
    "fact_maintenance": "PM_FILTER",
    WF_TABLE: "WF_FILTER",
    SW_TABLE: "WF_FILTER",
    SV_TABLE: "SV_FILTER",
}


def go_live_date(factory: str):
    """'YYYY-MM-01' cua moc go-live, None neu nha may khong co moc. Chuoi moc di thang vao SQL -> sai dang
    la CoreError chu khong am tham bo moc."""
    mark = GO_LIVE_MONTH.get(factory)
    if not mark:
        return None
    if not isinstance(mark, str) or not re.fullmatch(MONTH_RX, mark):
        raise CoreError("GO_LIVE_MONTH[%s] = %r khong dung dang YYYY-MM" % (factory, mark))
    return mark + "-01"


def go_live_cond(factory: str, date_expr: str, keep: str = "") -> str:
    """Dieu kien "dong tu moc go-live tro di" theo ngay `date_expr` cua chinh dong; '' neu khong co moc.
    Ngay NULL DI QUA: `x >= moc` voi x NULL ra NULL -> dong bi loai AM THAM (dung loi vong 1 B03e1);
    cho di tiep thi --check (NOT NULL / dem raw) van thay no nhu o TMS. `keep` = nhanh OR giu them dong."""
    d = go_live_date(factory)
    if not d:
        return ""
    return "(%s IS NULL OR %s >= DATE '%s'%s)" % (date_expr, date_expr, d, " OR " + keep if keep else "")


def fact_filter(table: str, factory: str) -> str:
    """Dieu kien loc raw cua MOT fact su kien cho MOT nha may: bo loc cu (DELETED, quet cuoi...) + moc
    go-live. Build (qua `-v`) va --check (dem raw) cung goi ham nay -> hai ben khong the lech nhau.

    PO (chu san pham chon phuong an B, 21/09): giu PO neu ngay ke hoach tu moc tro di HOAC co luot quet
    hop le (cung SCAN_FILTER, cung khoa noi voi core_20) ngay tu moc tro di — PO len ke hoach cuoi thang 05
    nhung chay that thang 06 (PO00000248 ke hoach 27/05 quet 01/06, PO00000121 ke hoach 07/05 quet
    24/06) khong duoc mat, neu khong luot quet sau moc se mat po_no/model_code."""
    base = _fact_base(table)
    cond = _fact_go_live(table, factory)
    return base + " AND " + cond if cond else base


def _fact_base(table: str) -> str:
    if table not in _FACT_BASE:
        raise CoreError("khong co bo loc cho bang %r" % (table,))
    return globals()[_FACT_BASE[table]]


def _fact_go_live(table: str, factory: str) -> str:
    """Rieng phan moc go-live cua fact_filter ('' neu khong co moc): --check dem dong bi loai bang
    `bo loc cu AND (phan nay) IS NOT TRUE`."""
    if table not in FACT_DATE:
        raise CoreError("khong co bo loc cho bang %r" % (table,))
    keep = ""
    d = go_live_date(factory)
    if d and table == "fact_production_order":
        # = ANY(ARRAY(...)) — truy van con KHONG tuong quan, tinh MOT lan (InitPlan) ra mang cac PO co quet.
        # Raw khong co index: EXISTS trong OR thanh SubPlan quet ca t_production_scan cho tung PO (DJVN 20/09:
        # 73 giay); IN thi --check phai viet NOT (... OR x IN ...) va Postgres khong bam duoc -> qua 120 giay.
        # IS NOT NULL: mang co NULL thi `x = ANY` khong khop ra NULL -> NOT(...) cua --check cung NULL, dong bi
        # loai ma khong duoc dem.
        keep = ("o.i_prod_order_id = ANY (ARRAY(SELECT DISTINCT s.i_prod_order_id FROM public.t_production_scan s "
                "WHERE s.i_prod_order_id IS NOT NULL AND s.i_prod_order_factory_code = %s AND %s "
                "AND s.i_scan_date::date >= DATE '%s'))" % (lr._lit(factory), SCAN_FILTER, d))
    return go_live_cond(factory, FACT_DATE[table], keep)
# Scope duoc suy don vi cho dong don vi rong (chu san pham 21/09): ton LINE, DJVN 1.059 dong rong, phan
# lon la ton ra theo BOM (extract_from). core_70 viet cung 'line' — test kiem khop.
STOCK_UNIT_FILL_SCOPES = ("line",)
# Don vi da biet (sau upper/trim). Gia tri khac (DJVN line BA/HT/MG/PR/SA, TMS '1772 PCS') giu nguyen,
# --check chi dem so dong de nguoi doc biet con so do tinh theo don vi gi
STOCK_UNIT_KNOWN = frozenset({"EA", "PCS", "KG", "M", "ROLL", "SET", "L"})
# Scope ghi ton theo NHAN: mot nhan chi xuat hien mot lan moi thang trong mot nha may (chu san pham 21/09)
# -> core_70 giu dong id nho nhat. Bang bao tri cung co cot label_no nhung raw 20/09 rong 100% (TMS 24,
# DJVN 330 dong) va chu san pham chi chot cho kho -> chua ap.
STOCK_LABEL_SCOPES = ("warehouse",)
# Ton gia cong (chu san pham 21/09): moi khoa duoi day chi mot dong, giu dong ghi SAU CUNG (i_dte_log_i,
# hoa thi id lon nhat). Viet lai DOC LAP voi core_70 (DISTINCT ON thay row_number) -> lech thi --check SAI.
# Lo va don vi coalesce ve '' (B03z): cot `unit` cua core da gom NULL va '' thanh '' -> khoa khu trung
# phai gom giong vay, neu khong hai dong (NULL, '') khong khu nhau ma van roi vao cung mot nhom core va
# bi cong ca hai. production_supplier giu nguyen (raw 20/09: NULL 100%, '' 0 dong — chua co gi de gop).
STOCK_SUPPLIER_DEDUP_KEY = ("k.month", "k.material_code", "k.supplier", "k.production_supplier",
                            "coalesce(trim(k.lot_no), '')", "upper(trim(coalesce(k.unit_id, '')))")
# Scope da co luat khu trung rieng -> khong dem "nhom trung y het" o do nua
STOCK_DEDUP_SCOPES = STOCK_LABEL_SCOPES + ("supplier",)
# B09c2b2: scope lay ma DANH MUC qua material_id (doi_chieu_ky._DM_MA, cung luat CTE dm cua core_70 / core_75) thay vi
# chuoi material_code cua bang chot. Raw 02/10: hai scope nay material_id khop danh muc 100%; line / supplier TMS co
# material_id rong / tro sang vat tu khac -> giu chuoi raw. core_70 viet cung danh sach — test kiem khop.
STOCK_DM_SCOPES = ("warehouse", "maintenance")


def stock_filter(factory: str) -> str:
    """Dieu kien loc ton cua MOT nha may: bo DELETED va bo thang truoc moc go-live. Chi bo thang DUNG DANG
    truoc moc — chuoi thang rac van di tiep de ::date lam ca lan dung loi (khong bi moc nuot mat)."""
    cond = STOCK_FILTER
    # Cung ham kiem moc voi fact su kien (B03z): moc sai kieu (vd so 202606) la CoreError o ca hai noi,
    # khong phai TypeError o day va CoreError ben kia
    d = go_live_date(factory)
    if d:
        mark = d[:7]
        # month NULL: NOT (NULL ~ ...) = NULL -> dong bi loai AM THAM (TMS thi --check SAI). IS NULL cho no
        # di tiep de month_start NULL bi --check bat giong het TMS.
        cond += " AND (k.month IS NULL OR NOT (k.month ~ '%s' AND k.month < '%s'))" % (MONTH_RX, mark)
    return cond


# B09a (chu SP 30/09): ky da dong = dong DONE, khong DELETED cua t_period_closing. Chi build dung (-v period_filter);
# --check viet lai rieng (_period_keys_sql) de dot bien bo DONE / bo moc o day phai lo ra.
PERIOD_FILTER = "p.status = 'DONE' AND p." + STATE_LIVE


def period_filter(factory: str) -> str:
    """Dieu kien loc ky dong so cua MOT nha may: PERIOD_FILTER + bo ky co thang DUNG DANG truoc moc go-live (DJVN
    2026-05 la ky chay thu). Thang NULL / rac di tiep de --check bao sai MONTH_RX thay vi bi moc nuot."""
    cond = PERIOD_FILTER
    d = go_live_date(factory)
    if d:
        cond += " AND (p.month IS NULL OR NOT (p.month ~ '%s' AND p.month < '%s'))" % (MONTH_RX, d[:7])
    return cond
# Lech cho phep giua sum(closing_qty) core va raw: ca hai cong cung cac so double -> numeric, chi
# khac thu tu cong
STOCK_QTY_TOL = 1e-6
# Doi chieu doc lap tung nhom ton (B03z): closing_qty lam tron 6 chu so (cung nguong STOCK_QTY_TOL) truoc
# EXCEPT. Moi chieu chi in 5 dong dau (lech ca lich su thi dong loi van doc duoc); cung so dung cho PO.
STOCK_KEY_ROUND = 6
STOCK_KEY_SHOW = 5
# fact_stock_move (B03e2a): nhap (GR) va xuat (GI) theo nhan, hai bang raw gop mot bang -> khong nam trong
# FACT_SOURCE (nhap con khu nhan trung nen so dong core != so dong raw qua bo loc). kind -> (bang raw, bi danh,
# cot khoa, bieu thuc ngay). Bieu thuc ngay phai GIONG HET cot `date` cua core_80 (test kiem): moc go-live cat
# theo no.
# B03e2b (chu san pham 24/09): dong nhap thieu so luong lay ngay tu ban ghi ton cua nhan (bi danh `sm`, gr_date UTC
# -> +7 gio ra ngay VN) -> bieu thuc nhap tham chieu sm, moi cau dem raw phai noi sm qua _move_from. Dong xuat thieu
# ngay lay ngay VN cua luc ghi de moc go-live co cai ma cat.
MOVE_TABLE = "fact_stock_move"
MOVE_SOURCE = {
    "GR": ("t_good_receipt_result", "r", "gr_result_id",
           "CASE WHEN r.i_good_receipt_qty IS NULL AND sm.stock_movement_id IS NOT NULL AND sm.gr_qty IS NOT NULL "
           "THEN (sm.gr_date + interval '7 hours')::date ELSE r.i_good_receipt_date::date END"),
    "GI": ("t_good_issue_result", "g", "gi_result_id",
           "coalesce(g.i_good_issue_date::date, (g.i_dte_log_i + interval '7 hours')::date)"),
    # B04k (chu SP 29/09): nhap kho SX RETURN khong co dong result, so nhap that chi nam o bang lich su dieu chinh.
    # process_time la gio UTC (nhu gr_date) -> +7 gio ra ngay VN.
    "RT": ("t_stock_movement_adjustment_history", "h", "stock_mov_adj_his_id",
           "(h.process_time + interval '7 hours')::date"),
}
# move_type hop le theo kind = bang con cua ke hoach (core_80)
MOVE_TYPES = {"GR": ("purchase", "production"), "GI": ("shipping", "production"), "RT": ("purchase", "production")}
# B04k: chi hai ma thao tac nay cua bang lich su la nhap/huy nhap that (t_common_code nhom D026000). CANCEL mang
# stock_qty_change am -> cong ca hai ra so nhap rong. Ma khac (dieu chinh ton, chuyen vi tri...) khong phai nhap.
MOVE_RT_RETURN = "D026012"
MOVE_RT_CANCEL = "D026013"
MOVE_RT_OPS = (MOVE_RT_RETURN, MOVE_RT_CANCEL)
# Ma loai phieu nhap SX RETURN — dong RT tren phieu loai khac van giu, --check chi dem
MOVE_RT_GR_TYPE = "D020004"
# B04n (chu SP 29/09): RETURN am truoc moc nay (ngay VN) la du lieu nhap sai hoi dau trien khai -> giu so MES, --check
# chi dem rieng de nguoi doc khong nham voi RETURN am moi phat sinh (dem rieng, khong gan nhan)
MOVE_RT_DAU_TRIEN_KHAI = "2024-09-01"
# Ma loai phieu (gr_type/gi_type) da gap o raw 20/09. Ma khac (TMS D070001: 28 dong nhap) giu nguyen, --check
# chi dem — chua co ten ma (cho B03h) nen khong biet la loai gi
MOVE_OBJECT_TYPES = frozenset({"D020001", "D020002", "D020003", "D020004", "D020005", "D020006"})
# Hai lan xuat y het nhau (ke hoach, nhan, so luong, vi tri, ngay) ghi cach nhau duoi nguong nay: nhieu kha nang
# bam hai lan. Raw 20/09 TMS 75 dong, DJVN 0 — dieu phoi quyet giu so raw, --check chi dem.
MOVE_GI_DUP_SECONDS = 2


def move_filter(kind: str, factory: str) -> str:
    """Dieu kien loc raw cua MOT nhanh fact_stock_move: bo DELETED + moc go-live theo ngay cua chinh dong
    (ngay NULL di qua). Build (-v gr_filter / gi_filter) va --check (dem raw) cung goi ham nay."""
    base = _move_base(kind)
    cond = go_live_cond(factory, MOVE_SOURCE[kind][3])
    return base + " AND " + cond if cond else base


def _move_base(kind: str) -> str:
    """Phan loc KHONG co moc go-live cua mot nhanh: bo DELETED, rieng RT chi RETURN / CANCEL RETURN co phieu. Dem dong
    bi moc cat (check go-live) cung dung phan nay, neu khong dong ADJUST/SPLIT cua bang lich su bi dem la 'bi cat'."""
    if kind not in MOVE_SOURCE:
        raise CoreError("khong co bo loc nhap/xuat cho %r" % (kind,))
    alias = MOVE_SOURCE[kind][1]
    base = "%s.%s" % (alias, STATE_LIVE)
    if kind == "RT":
        # Bang lich su chua moi loai dieu chinh ton: chi RETURN / CANCEL RETURN co phieu nhap moi la nhap kho
        base += " AND %s.operation_type IN (%s) AND %s.i_gr_plan_id IS NOT NULL" % (
            alias, ", ".join(lr._lit(x) for x in MOVE_RT_OPS), alias)
    # B09c2b6 (chu SP 04/10, dieu phoi xac nhan ap ca fact_stock_move): bo dong cua nhan / dot in DELETED o ca ba
    # nhanh, cung dinh nghia voi core_75 de nhap/xuat theo ngay khop bien dong theo ky. Nam trong bo loc (khong viet
    # vao core_80) -> dem raw / moc go-live / kg cua --check cung bo dung dong do; nhap van LOC TRUOC KHU SAU. `sm` cua
    # core_80 giu onhand_filter tran (dong nhap cua nhan chet da bi bo truoc khi can toi sm).
    return base + " AND " + label_live(alias)


def _move_from(kind: str, factory: str) -> str:
    """Menh de FROM cua MOT nhanh raw ma move_filter(kind) dung duoc. Nhap: bang result noi `sm` GIONG core_80 (cung
    onhand_filter, moi label_id giu id nho nhat, noi theo nhan + nha may) — bieu thuc ngay nhap tham chieu sm, dem
    raw ma khong noi thi cau SQL loi, noi khac core_80 thi --check lech theo thang."""
    if kind not in MOVE_SOURCE:
        raise CoreError("khong co bo loc nhap/xuat cho %r" % (kind,))
    src, a, _key, _dx = MOVE_SOURCE[kind]
    frm = "public.%s %s" % (lr._q(src), a)
    if kind != "GR":
        return frm
    return (frm + " LEFT JOIN (SELECT s.stock_movement_id, s.label_id, s.label_factory_code, s.gr_date, s.gr_qty, "
            "row_number() OVER (PARTITION BY s.label_id ORDER BY s.stock_movement_id) AS rn FROM public.t_stock_movement s "
            "WHERE {f}) sm ON sm.label_id = {a}.label_id AND sm.label_factory_code = {a}.label_factory_code AND sm.rn = 1"
            .format(f=onhand_filter(factory), a=a))


# fact_stock_onhand (B03e3): ton theo nhan, ANH CHUP t_stock_movement luc backup (as_of = ngay cua DB raw). Khong nam
# trong FACT_SOURCE vi con khu nhan trung (moi label_id giu id nho nhat) -> --check dem rieng.
ONHAND_TABLE = "fact_stock_onhand"
ONHAND_SOURCE = ("t_stock_movement", "s", "stock_movement_id")
# Ma trang thai ton cua MES (t_common_code nhom D025000). BLOCKED la hang bi khoa, khong dung duoc -> cot blocked
# rieng; ma khac la MES them trang thai moi, --check SAI de nguoi doc quyet no la ton dung duoc hay khong.
# core_90 nhan ma BLOCKED qua -v onhand_blocked (B03e3c) -> lan dung va --check dung chung hang so nay.
ONHAND_STATUS = {"D025001": "NORMAL", "D025002": "BLOCKED"}
ONHAND_BLOCKED = "D025002"


def onhand_filter(factory: str) -> str:
    """Dieu kien loc raw cua fact_stock_onhand: CHI bo DELETED, KHONG cat moc go-live. Anh chup ton hom nay: nhan
    nhap truoc moc ma con nam trong kho van la hang that (DJVN raw 20/09: 1.578 nhan, 1.351.820,29) -> giu, gan co
    before_go_live. `factory` nhan de cung chu ky voi cac bo loc khac (va kiem ma nha may)."""
    if factory not in lr.LIVE.values():
        raise CoreError("ma nha may la: %r" % (factory,))
    return "%s.%s" % (ONHAND_SOURCE[1], STATE_LIVE)


def onhand_go_live(factory: str) -> str:
    """'YYYY-MM-DD' cua moc go-live de core_90 gan co before_go_live (gr_date < moc); '' neu khong co moc. Ma nha may
    la -> CoreError nhu onhand_filter: go_live_date tra None cho ma la, se thanh '' va mat co am tham."""
    if factory not in lr.LIVE.values():
        raise CoreError("ma nha may la: %r" % (factory,))
    return go_live_date(factory) or ""


def as_of_date(db: str) -> str:
    """Ngay cua anh chup ton = ngay trong ten DB raw (raw_tms_20260920 -> '2026-09-20'), khong phai hom nay:
    dung lai kho tu ban backup cu thi ton van mang ngay cua ban do."""
    p = lr.parse_raw(db)
    if not p:
        raise CoreError("khong lay duoc ngay anh chup tu ten DB %r" % (db,))
    d = p[1]
    return "%s-%s-%s" % (d[:4], d[4:6], d[6:])


# fact_stock_period (B09c2a, chu SP 01-02/10): bien dong ton kho theo ky INVENTORY da dong x vat tu, 10 cot nhu
# /stock-closing-report (core_75). Nguon t_stock_movement_adjustment_history cat theo gio dong ky — CUNG nguon voi
# dong RT cua fact_stock_move -> hai bang khong bao gio cong chung. --check (_check_stock_period) tinh lai bang
# doi_chieu_ky (ANH_XA + sql_dong + them_ton), khong doc core_75.
# Cot so theo thu tu cot API (doi_chieu_ky.COLS_API); ten cot kho o doi_chieu_ky.COT_KHO — test so hai danh sach.
STOCK_PERIOD_TABLE = "fact_stock_period"
STOCK_PERIOD_QTY = ("month_start_qty", "gr_to_wh", "except_gr", "adj_increase", "gi_to_line", "except_gi",
                    "adj_decrease", "current_qty", "closing_qty", "gap_qty")
STOCK_PERIOD_KEYS = ("month", "start_utc", "end_utc", "material_code")
STOCK_PERIOD_TYPE = "INVENTORY"
# Ma RETURN: dong am chi log (chu SP 02/10: giu so MES, TMS 2024-02 101 dong TA24653)
STOCK_PERIOD_RETURN = "D026012"


# fact_quality_claim (B03o): khieu nai / bao loi chat luong, ba bang raw gop mot bang (core_93), khoa (source, src_id).
# source -> (bang raw, bi danh trong core_93, cot khoa). Khong nam trong FACT_SOURCE: dem rieng tung source.
CLAIM_TABLE = "fact_quality_claim"
CLAIM_SOURCE = {
    "iqc": ("t_iqc_defect_report", "iq", "iqc_defect_report_id"),
    "pqc": ("t_pqc_defect", "pq", "i_pqc_defect_id"),
    "market": ("t_market_defect", "mk", "market_defect_id"),
}
# Cot chu tu go cua core_93 (da qua clean_text): --check so moi o voi clean_text(raw) va tim o dai qua CLAIM_TEXT_MAX
CLAIM_TEXT_COLS = ("what", "when", "where", "who", "why", "how", "how_many", "detail", "content", "root_cause",
                   "root_cause_non_detection", "preventive_action", "preventive_action_non_detection", "remark",
                   "answer_1", "answer_2", "answer_3", "answer_4", "answer_5", "answer_6", "answer_7")
# Nguong cat cua clean_text (core_05) — test kiem khop
CLAIM_TEXT_MAX = 200


def claim_filter(source: str, factory: str) -> str:
    """Dieu kien loc raw cua MOT nhanh fact_quality_claim: CHI bo DELETED + dung ma nha may, KHONG moc go-live (chu
    san pham 25/09, phuong an C: khieu nai truoc 06 nhap MES sau go-live la that -> giu, gan co claim_before_go_live).
    Lan dung dung ham nay qua -v claim_<source>_filter; --check tinh lai tu raw bang SQL viet rieng (_claim_keys_sql)."""
    if source not in CLAIM_SOURCE:
        raise CoreError("khong co bo loc khieu nai cho %r" % (source,))
    if factory not in lr.LIVE.values():
        raise CoreError("ma nha may la: %r" % (factory,))
    a = CLAIM_SOURCE[source][1]
    return "%s.%s AND %s.i_factory_code = %s" % (a, STATE_LIVE, a, lr._lit(factory))


def claim_go_live(factory: str) -> str:
    """'YYYY-MM-DD' cua moc go-live de core_93 gan co claim_before_go_live; '' neu khong co moc (FAC01 -> co luon
    false). Ma nha may la -> CoreError: go_live_date tra None cho ma la, se thanh '' va mat co am tham."""
    if factory not in lr.LIVE.values():
        raise CoreError("ma nha may la: %r" % (factory,))
    return go_live_date(factory) or ""


# B08 (G10.3): bang gop theo ngay (core_98_facts_daily.sql) — chi count/sum tu fact vua dung, khong doc raw. Moi bang:
# (fact goc, cot ngay, cot khoa, {cot so cua facts: bieu thuc tong tren fact goc}). CHI --check dung (tinh lai doc lap
# tu fact goc theo nha may x thang x cot tach loai), core_98 KHONG doc hang so nay. Cot tach loai = cot khoa ma
# --check so rieng tung gia tri (scope/level/input_type/kind: khong bao gio cong chung). Cot cua bang phai DUNG
# bang khoa + cot so: cot la (vd ty le oa_pct) -> SAI — ty le khong cong duoc qua ngay/line, chi luu tu va mau.
FACTS_DAILY = {
    "facts_daily_output": ("fact_production_scan", "date", ("date", "shift", "line_id", "line_code", "model_code"), (),
                           {"rows": "count(*)", "qty": "sum(qty)"}),
    "facts_daily_po": ("fact_production_order", "plan_date", ("plan_date", "line_id", "line_code", "model_code", "status"),
                       (), {"po_count": "count(*)", "plan_qty": "sum(plan_qty)", "actual_qty": "sum(actual_qty)",
                            "defect_qty": "sum(defect_qty)",
                            # B09d4b: tu / mau avgTactTime — chi lenh co tact (> 0, huu han), nhu ideal_minutes
                            "tact_sum": "coalesce(sum(tact_sec::numeric) FILTER (WHERE tact_sec > 0 "
                                        "AND tact_sec < 'Infinity'), 0)",
                            "tact_po_count": "count(*) FILTER (WHERE tact_sec > 0 AND tact_sec < 'Infinity')"}),
    "facts_daily_defect": ("fact_defect", "date", ("date", "level", "input_type", "line_id", "line_code", "model_code",
                                                   "symptom_code", "part_material_code"), ("level", "input_type"),
                           {"rows": "count(*)", "qty": "sum(qty)", "scrap_qty": "sum(scrap_qty)"}),
    "facts_daily_loss": ("fact_loss_time", "date", ("date", "scope", "is_valid", "productivity", "line_id", "line_code",
                                                    "workstation_code", "equipment_code"), ("scope", "is_valid"),
                         {"rows": "count(*)", "minutes": "sum(minutes)"}),
    "facts_daily_move": ("fact_stock_move", "date", ("date", "kind", "move_type", "plan_no", "material_code"), ("kind",),
                         {"rows": "count(*)", "qty": "sum(qty)", "qty_null_rows": "count(*) FILTER (WHERE qty IS NULL)"}),
}
# OEE line x ngay: nhieu nguon (lich process cuoi / dung line / quet / loi MANUAL) -> kiem rieng (_check_facts_daily)
FACTS_OEE_TABLE = "facts_daily_line_oee"
FACTS_OEE_KEYS = ("line_id", "line_code", "date")
# B08b: ideal_minutes (tu so OP, tact cua lenh) + no_tact_qty (san luong khong co tact) — xem core_98 muc 6
FACTS_OEE_COLS = ("work_minutes", "line_loss_minutes", "out_qty", "defect_qty_manual", "fixed_shifts", "overlap",
                  "night_scan_no_calendar", "ideal_minutes", "no_tact_qty")
FACTS_DAILY_TABLES = tuple(FACTS_DAILY) + (FACTS_OEE_TABLE,)
# So lam tron truoc khi so tong (sum numeric chinh xac, lam tron chi de doc)
FACTS_ROUND = 6
FACT_TABLES = tuple(FACT_SOURCE) + (DEFECT_TABLE, STOCK_TABLE, STOCK_PERIOD_TABLE, MOVE_TABLE, ONHAND_TABLE, WF_TABLE,
                                    SW_TABLE, CLAIM_TABLE, LINE_MIN_TABLE, LOT_TABLE, SERIAL_DEFECT_TABLE) + FACTS_DAILY_TABLES
# B06 (G10.1): graph danh muc (core_98_kg.sql). Khong phai dim (khong mot bang raw nguon) cung khong phai fact (khong
# moc go-live rieng) -> nhom rieng, --check rieng (_check_kg).
KG_NODE_TABLE = "kg_node"
KG_EDGE_TABLE = "kg_edge"
KG_TABLES = (KG_NODE_TABLE, KG_EDGE_TABLE)
KG_LAYER = "danh_muc"
# Nguon cua tung loai nut: (loai, bang, cot id, cot ma, cot ten, cot trang thai). Chi --check dung (dem theo loai va
# tinh lai doc lap): may / vat tu / doi tac doc thang bang raw, KHONG qua dim_* nhu core_98 -> dim noi nham thi lech.
# PO la nut cua fact_production_order (da bo DELETED + moc go-live, so dong da so voi raw o _check_facts).
# MHM-P2a vong 2: cot id cua bang t_md_* = PK trong luoc do A (None o day; khai tay la hai nguon -> import loi); cot ma /
# ten / trang thai la lua chon hien thi (khai tay) nhung phai co trong A. Bang ngoai t_md_* (A chi quet t_md_*) giu id
# khai tay. Xem mo_hinh_mien.sinh_node_source.
MO_HINH_MIEN = mhm.nap_b()
KG_NODE_KHAI = (
    ("factory", "public.t_md_factory", None, "i_factory_code", "i_name", "i_state"),
    ("plant", "public.t_md_plant", None, "i_code", "i_name", "i_state"),
    ("team", "public.t_md_team", None, "i_code", "i_name", "i_state"),
    ("group", "public.t_md_group", None, "i_code", "i_name", "i_state"),
    ("part", "public.t_md_part", None, "i_code", "i_name", "i_state"),
    ("line", "public.t_md_line", None, "i_code", "i_name", "i_state"),
    ("process", "public.t_md_process", None, "i_code", "name", "i_state"),
    ("work_station", "public.t_md_work_station", None, "i_code", "i_name", "i_state"),
    ("equipment", "public.t_md_equipment_id", None, "i_code", "i_name", "i_state"),
    ("material", "public.t_md_material_master", None, "i_code", "i_name", "i_state"),
    ("partner", "public.t_partner_code", "i_partner_code_id", "i_code", "i_national_name", "i_state"),
    ("po", SCHEMA + ".fact_production_order", "po_id", "po_no", "NULL", "state"),
    # B38: dich cua canh loi_hien_tuong; doc thang raw (core_98 doc dim_defect_symptom), giu ca DELETED / HIDDEN
    ("symptom", "public.t_md_defect_symptom_detail", None, "i_code", "name", "i_state"),
    # B39: dich cua canh may_dung_vi / line_dung_vi; doc thang raw (core_98 doc dim_loss_cause). t_loss_cause KHONG co
    # cot ma rieng (chi id + ten, xem core_40) -> ma NULL, ten = loss_cause (NOT NULL trong DDL, raw 28/09 0 dong NULL)
    ("loss_cause", "public.t_loss_cause", "loss_cause_id", "NULL", "loss_cause", "i_state"),
)
KG_NODE_SOURCE = mhm.sinh_node_source(MO_HINH_MIEN, KG_NODE_KHAI)
KG_NODE_TYPES = tuple(x[0] for x in KG_NODE_SOURCE)
# Cay to chuc cho phep tinh lai doc lap: (loai con, bang con, cot id con, cot id cha, cot nha may cua cha, loai cha,
# bang cha, cot id cha trong bang cha). Canh = con co (id cha, nha may cha) nam trong bang cha.
# MHM-P1 (22/10): SINH tu luoc do A (cha-con, cot fk) + tep khai tay B (vai tro canh 'chua'), thay ban viet tay; B tham
# chieu loai khong co trong A thi import loi (app/dw/mo_hinh_mien.py). Test tai hien ban cu: tests/test_mo_hinh_mien.py.
# MHM-P2a: moi cot cua ca hai phia FK tu A (phia cha = PK cua bang cha); KG_TREE_NHA_MAY = cot ma nha may trong PK cua
# moi nut (phia cha cua dieu kien (id, nha may) trong _kg_edge_src_sql) — dict rieng de KG_TREE giu dang 8 o.
KG_TREE = mhm.sinh_kg_tree(MO_HINH_MIEN, KG_NODE_SOURCE)
KG_TREE_NHA_MAY = mhm.sinh_kg_nha_may(MO_HINH_MIEN)
# Phan them o P1 (chua noi vao SQL KG): nut HQ ao, co la_cuoi (final_yn), loai tram may / nguoi / khong.
KG_THEM = mhm.sinh_kg_them(MO_HINH_MIEN)
KG_HQ = KG_THEM["hq"]
KG_LA_CUOI = KG_THEM["la_cuoi"]
KG_LOAI_TRAM = KG_THEM["loai_tram"]
KG_TREE_REL = "chua"
# MHM-P2b1: rel cua tung hang KG_TREE = vai tro cua canh trong B (chua / phan_loai...), {(loai cha, loai con): rel}. Dict
# rieng de KG_TREE giu dang 8 o. KG_WALK_BO_REL: rel cay ma walk bang chung khong di (B kg.rel.<vai>.di_walk: false).
KG_TREE_RELS = mhm.sinh_kg_rel(MO_HINH_MIEN)
KG_WALK_BO_REL = mhm.rel_khong_walk(MO_HINH_MIEN)
# MHM-P2b1: nut cay KG loai MOI (sinh tu A + B, khong co dong viet tay trong core_98) — SQL nut sinh boi _kg_cay_nut_sql
KG_NODE_SINH = mhm.nut_sinh(MO_HINH_MIEN, KG_NODE_KHAI)
# MHM-B1-LOC: EVERY tree edge (org tree and the new trees alike) takes only
# rows of the DB factory: the MES PK is (id, factory code) and one factory's
# raw may hold a copy of the other factory's catalogue with the SAME id
# (backup 23/10: TMS held 8 DJVN1 work_form rows, id 12..24, duplicating FAC01
# ids) -> without filtering, a (factory, type, id) node collides and a DJVN1
# edge lands on a FAC01 node. There is no exception set for the org tree:
# _kg_cay_canh_sql, _kg_edge_src_sql, _kg_node_keys_sql and the handwritten
# org nodes in core_98_kg.sql all filter by factory, as do the generated
# nodes in _kg_cay_nut_sql.
# Moi quan he (loai nguon, rel, loai dich) hop le. Canh khac (rel la / sai chieu) -> --check SAI.
KG_RELS = tuple((p, KG_TREE_RELS[(p, c)], c) for c, _t, _i, _pi, _pf, p, _pt, _pc in KG_TREE) + (
    ("material", "bom_con", "material"), ("po", "po_tren_line", "line"), ("po", "po_lam_model", "material"),
    ("partner", "ncc_da_nhap", "material"), ("po", "po_quet_tram", "work_station")) + tuple(
    # B38: canh loi tu NOI GHI loi (tram; khong co tram thi cong doan; roi chuyen — KG_DEFECT_PLACE_TYPE). Chuyen cua
    # loi = chuyen cua tram ghi loi (mac dinh cho chu san pham xac nhan, B38b); hien tuong chi co o loi thanh pham,
    # ma loi thanh pham chi ghi tram -> mot bo; linh kien ghi du ba muc -> ba bo.
    [("po", "po_co_loi", t) for t in ("work_station", "process", "line")]
    + [("work_station", "loi_hien_tuong", "symptom")]
    + [(t, "loi_linh_kien", "material") for t in ("work_station", "process", "line")]
    # B39: dung may (scope machine) va dung chuyen (scope production) la HAI rel rieng, khong bao gio chung mot canh
    # (luat 20/09: 30 phut dung mot may khong bang 30 phut dung ca chuyen)
    + [("line", "may_dung", "equipment"), ("equipment", "may_dung_vi", "loss_cause"), ("po", "line_dung", "line"),
       ("line", "line_dung_vi", "loss_cause")]
    # B40a (N5): xuat kho cho san xuat — PO / chuyen cua ke hoach xuat nhan vat tu (core_98_kg_n4.sql)
    + [("po", "po_nhan_vat_tu", "material"), ("line", "line_nhan_vat_tu", "material")]
    # B40b (N4 + N6): NCC giao / kiem nhap vat tu theo ngay (core_98_kg_n5.sql) — khong nut phieu
    + [("partner", "ncc_giao_vat_tu", "material"), ("partner", "ncc_kiem_nhap", "material")]
    # B40c (N7 + N8): khieu nai doi tac -> vat tu, bao tri chuyen -> may (core_98_kg_n6.sql) — khong nut phieu
    + [("partner", "khieu_nai", "material"), ("line", "may_bao_tri", "equipment")]
    # B40d1 (N9): NCC duoc dat mua vat tu theo ngay dat (core_98_kg_n7.sql) — khong nut PO mua
    + [("partner", "ncc_dat_mua", "material")])
# B36: loai moc thoi gian cua TUNG rel, khai tuong minh: rel moi trong KG_RELS ma quen khai -> --check SAI (khong duoc
# lot khoi phep kiem ngay chi vi quen them ten). 'su_kien' = ngay cua su kien, bat buoc du first_date + last_date;
# 'hieu_luc' = khoang hieu luc danh muc, first tu du lieu, last NULL = con hieu luc hoac xoa khong ro ngay.
KG_TIME_KINDS = ("su_kien", "hieu_luc")
KG_REL_TIME = {KG_TREE_REL: "hieu_luc", "bom_con": "hieu_luc", "po_tren_line": "su_kien", "po_lam_model": "su_kien",
               "ncc_da_nhap": "su_kien", "po_quet_tram": "su_kien", "po_co_loi": "su_kien",
               "loi_hien_tuong": "su_kien", "loi_linh_kien": "su_kien", "may_dung": "su_kien",
               "may_dung_vi": "su_kien", "line_dung": "su_kien", "line_dung_vi": "su_kien",
               "po_nhan_vat_tu": "su_kien", "line_nhan_vat_tu": "su_kien", "ncc_giao_vat_tu": "su_kien",
               "ncc_kiem_nhap": "su_kien", "khieu_nai": "su_kien", "may_bao_tri": "su_kien",
               "ncc_dat_mua": "su_kien",
               # MHM-P2b1: moi rel cay KG (vai tro B) la khoang hieu luc danh muc nhu 'chua'
               **{r: "hieu_luc" for r in KG_TREE_RELS.values()}}
# B39: bon rel dung may (core_98_kg_n3.sql). n_rows = so LAN DUNG, khong co cot phut: so phut doc tu fact_loss_time
# (sum(minutes) FILTER is_valid, tach scope) — phut trong graph se bi cong lan qua duong di.
KG_REL_LOSS = ("may_dung", "may_dung_vi", "line_dung", "line_dung_vi")
# Scope duy nhat cua tung rel dung (do phu o --check tinh tren lan dung hop le CUNG scope)
KG_LOSS_SCOPE = {"may_dung": "machine", "may_dung_vi": "machine", "line_dung": "production",
                 "line_dung_vi": "production"}
# B37: rel MUC NGAY (core_98_kg_n1.sql): mot canh moi (hai dau, ngay, ca, shift_defaulted) -> ngay va ca nam trong
# khoa trung; bat bien first_date = last_date NOT NULL, shift NOT NULL. Rel ngoai tuple nay KHONG duoc mang ca.
# B38: + ba rel loi (core_98_kg_n2.sql), mot canh moi (hai dau, ngay, ca, level).
# B39: + bon rel dung may, ca LUON co (fact_loss_time gom ma ca la ve ca 1 + shift_defaulted nhu luot quet)
# B40a: hai rel xuat kho cho san xuat (core_98_kg_n4.sql). Bang xuat KHONG ghi ca -> canh muc ngay KHONG ca: shift
# NULL, shift_defaulted false (bat bien rieng, KHONG phai KG_REL_SHIFT_OPTIONAL — o do ca NULL la thieu that tren
# dong co cot ca; o day khong co cot ca nao de thieu).
KG_REL_MOVE = ("po_nhan_vat_tu", "line_nhan_vat_tu")
# B40b: hai rel NCC -> vat tu (core_98_kg_n5.sql), cung KHONG ca nhu xuat kho (bang nhap / kiem khong ghi ca)
KG_REL_RECEIPT = ("ncc_giao_vat_tu", "ncc_kiem_nhap")
# B40c: khieu nai / bao tri (core_98_kg_n6.sql), moi dong fact la MOT phieu; bang phieu khong ghi ca nhu xuat kho
KG_REL_CLAIM_MAINT = ("khieu_nai", "may_bao_tri")
# B40d1: dat mua (core_98_kg_n7.sql) — doc thang raw PO mua (chua co fact PO mua trong kho), dong PO khong ghi ca
KG_REL_PUR = ("ncc_dat_mua",)
# Rel muc ngay KHONG co cot ca nao: shift NULL + shift_defaulted false la bat bien (_check_kg_daily)
KG_REL_NO_SHIFT = KG_REL_MOVE + KG_REL_RECEIPT + KG_REL_CLAIM_MAINT + KG_REL_PUR
KG_REL_DAILY = ("po_quet_tram", "po_co_loi", "loi_hien_tuong", "loi_linh_kien") + KG_REL_LOSS + KG_REL_MOVE + \
    KG_REL_RECEIPT + KG_REL_CLAIM_MAINT + KG_REL_PUR
# B39b: DON VI cua kg_edge.n_rows theo tung rel muc ngay — cho tool / LLM doc graph biet n_rows dem cai gi. Rel dung
# may: n_rows la so LAN DUNG, khong phai thoi gian; cau "dung bao lau" phai lay sum(minutes) FILTER (WHERE is_valid) cua
# fact_loss_time theo DUNG scope (machine / production khong bao gio cong chung), KHONG bao gio lay n_rows. Rel muc ngay
# moi ma quen khai don vi -> test tinh do.
_KG_LOSS_UNIT = ("so lan dung — thoi gian dung = sum(minutes) FILTER (WHERE is_valid) cua fact_loss_time theo scope, "
                 "KHONG lay n_rows")
# B40a: rel xuat kho — n_rows la so DONG XUAT; "xuat bao nhieu" lay sum(qty) cua fact_stock_move, khong bao gio n_rows
_KG_MOVE_UNIT = "so dong xuat — so luong = sum(qty) cua fact_stock_move, KHONG lay n_rows"
KG_REL_N_ROWS = {"po_quet_tram": "so luot quet", "po_co_loi": "so dong loi", "loi_hien_tuong": "so dong loi",
                 "loi_linh_kien": "so dong loi", "may_dung": _KG_LOSS_UNIT, "may_dung_vi": _KG_LOSS_UNIT,
                 "line_dung": _KG_LOSS_UNIT, "line_dung_vi": _KG_LOSS_UNIT, "po_nhan_vat_tu": _KG_MOVE_UNIT,
                 "line_nhan_vat_tu": _KG_MOVE_UNIT,
                 # B40b: "giao bao nhieu" = sum(qty) dong GR mua cua fact_stock_move; "kiem bao nhieu" = sum(qty) /
                 # sum(ng_qty) cua fact_inspection — n_rows chi dem dong
                 "ncc_giao_vat_tu": "so dong nhap mua (GR) — so luong = sum(qty) cua fact_stock_move, KHONG lay n_rows",
                 "ncc_kiem_nhap": "so lan kiem — so luong = sum(qty) / sum(ng_qty) cua fact_inspection, KHONG lay "
                                  "n_rows",
                 # B40c: n_rows dem PHIEU. ng_qty ba source la ba don vi (vat tu / loi SX / hang khach tra) -> chi cong
                 # trong MOT source (level cua canh), khong bao gio cong chung
                 # B40c3: dich khac nhau theo source (KG_CLAIM_DST) -> ghi vao mo ta de LLM khong doc canh iqc la
                 # "model bi khieu nai"
                 "khieu_nai": "so phieu khieu nai — so luong = sum(ng_qty) cua fact_quality_claim CUNG source (level), "
                              "KHONG lay n_rows, khong cong giua source; dich: iqc = linh kien loi NCC giao (part_id), "
                              "pqc / market = model / vat tu (material_id)",
                 "may_bao_tri": "so phieu bao tri dinh ky (fact_maintenance) — khong co so luong / thoi gian",
                 # B40d1: n_rows dem DONG chi tiet PO mua (mot vat tu tren mot don), khong phai so luong dat; kho chua
                 # co bang so luong dat -> noi ro de LLM khong cong n_rows thanh "dat bao nhieu"
                 "ncc_dat_mua": "so dong PO mua (dong chi tiet don mua) theo NGAY DAT — KHONG phai so luong dat (kho "
                                "chua co bang so luong dat), KHONG lay n_rows lam so luong; ngay hen ve chua co trong "
                                "graph"}
# B38: rel muc ngay ma ca DUOC NULL: loi ghi khong ca giu NULL (core_30 khong gom ve ca 1 nhu luot quet — NULL o loi la
# thieu that, xem core_30) va shift_defaulted = false. Rel muc ngay ngoai tuple nay van bat buoc co ca.
KG_REL_SHIFT_OPTIONAL = ("po_co_loi", "loi_hien_tuong", "loi_linh_kien")
# B38: rel BAT BUOC mang level va cac muc duoc phep. product va part dem hai don vi khac nhau (luat B03c) -> level nam
# trong khoa canh, khong bao gio gop. Rel ngoai dict nay phai level NULL (--check SAI neu lot).
KG_REL_LEVEL = {"po_co_loi": ("product", "part"), "loi_hien_tuong": ("product",), "loi_linh_kien": ("part",),
                # B40b: level cua kiem nhap la MA qc_result MES giu nguyen (khong suy dat / khong dat — luat cho chu
                # san pham); nghia khac han product/part cua rel loi, hai tap khong bao gio giao nhau (test kiem)
                "ncc_kiem_nhap": ("D024001", "D024002", "D024003"),
                # B40c: khieu nai level = nguon phieu (ba don vi ng_qty khac nhau -> khong chung canh); bao tri level =
                # MA app_status MES giu nguyen (SAVED / IN-APPROVAL / APPROVED / REJECTED — "da bao tri" chua chot)
                "khieu_nai": ("iqc", "pqc", "market"),
                "may_bao_tri": ("D018001", "D018002", "D018003", "D018004")}
# B38: noi ghi loi cua mot dong fact_defect = tram, khong co tram thi cong doan, roi chuyen. Cot *_code khac NULL
# nghia la core_30 noi duoc theo (id, nha may) -> nut ton tai; id tran co the tro dong nha may khac. {a} = bi danh.
KG_DEFECT_PLACE_TYPE = ("CASE WHEN {a}.workstation_code IS NOT NULL THEN 'work_station' WHEN {a}.process_code IS NOT NULL "
                        "THEN 'process' WHEN {a}.line_code IS NOT NULL THEN 'line' END")
KG_DEFECT_PLACE_ID = ("CASE WHEN {a}.workstation_code IS NOT NULL THEN {a}.workstation_id WHEN {a}.process_code IS NOT "
                      "NULL THEN {a}.process_id WHEN {a}.line_code IS NOT NULL THEN {a}.line_id END")
# Dong loi nao thanh canh (chung ba rel): co ngay; thanh pham chi MANUAL (AUTO la may ghi, khong PO / ca, API MES
# khong tra — luat B04c: khong vao graph, chi dem); co noi ghi noi duoc.
_KG_DEFECT_OK = ("{a}.date IS NOT NULL AND ({a}.level = 'part' OR {a}.input_type = 'MANUAL') AND "
                 "coalesce({a}.workstation_code, {a}.process_code, {a}.line_code) IS NOT NULL")
# B39b: PO noi duoc cua MOI fact vao graph (luot quet, dong loi, lan dung chuyen) — MOT hang dung chung: (id, nha may
# cua PO tren dong) nhu core_20/30/40. Dong tro PO nha may khac trung id thi khong; KHONG suy tu po_no (PO so lenh NULL
# trung id voi PO nha may khac thi po_no khong phan biet duoc — B39 vong 2). Ba ban chep tay truoc day de lech nhau.
_KG_PO = "{a}.po_factory_code = {a}.factory AND {a}.po_id IN (SELECT o.po_id FROM {s}.fact_production_order o)"
# B39: lan dung nao thanh canh: HOP LE (0 <= loss_time <= 86400 giay; dong sai la loi he thong MES, luat 20/09 — chi dem)
# va DUNG scope cua rel (hai loai dung khong bao gio chung canh). Hai dau noi duoc = cot *_code / cause_name cua
# fact_loss_time khac NULL (core_40 noi theo (id, nha may); t_loss_cause.loss_cause NOT NULL nen ten NULL = khong noi).
_KG_LOSS_OK = "{a}.is_valid AND {a}.scope = "
_KG_LOSS_EQ = "{a}.equipment_code IS NOT NULL"
_KG_LOSS_LINE = "{a}.line_code IS NOT NULL"
_KG_LOSS_CAUSE = "{a}.cause_name IS NOT NULL"
_KG_LOSS_KEY = (("first_date", "date"), ("shift", "shift"), ("shift_defaulted", "shift_defaulted"))
# B40a: dong xuat nao thanh canh (chung hai rel): xuat cho SAN XUAT (khong xuat ban), co ngay, vat tu noi duoc danh muc
# (material_code khac NULL = core_80 noi theo (id, nha may)). Chuyen noi duoc = line_code khac NULL; PO = _KG_PO.
_KG_MOVE_OK = ("{a}.kind = 'GI' AND {a}.move_type = 'production' AND {a}.date IS NOT NULL AND "
               "{a}.material_code IS NOT NULL")
_KG_MOVE_LINE = "{a}.line_code IS NOT NULL"
# B40b: dong nhap nao thanh canh ncc_giao_vat_tu: CHI GR mua (RT RETURN / CANCEL RETURN la tra / huy nhap, khong phai
# NCC giao), co ngay, vat tu noi duoc, NCC noi duoc (partner_id khac NULL = core_80 noi t_partner_code theo (id, nha may))
_KG_RECEIPT_GR = ("{a}.kind = 'GR' AND {a}.move_type = 'purchase' AND {a}.date IS NOT NULL AND "
                  "{a}.material_code IS NOT NULL AND {a}.partner_id IS NOT NULL")
# B40b: lan kiem nao thanh canh ncc_kiem_nhap: theo ke hoach nhap mua, co ngay, vat tu + NCC noi duoc, qc_result la
# mot trong ba ma KG_REL_LEVEL (ma la / NULL chi dem o _check_kg_receipt — khong doan nghia)
_KG_RECEIPT_QC = ("{a}.inspect_kind = 'plan' AND {a}.move_type = 'purchase' AND {a}.date IS NOT NULL AND "
                  "{a}.material_code IS NOT NULL AND {a}.partner_id IS NOT NULL AND "
                  "{a}.qc_result IN ('D024001', 'D024002', 'D024003')")
# B40c: phieu khieu nai nao thanh canh khieu_nai: co ngay, vat tu + doi tac NOI DUOC (material_id / partner_id cua
# core_93 lay tu dong danh muc -> khac NULL = noi duoc theo (id, nha may)), source la mot trong ba nguon. KHONG loc
# claim_before_go_live (luat C). Thieu gi chi dem o _check_kg_claim_maint.
# B40c2 (luat chu SP 30/09): dich canh theo source — iqc la LINH KIEN loi NCC giao (part_id; material_id cua phieu iqc
# la vat tu/thanh pham ghi tren phieu, TMS 9/18 phieu khac part), market la model (material_id), pqc giu material_id
# (i_material_defect_id — cot vat tu duy nhat cua t_pqc_defect). Mot bieu thuc dung chung cho SQL n6 (test kiem tung
# byte), khoa cong nguoc va dem no_material, de ba noi khong the lech nghia.
KG_CLAIM_DST = "(CASE WHEN {a}.source = 'iqc' THEN {a}.part_id ELSE {a}.material_id END)"
_KG_CLAIM_OK = ("{a}.date IS NOT NULL AND " + KG_CLAIM_DST + " IS NOT NULL AND {a}.partner_id IS NOT NULL AND "
                "{a}.source IN ('iqc', 'pqc', 'market')")
# B40c: phieu PM nao thanh canh may_bao_tri: co ngay lam VA khong sau anh chup (is_future false — ngay tuong lai la ke
# hoach), may noi duoc danh muc (equipment_code: equipment_id cua core_65 la id tren BANG NOI, co ca khi may mo coi),
# chuyen cua may noi duoc, app_status la mot trong bon ma KG_REL_LEVEL (ma la / NULL chi dem)
_KG_MAINT_OK = ("{a}.date IS NOT NULL AND {a}.is_future = false AND {a}.equipment_code IS NOT NULL AND "
                "{a}.line_id IS NOT NULL AND {a}.app_status IN ('D018001', 'D018002', 'D018003', 'D018004')")
# B40d1 (N9): dong PO mua nao vao canh ncc_dat_mua (core_98_kg_n7.sql qua -v pur_filter; h = don, d = dong chi tiet).
# PO mua la bang su kien -> bo DELETED o CA don lan dong (dong song tren don da xoa la don khong con). Ngay dat la chuoi
# 'YYYY-MM-DD' (raw 03/10: 100% hai nha may) -> chi ep kieu khi dung dang va la ngay co that: rac thanh NULL, khong
# lam vo ca lan dung, --check dem rieng. Moc go-live DJVN cat theo ngay dat (03–05/2026 la don chay thu).
PUR_FILTER = "d.i_state <> 'DELETED' AND h.i_state <> 'DELETED'"
PUR_DATE = ("CASE WHEN btrim(h.i_purchase_order_date) ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' "
            "AND pg_input_is_valid(btrim(h.i_purchase_order_date), 'date') THEN btrim(h.i_purchase_order_date)::date END")


def pur_filter(factory: str) -> str:
    """Dieu kien loc dong PO mua (bi danh h / d) cho MOT nha may: bo DELETED + moc go-live theo ngay dat. Chi build
    dung (qua -v); --check tinh lai viet bo loc rieng (_kg_pur_src_sql) de sua mot ben thi lech, bat duoc."""
    if factory not in lr.LIVE.values():
        raise CoreError("ma nha may la: %r" % (factory,))
    cond = go_live_cond(factory, PUR_DATE)
    return PUR_FILTER + " AND " + cond if cond else PUR_FILTER
# B37: phep cong nguoc canh muc ngay ve fact goc, dang dang ky chung (B38/B39 them MOT dong): (rel, fact, cap cot
# (cot kg_edge, cot fact) cua khoa cong, dieu kien fact "luot nao thanh canh" — {a} = bi danh bang fact, {s} = schema;
# GIONG HET WHERE cua file SQL tao canh, test kiem). sum(n_rows) cua canh theo khoa phai = count(*) fact theo khoa do;
# luot fact bi dieu kien loai ra chi dem + log. B38: cot fact co the la bieu thuc (co {a}), vd noi ghi loi.
KG_EDGE_SUM = (
    # B37b(4): khoa co src_id nhu cac rel khac — cung (ngay, ca, tram) quet tu nhieu PO; thieu src_id thi canh doi PO
    # nhung giu tong theo tram van lot
    ("po_quet_tram", "fact_production_scan", (("first_date", "date"), ("shift", "shift"), ("src_id", "po_id"),
                                              ("dst_id", "workstation_id")),
     # B39 vong 2 (B37b(1)): PO theo (id, nha may) bang po_factory_code, khong suy tu po_no. B37b(2): luot ngay NULL
     # khong thanh canh muc ngay (first_date NOT NULL la bat bien) -> loai tuong minh, duoc dem o phan "loai ra"
     "{a}.workstation_id IS NOT NULL AND {a}.date IS NOT NULL AND " + _KG_PO),
    ("po_co_loi", "fact_defect", (("first_date", "date"), ("shift", "shift"), ("level", "level"), ("src_id", "po_id"),
                                  ("dst_type", KG_DEFECT_PLACE_TYPE), ("dst_id", KG_DEFECT_PLACE_ID)),
     _KG_DEFECT_OK + " AND " + _KG_PO),
    ("loi_hien_tuong", "fact_defect", (("first_date", "date"), ("shift", "shift"), ("level", "level"),
                                       ("src_type", KG_DEFECT_PLACE_TYPE), ("src_id", KG_DEFECT_PLACE_ID),
                                       ("dst_id", "symptom_id")),
     _KG_DEFECT_OK + " AND {a}.level = 'product' AND {a}.symptom_id IS NOT NULL"),
    ("loi_linh_kien", "fact_defect", (("first_date", "date"), ("shift", "shift"), ("level", "level"),
                                      ("src_type", KG_DEFECT_PLACE_TYPE), ("src_id", KG_DEFECT_PLACE_ID),
                                      ("dst_id", "part_material_id")),
     _KG_DEFECT_OK + " AND {a}.level = 'part' AND {a}.part_material_code IS NOT NULL"),
    # B39: khoa co src_id — cung (ngay, ca, dich) co the tu nhieu nguon (mot nguyen nhan o nhieu may)
    ("may_dung", "fact_loss_time", _KG_LOSS_KEY + (("src_id", "line_id"), ("dst_id", "equipment_id")),
     _KG_LOSS_OK + "'machine' AND " + _KG_LOSS_EQ + " AND " + _KG_LOSS_LINE),
    ("may_dung_vi", "fact_loss_time", _KG_LOSS_KEY + (("src_id", "equipment_id"), ("dst_id", "cause_id")),
     _KG_LOSS_OK + "'machine' AND " + _KG_LOSS_EQ + " AND " + _KG_LOSS_CAUSE),
    ("line_dung", "fact_loss_time", _KG_LOSS_KEY + (("src_id", "po_id"), ("dst_id", "line_id")),
     _KG_LOSS_OK + "'production' AND " + _KG_LOSS_LINE + " AND " + _KG_PO),
    ("line_dung_vi", "fact_loss_time", _KG_LOSS_KEY + (("src_id", "line_id"), ("dst_id", "cause_id")),
     _KG_LOSS_OK + "'production' AND " + _KG_LOSS_LINE + " AND " + _KG_LOSS_CAUSE),
    # B40a: khong co ca -> khoa (ngay, hai dau); shift NULL kiem rieng o _check_kg_daily
    ("po_nhan_vat_tu", MOVE_TABLE, (("first_date", "date"), ("src_id", "po_id"), ("dst_id", "material_id")),
     _KG_MOVE_OK + " AND " + _KG_PO),
    ("line_nhan_vat_tu", MOVE_TABLE, (("first_date", "date"), ("src_id", "line_id"), ("dst_id", "material_id")),
     _KG_MOVE_OK + " AND " + _KG_MOVE_LINE),
    # B40b: khong ca; kiem nhap co level (ma qc_result) trong khoa — hai ket qua cung ngay la hai canh
    ("ncc_giao_vat_tu", MOVE_TABLE, (("first_date", "date"), ("src_id", "partner_id"), ("dst_id", "material_id")),
     _KG_RECEIPT_GR),
    ("ncc_kiem_nhap", INSP_TABLE, (("first_date", "date"), ("level", "qc_result"), ("src_id", "partner_id"),
                                   ("dst_id", "material_id")),
     _KG_RECEIPT_QC),
    # B40c: khong ca; level (source / app_status) trong khoa — hai nguon / hai trang thai cung ngay la hai canh
    ("khieu_nai", CLAIM_TABLE, (("first_date", "date"), ("level", "source"), ("src_id", "partner_id"),
                                ("dst_id", KG_CLAIM_DST)),
     _KG_CLAIM_OK),
    ("may_bao_tri", PM_TABLE, (("first_date", "date"), ("level", "app_status"), ("src_id", "line_id"),
                               ("dst_id", "equipment_id")),
     _KG_MAINT_OK),
)
# B10b-1a (G10b.2, luat chu SP H16): graph THUC THE phan PO/GI (core_98_kg_tt.sql) — bang RIENG, khong chen vao kg_edge:
# hoi_sau.walk / build_sun_core (nut trung tam) / B42 di kg_edge khong loc layer, ~3 trieu nut nhan se lam walk no ra.
# Dat TRUOC KG_TABLES trong ALL_TABLES de kg_node / kg_edge van la hai bang cuoi (test cu kiem vi tri).
KG_TT_NODE_TABLE = "kg_tt_node"
KG_TT_EDGE_TABLE = "kg_tt_edge"
KG_TT_TABLES = (KG_TT_NODE_TABLE, KG_TT_EDGE_TABLE)
KG_TT_LAYER = "thuc_the"
KG_TT_NODE_TYPES = ("nhan_sp", "nhan_vt")
# Moi quan he hop le (loai nguon, rel, loai dich). Dau po / material la nut cua kg_node (danh muc), cung khoa.
KG_TT_RELS = (("nhan_sp", "nhan_sp_thuoc_po", "po"), ("po", "po_xuat_nhan_vt", "nhan_vt"),
              ("nhan_vt", "nhan_vt_la", "material"))
# Loai nut kg_node ma canh thuc the duoc tro sang (dau con lai cua KG_TT_RELS)
KG_TT_DM_TYPES = ("po", "material")
# Moc thoi gian tung rel (nghia nhu KG_REL_TIME). su_kien: first = last = ngay nhan / ngay xuat; hieu_luc: first = ngay
# nhan, last NULL (MES khong ghi ngay het hieu luc cua nhan)
KG_TT_REL_TIME = {"nhan_sp_thuoc_po": "su_kien", "po_xuat_nhan_vt": "su_kien", "nhan_vt_la": "hieu_luc"}
# Do chac tung rel cho tool / LLM doc graph: 'thang' = MES ghi thang cot noi (dot in serial ghi PO; nhan ghi vat tu).
# 'qua_po' = nhan vat tu DA XUAT CHO PO (production GI + GI result, luat H16) -> di nhan_sp -> po -> nhan_vt ra TAP LO
# DA XUAT CHO PO, KHONG phai lo lap vao dung con hang do (chi xac nhan lap rap biet, B10b-1b; khong phai vat tu nao cung
# scan). Cau tra loi phai noi "co the da dung", khong noi "da dung".
KG_TT_REL_DO_CHAC = {"nhan_sp_thuoc_po": "thang", "po_xuat_nhan_vt": "qua_po", "nhan_vt_la": "thang"}
# Ngay cua nhan theo core_80 (i_dte_log_i coi la UTC -> +7 gio). core_98_kg_tt viet GIONG HET (test kiem tung byte);
# {a} = bi danh t_label. Chua thong nhat voi core_98_kg (gio dia phuong) — do cung B10b-0c.
KG_TT_LABEL_DATE = "({a}.i_dte_log_i + interval '7 hours')::date"
# Kieu cot kiem rieng o _check_kg_tt (KHONG o EXPECTED_TYPES: o do chi khai bang FACT_TABLES / KG_TABLES)
KG_TT_EXPECTED_TYPES = {
    KG_TT_NODE_TABLE: {"factory": "text", "layer": "text", "node_type": "text", "node_id": "bigint", "code": "text",
                       "name": "text", "state": "text", "lot_no": "text"},
    KG_TT_EDGE_TABLE: {"factory": "text", "layer": "text", "src_type": "text", "src_id": "bigint", "rel": "text",
                       "dst_type": "text", "dst_id": "bigint", "n_rows": "bigint", "first_date": "date",
                       "last_date": "date", "time_kind": "text", "bom_level": "integer", "shift": "text",
                       "shift_defaulted": "boolean", "level": "text"},
}
# Do phu M1 / M4 duoi nguong nay (%) -> WARNING (khong SAI): DJVN nhan truoc go-live khong co PO / xuat trong kho
KG_TT_COVER_WARN = 50.0
ALL_TABLES = DIM_TABLES + FACT_TABLES + SCAN_ALL_TABLES + KG_TT_TABLES + KG_TABLES
# Luat moc go-live cua TUNG fact, khai bao tuong minh (B03o): moi bang FACT_TABLES nam trong DUNG MOT nhom, bang moi
# chua khai bao thi --check SAI (khong duoc lot khoi phep kiem moc chi vi quen them ten vao mot tuple).
# GO_LIVE_CUT: cat theo ngay cua chinh dong -> core khong duoc con dong `date` truoc moc (_check_go_live).
# B03v: gio lam line thua huong moc cua fact_work_calendar (dung tu no) va co cot `date` -> phep kiem chung ap duoc,
# khong can FACT_SOURCE (phan dem raw bi loai da tinh o fact_work_calendar).
# B08: bang gop theo ngay cua fact da cat (cot `date` = ngay cua dong nguon) -> cung phep kiem chung.
GO_LIVE_CUT = ("fact_production_scan", DEFECT_TABLE, LOSS_TABLE, CAL_TABLE, INSP_TABLE, MOVE_TABLE, UA_TABLE, PM_TABLE,
               WF_TABLE, SV_TABLE, LINE_MIN_TABLE, "facts_daily_output", "facts_daily_defect", "facts_daily_loss",
               "facts_daily_move", FACTS_OEE_TABLE)
# GO_LIVE_OWN: bang co luat rieng (bang -> luat), phep kiem chung "khong con dong truoc moc" KHONG ap
GO_LIVE_OWN = {
    "fact_production_order": "giu PO ke hoach truoc moc neu co luot quet tu moc (_check_po_go_live)",
    "facts_daily_po": "gop fact_production_order theo plan_date — thua huong luat giu PO (plan_date truoc moc duoc)",
    SW_TABLE: "cut by work day like fact_line_workforce (shares WF_FILTER as fact_filter); the date column is named work_date so the shared check on column date does not apply — _check_shift_workforce counts work_date rows before go-live itself",
    LOT_TABLE: "not cut: derived from serial labels + PO (both sources are already cut at go-live in their own core); lot_date is the LOT's day, not the row's event day — cutting by it would drop old lots whose serials are still running",
    SERIAL_DEFECT_TABLE: "not cut: thin key table from t_serial_process_defect; it has no event date, so the shared date-based cut cannot apply — the defect date lives in fact_defect, reached via defect_id",
    STOCK_TABLE: "cat theo thang ton (stock_filter)",
    STOCK_PERIOD_TABLE: "theo ky cua dim_period (period_filter bo ky truoc moc) va ton cua fact_stock_month",
    ONHAND_TABLE: "khong cat, gan co before_go_live (anh chup ton hom nay)",
    CLAIM_TABLE: "khong cat, gan co claim_before_go_live (chu san pham 25/09, phuong an C)",
}
# Khoa ma cau hoi san luong luon can: NULL o day nghia la mot phep noi da gay (raw that = 0)
# qty/date NULL: sum()/loc theo ngay bo qua dong do am tham. plan_date cua PO KHONG o day (PO co the
# chua co ngay ke hoach hop le).
# scan.shift co mac dinh (xem core_20) nen bat buoc khac NULL; defect.date/po/line KHONG o day: raw
# that co dong thieu, do la chuyen cua MES -> chi dem trong --check.
# po_no/model_code KHONG o day nua (B03c): tu khi PO loc DELETED, mot luot quet tro toi PO da xoa se
# mat po_no ma van la dong that -> dem vao *_po_orphan (raw 18/09: 0 dong ca hai nguon) thay vi bao loi.
FACT_NOT_NULL = {
    "fact_production_scan": ("line_code", "workstation_code", "qty", "date", "shift"),
    DEFECT_TABLE: ("level", "register_mode", "qty", "source_table", "src_id"),
    # loss: raw that 20/09 khong co dong nao thieu ngay/ca/moc thoi gian (loss_date, loss_start_time,
    # loss_end_time, loss_type deu NOT NULL trong raw; shift do that 0 NULL ca hai nguon) -> thieu
    # nghia la MES doi cach ghi, phai bao ngay. equipment_code/line_code KHONG o day: dong
    # 'production' von khong co may, dong 'machine' co 1 may mo coi ben TMS.
    # is_valid o day vi moi bao cao sau nay loc `WHERE is_valid`: NULL la dong bien mat khoi bao cao
    # ma khong ai bao gio thay
    LOSS_TABLE: ("src_id", "scope", "date", "shift", "minutes", "start_time", "end_time", "is_valid"),
    # lich: raw 20/09 0 dong thieu ngay/ca/process/so giay ca hai nguon -> thieu la MES doi cach ghi.
    # calendar_type KHONG o day (TMS 33.105 dong lich cu NULL), line_code cung khong (mo coi chi dem).
    # B03v3: excluded / fixed_is_valid NULL = doan bien mat khoi ca `WHERE` lan `WHERE NOT` cua mau so. fixed_* KHONG
    # o day: doan bi loai co y de NULL.
    CAL_TABLE: ("src_id", "date", "shift", "process_id", "minutes", "rest_minutes", "over_minutes", "is_valid",
                "excluded", "fixed_is_valid"),
    # kiem tra: khoa + vat tu (B03f2b-2: raw 20/09 moi lan kiem ra vat tu qua ke hoach hoac nhan -> thieu la phep noi
    # gay / MES doi cach ghi). date/qty KHONG o day: raw TMS that co 1 dong khong moc kiem, khong so luong
    INSP_TABLE: ("src_id", "material_code"),
    # ton: thang/vat tu/so ton la cai moi cau hoi loc va cong. month_start NULL = thang NULL trong raw;
    # is_latest NULL = dong bien mat khoi `WHERE is_latest`. unit rong la '' (khong NULL) -> NULL nghia la
    # SQL gom don vi da hong.
    STOCK_TABLE: ("scope", "month_start", "material_code", "unit", "unit_filled", "closing_qty", "src_rows",
                  "is_latest"),
    # ton theo ky: moi o la so cong duoc (coalesce 0) — NULL nghia la core_75 mat coalesce, sum() bo dong am tham.
    # start_known NULL = dong bien mat khoi ca `WHERE start_known` lan `WHERE NOT start_known`
    STOCK_PERIOD_TABLE: STOCK_PERIOD_KEYS + STOCK_PERIOD_QTY + ("src_rows", "start_known"),
    # nhap/xuat: raw 20/09 moi dong noi duoc ke hoach -> vat tu va bang con -> thieu la phep noi da gay.
    # date/qty KHONG o day: dong nhap thieu ngay + so luong la that (TMS 10.122 / DJVN 73.577, cho B03e2b).
    MOVE_TABLE: ("src_id", "kind", "move_type", "material_code"),
    # ton theo nhan: khoa, nhan, so ton, ngay anh chup. material_code KHONG o day: vat tu theo nhan (t_label ->
    # t_label_detail, B03e3c) raw 20/09 ra du moi dong, nhung nhan mo coi / chi tiet tro nha may khac ma khong co
    # ke hoach nhap van la ton that -> --check dem theo ly do thay vi lam hong ca lan kiem.
    # blocked/before_go_live: cau hoi "ton dung duoc" loc theo hai co nay, NULL la dong bien mat khoi bao cao.
    # label_id KHONG o day: core_90 co y giu dong khong nhan (khong co gi de khu) — ton van la ton; --check dem so
    # dong va tong ton cua chung (raw 20/09: 0 dong).
    ONHAND_TABLE: ("src_id", "stock_qty", "as_of", "blocked", "before_go_live"),
    # nhat ky thao tac: raw 20/09 0 dong thieu ngay / moc / nguoi ca hai nguon. page_id KHONG o day: TMS NULL 76%
    # (8.805.118 / 11.594.324), DJVN 270.014 — request khong gan trang.
    UA_TABLE: ("src_id", "date", "user_id", "start_time"),
    # bao tri: chi khoa. date KHONG (phieu chua lam: TMS 73 / DJVN 204 dong rong), equipment KHONG (DJVN 1 phieu
    # mo coi bang noi), plan_date KHONG (2 dong 'Invalid Date' TMS) -> --check chi dem
    PM_TABLE: ("src_id",),
    # nguoi truc: khoa noi voi san luong (line x ngay) va hai so dem. line_id NULL = dong raw khong gan line (raw 20/09:
    # 0 dong ca hai nguon) -> khong noi duoc vao dau, phai bao. line_code KHONG o day (line mo coi chi mat ma).
    WF_TABLE: ("line_id", "date", "headcount", "src_rows"),
    # nguoi theo ca (KHOAN-412): khoa cua bang va hai cot nguoi. shift_code KHONG o day: dong phan cong
    # thieu ma ca la that cua MES (fact_line_workforce cung giu), chi khong khop duoc ca nao khi truy vet.
    SW_TABLE: ("factory", "work_date", "worker_code", "worker_name"),
    # serial -> lot (KHOAN-76 V2): key only (factory, label_id = node_id of the nhan_sp node).
    # lot_source is NOT here: a label without a lot is real MES data -> only counted in a later --check.
    LOT_TABLE: ("factory", "label_id"),
    # serial -> defect (KHOAN-76 V3): key only (factory, defect_id, label_id); a label can
    # carry several defect events, so (factory, label_id) alone is NOT the key.
    SERIAL_DEFECT_TABLE: ("factory", "defect_id", "label_id"),
    # B10b-0c: khoa, trang thai, loai xac nhan (DDL raw NOT NULL ca ba) va ngay (tu i_dte_log_i NOT NULL). state NULL
    # = dong SV_FILTER giu vi khong biet da xoa — phai hien ra. Cot noi (nhan, cha, vat tu, tram) va scan KHONG o day:
    # khong phai lan xac nhan nao cung co (luat H16: khong phai vat tu nao cung scan).
    SV_TABLE: ("src_id", "state", "verification_type", "date"),
    # khieu nai: khoa va co. date KHONG o day: ngay sai dang ra NULL co chu y (--check dem), vat tu/doi tac cung khong
    # (raw 20/09 TMS pqc/iqc cu khong co NCC). Co NULL = dong bien mat khoi ca `WHERE co` lan `WHERE NOT co`.
    CLAIM_TABLE: ("source", "src_id", "claim_before_go_live"),
    # gio lam line: khoa + so phut + co. line_code KHONG o day (line co trong danh muc thi luon co ma, nhung khong phai
    # khoa); co NULL = dong bien mat khoi ca `WHERE overlap` lan `WHERE NOT overlap`
    # raw_minutes KHONG o day (B03v3): ca khong co doan tho hop le ma sau sua co thi tong tho la NULL co chu y
    LINE_MIN_TABLE: ("line_id", "date", "shift", "final_process_id", "minutes", "rest_minutes", "segments",
                     "invalid_segments", "overlap", "over_24h", "fixed_segments", "night_scan_no_calendar"),
    # B08: so dem cua bang gop va cot tach loai (NULL = nhom bien mat khoi `WHERE scope = ...`). Khoa nhu date / line
    # KHONG o day: nhom NULL la co y (fact goc co dong ngay/line NULL). OEE: tu so luon co (0 khi khong co dong);
    # work_minutes / co cua lich KHONG o day — NULL = line x ngay khong co lich.
    "facts_daily_output": ("rows",),
    "facts_daily_po": ("po_count", "tact_sum", "tact_po_count"),
    "facts_daily_defect": ("rows", "level"),
    "facts_daily_loss": ("rows", "scope", "is_valid", "minutes"),
    "facts_daily_move": ("rows", "kind", "qty_null_rows"),
    FACTS_OEE_TABLE: ("line_loss_minutes", "out_qty", "defect_qty_manual", "ideal_minutes", "no_tact_qty"),
}
# Ty le dong tro toi PO ma khong noi duoc, tu day tro len thi ghi ro la bat thuong trong log
PO_ORPHAN_WARN_PCT = 1.0
# Lenh "hoan thanh" dung de so sum(qty) scan voi actual_qty cua PO (chi ghi log)
PO_DONE_STATUS = "D019003"

# Kieu cot ma cau hoi tinh toan dua vao: kieu lech (vd qty thanh text vi raw doi kieu) thi sum/so
# sanh ngay se sai am tham -> --check bat. Gia tri = cac data_type chap nhan (information_schema).
_TS = frozenset({"timestamp without time zone", "timestamp with time zone"})
_NUM = frozenset({"double precision", "numeric"})
EXPECTED_TYPES = {
    # 4.4 round 2 (G4): lean all-process scan table; serial_qty mirrors fact_production_scan.qty.
    "fact_scan_all_process.scan_id": frozenset({"bigint"}),
    "fact_scan_all_process.serial_label_id": frozenset({"bigint"}),
    "fact_scan_all_process.lot_no": frozenset({"character varying", "text"}),
    "fact_scan_all_process.serial_qty": frozenset({"numeric"}),
    # KHOAN-76 V2: thin serial -> product lot table (core_98_lot); label_id = node_id of kg_tt_node
    # (bigint like kg_tt_node.node_id); lot_seq is the ::int of the digits after YYMMDD.
    "fact_serial_lot.factory": frozenset({"character varying", "text"}),
    "fact_serial_lot.label_id": frozenset({"bigint"}),
    "fact_serial_lot.lot_source": frozenset({"character varying", "text"}),
    "fact_serial_lot.lot_date": frozenset({"date"}),
    "fact_serial_lot.lot_seq": frozenset({"integer", "bigint"}),
    "fact_serial_lot.well_formed": frozenset({"boolean"}),
    # KHOAN-76 V3: thin serial -> defect table (core_98_serial_defect); defect_id =
    # process_defect_id (bigint like t_serial_process_defect), label_id = node_id.
    "fact_serial_defect.factory": frozenset({"character varying", "text"}),
    "fact_serial_defect.defect_id": frozenset({"bigint"}),
    "fact_serial_defect.label_id": frozenset({"bigint"}),
    "fact_shift_workforce.factory": frozenset({"character varying", "text"}),
    "fact_shift_workforce.line_id": frozenset({"bigint"}),
    "fact_shift_workforce.line_code": frozenset({"character varying", "text"}),
    "fact_shift_workforce.process_id": frozenset({"bigint"}),
    "fact_shift_workforce.process_code": frozenset({"character varying", "text"}),
    "fact_shift_workforce.work_date": frozenset({"date"}),
    "fact_shift_workforce.shift_code": frozenset({"character varying", "text"}),
    "fact_shift_workforce.worker_code": frozenset({"character varying", "text"}),
    "fact_shift_workforce.worker_name": frozenset({"character varying", "text"}),
    "fact_scan_all_process.scan_time_vn": _TS,
    "fact_scan_all_process.serial_no": frozenset({"character varying", "text"}),
    "fact_scan_all_process.workstation_code": frozenset({"character varying", "text"}),
    "fact_scan_all_process.process_code": frozenset({"character varying", "text"}),
    "fact_scan_all_process.line_code": frozenset({"character varying", "text"}),
    "fact_production_scan.qty": frozenset({"numeric"}),
    "fact_production_scan.date": frozenset({"date"}),
    "fact_production_scan.scan_time": _TS,
    # B39 vong 2: so bang chuoi voi cot factory (text) o dieu kien canh po_quet_tram / line_dung
    "fact_production_scan.po_factory_code": frozenset({"character varying", "text"}),
    "fact_loss_time.po_factory_code": frozenset({"character varying", "text"}),
    "fact_production_order.plan_qty": _NUM,
    "fact_production_order.actual_qty": _NUM,
    # B31b: defect_qty la so kho cong tu fact_defect.qty (numeric) — thanh double la dang doc cot MES cu
    "fact_production_order.defect_qty": frozenset({"numeric"}),
    "fact_production_order.mes_defect_qty": _NUM,
    # B08b: tact (giay / sp) nhan voi qty ra tu so OP — thanh text thi `tact_sec > 0` so sanh chuoi, OP sai am tham
    "fact_production_order.tact_sec": _NUM,
    "fact_production_order.plan_date": frozenset({"date"}),
    # qty cua loi la phan so that (vat tu tinh theo met/kg) -> numeric, khong duoc thanh text/int
    "fact_defect.qty": frozenset({"numeric"}),
    "fact_defect.scrap_qty": frozenset({"numeric"}),
    "fact_defect.date": frozenset({"date"}),
    "fact_defect.defect_time": _TS,
    # B04: cau hoi so loi loc input_type = 'MANUAL' de khop API MES -> kieu phai la chuoi so sanh duoc
    "fact_defect.input_type": frozenset({"text"}),
    # B38c: line/process ghi tren dong loi (truoc khi doi theo tram). Thieu cot = kho dung bang core_30 cu (chua theo
    # tram) -> _check_defect_line khong so duoc; id phai bigint moi so dung duoc voi t_part_defect
    "fact_defect.line_id_goc": frozenset({"bigint"}),
    "fact_defect.process_id_goc": frozenset({"bigint"}),
    "fact_defect.line_code_goc": frozenset({"character varying", "text"}),
    "fact_defect.process_code_goc": frozenset({"character varying", "text"}),
    # minutes phai la numeric: neu thanh text (raw doi kieu loss_time) thi sum() tong thoi gian dung
    # se loi hoac cong theo chuoi ma khong ai thay
    "fact_loss_time.minutes": frozenset({"numeric"}),
    "fact_loss_time.date": frozenset({"date"}),
    "fact_loss_time.start_time": _TS,
    "fact_loss_time.end_time": _TS,
    # is_valid la cai moi bao cao loc theo: thanh text thi `WHERE is_valid` se loi hoac loc nham
    "fact_loss_time.is_valid": frozenset({"boolean"}),
    # mau so OEE: minutes thanh text thi sum() gio lam loi hoac cong theo chuoi
    "fact_work_calendar.minutes": frozenset({"numeric"}),
    "fact_work_calendar.rest_minutes": frozenset({"numeric"}),
    "fact_work_calendar.over_minutes": frozenset({"numeric"}),
    "fact_work_calendar.date": frozenset({"date"}),
    "fact_work_calendar.is_valid": frozenset({"boolean"}),
    # B03v3: so da sua (gio VN tren truc ngay san xuat)
    "fact_work_calendar.fixed_start_at": frozenset({"timestamp without time zone"}),
    "fact_work_calendar.fixed_end_at": frozenset({"timestamp without time zone"}),
    "fact_work_calendar.fixed_minutes": frozenset({"numeric"}),
    "fact_work_calendar.fixed_rest_minutes": frozenset({"numeric"}),
    "fact_work_calendar.excluded": frozenset({"boolean"}),
    "fact_work_calendar.fixed_is_valid": frozenset({"boolean"}),
    "fact_inspection.qty": frozenset({"numeric"}),
    "fact_inspection.sample_qty": frozenset({"numeric"}),
    "fact_inspection.ng_qty": frozenset({"numeric"}),
    "fact_inspection.date": frozenset({"date"}),
    "fact_inspection.inspection_time": _TS,
    # B03f2b-2/B03f2c: khoa noi vat tu / ke hoach / lan kiem cha — thanh text thi phep so doc lap loi kieu
    "fact_inspection.material_id": frozenset({"bigint"}),
    "fact_inspection.plan_id": frozenset({"bigint"}),
    "fact_inspection.parent_src_id": frozenset({"bigint"}),
    # ton: closing_qty thanh text thi sum() ton kho loi hoac cong theo chuoi; is_latest la cai cau hoi
    # "ton hien tai" loc theo; src_rows la moc doi chieu voi raw
    "fact_stock_month.closing_qty": frozenset({"numeric"}),
    "fact_stock_month.month_start": frozenset({"date"}),
    "fact_stock_month.is_latest": frozenset({"boolean"}),
    "fact_stock_month.src_rows": frozenset({"bigint"}),
    "fact_stock_month.unit_filled": frozenset({"boolean"}),
    # B09c2a: 10 cot ton theo ky numeric (raw double -> numeric: cong ton khong sai so float, giong fact_stock_month);
    # ranh gioi ky cung kieu dim_period de noi / so sanh khong ep kieu
    **{"fact_stock_period.%s" % c: frozenset({"numeric"}) for c in STOCK_PERIOD_QTY},
    "fact_stock_period.start_utc": frozenset({"timestamp without time zone"}),
    "fact_stock_period.end_utc": frozenset({"timestamp without time zone"}),
    "fact_stock_period.src_rows": frozenset({"bigint"}),
    "fact_stock_period.start_known": frozenset({"boolean"}),
    # nhap/xuat: GI raw la double -> qty phai ra numeric o ca hai nhanh, khong thi cong nhap - xuat lech float
    "fact_stock_move.qty": frozenset({"numeric"}),
    "fact_stock_move.date": frozenset({"date"}),
    "fact_stock_move.log_time": _TS,
    # B03e2b: cau hoi "nhap bao nhieu" can biet so nao lay tu ban ghi ton; mat kieu thi --check doc lap so text
    "fact_stock_move.qty_source": frozenset({"text"}),
    # B40a: hai dau canh xuat kho cua kg_edge (bigint nhu kg_edge.src_id) va nha may PO so voi cot factory (text) o _KG_PO
    "fact_stock_move.line_id": frozenset({"bigint"}),
    "fact_stock_move.po_id": frozenset({"bigint"}),
    "fact_stock_move.material_id": frozenset({"bigint"}),
    "fact_stock_move.po_factory_code": frozenset({"character varying", "text"}),
    # B40b: nguon cua canh ncc_giao_vat_tu / ncc_kiem_nhap (bigint nhu kg_edge.src_id; thanh text thi cong nguoc loi kieu)
    "fact_stock_move.partner_id": frozenset({"bigint"}),
    "fact_inspection.partner_id": frozenset({"bigint"}),
    # B40g: lan kiem dau — ty le lo NG lan dau dem theo first_date / first_ng; hao hut = qty - sorted_qty (numeric,
    # khong float); action / app_status giu ma MES dang chuoi nhu qc_result
    "fact_inspection.first_time": _TS,
    "fact_inspection.first_date": frozenset({"date"}),
    "fact_inspection.first_ng": frozenset({"boolean"}),
    "fact_inspection.sorted_qty": frozenset({"numeric"}),
    "fact_inspection.action": frozenset({"character varying", "text"}),
    "fact_inspection.app_status": frozenset({"character varying", "text"}),
    # ton theo nhan: raw la double -> numeric (cong ton khong sai so float); as_of la ngay anh chup
    "fact_stock_onhand.stock_qty": frozenset({"numeric"}),
    "fact_stock_onhand.gr_qty": frozenset({"numeric"}),
    "fact_stock_onhand.total_gi_qty": frozenset({"numeric"}),
    "fact_stock_onhand.as_of": frozenset({"date"}),
    "fact_stock_onhand.gr_date": _TS,
    "fact_stock_onhand.last_gi_date": _TS,
    "fact_stock_onhand.blocked": frozenset({"boolean"}),
    "fact_stock_onhand.before_go_live": frozenset({"boolean"}),
    # nhat ky thao tac: date la ngay VN (dem theo ngay), ms la so nguyen mili giay (cong/trung binh thoi gian cho)
    "fact_user_action.date": frozenset({"date"}),
    "fact_user_action.start_time": _TS,
    "fact_user_action.ms": frozenset({"bigint"}),
    # bao tri: loc/so sanh theo ngay lam va ngay ke hoach
    "fact_maintenance.date": frozenset({"date"}),
    "fact_maintenance.plan_date": frozenset({"date"}),
    # B40c: dau canh may_bao_tri (bigint nhu kg_edge.src_id; thanh text thi cong nguoc loi kieu)
    "fact_maintenance.line_id": frozenset({"bigint"}),
    "fact_maintenance.equipment_id": frozenset({"bigint"}),
    # nguoi truc: khoa noi (line_id, date) phai cung kieu voi fact_production_scan; hai so dem la bigint (count)
    "fact_line_workforce.line_id": frozenset({"bigint"}),
    "fact_line_workforce.date": frozenset({"date"}),
    "fact_line_workforce.headcount": frozenset({"bigint"}),
    "fact_line_workforce.src_rows": frozenset({"bigint"}),
    # B10b-0c: khoa / cot noi bigint (noi nhan serial, lan xac nhan cha, vat tu); so luong raw double -> numeric; hai moc
    # gio giu kieu timestamp (scan_time nguyen nhu MES, chua ro mui gio)
    "fact_serial_verification.src_id": frozenset({"bigint"}),
    "fact_serial_verification.parent_id": frozenset({"bigint"}),
    "fact_serial_verification.serial_label_id": frozenset({"bigint"}),
    "fact_serial_verification.material_id": frozenset({"bigint"}),
    "fact_serial_verification.plan_qty": frozenset({"numeric"}),
    "fact_serial_verification.actual_qty": frozenset({"numeric"}),
    "fact_serial_verification.date": frozenset({"date"}),
    "fact_serial_verification.logged_at": _TS,
    "fact_serial_verification.scan_time": _TS,
    # khieu nai: ngay de loc/so moc, so luong raw double -> numeric, co la boolean (cau hoi loc theo co)
    "fact_quality_claim.src_id": frozenset({"bigint"}),
    "fact_quality_claim.date": frozenset({"date"}),
    "fact_quality_claim.claim_date": frozenset({"date"}),
    "fact_quality_claim.due_date": frozenset({"date"}),
    "fact_quality_claim.close_date": frozenset({"date"}),
    "fact_quality_claim.log_time": _TS,
    "fact_quality_claim.claim_before_go_live": frozenset({"boolean"}),
    "fact_quality_claim.ng_qty": frozenset({"numeric"}),
    "fact_quality_claim.inspection_qty": frozenset({"numeric"}),
    "fact_quality_claim.lot_qty": frozenset({"numeric"}),
    "fact_quality_claim.production_qty": frozenset({"numeric"}),
    "fact_quality_claim.material_id": frozenset({"bigint"}),
    # B40c: dau nguon canh khieu_nai
    "fact_quality_claim.partner_id": frozenset({"bigint"}),
    # B40c2: dich canh khieu_nai iqc (linh kien)
    "fact_quality_claim.part_id": frozenset({"bigint"}),
    # gio lam line (mau so OEE line): khoa noi (line_id, date) cung kieu voi fact_production_scan, phut numeric (cong
    # khong sai so float), hai co boolean
    "fact_line_work_minutes.line_id": frozenset({"bigint"}),
    "fact_line_work_minutes.date": frozenset({"date"}),
    "fact_line_work_minutes.final_process_id": frozenset({"bigint"}),
    "fact_line_work_minutes.minutes": frozenset({"numeric"}),
    "fact_line_work_minutes.rest_minutes": frozenset({"numeric"}),
    "fact_line_work_minutes.segments": frozenset({"bigint"}),
    "fact_line_work_minutes.invalid_segments": frozenset({"bigint"}),
    "fact_line_work_minutes.overlap": frozenset({"boolean"}),
    "fact_line_work_minutes.over_24h": frozenset({"boolean"}),
    "fact_line_work_minutes.raw_minutes": frozenset({"numeric"}),
    "fact_line_work_minutes.fixed_segments": frozenset({"bigint"}),
    "fact_line_work_minutes.night_scan_no_calendar": frozenset({"boolean"}),
    # B08: bang gop — so dem bigint, tong numeric (cong tiep khong sai so float), ngay date, co boolean
    "facts_daily_output.date": frozenset({"date"}),
    "facts_daily_output.rows": frozenset({"bigint"}),
    "facts_daily_output.qty": frozenset({"numeric"}),
    "facts_daily_po.plan_date": frozenset({"date"}),
    "facts_daily_po.po_count": frozenset({"bigint"}),
    "facts_daily_po.plan_qty": _NUM,
    "facts_daily_po.actual_qty": _NUM,
    "facts_daily_po.defect_qty": frozenset({"numeric"}),
    # B09d4b: tu / mau avgTactTime — sai kieu (vd text) thi sum o duong doc loi / sai am tham
    "facts_daily_po.tact_sum": frozenset({"numeric"}),
    "facts_daily_po.tact_po_count": frozenset({"bigint"}),
    "facts_daily_defect.date": frozenset({"date"}),
    "facts_daily_defect.input_type": frozenset({"text"}),
    "facts_daily_defect.rows": frozenset({"bigint"}),
    "facts_daily_defect.qty": frozenset({"numeric"}),
    "facts_daily_defect.scrap_qty": frozenset({"numeric"}),
    "facts_daily_loss.date": frozenset({"date"}),
    "facts_daily_loss.is_valid": frozenset({"boolean"}),
    "facts_daily_loss.rows": frozenset({"bigint"}),
    "facts_daily_loss.minutes": frozenset({"numeric"}),
    "facts_daily_move.date": frozenset({"date"}),
    "facts_daily_move.rows": frozenset({"bigint"}),
    "facts_daily_move.qty": frozenset({"numeric"}),
    "facts_daily_move.qty_null_rows": frozenset({"bigint"}),
    "facts_daily_line_oee.line_id": frozenset({"bigint"}),
    "facts_daily_line_oee.date": frozenset({"date"}),
    "facts_daily_line_oee.work_minutes": frozenset({"numeric"}),
    "facts_daily_line_oee.line_loss_minutes": frozenset({"numeric"}),
    "facts_daily_line_oee.out_qty": frozenset({"numeric"}),
    "facts_daily_line_oee.defect_qty_manual": frozenset({"numeric"}),
    "facts_daily_line_oee.fixed_shifts": frozenset({"bigint"}),
    "facts_daily_line_oee.overlap": frozenset({"boolean"}),
    "facts_daily_line_oee.night_scan_no_calendar": frozenset({"boolean"}),
    # B06 graph: khoa nut / hai dau canh cung kieu bigint (noi va di WITH RECURSIVE khong ep kieu), so dem bigint, moc
    # ngay la date, cap BOM so nguyen
    "kg_node.node_id": frozenset({"bigint"}),
    "kg_node.node_type": frozenset({"text"}),
    "kg_edge.src_id": frozenset({"bigint"}),
    "kg_edge.dst_id": frozenset({"bigint"}),
    "kg_edge.src_type": frozenset({"text"}),
    "kg_edge.dst_type": frozenset({"text"}),
    "kg_edge.rel": frozenset({"text"}),
    "kg_edge.n_rows": frozenset({"bigint"}),
    "kg_edge.first_date": frozenset({"date"}),
    "kg_edge.last_date": frozenset({"date"}),
    # B36: so voi KG_REL_TIME bang chuoi -> phai la text (varchar/char so sanh van dung nhung la dau hieu SQL doi)
    "kg_edge.time_kind": frozenset({"text"}),
    "kg_edge.bom_level": frozenset({"integer"}),
    # B37: ca so voi fact_production_scan.shift bang chuoi, co mac dinh la boolean (NULL cho rel khong theo ngay)
    "kg_edge.shift": frozenset({"text"}),
    "kg_edge.shift_defaulted": frozenset({"boolean"}),
    # B38: so voi KG_REL_LEVEL bang chuoi, nhu time_kind
    "kg_edge.level": frozenset({"text"}),
}

# B27b: role chi doc cho chatbot (B10). Raw (public) co bang nhan su tu B27a -> nguoi doc chi thay mes_core.
# Ten hang, ghep thang vao SQL: khong bao gio lay tu dau vao.
READER_ROLE = "sun_reader"
READER_PW_ENV = "DW_READER_PASSWORD"
READER_TIMEOUT = 120
# Khoa tu van cua ensure_reader (so bat ky, co dinh; chi can khong trung khoa tu van khac trong DB postgres)
READER_LOCK_KEY = 2027020501
_READER_WARNED = []  # canh bao thieu mat khau mot lan moi tien trinh (test goi build_db hang chuc lan)
# Noi vao cuoi kich ban dung, SAU RENAME va TRUOC COMMIT: cung transaction nen khong co khoang mes_core moi da
# hien ma chua cap quyen. mes_core bi DROP/tao lai moi lan dung -> GRANT lai tuong minh moi lan (khong dung
# ALTER DEFAULT PRIVILEGES toan cuc: se cap quyen ca cho bang tao sau nay o schema khac). REVOKE tu PUBLIC:
# mac dinh moi role deu co USAGE tren public, ma public la raw.
# REASSIGN truoc het: chu mot doi tuong co moi quyen tren no bat ke GRANT (chu schema public xoa duoc bang raw);
# REASSIGN tinh ca doi tuong dung chung cum (DB). REVOKE ALL tren bang go luon quyen theo COT cung loai.
GRANT_TAIL = ("\n-- >>> B27b quyen {r}\n"
              "REASSIGN OWNED BY {r} TO CURRENT_USER;\n"
              "REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;\n"
              "REVOKE USAGE ON SCHEMA public FROM PUBLIC;\n"
              "REVOKE ALL ON SCHEMA public FROM {r};\n"
              "REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {r};\n"
              # B27d: large object khong thuoc schema nao -> REVOKE bang/schema o tren khong cham toi
              "DO $$ DECLARE r record; BEGIN\n"
              "  FOR r IN SELECT oid FROM pg_largeobject_metadata WHERE lomacl IS NOT NULL LOOP\n"
              "    EXECUTE format('REVOKE SELECT, UPDATE ON LARGE OBJECT %s FROM PUBLIC, {r}', r.oid);\n"
              "  END LOOP;\n"
              "END $$;\n"
              "GRANT USAGE ON SCHEMA {s} TO {r};\n"
              "GRANT SELECT ON ALL TABLES IN SCHEMA {s} TO {r};\n"
              .format(r=READER_ROLE, s=SCHEMA))
# B27d: ham duoc phep trong mes_core (ten(kieu tham so) -> ly do). Ham khac, view, matview, policy deu la cua la:
# view/matview/ham SECURITY DEFINER do superuser tao chay bang quyen CHU -> sun_reader doc duoc HR qua chung.
CORE_FUNCTIONS_OK = {
    # core_05_util.sql (B03d): che email/so may trong chu tu go; SECURITY INVOKER, chi xu ly chuoi dau vao
    "clean_text(text)": "B03d masks contact info",
}
# B03g: DB gop hai nha may (build_sun_core). Khai bao o day chu khong o build_sun_core vi _check_reader_acl cua
# chinh file nay phai biet sun_reader duoc cap quyen hop le o dau: thieu thi build_core --check SAI ngay khi
# sun_core co. Ten hang, khong bao gio lay tu dau vao; bang nguon (core_tms/core_djvn) = ban sao mes_core.
SUN_CORE_DB = "sun_core"
SUN_CORE_VIEW = "core"
# Anh xa theo nguon (schema rieng tung nguon): khoa phai == khoa LIVE_MAP, kiem luc nap.
SUN_CORE_SRC = {"TMS": "core_tms", "DJVN": "core_djvn"}
validate_source_mapping(SUN_CORE_SRC, "build_core.SUN_CORE_SRC")
SUN_CORE_SCHEMAS = (SUN_CORE_VIEW,) + tuple(SUN_CORE_SRC.values())
# B30c: du lieu may t_equipment_raw_data (load_eq) nam CUNG DB sun_core nhung schema rieng — build_sun_core DROP CASCADE
# core/core_tms/core_djvn moi lan dung, view eq.* khong tham chieu core_* nen khong bi keo theo. Bang nguon la bang
# cha phan vung (relkind p) + phan vung thang p_YYYY_MM (relkind r). Khai bao o day vi _check_reader/_check_reader_acl
# cua file nay phai biet quyen sun_reader tren eq_* la hop le.
EQ_VIEW = "eq"
EQ_SRC = {"TMS": "eq_tms", "DJVN": "eq_djvn"}
validate_source_mapping(EQ_SRC, "build_core.EQ_SRC")
EQ_SCHEMAS = (EQ_VIEW,) + tuple(EQ_SRC.values())
# Round 7 (group 3, direction (a)): load_eq also exposes the eq union as a view named
# EQ_CORE_VIEW inside the SUN_CORE_VIEW schema (core.thong_so), because Backend readers
# may only touch core.* relations. It is NOT part of ALL_TABLES: it is not built from
# mes_core, it is (re)created by load_eq.base_sql on the nightly load path, after
# build_sun_core has rebuilt the core schemas.
EQ_CORE_VIEW = "thong_so"
# Bang dung do cua load_eq (bang tam COPY, phan vung thang chua gan). Nap bi giet giua chung de lai chung toi lan nap
# sau; sun_reader khong duoc cap quyen tren chung nen --check bo qua "khong SELECT duoc" rieng cac ten nay (khong thi
# build_sun_core --check cua dem sau hong truoc khi load_eq kip don).
EQ_NAP_RX = re.compile(r"_nap_raw|p_[0-9]{4}_[0-9]{2}_nap", re.ASCII)

# --check chi doc: bang mes_core dang bi dung/khoa thi bao SAI nhanh thay vi xep hang vo han
CHECK_LOCK_TIMEOUT = "10s"
CHECK_STATEMENT_TIMEOUT = "120s"
# B05r: mot lan check_db goi ~220-235 cau SQL; moi cau mot `docker exec psql` rieng ton ~0,1 s luc may ranh va
# hon nhieu luc cac bo test chay song song (TMS 219 tien trinh / 155,8 s). True = moi check_db giu MOT psql mo
# cho DB cua no. False = hanh vi cu (moi cau mot tien trinh) — de so ket qua hai cach.
CHECK_ONE_SESSION = True
# Han phia client khi cho mot cau tra ve trong phien: statement_timeout chi chan cau chay lau tren may chu, khong
# chan psql/docker exec treo (ong dut, container dung) -> job dem treo vo han. 300 s > 2 x statement_timeout.
CHECK_CLIENT_TIMEOUT = 300
# Bien psql trong SQL (B05s). (?<!:) bo `::text` (ep kieu: dau : thu hai dung sau dau : thu nhat); ':=' cua DO
# block va '12:30' khong khop vi sau dau : khong phai chu/_.
# Gioi han da biet (B05t, reviewer B05s): `:::ten` lot (dau : thu ba dung sau dau :) — khong co SQL hop le nao
# viet vay nen chap nhan. Chi bat ten ASCII [A-Za-z_]: ten bien \gset/\set trong SQL cua kho phai la ASCII. psql
# nhan ca ten co dau (vd :ngay viet co dau) nhung regex nay thi khong -> cau di nham vao phien giu mo thay vi -c.
PSQL_VAR_RX = re.compile(r"(?<!:):(?:['\"]?[A-Za-z_]|\{\?)")

# Cot khong bao gio duoc vao mes_core (thong tin lien lac, ngan hang, thue, bi mat dang nhap)
FORBIDDEN_COLUMNS = frozenset({
    "i_account_number", "i_account_name", "i_param", "additional_info", "i_remote_address",
    "i_tax_code", "i_phone", "i_address", "i_email", "i_representative",
    "i_business_registration_no", "i_pic", "i_fax", "password", "access_token",
    "mobile_number", "phone_number", "birthday", "i_tax_address", "i_full_name",
    # B03e2a: gia ban cua ke hoach xuat (chu san pham 21/09: khong vao mes_core), ten nguoi phu trach vi tri
    # kho, luong duyet noi bo cua ke hoach nhap/xuat
    "i_unit_price", "i_person_in_charge", "approval_id",
    # B27b: cot rieng tu cua bang nhan su / sua chua B27a da nap vao raw (ho ten, gioi tinh, ngay vao lam, ten va
    # ma cham cong, ten nhan vien, tep dinh kem phieu sua chua). Ten chung cua cac bang do (i_name, i_code,
    # remark...) CO CHU Y khong cam o day: dang hop le o bang khac; de danh cho FORBIDDEN_BY_TABLE khi co core
    # doc bang HR.
    "i_user_last_name", "i_user_sex", "i_user_hire_day", "i_user_enroll_name", "i_user_enroll_no",
    "employee_name", "repair_attached_file_pks",
})

# E168 (owner 12/11): the only HR person columns allowed in mes_core are the worker's name and employee code
# (t_hr_employee.i_name / i_code), and only in tables listed in HR_PERSON_TABLES. Empty until the serial-trace
# package (4.12) adds its workforce-by-shift table; that package adds the table here and nowhere else.
HR_PERSON_COLUMNS = frozenset({"worker_name", "worker_code"})
# KHOAN-412 (GS E169): the serial-trace package adds its workforce-by-shift table here — the ONLY
# table this list may gain in this package.
HR_PERSON_TABLES = frozenset({SW_TABLE})
# Raw HR / person tables: only the SQL of an HR_PERSON_TABLES table may read them.
HR_SOURCE_TABLES = ("t_hr_employee", "t_md_employee_info")
# Every other person / HR column stays out of an HR person table, including renamed forms; the name and code must
# use the two canonical names above (raw i_name / i_code are rejected there so a rename cannot hide them).
HR_PERSON_TABLE_FORBIDDEN = frozenset({
    "i_hr_employee_id", "hr_employee_id", "employee_id", "i_employee_info_code", "i_employee_info_id",
    "i_hr_department_id", "department_id", "i_job", "user_id", "i_usr_log_i", "i_usr_log_u", "i_description",
    "description", "i_name", "i_code", "sex", "gender", "hire_day", "hire_date", "enroll_no", "enroll_name",
    "last_name",
})


def forbidden_column(tbl: str, name: str) -> bool:
    """True when core column tbl.name must not exist (name already strip().lower())."""
    if name in FORBIDDEN_COLUMNS or name in FORBIDDEN_BY_TABLE.get(tbl, ()):
        return True
    if name in HR_PERSON_COLUMNS:
        return tbl not in HR_PERSON_TABLES
    return tbl in HR_PERSON_TABLES and name in HR_PERSON_TABLE_FORBIDDEN

# B03e2c: cot cam RIENG tung bang. Khong gop vao FORBIDDEN_COLUMNS vi hai ly do:
# - test tinh (test_build_core) quet ca SQL KE CA chu thich tim ten cot cam chung, ma core_40/core_80 phai
#   ghi ro trong chu thich cot nao KHONG lay (html_content, remark/teco_remark) -> danh sach chung se do sai;
# - `remark` hop le o fact_inspection (ghi chu nguoi kiem, da qua clean_text) -> cam chung se bao sai bang do.
FORBIDDEN_BY_TABLE = {
    # ty gia/tien te cua ke hoach xuat (gia khong vao mes_core, chu san pham 21/09), HTML + ghi chu tu do
    # (i_remark cua t_md_bin la van ban tu do), i_usr_log_* = danh tinh nguoi ghi
    "fact_stock_move": frozenset({"exchangerate", "currency", "i_exchange_rate", "i_nat_currency",
                                  "html_content", "remark", "teco_remark", "i_usr_log_i", "i_usr_log_u",
                                  "i_remark"}),
    # html_content la oid con tro large object; cac cot con lai la danh tinh nguoi khai bao/xu ly/ghi
    # (i_usr_log_*: core_40 chua tung lay, chan phong xa)
    "fact_loss_time": frozenset({"html_content", "attached_file_pks", "loss_pic_id", "cm_pic_id",
                                 "i_usr_log_i", "i_usr_log_u"}),
    # B03e3: ten nguoi nhap / xuat lan cuoi cua nhan va danh tinh nguoi ghi; B03e3c: van ban tu do cua bang nhan
    # (ly do in lai cua t_label, ghi chu / ly do cua t_label_detail)
    "fact_stock_onhand": frozenset({"gr_pic", "last_gi_pic", "i_usr_log_i", "i_usr_log_u", "re_print_reason",
                                    "remark", "reason"}),
    # B03f2a (chu san pham 21/09): nhat ky thao tac khong lay URL va MAC (ke ca ten da doi), request id. Tham so
    # request / thong tin them / dia chi may da nam trong FORBIDDEN_COLUMNS chung.
    "fact_user_action": frozenset({"i_url", "url", "url_pattern", "mac", "mac_address", "i_request_id"}),
    # B03f2b-2: tep dinh kem cua ket qua ke hoach, ghi chu TECO cua ke hoach, danh tinh nguoi kiem / nguoi ghi. remark
    # KHONG o day: la ghi chu nguoi kiem, da qua clean_text (cot hop le cua fact_inspection).
    "fact_inspection": frozenset({"attached_file_pks", "teco_remark", "user_id", "i_usr_log_i", "i_usr_log_u"}),
    # B03f2b: tep dinh kem cua phieu PM, phong ban, nguoi nhan thong bao cua lich, danh tinh nguoi ghi. Luong duyet
    # noi bo cua phieu da nam trong FORBIDDEN_COLUMNS chung.
    "fact_maintenance": frozenset({"attached_file_pks", "attached_file_pks_after", "attached_document_pks",
                                   "department_id", "notice_pic", "i_usr_log_i", "i_usr_log_u"}),
    # B27c: nguoi truc chi co so dem — moi ma nguoi (HR, nhan vien, nguoi dung), phong ban, cong viec deu cam, ke ca
    # ten da doi. i_employee_info_id them ngoai ke hoach: cung la ma nguoi nhu i_employee_info_code.
    "fact_line_workforce": frozenset({"i_hr_employee_id", "hr_employee_id", "employee_id", "i_employee_info_code",
                                      "i_employee_info_id", "i_hr_department_id", "i_job", "user_id",
                                      # tester B27c vong 1: danh tinh nguoi ghi dong (raw co, nhu fact_maintenance)
                                      "i_usr_log_i", "i_usr_log_u"}),
    # KHOAN-412 (GS E169): bang nguoi theo ca chi duoc hai cot worker_code / worker_name; cam moi cot
    # nguoi / HR khac ke ca ten da doi (gioi tinh, ngay vao lam, so / ten cham cong, ho). Phan lon da nam
    # trong HR_PERSON_TABLE_FORBIDDEN (forbidden_column ap rieng cho bang HR person); khai lai tai day
    # de danh sach cam cua bang doc duoc o mot cho nhu cac bang khac.
    SW_TABLE: frozenset({"i_hr_employee_id", "hr_employee_id", "employee_id", "i_employee_info_code",
                         "i_employee_info_id", "i_hr_department_id", "department_id", "i_job", "user_id",
                         "i_usr_log_i", "i_usr_log_u", "i_description", "description", "i_name", "i_code",
                         "sex", "gender", "hire_day", "hire_date", "enroll_no", "enroll_name", "last_name"}),
    # B03o: tep dinh kem cua ba bang khieu nai (ke ca ten rieng cua iqc), nguoi lap phieu, danh tinh nguoi ghi, co gui
    # email
    "fact_quality_claim": frozenset({"attached_file_pks", "attached_file_ok_pks", "attached_file_not_good_pks",
                                     "iqc_defect_ng_attached_file_pks", "iqc_defect_ok_attached_file_pks", "user_id",
                                     "user_factory_code", "i_usr_log_i", "i_usr_log_u", "is_send_email"}),
    # B10b-0c: danh tinh nguoi ghi dong xac nhan
    SV_TABLE: frozenset({"i_usr_log_i", "i_usr_log_u"}),
    # B10b-1a: nut nhan doc t_label / t_label_detail — ly do in lai, ghi chu / ly do dot in, danh tinh nguoi ghi
    KG_TT_NODE_TABLE: frozenset({"re_print_reason", "remark", "reason", "i_usr_log_i", "i_usr_log_u"}),
}


class CoreError(Exception):
    """Loi dung/kiem mes_core cua mot nguon."""


# ----------------------------------------------------------------------------- phan thuan
def guard_db(db) -> str:
    """Chi DB raw ban chinh: tms_review, *_loading, *_old co the dang bi load_raw doi ten/xoa."""
    p = lr.parse_raw(db)
    if not p or p[2] != "":
        raise CoreError("tu choi dung mes_core trong %r: khong phai DB raw ban chinh" % (db,))
    return db


def sql_files(sql_dir: str = SQL_DIR) -> list:
    return sorted(glob.glob(os.path.join(sql_dir, SQL_GLOB)))


# MHM-P2b1: dong danh dau trong file SQL -> manh SQL SINH tu A + B (cay KG). Ghep o load_sql (khong qua psql -v: manh cay
# khong phu thuoc nha may), nen moi nguoi doc SQL dung (test quet JOIN, do dai dong, dot bien) doc load_sql() la thay
# dung SQL chay that. {file: {dong danh dau: ham sinh}}; file co mat thi moi dong danh dau phai co DUNG mot lan.
SQL_SINH = {
    "core_98_kg.sql": {"-- @@SINH kg_cay_nut@@": lambda: _kg_cay_nut_sql(),
                       "-- @@SINH kg_cay_canh@@": lambda: _kg_cay_canh_sql()},
}


def _ghep_sinh(ten: str, txt: str) -> str:
    for dau, sinh in SQL_SINH.get(ten, {}).items():
        dong = [ln for ln in txt.split("\n") if ln.strip() == dau]
        if len(dong) != 1:
            raise CoreError("%s: marker %r count=%d, expected 1" % (ten, dau, len(dong)))
        txt = txt.replace(dong[0] + "\n", sinh())
    return txt


def load_sql(sql_dir: str = SQL_DIR) -> str:
    files = sql_files(sql_dir)
    if not files:
        raise CoreError("khong co file %s trong %s" % (SQL_GLOB, sql_dir))
    parts = []
    for f in files:
        with open(f, "r", encoding="utf-8") as fh:
            parts.append("-- >>> %s\n%s\n" % (os.path.basename(f), _ghep_sinh(os.path.basename(f), fh.read())))
    return "".join(parts)


# MHM-P2b1: khuon SQL cay KG cho core_98 (dung). Bo kiem (_kg_edge_src_sql) giu khuon RIENG (IN-subquery, cha doc bang truy
# van con) — cung nguon A + B nhung hai cach viet SQL, nen loi khuon (JOIN, least / greatest) van lo o --check.
_KG_NGAY_XOA = "CASE WHEN {x}.i_state = 'DELETED' AND {x}.i_dte_log_u > {x}.i_dte_log_i THEN {x}.i_dte_log_u::date END"


def _kg_cay_nut_sql() -> str:
    """Nut cay KG loai MOI (KG_NODE_SINH): moi loai mot nhanh UNION ALL doc thang public.t_md_*. Loai cu giu dong viet tay
    cua core_98 (equipment doc dim_equipment — nguon doc lap voi bo kiem, MHM-P2b1 P10)."""
    out = []
    for t, tbl, i, c, nm, st in KG_NODE_SINH:
        out.append("    UNION ALL\n    SELECT %s, %s::bigint, %s::text, %s::text, %s::text\n    FROM %s\n    WHERE %s = :'factory'\n"
                   % (lr._lit(t), i, c, nm, st, tbl, KG_TREE_NHA_MAY[t]))
    return "".join(out)


def _kg_cay_canh_sql() -> str:
    """Canh cay KG (KG_TREE, rel = vai tro B): con noi cha bang JOIN (id, nha may) — moi nhanh ket thuc UNION ALL (nhanh
    sau la BOM). Hieu luc nhu chu thich core_98: first = ngay tao muon hon, last = least(ngay xoa con, ngay xoa cha)."""
    out = []
    for c_t, c_tab, c_id, c_pid, c_pfc, p_t, p_tab, p_id in KG_TREE:
        rel, nm_cha = KG_TREE_RELS[(p_t, c_t)], KG_TREE_NHA_MAY[p_t]
        out.append(
            "    SELECT {pt}::text AS src_type, p.{ppk}::bigint AS src_id, {rel}::text AS rel,\n"
            "           {ct}::text AS dst_type, c.{cid}::bigint AS dst_id, 1::bigint AS n_rows,\n"
            "           greatest(c.i_dte_log_i, p.i_dte_log_i)::date AS first_date,\n"
            "           least({xc},\n                 {xp})\n             AS last_date,\n"
            "           {tk}::text AS time_kind, NULL::integer AS bom_level\n"
            "    FROM public.{ctab} c\n"
            "    JOIN public.{ptab} p\n      ON p.{ppk} = c.{pid} AND p.{pnm} = c.{pfc}\n{loc}"
            "    UNION ALL\n".format(
                # MHM-B1-LOC: every tree edge, org tree included, is factory-filtered.
                loc="    WHERE c.%s = :'factory' AND p.%s = :'factory'\n" % (KG_TREE_NHA_MAY[c_t], nm_cha),
                pt=lr._lit(p_t), ct=lr._lit(c_t), rel=lr._lit(rel), ppk=p_id, cid=c_id, ctab=c_tab, ptab=p_tab,
                pid=c_pid, pfc=c_pfc, pnm=nm_cha, tk=lr._lit(KG_REL_TIME[rel]),
                xc=_KG_NGAY_XOA.format(x="c"), xp=_KG_NGAY_XOA.format(x="p")))
    return "".join(out)


# ----------------------------------------------------------------------------- goi Postgres
def lock_timeout() -> str:
    # Chuoi nay di thang vao SQL -> chi nhan dang so + don vi, sai thi ve mac dinh
    v = os.getenv("DW_BUILD_LOCK_TIMEOUT", "").strip()
    return v if LOCK_TIMEOUT_RX.fullmatch(v) else DEFAULT_LOCK_TIMEOUT


def _psql_script(sql: str, db: str, factory: str) -> str:
    """Chay ca kich ban qua stdin trong MOT transaction.

    lr._run dat stdin=DEVNULL nen khong dung duoc cho `-f -`; o day truyen input=. ON_ERROR_STOP
    lam psql thoat ngay khi loi -> ket noi dong truoc COMMIT -> Postgres ROLLBACK ca khoi.

    sun_dw de lock_timeout/statement_timeout = 0: mot phien idle-in-transaction dang doc mes_core
    se lam DROP SCHEMA cho mai, va moi nguoi doc moi (chatbot) xep hang sau DROP do. lock_timeout
    cat cho doi khoa; DW_BUILD_TIMEOUT chan tong thoi gian. Het gio thi giet phien cua chinh lan
    dung nay (theo application_name rieng): giet `docker exec` phia client KHONG dung psql trong
    container, phien do van co the COMMIT sau khi ta da bao loi.

    B20e — phien KET NOI MUON: `docker exec` cham (may ban) thi psql trong container co the ket noi SAU lan
    pg_terminate_backend; giet mot lan khong thay ai, bao loi, roi phien muon chay het va COMMIT. Giet lap lai
    trong vai giay chi thu hep canh do (docker exec cham bao lau cung duoc), con tien trinh psql trong container
    thi phia ta khong thay (DW_PG_EXEC tuy y, container co the khong co pkill). Cach chac chan: kich ban tu kiem
    HAN CUOI (clock_timestamp() may chu so voi moc tinh o client) ngay sau BEGIN va ngay truoc COMMIT, qua han
    thi RAISE -> ON_ERROR_STOP -> ROLLBACK. Phien muon dung ngay tu cau dau, khong kip lay khoa nao; phien dang
    chay luc het gio khong COMMIT duoc du khong ai giet. Han cuoi som hon han client COMMIT_MARGIN giay nen COMMIT
    that luon xong truoc khi client coi la het gio. Van giet lap theo application_name (toi khi het phien, toi da
    KILL_WAIT_SECS) de nha khoa ngay chu khong doi cau lenh dang chay xong moi gap han cuoi.
    Gia dinh: may chu Postgres va client cung dong ho (docker exec tren cung may — mac dinh DW_PG_EXEC).

    application_name dat ngay luc ket noi (conninfo) chu khong SET LOCAL: phien mang ten tu dau,
    ke ca khi dang cho khoa o cau dau tien. `db` duoc ghep vao conninfo nen phai qua guard_db
    truoc (chi [a-z0-9_], khong co khoang trang/dau nhay de chen them tham so ket noi).
    """
    if not isinstance(factory, str) or factory not in lr.LIVE.values():
        raise CoreError("ma nha may la: %r" % (factory,))
    guard_db(db)
    timeout = lr.env_int("DW_BUILD_TIMEOUT", DEFAULT_BUILD_TIMEOUT)
    app = "sun_build_core_%s" % secrets.token_hex(6)
    # DateStyle co dinh: i_scan_date/i_plan_date la chuoi, ::date doc theo DateStyle cua server ->
    # cung mot chuoi '03/04/2026' ra ngay khac nhau tuy cau hinh. ISO,YMD chi nhan dang nam truoc;
    # chuoi rac thi ca lan dung loi (ban cu giu nguyen) thay vi ra ngay sai am tham.
    head = ("BEGIN;\nSET LOCAL DateStyle = 'ISO, YMD';\nSET LOCAL lock_timeout = '%s';\n"
            "SET LOCAL statement_timeout = '%ds';\n" % (lock_timeout(), timeout))
    # scan_filter/defect_filter di qua -v chu khong ghep vao chuoi SQL: dieu kien loc chi dinh nghia
    # mot lan o file nay, --check dem raw bang dung chuoi do -> khong con canh "sua SQL quen sua check".
    # Loc theo NHA MAY (moc go-live DJVN) nen tinh sau khi da kiem factory o tren.
    fv = []
    for var, table in (("po_filter", "fact_production_order"), ("scan_filter", "fact_production_scan"),
                       ("scan_all_filter", SCAN_ALL_TABLE),
                       ("defect_filter", "fact_defect"), ("loss_filter", "fact_loss_time"),
                       ("cal_filter", "fact_work_calendar"), ("insp_filter", "fact_inspection"),
                       ("ua_filter", "fact_user_action"), ("pm_filter", "fact_maintenance"),
                       ("wf_filter", WF_TABLE), ("sv_filter", SV_TABLE)):
        fv += ["-v", "%s=%s" % (var, fact_filter(table, factory))]
    for kind in MOVE_SOURCE:
        fv += ["-v", "%s_filter=%s" % (kind.lower(), move_filter(kind, factory))]
    # Ton theo nhan (B03e3): bo loc chi DELETED, moc go-live chi de gan co, ngay anh chup tu ten DB
    fv += ["-v", "onhand_filter=" + onhand_filter(factory), "-v", "onhand_go_live=" + onhand_go_live(factory),
           "-v", "as_of=" + as_of_date(db), "-v", "onhand_blocked=" + ONHAND_BLOCKED]
    # B09c2b6: bo nhan / dot in DELETED — core_75 (bi danh h cua bang lich su) va core_90 (bi danh s cua
    # t_stock_movement); core_60 da co trong insp_filter
    fv += ["-v", "label_live_h=" + label_live("h"), "-v", "label_live_s=" + label_live(ONHAND_SOURCE[1])]
    # Khieu nai (B03o): bo loc chi DELETED + nha may, moc go-live chi de gan co
    for src in CLAIM_SOURCE:
        fv += ["-v", "claim_%s_filter=%s" % (src, claim_filter(src, factory))]
    fv += ["-v", "claim_go_live=" + claim_go_live(factory)]
    # Ky dong so (B09a): DONE + khong DELETED + moc go-live theo thang ky
    fv += ["-v", "period_filter=" + period_filter(factory)]
    # B40d1: dong PO mua cua canh ncc_dat_mua (bo DELETED + moc go-live theo ngay dat)
    fv += ["-v", "pur_filter=" + pur_filter(factory)]
    args = lr._exec_prefix() + ["psql", "-U", lr._pg_user(), "-d", "dbname=%s application_name=%s" % (db, app),
                                "-X", "-q", "-v", "ON_ERROR_STOP=1", "-v", "factory=" + factory] + fv + [
                                "-v", "stock_filter=" + stock_filter(factory), "-f", "-"]
    first, last = deadline_guards(timeout)
    try:
        p = subprocess.run(args, input=head + first + sql + "\n" + last + "COMMIT;\n", capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_build(app, db)
        raise CoreError("qua %ds (DW_BUILD_TIMEOUT) — da huy lan dung, mes_core cu giu nguyen" % timeout)
    except OSError as e:
        raise CoreError("khong chay duoc %s: %s" % (args[0], e))
    if p.returncode != 0:
        err = (p.stderr or "").strip()
        hint = " — loi dinh dang ngay: %s" % DATE_HINT if DATE_ERR_RX.search(err) else ""
        raise CoreError("psql thoat %d: %s%s" % (p.returncode, err[-lr.STDERR_KEEP:], hint))
    return p.stdout or ""


def deadline_guards(timeout: int) -> tuple:
    """(khoi dau kich ban, khoi truoc COMMIT): RAISE khi dong ho MAY CHU qua han cuoi. Dung chung voi build_sun_core.

    Moc tinh ngay truoc khi chay tien trinh: han client (timeout= cua subprocess.run) tinh sau moc nay nen luon muon
    hon han trong kich ban. Timeout nho (test) thi le COMMIT_MARGIN khong duoc an qua nua thoi gian. Hai thong diep
    khac nhau (dau / truoc COMMIT) de biet phien dung o dau — phien ket noi muon phai dung o khoi dau, chua lay khoa.
    Thong diep chi noi "qua han theo dong ho may chu": phien khong biet client da that su bo hay chua."""
    deadline = time.time() + max(timeout - COMMIT_MARGIN, timeout / 2.0)
    return tuple("DO $$BEGIN IF clock_timestamp() > to_timestamp(%.3f) THEN RAISE EXCEPTION "
                 "'qua han DW_BUILD_TIMEOUT (%ds) theo dong ho may chu, %s - khong COMMIT'; END IF; END$$;\n"
                 % (deadline, timeout, where) for where in (GUARD_FIRST, GUARD_LAST))


def kill_build(app: str, db: str) -> None:
    # Giet lap: pg_terminate_backend chi gui tin hieu, phien thoat cham hon mot vong; phien ket noi muon hien ra sau.
    # Dung khi mot vong dem duoc 0 phien. Phien ket noi con muon hon nua tu dung o khoi han cuoi dau kich ban
    # (deadline_guards). `db`: DB bat ky de hoi — pg_stat_activity la cua ca cum.
    end = time.time() + KILL_WAIT_SECS
    while True:
        try:
            left = lr.psql("SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity WHERE application_name = %s"
                           % lr._lit(app), db, timeout=KILL_CLIENT_TIMEOUT)
        except lr.LoadError as e:  # ca khi qua KILL_CLIENT_TIMEOUT (lr._run da giet psql): log roi thoi
            log.error("het gio va khong giet duoc phien %s: %s", app, e)
            return
        if left == ["0"]:
            return
        if time.time() >= end:
            log.error("het gio: sau %ds van con phien %s (%s) — han cuoi trong kich ban chan COMMIT",
                      KILL_WAIT_SECS, app, left)
            return
        time.sleep(0.5)


def _check_head() -> str:
    # sun_dw de timeout = 0, mot lan dung/phien giu khoa mes_core se lam --check treo theo -> cat bang
    # lock_timeout/statement_timeout cua rieng phien kiem. DateStyle giong lan dung (_psql_script): bo loc moc
    # go-live co ::date tren chuoi raw -> DateStyle khac thi --check dem raw theo ngay khac core
    return ("SET lock_timeout = '%s'; SET statement_timeout = '%s'; SET DateStyle = 'ISO, YMD'; "
            % (CHECK_LOCK_TIMEOUT, CHECK_STATEMENT_TIMEOUT))


def _psql(sql: str, db: str) -> list:
    # Chi --check goi ham nay. Dang trong check_db cua dung DB nay -> di phien psql dang mo (B05r); DB khac (vd
    # _check_reader_acl hoi DB raw khac) hay ngoai check_db -> mot tien trinh nhu cu.
    # SQL co "\": qua stdin psql co the doc thanh lenh meta (\! ...) -> di duong -c nhu cu (psql gui nguyen cau
    # cho may chu). _check_claim co E'\t\n...' hop le nen khong the bao loi.
    # SQL co dang bien psql (:ten, :'ten', :"ten", :{?ten}): stdin noi suy bien, -c thi khong -> cung di -c de hai
    # duong ra cung ket qua. Bat thua (vd ':abc' trong chuoi, arr[1:n]) chi ton them mot tien trinh, khong sai.
    # Ha qua han phia client: statement_timeout khong chan psql/docker exec treo (giong phien B05r).
    s = _SESSION[0]
    if s is not None and s.db == db and "\\" not in sql and not PSQL_VAR_RX.search(sql):
        return s.query(sql)
    try:
        return lr.psql(_check_head() + sql, db, timeout=CHECK_CLIENT_TIMEOUT)
    except lr.LoadError as e:
        raise CoreError(str(e))


_SESSION = [None]  # phien cua check_db dang chay; mot tien trinh chi kiem mot DB mot luc
# Cau de lai BEGIN khong COMMIT: duong -c cu dong phien la xong, trong phien giu mo thi transaction (snapshot, khoa)
# keo sang cau sau. Ngoai transaction moi cau la transaction rieng nen now() = statement_timestamp(); trong BEGIN
# now() la luc BEGIN -> khac. Chi ROLLBACK khi dang trong transaction: ROLLBACK tron sinh WARNING "no transaction".
_TXN_GUARD = ("SELECT now() <> statement_timestamp() AS b05r_txn \\gset\n"
              "\\if :b05r_txn\nROLLBACK;\n\\endif\n")


class _CheckSession:
    """Mot `psql` giu mo cho DB `db`, doc SQL tu stdin (B05r). Moi cau: RESET ALL + dat lai head (cau truoc co
    SET enable_nestloop cua CAL_CHECK_PLAN -> khong duoc lan sang cau sau, giong moi cau mot phien nhu cu), roi SQL,
    roi `\\echo <dau moc>`; doc stdout toi dau moc. ON_ERROR_STOP: cau loi -> psql thoat -> EOF truoc dau moc ->
    CoreError nhu lr._run, phien dong, cau sau tu mo phien moi."""

    def __init__(self, db: str):
        self.db = db
        self.p = None
        self.err = None
        self.n = 0
        self.tag = secrets.token_hex(8)

    def _open(self) -> None:
        try:
            args = lr._exec_prefix() + ["psql", "-U", lr._pg_user(), "-d", self.db, "-X", "-q", "-A", "-t", "-v",
                                        "ON_ERROR_STOP=1"]
        except lr.LoadError as e:
            raise CoreError(str(e))
        # stderr vao file chu khong PIPE: NOTICE/WARNING khong ai doc se lam day ong va treo psql
        self.err = tempfile.TemporaryFile()
        try:
            self.p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.err)
        except OSError as e:
            self.close()
            raise CoreError("khong chay duoc %s: %s" % (args[0], e))
        # Ghi khong chan: SQL dai hon ong ma psql dang ban ghi ket qua -> hai ben cho nhau neu ghi chan
        os.set_blocking(self.p.stdin.fileno(), False)

    def query(self, sql: str) -> list:
        if self.p is None:
            self._open()
        self.n += 1
        mark = ("@@B05r%s_%d" % (self.tag, self.n)).encode()
        payload = ("RESET ALL;\n" + _check_head() + "\n" + sql + "\n;\n" + _TXN_GUARD + "\\echo " + mark.decode()
                   + "\n").encode("utf-8")
        err_from = os.fstat(self.err.fileno()).st_size
        fi, fo = self.p.stdin.fileno(), self.p.stdout.fileno()
        pos, eof = 0, False
        data = bytearray(b"\n")  # "\n" dau: dau moc o dong dau cung tim bang "\n<moc>\n"
        needle = b"\n" + mark + b"\n"
        end = time.monotonic() + CHECK_CLIENT_TIMEOUT
        while True:
            hit = data.find(needle, max(0, len(data) - 65536 - len(needle)))
            if hit >= 0:
                break
            if eof:
                self.p.wait()
                rc = self.p.returncode
                msg = os.pread(self.err.fileno(), 1 << 22, err_from).decode("utf-8", "replace").strip()
                self.close()
                raise CoreError("psql thoat %s: %s" % (rc, msg[-lr.STDERR_KEEP:]))
            left = end - time.monotonic()
            if left <= 0:
                self.close(kill=True)
                raise CoreError("psql khong tra loi sau %ds (han phia client CHECK_CLIENT_TIMEOUT) — da dung phien "
                                "kiem %s" % (CHECK_CLIENT_TIMEOUT, self.db))
            r, w, _x = select.select([fo], [fi] if pos < len(payload) else [], [], left)
            if w:
                try:
                    pos += os.write(fi, payload[pos:])
                except BlockingIOError:
                    pass
                except BrokenPipeError:
                    pos = len(payload)  # psql da thoat: doc not stdout toi EOF roi bao loi tu stderr
            if r:
                chunk = os.read(fo, 65536)
                if chunk:
                    data += chunk
                else:
                    eof = True
        # Giong lr.psql (text=True + splitlines): bo dong rong
        text = bytes(data[1:hit + 1]).decode("utf-8", "replace")
        return [ln for ln in text.splitlines() if ln != ""]

    def close(self, kill: bool = False) -> None:
        p, self.p = self.p, None
        if p is not None:
            if kill:
                p.kill()
            try:
                p.stdin.close()
            except OSError:
                pass
            try:
                p.wait(timeout=KILL_WAIT_SECS)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
            p.stdout.close()
        if self.err is not None:
            self.err.close()
            self.err = None


@contextlib.contextmanager
def _check_session(db: str):
    # select tren ong chi chac chan tren posix; da co phien (goi long nhau) thi dung phien do
    if not CHECK_ONE_SESSION or os.name != "posix" or _SESSION[0] is not None:
        yield None
        return
    s = _SESSION[0] = _CheckSession(db)
    try:
        yield s
    finally:
        _SESSION[0] = None
        s.close()


# ----------------------------------------------------------------------------- role chi doc (B27b)
def ensure_reader() -> None:
    """Tao/chinh role READER_ROLE tren ca cum (role la doi tuong cua cum, khong cua tung DB).

    Chay qua stdin (input=) chu khong lr.psql: -c dat SQL vao argv -> mat khau hien trong `ps` cua may chu.
    log_statement tat de ALTER ROLE ... PASSWORD khong vao log khi ai bat log cau lenh; log_min_error_statement
    = panic de cau lenh LOI (vd passwordcheck tu choi mat khau) cung khong bi ghi kem nguyen van vao log;
    log_min_duration_statement (va ban lay mau) tat de cau lenh chay xong khong bi ghi kem thoi gian.
    Moi lan deu dat lai tu dau: ha quyen, thu MOI tu cach thanh vien (pg_execute_server_program = chay lenh
    shell, pg_read_server_files = doc file may chu... khong hien trong quyen bang), xoa MOI cau hinh rieng cua
    role (cau hinh theo DB uu tien hon cau hinh chung -> tat duoc read-only) roi dat lai read-only.
    """
    pw = os.getenv(READER_PW_ENV, "")
    sql = ("BEGIN;\n"
           # Khoa tu van theo transaction: nhieu lan dung cung luc (hai cron, test song song) xep hang o day thay vi
           # dung nhau tren cung dong pg_authid ("tuple concurrently updated") hay cung CREATE ROLE (unique_violation).
           # Khoa tu van gan voi DB -> moi lan goi deu noi DB postgres.
           "SELECT pg_advisory_xact_lock({key});\n"
           "SET LOCAL log_statement = 'none';\n"
           "SET LOCAL log_min_error_statement = 'panic';\n"
           # B27d: log theo thoi gian chay ghi nguyen van cau lenh THANH CONG (log_statement = none khong chan);
           # ban lay mau (sample) cua PG 13+ cung vay
           "SET LOCAL log_min_duration_statement = -1;\n"
           "SET LOCAL log_min_duration_sample = -1;\n"
           "SET LOCAL log_transaction_sample_rate = 0;\n"
           "DO $$ BEGIN\n"
           "  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = {lit}) THEN\n"
           "    CREATE ROLE {role};\n"
           "  END IF;\n"
           # Luoi du phong khi co ai tao role ngoai khoa tu van (vd tay) dung luc nay: role da co la dat
           "EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL;\n"
           "END $$;\n"
           "ALTER ROLE {role} NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS LOGIN;\n"
           "DO $$ DECLARE r record; BEGIN\n"
           # CASCADE: neu role da duoc WITH ADMIN OPTION va cap tiep cho role khac, thu luon cac cap do
           "  FOR r IN SELECT m.roleid::regrole::text AS g, m.grantor::regrole::text AS gb FROM pg_auth_members m\n"
           "           WHERE m.member = {lit}::regrole LOOP\n"
           "    EXECUTE format('REVOKE %s FROM {role} GRANTED BY %s CASCADE', r.g, r.gb);\n"
           "  END LOOP;\n"
           "  FOR r IN SELECT d.datname FROM pg_db_role_setting s JOIN pg_database d ON d.oid = s.setdatabase\n"
           "           WHERE s.setrole = {lit}::regrole LOOP\n"
           "    EXECUTE format('ALTER ROLE {role} IN DATABASE %I RESET ALL', r.datname);\n"
           "  END LOOP;\n"
           "END $$;\n"
           "ALTER ROLE {role} RESET ALL;\n"
           "ALTER ROLE {role} SET default_transaction_read_only = on;\n"
           .format(key=READER_LOCK_KEY, lit=lr._lit(READER_ROLE), role=READER_ROLE))
    if pw:
        sql += "ALTER ROLE %s PASSWORD %s;\n" % (READER_ROLE, lr._lit(pw))
    elif not _READER_WARNED:
        _READER_WARNED.append(True)
        # Khong mat khau: van doc duoc qua socket trong container; B10 noi qua TCP (scram) thi can dat
        log.warning("%s chua dat — role %s giu mat khau cu (hoac khong co)", READER_PW_ENV, READER_ROLE)
    sql += "COMMIT;\n"
    args = lr._exec_prefix() + ["psql", "-U", lr._pg_user(), "-d", "postgres", "-X", "-q", "-v", "ON_ERROR_STOP=1",
                                "-f", "-"]
    try:
        p = subprocess.run(args, input=sql, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=READER_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise CoreError("tao role %s qua %ds" % (READER_ROLE, READER_TIMEOUT))
    except OSError as e:
        raise CoreError("khong chay duoc %s: %s" % (args[0], e))
    if p.returncode != 0:
        err = _redact((p.stderr or "").strip(), pw)
        raise CoreError("tao role %s: psql thoat %d: %s" % (READER_ROLE, p.returncode, err[-lr.STDERR_KEEP:]))


def _redact(err: str, pw: str) -> str:
    """psql in lai dong SQL loi ("LINE 1: ALTER ROLE ... PASSWORD '...'") -> che truoc khi vao log. Trong SQL mat
    khau o dang literal da escape (' -> ''), nen che dang escape TRUOC (dang nguyen khong phai chuoi con cua no)."""
    if not pw:
        return err
    return err.replace(pw.replace("'", "''"), "***").replace(pw, "***")


def _lits(names) -> str:
    # Danh sach literal cho `IN (...)`; rong thi NULL (IN () la loi cu phap, IN (NULL) khong bao gio dung)
    return ", ".join(lr._lit(x) for x in names) or "NULL"


def _check_reader(db: str, schemas=(SCHEMA,)) -> list:
    """Loi quyen cua READER_ROLE trong `db`: dung ra phai doc duoc moi quan he cua `schemas` (DB raw: mes_core; B03g
    sun_core: core, core_tms, core_djvn) va KHONG gi khac."""
    lit = lr._lit(READER_ROLE)
    allowed = _lits(schemas)
    r = _psql("SELECT rolsuper::text || '|' || rolcreatedb::text || '|' || rolcreaterole::text || '|' || "
              "rolbypassrls::text || '|' || rolcanlogin::text || '|' || "
              "coalesce(array_to_string(rolconfig, ','), '') FROM pg_roles WHERE rolname = %s" % lit, db)
    if not r:
        return ["role %s khong ton tai" % READER_ROLE]
    errs = []
    sup, cdb, crole, brls, login, conf = r[0].split("|", 5)
    for flag, name in ((sup, "superuser"), (cdb, "createdb"), (crole, "createrole"), (brls, "bypassrls")):
        if flag == "true":
            errs.append("role %s la %s" % (READER_ROLE, name))
    if login != "true":
        errs.append("role %s khong LOGIN duoc" % READER_ROLE)
    if "default_transaction_read_only=on" not in conf.split(","):
        errs.append("role %s thieu default_transaction_read_only=on" % READER_ROLE)
    # Thanh vien bat ky role nao = nhan quyen cua role do, khong hien o has_table_privilege tren mes_core/public
    # (pg_execute_server_program chay lenh shell, pg_read_server_files doc file may chu, pg_read_all_data...)
    grp = _psql("SELECT m.roleid::regrole::text FROM pg_auth_members m WHERE m.member = %s::regrole ORDER BY 1"
                % lit, db)
    if grp:
        errs.append("role %s la thanh vien %s" % (READER_ROLE, ", ".join(grp)))
    # Cau hinh rieng theo DB uu tien hon cau hinh chung (rolconfig) -> tat duoc read-only o dung DB raw
    per_db = _psql("SELECT coalesce(d.datname, s.setdatabase::text) || ': ' || array_to_string(s.setconfig, ',') "
                   "FROM pg_db_role_setting s LEFT JOIN pg_database d ON d.oid = s.setdatabase "
                   "WHERE s.setrole = %s::regrole AND s.setdatabase <> 0 ORDER BY 1" % lit, db)
    if per_db:
        errs.append("role %s co cau hinh rieng DB (de duoc read-only): %s" % (READER_ROLE, "; ".join(per_db)))
    for s in schemas:
        if _psql("SELECT has_schema_privilege(%s, %s, 'USAGE')" % (lit, lr._lit(s)), db) != ["t"]:
            errs.append("role %s khong co USAGE tren %s" % (READER_ROLE, s))
    # Theo oid (mot truy van cho ca schema): ten bang la thi van kiem duoc, khong phai ghep ten vao SQL
    for row in _psql("SELECT n.nspname || '.' || c.relname || '|' || has_table_privilege(%s, c.oid, 'SELECT')::text "
                     "|| '|' || has_table_privilege(%s, c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE')::text FROM pg_class c "
                     "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname IN (%s) "
                     "AND c.relkind IN ('r', 'v', 'm', 'p', 'f') ORDER BY 1" % (lit, lit, allowed), db):
        t, sel, wr = row.rsplit("|", 2)
        if sel != "true" and not _eq_staging(t):
            errs.append("role %s khong SELECT duoc %s" % (READER_ROLE, t))
        if wr == "true":
            errs.append("role %s GHI duoc %s" % (READER_ROLE, t))
    # Ngoai mes_core (public = raw, co bang nhan su) khong duoc doc bat ky bang nao. has_any_column_privilege tinh
    # ca quyen bang lan quyen theo COT (GRANT SELECT (cot) ON ...), ca quyen cap cho PUBLIC; khong tinh USAGE schema
    # -> bat ca khi USAGE da bi thu ma GRANT van con. Schema he thong: ten bat dau pg_ (nguoi dung khong tao duoc).
    leak = _psql("SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                 "WHERE c.relkind IN ('r', 'v', 'm', 'p', 'f') AND n.nspname NOT IN (%s, 'information_schema') "
                 "AND n.nspname !~ '^pg_' AND has_any_column_privilege(%s, c.oid, 'SELECT') ORDER BY 1"
                 % (allowed, lit), db)
    if leak:
        errs.append("role %s doc duoc ngoai %s: %s" % (READER_ROLE, "/".join(schemas), _few(leak)))
    # USAGE tren schema khac (tu cap hay qua PUBLIC) la mot buoc truoc khi lo: chi can them mot GRANT bang/cot
    use = _psql("SELECT nspname FROM pg_namespace WHERE nspname NOT IN (%s, 'information_schema') "
                "AND nspname !~ '^pg_' AND has_schema_privilege(%s, oid, 'USAGE') ORDER BY 1" % (allowed, lit), db)
    for s in use:
        errs.append("role %s co USAGE schema %s" % (READER_ROLE, s))
    # Chu doi tuong co moi quyen tren no bat ke GRANT/REVOKE (chu schema public xoa duoc bang raw). pg_shdepend
    # (dung chung cum) bat not doi tuong o DB khac va lop khong liet ke o day.
    own = _psql("WITH r AS (SELECT %s::regrole::oid AS o) "
                "SELECT 'schema ' || nspname FROM pg_namespace, r WHERE nspowner = r.o "
                "UNION ALL SELECT 'bang ' || oid::regclass::text FROM pg_class, r WHERE relowner = r.o "
                "UNION ALL SELECT 'ham ' || oid::regprocedure::text FROM pg_proc, r WHERE proowner = r.o "
                "UNION ALL SELECT 'kieu ' || oid::regtype::text FROM pg_type, r WHERE typowner = r.o "
                "UNION ALL SELECT 'DB ' || datname FROM pg_database, r WHERE datdba = r.o "
                "UNION ALL SELECT 'doi tuong khac (DB oid ' || d.dbid || ', lop ' || d.classid::regclass::text || ')' "
                "FROM pg_shdepend d, r WHERE d.refclassid = 'pg_authid'::regclass AND d.refobjid = r.o "
                "AND d.deptype = 'o' AND d.dbid <> 0 AND NOT (d.dbid = (SELECT oid FROM pg_database "
                "WHERE datname = current_database()) AND d.classid IN ('pg_namespace'::regclass, 'pg_class'::regclass, "
                "'pg_proc'::regclass, 'pg_type'::regclass)) ORDER BY 1" % lit, db)
    if own:
        errs.append("role %s so huu doi tuong: %s" % (READER_ROLE, _few(own)))
    # B27d (b): large object ngoai moi schema. Sau REVOKE cua GRANT_TAIL lomacl KHONG ve NULL (con quyen cua chu)
    # -> xet tung muc ACL: co muc cho PUBLIC (grantee 0) hay sun_reader la lo.
    lo = _psql("SELECT m.oid::text FROM pg_largeobject_metadata m WHERE m.lomowner = %s::regrole OR EXISTS "
               "(SELECT 1 FROM aclexplode(m.lomacl) a WHERE a.grantee IN (0, %s::regrole)) ORDER BY m.oid"
               % (lit, lit), db)
    if lo:
        errs.append("role %s (hoac PUBLIC) co quyen tren large object: %s" % (READER_ROLE, _few(lo)))
    errs.extend(_check_reader_acl(db, lit))
    return errs


def _eq_staging(qualified: str) -> bool:
    """`schema.bang` la bang dung do cua load_eq trong eq_tms/eq_djvn (xem EQ_NAP_RX)."""
    s, _, t = qualified.partition(".")
    return s in EQ_SRC.values() and bool(EQ_NAP_RX.fullmatch(t))


def _check_core_objects(db: str, schemas=(SCHEMA,), views=()) -> list:
    """B27d (a): mes_core chi co bang cua ALL_TABLES (+ index) va ham trong CORE_FUNCTIONS_OK. View/matview/ham
    SECURITY DEFINER do superuser tao chay bang quyen chu -> doc duoc HR qua mes_core ma khong can quyen public;
    policy (RLS) chay trong moi truy van doc -> cung la cua la.

    B03g: `schemas` = cac schema chua BANG (DB raw: mes_core; sun_core: core_tms, core_djvn); `views` = schema chi
    chua VIEW ten ALL_TABLES, bat buoc security_invoker (view thuong chay bang quyen chu = superuser) va khong ham."""
    errs = []
    for s in tuple(schemas) + tuple(views):
        is_view = s in views
        # Round 7: the view schema SUN_CORE_VIEW also holds load_eq's EQ_CORE_VIEW (still security_invoker-checked below)
        allowed = tuple(ALL_TABLES) + ((EQ_CORE_VIEW,) if is_view and s == SUN_CORE_VIEW else ())
        names = ", ".join(lr._lit(t) for t in allowed)
        ns = "(SELECT oid FROM pg_namespace WHERE nspname = %s)" % lr._lit(s)
        odd = _psql("SELECT relname || ' (' || relkind::text || ')' FROM pg_class WHERE relnamespace = %s "
                    "AND relkind IN ('r', 'v', 'm', 'p', 'f', 'S') AND NOT (relkind = %s AND relname IN (%s)) ORDER BY 1"
                    % (ns, "'v'" if is_view else "'r'", names), db)
        for r in odd:
            errs.append("quan he la %s.%s" % (s, r))
        if is_view:
            # reloptions giu nguyen chu nguoi tao viet (t, tr, yes, on, 1, TRUE...) -> de Postgres tu doc bang ::boolean
            # (cung bo doc parse_bool da nhan gia tri luc ALTER VIEW) thay vi danh sach tay de sot dang viet
            for r in _psql("SELECT relname FROM pg_class WHERE relnamespace = %s AND relkind = 'v' AND NOT EXISTS "
                           "(SELECT 1 FROM pg_options_to_table(reloptions) o WHERE o.option_name = 'security_invoker' "
                           "AND o.option_value::boolean) ORDER BY 1" % ns, db):
                errs.append("view %s.%s khong security_invoker (chay bang quyen chu)" % (s, r))
        for r in _psql("SELECT proname || '(' || oidvectortypes(proargtypes) || ')|' || prosecdef::text FROM pg_proc "
                       "WHERE pronamespace = %s ORDER BY 1" % ns, db):
            sig, secdef = r.rsplit("|", 1)
            if is_view or sig not in CORE_FUNCTIONS_OK:
                errs.append("ham la %s.%s" % (s, sig))
            elif secdef == "true":
                errs.append("ham %s.%s la SECURITY DEFINER" % (s, sig))
        for r in _psql("SELECT p.polname || ' tren ' || c.relname FROM pg_policy p JOIN pg_class c ON c.oid = p.polrelid "
                       "WHERE c.relnamespace = %s ORDER BY 1" % ns, db):
            errs.append("policy %s (%s)" % (r, s))
    # Event trigger chay voi MOI DDL, ke ca DDL cua sun_reader (tat duoc read-only trong phien, co TEMP mac dinh)
    # -> goi ham secdef, lo HR qua NOTICE. Kho khong dung event trigger nao.
    for r in _psql("SELECT evtname FROM pg_event_trigger ORDER BY 1", db):
        errs.append("event trigger %s trong DB %s" % (r, db))
    return errs


def _check_reader_acl(db: str, lit: str) -> list:
    """B27d (c): moi muc ACL tro toi sun_reader o MOI DB cua cum (pg_shdepend deptype 'a', dung chung cum). Hop le
    chi co: schema mes_core va bang cua mes_core trong DB raw (ban chinh, nguon kia, ban cu); B03g: trong DB
    SUN_CORE_DB chi schema core/core_tms/core_djvn, bang cua core_tms/core_djvn va view cua core. Quyen tren doi
    tuong dung chung (DB, tablespace) hay o DB khac -> SAI. Noi vao tung DB de xem doi tuong."""
    rows = _psql("SELECT d.dbid::text || '|' || coalesce(b.datname, '') || '|' || d.classid::regclass::text || '|' || "
                 "d.objid::text FROM pg_shdepend d LEFT JOIN pg_database b ON b.oid = d.dbid "
                 "WHERE d.refclassid = 'pg_authid'::regclass AND d.refobjid = %s::regrole AND d.deptype = 'a' "
                 "ORDER BY 1" % lit, db)
    errs, by_db = [], {}
    for r in rows:
        dbid, name, cls, objid = r.split("|")
        if dbid == "0":
            what = "DB " + (_psql("SELECT datname FROM pg_database WHERE oid = %d" % int(objid), db) or [objid])[0] \
                if cls == "pg_database" else "%s oid %s" % (cls, objid)
            errs.append("role %s co quyen tren doi tuong dung chung cum: %s" % (READER_ROLE, what))
        elif not (lr.parse_raw(name) or name == SUN_CORE_DB):
            errs.append("role %s co quyen trong DB %s (%s oid %s)" % (READER_ROLE, name or dbid, cls, objid))
        else:
            by_db.setdefault(name, []).append((cls, int(objid)))
    for name, objs in sorted(by_db.items()):
        vals = ", ".join("(%s, %d::oid)" % (lr._lit(c), o) for c, o in objs)
        if name == SUN_CORE_DB:
            # B30c: eq_tms/eq_djvn chua bang cha phan vung (p) + phan vung thang (r), eq chi view
            part = tuple(EQ_SRC.values())
            tbl, vw = tuple(SUN_CORE_SRC.values()) + part, (SUN_CORE_VIEW, EQ_VIEW)
        else:
            tbl, vw, part = (SCHEMA,), (), ()
        # Ten DB da qua parse_raw ([a-z0-9_]) hoac la hang SUN_CORE_DB moi duoc dung lam -d
        try:
            bad = _psql("WITH m AS (SELECT oid, nspname FROM pg_namespace WHERE nspname IN (%s)), x(c, o) AS "
                        "(VALUES %s) SELECT x.c || ' oid ' || x.o FROM x WHERE NOT ((x.c = 'pg_namespace' AND x.o IN "
                        "(SELECT oid FROM m)) OR (x.c = 'pg_class' AND EXISTS (SELECT 1 FROM pg_class k JOIN m ON "
                        "m.oid = k.relnamespace WHERE k.oid = x.o AND ((k.relkind = 'r' AND m.nspname IN (%s)) OR "
                        "(k.relkind = 'p' AND m.nspname IN (%s)) OR "
                        "(k.relkind = 'v' AND m.nspname IN (%s)))))) ORDER BY 1"
                        % (_lits(tbl + vw), vals, _lits(tbl), _lits(part), _lits(vw)), name)
        except CoreError as e:
            bad = ["khong kiem duoc (%s)" % str(e)[-200:]]
        if bad:
            errs.append("role %s co quyen ngoai %s trong DB %s: %s" % (READER_ROLE, "/".join(tbl + vw), name,
                                                                      _few(bad)))
    return errs


def _few(rows: list, n: int = 10) -> str:
    return ", ".join(rows[:n]) + (" ... (%d)" % len(rows) if len(rows) > n else "")


# ----------------------------------------------------------------------------- dung / kiem
def build_db(db, factory: str, sql_dir: str = SQL_DIR) -> None:
    guard_db(db)
    # Role truoc: GRANT_TAIL tro toi role, thieu role thi ca lan dung ROLLBACK. Goi o day (khong chi trong build())
    # vi moi duong dung, ke ca test goi build_db truc tiep tren container moi, deu can role co san.
    ensure_reader()
    _psql_script(load_sql(sql_dir) + GRANT_TAIL, db, factory)


def build(sources) -> dict:
    """Dung mes_core cho tung nguon. Tra {nguon: "xong" | "loi" | "khong_co_db"}."""
    names = lr.list_dbs()
    out = {}
    for src in sources:
        db = lr.newest_db(names, src)
        if not db:
            log.error("%s: khong co DB raw nao", src)
            out[src] = "khong_co_db"
            continue
        try:
            build_db(db, lr.LIVE[src])
            out[src] = "xong"
            log.info("%s: dung %s.%s xong", src, db, SCHEMA)
        except CoreError as e:
            out[src] = "loi"
            log.error("%s: %s — %s (mes_core cu giu nguyen)", src, db, e)
    return out


# B38d(2): bang danh muc raw ma core_*.sql / --check noi vao theo (id, ma nha may) — (bang, cot id, cot nha may). Dump
# MES khong mang PK/UNIQUE (fixture cung khong) nen (id, nha may) lap mot lan la moi JOIN nhan dong lang le: so luot /
# phut / ton kho bi nhan doi, ma phep dem fact cua --check khong bao gio thay voi bang danh muc chi doi ten / ma. Danh
# sach = moi `JOIN public.t_md_*` trong app/dw/sql/core_*.sql hop voi bang public.* cua KG_NODE_SOURCE (them
# t_partner_code, t_loss_cause). Ca 28 bang deu co cot i_factory_code (kho that 28/09, hai DB); bang moi khong co cot nha
# may thi ghi None -> khoa chi la id.
# B38e: t_label, t_label_detail, t_maintenance_equipment, t_pm_schedule cung JOIN theo khoa chinh nhung CO Y nam ngoai
# danh sach: lap o bon bang nay nhan dong fact (ton theo nhan, phieu bao tri) va phep dem fact cua --check da bat
# (test_build_core_b39b_tester D6-D9) — them vao day chi ra hai dong SAI cho cung mot loi.
# Do kho that 28/09 (raw_tms_20260926, raw_djvn_20260927): 0 khoa lap o ca 28 bang. B09a +1 (t_md_period_closing) = 29.
# MHM-P2a vong 2: bang t_md_* chi ghi TEN — (cot id, cot nha may) = PK trong luoc do A (mo_hinh_mien.khoa_cac_bang; khai
# tay khoa cho bang t_md_* -> import loi). Bang ngoai t_md_* (A chi quet t_md_*) giu tuple khai tay.
CATALOG_KHAI = (
    "t_md_factory", "t_md_plant", "t_md_team", "t_md_group", "t_md_part", "t_md_line", "t_md_process",
    "t_md_work_station", "t_md_equipment_id", "t_md_equipment_code", "t_md_equipment_group", "t_md_material_master",
    "t_md_material_group", "t_md_bom", "t_md_uom", "t_md_bin", "t_md_loss_master", "t_md_defect_symptom_detail",
    "t_md_good_receipt_plan", "t_md_purchase_gr_plan", "t_md_production_gr_plan", "t_md_good_issue_plan",
    "t_md_shipping_gi_plan", "t_md_production_gi_plan", "t_md_production_order", "t_md_work_calendar",
    ("t_partner_code", "i_partner_code_id", "i_factory_code"), ("t_loss_cause", "loss_cause_id", "i_factory_code"),
    # B09a: loai ky cua dim_period (core_12). Lap (id, nha may) thi nhan doi ky. Dump 28-29/09: id 1..8, 0 lap.
    "t_md_period_closing",
    # B40d1: don PO mua (core_98_kg_n7 JOIN dong -> don). Lap (id, nha may) thi nhan doi canh ncc_dat_mua. Raw 03/10:
    # 0 lap ca hai nha may (TMS 1.119 / DJVN 1.513 dong)
    "t_md_purchase_order",
    # MHM-P2b1: bang nut / canh cay KG moi (core_98 JOIN (id, nha may) qua _kg_cay_canh_sql). Lap -> nhan doi canh cay.
    # Backup 23/10 (FAC01 / DJVN1): 0 lap ca bon bang. t_md_detail_time KHONG o day: khong vao KG (chu SP chot Q3=b
    # 24/10 — gio nghi la thuoc tinh cua ca), core khong JOIN bang nay.
    "t_md_stock", "t_md_zone", "t_md_work_form", "t_md_shift_info",
)
CATALOG_UNIQUE = mhm.khoa_cac_bang(MO_HINH_MIEN, CATALOG_KHAI)
# B38e: bang ma moi JOIN core deu loc dong chet -> dong chet trung (id, nha may) voi dong song khong nhan dong nao, nen
# kiem khoa lap cung phai bo qua dong chet (neu khong --check SAI oan). Dung dung dieu kien cua JOIN (`<>`: i_state NULL
# cung bi loai). Dict rieng, khong them cot vao CATALOG_UNIQUE vi nhieu cho unpack `t, _i, _f`. Bang moi vao day thi
# moi `JOIN public.<bang>` phai co dieu kien nay (tests/test_build_core_b39b_tester.py D10/D11 so so dong moi bang
# mes_core khi co ban chep dong chet doi ma — D10/D11 bat 10/10 cho doc t_md_uom).
CATALOG_ROW_FILTER = {"t_md_uom": STATE_LIVE}


def _check_catalog_unique(db: str, factory: str, stats) -> list:
    """B38d(2): SAI khi mot bang CATALOG_UNIQUE co (id, nha may) lap — kem ten bang va vai khoa. Mot truy van UNION ALL
    cho ca danh sach. id / nha may NULL khong tinh: JOIN `=` khong bao gio khop NULL nen khong nhan dong. Bang khong co
    trong DB raw thi WARNING (thieu bang da lam core hong o cho khac), khong chan. stats catalog_dup = {bang: (khoa lap,
    dong thua)}."""
    try:
        have = set(_psql("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' AND "
                         "table_name IN (%s)" % _lits(t for t, _i, _f in CATALOG_UNIQUE), db))
    except CoreError as e:
        return ["danh muc raw: khong kiem duoc khoa (id, nha may) (%s)" % str(e)[-200:]]
    miss = [t for t, _i, _f in CATALOG_UNIQUE if t not in have]
    if miss:
        log.warning("  %s: danh muc raw khong co bang %s — bo qua kiem khoa lap", factory, ", ".join(miss))
    parts = []
    for t, i, f in CATALOG_UNIQUE:
        if t not in have:
            continue
        key = "%s::text" % i if f is None else "%s::text || '/' || %s::text" % (i, f)
        nn = "%s IS NOT NULL" % i if f is None else "%s IS NOT NULL AND %s IS NOT NULL" % (i, f)
        if t in CATALOG_ROW_FILTER:
            nn += " AND (%s)" % CATALOG_ROW_FILTER[t]
        parts.append("SELECT %s AS t, %s AS k, count(*) AS n FROM public.%s WHERE %s GROUP BY %s HAVING count(*) > 1"
                     % (lr._lit(t), key, lr._q(t), nn, i if f is None else "%s, %s" % (i, f)))
    dup = {}
    if parts:
        try:
            rows = _psql("SELECT concat_ws('|', t, count(*), sum(n) - count(*), string_agg(k, ',' ORDER BY k) FILTER "
                         "(WHERE r <= %d)) FROM (SELECT d.*, row_number() OVER (PARTITION BY t ORDER BY k) AS r "
                         "FROM (%s) d) x GROUP BY t ORDER BY t" % (STOCK_KEY_SHOW, " UNION ALL ".join(parts)), db)
        except CoreError as e:
            return ["danh muc raw: khong kiem duoc khoa (id, nha may) (%s)" % str(e)[-200:]]
        for r in rows:
            t, n, extra, ex = r.split("|", 3)
            dup[t] = (int(n), int(extra), ex)
    log.info("  %s: danh muc raw %d bang, khoa (id, nha may) lap o %d bang", factory, len(have), len(dup))
    if stats is not None:
        stats["catalog_dup"] = {t: (n, extra) for t, (n, extra, _ex) in dup.items()}
    return ["danh muc raw %s: %d khoa (id, nha may) lap, %d dong thua — moi JOIN vao bang nay nhan dong (vd %s)"
            % (t, n, extra, ex) for t, (n, extra, ex) in sorted(dup.items())]


# B09a: kieu cot dim_period — lech thi EXCEPT / so sanh gio o _check_period se lam ca --check vang loi psql
PERIOD_TYPES = {
    "factory": ("text",), "closing_type": ("character varying", "text"), "month": ("character varying", "text"),
    "start_utc": ("timestamp without time zone",), "end_utc": ("timestamp without time zone",),
    "start_vn": ("timestamp without time zone",), "end_vn": ("timestamp without time zone",),
    "number_of_run": ("integer",), "src_id": ("bigint",),
}


def _period_keys_sql(factory: str) -> str:
    """Tinh lai TUNG dong dim_period tu raw, DOC LAP voi core_12 va PERIOD_FILTER / period_filter: DONE / DELETED viet
    bang IN / NOT IN trong CTE MATERIALIZED, moc go-live viet tay (coalesce thay IS NULL OR), gio VN bang AT TIME ZONE
    (core cong 7 gio). Loai ky noi danh muc theo (id, nha may) — khong loc id. EXCEPT ALL hai chieu tren moi cot."""
    d = go_live_date(factory)
    cut = ("WHERE NOT coalesce(r.mo ~ %s AND r.mo < %s, false)" % (lr._lit(MONTH_RX), lr._lit(d[:7]))) if d else ""
    vn = "AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Ho_Chi_Minh'"
    return (
        "WITH r AS MATERIALIZED (SELECT period_closing_id AS id, month AS mo, start_time AS s, process_time AS e, "
        "number_of_run AS n, i_period_closing_item_id AS it, i_period_closing_item_factory_code AS itf "
        "FROM public.t_period_closing WHERE status IN ('DONE') AND i_state NOT IN ('DELETED') "
        "AND i_factory_code = {f}), "
        "md AS MATERIALIZED (SELECT i_period_closing_item_id AS it, i_factory_code AS itf, i_type AS ty "
        "FROM public.t_md_period_closing), "
        "k AS (SELECT {f}::text AS f, md.ty, r.mo, r.s AS su, r.e AS eu, (r.s {vn}) AS sv, (r.e {vn}) AS ev, r.n, r.id "
        "FROM r LEFT JOIN md ON md.it = r.it AND md.itf = r.itf {cut}), "
        "c AS (SELECT factory AS f, closing_type AS ty, month AS mo, start_utc AS su, end_utc AS eu, start_vn AS sv, "
        "end_vn AS ev, number_of_run AS n, src_id AS id FROM {s}.{t}), "
        "a AS (SELECT * FROM c EXCEPT ALL SELECT * FROM k), b AS (SELECT * FROM k EXCEPT ALL SELECT * FROM c) "
        "SELECT 'n|' || (SELECT count(*) FROM a) || '|' || (SELECT count(*) FROM b) || '|' || (SELECT count(*) FROM c) "
        "|| '|' || (SELECT count(*) FROM k) "
        "UNION ALL (SELECT 'a|' || concat_ws(':', {cols}) FROM a ORDER BY 1 LIMIT {lim}) "
        "UNION ALL (SELECT 'b|' || concat_ws(':', {cols}) FROM b ORDER BY 1 LIMIT {lim})"
        .format(f=lr._lit(factory), vn=vn, cut=cut, s=SCHEMA, t=PERIOD_TABLE, lim=STOCK_KEY_SHOW,
                cols=_show_cols("id, ty, mo, su, eu, sv, ev, n")))


def _check_period(db: str, factory: str, stats) -> list:
    """dim_period (B09a). SAI: lech phep tinh lai doc lap (EXCEPT hai chieu), trung (nha may, loai, thang), thang sai
    MONTH_RX, ranh gioi thieu / start >= end, ky khong noi duoc loai. Chi log: ky khong lien nhau (gio dong ky truoc !=
    gio mo ky sau, hoac thieu thang) — tru MATERIAL — va so ky bi moc go-live cat (so MES, khong phai loi kho).
    Chu SP 30/09: INVENTORY la can cu mo/dong ky; MATERIAL = Actual Costing chay doc lap bat ky luc nao trong thang ->
    chong ky la binh thuong, khong do dut ky."""
    errs = []
    t = PERIOD_TABLE
    types = dict(r.split("|", 1) for r in _psql(
        "SELECT column_name || '|' || data_type FROM information_schema.columns WHERE table_schema = %s "
        "AND table_name = %s" % (lr._lit(SCHEMA), lr._lit(t)), db))
    bad = ["%s.%s kieu %s, can %s" % (t, c, types.get(c, "<khong co cot>"), "|".join(ok))
           for c, ok in sorted(PERIOD_TYPES.items()) if types.get(c) not in ok]
    if bad:
        return bad
    rows = _psql(_period_keys_sql(factory), db)
    head = rows[0].split("|")
    n_core, n_raw, rows_core, rows_raw = (int(x) for x in head[1:5])
    only_core = [x[2:] for x in rows[1:] if x.startswith("a|")]
    only_raw = [x[2:] for x in rows[1:] if x.startswith("b|")]
    log.info("  %s.%s %d ky / tinh lai tu raw %d ky", SCHEMA, t, rows_core, rows_raw)
    if n_core or n_raw:
        errs.append("%s lech phep tinh lai doc lap (src_id:closing_type:month:start_utc:end_utc:start_vn:end_vn:"
                    "number_of_run): %d dong chi co o core%s; %d dong chi co o raw%s"
                    % (t, n_core, " (%s)" % ", ".join(only_core) if only_core else "", n_raw,
                       " (%s)" % ", ".join(only_raw) if only_raw else ""))
    dup = _psql("SELECT coalesce(closing_type, '<NULL>') || ':' || coalesce(month, '<NULL>') || ' x' || count(*) "
                "FROM %s.%s GROUP BY factory, closing_type, month HAVING count(*) > 1 ORDER BY 1" % (SCHEMA, t), db)
    if dup:
        errs.append("%s trung (factory, closing_type, month): %d nhom (%s)" % (t, len(dup), _few(dup)))
    rx = lr._lit(MONTH_RX)
    r = _psql("SELECT coalesce(string_agg(src_id::text, ',' ORDER BY src_id) FILTER (WHERE month IS NULL "
              "OR month !~ {rx}), '') || '|' || coalesce(string_agg(src_id::text, ',' ORDER BY src_id) FILTER (WHERE "
              "start_utc IS NULL OR end_utc IS NULL OR start_utc >= end_utc), '') || '|' || coalesce(string_agg("
              "src_id::text, ',' ORDER BY src_id) FILTER (WHERE closing_type IS NULL), '') FROM {s}.{t}"
              .format(rx=rx, s=SCHEMA, t=t), db)[0].split("|")
    bad_month, bad_range, no_type = ([x for x in v.split(",") if x] for v in r)
    if bad_month:
        errs.append("%s %d ky month sai dang YYYY-MM (src_id %s)" % (t, len(bad_month), _few(bad_month)))
    if bad_range:
        errs.append("%s %d ky thieu ranh gioi hoac start_utc >= end_utc (src_id %s)" % (t, len(bad_range),
                                                                                         _few(bad_range)))
    if no_type:
        errs.append("%s %d ky khong noi duoc loai ky t_md_period_closing (src_id %s)" % (t, len(no_type),
                                                                                         _few(no_type)))
    by_type = {}
    for x in _psql("SELECT coalesce(closing_type, '<NULL>') || '|' || count(*) || '|' || coalesce(min(month), '') "
                   "|| '|' || coalesce(max(month), '') FROM %s.%s GROUP BY closing_type ORDER BY 1" % (SCHEMA, t), db):
        ty, n, lo, hi = x.split("|")
        by_type[ty] = (int(n), lo, hi)
        log.info("  %s %s: %s ky (%s .. %s)", t, ty, n, lo, hi)
    # Ky khong lien nhau: so MES (vd bo mot thang, dong lai giua chung) -> chi log. Chi xet thang dung dang (thang rac
    # da SAI o tren). MATERIAL (Actual Costing) chay bat ky luc nao -> chong ky la binh thuong, khong xet (chu SP 30/09).
    gaps = _psql("WITH o AS (SELECT closing_type AS ty, month AS mo, start_utc AS su, lag(end_utc) OVER w AS pe, "
                 "lag(month) OVER w AS pm FROM {s}.{t} WHERE month ~ {rx} "
                 "AND closing_type IS DISTINCT FROM 'MATERIAL' "
                 "WINDOW w AS (PARTITION BY factory, closing_type ORDER BY month)) "
                 "SELECT coalesce(ty, '<NULL>') || ':' || pm || '->' || mo FROM o WHERE pm IS NOT NULL AND "
                 "(pe IS DISTINCT FROM su OR to_char(to_date(pm, 'YYYY-MM') + interval '1 month', 'YYYY-MM') <> mo) "
                 "ORDER BY 1".format(s=SCHEMA, t=t, rx=rx), db)
    if gaps:
        log.warning("  %s %d cho ky khong lien nhau (so MES, giu nguyen): %s", t, len(gaps), _few(gaps))
    cut = {}
    d = go_live_date(factory)
    if d:
        for x in _psql("SELECT month || '|' || count(*) FROM public.t_period_closing WHERE status IN ('DONE') "
                       "AND i_state NOT IN ('DELETED') AND i_factory_code = %s AND month ~ %s AND month < %s "
                       "GROUP BY month ORDER BY month" % (lr._lit(factory), rx, lr._lit(d[:7])), db):
            mo, n = x.split("|")
            cut[mo] = int(n)
        if cut:
            log.info("  %s moc go-live %s cat %d dong ky (%s)", t, d[:7], sum(cut.values()),
                     ", ".join("%s: %d" % kv for kv in sorted(cut.items())))
    if stats is not None:
        stats.update(period_rows=rows_core, period_key_diff=(n_core, n_raw), period_by_type=by_type,
                     period_dup=len(dup), period_bad_month=len(bad_month), period_bad_range=len(bad_range),
                     period_no_type=len(no_type), period_gaps=gaps, period_before_go_live=cut)
    return errs


def check_db(db: str, factory: str, stats=None) -> list:
    """Danh sach loi cua mes_core trong `db` (rong = dat); `stats` xem _check_db_all. B05r: moi cau SQL cua `db` di
    chung mot phien psql (CHECK_ONE_SESSION) thay vi ~220 tien trinh `docker exec psql`."""
    with _check_session(db):
        return _check_db_all(db, factory, stats)


def _check_db_all(db: str, factory: str, stats=None) -> list:
    """Danh sach loi cua mes_core trong `db` (rong = dat). `stats` (dict) nhan so lieu phu, vd
    orphan_process = so process bi loai khoi dim_org vi khong noi duoc line, po_match = (khop, tong),
    scan_shift_defaulted = so luot quet phai lay ca mac dinh, defect_by_level = {level: (dong, sum qty)},
    defect_qty_nonpositive = so dong loi co qty <= 0, loss_by_scope = {scope: dong},
    loss_minutes_by_scope = {scope: so phut cua dong hop le} (rieng tung scope, khong co tong chung),
    loss_invalid = {invalid_reason: dong}, loss_shift_defaulted = so lan dung phai gom ve ca 1,
    loss_cause = (co nguyen nhan, tong), loss_minutes = (am, bang 0, dai hon mot ngay, lech hieu hai moc),
    loss_overlap = so lan dung chong lan tren cung mot may, calendar_* (so doan, is_valid=false theo ly
    do, doan mo coi line, (am, qua 24 gio), line x ngay co lich, do phu line x ngay co san luong),
    inspection_* (theo qc_result, ng_qty > qty, thieu ngay kiem; B03f2b-2: theo inspect_kind, theo material_source,
    (chi o core, chi o raw) cua phep tinh lai doc lap, {move_type: (dong, co NCC)}, nhap mua thieu NCC, (lan kiem ke
    hoach co nhan nhap, khac vat tu, khac NCC)), stock_by_scope = {scope: (dong core,
    sum src_rows, dong raw)}, stock_latest = {scope: 'YYYY-MM'}, stock_nonpositive = {scope: (am, 0)},
    stock_unit_empty = {scope: dong core don vi rong}, stock_unit_filled_rows / stock_unit_empty_rows =
    {scope: dong raw da suy duoc don vi / van rong}, stock_unit_odd = {scope: {don vi la: dong raw}},
    stock_dup = {scope: (nhom trung y het, dong thua, closing_qty thua)}, stock_before_go_live =
    {scope: {thang: dong raw bi moc go-live loai}}, stock_label_dup = {scope: (nhan trung, dong bo, nhan trung
    khac noi dung)}, stock_supplier_dup = (nhom trung khoa gia cong, dong bo, nhom khac so luong),
    fact_before_go_live = {'fact/bang raw': {thang: dong raw bi moc go-live loai}} (chi nha may co moc),
    fact_after_go_live_bad = {fact: dong core ngay truoc moc}, po_kept_by_scan = so PO ke hoach truoc moc
    duoc giu vi co quet tu moc, po_plan_null_kept = so PO ke hoach NULL di qua moc, stock_key_diff = (nhom chi
    co o core, nhom chi co o phep tinh lai doc lap tu raw), move_* (B03e2a: dong theo kind, nhan nhap trung
    (nhan, dong bo, khac noi dung), (chi o core, chi o raw) cua phep tinh lai doc lap, {kind: {thang ghi: (thieu
    ngay, thieu so luong)}}, qty <= 0 theo kind, ma loai phieu la, xuat y het cach < 2 giay, (nhan xuat vuot nhap,
    nhan co xuat khong co nhap), move_label_diff (B03e3c: {kind: (dong vat tu theo nhan != theo ke hoach, dong khong
    di duoc duong nhan)})), onhand_* (B03e3: (dong core, dong raw), {stock_status: (dong, tong ton)}, (chi o core,
    chi o raw) cua phep tinh lai doc lap, (nhan trung, dong bo), {operation_type: (dong lech gr-gi-ton, tong lech)},
    {nguon vat tu: dong}, (dong thieu vat tu, con ton, tong ton), (dong khong nhan, con ton, tong ton), (nhap truoc
    moc, con ton, tong ton), so voi fact_stock_move, onhand_label_miss (B03e3c) = {ly do hong duong nhan: (dong, con
    ton, tong ton)}), ua_* (B03f2a: {thang: dong} core / raw, (chi o core, chi o raw) cua phep tinh lai doc lap, dong
    date khac ngay VN cua start_time, dong ms lech end - start, so nguoi dung, dong khong page_id), pm_* (B03f2b:
    (chi o core, chi o raw) cua phep tinh lai doc lap, (phieu khong ra bang noi, may khong co trong danh muc), date
    NULL, done, khong ra lich, plan_date sai dang, ngay sau anh chup, (pm_no trung, dong thua), (giong het, dong thua)),
    wf_* (B27c: so dong line x ngay, (sum src_rows, dong raw qua bo loc), sum headcount, (chi o core, chi o raw) cua phep
    tinh lai doc lap, dong line_code NULL, (luot quet co nguoi truc, tong luot quet), (sum qty co nguoi truc, tong qty)
    — hai so do phu la chuoi numeric), claim_* (B03o: {source: phieu} core / raw, (chi o core, chi o raw) cua phep tinh
    lai doc lap, dong co sai, dong truoc moc go-live (giu), {source: (sum ng_qty, date NULL)}, {cot chu: (dai qua nguong,
    lo so may/email)}, (o chu raw bi cat, dai nhat), {source: (ngay khieu nai sai dang, ngay mo/han/dong sai dang)},
    (claim_no dung lai, dong thua))."""
    errs = []
    have = set(_psql("SELECT table_name FROM information_schema.tables WHERE table_schema=%s"
                     % lr._lit(SCHEMA), db))
    missing = [t for t in ALL_TABLES if t not in have]
    if missing:
        errs.append("thieu bang %s.%s" % (SCHEMA, ", ".join(missing)))
    rows = _psql("SELECT table_name || '.' || column_name || '|' || data_type FROM information_schema.columns "
                 "WHERE table_schema=%s" % lr._lit(SCHEMA), db)
    types = dict(r.split("|", 1) for r in rows)
    # Ten cot so sau strip().lower(): cot tao bang ngoac kep ("Currency", "currency ") van la cot cam
    bad_cols = []
    for c in types:
        tbl, _, col = c.partition(".")
        name = col.strip().lower()
        if forbidden_column(tbl, name):
            bad_cols.append(c)
    bad_cols.sort()
    if bad_cols:
        errs.append("cot cam: %s" % ", ".join(bad_cols))
    # bad_type (theo bang) giu nguyen cho moi phep kiem cu; bad_col (bang.cot) — B40h: phep cong nguoc canh ve fact chi
    # bo khi cot lech kieu THAT SU nam trong khoa / dieu kien cua rel do (cot khac cua cung bang khong lam hong EXCEPT)
    bad_type, bad_col = set(), set()
    for c, ok_types in sorted(EXPECTED_TYPES.items()):
        if c.split(".", 1)[0] not in have:
            continue
        if types.get(c) not in ok_types:
            bad_type.add(c.split(".", 1)[0])
            bad_col.add(c)
            errs.append("%s kieu %s, can %s" % (c, types.get(c, "<khong co cot>"), "|".join(sorted(ok_types))))
    if _psql("SELECT 1 FROM pg_namespace WHERE nspname=%s" % lr._lit(SCHEMA_NEW), db):
        errs.append("con sot %s" % SCHEMA_NEW)
    errs.extend(_check_core_objects(db))
    errs.extend(_check_reader(db))

    for t in ALL_TABLES:
        if t not in have:
            continue
        other = _psql("SELECT count(*) FROM %s.%s WHERE factory IS DISTINCT FROM %s"
                      % (SCHEMA, lr._q(t), lr._lit(factory)), db)
        if int(other[0]):
            errs.append("%s co %s dong factory khac %s" % (t, other[0], factory))
    for t, (src, _id) in DIM_SOURCE.items():
        if t not in have:
            continue
        n_dim = int(_psql("SELECT count(*) FROM %s.%s" % (SCHEMA, lr._q(t)), db)[0])
        n_raw = int(_psql("SELECT count(*) FROM public.%s" % lr._q(src), db)[0])
        log.info("  %s.%s %d dong / public.%s %d dong", SCHEMA, t, n_dim, src, n_raw)
        if n_dim != n_raw:
            errs.append("%s %d dong != %s %d dong" % (t, n_dim, src, n_raw))
    if "dim_org" in have:
        # count(DISTINCT bo ba): bat ca dong lap khong co workstation (line khong process nhan doi vi
        # part trung, process trung khong workstation) — dem theo workstation_id se bo sot
        r = _psql("SELECT count(*), count(DISTINCT (line_id, process_id, workstation_id)), count(DISTINCT line_id), "
                  "count(DISTINCT process_id), count(workstation_id), count(DISTINCT workstation_id) "
                  "FROM %s.dim_org" % SCHEMA, db)[0].split("|")
        n_rows, n_uniq, n_line, n_proc, n_ws, n_ws_d = (int(x) for x in r)
        raw_line = int(_psql("SELECT count(DISTINCT line_id) FROM public.t_md_line", db)[0])
        raw_ws = int(_psql("SELECT count(DISTINCT workstation_id) FROM public.t_md_work_station", db)[0])
        # Process chi vao dim_org khi noi duoc line (cung khoa noi voi core_10_dim.sql)
        r = _psql("SELECT count(DISTINCT p.process_id) FILTER (WHERE l.line_id IS NOT NULL), "
                  "count(DISTINCT p.process_id) FILTER (WHERE l.line_id IS NULL) FROM public.t_md_process p "
                  "LEFT JOIN public.t_md_line l ON l.line_id = p.line_id AND l.i_factory_code = p.line_i_factory_code",
                  db)[0].split("|")
        raw_proc, orphan = int(r[0]), int(r[1])
        if stats is not None:
            stats.update(dim_org_rows=n_rows, orphan_process=orphan)
        log.info("  %s.dim_org %d dong, %d line (raw %d), %d process (raw noi duoc line %d), "
                 "%d workstation (raw %d)", SCHEMA, n_rows, n_line, raw_line, n_proc, raw_proc, n_ws_d, raw_ws)
        if orphan:
            # Khong phai loi (vd DJVN: 1 process DELETED tro line nha may khac) nhung phai hien ra
            log.warning("  dim_org loai %d process mo coi (khong noi duoc t_md_line)", orphan)
        if n_rows != n_uniq:
            errs.append("dim_org nhan dong (%d dong / %d bo line-process-workstation)" % (n_rows, n_uniq))
        if n_line != raw_line:
            errs.append("dim_org %d line != t_md_line %d" % (n_line, raw_line))
        if n_proc != raw_proc:
            errs.append("dim_org %d process != %d process noi duoc line" % (n_proc, raw_proc))
        if n_ws != n_ws_d:
            errs.append("dim_org lap workstation (%d dong / %d id)" % (n_ws, n_ws_d))
        if n_ws_d != raw_ws:
            errs.append("dim_org %d workstation != t_md_work_station %d" % (n_ws_d, raw_ws))
    errs.extend(_check_catalog_unique(db, factory, stats))
    if PERIOD_TABLE in have:
        errs.extend(_check_period(db, factory, stats))
    errs.extend(_check_facts(db, have, bad_type, stats, factory))
    # Thieu mot trong hai bang da la loi "thieu bang" o tren; kieu lech thi EXCEPT bigint/text se lam ca --check vang
    if set(KG_TABLES) <= have and not set(KG_TABLES) & bad_type:
        errs.extend(_check_kg(db, stats, factory, bad_type, bad_col))
    # B10b-1a: lop thuc the can CA kg_node (dau po / material cua canh tro sang) — thieu bang da la loi o tren
    if set(KG_TT_TABLES) <= have and KG_NODE_TABLE in have:
        errs.extend(_check_kg_tt(db, stats, factory, types))
    return errs


def _check_facts(db: str, have: set, bad_type: set, stats, factory: str = "") -> list:
    """Dem/NULL chay tren moi bang fact co mat; so khop PO chi khi kieu cot dung (qty text thi sum() loi)."""
    errs = []
    for t, (src, alias) in FACT_SOURCE.items():
        if t not in have:
            continue
        # Dung bo loc cua lan dung (co moc go-live theo nha may)
        cond = fact_filter(t, factory)
        n_fact = int(_psql("SELECT count(*) FROM %s.%s" % (SCHEMA, lr._q(t)), db)[0])
        n_raw = int(_psql("SELECT count(*) FROM public.%s %s%s"
                          % (lr._q(src), alias, " WHERE " + cond if cond else ""), db)[0])
        log.info("  %s.%s %d dong / public.%s %d dong%s", SCHEMA, t, n_fact, src, n_raw,
                 " (loc: %s)" % cond if cond else "")
        if n_fact != n_raw:
            errs.append("%s %d dong != %s %d dong theo dieu kien loc" % (t, n_fact, src, n_raw))
    # B09d4b: kho cu chua dung lai thieu cot moi (vd facts_daily_po.tact_sum) -> bao thieu cot, khong de psql vang loi
    # ca --check. Cot co trong EXPECTED_TYPES da duoc bao "<khong co cot>" o tren. Mot cau cho moi bang.
    cot = set(_psql("SELECT table_name || '.' || column_name FROM information_schema.columns WHERE table_schema = %s"
                    % lr._lit(SCHEMA), db))
    for t, cols in FACT_NOT_NULL.items():
        if t not in have:
            continue
        gone = [c for c in cols if "%s.%s" % (t, c) not in cot]
        errs.extend("%s thieu cot %s" % (t, c) for c in gone if "%s.%s" % (t, c) not in EXPECTED_TYPES)
        cols = tuple(c for c in cols if c not in gone)
        if not cols:
            continue
        r = _psql("SELECT %s FROM %s.%s" % (", ".join("count(*) FILTER (WHERE %s IS NULL)" % lr._q(c) for c in cols),
                                            SCHEMA, lr._q(t)), db)[0].split("|")
        for c, n in zip(cols, r):
            if int(n):
                errs.append("%s.%s NULL %s dong" % (t, c, n))
    if "fact_production_order" in have:
        # po_id la khoa cua moi cau hoi PO: trung thi sum(plan_qty) gap doi ma dem dong van khop raw
        r = _psql("SELECT count(*) - count(DISTINCT po_id) FROM %s.fact_production_order" % SCHEMA, db)[0]
        if int(r):
            errs.append("fact_production_order trung po_id: %s dong thua" % r)
        # PO khong noi duoc line/model: raw that TMS 3/0 — khong phai loi cua kho nhung cau hoi
        # "lenh nay chay line nao" se tra rong, phai biet co bao nhieu dong nhu vay
        r = _psql("SELECT count(*) FILTER (WHERE line_code IS NULL), count(*) FILTER (WHERE model_code IS NULL) "
                  "FROM %s.fact_production_order" % SCHEMA, db)[0].split("|")
        if stats is not None:
            stats["po_line_null"], stats["po_model_null"] = int(r[0]), int(r[1])
        if int(r[0]) or int(r[1]):
            log.warning("  fact_production_order %s dong line_code NULL, %s dong model_code NULL", r[0], r[1])
    for t, key in (("fact_production_scan", "scan_po_orphan"), (DEFECT_TABLE, "defect_po_orphan")):
        if t not in have or "fact_production_order" not in have:
            continue
        errs.extend(_check_po_link(db, t, key, stats))
    if "fact_production_order" in have and "fact_production_order" not in bad_type:
        errs.extend(_check_po_defect(db, stats, factory))
    if "fact_production_scan" in have:
        n_def = int(_psql("SELECT count(*) FROM %s.fact_production_scan WHERE shift_defaulted" % SCHEMA, db)[0])
        if stats is not None:
            stats["scan_shift_defaulted"] = n_def
        if n_def:
            # Khong phai loi: TMS that ~44% luot quet khong ghi ca -> da gan ca dau tien (core_20)
            log.warning("  fact_production_scan %d luot quet lay ca mac dinh", n_def)
        errs.extend(_check_scan_reflect(db, stats, factory))
    if "fact_production_scan" in have and "fact_production_scan" not in bad_type:
        # NaN/Infinity lam sum(qty) thanh NaN/Infinity -> loi. qty am co the la dieu chinh cua MES -> chi bao so.
        r = _psql("SELECT count(*) FILTER (WHERE qty = 'NaN' OR qty IN ('Infinity', '-Infinity')), "
                  "count(*) FILTER (WHERE qty < 0) FROM %s.fact_production_scan" % SCHEMA, db)[0].split("|")
        n_bad, n_neg = int(r[0]), int(r[1])
        if stats is not None:
            stats["scan_qty_negative"] = n_neg
        if n_bad:
            errs.append("fact_production_scan.qty NaN/Infinity %d dong" % n_bad)
        if n_neg:
            log.warning("  fact_production_scan %d luot quet qty am", n_neg)
    errs.extend(_check_go_live(db, factory, have, bad_type, stats))
    if DEFECT_TABLE in have:
        errs.extend(_check_defect(db, bad_type, stats, factory))
    if SERIAL_DEFECT_TABLE in have:
        errs.extend(_check_serial_defect(db, bad_type, stats, factory))
    if LOSS_TABLE in have:
        errs.extend(_check_loss(db, bad_type, stats))
    if CAL_TABLE in have:
        errs.extend(_check_calendar(db, have, bad_type, stats, factory))
    if LINE_MIN_TABLE in have:
        errs.extend(_check_line_minutes(db, have, bad_type, stats, factory))
    if INSP_TABLE in have:
        errs.extend(_check_inspection(db, bad_type, stats, factory))
    if STOCK_TABLE in have:
        errs.extend(_check_stock(db, bad_type, stats, factory))
    # Can ca ky (dim_period) lan ton (fact_stock_month); thieu bang da la loi "thieu bang", kieu cot sai da SAI o tren
    # (doc so tu cot text/double se so nham)
    if {STOCK_PERIOD_TABLE, STOCK_TABLE, PERIOD_TABLE} <= have and not {STOCK_PERIOD_TABLE, STOCK_TABLE} & bad_type:
        errs.extend(_check_stock_period(db, stats, factory))
    if MOVE_TABLE in have:
        errs.extend(_check_move(db, bad_type, stats, factory))
    if ONHAND_TABLE in have:
        errs.extend(_check_onhand(db, have, bad_type, stats, factory))
    if UA_TABLE in have:
        errs.extend(_check_user_action(db, bad_type, stats, factory))
    if PM_TABLE in have:
        errs.extend(_check_maintenance(db, bad_type, stats, factory))
    if WF_TABLE in have:
        errs.extend(_check_workforce(db, have, bad_type, stats, factory))
    if SW_TABLE in have:
        errs.extend(_check_shift_workforce(db, have, bad_type, stats, factory))
    if CLAIM_TABLE in have:
        errs.extend(_check_claim(db, bad_type, stats, factory))
    if SV_TABLE in have:
        errs.extend(_check_serial_verif(db, bad_type, stats, factory))
    errs.extend(_check_facts_daily(db, have, bad_type, stats, factory))
    if {"fact_production_scan", "fact_production_order"} <= have and not bad_type:
        # sum(qty) scan theo PO so voi actual_qty cua PO da hoan thanh, trong nam cua ngay scan moi nhat
        # (PO TMS 2022-2023 khong co scan; plan_date rac nam sau khong duoc keo moc di).
        # Chi ghi log: lech nho la chuyen cua MES, khong phai cua kho.
        r = _psql("WITH y AS (SELECT date_trunc('year', max(date))::date AS y0 FROM {s}.fact_production_scan), "
                  "po AS (SELECT o.po_id, o.actual_qty FROM {s}.fact_production_order o CROSS JOIN y "
                  "WHERE o.status = {st} AND o.plan_date >= y.y0 AND o.plan_date < y.y0 + interval '1 year'), "
                  "sc AS (SELECT po_id, sum(qty) AS q FROM {s}.fact_production_scan GROUP BY po_id) "
                  "SELECT count(*), count(*) FILTER (WHERE abs(coalesce(sc.q, 0) - coalesce(po.actual_qty, 0)) < 0.5) "
                  "FROM po LEFT JOIN sc ON sc.po_id = po.po_id"
                  .format(s=SCHEMA, st=lr._lit(PO_DONE_STATUS)), db)[0].split("|")
        total, match = int(r[0]), int(r[1])
        if stats is not None:
            stats["po_match"] = (match, total)
        pct = 100.0 * match / total if total else 100.0
        log.log(logging.INFO if pct >= 99 else logging.WARNING,
                "  PO %s nam moi nhat: sum(qty) scan khop actual_qty %d/%d (%.1f%%)", PO_DONE_STATUS, match, total, pct)
    return errs


def _po_defect_raw_sql(factory: str) -> str:
    """B31b: (po_id, so loi) tinh lai DOC LAP tu raw — khong doc fact_defect, khong doc core_35. Tap PO = raw qua
    CUNG fact_filter cua PO (co moc go-live); loi = t_process_defect qua fact_filter cua fact_defect, MANUAL, khoa
    ngoai tro dung nha may; qty moi loi = so nhan serial khac nhau (+ dong khong nhan), khong thi sum defect_qty
    cua dong model, khong co ca hai = 1 (luat cua core_30, viet lai o day). PO khong co loi = 0.
    Gom bang con bang GROUP BY truoc khi noi (hash join), khong EXISTS tuong quan tren raw khong index."""
    return ("WITH sp AS (SELECT process_defect_id, i_factory_code, "
            "count(DISTINCT label_id) + count(*) FILTER (WHERE label_id IS NULL) AS n "
            "FROM public.t_serial_process_defect GROUP BY process_defect_id, i_factory_code), "
            "mo AS (SELECT process_defect_id, i_factory_code, sum(defect_qty) AS q "
            "FROM public.t_model_process_defect GROUP BY process_defect_id, i_factory_code), "
            "dq AS (SELECT d.i_prod_order_plan_id AS po_id, sum(CASE WHEN sp.process_defect_id IS NOT NULL "
            "THEN sp.n::numeric WHEN mo.process_defect_id IS NOT NULL THEN mo.q::numeric ELSE 1::numeric END) AS q "
            "FROM public.t_process_defect d "
            "LEFT JOIN sp ON sp.process_defect_id = d.process_defect_id AND sp.i_factory_code = d.i_factory_code "
            "LEFT JOIN mo ON mo.process_defect_id = d.process_defect_id AND mo.i_factory_code = d.i_factory_code "
            "WHERE {df} AND d.input_type = 'MANUAL' AND d.i_prod_order_plan_id IS NOT NULL "
            "AND d.i_prod_order_plan_factory_code = {f} GROUP BY d.i_prod_order_plan_id), "
            "po AS (SELECT DISTINCT o.i_prod_order_id AS po_id FROM public.t_md_production_order o WHERE {pf}) "
            "SELECT po.po_id, round(coalesce(dq.q, 0), 6) AS q FROM po LEFT JOIN dq ON dq.po_id = po.po_id"
            .format(df=fact_filter(DEFECT_TABLE, factory), pf=fact_filter("fact_production_order", factory),
                    f=lr._lit(factory)))


def _check_po_defect(db: str, stats, factory: str) -> list:
    """B31b: defect_qty cua tung PO = tong loi MANUAL tinh lai doc lap tu raw, so HAI chieu (po_id, so loi lam tron
    6 so) bang EXCEPT: thua o core lan thieu o core deu SAI. mes_defect_qty (so MES ghi tren lenh) khac so kho chi
    CANH BAO — do la chuyen cua MES, kho co y khong dung so do."""
    errs = []
    raw = _po_defect_raw_sql(factory)
    core = "SELECT po_id, round(defect_qty, 6) AS q FROM %s.fact_production_order" % SCHEMA
    r = _psql("WITH r AS (%s), c AS (%s) SELECT (SELECT count(*) FROM (SELECT * FROM c EXCEPT SELECT * FROM r) x) "
              "|| '|' || (SELECT count(*) FROM (SELECT * FROM r EXCEPT SELECT * FROM c) y)" % (raw, core), db)[0]
    only_core, only_raw = (int(x) for x in r.split("|"))
    if only_core or only_raw:
        # trim_scale: round(.., 6) in "22.000000", doc khong ra so
        few = _psql("WITH r AS (%s), c AS (%s) SELECT c.po_id || ' kho ' || coalesce(trim_scale(c.q)::text, 'NULL') "
                    "|| ' / raw ' || coalesce(trim_scale(r.q)::text, '-') FROM c LEFT JOIN r ON r.po_id = c.po_id "
                    "WHERE r.q IS DISTINCT FROM c.q ORDER BY c.po_id LIMIT 10" % (raw, core), db)
        errs.append("fact_production_order.defect_qty lech phep tinh lai tu raw (loi MANUAL theo PO): %d dong chi o "
                    "kho, %d dong chi o raw — vd %s" % (only_core, only_raw, "; ".join(few) or "-"))
    # mes_defect_qty NULL dem rieng: raw 20/09 NULL ca 3.292 PO TMS / 4.517 DJVN — gop vao "khac" thi canh bao
    # moi PO lech, nuot mat PO lech that khi MES bat dau ghi cot nay
    r = _psql("SELECT count(*) FILTER (WHERE mes_defect_qty IS NOT NULL AND mes_defect_qty IS DISTINCT FROM defect_qty) "
              "|| '|' || count(*) FILTER (WHERE mes_defect_qty IS NULL) || '|' || count(*) || '|' "
              "|| coalesce(sum(defect_qty), 0) || '|' || coalesce(sum(mes_defect_qty), 0) "
              "FROM %s.fact_production_order" % SCHEMA, db)[0].split("|")
    n_diff, n_null, n_po = int(r[0]), int(r[1]), int(r[2])
    if stats is not None:
        stats["po_defect_diff"] = (only_core, only_raw)
        stats["po_defect_mes_diff"] = n_diff
        stats["po_defect_mes_null"] = n_null
    log.info("  fact_production_order defect_qty (loi MANUAL) tong %s; mes_defect_qty (so MES) tong %s, NULL %d/%d PO",
             r[3], r[4], n_null, n_po)
    if n_diff:
        log.warning("  fact_production_order %d/%d PO co mes_defect_qty (so MES ghi tren lenh) khac defect_qty kho "
                    "tinh — chi canh bao", n_diff, n_po)
    return errs


def _check_po_link(db: str, table: str, key: str, stats) -> list:
    """Dong co po_id nhung khong noi duoc fact_production_order: PO bi DELETED (khong con vao kho) hoac
    khoa tro sang nha may khac. Dong do van la su kien that -> giu lai, chi dem; nhung neu KHONG dong
    nao noi duoc thi phep noi da gay han, do la loi."""
    errs = []
    r = _psql("SELECT count(*) FILTER (WHERE po_id IS NOT NULL), "
              "count(*) FILTER (WHERE po_id IS NOT NULL AND po_no IS NULL), "
              "count(*) FILTER (WHERE po_no IS NOT NULL AND model_code IS NULL) "
              "FROM %s.%s" % (SCHEMA, lr._q(table)), db)[0].split("|")
    n_po, n_orphan, n_model = (int(x) for x in r)
    if stats is not None:
        stats[key] = n_orphan
    if n_po and n_orphan == n_po:
        errs.append("%s: %d dong co po_id ma KHONG dong nao noi duoc fact_production_order" % (table, n_po))
    elif n_orphan:
        pct = 100.0 * n_orphan / n_po
        log.warning("  %s %d/%d dong (%.2f%%) tro toi PO khong co trong kho (PO bi xoa?)%s",
                    table, n_orphan, n_po, pct, " — BAT THUONG" if pct >= PO_ORPHAN_WARN_PCT else "")
    if n_model:
        log.warning("  %s %d dong noi duoc PO nhung PO khong ra model_code", table, n_model)
    return errs


def _check_go_live(db: str, factory: str, have: set, bad_type: set, stats) -> list:
    """Moc go-live cua fact su kien (B03x). Dem dong raw bi moc loai theo bang x thang (khong loi, nhung
    phai in ra de khong mat dau). Loi: con dong core co ngay truoc moc (fact co ngay), hoac PO ke hoach
    truoc moc ma trong core KHONG co luot quet nao tu moc (luat giu PO da hong). Khong co moc -> khong lam gi."""
    errs = []
    # B03o: bang chua khai bao luat moc (GO_LIVE_CUT / GO_LIVE_OWN) la SAI o MOI nha may — khong duoc lot am tham
    loose = [t for t in FACT_TABLES if (t in GO_LIVE_CUT) == (t in GO_LIVE_OWN)]
    if loose:
        errs.append("chua khai bao luat moc go-live (hoac khai bao hai lan) cho: %s" % ", ".join(loose))
    d = go_live_date(factory)
    if not d:
        return errs
    # Moi nguon raw mot nhanh UNION ALL, mot lenh psql: fact_defect tach theo bang raw
    # (fact, bang raw, menh de FROM, bieu thuc ngay, bo loc cu, phan moc)
    srcs = [(t, FACT_SOURCE[t][0], "public.%s %s" % (lr._q(FACT_SOURCE[t][0]), FACT_SOURCE[t][1]), FACT_DATE[t],
             _fact_base(t), _fact_go_live(t, factory)) for t in FACT_SOURCE if t in have]
    if DEFECT_TABLE in have:
        srcs += [(DEFECT_TABLE, s, "public.%s d" % lr._q(s), FACT_DATE[DEFECT_TABLE], _fact_base(DEFECT_TABLE),
                  _fact_go_live(DEFECT_TABLE, factory)) for s in DEFECT_SOURCE]
    if MOVE_TABLE in have:
        # B03e2a: nhap/xuat cat theo ngay nhap/xuat cua chinh dong; phan moc = go_live_cond tren cung bieu thuc
        # ma move_filter dung (khu nhan trung khong lien quan moc -> khong can o day). B03e2b: ngay nhap co the
        # lay tu sm -> FROM phai noi sm nhu lan dung, neu khong dong nhap ngay tu sm bi dem vao thang sai
        srcs += [(MOVE_TABLE, src, _move_from(kind, factory), dx, _move_base(kind), go_live_cond(factory, dx))
                 for kind, (src, _alias, _k, dx) in MOVE_SOURCE.items()]
    if WF_TABLE in have:
        # B27c: nguoi truc gom dong nen khong nam trong FACT_SOURCE, nhung moc cat theo ngay lam cua tung dong raw
        srcs.append((WF_TABLE, WF_SOURCE[0], "public.%s %s" % (lr._q(WF_SOURCE[0]), WF_SOURCE[1]), FACT_DATE[WF_TABLE],
                     _fact_base(WF_TABLE), _fact_go_live(WF_TABLE, factory)))
    before = {}
    if srcs:
        # base AND (moc) IS NOT TRUE, KHONG phai NOT (moc): moc dung thi khong bao gio NULL (ngay NULL -> true),
        # nhung neu bo loc moc hong kieu mat nhanh `x IS NULL OR` thi moc ra NULL o dong ngay NULL -> NOT(NULL)
        # cung NULL, dong vua bi build loai vua khong duoc dem o day, nhom '<NULL>' (cat thua) khong bao gio hien
        # -> mat am tham (tester B03z, ca z3b). IS NOT TRUE dem ca dong moc ra NULL.
        rows = _psql(" UNION ALL ".join(
            "SELECT %s || '|' || coalesce(to_char(%s, 'YYYY-MM'), '<NULL>') || '|' || count(*) FROM %s "
            "WHERE %s AND (%s) IS NOT TRUE GROUP BY to_char(%s, 'YYYY-MM')"
            % (lr._lit("%s/%s" % (t, src)), dx, frm, base, cond, dx)
            for t, src, frm, dx, base, cond in srcs), db)
        for row in rows:
            k, m, n = row.split("|")
            before.setdefault(k, {})[m] = int(n)
    for k, months in sorted(before.items()):
        log.info("  %s: bo %d dong raw truoc moc go-live %s (%s)", k, sum(months.values()), d,
                 ", ".join("%s %d dong" % kv for kv in sorted(months.items())))
        # Cat thua (B03z): build va dem o tren dung CHUNG bo loc -> bo loc moc hong (so sai ngay, sai cot,
        # ngay NULL bi loai) thi so dong van khop. Thang cua chinh dong bi loai thi khong duoc tu moc tro di.
        over = sorted((m, n) for m, n in months.items() if m == "<NULL>" or m >= d[:7])
        if over:
            errs.append("%s: moc go-live %s loai ca %d dong raw tu thang cua moc tro di hoac ngay NULL (%s)"
                        % (k, d, sum(n for _m, n in over), ", ".join("%s %d dong" % kv for kv in over)))
    # Phia core: fact co ngay khong duoc con dong truoc moc (ngay NULL da duoc NOT NULL/--check khac dem)
    late = {}
    for t in GO_LIVE_CUT:
        if t in have and t not in bad_type:
            n = int(_psql("SELECT count(*) FROM %s.%s WHERE date < DATE '%s'" % (SCHEMA, lr._q(t), d), db)[0])
            if n:
                late[t] = n
                errs.append("%s con %d dong ngay truoc moc go-live %s" % (t, n, d))
    # PO ke hoach truoc moc chi duoc giu vi co luot quet tu moc -> kiem lai tren core
    kept = None
    if {"fact_production_order", "fact_production_scan"} <= have and not bad_type:
        r = _psql("SELECT count(*), count(*) FILTER (WHERE NOT EXISTS (SELECT 1 FROM {s}.fact_production_scan sc "
                  "WHERE sc.po_id = o.po_id AND sc.date >= DATE '{d}')) FROM {s}.fact_production_order o "
                  "WHERE o.plan_date < DATE '{d}'".format(s=SCHEMA, d=d), db)[0].split("|")
        kept = int(r[0])
        if int(r[1]):
            errs.append("fact_production_order %s PO ke hoach truoc moc %s ma khong co luot quet tu moc" % (r[1], d))
        log.info("  fact_production_order giu %d PO ke hoach truoc moc %s vi co luot quet tu moc", kept, d)
    plan_null = None
    if "fact_production_order" in have and "fact_production_order" not in bad_type:
        errs.extend(_check_po_go_live(db, factory, d))
        # Ngay ke hoach NULL DI QUA moc (go_live_cond): dung, nhung phai biet so PO nhu vay — neu nhieu len
        # thi PO test cu (thang 03..05) co the dang lot vao DJVN ma khong ai thay
        plan_null = int(_psql("SELECT count(*) FROM %s.fact_production_order WHERE plan_date IS NULL" % SCHEMA, db)[0])
        if plan_null:
            log.warning("  fact_production_order %d PO ke hoach NULL di qua moc go-live %s (khong biet thang)",
                        plan_null, d)
    if stats is not None:
        stats.update(fact_before_go_live=before, fact_after_go_live_bad=late, po_kept_by_scan=kept,
                     po_plan_null_kept=plan_null)
    return errs


def _check_scan_reflect(db: str, stats, factory: str) -> list:
    """B08e2 (chu SP 30/09): kho chi tinh luot quet i_reflect = 'Y' nhu API. Kiem DOC LAP voi SCAN_FILTER (so dong
    fact = so dong raw qua CUNG SCAN_FILTER nen bo reflect khoi SCAN_FILTER thi hai ben van khop): noi thang fact vao
    raw theo scan_id, luot nao raw co reflect khac 'Y' (ke ca NULL) ma van nam trong fact la loi. Kem so luot / so san
    pham reflect != 'Y' da bi loai (qua cac loc con lai + moc go-live) de nguoi van hanh thay quy mo, chi ghi log."""
    errs = []
    r = _psql("SELECT count(*) || '|' || coalesce(string_agg(x.scan_id::text, ',' ORDER BY x.scan_id) "
              "FILTER (WHERE x.rn <= {n}), '') FROM (SELECT f.scan_id, row_number() OVER (ORDER BY f.scan_id) AS rn "
              "FROM {s}.fact_production_scan f JOIN public.t_production_scan r ON r.i_scan_id = f.scan_id "
              "WHERE r.i_reflect IS DISTINCT FROM 'Y') x"
              .format(s=SCHEMA, n=STOCK_KEY_SHOW), db)[0].split("|")
    if int(r[0]):
        errs.append("fact_production_scan con %s luot quet raw i_reflect khac 'Y' (API khong tra) — vd scan_id %s"
                    % (r[0], r[1]))
    # Chinh cac luot nay la dong bi loai -> duoc phep mang ngay rac (vong 2 B08e2: "rac-02" lam --check vo, job dem
    # dung). Chi ep ::date khi chuoi dung la ngay (CASE, _claim_date_ok); ngay NULL / rac van dem, nhu go_live_cond
    # cho ngay NULL di qua moc — so "da bo" khong duoc thieu am tham.
    d = go_live_date(factory)
    x = _psql("WITH r AS MATERIALIZED (SELECT i_scan_date AS sd, i_serial_qty AS q FROM public.t_production_scan "
              "WHERE final_yn IN ('Y') AND i_state NOT IN ('DELETED') AND i_cancel_time IS NULL "
              "AND i_reflect IS DISTINCT FROM 'Y'), "
              "v AS (SELECT q, CASE WHEN %s THEN btrim(sd)::date END AS dd FROM r) "
              "SELECT count(*) || '|' || coalesce(sum(q::numeric), 0) FROM v%s"
              % (_claim_date_ok("sd"), (" WHERE dd IS NULL OR dd >= DATE %s" % lr._lit(d)) if d else ""),
              db)[0].split("|")
    if stats is not None:
        stats["scan_reflect_dropped"], stats["scan_reflect_dropped_qty"] = int(x[0]), x[1]
    if int(x[0]):
        log.info("  fact_production_scan bo %s luot quet / %s san pham i_reflect khac 'Y' (loc nhu API)", x[0], x[1])
    return errs


def _check_po_go_live(db: str, factory: str, d: str) -> list:
    """Luat giu PO qua moc (phuong an B) tinh lai DOC LAP voi fact_filter (B03z): khong dung PO_FILTER /
    SCAN_FILTER / ANY(ARRAY) — dieu kien viet lai, PO co quet lay bang JOIN + DISTINCT — roi so TAP po_id voi
    core hai chieu. Sua tay core (xoa PO duoc giu vi co quet) hoac sua luat o fact_filter ma quen o day -> SAI.
    CTE MATERIALIZED: loc DELETED / quet khong cuoi TRUOC ::date — dong bi loai duoc phep mang ngay rac
    (Postgres khong hua thu tu AND trong mot WHERE). B08e2: reflect viet `IN ('Y')` (SCAN_FILTER viet `= 'Y'`) de
    bo reflect khoi SCAN_FILTER ma quen o day thi hai ben lech nhau va --check bat duoc."""
    r = _psql("WITH o AS MATERIALIZED (SELECT i_prod_order_id AS id, i_plan_date AS pd FROM public.t_md_production_order "
              "WHERE i_state NOT IN ('DELETED')), "
              "s AS MATERIALIZED (SELECT i_prod_order_id AS id, i_scan_date AS sd FROM public.t_production_scan "
              "WHERE final_yn = 'Y' AND i_state NOT IN ('DELETED') AND i_cancel_time IS NULL AND i_reflect IN ('Y') "
              "AND i_prod_order_factory_code = {f} AND i_prod_order_id IS NOT NULL), "
              "q AS (SELECT DISTINCT id FROM s WHERE sd::date >= DATE '{d}'), "
              "w AS (SELECT DISTINCT o.id FROM o LEFT JOIN q ON q.id = o.id "
              "WHERE o.pd IS NULL OR o.pd::date >= DATE '{d}' OR q.id IS NOT NULL), "
              "c AS (SELECT DISTINCT po_id AS id FROM {s}.fact_production_order), "
              "a AS (SELECT id FROM w EXCEPT SELECT id FROM c), b AS (SELECT id FROM c EXCEPT SELECT id FROM w) "
              "SELECT (SELECT count(*) FROM a) || '|' || (SELECT count(*) FROM b) || '|' "
              "|| coalesce((SELECT string_agg(coalesce(id::text, '<NULL>'), ',') FROM (SELECT id FROM a ORDER BY id LIMIT {n}) x), '') "
              "|| '|' || coalesce((SELECT string_agg(coalesce(id::text, '<NULL>'), ',') FROM (SELECT id FROM b ORDER BY id LIMIT {n}) x), '')"
              .format(f=lr._lit(factory), d=d, s=SCHEMA, n=STOCK_KEY_SHOW), db)[0].split("|")
    errs = []
    if int(r[0]):
        errs.append("fact_production_order thieu %s PO phai giu theo moc go-live %s (ke hoach tu moc / NULL / co luot "
                    "quet hop le tu moc) — vd po_id %s" % (r[0], d, r[2]))
    if int(r[1]):
        errs.append("fact_production_order thua %s PO ma moc go-live %s phai loai — vd po_id %s" % (r[1], d, r[3]))
    return errs


def _check_defect(db: str, bad_type: set, stats, factory: str = "") -> list:
    """fact_defect gop hai bang raw: dem rieng tung source_table, khoa (source_table, src_id) duy nhat,
    level/register_mode chi nhan gia tri da chot. Thieu PO/line/shift chi ghi log (raw that co that)."""
    errs = []
    cond = fact_filter(DEFECT_TABLE, factory)
    for src, level in DEFECT_SOURCE.items():
        n_fact, n_wrong = (int(x) for x in _psql(
            "SELECT count(*), count(*) FILTER (WHERE level IS DISTINCT FROM %s) FROM %s.%s WHERE source_table = %s"
            % (lr._lit(level), SCHEMA, DEFECT_TABLE, lr._lit(src)), db)[0].split("|"))
        n_raw = int(_psql("SELECT count(*) FROM public.%s d WHERE %s" % (lr._q(src), cond), db)[0])
        log.info("  %s.%s %d dong tu public.%s (raw %d dong, loc: %s)",
                 SCHEMA, DEFECT_TABLE, n_fact, src, n_raw, cond)
        if n_fact != n_raw:
            errs.append("%s %d dong tu %s != %d dong raw theo dieu kien loc" % (DEFECT_TABLE, n_fact, src, n_raw))
        if n_wrong:
            errs.append("%s tu %s co %d dong level khac %s" % (DEFECT_TABLE, src, n_wrong, level))
    # Khoa nguon: trung nghia la mot su kien loi bi dem hai lan (join nhan dong) du tong dong van khop
    r = _psql("SELECT count(*) - count(DISTINCT (source_table, src_id)) FROM %s.%s" % (SCHEMA, DEFECT_TABLE), db)[0]
    if int(r):
        errs.append("%s trung (source_table, src_id): %s dong thua" % (DEFECT_TABLE, r))
    # In kem GIA TRI la, khong chi so dong: "co 3 dong level la" khong cho biet phai sua o dau,
    # con "level la: 'assembly' (3 dong)" la doc xong biet ngay MES them muc ghi loi moi
    for col, ok in (("level", DEFECT_LEVELS), ("register_mode", DEFECT_MODES)):
        odd = _psql("SELECT %s || ' (' || count(*) || ' dong)' FROM %s.%s WHERE %s IS NOT NULL AND %s NOT IN (%s) "
                    "GROUP BY %s ORDER BY %s LIMIT 10"
                    % (lr._q(col), SCHEMA, DEFECT_TABLE, lr._q(col), lr._q(col),
                       ", ".join(lr._lit(x) for x in sorted(ok)), lr._q(col), lr._q(col)), db)
        if odd:
            errs.append("%s co %s la: %s" % (DEFECT_TABLE, col, ", ".join(odd)))
    errs.extend(_check_defect_input_type(db, bad_type, stats))
    errs.extend(_check_defect_line(db, bad_type, stats, factory))
    if DEFECT_TABLE not in bad_type:
        # qty product = 1, qty part la so luong vat tu (phan so) -> KHONG cong chung, in theo level
        rows = _psql("SELECT level || '|' || count(*) || '|' || coalesce(sum(qty)::text, '<NULL>') || '|' "
                     "|| count(*) FILTER (WHERE qty = 'NaN' OR qty IN ('Infinity', '-Infinity')) || '|' "
                     "|| count(*) FILTER (WHERE qty <= 0) || '|' || count(*) FILTER (WHERE po_no IS NULL) || '|' "
                     "|| count(*) FILTER (WHERE model_code IS NULL) || '|' || count(*) FILTER (WHERE line_code IS NULL) "
                     "|| '|' || count(*) FILTER (WHERE shift IS NULL) || '|' || count(*) FILTER (WHERE date IS NULL) "
                     "FROM %s.%s GROUP BY level ORDER BY level" % (SCHEMA, DEFECT_TABLE), db)
        by_level = {}
        n_np_all = 0
        for row in rows:
            lv, n, s, n_bad, n_np, n_po, n_mo, n_li, n_sh, n_dt = row.split("|")
            by_level[lv] = (int(n), s)
            n_np_all += int(n_np)
            log.info("  %s level=%s: %s dong, sum(qty)=%s, thieu PO %s, model %s, line %s, ca %s, ngay %s",
                     DEFECT_TABLE, lv, n, s, n_po, n_mo, n_li, n_sh, n_dt)
            if int(n_bad):
                errs.append("%s level=%s qty NaN/Infinity %s dong" % (DEFECT_TABLE, lv, n_bad))
            if int(n_np):
                # qty <= 0: MES van ghi nhan mot su kien loi nhung so luong bang 0 hoac am -> khong
                # phai loi cua kho, nhung cau hoi "hong bao nhieu" se ra so nho hon so lan hong
                log.warning("  %s level=%s %s dong qty <= 0", DEFECT_TABLE, lv, n_np)
        if stats is not None:
            stats["defect_by_level"] = by_level
            stats["defect_qty_nonpositive"] = n_np_all
        # Theo cach dang ky: 'none' la loi cong doan khong tim thay dong con nao -> qty dem 1, neu
        # so nay lon len nghia la bang con chua duoc nap du hoac MES doi cach ghi.
        # GROUP BY ca level: qty cua 'product' dem san pham, cua 'part' la so vat tu (met/kg) -> gop
        # hai level vao mot sum(qty) theo mode se ra con so khong co don vi, khong dung vao dau duoc.
        by_mode = {}
        for row in _psql("SELECT level || '|' || register_mode || '|' || count(*) || '|' "
                         "|| coalesce(sum(qty)::text, '<NULL>') FROM %s.%s GROUP BY level, register_mode "
                         "ORDER BY level, register_mode" % (SCHEMA, DEFECT_TABLE), db):
            lv, mode, n, s = row.split("|")
            by_mode[(lv, mode)] = (int(n), s)
            log.info("  %s level=%s register_mode=%s: %s dong, sum(qty)=%s", DEFECT_TABLE, lv, mode, n, s)
        if stats is not None:
            stats["defect_by_mode"] = by_mode
    return errs


def _check_serial_defect(db: str, bad_type: set, stats, factory: str = "") -> list:
    """fact_serial_defect: thin key table from t_serial_process_defect. The core row
    count must match the distinct raw rows for this factory (label_factory_code is
    the label's factory); the thin key (factory, defect_id, label_id) must be unique;
    raw rows with label_id NULL are dropped by the build and only counted here."""
    errs = []
    n_core, n_dup = (int(x) for x in _psql(
        "SELECT count(*), count(*) - count(DISTINCT (factory, defect_id, label_id)) "
        "FROM %s.%s" % (SCHEMA, SERIAL_DEFECT_TABLE), db)[0].split("|"))
    n_raw = int(_psql(
        "SELECT count(DISTINCT (label_factory_code, process_defect_id, label_id)) "
        "FROM public.t_serial_process_defect WHERE label_factory_code = %s AND label_id IS NOT NULL"
        % lr._lit(factory), db)[0])
    n_drop = int(_psql(
        "SELECT count(*) FROM public.t_serial_process_defect WHERE label_id IS NULL AND "
        "(label_factory_code = %s OR (label_factory_code IS NULL AND i_factory_code = %s))"
        % (lr._lit(factory), lr._lit(factory)), db)[0])
    log.info("  %s.%s %d rows (raw %d rows, dropped %d NULL label_id rows)",
             SCHEMA, SERIAL_DEFECT_TABLE, n_core, n_raw, n_drop)
    if stats is not None:
        stats["serial_defect_dropped_null_label"] = n_drop
    if n_dup:
        errs.append("%s duplicate key: %s extra rows" % (SERIAL_DEFECT_TABLE, n_dup))
    if n_core != n_raw:
        errs.append("%s %d rows != %d raw rows" % (SERIAL_DEFECT_TABLE, n_core, n_raw))
    return errs


def _defect_line_raw_sql(factory: str) -> str:
    """B38c: (src_id, line_id, process_id, line_id_goc, process_id_goc) cua dong loi linh kien tinh lai DOC LAP tu raw
    (khong doc core_30): tram -> cong doan -> chuyen gom truoc thanh bang anh xa (chi tram noi DU hai buoc theo id + ma
    nha may), roi moi noi voi t_part_defect. Co chuyen cua tram -> line + process theo tram; khong -> gia tri tren dong.
    So theo id: ma chuyen trung giua cac chuyen (L01 x2) nen so theo code se cho qua chuyen sai cung ma."""
    return ("WITH t AS (SELECT DISTINCT w.workstation_id AS ws, w.i_factory_code AS wf, p.process_id AS pid, "
            "l.line_id AS lid FROM public.t_md_work_station w "
            "JOIN public.t_md_process p ON p.process_id = w.process_id AND p.i_factory_code = w.pr_i_factory_code "
            "JOIN public.t_md_line l ON l.line_id = p.line_id AND l.i_factory_code = p.line_i_factory_code) "
            "SELECT d.part_defect_id AS src_id, coalesce(t.lid, d.line_id) AS line_id, "
            "CASE WHEN t.lid IS NULL THEN d.process_id ELSE t.pid END AS process_id, "
            "d.line_id AS line_id_goc, d.process_id AS process_id_goc FROM public.t_part_defect d "
            "LEFT JOIN t ON t.ws = d.workstation_id AND t.wf = d.workstation_id_factory_code WHERE %s"
            % fact_filter(DEFECT_TABLE, factory))


def _check_defect_line(db: str, bad_type: set, stats, factory: str) -> list:
    """B38c (chu san pham 28/09: loi linh kien tinh theo TRAM): line/process + *_goc cua dong part so EXCEPT hai chieu
    voi phep tinh lai doc lap (_defect_line_raw_sql) theo (source_table, src_id) -> lech la SAI; dong product phai
    *_goc NULL. Log so dong doi chuyen / doi cong doan + phan bo (chuyen tren dong -> chuyen cua tram) + vi du.
    stats: defect_line_moved (so dong part doi chuyen), defect_process_moved, defect_line_diff (chi o kho, chi o raw)."""
    if DEFECT_TABLE in bad_type:
        return []  # thieu cot *_goc / sai kieu da bao o phep kiem kieu (kho dung bang core_30 cu)
    errs = []
    cols = "src_id, line_id, process_id, line_id_goc, process_id_goc"
    core = ("SELECT %s FROM %s.%s WHERE source_table = 't_part_defect'" % (cols, SCHEMA, DEFECT_TABLE))
    r = _psql("WITH r AS (%s), c AS (%s), a AS (SELECT * FROM c EXCEPT SELECT * FROM r), "
              "b AS (SELECT * FROM r EXCEPT SELECT * FROM c) "
              "SELECT 'n|' || (SELECT count(*) FROM a) || '|' || (SELECT count(*) FROM b) || '|' || "
              "(SELECT count(*) FROM %s.%s WHERE source_table <> 't_part_defect' AND num_nonnulls(line_id_goc, "
              "line_code_goc, process_id_goc, process_code_goc) > 0) "
              "UNION ALL (SELECT 'a|' || concat_ws(':', %s) FROM a ORDER BY 1 LIMIT %d) "
              "UNION ALL (SELECT 'b|' || concat_ws(':', %s) FROM b ORDER BY 1 LIMIT %d)"
              % (_defect_line_raw_sql(factory), core, SCHEMA, DEFECT_TABLE, _show_cols(cols), STOCK_KEY_SHOW,
                 _show_cols(cols), STOCK_KEY_SHOW), db)
    only_core, only_raw, n_prod = (int(x) for x in [x for x in r if x.startswith("n|")][0].split("|")[1:])
    if only_core or only_raw:
        errs.append("%s part lech phep tinh lai chuyen/cong doan theo tram (%s): %d dong chi o kho%s; %d dong chi o "
                    "raw%s" % (DEFECT_TABLE, cols.replace(", ", ":"), only_core,
                               " (%s)" % ", ".join(x[2:] for x in r if x.startswith("a|")) if only_core else "",
                               only_raw, " (%s)" % ", ".join(x[2:] for x in r if x.startswith("b|")) if only_raw else ""))
    if n_prod:
        errs.append("%s %d dong product co *_goc khac NULL (chi dong part co chuyen/cong doan rieng)"
                    % (DEFECT_TABLE, n_prod))
    moved = _psql("SELECT concat_ws('|', count(*) FILTER (WHERE line_id IS DISTINCT FROM line_id_goc), "
                  "count(*) FILTER (WHERE process_id IS DISTINCT FROM process_id_goc), count(*)) FROM %s.%s "
                  "WHERE source_table = 't_part_defect'" % (SCHEMA, DEFECT_TABLE), db)[0].split("|")
    n_line, n_proc, n_part = (int(x) for x in moved)
    log.info("  %s part theo tram (B38c): %d/%d dong doi chuyen, %d doi cong doan so voi gia tri MES ghi tren dong; "
             "lech tinh lai %d/%d", DEFECT_TABLE, n_line, n_part, n_proc, only_core, only_raw)
    if n_line:
        # Phan bo (chuyen tren dong -> chuyen cua tram): doc la biet MES ghi chuyen cua LENH hay go nham
        dist = _psql("SELECT coalesce(line_code_goc, '<NULL>') || '->' || coalesce(line_code, '<NULL>') || ' ' || "
                     "count(*) FROM %s.%s WHERE source_table = 't_part_defect' AND line_id IS DISTINCT FROM "
                     "line_id_goc GROUP BY line_code_goc, line_code ORDER BY count(*) DESC, 1 LIMIT 10"
                     % (SCHEMA, DEFECT_TABLE), db)
        few = _psql("SELECT concat_ws(':', src_id, coalesce(date::text, '<NULL>'), coalesce(line_code_goc, '<NULL>') "
                    "|| '->' || coalesce(line_code, '<NULL>'), coalesce(workstation_code, '<NULL>')) FROM %s.%s "
                    "WHERE source_table = 't_part_defect' AND line_id IS DISTINCT FROM line_id_goc "
                    "ORDER BY date DESC NULLS LAST, src_id LIMIT %d" % (SCHEMA, DEFECT_TABLE, STOCK_KEY_SHOW), db)
        log.info("  %s part doi chuyen theo tram: %s; vd (src_id:ngay:chuyen dong->tram:tram) %s", DEFECT_TABLE,
                 ", ".join(dist), ", ".join(few))
    if stats is not None:
        stats.update(defect_line_moved=n_line, defect_process_moved=n_proc, defect_line_diff=(only_core, only_raw))
    return errs


def _check_defect_input_type(db: str, bad_type: set, stats) -> list:
    """B04: input_type tinh lai doc lap tu raw (khong qua core_30): dong product mang dung gia tri cua
    t_process_defect cung (id, nha may), dong part luon NULL. Gia tri la (khac AUTO/MANUAL) la du lieu MES -> chi log.
    Raw gom theo khoa truoc khi noi (hash join): EXISTS tuong quan tren raw khong index la hang gio (xem core_30)."""
    if DEFECT_TABLE in bad_type:
        return []  # thieu cot / sai kieu da duoc bao o phep kiem kieu
    errs = []
    r = _psql("WITH r AS (SELECT process_defect_id, i_factory_code, min(input_type) AS mn, max(input_type) AS mx "
              "FROM public.t_process_defect GROUP BY process_defect_id, i_factory_code) "
              "SELECT count(*) FILTER (WHERE f.level = 'product' AND (r.process_defect_id IS NULL "
              "OR f.input_type IS DISTINCT FROM r.mn OR r.mn IS DISTINCT FROM r.mx)) || '|' "
              "|| count(*) FILTER (WHERE f.level = 'part' AND f.input_type IS NOT NULL) "
              "FROM %s.%s f LEFT JOIN r ON f.source_table = 't_process_defect' AND r.process_defect_id = f.src_id "
              "AND r.i_factory_code = f.factory" % (SCHEMA, DEFECT_TABLE), db)[0]
    n_prod, n_part = (int(x) for x in r.split("|"))
    if n_prod:
        errs.append("%s input_type lech t_process_defect.input_type: %d dong product" % (DEFECT_TABLE, n_prod))
    if n_part:
        errs.append("%s input_type khac NULL o %d dong part (t_part_defect khong co cot nay)" % (DEFECT_TABLE, n_part))
    by_type = {}
    for row in _psql("SELECT level || '|' || coalesce(input_type, '<NULL>') || '|' || count(*) FROM %s.%s "
                     "GROUP BY level, input_type ORDER BY level, input_type" % (SCHEMA, DEFECT_TABLE), db):
        lv, it, n = row.split("|")
        by_type[(lv, it)] = int(n)
        log.info("  %s level=%s input_type=%s: %s dong", DEFECT_TABLE, lv, it, n)
        if lv == "product" and it not in DEFECT_INPUT_TYPES:
            log.warning("  %s level=product input_type la %s: %s dong (API MES chi tra MANUAL)", DEFECT_TABLE, it, n)
    if stats is not None:
        stats["defect_by_input_type"] = by_type
    return errs


def _check_loss(db: str, bad_type: set, stats) -> list:
    """fact_loss_time. Chi MOT thu la loi cua kho: src_id trung (phep noi da nhan dong). Tat ca so
    con lai — thoi luong am, bang 0, dai hon mot ngay, lech voi hieu hai moc, hai lan dung chong lan
    tren cung mot may — deu la du lieu THAT cua MES, kho khong duoc sua va cung khong duoc giau:
    chi ghi log de nguoi doc bao cao biet con so minh dang nhin duc den dau."""
    errs = []
    r = _psql("SELECT count(*) - count(DISTINCT src_id) FROM %s.%s" % (SCHEMA, LOSS_TABLE), db)[0]
    if int(r):
        errs.append("%s trung src_id: %s dong thua" % (LOSS_TABLE, r))
    # So phut in RIENG theo scope, khong bao gio co mot dong "tong thoi gian dung": 'machine' la mot
    # may dung (line van co the chay tiep), 'production' la ca line dung han — cong chung hai loai ra
    # mot so thi con so do khong tra loi duoc cau hoi nao ca (chu san pham, 20/09).
    by_scope, min_by_scope = {}, {}
    # So phut cong tu dong HOP LE thoi; in kem so "ke ca dong sai" de thay khoang cach giua hai con
    # so, chu khong de ai dung nham so thu hai
    for row in _psql("SELECT scope || '|' || count(*) || '|' || count(equipment_code) || '|' || count(line_code) "
                     "|| '|' || count(po_id) || '|' || coalesce(round(sum(minutes) FILTER (WHERE is_valid), 1)::text, "
                     "'<NULL>') || '|' || coalesce(round(sum(minutes), 1)::text, '<NULL>') "
                     "FROM %s.%s GROUP BY scope ORDER BY scope" % (SCHEMA, LOSS_TABLE), db):
        scope, n, n_eq, n_line, n_po, mins, mins_all = row.split("|")
        by_scope[scope] = int(n)
        min_by_scope[scope] = mins
        log.info("  %s scope=%s: %s dong, %s phut hop le (%s phut ke ca dong sai), co may %s, co line %s, "
                 "co lenh %s", LOSS_TABLE, scope, n, mins, mins_all, n_eq, n_line, n_po)
    if stats is not None:
        stats["loss_by_scope"] = by_scope
        stats["loss_minutes_by_scope"] = min_by_scope
    # Dong khong hop le: KHONG phai loi cua kho (MES ghi sai), nhung phai dem ra — day la khac biet
    # giua "13.425 gio" va "55.664 gio" cua cung mot cau hoi
    invalid = {}
    for row in _psql("SELECT invalid_reason || '|' || count(*) FROM %s.%s WHERE NOT is_valid "
                     "GROUP BY invalid_reason ORDER BY invalid_reason" % (SCHEMA, LOSS_TABLE), db):
        reason, n = row.split("|")
        invalid[reason] = int(n)
    if stats is not None:
        stats["loss_invalid"] = invalid
    odd_reason = sorted(set(invalid) - set(LOSS_INVALID_REASONS))
    if odd_reason:
        errs.append("%s co invalid_reason la: %s" % (LOSS_TABLE, ", ".join(odd_reason)))
    if invalid:
        log.warning("  %s %d dong is_valid=false (%s) — van giu trong bang, bao cao phai loc is_valid",
                    LOSS_TABLE, sum(invalid.values()),
                    ", ".join("%s %d dong" % (k, v) for k, v in sorted(invalid.items())))
    # Ca gom ve ca 1: ma ca la hoac khong ghi ca -> so lieu "theo ca" duc dung bang nay
    n_sh = int(_psql("SELECT count(*) FROM %s.%s WHERE shift_defaulted" % (SCHEMA, LOSS_TABLE), db)[0])
    if stats is not None:
        stats["loss_shift_defaulted"] = n_sh
    if n_sh:
        log.warning("  %s %d lan dung lay ca mac dinh (khong ghi ca hoac ma ca la)", LOSS_TABLE, n_sh)
    odd = sorted(set(by_scope) - set(LOSS_SCOPES))
    if odd:
        errs.append("%s co scope la: %s" % (LOSS_TABLE, ", ".join(odd)))
    # Ty le co nguyen nhan: cau hoi "dung may vi sao" chi tra loi duoc tren phan nay. Raw 20/09 TMS
    # 3.958/31.719 (12,5%), DJVN 0/50 -> phai in ra, khong thi bao cao nguyen nhan trong ma khong ro vi sao.
    r = _psql("SELECT count(*), count(cause_id) FROM %s.%s" % (SCHEMA, LOSS_TABLE), db)[0].split("|")
    n_all, n_cause = int(r[0]), int(r[1])
    if stats is not None:
        stats["loss_cause"] = (n_cause, n_all)
    log.info("  %s co nguyen nhan %d/%d (%.1f%%)", LOSS_TABLE, n_cause, n_all,
             100.0 * n_cause / n_all if n_all else 100.0)
    if LOSS_TABLE not in bad_type:
        # minutes lay thang tu loss_time cua MES, KHONG tinh lai tu (end - start): so o day phai la
        # so nha may tu bao. Bon con so duoi day do khoang cach giua hai cach tinh, de biet tin duoc
        # den dau chu khong phai de "sua cho dep".
        r = _psql("SELECT count(*) FILTER (WHERE minutes < 0), count(*) FILTER (WHERE minutes = 0), "
                  "count(*) FILTER (WHERE minutes > %d), count(*) FILTER (WHERE abs(minutes * 60 - "
                  "extract(epoch FROM (end_time - start_time))) > %d) FROM %s.%s"
                  % (LOSS_LONG_MINUTES, LOSS_DIFF_SECONDS, SCHEMA, LOSS_TABLE), db)[0].split("|")
        n_neg, n_zero, n_long, n_diff = int(r[0]), int(r[1]), int(r[2]), int(r[3])
        if stats is not None:
            stats["loss_minutes"] = (n_neg, n_zero, n_long, n_diff)
        log.info("  %s so phut: am %d, bang 0 %d, dai hon %d phut %d, lech hieu hai moc qua %ds %d",
                 LOSS_TABLE, n_neg, n_zero, LOSS_LONG_MINUTES, n_long, LOSS_DIFF_SECONDS, n_diff)
        if n_neg or n_long or n_diff:
            log.warning("  %s: %d dong thoi luong am, %d dong dai hon mot ngay, %d dong lech voi hieu hai moc "
                        "— giu nguyen so cua MES", LOSS_TABLE, n_neg, n_long, n_diff)
    # Chong lan tren cung mot may: ham cua so chay mot lan tren ban da sap xep. Self-join theo khoang
    # thoi gian se la O(n^2) tren 30k dong khong index theo khoang -> hang phut moi lan --check.
    # max(end_time) cua MOI lan truoc, khong phai lag() (B03r): A 08:00-12:00, B 08:30-08:40,
    # C 09:00-09:10 -> lag() cua C la B (ket thuc 08:40) nen bo sot C dang nam trong A.
    n_ov = int(_psql("WITH s AS (SELECT equipment_code, start_time, max(end_time) OVER (PARTITION BY equipment_code "
                     "ORDER BY start_time, end_time ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS prev_end "
                     "FROM %s.%s WHERE equipment_code IS NOT NULL "
                     "AND start_time IS NOT NULL) SELECT count(*) FROM s WHERE prev_end > start_time"
                     % (SCHEMA, LOSS_TABLE), db)[0])
    if stats is not None:
        stats["loss_overlap"] = n_ov
    if n_ov:
        # Khong gop lai: gop thi tong thoi gian dung khong con khop so MES bao. Raw 20/09 TMS 1.358 dong
        # (4,3%; lag() cu dem 369) nhung phan chong chi ~219/56.102 gio = 0,4% tong thoi gian -> dem la du.
        log.warning("  %s %d dong chong lan thoi gian tren cung mot may (chi dem, khong gop)", LOSS_TABLE, n_ov)
    return errs


def _check_calendar(db: str, have: set, bad_type: set, stats, factory: str = "") -> list:
    """fact_work_calendar. Loi cua kho: src_id trung (join nhan dong), invalid_reason la; B03v3: fix_rule la, lech
    phep tinh lai doc lap luat sua lich (_cal_fix_check), ca da sua con doan vuot 06:00 hom sau hoac con chong gio.
    Con lai — doan mo coi line, so giay am/qua 24 gio, do phu line x ngay, doan chua sua vuot 06:00 / chong gio — la
    tinh trang lich MES khai, chi dem: DJVN khai lich chua du va chua dung thuc te (chu san pham 20/09), so OEE phai
    noi ro dieu do."""
    errs = []
    r = _psql("SELECT count(*) - count(DISTINCT src_id) FROM %s.%s" % (SCHEMA, CAL_TABLE), db)[0]
    if int(r):
        errs.append("%s trung src_id: %s dong thua" % (CAL_TABLE, r))
    if CAL_TABLE in bad_type:
        # is_valid/minutes sai kieu thi moi phep loc/so sanh duoi day se loi -> loi kieu da duoc bao
        return errs
    invalid = {}
    for row in _psql("SELECT coalesce(invalid_reason, '<NULL>') || '|' || count(*) FROM %s.%s WHERE NOT is_valid "
                     "GROUP BY invalid_reason ORDER BY invalid_reason" % (SCHEMA, CAL_TABLE), db):
        reason, n = row.split("|")
        invalid[reason] = int(n)
    odd_reason = sorted(set(invalid) - set(CAL_INVALID_REASONS))
    if odd_reason:
        errs.append("%s co invalid_reason la: %s" % (CAL_TABLE, ", ".join(odd_reason)))
    if invalid:
        log.warning("  %s %d dong is_valid=false (%s) — van giu trong bang, mau so OEE phai loc is_valid",
                    CAL_TABLE, sum(invalid.values()), ", ".join("%s %d dong" % kv for kv in sorted(invalid.items())))
    # Doan khong noi duoc line (process khong co trong danh muc hoac process khong tro line nao): van la
    # gio lam that cua process do, nhung cau hoi OEE theo line se bo sot -> dem ra
    r = _psql("SELECT count(*), count(*) FILTER (WHERE line_id IS NULL), count(*) FILTER (WHERE calendar_type IS NULL), "
              "count(DISTINCT process_id) FROM %s.%s" % (SCHEMA, CAL_TABLE), db)[0].split("|")
    n_all, n_orphan, n_type_null, n_proc = (int(x) for x in r)
    if n_orphan:
        log.warning("  %s %d/%d doan lich khong noi duoc line (process mo coi)", CAL_TABLE, n_orphan, n_all)
    # Mot (process, ngay, ca) co nhieu doan la BINH THUONG (ca chia quanh gio nghi) — in ra de ai doc
    # bao cao khong tuong nham la dong lap
    n_multi = int(_psql("SELECT count(*) FROM (SELECT 1 FROM %s.%s GROUP BY process_id, date, shift, calendar_type "
                        "HAVING count(*) > 1) t" % (SCHEMA, CAL_TABLE), db)[0])
    r = _psql("SELECT count(*) FILTER (WHERE minutes < 0), count(*) FILTER (WHERE minutes > %d) FROM %s.%s"
              % (LOSS_LONG_MINUTES, SCHEMA, CAL_TABLE), db)[0].split("|")
    minutes = (int(r[0]), int(r[1]))
    # Do phu: so line x ngay co lich hop le; va trong so line x ngay CO SAN LUONG, bao nhieu co lich.
    # Theo line_id (khong theo line_code: ma line trung nhau giua hai line that).
    r = _psql("SELECT count(DISTINCT (line_id, date)), count(DISTINCT line_id), min(date)::text, max(date)::text "
              "FROM %s.%s WHERE is_valid AND line_id IS NOT NULL" % (SCHEMA, CAL_TABLE), db)[0].split("|")
    n_line_day, n_line = int(r[0]), int(r[1])
    d0, d1 = r[2] or "?", r[3] or "?"
    cover = None
    if "fact_production_scan" in have:
        r = _psql("WITH s AS (SELECT DISTINCT line_id, date FROM {s}.fact_production_scan WHERE line_id IS NOT NULL), "
                  "c AS (SELECT DISTINCT line_id, date FROM {s}.{t} WHERE is_valid) "
                  "SELECT count(*), count(c.line_id) FROM s LEFT JOIN c ON c.line_id = s.line_id AND c.date = s.date"
                  .format(s=SCHEMA, t=CAL_TABLE), db)[0].split("|")
        cover = (int(r[1]), int(r[0]))
    if stats is not None:
        stats.update(calendar_rows=n_all, calendar_invalid=invalid, calendar_line_orphan=n_orphan,
                     calendar_type_null=n_type_null, calendar_multi_segment=n_multi, calendar_minutes=minutes,
                     calendar_line_days=n_line_day, calendar_lines=n_line, calendar_coverage=cover)
    log.info("  %s %d doan, %d process, %d line, %d line x ngay co lich hop le (%s .. %s), %d (process, ngay, ca) "
             "nhieu doan, loai lich NULL %d", CAL_TABLE, n_all, n_proc, n_line, n_line_day, d0, d1, n_multi, n_type_null)
    if cover:
        log.log(logging.INFO if cover[0] == cover[1] else logging.WARNING,
                "  %s: %d/%d line x ngay co san luong co lich (%.1f%%)", CAL_TABLE, cover[0], cover[1],
                100.0 * cover[0] / cover[1] if cover[1] else 100.0)
    if factory:
        errs.extend(_cal_fix_check(db, stats, factory))
    return errs


def _cal_fix_sql(factory: str) -> str:
    """Chuoi CTE (khong co WITH) tinh lai luat sua lich B03v3 cho TUNG doan raw, DOC LAP voi core_50 va fact_filter /
    CAL_FILTER / FACT_DATE; CTE cuoi `fx` (id, pid, pf, d, sh, wt, rt, ok, rule, excl, fs, fe, fm, frm, fok). Viet khac
    core: loc DELETED bang NOT IN trong CTE MATERIALIZED truoc ::date, moc go-live la chu DATE '...', phan doan theo epoch
    giay (CAL_BATCH_GAP_SECS) + ban khai gan nhat truoc doan (core: dem so ban khai), ban khai cua phan bang row_number
    tren khoang cach giay (CAL_LINK_BEFORE_SECS / CAL_LINK_AFTER_SECS; core: DISTINCT ON tren interval), ca mo ho (ban
    khai hai phia cach > CAL_BATCH_GAP_SECS) bang GROUP BY theo ban khai roi theo ca (core: cua so FILTER), form co ma
    ca qua bang dem (core: EXISTS), khung bang count FILTER (core: bool_or),
    mau form 11 bang chuoi gio noi lai (core: so tung cap), gio VN bang make_interval + mod epoch (core: cong time),
    khung chuan tu CAL_STD_SLOTS (core: VALUES trong SQL)."""
    d = go_live_date(factory)
    since = ("WHERE x.d IS NULL OR x.d >= DATE %s" % lr._lit(d)) if d else ""
    return (
        "r AS MATERIALIZED (SELECT i_work_calendar_summary_id AS id, process_id AS pid, pr_i_factory_code AS pf, "
        "work_date AS wd, i_shift_code AS sh, start_time AS st, end_time AS et, work_time AS wt, rest_time AS rt, "
        "i_dte_log_i AS lg, (i_start_date_time IS NOT NULL) AS utc, row_number() OVER () AS rn "
        "FROM public.t_md_work_calendar_summary WHERE i_state NOT IN ('DELETED')), "
        "x AS (SELECT r.*, r.wd::date AS d FROM r), "
        "w AS (SELECT x.* FROM x {since}), "
        # Phan: mo moi khi cach doan truoc qua nguong HOAC ban khai gan nhat ghi truoc doan nay da ghi tu doan truoc
        # tro di (= co ban khai xen giua; core: dem so ban khai)
        "bw AS (SELECT w.rn, max(cw.i_dte_log_i) AS wtruoc FROM w LEFT JOIN public.t_md_work_calendar cw "
        "ON cw.process_id = w.pid AND cw.pr_i_factory_code = w.pf AND cw.work_date = w.wd AND cw.i_dte_log_i < w.lg "
        "GROUP BY w.rn), "
        "w1 AS (SELECT w.*, CASE WHEN extract(epoch FROM w.lg) - lag(extract(epoch FROM w.lg)) OVER o > {gap} "
        "OR bw.wtruoc >= lag(w.lg) OVER o THEN 1 ELSE 0 END AS jump FROM w JOIN bw ON bw.rn = w.rn "
        "WINDOW o AS (PARTITION BY w.pid, w.d, w.sh ORDER BY w.lg, w.id, w.rn)), "
        "w2 AS (SELECT w1.*, sum(w1.jump) OVER (PARTITION BY w1.pid, w1.d, w1.sh ORDER BY w1.lg, w1.id, w1.rn "
        "ROWS UNBOUNDED PRECEDING) AS ph FROM w1), "
        "pt AS (SELECT pid, pf, wd, d, sh, ph, min(lg) AS t0, max(lg) AS t1 FROM w2 GROUP BY pid, pf, wd, d, sh, ph), "
        "fs AS (SELECT i_work_form_id AS form, work_form_factory_code AS formf, i_code AS sh, count(*) AS n "
        "FROM public.t_md_shift_info WHERE i_state NOT IN ('DELETED') GROUP BY i_work_form_id, work_form_factory_code, "
        "i_code), "
        # Ban khai cua phan: ghi truoc doan dau <= {before} giay hoac sau doan cuoi <= {after} giay; form co ma ca truoc,
        # roi khoang cach giay nho nhat, roi ban khai con song (cach deu thi ban da xoa khong thang chi vi id nho), roi
        # id nho (core: DISTINCT ON + interval + IS DISTINCT FROM)
        "bk0 AS (SELECT pt.pid, pt.d, pt.sh, pt.ph, cw.i_work_calendar_id AS wid, count(fs.n) OVER (PARTITION BY pt.pid, "
        "pt.d, pt.sh, pt.ph) AS n_dung, row_number() OVER (PARTITION BY pt.pid, pt.d, pt.sh, pt.ph ORDER BY "
        "(fs.n IS NOT NULL) DESC, greatest(extract(epoch FROM pt.t0 - cw.i_dte_log_i), extract(epoch FROM "
        "cw.i_dte_log_i - pt.t1)), CASE WHEN coalesce(cw.i_state, '') NOT IN ('DELETED') THEN 0 ELSE 1 END, "
        "cw.i_work_calendar_id) AS rk, greatest(extract(epoch FROM pt.t0 - cw.i_dte_log_i), extract(epoch FROM "
        "cw.i_dte_log_i - pt.t1)) AS kc, extract(epoch FROM cw.i_dte_log_i - pt.t1) >= 0 AS sau "
        "FROM pt LEFT JOIN public.t_md_work_calendar cw "
        "ON cw.process_id = pt.pid AND cw.pr_i_factory_code = pt.pf AND cw.work_date = pt.wd "
        "AND (extract(epoch FROM pt.t0 - cw.i_dte_log_i) BETWEEN 0 AND {before} "
        "OR extract(epoch FROM cw.i_dte_log_i - pt.t1) BETWEEN 0 AND {after}) "
        "LEFT JOIN fs ON fs.form = cw.work_form_id AND fs.formf = cw.work_form_factory_code AND fs.sh = pt.sh), "
        "bk AS (SELECT bk0.* FROM bk0 WHERE bk0.rk = 1), "
        # B03v4 vong 3: ban khai bi phan hai phia cung chon (trong mot ca). Khoang giua phan gan nhat hai phia (giay)
        # <= {gap} -> mot lan khai, giu ca hai; lon hon -> ca mo ho, khong sua. Viet khac core: GROUP BY theo ban khai
        # tren epoch giay (core: cua so FILTER tren interval)
        "tk AS (SELECT b.pid, b.d, b.sh, min(b.kc) FILTER (WHERE b.sau) AS ms, min(b.kc) FILTER (WHERE NOT b.sau) AS mt "
        "FROM bk b WHERE b.wid IS NOT NULL GROUP BY b.pid, b.d, b.sh, b.wid), "
        "mh AS (SELECT tk.pid, tk.d, tk.sh FROM tk GROUP BY tk.pid, tk.d, tk.sh HAVING max(tk.ms + tk.mt) > {gap}), "
        # Bo = ban khai; phan mo coi la bo rieng (so am)
        "w2b AS (SELECT w2.*, coalesce(bk.wid, -1 - w2.ph) AS bo FROM w2 JOIN bk ON bk.pid = w2.pid AND bk.d = w2.d "
        "AND bk.sh = w2.sh AND bk.ph = w2.ph), "
        "bt AS (SELECT pid, d, sh, bo, count(*) AS nseg FROM w2b GROUP BY pid, d, sh, bo), "
        "kh AS (SELECT bt.pid, bt.d, bt.sh, bt.bo, bt.nseg, cw.i_dte_log_i AS wlog, "
        "count(si.i_shift_info_id) FILTER (WHERE si.start_time <> si.end_time) > 0 AS thatt, "
        "count(si.i_shift_info_id) FILTER (WHERE si.start_time = time '00:00' AND si.end_time = time '00:00') > 0 "
        "AS khong FROM bt LEFT JOIN public.t_md_work_calendar cw ON cw.i_work_calendar_id = bt.bo "
        "AND cw.process_id = bt.pid LEFT JOIN public.t_md_shift_info si "
        "ON cw.i_state NOT IN ('DELETED') AND si.i_work_form_id = cw.work_form_id "
        "AND si.work_form_factory_code = cw.work_form_factory_code "
        "AND si.i_code = bt.sh AND si.i_state NOT IN ('DELETED') GROUP BY bt.pid, bt.d, bt.sh, bt.bo, bt.nseg, "
        "cw.i_dte_log_i), "
        "kh2 AS (SELECT kh.*, count(*) OVER (PARTITION BY kh.pid, kh.d, kh.sh) AS nbo, row_number() OVER (PARTITION BY "
        "kh.pid, kh.d, kh.sh ORDER BY kh.thatt DESC, kh.wlog DESC NULLS LAST, kh.bo DESC) AS thu FROM kh), "
        "giu AS (SELECT kh2.pid, kh2.d, kh2.sh, kh2.bo FROM kh2 LEFT JOIN mh ON mh.pid = kh2.pid AND mh.d = kh2.d "
        "AND mh.sh = kh2.sh WHERE kh2.nbo > 1 AND kh2.thatt AND kh2.thu = 1 AND mh.pid IS NULL), "
        "w3 AS (SELECT w2.*, kh2.nseg, (kh2.khong AND NOT kh2.thatt) AS z, (g.pid IS NOT NULL) AS lap, "
        "(m.pid IS NOT NULL) AS mo, "
        "(g.pid IS NOT NULL AND g.bo <> w2.bo) AS loai, "
        "w2.st + make_interval(hours => CASE WHEN w2.utc THEN {tz} ELSE 0 END) AS vst, "
        "w2.et + make_interval(hours => CASE WHEN w2.utc THEN {tz} ELSE 0 END) AS vet "
        "FROM w2b w2 LEFT JOIN kh2 ON kh2.pid = w2.pid AND kh2.d = w2.d AND kh2.sh = w2.sh AND kh2.bo = w2.bo "
        "LEFT JOIN giu g ON g.pid = w2.pid AND g.d = w2.d AND g.sh = w2.sh "
        "LEFT JOIN mh m ON m.pid = w2.pid AND m.d = w2.d AND m.sh = w2.sh), "
        "pa AS (SELECT pid, d, sh FROM w3 WHERE NOT loai AND sh = 'D001005' GROUP BY pid, d, sh HAVING "
        "count(*) = 3 AND string_agg(left(vst::text, 5) || '-' || left(vet::text, 5), '|' ORDER BY vst, vet) "
        "= '14:45-22:30|18:00-14:45|22:30-06:00'), "
        "w4 AS (SELECT w3.*, CASE WHEN w3.mo THEN {mo} WHEN w3.loai THEN 'khai_lap_bo' "
        "WHEN pa.pid IS NOT NULL THEN 'tms_d001005_2024' "
        "WHEN w3.z AND w3.nseg = 3 AND w3.sh IN ('D001001', 'D001004', 'D001002', 'D001005') THEN 'djvn_khung_0000' "
        "WHEN w3.lap THEN 'khai_lap_bo' END AS rule, "
        "CASE WHEN pa.pid IS NOT NULL THEN CASE left(w3.vst::text, 5) WHEN '14:45' THEN 1 WHEN '22:30' THEN 2 "
        "WHEN '18:00' THEN 3 END ELSE row_number() OVER (PARTITION BY w3.pid, w3.d, w3.sh, w3.bo ORDER BY w3.id) END AS o, "
        "w3.d + CASE WHEN w3.sh IN ('D001002', 'D001005') THEN interval '18 hours' ELSE interval '6 hours' END AS goc "
        "FROM w3 LEFT JOIN pa ON pa.pid = w3.pid AND pa.d = w3.d AND pa.sh = w3.sh), "
        "w5 AS (SELECT w4.*, (w4.rule IN ('tms_d001005_2024', 'djvn_khung_0000')) AS dung, sl.a, sl.b, sl.n, "
        "mod(extract(epoch FROM w4.vst) + 64800, 86400) AS p, "
        "extract(epoch FROM w4.et - w4.st) + CASE WHEN w4.et > w4.st THEN 0 ELSE 86400 END AS dur "
        "FROM w4 LEFT JOIN (VALUES {slots}) AS sl (o, a, b, n) ON sl.o = w4.o), "
        "w6 AS (SELECT w5.id, w5.pid, w5.pf, w5.d, w5.sh, w5.wt, w5.rt, (w5.wt::numeric BETWEEN 0 AND 86400) AS ok, "
        "w5.rule, w5.loai AS excl, "
        "CASE WHEN w5.loai THEN NULL WHEN w5.dung THEN w5.goc + make_interval(mins => w5.a) "
        "ELSE w5.d + time '06:00' + make_interval(secs => w5.p::float8) END AS fs, "
        "CASE WHEN w5.loai THEN NULL WHEN w5.dung THEN w5.goc + make_interval(mins => w5.b) "
        "ELSE w5.d + time '06:00' + make_interval(secs => (w5.p + w5.dur)::float8) END AS fe, "
        "CASE WHEN w5.loai THEN NULL WHEN w5.dung THEN (w5.b - w5.a - w5.n)::numeric ELSE w5.wt::numeric / 60 END AS fm, "
        "CASE WHEN w5.loai THEN NULL WHEN w5.dung THEN w5.n::numeric ELSE w5.rt::numeric / 60 END AS frm FROM w5), "
        "fx AS (SELECT w6.*, coalesce(NOT w6.excl AND w6.fm >= 0 AND w6.fm <= 1440, false) AS fok FROM w6)"
        .format(since=since, gap=CAL_BATCH_GAP_SECS, tz=VN_UTC_HOURS, before=CAL_LINK_BEFORE_SECS,
                after=CAL_LINK_AFTER_SECS,
                slots=", ".join("(%d, %d, %d, %d)" % s for s in CAL_STD_SLOTS), mo=lr._lit(CAL_AMBIG_RULE)))


def _cal_fix_keys_sql(factory: str) -> str:
    """So TUNG doan cua fact_work_calendar (src_id, fix_rule, excluded, fixed_start_at, fixed_end_at, fixed_minutes,
    fixed_rest_minutes, fixed_is_valid) voi _cal_fix_sql: EXCEPT ALL hai chieu, phut lam tron LINE_MIN_ROUND."""
    return (
        "WITH " + _cal_fix_sql(factory) + ", "
        "k AS (SELECT fx.id, fx.rule, fx.excl, fx.fs, fx.fe, round(fx.fm, {rd}) AS fm, round(fx.frm, {rd}) AS frm, "
        "fx.fok FROM fx), "
        "c AS (SELECT src_id AS id, fix_rule AS rule, excluded AS excl, fixed_start_at AS fs, fixed_end_at AS fe, "
        "round(fixed_minutes, {rd}) AS fm, round(fixed_rest_minutes, {rd}) AS frm, fixed_is_valid AS fok FROM {s}.{t}), "
        "a AS (SELECT * FROM c EXCEPT ALL SELECT * FROM k), b AS (SELECT * FROM k EXCEPT ALL SELECT * FROM c) "
        "SELECT 'n|' || (SELECT count(*) FROM a) || '|' || (SELECT count(*) FROM b) "
        "UNION ALL (SELECT 'a|' || concat_ws(':', {cols}) FROM a ORDER BY 1 LIMIT {n}) "
        "UNION ALL (SELECT 'b|' || concat_ws(':', {cols}) FROM b ORDER BY 1 LIMIT {n})"
        .format(rd=LINE_MIN_ROUND, s=SCHEMA, t=CAL_TABLE, n=STOCK_KEY_SHOW,
                cols=_show_cols("id, rule, excl, fs, fe, fm, frm, fok")))


def _cal_fix_check(db: str, stats, factory: str) -> list:
    """B03v3 — luat sua lich trong kho. SAI khi: fix_rule ngoai CAL_FIX_RULES; lech phep tinh lai doc lap tung doan;
    ca da sua (co doan fix_rule) con doan dung duoc vuot 06:00 hom sau hoac con hai doan dung duoc chong gio (tren
    fixed_start_at/fixed_end_at). Log: so ca da sua theo tung fix_rule (MES con sinh loi khong), so doan bi loai, va
    so ca CHUA sua con vuot 06:00 / chong gio (tinh trang lich MES, chi dem). B03v4 vong 3: ca mo ho (CAL_AMBIG_RULE)
    khong sua nen khong tinh la "ca da sua"; chi dem va log vai ca de nguoi xem."""
    errs = []
    t = CAL_TABLE
    rules = {}
    for row in _psql("SELECT coalesce(fix_rule, '<NULL>') || '|' || count(DISTINCT (process_id, date, shift)) || '|' "
                     "|| count(*) || '|' || count(*) FILTER (WHERE excluded) FROM %s.%s WHERE fix_rule IS NOT NULL "
                     "OR excluded GROUP BY fix_rule ORDER BY 1" % (SCHEMA, t), db):
        name, n_ca, n_seg, n_ex = row.split("|")
        rules[name] = (int(n_ca), int(n_seg), int(n_ex))
    odd = sorted(set(rules) - set(CAL_FIX_RULES) - {CAL_AMBIG_RULE})
    if odd:
        errs.append("%s co fix_rule la: %s" % (t, ", ".join(odd)))
    rows = _psql(CAL_CHECK_PLAN + _cal_fix_keys_sql(factory), db)
    head = rows[0].split("|")
    diff = (int(head[1]), int(head[2]))
    if diff != (0, 0):
        only_core = [x[2:] for x in rows[1:] if x.startswith("a|")]
        only_raw = [x[2:] for x in rows[1:] if x.startswith("b|")]
        errs.append("%s lech phep tinh lai doc lap luat sua lich (src_id:fix_rule:excluded:fixed_start_at:fixed_end_at:"
                    "fixed_minutes:fixed_rest_minutes:fixed_is_valid): %d dong chi co o core%s; %d dong chi co o raw%s"
                    % (t, diff[0], " (%s)" % ", ".join(only_core) if only_core else "", diff[1],
                       " (%s)" % ", ".join(only_raw) if only_raw else ""))
    # Truc ngay san xuat: doan dung duoc phai ket thuc truoc 06:00 hom sau; chong gio xet tren cung truc
    r = _psql("WITH s AS (SELECT src_id, process_id, date, shift, fixed_start_at AS fs, fixed_end_at AS fe, "
              "fixed_end_at > date + time '06:00' + interval '1 day' AS vuot FROM {s}.{t} WHERE fixed_is_valid), "
              "fc AS (SELECT DISTINCT process_id, date, shift FROM {s}.{t} WHERE fix_rule <> {mo}), "
              "v AS (SELECT DISTINCT process_id, date, shift FROM s WHERE vuot), "
              "o AS (SELECT DISTINCT a.process_id, a.date, a.shift FROM s a JOIN s b ON b.process_id = a.process_id "
              "AND b.date = a.date AND b.shift = a.shift AND b.src_id > a.src_id WHERE a.fs < b.fe AND b.fs < a.fe) "
              "SELECT (SELECT count(*) FROM v) || '|' || (SELECT count(*) FROM v JOIN fc USING (process_id, date, shift)) "
              "|| '|' || (SELECT count(*) FROM o) || '|' || (SELECT count(*) FROM o JOIN fc USING (process_id, date, shift))"
              .format(s=SCHEMA, t=t, mo=lr._lit(CAL_AMBIG_RULE)), db)[0].split("|")
    cross, cross_fixed, ov, ov_fixed = (int(x) for x in r)
    if cross_fixed:
        errs.append("%s %d ca da sua con doan vuot 06:00 hom sau" % (t, cross_fixed))
    if ov_fixed:
        errs.append("%s %d ca da sua con doan chong gio" % (t, ov_fixed))
    # Ghep phan doan <-> ban khai (tester B03v3): phan khong co ban khai nao trong cua so, va phan co >= 2 ban khai cung
    # form chua ma ca trong cua so (chon theo khoang cach — can xem neu lai la ca khai lap), va ca mo ho B03v4 (ban khai
    # bi hai lan khai cach > CAL_BATCH_GAP_SECS cung nhan — tinh lai tu raw, khong doc cot fix_rule)
    r = _psql(CAL_CHECK_PLAN + "WITH " + _cal_fix_sql(factory) + " SELECT count(*) || '|' || count(*) FILTER (WHERE "
              "wid IS NULL) || '|' || count(*) FILTER (WHERE n_dung > 1) || '|' || (SELECT count(*) FROM mh) FROM bk",
              db)[0].split("|")
    link = tuple(int(x) for x in r)
    log.info("  %s ghep phan doan <-> ban khai: %d phan, %d khong ghep duoc (mo coi), %d co >= 2 ban khai co ma ca, "
             "%d ca mo ho (ban khai bi hai lan khai cach > %d giay cung nhan — giu nguyen nhu MES, khong sua)", t, *link,
             CAL_BATCH_GAP_SECS)
    amb = rules.get(CAL_AMBIG_RULE, (0, 0, 0))
    if amb[0]:
        few = _psql("SELECT concat_ws(' ', process_code, date, shift) FROM (SELECT DISTINCT process_code, date, shift "
                    "FROM %s.%s WHERE fix_rule = %s) x ORDER BY 1 LIMIT %d"
                    % (SCHEMA, t, lr._lit(CAL_AMBIG_RULE), STOCK_KEY_SHOW), db)
        log.warning("  %s %d ca / %d doan mo ho ban khai (fix_rule = %s, KHONG sua, can nguoi xem): %s", t, amb[0],
                    amb[1], CAL_AMBIG_RULE, ", ".join(few))
    fixed = {k: v for k, v in rules.items() if k in CAL_FIX_RULES}
    log.info("  %s luat sua lich (B03v3), moi process: %s; lech doc lap %d/%d", t,
             ", ".join("%s %d ca / %d doan (loai %d)" % (k, v[0], v[1], v[2]) for k, v in sorted(fixed.items()))
             or "khong ca nao", diff[0], diff[1])
    if cross or ov:
        log.warning("  %s ca CHUA sua van con: %d ca co doan vuot 06:00 hom sau, %d ca co doan chong gio (lich MES, "
                    "chi dem)", t, cross - cross_fixed, ov - ov_fixed)
    if stats is not None:
        stats.update(cal_fix_rules=fixed, cal_fix_diff=diff, cal_fix_cross_0600=(cross, cross_fixed),
                     cal_fix_overlap=(ov, ov_fixed), cal_fix_link=link, cal_fix_ambig=amb[:2])
    return errs


def _line_min_keys_sql(factory: str) -> str:
    """Tinh lai TUNG dong fact_line_work_minutes tu RAW (public.t_md_work_calendar_summary + t_md_work_calendar +
    t_md_shift_info + t_md_process + t_md_line + t_production_scan + t_md_work_station), DOC LAP voi core_50/core_55 va
    fact_filter / CAL_FILTER / SCAN_FILTER / FACT_DATE: luat sua lich qua _cal_fix_sql (so da sua tung doan), tong phut
    da sua tren fok, tong tho = tong giay work_time hop le / 60 (core: cong tung doan da chia), chong gio bang tsrange
    (&&) tren (fs, fe) (core: so moc), quet dem tu raw t_production_scan (loc final/DELETED/huy/reflect bang NOT IN / IN,
    moc go-live chu DATE '...' theo i_scan_date, gio VN bang make_interval). Danh muc line lay MOT dong moi khoa
    (DISTINCT ON). EXCEPT ALL hai chieu tren moi cot (phut lam tron LINE_MIN_ROUND): khoa trung cung ra dong thua."""
    d = go_live_date(factory)
    scan_since = ("AND (sc.sd IS NULL OR sc.sd >= DATE %s)" % lr._lit(d)) if d else ""
    return (
        "WITH " + _cal_fix_sql(factory) + ", "
        "fp AS (SELECT process_id AS pid, i_factory_code AS pf, i_code AS pc, line_id AS lid, line_i_factory_code AS lf "
        "FROM public.t_md_process WHERE final_yn IN ('Y') AND i_state NOT IN ('DELETED') AND i_factory_code = {f}), "
        "li AS (SELECT DISTINCT ON (line_id, i_factory_code) line_id AS lid, i_factory_code AS lf, i_code AS lc "
        "FROM public.t_md_line ORDER BY line_id, i_factory_code, i_code), "
        # Thieu gio -> tr NULL (khong xet chong, nhu core). tsrange(NULL, NULL) la khoang VO HAN -> se chong moi doan
        "j AS (SELECT fx.id, li.lid, li.lc, fx.d, fx.sh, fp.pid, fp.pc, fx.wt::numeric AS wt, fx.ok, fx.rule, fx.excl, "
        "fx.fm, fx.frm, fx.fok, CASE WHEN fx.fs IS NOT NULL AND fx.fe IS NOT NULL THEN tsrange(fx.fs, fx.fe) END AS tr "
        "FROM fx JOIN fp ON fp.pid = fx.pid AND fp.pf = fx.pf JOIN li ON li.lid = fp.lid AND li.lf = fp.lf), "
        "o AS (SELECT DISTINCT a.lid, a.d, a.sh, a.pid FROM j a JOIN j b ON b.lid = a.lid AND b.d = a.d AND b.sh = a.sh "
        "AND b.pid = a.pid AND a.id < b.id WHERE a.fok AND b.fok AND a.tr && b.tr), "
        "g AS (SELECT j.lid, min(j.lc) AS lc, j.d, j.sh, j.pid, min(j.pc) AS pc, "
        "round(sum(j.fm) FILTER (WHERE j.fok), {rd}) AS m, round(sum(j.frm) FILTER (WHERE j.fok), {rd}) AS rm, "
        "count(*) FILTER (WHERE j.fok) AS n, count(*) FILTER (WHERE NOT j.excl AND NOT j.fok) AS ni, "
        "sum(j.fm) FILTER (WHERE j.fok) > {day} AS o24, round(sum(j.wt) FILTER (WHERE j.ok) / 60, {rd}) AS raw_m, "
        "count(j.rule) - count(*) FILTER (WHERE j.rule = {mo}) AS nfix "
        "FROM j GROUP BY j.lid, j.d, j.sh, j.pid HAVING count(*) FILTER (WHERE j.fok) > 0), "
        # Quet dem: gio VN ngoai [06:00, 18:00), ngay san xuat = gio VN - 6 gio
        "sc AS MATERIALIZED (SELECT workstation_id AS wsid, workstation_i_factory_code AS wf, "
        "i_scan_time + make_interval(hours => {tz}) AS vn, i_scan_date AS sdd FROM public.t_production_scan "
        "WHERE final_yn IN ('Y') AND i_state NOT IN ('DELETED') AND i_cancel_time IS NULL AND i_reflect IN ('Y')), "
        "ns AS (SELECT DISTINCT li.lid, (sc.vn - interval '6 hours')::date AS d FROM (SELECT sc.*, sc.sdd::date AS sd "
        "FROM sc) sc JOIN public.t_md_work_station ws ON ws.workstation_id = sc.wsid AND ws.i_factory_code = sc.wf "
        "JOIN public.t_md_process pr ON pr.process_id = ws.process_id AND pr.i_factory_code = ws.pr_i_factory_code "
        "JOIN li ON li.lid = pr.line_id AND li.lf = pr.line_i_factory_code "
        "WHERE NOT (sc.vn::time >= time '06:00' AND sc.vn::time < time '18:00') {scan_since}), "
        "nc AS (SELECT DISTINCT j.lid, j.d FROM j WHERE j.fok "
        "AND j.tr && tsrange(j.d + time '18:00', j.d + time '06:00' + interval '1 day')), "
        "k AS (SELECT g.lid, g.lc, g.d, g.sh, g.pid, g.pc, g.m, g.rm, g.n, g.ni, (o.lid IS NOT NULL) AS ov, g.o24, "
        "g.raw_m, g.nfix, (ns.lid IS NOT NULL AND nc.lid IS NULL) AS night FROM g "
        "LEFT JOIN o ON o.lid = g.lid AND o.d = g.d AND o.sh = g.sh AND o.pid = g.pid "
        "LEFT JOIN ns ON ns.lid = g.lid AND ns.d = g.d LEFT JOIN nc ON nc.lid = g.lid AND nc.d = g.d), "
        "c AS (SELECT line_id AS lid, line_code AS lc, date AS d, shift AS sh, final_process_id AS pid, "
        "final_process_code AS pc, round(minutes, {rd}) AS m, round(rest_minutes, {rd}) AS rm, segments AS n, "
        "invalid_segments AS ni, overlap AS ov, over_24h AS o24, round(raw_minutes, {rd}) AS raw_m, "
        "fixed_segments AS nfix, night_scan_no_calendar AS night FROM {s}.{t}), "
        "a AS (SELECT * FROM c EXCEPT ALL SELECT * FROM k), b AS (SELECT * FROM k EXCEPT ALL SELECT * FROM c) "
        "SELECT 'n|' || (SELECT count(*) FROM a) || '|' || (SELECT count(*) FROM b) "
        "UNION ALL (SELECT 'a|' || concat_ws(':', {cols}) FROM a ORDER BY 1 LIMIT {n}) "
        "UNION ALL (SELECT 'b|' || concat_ws(':', {cols}) FROM b ORDER BY 1 LIMIT {n})"
        .format(scan_since=scan_since, f=lr._lit(factory), rd=LINE_MIN_ROUND, s=SCHEMA, t=LINE_MIN_TABLE,
                n=STOCK_KEY_SHOW, day=LINE_MIN_DAY, tz=VN_UTC_HOURS, mo=lr._lit(CAL_AMBIG_RULE),
                cols=_show_cols("lid, lc, d, sh, pid, pc, m, rm, n, ni, ov, o24, raw_m, nfix, night")))


def _check_line_minutes(db: str, have: set, bad_type: set, stats, factory: str) -> list:
    """fact_line_work_minutes (B03v): mau so OEE line = lich process cuoi. Loi cua kho: khoa (line_id, date, shift)
    trung; line co lich ma khong co DUNG MOT process final con song (0 -> khong co mau so, >= 2 -> khong biet chon cai
    nao — kho khong doan); lech phep tinh lai doc lap tu raw. Chi dem/log: ca co lich hop le cua line ma process cuoi
    khong co lich hop le (ca do khong co mau so OEE line), ca co doan chong gio, ca qua 1440 phut, va he so "neu cong
    moi process" de ai doc thay vi sao khong duoc cong. B03v3: so tren la so DA SUA; log them so ca da sua theo luat
    (phut tho -> da sua) va line x ngay co quet dem ma khong co lich dem (co / khong co dong)."""
    errs = []
    t = LINE_MIN_TABLE
    r = _psql("SELECT count(*) || '|' || count(DISTINCT (line_id, date, shift)) FROM %s.%s" % (SCHEMA, t),
              db)[0].split("|")
    n_rows, n_keys = int(r[0]), int(r[1])
    if n_rows != n_keys:
        errs.append("%s trung (line_id, date, shift): %d dong thua" % (t, n_rows - n_keys))
    # So process final CON SONG cua moi line co lich — doc thang raw t_md_process, khong qua core_55
    multi = []
    if CAL_TABLE in have:
        multi = _psql("SELECT coalesce(l.lc, '<NULL>') || '(' || l.line_id || '): ' || count(p.process_id) "
                      "FROM (SELECT line_id, min(line_code) AS lc FROM {s}.{c} WHERE line_id IS NOT NULL GROUP BY line_id) l "
                      "LEFT JOIN public.t_md_process p ON p.line_id = l.line_id AND p.final_yn = 'Y' "
                      "AND p.i_state NOT IN ('DELETED') AND p.i_factory_code = {f} "
                      "GROUP BY l.line_id, l.lc HAVING count(p.process_id) <> 1 ORDER BY 1"
                      .format(s=SCHEMA, c=CAL_TABLE, f=lr._lit(factory)), db)
    if multi:
        errs.append("%s: line co lich ma khong co dung 1 process final (final_yn='Y', khong DELETED): %s"
                    % (t, _few(multi)))
    if t in bad_type:
        # Kieu cot lech da la loi o check_db; so sanh/EXCEPT tren cot sai kieu se lam ca --check vang loi psql
        if stats is not None:
            stats.update(line_min_rows=n_rows, line_min_multi_final=multi)
        return errs
    rows = _psql(CAL_CHECK_PLAN + _line_min_keys_sql(factory), db)
    head = rows[0].split("|")
    key_diff = (int(head[1]), int(head[2]))
    only_core = [x[2:] for x in rows[1:] if x.startswith("a|")]
    only_raw = [x[2:] for x in rows[1:] if x.startswith("b|")]
    if key_diff != (0, 0):
        errs.append("%s lech phep tinh lai doc lap (line_id:line_code:date:shift:final_process_id:final_process_code:"
                    "minutes:rest_minutes:segments:invalid_segments:overlap:over_24h:raw_minutes:fixed_segments:"
                    "night_scan_no_calendar): %d dong chi co o core%s; "
                    "%d dong chi co o raw%s" % (t, key_diff[0], " (%s)" % ", ".join(only_core) if only_core else "",
                                                key_diff[1], " (%s)" % ", ".join(only_raw) if only_raw else ""))
    r = _psql("SELECT count(*) FILTER (WHERE overlap) || '|' || count(*) FILTER (WHERE over_24h) || '|' "
              "|| count(*) FILTER (WHERE invalid_segments > 0) || '|' || round(coalesce(sum(minutes), 0), 1) FROM %s.%s"
              % (SCHEMA, t), db)[0].split("|")
    n_ov, n_24, n_inv, total = int(r[0]), int(r[1]), int(r[2]), decimal.Decimal(r[3])
    # Ca co lich hop le (bat ky process nao cua line) ma process cuoi khong co doan hop le nao -> ca do khong co mau
    # so OEE line. Kem so phut process cuoi ghi (ke ca doan sai) de thay vi sao: vd -720 phut = doan am bi loai
    miss, n_miss, factor = [], 0, None
    if CAL_TABLE in have and CAL_TABLE not in bad_type:
        miss = _psql("WITH s AS (SELECT DISTINCT line_id, date, shift FROM {s}.{c} WHERE fixed_is_valid "
                     "AND line_id IS NOT NULL), "
                     "m AS (SELECT s.line_id, s.date, s.shift FROM s LEFT JOIN {s}.{t} x ON x.line_id = s.line_id "
                     "AND x.date = s.date AND x.shift = s.shift WHERE x.line_id IS NULL) "
                     "SELECT (SELECT count(*) FROM m) || '|' || coalesce(l.lc, '<NULL>') || ' ' || m.date || ' ' || m.shift "
                     "|| ' (process cuoi: ' || coalesce(l.fm::text || ' phut ke ca doan sai', 'khong co doan') || ')' FROM m "
                     "LEFT JOIN LATERAL (SELECT min(c.line_code) AS lc, round(sum(c.minutes) FILTER (WHERE p.process_id "
                     "IS NOT NULL), 1) AS fm FROM {s}.{c} c LEFT JOIN public.t_md_process p ON p.process_id = c.process_id "
                     "AND p.final_yn = 'Y' AND p.i_state NOT IN ('DELETED') AND p.i_factory_code = {f} "
                     "WHERE c.line_id = m.line_id AND c.date = m.date AND c.shift = m.shift) l ON true "
                     "ORDER BY m.date, l.lc, m.shift LIMIT {n}"
                     .format(s=SCHEMA, c=CAL_TABLE, t=t, f=lr._lit(factory), n=STOCK_KEY_SHOW), db)
        n_miss = int(miss[0].split("|", 1)[0]) if miss else 0
        miss = [x.split("|", 1)[1] for x in miss]
        # He so "cong moi process cua line" / "process cuoi": chi de log, cho thay vi sao KHONG duoc cong
        allp = decimal.Decimal(_psql("SELECT coalesce(sum(c.fixed_minutes), 0) FROM {s}.{c} c WHERE c.fixed_is_valid "
                                     "AND EXISTS "
                                     "(SELECT 1 FROM {s}.{t} x WHERE x.line_id = c.line_id AND x.date = c.date "
                                     "AND x.shift = c.shift)".format(s=SCHEMA, c=CAL_TABLE, t=t), db)[0])
        factor = float(allp / total) if total else None
    big = _psql("SELECT coalesce(line_code, '<NULL>') || ' ' || date || ' ' || shift || ' ' || round(minutes, 1) "
                "FROM %s.%s WHERE over_24h ORDER BY date, line_code, shift LIMIT %d" % (SCHEMA, t, STOCK_KEY_SHOW), db)
    log.info("  %s.%s %d dong (line x ngay x ca), tong %s phut; neu cong moi process cua line se ra x%s", SCHEMA, t,
             n_rows, total, "%.2f" % factor if factor else "?")
    if n_miss:
        log.warning("  %s %d ca co lich hop le cua line ma process cuoi khong co doan hop le (khong co mau so OEE "
                    "line): %s", t, n_miss, ", ".join(miss))
    if n_ov:
        log.warning("  %s %d ca co doan chong gio (khong gop, overlap = true)", t, n_ov)
    if n_24:
        log.warning("  %s %d ca cong qua %d phut (over_24h = true, khai lap?): %s", t, n_24, LINE_MIN_DAY,
                    ", ".join(big))
    if n_inv:
        log.info("  %s %d ca co doan sai cua process cuoi (khong vao minutes)", t, n_inv)
    # B03v3: ca da sua o process cuoi theo tung luat + phut tho -> da sua (mau so OEE line doi bao nhieu)
    fixed, fixed_min = {}, None
    if CAL_TABLE in have and CAL_TABLE not in bad_type:
        for row in _psql("SELECT c.fix_rule || '|' || count(DISTINCT (c.line_id, c.date, c.shift)) FROM {s}.{c} c "
                         "JOIN {s}.{t} x ON x.line_id = c.line_id AND x.date = c.date AND x.shift = c.shift "
                         "AND x.final_process_id = c.process_id WHERE c.fix_rule <> {mo} GROUP BY c.fix_rule "
                         "ORDER BY 1".format(s=SCHEMA, c=CAL_TABLE, t=t, mo=lr._lit(CAL_AMBIG_RULE)), db):
            name, n = row.split("|")
            fixed[name] = int(n)
    r = _psql("SELECT count(*) || '|' || round(coalesce(sum(raw_minutes), 0), 1) || '|' "
              "|| round(coalesce(sum(minutes), 0), 1) || '|' || count(*) FILTER (WHERE overlap) FROM %s.%s "
              "WHERE fixed_segments > 0" % (SCHEMA, t), db)[0].split("|")
    fixed_min = (int(r[0]), decimal.Decimal(r[1]), decimal.Decimal(r[2]))
    log.info("  %s ca da sua (B03v3) o process cuoi: %s — %d ca, phut tho %s -> da sua %s, con chong gio %s", t,
             ", ".join("%s %d" % kv for kv in sorted(fixed.items())) or "0", fixed_min[0], fixed_min[1], fixed_min[2],
             r[3])
    # Luat d: line x ngay co quet dem ma khong co lich dem — co tren dong, va line x ngay khong co dong nao
    night = None
    if "fact_production_scan" in have and "fact_production_scan" not in bad_type:
        r = _psql("WITH ns AS (SELECT DISTINCT line_id, (scan_time + interval '1 hour')::date AS date "
                  "FROM {s}.fact_production_scan WHERE line_id IS NOT NULL AND NOT ((scan_time + interval '7 hours')::time "
                  "BETWEEN time '06:00' AND time '17:59:59.999999')), "
                  "x AS (SELECT line_id, date, bool_or(night_scan_no_calendar) AS fl FROM {s}.{t} GROUP BY line_id, date) "
                  "SELECT count(*) FILTER (WHERE x.fl) || '|' || count(*) FILTER (WHERE x.line_id IS NULL) || '|' "
                  "|| (SELECT count(*) FROM {s}.{t} WHERE night_scan_no_calendar) FROM ns "
                  "LEFT JOIN x ON x.line_id = ns.line_id AND x.date = ns.date".format(s=SCHEMA, t=t), db)[0].split("|")
        night = (int(r[0]), int(r[1]), int(r[2]))
        if night[0] or night[1]:
            log.warning("  %s quet dem 18:00-06:00 khong co lich dem: %d line x ngay co dong (night_scan_no_calendar, "
                        "%d dong — OEE line phai kem canh bao), %d line x ngay khong co dong nao", t, night[0],
                        night[2], night[1])
    if stats is not None:
        stats.update(line_min_rows=n_rows, line_min_multi_final=multi, line_min_key_diff=key_diff,
                     line_min_missing=n_miss, line_min_overlap=n_ov, line_min_over_24h=n_24,
                     line_min_invalid_shifts=n_inv, line_min_factor=factor, line_min_fixed=fixed,
                     line_min_fixed_minutes=fixed_min, line_min_night=night)
    return errs


def _insp_keys_sql(factory: str) -> str:
    """Tinh lai vat tu / NCC / loai nhap cua TUNG lan kiem tu raw, DOC LAP voi core_60 va fact_filter / INSP_FILTER /
    FACT_DATE: loc DELETED bang NOT IN trong CTE MATERIALIZED, moc go-live so tren timestamp (khong ::date), duong ke
    hoach va duong nhan la hai CTE rieng (core_60 noi mot lan bang CASE tren khoa). EXCEPT ALL hai chieu tren
    (src_id, material_code, partner_code, move_type, material_source, inspect_kind, plan_id, parent_src_id, unit,
    material_id, material_name, pur_order_no, partner_id — B40b; first_time, first_date, action, app_status, sorted_qty,
    first_ng — B40g: ngay VN bang AT TIME ZONE, first_ng bang CASE tren ng_qty (B40g3), khong qua bieu thuc +7 gio /
    coalesce cua core; date — B40h: ngay VN cua inspection_time cung cach)."""
    d = go_live_date(factory)
    # B40b vong 2: moc la 00:00 NGAY VN = 17:00 UTC hom truoc (inspection_time la UTC); so tren timestamp, khong qua
    # bieu thuc +7 gio ::date cua FACT_DATE -> van doc lap voi core
    since = (" AND (x.ts IS NULL OR x.ts >= %s::timestamp - interval '7 hours')" % lr._lit(d)) if d else ""
    return (
        "WITH r AS MATERIALIZED (SELECT inspection_id AS id, i_factory_code AS f, inspection_time AS ts, "
        "i_dte_log_i AS lg, ng_qty AS nq FROM public.t_inspection_gr_result WHERE i_state NOT IN ('DELETED')), "
        # B09c2b6: lan kiem co dong nhan cua nhan / dot in DELETED (dli) bi bo khi KHONG co dong ke hoach (hp). Viet
        # tay ('DELETED' IN (...) + anti-join), KHONG goi label_dead: bo dieu kien o INSP_FILTER thi phai lech
        "dli AS (SELECT DISTINCT q.inspection_id AS id, q.i_factory_code AS f FROM public.t_inspection_gr_label_result q "
        "JOIN public.t_label t ON t.label_id = q.label_id AND t.i_factory_code = q.label_factory_code "
        "LEFT JOIN public.t_label_detail dt ON dt.label_detail_id = t.label_detail_id "
        "AND dt.i_factory_code = t.label_detail_factory_code WHERE 'DELETED' IN (t.i_state, dt.i_state)), "
        "hp AS (SELECT DISTINCT inspection_id AS id, i_factory_code AS f FROM public.t_inspection_gr_plan_result), "
        "w AS (SELECT x.id, x.f, x.lg, x.nq, x.ts FROM r x LEFT JOIN dli ON dli.id = x.id AND dli.f = x.f "
        "LEFT JOIN hp ON hp.id = x.id AND hp.f = x.f WHERE (dli.id IS NULL OR hp.id IS NOT NULL){since}), "
        # Don vi: uom DELETED khong dung (viet NOT IN, core_60 viet <>); chuoi rong -> NULL bang CASE (core: nullif).
        # NOT IN ('DELETED') CO Y viet tay, khong lay tu STATE_LIVE / CATALOG_ROW_FILTER: --check phai doc lap voi
        # core de bat loi cua chinh hang do (test_build_core ca "insp: --check doc lap" cam STATE_LIVE). Nghia
        # giong <> 'DELETED' ke ca i_state NULL (NULL NOT IN -> NULL -> loai), nen khong lech so voi core.
        "uo AS (SELECT i_uom_id AS uid, i_factory_code AS uf, CASE WHEN btrim(i_code) = '' THEN NULL "
        "ELSE upper(btrim(i_code)) END AS un FROM public.t_md_uom WHERE i_state NOT IN ('DELETED')), "
        "mm AS (SELECT x.i_material_master_id AS mid, x.i_factory_code AS mf, x.i_code AS mc, x.i_name AS mn, uo.un "
        "FROM public.t_md_material_master x LEFT JOIN uo ON uo.uid = x.i_main_unit AND uo.uf = x.main_i_factory_code), "
        "pl AS (SELECT pr.inspection_id AS id, pr.i_factory_code AS f, g.i_gr_plan_id AS gid, mm.mid, mm.mc, mm.mn, "
        "mm.un, pt.i_code AS pc, pt.i_partner_code_id AS pid, pu.pur_order_no AS po, "
        # B40g: action / duyet / so luong sau sorting nam o ket qua ke hoach
        "pr.action AS act, pr.app_status AS ast, pr.sorted_qty AS sq, "
        "CASE WHEN pu.i_gr_plan_id IS NOT NULL THEN 'purchase' WHEN pg.i_gr_plan_id IS NOT NULL "
        "THEN 'production' END AS mt FROM public.t_inspection_gr_plan_result pr "
        "LEFT JOIN public.t_md_good_receipt_plan g ON g.i_gr_plan_id = pr.i_gr_plan_id AND g.i_factory_code = pr.gr_plan_factory_code "
        "LEFT JOIN mm ON mm.mid = g.material_id AND mm.mf = g.material_factory_code "
        "LEFT JOIN public.t_md_purchase_gr_plan pu ON pu.i_gr_plan_id = g.i_gr_plan_id AND pu.i_factory_code = g.i_factory_code "
        "LEFT JOIN public.t_md_production_gr_plan pg ON pg.i_gr_plan_id = g.i_gr_plan_id AND pg.i_factory_code = g.i_factory_code "
        "LEFT JOIN public.t_partner_code pt ON pt.i_partner_code_id = pu.supplier_id "
        "AND pt.i_factory_code = pu.supplier_factory_code), "
        "lb AS (SELECT lr.inspection_id AS id, lr.i_factory_code AS f, lr.gr_plan_inspection_id AS par, mm.mid, mm.mc, "
        "mm.mn, mm.un, pt.i_code AS pc, pt.i_partner_code_id AS pid FROM public.t_inspection_gr_label_result lr "
        "LEFT JOIN public.t_label l ON l.label_id = lr.label_id AND l.i_factory_code = lr.label_factory_code "
        "LEFT JOIN public.t_label_detail dt ON dt.label_detail_id = l.label_detail_id "
        "AND dt.i_factory_code = l.label_detail_factory_code "
        "LEFT JOIN mm ON mm.mid = dt.i_material_id AND mm.mf = dt.i_material_factory_code "
        "LEFT JOIN public.t_partner_code pt ON pt.i_partner_code_id = dt.i_supplier_id "
        "AND pt.i_factory_code = dt.supplier_factory_code), "
        # Duong nhan chi noi khi KHONG co dong ke hoach (lb.* NULL khi co ke hoach): lan kiem ke hoach co nhieu dong
        # nhan (tester B03f2b-2, t1) se nhan dong o day trong khi core ra 1 dong -> --check SAI gia
        "k AS (SELECT w.id, coalesce(pl.mc, lb.mc) AS mc, coalesce(pl.pc, lb.pc) AS pc, pl.mt, "
        "CASE WHEN pl.mid IS NOT NULL THEN 'gr_plan' WHEN lb.mid IS NOT NULL THEN 't_label' END AS ms, "
        "CASE WHEN pl.id IS NOT NULL THEN 'plan' WHEN lb.id IS NOT NULL THEN 'label' END AS ki, pl.gid AS pi, "
        "lb.par, coalesce(pl.un, lb.un) AS un, coalesce(pl.mid, lb.mid) AS mid, coalesce(pl.mn, lb.mn) AS mn, pl.po, "
        # B40b: id NCC (nguon canh ncc_kiem_nhap) — cung duong ke hoach / nhan nhu ma NCC
        "coalesce(pl.pid, lb.pid) AS pid, "
        # B40g: lan kiem dau. Gio VN = UTC -> Asia/Ho_Chi_Minh (khong DST). B40g3: first_ng = co mau NG (ng_qty > 0,
        # luat chu SP 30/09), khong theo action; ng NULL -> ELSE false (core viet coalesce). B40g4: Postgres xep NaN
        # LON HON moi so -> NaN > 0 la true; NaN khong phai mau NG -> false. B40g5: +Infinity cung khong phai so mau
        # dem duoc -> false; `< 'Infinity'` loai ca NaN (NaN > Infinity), phai doi CUNG core_60 de EXCEPT khong lech
        "w.lg AS ft, CAST(w.lg AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Ho_Chi_Minh' AS date) AS fd, pl.act, pl.ast, "
        "CAST(pl.sq AS numeric) AS sq, CASE WHEN w.nq > 0 AND w.nq < 'Infinity' THEN true ELSE false END AS ng, "
        # B40h(2): ngay kiem VN (cot date — nguon canh ncc_kiem_nhap) tinh doc lap bang AT TIME ZONE, khong qua
        # bieu thuc +7 gio cua core_60: lech ngay kiem SX / nhan truoc day lot vi chi so first_date
        "CAST(w.ts AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Ho_Chi_Minh' AS date) AS dt "
        "FROM w LEFT JOIN pl ON pl.id = w.id AND pl.f = w.f LEFT JOIN lb ON lb.id = w.id AND lb.f = w.f "
        "AND pl.id IS NULL), "
        "c AS (SELECT src_id AS id, material_code AS mc, partner_code AS pc, move_type AS mt, material_source AS ms, "
        "inspect_kind AS ki, plan_id AS pi, parent_src_id AS par, unit AS un, material_id AS mid, material_name AS mn, "
        "pur_order_no AS po, partner_id AS pid, first_time AS ft, first_date AS fd, action AS act, "
        "app_status AS ast, sorted_qty AS sq, first_ng AS ng, date AS dt FROM {s}.{t}), "
        "a AS (SELECT * FROM c EXCEPT ALL SELECT * FROM k), b AS (SELECT * FROM k EXCEPT ALL SELECT * FROM c) "
        "SELECT 'n|' || (SELECT count(*) FROM a) || '|' || (SELECT count(*) FROM b) "
        "UNION ALL (SELECT 'a|' || concat_ws(':', {cols}) FROM a ORDER BY 1 LIMIT {n}) "
        "UNION ALL (SELECT 'b|' || concat_ws(':', {cols}) FROM b ORDER BY 1 LIMIT {n})"
        .format(since=since, s=SCHEMA, t=INSP_TABLE, n=STOCK_KEY_SHOW,
                cols=_show_cols("id, mc, pc, mt, ms, ki, pi, par, un, mid, mn, po, pid, ft, fd, act, ast, sq, ng, dt")))


def _check_inspection(db: str, bad_type: set, stats, factory: str = "") -> list:
    """fact_inspection. Loi cua kho: src_id trung, lech phep tinh lai doc lap vat tu / NCC / loai nhap (B03f2b-2),
    inspect_kind la. ng_qty > qty, thieu ngay kiem, dong purchase thieu NCC, vat tu / NCC cua ke hoach khac cua nhan
    nhap theo ke hoach do (qua t_good_receipt_result) la du lieu MES -> log."""
    errs = []
    r = _psql("SELECT count(*) - count(DISTINCT src_id) FROM %s.%s" % (SCHEMA, INSP_TABLE), db)[0]
    if int(r):
        errs.append("%s trung src_id: %s dong thua" % (INSP_TABLE, r))
    kinds, msrc = {}, {}
    for row in _psql("SELECT coalesce(inspect_kind, '<NULL>') || '|' || coalesce(material_source, '<NULL>') || '|' "
                     "|| count(*) FROM %s.%s GROUP BY inspect_kind, material_source" % (SCHEMA, INSP_TABLE), db):
        k, s, n = row.split("|")
        kinds[k] = kinds.get(k, 0) + int(n)
        msrc[s] = msrc.get(s, 0) + int(n)
    odd = sorted(k for k in kinds if k not in INSP_KINDS)
    if odd:
        errs.append("%s co inspect_kind la: %s" % (INSP_TABLE, ", ".join("%s (%d dong)" % (k, kinds[k]) for k in odd)))
    # Kieu cot lech (vd material_id thanh text) da la loi o check_db; EXCEPT / so sanh bigint voi text se lam ca --check
    # vang loi psql -> bo phep so doc lap va phep so ke hoach vs nhan (B03f2c, nhu fact_maintenance)
    key_diff = drift = None
    if INSP_TABLE not in bad_type:
        rows = _psql(_insp_keys_sql(factory), db)
        head = rows[0].split("|")
        key_diff = (int(head[1]), int(head[2]))
        only_core = [x[2:] for x in rows[1:] if x.startswith("a|")]
        only_raw = [x[2:] for x in rows[1:] if x.startswith("b|")]
        if key_diff != (0, 0):
            errs.append("%s lech phep tinh lai doc lap (src_id:material_code:partner_code:move_type:material_source:"
                        "inspect_kind:plan_id:parent_src_id:unit:material_id:material_name:pur_order_no:partner_id:"
                        "first_time:first_date:action:app_status:sorted_qty:first_ng:date): %d dong chi co o "
                        "core%s; %d dong chi co o raw%s"
                        % (INSP_TABLE, key_diff[0], " (%s)" % ", ".join(only_core) if only_core else "", key_diff[1],
                           " (%s)" % ", ".join(only_raw) if only_raw else ""))
    # Nhap mua ma khong ra NCC: raw 20/09 0 dong ca hai nha may; san xuat khong co NCC la dung
    by_move = {}
    for row in _psql("SELECT coalesce(move_type, '<NULL>') || '|' || count(*) || '|' || count(partner_code) FROM %s.%s "
                     "GROUP BY move_type" % (SCHEMA, INSP_TABLE), db):
        mt, n, npt = row.split("|")
        by_move[mt] = (int(n), int(npt))
    no_partner = by_move.get("purchase", (0, 0))[0] - by_move.get("purchase", (0, 0))[1]
    if no_partner:
        log.warning("  %s %d lan kiem nhap mua khong ra NCC", INSP_TABLE, no_partner)
    # Duong ke hoach vs nhan cua cac lan nhap theo ke hoach do: raw 20/09 lech vat tu 0, lech NCC 0. Lech -> MES ghi
    # nhan khac vat tu/NCC ke hoach; kho van giu vat tu ke hoach (luat 23/09), chi dem de nguoi doc biet.
    if INSP_TABLE not in bad_type:
        r = _psql("WITH lm AS (SELECT DISTINCT g.i_gr_plan_id AS pid, dt.i_material_id AS mid, pt.i_code AS pc "
                  "FROM public.t_good_receipt_result g JOIN public.t_label l ON l.label_id = g.label_id "
                  "AND l.i_factory_code = g.label_factory_code JOIN public.t_label_detail dt "
                  "ON dt.label_detail_id = l.label_detail_id AND dt.i_factory_code = l.label_detail_factory_code "
                  "LEFT JOIN public.t_partner_code pt ON pt.i_partner_code_id = dt.i_supplier_id "
                  "AND pt.i_factory_code = dt.supplier_factory_code WHERE g.gr_plan_factory_code = {f}) "
                  "SELECT count(DISTINCT c.src_id) FILTER (WHERE lm.pid IS NOT NULL) || '|' "
                  "|| count(DISTINCT c.src_id) FILTER (WHERE lm.mid IS DISTINCT FROM c.material_id AND lm.pid IS NOT NULL) "
                  "|| '|' || count(DISTINCT c.src_id) FILTER (WHERE c.partner_code IS NOT NULL AND lm.pc IS NOT NULL "
                  "AND lm.pc <> c.partner_code) FROM {s}.{t} c LEFT JOIN lm ON lm.pid = c.plan_id "
                  "WHERE c.inspect_kind = 'plan'".format(f=lr._lit(factory), s=SCHEMA, t=INSP_TABLE), db)[0].split("|")
        drift = tuple(int(x) for x in r)
        if drift[1] or drift[2]:
            log.warning("  %s %d/%d lan kiem theo ke hoach co nhan nhap khac vat tu, %d khac NCC (giu vat tu ke hoach)",
                        INSP_TABLE, drift[1], drift[0], drift[2])
    by_result = {}
    for row in _psql("SELECT coalesce(qc_result, '<NULL>') || '|' || count(*) FROM %s.%s GROUP BY qc_result "
                     "ORDER BY qc_result" % (SCHEMA, INSP_TABLE), db):
        k, n = row.split("|")
        by_result[k] = int(n)
    n_date = int(_psql("SELECT count(*) FILTER (WHERE date IS NULL) FROM %s.%s" % (SCHEMA, INSP_TABLE), db)[0])
    n_ng = None
    if INSP_TABLE not in bad_type:
        n_ng = int(_psql("SELECT count(*) FILTER (WHERE ng_qty > qty) FROM %s.%s" % (SCHEMA, INSP_TABLE), db)[0])
        if n_ng:
            log.warning("  %s %d lan kiem ng_qty > qty (giu nguyen so MES)", INSP_TABLE, n_ng)
    if n_date:
        log.warning("  %s %d lan kiem khong co inspection_time (date NULL)", INSP_TABLE, n_date)
    first = None
    if INSP_TABLE not in bad_type:
        first = _check_insp_first(db, factory)
    if stats is not None:
        stats.update(inspection_by_result=by_result, inspection_date_null=n_date, inspection_ng_gt_qty=n_ng,
                     inspection_kind=kinds, inspection_material_source=msrc, inspection_key_diff=key_diff,
                     inspection_by_move=by_move, inspection_purchase_no_partner=no_partner, inspection_label_drift=drift)
        if first is not None:
            stats.update(first)
    log.info("  %s theo qc_result: %s", INSP_TABLE, ", ".join("%s %d" % kv for kv in sorted(by_result.items())) or "-")
    log.info("  %s theo loai: %s; nguon vat tu: %s; theo move_type (dong/co NCC): %s; ke hoach vs nhan nhap (co nhan/"
             "khac vat tu/khac NCC): %s", INSP_TABLE, ", ".join("%s %d" % kv for kv in sorted(kinds.items())) or "-",
             ", ".join("%s %d" % kv for kv in sorted(msrc.items())) or "-",
             ", ".join("%s %d/%d" % ((k,) + v) for k, v in sorted(by_move.items())) or "-",
             "%d/%d/%d" % drift if drift else "? (kieu cot lech)")
    return errs


def _check_insp_first(db: str, factory: str) -> dict:
    """B40g: lan kiem dau va ket qua cuoi cua lo lan dau NG — chi log, khong phai loi cua kho (so MES ghi).
    Ty le (luat chu SP 30/09, B40g2): lo lan dau NG co ket qua / lo co qc_result, theo first_date, luon kem bang ket qua
    cuoi — PASS cuoi cung khong noi gi ve chat luong lan dau. Tu so chi dem lo first_ng CO qc_result de ty le luon
    <= 100%; lo first_ng ma qc NULL log rieng. GR vuot sorted_qty = nhap nhieu hon so con lai sau sorting -> WARNING
    (TMS 28/09: 348, 1012) — chi canh bao, khong sua so (luat 30/09). Moc go-live van cat theo inspection_time; dem
    lan kiem ma cat theo first_date se cho ket qua khac."""
    st = SCHEMA + "." + INSP_TABLE
    ng, res = (int(x) for x in _psql("SELECT count(*) FILTER (WHERE first_ng AND qc_result IS NOT NULL) || '|' || "
                                     "count(*) FILTER (WHERE qc_result IS NOT NULL) FROM %s" % st, db)[0].split("|"))
    # B40g3: first_ng theo ng_qty, khong theo action -> hai nhom lech nhau chi log (so MES ghi, khong phai loi kho)
    ng_no_res = _psql("SELECT src_id::text FROM %s WHERE first_ng AND qc_result IS NULL ORDER BY src_id" % st, db)
    act_no_ng = _psql("SELECT src_id::text FROM %s WHERE action IS NOT NULL AND coalesce(ng_qty, 0) <= 0 "
                      "ORDER BY src_id" % st, db)
    # B40g4: ng_qty NaN -> first_ng false (core_60); chi dem de biet MES co ghi NaN (raw 30/09: 0 dong). B40g5: them
    # +Infinity (cung first_ng false); `>= 'Infinity'` bat ca NaN vi Postgres xep NaN tren Infinity
    ng_nan = _psql("SELECT src_id::text FROM %s WHERE ng_qty >= 'Infinity' ORDER BY src_id" % st, db)
    outcome = {}
    for row in _psql(
            # REJECTED ma PASS la da PASS (luat 30/09) -> roi xuong cac nhanh duoi nhu lo PASS khac
            "SELECT k || '|' || count(*) FROM (SELECT CASE WHEN app_status = {rj} AND qc_result IS DISTINCT FROM "
            "{ps} THEN 'tu_choi_duyet' "
            "WHEN action = {rt} THEN 'tra_hang' "
            "WHEN action = {sp} AND qc_result = {ps} THEN 'pass_dac_cach' "
            "WHEN action = {so} AND qc_result = {ps} AND sorted_qty IS NOT NULL THEN 'pass_sau_sorting' "
            # B40g4: PASS con lai (khong action / SORTING chua co sorted) la PASS (luat 5) — dat SAU hai nhom PASS co
            # action de khong nuot dac cach / sorting da nhap; action la (ma khac) van roi xuong 'khac'
            "WHEN qc_result = {ps} AND (action IS NULL OR (action = {so} AND sorted_qty IS NULL)) THEN 'pass' "
            # lo theo nhan khong co action / sorted -> FAIL la ket qua cuoi, dat TRUOC 'cho' (FAIL + sorted NULL)
            "WHEN inspect_kind = {lb} AND qc_result = {fl} THEN 'khong_dat' "
            # cho: chua duyet xong (PLANNED) hoac da duyet ma chua nhap so luong sau sorting
            "WHEN qc_result = {pl} OR (qc_result = {fl} AND sorted_qty IS NULL) THEN 'cho' ELSE 'khac' END AS k "
            "FROM {t} WHERE first_ng) x GROUP BY k"
            .format(rj=lr._lit(INSP_APP_REJECTED), rt=lr._lit(INSP_ACT_RETURN), sp=lr._lit(INSP_ACT_SPECIAL),
                    so=lr._lit(INSP_ACT_SORTING), ps=lr._lit(INSP_QC_PASS), pl=lr._lit(INSP_QC_PLANNED),
                    fl=lr._lit(INSP_QC_FAIL), lb=lr._lit("label"), t=st), db):
        k, n = row.split("|")
        outcome[k] = int(n)
    # B40g5: mot lo qty / sorted_qty NaN hay +-Infinity lam ca tong thanh NaN / Infinity -> tong va dem sorted > qty
    # chi tren lo huu han, lo bi bo dem rieng (so MES giu nguyen trong kho). NULL van roi khoi sum nhu truoc.
    fin = "qty > '-Infinity' AND qty < 'Infinity' AND sorted_qty > '-Infinity' AND sorted_qty < 'Infinity'"
    # B40g6(3): sorted_qty < 0 khong phai so hang con lai (qty - (-5) thoi phong hao hut) -> bo khoi tong, dem rieng
    # (INFO, so MES giu nguyen). B40g6(4): lo qty NULL co trong n_sorted nhung roi khoi sum -> dem de dong log noi ro
    n_sorted, loss, n_neg, n_sneg, n_qnull = _psql(
        "SELECT count(*) || '|' || coalesce(sum(qty - sorted_qty) FILTER (WHERE {f}), 0) "
        "|| '|' || count(*) FILTER (WHERE sorted_qty > qty AND {g}) || '|' || count(*) FILTER (WHERE sorted_qty < 0) "
        "|| '|' || count(*) FILTER (WHERE qty IS NULL) FROM {t} WHERE sorted_qty IS NOT NULL"
        .format(f=fin + " AND sorted_qty >= 0", g=fin, t=st), db)[0].split("|")
    loss_bad = _psql("SELECT src_id::text FROM {t} WHERE sorted_qty IS NOT NULL AND NOT ({f}) ORDER BY src_id"
                     .format(f=fin, t=st), db)
    # Tong nhap theo ke hoach: GR DELETED khong phai hang da nhap. B40g3: GR khong co cot inspection_id -> so theo KE
    # HOACH, tong sorted_qty cua moi lan kiem cung ke hoach (kiem 2 lan sorted 50 + 40, GR 90 la dung); so tung lan
    # kiem voi tong GR cua ca ke hoach tung ra WARNING gia. Nhieu lan kiem noi bang '+' (tach lai o stats).
    over = _psql("WITH g AS (SELECT i_gr_plan_id AS gid, sum(i_good_receipt_qty) AS q FROM public.t_good_receipt_result "
                 "WHERE gr_plan_factory_code = {f} AND i_state <> 'DELETED' GROUP BY 1), "
                 "s AS (SELECT plan_id AS gid, sum(sorted_qty) AS sq, string_agg(src_id::text, '+' ORDER BY src_id) "
                 "AS ids, min(src_id) AS id0 FROM {t} WHERE sorted_qty IS NOT NULL AND plan_id IS NOT NULL GROUP BY 1) "
                 "SELECT s.ids || ' (nhap ' || g.q || ' > sorted ' || s.sq || ')' FROM s JOIN g ON g.gid = s.gid "
                 "WHERE g.q > s.sq ORDER BY s.id0".format(f=lr._lit(factory), t=st), db)
    golive = None
    d = go_live_date(factory)
    if d:
        early = int(_psql("SELECT count(*) FROM %s WHERE first_date < DATE '%s'" % (st, d), db)[0])
        late = int(_psql("SELECT count(*) FROM public.t_inspection_gr_result i WHERE %s AND i.i_factory_code = %s "
                         "AND (%s) IS NOT TRUE AND (i.i_dte_log_i + interval '7 hours')::date >= DATE '%s'"
                         % (_fact_base(INSP_TABLE), lr._lit(factory), _fact_go_live(INSP_TABLE, factory), d), db)[0])
        golive = (early, late)
        log.info("  %s %s moc go-live cat theo inspection_time: %d lan kiem giu lai co first_date truoc moc, %d lan "
                 "kiem bi cat co first_date tu moc (khong doi moc)", INSP_TABLE, factory, early, late)
    log.info("  %s %s lan dau NG: %d / %d lo co ket qua (%.1f%%)", INSP_TABLE, factory, ng, res,
             100.0 * ng / res if res else 0.0)
    if ng_no_res:
        log.info("  %s %s %d lo lan dau NG (ng_qty > 0) chua co qc_result, khong vao ty le: %s", INSP_TABLE, factory,
                 len(ng_no_res), _few(ng_no_res))
    if act_no_ng:
        log.info("  %s %s %d lo co action nhung ng_qty 0 / NULL, khong tinh lan dau NG: %s", INSP_TABLE, factory,
                 len(act_no_ng), _few(act_no_ng))
    if ng_nan:
        log.info("  %s %s %d lo ng_qty NaN / +Infinity, khong tinh lan dau NG: %s", INSP_TABLE, factory, len(ng_nan),
                 _few(ng_nan))
    log.info("  %s %s ket qua cuoi cua lo lan dau NG: %s", INSP_TABLE, factory,
             ", ".join("%s %d" % (k, outcome[k]) for k in INSP_OUTCOMES if k in outcome)
             + "".join(", %s %d" % (k, n) for k, n in sorted(outcome.items()) if k not in INSP_OUTCOMES) or "-")
    # Chu "khong huu han" thay vi in chu NaN / Infinity: dong nay la so tong nguoi doc chep lai
    log.info("  %s %s hao hut sau sorting: %s lo co sorted_qty, tong qty - sorted_qty = %s (bo %d lo qty / sorted_qty "
             "khong huu han%s; bo %s lo sorted_qty < 0; %s lo qty NULL khong cong), %s lo sorted_qty > qty", INSP_TABLE,
             factory, n_sorted, loss, len(loss_bad), ": " + _few(loss_bad) if loss_bad else "", n_sneg, n_qnull, n_neg)
    if int(n_sneg):
        log.info("  %s %s %s lo sorted_qty < 0 (so MES giu nguyen, khong tinh vao hao hut)", INSP_TABLE, factory,
                 n_sneg)
    if over:
        log.warning("  %s %s %d ke hoach co tong nhap (t_good_receipt_result) > tong sorted_qty cac lan kiem: %s",
                    INSP_TABLE, factory, len(over), _few(over))
    return dict(inspection_first_ng=(ng, res), inspection_outcome=outcome,
                inspection_sorted=(int(n_sorted), loss, int(n_neg)), inspection_sorted_bad=loss_bad,
                inspection_sorted_negative=int(n_sneg), inspection_sorted_qty_null=int(n_qnull),
                inspection_gr_over=[i for x in over for i in x.split(" ", 1)[0].split("+")],
                inspection_first_golive=golive, inspection_ng_no_result=ng_no_res,
                inspection_action_no_ng=act_no_ng, inspection_ng_nan=ng_nan)


def _qty_differs(a: str, b: str) -> bool:
    """Hai tong closing_qty (chuoi numeric cua Postgres) lech qua STOCK_QTY_TOL. NaN/Infinity khong so
    duoc bang tru -> so chuoi; NaN tu no da bi bao rieng."""
    try:
        da, db_ = decimal.Decimal(a), decimal.Decimal(b)
    except decimal.InvalidOperation:
        return a != b
    if not (da.is_finite() and db_.is_finite()):
        return a != b
    return abs(da - db_) > decimal.Decimal(str(STOCK_QTY_TOL))


def _stock_dm_join(factory: str, mid: str) -> str:
    """LEFT JOIN ma danh muc qua material_id cho --check (STOCK_DM_SCOPES). Dung doi_chieu_ky._DM_MA — CHUNG luat voi
    CTE dm cua core_70 (ban chep), nen phan nay KHONG doc lap: --check chi bat core_70 quen noi / noi sai cot."""
    # Tre: doi_chieu_ky -> check_api -> build_core; import o dau file la vong
    from app.dw import doi_chieu_ky as dk
    return " LEFT JOIN %s dm ON dm.i_material_id = %s AND dm.i_factory_code = %s" % (dk._DM_MA, mid, lr._lit(factory))


# Ma cua dong STOCK_DM_SCOPES sau _stock_dm_join: khong ra dung mot ma -> 'id:<material_id>' (material_id NULL -> '-')
STOCK_DM_CODE = "coalesce(dm.ma, 'id:' || %s, '-')"


def _raw_stock_sql(scope: str, cond: str, factory: str = "") -> str:
    """Mot nhanh UNION ALL cua --check: theo thang, so dong / tong closing_qty / so khoa / dong suy duoc don
    vi / dong van rong, cua mot bang raw qua dieu kien `cond`. Luat suy don vi viet lai DOC LAP voi core_70
    (nullif/coalesce thay vi CASE + JOIN ben kia): sua mot ben ma quen ben kia thi so khoa lech -> SAI.
    STOCK_DM_SCOPES dem khoa theo ma danh muc qua material_id cua nha may `factory`."""
    src = lr._q(STOCK_SOURCE[scope])
    loc = lr._q(STOCK_LOCATION[scope])
    rows, where = "public.%s k" % src, cond
    if scope in STOCK_LABEL_SCOPES:
        # Nhan trung trong thang: DISTINCT ON giu id nho nhat (core_70 dung row_number). Dong khong nhan co
        # them id vao khoa -> moi dong la mot nhom, khong bi khu.
        key = lr._q(STOCK_SOURCE[scope][2:] + "_id")
        rows = ("(SELECT DISTINCT ON (k.month, trim(k.label_no), CASE WHEN nullif(trim(k.label_no), '') IS NULL "
                "THEN k.%s END) k.month, k.material_id, k.material_code, k.%s, k.unit_id, k.closing_qty "
                "FROM public.%s k WHERE %s "
                "ORDER BY k.month, trim(k.label_no), CASE WHEN nullif(trim(k.label_no), '') IS NULL THEN k.%s END, k.%s) k"
                % (key, loc, src, cond, key, key))
        where = "true"
    elif scope == "supplier":
        key = lr._q(STOCK_SOURCE[scope][2:] + "_id")
        dk = ", ".join(STOCK_SUPPLIER_DEDUP_KEY)
        rows = ("(SELECT DISTINCT ON (%s) k.month, k.material_code, k.%s, k.unit_id, k.closing_qty FROM public.%s k "
                "WHERE %s ORDER BY %s, k.i_dte_log_i DESC, k.%s DESC) k" % (dk, loc, src, cond, dk, key))
        where = "true"
    join, cat, fill = "", "NULL::text", "NULL::text"
    if scope in STOCK_UNIT_FILL_SCOPES:
        # Buoc 1 — danh muc (B03y): cap (ma, don vi) KHAC NHAU cua danh muc khong DELETED tro duoc toi
        # t_md_uom khong DELETED qua khoa ngoai (i_main_unit, main_i_factory_code); ma nao dung mot cap -> dung.
        # core_70 dung JOIN + count(DISTINCT) + min(); o day DISTINCT roi count(*) de sai mot ben la lech.
        # `<>` giong STATE_LIVE va core_70 (B03z): i_state NULL cung bi bo (IS DISTINCT FROM thi giu -> lech).
        join = (" LEFT JOIN (SELECT d.code AS mc, max(d.u) AS u FROM (SELECT DISTINCT m.i_code AS code, "
                "upper(trim(uo.i_code)) AS u FROM public.t_md_material_master m, public.t_md_uom uo "
                "WHERE uo.i_uom_id = m.i_main_unit AND uo.i_factory_code = m.main_i_factory_code "
                "AND m.i_state <> 'DELETED' AND uo.i_state <> 'DELETED' AND nullif(trim(uo.i_code), '') IS NOT NULL) d "
                "GROUP BY d.code HAVING count(*) = 1) c ON c.mc = k.material_code")
        # Buoc 2 — don vi DUY NHAT cua vat tu tren cac dong khac cung scope; gom san theo ma -> noi khong
        # nhan dong
        join += (" LEFT JOIN (SELECT material_code AS mc, min(upper(trim(unit_id))) AS u FROM public.%s k WHERE %s "
                 "AND nullif(trim(unit_id), '') IS NOT NULL GROUP BY material_code "
                 "HAVING count(DISTINCT upper(trim(unit_id))) = 1) f ON f.mc = k.material_code" % (src, cond))
        cat, fill = "c.u", "coalesce(c.u, f.u)"
    mc = "k.material_code"
    if scope in STOCK_DM_SCOPES:
        join += _stock_dm_join(factory, "k.material_id")
        mc = STOCK_DM_CODE % "k.material_id"
    empty = "nullif(trim(k.unit_id), '') IS NULL"
    # Cot: scope|thang|dong|tong|khoa|suy duoc (tong)|van rong|suy tu danh muc
    return ("SELECT %s || '|' || coalesce(k.month, '<NULL>') || '|' || count(*) || '|' "
            "|| coalesce(sum(k.closing_qty::numeric)::text, '<NULL>') || '|' "
            "|| count(DISTINCT (%s, k.%s, coalesce(nullif(upper(trim(k.unit_id)), ''), %s, ''))) || '|' "
            "|| count(*) FILTER (WHERE %s AND %s IS NOT NULL) || '|' || count(*) FILTER (WHERE %s AND %s IS NULL) "
            "|| '|' || count(*) FILTER (WHERE %s AND %s IS NOT NULL) "
            "FROM %s%s WHERE %s GROUP BY k.month"
            % (lr._lit(scope), mc, loc, fill, empty, fill, empty, fill, empty, cat, rows, join, where))


def _stock_keys_sql(factory: str) -> str:
    """Tinh lai TUNG nhom fact_stock_month tu raw, DOC LAP voi core_70 va voi stock_filter /
    STOCK_SUPPLIER_DEDUP_KEY / _raw_stock_sql (B03z): moi luat viet lai mot lan nua bang cach khac — bo DELETED
    bang NOT IN, moc go-live bang `month !~ rx OR month >= moc`, khu nhan bang DISTINCT ON tren phan dong CO nhan
    + UNION ALL phan khong nhan, khu gia cong bang DISTINCT ON, don vi danh muc/line bang `min = max`. Hai cach
    viet cung mot luat ma lech nhau thi EXCEPT ra dong -> SAI; sua mot ben phai sua ca ben kia co chu dich."""
    d = go_live_date(factory)
    # NOT IN ('DELETED'): i_state NULL ra NULL -> bi bo, dung nhu `<>` cua STATE_LIVE
    live = "k.i_state NOT IN ('DELETED')"
    if d:
        live += " AND (k.month IS NULL OR k.month !~ %s OR k.month >= %s)" % (lr._lit(MONTH_RX), lr._lit(d[:7]))
    unit = "upper(btrim(coalesce(k.unit_id, '')))"
    parts = []
    for scope, src in STOCK_SOURCE.items():
        loc, key = lr._q(STOCK_LOCATION[scope]), lr._q(src[2:] + "_id")
        mc, dmj = "k.material_code", ""
        if scope in STOCK_DM_SCOPES:
            # Ma danh muc qua material_id (B09c2b2): khu nhan van theo (thang, nhan) nhu cu, chi doi ma cua dong
            mc, dmj = STOCK_DM_CODE % "k.material_id", _stock_dm_join(factory, "k.material_id")
        cols = "k.month, %s, k.%s AS loc, %s AS u, k.closing_qty::numeric AS q" % (mc, loc, unit)
        base = "FROM public.%s k%s WHERE %s" % (lr._q(src), dmj, live)
        if scope in STOCK_LABEL_SCOPES:
            lab = "nullif(btrim(k.label_no), '')"
            parts.append("SELECT %s, x.* FROM (SELECT DISTINCT ON (k.month, %s) %s %s AND %s IS NOT NULL ORDER BY "
                         "k.month, %s, k.%s) x UNION ALL SELECT %s, %s %s AND %s IS NULL"
                         % (lr._lit(scope), lab, cols, base, lab, lab, key, lr._lit(scope), cols, base, lab))
        elif scope == "supplier":
            dk = "k.month, k.material_code, k.supplier, k.production_supplier, coalesce(btrim(k.lot_no), ''), %s" % unit
            parts.append("SELECT %s, x.* FROM (SELECT DISTINCT ON (%s) %s %s ORDER BY %s, k.i_dte_log_i DESC, "
                         "k.%s DESC) x" % (lr._lit(scope), dk, cols, base, dk, key))
        else:
            parts.append("SELECT %s, %s %s" % (lr._lit(scope), cols, base))
    fill = ", ".join(lr._lit(s) for s in STOCK_UNIT_FILL_SCOPES)
    return (
        "WITH r (scope, month, material_code, loc, u, q) AS (%s), "
        # danh muc: ma -> don vi neu MOI dong danh muc song tro toi uom song cung ra mot don vi
        "cat AS (SELECT m.i_code AS mc, CASE WHEN min(upper(btrim(uo.i_code))) = max(upper(btrim(uo.i_code))) "
        "THEN min(upper(btrim(uo.i_code))) END AS u FROM public.t_md_material_master m JOIN public.t_md_uom uo "
        "ON (uo.i_uom_id, uo.i_factory_code) = (m.i_main_unit, m.main_i_factory_code) "
        "WHERE m.i_state NOT IN ('DELETED') AND uo.i_state NOT IN ('DELETED') AND btrim(uo.i_code) <> '' "
        "GROUP BY m.i_code), "
        "lin AS (SELECT material_code AS mc, CASE WHEN min(u) = max(u) THEN min(u) END AS u FROM r "
        "WHERE scope IN (%s) AND u <> '' GROUP BY material_code), "
        "f AS (SELECT r.scope, r.month, r.material_code, r.loc, "
        "CASE WHEN r.scope IN (%s) AND r.u = '' THEN coalesce(cat.u, lin.u, '') ELSE r.u END AS unit, "
        "(r.scope IN (%s) AND r.u = '' AND coalesce(cat.u, lin.u) IS NOT NULL) AS filled, r.q FROM r "
        "LEFT JOIN cat ON cat.mc = r.material_code LEFT JOIN lin ON lin.mc = r.material_code), "
        "g AS (SELECT scope::text, month, material_code, loc, unit, count(*) AS n, round(sum(q), %d) AS q, "
        "bool_or(filled) AS filled FROM f GROUP BY scope, month, material_code, loc, unit), "
        "c AS (SELECT scope, month, material_code, location, unit, src_rows, round(closing_qty, %d), unit_filled "
        "FROM %s.%s), "
        "a AS (SELECT * FROM c EXCEPT SELECT * FROM g), b AS (SELECT * FROM g EXCEPT SELECT * FROM c) "
        "SELECT 'n|' || (SELECT count(*) FROM a) || '|' || (SELECT count(*) FROM b) "
        "UNION ALL (SELECT 'a|' || concat_ws(':', %s) FROM a ORDER BY 1 LIMIT %d) "
        "UNION ALL (SELECT 'b|' || concat_ws(':', %s) FROM b ORDER BY 1 LIMIT %d)"
        % (" UNION ALL ".join(parts), fill, fill, fill, STOCK_KEY_ROUND, STOCK_KEY_ROUND, SCHEMA, STOCK_TABLE,
           _show_cols("scope, month, material_code, location, unit, src_rows, round, unit_filled"), STOCK_KEY_SHOW,
           _show_cols("scope, month, material_code, loc, unit, n, q, filled"), STOCK_KEY_SHOW))


def _show_cols(cols: str) -> str:
    # concat_ws bo qua NULL -> cot NULL lam lech vi tri; ghi ro <NULL>
    return ", ".join("coalesce(%s::text, '<NULL>')" % c.strip() for c in cols.split(","))


def _check_stock_keys(db: str, factory: str, stats) -> list:
    """EXCEPT hai chieu giua fact_stock_month va phep tinh lai doc lap (_stock_keys_sql) tren (scope, month,
    material_code, location, unit, src_rows, closing_qty lam tron, unit_filled). Bat thu cac phep dem tong theo
    thang khong bat: doi don vi da suy (tong khong doi), doi src_rows giua hai nhom, unit_filled sai chieu."""
    rows = _psql(_stock_keys_sql(factory), db)
    head = rows[0].split("|")
    n_core, n_raw = int(head[1]), int(head[2])
    only_core = [r[2:] for r in rows[1:] if r.startswith("a|")]
    only_raw = [r[2:] for r in rows[1:] if r.startswith("b|")]
    if stats is not None:
        stats["stock_key_diff"] = (n_core, n_raw)
    if n_core or n_raw:
        return ["%s lech phep tinh lai doc lap (scope:thang:vat tu:noi:don vi:src_rows:closing_qty:unit_filled): "
                "%d nhom chi co o core%s; %d nhom chi co o raw%s"
                % (STOCK_TABLE, n_core, " (%s)" % ", ".join(only_core) if only_core else "", n_raw,
                   " (%s)" % ", ".join(only_raw) if only_raw else "")]
    return []


def _check_stock(db: str, bad_type: set, stats, factory: str = "") -> list:
    """fact_stock_month gom dong -> khong dem dong 1-1 voi raw duoc. Thay vao do, theo scope x thang:
    sum(src_rows) phai bang so dong raw, sum(closing_qty) bang tong raw, so dong core bang so khoa raw (qua
    CUNG stock_filter(factory): bo DELETED + thang truoc moc go-live). Moi tong o day deu theo scope (khong
    bao gio co tong ton chung). Loi cua kho: lech raw, thieu scope, trung khoa, is_latest sai, NaN, unit_filled
    sai cho. Ton am/0, don vi rong/la, dong bi moc go-live loai, nhom trung y het o line la so MES -> log."""
    errs = []
    t = STOCK_TABLE
    cond = stock_filter(factory)
    r = _psql("SELECT count(*) - count(DISTINCT (scope, month, material_code, location, unit)) FROM %s.%s"
              % (SCHEMA, t), db)[0]
    if int(r):
        # Khoa trung = mot nhom bi tach hai dong (vd GROUP BY sai) -> cau hoi "ton vat tu X" ra hai so
        errs.append("%s trung (scope, month, material_code, location, unit): %s dong thua" % (t, r))
    if t in bad_type:
        # closing_qty/src_rows/is_latest sai kieu thi sum()/loc duoi day se loi -> loi kieu da duoc bao
        return errs
    core = {}
    for row in _psql("SELECT coalesce(scope, '<NULL>') || '|' || coalesce(month, '<NULL>') || '|' || count(*) || '|' "
                     "|| coalesce(sum(src_rows), 0) || '|' || coalesce(sum(closing_qty)::text, '<NULL>') "
                     "FROM %s.%s GROUP BY scope, month" % (SCHEMA, t), db):
        sc, m, n, n_src, s = row.split("|")
        core.setdefault(sc, {})[m] = (int(n), int(n_src), s)
    odd = sorted(set(core) - set(STOCK_SOURCE))
    if odd:
        errs.append("%s co scope la: %s" % (t, ", ".join(odd)))
    # Bon bang raw trong MOT lenh psql (moi lenh la mot `docker exec`, ~0,3 giay)
    raw_all = {}
    filled, still_empty, from_cat = {}, {}, {}
    for row in _psql(" UNION ALL ".join(_raw_stock_sql(scope, cond, factory) for scope in STOCK_SOURCE), db):
        sc, m, n, s, n_key, n_fill, n_empty, n_cat = row.split("|")
        raw_all.setdefault(sc, {})[m] = (int(n), s, int(n_key))
        filled[sc] = filled.get(sc, 0) + int(n_fill)
        still_empty[sc] = still_empty.get(sc, 0) + int(n_empty)
        from_cat[sc] = from_cat.get(sc, 0) + int(n_cat)
    # Tach nguon suy (B03y): danh muc thang truoc, phan con lai la tu dong line khac cua cung vat tu
    from_line = {sc: filled[sc] - from_cat.get(sc, 0) for sc in filled}
    for sc in sorted(filled):
        if filled[sc] or still_empty[sc]:
            # Thu tu chu san pham 21/09: danh muc -> don vi duy nhat tren line -> rong. Con rong = vat tu
            # khong co don vi danh muc duy nhat va khong co / co hon mot don vi tren line -> khong doan
            log.log(logging.WARNING if still_empty[sc] else logging.INFO,
                    "  %s scope=%s: %d dong raw don vi rong da suy don vi (danh muc %d, line %d), %d dong van rong",
                    t, sc, filled[sc], from_cat.get(sc, 0), from_line[sc], still_empty[sc])
    # Dong bi moc go-live loai (theo scope x thang): khong loi, nhung phai in ra de khong mat dau
    before = {}
    mark = GO_LIVE_MONTH.get(factory)
    if mark:
        for row in _psql(" UNION ALL ".join(
                "SELECT %s || '|' || k.month || '|' || count(*) FROM public.%s k WHERE %s AND k.month ~ %s "
                "AND k.month < %s GROUP BY k.month" % (lr._lit(scope), lr._q(src), STOCK_FILTER, lr._lit(MONTH_RX),
                                                       lr._lit(mark))
                for scope, src in STOCK_SOURCE.items()), db):
            sc, m, n = row.split("|")
            before.setdefault(sc, {})[m] = int(n)
        for sc, months in sorted(before.items()):
            log.info("  %s scope=%s: bo %d dong raw truoc moc go-live %s (%s)", t, sc, sum(months.values()), mark,
                     ", ".join("%s %d dong" % kv for kv in sorted(months.items())))
    # Nhan trung trong thang (scope ghi theo nhan): so nhan, so dong bi bo, va so nhan ma cac dong KHAC noi
    # dung (vat tu/noi/bin/so luong/don vi) — van chi giu mot dong, nhung phai canh bao rieng: khi do dong
    # bi bo mang so khac, khong con la "ghi hai lan"
    label_dup = {}
    for scope in STOCK_LABEL_SCOPES:
        src = STOCK_SOURCE[scope]
        r = _psql("SELECT count(*) || '|' || coalesce(sum(n - 1), 0) || '|' || count(*) FILTER (WHERE nv > 1) "
                  "FROM (SELECT count(*) AS n, count(DISTINCT (k.material_code, k.%s, k.bin, k.closing_qty, k.unit_id)) "
                  "AS nv FROM public.%s k WHERE %s AND nullif(trim(k.label_no), '') IS NOT NULL "
                  "GROUP BY k.month, trim(k.label_no) HAVING count(*) > 1) d"
                  % (lr._q(STOCK_LOCATION[scope]), lr._q(src), cond), db)[0].split("|")
        label_dup[scope] = (int(r[0]), int(r[1]), int(r[2]))
        if label_dup[scope][0]:
            log.info("  %s scope=%s: %d nhan trung trong thang -> bo %d dong (giu id nho nhat)",
                     t, scope, label_dup[scope][0], label_dup[scope][1])
        if label_dup[scope][2]:
            log.warning("  %s scope=%s: %d nhan trung KHAC noi dung (vat tu/noi/bin/so luong/don vi) — van giu "
                        "dong id nho nhat", t, scope, label_dup[scope][2])
    # Gia cong trung khoa: so nhom, so dong bo, so nhom KHAC so luong (khi do dong sau cung thang, so cu mat)
    r = _psql("SELECT count(*) || '|' || coalesce(sum(n - 1), 0) || '|' || count(*) FILTER (WHERE nv > 1) "
              "FROM (SELECT count(*) AS n, count(DISTINCT k.closing_qty) AS nv FROM public.%s k WHERE %s GROUP BY %s "
              "HAVING count(*) > 1) d" % (lr._q(STOCK_SOURCE["supplier"]), cond, ", ".join(STOCK_SUPPLIER_DEDUP_KEY)),
              db)[0].split("|")
    supplier_dup = (int(r[0]), int(r[1]), int(r[2]))
    if supplier_dup[0]:
        log.info("  %s scope=supplier: %d nhom trung khoa -> bo %d dong (giu dong ghi sau cung)",
                 t, supplier_dup[0], supplier_dup[1])
    if supplier_dup[2]:
        log.warning("  %s scope=supplier: %d nhom trung khoa KHAC so luong — van giu dong ghi sau cung",
                    t, supplier_dup[2])
    by_scope = {}
    for scope, src in STOCK_SOURCE.items():
        raw = raw_all.get(scope, {})
        got = core.get(scope, {})
        n_raw = sum(v[0] for v in raw.values())
        n_src = sum(v[1] for v in got.values())
        by_scope[scope] = (sum(v[0] for v in got.values()), n_src, n_raw)
        log.info("  %s scope=%s: %d dong, %d thang, src_rows %d / public.%s %d dong (loc: %s)",
                 t, scope, by_scope[scope][0], len(got), n_src, src, n_raw, cond)
        if n_raw and not got:
            errs.append("%s thieu scope %s (public.%s co %d dong)" % (t, scope, src, n_raw))
            continue
        bad = []
        for m in sorted(set(raw) | set(got)):
            rn, rs, rk = raw.get(m, (0, "0", 0))
            ck, cn, cs = got.get(m, (0, 0, "0"))
            if cn != rn:
                bad.append("%s src_rows %d != raw %d dong" % (m, cn, rn))
            elif _qty_differs(cs, rs):
                bad.append("%s closing_qty %s != raw %s" % (m, cs, rs))
            elif ck != rk:
                bad.append("%s %d nhom != raw %d khoa (thang, vat tu, noi, don vi)" % (m, ck, rk))
        if bad:
            # Chi in 5 thang dau: lech ca lich su thi mot dong loi dai vai nghin thang khong doc duoc
            errs.append("%s scope=%s lech raw o %d thang: %s%s" % (t, scope, len(bad), "; ".join(bad[:5]),
                                                                  " ..." if len(bad) > 5 else ""))
    # Theo scope, mot lenh: is_latest (moi scope dung MOT thang, la thang lon nhat cua CHINH scope do,
    # khong phai cua ca bang), NaN/Infinity (loi: sum() thanh NaN), unit_filled o scope khong duoc suy
    # hoac van rong (loi: luat suy don vi hong), va so MES chi dem: ton am/bang 0, don vi rong
    latest, nonpos, unit_empty = {}, {}, {}
    n_nan = 0
    for row in _psql("SELECT scope || '|' || count(DISTINCT month_start) FILTER (WHERE is_latest) || '|' "
                     "|| coalesce(max(month_start)::text, '-') || '|' "
                     "|| coalesce((max(month_start) FILTER (WHERE is_latest))::text, '-') || '|' "
                     "|| count(*) FILTER (WHERE closing_qty = 'NaN' OR closing_qty IN ('Infinity', '-Infinity')) "
                     "|| '|' || count(*) FILTER (WHERE closing_qty < 0) || '|' "
                     "|| count(*) FILTER (WHERE closing_qty = 0) || '|' || count(*) FILTER (WHERE unit = '') || '|' "
                     "|| count(*) FILTER (WHERE unit_filled AND (unit = '' OR scope NOT IN (%s))) "
                     "FROM %s.%s WHERE scope IS NOT NULL GROUP BY scope ORDER BY scope"
                     % (", ".join(lr._lit(s) for s in STOCK_UNIT_FILL_SCOPES), SCHEMA, t), db):
        sc, n_l, mx, lt, n_bad, n_neg, n_zero, n_u, n_fill_bad = row.split("|")
        latest[sc] = lt[:7]
        if int(n_l) != 1 or lt != mx:
            errs.append("%s scope=%s is_latest sai: %s thang is_latest, thang is_latest %s, thang lon nhat %s"
                        % (t, sc, n_l, lt, mx))
        if int(n_fill_bad):
            errs.append("%s scope=%s %s dong unit_filled sai (don vi van rong hoac scope khong duoc suy don vi)"
                        % (t, sc, n_fill_bad))
        n_nan += int(n_bad)
        nonpos[sc] = (int(n_neg), int(n_zero))
        unit_empty[sc] = int(n_u)
        if int(n_neg) or int(n_u):
            log.warning("  %s scope=%s: %s dong ton am, %s dong ton 0, %s dong don vi rong (giu nguyen so MES)",
                        t, sc, n_neg, n_zero, n_u)
    if n_nan:
        errs.append("%s.closing_qty NaN/Infinity %d dong" % (t, n_nan))
    errs.extend(_check_stock_keys(db, factory, stats))
    # B09c2b2: ma danh muc qua material_id — material_id co > 1 ma SONG trong danh muc va nhom khong ra ma (vao
    # 'id:<material_id>' / '-'): so MES giu nguyen, chi log de nguoi doc biet vi sao mot vat tu mang ma 'id:'
    dm_many, dm_none = {}, {}
    for row in _psql("SELECT s.scope || '|' || count(DISTINCT s.material_id) FILTER (WHERE m.n > 1) || '|' "
                     "|| count(*) FILTER (WHERE s.material_code LIKE 'id:%%' OR s.material_code = '-') "
                     "FROM %s.%s s LEFT JOIN (SELECT i_material_id, i_factory_code, count(DISTINCT i_code) "
                     "FILTER (WHERE i_state <> 'DELETED') AS n FROM public.t_md_material_master GROUP BY 1, 2) m "
                     "ON m.i_material_id = s.material_id AND m.i_factory_code = s.factory WHERE s.scope IN (%s) "
                     "GROUP BY s.scope ORDER BY 1" % (SCHEMA, t, ", ".join(lr._lit(s) for s in STOCK_DM_SCOPES)), db):
        sc, n_many, n_none = row.split("|")
        dm_many[sc], dm_none[sc] = int(n_many), int(n_none)
        if int(n_many) or int(n_none):
            log.warning("  %s scope=%s: %s material_id co > 1 ma song trong danh muc, %s nhom khong ra ma danh muc "
                        "(giu so duoi 'id:<material_id>')", t, sc, n_many, n_none)
    # Don vi la (khong trong STOCK_UNIT_KNOWN): giu nguyen, chi dem so dong raw (chu san pham 21/09)
    unit_odd = {}
    for row in _psql("SELECT scope || '|' || unit || '|' || sum(src_rows) FROM %s.%s WHERE unit <> '' AND unit NOT IN "
                     "(%s) GROUP BY scope, unit ORDER BY scope, unit"
                     % (SCHEMA, t, ", ".join(lr._lit(u) for u in sorted(STOCK_UNIT_KNOWN))), db):
        sc, u, n = row.split("|")
        unit_odd.setdefault(sc, {})[u] = int(n)
    for sc, us in sorted(unit_odd.items()):
        log.warning("  %s scope=%s don vi la (giu nguyen): %s", t, sc, ", ".join("%s %d dong" % kv for kv in sorted(us.items())))
    # Nhom trung Y HET trong raw: giong moi cot tru id, cot nhat ky va current_qty (so tai luc xuat bao cao,
    # kho khong dung). Raw 20/09 DJVN: line 28 nhom +39.498,576 (deu truoc moc go-live).
    # Luat CHUA chot -> kho giu so raw, chi dem. Kho va gia cong khong dem o day: da co luat khu rieng
    # (so o label_dup / supplier_dup). to_jsonb(k) tru cot: khong liet ke cot tung bang; MES doi cot thi chi mat so dem
    # nay, khong lam --check SAI.
    dup = {}
    try:
        for row in _psql(" UNION ALL ".join(
                "SELECT %s || '|' || count(*) || '|' || coalesce(sum(n - 1), 0) || '|' "
                "|| coalesce(sum((n - 1) * q)::text, '0') FROM (SELECT count(*) AS n, max(k.closing_qty::numeric) AS q "
                "FROM public.%s k WHERE %s GROUP BY to_jsonb(k) - ARRAY[%s, 'i_dte_log_i', 'i_dte_log_u', 'i_usr_log_i', "
                "'i_usr_log_u', 'i_version', 'current_qty'] HAVING count(*) > 1) d"
                % (lr._lit(scope), lr._q(src), cond, lr._lit(src[2:] + "_id"))
                for scope, src in STOCK_SOURCE.items() if scope not in STOCK_DEDUP_SCOPES), db):
            sc, n_g, n_x, q = row.split("|")
            dup[sc] = (int(n_g), int(n_x), q)
            if int(n_g):
                log.warning("  %s scope=%s: %s nhom trung y het trong raw (%s dong thua, +%s closing_qty) — giu "
                            "nguyen so MES", t, sc, n_g, n_x, q)
    except CoreError as e:
        log.warning("  %s: khong dem duoc nhom trung y het: %s", t, e)
    if stats is not None:
        stats.update(stock_by_scope=by_scope, stock_latest=latest, stock_nonpositive=nonpos,
                     stock_unit_empty=unit_empty, stock_unit_filled_rows=filled, stock_unit_empty_rows=still_empty,
                     stock_unit_filled_catalog=from_cat, stock_unit_filled_line=from_line,
                     stock_unit_odd=unit_odd, stock_dup=dup, stock_before_go_live=before, stock_label_dup=label_dup,
                     stock_supplier_dup=supplier_dup, stock_dm_many_live=dm_many, stock_dm_no_code=dm_none)
    return errs


def _check_stock_period(db: str, stats, factory: str) -> list:
    """fact_stock_period (B09c2a). Tinh lai DOC LAP voi core_75 bang duong cua doi_chieu_ky (da khop API 100% theo vat
    tu tren 5 ky TMS): moi ky INVENTORY da dong cua dim_period -> sql_dong (raw gom vat tu x ma x dau x DELETED) ->
    ap_anh_xa (ANH_XA, khong phai CASE cua core_75) -> them dong vat tu chi co ma khong vao cot -> them_ton (ton chot
    thang truoc / thang nay tu fact_stock_month warehouse). So tung o voi bang.
    SAI: khoa (month, material_code) trung hoac chi co o mot ben; o so lech > STOCK_QTY_TOL; src_rows / start_known /
    ranh gioi ky khac; ma thao tac la (khong co trong ANH_XA / BO_QUA: core_75 khong dua vao cot nao -> so cot thieu
    ma khong ai biet). Chi log: RETURN am (chu SP 02/10 giu so MES), vat tu ton chot nhieu don vi (bang cong chung nhu
    API), so o gap khac 0."""
    # Tre: doi_chieu_ky -> check_api -> build_core; import o dau file la vong
    from app.dw import doi_chieu_ky as dk
    errs = []
    t = STOCK_PERIOD_TABLE
    src_t = MOVE_SOURCE["RT"][0]
    if _psql("SELECT to_regclass(%s) IS NULL" % lr._lit("public." + src_t), db)[0] == "t":
        return ["%s: DB raw %s thieu bang %s — chay load_raw de nap lai roi dung lai" % (t, db, src_t)]
    ky = [r.split("|") for r in _psql(
        "SELECT month, coalesce(start_utc::text, ''), end_utc FROM %s.%s WHERE closing_type = %s "
        "AND end_utc IS NOT NULL ORDER BY month, start_utc" % (SCHEMA, PERIOD_TABLE, lr._lit(STOCK_PERIOD_TYPE)), db)]
    # Ton chot theo ma DANH MUC qua material_id (doi_chieu_ky.sql_ton_dm, viet rieng voi CTE dm cua core_75); khong
    # lay chuoi material_code cua bang chot (DJVN 'IndB' / danh muc 'INDB')
    ton, units, no_dm, many_id = {}, [], [], []
    for r in _psql(dk.sql_ton_dm(SCHEMA), db):
        mo, vt, q, nu, ni = r.split("|")
        ton.setdefault(mo, {})[vt] = float(q or 0)
        if int(nu) > 1:
            units.append("%s:%s" % (mo, vt))
        if vt.startswith("id:") or vt == "-":
            no_dm.append("%s:%s" % (mo, vt))
        if int(ni) > 1:
            many_id.append("%s:%s" % (mo, vt))
    want, unknown, neg_ret = {}, {}, {}
    for mo, su, eu in ky:
        dong = []
        # start_utc NULL: core_75 khong noi duoc dong raw nao vao ky -> chi con dong ton (dim_period da SAI rieng)
        if su:
            for ln in _psql(dk.sql_dong(factory, su, eu), db):
                vt, ma, dau, dl, n, q = ln.split("|")
                dong.append((vt, ma, dau, dl == "t", int(n), float(q)))
        kho, ngoai, _cham = dk.ap_anh_xa(dong)
        for ma, (n, q) in ngoai.items():
            u = unknown.setdefault(ma, [0, 0.0, []])
            u[0] += n
            u[1] += q
            u[2].append(mo)
        src = {}
        for vt, ma, dau, dl, n, q in dong:
            if dl:
                continue
            src[vt] = src.get(vt, 0) + n
            # Vat tu chi co ma khong vao cot nao (BLOCK, SPLIT...) van la mot dong cua ky (src_rows), so 0
            kho.setdefault(vt, {c: 0.0 for c in dk.COLS_API})
            if ma == STOCK_PERIOD_RETURN and dau == "-":
                g = neg_ret.setdefault(mo, [0, 0.0])
                g[0] += n
                g[1] += q
        truoc = dk.thang_truoc(mo) if re.match(MONTH_RX, mo) else None
        ton_dau = ton.get(truoc, {}) if truoc else {}
        dk.them_ton(kho, ton_dau, ton.get(mo, {}))
        for vt, v in kho.items():
            want[(mo, vt)] = (su, eu, tuple(v[c] for c in dk.COLS_API), src.get(vt, 0), bool(ton_dau))
    got, dup = {}, []
    for r in _psql("SELECT month, material_code, coalesce(start_utc::text, ''), coalesce(end_utc::text, ''), %s, "
                   "src_rows, start_known FROM %s.%s" % (", ".join("coalesce(%s, 'NaN')" % c for c in STOCK_PERIOD_QTY),
                                                         SCHEMA, t), db):
        p = r.split("|")
        k = (p[0], p[1])
        if k in got:
            dup.append("%s:%s" % k)
        got[k] = (p[2], p[3], tuple(float(x) for x in p[4:14]), int(p[14]), p[15] == "t")
    only_core = sorted("%s:%s" % k for k in set(got) - set(want))
    only_raw = sorted("%s:%s" % k for k in set(want) - set(got))
    cells = []
    for k in sorted(set(got) & set(want)):
        g, w = got[k], want[k]
        pre = "%s:%s " % k
        if (g[0], g[1]) != (w[0], w[1]):
            cells.append(pre + "ky %s..%s != dim_period %s..%s" % (g[0], g[1], w[0], w[1]))
        for c, x, y in zip(STOCK_PERIOD_QTY, g[2], w[2]):
            # NaN (cot NULL) khong qua duoc phep <=: khong lot thanh khop
            if not abs(x - y) <= STOCK_QTY_TOL:
                cells.append(pre + "%s %s != %s" % (c, x, y))
        if g[3] != w[3]:
            cells.append(pre + "src_rows %d != %d" % (g[3], w[3]))
        if g[4] != w[4]:
            cells.append(pre + "start_known %s != %s" % (g[4], w[4]))
    log.info("  %s.%s %d dong / tinh lai tu raw (doi_chieu_ky) %d dong, %d ky INVENTORY da dong", SCHEMA, t, len(got),
             len(want), len(ky))
    if dup:
        errs.append("%s trung khoa (month, material_code): %d (%s)" % (t, len(dup), _few(dup)))
    if only_core or only_raw or cells:
        errs.append("%s lech phep tinh lai doc lap (doi_chieu_ky.ANH_XA): %d khoa chi co o core%s; %d khoa chi co o "
                    "raw%s; %d o lech%s" % (
                        t, len(only_core), " (%s)" % _few(only_core, STOCK_KEY_SHOW) if only_core else "",
                        len(only_raw), " (%s)" % _few(only_raw, STOCK_KEY_SHOW) if only_raw else "",
                        len(cells), " (%s)" % _few(cells, STOCK_KEY_SHOW) if cells else ""))
    if unknown:
        errs.append("%s ma thao tac la (khong co trong doi_chieu_ky.ANH_XA / BO_QUA -> core_75 khong dua vao cot "
                    "nao): %s"
                    % (t, "; ".join("%s %s: %d dong, tong %s, ky %s" % (ma, dk.TEN_MA.get(ma, "?"), n, dk.fmt(q),
                                                                         _few(sorted(set(mos)), 5))
                                    for ma, (n, q, mos) in sorted(unknown.items()))))
    if neg_ret:
        # Chu SP 02/10: giu so MES (giam except_gr), chi ghi lai de nguoi doc so biet
        log.warning("  %s RETURN (%s) am giu nguyen so MES: %s", t, STOCK_PERIOD_RETURN,
                    ", ".join("%s %d dong %s" % (mo, n, dk.fmt(q)) for mo, (n, q) in sorted(neg_ret.items())))
    if units:
        log.warning("  %s %d (thang, vat tu) ton kho chot nhieu don vi — bang cong chung nhu API: %s", t, len(units),
                    _few(sorted(units)))
    if no_dm:
        # material_id khong ra dung mot ma danh muc: giu so duoi 'id:<material_id>', khong doan ma
        log.warning("  %s %d (thang, vat tu) ton chot khong ra ma danh muc qua material_id: %s", t, len(no_dm),
                    _few(sorted(no_dm)))
    if many_id:
        log.warning("  %s %d (thang, ma danh muc) gom ton cua nhieu material_id: %s", t, len(many_id),
                    _few(sorted(many_id)))
    gap = sorted("%s:%s" % k for k, v in got.items() if abs(v[2][STOCK_PERIOD_QTY.index("gap_qty")]) > STOCK_QTY_TOL)
    unknown_start = sorted({k[0] for k, v in got.items() if not v[4]})
    if gap:
        log.info("  %s %d o gap_qty khac 0 (ton chot != ton tinh, so MES): %s", t, len(gap), _few(gap))
    if unknown_start:
        log.info("  %s ky khong co ton chot thang truoc (month_start_qty = 0, start_known false): %s", t,
                 ", ".join(unknown_start))
    if stats is not None:
        stats.update(stock_period_rows=len(got), stock_period_diff=(len(only_core), len(only_raw), len(cells)),
                     stock_period_unknown={ma: (n, q) for ma, (n, q, _m) in unknown.items()},
                     stock_period_neg_return={mo: tuple(v) for mo, v in neg_ret.items()},
                     stock_period_multi_unit=len(units), stock_period_gap=len(gap),
                     stock_period_no_catalog=len(no_dm), stock_period_many_id=len(many_id),
                     stock_period_start_unknown=unknown_start)
    return errs


def _move_raw_count_sql(factory: str) -> str:
    """So dong raw theo kind x thang qua CUNG move_filter nhu lan dung; nhap khu nhan trung (moi label_id giu id
    nho nhat, nhan NULL khong khu) bang DISTINCT ON sau khi loc — core_80 dung row_number. Nhap noi sm (_move_from)
    nhu lan dung: ngay cua dong thieu so luong lay tu sm."""
    parts = []
    for kind, (src, a, key, dx) in MOVE_SOURCE.items():
        rows = "SELECT %s AS d FROM %s WHERE %s" % (dx, _move_from(kind, factory), move_filter(kind, factory))
        if kind == "GR":
            rows = ("SELECT DISTINCT ON ({a}.label_id, CASE WHEN {a}.label_id IS NULL THEN {a}.{k} END) {dx} AS d "
                    "FROM {frm} WHERE {f} ORDER BY {a}.label_id, CASE WHEN {a}.label_id IS NULL THEN {a}.{k} END, "
                    "{a}.{k}".format(a=a, k=lr._q(key), dx=dx, frm=_move_from(kind, factory), f=move_filter(kind, factory)))
        parts.append("SELECT %s || '|' || coalesce(to_char(x.d, 'YYYY-MM'), '<NULL>') || '|' || count(*) FROM (%s) x "
                     "GROUP BY to_char(x.d, 'YYYY-MM')" % (lr._lit(kind), rows))
    return " UNION ALL ".join(parts)


def _move_keys_sql(factory: str) -> str:
    """Tinh lai TUNG dong fact_stock_move tu raw, DOC LAP voi core_80 va move_filter / go_live_cond / STATE_LIVE
    (B03e2a, cung kieu _stock_keys_sql): bo DELETED bang NOT IN trong CTE MATERIALIZED (loc truoc ::date), moc
    viet tay tren ngay da ep kieu, khu nhan nhap bang DISTINCT ON tren phan co nhan + UNION ALL phan khong nhan,
    bang con ke hoach qua tap id DISTINCT (core_80 dung LEFT JOIN thang + CASE). EXCEPT hai chieu tren (kind,
    src_id, material_code, move_type, qty lam tron, date, qty_source, label_no): lech -> SAI, in 5 dong dau moi chieu.
    B03e2b: ban ghi ton cua nhan viet lai rieng (DISTINCT ON sau NOT IN DELETED, khong row_number / onhand_filter),
    gio UTC -> ngay VN bang AT TIME ZONE (core_80 cong 7 gio) — lan dung bo +7 gio hay bo loc DELETED/khu nhan o sm
    thi hai ben lech ngay/so luong. sm khu theo label_id KHONG kem nha may (nhu core_80): moi DB raw chi mot nha may;
    gop nhieu nha may vao mot DB thi ca hai ben phai khu theo (label_id, nha may). B03e2f: chi thay the khi sm co
    gr_qty; so ca label_no (dong thay the lay so nhan tu t_label).
    B04k: nhanh RT viet lai rieng — ma RETURN/CANCEL RETURN viet tay, ngay VN bang AT TIME ZONE, khong khu nhan — lan
    dung doi ma thao tac, bo dau CANCEL, bo +7 gio hay lo khu nhan thi lech."""
    d = go_live_date(factory)
    since = ("WHERE x.dt IS NULL OR x.dt >= DATE %s" % lr._lit(d)) if d else ""
    vn = "AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Ho_Chi_Minh'"
    return (
        # B09c2b6: nhan chet = nhan DELETED hoac dot in DELETED, viet tay ('DELETED' IN (...) + NOT EXISTS), KHONG goi
        # label_dead / label_live / move_filter: bo dieu kien o lan dung thi phep tinh nay phai lech
        "WITH dlab AS MATERIALIZED (SELECT DISTINCT t.label_id AS lab, t.i_factory_code AS lf FROM public.t_label t "
        "LEFT JOIN public.t_label_detail dt ON dt.label_detail_id = t.label_detail_id "
        "AND dt.i_factory_code = t.label_detail_factory_code WHERE 'DELETED' IN (t.i_state, dt.i_state)), "
        "sm0 AS MATERIALIZED (SELECT stock_movement_id AS id, label_id AS lab, label_factory_code AS lf, "
        "gr_date AS gd, gr_qty AS gq FROM public.t_stock_movement WHERE i_state NOT IN ('DELETED')), "
        "sm AS MATERIALIZED (SELECT DISTINCT ON (lab) lab, lf, id, gd, gq FROM sm0 WHERE lab IS NOT NULL ORDER BY lab, id), "
        "gr0 AS MATERIALIZED (SELECT gr_result_id AS id, label_id AS lab, label_factory_code AS lf, i_gr_plan_id AS pid, "
        "gr_plan_factory_code AS pf, i_good_receipt_qty AS q, i_good_receipt_date AS ds, label_no AS ln "
        "FROM public.t_good_receipt_result z WHERE i_state NOT IN ('DELETED') AND NOT EXISTS (SELECT 1 FROM dlab "
        "WHERE dlab.lab = z.label_id AND dlab.lf = z.label_factory_code)), "
        # u = thay the bang ban ghi ton: result thieu so luong, co sm VA sm co so luong (B03e2f)
        "gr1 AS MATERIALIZED (SELECT x.id, x.lab, x.pid, x.pf, CASE WHEN x.u THEN x.gq::numeric ELSE x.q END AS q, "
        "CASE WHEN x.u THEN (x.gd {vn})::date ELSE x.ds::date END AS dt, "
        "CASE WHEN x.q IS NOT NULL THEN 'result' WHEN x.u THEN 'stock_movement' END AS qs, "
        "CASE WHEN x.u THEN x.tln ELSE x.ln END AS ln "
        "FROM (SELECT gr0.*, sm.gd, sm.gq, tl.label_no AS tln, "
        "coalesce(gr0.q IS NULL AND sm.id IS NOT NULL AND sm.gq IS NOT NULL, false) AS u "
        "FROM gr0 LEFT JOIN sm ON (sm.lab, sm.lf) = (gr0.lab, gr0.lf) "
        "LEFT JOIN public.t_label tl ON (tl.label_id, tl.i_factory_code) = (gr0.lab, gr0.lf)) x), "
        "gr2 AS (SELECT * FROM gr1 x {since}), "
        "gr AS (SELECT * FROM (SELECT DISTINCT ON (lab) id, pid, pf, q, dt, qs, ln FROM gr2 WHERE lab IS NOT NULL "
        "ORDER BY lab, id) y UNION ALL SELECT id, pid, pf, q, dt, qs, ln FROM gr2 WHERE lab IS NULL), "
        "gi0 AS MATERIALIZED (SELECT gi_result_id AS id, i_gi_plan_id AS pid, gi_plan_factory_code AS pf, "
        "gi_qty AS q, i_good_issue_date AS ds, i_dte_log_i AS lt, label_no AS ln FROM public.t_good_issue_result z "
        "WHERE i_state NOT IN ('DELETED') AND NOT EXISTS (SELECT 1 FROM dlab "
        "WHERE dlab.lab = z.label_id AND dlab.lf = z.label_factory_code)), "
        "gi AS MATERIALIZED (SELECT x.* FROM (SELECT id, pid, pf, q, coalesce(ds::date, (lt {vn})::date) AS dt, "
        "CASE WHEN q IS NOT NULL THEN 'result' END AS qs, ln FROM gi0) x {since}), "
        # B04k: nhap SX RETURN tu bang lich su — ma thao tac viet tay (khong qua MOVE_RT_OPS), giu dau, khong khu nhan
        "rt0 AS MATERIALIZED (SELECT stock_mov_adj_his_id AS id, i_gr_plan_id AS pid, gr_plan_factory_code AS pf, "
        "label_id AS lab, label_factory_code AS lf, stock_qty_change AS q, process_time AS pt "
        "FROM public.t_stock_movement_adjustment_history z WHERE i_state NOT IN ('DELETED') "
        "AND operation_type IN ('D026012', 'D026013') AND i_gr_plan_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dlab "
        "WHERE dlab.lab = z.label_id AND dlab.lf = z.label_factory_code)), "
        "rt AS MATERIALIZED (SELECT x.* FROM (SELECT rt0.id, rt0.pid, rt0.pf, rt0.q::numeric AS q, (rt0.pt {vn})::date "
        "AS dt, 'adj_history'::text AS qs, tl.label_no AS ln FROM rt0 LEFT JOIN public.t_label tl "
        "ON (tl.label_id, tl.i_factory_code) = (rt0.lab, rt0.lf)) x {since}), "
        "mm AS (SELECT i_material_master_id AS mid, i_factory_code AS mf, i_code AS code FROM public.t_md_material_master), "
        "pu AS (SELECT DISTINCT i_gr_plan_id AS pid, i_factory_code AS pf FROM public.t_md_purchase_gr_plan), "
        "pgr AS (SELECT DISTINCT i_gr_plan_id AS pid, i_factory_code AS pf FROM public.t_md_production_gr_plan), "
        "shp AS (SELECT DISTINCT i_gi_plan_id AS pid, i_factory_code AS pf FROM public.t_md_shipping_gi_plan), "
        "pgi AS (SELECT DISTINCT i_gi_plan_id AS pid, i_factory_code AS pf FROM public.t_md_production_gi_plan), "
        "w AS (SELECT 'GR'::text AS kind, gr.id AS src_id, mm.code AS material_code, "
        "coalesce(CASE WHEN pu.pid IS NOT NULL THEN 'purchase' END, CASE WHEN pgr.pid IS NOT NULL THEN 'production' END) "
        "AS move_type, round(gr.q::numeric, {r}) AS q, gr.dt, gr.qs, gr.ln AS lab FROM gr "
        "LEFT JOIN public.t_md_good_receipt_plan p ON (p.i_gr_plan_id, p.i_factory_code) = (gr.pid, gr.pf) "
        "LEFT JOIN mm ON (mm.mid, mm.mf) = (p.material_id, p.material_factory_code) "
        "LEFT JOIN pu ON (pu.pid, pu.pf) = (p.i_gr_plan_id, p.i_factory_code) "
        "LEFT JOIN pgr ON (pgr.pid, pgr.pf) = (p.i_gr_plan_id, p.i_factory_code) "
        "UNION ALL SELECT 'GI'::text, gi.id, mm.code, "
        "coalesce(CASE WHEN shp.pid IS NOT NULL THEN 'shipping' END, CASE WHEN pgi.pid IS NOT NULL THEN 'production' END), "
        "round(gi.q::numeric, {r}), gi.dt, gi.qs, gi.ln FROM gi "
        "LEFT JOIN public.t_md_good_issue_plan p ON (p.i_gi_plan_id, p.i_factory_code) = (gi.pid, gi.pf) "
        "LEFT JOIN mm ON (mm.mid, mm.mf) = (p.material_id, p.material_factory_code) "
        "LEFT JOIN shp ON (shp.pid, shp.pf) = (p.i_gi_plan_id, p.i_factory_code) "
        "LEFT JOIN pgi ON (pgi.pid, pgi.pf) = (p.i_gi_plan_id, p.i_factory_code) "
        "UNION ALL SELECT 'RT'::text, rt.id, mm.code, "
        "coalesce(CASE WHEN pu.pid IS NOT NULL THEN 'purchase' END, CASE WHEN pgr.pid IS NOT NULL THEN 'production' END), "
        "round(rt.q, {r}), rt.dt, rt.qs, rt.ln FROM rt "
        "LEFT JOIN public.t_md_good_receipt_plan p ON (p.i_gr_plan_id, p.i_factory_code) = (rt.pid, rt.pf) "
        "LEFT JOIN mm ON (mm.mid, mm.mf) = (p.material_id, p.material_factory_code) "
        "LEFT JOIN pu ON (pu.pid, pu.pf) = (p.i_gr_plan_id, p.i_factory_code) "
        "LEFT JOIN pgr ON (pgr.pid, pgr.pf) = (p.i_gr_plan_id, p.i_factory_code)), "
        "c AS (SELECT kind, src_id, material_code, move_type, round(qty, {r}) AS q, date AS dt, qty_source AS qs, "
        "label_no AS lab FROM {s}.{t}), "
        "a AS (SELECT * FROM c EXCEPT SELECT * FROM w), b AS (SELECT * FROM w EXCEPT SELECT * FROM c) "
        "SELECT 'n|' || (SELECT count(*) FROM a) || '|' || (SELECT count(*) FROM b) "
        "UNION ALL (SELECT 'a|' || concat_ws(':', {cols}) FROM a ORDER BY 1 LIMIT {n}) "
        "UNION ALL (SELECT 'b|' || concat_ws(':', {cols}) FROM b ORDER BY 1 LIMIT {n})"
        .format(since=since, r=STOCK_KEY_ROUND, s=SCHEMA, t=MOVE_TABLE, n=STOCK_KEY_SHOW, vn=vn,
                cols=_show_cols("kind, src_id, material_code, move_type, q, dt, qs, lab")))


def _move_rt_note_sql(factory: str) -> str:
    """Mot dong so dem B04k/B04n/B04o cua nhanh RT (thieu phieu | phieu khac D020004 | CANCEL | y het | RETURN am truoc
    moc dem/tong | tu moc dem/tong | khong ngay dem/tong), cung ngu nghia ban B04o.
    JD0710 (job dem 07/10 TMS qua CHECK_STATEMENT_TIMEOUT): tu B09c2b6 move_filter co NOT EXISTS nhan/dot in DELETED.
    Dat move_filter trong FILTER cua aggregate thi Postgres khong keo duoc thanh anti join -> SubPlan tuong quan chay
    lai cho TUNG dong, TUNG FILTER (7 lan), moi lan quet tron t_label (raw khong co index, TMS ~2 trieu dong): 0.4 s
    -> 15 s -> > 120 s. Nen tach hai lan quet: no_plan dem tren moi dong (khong dung move_filter, giu nguyen), con
    CANCEL / RETURN am dem tren cac dong WHERE move_filter (NOT EXISTS o WHERE -> hash anti join mot lan).
    count(*) FILTER (WHERE f AND x) tren moi dong == count(*) FILTER (WHERE x) tren dong co f TRUE (FILTER chi lay
    TRUE, f NULL/FALSE deu bi bo o ca hai cach) -> so khong doi."""
    src, a, _key, dx = MOVE_SOURCE["RT"]
    f = move_filter("RT", factory)
    neg = "{a}.operation_type = {ret} AND {a}.stock_qty_change < 0".format(a=a, ret=lr._lit(MOVE_RT_RETURN))
    return ("SELECT p.np || '|' || (SELECT count(*) FROM {sc}.{t} WHERE kind = 'RT' AND object_type IS DISTINCT FROM {rt}) "
            "|| '|' || q.cn || '|' || (SELECT coalesce(sum(n - 1), 0) FROM (SELECT count(*) AS n FROM public.{s} {a} "
            "WHERE {f} GROUP BY {a}.i_gr_plan_id, {a}.label_id, {a}.operation_type, {a}.stock_qty_change, "
            "{a}.process_time, {a}.bin_id HAVING count(*) > 1) x) "
            "|| '|' || q.n1 || '|' || q.s1 || '|' || q.n2 || '|' || q.s2 || '|' || q.n3 || '|' || q.s3 "
            "FROM (SELECT count(*) FILTER (WHERE {a}.{live} AND {a}.operation_type IN ({ops}) "
            "AND {a}.i_gr_plan_id IS NULL) AS np FROM public.{s} {a}) p "
            "CROSS JOIN (SELECT count(*) FILTER (WHERE {a}.operation_type = {cancel}) AS cn, "
            "count(*) FILTER (WHERE {neg} AND {d} < {moc}) AS n1, "
            "coalesce(sum({a}.stock_qty_change) FILTER (WHERE {neg} AND {d} < {moc}), 0) AS s1, "
            "count(*) FILTER (WHERE {neg} AND {d} >= {moc}) AS n2, "
            "coalesce(sum({a}.stock_qty_change) FILTER (WHERE {neg} AND {d} >= {moc}), 0) AS s2, "
            "count(*) FILTER (WHERE {neg} AND {d} IS NULL) AS n3, "
            "coalesce(sum({a}.stock_qty_change) FILTER (WHERE {neg} AND {d} IS NULL), 0) AS s3 "
            "FROM public.{s} {a} WHERE {f}) q"
            .format(s=lr._q(src), a=a, live=STATE_LIVE, ops=", ".join(lr._lit(x) for x in MOVE_RT_OPS), sc=SCHEMA,
                    t=MOVE_TABLE, rt=lr._lit(MOVE_RT_GR_TYPE), f=f, cancel=lr._lit(MOVE_RT_CANCEL), neg=neg, d=dx,
                    moc=lr._lit(MOVE_RT_DAU_TRIEN_KHAI)))


def _check_move(db: str, bad_type: set, stats, factory: str) -> list:
    """fact_stock_move (B03e2a). Loi cua kho: so dong theo kind x thang lech raw qua cung bo loc (bo DELETED, moc
    go-live, khu nhan nhap trung), (kind, src_id) trung, kind/move_type la, qty NaN, lech phep tinh lai doc lap.
    So cua MES chi dem/log: nguon so luong, dong con thieu ngay/so luong (B03e2e: da chot giu NULL), ngay ket qua
    lech ngay VN cua ban ghi ton, xuat lay ngay tu luc ghi, qty <= 0, ma loai phieu la, xuat y het cach < 2 giay, nhan
    xuat vuot nhap. `factory` bat buoc (B03e2i): de trong thi dem t_label trung loc i_factory_code = '' ra 0 lang le."""
    errs = []
    t = MOVE_TABLE
    # B04k: DB raw nap truoc B04k thieu bang nhap RETURN -> moi phep dem RT ben duoi chi ra loi psql kho doc
    rt_src = MOVE_SOURCE["RT"][0]
    if _psql("SELECT to_regclass(%s) IS NULL" % lr._lit("public." + rt_src), db)[0] == "t":
        return errs + ["%s: DB raw %s thieu bang %s (nap truoc B04k) — chay load_raw de nap lai roi dung lai"
                       % (t, db, rt_src)]
    r = _psql("SELECT count(*) - count(DISTINCT (kind, src_id)) FROM %s.%s" % (SCHEMA, t), db)[0]
    if int(r):
        errs.append("%s trung (kind, src_id): %s dong thua" % (t, r))
    # kind / move_type la: in kem gia tri, khong chi so dong
    ok = " OR ".join("(kind = %s AND move_type IN (%s))" % (lr._lit(k), ", ".join(lr._lit(m) for m in ms))
                     for k, ms in MOVE_TYPES.items())
    odd = _psql("SELECT coalesce(kind, '<NULL>') || '/' || coalesce(move_type, '<NULL>') || ' (' || count(*) || ' dong)' "
                "FROM %s.%s WHERE move_type IS NOT NULL AND NOT (%s) GROUP BY kind, move_type ORDER BY 1 LIMIT 10"
                % (SCHEMA, t, ok), db)
    if odd:
        errs.append("%s co kind/move_type la: %s" % (t, ", ".join(odd)))
    # So dong theo kind x thang: core vs raw qua CUNG move_filter
    core, raw = {}, {}
    for row in _psql("SELECT coalesce(kind, '<NULL>') || '|' || coalesce(to_char(date, 'YYYY-MM'), '<NULL>') || '|' "
                     "|| count(*) FROM %s.%s GROUP BY kind, to_char(date, 'YYYY-MM')" % (SCHEMA, t), db):
        k, m, n = row.split("|")
        core[(k, m)] = int(n)
    for row in _psql(_move_raw_count_sql(factory), db):
        k, m, n = row.split("|")
        raw[(k, m)] = int(n)
    bad = ["%s %s core %d != raw %d" % (k, m, core.get((k, m), 0), raw.get((k, m), 0))
           for k, m in sorted(set(core) | set(raw)) if core.get((k, m), 0) != raw.get((k, m), 0)]
    if bad:
        errs.append("%s lech raw theo kind x thang o %d nhom: %s%s" % (t, len(bad), "; ".join(bad[:5]),
                                                                     " ..." if len(bad) > 5 else ""))
    by_kind = {}
    for (k, _m), n in core.items():
        by_kind[k] = by_kind.get(k, 0) + n
    log.info("  %s.%s theo kind: %s (raw qua bo loc: %s)", SCHEMA, t,
             ", ".join("%s %d dong" % kv for kv in sorted(by_kind.items())) or "0",
             ", ".join("%s %d dong" % (k, sum(n for (kk, _m), n in raw.items() if kk == k)) for k in MOVE_SOURCE))
    # Nhan nhap trung (sau loc): so nhan, so dong bo, so nhan ma cac dong KHAC noi dung (vat tu/so luong/ngay/vi tri)
    src, a, key, _dx = MOVE_SOURCE["GR"]
    r = _psql("SELECT count(*) || '|' || coalesce(sum(n - 1), 0) || '|' || count(*) FILTER (WHERE nv > 1) FROM "
              "(SELECT count(*) AS n, count(DISTINCT ({a}.i_gr_plan_id, {a}.i_good_receipt_qty, {a}.i_good_receipt_date, "
              "{a}.bin_id, {a}.label_no)) AS nv FROM {frm} WHERE {f} AND {a}.label_id IS NOT NULL "
              "GROUP BY {a}.label_id HAVING count(*) > 1) x"
              .format(a=a, frm=_move_from("GR", factory), f=move_filter("GR", factory)), db)[0].split("|")
    label_dup = (int(r[0]), int(r[1]), int(r[2]))
    if label_dup[0]:
        log.info("  %s: %d nhan nhap trung -> bo %d dong (giu id nho nhat)", t, label_dup[0], label_dup[1])
    if label_dup[2]:
        log.warning("  %s: %d nhan nhap trung KHAC noi dung — van giu dong id nho nhat", t, label_dup[2])
    # Doi chieu doc lap tung dong. B40h(3): bang co cot lech kieu (vd qty text — da la loi o check_db) -> EXCEPT so
    # kieu khac nhau vang CoreError giua --check; bo phep doi chieu nhu _check_inspection / _check_stock va ghi SAI
    n_core = n_raw = 0
    only_core = only_raw = []
    if t in bad_type:
        errs.append("%s co cot lech kieu -> bo phep tinh lai doc lap tung dong (sua kieu cot roi kiem lai)" % t)
    else:
        rows = _psql(_move_keys_sql(factory), db)
        head = rows[0].split("|")
        n_core, n_raw = int(head[1]), int(head[2])
        only_core = [x[2:] for x in rows[1:] if x.startswith("a|")]
        only_raw = [x[2:] for x in rows[1:] if x.startswith("b|")]
    if n_core or n_raw:
        errs.append("%s lech phep tinh lai doc lap (kind:src_id:vat tu:move_type:qty:ngay:nguon qty:so nhan): %d dong chi co o core%s; "
                    "%d dong chi co o raw%s" % (t, n_core, " (%s)" % ", ".join(only_core) if only_core else "", n_raw,
                                                " (%s)" % ", ".join(only_raw) if only_raw else ""))
    # B03e2g: t_label khong co PK/UNIQUE. Cap (label_id, nha may) trung thi core_80 lan phep tren cung noi ra 2 dong roi
    # moi ben tu giu mot -> co the chon label_no khac nhau, lech tren la gia. Chi LOG (raw 20/09 ky vong 0 ca hai nha
    # may) de nguoi doc tach lech gia do nhan trung voi lech that; khong dem theo DELETED vi ca hai ben noi moi trang thai.
    # Chi dem nhan cua nha may dang kiem (B03e2h): DB gop nhieu nha may thi cap trung cua nha may khac khong lam lech o day.
    label_raw_dup = int(_psql("SELECT count(*) FROM (SELECT 1 FROM public.t_label WHERE i_factory_code = %s "
                              "GROUP BY label_id, i_factory_code HAVING count(*) > 1) x" % lr._lit(factory), db)[0])
    (log.warning if label_raw_dup else log.info)("  %s: raw t_label %d cap (label_id, i_factory_code) trung", t,
                                                 label_raw_dup)
    if label_raw_dup and (n_core or n_raw):
        log.warning("  %s: lech phep tinh lai doc lap o tren co the do t_label trung (%d cap) — xem dong nhap co so nhan "
                    "lay tu t_label truoc khi coi la lech that", t, label_raw_dup)
    # Nguon so luong (B03e2b): 'result' / 'stock_movement' (nhap thieu so luong lay tu ban ghi ton cua nhan) / NULL
    qsrc = {}
    for row in _psql("SELECT coalesce(kind, '<NULL>') || '|' || coalesce(qty_source, '<NULL>') || '|' || count(*) "
                     "FROM %s.%s GROUP BY kind, qty_source ORDER BY 1" % (SCHEMA, t), db):
        k, qs, n = row.split("|")
        qsrc.setdefault(k, {})[qs] = int(n)
    log.info("  %s nguon so luong: %s", t, "; ".join("%s %s" % (k, ", ".join("%s %d" % x for x in sorted(v.items())))
                                                    for k, v in sorted(qsrc.items())) or "0")
    # Ngay ket qua vs ngay VN cua sm o dong nhap co CA HAI, dem qua move_filter (tuc SAU moc go-live), truoc khu nhan:
    # +7 gio dung thi gan nhu khop (raw 20/09 TMS 36 / DJVN 131 dong lech; dem tren moi dong song chua cat moc thi DJVN
    # 141 — so ghi o core_80). So nay vot len la gio cua gr_date da doi mui, ngay lay tu sm lech theo
    src, a, key, _dx = MOVE_SOURCE["GR"]
    r = _psql("SELECT count(*) FILTER (WHERE {a}.i_good_receipt_date::date <> (sm.gr_date + interval '7 hours')::date) "
              "|| '|' || count(*) FROM {frm} WHERE {f} AND {a}.i_good_receipt_qty IS NOT NULL AND sm.stock_movement_id "
              "IS NOT NULL".format(a=a, frm=_move_from("GR", factory), f=move_filter("GR", factory)), db)[0].split("|")
    date_vs_sm = (int(r[0]), int(r[1]))
    log.info("  %s nhap: %d / %d dong co ca ngay ket qua lan ban ghi ton lech ngay (ngay VN cua gr_date)", t, *date_vs_sm)
    # Xuat thieu ngay -> ngay VN cua luc ghi (giu sau moc / tong dong song thieu ngay)
    src, a, key, _dx = MOVE_SOURCE["GI"]
    r = _psql("SELECT count(*) FILTER (WHERE {f}) || '|' || count(*) FROM public.{s} {a} WHERE {a}.{live} "
              "AND {a}.i_good_issue_date IS NULL".format(f=move_filter("GI", factory), s=lr._q(src), a=a,
                                                         live=STATE_LIVE), db)[0].split("|")
    gi_log_date = (int(r[0]), int(r[1]))
    if gi_log_date[1]:
        log.warning("  %s xuat: %d dong song thieu ngay -> lay ngay VN cua luc ghi, %d dong con lai sau moc go-live",
                    t, gi_log_date[1], gi_log_date[0])
    # Dong con thieu ngay / so luong theo kind x thang GHI DONG (khong co ngay nhap thi chi con thang ghi): van o core,
    # nhung moi tong theo thang se thieu chung. Sau B03e2b chi con dong nhap ma nhan khong co ban ghi ton song (DJVN 45
    # dong 20/09). B03e2e da chot 24/09: chu san pham khong lay so tu ban ghi ton DELETED -> giu NULL, chi log o day
    miss = {}
    for row in _psql("SELECT kind || '|' || coalesce(to_char(log_time, 'YYYY-MM'), '<NULL>') || '|' "
                     "|| count(*) FILTER (WHERE date IS NULL) || '|' || count(*) FILTER (WHERE qty IS NULL) "
                     "FROM %s.%s WHERE date IS NULL OR qty IS NULL GROUP BY kind, to_char(log_time, 'YYYY-MM') "
                     "ORDER BY 1" % (SCHEMA, t), db):
        k, m, nd, nq = row.split("|")
        miss.setdefault(k, {})[m] = (int(nd), int(nq))
    for k, months in sorted(miss.items()):
        log.warning("  %s kind=%s: %d dong thieu ngay, %d dong thieu so luong (theo thang ghi: %s) — tong nhap/xuat "
                    "theo thang THIEU cac dong nay (B03e2e da chot 24/09: khong lay so tu DELETED)",
                    t, k, sum(v[0] for v in months.values()), sum(v[1] for v in months.values()),
                    ", ".join("%s %d/%d" % (m, v[0], v[1]) for m, v in sorted(months.items())))
    nonpos, n_nan = {}, 0
    if t not in bad_type:
        for row in _psql("SELECT kind || '|' || count(*) FILTER (WHERE qty <= 0) || '|' "
                         "|| count(*) FILTER (WHERE qty = 'NaN' OR qty IN ('Infinity', '-Infinity')) "
                         "FROM %s.%s GROUP BY kind ORDER BY kind" % (SCHEMA, t), db):
            k, n_np, n_b = row.split("|")
            nonpos[k] = int(n_np)
            n_nan += int(n_b)
            if int(n_np):
                log.warning("  %s kind=%s: %s dong qty <= 0 (giu nguyen so MES)", t, k, n_np)
    if n_nan:
        errs.append("%s.qty NaN/Infinity %d dong" % (t, n_nan))
    # Ma loai phieu la: giu nguyen, chi dem (chua co ten ma — B03h)
    odd_type = {}
    for row in _psql("SELECT kind || '|' || coalesce(object_type, '<NULL>') || '|' || count(*) FROM %s.%s "
                     "WHERE object_type IS NULL OR object_type NOT IN (%s) GROUP BY kind, object_type ORDER BY 1"
                     % (SCHEMA, t, ", ".join(lr._lit(x) for x in sorted(MOVE_OBJECT_TYPES))), db):
        k, ot, n = row.split("|")
        odd_type.setdefault(k, {})[ot] = int(n)
    for k, v in sorted(odd_type.items()):
        log.warning("  %s kind=%s ma loai phieu la (giu nguyen): %s", t, k, ", ".join("%s %d dong" % kv for kv in sorted(v.items())))
    # Xuat y het cach < nguong: dem tren raw qua cung bo loc (core khong giu label_id / bin_id)
    src, a, key, dx = MOVE_SOURCE["GI"]
    gi_dup = int(_psql(
        "SELECT count(*) FILTER (WHERE x.i_dte_log_i - x.prev < interval '{sec} seconds') FROM (SELECT {a}.i_dte_log_i, "
        "lag({a}.i_dte_log_i) OVER (PARTITION BY {a}.i_gi_plan_id, {a}.label_id, {a}.gi_qty, {a}.bin_id, "
        "{a}.i_good_issue_date ORDER BY {a}.i_dte_log_i, {a}.{k}) AS prev FROM public.{s} {a} WHERE {f}) x"
        .format(sec=MOVE_GI_DUP_SECONDS, a=a, k=lr._q(key), s=lr._q(src), f=move_filter("GI", factory)), db)[0])
    if gi_dup:
        log.warning("  %s: %d dong xuat y het dong truoc cach < %ds (cung ke hoach/nhan/so luong/vi tri/ngay) — giu so "
                    "raw", t, gi_dup, MOVE_GI_DUP_SECONDS)
    # Nhan xuat vuot nhap (tren core, theo so nhan): xuat tung phan la binh thuong, vuot tong nhap thi khong.
    # B04n: nhap = GR + RT (nhap RETURN tu lich su cung la nhap that cua nhan, B04k); chi doi so trong log
    # B40h(3): cot lech kieu (vd qty text) -> sum(qty) vang loi psql giua --check; da SAI o cot kieu nen bo dem nay
    over = (0, 0)
    if t not in bad_type:
        r = _psql("WITH n AS (SELECT trim(label_no) AS l, sum(qty) FILTER (WHERE kind IN ('GR', 'RT')) AS nhap, "
                  "sum(qty) FILTER (WHERE kind = 'GI') AS gi FROM %s.%s WHERE nullif(trim(label_no), '') IS NOT NULL "
                  "GROUP BY trim(label_no)) SELECT count(*) FILTER (WHERE gi > nhap) || '|' "
                  "|| count(*) FILTER (WHERE gi IS NOT NULL AND nhap IS NULL) FROM n" % (SCHEMA, t), db)[0].split("|")
        over = (int(r[0]), int(r[1]))
    if over[0] or over[1]:
        log.warning("  %s: %d nhan xuat vuot tong nhap, %d nhan co xuat ma khong co dong nhap co so luong (chi dem)",
                    t, over[0], over[1])
    # B03e3c: fact_stock_move GIU vat tu theo ke hoach (moi dong nhap/xuat raw 20/09 deu co ke hoach). Chu san pham chot
    # vat tu cua nhan la theo NHAN -> chi dem dong ma nhan ra vat tu khac ke hoach va dong khong di duoc duong nhan;
    # lech that thi la luat moi can chu san pham quyet, khong tu doi.
    label_diff = {}
    for kind, (src, _a, key, _dx) in MOVE_SOURCE.items():
        r = _psql("SELECT count(*) FILTER (WHERE lm.i_material_master_id IS NOT NULL AND lm.i_code IS DISTINCT FROM "
                  "o.material_code) || '|' || count(*) FILTER (WHERE lm.i_material_master_id IS NULL) FROM {s}.{t} o "
                  "JOIN public.{src} x ON x.{k} = o.src_id {j} WHERE o.kind = {kind}"
                  .format(s=SCHEMA, t=t, src=lr._q(src), k=lr._q(key), j=_LABEL_MAT_JOIN.format(x="x"),
                          kind=lr._lit(kind)), db)[0].split("|")
        label_diff[kind] = (int(r[0]), int(r[1]))
    if any(v[0] or v[1] for v in label_diff.values()):
        log.warning("  %s: vat tu theo nhan so voi theo ke hoach (dong khac / dong khong di duoc duong nhan): %s — giu "
                    "vat tu theo ke hoach, chi dem", t, ", ".join("%s %d/%d" % ((k,) + v) for k, v in sorted(label_diff.items())))
    # B04k: so cua MES o nhanh RT — chi dem, khong SAI. Thieu phieu: dong RETURN/CANCEL song ma i_gr_plan_id NULL (bi
    # move_filter bo, khong biet nhap cho phieu nao). Phieu khac D020004: RETURN ghi len phieu loai khac, van giu.
    # CANCEL: so dong huy (qty am). Y het: cung phieu/nhan/ma/so luong/gio/vi tri — nhieu kha nang bam hai lan, giu so raw.
    # B04n: RETURN (khong tinh CANCEL — CANCEL am la binh thuong) mang so am. Truoc moc: du lieu dau trien khai, giu so
    # MES. Tu moc tro di: dem rieng, khong gan nhan — neu con phat sinh thi can chu SP xem. Khong ngay (process_time
    # NULL, B04o): so < / >= deu ra NULL nen roi khoi ca hai bucket -> dem rieng de khong mat dong. Chi dem, khong SAI.
    # B04o: MOT lan quet bang lich su. move_filter nam trong tung FILTER, KHONG o WHERE: no_plan dem chinh cac dong
    # i_gr_plan_id NULL ma move_filter bo. dup va not_return_type khac nguon/khac nhom nen la truy van con.
    r = _psql(_move_rt_note_sql(factory), db)[0].split("|")
    rt_note = {"no_plan": int(r[0]), "not_return_type": int(r[1]), "cancel": int(r[2]), "dup": int(r[3]),
               "dau_trien_khai": (int(r[4]), float(r[5])), "am_sau_moc": (int(r[6]), float(r[7])),
               "khong_ngay": (int(r[8]), float(r[9]))}
    log.info("  %s kind=RT (nhap SX RETURN, B04k): %d dong CANCEL, %d dong tren phieu khac %s, %d dong RETURN/CANCEL "
             "thieu phieu (bo), %d dong y het dong khac (giu)", t, rt_note["cancel"], rt_note["not_return_type"],
             MOVE_RT_GR_TYPE, rt_note["no_plan"], rt_note["dup"])
    log.info("  %s kind=RT: %d dong RETURN am truoc %s, tong %s — du lieu dau trien khai (giu so MES); %d dong RETURN "
             "am tu %s, tong %s; %d dong RETURN am khong ngay, tong %s", t, rt_note["dau_trien_khai"][0],
             MOVE_RT_DAU_TRIEN_KHAI, r[5], rt_note["am_sau_moc"][0], MOVE_RT_DAU_TRIEN_KHAI, r[7],
             rt_note["khong_ngay"][0], r[9])
    if stats is not None:
        stats.update(move_rt=rt_note)
        stats.update(move_by_kind=by_kind, move_label_dup=label_dup, move_key_diff=(n_core, n_raw), move_missing=miss,
                     move_nonpositive=nonpos, move_object_type_odd=odd_type, move_gi_dup=gi_dup, move_label_over=over,
                     move_label_diff=label_diff, move_qty_source=qsrc, move_gr_date_vs_sm=date_vs_sm,
                     move_gi_date_from_log=gi_log_date, move_label_raw_dup=label_raw_dup)
    return errs


def onhand_live(factory: str) -> str:
    """Bo loc dong raw ma core_90 giu: onhand_filter + bo nhan / dot in DELETED (B09c2b6, -v label_live_s). Chi --check
    dem raw dung; core_80 van dung onhand_filter tran cho ban ghi ton `sm` (khong thuoc luat 04/10)."""
    return "%s AND %s" % (onhand_filter(factory), label_live(ONHAND_SOURCE[1]))


def _onhand_raw_sql(factory: str, select: str, group: str = "") -> str:
    """Dong raw ton theo nhan qua CUNG bo loc nhu lan dung (onhand_live), khu nhan trung (moi label_id giu id nho nhat,
    nhan NULL khong khu) bang DISTINCT ON — core_90 dung row_number. `select`/`group` chay tren bang con `x`."""
    src, a, key = ONHAND_SOURCE
    return ("SELECT {sel} FROM (SELECT DISTINCT ON ({a}.label_id, CASE WHEN {a}.label_id IS NULL THEN {a}.{k} END) "
            "{a}.* FROM public.{s} {a} WHERE {f} ORDER BY {a}.label_id, CASE WHEN {a}.label_id IS NULL THEN {a}.{k} END, "
            "{a}.{k}) x{g}".format(sel=select, a=a, k=lr._q(key), s=lr._q(src), f=onhand_live(factory),
                                   g=" GROUP BY " + group if group else ""))


# Vat tu theo nhan (B03e3c) viet MOT lan cho phan chi log cua --check (ly do hong duong nhan o ton, so voi ke hoach o
# nhap/xuat). `{x}` = bang raw co label_id + label_factory_code. KHONG dung cho phep tinh lai doc lap (_onhand_keys_sql
# tu viet CTE rieng) de mot loi o day khong bi hai phia cung lap lai.
_LABEL_MAT_JOIN = (
    "LEFT JOIN public.t_label l ON (l.label_id, l.i_factory_code) = ({x}.label_id, {x}.label_factory_code) "
    "LEFT JOIN public.t_label_detail d ON (d.label_detail_id, d.i_factory_code) = "
    "(l.label_detail_id, l.label_detail_factory_code) "
    "LEFT JOIN public.t_md_material_master lm ON (lm.i_material_master_id, lm.i_factory_code) = "
    "(d.i_material_id, d.i_material_factory_code)")
# Ly do dong khong di duoc duong nhan, theo thu tu gay tren duong: label_id NULL / khong co t_label / nhan khong tro
# chi tiet / chi tiet mo coi (tro nha may khac hoac khong co) / chi tiet khong ra danh muc vat tu
_LABEL_MISS_CASE = (
    "CASE WHEN {x}.label_id IS NULL THEN 'khong_nhan' WHEN l.label_id IS NULL THEN 'khong_t_label' "
    "WHEN l.label_detail_id IS NULL THEN 'chi_tiet_null' WHEN d.label_detail_id IS NULL THEN 'chi_tiet_mo_coi' "
    "WHEN lm.i_material_master_id IS NULL THEN 'khong_ra_danh_muc' END")


def _onhand_keys_sql() -> str:
    """Tinh lai TUNG dong fact_stock_onhand tu raw, DOC LAP voi file SQL dung bang va onhand_filter / STATE_LIVE (B03e3,
    cung kieu _move_keys_sql): bo DELETED bang NOT IN trong CTE MATERIALIZED, khu nhan bang DISTINCT ON tren phan co
    nhan + UNION ALL phan khong nhan. Vat tu (B03e3c): nhan -> vat tu trong MOT CTE bang JOIN + GROUP BY (lan dung noi
    chuoi LEFT JOIN), du phong ke hoach nhap qua JOIN trong CTE rieng, don vi qua CTE uom rieng. EXCEPT hai chieu tren
    (src_id, material_id, material_code, material_name, unit, material_source, stock_status, stock_qty lam tron,
    bin_code): sua tay so ton / id-ma-ten-don vi vat tu / nguon vat tu / xoa hay chen dong -> SAI, in 5 dong dau moi
    chieu."""
    return (
        # B09c2b6: nhan chet = nhan DELETED hoac dot in DELETED. Viet tay ('DELETED' IN (...) + anti-join), KHONG goi
        # label_dead / label_live: bo dieu kien o core_90 thi phep tinh nay phai lech
        "WITH dlab AS MATERIALIZED (SELECT t.label_id AS lab, t.i_factory_code AS lf FROM public.t_label t "
        "LEFT JOIN public.t_label_detail dt ON dt.label_detail_id = t.label_detail_id "
        "AND dt.i_factory_code = t.label_detail_factory_code WHERE 'DELETED' IN (t.i_state, dt.i_state)), "
        "s0 AS MATERIALIZED (SELECT m.stock_movement_id AS id, m.label_id AS lab, m.label_factory_code AS lf, "
        "m.i_gr_plan_id AS pid, m.gr_plan_factory_code AS pf, m.bin_id AS bid, m.bin_factory_code AS bf, "
        "m.stock_status AS st, m.stock_qty AS q FROM public.t_stock_movement m LEFT JOIN (SELECT DISTINCT lab, lf "
        "FROM dlab) dz ON dz.lab = m.label_id AND dz.lf = m.label_factory_code "
        "WHERE m.i_state NOT IN ('DELETED') AND dz.lab IS NULL), "
        "s AS (SELECT * FROM (SELECT DISTINCT ON (lab) * FROM s0 WHERE lab IS NOT NULL ORDER BY lab, id) y "
        "UNION ALL SELECT * FROM s0 WHERE lab IS NULL), "
        # ten don vi cua danh muc: uom DELETED (hoac i_state NULL) khong dung, gom cach viet nhu cot unit cua core
        "uo AS (SELECT i_uom_id AS uid, i_factory_code AS uf, nullif(upper(trim(i_code)), '') AS u FROM public.t_md_uom "
        "WHERE i_state NOT IN ('DELETED')), "
        "mu AS (SELECT mm.i_material_master_id AS mid, mm.i_factory_code AS mf, mm.i_code AS code, mm.i_name AS nm, "
        "uo.u FROM public.t_md_material_master mm LEFT JOIN uo ON (uo.uid, uo.uf) = (mm.i_main_unit, mm.main_i_factory_code)), "
        # n = so dong danh muc ma nhan tro toi: co dong la di duoc duong nhan ke ca khi i_code NULL (lan dung xet id)
        "ml AS (SELECT t.label_id AS lab, t.i_factory_code AS lf, min(mu.mid) AS mid, min(mu.code) AS code, "
        "min(mu.nm) AS nm, min(mu.u) AS u, count(*) AS n "
        "FROM public.t_label t JOIN public.t_label_detail dt ON dt.label_detail_id = t.label_detail_id "
        "AND dt.i_factory_code = t.label_detail_factory_code JOIN mu "
        "ON mu.mid = dt.i_material_id AND mu.mf = dt.i_material_factory_code "
        "GROUP BY t.label_id, t.i_factory_code), "
        "mg AS (SELECT p.i_gr_plan_id AS pid, p.i_factory_code AS pf, mu.mid, mu.code, mu.nm, mu.u "
        "FROM public.t_md_good_receipt_plan p JOIN mu ON (mu.mid, mu.mf) = (p.material_id, p.material_factory_code)), "
        "w AS (SELECT s.id AS src_id, CASE WHEN ml.n IS NOT NULL THEN ml.mid ELSE mg.mid END AS material_id, "
        "CASE WHEN ml.n IS NOT NULL THEN ml.code ELSE mg.code END AS material_code, "
        "CASE WHEN ml.n IS NOT NULL THEN ml.nm ELSE mg.nm END AS material_name, "
        "CASE WHEN ml.n IS NOT NULL THEN ml.u ELSE mg.u END AS unit, "
        "CASE WHEN ml.n IS NOT NULL THEN 't_label' WHEN mg.pid IS NOT NULL THEN 'gr_plan' END AS material_source, "
        "s.st AS stock_status, round(s.q::numeric, {r}) AS q, b.i_code AS bin_code FROM s "
        "LEFT JOIN ml ON (ml.lab, ml.lf) = (s.lab, s.lf) "
        "LEFT JOIN mg ON (mg.pid, mg.pf) = (s.pid, s.pf) AND ml.n IS NULL "
        "LEFT JOIN public.t_md_bin b ON (b.i_bin_id, b.i_factory_code) = (s.bid, s.bf)), "
        "c AS (SELECT src_id, material_id, material_code, material_name, unit, material_source, stock_status, "
        "round(stock_qty, {r}) AS q, bin_code FROM {sc}.{t}), "
        "a AS (SELECT * FROM c EXCEPT SELECT * FROM w), b AS (SELECT * FROM w EXCEPT SELECT * FROM c) "
        "SELECT 'n|' || (SELECT count(*) FROM a) || '|' || (SELECT count(*) FROM b) "
        "UNION ALL (SELECT 'a|' || concat_ws(':', {cols}) FROM a ORDER BY 1 LIMIT {n}) "
        "UNION ALL (SELECT 'b|' || concat_ws(':', {cols}) FROM b ORDER BY 1 LIMIT {n})"
        .format(r=STOCK_KEY_ROUND, sc=SCHEMA, t=ONHAND_TABLE, n=STOCK_KEY_SHOW,
                cols=_show_cols("src_id, material_id, material_code, material_name, unit, material_source, stock_status, "
                                "q, bin_code")))


def _check_onhand(db: str, have: set, bad_type: set, stats, factory: str = "") -> list:
    """fact_stock_onhand (B03e3). Loi cua kho: so dong lech raw qua cung bo loc + khu nhan, src_id/label_id trung,
    stock_status la, blocked sai, stock_qty NaN, lech phep tinh lai doc lap, tong stock_qty theo stock_status lech raw.
    So cua MES chi log: nhan trung da bo, lech gr_qty - total_gi_qty - stock_qty theo operation_type, dong thieu vat
    tu, dong khong di duoc duong nhan theo ly do, nhan nhap truoc moc go-live con ton, lech voi fact_stock_move."""
    errs = []
    t = ONHAND_TABLE
    src, a, key = ONHAND_SOURCE
    n_core = int(_psql("SELECT count(*) FROM %s.%s" % (SCHEMA, t), db)[0])
    n_raw = int(_psql(_onhand_raw_sql(factory, "count(*)"), db)[0])
    log.info("  %s.%s %d dong / public.%s %d dong (loc: %s, khu nhan trung)", SCHEMA, t, n_core, src, n_raw,
             onhand_live(factory))
    if n_core != n_raw:
        errs.append("%s %d dong != %s %d dong theo dieu kien loc + khu nhan trung" % (t, n_core, src, n_raw))
    # count(label_id)/count(DISTINCT label_id) deu bo NULL: dong khong nhan (giu co y) khong bi coi la trung nhau
    r = _psql("SELECT count(*) - count(DISTINCT src_id), count(label_id) - count(DISTINCT label_id) FROM %s.%s"
              % (SCHEMA, t), db)[0].split("|")
    if int(r[0]):
        errs.append("%s trung src_id: %s dong thua" % (t, r[0]))
    if int(r[1]):
        errs.append("%s trung label_id: %s dong thua (mot nhan chi mot dong ton)" % (t, r[1]))
    # stock_status la: in kem gia tri; NULL cung la la (khong biet hang dung duoc hay bi khoa)
    known = ", ".join(lr._lit(x) for x in sorted(ONHAND_STATUS))
    odd = _psql("SELECT coalesce(stock_status, '<NULL>') || ' (' || count(*) || ' dong)' FROM %s.%s "
                "WHERE stock_status IS NULL OR stock_status NOT IN (%s) GROUP BY stock_status ORDER BY 1 LIMIT 10"
                % (SCHEMA, t, known), db)
    if odd:
        errs.append("%s co stock_status la: %s" % (t, ", ".join(odd)))
    if t in bad_type:
        # stock_qty/blocked sai kieu thi sum()/so sanh duoi day se loi -> loi kieu da duoc bao
        return errs
    n_bl = int(_psql("SELECT count(*) FROM %s.%s WHERE blocked IS DISTINCT FROM (stock_status = %s)"
                     % (SCHEMA, t, lr._lit(ONHAND_BLOCKED)), db)[0])
    if n_bl:
        errs.append("%s %d dong blocked khong khop stock_status %s" % (t, n_bl, ONHAND_BLOCKED))
    n_nan = int(_psql("SELECT count(*) FROM %s.%s WHERE stock_qty = 'NaN' OR stock_qty IN ('Infinity', '-Infinity')"
                      % (SCHEMA, t), db)[0])
    if n_nan:
        errs.append("%s.stock_qty NaN/Infinity %d dong" % (t, n_nan))
    # Tong ton theo stock_status: core vs raw qua cung bo loc. KHONG co tong chung: BLOCKED la hang bi khoa.
    core, raw = {}, {}
    for row in _psql("SELECT coalesce(stock_status, '<NULL>') || '|' || count(*) || '|' "
                     "|| coalesce(sum(stock_qty)::text, '0') FROM %s.%s GROUP BY stock_status" % (SCHEMA, t), db):
        k, n, s = row.split("|")
        core[k] = (int(n), s)
    for row in _psql(_onhand_raw_sql(factory, "coalesce(x.stock_status, '<NULL>') || '|' || count(*) || '|' "
                                     "|| coalesce(sum(x.stock_qty::numeric)::text, '0')", "x.stock_status"), db):
        k, n, s = row.split("|")
        raw[k] = (int(n), s)
    for k in sorted(set(core) | set(raw)):
        cn, cs = core.get(k, (0, "0"))
        rn, rs = raw.get(k, (0, "0"))
        log.info("  %s stock_status=%s (%s): %d dong, ton %s / raw %d dong, ton %s", t, k, ONHAND_STATUS.get(k, "?"),
                 cn, cs, rn, rs)
        if _qty_differs(cs, rs):
            errs.append("%s stock_status=%s tong stock_qty %s != raw %s" % (t, k, cs, rs))
    # Doi chieu doc lap tung dong
    rows = _psql(_onhand_keys_sql(), db)
    head = rows[0].split("|")
    n_a, n_b = int(head[1]), int(head[2])
    only_core = [x[2:] for x in rows[1:] if x.startswith("a|")]
    only_raw = [x[2:] for x in rows[1:] if x.startswith("b|")]
    if n_a or n_b:
        errs.append("%s lech phep tinh lai doc lap (src_id:id vat tu:ma:ten:don vi:nguon vat tu:stock_status:stock_qty:bin): "
                    "%d dong chi co o core%s; "
                    "%d dong chi co o raw%s" % (t, n_a, " (%s)" % ", ".join(only_core) if only_core else "", n_b,
                                                " (%s)" % ", ".join(only_raw) if only_raw else ""))
    # --- tu day chi log: so cua MES
    # Nhan trung sau loc: so nhan, so dong bo
    r = _psql("SELECT count(*) || '|' || coalesce(sum(n - 1), 0) FROM (SELECT count(*) AS n FROM public.{s} {a} "
              "WHERE {f} AND {a}.label_id IS NOT NULL GROUP BY {a}.label_id HAVING count(*) > 1) d"
              .format(s=lr._q(src), a=a, f=onhand_live(factory)), db)[0].split("|")
    label_dup = (int(r[0]), int(r[1]))
    if label_dup[0]:
        log.info("  %s: %d nhan trung -> bo %d dong (giu id nho nhat)", t, label_dup[0], label_dup[1])
    # gr_qty - total_gi_qty != stock_qty theo operation_type: ADJUST/BLOCK/MOVE doi ton ngoai nhap/xuat -> giu so MES
    ident = {}
    for row in _psql("SELECT coalesce(operation_type, '<NULL>') || '|' || count(*) || '|' "
                     "|| coalesce(sum(coalesce(gr_qty, 0) - coalesce(total_gi_qty, 0) - coalesce(stock_qty, 0))::text, '0') "
                     "FROM %s.%s WHERE abs(coalesce(gr_qty, 0) - coalesce(total_gi_qty, 0) - coalesce(stock_qty, 0)) > %s "
                     "GROUP BY operation_type ORDER BY 1" % (SCHEMA, t, STOCK_QTY_TOL), db):
        k, n, s = row.split("|")
        ident[k] = (int(n), s)
    if ident:
        log.warning("  %s: %d dong gr_qty - total_gi_qty != stock_qty (theo operation_type: %s) — giu stock_qty cua MES",
                    t, sum(v[0] for v in ident.values()), ", ".join("%s %d dong %s" % (k, v[0], v[1])
                                                                   for k, v in sorted(ident.items())))
    # Nguon vat tu va dong thieu vat tu (+ tong ton cua chung)
    msrc, no_mat = {}, (0, 0, "0")
    for row in _psql("SELECT coalesce(material_source, '<NULL>') || '|' || count(*) || '|' "
                     "|| count(*) FILTER (WHERE stock_qty <> 0) || '|' || coalesce(sum(stock_qty)::text, '0') "
                     "FROM %s.%s GROUP BY material_source ORDER BY 1" % (SCHEMA, t), db):
        k, n, nz, s = row.split("|")
        msrc[k] = int(n)
        if k == "<NULL>":
            no_mat = (int(n), int(nz), s)
    log.info("  %s nguon vat tu: %s", t, ", ".join("%s %d dong" % kv for kv in sorted(msrc.items())) or "0")
    if no_mat[0]:
        log.warning("  %s: %d dong khong ra vat tu (nhan khong ra vat tu, khong ke hoach nhap), %d dong con ton, "
                    "tong ton %s", t, no_mat[0], no_mat[1], no_mat[2])
    # Dong khong di duoc duong nhan theo ly do (dong / con ton / tong ton): cac dong nay dang dung ke hoach nhap hoac
    # thieu vat tu. Tinh tren raw cua dong core (core khong giu label_factory_code).
    label_miss = {}
    for row in _psql("SELECT r || '|' || count(*) || '|' || count(*) FILTER (WHERE q <> 0) || '|' "
                     "|| coalesce(sum(q)::text, '0') FROM (SELECT {c} AS r, o.stock_qty AS q FROM {s}.{t} o "
                     "JOIN public.t_stock_movement sm ON sm.stock_movement_id = o.src_id {j}) x WHERE r IS NOT NULL "
                     "GROUP BY r ORDER BY r".format(c=_LABEL_MISS_CASE.format(x="sm"), s=SCHEMA, t=t,
                                                    j=_LABEL_MAT_JOIN.format(x="sm")), db):
        k, n, nz, s = row.split("|")
        label_miss[k] = (int(n), int(nz), s)
    if label_miss:
        log.warning("  %s: dong khong di duoc duong nhan (dong/con ton/tong ton): %s", t,
                    ", ".join("%s %d/%d/%s" % ((k,) + v) for k, v in sorted(label_miss.items())))
    # Dong khong nhan: van la ton that nen giu va cong vao tong; khong truy duoc nhan / vat tu qua lan xuat -> dem
    # (dong, con ton, tong ton) de khong ai tuong so do bi giau
    r = _psql("SELECT count(*) || '|' || count(*) FILTER (WHERE stock_qty <> 0) || '|' "
              "|| coalesce(sum(stock_qty)::text, '0') FROM %s.%s WHERE label_id IS NULL" % (SCHEMA, t), db)[0].split("|")
    no_label = (int(r[0]), int(r[1]), r[2])
    if no_label[0]:
        log.warning("  %s: %d dong khong co nhan (label_id NULL), %d con ton, tong ton %s — giu trong ton", t,
                    no_label[0], no_label[1], no_label[2])
    # Nhan nhap truoc moc go-live (chi co mot moc thi moi co dong)
    r = _psql("SELECT count(*) || '|' || count(*) FILTER (WHERE stock_qty <> 0) || '|' "
              "|| coalesce(sum(stock_qty)::text, '0') FROM %s.%s WHERE before_go_live" % (SCHEMA, t), db)[0].split("|")
    before = (int(r[0]), int(r[1]), r[2])
    if before[0]:
        log.warning("  %s: %d nhan nhap truoc moc go-live %s (%d con ton, tong ton %s) — anh chup giu nguyen, co "
                    "before_go_live", t, before[0], onhand_go_live(factory), before[1], before[2])
    # Lech voi fact_stock_move theo so nhan: gr_qty vs tong nhap, total_gi_qty vs tong xuat. fact_stock_move cat moc
    # go-live va thieu so luong nhap (B03e2b) -> lech la chuyen binh thuong, chi dem.
    vs_move = None
    if MOVE_TABLE in have and MOVE_TABLE not in bad_type:
        r = _psql("WITH m AS (SELECT trim(label_no) AS l, sum(qty) FILTER (WHERE kind = 'GR') AS gr, "
                  "sum(qty) FILTER (WHERE kind = 'GI') AS gi FROM {s}.{m} WHERE nullif(trim(label_no), '') IS NOT NULL "
                  "GROUP BY trim(label_no)), o AS (SELECT trim(label_no) AS l, gr_qty, total_gi_qty FROM {s}.{t} "
                  "WHERE nullif(trim(label_no), '') IS NOT NULL) "
                  "SELECT count(*) || '|' || count(m.l) || '|' "
                  "|| count(*) FILTER (WHERE abs(coalesce(o.gr_qty, 0) - coalesce(m.gr, 0)) > {tol}) || '|' "
                  "|| count(*) FILTER (WHERE abs(coalesce(o.total_gi_qty, 0) - coalesce(m.gi, 0)) > {tol}) "
                  "FROM o LEFT JOIN m ON m.l = o.l".format(s=SCHEMA, m=MOVE_TABLE, t=t, tol=STOCK_QTY_TOL), db)[0].split("|")
        vs_move = tuple(int(x) for x in r)
        log.info("  %s so voi %s theo so nhan: %d nhan co label_no, %d co trong nhap/xuat, lech gr_qty %d, lech "
                 "total_gi_qty %d (chi dem)", t, MOVE_TABLE, *vs_move)
    if stats is not None:
        stats.update(onhand_rows=(n_core, n_raw), onhand_by_status=core, onhand_key_diff=(n_a, n_b),
                     onhand_label_dup=label_dup, onhand_identity=ident, onhand_material_source=msrc,
                     onhand_no_material=no_mat, onhand_no_label=no_label, onhand_before_go_live=before,
                     onhand_vs_move=vs_move, onhand_label_miss=label_miss)
    return errs


def _ua_keys_sql(factory: str, samples: bool = False) -> str:
    """Recompute every fact_user_action row from raw, INDEPENDENT of core_95 and of the build-time
    filter / date expressions: raw columns are renamed in the CTE, the date is cast first and the
    go-live mark is applied by hand on the cast date. Both directions are compared on every core
    column (except factory): a mismatch is an error, with the first 5 rows of each direction shown.

    Why not the old form (a MATERIALIZED pair of whole-row composites over a FULL JOIN on the key
    alone): on TMS (11.6M rows, no go-live mark) that join carried a 3133-byte row pair per row
    through the hash table, spilled ~4.6 GB of temp and took 97.5 s against the 120 s statement
    timeout (S2 EXPLAIN ANALYZE, 2026-11-17); raising work_mem alone still spilled ~3.3 GB, and
    EXCEPT in both directions was worse (107 s, sorting wide rows). This form instead hashes only
    a narrow pair: each side independently reduces a row to (id, dg), where dg is an md5 over a
    length-prefixed, NULL-tagged rendering of all 10 compared columns, so equal rows get equal
    digests and any single-column difference changes the digest. The FULL JOIN then runs on
    (id, dg): its hash rows are tens of bytes, nothing wide is materialized, and the join result
    keeps only mismatches (one side missing). a = core rows with no raw row of the same id and
    digest (missing in raw or different content), b = the reverse. Duplicate keys multiply in the
    join exactly as before and are still reported by the separate src_id duplicate count and the
    per-month counts.

    The default call returns only the 'n|<a>|<b>' count line. With samples=True it returns the
    'a|...' / 'b|...' sample lines (same display columns, same string order, same limit as
    before); the caller asks for samples only when a count is non-zero, so wide rows are touched
    only on the error path, never on the passing path that used to time out."""
    d = go_live_date(factory)
    since = ("WHERE x.d IS NULL OR x.d >= DATE %s" % lr._lit(d)) if d else ""

    def dg(exprs):
        # One term per compared column: 'N' for NULL, else 'V' + length + ':' + text, so the
        # concatenation cannot alias two different rows (no separator or NULL ambiguity).
        return "md5(%s)" % " || chr(31) || ".join(
            "CASE WHEN (%s) IS NULL THEN 'N' ELSE 'V' || length((%s)::text)::text || ':' || (%s)::text END"
            % (e, e, e) for e in exprs)

    raw_dg = dg(["i_user_action_log_id", "i_start_time_request", "i_action_date::date", "i_user_id",
                 "i_page_id", "i_group_page_id", "i_widget_id", "i_method", "i_action_type",
                 "i_time_request"])
    core_dg = dg(["src_id", "start_time", "date", "user_id", "page_id", "group_page_id",
                  "widget_id", "method", "action_type", "ms"])
    if not samples:
        return (
            "WITH r AS (SELECT i_user_action_log_id AS id, i_action_date::date AS d, %s AS dg "
            "FROM public.t_user_action_log), "
            "w AS (SELECT x.id, x.dg FROM r x {since}), "
            "c AS (SELECT src_id AS id, %s AS dg FROM {s}.{t}), "
            "j AS (SELECT c.id AS cid, w.id AS wid FROM c FULL JOIN w ON w.id = c.id AND w.dg = c.dg "
            "WHERE c.id IS NULL OR w.id IS NULL) "
            "SELECT 'n|' || (SELECT count(*) FROM j WHERE cid IS NOT NULL) || '|' || "
            "(SELECT count(*) FROM j WHERE wid IS NOT NULL)"
            % (raw_dg, core_dg)).format(since=since, s=SCHEMA, t=UA_TABLE)
    return (
        "WITH r AS (SELECT i_user_action_log_id AS id, i_start_time_request AS st, i_action_date::date AS d, "
        "i_user_id AS em, i_page_id AS pg, i_group_page_id AS gp, i_widget_id AS wg, i_method AS me, "
        "i_action_type AS ac, i_time_request AS ms, %s AS dg FROM public.t_user_action_log), "
        "w AS (SELECT x.* FROM r x {since}), "
        "c AS (SELECT src_id AS id, start_time AS st, date AS d, user_id AS em, page_id AS pg, "
        "group_page_id AS gp, widget_id AS wg, method AS me, action_type AS ac, ms, %s AS dg FROM {s}.{t}), "
        "k AS (SELECT c.id AS cid, w.id AS wid, c.st AS cst, c.d AS cd, c.pg AS cpg, c.me AS cme, "
        "c.ac AS cac, c.ms AS cms, w.st AS wst, w.d AS wd, w.pg AS wpg, w.me AS wme, w.ac AS wac, "
        "w.ms AS wms FROM c FULL JOIN w ON w.id = c.id AND w.dg = c.dg "
        "WHERE c.id IS NULL OR w.id IS NULL), "
        "a AS (SELECT cid AS id, cst AS st, cd AS d, cpg AS pg, cme AS me, cac AS ac, cms AS ms "
        "FROM k WHERE cid IS NOT NULL), "
        "b AS (SELECT wid AS id, wst AS st, wd AS d, wpg AS pg, wme AS me, wac AS ac, wms AS ms "
        "FROM k WHERE wid IS NOT NULL) "
        "(SELECT 'a|' || concat_ws(':', {cols}) FROM a ORDER BY 1 LIMIT {n}) "
        "UNION ALL (SELECT 'b|' || concat_ws(':', {cols}) FROM b ORDER BY 1 LIMIT {n})"
        % (raw_dg, core_dg)).format(since=since, s=SCHEMA, t=UA_TABLE, n=STOCK_KEY_SHOW,
                                    cols=_show_cols("id, st, d, pg, me, ac, ms"))


def _check_user_action(db: str, bad_type: set, stats, factory: str = "") -> list:
    """fact_user_action (B03f2a). Loi cua kho: so dong theo thang (ngay VN) lech raw qua cung fact_filter, src_id
    trung, lech phep tinh lai doc lap. So cua MES chi log: date khac ngay VN tinh tu start_time UTC, ms lech hieu
    end - start, dong khong co page_id. Email nguoi dung KHONG bao gio in ra log (chi dem)."""
    errs = []
    t = UA_TABLE
    r = _psql("SELECT count(*) - count(DISTINCT src_id) FROM %s.%s" % (SCHEMA, t), db)[0]
    if int(r):
        errs.append("%s trung src_id: %s dong thua" % (t, r))
    src, alias = FACT_SOURCE[t]
    core, raw = {}, {}
    for row in _psql("SELECT coalesce(to_char(date, 'YYYY-MM'), '<NULL>') || '|' || count(*) FROM %s.%s "
                     "GROUP BY to_char(date, 'YYYY-MM')" % (SCHEMA, t), db):
        m, n = row.split("|")
        core[m] = int(n)
    for row in _psql("SELECT coalesce(to_char(%s, 'YYYY-MM'), '<NULL>') || '|' || count(*) FROM public.%s %s WHERE %s "
                     "GROUP BY to_char(%s, 'YYYY-MM')" % (FACT_DATE[t], lr._q(src), alias, fact_filter(t, factory),
                                                           FACT_DATE[t]), db):
        m, n = row.split("|")
        raw[m] = int(n)
    bad = ["%s core %d != raw %d" % (m, core.get(m, 0), raw.get(m, 0))
           for m in sorted(set(core) | set(raw)) if core.get(m, 0) != raw.get(m, 0)]
    if bad:
        errs.append("%s lech raw theo thang o %d thang: %s%s" % (t, len(bad), "; ".join(bad[:5]),
                                                               " ..." if len(bad) > 5 else ""))
    log.info("  %s.%s theo thang (ngay VN): %s", SCHEMA, t, ", ".join("%s %d" % kv for kv in sorted(core.items())) or "0")
    rows = _psql(_ua_keys_sql(factory), db)
    head = rows[0].split("|")
    n_core, n_raw = int(head[1]), int(head[2])
    if n_core or n_raw:
        # Samples are fetched only on a mismatch, so the passing path runs the narrow count
        # query alone; the parsing and the error text below are unchanged.
        rows = rows + _psql(_ua_keys_sql(factory, samples=True), db)
    only_core = [x[2:] for x in rows[1:] if x.startswith("a|")]
    only_raw = [x[2:] for x in rows[1:] if x.startswith("b|")]
    if n_core or n_raw:
        errs.append("%s lech phep tinh lai doc lap (src_id:start_time:date:page:method:action:ms): %d dong chi co o "
                    "core%s; %d dong chi co o raw%s" % (t, n_core, " (%s)" % ", ".join(only_core) if only_core else "",
                                                        n_raw, " (%s)" % ", ".join(only_raw) if only_raw else ""))
    tz_diff = ms_diff = None
    r = _psql("SELECT count(DISTINCT user_id) || '|' || count(*) FILTER (WHERE page_id IS NULL) FROM %s.%s"
              % (SCHEMA, t), db)[0].split("|")
    users, page_null = int(r[0]), int(r[1])
    if t not in bad_type:
        # date la ngay VN do MES ghi; start_time UTC -> (start_time + 7 gio)::date phai trung. Lech la so MES
        # (raw 20/09 TMS 25 dong, DJVN 0) -> chi dem
        tz_diff = int(_psql("SELECT count(*) FROM %s.%s WHERE date <> (start_time + interval '%d hours')::date"
                            % (SCHEMA, t, UA_TZ_HOURS), db)[0])
        if tz_diff:
            log.warning("  %s %d dong date khac ngay VN cua start_time (+%d gio) — giu ngay MES ghi", t, tz_diff,
                        UA_TZ_HOURS)
    # Core khong giu moc ket thuc -> dem tren raw qua cung bo loc cua lan dung
    ms_diff = int(_psql("SELECT count(*) FILTER (WHERE abs({a}.i_time_request - extract(epoch FROM ({a}.i_end_time_request "
                        "- {a}.i_start_time_request)) * 1000) > {ms}) FROM public.{s} {a} WHERE {f}"
                        .format(a=alias, s=lr._q(src), f=fact_filter(t, factory), ms=UA_MS_DIFF), db)[0])
    if ms_diff:
        log.warning("  %s %d dong ms lech hieu end - start qua %d ms — giu so MES", t, ms_diff, UA_MS_DIFF)
    log.info("  %s %d nguoi dung, %d dong khong co page_id", t, users, page_null)
    if stats is not None:
        stats.update(ua_by_month=core, ua_raw_by_month=raw, ua_key_diff=(n_core, n_raw), ua_tz_diff=tz_diff,
                     ua_ms_diff=ms_diff, ua_users=users, ua_page_null=page_null)
    return errs


def _pm_keys_sql(factory: str, as_of: str) -> str:
    """Tinh lai TUNG phieu fact_maintenance tu raw, DOC LAP voi core_65 va fact_filter / PM_FILTER / FACT_DATE: loc
    DELETED bang NOT IN trong CTE MATERIALIZED (truoc moi ::date), ngay rong bang CASE + btrim, plan_date bang SIMILAR
    TO (khong phai regex cua core), moc viet tay tren ngay da ep. May PHAI di qua bang noi t_maintenance_equipment ->
    sua core de noi thang maintenance_equipment_id = id may thi equipment_code lech o dong co id trung so -> SAI.
    EXCEPT hai chieu tren (src_id, equipment_id, equipment_code, date, plan_date, done, pm_type, is_future, line_code,
    plan_code, pm_cycle, app_status, request_id, line_id — B40c, id chuyen cua may qua danh muc li): bang nho (~500
    dong moi nha may) nen khong can FULL JOIN nhu nhat ky thao tac. is_future so voi ngay trong ten DB (as_of_date) —
    ngay anh chup, khong phai hom nay."""
    d = go_live_date(factory)
    since = ("WHERE x.d IS NULL OR x.d >= DATE %s" % lr._lit(d)) if d else ""
    return (
        "WITH r AS MATERIALIZED (SELECT pm_result_id AS id, maintenance_equipment_id AS mid, equipment_factory_code AS mf, "
        "actual_pm_date AS ad, pm_plan_date AS pd, i_pm_result AS ok, app_status AS st, i_maintenance_request_id AS rq "
        "FROM public.t_pm_result WHERE i_state NOT IN ('DELETED')), "
        "x AS (SELECT r.*, CASE WHEN r.ad IS NULL OR btrim(r.ad) = '' THEN NULL ELSE btrim(r.ad)::date END AS d FROM r), "
        "w AS (SELECT x.* FROM x {since}), "
        "me AS (SELECT maintenance_equipment_id AS mid, i_factory_code AS mf, equipment_id AS eid, "
        "equipment_factory_code AS ef, pm_schedule_id AS sid, pm_schedule_factory_code AS sf "
        "FROM public.t_maintenance_equipment), "
        "eq AS (SELECT i_equipment_id_id AS eid, i_factory_code AS ef, i_code AS code, i_equipment_line_id AS lid, "
        "line_i_factory_code AS lf FROM public.t_md_equipment_id), "
        "li AS (SELECT line_id AS lid, i_factory_code AS lf, i_code AS lc FROM public.t_md_line), "
        "sc AS (SELECT pm_schedule_id AS sid, i_factory_code AS sf, pm_type AS pt, plan_id AS pc, pm_cycle AS cy "
        "FROM public.t_pm_schedule), "
        # Ngay ke hoach: SIMILAR TO (dang) + pg_input_is_valid (ngay co that, vd '2026-02-30' la khong)
        "k AS (SELECT w.id, me.eid, eq.code, w.d, "
        "CASE WHEN w.pd SIMILAR TO '[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}' AND pg_input_is_valid(w.pd, 'date') "
        "THEN w.pd::date END AS pd, "
        "coalesce(w.ok, false) AS ok, sc.pt, CASE WHEN w.d IS NULL THEN NULL ELSE w.d > DATE {asof} END AS fu, "
        "li.lc, sc.pc, sc.cy, w.st, w.rq, li.lid AS ln FROM w "
        "LEFT JOIN me ON me.mid = w.mid AND me.mf = w.mf "
        "LEFT JOIN eq ON eq.eid = me.eid AND eq.ef = me.ef "
        "LEFT JOIN li ON li.lid = eq.lid AND li.lf = eq.lf "
        "LEFT JOIN sc ON sc.sid = me.sid AND sc.sf = me.sf), "
        "c AS (SELECT src_id AS id, equipment_id AS eid, equipment_code AS code, date AS d, plan_date AS pd, "
        "done AS ok, pm_type AS pt, is_future AS fu, line_code AS lc, plan_code AS pc, pm_cycle AS cy, "
        "app_status AS st, request_id AS rq, line_id AS ln FROM {s}.{t}), "
        "a AS (SELECT * FROM c EXCEPT ALL SELECT * FROM k), b AS (SELECT * FROM k EXCEPT ALL SELECT * FROM c) "
        "SELECT 'n|' || (SELECT count(*) FROM a) || '|' || (SELECT count(*) FROM b) "
        "UNION ALL (SELECT 'a|' || concat_ws(':', {cols}) FROM a ORDER BY 1 LIMIT {n}) "
        "UNION ALL (SELECT 'b|' || concat_ws(':', {cols}) FROM b ORDER BY 1 LIMIT {n})"
        .format(since=since, s=SCHEMA, t=PM_TABLE, n=STOCK_KEY_SHOW, asof=lr._lit(as_of),
                cols=_show_cols("id, eid, code, d, pd, ok, pt, fu, lc, pc, cy, st, rq, ln")))


def _check_maintenance(db: str, bad_type: set, stats, factory: str = "") -> list:
    """fact_maintenance (B03f2b). Loi cua kho: src_id trung, lech phep tinh lai doc lap (may qua bang noi, ngay,
    done, pm_type). So dong so voi raw da lam o vong FACT_SOURCE cua _check_facts. Chi log (so MES): phieu khong ra
    may (bang noi / may mo coi), plan_date rac, phieu ngay sau anh chup (is_future), pm_no trung."""
    errs = []
    t = PM_TABLE
    r = _psql("SELECT count(*) - count(DISTINCT src_id) FROM %s.%s" % (SCHEMA, t), db)[0]
    if int(r):
        errs.append("%s trung src_id: %s dong thua" % (t, r))
    n_core = n_raw = None
    # Kieu cot lech (vd date thanh text) da la loi o check_db; EXCEPT giua date va text se lam ca --check vang loi psql
    if t not in bad_type:
        rows = _psql(_pm_keys_sql(factory, as_of_date(db)), db)
        head = rows[0].split("|")
        n_core, n_raw = int(head[1]), int(head[2])
        only_core = [x[2:] for x in rows[1:] if x.startswith("a|")]
        only_raw = [x[2:] for x in rows[1:] if x.startswith("b|")]
        if n_core or n_raw:
            errs.append("%s lech phep tinh lai doc lap (src_id:equipment_id:equipment_code:date:plan_date:done:pm_type:"
                        "is_future:line_code:plan_code:pm_cycle:app_status:request_id:line_id): %d dong chi co o core%s; "
                        "%d dong "
                        "chi co o raw%s" % (t, n_core, " (%s)" % ", ".join(only_core) if only_core else "", n_raw,
                                            " (%s)" % ", ".join(only_raw) if only_raw else ""))
    # Bang noi mo coi (khong ra equipment_id) va may mo coi (co equipment_id, khong ra danh muc) tach rieng: cach sua
    # o MES khac nhau. src_id in kem de tra thang (raw DJVN 20/09: 390).
    r = _psql("SELECT count(*) FILTER (WHERE equipment_id IS NULL) || '|' "
              "|| count(*) FILTER (WHERE equipment_id IS NOT NULL AND equipment_code IS NULL) || '|' "
              "|| coalesce(string_agg(src_id::text, ',' ORDER BY src_id) FILTER (WHERE equipment_code IS NULL), '') || '|' "
              "|| count(*) FILTER (WHERE date IS NULL) || '|' || count(*) FILTER (WHERE done) || '|' "
              "|| count(*) FILTER (WHERE pm_schedule_id IS NULL) FROM %s.%s" % (SCHEMA, t), db)[0].split("|")
    no_me, no_eq, orphan_ids = int(r[0]), int(r[1]), r[2]
    date_null, n_done, no_sched = int(r[3]), int(r[4]), int(r[5])
    if no_me or no_eq:
        log.warning("  %s %d phieu khong ra may qua bang noi, %d phieu may khong co trong danh muc (src_id %s)",
                    t, no_me, no_eq, _few(orphan_ids.split(",")))
    # plan_date rac: raw co chuoi ma core ra NULL (core chi ep kieu khi dung dang va la ngay co that). So tren raw qua
    # cung bo loc lan dung.
    src, alias = FACT_SOURCE[t]
    bad_plan = _psql("SELECT {a}.pm_result_id || '=' || {a}.pm_plan_date FROM public.{s} {a} WHERE {f} AND "
                     "nullif(trim({a}.pm_plan_date), '') IS NOT NULL AND NOT ({a}.pm_plan_date ~ "
                     "'^[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}$' AND pg_input_is_valid({a}.pm_plan_date, 'date')) "
                     "ORDER BY {a}.pm_result_id".format(a=alias, s=lr._q(src), f=fact_filter(t, factory)), db)
    if bad_plan:
        log.warning("  %s %d phieu pm_plan_date sai dang -> plan_date NULL (%s)", t, len(bad_plan), _few(bad_plan))
    future = pm_dup = pm_same = None
    if t not in bad_type:
        future = int(_psql("SELECT count(*) FILTER (WHERE is_future) FROM %s.%s" % (SCHEMA, t), db)[0])
        if future:
            log.warning("  %s %d phieu co ngay lam SAU ngay anh chup (ke hoach, chua lam)", t, future)
    # pm_no trung: MES sinh hai phieu cho cung mot so (TMS 20/09: 50 so, trong do 25 cap giong het moi cot core).
    # Giu so raw -> chi dem: nhom trung so / dong thua, nhom giong het / dong thua.
    r = _psql("WITH g AS (SELECT count(*) AS n FROM {s}.{t} GROUP BY pm_no HAVING count(*) > 1), "
              "h AS (SELECT count(*) AS n FROM {s}.{t} GROUP BY pm_no, date, plan_date, is_future, done, app_status, "
              "maintenance_equipment_id, equipment_id, pm_schedule_id, request_id, state HAVING count(*) > 1) "
              "SELECT (SELECT count(*) FROM g) || '|' || (SELECT coalesce(sum(n - 1), 0) FROM g) || '|' "
              "|| (SELECT count(*) FROM h) || '|' || (SELECT coalesce(sum(n - 1), 0) FROM h)".format(s=SCHEMA, t=t),
              db)[0].split("|")
    pm_dup, pm_same = (int(r[0]), int(r[1])), (int(r[2]), int(r[3]))
    if pm_dup[0]:
        log.warning("  %s %d so phieu (pm_no) trung, %d dong thua; %d nhom giong het, %d dong thua (giu so raw)",
                    t, pm_dup[0], pm_dup[1], pm_same[0], pm_same[1])
    log.info("  %s: date NULL %d, done %d, khong ra lich %d", t, date_null, n_done, no_sched)
    if stats is not None:
        stats.update(pm_key_diff=(n_core, n_raw) if n_core is not None else None, pm_no_equipment=(no_me, no_eq), pm_date_null=date_null,
                     pm_done=n_done, pm_no_schedule=no_sched, pm_bad_plan_date=len(bad_plan), pm_future=future,
                     pm_no_dup=pm_dup, pm_same_dup=pm_same)
    return errs


def _wf_keys_sql(factory: str) -> str:
    """Tinh lai TUNG dong fact_line_workforce tu raw, DOC LAP voi core_97 va fact_filter / WF_FILTER / FACT_DATE: loc
    DELETED bang NOT IN trong CTE MATERIALIZED (truoc ::date), moc viet tay tren ngay da ep, so nguoi = so bo (line,
    ngay, nguoi) khac nhau qua SELECT DISTINCT (core: count(DISTINCT)), so dong dem rieng roi noi lai.
    Tester B27c vong 1: so ca line_code va shifts — shifts la chuoi tu do nen doi nguon (vd ma nguoi) van mang ten cot hop
    le; line_code sai thi cau hoi theo ma line tra nham. Ma line: danh muc lay MOT dong moi khoa bang DISTINCT ON (core:
    GROUP BY + min) — so dong/nguoi van dem tren raw nguoi truc KHONG noi danh muc, nen danh muc trung khoa lam core
    nhan dong thi lech o day. Ca: SELECT DISTINCT roi string_agg (core: string_agg DISTINCT).
    EXCEPT ALL hai chieu tren (line_id, line_code, date, headcount, src_rows, shifts): khoa trung cung ra dong thua."""
    d = go_live_date(factory)
    since = ("WHERE x.d IS NULL OR x.d >= DATE %s" % lr._lit(d)) if d else ""
    return (
        "WITH r AS MATERIALIZED (SELECT i_line_id AS l, i_line_code AS lf, i_work_date AS wd, i_hr_employee_id AS e, "
        "i_shift AS sh FROM public.t_md_daily_workforce_info WHERE i_state NOT IN ('DELETED')), "
        "x AS (SELECT r.l, r.lf, r.wd::date AS d, r.e, r.sh FROM r), "
        "w AS (SELECT x.l, x.lf, x.d, x.e, x.sh FROM x {since}), "
        "li AS (SELECT DISTINCT ON (line_id, i_factory_code) line_id AS lid, i_factory_code AS lfc, i_code AS lc "
        "FROM public.t_md_line ORDER BY line_id, i_factory_code, i_code), "
        "p AS (SELECT DISTINCT w.l, w.d, w.e FROM w WHERE w.e IS NOT NULL), "
        "hc AS (SELECT p.l, p.d, count(*) AS hc FROM p GROUP BY p.l, p.d), "
        "q AS (SELECT DISTINCT w.l, w.d, w.sh FROM w WHERE w.sh IS NOT NULL), "
        "sq AS (SELECT q.l, q.d, string_agg(q.sh, ',' ORDER BY q.sh) AS sh FROM q GROUP BY q.l, q.d), "
        "n AS (SELECT w.l, w.d, count(*) AS n FROM w GROUP BY w.l, w.d), "
        # ma line cua nhom = ma nho nhat cac dong raw noi duoc danh muc (moi dong noi toi da mot dong li)
        "lk AS (SELECT w.l, w.d, min(li.lc) AS lc FROM w LEFT JOIN li ON li.lid = w.l AND li.lfc = w.lf "
        "GROUP BY w.l, w.d), "
        "k AS (SELECT n.l, lk.lc, n.d, coalesce(hc.hc, 0) AS hc, n.n, sq.sh FROM n "
        "LEFT JOIN hc ON hc.l IS NOT DISTINCT FROM n.l AND hc.d IS NOT DISTINCT FROM n.d "
        "LEFT JOIN sq ON sq.l IS NOT DISTINCT FROM n.l AND sq.d IS NOT DISTINCT FROM n.d "
        "LEFT JOIN lk ON lk.l IS NOT DISTINCT FROM n.l AND lk.d IS NOT DISTINCT FROM n.d), "
        "c AS (SELECT line_id AS l, line_code AS lc, date AS d, headcount AS hc, src_rows AS n, shifts AS sh "
        "FROM {s}.{t}), "
        "a AS (SELECT * FROM c EXCEPT ALL SELECT * FROM k), b AS (SELECT * FROM k EXCEPT ALL SELECT * FROM c) "
        "SELECT 'n|' || (SELECT count(*) FROM a) || '|' || (SELECT count(*) FROM b) "
        "UNION ALL (SELECT 'a|' || concat_ws(':', {cols}) FROM a ORDER BY 1 LIMIT {n}) "
        "UNION ALL (SELECT 'b|' || concat_ws(':', {cols}) FROM b ORDER BY 1 LIMIT {n})"
        .format(since=since, s=SCHEMA, t=WF_TABLE, n=STOCK_KEY_SHOW, cols=_show_cols("l, lc, d, hc, n, sh")))


def _check_workforce(db: str, have: set, bad_type: set, stats, factory: str) -> list:
    """fact_line_workforce (B27c). Loi cua kho: khoa (line_id, date) trung, sum(src_rows) lech so dong raw qua cung
    fact_filter, lech phep tinh lai doc lap. Chi log: line khong ra ma (line_code NULL), va do phu cua nguoi truc tren
    san luong — THEO LUOT QUET va THEO SAN LUONG in rieng: raw 20/09 DJVN 26,12% luot quet nhung chi 2,95% san luong
    roi vao line x ngay co nguoi truc, noi "26% san luong co nguoi truc" la sai."""
    errs = []
    t = WF_TABLE
    # Kieu cot lech (vd src_rows thanh text) da la loi o check_db; sum(text) se lam ca --check vang loi psql
    sums = "'-' || '|' || '-'" if t in bad_type else "coalesce(sum(src_rows), 0) || '|' || coalesce(sum(headcount), 0)"
    r = _psql("SELECT count(*) || '|' || count(DISTINCT (line_id, date)) || '|' || %s || '|' "
              "|| count(*) FILTER (WHERE line_code IS NULL) FROM %s.%s" % (sums, SCHEMA, t), db)[0].split("|")
    n_rows, n_keys, n_src, n_head, no_code = int(r[0]), int(r[1]), r[2], r[3], int(r[4])
    if n_rows != n_keys:
        errs.append("%s trung (line_id, date): %d dong thua" % (t, n_rows - n_keys))
    src, alias = WF_SOURCE
    r = _psql("SELECT count(*) || '|' || count(*) FILTER (WHERE %s.i_hr_employee_id IS NULL) FROM public.%s %s WHERE %s"
              % (alias, lr._q(src), alias, fact_filter(t, factory)), db)[0].split("|")
    n_raw, n_emp_null = int(r[0]), int(r[1])
    log.info("  %s.%s %d dong (line x ngay), sum(src_rows) %s / public.%s %d dong qua bo loc, sum(headcount) %s",
             SCHEMA, t, n_rows, n_src, src, n_raw, n_head)
    # B27e: count(DISTINCT) bo qua nguoi NULL -> headcount thap di am tham, core lan phep doc lap cung bo nen khong lech.
    # Chi LOG (raw 20/09 ky vong 0/4.521 TMS, 0/1.699 DJVN); dong van tinh vao src_rows.
    (log.warning if n_emp_null else log.info)("  %s: %d / %d dong raw qua bo loc co i_hr_employee_id NULL (khong vao "
                                              "headcount)", t, n_emp_null, n_raw)
    if t not in bad_type and n_src != str(n_raw):
        errs.append("%s sum(src_rows) %s != %s %d dong theo dieu kien loc" % (t, n_src, src, n_raw))
    key_diff = None
    # Kieu cot lech da la loi o check_db; EXCEPT giua bigint va text se lam ca --check vang loi psql
    if t not in bad_type:
        rows = _psql(_wf_keys_sql(factory), db)
        head = rows[0].split("|")
        key_diff = (int(head[1]), int(head[2]))
        only_core = [x[2:] for x in rows[1:] if x.startswith("a|")]
        only_raw = [x[2:] for x in rows[1:] if x.startswith("b|")]
        if key_diff != (0, 0):
            errs.append("%s lech phep tinh lai doc lap (line_id:line_code:date:headcount:src_rows:shifts): %d dong chi co "
                        "o core%s; "
                        "%d dong chi co o raw%s" % (t, key_diff[0], " (%s)" % ", ".join(only_core) if only_core else "",
                                                    key_diff[1], " (%s)" % ", ".join(only_raw) if only_raw else ""))
    if no_code:
        log.warning("  %s %d dong line khong co trong danh muc (line_code NULL)", t, no_code)
    cover = qty_cover = None
    if "fact_production_scan" in have and not {t, "fact_production_scan"} & bad_type:
        r = _psql("SELECT count(*) || '|' || count(*) FILTER (WHERE w.line_id IS NOT NULL) || '|' "
                  "|| coalesce(sum(s.qty), 0) || '|' || coalesce(sum(s.qty) FILTER (WHERE w.line_id IS NOT NULL), 0) "
                  "FROM {s}.fact_production_scan s LEFT JOIN {s}.{t} w ON w.line_id = s.line_id AND w.date = s.date"
                  .format(s=SCHEMA, t=t), db)[0].split("|")
        cover, qty_cover = (int(r[1]), int(r[0])), (r[3], r[2])
        pct = 100.0 * cover[0] / cover[1] if cover[1] else 0.0
        q_all = decimal.Decimal(qty_cover[1])
        q_pct = float(100 * decimal.Decimal(qty_cover[0]) / q_all) if q_all else 0.0
        log.info("  %s do phu (noi line x ngay, KHONG theo ca): THEO LUOT QUET %d/%d (%.2f%%), THEO SAN LUONG sum(qty) "
                 "%s/%s (%.2f%%) — hai so khac nhau, khong duoc goi so luot quet la %% san luong co nguoi truc",
                 t, cover[0], cover[1], pct, qty_cover[0], qty_cover[1], q_pct)
    if stats is not None:
        stats.update(wf_rows=n_rows, wf_src_rows=(n_src, n_raw), wf_headcount=n_head, wf_key_diff=key_diff,
                     wf_line_code_null=no_code, wf_scan_cover=cover, wf_qty_cover=qty_cover,
                     wf_employee_null=(n_emp_null, n_raw))
    return errs


def _sw_keys_sql(factory: str) -> str:
    """Tinh lai TUNG dong fact_shift_workforce tu raw, DOC LAP voi core_97 va fact_filter / WF_FILTER /
    FACT_DATE: loc DELETED viet tay trong CTE MATERIALIZED (truoc ::date), moc go-live viet tay tren ngay
    da ep, ma danh muc lay bang DISTINCT ON (core: GROUP BY + min), nguoi noi thang t_hr_employee.
    EXCEPT ALL hai chieu tren CA CHIN cot: khoa trung, ten / ma nguoi sai, ca sai deu ra lech."""
    d = go_live_date(factory)
    since = ("WHERE x.d IS NULL OR x.d >= DATE %s" % lr._lit(d)) if d else ""
    return (
        "WITH r AS MATERIALIZED (SELECT i_factory_code AS f, i_line_id AS l, i_line_code AS lf, process_id AS pr, "
        "i_work_date AS wd, i_shift AS sh, i_hr_employee_id AS e, i_hr_employee_factory_code AS ef "
        "FROM public.t_md_daily_workforce_info WHERE i_state NOT IN ('DELETED')), "
        "x AS (SELECT r.f, r.l, r.lf, r.pr, r.wd::date AS d, r.sh, r.e, r.ef FROM r), "
        "w AS (SELECT x.f, x.l, x.lf, x.pr, x.d, x.sh, x.e, x.ef FROM x {since}), "
        "emp AS (SELECT DISTINCT ON (i_hr_employee_id, i_factory_code) i_hr_employee_id AS eid, "
        "i_factory_code AS ef, i_code AS wc, i_name AS wn FROM public.t_hr_employee "
        "ORDER BY i_hr_employee_id, i_factory_code, i_code, i_name), "
        "li AS (SELECT DISTINCT ON (line_id, i_factory_code) line_id AS lid, i_factory_code AS lfc, i_code AS lc "
        "FROM public.t_md_line ORDER BY line_id, i_factory_code, i_code), "
        "pc AS (SELECT DISTINCT ON (process_id, i_factory_code) process_id AS pid, i_factory_code AS pfc, i_code AS lc "
        "FROM public.t_md_process ORDER BY process_id, i_factory_code, i_code), "
        "k AS (SELECT w.f AS f, w.l AS l, li.lc AS lcode, w.pr AS pr, pc.lc AS pcode, w.d AS d, "
        "w.sh AS sh, emp.wc AS wc, emp.wn AS wn FROM w "
        "JOIN emp ON emp.eid = w.e AND emp.ef = w.ef "
        "LEFT JOIN li ON li.lid = w.l AND li.lfc = w.lf "
        "LEFT JOIN pc ON pc.pid = w.pr AND pc.pfc = w.f "
        "GROUP BY w.f, w.l, li.lc, w.pr, pc.lc, w.d, w.sh, emp.wc, emp.wn), "
        "c AS (SELECT factory AS f, line_id AS l, line_code AS lcode, process_id AS pr, process_code AS pcode, "
        "work_date AS d, shift_code AS sh, worker_code AS wc, worker_name AS wn FROM {s}.{t}), "
        "a AS (SELECT * FROM c EXCEPT ALL SELECT * FROM k), b AS (SELECT * FROM k EXCEPT ALL SELECT * FROM c) "
        "SELECT 'n|' || (SELECT count(*) FROM a) || '|' || (SELECT count(*) FROM b) "
        "UNION ALL (SELECT 'a|' || concat_ws(':', {cols}) FROM a ORDER BY 1 LIMIT {n}) "
        "UNION ALL (SELECT 'b|' || concat_ws(':', {cols}) FROM b ORDER BY 1 LIMIT {n})"
        .format(since=since, s=SCHEMA, t=SW_TABLE, n=STOCK_KEY_SHOW, cols=_show_cols("f, l, lcode, pr, pcode, d, sh, wc, wn")))


def _check_shift_workforce(db: str, have: set, bad_type: set, stats, factory: str) -> list:
    """fact_shift_workforce (KHOAN-412, GS E168/E169). Warehouse errors: duplicate key (factory_code,
    process_id, work_date, shift_code, worker_code); work_date rows before go-live (the table is in
    GO_LIVE_OWN because its date column is named work_date — the shared check on column `date` cannot
    see it, so it is counted here); mismatch with the independent recompute from raw (_sw_keys_sql,
    two-way EXCEPT ALL over every column). Person columns other than worker_code / worker_name never
    enter the table: check_db already checks forbidden_column for every core column."""
    errs = []
    t = SW_TABLE
    r = _psql("SELECT count(*) || '|' || count(DISTINCT (factory, process_id, work_date, shift_code, worker_code)) "
              "|| '|' || count(*) FILTER (WHERE line_code IS NULL) || '|' || count(*) FILTER (WHERE process_code IS NULL) "
              "FROM %s.%s" % (SCHEMA, t), db)[0].split("|")
    n_rows, n_keys, no_line, no_proc = int(r[0]), int(r[1]), int(r[2]), int(r[3])
    if n_rows != n_keys:
        errs.append("%s duplicate (factory_code, process_id, work_date, shift_code, worker_code): %d extra rows"
                    % (t, n_rows - n_keys))
    log.info("  %s.%s %d rows (process x work day x shift x person)", SCHEMA, t, n_rows)
    if no_line:
        log.warning("  %s %d rows whose line is not in the catalogue (line_code NULL)", t, no_line)
    if no_proc:
        log.warning("  %s %d rows whose process is not in the catalogue (process_code NULL)", t, no_proc)
    d = go_live_date(factory)
    if d and t not in bad_type:
        n_before = int(_psql("SELECT count(*) FROM %s.%s WHERE work_date < DATE '%s'" % (SCHEMA, t, d), db)[0])
        if n_before:
            errs.append("%s still has %d rows with work_date before go-live %s" % (t, n_before, d))
    key_diff = None
    if t not in bad_type:
        rows = _psql(_sw_keys_sql(factory), db)
        head = rows[0].split("|")
        key_diff = (int(head[1]), int(head[2]))
        only_core = [x[2:] for x in rows[1:] if x.startswith("a|")]
        only_raw = [x[2:] for x in rows[1:] if x.startswith("b|")]
        if key_diff != (0, 0):
            errs.append("%s differs from the independent recompute (factory_code:line_id:line_code:process_id:"
                        "process_code:work_date:shift_code:worker_code:worker_name): %d rows only in core%s; "
                        "%d rows only in raw%s" % (t, key_diff[0],
                                                    " (%s)" % ", ".join(only_core) if only_core else "",
                                                    key_diff[1], " (%s)" % ", ".join(only_raw) if only_raw else ""))
    if stats is not None:
        stats.update(sw_rows=n_rows, sw_key_diff=key_diff, sw_line_code_null=no_line,
                     sw_process_code_null=no_proc)
    return errs


def _sv_scan_raw_sql(factory: str) -> str:
    """Dem luot scan cua lan xac nhan tu raw, DOC LAP voi core_96 va SV_FILTER / FACT_DATE / fact_filter: dong xoa
    viet bang IN tren CTE MATERIALIZED, moc go-live viet tay. Mot dong: (scan co noi dung cua lan xac nhan song, scan
    mo coi — khong ra lan xac nhan nao, scan cua lan xac nhan da xoa, scan rong ca hai cot cua lan xac nhan song).
    "Co noi dung" = serial_label_no hoac scan_time khac NULL: core chi thay duoc hai cot nay, dong scan rong ca hai thi
    core khong phan biet duoc voi lan xac nhan khong scan -> dem rieng de log."""
    d = go_live_date(factory)
    since = (" AND (j.d IS NULL OR j.d >= DATE %s)" % lr._lit(d)) if d else ""
    return (
        "WITH v AS MATERIALIZED (SELECT serial_label_verification_id AS id, i_factory_code AS f, i_state AS st, "
        "i_dte_log_i AS ts FROM public.t_serial_label_verification), "
        "j AS (SELECT (s.serial_label_no IS NOT NULL OR s.scan_time IS NOT NULL) AS has_txt, v.id IS NULL AS orphan, "
        "coalesce(v.st IN ('DELETED', 'DELETE'), false) AS dead, (v.ts + interval '7 hours')::date AS d "
        "FROM public.t_serial_label_verification_scan s LEFT JOIN v ON v.id = s.serial_label_verification_id "
        "AND v.f = s.i_factory_code) "
        "SELECT count(*) FILTER (WHERE NOT j.orphan AND NOT j.dead AND j.has_txt{since}) || '|' || "
        "count(*) FILTER (WHERE j.orphan) || '|' || count(*) FILTER (WHERE j.dead) || '|' || "
        "count(*) FILTER (WHERE NOT j.orphan AND NOT j.dead AND NOT j.has_txt{since}) FROM j".format(since=since))


def _check_serial_verif(db: str, bad_type: set, stats, factory: str) -> list:
    """fact_serial_verification (B10b-0c). So dong voi raw qua fact_filter da kiem o _check_facts. Loi cua kho: src_id
    trung (bang con scan / construction nhan dong — raw khong giu PK thi LEFT JOIN 1-0..1 co the thanh 1-n), so dong
    core co scan lech phep dem doc lap tu raw (noi scan sai khoa). Chi log: phan bo state (HIDDEN / gia tri la van giu),
    dong khong scan / khong construction (luat H16: khong phai vat tu nao cung scan), scan mo coi, scan cua dong da
    xoa, scan rong ca hai cot, cot *_factory_code khac nha may cua dong."""
    errs = []
    t = SV_TABLE
    r = _psql("SELECT count(*) || '|' || count(DISTINCT src_id) || '|' "
              "|| count(*) FILTER (WHERE scanned_no IS NOT NULL OR scan_time IS NOT NULL) || '|' "
              "|| count(*) FILTER (WHERE construction_type IS NOT NULL) FROM %s.%s" % (SCHEMA, t), db)[0].split("|")
    n_rows, n_ids, n_scan, n_cons = (int(x) for x in r)
    if n_rows != n_ids:
        errs.append("%s trung src_id: %d dong thua" % (t, n_rows - n_ids))
    raw = [int(x) for x in _psql(_sv_scan_raw_sql(factory), db)[0].split("|")]
    raw_scan, orphan, dead, empty = raw
    if n_scan != raw_scan:
        errs.append("%s %d dong co scan != %d luot scan co noi dung cua lan xac nhan song (dem doc lap tu raw)"
                    % (t, n_scan, raw_scan))
    states = dict(x.split("|", 1) for x in _psql(
        "SELECT coalesce(state, '<NULL>') || '|' || count(*) FROM %s.%s GROUP BY state" % (SCHEMA, t), db))
    states = {k: int(v) for k, v in states.items()}
    odd = {k: v for k, v in states.items() if k not in ("RUNNING", "HIDDEN")}
    log.info("  %s %d dong (state %s), co scan %d / raw %d, co construction %d", t, n_rows,
             ", ".join("%s %d" % kv for kv in sorted(states.items())) or "-", n_scan, raw_scan, n_cons)
    if odd:
        log.warning("  %s %d dong state khac RUNNING/HIDDEN van giu: %s", t, sum(odd.values()),
                    ", ".join("%s %d" % kv for kv in sorted(odd.items())))
    if orphan or dead or empty:
        log.warning("  t_serial_label_verification_scan: %d dong mo coi (khong ra lan xac nhan), %d dong cua lan xac "
                    "nhan da xoa, %d dong rong ca serial_label_no lan scan_time (core coi nhu khong scan)",
                    orphan, dead, empty)
    src, alias = FACT_SOURCE[t]
    r = _psql("SELECT %s FROM public.%s %s WHERE %s" % (
        ", ".join("count(*) FILTER (WHERE {a}.{c} IS DISTINCT FROM {a}.i_factory_code AND {a}.{c} IS NOT NULL)"
                  .format(a=alias, c=c) for c in SV_FC_COLS), lr._q(src), alias, fact_filter(t, factory)),
              db)[0].split("|")
    fc_diff = {c: int(n) for c, n in zip(SV_FC_COLS, r) if int(n)}
    if fc_diff:
        log.warning("  %s cot nha may khac i_factory_code cua dong (khong vao core, cot noi co the tro nha may khac): %s",
                    t, ", ".join("%s %d" % kv for kv in sorted(fc_diff.items())))
    if stats is not None:
        stats.update(sv_rows=n_rows, sv_scan=(n_scan, raw_scan), sv_construction=n_cons, sv_state=states,
                     sv_scan_orphan=orphan, sv_scan_dead=dead, sv_scan_empty=empty, sv_fc_diff=fc_diff)
    return errs


def _facts_daily_sums_sql(t: str) -> str:
    """B08: tinh lai TUNG dong bang gop `t` tu fact goc o MUC KHOA DAY DU (nha may + moi cot khoa cua FACTS_DAILY, vd
    ngay + ca + line + model) — viet lai tu FACTS_DAILY, KHONG doc core_98. So tong theo thang (vong 1) de lot bang gop
    dat so sang ngay / ca / line khac trong cung thang (tester B08). EXCEPT ALL hai chieu tren so lam tron FACTS_ROUND:
    NULL bang nhau trong EXCEPT -> nhom khoa NULL phai co mat o ca hai ben; dong trung khoa ra dong thua."""
    src, _dcol, keys, _split, metrics = FACTS_DAILY[t]
    kq = ", ".join(("factory",) + tuple(lr._q(k) for k in keys))
    got = ", ".join("round(%s::numeric, %d) AS x%d" % (lr._q(c), FACTS_ROUND, i) for i, c in enumerate(metrics))
    want = ", ".join("round((%s)::numeric, %d) AS x%d" % (e, FACTS_ROUND, i) for i, e in enumerate(metrics.values()))
    cols = _show_cols(", ".join(("factory",) + tuple(keys) + tuple("x%d" % i for i in range(len(metrics)))))
    return ("WITH c AS (SELECT {kq}, {got} FROM {s}.{t}), "
            "r AS (SELECT {kq}, {want} FROM {s}.{src} GROUP BY {kq}), "
            "a AS (SELECT * FROM c EXCEPT ALL SELECT * FROM r), b AS (SELECT * FROM r EXCEPT ALL SELECT * FROM c) "
            "SELECT 'n|' || (SELECT count(*) FROM a) || '|' || (SELECT count(*) FROM b) "
            "UNION ALL (SELECT 'a|' || concat_ws(':', {cols}) FROM a ORDER BY 1 LIMIT {n}) "
            "UNION ALL (SELECT 'b|' || concat_ws(':', {cols}) FROM b ORDER BY 1 LIMIT {n})"
            .format(kq=kq, got=got, want=want, s=SCHEMA, t=t, src=src, cols=cols, n=STOCK_KEY_SHOW))


def _facts_oee_sums_sql() -> str:
    """B08: tinh lai TUNG dong facts_daily_line_oee (nha may, line_id, date) tu TUNG nguon viet lai tai day, moi nguon gom
    rieng roi moi ghep: phut lich = fact_line_work_minutes (process cuoi — lay lich moi process se lech; NULL khi line x
    ngay khong co lich), dung = fact_loss_time scope production + is_valid + productivity 'Y', san luong =
    fact_production_scan, loi = fact_defect product MANUAL, co lich = dem ca sua / bool_or tren fact_line_work_minutes.
    So theo line x ngay (vong 1 chi so tong thang -> san luong doi giua hai ngay cung thang lot, tester B08). Tu so
    dung / quet / loi: 0 khi nguon khong co dong (bang gop coalesce 0); phut lich va co lich giu NULL.
    B08b: tu so OP tinh khac duong core_98 (core_98 nhan TUNG luot quet roi cong): cong qty theo (line, ngay, lenh) truoc
    roi moi nhan tact, lenh lay tu fact_production_order da gom theo (nha may, po_id) -> trung po_id khong nhan dong o
    phep tinh lai, nen bang gop nhan dong se lech. Luot khong noi duoc lenh (po_id NULL, PO ngoai kho, nha may khac) hay
    tact NULL / <= 0 / NaN / Infinity -> no_tact_qty."""
    lw, lo, sc, df, po = ("%s.%s" % (SCHEMA, x) for x in (LINE_MIN_TABLE, LOSS_TABLE, "fact_production_scan",
                                                           DEFECT_TABLE, "fact_production_order"))
    r = ("SELECT factory, line_id, min(line_code) AS lc, date, sum(minutes) AS w, NULL::numeric AS l, NULL::numeric AS o, "
         "NULL::numeric AS q, count(*) FILTER (WHERE fixed_segments > 0) AS f, bool_or(overlap) AS ov, "
         "bool_or(night_scan_no_calendar) AS ni, NULL::numeric AS i, NULL::numeric AS nt FROM {lw} "
         "GROUP BY factory, line_id, date "
         "UNION ALL SELECT factory, line_id, min(line_code), date, NULL, sum(minutes), NULL, NULL, NULL, NULL, NULL, NULL, "
         "NULL FROM {lo} WHERE scope = 'production' AND is_valid IS TRUE AND productivity = 'Y' "
         "GROUP BY factory, line_id, date "
         "UNION ALL SELECT factory, line_id, min(line_code), date, NULL, NULL, sum(qty), NULL, NULL, NULL, NULL, NULL, NULL "
         "FROM {sc} GROUP BY factory, line_id, date "
         "UNION ALL SELECT factory, line_id, min(line_code), date, NULL, NULL, NULL, sum(qty), NULL, NULL, NULL, NULL, NULL "
         "FROM {df} WHERE level = 'product' AND input_type = 'MANUAL' GROUP BY factory, line_id, date "
         "UNION ALL SELECT factory, line_id, min(lc), date, NULL, NULL, NULL, NULL, NULL, NULL, NULL, "
         "sum(CASE WHEN t > 0 AND t < 'Infinity' THEN sq * t::numeric END), "
         "sum(CASE WHEN t > 0 AND t < 'Infinity' THEN NULL ELSE sq END) "
         "FROM (SELECT p.factory, p.line_id, p.lc, p.date, p.sq, k.t FROM (SELECT factory, line_id, min(line_code) AS lc, "
         "date, po_id, po_factory_code, sum(qty) AS sq FROM {sc} GROUP BY factory, line_id, date, po_id, po_factory_code) p "
         "LEFT JOIN (SELECT factory, po_id, min(tact_sec) AS t FROM {po} GROUP BY factory, po_id) k "
         "ON k.po_id = p.po_id AND k.factory = p.po_factory_code) x GROUP BY factory, line_id, date"
         ).format(lw=lw, lo=lo, sc=sc, df=df, po=po)
    rd = FACTS_ROUND
    agg = ("min(lc), round(sum(w), {rd}), round(coalesce(sum(l), 0), {rd}), round(coalesce(sum(o), 0), {rd}), "
           "round(coalesce(sum(q), 0), {rd}), sum(f), bool_or(ov), bool_or(ni), round(coalesce(sum(i), 0) / 60, {rd}), "
           "round(coalesce(sum(nt), 0), {rd})").format(rd=rd)
    got = ("line_code, round(work_minutes, {rd}), round(line_loss_minutes, {rd}), round(out_qty, {rd}), "
           "round(defect_qty_manual, {rd}), fixed_shifts, overlap, night_scan_no_calendar, round(ideal_minutes, {rd}), "
           "round(no_tact_qty, {rd})").format(rd=rd)
    names = "factory, line_id, date, lc, w, l, o, q, f, ov, ni, i, nt"
    cols = _show_cols(names)
    return (
        "WITH c ({names}) AS (SELECT factory, line_id, date, {got} FROM {s}.{t}), "
        "r ({names}) AS (SELECT factory, line_id, date, {agg} FROM ({r}) u GROUP BY factory, line_id, date), "
        "a AS (SELECT * FROM c EXCEPT ALL SELECT * FROM r), b AS (SELECT * FROM r EXCEPT ALL SELECT * FROM c) "
        "SELECT 'n|' || (SELECT count(*) FROM a) || '|' || (SELECT count(*) FROM b) "
        "UNION ALL (SELECT 'a|' || concat_ws(':', {cols}) FROM a ORDER BY 1 LIMIT {n}) "
        "UNION ALL (SELECT 'b|' || concat_ws(':', {cols}) FROM b ORDER BY 1 LIMIT {n})"
        .format(names=names, got=got, s=SCHEMA, t=FACTS_OEE_TABLE, agg=agg, r=r, cols=cols, n=STOCK_KEY_SHOW))


def _diff_rows(rows: list) -> tuple:
    """(so dong chi o bang gop, so dong chi o phep tinh lai, vd bang gop, vd tinh lai) tu ket qua dang n|a|b."""
    head = rows[0].split("|")
    return (int(head[1]), int(head[2]), [x[2:] for x in rows[1:] if x.startswith("a|")],
            [x[2:] for x in rows[1:] if x.startswith("b|")])


def _check_facts_daily(db: str, have: set, bad_type: set, stats, factory: str) -> list:
    """B08: bang gop theo ngay (core_98). Loi cua kho: cot la (ngoai khoa + cot so — vd luu ty le); khoa trung; tung
    dong lech phep tinh lai tu fact goc o muc khoa day du (bo nhom khoa NULL, JOIN nhan dong, loc them, doi ngay / ca /
    line trong cung thang deu ra lech — tester B08); OEE line x ngay: lech tung nguon theo (line, ngay) (lay lich moi process thay process cuoi -> lech), line x ngay KHONG co lich ma
    work_minutes khac NULL (vd 0), co lich ma NULL, hoac line x ngay co lich khong co dong."""
    errs = []
    present = [t for t in FACTS_DAILY_TABLES if t in have]
    if not present:
        return errs
    cols = {}
    for row in _psql("SELECT table_name || '|' || column_name FROM information_schema.columns WHERE table_schema = %s "
                     "AND table_name IN (%s)" % (lr._lit(SCHEMA), _lits(present)), db):
        t, c = row.split("|", 1)
        cols.setdefault(t, set()).add(c)
    info = {}
    for t in present:
        if t == FACTS_OEE_TABLE:
            keys, want = FACTS_OEE_KEYS, set(("factory",) + FACTS_OEE_KEYS + FACTS_OEE_COLS)
        else:
            src, _d, keys, _split, metrics = FACTS_DAILY[t]
            want = set(("factory",) + keys) | set(metrics)
        odd, miss = sorted(cols.get(t, set()) - want), sorted(want - cols.get(t, set()))
        if odd:
            errs.append("%s co cot ngoai khoa + tu/mau cong duoc: %s (khong luu ty le / cot la)" % (t, ", ".join(odd)))
        if miss:
            errs.append("%s thieu cot %s" % (t, ", ".join(miss)))
        if odd or miss or t in bad_type:
            continue
        r = _psql("SELECT count(*) || '|' || coalesce((SELECT sum(n - 1) FROM (SELECT count(*) AS n FROM {s}.{t} "
                  "GROUP BY {k} HAVING count(*) > 1) x), 0) FROM {s}.{t}"
                  .format(s=SCHEMA, t=t, k=", ".join(lr._q(k) for k in keys)), db)[0].split("|")
        n_rows, n_dup = int(r[0]), int(r[1])
        if n_dup:
            errs.append("%s trung khoa (%s): %d dong thua" % (t, ", ".join(keys), n_dup))
        # Fact goc thieu / sai kieu cot (vd qty thanh text) da la loi o check_db; sum() tren cot sai kieu se lam ca
        # --check vang loi psql
        srcs = ({LINE_MIN_TABLE, LOSS_TABLE, "fact_production_scan", DEFECT_TABLE, "fact_production_order"}
                if t == FACTS_OEE_TABLE
                else {FACTS_DAILY[t][0]})
        if srcs - have or srcs & bad_type:
            continue
        if t == FACTS_OEE_TABLE:
            diff = _diff_rows(_psql(_facts_oee_sums_sql(), db))
            what = ("nha may:line_id:date:line_code:work_minutes:line_loss_minutes:out_qty:defect_qty_manual:"
                    "fixed_shifts:overlap:night_scan_no_calendar:ideal_minutes:no_tact_qty")
            # Line x ngay: co lich <-> work_minutes khac NULL, va phut = tong lich process cuoi cua line x ngay do
            r = _psql("WITH k AS (SELECT line_id, date, round(sum(minutes), {rd}) AS w FROM {s}.{lw} GROUP BY 1, 2) "
                      "SELECT count(*) FILTER (WHERE k.line_id IS NULL AND c.work_minutes IS NOT NULL) || '|' "
                      "|| count(*) FILTER (WHERE k.line_id IS NOT NULL AND c.work_minutes IS NULL) || '|' "
                      "|| count(*) FILTER (WHERE k.line_id IS NOT NULL AND round(c.work_minutes, {rd}) <> k.w) || '|' "
                      "|| (SELECT count(*) FROM k LEFT JOIN {s}.{t} x ON x.line_id = k.line_id AND x.date = k.date "
                      "WHERE x.date IS NULL) || '|' || count(*) FILTER (WHERE c.work_minutes IS NULL) "
                      "FROM {s}.{t} c LEFT JOIN k ON k.line_id = c.line_id AND k.date = c.date"
                      .format(s=SCHEMA, t=t, lw=LINE_MIN_TABLE, rd=FACTS_ROUND), db)[0].split("|")
            no_cal_val, cal_null, cal_diff, cal_miss, no_cal = (int(x) for x in r)
            if no_cal_val:
                errs.append("%s %d line x ngay KHONG co lich ma work_minutes khac NULL (khong lich phai NULL, khong "
                            "phai 0)" % (t, no_cal_val))
            if cal_null or cal_diff or cal_miss:
                errs.append("%s lech lich process cuoi (fact_line_work_minutes) theo line x ngay: co lich ma NULL %d, "
                            "phut khac %d, line x ngay co lich khong co dong %d" % (t, cal_null, cal_diff, cal_miss))
            info[t] = (n_rows, diff[:2], no_cal)
        else:
            diff = _diff_rows(_psql(_facts_daily_sums_sql(t), db))
            what = ":".join(["nha may"] + list(FACTS_DAILY[t][2]) + list(FACTS_DAILY[t][4]))
            info[t] = (n_rows, diff[:2])
        if diff[:2] != (0, 0):
            errs.append("%s lech tong fact goc o muc khoa day du (%s): %d dong chi o bang gop%s; %d dong chi o fact "
                        "goc%s" % (t, what, diff[0], " (%s)" % ", ".join(diff[2]) if diff[2] else "", diff[1],
                                   " (%s)" % ", ".join(diff[3]) if diff[3] else ""))
    for t, v in info.items():
        log.info("  %s.%s %d dong%s", SCHEMA, t, v[0], ", line x ngay khong co lich (work_minutes NULL): %d" % v[2]
                 if len(v) > 2 else "")
    if stats is not None:
        stats["facts_daily"] = info
    return errs


# --check fact_quality_claim, cot chu (B05c vong 3): KHONG co regex so may / email rieng (regex rieng lech clean_text ->
# SAI oan / mu), cung khong kiem idempotent tren o core (o bi cat 200 ky tu co the de duoi so trong nhu so may moi).
# Phep kiem chat: moi o chu core = clean_text(o raw cung (source, src_id)). Ten cot raw -> ten cot core (viet tay, doc
# lap voi core_93); cot khong co trong bang doi ten giu nguyen ten.
_CLAIM_TEXT_RENAME = {
    "i_what": "what", "i_when": "when", "i_where": "where", "i_who": "who", "i_why": "why", "i_how": "how",
    "i_how_many": "how_many", "i_detail": "detail", "i_remark": "remark", "answer_one": "answer_1",
    "answer_two": "answer_2", "answer_three": "answer_3", "answer_four": "answer_4", "answer_five": "answer_5",
    "answer_six": "answer_6", "answer_seven": "answer_7",
}
# O ngay "chua nhap" = rong hoac CHI co khoang trang (dau cach, tab, xuong dong, NBSP, U+3000 — btrim() mac dinh chi
# bo dau cach). Viet bang btrim(x, <ky tu>) (core_93 dung regexp_replace + nullif) de hai ben khong chung mot bieu thuc.
CLAIM_BLANK_CHARS = r"E' \t\n\r\x0b\f\u00a0\u3000'"
# Ba nhanh raw viet TAY cho --check, DOC LAP voi claim_filter / CLAIM_SOURCE / core_93: (source, bang, cot khoa, chuoi
# ngay khieu nai, ngay mo phieu, han, ngay dong, so luong, vat tu (id, nha may), doi tac (id, nha may), linh kien loi
# (id, nha may — B40c2, chi iqc; nguon khac NULL), status, claim_status, cac cot chu tu go). "Rong thi lay cot sau"
# viet bang CASE (core_93 dung coalesce/nullif).
_CLAIM_RAW = (
    ("iqc", "t_iqc_defect_report", "iqc_defect_report_id",
     "CASE WHEN open_claim_date IS NULL OR btrim(open_claim_date, %s) = '' THEN checking_date ELSE open_claim_date END"
     % CLAIM_BLANK_CHARS,
     "open_claim_date", "due_date", "NULL::text", "ng_qty", "material_id", "material_factory_code", "supplier_id",
     "supplier_factory_code", "part_id", "part_factory_code", "NULL::text", "NULL::text",
     ("i_detail", "root_cause", "root_cause_non_detection", "preventive_action", "preventive_action_non_detection",
      "remark", "answer_one", "answer_two", "answer_three", "answer_four", "answer_five", "answer_six", "answer_seven")),
    ("pqc", "t_pqc_defect", "i_pqc_defect_id", "i_defect_date", "i_open_claim_date", "i_due_date", "NULL::text",
     "i_defect_qty", "i_material_defect_id", "i_material_defect_factory_code", "i_supplier_id", "i_supplier_factory_code",
     "NULL::bigint", "NULL::text", "NULL::text", "NULL::text",
     ("i_what", "i_when", "i_where", "i_who", "i_why", "i_how", "i_how_many", "i_detail", "root_cause",
      "root_cause_non_detection", "preventive_action", "preventive_action_non_detection", "i_remark")),
    ("market", "t_market_defect", "market_defect_id", "open_claim_date", "open_claim_date", "due_date",
     "CASE WHEN completion_date IS NULL OR btrim(completion_date, %s) = '' THEN processing_date ELSE completion_date END"
     % CLAIM_BLANK_CHARS,
     "ng_qty", "material_master_id", "material_factory_code", "partner_code_id", "partner_factory_code", "NULL::bigint",
     "NULL::text", "status", "claim_status",
     ("i_what", "i_when", "i_where", "i_who", "i_why", "i_how", "i_how_many", "content", "root_cause",
      "root_cause_non_detection", "preventive_action", "preventive_action_non_detection", "remark")),
)


def _claim_live(table: str, factory: str) -> str:
    # NOT IN (khong phai `<>` nhu claim_filter): hai cach viet, cung nghia voi i_state NOT NULL trong DDL raw
    return "FROM public.%s WHERE i_state NOT IN ('DELETED') AND i_factory_code = %s" % (lr._q(table), lr._lit(factory))


def _claim_date_ok(v: str) -> str:
    # SIMILAR TO (core_93 dung ~) + pg_input_is_valid: dung dang va la ngay co that
    return ("(btrim(%s) SIMILAR TO '[0-9]{4}-[0-9]{2}-[0-9]{2}' AND pg_input_is_valid(btrim(%s), 'date'))" % (v, v))


def _claim_keys_sql(factory: str) -> str:
    """Tinh lai TUNG phieu fact_quality_claim tu raw, DOC LAP voi core_93 va claim_filter / CLAIM_SOURCE: ba nhanh viet
    tay (_CLAIM_RAW), loc DELETED + nha may trong CTE MATERIALIZED (truoc moi ep kieu), ngay bang SIMILAR TO, co moc
    viet tay tu go_live_date. EXCEPT ALL hai chieu tren (source, src_id, date, ng_qty, material_code, partner_code,
    status, claim_status, claim_before_go_live, partner_id — B40c, id doi tac noi duoc; part_id — B40c2, id linh kien
    loi noi duoc, dich canh khieu_nai iqc): bang nho (vai chuc dong) nen EXCEPT la du."""
    d = go_live_date(factory)
    gl = ("CASE WHEN x.d IS NULL THEN false ELSE x.d < DATE %s END" % lr._lit(d)) if d else "false"
    r = " UNION ALL ".join(
        "SELECT %s::text AS s, %s AS id, %s AS ds, %s AS q, %s AS mid, %s AS mf, %s AS pid, %s AS pf, %s AS kid, "
        "%s AS kf, %s AS st, %s AS cs %s" % (lr._lit(s), key, ds, q, mid, mf, pid, pf, kid, kf, st, cs,
                                             _claim_live(tbl, factory))
        for s, tbl, key, ds, _cd, _dd, _cl, q, mid, mf, pid, pf, kid, kf, st, cs, _tx in _CLAIM_RAW)
    return (
        "WITH r AS MATERIALIZED (" + r + "), "
        "x AS (SELECT r.s, r.id, CASE WHEN " + _claim_date_ok("r.ds") + " THEN btrim(r.ds)::date END AS d, "
        "r.q::numeric AS q, r.mid, r.mf, r.pid, r.pf, r.kid, r.kf, r.st, r.cs FROM r), "
        "mm AS (SELECT i_material_master_id AS mid, i_factory_code AS mf, i_code AS mc FROM public.t_md_material_master), "
        "pt AS (SELECT i_partner_code_id AS pid, i_factory_code AS pf, i_code AS pc FROM public.t_partner_code), "
        "k AS (SELECT x.s, x.id, x.d, x.q, mm.mc, pt.pc, x.st, x.cs, {gl} AS gl, pt.pid AS pa, mk.mid AS pk FROM x "
        "LEFT JOIN mm ON mm.mid = x.mid AND mm.mf = x.mf LEFT JOIN pt ON pt.pid = x.pid AND pt.pf = x.pf "
        "LEFT JOIN mm mk ON mk.mid = x.kid AND mk.mf = x.kf), "
        "c AS (SELECT source AS s, src_id AS id, date AS d, ng_qty AS q, material_code AS mc, partner_code AS pc, "
        "status AS st, claim_status AS cs, claim_before_go_live AS gl, partner_id AS pa, part_id AS pk FROM {s}.{t}), "
        "a AS (SELECT * FROM c EXCEPT ALL SELECT * FROM k), b AS (SELECT * FROM k EXCEPT ALL SELECT * FROM c) "
        "SELECT 'n|' || (SELECT count(*) FROM a) || '|' || (SELECT count(*) FROM b) "
        "UNION ALL (SELECT 'a|' || concat_ws(':', {cols}) FROM a ORDER BY 1 LIMIT {n}) "
        "UNION ALL (SELECT 'b|' || concat_ws(':', {cols}) FROM b ORDER BY 1 LIMIT {n})"
        .format(gl=gl, s=SCHEMA, t=CLAIM_TABLE, n=STOCK_KEY_SHOW,
                cols=_show_cols("s, id, d, q, mc, pc, st, cs, gl, pa, pk")))


def _check_claim(db: str, bad_type: set, stats, factory: str) -> list:
    """fact_quality_claim (B03o). Loi cua kho: (source, src_id) trung, so phieu theo source lech raw, lech phep tinh lai
    doc lap, co claim_before_go_live sai luat C, thieu cot chu, o chu khac clean_text(o raw cung (source, src_id)) hoac
    dai qua CLAIM_TEXT_MAX (quen clean_text / sua tay). Chi log (so MES): ngay sai dang (ra NULL), o chu raw bi cat,
    claim_no trung, ng_qty theo source (KHONG co tong chung: ba don vi dem khac nhau)."""
    errs = []
    t = CLAIM_TABLE
    r = _psql("SELECT count(*) - count(DISTINCT (source, src_id)) FROM %s.%s" % (SCHEMA, t), db)[0]
    if int(r):
        errs.append("%s trung (source, src_id): %s dong thua" % (t, r))
    # So phieu theo source: raw dem bang SQL viet tay, khong qua claim_filter
    core, raw = {}, {}
    for row in _psql("SELECT coalesce(source, '<NULL>') || '|' || count(*) FROM %s.%s GROUP BY source" % (SCHEMA, t), db):
        s, n = row.split("|")
        core[s] = int(n)
    for row in _psql(" UNION ALL ".join("SELECT %s || '|' || count(*) %s" % (lr._lit(x[0]), _claim_live(x[1], factory))
                                        for x in _CLAIM_RAW), db):
        s, n = row.split("|")
        raw[s] = int(n)
    bad = ["%s core %d != raw %d" % (s, core.get(s, 0), raw.get(s, 0))
           for s in sorted(set(core) | set(raw)) if core.get(s, 0) != raw.get(s, 0)]
    if bad:
        errs.append("%s so phieu theo source lech raw (bo DELETED, dung nha may): %s" % (t, "; ".join(bad)))
    log.info("  %s.%s theo source (core/raw): %s", SCHEMA, t,
             ", ".join("%s %d/%d" % (s, core.get(s, 0), raw.get(s, 0)) for s in sorted(set(core) | set(raw))) or "0")
    key_diff = flag_bad = n_before = ng = None
    # Kieu cot lech (vd date thanh text) da la loi o check_db; EXCEPT / so ngay voi text se lam ca --check vang loi psql
    if t not in bad_type:
        rows = _psql(_claim_keys_sql(factory), db)
        head = rows[0].split("|")
        key_diff = (int(head[1]), int(head[2]))
        only_core = [x[2:] for x in rows[1:] if x.startswith("a|")]
        only_raw = [x[2:] for x in rows[1:] if x.startswith("b|")]
        if key_diff != (0, 0):
            errs.append("%s lech phep tinh lai doc lap (source:src_id:date:ng_qty:material_code:partner_code:status:"
                        "claim_status:claim_before_go_live:partner_id:part_id): %d dong chi co o core%s; %d dong chi co o raw%s"
                        % (t, key_diff[0], " (%s)" % ", ".join(only_core) if only_core else "", key_diff[1],
                           " (%s)" % ", ".join(only_raw) if only_raw else ""))
        # Co tren chinh core: luat C = giu dong, co = ngay khieu nai < moc (date NULL -> false); khong co moc -> false
        d = go_live_date(factory)
        want = "coalesce(date < DATE %s, false)" % lr._lit(d) if d else "false"
        r = _psql("SELECT count(*) FILTER (WHERE claim_before_go_live IS DISTINCT FROM %s) || '|' "
                  "|| count(*) FILTER (WHERE claim_before_go_live) FROM %s.%s" % (want, SCHEMA, t), db)[0].split("|")
        flag_bad, n_before = int(r[0]), int(r[1])
        if flag_bad:
            errs.append("%s %d dong claim_before_go_live sai (phai = %s)" % (t, flag_bad, want))
        if d:
            # Ngoai le tuong minh cua luat moc (GO_LIVE_OWN): KHONG cat, dong truoc moc van o day va duoc dem
            log.info("  %s KHONG cat theo moc go-live %s (chu san pham 25/09, phuong an C): giu %d phieu ngay khieu nai "
                     "truoc moc, gan co claim_before_go_live", t, d, n_before)
        ng = {}
        for row in _psql("SELECT source || '|' || coalesce(sum(ng_qty)::text, '<NULL>') || '|' "
                         "|| count(*) FILTER (WHERE date IS NULL) FROM %s.%s GROUP BY source ORDER BY source"
                         % (SCHEMA, t), db):
            s, q, nd = row.split("|")
            ng[s] = (q, int(nd))
        # Theo source, KHONG co dong tong: ng_qty cua iqc la vat tu, pqc la loi san xuat, market la hang khach tra
        log.info("  %s sum(ng_qty) / date NULL theo source (khong cong giua source): %s", t,
                 ", ".join("%s %s / %d" % (s, v[0], v[1]) for s, v in sorted(ng.items())) or "-")
    # Cot chu: thieu cot la SAI; khac clean_text(raw) hoac dai qua nguong la quen clean_text / sua tay o chu
    have_cols = set(_psql("SELECT column_name FROM information_schema.columns WHERE table_schema = %s "
                          "AND table_name = %s" % (lr._lit(SCHEMA), lr._lit(t)), db))
    miss = [c for c in CLAIM_TEXT_COLS if c not in have_cols]
    if miss:
        errs.append("%s thieu cot chu: %s" % (t, ", ".join(miss)))
    text_bad = {}
    present = [c for c in CLAIM_TEXT_COLS if c in have_cols]
    if present:
        # Phep kiem chat (B05c vong 3): noi core voi raw theo (source, src_id) qua ba nhanh viet tay (_CLAIM_RAW), moi
        # o chu core phai DUNG bang clean_text(o raw tuong ung); cot source khong co -> raw NULL, core phai NULL
        branches = []
        for s, tbl, key, *_mid, tx in _CLAIM_RAW:
            have_raw = {_CLAIM_TEXT_RENAME.get(c, c): c for c in tx}
            branches.append("SELECT %s::text AS s, %s::text AS id, %s %s" % (
                lr._lit(s), key, ", ".join("%s::text AS %s" % (have_raw.get(c, "NULL"), lr._q(c)) for c in present),
                _claim_live(tbl, factory)))
        vals = ", ".join("(%s, c.%s::text, r.%s)" % (lr._lit(c), lr._q(c), lr._q(c)) for c in present)
        leak = "x.v IS DISTINCT FROM {s}.clean_text(x.rv)"
        for row in _psql(("WITH r AS (%s) SELECT x.c || '|' || count(*) FILTER (WHERE char_length(x.v) > {mx}) || '|' "
                          "|| count(*) FILTER (WHERE %s) FROM {s}.{t} c "
                          "LEFT JOIN r ON r.s = c.source AND r.id = c.src_id::text "
                          "CROSS JOIN LATERAL (VALUES {vals}) x(c, v, rv) GROUP BY x.c "
                          "HAVING count(*) FILTER (WHERE char_length(x.v) > {mx} OR %s) > 0 "
                          "ORDER BY x.c" % (" UNION ALL ".join(branches), leak, leak))
                         .format(mx=CLAIM_TEXT_MAX, s=SCHEMA, t=t, vals=vals), db):
            c, n_long, n_leak = row.split("|")
            text_bad[c] = (int(n_long), int(n_leak))
    for c, (n_long, n_leak) in sorted(text_bad.items()):
        if n_long:
            errs.append("%s.%s %d o dai hon %d ky tu (chua qua clean_text?)" % (t, c, n_long, CLAIM_TEXT_MAX))
        if n_leak:
            errs.append("%s.%s %d o chu khac clean_text(raw)" % (t, c, n_leak))
    # O chu raw dai hon nguong -> bi clean_text cat (tu quyet B03o: cat 200 nhu cac bang khac; raw 20/09 dai toi 461)
    r = _psql("SELECT count(*) FILTER (WHERE char_length(z.v) > %d) || '|' || coalesce(max(char_length(z.v)), 0) FROM ("
              % CLAIM_TEXT_MAX + " UNION ALL ".join(
                  "SELECT unnest(ARRAY[%s]::text[]) AS v %s" % (", ".join(tx), _claim_live(tbl, factory))
                  for _s, tbl, *_mid, tx in _CLAIM_RAW) + ") z", db)[0].split("|")
    truncated = (int(r[0]), int(r[1]))
    (log.warning if truncated[0] else log.info)("  %s %d o chu raw dai hon %d ky tu bi cat (dai nhat %d)", t,
                                                truncated[0], CLAIM_TEXT_MAX, truncated[1])
    # Ngay sai dang: core ra NULL co chu y (khong ROLLBACK) -> dem tren raw, in id de tra nguoc
    bad_date = {}
    for row in _psql(" UNION ALL ".join(
            "SELECT {s} || '|' || count(*) FILTER (WHERE {bd}) || '|' || count(*) FILTER (WHERE {bo}) || '|' "
            "|| coalesce(string_agg({k}::text || '=' || ({ds}), ',' ORDER BY {k}) FILTER (WHERE {bd}), '') {frm}"
            .format(s=lr._lit(s), k=key, ds=ds, frm=_claim_live(tbl, factory),
                    # o toan khoang trang (ca tab / NBSP) la chua nhap, khong phai sai dang (B03o2)
                    bd="btrim(%s, %s) <> '' AND NOT %s" % (ds, CLAIM_BLANK_CHARS, _claim_date_ok(ds)),
                    bo=" OR ".join("(btrim(%s, %s) <> '' AND NOT %s)" % (v, CLAIM_BLANK_CHARS, _claim_date_ok(v))
                                   for v in (cd, dd, cl)))
            for s, tbl, key, ds, cd, dd, cl, *_rest in _CLAIM_RAW), db):
        s, n_d, n_o, ids = row.split("|", 3)
        bad_date[s] = (int(n_d), int(n_o))
        if int(n_d) or int(n_o):
            log.warning("  %s %s: %s phieu ngay khieu nai sai dang -> date NULL (%s), %s phieu ngay mo/han/dong sai dang "
                        "-> NULL", t, s, n_d, _few(ids.split(",")) if ids else "-", n_o)
    # claim_no dung lai trong cung source: chi dem (khong phai khoa)
    r = _psql("WITH g AS (SELECT count(*) AS n FROM %s.%s WHERE claim_no IS NOT NULL GROUP BY source, claim_no "
              "HAVING count(*) > 1) SELECT count(*) || '|' || coalesce(sum(n - 1), 0) FROM g" % (SCHEMA, t), db)[0].split("|")
    no_dup = (int(r[0]), int(r[1]))
    if no_dup[0]:
        log.warning("  %s %d so phieu (claim_no) dung lai trong cung source, %d dong thua (giu moi phieu)", t, *no_dup)
    if stats is not None:
        stats.update(claim_by_source=core, claim_raw_by_source=raw, claim_key_diff=key_diff, claim_flag_bad=flag_bad,
                     claim_before_go_live=n_before, claim_ng_by_source=ng, claim_text_bad=text_bad,
                     claim_truncated=truncated, claim_bad_date=bad_date, claim_no_dup=no_dup)
    return errs


# ----------------------------------------------------------------------------- graph danh muc (B06)
_KG_NODE_COLS = "l, t, i, c, nm, st"
_KG_EDGE_COLS = "l, st, si, r, dt, di, n, d0, d1, tk, lv, sh, sd, dl"


def _kg_tk(rel: str) -> str:
    # rel chua khai KG_REL_TIME -> NULL: EXCEPT lech voi core va _check_kg bao rieng, khong KeyError giua --check
    return "%s::text" % lr._lit(KG_REL_TIME[rel]) if rel in KG_REL_TIME else "NULL::text"


def _kg_node_keys_sql(factory: str) -> str:
    """Tinh lai TUNG nut tu bang nguon (KG_NODE_SOURCE), DOC LAP voi core_98: may / vat tu / doi tac doc thang raw thay
    vi dim_*. EXCEPT ALL hai chieu tren (layer, loai, id, ma, ten, trang thai) — nut lap cung ra dong thua. Kem so nut
    theo loai o core ('k|') va o nguon ('r|'). B39: cot ma cung nhan "NULL" (loss_cause khong co ma)."""
    k = " UNION ALL ".join(
        "SELECT %s::text AS t, x.%s::bigint AS i, %s::text AS c, %s::text AS nm, x.%s::text AS st FROM %s x%s"
        % (lr._lit(t), i, "NULL" if c == "NULL" else "x." + c, "NULL" if nm == "NULL" else "x." + nm, s, tbl,
           # MHM-B1-LOC: every tree node type (org tree and generated alike)
           # takes only rows of the DB factory, as _kg_cay_nut_sql does.
           # MUSE-42-NO: catalogue nodes from dim_* in core_98 (equipment, material)
           # are not factory-filtered there, so counting them filtered would break
           # cross-factory claim edges (B40c3: FAC01 claim to FAC02 material).
           " WHERE x.%s = %s" % (KG_TREE_NHA_MAY[t], lr._lit(factory)) if t in KG_TREE_NHA_MAY and t not in ("equipment", "material") else "")
        for t, tbl, i, c, nm, s in KG_NODE_SOURCE)
    return (
        "WITH k AS MATERIALIZED ({k}), "
        "c AS (SELECT layer AS l, node_type AS t, node_id AS i, code AS c, name AS nm, state AS st FROM {s}.{tn}), "
        "w AS (SELECT {layer}::text AS l, t, i, c, nm, st FROM k), "
        "a AS (SELECT * FROM c EXCEPT ALL SELECT * FROM w), b AS (SELECT * FROM w EXCEPT ALL SELECT * FROM c) "
        "SELECT 'n|' || (SELECT count(*) FROM a) || '|' || (SELECT count(*) FROM b) "
        "UNION ALL (SELECT 'a|' || concat_ws(':', {cols}) FROM a ORDER BY 1 LIMIT {n}) "
        "UNION ALL (SELECT 'b|' || concat_ws(':', {cols}) FROM b ORDER BY 1 LIMIT {n}) "
        "UNION ALL (SELECT 'k|' || coalesce(t, '<NULL>') || '|' || count(*) FROM c GROUP BY t) "
        "UNION ALL (SELECT 'r|' || t || '|' || count(*) FROM k GROUP BY t)"
        .format(k=k, s=SCHEMA, tn=KG_NODE_TABLE, layer=lr._lit(KG_LAYER), n=STOCK_KEY_SHOW,
                cols=_show_cols(_KG_NODE_COLS)))


def _valid_ymd(s: str) -> bool:
    # Dung dang ma khong co that ('2026-02-30') cung phai bi chan truoc khi thanh DATE '...' trong SQL
    try:
        datetime.date.fromisoformat(s)
    except ValueError:
        return False
    return True


def _kg_edge_src_sql(factory: str, rels=None, as_of=None) -> str:
    """Tinh lai TUNG canh, DOC LAP voi core_98: cay to chuc va BOM tu public.* bang IN (id, nha may) (core_98: JOIN /
    dim_bom), PO noi lai tu t_md_production_order -> t_md_line / t_md_bom -> t_md_material_master (core_98: line_code /
    model_code cua fact_production_order), NCC -> vat tu tu dong nhap cua fact_stock_move noi lai ke hoach -> ke hoach
    mua -> t_partner_code / t_md_material_master (core_98: partner_id / material_id / move_type cua fact_stock_move).
    Ngay nhap lay cot date cua fact_stock_move (_check_move da so voi raw). Cot (st, si, r, dt, di, n, d0,
    d1, tk, lv) — ten dat o nhanh dau, nen chon rels thi boc lai bang danh sach cot. rels=None: moi rel.
    B36 — moc thoi gian tinh lai tu public.*, KHONG qua cot cua core: cay = ngay tao muon hon cua con va cha (cha doc
    bang truy van con, core_98 JOIN); last = least(ngay xoa con, ngay xoa cha) — ngay xoa = ngay sua cuoi khi DELETED
    va sua sau tao (B36d, H12=a; cha doc bang truy van con nhu d0); bom_con = valid_from som nhat
    cua cac dong trai phang (ep kieu an toan dang SIMILAR TO, core_98 dung ~); PO = i_plan_date / i_actual_* cua
    t_md_production_order (core_98 doc cot da doi ten cua fact_production_order); time_kind tu KG_REL_TIME.
    B37 — them cot (sh, sd); po_quet_tram doc thang public.t_production_scan (core_98_kg_n1: fact_production_scan) bang
    CUNG fact_filter (SCAN_FILTER + go-live), noi PO bang (i_prod_order_id, i_prod_order_factory_code) vao tap po_id cua
    fact_production_order nhu nhanh po_tren_line (tap do da so voi raw o _check_facts; tinh lai bang fact_filter cua PO
    thi ANY(ARRAY) lot vao truy van con -> het gio o 20.000 PO) — core: po_id + po_no cua fact_production_scan; ca tinh lai bang EXISTS tren danh muc ca (core_20: LEFT JOIN DISTINCT) -> can
    `factory` (ma nha may cua DB, cho moc go-live va ca mac dinh).
    B38 — them cot dl (level); ba rel loi tinh lai tu public.t_process_defect / t_part_defect (_kg_defect_src_sql).
    B40c — khieu_nai / may_bao_tri tu raw (_kg_claim_maint_src_sql); may_bao_tri can `as_of` (ngay anh chup, cho
    is_future) — thieu thi CoreError, khong ngam dinh ngay nao.
    B40d1 — ncc_dat_mua tu raw PO mua (_kg_pur_src_sql), bo loc viet tay khac pur_filter."""
    if factory not in lr.LIVE.values():
        raise CoreError("ma nha may la: %r" % (factory,))
    mm = "(SELECT i_material_master_id, i_factory_code FROM public.t_md_material_master)"
    parts = []
    # Phia cha (y.{ppk}, y.{pnm}) = PK cua bang cha trong A (KG_TREE o 8 + KG_TREE_NHA_MAY), khong viet tay
    for c_t, c_tab, c_id, c_pid, c_pfc, p_t, p_tab, p_id in KG_TREE:
        rel = KG_TREE_RELS[(p_t, c_t)]
        parts.append((rel, "SELECT {pt}::text AS st, x.{pid}::bigint AS si, {rel}::text AS r, {ct}::text AS dt, "
                     "x.{cid}::bigint AS di, 1::bigint AS n, "
                     "greatest(x.i_dte_log_i, (SELECT max(y.i_dte_log_i) FROM public.{ptab} y "
                     "WHERE (y.{ppk}, y.{pnm}) = (x.{pid}, x.{pfc})))::date AS d0, "
                     "least(CASE WHEN x.i_state = 'DELETED' AND x.i_dte_log_u > x.i_dte_log_i THEN x.i_dte_log_u::date "
                     "END, (SELECT max(y.i_dte_log_u) FROM public.{ptab} y "
                     "WHERE (y.{ppk}, y.{pnm}) = (x.{pid}, x.{pfc}) AND y.i_state = 'DELETED' "
                     "AND y.i_dte_log_u > y.i_dte_log_i)::date) AS d1, {tk} AS tk, NULL::integer AS lv, NULL::text AS sh, NULL::boolean AS sd, NULL::text AS dl "
                     "FROM public.{ctab} x WHERE (x.{pid}, x.{pfc}) IN (SELECT y.{ppk}, y.{pnm} FROM public.{ptab} y){loc}"
                     .format(pt=lr._lit(p_t), ct=lr._lit(c_t), rel=lr._lit(rel), pid=c_pid, pfc=c_pfc, cid=c_id,
                             ctab=c_tab, ptab=p_tab, ppk=p_id, pnm=KG_TREE_NHA_MAY[p_t], tk=_kg_tk(rel),
                             # MHM-B1-LOC: every tree edge, org tree included,
                             # takes only rows of the DB factory.
                             loc=" AND (x.%s, x.%s) = (%s, %s)" % (KG_TREE_NHA_MAY[c_t], c_pfc, lr._lit(factory),
                                                                   lr._lit(factory)))))
    # _claim_date_ok: dung dang YYYY-MM-DD VA la ngay co that; truyen qua tham so format (chuoi co {4} khong bi doc lai)
    parts.append(("bom_con", "SELECT 'material', f.material_parent_code_id::bigint, 'bom_con', 'material', "
                 "f.material_child_code_id::bigint, count(DISTINCT f.material_top_model_code_id), "
                 "min(CASE WHEN {vok} THEN btrim(f.i_valid_from)::date END), NULL, {tk}, "
                 "min(f.level)::integer, NULL::text, NULL::boolean, NULL::text FROM public.t_md_flatting_bom f "
                 "WHERE (f.material_parent_code_id, f.parent_factory_code) IN {mm} "
                 "AND (f.material_child_code_id, f.child_factory_code) IN {mm} "
                 "GROUP BY f.material_parent_code_id, f.material_child_code_id"
                 .format(mm=mm, vok=_claim_date_ok("f.i_valid_from"), tk=_kg_tk("bom_con"))))
    # PO: moc som nhat / muon nhat cua (ke hoach, bat dau that, ket thuc that); least/greatest bo qua NULL
    po_d = ("least(o.i_plan_date::date, o.i_actual_start_time::date, o.i_actual_end_time::date), "
            "greatest(o.i_plan_date::date, o.i_actual_start_time::date, o.i_actual_end_time::date)")
    parts.append(("po_tren_line", "SELECT 'po', c.po_id::bigint, 'po_tren_line', 'line', o.line_id::bigint, 1, {d}, {tk}, NULL, NULL::text, NULL::boolean, NULL::text "
                 "FROM {s}.fact_production_order c JOIN public.t_md_production_order o ON o.i_prod_order_id = c.po_id "
                 "WHERE (o.line_id, o.line_factory_code) IN (SELECT line_id, i_factory_code FROM public.t_md_line)"
                 .format(s=SCHEMA, d=po_d, tk=_kg_tk("po_tren_line"))))
    parts.append(("po_lam_model", "SELECT 'po', c.po_id::bigint, 'po_lam_model', 'material', b.material_parent_code_id::bigint, 1, {d}, "
                 "{tk}, NULL, NULL::text, NULL::boolean, NULL::text FROM {s}.fact_production_order c JOIN public.t_md_production_order o "
                 "ON o.i_prod_order_id = c.po_id JOIN public.t_md_bom b "
                 "ON (b.i_bom_id, b.i_factory_code) = (o.model_id, o.model_id_factory_code) "
                 "WHERE (b.material_parent_code_id, b.parent_factory_code) IN {mm}"
                 .format(s=SCHEMA, mm=mm, d=po_d, tk=_kg_tk("po_lam_model"))))
    # Nhap MUA = ke hoach co dong o t_md_purchase_gr_plan (khong doc move_type cua core)
    parts.append(("ncc_da_nhap", "SELECT 'partner', pu.supplier_id::bigint, 'ncc_da_nhap', 'material', p.material_id::bigint, count(*), "
                 "min(m.date), max(m.date), {tk}, NULL, NULL::text, NULL::boolean, NULL::text FROM {s}.{mv} m "
                 "JOIN public.t_good_receipt_result g ON g.gr_result_id = m.src_id "
                 "JOIN public.t_md_good_receipt_plan p ON (p.i_gr_plan_id, p.i_factory_code) = "
                 "(g.i_gr_plan_id, g.gr_plan_factory_code) "
                 "JOIN public.t_md_purchase_gr_plan pu ON (pu.i_gr_plan_id, pu.i_factory_code) = "
                 "(p.i_gr_plan_id, p.i_factory_code) "
                 "WHERE m.kind = 'GR' "
                 "AND (pu.supplier_id, pu.supplier_factory_code) IN (SELECT i_partner_code_id, i_factory_code "
                 "FROM public.t_partner_code) "
                 "AND (p.material_id, p.material_factory_code) IN {mm} "
                 "GROUP BY pu.supplier_id, p.material_id".format(s=SCHEMA, mv=MOVE_TABLE, mm=mm, tk=_kg_tk("ncc_da_nhap"))))
    # B37: luot quet -> (PO, tram, ngay, ca, co mac dinh). Ca: ma ghi tren luot co trong danh muc ca (khong DELETED,
    # cung nha may cua luot) thi giu, khong thi ca RUNNING nho nhat cua nha may (truy van con khong tuong quan, tinh mot
    # lan). Lien ket PO nhu core_20: (id, nha may cua PO); core_98_kg_n1 doc po_factory_code cua fact (B39 vong 2).
    fac = lr._lit(factory)
    parts.append(("po_quet_tram", "SELECT 'po', q.po::bigint, 'po_quet_tram', 'work_station', q.ws::bigint, count(*), q.d, "
                 "q.d, {tk}, NULL, CASE WHEN q.ok THEN q.sh0::text ELSE (SELECT min(x.i_code)::text FROM "
                 "public.t_md_shift_info x WHERE x.i_state = 'RUNNING' AND x.i_factory_code = {fac}) END, NOT q.ok, NULL::text "
                 "FROM (SELECT s.i_prod_order_id AS po, s.workstation_id AS ws, s.i_scan_date::date AS d, "
                 "s.i_shift AS sh0, EXISTS (SELECT 1 FROM public.t_md_shift_info x WHERE x.i_code = s.i_shift "
                 "AND x.i_factory_code = s.i_factory_code AND x.i_state <> 'DELETED') AS ok "
                 "FROM public.t_production_scan s WHERE {sf} AND s.i_prod_order_factory_code = {fac} "
                 "AND s.i_scan_date IS NOT NULL "  # B37b: canh muc ngay bat buoc co ngay, nhu core_98_kg_n1
                 "AND s.i_prod_order_id IN (SELECT c.po_id FROM {s}.fact_production_order c) "
                 "AND (s.workstation_id, s.workstation_i_factory_code) IN (SELECT workstation_id, i_factory_code "
                 "FROM public.t_md_work_station)) q GROUP BY q.po, q.ws, q.d, 11, 12"
                 .format(tk=_kg_tk("po_quet_tram"), fac=fac, sf=fact_filter("fact_production_scan", factory),
                         s=SCHEMA)))
    # B38: ba rel loi doc thang public.t_process_defect / t_part_defect (core_98_kg_n2: fact_defect) qua CUNG
    # fact_filter. Noi ghi / hien tuong / vat tu tinh lai bang IN (id, nha may) tren danh muc (core_30: LEFT JOIN roi
    # xet *_code); PO: (id, nha may cua PO tren dong loi) vao tap po_id cua fact_production_order nhu po_quet_tram.
    dq = _kg_defect_src_sql(factory)
    for rel, head, cond, grp in (
            ("po_co_loi", "'po', q.po, 'po_co_loi', q.pt, q.pi", "q.po IS NOT NULL", "q.po, q.pt, q.pi"),
            ("loi_hien_tuong", "q.pt, q.pi, 'loi_hien_tuong', 'symptom', q.sy", "q.lv = 'product' AND q.sy IS NOT NULL",
             "q.pt, q.pi, q.sy"),
            ("loi_linh_kien", "q.pt, q.pi, 'loi_linh_kien', 'material', q.mt", "q.lv = 'part' AND q.mt IS NOT NULL",
             "q.pt, q.pi, q.mt")):
        parts.append((rel, "SELECT {h}, count(*), q.d, q.d, {tk}, NULL, q.sh, false, q.lv FROM ({dq}) q "
                           "WHERE q.d IS NOT NULL AND q.pt IS NOT NULL AND {c} GROUP BY {g}, q.d, q.sh, q.lv"
                      .format(h=head, tk=_kg_tk(rel), dq=dq, c=cond, g=grp)))
    # B39: bon rel dung may doc thang public.t_loss_time (core_98_kg_n3: fact_loss_time) qua CUNG fact_filter; hop le,
    # scope, may / chuyen / nguyen nhan / PO tinh lai o _kg_loss_src_sql (core_40: cot is_valid / scope / *_code)
    lq = _kg_loss_src_sql(factory)
    for rel, head, cond, grp in (
            ("may_dung", "'line', q.ln, 'may_dung', 'equipment', q.eq", "q.sc = 'machine' AND q.eq IS NOT NULL "
             "AND q.ln IS NOT NULL", "q.ln, q.eq"),
            ("may_dung_vi", "'equipment', q.eq, 'may_dung_vi', 'loss_cause', q.ca", "q.sc = 'machine' AND q.eq IS NOT "
             "NULL AND q.ca IS NOT NULL", "q.eq, q.ca"),
            ("line_dung", "'po', q.po, 'line_dung', 'line', q.ln", "q.sc = 'production' AND q.ln IS NOT NULL "
             "AND q.po IS NOT NULL", "q.po, q.ln"),
            ("line_dung_vi", "'line', q.ln, 'line_dung_vi', 'loss_cause', q.ca", "q.sc = 'production' AND q.ln IS NOT "
             "NULL AND q.ca IS NOT NULL", "q.ln, q.ca")):
        parts.append((rel, "SELECT {h}, count(*), q.d, q.d, {tk}, NULL, q.sh, q.sd, NULL::text FROM ({lq}) q "
                           "WHERE q.v AND {c} GROUP BY {g}, q.d, q.sh, q.sd"
                      .format(h=head, tk=_kg_tk(rel), lq=lq, c=cond, g=grp)))
    # B40a: hai rel xuat kho doc thang public.t_good_issue_result (core_98_kg_n4: fact_stock_move) qua CUNG
    # move_filter('GI'); xuat SX / vat tu / PO / chuyen tinh lai o _kg_move_src_sql, KHONG doc cot line_id / po_id /
    # po_factory_code cua core (cot moi cua core_80 sai thi lech o day)
    mq = _kg_move_src_sql(factory)
    for rel, head, cond, grp in (
            ("po_nhan_vat_tu", "'po', q.po, 'po_nhan_vat_tu', 'material', q.mt", "q.po IS NOT NULL", "q.po, q.mt"),
            ("line_nhan_vat_tu", "'line', q.ln, 'line_nhan_vat_tu', 'material', q.mt", "q.ln IS NOT NULL",
             "q.ln, q.mt")):
        parts.append((rel, "SELECT {h}, count(*), q.d, q.d, {tk}, NULL, NULL::text, false, NULL::text FROM ({mq}) q "
                           "WHERE q.d IS NOT NULL AND q.mt IS NOT NULL AND {c} GROUP BY {g}, q.d"
                      .format(h=head, tk=_kg_tk(rel), mq=mq, c=cond, g=grp)))
    # B40b: hai rel NCC -> vat tu doc thang public.t_good_receipt_result / t_inspection_gr_result (+ bang con ke hoach)
    # qua CUNG move_filter('GR') / fact_filter(fact_inspection); nhap mua / NCC / vat tu tinh lai o _kg_receipt_src_sql,
    # KHONG doc cot kind / move_type / partner_id / qc_result cua core
    gq, iq = _kg_receipt_src_sql(factory)
    parts.append(("ncc_giao_vat_tu", "SELECT 'partner', q.pa, 'ncc_giao_vat_tu', 'material', q.mt, count(*), q.d, q.d, "
                  "{tk}, NULL, NULL::text, false, NULL::text FROM ({gq}) q WHERE q.d IS NOT NULL AND q.pa IS NOT NULL "
                  "AND q.mt IS NOT NULL GROUP BY q.pa, q.mt, q.d".format(tk=_kg_tk("ncc_giao_vat_tu"), gq=gq)))
    parts.append(("ncc_kiem_nhap", "SELECT 'partner', q.pa, 'ncc_kiem_nhap', 'material', q.mt, count(*), q.d, q.d, "
                  "{tk}, NULL, NULL::text, false, q.qc FROM ({iq}) q WHERE q.d IS NOT NULL AND q.pa IS NOT NULL "
                  "AND q.mt IS NOT NULL AND q.qc IN ({lv}) GROUP BY q.pa, q.mt, q.d, q.qc"
                  .format(tk=_kg_tk("ncc_kiem_nhap"), iq=iq, lv=_lits(KG_REL_LEVEL["ncc_kiem_nhap"]))))
    # B40c: khieu nai / bao tri doc thang ba bang khieu nai raw / t_pm_result (+ bang noi) viet tay, KHONG doc cot
    # partner_id / material_id / line_id / equipment_code / is_future cua core. Bao tri can ngay anh chup (is_future).
    want_pm = rels is None or "may_bao_tri" in rels
    # Chuoi rong / rac se thanh DATE '' va vo giua --check (loi psql) -> chan o day, khong ngam dinh ngay nao
    if want_pm and not (isinstance(as_of, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", as_of)
                        and _valid_ymd(as_of)):
        raise CoreError("tinh lai canh may_bao_tri can ngay anh chup YYYY-MM-DD (as_of): %r" % (as_of,))
    # Khong can bao tri thi KHONG dung truy van bao tri (as_of None): ngay gia kieu '1970-01-01' se lot vao SQL neu
    # sau nay ai bo dieu kien loc rels o cuoi ham
    cq, pq = _kg_claim_maint_src_sql(factory, as_of if want_pm else None)
    parts.append(("khieu_nai", "SELECT 'partner', q.pa, 'khieu_nai', 'material', q.mt, count(*), q.d, q.d, {tk}, NULL, "
                  "NULL::text, false, q.s FROM ({cq}) q WHERE q.d IS NOT NULL AND q.pa IS NOT NULL AND q.mt IS NOT NULL "
                  "AND q.s IN ({lv}) GROUP BY q.pa, q.mt, q.d, q.s"
                  .format(tk=_kg_tk("khieu_nai"), cq=cq, lv=_lits(KG_REL_LEVEL["khieu_nai"]))))
    if pq is not None:
        parts.append(("may_bao_tri", "SELECT 'line', q.ln, 'may_bao_tri', 'equipment', q.eq, count(*), q.d, q.d, {tk}, "
                      "NULL, NULL::text, false, q.st FROM ({pq}) q WHERE q.d IS NOT NULL AND NOT q.fu AND q.eq IS NOT "
                      "NULL AND q.ln IS NOT NULL AND q.st IN ({lv}) GROUP BY q.ln, q.eq, q.d, q.st"
                      .format(tk=_kg_tk("may_bao_tri"), pq=pq, lv=_lits(KG_REL_LEVEL["may_bao_tri"]))))
    # B40d1: dat mua doc thang raw PO mua voi bo loc + ngay viet tay (_kg_pur_src_sql), KHONG qua pur_filter / PUR_DATE
    parts.append(("ncc_dat_mua", "SELECT 'partner', q.pa, 'ncc_dat_mua', 'material', q.mt, count(*), q.d, q.d, {tk}, "
                  "NULL::integer, NULL::text, false, NULL::text FROM ({uq}) q WHERE q.d IS NOT NULL AND q.pa IS NOT NULL "
                  "AND q.mt IS NOT NULL GROUP BY q.pa, q.mt, q.d".format(tk=_kg_tk("ncc_dat_mua"),
                                                                        uq=_kg_pur_src_sql(factory))))
    return " UNION ALL ".join(q for r, q in parts if rels is None or r in rels)


def _kg_pur_src_sql(factory: str) -> str:
    """B40d1: moi dong PO mua raw -> (d, pa, mt, dd, dr): ngay dat, NCC / vat tu chi khi noi duoc (id, nha may) bang IN
    (core_98_kg_n7: JOIN), ngay hen ve hop le (dd) va chuoi ngay hen ve tho khac rong (dr, de dem rac). DOC LAP voi
    pur_filter / PUR_DATE: DELETED bo bang NOT IN o ca don lan dong, ngay bang SIMILAR TO (core dung ~), moc go-live
    tren ngay tu tinh. Dong chi tiet khong noi duoc don (id, nha may) thi khong co (JOIN nhu core)."""
    if factory not in lr.LIVE.values():
        raise CoreError("ma nha may la: %r" % (factory,))
    od = "CASE WHEN %s THEN btrim(h.i_purchase_order_date)::date END" % _claim_date_ok("h.i_purchase_order_date")
    gl = go_live_cond(factory, "(%s)" % od)
    return ("SELECT {od} AS d, "
            "(CASE WHEN (h.i_vendor_id, h.vendor_factory_code) IN (SELECT i_partner_code_id, i_factory_code "
            "FROM public.t_partner_code) THEN h.i_vendor_id END)::bigint AS pa, "
            "(CASE WHEN (d.i_material_master_id, d.material_factory_code) IN (SELECT i_material_master_id, i_factory_code "
            "FROM public.t_md_material_master) THEN d.i_material_master_id END)::bigint AS mt, "
            "CASE WHEN {dok} THEN btrim(h.i_request_delivery_date)::date END AS dd, "
            "nullif(btrim(h.i_request_delivery_date), '') AS dr "
            "FROM public.t_md_purchase_order_detail d JOIN public.t_md_purchase_order h "
            "ON (h.i_purchase_order_id, h.i_factory_code) = (d.i_purchase_order_id, d.purchase_order_factory_code) "
            "WHERE d.i_state NOT IN ('DELETED') AND h.i_state NOT IN ('DELETED'){gl}"
            .format(od=od, dok=_claim_date_ok("h.i_request_delivery_date"), gl=" AND " + gl if gl else ""))


def _kg_claim_maint_src_sql(factory: str, as_of) -> tuple:
    """B40c: (khieu nai, bao tri) — hai truy van raw cho canh khieu_nai / may_bao_tri, DOC LAP voi core_93 / core_65,
    moi phep noi = IN (id, nha may) tren danh muc raw (core: LEFT JOIN roi lay cot cua dong danh muc).
      * khieu nai: ba nhanh viet tay _CLAIM_RAW (loc DELETED + nha may bang _claim_live, KHONG moc go-live — luat C) ->
        (s, d, mt, pa): ngay bang _claim_date_ok (SIMILAR TO; core_93 dung ~), vat tu / doi tac chi khi noi duoc;
        mt = linh kien loi (part) voi iqc, vat tu voi pqc / market (B40c2, luat chu SP 30/09).
      * bao tri: t_pm_result bo DELETED bang NOT IN + moc go-live viet tay tren ngay da ep (nhu _pm_keys_sql) -> (d, fu,
        st, eq, ln): may PHAI qua bang noi t_maintenance_equipment (noi thang maintenance_equipment_id = id may la SAI
        MAY), eq chi khi may co trong danh muc, ln = chuyen cua may khi noi duoc; fu = ngay sau anh chup `as_of`.
        as_of None -> khong dung truy van bao tri (pq None)."""
    mm = "(SELECT i_material_master_id, i_factory_code FROM public.t_md_material_master)"
    pt = "(SELECT i_partner_code_id, i_factory_code FROM public.t_partner_code)"
    # B40c2: dich chon theo nhanh o PYTHON (iqc -> cot linh kien cua _CLAIM_RAW, nguon khac -> cot vat tu), khong dung
    # lai bieu thuc CASE source cua core (KG_CLAIM_DST) — viet sai mot ben thi hai ben lech, --check bat duoc
    cq = " UNION ALL ".join(
        "SELECT {s}::text AS s, CASE WHEN {ok} THEN btrim({ds})::date END AS d, "
        "(CASE WHEN ({mid}, {mf}) IN {mm} THEN {mid} END)::bigint AS mt, "
        "(CASE WHEN ({pid}, {pf}) IN {pt} THEN {pid} END)::bigint AS pa {frm}"
        .format(s=lr._lit(s), ok=_claim_date_ok(ds), ds=ds, mid=kid if s == "iqc" else mid,
                mf=kf if s == "iqc" else mf, pid=pid, pf=pf, mm=mm, pt=pt, frm=_claim_live(tbl, factory))
        for s, tbl, _key, ds, _cd, _dd, _cl, _q, mid, mf, pid, pf, kid, kf, _st, _cs, _tx in _CLAIM_RAW)
    if as_of is None:
        return cq, None
    d = go_live_date(factory)
    since = ("WHERE x.d IS NULL OR x.d >= DATE %s" % lr._lit(d)) if d else ""
    pq = ("WITH r AS MATERIALIZED (SELECT maintenance_equipment_id AS mid, equipment_factory_code AS mf, "
          "actual_pm_date AS ad, app_status AS st FROM public.t_pm_result WHERE i_state NOT IN ('DELETED')), "
          "x AS (SELECT r.*, CASE WHEN r.ad IS NULL OR btrim(r.ad) = '' THEN NULL ELSE btrim(r.ad)::date END AS d FROM r), "
          "w AS (SELECT x.* FROM x {since}) "
          "SELECT w.d, CASE WHEN w.d IS NULL THEN NULL ELSE w.d > DATE {asof} END AS fu, w.st::text AS st, "
          "(CASE WHEN (me.equipment_id, me.equipment_factory_code) IN (SELECT i_equipment_id_id, i_factory_code "
          "FROM public.t_md_equipment_id) THEN me.equipment_id END)::bigint AS eq, "
          "(CASE WHEN (e.i_equipment_line_id, e.line_i_factory_code) IN (SELECT line_id, i_factory_code "
          "FROM public.t_md_line) THEN e.i_equipment_line_id END)::bigint AS ln FROM w "
          "LEFT JOIN public.t_maintenance_equipment me ON (me.maintenance_equipment_id, me.i_factory_code) = (w.mid, w.mf) "
          "LEFT JOIN public.t_md_equipment_id e ON (e.i_equipment_id_id, e.i_factory_code) = "
          "(me.equipment_id, me.equipment_factory_code)"
          .format(since=since, asof=lr._lit(as_of)))
    return cq, pq


def _kg_receipt_src_sql(factory: str) -> tuple:
    """B40b: (nhap, kiem) — hai truy van raw cho canh NCC -> vat tu, moi phep noi = IN (id, nha may) tren danh muc raw
    (core_60 / core_80: LEFT JOIN roi xet *_code / pt.i_partner_code_id).
      * nhap: moi dong t_good_receipt_result qua move_filter('GR') (FROM _move_from('GR') — ngay nhap tham chieu sm nhu
        core_80), moi nhan giu dong id nho nhat SAU loc (luat 21/09, core_80) -> (d, pa, mt). Nhap MUA = ke hoach co
        dong o t_md_purchase_gr_plan (JOIN, khong doc move_type). Chi GR: bang lich su RT khong duoc doc o day.
      * kiem: moi lan kiem t_inspection_gr_result qua fact_filter(fact_inspection) CO dong o t_inspection_gr_plan_result
        (duong ke hoach) va ke hoach la nhap mua -> (d, pa, mt, qc). qc = ma qc_result tho (khong dich)."""
    mm = "(SELECT i_material_master_id, i_factory_code FROM public.t_md_material_master)"
    pa = ("(CASE WHEN (pu.supplier_id, pu.supplier_factory_code) IN (SELECT i_partner_code_id, i_factory_code "
          "FROM public.t_partner_code) THEN pu.supplier_id END)::bigint AS pa, "
          "(CASE WHEN (p.material_id, p.material_factory_code) IN {mm} THEN p.material_id END)::bigint AS mt".format(mm=mm))
    gq = ("SELECT g.d, {pa} FROM (SELECT {dt} AS d, r.label_id AS lb, r.i_gr_plan_id AS gp, r.gr_plan_factory_code AS gf, "
          "row_number() OVER (PARTITION BY r.label_id ORDER BY r.gr_result_id) AS rn FROM {frm} WHERE {mf}) g "
          "JOIN public.t_md_good_receipt_plan p ON (p.i_gr_plan_id, p.i_factory_code) = (g.gp, g.gf) "
          "JOIN public.t_md_purchase_gr_plan pu ON (pu.i_gr_plan_id, pu.i_factory_code) = (p.i_gr_plan_id, p.i_factory_code) "
          # nhan NULL khong co gi de khu (core_80)
          "WHERE g.rn = 1 OR g.lb IS NULL"
          .format(pa=pa, dt=MOVE_SOURCE["GR"][3], frm=_move_from("GR", factory), mf=move_filter("GR", factory)))
    iq = ("SELECT {dt} AS d, {pa}, i.qc_result::text AS qc FROM public.t_inspection_gr_result i "
          "JOIN public.t_inspection_gr_plan_result pr ON (pr.inspection_id, pr.i_factory_code) = "
          "(i.inspection_id, i.i_factory_code) "
          "JOIN public.t_md_good_receipt_plan p ON (p.i_gr_plan_id, p.i_factory_code) = "
          "(pr.i_gr_plan_id, pr.gr_plan_factory_code) "
          "JOIN public.t_md_purchase_gr_plan pu ON (pu.i_gr_plan_id, pu.i_factory_code) = (p.i_gr_plan_id, p.i_factory_code) "
          "WHERE {ff}".format(dt=FACT_DATE[INSP_TABLE], pa=pa, ff=fact_filter(INSP_TABLE, factory)))
    return gq, iq


def _kg_loss_src_sql(factory: str) -> str:
    """B39: moi lan dung raw qua fact_filter(fact_loss_time) -> (v, sc, d, sh, sd, eq, ln, po, ca): hop le (tinh lai tu
    loss_time GIAY: 0..86400), scope (co dong o bang con nao — may truoc, nhu core_40), ngay (FACT_DATE), ca (ma co
    trong danh muc ca khong DELETED cung nha may thi giu, khong thi ca RUNNING nho nhat — nhu po_quet_tram) + co mac
    dinh, may noi duoc, chuyen (cua may; khong co thi cua tram ghi dung chuyen), PO noi duoc (id, nha may cua PO),
    nguyen nhan noi duoc. Moi phep noi = IN (id, nha may) tren danh muc raw (core_40: LEFT JOIN roi xet *_code)."""
    fac = lr._lit(factory)
    ln = "(SELECT line_id, i_factory_code FROM public.t_md_line)"
    # Bang con gom theo (lan dung, nha may) nhu core_40 (raw pg_restore -t mat khoa chinh -> co the lap)
    return (
        "SELECT (l.loss_time >= 0 AND l.loss_time <= 86400) AS v, "
        # "co dong o bang con" viet bang IN (hashed SubPlan, tinh mot lan): EXISTS tuong quan trong CASE quet lai ca
        # bang con khong index cho TUNG lan dung (TMS ~32k x ~30k)
        "CASE WHEN (l.loss_time_id, l.i_factory_code) IN (SELECT x.loss_time_id, x.i_factory_code "
        "FROM public.t_machine_loss x) THEN 'machine' WHEN (l.loss_time_id, l.i_factory_code) IN "
        "(SELECT x.loss_time_id, x.i_factory_code FROM public.t_production_loss x) THEN 'production' END AS sc, "
        "{dt} AS d, CASE WHEN k.ok THEN l.shift::text ELSE (SELECT min(x.i_code)::text FROM public.t_md_shift_info x "
        "WHERE x.i_state = 'RUNNING' AND x.i_factory_code = {fac}) END AS sh, NOT k.ok AS sd, "
        "(CASE WHEN e.i_equipment_id_id IS NOT NULL THEN m.eq END)::bigint AS eq, "
        "(coalesce(CASE WHEN (e.i_equipment_line_id, e.line_i_factory_code) IN {ln} THEN e.i_equipment_line_id END, "
        "CASE WHEN (pr.line_id, pr.line_i_factory_code) IN {ln} THEN pr.line_id END))::bigint AS ln, "
        "(CASE WHEN p.pof = {fac} AND p.po IN (SELECT c.po_id FROM {s}.fact_production_order c) THEN p.po END)::bigint "
        "AS po, "
        "(CASE WHEN (l.loss_cause_id, l.loss_cause_factory_code) IN (SELECT loss_cause_id, i_factory_code "
        "FROM public.t_loss_cause) THEN l.loss_cause_id END)::bigint AS ca "
        "FROM public.t_loss_time l "
        "CROSS JOIN LATERAL (SELECT EXISTS (SELECT 1 FROM public.t_md_shift_info x WHERE x.i_code = l.shift "
        "AND x.i_factory_code = l.i_factory_code AND x.i_state <> 'DELETED') AS ok) k "
        "LEFT JOIN (SELECT loss_time_id AS lt, i_factory_code AS f, min(i_equipment_id) AS eq, "
        "min(equipment_factory_code) AS eqf FROM public.t_machine_loss GROUP BY 1, 2) m "
        "ON m.lt = l.loss_time_id AND m.f = l.i_factory_code "
        "LEFT JOIN public.t_md_equipment_id e ON e.i_equipment_id_id = m.eq AND e.i_factory_code = m.eqf "
        "LEFT JOIN (SELECT loss_time_id AS lt, i_factory_code AS f, min(i_prod_order_id) AS po, "
        "min(prod_order_factory_code) AS pof, min(workstation_id) AS ws, min(workstation_factory_code) AS wsf "
        "FROM public.t_production_loss GROUP BY 1, 2) p ON p.lt = l.loss_time_id AND p.f = l.i_factory_code "
        "LEFT JOIN public.t_md_work_station w ON w.workstation_id = p.ws AND w.i_factory_code = p.wsf "
        "LEFT JOIN public.t_md_process pr ON pr.process_id = w.process_id AND pr.i_factory_code = w.pr_i_factory_code "
        "WHERE {lf}"
        .format(dt=FACT_DATE["fact_loss_time"], fac=fac, ln=ln, s=SCHEMA, lf=fact_filter("fact_loss_time", factory)))


def _kg_move_src_sql(factory: str) -> str:
    """B40a: moi dong xuat CHO SAN XUAT raw qua move_filter('GI') -> (d, mt, po, ln): ngay (MOVE_SOURCE — cung bieu
    thuc moc go-live cat), vat tu noi duoc, PO noi duoc (id, nha may cua PO tren ke hoach), chuyen noi duoc. Xuat SX =
    ke hoach co dong o t_md_production_gi_plan va KHONG o t_md_shipping_gi_plan (core_80: shipping xet truoc). Moi
    phep noi = IN (id, nha may) tren danh muc raw (core_80: LEFT JOIN roi xet *_code / cot o bang PO).
    B40e: tap PO lay tu raw qua CUNG fact_filter cua PO (nhu _po_defect_raw_sql), khong doc fact_production_order cua
    core: sua tay bang PO cua core khong duoc keo phep tinh lai lech theo (tinh lai phai doc lap)."""
    fac = lr._lit(factory)
    return (
        "SELECT {dt} AS d, "
        "(CASE WHEN (p.material_id, p.material_factory_code) IN (SELECT i_material_master_id, i_factory_code "
        "FROM public.t_md_material_master) THEN p.material_id END)::bigint AS mt, "
        "(CASE WHEN pg.prod_order_factory_code = {fac} AND pg.i_prod_order_id IN (SELECT o.i_prod_order_id "
        "FROM public.t_md_production_order o WHERE {pf}) THEN pg.i_prod_order_id END)::bigint AS po, "
        "(CASE WHEN (pg.line_id, pg.line_factory_code) IN (SELECT line_id, i_factory_code FROM public.t_md_line) "
        "THEN pg.line_id END)::bigint AS ln "
        "FROM public.t_good_issue_result g "
        "JOIN public.t_md_good_issue_plan p ON (p.i_gi_plan_id, p.i_factory_code) = (g.i_gi_plan_id, g.gi_plan_factory_code) "
        "JOIN public.t_md_production_gi_plan pg ON (pg.i_gi_plan_id, pg.i_factory_code) = (p.i_gi_plan_id, p.i_factory_code) "
        "WHERE {mf} AND NOT EXISTS (SELECT 1 FROM public.t_md_shipping_gi_plan sh "
        "WHERE (sh.i_gi_plan_id, sh.i_factory_code) = (p.i_gi_plan_id, p.i_factory_code))"
        .format(dt=MOVE_SOURCE["GI"][3], fac=fac, mf=move_filter("GI", factory),
                pf=fact_filter("fact_production_order", factory)))


def _kg_defect_src_sql(factory: str) -> str:
    """B38: moi dong loi raw qua fact_filter(fact_defect) -> (lv, pt, pi, d, sh, po, sy, mt): muc, noi ghi (loai, id —
    tram, khong co tram thi cong doan, roi chuyen, chi khi noi duoc theo (id, nha may)), ngay (FACT_DATE), ca tho,
    PO noi duoc, hien tuong noi duoc (chi thanh pham), vat tu noi duoc (chi linh kien). Thanh pham chi MANUAL (B04c).
    Thanh pham chi ghi tram (cong doan / chuyen suy tu tram) nen noi ghi chi co the la tram."""
    fac, po = lr._lit(factory), "(SELECT c.po_id FROM %s.fact_production_order c)" % SCHEMA
    ws = "(SELECT workstation_id, i_factory_code FROM public.t_md_work_station)"
    pr = "(SELECT process_id, i_factory_code FROM public.t_md_process)"
    ln = "(SELECT line_id, i_factory_code FROM public.t_md_line)"
    wsp = "(d.workstation_id, d.workstation_factory_code) IN %s" % ws
    wsk = "(d.workstation_id, d.workstation_id_factory_code) IN %s" % ws
    prk = "(d.process_id, d.process_id_factory_code) IN %s" % pr
    lnk = "(d.line_id, d.line_factory_code) IN %s" % ln
    return (
        "SELECT 'product'::text AS lv, CASE WHEN {wsp} THEN 'work_station' END AS pt, "
        "(CASE WHEN {wsp} THEN d.workstation_id END)::bigint AS pi, {dt} AS d, d.shift::text AS sh, "
        "(CASE WHEN d.i_prod_order_plan_factory_code = {fac} AND d.i_prod_order_plan_id IN {po} "
        "THEN d.i_prod_order_plan_id END)::bigint AS po, "
        "(CASE WHEN (d.symptom_detail_id, d.symptom_detail_code) IN (SELECT i_symptom_detail_id, i_factory_code "
        "FROM public.t_md_defect_symptom_detail) THEN d.symptom_detail_id END)::bigint AS sy, NULL::bigint AS mt "
        "FROM public.t_process_defect d WHERE {df} AND d.input_type = 'MANUAL' "
        "UNION ALL "
        "SELECT 'part', CASE WHEN {wsk} THEN 'work_station' WHEN {prk} THEN 'process' WHEN {lnk} THEN 'line' END, "
        "(CASE WHEN {wsk} THEN d.workstation_id WHEN {prk} THEN d.process_id WHEN {lnk} THEN d.line_id END)::bigint, "
        "{dt}, d.shift::text, (CASE WHEN d.prod_order_factory_code = {fac} AND d.prod_order_id IN {po} "
        "THEN d.prod_order_id END)::bigint, NULL::bigint, "
        "(CASE WHEN (d.material_id, d.material_factory_code) IN (SELECT i_material_master_id, i_factory_code "
        "FROM public.t_md_material_master) THEN d.material_id END)::bigint "
        "FROM public.t_part_defect d WHERE {df}"
        .format(wsp=wsp, wsk=wsk, prk=prk, lnk=lnk, fac=fac, po=po, dt=FACT_DATE[DEFECT_TABLE],
                df=fact_filter(DEFECT_TABLE, factory)))


def _kg_edge_keys_sql(factory: str, as_of=None) -> str:
    """EXCEPT ALL hai chieu giua kg_edge va _kg_edge_src_sql() tren moi cot; kem so canh theo (nguon, rel, dich) o core
    ('k|') va tinh lai ('r|')."""
    return (
        "WITH k AS MATERIALIZED ({k}), "
        "c AS (SELECT layer AS l, src_type AS st, src_id AS si, rel AS r, dst_type AS dt, dst_id AS di, n_rows AS n, "
        "first_date AS d0, last_date AS d1, time_kind AS tk, bom_level AS lv, shift AS sh, shift_defaulted AS sd, level AS dl "
        "FROM {s}.{te}), "
        "w AS (SELECT {layer}::text AS l, st, si, r, dt, di, n, d0, d1, tk, lv, sh, sd, dl FROM k), "
        "a AS (SELECT * FROM c EXCEPT ALL SELECT * FROM w), b AS (SELECT * FROM w EXCEPT ALL SELECT * FROM c) "
        "SELECT 'n|' || (SELECT count(*) FROM a) || '|' || (SELECT count(*) FROM b) "
        "UNION ALL (SELECT 'a|' || concat_ws(':', {cols}) FROM a ORDER BY 1 LIMIT {n}) "
        "UNION ALL (SELECT 'b|' || concat_ws(':', {cols}) FROM b ORDER BY 1 LIMIT {n}) "
        "UNION ALL (SELECT 'k|' || concat_ws('|', coalesce(st, '<NULL>'), coalesce(r, '<NULL>'), coalesce(dt, '<NULL>')) "
        "|| '|' || count(*) FROM c GROUP BY st, r, dt) "
        "UNION ALL (SELECT 'r|' || st || '|' || r || '|' || dt || '|' || count(*) FROM k GROUP BY st, r, dt)"
        .format(k=_kg_edge_src_sql(factory, as_of=as_of), s=SCHEMA, te=KG_EDGE_TABLE, layer=lr._lit(KG_LAYER), n=STOCK_KEY_SHOW,
                cols=_show_cols(_KG_EDGE_COLS)))


def _kg_parse(rows: list) -> tuple:
    """(chi o core, chi o tinh lai, mau core, mau tinh lai, {khoa: dem core}, {khoa: dem tinh lai}) tu ket qua
    _kg_*_keys_sql. Doc theo tien to dong, khong theo thu tu (UNION ALL khong hua thu tu)."""
    diff, only_c, only_r, cnt_c, cnt_r = (0, 0), [], [], {}, {}
    for x in rows:
        tag, _, rest = x.partition("|")
        if tag == "n":
            a, b = rest.split("|")
            diff = (int(a), int(b))
        elif tag == "a":
            only_c.append(rest)
        elif tag == "b":
            only_r.append(rest)
        elif tag in ("k", "r"):
            key, _, n = rest.rpartition("|")
            (cnt_c if tag == "k" else cnt_r)[key] = int(n)
    return diff[0], diff[1], only_c, only_r, cnt_c, cnt_r


def _kg_daily_in() -> str:
    # Tuple rong -> `rel IN ()` loi cu phap; `false` giu nghia "khong rel nao theo ngay"
    return "rel IN (%s)" % _lits(KG_REL_DAILY) if KG_REL_DAILY else "false"


def _check_kg(db: str, stats, factory: str, bad_type=frozenset(), bad_col=None) -> list:
    """kg_node / kg_edge (B06). Loi cua kho: so nut theo loai khac so dong bang nguon; so canh theo (nguon, rel, dich)
    khac so con noi duoc cha tinh lai doc lap; EXCEPT hai chieu lech; nut/canh gay (cot khoa NULL, n_rows < 1, layer
    la); nut / canh trung khoa; canh tro nut khong ton tai; loai nut / quan he ngoai danh sach.
    B37: khoa trung them (first_date neu rel muc ngay, shift, shift_defaulted); bat bien muc ngay va phep cong nguoc
    ve fact goc o _check_kg_daily."""
    errs = []
    node_sql, edge_sql = _kg_node_keys_sql(factory), _kg_edge_keys_sql(factory, as_of_date(db))
    na, nb, nca, ncb, n_core, n_raw = _kg_parse(_psql(node_sql, db))
    ea, eb, eca, ecb, e_core, e_raw = _kg_parse(_psql(KG_CHECK_PLAN + edge_sql, db))
    for t in sorted(set(n_core) | set(n_raw)):
        log.info("  %s.%s %s: %d nut / nguon %d dong", SCHEMA, KG_NODE_TABLE, t, n_core.get(t, 0), n_raw.get(t, 0))
        if t not in KG_NODE_TYPES:
            errs.append("%s loai nut la %s (%d nut)" % (KG_NODE_TABLE, t, n_core.get(t, 0)))
        elif n_core.get(t, 0) != n_raw.get(t, 0):
            errs.append("%s %s %d nut != bang nguon %d dong" % (KG_NODE_TABLE, t, n_core.get(t, 0), n_raw.get(t, 0)))
    rels = {"|".join(x) for x in KG_RELS}
    for k in sorted(set(e_core) | set(e_raw)):
        log.info("  %s.%s %s: %d canh / tinh lai %d", SCHEMA, KG_EDGE_TABLE, k.replace("|", " "), e_core.get(k, 0),
                 e_raw.get(k, 0))
        if k not in rels:
            errs.append("%s quan he la %s (%d canh)" % (KG_EDGE_TABLE, k.replace("|", " "), e_core.get(k, 0)))
        elif e_core.get(k, 0) != e_raw.get(k, 0):
            errs.append("%s %s %d canh != %d con noi duoc cha (tinh lai doc lap)"
                        % (KG_EDGE_TABLE, k.replace("|", " "), e_core.get(k, 0), e_raw.get(k, 0)))
    for tbl, a, b, ca, cb, cols in ((KG_NODE_TABLE, na, nb, nca, ncb, _KG_NODE_COLS),
                                    (KG_EDGE_TABLE, ea, eb, eca, ecb, _KG_EDGE_COLS)):
        if (a, b) != (0, 0):
            errs.append("%s lech phep tinh lai doc lap (%s): %d dong chi co o core%s; %d dong chi co o raw%s"
                        % (tbl, cols.replace(", ", ":"), a, " (%s)" % ", ".join(ca) if ca else "", b,
                           " (%s)" % ", ".join(cb) if cb else ""))
    r = _psql("SELECT (SELECT count(*) FILTER (WHERE node_type IS NULL OR node_id IS NULL OR layer IS DISTINCT FROM {l}) "
              "|| '|' || count(*) - count(DISTINCT (node_type, node_id)) FROM {s}.{tn}) || '|' || "
              "(SELECT count(*) FILTER (WHERE src_type IS NULL OR src_id IS NULL OR rel IS NULL OR dst_type IS NULL OR "
              "dst_id IS NULL OR n_rows IS NULL OR n_rows < 1 OR layer IS DISTINCT FROM {l}) || '|' || "
              # Canh muc ngay: hai ca cung ngay (hoac ca that / ca mac dinh cung ma) la hai canh hop le -> ngay + ca vao
              # khoa. DISTINCT tren ban ghi coi NULL = NULL nen rel cu (ba cot NULL) giu dung khoa cu.
              # B38: + level — canh loi product va part cung (po, tram, ngay, ca) la hai canh, khong cong lan
              "count(*) - count(DISTINCT (src_type, src_id, rel, dst_type, dst_id, "
              "CASE WHEN {daily} THEN first_date END, shift, shift_defaulted, level)) FROM {s}.{te})"
              .format(s=SCHEMA, tn=KG_NODE_TABLE, te=KG_EDGE_TABLE, l=lr._lit(KG_LAYER), daily=_kg_daily_in()),
              db)[0].split("|")
    node_bad, node_dup, edge_bad, edge_dup = (int(x) for x in r)
    for n, what in ((node_bad, "%s %d nut gay (loai/id NULL hoac layer khac %s)" % (KG_NODE_TABLE, node_bad, KG_LAYER)),
                    (node_dup, "%s trung (node_type, node_id): %d dong thua" % (KG_NODE_TABLE, node_dup)),
                    (edge_bad, "%s %d canh gay (khoa NULL, n_rows NULL/< 1 hoac layer khac %s)"
                     % (KG_EDGE_TABLE, edge_bad, KG_LAYER)),
                    (edge_dup, "%s trung (src_type, src_id, rel, dst_type, dst_id[, first_date muc ngay], shift, "
                               "shift_defaulted, level): %d dong thua" % (KG_EDGE_TABLE, edge_dup))):
        if n:
            errs.append(what)
    # Canh tro nut khong co: theo dung khoa nut (factory, loai, id) — nut cua nha may khac khong tinh
    dang = _psql("WITH d AS (SELECT e.src_type, e.src_id, e.rel, e.dst_type, e.dst_id FROM {s}.{te} e "
                 "WHERE NOT EXISTS (SELECT 1 FROM {s}.{tn} n WHERE n.factory = e.factory AND n.node_type = e.src_type "
                 "AND n.node_id = e.src_id) OR NOT EXISTS (SELECT 1 FROM {s}.{tn} n WHERE n.factory = e.factory "
                 "AND n.node_type = e.dst_type AND n.node_id = e.dst_id)) "
                 "SELECT 'n|' || count(*) FROM d UNION ALL (SELECT 'a|' || concat_ws(':', {cols}) FROM d ORDER BY 1 "
                 "LIMIT {n})".format(s=SCHEMA, te=KG_EDGE_TABLE, tn=KG_NODE_TABLE, n=STOCK_KEY_SHOW,
                                     cols=_show_cols("src_type, src_id, rel, dst_type, dst_id")), db)
    n_dang = sum(int(x[2:]) for x in dang if x.startswith("n|"))
    if n_dang:
        errs.append("%s %d canh tro nut khong ton tai (%s)" % (KG_EDGE_TABLE, n_dang,
                                                              ", ".join(x[2:] for x in dang if x.startswith("a|"))))
    log.info("  %s.%s %d nut, %s.%s %d canh; lech tinh lai doc lap nut %d/%d, canh %d/%d; canh tro nut khong co %d",
             SCHEMA, KG_NODE_TABLE, sum(n_core.values()), SCHEMA, KG_EDGE_TABLE, sum(e_core.values()), na, nb, ea, eb,
             n_dang)
    errs.extend(_check_kg_daily(db, stats, bad_type, factory, bad_col))
    errs.extend(_check_kg_time(db, stats, factory))
    if stats is not None:
        stats.update(kg_nodes=n_core, kg_nodes_src=n_raw, kg_edges=e_core, kg_edges_src=e_raw, kg_node_diff=(na, nb),
                     kg_edge_diff=(ea, eb), kg_broken=(node_bad, edge_bad), kg_dup=(node_dup, edge_dup),
                     kg_dangling=n_dang)
    return errs


def _kg_in(names) -> str:
    # `rel IN (...)` an toan voi tuple rong (IN () loi cu phap) va rel NULL (coalesce -> false)
    return "coalesce(rel IN (%s), false)" % _lits(names) if names else "false"


def _kg_sub(expr: str, a: str) -> str:
    # Thay {a} (bi danh) / {s} (schema) bang .replace, KHONG str.format: bieu thuc / dieu kien co ngoac nhon that
    # (vd so sanh voi mang '{...}') thi format nem KeyError / IndexError giua --check
    return expr.replace("{a}", a).replace("{s}", SCHEMA)


def _kg_fx(col: str) -> str:
    # Cot fact cua khoa cong nguoc: ten cot tran -> f.<cot>; bieu thuc (co {a}, vd noi ghi loi) -> thay bi danh
    return _kg_sub(col, "f") if "{a}" in col else "f." + col


def _kg_rel_cols(fact: str, pairs, where: str) -> set:
    """B40h: cac cot "bang.cot" ma phep cong nguoc cua mot rel KG_EDGE_SUM doc: cot fact cua khoa (ten tran hoac
    {a}.cot trong bieu thuc), {a}.cot cua dieu kien, va cot cua bang phu viet `{s}.<bang> <bi danh>` (vd PO trong
    _KG_PO). Doc tu chinh chuoi dang ky nen rel moi tu dong duoc tinh, khong phai khai tay."""
    cols = set()
    exprs = [where] + [f for _e, f in pairs]
    for _e, f in pairs:
        if "{a}" not in f:
            cols.add("%s.%s" % (fact, f))
    for x in exprs:
        cols.update("%s.%s" % (fact, c) for c in re.findall(r"\{a\}\.(\w+)", x))
        for tbl, al in re.findall(r"\{s\}\.(\w+) (\w+)", x):
            cols.update("%s.%s" % (tbl, c) for c in re.findall(r"\b%s\.(\w+)" % re.escape(al), x))
    return cols


def _check_kg_daily(db: str, stats, bad_type=frozenset(), factory: str = "", bad_col=None) -> list:
    """B37: canh muc ngay (KG_REL_DAILY). Bat bien theo (nha may, rel): rel muc ngay phai first_date NOT NULL,
    last_date = first_date, shift va shift_defaulted NOT NULL; rel khac KHONG duoc mang shift / shift_defaulted.
    Phep cong nguoc (KG_EDGE_SUM): sum(n_rows) cua canh theo khoa cong = count(*) cua fact goc (qua dieu kien "luot nao
    thanh canh") theo khoa do, EXCEPT ALL hai chieu -> lech la SAI; luot fact bi dieu kien loai ra chi dem + log.
    Log so canh / luot / ngay / canh ca mac dinh theo nha may. stats: kg_daily = {"nha may|rel": (canh, sum n_rows,
    so ngay, canh ca mac dinh)}, kg_sum = {rel: (chi o canh, chi o fact, sum n_rows, luot fact, luot fact loai ra)}.
    B38: rel KG_REL_SHIFT_OPTIONAL duoc shift NULL nhung shift_defaulted phai = false (loi khong gom ve ca mac dinh);
    rel KG_REL_LEVEL phai co level trong tap cho phep, rel khac level NULL -> SAI. stats kg_level = {"nha may|rel|level":
    (canh, sum n_rows)}; so dong loi khong thanh canh (chi log) + chuyen lech (SAI tu B38c) o _check_kg_defect.
    B39: bon rel dung may (KG_REL_LOSS) la rel muc ngay ca bat buoc, level NULL; lan dung khong thanh canh + do phu o
    _check_kg_loss (chi log).
    B40a: hai rel xuat kho (KG_REL_MOVE) la rel muc ngay KHONG ca: shift NULL + shift_defaulted false, khac -> SAI; dong
    xuat khong thanh canh + do phu o _check_kg_move (chi log).
    B40b: hai rel NCC (KG_REL_RECEIPT) cung KHONG ca (KG_REL_NO_SHIFT); ncc_kiem_nhap level = ma qc_result trong
    KG_REL_LEVEL; dong nhap / lan kiem khong thanh canh + do phu o _check_kg_receipt (chi log).
    B40c: khieu_nai (level = source) / may_bao_tri (level = ma app_status) KHONG ca; phieu khong thanh canh + do phu o
    _check_kg_claim_maint (chi log).
    B40d1: ncc_dat_mua (KG_REL_PUR) KHONG ca, level NULL, KHONG cong nguoc (chua co fact PO mua — tinh lai doc lap tu
    raw o _kg_edge_src_sql); dong PO mua khong thanh canh + do phu ngay hen ve o _check_kg_pur (chi log)."""
    errs, daily, sums, levels = [], {}, {}, {}
    lv_bad = " OR ".join("(rel = %s AND (level IS NULL OR level NOT IN (%s)))" % (lr._lit(r), _lits(v))
                         for r, v in sorted(KG_REL_LEVEL.items())) or "false"
    rows = _psql("SELECT concat_ws('|', coalesce(factory, '<NULL>'), coalesce(rel, '<NULL>'), count(*), "
                 "count(*) FILTER (WHERE {d} AND (first_date IS NULL OR last_date IS DISTINCT FROM first_date)), "
                 "count(*) FILTER (WHERE {d} AND NOT {ns} AND (shift_defaulted IS NULL OR (shift IS NULL AND NOT {o}) "
                 "OR ({o} AND shift_defaulted))), "
                 "count(*) FILTER (WHERE NOT {d} AND (shift IS NOT NULL OR shift_defaulted IS NOT NULL)), "
                 "coalesce(sum(n_rows) FILTER (WHERE {d}), 0), count(DISTINCT first_date) FILTER (WHERE {d}), "
                 "count(*) FILTER (WHERE {d} AND shift_defaulted), "
                 "count(*) FILTER (WHERE {lb}), count(*) FILTER (WHERE NOT {lr} AND level IS NOT NULL), "
                 "count(*) FILTER (WHERE {d} AND shift IS NULL), "
                 # B40a: rel xuat kho khong co ca -> shift phai NULL va shift_defaulted false; B40b: + rel NCC
                 "count(*) FILTER (WHERE {ns} AND (shift IS NOT NULL OR shift_defaulted IS DISTINCT FROM false))) "
                 "FROM {s}.{te} GROUP BY factory, rel"
                 .format(d=_kg_in(KG_REL_DAILY), o=_kg_in(KG_REL_SHIFT_OPTIONAL), lb=lv_bad, lr=_kg_in(tuple(KG_REL_LEVEL)),
                         ns=_kg_in(KG_REL_NO_SHIFT), s=SCHEMA, te=KG_EDGE_TABLE), db)
    for row in sorted(rows):
        fac, rel, n, n_day, n_sh, n_leak, n_sum, n_days, n_def, n_lv, n_lv_leak, n_sh0, n_ns = row.split("|")
        n, n_day, n_sh, n_leak, n_def = int(n), int(n_day), int(n_sh), int(n_leak), int(n_def)
        n_lv, n_lv_leak, n_sh0, n_ns = int(n_lv), int(n_lv_leak), int(n_sh0), int(n_ns)
        if n_ns:
            errs.append("%s %s %s: %d/%d canh rel %s mang ca (shift phai NULL, shift_defaulted false)"
                        % (KG_EDGE_TABLE, fac, rel, n_ns, n, "NCC" if rel in KG_REL_RECEIPT else "khieu nai / bao tri"
                           if rel in KG_REL_CLAIM_MAINT else "PO mua" if rel in KG_REL_PUR else "xuat kho"))
        if n_day:
            errs.append("%s %s %s: %d/%d canh muc ngay first_date NULL hoac last_date khac first_date"
                        % (KG_EDGE_TABLE, fac, rel, n_day, n))
        if n_sh:
            errs.append("%s %s %s: %d/%d canh muc ngay thieu shift/shift_defaulted (hoac ca mac dinh o rel khong gom ca)"
                        % (KG_EDGE_TABLE, fac, rel, n_sh, n))
        if n_leak:
            errs.append("%s %s %s: %d canh rel khong theo ngay mang shift/shift_defaulted" % (KG_EDGE_TABLE, fac, rel,
                                                                                            n_leak))
        if n_lv:
            errs.append("%s %s %s: %d/%d canh thieu level hoac level ngoai %s" % (KG_EDGE_TABLE, fac, rel, n_lv, n,
                                                                                 "/".join(KG_REL_LEVEL.get(rel, ()))))
        if n_lv_leak:
            errs.append("%s %s %s: %d canh rel khong phai loi mang level" % (KG_EDGE_TABLE, fac, rel, n_lv_leak))
        if rel in KG_REL_DAILY:
            daily["%s|%s" % (fac, rel)] = (n, int(n_sum), int(n_days), n_def)
            # B40b: rel NCC xet TRUOC KG_REL_LEVEL — ncc_kiem_nhap co level (ma QC) nhung khong dem dong loi
            what = ("dong nhap mua (n_rows, KHONG phai so luong)" if rel == "ncc_giao_vat_tu"
                    else "lan kiem (n_rows, KHONG phai so luong)" if rel == "ncc_kiem_nhap"
                    # B40c: xet TRUOC KG_REL_LEVEL nhu ncc_kiem_nhap (co level nhung khong dem dong loi)
                    else "phieu khieu nai (n_rows, KHONG phai ng_qty)" if rel == "khieu_nai"
                    else "phieu bao tri (n_rows)" if rel == "may_bao_tri"
                    else "dong PO mua theo ngay dat (n_rows, KHONG phai so luong dat)" if rel in KG_REL_PUR
                    else "dong loi (n_rows, KHONG phai so luong loi)" if rel in KG_REL_LEVEL
                    else "lan dung (n_rows, KHONG phai phut)" if rel in KG_REL_LOSS
                    else "dong xuat (n_rows, KHONG phai so luong)" if rel in KG_REL_MOVE
                    else "luot quet (n_rows, KHONG phai san luong)")
            log.info("  %s.%s %s %s (muc ngay): %d canh, %s %s, %s ngay, %d canh ca mac dinh, %d canh ca NULL", SCHEMA,
                     KG_EDGE_TABLE, fac, rel, n, n_sum, what, n_days, n_def, n_sh0)
    if KG_REL_LEVEL:
        for row in sorted(_psql("SELECT concat_ws('|', coalesce(factory, '<NULL>'), rel, coalesce(level, '<NULL>'), "
                                "count(*), sum(n_rows)) FROM {s}.{te} WHERE {lr} GROUP BY factory, rel, level"
                                .format(s=SCHEMA, te=KG_EDGE_TABLE, lr=_kg_in(tuple(KG_REL_LEVEL))), db)):
            fac, rel, lv, n, n_sum = row.split("|")
            levels["%s|%s|%s" % (fac, rel, lv)] = (int(n), int(n_sum))
            log.info("  %s.%s %s %s level=%s: %s canh, %s %s", SCHEMA, KG_EDGE_TABLE, fac, rel, lv, n, n_sum,
                     "lan kiem (ma qc_result MES, khong suy dat/khong dat)" if rel == "ncc_kiem_nhap"
                     else "phieu khieu nai (level = source, khong cong ng_qty giua source)" if rel == "khieu_nai"
                     else "phieu bao tri (ma app_status MES giu nguyen)" if rel == "may_bao_tri" else "dong loi")
    for rel, fact, pairs, where in KG_EDGE_SUM:
        # B40b: fact nguon co cot lech kieu (da la loi o check_db) -> bo phep cong nguoc nhu _check_inspection: EXCEPT
        # bigint/text se vang loi psql ma chu loi khac nhau giua hai che do phien (B05r). B40h: chi bo khi cot lech nam
        # trong khoa / dieu kien cua rel (bad_col); bad_col None (goi cu chi co bad_type) -> coi ca bang lech. Bo cong
        # nguoc la SAI: phep kiem chinh cua rel khong chay thi khong duoc DAT
        hit = sorted(_kg_rel_cols(fact, pairs, where) & set(bad_col)) if bad_col is not None else (
            [fact] if fact in bad_type else [])
        if hit:
            errs.append("%s rel %s bo cong nguoc ve %s: cot lech kieu %s" % (KG_EDGE_TABLE, rel, fact, ", ".join(hit)))
            continue
        ek = ", ".join(e for e, _f in pairs)
        fk = ", ".join("%s AS %s" % (_kg_fx(f), e) for e, f in pairs)
        fg = ", ".join(_kg_fx(f) for _e, f in pairs)
        w = _kg_sub(where, "f")
        try:
            r = _psql("WITH e AS (SELECT {ek}, sum(n_rows) AS n FROM {s}.{te} WHERE rel = {rel} GROUP BY {ek}), "
                      "f AS (SELECT {fk}, count(*) AS n FROM {s}.{fact} f WHERE {w} GROUP BY {fg}), "
                      "a AS (SELECT * FROM e EXCEPT ALL SELECT * FROM f), b AS (SELECT * FROM f EXCEPT ALL SELECT * FROM e) "
                      "SELECT 'n|' || (SELECT count(*) FROM a) || '|' || (SELECT count(*) FROM b) || '|' || "
                      "(SELECT coalesce(sum(n), 0) FROM e) || '|' || (SELECT coalesce(sum(n), 0) FROM f) || '|' || "
                      "(SELECT count(*) FROM {s}.{fact} f WHERE NOT coalesce(({w}), false)) "
                      "UNION ALL (SELECT 'a|' || concat_ws(':', {ca}) FROM a ORDER BY 1 LIMIT {k}) "
                      "UNION ALL (SELECT 'b|' || concat_ws(':', {ca}) FROM b ORDER BY 1 LIMIT {k})"
                      .format(ek=ek, fk=fk, fg=fg, s=SCHEMA, te=KG_EDGE_TABLE, rel=lr._lit(rel), fact=lr._q(fact), w=w,
                              ca=_show_cols(ek + ", n"), k=STOCK_KEY_SHOW), db)
        except CoreError as e:
            errs.append("%s %s: khong cong nguoc duoc ve %s (%s)" % (KG_EDGE_TABLE, rel, fact, str(e)[-200:]))
            continue
        head = [x for x in r if x.startswith("n|")][0].split("|")[1:]
        a, b, n_e, n_f, n_out = (int(x) for x in head)
        sums[rel] = (a, b, n_e, n_f, n_out)
        log.info("  %s.%s %s cong nguoc theo (%s): sum(n_rows) %d / %s.%s %d dong (loai ra %d dong: khong thoa dieu "
                 "kien canh); lech %d/%d", SCHEMA, KG_EDGE_TABLE, rel, ek, n_e, SCHEMA, fact, n_f, n_out, a, b)
        if (a, b) != (0, 0):
            errs.append("%s %s cong nguoc sum(n_rows) theo (%s) != count(*) %s: %d nhom chi o canh%s; %d nhom chi o fact%s"
                        % (KG_EDGE_TABLE, rel, ek, fact, a,
                           " (%s)" % ", ".join(x[2:] for x in r if x.startswith("a|")) if a else "", b,
                           " (%s)" % ", ".join(x[2:] for x in r if x.startswith("b|")) if b else ""))
    if stats is not None:
        stats.update(kg_daily=daily, kg_sum=sums, kg_level=levels)
    errs.extend(_check_kg_defect(db, stats))
    _check_kg_loss(db, stats)
    _check_kg_move(db, stats)
    _check_kg_receipt(db, stats)
    _check_kg_claim_maint(db, stats, factory)
    _check_kg_pur(db, stats, factory)
    return errs


# B39: rel dung may co ty le lan dung hop le thanh canh duoi nguong nay (%) -> WARNING do phu (khong SAI): DJVN gan
# nhu khong ghi dung may (raw 27/09: 54 lan, 0 co nguyen nhan, 0 dung chuyen), TMS chi ~8% lan dung may co nguyen nhan
KG_LOSS_COVER_WARN = 50.0


def _check_kg_loss(db: str, stats) -> None:
    """B39: CHI LOG (khong SAI) lan dung khong thanh canh, theo ly do, va do phu tung rel dung may:
      * is_valid false theo invalid_reason (am / qua 24 gio — luat 20/09) hoac is_valid NULL -> khong canh;
      * hop le ma scope none (khong bang con nao) -> khong canh;
      * machine: khong may noi duoc (may mo coi / nha may khac) -> khong canh nao; co may ma khong chuyen -> khong
        may_dung (van may_dung_vi); khong nguyen nhan noi duoc -> khong may_dung_vi. "Chuyen" cua lan dung may =
        line_id cua fact_loss_time = coalesce(chuyen cua may, chuyen cua tram ghi dung chuyen) nhu core_40 — lan dung
        co ca hai bang con ma may khong gan chuyen thi lay chuyen cua tram; may doi chuyen thi theo chuyen HIEN TAI;
      * production: PO noi duoc = (po_factory_code, po_id) nhu _KG_PO (B39 vong 2);
      * production: khong chuyen -> khong canh nao; khong PO noi duoc -> khong line_dung; khong nguyen nhan -> khong
        line_dung_vi.
    Do phu = lan dung thanh canh / lan dung hop le CUNG scope; < KG_LOSS_COVER_WARN% hoac scope khong co lan dung nao
    -> WARNING. stats kg_loss = {invalid: {ly do: n}, none, machine, production, no_eq, no_line_m, no_cause_m,
    no_line_p, no_po, no_cause_p, cover: {rel: (lan dung thanh canh, lan dung hop le cua scope)}}."""
    conds = {rel: _kg_sub(w, "f") for rel, _f, _p, w in KG_EDGE_SUM if rel in KG_REL_LOSS}
    ok, eq, line, cause, po = (_kg_sub(x, "f") for x in ("{a}.is_valid", _KG_LOSS_EQ, _KG_LOSS_LINE, _KG_LOSS_CAUSE,
                                                         _KG_PO))
    m, p = "%s AND f.scope = 'machine'" % ok, "%s AND f.scope = 'production'" % ok
    try:
        inv = _psql("SELECT coalesce(invalid_reason, '<NULL>') || '|' || count(*) FROM {s}.{t} f "
                    "WHERE NOT coalesce(f.is_valid, false) GROUP BY invalid_reason".format(s=SCHEMA, t=LOSS_TABLE), db)
        r = _psql("SELECT concat_ws('|', count(*) FILTER (WHERE {ok} AND f.scope = 'none'), count(*) FILTER (WHERE {m}), "
                  "count(*) FILTER (WHERE {p}), count(*) FILTER (WHERE {m} AND NOT ({eq})), "
                  "count(*) FILTER (WHERE {m} AND {eq} AND NOT ({line})), "
                  "count(*) FILTER (WHERE {m} AND {eq} AND NOT ({cause})), count(*) FILTER (WHERE {p} AND NOT ({line})), "
                  "count(*) FILTER (WHERE {p} AND {line} AND NOT coalesce(({po}), false)), "
                  "count(*) FILTER (WHERE {p} AND {line} AND NOT ({cause})), {n}) FROM {s}.{t} f"
                  .format(ok=ok, m=m, p=p, eq=eq, line=line, cause=cause, po=po, s=SCHEMA, t=LOSS_TABLE,
                          n=", ".join("count(*) FILTER (WHERE coalesce((%s), false))" % conds.get(rel, "false")
                                      for rel in KG_REL_LOSS)), db)[0].split("|")
    except CoreError as e:
        log.warning("  %s.%s: khong dem duoc lan dung ngoai graph (%s)", SCHEMA, KG_EDGE_TABLE, str(e)[-200:])
        return
    invalid = {}
    for x in inv:
        k, _, v = x.rpartition("|")
        invalid[k] = int(v)
    none, n_m, n_p, no_eq, no_line_m, no_cause_m, no_line_p, no_po, no_cause_p = (int(x) for x in r[:9])
    cover = {}
    for rel, x in zip(KG_REL_LOSS, r[9:]):
        cover[rel] = (int(x), n_m if KG_LOSS_SCOPE.get(rel) == "machine" else n_p)
    log.info("  %s.%s dung may -> graph: loai ra is_valid=false %s, hop le scope none %d; machine hop le %d (khong may "
             "noi duoc %d, co may khong chuyen %d, co may khong nguyen nhan %d); production hop le %d (khong chuyen %d, "
             "khong PO noi duoc %d, khong nguyen nhan %d)", SCHEMA, KG_EDGE_TABLE,
             ", ".join("%s %d dong" % (k, v) for k, v in sorted(invalid.items())) or "0",
             none, n_m, no_eq, no_line_m, no_cause_m, n_p, no_line_p, no_po, no_cause_p)
    for rel in KG_REL_LOSS:
        n_ok, base = cover[rel]
        pct = 100.0 * n_ok / base if base else 0.0
        log.info("  %s.%s %s do phu: %d/%d lan dung hop le cung scope (%.1f%%)", SCHEMA, KG_EDGE_TABLE, rel, n_ok,
                 base, pct)
        if not base or pct < KG_LOSS_COVER_WARN:
            log.warning("  %s.%s %s do phu thap: %d/%d lan dung hop le (%.1f%%) — MES ghi it, KHONG phai kho hong",
                        SCHEMA, KG_EDGE_TABLE, rel, n_ok, base, pct)
    if stats is not None:
        stats["kg_loss"] = dict(invalid=invalid, none=none, machine=n_m, production=n_p, no_eq=no_eq,
                                no_line_m=no_line_m, no_cause_m=no_cause_m, no_line_p=no_line_p, no_po=no_po,
                                no_cause_p=no_cause_p, cover=cover)


# B40a: rel xuat kho co ty le dong xuat SX thanh canh duoi nguong nay (%) -> WARNING do phu (khong SAI)
KG_MOVE_COVER_WARN = 50.0


def _check_kg_move(db: str, stats) -> None:
    """B40a: CHI LOG (khong SAI) dong xuat cho san xuat (kind 'GI', move_type 'production') khong thanh canh, theo ly
    do — moi ly do dem DOC LAP tren tap dong xuat SX (mot dong co the thieu nhieu thu):
      * khong ngay / vat tu khong noi duoc danh muc -> khong canh nao;
      * PO: khong noi duoc raw (po_id NULL — ke hoach khong ghi PO hoac PO mo coi), PO nha may khac (po_factory_code
        khac nha may cua DB — id trung giua nha may), PO co trong raw nhung khong trong fact_production_order (DELETED /
        truoc moc go-live) -> khong po_nhan_vat_tu;
      * chuyen khong noi duoc danh muc -> khong line_nhan_vat_tu.
    Kem so dong xuat BAN (shipping) de nguoi doc biet phan xuat khong bao gio vao graph. Do phu = dong thanh canh /
    dong xuat SX; < KG_MOVE_COVER_WARN% -> WARNING. stats kg_move = {gi_prod, gi_ship, no_date, no_material, no_po,
    po_other_factory, po_not_live, no_line, cover: {rel: (dong thanh canh, dong xuat SX)}}."""
    conds = {rel: _kg_sub(w, "f") for rel, _f, _p, w in KG_EDGE_SUM if rel in KG_REL_MOVE}
    base = "f.kind = 'GI' AND f.move_type = 'production'"
    try:
        r = _psql("SELECT concat_ws('|', count(*) FILTER (WHERE {b}), "
                  "count(*) FILTER (WHERE f.kind = 'GI' AND f.move_type = 'shipping'), "
                  "count(*) FILTER (WHERE {b} AND f.date IS NULL), "
                  "count(*) FILTER (WHERE {b} AND f.material_code IS NULL), "
                  "count(*) FILTER (WHERE {b} AND f.po_id IS NULL), "
                  "count(*) FILTER (WHERE {b} AND f.po_id IS NOT NULL AND f.po_factory_code IS DISTINCT FROM f.factory), "
                  "count(*) FILTER (WHERE {b} AND f.po_id IS NOT NULL AND f.po_factory_code = f.factory AND f.po_id NOT IN "
                  "(SELECT c.po_id FROM {s}.fact_production_order c WHERE c.po_id IS NOT NULL)), "
                  "count(*) FILTER (WHERE {b} AND f.line_code IS NULL), {n}) FROM {s}.{t} f"
                  .format(b=base, s=SCHEMA, t=MOVE_TABLE,
                          n=", ".join("count(*) FILTER (WHERE coalesce((%s), false))" % conds.get(rel, "false")
                                      for rel in KG_REL_MOVE)), db)[0].split("|")
    except CoreError as e:
        log.warning("  %s.%s: khong dem duoc dong xuat ngoai graph (%s)", SCHEMA, KG_EDGE_TABLE, str(e)[-200:])
        return
    n, n_ship, no_date, no_mat, no_po, po_other, po_dead, no_line = (int(x) for x in r[:8])
    cover = {rel: (int(x), n) for rel, x in zip(KG_REL_MOVE, r[8:])}
    log.info("  %s.%s xuat kho -> graph: %d dong xuat SX (xuat ban %d dong khong vao graph); loai ra: khong ngay %d, "
             "vat tu khong noi duoc %d, khong PO %d, PO nha may khac %d, PO DELETED/truoc moc %d, chuyen khong noi duoc "
             "%d", SCHEMA, KG_EDGE_TABLE, n, n_ship, no_date, no_mat, no_po, po_other, po_dead, no_line)
    for rel in KG_REL_MOVE:
        n_ok, _n = cover[rel]
        pct = 100.0 * n_ok / n if n else 0.0
        log.info("  %s.%s %s do phu: %d/%d dong xuat SX (%.1f%%)", SCHEMA, KG_EDGE_TABLE, rel, n_ok, n, pct)
        if not n or pct < KG_MOVE_COVER_WARN:
            log.warning("  %s.%s %s do phu thap: %d/%d dong xuat SX (%.1f%%) — MES ghi thieu, KHONG phai kho hong",
                        SCHEMA, KG_EDGE_TABLE, rel, n_ok, n, pct)
    if stats is not None:
        stats["kg_move"] = dict(gi_prod=n, gi_ship=n_ship, no_date=no_date, no_material=no_mat, no_po=no_po,
                                po_other_factory=po_other, po_not_live=po_dead, no_line=no_line, cover=cover)


# B40b: rel NCC co ty le dong nhap mua / lan kiem nhap mua thanh canh duoi nguong nay (%) -> WARNING do phu (khong SAI)
KG_RECEIPT_COVER_WARN = 50.0


def _check_kg_receipt(db: str, stats) -> None:
    """B40b: CHI LOG (khong SAI) dong nhap / lan kiem khong thanh canh NCC -> vat tu, theo ly do — moi ly do dem DOC
    LAP tren tap goc (mot dong co the thieu nhieu thu):
      * ncc_giao_vat_tu, tap goc = dong GR move_type 'purchase': khong ngay / vat tu khong noi duoc / NCC khong noi
        duoc. Kem so dong RT mua (RETURN / CANCEL RETURN — tra / huy nhap, KHONG bao gio la canh NCC giao);
      * ncc_kiem_nhap, tap goc = lan kiem inspect_kind 'plan' move_type 'purchase': khong ngay / vat tu / NCC khong noi
        duoc, qc_result NULL, qc_result ngoai ba ma KG_REL_LEVEL (in tung ma — khong doan nghia). Kem so lan kiem theo
        nhan (khong ke hoach -> khong biet nhap mua hay SX, khong vao graph).
    Do phu = dong thanh canh / tap goc; < KG_RECEIPT_COVER_WARN% hoac tap goc rong -> WARNING. stats kg_receipt =
    {gr, rt, gr_no_date, gr_no_material, gr_no_partner, qc, qc_label, qc_no_date, qc_no_material, qc_no_partner,
    qc_null, qc_odd: {ma: n}, cover: {rel: (thanh canh, tap goc)}}."""
    conds = {rel: _kg_sub(w, "f") for rel, _f, _p, w in KG_EDGE_SUM if rel in KG_REL_RECEIPT}
    gb = "f.kind = 'GR' AND f.move_type = 'purchase'"
    qb = "f.inspect_kind = 'plan' AND f.move_type = 'purchase'"
    ok_qc = _lits(KG_REL_LEVEL.get("ncc_kiem_nhap", ()))
    try:
        g = _psql("SELECT concat_ws('|', count(*) FILTER (WHERE {b}), "
                  "count(*) FILTER (WHERE f.kind = 'RT' AND f.move_type = 'purchase'), "
                  "count(*) FILTER (WHERE {b} AND f.date IS NULL), count(*) FILTER (WHERE {b} AND f.material_code IS NULL), "
                  "count(*) FILTER (WHERE {b} AND f.partner_id IS NULL), "
                  "count(*) FILTER (WHERE coalesce(({c}), false))) FROM {s}.{t} f"
                  .format(b=gb, c=conds.get("ncc_giao_vat_tu", "false"), s=SCHEMA, t=MOVE_TABLE), db)[0].split("|")
        q = _psql("SELECT concat_ws('|', count(*) FILTER (WHERE {b}), count(*) FILTER (WHERE f.inspect_kind = 'label'), "
                  "count(*) FILTER (WHERE {b} AND f.date IS NULL), count(*) FILTER (WHERE {b} AND f.material_code IS NULL), "
                  "count(*) FILTER (WHERE {b} AND f.partner_id IS NULL), count(*) FILTER (WHERE {b} AND f.qc_result IS NULL), "
                  "count(*) FILTER (WHERE coalesce(({c}), false))) FROM {s}.{t} f"
                  .format(b=qb, c=conds.get("ncc_kiem_nhap", "false"), s=SCHEMA, t=INSP_TABLE), db)[0].split("|")
        odd_rows = _psql("SELECT f.qc_result || '|' || count(*) FROM {s}.{t} f WHERE {b} AND f.qc_result IS NOT NULL "
                         "AND f.qc_result NOT IN ({ok}) GROUP BY f.qc_result".format(b=qb, ok=ok_qc, s=SCHEMA,
                                                                                    t=INSP_TABLE), db)
    except CoreError as e:
        log.warning("  %s.%s: khong dem duoc dong nhap / kiem ngoai graph (%s)", SCHEMA, KG_EDGE_TABLE, str(e)[-200:])
        return
    n_gr, n_rt, gr_nd, gr_nm, gr_np, gr_ok = (int(x) for x in g)
    n_qc, n_lb, qc_nd, qc_nm, qc_np, qc_null, qc_ok = (int(x) for x in q)
    odd = {}
    for x in odd_rows:
        k, _, v = x.rpartition("|")
        odd[k] = int(v)
    log.info("  %s.%s nhap mua -> graph: %d dong GR mua (RT mua %d dong tra/huy nhap KHONG vao canh NCC); loai ra: "
             "khong ngay %d, vat tu khong noi duoc %d, NCC khong noi duoc %d", SCHEMA, KG_EDGE_TABLE, n_gr, n_rt, gr_nd,
             gr_nm, gr_np)
    log.info("  %s.%s kiem nhap mua -> graph: %d lan kiem theo ke hoach mua (theo nhan %d lan khong vao graph); loai "
             "ra: khong ngay %d, vat tu khong noi duoc %d, NCC khong noi duoc %d, qc_result NULL %d, qc_result la %s",
             SCHEMA, KG_EDGE_TABLE, n_qc, n_lb, qc_nd, qc_nm, qc_np, qc_null,
             ", ".join("%s %d lan" % (k, v) for k, v in sorted(odd.items())) or "0")
    if odd:
        log.warning("  %s.%s ncc_kiem_nhap: qc_result ngoai %s — khong thanh canh, cho chu san pham dat nghia: %s",
                    SCHEMA, KG_EDGE_TABLE, "/".join(KG_REL_LEVEL.get("ncc_kiem_nhap", ())),
                    ", ".join("%s %d lan" % (k, v) for k, v in sorted(odd.items())))
    cover = {"ncc_giao_vat_tu": (gr_ok, n_gr), "ncc_kiem_nhap": (qc_ok, n_qc)}
    for rel in KG_REL_RECEIPT:
        n_ok, base = cover[rel]
        pct = 100.0 * n_ok / base if base else 0.0
        what = "dong GR mua" if rel == "ncc_giao_vat_tu" else "lan kiem nhap mua"
        log.info("  %s.%s %s do phu: %d/%d %s (%.1f%%)", SCHEMA, KG_EDGE_TABLE, rel, n_ok, base, what, pct)
        if not base or pct < KG_RECEIPT_COVER_WARN:
            log.warning("  %s.%s %s do phu thap: %d/%d %s (%.1f%%) — MES ghi thieu, KHONG phai kho hong",
                        SCHEMA, KG_EDGE_TABLE, rel, n_ok, base, what, pct)
    if stats is not None:
        stats["kg_receipt"] = dict(gr=n_gr, rt=n_rt, gr_no_date=gr_nd, gr_no_material=gr_nm, gr_no_partner=gr_np,
                                   qc=n_qc, qc_label=n_lb, qc_no_date=qc_nd, qc_no_material=qc_nm, qc_no_partner=qc_np,
                                   qc_null=qc_null, qc_odd=odd, cover=cover)


# B40c: rel khieu nai / bao tri co ty le phieu thanh canh duoi nguong nay (%) -> WARNING do phu (khong SAI)
KG_CLAIM_MAINT_COVER_WARN = 50.0


def _kg_claim_cross_sql(factory: str, cond: str) -> str:
    """B40c3: dem tu RAW (ba nhanh _CLAIM_RAW + _claim_live nhu _kg_claim_maint_src_sql) theo nha may x source, phieu co
    dich (iqc: linh kien part_*, nguon khac: vat tu) hoac doi tac ghi ma nha may KHAC nha may cua phieu, va trong do bao
    nhieu phieu van thanh canh (noi core theo (source, src_id, nha may), `cond` = dieu kien canh khieu_nai tren bi danh
    f). Khac = id co VA ma khac sau upper(btrim) va khong rong; id co ma ma NULL dem RIENG — NULL khong phai "nha may
    khac", gop vao se thoi phong so. B40g6(2): ma lech DANG ('fac01', 'FAC01 ', '' — khac chuoi nhung cung nha may sau
    upper(btrim), hoac rong) cung dem RIENG: la loi go cua MES, khong phai tro sang nha may kia. Ba nhom dem doc lap
    tren dich va doi tac. Dong ra: nha may|source|khac|khac thanh canh|ma NULL|ma NULL thanh canh|lech dang|lech dang
    thanh canh."""
    r = " UNION ALL ".join(
        "SELECT {s}::text AS s, {key}::bigint AS id, i_factory_code::text AS fac, ({tid})::bigint AS ti, "
        "({tf})::text AS tf, ({pid})::bigint AS pi, ({pf})::text AS pf {frm}"
        .format(s=lr._lit(s), key=key, tid=kid if s == "iqc" else mid, tf=kf if s == "iqc" else mf, pid=pid, pf=pf,
                frm=_claim_live(tbl, factory))
        for s, tbl, key, _ds, _cd, _dd, _cl, _q, mid, mf, pid, pf, kid, kf, _st, _cs, _tx in _CLAIM_RAW)
    return ("WITH r AS MATERIALIZED ({r}), x AS (SELECT r.*, "
            "((r.ti IS NOT NULL AND r.tf IS NOT NULL AND upper(btrim(r.tf)) NOT IN (upper(btrim(r.fac)), '')) "
            "OR (r.pi IS NOT NULL AND r.pf IS NOT NULL AND upper(btrim(r.pf)) NOT IN (upper(btrim(r.fac)), ''))) AS khac, "
            "((r.ti IS NOT NULL AND r.tf IS NULL) OR (r.pi IS NOT NULL AND r.pf IS NULL)) AS nul, "
            "((r.ti IS NOT NULL AND r.tf IS DISTINCT FROM r.fac AND upper(btrim(r.tf)) IN (upper(btrim(r.fac)), '')) "
            "OR (r.pi IS NOT NULL AND r.pf IS DISTINCT FROM r.fac AND upper(btrim(r.pf)) IN (upper(btrim(r.fac)), ''))) "
            "AS lech FROM r) "
            "SELECT concat_ws('|', x.fac, x.s, count(*) FILTER (WHERE x.khac), "
            "count(*) FILTER (WHERE x.khac AND coalesce(({c}), false)), count(*) FILTER (WHERE x.nul), "
            "count(*) FILTER (WHERE x.nul AND coalesce(({c}), false)), count(*) FILTER (WHERE x.lech), "
            "count(*) FILTER (WHERE x.lech AND coalesce(({c}), false))) FROM x "
            "LEFT JOIN {sc}.{t} f ON f.source = x.s AND f.src_id = x.id AND f.factory = x.fac "
            "GROUP BY x.fac, x.s".format(r=r, c=cond, sc=SCHEMA, t=CLAIM_TABLE))


def _check_kg_claim_maint(db: str, stats, factory: str = "") -> None:
    """B40c: CHI LOG (khong SAI) phieu khieu nai / bao tri khong thanh canh, theo ly do — moi ly do dem DOC LAP tren tap
    goc (mot phieu co the thieu nhieu thu), theo nha may:
      * khieu_nai, tap goc = moi phieu fact_quality_claim, theo source: khong ngay / vat tu khong noi duoc / doi tac khong
        noi duoc (no_material = dich KG_CLAIM_DST NULL: iqc tinh theo linh kien part_id, B40c2). Kem so phieu
        claim_before_go_live va so phieu do VAN thanh canh (luat C: khong cat).
      * may_bao_tri, tap goc = moi phieu fact_maintenance: khong ngay lam / ngay sau anh chup (is_future — ke hoach) /
        khong ra may (bang noi hoac may mo coi) / co may ma may khong gan chuyen / app_status NULL / app_status ngoai
        bon ma KG_REL_LEVEL (in tung ma — khong doan nghia).
    Do phu = phieu thanh canh / tap goc theo (nha may, rel); < KG_CLAIM_MAINT_COVER_WARN% hoac tap goc rong -> WARNING.
    stats kg_claim_maint = {claim: {"nha may|source": {n, no_date, no_material, no_partner, before_go_live, ok,
    ok_before}}, maint: {nha may: {n, no_date, future, no_equipment, no_line, status_null, status_odd: {ma: n}, ok}},
    cover: {"nha may|rel": (phieu thanh canh, tap goc)}, cross: {"nha may|source": {other, other_edge, null_code,
    null_edge, odd_code, odd_edge}}} — cross (B40c3) dem tu raw bang _kg_claim_cross_sql, chi khi biet nha may."""
    conds = {rel: _kg_sub(w, "f") for rel, _f, _p, w in KG_EDGE_SUM if rel in KG_REL_CLAIM_MAINT}
    ok_st = _lits(KG_REL_LEVEL.get("may_bao_tri", ()))
    try:
        c = _psql("SELECT concat_ws('|', coalesce(f.factory, '<NULL>'), coalesce(f.source, '<NULL>'), count(*), "
                  "count(*) FILTER (WHERE f.date IS NULL), count(*) FILTER (WHERE {dst} IS NULL), "
                  "count(*) FILTER (WHERE f.partner_id IS NULL), count(*) FILTER (WHERE f.claim_before_go_live), "
                  "count(*) FILTER (WHERE coalesce(({c}), false)), "
                  "count(*) FILTER (WHERE coalesce(({c}), false) AND f.claim_before_go_live)) FROM {s}.{t} f "
                  "GROUP BY f.factory, f.source"
                  # B40c2: "vat tu khong noi duoc" = dich canh (iqc: linh kien) khong noi duoc, cung bieu thuc canh
                  .format(c=conds.get("khieu_nai", "false"), dst=_kg_sub(KG_CLAIM_DST, "f"), s=SCHEMA,
                          t=CLAIM_TABLE), db)
        m = _psql("SELECT concat_ws('|', coalesce(f.factory, '<NULL>'), count(*), count(*) FILTER (WHERE f.date IS NULL), "
                  "count(*) FILTER (WHERE f.is_future), count(*) FILTER (WHERE f.equipment_code IS NULL), "
                  "count(*) FILTER (WHERE f.equipment_code IS NOT NULL AND f.line_id IS NULL), "
                  "count(*) FILTER (WHERE f.app_status IS NULL), count(*) FILTER (WHERE coalesce(({c}), false))) "
                  "FROM {s}.{t} f GROUP BY f.factory".format(c=conds.get("may_bao_tri", "false"), s=SCHEMA, t=PM_TABLE),
                  db)
        odd_rows = _psql("SELECT concat_ws('|', coalesce(f.factory, '<NULL>'), f.app_status, count(*)) FROM {s}.{t} f "
                         "WHERE f.app_status IS NOT NULL AND f.app_status NOT IN ({ok}) GROUP BY f.factory, f.app_status"
                         .format(ok=ok_st, s=SCHEMA, t=PM_TABLE), db)
    except CoreError as e:
        log.warning("  %s.%s: khong dem duoc phieu khieu nai / bao tri ngoai graph (%s)", SCHEMA, KG_EDGE_TABLE,
                    str(e)[-200:])
        return
    # B40c3: _claim_live loc theo nha may -> khong biet nha may thi khong co tap raw de dem. B40g6(1): try RIENG — cau
    # doc raw (ep ::bigint) hong thi chi mat phan "nha may khac", log claim / maint / do phu o tren van in
    try:
        x_rows = _psql(_kg_claim_cross_sql(factory, conds.get("khieu_nai", "false")), db) if factory else []
    except CoreError as e:
        log.warning("  %s.%s: khong dem duoc phieu khieu nai tro danh muc nha may khac (%s)", SCHEMA, KG_EDGE_TABLE,
                    str(e)[-200:])
        x_rows = []
    # Tap goc rong (bang khong co dong nao) -> GROUP BY khong ra dong, do phu phai van in 0/0 + WARNING: dung san
    # khoa cho nha may cua DB (factory) truoc vong lap
    claim, maint = {}, {}
    cover = {"%s|%s" % (factory, rel): (0, 0) for rel in KG_REL_CLAIM_MAINT} if factory else {}
    for row in sorted(c):
        fac, src, *v = row.split("|")
        n, nd, nm, npa, nb, ok, okb = (int(x) for x in v)
        claim["%s|%s" % (fac, src)] = dict(n=n, no_date=nd, no_material=nm, no_partner=npa, before_go_live=nb, ok=ok,
                                          ok_before=okb)
        k = cover.setdefault("%s|khieu_nai" % fac, (0, 0))
        cover["%s|khieu_nai" % fac] = (k[0] + ok, k[1] + n)
        log.info("  %s.%s khieu nai -> graph %s %s: %d/%d phieu thanh canh; loai ra: khong ngay %d, vat tu khong noi duoc "
                 "%d, doi tac khong noi duoc %d; claim_before_go_live %d phieu (%d van thanh canh — luat C)", SCHEMA,
                 KG_EDGE_TABLE, fac, src, ok, n, nd, nm, npa, nb, okb)
    # B40c3: phieu tro danh muc nha may khac — core noi theo (id, ma nha may ghi tren phieu) nen van co the thanh canh
    # toi nut cua nha may kia; chi log de chu san pham quyet (so MES ghi, khong phai loi kho)
    cross = {}
    for row in sorted(x_rows):
        fac, src, *v = row.split("|")
        oth, oth_e, nul, nul_e, odd_c, odd_e = (int(x) for x in v)
        cross["%s|%s" % (fac, src)] = dict(other=oth, other_edge=oth_e, null_code=nul, null_edge=nul_e,
                                           odd_code=odd_c, odd_edge=odd_e)
        log.info("  %s.%s khieu nai %s %s: %d phieu co %s / doi tac ghi ma nha may khac (%d van thanh canh); %d phieu "
                 "co id ma ma nha may NULL (%d van thanh canh); %d phieu ma nha may lech dang (chu thuong / dau cach / "
                 "rong, %d van thanh canh)", SCHEMA, KG_EDGE_TABLE, fac, src, oth,
                 "linh kien" if src == "iqc" else "vat tu", oth_e, nul, nul_e, odd_c, odd_e)
    odd = {}
    for row in odd_rows:
        fac, code, v = row.split("|")
        odd.setdefault(fac, {})[code] = int(v)
    for row in sorted(m):
        fac, *v = row.split("|")
        n, nd, fu, ne, nl, sn, ok = (int(x) for x in v)
        so = odd.get(fac, {})
        maint[fac] = dict(n=n, no_date=nd, future=fu, no_equipment=ne, no_line=nl, status_null=sn, status_odd=so, ok=ok)
        cover["%s|may_bao_tri" % fac] = (ok, n)
        log.info("  %s.%s bao tri -> graph %s: %d/%d phieu thanh canh; loai ra: khong ngay lam %d, ngay sau anh chup "
                 "(is_future) %d, khong ra may %d, may khong gan chuyen %d, app_status NULL %d, app_status la %s", SCHEMA,
                 KG_EDGE_TABLE, fac, ok, n, nd, fu, ne, nl, sn,
                 ", ".join("%s %d phieu" % (k, x) for k, x in sorted(so.items())) or "0")
        if so:
            log.warning("  %s.%s %s may_bao_tri: app_status ngoai %s — khong thanh canh, cho chu san pham dat nghia: %s",
                        SCHEMA, KG_EDGE_TABLE, fac, "/".join(KG_REL_LEVEL.get("may_bao_tri", ())),
                        ", ".join("%s %d phieu" % (k, x) for k, x in sorted(so.items())))
    for key in sorted(cover):
        n_ok, base = cover[key]
        pct = 100.0 * n_ok / base if base else 0.0
        fac, rel = key.split("|")
        log.info("  %s.%s %s %s do phu: %d/%d phieu (%.1f%%)", SCHEMA, KG_EDGE_TABLE, fac, rel, n_ok, base, pct)
        if not base or pct < KG_CLAIM_MAINT_COVER_WARN:
            log.warning("  %s.%s %s %s do phu thap: %d/%d phieu (%.1f%%) — MES ghi thieu, KHONG phai kho hong",
                        SCHEMA, KG_EDGE_TABLE, fac, rel, n_ok, base, pct)
    if stats is not None:
        stats["kg_claim_maint"] = dict(claim=claim, maint=maint, cover=cover, cross=cross)


# B40d1: ty le dong PO mua song thanh canh ncc_dat_mua duoi nguong nay (%) -> WARNING do phu (khong SAI)
KG_PUR_COVER_WARN = 50.0


def _check_kg_pur(db: str, stats, factory: str = "") -> None:
    """B40d1: CHI LOG (khong SAI) dong PO mua khong thanh canh ncc_dat_mua, theo ly do — moi ly do dem DOC LAP tren tap
    goc = dong chi tiet song (don + dong khong DELETED, tu moc go-live) cua _kg_pur_src_sql: khong ngay dat hop le / NCC
    khong noi duoc / vat tu khong noi duoc. Kem: dong chi tiet khong noi duoc don, dong DELETED (don hoac dong), dong bi
    moc go-live cat, va do phu NGAY HEN VE (chua vao graph — co ngay hop le / chuoi rac / hen truoc ngay dat). Do phu =
    dong thanh canh / tap goc; < KG_PUR_COVER_WARN% -> WARNING (tap goc rong chi INFO). stats kg_pur = {base, no_date,
    no_partner, no_material, ok, orphan, deleted, before_go_live, due, due_bad, due_before, edge_rows}."""
    if factory not in lr.LIVE.values():
        log.warning("  %s.%s ncc_dat_mua: khong biet nha may (%r) -> bo dem dong PO mua ngoai graph", SCHEMA,
                    KG_EDGE_TABLE, factory)
        return
    try:
        u = _psql("WITH u AS MATERIALIZED ({uq}) SELECT concat_ws('|', count(*), count(*) FILTER (WHERE u.d IS NULL), "
                  "count(*) FILTER (WHERE u.pa IS NULL), count(*) FILTER (WHERE u.mt IS NULL), "
                  "count(*) FILTER (WHERE u.d IS NOT NULL AND u.pa IS NOT NULL AND u.mt IS NOT NULL), "
                  "count(*) FILTER (WHERE u.dd IS NOT NULL), count(*) FILTER (WHERE u.dr IS NOT NULL AND u.dd IS NULL), "
                  "count(*) FILTER (WHERE u.dd < u.d)) FROM u".format(uq=_kg_pur_src_sql(factory)), db)[0].split("|")
        a = _psql("SELECT concat_ws('|', count(*) FILTER (WHERE h.i_purchase_order_id IS NULL), "
                  "count(*) FILTER (WHERE h.i_purchase_order_id IS NOT NULL AND (d.i_state = 'DELETED' "
                  "OR h.i_state = 'DELETED')), count(*) FILTER (WHERE h.i_purchase_order_id IS NOT NULL)) "
                  "FROM public.t_md_purchase_order_detail d LEFT JOIN public.t_md_purchase_order h "
                  "ON (h.i_purchase_order_id, h.i_factory_code) = (d.i_purchase_order_id, d.purchase_order_factory_code)",
                  db)[0].split("|")
        e = _psql("SELECT coalesce(sum(n_rows), 0) FROM {s}.{te} WHERE rel = 'ncc_dat_mua'"
                  .format(s=SCHEMA, te=KG_EDGE_TABLE), db)[0]
    except CoreError as ex:
        log.warning("  %s.%s: khong dem duoc dong PO mua ngoai graph (%s)", SCHEMA, KG_EDGE_TABLE, str(ex)[-200:])
        return
    base, nd, npa, nmt, ok, due, due_bad, due_before = (int(x) for x in u)
    orphan, deleted, joined = (int(x) for x in a)
    before = joined - deleted - base
    log.info("  %s.%s PO mua -> graph: %d dong chi tiet song (bo %d dong DELETED o don hoac dong, %d dong truoc moc "
             "go-live, %d dong khong noi duoc don); loai ra: khong ngay dat %d, NCC khong noi duoc %d, vat tu khong noi "
             "duoc %d; canh ncc_dat_mua sum(n_rows) %s dong", SCHEMA, KG_EDGE_TABLE, base, deleted, before, orphan, nd,
             npa, nmt, e)
    log.info("  %s.%s ncc_dat_mua ngay hen ve (CHUA vao graph): %d/%d dong co ngay hop le (%.1f%%), %d dong chuoi khong "
             "doc duoc, %d dong hen truoc ngay dat", SCHEMA, KG_EDGE_TABLE, due, base, 100.0 * due / base if base else 0.0,
             due_bad, due_before)
    pct = 100.0 * ok / base if base else 0.0
    log.info("  %s.%s ncc_dat_mua do phu: %d/%d dong PO mua (%.1f%%)", SCHEMA, KG_EDGE_TABLE, ok, base, pct)
    # Tap goc rong chi INFO (dong tren): raw that luon co hang nghin dong PO mua (03/10: 2.214 / 3.133), con DB thu /
    # fixture khong nap PO mua thi WARNING 0/0 lam nhieu moi --check cua cac phan khac
    if base and pct < KG_PUR_COVER_WARN:
        log.warning("  %s.%s ncc_dat_mua do phu thap: %d/%d dong PO mua (%.1f%%) — MES ghi thieu, KHONG phai kho hong",
                    SCHEMA, KG_EDGE_TABLE, ok, base, pct)
    if stats is not None:
        stats["kg_pur"] = dict(base=base, no_date=nd, no_partner=npa, no_material=nmt, ok=ok, orphan=orphan,
                               deleted=deleted, before_go_live=before, due=due, due_bad=due_bad, due_before=due_before,
                               edge_rows=int(e))


def _check_kg_defect(db: str, stats) -> list:
    """B38: log cac dong fact_defect khong thanh canh loi; B38c: chuyen lech giua fact va canh la SAI:
      * thanh pham khong MANUAL (AUTO — luat B04c; input_type khac/NULL) -> khong canh;
      * dong du muc ma ngay NULL / khong noi ghi -> khong canh; co noi ghi ma khong noi duoc PO -> khong po_co_loi
        (van co loi_hien_tuong / loi_linh_kien);
      * gop (level x thang x chuyen): chuyen cua dong loi (fact_defect.line_id, khi noi duoc) vs chuyen cua NOI GHI
        (tram -> cong doan -> chuyen theo canh 'chua'). Chu san pham 28/09 chot loi tinh theo TRAM va core_30 (B38c)
        da lay chuyen theo tram -> CHI dong co noi ghi la tram ma graph cho ra chuyen duoc so: so dong lech chuyen
        hoac so nhom lech hai chieu khac 0 la SAI. Noi ghi la cong doan / chuyen (khong tram, hoac tram khong noi duoc:
        core_30 giu chuyen cua dong — dung luat, du cong doan cua dong thuoc chuyen khac) va tram khong noi toi chuyen
        thi khong so, chi dem + log (nhu truoc B38c).
    stats kg_defect = {auto, other, no_date, no_place, no_po, ok, line_mismatch, ml_diff (a, b)}."""
    ok = _kg_sub(_KG_DEFECT_OK, "d")
    lvl = "(d.level = 'part' OR d.input_type = 'MANUAL')"
    pt, pi = _kg_sub(KG_DEFECT_PLACE_TYPE, "d"), _kg_sub(KG_DEFECT_PLACE_ID, "d")
    try:
        r = _psql("SELECT concat_ws('|', count(*) FILTER (WHERE d.level = 'product' AND d.input_type = 'AUTO'), "
                  "count(*) FILTER (WHERE d.level = 'product' AND d.input_type IS DISTINCT FROM 'MANUAL' "
                  "AND d.input_type IS DISTINCT FROM 'AUTO'), "
                  "count(*) FILTER (WHERE {lvl} AND d.date IS NULL), "
                  "count(*) FILTER (WHERE {lvl} AND d.date IS NOT NULL AND ({pt}) IS NULL), "
                  "count(*) FILTER (WHERE ({ok}) AND NOT coalesce(({po}), false)), count(*) FILTER (WHERE {ok})) "
                  "FROM {s}.{t} d".format(lvl=lvl, pt=pt, ok=ok, po=_kg_sub(_KG_PO, "d"), s=SCHEMA,
                                          t=DEFECT_TABLE), db)[0].split("|")
        auto, other, no_date, no_place, no_po, n_ok = (int(x) for x in r)
        m = _psql("WITH f AS (SELECT d.source_table, d.src_id, d.level, date_trunc('month', d.date)::date AS m, "
                  "CASE WHEN d.line_code IS NOT NULL THEN d.line_id END AS fl, {pt} AS pt, {pi} AS pi "
                  "FROM {s}.{t} d WHERE {ok}), "
                  "pw AS (SELECT DISTINCT src_id AS p, dst_id AS w FROM {s}.{te} WHERE rel = 'chua' "
                  "AND src_type = 'process' AND dst_type = 'work_station'), "
                  "lp AS (SELECT DISTINCT src_id AS l, dst_id AS p FROM {s}.{te} WHERE rel = 'chua' "
                  "AND src_type = 'line' AND dst_type = 'process'), "
                  "g AS (SELECT f.*, CASE f.pt WHEN 'line' THEN f.pi WHEN 'process' THEN l1.l ELSE l2.l END AS pl "
                  "FROM f LEFT JOIN lp l1 ON f.pt = 'process' AND l1.p = f.pi "
                  "LEFT JOIN pw ON f.pt = 'work_station' AND pw.w = f.pi LEFT JOIN lp l2 ON l2.p = pw.p), "
                  # c: dong duoc so (noi ghi la tram, graph cho ra chuyen) — core_30 chi doi chuyen theo TRAM
                  "c AS (SELECT * FROM g WHERE pt = 'work_station' AND pl IS NOT NULL), "
                  "x AS (SELECT level, m, fl AS l, count(*) AS n FROM c GROUP BY 1, 2, 3), "
                  "y AS (SELECT level, m, pl AS l, count(*) AS n FROM c GROUP BY 1, 2, 3) "
                  # B38e: c da co pl NOT NULL -> fl NULL (dong khong co chuyen) la lech; `fl <> pl` ra NULL nen
                  # truoc day bo sot o ca so dem lan vi du
                  "SELECT 'n|' || (SELECT count(*) FROM c WHERE fl IS DISTINCT FROM pl) || '|' || "
                  "(SELECT count(*) FROM (SELECT * FROM x EXCEPT ALL SELECT * FROM y) a) || '|' || "
                  "(SELECT count(*) FROM (SELECT * FROM y EXCEPT ALL SELECT * FROM x) b) || '|' || "
                  "(SELECT count(*) FROM g WHERE pl IS NULL) || '|' || "
                  # B38d(1): fl NULL (dong khong co chuyen noi duoc) cung la lech — `fl <> pl` voi NULL ra NULL nen
                  # truoc day bi bo sot; pl NULL da dem rieng o tren (graph khong cho ra chuyen) nen loai ra
                  "(SELECT count(*) FROM g WHERE pt <> 'work_station' AND fl IS DISTINCT FROM pl AND pl IS NOT NULL) "
                  # concat_ws bo qua NULL -> fl NULL lam truong sau lech vi tri; ghi 'NULL' cho du 7 truong
                  "UNION ALL (SELECT 'a|' || concat_ws(':', source_table, src_id, coalesce(level::text, 'NULL'), "
                  "coalesce(fl::text, 'NULL'), coalesce(pt::text, 'NULL'), coalesce(pi::text, 'NULL'), "
                  "coalesce(pl::text, 'NULL')) FROM c "
                  "WHERE fl IS DISTINCT FROM pl ORDER BY 1 LIMIT {k})"
                  .format(pt=pt, pi=pi, ok=ok, s=SCHEMA, t=DEFECT_TABLE, te=KG_EDGE_TABLE, k=STOCK_KEY_SHOW), db)
    except CoreError as e:
        # B38c: phep so chuyen gio la luat SAI -> khong chay duoc thi khong duoc coi la dat
        return ["%s: khong so duoc chuyen dong loi voi graph (%s)" % (KG_EDGE_TABLE, str(e)[-200:])]
    head = [x for x in m if x.startswith("n|")][0].split("|")[1:]
    mis, ma, mb, n_nl, n_np = (int(x) for x in head)
    log.info("  %s.%s loi -> graph: %d dong thanh canh; KHONG canh: thanh pham AUTO %d, thanh pham input_type khac %d "
             "(luat B04c), ngay NULL %d, khong noi ghi noi duoc %d; khong PO noi duoc (khong po_co_loi) %d",
             SCHEMA, KG_EDGE_TABLE, n_ok, auto, other, no_date, no_place, no_po)
    if n_nl:
        log.info("  %s.%s loi: %d dong co noi ghi ma graph khong cho ra chuyen (tram / cong doan khong noi toi chuyen) "
                 "— khong so chuyen", SCHEMA, KG_EDGE_TABLE, n_nl)
    if n_np:
        log.warning("  %s.%s loi: %d dong noi ghi la cong doan / chuyen (khong tram noi duoc) co chuyen tren dong KHAC "
                    "chuyen cua cong doan — core_30 giu chuyen cua dong, chi log", SCHEMA, KG_EDGE_TABLE, n_np)
    errs = []
    if mis or ma or mb:
        errs.append("%s: %d dong fact_defect co chuyen KHAC chuyen cua noi ghi loi trong graph (luat B38c: loi theo "
                    "tram); gop (level x thang x chuyen) lech %d/%d nhom%s" % (
                        KG_EDGE_TABLE, mis, ma, mb,
                        " (vd %s)" % ", ".join(x[2:] for x in m if x.startswith("a|")) if mis else ""))
    if stats is not None:
        stats["kg_defect"] = dict(auto=auto, other=other, no_date=no_date, no_place=no_place, no_po=no_po, ok=n_ok,
                                  line_mismatch=mis, ml_diff=(ma, mb))
    return errs


def _check_kg_time(db: str, stats, factory: str) -> list:
    """B36: moc thoi gian cua canh. Khai bao: moi rel cua KG_RELS phai co trong KG_REL_TIME voi loai hop le. Du lieu,
    theo (nha may, rel, time_kind): time_kind khac khai bao; canh 'su_kien' (theo khai bao HOAC cot cua core — sua mot
    ben khong lot) thieu first_date/last_date ma NGUON co ngay (tinh lai doc lap _kg_edge_src_sql); canh 'su_kien'
    last_date < first_date. Chi dem + log, KHONG SAI: su kien ma nguon khong co ngay nao (PO plan_date NULL chua chay
    — luat B03x cho di qua; canh NULL:NULL, khong doan) va canh 'hieu_luc' last < first (raw bat thuong nhu con xoa
    truoc khi cha duoc tao — giu dung gia tri raw, nhu valid_from rac -> NULL khong chan lan dung). In % co ngay theo
    (rel x nha may) de thay canh danh muc nao chua co ngay (xem docs/kho-du-lieu-MES.md)."""
    errs = []
    for rel in sorted({r for _s, r, _d in KG_RELS}):
        if rel not in KG_REL_TIME:
            errs.append("%s quan he %s chua khai loai moc thoi gian (KG_REL_TIME)" % (KG_EDGE_TABLE, rel))
        elif KG_REL_TIME[rel] not in KG_TIME_KINDS:
            errs.append("%s quan he %s khai loai moc la %r (chi %s)" % (KG_EDGE_TABLE, rel, KG_REL_TIME[rel],
                                                                      "/".join(KG_TIME_KINDS)))
    # Nguon "khong co ngay nao" = canh tinh lai co ca d0 lan d1 NULL. Canh thieu ngay ma khong co doi ung o tinh lai
    # (hoac rel su kien moi chua co nhanh tinh lai) KHONG duoc tha -> tinh la mat ngay.
    # B37: rel muc ngay KHONG tinh lai o day (quet lai ca t_production_scan lan hai, TMS 10 trieu dong): nguon cua
    # chung luon co ngay (bat bien _check_kg_daily), nen canh muc ngay thieu ngay roi vao "mat ngay" -> SAI, dung y.
    ev = sorted(r for r, k in KG_REL_TIME.items() if k == "su_kien" and r not in KG_REL_DAILY)
    src = _kg_edge_src_sql(factory, ev) if ev else ""
    k = ("SELECT * FROM (%s) z(st, si, r, dt, di, n, d0, d1, tk, lv, sh, sd, dl)" % src if src else
         "SELECT NULL::text AS st, NULL::bigint AS si, NULL::text AS r, NULL::text AS dt, NULL::bigint AS di, "
         "NULL::date AS d0, NULL::date AS d1 WHERE false")
    rows = _psql(KG_CHECK_PLAN + "WITH k AS ({k}) "
                 "SELECT concat_ws('|', coalesce(e.factory, '<NULL>'), coalesce(e.rel, '<NULL>'), coalesce(e.time_kind, "
                 "'<NULL>'), count(*), count(e.first_date), count(e.last_date), "
                 "count(*) FILTER (WHERE e.first_date IS NULL OR e.last_date IS NULL), "
                 "count(*) FILTER (WHERE (e.first_date IS NULL OR e.last_date IS NULL) AND NOT EXISTS (SELECT 1 FROM k "
                 "WHERE (k.st, k.si, k.r, k.dt, k.di) = (e.src_type, e.src_id, e.rel, e.dst_type, e.dst_id) "
                 "AND k.d0 IS NULL AND k.d1 IS NULL)), "
                 "count(*) FILTER (WHERE e.last_date < e.first_date)) FROM {s}.{te} e "
                 "GROUP BY e.factory, e.rel, e.time_kind".format(k=k, s=SCHEMA, te=KG_EDGE_TABLE), db)
    cover, no_src, hl_rev = {}, {}, {}
    for row in sorted(rows):
        fac, rel, tk, n, n0, n1, n_miss, n_lost, n_rev = row.split("|")
        n, n0, n1, n_miss, n_lost, n_rev = int(n), int(n0), int(n1), int(n_miss), int(n_lost), int(n_rev)
        want = KG_REL_TIME.get(rel)
        key = "%s|%s" % (fac, rel)
        c = cover.setdefault(key, [0, 0, 0])
        c[0], c[1], c[2] = c[0] + n, c[1] + n0, c[2] + n1
        log.info("  %s.%s %s %s (%s): %d canh, first_date %d (%.1f%%), last_date %d (%.1f%%)", SCHEMA, KG_EDGE_TABLE,
                 fac, rel, tk, n, n0, 100.0 * n0 / n, n1, 100.0 * n1 / n)
        if tk != want and want is not None:
            errs.append("%s %s %s: %d canh time_kind la %s (khai %s) — khong doi chieu duoc nguon"
                        % (KG_EDGE_TABLE, fac, rel, n, tk, want))
        event = "su_kien" in (tk, want)
        if event and n_lost:
            # B37b(3): rel muc ngay khong tinh lai nguon o day -> khong duoc noi "nguon co ngay" (chua kiem); ly do SAI
            # cua chung la bat bien canh muc ngay phai co ngay
            why = "rel muc ngay: canh bat buoc co ngay" if rel in KG_REL_DAILY else "nguon co ngay"
            errs.append("%s %s %s: %d/%d canh su kien thieu first_date/last_date (%s)"
                        % (KG_EDGE_TABLE, fac, rel, n_lost, n, why))
        if event and n_miss - n_lost:
            no_src[key] = no_src.get(key, 0) + n_miss - n_lost
            log.warning("  %s.%s %s %s: %d canh su kien NGUON khong co ngay nao -> first/last NULL (khong doan)",
                        SCHEMA, KG_EDGE_TABLE, fac, rel, n_miss - n_lost)
        if n_rev and event:
            errs.append("%s %s %s: %d canh last_date < first_date" % (KG_EDGE_TABLE, fac, rel, n_rev))
        elif n_rev:
            hl_rev[key] = hl_rev.get(key, 0) + n_rev
            log.warning("  %s.%s %s %s: %d canh hieu_luc last_date < first_date (raw bat thuong, giu nguyen)",
                        SCHEMA, KG_EDGE_TABLE, fac, rel, n_rev)
    if stats is not None:
        stats.update(kg_time=cover, kg_time_no_src=no_src, kg_time_hl_rev=hl_rev)
    return errs


# ----------------------------------------------------------------------------- graph thuc the PO/GI (B10b-1a)
_KG_TT_NODE_COLS = "l, t, i, c, nm, st, lo"
_KG_TT_EDGE_COLS = "l, st, si, r, dt, di, n, d0, d1, tk"


def _kg_tt_ctes(factory: str) -> str:
    """CTE chung cua phep tinh lai DOC LAP (khong doc core_98_kg_tt, khong doc fact_production_order /
    fact_stock_move cua core): spn = nhan serial song (EXISTS / NOT EXISTS thay vi JOIN cua core), po = PO tu raw qua
    CUNG fact_filter cua PO va dung nha may, gi = dong xuat cho SX raw qua move_filter('GI') (ke hoach SX, khong
    shipping, co ngay, vat tu + PO + nhan noi duoc theo (id, nha may)). Ngay nhan viet bang date_trunc (core: ::date
    thang) — sua mot ben thi lech."""
    fac = lr._lit(factory)
    return (
        # E241: the batch lot comes through a LEFT JOIN, not a per-label scalar subquery — raw t_label_detail has
        # no index, so the subquery re-scanned it for each of ~2M labels and ran past CHECK_STATEMENT_TIMEOUT
        # (raw 13/11: > 120 s; join 6.4 s TMS / 1.8 s DJVN). (label_detail_id, i_factory_code) is the row key, so
        # the join yields the same rows.
        "spn AS MATERIALIZED (SELECT x.label_id, x.label_no, x.i_state, x.i_dte_log_i, x.i_factory_code, "
        "x.lot_no, yd.lot_no AS d_lot_no "
        "FROM public.t_label x LEFT JOIN public.t_label_detail yd ON yd.label_detail_id = x.label_detail_id "
        "AND yd.i_factory_code = x.label_detail_factory_code WHERE x.i_factory_code = {fac} "
        "AND EXISTS (SELECT 1 FROM public.t_serial_label s WHERE s.label_id = x.label_id "
        "AND s.i_factory_code = x.i_factory_code) "
        "AND coalesce(x.i_state, '') <> 'DELETED' "
        "AND NOT EXISTS (SELECT 1 FROM public.t_label_detail y WHERE y.label_detail_id = x.label_detail_id "
        "AND y.i_factory_code = x.label_detail_factory_code AND y.i_state = 'DELETED')), "
        "po AS MATERIALIZED (SELECT o.i_prod_order_id AS id FROM public.t_md_production_order o "
        "WHERE o.i_factory_code = {fac} AND {pf}), "
        "gi AS MATERIALIZED (SELECT {dt} AS d, pg.i_prod_order_id AS po, g.label_id AS lb, g.label_factory_code AS lf "
        "FROM public.t_good_issue_result g "
        "JOIN public.t_md_good_issue_plan p ON (p.i_gi_plan_id, p.i_factory_code) = (g.i_gi_plan_id, g.gi_plan_factory_code) "
        "JOIN public.t_md_production_gi_plan pg ON (pg.i_gi_plan_id, pg.i_factory_code) = (p.i_gi_plan_id, p.i_factory_code) "
        "WHERE {mf} AND NOT EXISTS (SELECT 1 FROM public.t_md_shipping_gi_plan sh "
        "WHERE (sh.i_gi_plan_id, sh.i_factory_code) = (p.i_gi_plan_id, p.i_factory_code)) "
        "AND {dt} IS NOT NULL "
        "AND (p.material_id, p.material_factory_code) IN (SELECT i_material_master_id, i_factory_code "
        "FROM public.t_md_material_master) "
        "AND pg.prod_order_factory_code = {fac} AND pg.i_prod_order_id IN (SELECT id FROM po) "
        "AND g.label_factory_code = {fac} "
        "AND (g.label_id, g.label_factory_code) IN (SELECT label_id, i_factory_code FROM public.t_label)), "
        "vtl AS MATERIALIZED (SELECT t.label_id, t.label_no, t.i_state, t.lot_no, t.i_dte_log_i, t.label_detail_id, "
        "t.label_detail_factory_code FROM public.t_label t WHERE t.i_factory_code = {fac} "
        "AND (t.label_id, t.i_factory_code) IN (SELECT lb, lf FROM gi))"
        .format(fac=fac, pf=fact_filter("fact_production_order", factory), mf=move_filter("GI", factory),
                dt=MOVE_SOURCE["GI"][3]))


def _kg_tt_src_sql(factory: str) -> tuple:
    """(nut, canh) tinh lai doc lap tu raw — cot (t, i, c, nm, st, lo) va (st, si, r, dt, di, n, d0, d1, tk)."""
    day = "date_trunc('day', {a}.i_dte_log_i + interval '7 hours')::date"
    nodes = ("SELECT 'nhan_sp'::text AS t, x.label_id::bigint AS i, x.label_no::text AS c, NULL::text AS nm, "
             "x.i_state::text AS st, CASE WHEN coalesce(x.lot_no, '') <> '' THEN x.lot_no "
             "WHEN coalesce(x.d_lot_no, '') <> '' THEN x.d_lot_no END AS lo FROM spn x "
             "UNION ALL SELECT 'nhan_vt', v.label_id::bigint, v.label_no::text, NULL::text, v.i_state::text, "
             "v.lot_no::text FROM vtl v")
    edges = ("SELECT 'nhan_sp'::text AS st, x.label_id::bigint AS si, 'nhan_sp_thuoc_po'::text AS r, 'po'::text AS dt, "
             "sd.i_prod_order_id::bigint AS di, 1::bigint AS n, {dx} AS d0, {dx} AS d1, 'su_kien'::text AS tk "
             "FROM spn x JOIN public.t_serial_label s ON s.label_id = x.label_id AND s.i_factory_code = x.i_factory_code "
             "JOIN public.t_serial_label_detail sd ON (sd.label_detail_id, sd.i_factory_code) = "
             "(s.label_detail_id, s.serial_label_detail_factory_code) "
             "WHERE sd.i_prod_order_factory_code = {fac} AND sd.i_prod_order_id IN (SELECT id FROM po) "
             "UNION ALL SELECT 'po', gi.po::bigint, 'po_xuat_nhan_vt', 'nhan_vt', gi.lb::bigint, count(*)::bigint, gi.d, "
             "gi.d, 'su_kien' FROM gi GROUP BY gi.po, gi.lb, gi.d "
             "UNION ALL SELECT 'nhan_vt', v.label_id::bigint, 'nhan_vt_la', 'material', y.i_material_id::bigint, "
             "1::bigint, {dv}, NULL::date, 'hieu_luc' FROM vtl v JOIN public.t_label_detail y "
             "ON (y.label_detail_id, y.i_factory_code) = (v.label_detail_id, v.label_detail_factory_code) "
             "WHERE (y.i_material_id, y.i_material_factory_code) IN (SELECT i_material_master_id, i_factory_code "
             "FROM public.t_md_material_master)"
             .format(fac=lr._lit(factory), dx=day.format(a="x"), dv=day.format(a="v")))
    return nodes, edges


def _kg_tt_keys_sql(factory: str, which: str) -> str:
    """EXCEPT ALL hai chieu giua bang core va phep tinh lai (which = 'node' / 'edge'); kem so dong theo loai /
    (nguon, rel, dich) o core ('k|') va tinh lai ('r|'). Cung dinh dang _kg_parse."""
    nodes, edges = _kg_tt_src_sql(factory)
    if which == "node":
        c = ("SELECT layer AS l, node_type AS t, node_id AS i, code AS c, name AS nm, state AS st, lot_no AS lo "
             "FROM %s.%s" % (SCHEMA, KG_TT_NODE_TABLE))
        k, cols, grp_c, grp_r = nodes, _KG_TT_NODE_COLS, "coalesce(t, '<NULL>')", "t"
        w = "SELECT %s::text AS l, t, i, c, nm, st, lo FROM k" % lr._lit(KG_TT_LAYER)
        gb = "t"
    else:
        c = ("SELECT layer AS l, src_type AS st, src_id AS si, rel AS r, dst_type AS dt, dst_id AS di, n_rows AS n, "
             "first_date AS d0, last_date AS d1, time_kind AS tk FROM %s.%s" % (SCHEMA, KG_TT_EDGE_TABLE))
        k, cols = edges, _KG_TT_EDGE_COLS
        grp_c = "concat_ws('|', coalesce(st, '<NULL>'), coalesce(r, '<NULL>'), coalesce(dt, '<NULL>'))"
        grp_r = "st || '|' || r || '|' || dt"
        w = "SELECT %s::text AS l, st, si, r, dt, di, n, d0, d1, tk FROM k" % lr._lit(KG_TT_LAYER)
        gb = "st, r, dt"
    return (
        "WITH {ctes}, k AS MATERIALIZED ({k}), c AS ({c}), w AS ({w}), "
        "a AS (SELECT * FROM c EXCEPT ALL SELECT * FROM w), b AS (SELECT * FROM w EXCEPT ALL SELECT * FROM c) "
        "SELECT 'n|' || (SELECT count(*) FROM a) || '|' || (SELECT count(*) FROM b) "
        "UNION ALL (SELECT 'a|' || concat_ws(':', {sc}) FROM a ORDER BY 1 LIMIT {n}) "
        "UNION ALL (SELECT 'b|' || concat_ws(':', {sc}) FROM b ORDER BY 1 LIMIT {n}) "
        "UNION ALL (SELECT 'k|' || {gc} || '|' || count(*) FROM c GROUP BY {gb}) "
        "UNION ALL (SELECT 'r|' || {gr} || '|' || count(*) FROM k GROUP BY {gb})"
        .format(ctes=_kg_tt_ctes(factory), k=k, c=c, w=w, sc=_show_cols(cols), n=STOCK_KEY_SHOW, gc=grp_c, gr=grp_r,
                gb=gb))


def _check_kg_tt(db: str, stats, factory: str, types=None) -> list:
    """B10b-1a: kg_tt_node / kg_tt_edge (lop thuc the PO/GI). Loi cua kho: cot / kieu la; loai nut / quan he ngoai
    danh sach; so nut / canh theo loai khac phep tinh lai doc lap; EXCEPT hai chieu lech; nut / canh gay (khoa NULL,
    layer la, n_rows < 1, cot danh muc mang gia tri, moc thoi gian trai KG_TT_REL_TIME); trung khoa; canh tro nut
    khong ton tai — dau po / material tra trong kg_node (PO ngoai fact_production_order khong duoc lot im lang).
    CHI LOG: do phu M1 (nhan SP song co PO) / M4 (nhan SP song di toi >= 1 lo qua PO), ly do nhan / dong xuat khong
    thanh canh, nhan vat tu khong lo, trang thai la cua nut. stats['kg_tt'] = dict."""
    errs = []
    if types is None:
        rows = _psql("SELECT table_name || '.' || column_name || '|' || data_type FROM information_schema.columns "
                     "WHERE table_schema=%s" % lr._lit(SCHEMA), db)
        types = dict(r.split("|", 1) for r in rows)
    bad = False
    for t, want in KG_TT_EXPECTED_TYPES.items():
        have = {c.split(".", 1)[1]: v for c, v in types.items() if c.split(".", 1)[0] == t}
        extra, miss = sorted(set(have) - set(want)), sorted(set(want) - set(have))
        if extra or miss:
            errs.append("%s cot la %s / thieu %s" % (t, extra, miss))
            bad = True
        for col, typ in sorted(want.items()):
            if col in have and have[col] != typ:
                errs.append("%s.%s kieu %s, can %s" % (t, col, have[col], typ))
                bad = True
    if bad:
        # Kieu / cot lech thi EXCEPT bigint/text loi giua chung — dung o day, loi da ghi
        return errs
    tn, te, kn = KG_TT_NODE_TABLE, KG_TT_EDGE_TABLE, KG_NODE_TABLE
    na, nb, nca, ncb, n_core, n_raw = _kg_parse(_psql(KG_CHECK_PLAN + _kg_tt_keys_sql(factory, "node"), db))
    ea, eb, eca, ecb, e_core, e_raw = _kg_parse(_psql(KG_CHECK_PLAN + _kg_tt_keys_sql(factory, "edge"), db))
    for t in sorted(set(n_core) | set(n_raw)):
        log.info("  %s.%s %s: %d nut / tinh lai %d", SCHEMA, tn, t, n_core.get(t, 0), n_raw.get(t, 0))
        if t not in KG_TT_NODE_TYPES:
            errs.append("%s loai nut la %s (%d nut)" % (tn, t, n_core.get(t, 0)))
        elif n_core.get(t, 0) != n_raw.get(t, 0):
            errs.append("%s %s %d nut != tinh lai doc lap %d" % (tn, t, n_core.get(t, 0), n_raw.get(t, 0)))
    rels = {"|".join(x) for x in KG_TT_RELS}
    for k in sorted(set(e_core) | set(e_raw)):
        log.info("  %s.%s %s: %d canh / tinh lai %d", SCHEMA, te, k.replace("|", " "), e_core.get(k, 0),
                 e_raw.get(k, 0))
        if k not in rels:
            errs.append("%s quan he la %s (%d canh)" % (te, k.replace("|", " "), e_core.get(k, 0)))
        elif e_core.get(k, 0) != e_raw.get(k, 0):
            errs.append("%s %s %d canh != tinh lai doc lap %d" % (te, k.replace("|", " "), e_core.get(k, 0),
                                                                 e_raw.get(k, 0)))
    for tbl, a, b, ca, cb, cols in ((tn, na, nb, nca, ncb, _KG_TT_NODE_COLS), (te, ea, eb, eca, ecb, _KG_TT_EDGE_COLS)):
        if (a, b) != (0, 0):
            errs.append("%s lech phep tinh lai doc lap (%s): %d dong chi co o core%s; %d dong chi co o raw%s"
                        % (tbl, cols.replace(", ", ":"), a, " (%s)" % ", ".join(ca) if ca else "", b,
                           " (%s)" % ", ".join(cb) if cb else ""))
    # Moc thoi gian theo rel: su_kien = first = last NOT NULL; hieu_luc = first NOT NULL, last NULL (nhan khong co ngay
    # het hieu luc). rel la / time_kind khong khop KG_TT_REL_TIME -> gay
    tk = " ".join("WHEN %s THEN %s" % (lr._lit(r), lr._lit(v)) for r, v in sorted(KG_TT_REL_TIME.items()))
    r = _psql("SELECT (SELECT count(*) FILTER (WHERE node_type IS NULL OR node_id IS NULL OR layer IS DISTINCT FROM {l}) "
              "|| '|' || count(*) - count(DISTINCT (node_type, node_id)) FROM {s}.{tn}) || '|' || "
              "(SELECT count(*) FILTER (WHERE src_type IS NULL OR src_id IS NULL OR rel IS NULL OR dst_type IS NULL OR "
              "dst_id IS NULL OR n_rows IS NULL OR n_rows < 1 OR layer IS DISTINCT FROM {l} OR bom_level IS NOT NULL OR "
              "shift IS NOT NULL OR shift_defaulted IS NOT NULL OR level IS NOT NULL) || '|' || "
              "count(*) FILTER (WHERE time_kind IS DISTINCT FROM (CASE rel {tk} END) OR first_date IS NULL OR "
              "(time_kind = 'su_kien' AND last_date IS DISTINCT FROM first_date) OR "
              "(time_kind = 'hieu_luc' AND last_date IS NOT NULL)) || '|' || "
              "count(*) - count(DISTINCT (src_type, src_id, rel, dst_type, dst_id, first_date)) FROM {s}.{te})"
              .format(s=SCHEMA, tn=tn, te=te, l=lr._lit(KG_TT_LAYER), tk=tk), db)[0].split("|")
    node_bad, node_dup, edge_bad, edge_time, edge_dup = (int(x) for x in r)
    for n, what in ((node_bad, "%s %d nut gay (loai/id NULL hoac layer khac %s)" % (tn, node_bad, KG_TT_LAYER)),
                    (node_dup, "%s trung (node_type, node_id): %d dong thua" % (tn, node_dup)),
                    (edge_bad, "%s %d canh gay (khoa NULL, n_rows NULL/< 1, layer khac %s hoac bom_level / shift / "
                               "shift_defaulted / level co gia tri)" % (te, edge_bad, KG_TT_LAYER)),
                    (edge_time, "%s %d canh moc thoi gian sai (time_kind khac KG_TT_REL_TIME, first_date NULL, su_kien "
                                "last != first, hieu_luc last khac NULL)" % (te, edge_time)),
                    (edge_dup, "%s trung (src_type, src_id, rel, dst_type, dst_id, first_date): %d dong thua"
                     % (te, edge_dup))):
        if n:
            errs.append(what)
    # Canh tro nut khong co: nhan_* tra kg_tt_node, po / material tra kg_node — CUNG nha may, cung loai, cung id. PO
    # ngoai fact_production_order (DELETED / truoc go-live / nha may khac) khong co nut po -> SAI o day
    ok = ("EXISTS (SELECT 1 FROM {s}.{tn} n WHERE n.factory = e.factory AND n.node_type = e.{x}_type "
          "AND n.node_id = e.{x}_id) OR (e.{x}_type IN ({dm}) AND EXISTS (SELECT 1 FROM {s}.{kn} n "
          "WHERE n.factory = e.factory AND n.node_type = e.{x}_type AND n.node_id = e.{x}_id))")
    cond = " AND ".join("(%s)" % ok.format(s=SCHEMA, tn=tn, kn=kn, x=x, dm=_lits(KG_TT_DM_TYPES)) for x in ("src", "dst"))
    dang = _psql("WITH d AS (SELECT e.src_type, e.src_id, e.rel, e.dst_type, e.dst_id FROM {s}.{te} e WHERE NOT ({c})) "
                 "SELECT 'n|' || count(*) FROM d UNION ALL (SELECT 'a|' || concat_ws(':', {cols}) FROM d ORDER BY 1 "
                 "LIMIT {n})".format(s=SCHEMA, te=te, c=cond, n=STOCK_KEY_SHOW,
                                     cols=_show_cols("src_type, src_id, rel, dst_type, dst_id")), db)
    n_dang = sum(int(x[2:]) for x in dang if x.startswith("n|"))
    if n_dang:
        errs.append("%s %d canh tro nut khong ton tai (%s)" % (te, n_dang,
                                                              ", ".join(x[2:] for x in dang if x.startswith("a|"))))
    cover = _kg_tt_cover(db, factory)
    log.info("  %s.%s %d nut, %s.%s %d canh; lech tinh lai doc lap nut %d/%d, canh %d/%d; canh tro nut khong co %d",
             SCHEMA, tn, sum(n_core.values()), SCHEMA, te, sum(e_core.values()), na, nb, ea, eb, n_dang)
    if stats is not None:
        stats["kg_tt"] = dict(nodes=n_core, nodes_src=n_raw, edges=e_core, edges_src=e_raw, node_diff=(na, nb),
                              edge_diff=(ea, eb), broken=(node_bad, edge_bad, edge_time), dup=(node_dup, edge_dup),
                              dangling=n_dang, **cover)
    return errs


def _kg_tt_cover(db: str, factory: str) -> dict:
    """CHI LOG (khong SAI). M1 = nut nhan_sp co canh nhan_sp_thuoc_po / moi nut nhan_sp; M4 = nut nhan_sp ma PO cua no
    co >= 1 canh po_xuat_nhan_vt toi nhan vat tu co lot_no khac rong. Hai so dem tren core (so voi B10b-0b). Ly do nhan
    SP song khong co canh (raw): khong PO, PO nha may khac, PO khong trong fact_production_order (DELETED / truoc
    go-live — DJVN ~687 nghin nhan 08/10). Dong xuat SX (fact) qua dieu kien canh nhung nhan khong noi duoc t_label CUNG nha may.
    Nhan vat tu khong lo / khong vat tu. Nut trang thai ngoai RUNNING / HIDDEN (gia tri la — khong suy nghia)."""
    s, tn, te = SCHEMA, KG_TT_NODE_TABLE, KG_TT_EDGE_TABLE
    fac = lr._lit(factory)
    move_ok = _kg_sub(_KG_MOVE_OK + " AND " + _KG_PO, "m")
    try:
        r = _psql(
            "WITH pl AS (SELECT DISTINCT e.src_id FROM {s}.{te} e JOIN {s}.{tn} v ON v.factory = e.factory "
            "AND v.node_type = 'nhan_vt' AND v.node_id = e.dst_id WHERE e.rel = 'po_xuat_nhan_vt' "
            "AND coalesce(v.lot_no, '') <> ''), "
            "sp AS (SELECT n.node_id, e.dst_id AS po FROM {s}.{tn} n LEFT JOIN {s}.{te} e ON e.factory = n.factory "
            "AND e.rel = 'nhan_sp_thuoc_po' AND e.src_type = 'nhan_sp' AND e.src_id = n.node_id "
            "WHERE n.node_type = 'nhan_sp') "
            "SELECT concat_ws('|', (SELECT count(DISTINCT node_id) FROM sp), "
            "(SELECT count(DISTINCT node_id) FROM sp WHERE po IS NOT NULL), "
            "(SELECT count(DISTINCT node_id) FROM sp WHERE po IN (SELECT src_id FROM pl)), "
            "(SELECT count(*) FROM {s}.{tn} WHERE node_type = 'nhan_vt'), "
            "(SELECT count(*) FROM {s}.{tn} WHERE node_type = 'nhan_vt' AND coalesce(lot_no, '') = ''), "
            "(SELECT count(*) FROM {s}.{tn} n WHERE n.node_type = 'nhan_vt' AND NOT EXISTS (SELECT 1 FROM {s}.{te} e "
            "WHERE e.factory = n.factory AND e.rel = 'nhan_vt_la' AND e.src_id = n.node_id)), "
            "(SELECT count(*) FROM {s}.{tn} WHERE coalesce(state, '<NULL>') NOT IN ('RUNNING', 'HIDDEN')), "
            "(SELECT count(*) FROM {s}.{tn} a WHERE a.node_type = 'nhan_sp' AND EXISTS (SELECT 1 FROM {s}.{tn} b "
            "WHERE b.factory = a.factory AND b.node_type = 'nhan_vt' AND b.node_id = a.node_id)))"
            .format(s=s, tn=tn, te=te), db)[0].split("|")
        n_sp, m1, m4, n_vt, vt_no_lot, vt_no_mat, odd_state, both = (int(x) for x in r)
        # Ly do nhan SP song khong co PO — doc raw (nhan khong co dot in serial / PO NULL tinh chung la "khong PO")
        r = _psql(
            "WITH sp AS (SELECT n.node_id FROM {s}.{tn} n WHERE n.node_type = 'nhan_sp'), "
            "x AS (SELECT sp.node_id, sd.i_prod_order_id AS po, sd.i_prod_order_factory_code AS pf FROM sp "
            "LEFT JOIN public.t_serial_label sl ON sl.label_id = sp.node_id AND sl.i_factory_code = {fac} "
            "LEFT JOIN public.t_serial_label_detail sd ON sd.label_detail_id = sl.label_detail_id "
            "AND sd.i_factory_code = sl.serial_label_detail_factory_code) "
            "SELECT concat_ws('|', count(*) FILTER (WHERE po IS NULL), "
            "count(*) FILTER (WHERE po IS NOT NULL AND pf IS DISTINCT FROM {fac}), "
            "count(*) FILTER (WHERE po IS NOT NULL AND pf = {fac} AND po NOT IN (SELECT o.po_id "
            "FROM {s}.fact_production_order o WHERE o.po_id IS NOT NULL))) FROM x"
            .format(s=s, tn=tn, fac=fac), db)[0].split("|")
        no_po, po_other, po_not_live = (int(x) for x in r)
        r = _psql(
            # LEFT JOIN thay NOT EXISTS trong FILTER (Postgres khong doi SubPlan trong FILTER thanh anti join — ca
            # bien muc 6); DISTINCT src_id: nhan trung trong raw khong lam dem doi
            "SELECT concat_ws('|', count(DISTINCT m.src_id), count(DISTINCT m.src_id) FILTER (WHERE t.label_id IS NULL)) "
            "FROM {s}.{mt} m LEFT JOIN public.t_good_issue_result g ON g.gi_result_id = m.src_id "
            "AND g.i_factory_code = m.factory AND g.label_factory_code = m.factory "
            "LEFT JOIN public.t_label t ON t.label_id = g.label_id AND t.i_factory_code = g.label_factory_code "
            "WHERE {w}"
            .format(s=s, mt=MOVE_TABLE, w=move_ok), db)[0].split("|")
        gi_rows, gi_no_label = (int(x) for x in r)
    except CoreError as e:
        log.warning("  %s.%s: khong dem duoc do phu (%s)", s, te, str(e)[-200:])
        return {}
    pct1 = 100.0 * m1 / n_sp if n_sp else 0.0
    pct4 = 100.0 * m4 / n_sp if n_sp else 0.0
    log.info("  %s.%s do phu M1 nhan SP song co PO: %d/%d (%.2f%%); M4 di toi >= 1 lo qua PO: %d/%d (%.2f%%) — lo "
             "qua PO = tap lo DA XUAT cho PO, khong phai lo lap vao dung con hang", s, te, m1, n_sp, pct1, m4, n_sp, pct4)
    log.info("  %s.%s nhan SP song khong canh PO: khong PO %d, PO nha may khac %d, PO khong trong fact_production_order "
             "(DELETED / truoc go-live) %d; dong xuat SX qua dieu kien canh %d, nhan khong noi duoc t_label cung nha may %d; "
             "nhan vat tu %d (khong lo %d, khong noi duoc vat tu %d); nhan vua la nhan_sp vua la nhan_vt %d",
             s, te, no_po, po_other, po_not_live, gi_rows, gi_no_label, n_vt, vt_no_lot, vt_no_mat, both)
    for name, pct, a in (("M1", pct1, m1), ("M4", pct4, m4)):
        if not n_sp or pct < KG_TT_COVER_WARN:
            log.warning("  %s.%s do phu %s thap: %d/%d (%.2f%%) — MES ghi thieu / nhan truoc go-live, KHONG phai kho "
                        "hong", s, te, name, a, n_sp, pct)
    if odd_state:
        log.warning("  %s.%s %d nut trang thai ngoai RUNNING / HIDDEN (giu nguyen, khong suy nghia)", s, tn, odd_state)
    if gi_no_label:
        log.warning("  %s.%s %d dong xuat SX khong thanh canh po_xuat_nhan_vt vi nhan khong noi duoc t_label cung nha may",
                    s, te, gi_no_label)
    return dict(m1=(m1, n_sp), m4=(m4, n_sp), no_po=no_po, po_other_factory=po_other, po_not_live=po_not_live,
                gi_rows=gi_rows, gi_no_label=gi_no_label, nhan_vt=n_vt, vt_no_lot=vt_no_lot, vt_no_material=vt_no_mat,
                odd_state=odd_state, sp_and_vt=both)


def check(sources) -> bool:
    names = lr.list_dbs()
    ok = True
    for src in sources:
        db = lr.newest_db(names, src)
        if not db:
            log.error("%s: khong co DB raw nao", src)
            ok = False
            continue
        stats = {}
        try:
            errs = check_db(db, lr.LIVE[src], stats)
        except CoreError as e:
            errs = [str(e)]
        for e in errs:
            log.error("%s: %s — %s", src, db, e)
        ok = ok and not errs
        m = stats.get("po_match")
        lv = stats.get("defect_by_level") or {}
        log.info("%s: %s.%s %s, process mo coi bi loai: %s, PO khop scan: %s, scan qty am: %s, "
                 "scan lay ca mac dinh: %s, PO thieu line/model: %s/%s, loi theo level: %s", src, db, SCHEMA,
                 "DAT" if not errs else "SAI (%d loi)" % len(errs), stats.get("orphan_process", "?"),
                 "%d/%d" % m if m else "?", stats.get("scan_qty_negative", "?"),
                 stats.get("scan_shift_defaulted", "?"), stats.get("po_line_null", "?"),
                 stats.get("po_model_null", "?"),
                 ", ".join("%s %s dong sum(qty)=%s" % (k, v[0], v[1]) for k, v in sorted(lv.items())) or "?")
        md = stats.get("defect_by_mode") or {}
        log.info("%s: %s.%s loi theo cach dang ky: %s, loi qty <= 0: %s, tro toi PO khong co trong kho: "
                 "scan %s / loi %s", src, db, SCHEMA,
                 ", ".join("%s/%s %s dong sum(qty)=%s" % (k[0], k[1], v[0], v[1])
                           for k, v in sorted(md.items())) or "?",
                 stats.get("defect_qty_nonpositive", "?"), stats.get("scan_po_orphan", "?"),
                 stats.get("defect_po_orphan", "?"))
        sc = stats.get("loss_by_scope") or {}
        sm = stats.get("loss_minutes_by_scope") or {}
        mn = stats.get("loss_minutes")
        cz = stats.get("loss_cause")
        iv = stats.get("loss_invalid")
        # Theo scope, KHONG co dong "tong": mot may dung khac ca line dung. So phut la cua dong hop le.
        log.info("%s: %s.%s mat thoi gian theo scope (phut hop le): %s, co nguyen nhan: %s, dong bi loai: %s, "
                 "ca gom ve ca 1: %s, (am, bang 0, dai hon mot ngay, lech hieu hai moc): %s, "
                 "chong lan cung may: %s", src, db, SCHEMA,
                 ", ".join("%s %s dong %s phut" % (k, v, sm.get(k, "?")) for k, v in sorted(sc.items())) or "?",
                 "%d/%d" % cz if cz else "?",
                 ", ".join("%s %d dong" % (k, v) for k, v in sorted(iv.items())) or "0 dong" if iv is not None else "?",
                 stats.get("loss_shift_defaulted", "?"),
                 "%d/%d/%d/%d" % mn if mn else "?", stats.get("loss_overlap", "?"))
        ci = stats.get("calendar_invalid")
        cv = stats.get("calendar_coverage")
        # Lich la mau so OEE o MUC PROCESS: in do phu de nguoi doc so OEE biet mau so day den dau
        log.info("%s: %s.%s lich lam viec: %s doan, is_valid=false: %s, doan mo coi line: %s, line x ngay co lich: %s "
                 "(%s line), line x ngay co san luong co lich: %s", src, db, SCHEMA, stats.get("calendar_rows", "?"),
                 ", ".join("%s %d dong" % kv for kv in sorted(ci.items())) or "0 dong" if ci is not None else "?",
                 stats.get("calendar_line_orphan", "?"), stats.get("calendar_line_days", "?"),
                 stats.get("calendar_lines", "?"), "%d/%d" % cv if cv else "?")
        lf = stats.get("line_min_factor")
        # Mau so OEE line (B03v): lich process cuoi; he so "cong moi process" in de thay vi sao khong duoc cong
        log.info("%s: %s.%s gio lam line (process cuoi): %s dong, ca thieu lich process cuoi: %s, chong gio: %s, qua 1440 "
                 "phut: %s, cong moi process se nhan x%s, lech tinh lai doc lap (chi o core / chi o raw): %s", src, db,
                 SCHEMA, stats.get("line_min_rows", "?"), stats.get("line_min_missing", "?"),
                 stats.get("line_min_overlap", "?"), stats.get("line_min_over_24h", "?"), "%.2f" % lf if lf else "?",
                 "%d/%d" % stats["line_min_key_diff"] if stats.get("line_min_key_diff") else "?")
        ib = stats.get("inspection_by_result")
        ik = stats.get("inspection_kind")
        log.info("%s: %s.%s kiem tra nhap kho theo qc_result: %s, ng_qty > qty: %s, thieu ngay kiem: %s, theo loai: %s, "
                 "nhap mua thieu NCC: %s, lech tinh lai doc lap (chi o core / chi o raw): %s",
                 src, db, SCHEMA, ", ".join("%s %d" % kv for kv in sorted(ib.items())) if ib else "?",
                 stats.get("inspection_ng_gt_qty", "?"), stats.get("inspection_date_null", "?"),
                 ", ".join("%s %d" % kv for kv in sorted(ik.items())) if ik else "?",
                 stats.get("inspection_purchase_no_partner", "?"),
                 "%d/%d" % stats["inspection_key_diff"] if stats.get("inspection_key_diff") else "?")
        fb = stats.get("fact_before_go_live")
        if fb is not None:
            # Chi nha may co moc go-live: so dong raw bi loai theo bang raw (chi tiet theo thang o tren)
            log.info("%s: %s.%s fact bo truoc moc go-live: %s; PO ke hoach truoc moc giu vi co quet tu moc: %s; "
                     "PO ke hoach NULL di qua moc: %s",
                     src, db, SCHEMA, ", ".join("%s %d dong" % (k, sum(v.values())) for k, v in sorted(fb.items()))
                     or "0", stats.get("po_kept_by_scan", "?"), stats.get("po_plan_null_kept", "?"))
        # Ton theo tung scope, KHONG co dong tong: kho, line, nha cung cap, bao tri la bon cho khac nhau
        sb = stats.get("stock_by_scope") or {}
        sl = stats.get("stock_latest") or {}
        sd = stats.get("stock_dup") or {}
        sf = stats.get("stock_unit_filled_rows") or {}
        se = stats.get("stock_unit_empty_rows") or {}
        sfc = stats.get("stock_unit_filled_catalog") or {}
        sfl = stats.get("stock_unit_filled_line") or {}
        bg = stats.get("stock_before_go_live") or {}
        lb = stats.get("stock_label_dup") or {}
        su = stats.get("stock_supplier_dup")
        log.info("%s: %s.%s ton cuoi ky theo scope (dong core / dong raw, thang moi nhat): %s; nhan trung (nhan/dong bo"
                 "/khac noi dung): %s; gia cong trung khoa (nhom/dong bo/khac so luong): %s; nhom trung y het: %s; "
                 "don vi rong suy duoc / van rong (dong raw): %s; bo truoc moc go-live: %s; lech tinh lai doc lap "
                 "(nhom chi o core / chi o raw): %s", src, db, SCHEMA,
                 ", ".join("%s %d/%d %s" % (k, v[0], v[2], sl.get(k, "?")) for k, v in sorted(sb.items())) or "?",
                 ", ".join("%s %d/%d/%d" % ((k,) + v) for k, v in sorted(lb.items())) or "?",
                 "%d/%d/%d" % su if su else "?",
                 ", ".join("%s %d nhom +%s" % (k, v[0], v[2]) for k, v in sorted(sd.items()) if v[0]) or "0",
                 ", ".join("%s %d/%d (danh muc %d, line %d)" % (k, sf[k], se.get(k, 0), sfc.get(k, 0), sfl.get(k, 0))
                           for k in sorted(sf) if sf[k] or se.get(k)) or "0",
                 ", ".join("%s %d dong" % (k, sum(v.values())) for k, v in sorted(bg.items())) or "0",
                 "%d/%d" % stats["stock_key_diff"] if stats.get("stock_key_diff") else "?")
        mk = stats.get("move_by_kind") or {}
        mm = stats.get("move_missing") or {}
        ml = stats.get("move_label_dup")
        mo = stats.get("move_label_over")
        # Nhap va xuat in RIENG, khong co dong "tong": cong nhap voi xuat khong ra con so nao co nghia
        log.info("%s: %s.%s nhap/xuat: %s; nguon so luong: %s; nhan nhap trung (nhan/dong bo/khac noi dung): %s; "
                 "con thieu ngay/so luong (B03e2e da chot: giu NULL): %s; qty <= 0: %s; ma loai phieu la: %s; xuat y het cach < %ds: %s; "
                 "nhan xuat vuot nhap / xuat khong co nhap: %s; lech tinh lai doc lap (chi o core / chi o raw): %s",
                 src, db, SCHEMA, ", ".join("%s %d dong" % kv for kv in sorted(mk.items())) or "?",
                 "; ".join("%s %s" % (k, ", ".join("%s %d" % x for x in sorted(v.items())))
                           for k, v in sorted((stats.get("move_qty_source") or {}).items())) or "?",
                 "%d/%d/%d" % ml if ml else "?",
                 ", ".join("%s %d/%d" % (k, sum(x[0] for x in v.values()), sum(x[1] for x in v.values()))
                           for k, v in sorted(mm.items())) or "0",
                 ", ".join("%s %d" % kv for kv in sorted((stats.get("move_nonpositive") or {}).items())) or "?",
                 ", ".join("%s %s" % (k, ", ".join("%s %d" % x for x in sorted(v.items())))
                           for k, v in sorted((stats.get("move_object_type_odd") or {}).items())) or "0",
                 MOVE_GI_DUP_SECONDS, stats.get("move_gi_dup", "?"), "%d/%d" % mo if mo else "?",
                 "%d/%d" % stats["move_key_diff"] if stats.get("move_key_diff") else "?")
        ob = stats.get("onhand_by_status") or {}
        nm = stats.get("onhand_no_material")
        bl = stats.get("onhand_before_go_live")
        # Ton theo stock_status in RIENG: BLOCKED la hang bi khoa, cong chung voi NORMAL ra so "ton" khong dung duoc
        ms = stats.get("onhand_material_source") or {}
        mld = stats.get("move_label_diff") or {}
        log.info("%s: %s.%s ton theo nhan (dong core/raw): %s; theo stock_status: %s; nguon vat tu: %s; thieu vat tu "
                 "(dong/con ton/tong): %s; nhap truoc moc go-live (dong/con ton/tong): %s; lech tinh lai doc lap (chi o "
                 "core / chi o raw): %s; nhap/xuat vat tu theo nhan khac ke hoach / khong di duoc duong nhan: %s",
                 src, db, SCHEMA, "%d/%d" % stats["onhand_rows"] if stats.get("onhand_rows") else "?",
                 ", ".join("%s(%s) %d dong %s" % (k, ONHAND_STATUS.get(k, "?"), v[0], v[1]) for k, v in sorted(ob.items()))
                 or "?", ", ".join("%s %d" % kv for kv in sorted(ms.items())) or "?",
                 "%d/%d/%s" % nm if nm else "?", "%d/%d/%s" % bl if bl else "?",
                 "%d/%d" % stats["onhand_key_diff"] if stats.get("onhand_key_diff") else "?",
                 ", ".join("%s %d/%d" % ((k,) + v) for k, v in sorted(mld.items())) or "?")
        ub = stats.get("ua_by_month")
        log.info("%s: %s.%s nhat ky thao tac: %s dong, %s nguoi dung, khong page_id: %s, date khac ngay VN cua "
                 "start_time: %s, ms lech end - start qua %d ms: %s, lech tinh lai doc lap (chi o core / chi o raw): %s",
                 src, db, SCHEMA, sum(ub.values()) if ub is not None else "?", stats.get("ua_users", "?"),
                 stats.get("ua_page_null", "?"), stats.get("ua_tz_diff", "?"), UA_MS_DIFF, stats.get("ua_ms_diff", "?"),
                 "%d/%d" % stats["ua_key_diff"] if stats.get("ua_key_diff") else "?")
        pe = stats.get("pm_no_equipment")
        pd_, ps = stats.get("pm_no_dup"), stats.get("pm_same_dup")
        log.info("%s: %s.%s bao tri: done %s, date NULL %s, ngay sau anh chup %s, khong ra may (bang noi / danh muc): %s, "
                 "khong ra lich: %s, plan_date sai dang: %s, pm_no trung (nhom/dong thua): %s, giong het: %s, lech tinh "
                 "lai doc lap (chi o core / chi o raw): %s", src, db, SCHEMA, stats.get("pm_done", "?"),
                 stats.get("pm_date_null", "?"), stats.get("pm_future", "?"), "%d/%d" % pe if pe else "?",
                 stats.get("pm_no_schedule", "?"), stats.get("pm_bad_plan_date", "?"), "%d/%d" % pd_ if pd_ else "?",
                 "%d/%d" % ps if ps else "?", "%d/%d" % stats["pm_key_diff"] if stats.get("pm_key_diff") else "?")
        wc, wq = stats.get("wf_scan_cover"), stats.get("wf_qty_cover")
        # Do phu in HAI so ro ten: theo luot quet va theo san luong (DJVN 20/09: 26,12% luot quet, 2,95% san luong)
        log.info("%s: %s.%s nguoi truc: %s dong line x ngay, sum(src_rows)/raw: %s, line khong ra ma: %s, lech tinh lai doc "
                 "lap (chi o core / chi o raw): %s; luot quet co nguoi truc cung line x ngay: %s; san luong sum(qty) roi vao "
                 "line x ngay co nguoi truc: %s", src, db, SCHEMA, stats.get("wf_rows", "?"),
                 "%s/%s" % stats["wf_src_rows"] if stats.get("wf_src_rows") else "?", stats.get("wf_line_code_null", "?"),
                 "%d/%d" % stats["wf_key_diff"] if stats.get("wf_key_diff") else "?",
                 "%d/%d (%.2f%%)" % (wc[0], wc[1], 100.0 * wc[0] / wc[1]) if wc and wc[1] else "?",
                 "%s/%s (%.2f%%)" % (wq[0], wq[1], float(100 * decimal.Decimal(wq[0]) / decimal.Decimal(wq[1])))
                 if wq and decimal.Decimal(wq[1]) else "?")
        cb, cr = stats.get("claim_by_source"), stats.get("claim_raw_by_source") or {}
        ct, cd = stats.get("claim_truncated"), stats.get("claim_bad_date") or {}
        # Theo source, KHONG co tong ng_qty: ba don vi dem khac nhau
        log.info("%s: %s.%s khieu nai theo source (core/raw): %s; ngay khieu nai truoc moc go-live (giu, gan co): %s; "
                 "ngay sai dang (khieu nai / mo-han-dong): %s; o chu raw bi cat 200 ky tu: %s; claim_no dung lai "
                 "(so/dong thua): %s; lech tinh lai doc lap (chi o core / chi o raw): %s", src, db, SCHEMA,
                 ", ".join("%s %d/%d" % (k, v, cr.get(k, 0)) for k, v in sorted(cb.items())) if cb is not None else "?",
                 stats.get("claim_before_go_live", "?"),
                 ", ".join("%s %d/%d" % ((k,) + v) for k, v in sorted(cd.items())) or "?",
                 "%d (dai nhat %d)" % ct if ct else "?",
                 "%d/%d" % stats["claim_no_dup"] if stats.get("claim_no_dup") else "?",
                 "%d/%d" % stats["claim_key_diff"] if stats.get("claim_key_diff") else "?")
        fd = stats.get("facts_daily") or {}
        # B08: so dong bang gop + so dong lech o muc khoa day du (chi o bang gop / chi o fact goc) — tu vong 2
        # _check_facts_daily so tung dong theo moi cot khoa, khong con so tong thang
        log.info("%s: %s.%s bang gop theo ngay (dong, lech muc khoa): %s", src, db, SCHEMA,
                 ", ".join("%s %d (%d/%d)" % (k, v[0], v[1][0], v[1][1]) for k, v in sorted(fd.items())) or "?")
        kn, ke = stats.get("kg_nodes"), stats.get("kg_edges")
        log.info("%s: %s.%s graph danh muc: nut theo loai %s; canh theo quan he %s; lech tinh lai doc lap nut / canh: %s / "
                 "%s; canh tro nut khong co: %s", src, db, SCHEMA,
                 ", ".join("%s %d" % kv for kv in sorted(kn.items())) if kn is not None else "?",
                 ", ".join("%s %d" % (k.replace("|", " "), v) for k, v in sorted(ke.items())) if ke is not None else "?",
                 "%d/%d" % stats["kg_node_diff"] if stats.get("kg_node_diff") else "?",
                 "%d/%d" % stats["kg_edge_diff"] if stats.get("kg_edge_diff") else "?", stats.get("kg_dangling", "?"))
        kt = stats.get("kg_time")
        # B36: % canh co moc theo (nha may, rel) — thuoc do tien bo cua Dot 0, doc duoc ngay tren log dem
        log.info("%s: %s.%s canh co moc thoi gian (first / last theo nha may x rel): %s", src, db, SCHEMA,
                 ", ".join("%s %.1f%%/%.1f%% (%d)" % (k.replace("|", " "), 100.0 * v[1] / v[0], 100.0 * v[2] / v[0], v[0])
                           for k, v in sorted(kt.items()) if v[0]) if kt is not None else "?")
        log.info("%s: %s.%s canh su kien nguon khong co ngay (NULL:NULL): %s; canh hieu_luc last < first (raw): %s",
                 src, db, SCHEMA, ", ".join("%s %d" % (k.replace("|", " "), v)
                                            for k, v in sorted((stats.get("kg_time_no_src") or {}).items())) or "0",
                 ", ".join("%s %d" % (k.replace("|", " "), v)
                           for k, v in sorted((stats.get("kg_time_hl_rev") or {}).items())) or "0")
        # B37: so canh muc ngay moi theo nha may + phep cong nguoc ve fact goc (lech phai 0/0)
        # B38: + canh loi (n_rows = dong loi) va so dong loi khong thanh canh (chi log)
        kd = stats.get("kg_defect") or {}
        log.info("%s: %s.%s canh muc ngay (canh, sum n_rows — luot quet / dong loi, ngay, canh ca mac dinh): %s; cong "
                 "nguoc (lech, sum n_rows / dong fact, loai ra): %s; loi ngoai graph: AUTO %s, khong ngay %s, khong noi "
                 "ghi %s, khong PO %s, lech chuyen %s", src, db, SCHEMA,
                 ", ".join("%s %d/%d/%d/%d" % ((k.replace("|", " "),) + v)
                           for k, v in sorted((stats.get("kg_daily") or {}).items())) or "0",
                 ", ".join("%s %d/%d, %d/%d, %d" % ((k,) + v)
                           for k, v in sorted((stats.get("kg_sum") or {}).items())) or "?",
                 kd.get("auto", "?"), kd.get("no_date", "?"), kd.get("no_place", "?"), kd.get("no_po", "?"),
                 kd.get("line_mismatch", "?"))
    return ok


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Dung mes_core (dim_*) trong DB raw moi nhat")
    ap.add_argument("--dest", default=None,
                    help="thu muc chua load_raw.lock (mac dinh giong drive_fetch/load_raw)")
    ap.add_argument("--source", action="append", choices=list(lr.LIVE), help="chi nguon nay (lap lai duoc)")
    ap.add_argument("--check", action="store_true", help="chi kiem mes_core, khong dung")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(asctime)s %(levelname)s %(message)s")
    sources = tuple(a.source or lr.LIVE)
    if a.check:
        try:
            ok = check(sources)
        except (CoreError, lr.LoadError, OSError) as e:
            log.error("%s", e)
            ok = False
        log.info("KIEM: %s", "DAT" if ok else "SAI")
        return 0 if ok else 1

    dest = a.dest or drive_fetch.default_dest()
    os.makedirs(dest, exist_ok=True)
    token = lr.acquire_lock(dest)
    if not token:
        log.error("load_raw.lock dang bi giu (dang nap mes_raw) — khong dung mes_core")
        return 1
    try:
        res = build(sources)
    except (CoreError, lr.LoadError, OSError) as e:
        log.error("%s", e)
        return 1
    finally:
        lr.release_lock(dest, token)
    ok = all(v == "xong" for v in res.values())
    log.info("KET QUA: %s %s", "DU" if ok else "CO LOI", res)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
