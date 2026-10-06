# -*- coding: utf-8 -*-
"""JD0710 — cau dem nhanh RT cua _check_move (B04k/B04n/B04o) phai chay nhanh o co TMS that, KHONG doi so.

Job dem 07/10 (b5cf6ea) TMS SAI o buoc --check: cau dem RT qua CHECK_STATEMENT_TIMEOUT 120 s (dong log cuoi cua
_check_move la 'vat tu theo nhan', stats move_* con '?'). Thoi gian cau nay o cac dem: 0.4 s (truoc B09c2b6) -> 15 s
(04/10, 05/10) -> > 120 s (06/10). Ly do: move_filter co NOT EXISTS nhan/dot in DELETED (B09c2b6) nam trong FILTER
-> SubPlan tuong quan cho tung dong x 7 FILTER, moi lan quet tron t_label (raw khong co index, ~2 trieu dong).

(s1) du lieu nho, co nhan DELETED / dot in DELETED / nhan mo coi / khong nhan / thieu phieu / DELETED / ngay NULL /
     dong y het: SQL moi (_move_rt_note_sql) == SQL cu (chep nguyen tu b5cf6ea) cho FAC01 va DJVN1 (moc go-live).
(s2) dot bien: bo WHERE move_filter o nhanh dem -> khac SQL cu; bo luat nhan DELETED -> khac (phep so bat duoc lech).
(s3) EXPLAIN: SQL moi khong con SubPlan, co Anti Join; SQL cu co SubPlan (phep kiem nhan ra dang cham).
(s4) co TMS (t_label 2 trieu, t_label_detail 82k, lich su 513k, ~4k dong RETURN/CANCEL — gap doi TMS that): SQL moi
     < 30 s ca hai nha may; SQL cu voi statement_timeout 30 s bi huy (do cham that, khong chi tren giay).

Chay:  python tests/test_build_core_move_rt_nhanh.py   (tu thu muc Backend). Khong goi Groq / MES.
Container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do.
"""
import io
import os
import secrets
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _fact_base import DB, ENV_KEYS, IMAGE, docker_ok, restore_env, sh, start_db  # noqa: E402

fails = 0
n_checks = 0
NGUONG_GIAY = 30


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def old_sql(factory):
    """SQL dem RT cua b5cf6ea (truoc JD0710), chep nguyen de so: move_filter nam trong tung FILTER."""
    t = bc.MOVE_TABLE
    src, a, _key, dx = bc.MOVE_SOURCE["RT"]
    neg = "{f} AND {a}.operation_type = {ret} AND {a}.stock_qty_change < 0".format(
        f=bc.move_filter("RT", factory), a=a, ret=lr._lit(bc.MOVE_RT_RETURN))
    return ("SELECT count(*) FILTER (WHERE {a}.{live} AND {a}.operation_type IN ({ops}) "
            "AND {a}.i_gr_plan_id IS NULL) || '|' || (SELECT count(*) FROM {sc}.{t} WHERE kind = 'RT' AND object_type IS DISTINCT FROM {rt}) "
            "|| '|' || count(*) FILTER (WHERE {f} AND {a}.operation_type = {cancel}) "
            "|| '|' || (SELECT coalesce(sum(n - 1), 0) FROM (SELECT count(*) AS n FROM public.{s} {a} "
            "WHERE {f} GROUP BY {a}.i_gr_plan_id, {a}.label_id, {a}.operation_type, {a}.stock_qty_change, "
            "{a}.process_time, {a}.bin_id HAVING count(*) > 1) x) "
            "|| '|' || count(*) FILTER (WHERE {neg} AND {d} < {moc}) "
            "|| '|' || coalesce(sum({a}.stock_qty_change) FILTER (WHERE {neg} AND {d} < {moc}), 0) "
            "|| '|' || count(*) FILTER (WHERE {neg} AND {d} >= {moc}) "
            "|| '|' || coalesce(sum({a}.stock_qty_change) FILTER (WHERE {neg} AND {d} >= {moc}), 0) "
            "|| '|' || count(*) FILTER (WHERE {neg} AND {d} IS NULL) "
            "|| '|' || coalesce(sum({a}.stock_qty_change) FILTER (WHERE {neg} AND {d} IS NULL), 0) "
            "FROM public.{s} {a}"
            .format(s=lr._q(src), a=a, live=bc.STATE_LIVE, ops=", ".join(lr._lit(x) for x in bc.MOVE_RT_OPS),
                    sc=bc.SCHEMA, t=t, rt=lr._lit(bc.MOVE_RT_GR_TYPE), f=bc.move_filter("RT", factory),
                    cancel=lr._lit(bc.MOVE_RT_CANCEL), neg=neg, d=dx, moc=lr._lit(bc.MOVE_RT_DAU_TRIEN_KHAI)))


