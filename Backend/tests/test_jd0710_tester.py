# -*- coding: utf-8 -*-
"""JD0710 — tester vòng 1: thêm ca cố phá cho _move_rt_note_sql (ngoài test_build_core_move_rt_nhanh của coder) +
đo thời gian các câu --check còn lại có thể chạy chậm ở cỡ TMS (OEE B08b, kg "least" a33f7f4, GI thiếu ngày :4316).

(m) FILTER lemma tổng quát: count(*) FILTER (WHERE f AND x) trên mọi dòng == count(*) FILTER (WHERE x) trên dòng
    WHERE f, với f/x đủ TRUE/FALSE/NULL (bảng VALUES nhỏ, không phụ thuộc schema raw) — chứng minh phép tách của
    JD0710 đúng cả khi f NULL (move_filter thực tế luôn boolean do NOT EXISTS, nhưng lemma phải đúng tổng quát).
(e) Ca cố phá bổ sung trên _move_rt_note_sql (so với SQL cũ b5cf6ea, chép ở test_build_core_move_rt_nhanh.old_sql):
    bảng trống, ranh giới đúng mốc MOVE_RT_DAU_TRIEN_KHAI (2024-09-01 00:00:00 / 23:59:59.999999 hôm trước),
    nhà máy lạ "ZZ99" (không có GO_LIVE_MONTH), stock_qty_change đúng 0 (không phải RETURN âm), toàn bộ dòng DELETED.
(p) Đo thời gian ở cỡ TMS (không phải test hỏng — chỉ PHAI SUA nếu > 60s):
    - _facts_oee_sums_sql trên mes_core giả (fact_production_scan 740k dòng theo B08b) — không có move_filter,
      không SubPlan tương quan, nhưng chưa từng đo thật (coder xác nhận chưa chạy qua --check của b5cf6ea).
    - kg "least" (a33f7f4, _kg_edge_src_sql nhánh KG_TREE) trên bảng cây line/process cỡ chục dòng.
    - GI thiếu ngày (:4316, move_filter("GI", f) trong FILTER) ở cỡ TMS: t_label 2 triệu dòng, t_good_issue_result
      740k dòng, 2% (14800 dòng) thiếu ngày — áp bi quan hơn thực tế (log TMS: hiếm, raw 20/09 GR chỉ 12/12 dòng)
      vì FILTER chỉ chạy SubPlan trên các dòng sống sót qua WHERE i_good_issue_date IS NULL.

Chạy:  python tests/test_jd0710_tester.py   (từ thư mục Backend). Không gọi Groq / MES, không build/đọc sun_dw.
Container tạm `sun_test_jd0710t_<ngẫu nhiên>` xoá bằng `docker rm -f -v` đúng tên đó.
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
NGUONG_GIAY = 60  # PHAI SUA neu cau --check qua nguong nay o co TMS


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def old_sql(factory):
    """SQL dem RT cua b5cf6ea (truoc JD0710) — chep nguyen tu test_build_core_move_rt_nhanh.old_sql de doi chieu."""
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


def gen_rt(rows):
    """Sinh du lieu RT nho, tham so hoa qua danh sach dict (moi dict = 1 dong t_stock_movement_adjustment_history).
    Dung cho cac ca bien gioi (bang trong, dung moc, nha may la, qty = 0, toan DELETED)."""
    q = lambda s: lr.psql(s, DB)  # noqa: E731
    q("TRUNCATE public.t_label, public.t_label_detail, public.t_stock_movement_adjustment_history")
    if not rows:
        return
    log = "now(), now(), 'u', 'u', 0"
    vals = []
    for r in rows:
        vals.append("({id}, 'FAC01', {log}, {state}, {pt}, {chg}, 0, {plan}, {lab}, 'FAC01', {op})".format(
            id=r["id"], log=log, state=lr._lit(r.get("state", "RUNNING")),
            pt="NULL" if r.get("pt") is None else "timestamp " + lr._lit(r["pt"]),
            chg=r.get("chg", 1), plan="NULL" if r.get("plan") is None else r["plan"],
            lab="NULL" if r.get("lab") is None else r["lab"], op=lr._lit(r.get("op", bc.MOVE_RT_RETURN))))
    q("INSERT INTO public.t_stock_movement_adjustment_history (stock_mov_adj_his_id, i_factory_code, i_dte_log_i, "
      "i_dte_log_u, i_usr_log_i, i_usr_log_u, i_version, i_state, process_time, stock_qty_change, bin_id, "
      "i_gr_plan_id, label_id, label_factory_code, operation_type) VALUES " + ", ".join(vals))
    # nhan song de khoi bi loai boi label_live khi can
    labs = sorted({r["lab"] for r in rows if r.get("lab") is not None})
    if labs:
        q("INSERT INTO public.t_label (label_id, i_factory_code, i_dte_log_i, i_dte_log_u, i_usr_log_i, i_usr_log_u, "
          "i_version, i_state, label_no) SELECT g, 'FAC01', {log}, 'RUNNING', 'L' || g FROM unnest(ARRAY[{ids}]) g"
          .format(log=log, ids=", ".join(str(x) for x in labs)))


def _match(name, factory):
    old, _ = run_old_new(old_sql(factory), bc._move_rt_note_sql(factory))
    check(name, old)
    return old


def run_old_new(sql_old, sql_new):
    o = lr.psql(sql_old, DB)
    n = lr.psql(sql_new, DB)
    return o == n, (o, n)


def docker_part():
    cname = "sun_test_jd0710t_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        lr.psql("CREATE SCHEMA IF NOT EXISTS {s}; CREATE TABLE {s}.{t} (kind text, object_type text); "
                "INSERT INTO {s}.{t} VALUES ('RT', 'D020004')".format(s=bc.SCHEMA, t=bc.MOVE_TABLE), DB)

        # ------------------------------------------------------------- (m) FILTER lemma tong quat, f/x NULL
        # CTE (khong dung TEMP TABLE: moi lr.psql() la mot ket noi psql rieng, bang TEMP chet ngay sau cau lenh do)
        lemma_cte = ("WITH lemma(f, x) AS (VALUES (true,true),(true,false),(true,null),(false,true),(false,false),"
                     "(false,null),(null,true),(null,false),(null,null)) ")
        old_cnt = lr.psql(lemma_cte + "SELECT count(*) FILTER (WHERE f AND x) FROM lemma", DB)[0]
        new_cnt = lr.psql(lemma_cte + "SELECT count(*) FILTER (WHERE x) FROM lemma WHERE f", DB)[0]
        check("(m) FILTER(WHERE f AND x) tren moi dong == FILTER(WHERE x) tren dong WHERE f, f/x du TRUE/FALSE/NULL: "
              "%s == %s" % (old_cnt, new_cnt), old_cnt == new_cnt)

        # ------------------------------------------------------------- (e1) bang trong
        gen_rt([])
        o, (ov, nv) = run_old_new(old_sql("FAC01"), bc._move_rt_note_sql("FAC01"))
        check("(e1) bang trong: SQL moi == SQL cu, khong crash (%s / %s)" % (ov, nv), o)

        # ------------------------------------------------------------- (e2) dung moc MOVE_RT_DAU_TRIEN_KHAI
        # process_time la UTC, dx = (process_time + 7h)::date -> ngay VN. Moc VN 2024-09-01 00:00:00 ung voi
        # process_time UTC 2024-08-31 17:00:00; truoc moc 1 micro giay VN ung voi UTC 2024-08-31 16:59:59.999999.
        gen_rt([
            {"id": 1, "lab": 1, "plan": 1, "op": bc.MOVE_RT_RETURN, "chg": -5, "pt": "2024-08-31 16:59:59.999999"},
            {"id": 2, "lab": 2, "plan": 2, "op": bc.MOVE_RT_RETURN, "chg": -3, "pt": "2024-08-31 17:00:00"},
            {"id": 3, "lab": 3, "plan": 3, "op": bc.MOVE_RT_CANCEL, "chg": -1, "pt": "2024-08-31 17:00:00"},
        ])
        o, (ov, nv) = run_old_new(old_sql("FAC01"), bc._move_rt_note_sql("FAC01"))
        check("(e2) dung moc 2024-09-01 00:00:00 (VN, process_time UTC -7h): SQL moi == SQL cu (%s)" % (nv,), o)
        v = nv[0].split("|")
        check("(e2) dong 2024-08-31 23:59:59.999999 VN roi vao truoc moc (n1=1), dong 2024-09-01 00:00:00 VN "
              "vao tu moc (n2=1): %s" % v, v[4] == "1" and v[6] == "1")

        # ------------------------------------------------------------- (e3) nha may la (khong co GO_LIVE_MONTH)
        gen_rt([
            {"id": 1, "lab": 1, "plan": 1, "op": bc.MOVE_RT_RETURN, "chg": -5, "pt": "2023-01-01 00:00:00"},
            {"id": 2, "lab": 2, "plan": 2, "op": bc.MOVE_RT_CANCEL, "chg": -2, "pt": None},
        ])
        check("(e3) 'ZZ99' khong trong GO_LIVE_MONTH -> go_live_date None", bc.go_live_date("ZZ99") is None)
        o, (ov, nv) = run_old_new(old_sql("ZZ99"), bc._move_rt_note_sql("ZZ99"))
        check("(e3) nha may la 'ZZ99': SQL moi == SQL cu, khong CoreError (%s)" % (nv,), o)

        # ------------------------------------------------------------- (e4) stock_qty_change = 0 (bien, khong am)
        gen_rt([
            {"id": 1, "lab": 1, "plan": 1, "op": bc.MOVE_RT_RETURN, "chg": 0, "pt": "2025-01-01 00:00:00"},
            {"id": 2, "lab": 2, "plan": 2, "op": bc.MOVE_RT_RETURN, "chg": -0.0001, "pt": "2025-01-01 00:00:00"},
        ])
        o, (ov, nv) = run_old_new(old_sql("FAC01"), bc._move_rt_note_sql("FAC01"))
        check("(e4) stock_qty_change = 0 khong tinh la am: SQL moi == SQL cu (%s)" % (nv,), o)
        v = nv[0].split("|")
        check("(e4) chi 1 dong am duoc dem (chg=-0.0001), dong chg=0 khong vao bucket nao: n2=1 %s" % v, v[6] == "1")

        # ------------------------------------------------------------- (e5) toan bo dong DELETED (f luon FALSE)
        gen_rt([
            {"id": 1, "lab": 1, "plan": 1, "op": bc.MOVE_RT_RETURN, "chg": -5, "pt": "2025-01-01 00:00:00",
             "state": "DELETED"},
            {"id": 2, "lab": None, "plan": None, "op": bc.MOVE_RT_CANCEL, "chg": -1, "pt": None, "state": "DELETED"},
        ])
        o, (ov, nv) = run_old_new(old_sql("FAC01"), bc._move_rt_note_sql("FAC01"))
        check("(e5) toan bo dong DELETED: SQL moi == SQL cu (%s)" % (nv,), o)
        v = nv[0].split("|")
        check("(e5) cac bucket co move_filter deu 0 (cn, dup, n1, n2, n3)", v[2] == "0" and v[3] == "0" and
              v[4] == "0" and v[6] == "0" and v[8] == "0")
        check("(e5) no_plan CAN i_state song (STATE_LIVE) nen khong dem dong DELETED: np=%s" % v[0], v[0] == "0")

        # ------------------------------------------------------------- (p0) OEE B08b (_facts_oee_sums_sql) o co TMS
        # Chi can cot ma _facts_oee_sums_sql dung toi (khong phai schema that cua core_20/40/55 — chi do hieu nang
        # cua GROUP BY / JOIN, khong co move_filter / SubPlan tuong quan nen rui ro thap, nhung coder xac nhan CHUA
        # TUNG do thuc qua --check cua b5cf6ea nen van do rieng o day).
        lr.psql("DROP SCHEMA IF EXISTS mes_core CASCADE; CREATE SCHEMA mes_core", DB)
        lr.psql("CREATE TABLE mes_core.fact_line_work_minutes (factory text, line_id bigint, line_code text, "
                "date date, minutes numeric, fixed_segments int, overlap boolean, night_scan_no_calendar boolean)",
                DB)
        lr.psql("CREATE TABLE mes_core.fact_loss_time (factory text, line_id bigint, line_code text, date date, "
                "minutes numeric, scope text, is_valid boolean, productivity text)", DB)
        lr.psql("CREATE TABLE mes_core.fact_production_scan (factory text, line_id bigint, line_code text, "
                "date date, qty numeric, po_id bigint, po_factory_code text)", DB)
        lr.psql("CREATE TABLE mes_core.fact_defect (factory text, line_id bigint, line_code text, date date, "
                "qty numeric, level text, input_type text)", DB)
        lr.psql("CREATE TABLE mes_core.fact_production_order (factory text, po_id bigint, tact_sec numeric)", DB)
        lr.psql("CREATE TABLE mes_core.%s (factory text, line_id bigint, date date, line_code text, "
                "work_minutes numeric, line_loss_minutes numeric, out_qty numeric, "
                "defect_qty_manual numeric, fixed_shifts int, overlap boolean, "
                "night_scan_no_calendar boolean, ideal_minutes numeric, no_tact_qty numeric)" % bc.FACTS_OEE_TABLE, DB)
        n_scan = 740000
        t0 = time.monotonic()
        lr.psql("INSERT INTO mes_core.fact_line_work_minutes SELECT 'FAC01', g % 28 + 1, 'L' || (g % 28 + 1), "
                "date '2026-01-01' + (g % 270), 480, 0, false, false FROM generate_series(1, 7560) g", DB)
        lr.psql("INSERT INTO mes_core.fact_loss_time SELECT 'FAC01', g % 28 + 1, 'L' || (g % 28 + 1), "
                "date '2026-01-01' + (g % 270), 10, 'production', true, 'Y' FROM generate_series(1, 7560) g", DB)
        lr.psql("INSERT INTO mes_core.fact_production_order SELECT 'FAC01', g, 60 + g % 120 "
                "FROM generate_series(1, 20000) g", DB)
        lr.psql("INSERT INTO mes_core.fact_production_scan SELECT 'FAC01', g % 28 + 1, 'L' || (g % 28 + 1), "
                "date '2026-01-01' + (g % 270), 1 + g % 50, g % 20000 + 1, 'FAC01' "
                "FROM generate_series(1, {n}) g".format(n=n_scan), DB)
        lr.psql("INSERT INTO mes_core.fact_defect SELECT 'FAC01', g % 28 + 1, 'L' || (g % 28 + 1), "
                "date '2026-01-01' + (g % 270), 1 + g % 5, 'product', 'MANUAL' FROM generate_series(1, 20000) g", DB)
        lr.psql("ANALYZE mes_core.fact_line_work_minutes; ANALYZE mes_core.fact_loss_time; "
                "ANALYZE mes_core.fact_production_scan; ANALYZE mes_core.fact_defect; "
                "ANALYZE mes_core.fact_production_order", DB)
        print("  (p0) sinh du lieu OEE co TMS: %.1f s (fact_production_scan %d dong)"
              % (time.monotonic() - t0, n_scan))
        t0 = time.monotonic()
        r = lr.psql("SET statement_timeout = '%ds'; %s" % (NGUONG_GIAY, bc._facts_oee_sums_sql()), DB)
        secs = time.monotonic() - t0
        print("  (p0) OEE B08b (_facts_oee_sums_sql): %.1f s, %d dong (line x ngay)" % (secs, len(r)))
        check("(p0) OEE B08b (_facts_oee_sums_sql) < %d s o co TMS, %d dong scan (%.1f s)"
              % (NGUONG_GIAY, n_scan, secs), secs < NGUONG_GIAY)

        # ------------------------------------------------------------- (p1) kg "least" (a33f7f4) — bang cay nho
        # (rel "chua" cua KG_TREE: plant/team/group/part/line/process/work_station/equipment, that ~tens dong moi
        # bang) — chi can nhanh plant->team de do, cac nhanh con deu cung mot cau SQL hinh thai (UNION ALL moi loai)
        lr.psql("INSERT INTO public.t_md_factory (factory_id, i_factory_code, i_dte_log_i, i_dte_log_u, i_usr_log_i, "
                "i_usr_log_u, i_version, i_state) VALUES (1, 'FAC01', now(), now(), 'u', 'u', 0, 'RUNNING')", DB)
        lr.psql("INSERT INTO public.t_md_plant (plant_id, i_factory_code, i_dte_log_i, i_dte_log_u, i_usr_log_i, "
                "i_usr_log_u, i_version, i_state, i_code, i_name, factory_id, factory_i_factory_code) SELECT g, "
                "'FAC01', now(), now(), 'u', 'u', 0, 'RUNNING', 'P' || g, 'P' || g, 1, 'FAC01' "
                "FROM generate_series(1, 5) g", DB)
        t0 = time.monotonic()
        r = lr.psql(bc._kg_edge_src_sql("FAC01", rels=("chua",)), DB)
        secs = time.monotonic() - t0
        print("  (p1) kg 'least' (a33f7f4, KG_TREE plant->team, cay nho): %.2f s, %d canh" % (secs, len(r)))
        check("(p1) kg 'least' < %d s o bang cay nho (%.2f s)" % (NGUONG_GIAY, secs), secs < NGUONG_GIAY)

        # ------------------------------------------------------------- (p2) GI thieu ngay (:4316) o co TMS
        n_label, n_gi, pct_null = 2000000, 740000, 0.02
        t0 = time.monotonic()
        q = lambda s: lr.psql(s, DB)  # noqa: E731
        q("TRUNCATE public.t_label, public.t_label_detail, public.t_good_issue_result")
        log = "now(), now(), 'u', 'u', 0"
        q("INSERT INTO public.t_label_detail (label_detail_id, i_factory_code, i_dte_log_i, i_dte_log_u, i_usr_log_i, "
          "i_usr_log_u, i_version, i_state) SELECT g, 'FAC01', {log}, 'RUNNING' FROM generate_series(1, 205) g"
          .format(log=log))
        q("INSERT INTO public.t_label (label_id, i_factory_code, i_dte_log_i, i_dte_log_u, i_usr_log_i, i_usr_log_u, "
          "i_version, i_state, label_no, label_detail_id, label_detail_factory_code) SELECT g, 'FAC01', {log}, "
          "'RUNNING', 'L' || g, g % 205 + 1, 'FAC01' FROM generate_series(1, {n}) g".format(log=log, n=n_label))
        n_null = int(n_gi * pct_null)
        q("INSERT INTO public.t_good_issue_result (gi_result_id, i_factory_code, i_dte_log_i, i_dte_log_u, "
          "i_usr_log_i, i_usr_log_u, i_version, i_state, gi_qty, i_gi_plan_id, label_id, label_factory_code, "
          "operation_type, i_good_issue_date) SELECT g, 'FAC01', {log}, 'RUNNING', 1, g % 1000 + 1, "
          "(g::bigint * 7919) % {nl} + 1, 'FAC01', 'production', "
          "CASE WHEN g <= {nn} THEN NULL ELSE '2025-01-01' END FROM generate_series(1, {n}) g"
          .format(log=log, nl=n_label, nn=n_null, n=n_gi))
        q("ANALYZE public.t_label; ANALYZE public.t_good_issue_result")
        print("  (p2) sinh du lieu co TMS GI: %.1f s (t_label %d, t_good_issue_result %d, %d dong thieu ngay)"
              % (time.monotonic() - t0, n_label, n_gi, n_null))
        for fac in ("FAC01", "DJVN1"):
            sql = ("SELECT count(*) FILTER (WHERE {f}) || '|' || count(*) FROM public.t_good_issue_result g "
                   "WHERE g.{live} AND g.i_good_issue_date IS NULL"
                   .format(f=bc.move_filter("GI", fac), live=bc.STATE_LIVE))
            t0 = time.monotonic()
            r = lr.psql("SET statement_timeout = '%ds'; %s" % (NGUONG_GIAY, sql), DB)
            secs = time.monotonic() - t0
            print("  (p2) GI thieu ngay %s: %.1f s -> %s" % (fac, secs, r))
            check("(p2) %s GI thieu ngay (:4316) < %d s o co TMS, 2%% thieu ngay (%.1f s)" % (fac, NGUONG_GIAY, secs),
                  len(r) == 1 and secs < NGUONG_GIAY)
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
