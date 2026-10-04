# -*- coding: utf-8 -*-
"""B40d1 (N9) — canh ncc_dat_mua: NCC -> vat tu theo NGAY DAT tu raw t_md_purchase_order(_detail).

  * Phan thuan: khai KG_RELS / TIME / DAILY / NO_SHIFT / N_ROWS (don vi = dong PO mua, KHONG phai so luong); ngay dat
    cua core_98_kg_n7 GIONG HET PUR_DATE; build doc :pur_filter; phep tinh lai (_kg_pur_src_sql) KHONG dung lai
    PUR_FILTER / PUR_DATE (sua mot ben thi lech); pur_filter DJVN co moc go-live, TMS khong; docs co canh moi.
  * Docker: fixture TMS (don 17000..17006, dong 17100..17111) ra dung 5 canh tinh tay, --check sach, stats kg_pur dung
    tinh tay; DJVN cat don truoc go-live. Dot bien phai bi --check bat: bo loc DELETED, sai chieu canh, bo ma nha may
    khi noi NCC, n_rows + 1.

Container tam sun_test_<ngau nhien>, thu muc SQL dot bien qua mkdtemp (xoa bang chinh bien do). Khong dung sun_dw,
khong goi Groq / MES.
Chay: python tests/test_build_core_kg_b40d1.py (tu Backend).
"""
import io
import logging
import os
import secrets
import shutil
import sys
import tempfile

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
N7 = "core_98_kg_n7.sql"
# Tinh tay tu seed_pur: (NCC, vat tu, ngay dat, n_rows)
WANT = ["60:40:2026-09-20:2", "60:40:2026-09-21:1", "60:41:2026-09-20:1", "60:43:2026-09-24:1", "61:41:2026-09-22:1"]
WANT_PUR = dict(base=9, no_date=1, no_partner=1, no_material=1, ok=6, orphan=1, deleted=2, before_go_live=0, due=5,
                due_bad=1, due_before=1, edge_rows=6)


def check(name, cond):
    global fails, n
    n += 1
    print(("DAT  " if cond else "SAI  ") + name)
    if not cond:
        fails += 1


# ---- phan thuan
check("KG_RELS co (partner, ncc_dat_mua, material), dung mot chieu",
      ("partner", "ncc_dat_mua", "material") in bc.KG_RELS
      and [x for x in bc.KG_RELS if x[1] == "ncc_dat_mua"] == [("partner", "ncc_dat_mua", "material")])
check("ncc_dat_mua: su_kien, muc ngay, KHONG ca, khong level, khong cong nguoc (chua co fact PO mua)",
      bc.KG_REL_TIME.get("ncc_dat_mua") == "su_kien" and "ncc_dat_mua" in bc.KG_REL_DAILY
      and "ncc_dat_mua" in bc.KG_REL_NO_SHIFT and bc.KG_REL_PUR == ("ncc_dat_mua",)
      and "ncc_dat_mua" not in bc.KG_REL_LEVEL and "ncc_dat_mua" not in bc.KG_REL_SHIFT_OPTIONAL
      and not [x for x in bc.KG_EDGE_SUM if x[0] == "ncc_dat_mua"])
_u = bc.KG_REL_N_ROWS.get("ncc_dat_mua", "")
check("mo ta n_rows cho chatbot: dong PO mua theo ngay dat, KHONG phai so luong, ngay hen ve chua co",
      _u.startswith("so dong PO mua") and "NGAY DAT" in _u and "KHONG phai so luong dat" in _u
      and "KHONG lay n_rows" in _u and "ngay hen ve" in _u)
_sql = open(os.path.join(bc.SQL_DIR, N7), encoding="utf-8").read()
_code = "\n".join(ln.split("--", 1)[0] for ln in _sql.splitlines())
check("core_98_kg_n7: ngay dat GIONG HET PUR_DATE, loc bang :pur_filter, rel / time_kind dung",
      bc.PUR_DATE in _code and "WHERE :pur_filter" in _code and "'ncc_dat_mua'::text" in _code
      and "'su_kien'::text" in _code)
