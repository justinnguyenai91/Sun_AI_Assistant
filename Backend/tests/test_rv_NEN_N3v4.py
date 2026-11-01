# -*- coding: utf-8 -*-
"""MUSE-R-NEN-N3v4 — test cham cheo (reviewer M2, chi them file nay).

Kiem hanh vi ma bai M1 khong liet ke day du: chuan_bi_gop phai de MOI loai
loi khai bao trong LOI_KHAI_BAO noi len (khong chi TokenHong), loi thuong
phai giu danh_muc = [] NHUNG co ghi chu toi duoc nguoi dung o ca 3 ngon ngu
(vi/en/ko), loi khong phai khai bao khong duoc noi len, va khi chi muc da
co san ma line thi nap_danh_muc_ma khong duoc goi toi.
Ky vong lay tu de-bai NEN-N3v4 + dinh nghia LOI_KHAI_BAO: noi len / giu
hanh vi + co ghi chu. Khong chep bang hay regex cua san pham; ngon ngu
chi nhan dien bang tu chung (danh muc / list) va bang chu Hangul.
Tren ma TRUOC (goc) bo nay phai DO: cac loi khai bao bi nuot, ghi chu
khong co. Tren ma SAU cua M1 bo nay phai XANH.
"""
import asyncio
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
from app.adapters import data_notes  # noqa: E402
from app.adapters.auth_plan import CanDangNhapMes, ChuaKhaiNguoiHoi, TronNguoiHoi  # noqa: E402
from app.adapters.mes_token import TokenHong  # noqa: E402
from app.planner import nhieu_line_noi as nn  # noqa: E402
fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("  SAI:", name, info)


def co_hangul(s):
    return any(0xAC00 <= ord(c) <= 0xD7A3 for c in s)


async def _nap_pk(_fc):
    return []


def _chay(nap_ma, cm=None):
    goc = (nn.nl.tim_cac_line, nn.ten_goi_map.tim_ten_goi, nn.ten_goi_map._load,
           nn.nap_danh_muc_line_pk, nn.nl.anh_xa_pk, nn.tt.nap_danh_muc_ma)
    nn.nl.tim_cac_line = lambda s, fc, cm2, khac: {"lines": ["CA01", "RA01"], "hoi_lai": []}
    nn.ten_goi_map.tim_ten_goi = lambda text, fc, chon=None: {}
    nn.ten_goi_map._load = lambda: {}
    nn.nap_danh_muc_line_pk = _nap_pk
    nn.nl.anh_xa_pk = lambda lines, fc, dm: {"pk": {}, "hoi_lai": []}
    nn.tt.nap_danh_muc_ma = nap_ma
    try:
        return asyncio.run(nn.chuan_bi_gop("CA01 va RA01", "FAC01", cm if cm is not None else {}, None, None, "vi")), None
    except BaseException as e:  # noqa: BLE001 - test can bat ca CancelledError
        return None, e
    finally:
        (nn.nl.tim_cac_line, nn.ten_goi_map.tim_ten_goi, nn.ten_goi_map._load,
         nn.nap_danh_muc_line_pk, nn.nl.anh_xa_pk, nn.tt.nap_danh_muc_ma) = goc


def _nem(loai):
    async def _f(_fc):
        raise loai()
    return _f


# 1) Moi loai LOI_KHAI_BAO deu noi len, khong tra ket qua
for ten, loai in (("can-dang-nhap", CanDangNhapMes), ("chua-khai", ChuaKhaiNguoiHoi),
                  ("tron-nguoi-hoi", TronNguoiHoi), ("token-hong", TokenHong)):
    kq, loi = _chay(_nem(loai))
    check(ten + "-noi-len", isinstance(loi, loai), repr(loi))
    check(ten + "-khong-tra-kq", kq is None, repr(kq))
# 2) Loi mang: giu lines + danh_muc = [], ghi chu toi duoc ca 3 ngon ngu
data_notes.begin()


async def _nem_mang(_fc):
    raise ConnectionError("mang hong")


kq, loi = _chay(_nem_mang)
check("mang-khong-loi", loi is None, repr(loi))
check("mang-giu-lines", isinstance(kq, dict) and kq.get("lines") == ["CA01", "RA01"], repr(kq))
check("mang-danh-muc-rong", isinstance(kq, dict) and kq.get("danh_muc") == [], repr(kq))
vi_w = " ".join(data_notes.warnings(True, False, lang="vi"))
en_w = " ".join(data_notes.warnings(False, False, lang="en"))
ko_w = " ".join(data_notes.warnings(False, False, lang="ko"))
check("mang-ghi-chu-vi", "danh m\u1ee5c" in vi_w, vi_w)
check("mang-ghi-chu-en", "list" in en_w and "danh m\u1ee5c" not in en_w, en_w)
check("mang-ghi-chu-ko", co_hangul(ko_w) and "danh m\u1ee5c" not in ko_w, ko_w)
# 3) Loi RuntimeError thuong (khong phai khai bao) van bi nuot + co ghi chu
data_notes.begin()


async def _nem_runtime(_fc):
    raise RuntimeError("loi thuong")


kq, loi = _chay(_nem_runtime)
check("runtime-thuong-khong-noi-len", loi is None and isinstance(kq, dict) and kq.get("danh_muc") == [], repr((kq, loi)))
check("runtime-thuong-co-ghi-chu", len(data_notes.snapshot().get("notes") or []) >= 1, repr(data_notes.snapshot()))
# 4) Loi khai bao noi len thi KHONG de lai ghi chu danh muc
data_notes.begin()
kq, loi = _chay(_nem(TokenHong))
check("loi-khai-bao-khong-ghi-chu", isinstance(loi, TokenHong) and (data_notes.snapshot().get("notes") or []) == [], repr(data_notes.snapshot()))
# 5) Chi muc da co san ma line: khong goi nap, loi cua nap khong anh huong
cm_san = {"theo_khoa": {"k1": {"line": ["CA01", "RA01"]}}}
kq, loi = _chay(_nem(TokenHong), cm=cm_san)
check("cm-san-khong-loi", loi is None, repr(loi))
check("cm-san-danh-muc", isinstance(kq, dict) and kq.get("danh_muc") == ["CA01", "RA01"], repr(kq))
print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
