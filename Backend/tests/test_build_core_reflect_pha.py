# -*- coding: utf-8 -*-
"""B08e2 — kiem thu doc lap (sun-tester): co tinh lam hong bo loc i_reflect = 'Y'.

Ca: (r1) gia tri reflect la: 'y' thuong, ' Y' / 'Y ' co khoang trang, '' rong, NULL, qty am -> deu bi loai (nhu API
gui reflect=Y khop dung chuoi), --check sach, dem dung so luot / san pham bi loai; (r2) ranh gioi 31/12-01/01: luot N
dem 31/12 gio VN khong vao facts_daily_output ngay nao; (r3) cot night_scan_no_calendar (core_55): luot N luc 22:00
gio VN khong duoc bat co dem; dot bien bo reflect khoi phan quet dem cua _line_min_keys_sql -> --check phai bao;
(r4) canh po_quet_tram: PO chi co luot N -> khong co canh; (r5) DJVN: PO ke hoach truoc moc, luot Y TRUOC moc + luot
N SAU moc -> PO bi loai, --check sach; PO ke hoach sau moc chi co luot N -> PO giu, khong luot nao; (r6) DJVN luot N
sau moc mang ngay quet rac (dong bi loai duoc phep mang ngay rac) -> build + --check khong duoc vo. Vong 2: (r7) TMS
(khong moc) va (r8) DJVN (co moc) dem "da bo" gom luot ngay NULL / rac / khoang trang / 2026-02-30 / 2026/06/01.

Chay:  python tests/test_build_core_reflect_pha.py   (tu thu muc Backend). Khong goi Groq / MES.
Container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do. Khong dung sun_dw / _data.
"""
import io
import logging
import os
import secrets
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _fact_base import ENV_KEYS, FIXTURE, Env, docker_ok, insert, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
DJ = "raw_djvn_20260918"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def ids(db, t, col, where=""):
    return lr.psql("SELECT coalesce(string_agg(%s::text, ',' ORDER BY %s), '') FROM mes_core.%s %s"
                   % (col, col, t, where), db)[0]


def safe(fn):
    try:
        return fn(), None
    except Exception as ex:  # noqa: BLE001
        return None, "%s: %s" % (type(ex).__name__, str(ex)[-300:])


