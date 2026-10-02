# -*- coding: utf-8 -*-
"""B04l + B04n 1-3 — kiem thu doc lap (tester).

(k1) K17 so MOI phieu: phieu D019001 co actualQty ma kho KHONG co dong nhap nao (phieu co trong raw / phieu la khong co
     trong raw) -> K17 SAI, LECH dung khoa, chi K17 SAI (ca nguon core va facts). Phieu D019001 RETURN am (chi CANCEL)
     khop -> khong LECH; phieu actualQty 0 khong co nhap -> khong LECH.
(k2) Dot bien them lai loc D019001 (hai phia cung mat phieu): tren fixture goc K17 van DAT nhung so khoa / qty doi
     (dieu kien cua test_check_api phai bat); tren fixture co phieu khong nhap thi dot bien GIAU loi (DAT) — chung minh
     loc D019001 nguy hiem.
(k3) build_core --check: log "nhan xuat vuot nhap" tinh nhap = GR + RT (B04n-3), trim so nhan; dot bien quay ve chi GR
     -> so trong log doi.

Container tam sun_test_<ngau nhien>, thu muc mkdtemp (xoa qua dung bien do). Khong dung sun_dw, khong goi Groq / MES.
Chay:  python tests/test_b04l_kiemthu.py   (tu thu muc Backend).
"""
import logging
import os
import secrets
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(os.path.dirname(HERE))

# Nap ham dung chung cua test_check_api (seed / write_fake / write_rec / run_capture...) — cat truoc khoi docker cuoi
# file de khong chay lai bo do; phan (a) thuan cua no van chay (re) va dem loi rieng.
_src = open(os.path.join(HERE, "test_check_api.py"), encoding="utf-8").read()
_cut = _src.rindex("\nif docker_ok():")
T_CA = {"__name__": "tca", "__file__": os.path.join(HERE, "test_check_api.py")}
exec(compile(_src[:_cut], "test_check_api.py", "exec"), T_CA)

ca = T_CA["ca"]
bc = T_CA["bc"]
lr = T_CA["lr"]
from _fact_base import ENV_KEYS, Env, insert, restore_env, sh, start_db, docker_ok, IMAGE  # noqa: E402
from _move_base import gi, gr, seed_plans  # noqa: E402
from _sun_core_base import SAVED_KEYS, Hoi, start  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


CODES = T_CA["CODES"]
GRS = "/api/rest/v1/gr/production/search"


def sai_of(lines):
    return [ln[:3] for ln in lines if ln[:3] in CODES and " SAI " in ln]


def k17(lines):
    x = [ln for ln in lines if ln.startswith("K17")]
    return x[0] if x else ""


def write_grs(snap, extra):
    base = [{"grNo": "GR2", "planDate": "2026-08-11", "actualQty": 4.0, "grStatus": {"code": "D019002"}},
            {"grNo": "GR5", "planDate": "2026-08-13", "actualQty": 5.0, "grStatus": {"code": "D019003"}},
            {"grNo": "GR9", "planDate": "2026-08-12", "actualQty": 9.0, "grStatus": {"code": "D019001"}},
            {"grNo": "GR10", "planDate": "2026-08-12", "actualQty": None, "grStatus": {"code": "D019001"}}]
    T_CA["write_rec"](snap, "TMS", "grs", GRS, T_CA["period"]("2026-08-01", "2026-08-31"), base + extra)


def with_d019001_filter(fn):
    """Dot bien: loc D019001 nhu truoc B04l (bo phieu o ca API lan danh sach phieu hoi kho)."""
    real = ca.api_gr

    def api_gr(snap, fac, path, frm, to):
        rows = real(snap, fac, path, frm, to)
        if path == "/gr/production/search":
            rows = [r for r in rows if ca._get(r, "grStatus", "code") != "D019001"]
        return rows
    ca.api_gr = api_gr
    try:
        return fn()
    finally:
        ca.api_gr = real


# B09c2a: K21 (ton theo ky) ngoai pham vi bo nay — dong ADJUST 6202 cua bo co y nam trong ky INVENTORY 08 cua fixture
# test_check_api nen K21 lech; bo chi chay K01..K20 nhu luc viet
CAU_B04L = ["K%02d" % i for i in range(1, 21)]


def run_n(snap, nguon="core"):
    lines = []
    rc = ca.run(snap, only=CAU_B04L, out=lines.append, nguon=nguon)
    return rc, lines


