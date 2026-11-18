"""TEN COT CHUAN cho moi bang Sun tra ra + BANG NHAN DUY NHAT (vi / en / ko).

Truoc day cung mot y nghia co nhieu ten tuy nguon va tuy ngon ngu:
  - line: "lineCode" (san xuat, lich) / "line" (OEE, loss time) / "line_code"
  - ty le dat: "Tỷ lệ đạt" (giao dien vi) / "Achievement %" (giao dien en), gia tri chuoi "95.2%"
Client (FE Sun, FE MES, file CSV, cau hoi tiep noi) phai doan ten cot -> de sai.

Quy uoc: KHOA du lieu la ten ky thuat co dinh (ASCII), khong doi theo ngon ngu, gia tri so; NHAN hien thi lay tu
NHAN o day, theo ngon ngu nguoi hoi (BAI 56 v5: truoc day views/supply phat khoa la chu tieng Viet, nhan nam o hai
bang vi/en cua response_blocks + hai bang truy vet, khong co ko). Khoa moi KHONG trung ten cot cong thuc cua chi_so
(_SL / _KH / _LOI..., `cot` cua danh_gia.yaml) tru khi cung nghia — test_bai56_v5 giu luat nay.
Chuan hoa MOT lan o dau ra (app.py), sau khi planner xong.

Kiem thu: python tests/test_columns.py, tests/test_bai56_v5.py
"""
from __future__ import annotations

import os
from typing import Any, Dict, Optional, Tuple

from app.ai.khung_tra_loi import ngon_ngu
from app.planner.chi_so import so as _so_chung

_KOREAN_COLUMN_LABELS_CACHE = None


def _korean_column_labels():
    """Korean labels for the dem_serial detail columns, from ontology.yaml.

    Reads khung.korean_column_labels (ratchet-exempt data), reusing the registry
    singleton when it is already loaded, else reading the file directly
    (same pattern as data_freshness._tu_nha_may_han). A YAML syntax error
    raises; a missing file or key yields an empty mapping, so the caller
    fails loudly on a missing label instead of showing a wrong one.
    """
    global _KOREAN_COLUMN_LABELS_CACHE
    if _KOREAN_COLUMN_LABELS_CACHE is not None:
        return _KOREAN_COLUMN_LABELS_CACHE
    raw = {}
    try:
        from app.planner import domain_registry as _dr

        _reg = getattr(_dr, "_registry_singleton", None)
        if _reg is not None:
            raw = ((getattr(_reg, "_doc", None) or {}).get("khung") or {}).get("korean_column_labels") or {}
    except Exception:
        raw = {}
    if not isinstance(raw, dict) or not raw.get("serial"):
        try:
            from app.yaml_chat import YamlChatLoi, nap_chat

            _p = os.path.join(os.path.dirname(__file__), "config", "ontology.yaml")
            with open(_p, "r", encoding="utf-8") as _f:
                _doc = nap_chat(_f) or {}
                raw = ((_doc.get("khung") or {}).get("korean_column_labels") or {})
        except YamlChatLoi:
            raise
        except Exception:
            raw = {}
    out = {str(k): str(v) for k, v in raw.items() if isinstance(raw, dict) and str(v)}
    _KOREAN_COLUMN_LABELS_CACHE = out
    return out

# ten cu -> ten chuan. Chi doi khi dong CHUA co ten chuan (khong ghi de). Day la phia DAU VAO (ten cot nguoi dung /
# bang cu dua vao), khong phai khoa Sun phat ra.
ALIASES: Dict[str, str] = {
    "line": "lineCode",
    "line_code": "lineCode",
    "Tỷ lệ đạt": "plan_attainment_percent",
    "Achievement %": "plan_attainment_percent",
    "Lỗi %": "defect_percent",
    "Defect %": "defect_percent",
    "Chất lượng %": "yield_percent",
    "Yield %": "yield_percent",
    "OA %": "oa_pct",
    "OP %": "op_pct",
    "OQ %": "oq_pct",
    "OEE %": "oee_pct",
}

