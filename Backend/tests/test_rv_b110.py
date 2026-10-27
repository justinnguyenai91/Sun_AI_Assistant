# -*- coding: utf-8 -*-
# MUSE-R-B110 - test cham cheo bai M1 (chi them file test, khong sua san pham).
# Chay: cd Backend && python3 tests/test_rv_b110.py
import os, sys, unicodedata
os.environ['MES_FACTORY_BASE_URLS'] = '{\"TMS\": \"http://mes-a.invalid\", \"FAC01\": \"http://mes-a.invalid\", \"DJVN\": \"http://mes-b.invalid\", \"DJVN1\": \"http://mes-b.invalid\"}'
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, '..'))
if BACKEND not in sys.path: sys.path.insert(0, BACKEND)
from app.planner import thuc_the
from app.planner.scope_filters import extract_scope_filters
from app.services import data_freshness as df
LOI = []; DEM = [0]
def kiem(ten, that, kv):
    DEM[0] += 1
    if that != kv: LOI.append('%s: duoc %r, ky vong %r' % (ten, that, kv))
def main():
    nm = thuc_the.nha_may_trong_cau
    # LOI 1: ten la dinh lien SAU tu loai Han (khong khoang trang) - phai hoi lai, khong roi ve ngu canh.
    kiem('loi1 nm congjangABC', nm('\uacf5\uc7a5ABC 2026\ub144 9\uc6d4 \uc7ac\uace0')['la'], ['ABC'])
    kiem('loi1 df congjangABC', df.factories_in('\uacf5\uc7a5ABC')[1], 'abc')
    # LOI 2: tro tu Han dinh vao ten SAU tu loai - ten tra ve phai sach, khong dinh tro tu.
    kiem('loi2 nm factory ABCui', nm('factory ABC\uc758 in September')['la'], ['ABC'])
    kiem('loi2 nm congjang ABCui', nm('\uacf5\uc7a5 ABC\uc758 \uc7ac\uace0')['la'], ['ABC'])
    # LOI 3: ma line/process dinh tro tu Han - \\b hien tai gay khi ky tu Han dung sau ma.
    kiem('loi3 scope line LA01ui', extract_scope_filters('line LA01\uc758 \uc0b0\ub7c9'), {'lineCode': 'LA01'})
    kiem('loi3 scope line LA01neun', extract_scope_filters('line LA01\ub294'), {'lineCode': 'LA01'})
    kiem('loi3 scope LA01ui line', extract_scope_filters('LA01\uc758 \ub77c\uc778 \uc7ac\uace0'), {'lineCode': 'LA01'})
    kiem('loi3 scope process PRC01ui', extract_scope_filters('process PRC01\uc758'), {'processCode': 'PRC01'})
    kiem('loi3 scope PRC01ui cong', extract_scope_filters('PRC01\uc758 \uacf5\uc815'), {'processCode': 'PRC01'})
    # LOI 4: nam/thang dung sau tu loai khong bao gio la ten (bat bien de goc), du ten truoc co hop le hay khong.
    la4 = [unicodedata.normalize('NFC', x) for x in nm('\uc0bc\uc131 \uacf5\uc7a5 2026\ub144 9\uc6d4')['la']]
    kiem('loi4 nam khong la ten', '2026\ub144' in la4, False)
    kiem('loi4 thang khong la ten', '9\uc6d4' in la4, False)
    # Doi chung (phai xanh ca tren code M1): cac ca M1 da sua dung.
    kiem('ctrl nm cach congjang ABC', nm('\uacf5\uc7a5 ABC 2026\ub144')['la'], ['ABC'])
    kiem('ctrl scope LA01 lineui', extract_scope_filters('LA01 \ub77c\uc778\uc758 \uc7ac\uace0'), {'lineCode': 'LA01'})
    kiem('ctrl scope line LA01', extract_scope_filters('line LA01'), {'lineCode': 'LA01'})
    print('RV-B110 DAT %d, LOI %d' % (DEM[0] - len(LOI), len(LOI)))
    for loi in LOI: print('SAI', loi)
    return 1 if LOI else 0
if __name__ == '__main__': sys.exit(main())
