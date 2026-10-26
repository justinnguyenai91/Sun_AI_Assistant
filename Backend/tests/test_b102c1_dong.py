# -*- coding: utf-8 -*-
"""B102c1-dong: dong B102c1 o MOT nguon cho ma, MOT nguon cho tu ngung, MOT cho cat moc thoi gian.
 - ma dang-ma (chu+so) khong con ngoai le o ten_goi_map: ket qua co/khong moc thoi gian cuoi cau GIONG NHAU
   (viec cua thuc_the.phan_loai_ma_go) o vi/en/ko;
 - khong con tap `dung` viet tay trong ma: tu ngung lay tu gioi_tu_moc / _DUOI_DEM / registry / ontology.khung.tu_ngung_ten;
 - truong `ten` khong bao gio dinh tu thoi gian (foo yesterday), moi ngon ngu.
Chay: cd Backend && ../.venv/bin/python tests/test_b102c1_dong.py"""
import inspect
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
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


def kt(cau):
    return tm.tim_ten_goi(cau, 'FAC01').get('khong_thay') or []


def tens(cau):
    return [x['ten'] for x in kt(cau)]


def main():
    # 1. `ten` sach: dung ten la, KHONG dinh moc thoi gian / gioi tu moc / chi so (>= 3 ca moi ngon ngu)
    ca_ten = [
        # en
        ('en-yesterday', 'line foo yesterday', ['foo']),
        ('en-lastweek', 'line abc last week', ['abc']),
        ('en-from', 'line zulu from yesterday', ['zulu']),
        ('en-month', 'production by line bravo in August 2026', ['bravo']),
        ('en-output', 'line foo yesterday output', ['foo']),
        # vi
        ('vi-homqua', 'sản lượng line foo hôm qua', ['foo']),
        ('vi-tu-thang', 'sản lượng line bar từ tháng 8', ['bar']),
        ('vi-tuantruoc', 'line abc tuần trước', ['abc']),
        ('vi-tot-nhat', 'line zulu tốt nhất', ['zulu']),
        ('vi-khongdau', 'san luong line foo hom qua', ['foo']),
        # ko
        ('ko-eoje', '라인 포바 어제', ['포바']),
        ('ko-eoje-saengsan', '라인 포바 어제 생산량', ['포바']),
        ('ko-jinanju', '라인 가나다 지난주', ['가나다']),
        ('ko-saengsan', '라인 포바 생산량', ['포바']),
    ]
    for ten, cau, mong in ca_ten:
        check(ten, tens(cau) == mong, tens(cau))
    # 2. ma dang-ma: co / khong co moc thoi gian cuoi cau -> CUNG ket qua o moi ngon ngu (khong ngoai le)
    for ma in ('ab12', 'xyz2', 'QQ77', 'zz99'):
        for ten, vo, moc in [('en', 'line %s', ' yesterday'), ('en2', 'production by line %s', ' last week'),
                             ('vi', 'sản lượng line %s', ' hôm qua'), ('vi2', 'line %s', ' tuần trước'),
                             ('ko', '라인 %s', ' 어제'), ('ko2', '라인 %s', ' 지난주')]:
            c0 = vo % ma
            c1 = c0 + moc
            check('ma-%s-%s' % (ten, ma), tens(c0) == tens(c1), (c0, tens(c0), c1, tens(c1)))
    # 2b. MOT dinh nghia dang ma (thuc_the._co_the_la_ma): xyz2, ab1, q7 khong phai ma -> ten_goi_map bao;
    # ab12, abc12, QQ77 la ma -> de thuc_the bao, ten_goi_map im lang. Co / khong co moc, vi/en/ko.
    for tien, moc in [('line %s', ''), ('line %s', ' yesterday'), ('sản lượng line %s', ' hôm qua'), ('라인 %s', ' 어제')]:
        for ma in ('xyz2', 'ab1', 'q7'):
            c = (tien % ma) + moc
            check('khong-phai-ma-%s' % c, tens(c) == [ma], tens(c))
        for ma in ('ab12', 'abc12', 'QQ77'):
            c = (tien % ma) + moc
            check('la-ma-%s' % c, not kt(c), kt(c))
    # 3. mot dong khong nuot tu loai ke tiep (ko: hai "라인" lien tiep) va ten that van bao
    check('ko-hai-loai', tens('라인 CA01 라인 포바 어제 생산량') == ['포바'], tens('라인 CA01 라인 포바 어제 생산량'))
    check('en-hai-loai', tens('production by line CA01 and line foo yesterday') == ['foo'],
          tens('production by line CA01 and line foo yesterday'))
    # 4. khong bao nham: tu vung / moc / gioi tu
    for ten, cau in [('motor-aug', 'motor line in August'), ('from-jan', 'production by line from January'),
                     ('rotor-tu8', 'sản lượng line rotor a từ tháng 8'), ('ko-motor', '모터 라인 생산량'),
                     ('ca01-ytd', 'line CA01 yesterday'), ('line-hom-qua', 'sản lượng line hôm qua')]:
        check(ten, not kt(cau), kt(cau))
    # 5. tu ngung: tu YAML (ontology.khung.tu_ngung_ten) cat ten; tu vung chung lay tu nguon co san
    ng = tm._tu_ngung_ten()
    check('yaml-tu-ngung-nap', {'tot', 'with', 'per', 'all'} <= ng, sorted(ng))
    check('yaml-cat-ten', tens('line foo with bar') == ['foo'], tens('line foo with bar'))
    check('yaml-cat-ten-vi', tens('sản lượng line foo rieng') == ['foo'], tens('sản lượng line foo rieng'))
    for w in ('cua', 'cho', 'for', 'theo', 'nhat', 'and', 'trong', 'from'):
        check('ngung-nguon-san-%s' % w, tm._la_tu_ngung(w, tm.get_registry(), ng, tm._te.gioi_tu_moc()), w)
    # 6. khong con danh sach viet tay trong ma
    src = inspect.getsource(tm._tim_khong_thay) + inspect.getsource(tm._ung_vien_da_biet) + inspect.getsource(tm._cat_ung_vien)
    check('khong-tap-dung', not re.search(r'\bdung\s*=\s*\{', src))
    check('khong-ngoai-le-ma-gia', 'span_cuoi' not in src and 'ma_thuc' not in src)
    print('B102C1-DONG DAT %d LOI %d' % (dat, loi))
    print('DAT — 0 loi' if loi == 0 else 'HONG — %d loi' % loi)
    return 1 if loi else 0


if __name__ == '__main__':
    sys.exit(main())
