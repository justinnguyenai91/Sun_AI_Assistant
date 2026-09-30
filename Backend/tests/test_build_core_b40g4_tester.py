# -*- coding: utf-8 -*-
"""B40g4 — kiem thu doc lap: thu tu CASE bang ket qua cuoi (SPECIAL/SORTING + PASS, RETURN + PASS, REJECTED + PASS
co action), lo NHAN FAIL co ke hoach cha SORTING, NHAN PLANNED / qc NULL, action la + PASS, ng_qty +-Infinity / NaN
tren lo FAIL, qty NaN / Infinity.

Nen: _core_base.seed + seed rieng (lan kiem 6600+, ke hoach 7100+). Chi TMS (FAC01). Container tam sun_test_<ngau
nhien>, go bang docker rm -f -v. Khong dung sun_dw, khong goi Groq / MES.
Chay: python tests/test_build_core_b40g4_tester.py (tu Backend).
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
SORTING, RETURN, SPECIAL, ODD = "D047001", "D047002", "D047003", "D047999"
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
    """Goi SAU seed() (vat tu 40, NCC 60, nhan 6950, lan kiem 6000 PASS khong action ng > 0, 6002 FAIL chua sorted).
      6600 SPECIAL + PASS (sorted NULL)            -> pass_dac_cach (khong bi 'pass' nuot)
      6601 SORTING + PASS + sorted 90              -> pass_sau_sorting
      6602 RETURN + PASS                           -> tra_hang
      6603 REJECTED + PASS + SPECIAL               -> pass_dac_cach
      6604 REJECTED + PASS + RETURN                -> tra_hang
      6605 ke hoach SORTING + FAIL + sorted 70     -> khac ; 6606 NHAN FAIL cha 6605 -> khong_dat
      6607 NHAN PLANNED                            -> cho  ; 6608 NHAN qc NULL -> khac (log qc NULL)
      6609 action la + PASS                        -> khac
      6610 ng +Infinity PASS khong action          -> first_ng false (B40g5), key diff 0/0
      6611 ng -Infinity FAIL                       -> first_ng false
      6612 ng NaN, NHAN FAIL                       -> first_ng false, khong vao khong_dat
      6613 qty NaN, SORTING PASS sorted 50         -> pass_sau_sorting; hao hut
      6614 SPECIAL + FAIL sorted NULL              -> cho (khong phai pass)
      6615 SORTING + PASS sorted NULL, APPROVED     -> pass"""
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731

    def insp(iid, qc, ng, qty=100):
        ins("t_inspection_gr_result", inspection_id=iid, inspection_time="2026-09-17 03:00",
            i_dte_log_i="2026-09-17 01:00", qty=qty, sample_qty=5, ng_qty=ng, qc_result=qc, i_state="RUNNING")

    def lot(iid, gid, action, app, qc, sq=None, ng=1, qty=100):
        ins("t_md_good_receipt_plan", i_gr_plan_id=gid, gr_no="GR%d" % gid, gr_type="D020001", material_id=40,
            i_state="RUNNING")
        ins("t_md_purchase_gr_plan", i_gr_plan_id=gid, supplier_id=60, pur_order_no="PUR%d" % gid)
        insp(iid, qc, ng, qty)
        ins("t_inspection_gr_plan_result", inspection_id=iid, i_gr_plan_id=gid, action=action, app_status=app,
            sorted_qty=sq)

    def label(iid, qc, ng, par=6000):
        insp(iid, qc, ng)
        ins("t_inspection_gr_label_result", inspection_id=iid, gr_plan_inspection_id=par, label_id=6950)
    lot(6600, 7100, SPECIAL, APPROVED, PASS)
    lot(6601, 7101, SORTING, APPROVED, PASS, sq=90)
    lot(6602, 7102, RETURN, APPROVED, PASS)
    lot(6603, 7103, SPECIAL, REJECTED, PASS)
    lot(6604, 7104, RETURN, REJECTED, PASS)
    lot(6605, 7105, SORTING, APPROVED, FAIL, sq=70, ng=4)
    label(6606, FAIL, 2, par=6605)
    label(6607, PLANNED, 1)
    label(6608, None, 1)
    lot(6609, 7109, ODD, APPROVED, PASS)
    lot(6610, 7110, None, None, PASS, ng="Infinity")
    lot(6611, 7111, SORTING, APPROVED, FAIL, ng="-Infinity")
    label(6612, FAIL, "NaN")
    lot(6613, 7113, SORTING, APPROVED, PASS, sq=50, ng=2, qty="NaN")
    lot(6614, 7114, SPECIAL, APPROVED, FAIL)
    lot(6615, 7115, SORTING, APPROVED, PASS)


def outcome_by_id(q):
    """Tinh lai nhom cua tung lo bang dung CASE cua --check (doc lai tu chuoi SQL cua bc) khong duoc — viet tay de
    doc lap, so voi dem cua --check."""
    rows = q("SELECT src_id || '|' || CASE "
             "WHEN app_status = '%s' AND qc_result IS DISTINCT FROM '%s' THEN 'tu_choi_duyet' "
             "WHEN action = '%s' THEN 'tra_hang' "
             "WHEN action = '%s' AND qc_result = '%s' THEN 'pass_dac_cach' "
             "WHEN action = '%s' AND qc_result = '%s' AND sorted_qty IS NOT NULL THEN 'pass_sau_sorting' "
             "WHEN qc_result = '%s' AND action IS NULL THEN 'pass' "
             "WHEN qc_result = '%s' AND action = '%s' AND sorted_qty IS NULL THEN 'pass' "
             "WHEN inspect_kind = 'label' AND qc_result = '%s' THEN 'khong_dat' "
             "WHEN qc_result = '%s' OR (qc_result = '%s' AND sorted_qty IS NULL) THEN 'cho' ELSE 'khac' END "
             "FROM mes_core.fact_inspection WHERE first_ng AND src_id >= 6600 ORDER BY src_id"
             % (REJECTED, PASS, RETURN, SPECIAL, PASS, SORTING, PASS, PASS, PASS, SORTING, FAIL, PLANNED, FAIL))
    return dict(r.split("|") for r in rows)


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
        seed_tester(T, "FAC01")
        try:
            bc.build_db(T, "FAC01")
            built = True
        except Exception as ex:  # noqa: BLE001
            built = False
            check("build_db voi ng/qty +-Infinity / NaN khong vo: %s" % str(ex)[-300:], False)
        if not built:
            return
        check("build_db voi ng/qty +-Infinity / NaN khong vo", True)
        q = lambda s: lr.psql(s, T)  # noqa: E731

        got = dict(r.split("|") for r in q(
            "SELECT src_id || '|' || coalesce(inspect_kind, '-') || ':' || first_ng::text "
            "FROM mes_core.fact_inspection WHERE src_id >= 6600"))
        check("6606 NHAN co cha ke hoach -> label, first_ng true %s" % got.get("6606"), got.get("6606") == "label:true")
        check("6611 ng -Infinity -> first_ng false %s" % got.get("6611"), got.get("6611") == "plan:false")
        check("6612 ng NaN (NHAN FAIL) -> first_ng false %s" % got.get("6612"), got.get("6612") == "label:false")
        # B40g5: +Infinity khong phai so mau NG dem duoc -> false (truoc chi ghi chu hanh vi)
        check("6610 ng +Infinity -> first_ng false %s" % got.get("6610"), got.get("6610") == "plan:false")
        check("ng / qty Infinity, NaN giu nguyen trong kho",
              q("SELECT string_agg(src_id || ':' || ng_qty::text || ':' || qty::text, ',' ORDER BY src_id) "
                "FROM mes_core.fact_inspection WHERE src_id IN (6610, 6611, 6612, 6613)")
              == ["6610:Infinity:100,6611:-Infinity:100,6612:NaN:100,6613:2:NaN"])

        e, st, logs = check_logged(T, "FAC01")
        check("--check sach (khong loi kho) %s" % [x[:200] for x in e][:3], e == [])
        check("phep tinh lai doc lap 0/0 voi +-Infinity / NaN %s" % (st.get("inspection_key_diff"),),
              st.get("inspection_key_diff") == (0, 0))
        # B40g5: dem ng_qty >= 'Infinity' (+Infinity va NaN); -Infinity (6611) khong vao
        check("inspection_ng_nan 6610 + 6612 %s" % st.get("inspection_ng_nan"),
              st.get("inspection_ng_nan") == ["6610", "6612"])

        per = outcome_by_id(q)
        want = {"6600": "pass_dac_cach", "6601": "pass_sau_sorting", "6602": "tra_hang", "6603": "pass_dac_cach",
                "6604": "tra_hang", "6605": "khac", "6606": "khong_dat", "6607": "cho", "6608": "khac",
                "6609": "khac", "6613": "pass_sau_sorting", "6614": "cho", "6615": "pass"}
        for k, v in sorted(want.items()):
            check("lo %s -> %s (tinh tay %s)" % (k, v, per.get(k)), per.get(k) == v)

        # Dem cua --check phai khop tinh tay: nen seed (6000 pass, 6002 cho) + cac lo tren (6610 first_ng false, B40g5)
        exp = {"pass": 1, "cho": 1}
        for v in per.values():
            exp[v] = exp.get(v, 0) + 1
        # nen seed co the co them lo; lay nen bang cach tru phan >= 6600
        base = q("SELECT count(*) FROM mes_core.fact_inspection WHERE first_ng AND src_id < 6600")
        oc = st.get("inspection_outcome") or {}
        mine = {}
        for v in per.values():
            mine[v] = mine.get(v, 0) + 1
        tot_oc = sum(oc.values())
        check("tong bang ket qua cuoi = so lo first_ng (%s vs %s + %s)" % (tot_oc, base, len(per)),
              tot_oc == int(base[0]) + len(per))
        for k, v in mine.items():
            check("--check nhom %s >= %d (lo 66xx) %s" % (k, v, oc.get(k)), oc.get(k, 0) >= v)
        check("--check khong co nhom ngoai INSP_OUTCOMES %s" % oc, set(oc) <= set(bc.INSP_OUTCOMES))
        check("khong_dat dung 1 (6606; 6612 NaN khong vao) %s" % oc.get("khong_dat"), oc.get("khong_dat") == 1)
        check("pass_dac_cach dung 2 (6600, 6603) %s" % oc.get("pass_dac_cach"), oc.get("pass_dac_cach") == 2)
        check("tra_hang dung 2 (6602, 6604) %s" % oc.get("tra_hang"), oc.get("tra_hang") == 2)

        loss = (st.get("inspection_sorted") or (None, None, None))[1]
        print("GHI CHU  hao hut sau sorting khi co qty NaN (6613): %s" % (st.get("inspection_sorted"),))
        check("log ket qua cuoi khong co chuoi 'None'", not any("None" in m for lv, m in logs
                                                                  if "ket qua cuoi" in m))
        del loss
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
