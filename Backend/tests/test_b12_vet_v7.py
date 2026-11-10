# -*- coding: utf-8 -*-
"""B12-VET-V7 — SR10-B166: lop thu hai tren DUONG CHAM (ts.select).

Goc loi (S2 LAP 3 tren 14e9636e, phieu s2-b12v6-b166-l3-1011: 0/3): ca 3 lap
khung LLM du_lieu dem_serial, tham_chieu cau_truoc (lap 2 con ghi dung
doi_tuong tram cu) — plan van missing [may], missing_phrases {may: "1 tram"},
plan.khung KHONG co doi_tuong. Cho mat doi_tuong:
- Luot danh muc (entity catalogue) ghi de data_topic.last_entity thanh
  "catalogue" qua next_data_topic -> buoc dien o kiem_khung doi entity
  khac -> khong dien (extract cua app co luat catalogue khong phai luot
  du lieu, next_data_topic thi khong).
- Lap 2: doi_tuong LLM ghi bi _doi_tuong bo vi khong phai chuoi con cua
  cau noi tiep -> chi con duong dien tu chu de (bi chan o tren).
- O _validate, frame khong doi_tuong nen _one_unnamed_item_in_question
  quet chu cau hoi thanh missing; buoc nay khong ap E118.

Test nay phat lai DUNG duong cham: ts.select tung luot, ngu canh duy tri
bang chinh cac ham thuan cua context_manager (fill_from_data_topic,
next_data_topic, next_scope_frame — bo cham goi cung cac ham nay), khung
LLM la NGUYEN VAN 3 lap cua phieu do (LAPS o duoi). Tren goc phai DO ca 3
lap o B166 (missing [may], khung khong doi_tuong).

Ky vong sau sua:
- B166 ca 3 lap: plan KHONG missing [may], plan.khung co doi_tuong tram
  cua chu de; cac luot truoc giu nguyen hanh vi (missing nhu goc).
- Hoi thoai doi chu de: luot noi tiep dien tram MOI, khong keo tram cu.
- Khong phai luot noi tiep + cum generic -> giu missing nhu cu.
- Ten that / ten sai trong khung: giu nguyen, khong thay bang tram chu de.
- next_data_topic: luot catalogue khong doi entity cua chu de.

Chay: python tests/test_b12_vet_v7.py (tu Backend).
"""
import asyncio
import io
import json as _json
import os
import sys
import types as _types

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

for _k, _v in {"BACKEND": "groq", "API_KEYS": "k", "RATE_LIMIT": "100000",
               "ALLOW_ORIGINS": "http://localhost", "TOOL_SCHEMA_ENABLED": "true",
               "DW_READ_ENABLED": "false"}.items():
    os.environ[_k] = _v

try:
    import app.ai.groq_keys as _gk
except Exception:
    _gk = _types.ModuleType("app.ai.groq_keys")
    sys.modules["app.ai.groq_keys"] = _gk

_CUR = {"frame": "{}"}


async def _fake_chat(payload, timeout=None):
    return {"choices": [{"message": {"content": _CUR["frame"]}, "finish_reason": "stop"}]}


_gk.chat_async = _fake_chat
_gk.has_keys = lambda: True
_gk.soonest_wait = lambda: 0.0

from app.planner import context_manager as cm  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
try:
    from app.planner.hieu_cau import fill_frame_from_data_topic as _fill_frame  # noqa: E402
except ImportError:  # goc chua co helper lop validate -> hanh vi goc (khong dien)
    def _fill_frame(frame, ctx):
        return frame

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def _fold(s):
    import unicodedata
    s = unicodedata.normalize("NFD", str(s or "")).replace("\u0111", "d").replace("\u0110", "D")
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


TRAM = "tram han leadwire"

