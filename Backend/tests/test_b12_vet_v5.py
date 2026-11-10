# -*- coding: utf-8 -*-
"""B12-VET-V5 (GS E118 + Luat 10) — cum doi_tuong chi loai + chi dinh/so dem = o trong.

Goc loi (SR10-B166, do S2 tren dec725642f18, s2-b12v4-p3-do-1011): khung LLM
NGUYEN VAN cua luot noi tiep co doi_tuong [{loai: tram, nguyen_van: "1 tram"}]
(khong rong) nen co che V4 (chi dien khi o trong) khong chay -> hoi_lai [may],
missing_phrases {may: "1 tram"}.

Ky vong (de bai + GS E118, viet bang loi, khong chep ma san pham):
- Cum doi_tuong CHI gom [tu loai lay tu config] + [tu chi dinh / so dem theo
  ngon ngu, lay tu config] coi nhu o trong -> dien doi_tuong CUNG LOAI tu
  chu de du lieu (data topic).
- Du BON dieu kien moi dien: (1) LLM danh dau luot noi tiep; (2) cum chi gom
  tu loai + tu chi dinh/so dem; (3) cum khong chua ten rieng nao (bo giai
  khong the ra doi tuong cu the tu mot cum tran nhu vay — cum co ten rieng
  giu nguyen duong cu: goi y gan dung / hoi lai); (4) chu de du lieu co doi
  tuong CUNG LOAI (va tool doc cung entity voi chu de, luat V4 giu nguyen).
  Thieu mot dieu kien -> giu nguyen cum, hoi_lai nhu cu.
- Luat 10: khoa ngu canh moi cua V4 doi ten tieng Anh: data_topic;
  _topic_objects / _fill_objects_from_data_topic (kiem o muc hanh vi +
  khoa cache-only).

Chay: python tests/test_b12_vet_v5.py (tu Backend). Phai DO tren goc
(cum generic khong duoc dien; khoa data_topic chua duoc dung).
"""
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import context_manager as cm  # noqa: E402
from app.planner.hieu_cau import kiem_khung as _kk  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


TRAM_NV = [{"nguyen_van": "tram han leadwire", "loai": "tram"}]
CTX = {"factory_code": "TMS",
       "data_topic": {"last_entity": "serial_count", "doi_tuong": TRAM_NV}}
CAU_B166 = "vậy sản lượng của 1 trạm cũng không hỗ trợ hả ?"


def _obj(tool="dem_serial", tham_chieu=True, doi_tuong=None):
    # Khung dung hinh dang luot.jsonl cua phieu do s2-b12v4-p3-do-1011 (B166).
    return {"kind": "data", "tool": tool, "args": {},
            "khung": {"loai_cau": "data", "chu_the": "san_xuat",
                      "chi_so": ["so_luot_quet"], "doi_tuong": doi_tuong or [],
                      "tham_chieu_cau_truoc": tham_chieu,
                      "thoi_gian": {"kieu": "khong_co"}}}


GENERIC = [{"nguyen_van": "1 trạm", "loai": "tram"}]

# --- 1. Khung nguyen van B166: cum generic -> dien tu data topic --------------
_out = _kk(_obj(doi_tuong=GENERIC), CAU_B166, dict(CTX))
check("B166 nguyen van: '1 tram' -> dien tram cua chu de",
      bool(_out) and _out.get("doi_tuong") == TRAM_NV, _out)

# --- 2. Thieu tung dieu kien (2) -> giu nguyen cum, khong dien ----------------
_out = _kk(_obj(tham_chieu=False, doi_tuong=GENERIC), CAU_B166, dict(CTX))
check("khong phai luot noi tiep -> giu '1 tram'", bool(_out) and _out.get("doi_tuong") == GENERIC, _out)
_out = _kk(_obj(tool="ton_kho", doi_tuong=GENERIC), CAU_B166, dict(CTX))
check("chuyen chu de (tool khac entity) -> giu '1 tram'", bool(_out) and _out.get("doi_tuong") == GENERIC, _out)
_ctx_may = {"factory_code": "TMS",
            "data_topic": {"last_entity": "serial_count",
                           "doi_tuong": [{"nguyen_van": "may han leadwire", "loai": "may"}]}}
