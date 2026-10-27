# -*- coding: utf-8 -*-
# MUSE-R-BAI59v3b — TEST DO CUA REVIEWER VONG 3 (khong sua san pham).
# Chay: cd Backend && python3 tests/test_rv_bai59.py
# Khong mang / DB / Docker; chi goi DomainRegistry (hanh vi: cau -> entity / group_by).
# Ky vong hien tai tren code M2 vong 3: DAT 24, LOI 7 (1 nhom loi, xem REVIEW.md).
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.planner.domain_registry import DomainRegistry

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
    # LOI #1 — excluded_before chi chan dung 2 tu mau 인력/인력의, khong chan
    # cac tu cung nghia nhan su / nang luong dung truoc 수급. 수급 tran la
    # 'can doi vat tu' (material_coverage: du hang / du vat tu), nen chu de
    # nhan su hay nang luong dung truoc no khong the la can doi vat tu.
    # Ky vong None = khong gan nham sang material_coverage (nhu 인력 da duoc chan).
    kiem('L1_nhanluc_dongtu', ent('노동력 수급'), None)
    kiem('L1_nhanluc_dinhlien', ent('노동력수급'), None)
    kiem('L1_nhanluc_cua', ent('노동력의 수급'), None)
    kiem('L1_nhanvien', ent('인원 수급'), None)
    kiem('L1_nhantai', ent('인재 수급'), None)
    kiem('L1_dienluc', ent('전력 수급'), None)
    kiem('L1_nangluong', ent('에너지 수급'), None)
    # Doi chung LOI #1: chu de nhan su mau da chan dung, 수급 dung doc van ra.
    kiem('ctrl_nhanluc_mau', ent('인력 수급'), None)
    kiem('ctrl_nhanluc_dinhlien', ent('인력수급'), None)
    kiem('ctrl_nhanluc_cua', ent('인력의 수급'), None)
    kiem('ctrl_sugup_tran', ent('수급'), 'material_coverage')
    kiem('ctrl_sugup_trotu', ent('수급은'), 'material_coverage')
    kiem('ctrl_sugup_vattu', ent('자재수급'), 'material_coverage')
    kiem('ctrl_sugup_thangtruoc', ent('지난달 수급은'), 'material_coverage')
    # Doi chung loi 1 (bien doi xung): ma tran dinh lien ve dung chu de.
    kiem('ctrl_9wol_jaego', ent('9월재고'), 'inventory')
    kiem('ctrl_jajae_ipgo', ent('자재입고'), 'goods_receipt')
    kiem('ctrl_changgo_jaego', ent('창고재고'), 'inventory')
    kiem('ctrl_line_bulyang', ent('라인별불량'), 'defect')
    kiem('ctrl_TMS_ipgo', ent('TMS입고'), 'goods_receipt')
    kiem('ctrl_DJVN_jaego', ent('DJVN재고'), 'inventory')
    kiem('ctrl_bulyang률', ent('공정별불량률'), 'defect')
    kiem('ctrl_bulyang_cau', ent('TMS 2026년 9월 공정별 불량률 보여줘'), 'defect')
    # Doi chung bien vi/en khong hong (de muc 2).
    kiem('ctrl_stock2026', ent('stock2026'), None)
    kiem('ctrl_xinventory', ent('xinventory'), None)
    kiem('ctrl_wh_stock', ent('wh_stock'), None)
    kiem('ctrl_oee_pct', ent('oee_pct'), None)
    kiem('ctrl_vi_tonkho', ent('Tồn kho tháng 9'), 'inventory')
    # Doi chung chieu nhom (de muc 5): 주/월 tran da bo, 주별/월별 con.
    kiem('ctrl_gb_juseyo', REG.parse_group_by('주세요'), [])
    kiem('ctrl_gb_wolyoil', REG.parse_group_by('월요일'), [])
    kiem('ctrl_gb_jubyeol', REG.parse_group_by('주별'), ['week'])
    kiem('ctrl_gb_wolbyeol', REG.parse_group_by('월별'), ['month'])
    print('RV-BAI59 DAT %d, LOI %d' % (DEM[0] - len(LOI), len(LOI)))
    for loi in LOI:
        print('SAI', loi)
    return 1 if LOI else 0


if __name__ == '__main__':
    sys.exit(main())