# khoa -> (vi, en, ko). Moi khoa Sun phat ra phai co du ba nhan (ratchet luc chay: test_bai56_v5).
_NHAN: Dict[str, Tuple[str, str, str]] = {
    # --- san xuat / OEE / loss (khoa API + khoa chuan)
    "lineCode": ("Mã line", "Line", "라인"),
    "lineName": ("Tên line", "Line name", "라인명"),
    "line": ("Line", "Line", "라인"),
    "month": ("Tháng", "Month", "월"),
    "date": ("Ngày", "Date", "날짜"),
    "week": ("Tuần", "Week", "주"),
    # B109C: keys aggregateRows creates as grouping columns (were missing here,
    # so their titles fell back to the FE terms table in en for ko).
    "quarter": ("Quý", "Quarter", "분기"),
    "year": ("Năm", "Year", "연도"),
    "lineId": ("Mã line (ID)", "Line ID", "라인 ID"),
    "productionStatusCode": ("Mã trạng thái sản xuất", "Production status code", "생산 상태 코드"),
    "productionStatusLabel": ("Trạng thái sản xuất", "Production status", "생산 상태"),
    "processTypeCode": ("Mã loại công đoạn", "Process type code", "공정 유형 코드"),
    "processTypeLabel": ("Loại công đoạn", "Process type", "공정 유형"),
    "shift": ("Ca", "Shift", "근무조"),
    "model": ("Model", "Model", "모델"),
    # dem_serial detail listing (KHOAN-LIET-KE-SERIAL-P2-SUA-V1): the six
    # detail columns share these labels; no per-table override exists.
    "serial": ("Serial", "Serial", ""),
    "scan_time": ("Giờ quét", "Scan time", ""),
    "po": ("PO", "PO", "PO"),
    "station": ("Trạm", "Station", ""),
    "modelCode": ("Mã model", "Model code", "모델 코드"),
    "modelName": ("Tên model", "Model name", "모델명"),
    # GS E441: group column of an intraday per-group table (line + model grouping).
    "group": ("Nhóm", "Group", "\uadf8\ub8f9"),
    "process": ("Công đoạn", "Process", "공정"),
    "equipment": ("Mã máy", "Machine", "설비"),
    "equipment_name": ("Tên máy", "Machine name", "설비명"),
    "totalPlanQty": ("Kế hoạch", "Plan", "계획"),
    "totalActualQty": ("Thực tế", "Actual", "실적"),
    "totalDefectQty": ("Lỗi", "Defects", "불량"),
    "avgTactTime": ("Tact TB (giây)", "Avg tact (s)", "평균 택트 (초)"),
    "orderCount": ("Số lệnh", "Orders", "지시 수"),
    "defect_count": ("Số lỗi", "Defects", "불량 수"),
    "defectCode": ("Mã lỗi", "Defect code", "불량 코드"),
    "defectName": ("Tên lỗi", "Defect name", "불량명"),
    "defect_percent": ("Tỷ lệ lỗi %", "Defect %", "불량률 %"),
    "actual_production_qty": ("Sản lượng", "Output", "생산량"),
    "work_minutes": ("Thời gian làm việc (phút)", "Working time (min)", "작업 시간 (분)"),
    "loss_minutes": ("Thời gian dừng (phút)", "Downtime (min)", "정지 시간 (분)"),
    "operating_minutes": ("Thời gian vận hành (phút)", "Operating time (min)", "가동 시간 (분)"),
    "work_days": ("Số ngày làm việc", "Working days", "작업 일수"),
    "oa_pct": ("OA %", "OA %", "OA %"),
    "op_pct": ("OP %", "OP %", "OP %"),
    "oq_pct": ("OQ %", "OQ %", "OQ %"),
    "oee_pct": ("OEE %", "OEE %", "OEE %"),
    "availability_pct": ("OA %", "OA %", "OA %"),
    "actual_qty": ("Thực tế", "Actual", "실적"),
    "plan_qty": ("Kế hoạch", "Plan", "계획"),
    "ideal_minutes": ("Thời gian chuẩn (phút)", "Standard time (min)", "표준 시간 (분)"),
    "loss_count": ("Số lần dừng", "Stops", "정지 횟수"),
    "productionStatusLabels": ("Trạng thái", "Status", "상태"),
    "processTypeLabels": ("Loại công đoạn", "Process type", "공정 유형"),
    "factoryCode": ("Nhà máy", "Factory", "공장"),
    "plan_attainment_percent": ("Tỷ lệ đạt %", "Achievement %", "달성률 %"),
    "yield_percent": ("Chất lượng %", "Yield %", "수율 %"),
    "actualQty": ("Thực tế", "Actual", "실적"),
    "planQty": ("Kế hoạch", "Plan", "계획"),
    "defectQty": ("Lỗi", "Defects", "불량"),
    "defect_qty": ("Lỗi", "Defects", "불량"),
    # cot cua cac chi so trong danh_gia.yaml (truoc day bang hien chinh khoa)
    "defect_ppm": ("Lỗi ppm", "Defect ppm", "불량 ppm"),
    "fulfillment_pct": ("Tỷ lệ đáp ứng %", "Fulfillment %", "충족률 %"),
    "pass_rate_pct": ("Tỷ lệ đạt IQC %", "IQC pass rate %", "IQC 합격률 %"),
    "done_rate_pct": ("PM hoàn thành %", "PM done rate %", "PM 완료율 %"),
    "on_time_rate_pct": ("PM đúng hạn %", "PM on-time rate %", "PM 정시율 %"),
    "line_loss_minutes": ("Thời gian dừng (phút)", "Downtime (min)", "정지 시간 (분)"),
    "lossMinutes": ("Thời gian dừng (phút)", "Downtime (min)", "정지 시간 (분)"),
    "loss_productive_minutes": ("Thời gian dừng sản xuất (phút)", "Production downtime (min)", "생산 정지 시간 (분)"),
    "lossCount": ("Số lần dừng", "Stops", "정지 횟수"),
    "downtime_hours": ("Giờ dừng", "Downtime hours", "정지 시간 (시간)"),
    "lossTime": ("Thời gian dừng (giây)", "Downtime (seconds)", "정지 시간 (초)"),
    "scrap_qty": ("Phế phẩm", "Scrap", "폐기"),
    "total_loss_qty": ("Tổng hao hụt", "Total loss qty", "총 손실 수량"),
    "productivity_per_hour": ("Năng suất (pcs/giờ)", "Productivity (pcs/h)", "생산성 (pcs/시간)"),
    "avg_cycle_time": ("Cycle time TB (giây)", "Avg cycle time (s)", "평균 사이클 타임 (초)"),
    "takt_time": ("Tact time (giây)", "Tact time (s)", "택트 타임 (초)"),
    "variance_qty": ("Chênh so với kế hoạch", "Variance vs plan", "계획 대비 차이"),
    # --- B11b2: hoi sau (nghi pham xep hang + lich / nhan luc)
    "rank": ("Hạng", "Rank", "순위"),
    "suspect_type": ("Loại", "Type", "유형"),
    "code": ("Mã", "Code", "코드"),
    "score": ("Điểm (tỷ lệ kỳ − nền)", "Score (period − baseline rate)", "점수 (기간 − 기준 비율)"),
    "period_rate": ("Tỷ lệ kỳ xét", "Period rate", "기간 비율"),
    "baseline_rate": ("Tỷ lệ nền", "Baseline rate", "기준 비율"),
    "ratio": ("Hệ số (kỳ / nền)", "Ratio (period / baseline)", "배율 (기간 / 기준)"),
    "period_qty": ("Số kỳ xét", "Period qty", "기간 수량"),
    "baseline_qty": ("Số nền", "Baseline qty", "기준 수량"),
    "unit": ("Đơn vị", "Unit", "단위"),
    "enough_sample": ("Đủ mẫu", "Enough sample", "표본 충분"),
    "reached_from_line": ("Nối tới line (đồ thị)", "Linked to line (graph)", "라인 연결 (그래프)"),
    "evidence_edges": ("Số cạnh bằng chứng", "Evidence edges", "근거 연결 수"),
    "window": ("Cửa sổ", "Window", "기간 창"),
    "days": ("Số ngày", "Days", "일수"),
    "days_with_calendar": ("Ngày có lịch", "Days with calendar", "달력 있는 날"),
    "days_without_calendar": ("Ngày không lịch", "Days without calendar", "달력 없는 날"),
    "plan_minutes_avg": ("Phút KH TB / ngày có lịch", "Avg planned min / calendar day", "평균 계획 분 / 달력일"),
    "overtime_minutes_avg": ("Tăng ca TB (phút) / ngày có lịch", "Avg overtime min / calendar day",
                             "평균 잔업 분 / 달력일"),
    "shifts": ("Ca", "Shifts", "근무조"),
    "staffed_days": ("Ngày có người trực", "Staffed days", "인원 배치일"),
    "headcount_avg": ("Người trực TB / ngày có trực", "Avg headcount / staffed day", "평균 인원 / 배치일"),
    "staffing_coverage": ("Độ phủ người trực (0–1)", "Staffing coverage (0–1)", "인원 배치율 (0–1)"),
    "output_qty": ("Sản lượng", "Output", "생산량"),
    # --- B89: nhap/xuat kho gom theo doi tac
    "partner": ("Mã đối tác", "Partner code", "거래처 코드"),
    "partner_name": ("Tên đối tác", "Partner name", "거래처명"),
    # --- truy vet (B10b-2c); nhan rieng cua bang truy vet o NHAN_THEO_BANG
    "po_code": ("PO", "PO", "PO"),
    "po_name": ("Tên PO", "PO name", "PO 이름"),
    "label_code": ("Mã nhãn", "Label", "라벨"),
    "lot_no": ("Lô", "Lot", "로트"),
    "node_state": ("Trạng thái", "State", "상태"),
    "label_date": ("Ngày nhãn", "Label date", "라벨 날짜"),
    "label_count": ("Số nhãn VT", "Material labels", "자재 라벨 수"),
    "issue_count": ("Số lượt xuất", "Issue events", "출고 횟수"),
    "first_date": ("Ngày đầu", "First date", "첫 날짜"),
    "last_date": ("Ngày cuối", "Last date", "마지막 날짜"),
    "certainty": ("Độ chắc", "Certainty", "확실도"),
    "dim_kind": ("Loại", "Type", "유형"),
    "dim_code": ("Mã", "Code", "코드"),
    "dim_name": ("Tên", "Name", "이름"),
    "material_code": ("Mã vật tư", "Material code", "자재 코드"),
    "material_name": ("Tên vật tư", "Material name", "자재명"),
    "supplier_code": ("Mã NCC", "Supplier", "공급사 코드"),
    "supplier_name": ("Tên NCC", "Supplier name", "공급사명"),
    "gr_rows": ("Số dòng nhập mua", "Purchase receipt rows", "구매 입고 행 수"),
    # --- views_service: lich san xuat (PO). po_* rieng: KHONG dung plan_qty / actual_qty (chi_so._KH/_SL se cham ty le
    # dat, app.py coi la bang san luong) — lich PO khong phai bang san luong
    "po_no": ("Lệnh SX", "Production order", "생산 지시"),
    "planned_start": ("Bắt đầu KH", "Planned start", "계획 시작"),
    "planned_end": ("Kết thúc KH", "Planned end", "계획 종료"),
    "actual_start": ("Bắt đầu thực tế", "Actual start", "실제 시작"),
    "po_model": ("Model", "Model", "모델"),
    "po_model_name": ("Tên model", "Model name", "모델명"),
    "po_plan_qty": ("Kế hoạch", "Plan", "계획"),
    "po_actual_qty": ("Thực tế", "Actual", "실적"),
    "po_progress_percent": ("Tiến độ %", "Progress %", "진척률 %"),
    "status": ("Tình trạng", "Status", "상태"),
    # --- views_service: hang ve (inbound)
    "eta": ("ETA", "ETA", "ETA"),
    "delivery_qty": ("Số lượng", "Quantity", "수량"),
    "supplier": ("Nhà cung cấp", "Supplier", "공급사"),
    "inbound_no": ("Số inbound", "Inbound no.", "입고 예정 번호"),
    "document_no": ("Chứng từ", "Document", "전표"),
    "po_eta": ("ETA theo PO", "PO ETA", "PO 기준 ETA"),
    "delay_vs_po_days": ("Chậm so với PO (ngày)", "Delay vs PO (days)", "PO 대비 지연 (일)"),
    # --- views_service: lich bao tri (PM)
    "planned_date": ("Ngày kế hoạch", "Planned date", "계획일"),
    "done_date": ("Ngày thực hiện", "Done date", "실시일"),
    "pm_type": ("Loại PM", "PM type", "PM 유형"),
    "pm_cycle": ("Chu kỳ", "Cycle", "주기"),
    "pm_no": ("Số PM", "PM no.", "PM 번호"),
    # --- views_service: bien ban kiem tra (IQC / PQC / OQC)
    "receipt_date": ("Ngày", "Date", "날짜"),
    "production_date": ("Ngày SX", "Production date", "생산일"),
    "inspection_type": ("Loại", "Type", "유형"),
    "receipt_no": ("Phiếu nhập", "Receipt no.", "입고 번호"),
    "result": ("Kết quả", "Result", "결과"),
    "lot_qty": ("SL lô", "Lot qty", "로트 수량"),
    "sample_qty": ("SL mẫu", "Sample qty", "샘플 수량"),
    "ng_qty": ("NG", "NG", "NG"),
    "ng_percent": ("Tỷ lệ NG %", "NG rate %", "NG율 %"),
    "action": ("Xử lý", "Action", "조치"),
    "report_file": ("Biên bản", "Report", "성적서"),
    # --- supply_service: can doi vat tu / ton kho / nhu cau
    "material_type": ("Loại", "Type", "유형"),
    "required_qty": ("Cần dùng", "Required", "소요량"),
    "stock_qty": ("Tồn kho", "Warehouse stock", "창고 재고"),
    "line_stock_qty": ("Tồn trên line", "Line stock", "라인 재고"),
    "supplier_stock_qty": ("Tồn ở NCC", "Supplier stock", "공급사 재고"),
    "factory_stock_qty": ("Tồn tại nhà máy", "Factory stock", "공장 재고"),
    "available_qty": ("Khả dụng", "Available", "가용"),
    "in_transit_qty": ("Đang trên đường", "In transit", "운송 중"),
    "pending_receipt_qty": ("Chờ nhập kho", "Awaiting receipt", "입고 대기"),
    "incoming_qty": ("Sắp về", "Incoming", "입고 예정"),
    "shortage_qty": ("Thiếu", "Shortage", "부족"),
    "shortage_after_inbound_qty": ("Thiếu sau khi hàng về", "Shortage after inbound", "입고 후 부족"),
    "after_period_qty": ("Về sau kỳ", "Arrives after period", "기간 후 도착"),
    "conclusion": ("Kết luận", "Conclusion", "결론"),
    "demand_source": ("Nguồn nhu cầu", "Demand source", "수요 출처"),
    "product_code": ("Mã thành phẩm", "Product code", "완제품 코드"),
    "product_name": ("Tên thành phẩm", "Product name", "완제품명"),
    "demand_qty": ("Nhu cầu", "Demand", "수요"),
    "remaining_qty": ("Còn phải làm", "Still to produce", "남은 생산량"),
    # --- supply_service: nhap - xuat - ton theo ky (khoa = chinh khoa API, check_api.STOCK_PERIOD_COLS)
    "monthStartQty": ("Tồn đầu kỳ", "Opening stock", "기초 재고"),
    "grToWH": ("Nhập kho", "Received to warehouse", "창고 입고"),
    "exceptGR": ("Nhập khác", "Other receipts", "기타 입고"),
    "adjustIncrease": ("Điều chỉnh tăng", "Adjustment +", "조정 증가"),
    "giToLine": ("Xuất cho line", "Issued to line", "라인 출고"),
    "exceptGI": ("Xuất khác", "Other issues", "기타 출고"),
    "adjustDecrease": ("Điều chỉnh giảm", "Adjustment −", "조정 감소"),
    "closingQty": ("Tồn cuối kỳ", "Closing stock", "기말 재고"),
    "gap": ("Chênh lệch", "Difference", "차이"),
    # --- GS E452: serial count table (dem_serial_service rows); the raw keys reached the FE as column titles
    "may": ("Máy", "Machine", "설비"),
    "ngay": ("Ngày", "Date", "날짜"),
    "gio_tu": ("Từ giờ", "From", "시작 시각"),
    "gio_den": ("Đến giờ", "To", "종료 시각"),
    "so_serial": ("Số serial", "Serials", "시리얼 수"),
    "so_luot": ("Số lượt quét", "Scans", "스캔 횟수"),
    "manual_dong": ("Dòng nhập tay", "Manual rows", "수동 입력 행"),
    "manual_qty": ("SL nhập tay", "Manual qty", "수동 입력 수량"),
}
# Single shared place that fills ko labels from yaml: an empty ko element
# in _NHAN means the label comes from _korean_column_labels() keyed by the
# column key; a missing yaml key raises KeyError instead of showing an
# empty or wrong label. Other entries keep their literal ko label.
NHAN: Dict[str, Dict[str, str]] = {
    k: {"vi": v[0], "en": v[1], "ko": _korean_column_labels()[k] if not v[2] else v[2]}
    for k, v in _NHAN.items()
}

