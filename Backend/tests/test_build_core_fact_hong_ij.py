# -*- coding: utf-8 -*-
"""Ca co tinh lam hong fact_defect (B03c): nhan nhan serial / dong model, trung id nguon, qty/ngay rac, PO nha
may khac, DEM DUNG SO LOI (serial + model, dong con mo coi, bang con nha may khac, ban bung BOM, raw thieu bang),
danh muc ca rong va bien loc rong ((i), (j), (i6-7)).
Tach tu test_build_core_fact_hong.py (B20c, ca giu nguyen) — bo do mat ~21,5 phut (1.292 s) khi tang 1 chay song
song, vuot quy tac 15 phut; hai nua ~ ngang nhau. Nen chung (container, fixture, du lieu co ban, dong ho theo khoi)
o _fact_base.py.

Chay:  python tests/test_build_core_fact_hong_ij.py   (tu thu muc Backend). Khong goi Groq / MES.
Tao container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa
qua dung bien do. Khong dung toi sun_dw, sun_postgres hay _data.
"""
import io
import logging
import os
import secrets
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402

from _fact_base import ENV_KEYS, IMAGE, Clock, Env, docker_ok, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
CLOCK = Clock("nen")
CLOCK.install()
blk = CLOCK.blk
n_checks = 0


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    CLOCK.count(1)
    if not cond:
        fails += 1
        print("SAI ", name)


