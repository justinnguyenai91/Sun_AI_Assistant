# -*- coding: utf-8 -*-
"""B40g3 — luat lan kiem dau cua chu SP (30/09, B40g2) tren fact_inspection / --check:
first_ng = ng_qty > 0 (khong theo action, ng NULL -> false); REJECTED / SAVED ma PASS xep nhom PASS; tu so ty le chi
lo first_ng CO qc_result; GR vuot sorted so theo KE HOACH (tong sorted_qty moi lan kiem cung ke hoach).

Nen: _core_base.seed + seed_b40g3 (rieng, KHONG dung seed_b40g de so dem doc lap voi bo B40g). Chi TMS (FAC01).
Container tam sun_test_<ngau nhien>, thu muc mkdtemp xoa qua dung bien do. Khong dung sun_dw, khong goi Groq / MES.
Dot bien du lieu (sua tay first_ng) va dot bien SQL (core_60 quay ve `action IS NOT NULL`) -> --check SAI.
Chay: python tests/test_build_core_b40g3.py (tu Backend).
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
SORTING, SPECIAL = "D047001", "D047003"
SAVED, APPROVED, REJECTED = "D018001", "D018003", "D018004"
PLANNED, PASS, FAIL = "D024001", "D024002", "D024003"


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


def seed_b40g3(db, fac):
    """Goi SAU seed() (vat tu 40, NCC 60, bin 1). Lan kiem 6300+, ke hoach 6960+, GR 8300+.
      6300 + 6301 CUNG ke hoach 6960: SORTING PASS sorted 50 / 40, GR 50 + 40 = 90 -> khong WARNING
      6302 + 6303 CUNG ke hoach 6961: sorted 50 / 40, GR 60 + 31 = 91 > 90 -> WARNING (nhap 91 > sorted 90)
      6304 SORTING PASS sorted 100 nhung ng 0 -> first_ng false, log 'action ma ng 0'
      6305 SORTING FAIL, ng NULL -> first_ng false (khong NULL), log 'action ma ng 0 / NULL'
      6306 khong action, ng NULL, PASS -> false, khong log
      6307 ng 3 khong action, PASS -> first_ng true, ket qua cuoi pass (B40g4)
      6308 SAVED + PASS + SPECIAL -> pass_dac_cach        6309 REJECTED + FAIL + SORTING -> tu_choi_duyet
      6310 ng 2, SORTING, qc NULL -> khong vao tu / mau, log rieng, ket qua cuoi khac
      6311 REJECTED + PASS khong action -> pass (B40g4)          6312 REJECTED + PASS + SORTING sorted 95 -> pass_sau_sorting"""
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731

    def plan(gid):
        ins("t_md_good_receipt_plan", i_gr_plan_id=gid, gr_no="GR%d" % gid, gr_type="D020001", material_id=40,
            i_state="RUNNING")
        ins("t_md_purchase_gr_plan", i_gr_plan_id=gid, supplier_id=60, pur_order_no="PUR%d" % gid)

    def lot(iid, gid, action, app, qc, sq=None, ng=1, qty=100, mk=True):
        if mk:
            plan(gid)
        ins("t_inspection_gr_result", inspection_id=iid, inspection_time="2026-09-17 03:00",
            i_dte_log_i="2026-09-17 01:00", qty=qty, sample_qty=5, ng_qty=ng, qc_result=qc, i_state="RUNNING")
        ins("t_inspection_gr_plan_result", inspection_id=iid, i_gr_plan_id=gid, action=action, app_status=app,
            sorted_qty=sq)

    def gr(rid, gid, q):
        ins("t_good_receipt_result", gr_result_id=rid, i_gr_plan_id=gid, label_id=rid, label_no="LB%d" % rid, bin_id=1,
            i_good_receipt_qty=q, i_good_receipt_date="2026-09-18", i_state="RUNNING")
    lot(6300, 6960, SORTING, APPROVED, PASS, sq=50, qty=60)
    lot(6301, 6960, SORTING, APPROVED, PASS, sq=40, qty=50, mk=False)
    gr(8300, 6960, 50)
    gr(8301, 6960, 40)
    lot(6302, 6961, SORTING, APPROVED, PASS, sq=50, qty=60)
    lot(6303, 6961, SORTING, APPROVED, PASS, sq=40, qty=50, mk=False)
    gr(8302, 6961, 60)
    gr(8303, 6961, 31)
    lot(6304, 6962, SORTING, APPROVED, PASS, sq=100, ng=0)
    lot(6305, 6963, SORTING, APPROVED, FAIL, ng=None)
    lot(6306, 6964, None, None, PASS, ng=None)
    lot(6307, 6965, None, None, PASS, ng=3)
    lot(6308, 6966, SPECIAL, SAVED, PASS)
    lot(6309, 6967, SORTING, REJECTED, FAIL)
    lot(6310, 6968, SORTING, APPROVED, None, ng=2)
    lot(6311, 6969, None, REJECTED, PASS)
    lot(6312, 6970, SORTING, REJECTED, PASS, sq=95)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_container(cname, check):
            return
        T = "raw_tms_20260918"
        lr.psql("CREATE DATABASE %s" % T)
        load_fixture(cname, T, check)
        seed(T, "FAC01")
        seed_b40g3(T, "FAC01")
        bc.build_db(T, "FAC01")
        q = lambda s: lr.psql(s, T)  # noqa: E731

        got = q("SELECT string_agg(src_id || ':' || first_ng, ',' ORDER BY src_id) FROM mes_core.fact_inspection")
        check("first_ng theo ng_qty > 0, NULL -> false (khong NULL) %s" % got,
              got == ["6000:true,6002:true,6003:false,6004:false,6300:true,6301:true,6302:true,6303:true,"
                      "6304:false,6305:false,6306:false,6307:true,6308:true,6309:true,6310:true,6311:true,6312:true"])

        e, st, logs = check_logged(T, "FAC01")
        check("--check sach %s" % e, e == [])
        check("phep tinh lai doc lap 0/0 %s" % (st.get("inspection_key_diff"),), st.get("inspection_key_diff") == (0, 0))
        # co ket qua: 6000 6002 6004 + 6300..6309 tru 6310 + 6311 6312 = 15; NG trong do: 6000 6002 6300-6303 6307
        # 6308 6309 6311 6312 = 11 (6310 NG ma qc NULL -> ngoai tu so)
        check("ty le 11 / 15, tu so khong gom lo qc NULL %s" % (st.get("inspection_first_ng"),),
              st.get("inspection_first_ng") == (11, 15))
        ng, res = st.get("inspection_first_ng") or (1, 0)
        check("ty le <= 100%", ng <= res)
        check("lo first_ng ma qc NULL log rieng: 6310 %s" % st.get("inspection_ng_no_result"),
              st.get("inspection_ng_no_result") == ["6310"])
        check("lo co action ma ng 0 / NULL: 6304, 6305 (khong gom 6306 khong action) %s"
              % st.get("inspection_action_no_ng"), st.get("inspection_action_no_ng") == ["6304", "6305"])
        info = [m for lv, m in logs if lv == logging.INFO]
        warn = [m for lv, m in logs if lv >= logging.WARNING]
        check("hai log moi o muc INFO, khong WARNING",
              any("1 lo lan dau NG (ng_qty > 0) chua co qc_result" in m and "6310" in m for m in info)
              and any("2 lo co action nhung ng_qty 0 / NULL" in m and "6304, 6305" in m for m in info)
              and not any("qc_result, khong vao ty le" in m or "ng_qty 0 / NULL" in m for m in warn))
        oc = st.get("inspection_outcome")
        check("bang ket qua cuoi: SAVED+PASS+SPECIAL dac cach, REJECTED+FAIL tu choi, REJECTED+PASS theo action %s" % oc,
              oc == {"tu_choi_duyet": 1, "pass_dac_cach": 1, "pass_sau_sorting": 5, "cho": 1, "pass": 3, "khac": 1})
        # Dot bien du lieu: 6309 thanh PASS -> het tu_choi_duyet (REJECTED + PASS la PASS, luat 30/09)
        q("UPDATE mes_core.fact_inspection SET qc_result = '%s' WHERE src_id = 6309" % PASS)
        try:
            _, st2, _ = check_logged(T, "FAC01")
        finally:
            q("UPDATE mes_core.fact_inspection SET qc_result = '%s' WHERE src_id = 6309" % FAIL)
        oc2 = st2.get("inspection_outcome") or {}
        check("REJECTED + FAIL -> PASS: tu_choi_duyet 0, sang pass (SORTING PASS chua sorted, B40g4) %s" % oc2,
              "tu_choi_duyet" not in oc2 and oc2.get("pass") == 4)
        over = st.get("inspection_gr_over")
        check("GR theo ke hoach: 6300+6301 (90 = 50 + 40) khong, 6302+6303 (91 > 90) co %s" % over,
              over == ["6302", "6303"])
        wn = [m for m in warn if "sorted_qty" in m]
        check("WARNING nhap vuot ghi ca hai lan kiem va so ke hoach %s" % wn,
              len(wn) == 1 and "6302+6303 (nhap 91 > sorted 90)" in wn[0] and "6300" not in wn[0])

        # ---- dot bien du lieu: sua tay first_ng -> phep tinh lai doc lap bat
        for tag, bad, undo in (
                ("first_ng 6305 (ng NULL) -> true", "first_ng = true WHERE src_id = 6305",
                 "first_ng = false WHERE src_id = 6305"),
                ("first_ng 6307 (ng 3, khong action) -> false", "first_ng = false WHERE src_id = 6307",
                 "first_ng = true WHERE src_id = 6307"),
                ("first_ng 6304 (action, ng 0) -> true", "first_ng = true WHERE src_id = 6304",
                 "first_ng = false WHERE src_id = 6304")):
            q("UPDATE mes_core.fact_inspection SET " + bad)
            try:
                e = bc.check_db(T, "FAC01")
            finally:
                q("UPDATE mes_core.fact_inspection SET " + undo)
            check("%s -> --check SAI %s" % (tag, [x[:160] for x in e][:2]),
                  any("fact_inspection lech phep tinh lai doc lap" in x for x in e))
        check("tra lai -> sach", bc.check_db(T, "FAC01") == [])

        # ---- dot bien SQL: core_60 quay ve first_ng = co action
        sd = tempfile.mkdtemp(prefix="sun_test_b40g3_sql_")
        try:
            sub = os.path.join(sd, "sql")
            shutil.copytree(bc.SQL_DIR, sub)
            p = os.path.join(sub, "core_60_inspection.sql")
            with open(p, encoding="utf-8") as f:
                s = f.read()
            new = "coalesce(i.ng_qty > 0 AND i.ng_qty < 'Infinity', false) AS first_ng"
            check("dot bien SQL: tim thay cho sua", s.count(new) == 1)
            with open(p, "w", encoding="utf-8") as f:
                f.write(s.replace(new, "(pr.action IS NOT NULL)         AS first_ng"))
            bc.build_db(T, "FAC01", sql_dir=sub)
            e = bc.check_db(T, "FAC01")
            check("core_60 first_ng = action IS NOT NULL -> --check SAI (6304, 6307) %s" % [x[:300] for x in e][:2],
                  any("fact_inspection lech phep tinh lai doc lap" in x and "6304" in x and "6307" in x for x in e))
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
