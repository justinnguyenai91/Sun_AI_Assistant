# -*- coding: utf-8 -*-
"""TON cuoi thang N (GS E452): ngay_ten moc=cuoi_ky -> closing day, kho only.

Expectations come from the de-bai, not from the product code: a named month
marked cuoi_ky resolves to its closing day for kho figures (calendar
monthrange, never hard-coded 31); the current month keeps its range cut to
today; any other figure kind, an out-of-enum value, or a frame naming a
specific day ignores the marker and keeps the whole month (or day).
Reference date: 17/11/2026 (October past, November current, December without
a year -> 31/12/2025 by the shared missing-year rule). No LLM / MES / DB.
Run: python tests/test_cuoi_thang_n.py (from Backend, system python3)."""
import io
import os
import sys
from datetime import date, datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import logging  # noqa: E402

logging.disable(logging.CRITICAL)
from app.planner import kieu_thoi_gian as KT  # noqa: E402
from app.planner.hieu_cau import kiem_khung_thoi_gian  # noqa: E402
from app.planner import ticket_adapter as TA  # noqa: E402
from app.ai import khung_tra_loi as KTL  # noqa: E402

VN = timezone(timedelta(hours=7))
HOM_NAY = date(2026, 11, 17)


def bg(gio="10:30"):
    return datetime(2026, 11, 17, int(gio[:2]), int(gio[3:5]), tzinfo=VN)


fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def doi(frame, loai_so="kho"):
    return KT.doi_moc(frame, HOM_NAY, bg(), loai_so)


def frm_to(frame, loai_so="kho"):
    r = doi(frame, loai_so)
    if not isinstance(r, dict):
        return None
    return (r.get("from"), r.get("to"))


# ---- doi_moc: moc=cuoi_ky + kho -> closing day
check("Oct + moc kho -> 2026-10-31..2026-10-31",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "moc": "cuoi_ky"}) == ("2026-10-31", "2026-10-31"))
check("Oct 2026 + moc kho -> 2026-10-31",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10 năm 2026", "thang_nguyen_van": "tháng 10", "nam_nguyen_van": "năm 2026", "moc": "cuoi_ky"}) == ("2026-10-31", "2026-10-31"))
check("Feb 2024 leap + moc kho -> 2024-02-29",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 2 năm 2024", "thang_nguyen_van": "tháng 2", "nam_nguyen_van": "năm 2024", "moc": "cuoi_ky"}) == ("2024-02-29", "2024-02-29"))
check("Feb 2025 + moc kho -> 2025-02-28",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 2 năm 2025", "thang_nguyen_van": "tháng 2", "nam_nguyen_van": "năm 2025", "moc": "cuoi_ky"}) == ("2025-02-28", "2025-02-28"))
check("Dec no year + moc kho -> 2025-12-31 (missing-year rule)",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 12", "thang_nguyen_van": "tháng 12", "moc": "cuoi_ky"}) == ("2025-12-31", "2025-12-31"))
check("Nov current month + moc kho -> unchanged 2026-11-01..2026-11-17",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 11", "thang_nguyen_van": "tháng 11", "moc": "cuoi_ky"}) == ("2026-11-01", "2026-11-17"))
check("Oct no moc kho -> whole month unchanged",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "tháng 10", "thang_nguyen_van": "tháng 10"}) == ("2026-10-01", "2026-10-31"))
check("Oct + moc san_xuat -> whole month (marker ignored)",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "moc": "cuoi_ky"}, "san_xuat") == ("2026-10-01", "2026-10-31"))
check("Oct + moc mua_hang -> whole month (marker ignored)",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "moc": "cuoi_ky"}, "mua_hang") == ("2026-10-01", "2026-10-31"))
check("Oct + moc outside enum kho -> whole month (value ignored)",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "moc": "cuoi_thang"}) == ("2026-10-01", "2026-10-31"))
check("Oct 15 + moc kho -> the named day, marker ignored",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối ngày 15 tháng 10", "ngay_nguyen_van": "ngày 15", "thang_nguyen_van": "tháng 10", "moc": "cuoi_ky"}) == ("2026-10-15", "2026-10-15"))
check("year only + moc kho -> year cut to today, marker ignored",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối năm 2026", "nam_nguyen_van": "năm 2026", "moc": "cuoi_ky"}) == ("2026-01-01", "2026-11-17"))
check("Oct + moc CUOI_KY upper case kho -> 2026-10-31",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "moc": "CUOI_KY"}) == ("2026-10-31", "2026-10-31"))
_r = doi({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "moc": "cuoi_ky"})
check("Oct + moc kho detail/source", isinstance(_r, dict) and _r.get("do_chi_tiet") == "ngay_ten" and _r.get("nguon") == "khung", _r)

