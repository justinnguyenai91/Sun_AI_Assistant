# -*- coding: utf-8 -*-
"""B38c vong 2 — sun-tester: dieu kien moi cua _check_kg_defect (chi so dong noi ghi la TRAM, graph cho ra chuyen)
khong duoc che loi that; dong noi ghi la cong doan lech chuyen phai ra WARNING (khong SAI).

Nen _core_base.seed (FAC01): line 1/2 (ca hai ma L01), process 10 -> line 1, 12 -> line 2; ws 102 -> 12.
  3200 line 1 / process 12, khong tram  -> giu 1/12, WARNING 1 dong, --check DAT
  3202 tram 102                          -> 2/12
Sua tay bang ket qua (moi lan dung lai):
  3202 line_id=1                         -> SAI kg_edge (noi ghi tram)
  3202 line_code NULL (fl NULL)          -> SAI 1 dong kg_edge, vi du co 3202 (B38e; truoc chi gop x/y lech)
  product 2000 MANUAL (tram 100) line_id=2 -> SAI kg_edge (2001 la AUTO, ngoai graph)
  3200 line_id=2 (noi ghi cong doan)     -> kg khong so, nhung _check_defect_line phai SAI
B39b (gop B38d):
  3200 line_code NULL (fl NULL)          -> WARNING noi ghi cong doan van dem 1 dong (ma cu `fl <> pl` dem 0)
  DB sach                                -> khong SAI danh muc raw, stats catalog_dup rong
  DB rieng, t_md_process 12 / t_md_work_station 102 chen lap (id, FAC01) -> SAI "danh muc raw <bang>: ..." kem khoa

Chay: python tests/test_build_core_defect_tram_pha2.py (tu Backend). Container tam sun_test_<ngau nhien>, xoa dung ten.
"""
import io
import logging
import os
import re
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
        # B38e: fl NULL la lech — dem 1 dong va vi du phai chi ra 3202 (truoc day `fl <> pl` bo sot ca hai)
        q(W % ("line_code = NULL", "t_part_defect", 3202))
        e = [x for x in bc.check_db(DB, FAC) if x.startswith("kg_edge: ")]
        check("3202 line_code NULL (fl NULL) -> --check SAI 1 dong, vi du co 3202 %s" % e,
              len(e) == 1 and e[0].startswith("kg_edge: 1 dong fact_defect co chuyen KHAC")
              and re.search(r"\(vd [^)]*t_part_defect:3202:", e[0]) is not None)
        bc.build_db(DB, FAC)
        tampered("product 2000 MANUAL (tram 100, chuyen 1) sang chuyen 2", W % ("line_id = 2", "t_process_defect", 2000),
                 ["kg_edge: 1 dong fact_defect co chuyen KHAC"])
        tampered("3200 (noi ghi cong doan) doi chuyen 2", W % ("line_id = 2", "t_part_defect", 3200),
                 ["fact_defect part lech phep tinh lai"])
        check("dung lai -> --check DAT", bc.check_db(DB, FAC) == [])

        # B38d(1): dong noi ghi cong doan co fl NULL (chuyen khong noi duoc) cung lech chuyen cua cong doan — `fl <> pl`
        # voi NULL ra NULL nen ma cu dem 0, khong WARNING
        q(W % ("line_code = NULL", "t_part_defect", 3200))
        grab.msgs = []
        lg.addHandler(grab)
        lg.setLevel(logging.WARNING)
        bc._check_kg_defect(DB, {})
        lg.removeHandler(grab)
        lg.setLevel(old_level)
        warn = [m for lv, m in grab.msgs if lv == "WARNING" and "noi ghi la cong doan" in m]
        check("B38d(1): 3200 fl NULL (noi ghi cong doan 12, chuyen 2) -> WARNING 1 dong %s" % warn,
              len(warn) == 1 and " 1 dong noi ghi la cong doan" in warn[0])
        bc.build_db(DB, FAC)

        # B38d(2): kho sach -> khong SAI khoa danh muc, stats catalog_dup rong, du bang
        st = {}
        e = bc.check_db(DB, FAC, st)
        check("B38d(2): DB sach -> khong SAI danh muc raw, catalog_dup rong %s %s" % (e, st.get("catalog_dup")),
              e == [] and st.get("catalog_dup") == {})
        # (id, nha may) lap trong danh muc raw — fixture khong co PK nen chen duoc; DB rieng de khong ban DB chinh
        for db2, tbl, where, want in (
                ("raw_tms_20260917", "t_md_process", "process_id = 12", "12/FAC01"),
                ("raw_tms_20260916", "t_md_work_station", "workstation_id = 102", "102/FAC01")):
            lr.psql("CREATE DATABASE %s" % db2)
            load_fixture(cname, db2, check)
            seed(db2, FAC)
            lr.psql("INSERT INTO public.%s SELECT * FROM public.%s WHERE %s" % (tbl, tbl, where), db2)
            try:
                bc.build_db(db2, FAC)
            except bc.CoreError:
                pass
            st2 = {}
            e2 = bc.check_db(db2, FAC, st2)
            hit = [x for x in e2 if x.startswith("danh muc raw %s: 1 khoa (id, nha may) lap, 1 dong thua" % tbl)]
            check("B38d(2): %s lap (%s) -> --check SAI co ten bang va khoa %s" % (tbl, want, hit),
                  len(hit) == 1 and want in hit[0] and st2.get("catalog_dup") == {tbl: (1, 1)}
                  and not [x for x in e2 if x.startswith("danh muc raw") and tbl not in x])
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