LAPS = {'0': [['bct-SR05-A069', 'Sáng giờ có bao nhiêu serial đi qua trạm hàn leadwire rồi ?', '{"loai_cau":"du_lieu","cong_cu":"dem_serial","chi_so":["so_serial"],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"trong_ngay","nguyen_van":"Sáng giờ","don_vi":"","vi_tri":"nay","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"dau_ngay_lam_viec","ket_thuc":"bay_gio","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[{"loai":"tram","nguyen_van":"trạm hàn leadwire"}],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"khong","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}'], ['bct-SR10-B159', 'thế sáng giờ sản lượng trạm hàn leadwire là bao nhiêu ?', '{"loai_cau":"du_lieu","cong_cu":"dem_serial","chi_so":["so_serial"],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"trong_ngay","nguyen_van":"sáng giờ","don_vi":"","vi_tri":"nay","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"dau_ca","ket_thuc":"bay_gio","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[{"loai":"tram","nguyen_van":"trạm hàn leadwire"}],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"cau_truoc","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}'], ['bct-NT08-B160', 'sáng giờ', '{"loai_cau":"du_lieu","cong_cu":"dem_serial","chi_so":[],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"trong_ngay","nguyen_van":"sáng giờ","don_vi":"","vi_tri":"nay","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"dau_ca","ket_thuc":"bay_gio","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"cau_truoc","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}'], ['bct-SR10-B162', 'sản lượng trạm hàn leadwire hôm nay là bao nhiêu ?', '{"loai_cau":"du_lieu","cong_cu":"dem_serial","chi_so":["so_serial"],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"trong_ngay","nguyen_van":"hôm nay","don_vi":"","vi_tri":"nay","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"","ket_thuc":"","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[{"loai":"tram","nguyen_van":"trạm hàn leadwire"}],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"cau_truoc","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}'], ['bct-SR12-B163', 'trạm hàn leadwire này của line nào ?', '{"loai_cau":"du_lieu","cong_cu":"danh_muc","chi_so":[],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"khong_co","nguyen_van":"","don_vi":"","vi_tri":"","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"","ket_thuc":"","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[{"loai":"tram","nguyen_van":"trạm hàn leadwire"}],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"cau_truoc","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}'], ['bct-CT06-B164', 'Bạn có hiểu từ "sáng giờ" là chỉ thời gian nao ko ?', '{"loai_cau":"khai_niem","cong_cu":"","chi_so":[],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"khong_co","nguyen_van":"","don_vi":"","vi_tri":"","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"","ket_thuc":"","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"khong","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[{"nguyen_van":"sáng giờ","loai":"ky"}]}'], ['bct-CT02-B165', 'bạn có hỗ trợ đếm số serial ko ?', '{"loai_cau":"huong_dan","cong_cu":"dem_serial","chi_so":[],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"khong_co","nguyen_van":"","don_vi":"","vi_tri":"","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"","ket_thuc":"","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"khong","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}'], ['bct-SR10-B166', 'vậy sản lượng của 1 trạm cũng không hỗ trợ hả ?', '{"loai_cau":"du_lieu","cong_cu":"dem_serial","chi_so":["so_luot_quet"],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"khong_co","nguyen_van":"","don_vi":"","vi_tri":"","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"","ket_thuc":"","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"cau_truoc","thieu":["doi_tuong"],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}']], '1': [['bct-SR05-A069', 'Sáng giờ có bao nhiêu serial đi qua trạm hàn leadwire rồi ?', '{"loai_cau":"du_lieu","cong_cu":"dem_serial","chi_so":["so_serial"],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"trong_ngay","nguyen_van":"Sáng giờ","don_vi":"","vi_tri":"nay","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"dau_ngay_lam_viec","ket_thuc":"bay_gio","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[{"loai":"tram","nguyen_van":"trạm hàn leadwire"}],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"khong","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}'], ['bct-SR10-B159', 'thế sáng giờ sản lượng trạm hàn leadwire là bao nhiêu ?', '{"loai_cau":"du_lieu","cong_cu":"dem_serial","chi_so":["so_serial"],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"trong_ngay","nguyen_van":"sáng giờ","don_vi":"","vi_tri":"nay","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"dau_ca","ket_thuc":"bay_gio","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[{"loai":"tram","nguyen_van":"trạm hàn leadwire"}],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"cau_truoc","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}'], ['bct-NT08-B160', 'sáng giờ', '{"loai_cau":"du_lieu","cong_cu":"dem_serial","chi_so":["so_serial","so_luot_quet"],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"trong_ngay","nguyen_van":"sáng giờ","don_vi":"","vi_tri":"nay","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"dau_ca","ket_thuc":"bay_gio","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"cau_truoc","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}'], ['bct-SR10-B162', 'sản lượng trạm hàn leadwire hôm nay là bao nhiêu ?', '{"loai_cau":"du_lieu","cong_cu":"dem_serial","chi_so":["so_serial"],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"ky_lich","nguyen_van":"hôm nay","don_vi":"ngay","vi_tri":"nay","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"","ket_thuc":"","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[{"loai":"tram","nguyen_van":"trạm hàn leadwire"}],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"khong","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}'], ['bct-SR12-B163', 'trạm hàn leadwire này của line nào ?', '{"loai_cau":"du_lieu","cong_cu":"danh_muc","chi_so":[],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"khong_co","nguyen_van":"","don_vi":"","vi_tri":"","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"","ket_thuc":"","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[{"loai":"tram","nguyen_van":"trạm hàn leadwire"}],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"cau_truoc","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}'], ['bct-CT06-B164', 'Bạn có hiểu từ "sáng giờ" là chỉ thời gian nao ko ?', '{"loai_cau":"khai_niem","cong_cu":"","chi_so":[],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"khong_co","nguyen_van":"","don_vi":"","vi_tri":"","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"","ket_thuc":"","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"khong","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}'], ['bct-CT02-B165', 'bạn có hỗ trợ đếm số serial ko ?', '{"loai_cau":"huong_dan","cong_cu":"dem_serial","chi_so":["so_serial"],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"khong_co","nguyen_van":"","don_vi":"","vi_tri":"","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"","ket_thuc":"","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"khong","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}'], ['bct-SR10-B166', 'vậy sản lượng của 1 trạm cũng không hỗ trợ hả ?', '{"loai_cau":"du_lieu","cong_cu":"dem_serial","chi_so":["so_serial"],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"khong_co","nguyen_van":"","don_vi":"","vi_tri":"","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"","ket_thuc":"","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[{"loai":"tram","nguyen_van":"trạm hàn leadwire"}],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"cau_truoc","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}']], '2': [['bct-SR05-A069', 'Sáng giờ có bao nhiêu serial đi qua trạm hàn leadwire rồi ?', '{"loai_cau":"du_lieu","cong_cu":"dem_serial","chi_so":["so_serial","so_luot_quet"],"y_dinh":"theo_doi","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"trong_ngay","nguyen_van":"Sáng giờ","don_vi":"","vi_tri":"nay","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"dau_ngay_lam_viec","ket_thuc":"bay_gio","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[{"loai":"tram","nguyen_van":"trạm hàn leadwire"}],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"khong","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}'], ['bct-SR10-B159', 'thế sáng giờ sản lượng trạm hàn leadwire là bao nhiêu ?', '{"loai_cau":"du_lieu","cong_cu":"dem_serial","chi_so":["so_serial"],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"trong_ngay","nguyen_van":"sáng giờ","don_vi":"","vi_tri":"nay","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"dau_ca","ket_thuc":"bay_gio","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[{"loai":"tram","nguyen_van":"trạm hàn leadwire"}],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"cau_truoc","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}'], ['bct-NT08-B160', 'sáng giờ', '{"loai_cau":"du_lieu","cong_cu":"dem_serial","chi_so":["so_serial"],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"trong_ngay","nguyen_van":"sáng giờ","don_vi":"","vi_tri":"nay","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"dau_ca","ket_thuc":"bay_gio","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"cau_truoc","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}'], ['bct-SR10-B162', 'sản lượng trạm hàn leadwire hôm nay là bao nhiêu ?', '{"loai_cau":"du_lieu","cong_cu":"dem_serial","chi_so":["so_serial"],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"ky_lich","nguyen_van":"hôm nay","don_vi":"ngay","vi_tri":"nay","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"","ket_thuc":"","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[{"loai":"tram","nguyen_van":"trạm hàn leadwire"}],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"cau_truoc","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}'], ['bct-SR12-B163', 'trạm hàn leadwire này của line nào ?', '{"loai_cau":"du_lieu","cong_cu":"danh_muc","chi_so":[],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"khong_co","nguyen_van":"","don_vi":"","vi_tri":"","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"","ket_thuc":"","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[{"loai":"tram","nguyen_van":"trạm hàn leadwire"}],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"cau_truoc","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}'], ['bct-CT06-B164', 'Bạn có hiểu từ "sáng giờ" là chỉ thời gian nao ko ?', '{"loai_cau":"khai_niem","cong_cu":"","chi_so":[],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"khong_co","nguyen_van":"","don_vi":"","vi_tri":"","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"","ket_thuc":"","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"khong","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[{"nguyen_van":"sáng giờ","loai":"ky"}]}'], ['bct-CT02-B165', 'bạn có hỗ trợ đếm số serial ko ?', '{"loai_cau":"du_lieu","cong_cu":"dem_serial","chi_so":["so_serial"],"y_dinh":"","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"khong_co","nguyen_van":"","don_vi":"","vi_tri":"","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"","ket_thuc":"","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"cau_truoc","thieu":[],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}'], ['bct-SR10-B166', 'vậy sản lượng của 1 trạm cũng không hỗ trợ hả ?', '{"loai_cau":"du_lieu","cong_cu":"dem_serial","chi_so":["so_serial","so_luot_quet"],"y_dinh":"khac","nha_may":"","nha_may_nguyen_van":"","thoi_gian":{"kieu":"khong_co","nguyen_van":"","don_vi":"","vi_tri":"","so_nguyen_van":"","ngay_nguyen_van":"","thang_nguyen_van":"","nam_nguyen_van":"","bat_dau":"","ket_thuc":"","gio_bat_dau_nguyen_van":"","gio_ket_thuc_nguyen_van":"","ca_nguyen_van":"","tu_nguyen_van":"","den_nguyen_van":""},"doi_tuong":[],"pham_vi":[],"chia_theo":[],"sap_xep":{"chieu":"","so_luong_nguyen_van":""},"phep_tinh":{"loai":"","muc_tieu_nguyen_van":""},"hien_thi":{"ten_ma":"","bieu_do":"","an_cot":[]},"tham_chieu":"cau_truoc","thieu":["doi_tuong"],"nguong":{"che_do":"","nguyen_van":[]},"chua_hieu":[]}']]}


