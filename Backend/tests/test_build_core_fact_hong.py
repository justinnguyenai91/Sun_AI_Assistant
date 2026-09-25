# -*- coding: utf-8 -*-
"""Ca co tinh lam hong bang fact cua mes_core (B03b, B03c): nhan dong qua join, PO trung, qty/ngay rac, dem
sai so loi, danh muc ca rong, bien loc rong, conninfo, --check tren mes_core cu.
B03z tach: dung may / lich / kiem tra (k, l, m) -> test_build_core_fact_hong_klm.py; ton cuoi ky (n) ->
test_build_core_stock_hong.py. Nen chung (container, fixture, du lieu co ban, dong ho) o _fact_base.py.

Chay:  python tests/test_build_core_fact_hong.py   (tu thu muc Backend). Khong goi Groq / MES.
Phan Docker tao container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do.
Khong dung toi sun_dw, sun_postgres hay _data.
"""
import io
import logging
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402

from _fact_base import ENV_KEYS, IMAGE, Clock, Env, docker_ok, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
# Dong ho theo khoi (B03z): bo nay tung mat ~30 phut, phan lon la so lan --check (moi lan ~9 giay = vai chuc
# lenh `docker exec psql`). In bang cuoi bo de lan sau biet khoi nao dat, khong phai doan.
CLOCK = Clock("(e)")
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


_ENV0 = {k: os.environ.get(k) for k in ENV_KEYS}
NOWHERE = "sun_test_khong_ton_tai_" + secrets.token_hex(4)
os.environ["DW_PG_EXEC"] = "docker exec -i " + NOWHERE


# --------------------------------------------------------------------------- (e) conninfo, phan thuan
for db in ("raw_tms_20260918 host=evil", "raw_tms_20260918' host='evil", "raw_tms_20260918\thost=evil",
           "dbname=raw_tms_20260918", "raw_tms_20260918 application_name=x", "raw_tms_20260918\nhost=evil",
           "raw_tms_20260918 sslmode=disable", "raw_tms_20260918\\ host=evil", "host=evil dbname=raw_tms_20260918"):
    try:
        bc._psql_script("SELECT 1", db, "FAC01")
        check("(e) _psql_script phai chan DB %r" % (db,), False)
    except bc.CoreError as e:
        check("(e) DB %r bi chan boi guard_db truoc psql: %s" % (db, e), "tu choi" in str(e))

# conninfo cua DB hop le: dung 2 tham so, application_name chi [0-9a-f]
_seen = {}
_real_run = bc.subprocess.run


def _fake_run(args, **kw):
    _seen["args"] = args
    _seen["input"] = kw.get("input", "")
    return subprocess.CompletedProcess(args, 0, "", "")


bc.subprocess.run = _fake_run
try:
    bc._psql_script("SELECT 1", "raw_djvn_20260101", "DJVN1")
finally:
    bc.subprocess.run = _real_run
a = _seen.get("args", [])
d = a[a.index("-d") + 1] if "-d" in a else ""
check("(e) conninfo dung dang %r" % d, re.fullmatch(r"dbname=raw_djvn_20260101 application_name=sun_build_core_[0-9a-f]{12}", d)
      is not None)
check("(e) factory qua -v, khong vao conninfo", "factory=DJVN1" in a and "DJVN1" not in d)
check("(e) kich ban boc BEGIN..COMMIT", _seen.get("input", "").startswith("BEGIN;") and
      _seen.get("input", "").rstrip().endswith("COMMIT;"))