def main():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    real_lm = bc._line_min_keys_sql
    try:
        if not start_db(cname, check):
            return
        E = Env(None)
        E.seed_base()
        # (r1) reflect la
        for sid, refl, qty in ((2001, "y", 3), (2002, " Y", 5), (2003, "Y ", 7), (2004, "", 13), (2005, None, 17),
                               (2006, "N", -4)):
            E.scan(sid, i_reflect=refl, i_serial_qty=qty)
        # (r2) ranh gioi nam: N luc 31/12 23:30 VN (16:30 UTC), Y luc 01/01 00:30 VN
        E.scan(2010, i_reflect="N", i_scan_date="2025-12-31", i_scan_time="2025-12-31 16:30", i_serial_qty=50)
        E.scan(2011, i_reflect="Y", i_scan_date="2026-01-01", i_scan_time="2025-12-31 17:30", i_serial_qty=2)
        # (r3) lich ca ngay 06:00-14:00 cua process cuoi 17/09; luot N luc 22:00 VN (15:00 UTC) -> khong co dem
        insert(E.db, "t_md_work_calendar_summary", "FAC01", i_work_calendar_summary_id=9001, process_id=10,
               work_date="2026-09-17", i_shift_code="D001001", i_type="D045001", start_time="06:00",
               end_time="14:00", work_time=28800, rest_time=0, over_time=0, i_state="RUNNING")
        E.scan(2020, i_reflect="N", i_scan_time="2026-09-17 15:00", i_serial_qty=9)
        # (r4) PO 501 chi co luot N
        E.ins("t_md_production_order", i_prod_order_id=501, i_prod_order_no="PO501", line_id=1, model_id=42,
              i_plan_date="2026-09-17", i_prod_status="D019003", i_po_type="D020001", i_plan_qty=10,
              i_actual_qty=3, i_state="RUNNING")
        E.scan(2030, i_prod_order_id=501, i_reflect="N", i_serial_qty=1)

        r, ex = safe(lambda: bc.build_db(E.db, "FAC01"))
        check("(r1) build khong vo %s" % ex, ex is None)
        fact = ids(E.db, "fact_production_scan", "scan_id")
        check("(r1) fact chi luot 'Y' dung chuoi (1001-1003, 2011): %s" % fact, fact == "1001,1002,1003,2011")
        st = {}
        e, ex = safe(lambda: bc.check_db(E.db, "FAC01", st))
        check("(r1) --check sach %s %s" % (e, ex), ex is None and not e)
        # bi loai: 2001..2006 (3+5+7+13+17-4=41), 2010 (50), 2020 (9), 2030 (1) -> 9 luot / 101
        check("(r1) dem bo 9 luot / 101 sp %s" % ((st.get("scan_reflect_dropped"), st.get("scan_reflect_dropped_qty")),),
              st.get("scan_reflect_dropped") == 9 and str(st.get("scan_reflect_dropped_qty")) in ("101", "101.0"))
        fo = E.q("SELECT coalesce(string_agg(date || ':' || qty, ',' ORDER BY date), '') FROM mes_core.facts_daily_output")
        check("(r2) facts_daily_output khong co 31/12, 01/01 = 2, 17/09 = 3: %s" % fo,
              fo == ["2026-01-01:2,2026-09-17:3"])
        ns = E.q("SELECT coalesce(string_agg(date || ':' || night_scan_no_calendar, ','), '') "
                 "FROM mes_core.fact_line_work_minutes")
        check("(r3) night_scan_no_calendar false (luot dem la N) %s" % ns, ns == ["2026-09-17:false"])
        kq = E.q("SELECT count(*) FROM mes_core.kg_edge WHERE rel = 'po_quet_tram' AND src_id = 501")
        check("(r4) PO 501 (chi luot N) khong co canh po_quet_tram %s" % kq, kq == ["0"])
        kp = E.q("SELECT count(*) FROM mes_core.kg_edge WHERE rel = 'po_tren_line' AND src_id = 501")
        check("(r4) PO 501 van co canh po_tren_line (PO khong bi loai o TMS) %s" % kp, kp == ["1"])

        # (r3) dot bien: kiem doc lap gio line quen reflect -> phai bao lech co dem
        bc._line_min_keys_sql = lambda f: real_lm(f).replace(" AND i_reflect IN ('Y')", "")
        try:
            e, ex = safe(lambda: bc.check_db(E.db, "FAC01"))
        finally:
            bc._line_min_keys_sql = real_lm
        check("(r3) dot bien bo reflect o _line_min_keys_sql -> --check bao %s %s" % (e, ex), ex is None and bool(e))

        # (r7) vong 2: TMS (khong moc go-live) — luot N ngay NULL / rac / khoang trang / 30-02 / dang 2026/06/01 deu
        # dem vao "da bo" (khong co moc thi moi luot N deu bi loai vi reflect), build + --check khong vo
        for sid, d, qty in ((3001, None, 100), (3002, "rac", 200), (3003, " 2026-06-01 ", 400),
                            (3004, "2026-02-30", 800), (3005, "2026/06/01", 1600)):
            E.scan(sid, i_reflect="N", i_scan_date=d, i_serial_qty=qty)
        _, ex_b = safe(lambda: bc.build_db(E.db, "FAC01"))
        check("(r7) TMS luot N ngay rac: build khong vo %s" % ex_b, ex_b is None)
        st = {}
        e, ex = safe(lambda: bc.check_db(E.db, "FAC01", st))
        check("(r7) TMS --check khong vo va sach %s %s" % (ex, e), ex is None and not e)
        check("(r7) TMS dem bo 14 luot / 3201 sp (9 / 101 cu + 5 luot ngay NULL/rac 3100) %s"
              % ((st.get("scan_reflect_dropped"), st.get("scan_reflect_dropped_qty")),),
              st.get("scan_reflect_dropped") == 14 and str(st.get("scan_reflect_dropped_qty")) in ("3201", "3201.0"))
        check("(r7) TMS fact van chi 4 luot Y %s" % ids(E.db, "fact_production_scan", "scan_id"),
              ids(E.db, "fact_production_scan", "scan_id") == "1001,1002,1003,2011")

        # (r5)(r6) DJVN
        lr.psql("CREATE DATABASE %s" % DJ)
        with open(FIXTURE, "r", encoding="utf-8") as f:
            schema = f.read()
        rr = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", DJ, "-X", "-q", "-v", "ON_ERROR_STOP=1",
                 "-f", "-"], input=schema, stdin=None)
        check("(r5) nap fixture DJVN", rr.returncode == 0)
        ins = lambda t, **kw: insert(DJ, t, "DJVN1", **kw)  # noqa: E731
        ins("t_md_line", line_id=1, part_id=1, i_code="L01", i_name="l1", i_state="RUNNING")
        ins("t_md_process", process_id=10, line_id=1, i_code="P1", name="p1", final_yn="Y", i_state="RUNNING")
        ins("t_md_work_station", workstation_id=100, process_id=10, i_code="W1", i_name="w1", i_state="RUNNING")
        ins("t_md_material_master", i_material_master_id=40, i_code="M1", i_name="m1", i_state="RUNNING")
        ins("t_md_bom", i_bom_id=42, material_parent_code_id=40)
        ins("t_md_shift_info", i_shift_info_id=1, i_code="D001001", i_state="RUNNING")
        for pid, pd in ((801, "2026-05-20"), (802, "2026-06-05"), (803, "2026-05-20")):
            ins("t_md_production_order", i_prod_order_id=pid, i_prod_order_no="PO%d" % pid, line_id=1, model_id=42,
                i_plan_date=pd, i_prod_status="D019003", i_po_type="D020001", i_plan_qty=10,
                i_actual_qty=3, i_state="RUNNING")

        def sc(sid, pid, refl, d, qty, **kw):
            base = dict(i_scan_id=sid, i_prod_order_id=pid, workstation_id=100, final_yn="Y", i_state="RUNNING",
                        i_scan_date=d, i_scan_time="%s 03:00" % d, scan_type="SERIAL", i_serial_qty=qty,
                        i_shift="D001001", i_reflect=refl)
            base.update(kw)
            ins("t_production_scan", **base)
        sc(8001, 801, "Y", "2026-05-28", 10)   # Y truoc moc
        sc(8002, 801, "N", "2026-06-03", 20)   # N sau moc
        sc(8003, 802, "N", "2026-06-06", 30)   # PO sau moc, chi N
        sc(8004, 803, "Y", "2026-06-02", 4)    # doi chung: giu
        bc.build_db(DJ, "DJVN1")
        po = ids(DJ, "fact_production_order", "po_id")
        check("(r5) PO 801 (Y truoc moc + N sau moc) bi loai; 802, 803 giu: %s" % po, po == "802,803")
        check("(r5) fact scan chi 8004: %s" % ids(DJ, "fact_production_scan", "scan_id"),
              ids(DJ, "fact_production_scan", "scan_id") == "8004")
        st = {}
        e = bc.check_db(DJ, "DJVN1", st)
        check("(r5) --check sach %s" % e, not e)
        check("(r5) dem bo 2 luot / 50 sp (8002, 8003; khong tinh 8001 truoc moc) %s"
              % ((st.get("scan_reflect_dropped"), st.get("scan_reflect_dropped_qty")),),
              st.get("scan_reflect_dropped") == 2 and str(st.get("scan_reflect_dropped_qty")) in ("50", "50.0"))

        # (r6) luot N ngay rac. Doi chung: luot DELETED ngay rac (da duoc phep tu truoc B08e2).
        sc(8010, 803, "Y", "2026-06-02", 1, i_state="DELETED", i_scan_date="rac-01")
        _, ex_b = safe(lambda: bc.build_db(DJ, "DJVN1"))
        e_c, ex_c = safe(lambda: bc.check_db(DJ, "DJVN1"))
        check("(r6) doi chung DELETED ngay rac: build %s / --check %s %s" % (ex_b, ex_c, e_c),
              ex_b is None and ex_c is None and not e_c)
        sc(8011, 803, "N", "2026-06-02", 1, i_scan_date="rac-02")
        _, ex_b = safe(lambda: bc.build_db(DJ, "DJVN1"))
        check("(r6) luot N ngay rac: build khong vo %s" % ex_b, ex_b is None)
        e_c, ex_c = safe(lambda: bc.check_db(DJ, "DJVN1"))
        check("(r6) luot N ngay rac: --check khong vo va sach %s %s" % (ex_c, e_c), ex_c is None and not e_c)

        # (r8) vong 2: DJVN (moc 2026-06-01) — dem "da bo" = luot N co ngay >= moc HOAC ngay NULL / rac (nhu
        # go_live_cond cho ngay NULL qua moc). Truoc moc (ke ca co khoang trang) khong dem.
        for sid, d, qty in ((8020, None, 100), (8021, " 2026-06-02 ", 200), (8022, " 2026-05-02 ", 400),
                            (8023, "2026-02-30", 800), (8024, "2026/06/01", 1600)):
            sc(sid, 803, "N", "2026-06-02", qty, i_scan_date=d)
        _, ex_b = safe(lambda: bc.build_db(DJ, "DJVN1"))
        check("(r8) DJVN luot N ngay NULL/khoang trang/30-02/dang /: build khong vo %s" % ex_b, ex_b is None)
        st = {}
        e_c, ex_c = safe(lambda: bc.check_db(DJ, "DJVN1", st))
        check("(r8) DJVN --check khong vo va sach %s %s" % (ex_c, e_c), ex_c is None and not e_c)
        # 8002 (20), 8003 (30), 8011 rac-02 (1), 8020 NULL (100), 8021 ' 2026-06-02 ' (200), 8023 30-02 (800),
        # 8024 '2026/06/01' (1600) -> 7 luot / 2751; 8022 ' 2026-05-02 ' truoc moc khong dem
        check("(r8) DJVN dem bo 7 luot / 2751 sp %s"
              % ((st.get("scan_reflect_dropped"), st.get("scan_reflect_dropped_qty")),),
              st.get("scan_reflect_dropped") == 7 and str(st.get("scan_reflect_dropped_qty")) in ("2751", "2751.0"))
        # Ghi nhan: '2026/05/01' — Postgres ::date doc duoc (01/05, truoc moc) nhung _claim_date_ok coi la rac -> dem
        sc(8025, 803, "N", "2026-06-02", 3200, i_scan_date="2026/05/01")
        st = {}
        e_c, ex_c = safe(lambda: bc.check_db(DJ, "DJVN1", st))
        check("(r8) DJVN them '2026/05/01': --check khong vo va sach %s %s" % (ex_c, e_c), ex_c is None and not e_c)
        print("  ghi nhan (r8) '2026/05/01' truoc moc -> dem bo %s luot / %s sp (7 / 2751 neu doc nhu ::date)"
              % (st.get("scan_reflect_dropped"), st.get("scan_reflect_dropped_qty")))
    finally:
        bc._line_min_keys_sql = real_lm
        sh(["docker", "rm", "-f", "-v", cname])
        restore_env(saved)


if docker_ok():
    main()
else:
    check("docker / image sun-postgres khong co", False)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
