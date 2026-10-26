# -*- coding: utf-8 -*-
"""MUSE-B102c1v8: bo len(truoc)<=4 trong _ung_vien_da_biet, thay bang tap dong
 gioi tu moc cua tang thoi gian. Ky vong lay tu de bai v8 (S2 vong 4): ten la
 ngan dung truoc moc thoi gian phai bao; gioi tu that dung truoc moc thi khong.
Chay: cd Backend && python3 tests/test_b102c1v8_coder.py"""
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
from app.planner import ten_goi_map as tm
dat = 0
loi = 0


def check(ten, cond, info=''):
    global dat, loi
    if cond:
        dat += 1
    else:
        loi += 1
        print('  SAI:', ten, info)


def khong_thay(cau, fac='FAC01'):
    return tm.tim_ten_goi(cau, fac).get('khong_thay') or []


def main():
    # 5 cau THAT phai bao (de bai v8).
    for ten, cau in [
        ('v8-foo-yesterday', 'line foo yesterday'),
        ('v8-abc-today', 'line abc today'),
        ('v8-abcd-lastweek', 'line abcd last week'),
        ('v8-ko-poba', '라인 포바 어제'),
    ]:
        check(ten, bool(khong_thay(cau)), khong_thay(cau))
    # Nhat quan: da bao o v7 thi van bao.
    check('v8-foo-thang8', bool(khong_thay('line foo tháng 8')), khong_thay('line foo tháng 8'))
    check('v8-abcde-yesterday', bool(khong_thay('line abcde yesterday')), khong_thay('line abcde yesterday'))
    # Giu v7: ma that kem moc van khong bao; dang ma khong kem moc van la ma.
    check('v8-ca01-yesterday', not khong_thay('line CA01 yesterday'), khong_thay('line CA01 yesterday'))
    # B102c1-dong: dang ma (xyz2) la viec cua thuc_the, co moc hay khong deu im lang o tang nay (khong ngoai le).
    check('v8-xyz2-yesterday-dong', not khong_thay('line xyz2 yesterday'), khong_thay('line xyz2 yesterday'))
    check('v8-xyz2-alone', not khong_thay('line xyz2'), khong_thay('line xyz2'))
    # Khong bao (de bai v8).
    for ten, cau in [
        ('v8-motor-in-aug', 'motor line in August'),
        ('v8-from-jan', 'production by line from January'),
        ('v8-ko-motor', '모터 라인 생산량'),
        ('v8-ca01-since-mon', 'line CA01 since monday'),
        ('v8-rotor-tu-thang8', 'sản lượng line rotor a từ tháng 8'),
    ]:
        check(ten, not khong_thay(cau), khong_thay(cau))
    print('DAT %d / LOI %d' % (dat, loi))
    return 1 if loi else 0


if __name__ == '__main__':
    sys.exit(main())
