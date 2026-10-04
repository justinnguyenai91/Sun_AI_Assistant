# -*- coding: utf-8 -*-
"""B40g — lan kiem dau cua fact_inspection: first_time / first_date / action / app_status / sorted_qty / first_ng
(cot cuoi bang), --check theo tung nha may (lan dau NG, bang ket qua cuoi, hao hut, GR vuot sorted, lech moc go-live).

Nen: _core_base.seed + seed_b40g (xem docstring seed_b40g). Container tam sun_test_<ngau nhien>, thu muc mkdtemp xoa
qua dung bien do. Khong dung sun_dw, khong goi Groq / MES.
Dot bien du lieu (sua tay mes_core roi tra lai) va dot bien SQL (core_60 bo +7 gio o first_date) -> --check SAI.
Chay: python tests/test_build_core_b40g.py (tu Backend).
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
from _core_base import load_fixture, seed, seed_b40g, sh, start_container  # noqa: E402
from _fact_base import ENV_KEYS, docker_ok, restore_env  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    print(("DAT  " if cond else "SAI  ") + name)
    if not cond:
        fails += 1


class _Grab(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.recs = []

    def emit(self, record):
        self.recs.append(record)


def check_logged(db, fac):
    """(loi, stats, [(muc, thong diep)]) cua check_db — bat log de kiem WARNING / dong in theo nha may."""
    st, g = {}, _Grab()
    lv0, pr0 = bc.log.level, bc.log.propagate
    bc.log.addHandler(g)
    bc.log.setLevel(logging.DEBUG)
    bc.log.propagate = False
    try:
        e = bc.check_db(db, fac, st)
    finally:
        bc.log.removeHandler(g)
        bc.log.setLevel(lv0)
        bc.log.propagate = pr0
    return e, st, [(r.levelno, r.getMessage()) for r in g.recs]


# ---- phan thuan
_sql = open(os.path.join(bc.SQL_DIR, "core_60_inspection.sql"), encoding="utf-8").read()
check("core_60: first_time / first_date (+7 gio) / action / app_status / sorted_qty / first_ng",
      "i.i_dte_log_i                   AS first_time" in _sql
      and "(i.i_dte_log_i + interval '7 hours')::date AS first_date" in _sql
      and "pr.action," in _sql and "pr.app_status," in _sql and "pr.sorted_qty::numeric          AS sorted_qty" in _sql
      and "coalesce(i.ng_qty > 0 AND i.ng_qty < 'Infinity', false) AS first_ng" in _sql and "action IS NOT NULL" not in _sql)
_k = bc._insp_keys_sql("DJVN1")
check("_insp_keys_sql tinh lai cot moi doc lap (AT TIME ZONE, CASE tren ng_qty; khong ::date / coalesce cua core)",
      "i_dte_log_i AS lg" in _k and "AT TIME ZONE 'Asia/Ho_Chi_Minh' AS date) AS fd" in _k
      and "ng_qty AS nq" in _k and "CASE WHEN w.nq > 0 AND w.nq < 'Infinity' THEN true ELSE false END AS ng" in _k and "::date" not in _k
      and "first_ng AS ng, date AS dt FROM" in _k and "pr.sorted_qty AS sq" in _k)  # B40h(2): them cot date
check("EXPECTED_TYPES cot moi",
      bc.EXPECTED_TYPES["fact_inspection.first_date"] == {"date"}
      and bc.EXPECTED_TYPES["fact_inspection.first_ng"] == {"boolean"}
      and bc.EXPECTED_TYPES["fact_inspection.sorted_qty"] == {"numeric"}
      and bc.EXPECTED_TYPES["fact_inspection.first_time"] == bc._TS
      and "text" in bc.EXPECTED_TYPES["fact_inspection.action"]
      and "text" in bc.EXPECTED_TYPES["fact_inspection.app_status"])
check("khong lay cot luong duyet cam (FORBIDDEN_COLUMNS) o core_60",
      not any(c in _sql.lower() for c in bc.FORBIDDEN_COLUMNS))


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_container(cname, check):
            return
        dbs = {"FAC01": "raw_tms_20260918", "DJVN1": "raw_djvn_20260918"}
        for fac, db in dbs.items():
            lr.psql("CREATE DATABASE %s" % db)
            load_fixture(cname, db, check)
            seed(db, fac)
            seed_b40g(db, fac)
            bc.build_db(db, fac)
        T, D = dbs["FAC01"], dbs["DJVN1"]
        q = lambda s, db=T: lr.psql(s, db)  # noqa: E731

        cols = q("SELECT string_agg(column_name, ',' ORDER BY ordinal_position) FROM information_schema.columns "
                 "WHERE table_schema='mes_core' AND table_name='fact_inspection'")[0]
        check("cot moi o CUOI bang %s" % cols,
              cols.endswith(",state,partner_id,first_time,first_date,action,app_status,sorted_qty,first_ng"))
        got = q("SELECT string_agg(concat_ws(':', src_id, date, first_date, first_time, coalesce(action, '-'), "
                "coalesce(app_status, '-'), coalesce(sorted_qty::text, '-'), first_ng), ',' ORDER BY src_id) "
                "FROM mes_core.fact_inspection WHERE src_id >= 6100")
        check("TMS gia tri cot moi; 6100 ngay cuoi 18/09 khac ngay dau 17/09 (16/09 20:00 UTC) %s" % got,
              got == ["6100:2026-09-18:2026-09-17:2026-09-16 20:00:00:D047001:D018003:70:t,"
                      "6101:2026-09-17:2026-09-17:2026-09-17 01:00:00:D047003:D018003:-:t,"
                      "6102:2026-09-17:2026-09-17:2026-09-17 01:00:00:D047002:D018003:-:t,"
                      "6103:2026-09-17:2026-09-17:2026-09-17 01:00:00:D047001:D018002:-:t,"
                      "6104:2026-09-17:2026-09-17:2026-09-17 01:00:00:D047001:D018003:118:t,"
                      "6105:2026-09-17:2026-09-17:2026-09-17 01:00:00:D047001:D018004:120:t,"
                      "6106:2026-09-17:2026-09-17:2026-09-17 01:00:00:D047001:D018003:-:t"])
        # B40g3: first_ng theo ng_qty, khong theo action — 6000 (ng 2) / 6002 (ng 5) khong action van NG; 6003 ng NULL,
        # 6004 (nhan) ng 0 -> false, khong NULL
        check("lan kiem khong action: first_ng theo ng_qty (6000 ng 2, 6002 ng 5 true; 6003 NULL, 6004 ng 0 false)",
              q("SELECT string_agg(src_id || ':' || first_ng, ',' ORDER BY src_id) FROM mes_core.fact_inspection "
                "WHERE src_id < 6100") == ["6000:true,6002:true,6003:false,6004:false"])

        e, st, logs = check_logged(T, "FAC01")
        check("TMS --check sach %s" % e, e == [])
        check("TMS phep tinh lai doc lap 0/0 %s" % (st.get("inspection_key_diff"),),
              st.get("inspection_key_diff") == (0, 0))
        # B40g3: 6100..6106 (ng 1) + 6000 + 6002 (ng > 0, khong action) / 10 lo co qc_result
        check("TMS lan dau NG 9 / 10 lo co ket qua %s" % (st.get("inspection_first_ng"),),
              st.get("inspection_first_ng") == (9, 10))
        # 6105 REJECTED + PASS + SORTING + sorted -> pass_sau_sorting (luat 30/09); 6000 PASS khong action -> pass (B40g4);
        # 6002 FAIL chua sorted -> cho
        check("TMS bang ket qua cuoi %s" % st.get("inspection_outcome"),
              st.get("inspection_outcome") == {"pass_sau_sorting": 3, "pass_dac_cach": 1, "tra_hang": 1, "cho": 3,
                                               "pass": 1})
        check("TMS hao hut: 3 lo sorted, 30 + 1 - 20 = 11, 1 lo sorted > qty %s" % (st.get("inspection_sorted"),),
              st.get("inspection_sorted") == (3, "11", 1))
        check("TMS GR vuot sorted chi 6104 (6100: GR DELETED khong tinh) %s" % st.get("inspection_gr_over"),
              st.get("inspection_gr_over") == ["6104"])
        wn = [m for lv, m in logs if lv == logging.WARNING and "sorted_qty" in m]
        check("TMS WARNING GR > sorted co 6104 va so %s" % wn,
              len(wn) == 1 and "6104 (nhap 119 > sorted 118)" in wn[0] and "FAC01" in wn[0])
        inf = [m for lv, m in logs if "lan dau NG" in m or "ket qua cuoi" in m]
        check("TMS log theo nha may: ty le va bang ket qua cuoi theo thu tu %s" % inf,
              any("FAC01 lan dau NG: 9 / 10" in m for m in inf)
              and any("FAC01 ket qua cuoi cua lo lan dau NG: tra_hang 1, pass_dac_cach 1, "
                      "pass_sau_sorting 3, pass 1, cho 3" in m for m in inf))
        check("TMS khong moc go-live -> khong dem lech moc", st.get("inspection_first_golive") is None)

        e, st, logs = check_logged(D, "DJVN1")
        check("DJVN --check sach %s" % e, e == [])
        check("DJVN lan dau NG 10 / 11 (6107 giu, ng 1 khong action; 6108 cat) %s" % (st.get("inspection_first_ng"),),
              st.get("inspection_first_ng") == (10, 11) and st.get("inspection_key_diff") == (0, 0))
        check("DJVN lech moc theo first_date: 1 giu truoc moc, 1 bi cat sau moc %s" % (st.get("inspection_first_golive"),),
              st.get("inspection_first_golive") == (1, 1)
              and any("DJVN1 moc go-live" in m and "1 lan kiem giu lai" in m for _, m in logs))
        check("DJVN moc van cat theo inspection_time: 6107 co, 6108 khong",
              q("SELECT string_agg(src_id::text, ',' ORDER BY src_id) FROM mes_core.fact_inspection "
                "WHERE src_id IN (6107, 6108)", D) == ["6107"])

        # ---- dot bien du lieu: sua tay mes_core roi tra lai -> phep tinh lai doc lap bat
        for tag, bad, undo in (
                ("first_ng 6000 -> false (ng 2)", "first_ng = false WHERE src_id = 6000",
                 "first_ng = true WHERE src_id = 6000"),
                ("sorted_qty 6100 -> 71", "sorted_qty = 71 WHERE src_id = 6100", "sorted_qty = 70 WHERE src_id = 6100"),
                ("first_date 6100 -> 16/09 (quen +7 gio)", "first_date = '2026-09-16' WHERE src_id = 6100",
                 "first_date = '2026-09-17' WHERE src_id = 6100"),
                ("action 6102 RETURN -> SORTING", "action = 'D047001' WHERE src_id = 6102",
                 "action = 'D047002' WHERE src_id = 6102"),
                ("app_status 6105 -> APPROVED", "app_status = 'D018003' WHERE src_id = 6105",
                 "app_status = 'D018004' WHERE src_id = 6105")):
            q("UPDATE mes_core.fact_inspection SET " + bad)
            try:
                e = bc.check_db(T, "FAC01")
            finally:
                q("UPDATE mes_core.fact_inspection SET " + undo)
            check("%s -> --check SAI %s" % (tag, [x[:160] for x in e][:2]),
                  any("fact_inspection lech phep tinh lai doc lap" in x for x in e))
        check("tra lai -> sach", bc.check_db(T, "FAC01") == [])

        # ---- dot bien SQL: core_60 bo +7 gio o first_date
        sd = tempfile.mkdtemp(prefix="sun_test_b40g_sql_")
        try:
            sub = os.path.join(sd, "sql")
            shutil.copytree(bc.SQL_DIR, sub)
            p = os.path.join(sub, "core_60_inspection.sql")
            with open(p, encoding="utf-8") as f:
                s = f.read()
            old = "(i.i_dte_log_i + interval '7 hours')::date AS first_date"
            check("dot bien SQL: tim thay cho sua", s.count(old) == 1)
            with open(p, "w", encoding="utf-8") as f:
                f.write(s.replace(old, "i.i_dte_log_i::date AS first_date"))
            bc.build_db(T, "FAC01", sql_dir=sub)
            e = bc.check_db(T, "FAC01")
            check("core_60 bo +7 gio o first_date -> --check SAI (6100) %s" % [x[:200] for x in e][:2],
                  any("fact_inspection lech phep tinh lai doc lap" in x and "6100" in x for x in e))
        finally:
            shutil.rmtree(sd, ignore_errors=True)
        bc.build_db(T, "FAC01")
        check("dung lai sach", bc.check_db(T, "FAC01") == [])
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
