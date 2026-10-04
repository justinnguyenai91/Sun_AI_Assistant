# -*- coding: utf-8 -*-
"""B09c2b6 (chu SP 04/10): bo moi bien dong kho cua nhan DELETED hoac dot in (t_label_detail) DELETED, ke ca khi
dong la RUNNING — ap cho fact_stock_period (core_75 + doi_chieu_ky), fact_stock_onhand (core_90), fact_inspection
(core_60 qua INSP_FILTER), fact_stock_move (core_80 qua move_filter, ca GR / GI / RT — dieu phoi xac nhan 04/10).

Ca: (s) tinh: build_core.label_dead / label_live la MOT dinh nghia (core_75 / core_90 qua -v, INSP_FILTER, doi_chieu_ky),
bi danh la -> ValueError, phep tinh lai doc lap cua --check (onhand, kiem nhap) KHONG goi label_dead/label_live;
(a) FAC01: nhan 900 song + 903 HIDDEN giu, 901 (dot in DELETED) va 902 (nhan DELETED) bi bo o ca ba bang, dong khong
nhan giu, lan kiem co ke hoach giu du nhan chet, --check sach; (b) dot bien: bo dieu kien o core_75 / core_90 /
INSP_FILTER / _move_base -> --check SAI dung bang; phia --check mat dieu kien (label_live = true) -> SAI.

Chay:  python tests/test_build_core_label_deleted_b09c2b6.py   (tu thu muc Backend). Khong goi Groq / MES.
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

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import doi_chieu_ky as dk  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _fact_base import DB, ENV_KEYS, IMAGE, docker_ok, insert, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
SP, OH, IN, MV = bc.STOCK_PERIOD_TABLE, bc.ONHAND_TABLE, bc.INSP_TABLE, bc.MOVE_TABLE


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def errs_of(e, t):
    return [x for x in e if x.startswith(t)]


def flat(s):
    return re.sub(r"\s+", " ", s)


def sql_code(name):
    with open(os.path.join(bc.SQL_DIR, name), encoding="utf-8") as f:
        return flat("\n".join(ln.split("--", 1)[0] for ln in f.read().splitlines()))


# --------------------------------------------------------------------------- (s) tinh
_dead = bc.label_dead("h")
check("(s) label_dead: nhan HOAC dot in DELETED, noi theo nhan + nha may %s" % _dead,
      "xl.label_id = h.label_id AND xl.i_factory_code = h.label_factory_code" in _dead
      and "(xl.i_state = 'DELETED' OR xd.i_state = 'DELETED')" in _dead and _dead.startswith("EXISTS (")
      and "xd.label_detail_id = xl.label_detail_id AND xd.i_factory_code = xl.label_detail_factory_code" in _dead)
check("(s) label_live = NOT label_dead", bc.label_live("s") == "NOT " + bc.label_dead("s"))
for _bad in ("", "h; DROP", "xl", "xd", "H", None, "1h"):
    try:
        bc.label_dead(_bad)
        check("(s) bi danh la %r -> ValueError" % (_bad,), False)
    except ValueError:
        pass
_c75, _c90 = sql_code("core_75_stock_period.sql"), sql_code("core_90_onhand.sql")
check("(s) core_75 loc qua -v label_live_h (khong chep dieu kien)",
      "h.i_factory_code = :'factory' AND :label_live_h" in _c75 and "xl.i_state" not in _c75)
check("(s) core_90 loc qua -v label_live_s TRUOC khu nhan trung",
      "FROM public.t_stock_movement s WHERE :onhand_filter AND :label_live_s )" in _c90 and "xl.i_state" not in _c90)
check("(s) core_60 khong chep dieu kien, INSP_FILTER mang label_dead('xr') chi cho lan kiem khong co ke hoach",
      "label_live" not in sql_code("core_60_inspection.sql") and bc.label_dead("xr") in bc.INSP_FILTER
      and "t_inspection_gr_plan_result xp" in bc.INSP_FILTER and bc.INSP_FILTER.startswith("i." + bc.STATE_LIVE))
check("(s) fact_stock_move: ca ba nhanh loc nhan chet qua _move_base / move_filter, core_80 khong chep dieu kien, "
      "sm cua core_80 giu onhand_filter tran (core_90 khong doi)",
      all(bc._move_base(k).endswith(" AND " + bc.label_live(bc.MOVE_SOURCE[k][1])) for k in bc.MOVE_SOURCE)
      and all(bc.label_live(bc.MOVE_SOURCE[k][1]) in bc.move_filter(k, "DJVN1") for k in bc.MOVE_SOURCE)
      and "xl.i_state" not in sql_code("core_80_move.sql") and "label_live" not in sql_code("core_80_move.sql")
      and bc.onhand_filter("DJVN1") == "s." + bc.STATE_LIVE)
check("(s) onhand_live = onhand_filter + label_live('s')",
      bc.onhand_live("FAC01") == bc.onhand_filter("FAC01") + " AND " + bc.label_live("s"))
check("(s) doi_chieu_ky (--check core_75 + doi chieu API) bo nhan chet",
      bc.label_live("h") in dk._trong_ky("FAC01", "2026-07-01", "2026-08-01")
      and bc.label_live("h") in dk.sql_dong("FAC01", "2026-07-01", "2026-08-01"))
for _fn in (bc._onhand_keys_sql, bc._insp_keys_sql, bc._move_keys_sql):
    check("(s) %s viet tay, khong goi label_dead / label_live / onhand_live / bo loc lan dung" % _fn.__name__,
          not {"label_dead", "label_live", "onhand_live", "INSP_FILTER", "move_filter", "_move_base"}
          & set(_fn.__code__.co_names))
check("(s) phep tinh lai doc lap co dieu kien nhan chet",
      "'DELETED' IN (t.i_state, dt.i_state)" in bc._onhand_keys_sql()
      and "'DELETED' IN (t.i_state, dt.i_state)" in bc._insp_keys_sql("FAC01")
      and "'DELETED' IN (t.i_state, dt.i_state)" in bc._move_keys_sql("FAC01"))


# --------------------------------------------------------------------------- du lieu
def ins(t, **kw):
    insert(DB, t, "FAC01", **kw)


def seed():
    ins("t_md_period_closing", i_period_closing_item_id=1, i_item="INVENTORY", i_rank=1, i_type="INVENTORY",
        i_state="RUNNING")
    ins("t_period_closing", period_closing_id=102, i_period_closing_item_id=1, month="2026-07",
        start_time="2026-06-30 10:00:00", process_time="2026-07-31 10:00:00", status="DONE", i_state="RUNNING",
        number_of_run=1, item="x", process="x")
    for mid, code in ((40, "M1"), (41, "M2"), (43, "M3")):
        ins("t_md_material_master", i_material_master_id=mid, i_code=code, i_name=code.lower(), i_state="RUNNING",
            i_material_id="R%d" % mid)
    # 900 song; 901 nhan song nhung dot in DELETED (nhu DJVN dot 121407); 902 nhan DELETED dot in song (nhu G5593-E12);
    # 903 HIDDEN ca hai -> khong phai da xoa, giu
    for lab, det, mid, ls, ds in ((900, 9100, 40, "RUNNING", "RUNNING"), (901, 9101, 41, "RUNNING", "DELETED"),
                                  (902, 9102, 43, "DELETED", "RUNNING"), (903, 9103, 40, "HIDDEN", "HIDDEN")):
        ins("t_label", label_id=lab, label_detail_id=det, label_no="TL%d" % lab, i_state=ls)
        ins("t_label_detail", label_detail_id=det, i_material_id=mid, i_state=ds)

    def h(hid, op, q, label):
        ins("t_stock_movement_adjustment_history", stock_mov_adj_his_id=hid, operation_type=op, stock_qty_change=q,
            process_time="2026-07-10 03:00", label_id=label, i_state="RUNNING", i_dte_log_i="2026-07-10 03:00")
    h(1, "D026001", 10, 900)
    h(2, "D026001", 2000, 901)
    h(3, "D026006", -2000, 901)
    h(4, "D026001", 144, 902)
    h(5, "D026001", 5, 903)
    h(6, "D026001", 1, None)

    def sm(sid, label, q):
        ins("t_stock_movement", stock_movement_id=sid, label_id=label, stock_status="D025001", stock_qty=q, gr_qty=q,
            gr_date="2026-07-10 01:00", i_state="RUNNING")
    sm(5000, 900, 10)
    sm(5001, 901, 7)
    sm(5002, 902, 3)
    sm(5003, 903, 5)
    sm(5004, None, 1)
    ins("t_md_good_receipt_plan", i_gr_plan_id=1, gr_no="GR1", gr_type="D020001", material_id=40, i_state="RUNNING")
    ins("t_md_purchase_gr_plan", i_gr_plan_id=1, pur_order_no="PUR1")

    def insp(iid):
        ins("t_inspection_gr_result", inspection_id=iid, inspection_time="2026-07-10 03:00",
            i_dte_log_i="2026-07-10 01:00", qty=10, sample_qty=1, ng_qty=0, qc_result="D024001", i_state="RUNNING")
    # 6000 theo nhan 900 (giu), 6001 nhan 901 (dot in chet, bo), 6002 nhan 902 (nhan chet, bo), 6003 co ke hoach +
    # dong nhan 901 (di duong ke hoach -> giu)
    for iid, lab in ((6000, 900), (6001, 901), (6002, 902)):
        insp(iid)
        ins("t_inspection_gr_label_result", inspection_id=iid, gr_plan_inspection_id=iid, label_id=lab)
    insp(6003)
    ins("t_inspection_gr_plan_result", inspection_id=6003, i_gr_plan_id=1)
    ins("t_inspection_gr_label_result", inspection_id=6003, gr_plan_inspection_id=6003, label_id=901)
    # fact_stock_move (dieu phoi 04/10: ap ca nhap/xuat ngay). Nhap 7000 (900) giu; 7001 (901) bo — nhan 901 con
    # 7003 id lon hon cung bi bo (loc truoc khu sau, khong dong nao cua nhan chet duoc giu); 7002 (902) bo; 7004 (903
    # HIDDEN) giu. Xuat 8000 (900) giu, 8001 (901) bo, 8002 (902) bo. RT 7 (900) giu, 8 (901) bo.
    ins("t_md_good_issue_plan", i_gi_plan_id=11, gi_no="GI11", plan_date="2026-07-01", plan_qty=10, gi_type="D020001",
        material_id=40, i_state="RUNNING")
    ins("t_md_shipping_gi_plan", i_gi_plan_id=11, so_no="SO1")

    def gr(rid, label):
        ins("t_good_receipt_result", gr_result_id=rid, i_gr_plan_id=1, label_id=label, label_no="LB%d" % rid,
            i_good_receipt_qty=5, i_good_receipt_date="2026-07-10", i_state="RUNNING")

    def gi(rid, label):
        ins("t_good_issue_result", gi_result_id=rid, i_gi_plan_id=11, label_id=label, label_no="LB%d" % rid, gi_qty=2,
            i_good_issue_date="2026-07-11", i_state="RUNNING")
    for rid, label in ((7000, 900), (7001, 901), (7002, 902), (7003, 901), (7004, 903)):
        gr(rid, label)
    for rid, label in ((8000, 900), (8001, 901), (8002, 902)):
        gi(rid, label)
    for hid, label in ((7, 900), (8, 901)):
        ins("t_stock_movement_adjustment_history", stock_mov_adj_his_id=hid, operation_type="D026012",
            stock_qty_change=3, process_time="2026-07-12 03:00", label_id=label, i_gr_plan_id=1, i_state="RUNNING",
            i_dte_log_i="2026-07-12 03:00")


def period_rows():
    return {r.split("|")[0]: r.split("|")[1:] for r in lr.psql(
        "SELECT material_code, gr_to_wh, adj_decrease, src_rows FROM mes_core.%s WHERE month = '2026-07'" % SP, DB)}


def sql_mutant(tmp, name, fname, a, b):
    d = os.path.join(tmp, "sql_" + name)
    shutil.copytree(bc.SQL_DIR, d)
    p = os.path.join(d, fname)
    with open(p, encoding="utf-8") as f:
        s = f.read()
    check("(b) dot bien %s: tim thay %r" % (name, a), a in s)
    with open(p, "w", encoding="utf-8") as f:
        f.write(s.replace(a, b))
    return d


def main():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_b09c2b6_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        seed()
        bc.build_db(DB, "FAC01")
        # ---- (a) gia tri
        got = {k: [float(v[0]), float(v[1]), int(v[2])] for k, v in period_rows().items()}
        check("(a) fact_stock_period 07: M1 = nhan 900 + 903 HIDDEN (gr 15) + RT 7 cua 900 (3 dong), '-' giu; khong M2 "
              "(dot in chet), khong M3 (nhan chet) %s" % got,
              got == {"M1": [15.0, 0.0, 3], "-": [1.0, 0.0, 1]})
        oh = sorted(lr.psql("SELECT src_id || ':' || coalesce(material_code, '-') FROM mes_core.%s" % OH, DB))
        check("(a) fact_stock_onhand: giu 5000 (900), 5003 (903 HIDDEN), 5004 (khong nhan); bo 5001, 5002 %s" % oh,
              oh == ["5000:M1", "5003:M1", "5004:-"])
        ik = sorted(lr.psql("SELECT src_id || ':' || coalesce(inspect_kind, '-') FROM mes_core.%s" % IN, DB))
        check("(a) fact_inspection: giu 6000 (nhan song), 6003 (co ke hoach); bo 6001, 6002 %s" % ik,
              ik == ["6000:label", "6003:plan"])
        mv = sorted(lr.psql("SELECT kind || ':' || src_id FROM mes_core.%s" % MV, DB))
        check("(a) fact_stock_move: giu GR 7000/7004, GI 8000, RT 7; bo 7001/7003 (dot in chet), 7002 (nhan chet), "
              "8001/8002, RT 8 %s" % mv, mv == ["GI:8000", "GR:7000", "GR:7004", "RT:7"])
        e = bc.check_db(DB, "FAC01")
        check("(a) --check sach %s" % e, e == [])
        # doi_chieu_ky tren raw: cung bo dong nhan chet (duong doi chieu API)
        dong = lr.psql(dk.sql_dong("FAC01", "2026-06-30 10:00:00", "2026-07-31 10:00:00"), DB)
        check("(a) doi_chieu_ky.sql_dong khong con M2 / M3 %s" % dong,
              sorted({x.split("|")[0] for x in dong}) == ["-", "M1"])

        # ---- (b) dot bien phia dung bang -> --check SAI dung bang
        bc.build_db(DB, "FAC01", sql_dir=sql_mutant(tmp, "c75", "core_75_stock_period.sql",
                                                    " AND :label_live_h", ""))
        e = bc.check_db(DB, "FAC01")
        check("(b) core_75 bo label_live_h -> SAI fact_stock_period (M2/M3 chi co o core) %s" % e,
              any("lech phep tinh lai doc lap" in x and "M2" in x for x in errs_of(e, SP)))
        bc.build_db(DB, "FAC01", sql_dir=sql_mutant(tmp, "c90", "core_90_onhand.sql", " AND :label_live_s", ""))
        e = bc.check_db(DB, "FAC01")
        check("(b) core_90 bo label_live_s -> SAI fact_stock_onhand (so dong + phep tinh doc lap) %s" % e,
              any("dong != " in x for x in errs_of(e, OH))
              and any("lech phep tinh lai doc lap" in x and "5001" in x for x in errs_of(e, OH)))
        keep = bc.INSP_FILTER
        bc.INSP_FILTER = "i." + bc.STATE_LIVE
        try:
            bc.build_db(DB, "FAC01")
        finally:
            bc.INSP_FILTER = keep
        e = bc.check_db(DB, "FAC01")
        check("(b) INSP_FILTER mat dieu kien nhan -> SAI fact_inspection (phep tinh doc lap 6001/6002) %s" % e,
              any("6001" in x and "6002" in x for x in errs_of(e, IN)))
        # fact_stock_move: bo loc nhap/xuat/RT mat dieu kien nhan (ban _move_base truoc B09c2b6) chi o lan dung
        keep_mb = bc._move_base
        bc._move_base = lambda kind: keep_mb(kind).split(" AND NOT EXISTS (SELECT 1 FROM public.t_label xl")[0]
        try:
            bc.build_db(DB, "FAC01")
        finally:
            bc._move_base = keep_mb
        e = bc.check_db(DB, "FAC01")
        check("(b) _move_base mat dieu kien nhan o lan dung -> SAI fact_stock_move (phep tinh doc lap 7001/8001/RT 8) %s"
              % e, any("lech phep tinh lai doc lap" in x and "GR:7001" in x and "GI:8001" in x and "RT:8" in x
                       for x in errs_of(e, MV)))
        bc.build_db(DB, "FAC01")
        check("(b) dung lai that -> sach", bc.check_db(DB, "FAC01") == [])
        # ---- (b) phia --check mat dieu kien (label_live tra 'true') -> core (co loc) lech raw
        real = bc.label_live
        bc.label_live = lambda alias: "true"
        try:
            e = bc.check_db(DB, "FAC01")
        finally:
            bc.label_live = real
        check("(b) --check mat label_live -> SAI fact_stock_period, fact_stock_onhand, fact_stock_move %s" % e,
              errs_of(e, SP) != [] and errs_of(e, OH) != [] and errs_of(e, MV) != [])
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
