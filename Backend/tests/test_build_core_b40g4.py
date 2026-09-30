# -*- coding: utf-8 -*-
"""B40g4 — bang ket qua cuoi cua lo lan dau NG: nhom 'pass' (luat 5: PASS khong action / SORTING chua sorted, ke ca
REJECTED / SAVED + PASS), nhom 'khong_dat' (lo theo NHAN ma FAIL), ng_qty NaN -> first_ng false (core_60 va phep tinh
lai doc lap) + log INFO.

Nen: _core_base.seed + seed_b40g4 (rieng, khong dung seed_b40g / seed_b40g3 de so dem doc lap). Chi TMS (FAC01).
Container tam sun_test_<ngau nhien>, thu muc mkdtemp xoa qua dung bien do. Khong dung sun_dw, khong goi Groq / MES.
Ca pha: sua tay first_ng 6507; core_60 bo `<> 'NaN'`; bo nhanh 'pass' khoi CASE cua --check -> 6500 ve 'khac'.
Chay: python tests/test_build_core_b40g4.py (tu Backend).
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
SORTING = "D047001"
SAVED, APPROVED, REJECTED = "D018001", "D018003", "D018004"
PLANNED, PASS, FAIL = "D024001", "D024002", "D024003"
PASS_WHEN = "WHEN qc_result = {ps} AND (action IS NULL OR (action = {so} AND sorted_qty IS NULL)) THEN 'pass' "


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


# ---- phan thuan
_sql = open(os.path.join(bc.SQL_DIR, "core_60_inspection.sql"), encoding="utf-8").read()
check("core_60: first_ng loai NaN (B40g5: < 'Infinity')",
      "coalesce(i.ng_qty > 0 AND i.ng_qty < 'Infinity', false) AS first_ng" in _sql)
check("_insp_keys_sql: first_ng loai NaN bang CASE rieng",
      "CASE WHEN w.nq > 0 AND w.nq < 'Infinity' THEN true ELSE false END AS ng" in bc._insp_keys_sql("FAC01"))
check("INSP_OUTCOMES: pass sau pass_sau_sorting, khong_dat truoc cho %s" % (bc.INSP_OUTCOMES,),
      bc.INSP_OUTCOMES == ("tu_choi_duyet", "tra_hang", "pass_dac_cach", "pass_sau_sorting", "pass", "khong_dat",
                           "cho", "khac"))


def seed_b40g4(db, fac):
    """Goi SAU seed() (vat tu 40, NCC 60, nhan 6950 -> vat tu 41, lan kiem 6000). Lan kiem 6500+, ke hoach 7000+.
      6500 PASS ng 2 khong action -> pass              6501 SORTING PASS sorted NULL -> pass
      6502 REJECTED + PASS khong action -> pass        6503 SAVED + PASS + SORTING sorted NULL -> pass
      6504 NHAN ng 3 FAIL -> khong_dat                 6505 NHAN ng 1 PASS -> pass
      6506 NHAN ng 1 PLANNED -> cho                    6507 ng NaN PASS -> first_ng false, log NaN
      6508 FAIL + SORTING sorted 80 -> khac"""
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731

    def insp(iid, qc, ng):
        ins("t_inspection_gr_result", inspection_id=iid, inspection_time="2026-09-17 03:00",
            i_dte_log_i="2026-09-17 01:00", qty=100, sample_qty=5, ng_qty=ng, qc_result=qc, i_state="RUNNING")

    def lot(iid, gid, action, app, qc, sq=None, ng=1):
        ins("t_md_good_receipt_plan", i_gr_plan_id=gid, gr_no="GR%d" % gid, gr_type="D020001", material_id=40,
            i_state="RUNNING")
        ins("t_md_purchase_gr_plan", i_gr_plan_id=gid, supplier_id=60, pur_order_no="PUR%d" % gid)
        insp(iid, qc, ng)
        ins("t_inspection_gr_plan_result", inspection_id=iid, i_gr_plan_id=gid, action=action, app_status=app,
            sorted_qty=sq)

    def label(iid, qc, ng):
        insp(iid, qc, ng)
        ins("t_inspection_gr_label_result", inspection_id=iid, gr_plan_inspection_id=6000, label_id=6950)
    lot(6500, 7000, None, None, PASS, ng=2)
    lot(6501, 7001, SORTING, APPROVED, PASS)
    lot(6502, 7002, None, REJECTED, PASS)
    lot(6503, 7003, SORTING, SAVED, PASS)
    label(6504, FAIL, 3)
    label(6505, PASS, 1)
    label(6506, PLANNED, 1)
    lot(6507, 7007, None, None, PASS, ng="NaN")
    lot(6508, 7008, SORTING, APPROVED, FAIL, sq=80)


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
        seed_b40g4(T, "FAC01")
        bc.build_db(T, "FAC01")
        q = lambda s: lr.psql(s, T)  # noqa: E731

        got = q("SELECT string_agg(concat_ws(':', src_id, inspect_kind, first_ng::text), ',' ORDER BY src_id) "
                "FROM mes_core.fact_inspection WHERE src_id >= 6500")
        check("loai lan kiem va first_ng (6507 NaN -> false) %s" % got,
              got == ["6500:plan:true,6501:plan:true,6502:plan:true,6503:plan:true,6504:label:true,6505:label:true,"
                      "6506:label:true,6507:plan:false,6508:plan:true"])
        check("ng_qty NaN giu nguyen so MES trong kho",
              q("SELECT ng_qty::text FROM mes_core.fact_inspection WHERE src_id = 6507") == ["NaN"])

        e, st, logs = check_logged(T, "FAC01")
        check("--check sach %s" % e, e == [])
        check("phep tinh lai doc lap 0/0 (ke ca NaN) %s" % (st.get("inspection_key_diff"),),
              st.get("inspection_key_diff") == (0, 0))
        oc = st.get("inspection_outcome")
        # nen seed: 6000 (PASS khong action) -> pass, 6002 (FAIL chua sorted) -> cho. 6507 khong first_ng -> ngoai bang
        check("bang ket qua cuoi: pass 6000 6500-6503 6505, khong_dat 6504, cho 6002 6506, khac 6508 %s" % oc,
              oc == {"pass": 6, "khong_dat": 1, "cho": 2, "khac": 1})
        info = [m for lv, m in logs if lv == logging.INFO]
        check("log INFO ket qua cuoi theo thu tu INSP_OUTCOMES",
              any("ket qua cuoi cua lo lan dau NG: pass 6, khong_dat 1, cho 2, khac 1" in m for m in info))
        check("log INFO so lo ng_qty NaN (6507) %s" % st.get("inspection_ng_nan"),
              st.get("inspection_ng_nan") == ["6507"]
              and any("1 lo ng_qty NaN" in m and "6507" in m for m in info)
              and not any("NaN" in m for lv, m in logs if lv >= logging.WARNING))

        # ---- ca pha 1: sua tay first_ng 6507 -> phep tinh lai doc lap bat
        q("UPDATE mes_core.fact_inspection SET first_ng = true WHERE src_id = 6507")
        try:
            e = bc.check_db(T, "FAC01")
        finally:
            q("UPDATE mes_core.fact_inspection SET first_ng = false WHERE src_id = 6507")
        check("first_ng 6507 (NaN) -> true: --check SAI %s" % [x[:200] for x in e][:2],
              any("fact_inspection lech phep tinh lai doc lap" in x and "6507" in x for x in e))
        check("tra lai -> sach", bc.check_db(T, "FAC01") == [])

        # ---- ca pha 2: core_60 bo `<> 'NaN'` -> NaN > 0 la true -> --check SAI
        sd = tempfile.mkdtemp(prefix="sun_test_b40g4_sql_")
        try:
            sub = os.path.join(sd, "sql")
            shutil.copytree(bc.SQL_DIR, sub)
            p = os.path.join(sub, "core_60_inspection.sql")
            with open(p, encoding="utf-8") as f:
                s = f.read()
            # B40g5: dieu kien loai NaN nay la `< 'Infinity'` (bat ca NaN lan +Infinity)
            new = "coalesce(i.ng_qty > 0 AND i.ng_qty < 'Infinity', false) AS first_ng"
            check("dot bien SQL: tim thay cho sua", s.count(new) == 1)
            with open(p, "w", encoding="utf-8") as f:
                f.write(s.replace(new, "coalesce(i.ng_qty > 0, false) AS first_ng"))
            bc.build_db(T, "FAC01", sql_dir=sub)
            check("core_60 bo NaN: 6507 thanh first_ng true",
                  q("SELECT first_ng::text FROM mes_core.fact_inspection WHERE src_id = 6507") == ["true"])
            e = bc.check_db(T, "FAC01")
            check("core_60 bo <> 'NaN' -> --check SAI (6507) %s" % [x[:200] for x in e][:2],
                  any("fact_inspection lech phep tinh lai doc lap" in x and "6507" in x for x in e))
        finally:
            shutil.rmtree(sd, ignore_errors=True)
        bc.build_db(T, "FAC01")
        check("dung lai sach", bc.check_db(T, "FAC01") == [])

        # ---- ca pha 3: bo nhanh 'pass' khoi CASE cua --check (boc _psql, cat dung chuoi WHEN) -> 6500 ve khac
        pw = PASS_WHEN.format(ps=lr._lit(PASS), so=lr._lit(SORTING))
        hit = []
        orig = bc._psql

        def cut(sql, db):
            if pw in sql:
                hit.append(1)
                sql = sql.replace(pw, "")
            return orig(sql, db)
        bc._psql = cut
        try:
            _, st2, _ = check_logged(T, "FAC01")
        finally:
            bc._psql = orig
        oc2 = st2.get("inspection_outcome") or {}
        check("dot bien: tim thay nhanh pass de cat", len(hit) == 1)
        # 6000 6500 6501 6502 6503 6505 roi ve khac (cung 6508); khong nhom nao khac doi
        check("bo nhanh pass -> 6500 (va 5 lo PASS kia) ve khac %s" % oc2,
              "pass" not in oc2 and oc2.get("khac") == 7 and oc2.get("khong_dat") == 1 and oc2.get("cho") == 2)
        _, st3, _ = check_logged(T, "FAC01")
        check("tra lai -> pass 6 %s" % st3.get("inspection_outcome"),
              (st3.get("inspection_outcome") or {}).get("pass") == 6)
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
