# -*- coding: utf-8 -*-
# MUSE-R-B110v3b - test cham cheo bai MUSE-P1-B110-V3b-L2 (chi them file test, khong sua san pham).
# Chay: cd Backend && python3 tests/test_rv_P1_B110_V3b_L2.py
# Do HANH VI qua cac ham cua data_freshness, khong chep regex/bang cua san pham.
# Ky vong noi bang loi theo de V3b-L2: cau Han/Viet/Anh co tu "nha may" + ma/ten nha may
# (TMS, DJVN la ten that trong env thu cua repo) thi nhan dung nha may nhu truoc;
# ten la thi bao ten la kem ca hai nha may; cap "tu nha may + so" bi bo khoi cau.
# Cac ca nay KHONG co trong test_b110_v3b.py cua bai (probe T3), va da doi chieu
# giong het tren ma TRUOC V3b (worktree mid) - tuc la hanh vi duoc giu nguyen.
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
CA_HAI = ['FAC01', 'DJVN1']


def kiem(ten, that, kv):
    DEM[0] += 1
    if that != kv:
        LOI.append('%s: duoc %r, ky vong %r' % (ten, that, kv))


def main():
    # Han: tu nha may dung truoc ten la + tro tu so huu -> bao ten la.
    kiem('ko truoc ABC ui', df.factories_in('공장 ABC의 재고'), (CA_HAI, 'abc'))
    # Han: ten la dinh truoc tu nha may, khong tro tu -> bao ten la.
    kiem('ko DEF dinh truoc', df.factories_in('DEF공장 생산량'), (CA_HAI, 'def'))
    kiem('ko GHI dinh truoc ui', df.factories_in('GHI공장의 재고'), (CA_HAI, 'ghi'))
    # Han: nha may da biet, viet cach -> dung nha may do, khong bao la.
    kiem('ko DJVN cach', df.factories_in('DJVN 공장 생산량'), (['DJVN1'], None))
    kiem('ko TMS cach ui', df.factories_in('TMS 공장의 생산량'), (['FAC01'], None))
    # Viet/Anh: ten la sau tu nha may -> bao ten la (test cua bai chi co ten da biet cho vi/en).
    kiem('vi ABC la', df.factories_in('nhà máy ABC'), (CA_HAI, 'abc'))
    kiem('en plant XYZ la', df.factories_in('plant XYZ'), (CA_HAI, 'xyz'))
    kiem('en factory ABC la', df.factories_in('factory ABC'), (CA_HAI, 'abc'))
    # Cap so nha may tieng Han bi bo (duong _bo_cap_so_nha_may, test cua bai chua phu):
    # sau khi bo, cau chi con khoang trang.
    kiem('bo Han sau 1', df._bo_cap_so_nha_may('공장 1').strip(), '')
    kiem('bo Han truoc 1', df._bo_cap_so_nha_may('1공장').strip(), '')
    kiem('bo Han 12', df._bo_cap_so_nha_may('공장 12').strip(), '')
    kiem('bo vi 2', df._bo_cap_so_nha_may('nha may 2').strip(), '')
    kiem('bo en 3', df._bo_cap_so_nha_may('factory 3').strip(), '')
    print('RV-P1-B110-V3B-L2 DAT %d, LOI %d' % (DEM[0] - len(LOI), len(LOI)))
    print('%s — %d loi (%d ca)' % ('CO LOI' if LOI else 'DAT', len(LOI), DEM[0]))
    for loi in LOI:
        print('SAI', loi)
    return 1 if LOI else 0


if __name__ == '__main__':
    sys.exit(main())