async def _play(lap):
    topic = {}
    scope = {}
    last_entity = None
    plans = {}
    for tid, cau, llm in lap:
        _CUR["frame"] = llm
        ctx = {"factory_code": "TMS", "data_topic": topic,
               "last_scope_frame": scope, "history": []}
        if last_entity:
            ctx["last_entity"] = last_entity
        ctx = cm.fill_from_data_topic(ctx)
        plan = await ts.select(cau, ctx)
        plans[tid] = plan
        frame = ts.khung_luot() or {}
        kind = (plan or {}).get("kind")
        if kind == "data":
            last_entity = (plan or {}).get("entity") or last_entity
            topic = cm.next_data_topic(topic, {
                "loai": "data", "last_entity": last_entity,
                "doi_tuong": frame.get("doi_tuong"),
                "pham_vi": (cm.slim_frame_for_inheritance(frame) or {}).get("pham_vi")})
            scope = cm.next_scope_frame(scope, frame, "data")
        else:
            scope = cm.next_scope_frame(scope, frame, kind or "chat")
    return plans, topic


async def _main():
    for lap_no in ("0", "1", "2"):
        plans, topic = await _play(LAPS[lap_no])
        p = plans.get("bct-SR10-B166") or {}
        kh = p.get("khung") or {}
        check("lap %s B166: KHONG missing [may]" % lap_no,
              "may" not in (p.get("missing") or []), p.get("missing"))
        check("lap %s B166: khung co tram cua chu de" % lap_no,
              any(_fold(i.get("nguyen_van")) == TRAM for i in (kh.get("doi_tuong") or []) if isinstance(i, dict)),
              kh.get("doi_tuong"))
        check("lap %s: chu de cuoi giu tram + entity serial_count" % lap_no,
              topic.get("last_entity") == "serial_count" and
              any(_fold(i.get("nguyen_van")) == TRAM for i in (topic.get("doi_tuong") or []) if isinstance(i, dict)),
              topic)
        check("lap %s: A069/B160/B165 khong missing may" % lap_no,
              all("may" not in ((plans.get(t) or {}).get("missing") or [])
                  for t in ("bct-SR05-A069", "bct-NT08-B160")),
              {t: (plans.get(t) or {}).get("missing") for t in plans})
    # Doi chu de: dien tram MOI
    conv = [
        ("q1", "Sáng giờ có bao nhiêu serial đi qua trạm sấy rồi?",
         _json.dumps({"loai_cau": "du_lieu", "cong_cu": "dem_serial", "chi_so": ["so_serial"],
                      "thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "Sáng giờ", "vi_tri": "nay", "bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
                      "doi_tuong": [{"loai": "tram", "nguyen_van": "trạm sấy"}], "tham_chieu": "khong", "thieu": []}, ensure_ascii=False)),
        ("q2", "sản lượng trạm hàn leadwire hôm nay là bao nhiêu?",
         _json.dumps({"loai_cau": "du_lieu", "cong_cu": "dem_serial", "chi_so": ["so_serial"],
                      "thoi_gian": {"kieu": "ky_lich", "nguyen_van": "hôm nay", "don_vi": "ngay", "vi_tri": "nay"},
                      "doi_tuong": [{"loai": "tram", "nguyen_van": "trạm hàn leadwire"}], "tham_chieu": "khong", "thieu": []}, ensure_ascii=False)),
        ("q3", "sáng giờ",
         _json.dumps({"loai_cau": "du_lieu", "cong_cu": "dem_serial", "chi_so": ["so_serial"],
                      "thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "sáng giờ", "vi_tri": "nay", "bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
                      "doi_tuong": [], "tham_chieu": "cau_truoc", "thieu": ["doi_tuong"]}, ensure_ascii=False)),
    ]
    plans, topic = await _play(conv)
    kh3 = (plans.get("q3") or {}).get("khung") or {}
    check("doi chu de: luot noi tiep dien tram MOI (han leadwire), khong keo tram say",
          any(_fold(i.get("nguyen_van")) == TRAM for i in (kh3.get("doi_tuong") or []) if isinstance(i, dict)),
          kh3.get("doi_tuong"))
    kh2 = (plans.get("q2") or {}).get("khung") or {}
    check("doi chu de: luot ten that giu tram cua chinh no",
          any(_fold(i.get("nguyen_van")) == TRAM for i in (kh2.get("doi_tuong") or []) if isinstance(i, dict)),
          kh2.get("doi_tuong"))


