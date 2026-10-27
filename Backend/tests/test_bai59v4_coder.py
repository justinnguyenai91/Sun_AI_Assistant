# -*- coding: utf-8 -*-
# MUSE-BAI59v4 — test moi cua coder vong 4 (khong sua bo chap nhan, khong sua test_rv).
# Chay: cd Backend && python3 tests/test_bai59v4_coder.py
# Ky vong viet tay tu nghia tieng Han, khong import bang/regex cua san pham:
# material_coverage = du hang / du vat tu, nen 'cung ung' sau mot chu de
# khong phai vat tu khong duoc vao nhanh nay, du tu do co trong de hay khong.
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
    mc = 'material_coverage'
    # 7 ca reviewer vong 3 + doi chung cu: phai chan / phai giu.
    for ten, cau, kv in [
        ('rv_nhanluc', '노동력 수급', None),
        ('rv_nhanluc_dinhlien', '노동력수급', None),
        ('rv_nhanluc_cua', '노동력의 수급', None),
        ('rv_nhanvien', '인원 수급', None),
        ('rv_nhantai', '인재 수급', None),
        ('rv_dienluc', '전력 수급', None),
        ('rv_nangluong', '에너지 수급', None),
        ('ctrl_nhanluc', '인력 수급', None),
        ('ctrl_tran', '수급', mc),
        ('ctrl_trotu', '수급은', mc),
        ('ctrl_vattu_dinhlien', '자재수급', mc),
        ('ctrl_vattu_cach', '자재 수급', mc),
        ('ctrl_thang', '2026년 9월 수급은', mc),
        ('ctrl_thangtruoc', '지난달 수급은', mc),
    ]:
        kiem(ten, ent(cau), kv)
    # Tinh tong quat: tu NGOAI de, cung lop nghia, chua he co trong ma cu
    # cung phai bi chan — day la diem phan biet gate theo lop voi blocklist.
    for ten, cau in [
        ('moi_nhanvien_moi', '직원 수급'),
        ('moi_congnhan', '근로자 수급'),
        ('moi_nhanvien_dinhlien', '직원수급'),
        ('moi_khi', '가스 수급'),
        ('moi_dien', '전기 수급'),
        ('moi_nhienlieu', '연료 수급'),
        ('moi_nuoc_cua', '수도 수급'),
    ]:
        kiem(ten, ent(cau), None)
    # Danh tu moi ngoai lop (de vong 4 neu): nuoc/tien ich va gao/hang hoa
    # khong phai vat tu nha may -> None; phu tung la vat tu -> giu nhanh.
    kiem('moi_nuoc', ent('물 수급'), None)
    kiem('moi_gao', ent('쌀 수급'), None)
    kiem('moi_phutung', ent('부품 수급'), mc)
    kiem('moi_phutung_dinhlien', ent('부품수급'), mc)
    kiem('moi_phutung_cua', ent('부품의 수급'), mc)
    # Lop vat tu dang khac (nguyen lieu / nguyen lieu tho / san pham).
    for ten, cau in [
        ('vattu_nguyenlieu', '원자재 수급'),
        ('vattu_nguyenlieu_tho', '원료 수급'),
        ('vattu_chatlieu', '재료 수급'),
        ('vattu_sanpham', '제품 수급'),
        ('vattu_cua', '자재의 수급'),
    ]:
        kiem(ten, ent(cau), mc)
    # Khong phai danh tu chu de: moc thoi gian va ma nha may Latin van giu.
    kiem('thoigian_thang', ent('9월 수급'), mc)
    kiem('thoigian_thangnay', ent('이번달 수급'), mc)
    kiem('manhamay', ent('TMS 수급'), mc)
    print('BAI59v4 DAT %d, LOI %d' % (DEM[0] - len(LOI), len(LOI)))
    for loi in LOI:
        print('SAI', loi)
    return 1 if LOI else 0


if __name__ == '__main__':
    sys.exit(main())
