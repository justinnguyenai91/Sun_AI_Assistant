# -*- coding: utf-8 -*-
"""B63 — core_98_kg_tt.sql phai nhanh o co TMS that khi fact_* vua tao TRONG transaction build (khong thong ke), KHONG
doi so.

Job dem 11/10 (2484bb9) TMS va DJVN qua DW_BUILD_TIMEOUT 1800 s o `CREATE TABLE mes_core_new.kg_tt_edge`. EXPLAIN tren
ban sao raw TMS 10/10: fact_stock_move vua tao khong thong ke -> 6 dieu kien loc uoc 1 dong (that 174.766) -> planner
noi t_label (2 trieu) x fact_stock_move CHI theo ma nha may (lop tuong duong t.i_factory_code = g.label_factory_code =
m.factory) = gan tich Descartes. Sua: ANALYZE fact_stock_move / fact_production_order dau file, ANALYZE kg_tt_node sau
khi tao -> 24,5 s.

(s) tinh: file co dung 2 cau ANALYZE (dau file truoc moi CREATE, kg_tt_node sau CREATE INDEX truoc kg_tt_edge); bo
    hai cau do thi ra SQL cu (chi khac chu thich) -> phep so (b) so voi ban cu that.
(a) bang rong (raw + fact rong): SQL moi chay xong, 0 nut / 0 canh, khong loi.
(b) du lieu nho hai nha may (FAC01 / DJVN1 id trung nhau, nhan / dot in DELETED, PO ngoai fact, GI nhan nha may
    khac, ngay NULL, vat tu khong noi): kg_tt_node / kg_tt_edge cua SQL moi == SQL cu (md5 tung dong) ca hai nha may,
    va du ca 3 rel + 2 loai nut (phep so khong rong).
(c) co TMS (t_label 2 trieu, t_serial_label 1,8 trieu, GI 185k, fact_stock_move 360k / 175k dong xuat SX), fact tao
    trong transaction -> pg_stats rong (dung canh build): EXPLAIN kg_tt_edge cua SQL moi khong co phep noi CHI theo
    ma nha may va khong Nested Loop quet tron t_label / t_good_issue_result; SQL cu co (phep kiem nhan ra dang cham).
(d) co TMS: ca file SQL moi < NGUONG_GIAY; dot bien bo ANALYZE (= SQL cu) voi statement_timeout NGUONG_GIAY bi huy.

Chay:  python tests/test_build_core_kg_tt_nhanh.py   (tu thu muc Backend). Khong goi Groq / MES.
Container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do. Moi kich ban BEGIN ... ROLLBACK.
"""
import io
import json
import os
import re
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
NGUONG_GIAY = 60          # statement_timeout cho dot bien SQL cu (SQL cu treo > 1800 s)
NGUONG_MOI_GIAY = 180     # SQL moi: ranh 31 s, load 16 tren 113 toi 83 s (tester B63) -> chua bien
TT = "core_98_kg_tt.sql"
EDGE = "CREATE TABLE mes_core_new.kg_tt_edge AS"
RAW = ("t_label", "t_label_detail", "t_serial_label", "t_serial_label_detail", "t_good_issue_result",
       "t_md_material_master")
LOG = "now(), now(), 'u', 'u', 0"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def sql_new():
    with open(os.path.join(bc.SQL_DIR, TT), encoding="utf-8") as f:
        return f.read()


ANALYZE_RX = re.compile(r"^ANALYZE [^;]*;\n", re.M)


def sql_old():
    """SQL truoc B63 = file hien tai bo cac cau ANALYZE (diff cua B63 chi la hai cau do — (s) kiem)."""
    return ANALYZE_RX.sub("", sql_new())


def explain_of(sql):
    """Cat file o cau kg_tt_edge: EXPLAIN (FORMAT JSON) thay cho CREATE, bo CREATE INDEX canh phia sau."""
    head, tail = sql.split(EDGE, 1)
    body = tail.split("CREATE INDEX ON mes_core_new.kg_tt_edge", 1)[0]
    return head + "EXPLAIN (FORMAT JSON) " + EDGE + body


