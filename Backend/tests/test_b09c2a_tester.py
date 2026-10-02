# -*- coding: utf-8 -*-
"""B09c2a — kiem thu doc lap fact_stock_period (tester, khong phai coder).

Ca pha: (1) danh muc 2 ma song cung material_id -> 'id:<id>', khong doan; (2) material_id khong co trong danh muc /
chi co ma DELETED (1 ma -> dung, 2 ma -> 'id:'); (3) ma hoa/thuong: bang chot 'IndB', danh muc song 'INDB' -> 'INDB';
danh muc nha may KHAC cung material_id khong duoc dung; (4) ky dau dung ranh gioi 31/12 -> 01/01 (prev_month qua nam),
dong DUNG start_utc ky dau vao ky dau, dong DUNG end_utc vao ky sau; (5) RETURN am + duong cung vat tu; (6)
stock_qty_change NULL dem src_rows, process_time NULL khong vao ky nao; dong nha may khac bi bo; ton am; (7) gap khac 0;
(8) ky INVENTORY trung thang (hai lan dong) -> --check phai SAI, khong im lang nhan doi; (9) sun_reader doc duoc bang,
check_db (ACL) sach.

Chay: python tests/test_b09c2a_tester.py (tu Backend). Khong goi Groq / MES. Container tam `sun_test_<ngau nhien>`,
xoa bang `docker rm -f -v` dung ten do; khong thu muc tam.
"""
import io
import logging
import os
import secrets
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import doi_chieu_ky as dk  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _fact_base import DB, ENV_KEYS, IMAGE, docker_ok, insert, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout)
fails = 0
n_checks = 0
T = bc.STOCK_PERIOD_TABLE


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def perr(errs):
    return [x for x in errs if T in x]


# ---- tinh: thang truoc qua nam
check("thang_truoc 2027-01 = 2026-12", dk.thang_truoc("2027-01") == "2026-12")


def ins(t, fac="FAC01", **kw):
    insert(DB, t, fac, **kw)


def h(hid, op, q, at, label=901, fac="FAC01", state="RUNNING"):
    ins("t_stock_movement_adjustment_history", fac=fac, stock_mov_adj_his_id=hid, operation_type=op,
        stock_qty_change=q, process_time=at, label_id=label, i_gr_plan_id=None, i_state=state, i_dte_log_i=at or
        "2027-01-05 00:00")


def wh(sid, month, code, qty, mid, unit="EA"):
    ins(bc.STOCK_SOURCE["warehouse"], stock_closing_report_closing_qty_id=sid, month=month, material_code=code,
        material_id=mid, material_desc=code, unit_id=unit, closing_qty=qty, stock="WH1", label_no="LB%d" % sid,
        i_state="RUNNING")


def pc(pid, month, start, end):
    ins("t_period_closing", period_closing_id=pid, i_period_closing_item_id=1, month=month, start_time=start,
        process_time=end, status="DONE", i_state="RUNNING", number_of_run=1, item="x", process="x")


def seed():
    ins("t_md_period_closing", i_period_closing_item_id=1, i_item="INVENTORY", i_rank=1, i_type="INVENTORY",
        i_state="RUNNING")
    # Ky dau 2026-12, ky sau 2027-01 (qua nam)
    pc(201, "2026-12", "2026-11-30 10:00:00", "2026-12-31 10:00:00")
    pc(202, "2027-01", "2026-12-31 10:00:00", "2027-01-31 10:00:00")
    for mmid, code, st, mid in ((60, "P1", "RUNNING", "R60"), (61, "P2", "RUNNING", "R60"),
                                (62, "INDB", "RUNNING", "R62"), (63, "IndB", "DELETED", "R62"),
                                (64, "OLD1", "DELETED", "R64"), (65, "OLD2", "DELETED", "R64"),
                                (66, "Q1", "DELETED", "R66"), (68, "H1", "HIDDEN", "R68")):
        ins("t_md_material_master", i_material_master_id=mmid, i_code=code, i_name=code, i_state=st,
            i_material_id=mid)
    # Nha may khac cung material_id R62, ma khac -> khong duoc dung cho FAC01
    ins("t_md_material_master", fac="DJVN1", i_material_master_id=67, i_code="KHAC", i_name="k", i_state="RUNNING",
        i_material_id="R62")
    ins("t_label", label_id=900, label_detail_id=9100, label_no="TL900", i_state="RUNNING")
    ins("t_label_detail", label_detail_id=9100, i_material_id=60, i_state="RUNNING")
    ins("t_label", label_id=901, label_detail_id=9101, label_no="TL901", i_state="RUNNING")
    ins("t_label_detail", label_detail_id=9101, i_material_id=62, i_state="RUNNING")
    h(1, "D026001", 10, "2026-11-30 10:00:00", label=900)       # DUNG start_utc ky dau -> 2026-12
    h(2, "D026001", 5, "2026-12-31 10:00:00")                   # DUNG end_utc 12 -> 2027-01
    h(3, "D026012", -4, "2027-01-02 00:00")                      # RETURN am
    h(4, "D026012", 6, "2027-01-02 01:00")                       # RETURN duong
    h(5, "D026002", -3, "2027-01-03 00:00")
    h(6, "D026001", None, "2027-01-04 00:00")                    # so NULL: dem src_rows, khong cot nao
    h(7, "D026001", 100, None)                                   # gio NULL: khong ky nao
    h(8, "D026001", 1000, "2027-01-05 00:00", fac="DJVN1")       # nha may khac
    h(9, "D026001", 7, "2026-11-30 09:59:59", label=900)         # truoc ky dau -> khong ky nao
    wh(1, "2026-12", "P1", 8, "R60")            # 2 ma song -> id:R60
    wh(2, "2026-12", "IndB", 20, "R62")         # -> INDB
    wh(3, "2026-12", "OLD1", 1, "R64")          # chi DELETED, 2 ma -> id:R64
    wh(4, "2026-12", "Q1x", 2, "R66")           # chi DELETED, 1 ma -> Q1
    wh(5, "2026-12", "H", 4, "R68")             # HIDDEN coi la song -> H1
    wh(6, "2027-01", "IndB", 21, "R62")
    wh(7, "2027-01", "INDB", -1, "R62", unit="KG")   # ton am, don vi khac, cung vat tu
    wh(8, "2027-01", "R99X", 3, "R99")          # khong co trong danh muc -> id:R99


