# -*- coding: utf-8 -*-
# MUSE-P1-B110-V3b: tu nha may tieng Han phai doc tu cau hinh, hanh vi giu nguyen.
# Chay: cd Backend && python3 tests/test_b110_v3b.py
# Chi do qua ham cong khai factories_in (nha may nhan duoc), khong chep regex/bang san pham.
import os
import sys

os.environ.setdefault('MES_FACTORY_BASE_URLS', '{"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid", "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}')
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, '..'))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

from app.services import data_freshness as df

LOI = []
DEM = [0]


def kiem(ten, that, kv):
    DEM[0] += 1
    if that != kv:
        LOI.append('%s: duoc %r, ky vong %r' % (ten, that, kv))


def main():
    # Cau hinh duoc nap (khong can ghi ro tu Han vao test): co it nhat 1 tu.
    kiem('tu nha may Han tu cau hinh khong rong', len(df._tu_nha_may_han()) > 0, True)
    # Han: tu nha may + ten/ma nha may da biet -> dung nha may do, khong bao ten la.
    kiem('Han TMS', df.factories_in('TMS공장의 생산량'), (['FAC01'], None))
    kiem('Han DJVN', df.factories_in('DJVN공장의 생산량'), (['DJVN1'], None))
    # Han: tu nha may + ten la -> bao ten la (nhu truoc V3b), khong doan TMS/DJVN.
    kiem('Han ABC la', df.factories_in('ABC공장의 생산량'), (['FAC01', 'DJVN1'], 'abc'))
    kiem('Han XYZ la', df.factories_in('XYZ공장 생산량'), (['FAC01', 'DJVN1'], 'xyz'))
    # Viet va Anh khong doi.
    kiem('Viet TMS', df.factories_in('nhà máy TMS'), (['FAC01'], None))
    kiem('Anh DJVN', df.factories_in('factory DJVN'), (['DJVN1'], None))
    print('B110-V3b DAT %d, LOI %d' % (DEM[0] - len(LOI), len(LOI)))
    print('%s — %d loi (%d ca)' % ('CO LOI' if LOI else 'DAT', len(LOI), DEM[0]))
    for loi in LOI:
        print('SAI', loi)
    return 1 if LOI else 0


if __name__ == '__main__':
    sys.exit(main())
