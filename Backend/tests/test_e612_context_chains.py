# -*- coding: utf-8 -*-
'''
KHOAN-E612-CHUOI-NGU-CANH-V1: context_chains unit tests.

Hand-made fake fixture (no real chat data): 3 interleaved conversations,
A has 12 turns, B 5, C 4; plus a D conversation with out-of-order times.
Run: python tests/test_e612_context_chains.py (from Backend).
'''
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')))

from Tools.context_chains import build_chains

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if cond:
        print('OK  ' + name)
    else:
        fails += 1
        print('SAI ' + name)


def turn(tid, conv, minute, text='hello', extra=None):
    item = {'id': tid, 'hoi_thoai': conv,
            'thoi_diem_vn': '2026-11-18 09:%02d:00' % minute, 'cau': text}
    if extra:
        item.update(extra)
    return item


def ids(result):
    return [t['id'] for t in result['luot']]


# Interleaved file order: A, B, C turns mixed; A has 12 turns.
LUOT = []
for i in range(1, 13):
    LUOT.append(turn('a%02d' % i, 'A', i, 'xin chao %d' % i))
    if i <= 5:
        LUOT.append(turn('b%02d' % i, 'B', i, 'good morning %d' % i))
    if i <= 4:
        LUOT.append(turn('c%02d' % i, 'C', i, '\uc548\ub155\ud558\uc138\uc694'))
for _t in LUOT:
    if _t['id'] == 'a01':
        _t['khoi_dong'] = False  # stale flag on a warm-up turn: must be overwritten
    if _t['id'] == 'a08':
        _t['khoi_dong'] = True  # stale flag on a target turn: must be overwritten
LUOT[0]['ngu_canh_truoc'] = ['a00']
LUOT[0]['ghi_chu'] = 'keep me'

r = build_chains(LUOT, ['a08', 'b04', 'c03'])
check('interleaved: 3 chains, only own conversation each',
      r['bao_cao']['so_chuoi'] == 3 and len(r['luot']) == 8 + 4 + 3)
check('interleaved: ids in run order, sorted by time',
      ids(r) == ['a%02d' % i for i in range(1, 9)] + ['b01', 'b02', 'b03', 'b04'] + ['c01', 'c02', 'c03'])
check('counts: chay 15, cham 3',
      r['bao_cao']['so_luot_chay'] == 15 and r['bao_cao']['so_luot_cham'] == 3)
check('warm-up true, target false',
      all(t['khoi_dong'] is (t['id'] not in ('a08', 'b04', 'c03')) for t in r['luot']))
check('stale khoi_dong overwritten both ways',
      r['luot'][0]['khoi_dong'] is True and r['luot'][7]['khoi_dong'] is False)
check('extra keys kept, input not mutated',
      r['luot'][0]['ngu_canh_truoc'] == ['a00'] and r['luot'][0]['ghi_chu'] == 'keep me'
      and [t for t in LUOT if t['id'] == 'a01'][0]['khoi_dong'] is False
      and [t for t in LUOT if t['id'] == 'a08'][0]['khoi_dong'] is True)
check('no missing, nothing trimmed, order ok',
      r['bao_cao']['thieu'] == [] and r['bao_cao']['bi_cat'] == {} and r['bao_cao']['thu_tu_lech'] == [])

r = build_chains(LUOT, ['a05', 'a09'])
check('2 targets same conversation -> 1 chain to last target',
      r['bao_cao']['so_chuoi'] == 1 and ids(r) == ['a%02d' % i for i in range(1, 10)])
check('middle target still scored',
      [t['id'] for t in r['luot'] if t['khoi_dong'] is False] == ['a05', 'a09'])

r = build_chains(LUOT, ['a01'])
check('target is first turn -> 1-turn chain',
      len(r['luot']) == 1 and r['luot'][0]['id'] == 'a01' and r['bao_cao']['so_luot_cham'] == 1)