def script(cname, body, factory="FAC01", timeout=None):
    """Chay `body` trong BEGIN ... ROLLBACK (nhu build_core: -v factory, ON_ERROR_STOP). Tra (rc, stdout, stderr)."""
    head = "BEGIN;\nSET LOCAL statement_timeout = '%ds';\n" % (timeout or 600)
    r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", DB, "-X", "-q", "-A", "-t",
            "-v", "ON_ERROR_STOP=1", "-v", "factory=" + factory, "-f", "-"],
           input=head + body + "\nROLLBACK;\n", stdin=None)
    return r.returncode, r.stdout or "", r.stderr or ""


def facts(n_po, n_move, n_gi_prod, factory):
    """fact_production_order / fact_stock_move toi thieu cho kg_tt, TAO TRONG transaction (khong thong ke, nhu build),
    cung index nhu core_20 / core_80. Dong xuat SX: src_id = gi_result_id; con lai dong nhap / xuat khac."""
    f = lr._lit(factory)
    return (
        "CREATE SCHEMA mes_core_new;\n"
        "CREATE TABLE mes_core_new.fact_production_order AS SELECT {f}::text AS factory, g::bigint AS po_id "
        "FROM generate_series(1, {npo}) g;\n"
        "CREATE INDEX ON mes_core_new.fact_production_order (po_id);\n"
        "CREATE TABLE mes_core_new.fact_stock_move AS SELECT {f}::text AS factory, g::bigint AS src_id, "
        "CASE WHEN g <= {ngi} THEN 'GI' WHEN g % 3 = 0 THEN 'GI' ELSE 'GR' END AS kind, "
        "CASE WHEN g <= {ngi} THEN 'production' WHEN g % 3 = 0 THEN 'shipping' ELSE 'purchase' END AS move_type, "
        "CASE WHEN g % 211 = 0 THEN NULL ELSE date '2026-01-01' + (g % 280) END AS date, "
        "CASE WHEN g % 223 = 0 THEN NULL ELSE 'M' || (g % 2000) END::varchar AS material_code, "
        "'L' || g AS label_no, "
        "CASE WHEN g <= {ngi} THEN (g % ({npo} + 40)) + 1 END::bigint AS po_id, "
        "CASE WHEN g <= {ngi} AND g % 401 <> 0 THEN {f} WHEN g <= {ngi} THEN 'XX' END::text AS po_factory_code "
        "FROM generate_series(1, {nm}) g;\n"
        "CREATE INDEX ON mes_core_new.fact_stock_move (kind, date);\n"
        "CREATE INDEX ON mes_core_new.fact_stock_move (material_code);\n"
        "CREATE INDEX ON mes_core_new.fact_stock_move (label_no);\n"
        "SELECT 'stats|' || count(*) FROM pg_stats WHERE schemaname = 'mes_core_new';\n"
        .format(f=f, npo=n_po, nm=n_move, ngi=n_gi_prod))


