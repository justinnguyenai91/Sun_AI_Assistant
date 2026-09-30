# -*- coding: utf-8 -*-
"""Ca co tinh lam hong fact_quality_claim (B03o): khieu nai / bao loi chat luong gop iqc + pqc + market, khoa
(source, src_id), KHONG cat moc go-live DJVN (chu san pham 25/09, phuong an C) — chi gan co claim_before_go_live.
Moi ca: lam hong (SQL ban sao / ham / sua tay core) -> --check phai SAI dung loi; dung lai ban that -> sach.

Chay:  python tests/test_build_core_claim_hong.py   (tu thu muc Backend). Khong goi Groq / MES.
Tao container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa qua dung
bien do. Khong dung toi sun_dw, sun_postgres hay _data. Nen chung o _fact_base.py.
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

from _fact_base import ENV_KEYS, FIXTURE, IMAGE, Clock, Env, docker_ok, insert, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
CLOCK = Clock("nen")
CLOCK.install()
blk = CLOCK.blk
n_checks = 0
DJ = "raw_djvn_20260918"
QC = "fact_quality_claim"
CORE93 = "core_93_quality_claim.sql"
DIFF = "lech phep tinh lai doc lap"
COUNT = "so phieu theo source lech raw"
# Chu tu go dai + so may: ban that phai che va cat 200 (raw 20/09 dai toi 461)
LONG = "goi 0912345678 " + "x" * 300


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    CLOCK.count(1)
    if not cond:
        fails += 1
        print("SAI ", name)


def qc_errs(e):
    return [x for x in e if QC in x]


def sql_dir(tmp, name, pairs):
    """Chep moi core_*.sql vao thu muc con cua `tmp` (mkdtemp cua bo), thay tung cap (a, b) trong core_93."""
    d = os.path.join(tmp, "sql_" + name)
    os.makedirs(d)
    for f in bc.sql_files():
        shutil.copy(f, d)
    p = os.path.join(d, CORE93)
    with open(p, encoding="utf-8") as fh:
        s = fh.read()
    for a, b in pairs:
        check("dot bien %s: tim thay %r" % (name, a), a in s)
        s = s.replace(a, b)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(s)
    return d


def load_djvn(cname):
    lr.psql("CREATE DATABASE %s" % DJ)
    with open(FIXTURE, "r", encoding="utf-8") as f:
        schema = f.read()
    r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", DJ, "-X", "-q", "-v", "ON_ERROR_STOP=1",
            "-f", "-"], input=schema, stdin=None)
    check("nap fixture DJVN: %s" % r.stderr.strip()[-300:], r.returncode == 0)
    return r.returncode == 0


def rows(dbx):
    return lr.psql("SELECT coalesce(string_agg(concat_ws(':', source, src_id, coalesce(date::text, '-'), "
                   "coalesce(ng_qty::text, '-'), coalesce(material_code, '-'), coalesce(partner_code, '-'), "
                   "coalesce(status, '-'), coalesce(claim_status, '-'), claim_before_go_live::text), ',' "
                   "ORDER BY source, src_id), '') FROM mes_core.%s" % QC, dbx)[0]


def seed_codes(dbx, fac):
    for code, name in (("D065006", "C2"), ("D066002", "CLOSED"), ("D109002", "Issue-Improved"), ("D101003", "MATERIAL"),
                       ("D108002", "IQC Lot out"), ("D028001", "CUSTOMER")):
        insert(dbx, "t_common_code", fac, i_code=code, i_group_id=code[:4] + "000", i_group_name="g", i_code_name=name,
               i_state="RUNNING")


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_bcq_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check) or not load_djvn(cname):
            return
        E = Env(tmp)
        db = E.db
        q, ins, errs = E.q, E.ins, E.errs
        E.seed_base()
        ins("t_md_material_master", i_material_master_id=41, i_code="P41", i_name="linh kien", i_state="RUNNING")
        ins("t_partner_code", i_partner_code_id=60, i_code="NCC60", i_national_name="ncc", i_state="RUNNING")
        seed_codes(db, "FAC01")
        # iqc 1 (ngay khieu nai rong -> ngay kiem), iqc 2 DELETED; pqc 1 CUNG src_id voi iqc 1 va market 1 (khoa la cap);
        # market 1 day du ma + chu dai co so may; market 2 HIDDEN (van tinh); market 3 dung lai claim_no cua market 1
        ins("t_iqc_defect_report", iqc_defect_report_id=1, open_claim_date="", checking_date="2026-09-01", ng_qty=5,
            material_id=40, part_id=41, supplier_id=60, i_factor="D101003", i_caused_by="D108002", i_defect_id="C1",
            answer_one="tra loi 1", i_state="RUNNING")
        ins("t_iqc_defect_report", iqc_defect_report_id=2, open_claim_date="2026-09-01", ng_qty=1, material_id=40,
            supplier_id=60, i_defect_id="C2", i_state="DELETED")
        ins("t_pqc_defect", i_pqc_defect_id=1, i_defect_date="2026-09-02", i_open_claim_date="2026-09-02",
            i_defect_qty=7, i_material_defect_id=40, i_defect_id="C1", i_what="mo ta", i_state="RUNNING")
        ins("t_market_defect", market_defect_id=1, open_claim_date="2026-09-03", ng_qty=2, material_master_id=40,
            partner_code_id=60, partner_type="D028001", category="D065006", status="D066002", claim_status="D109002",
            completion_date="", processing_date="2026-09-05", i_defect_id="M1", root_cause=LONG, i_state="RUNNING")
        ins("t_market_defect", market_defect_id=2, open_claim_date="2026-09-04", i_defect_id="M2", i_state="HIDDEN")
        ins("t_market_defect", market_defect_id=3, open_claim_date="2026-09-06", ng_qty=1, i_defect_id="M1",
            i_state="RUNNING")
        good = ("iqc:1:2026-09-01:5:M1:NCC60:-:-:false,market:1:2026-09-03:2:M1:NCC60:D066002:D109002:false,"
                "market:2:2026-09-04:-:-:-:-:-:false,market:3:2026-09-06:1:-:-:-:-:false,pqc:1:2026-09-02:7:M1:-:-:-:false")

        blk("(c0)")
        bc.build_db(db, "FAC01")
        st = {}
        e = bc.check_db(db, "FAC01", st)
        check("(c0) ban that: 3 nguon, bo DELETED, giu HIDDEN %s" % rows(db), rows(db) == good)
        check("(c0) ban that: --check sach %s" % e, e == [])
        check("(c0) dem theo source / claim_no trung / o bi cat / khong co truoc moc %s" % st,
              st.get("claim_by_source") == {"iqc": 1, "market": 3, "pqc": 1} == st.get("claim_raw_by_source")
              and st.get("claim_no_dup") == (1, 1) and st.get("claim_truncated") == (1, len(LONG))
              and st.get("claim_before_go_live") == 0 and st.get("claim_key_diff") == (0, 0))
        check("(c0) ten ma, ngay dong, chu da che + cat 200",
              q("SELECT concat_ws('|', category_name, status_name, claim_status_name, partner_type_name, close_date, "
                "char_length(root_cause), left(root_cause, 21)) FROM mes_core.%s WHERE source = 'market' AND src_id = 1"
                % QC) == ["C2|CLOSED|Issue-Improved|CUSTOMER|2026-09-05|200|goi [so-dien-thoai] x"]
              and q("SELECT concat_ws('|', part_material_code, factor_4m_name, caused_by_name, answer_1) FROM "
                    "mes_core.%s WHERE source = 'iqc'" % QC) == ["P41|MATERIAL|IQC Lot out|tra loi 1"])

        # (c1) bo loc DELETED o mot nhanh — ca trong SQL lan trong ham claim_filter (--check khong dung ham do)
        blk("(c1)")
        d = sql_dir(tmp, "c1", [("WHERE :claim_iqc_filter", "WHERE iq.i_factory_code = :'factory'")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = errs()
        check("(c1) SQL bo DELETED nhanh iqc -> SAI %s" % qc_errs(e),
              any(COUNT in x and "iqc core 2 != raw 1" in x for x in e)
              and any(DIFF in x and "1 dong chi co o core (iqc:2:2026-09-01:1:M1:NCC60:" in x for x in e))
        _cf = bc.claim_filter
        bc.claim_filter = lambda s, f: "iq.i_factory_code = %s" % lr._lit(f) if s == "iqc" else _cf(s, f)
        try:
            bc.build_db(db, "FAC01")
            e = errs()
        finally:
            bc.claim_filter = _cf
        check("(c1) claim_filter bo DELETED (ca lan dung) -> --check doc lap van SAI %s" % qc_errs(e),
              any(COUNT in x and "iqc core 2 != raw 1" in x for x in e) and any(DIFF in x for x in e))
        bc.build_db(db, "FAC01")
        check("(c1) dung lai ban that -> sach", errs() == [] and rows(db) == good)

        # (c2) roi ca mot source
        blk("(c2)")
        d = sql_dir(tmp, "c2", [("WHERE :claim_pqc_filter", "WHERE false")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = errs()
        check("(c2) roi nguon pqc -> SAI %s" % qc_errs(e),
              any(COUNT in x and "pqc core 0 != raw 1" in x for x in e)
              and any(DIFF in x and "1 dong chi co o raw (pqc:1:2026-09-02:7:M1:" in x for x in e))
        bc.build_db(db, "FAC01")
        check("(c2) dung lai ban that -> sach", errs() == [] and rows(db) == good)

        # (c3) sua tay ng_qty / date / material_code
        blk("(c3)")
        for what, sql, frag in (
                ("ng_qty", "SET ng_qty = ng_qty + 1 WHERE source = 'iqc'", "(iqc:1:2026-09-01:6:"),
                ("date", "SET date = date + 1 WHERE source = 'market' AND src_id = 1", "(market:1:2026-09-04:2:"),
                ("material_code", "SET material_code = 'MX' WHERE source = 'pqc'", "(pqc:1:2026-09-02:7:MX:")):
            q("UPDATE mes_core.%s %s" % (QC, sql))
            e = errs()
            check("(c3) sua tay %s -> SAI %s" % (what, qc_errs(e)),
                  any(DIFF in x and "1 dong chi co o core %s" % frag in x and "1 dong chi co o raw" in x for x in e))
            bc.build_db(db, "FAC01")
        check("(c3) dung lai ban that -> sach", errs() == [] and rows(db) == good)

        # (c4) cot cam lot vao core
        blk("(c4)")
        q("ALTER TABLE mes_core.%s ADD COLUMN attached_file_pks text, ADD COLUMN user_id bigint" % QC)
        e = errs()
        check("(c4) attached_file_pks / user_id trong core -> cot cam %s" % e,
              any(x.startswith("cot cam") and "fact_quality_claim.attached_file_pks" in x
                  and "fact_quality_claim.user_id" in x for x in e))
        d = sql_dir(tmp, "c4", [("iq.i_state                      AS state",
                                 "iq.i_state AS state, iq.i_usr_log_i AS i_usr_log_i, iq.is_send_email AS \"Is_Send_Email \""),
                                ("mk.i_state,\n", "mk.i_state, mk.i_usr_log_i, mk.is_send_email,\n"),
                                ("pq.i_state,\n", "pq.i_state, pq.i_usr_log_i, pq.is_send_email,\n"),
                                # B40c: partner_id sau b.state; B40c2: part_id la cot cuoi cua cau ngoai
                                ("       b.part_id\n", "       b.part_id, b.i_usr_log_i, b.\"Is_Send_Email \"\n")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = errs()
        check("(c4) SQL lay i_usr_log_i / is_send_email (ten doi hoa + khoang trang) -> cot cam %s" % e,
              any(x.startswith("cot cam") and "fact_quality_claim.i_usr_log_i" in x
                  and "fact_quality_claim.Is_Send_Email " in x for x in e))
        bc.build_db(db, "FAC01")
        check("(c4) dung lai ban that -> sach", errs() == [])

        # (c5) bo clean_text mot cot: so may lo + o 315 ky tu
        blk("(c5)")
        d = sql_dir(tmp, "c5", [("mes_core_new.clean_text(b.root_cause) AS root_cause", "b.root_cause AS root_cause")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = errs()
        check("(c5) root_cause khong qua clean_text -> SAI %s" % qc_errs(e),
              "fact_quality_claim.root_cause 1 o dai hon 200 ky tu (chua qua clean_text?)" in e
              and "fact_quality_claim.root_cause 1 o chu khac clean_text(raw)" in e)
        q("UPDATE mes_core.%s SET what = 'lien he a.b@dongjin.vn' WHERE source = 'pqc'" % QC)
        e = errs()
        check("(c5) sua tay email vao what -> SAI %s" % qc_errs(e),
              "fact_quality_claim.what 1 o chu khac clean_text(raw)" in e)
        bc.build_db(db, "FAC01")
        check("(c5) dung lai ban that -> sach", errs() == [])
        # cot chu bi xoa khoi core -> thieu cot la SAI (khong am tham bo qua phep quet)
        q("ALTER TABLE mes_core.%s DROP COLUMN how_many" % QC)
        e = errs()
        check("(c5) mat cot chu how_many -> SAI %s" % qc_errs(e), "fact_quality_claim thieu cot chu: how_many" in e)
        bc.build_db(db, "FAC01")

        # (c6) nhan doi (source, src_id): chen tay, va danh muc ma lap khi SQL khong gom theo i_code
        blk("(c6)")
        q("INSERT INTO mes_core.{t} SELECT * FROM mes_core.{t} WHERE source = 'pqc'".format(t=QC))
        e = errs()
        check("(c6) chen trung (source, src_id) -> SAI %s" % qc_errs(e),
              "fact_quality_claim trung (source, src_id): 1 dong thua" in e
              and any(COUNT in x and "pqc core 2 != raw 1" in x for x in e))
        bc.build_db(db, "FAC01")
        ins("t_common_code", i_code="D066002", i_group_id="D066000", i_group_name="g", i_code_name="CLOSED2",
            i_state="RUNNING")
        bc.build_db(db, "FAC01")
        e = errs()
        check("(c6) ma lap trong danh muc, ban that gom theo i_code -> khong nhan dong %s" % qc_errs(e),
              e == [] and rows(db) == good)
        d = sql_dir(tmp, "c6", [("SELECT i_code, min(i_code_name) AS code_name FROM public.t_common_code GROUP BY i_code",
                                 "SELECT i_code, i_code_name AS code_name FROM public.t_common_code")])
        bc.build_db(db, "FAC01", sql_dir=d)
        e = errs()
        check("(c6) noi thang danh muc ma lap -> nhan dong, SAI %s" % qc_errs(e),
              "fact_quality_claim trung (source, src_id): 1 dong thua" in e
              and any(COUNT in x and "market core 4 != raw 3" in x for x in e)
              and any(DIFF in x and "1 dong chi co o core (market:1:" in x for x in e))
        q("DELETE FROM public.t_common_code WHERE i_code_name = 'CLOSED2'")
        bc.build_db(db, "FAC01")
        check("(c6) bo ma lap, dung lai -> sach", errs() == [] and rows(db) == good)

        # (c7) DJVN, luat C: dong truoc moc GIU + co true; cat nham hay co sai deu SAI; phep kiem moc chung KHONG ap
        blk("(c7)")
        seed_codes(DJ, "DJVN1")
        mk = lambda mid, **kw: insert(DJ, "t_market_defect", "DJVN1",  # noqa: E731
                                      **dict(dict(market_defect_id=mid, ng_qty=1, i_state="RUNNING"), **kw))
        mk(10, open_claim_date="2026-01-05")                # khieu nai thang 01, nhap sau go-live (DJVN that: 30/37)
        mk(11, open_claim_date="2026-06-10")
        mk(13, open_claim_date="abc")                       # sai dang -> date + claim_date NULL, co false
        insert(DJ, "t_iqc_defect_report", "DJVN1", iqc_defect_report_id=12, open_claim_date="2026-05-12", ng_qty=5,
               i_state="RUNNING")
        dgood = ("iqc:12:2026-05-12:5:-:-:-:-:true,market:10:2026-01-05:1:-:-:-:-:true,"
                 "market:11:2026-06-10:1:-:-:-:-:false,market:13:-:1:-:-:-:-:false")
        bc.build_db(DJ, "DJVN1")
        st = {}
        e = bc.check_db(DJ, "DJVN1", st)
        check("(c7) DJVN ban that: giu dong truoc moc, co dung, --check sach %s / %s" % (rows(DJ), e),
              rows(DJ) == dgood and e == [] and st.get("claim_before_go_live") == 2
              and not any(QC in k for k in (st.get("fact_before_go_live") or {}))
              and QC not in (st.get("fact_after_go_live_bad") or {})
              and st.get("claim_bad_date", {}).get("market") == (1, 1))
        d = sql_dir(tmp, "c7a", [("WHERE :claim_market_filter", "WHERE :claim_market_filter AND mk.open_claim_date >= '2026-06-01'")])
        bc.build_db(DJ, "DJVN1", sql_dir=d)
        e = bc.check_db(DJ, "DJVN1")
        check("(c7) cat nham khieu nai DJVN truoc moc -> SAI (luat C la giu) %s" % qc_errs(e),
              any(COUNT in x and "market core 2 != raw 3" in x for x in e)
              and any(DIFF in x and "1 dong chi co o raw (market:10:2026-01-05:1:<NULL>:<NULL>:<NULL>:<NULL>:true:<NULL>:<NULL>)" in x for x in e))
        _cf = bc.claim_filter
        bc.claim_filter = lambda s, f: _cf(s, f) + (" AND iq.open_claim_date >= '2026-06-01'" if s == "iqc" else "")
        try:
            bc.build_db(DJ, "DJVN1")
            e = bc.check_db(DJ, "DJVN1")
        finally:
            bc.claim_filter = _cf
        check("(c7) claim_filter cat moc (ca lan dung) -> --check doc lap van SAI %s" % qc_errs(e),
              any(COUNT in x and "iqc core 0 != raw 1" in x for x in e))
        d = sql_dir(tmp, "c7b", [("coalesce(dt.d < nullif(:'claim_go_live', '')::date, false)", "false")])
        bc.build_db(DJ, "DJVN1", sql_dir=d)
        e = bc.check_db(DJ, "DJVN1")
        check("(c7) co claim_before_go_live luon false -> SAI %s" % qc_errs(e),
              any("2 dong claim_before_go_live sai" in x for x in e) and any(DIFF in x for x in e))
        d = sql_dir(tmp, "c7c", [("coalesce(dt.d < nullif(:'claim_go_live', '')::date, false)",
                                  "coalesce(b.log_time::date < nullif(:'claim_go_live', '')::date, false)")])
        bc.build_db(DJ, "DJVN1", sql_dir=d)
        e = bc.check_db(DJ, "DJVN1")
        check("(c7) co theo ngay nhap MES (phuong an B) thay vi ngay khieu nai -> SAI %s" % qc_errs(e),
              any("2 dong claim_before_go_live sai" in x for x in e))
        bc.build_db(DJ, "DJVN1")
        q2 = lambda s: lr.psql(s, DJ)  # noqa: E731
        q2("UPDATE mes_core.%s SET claim_before_go_live = NOT claim_before_go_live WHERE src_id = 11" % QC)
        e = bc.check_db(DJ, "DJVN1")
        check("(c7) sua tay co -> SAI %s" % qc_errs(e),
              any("1 dong claim_before_go_live sai" in x for x in e)
              and any(DIFF in x and "(market:11:2026-06-10:1:<NULL>:<NULL>:<NULL>:<NULL>:true:<NULL>:<NULL>)" in x for x in e))
        bc.build_db(DJ, "DJVN1")
        check("(c7) DJVN dung lai -> sach", bc.check_db(DJ, "DJVN1") == [] and rows(DJ) == dgood)
        # TMS khong co moc: co luon false
        q("UPDATE mes_core.%s SET claim_before_go_live = true WHERE source = 'iqc'" % QC)
        e = errs()
        check("(c7) TMS co true -> SAI %s" % qc_errs(e), any("1 dong claim_before_go_live sai (phai = false)" in x for x in e))
        bc.build_db(db, "FAC01")
        # Loai khoi phep kiem moc chung phai TUONG MINH: bo khai bao -> SAI; dua vao nhom cat -> phep chung bao sai.
        # Goi thang _check_go_live (phan kiem moc cua check_db) — check_db day du o day chi ton them ~20 giay moi lan.
        gl = lambda dbx, fac: bc._check_go_live(dbx, fac, set(bc.ALL_TABLES), set(), None)  # noqa: E731
        own = dict(bc.GO_LIVE_OWN)
        del bc.GO_LIVE_OWN[QC]
        try:
            e_t, e_d = gl(db, "FAC01"), gl(DJ, "DJVN1")
        finally:
            bc.GO_LIVE_OWN.clear()
            bc.GO_LIVE_OWN.update(own)
        check("(c7) khieu nai khong khai bao luat moc -> SAI ca TMS lan DJVN %s / %s" % (e_t, e_d),
              all(any("chua khai bao luat moc go-live" in x and QC in x for x in ee) for ee in (e_t, e_d)))
        cut = bc.GO_LIVE_CUT
        bc.GO_LIVE_CUT = cut + (QC,)
        try:
            e_both = gl(db, "FAC01")
            del bc.GO_LIVE_OWN[QC]
            e_d = gl(DJ, "DJVN1")
        finally:
            bc.GO_LIVE_CUT = cut
            bc.GO_LIVE_OWN.clear()
            bc.GO_LIVE_OWN.update(own)
        check("(c7) khai bao hai nhom -> SAI %s" % e_both,
              any("chua khai bao luat moc go-live (hoac khai bao hai lan)" in x and QC in x for x in e_both))
        check("(c7) neu coi khieu nai la bang cat moc thi phep chung bao 2 dong truoc moc — vi vay phai la ngoai le %s"
              % e_d, "fact_quality_claim con 2 dong ngay truoc moc go-live 2026-06-01" in e_d)
        check("(c7) sau khoi phuc -> phep moc sach %s" % gl(DJ, "DJVN1"), gl(db, "FAC01") == [] and gl(DJ, "DJVN1") == [])

        # (c8) ngay sai dang -> NULL + dem, lan dung KHONG ROLLBACK; ep kieu tron thi ca lan dung hong, ban cu giu nguyen
        blk("(c8)")
        ins("t_pqc_defect", i_pqc_defect_id=5, i_defect_date="2026-02-30", i_defect_qty=1, i_state="RUNNING")
        ins("t_market_defect", market_defect_id=4, open_claim_date="15/03/2026", due_date="abc", ng_qty=1,
            i_state="RUNNING")
        bc.build_db(db, "FAC01")
        st = {}
        e = bc.check_db(db, "FAC01", st)
        g8 = good.replace("market:3:", "market:4:-:1:-:-:-:-:false,market:3:").replace(
            "pqc:1:2026-09-02:7:M1:-:-:-:false", "pqc:1:2026-09-02:7:M1:-:-:-:false,pqc:5:-:1:-:-:-:-:false")
        g8 = ",".join(sorted(g8.split(","), key=lambda r: (r.split(":")[0], int(r.split(":")[1]))))
        check("(c8) ngay sai dang -> date NULL, dung duoc, --check sach, dem %s / %s / %s"
              % (rows(db), e, st.get("claim_bad_date")),
              rows(db) == g8 and e == []
              and st.get("claim_bad_date") == {"iqc": (0, 0), "pqc": (1, 0), "market": (1, 1)})
        before = rows(db)
        d = sql_dir(tmp, "c8", [("SELECT CASE WHEN btrim(b.date_s) ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' AND "
                                 "pg_input_is_valid(btrim(b.date_s), 'date')\n                THEN btrim(b.date_s)::date END AS d",
                                 "SELECT btrim(b.date_s)::date AS d")])
        try:
            bc.build_db(db, "FAC01", sql_dir=d)
            boom = None
        except bc.CoreError as ex:
            boom = str(ex)
        check("(c8) ep kieu tron -> ca lan dung loi, ban cu giu nguyen %s" % (boom or "")[-200:],
              boom is not None and rows(db) == before and E.only_core())
        q("DELETE FROM public.t_pqc_defect WHERE i_pqc_defect_id = 5")
        q("DELETE FROM public.t_market_defect WHERE market_defect_id = 4")
        bc.build_db(db, "FAC01")
        check("(c8) bo dong ngay sai, dung lai -> sach", errs() == [] and rows(db) == good)
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


_ENV0 = {k: os.environ.get(k) for k in ENV_KEYS}
if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)

restore_env(_ENV0)
CLOCK.show()
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