async def _main2():
    # Khung den validate ma KHONG qua kiem_khung (luot dung san): lop thu
    # hai phai tu dien doi tuong chu de vao frame cua buoc kiem.
    obj = {"kind": "data", "tool": "dem_serial", "args": {}, "missing": ["doi_tuong"]}
    khung = {"kind": "data", "chu_the": "san_xuat", "tool": "dem_serial", "args": {},
             "tham_chieu_cau_truoc": True, "chi_so": ["so_serial"],
             "thoi_gian": {"kieu": "khong_co"}}
    ctx = {"factory_code": "TMS", "history": [], "data_topic": {
        "last_entity": "serial_count",
        "doi_tuong": [{"nguyen_van": "tram han leadwire", "loai": "tram"}]}}
    plan = await ts.select("vay san luong cua 1 tram cung khong ho tro ha ?", ctx,
                           luot={"obj": obj, "khung": khung, "loi": None})
    check("validate (luot dung san): KHONG missing [may]",
          "may" not in ((plan or {}).get("missing") or []), (plan or {}).get("missing"))
    kh = (plan or {}).get("khung") or {}
    check("validate (luot dung san): khung co tram cua chu de",
          any(_fold(i.get("nguyen_van")) == TRAM for i in (kh.get("doi_tuong") or []) if isinstance(i, dict)),
          kh.get("doi_tuong"))


