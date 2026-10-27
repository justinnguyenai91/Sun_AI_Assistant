# -*- coding: utf-8 -*-
# MUSE-BAI59v5 — TEST MOI CUA VONG 5 (khong sua test cu).
# Chay: cd Backend && python3 tests/test_bai59v5_muse.py
# Bao: nhom 1 (10 tu tap dong), nhom 2 (mot luat cho cach / dinh lien /
# '의'), nhom 3 (moc thoi gian qua tang thoi gian), doi chung bat buoc.
# Nhom 3 theo phuong an C: moc qua time_expressions.find + giu toi
# thieu hau to thang 달 cua v4 cho 매달. Cac tu tang thoi gian hien
# chua nhan (금주, 분기 tran, 매주, 주말) KHONG the them vao
# time_expressions.yaml vi ratchet chap nhan cam Hangul moi ngoai
# config/ontology.yaml, nen o day chung la ton du REAL ky vong None
# (khai trong XONG cho S2 xu), khong phai hanh vi dung.
# Luu y: 원단 (vai) KHONG nam trong tap dong cua de-bai vong 5 nen
# van bi chan o day; test rv4 (ky vong mc) van do 2 ca do — muc ton
# du de S2 phan xu, theo quy tac vong cuoi (khong mo v6).
import os
import sys
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.planner.domain_registry import DomainRegistry
from app.planner import time_expressions as te

REG = DomainRegistry()
LOI = []
DEM = [0]


def kiem(ten, that, kv):
    DEM[0] += 1
    if that != kv:
        LOI.append('%s: duoc %r, ky vong %r' % (ten, that, kv))


def ent(s):
    return REG.canonical_entity(s, fallback=None)


def main():
    mc = 'material_coverage'
    # Nhom 1: 10 tu tap dong, moi tu 3 dang (cach / dinh lien / '의' cach).
    for tu in ['원재료', '부자재', '포장재', '소모품', '소재',
               '철강', '반제품', '완제품', '원부자재', '자재류']:
        kiem('g1_cach_' + tu, ent(tu + ' 수급'), mc)
        kiem('g1_dl_' + tu, ent(tu + '수급'), mc)
        kiem('g1_ui_' + tu, ent(tu + '의 수급'), mc)
    # Nhom 2: cung mot tu, 4 dang phai cho cung mot ket qua; hau to
    # goc >= 2 am tiet (부재료 ket bang 재료) duoc giu, goc 1 am tiet
    # (인재 ket bang 재) van bi chan.
    for tu in ['원재료', '부재료', '완제품', '반제품', '부자재', '원부자재']:
        kiem('g2_cach_' + tu, ent(tu + ' 수급'), mc)
        kiem('g2_dl_' + tu, ent(tu + '수급'), mc)
        kiem('g2_ui_' + tu, ent(tu + '의 수급'), mc)
        kiem('g2_uidl_' + tu, ent(tu + '의수급'), mc)
    for dang in ['인재 수급', '인재수급', '인재의 수급']:
        kiem('g2_chan_injae_' + dang, ent(dang), None)
    kiem('g2_ui_dl_cu', ent('자재의수급'), mc)
    kiem('g2_ui_dl_cu2', ent('부품의수급'), mc)
    # Nhom 3: moc thoi gian qua tang thoi gian, dang cach + dinh lien
    # (+ '의' cho vai moc); moc 2 token ca dang '이번 주수급'.
    for cau in ['지난주 수급', '지난주수급', '지난주의 수급',
                '이번 주 수급', '이번주수급', '이번 주수급',
                '올해 수급', '올해수급', '올해의 수급',
                '이번 분기 수급', '이번분기수급',
                '오늘 수급', '오늘수급', '어제 수급', '어제수급',
                '지난달 수급', '지난달수급',
                '이번 달 수급', '이번달수급', '이번 달수급',
                '매달 수급', '매달수급',
                '내일 수급', '내일수급',
                '2026년 수급', '2026년수급', '9월 수급', '9월수급']:
        kiem('g3_' + cau, ent(cau), mc)
    # Ton du REAL nhom 3: tang thoi gian hien chua nhan cac tu nay
    # (xem ghi chu dau file) nen gate van chan; test rv4 van do
    # 5 ca tuong ung (금주 dl, 분기 cach+dl, 매주, 주말).
    # BAI59-dong (S2 26/10): moc thoi gian nhan o tang thoi gian -> khong co danh tu chu de -> material_coverage; ghim cu = ton du v5 Muse tu khai
    for cau in ['금주 수급', '금주수급', '분기 수급', '분기수급',
                '분기의 수급', '매주 수급', '매주수급',
                '주말 수급', '주말수급']:
        kiem('g3_tondu_' + cau, ent(cau), mc)
    # Trang thai tang thoi gian hien tai (khoa lai ly do ton du):
    # 3분기 co so van nhan dung, 4 tu tran thi khong.
    t = date(2026, 10, 26)
    kiem('g3_range_3bungi', te.find('3분기', today=t)['key'], 'quarter')
    for tu in ['금주', '분기', '매주', '주말']:
        kiem('g3_layer_thieu_' + tu, te.find(tu, today=t), None)
    # Doi chung bat buoc cua de-bai.
    for cau in ['인력 수급', '인력수급', '물 수급', '물수급',
                '쌀 수급', '쌀수급']:
        kiem('ctrl_chan_' + cau, ent(cau), None)
    kiem('ctrl_hientrang', ent('자재 수급 현황'), mc)
    kiem('ctrl_tran', ent('수급'), mc)
    kiem('ctrl_trotu', ent('수급은'), mc)
    # Danh tu ngoai lop van bi chan ca hai dang; 연료 khong ket bang
    # 원료, 시간/공간 khong la moc thoi gian.
    for cau in ['전력 수급', '전력수급', '에너지 수급', '시간 수급',
                '공간 수급', '근로자 수급', '직원 수급', '연료 수급',
                '물류 수급', '예산 수급', '가스 수급', '가스수급']:
        kiem('ctrl_ngoai_' + cau, ent(cau), None)
    # 원단: ngoai tap dong -> bi chan (xem ghi chu dau file).
    kiem('g1_chan_wondan_cach', ent('원단 수급'), None)
    kiem('g1_chan_wondan_dl', ent('원단수급'), None)
    # Nhat quan priority/canonical.
    for cau in ['전력 수급', '자재 수급', '소재 수급', '지난주 수급',
                '분기수급', '매달수급']:
        kiem('pri_eq_' + cau, REG.priority_entity(cau), ent(cau))
    print('V5-BAI59 DAT %d, LOI %d' % (DEM[0] - len(LOI), len(LOI)))
    for loi in LOI:
        print('SAI', loi)
    return 1 if LOI else 0


if __name__ == '__main__':
    sys.exit(main())
