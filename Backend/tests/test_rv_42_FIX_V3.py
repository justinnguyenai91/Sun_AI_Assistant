# -*- coding: utf-8 -*-
"""MUSE-R-42-FIX-V3 reviewer tests for the MUSE-42-FIX round 3 submission.

Expectations come from the assignment and the S2 round 3 feedback, not
from product code: an old A must be reported as regenerate before any B
check, a single missing column must stay a specific mismatch, the
workforce table in A must match the DDL fixture (29 columns), the new
tree node types must be exactly the generated ones, and the B40c/B40c2
tester filters and the B40c2 probe must compare only what the old
build already had.

Run: python tests/test_rv_42_FIX.py (from Backend). No docker, no
backup, no git history needed. Tester modules are imported one per
subprocess because each one rewrites stdout on import.
"""
import copy
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)

from app.dw import build_core as bc  # noqa: E402
from app.dw import mo_hinh_mien as mhm  # noqa: E402

fails = 0
total = 0


def check(name, cond, detail=""):
    global fails, total
    total += 1
    print(("PASS  " if cond else "FAIL  ") + name + ((" | " + str(detail)[:200]) if (detail and not cond) else ""))
    if not cond:
        fails += 1


def nap_error(a):
    fd, path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    json.dump(a, open(path, "w", encoding="utf-8"))
    try:
        mhm.nap_b(duong_a=path)
        return None
    except Exception as exc:  # noqa: BLE001 - reviewer reports any error text
        return str(exc)
    finally:
        os.unlink(path)


A = json.load(open(os.path.join(BACKEND, "app/config/luoc_do_mes.json"), encoding="utf-8"))

# ---- 1. nap_b: old A before any B check, single miss stays specific ----
err = nap_error(A)
check("nap_b current repo A loads", err is None, err)


def old_a(version, strip):
    a = copy.deepcopy(A)
    if version is None:
        a.pop("phien_ban", None)
    else:
        a["phien_ban"] = version
    if strip:
        for d in a["nha_may"].values():
            for v in d["loai_cap"].values():
                v.pop("cot", None)
            for c in d["canh"]:
                c.pop("cot_nha_may", None)
    return a


for label, a in [("version 1 without columns", old_a(1, True)),
                 ("version 1 with columns", old_a(1, False)),
                 ("version 2 without columns", old_a(2, True)),
                 ("no version without columns", old_a(None, True))]:
    err = nap_error(a)
    # BAI 56 REST (deliberate): the old-A message is short English ("regenerate"), no longer "sinh lai"
    check("nap_b old A %s reports regenerate before B checks" % label,
          err is not None and "regenerate" in err and "quet_luoc_do" in err, (err or "")[:200])

a = copy.deepcopy(A)
a["nha_may"]["TMS"]["loai_cap"]["t_md_process"].pop("cot", None)
err = nap_error(a)
check("nap_b single missing column is specific, not old A",
      err is not None and "sinh lai" not in err and "process" in err, (err or "")[:200])

a = copy.deepcopy(A)
for v in a["nha_may"]["TMS"]["loai_cap"].values():
    v.pop("cot", None)
err = nap_error(a)
check("nap_b one factory missing columns is specific, not old A",
      err is not None and "sinh lai" not in err, (err or "")[:200])

# ---- 2. workforce columns: A matches the DDL fixture ----
lines = open(os.path.join(HERE, "fixtures/raw_dim_schema.sql"), encoding="utf-8").read().splitlines()
start = next(i for i, line in enumerate(lines) if line.startswith("CREATE TABLE public.t_md_daily_workforce_info"))
ddl_cols = []
for line in lines[start + 1:]:
    stripped = line.strip()
    if stripped == ");":
        break
    if stripped and stripped[0].isalpha() and not stripped.startswith(("CONSTRAINT", "PRIMARY", "UNIQUE", "FOREIGN", "CHECK")):
        ddl_cols.append(stripped.split()[0].rstrip(","))
check("workforce DDL fixture has 29 columns", len(ddl_cols) == 29, ddl_cols)
NEW_COLS = {"i_work_form_id", "i_work_form_factory_code", "i_work_from", "i_work_to", "i_workfrom", "i_workto"}
check("workforce DDL fixture includes the six new MES columns", NEW_COLS <= set(ddl_cols), sorted(set(ddl_cols)))
for fac in ("TMS", "DJVN"):
    a_cols = A["nha_may"][fac]["loai_cap"]["t_md_daily_workforce_info"]["cot"]
    check("workforce columns in A match DDL fixture for %s" % fac, sorted(a_cols) == sorted(ddl_cols), sorted(set(a_cols) ^ set(ddl_cols)))
    edges = [c for c in A["nha_may"][fac]["canh"] if c["con"] == "t_md_daily_workforce_info" and c["cha"] == "t_md_work_form"]
    check("workforce to work_form edge present in A for %s" % fac, len(edges) == 1 and edges[0].get("nguon") == "ten", edges)

