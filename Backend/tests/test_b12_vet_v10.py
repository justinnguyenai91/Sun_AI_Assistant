# -*- coding: utf-8 -*-
"""B12-VET-V10 (GS E123) — khung hoi_lai tuong duong du_lieu + o doi_tuong rong.

Goc loi (do m3-b12v9-do-1011 tren 9711dcea1ce2, bct-SR10-B166): LLM tra
ticket hoi_lai nhung cong_cu=dem_serial, tham_chieu=cau_truoc,
doi_tuong=[], thieu=[doi_tuong]. Hai dau ra (du_lieu + doi_tuong rong) va
(hoi_lai + thieu [doi_tuong]) tuong duong, nhung _kiem_khung gap hoi_lai
(frame_kind None) thi tra None -> khong dien doi_tuong tu data topic ->
plan thieu [may].

Ky vong (de bai + GS E123, viet bang loi): chuan hoa CHI khi du 5 dieu
kien: (1) loai_cau hoi_lai; (2) tham_chieu cau_truoc; (3) cong_cu hop le
do LLM chon, giu nguyen; (4) thieu dung bang [doi_tuong]; (5) sau khi
dien E117/E118, doi_tuong khong rong (dien that tu data topic). Khong
dien duoc (khong chu de / khac entity / ten rieng / ten sai) -> hoi_lai
nhu cu (khung None).

Duong kiem: ticket ghi am NGUYEN VAN cua phieu do -> ticket_adapter
(to_legacy_obj) -> kiem_khung -> _validate (cac buoc select() dung de ra
plan). Chay: python tests/test_b12_vet_v10.py (tu Backend). Phai DO tren
goc (khung hoi_lai tra None).
"""
import copy
import io
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import tool_selector as ts  # noqa: E402
from app.planner.hieu_cau import kiem_khung as _kk  # noqa: E402
from app.planner.ticket_adapter import to_legacy_obj  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


CAU = "vậy sản lượng của 1 trạm cũng không hỗ trợ hả ?"
TRAM_NV = [{"nguyen_van": "trạm hàn leadwire", "loai": "tram"}]
CTX = {"factory_code": "TMS",
       "data_topic": {"last_entity": "serial_count", "doi_tuong": TRAM_NV}}

# Ticket LLM nguyen van cua luot B166 trong luot.jsonl phieu m3-b12v9-do-1011.
VERBATIM = ('{"loai_cau":"hoi_lai","cong_cu":"dem_serial","chi_so":["so_serial","so_luot_quet"],'
            '"y_dinh":"","nha_may":"","nha_may_nguyen_van":"",'
            '"thoi_gian":{"kieu":"khong_co","nguyen_van":"","don_vi":"","vi_tri":"","so_nguyen_van":"",'
            '"ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"","ket_thuc":"",'
            '"gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},'
            '"doi_tuong":[],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},'
            '"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},'
            '"tham_chieu":"cau_truoc","thieu":["doi_tuong"],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}')
TICKET = json.loads(VERBATIM)


def _khung(ticket, cau=CAU, ctx=None):
    legacy = to_legacy_obj(copy.deepcopy(ticket))
    return legacy, _kk(legacy, cau, dict(CTX) if ctx is None else ctx)


# --- 1. Nguyen van V9: hoi_lai du 5 dieu kien -> khung data co tram ---------
_legacy, _kh = _khung(TICKET)
check("nguyen van: khung khong con None", _kh is not None, _kh)
check("nguyen van: khung la data", bool(_kh) and _kh.get("kind") == "data", _kh)
check("nguyen van: doi_tuong dien tram cua chu de", bool(_kh) and _kh.get("doi_tuong") == TRAM_NV,
      (_kh or {}).get("doi_tuong"))
check("nguyen van: cong cu giu nguyen dem_serial", bool(_kh) and _kh.get("tool") == "dem_serial",
      (_kh or {}).get("tool"))
_plan = ts._validate(ts._normalize_llm_obj(_legacy), dict(CTX), _kh, CAU) if _kh else None
check("nguyen van: plan la du_lieu dem_serial",
      bool(_plan) and _plan.get("kind") == "data" and _plan.get("tool") == "dem_serial", _plan)
check("nguyen van: plan KHONG thieu [may]", bool(_plan) and "may" not in (_plan.get("missing") or []),
      (_plan or {}).get("missing"))

# --- 2. Cum generic o slot doi_tuong cung duoc dien (E118) -------------------
_t = copy.deepcopy(TICKET)
_t["doi_tuong"] = [{"loai": "tram", "nguyen_van": "1 trạm"}]
_, _kh = _khung(_t)
check("cum generic '1 tram': khung data co tram chu de",
      bool(_kh) and _kh.get("kind") == "data" and _kh.get("doi_tuong") == TRAM_NV, _kh)

