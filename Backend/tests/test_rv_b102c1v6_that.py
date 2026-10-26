# -*- coding: utf-8 -*-
"""MUSE-B102c1v7 (Sun viet): ca THAT con do sau v6 (chi gom cau nguoi dung Dongjin co the go + ma model that).
Ky vong chung: noi dung sau tu khoa line/라인/model la TU VUNG THUONG (chi so, thoi gian, giới từ...), KHONG phai ten la
-> khong co 'khong_thay'. Ten co that trong danh muc van phai khop dung.
Chay: cd Backend && .venv/bin/python tests/test_rv_b102c1v6_that.py
Tren 32937da5 (sau v6): do 12 ca (6 cau x 2 nha may). Muc tieu: LOI 0."""
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from app.planner import ten_goi_map as tm

# (cau, mo ta) — ky vong: KHONG co khong_thay, o ca hai nha may.
CAU_THUONG = [
    ('모터 라인 생산량', 'Han: ten loai + 라인 + chi so'),
    ('조립 라인 불량률', 'Han: 조립 라인 + ty le loi'),
    ('라인 가동률', 'Han: 라인 + ty le van hanh'),
    ('motor line output today', 'Anh: line + chi so + moc thoi gian'),
    ('line Stator 생산 실적', 'Han/Anh tron: line + ten dang tien to + chi so'),
    ('giá vốn của model 10101-RA1', 'cases_c.yaml C05: model co ma that 10101-RA1 (ma, khong phai ten la)'),
]
loi = 0
dat = 0
for fac in ('TMS', 'DJVN'):
    for q, mo_ta in CAU_THUONG:
        r = tm.tim_ten_goi(q, fac)
        if r.get('khong_thay'):
            loi += 1
            print('  SAI', fac, repr(q), '|', mo_ta, '->', r.get('khong_thay'))
        else:
            dat += 1

# Ten co that trong danh muc van khop dung (TMS), sau khi sua khong duoc mat.
for q, key, val in [('line stator a 생산 실적', 'lineCode', 'SA01'),
                    ('line rotor a output today', 'lineCode', 'RA01')]:
    r = tm.tim_ten_goi(q, 'TMS')
    if r.get('khong_thay') or (r.get('filters') or {}).get(key) != val:
        loi += 1
        print('  SAI TMS', repr(q), 'ky vong', key, val, '->', r)
    else:
        dat += 1
print('RV-THAT DAT %d LOI %d' % (dat, loi))
sys.exit(1 if loi else 0)
