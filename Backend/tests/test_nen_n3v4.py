# -*- coding: utf-8 -*-
"""MUSE-NEN-N3v4 — chuan_bi_gop khong duoc nuot loi khai bao cua nap_danh_muc_ma.

De-bai: nap_danh_muc_ma nem TokenHong thi chuan_bi_gop phai de loi noi len
(BAI 54 R4); nem loi mang thi giu danh_muc = [] NHUNG phai de lai ghi chu
qua data_notes (chu lay tu khung_tra_loi, khong chuoi cung o tang nay).
Test chi stub cac ham cham DB/mang va ham tim line (de dua cau toi dung
nhanh can kiem), khong chep bang hay regex cua san pham; ky vong lay tu
de-bai: noi len / giu hanh vi + co ghi chu noi ve danh muc.
"""
import asyncio
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
from app.adapters import data_notes  # noqa: E402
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


def _chay(nap_ma):
    """Chay chuan_bi_gop voi cac ham cham DB/mang da stub; tra (ket_qua, loi)."""
    goc = (nn.nl.tim_cac_line, nn.ten_goi_map.tim_ten_goi, nn.ten_goi_map._load,
           nn.nap_danh_muc_line_pk, nn.nl.anh_xa_pk, nn.tt.nap_danh_muc_ma)
    nn.nl.tim_cac_line = lambda s, fc, cm, khac: {"lines": ["CA01", "RA01"], "hoi_lai": []}
    nn.ten_goi_map.tim_ten_goi = lambda text, fc, chon=None: {}
    nn.ten_goi_map._load = lambda: {}
    nn.nap_danh_muc_line_pk = _nap_pk
    nn.nl.anh_xa_pk = lambda lines, fc, dm: {"pk": {}, "hoi_lai": []}
    nn.tt.nap_danh_muc_ma = nap_ma
    try:
        return asyncio.run(nn.chuan_bi_gop("CA01 va RA01", "FAC01", {}, None, None, "vi")), None
    except BaseException as e:  # noqa: BLE001 — test can bat ca CancelledError
        return None, e
    finally:
        (nn.nl.tim_cac_line, nn.ten_goi_map.tim_ten_goi, nn.ten_goi_map._load,
         nn.nap_danh_muc_line_pk, nn.nl.anh_xa_pk, nn.tt.nap_danh_muc_ma) = goc


async def _nem_token(_fc):
    raise TokenHong()


async def _nem_mang(_fc):
    raise ConnectionError("mang hong")


async def _nem_huy(_fc):
    raise asyncio.CancelledError()


# 1) TokenHong noi len, khong bi nuot thanh danh_muc = []
kq, loi = _chay(_nem_token)
check("token-noi-len", isinstance(loi, TokenHong), repr(loi))
check("token-khong-tra-kq", kq is None, repr(kq))
# 2) Loi mang: giu danh_muc = [], van tra lines, va co ghi chu data_notes
data_notes.begin()
kq, loi = _chay(_nem_mang)
check("mang-khong-loi", loi is None, repr(loi))
check("mang-giu-lines", isinstance(kq, dict) and kq.get("lines") == ["CA01", "RA01"], repr(kq))
check("mang-danh-muc-rong", isinstance(kq, dict) and kq.get("danh_muc") == [], repr(kq))
notes = data_notes.snapshot().get("notes") or []
check("mang-co-ghi-chu", len(notes) >= 1, repr(notes))
vi_note = notes[0][0] if notes else ""
check("mang-ghi-chu-danh-muc", "danh m\u1ee5c" in vi_note, vi_note)
warn = data_notes.warnings(True, False, lang="vi")
check("mang-ghi-chu-toi-tra-loi", any("danh m\u1ee5c" in w for w in warn), repr(warn))
# 3) Khoa khung: du 3 ngon ngu, phan biet nhau, ko co hangul, vi/en khong co hangul
from app.ai import khung_tra_loi as ktl  # noqa: E402
try:
    vi = ktl.cau("nlc_khong_nap_dm", "vi")
    en = ktl.cau("nlc_khong_nap_dm", "en")
    ko = ktl.cau("nlc_khong_nap_dm", "ko")
except KeyError:
    vi = en = ko = ""  # khoa chua co -> cac check duoi se SAI, khong vo script
check("ktl-3-ngon-ngu", len({vi, en, ko}) == 3, (vi, en, ko))
check("ktl-ko-hangul", co_hangul(ko) and "danh m\u1ee5c" not in ko, ko)
check("ktl-vi-en-khong-hangul", not co_hangul(vi) and not co_hangul(en), (vi, en))
# 4) CancelledError cung khong bi nuot (mau chuan cua ham anh em nap_danh_muc_line_pk)
kq, loi = _chay(_nem_huy)
check("huy-khong-bi-nuot", isinstance(loi, asyncio.CancelledError), repr(loi))
print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
