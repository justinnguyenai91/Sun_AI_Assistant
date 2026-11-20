# -*- coding: utf-8 -*-
"""KHOAN-E742 (GS E742): other readers of the time span outside hieu_cau.

Every case goes through the REAL path (ticket -> to_legacy_obj ->
kiem_khung -> doi_moc, or the real downstream function), never the LLM.
Today is fixed: 2026-11-17. Expectations are the CURRENT behaviour
(green on base, like E733): each K2 case carries a comment saying what
Q19 says it SHOULD be. 0 LLM / MES / DB / Redis.

K2 = a place that decides differently from Q19 (user sees a wider frame
or a made-up hour instead of khong_ro). K1 = consistent (reads only the
frame E721 already cleaned, display-only, or asks back).

Chay: python tests/test_e742_e721_noi_doc_span.py (tu Backend, python3)."""
import copy
import datetime as _dt
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:300])


from app.planner import cho_bo_sung as cbs  # noqa: E402
from app.planner import future_period as fp  # noqa: E402
from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import kieu_thoi_gian as kt  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.adapters import dem_serial_service as ds  # noqa: E402

_HN = _dt.date(2026, 11, 17)
_BG = _dt.datetime(2026, 11, 17, 10, 0, tzinfo=_dt.timezone.utc)


def _kk(cau, tg, cum=None):
    k = {"loai_cau": "data", "chi_so": ["oee"]}
    if cum is not None:
        k["cum_ky_nguyen_van"] = cum
    k["thoi_gian"] = tg
    return hc.kiem_khung(copy.deepcopy({"kind": "data", "khung": k}), cau, {})


def _ticket(tg):
    return {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["san_luong"],
            "thoi_gian": tg}


def _via_ticket(cau, tk):
    leg = ta.to_legacy_obj(copy.deepcopy(tk), question=cau)
    k = copy.deepcopy(leg.get("khung") or {})
    k.setdefault("loai_cau", "data")
    k.setdefault("chi_so", ["oee"])
    r = hc.kiem_khung({"kind": "data", "khung": k}, cau, {})
    return r.get("thoi_gian") if r else None


def _moc(fr):
    return kt.doi_moc(fr, _HN, _BG, "san_xuat") if isinstance(fr, dict) else None


# E742 K2 -> E774: ticket_adapter.py _TIME_COPY_FIELDS/copy loop — dung
# theo Q19 la khong_ro (bo ngay 21/10 khoi ky_lich lam khung rong thanh
# ca thang 10, phai hoi lai). Tren goc E774 khung da ra khong_ro san qua
# _stray_value_field (E619); ca nay ghim lai dung ky vong do.
_fr_b = _via_ticket("loi ngay 21/10 thang truoc", _ticket(
    {"kieu": "ky_lich", "nguyen_van": "thang truoc", "don_vi": "thang", "vi_tri": "truoc",
     "ngay_nguyen_van": "21", "thang_nguyen_van": "10"}))
_moc_b = _moc(_fr_b)
check("(K2) ticket ky_lich + ngay/thang phang -> khong_ro, hoi lai",
      isinstance(_fr_b, dict) and _fr_b.get("kieu") == "khong_ro"
      and isinstance(_moc_b, kt.HoiLai), (_fr_b, _moc_b))
# E742 K2 -> E774: ticket_adapter.py flat comprehension — dung theo Q19
# la khong_ro (sub-frame ngay 21/10 bi bo truoc khi E721 thay, khung rong
# thanh ca thang 10). E774: _stray_subframe xet sub-frame la tai adapter,
# cung phan quyet khong_ro cua E721 loai 2.
_fr_c = _via_ticket("loi ngay 21/10 thang truoc", _ticket(
    {"kieu": "ky_lich", "nguyen_van": "thang truoc", "don_vi": "thang", "vi_tri": "truoc",
     "ngay": {"kieu": "ngay_ten", "nguyen_van": "ngay 21/10", "ngay_nguyen_van": "21",
              "thang_nguyen_van": "10"}}))
_moc_c = _moc(_fr_c)
check("(K2) ticket ky_lich + sub-frame ngay long -> khong_ro, hoi lai",
      isinstance(_fr_c, dict) and _fr_c.get("kieu") == "khong_ro"
      and isinstance(_moc_c, kt.HoiLai), (_fr_c, _moc_c))
# E742 K2 -> E774: ticket_adapter.py _morning_start — dung theo Q19 la
# khong_ro (gio 'sang' khong co trong cau, E721 (6) doi hoi lai neu thay
# no). E774: _morning_start chi pop span khi span nam trong cum ky cua
# khung; span la duoc giu lai cho E721 (6) quyet.
_fr_d = _via_ticket("san luong hom nay", _ticket(
    {"kieu": "trong_ngay", "nguyen_van": "hom nay",
     "gio_bat_dau_nguyen_van": "sang", "ket_thuc": "bay_gio"}))
_moc_d = _moc(_fr_d)
check("(K2) ticket gio 'sang' la -> khong_ro, hoi lai",
      isinstance(_fr_d, dict) and _fr_d.get("kieu") == "khong_ro"
      and isinstance(_moc_d, kt.HoiLai), (_fr_d, _moc_d))
# K1 doi chung: gio co so la thi E721 van bat (ticket_adapter.py:359).
_fr_k1a = _via_ticket("san luong hom nay", _ticket(
    {"kieu": "trong_ngay", "nguyen_van": "hom nay", "bat_dau": "gio",
     "gio_bat_dau_nguyen_van": "8 gio sang", "ket_thuc": "bay_gio"}))