# ---- 3. tree types: new types are exactly the generated ones ----
NEW_TYPES = {x[0] for x in bc.KG_NODE_SINH}
check("generated new tree node types", NEW_TYPES == {"stock", "zone", "bin", "work_form", "shift_info", "equipment_group", "equipment_class", "material_group"}, sorted(NEW_TYPES))
check("tree rels are only chua and phan_loai", set(bc.KG_TREE_RELS.values()) == {"chua", "phan_loai"}, sorted(set(bc.KG_TREE_RELS.values())))
OLD_TREE_TYPES = {"factory", "plant", "team", "group", "part", "line", "process", "work_station", "equipment"}
check("new tree node types do not overlap the old org tree types", not (NEW_TYPES & OLD_TREE_TYPES), sorted(NEW_TYPES & OLD_TREE_TYPES))
new_pairs = {(p, c) for (p, c) in bc.KG_TREE_RELS if p in NEW_TYPES or c in NEW_TYPES}
check("new tree pairs are six", len(new_pairs) == 6, sorted(new_pairs))

# ---- 4. tester filters and probe, one tester per subprocess ----
HELPER = ("import json, os, sys\nsys.path.insert(0, sys.argv[1])\nsys.path.insert(0, os.path.join(sys.argv[1], 'tests'))\nimport importlib\nmod = importlib.import_module(sys.argv[2])\nfrom app.dw import build_core as bc\nout = {'tree_types': sorted(mod._TREE_NODE_TYPES), 'filter': mod._node_filter({'factory', 'plant', 'equipment', 'material'}), 'triple': mod._triple_clause({('factory', 'chua', 'plant'), ('line', 'may_bao_tri', 'equipment')})}\nif hasattr(mod, 'probe'):\n    rc, stdout, _err = mod.probe(sys.argv[1])\n    out['probe_rc'] = rc\n    out['probe'] = json.loads(stdout) if rc == 0 else None\n    out['pm_edge_direct'] = {f: bc._kg_edge_src_sql(f, ('may_bao_tri',), as_of='2026-12-31') for f in ('FAC01', 'DJVN1')}\n    out['pm_keys_direct'] = {f: bc._pm_keys_sql(f, '2026-12-31') for f in ('FAC01', 'DJVN1')}\njson.dump(out, open(sys.argv[3], 'w', encoding='utf-8'))\n")


def tester_values(module):
    tmp = tempfile.mkdtemp(prefix="rv42_")
    script = os.path.join(tmp, "helper.py")
    out = os.path.join(tmp, "out.json")
    with open(script, "w", encoding="utf-8") as f:
        f.write(HELPER)
    r = subprocess.run([sys.executable, script, BACKEND, module, out], capture_output=True, text=True, timeout=300)
    return json.load(open(out, encoding="utf-8")) if r.returncode == 0 and os.path.exists(out) else None


for module in ("test_build_core_kg_b40c_tester", "test_build_core_kg_b40c2_tester"):
    vals = tester_values(module)
    check("tester %s helper runs" % module, vals is not None, module)
    if vals is None:
        continue
    check("tester %s node filter includes every old type" % module, all(("'%s'" % t) in vals["filter"] for t in ("factory", "plant", "equipment", "material")), vals["filter"])
    check("tester %s node filter excludes every new type" % module, all(("'%s'" % t) not in vals["filter"] for t in NEW_TYPES), vals["filter"])
    check("tester %s triple clause excludes new triples" % module, "'stock', 'chua', 'zone'" not in vals["triple"] and "'factory', 'chua', 'plant'" in vals["triple"], vals["triple"])
    check("tester %s tree types include every new type" % module, NEW_TYPES <= set(vals["tree_types"]), sorted(set(vals["tree_types"])))

vals = tester_values("test_build_core_kg_b40c2_tester")
if vals is not None and vals.get("probe") is not None:
    probe = vals["probe"]
    check("probe runs on the current build", vals["probe_rc"] == 0, vals["probe_rc"])
    check("probe covers both factories", set(probe) == {"FAC01", "DJVN1"}, sorted(probe))
    expected_rels = sorted({r for _s, r, _d in bc.KG_RELS} - {"khieu_nai", "ncc_dat_mua", "po_quet_tram", "phan_loai"})
    check("probe other rels exclude only the new/excluded rels", all(sorted(probe[f]["other"]) == expected_rels for f in ("FAC01", "DJVN1")), sorted(probe["FAC01"]["other"]))
    check("probe pm_edge matches the direct generator byte for byte", all(probe[f]["pm_edge"] == vals["pm_edge_direct"][f] for f in ("FAC01", "DJVN1")), "")
    check("probe pm_keys matches the direct generator byte for byte", all(probe[f]["pm_keys"] == vals["pm_keys_direct"][f] for f in ("FAC01", "DJVN1")), "")
    check("probe tree pairs match KG tree rels", all({tuple(x) for x in probe[f]["tree"]} == set(bc.KG_TREE_RELS) for f in ("FAC01", "DJVN1")), "")

print("%d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi" if fails == 0 else "CO LOI — %d loi" % fails)
sys.exit(1 if fails else 0)
