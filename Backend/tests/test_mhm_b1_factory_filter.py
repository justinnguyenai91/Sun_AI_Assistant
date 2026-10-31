"""MUSE-MHM-B1-LOC — every KG tree edge and org-tree node is factory-filtered.

The bug: _kg_cay_canh_sql and _kg_edge_src_sql filtered only non-org tree
edges (KG_TREE_LOC), and the handwritten org nodes in core_98_kg.sql had no
factory filter at all. When raw holds rows of both factories with the SAME id
at every org level, a FAC01 KG could therefore contain DJVN1 nodes and edges
(and vice versa), exactly like the work_form duplicate-id bug fixed for the
new tree in MHM-P2b1.

1. SQL generation (no docker): every tree edge in _kg_cay_canh_sql carries a
   factory WHERE, every tree edge in _kg_edge_src_sql carries a factory
   filter, and every handwritten org node in core_98_kg.sql carries a
   factory WHERE. Red on the original code (org edges/nodes unfiltered).
2. Real KG build (docker, skipped with a reason when docker/image is
   missing, like test_mhm_p2b1): synthetic org rows, id 1 at every level,
   for both FAC01 and DJVN1 in one raw DB. Build only core_98_kg.sql for
   FAC01, then again for DJVN1. Each build must contain exactly one node
   per org type (its own factory's name) and exactly one edge per org level.

Run: cd Backend && python tests/test_mhm_b1_factory_filter.py
"""
import os
import secrets
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)
from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
import _fact_base as fb  # noqa: E402

fails = 0
total = 0


def check(name, cond, detail=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, detail)


ORG_TYPES = ["factory", "plant", "team", "group", "part", "line", "process",
             "work_station", "equipment"]
ORG_EDGES = [("factory", "plant"), ("plant", "team"), ("team", "group"),
             ("group", "part"), ("part", "line"), ("line", "process"),
             ("process", "work_station"), ("work_station", "equipment")]
NAME_OF = {"factory": "Factory", "plant": "Plant", "team": "Team",
           "group": "Group", "part": "Part", "line": "Line",
           "process": "Process", "work_station": "WorkStation",
           "equipment": "Equipment"}

# ------------------------------------------------------------------------------------------------- 1. SQL generation
canh = bc._kg_cay_canh_sql()
chunks = [c for c in canh.split("    UNION ALL\n") if c.strip()]
check("kg_cay_canh: one chunk per KG_TREE row", len(chunks) == len(bc.KG_TREE),
      (len(chunks), len(bc.KG_TREE)))
ok = len(chunks) == len(bc.KG_TREE)
for (c_t, _ct, _ci, _cp, _pf, p_t, _pt, _pi), chunk in zip(bc.KG_TREE, chunks):
    want = "WHERE c.%s = :'factory' AND p.%s = :'factory'" % (bc.KG_TREE_NHA_MAY[c_t],
                                                              bc.KG_TREE_NHA_MAY[p_t])
    if want not in chunk:
        ok = False
        print("SAI  kg_cay_canh edge %s>%s missing factory WHERE" % (p_t, c_t))
check("kg_cay_canh: every tree edge (org included) has a factory WHERE", ok)
for fac in ("FAC01", "DJVN1"):
    src = bc._kg_edge_src_sql(fac, ("chua", "phan_loai"))
    parts = [p for p in src.split(" UNION ALL ") if p.strip()]
    check("_kg_edge_src_sql %s: every tree edge has a factory filter" % fac,
          len(parts) == len(bc.KG_TREE) and all(("('%s', '%s')" % (fac, fac)) in p for p in parts),
          (len(parts), len(bc.KG_TREE)))
tmp_sql = tempfile.mkdtemp(prefix="sun_test_mhm_b1_")
try:
    shutil.copy(os.path.join(BACKEND, "app", "dw", "sql", "core_98_kg.sql"),
                  os.path.join(tmp_sql, "core_98_kg.sql"))
    node_sql = bc.load_sql(tmp_sql)
finally:
    shutil.rmtree(tmp_sql, ignore_errors=True)
node_part = node_sql.split("CREATE INDEX ON mes_core_new.kg_node")[0]
node_chunks = node_part.split("UNION ALL")
ok = True
for t in ORG_TYPES[:-1]:
    chunk = [c for c in node_chunks if ("SELECT '%s'" % t) in c]
    if not chunk or "i_factory_code = :'factory'" not in chunk[0]:
        ok = False
        print("SAI  core_98 org node %s missing factory WHERE" % t)
check("core_98: every handwritten org node has a factory WHERE", ok)

# ------------------------------------------------------------------------------------------------- 2. Real KG build
docker_bo_qua = False
if not fb.docker_ok():
    print("BO QUA phan docker: khong co docker / image sun-postgres")
    docker_bo_qua = True