# Nhan rieng theo bang: cung khoa, nhan khac o bang do (truy vet: "material_code" la cot "Vat tu" cua chuoi nguoc).
# Doi nhan chung KHONG doi bang nay va nguoc lai.
NHAN_THEO_BANG: Dict[str, Dict[str, Dict[str, str]]] = {
    "truy_vet": {
        "material_code": {"vi": "Mã vật tư", "en": "Material", "ko": "자재"},
    },
}

# B109C: which decision entity uses a per-table label set. Single mapping
# shared by app.py (planner_result.column_labels) and response_blocks
# (blocks.columns for trace tables). Every table in NHAN_THEO_BANG must
# have an entity here, otherwise its per-table labels never reach the client.
TABLE_BY_ENTITY: Dict[str, str] = {"trace": "truy_vet"}


def table_for_entity(entity: Any) -> Optional[str]:
    """Per-table label set for a decision entity (None = shared labels)."""
    return TABLE_BY_ENTITY.get(str(entity or ""))

# Khoa phai sinh (synthesis._summarize_by_line): "<khoa>__<hau to>" -> nhan goc + hau to theo ngon ngu.
HAU_TO: Dict[str, Tuple[str, str, str]] = {
    "gop": (" (Σtử÷Σmẫu)", " (Σnum÷Σden)", " (Σ분자÷Σ분모)"),
    "min": (" (min)", " (min)", " (최소)"),
    "max": (" (max)", " (max)", " (최대)"),
    "tong": (" (tổng)", " (total)", " (합계)"),
}
_LANG = ("vi", "en", "ko")