check("core_98_kg_n7: noi NCC / vat tu / don theo (id, nha may)",
      "p.i_factory_code = h.vendor_factory_code" in _code and "m.i_factory_code = d.material_factory_code" in _code
      and "h.i_factory_code = d.purchase_order_factory_code" in _code)
check("core_98_kg_n7 chay sau n6, truoc core_99",
      [os.path.basename(f) for f in bc.sql_files()].index(N7) == [os.path.basename(f) for f in bc.sql_files()].index(
          "core_98_kg_n6.sql") + 1)
_low = _sql.lower()
check("core_98_kg_n7 khong nhac cot cam (gia / duyet / lien lac)",
      not [c for c in bc.FORBIDDEN_COLUMNS if c in _low] and "i_quantity" not in _low)
_src = bc._kg_pur_src_sql("FAC01")
check("tinh lai doc lap: khong dung lai PUR_FILTER / PUR_DATE, bo DELETED o ca don lan dong",
      bc.PUR_FILTER not in _src and bc.PUR_DATE not in _src and "d.i_state NOT IN ('DELETED')" in _src
      and "h.i_state NOT IN ('DELETED')" in _src)
check("pur_filter: TMS khong moc, DJVN cat theo ngay dat tu 2026-06-01",
      bc.pur_filter("FAC01") == bc.PUR_FILTER and "DATE '2026-06-01'" in bc.pur_filter("DJVN1")
      and bc.PUR_DATE in bc.pur_filter("DJVN1") and "DATE '2026-06-01'" in bc._kg_pur_src_sql("DJVN1"))
try:
    bc.pur_filter("FAC02")
    _bad = False
except bc.CoreError:
    _bad = True
check("pur_filter ma nha may la -> CoreError", _bad)
_doc = open(os.path.join(BACKEND, "..", "docs", "kho-du-lieu-MES.md"), encoding="utf-8").read()
check("docs: canh ncc_dat_mua + tact_chuan chua dung (CAN HOI)", "`ncc_dat_mua`" in _doc and "`tact_chuan`" in _doc)


def seed_pur(db, fac):
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731

    def po(i, vendor, date, due=None, state="RUNNING", **kw):
        ins("t_md_purchase_order", **dict(dict(i_purchase_order_id=i, i_vendor_id=vendor, i_purchase_order_date=date,
                                               i_request_delivery_date=due, i_state=state), **kw))

    def det(i, order, mat, state="RUNNING", **kw):
        ins("t_md_purchase_order_detail", **dict(dict(i_purchase_order_detail_id=i, i_purchase_order_id=order,
                                                      i_material_master_id=mat, i_quantity=10, i_state=state), **kw))
    po(17000, 60, "2026-09-20", "2026-09-25")
    det(17100, 17000, 40)
    det(17101, 17000, 40)            # cung ngay cung vat tu -> n_rows 2
    det(17102, 17000, 41)
    det(17111, 17000, 40, material_factory_code="FAC02")   # vat tu nha may khac -> khong canh
    po(17001, 60, "2026-09-21", "")
    det(17103, 17000 + 1, 40)
    po(17002, 61, "2026-09-20", state="DELETED")
    det(17104, 17002, 40)            # dong song tren don DELETED -> khong canh
    po(17003, 61, "2026-09-22", "Mon Jun 30 2025 00:00:00 GMT+0700 (GMT+07:00)")
    det(17105, 17003, 40, state="DELETED")
    det(17106, 17003, 41)
    po(17004, 60, "2026-09-23", vendor_factory_code="FAC02")  # NCC 60 khong co o FAC02 -> khong canh
    det(17107, 17004, 40)
    po(17005, 60, "abc")             # ngay dat rac -> khong canh
    det(17108, 17005, 40)
    po(17006, 60, "2026-09-24", "2026-09-01")   # hen truoc ngay dat: chi dem
    det(17109, 17006, 43)
    det(17110, 17999, 40)            # dong khong co don


