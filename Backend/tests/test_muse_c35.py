# -*- coding: utf-8 -*-
'''MUSE-C35 - OEE MES API: lich va ke hoach thieu khong thanh 0. 0 mang / DB / Docker / Groq.'''
import asyncio
import io
import os
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from app.adapters import auth_plan, data_notes
from app.adapters.oee_service import OeeService, SCAN_PATH, _Rows
from app.planner import chi_so
fails = 0
def check(name, cond, got=None):
    global fails
    if not cond:
        fails += 1
        print('SAI ', name, '-> %r' % (got,))
def cal_seg(proc, line, day, wt):
    return {'workCalendarSummaryItem': [{'process': {'code': proc, 'line': {'code': line}}, 'workDate': day, 'shift': {'name': 'SHIFT 1'}, 'workTime': wt}]}
def po_row(no, line, day, plan, tact=60):
    return {'prodOrderNo': no, 'line': {'code': line}, 'planDate': day, 'planQty': plan, 'tactTime': tact}
def scan_row(no, line, day, qty, tact=60):
    return {'prodOrderNo': no, 'lineCode': line, 'actualDate': day, 'serialQty': qty, 'tactTime': tact, 'planDate': day, 'productionTime': '2026-09-02T03:00:00Z', 'finalYn': 'Y', 'reflect': 'Y', 'process': 'FINAL INSPECTION'}
def make(data_dict):
    svc = OeeService()
    async def fake(factory, path, params, token=None):
        return _Rows(data_dict.get(path, []))
    svc._fetch_all = fake
    return svc
def load_safe(data_dict):
    svc = make(data_dict)
    try:
        data_notes.begin()
        out = asyncio.run(svc._load('FAC01', '2026-09-02', '2026-09-02'))
        return out, data_notes.snapshot(), None
    except Exception as e:
        try:
            snap = data_notes.snapshot()
        except Exception:
            snap = {'notes': []}
        return None, snap, type(e).__name__
def exec_safe(data_dict):
    svc = make(data_dict)
    try:
        data_notes.begin()
        # gop-2610-fix: tu B111/BAI 54 moi luot goi service phai khai nguoi hoi (MES o day la gia, token gia)
        with auth_plan.nguoi_hoi({'mes_token': 'tok-c35-gia'}):
            rows = asyncio.run(svc.execute({'filters': {'factoryCode': 'FAC01', 'from': '2026-09-02', 'to': '2026-09-02'}, 'group_by': ['line', 'date'], 'fixed_params': {'view': 'oee'}}))
        return rows, data_notes.snapshot(), None
    except Exception as e:
        return None, {'notes': []}, type(e).__name__
def notes_vi(snap):
    try:
        return [vi for vi, en in snap.get('notes', [])]
    except Exception:
        return []
def has_note(snap, sub):
    return any(sub in vi for vi in notes_vi(snap))
def cal_cu(segs):
    return sum(float(w or 0) for w in segs)
def plan_cu(plans):
    return sum(float(p or 0) for p in plans)
KEY = ('P1', '2026-09-02', 'SHIFT 1')
DAY = '2026-09-02'
CAL_CASES = [([480, '60'], 540.0, (0, 2), False), ([480, None], 480.0, (1, 2), True), ([None, ''], None, (2, 2), True), ([480, 'abc'], 480.0, (1, 2), True), (['1,5', True], 1.5, (1, 2), True), ([0], 0.0, (0, 1), False), ([480, -60], 420.0, (0, 2), False)]
for segs, want, want_thieu, want_note in CAL_CASES:
    data_dict = {'/work-calendar/search': [cal_seg('P1', 'L1', DAY, w) for w in segs]}
    out, snap, exc = load_safe(data_dict)
    check('lich %r khong crash' % (segs,), exc is None, exc)
    if out is not None:
        got = out['cal_proc'].get(KEY) if KEY in out['cal_proc'] else None
        check('lich %r cal_proc' % (segs,), (KEY in out['cal_proc']) == (want is not None) and got == want, (KEY in out['cal_proc'], got))
        check('lich %r cal_thieu' % (segs,), out.get('cal_thieu') == want_thieu, out.get('cal_thieu'))
        check('lich %r proc_line giu' % (segs,), out['proc_line'].get('P1') == 'L1', out['proc_line'])
        check('lich %r ghi chu' % (segs,), has_note(snap, 'đoạn lịch') == want_note, notes_vi(snap))
        if want_note:
            check('lich %r ghi chu N/M' % (segs,), has_note(snap, '%d/%d' % want_thieu), notes_vi(snap))
out, snap, exc = load_safe({'/work-calendar/search': [cal_seg(None, 'L1', DAY, 480)]})
check('lich khong co process.code -> khong dem', exc is None and out is not None and out.get('cal_thieu') == (0, 0) and KEY not in out['cal_proc'] and not has_note(snap, 'đoạn lịch'), (exc, out.get('cal_thieu') if out else None))
PO_CASES = [([100, '200'], [100.0, 200.0], (0, 2), False), ([100, None], [100.0, None], (1, 2), True), ([None], [None], (1, 1), True), ([0], [0.0], (0, 1), False), (['1,5', True], [1.5, None], (1, 2), True)]
for plans, want_plans, want_thieu, want_note in PO_CASES:
    data_dict = {'/productionOrder/search': [po_row('PO%d' % i, 'L1', DAY, p) for i, p in enumerate(plans)]}
    out, snap, exc = load_safe(data_dict)
    check('ke hoach %r khong crash' % (plans,), exc is None, exc)
    if out is not None:
        check('ke hoach %r po_rows' % (plans,), [r['plan'] for r in out['po']] == want_plans, [r['plan'] for r in out['po']])
        check('ke hoach %r po_thieu' % (plans,), out.get('po_thieu') == want_thieu, out.get('po_thieu'))
        check('ke hoach %r ghi chu' % (plans,), has_note(snap, 'lệnh sản xuất') == want_note, notes_vi(snap))
        if want_note:
            check('ke hoach %r ghi chu N/M' % (plans,), has_note(snap, '%d/%d' % want_thieu), notes_vi(snap))