else:
    env0 = {k: os.environ.get(k) for k in fb.ENV_KEYS}
    cname = "sun_test_" + secrets.token_hex(5)
    db = fb.DB
    try:
        if fb.start_db(cname, check):
            for fac in ("FAC01", "DJVN1"):
                fb.insert(db, "t_md_factory", fac, factory_id=1, i_name="Factory %s" % fac)
                fb.insert(db, "t_md_plant", fac, plant_id=1, factory_id=1,
                          i_code="P", i_name="Plant %s" % fac)
                fb.insert(db, "t_md_team", fac, team_id=1, plant_id=1,
                          i_code="T", i_name="Team %s" % fac)
                fb.insert(db, "t_md_group", fac, group_id=1, team_id=1,
                          i_code="G", i_name="Group %s" % fac)
                fb.insert(db, "t_md_part", fac, part_id=1, group_id=1,
                          i_code="PA", i_name="Part %s" % fac)
                fb.insert(db, "t_md_line", fac, line_id=1, part_id=1,
                          i_code="L", i_name="Line %s" % fac)
                fb.insert(db, "t_md_process", fac, process_id=1, line_id=1,
                          i_code="PR", name="Process %s" % fac)
                fb.insert(db, "t_md_work_station", fac, workstation_id=1, process_id=1,
                          i_code="W", i_name="WorkStation %s" % fac)
                fb.insert(db, "t_md_equipment_id", fac, i_equipment_id_id=1,
                          i_equipment_workstation_id=1, i_equipment_code_id=0,
                          i_code="E", i_name="Equipment %s" % fac)
            tmp_sql = tempfile.mkdtemp(prefix="sun_test_mhm_b1_")
            try:
                shutil.copy(os.path.join(BACKEND, "app", "dw", "sql", "core_98_kg.sql"),
                              os.path.join(tmp_sql, "core_98_kg.sql"))
                script = bc.load_sql(tmp_sql)
            finally:
                shutil.rmtree(tmp_sql, ignore_errors=True)
            for fac in ("FAC01", "DJVN1"):
                lr.psql("DROP SCHEMA IF EXISTS mes_core_new CASCADE", db)
                lr.psql("CREATE SCHEMA mes_core_new", db)
                lr.psql("CREATE TABLE mes_core_new.dim_equipment (equipment_id bigint, equipment_code text, equipment_name text, state text)", db)
                lr.psql("CREATE TABLE mes_core_new.dim_material (material_id bigint, material_code text, material_name text, state text)", db)
                lr.psql("CREATE TABLE mes_core_new.dim_partner (partner_id bigint, partner_code text, national_name text, state text)", db)
                lr.psql("CREATE TABLE mes_core_new.dim_defect_symptom (symptom_id bigint, symptom_code text, symptom_name text, state text)", db)
                lr.psql("CREATE TABLE mes_core_new.dim_loss_cause (loss_cause_id bigint, loss_cause text, state text)", db)
                lr.psql("CREATE TABLE mes_core_new.dim_bom (parent_material_id bigint, child_material_id bigint, top_material_id bigint, bom_id bigint, parent_code text, child_code text, level integer)", db)
                lr.psql("CREATE TABLE mes_core_new.fact_production_order (po_id bigint, po_no text, state text, line_id bigint, line_code text, model_material_id bigint, model_code text, plan_date date, actual_start timestamp, actual_end timestamp)", db)
                lr.psql("CREATE TABLE mes_core_new.fact_stock_move (kind text, move_type text, partner_id bigint, material_id bigint, date date, material_code text)", db)
                lr.psql("INSERT INTO mes_core_new.dim_equipment VALUES (1, 'E', 'Equipment %s', 'RUNNING')" % fac, db)
                r = subprocess.run(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", db,
                                    "-X", "-q", "-v", "ON_ERROR_STOP=1", "-v", "factory=" + fac, "-f", "-"],
                                   input=script, capture_output=True, text=True)
                check("core_98 build %s" % fac, r.returncode == 0, r.stderr.strip()[-300:])
                if r.returncode == 0:
                    nodes = lr.psql("SELECT node_type || '|' || node_id || '|' || coalesce(name, '') FROM mes_core_new.kg_node WHERE node_type IN (%s) ORDER BY node_type" % ", ".join("'%s'" % t for t in ORG_TYPES), db)
                    want_nodes = sorted("%s|1|%s %s" % (t, NAME_OF[t], fac) for t in ORG_TYPES)
                    check("KG %s: exactly one org node per type, own factory name" % fac,
                          sorted(nodes) == want_nodes, (sorted(nodes), want_nodes))
                    edges = lr.psql("SELECT src_type || '>' || dst_type || ':' || count(*) FROM mes_core_new.kg_edge WHERE rel = 'chua' AND src_type IN (%s) GROUP BY src_type, dst_type ORDER BY 1" % ", ".join("'%s'" % t for t in ORG_TYPES[:-1]), db)
                    want_edges = sorted("%s>%s:1" % e for e in ORG_EDGES)
                    check("KG %s: exactly one org edge per level" % fac,
                          sorted(edges) == want_edges, (sorted(edges), want_edges))
    finally:
        subprocess.run(["docker", "rm", "-f", "-v", cname], capture_output=True)
        for k, v in env0.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

# Result line must match the run_all score pattern (DAT/CO LOI/HONG — N loi).
# When the docker part was skipped, say so on the result line itself
# instead of a bare DAT: the skipped part did not pass, it did not run.
if docker_bo_qua and not fails:
    print("HONG — 0 loi (BO QUA phan docker, %d ca) — khong phai DAT day du" % total)
else:
    print("DAT — 0 loi (%d ca)" % total if not fails else "CO LOI — %d loi (%d ca)" % (fails, total))
sys.exit(1 if fails else 0)

