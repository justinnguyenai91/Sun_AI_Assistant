# -*- coding: utf-8 -*-
"""Tester doc lap B03o: ca co tinh pha fact_quality_claim (ngoai 53 ca cua test_build_core_claim_hong.py).

Chay:  python tests/test_build_core_claim_pha.py   (tu thu muc Backend). Khong goi Groq / MES.
Container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; mkdtemp xoa qua dung bien do.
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
from app.dw import load_raw as lr  # noqa: E402

from _fact_base import ENV_KEYS, FIXTURE, IMAGE, Env, docker_ok, insert, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout)
fails = 0
n_checks = 0
DJ = "raw_djvn_20260918"
QC = "fact_quality_claim"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def rows(dbx, where="true"):
    return (lr.psql("SELECT coalesce(string_agg(concat_ws(':', source, src_id, coalesce(date::text, '-'), "
                   "coalesce(ng_qty::text, '-'), coalesce(material_code, '-'), coalesce(partner_code, '-'), "
                   "claim_before_go_live::text), ',' ORDER BY source, src_id), '') FROM mes_core.%s WHERE %s"
                   % (QC, where), dbx) or [""])[0]


def load_djvn(cname):
    lr.psql("CREATE DATABASE %s" % DJ)
    with open(FIXTURE, "r", encoding="utf-8") as f:
        schema = f.read()
    r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", DJ, "-X", "-q", "-v", "ON_ERROR_STOP=1",
            "-f", "-"], input=schema, stdin=None)
    check("nap fixture DJVN", r.returncode == 0)
    return r.returncode == 0


def pure_part():
    # ham thuan: ma nha may la / source la -> CoreError, khong am tham
    for fn, args in ((bc.claim_filter, ("iqc", "XXX")), (bc.claim_filter, ("abc", "FAC01")),
                     (bc.claim_filter, ("iqc", "")), (bc.claim_go_live, ("XXX",)), (bc.claim_go_live, ("",)),
                     (bc.claim_filter, ("IQC", "FAC01")), (bc.claim_go_live, ("fac01",))):
        try:
            fn(*args)
            ok = False
        except bc.CoreError:
            ok = True
        check("%s%r -> CoreError" % (fn.__name__, args), ok)
    check("claim_go_live FAC01 = ''", bc.claim_go_live("FAC01") == "")
    check("claim_go_live DJVN1 = 2026-06-01", bc.claim_go_live("DJVN1") == "2026-06-01")
    check("moi fact dung mot nhom moc", all((t in bc.GO_LIVE_CUT) != (t in bc.GO_LIVE_OWN) for t in bc.FACT_TABLES))
    check("claim_filter khong co chuoi moc", "2026" not in bc.claim_filter("market", "DJVN1"))


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_bcqp_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check) or not load_djvn(cname):
            return
        E = Env(tmp)
        db = E.db
        q, ins, errs = E.q, E.ins, E.errs
        E.seed_base()
        dj = lambda t, **kw: insert(DJ, t, "DJVN1", **kw)  # noqa: E731

        # (p0) mot source / ca ba source rong -> dung duoc, --check sach
        bc.build_db(db, "FAC01")
        st = {}
        e = bc.check_db(db, "FAC01", st)
        check("(p0) TMS ca ba source rong -> sach %s %s" % (e, st.get("claim_by_source")),
              e == [] and st.get("claim_by_source") == {} and st.get("claim_raw_by_source") == {"iqc": 0, "pqc": 0, "market": 0})

        # (p1..p3) DJVN: ngay NULL / rong / khoang trang, bien moc 31/05 va 01/06, bien nam 31/12 - 01/01
        dj("t_market_defect", market_defect_id=1, open_claim_date=None, ng_qty=1, i_state="RUNNING")
        dj("t_market_defect", market_defect_id=2, open_claim_date="", ng_qty=1, i_state="RUNNING")
        dj("t_market_defect", market_defect_id=3, open_claim_date="2026-05-31", ng_qty=1, i_state="RUNNING")
        dj("t_market_defect", market_defect_id=4, open_claim_date="2026-06-01", ng_qty=1, i_state="RUNNING")
        dj("t_market_defect", market_defect_id=5, open_claim_date=" 2026-05-31 ", ng_qty=1, i_state="RUNNING")
        dj("t_market_defect", market_defect_id=6, open_claim_date="2025-12-31", ng_qty=1, i_state="RUNNING")
        dj("t_market_defect", market_defect_id=7, open_claim_date="2026-01-01", ng_qty=-3, i_state="RUNNING")
        dj("t_market_defect", market_defect_id=8, open_claim_date="2026-06-31", ng_qty=1, i_state="RUNNING")
        # iqc: open_claim_date NULL -> ngay kiem; rong + ngay kiem NULL -> NULL
        dj("t_iqc_defect_report", iqc_defect_report_id=1, open_claim_date=None, checking_date="2026-05-20", ng_qty=1,
           i_state="RUNNING")
        dj("t_iqc_defect_report", iqc_defect_report_id=2, open_claim_date="", checking_date=None, ng_qty=1,
           i_state="RUNNING")
        # iqc: ngay mo khieu nai chi la khoang trang, ngay kiem hop le -> lay ngay kiem (B03o2: o toan khoang trang
        # la "chua nhap", khong phai ngay sai dang)
        dj("t_iqc_defect_report", iqc_defect_report_id=3, open_claim_date="  ", checking_date="2026-05-20", ng_qty=1,
           i_state="RUNNING")
        # market: ngay hoan thanh chi la khoang trang -> close_date lay ngay xu ly (B03o2)
        dj("t_market_defect", market_defect_id=11, open_claim_date="2026-07-01", completion_date="   ",
           processing_date="2026-07-05", ng_qty=1, i_state="RUNNING")
        # B03o2 vong 2: btrim() chi bo dau cach — tab / xuong dong / NBSP / U+3000 cung la o "chua nhap"
        dj("t_iqc_defect_report", iqc_defect_report_id=4, open_claim_date="\t" + chr(0xa0) + "\n",
           checking_date="2026-05-21", ng_qty=1, i_state="RUNNING")
        dj("t_market_defect", market_defect_id=12, open_claim_date="2026-07-02", completion_date=chr(0x3000) + "\r\n",
           processing_date="2026-07-06", ng_qty=1, i_state="RUNNING")
        # nha may la trong DB DJVN
        dj("t_market_defect", market_defect_id=9, open_claim_date="2026-01-01", ng_qty=1, i_state="RUNNING",
           i_factory_code="FAC01")
        dj("t_market_defect", market_defect_id=10, open_claim_date="2026-01-01", ng_qty=1, i_state="RUNNING",
           i_factory_code="XXX")
        # pqc rong o DJVN (nhu raw that)
        bc.build_db(DJ, "DJVN1")
        st = {}
        e = bc.check_db(DJ, "DJVN1", st)
        got = rows(DJ)
        want = ("iqc:1:2026-05-20:1:-:-:true,iqc:2:-:1:-:-:false,iqc:3:2026-05-20:1:-:-:true,"
                "iqc:4:2026-05-21:1:-:-:true,"
                "market:1:-:1:-:-:false,market:2:-:1:-:-:false,market:3:2026-05-31:1:-:-:true,"
                "market:4:2026-06-01:1:-:-:false,market:5:2026-05-31:1:-:-:true,market:6:2025-12-31:1:-:-:true,"
                "market:7:2026-01-01:-3:-:-:true,market:8:-:1:-:-:false,market:11:2026-07-01:1:-:-:false,"
                "market:12:2026-07-02:1:-:-:false")
        check("(p1-p3) DJVN co + ngay bien, --check sach %s / %s" % (got, e), got == want and e == [])
        check("(p1b) market completion_date khoang trang -> close_date = processing_date",
              lr.psql("SELECT coalesce(close_date::text, '-') FROM mes_core.%s WHERE source='market' AND src_id=11"
                      % QC, DJ) == ["2026-07-05"])
        check("(p1c) market completion_date U+3000 + CRLF -> close_date = processing_date",
              lr.psql("SELECT coalesce(close_date::text, '-') FROM mes_core.%s WHERE source='market' AND src_id=12"
                      % QC, DJ) == ["2026-07-06"])
        check("(p1c) o ngay chi co khoang trang khong bi dem la sai dang %s" % st.get("claim_bad_date"),
              st.get("claim_bad_date", {}).get("iqc", (0, 0)) == (0, 0))
        check("(p1) date NULL -> co false (khong NULL)",
              lr.psql("SELECT count(*) FROM mes_core.%s WHERE claim_before_go_live IS NULL" % QC, DJ) == ["0"])
        check("(p3) nha may la / nha may khac trong DB DJVN bi loai %s" % st.get("claim_by_source"),
              st.get("claim_by_source") == {"iqc": 4, "market": 10} and st.get("claim_raw_by_source") == {"iqc": 4, "pqc": 0, "market": 10})
        check("(p2) ngay sai dang 2026-06-31 dem %s" % st.get("claim_bad_date"),
              st.get("claim_bad_date", {}).get("market", (0, 0))[0] == 1)

        # (p4) FAC01 ngay truoc moc DJVN -> co false
        ins("t_market_defect", market_defect_id=1, open_claim_date="2020-01-01", ng_qty=1, i_state="RUNNING")
        ins("t_iqc_defect_report", iqc_defect_report_id=1, open_claim_date="2026-05-31", ng_qty=1, material_id=40,
            i_state="RUNNING")
        ins("t_pqc_defect", i_pqc_defect_id=1, i_defect_date="2025-12-31", i_defect_qty=0, i_state="RUNNING")
        bc.build_db(db, "FAC01")
        e = errs()
        check("(p4) FAC01 ngay truoc 2026-06-01 -> co false %s / %s" % (rows(db), e),
              rows(db) == "iqc:1:2026-05-31:1:M1:-:false,market:1:2020-01-01:1:-:-:false,pqc:1:2025-12-31:0:-:-:false"
              and e == [])

        # (p5) vat tu / doi tac: cung id khac nha may khong duoc noi; trung (id, nha may) -> nhan dong, --check phai SAI
        ins("t_partner_code", i_partner_code_id=60, i_code="NCC60", i_national_name="ncc", i_state="RUNNING")
        insert(db, "t_partner_code", "DJVN1", i_partner_code_id=61, i_code="DJ61", i_national_name="dj",
               i_state="RUNNING")
        ins("t_market_defect", market_defect_id=2, open_claim_date="2026-09-01", ng_qty=1, partner_code_id=61,
            i_state="RUNNING")
        bc.build_db(db, "FAC01")
        check("(p5) doi tac cung id khac nha may khong noi %s" % rows(db, "src_id=2"),
              rows(db, "src_id=2") == "market:2:2026-09-01:1:-:-:false" and errs() == [])
        ins("t_md_material_master", i_material_master_id=40, i_code="M1b", i_name="trung", i_state="DELETED")
        bc.build_db(db, "FAC01")
        e = errs()
        check("(p5) danh muc vat tu trung (id, nha may) -> --check SAI (trung source,src_id) %s"
              % [x for x in e if QC in x], any("trung (source, src_id)" in x for x in e))
        q("DELETE FROM public.t_md_material_master WHERE i_code = 'M1b'")
        ins("t_partner_code", i_partner_code_id=60, i_code="NCC60b", i_national_name="ncc2", i_state="RUNNING")
        ins("t_iqc_defect_report", iqc_defect_report_id=2, open_claim_date="2026-09-01", ng_qty=1, supplier_id=60,
            i_state="RUNNING")
        bc.build_db(db, "FAC01")
        e = errs()
        check("(p5) doi tac trung (id, nha may) -> --check SAI %s" % [x for x in e if QC in x],
              any("trung (source, src_id)" in x for x in e))
        q("DELETE FROM public.t_partner_code WHERE i_code = 'NCC60b'")

        # (p6) t_common_code trung i_code 3 lan -> khong nhan dong
        for n in ("A", "B", "C"):
            ins("t_common_code", i_code="D066009", i_group_id="D066000", i_group_name="g", i_code_name=n,
                i_state="RUNNING")
        ins("t_market_defect", market_defect_id=3, open_claim_date="2026-09-02", ng_qty=1, status="D066009",
            i_state="RUNNING")
        bc.build_db(db, "FAC01")
        e = errs()
        check("(p6) ma trung 3 lan -> 1 dong, ten min %s" % e,
              e == [] and q("SELECT count(*) || '|' || max(status_name) FROM mes_core.%s WHERE source='market' "
                            "AND src_id=3" % QC) == ["1|A"])

        # (p7) chu: so may +84 / dau cham / cach / email hoa, tieng Han / Anh, NULL, rong
        texts = {
            "i_what": "goi +84 912.345.678 gap",
            "i_when": "SDT 0912 345 678",
            "i_where": "(+84) 912-345-678",
            "i_who": "Mail: NGUYEN.VAN.A@DONGJIN.CO.KR",
            "i_why": "불량 발생 — 고객 클레임 010-1234-5678",
            "i_how": "Customer complaint: scratch",
            "i_how_many": "",
            "content": "84912345678 va 0243.123.4567",
        }
        ins("t_market_defect", market_defect_id=4, open_claim_date="2026-09-03", ng_qty=1, i_state="RUNNING", **texts)
        bc.build_db(db, "FAC01")
        e = errs()
        out = q("SELECT concat_ws(' || ', what, \"when\", \"where\", who, why, how, coalesce(how_many, '<NULL>'), content)"
                " FROM mes_core.%s WHERE source='market' AND src_id=4" % QC)[0]
        print("  chu sau clean_text: %s" % out)
        check("(p7) --check sach %s" % [x for x in e if QC in x], e == [])
        for frag in ("912.345.678", "912 345 678", "912-345-678", "@DONGJIN", "84912345678", "0243.123.4567"):
            check("(p7) '%s' da bi che: %s" % (frag, out), frag not in out)
        check("(p7) tieng Han / Anh giu nguyen", "불량 발생" in out and "Customer complaint: scratch" in out)

        # (p8) i_state NULL (DDL raw NOT NULL; bo rang buoc de thu) -> core va --check cung loai
        q("ALTER TABLE public.t_pqc_defect ALTER COLUMN i_state DROP NOT NULL")
        ins("t_pqc_defect", i_pqc_defect_id=2, i_defect_date="2026-09-01", i_defect_qty=1, i_state=None)
        bc.build_db(db, "FAC01")
        st = {}
        e = bc.check_db(db, "FAC01", st)
        check("(p8) i_state NULL: core == raw (%s / %s) %s" % (st.get("claim_by_source"),
                                                               st.get("claim_raw_by_source"), e),
              e == [] and all(st.get("claim_by_source", {}).get(k, 0) == v for k, v in st.get("claim_raw_by_source", {}).items()))
        print("  quan sat: pqc i_state NULL -> %s" % ("giu" if rows(db, "source='pqc' AND src_id=2") else "bo"))

        # (p9) claim_no NULL nhieu dong khong tinh la dung lai
        st = {}
        bc.check_db(db, "FAC01", st)
        check("(p9) claim_no NULL khong dem trung %s" % (st.get("claim_no_dup"),), st.get("claim_no_dup") == (0, 0))

        # (p10) B05c vong 3: --check cot chu = clean_text(raw) theo (source, src_id). O raw dai: day 14 chu so (khong
        # phai so may, giu) bi cat o ky tu 200 thanh duoi "01012345678" — trong nhu so may nhung dung la clean_text(raw)
        # -> KHONG duoc SAI oan (phep kiem idempotent vong 2 se SAI o day)
        ins("t_market_defect", market_defect_id=20, open_claim_date="2026-09-04", ng_qty=1, i_state="RUNNING",
            content="x" * 188 + " 01012345678901 het")
        bc.build_db(db, "FAC01")
        cut = q("SELECT content FROM mes_core.%s WHERE source='market' AND src_id=20" % QC)[0]
        e = errs()
        check("(p10) o bi cat de duoi giong so may -> --check sach (%r) %s" % (cut[-12:], [x for x in e if QC in x]),
              cut.endswith(" 01012345678") and len(cut) == 200 and not [x for x in e if QC in x])
        # sua tay mot o core (cung dang "da sach", khong so may) -> khac clean_text(raw) -> SAI
        q("UPDATE mes_core.%s SET root_cause = 'sua tay' WHERE source='market' AND src_id=20" % QC)
        e = errs()
        check("(p10) o core khac clean_text(raw) -> SAI %s" % [x for x in e if QC in x],
              "fact_quality_claim.root_cause 1 o con so may / email (chua qua clean_text?)" in e)
        # cot source khong co (answer_1 cua market) phai NULL
        q("UPDATE mes_core.%s SET root_cause = NULL, answer_1 = 'x' WHERE source='market' AND src_id=20" % QC)
        e = errs()
        check("(p10) cot source khong co ma core co chu -> SAI %s" % [x for x in e if QC in x],
              "fact_quality_claim.answer_1 1 o con so may / email (chua qua clean_text?)" in e)
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


_ENV0 = {k: os.environ.get(k) for k in ENV_KEYS}
pure_part()
if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)
restore_env(_ENV0)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
