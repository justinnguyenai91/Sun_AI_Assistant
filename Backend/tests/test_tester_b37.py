# -*- coding: utf-8 -*-
"""B37 — tester vong 1: co tinh lam hong canh luot quet po_quet_tram (PO -> tram, ngay x ca x co ca mac dinh).

Ca:
  * PO so lenh NULL: luot cung nha may -> canh; luot tro PO nha may KHAC (trung id) -> khong canh HOAC --check SAI
    (khong duoc tha im); luot tro PO 500 (co so lenh) nha may khac -> khong canh, n_rows canh cu khong doi;
  * tram DELETED -> van canh (nut tram DELETED van la nut); tram nha may khac / tram khong ton tai -> khong canh;
  * PO DELETED co luot quet -> khong canh, khong nut; PO HIDDEN -> canh;
  * qua dem + ranh gioi nam: ca dem ngay SX 31/12 quet luc 01/01 02:00 -> canh ngay 31/12, khong sang 01/01;
  * ca: NULL / ma la / ma chi con dong DELETED / ma cua nha may khac / chu thuong -> gom ve ca 1, co mac dinh,
    canh RIENG voi ca that cung ma;
  * luot huy / khong phai quet cuoi -> khong canh;
  * i_scan_date NULL -> khong canh HOAC --check SAI;
  * DJVN moc go-live: luot 31/05 cua PO chay qua moc -> khong canh ngay 31/05, co canh 01/06;
  * them 10.000 canh N1 vao mot tram -> --check sach, di 4 buoc tu nut nhieu canh nhat < 1 s, khong trung nut;
  * bang quet rong -> --check sach, cong nguoc 0.

Container tam sun_test_<ngau nhien>, thu muc mkdtemp xoa qua dung bien do. Khong dung sun_dw / _data. Khong Groq/MES.
Chay:  python tests/test_tester_b37.py   (tu thu muc Backend).
"""
import io
import logging
import os
import secrets
import shutil
import sys
import tempfile
import time

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import build_sun_core as bsc  # noqa: E402
from _fact_base import DB, IMAGE, docker_ok, restore_env, sh  # noqa: E402
from _sun_core_base import DJVN, SAVED_KEYS, Hoi, start  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def has(errs, *wants):
    return all(any(w in e for e in errs) for w in wants)


QT = ("SELECT coalesce(string_agg(concat_ws(':', src_id, dst_id, first_date, last_date, shift, shift_defaulted, "
      "n_rows), ',' ORDER BY src_id, dst_id, first_date, shift, shift_defaulted), '-') FROM mes_core.kg_edge "
      "WHERE rel = 'po_quet_tram'")


def seed(T):
    ins = T.ins
    ins("t_md_shift_info", i_shift_info_id=2, i_code="D001002", i_state="RUNNING")
    ins("t_md_shift_info", i_shift_info_id=3, i_code="D001007", i_state="DELETED")
    # ma ca cua nha may khac lot vao raw TMS
    ins("t_md_shift_info", i_shift_info_id=4, i_code="D001006", i_factory_code="DJVN1", i_state="RUNNING")
    # PO so lenh NULL, PO DELETED, PO HIDDEN
    for pid, no, stt in ((505, None, "RUNNING"), (506, "PO6", "DELETED"), (507, "PO7", "HIDDEN")):
        ins("t_md_production_order", i_prod_order_id=pid, i_prod_order_no=no, line_id=1, model_id=42,
            i_plan_date="2026-09-17", i_prod_status="D019003", i_po_type="D020001", i_plan_qty=10, i_state=stt)
    ins("t_md_work_station", workstation_id=107, process_id=10, i_code="W7", i_name="w107 xoa", i_state="DELETED")
    T.scan(3002, i_prod_order_id=505, i_scan_date="2026-09-20", i_scan_time="2026-09-20 10:00")
    # PO 500 (co so lenh) nhung ma nha may cua PO la DJVN1 -> core_20 khong noi, khong canh, canh 17/09 van n 3
    T.scan(3003, i_prod_order_factory_code="DJVN1")
    T.scan(3010, workstation_id=107, i_scan_date="2026-09-18", i_scan_time="2026-09-18 10:00")
    T.scan(3011, workstation_id=107, i_scan_date="2026-09-18", i_scan_time="2026-09-18 11:00")
    T.scan(3020, i_prod_order_id=506)
    T.scan(3021, i_prod_order_id=507)
    # qua dem + ranh gioi nam
    T.scan(3030, i_shift="D001002", i_scan_date="2026-12-31", i_scan_time="2027-01-01 02:00")
    T.scan(3031, i_shift="D001002", i_scan_date="2027-01-01", i_scan_time="2027-01-01 21:00")
    T.scan(3032, i_shift="D001002", i_scan_date="2026-12-31", i_scan_time="2026-12-31 22:00")
    # ca: that / NULL / la / chi DELETED / nha may khac / chu thuong
    T.scan(3040, i_scan_date="2026-09-19", i_scan_time="2026-09-19 10:00")
    for sid, sh_ in ((3041, None), (3042, "D001009"), (3043, "D001007"), (3044, "D001006"), (3045, "d001001")):
        T.scan(sid, i_shift=sh_, i_scan_date="2026-09-19", i_scan_time="2026-09-19 10:00")
    # huy / khong phai quet cuoi
    T.scan(3050, i_cancel_time="2026-09-17 11:00")
    T.scan(3051, final_yn="N")


