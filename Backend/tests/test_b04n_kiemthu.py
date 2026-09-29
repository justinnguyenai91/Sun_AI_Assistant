# -*- coding: utf-8 -*-
"""Kiem thu doc lap B04n — --check dem RETURN am truoc / tu moc 2024-09-01 (ngay VN). Ca co tinh lam hong.

(n1) ranh gioi: 2024-08-31 16:59:59.999 UTC = 31/08 VN -> truoc moc; 2024-08-31 17:00 UTC = 01/09 VN -> sau moc.
(n2) CANCEL am truoc va sau moc -> khong dem.   (n3) RETURN am DELETED -> khong dem.
(n4) RETURN am thieu phieu (i_gr_plan_id NULL) -> khong dem.   (n5) RETURN duong / bang 0 -> khong dem.
(n6) RETURN am HIDDEN -> dem (dong song); so le (double) cong dung.   (n7) ma ADJUST am -> khong dem.
(n8) nam UTC 2023-12-31 17:00 = 01/01/2024 VN -> truoc moc.   (n9) core giu nguyen so MES (qty am), --check sach.
(n10) RETURN am process_time NULL -> khong o bucket theo moc, dem rieng khong_ngay = (1, -17) (B04o).
(n11) DJVN: RETURN am 2024 bi moc go-live cat -> khong dem va khong o core; RETURN am sau go-live -> am_sau_moc.
(n12) bang lich su khong co dong RETURN am -> (0, 0.0) ca ba, khong loi.

Chay:  python tests/test_b04n_kiemthu.py   (tu thu muc Backend). Khong goi Groq / MES.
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

from _fact_base import ENV_KEYS, FIXTURE, IMAGE, Env, docker_ok, insert, restore_env, sh, start_db  # noqa: E402
from _move_base import DJ, ids, move_errs, seed_plans  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
RETURN, CANCEL = "D026012", "D026013"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def rt(db, fac, hid, **kw):
    base = dict(stock_mov_adj_his_id=hid, i_gr_plan_id=3, label_id=800, bin_id=1, operation_type=RETURN,
                stock_qty_change=-1, process_time="2024-03-01 03:00", i_dte_log_i="2024-03-01 03:00",
                i_state="RUNNING")
    base.update(kw)
    insert(db, "t_stock_movement_adjustment_history", fac, **base)


def seed_rt_plan(db, fac):
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731
    ins("t_md_good_receipt_plan", i_gr_plan_id=3, gr_no="GR3RT", plan_date="2024-01-01", plan_qty=10,
        gr_type="D020004", material_id=40, i_state="RUNNING")
    ins("t_md_production_gr_plan", i_gr_plan_id=3, line_id=1, prod_order_id=500)
    ins("t_label", label_id=800, label_no="TL800", i_state="RUNNING")


# B04o kiem thu doc lap: SQL cua 1e4082c (truoc khi gop mot lan quet), chep nguyen de so khoa cu
OLD_KEYS = ("no_plan", "not_return_type", "cancel", "dup", "dau_trien_khai", "am_sau_moc")


def old_rt(db, factory):
    ms = bc.MOVE_SOURCE["RT"]
    src, a, dx = ms[0], ms[1], ms[3]
    f = bc.move_filter("RT", factory)
    r = lr.psql("SELECT (SELECT count(*) FROM public.{s} {a} WHERE {a}.{live} AND {a}.operation_type IN ({ops}) "
                "AND {a}.i_gr_plan_id IS NULL) || '|' || (SELECT count(*) FROM {sc}.{t} WHERE kind = 'RT' AND "
                "object_type IS DISTINCT FROM {rt}) || '|' || (SELECT count(*) FROM public.{s} {a} WHERE {f} AND "
                "{a}.operation_type = {cancel}) || '|' || (SELECT coalesce(sum(n - 1), 0) FROM (SELECT count(*) AS n "
                "FROM public.{s} {a} WHERE {f} GROUP BY {a}.i_gr_plan_id, {a}.label_id, {a}.operation_type, "
                "{a}.stock_qty_change, {a}.process_time, {a}.bin_id HAVING count(*) > 1) x)"
                .format(s=lr._q(src), a=a, live=bc.STATE_LIVE, ops=", ".join(lr._lit(x) for x in bc.MOVE_RT_OPS),
                        sc=bc.SCHEMA, t=bc.MOVE_TABLE, rt=lr._lit(bc.MOVE_RT_GR_TYPE), f=f,
                        cancel=lr._lit(bc.MOVE_RT_CANCEL)), db)[0].split("|")
    out = {"no_plan": int(r[0]), "not_return_type": int(r[1]), "cancel": int(r[2]), "dup": int(r[3])}
    base = "FROM public.{s} {a} WHERE {f} AND {a}.operation_type = {ret} AND {a}.stock_qty_change < 0".format(
        s=lr._q(src), a=a, f=f, ret=lr._lit(bc.MOVE_RT_RETURN))
    moc = lr._lit(bc.MOVE_RT_DAU_TRIEN_KHAI)
    r = lr.psql("SELECT count(*) FILTER (WHERE {d} < {m}) || '|' || coalesce(sum({a}.stock_qty_change) FILTER "
                "(WHERE {d} < {m}), 0) || '|' || count(*) FILTER (WHERE {d} >= {m}) || '|' || "
                "coalesce(sum({a}.stock_qty_change) FILTER (WHERE {d} >= {m}), 0) || '|' || count(*) FILTER "
                "(WHERE {d} IS NULL) || '|' || coalesce(sum({a}.stock_qty_change) FILTER (WHERE {d} IS NULL), 0) {b}"
                .format(d=dx, m=moc, a=a, b=base), db)[0].split("|")
    out["dau_trien_khai"] = (int(r[0]), float(r[1]))
    out["am_sau_moc"] = (int(r[2]), float(r[3]))
    out["khong_ngay_doc_lap"] = (int(r[4]), float(r[5]))
    return out


def st_now(db, factory):
    st = {}
    move_errs(db, factory, st)
    return st.get("move_rt") or {}


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_b04nkt_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db = E.db
        q = E.q
        E.seed_base()
        seed_plans(db, "FAC01")
        seed_rt_plan(db, "FAC01")

        # (n12) chua co dong RT nao
        rc = E.run()
        st = {}
        e = move_errs(db, "FAC01", st)
        mr = st.get("move_rt") or {}
        check("(n12) bang rong: rc=%s --check sach %s, dau_trien_khai/am_sau_moc/khong_ngay = (0, 0.0) %s"
              % (rc, e, mr),
              rc == 0 and e == [] and mr.get("dau_trien_khai") == (0, 0.0) and mr.get("am_sau_moc") == (0, 0.0)
              and mr.get("khong_ngay") == (0, 0.0))

        r = lambda hid, **kw: rt(db, "FAC01", hid, **kw)  # noqa: E731
        r(1, stock_qty_change=-1, process_time="2024-08-31 16:59:59.999")    # (n1) 23:59:59 VN 31/08 -> truoc
        r(2, stock_qty_change=-2, process_time="2024-08-31 17:00")           # (n1) 00:00 VN 01/09 -> sau
        r(3, operation_type=CANCEL, stock_qty_change=-7)                      # (n2) CANCEL truoc
        r(4, operation_type=CANCEL, stock_qty_change=-8, process_time="2026-08-01 03:00")  # (n2) CANCEL sau
        r(5, i_state="DELETED", stock_qty_change=-9)                          # (n3)
        r(6, i_gr_plan_id=None, stock_qty_change=-11)                         # (n4)
        r(7, stock_qty_change=5)                                              # (n5) duong
        r(8, stock_qty_change=0)                                              # (n5) bang 0
        r(9, i_state="HIDDEN", stock_qty_change=-1.5, process_time="2024-05-01 03:00")  # (n6)
        r(10, stock_qty_change=-0.25, process_time="2023-12-31 17:00")        # (n8) 01/01/2024 VN
        r(11, operation_type="D026006", stock_qty_change=-13)                 # (n7) ADJUST
        r(12, stock_qty_change=-17, process_time=None)                        # (n10)
        rc = E.run()
        st = {}
        e = move_errs(db, "FAC01", st)
        mr = st.get("move_rt") or {}
        check("(n9) dung rc=%s, --check sach %s" % (rc, e), rc == 0 and e == [])
        check("(n1..n8) dau_trien_khai = (3, -2.75) %s" % (mr.get("dau_trien_khai"),),
              mr.get("dau_trien_khai") == (3, -2.75))
        check("(n1)(n2) am_sau_moc = (1, -2) (khong lan CANCEL 2026) %s" % (mr.get("am_sau_moc"),),
              mr.get("am_sau_moc") == (1, -2.0))
        got = ids(db, "kind = 'RT'")
        check("(n9) core giu RT1,2,3,4,7,8,9,10,12; bo 5 (DELETED), 6 (thieu phieu), 11 (ADJUST): %s" % got,
              got == "RT1,RT2,RT3,RT4,RT7,RT8,RT9,RT10,RT12")
        qq = q("SELECT src_id || '|' || qty || '|' || coalesce(date::text, '<NULL>') FROM mes_core.fact_stock_move "
               "WHERE kind = 'RT' AND src_id IN (1, 2, 9, 10, 12) ORDER BY src_id")
        check("(n9) so MES giu nguyen, ngay VN dung %s" % qq,
              qq == ["1|-1|2024-08-31", "2|-2|2024-09-01", "9|-1.5|2024-05-01", "10|-0.25|2024-01-01",
                     "12|-17|<NULL>"])
        # (n10) B04o: dong RETURN am khong ngay khong roi vao hai bucket theo moc -> dem rieng khong_ngay
        check("(n10) khong_ngay = (1, -17) %s" % (mr.get("khong_ngay"),), mr.get("khong_ngay") == (1, -17.0))

        # dot bien: moc lui ve 2024-09-02 -> dong 2 (01/09 VN) chuyen sang truoc moc (bat loi dung <= / >)
        real = bc.MOVE_RT_DAU_TRIEN_KHAI
        bc.MOVE_RT_DAU_TRIEN_KHAI = "2024-09-02"
        try:
            st2 = {}
            move_errs(db, "FAC01", st2)
        finally:
            bc.MOVE_RT_DAU_TRIEN_KHAI = real
        m2 = st2.get("move_rt") or {}
        check("(n1) dot bien moc 2024-09-02 -> (4, -4.75) / (0, 0) %s" % m2,
              m2.get("dau_trien_khai") == (4, -4.75) and m2.get("am_sau_moc") == (0, 0.0))

        # ------------------------------------------------------------------ B04o kiem thu doc lap (FAC01)
        # (o1) no_plan van dem dong i_gr_plan_id NULL (move_filter bo) — RETURN/CANCEL song, HIDDEN; khong DELETED/ADJUST
        # (o2) khong_ngay khong lan CANCEL / DELETED / thieu phieu / RETURN duong; HIDDEN co phieu thi dem
        # (o3) SQL cu (1e4082c, hai lenh) va SQL moi (mot lenh) ra cung so cho moi khoa cu
        o_old = old_rt(db, "FAC01")
        o_new = st_now(db, "FAC01")
        check("(o3) truoc khi them dong: khoa cu giu nguyen cu=%s moi=%s" % (o_old, o_new),
              all(o_old[k] == o_new[k] for k in OLD_KEYS))
        r(20, operation_type=CANCEL, i_gr_plan_id=None, stock_qty_change=-3)              # no_plan +1
        r(21, i_state="HIDDEN", i_gr_plan_id=None, stock_qty_change=-4)                   # no_plan +1
        r(22, i_state="DELETED", i_gr_plan_id=None, stock_qty_change=-5)                  # khong dem
        r(23, operation_type="D026006", i_gr_plan_id=None, stock_qty_change=-6)           # ADJUST khong dem
        r(24, i_gr_plan_id=None, stock_qty_change=-7, process_time=None)                  # no_plan +1, khong khong_ngay
        r(25, operation_type=CANCEL, stock_qty_change=-8, process_time=None, label_id=801)  # CANCEL khong ngay
        r(26, i_state="DELETED", stock_qty_change=-9, process_time=None)                  # DELETED khong ngay
        r(27, stock_qty_change=10, process_time=None)                                     # RETURN duong khong ngay
        r(28, i_state="HIDDEN", stock_qty_change=-0.5, process_time=None, label_id=802)   # khong_ngay +1
        rc = E.run()
        st = {}
        e = move_errs(db, "FAC01", st)
        mr = st.get("move_rt") or {}
        check("(o) dung rc=%s, --check sach %s" % (rc, e), rc == 0 and e == [])
        check("(o1) no_plan = 4 (6,20,21,24) %s" % (mr.get("no_plan"),), mr.get("no_plan") == 4)
        check("(o2) khong_ngay = (2, -17.5) (12,28; khong 24,25,26,27) %s" % (mr.get("khong_ngay"),),
              mr.get("khong_ngay") == (2, -17.5))
        check("(o2) cancel = 3 (3,4,25; khong 20 thieu phieu) %s" % (mr.get("cancel"),), mr.get("cancel") == 3)
        check("(o2) dau_trien_khai/am_sau_moc khong doi %s" % mr,
              mr.get("dau_trien_khai") == (3, -2.75) and mr.get("am_sau_moc") == (1, -2.0))
        o_old = old_rt(db, "FAC01")
        check("(o3) sau khi them dong: khoa cu giu nguyen cu=%s moi=%s" % (o_old, mr),
              all(o_old[k] == mr[k] for k in OLD_KEYS))
        check("(o3) khong_ngay khop dem doc lap %s" % (o_old["khong_ngay_doc_lap"],),
              o_old["khong_ngay_doc_lap"] == mr["khong_ngay"])

        # ------------------------------------------------------------------ (n11) DJVN truoc go-live
        lr.psql("CREATE DATABASE %s" % DJ)
        with open(FIXTURE, "r", encoding="utf-8") as f:
            schema = f.read()
        res = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", DJ, "-X", "-q", "-v", "ON_ERROR_STOP=1",
                  "-f", "-"], input=schema, stdin=None)
        check("nap fixture DJVN: %s" % res.stderr.strip()[-300:], res.returncode == 0)
        dins = lambda t, **kw: insert(DJ, t, "DJVN1", **kw)  # noqa: E731
        dins("t_md_line", line_id=1, part_id=1, i_code="L01", i_name="l1", i_state="RUNNING")
        dins("t_md_material_master", i_material_master_id=40, i_code="M1", i_name="m1", i_state="RUNNING")
        dins("t_md_production_order", i_prod_order_id=500, i_prod_order_no="PO1", line_id=1, model_id=42,
             i_plan_date="2026-06-17", i_prod_status="D019003", i_po_type="D020001", i_plan_qty=10, i_state="RUNNING")
        seed_plans(DJ, "DJVN1")
        seed_rt_plan(DJ, "DJVN1")
        dr = lambda hid, **kw: rt(DJ, "DJVN1", hid, **kw)  # noqa: E731
        dr(30, stock_qty_change=-4, process_time="2024-03-01 03:00")   # truoc moc dau trien khai + truoc go-live
        dr(31, stock_qty_change=-6, process_time="2026-05-31 16:59")   # 31/05 VN -> go-live cat
        dr(32, stock_qty_change=-3, process_time="2026-05-31 17:00")   # 01/06 VN -> giu, am_sau_moc
        dr(33, operation_type=CANCEL, stock_qty_change=-2, process_time="2026-07-01 03:00")  # CANCEL -> khong dem
        bc.build_db(DJ, "DJVN1")
        st = {}
        e = move_errs(DJ, "DJVN1", st)
        mr = st.get("move_rt") or {}
        check("(n11) DJVN --check sach %s" % e, e == [])
        check("(n11) DJVN core chi RT32,33: %s" % ids(DJ, "kind = 'RT'"), ids(DJ, "kind = 'RT'") == "RT32,RT33")
        check("(n11) DJVN dau_trien_khai (0, 0), am_sau_moc (1, -3), khong_ngay (0, 0) %s" % mr,
              mr.get("dau_trien_khai") == (0, 0.0) and mr.get("am_sau_moc") == (1, -3.0)
              and mr.get("khong_ngay") == (0, 0.0))
        # (o4) B04o DJVN: RETURN am khong ngay di qua moc go-live (ngay NULL di qua) -> khong_ngay; khoa cu == SQL cu
        dr(34, stock_qty_change=-5, process_time=None, label_id=803)       # khong_ngay
        dr(35, operation_type=CANCEL, stock_qty_change=-1, process_time=None, label_id=804)  # CANCEL -> khong
        dr(36, i_gr_plan_id=None, stock_qty_change=-2, process_time="2024-03-01 03:00")  # no_plan (truoc go-live)
        bc.build_db(DJ, "DJVN1")
        st = {}
        e = move_errs(DJ, "DJVN1", st)
        mr = st.get("move_rt") or {}
        o_old = old_rt(DJ, "DJVN1")
        check("(o4) DJVN --check sach %s" % e, e == [])
        check("(o4) DJVN khong_ngay (1, -5), am_sau_moc (1, -3), dau_trien_khai (0, 0) %s" % mr,
              mr.get("khong_ngay") == (1, -5.0) and mr.get("am_sau_moc") == (1, -3.0)
              and mr.get("dau_trien_khai") == (0, 0.0))
        check("(o4) DJVN khoa cu giu nguyen cu=%s moi=%s" % (o_old, mr), all(o_old[k] == mr[k] for k in OLD_KEYS))
        check("(o4) DJVN no_plan = 1 (khong co moc go-live, giong cu) %s" % (mr.get("no_plan"),),
              mr.get("no_plan") == 1)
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
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