def khoa_phai_sinh(khoa: str, hau_to: str) -> str:
    """Khoa cot phai sinh (ASCII). Hau to la -> KeyError (loi lap trinh)."""
    HAU_TO[hau_to]  # noqa: B018 — chi kiem hau to co khai bao
    return "%s__%s" % (khoa, hau_to)


def nhan(khoa: Any, locale: Any = "vi", bang: Optional[str] = None) -> str:
    """Nhan hien thi cua khoa cot theo ngon ngu nguoi hoi (vi / en / ko). Khoa khong co nhan -> giu khoa."""
    k = str(khoa)
    lg = _LANG[ngon_ngu(locale)]
    rieng = NHAN_THEO_BANG.get(bang or "", {}).get(k)
    if rieng:
        return rieng[lg]
    m = NHAN.get(k)
    if m:
        return m[lg]
    goc, _, hau = k.rpartition("__")
    if goc and hau in HAU_TO:
        return nhan(goc, locale, bang) + HAU_TO[hau][ngon_ngu(locale)]
    return k


def co_nhan(khoa: Any) -> bool:
    """Khoa co nhan trong bang nay (NHAN, nhan rieng theo bang, hoac khoa phai sinh `<goc>__<hau to>` co goc co nhan)."""
    k = str(khoa)
    if k in NHAN or any(k in b for b in NHAN_THEO_BANG.values()):
        return True
    goc, _, hau = k.rpartition("__")
    return bool(goc) and hau in HAU_TO and co_nhan(goc)


