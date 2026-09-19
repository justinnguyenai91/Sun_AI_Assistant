# -*- coding: utf-8 -*-
"""Ca co tinh lam hong bang fact cua mes_core (B03b): nhan dong qua join, PO trung, qty/ngay rac,
conninfo, --check tren mes_core cu (chi co dim).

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

        # (f) mes_core cu cua B03a (chi dim, chua co fact) -> --check phai SAI, neu ro 2 bang fact
        old_sql = os.path.join(tmp, "sql_b03a")
        os.makedirs(old_sql)
        for f in bc.sql_files():
            if "core_20_" not in os.path.basename(f):
                shutil.copy(f, old_sql)
        bc.build_db(db, "FAC01", sql_dir=old_sql)
        e = errs()
        check("(f) mes_core B03a thieu fact -> bao thieu 2 bang %s" % e,
              any("thieu bang" in x and "fact_production_order" in x and "fact_production_scan" in x for x in e))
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

        def scan(sid, **kw):
            base = dict(i_scan_id=sid, i_prod_order_id=500, workstation_id=100, final_yn="Y", i_state="RUNNING",
                        i_scan_date="2026-09-17", i_scan_time="2026-09-17 10:00", scan_type="SERIAL",
                        i_serial_qty=1, i_shift="DAY")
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

        # (g) scan tro PO cua nha may khac -> po_no/model_code NULL -> --check bat
        scan(1010, i_prod_order_factory_code="DJVN1")
        run()
        e = errs()
        check("(g) PO factory khac -> po_no NULL bi bat %s" % e, any("fact_production_scan.po_no NULL 1" in x for x in e))
        q("DELETE FROM public.t_production_scan WHERE i_scan_id=1010")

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
        check("ket thuc sach", run() == 0 and chk() == 0 and qty() == "3")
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