def part_check_api():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_b04l_")
    saved = {k: os.environ.get(k) for k in SAVED_KEYS}
    try:
        E = start(cname, tmp, check)
        if E is None:
            return
        T, D = E
        T_CA["seed"](T, D)
        ins = T.ins
        # GR11: phieu SX D019001 co trong raw, KHONG co dong nhap (khong result, khong lich su)
        # GR13: D019001 chi co CANCEL RETURN -2 (rong am), API -2 -> khop
        # GR15: D019001 chi co dong lich su DELETED (RETURN 7) -> kho 0; API 7 -> SAI
        # GR16: D019001 lich su ADJUST (D026006) 7 -> khong phai nhap -> kho 0; API 7 -> SAI
        for pid, no in ((11, "GR11"), (13, "GR13"), (15, "GR15"), (16, "GR16")):
            ins("t_md_good_receipt_plan", i_gr_plan_id=pid, gr_no=no, plan_date="2026-08-31", plan_qty=7,
                gr_type="D020004", material_id=40, i_state="RUNNING")
            ins("t_md_production_gr_plan", i_gr_plan_id=pid, line_id=1, prod_order_id=510)
        ins("t_stock_movement_adjustment_history", stock_mov_adj_his_id=6200, i_gr_plan_id=13,
            operation_type="D026013", stock_qty_change=-2, process_time="2026-08-31 18:00", i_state="RUNNING")
        ins("t_stock_movement_adjustment_history", stock_mov_adj_his_id=6201, i_gr_plan_id=15,
            operation_type="D026012", stock_qty_change=7, process_time="2026-08-20 02:00", i_state="DELETED")
        ins("t_stock_movement_adjustment_history", stock_mov_adj_his_id=6202, i_gr_plan_id=16,
            operation_type="D026006", stock_qty_change=7, process_time="2026-08-20 02:00", i_state="RUNNING")
        bc.build_db(T_CA["DB"], "FAC01")
        bc.build_db(T_CA["DJVN"], "DJVN1")
        H = Hoi(cname, tmp)
        check("dung sun_core -> 0", H.run() == 0)

        # ---- goc: snapshot cua test_check_api (4 phieu) -> 20/20 DAT, K17 4 khoa / 18
        snap = os.path.join(tmp, "snap")
        T_CA["write_fake"](snap)
        rc, lines = run_n(snap)
        check("(k1) goc 20/20 DAT (rc=%s) %s" % (rc, k17(lines)),
              rc == 0 and lines[-1].startswith("KET QUA: DAT 20/20") and "4 khoa" in k17(lines)
              and "qty kho 18 / API 18" in k17(lines))

        # ---- (k2) dot bien them lai loc D019001 tren snapshot goc
        rc_m, ml = with_d019001_filter(lambda: run_n(snap))
        km = k17(ml)
        coder_cond = km.startswith("K17 DAT") and "4 khoa" in km and "qty kho 18 / API 18" in km
        check("(k2) dot bien loc D019001: K17 van DAT (loc hai phia) — ly do test phai kiem so %s" % km,
              rc_m == 0 and km.startswith("K17 DAT"))
        check("(k2) dot bien loc D019001: dieu kien cua test_check_api (4 khoa / 18) BAT duoc %s" % km,
              not coder_cond and "2 khoa" in km and "qty kho 9 / API 9" in km)
        check("(k2) dot bien loc D019001: ghi chu trang thai khong con D019001 2",
              not any("4 phieu API (trang thai D019001 2, D019002 1, D019003 1)" in ln for ln in ml))

        # ---- (k1) D019001 co actualQty ma khong co nhap -> SAI
        snap_b = os.path.join(tmp, "snap_b")
        T_CA["write_fake"](snap_b)
        d1 = lambda no, q: {"grNo": no, "planDate": "2026-08-31", "actualQty": q,  # noqa: E731
                            "grStatus": {"code": "D019001"}}
        write_grs(snap_b, [d1("GR11", 7.0), d1("GR12", 3.0), d1("GR13", -2.0), d1("GR14", 0.0),
                           d1("GR15", 7.0), d1("GR16", 7.0)])
        for nguon in ("core", "facts"):
            rc, lines = run_n(snap_b, nguon)
            lech = sorted(ln.strip() for ln in lines if ln.strip().startswith("LECH K17"))
            check("(k1 %s) D019001 co actualQty khong nhap -> ma 1, chi K17 SAI (%s)" % (nguon, sai_of(lines)),
                  rc == 1 and sai_of(lines) == ["K17"])
            for key, api in (("GR11", "7"), ("GR12", "3"), ("GR15", "7"), ("GR16", "7")):
                check("(k1 %s) LECH K17 %s kho 0 / API %s %s" % (nguon, key, api, lech),
                      any(("khoa=%s cot=qty kho=0 API=%s" % (key, api)) in ln for ln in lech))
            check("(k1 %s) GR13 (RETURN am -2) va GR14 (0, khong nhap) khong LECH %s" % (nguon, lech),
                  not any("khoa=GR13 " in ln or "khoa=GR14 " in ln for ln in lech))
            check("(k1 %s) ghi chu dem D019001 8 %s" % (nguon, [ln for ln in lines if "phieu API" in ln]),
                  any("10 phieu API (trang thai D019001 8, D019002 1, D019003 1)" in ln for ln in lines))
        # dot bien loc D019001 giau loi: cung snapshot ma DAT
        rc_m, ml = with_d019001_filter(lambda: run_n(snap_b))
        check("(k2) dot bien loc D019001 GIAU phieu khong nhap -> K17 DAT (rc=%s) — ban that phai SAI" % rc_m,
              k17(ml).startswith("K17 DAT"))
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


