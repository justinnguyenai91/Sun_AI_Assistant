# -*- coding: utf-8 -*-
"""Kiem thu dung mes_core (B03a), phan --check / KHOA / HET GIO / LOI GIUA CHUNG: --check bat lech so dong, cot cam,
kieu cot, khoa NULL, process mo coi / lap; phien doc giu khoa (lock_timeout), application_name, --check khi mes_core
bi khoa, DW_BUILD_TIMEOUT giet phien dung, khoa load_raw, mat bang raw -> ROLLBACK.

Tach tu test_build_core.py (B20d, ca giu nguyen) — bo do mat 1.139-1.159 s (~77% tran 25 phut) khi tang 1 chay song
song, vuot quy tac 15 phut. Phan thuan, dung hai nha may + so tung cot, dung lai giong het, dot bien nhat ky / bao tri
/ kiem nhap kho o test_build_core.py. Nen docker (container, seed, insert co canh gac, snapshot) o _core_base.py.

Chay:  python tests/test_build_core_khoa.py      (tu thu muc Backend). Khong goi Groq / MES.
Tao container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa qua dung
bien do. Khong dung toi sun_dw, sun_postgres hay _data.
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
import threading
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _core_base import (HOLD_SECS, IMAGE, NO_HANG_SECS, insert, load_fixture, schemas, seed, sh,  # noqa: E402
                        snapshot, start_container)
from _fact_base import ENV_KEYS, docker_ok, late_exec, logs_of, restore_env, wait_mark  # noqa: E402

logging.basicConfig(level=logging.WARNING, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def pure_kill():
    """B20e, khong can docker: kill_build giet LAP toi khi mot vong dem 0 phien, co tran thoi gian, LoadError thoat."""
    real_psql, real_wait = lr.psql, bc.KILL_WAIT_SECS
    real_to, real_prefix = bc.KILL_CLIENT_TIMEOUT, lr._exec_prefix
    calls = []
    tos = []

    def fake(seq):
        # Tra lan luot tung phan tu, phan tu cuoi lap mai
        def f(sql, db="postgres", timeout=None):
            calls.append((sql, db))
            tos.append(timeout)
            v = seq.pop(0) if len(seq) > 1 else seq[0]
            if isinstance(v, Exception):
                raise v
            return v
        return f

    try:
        lr.psql = fake([["1"], ["1"], ["0"]])
        bc.kill_build("sun_build_core_abc", "raw_x")
        check("giet lap: 1, 1, 0 phien -> hoi dung 3 lan (%d)" % len(calls), len(calls) == 3)
        check("giet lap: moi lan pg_terminate_backend dung application_name, dung DB %s" % calls[:1],
              all("pg_terminate_backend" in q and "'sun_build_core_abc'" in q and d == "raw_x" for q, d in calls))
        del calls[:]
        bc.KILL_WAIT_SECS = 1
        lr.psql = fake([["1"]])
        t0 = time.time()
        _, lg = logs_of(lambda: bc.kill_build("sun_build_core_abc", "raw_x"))
        dt = time.time() - t0
        check("giet lap: phien khong chiu chet -> dung sau tran (%.1f s, %d lan)" % (dt, len(calls)),
              0.9 <= dt < 3 and len(calls) >= 2)
        check("giet lap: het tran -> log.error con phien %s" % lg, any("van con phien" in x for x in lg))
        del calls[:]
        lr.psql = fake([lr.LoadError("khong noi duoc")])
        t0 = time.time()
        _, lg = logs_of(lambda: bc.kill_build("sun_build_core_abc", "raw_x"))
        check("giet lap: LoadError -> thoat ngay, mot lan hoi, co log (%d lan, %.1f s)" % (len(calls), time.time() - t0),
              len(calls) == 1 and time.time() - t0 < 0.5 and any("khong giet duoc" in x for x in lg))
        # B05t: moi lan hoi deu co han client rieng (khong phai None = cho vo han)
        check("giet lap: moi lan hoi truyen timeout=KILL_CLIENT_TIMEOUT (%s)" % sorted(set(tos), key=str),
              tos and all(x == bc.KILL_CLIENT_TIMEOUT for x in tos))
        check("KILL_CLIENT_TIMEOUT < CHECK_CLIENT_TIMEOUT (%s < %s)" % (bc.KILL_CLIENT_TIMEOUT, bc.CHECK_CLIENT_TIMEOUT),
              0 < bc.KILL_CLIENT_TIMEOUT < bc.CHECK_CLIENT_TIMEOUT)
        # Gia lap `docker exec psql` treo that qua lr.psql/_run that: tien to lenh la python ngu 30 s (doi so psql
        # phia sau bi bo qua). Khong han thi kill_build treo 30 s; co han 1 s -> LoadError, log, thoat.
        lr.psql = real_psql
        lr._exec_prefix = lambda: [sys.executable, "-c", "import time; time.sleep(30)"]
        bc.KILL_CLIENT_TIMEOUT = 1
        t0 = time.time()
        _, lg = logs_of(lambda: bc.kill_build("sun_build_core_abc", "raw_x"))
        dt = time.time() - t0
        check("giet lap: psql treo -> dung sau han client (%.1f s), log 'khong giet duoc' %s" % (dt, lg),
              dt < 10 and any("khong giet duoc" in x and "han phia client" in x for x in lg))
    finally:
        lr.psql, bc.KILL_WAIT_SECS = real_psql, real_wait
        bc.KILL_CLIENT_TIMEOUT, lr._exec_prefix = real_to, real_prefix
    # Hai khoi han cuoi: cung moc, khac nhan (de biet phien dung o dau)
    first, last = bc.deadline_guards(100)
    # Moc: toan bo chuoi so trong to_timestamp(...), neo dau (sau '(') va cuoi (truoc ')') —
    # chuoi so dai hon khong the khop tien to nhu cach cat [:14] cu (vd 100.0 vs 100.05).
    _moc = lambda s: (m.group(1) if (m := re.search(r"to_timestamp\((\d+(?:\.\d+)?)\)", s)) else None)
    check("deadline_guards: hai nhan khac nhau, cung moc day du",
          bc.GUARD_FIRST in first and bc.GUARD_LAST in last and _moc(first) is not None
          and _moc(first) == _moc(last))


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_bckhoa_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_container(cname, check):
            return
        dbs = {"TMS": "raw_tms_20260918", "DJVN": "raw_djvn_20260918"}
        for src, db in dbs.items():
            lr.psql("CREATE DATABASE %s" % db)
            load_fixture(cname, db, check)
            seed(db, lr.LIVE[src])
        # Diem xuat phat giong test_build_core.py sau "dung lan 2": hai nha may da dung sach. Khong them ca kiem o
        # day (ca nay da co ben kia); ca duoi hong neu lan dung nay hong
        bc.main(["--dest", tmp])

        # --check bat: lech so dong, cot cam
        tms = dbs["TMS"]
        insert(tms, "t_partner_code", "FAC01", i_partner_code_id=62, i_code="PT62", i_national_name="c",
               i_english_name="c", i_type="x", i_trade_type="x", i_state="RUNNING")
        check("--check bat lech so dong", bc.main(["--check", "--source", "TMS"]) == 1)
        check("--check DJVN khong anh huong", bc.main(["--check", "--source", "DJVN"]) == 0)
        lr.psql("DELETE FROM public.t_partner_code WHERE i_partner_code_id=62", tms)
        lr.psql("ALTER TABLE mes_core.dim_partner ADD COLUMN i_phone text", tms)
        errs = bc.check_db(tms, "FAC01")
        check("--check bat cot cam %s" % errs, any("i_phone" in e for e in errs))
        check("dung lai xoa cot la", bc.main(["--dest", tmp, "--source", "TMS"]) == 0 and bc.check_db(tms, "FAC01") == [])

        # --check bat fact: kieu cot lech, mat dong, khoa noi NULL
        lr.psql("ALTER TABLE mes_core.fact_production_scan ALTER COLUMN qty TYPE text", tms)
        lr.psql("ALTER TABLE mes_core.fact_production_order ALTER COLUMN plan_date TYPE text", tms)
        errs = bc.check_db(tms, "FAC01")
        check("--check bat kieu qty/plan_date %s" % errs,
              any("fact_production_scan.qty kieu text" in e for e in errs)
              and any("fact_production_order.plan_date kieu text" in e for e in errs))
        check("kieu lech -> main --check 1", bc.main(["--check", "--source", "TMS"]) == 1)
        lr.psql("ALTER TABLE mes_core.fact_production_scan DROP COLUMN scan_time", tms)
        check("--check bat mat cot scan_time", any("scan_time kieu <khong co cot>" in e for e in bc.check_db(tms, "FAC01")))
        bc.main(["--dest", tmp, "--source", "TMS"])
        lr.psql("DELETE FROM mes_core.fact_production_scan WHERE scan_id=1000", tms)
        errs = bc.check_db(tms, "FAC01")
        check("--check bat scan mat dong %s" % errs, any("fact_production_scan 3 dong" in e for e in errs))
        lr.psql("DELETE FROM mes_core.fact_production_order WHERE po_id=501", tms)
        check("--check bat PO mat dong", any("fact_production_order 1 dong" in e for e in bc.check_db(tms, "FAC01")))
        # Scan tai workstation khong co trong danh muc: dong van vao (LEFT JOIN) nhung khoa NULL -> SAI
        insert(tms, "t_production_scan", "FAC01", i_scan_id=1009, i_prod_order_id=500, workstation_id=999,
               final_yn="Y", i_state="RUNNING", i_scan_date="2026-09-17", i_serial_qty=1)
        check("scan workstation la -> dung 0", bc.main(["--dest", tmp, "--source", "TMS"]) == 0)
        errs = bc.check_db(tms, "FAC01")
        check("--check bat khoa NULL %s" % errs, any("line_code NULL 1" in e for e in errs)
              and any("workstation_code NULL 1" in e for e in errs))
        lr.psql("DELETE FROM public.t_production_scan WHERE i_scan_id=1009", tms)
        check("don fact dung lai sach", bc.main(["--dest", tmp, "--source", "TMS"]) == 0
              and bc.check_db(tms, "FAC01") == [])

        # Process mo coi (line khong ton tai): khong vao dim_org, --check van dat nhung dem ra so bi loai
        insert(tms, "t_md_process", "FAC01", process_id=13, line_id=99, i_code="P9", name="mo coi", i_state="DELETED")
        check("process mo coi -> dung 0", bc.main(["--dest", tmp, "--source", "TMS"]) == 0)
        st = {}
        check("process mo coi -> check dat", bc.check_db(tms, "FAC01", st) == [])
        check("process mo coi duoc dem %s" % st, st.get("orphan_process") == 1)
        # Process trung (id, factory) khong workstation -> dong lap -> --check bat
        insert(tms, "t_md_process", "FAC01", process_id=11, line_id=1, i_code="P2", name="lap", i_state="RUNNING")
        bc.main(["--dest", tmp, "--source", "TMS"])
        errs = bc.check_db(tms, "FAC01")
        check("process lap -> --check bat nhan dong %s" % errs, any("nhan dong" in e for e in errs))
        lr.psql("DELETE FROM public.t_md_process WHERE process_id=13 OR (process_id=11 AND name='lap')", tms)
        check("don xong dung lai sach", bc.main(["--dest", tmp, "--source", "TMS"]) == 0
              and bc.check_db(tms, "FAC01") == [])

        # Phien doc giu khoa mes_core lau hon lock_timeout -> build loi ro rang, ban cu nguyen, doc duoc
        # B20c: moi phien giu khoa co mot so giay rieng (HOLD_SECS + k) de nhan dien / giet dung no
        def hold_reader(secs):
            p = subprocess.Popen(["docker", "exec", cname, "psql", "-U", "sun_dw", "-d", tms, "-X", "-q", "-c",
                                  "BEGIN; SELECT count(*) FROM mes_core.dim_org; SELECT pg_sleep(%d); COMMIT;" % secs],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
            # Cho toi khi phien DANG ngu (wait_event PgSleep = da qua SELECT dim_org, dang giu khoa) chu khong chi
            # "da thay cau lenh": may ban thi docker exec mat vai giay moi ket noi, 10 s cu khong du
            end = time.time() + 60
            while True:
                if lr.psql("SELECT count(*) FROM pg_stat_activity WHERE query LIKE '%%pg_sleep(%d)%%' "
                           "AND wait_event = 'PgSleep' AND pid <> pg_backend_pid()" % secs, tms) != ["0"]:
                    break
                if time.time() >= end:
                    # B20d: truoc day het vong cho van tra ve im lang -> ca phia sau (lock_timeout, DW_BUILD_TIMEOUT)
                    # chay KHONG co phien giu khoa va hong o cho khac, kho doan nguyen nhan. Bao ngay tai day.
                    check("hold_reader(%d): 60 s khong thay phien giu khoa dang PgSleep" % secs, False)
                    break
                time.sleep(0.25)
            return p

        def release(p, secs):
            lr.psql("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE query LIKE '%%pg_sleep(%d)%%' "
                    "AND pid <> pg_backend_pid()" % secs, tms)
            p.wait(60)

        def build_sessions_gone(secs=60):
            # pg_terminate_backend chi gui tin hieu; may ban thi phien thoat cham hon 1 s -> hoi lai toi `secs`
            end = time.time() + secs
            while True:
                n_left = lr.psql("SELECT count(*) FROM pg_stat_activity WHERE application_name LIKE "
                                 "'sun_build_core_%'", tms)
                if n_left == ["0"] or time.time() >= end:
                    return n_left == ["0"]
                time.sleep(0.25)

        env_bt = {k: os.environ.get(k) for k in ("DW_BUILD_LOCK_TIMEOUT", "DW_BUILD_TIMEOUT")}
        try:
            before = snapshot(tms)
            lr.psql("DELETE FROM public.t_loss_cause WHERE loss_cause_id=91", tms)  # thay doi de biet co dung lai
            os.environ["DW_BUILD_LOCK_TIMEOUT"] = "2s"
            # Khoa chi can o buoc swap cuoi (core_99): phien doc phai giu lau hon CA lan dung + 2 s. Truoc giu 12 s ->
            # may ban dung > 10 s, phien doc nha khoa truoc swap -> dung thanh cong -> SAI
            reader = hold_reader(HOLD_SECS)
            t0 = time.time()
            try:
                bc.build_db(tms, "FAC01")
                check("lock_timeout: phai loi khi mes_core bi giu", False)
            except bc.CoreError as e:
                check("lock_timeout: loi ro rang (%s)" % str(e)[-120:], "lock timeout" in str(e))
            dt = time.time() - t0
            check("lock_timeout: khong treo cho phien doc giu %d s (%.1fs < %d s)" % (HOLD_SECS, dt, NO_HANG_SECS),
                  dt < NO_HANG_SECS)
            release(reader, HOLD_SECS)
            check("lock_timeout: ban cu nguyen", snapshot(tms) == before and schemas(tms) == {"mes_core"})

            # application_name dat luc ket noi: phien dung mang ten sun_build_core_* ngay khi dang cho khoa
            os.environ["DW_BUILD_LOCK_TIMEOUT"] = "600s"
            reader = hold_reader(HOLD_SECS + 1)
            res = {}
            th = threading.Thread(target=lambda: res.update(rc=bc.main(["--dest", tmp, "--source", "TMS"])))
            th.start()
            seen = []
            for _ in range(240):  # toi 60 s: may ban main mat vai giay moi toi luc ket noi
                seen = lr.psql("SELECT application_name FROM pg_stat_activity "
                               "WHERE application_name LIKE 'sun_build_core_%'", tms)
                if seen:
                    break
                time.sleep(0.25)
            check("application_name thay khi dang dung %s" % seen,
                  len(seen) == 1 and re.fullmatch(r"sun_build_core_[0-9a-f]{12}", seen[0]))
            # Nha khoa chu dong sau khi da thay ten (truoc: phien doc tu het sau 6 s, co khi truoc ca luc ket noi)
            release(reader, HOLD_SECS + 1)
            th.join(300)
            check("dung xong sau khi phien doc nha khoa", res.get("rc") == 0)
            before = snapshot(tms)

            # --check khi mes_core bi khoa ACCESS EXCLUSIVE -> SAI nhanh (lock_timeout rieng), khong treo.
            # --check chay nhieu truy van truoc khi cham dim_org roi cho CHECK_LOCK_TIMEOUT (10 s): truoc do
            # "< 15 s" chi con 5 s cho may ban. Nguong NO_HANG_SECS van nho hon phien giu khoa (HOLD_SECS) va
            # CHECK_STATEMENT_TIMEOUT (120 s) -> van phan biet duoc "cho toi khi nha khoa"
            locker = subprocess.Popen(["docker", "exec", cname, "psql", "-U", "sun_dw", "-d", tms, "-X", "-q", "-c",
                                       "BEGIN; LOCK TABLE mes_core.dim_org IN ACCESS EXCLUSIVE MODE; "
                                       "SELECT pg_sleep(%d); COMMIT;" % (HOLD_SECS + 2)],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
            for _ in range(240):
                if lr.psql("SELECT count(*) FROM pg_locks l JOIN pg_class c ON c.oid = l.relation "
                           "WHERE c.relname = 'dim_org' AND l.mode = 'AccessExclusiveLock' AND l.granted", tms) != ["0"]:
                    break
                time.sleep(0.25)
            t0 = time.time()
            rc = bc.main(["--check", "--source", "TMS"])
            dt = time.time() - t0
            check("--check khi mes_core bi khoa -> 1 (rc=%s)" % rc, rc == 1)
            check("--check khi mes_core bi khoa khong treo (%.1fs < %d s)" % (dt, NO_HANG_SECS), dt < NO_HANG_SECS)
            release(locker, HOLD_SECS + 2)

            # Tong thoi gian qua DW_BUILD_TIMEOUT (lock_timeout dai) -> loi, phien bi giet, khong COMMIT muon
            os.environ["DW_BUILD_LOCK_TIMEOUT"] = "600s"
            os.environ["DW_BUILD_TIMEOUT"] = "3"
            reader = hold_reader(HOLD_SECS + 3)
            t0 = time.time()
            try:
                bc.build_db(tms, "FAC01")
                check("DW_BUILD_TIMEOUT: phai loi", False)
            except bc.CoreError as e:
                check("DW_BUILD_TIMEOUT: loi ro rang (%s)" % e, "DW_BUILD_TIMEOUT" in str(e))
            dt = time.time() - t0
            # 3 s + mot lan `docker exec psql` giet phien; khong co DW_BUILD_TIMEOUT thi cho 600 s (lock_timeout)
            check("DW_BUILD_TIMEOUT: khong treo (%.1fs < %d s)" % (dt, NO_HANG_SECS), dt < NO_HANG_SECS)
            # Hoi phien dung TRUOC khi nha khoa: con song ma nha khoa thi no COMMIT muon ngay
            check("DW_BUILD_TIMEOUT: phien dung da bi giet", build_sessions_gone())
            release(reader, HOLD_SECS + 3)
            check("DW_BUILD_TIMEOUT: ban cu nguyen, khong COMMIT muon",
                  snapshot(tms) == before and schemas(tms) == {"mes_core"})
            reader = hold_reader(HOLD_SECS + 4)
            check("DW_BUILD_TIMEOUT: main -> 1", bc.main(["--dest", tmp, "--source", "TMS"]) == 1)
            build_sessions_gone()
            release(reader, HOLD_SECS + 4)

            # B20d: ca tren KHONG bat duoc dot bien bo pg_terminate_backend trong _psql_script: statement_timeout phia
            # may chu = DW_BUILD_TIMEOUT nen cau lenh dang cho khoa tu bi huy cung luc client het gio -> khong COMMIT
            # muon du khong ai giet. O day kich ban gom nhieu cau lenh NGAN hon statement_timeout (pg_sleep 1 s, khong
            # in dong nao) -> may chu khong bao gio tu huy; chi pg_terminate_backend moi dung duoc phien truoc khi no
            # chay het va COMMIT. Bo raw doi (xoa doi tac 61) de COMMIT muon, neu co, lam mes_core khac ban cu.
            # B20e: DW_BUILD_TIMEOUT 15 s chu khong 3 s: may ban (tang 1 ~25 bo song song) mot `docker exec psql` mat
            # > 3 s moi ket noi -> het gio truoc khi phien dung kip ton tai, ca "phien bi giet" dat vi ly do sai (khong co
            # phien nao de giet). 15 s van << n_sleep nen phien chi dung duoc nho pg_terminate_backend.
            n_sleep = 120
            os.environ["DW_BUILD_LOCK_TIMEOUT"] = "600s"
            os.environ["DW_BUILD_TIMEOUT"] = "15"
            lr.psql("DELETE FROM public.t_partner_code WHERE i_partner_code_id=61", tms)
            before = snapshot(tms)
            real_load = bc.load_sql
            bc.load_sql = lambda *a, **kw: "DO $$BEGIN PERFORM pg_sleep(1); END$$;\n" * n_sleep + real_load(*a, **kw)
            t0 = time.time()
            try:
                bc.build_db(tms, "FAC01")
                check("DW_BUILD_TIMEOUT giua cau lenh: phai loi", False)
            except bc.CoreError as e:
                check("DW_BUILD_TIMEOUT giua cau lenh: loi ro rang (%s)" % e, "DW_BUILD_TIMEOUT" in str(e))
            finally:
                bc.load_sql = real_load
            dt = time.time() - t0
            check("DW_BUILD_TIMEOUT giua cau lenh: khong treo (%.1fs < %d s)" % (dt, NO_HANG_SECS), dt < NO_HANG_SECS)
            # 30 s << n_sleep: phien con song toi luc nay chi vi khong ai giet (moi cau lenh < statement_timeout)
            check("DW_BUILD_TIMEOUT giua cau lenh: phien dung da bi giet (khong tu het vi statement_timeout)",
                  build_sessions_gone(30))
            # Ca tren SAI thi phien con chay -> giet o day de no khong COMMIT muon lam hong cac ca sau
            lr.psql("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE application_name LIKE "
                    "'sun_build_core_%'", tms)
            build_sessions_gone()
            check("DW_BUILD_TIMEOUT giua cau lenh: ban cu nguyen, khong COMMIT muon",
                  snapshot(tms) == before and schemas(tms) == {"mes_core"})
            insert(tms, "t_partner_code", "FAC01", i_partner_code_id=61, i_code="PT61", i_national_name="Cong ty B",
                   i_english_name="B Co", i_type="D028002", i_trade_type="D029002", i_state="DELETED")

            # B20e: phien KET NOI MUON. Giet `docker exec` phia client khong dung psql trong container; neu psql do
            # ket noi SAU lan pg_terminate_backend (docker exec cham khi may ban) thi ban cu chi giet mot lan, khong
            # thay ai, bao loi — roi phien muon chay het kich ban va COMMIT. Tai hien bang late_exec: CHI lenh dung
            # (argv co application_name=sun_build_core_) doc het kich ban roi ngu late_secs moi chay psql; ma thoat +
            # stderr ghi ra file de biet chac phien muon da chay xong (khong thi ca nay vo nghia).
            late_secs = 10
            mark = "/tmp/sun_late_" + secrets.token_hex(4)
            pg_exec = os.environ["DW_PG_EXEC"]
            os.environ["DW_BUILD_TIMEOUT"] = "3"
            lr.psql("DELETE FROM public.t_partner_code WHERE i_partner_code_id=61", tms)
            before = snapshot(tms)
            os.environ["DW_PG_EXEC"] = late_exec(pg_exec, mark, late_secs, "*application_name=sun_build_core_*")
            try:
                try:
                    bc.build_db(tms, "FAC01")
                    check("ket noi muon: phai loi", False)
                except bc.CoreError as e:
                    check("ket noi muon: loi ro rang (%s)" % e, "DW_BUILD_TIMEOUT" in str(e))
            finally:
                os.environ["DW_PG_EXEC"] = pg_exec
            late_rc, late_err = wait_mark(cname, mark, late_secs + 120)
            tail = " / ".join(late_err.strip().splitlines()[-2:])[-240:]
            check("ket noi muon: psql muon da thuc su chay (rc=%s)" % late_rc, late_rc is not None)
            check("ket noi muon: psql muon khong COMMIT duoc (rc=%s, %s)" % (late_rc, tail), late_rc not in (None, "0"))
            # Dung o khoi han cuoi DAU kich ban (chua lay khoa nao), khong phai chay het roi moi vap khoi truoc COMMIT
            check("ket noi muon: dung o khoi han cuoi dau kich ban (%s)" % tail,
                  "qua han DW_BUILD_TIMEOUT" in late_err and bc.GUARD_FIRST in late_err
                  and bc.GUARD_LAST not in late_err)
            build_sessions_gone()
            check("ket noi muon: ban cu nguyen, khong COMMIT muon",
                  snapshot(tms) == before and schemas(tms) == {"mes_core"})

            # B20e: khoi han cuoi TRUOC COMMIT. Phien ket noi kip (truoc han) nhung song qua lan giet — o day
            # kill_build tat han — va chay qua han bang nhieu cau lenh ngan (moi cau < statement_timeout): toi COMMIT
            # phai vap khoi cuoi, ROLLBACK. DW_BUILD_TIMEOUT 15 s (han trong kich ban 13 s) de phien chac chan ket noi
            # truoc han ca khi may ban, khong bi khoi DAU chan thay (ca nay khi do se dat vi ly do sai).
            mark = "/tmp/sun_tail_" + secrets.token_hex(4)
            n_sleep = 25
            os.environ["DW_BUILD_TIMEOUT"] = "15"
            real_load, real_kill = bc.load_sql, bc.kill_build
            bc.load_sql = lambda *a, **kw: "DO $$BEGIN PERFORM pg_sleep(1); END$$;\n" * n_sleep + real_load(*a, **kw)
            bc.kill_build = lambda app, db: None
            os.environ["DW_PG_EXEC"] = late_exec(pg_exec, mark, 0, "*application_name=sun_build_core_*")
            try:
                try:
                    bc.build_db(tms, "FAC01")
                    check("truoc COMMIT: phai loi", False)
                except bc.CoreError as e:
                    check("truoc COMMIT: loi ro rang (%s)" % e, "DW_BUILD_TIMEOUT" in str(e))
            finally:
                os.environ["DW_PG_EXEC"] = pg_exec
                bc.load_sql, bc.kill_build = real_load, real_kill
            tail_rc, tail_err = wait_mark(cname, mark, n_sleep + 120)
            tail = " / ".join(tail_err.strip().splitlines()[-2:])[-240:]
            check("truoc COMMIT: psql da chay xong, rc != 0 (rc=%s, %s)" % (tail_rc, tail), tail_rc not in (None, "0"))
            check("truoc COMMIT: vap khoi han cuoi truoc COMMIT (%s)" % tail,
                  "qua han DW_BUILD_TIMEOUT" in tail_err and bc.GUARD_LAST in tail_err)
            build_sessions_gone()
            check("truoc COMMIT: ban cu nguyen, khong COMMIT muon",
                  snapshot(tms) == before and schemas(tms) == {"mes_core"})
            insert(tms, "t_partner_code", "FAC01", i_partner_code_id=61, i_code="PT61", i_national_name="Cong ty B",
                   i_english_name="B Co", i_type="D028002", i_trade_type="D029002", i_state="DELETED")
        finally:
            restore_env(env_bt)
        check("sau timeout dung lai binh thuong", bc.main(["--dest", tmp, "--source", "TMS"]) == 0
              and lr.psql("SELECT count(*) FROM mes_core.dim_loss_cause", tms) == ["1"])

        # Khoa load_raw dang bi giu -> thoat 1, mes_core khong doi
        tok = lr.acquire_lock(tmp)
        lr.psql("DELETE FROM public.t_loss_cause WHERE loss_cause_id=90", tms)
        check("khoa bi giu -> 1", bc.main(["--dest", tmp, "--source", "TMS"]) == 1)
        check("khoa bi giu -> khong dung lai", lr.psql("SELECT count(*) FROM mes_core.dim_loss_cause", tms) == ["1"])
        lr.release_lock(tmp, tok)

        # Loi giua chung (mat bang raw) -> ROLLBACK: mes_core cu doc duoc, khong con mes_core_new
        before = snapshot(tms)
        lr.psql("DROP TABLE public.t_md_loss_master", tms)
        check("mat bang raw -> 1", bc.main(["--dest", tmp, "--source", "TMS"]) == 1)
        check("sau loi chi con mes_core %s" % schemas(tms), schemas(tms) == {"mes_core"})
        check("sau loi ban cu nguyen", snapshot(tms) == before)
        check("sau loi van du %d bang" % len(bc.ALL_TABLES),
              len(lr.psql("SELECT table_name FROM information_schema.tables WHERE table_schema='mes_core'", tms))
              == len(bc.ALL_TABLES) == 38)  # B10b-0c: + fact_serial_verification (31 -> 32); B10b-1a: + kg_tt_node, kg_tt_edge (-> 34); LEAD-44: + fact_scan_all_process (-> 35); KHOAN-412 / KHOAN-76: + fact_shift_workforce, fact_serial_lot, fact_serial_defect (-> 38)
        check("DJVN van dung duoc khi TMS hong", bc.main(["--dest", tmp, "--source", "DJVN"]) == 0)
        check("main ca hai: TMS hong -> 1", bc.main(["--dest", tmp]) == 1)
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


_ENV0 = {k: os.environ.get(k) for k in ENV_KEYS}
pure_kill()
if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)

restore_env(_ENV0)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