# --------------------------------------------------------------------------- Docker
def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_bcf_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db = E.db
        q, ins, run, chk, errs, n, qty, only_core = E.q, E.ins, E.run, E.chk, E.errs, E.n, E.qty, E.only_core

        # B03z: moi lan --check ~9 giay (vai chuc lenh docker exec psql) -> `e = errs()` roi `chk()` tren CUNG
        # trang thai la tra hai lan cho mot ket qua: chk() == 1 <=> errs() != []. Chi giu duong main --check o
        # (f) va ca dau moi khoi ((l4) nam o bo _klm); cac cho khac so bang `e`. Thong diep chi goi errs() khi
        # ca da SAI.
        # (f) mes_core cu cua B03a (chi dim, chua co fact) -> --check phai SAI, neu ro 4 bang fact
        blk("(f)")
        old_sql = os.path.join(tmp, "sql_b03a")
        os.makedirs(old_sql)
        for f in bc.sql_files():
            # B03f2a: core_95 (nhat ky thao tac) cung la fact; B03f2b: core_65 (bao tri); B27c: core_97 (nguoi truc);
            # B03o: core_93 (khieu nai)
            if not re.match(r"core_(20|30|40|50|60|65|70|80|90|93|95|97)_", os.path.basename(f)):
                shutil.copy(f, old_sql)
        bc.build_db(db, "FAC01", sql_dir=old_sql)
        e = errs()
        check("(f) mes_core B03a thieu fact -> bao thieu 13 bang %s" % e,
              any("thieu bang" in x and all(t in x for t in bc.FACT_TABLES) for x in e))
        check("(f) mes_core B03a -> --check 1", chk() == 1)
        check("(f) dung lai day du -> 0", run() == 0 and chk() == 0)

        # Du lieu co ban (_fact_base.Env.seed_base): 1 line / process / workstation, model M1, PO 500 3 luot quet
        E.seed_base()
        scan = E.scan
        blk("co ban")
        check("co ban -> dung 0", run() == 0)
        rc = chk()
        st = {}
        e = bc.check_db(db, "FAC01", st)
        check("co ban -> --check 0 %s" % e, rc == 0 and e == [])
        check("co ban sum(qty)=3 (%s)" % qty(), qty() == "3")
        check("co ban PO khop 1/1 %s" % (st.get("po_match"),), st.get("po_match") == (1, 1))

        # (a) nhan dong qua join: moi bang noi trung (id, factory) -> --check phai bat, sum(qty) phong dai
        dups = [
            ("t_md_bom", dict(i_bom_id=42, material_parent_code_id=40), "i_bom_id=42 AND ctid <> (SELECT min(ctid) "
             "FROM public.t_md_bom WHERE i_bom_id=42)"),
            ("t_md_process", dict(process_id=10, line_id=1, i_code="P1b", name="p1b", i_state="RUNNING"),
             "i_code='P1b'"),
            ("t_md_work_station", dict(workstation_id=100, process_id=10, i_code="W1b", i_name="w", i_state="RUNNING"),
             "i_code='W1b'"),
            ("t_md_line", dict(line_id=1, part_id=1, i_code="L01b", i_name="l", i_state="RUNNING"), "i_code='L01b'"),
            ("t_md_material_master", dict(i_material_master_id=40, i_code="M1b", i_name="m", i_state="RUNNING"),
             "i_code='M1b'"),
        ]
        blk("(a)")
        for i, (table, vals, cond) in enumerate(dups):
            ins(table, **vals)
            check("(a) %s trung -> dung van 0 (raw khong rang buoc)" % table, run() == 0)
            s = qty()
            e = errs()
            check("(a) %s trung -> sum(qty) phong dai (%s)" % (table, s), s in ("6", "12"))
            check("(a) %s trung -> --check bat fact scan %s" % (table, e),
                  any(re.match(r"fact_production_scan (6|12) dong != t_production_scan 3", x) for x in e))
            # bang dau qua main --check that, cac bang sau: main tra 1 <=> e khac rong
            check("(a) %s trung -> --check 1" % table, (chk() == 1) if i == 0 else e != [])
            q("DELETE FROM public.%s WHERE %s" % (table, cond))
        check("sau (a) sach", run() == 0 and chk() == 0 and qty() == "3")

        # (b1) PO trung po_id trong raw, co scan -> scan nhan doi -> --check bat qua dem scan
        blk("(b)")
        ins("t_md_production_order", i_prod_order_id=500, i_prod_order_no="PO1-dup", line_id=1, model_id=42,
            i_plan_date="2026-09-17", i_prod_status="D019003", i_po_type="D020001", i_plan_qty=10,
            i_actual_qty=3, i_state="RUNNING")
        run()
        e = errs()
        check("(b1) PO trung -> scan nhan doi, sum=6 (%s)" % qty(), qty() == "6")
        check("(b1) PO trung co scan -> --check bat %s" % e, any(x.startswith("fact_production_scan 6 dong") for x in e))
        q("DELETE FROM public.t_md_production_order WHERE i_prod_order_no='PO1-dup'")
        # (b2) PO trung po_id KHONG co scan -> fact PO = raw (2=2), khong gi bat; sum(plan_qty) gap doi
        for no in ("PO9", "PO9-dup"):
            ins("t_md_production_order", i_prod_order_id=900, i_prod_order_no=no, line_id=1, model_id=42,
                i_plan_date="2026-09-18", i_prod_status="D019001", i_po_type="D020001", i_plan_qty=100,
                i_state="RUNNING")
        run()
        # B03b vong 2: --check kiem po_id duy nhat (truoc chi GHI NHAN --check DAT, sum(plan_qty) gap doi)
        e = errs()
        check("(b2) PO trung po_id khong scan -> --check bat trung po_id %s" % e,
              any("trung po_id: 1 dong thua" in x for x in e))
        check("(b2) PO trung po_id -> --check 1", chk() == 1)
        q("DELETE FROM public.t_md_production_order WHERE i_prod_order_id=900")

        # (g) scan tro PO cua nha may khac -> mat po_no/model_code. B03c: khong con la loi (PO bi
        # DELETED cung cho ra canh nay) nhung PHAI duoc dem, khong duoc im lang.
        blk("(g)")
        scan(1010, i_prod_order_factory_code="DJVN1")
        run()
        st = {}
        e = bc.check_db(db, "FAC01", st)
        check("(g) PO factory khac -> dong van o lai, --check DAT %s" % e, e == [] and chk() == 0
              and q("SELECT coalesce(po_no,'-') FROM mes_core.fact_production_scan WHERE scan_id=1010") == ["-"])
        check("(g) scan mat PO duoc dem (%s)" % st.get("scan_po_orphan"), st.get("scan_po_orphan") == 1)
        q("DELETE FROM public.t_production_scan WHERE i_scan_id=1010")
        # (g2) PO bi DELETED: khong vao kho nua, luot quet cua no van con nhung mat po_no
        ins("t_md_production_order", i_prod_order_id=930, i_prod_order_no="PO30", line_id=1, model_id=42,
            i_plan_date="2026-09-17", i_prod_status="D019001", i_po_type="D020001", i_plan_qty=5,
            i_state="DELETED")
        scan(1011, i_prod_order_id=930)
        run()
        st = {}
        e = bc.check_db(db, "FAC01", st)
        check("(g2) PO DELETED khong vao kho, scan van con %s" % e,
              e == [] and n("fact_production_order") == 1 and st.get("scan_po_orphan") == 1
              and q("SELECT coalesce(po_no,'-') FROM mes_core.fact_production_scan WHERE scan_id=1011") == ["-"])
        q("DELETE FROM public.t_production_scan WHERE i_scan_id=1011")
        q("DELETE FROM public.t_md_production_order WHERE i_prod_order_id=930")
        check("sau (g2) sach", run() == 0 and chk() == 0)

        # (c) i_serial_qty NULL / am / cuc lon / NaN: build van xong -> --check co bat khong?
        # B03b vong 2: NULL/NaN/Infinity -> --check SAI; am -> chi canh bao (truoc ca 5 chi GHI NHAN)
        want_c = {"NULL": ("qty NULL 1", 1), "NaN": ("NaN/Infinity 1", 1), "Infinity": ("NaN/Infinity 1", 1),
                  "am": (None, 0)}
        blk("(c)")
        for i, (sid, v, label) in enumerate(((1020, None, "NULL"), (1021, -5, "am"), (1022, 1e15, "cuc lon"),
                                             (1023, "NaN", "NaN"), (1024, "Infinity", "Infinity"))):
            scan(sid, i_serial_qty=v)
            rc_b = run()
            got = q("SELECT coalesce(qty::text,'<NULL>') FROM mes_core.fact_production_scan WHERE scan_id=%d" % sid)
            s = qty()
            # mot lan check_db cho ca loi lan stats; gia tri dau qua main --check that
            st = {}
            e = bc.check_db(db, "FAC01", st)
            rc_c = chk() if i == 0 else (1 if e else 0)
            if label in want_c:
                msg, rc_want = want_c[label]
                check("(c) qty %s: dung 0, --check %d (duoc %d/%d) %s" % (label, rc_want, rc_b, rc_c, e),
                      rc_b == 0 and rc_c == rc_want and (msg is None or any(msg in x for x in e)))
                if label == "am":
                    check("(c) qty am duoc dem %s" % st, st.get("scan_qty_negative") == 1)
            elif rc_b == 0 and rc_c == 0:
                note("(c) qty %s: dung 0, qty=%s, sum(qty)=%s, --check DAT (khong bao)" % (label, got, s))
            else:
                note("(c) qty %s: dung %d, --check %d, qty=%s" % (label, rc_b, rc_c, got))
            if label == "cuc lon":
                check("(c) qty 1e15 giu chinh xac (%s)" % got, got == ["1000000000000000"])
            q("DELETE FROM public.t_production_scan WHERE i_scan_id=%d" % sid)
        check("sau (c) sach", run() == 0 and chk() == 0 and qty() == "3")
        # raw doi kieu i_serial_qty sang text co rac -> ::numeric loi -> ROLLBACK, ban cu nguyen
        q("ALTER TABLE public.t_production_scan ALTER COLUMN i_serial_qty TYPE varchar(255)")
        scan(1030, i_serial_qty="abc")
        check("(c) qty text 'abc' -> dung 1", run() == 1)
        check("(c) qty 'abc' -> ban cu nguyen (3 dong, sum 3)", n("fact_production_scan") == 3 and qty() == "3"
              and only_core())
        q("DELETE FROM public.t_production_scan WHERE i_scan_id=1030")
        scan(1031, i_serial_qty="2")
        check("(c) qty text '2' -> dung 0, van numeric", run() == 0 and chk() == 0 and qty() == "5")
        q("DELETE FROM public.t_production_scan WHERE i_scan_id=1031")
        q("ALTER TABLE public.t_production_scan ALTER COLUMN i_serial_qty TYPE double precision "
          "USING i_serial_qty::double precision")
        check("sau (c) doi kieu lai sach", run() == 0 and chk() == 0)

        # (d) i_scan_date sai dinh dang
        blk("(d)")
        # B03b vong 2: build dat DateStyle 'ISO, YMD' -> dang thang/ngay/nam (09/18/2026, 03/04/2026) nay
        # LOI thay vi doc theo MDY cua server; NULL -> --check bat (truoc GHI NHAN)
        for sid, v, want in ((1040, "2026/09/18", "2026-09-18"), (1041, "09/18/2026", "LOI"),
                             (1042, "03/04/2026", "LOI"), (1043, "18/09/2026", "LOI"), (1044, "", "LOI"),
                             (1045, "abc", "LOI"), (1046, "2026-02-30", "LOI"), (1047, None, "NULL"),
                             (1048, " 2026-09-18 ", "2026-09-18"), (1049, "20260918", "2026-09-18")):
            before = n("fact_production_scan")
            scan(sid, i_scan_date=v)
            rc_b = run()
            if want == "LOI":
                check("(d) scan_date %r -> dung 1 (ROLLBACK)" % v, rc_b == 1)
                check("(d) scan_date %r -> ban cu nguyen" % v, n("fact_production_scan") == before and only_core())
                try:
                    bc.build_db(db, "FAC01")
                    check("(d) scan_date %r -> build_db phai loi" % v, False)
                except bc.CoreError as ex:
                    check("(d) scan_date %r -> loi neu ro dinh dang ngay (%s)" % (v, str(ex)[-160:]),
                          bc.DATE_HINT in str(ex))
            elif want == "NULL":
                e = errs()
                check("(d) scan_date NULL -> dung 0, --check bat date NULL %s" % e,
                      rc_b == 0 and any("fact_production_scan.date NULL 1" in x for x in e) and chk() == 1)
            else:
                got = q("SELECT coalesce(date::text,'<NULL>') FROM mes_core.fact_production_scan WHERE scan_id=%d"
                        % sid)
                # B03z: --check chi con chay o nhanh ghi nhan (truoc chay ca khi ket qua khong duoc dung)
                if want is not None:
                    check("(d) scan_date %r -> %s (%s)" % (v, want, got), rc_b == 0 and got == [want])
                else:
                    note("(d) scan_date %r: dung %d, date=%s, --check %d" % (v, rc_b, got, chk()))
            q("DELETE FROM public.t_production_scan WHERE i_scan_id=%d" % sid)
        # ranh gioi 31/12 -> 01/01: ca dem quet 00:30 ngay 01/01 tinh cho 31/12
        scan(1050, i_scan_date="2025-12-31", i_scan_time="2026-01-01 00:30", i_shift="NIGHT")
        run()
        check("(d) ca dem qua nam moi -> date 2025-12-31",
              q("SELECT date FROM mes_core.fact_production_scan WHERE scan_id=1050") == ["2025-12-31"])
        q("DELETE FROM public.t_production_scan WHERE i_scan_id=1050")
        # i_plan_date rong -> fact PO ::date loi -> ca kho khong cap nhat
        ins("t_md_production_order", i_prod_order_id=910, i_prod_order_no="PO10", line_id=1, model_id=42,
            i_plan_date="", i_prod_status="D019001", i_po_type="D020001", i_state="RUNNING")
        rc_b = run()
        check("(d) i_plan_date '' -> dung 1, ban cu nguyen", rc_b == 1 and only_core())
        q("DELETE FROM public.t_md_production_order WHERE i_prod_order_id=910")

        # (h) PO hoan thanh plan_date rac nam sau -> ty le khop PO chi con tinh 1 PO
        blk("(h)")
        ins("t_md_production_order", i_prod_order_id=920, i_prod_order_no="PO20", line_id=1, model_id=42,
            i_plan_date="2027-01-01", i_prod_status="D019003", i_po_type="D020001", i_actual_qty=0,
            i_state="RUNNING")
        run()
        st = {}
        bc.check_db(db, "FAC01", st)
        # B03b vong 2: nam so khop theo max(date) scan -> PO 2027 rac khong keo moc (truoc GHI NHAN mat PO 500)
        check("(h) PO D019003 plan_date 2027 khong keo moc: po_match=%s" % (st.get("po_match"),),
              st.get("po_match") == (1, 1))
        q("DELETE FROM public.t_md_production_order WHERE i_prod_order_id=920")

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

        # (k) dung may, (l) lich + kiem tra, (m) kiem thu doc lap B03f1: chuyen sang
        # test_build_core_fact_hong_klm.py (B03z) — chay song song, moi bo < 15 phut.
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

restore_env(_ENV0)
CLOCK.show()
# "(N ca)": so check() thuc chay — doi chieu khi tach/doi bo (B03z: khong duoc mat ca)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