_out = _kk(_obj(doi_tuong=GENERIC), CAU_B166, dict(_ctx_may))
check("chu de khong co doi tuong CUNG LOAI -> giu '1 tram'", bool(_out) and _out.get("doi_tuong") == GENERIC, _out)
_out = _kk(_obj(doi_tuong=GENERIC), CAU_B166, {"factory_code": "TMS"})
check("khong co chu de -> giu '1 tram'", bool(_out) and _out.get("doi_tuong") == GENERIC, _out)

# --- 3. Cum co ten rieng: giu nguyen duong cu (khong thay am tham) ------------
_cau_ten = "san luong tram han final hom nay la bao nhieu ?"
_ten = [{"nguyen_van": "tram han final", "loai": "tram"}]
_out = _kk(_obj(doi_tuong=_ten), _cau_ten, dict(CTX))
check("tram khac co ten rieng -> giu nguyen, khong thay bang tram chu de",
      bool(_out) and _out.get("doi_tuong") == _ten, _out)
_cau_sai = "san luong tram han dong luc hom nay la bao nhieu ?"
_sai = [{"nguyen_van": "tram han dong luc", "loai": "tram"}]
_out = _kk(_obj(doi_tuong=_sai), _cau_sai, dict(CTX))
check("ten sai (khong co trong danh muc) -> giu nguyen van de duong goi y/hoi lai xu ly",
      bool(_out) and _out.get("doi_tuong") == _sai, _out)

# --- 4. Generic theo ngon ngu khac (tu loai + chi dinh tu config) -------------
_cau_en = "does 1 station not support it either ?"
_out = _kk(_obj(doi_tuong=[{"nguyen_van": "1 station", "loai": "tram"}]), _cau_en, dict(CTX))
check("en '1 station' -> dien tram cua chu de", bool(_out) and _out.get("doi_tuong") == TRAM_NV, _out)
_cau_en2 = "is the station supported ?"
_out = _kk(_obj(doi_tuong=[{"nguyen_van": "the station", "loai": "tram"}]), _cau_en2, dict(CTX))
check("en 'the station' -> dien tram cua chu de", bool(_out) and _out.get("doi_tuong") == TRAM_NV, _out)
_cau_ko = "이 스테이션도 지원하지 않나요 ?"
_out = _kk(_obj(doi_tuong=[{"nguyen_van": "이 스테이션", "loai": "tram"}]), _cau_ko, dict(CTX))
check("ko '이 스테이션' -> dien tram cua chu de", bool(_out) and _out.get("doi_tuong") == TRAM_NV, _out)
_cau_mot = "san luong cua mot tram thi sao ?"
_out = _kk(_obj(doi_tuong=[{"nguyen_van": "một trạm", "loai": "tram"}]), _cau_mot, dict(CTX))
check("vi 'một trạm' -> dien tram cua chu de", bool(_out) and _out.get("doi_tuong") == TRAM_NV, _out)

# --- 5. O trong van dien nhu V4; ten moi tieng Anh -----------------------------
_out = _kk(_obj(), CAU_B166, dict(CTX))
check("o doi_tuong trong (V4) van dien tu data topic", bool(_out) and _out.get("doi_tuong") == TRAM_NV, _out)
check("khoa ngu canh moi la data_topic (cache-only)", "data_topic" in cm._CACHE_ONLY_KEYS)
check("khong con khoa ngu canh tieng Viet cua V4", not any("chu_de" in k for k in cm._CACHE_ONLY_KEYS))
_t = cm.next_data_topic({}, {"loai": "data", "last_entity": "serial_count", "doi_tuong": TRAM_NV})
check("next_data_topic giu doi_tuong", _t.get("doi_tuong") == TRAM_NV, _t)
_ctx_fill = cm.fill_from_data_topic({"data_topic": _t, "last_scope_frame": {}})
check("fill_from_data_topic doc khoa data_topic", _ctx_fill.get("last_entity") == "serial_count", _ctx_fill)

print("B12_VET_V5: %d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
