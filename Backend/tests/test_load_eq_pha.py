# -*- coding: utf-8 -*-
"""B30c (tester) — thu PHA load_eq tren container tam sun_test_<ngau nhien> (khong sun_dw, khong _data, khong MES/Groq).

  1. value co dau phay thap phan "1,5" va cac chuoi gan-so khac -> value_num NULL (khong doan); tham so tieng Han/Anh
     giu nguyen.
  2. Nguon doi THU TU cot (cung ten) -> nap dung cot theo ten.
  3. interface_date rac o dong DJVN1 -> HONG, ban cu nguyen, khong bang dung do.
  4. interface_date rac chi o dong nha may KHAC (FAC02, bi loc) -> ghi nhan hanh vi.
  5. File backup bi cat giua chung -> HONG, ban cu nguyen, khong bang dung do.
  6. Thang co 0 dong sau loc (thang mo + thang dong truoc co dong) -> phan vung bi DROP, cua so bo thang do, --check DAT.
  7. Swap bi chan khoa (lock_timeout) -> HONG, ban cu nguyen, bang dung do duoc don.
  8. SIGKILL load_eq trong luc swap dang cho khoa -> kho KHONG o trang thai nua voi; lan sau nap lai + --check DAT.
  9. Hai load_eq cung luc -> khoa load_raw.lock: mot ben thoat ma 1, khong ghi de last_run; --check DAT.
 10. Ranh gioi nam 31/12 16:59:59 UTC / 17:00:00 UTC -> 31/12 va 01/01 gio VN, dung phan vung, --check DAT.

Thu muc mkdtemp (xoa qua dung bien do). Chay: python tests/test_load_eq_pha.py (tu thu muc Backend).
"""
import io
import json
import logging
import os
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import drive_fetch as df  # noqa: E402
from app.dw import load_eq as le  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0
IMAGE = "dthausdockerhub/aichatbox:sun-postgres"
ENV_KEYS = ("DW_PG_EXEC", "DW_PG_USER", "DW_BACKUP_DIR_IN_PG", "DW_BUILD_LOCK_TIMEOUT", bc.READER_PW_ENV)
_SAVED = {k: os.environ.get(k) for k in ENV_KEYS}
os.environ["DW_PG_EXEC"] = "docker exec -i sun_test_khong_ton_tai_" + secrets.token_hex(4)


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def restore_env(saved):
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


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


# --------------------------------------------------------------------------- phan thuan (khong docker)
for bm, m, want in (("2027-01", "2026-12", True), ("2027-01", "2026-11", False), ("2026-12", "2027-01", True)):
    check("is_open(%s, file %s) = %s" % (m, bm, want), le.is_open(m, bm) == want)
check("candidates qua nam", le.candidates(["2026-12", "2027-01", "2026-05"], "2026-06") == ["2027-01", "2026-12"])
check("parse_copy: bang tien to trung (t_equipment_raw_data_2026_09_old) -> None",
      le.parse_copy("COPY public.t_equipment_raw_data_2026_09_old (a) FROM stdin;\n", "t_equipment_raw_data_2026_09")
      is None)
check("month_of: bang _default khong phai thang", le.month_of("t_equipment_raw_data_default") is None)

COLS = [c for c, _ in le.SRC_COLS]
TYPES = {"i_equipment_raw_data_id": "bigint NOT NULL", "i_factory_code": "varchar(255) NOT NULL",
         "i_dte_log_i": "timestamp NOT NULL", "i_dte_log_u": "timestamp NOT NULL", "i_usr_log_i": "varchar(255) NOT NULL",
         "i_usr_log_u": "varchar(255) NOT NULL", "i_version": "integer NOT NULL", "i_state": "varchar(255) NOT NULL",
         "interface_date": "varchar(255) NOT NULL", "interface_time": "timestamp", "parameter": "varchar(255)",
         "serial_no": "varchar(255)", "value": "varchar(255)", "i_equipment_id": "bigint",
         "equipment_id_factory_code": "varchar(255)", "material_id": "bigint", "material_factory_code": "varchar(255)",
         "workstation_id": "bigint", "work_station_factory_code": "varchar(255)", "production_order_no": "varchar(255)",
         "production_order_pk_factorycode": "varchar(255)", "production_order_pk_id": "bigint"}
