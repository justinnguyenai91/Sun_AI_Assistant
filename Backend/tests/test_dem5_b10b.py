# -*- coding: utf-8 -*-
"""KHOAN-DEM5-B10B-V1/V2 (M2, GS E113/E136 viec 5) — kiem moi cho cap nhat ban chup B10 phan B.

A. drop_out_of_period_scan_lines (tests/_khung_chung.py): chi bo dung dong ℹ️ quet ngoai ky (vi/en/ko),
   cac dong ℹ️ khac giu nguyen; khong co dong do thi tra nguyen chuoi.
B. BAI 56 I1/I2: may quet _bai56_quet_cau tren cay hien tai khop danh sach ngoai le (khong muc moi,
   khong muc lech) — giong logic I1/I2 cua test_bai56.py.
C. _view_stock / _view_stock_dw: cot line + NCC co mat va dung gia tri (co y doi, GS E113/E136).
D. decision cua probe B93: filters._scope co o nhap/iqc, group_by ['line'] o sl/oee (co y doi).
E. (V2) drop_new_info_lines: bo ca ba dong ℹ️ moi sau ban chup — quet ngoai ky, lenh thieu so ke hoach,
   doan dung khong hop le (vi/en/ko); dong ℹ️ khac giu nguyen.
F. (V2) vong so [v] pha2: scope moi suy tu tap cot cua dong cu (khong dung tu khoa cua cau hoi); bo cot
   line + NCC o ca hai ben, thu tu dong giu nguyen; dong cu rong thu ca ba scope.
G. (V2) anh xa khoa BAI 56 v5: moi khoa cu (nhan Viet) ra dung mot khoa moi; khoa moi khong co khoa cu
   doi ung phai nam trong danh sach cot moi cua view; hang bang nhau sau khi doi khoa va bo cot moi.
0 Groq / MES / DB. Chay: python tests/test_dem5_b10b.py (tu Backend).
"""
import contextlib
import io
import json
import os
import runpy
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, BACKEND)

fails = total = 0


def check(name, cond, extra=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)


from _khung_chung import drop_out_of_period_scan_lines  # noqa: E402

# ---------------------------------------------------------------- A. dong quet ngoai ky
_VI = ("**Sản lượng** · TMS · 01/09/2026 – 30/09/2026\n\nnhan xet gia\n\n"
       "ℹ️ TMS: Đã bỏ 3/3 lượt quét có ngày quét ngoài kỳ hỏi (MES có thể không lọc theo ngày quét).\n"
       "ℹ️ TMS: dừng line (sản xuất) — Đã loại 3 đoạn dừng không hợp lệ (âm hoặc dài hơn 24 giờ, 0 phút).")
_EN = ("**Production** · TMS · 01/09/2026 – 30/09/2026\n\nnhan xet gia\n\n"
       "ℹ️ TMS: Dropped 3/3 scans dated outside the requested period (the MES may not be filtering by scan date).\n"
       "ℹ️ TMS: line (production) stops — Excluded 3 invalid stop segment(s) (negative or longer than 24 hours, 0 min).")
_KO = ("**생산량** · TMS · 01/09/2026 – 30/09/2026\n\nnhan xet gia\n\n"
       "ℹ️ TMS: 조회 기간 밖의 스캔일을 가진 스캔 3/3건을 제외했습니다 (MES가 스캔일로 필터링하지 않을 수 있습니다).\n"
       "ℹ️ TMS: line(생산) 정지 — 유효하지 않은 정지 구간 3건을 제외했습니다 (음수이거나 24시간 초과, 0분).")
