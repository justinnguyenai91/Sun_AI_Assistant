# -*- coding: utf-8 -*-
'''Review probes for MUSE-BAI58-V3, round 2 (M2, cham cheo).

These are the T3 probes of this review: duplicate-key / syntax-error YAML
fed to config loaders that the reviewed patch itself does not list in its
own tests, using hand-written documents (no product table or regex copied).
Expectations come from the task statement only, policy (a): a syntax error
or a duplicate key in config YAML raises YamlChatLoi, never a silent
fallback; valid YAML keeps working.

On the reviewed (patched) tree this file is green. On the pre-patch tree
(goc) the duplicate-key cases are red, because the old loaders used
plain yaml.safe_load and kept the last value. NOTE on the file name:
the review brief allows only this file name to be added. The patched tree
already contains a file of the same name (the S2 round-1 review test,
copied verbatim by M1). When merging into the patched tree, keep both:
rename this file, for example to test_rv_BAI58_V3_v2.py, instead of
overwriting the S2 test.

Run on the reviewed tree: python tests/test_rv_BAI58_V3_v2.py
'''
import io
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

from app.yaml_chat import YamlChatLoi
from app.planner.domain_registry import _read_yaml as registry_read_yaml
from app.semantic.loader import SemanticConfigLoader
from app.adapters.tra_kho_llm import nap_schema
from app.ai import nhan_dinh as nhan_dinh_mod
from app.ai import phep_tinh as phep_tinh_mod
from app.planner.query_builder import QueryBuilder
import app.adapters.mes_catalog as mes_catalog_mod

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print('SAI ', name, '' if got is None else '-> %r' % (got,))


def _write(body, name='x.yaml'):
    d = tempfile.mkdtemp()
    p = os.path.join(d, name)
    with open(p, 'w', encoding='utf-8') as f:
        f.write(body)
    return p


def _raised(fn):
    try:
        fn()
    except YamlChatLoi as e:
        return e
    except Exception as e:
        return ('other', type(e).__name__, str(e)[:120])
    return None


DUP = 'a: 1\na: 2\n'
BROKEN = 'a: [1,\n  : : :\n'

check('1 registry duplicate key', isinstance(_raised(lambda: registry_read_yaml(Path(_write(DUP)))), YamlChatLoi))


def _semantic_dup():
    d = tempfile.mkdtemp()
    with open(os.path.join(d, 'metrics.yaml'), 'w', encoding='utf-8') as f:
        f.write('metrics:\n  m: 1\n  m: 2\n')
    with open(os.path.join(d, 'rules.yaml'), 'w', encoding='utf-8') as f:
        f.write('rules: []\n')
    return SemanticConfigLoader(Path(d)).load()


check('2 semantic loader duplicate key in metrics', isinstance(_raised(_semantic_dup), YamlChatLoi))
check('3 tra_kho schema duplicate bang key', isinstance(_raised(lambda: nap_schema(_write('bang:\n  t1:\n    cot: [c1]\n  t1:\n    cot: [c2]\n'))), YamlChatLoi))

_orig_config_path = mes_catalog_mod._config_path
mes_catalog_mod._config_path = lambda: _write('mes_catalog:\n  a:\n    path: /x\n  a:\n    path: /y\n')
try:
    check('4 mes_catalog duplicate key', isinstance(_raised(mes_catalog_mod._load_endpoints), YamlChatLoi))
finally:
    mes_catalog_mod._config_path = _orig_config_path

check('5 nhan_dinh duplicate nguong key', isinstance(_raised(lambda: nhan_dinh_mod.nap_nguong(_write('nguong:\n  x:\n    min: 1\n  x:\n    min: 2\n'))), YamlChatLoi))
check('6 phep_tinh duplicate key', isinstance(_raised(lambda: phep_tinh_mod._nap_phu(_write('tu_khoa:\n  - loai: a\n  tu_khoa:\n  - loai: a\n'))), YamlChatLoi))

_orig_templates = QueryBuilder._templates
QueryBuilder._templates = None
try:
    check('7 query_builder duplicate templates key', isinstance(_raised(lambda: QueryBuilder(_write('templates:\n  - a: 1\ntemplates:\n  - a: 2\n'))), YamlChatLoi))
finally:
    QueryBuilder._templates = _orig_templates

check('8 registry syntax error', isinstance(_raised(lambda: registry_read_yaml(Path(_write(BROKEN)))), YamlChatLoi))
check('9 nhan_dinh syntax error', isinstance(_raised(lambda: nhan_dinh_mod.nap_nguong(_write(BROKEN))), YamlChatLoi))
check('10 registry valid YAML still loads', registry_read_yaml(Path(_write('a: 1\n'))) == {'a': 1})
check('11 nhan_dinh valid YAML still loads', nhan_dinh_mod.nap_nguong(_write('nguong:\n  x:\n    min: 1\n')) == {'x': {'min': 1}})

print('%s — %d loi / %d ca' % ('DAT' if not fails else 'CO LOI', fails, total))
sys.exit(1 if fails else 0)