def edges(db):
    return lr.psql("SELECT coalesce(string_agg(src_id || ':' || dst_id || ':' || first_date || ':' || n_rows, ',' "
                   "ORDER BY src_id, dst_id, first_date), '') FROM mes_core.kg_edge WHERE rel = 'ncc_dat_mua'", db)[0]


def mutated(pairs):
    """Thu muc SQL tam (mkdtemp) = ban sao SQL_DIR voi core_98_kg_n7 bi thay chuoi; tra duong dan (nguoi goi xoa)."""
    t = tempfile.mkdtemp(prefix="b40d1_sql_")
    for f in bc.sql_files():
        shutil.copy(f, t)
    p = os.path.join(t, N7)
    s = open(p, encoding="utf-8").read()
    for a, b in pairs:
        if a not in s:
            raise AssertionError("khong tim thay chuoi dot bien: %r" % a)
        s = s.replace(a, b)
    with open(p, "w", encoding="utf-8") as f:
        f.write(s)
    return t


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_container(cname, check):
            return
        T, D = "raw_tms_20260918", "raw_djvn_20260918"
        for db, fac in ((T, "FAC01"), (D, "DJVN1")):
            lr.psql("CREATE DATABASE %s" % db)
            load_fixture(cname, db, check)
            seed(db, fac)
        seed_pur(T, "FAC01")
        ins = lambda t, **kw: insert(D, t, "DJVN1", **kw)  # noqa: E731
        ins("t_md_purchase_order", i_purchase_order_id=17000, i_vendor_id=60, i_purchase_order_date="2026-05-20",
            i_state="RUNNING")
        ins("t_md_purchase_order", i_purchase_order_id=17001, i_vendor_id=60, i_purchase_order_date="2026-06-02",
            i_state="RUNNING")
        for i, o in ((17100, 17000), (17101, 17001)):
            ins("t_md_purchase_order_detail", i_purchase_order_detail_id=i, i_purchase_order_id=o,
                i_material_master_id=40, i_state="RUNNING")
        bc.build_db(T, "FAC01")
        bc.build_db(D, "DJVN1")

        check("TMS canh ncc_dat_mua dung tinh tay %s" % edges(T), edges(T) == ",".join(WANT))
        r = lr.psql("SELECT count(*) FILTER (WHERE first_date IS DISTINCT FROM last_date OR shift IS NOT NULL OR "
                    "shift_defaulted IS DISTINCT FROM false OR level IS NOT NULL OR time_kind <> 'su_kien' OR "
                    "src_type <> 'partner' OR dst_type <> 'material') FROM mes_core.kg_edge WHERE rel = 'ncc_dat_mua'",
                    T)[0]
        check("canh muc ngay: first = last, khong ca, khong level, su_kien, partner -> material (%s lech)" % r, r == "0")
        st = {}
        e = bc.check_db(T, "FAC01", st)
        check("--check TMS sach %s" % [x[:200] for x in e][:3], e == [])
        check("stats kg_pur dung tinh tay %s" % st.get("kg_pur"), st.get("kg_pur") == WANT_PUR)
        _kd = (st.get("kg_daily") or {}).get("FAC01|ncc_dat_mua")
        check("stats kg_daily ncc_dat_mua: 5 canh / 6 dong / 4 ngay %r" % (_kd,), _kd == (5, 6, 4, 0))
        check("dem canh core = tinh lai", (st.get("kg_edges") or {}).get("partner|ncc_dat_mua|material") == 5
              == (st.get("kg_edges_src") or {}).get("partner|ncc_dat_mua|material"))
        check("DJVN chi con don sau go-live %s" % edges(D), edges(D) == "60:40:2026-06-02:1")
        sd = {}
        e = bc.check_db(D, "DJVN1", sd)
        check("--check DJVN sach %s" % [x[:200] for x in e][:3], e == [])
        check("DJVN stats: 1 dong truoc go-live %s" % sd.get("kg_pur"),
              (sd.get("kg_pur") or {}).get("before_go_live") == 1 and (sd.get("kg_pur") or {}).get("ok") == 1)

        # ---- dot bien 1: bo loc DELETED cua build (PUR_FILTER) -> canh tu don / dong DELETED
        f0 = bc.PUR_FILTER
        try:
            bc.PUR_FILTER = "true"
            bc.build_db(T, "FAC01")
        finally:
            bc.PUR_FILTER = f0
        e = bc.check_db(T, "FAC01")
        check("dot bien bo DELETED: canh thua (%s)" % edges(T), edges(T) != ",".join(WANT))
        check("dot bien bo DELETED -> --check SAI lech tinh lai %s" % [x[:160] for x in e][:2],
              any("ncc_dat_mua" in x and "canh" in x for x in e))

        # ---- dot bien 2: sai chieu canh (material -> partner)
        t = mutated([("'partner'::text,\n       q.pa::bigint,\n       'ncc_dat_mua'::text,\n       'material'::text,\n"
                      "       q.mt::bigint,",
                      "'material'::text,\n       q.mt::bigint,\n       'ncc_dat_mua'::text,\n       'partner'::text,\n"
                      "       q.pa::bigint,")])
        try:
            bc.build_db(T, "FAC01", sql_dir=t)
        finally:
            shutil.rmtree(t)
        e = bc.check_db(T, "FAC01")
        check("dot bien sai chieu -> --check SAI quan he la %s" % [x[:160] for x in e][:2],
              any("quan he la material ncc_dat_mua partner" in x for x in e))

        # ---- dot bien 3: noi NCC bo ma nha may -> don ghi NCC 60 cua FAC02 lot thanh canh 60 -> 40 ngay 23/09
        t = mutated([(" AND p.i_factory_code = h.vendor_factory_code", "")])
        try:
            bc.build_db(T, "FAC01", sql_dir=t)
        finally:
            shutil.rmtree(t)
        check("dot bien sai nha may: canh 23/09 lot vao (%s)" % edges(T), "60:40:2026-09-23:1" in edges(T))
        e = bc.check_db(T, "FAC01")
        check("dot bien sai nha may -> --check SAI %s" % [x[:160] for x in e][:2],
              any("ncc_dat_mua" in x for x in e) and any("2026-09-23" in x for x in e))

        # ---- dot bien 4: n_rows + 1 tren ban dung dung
        bc.build_db(T, "FAC01")
        lr.psql("UPDATE mes_core.kg_edge SET n_rows = n_rows + 1 WHERE rel = 'ncc_dat_mua' AND src_id = 61", T)
        e = bc.check_db(T, "FAC01")
        check("dot bien n_rows + 1 -> --check SAI %s" % [x[:160] for x in e][:2],
              any("kg_edge lech phep tinh lai" in x and "ncc_dat_mua" in x for x in e))

        # ---- dot bien 5: phep tinh lai bo loc DELETED -> cung phai lech (hai ben doc lap)
        bc.build_db(T, "FAC01")
        src0 = bc._kg_pur_src_sql
        try:
            bc._kg_pur_src_sql = lambda f: src0(f).replace("d.i_state NOT IN ('DELETED') AND ", "")
            e = bc.check_db(T, "FAC01")
        finally:
            bc._kg_pur_src_sql = src0
        check("dot bien tinh lai bo DELETED dong -> --check SAI %s" % [x[:160] for x in e][:2],
              any("ncc_dat_mua" in x for x in e))
        check("tra lai -> --check sach", bc.check_db(T, "FAC01") == [])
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