# --- 3. Thieu tung dieu kien -> giu hoi_lai (khung None) ----------------------
_t = copy.deepcopy(TICKET)
_t["thieu"] = ["doi_tuong", "nha_may"]
_, _kh = _khung(_t)
check("thieu 2 o (them nha_may) -> giu hoi_lai", _kh is None, _kh)
_t = copy.deepcopy(TICKET)
_t["thieu"] = ["doi_tuong", "chu_de"]
_, _kh = _khung(_t)
check("thieu 2 o (them chu_de) -> giu hoi_lai", _kh is None, _kh)
_t = copy.deepcopy(TICKET)
_t["tham_chieu"] = "khong"
_, _kh = _khung(_t)
check("khong noi tiep cau truoc -> giu hoi_lai", _kh is None, _kh)
_t = copy.deepcopy(TICKET)
_t["cong_cu"] = "cong_cu_khong_ton_tai"
_, _kh = _khung(_t)
check("cong cu khong hop le -> giu hoi_lai", _kh is None, _kh)
_, _kh = _khung(TICKET, ctx={"factory_code": "TMS",
                             "data_topic": {"last_entity": "production", "doi_tuong": TRAM_NV}})
check("khac entity voi chu de -> giu hoi_lai", _kh is None, _kh)
_, _kh = _khung(TICKET, ctx={"factory_code": "TMS"})
check("khong co chu de du lieu -> giu hoi_lai", _kh is None, _kh)

# --- 3b. Muc helper: tung dieu kien 2/3/4 tu dung duoc ------------------------
from app.planner.hieu_cau import _object_only_clarify as _ooc  # noqa: E402

_lg = to_legacy_obj(copy.deepcopy(TICKET))
check("helper: nguyen van du dieu kien 2/3/4", _ooc(_lg, _lg.get("khung")) is True, _lg)
_lg2 = to_legacy_obj({**copy.deepcopy(TICKET), "tham_chieu": "khong"})
check("helper: thieu dieu kien 2 (tham_chieu) -> False", _ooc(_lg2, _lg2.get("khung")) is False)
_lg3 = to_legacy_obj({**copy.deepcopy(TICKET), "thieu": ["doi_tuong", "nha_may"]})
check("helper: thieu dieu kien 4 (thieu 2 o) -> False", _ooc(_lg3, _lg3.get("khung")) is False)
_lg4 = to_legacy_obj({**copy.deepcopy(TICKET), "cong_cu": "cong_cu_khong_ton_tai"})
check("helper: thieu dieu kien 3 (cong cu la) -> False", _ooc(_lg4, _lg4.get("khung")) is False)
_lg5 = to_legacy_obj({**copy.deepcopy(TICKET), "cong_cu": ""})
check("helper: khong co cong cu -> False", _ooc(_lg5, _lg5.get("khung")) is False)

# --- 3c. Khong tham_chieu nhung scope-follow-up tu dien duoc: van giu --------
_t = copy.deepcopy(TICKET)
_t["tham_chieu"] = "khong"
_t["chi_so"] = []
_ctx_scope = dict(CTX)
_ctx_scope["last_entity"] = "serial_count"
_, _kh = _khung(_t, ctx=_ctx_scope)
check("khong noi tiep (scope-follow-up dien duoc) -> van giu hoi_lai", _kh is None, _kh)

# --- 4. Ten rieng / ten sai trong slot: khong dien de -> giu hoi_lai ---------
_t = copy.deepcopy(TICKET)
_t["doi_tuong"] = [{"loai": "tram", "nguyen_van": "trạm hàn final"}]
_, _kh = _khung(_t, cau="vậy sản lượng của trạm hàn final cũng không hỗ trợ hả ?")
check("ten rieng trong slot -> giu hoi_lai", _kh is None, _kh)
_t = copy.deepcopy(TICKET)
_t["doi_tuong"] = [{"loai": "tram", "nguyen_van": "trạm hàn động lực"}]
_, _kh = _khung(_t, cau="vậy sản lượng của trạm hàn động lực cũng không hỗ trợ hả ?")
check("ten sai trong slot -> giu hoi_lai", _kh is None, _kh)

# --- 5. Dieu kien 1: loai_cau khac hoi_lai khong bi doi -----------------------
_t = copy.deepcopy(TICKET)
_t["loai_cau"] = "khai_niem"
_, _kh = _khung(_t)
check("khai_niem khong thanh data", _kh is None or _kh.get("kind") != "data", _kh)
_t = copy.deepcopy(TICKET)
_t["loai_cau"] = "du_lieu"
_, _kh = _khung(_t)
check("du_lieu + doi_tuong rong van dien nhu cu (tuong duong)",
      bool(_kh) and _kh.get("kind") == "data" and _kh.get("doi_tuong") == TRAM_NV, _kh)

print("B12_VET_V10: %d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
