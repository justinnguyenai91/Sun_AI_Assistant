# -*- coding: utf-8 -*-
"""MUSE-B102c1v7: test coder cho S2 (bo _GIOI_TU + regex ma cua v6).
Danh muc tu sinh (YAML tam, khong lay ten/ma cua ten_goi.yaml that).
Ky vong lay tu de vong 7: ung vien chi la ten la khi co token khong giai
thich duoc bang tu vung Sun da biet (danh muc / lookup / ontology / chi
so / thoi gian) hay dang ma; bo ngu thoi gian (gioi tu ngan + moc) thi
khong phai ten. Ten la that van phai bao.
Chay: cd Backend && python3 tests/test_b102c1v7_coder.py"""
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
    p = os.path.join(thu_muc, 'v7.yaml')
    with open(p, 'w', encoding='utf-8') as f:
        print('ten_goi:', file=f)
        for ten, ma in ds:
            print('  - nha_may: FAC01', file=f)
            print('    loai: line', file=f)
            print('    ten_goi: ' + ten, file=f)
            print('    ma: ' + ma, file=f)
            print('    ten_danh_muc: ' + ten, file=f)
    return p


def khong_thay(cau):
    return tm.tim_ten_goi(cau, 'TMS').get('khong_thay') or []


def main():
    thu_muc = tempfile.mkdtemp(prefix='v7_coder_')
    cu_path, cu_data = tm._PATH, tm._data
    cu_kfc = sf.known_factory_codes
    sf.known_factory_codes = lambda: {'FAC01', 'DJVN1', 'TMS', 'DJVN'}
    try:
        tm._PATH = viet_yaml(thu_muc, [
            ('zorblax a', 'ZO01'), ('delta', 'DE01'),
        ])
        tm._data = None
        # S2: chi so Han moi (khong lay tu that-test) -> khong phai ten la.
        check('S2-dal', not khong_thay('라인 달성률'), khong_thay('라인 달성률'))
        check('S2-saeng', not khong_thay('라인 생산성'), khong_thay('라인 생산성'))
        # S2: chi so Anh + moc thoi gian -> khong phai ten la.
        check('S2-total', not khong_thay('line total output today'), khong_thay('line total output today'))
        check('S2-output-today', not khong_thay('motor line output today'), khong_thay('motor line output today'))
        # S2: tu cua ten danh muc + chi so -> khong phai ten la.
        check('S2-zorblax', not khong_thay('line zorblax 생산량'), khong_thay('line zorblax 생산량'))
        # S2: tu lookup (process_type) + chi so -> khong phai ten la.
        check('S2-motor', not khong_thay('line motor 생산량'), khong_thay('line motor 생산량'))
        # S2: ma model dang so-dan-chu (khong phai ten la).
        check('S2-model', not khong_thay('giá vốn của model 20200-X9'), khong_thay('giá vốn của model 20200-X9'))
        # Giu D8/D10: ma + tro tu Han + chi so khong bao qua tim_ten_goi.
        check('S2-code-han', not khong_thay('line ra01의 생산량'), khong_thay('line ra01의 생산량'))
        check('S2-code-han2', not khong_thay('line zz99의 생산량'), khong_thay('line zz99의 생산량'))
        # Giu L4: bo ngu thoi gian sau cue khong phai ten (gioi tu ngan).
        check('S2-neo-from', not khong_thay('production by line from January'), khong_thay('production by line from January'))
        check('S2-neo-on', not khong_thay('output of the motor line on March 2025'), khong_thay('output of the motor line on March 2025'))
        # Ten la that van phai bao (chong giai thich qua tay).
        check('R-zqxkj', bool(khong_thay('line zqxkj')), khong_thay('line zqxkj'))
        check('R-cobra', bool(khong_thay('라인 코브라 생산량')), khong_thay('라인 코브라 생산량'))
        check('R-zqxkj-time', bool(khong_thay('line zqxkj today')), khong_thay('line zqxkj today'))
        check('R-cyrillic', bool(khong_thay('line мотор')), khong_thay('line мотор'))
        # Danh muc van khop dung.
        check('C-zorblax', tm.tim_ten_goi('san luong line zorblax a thang 8', 'TMS').get('filters') == {'lineCode': 'ZO01'}, tm.tim_ten_goi('san luong line zorblax a thang 8', 'TMS'))
    finally:
        tm._PATH, tm._data = cu_path, cu_data
        sf.known_factory_codes = cu_kfc
    print('V7-CODER DAT %d LOI %d' % (dat, loi))
    sys.exit(1 if loi else 0)


main()