def gen_raw(factory, n_label, n_detail, n_serial, n_sdetail, n_gi, n_mat, other=None):
    """Raw cua mot nha may (khong index, ANALYZE nhu load_raw). `other`: ma nha may khac cho mot phan khoa noi
    (GI tro nhan nha may kia, dot in serial nha may kia) — id trung giua hai nha may la co y."""
    q = lambda s: lr.psql(s, DB)  # noqa: E731
    f, o = lr._lit(factory), lr._lit(other or factory)
    q("INSERT INTO public.t_md_material_master (i_material_master_id, i_factory_code, i_dte_log_i, i_dte_log_u, "
      "i_usr_log_i, i_usr_log_u, i_version, i_state, i_code, i_name, i_dom_exp, i_material_type, i_mrp_type, "
      "i_price_control, i_prod_type, i_status) SELECT g, {f}, {log}, 'RUNNING', 'M' || g, 'x', 'x', 'x', 'x', 'x', "
      "'x', 'x' FROM generate_series(1, {n}) g".format(f=f, log=LOG, n=n_mat))
    q("INSERT INTO public.t_label_detail (label_detail_id, i_factory_code, i_dte_log_i, i_dte_log_u, i_usr_log_i, "
      "i_usr_log_u, i_version, i_state, i_material_id, i_material_factory_code) SELECT g, {f}, {log}, "
      "CASE WHEN g % 101 = 0 THEN 'DELETED' ELSE 'RUNNING' END, "
      "CASE WHEN g % 37 = 0 THEN NULL ELSE g % ({nm} + 30) + 1 END, {f} "
      "FROM generate_series(1, {n}) g".format(f=f, log=LOG, n=n_detail, nm=n_mat))
    q("INSERT INTO public.t_label (label_id, i_factory_code, i_dte_log_i, i_dte_log_u, i_usr_log_i, i_usr_log_u, "
      "i_version, i_state, label_no, lot_no, label_detail_id, label_detail_factory_code) SELECT g, {f}, "
      "timestamp '2026-01-01' + (g % 5000) * interval '1 hour', now(), 'u', 'u', 0, "
      "CASE WHEN g % 97 = 0 THEN 'DELETED' WHEN g % 89 = 0 THEN 'DELETE' ELSE 'RUNNING' END, 'TL' || g, "
      "CASE WHEN g % 7 = 0 THEN NULL WHEN g % 11 = 0 THEN '' ELSE 'LOT' || (g % 900) END, "
      "g % {nd} + 1, {f} FROM generate_series(1, {n}) g".format(f=f, n=n_label, nd=n_detail))
    q("INSERT INTO public.t_serial_label_detail (label_detail_id, i_factory_code, i_prod_order_id, "
      "i_prod_order_factory_code) SELECT g, {f}, CASE WHEN g % 53 = 0 THEN NULL ELSE g % 3440 + 1 END, "
      "CASE WHEN g % 59 = 0 THEN {o} ELSE {f} END FROM generate_series(1, {n}) g".format(f=f, o=o, n=n_sdetail))
    q("INSERT INTO public.t_serial_label (label_id, i_factory_code, label_detail_id, serial_label_detail_factory_code) "
      "SELECT g, {f}, g % {nsd} + 1, CASE WHEN g % 61 = 0 THEN {o} ELSE {f} END "
      "FROM generate_series(1, {n}) g".format(f=f, o=o, n=n_serial, nsd=n_sdetail))
    q("INSERT INTO public.t_good_issue_result (gi_result_id, i_factory_code, i_dte_log_i, i_dte_log_u, i_usr_log_i, "
      "i_usr_log_u, i_version, i_state, label_id, label_factory_code, label_no) SELECT g, {f}, {log}, 'RUNNING', "
      "CASE WHEN g % 67 = 0 THEN NULL ELSE (g::bigint * 7919) % {nl} + 1 END, "
      "CASE WHEN g % 43 = 0 THEN {o} ELSE {f} END, 'TL' || g FROM generate_series(1, {n}) g"
      .format(f=f, o=o, log=LOG, n=n_gi, nl=n_label))


def analyze_raw():
    lr.psql("; ".join("ANALYZE public.%s" % t for t in RAW), DB)


def truncate_raw():
    lr.psql("TRUNCATE " + ", ".join("public.%s" % t for t in RAW), DB)


DIGEST = ("SELECT 'dg|' || (SELECT count(*) || ':' || md5(coalesce(string_agg(x::text, ',' ORDER BY x::text), '')) "
          "FROM mes_core_new.kg_tt_node x) || '|' || (SELECT count(*) || ':' || md5(coalesce(string_agg(y::text, ',' "
          "ORDER BY y::text), '')) FROM mes_core_new.kg_tt_edge y);\n"
          "SELECT 'rel|' || coalesce(string_agg(r, ',' ORDER BY r), '') FROM (SELECT DISTINCT rel AS r FROM "
          "mes_core_new.kg_tt_edge UNION SELECT DISTINCT node_type FROM mes_core_new.kg_tt_node) z;\n")