r = build_chains(LUOT, ['a08', 'khong-co', 'a08'])
check('missing id reported, duplicate target once',
      r['bao_cao']['thieu'] == ['khong-co'] and ids(r) == ['a%02d' % i for i in range(1, 9)])

r = build_chains(LUOT, [])
check('no targets -> empty',
      r == {'luot': [], 'bao_cao': {'so_chuoi': 0, 'so_luot_chay': 0, 'so_luot_cham': 0, 'thieu': [], 'bi_cat': {}, 'thu_tu_lech': []}})

# Out-of-order times in file order: D turns listed 09:05, 09:03, 09:04.
D = [turn('d1', 'D', 5), turn('d2', 'D', 3), turn('d3', 'D', 4)]
r = build_chains(D, ['d3'])
check('out-of-order times sorted + reported, later turn excluded',
      ids(r) == ['d2', 'd3'] and r['bao_cao']['thu_tu_lech'] == ['D'])

# Equal times keep file order.
E = [turn('e1', 'E', 7), turn('e2', 'E', 7), turn('e3', 'E', 7)]
r = build_chains(E, ['e3'])
check('equal times keep file order', ids(r) == ['e1', 'e2', 'e3'])

r = build_chains(LUOT, ['a12'], max_turns=5)
check('max_turns trims farthest warm-up, keeps target + 4 nearest',
      ids(r) == ['a08', 'a09', 'a10', 'a11', 'a12'] and r['bao_cao']['bi_cat'] == {'A': 7})

r = build_chains(LUOT, ['a05', 'a12'], max_turns=6)
check('max_turns never trims a target',
      ids(r) == ['a05', 'a08', 'a09', 'a10', 'a11', 'a12'] and r['bao_cao']['bi_cat'] == {'A': 6})

r = build_chains(LUOT, ['a12'], max_turns=20)
check('max_turns above length trims nothing', len(r['luot']) == 12 and r['bao_cao']['bi_cat'] == {})

# CLI on temp files: fixture + ids -> out.json + out.ids in run order.
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
with tempfile.TemporaryDirectory() as tmp:
    fixture = os.path.join(tmp, 'fixture.json')
    ids_file = os.path.join(tmp, 'ids.txt')
    out_file = os.path.join(tmp, 'out.json')
    with open(fixture, 'w', encoding='utf-8') as handle:
        json.dump({'luot': LUOT}, handle, ensure_ascii=False)
    with open(ids_file, 'w', encoding='utf-8') as handle:
        handle.write('b04\na08\nkhong-co\n')
    proc = subprocess.run([sys.executable, os.path.join(ROOT, 'Tools', 'context_chains.py'),
                           fixture, ids_file, out_file, '--max-turns', '3'],
                          capture_output=True, text=True)
    with open(out_file, encoding='utf-8') as handle:
        data = json.load(handle)
    with open(os.path.join(tmp, 'out.ids'), encoding='utf-8') as handle:
        written_ids = handle.read().splitlines()
    check('CLI exit 0 and writes out.json', proc.returncode == 0 and data['bao_cao']['so_chuoi'] == 2)
    check('CLI max-turns trims each chain to 3',
          [t['id'] for t in data['luot']] == ['b02', 'b03', 'b04', 'a06', 'a07', 'a08'])
    check('CLI ids file matches run order',
          written_ids == ['b02', 'b03', 'b04', 'a06', 'a07', 'a08'])
    check('CLI reports missing id', data['bao_cao']['thieu'] == ['khong-co'])
    check('CLI warns on stderr when trimming', 'warning' in proc.stderr and 'trimmed' in proc.stderr)

_SRC = open(os.path.join(ROOT, 'Tools', 'context_chains.py'), encoding='utf-8').read()
check('source: stdlib only, no re/yaml', 'import re' not in _SRC and 'import yaml' not in _SRC and 'yaml' not in _SRC)
check('source: never reads turn text', "'cau'" not in _SRC and '"cau"' not in _SRC)

print('TOTAL %d SAI %d' % (total, fails))
if __name__ == '__main__':
    sys.exit(1 if fails else 0)
