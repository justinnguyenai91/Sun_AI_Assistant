# -*- coding: utf-8 -*-
"""B09c2a (chu SP 01-02/10): fact_stock_period — bien dong ton kho theo ky INVENTORY x vat tu, 10 cot nhu
/stock-closing-report, tu t_stock_movement_adjustment_history cat theo gio dong ky.

Ca: (s) tinh: bang trong FACT_TABLES / ALL_TABLES, luat moc rieng, cot ten giong doi_chieu_ky.COT_KHO / check_api,
--check khong doc core_75; (a) FAC01: du ma D026001/010/002/011/012/013/008/007/009 +-0/006 +- (co DELETED)/003/004/005/
014, ky dau (start_known false, month_start 0), gap khac 0, RETURN am (giu so, chi log), dong dung end_utc thuoc ky sau,
ky PRODUCTION cung thang khong nhan dong, ky chua dong / truoc ky dau khong vao, vat tu theo nhan / ke hoach / '-',
ton nhieu don vi chi log, --check sach; (b) dot bien core_75 (bo DELETED, <= end_utc, D026008 vao gr_to_wh, bo loc
INVENTORY, ton chot lay thang truoc) va dot bien ANH_XA phia --check -> SAI; sua tay / xoa dong core -> SAI;
(c) ma la -> SAI, D026014 khong.

Chay:  python tests/test_build_core_stock_period.py   (tu thu muc Backend). Khong goi Groq / MES.
Container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa qua dung bien do.
"""
import io
import logging
import os
import re
import secrets
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import check_api as ca  # noqa: E402
from app.dw import doi_chieu_ky as dk  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _fact_base import DB, ENV_KEYS, IMAGE, docker_ok, insert, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
T = bc.STOCK_PERIOD_TABLE
SQL75 = "core_75_stock_period.sql"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def perr(errs):
    return [x for x in errs if T in x]


# --------------------------------------------------------------------------- (s) tinh, khong can docker
check("(s) bang trong FACT_TABLES / ALL_TABLES, luat moc rieng (GO_LIVE_OWN)",
      T == "fact_stock_period" and T in bc.FACT_TABLES and T in bc.ALL_TABLES and T in bc.GO_LIVE_OWN
      and T not in bc.GO_LIVE_CUT and T not in bc.FACT_SOURCE)
check("(s) cot kho = doi_chieu_ky.COT_KHO = check_api.STOCK_PERIOD_COLS, theo thu tu cot API",
      tuple(dk.COT_KHO.values()) == bc.STOCK_PERIOD_QTY and dict(dk.COT_KHO) == dict(ca.STOCK_PERIOD_COLS)
      and tuple(dk.COT_KHO) == dk.COLS_API)
check("(s) NOT NULL moi o so + khoa + start_known",
      set(bc.FACT_NOT_NULL[T]) >= set(bc.STOCK_PERIOD_QTY) | {"month", "material_code", "src_rows", "start_known"})
check("(s) D026014 trong BO_QUA, khong trong ANH_XA", "D026014" in dk.BO_QUA and "D026014" not in dk.ANH_XA)
_st = re.sub(r"\s+", " ", dk.sql_ton_dm("mes_core", "2026-07"))
check("(s) doi_chieu_ky: ton chot theo ma danh muc qua material_id, khong upper(), khong chuoi material_code %s" % _st,
      "dm.i_material_id = s.material_id" in _st and "upper(" not in _st.lower()
      and "material_code" not in _st and "s.month = '2026-07'" in _st)
_names = set(bc._check_stock_period.__code__.co_names)
check("(s) --check tinh lai bang doi_chieu_ky (sql_dong, ap_anh_xa, them_ton), khong doc core_75",
      {"sql_dong", "ap_anh_xa", "them_ton"} <= _names and "load_sql" not in _names and "SQL_DIR" not in _names)
with open(os.path.join(bc.SQL_DIR, SQL75), encoding="utf-8") as _f:
    _code = "\n".join(ln.split("--", 1)[0] for ln in _f.read().splitlines())
_flat = re.sub(r"\s+", " ", _code)
check("(s) core_75 loc ky INVENTORY da dong, cat [start, end), bo DELETED, khong JOIN fact_stock_move",
      "closing_type = 'INVENTORY' AND end_utc IS NOT NULL" in _flat
      and "h.process_time >= k.start_utc AND h.process_time < k.end_utc" in _flat
      and "h.i_state <> 'DELETED'" in _flat and "fact_stock_move" not in _code)