class Cap(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.msgs = []

    def emit(self, record):
        self.msgs.append(record.getMessage())


def over_line(db):
    h = Cap()
    lg = bc.log
    old_level, old_prop = lg.level, lg.propagate
    lg.setLevel(logging.WARNING)
    lg.propagate = False
    lg.addHandler(h)
    try:
        bc.check_db(db, "FAC01")
    finally:
        lg.removeHandler(h)
        lg.setLevel(old_level)
        lg.propagate = old_prop
    x = [m for m in h.msgs if "nhan xuat vuot tong nhap" in m]
    return x[0].strip() if x else ""


def part_label_over():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_b04n_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db = E.db
        E.seed_base()
        seed_plans(db, "FAC01")
        ins = lambda t, **kw: insert(db, t, "FAC01", **kw)  # noqa: E731
        ins("t_md_good_receipt_plan", i_gr_plan_id=3, gr_no="GR3RT", plan_date="2026-08-01", plan_qty=10,
            gr_type="D020004", material_id=40, i_state="RUNNING")
        ins("t_md_production_gr_plan", i_gr_plan_id=3, line_id=1, prod_order_id=500)
        for lid in (800, 801, 802, 803):
            ins("t_label", label_id=lid, label_no="TL%d" % lid, i_state="RUNNING")

        def rt(hid, lid, op, q, state="RUNNING"):
            ins("t_stock_movement_adjustment_history", stock_mov_adj_his_id=hid, i_gr_plan_id=3, label_id=lid,
                bin_id=1, operation_type=op, stock_qty_change=q, process_time="2026-08-10 03:00",
                i_dte_log_i="2026-08-10 03:00", i_state=state)
        # TL800: RT 10, xuat 4 (so nhan GI co khoang trang) -> khong vuot, co nhap
        rt(1, 800, "D026012", 10)
        gi(db, "FAC01", 1, label_id=800, label_no=" TL800 ", gi_qty=4)
        # TL801: RT 5 + CANCEL -5 = 0, xuat 3 -> vuot
        rt(2, 801, "D026012", 5)
        rt(3, 801, "D026013", -5)
        gi(db, "FAC01", 2, label_id=801, label_no="TL801", gi_qty=3)
        # TL802: RT DELETED 10 (bi bo) -> xuat 2 khong co nhap
        rt(4, 802, "D026012", 10, "DELETED")
        gi(db, "FAC01", 3, label_id=802, label_no="TL802", gi_qty=2)
        # TL803: RT 3 + GR 2 = 5, xuat 5 -> dung bang, khong vuot (chi GR thi vuot)
        rt(5, 803, "D026012", 3)
        gr(db, "FAC01", 10, i_gr_plan_id=2, label_id=803, label_no="TL803", i_good_receipt_qty=2)
        gi(db, "FAC01", 4, label_id=803, label_no="TL803", gi_qty=5)
        # LB100: GR 5, xuat 6 -> vuot
        gr(db, "FAC01", 100, i_gr_plan_id=2, i_good_receipt_qty=5)
        gi(db, "FAC01", 5, label_id=100, label_no="LB100", gi_qty=6)
        # LB900: chi xuat -> khong co nhap
        gi(db, "FAC01", 6, label_id=900, label_no="LB900", gi_qty=1)
        rc = E.run()
        check("(k3) dung mes_core -> 0 (rc=%s)" % rc, rc == 0)
        ln = over_line(db)
        # GR+RT: vuot = TL801, LB100 -> 2; khong nhap = TL802, LB900 -> 2
        check("(k3) GR+RT: 2 nhan vuot, 2 nhan khong nhap '%s'" % ln,
              "2 nhan xuat vuot tong nhap, 2 nhan co xuat ma khong co dong nhap" in ln)
        # dot bien: quay ve chi GR -> vuot = LB100, TL803 (2 < 5) -> 2; khong nhap = TL800, TL801, TL802, LB900 -> 4
        real = bc._psql

        def psql_gr_only(sql, db_):
            return real(sql.replace("kind IN ('GR', 'RT')) AS nhap", "kind = 'GR') AS nhap"), db_)
        bc._psql = psql_gr_only
        try:
            ln_m = over_line(db)
        finally:
            bc._psql = real
        check("(k3) dot bien chi GR: so doi (2 vuot / 4 khong nhap) '%s'" % ln_m,
              "2 nhan xuat vuot tong nhap, 4 nhan co xuat ma khong co dong nhap" in ln_m)
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


if docker_ok():
    part_check_api()
    part_label_over()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)

pre = T_CA["fails"]
if pre:
    print("SAI  phan (a) cua test_check_api: %d loi" % pre)
    fails += pre
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
