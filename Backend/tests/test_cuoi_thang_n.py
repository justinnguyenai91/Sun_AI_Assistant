# -*- coding: utf-8 -*-
"""TON cuoi thang N (GS E452): ngay_ten diem_ky=cuoi_ky -> closing day, kho only.

Expectations come from the de-bai, not from the product code: a named month
marked cuoi_ky resolves to its closing day for kho figures (calendar
monthrange, never hard-coded 31); the current month keeps its range cut to
today; any other figure kind, an out-of-enum value, or a frame naming a
specific day ignores the marker and keeps the whole month (or day).
Reference date: 17/11/2026 (October past, November current, December without
a year -> 31/12/2025 by the shared missing-year rule). No LLM / MES / DB.
Run: python tests/test_cuoi_thang_n.py (from Backend, system python3)."""
import copy
import io
import os
import sys
from datetime import date, datetime, timezone, timedelta

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import logging  # noqa: E402

logging.disable(logging.CRITICAL)
from app.planner import kieu_thoi_gian as KT  # noqa: E402
from app.planner.hieu_cau import kiem_khung_thoi_gian  # noqa: E402
from app.planner import ticket_adapter as TA  # noqa: E402
from app.planner import prompt_build as PB  # noqa: E402
from app.planner import ticket_schema as TS  # noqa: E402
from app.planner.ticket_schema import build_ticket_schema  # noqa: E402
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


# ---- doi_moc: diem_ky=cuoi_ky + kho -> closing day
check("Oct + diem_ky kho -> 2026-10-31..2026-10-31",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "diem_ky": "cuoi_ky"}) == ("2026-10-31", "2026-10-31"))
check("Oct 2026 + diem_ky kho -> 2026-10-31",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10 năm 2026", "thang_nguyen_van": "tháng 10", "nam_nguyen_van": "năm 2026", "diem_ky": "cuoi_ky"}) == ("2026-10-31", "2026-10-31"))
check("Feb 2024 leap + diem_ky kho -> 2024-02-29",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 2 năm 2024", "thang_nguyen_van": "tháng 2", "nam_nguyen_van": "năm 2024", "diem_ky": "cuoi_ky"}) == ("2024-02-29", "2024-02-29"))
check("Feb 2025 + diem_ky kho -> 2025-02-28",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 2 năm 2025", "thang_nguyen_van": "tháng 2", "nam_nguyen_van": "năm 2025", "diem_ky": "cuoi_ky"}) == ("2025-02-28", "2025-02-28"))
check("Dec no year + diem_ky kho -> 2025-12-31 (missing-year rule)",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 12", "thang_nguyen_van": "tháng 12", "diem_ky": "cuoi_ky"}) == ("2025-12-31", "2025-12-31"))
check("Nov current month + diem_ky kho -> unchanged 2026-11-01..2026-11-17",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 11", "thang_nguyen_van": "tháng 11", "diem_ky": "cuoi_ky"}) == ("2026-11-01", "2026-11-17"))
check("Oct no diem_ky kho -> whole month unchanged",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "tháng 10", "thang_nguyen_van": "tháng 10"}) == ("2026-10-01", "2026-10-31"))
check("Oct + diem_ky san_xuat -> whole month (marker ignored)",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "diem_ky": "cuoi_ky"}, "san_xuat") == ("2026-10-01", "2026-10-31"))
check("Oct + diem_ky mua_hang -> whole month (marker ignored)",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "diem_ky": "cuoi_ky"}, "mua_hang") == ("2026-10-01", "2026-10-31"))
check("Oct + diem_ky outside enum kho -> whole month (value ignored)",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "diem_ky": "cuoi_thang"}) == ("2026-10-01", "2026-10-31"))
check("Oct 15 + diem_ky kho -> the named day, marker ignored",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối ngày 15 tháng 10", "ngay_nguyen_van": "ngày 15", "thang_nguyen_van": "tháng 10", "diem_ky": "cuoi_ky"}) == ("2026-10-15", "2026-10-15"))
check("year only + diem_ky kho -> year cut to today, marker ignored",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối năm 2026", "nam_nguyen_van": "năm 2026", "diem_ky": "cuoi_ky"}) == ("2026-01-01", "2026-11-17"))
check("Oct + diem_ky CUOI_KY upper case kho -> 2026-10-31",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "diem_ky": "CUOI_KY"}) == ("2026-10-31", "2026-10-31"))
_r = doi({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "diem_ky": "cuoi_ky"})
check("Oct + diem_ky kho detail/source", isinstance(_r, dict) and _r.get("do_chi_tiet") == "ngay_ten" and _r.get("nguon") == "khung", _r)

