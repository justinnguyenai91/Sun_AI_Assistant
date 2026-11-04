# -*- coding: utf-8 -*-
"""Reviewer probes for MUSE-35-G1 (M1 cross-review). Boundary probes outside
the acceptance suite, run against the reviewed code. Expected tool names come
from tools.yaml and metric entities from ontology.yaml, the sources the
acceptance suite cites. Run from Backend: ../.venv/bin/python tests/test_rv_35_G1.py
"""
import copy, io, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, '..')))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
os.environ.update({'TOOL_SCHEMA_ENABLED': 'true', 'REDIS_ENABLED': 'false', 'DATABASE_ENABLED': 'false'})
import logging
logging.disable(logging.CRITICAL)
fails = total = 0
def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print('SAI ', name, '' if got is None else '-> %r' % (str(got)[:300],))
try:
    from app.planner import tool_selector as _ts
    from app.planner.domain_registry import get_registry
    ONTOLOGY = copy.deepcopy(get_registry()._doc)
    TOOLS = [dict(t) for t in _ts.tools()]
except Exception as e:
    ONTOLOGY, TOOLS = {}, []
    print('SAI setup -> %r' % (e,))
try:
    from app.planner.multi_metric import plan_metrics
except Exception as e:
    plan_metrics = None
    print('SAI import plan_metrics -> %r' % (e,))
def period():
    return {'kieu': 'ky_lich', 'nguyen_van': 'hom nay', 'don_vi': 'ngay', 'vi_tri': 'nay'}
def frame(keys, unknown=(), thoi_gian='default'):
    f = {'kind': 'data', 'chi_so': list(keys)}
    chua = [{'nguyen_van': t, 'loai': 'chi_so'} for t in unknown]
    if chua:
        f['chua_hieu'] = chua
    if thoi_gian == 'default':
        f['thoi_gian'] = period()
    elif thoi_gian is not None:
        f['thoi_gian'] = thoi_gian
    return f
def runs_of(res):
    return [(r.get('metric'), r.get('tool')) for r in (res or {}).get('runs') or []]
def onto_limit(n):
    o = copy.deepcopy(ONTOLOGY)
    o.setdefault('khung', {})['max_metrics_per_question'] = n
    return o
if plan_metrics is not None:
    r = plan_metrics(frame(['good_qty', 'yield_rate', 'defect_ppm']), ONTOLOGY, TOOLS)
    check('new-keys order and tools', runs_of(r) == [('good_qty', 'san_luong'), ('yield_rate', 'san_luong'), ('defect_ppm', 'loi')], r)
    check('new-keys args carry period', all(x.get('args') == {'thoi_gian': period()} for x in r['runs']), r)
    r = plan_metrics(frame(['scrap_qty', 'takt_time']), ONTOLOGY, TOOLS)
    check('new-keys scrap and takt', runs_of(r) == [('scrap_qty', 'loi'), ('takt_time', 'san_luong')], r)
    r = plan_metrics(frame(['good_qty'], unknown=['nhiet do']), ONTOLOGY, TOOLS)
    check('new-key plus unknown text', runs_of(r) == [('good_qty', 'san_luong')] and r['unsupported'] == [{'name': 'nhiet do', 'reason': 'not_recognized'}], r)
    r = plan_metrics(frame(['good_qty', 'yield_rate', 'defect_ppm', 'takt_time']), onto_limit(3), TOOLS)
    check('limit 4 new keys clarifies', r['clarify'] == 'too_many_metrics' and r['runs'] == [] and r['unsupported'] == [], r)
    r = plan_metrics(frame(['good_qty', 'good_qty', 'yield_rate', 'variance_qty']), onto_limit(3), TOOLS)
    check('duplicate new keys deduped before limit', len(r['runs']) == 3 and r['clarify'] is None, r)
    tools_no_oee = [t for t in TOOLS if t.get('name') != 'oee']
    r = plan_metrics(frame(['defect_count', 'oee', 'actual_production_qty', 'loss_minutes']), onto_limit(3), tools_no_oee)
    check('no_tool key does not count toward limit', r['clarify'] is None and len(r['runs']) == 3 and r['unsupported'] == [{'name': 'oee', 'reason': 'no_tool'}], r)
    for i, pv in enumerate([None, {}, {'thoi_gian': None}, {'thoi_gian': {'kieu': 'khong_co'}}, {'thoi_gian': {'kieu': ''}}, {'thoi_gian': 'hom nay'}, 'not-a-dict']):
        r = plan_metrics(frame(['loss_minutes'], thoi_gian=None), ONTOLOGY, TOOLS, prior_frame=pv)
        check('broken prior period %d clarifies no_period' % i, r['clarify'] == 'no_period' and r['runs'] == [] and r['unsupported'] == [], r)
    r = plan_metrics(frame(['defect_count', 'oee']), ONTOLOGY, [])
    check('empty tools list', r['runs'] == [] and r['unsupported'] == [{'name': 'defect_count', 'reason': 'no_tool'}, {'name': 'oee', 'reason': 'no_tool'}] and r['clarify'] is None, r)
    r = plan_metrics(frame(['defect_count'], thoi_gian=None), ONTOLOGY, [])
    check('empty tools plus no period clarifies', r['clarify'] == 'no_period', r)
    r = plan_metrics(frame(['oee'], unknown=['oee']), ONTOLOGY, TOOLS)
    check('unknown text spelled like a key stays free text', runs_of(r) == [('oee', 'oee')] and r['unsupported'] == [{'name': 'oee', 'reason': 'not_recognized'}], r)
    from app.planner.query_builder import QueryBuilder as _QB
    _runnable = {str(t.get('entity')) for t in _QB()._mau() if isinstance(t, dict) and t.get('entity')}
    r = plan_metrics(frame(['so_serial', 'so_luot_quet']), ONTOLOGY, TOOLS, runnable_entities=_runnable)
    check('chi_so_them keys are ask_separately (G4: dem_serial has no template)', r['runs'] == [] and r['unsupported'] == [{'name': 'so_serial', 'reason': 'ask_separately'}, {'name': 'so_luot_quet', 'reason': 'ask_separately'}], r)
    for name, onto in [('no khung', {'metrics': {}}), ('no metrics', {'khung': {'max_metrics_per_question': 3}}), ('no limit', {'khung': {}, 'metrics': {}}), ('bool limit', {'khung': {'max_metrics_per_question': True}, 'metrics': {}})]:
        try:
            plan_metrics(frame(['defect_count']), onto, TOOLS)
            check('config error ' + name, False, 'no error raised')
        except ValueError:
            check('config error ' + name, True)
print('%s - %d loi / %d ca' % ('DAT' if fails == 0 else 'HONG', fails, total))
sys.exit(1 if fails else 0)