def rows():
    out = {}
    for r in lr.psql("SELECT month, material_code, %s, src_rows, start_known FROM mes_core.%s"
                     % (", ".join(bc.STOCK_PERIOD_QTY), T), DB):
        p = r.split("|")
        out[(p[0], p[1])] = [float(x) for x in p[2:12]] + [int(p[12]), p[13]]
    return out


def main():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        seed()
        bc.build_db(DB, "FAC01")
        r = rows()
        #        dau  gr exGR adjI gi exGI adjD cur  clo  gap  src known
        want = {
            ("2026-12", "P1"): [0, 10, 0, 0, 0, 0, 0, 10, 0, -10, 1, "f"],
            ("2026-12", "id:R60"): [0, 0, 0, 0, 0, 0, 0, 0, 8, 8, 0, "f"],
            ("2026-12", "INDB"): [0, 0, 0, 0, 0, 0, 0, 0, 20, 20, 0, "f"],
            ("2026-12", "id:R64"): [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 0, "f"],
            ("2026-12", "Q1"): [0, 0, 0, 0, 0, 0, 0, 0, 2, 2, 0, "f"],
            ("2026-12", "H1"): [0, 0, 0, 0, 0, 0, 0, 0, 4, 4, 0, "f"],
            ("2027-01", "INDB"): [20, 5, 2, 0, 3, 0, 0, 24, 20, -4, 5, "t"],
            ("2027-01", "id:R60"): [8, 0, 0, 0, 0, 0, 0, 8, 0, -8, 0, "t"],
            ("2027-01", "id:R64"): [1, 0, 0, 0, 0, 0, 0, 1, 0, -1, 0, "t"],
            ("2027-01", "Q1"): [2, 0, 0, 0, 0, 0, 0, 2, 0, -2, 0, "t"],
            ("2027-01", "H1"): [4, 0, 0, 0, 0, 0, 0, 4, 0, -4, 0, "t"],
            ("2027-01", "id:R99"): [0, 0, 0, 0, 0, 0, 0, 0, 3, 3, 0, "t"],
        }
        check("dung %d khoa %s" % (len(want), sorted(r)), sorted(r) == sorted(want))
        for k, w in want.items():
            check("%s = %s (got %s)" % (k, w, r.get(k)), r.get(k) == [float(x) for x in w[:10]] + w[10:])
        check("khong ma chuoi bang chot / ma nha may khac / ma DELETED khi co ma song",
              not {k[1] for k in r} & {"IndB", "KHAC", "P2", "OLD1", "OLD2", "Q1x", "R99X", "H"})
        check("start/end ky 2027-01 qua nam",
              lr.psql("SELECT DISTINCT start_utc || '|' || end_utc FROM mes_core.%s WHERE month = '2027-01'" % T, DB)
              == ["2026-12-31 10:00:00|2027-01-31 10:00:00"])
        st = {}
        e = bc.check_db(DB, "FAC01", st)
        check("--check sach %s" % e, e == [])
        check("stats: 12 dong, 0 lech, RETURN am 1 dong -4 o 2027-01 %s"
              % ((st.get("stock_period_rows"), st.get("stock_period_diff"), st.get("stock_period_neg_return")),),
              st.get("stock_period_rows") == 12 and st.get("stock_period_diff") == (0, 0, 0)
              and st.get("stock_period_neg_return") == {"2027-01": (1, -4.0)})
        check("stats: dong ton chot khong ra ma danh muc: 12 id:R60, 12 id:R64, 01 id:R99 = 3 %s"
              % st.get("stock_period_no_catalog"), st.get("stock_period_no_catalog") == 3)
        check("stats: ky dau 2026-12 %s" % st.get("stock_period_start_unknown"),
              st.get("stock_period_start_unknown") == ["2026-12"])
        # sun_reader doc duoc bang moi (GRANT ca schema)
        rd = sh(["docker", "exec", cname, "psql", "-U", "sun_dw", "-d", DB, "-XAtc",
                 "SET ROLE %s; SELECT count(*) FROM mes_core.%s" % (bc.READER_ROLE, T)])
        check("sun_reader SELECT duoc %s %s" % (rd.stdout.strip(), rd.stderr.strip()[:200]),
              rd.returncode == 0 and rd.stdout.strip().splitlines()[-1] == "12")

        # ---- (8) ky INVENTORY hai lan dong cung thang -> khong duoc im lang nhan doi
        pc(203, "2027-01", "2026-12-31 10:00:00", "2027-01-31 10:00:00")
        bc.build_db(DB, "FAC01")
        n = lr.psql("SELECT count(*) || '|' || count(DISTINCT (month, material_code)) FROM mes_core.%s" % T, DB)
        e = bc.check_db(DB, "FAC01")
        check("ky INVENTORY trung thang (%s) -> --check SAI (dim_period hoac %s) %s" % (n, T, e), e != [])
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])


_ENV0 = {k: os.environ.get(k) for k in ENV_KEYS}
if docker_ok():
    main()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)
restore_env(_ENV0)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