def gen(n_label, n_detail, n_hist, rt_every):
    """Sinh raw bang generate_series (khong index, nhu raw that). Moi dong lich su chia theo phan du de co du loai dong
    ma move_filter phan biet; dong id > n_hist la ban sao y het (dem dup)."""
    q = lambda s: lr.psql(s, DB)  # noqa: E731
    q("TRUNCATE public.t_label, public.t_label_detail, public.t_stock_movement_adjustment_history")
    log = "now(), now(), 'u', 'u', 0"
    q("INSERT INTO public.t_label_detail (label_detail_id, i_factory_code, i_dte_log_i, i_dte_log_u, i_usr_log_i, "
      "i_usr_log_u, i_version, i_state) SELECT g, 'FAC01', {log}, CASE WHEN g % 101 = 0 THEN 'DELETED' ELSE 'RUNNING' END "
      "FROM generate_series(1, {n}) g".format(log=log, n=n_detail))
    q("INSERT INTO public.t_label (label_id, i_factory_code, i_dte_log_i, i_dte_log_u, i_usr_log_i, i_usr_log_u, "
      "i_version, i_state, label_no, label_detail_id, label_detail_factory_code) SELECT g, 'FAC01', {log}, "
      "CASE WHEN g % 97 = 0 THEN 'DELETED' ELSE 'RUNNING' END, 'L' || g, g % {nd} + 1, 'FAC01' "
      "FROM generate_series(1, {n}) g".format(log=log, n=n_label, nd=n_detail))
    q("INSERT INTO public.t_stock_movement_adjustment_history (stock_mov_adj_his_id, i_factory_code, i_dte_log_i, "
      "i_dte_log_u, i_usr_log_i, i_usr_log_u, i_version, i_state, process_time, stock_qty_change, bin_id, i_gr_plan_id, "
      "label_id, label_factory_code, operation_type) SELECT g, 'FAC01', {log}, "
      "CASE WHEN g % 53 = 0 THEN 'DELETED' ELSE 'RUNNING' END, "
      "CASE WHEN g % 7 = 0 THEN NULL ELSE timestamp '2023-06-01' + (g % 1200) * interval '1 day' "
      "+ (g % 24) * interval '1 hour' END, "
      "CASE WHEN g % 3 = 0 THEN -(1 + g % 5) ELSE 1 + g % 7 END, g % 10, "
      "CASE WHEN g % 61 = 0 THEN NULL ELSE g % 50 + 1 END, "
      "CASE WHEN g % 89 = 0 THEN NULL WHEN g % 83 = 0 THEN {nl} + g ELSE (g::bigint * 7919) % {nl} + 1 END, 'FAC01', "
      "CASE WHEN g % {e} = 0 THEN 'D026012' WHEN g % {e} = 1 THEN 'D026013' ELSE 'D026006' END "
      "FROM generate_series(1, {n}) g".format(log=log, n=n_hist, nl=n_label, e=rt_every))
    q("INSERT INTO public.t_stock_movement_adjustment_history SELECT * FROM public.t_stock_movement_adjustment_history "
      "WHERE stock_mov_adj_his_id % 409 = 0")
    q("ANALYZE public.t_label; ANALYZE public.t_label_detail; ANALYZE public.t_stock_movement_adjustment_history")


