# -*- coding: utf-8 -*-
"""B38c vong 2 — sun-tester: dieu kien moi cua _check_kg_defect (chi so dong noi ghi la TRAM, graph cho ra chuyen)
khong duoc che loi that; dong noi ghi la cong doan lech chuyen phai ra WARNING (khong SAI).

Nen _core_base.seed (FAC01): line 1/2 (ca hai ma L01), process 10 -> line 1, 12 -> line 2; ws 102 -> 12.
  3200 line 1 / process 12, khong tram  -> giu 1/12, WARNING 1 dong, --check DAT
  3202 tram 102                          -> 2/12
Sua tay bang ket qua (moi lan dung lai):
  3202 line_id=1                         -> SAI kg_edge (noi ghi tram)
  3202 line_code NULL (fl NULL)          -> SAI (gop x/y lech)
  product 2000 MANUAL (tram 100) line_id=2 -> SAI kg_edge (2001 la AUTO, ngoai graph)
  3200 line_id=2 (noi ghi cong doan)     -> kg khong so, nhung _check_defect_line phai SAI

Chay: python tests/test_build_core_defect_tram_pha2.py (tu Backend). Container tam sun_test_<ngau nhien>, xoa dung ten.
"""
import io
import logging
import os
import secrets
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _core_base import IMAGE, insert, load_fixture, seed, sh, start_container  # noqa: E402
from _fact_base import ENV_KEYS, docker_ok, restore_env  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
DB = "raw_tms_20260918"
FAC = "FAC01"


class Grab(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.WARNING)
        self.msgs = []

    def emit(self, record):
        self.msgs.append((record.levelname, record.getMessage()))


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    print(("DAT  " if cond else "SAI  ") + name)
    if not cond:
        fails += 1


def part(db, pid, **kw):
    insert(db, "t_part_defect", FAC, part_defect_id=pid, **dict(dict(
        line_id=1, process_id=10, material_id=40, prod_order_id=500, defect_qty=1, defect_date="2026-09-17",
        shift="D001001", defect_reason="R", action="A", i_state="RUNNING"), **kw))


def run():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    lg = logging.getLogger("build_core")
    grab = Grab()
    old_level = lg.level
    try:
        if not start_container(cname, check):
            return
        lr.psql("CREATE DATABASE %s" % DB)
        load_fixture(cname, DB, check)
        seed(DB, FAC)
        part(DB, 3200, process_id=12, workstation_id=None)
        part(DB, 3202, workstation_id=102)
        q = lambda s: lr.psql(s, DB)  # noqa: E731

        bc.build_db(DB, FAC)
        lg.addHandler(grab)
        lg.setLevel(logging.WARNING)
        st = {}
        e = bc.check_db(DB, FAC, st)
        lg.removeHandler(grab)
        lg.setLevel(old_level)
        check("du lieu hop luat -> --check DAT %s" % e, e == [])
        warn = [m for lv, m in grab.msgs if lv == "WARNING" and "noi ghi la cong doan" in m]
        check("WARNING dong noi ghi cong doan lech chuyen: 1 dong %s" % warn,
              len(warn) == 1 and " 1 dong noi ghi la cong doan" in warn[0])
        kd = st.get("kg_defect") or {}
        check("stats kg_defect line_mismatch 0, ml_diff (0,0) %s" % kd,
              kd.get("line_mismatch") == 0 and kd.get("ml_diff") == (0, 0))

        def tampered(name, sql, want_any):
            q(sql)
            e = bc.check_db(DB, FAC)
            check("%s -> --check SAI (%s) %s" % (name, want_any, e),
                  any(any(x.startswith(w) for w in want_any) for x in e))
            bc.build_db(DB, FAC)

        W = "UPDATE mes_core.fact_defect SET %s WHERE source_table = '%s' AND src_id = %d"
        tampered("3202 (tram 102, chuyen 2) ve chuyen 1", W % ("line_id = 1", "t_part_defect", 3202),
                 ["kg_edge: 1 dong fact_defect co chuyen KHAC"])
        tampered("3202 line_code NULL (fl NULL)", W % ("line_code = NULL", "t_part_defect", 3202),
                 ["kg_edge: 0 dong fact_defect co chuyen KHAC"])
        tampered("product 2000 MANUAL (tram 100, chuyen 1) sang chuyen 2", W % ("line_id = 2", "t_process_defect", 2000),
                 ["kg_edge: 1 dong fact_defect co chuyen KHAC"])
        tampered("3200 (noi ghi cong doan) doi chuyen 2", W % ("line_id = 2", "t_part_defect", 3200),
                 ["fact_defect part lech phep tinh lai"])
        check("dung lai -> --check DAT", bc.check_db(DB, FAC) == [])
    finally:
        lg.removeHandler(grab)
        lg.setLevel(old_level)
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])


if docker_ok():
    run()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