check("(K1) ticket gio '8 gio sang' la -> khong_ro",
      isinstance(_fr_k1a, dict) and _fr_k1a.get("kieu") == "khong_ro"
      and isinstance(_moc(_fr_k1a), kt.HoiLai), (_fr_k1a, _moc(_fr_k1a)))
# K1 doi chung: 'sang' THAT trong cau thi dau_ca la dung (ticket_adapter.py:353).
_fr_k1b = _via_ticket("san luong sang nay", _ticket(
    {"kieu": "trong_ngay", "nguyen_van": "sang nay",
     "gio_bat_dau_nguyen_van": "sang", "ket_thuc": "bay_gio"}))
_moc_k1b = _moc(_fr_k1b)
check("(K1) ticket gio 'sang' that -> dau_ca, giu ngay hom nay",
      isinstance(_fr_k1b, dict) and _fr_k1b.get("bat_dau") == "dau_ca" and isinstance(_moc_k1b, dict)
      and (_moc_k1b.get("from"), _moc_k1b.get("to"), _moc_k1b.get("gio_tu"), _moc_k1b.get("gio_den"))
      == ("2026-11-17", "2026-11-17", "06:00", "17:00"), (_fr_k1b, _moc_k1b))
# K1 doi chung: doi_moc tren khung khong_ro cua E721 thi hoi lai (kieu_thoi_gian.py:1930).
_fr_k1c = _kk("loi ngay 21/10 thang truoc",
              {"kieu": "ky_lich", "nguyen_van": "thang truoc", "don_vi": "thang", "vi_tri": "truoc",
               "ngay": {"kieu": "ngay_ten", "nguyen_van": "ngay 21/10", "ngay_nguyen_van": "21",
                        "thang_nguyen_van": "10"}}, "thang truoc")
_fr_k1c = _fr_k1c.get("thoi_gian") if _fr_k1c else None
check("(K1) legacy ky_lich + ngay -> khong_ro, doi_moc hoi lai",
      isinstance(_fr_k1c, dict) and _fr_k1c.get("kieu") == "khong_ro"
      and isinstance(_moc(_fr_k1c), kt.HoiLai), (_fr_k1c, _moc(_fr_k1c)))
# K1: khung_tu_phieu khong dem gio tu khung khong_ro (dem_serial_service.py:1234).
check("(K1) khung_tu_phieu(khong_ro) -> None",
      ds.khung_tu_phieu({"thoi_gian": {"kieu": "khong_ro", "nguyen_van": "thang truoc"}}) is None,
      ds.khung_tu_phieu({"thoi_gian": {"kieu": "khong_ro", "nguyen_van": "thang truoc"}}))
# K1: future_period khong lay gio tu khung khong_ro (future_period.py:66).
_plan_kr = {"khung": {"thoi_gian": {"kieu": "khong_ro", "nguyen_van": "thang truoc"}},
            "time_result": {"hoi_lai": "khong_ro", "nguyen_van": "thang truoc"}, "args": {}}
check("(K1) future_start_hour(khong_ro) -> None",
      fp.future_start_hour(_plan_kr, "2026-11-17") is None,
      fp.future_start_hour(_plan_kr, "2026-11-17"))
# K1: cho_bo_sung khong ghep cau tra loi khong co cua so (cho_bo_sung.py:98).
_muc_cho = {"tool": "san_luong", "cau_goc": "loi thang truoc", "thieu": "khung_gio",
            "luc": "2026-11-17T09:00:00+07:00"}
_ticket_kr = {"kind": "data", "tool": "san_luong", "missing": [], "args": {},
               "khung": {"thoi_gian": {"kieu": "khong_ro", "nguyen_van": "thang truoc"}},
               "time_result": {"hoi_lai": "khong_ro", "nguyen_van": "thang truoc"}}
_bay_gio_cho = _dt.datetime(2026, 11, 17, 9, 5, tzinfo=_dt.timezone(_dt.timedelta(hours=7)))
_tw_kr = cbs._ticket_window(_ticket_kr)
_hop_kr = cbs.apply_ticket(_muc_cho, _ticket_kr, _bay_gio_cho)
check("(K1) cho_bo_sung(khong_ro) -> khong ghep", _tw_kr is None and _hop_kr is None, (_tw_kr, _hop_kr))
# K1 doi chung: day_span hop le (ngay nay, khong moc) duoc hoan thien (ticket_adapter.py:395).
_fr_k1d = _via_ticket("san luong hom nay", _ticket(
    {"kieu": "trong_ngay", "nguyen_van": "hom nay", "vi_tri": "nay"}))
_moc_k1d = _moc(_fr_k1d)
check("(K1) ticket trong_ngay ngay nay khong moc -> dau_ngay_lam_viec den gio",
      isinstance(_fr_k1d, dict) and _fr_k1d.get("bat_dau") == "dau_ngay_lam_viec"
      and _fr_k1d.get("ket_thuc") == "bay_gio" and isinstance(_moc_k1d, dict)
      and (_moc_k1d.get("from"), _moc_k1d.get("to")) == ("2026-11-17", "2026-11-17"),
      (_fr_k1d, _moc_k1d))

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT \u2014 0 loi / %d ca" % total if fails == 0 else "HONG \u2014 %d loi / %d ca" % (fails, total))  # result line for run_all (_SCORE_RES)
sys.exit(1 if fails else 0)
