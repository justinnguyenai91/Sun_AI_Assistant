# -*- coding: utf-8 -*-
"""MUSE-R-42-FIX-V2 reviewer tests for the MUSE-42-FIX submission.

Expectations come from the assignment (de-bai-42-FIX and the S2
feedback list), not from product code:
  1. The new phan_loai node types are exactly the generated types on a
     phan_loai tree pair; old types equipment and material stay compared.
  2. Both B40c/B40c2 tester modules carry that same runtime filter, and
     the B40c2 probe excludes phan_loai from its rel list.
  3. A filtered comparison is unchanged when only new nodes are added,
     and still breaks when an old node changes.
  4. Schema A and the DDL fixture agree on the workforce table: 29
     columns in both factories, including the six new MES columns, and
     the new workforce to work_form edge is present in A.
  5. Loading B with the new A still succeeds and the KG tree is intact.
  6. The workforce ETL and the KG edge / PM key SQL generators do not
     touch the workforce table, so the remaining B40c2 R probe diff
     cannot be explained by 4.2 workforce work.

Run: python tests/test_rv_42_FIX.py (from Backend). No docker, no
backup, no git history needed. Tester modules are imported one per
subprocess because each one rewraps stdout on import.
"""
import hashlib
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


def check(name, cond, detail=''):
    global fails, total
    total += 1
    print(('DAT  ' if cond else 'SAI  ') + name + ((' | ' + str(detail)[:200]) if (detail and not cond) else ''))
    if not cond:
        fails += 1


EXPECTED_NEW_TYPES = {'equipment_class', 'equipment_group', 'material_group'}
EXPECTED_PAIRS = {('equipment_group', 'equipment_class'), ('equipment_class', 'equipment'), ('material_group', 'material')}
NEW_COLUMNS = {'i_work_form_factory_code', 'i_work_form_id', 'i_work_from', 'i_work_to', 'i_workfrom', 'i_workto'}

# ---- 1. derived new node types, from build_core data structures ----
derived = {t for (p, c), r in bc.KG_TREE_RELS.items() if r == 'phan_loai' for t in (p, c)} & {x[0] for x in bc.KG_NODE_SINH}
pairs = {(p, c) for (p, c), r in bc.KG_TREE_RELS.items() if r == 'phan_loai'}
check('derived new phan_loai node types', derived == EXPECTED_NEW_TYPES, sorted(derived))
check('old node types equipment/material not filtered', 'equipment' not in derived and 'material' not in derived, sorted(derived))
check('phan_loai tree pairs', pairs == EXPECTED_PAIRS, sorted(pairs))
check('tree rels are only chua and phan_loai', sorted(set(bc.KG_TREE_RELS.values())) == ['chua', 'phan_loai'], sorted(set(bc.KG_TREE_RELS.values())))
check('KG tree rows', len(bc.KG_TREE) == 14, len(bc.KG_TREE))

# ---- 2. runtime filter carried by each tester module ----
HELPER = "import json, os, sys\nsys.path.insert(0, sys.argv[1])\nsys.path.insert(0, os.path.join(sys.argv[1], 'tests'))\nimport importlib\nmod = importlib.import_module(sys.argv[2])\nout = {'types': sorted(mod._NEW_TREE_NODE_TYPES), 'filter': mod._NEW_NODE_FILTER}\nprobe = getattr(mod, '_PROBE', '')\nout['probe_has_phan_loai'] = 'phan_loai' in probe\njson.dump(out, open(sys.argv[3], 'w', encoding='utf-8'))\n"