def note(msg):
    print("GHI NHAN", msg)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_bci_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db = E.db
        q, ins, run, chk, errs, n, qty, only_core = E.q, E.ins, E.run, E.chk, E.errs, E.n, E.qty, E.only_core
        # Nhu bo fact_hong (B03z): `e = errs()` roi `chk()` tren CUNG trang thai la tra hai lan cho mot ket qua ->
        # chi giu duong main --check o ca dau moi khoi, cac cho khac so bang `e`.
        # Cung du lieu co ban voi bo fact_hong (PO 500 3 luot quet). Ben kia (f)..(h) moi ca deu don dong cua minh
        # truoc khi sang (i) -> bat dau tu seed_base la dung trang thai (i) tung thay khi con chung mot file.
        E.seed_base()
        scan = E.scan
        # ------------------------------------------------------------------ (i) B03c: fact_defect
        blk("(i)")
        nd = lambda: int(q("SELECT count(*) FROM mes_core.fact_defect")[0])  # noqa: E731
        ins("t_process_defect", process_defect_id=2000, workstation_id=100, i_prod_order_plan_id=500,
            defect_date="2026-09-17", shift="D001001", reason="xuoc", i_state="RUNNING")
        ins("t_serial_process_defect", process_defect_id=2000, label_id=7)
        ins("t_part_defect", part_defect_id=3000, line_id=1, process_id=10, workstation_id=100, material_id=40,
            prod_order_id=500, defect_qty=2.5, defect_date="2026-09-17", shift="D001001", defect_reason="R1",
            defect_detail="vo", action="A1", i_state="RUNNING")
        ok = run() == 0 and chk() == 0 and nd() == 2
        check("(i) co ban defect -> dung 0, --check 0 %s" % ("" if ok else errs()), ok)

        mode = lambda i: q("SELECT register_mode||':'||qty FROM mes_core.fact_defect WHERE src_id=%d" % i)  # noqa: E731
        # (i1) nhieu nhan serial cho cung mot loi -> KHONG duoc nhan dong, qty = so nhan
        ins("t_serial_process_defect", process_defect_id=2000, label_id=8)
        check("(i1) 2 nhan serial -> van 1 dong, qty 2 (%s)" % mode(2000),
              run() == 0 and nd() == 2 and mode(2000) == ["serial:2"] and chk() == 0)
        q("DELETE FROM public.t_serial_process_defect WHERE label_id=8")
        # (i1e) hai dong nhan serial y het nhau (raw mat khoa chinh sau pg_restore -t) -> mot san pham,
        # qty KHONG duoc cong du
        ins("t_serial_process_defect", process_defect_id=2000, label_id=7)
        check("(i1e) nhan serial trung -> qty van 1 (%s)" % mode(2000),
              run() == 0 and nd() == 2 and mode(2000) == ["serial:1"] and chk() == 0)
        q("DELETE FROM public.t_serial_process_defect WHERE process_defect_id=2000")
        # (i1f) dong serial khong co nhan: khong dem DISTINCT duoc -> lui ve dem dong, khong ra qty 0
        ins("t_serial_process_defect", process_defect_id=2000, label_id=None)
        check("(i1f) nhan NULL -> lui ve dem dong, qty 1 (%s)" % mode(2000),
              run() == 0 and nd() == 2 and mode(2000) == ["serial:1"] and chk() == 0)
        ins("t_serial_process_defect", process_defect_id=2000, label_id=7)
        check("(i1f) mot dong khong nhan + mot nhan -> qty 2 (%s)" % mode(2000),
              run() == 0 and mode(2000) == ["serial:2"] and chk() == 0)
        q("DELETE FROM public.t_serial_process_defect WHERE label_id IS NULL")
        check("sau (i1f) sach", run() == 0 and mode(2000) == ["serial:1"] and chk() == 0)
        # (i1c) vua co nhan serial vua co dong model -> serial thang, qty lay theo nhan
        ins("t_model_process_defect", process_defect_id=2000, defect_qty=273)
        check("(i1c) serial + model -> serial thang (%s)" % mode(2000),
              run() == 0 and nd() == 2 and mode(2000) == ["serial:1"] and chk() == 0)
        q("DELETE FROM public.t_model_process_defect WHERE process_defect_id=2000")
        # (i1d) chi co dong model -> mode model, qty = defect_qty; bo di thi ve 'none' qty 1
        ins("t_model_process_defect", process_defect_id=2014, defect_qty=273)
        ins("t_process_defect", process_defect_id=2014, workstation_id=100, defect_date="2026-09-17",
            i_state="RUNNING")
        check("(i1d) chi co model -> model:273 (%s)" % mode(2014),
              run() == 0 and nd() == 3 and mode(2014) == ["model:273"] and chk() == 0)
        q("DELETE FROM public.t_model_process_defect WHERE process_defect_id=2014")
        check("(i1d) khong con bang con -> none:1 (%s)" % mode(2014),
              run() == 0 and nd() == 3 and mode(2014) == ["none:1"] and chk() == 0)
        q("DELETE FROM public.t_process_defect WHERE process_defect_id=2014")
        # (i1b) trung id nguon trong raw: tong dong van khop raw nhung khoa (source_table, src_id) trung
        ins("t_process_defect", process_defect_id=2000, workstation_id=100, defect_date="2026-09-17",
            reason="trung", i_state="RUNNING")
        run()
        e = errs()
        check("(i1b) trung process_defect_id -> --check bat khoa nguon %s" % e,
              any("fact_defect trung (source_table, src_id): 1 dong thua" in x for x in e) and e != [])
        q("DELETE FROM public.t_process_defect WHERE reason='trung'")
        check("sau (i1b) sach", run() == 0 and nd() == 2 and chk() == 0)
        # (i1g) B04: input_type sua tay trong core (lech raw) / dat cho dong part -> --check tinh lai tu raw bat
        q("UPDATE public.t_process_defect SET input_type='MANUAL' WHERE process_defect_id=2000")
        run()
        q("UPDATE mes_core.fact_defect SET input_type='AUTO' WHERE src_id=2000")
        e = errs()
        check("(i1g) input_type lech raw -> SAI %s" % e,
              any("input_type lech t_process_defect.input_type: 1 dong product" in x for x in e))
        run()
        q("UPDATE mes_core.fact_defect SET input_type='MANUAL' WHERE src_id=3000")
        e = errs()
        check("(i1g) input_type o dong part -> SAI %s" % e,
              any("input_type khac NULL o 1 dong part" in x for x in e))
        q("UPDATE public.t_process_defect SET input_type=NULL WHERE process_defect_id=2000")
        check("sau (i1g) sach", run() == 0 and nd() == 2 and chk() == 0)
        # (i2) defect_date rac -> ca lan dung ROLLBACK, ban cu nguyen, loi neu ro cach tim dong hong
        ins("t_part_defect", part_defect_id=3009, line_id=1, defect_qty=1, defect_date="18/09/2026",
            defect_reason="R9", action="A9", i_state="RUNNING")
        check("(i2) defect_date rac -> dung 1, ban cu nguyen", run() == 1 and nd() == 2 and only_core())
        try:
            bc.build_db(db, "FAC01")
            check("(i2) defect_date rac -> build_db phai loi", False)
        except bc.CoreError as ex:
            check("(i2) loi neu ro cach tim dong hong (%s)" % str(ex)[-80:], bc.DATE_HINT in str(ex))
        q("DELETE FROM public.t_part_defect WHERE part_defect_id=3009")
        # (i3) defect_qty am / NaN / NULL (raw bo NOT NULL)
        ins("t_part_defect", part_defect_id=3010, line_id=1, defect_qty=-5, defect_date="2026-09-17",
            defect_reason="R1", action="A1", i_state="RUNNING")
        rc_b = run()
        st = {}
        e = bc.check_db(db, "FAC01", st)
        check("(i3) qty am -> dung 0, --check 0 (chi ghi log) %s" % e, rc_b == 0 and e == [])
        check("(i3) qty <= 0 duoc dem vao stats %s" % st.get("defect_qty_nonpositive"),
              st.get("defect_qty_nonpositive") == 1)
        q("UPDATE public.t_part_defect SET defect_qty='NaN' WHERE part_defect_id=3010")
        run()
        e = errs()
        check("(i3) qty NaN -> --check bat %s" % e,
              any("fact_defect level=part qty NaN/Infinity 1 dong" in x for x in e) and e != [])
        q("ALTER TABLE public.t_part_defect ALTER COLUMN defect_qty DROP NOT NULL")
        q("UPDATE public.t_part_defect SET defect_qty=NULL WHERE part_defect_id=3010")
        run()
        e = errs()
        check("(i3) qty NULL -> --check bat %s" % e, any("fact_defect.qty NULL 1 dong" in x for x in e))
        q("DELETE FROM public.t_part_defect WHERE part_defect_id=3010")
        q("ALTER TABLE public.t_part_defect ALTER COLUMN defect_qty SET NOT NULL")
        # (i4) loi tro PO cua nha may khac -> mat po_no/model_code nhung KHONG phai loi cua kho
        ins("t_part_defect", part_defect_id=3011, line_id=1, prod_order_id=500, prod_order_factory_code="DJVN1",
            defect_qty=1, defect_date="2026-09-17", defect_reason="R1", action="A1", i_state="RUNNING")
        run()
        st = {}
        e = bc.check_db(db, "FAC01", st)
        check("(i4) PO nha may khac -> po_no NULL, duoc dem, --check van 0 %s" % e,
              q("SELECT coalesce(po_no,'-') FROM mes_core.fact_defect WHERE src_id=3011") == ["-"]
              and st.get("defect_po_orphan") == 1 and e == [])
        q("DELETE FROM public.t_part_defect WHERE part_defect_id=3011")
        # (i5) loi ghi o tram khong co trong danh muc -> line NULL, chi ghi log
        ins("t_process_defect", process_defect_id=2012, workstation_id=999, defect_date="2026-09-17",
            i_state="RUNNING")
        run()
        check("(i5) tram la -> line_code NULL, --check van 0",
              q("SELECT coalesce(line_code,'-') FROM mes_core.fact_defect WHERE src_id=2012") == ["-"] and chk() == 0)
        q("DELETE FROM public.t_process_defect WHERE process_defect_id=2012")

        # ------------------------------------------------------------------ (j) B03c: DEM DUNG SO LOI
        # Loi muc san pham dem qua hai bang con; moi ca duoi day nham vao "so loi ra co dung khong",
        # khong chi "chay duoc khong": nhan dong, cong nham nha may, cong nham bang bung BOM.
        blk("(j)")
        md = lambda i: q("SELECT register_mode||':'||coalesce(qty::text,'<NULL>') "  # noqa: E731
                         "FROM mes_core.fact_defect WHERE src_id=%d" % i)
        # (j1) mot loi co CA nhan serial LAN dong model (MES that cho phep): serial thang -> so luong
        # cua dong model bi bo. Phai khong nhan dong va phai thay ro con so ra la bao nhieu.
        for lid in (8, 9):
            ins("t_serial_process_defect", process_defect_id=2000, label_id=lid)
        ins("t_model_process_defect", process_defect_id=2000, defect_qty=10)
        check("(j1) 3 nhan serial + dong model qty 10 -> van 1 dong, serial:3 (%s)" % md(2000),
              run() == 0 and nd() == 2 and md(2000) == ["serial:3"] and chk() == 0)
        note("(j1) qty = so nhan serial = 3; defect_qty 10 cua dong model bi bo (serial thang) — dung khi "
             "hai bang ta cung mot su kien, sai neu MES ghi bo sung so luong o dong model")
        # (j1b) hai dong serial y het nhau (raw mat khoa chinh sau pg_restore -t) = MOT san pham hong
        # bi ghi hai lan -> qty phai giu nguyen 3 (dem theo nhan KHAC NHAU), khong duoc thanh 4
        ins("t_serial_process_defect", process_defect_id=2000, label_id=9)
        rc_b = run()
        check("(j1b) nhan serial lap -> khong nhan dong fact, qty van 3 (%s)" % md(2000),
              rc_b == 0 and nd() == 2 and md(2000) == ["serial:3"] and chk() == 0)
        q("DELETE FROM public.t_serial_process_defect WHERE label_id IN (8, 9)")
        q("DELETE FROM public.t_model_process_defect WHERE process_defect_id=2000")
        check("sau (j1) sach", run() == 0 and nd() == 2 and md(2000) == ["serial:1"] and chk() == 0)

        # (j2) defect_qty cua dong model: NULL / 0 / am / NaN. NULL va NaN lam hong sum() -> --check
        # phai bat; 0 va am la "so loi vo ly" -> ghi nhan xem co lot khong.
        ins("t_process_defect", process_defect_id=2020, workstation_id=100, defect_date="2026-09-17",
            i_state="RUNNING")
        want_j2 = {"NULL": "fact_defect.qty NULL 1 dong",
                   "NaN": "fact_defect level=product qty NaN/Infinity 1 dong"}
        for v, label in ((None, "NULL"), (0, "0"), (-3, "am"), ("NaN", "NaN")):
            ins("t_model_process_defect", process_defect_id=2020, defect_qty=v)
            rc_b = run()
            got = md(2020)
            e = errs()
            rc_c = 1 if e else 0  # = main --check tren cung trang thai; main da chay that o (j1)
            check("(j2) model defect_qty %s -> dung 0, dung 1 dong (%s)" % (label, got),
                  rc_b == 0 and nd() == 3)
            if label in want_j2:
                check("(j2) model defect_qty %s -> --check phai SAI (duoc %d) %s" % (label, rc_c, e),
                      rc_c == 1 and any(want_j2[label] in x for x in e))
            else:
                note("(j2) model defect_qty %s -> %s, --check %d%s" % (label, got, rc_c,
                     " (lot: so loi 0/am khong bao loi, chi ghi log)" if rc_c == 0 else ""))
            q("DELETE FROM public.t_model_process_defect WHERE process_defect_id=2020")
        # (j2e) nhieu dong model cua cung mot loi: 10 + (-10) -> 0; doi mot dong thanh NaN -> ca loi NaN
        for v in (10, -10):
            ins("t_model_process_defect", process_defect_id=2020, defect_qty=v)
        run()
        note("(j2e) hai dong model 10 + (-10) -> %s, --check %d" % (md(2020), chk()))
        q("UPDATE public.t_model_process_defect SET defect_qty='NaN' WHERE process_defect_id=2020 "
          "AND defect_qty = -10")
        run()
        e = errs()
        check("(j2f) mot dong model NaN lam ca su kien loi thanh NaN -> --check bat %s" % e,
              any("fact_defect level=product qty NaN/Infinity 1 dong" in x for x in e) and e != [])
        q("DELETE FROM public.t_model_process_defect WHERE process_defect_id=2020")

        # (j3) dong con mo coi (process_defect_id khong co trong t_process_defect — raw TMS that co 1
        # dong nhu vay): khong duoc them dong, khong duoc nhan dong, khong duoc doi qty cua loi khac
        ins("t_serial_process_defect", process_defect_id=777001, label_id=11)
        ins("t_model_process_defect", process_defect_id=777002, defect_qty=99)
        check("(j3) dong con mo coi -> fact khong doi",
              run() == 0 and nd() == 3 and md(2020) == ["none:1"] and md(2000) == ["serial:1"]
              and q("SELECT count(*) FROM mes_core.fact_defect WHERE src_id IN (777001, 777002)") == ["0"]
              and chk() == 0)
        q("DELETE FROM public.t_serial_process_defect WHERE process_defect_id=777001")
        q("DELETE FROM public.t_model_process_defect WHERE process_defect_id=777002")

        # (j4) dong con mang i_factory_code cua nha may khac -> TUYET DOI khong duoc cong vao
        ins("t_model_process_defect", process_defect_id=2020, defect_qty=50, i_factory_code="DJVN1")
        ins("t_serial_process_defect", process_defect_id=2020, label_id=12, i_factory_code="DJVN1")
        check("(j4) bang con cua nha may khac -> van none:1 (%s)" % md(2020),
              run() == 0 and nd() == 3 and md(2020) == ["none:1"] and chk() == 0)
        ins("t_model_process_defect", process_defect_id=2020, defect_qty=7)
        check("(j4) them dong model dung nha may -> model:7, khong dinh 50 cua nha may khac (%s)" % md(2020),
              run() == 0 and nd() == 3 and md(2020) == ["model:7"] and chk() == 0)
        q("DELETE FROM public.t_model_process_defect WHERE process_defect_id=2020")
        q("DELETE FROM public.t_serial_process_defect WHERE process_defect_id=2020")
        q("DELETE FROM public.t_process_defect WHERE process_defect_id=2020")

        # (j5) ban bung theo BOM (raw DJVN that co 74.569 dong): khong bao gio duoc vao fact_defect,
        # ke ca khi part_defect_by_bom_id trung part_defect_id -> kiem bang (source_table, src_id)
        for i in (3000, 3500):
            ins("t_part_defect_by_bom", part_defect_by_bom_id=i, extract_from_part_defect_id=3000, line_id=1,
                material_id=40, defect_qty=777, defect_date="2026-09-17", defect_reason="R1", action="A1",
                i_state="RUNNING")
        check("(j5) t_part_defect_by_bom khong vao fact_defect, qty part van 2.5",
              run() == 0 and nd() == 2
              and q("SELECT count(*) FROM mes_core.fact_defect WHERE source_table='t_part_defect_by_bom'") == ["0"]
              and q("SELECT count(*)||':'||sum(qty)::text FROM mes_core.fact_defect WHERE src_id=3000") == ["1:2.5"]
              and q("SELECT sum(qty)::text FROM mes_core.fact_defect WHERE level='part'") == ["2.5"]
              and chk() == 0)
        q("DELETE FROM public.t_part_defect_by_bom")

        # (j6) raw nap thieu hang bang t_model_process_defect (ban nap cu, da xay ra that):
        # phai bao loi ro ten bang va mes_core cu phai con nguyen
        before_j6 = (nd(), n("fact_production_scan"))
        q("ALTER TABLE public.t_model_process_defect RENAME TO t_model_process_defect_cu")
        check("(j6) raw thieu t_model_process_defect -> dung 1, ban cu nguyen",
              run() == 1 and (nd(), n("fact_production_scan")) == before_j6 and only_core())
        try:
            bc.build_db(db, "FAC01")
            check("(j6) thieu bang -> build_db phai loi", False)
        except bc.CoreError as ex:
            check("(j6) loi neu ro ten bang thieu (%s)" % str(ex)[-120:],
                  "t_model_process_defect" in str(ex) and "does not exist" in str(ex))
        note("(j6) --check tren mes_core cu tra %d (khong biet lan dung vua that bai)" % chk())
        q("ALTER TABLE public.t_model_process_defect_cu RENAME TO t_model_process_defect")
        check("sau (j6) sach", run() == 0 and chk() == 0 and nd() == before_j6[0])

        # (k) dung may: test_build_core_fact_hong_k.py; (l) lich + kiem tra, (m) kiem thu doc lap B03f1:
        # test_build_core_fact_hong_lm.py (B03z tach ra _klm, B20d tach tiep) — chay song song, moi bo < 15 phut.
        # (i6) ben duoi can mot lan dung may (fact_loss_time.shift NULL khi danh muc ca rong): truoc day
        # dong 4000 con lai tu (k), gio tu them.
        blk("(i6-7)")
        E.lo(4000)

        # (n) B03e1 ton cuoi ky: chuyen sang test_build_core_stock_hong.py (block_n, B03z) — chi can bang ton,
        # dung nhanh ton rieng va --check phan ton rieng -> khong keo bo nay qua 15 phut

        # (i6) t_md_shift_info rong -> luot quet thieu ca khong co gi de mac dinh -> --check SAI
        # (i6b) luot quet ghi ma ca KHONG co trong danh muc (TMS that 1.444 luot D001008, DJVN 1.083
        # luot D001003): nguoi dung dinh nghia sai -> gom ve ca 1 y het khi khong ghi ca
        scan(1061, i_shift="D001008")
        check("(i6b) scan ma ca la -> gom ve ca 1", run() == 0
              and q("SELECT shift||':'||shift_defaulted FROM mes_core.fact_production_scan WHERE scan_id=1061")
              == ["D001001:true"] and chk() == 0)
        q("DELETE FROM public.t_production_scan WHERE i_scan_id=1061")
        scan(1060, i_shift=None)
        check("(i6) thieu ca -> lay ca mac dinh D001001", run() == 0
              and q("SELECT shift||':'||shift_defaulted FROM mes_core.fact_production_scan WHERE scan_id=1060")
              == ["D001001:true"] and chk() == 0)
        # Danh muc ca rong: khong con gi de gom ve -> ca luot quet lan lan dung deu mat ca. Tu B03d
        # ca "ma ca la" cung roi vao nhanh nay, nen so dong hong la TAT CA cac dong, khong phai 1.
        q("DELETE FROM public.t_md_shift_info")
        run()
        e = errs()
        check("(i6) shift_info rong -> --check bat shift NULL %s" % e,
              any(x.startswith("fact_production_scan.shift NULL") for x in e)
              and any(x.startswith("fact_loss_time.shift NULL") for x in e) and e != [])
        ins("t_md_shift_info", i_shift_info_id=1, i_code="D001001", i_state="RUNNING")
        q("DELETE FROM public.t_production_scan WHERE i_scan_id=1060")
        check("sau (i6) sach", run() == 0 and chk() == 0)

        # (i7) bien loc rong (ai do xoa PO_FILTER/SCAN_FILTER/DEFECT_FILTER/LOSS_FILTER) -> `WHERE ;`
        # loi cu phap -> ROLLBACK
        for name in ("PO_FILTER", "SCAN_FILTER", "DEFECT_FILTER", "LOSS_FILTER", "CAL_FILTER", "INSP_FILTER",
                     "STOCK_FILTER"):
            keep = getattr(bc, name)
            before = (n("fact_production_scan"), nd())
            setattr(bc, name, "")
            try:
                bc.build_db(db, "FAC01")
                check("(i7) %s rong -> phai loi" % name, False)
            except bc.CoreError as ex:
                check("(i7) %s rong -> loi cu phap (%s)" % (name, str(ex)[-80:]), "syntax error" in str(ex))
            finally:
                setattr(bc, name, keep)
            check("(i7) %s rong -> ban cu nguyen" % name,
                  (n("fact_production_scan"), nd()) == before and only_core())
        check("ket thuc sach", run() == 0 and chk() == 0 and qty() == "3" and nd() == 2)
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)

CLOCK.show()
# "(N ca)": so check() thuc chay. B20c: fact_hong 85 + bo nay 56 = 141 = 140 truoc khi tach + 1 ca "nap fixture"
# cua start_db (moi bo mot container) -> khong mat ca nao
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
