# -*- coding: utf-8 -*-
# MUSE-R-B110v3 - test cham cheo bai MUSE-P1-B110-V3 (chi them file test, khong sua san pham).
# Chay: cd Backend && ../.venv/bin/python tests/test_rv_P1_B110_V3.py
# Do HANH VI qua ham cong khai, khong chep regex hay bang cua san pham.
# Test ratchet tap trung: luat BAI59 (de bai V3) - moi tu ngu theo ngon ngu phai o cau hinh,
# ma chi doc cau hinh; kiem tra rieng file data_freshness vi test bai59 gop chung ratchet
# cua app.py + data_freshness thanh 1 ca SAI, khong tach duoc file nao gay ra.
import ast
import os
import sys

os.environ.setdefault('MES_FACTORY_BASE_URLS', '{"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid", "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}')
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, '..'))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

from app.planner import thuc_the
from app.planner.scope_filters import extract_scope_filters
from app.planner import nhieu_line
from app.services import data_freshness as df

LOI = []
DEM = [0]


def kiem(ten, that, kv):
    DEM[0] += 1
    if that != kv:
        LOI.append('%s: duoc %r, ky vong %r' % (ten, that, kv))


def main():
    # Loi THẬT 1: data_freshness.py van chua tu nha may tieng Han o dang hang chuoi
    # rieng trong ma (2 cho: _bo_cap_so_nha_may va factories_in), ngoai danh sach file
    # duoc sua cua de V3 nhung do chinh B110 them (xem REVIEW.md). Sau khi chuyen tu
    # nay sang cau hinh, test nay phai xanh (mau van doc duoc tu cau hinh, hanh vi giu nguyen).
    duong = os.path.join(BACKEND, 'app', 'services', 'data_freshness.py')
    cay = ast.parse(open(duong, encoding='utf-8').read())
    dong = []
    for nut in ast.walk(cay):
        if isinstance(nut, ast.Constant) and isinstance(nut.value, str) and nut.value == '공장':
            dong.append(nut.lineno)
    kiem('ratchet data_freshness khong chua hang tu nha may', sorted(dong), [])
    # Hanh vi cua tu do van phai dung (doi chung: neu sua lam mat hanh vi thi cung do o day).
    kiem('df congjang ui ABC', df.factories_in('ABC공장의 생산량')[1], 'abc')
    # T3: probe that cung lop, khong co trong test cua bai.
    kiem('P1 scope lineHan eseo RA01', extract_scope_filters('라인 RA01에서 생산량'), {'lineCode': 'RA01'})
    kiem('P2 scope congHan neun PR01', extract_scope_filters('공정 PR01는 생산량'), {'processCode': 'PR01'})
    kiem('P3 scope lineHan truoc LA01 ui', extract_scope_filters('라인 LA01의 생산량'), {'lineCode': 'LA01'})
    kiem('P4 scope congHan truoc ST01 ro', extract_scope_filters('공정 ST01로 생산량'), {'processCode': 'ST01'})
    kiem('P5 gan lineHan truoc CA01', nhieu_line._gan_line('라인 CA01의 생산량', 'CA01'), True)
    kiem('P7 nm congjang ABC cuoi', thuc_the.nha_may_trong_cau('생산량 ABC 공장')['la'], ['ABC'])
    print('RV-P1-B110-V3 DAT %d, LOI %d' % (DEM[0] - len(LOI), len(LOI)))
    print('%s — %d loi (%d ca)' % ('CO LOI' if LOI else 'DAT', len(LOI), DEM[0]))
    for loi in LOI:
        print('SAI', loi)
    return 1 if LOI else 0


if __name__ == '__main__':
    sys.exit(main())
