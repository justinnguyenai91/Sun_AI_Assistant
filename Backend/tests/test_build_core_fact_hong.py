# -*- coding: utf-8 -*-
"""Ca co tinh lam hong bang fact cua mes_core (B03b, B03c, B03d, B03f1, B03e1): nhan dong qua join, PO
trung, qty/ngay rac, dem sai so loi, thoi gian dung may bat thuong, lich/kiem tra doi kieu, ton cuoi ky
(thang rac, doi kieu, mat scope, dot bien khoa gom), conninfo, --check tren mes_core cu.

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
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
IMAGE = "dthausdockerhub/aichatbox:sun-postgres"
ENV_KEYS = ("DW_PG_EXEC", "DW_PG_USER")
FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "raw_dim_schema.sql")


def check(name, cond):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name)


def note(msg):
    print("GHI NHAN", msg)


_ENV0 = {k: os.environ.get(k) for k in ENV_KEYS}
NOWHERE = "sun_test_khong_ton_tai_" + secrets.token_hex(4)
os.environ["DW_PG_EXEC"] = "docker exec -i " + NOWHERE


def restore_env(saved):
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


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


_COLS = {}


def insert(db, table, factory, **vals):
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


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_bcf_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        r = sh(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw",
                "-e", "POSTGRES_PASSWORD=" + secrets.token_hex(12), "-e", "POSTGRES_DB=sun_dw", IMAGE])
        if r.returncode != 0:
            check("docker run: " + r.stderr.strip(), False)
            return
        for _ in range(60):
            if sh(["docker", "exec", cname, "pg_isready", "-h", "127.0.0.1", "-U", "sun_dw"]).returncode == 0:
                break
            time.sleep(1)
        time.sleep(2)
        os.environ.update({"DW_PG_EXEC": "docker exec -i " + cname, "DW_PG_USER": "sun_dw"})
        db = "raw_tms_20260918"
        lr.psql("CREATE DATABASE %s" % db)
        with open(FIXTURE, "r", encoding="utf-8") as f:
            schema = f.read()
        r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", db, "-X", "-q", "-v", "ON_ERROR_STOP=1",
                "-f", "-"], input=schema, stdin=None)
        check("nap fixture: %s" % r.stderr.strip()[-300:], r.returncode == 0)
        q = lambda s: lr.psql(s, db)  # noqa: E731
        ins = lambda t, **kw: insert(db, t, "FAC01", **kw)  # noqa: E731
        run = lambda *a: bc.main(["--dest", tmp, "--source", "TMS"] + list(a))  # noqa: E731
        chk = lambda: bc.main(["--check", "--source", "TMS"])  # noqa: E731
        errs = lambda: bc.check_db(db, "FAC01")  # noqa: E731
        n = lambda t: int(q("SELECT count(*) FROM mes_core.%s" % t)[0])  # noqa: E731
        qty = lambda: q("SELECT coalesce(sum(qty)::text, '<NULL>') FROM mes_core.fact_production_scan")[0]  # noqa: E731
        only_core = lambda: q("SELECT string_agg(nspname, ',') FROM pg_namespace "  # noqa: E731
                              "WHERE nspname LIKE 'mes_core%'") == ["mes_core"]

        # (f) mes_core cu cua B03a (chi dim, chua co fact) -> --check phai SAI, neu ro 4 bang fact
        old_sql = os.path.join(tmp, "sql_b03a")
        os.makedirs(old_sql)
        for f in bc.sql_files():
            if not re.match(r"core_(20|30|40|50|60|70)_", os.path.basename(f)):
                shutil.copy(f, old_sql)
        bc.build_db(db, "FAC01", sql_dir=old_sql)
        e = errs()
        check("(f) mes_core B03a thieu fact -> bao thieu 7 bang %s" % e,
              any("thieu bang" in x and all(t in x for t in bc.FACT_TABLES) for x in e))
        check("(f) mes_core B03a -> --check 1", chk() == 1)
        check("(f) dung lai day du -> 0", run() == 0 and chk() == 0)

        # Du lieu co ban: 1 line / 1 process / 1 workstation, model M1 qua bom 42, PO 500 3 luot quet
        ins("t_md_line", line_id=1, part_id=1, i_code="L01", i_name="l1", i_state="RUNNING")
        ins("t_md_process", process_id=10, line_id=1, i_code="P1", name="p1", i_state="RUNNING")
        ins("t_md_work_station", workstation_id=100, process_id=10, i_code="W1", i_name="w1", i_state="RUNNING")
        ins("t_md_material_master", i_material_master_id=40, i_code="M1", i_name="m1", i_state="RUNNING")
        ins("t_md_bom", i_bom_id=42, material_parent_code_id=40)
        ins("t_md_production_order", i_prod_order_id=500, i_prod_order_no="PO1", line_id=1, model_id=42,
            i_plan_date="2026-09-17", i_prod_status="D019003", i_po_type="D020001", i_plan_qty=10,
            i_actual_qty=3, i_state="RUNNING")
        # Danh muc ca phai co tu dau: tu B03d, ma ca khong tra duoc trong danh muc cung bi gom ve ca 1,
        # nen danh muc rong = moi luot quet mat ca
        ins("t_md_shift_info", i_shift_info_id=1, i_code="D001001", i_state="RUNNING")

        def scan(sid, **kw):
            base = dict(i_scan_id=sid, i_prod_order_id=500, workstation_id=100, final_yn="Y", i_state="RUNNING",
                        i_scan_date="2026-09-17", i_scan_time="2026-09-17 10:00", scan_type="SERIAL",
                        i_serial_qty=1, i_shift="D001001")
            base.update(kw)
            ins("t_production_scan", **base)
        for sid in (1001, 1002, 1003):
            scan(sid)
        check("co ban -> dung 0", run() == 0)
        check("co ban -> --check 0 %s" % errs(), chk() == 0)
        check("co ban sum(qty)=3 (%s)" % qty(), qty() == "3")
        st = {}
        bc.check_db(db, "FAC01", st)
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
        for table, vals, cond in dups:
            ins(table, **vals)
            check("(a) %s trung -> dung van 0 (raw khong rang buoc)" % table, run() == 0)
            s = qty()
            e = errs()
            check("(a) %s trung -> sum(qty) phong dai (%s)" % (table, s), s in ("6", "12"))
            check("(a) %s trung -> --check bat fact scan %s" % (table, e),
                  any(re.match(r"fact_production_scan (6|12) dong != t_production_scan 3", x) for x in e))
            check("(a) %s trung -> --check 1" % table, chk() == 1)
            q("DELETE FROM public.%s WHERE %s" % (table, cond))
        check("sau (a) sach", run() == 0 and chk() == 0 and qty() == "3")

        # (b1) PO trung po_id trong raw, co scan -> scan nhan doi -> --check bat qua dem scan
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
        for sid, v, label in ((1020, None, "NULL"), (1021, -5, "am"), (1022, 1e15, "cuc lon"),
                              (1023, "NaN", "NaN"), (1024, "Infinity", "Infinity")):
            scan(sid, i_serial_qty=v)
            rc_b = run()
            got = q("SELECT coalesce(qty::text,'<NULL>') FROM mes_core.fact_production_scan WHERE scan_id=%d" % sid)
            s = qty()
            rc_c = chk()
            if label in want_c:
                msg, rc_want = want_c[label]
                e = errs()
                check("(c) qty %s: dung 0, --check %d (duoc %d/%d) %s" % (label, rc_want, rc_b, rc_c, e),
                      rc_b == 0 and rc_c == rc_want and (msg is None or any(msg in x for x in e)))
                if label == "am":
                    st = {}
                    bc.check_db(db, "FAC01", st)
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
                rc_c = chk()
                if want is not None:
                    check("(d) scan_date %r -> %s (%s)" % (v, want, got), rc_b == 0 and got == [want])
                else:
                    note("(d) scan_date %r: dung %d, date=%s, --check %d" % (v, rc_b, got, rc_c))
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
        nd = lambda: int(q("SELECT count(*) FROM mes_core.fact_defect")[0])  # noqa: E731
        ins("t_process_defect", process_defect_id=2000, workstation_id=100, i_prod_order_plan_id=500,
            defect_date="2026-09-17", shift="D001001", reason="xuoc", i_state="RUNNING")
        ins("t_serial_process_defect", process_defect_id=2000, label_id=7)
        ins("t_part_defect", part_defect_id=3000, line_id=1, process_id=10, workstation_id=100, material_id=40,
            prod_order_id=500, defect_qty=2.5, defect_date="2026-09-17", shift="D001001", defect_reason="R1",
            defect_detail="vo", action="A1", i_state="RUNNING")
        check("(i) co ban defect -> dung 0, --check 0 %s" % errs(), run() == 0 and chk() == 0 and nd() == 2)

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
              any("fact_defect trung (source_table, src_id): 1 dong thua" in x for x in e) and chk() == 1)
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
        check("(i3) qty am -> dung 0, --check 0 (chi ghi log)", run() == 0 and chk() == 0)
        st = {}
        bc.check_db(db, "FAC01", st)
        check("(i3) qty <= 0 duoc dem vao stats %s" % st.get("defect_qty_nonpositive"),
              st.get("defect_qty_nonpositive") == 1)
        q("UPDATE public.t_part_defect SET defect_qty='NaN' WHERE part_defect_id=3010")
        run()
        e = errs()
        check("(i3) qty NaN -> --check bat %s" % e,
              any("fact_defect level=part qty NaN/Infinity 1 dong" in x for x in e) and chk() == 1)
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
        bc.check_db(db, "FAC01", st)
        check("(i4) PO nha may khac -> po_no NULL, duoc dem, --check van 0",
              q("SELECT coalesce(po_no,'-') FROM mes_core.fact_defect WHERE src_id=3011") == ["-"]
              and st.get("defect_po_orphan") == 1 and chk() == 0)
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
            rc_c = chk()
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
              any("fact_defect level=product qty NaN/Infinity 1 dong" in x for x in e) and chk() == 1)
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

        # ------------------------------------------------------------------ (k) B03d: fact_loss_time
        # Trong tam: so PHUT dung may ra co dung khong. loss_time la GIAY va la so MES tu bao —
        # khong duoc tinh lai tu hai moc thoi gian, cung khong duoc kep bot cho "dep".
        nl = lambda: int(q("SELECT count(*) FROM mes_core.fact_loss_time")[0])  # noqa: E731
        scope = lambda i: q("SELECT scope FROM mes_core.fact_loss_time WHERE src_id=%d" % i)  # noqa: E731
        mins = lambda i: q("SELECT (minutes::float8)::text FROM mes_core.fact_loss_time WHERE src_id=%d" % i)  # noqa: E731
        iv = lambda: q("SELECT src_id||':'||is_valid||':'||coalesce(invalid_reason,'-') "  # noqa: E731
                       "FROM mes_core.fact_loss_time WHERE src_id > 4000 ORDER BY src_id")

        def lo(lid, **kw):
            base = dict(loss_time_id=lid, loss_date="2026-09-17", loss_start_time="2026-09-17 08:00",
                        loss_end_time="2026-09-17 08:30", loss_time=1800, loss_type="D031001",
                        shift="D001001", input_type="MANUAL", reason="may dung", i_state="RUNNING")
            base.update(kw)
            ins("t_loss_time", **base)
        ins("t_md_equipment_id", i_equipment_id_id=30, i_code="EQ30", i_name="may 30", i_state="RUNNING",
            i_equipment_line_id=1, i_equipment_process_id=10, i_equipment_workstation_id=100)
        lo(4000)
        ins("t_machine_loss", loss_time_id=4000, i_equipment_id=30)
        check("(k) co ban loss -> 1 dong machine, 30 phut %s" % errs(),
              run() == 0 and chk() == 0 and nl() == 1 and scope(4000) == ["machine"] and mins(4000) == ["30"])
        # (k1) bang con lap dong (raw mat khoa chinh sau pg_restore -t): TUYET DOI khong duoc nhan doi
        # lan dung — neu nhan doi thi tong thoi gian dung bao cao len gap doi ma so dong van "khop raw"
        ins("t_machine_loss", loss_time_id=4000, i_equipment_id=30)
        check("(k1) t_machine_loss lap -> van 1 dong, van 30 phut",
              run() == 0 and nl() == 1 and mins(4000) == ["30"] and chk() == 0)
        q("DELETE FROM public.t_machine_loss WHERE loss_time_id=4000 AND ctid <> "
          "(SELECT min(ctid) FROM public.t_machine_loss WHERE loss_time_id=4000)")
        # (k2) mot lan dung co mat o CA HAI bang con (raw that loai tru nhau): khong duoc thanh 2 dong
        ins("t_production_loss", loss_time_id=4000, i_prod_order_id=500, workstation_id=100)
        check("(k2) o ca hai bang con -> van 1 dong, scope machine (%s)" % scope(4000),
              run() == 0 and nl() == 1 and scope(4000) == ["machine"] and chk() == 0)
        q("DELETE FROM public.t_production_loss WHERE loss_time_id=4000")
        # (k3) trung loss_time_id trong raw: tong dong van khop raw nhung khoa nguon trung
        lo(4000, reason="trung")
        run()
        e = errs()
        check("(k3) trung loss_time_id -> --check bat trung src_id %s" % e,
              any("fact_loss_time trung src_id: 1 dong thua" in x for x in e) and chk() == 1)
        q("DELETE FROM public.t_loss_time WHERE reason='trung'")
        check("sau (k3) sach", run() == 0 and nl() == 1 and chk() == 0)
        # (k4) thoi luong bat thuong (raw that: 31 dong am, 941 dong = 0, 113 dong dai hon mot ngay,
        # 397 dong lech so voi hieu hai moc): giu nguyen so cua MES, chi dem, --check KHONG duoc SAI
        lo(4001, loss_time=-600)
        lo(4002, loss_time=0, loss_end_time="2026-09-17 08:00")
        lo(4003, loss_time=200000, loss_end_time="2026-09-19 10:00")
        lo(4004, loss_time=1800, loss_end_time="2026-09-17 09:30")
        run()
        st = {}
        e = bc.check_db(db, "FAC01", st)
        check("(k4) am/0/dai/lech chi duoc dem %s %s" % (st.get("loss_minutes"), e),
              e == [] and chk() == 0 and st.get("loss_minutes") == (1, 1, 1, 3))
        # Dong sai do MES VAN o lai bang (mai mot MES sua thi dung lai duoc) nhung bi danh dau;
        # 4002 dung 0 phut la lan dung that -> VAN hop le
        check("(k4) dong sai o lai bang, chi bi danh dau (%s)" % iv(),
              nl() == 5 and iv() == ["4001:false:minutes_am", "4002:true:-", "4003:false:qua_24_gio",
                                     "4004:true:-"]
              and st.get("loss_invalid") == {"minutes_am": 1, "qua_24_gio": 1})
        # 4001..4004 khong co bang con nao -> scope 'none'; so phut cua chung KHONG duoc cong vao
        # so phut cua may (4000). Va chi cong dong HOP LE: none = 4002 (0) + 4004 (30) = 30, khong
        # phai 3353,3 — day la khoang cach 4 lan giua bao cao dung va bao cao sai
        check("(k4) so phut di rieng tung scope, chi cong dong hop le %s" % st.get("loss_minutes_by_scope"),
              st.get("loss_minutes_by_scope") == {"machine": "30.0", "none": "30.0"})
        check("(k4) so am giu nguyen, khong kep ve 0 (%s)" % mins(4001), mins(4001) == ["-10"])
        q("DELETE FROM public.t_loss_time WHERE loss_time_id IN (4001, 4002, 4003, 4004)")
        # (k5) hai lan dung chong nhau tren CUNG mot may: chi dem, khong gop — gop lai thi tong thoi
        # gian dung khong con khop con so nha may tu bao
        lo(4010, loss_start_time="2026-09-17 08:15", loss_end_time="2026-09-17 08:45")
        ins("t_machine_loss", loss_time_id=4010, i_equipment_id=30)
        run()
        st = {}
        check("(k5) chong lan cung may duoc dem, --check van 0 %s" % st,
              bc.check_db(db, "FAC01", st) == [] and st.get("loss_overlap") == 1 and nl() == 2)
        q("DELETE FROM public.t_loss_time WHERE loss_time_id=4010")
        q("DELETE FROM public.t_machine_loss WHERE loss_time_id=4010")
        # (k6) may khong co trong danh muc -> mat ma may/line nhung lan dung van con, --check van 0
        ins("t_machine_loss", loss_time_id=4011, i_equipment_id=999)
        lo(4011)
        run()
        check("(k6) may mo coi -> equipment_code/line_code NULL, --check 0",
              q("SELECT coalesce(equipment_code,'-')||coalesce(line_code,'-') FROM mes_core.fact_loss_time "
                "WHERE src_id=4011") == ["--"] and scope(4011) == ["machine"] and chk() == 0)
        q("DELETE FROM public.t_loss_time WHERE loss_time_id=4011")
        q("DELETE FROM public.t_machine_loss WHERE loss_time_id=4011")
        # (k7) ma ca la (D001007/D001008 nhu TMS that) va khong ghi ca: ca hai deu gom ve ca 1 va
        # danh dau shift_defaulted — khong duoc de NULL, cung khong duoc giu ma khong co trong danh muc
        lshift = lambda: q("SELECT shift||':'||shift_defaulted FROM mes_core.fact_loss_time "  # noqa: E731
                           "WHERE src_id=4000")
        q("UPDATE public.t_loss_time SET shift='D001007' WHERE loss_time_id=4000")
        st = {}
        run()
        check("(k7) ma ca la -> gom ve ca 1 (%s)" % lshift(),
              lshift() == ["D001001:true"] and bc.check_db(db, "FAC01", st) == []
              and st.get("loss_shift_defaulted") == 1 and chk() == 0)
        q("UPDATE public.t_loss_time SET shift=NULL WHERE loss_time_id=4000")
        run()
        check("(k7) khong ghi ca -> cung ca 1 (%s)" % lshift(), lshift() == ["D001001:true"] and chk() == 0)
        q("UPDATE public.t_loss_time SET shift='D001001' WHERE loss_time_id=4000")
        check("(k7) ca dung thi giu nguyen, khong danh dau",
              run() == 0 and lshift() == ["D001001:false"] and chk() == 0)
        # (k8) loss_date rac -> ca lan dung ROLLBACK, ban cu nguyen
        lo(4012, loss_date="17/09/2026")
        check("(k8) loss_date rac -> dung 1, ban cu nguyen", run() == 1 and nl() == 1 and only_core())
        q("DELETE FROM public.t_loss_time WHERE loss_time_id=4012")
        check("sau (k) sach", run() == 0 and chk() == 0 and nl() == 1)

        # ------------------------------------------------------------------ (l) B03f1: lich + kiem tra
        # Lich la MAU SO OEE: ngay rac hoac so giay doi kieu phai lam ca lan dung dung lai (ban cu
        # nguyen), khong duoc ra mau so sai am tham.
        ncal = lambda: int(q("SELECT count(*) FROM mes_core.fact_work_calendar")[0])  # noqa: E731

        def cal(cid, **kw):
            base = dict(i_work_calendar_summary_id=cid, process_id=10, work_date="2026-09-17", i_shift_code="D001001",
                        i_type="D045001", work_time=12600, rest_time=1800, over_time=0, i_state="RUNNING")
            base.update(kw)
            ins("t_md_work_calendar_summary", **base)
        cal(5000)
        ins("t_inspection_gr_result", inspection_id=6000, inspection_time="2026-09-17 09:00", qty=10, sample_qty=2,
            ng_qty=0, qc_result="D024002", i_state="RUNNING")
        check("(l) co ban lich + kiem tra -> dung 0, --check 0 %s" % errs(),
              run() == 0 and chk() == 0 and ncal() == 1 and n("fact_inspection") == 1)
        # (l1) work_date rac -> ROLLBACK, loi chi ro cach tim dong hong (co ca bang lich)
        for v in ("17/09/2026", "", "2026-02-30", "abc"):
            cal(5009, work_date=v)
            check("(l1) work_date %r -> dung 1, ban cu nguyen" % v, run() == 1 and ncal() == 1 and only_core())
            try:
                bc.build_db(db, "FAC01")
                check("(l1) work_date %r -> build_db phai loi" % v, False)
            except bc.CoreError as ex:
                check("(l1) work_date %r -> loi chi ro dong hong (%s)" % (v, str(ex)[-80:]),
                      bc.DATE_HINT in str(ex) and "t_md_work_calendar_summary" in str(ex))
            q("DELETE FROM public.t_md_work_calendar_summary WHERE i_work_calendar_summary_id=5009")
        # (l2) work_date NULL -> dong van vao, --check bat date NULL (mau so mat mot doan ma khong ai biet)
        cal(5010, work_date=None)
        run()
        e = errs()
        check("(l2) work_date NULL -> --check bat %s" % e,
              any("fact_work_calendar.date NULL 1" in x for x in e) and chk() == 1)
        q("DELETE FROM public.t_md_work_calendar_summary WHERE i_work_calendar_summary_id=5010")
        # (l3) raw doi kieu work_time sang chuoi: so thi van dung, chu rac thi ROLLBACK
        q("ALTER TABLE public.t_md_work_calendar_summary ALTER COLUMN work_time TYPE varchar(255)")
        cal(5011, work_time="3600")
        check("(l3) work_time chuoi '3600' -> dung 0, minutes numeric 60",
              run() == 0 and chk() == 0
              and q("SELECT (minutes::float8)::text FROM mes_core.fact_work_calendar WHERE src_id=5011") == ["60"])
        q("UPDATE public.t_md_work_calendar_summary SET work_time='abc' WHERE i_work_calendar_summary_id=5011")
        check("(l3) work_time 'abc' -> dung 1, ban cu nguyen", run() == 1 and ncal() == 2 and only_core())
        q("DELETE FROM public.t_md_work_calendar_summary WHERE i_work_calendar_summary_id=5011")
        q("ALTER TABLE public.t_md_work_calendar_summary ALTER COLUMN work_time TYPE integer USING work_time::integer")
        check("sau (l3) sach", run() == 0 and chk() == 0 and ncal() == 1)
        # (l4) cot cua mes_core bi doi kieu (tay ai do / phien ban SQL cu): --check phai SAI ro rang,
        # khong duoc no tung giua chung vi `WHERE NOT is_valid` tren cot text
        for tbl, col in (("fact_work_calendar", "minutes"), ("fact_work_calendar", "is_valid"),
                         ("fact_work_calendar", "date"), ("fact_inspection", "qty"), ("fact_inspection", "ng_qty")):
            q("ALTER TABLE mes_core.%s ALTER COLUMN %s TYPE text" % (tbl, col))
            try:
                e = errs()
            except bc.CoreError as ex:
                e = ["NO: %s" % ex]
            check("(l4) %s.%s thanh text -> --check bao kieu %s" % (tbl, col, e),
                  any(("%s.%s kieu text" % (tbl, col)) in x for x in e) and not any(x.startswith("NO:") for x in e)
                  and chk() == 1)
            run()
        # (l5) process trung trong raw -> doan lich nhan doi -> --check bat qua so dong
        ins("t_md_process", process_id=10, line_id=1, i_code="P1c", name="p1c", i_state="RUNNING")
        run()
        e = errs()
        check("(l5) process trung -> --check bat lich nhan dong %s" % e,
              any(x.startswith("fact_work_calendar 2 dong != t_md_work_calendar_summary 1") for x in e))
        q("DELETE FROM public.t_md_process WHERE i_code='P1c'")
        # (l6) doan lich cua process khong ton tai -> mo coi, chi dem, --check van DAT
        cal(5012, process_id=999)
        run()
        st = {}
        check("(l6) process mo coi -> line NULL, duoc dem, --check 0",
              bc.check_db(db, "FAC01", st) == [] and st.get("calendar_line_orphan") == 1 and chk() == 0)
        q("DELETE FROM public.t_md_work_calendar_summary WHERE i_work_calendar_summary_id=5012")
        # (l7) trung khoa trong raw (pg_restore -t bo khoa chinh) -> --check bat
        cal(5000, work_time=100)
        ins("t_inspection_gr_result", inspection_id=6000, qty=1, i_state="RUNNING")
        run()
        e = errs()
        check("(l7) trung khoa -> --check bat ca hai %s" % e,
              any("fact_work_calendar trung src_id: 1 dong thua" in x for x in e)
              and any("fact_inspection trung src_id: 1 dong thua" in x for x in e) and chk() == 1)
        q("DELETE FROM public.t_md_work_calendar_summary WHERE work_time=100")
        q("DELETE FROM public.t_inspection_gr_result WHERE qty=1")
        # (l8) kiem tra: ng_qty > qty la so vo ly cua MES -> chi dem/log, --check DAT
        ins("t_inspection_gr_result", inspection_id=6001, inspection_time="2026-09-17 10:00", qty=1, ng_qty=5,
            i_state="RUNNING")
        run()
        st = {}
        check("(l8) ng_qty > qty chi dem, --check 0",
              bc.check_db(db, "FAC01", st) == [] and st.get("inspection_ng_gt_qty") == 1 and chk() == 0)
        q("DELETE FROM public.t_inspection_gr_result WHERE inspection_id=6001")
        check("sau (l) sach", run() == 0 and chk() == 0 and ncal() == 1 and n("fact_inspection") == 1)

        # ------------------------------------------------------------------ (m) B03f1 kiem thu doc lap
        cv = lambda cid, col: q("SELECT coalesce(%s::text, '-') FROM mes_core.fact_work_calendar "  # noqa: E731
                                "WHERE src_id=%d" % (col, cid))
        # (m1) work_time = 0 la bien duoi: VAN hop le (bat dot bien `>= 0` -> `> 0`)
        cal(5020, work_time=0)
        check("(m1) work_time 0 -> dung 0, is_valid true, ly do NULL, minutes 0",
              run() == 0 and chk() == 0 and cv(5020, "is_valid") == ["true"] and cv(5020, "invalid_reason") == ["-"]
              and cv(5020, "minutes::float8") == ["0"])
        q("DELETE FROM public.t_md_work_calendar_summary WHERE i_work_calendar_summary_id=5020")
        # (m2) work_time NULL -> minutes/is_valid NULL: --check phai bat (dong bien mat khoi `WHERE is_valid`)
        cal(5021, work_time=None)
        run()
        e = errs()
        check("(m2) work_time NULL -> --check bat minutes + is_valid NULL %s" % e,
              any("fact_work_calendar.minutes NULL 1" in x for x in e)
              and any("fact_work_calendar.is_valid NULL 1" in x for x in e) and chk() == 1)
        q("DELETE FROM public.t_md_work_calendar_summary WHERE i_work_calendar_summary_id=5021")
        # (m3) process CO trong danh muc nhung line_id NULL -> mo coi, dem, --check van DAT
        ins("t_md_process", process_id=20, line_id=None, line_i_factory_code=None, i_code="P20", name="p20",
            i_state="RUNNING")
        cal(5022, process_id=20)
        run()
        st = {}
        check("(m3) process khong line -> line NULL, process_code co, dem mo coi, --check 0",
              bc.check_db(db, "FAC01", st) == [] and st.get("calendar_line_orphan") == 1
              and cv(5022, "line_id") == ["-"] and cv(5022, "process_code") == ["P20"] and chk() == 0)
        q("DELETE FROM public.t_md_work_calendar_summary WHERE i_work_calendar_summary_id=5022")
        q("DELETE FROM public.t_md_process WHERE process_id=20")
        # (m4) cung process_id o nha may khac (DJVN1) -> KHONG nhan dong lich (bat dot bien bo khoa factory)
        insert(db, "t_md_process", "DJVN1", process_id=10, line_id=1, i_code="PDJ", name="pdj", i_state="RUNNING")
        run()
        check("(m4) process trung id khac nha may -> lich van 1 dong, process_code P1",
              ncal() == 1 and cv(5000, "process_code") == ["P1"])
        q("DELETE FROM public.t_md_process WHERE i_code='PDJ'")
        # (m5) ranh gioi nam: ca dem bat dau 31/12 23:00 tinh cho work_date, khong phai ngay cua moc bat dau
        cal(5023, work_date="2025-12-31", i_start_date_time="2025-12-31 23:00", i_end_date_time="2026-01-01 07:00")
        cal(5024, work_date="2026-01-01", i_start_date_time="2025-12-31 23:00", i_end_date_time="2026-01-01 07:00")
        check("(m5) 31/12 - 01/01 -> date theo work_date",
              run() == 0 and chk() == 0 and cv(5023, "date") == ["2025-12-31"] and cv(5024, "date") == ["2026-01-01"]
              and cv(5024, "start_at") == ["2025-12-31 23:00:00"])
        q("DELETE FROM public.t_md_work_calendar_summary WHERE i_work_calendar_summary_id IN (5023, 5024)")
        # (m6) kiem tra: 31/12 23:59:59 -> date 31/12; remark Anh/Han + email + dai -> che roi cat 200; qty am giu
        ins("t_inspection_gr_result", inspection_id=6020, inspection_time="2025-12-31 23:59:59", qty=-5, ng_qty=0,
            qc_result="D024001", remark="검사 불합격 NG see qc.lead@dongjin.vn or +84912345678 " + "x" * 190,
            user_id=77, i_state="RUNNING")
        run()
        r = q("SELECT date || '|' || qty || '|' || length(remark) || '|' || remark FROM mes_core.fact_inspection "
              "WHERE src_id=6020")
        check("(m6) kiem tra ranh gioi nam/remark/qty am %s" % [x[:90] for x in r],
              chk() == 0 and len(r) == 1 and r[0].startswith("2025-12-31|-5|200|검사 불합격 NG see [email] or [so-dien-thoai] x")
              and "@" not in r[0] and "912345678" not in r[0])
        q("DELETE FROM public.t_inspection_gr_result WHERE inspection_id=6020")
        # (m7) bang lich + kiem tra rong -> dung 0, --check 0 (bang rong khong phai loi)
        q("ALTER TABLE public.t_md_work_calendar_summary RENAME TO t_cal_keep")
        q("CREATE TABLE public.t_md_work_calendar_summary (LIKE public.t_cal_keep INCLUDING ALL)")
        q("ALTER TABLE public.t_inspection_gr_result RENAME TO t_insp_keep")
        q("CREATE TABLE public.t_inspection_gr_result (LIKE public.t_insp_keep INCLUDING ALL)")
        rc = run()
        check("(m7) lich + kiem tra rong -> dung 0, --check 0, 0 dong",
              rc == 0 and chk() == 0 and ncal() == 0 and n("fact_inspection") == 0)
        q("DROP TABLE public.t_md_work_calendar_summary")
        q("ALTER TABLE public.t_cal_keep RENAME TO t_md_work_calendar_summary")
        q("DROP TABLE public.t_inspection_gr_result")
        q("ALTER TABLE public.t_insp_keep RENAME TO t_inspection_gr_result")
        check("sau (m) sach", run() == 0 and chk() == 0 and ncal() == 1 and n("fact_inspection") == 1)

        # ------------------------------------------------------------------ (n) B03e1: ton cuoi ky
        # Trong tam: moi tong ton theo scope x thang phai bang raw, don vi nam trong khoa, thang rac lam
        # ca lan dung dung lai. current_qty 777 o moi dong: lay nham cot la tong lech ngay.
        ns = lambda: int(q("SELECT count(*) FROM mes_core.fact_stock_month")[0])  # noqa: E731
        sq = lambda cond: q("SELECT coalesce(sum(closing_qty)::text, '-') FROM mes_core.fact_stock_month "  # noqa: E731
                            "WHERE %s" % cond)[0]
        wh, ln, sp, mt = (bc.STOCK_SOURCE[s] for s in ("warehouse", "line", "supplier", "maintenance"))

        def stk(tbl, sid, **kw):
            base = {tbl[2:] + "_id": sid, "month": "2026-08", "material_id": "40", "material_code": "M1",
                    "material_desc": "m1", "unit_id": "EA", "closing_qty": 1, "current_qty": 777, "i_state": "RUNNING"}
            base.update(kw)
            ins(tbl, **base)
        stk(wh, 7000, stock="WH1", closing_qty=10)
        stk(wh, 7001, stock="WH1", unit_id="", closing_qty=3)
        stk(wh, 7002, stock="WH1", month="2026-07", closing_qty=7)
        stk(wh, 7003, stock="WH1", material_code="M2", unit_id="Pcs", closing_qty=2)
        stk(wh, 7004, stock="WH1", material_code="M2", unit_id="PCS", closing_qty=4)
        stk(wh, 7005, stock="WH1", closing_qty=999, i_state="DELETED")
        # 7006 + 7007 cung nhan LB9 cung thang, noi dung y het -> chi giu 7006 (nhan khong the trung)
        stk(wh, 7006, stock="WH1", closing_qty=10, label_no="LB9")
        stk(wh, 7007, stock="WH1", closing_qty=10, label_no="LB9")
        stk(ln, 7100, line="L01", closing_qty=20)
        # 7101 don vi rong -> lay EA (don vi duy nhat cua M1 tren line) -> cung nhom voi 7100
        stk(ln, 7101, line="L01", unit_id="", closing_qty=5)
        stk(sp, 7200, supplier="PT60", unit_id="KG", closing_qty=1.5)
        stk(mt, 7300, stock="MT1", month="2026-07", material_code="M3", closing_qty=4)
        check("(n) co ban ton -> dung 0, --check 0, 7 dong %s" % errs(),
              run() == 0 and chk() == 0 and ns() == 7 and sq("scope='warehouse'") == "36" and sq("scope='line'") == "25"
              and q("SELECT unit||':'||unit_filled||':'||src_rows FROM mes_core.fact_stock_month WHERE scope='line'")
              == ["EA:true:2"])
        # (n1) thang rac -> ROLLBACK, ban cu nguyen, loi chi lenh tim dong hong. '2026-8' va ' 2026-08'
        # Postgres tu doc duoc thanh ngay -> chi regex moi chan duoc; '2026-13' phai hien trong lenh tim.
        # main() chi thu voi gia tri dau (duong main -> 1 da kiem o (d)/(l1)); cac gia tri sau goi thang
        # build_db cho nhanh — moi lan dung la mot lan chay ca bo SQL
        for i, v in enumerate(("2026/08", "2026-8", " 2026-08", "2026-08 ", "2026-13", "", "abc", "08/2026")):
            stk(wh, 7009, stock="WH1", month=v)
            if i == 0:
                check("(n1) month %r -> main dung 1" % v, run() == 1)
            try:
                bc.build_db(db, "FAC01")
                check("(n1) month %r -> build_db phai loi" % v, False)
            except bc.CoreError as ex:
                check("(n1) month %r -> loi co DATE_HINT + ten bang ton (%s)" % (v, str(ex)[:120]),
                      bc.DATE_HINT in str(ex) and "thang-sai:" in str(ex)
                      and ("public.%s WHERE month !~ '%s'" % (wh, bc.MONTH_RX)) in str(ex))
            check("(n1) month %r -> ban cu nguyen" % v, ns() == 7 and only_core())
            q("DELETE FROM public.%s WHERE %s_id=7009" % (wh, wh[2:]))
        # Dong DELETED mang thang rac khong duoc lam hong lan dung (loc truoc khi ::date)
        stk(wh, 7010, stock="WH1", month="rac", i_state="DELETED")
        check("(n1) thang rac o dong DELETED -> dung 0, --check 0", run() == 0 and errs() == [] and ns() == 7)
        q("DELETE FROM public.%s WHERE %s_id=7010" % (wh, wh[2:]))
        # month NULL -> dong van vao (month_start/is_latest NULL) -> --check bat
        stk(wh, 7011, stock="WH1", month=None)
        run()
        e = errs()
        check("(n1) month NULL -> --check bat month_start + is_latest NULL %s" % e,
              any("fact_stock_month.month_start NULL 1" in x for x in e)
              and any("fact_stock_month.is_latest NULL 1" in x for x in e))
        q("DELETE FROM public.%s WHERE %s_id=7011" % (wh, wh[2:]))
        check("sau (n1) sach", run() == 0 and errs() == [] and ns() == 7)

        # (n2) raw doi kieu closing_qty sang chuoi: so thi van numeric, chu rac thi ROLLBACK
        q("ALTER TABLE public.%s ALTER COLUMN closing_qty TYPE varchar(255)" % wh)
        q("UPDATE public.%s SET closing_qty='12.5' WHERE %s_id=7000" % (wh, wh[2:]))
        check("(n2) closing_qty chuoi '12.5' -> dung 0, --check 0, van numeric",
              run() == 0 and errs() == [] and sq("scope='warehouse' AND month='2026-08' AND unit='EA'") == "22.5")
        q("UPDATE public.%s SET closing_qty='abc' WHERE %s_id=7000" % (wh, wh[2:]))
        check("(n2) closing_qty 'abc' -> dung 1, ban cu nguyen",
              run() == 1 and sq("scope='warehouse' AND month='2026-08' AND unit='EA'") == "22.5" and only_core())
        q("UPDATE public.%s SET closing_qty='10' WHERE %s_id=7000" % (wh, wh[2:]))
        q("ALTER TABLE public.%s ALTER COLUMN closing_qty TYPE double precision USING closing_qty::double precision" % wh)
        check("sau (n2) sach", run() == 0 and errs() == [] and sq("scope='warehouse'") == "36")
        # (n2b) NaN trong raw -> --check SAI
        q("UPDATE public.%s SET closing_qty='NaN' WHERE %s_id=7100" % (ln, ln[2:]))
        run()
        e = errs()
        check("(n2b) closing_qty NaN -> --check bat %s" % e,
              any("fact_stock_month.closing_qty NaN/Infinity 1 dong" in x for x in e))
        q("UPDATE public.%s SET closing_qty=20 WHERE %s_id=7100" % (ln, ln[2:]))
        check("sau (n2b) sach", run() == 0 and errs() == [])

        # (n3) cot cua mes_core bi doi kieu -> --check bao kieu, khong no giua chung
        for col in ("closing_qty", "is_latest", "src_rows", "month_start", "unit_filled"):
            q("ALTER TABLE mes_core.fact_stock_month ALTER COLUMN %s TYPE text" % col)
            try:
                e = errs()
            except bc.CoreError as ex:
                e = ["NO: %s" % ex]
            check("(n3) fact_stock_month.%s thanh text -> --check bao kieu %s" % (col, e),
                  any(("fact_stock_month.%s kieu text" % col) in x for x in e) and not any(x.startswith("NO:") for x in e))
            run()

        # (n4) mes_core bi sua tay / SQL sai -> --check bat tung loai
        def broken(sql, want, label):
            q(sql)
            e = errs()
            check("(n4) %s -> --check bat %r %s" % (label, want, e), any(want in x for x in e))
            run()
        broken("DELETE FROM mes_core.fact_stock_month WHERE scope='supplier'", "thieu scope supplier", "mat scope")
        broken("DELETE FROM mes_core.fact_stock_month WHERE scope='warehouse' AND unit=''",
               "scope=warehouse lech raw o 1 thang: 2026-08 src_rows 4 != raw 5 dong", "mat mot nhom")
        broken("UPDATE mes_core.fact_stock_month SET closing_qty = closing_qty + 0.001 WHERE scope='line'",
               "scope=line lech raw o 1 thang: 2026-08 closing_qty 25.001 != raw 25", "lech tong 0.001")
        broken("UPDATE mes_core.fact_stock_month SET is_latest = false WHERE scope='maintenance'",
               "scope=maintenance is_latest sai: 0 thang", "scope mat thang moi nhat")
        broken("UPDATE mes_core.fact_stock_month SET is_latest = true WHERE scope='warehouse'",
               "scope=warehouse is_latest sai: 2 thang", "hai thang is_latest")
        broken("UPDATE mes_core.fact_stock_month SET scope='kho' WHERE scope='warehouse'", "scope la: kho", "scope la")
        broken("INSERT INTO mes_core.fact_stock_month SELECT * FROM mes_core.fact_stock_month WHERE scope='line'",
               "trung (scope, month, material_code, location, unit): 1 dong thua", "trung khoa")
        # Lech duoi nguong 1e-6 (thu tu cong double -> numeric) khong phai loi
        q("UPDATE mes_core.fact_stock_month SET closing_qty = closing_qty + 0.0000001 WHERE scope='line'")
        e = errs()
        check("(n4) lech 1e-7 -> van DAT %s" % e, e == [])
        # mot lan qua main --check: loi o tren thuc su lam thoat 1
        q("DELETE FROM mes_core.fact_stock_month WHERE scope='supplier'")
        check("(n4) mat scope -> main --check 1", chk() == 1)
        check("sau (n4) sach", run() == 0 and chk() == 0 and ns() == 7)

        # (n5) DOT BIEN core_70 (ban sao trong thu muc tam, file that khong doi) -> --check phai bat
        def mutate(name, pairs):
            d = os.path.join(tmp, "sql_" + name)
            os.makedirs(d)
            for f in bc.sql_files():
                shutil.copy(f, d)
            p = os.path.join(d, "core_70_stock.sql")
            with open(p, encoding="utf-8") as fh:
                s = fh.read()
            for a, b in pairs:
                check("(n5) %s: tim thay %r" % (name, a), a in s)
                s = s.replace(a, b)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(s)
            return d
        unit_expr = "upper(trim(coalesce(k.unit_id, '')))"
        mutants = (
            # bo don vi khoi khoa: tong src_rows/closing_qty VAN khop -> chi so nhom bat duoc
            ("bo_unit", [("GROUP BY scope, month, material_code, location, unit\n",
                          "GROUP BY scope, month, material_code, location\n"),
                         ("           location,\n           unit,\n", "           location,\n           max(unit) AS unit,\n")],
             "scope=warehouse lech raw o 1 thang: 2026-08 2 nhom != raw 3 khoa"),
            # bo upper(): 'Pcs' va 'PCS' thanh hai dong
            ("bo_upper", [(unit_expr, "trim(coalesce(k.unit_id, ''))")],
             "scope=warehouse lech raw o 1 thang: 2026-08 4 nhom != raw 3 khoa"),
            # quen loc DELETED o nhanh kho: +999
            ("bo_loc", [("FROM public.%s k\n    WHERE :stock_filter" % wh, "FROM public.%s k\n    WHERE true" % wh)],
             "scope=warehouse lech raw o 1 thang: 2026-08 src_rows 6 != raw 5 dong"),
            # bo khu nhan trung: 7007 (cung nhan LB9 voi 7006) vao lai
            ("bo_khu_nhan", [("WHERE k.rn = 1 OR nullif(trim(k.label_no), '') IS NULL", "WHERE true")],
             "scope=warehouse lech raw o 1 thang: 2026-08 src_rows 6 != raw 5 dong"),
            # lay current_qty thay closing_qty (nhanh line)
            ("current_qty", [("k.line, %s, k.closing_qty::numeric" % unit_expr, "k.line, %s, k.current_qty::numeric" % unit_expr)],
             "scope=line lech raw o 1 thang: 2026-08 closing_qty 1554 != raw 25"),
            # bo suy don vi: 7101 tach thanh nhom '' rieng
            # (B03y: bieu thuc co them buoc danh muc cu)
            ("bo_suy_don_vi", [("coalesce(cu.unit, lu.unit, k.unit)           AS unit", "k.unit AS unit")],
             "scope=line lech raw o 1 thang: 2026-08 2 nhom != raw 1 khoa"),
            # suy don vi ca o scope khac line: kho 7001 (rong) bi gan EA
            ("suy_khac_scope", [("LEFT JOIN lu ON k.scope = 'line' AND", "LEFT JOIN lu ON")],
             "scope=warehouse lech raw o 1 thang: 2026-08 2 nhom != raw 3 khoa"),
            # is_latest tren ca bang thay vi tung scope: bao tri (2026-07) mat thang moi nhat
            ("latest_ca_bang", [("OVER (PARTITION BY scope)", "OVER ()")],
             "scope=maintenance is_latest sai: 0 thang"),
        )
        for name, pairs, want in mutants:
            d = mutate(name, pairs)
            try:
                bc.build_db(db, "FAC01", sql_dir=d)
                e = errs()
            except bc.CoreError as ex:
                e = ["DUNG LOI: %s" % ex]
            check("(n5) dot bien %s -> --check bat %r %s" % (name, want, e), any(want in x for x in e))
            # hoan tac: dung lai tu SQL that (file that khong he bi sua)
            check("(n5) hoan tac %s -> dung lai 0" % name, run() == 0 and ns() == 7)
        check("sau (n5) sach", errs() == [])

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
              and any(x.startswith("fact_loss_time.shift NULL") for x in e) and chk() == 1)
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
print("%s — %d loi" % ("DAT" if fails == 0 else "CO LOI", fails))
sys.exit(1 if fails else 0)