PMONTHS = ["2026_%02d" % m for m in range(3, 11)] + ["2026_12", "2027_01"]


def ddl(order):
    cols = ", ".join("%s %s" % (c, TYPES[c]) for c in order)
    return ("CREATE TABLE public.t_equipment_raw_data (%s, PRIMARY KEY (i_equipment_raw_data_id, i_factory_code, "
            "interface_date)) PARTITION BY RANGE (interface_date);\n" % cols
            + "".join("CREATE TABLE public.t_equipment_raw_data_%s PARTITION OF public.t_equipment_raw_data FOR VALUES "
                      "FROM ('%s-01') TO ('%s-01');\n" % (m, m.replace("_", "-"), le.next_month(m.replace("_", "-")))
                      for m in PMONTHS))


_ID = [0]


def lit(v):
    return "NULL" if v is None else "'%s'" % v.replace("'", "''")


def row(fac, day, utc, value="1", param="p", state="RUNNING"):
    _ID[0] += 1
    return {"i_equipment_raw_data_id": str(_ID[0]), "i_factory_code": lit(fac), "i_dte_log_i": "now()",
            "i_dte_log_u": "now()", "i_usr_log_i": "'A'", "i_usr_log_u": "'A'", "i_version": "0",
            "i_state": lit(state), "interface_date": lit(day), "interface_time": lit(utc), "parameter": lit(param),
            "serial_no": lit("S%d" % _ID[0]), "value": lit(value), "i_equipment_id": "7",
            "equipment_id_factory_code": lit(fac), "material_id": "8", "material_factory_code": lit(fac),
            "workstation_id": "9", "work_station_factory_code": lit(fac), "production_order_no": "'PO1'",
            "production_order_pk_factorycode": lit(fac), "production_order_pk_id": "1"}


def insert(rows, order=COLS):
    return "INSERT INTO public.t_equipment_raw_data (%s) VALUES %s;\n" % (
        ", ".join(order), ", ".join("(%s)" % ", ".join(r[c] for c in order) for r in rows))


VALS = {"1,5": None, "1.5.2": None, "-": None, ".": None, "--1": None, "0x1A": None, "Infinity": None, "NaN": None,
        "-0.0": "0.0", "1_000": None, "٣": None, " ": None, "": None, "1 000": None, "1e-3": None,
        "１.５": None, "0012.50": "12.50", "-.5": "-0.5", "1,234.5": None}
BASE = ([row("DJVN1", "2026-06-10", "2026-06-10 02:00:00", "1"), row("DJVN1", "2026-06-11", "2026-06-11 02:00:00", "2"),
         row("DJVN1", "2026-07-10", "2026-07-10 02:00:00", "3"), row("DJVN1", "2026-08-10", "2026-08-10 02:00:00", "4"),
         row("DJVN1", "2026-09-10", "2026-09-10 02:00:00", "5"),
         row("DJVN1", "2026-09-10", "2026-09-10 02:00:00", "7", "압력"),  # 압력
         row("DJVN1", "2026-09-10", "2026-09-10 02:00:00", "8", "Pressure (kPa)"),
         row("FAC02", "2026-09-10", "2026-09-10 02:00:00", "9")]
        + [row("DJVN1", "2026-09-11", "2026-09-11 02:00:00", v, "vn") for v in VALS])
