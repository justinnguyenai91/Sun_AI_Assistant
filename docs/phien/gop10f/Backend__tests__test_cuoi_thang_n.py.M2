# -*- coding: utf-8 -*-
"""TON cuoi thang N (GS E452): ngay_ten chot=cuoi -> closing day, kho only.

Expectations come from the de-bai, not from the product code: a named month
marked cuoi resolves to its closing day for kho figures (calendar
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


# ---- doi_moc: chot=cuoi + kho -> closing day
check("Oct + chot kho -> 2026-10-31..2026-10-31",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "chot": "cuoi"}) == ("2026-10-31", "2026-10-31"))
check("Oct 2026 + chot kho -> 2026-10-31",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10 năm 2026", "thang_nguyen_van": "tháng 10", "nam_nguyen_van": "năm 2026", "chot": "cuoi"}) == ("2026-10-31", "2026-10-31"))
check("Feb 2024 leap + chot kho -> 2024-02-29",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 2 năm 2024", "thang_nguyen_van": "tháng 2", "nam_nguyen_van": "năm 2024", "chot": "cuoi"}) == ("2024-02-29", "2024-02-29"))
check("Feb 2025 + chot kho -> 2025-02-28",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 2 năm 2025", "thang_nguyen_van": "tháng 2", "nam_nguyen_van": "năm 2025", "chot": "cuoi"}) == ("2025-02-28", "2025-02-28"))
check("Dec no year + chot kho -> 2025-12-31 (missing-year rule)",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 12", "thang_nguyen_van": "tháng 12", "chot": "cuoi"}) == ("2025-12-31", "2025-12-31"))
check("Nov current month + chot kho -> unchanged 2026-11-01..2026-11-17",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 11", "thang_nguyen_van": "tháng 11", "chot": "cuoi"}) == ("2026-11-01", "2026-11-17"))
check("Oct no chot kho -> whole month unchanged",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "tháng 10", "thang_nguyen_van": "tháng 10"}) == ("2026-10-01", "2026-10-31"))
check("Oct + chot san_xuat -> whole month (marker ignored)",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "chot": "cuoi"}, "san_xuat") == ("2026-10-01", "2026-10-31"))
check("Oct + chot mua_hang -> whole month (marker ignored)",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "chot": "cuoi"}, "mua_hang") == ("2026-10-01", "2026-10-31"))
check("Oct + chot outside enum kho -> whole month (value ignored)",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "chot": "cuoi_thang"}) == ("2026-10-01", "2026-10-31"))
check("Oct 15 + chot kho -> the named day, marker ignored",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối ngày 15 tháng 10", "ngay_nguyen_van": "ngày 15", "thang_nguyen_van": "tháng 10", "chot": "cuoi"}) == ("2026-10-15", "2026-10-15"))
check("year only + chot kho -> year cut to today, marker ignored",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối năm 2026", "nam_nguyen_van": "năm 2026", "chot": "cuoi"}) == ("2026-01-01", "2026-11-17"))
check("Oct + chot CUOI upper case kho -> 2026-10-31",
      frm_to({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "chot": "CUOI"}) == ("2026-10-31", "2026-10-31"))
_r = doi({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "chot": "cuoi"})
check("Oct + chot kho detail/source", isinstance(_r, dict) and _r.get("do_chi_tiet") == "ngay_ten" and _r.get("nguon") == "khung", _r)

# ---- kiem_khung_thoi_gian: the new ontology examples pass; chot-less frames stay
_vi = {"kieu": "ngay_ten", "nguyen_van": "cuối tháng 3 năm 2025", "thang_nguyen_van": "tháng 3", "nam_nguyen_van": "năm 2025", "chot": "cuoi"}
_r = kiem_khung_thoi_gian(_vi, "vật tư còn lại trong kho vào cuối tháng 3 năm 2025")
check("kiem_khung vi chot example keeps kieu", _r.get("kieu") == "ngay_ten", _r)
check("kiem_khung vi chot example keeps chot", _r.get("chot") == "cuoi", _r)
check("vi chot example frame via hieu_cau + doi_moc kho -> 2025-03-31",
      frm_to(_r, "kho") == ("2025-03-31", "2025-03-31"), _r)
_en = {"kieu": "ngay_ten", "nguyen_van": "at the end of March 2025", "thang_nguyen_van": "March", "nam_nguyen_van": "2025", "chot": "cuoi"}
_r = kiem_khung_thoi_gian(_en, "remaining materials in stock at the end of March 2025")
check("kiem_khung en chot example keeps kieu", _r.get("kieu") == "ngay_ten", _r)
check("kiem_khung en chot example keeps chot", _r.get("chot") == "cuoi", _r)
_ko = {"kieu": "ngay_ten", "nguyen_van": "2025\ub144 3\uc6d4 \ub9d0", "thang_nguyen_van": "3\uc6d4", "nam_nguyen_van": "2025\ub144", "chot": "cuoi"}
_r = kiem_khung_thoi_gian(_ko, "2025\ub144 3\uc6d4 \ub9d0 \ucc3d\uace0\uc5d0 \ub0a8\uc544 \uc788\ub294 \uc790\uc7ac")
check("kiem_khung ko chot example keeps kieu", _r.get("kieu") == "ngay_ten", _r)
check("kiem_khung ko chot example keeps chot", _r.get("chot") == "cuoi", _r)
_r = kiem_khung_thoi_gian({"kieu": "ngay_ten", "nguyen_van": "tháng 9", "thang_nguyen_van": "tháng 9"}, "sản lượng tháng 9 của nhà máy")
check("kiem_khung chot-less ngay_ten still kept (optional field)", _r.get("kieu") == "ngay_ten" and "chot" not in _r, _r)
_r = kiem_khung_thoi_gian({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "chot": "cuoi_thang"}, "tồn kho cuối tháng 10 của nhà máy")
check("kiem_khung chot outside enum -> khong_ro", _r.get("kieu") == "khong_ro", _r)

# ---- adapter: _build_frame keeps chot only when it is an owned enum value
_t = {"loai_cau": "du_lieu", "cong_cu": "ton_kho", "chi_so": ["ton_kho"],
      "thoi_gian": {"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "chot": "cuoi"}}
_r = TA.to_legacy_obj(_t)["khung"]["thoi_gian"]
check("adapter keeps chot cuoi", _r == {"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "chot": "cuoi"}, _r)
_t2 = dict(_t)
_t2["thoi_gian"] = dict(_t["thoi_gian"], chot="cuoi_thang")
_r = TA.to_legacy_obj(_t2)["khung"]["thoi_gian"]
check("adapter drops chot outside enum", "chot" not in _r, _r)
_t3 = dict(_t)
_t3["thoi_gian"] = {k: v for k, v in _t["thoi_gian"].items() if k != "chot"}
_r = TA.to_legacy_obj(_t3)["khung"]["thoi_gian"]
check("adapter without chot stays without chot", "chot" not in _r, _r)


# ---- /analyze stub path: hand-written ticket (shape G + chot) -> args + answer line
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
                      {"kieu": "ngay_ten", "nguyen_van": "cuối tháng 10", "thang_nguyen_van": "tháng 10", "chot": "cuoi"},
                      "vi", "tồn kho")
print("stub vi header:", _h)
check("stub vi frame kept by kiem_khung", _c.get("kieu") == "ngay_ten" and _c.get("chot") == "cuoi", _c)
check("stub vi args from=to=2026-10-31", (_r.get("from"), _r.get("to")) == ("2026-10-31", "2026-10-31"), _r)
check("stub vi answer shows closing date 31/10/2026", "31/10/2026" in _h, _h)
_c, _tg, _r, _h = stub("what is the inventory at the end of October at the plant",
                      {"kieu": "ngay_ten", "nguyen_van": "at the end of October", "thang_nguyen_van": "October", "chot": "cuoi"},
                      "en", "inventory")
print("stub en header:", _h)
check("stub en frame kept by kiem_khung", _c.get("kieu") == "ngay_ten" and _c.get("chot") == "cuoi", _c)
check("stub en args from=to=2026-10-31", (_r.get("from"), _r.get("to")) == ("2026-10-31", "2026-10-31"), _r)
check("stub en answer shows closing date 31/10/2026", "31/10/2026" in _h, _h)
_c, _tg, _r, _h = stub("10\uc6d4 \ub9d0 \uc7ac\uace0 \ud604\ud669",
                      {"kieu": "ngay_ten", "nguyen_van": "10\uc6d4 \ub9d0", "thang_nguyen_van": "10\uc6d4", "chot": "cuoi"},
                      "ko", "\uc7ac\uace0")
print("stub ko header:", _h)
check("stub ko frame kept by kiem_khung", _c.get("kieu") == "ngay_ten" and _c.get("chot") == "cuoi", _c)
check("stub ko args from=to=2026-10-31", (_r.get("from"), _r.get("to")) == ("2026-10-31", "2026-10-31"), _r)
check("stub ko answer shows closing date 31/10/2026", "31/10/2026" in _h, _h)
_c, _tg, _r, _h = stub("tồn kho cuối tháng 12 của nhà máy là bao nhiêu",
                      {"kieu": "ngay_ten", "nguyen_van": "cuối tháng 12", "thang_nguyen_van": "tháng 12", "chot": "cuoi"},
                      "vi", "tồn kho")
print("stub Dec header:", _h)
check("stub Dec args from=to=2025-12-31", (_r.get("from"), _r.get("to")) == ("2025-12-31", "2025-12-31"), _r)
check("stub Dec answer shows 31/12/2025", "31/12/2025" in _h, _h)
_c, _tg, _r, _h = stub("cho biết tồn kho cuối tháng 11 của nhà máy",
                      {"kieu": "ngay_ten", "nguyen_van": "cuối tháng 11", "thang_nguyen_van": "tháng 11", "chot": "cuoi"},
                      "vi", "tồn kho")
print("stub Nov header:", _h)
check("stub Nov current month args 2026-11-01..2026-11-17", (_r.get("from"), _r.get("to")) == ("2026-11-01", "2026-11-17"), _r)
check("stub Nov answer shows to-date 17/11/2026", "17/11/2026" in _h, _h)
check("stub Nov answer says tinh den (open period)", "tính đến" in _h, _h)


# ---- SUA-V3 (rename moc -> chot): schema, flat example, rendered example
def _load_yaml(name):
    with open(os.path.join(BACKEND, "app", "config", name), encoding="utf-8") as f:
        return yaml.safe_load(f)


_TOOLS_DOC = _load_yaml("tools.yaml")
_ONTO_DOC = _load_yaml("ontology.yaml")
_TG = build_ticket_schema(_TOOLS_DOC, _ONTO_DOC)["properties"]["thoi_gian"]
_TG_PROPS = _TG["properties"]
check("schema thoi_gian has chot enum ['', 'cuoi'] from ontology",
      (_TG_PROPS.get("chot") or {}).get("enum") == [""] + list(((_ONTO_DOC.get("khung") or {}).get("thoi_gian_kieu") or {}).get("ngay_ten", {}).get("chot") or []),
      _TG_PROPS.get("chot"))
check("schema thoi_gian requires chot like the other time fields",
      "chot" in _TG["required"])
_onto_mut = copy.deepcopy(_ONTO_DOC)
_onto_mut["khung"]["thoi_gian_kieu"]["ngay_ten"]["chot"] = ["ma_moi_xyz"]
check("schema chot enum follows an ontology change",
      build_ticket_schema(_TOOLS_DOC, _onto_mut)["properties"]["thoi_gian"]["properties"]["chot"]["enum"] == ["", "ma_moi_xyz"])
_saved_fields = TS._TIME_FIELDS
try:
    TS._TIME_FIELDS = tuple(f for f in _saved_fields if f != "chot")
    check("mutation: chot removed from _TIME_FIELDS -> schema loses chot",
          "chot" not in build_ticket_schema(_TOOLS_DOC, _ONTO_DOC)["properties"]["thoi_gian"]["properties"])
finally:
    TS._TIME_FIELDS = _saved_fields
check("mutation restored: chot back in _TIME_FIELDS", "chot" in TS._TIME_FIELDS)
check("_flat_time_example keeps string chot",
      PB._flat_time_example({"kieu": "ngay_ten", "nguyen_van": "cuối tháng 3 năm 2025", "thang_nguyen_van": "tháng 3", "nam_nguyen_van": "năm 2025", "chot": "cuoi"})
      == {"kieu": "ngay_ten", "nguyen_van": "cuối tháng 3 năm 2025", "thang_nguyen_van": "tháng 3", "nam_nguyen_van": "năm 2025", "chot": "cuoi"})
check("_flat_time_example drops empty chot",
      "chot" not in PB._flat_time_example({"kieu": "ngay_ten", "nguyen_van": "tháng 10", "thang_nguyen_van": "tháng 10", "chot": ""}))
check("_flat_time_example still flattens nested tu_moc moc dict (no moc/chot key)",
      PB._flat_time_example({"kieu": "tu_moc_den_nay", "nguyen_van": "từ tháng trước tới nay", "moc": {"kieu": "ky_lich", "nguyen_van": "tháng trước", "don_vi": "thang", "vi_tri": "truoc"}})
      == {"kieu": "tu_moc_den_nay", "nguyen_van": "từ tháng trước tới nay", "don_vi": "thang", "vi_tri": "truoc"})
_txt = PB.time_examples_text()
check("time_examples_text renders a chot example", '"chot": "cuoi"' in _txt, _txt)
check("time_examples_text renders the vi chot example once",
      _txt.count('"chot": "cuoi"') == 1 and "vật tư còn lại trong kho vào cuối tháng 3 năm 2025" in _txt)
_onto_no_dk = copy.deepcopy(_ONTO_DOC)
for _ex in (_onto_no_dk["khung"]["thoi_gian_kieu"]["ngay_ten"].get("examples") or []):
    (_ex.get("frame") or {}).pop("chot", None)
check("mutation: chot examples removed -> time_examples_text loses chot",
      '"chot"' not in PB.time_examples_text(_onto_no_dk))

# ---- SUA-V3: flat ticket {kieu: ngay_ten, thang_nguyen_van: 'thang 10', chot: cuoi}
_flat_ticket = {"loai_cau": "du_lieu", "cong_cu": "ton_kho", "chi_so": ["ton_kho"],
                "thoi_gian": {"kieu": "ngay_ten", "thang_nguyen_van": "tháng 10", "chot": "cuoi"}}
_tg = TA.to_legacy_obj(_flat_ticket)["khung"]["thoi_gian"]
check("flat ticket adapter keeps chot without nguyen_van",
      _tg == {"kieu": "ngay_ten", "thang_nguyen_van": "tháng 10", "chot": "cuoi"}, _tg)
_r = KT.doi_moc(_tg, HOM_NAY, bg(), "kho")
check("flat ticket Oct + chot kho -> 2026-10-31", (_r.get("from"), _r.get("to")) == ("2026-10-31", "2026-10-31"), _r)
_flat_empty = copy.deepcopy(_flat_ticket)
_flat_empty["thoi_gian"]["chot"] = ""
_tg2 = TA.to_legacy_obj(_flat_empty)["khung"]["thoi_gian"]
check("adapter drops empty chot", "chot" not in _tg2, _tg2)
_r2 = KT.doi_moc(_tg2, HOM_NAY, bg(), "kho")
check("flat ticket Oct + chot '' kho -> whole month", (_r2.get("from"), _r2.get("to")) == ("2026-10-01", "2026-10-31"), _r2)

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))  # dong ket qua chuan cho run_all (_SCORE_RES)
sys.exit(1 if fails else 0)