# ---- kiem_khung_thoi_gian: the new ontology examples pass; moc-less frames stay
_vi = {"kieu": "ngay_ten", "nguyen_van": "cuối tháng 7", "thang_nguyen_van": "tháng 7", "moc": "cuoi_ky"}
_r = kiem_khung_thoi_gian(_vi, "tồn kho cuối tháng 7 của nhà máy")
check("kiem_khung vi moc example keeps kieu", _r.get("kieu") == "ngay_ten", _r)
check("kiem_khung vi moc example keeps moc", _r.get("moc") == "cuoi_ky", _r)
_en = {"kieu": "ngay_ten", "nguyen_van": "at the end of March", "thang_nguyen_van": "March", "moc": "cuoi_ky"}
_r = kiem_khung_thoi_gian(_en, "inventory at the end of March for the plant")
check("kiem_khung en moc example keeps kieu", _r.get("kieu") == "ngay_ten", _r)
check("kiem_khung en moc example keeps moc", _r.get("moc") == "cuoi_ky", _r)
_ko = {"kieu": "ngay_ten", "nguyen_van": "6\uc6d4 \ub9d0", "thang_nguyen_van": "6\uc6d4", "moc": "cuoi_ky"}
_r = kiem_khung_thoi_gian(_ko, "6\uc6d4 \ub9d0 \uc7ac\uace0")
check("kiem_khung ko moc example keeps kieu", _r.get("kieu") == "ngay_ten", _r)
check("kiem_khung ko moc example keeps moc", _r.get("moc") == "cuoi_ky", _r)
_r = kiem_khung_thoi_gian({"kieu": "ngay_ten", "nguyen_van": "tháng 9", "thang_nguyen_van": "tháng 9"}, "sản lượng tháng 9 của nhà máy")
check("kiem_khung moc-less ngay_ten still kept (optional field)", _r.get("kieu") == "ngay_ten" and "moc" not in _r, _r)
_r = kiem_khung_thoi_gian({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "moc": "cuoi_thang"}, "tồn kho cuối tháng 10 của nhà máy")
check("kiem_khung moc outside enum -> khong_ro", _r.get("kieu") == "khong_ro", _r)