F1 = "DJVN_backup_2026-09-27_2230.sql"


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_eqpha_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    holders = []
    try:
        r = sh(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw", "-e",
                "POSTGRES_PASSWORD=" + secrets.token_hex(12), "-e", "POSTGRES_DB=sun_dw", IMAGE])
        if r.returncode != 0:
            check("docker run: " + r.stderr.strip(), False)
            return
        from _fact_base import wait_container
        if not wait_container(cname):
            check("postgres trong %s khong san sang" % cname, False)
            return
        os.environ.update({"DW_PG_EXEC": "docker exec -i " + cname, "DW_PG_USER": "sun_dw",
                           "DW_BACKUP_DIR_IN_PG": "/backups"})
        os.environ.pop(bc.READER_PW_ENV, None)
        os.environ.pop("DW_BUILD_LOCK_TIMEOUT", None)
        sh(["docker", "exec", cname, "mkdir", "-p", "/backups"])

        def psql(sql, db="sun_core"):
            return lr.psql(sql, db)

        def dump(db, name):
            r = sh(["docker", "exec", cname, "pg_dump", "-U", "sun_dw", "-Fc", "-d", db, "-f", "/backups/" + name])
            check("pg_dump %s: %s" % (name, r.stderr.strip()[-200:]), r.returncode == 0)

        def manifest(name):
            with open(os.path.join(tmp, df.MANIFEST_NAME), "w", encoding="utf-8") as fh:
                json.dump({"files": {"DJVN": {"name": name, "id": "id-" + name, "complete": True}}}, fh)

        def run(*a):
            return le.main(["--dest", tmp, "--source", "DJVN"] + list(a))

        def errs():
            return le.check_errs(tmp, ("DJVN",))

        def em():
            return le.read_manifest(tmp)

        def oids():
            return psql("SELECT c.relname || '|' || c.oid FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid "
                        "WHERE i.inhparent = 'eq_djvn.thong_so'::regclass ORDER BY 1")

        def leftovers():
            return psql("SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON "
                        "n.oid = c.relnamespace WHERE n.nspname LIKE 'eq%' AND c.relname LIKE '%\\_nap%' ORDER BY 1")

        def view_counts():
            return psql("SELECT to_char(ngay_vn, 'YYYY-MM') || '|' || count(*) FROM eq.thong_so WHERE factory = 'DJVN1' "
                        "GROUP BY to_char(ngay_vn, 'YYYY-MM') ORDER BY 1")

        def variant(db, sql, fname):
            lr.psql("CREATE DATABASE %s TEMPLATE src" % db)
            lr.psql(sql, db)
            dump(db, fname)
            manifest(fname)

        lr.psql("CREATE DATABASE src")
        lr.psql(ddl(COLS) + insert(BASE), "src")
        dump("src", F1)
        manifest(F1)

        # ---- 1. value_num + tham so Han/Anh
        check("nap lan dau -> 0", run() == 0)
        got = json.loads(psql("SELECT json_object_agg(value, value_num::text) FROM eq_djvn.thong_so WHERE parameter = "
                              "'vn'")[0])
        bad = {v: (got.get(v, "THIEU"), w) for v, w in VALS.items() if got.get(v, "THIEU") != w}
        check("value_num: chuoi gan-so (\"1,5\", \"1.5.2\", \"0x1A\", NaN, ...) -> NULL, so ASCII -> so; lech %s" % bad,
              not bad)
        check("value \"1,5\" giu nguyen chuoi goc", psql("SELECT count(*) FROM eq.thong_so WHERE value = '1,5' AND "
                                                          "value_num IS NULL") == ["1"])
        check("tham so tieng Han / Anh giu nguyen", psql("SELECT count(*) FROM eq.thong_so WHERE parameter IN "
                                                          "('압력', 'Pressure (kPa)')") == ["2"])
        check("FAC02 khong vao eq", psql("SELECT count(*) FROM eq_djvn.thong_so WHERE i_factory_code <> 'DJVN1'")
              == ["0"])
        check("--check sau nap dau DAT %s" % errs(), errs() == [])
        base_oids, base_view = oids(), view_counts()

        # ---- 2. nguon doi thu tu cot (cung ten) -> nap theo ten
        rev = list(reversed(COLS))
        lr.psql("CREATE DATABASE src_o")
        lr.psql(ddl(rev) + insert(BASE, rev), "src_o")
        dump("src_o", "DJVN_backup_2026-09-28_0100.sql")
        manifest("DJVN_backup_2026-09-28_0100.sql")
        check("doi thu tu cot -> nap 0", run("--force") == 0)
        check("doi thu tu cot -> cung so dong / gia tri (%s)" % view_counts(), view_counts() == base_view and psql(
            "SELECT count(*) FROM eq.thong_so WHERE value = '1,5' AND parameter = 'vn' AND production_order_no = 'PO1'")
            == ["1"])
        check("doi thu tu cot -> --check DAT %s" % errs(), errs() == [])
        base_oids = oids()

        # ---- 3. interface_date rac o dong DJVN1 (nam trong khoang chuoi cua phan vung 2026_09)
        for i, (junk, fac) in enumerate((("2026-09-3x", "DJVN1"), ("2026-09-31", "DJVN1"))):
            fname = "DJVN_backup_2026-09-28_%02d00.sql" % (i + 2)
            variant("src_j%d" % i, insert([row(fac, junk, "2026-09-12 02:00:00", "1")]), fname)
            rc = run()
            m = em()
            check("interface_date rac %r (%s) -> ma 1 (%s)" % (junk, fac, rc), rc == 1)
            check("interface_date rac %r -> last_run loi, loi ghi lai (%s)"
                  % (junk, str(m["sources"]["DJVN"].get("last_error"))[:160]),
                  m["last_run"]["sources"].get("DJVN") == "loi" and m["sources"]["DJVN"].get("last_error"))
            check("interface_date rac %r -> ban cu nguyen (oid)" % junk, oids() == base_oids)
            check("interface_date rac %r -> khong bang dung do %s" % (junk, leftovers()), leftovers() == [])
            check("interface_date rac %r -> --check van DAT tren ban cu %s" % (junk, errs()), errs() == [])

        # ---- 4. interface_date rac CHI o dong nha may khac (bi loc) — ghi nhan
        variant("src_k", insert([row("FAC02", "2026-09-3x", "2026-09-12 02:00:00", "1")]),
                "DJVN_backup_2026-09-28_0500.sql")
        rc4 = run()
        print("GHI NHAN: interface_date rac chi o dong FAC02 (bi loc) -> load_eq ma %d, last_run %s" %
              (rc4, em()["last_run"]["sources"]))
        check("rac o dong FAC02 -> du hong hay khong, ban trong kho van nhat quan %s" % errs(), errs() == [])
        check("rac o dong FAC02 -> khong bang dung do", leftovers() == [])
        manifest(F1)
        check("quay lai F1 --force -> 0", run("--force") == 0)
        base_oids, base_view = oids(), view_counts()

        # ---- 5. file backup bi cat giua chung
        big = ("INSERT INTO public.t_equipment_raw_data SELECT 100000 + g, 'DJVN1', now(), now(), 'A', 'A', 0, "
               "'RUNNING', '2026-09-20', '2026-09-20 02:00:00', 'p', md5(g::text) || md5((g * 7)::text), "
               "md5((g * 3)::text), 7, 'DJVN1', 8, 'DJVN1', 9, 'DJVN1', 'PO1', 'DJVN1', 1 FROM generate_series(1, 20000) g;")
        ft = "DJVN_backup_2026-09-28_0600.sql"
        variant("src_t", big, ft)
        size = int(sh(["docker", "exec", cname, "stat", "-c", "%s", "/backups/" + ft]).stdout.strip() or 0)
        r = sh(["docker", "exec", cname, "truncate", "-s", str(size // 2), "/backups/" + ft])
        check("cat file backup con %d/%d byte" % (size // 2, size), r.returncode == 0 and size > 100000)
        rc = run()
        m = em()
        check("file cat giua chung -> ma 1 (%s)" % rc, rc == 1)
        check("file cat -> last_run loi (%s)" % str(m["sources"]["DJVN"].get("last_error"))[:200],
              m["last_run"]["sources"].get("DJVN") == "loi")
        check("file cat -> ban cu nguyen (oid + so dong)", oids() == base_oids and view_counts() == base_view)
        check("file cat -> khong bang dung do %s" % leftovers(), leftovers() == [])
        check("file cat -> --check DAT tren ban cu %s" % errs(), errs() == [])

        # ---- 6. thang 0 dong sau loc: 09 (mo) chi con FAC02, 06 (dong) bi xoa het
        fe = "DJVN_backup_2026-09-28_0700.sql"
        variant("src_e", "UPDATE public.t_equipment_raw_data SET i_factory_code = 'FAC02' WHERE interface_date LIKE "
                "'2026-09%'; DELETE FROM public.t_equipment_raw_data WHERE interface_date LIKE '2026-06%';", fe)
        check("thang 0 dong sau loc -> nap 0", run() == 0)
        m = em()["sources"]["DJVN"]
        check("thang 0 dong -> cua so chi 07, 08 (%s), DROP 06 + 09 (%s)" % (m.get("window"), m.get("dropped")),
              m.get("window") == ["2026-07", "2026-08"] and m.get("dropped") == ["2026-06", "2026-09"])
        check("thang 0 dong -> view chi 07/08 (%s)" % view_counts(), view_counts() == ["2026-07|1", "2026-08|1"])
        check("thang 0 dong -> --check DAT %s" % errs(), errs() == [])
        check("thang 0 dong -> chay lai = da_co", run() == 0 and em()["last_run"]["sources"]["DJVN"] == "da_co")
        manifest(F1)
        check("quay lai F1 --force -> 0", run("--force") == 0)
        base_oids, base_view = oids(), view_counts()

        # ---- 7. swap bi chan khoa -> HONG, ban cu nguyen
        def hold():
            app = "sun_test_giu_" + secrets.token_hex(3)
            p = subprocess.Popen(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d",
                                  "dbname=sun_core application_name=%s" % app, "-X", "-q"],
                                 stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            p.stdin.write(b"BEGIN; LOCK TABLE eq_djvn.thong_so IN ACCESS SHARE MODE; SELECT pg_sleep(300);\n")
            p.stdin.flush()
            holders.append((p, app))
            for _ in range(100):
                if psql("SELECT count(*) FROM pg_locks l JOIN pg_stat_activity a ON a.pid = l.pid WHERE "
                        "a.application_name = %s AND l.granted AND l.relation = 'eq_djvn.thong_so'::regclass"
                        % lr._lit(app)) == ["1"]:
                    return app
                time.sleep(0.2)
            check("khong giu duoc khoa thu", False)
            return app

        def release(app):
            psql("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE application_name = %s" % lr._lit(app))

        def start_load(lock_to):
            """load_eq trong tien trinh rieng; GIU khoa bang cha chi SAU khi prepare() xong (co _nap_raw) -> chan dung
            buoc swap (DETACH can ACCESS EXCLUSIVE), khong chan prepare (ALTER bang cha)."""
            q = subprocess.Popen([sys.executable, "-m", "app.dw.load_eq", "--dest", tmp, "--source", "DJVN"],
                                 cwd=BACKEND, env=dict(os.environ, DW_BUILD_LOCK_TIMEOUT=lock_to),
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            for _ in range(600):
                if psql("SELECT to_regclass('eq_djvn._nap_raw') IS NOT NULL") == ["t"] or q.poll() is not None:
                    break
                time.sleep(0.05)
            return q, hold()

        def waiting_detach(q):
            for _ in range(600):
                if psql("SELECT count(*) FROM pg_stat_activity WHERE application_name LIKE 'sun_load_eq_%' AND "
                        "wait_event_type = 'Lock' AND query ILIKE '%DETACH PARTITION%'") != ["0"]:
                    return True
                if q.poll() is not None:
                    return False
                time.sleep(0.1)
            return False

        fs = "DJVN_backup_2026-09-28_0800.sql"
        variant("src_s", big + insert([row("DJVN1", "2026-09-15", "2026-09-15 02:00:00", "42")]), fs)
        q, app = start_load("5s")
        saw = waiting_detach(q)
        try:
            out7 = q.communicate(timeout=600)[0]
        finally:
            release(app)
        m = em()
        check("swap bi chan: load_eq da toi DETACH va cho khoa", saw)
        check("swap bi chan khoa -> ma 1 (%s)" % q.returncode, q.returncode == 1)
        check("swap bi chan -> loi o buoc doi ban (%s)" % str(m["sources"]["DJVN"].get("last_error"))[:200],
              "doi ban" in str(m["sources"]["DJVN"].get("last_error")) and m["last_run"]["sources"]["DJVN"] == "loi")
        check("swap bi chan -> ban cu nguyen (oid + so dong)", oids() == base_oids and view_counts() == base_view)
        check("swap bi chan -> khong bang dung do %s" % leftovers(), leftovers() == [])
        check("swap bi chan -> --check DAT %s" % errs(), errs() == [])

        # ---- 8. SIGKILL load_eq trong luc swap cho khoa
        q, app = start_load("120s")
        waiting = waiting_detach(q)
        check("load_eq da toi swap va dang cho khoa", waiting)
        q.send_signal(signal.SIGKILL)
        q.communicate()
        release(app)
        for _ in range(100):
            if psql("SELECT count(*) FROM pg_stat_activity WHERE application_name LIKE 'sun_load_eq_%'") == ["0"]:
                break
            time.sleep(0.2)
        after = oids()
        names = [x.split("|")[0] for x in after]
        cnt = view_counts()
        consistent = ((after == base_oids and cnt == base_view) or
                      (names == ["p_2026_06", "p_2026_07", "p_2026_08", "p_2026_09"] and "2026-09|%s" % (
                          int(dict(x.split("|") for x in base_view)["2026-09"]) + 20001) in cnt))
        print("GHI NHAN: sau SIGKILL giua swap: %s" % ("ban CU" if after == base_oids else "ban MOI" if consistent
                                                     else "LECH %s %s" % (after, cnt)))
        check("SIGKILL giua swap -> kho khong nua voi (%s, %s)" % (after, cnt), consistent)
        # khoa load_raw.lock mo coi (python bi giet) -> lui mtime qua han mo coi thay vi xoa file
        lock = os.path.join(tmp, lr.LOCK_NAME)
        check("SIGKILL -> khoa con lai (mo coi)", os.path.exists(lock))
        if os.path.exists(lock):
            old = time.time() - lr.LOCK_STALE_SECS - 60
            os.utime(lock, (old, old))
        check("sau SIGKILL -> lan sau nap 0", run() == 0)
        check("sau SIGKILL -> khong bang dung do %s" % leftovers(), leftovers() == [])
        check("sau SIGKILL -> --check DAT %s" % errs(), errs() == [])

        # ---- 9. hai load_eq cung luc
        tok = lr.acquire_lock(tmp)
        before = em().get("last_run")
        try:
            rc = run("--force")
        finally:
            lr.release_lock(tmp, tok)
        check("khoa dang bi giu -> ma 1", rc == 1)
        check("khoa dang bi giu -> khong ghi de last_run", em().get("last_run") == before)
        ps = [subprocess.Popen([sys.executable, "-m", "app.dw.load_eq", "--dest", tmp, "--source", "DJVN", "--force"],
                               cwd=BACKEND, env=dict(os.environ), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True) for _ in range(2)]
        outs = [q.communicate(timeout=600)[0] for q in ps]
        rcs = sorted(q.returncode for q in ps)
        check("hai load_eq cung luc -> mot 0, mot 1 (%s)" % rcs, rcs == [0, 1])
        check("ben thua bao KHONG CHAY", any("KHONG CHAY" in o for o in outs))
        check("hai load_eq -> --check DAT %s" % errs(), errs() == [])

        # ---- 10. ranh gioi nam
        fy = "DJVN_backup_2027-01-02_2230.sql"
        variant("src_y", insert([row("DJVN1", "2026-12-31", "2026-12-31 16:59:59", "1"),
                                 row("DJVN1", "2027-01-01", "2026-12-31 17:00:00", "2")]), fy)
        check("ranh gioi nam -> nap 0", run() == 0)
        tg = psql("SELECT ngay_vn::text || '|' || thoi_gian_vn::text FROM eq_djvn.thong_so WHERE ngay_vn >= "
                  "'2026-12-01' ORDER BY 1")
        check("31/12 16:59:59 UTC -> 31/12 23:59:59 VN; 17:00 UTC -> 01/01 00:00 VN (%s)" % tg,
              tg == ["2026-12-31|2026-12-31 23:59:59", "2027-01-01|2027-01-01 00:00:00"])
        check("ranh gioi nam -> phan vung p_2026_12 + p_2027_01", {"p_2026_12", "p_2027_01"} <=
              {x.split("|")[0] for x in oids()})
        check("ranh gioi nam -> --check DAT %s" % errs(), errs() == [])
    finally:
        for p, _ in holders:
            if p.poll() is None:
                p.kill()
                p.wait()
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)
restore_env(_SAVED)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