def tester_values(module):
    tmp = tempfile.mkdtemp(prefix='rv42_')
    script = os.path.join(tmp, 'helper.py')
    out = os.path.join(tmp, 'out.json')
    with open(script, 'w', encoding='utf-8') as f:
        f.write(HELPER)
    r = subprocess.run([sys.executable, script, BACKEND, module, out], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if r.returncode != 0 or not os.path.exists(out):
        return None, r.stderr[-300:]
    with open(out, encoding='utf-8') as f:
        return json.load(f), ''


def filter_types(filter_text):
    parts = filter_text.split(chr(39))
    return {parts[i] for i in range(1, len(parts), 2)}


for module in ('test_build_core_kg_b40c_tester', 'test_build_core_kg_b40c2_tester'):
    vals, err = tester_values(module)
    check(module + ' imports and exposes a filter', vals is not None, err)
    if vals is not None:
        check(module + ' runtime types equal derived types', set(vals['types']) == EXPECTED_NEW_TYPES, vals['types'])
        check(module + ' filter names exactly the new types', filter_types(vals['filter']) == EXPECTED_NEW_TYPES, vals['filter'])
        check(module + ' filter keeps old types', 'equipment' not in filter_types(vals['filter']) and 'material' not in filter_types(vals['filter']), vals['filter'])
    if module.endswith('b40c2_tester') and vals is not None:
        check('b40c2 probe excludes phan_loai', vals['probe_has_phan_loai'], vals['probe_has_phan_loai'])

# ---- 3. filtered comparison semantics, on synthetic kg_node rows ----


def filtered_md5(rows):
    kept = sorted(r for r in rows if r[0] not in EXPECTED_NEW_TYPES)
    return hashlib.md5('\n'.join('|'.join(str(x) for x in r) for r in kept).encode('utf-8')).hexdigest()


OLD_ROWS = [('equipment', 30, 'EQ30'), ('material', 40, 'MAT40'), ('partner', 60, 'P60')]
NEW_ROWS = OLD_ROWS + [('equipment_class', 1, 'CLS1'), ('equipment_group', 2, 'GRP2'), ('material_group', 3, 'MGRP3')]
check('filtered md5 unchanged when only new nodes are added', filtered_md5(OLD_ROWS) == filtered_md5(NEW_ROWS), '')
check('filtered md5 breaks when an old node changes', filtered_md5(OLD_ROWS) != filtered_md5([('equipment', 31, 'EQ30'), ('material', 40, 'MAT40'), ('partner', 60, 'P60')]), '')
check('filtered md5 breaks when an old node is deleted', filtered_md5(OLD_ROWS) != filtered_md5([('equipment', 30, 'EQ30'), ('partner', 60, 'P60')]), '')


# ---- 4. schema A versus the DDL fixture, workforce table ----


def fixture_columns():
    text = open(os.path.join(HERE, 'fixtures', 'raw_dim_schema.sql'), encoding='utf-8').read()
    start = text.index('CREATE TABLE public.t_md_daily_workforce_info (')
    block = text[start:text.index(');', start)]
    cols = []
    for line in block.splitlines()[1:]:
        line = line.strip().rstrip(',')
        if line and line.split()[0] not in ('CONSTRAINT', 'PRIMARY', 'UNIQUE', 'CHECK', 'FOREIGN'):
            cols.append(line.split()[0])
    return cols


with open(os.path.join(BACKEND, 'app', 'config', 'luoc_do_mes.json'), encoding='utf-8') as f:
    schema_a = json.load(f)
fixture_cols = fixture_columns()
for factory in ('TMS', 'DJVN'):
    a_cols = schema_a['nha_may'][factory]['loai_cap']['t_md_daily_workforce_info']['cot']
    check(factory + ' workforce A columns equal fixture columns', set(a_cols) == set(fixture_cols), (len(a_cols), len(fixture_cols)))
    check(factory + ' workforce has 29 columns', len(a_cols) == 29 and len(fixture_cols) == 29, (len(a_cols), len(fixture_cols)))
    check(factory + ' workforce has the six new columns', NEW_COLUMNS <= set(a_cols), sorted(set(a_cols) & NEW_COLUMNS))
    edges = {(e['cha'], e['con'], tuple(e['cot']), e['nguon']) for e in schema_a['nha_may'][factory]['canh']}
    check(factory + ' workforce to work_form edge in A', ('t_md_work_form', 't_md_daily_workforce_info', ('i_work_form_id',), 'ten') in edges, '')

# ---- 5. B loads with the new A, and workforce SQL generators ----
try:
    mhm.nap_b()
    nap_ok, nap_err = True, ''
except Exception as e:  # noqa: BLE001
    nap_ok, nap_err = False, str(e)[:200]
check('nap_b with new A succeeds', nap_ok, nap_err)

rels = tuple(r for _, r, _ in bc.KG_RELS if r != 'phan_loai')
edge_sql = bc._kg_edge_src_sql('FAC01', rels, as_of='2026-12-31')
check('kg edge SQL for non-phan_loai rels has no workforce table', 'daily_workforce' not in edge_sql, '')
pm_sql = bc._pm_keys_sql('FAC01', '2026-12-31')
check('pm keys SQL has no workforce table', 'daily_workforce' not in str(pm_sql), '')
maint = bc._kg_claim_maint_src_sql('FAC01', '2026-12-31')
check('claim maint SQL has no workforce table', 'daily_workforce' not in str(maint), '')
core97 = open(os.path.join(BACKEND, 'app', 'dw', 'sql', 'core_97_workforce.sql'), encoding='utf-8').read()
check('core_97 creates no kg_edge', 'kg_edge' not in core97, '')
check('core_97 reads no work_form column', 'work_form' not in core97, '')

print('%d/%d ca dung' % (total - fails, total))
print('DAT — 0 loi' if not fails else 'CO LOI — %d loi' % fails)
sys.exit(1 if fails else 0)