# ---- kiem_khung_thoi_gian: the new ontology examples pass; diem_ky-less frames stay
_vi = {"kieu": "ngay_ten", "nguyen_van": "cuối tháng 7", "thang_nguyen_van": "tháng 7", "diem_ky": "cuoi_ky"}
_r = kiem_khung_thoi_gian(_vi, "tồn kho cuối tháng 7 của nhà máy")
check("kiem_khung vi diem_ky example keeps kieu", _r.get("kieu") == "ngay_ten", _r)
check("kiem_khung vi diem_ky example keeps diem_ky", _r.get("diem_ky") == "cuoi_ky", _r)
_en = {"kieu": "ngay_ten", "nguyen_van": "at the end of March", "thang_nguyen_van": "March", "diem_ky": "cuoi_ky"}
_r = kiem_khung_thoi_gian(_en, "inventory at the end of March for the plant")
check("kiem_khung en diem_ky example keeps kieu", _r.get("kieu") == "ngay_ten", _r)
check("kiem_khung en diem_ky example keeps diem_ky", _r.get("diem_ky") == "cuoi_ky", _r)
_ko = {"kieu": "ngay_ten", "nguyen_van": "6\uc6d4 \ub9d0", "thang_nguyen_van": "6\uc6d4", "diem_ky": "cuoi_ky"}
_r = kiem_khung_thoi_gian(_ko, "6\uc6d4 \ub9d0 \uc7ac\uace0")
check("kiem_khung ko diem_ky example keeps kieu", _r.get("kieu") == "ngay_ten", _r)
check("kiem_khung ko diem_ky example keeps diem_ky", _r.get("diem_ky") == "cuoi_ky", _r)
_r = kiem_khung_thoi_gian({"kieu": "ngay_ten", "nguyen_van": "tháng 9", "thang_nguyen_van": "tháng 9"}, "sản lượng tháng 9 của nhà máy")
check("kiem_khung diem_ky-less ngay_ten still kept (optional field)", _r.get("kieu") == "ngay_ten" and "diem_ky" not in _r, _r)
_r = kiem_khung_thoi_gian({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "diem_ky": "cuoi_thang"}, "tồn kho cuối tháng 10 của nhà máy")
check("kiem_khung diem_ky outside enum -> khong_ro", _r.get("kieu") == "khong_ro", _r)