asyncio.run(_main())
asyncio.run(_main2())

# --- Lop validate truc tiep: helper dien / khong dien dung dieu kien E118 ---
_CTX_CAT = {"factory_code": "TMS", "data_topic": {
    "last_entity": "catalogue",
    "doi_tuong": [{"nguyen_van": "tram han leadwire", "loai": "tram"}]}}
_F = {"kind": "data", "tool": "dem_serial", "chi_so": ["so_luot_quet"],
      "tham_chieu_cau_truoc": True, "doi_tuong": [{"nguyen_van": "1 trạm", "loai": "tram"}]}
_out = _fill_frame(dict(_F), dict(_CTX_CAT))
check("validate: cum generic + noi tiep + topic (entity catalogue) -> dien tram chu de",
      (_out or {}).get("doi_tuong") == [{"nguyen_van": "tram han leadwire", "loai": "tram"}], _out)
_F2 = dict(_F); _F2["tham_chieu_cau_truoc"] = False
_out = _fill_frame(_F2, dict(_CTX_CAT))
check("validate: khong phai noi tiep -> giu cum generic",
      (_out or {}).get("doi_tuong") == [{"nguyen_van": "1 trạm", "loai": "tram"}], _out)
_F3 = dict(_F); _F3["doi_tuong"] = [{"nguyen_van": "tram han dong luc", "loai": "tram"}]
_out = _fill_frame(_F3, dict(_CTX_CAT))
check("validate: ten sai (co ten rieng) -> giu nguyen, khong thay bang chu de",
      (_out or {}).get("doi_tuong") == [{"nguyen_van": "tram han dong luc", "loai": "tram"}], _out)
_CTX_KHAC = {"factory_code": "TMS", "data_topic": {
    "last_entity": "inventory", "doi_tuong": [{"nguyen_van": "tram han leadwire", "loai": "tram"}]}}
_out = _fill_frame(dict(_F), dict(_CTX_KHAC))
check("validate: topic khac entity -> giu cum generic",
      (_out or {}).get("doi_tuong") == [{"nguyen_van": "1 trạm", "loai": "tram"}], _out)

# --- next_data_topic: luot catalogue khong doi entity chu de -----------------
_T0 = {"last_entity": "serial_count", "doi_tuong": [{"nguyen_van": "tram han leadwire", "loai": "tram"}]}
_T1 = cm.next_data_topic(_T0, {"loai": "data", "last_entity": "catalogue",
                               "doi_tuong": [{"nguyen_van": "tram han leadwire", "loai": "tram"}]})
check("next_data_topic: luot catalogue giu nguyen chu de", _T1 == _T0, _T1)
_T2 = cm.next_data_topic(_T0, {"loai": "data", "last_entity": "inventory", "doi_tuong": []})
check("next_data_topic: luot du lieu that van doi entity nhu cu", _T2.get("last_entity") == "inventory", _T2)

print("B12_VET_V7: %d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