_files = [os.path.basename(f) for f in bc.sql_files()]
check("(s) core_75 chay sau core_70 (fact_stock_month) va core_12 (dim_period), truoc swap %s" % _files,
      SQL75 in _files and _files.index(SQL75) > _files.index("core_70_stock.sql")
      and _files.index(SQL75) > _files.index("core_12_period.sql") and _files.index(SQL75) < _files.index("core_99_swap.sql"))


# --------------------------------------------------------------------------- du lieu
def ins(t, **kw):
    insert(DB, t, "FAC01", **kw)


def h(hid, op, q, at, label=900, plan=None, state="RUNNING"):
    ins("t_stock_movement_adjustment_history", stock_mov_adj_his_id=hid, operation_type=op, stock_qty_change=q,
        process_time=at, label_id=label, i_gr_plan_id=plan, i_state=state, i_dte_log_i=at)


def wh(sid, month, code, qty, unit="EA", mid=None):
    ins(bc.STOCK_SOURCE["warehouse"], stock_closing_report_closing_qty_id=sid, month=month, material_code=code,
        material_id=mid or "R" + {"M1": "40", "M2": "41", "M3": "43"}.get(code.upper(), "99"), material_desc=code,
        unit_id=unit, closing_qty=qty, stock="WH1", label_no="LB%d" % sid, i_state="RUNNING")