for _ten, _txt, _con in (("vi", _VI, "dừng line"), ("en", _EN, "line (production) stops"),
                         ("ko", _KO, "line(생산) 정지")):
    _ra = drop_out_of_period_scan_lines(_txt)
    check("A %s: bo dong quet ngoai ky" % _ten, "Đã bỏ" not in _ra and "Dropped" not in _ra
          and "조회 기간 밖의 스캔일을 가진 스캔" not in _ra, _ra[:120])
    check("A %s: dong ℹ️ khac giu nguyen" % _ten, _con in _ra, _ra[:200])
    check("A %s: mo dau + nhan xet giu nguyen" % _ten,
          _ra.startswith(_txt.split("\n\n")[0]) and "nhan xet gia" in _ra, _ra[:120])
check("A khong co dong scan: tra nguyen chuoi",
      drop_out_of_period_scan_lines("**Lỗi** · TMS\n\nKhông có lỗi nào.") == "**Lỗi** · TMS\n\nKhông có lỗi nào.")
check("A chuoi rong / khong phai chuoi: tra nguyen",
      drop_out_of_period_scan_lines("") == "" and drop_out_of_period_scan_lines(None) is None
      and drop_out_of_period_scan_lines(3) == 3)
check("A dong scan dung mot minh: het chuoi",
      drop_out_of_period_scan_lines("ℹ️ TMS: Đã bỏ 3/3 lượt quét có ngày quét ngoài kỳ hỏi (MES có thể không lọc theo ngày quét).") == "")
check("A dong giong nhung khong phai ℹ️: giu nguyen",
      "Đã bỏ" in drop_out_of_period_scan_lines("Ghi chú: Đã bỏ 3/3 lượt quét có ngày quét ngoài kỳ hỏi."))

# ---------------------------------------------------------------- B. BAI 56 I1/I2 (quet truc tiep)
import _bai56_viet_ngoai_le as _vnl  # noqa: E402
import _bai56_quet_cau as _qc  # noqa: E402

_kb = _qc.khoa_khai_bao()
_actual = {}
for _dp, _dn, _fns in os.walk(os.path.join(BACKEND, "app")):
    for _fn in sorted(_fns):
        if _fn.endswith(".py"):
            _p = os.path.join(_dp, _fn)
            _rel = os.path.relpath(_p, BACKEND).replace(os.sep, "/")
            # app/ai/groq_keys.py: file tam cuc bo (stub cho phep chay suite khi goi thieu file cua M1);
            # tren 113 file that ton tai va muc cua no da co trong danh sach — khong quet o day.
            if _rel != "app/ai/khung_tra_loi.py" and _rel != "app/ai/groq_keys.py":
                with open(_p, encoding="utf-8") as _fh:
                    _actual.update(_qc.quet(_fh.read(), _rel, _kb))
_new_keys = sorted(k for k in _actual if k not in _vnl.VIET_NGOAI_LE)
_stale_keys = sorted(k for k in _vnl.VIET_NGOAI_LE
               if "groq_keys" not in k[0] and _actual.get(k, 0) != _vnl.VIET_NGOAI_LE[k][0])
check("B I1: khong co chuoi Viet co dau moi ngoai danh sach (moi: %s)" % _new_keys[:6], not _new_keys)
check("B I2: danh sach khong het han / dung so (lech: %s)" % _stale_keys[:6], not _stale_keys)
check("B I1 ticket_adapter: _tools_doc + _ontology_doc moi ham 1, loai LOG",
      _vnl.VIET_NGOAI_LE.get(("app/planner/ticket_adapter.py", "_tools_doc")) == (1, "LOG")
      and _vnl.VIET_NGOAI_LE.get(("app/planner/ticket_adapter.py", "_ontology_doc")) == (1, "LOG")
      and _actual.get(("app/planner/ticket_adapter.py", "_tools_doc")) == 1
      and _actual.get(("app/planner/ticket_adapter.py", "_ontology_doc")) == 1)
check("B I2 tool_selector <module> = 27",
      _vnl.VIET_NGOAI_LE.get(("app/planner/tool_selector.py", "<module>")) == (27, "PR")
      and _actual.get(("app/planner/tool_selector.py", "<module>")) == 27)

# ---------------------------------------------------------------- C. cot line + NCC cua view ton
from app.adapters import supply_service as _ss  # noqa: E402