def tagged(out, tag):
    return [ln[len(tag) + 1:] for ln in out.splitlines() if ln.startswith(tag + "|")]


def walk(node, out):
    out.append(node)
    for c in node.get("Plans", []):
        walk(c, out)
    return out


FACTORY_COL = re.compile(r"factory(_code)?\b")


def bad_joins(plan_json):
    """Nut noi nguy hiem: (1) Hash / Merge Join ma MOI dieu kien bang deu la cot nha may (gan tich Descartes);
    (2) Nested Loop ma nhanh trong quet tron (Seq Scan) t_label / t_good_issue_result."""
    bad = []
    for n in walk(plan_json[0]["Plan"], []):
        cond = n.get("Hash Cond") or n.get("Merge Cond")
        if cond:
            parts = [p.strip(" ()") for p in cond.split(" AND ")]
            if parts and all(" = " in p and all(FACTORY_COL.search(s) for s in p.split(" = ")) for p in parts):
                bad.append("%s ON %s" % (n["Node Type"], cond))
        if n["Node Type"] == "Nested Loop" and len(n.get("Plans", [])) == 2:
            inner = walk(n["Plans"][1], [])
            seq = [x.get("Relation Name") for x in inner if x["Node Type"] == "Seq Scan"
                   and x.get("Relation Name") in ("t_label", "t_good_issue_result")]
            if seq:
                bad.append("Nested Loop -> Seq Scan %s" % seq)
    return bad


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        new, old = sql_new(), sql_old()
        # ------------------------------------------------------------------ (a) bang rong
        rc, out, err = script(cname, facts(0, 0, 0, "FAC01") + new + DIGEST)
        check("(a) bang rong: SQL moi chay xong %s" % err.strip()[-300:], rc == 0)
        check("(a) bang rong: 0 nut / 0 canh %s" % tagged(out, "dg"),
              tagged(out, "dg") == ["0:%s|0:%s" % ((lr.psql("SELECT md5('')", DB)[0],) * 2)])
        # ------------------------------------------------------------------ (b) nho, hai nha may, so voi SQL cu
        gen_raw("FAC01", 6000, 400, 3000, 300, 2500, 150, other="DJVN1")
        gen_raw("DJVN1", 6000, 400, 3000, 300, 2500, 150, other="FAC01")
        analyze_raw()
        for fac in ("FAC01", "DJVN1"):
            res = {}
            for name, sql in (("moi", new), ("cu", old)):
                rc, out, err = script(cname, facts(400, 4000, 2500, fac) + sql + DIGEST, factory=fac)
                check("(b) %s SQL %s chay xong %s" % (fac, name, err.strip()[-300:]), rc == 0)
                res[name] = (tagged(out, "dg"), tagged(out, "rel"))
            print("  (b) %s moi %s" % (fac, res["moi"]))
            check("(b) %s kg_tt SQL moi == SQL cu: %s / %s" % (fac, res["moi"], res["cu"]),
                  res["moi"] == res["cu"] and len(res["moi"][0]) == 1)
            check("(b) %s du 3 rel + 2 loai nut %s" % (fac, res["moi"][1]),
                  res["moi"][1] == ["nhan_sp,nhan_sp_thuoc_po,nhan_vt,nhan_vt_la,po_xuat_nhan_vt"])
        # ------------------------------------------------------------------ (c) co TMS: dang ke hoach
        t0 = time.monotonic()
        truncate_raw()
        gen_raw("FAC01", 2000000, 82000, 1800000, 2746, 185000, 2175)
        analyze_raw()
        print("  sinh raw co TMS: %.1f s" % (time.monotonic() - t0))
        big = facts(3384, 360000, 175000, "FAC01")
        plans = {}
        for name, sql in (("moi", new), ("cu", old)):
            rc, out, err = script(cname, big + explain_of(sql))
            check("(c) EXPLAIN SQL %s chay xong %s" % (name, err.strip()[-300:]), rc == 0)
            check("(c) fact_* khong thong ke truoc kg_tt (nhu build) %s" % tagged(out, "stats"),
                  tagged(out, "stats") == ["0"])
            js = out[out.find("["):] if "[" in out else "[]"
            try:
                plans[name] = bad_joins(json.loads(js))
            except (ValueError, KeyError, IndexError) as e:
                plans[name] = None
                check("(c) doc EXPLAIN JSON SQL %s: %s" % (name, e), False)
        print("  (c) noi nguy hiem: moi %s / cu %s" % (plans.get("moi"), plans.get("cu")))
        check("(c) SQL moi khong noi chi theo nha may / khong Nested Loop quet tron raw %s" % plans.get("moi"),
              plans.get("moi") == [])
        check("(c) SQL cu co phep noi nguy hiem (phep kiem nhan ra dang cham) %s" % plans.get("cu"),
              bool(plans.get("cu")))
        # ------------------------------------------------------------------ (d) co TMS: thoi gian
        mark = "SELECT 't|' || extract(epoch FROM clock_timestamp());\n"
        rc, out, err = script(cname, big + mark + new + mark + DIGEST, timeout=NGUONG_MOI_GIAY * 2)
        ts = [float(x) for x in tagged(out, "t")]
        secs = ts[1] - ts[0] if len(ts) == 2 else -1
        print("  (d) SQL moi co TMS: %.1f s -> %s" % (secs, tagged(out, "dg")))
        check("(d) SQL moi co TMS chay xong %s" % err.strip()[-300:], rc == 0)
        check("(d) SQL moi co TMS < %d s (%.1f s)" % (NGUONG_MOI_GIAY, secs), 0 <= secs < NGUONG_MOI_GIAY)
        t0 = time.monotonic()
        rc, out, err = script(cname, big + "SET LOCAL statement_timeout = '%ds';\n" % NGUONG_GIAY + old,
                              timeout=NGUONG_GIAY)
        print("  (d) SQL cu (bo ANALYZE) co TMS: %.1f s, rc %d" % (time.monotonic() - t0, rc))
        check("(d) dot bien bo ANALYZE bi huy vi statement timeout %d s: rc %d %s"
              % (NGUONG_GIAY, rc, err.strip()[-200:]), rc != 0 and "statement timeout" in err)
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])


