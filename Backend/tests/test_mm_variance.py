# -*- coding: utf-8 -*-
"""KHOAN-MM-VARIANCE-V1: reproduction of the 13 real LLM frames that carry variance_qty.

Frames are copied verbatim from /srv/muse/cau_noi/ket_qua/*/luot.jsonl (field llm:
chi_so, chua_hieu, thoi_gian, cong_cu), deduplicated by (case id, chosen tool, ordered
metric list) - exactly the 13 distinct frames S2 counted offline on 15/11. The call
mirrors app.py: plan_metrics(frame, ontology, tools, prior_frame=<period 2026-11-01..13>,
runnable_entities={entity of QueryBuilder()._mau()}, chosen_tool=frame cong_cu).
Expectations are the ROOT results (root 02698573019f), which match S2 published grouping:
6 frames run variance_qty on san_luong, 4 frames clarify too_many_metrics, 2 nhap_kho
frames report variance_qty ask_separately, 1 frame clarifies mixed_periods.

Why this suite PINS current behaviour instead of demanding a fix (brief step 3):
  - Group A (4 metrics, one tool san_luong): the limit law in the 3.5 acceptance contract
    counts DISTINCT KEYS against khung.max_metrics_per_question (=3). Letting 4 keys of a
    single tool through changes the meaning of that approved limit -> proposal for S2/GS
    in XONG.txt (CAN-S2-TRA-LOI), no code change here.
  - Group B (nhap_kho [plan_qty, variance_qty]): GS E264 drops an absorbed key only when a
    key of the chosen tool OWN ontology entity runs; plan_qty entity is production, not
    goods_receipt, and test_mm_chosen_tool U2 pins ask_separately for exactly this frame.
    Counting a merely LISTED key as an own-entity run changes E264 -> proposal only.
  - Group C (KH13-B041 [variance_qty]): mixed_periods comes from the chua_hieu item of
    kind ky (the period text itself), not from variance_qty; period clarification is the
    designed behaviour. No change proposed.
Canary mutations (each must turn this suite red, proving the pins are live):
  MA count distinct tools instead of distinct keys for the limit -> the 4 group-A cases go red.
  MB treat a chosen-listed key as an own-entity run (drop absorbed keys) -> the 2 group-B cases go red.
  MC drop the mixed_periods check -> the group-C case goes red.
Extra guard cases (hand-written, brief step TEST): san_luong with 1 and 3 metrics runs as
before; a genuine multi-object frame (production + defect) keeps entity routing.
Run (from Backend): python3 tests/test_mm_variance.py
"""
import copy, io, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.path.insert(0, HERE)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})
import logging
logging.disable(logging.CRITICAL)
fails = total = 0
def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:400],))
try:
    from app.planner import tool_selector as _ts
    from app.planner.domain_registry import get_registry
    from app.planner.multi_metric import plan_metrics
    from app.planner.query_builder import QueryBuilder
    ONTOLOGY = copy.deepcopy(get_registry()._doc)
    TOOLS = [dict(t) for t in _ts.tools()]
    RUNNABLE = {str(t.get("entity")).strip() for t in QueryBuilder()._mau() if isinstance(t, dict) and str(t.get("entity") or "").strip()}
    _ERR = None
except Exception as e:
    ONTOLOGY, TOOLS, RUNNABLE, plan_metrics, _ERR = {}, [], set(), None, repr(e)
check("setup: real ontology + tools + runnable entities load", _ERR is None and bool(TOOLS) and bool(RUNNABLE), _ERR)
PRIOR = {"thoi_gian": {"kieu": "ky_lich", "from": "2026-11-01", "to": "2026-11-13"}}
def summarise(plan):
    if not isinstance(plan, dict):
        return None
    return {"runs": [(r.get("metric"), r.get("tool")) for r in plan.get("runs") or []],
            "unsupported": [(u.get("name"), u.get("reason")) for u in plan.get("unsupported") or []],
            "clarify": plan.get("clarify")}
def expect_of(exp):
    return {"runs": [tuple(x) for x in exp["runs"]], "unsupported": [tuple(x) for x in exp["unsupported"]], "clarify": exp["clarify"]}
