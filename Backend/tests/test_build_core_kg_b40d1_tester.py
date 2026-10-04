# -*- coding: utf-8 -*-
"""B40d1 — kiem thu doc lap canh ncc_dat_mua (NCC -> vat tu theo ngay dat, PO mua raw).

  * Phan thuan: ma nha may la / chu thuong / rong -> CoreError o pur_filter va _kg_pur_src_sql; _check_kg_pur voi ma la
    chi log, khong ghi stats.
  * Docker (container tam sun_test_<ngau nhien>):
      A  TMS: don HIDDEN (giu — chi bo DELETED), dong DELETED tren don RUNNING, dong RUNNING tren don DELETED
         (i_state NOT NULL trong luoc do), NCC / vat tu khong co danh muc, vat tu ma nha may chu thuong, vat tu HIDDEN trong danh muc, dong
         tro don nha may khac (mo coi), ngay dat NULL / 2026-02-30 / co gio / 20260923 / 2026-9-3 / rong / co dau cach,
         ranh gioi 31/12 – 01/01, gop (NCC, vat tu, ngay) qua HAI don va nhieu dong -> n_rows dung tinh tay.
      B  DJVN: ranh go-live 31/05 (cat) / 01/06 (giu), ngay co dau cach truoc moc, ngay NULL.
      C  t_partner_code lap (60, FAC01) -> --check bao danh muc lap VA lech tinh lai ncc_dat_mua.
      D  t_md_purchase_order lap (id, nha may) ca hai song -> CATALOG_UNIQUE bao; dot bien bo nha may khi noi don.
      E  Cac rel cu: kg_edge (tru ncc_dat_mua) dung voi bo SQL CO core_98_kg_n7 == dung voi bo SQL KHONG co n7.
    Ghi nhan (khong tinh loi): don lap ma mot ban DELETED.

Thu muc SQL tam qua mkdtemp, xoa bang chinh bien do. Khong dung sun_dw, khong goi Groq / MES.
Chay: python tests/test_build_core_kg_b40d1_tester.py (tu Backend).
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
NOTES = []


def check(name, cond):
    global fails, n
    n += 1
    print(("DAT  " if cond else "SAI  ") + name)
    if not cond:
        fails += 1


def note(msg):
    NOTES.append(msg)
    print("GHI  " + msg)


# ---- phan thuan
for bad in ("FAC02", "fac01", "", " FAC01", "DJVN1 "):
    for fn in (bc.pur_filter, bc._kg_pur_src_sql):
        try:
            fn(bad)
            ok = False
        except bc.CoreError:
            ok = True
        check("%s(%r) -> CoreError" % (fn.__name__, bad), ok)
_st = {}
bc._check_kg_pur("raw_tms_20990101", _st, "FAC02")   # ma la: chi log, return truoc moi psql
check("_check_kg_pur ma nha may la -> khong ghi stats kg_pur", "kg_pur" not in _st)


def edges(db):
    # psql -A -t bo dong rong -> chuoi rong thanh danh sach rong
    return (lr.psql("SELECT coalesce(string_agg(src_id || ':' || dst_id || ':' || first_date || ':' || n_rows, ',' "
                    "ORDER BY src_id, dst_id, first_date), '') FROM mes_core.kg_edge WHERE rel = 'ncc_dat_mua'", db)
            or [""])[0]


def other_rels(db):
    return lr.psql("SELECT count(*) || '|' || coalesce(md5(string_agg(concat_ws('|', factory, layer, src_type, src_id, "
                   "rel, dst_type, dst_id, n_rows, first_date, last_date, time_kind, bom_level, shift, shift_defaulted, "
                   "level), ',' ORDER BY concat_ws('|', factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, "
                   "first_date, last_date, time_kind, bom_level, shift, shift_defaulted, level))), '') "
                   "FROM mes_core.kg_edge WHERE rel <> 'ncc_dat_mua'", db)[0]


def new_db(cname, db, fac):
    lr.psql("CREATE DATABASE %s" % db)
    load_fixture(cname, db, check)
    seed(db, fac)


def po(db, fac, i, vendor, date, state="RUNNING", **kw):
    insert(db, "t_md_purchase_order", fac, **dict(dict(i_purchase_order_id=i, i_vendor_id=vendor,
                                                       i_purchase_order_date=date, i_state=state), **kw))


def det(db, fac, i, order, mat, state="RUNNING", **kw):
    insert(db, "t_md_purchase_order_detail", fac, **dict(dict(i_purchase_order_detail_id=i, i_purchase_order_id=order,
                                                              i_material_master_id=mat, i_quantity=10,
                                                              i_state=state), **kw))


# Tinh tay ca A (TMS)
WANT_A = ["60:40:2025-12-31:1", "60:40:2026-01-01:1", "60:40:2026-09-23:4", "60:42:2026-09-22:1",
          "61:41:2026-09-20:1", "61:43:2026-09-21:1"]


def seed_a(db):
    f = "FAC01"
    po(db, f, 18000, 60, "2025-12-31")
    det(db, f, 18100, 18000, 40)
    det(db, f, 18119, 18000, 41, material_factory_code="fac01")    # ma nha may chu thuong -> khong noi vat tu
    det(db, f, 18120, 18000, 40, purchase_order_factory_code="FAC02")  # tro don nha may khac -> mo coi
    po(db, f, 18001, 60, "2026-01-01")
    det(db, f, 18101, 18001, 40)                                   # ranh 31/12 – 01/01: hai canh rieng
    po(db, f, 18002, 61, "2026-09-20", state="HIDDEN")              # chi bo DELETED -> don HIDDEN van canh
    det(db, f, 18102, 18002, 41)
    po(db, f, 18003, 61, "2026-09-21")
    det(db, f, 18103, 18003, 41, state="DELETED")                   # dong DELETED tren don RUNNING
    det(db, f, 18104, 18003, 43)
    po(db, f, 18004, 61, "2026-09-21", state="DELETED")
    det(db, f, 18105, 18004, 43)                                    # dong RUNNING tren don DELETED
    po(db, f, 18005, 999, "2026-09-22")                             # NCC khong co danh muc
    det(db, f, 18106, 18005, 40)
    po(db, f, 18006, 60, "2026-09-22")
    det(db, f, 18107, 18006, 999)                                   # vat tu khong co danh muc
    det(db, f, 18108, 18006, 42)                                    # vat tu HIDDEN trong danh muc -> van canh
    for i, d in ((18007, None), (18008, "2026-02-30"), (18011, "2026-09-23T00:00:00"), (18012, "20260923"),
                 (18013, "2026-9-3"), (18014, "")):
        po(db, f, i, 60, d)
        det(db, f, i + 102, i, 40)                                  # ngay dat NULL / rac -> khong canh
    po(db, f, 18009, 60, " 2026-09-23 ")                            # dau cach hai ben -> btrim, gop voi 18010
    det(db, f, 18111, 18009, 40)
    po(db, f, 18010, 60, "2026-09-23")
    for i in (18112, 18113, 18114):
        det(db, f, i, 18010, 40)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_container(cname, check):
            return
        # ---------------- A: TMS
        A = "raw_tms_20260918"
        new_db(cname, A, "FAC01")
        seed_a(A)
        bc.build_db(A, "FAC01")
        check("A canh ncc_dat_mua dung tinh tay: %s" % edges(A), edges(A) == ",".join(WANT_A))
        st = {}
        e = bc.check_db(A, "FAC01", st)
        check("A --check sach %s" % [x[:200] for x in e][:3], e == [])
        kp = st.get("kg_pur") or {}
        check("A stats kg_pur: base 18, no_date 6, no_partner 1, no_material 2, ok 9, orphan 1, deleted 2, "
              "edge_rows 9 (%s)" % kp,
              (kp.get("base"), kp.get("no_date"), kp.get("no_partner"), kp.get("no_material"), kp.get("ok"),
               kp.get("orphan"), kp.get("deleted"), kp.get("edge_rows")) == (18, 6, 1, 2, 9, 1, 2, 9))
        check("A TMS khong moc go-live -> before_go_live 0 (%r)" % kp.get("before_go_live"), kp.get("before_go_live") == 0)
        kd = (st.get("kg_daily") or {}).get("FAC01|ncc_dat_mua")
        check("A kg_daily ncc_dat_mua (canh, dong, ngay) = (6, 9, 6) %r" % (kd,), kd is not None and kd[:3] == (6, 9, 6))

        # ---------------- E: rel cu khong doi khi them n7
        before = other_rels(A)
        t = tempfile.mkdtemp(prefix="b40d1t_sql_")
        try:
            for fp in bc.sql_files():
                if os.path.basename(fp) != N7:
                    shutil.copy(fp, t)
            bc.build_db(A, "FAC01", sql_dir=t)
        finally:
            shutil.rmtree(t)
        after = other_rels(A)
        check("E bo SQL khong n7: khong canh ncc_dat_mua (%r)" % edges(A), edges(A) == "")
        check("E kg_edge cac rel khac giong het co / khong n7 (%s vs %s)" % (before, after),
              before == after and not before.startswith("0|"))

        # ---------------- D2: dot bien bo nha may khi noi dong -> don: dong 18120 (don FAC02) lot vao 18000
        t = tempfile.mkdtemp(prefix="b40d1t_sql_")
        try:
            for fp in bc.sql_files():
                shutil.copy(fp, t)
            p = os.path.join(t, N7)
            s = open(p, encoding="utf-8").read()
            a = " AND h.i_factory_code = d.purchase_order_factory_code"
            check("D2 tim thay chuoi dot bien", a in s)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(s.replace(a, ""))
            bc.build_db(A, "FAC01", sql_dir=t)
        finally:
            shutil.rmtree(t)
        check("D2 dot bien: canh 31/12 thanh n_rows 2 (%s)" % edges(A), "60:40:2025-12-31:2" in edges(A))
        e = bc.check_db(A, "FAC01")
        check("D2 dot bien bo nha may noi don -> --check SAI ncc_dat_mua %s" % [x[:160] for x in e][:2],
              any("ncc_dat_mua" in x for x in e))

        # ---------------- B: DJVN ranh go-live
        B = "raw_djvn_20260918"
        new_db(cname, B, "DJVN1")
        f = "DJVN1"
        po(B, f, 18000, 60, "2026-05-31")
        det(B, f, 18100, 18000, 40)
        po(B, f, 18001, 60, "2026-06-01")
        det(B, f, 18101, 18001, 40)
        po(B, f, 18002, 60, None)
        det(B, f, 18102, 18002, 40)
        po(B, f, 18003, 60, "2026-05-31 ")
        det(B, f, 18103, 18003, 40)
        bc.build_db(B, "DJVN1")
        check("B DJVN chi giu 01/06 (%s)" % edges(B), edges(B) == "60:40:2026-06-01:1")
        sd = {}
        e = bc.check_db(B, "DJVN1", sd)
        check("B --check DJVN sach %s" % [x[:200] for x in e][:3], e == [])
        kp = sd.get("kg_pur") or {}
        check("B stats: before_go_live 2 (31/05 va '31/05 '), no_date 1, ok 1, base 2 (%s)" % kp,
              (kp.get("before_go_live"), kp.get("no_date"), kp.get("ok"), kp.get("base")) == (2, 1, 1, 2))

        # ---------------- C: t_partner_code lap
        C = "raw_tms_20260919"
        new_db(cname, C, "FAC01")
        insert(C, "t_partner_code", "FAC01", i_partner_code_id=60, i_code="PT60", i_national_name="Cong ty A",
               i_english_name="A Co", i_type="D028001", i_trade_type="D029001", i_state="RUNNING")
        po(C, "FAC01", 18000, 60, "2026-09-20")
        det(C, "FAC01", 18100, 18000, 40)
        bc.build_db(C, "FAC01")
        check("C NCC lap -> core nhan doi n_rows (%s)" % edges(C), edges(C) == "60:40:2026-09-20:2")
        e = bc.check_db(C, "FAC01")
        check("C --check bao danh muc t_partner_code lap", any("t_partner_code" in x and "lap" in x for x in e))
        check("C --check bao lech tinh lai ncc_dat_mua", any("ncc_dat_mua" in x for x in e))

        # ---------------- D: don PO mua lap (id, nha may)
        D = "raw_tms_20260920"
        new_db(cname, D, "FAC01")
        po(D, "FAC01", 18000, 60, "2026-09-20")
        po(D, "FAC01", 18000, 60, "2026-09-20")              # lap ca hai song
        det(D, "FAC01", 18100, 18000, 40)
        po(D, "FAC01", 18001, 60, "2026-09-21")
        po(D, "FAC01", 18001, 60, "2026-09-21", state="DELETED")   # lap, mot ban DELETED
        det(D, "FAC01", 18101, 18001, 41)
        bc.build_db(D, "FAC01")
        check("D canh: don lap song nhan doi, don lap co ban DELETED khong (%s)" % edges(D),
              edges(D) == "60:40:2026-09-20:2,60:41:2026-09-21:1")
        sd = {}
        e = bc.check_db(D, "FAC01", sd)
        dup = (sd.get("catalog_dup") or {}).get("t_md_purchase_order")
        check("D --check bao t_md_purchase_order lap %r %s" % (dup, [x[:160] for x in e if "purchase_order" in x][:2]),
              dup is not None and any("t_md_purchase_order" in x and "lap" in x for x in e))
        if dup and dup[0] == 2:
            note("D: CATALOG_UNIQUE dem ca ban DELETED (18001) la khoa lap — core loc h.i_state <> 'DELETED' nen "
                 "canh KHONG nhan doi; theo nguyen tac B38e (CATALOG_ROW_FILTER) day la SAI oan")
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])


if __name__ == "__main__":
    if docker_ok():
        docker_part()
    else:
        check("docker co san", False)
    for m in NOTES:
        print("GHI NHAN: " + m)
    print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, n))
    sys.exit(1 if fails else 0)