_wh = [{"material": {"code": "A", "name": "a"}, "currentQty": 9}]
_ln = [{"material": {"code": "A", "name": "a"}, "currentQty": 2},
       {"material": {"code": "C", "name": "c"}, "currentQty": 0}]
_sp = [{"material": {"code": "B", "name": "b"}, "currentQty": 4}]
_rows = _ss.SupplyService()._view_stock(_wh, _ln, _sp, "FAC01", "tồn trên line và nhà cung cấp")
_by = {r["material_code"]: r for r in _rows}
check("C _view_stock line+NCC (khong scope): du 3 ma, du 4 cot so luong", sorted(_by) == ["A", "B", "C"]
      and all({"stock_qty", "line_stock_qty", "supplier_stock_qty", "factory_stock_qty"} <= set(r)
              for r in _rows), _rows)
check("C _view_stock line+NCC (khong scope): gia tri dung (A line 2 / ton NM 11, B NCC 4)",
      _by.get("A", {}).get("line_stock_qty") == 2 and _by.get("A", {}).get("factory_stock_qty") == 11
      and _by.get("B", {}).get("supplier_stock_qty") == 4, _rows)
_rows_l = _ss.SupplyService()._view_stock(_wh, _ln, _sp, "FAC01", "tồn trên line và nhà cung cấp",
                                          scope={"nguon_ton": "line-stock-report"})
check("C _view_stock scope tren_line: chi A, chi cot kho + line",
      [r["material_code"] for r in _rows_l] == ["A"]
      and set(_rows_l[0]) == {"material_code", "material_name", "stock_qty", "line_stock_qty", "factoryCode"}
      and _rows_l[0]["line_stock_qty"] == 2, _rows_l)
_rows_s = _ss.SupplyService()._view_stock(_wh, _ln, _sp, "FAC01", "tồn trên line và nhà cung cấp",
                                          scope={"nguon_ton": "supplier-stock-report"})
check("C _view_stock scope ncc: chi B, chi cot NCC",
      [r["material_code"] for r in _rows_s] == ["B"]
      and set(_rows_s[0]) == {"material_code", "material_name", "supplier_stock_qty", "factoryCode"}
      and _rows_s[0]["supplier_stock_qty"] == 4, _rows_s)
_dw = [{"material_code": "A", "material_name": "a", "scope": "warehouse", "unit": "EA", "closing_qty": 9},
       {"material_code": "A", "material_name": "a", "scope": "line", "unit": "EA", "closing_qty": 2},
       {"material_code": "B", "material_name": "b", "scope": "supplier", "unit": "EA", "closing_qty": 4}]
_rows_dw = _ss.SupplyService()._view_stock_dw(_dw, "FAC01", "tồn trên line và nhà cung cấp")
_by_dw = {r["material_code"]: r for r in _rows_dw}
check("C _view_stock_dw line+NCC: A line 2, B NCC 4",
      _by_dw.get("A", {}).get("line_stock_qty") == 2
      and _by_dw.get("B", {}).get("supplier_stock_qty") == 4, _rows_dw)

# ---------------------------------------------------------------- D. decision probe B93 (live, chay trong tien trinh)
# test_b93_tester.py --probe dung _probe_main() roi sys.exit(0) truoc khi chay bo kiem (dong 324-326),
# nen chay no bang runpy trong tien trinh nay va bat SystemExit (cau noi chan tien trinh con).
_argv_cu = sys.argv
_buf = io.StringIO()
_kq = {}
try:
    sys.argv = [os.path.join(HERE, "test_b93_tester.py"), "--probe", ".",
                "nhap_vi_ok_u,iqc_vi_ok_u,sl_vi_ok_u,oee_vi_ok_u,ton_vi_ok_u"]
    with contextlib.redirect_stdout(_buf):
        try:
            runpy.run_path(os.path.join(HERE, "test_b93_tester.py"), run_name="__main__")
        except SystemExit as _e:  # noqa: BLE001 — _probe_main() goi sys.exit(0)
            check("D probe B93 ket thuc rc=0", _e.code == 0, repr(_e.code))
