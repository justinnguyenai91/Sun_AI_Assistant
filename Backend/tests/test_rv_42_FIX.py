# -*- coding: utf-8 -*-
"""Cross-review verification for MUSE-42-FIX (reviewer M2, no product change).

The article claims the 35 -> 40 kg_edge gap in B40c T10 and B40c2 R is
exactly the five classification edges of the new tree rel, and that the
workforce table of 4.2 creates no kg_edge rel. This script checks that
claim behaviourally on a fresh seed build, without reading the article's
tester sources: it builds the current core for FAC01 and DJVN1, counts
the classification edges from the seed catalogue, and shows that removing
only those edges restores the pre-fix filter result while every other rel
keeps its row set. It also re-checks the MHM-P2a S3 premise (105 level
types per factory, workforce columns matching the DDL fixture).

Run: python tests/test_rv_42_FIX.py (from Backend, through tang1_muse.sh).
"""
import io
import json
import logging
import os
import re
import secrets
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
from _core_base import load_fixture, seed, start_container  # noqa: E402
from _fact_base import ENV_KEYS, docker_ok, restore_env  # noqa: E402
from _fact_base import sh  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    print(("DAT  " if cond else "SAI  ") + name)
    if not cond:
        fails += 1


def kg_edge_md5(q, cols, where):
    return q("SELECT count(*) || ':' || coalesce(md5(string_agg(x, E'\\n' ORDER BY x)), '-') "
             "FROM (SELECT concat_ws('|', %s) AS x FROM mes_core.kg_edge %s) z"
             % (", ".join("coalesce(%s::text, '<N>')" % lr._q(c) for c in cols), where))[0]


def rel_counts(q):
    out = {}
    for row in q("SELECT rel || '|' || count(*) FROM mes_core.kg_edge GROUP BY rel ORDER BY rel"):
        rel, cnt = row.rsplit("|", 1)
        out[rel] = int(cnt)
    return out


def static_s3_checks():
    with open(os.path.join(BACKEND, "app", "config", "luoc_do_mes.json"), encoding="utf-8") as f:
        model = json.load(f)
    for fac in ("TMS", "DJVN"):
        levels = model["nha_may"][fac]["loai_cap"]
        check("S3 %s has 105 level types" % fac, len(levels) == 105)
        check("S3 %s has workforce table" % fac, "t_md_daily_workforce_info" in levels)
    with open(os.path.join(BACKEND, "tests", "fixtures", "raw_dim_schema.sql"), encoding="utf-8") as f:
        ddl = f.read()
    m = re.search(r"CREATE TABLE public\.t_md_daily_workforce_info \((.*?)\);", ddl, re.S)
    ddl_cols = sorted(l.strip().split()[0].strip(",") for l in m.group(1).strip().splitlines() if l.strip())
    for fac in ("TMS", "DJVN"):
        a_cols = sorted(model["nha_may"][fac]["loai_cap"]["t_md_daily_workforce_info"]["cot"])
        check("S3 %s workforce columns match DDL fixture (%d cols)" % (fac, len(ddl_cols)),
              a_cols == ddl_cols and len(ddl_cols) == 29)  # 29 since MES added i_work_form_* after 22/10

def docker_part():
    cname = "sun_test_rv42_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_container(cname, check):
            return
        dbs = {"FAC01": "raw_tms_20261231", "DJVN1": "raw_djvn_20261231"}
        for fac, db in dbs.items():
            lr.psql("CREATE DATABASE %s" % db)
            load_fixture(cname, db, check)
            seed(db, fac)
        for fac, db in dbs.items():
            q = lambda s, db=db: lr.psql(s, db)  # noqa: E731
            bc.build_db(db, fac)
            cols = q("SELECT column_name FROM information_schema.columns "
                     "WHERE table_schema = 'mes_core' AND table_name = 'kg_edge' "
                     "ORDER BY ordinal_position")
            got = {}
            for row in q("SELECT src_type || '|' || dst_type || '|' || count(*) "
                         "FROM mes_core.kg_edge WHERE rel = 'phan_loai' "
                         "GROUP BY src_type, dst_type"):
                src, dst, cnt = row.rsplit("|", 2)
                got[(src, dst)] = int(cnt)
            want = {("equipment_group", "equipment_class"): 1,
                    ("equipment_class", "equipment"): 2,
                    ("material_group", "material"): 2}
            check("%s classification edges are exactly 1 + 2 + 2 = 5 %s" % (fac, got), got == want)
            counts = rel_counts(q)
            check("%s no workforce rel in kg_edge" % fac, not any("workforce" in r for r in counts))
            wf = q("SELECT count(*) FROM mes_core.fact_line_workforce")
            check("%s workforce fact table is built (%s rows)" % (fac, wf), int(wf[0]) > 0)
            pre_fix = kg_edge_md5(q, cols, "WHERE rel NOT IN ('khieu_nai', 'may_bao_tri')")
            post_fix = kg_edge_md5(q, cols, "WHERE rel NOT IN ('khieu_nai', 'may_bao_tri', 'phan_loai')")
            check("%s pre-fix filter sees exactly 5 more rows than post-fix (%s vs %s)"
                  % (fac, pre_fix, post_fix),
                  int(pre_fix.split(":")[0]) == int(post_fix.split(":")[0]) + 5
                  and pre_fix.split(":", 1)[1] != post_fix.split(":", 1)[1])
            before = rel_counts(q)
            q("DELETE FROM mes_core.kg_edge WHERE rel = 'phan_loai'")
            after = rel_counts(q)
            check("%s deleting only classification edges leaves every other rel untouched" % fac,
                  all(after.get(r, 0) == c for r, c in before.items() if r != "phan_loai")
                  and "phan_loai" not in after)
            simulated_old = kg_edge_md5(q, cols, "WHERE rel NOT IN ('khieu_nai', 'may_bao_tri')")
            check("%s simulated old build under old filter matches post-fix md5" % fac,
                  simulated_old == post_fix)
            tree_rels = [r for _s, r, _d in bc.KG_RELS]
            check("%s classification rel appears 3 times in KG_RELS" % fac,
                  tree_rels.count("phan_loai") == 3)
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])


if __name__ == "__main__":
    static_s3_checks()
    if docker_ok():
        docker_part()
    else:
        check("docker available", False)
    print("%d/%d ca dung" % (n - fails, n))
    print("DAT — 0 loi" if fails == 0 else "CO LOI — %d loi" % fails)
    sys.exit(1 if fails else 0)