def nhan_cot(rows: Any, locale: Any = "vi", table: Optional[str] = None) -> Dict[str, str]:
    """B109: {khoa: nhan theo ngon ngu cua luot} cho MOI cot co nhan cua bang `rows` (planner_result.data).

    Client ve bang tu planner_result.data (FE Sun) doc nhan o day thay vi tu dung bang nhan thu hai; khoa khong co nhan
    thi KHONG co mat (client tu xu ly). rows rong / khong phai list -> {}. B109C: `table` la bang nhan rieng
    (NHAN_THEO_BANG) cua bang nay; nhan rieng thang nhan chung cho cung khoa, giong blocks.columns."""
    out: Dict[str, str] = {}
    if not isinstance(rows, list):
        return out
    for r in rows:
        if not isinstance(r, dict):
            continue
        for k in r:
            k = str(k)
            if k not in out and co_nhan(k):
                out[k] = nhan(k, locale, table)
    return out


def all_labels(locale: Any = "vi", table: Optional[str] = None) -> Dict[str, str]:
    """B109C: {khoa: nhan} cho MOI khoa co nhan (NHAN + nhan rieng cua `table`).

    Source for the labels of columns the client derives itself (aggregateRows:
    month/total*/avg*...): those keys are not in planner_result.data, so they
    are absent from nhan_cot, but their labels live in this same table. The
    client merges these under column_labels (which wins on shared keys), so
    no second hand-written label table is needed on the client."""
    out: Dict[str, str] = {}
    for k in NHAN:
        out[k] = nhan(k, locale, table)
    for k in NHAN_THEO_BANG.get(table or "", {}):
        out[k] = nhan(k, locale, table)
    return out