finally:
    sys.argv = _argv_cu
try:
    _dong = [x for x in _buf.getvalue().splitlines() if x.startswith("{")]
    _kq = json.loads(_dong[-1])["kq"] if _dong else {}
except Exception:  # noqa: BLE001
    _kq = {}
check("D probe B93 chay du 5 ca ok", len(_kq) == 5, sorted(_kq))
for _ten, _scope in (("nhap_vi_ok_u", {"loai_nhap": "PURCHASE"}),
                     ("iqc_vi_ok_u", {"loai_kiem_tra": "IQC"})):
    _dec = (json.loads((_kq.get(_ten) or {}).get("raw") or "{}") or {}).get("decision") or {}
    check("D %s: decision.filters._scope = %s" % (_ten, _scope),
          (_dec.get("filters") or {}).get("_scope") == _scope, _dec.get("filters"))
for _ten in ("sl_vi_ok_u", "oee_vi_ok_u"):
    _dec = (json.loads((_kq.get(_ten) or {}).get("raw") or "{}") or {}).get("decision") or {}
    check("D %s: decision.group_by = ['line']" % _ten, _dec.get("group_by") == ["line"], _dec.get("group_by"))

# ---------------------------------------------------------------- E. dong ℹ️ moi (V2)
from _khung_chung import drop_new_info_lines  # noqa: E402

_E_VI = ("**Sản lượng** · TMS · 01/09/2026 – 30/09/2026\n\nnhan xet gia\n\n"
         "ℹ️ TMS: Đã bỏ 3/3 lượt quét có ngày quét ngoài kỳ hỏi (MES có thể không lọc theo ngày quét).\n"
         "ℹ️ TMS: 3/3 lệnh sản xuất thiếu số kế hoạch, không tính.\n"
         "ℹ️ TMS: dừng line (sản xuất) — Đã loại 3 đoạn dừng không hợp lệ (âm hoặc dài hơn 24 giờ, 0 phút).\n"
         "ℹ️ TMS: 2 lượt quét có số lượng không đọc được, không tính.")
_E_EN = ("**Production** · TMS · 01/09/2026 – 30/09/2026\n\nnhan xet gia\n\n"
         "ℹ️ TMS: Dropped 3/3 scans dated outside the requested period (the MES may not be filtering by scan date).\n"
         "ℹ️ TMS: 3/3 production orders lack a readable plan quantity and were not counted.\n"
         "ℹ️ TMS: line (production) stops — Excluded 3 invalid stop segment(s) (negative or longer than 24 hours, 0 min).\n"
         "ℹ️ TMS: 2 scans have an unreadable quantity and were not counted.")
_E_KO = ("**생산량** · TMS · 01/09/2026 – 30/09/2026\n\nnhan xet gia\n\n"
         "ℹ️ TMS: 조회 기간 밖의 스캔일을 가진 스캔 3/3건을 제외했습니다 (MES가 스캔일로 필터링하지 않을 수 있습니다).\n"
         "ℹ️ TMS: 생산 오더 3/3건은 읽을 수 있는 계획 수량이 없어 계산하지 않았습니다.\n"
         "ℹ️ TMS: line(생산) 정지 — 유효하지 않은 정지 구간 3건을 제외했습니다 (음수이거나 24시간 초과, 0분).\n"
         "ℹ️ TMS: 수량을 읽을 수 없는 스캔 2건은 계산하지 않았습니다.")
