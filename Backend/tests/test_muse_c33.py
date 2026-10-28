# -*- coding: utf-8 -*-
'''MUSE-C33 - hai cho doc so qua chi_so.so. 0 mang / DB / Docker / Groq.'''
import io
import math
import os
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from app.adapters import dem_serial_service as D
from app.adapters import mes_api_adapter as maa
from app.planner import chi_so
fails = 0
def check(name, cond, got=None):
    global fails
    if not cond:
        fails += 1
        print('SAI ', name, '-> %r' % (got,))
def _so_cu(v):
    try:
        x = float(v)
    except (TypeError, ValueError, OverflowError):
        return None
    return x if math.isfinite(x) else None
SO_CASES = [(1, 1.0), ('1', 1.0), (2.0, 2.0), ('3', 3.0), ('1,0', 1.0), ('1,234', 1234.0), ('95,5', 95.5), ('95%', 95.0), (True, None), (False, None), (10 ** 400, None), (float('nan'), None), ('inf', None), (None, None), ('', None), ('abc', None), ([], None)]
for v, want in SO_CASES:
    check('_so(%r)' % (v,), D._so(v) == want, D._so(v))
    check('_so == chi_so.so (%r)' % (v,), D._so(v) == chi_so.so(v), D._so(v))
EN_VALUES = [0, 1, 2, 3, 7, 10, 100, -1, -100, 0.5, 1.5, 2.5, -0.25, -2.5, 0.0, 1.0, 2.0, '0', '1', '2', '3', '7', '100', '1.5', '1e3', '-0.25', '0.0', '1.0', '2.5', '1e-3']
check('EN >= 20 gia tri', len(EN_VALUES) >= 20, len(EN_VALUES))
for v in EN_VALUES:
    check('_so == ban cu (%r)' % (v,), D._so(v) == _so_cu(v), (D._so(v), _so_cu(v)))
def fake_adapter():
    return object.__new__(maa.ApiDataAdapter)
def row(v):
    return {'processDefect': {'defectQty': v}}
def rows(*vs):
    return [row(v) for v in vs]
def defect(plan, rs):
    try:
        return AD._defect_rows_all_zero(plan, rs)
    except Exception as e:
        return 'EXC:' + type(e).__name__
AD = fake_adapter()
PLAN = {}
check('defect []', defect(PLAN, []) is True, defect(PLAN, []))
# B57c-V2: PLAN={} declares no measure field, so all-zero-looking rows are NOT proven 0;
# at note level these cases get note (ii) (rate cannot be calculated), not the old empty/0 note.
for vs in ([0], ['0'], [0.0], ['0,0'], ['0%'], [0, '0', 0.0, '0,0'], [0, '0', 0.0, '0,0', '0%']):
    check('defect toan 0 %r' % (vs,), defect(PLAN, rows(*vs)) is False, defect(PLAN, rows(*vs)))
for vs in ([1], ['0.5'], ['1,5'], [-1], ['-0.5'], [-2], [0, 1], [0, -1]):
    check('defect khong toan 0 %r' % (vs,), defect(PLAN, rows(*vs)) is False, defect(PLAN, rows(*vs)))
for vs in ([True], [False], ['nan'], ['inf'], [10 ** 400], ['abc'], [''], [[]], [0, 'abc'], [0, True], ['0,0', 'nan']):
    check('defect khong chac %r' % (vs,), defect(PLAN, rows(*vs)) is False, defect(PLAN, rows(*vs)))
check('defect rows khong phai list', defect(PLAN, 'x') is False, defect(PLAN, 'x'))
check('defect hang khong phai dict', defect(PLAN, [123]) is False, defect(PLAN, [123]))
check('defect op == count', defect({'measure': {'op': 'count'}}, rows(0)) is False, defect({'measure': {'op': 'count'}}, rows(0)))
check('defect one_if_missing + thieu qty', defect({'measure': {'assume_one_if_missing': True}}, [{'processDefect': {}}]) is False, defect({'measure': {'assume_one_if_missing': True}}, [{'processDefect': {}}]))
if fails:
    print('KHONG DAT - %d loi' % fails)
    sys.exit(1)
print('DAT - 0 loi')