def khoa_theo_nhan(ten: Any, khoa_co: Any) -> Optional[str]:
    """Nguoc cua nhan: ten hien thi (vi / en / ko, ke ca nhan rieng theo bang) -> khoa cot DUY NHAT trong `khoa_co`
    mang nhan do. So khop sau strip + casefold. Khong co / nhieu khoa cung nhan / dau vao rac -> None."""
    if not isinstance(ten, str) or not ten.strip():
        return None
    t = ten.strip().casefold()
    thay = []
    for k in khoa_co or ():
        k = str(k)
        ds = list((NHAN.get(k) or {}).values())
        for bang in NHAN_THEO_BANG.values():
            ds += list((bang.get(k) or {}).values())
        if any(isinstance(n, str) and n.strip().casefold() == t for n in ds) and k not in thay:
            thay.append(k)
    return thay[0] if len(thay) == 1 else None


def _num(v: Any) -> Any:
    """'95.2%' -> 95.2; so giu nguyen; con lai giu nguyen."""
    if isinstance(v, str):
        # B65-2: cung luat doc so voi moi duong (chi_so.so) — truoc day bo moi dau phay nen "95,5%" thanh 955.
        # Doc khong chac ("1.234,5,6", "nan", "N/A") -> giu chuoi goc nhu cu, khong doan.
        f = _so_chung(v)
        return v if f is None else f
    return v


def standardize(rows: Any) -> Any:
    """Doi ten cot ve ten chuan, tai cho. Tra lai chinh rows."""
    if not isinstance(rows, list):
        return rows
    for r in rows:
        if not isinstance(r, dict) or not any(k in r for k in ALIASES):
            continue
        items = list(r.items())
        r.clear()
        for k, v in items:
            new = ALIASES.get(k)
            if new is None:                      # cot goc luon thang cot bi dat ten cu
                if k not in r or v not in (None, ""):
                    r[k] = v
                continue
            # "line" cua OEE doi khi la object {"code":...}
            if new == "lineCode" and isinstance(v, dict):
                v = v.get("code") or v.get("name")
            if new.endswith(("_percent", "_pct")):
                v = _num(v)
            if new not in r or r[new] in (None, ""):
                r[new] = v
    return rows