for _ten, _txt, _giu in (("vi", _E_VI, "số lượng không đọc được"),
                        ("en", _E_EN, "unreadable quantity"),
                        ("ko", _E_KO, "수량을 읽을 수 없는 스캔")):
    _ra = drop_new_info_lines(_txt)
    check("E %s: bo ca ba dong ℹ️ moi" % _ten,
          "lượt quét có ngày quét ngoài kỳ hỏi" not in _ra and "scans dated outside" not in _ra
          and "조회 기간 밖의 스캔일" not in _ra and "thiếu số kế hoạch" not in _ra
          and "lack a readable plan quantity" not in _ra and "계획 수량이 없어" not in _ra
          and "đoạn dừng không hợp lệ" not in _ra and "invalid stop segment" not in _ra
          and "유효하지 않은 정지 구간" not in _ra, _ra[:200])
    check("E %s: dong ℹ️ khac giu nguyen" % _ten, _giu in _ra, _ra[:300])
    check("E %s: mo dau + nhan xet giu nguyen" % _ten,
          _ra.startswith(_txt.split("\n\n")[0]) and "nhan xet gia" in _ra, _ra[:120])
check("E khong co dong ℹ️ moi: tra nguyen chuoi",
      drop_new_info_lines("**Lỗi** · TMS\n\nKhông có lỗi nào.") == "**Lỗi** · TMS\n\nKhông có lỗi nào."
      and drop_new_info_lines("") == "" and drop_new_info_lines(None) is None
      and drop_new_info_lines(3) == 3)
check("E dong ℹ️ moi dung mot minh: het chuoi",
      drop_new_info_lines("ℹ️ TMS: 3/3 lệnh sản xuất thiếu số kế hoạch, không tính.") == "")

# ---------------------------------------------------------------- F. vong so [v] pha2 (V2)
# Dong cu dung dang cua ban cu (hang cua _view_stock voi scope tuong ung); vong so cua test_dw_reader_pha2
# phai suy dung scope do tu tap cot cua dong cu roi so y het (gia tri + thu tu) sau khi bo cot line + NCC.
def _pha2_so(a, wh, ln, sp, raw):
    _cot = set(a[0].keys()) if a else set()
    if "line_stock_qty" in _cot and "supplier_stock_qty" not in _cot:
        _scopes = ({"nguon_ton": "line-stock-report"},)
    elif "supplier_stock_qty" in _cot and "line_stock_qty" not in _cot:
        _scopes = ({"nguon_ton": "supplier-stock-report"},)
    elif a:
        _scopes = (None,)
    else:
        _scopes = ({"nguon_ton": "line-stock-report"}, {"nguon_ton": "supplier-stock-report"}, None)
    _a = [{k: v for k, v in r.items() if k not in ("line_stock_qty", "supplier_stock_qty")} for r in a]
    return any(_a == [{k: v for k, v in r.items() if k not in ("line_stock_qty", "supplier_stock_qty")}
                      for r in _ss.SupplyService()._view_stock(wh, ln, sp, "FAC01", raw, scope=_sc)]
               for _sc in _scopes)

_svc = _ss.SupplyService()
for _ten, _sc in (("line", {"nguon_ton": "line-stock-report"}),
                  ("ncc", {"nguon_ton": "supplier-stock-report"}), ("kho", None)):
    _a = _svc._view_stock(_wh, _ln, _sp, "FAC01", "tồn trên line và nhà cung cấp", scope=_sc)
    check("F pha2 [v] scope %s: so y het sau khi bo cot line+NCC" % _ten,
          _pha2_so(_a, _wh, _ln, _sp, "tồn trên line và nhà cung cấp"), _a)
check("F pha2 [v] dong cu rong: thu ca ba scope deu []", _pha2_so([], [], [], [], "tồn kho"))
check("F pha2 [v] dong cu sai gia tri: bao lech",
      not _pha2_so([dict(_svc._view_stock(_wh, _ln, _sp, "FAC01", "tồn kho")[0], stock_qty=9999)],
                   _wh, _ln, _sp, "tồn kho"))

# ---------------------------------------------------------------- G. anh xa khoa BAI 56 v5 (V2)
from app import columns as _columns  # noqa: E402


