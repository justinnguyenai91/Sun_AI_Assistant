# -*- coding: utf-8 -*-
"""MUSE-B102c1v6: test coder cho 4 loi vong 5 (moi, khong sua file test cu).
Danh muc tu sinh (YAML tam, khong lay ten/ma cua ten_goi.yaml that).
Ky vong lay tu de vong 6: bien chung duy nhat; ten la moi script; cung do dai
thi vi tri som thang; gioi tu sau cue khong phai ten.
Chay: cd Backend && python3 tests/test_b102c1v6_coder.py"""
import os
import sys
import tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
from app.planner import ten_goi_map as tm
from app.planner import scope_filters as sf
dat = 0
loi = 0


def check(ten, cond, info=''):
    global dat, loi
    if cond:
        dat += 1
    else:
        loi += 1
        print('  SAI:', ten, info)


def viet_yaml(thu_muc, ds):
    p = os.path.join(thu_muc, 'v6.yaml')
    with open(p, 'w', encoding='utf-8') as f:
        print('ten_goi:', file=f)
        for ten, ma in ds:
            print('  - nha_may: FAC01', file=f)
            print('    loai: line', file=f)
            print('    ten_goi: ' + ten, file=f)
            print('    ma: ' + ma, file=f)
            print('    ten_danh_muc: ' + ten, file=f)
    return p


def main():
    thu_muc = tempfile.mkdtemp(prefix='v6_coder_')
    cu_path, cu_data = tm._PATH, tm._data
    cu_kfc = sf.known_factory_codes
    sf.known_factory_codes = lambda: {'FAC01', 'DJVN1', 'TMS', 'DJVN'}
    try:
        tm._PATH = viet_yaml(thu_muc, [
            ('nn mm', 'NM01'), ('mm oo', 'MO01'),
            ('pp aa', 'PA01'), ('aa qq', 'AQ01'),
            ('delta', 'DE01'), ('epsilon', 'EP01'),
            ('\u0e44\u0e17\u0e22', 'TH01'),
        ])
        tm._data = None
        # L1: bien ma noi tiep = bien ma chung (khong cat khi dinh _ / é / -so).
        check('L1-gach-duoi', sf.extract_multi_codes('line CA01 và CA02_3') == {})
        check('L1-chuoi-dut', sf.extract_multi_codes('line CA01 và CA02é và CA03') == {})
        check('L1-van-dung', sf.extract_multi_codes('line CA01 và CA02') == {'lineCode': ['CA01', 'CA02']})
        check('L1-dau-gach-duoi', sf.extract_scope_filters('line CA01_2 sản lượng') == {})
        # L2: ten la phi Latin (Thai, Arap) phai ra khong_thay.
        kt = tm.tim_ten_goi('san luong line \u0e44\u0e17\u0e22x thang 8', 'TMS').get('khong_thay') or []
        check('L2-thai', bool(kt) and all(len(k.get('goi_y') or []) <= 3 for k in kt), kt)
        kt = tm.tim_ten_goi('san luong line \u0627\u0644\u062f\u0648\u0627\u0631 thang 8', 'TMS').get('khong_thay') or []
        check('L2-arap', bool(kt), kt)
        # Ten da biet phi Latin van khop.
        check('L2-biet', tm.tim_ten_goi('san luong \u0e44\u0e17\u0e22 thang 8', 'TMS').get('filters') == {'lineCode': 'TH01'})
        # L3: cung do dai, vi tri som thang (tu chung sap truoc tu dau theo abc
        # nen thu tu abc chon nguoc voi vi tri: cu 'mm oo' < 'nn mm' nhung 'nn mm'
        # bat dau som hon trong 'nn mm oo').
        check('L3-som-thang-1', tm.tim_ten_goi('nn mm oo', 'TMS').get('filters') == {'lineCode': 'NM01'})
        check('L3-som-thang-2', tm.tim_ten_goi('pp aa qq', 'TMS').get('filters') == {'lineCode': 'PA01'})
        # Cung chuoi, hai ma -> mo_ho, khong chon bua.
        tm._PATH = viet_yaml(thu_muc, [('delta', 'DE01'), ('delta', 'DE02')])
        tm._data = None
        r = tm.tim_ten_goi('san luong line delta thang 8', 'TMS')
        check('L3-mo-ho', len(r.get('mo_ho') or []) == 2 and not r.get('filters'), r)
        # L4: gioi tu sau cue khong phai ten; ten la noi dung van bao.
        tm._PATH = viet_yaml(thu_muc, [('delta', 'DE01'), ('epsilon', 'EP01')])
        tm._data = None
        for cau in ('output of the motor line on March 2025',
                    'sales of line of June',
                    'production by line from January',
                    'output of the motor line in August'):
            check('L4-khong-ten:' + cau, not tm.tim_ten_goi(cau, 'TMS').get('khong_thay'),
                  tm.tim_ten_goi(cau, 'TMS'))
        kt = tm.tim_ten_goi('san luong line zqxkj thang 8', 'TMS').get('khong_thay') or []
        check('L4-van-bao', bool(kt) and kt[0].get('ten') == 'zqxkj', kt)
        # K8 giu: ma dinh chu Latin khong phan tach van bi chan.
        check('K8', sf.extract_scope_filters('line CA01ß sản lượng') == {})
    finally:
        tm._PATH, tm._data = cu_path, cu_data
        sf.known_factory_codes = cu_kfc
    print('V6-CODER DAT %d LOI %d' % (dat, loi))
    sys.exit(1 if loi else 0)


main()
