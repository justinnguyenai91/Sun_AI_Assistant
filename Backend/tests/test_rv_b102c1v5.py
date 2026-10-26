# -*- coding: utf-8 -*-
"""MUSE-R-B102c1v5: test do cham cheo patch M2 (vong 5, khop danh muc truoc).
Chi them file nay; khong sua san pham, khong sua bo chap nhan.
Danh muc dung trong test la tu sinh (YAML tam, khong lay ten/ma cua ten_goi.yaml that).
Chay: cd Backend && python3 tests/test_rv_b102c1v5.py"""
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
    p = os.path.join(thu_muc, 'rv.yaml')
    with open(p, 'w', encoding='utf-8') as f:
        print('ten_goi:', file=f)
        for ten, ma in ds:
            print('  - nha_may: FAC01', file=f)
            print('    loai: line', file=f)
            print('    ten_goi: ' + ten, file=f)
            print('    ma: ' + ma, file=f)
            print('    ten_danh_muc: ' + ten, file=f)
    return p


CAT = [('rotor', 'RO01'), ('rotor a', 'RA01'), ('stator a', 'SA01'),
       ('alpha', 'AL01'), ('beta', 'BE01'), ('gamma', 'GA01'),
       ('zz aa', 'ZA01'), ('aa bb', 'AB01'), ('cafe alpha', 'CF01'),
       ('\u5f20\u4e09', 'ZS01')]


def goi_y_ok(kq):
    kt = kq.get('khong_thay') or []
    if not kt:
        return False
    ten_cat = {t for t, _m in CAT}
    g = kt[0].get('goi_y') or []
    return bool(kt[0].get('ten')) and len(g) <= 3 and all(x in ten_cat for x in g)


def main():
    thu_muc = tempfile.mkdtemp(prefix='rv_b102c1v5_')
    cu_path, cu_data = tm._PATH, tm._data
    cu_kfc = sf.known_factory_codes
    sf.known_factory_codes = lambda: {'FAC01', 'DJVN1', 'TMS', 'DJVN'}
    try:
        tm._PATH = viet_yaml(thu_muc, CAT)
        tm._data = None
        # LOI1: ma noi tiep dung lookahead ASCII, khong kiem bien chung.
        # Bien chung duy nhat (Latin ke ca co dau / so chan) doi hoi ma dinh
        # chu Latin co dau hoac hau to -so phai bi loai, nhu ma dau (G7).
        check('L1a', sf.extract_multi_codes('line CA01 và CA02é') == {},
              str(sf.extract_multi_codes('line CA01 và CA02é')))
        check('L1b', sf.extract_multi_codes('line CA01 và CA02-3') == {},
              str(sf.extract_multi_codes('line CA01 và CA02-3')))
        check('L1c', sf.extract_multi_codes('line CA01, CA02ü') == {},
              str(sf.extract_multi_codes('line CA01, CA02ü')))
        check('L1d', sf.extract_multi_codes('line CA01 và CA02') == {'lineCode': ['CA01', 'CA02']})
        check('L1e', sf.extract_scope_filters('line CA01é sản lượng') == {})
        check('L1f', sf.extract_scope_filters('line CA01-2 sản lượng') == {})
        # LOI2: _tim_khong_thay chi quet token [a-z0-9 -] nen ten la phi Latin
        # sau 'line'/'model' khong duoc bao khong_thay (de bai 3 doi co khoa nay).
        check('L2a', goi_y_ok(tm.tim_ten_goi('san luong line 스타토르 thang 8', 'TMS')),
              str(tm.tim_ten_goi('san luong line 스타토르 thang 8', 'TMS')))
        check('L2b', goi_y_ok(tm.tim_ten_goi('san luong line ротор thang 8', 'TMS')),
              str(tm.tim_ten_goi('san luong line ротор thang 8', 'TMS')))
        check('L2c', goi_y_ok(tm.tim_ten_goi('라인 스타토르 생산량', 'TMS')),
              str(tm.tim_ten_goi('라인 스타토르 생산량', 'TMS')))
        check('L2d', goi_y_ok(tm.tim_ten_goi('san luong line zqxkj thang 8', 'TMS')))
        # LOI3: ten chong nhau cung do dai: sap xep (-len, ten) chon theo abc
        # thay vi trai nhat truoc (khop dai nhat, phan da khop khong khop lai).
        check('L3a', tm.tim_ten_goi('zz aa bb', 'TMS').get('filters') == {'lineCode': 'ZA01'},
              str(tm.tim_ten_goi('zz aa bb', 'TMS')))
        check('L3b', tm.tim_ten_goi('aa bb zz', 'TMS').get('filters') == {'lineCode': 'AB01'})
        check('L3c', tm.tim_ten_goi('rotor a', 'TMS').get('filters') == {'lineCode': 'RA01'})
        # KIEM_CHUNG: cac hanh vi dung tren code M2, phai giu xanh.
        check('K1', (tm.tim_ten_goi('so sanh line alpha, line beta va line gamma', 'TMS').get('bo') or {}).get('lineCode') == ['AL01', 'BE01', 'GA01'])
        check('K2', (tm.tim_ten_goi('so sanh line alpha / line beta / line gamma', 'TMS').get('bo') or {}).get('lineCode') == ['AL01', 'BE01', 'GA01'])
        check('K3', (tm.tim_ten_goi('so sanh line alpha、line beta、line gamma', 'TMS').get('bo') or {}).get('lineCode') == ['AL01', 'BE01', 'GA01'])
        check('K4', tm.tim_ten_goi('张三的产量', 'TMS').get('filters') == {'lineCode': 'ZS01'})
        check('K5', tm.tim_ten_goi('cafe' + chr(769) + ' alpha san luong', 'TMS').get('filters') == {'lineCode': 'CF01'})
        check('K6', tm.tim_ten_goi('rotor' + chr(8203) + 'a san luong', 'TMS').get('filters') == {})
        check('K7', tm.tim_ten_goi('san luong line alpha thang 8', 'TMS').get('filters') == {'lineCode': 'AL01'})
        check('K8', sf.extract_scope_filters('line CA01ß sản lượng') == {})
    finally:
        tm._PATH, tm._data = cu_path, cu_data
        sf.known_factory_codes = cu_kfc
    print('RV-B102C1V5 DAT %d LOI %d' % (dat, loi))
    return 1 if loi else 0


if __name__ == '__main__':
    sys.exit(main())
