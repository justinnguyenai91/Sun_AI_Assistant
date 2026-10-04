# -*- coding: utf-8 -*-
"""B40c3 + B40g5 — ca pha cua tester (doc lap voi test cua coder).

  * So 'Infinity' / NaN / -Infinity tren numeric VA double precision: bieu thuc first_ng cua core_60, dieu kien log
    `ng_qty >= 'Infinity'`, bo loc huu han cua tong hao hut — chay dung chuoi lay tu ma san pham.
  * Dem phieu khac nha may (_kg_claim_cross_sql): ma nha may chu thuong / co dau cach / rong; iqc linh kien khac nha
    may ma NCC cung nha may; market partner_factory_code NULL; phieu cua nha may ghi chu thuong. So voi tinh tay (phan
    tang them so voi nen) VA voi kg_edge that (other_edge / null_edge phai khop so canh cua chinh cac phieu do).
  * Hao hut: sorted_qty am, qty NULL, sorted 0.

Container tam sun_test_<ngau nhien>; khong dung sun_dw, khong goi Groq / MES.
Chay: python tests/test_build_core_b40c3_b40g5_tester.py (tu Backend).
"""
import io
import logging
import os
import secrets
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
from _core_base import insert, load_fixture, seed, sh, start_container  # noqa: E402
from _fact_base import ENV_KEYS, docker_ok, restore_env  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0
SORTING = "D047001"
APPROVED = "D018003"
PASS = "D024002"
FIN = "qty > '-Infinity' AND qty < 'Infinity' AND sorted_qty > '-Infinity' AND sorted_qty < 'Infinity'"


def check(name, cond):
    global fails, n
    n += 1
    print(("DAT  " if cond else "SAI  ") + name)
    if not cond:
        fails += 1