# --------------------------------------------------------------------------- (s) tinh
_new = sql_new()
_an = ANALYZE_RX.findall(_new)
check("(s) dung 2 cau ANALYZE %s" % _an,
      _an == ["ANALYZE mes_core_new.fact_stock_move, mes_core_new.fact_production_order;\n",
              "ANALYZE mes_core_new.kg_tt_node;\n"])
_i = [_new.find(x) for x in (_an[0] if _an else "?", "CREATE TABLE mes_core_new.kg_tt_node",
                             "CREATE INDEX ON mes_core_new.kg_tt_node (node_type, code);",
                             _an[1] if len(_an) > 1 else "?", EDGE)]
check("(s) thu tu: ANALYZE fact -> kg_tt_node -> index -> ANALYZE kg_tt_node -> kg_tt_edge %s" % _i,
      -1 not in _i and _i == sorted(_i))
check("(s) bo ANALYZE thi khong con cau ANALYZE nao (SQL cu, chi khac chu thich)",
      not re.search(r"^\s*ANALYZE", sql_old(), re.M | re.I))

_ENV0 = {k: os.environ.get(k) for k in ENV_KEYS}
if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)
restore_env(_ENV0)
print("%d/%d ca dung" % (n_checks - fails, n_checks))
print("%s — %d loi" % ("DAT" if fails == 0 else "HONG", fails))
sys.exit(1 if fails else 0)
