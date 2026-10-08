# -*- coding: utf-8 -*-
"""Ca co tinh lam hong bang fact cua mes_core (B03b): nhan dong qua join, PO trung, qty/ngay rac, PO nha may
khac / DELETED, conninfo, --check tren mes_core cu.
B03z tach: dung may / lich / kiem tra (k, l, m) -> test_build_core_fact_hong_klm.py (B20d: _k + _lm); ton cuoi ky (n) ->
test_build_core_stock_hong.py. B20c tach (bo con 1.292 s > 15 phut): fact_defect / dem dung so loi / danh muc
ca rong / bien loc rong (i, j, i6-7) -> test_build_core_fact_hong_ij.py. Nen chung (container, fixture, du lieu
co ban, dong ho) o _fact_base.py.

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
            # B03o: core_93 (khieu nai); B03v: core_55 (gio lam line); B31b: core_35 (UPDATE PO vua dung o core_20)
            # B08: core_98_facts_daily (bang gop theo ngay, doc fact vua dung); B06: core_98_kg (graph danh muc,
            # doc PO / nhap xuat) — ca hai khong co o ban B03a, regex '98' bo ca hai; B09c2a: core_75 (ton theo ky, doc
            # fact_stock_month cua core_70); B10b-0c: core_96 (xac nhan lap rap)
            if not re.match(r"core_(20|30|35|40|50|55|60|65|70|75|80|90|93|95|96|97|98)_", os.path.basename(f)):
                shutil.copy(f, old_sql)
        bc.build_db(db, "FAC01", sql_dir=old_sql)
        e = errs()
        check("(f) mes_core B03a thieu fact -> bao thieu 14 bang %s" % e,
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

        # ------------------------------------------------------------------ (i) B03c: fact_defect .. (i7):
        # chuyen sang test_build_core_fact_hong_ij.py (B20c) — chay song song, moi bo < 15 phut.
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