def run(sql, timeout=None):
    head = "SET statement_timeout = '%ds'; " % timeout if timeout else ""
    t0 = time.monotonic()
    r = lr.psql(head + sql, DB)
    return r, time.monotonic() - t0


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        lr.psql("CREATE SCHEMA IF NOT EXISTS {s}; CREATE TABLE {s}.{t} (kind text, object_type text); "
                "INSERT INTO {s}.{t} VALUES ('RT', 'D020004'), ('RT', 'D020001'), ('RT', NULL), ('GR', 'D020001')"
                .format(s=bc.SCHEMA, t=bc.MOVE_TABLE), DB)
        # ------------------------------------------------------------------ (s1) so khong doi
        gen(5000, 205, 12000, 8)
        n_dead = lr.psql("SELECT count(*) FROM public.t_stock_movement_adjustment_history h WHERE h.operation_type "
                         "IN ('D026012', 'D026013') AND h.i_gr_plan_id IS NOT NULL AND " + bc.label_dead("h"), DB)
        check("(s1) du lieu co dong RT cua nhan/dot in DELETED %s" % n_dead, n_dead and int(n_dead[0]) > 20)
        old_of = {}
        for fac in ("FAC01", "DJVN1"):
            old, _ = run(old_sql(fac))
            old_of[fac] = old
            new, _ = run(bc._move_rt_note_sql(fac))
            check("(s1) %s SQL moi == SQL cu: %s / %s" % (fac, new, old), new == old and len(new) == 1)
            v = new[0].split("|") if new else []
            # DJVN1: moc go-live 2026-06 cat het RETURN am truoc 2024-09 (va o du lieu nho, het ban sao y het) -> hai
            # bucket do bang 0 la dung
            live = v[2:3] + v[6:] if fac == "DJVN1" else v[2:]
            check("(s1) %s du 10 so, bucket khac 0 %s" % (fac, v),
                  len(v) == 10 and all(x not in ("0", "0.0") for x in live) and v[1] == "2")
        # ------------------------------------------------------------------ (s2) dot bien
        new_sql = bc._move_rt_note_sql("FAC01")
        tail = " WHERE %s) q" % bc.move_filter("RT", "FAC01")
        check("(s2) SQL moi ket thuc bang WHERE move_filter", new_sql.endswith(tail))
        mut = new_sql[:-len(tail)] + ") q"
        check("(s2) dot bien bo WHERE move_filter -> khac SQL cu", run(mut)[0] != old_of["FAC01"])
        dead = bc.label_live("h")
        check("(s2) SQL moi co luat nhan DELETED", dead in new_sql)
        mut = new_sql.replace(dead, "true")
        check("(s2) dot bien bo luat nhan DELETED -> khac SQL cu", run(mut)[0] != old_of["FAC01"])
        # ------------------------------------------------------------------ (s3) dang ke hoach
        for fac in ("FAC01", "DJVN1"):
            plan_new = "\n".join(lr.psql("EXPLAIN " + bc._move_rt_note_sql(fac), DB))
            plan_old = "\n".join(lr.psql("EXPLAIN " + old_sql(fac), DB))
            check("(s3) %s SQL moi khong SubPlan, co Anti Join" % fac,
                  "SubPlan" not in plan_new and "Anti Join" in plan_new)
            check("(s3) %s SQL cu co SubPlan (dang cham)" % fac, "SubPlan" in plan_old)
        # ------------------------------------------------------------------ (s4) co TMS
        t0 = time.monotonic()
        gen(2000000, 82000, 513000, 250)
        n_rt = lr.psql("SELECT count(*) FROM public.t_stock_movement_adjustment_history "
                       "WHERE operation_type IN ('D026012', 'D026013')", DB)
        print("  sinh du lieu co TMS: %.1f s, %s dong RETURN/CANCEL" % (time.monotonic() - t0, n_rt[0] if n_rt else "?"))
        for fac in ("FAC01", "DJVN1"):
            r, secs = run(bc._move_rt_note_sql(fac), timeout=120)
            print("  SQL moi %s: %.1f s -> %s" % (fac, secs, r))
            check("(s4) %s SQL moi < %d s (%.1f s)" % (fac, NGUONG_GIAY, secs), len(r) == 1 and secs < NGUONG_GIAY)
        try:
            _, secs = run(old_sql("FAC01"), timeout=NGUONG_GIAY)
            print("  SQL cu FAC01: %.1f s" % secs)
            check("(s4) SQL cu phai qua %d s o co TMS (%.1f s)" % (NGUONG_GIAY, secs), False)
        except lr.LoadError as e:
            check("(s4) SQL cu bi huy vi statement timeout: %s" % str(e)[-120:], "statement timeout" in str(e))
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])


_ENV0 = {k: os.environ.get(k) for k in ENV_KEYS}
if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)
restore_env(_ENV0)
print("%d/%d ca dung" % (n_checks - fails, n_checks))
print("%s — %d loi" % ("DAT" if fails == 0 else "HONG", fails))
sys.exit(1 if fails else 0)