def seed():
    for i, ty in enumerate(("INVENTORY", "PRODUCTION")):
        ins("t_md_period_closing", i_period_closing_item_id=i + 1, i_item=ty, i_rank=i + 1, i_type=ty,
            i_state="RUNNING")

    def pc(pid, item, month, start, end, status="DONE"):
        ins("t_period_closing", period_closing_id=pid, i_period_closing_item_id=item, month=month, start_time=start,
            process_time=end, status=status, i_state="RUNNING", number_of_run=1, item="x", process="x")
    # 2026-06 la ky dau (khong co ton 2026-05); 2026-07 ky thuong; ky PRODUCTION 07 chong ranh gioi (khong duoc noi);
    # 2026-08 chua dong (RUNNING) -> khong vao dim_period
    pc(101, 1, "2026-06", "2026-05-31 00:00:00", "2026-06-30 10:00:00")
    pc(102, 1, "2026-07", "2026-06-30 10:00:00", "2026-07-31 10:00:00")
    pc(103, 2, "2026-07", "2026-06-30 00:00:00", "2026-07-31 20:00:00")
    pc(104, 1, "2026-08", "2026-07-31 10:00:00", "2026-08-31 10:00:00", status="RUNNING")
    # i_material_id = khoa ma bang ton chot ghi o material_id (vd DJVN 'R002977'). R40 co them dong DELETED doi ma
    # (nhu TMS S000004 -> '9004' DELETED) -> phai lay ma cua dong song
    for mid, code in ((40, "M1"), (41, "M2"), (43, "M3")):
        ins("t_md_material_master", i_material_master_id=mid, i_code=code, i_name=code.lower(), i_state="RUNNING",
            i_material_id="R%d" % mid)
    ins("t_md_material_master", i_material_master_id=44, i_code="ZZ_M1_CU", i_name="cu", i_state="DELETED",
        i_material_id="R40")
    # Nhan 900 -> M1, 901 -> M3; ke hoach 1 -> M2 (dung khi dong khong co nhan)
    ins("t_label", label_id=900, label_detail_id=9100, label_no="TL900", i_state="RUNNING")
    ins("t_label_detail", label_detail_id=9100, i_material_id=40, i_state="RUNNING")
    ins("t_label", label_id=901, label_detail_id=9101, label_no="TL901", i_state="RUNNING")
    ins("t_label_detail", label_detail_id=9101, i_material_id=43, i_state="RUNNING")
    ins("t_md_good_receipt_plan", i_gr_plan_id=1, gr_no="GR1", gr_type="D020001", material_id=41, i_state="RUNNING")
    ins("t_md_purchase_gr_plan", i_gr_plan_id=1, pur_order_no="PUR1")
    # ---- ky 2026-06 (ky dau)
    h(1, "D026001", 100, "2026-06-10 03:00")
    h(2, "D026001", 999, "2026-06-10 03:00", state="DELETED")
    h(3, "D026005", 0, "2026-06-11 03:00")
    h(4, "D026001", 5, "2026-06-12 03:00", label=901)
    h(5, "D026001", 500, "2026-05-20 03:00")                       # truoc ky dau -> khong ky nao
    # ---- ky 2026-07, vat tu M1 (nhan 900)
    h(10, "D026001", 7, "2026-06-30 10:00")                        # DUNG gio dong 06 -> thuoc 07
    h(11, "D026001", 50, "2026-07-02 03:00")
    h(12, "D026010", -10, "2026-07-02 04:00")
    h(13, "D026002", -30, "2026-07-03 03:00")
    h(14, "D026011", 5, "2026-07-03 04:00")
    h(15, "D026012", 8, "2026-07-04 03:00")
    h(16, "D026013", -3, "2026-07-04 04:00")
    h(17, "D026008", 2, "2026-07-05 03:00")
    h(18, "D026009", 4, "2026-07-06 03:00")
    h(19, "D026009", -6, "2026-07-06 03:00")
    h(20, "D026009", 0, "2026-07-06 04:00")
    h(21, "D026007", -1, "2026-07-07 03:00")
    h(22, "D026006", 3, "2026-07-08 03:00")
    h(23, "D026006", -2, "2026-07-08 04:00")
    h(24, "D026006", -50, "2026-07-08 05:00", state="DELETED")
    h(25, "D026006", 40, "2026-07-08 06:00", state="DELETED")
    h(26, "D026003", -10, "2026-07-09 03:00")
    h(27, "D026003", 10, "2026-07-09 03:00")
    h(28, "D026004", 1, "2026-07-10 03:00")
    h(29, "D026004", -1, "2026-07-10 03:00")
    h(30, "D026005", 0, "2026-07-11 03:00")
    h(31, "D026014", -4, "2026-07-12 03:00")
    h(32, "D026001", 1000, "2026-08-05 03:00")                     # ky 08 chua dong
    # M2 qua ke hoach: RETURN am (nhu TMS 2024-02) -> giu so, giam except_gr
    h(40, "D026012", -12, "2026-07-15 03:00", label=None, plan=1)
    # khong nhan, khong ke hoach -> '-'
    h(41, "D026001", 1, "2026-07-16 03:00", label=None)
    # Ton chot kho. Ma vat tu lay tu DANH MUC qua material_id, khong lay chuoi material_code cua bang chot:
    #  M3 thang 07 hai dong ghi 'M3' / 'm3' (chi khac hoa/thuong, nhu DJVN 'IndB' / danh muc 'INDB') CUNG material_id
    #  R43 -> mot dong 'M3' (khong tach, khong can upper()), hai don vi (gop nhu API, chi log);
    #  M1 thang 06 ghi chuoi sai han 'M1-CU' nhung material_id R40 -> 'M1';
    #  M4 material_id R99 khong co trong danh muc -> 'id:R99' (giu so, khong lay chuoi 'M4')
    wh(7001, "2026-06", "M1-CU", 100, mid="R40")
    wh(7002, "2026-06", "M3", 5)
    wh(7003, "2026-06", "M4", 7)
    wh(7011, "2026-07", "M1", 130)
    wh(7012, "2026-07", "M3", 2, unit="EA")
    wh(7013, "2026-07", "m3", 3, unit="KG")
    # B09c2b2 — fact_stock_month cung khoa ma danh muc: 'm1' (chi khac hoa/thuong nhu 'IndB'/'INDB') cung R40, cung
    # don vi / kho -> GOP vao mot dong 'M1' cua thang 07 (src_rows 2, closing 130 khong doi vi so 0)
    wh(7014, "2026-07", "m1", 0, mid="R40")
    # R45 co HAI ma song trong danh muc (M5, M5B) -> 'id:R45' o ca fact_stock_month lan fact_stock_period
    for mid, code in ((45, "M5"), (46, "M5B")):
        ins("t_md_material_master", i_material_master_id=mid, i_code=code, i_name=code.lower(), i_state="RUNNING",
            i_material_id="R45")
    wh(7015, "2026-07", "M5", 9, mid="R45")
    # Bao tri cung khoa ma danh muc: 'm1' R40 -> 'M1' (khong vao fact_stock_period: chi scope warehouse)
    ins(bc.STOCK_SOURCE["maintenance"], maintenance_stock_closing_report_closing_qty_id=7020, month="2026-07",
        material_code="m1", material_id="R40", material_desc="m1", unit_id="EA", closing_qty=4, stock="MT1",
        i_state="RUNNING")