def _bai56_b2_b3(khoa_cu, khoa_moi, them, hang_cu, hang_moi):
    _map, _hong = {}, []
    for _k in khoa_cu:
        _m = _k if _k in khoa_moi else _columns.khoa_theo_nhan(_k, khoa_moi)
        if _m is None:
            _hong.append(_k)
        _map[_k] = _m
    _b2 = (not _hong and len(set(_map.values())) == len(_map)
           and set(khoa_moi) - set(_map.values()) <= set(them))
    _b3 = ([{k: v for k, v in r.items() if k not in them}
            for r in [{_map.get(k, k): v for k, v in row.items()} for row in hang_cu]] ==
           [{k: v for k, v in r.items() if k not in them} for r in hang_moi])
    return _b2, _b3, _hong

_G_NHAN = {"material_code": "Mã vật tư", "material_name": "Tên vật tư", "stock_qty": "Tồn kho",
           "line_stock_qty": "Tồn trên line", "supplier_stock_qty": "Tồn ở NCC",
           "factory_stock_qty": "Tồn tại nhà máy", "factoryCode": "Nhà máy"}
_G_STOCK_MOI = [{"material_code": "A", "material_name": "a", "stock_qty": 9, "line_stock_qty": 2,
                 "supplier_stock_qty": 0, "factory_stock_qty": 11, "factoryCode": "FAC01"}]
_G_STOCK_CU = [{_G_NHAN[k]: v for k, v in r.items() if k != "factory_stock_qty"} for r in _G_STOCK_MOI]
_b2, _b3, _hong = _bai56_b2_b3([k for r in _G_STOCK_CU for k in r], [k for r in _G_STOCK_MOI for k in r],
                               ("line_stock_qty", "supplier_stock_qty", "factory_stock_qty"),
                               _G_STOCK_CU, _G_STOCK_MOI)
check("G BAI56 stock_line_ncc: B2 moi khoa cu ra dung mot khoa moi", _b2, _hong)
check("G BAI56 stock_line_ncc: B3 hang bang nhau sau doi khoa + bo cot moi", _b3)
_G_COV_MOI = [{"material_code": "A", "material_name": "a", "material_type": "FG", "required_qty": 10,
               "stock_qty": 9, "line_stock_qty": 2, "available_qty": 11, "in_transit_qty": 0,
               "pending_receipt_qty": 0, "incoming_qty": 0, "eta": "", "shortage_qty": 0,
               "shortage_after_inbound_qty": 0, "after_period_qty": 0, "conclusion": "Đủ",
               "supplier_stock_qty": 0, "demand_source": "PO", "factoryCode": "FAC01"}]
_G_COV_NHAN = {"material_code": "Mã vật tư", "material_name": "Tên vật tư", "material_type": "Loại",
                "required_qty": "Cần dùng", "available_qty": "Khả dụng",
                "in_transit_qty": "Đang trên đường", "pending_receipt_qty": "Chờ nhập kho",
                "incoming_qty": "Sắp về", "eta": "ETA", "shortage_qty": "Thiếu",
                "shortage_after_inbound_qty": "Thiếu sau khi hàng về", "after_period_qty": "Về sau kỳ",
                "conclusion": "Kết luận", "demand_source": "Nguồn nhu cầu", "factoryCode": "Nhà máy"}
_G_COV_CU = [{_G_COV_NHAN[k]: v for k, v in r.items()
              if k not in ("stock_qty", "line_stock_qty", "supplier_stock_qty")} for r in _G_COV_MOI]
_b2, _b3, _hong = _bai56_b2_b3([k for r in _G_COV_CU for k in r], [k for r in _G_COV_MOI for k in r],
                               ("line_stock_qty", "supplier_stock_qty", "stock_qty"),
                               _G_COV_CU, _G_COV_MOI)
check("G BAI56 coverage_giao: B2 moi khoa cu ra dung mot khoa moi", _b2, _hong)
check("G BAI56 coverage_giao: B3 hang bang nhau sau doi khoa + bo cot moi", _b3)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