# ---- adapter: _build_frame keeps moc only when it is an owned enum value
_t = {"loai_cau": "du_lieu", "cong_cu": "ton_kho", "chi_so": ["ton_kho"],
      "thoi_gian": {"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "moc": "cuoi_ky"}}
_r = TA.to_legacy_obj(_t)["khung"]["thoi_gian"]
check("adapter keeps moc cuoi_ky", _r == {"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "moc": "cuoi_ky"}, _r)
_t2 = dict(_t)
_t2["thoi_gian"] = dict(_t["thoi_gian"], moc="cuoi_thang")
_r = TA.to_legacy_obj(_t2)["khung"]["thoi_gian"]
check("adapter drops moc outside enum", "moc" not in _r, _r)
_t3 = dict(_t)
_t3["thoi_gian"] = {k: v for k, v in _t["thoi_gian"].items() if k != "moc"}
_r = TA.to_legacy_obj(_t3)["khung"]["thoi_gian"]
check("adapter without moc stays without moc", "moc" not in _r, _r)


# ---- /analyze stub path: hand-written ticket (shape G + moc) -> args + answer line
def stub(cau, frame, locale, chi_so):
    ticket = {"loai_cau": "du_lieu", "cong_cu": "ton_kho", "chi_so": ["ton_kho"], "thoi_gian": frame}
    cleaned = kiem_khung_thoi_gian(frame, cau)
    legacy = TA.to_legacy_obj(ticket)
    tg = legacy["khung"]["thoi_gian"]
    r = KT.doi_moc(tg, HOM_NAY, bg(), "kho")
    header = KTL.dong_khung(chi_so, "TMS", r["from"], r["to"], locale,
                            datetime(2026, 11, 17, 21, 37, tzinfo=VN), HOM_NAY)
    return cleaned, tg, r, header


_c, _tg, _r, _h = stub("cho biết tồn kho cuối tháng 10 của nhà máy",
                      {"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "moc": "cuoi_ky"},
                      "vi", "tồn kho")
print("stub vi header:", _h)
check("stub vi frame kept by kiem_khung", _c.get("kieu") == "ngay_ten" and _c.get("moc") == "cuoi_ky", _c)
check("stub vi args from=to=2026-10-31", (_r.get("from"), _r.get("to")) == ("2026-10-31", "2026-10-31"), _r)
check("stub vi answer shows closing date 31/10/2026", "31/10/2026" in _h, _h)
_c, _tg, _r, _h = stub("what is the inventory at the end of October at the plant",
                      {"kieu": "ngay_ten", "nguyen_van": "at the end of October", "thang_nguyen_van": "October", "moc": "cuoi_ky"},
                      "en", "inventory")
print("stub en header:", _h)
check("stub en frame kept by kiem_khung", _c.get("kieu") == "ngay_ten" and _c.get("moc") == "cuoi_ky", _c)
check("stub en args from=to=2026-10-31", (_r.get("from"), _r.get("to")) == ("2026-10-31", "2026-10-31"), _r)
check("stub en answer shows closing date 31/10/2026", "31/10/2026" in _h, _h)
_c, _tg, _r, _h = stub("10\uc6d4 \ub9d0 \uc7ac\uace0 \ud604\ud669",
                      {"kieu": "ngay_ten", "nguyen_van": "10\uc6d4 \ub9d0", "thang_nguyen_van": "10\uc6d4", "moc": "cuoi_ky"},
                      "ko", "\uc7ac\uace0")
print("stub ko header:", _h)
check("stub ko frame kept by kiem_khung", _c.get("kieu") == "ngay_ten" and _c.get("moc") == "cuoi_ky", _c)
check("stub ko args from=to=2026-10-31", (_r.get("from"), _r.get("to")) == ("2026-10-31", "2026-10-31"), _r)
check("stub ko answer shows closing date 31/10/2026", "31/10/2026" in _h, _h)
_c, _tg, _r, _h = stub("tồn kho cuối tháng 12 của nhà máy là bao nhiêu",
                      {"kieu": "ngay_ten", "nguyen_van": "cuối tháng 12", "thang_nguyen_van": "tháng 12", "moc": "cuoi_ky"},
                      "vi", "tồn kho")
print("stub Dec header:", _h)
check("stub Dec args from=to=2025-12-31", (_r.get("from"), _r.get("to")) == ("2025-12-31", "2025-12-31"), _r)
check("stub Dec answer shows 31/12/2025", "31/12/2025" in _h, _h)
_c, _tg, _r, _h = stub("cho biết tồn kho cuối tháng 11 của nhà máy",
                      {"kieu": "ngay_ten", "nguyen_van": "cuối tháng 11", "thang_nguyen_van": "tháng 11", "moc": "cuoi_ky"},
                      "vi", "tồn kho")
print("stub Nov header:", _h)
check("stub Nov current month args 2026-11-01..2026-11-17", (_r.get("from"), _r.get("to")) == ("2026-11-01", "2026-11-17"), _r)
check("stub Nov answer shows to-date 17/11/2026", "17/11/2026" in _h, _h)
check("stub Nov answer says tinh den (open period)", "tính đến" in _h, _h)

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))  # dong ket qua chuan cho run_all (_SCORE_RES)
sys.exit(1 if fails else 0)
