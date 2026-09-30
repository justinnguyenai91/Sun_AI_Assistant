# -*- coding: utf-8 -*-
"""B40g3 — kiem thu doc lap (tester): co tinh pha luat lan kiem dau 30/09.
ng_qty am / le (0.5) / NULL co action; REJECTED + FAIL / PLANNED / qc NULL; SAVED + PLANNED / FAIL; ke hoach kiem 2 lan
co GR DELETED va lan kiem DELETED; lo theo nhan (khong ke hoach) NG. Chi TMS (FAC01), container sun_test_<ngau nhien>,
thu muc mkdtemp khong dung. Khong dung sun_dw, khong goi Groq / MES.
Chay: python tests/test_build_core_b40g3_tester.py (tu Backend).
"""
import io
import logging
import os
import secrets
import sys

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
SORTING, RETURN, SPECIAL = "D047001", "D047002", "D047003"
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


def seed_tester(db, fac):
    """Lan kiem 6400+, ke hoach 6980+, GR 8400+.
      6400 SORTING APPROVED PASS sorted 90, ng -3 (am) -> first_ng false, vao log action ma ng <= 0
      6401 ng 0.5 (le), khong action, FAIL -> first_ng true, cho
      6402 ng NULL, RETURN APPROVED FAIL -> false, log action ma ng NULL
      6403 REJECTED + FAIL + SORTING ng 2 -> tu_choi_duyet
      6404 REJECTED + PLANNED + SORTING -> tu_choi_duyet
      6405 REJECTED + qc NULL + SORTING -> tu_choi_duyet trong bang, NGOAI tu so / mau
      6406 SAVED + PLANNED + SORTING -> cho            6407 SAVED + FAIL + SORTING chua sorted -> cho
      6408 SAVED + PASS + SORTING sorted 80 -> pass_sau_sorting
      6409 + 6410 cung ke hoach 6989: sorted 50 / 40; GR 50 + 40 + 30 DELETED -> khong WARNING
      6411 (sorted 50) + 6412 DELETED (sorted 40) cung ke hoach 6990; GR 60 -> WARNING (60 > 50, lan kiem DELETED
           khong cong sorted), chi 6411 trong danh sach
      6413 kiem theo NHAN (khong ke hoach), ng 4, FAIL -> first_ng true, khong_dat (B40g4), khong vao GR vuot"""
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731

    def plan(gid):
        ins("t_md_good_receipt_plan", i_gr_plan_id=gid, gr_no="GR%d" % gid, gr_type="D020001", material_id=40,
            i_state="RUNNING")
        ins("t_md_purchase_gr_plan", i_gr_plan_id=gid, supplier_id=60, pur_order_no="PUR%d" % gid)

    def lot(iid, gid, action, app, qc, sq=None, ng=1, qty=100, mk=True, state="RUNNING"):
        if mk:
            plan(gid)
        ins("t_inspection_gr_result", inspection_id=iid, inspection_time="2026-09-17 03:00",
            i_dte_log_i="2026-09-17 01:00", qty=qty, sample_qty=5, ng_qty=ng, qc_result=qc, i_state=state)
        ins("t_inspection_gr_plan_result", inspection_id=iid, i_gr_plan_id=gid, action=action, app_status=app,
            sorted_qty=sq)

    def gr(rid, gid, q, state="RUNNING"):
        ins("t_good_receipt_result", gr_result_id=rid, i_gr_plan_id=gid, label_id=rid, label_no="LB%d" % rid, bin_id=1,
            i_good_receipt_qty=q, i_good_receipt_date="2026-09-18", i_state=state)
    lot(6400, 6980, SORTING, APPROVED, PASS, sq=90, ng=-3)
    lot(6401, 6981, None, None, FAIL, ng=0.5)
    lot(6402, 6982, RETURN, APPROVED, FAIL, ng=None)
    lot(6403, 6983, SORTING, REJECTED, FAIL, ng=2)
    lot(6404, 6984, SORTING, REJECTED, PLANNED)
    lot(6405, 6985, SORTING, REJECTED, None)
    lot(6406, 6986, SORTING, SAVED, PLANNED)
    lot(6407, 6987, SORTING, SAVED, FAIL)
    lot(6408, 6988, SORTING, SAVED, PASS, sq=80)
    lot(6409, 6989, SORTING, APPROVED, PASS, sq=50, qty=60)
    lot(6410, 6989, SORTING, APPROVED, PASS, sq=40, qty=50, mk=False)
    gr(8400, 6989, 50)
    gr(8401, 6989, 40)
    gr(8402, 6989, 30, state="DELETED")
    lot(6411, 6990, SORTING, APPROVED, PASS, sq=50, qty=60)
    lot(6412, 6990, SORTING, APPROVED, PASS, sq=40, qty=50, mk=False, state="DELETED")
    gr(8403, 6990, 60)
    # theo nhan: giong 6004 cua seed (nhan 6950), cha 6000
    ins("t_inspection_gr_result", inspection_id=6413, inspection_time="2026-09-17 03:00",
        i_dte_log_i="2026-09-17 01:00", qty=5, sample_qty=5, ng_qty=4, qc_result=FAIL, i_state="RUNNING")
    ins("t_inspection_gr_label_result", inspection_id=6413, gr_plan_inspection_id=6000, label_id=6950)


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
        bc.build_db(T, "FAC01")
        _, st0, _ = check_logged(T, "FAC01")
        seed_tester(T, "FAC01")
        bc.build_db(T, "FAC01")
        q = lambda s: lr.psql(s, T)  # noqa: E731

        got = dict(x.split("|") for x in q(
            "SELECT src_id || '|' || coalesce(first_ng::text, 'NULL') FROM mes_core.fact_inspection "
            "WHERE src_id >= 6400"))
        want = {"6400": "false", "6401": "true", "6402": "false", "6403": "true", "6404": "true", "6405": "true",
                "6406": "true", "6407": "true", "6408": "true", "6409": "true", "6410": "true", "6411": "true",
                "6413": "true"}
        check("first_ng: ng -3 false, ng 0.5 true, ng NULL false (khong NULL), lan kiem DELETED 6412 khong vao %s" % got,
              got == want)

        e, st, logs = check_logged(T, "FAC01")
        check("--check sach %s" % e, e == [])
        check("phep tinh lai doc lap 0/0 (ng am / le / NULL) %s" % (st.get("inspection_key_diff"),),
              st.get("inspection_key_diff") == (0, 0))
        ng0, res0 = st0.get("inspection_first_ng") or (0, 0)
        ng1, res1 = st.get("inspection_first_ng") or (0, 0)
        # moi co qc: 6400 6401 6402 6403 6404 6406 6407 6408 6409 6410 6411 6413 = 12 (6405 qc NULL); NG trong do:
        # tat ca tru 6400, 6402 = 10
        check("ty le: tu +10, mau +12 (6405 REJECTED qc NULL ngoai ca hai) %s -> %s"
              % ((ng0, res0), (ng1, res1)), (ng1 - ng0, res1 - res0) == (10, 12))
        check("6405 log rieng NG chua co qc %s" % st.get("inspection_ng_no_result"),
              "6405" in (st.get("inspection_ng_no_result") or []))
        ano = st.get("inspection_action_no_ng") or []
        check("ng am (6400) va ng NULL co action (6402) vao log action ma ng <= 0 %s" % ano,
              "6400" in ano and "6402" in ano and "6401" not in ano)
        oc0, oc = st0.get("inspection_outcome") or {}, st.get("inspection_outcome") or {}
        d = {k: oc.get(k, 0) - oc0.get(k, 0) for k in set(oc) | set(oc0)}
        d = {k: v for k, v in d.items() if v}
        # tu_choi_duyet: 6403 6404 6405; cho: 6401 (FAIL chua sorted) 6406 6407; khong_dat (B40g4): 6413 (nhan FAIL);
        # pass_sau_sorting: 6408 6409
        # 6410 6411
        check("bang ket qua cuoi (chenh lech): REJECTED+FAIL/PLANNED/NULL tu choi, SAVED+PLANNED/FAIL cho, "
              "SAVED+PASS pass_sau_sorting %s" % d,
              d == {"tu_choi_duyet": 3, "cho": 3, "khong_dat": 1, "pass_sau_sorting": 4})
        over = st.get("inspection_gr_over") or []
        check("ke hoach 6989: GR DELETED khong cong -> khong WARNING %s" % over,
              "6409" not in over and "6410" not in over)
        check("ke hoach 6990: lan kiem DELETED khong cong sorted -> WARNING chi 6411 %s" % over,
              "6411" in over and "6412" not in over)
        check("lo theo nhan 6413 khong vao GR vuot", "6413" not in over)
        wn = [m for lv, m in logs if lv >= logging.WARNING and "sorted_qty" in m]
        check("WARNING nhap vuot 6411 dung so (60 > 50) %s" % wn, any("6411 (nhap 60 > sorted 50)" in m for m in wn))
        check("khong co ty le > 100%%: %d / %d" % (ng1, res1), ng1 <= res1)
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
