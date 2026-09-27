# -*- coding: utf-8 -*-
"""Kiem thu doc lap B05r (tester): phien psql giu mo cua check_db (_CheckSession) — co tinh lam hong.

Chay:  python tests/test_tester_b05r.py   (tu thu muc Backend). Khong goi Groq / MES.
Can Docker + image sun-postgres: tao container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do.
Khong dung toi sun_dw, sun_postgres hay _data. Thu muc tam duy nhat tao bang tempfile.mkdtemp va xoa qua dung bien do.

Ca: dong ket qua trung/giong dau moc "@@B05r"; NOTICE rat dai (stderr day) truoc cau dung va cau loi; stderr cua
cau truoc khong lan vao loi cau sau; container bi restart / stop giua cau -> CoreError chu khong treo, cau sau mo
phien moi; hai check_db song song hai DB (hai tien trinh) cho ket qua giong chay tuan tu co CHECK_ONE_SESSION=False;
SQL rong / chu thich cuoi / nhieu cau / tieng Han-Viet / CR trong du lieu giong het lr.psql; ngoai le trong with ->
dong phien; SQL mo ngoac nhay khong dong -> CoreError theo han client (khong treo vo han).
"""
import io
import logging
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
import _core_base as cb  # noqa: E402

logging.basicConfig(level=logging.WARNING, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
ENV_KEYS = ("DW_PG_EXEC", "DW_PG_USER")
NOWHERE = "sun_test_khong_ton_tai_" + secrets.token_hex(4)
os.environ["DW_PG_EXEC"] = "docker exec -i " + NOWHERE
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def same_both(label, sql, db):
    """Ket qua qua phien B05r phai giong het duong cu lr.psql (head + sql)."""
    try:
        new = bc._psql(sql, db)
    except bc.CoreError as e:
        new = "LOI: " + str(e).splitlines()[-1].split("ERROR:")[-1].strip()[:80]
    try:
        old = lr.psql(bc._check_head() + sql, db)
    except lr.LoadError as e:
        old = "LOI: " + str(e).splitlines()[-1].split("ERROR:")[-1].strip()[:80]
    check("%s: phien %r == cu %r" % (label, new if len(repr(new)) < 200 else repr(new)[:200],
                                     old if len(repr(old)) < 200 else repr(old)[:200]), new == old)


def pure_part():
    # Khong co phien -> _psql di duong cu (khong container -> CoreError, khong treo)
    check("ngoai check_db khong co phien", bc._SESSION[0] is None)
    try:
        bc._psql("SELECT 1", "raw_tms_20260918")
        check("container khong ton tai phai CoreError", False)
    except bc.CoreError:
        check("container khong ton tai -> CoreError", True)
    # Phien toi container khong ton tai: docker exec thoat ngay -> CoreError, khong treo
    s = bc._CheckSession("raw_tms_20260918")
    t0 = time.time()
    try:
        s.query("SELECT 1")
        check("phien toi container khong ton tai phai CoreError", False)
    except bc.CoreError as e:
        check("phien toi container khong ton tai -> CoreError nhanh (%.1f s): %s" % (time.time() - t0, str(e)[-80:]),
              time.time() - t0 < 60 and s.p is None)
    # Co CHECK_ONE_SESSION=False -> _check_session khong mo phien
    keep = bc.CHECK_ONE_SESSION
    try:
        bc.CHECK_ONE_SESSION = False
        with bc._check_session("x") as ss:
            check("co tat -> khong phien", ss is None and bc._SESSION[0] is None)
    finally:
        bc.CHECK_ONE_SESSION = keep


def session_cases(cname, db, db2):
    with bc._check_session(db) as s:
        check("phien mo", s is not None)
        # 1. Dong ket qua giong/tr ung dau moc
        prev_mark = "@@B05r%s_%d" % (s.tag, s.n)  # dau moc cau truoc (n=0 -> chua dung) va cau hien tai + 1
        bc._psql("SELECT 1", db)
        used = "@@B05r%s_%d" % (s.tag, s.n)
        rows = bc._psql("SELECT '@@B05r' UNION ALL SELECT %s UNION ALL SELECT %s UNION ALL SELECT '@@B05r%s' "
                        "UNION ALL SELECT 'sau'" % (lr._lit(used), lr._lit(prev_mark), s.tag[:8]), db)
        check("dong trung dau moc cu / tien to -> doc du 5 dong %s" % rows,
              rows == ["@@B05r", used, prev_mark, "@@B05r" + s.tag[:8], "sau"])
        # dau moc nam giua dong, sat dau/cuoi dong
        nxt = "@@B05r%s_%d" % (s.tag, s.n + 1)
        rows = bc._psql("SELECT %s UNION ALL SELECT %s UNION ALL SELECT 'z'" % (lr._lit("x" + nxt), lr._lit(nxt + "y")),
                        db)
        check("dau moc dung cau nay nhung dinh chu -> khong cat som %s" % rows, rows == ["x" + nxt, nxt + "y", "z"])
        # dong 70.000 byte roi dau moc: tim trong cua so 65536 cuoi van thay
        rows = bc._psql("SELECT repeat('a', 70000) UNION ALL SELECT repeat('b', 131072)", db)
        check("dong rat dai (70k/128k byte) doc du", len(rows) == 2 and rows[0] == "a" * 70000
              and rows[1] == "b" * 131072)

        # 2. NOTICE rat dai (vuot ong 64 KiB nhieu lan) truoc cau dung
        t0 = time.time()
        rows = bc._psql("DO $$BEGIN FOR i IN 1..300 LOOP RAISE NOTICE '%', repeat('n', 20000); END LOOP; END$$; "
                        "SELECT 'ok'", db)
        check("NOTICE ~6 MB tren stderr khong treo, ket qua dung %s (%.1f s)" % (rows, time.time() - t0),
              rows == ["ok"])
        # NOTICE dai roi loi -> CoreError chua thong diep loi (duoi stderr), khong chua NOTICE cau truoc
        bc._psql("DO $$BEGIN RAISE NOTICE 'CAUTRUOC_%s'; END$$; SELECT 1" % s.tag, db)
        try:
            bc._psql("DO $$BEGIN FOR i IN 1..50 LOOP RAISE NOTICE '%', repeat('m', 20000); END LOOP; END$$; "
                     "SELECT 1/0", db)
            check("NOTICE + loi phai CoreError", False)
        except bc.CoreError as e:
            m = str(e)
            check("NOTICE dai + loi -> CoreError co 'division by zero', do dai gioi han (%d)" % len(m),
                  "division by zero" in m and len(m) < lr.STDERR_KEEP + 200)
            check("stderr cau truoc khong lan vao loi cau sau", ("CAUTRUOC_" + s.tag) not in m)
        check("sau loi mo phien moi", bc._psql("SELECT 5", db) == ["5"] and s.p is not None)
        # Loi o cau dau cua phien moi: stderr bat dau tu 0
        s.close()
        try:
            bc._psql("SELECT * FROM bang_khong_co_b05r", db)
            check("bang khong co phai CoreError", False)
        except bc.CoreError as e:
            check("cau dau phien loi -> CoreError ro rang: %s" % str(e)[-80:], "bang_khong_co_b05r" in str(e))

        # 3. Tuong duong lr.psql: rong, chu thich cuoi, nhieu cau, Han/Viet, CR, NULL, ';' thua
        same_both("SQL rong", "", db)
        same_both("chu thich cuoi dong", "SELECT 1 -- chu thich", db)
        same_both("chu thich khoi chua dau moc", "SELECT 2 /* @@B05r */", db)
        same_both("nhieu cau", "SELECT 1; SELECT 2 UNION ALL SELECT 3", db)
        same_both("dau ; thua", "SELECT 9;;", db)
        same_both("tieng Han / Viet", "SELECT '생산 실적 불량' || '|' || 'Sản lượng ngày 31/12'", db)
        same_both("CR va CRLF trong du lieu", "SELECT 'a' || chr(13) || 'b' || chr(13) || chr(10) || 'c'", db)
        same_both("NULL va cot trong", "SELECT NULL::text, '', 'x'", db)
        same_both("so am / ngay ranh gioi", "SELECT -1.5::numeric, '2025-12-31'::date + 1, '2026-01-01'::date - 1", db)
        same_both("ket qua rong", "SELECT 1 WHERE false", db)
        same_both("chuoi co dau nhay don", "SELECT 'it''s'", db)
        same_both("dollar quote chua ; va \\echo gia", "SELECT $q$a; b $q$ || 'c'", db)
        same_both("loi SQL", "SELECT 1/0", db)
        # SET LOCAL o cau truoc khong lan; SET trong cau (CAL_CHECK_PLAN) khong lan
        bc._psql(bc.CAL_CHECK_PLAN + "SELECT 1", db)
        bc._psql("SET work_mem = '77MB'; SET search_path = pg_catalog; SELECT 1", db)
        got = bc._psql("SHOW enable_nestloop", db) + bc._psql("SHOW work_mem", db) + bc._psql("SHOW search_path", db)
        check("SET cau truoc khong lan (nestloop/work_mem/search_path) %s" % got,
              got == ["on", "4MB", '"$user", public'])
        # DB khac trong phien -> lr.psql, khong dung phien
        n0 = s.n
        check("DB khac trong phien -> dung DB kia", bc._psql("SELECT current_database()", db2) == [db2] and s.n == n0)

        # 4. Mo ngoac nhay khong dong: psql cho them input -> han client cat, khong treo vo han
        keep_to = bc.CHECK_CLIENT_TIMEOUT
        bc.CHECK_CLIENT_TIMEOUT = 4
        t0 = time.time()
        try:
            bc._psql("SELECT 'khong dong", db)
            check("nhay khong dong phai CoreError", False)
        except bc.CoreError as e:
            check("nhay khong dong -> CoreError sau %.1f s" % (time.time() - t0),
                  time.time() - t0 < 4 + bc.KILL_WAIT_SECS + 10 and s.p is None)
        finally:
            bc.CHECK_CLIENT_TIMEOUT = keep_to
        check("sau nhay khong dong phien moi chay", bc._psql("SELECT 6", db) == ["6"])

        # 5. Container restart giua cau -> CoreError chu khong treo; cau sau (sau khi container len) mo phien moi
        for how in (["docker", "restart", "-t", "2", cname], ["docker", "kill", "-s", "KILL", cname]):
            box = {}

            def run():
                t = time.time()
                try:
                    box["r"] = bc._psql("SELECT pg_sleep(40), 'xong'", db)
                except bc.CoreError as e:
                    box["e"] = str(e)
                box["dt"] = time.time() - t
            th = threading.Thread(target=run)
            th.start()
            time.sleep(3)
            r = cb.sh(how)
            th.join(120)
            check("%s giua cau -> CoreError (%s) sau %.1f s: %s" % (how[1], r.returncode, box.get("dt", -1),
                                                                    box.get("e", box.get("r"))[-100:] if box else "-"),
                  not th.is_alive() and "e" in box and box["dt"] < 40)
            if how[1] == "kill":
                cb.sh(["docker", "start", cname])
            ok = cb.fb.wait_container(cname)
            check("%s: container len lai" % how[1], ok)
            check("%s: cau sau mo phien moi" % how[1], bc._psql("SELECT 8", db) == ["8"])

        # 6. Ngoai le trong with -> phien dong, khong con tien trinh
        p = s.p
    check("ra with -> dong phien", bc._SESSION[0] is None and s.p is None and (p is None or p.poll() is not None))
    try:
        with bc._check_session(db) as s2:
            bc._psql("SELECT 1", db)
            p2 = s2.p
            raise KeyboardInterrupt()
    except KeyboardInterrupt:
        pass
    check("KeyboardInterrupt trong with -> dong phien, psql thoat", bc._SESSION[0] is None and s2.p is None
          and p2.poll() is not None)


PAR = r'''
import json, os, sys
sys.path.insert(0, os.getcwd())
from app.dw import build_core as bc
bc.CHECK_ONE_SESSION = sys.argv[3] == "1"
st = {}
e = bc.check_db(sys.argv[1], sys.argv[2], st)
print("@@JSON" + json.dumps([e, sorted(st)]))
'''


def parallel_part(tmp, dbs):
    """Hai check_db song song, hai DB, hai tien trinh, co bat -> giong tuan tu co tat."""
    f = os.path.join(tmp, "par.py")
    with open(f, "w", encoding="utf-8") as fh:
        fh.write(PAR)

    def launch(db, fac, flag):
        return subprocess.Popen([sys.executable, f, db, fac, flag], cwd=BACKEND, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True)

    def out(p):
        o, _ = p.communicate(timeout=900)
        for ln in o.splitlines():
            if ln.startswith("@@JSON"):
                return ln[6:]
        return "KHONG CO KET QUA: " + o[-300:]
    ref = {db: out(launch(db, fac, "0")) for db, fac in dbs}
    ps = [(db, launch(db, fac, "1")) for db, fac in dbs]
    got = {db: out(p) for db, p in ps}
    for db, _fac in dbs:
        check("song song %s: giong tuan tu co tat (%s / %s)" % (db, got[db][:120], ref[db][:120]),
              got[db] == ref[db] and not got[db].startswith("KHONG"))
    # Trong mot tien trinh: check_db long nhau (DB khac) -> DB trong di duong cu, ket qua giong
    errs = {}
    with bc._check_session(dbs[0][0]):
        errs["long"] = bc.check_db(dbs[1][0], dbs[1][1])
    check("check_db long nhau DB khac -> giong chay rieng",
          errs["long"] == __import__("json").loads(ref[dbs[1][0]])[0])


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_b05r_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not cb.start_container(cname, check):
            return
        dbs = {"TMS": "raw_tms_20260918", "DJVN": "raw_djvn_20260918"}
        for db in dbs.values():
            lr.psql("CREATE DATABASE %s" % db)
            cb.load_fixture(cname, db, check)
        for src, db in dbs.items():
            cb.seed(db, lr.LIVE[src])
        check("dung hai nha may -> 0", bc.main(["--dest", tmp]) == 0)
        # Cay mot loi vao DJVN de ket qua song song khong rong
        lr.psql("UPDATE mes_core.fact_production_scan SET factory = 'XX' WHERE scan_id = "
                "(SELECT min(scan_id) FROM mes_core.fact_production_scan)", dbs["DJVN"])
        parallel_part(tmp, [(dbs["TMS"], "FAC01"), (dbs["DJVN"], "DJVN1")])
        session_cases(cname, dbs["TMS"], dbs["DJVN"])
    finally:
        restore = saved
        for k, v in restore.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        cb.sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    pure_part()
    docker_part()
    print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, n_checks))
    sys.exit(1 if fails else 0)
