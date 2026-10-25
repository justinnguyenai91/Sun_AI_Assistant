# -*- coding: utf-8 -*-
"""BAI59 coder test: nguon tu vung chung (ontology.yaml qua domain_registry)
phai nhan duoc tu ko cho kho / cung ung / loi, ke ca khi tro tu dinh lien.
Khong goi /analyze, khong MES, khong DB: chi kiem registry.
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.planner.domain_registry import DomainRegistry

REG = DomainRegistry()

CASES = [
    # (cau, entity mong doi)
    ("입고", "goods_receipt"),
    ("입고는", "goods_receipt"),
    ("입고 현황", "goods_receipt"),
    ("입고량", "goods_receipt"),
    ("입고 내역", "goods_receipt"),
    ("자재 입고", "goods_receipt"),
    ("입하", "goods_receipt"),
    ("입하 현황", "goods_receipt"),
    ("입하량", "goods_receipt"),
    ("출고", "goods_issue"),
    ("출고는", "goods_issue"),
    ("출고 현황", "goods_issue"),
    ("출고량", "goods_issue"),
    ("출하", "goods_issue"),
    ("출하 현황", "goods_issue"),
    ("출하량", "goods_issue"),
    ("납품", "goods_issue"),
    ("납품 현황", "goods_issue"),
    ("배송", "goods_issue"),
    ("배송 현황", "goods_issue"),
    ("재고", "inventory"),
    ("재고는", "inventory"),
    ("재고 현황", "inventory"),
    ("재고 수량", "inventory"),
    ("재고량", "inventory"),
    ("창고 재고", "inventory"),
    ("수급", "material_coverage"),
    ("수급은", "material_coverage"),
    ("자재 수급", "material_coverage"),
    ("자재 수급 현황", "material_coverage"),
    ("불량", "defect"),
    ("불량은", "defect"),
    ("불량 현황", "defect"),
    ("라인별 불량", "defect"),
    ("설비종합효율", "oee"),
    ("설비 종합 효율", "oee"),
    # Doi chung vi/en van dung.
    ("Tồn kho tháng 9", "inventory"),
    ("Nhập kho tháng 9", "goods_receipt"),
    ("Xuất kho tháng 9", "goods_issue"),
    ("Cân đối vật tư tháng 9", "material_coverage"),
    ("Lỗi tháng 9 theo line", "defect"),
    ("Goods receipt in September", "goods_receipt"),
    ("Inventory in September", "inventory"),
]

PRIORITY_CASES = [
    ("재고", "inventory"),
    ("입고", "goods_receipt"),
    ("출고", "goods_issue"),
    ("수급", "material_coverage"),
    ("설비종합효율", "oee"),
]


def main():
    loi = []
    for cau, mong in CASES:
        got = REG.canonical_entity(cau, fallback=None)
        if got != mong:
            loi.append("entity %r: mong %s, duoc %r" % (cau, mong, got))
    for cau, mong in PRIORITY_CASES:
        got = REG.priority_entity(cau)
        if got != mong:
            loi.append("priority %r: mong %s, duoc %r" % (cau, mong, got))
    # Hai chu de: priority phai ve kho, khong ve loi.
    if REG.priority_entity("재고와 불량 현황") != "inventory":
        loi.append("priority hai chu de ko: mong inventory, duoc %r" % (REG.priority_entity("재고와 불량 현황"),))
    # Metric rieng cho loi.
    if "defect_count" not in REG.parse_metrics("불량 수량"):
        loi.append("metric 불량 수량: mong defect_count, duoc %r" % (REG.parse_metrics("불량 수량"),))
    if "defect_percent" not in REG.parse_metrics("불량률"):
        loi.append("metric 불량률: mong defect_percent, duoc %r" % (REG.parse_metrics("불량률"),))
    # NGOAI: khong duoc nhan nham thanh chu de trong pham vi.
    if REG.canonical_entity("설비효율", fallback=None) == "oee":
        loi.append("NGOAI 설비효율 bi nhan thanh oee")
    if REG.canonical_entity("자재 공급", fallback=None) == "material_coverage":
        loi.append("NGOAI 자재 공급 bi nhan thanh material_coverage")
    if loi:
        print("BAI59-CODER SAI %d" % len(loi))
        for x in loi:
            print("SAI", x)
        return 1
    print("BAI59-CODER DAT %d entity + %d priority" % (len(CASES), len(PRIORITY_CASES)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