class _Grab(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.recs = []

    def emit(self, record):
        self.recs.append(record)


def check_logged(db, fac):
    st, g = {}, _Grab()
    lv0, pr0 = bc.log.level, bc.log.propagate
    bc.log.addHandler(g)
    bc.log.setLevel(logging.DEBUG)
    bc.log.propagate = False
    try:
        e = bc.check_db(db, fac, st)
    finally:
        bc.log.removeHandler(g)
        bc.log.setLevel(lv0)
        bc.log.propagate = pr0
    return e, st, [(r.levelno, r.getMessage()) for r in g.recs]


def cross(st):
    return (st.get("kg_claim_maint") or {}).get("cross") or {}


# ---- phan thuan: chuoi lay tu ma san pham
_core = open(os.path.join(bc.SQL_DIR, "core_60_inspection.sql"), encoding="utf-8").read()
_src = __import__("inspect").getsource(bc._check_insp_first)
CORE_NG = "coalesce(i.ng_qty > 0 AND i.ng_qty < 'Infinity', false)"
check("core_60 van dung chuoi first_ng tester dung", CORE_NG in _core)
check("_check_insp_first van dung FIN tester dung", FIN in _src and "ng_qty >= 'Infinity'" in _src)


def sql_semantics(db):
    """Chay bieu thuc san pham tren bang tam kieu numeric va double: NaN, +-Infinity, 0, am, 1e308, NULL."""
    vals = ["'NaN'", "'Infinity'", "'-Infinity'", "0", "-3", "3", "1e308", "NULL"]
    want_ng = ["false", "false", "false", "false", "false", "true", "true", "false"]
    want_log = ["true", "true", "false", "false", "false", "false", "false", "null"]
    for typ in ("double precision", "numeric"):
        rows = ", ".join("(%d, %s::%s)" % (k, v, typ) for k, v in enumerate(vals))
        ng = lr.psql("SELECT string_agg(%s::text, ',' ORDER BY k) FROM (VALUES %s) AS i(k, ng_qty)"
                     % (CORE_NG, rows), db)
        check("first_ng tren %s: NaN/+Inf/-Inf/0/-3 false, 3/1e308 true, NULL false %s" % (typ, ng),
              ng == [",".join(want_ng)])
        lg = lr.psql("SELECT string_agg(coalesce((ng_qty >= 'Infinity')::text, 'null'), ',' ORDER BY k) "
                     "FROM (VALUES %s) AS i(k, ng_qty)" % rows, db)
        check("log ng_qty >= 'Infinity' tren %s: bat NaN + +Inf, khong -Inf %s" % (typ, lg), lg == [",".join(want_log)])
        # bo loc huu han: moi cap (qty, sorted) co mot ben khong huu han -> false
        fin = lr.psql("SELECT string_agg(coalesce((%s)::text, 'null'), ',' ORDER BY k) FROM (VALUES "
                      "(1, 100::%s, 'NaN'::%s), (2, 'Infinity', 5), (3, 100, '-Infinity'), (4, 100, -5), "
                      "(5, 100, 0), (6, NULL, 5)) AS t(k, qty, sorted_qty)" % (FIN, typ, typ), db)
        check("FIN tren %s: NaN/+Inf/-Inf false, am/0 true, qty NULL null %s" % (typ, fin),
              fin == ["false,false,false,true,true,null"])


def seed_t(db, fac):
    """Phieu 17000+ (them vao nen seed()). Vat tu 44 / doi tac 62 chi o FAC02.
      iqc 17000 part 44 FAC02, NCC 60 FAC01           -> other, CO canh (linh kien noi duoc o FAC02)
      iqc 17001 part 40 'fac01' (chu thuong)           -> other (ma khac chuoi), KHONG canh
      iqc 17002 part 40 'FAC01 ' (dau cach)            -> other, KHONG canh
      iqc 17003 part 40 '' (rong)                      -> other (khong phai NULL), KHONG canh
      iqc 17004 phieu i_factory_code 'fac01'           -> khong vao tap dem FAC01
      market 17010 partner 60 code NULL                -> null_code, KHONG canh
      market 17011 partner NULL code NULL              -> khong dem
      market 17012 vat tu 44 FAC02 + doi tac 62 FAC02  -> other MOT lan, CO canh
      pqc 17020 vat tu 40, NCC 62 FAC02                -> other, CO canh"""
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731
    ins("t_md_material_master", i_material_master_id=44, i_material_group_id=1, i_code="M44", i_name="m44 fac02",
        i_state="RUNNING", i_factory_code="FAC02")
    ins("t_partner_code", i_partner_code_id=62, i_code="PT62", i_national_name="Cong ty FAC02", i_state="RUNNING",
        i_factory_code="FAC02")
    cl = dict(i_state="RUNNING", supplier_id=60, open_claim_date="2026-09-21", material_id=40, part_id=40, ng_qty=1)

    def iqc(i, **kw):
        ins("t_iqc_defect_report", **dict(dict(cl, iqc_defect_report_id=i), **kw))
    iqc(17000, part_id=44, part_factory_code="FAC02")
    iqc(17001, part_factory_code="fac01")
    iqc(17002, part_factory_code="FAC01 ")
    iqc(17003, part_factory_code="")
    iqc(17004, i_factory_code="fac01", part_id=44, part_factory_code="FAC02")
    mk = dict(open_claim_date="2026-09-21", material_master_id=40, ng_qty=1, i_state="RUNNING")
    ins("t_market_defect", **dict(mk, market_defect_id=17010, partner_code_id=60, partner_factory_code=None))
    ins("t_market_defect", **dict(mk, market_defect_id=17011, partner_code_id=None, partner_factory_code=None))
    ins("t_market_defect", **dict(mk, market_defect_id=17012, material_master_id=44, material_factory_code="FAC02",
                                  partner_code_id=62, partner_factory_code="FAC02"))
    ins("t_pqc_defect", i_pqc_defect_id=17020, i_defect_date="2026-09-21", i_material_defect_id=40, i_supplier_id=62,
        i_supplier_factory_code="FAC02", i_defect_qty=1, i_state="RUNNING")


def seed_sort(db, fac):
    """6800 qty 100 sorted -5 (sorted am) ; 6801 qty NULL sorted 50 ; 6802 qty 100 sorted 0."""
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731
    for iid, qty, sq in ((6800, 100, -5), (6801, None, 50), (6802, 100, 0)):
        gid = iid + 500
        ins("t_md_good_receipt_plan", i_gr_plan_id=gid, gr_no="GR%d" % gid, gr_type="D020001", material_id=40,
            i_state="RUNNING")
        ins("t_md_purchase_gr_plan", i_gr_plan_id=gid, supplier_id=60, pur_order_no="PUR%d" % gid)
        ins("t_inspection_gr_result", inspection_id=iid, inspection_time="2026-09-17 03:00",
            i_dte_log_i="2026-09-17 01:00", qty=qty, sample_qty=5, ng_qty=0, qc_result=PASS, i_state="RUNNING")
        ins("t_inspection_gr_plan_result", inspection_id=iid, i_gr_plan_id=gid, action=SORTING, app_status=APPROVED,
            sorted_qty=sq)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_container(cname, check):
            return
        T = "raw_tms_20260918"
        lr.psql("CREATE DATABASE %s" % T)
        sql_semantics(T)
        load_fixture(cname, T, check)
        seed(T, "FAC01")
        bc.build_db(T, "FAC01")
        e0, st0, _l = check_logged(T, "FAC01")
        check("nen sach %s" % [x[:160] for x in e0][:3], e0 == [])
        base = cross(st0)
        srt0 = st0.get("inspection_sorted")

        seed_t(T, "FAC01")
        seed_sort(T, "FAC01")
        bc.build_db(T, "FAC01")
        q = lambda s: lr.psql(s, T)  # noqa: E731
        e, st, logs = check_logged(T, "FAC01")
        check("--check sau seed tester sach (chi log) %s" % [x[:200] for x in e][:3], e == [])
        c = cross(st)
        z = dict(other=0, other_edge=0, null_code=0, null_edge=0, odd_code=0, odd_edge=0)

        def delta(k):
            a, b = c.get(k) or z, base.get(k) or z
            return {x: a[x] - b[x] for x in z}
        # canh that cua chinh cac phieu 17xxx (so voi other_edge / null_edge)
        edges = q("SELECT string_agg(f.source || ':' || f.src_id, ',' ORDER BY f.source, f.src_id) FROM "
                  "mes_core.fact_quality_claim f WHERE f.src_id BETWEEN 17000 AND 17099 AND coalesce((%s), false)"
                  % dict((r, bc._kg_sub(w, "f")) for r, _f, _p, w in bc.KG_EDGE_SUM
                         if r in bc.KG_REL_CLAIM_MAINT)["khieu_nai"])
        print("GHI CHU  phieu 17xxx thanh canh: %s" % edges)
        check("canh that: iqc 17000, market 17012, pqc 17020 (khong 17001-17004, 17010) %s" % edges,
              edges == ["iqc:17000,market:17012,pqc:17020"])
        # B40g6(2): chu thuong / dau cach / rong la ma LECH DANG (dem rieng), chi 17000 (FAC02) la nha may khac
        check("iqc: +1 khac (17000 FAC02, 1 canh), +3 lech dang (17001 chu thuong, 17002 dau cach, 17003 rong, 0 canh); "
              "17004 khong vao %s" % delta("FAC01|iqc"),
              delta("FAC01|iqc") == dict(other=1, other_edge=1, null_code=0, null_edge=0, odd_code=3, odd_edge=0))
        check("market: +1 khac (17012 dem MOT lan du ca vat tu + doi tac), 1 canh; +1 NULL (17010) 0 canh %s"
              % delta("FAC01|market"), delta("FAC01|market") == dict(other=1, other_edge=1, null_code=1, null_edge=0,
                                                                      odd_code=0, odd_edge=0))
        check("pqc: +1 khac (NCC FAC02) 1 canh %s" % delta("FAC01|pqc"),
              delta("FAC01|pqc") == dict(other=1, other_edge=1, null_code=0, null_edge=0, odd_code=0, odd_edge=0))
        check("khong dong nha may 'fac01' / FAC02 trong cross %s" % sorted(c), all(k.startswith("FAC01|") for k in c))
        in_core = q("SELECT count(*) FROM mes_core.fact_quality_claim WHERE src_id = 17004")
        check("phieu i_factory_code 'fac01' cung khong vao core (hai ben nhat quan) %s" % in_core, in_core == ["0"])

        # hao hut: sorted am / qty NULL / sorted 0
        srt = st.get("inspection_sorted") or (None, "x", None)
        print("GHI CHU  hao hut nen %s -> sau %s; bad %s" % (srt0, srt, st.get("inspection_sorted_bad")))
        check("hao hut: +3 lo co sorted (6800, 6801, 6802) %s" % (srt,), srt[0] == srt0[0] + 3)
        # B40g6(3): 6800 sorted -5 KHONG cong (dem rieng); 6801 qty NULL -> sum bo qua (dem rieng); 6802: 100
        check("hao hut: tong +100 (sorted am bo khoi tong, qty NULL roi khoi sum) %s" % (srt,),
              float(srt[1]) - float(srt0[1]) == 100)
        check("hao hut: +1 lo sorted_qty < 0 (6800), +1 lo qty NULL (6801) dem rieng %s / %s"
              % (st.get("inspection_sorted_negative"), st.get("inspection_sorted_qty_null")),
              st.get("inspection_sorted_negative") == (st0.get("inspection_sorted_negative") or 0) + 1
              and st.get("inspection_sorted_qty_null") == (st0.get("inspection_sorted_qty_null") or 0) + 1)
        check("hao hut: sorted > qty khong tang (6801 qty NULL khong dem) %s" % (srt,), srt[2] == srt0[2])
        check("lo qty NULL / sorted am KHONG vao danh sach khong huu han %s" % st.get("inspection_sorted_bad"),
              not any(x in (st.get("inspection_sorted_bad") or []) for x in ("6800", "6801", "6802")))
        hl = [m for _lv, m in logs if "hao hut sau sorting" in m]
        check("log hao hut 1 dong, khong NaN / Infinity %s" % hl,
              len(hl) == 1 and "NaN" not in hl[0] and "Infinity" not in hl[0])
        # B40g6(3)(4): dong hao hut noi ro so lo bo / khong cong; them dong INFO rieng cho sorted_qty < 0
        check("log hao hut ghi so lo sorted_qty < 0 va qty NULL %s" % hl,
              len(hl) == 1 and "lo sorted_qty < 0;" in hl[0] and "lo qty NULL khong cong" in hl[0])
        check("log INFO rieng lo sorted_qty < 0", any(lv == logging.INFO and "lo sorted_qty < 0 (so MES giu nguyen"
                                                          in m for lv, m in logs))
        neg = q("SELECT count(*) FROM mes_core.fact_inspection WHERE sorted_qty < 0")
        print("GHI CHU  lo sorted_qty < 0 trong kho: %s — --check log rieng tu B40g6" % neg)
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])


if __name__ == "__main__":
    if docker_ok():
        docker_part()
    else:
        check("docker co san", False)
    print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, n))
    sys.exit(1 if fails else 0)
