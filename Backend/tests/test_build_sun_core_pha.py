# -*- coding: utf-8 -*-
"""B03g — DB sun_core gop hai nha may, cac ca pha --check: sua tay sun_core (factory, view, so dong, cot cam, schema /
bang / view / ham la, security_invoker, quyen PUBLIC / ghi / thieu SELECT / cap DB) -> --check SAI, sua / dung lai
thi DAT.

B20e: tach tu test_build_sun_core.py (ca giu nguyen) — bo cu 735 s (~64% tran), vuot quy tac 15 phut. Diem xuat
phat nhu bo cu ngay truoc ca pha: hai DB raw da dung mes_core (_sun_core_base.start) + mot lan dung sun_core. Cac khoi
truoc ca pha o bo kia chi sua raw roi dung lai / tra lai (GRANT la, bang thieu, cot lech, view la) -> khong can lap.

Container tam sun_test_<ngau nhien> (qua _fact_base.start_db), thu muc mkdtemp. Khong dung sun_dw.
Chay:  python tests/test_build_sun_core_pha.py   (tu thu muc Backend). Khong goi Groq / MES.
"""
import io
import logging
import os
import secrets
import shutil
import sys
import tempfile

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import build_sun_core as bsc  # noqa: E402
from app.dw import load_eq as le  # noqa: E402
from _fact_base import DB, IMAGE, docker_ok, restore_env, sh  # noqa: E402
from _sun_core_base import SAVED_KEYS, Hoi, start  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_sun_core_pha_")
    saved = {k: os.environ.get(k) for k in SAVED_KEYS}
    try:
        if start(cname, tmp, check) is None:
            return
        H = Hoi(cname, tmp)
        core, reader, run, chk, errs = H.core, H.reader, H.run, H.chk, H.errs
        # Diem xuat phat cua khoi pha o bo cu: sun_core da dung. Khong them ca (ca dung lan 1 o bo kia); lan dung
        # hong thi bao ngay thay vi de moi ca pha hong kho doan
        rc = run()
        if rc != 0:
            check("dung sun_core truoc khoi pha -> 0 (rc=%s)" % rc, False)

        # ---- --check bat sai lech
        # full: them `--check` qua main (ma thoat 1) — moi lan la mot lan kiem day du nen chi o vai ca dai dien
        def pha(name, bad_sql, want, fix=None, leak=None, full=False):
            core(bad_sql)
            if leak:
                rc, out, err = reader(leak)
                check("%s: (chung minh) sun_reader doc duoc %r %r" % (name, out, err), rc == 0)
            e = errs()
            check("%s -> --check bao %r: %s" % (name, want, e), any(want in x for x in e))
            if full:
                check("%s -> --check SAI" % name, chk() == 1)
            if fix:
                core(fix)
            else:
                check("%s -> dung lai 0" % name, run() == 0)
            e = errs()
            check("%s -> sua xong DAT %s" % (name, e), e == [])

        pha("factory khac hang so trong core_djvn", "UPDATE core_djvn.dim_org SET factory = 'FAC01'",
            "core_djvn.dim_org co 1 dong factory khac DJVN1", full=True)
        # View tro nham nhanh (hang so hai nhanh doi cho nhau) tren bang so dong hai ben khac nhau (3 / 4)
        _sc = "".join(", " + c for c, _ in bsc.columns("core_tms")["fact_production_scan"] if c != "factory")
        pha("view ghi nham hang so", "CREATE OR REPLACE VIEW core.fact_production_scan WITH (security_invoker = true) AS "
            "SELECT 'DJVN1'::text AS factory%s FROM core_tms.fact_production_scan UNION ALL "
            "SELECT 'FAC01'::text%s FROM core_djvn.fact_production_scan" % (_sc, _sc),
            "view core.fact_production_scan theo factory", full=True)
        pha("so dong lech nguon", "DELETE FROM core_djvn.fact_production_scan WHERE scan_id = 1004",
            "so dong lech core_djvn.fact_production_scan = 3")
        pha("sun_core cu hon raw", "COMMENT ON SCHEMA core_tms IS 'raw_tms_20260101'", "sun_core da cu")
        # B03g2: cung mot cot cam them vao CA HAI ben -> compare() khong thay lech, --check sun_core phai tu quet cot
        # cam (ten so sau strip().lower(), nhu build_core); ca cot cam chung lan cot cam rieng bang
        pha("cot cam chung o ca hai ben", "ALTER TABLE core_tms.fact_defect ADD COLUMN \"I_Phone \" text; "
            "ALTER TABLE core_djvn.fact_defect ADD COLUMN \"I_Phone \" text",
            "cot cam core_tms.fact_defect.I_Phone ", full=True)
        pha("cot cam rieng bang o ca hai ben", "ALTER TABLE core_tms.fact_stock_move ADD COLUMN remark text; "
            "ALTER TABLE core_djvn.fact_stock_move ADD COLUMN remark text", "cot cam core_djvn.fact_stock_move.remark")
        pha("schema la co quyen", "CREATE SCHEMA hr; CREATE TABLE hr.t AS SELECT 'Nguyen'::text AS n; "
            "GRANT USAGE ON SCHEMA hr TO sun_reader; GRANT SELECT ON hr.t TO sun_reader", "schema la hr",
            fix="DROP SCHEMA hr CASCADE", leak="SELECT n FROM hr.t;", full=True)
        pha("schema la -> doc duoc ngoai", "CREATE SCHEMA hr; CREATE TABLE hr.t AS SELECT 'Nguyen'::text AS n; "
            "GRANT SELECT ON hr.t TO sun_reader", "doc duoc ngoai core/core_tms/core_djvn: hr.t",
            fix="DROP SCHEMA hr CASCADE")
        pha("bang la trong core_tms", "CREATE TABLE core_tms.t_la AS SELECT 1 AS a; GRANT SELECT ON core_tms.t_la TO "
            "sun_reader", "quan he la core_tms.t_la", leak="SELECT a FROM core_tms.t_la;")
        pha("view khong security_invoker", "ALTER VIEW core.dim_org SET (security_invoker = false)",
            "view core.dim_org khong security_invoker")
        pha("view mat security_invoker (RESET)", "ALTER VIEW core.fact_defect RESET (security_invoker)",
            "view core.fact_defect khong security_invoker")
        for val in ("f", "OFF", "0", "no"):
            pha("security_invoker = %s" % val, "ALTER VIEW core.dim_org SET (security_invoker = %s)" % val,
                "view core.dim_org khong security_invoker")
        # Tester B03g: Postgres luu nguyen cach viet boolean -> moi dang dung (t, tr, TRUE, yes, on, 1) phai DAT
        for val in ("t", "tr", "TRUE", "y", "yes", "on", "1"):
            core("ALTER VIEW core.dim_org SET (security_invoker = %s)" % val)
            e = errs()
            check("security_invoker = %s (dang true hop le) -> DAT %s" % (val, e), e == [])
        check("dung lai sau security_invoker viet tat -> 0", run() == 0)
        # Tester B03g: view sai NOI DUNG ma cung so dong / cung factory -> dem dong khong bat, phai so dinh nghia
        _dcols = [c for c, _ in bsc.columns("core_tms")["fact_defect"] if c != "factory"]
        _sel = ", ".join(("NULL::numeric AS qty" if c == "qty" else '"%s"' % c) for c in _dcols)
        pha("view qty = NULL (cung so dong)", "DROP VIEW core.fact_defect; CREATE VIEW core.fact_defect WITH "
            "(security_invoker = true) AS SELECT 'FAC01'::text AS factory, %s FROM core_tms.fact_defect UNION ALL "
            "SELECT 'DJVN1'::text, %s FROM core_djvn.fact_defect; GRANT SELECT ON core.fact_defect TO sun_reader"
            % (_sel, _sel), "view core.fact_defect sai dinh nghia", full=True)
        _ocols = ", ".join('"%s"' % c for c, _ in bsc.columns("core_tms")["dim_org"] if c != "factory")
        pha("view them cot 'Nguyen' AS hr", "CREATE OR REPLACE VIEW core.dim_org WITH (security_invoker = true) AS "
            "SELECT 'FAC01'::text AS factory, %s, 'Nguyen'::text AS hr FROM core_tms.dim_org UNION ALL SELECT "
            "'DJVN1'::text, %s, 'Nguyen'::text FROM core_djvn.dim_org" % (_ocols, _ocols),
            "view core.dim_org sai cot", leak="SELECT hr FROM core.dim_org LIMIT 1;")
        check("so dinh nghia view khong de lai schema core_kiem",
              core("SELECT count(*) FROM pg_namespace WHERE nspname = 'core_kiem'") == ["0"])
        pha("view thua trong core", "CREATE VIEW core.v_la WITH (security_invoker = true) AS SELECT 1 AS a; "
            "GRANT SELECT ON core.v_la TO sun_reader", "quan he la core.v_la (v)")
        pha("ham la trong core", "CREATE FUNCTION core.f() RETURNS int LANGUAGE sql AS 'SELECT 1'", "ham la core.f()")
        pha("ham SECURITY DEFINER trong core_tms", "ALTER FUNCTION core_tms.clean_text(text) SECURITY DEFINER",
            "ham core_tms.clean_text(text) la SECURITY DEFINER")
        pha("GRANT bang public cho PUBLIC", "CREATE TABLE public.hr AS SELECT 'Nguyen'::text AS n; "
            "GRANT USAGE ON SCHEMA public TO PUBLIC; GRANT SELECT ON public.hr TO PUBLIC", "public.hr",
            fix="DROP TABLE public.hr; REVOKE USAGE ON SCHEMA public FROM PUBLIC", leak="SELECT n FROM public.hr;")
        # Dung lai tu thu quyen PUBLIC tren public (bang con do nen van SAI vi quan he la, nhung khong con doc duoc)
        core("CREATE TABLE public.hr AS SELECT 'Nguyen'::text AS n; GRANT USAGE ON SCHEMA public TO PUBLIC; "
             "GRANT SELECT ON public.hr TO PUBLIC")
        check("dung lai khi public co bang cap PUBLIC -> 0", run() == 0)
        rc, out, err = reader("SELECT n FROM public.hr;")
        check("dung lai thu quyen PUBLIC tren public %r" % err, rc != 0 and "permission denied" in err)
        e = errs()
        check("bang public con do -> van SAI %s" % e, e != [] and all("public.hr" in x for x in e))
        core("DROP TABLE public.hr")
        check("xoa bang public -> DAT", errs() == [])
        pha("USAGE public cho sun_reader", "GRANT USAGE ON SCHEMA public TO sun_reader", "USAGE schema public")
        pha("quyen ghi core_tms", "GRANT INSERT ON core_tms.dim_org TO sun_reader", "GHI duoc core_tms.dim_org")
        pha("quyen ghi view core", "GRANT UPDATE ON core.dim_org TO sun_reader", "GHI duoc core.dim_org")
        pha("thieu SELECT core_djvn", "REVOKE SELECT ON core_djvn.fact_defect FROM sun_reader",
            "khong SELECT duoc core_djvn.fact_defect")
        pha("thieu USAGE core", "REVOKE USAGE ON SCHEMA core FROM sun_reader", "khong co USAGE tren core")
        pha("quyen cap DB sun_core", "GRANT CREATE ON DATABASE sun_core TO sun_reader", "doi tuong dung chung cum",
            fix="REVOKE CREATE ON DATABASE sun_core FROM sun_reader")
        # Quyen o sun_core ngoai core_*: build_core --check (tren raw) cung phai thay
        core("CREATE TABLE public.hr2 AS SELECT 1 AS a; GRANT SELECT ON public.hr2 TO sun_reader")
        e = bc._check_reader(DB)
        check("quyen public.hr2 o sun_core -> build_core kiem quyen bao %s" % e,
              any("trong DB sun_core" in x for x in e))
        core("DROP TABLE public.hr2")
        check("xoa -> build_core kiem quyen rong %s" % bc._check_reader(DB), bc._check_reader(DB) == [])

        # ---- B30c: schema du lieu may eq/eq_tms/eq_djvn (load_eq) trong CUNG sun_core
        le.prepare()
        core("CREATE TABLE eq_djvn.p_2026_09 PARTITION OF eq_djvn.thong_so FOR VALUES FROM ('2026-09-01') TO "
             "('2026-10-01'); GRANT SELECT ON eq_djvn.p_2026_09 TO sun_reader; INSERT INTO eq_djvn.thong_so (id, "
             "i_factory_code, ngay_vn, i_state) VALUES (1, 'DJVN1', '2026-09-07', 'RUNNING')")
        e = errs()
        check("B30c: co eq -> --check sun_core DAT (khong phai schema la) %s" % e, e == [])
        check("B30c: co eq -> build_core kiem quyen rong %s" % bc._check_reader(DB), bc._check_reader(DB) == [])
        rc, out, err = reader("SELECT factory || '|' || count(*) FROM eq.thong_so GROUP BY factory;")
        check("B30c: sun_reader doc eq.thong_so (%s %s)" % (out, err), rc == 0 and out == "DJVN1|1")
        check("B30c: dung lai sun_core -> 0", run() == 0)
        check("B30c: dung lai (DROP CASCADE core_*) khong keo mat view eq", core(
            "SELECT count(*) FROM eq.thong_so") == ["1"])
        # Bang dung do cua load_eq bi giet (khong cap quyen) khong duoc lam --check dem sau SAI truoc khi load_eq kip don
        core("CREATE UNLOGGED TABLE eq_djvn._nap_raw (a int); CREATE TABLE eq_tms.p_2026_09_nap (a int)")
        e = errs()
        check("B30c: bang dung do trong eq_* -> --check van DAT %s" % e, e == [])
        core("DROP TABLE eq_djvn._nap_raw, eq_tms.p_2026_09_nap")
        # Bang KHONG phai dung do ma thieu quyen / co quyen ghi -> van SAI
        pha("B30c: quyen ghi eq_djvn", "GRANT INSERT ON eq_djvn.thong_so TO sun_reader", "GHI duoc eq_djvn.thong_so",
            fix="REVOKE INSERT ON eq_djvn.thong_so FROM sun_reader")
        pha("B30c: thieu SELECT phan vung eq", "REVOKE SELECT ON eq_djvn.p_2026_09 FROM sun_reader",
            "khong SELECT duoc eq_djvn.p_2026_09", fix="GRANT SELECT ON eq_djvn.p_2026_09 TO sun_reader")
        pha("B30c: bang ten gan giong dung do", "CREATE TABLE eq_djvn._nap_raw2 (a int)",
            "khong SELECT duoc eq_djvn._nap_raw2", fix="DROP TABLE eq_djvn._nap_raw2")
        pha("B30c: schema la ten gan eq", "CREATE SCHEMA eq_hr", "schema la eq_hr", fix="DROP SCHEMA eq_hr")
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