WANT = ("500:100:2026-09-17:2026-09-17:D001001:f:3,"
        "500:100:2026-09-19:2026-09-19:D001001:f:1,"
        "500:100:2026-09-19:2026-09-19:D001001:t:5,"
        "500:100:2026-12-31:2026-12-31:D001002:f:2,"
        "500:100:2027-01-01:2027-01-01:D001002:f:1,"
        "500:107:2026-09-18:2026-09-18:D001001:f:2,"
        "505:100:2026-09-20:2026-09-20:D001001:f:1,"
        "507:100:2026-09-17:2026-09-17:D001001:f:1")


def build_ok(db, fac):
    try:
        bc.build_db(db, fac)
        return ""
    except bc.CoreError as ex:
        return str(ex)[-300:]


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_b37_")
    saved = {k: os.environ.get(k) for k in SAVED_KEYS}
    try:
        got = start(cname, tmp, check)
        if got is None:
            return
        T, D = got
        q = T.q
        seed(T)
        err = build_ok(DB, "FAC01")
        check("dung TMS du lieu ban -> xong %s" % err, err == "")
        st = {}
        e = bc.check_db(DB, "FAC01", st)
        check("TMS du lieu ban -> --check sach %s" % e, e == [])
        got_e = q(QT)
        check("canh po_quet_tram dung tung canh:\n  duoc %s\n  muon %s" % (got_e, WANT), got_e == [WANT])
        # fact 18 dong; loai ra: 3003 (PO nha may khac), 3020 (PO DELETED) = 2
        ks = (st.get("kg_sum") or {}).get("po_quet_tram")
        check("cong nguoc 0/0, sum n_rows 16 = 16 luot fact thanh canh, loai ra 2 %s" % (ks,), ks == (0, 0, 16, 16, 2))
        kd = (st.get("kg_daily") or {}).get("FAC01|po_quet_tram")
        check("kg_daily TMS 8 canh, 16 luot, 6 ngay, 1 canh ca mac dinh %s" % (kd,), kd == (8, 16, 6, 1))
        check("PO DELETED 506: khong nut, khong canh",
              q("SELECT count(*) FROM mes_core.kg_node WHERE node_type = 'po' AND node_id = 506") == ["0"] and
              q("SELECT count(*) FROM mes_core.kg_edge WHERE src_type = 'po' AND src_id = 506") == ["0"])
        check("tram DELETED 107 la nut (canh khong gay)",
              q("SELECT state FROM mes_core.kg_node WHERE node_type = 'work_station' AND node_id = 107") == ["DELETED"])
        check("khong canh nao toi tram 999",
              q("SELECT count(*) FROM mes_core.kg_edge WHERE dst_type = 'work_station' AND dst_id = 999") == ["0"])
        # rel khac khong mang ca
        check("rel khac po_quet_tram khong mang ca",
              q("SELECT count(*) FROM mes_core.kg_edge WHERE rel <> 'po_quet_tram' AND (shift IS NOT NULL OR "
                "shift_defaulted IS NOT NULL)") == ["0"])

        # ---- PO so lenh NULL, luot tro nha may KHAC (ca bien coder neu): khong duoc tha im
        T.scan(3060, i_prod_order_id=505, i_prod_order_factory_code="DJVN1", i_scan_date="2026-09-21",
               i_scan_time="2026-09-21 10:00")
        err = build_ok(DB, "FAC01")
        e = bc.check_db(DB, "FAC01") if not err else ["dung loi: " + err]
        edge = q("SELECT count(*) FROM mes_core.kg_edge WHERE rel = 'po_quet_tram' AND src_id = 505 "
                 "AND first_date = '2026-09-21'")
        print("   [thong tin] PO so lenh NULL + luot nha may khac: canh 21/09 = %s, --check = %s" % (edge, e[:3]))
        check("PO so lenh NULL + luot tro PO DJVN1: khong canh HOAC --check SAI (khong tha im) canh=%s %s" % (edge, e),
              edge == ["0"] or e != [])
        check("... neu co canh thi --check noi ro lech tinh lai doc lap %s" % e,
              edge == ["0"] or has(e, "kg_edge lech phep tinh lai doc lap"))
        # cung ca nhung ma nha may cua PO tren luot NULL
        q("UPDATE public.t_production_scan SET i_prod_order_factory_code = NULL WHERE i_scan_id = 3060")
        err = build_ok(DB, "FAC01")
        e = bc.check_db(DB, "FAC01") if not err else ["dung loi: " + err]
        edge = q("SELECT count(*) FROM mes_core.kg_edge WHERE rel = 'po_quet_tram' AND src_id = 505 "
                 "AND first_date = '2026-09-21'")
        check("PO so lenh NULL + luot ma nha may PO NULL: khong canh HOAC --check SAI canh=%s %s" % (edge, e),
              edge == ["0"] or e != [])
        q("UPDATE public.t_production_scan SET i_state = 'DELETED' WHERE i_scan_id = 3060")

        # ---- i_scan_date NULL
        T.scan(3070, i_scan_date=None, i_scan_time="2026-09-22 10:00")
        err = build_ok(DB, "FAC01")
        e = bc.check_db(DB, "FAC01") if not err else ["dung loi: " + err]
        edge = q("SELECT count(*) FROM mes_core.kg_edge WHERE rel = 'po_quet_tram' AND first_date IS NULL")
        print("   [thong tin] i_scan_date NULL: canh first NULL = %s, --check = %s" % (edge, e))
        check("i_scan_date NULL: khong canh ngay NULL HOAC --check SAI canh=%s %s" % (edge, e), edge == ["0"] or e != [])
        check("... neu co canh ngay NULL thi --check noi first_date NULL %s" % e,
              edge == ["0"] or has(e, "canh muc ngay first_date NULL"))
        q("UPDATE public.t_production_scan SET i_state = 'DELETED' WHERE i_scan_id = 3070")
        err = build_ok(DB, "FAC01")
        check("bo hai luot pha -> sach %s" % err, err == "" and bc.check_db(DB, "FAC01") == [] and q(QT) == [WANT])

        # ---- tram nha may khac / khong ton tai / NULL: fact giu dong (workstation NULL, --check cu bao), khong canh,
        # khong loi kg nao
        T.scan(3012, workstation_i_factory_code="DJVN1")
        T.scan(3013, workstation_id=999)
        T.scan(3014, workstation_id=None)
        err = build_ok(DB, "FAC01")
        st = {}
        e = bc.check_db(DB, "FAC01", st) if not err else ["dung loi: " + err]
        check("tram la: chi loi fact cu (workstation_code NULL), khong loi kg_edge %s" % e,
              e != [] and all(x.startswith("fact_production_scan.") for x in e))
        check("tram la: canh khong doi %s" % q(QT), q(QT) == [WANT])
        ks = (st.get("kg_sum") or {}).get("po_quet_tram")
        check("tram la: cong nguoc 0/0, loai ra 5 %s" % (ks,), ks == (0, 0, 16, 16, 5))
        q("UPDATE public.t_production_scan SET i_state = 'DELETED' WHERE i_scan_id IN (3012, 3013, 3014)")

        # ---- DJVN moc go-live 2026-06: PO 520 ke hoach 20/05 quet 31/05 + 01/06; PO 521 chi quet 31/05
        for pid, pd in ((520, "2026-05-20"), (521, "2026-05-10")):
            D.ins("t_md_production_order", i_prod_order_id=pid, i_prod_order_no="PO%d" % pid, line_id=1, model_id=42,
                  i_plan_date=pd, i_prod_status="D019003", i_po_type="D020001", i_plan_qty=10, i_state="RUNNING")
        D.scan(4001, i_prod_order_id=520, i_scan_date="2026-05-31", i_scan_time="2026-06-01 02:00")
        D.scan(4002, i_prod_order_id=520, i_scan_date="2026-06-01", i_scan_time="2026-06-01 10:00")
        D.scan(4003, i_prod_order_id=521, i_scan_date="2026-05-31", i_scan_time="2026-05-31 10:00")
        err = build_ok(DJVN, "DJVN1")
        dst = {}
        e = bc.check_db(DJVN, "DJVN1", dst) if not err else ["dung loi: " + err]
        check("DJVN go-live -> dung + --check sach %s" % e, e == [])
        dj = D.q("SELECT coalesce(string_agg(concat_ws(':', src_id, first_date, n_rows), ',' ORDER BY src_id, "
                 "first_date), '-') FROM mes_core.kg_edge WHERE rel = 'po_quet_tram' AND src_id IN (520, 521)")
        check("DJVN: chi canh 520 ngay 01/06 (31/05 truoc moc, 521 khong nut) %s" % dj, dj == ["520:2026-06-01:1"])

        # ---- 10.000 canh N1 vao tram 100 (100 PO x 100 ngay)
        q("CREATE TEMP TABLE tp AS SELECT o.*, g FROM public.t_md_production_order o, generate_series(0, 99) g "
          "WHERE o.i_prod_order_id = 500; UPDATE tp SET i_prod_order_id = 10000 + g, i_prod_order_no = 'PX' || g; "
          "ALTER TABLE tp DROP COLUMN g; INSERT INTO public.t_md_production_order SELECT * FROM tp")
        q("CREATE TEMP TABLE ts AS SELECT s.*, g FROM public.t_production_scan s, generate_series(0, 9999) g "
          "WHERE s.i_scan_id = 1001; UPDATE ts SET i_scan_id = 100000 + g, i_prod_order_id = 10000 + g / 100, "
          "i_scan_date = to_char(DATE '2026-01-01' + g % 100, 'YYYY-MM-DD'), "
          "i_scan_time = DATE '2026-01-01' + g % 100 + TIME '10:00', i_shift = CASE WHEN g % 7 = 0 THEN NULL "
          "ELSE i_shift END; ALTER TABLE ts DROP COLUMN g; INSERT INTO public.t_production_scan SELECT * FROM ts")
        t0 = time.time()
        err = build_ok(DB, "FAC01")
        t1 = time.time()
        st = {}
        e = bc.check_db(DB, "FAC01", st) if not err else ["dung loi: " + err]
        t2 = time.time()
        print("   [thong tin] +10k canh: dung %.1f s, --check %.1f s" % (t1 - t0, t2 - t1))
        check("+10k canh N1: dung + --check sach %s" % e, e == [])
        kd = (st.get("kg_daily") or {}).get("FAC01|po_quet_tram")
        check("+10k canh N1: 10.008 canh, 10.016 luot %s" % (kd,), kd is not None and kd[:2] == (10008, 10016))
        H = Hoi(cname, tmp)
        check("dung sun_core -> 0", H.run() == 0)
        sst = {}
        e = bsc.check_errs(sst)
        check("sun_core --check sach %s" % e, e == [])
        kw = (sst.get("kg_walk") or {}).get("FAC01")
        print("   [thong tin] kg_walk FAC01 %s" % (kw,))
        check("nut nhieu canh nhat TMS = work_station:100, 4 buoc < 1000 ms %s" % (kw,),
              kw is not None and kw[0] == "work_station:100" and kw[2] < bsc.KG_WALK_MAX_MS)
        rc, out, err = H.reader(bsc.walk_sql("FAC01", "work_station", 100, steps=1))
        lines = out.splitlines()
        pos = {x for x in lines if x.startswith("po:")}
        check("1 buoc tu tram 100: 103 PO (500, 505, 507, 10000..10099), khong trung dong %s %d" % (err, len(pos)),
              rc == 0 and len(pos) == 103 and len(lines) == len(set(lines)) and "po:506" not in pos)
        t0 = time.time()
        rc, out, err = H.reader(bsc.walk_sql("FAC01", "work_station", 100, steps=bsc.KG_WALK_STEPS))
        lines = out.splitlines()
        check("4 buoc tu tram 100 chay (%.2f s), khong trung, khong nut DJVN-only %s" % (time.time() - t0, err),
              rc == 0 and len(lines) == len(set(lines)) and len(lines) > 103)
        rc, out, err = H.reader("SELECT count(*) FROM core.kg_edge WHERE factory = 'FAC01' AND rel = 'po_quet_tram'")
        check("view core.kg_edge TMS 10.008 canh po_quet_tram %s %s" % (out, err), rc == 0 and out == "10008")

        # ---- bang quet rong
        q("DELETE FROM public.t_md_production_order WHERE i_prod_order_id >= 10000; "
          "UPDATE public.t_production_scan SET i_state = 'DELETED'")
        err = build_ok(DB, "FAC01")
        st = {}
        e = bc.check_db(DB, "FAC01", st) if not err else ["dung loi: " + err]
        check("khong con luot quet hop le -> --check sach %s" % e, e == [])
        check("khong canh po_quet_tram, cong nguoc 0 %s %s" % (q(QT), st.get("kg_sum")),
              q(QT) == ["-"] and (st.get("kg_sum") or {}).get("po_quet_tram", (0,) * 5)[:4] == (0, 0, 0, 0))
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


_ENV0 = {k: os.environ.get(k) for k in SAVED_KEYS}
if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)
restore_env(_ENV0)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
