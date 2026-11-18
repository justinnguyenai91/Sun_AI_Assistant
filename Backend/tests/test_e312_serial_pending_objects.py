# -*- coding: utf-8 -*-
'''
KHOAN-E312-DEM-SERIAL-GIU-MAY-V1: pending_objects unit tests.

Pure function, hand-made frames and records (no real chat sentences).
Run: python tests/test_e312_serial_pending_objects.py (from Backend).
'''
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app.adapters.serial_pending_objects import pending_objects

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


STATION = {'loai': 'tram', 'nguyen_van': 'TRAM-A'}
MACHINE = {'loai': 'may', 'nguyen_van': 'MAY-B'}
WINDOW = {'from': '2026-11-18T19:04:00+07:00', 'to': '2026-11-18T20:04:00+07:00'}


def rec(missing, objects, qtype='ask_back', tool='dem_serial'):
    out = {'question_type': qtype, 'tool': tool, 'asked_back_missing': missing}
    if objects is not None:
        out['doi_tuong'] = objects
    return out


# Illustration only, not a real chat sentence: vi 'tu 19h04 den 20h04', en 'from 19:04 to 20:04'.
check('khung_gio asked + window frame -> objects',
      pending_objects(rec(['khung_gio'], [STATION]), 'dem_serial', {'thoi_gian': WINDOW}) == [STATION])
_r = rec(['khung_gio'], [STATION])
_got = pending_objects(_r, 'dem_serial', {'thoi_gian': WINDOW})
_got[0]['loai'] = 'doi'
check('result is a copy, record unchanged', _r['doi_tuong'][0]['loai'] == 'tram')
# E608 reverse, illustration only: vi 'chi doi nha may', en 'only naming a factory'.
check('E608 reverse: khung_gio asked, frame names only a factory -> None',
      pending_objects(rec(['khung_gio'], [STATION]), 'dem_serial', {'nha_may_nguyen_van': 'TMS'}) is None)
check('E608 reverse: khung_gio asked, empty frame -> None',
      pending_objects(rec(['khung_gio'], [STATION]), 'dem_serial', {}) is None)
check('khung_gio asked, empty thoi_gian -> None',
      pending_objects(rec(['khung_gio'], [STATION]), 'dem_serial', {'thoi_gian': {}}) is None)
check('factory asked + factory frame -> objects',
      pending_objects(rec(['factory'], [STATION]), 'dem_serial', {'nha_may_nguyen_van': 'TMS'}) == [STATION])
check('factory asked, frame without factory -> None',
      pending_objects(rec(['factory'], [STATION]), 'dem_serial', {'thoi_gian': WINDOW}) is None)
check('factory asked, empty frame -> None',
      pending_objects(rec(['factory'], [STATION]), 'dem_serial', {}) is None)
check('unknown slot abc -> None',
      pending_objects(rec(['abc'], [STATION]), 'dem_serial', {'thoi_gian': WINDOW}) is None)
check('may asked keeps old behaviour, bare frame -> objects',
      pending_objects(rec(['may'], [MACHINE]), 'dem_serial', {}) == [MACHINE])
check('may asked, window frame -> objects',
      pending_objects(rec(['may'], [MACHINE]), 'dem_serial', {'thoi_gian': WINDOW}) == [MACHINE])
check('frame already has objects -> None',
      pending_objects(rec(['khung_gio'], [STATION]), 'dem_serial', {'thoi_gian': WINDOW, 'doi_tuong': [MACHINE]}) is None)
check('other tool -> None',
      pending_objects(rec(['khung_gio'], [STATION], tool='truy_vet'), 'dem_serial', {'thoi_gian': WINDOW}) is None)
check('previous turn was data -> None',
      pending_objects(rec(['khung_gio'], [STATION], qtype='data'), 'dem_serial', {'thoi_gian': WINDOW}) is None)
check('missing empty -> None',
      pending_objects(rec([], [STATION]), 'dem_serial', {'thoi_gian': WINDOW}) is None)
check('record without objects -> None',
      pending_objects(rec(['khung_gio'], None), 'dem_serial', {'thoi_gian': WINDOW}) is None)
check('objects empty list -> None',
      pending_objects(rec(['khung_gio'], []), 'dem_serial', {'thoi_gian': WINDOW}) is None)
check('non-dict objects dropped, dict kept',
      pending_objects(rec(['khung_gio'], ['TRAM-A', STATION, 7]), 'dem_serial', {'thoi_gian': WINDOW}) == [STATION])
check('all objects non-dict -> None',
      pending_objects(rec(['khung_gio'], ['TRAM-A', 7]), 'dem_serial', {'thoi_gian': WINDOW}) is None)
check('record None -> None', pending_objects(None, 'dem_serial', {'thoi_gian': WINDOW}) is None)
check('record string -> None', pending_objects('ask_back', 'dem_serial', {'thoi_gian': WINDOW}) is None)
check('several slots, one answered -> objects',
      pending_objects(rec(['khung_gio', 'factory'], [STATION]), 'dem_serial', {'nha_may_nguyen_van': 'DJVN'}) == [STATION])
check('several slots, none answered -> None',
      pending_objects(rec(['khung_gio', 'factory'], [STATION]), 'dem_serial', {}) is None)
check('missing as single string -> objects',
      pending_objects(rec('khung_gio', [STATION]), 'dem_serial', {'thoi_gian': WINDOW}) == [STATION])
check('frame None + may -> objects', pending_objects(rec(['may'], [MACHINE]), 'dem_serial', None) == [MACHINE])
check('frame None + khung_gio -> None',
      pending_objects(rec(['khung_gio'], [STATION]), 'dem_serial', None) is None)
check('record without tool -> None',
      pending_objects({'question_type': 'ask_back', 'asked_back_missing': ['may'], 'doi_tuong': [MACHINE]}, 'dem_serial', {}) is None)

_SRC = open(os.path.join(os.path.dirname(__file__), '..', 'app', 'adapters', 'serial_pending_objects.py'), encoding='utf-8').read()
check('source: no re import', 'import re' not in _SRC)
check('source: no raw sentence reads', 'cau' not in _SRC and 'user_input' not in _SRC and 'text' not in _SRC)

print('TOTAL %d SAI %d' % (total, fails))
if __name__ == '__main__':
    sys.exit(1 if fails else 0)
