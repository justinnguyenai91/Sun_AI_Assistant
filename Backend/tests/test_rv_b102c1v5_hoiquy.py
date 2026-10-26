# -*- coding: utf-8 -*-
"""MUSE-R-B102c1v5 (Sun trich): hoi quy cua test_ten_goi_map_tester (bo nay bi loai khoi goi Muse).
Danh muc la ten_goi.yaml that cua goi. Ky vong: cau tieng Anh thuong KHONG phai ten line/model la.
Chay: cd Backend && .venv/bin/python tests/test_rv_b102c1v5_hoiquy.py
Tren e2cc8bd2 (goc v5): xanh. Tren 08dbb62e (sau patch v5): do 4 ca (2 cau x 2 nha may)."""
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from app.planner import ten_goi_map as tm
CAU = ['output of the motor line in August', 'production by line in August 2026']
loi = 0
for fac in ('TMS', 'DJVN'):
    for q in CAU:
        r = tm.tim_ten_goi(q, fac)
        if r.get('khong_thay'):
            loi += 1
            print('  SAI', fac, repr(q), r)
print('RV-HOIQUY LOI %d' % loi)
sys.exit(1 if loi else 0)
