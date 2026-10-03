# -*- coding: utf-8 -*-
"""B09c2b2 (tester) — fact_stock_month: scope warehouse / maintenance lay ma DANH MUC qua material_id, line / supplier
giu chuoi raw. Ca co tinh lam hong:
  material_id rong ('') / NULL / co khoang trang cuoi; hai ma song; hai ma song chi khac hoa/thuong; chi con dong
  DELETED (hai ma); ma DELETED doi ma; danh muc chi co o nha may khac; raw ghi khac hoa/thuong cua ma danh muc;
  line / gia cong co material_id tro sang vat tu khac -> giu chuoi raw.
Moi ca: so khong mat (tong theo scope = raw), --check sach, stats stock_dm_*. Dot bien core_70 (bo uu tien dong
song, bo loc nha may, upper()) -> --check SAI.

Chay:  python tests/test_build_core_stock_dm_b09c2b2_tester.py   (tu thu muc Backend). Khong goi Groq / MES.
Container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa qua dung bien do.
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

from _fact_base import DB, ENV_KEYS, IMAGE, docker_ok, insert, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
T = bc.STOCK_TABLE
SQL70 = "core_70_stock.sql"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def serr(errs):
    return [x for x in errs if T in x]


def ins(t, fac="FAC01", **kw):
    insert(DB, t, fac, **kw)


def cat(mid, code, state="RUNNING", fac="FAC01"):
    cat.n += 1
    ins("t_md_material_master", fac, i_material_master_id=500 + cat.n, i_code=code, i_name=code, i_state=state,
        i_material_id=mid)


cat.n = 0


def wh(sid, mid, code, q, month="2026-08"):
    ins(bc.STOCK_SOURCE["warehouse"], stock_closing_report_closing_qty_id=sid, month=month, material_id=mid,
        material_code=code, material_desc=code, unit_id="EA", closing_qty=q, stock="WH1", label_no="T%d" % sid,
        i_state="RUNNING")


def mt(sid, mid, code, q):
    ins(bc.STOCK_SOURCE["maintenance"], maintenance_stock_closing_report_closing_qty_id=sid, month="2026-08",
        material_id=mid, material_code=code, material_desc=code, unit_id="EA", closing_qty=q, stock="MT1",
        i_state="RUNNING")


def seed():
    cat("R1", "A1")
    cat("R2", "X INDB")
    cat("R3", "C1")
    cat("R3", "C2")                     # hai ma song
    cat("R4", "D1")
    cat("R4", "D0", "DELETED")          # ma DELETED doi ma -> uu tien dong song
    cat("R5", "E1", "DELETED")
    cat("R5", "E2", "DELETED")          # chi DELETED, hai ma -> khong ma
    cat("R6", "AB")
    cat("R6", "ab")                     # hai ma song chi khac hoa/thuong -> khong gop, khong ma
    cat("R7", "G1", fac="DJVN1")        # chi o nha may khac
    cat("R10", "L1")
    wh(7001, "R1", "a1-raw", 1)
    wh(7002, "R2", "X IndB", 2)
    wh(7003, "R2", "x indb", 3)
    wh(7004, "R3", "C1", 4)
    wh(7005, "R4", "D0", 5)
    wh(7006, "R5", "E1", 6)
    wh(7007, "R6", "AB", 7)
    wh(7008, "R7", "G1", 8)
    wh(7009, "", "P", 9)
    wh(7010, "", "Q", 10)
    wh(7011, None, "N", 11)
    wh(7012, "R1 ", "A1", 12)
    # ranh gioi nam: 2025-12 / 2026-01 cung vat tu
    wh(7013, "R2", "X IndB", 13, month="2025-12")
    wh(7014, "R2", "X INDB", 14, month="2026-01")
    mt(7101, "R2", "x IndB", 1)
    mt(7102, "", "M", 2)
    mt(7103, "R3", "C2", 3)
    # line / gia cong: material_id tro sang vat tu khac (R10 = 'L1', R1 = 'A1') -> giu chuoi raw
    ins(bc.STOCK_SOURCE["line"], line_stock_report_closing_id=7201, month="2026-08", material_id="R10",
        material_code="LRAW", material_desc="l", unit_id="EA", closing_qty=3, line="L01", i_state="RUNNING")
    ins(bc.STOCK_SOURCE["line"], line_stock_report_closing_id=7202, month="2026-08", material_id="R1",
        material_code="a1-line", material_desc="l", unit_id="EA", closing_qty=4, line="L01", i_state="RUNNING")
    ins(bc.STOCK_SOURCE["supplier"], supplier_stock_report_closing_id=7301, month="2026-08", material_id="R10",
        material_code="SRAW", material_desc="s", unit_id="EA", closing_qty=5, supplier="PT60",
        production_supplier="PT60", lot_no="L1", i_state="RUNNING", i_dte_log_i="2026-08-31 10:00")


def rows(scope):
    return sorted(lr.psql("SELECT month || '|' || material_code || '|' || closing_qty || '|' || src_rows FROM "
                          "mes_core.%s WHERE scope = %s" % (T, lr._lit(scope)), DB))


def sql_mutant(tmp, name, pairs):
    d = os.path.join(tmp, "sql_" + name)
    shutil.copytree(bc.SQL_DIR, d)
    p = os.path.join(d, SQL70)
    with open(p, encoding="utf-8") as f:
        s = f.read()
    for a, b in pairs:
        check("dot bien %s: tim thay chuoi can thay %r" % (name, a[:60]), a in s)
        s = s.replace(a, b)
    with open(p, "w", encoding="utf-8") as f:
        f.write(s)
    return d


def main():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_b09c2b2t_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        seed()
        bc.build_db(DB, "FAC01")
        w = rows("warehouse")
        want_w = ["2025-12|X INDB|13|1", "2026-01|X INDB|14|1",
                  "2026-08|-|11|1",            # material_id NULL
                  "2026-08|A1|1|1",            # chuoi raw sai, id dung
                  "2026-08|D1|5|1",            # dong song thang dong DELETED
                  "2026-08|X INDB|5|2",        # 'X IndB' + 'x indb' -> ma danh muc, gop
                  "2026-08|id:|19|2",          # material_id '' (P + Q gop — so giu nguyen)
                  "2026-08|id:R1 |12|1",       # khoang trang cuoi: khong noi danh muc, khong doan
                  "2026-08|id:R3|4|1", "2026-08|id:R5|6|1", "2026-08|id:R6|7|1", "2026-08|id:R7|8|1"]
        check("kho: ma danh muc / 'id:' / '-' dung tung ca\n  got  %s\n  want %s" % (w, sorted(want_w)),
              w == sorted(want_w))
        m = rows("maintenance")
        check("bao tri: 'x IndB' -> 'X INDB', '' -> 'id:', R3 hai ma -> 'id:R3' %s" % m,
              m == sorted(["2026-08|X INDB|1|1", "2026-08|id:|2|1", "2026-08|id:R3|3|1"]))
        check("line giu chuoi raw (khong doi sang 'L1' / 'A1') %s" % rows("line"),
              rows("line") == ["2026-08|LRAW|3|1", "2026-08|a1-line|4|1"])
        check("gia cong giu chuoi raw %s" % rows("supplier"), rows("supplier") == ["2026-08|SRAW|5|1"])
        st = {}
        e = bc.check_db(DB, "FAC01", st)
        check("--check sach voi moi ca la %s" % serr(e), serr(e) == [])
        check("stats: kho R3 + R6 co > 1 ma song, bao tri R3; nhom khong ra ma kho 7 (id:, id:R1 , R3, R5, R6, R7, -),"
              " bao tri 2 %s" % ((st.get("stock_dm_many_live"), st.get("stock_dm_no_code")),),
              st.get("stock_dm_many_live") == {"warehouse": 2, "maintenance": 1}
              and st.get("stock_dm_no_code") == {"warehouse": 7, "maintenance": 2})

        # ---- dot bien core_70: --check phai bat (ban chep _DM_MA o --check doc lap voi chuoi trong core_70)
        for name, pairs, hint in (
                ("bo_uu_tien_dong_song", [("THEN min(i_code) FILTER (WHERE i_state <> 'DELETED')\n",
                                           "THEN min(i_code)\n")], "D0"),
                ("bo_loc_nha_may", [("AND dm.i_factory_code = :'factory'", "")], "G1"),
                ("upper_ma", [("coalesce(dm.code, 'id:' || k.material_id, '-') AS material_code",
                               "upper(coalesce(dm.code, 'id:' || k.material_id, '-')) AS material_code")], "ID:"),
                ("bao_tri_chuoi_raw", [("k.material_id, coalesce(dm.code, 'id:' || k.material_id, '-'),",
                                        "k.material_id, k.material_code,")], "x IndB"),
                # line / gia cong bi doi sang ma danh muc (material_id TMS sai o hai bang nay) -> phai SAI
                ("line_theo_danh_muc", [("SELECT 'line'::text, k.month, k.material_id, k.material_code, k.material_desc,",
                                         "SELECT 'line'::text, k.month, k.material_id, coalesce((SELECT min(i_code) "
                                         "FROM public.t_md_material_master x WHERE x.i_material_id = k.material_id), "
                                         "k.material_code), k.material_desc,")], "a1-line"),
                ("gia_cong_theo_danh_muc", [("SELECT 'supplier'::text, k.month, k.material_id, k.material_code,",
                                             "SELECT 'supplier'::text, k.month, k.material_id, coalesce((SELECT "
                                             "min(i_code) FROM public.t_md_material_master x WHERE x.i_material_id = "
                                             "k.material_id), k.material_code),")], "SRAW"),
        ):
            bc.build_db(DB, "FAC01", sql_dir=sql_mutant(tmp, name, pairs))
            e = serr(bc.check_db(DB, "FAC01"))
            check("dot bien core_70 %s -> --check SAI co nhac %r %s" % (name, hint, e),
                  any("lech phep tinh lai doc lap" in x and hint in x for x in e))
        bc.build_db(DB, "FAC01")
        check("dung lai that -> sach", serr(bc.check_db(DB, "FAC01")) == [])
        # Thong tin (khong tinh loi): ma danh muc bat dau 'id:' trung voi khoa du phong cua material_id khac -> gop.
        # Raw 02/10 khong co ma danh muc nao nhu vay.
        cat("R8", "id:R9")
        wh(7015, "R8", "zz", 1)
        wh(7016, "R9", "yy", 2)
        bc.build_db(DB, "FAC01")
        r = lr.psql("SELECT material_code || '|' || closing_qty || '|' || src_rows FROM mes_core.%s WHERE scope = "
                    "'warehouse' AND material_code = 'id:R9'" % T, DB)
        print("  thong tin: ma danh muc 'id:R9' (R8) va material_id R9 khong danh muc -> %s" % r)
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


_ENV0 = {k: os.environ.get(k) for k in ENV_KEYS}
if docker_ok():
    main()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)
restore_env(_ENV0)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
