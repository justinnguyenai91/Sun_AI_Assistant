# -*- coding: utf-8 -*-
# B110 - test them cua coder (khong sua bo chap nhan): cap (tu loai, ten) hai chieu.
# Chay: cd Backend && python3 tests/test_b110_them.py
import os
import sys

os.environ['MES_FACTORY_BASE_URLS'] = '{\"TMS\": \"http://mes-a.invalid\", \"FAC01\": \"http://mes-a.invalid\", \"DJVN\": \"http://mes-b.invalid\", \"DJVN1\": \"http://mes-b.invalid\"}'
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, '..'))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

from app.planner import thuc_the
from app.planner.scope_filters import extract_scope_filters
from app.planner import nhieu_line
from app.planner import ten_goi_map as tgm
from app.services import data_freshness as df

LOI = []
DEM = [0]


def kiem(ten, that, kv):
    DEM[0] += 1
    if that != kv:
        LOI.append('%s: duoc %r, ky vong %r' % (ten, that, kv))


def main():
    nm = thuc_the.nha_may_trong_cau
    kiem('nm TMS congjang+nam la', nm('TMS \uacf5\uc7a5 2026\ub144 9\uc6d4 \uc7ac\uace0')['la'], [])
    kiem('nm_la ABC congjang', nm('ABC \uacf5\uc7a5 2026\ub144 9\uc6d4 \uc7ac\uace0')['la'], ['ABC'])
    kiem('nm_la ABC factory', nm('ABC factory in September 2026')['la'], ['ABC'])
    kiem('nm vi nha may ABC', nm('san luong nha may ABC thang 9')['la'], ['ABC'])
    kiem('nm vi nha may TMS', nm('san luong nha may TMS thang 9')['la'], [])
    kiem('nm dinh TMScongjang', nm('TMS\uacf5\uc7a5 2026\ub144')['la'], [])
    kiem('nm ko nguoc congjang ABC', nm('\uacf5\uc7a5 ABC \uc7ac\uace0')['la'], ['ABC'])
    kiem('scope LA01 lineHan', extract_scope_filters('LA01 \ub77c\uc778 \uc7ac\uace0'), {'lineCode': 'LA01'})
    kiem('scope PRC01 congHan', extract_scope_filters('PRC01 \uacf5\uc815 \uc0dd\uc0c1\ub7c9'), {'processCode': 'PRC01'})
    kiem('scope line LA01 cu', extract_scope_filters('san luong line LA01 thang 9'), {'lineCode': 'LA01'})
    kiem('scope dinh LA01lineHan', extract_scope_filters('LA01\ub77c\uc778'), {'lineCode': 'LA01'})
    kiem('gan LA01 sau', nhieu_line._gan_line('LA01 \ub77c\uc778 \uc7ac\uace0', 'LA01'), True)
    kiem('gan line LA01 truoc', nhieu_line._gan_line('san luong line LA01', 'LA01'), True)
    kiem('gan dinh LA01lineHan', nhieu_line._gan_line('LA01\ub77c\uc778', 'LA01'), True)
    kiem('loai prefix line', tgm._loai_truoc(tgm.chuan('line ')), 'line')
    kiem('loai suffix lineHan', tgm._loai_truoc('', tgm.chuan(' \ub77c\uc778')), 'line')
    kiem('loai prefix cong doan', tgm._loai_truoc(tgm.chuan('cong doan ')), 'c\u00f4ng \u0111o\u1ea1n')
    kiem('loai suffix congHan', tgm._loai_truoc('', tgm.chuan(' \uacf5\uc815')), 'c\u00f4ng \u0111o\u1ea1n')
    kiem('df ABC congjang', df.factories_in('ABC \uacf5\uc7a5')[1], 'abc')
    kiem('df nha may ABC', df.factories_in('nha may ABC')[1], 'abc')
    kiem('df fresh co so nm', df.is_freshness_question('so lieu nha may 1 cap nhat den ngay nao'), True)
    kiem('df fresh thang 9', df.is_freshness_question('so lieu thang 9 cap nhat den ngay nao'), False)
    print('B110-THEM DAT %d, LOI %d' % (DEM[0] - len(LOI), len(LOI)))
    print('%s — %d loi (%d ca)' % ('CO LOI' if LOI else 'DAT', len(LOI), DEM[0]))
    for loi in LOI:
        print('SAI', loi)
    return 1 if LOI else 0


if __name__ == '__main__':
    sys.exit(main())