FULL_CAL = [[480, 60], [600], [0, 120], ['480', '60.5'], [1000, '1e2'], [30, 30, 30], ['0', 0], [720], [15.5, 44.5], [200, '300'], [90, 10], [500, 250, 250]]
FULL_PLAN = [[100, 200], [0, 50], ['300', '400'], [1000], [0], ['1e3', 200], [10, 20, 30], [500, 500], [75.5, 24.5], [0, 0], [999, 1], [250, 250]]
check('du lieu day du >= 10 bo', len(FULL_CAL) >= 10 and len(FULL_PLAN) >= 10, (len(FULL_CAL), len(FULL_PLAN)))
for i in range(len(FULL_CAL)):
    segs = FULL_CAL[i]
    plans = FULL_PLAN[i]
    data_dict = {'/work-calendar/search': [cal_seg('P1', 'L1', DAY, w) for w in segs], '/productionOrder/search': [po_row('PO%d' % j, 'L1', DAY, p) for j, p in enumerate(plans)]}
    out, snap, exc = load_safe(data_dict)
    check('day du %d khong crash' % i, exc is None, exc)
    if out is not None:
        check('day du %d cal == ban cu' % i, out['cal_proc'].get(KEY) == cal_cu(segs), out['cal_proc'].get(KEY))
        check('day du %d po == ban cu' % i, sum(r['plan'] for r in out['po']) == plan_cu(plans), [r['plan'] for r in out['po']])
        check('day du %d khong ghi chu thieu' % i, out.get('cal_thieu') == (0, len(segs)) and out.get('po_thieu') == (0, len(plans)) and not has_note(snap, 'đoạn lịch') and not has_note(snap, 'lệnh sản xuất'), (out.get('cal_thieu'), out.get('po_thieu')))
rows, snap, exc = exec_safe({'/productionOrder/search': [po_row('PO1', 'L1', DAY, 100)], SCAN_PATH: [scan_row('PO1', 'L1', DAY, 10)]})
check('cuoi: khong lich -> khong crash', exc is None, exc)
if rows is not None:
    r = [x for x in rows if x.get('line') == 'L1' and x.get('date') == DAY]
    check('cuoi: khong lich -> OA None', len(r) == 1 and r[0]['oa_pct'] is None, r)
    check('cuoi: khong lich -> actual 10', len(r) == 1 and r[0]['actual_qty'] == 10, r)
rows, snap, exc = exec_safe({'/work-calendar/search': [cal_seg('P1', 'L1', DAY, 600)], '/productionOrder/search': [po_row('PO1', 'L1', DAY, 100)], SCAN_PATH: [scan_row('PO1', 'L1', DAY, 10)]})
check('cuoi: day du -> khong crash', exc is None, exc)
if rows is not None:
    r = [x for x in rows if x.get('line') == 'L1' and x.get('date') == DAY]
    check('cuoi: day du OA 100 OP 1.67 plan 100', len(r) == 1 and r[0]['oa_pct'] == 100.0 and r[0]['op_pct'] == 1.67 and r[0]['plan_qty'] == 100, r)
rows, snap, exc = exec_safe({'/work-calendar/search': [cal_seg('P1', 'L1', DAY, 600)], '/productionOrder/search': [po_row('PO1', 'L1', DAY, None)], SCAN_PATH: [scan_row('PO1', 'L1', DAY, 10)]})
check('cuoi: ke hoach thieu -> khong crash', exc is None, exc)
if rows is not None:
    r = [x for x in rows if x.get('line') == 'L1' and x.get('date') == DAY]
    check('cuoi: ke hoach thieu -> plan_qty None', len(r) == 1 and r[0]['plan_qty'] is None, r)
    check('cuoi: ke hoach thieu -> ty_le_dat None, khong 0%%', len(r) == 1 and chi_so.ty_le_dat(r[0]['actual_qty'], r[0]['plan_qty']) is None, r)
    check('cuoi: ke hoach thieu -> co ghi chu', has_note(snap, 'lệnh sản xuất'), notes_vi(snap))
rows, snap, exc = exec_safe({'/work-calendar/search': [cal_seg('P1', 'L1', DAY, None)], '/productionOrder/search': [po_row('PO1', 'L1', DAY, 100)], SCAN_PATH: [scan_row('PO1', 'L1', DAY, 10)]})
check('cuoi: lich thieu -> khong crash', exc is None, exc)
if rows is not None:
    r = [x for x in rows if x.get('line') == 'L1' and x.get('date') == DAY]
    check('cuoi: lich thieu -> OA None', len(r) == 1 and r[0]['oa_pct'] is None, r)
    check('cuoi: lich thieu -> co ghi chu', has_note(snap, 'đoạn lịch'), notes_vi(snap))
# gop-2610-fix: mot dong ket hai nhanh theo mau run_all (test_run_all ca 17)
print('DAT — 0 loi' if not fails else 'HONG — %d loi' % fails)
sys.exit(1 if fails else 0)