# ---- adapter: _build_frame keeps diem_ky only when it is an owned enum value
_t = {"loai_cau": "du_lieu", "cong_cu": "ton_kho", "chi_so": ["ton_kho"],
      "thoi_gian": {"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "diem_ky": "cuoi_ky"}}
_r = TA.to_legacy_obj(_t)["khung"]["thoi_gian"]
check("adapter keeps diem_ky cuoi_ky", _r == {"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "diem_ky": "cuoi_ky"}, _r)
_t2 = dict(_t)
_t2["thoi_gian"] = dict(_t["thoi_gian"], diem_ky="cuoi_thang")
_r = TA.to_legacy_obj(_t2)["khung"]["thoi_gian"]
check("adapter drops diem_ky outside enum", "diem_ky" not in _r, _r)
_t3 = dict(_t)
_t3["thoi_gian"] = {k: v for k, v in _t["thoi_gian"].items() if k != "diem_ky"}
_r = TA.to_legacy_obj(_t3)["khung"]["thoi_gian"]
check("adapter without diem_ky stays without diem_ky", "diem_ky" not in _r, _r)


# ---- /analyze stub path: hand-written ticket (shape G + diem_ky) -> args + answer line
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
                      {"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "diem_ky": "cuoi_ky"},
                      "vi", "tồn kho")
print("stub vi header:", _h)
check("stub vi frame kept by kiem_khung", _c.get("kieu") == "ngay_ten" and _c.get("diem_ky") == "cuoi_ky", _c)
check("stub vi args from=to=2026-10-31", (_r.get("from"), _r.get("to")) == ("2026-10-31", "2026-10-31"), _r)
check("stub vi answer shows closing date 31/10/2026", "31/10/2026" in _h, _h)
_c, _tg, _r, _h = stub("what is the inventory at the end of October at the plant",
                      {"kieu": "ngay_ten", "nguyen_van": "at the end of October", "thang_nguyen_van": "October", "diem_ky": "cuoi_ky"},
                      "en", "inventory")
print("stub en header:", _h)
check("stub en frame kept by kiem_khung", _c.get("kieu") == "ngay_ten" and _c.get("diem_ky") == "cuoi_ky", _c)
check("stub en args from=to=2026-10-31", (_r.get("from"), _r.get("to")) == ("2026-10-31", "2026-10-31"), _r)
check("stub en answer shows closing date 31/10/2026", "31/10/2026" in _h, _h)
_c, _tg, _r, _h = stub("10\uc6d4 \ub9d0 \uc7ac\uace0 \ud604\ud669",
                      {"kieu": "ngay_ten", "nguyen_van": "10\uc6d4 \ub9d0", "thang_nguyen_van": "10\uc6d4", "diem_ky": "cuoi_ky"},
                      "ko", "\uc7ac\uace0")
print("stub ko header:", _h)
check("stub ko frame kept by kiem_khung", _c.get("kieu") == "ngay_ten" and _c.get("diem_ky") == "cuoi_ky", _c)
check("stub ko args from=to=2026-10-31", (_r.get("from"), _r.get("to")) == ("2026-10-31", "2026-10-31"), _r)
check("stub ko answer shows closing date 31/10/2026", "31/10/2026" in _h, _h)
_c, _tg, _r, _h = stub("tồn kho cuối tháng 12 của nhà máy là bao nhiêu",
                      {"kieu": "ngay_ten", "nguyen_van": "cuối tháng 12", "thang_nguyen_van": "tháng 12", "diem_ky": "cuoi_ky"},
                      "vi", "tồn kho")
print("stub Dec header:", _h)
check("stub Dec args from=to=2025-12-31", (_r.get("from"), _r.get("to")) == ("2025-12-31", "2025-12-31"), _r)
check("stub Dec answer shows 31/12/2025", "31/12/2025" in _h, _h)
_c, _tg, _r, _h = stub("cho biết tồn kho cuối tháng 11 của nhà máy",
                      {"kieu": "ngay_ten", "nguyen_van": "cuối tháng 11", "thang_nguyen_van": "tháng 11", "diem_ky": "cuoi_ky"},
                      "vi", "tồn kho")
print("stub Nov header:", _h)
check("stub Nov current month args 2026-11-01..2026-11-17", (_r.get("from"), _r.get("to")) == ("2026-11-01", "2026-11-17"), _r)
check("stub Nov answer shows to-date 17/11/2026", "17/11/2026" in _h, _h)
check("stub Nov answer says tinh den (open period)", "tính đến" in _h, _h)


# ---- SUA-V3 (rename moc -> diem_ky): schema, flat example, rendered example
def _load_yaml(name):
    with open(os.path.join(BACKEND, "app", "config", name), encoding="utf-8") as f:
        return yaml.safe_load(f)


_TOOLS_DOC = _load_yaml("tools.yaml")
_ONTO_DOC = _load_yaml("ontology.yaml")
_TG = build_ticket_schema(_TOOLS_DOC, _ONTO_DOC)["properties"]["thoi_gian"]
_TG_PROPS = _TG["properties"]
check("schema thoi_gian has diem_ky enum ['', 'cuoi_ky'] from ontology",
      (_TG_PROPS.get("diem_ky") or {}).get("enum") == [""] + list(((_ONTO_DOC.get("khung") or {}).get("thoi_gian_kieu") or {}).get("ngay_ten", {}).get("diem_ky") or []),
      _TG_PROPS.get("diem_ky"))
check("schema thoi_gian requires diem_ky like the other time fields",
      "diem_ky" in _TG["required"])
_onto_mut = copy.deepcopy(_ONTO_DOC)
_onto_mut["khung"]["thoi_gian_kieu"]["ngay_ten"]["diem_ky"] = ["ma_moi_xyz"]
check("schema diem_ky enum follows an ontology change",
      build_ticket_schema(_TOOLS_DOC, _onto_mut)["properties"]["thoi_gian"]["properties"]["diem_ky"]["enum"] == ["", "ma_moi_xyz"])
_saved_fields = TS._TIME_FIELDS
try:
    TS._TIME_FIELDS = tuple(f for f in _saved_fields if f != "diem_ky")
    check("mutation: diem_ky removed from _TIME_FIELDS -> schema loses diem_ky",
          "diem_ky" not in build_ticket_schema(_TOOLS_DOC, _ONTO_DOC)["properties"]["thoi_gian"]["properties"])
finally:
    TS._TIME_FIELDS = _saved_fields
check("mutation restored: diem_ky back in _TIME_FIELDS", "diem_ky" in TS._TIME_FIELDS)
check("_flat_time_example keeps string diem_ky",
      PB._flat_time_example({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 7", "thang_nguyen_van": "tháng 7", "diem_ky": "cuoi_ky"})
      == {"kieu": "ngay_ten", "nguyen_van": "cuối tháng 7", "thang_nguyen_van": "tháng 7", "diem_ky": "cuoi_ky"})
check("_flat_time_example drops empty diem_ky",
      "diem_ky" not in PB._flat_time_example({"kieu": "ngay_ten", "nguyen_van": "tháng 10", "thang_nguyen_van": "tháng 10", "diem_ky": ""}))
check("_flat_time_example still flattens nested tu_moc moc dict (no moc/diem_ky key)",
      PB._flat_time_example({"kieu": "tu_moc_den_nay", "nguyen_van": "từ tháng trước tới nay", "moc": {"kieu": "ky_lich", "nguyen_van": "tháng trước", "don_vi": "thang", "vi_tri": "truoc"}})
      == {"kieu": "tu_moc_den_nay", "nguyen_van": "từ tháng trước tới nay", "don_vi": "thang", "vi_tri": "truoc"})
_txt = PB.time_examples_text()
check("time_examples_text renders a diem_ky example", '"diem_ky": "cuoi_ky"' in _txt, _txt)
check("time_examples_text renders the vi diem_ky example once",
      _txt.count('"diem_ky": "cuoi_ky"') == 1 and "tồn kho cuối tháng 7" in _txt)
_onto_no_dk = copy.deepcopy(_ONTO_DOC)
for _ex in (_onto_no_dk["khung"]["thoi_gian_kieu"]["ngay_ten"].get("examples") or []):
    (_ex.get("frame") or {}).pop("diem_ky", None)
check("mutation: diem_ky examples removed -> time_examples_text loses diem_ky",
      '"diem_ky"' not in PB.time_examples_text(_onto_no_dk))

# ---- SUA-V3: flat ticket {kieu: ngay_ten, thang_nguyen_van: 'thang 10', diem_ky: cuoi_ky}
_flat_ticket = {"loai_cau": "du_lieu", "cong_cu": "ton_kho", "chi_so": ["ton_kho"],
                "thoi_gian": {"kieu": "ngay_ten", "thang_nguyen_van": "tháng 10", "diem_ky": "cuoi_ky"}}
_tg = TA.to_legacy_obj(_flat_ticket)["khung"]["thoi_gian"]
check("flat ticket adapter keeps diem_ky without nguyen_van",
      _tg == {"kieu": "ngay_ten", "thang_nguyen_van": "tháng 10", "diem_ky": "cuoi_ky"}, _tg)
_r = KT.doi_moc(_tg, HOM_NAY, bg(), "kho")
check("flat ticket Oct + diem_ky kho -> 2026-10-31", (_r.get("from"), _r.get("to")) == ("2026-10-31", "2026-10-31"), _r)
_flat_empty = copy.deepcopy(_flat_ticket)
_flat_empty["thoi_gian"]["diem_ky"] = ""
_tg2 = TA.to_legacy_obj(_flat_empty)["khung"]["thoi_gian"]
check("adapter drops empty diem_ky", "diem_ky" not in _tg2, _tg2)
_r2 = KT.doi_moc(_tg2, HOM_NAY, bg(), "kho")
check("flat ticket Oct + diem_ky '' kho -> whole month", (_r2.get("from"), _r2.get("to")) == ("2026-10-01", "2026-10-31"), _r2)

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))  # dong ket qua chuan cho run_all (_SCORE_RES)
sys.exit(1 if fails else 0)