CASES = [{'id': 'bct-SL12-B073', 'cong_cu': 'san_luong', 'frame': {'chi_so': ['plan_qty', 'actual_production_qty', 'variance_qty', 'plan_attainment_percent'], 'chua_hieu': [], 'thoi_gian': {'kieu': 'ky_lich', 'nguyen_van': 'hôm nay', 'don_vi': 'ngay', 'vi_tri': 'nay', 'so_nguyen_van': '', 'ngay_nguyen_van': '', 'thang_nguyen_van': '', 'nam_nguyen_van': '', 'bat_dau': '', 'ket_thuc': '', 'gio_bat_dau_nguyen_van': '', 'gio_ket_thuc_nguyen_van': '', 'ca_nguyen_van': '', 'tu_nguyen_van': '', 'den_nguyen_van': ''}}, 'expect': {'runs': [], 'unsupported': [], 'clarify': 'too_many_metrics'}}, {'id': 'bct-SL12-B073', 'cong_cu': 'san_luong', 'frame': {'chi_so': ['plan_qty', 'actual_production_qty', 'plan_attainment_percent', 'variance_qty'], 'chua_hieu': [], 'thoi_gian': {'kieu': 'ky_lich', 'nguyen_van': 'hôm nay', 'don_vi': 'ngay', 'vi_tri': 'nay', 'so_nguyen_van': '', 'ngay_nguyen_van': '', 'thang_nguyen_van': '', 'nam_nguyen_van': '', 'bat_dau': '', 'ket_thuc': '', 'gio_bat_dau_nguyen_van': '', 'gio_ket_thuc_nguyen_van': '', 'ca_nguyen_van': '', 'tu_nguyen_van': '', 'den_nguyen_van': ''}}, 'expect': {'runs': [], 'unsupported': [], 'clarify': 'too_many_metrics'}}, {'id': 'bct-NT15-B003', 'cong_cu': 'san_luong', 'frame': {'chi_so': ['plan_qty', 'actual_production_qty', 'variance_qty', 'plan_attainment_percent'], 'chua_hieu': [], 'thoi_gian': {'kieu': 'khong_co', 'nguyen_van': '', 'don_vi': '', 'vi_tri': '', 'so_nguyen_van': '', 'ngay_nguyen_van': '', 'thang_nguyen_van': '', 'nam_nguyen_van': '', 'bat_dau': '', 'ket_thuc': '', 'gio_bat_dau_nguyen_van': '', 'gio_ket_thuc_nguyen_van': '', 'ca_nguyen_van': '', 'tu_nguyen_van': '', 'den_nguyen_van': ''}}, 'expect': {'runs': [], 'unsupported': [], 'clarify': 'too_many_metrics'}}, {'id': 'bct-NT12-B021', 'cong_cu': 'san_luong', 'frame': {'chi_so': ['plan_qty', 'actual_production_qty', 'plan_attainment_percent', 'variance_qty'], 'chua_hieu': [], 'thoi_gian': {'kieu': 'khong_co', 'nguyen_van': '', 'don_vi': '', 'vi_tri': '', 'so_nguyen_van': '', 'ngay_nguyen_van': '', 'thang_nguyen_van': '', 'nam_nguyen_van': '', 'bat_dau': '', 'ket_thuc': '', 'gio_bat_dau_nguyen_van': '', 'gio_ket_thuc_nguyen_van': '', 'ca_nguyen_van': '', 'tu_nguyen_van': '', 'den_nguyen_van': ''}}, 'expect': {'runs': [], 'unsupported': [], 'clarify': 'too_many_metrics'}}, {'id': 'bct-KH07-B112', 'cong_cu': 'nhap_kho', 'frame': {'chi_so': ['plan_qty', 'variance_qty'], 'chua_hieu': [], 'thoi_gian': {'kieu': 'ky_lich', 'nguyen_van': 'tháng này', 'don_vi': 'thang', 'vi_tri': 'nay', 'so_nguyen_van': '', 'ngay_nguyen_van': '', 'thang_nguyen_van': '', 'nam_nguyen_van': '', 'bat_dau': '', 'ket_thuc': '', 'gio_bat_dau_nguyen_van': '', 'gio_ket_thuc_nguyen_van': '', 'ca_nguyen_van': '', 'tu_nguyen_van': '', 'den_nguyen_van': ''}}, 'expect': {'runs': [['plan_qty', 'nhap_kho']], 'unsupported': [['variance_qty', 'ask_separately']], 'clarify': None}}, {'id': 'bct-CT1411-05', 'cong_cu': 'nhap_kho', 'frame': {'chi_so': ['plan_qty', 'variance_qty'], 'chua_hieu': [], 'thoi_gian': {'kieu': 'ngay_ten', 'nguyen_van': 'Tháng 11', 'don_vi': '', 'vi_tri': '', 'so_nguyen_van': '', 'ngay_nguyen_van': '', 'thang_nguyen_van': 'Tháng 11', 'nam_nguyen_van': '', 'bat_dau': '', 'ket_thuc': '', 'gio_bat_dau_nguyen_van': '', 'gio_ket_thuc_nguyen_van': '', 'ca_nguyen_van': '', 'tu_nguyen_van': '', 'den_nguyen_van': ''}}, 'expect': {'runs': [['plan_qty', 'nhap_kho']], 'unsupported': [['variance_qty', 'ask_separately']], 'clarify': None}}, {'id': 'bct-KH13-B041', 'cong_cu': 'can_doi_vat_tu', 'frame': {'chi_so': ['variance_qty'], 'chua_hieu': [{'nguyen_van': 'từ giờ đến cuối tháng', 'loai': 'ky'}, {'nguyen_van': 'dự đoán', 'loai': 'khac'}], 'thoi_gian': {'kieu': 'khong_ro', 'nguyen_van': 'từ giờ đến cuối tháng', 'don_vi': '', 'vi_tri': '', 'so_nguyen_van': '', 'ngay_nguyen_van': '', 'thang_nguyen_van': '', 'nam_nguyen_van': '', 'bat_dau': '', 'ket_thuc': '', 'gio_bat_dau_nguyen_van': '', 'gio_ket_thuc_nguyen_van': '', 'ca_nguyen_van': '', 'tu_nguyen_van': '', 'den_nguyen_van': ''}}, 'expect': {'runs': [], 'unsupported': [], 'clarify': 'mixed_periods'}}, {'id': 'bct-KH02-A014', 'cong_cu': 'can_doi_vat_tu', 'frame': {'chi_so': ['variance_qty'], 'chua_hieu': [], 'thoi_gian': {'kieu': 'ngay_ten', 'nguyen_van': 'tháng 9', 'don_vi': '', 'vi_tri': '', 'so_nguyen_van': '', 'ngay_nguyen_van': '', 'thang_nguyen_van': 'tháng 9', 'nam_nguyen_van': '', 'bat_dau': '', 'ket_thuc': '', 'gio_bat_dau_nguyen_van': '', 'gio_ket_thuc_nguyen_van': '', 'ca_nguyen_van': '', 'tu_nguyen_van': '', 'den_nguyen_van': ''}}, 'expect': {'runs': [['variance_qty', 'san_luong']], 'unsupported': [], 'clarify': None}}, {'id': 'bct-KH13-B041', 'cong_cu': 'can_doi_vat_tu', 'frame': {'chi_so': ['plan_qty', 'variance_qty'], 'chua_hieu': [], 'thoi_gian': {'kieu': 'khoang', 'nguyen_van': 'từ giờ đến cuối tháng', 'don_vi': '', 'vi_tri': '', 'so_nguyen_van': '', 'ngay_nguyen_van': '', 'thang_nguyen_van': '', 'nam_nguyen_van': '', 'bat_dau': 'gio', 'ket_thuc': '', 'gio_bat_dau_nguyen_van': '', 'gio_ket_thuc_nguyen_van': '', 'ca_nguyen_van': '', 'tu_nguyen_van': 'giờ', 'den_nguyen_van': 'cuối tháng'}}, 'expect': {'runs': [['plan_qty', 'san_luong'], ['variance_qty', 'san_luong']], 'unsupported': [], 'clarify': None}}, {'id': 'bct-NT15-B003', 'cong_cu': '', 'frame': {'chi_so': ['plan_attainment_percent', 'variance_qty'], 'chua_hieu': [], 'thoi_gian': {'kieu': 'khong_co', 'nguyen_van': '', 'don_vi': '', 'vi_tri': '', 'so_nguyen_van': '', 'ngay_nguyen_van': '', 'thang_nguyen_van': '', 'nam_nguyen_van': '', 'bat_dau': '', 'ket_thuc': '', 'gio_bat_dau_nguyen_van': '', 'gio_ket_thuc_nguyen_van': '', 'ca_nguyen_van': '', 'tu_nguyen_van': '', 'den_nguyen_van': ''}}, 'expect': {'runs': [['plan_attainment_percent', 'san_luong'], ['variance_qty', 'san_luong']], 'unsupported': [], 'clarify': None}}, {'id': 'bct-NT15-B003', 'cong_cu': '', 'frame': {'chi_so': ['variance_qty', 'plan_attainment_percent'], 'chua_hieu': [{'nguyen_van': 'cần chạy như thế nào để đạt KPI tất cả', 'loai': 'khac'}], 'thoi_gian': {'kieu': 'khong_co', 'nguyen_van': '', 'don_vi': '', 'vi_tri': '', 'so_nguyen_van': '', 'ngay_nguyen_van': '', 'thang_nguyen_van': '', 'nam_nguyen_van': '', 'bat_dau': '', 'ket_thuc': '', 'gio_bat_dau_nguyen_van': '', 'gio_ket_thuc_nguyen_van': '', 'ca_nguyen_van': '', 'tu_nguyen_van': '', 'den_nguyen_van': ''}}, 'expect': {'runs': [['variance_qty', 'san_luong'], ['plan_attainment_percent', 'san_luong']], 'unsupported': [], 'clarify': None}}, {'id': 'bct-NT15-B003', 'cong_cu': 'san_luong', 'frame': {'chi_so': ['plan_attainment_percent', 'variance_qty'], 'chua_hieu': [], 'thoi_gian': {'kieu': 'khong_co', 'nguyen_van': '', 'don_vi': '', 'vi_tri': '', 'so_nguyen_van': '', 'ngay_nguyen_van': '', 'thang_nguyen_van': '', 'nam_nguyen_van': '', 'bat_dau': '', 'ket_thuc': '', 'gio_bat_dau_nguyen_van': '', 'gio_ket_thuc_nguyen_van': '', 'ca_nguyen_van': '', 'tu_nguyen_van': '', 'den_nguyen_van': ''}}, 'expect': {'runs': [['plan_attainment_percent', 'san_luong'], ['variance_qty', 'san_luong']], 'unsupported': [], 'clarify': None}}, {'id': 'bct-NT18-B060', 'cong_cu': 'san_luong', 'frame': {'chi_so': ['plan_qty', 'actual_production_qty', 'variance_qty'], 'chua_hieu': [], 'thoi_gian': {'kieu': 'khong_co', 'nguyen_van': '', 'don_vi': '', 'vi_tri': '', 'so_nguyen_van': '', 'ngay_nguyen_van': '', 'thang_nguyen_van': '', 'nam_nguyen_van': '', 'bat_dau': '', 'ket_thuc': '', 'gio_bat_dau_nguyen_van': '', 'gio_ket_thuc_nguyen_van': '', 'ca_nguyen_van': '', 'tu_nguyen_van': '', 'den_nguyen_van': ''}}, 'expect': {'runs': [['plan_qty', 'san_luong'], ['actual_production_qty', 'san_luong'], ['variance_qty', 'san_luong']], 'unsupported': [], 'clarify': None}}]
if plan_metrics is not None:
    for i, case in enumerate(CASES):
        frame = copy.deepcopy(case["frame"])
        got = summarise(plan_metrics(frame, ONTOLOGY, TOOLS, prior_frame=copy.deepcopy(PRIOR), runnable_entities=set(RUNNABLE), chosen_tool=case["cong_cu"] or None))
        check("F%02d %s chosen=%s metrics=%s" % (i + 1, case["id"], case["cong_cu"] or "-", ",".join(case["frame"]["chi_so"])), got == expect_of(case["expect"]), got)
    def simple(metrics, chosen):
        f = {"chi_so": list(metrics), "thoi_gian": {"kieu": "ky_lich", "nguyen_van": "thang 11", "don_vi": "thang", "vi_tri": "nay"}}
        return summarise(plan_metrics(f, ONTOLOGY, TOOLS, runnable_entities=set(RUNNABLE), chosen_tool=chosen))
    check("G1 san_luong 1 metric [variance_qty] runs", simple(["variance_qty"], "san_luong") == {"runs": [("variance_qty", "san_luong")], "unsupported": [], "clarify": None})
    check("G2 san_luong 3 metrics run", simple(["plan_qty", "actual_production_qty", "variance_qty"], "san_luong") == {"runs": [("plan_qty", "san_luong"), ("actual_production_qty", "san_luong"), ("variance_qty", "san_luong")], "unsupported": [], "clarify": None})
    check("G3 multi-object production + defect keeps entity routing", simple(["actual_production_qty", "defect_count"], "san_luong") == {"runs": [("actual_production_qty", "san_luong"), ("defect_count", "loi")], "unsupported": [], "clarify": None})
print("KHOAN-MM-VARIANCE-V1 test_mm_variance: %d/%d DAT" % (total - fails, total) if fails == 0 else "KHOAN-MM-VARIANCE-V1 test_mm_variance: HONG %d/%d" % (fails, total))
sys.exit(1 if fails else 0)
