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
    ("자재수급", "material_coverage"),
    ("자재수급현황", "material_coverage"),
    # Bien trai dinh lien (BAI59v3 loi 1): moi lop dau vao.
    ("9월재고", "inventory"),
    ("자재입고", "goods_receipt"),
    ("자재출고량", "goods_issue"),
    ("창고재고", "inventory"),
    ("원자재재고", "inventory"),
    ("라인별불량", "defect"),
    ("TMS입고", "goods_receipt"),
    ("지난달입고량", "goods_receipt"),
    ("DJVN재고", "inventory"),
    # Cung cac ca tren o dang co khoang trang, va Han -> Latin o cuoi.
    ("9월 재고", "inventory"),
    ("TMS 입고", "goods_receipt"),
    ("지난달 입고량", "goods_receipt"),
    ("DJVN 재고", "inventory"),
    ("TMS 재고", "inventory"),
    ("재고DJVN", "inventory"),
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
    ("자재수급", "material_coverage"),
    ("설비종합효율", "oee"),
]

# Phan chung (BAI59v3): cau ko KHONG co '이번 달', noi ve OEE / san luong /
# ty le loi / san xuat thuc te qua cac ky khac, phai KHONG vao kho. Kiem ca
# canonical lan priority: dot bien them '이번' hoac '달' vao kho se bi bat
# o mot trong hai kenh ('달' nam trong '지난달', '이번' nam trong '이번 주').
COUNTER_CASES = [
    "지난달 OEE", "지난주 OEE", "어제 OEE", "2026년 9월 OEE", "이번 주 OEE",
    "지난달 생산량", "지난주 생산량", "어제 생산량", "2026년 9월 생산량", "이번 주 생산량", "오늘 생산량",
    "지난달 불량률", "지난주 불량률", "어제 불량률", "2026년 9월 불량률", "이번 주 불량률",
    "지난달 생산 실적", "지난주 생산 실적", "어제 생산 실적", "2026년 9월 생산 실적", "이번 주 생산 실적",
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
    # BAI59v3 loi 2: '인력 수급' (cung ung nhan su) khong vao can doi vat tu.
    for cau in ("인력 수급", "인력수급"):
        if REG.canonical_entity(cau, fallback=None) == "material_coverage":
            loi.append("AM TINH %r bi nhan thanh material_coverage" % cau)
        if REG.priority_entity(cau) == "material_coverage":
            loi.append("AM TINH priority %r bi nhan thanh material_coverage" % cau)
    # Phan chung: khong cau nao vao kho, du o kenh canonical hay priority.
    for cau in COUNTER_CASES:
        if REG.canonical_entity(cau, fallback=None) == "inventory":
            loi.append("PHAN CHUNG canonical %r vao inventory" % cau)
        if REG.priority_entity(cau) == "inventory":
            loi.append("PHAN CHUNG priority %r vao inventory" % cau)
    for cau in ("지난달 OEE", "이번 주 OEE"):
        if REG.canonical_entity(cau, fallback=None) != "oee":
            loi.append("PHAN CHUNG %r: mong oee, duoc %r" % (cau, REG.canonical_entity(cau, fallback=None)))
    for cau in ("지난달 불량률", "이번 주 불량률"):
        if REG.canonical_entity(cau, fallback=None) != "defect":
            loi.append("PHAN CHUNG %r: mong defect, duoc %r" % (cau, REG.canonical_entity(cau, fallback=None)))
        if "defect_percent" not in REG.parse_metrics(cau):
            loi.append("PHAN CHUNG metric %r: mong defect_percent, duoc %r" % (cau, REG.parse_metrics(cau)))
    # BAI59v3 loi 3 (E1): cau ko hoi trung binh OEE tren bang cu co cot oee_pct
    # phai duoc bang cu tra loi (khong bi day sang truy van moi).
    try:
        from app.planner.tool_selector import bang_cu_thieu
        _cot = ["lineCode", "oee_pct", "work_minutes", "ideal_minutes", "operating_minutes", "actual_qty", "defect_qty"]
        _ctx = {"factory_code": "TMS", "last_entity": "oee", "last_time_from": "2026-09-01", "last_time_to": "2026-09-30"}
        if bang_cu_thieu("방금 표의 평균 oee는 얼마인가요", _ctx, _cot, False) is not None:
            loi.append("E1 bang_cu_thieu ko: mong None, duoc %r" % (bang_cu_thieu("방금 표의 평균 oee는 얼마인가요", _ctx, _cot, False),))
    except Exception as e:  # noqa: BLE001
        loi.append("E1 bang_cu_thieu ko: loi import/chay %r" % (e,))
    # BAI59v3 loi 3 (A4): '주'/'월' tran khong duoc thanh chieu nhom (chung
    # nam trong '주세요', '주말', '월요일'); chi dang '별' moi la nhom theo.
    for cau, mong in (("주별 OEE", ["week"]), ("월별 불량", ["month"])):
        if REG.parse_group_by(cau) != mong:
            loi.append("CHIEU %r: mong %s, duoc %r" % (cau, mong, REG.parse_group_by(cau)))
    for cau in ("방금 표에 대해 의견을 주세요", "월요일 OEE", "주말 제외", "다음 주 월요일에 업데이트"):
        if REG.parse_group_by(cau):
            loi.append("CHIEU NHAM %r: mong [], duoc %r" % (cau, REG.parse_group_by(cau)))
    if loi:
        print("BAI59-CODER SAI %d" % len(loi))
        for x in loi:
            print("SAI", x)
        return 1
    print("BAI59-CODER DAT %d entity + %d priority" % (len(CASES), len(PRIORITY_CASES)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
