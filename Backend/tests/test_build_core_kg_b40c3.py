# -*- coding: utf-8 -*-
"""B40c3 — canh khieu_nai: mo ta n_rows ghi dich theo source; --check log (khong SAI) phieu tro danh muc nha may khac.

  * KG_REL_N_ROWS["khieu_nai"]: iqc = linh kien loi NCC giao (part_id), pqc / market = model / vat tu (material_id).
  * _check_kg_claim_maint -> stats kg_claim_maint.cross {"nha may|source": other, other_edge, null_code, null_edge}:
    tu raw (_CLAIM_RAW + _claim_live), dich iqc = part_*, nguon khac = vat tu; ma nha may NULL dem rieng.

Nen: _core_base.seed + seed_c3 (phieu 16000+, vat tu 44 va doi tac 62 chi o FAC02). Chi TMS (FAC01). Container tam
sun_test_<ngau nhien>. Khong dung sun_dw, khong goi Groq / MES.
Ca pha: dem khac nha may luon ra 0; gop NULL vao "khac"; bo loc nha may cua phieu.
Chay: python tests/test_build_core_kg_b40c3.py (tu Backend).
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
# 16000 (linh kien FAC02, thanh canh), 16001 (NCC ghi FAC02, 60 khong co o FAC02 -> khong canh); NULL: 16002 (ma linh
# kien NULL), 16006 (ma NCC NULL). 16003 chi vat tu ghi FAC02 -> iqc KHONG dem (dich iqc la linh kien).
# B40g6(2): + odd_code / odd_edge (ma nha may lech dang) — nen nay khong co ca nao (ca lech dang o tester b40c3_b40g5)
WANT = {"FAC01|iqc": dict(other=2, other_edge=1, null_code=2, null_edge=0, odd_code=0, odd_edge=0),
        "FAC01|pqc": dict(other=1, other_edge=1, null_code=0, null_edge=0, odd_code=0, odd_edge=0),
        "FAC01|market": dict(other=1, other_edge=1, null_code=0, null_edge=0, odd_code=0, odd_edge=0)}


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


def with_sql(pairs, fn):
    """Boc bc._psql: thay tung cap chuoi CHI trong truy van dem khac nha may (co 'AS khac') — cac truy van khac cua
    --check giu nguyen; tra (so truy van bi sua, ket qua fn())."""
    hit, orig = [], bc._psql

    def cut(sql, db):
        new = sql
        if "AS khac" in sql:
            for a, b in pairs:
                new = new.replace(a, b)
        if new != sql:
            hit.append(1)
        return orig(new, db)
    bc._psql = cut
    try:
        r = fn()
        return len(hit), r
    finally:
        bc._psql = orig


def cross(st):
    return (st.get("kg_claim_maint") or {}).get("cross")


# ---- phan thuan
_d = bc.KG_REL_N_ROWS["khieu_nai"]
check("mo ta khieu_nai: iqc = linh kien loi NCC giao (part_id)",
      "iqc = linh kien loi NCC giao (part_id)" in _d)
check("mo ta khieu_nai: pqc / market = model / vat tu (material_id)",
      "pqc / market = model / vat tu (material_id)" in _d)
check("mo ta khieu_nai giu phan cu (so phieu, CUNG source, KHONG lay n_rows)",
      _d.startswith("so phieu khieu nai") and "CUNG source" in _d and "KHONG lay n_rows" in _d)
_x = bc._kg_claim_cross_sql("FAC01", "true")
check("_kg_claim_cross_sql: ba nhanh raw qua _claim_live (bo DELETED + nha may)",
      all(bc._claim_live(t, "FAC01") in _x for t in ("t_iqc_defect_report", "t_pqc_defect", "t_market_defect")))
check("_kg_claim_cross_sql: iqc lay part_factory_code, pqc cot vat tu, dung IS DISTINCT FROM",
      "part_factory_code" in _x and "i_material_defect_factory_code" in _x and "partner_factory_code" in _x
      and _x.count("IS DISTINCT FROM") == 2)


def seed_c3(db, fac):
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731
    ins("t_md_material_master", i_material_master_id=44, i_material_group_id=1, i_code="M44", i_name="m44 fac02",
        i_state="RUNNING", i_factory_code="FAC02")
    ins("t_partner_code", i_partner_code_id=62, i_code="PT62", i_national_name="Cong ty FAC02", i_state="RUNNING",
        i_factory_code="FAC02")
    cl = dict(i_state="RUNNING", supplier_id=60, open_claim_date="2026-09-20", material_id=40, ng_qty=1)

    def iqc(i, **kw):
        ins("t_iqc_defect_report", **dict(dict(cl, iqc_defect_report_id=i, part_id=40), **kw))
    iqc(16000, part_id=44, part_factory_code="FAC02")
    iqc(16001, supplier_factory_code="FAC02")
    iqc(16002, part_factory_code=None)
    iqc(16003, material_id=44, material_factory_code="FAC02")
    iqc(16006, supplier_factory_code=None)
    iqc(16007, part_id=None, part_factory_code="FAC02")
    # phieu cua nha may khac va phieu DELETED: khong vao tap dem du ma lech
    iqc(16008, i_factory_code="FAC02")
    iqc(16009, part_id=44, part_factory_code="FAC02", i_state="DELETED")
    ins("t_pqc_defect", i_pqc_defect_id=16004, i_defect_date="2026-09-20", i_material_defect_id=44,
        i_material_defect_factory_code="FAC02", i_supplier_id=60, i_defect_qty=1, i_state="RUNNING")
    ins("t_market_defect", market_defect_id=16005, open_claim_date="2026-09-20", material_master_id=40,
        partner_code_id=62, partner_factory_code="FAC02", ng_qty=1, i_state="RUNNING")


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
        seed_c3(T, "FAC01")
        bc.build_db(T, "FAC01")
        q = lambda s: lr.psql(s, T)  # noqa: E731

        ed = q("SELECT string_agg(level || ':' || dst_id, ',' ORDER BY level, dst_id) FROM mes_core.kg_edge "
               "WHERE rel = 'khieu_nai' AND first_date = '2026-09-20'")
        # tinh tay: iqc 16000 -> 44, 16003 -> 40 (dich linh kien); pqc 16004 -> 44; market 16005 -> 40
        check("canh khieu_nai 20/09 dung tinh tay %s" % ed, ed == ["iqc:40,iqc:44,market:40,pqc:44"])

        e, st, logs = check_logged(T, "FAC01")
        check("--check sach (chi log, khong SAI) %s" % [x[:200] for x in e][:3], e == [])
        check("stats cross dung tinh tay %s" % cross(st), cross(st) == WANT)
        info = [m for lv, m in logs if lv == logging.INFO]
        check("log iqc: 2 phieu linh kien / doi tac nha may khac (1 van canh), 2 phieu ma NULL",
              any("khieu nai FAC01 iqc: 2 phieu co linh kien / doi tac ghi ma nha may khac (1 van thanh canh); "
                  "2 phieu co id ma ma nha may NULL (0 van thanh canh)" in m for m in info))
        check("log pqc noi 'vat tu'",
              any("khieu nai FAC01 pqc: 1 phieu co vat tu / doi tac ghi ma nha may khac (1 van thanh canh)" in m
                  for m in info))
        check("khong WARNING nao ve nha may khac",
              not any("nha may khac" in m for lv, m in logs if lv >= logging.WARNING))

        # ---- ca pha 1: dem khac nha may luon ra 0
        k, (e1, st1, _l) = with_sql([("upper(btrim(r.tf)) NOT IN", "false AND upper(btrim(r.tf)) NOT IN"),
                                     ("upper(btrim(r.pf)) NOT IN", "false AND upper(btrim(r.pf)) NOT IN")],
                                    lambda: check_logged(T, "FAC01"))
        check("dot bien dem 0: tim thay (%d)" % k, k == 1)
        c1 = cross(st1) or {}
        check("dem 0 -> lech WANT (bat duoc) %s" % c1,
              c1 != WANT and all(v["other"] == 0 for v in c1.values()))

        # ---- ca pha 2: gop NULL vao "khac" (bo dieu kien ma khac NULL) -> iqc thoi phong
        k, (_e2, st2, _l) = with_sql([("r.tf IS NOT NULL AND upper(btrim(r.tf)) NOT IN",
                                       "coalesce(upper(btrim(r.tf)), 'NULL') NOT IN"),
                                      ("r.pf IS NOT NULL AND upper(btrim(r.pf)) NOT IN",
                                       "coalesce(upper(btrim(r.pf)), 'NULL') NOT IN")],
                                     lambda: check_logged(T, "FAC01"))
        c2 = cross(st2) or {}
        check("dot bien gop NULL: tim thay (%d)" % k, k == 1)
        check("gop NULL -> iqc other 4 thay 2 (bat duoc) %s" % c2.get("FAC01|iqc"),
              (c2.get("FAC01|iqc") or {}).get("other") == 4 and c2 != WANT)

        # ---- ca pha 3: bo loc nha may cua phieu -> 16008 (FAC02) lot vao
        k, (_e3, st3, _l) = with_sql([("AND i_factory_code = 'FAC01'", "")], lambda: check_logged(T, "FAC01"))
        c3 = cross(st3) or {}
        check("dot bien bo loc nha may: tim thay (%d)" % k, k == 1)
        check("bo loc nha may -> co dong FAC02|iqc (bat duoc) %s" % sorted(c3), "FAC02|iqc" in c3 and c3 != WANT)

        _e, st4, _l = check_logged(T, "FAC01")
        check("tra lai -> dung WANT", cross(st4) == WANT)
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