COLS = ", ".join(bc.STOCK_PERIOD_QTY)


def rows():
    return {tuple(r.split("|")[:2]): r.split("|")[2:] for r in lr.psql(
        "SELECT month, material_code, %s, src_rows, start_known FROM mes_core.%s ORDER BY 1, 2" % (COLS, T), DB)}


def num(xs):
    return [float(x) for x in xs[:10]] + [int(xs[10]), xs[11]]


def sql_mutant(tmp, name, pairs, fname=SQL75):
    """Ban sao moi core_*.sql trong `tmp` (mkdtemp cua bo), thay tung cap trong `fname` (mac dinh core_75); tra thu
    muc."""
    d = os.path.join(tmp, "sql_" + name)
    shutil.copytree(bc.SQL_DIR, d)
    p = os.path.join(d, fname)
    with open(p, encoding="utf-8") as f:
        s = f.read()
    for a, b in pairs:
        check("(b) dot bien %s: tim thay %r" % (name, a), a in s)
        s = s.replace(a, b)
    with open(p, "w", encoding="utf-8") as f:
        f.write(s)
    return d


def main():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_b09c2a_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        seed()
        t0 = time.time()
        bc.build_db(DB, "FAC01")
        print("  dung mes_core (fixture) %.1f s" % (time.time() - t0))
        r = rows()
        # ---- (a) gia tri
        #         dau  gr  exGR adjI gi exGI adjD current closing gap  src known
        want = {
            ("2026-06", "M1"): [0, 100, 0, 0, 0, 0, 0, 100, 100, 0, 2, "f"],
            ("2026-06", "M3"): [0, 5, 0, 0, 0, 0, 0, 5, 5, 0, 1, "f"],
            ("2026-06", "id:R99"): [0, 0, 0, 0, 0, 0, 0, 0, 7, 7, 0, "f"],
            ("2026-07", "M1"): [100, 47, 11, 3, 25, 7, 2, 127, 130, 3, 20, "t"],
            ("2026-07", "M2"): [0, 0, -12, 0, 0, 0, 0, -12, 0, 12, 1, "t"],
            ("2026-07", "-"): [0, 1, 0, 0, 0, 0, 0, 1, 0, -1, 1, "t"],
            ("2026-07", "M3"): [5, 0, 0, 0, 0, 0, 0, 5, 5, 0, 0, "t"],
            ("2026-07", "id:R99"): [7, 0, 0, 0, 0, 0, 0, 7, 0, -7, 0, "t"],
            ("2026-07", "id:R45"): [0, 0, 0, 0, 0, 0, 0, 0, 9, 9, 0, "t"],
        }
        got = {k: num(v) for k, v in r.items()}
        check("(a) dung 9 dong (06: M1/M3/id:R99; 07: M1/M2/-/M3/id:R99/id:R45), khong ky 08, khong nhan doi theo "
              "ky PRODUCTION %s"
              % sorted(got), sorted(got) == sorted(want))
        for k, w in want.items():
            check("(a) %s:%s = %s (got %s)" % (k + (w, got.get(k))), got.get(k) == [float(x) for x in w[:10]] + w[10:])
        st = {}
        e = bc.check_db(DB, "FAC01", st)
        check("(a) --check sach %s" % e, e == [])
        check("(a) stats: 9 dong, lech 0, khong ma la %s" % ((st.get("stock_period_rows"), st.get("stock_period_diff"),
                                                              st.get("stock_period_unknown")),),
              st.get("stock_period_rows") == 9 and st.get("stock_period_diff") == (0, 0, 0)
              and st.get("stock_period_unknown") == {})
        check("(a) ma ton chot theo danh muc qua material_id: khong con 'm3' / 'M1-CU' / 'M4' / ma DELETED %s"
              % sorted(got), not {k[1] for k in got} & {"m3", "M1-CU", "M4", "ZZ_M1_CU"})
        check("(a) stats: 2 (thang, vat tu) khong ra ma danh muc (id:R99 thang 06, id:R45 thang 07), 0 gom nhieu "
              "material_id %s" % ((st.get("stock_period_no_catalog"), st.get("stock_period_many_id")),),
              st.get("stock_period_no_catalog") == 2 and st.get("stock_period_many_id") == 0)
        # B09c2b2: fact_stock_month kho khoa theo ma danh muc qua material_id
        sm = sorted(lr.psql("SELECT month || ':' || material_code || ':' || unit || ':' || closing_qty || ':' "
                            "|| src_rows FROM mes_core.fact_stock_month WHERE scope = 'warehouse'", DB))
        check("(a) fact_stock_month kho: 'm1' gop vao 'M1' 07 (src_rows 2), 'M1-CU' -> 'M1', 'M4' -> 'id:R99', R45 hai "
              "ma song -> 'id:R45', 'm3' -> 'M3' %s" % sm,
              sm == ["2026-06:M1:EA:100:1", "2026-06:M3:EA:5:1", "2026-06:id:R99:EA:7:1", "2026-07:M1:EA:130:2",
                     "2026-07:M3:EA:2:1", "2026-07:M3:KG:3:1", "2026-07:id:R45:EA:9:1"])
        mt = lr.psql("SELECT material_code || ':' || closing_qty FROM mes_core.fact_stock_month "
                     "WHERE scope = 'maintenance'", DB)
        check("(a) fact_stock_month bao tri: 'm1' R40 -> 'M1' %s" % mt, mt == ["M1:4"])
        check("(a) stats --check: kho 1 material_id co > 1 ma song (R45), 2 nhom khong ra ma (id:R99, id:R45) %s"
              % ((st.get("stock_dm_many_live"), st.get("stock_dm_no_code")),),
              st.get("stock_dm_many_live") == {"warehouse": 1, "maintenance": 0}
              and st.get("stock_dm_no_code") == {"warehouse": 2, "maintenance": 0})
        check("(a) RETURN am chi log: 2026-07 1 dong -12 %s" % st.get("stock_period_neg_return"),
              st.get("stock_period_neg_return") == {"2026-07": (1, -12.0)})
        check("(a) ton nhieu don vi chi log (07:M3), gap khac 0: 6 o, ky dau 2026-06 %s" % (
            (st.get("stock_period_multi_unit"), st.get("stock_period_gap"), st.get("stock_period_start_unknown")),),
              st.get("stock_period_multi_unit") == 1 and st.get("stock_period_gap") == 6
              and st.get("stock_period_start_unknown") == ["2026-06"])
        rng = lr.psql("SELECT DISTINCT start_utc || '|' || end_utc FROM mes_core.%s WHERE month = '2026-07'" % T, DB)
        check("(a) ranh gioi ky 07 lay tu ky INVENTORY %s" % rng, rng == ["2026-06-30 10:00:00|2026-07-31 10:00:00"])
        rt = lr.psql("SELECT coalesce(sum(qty), 0)::text FROM mes_core.fact_stock_move WHERE kind = 'RT'", DB)
        check("(a) bang rieng: fact_stock_move van giu dong RT cua no (khong bi bang moi lay mat) %s" % rt,
              rt == ["-12"])

        # ---- (b) dot bien core_75 -> --check SAI
        for name, pairs in (
                ("bo_deleted", [("WHERE h.i_state <> 'DELETED' AND", "WHERE")]),
                ("bien_cuoi", [("h.process_time < k.end_utc", "h.process_time <= k.end_utc")]),
                ("gr_wo_po", [("op IN ('D026001', 'D026010')", "op IN ('D026001', 'D026010', 'D026008')"),
                              ("op IN ('D026012', 'D026013', 'D026008')", "op IN ('D026012', 'D026013')")]),
                ("bo_inventory", [("WHERE closing_type = 'INVENTORY' AND end_utc", "WHERE end_utc")]),
                ("chot_thang_truoc", [("LEFT JOIN t tc ON tc.month = k.month", "LEFT JOIN t tc ON tc.month = ky.prev_month")]),
                ("bo_dau_xuat", [("WHEN op IN ('D026002', 'D026011') THEN -q", "WHEN op IN ('D026002', 'D026011') THEN q")]),
        ):
            bc.build_db(DB, "FAC01", sql_dir=sql_mutant(tmp, name, pairs))
            e = perr(bc.check_db(DB, "FAC01"))
            check("(b) dot bien %s -> SAI %s" % (name, e), any("lech phep tinh lai doc lap" in x or "trung khoa" in x
                                                              for x in e))
        # B09c2b2: core_70 da khoa ma kho theo danh muc -> core_75 lay s.material_code thay CTE dm la dot bien TUONG
        # DUONG (khong con kiem duoc o day). Dot bien that nam o core_70: kho quay ve chuoi bang chot -> --check cua
        # fact_stock_month (_stock_keys_sql) SAI; fact_stock_period van dung (core_75 tu noi material_id)
        bc.build_db(DB, "FAC01", sql_dir=sql_mutant(tmp, "ma_raw_kho", [(
            "coalesce(dm.code, 'id:' || k.material_id, '-') AS material_code", "k.material_code AS material_code")],
            "core_70_stock.sql"))
        e = bc.check_db(DB, "FAC01")
        check("(b) dot bien core_70 kho lay chuoi bang chot -> SAI fact_stock_month (06:M1-CU chi co o core) %s" % e,
              any(bc.STOCK_TABLE in x and "lech phep tinh lai doc lap" in x and "warehouse:2026-06:M1-CU" in x
                  for x in e) and perr(e) == [])
        bc.build_db(DB, "FAC01", sql_dir=sql_mutant(tmp, "bt_raw_kho", [(
            "k.material_id, coalesce(dm.code, 'id:' || k.material_id, '-'),", "k.material_id, k.material_code,")],
            "core_70_stock.sql"))
        e = bc.check_db(DB, "FAC01")
        check("(b) dot bien core_70 bao tri lay chuoi bang chot ('m1') -> SAI fact_stock_month, fact_stock_period "
              "khong doi %s" % e, any(bc.STOCK_TABLE in x and "lech phep tinh lai doc lap" in x and "maintenance" in x
                                      for x in e) and perr(e) == [])
        bc.build_db(DB, "FAC01")
        check("(b) dung lai that -> sach", perr(bc.check_db(DB, "FAC01")) == [])
        # Phia --check: ANH_XA doi (D026008 vao grToWH) thi bang dung (CASE viet tay) phai lech -> hai duong doc lap
        real = dk.ANH_XA["D026008"]
        try:
            dk.ANH_XA["D026008"] = (("grToWH", "*", 1),)
            e = perr(bc.check_db(DB, "FAC01"))
        finally:
            dk.ANH_XA["D026008"] = real
        check("(b) ANH_XA doi phia --check -> SAI (CASE core_75 va ANH_XA doc lap) %s" % e,
              any("lech phep tinh lai doc lap" in x and "gr_to_wh" in x for x in e))
        lr.psql("UPDATE mes_core.%s SET gap_qty = gap_qty + 1 WHERE month = '2026-07' AND material_code = 'M1'" % T, DB)
        e = perr(bc.check_db(DB, "FAC01"))
        check("(b) sua tay gap_qty -> SAI 1 o %s" % e, any("1 o lech" in x and "gap_qty" in x for x in e))
        lr.psql("DELETE FROM mes_core.%s WHERE month = '2026-07' AND material_code = 'id:R99'" % T, DB)
        e = perr(bc.check_db(DB, "FAC01"))
        check("(b) xoa dong id:R99 07 -> SAI chi co o raw %s" % e,
              any("1 khoa chi co o raw (2026-07:id:R99)" in x for x in e))
        lr.psql("UPDATE mes_core.%s SET start_known = true WHERE month = '2026-06'" % T, DB)
        e = perr(bc.check_db(DB, "FAC01"))
        check("(b) sua tay start_known ky dau -> SAI %s" % e, any("start_known" in x for x in e))

        # ---- (c) ma la -> SAI (khong doan cot); D026014 da o BO_QUA nen khong
        h(50, "D026099", 5, "2026-07-20 03:00")
        bc.build_db(DB, "FAC01")
        st = {}
        e = perr(bc.check_db(DB, "FAC01", st))
        check("(c) ma la D026099 -> SAI neu ma, khong nhac D026014 %s" % e,
              any("ma thao tac la" in x and "D026099" in x and "D026014" not in x for x in e))
        check("(c) stats ma la %s" % st.get("stock_period_unknown"),
              st.get("stock_period_unknown") == {"D026099": (1, 5.0)})
        m1 = num(rows()[("2026-07", "M1")])
        check("(c) ma la khong vao cot nao (M1 07 giu so, src_rows 21) %s" % m1,
              m1[:10] == [100, 47, 11, 3, 25, 7, 2, 127, 130, 3] and m1[10] == 21)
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
