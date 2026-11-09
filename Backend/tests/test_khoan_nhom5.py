# -*- coding: utf-8 -*-
"""KHOAN-B9-NHOM5-V1 (group 5): two time-frame completion rules in the
ticket adapter. Expectations are stated from the rules in words; all
tickets and sentences below are hand-written for this test.
V2 adds rule 3 (maintenance schedule = next occurrence of a named month,
H60) and rule 4 (present-tense = today stated in the time schema, GS E82).

Rule 1 (trong_ngay, day = today, no start mark): a frame that declares
"today" (ngay vi_tri=nay) and names no start mark and no end other than
"until now" is the working day so far: the time engine's own
dau_ngay_lam_viec -> bay_gio reading (the same values a fully marked
frame carries). The adapter completes those two marks; a frame naming
an hour, an end-of-shift end, or another day is left exactly as sent.

Rule 2 (tu_moc_den_nay start anchor): the moc sub-frame names a start
point. The time engine reads a "from the start of <period>" span as a
moc whose end is today (the period is still running) and a whole past
period span as the period itself; both name the same start point, so a
prefix moc span matches the descriptor when its start equals the
descriptor's own start and its end is the descriptor's end or today.
A descriptor that computes no range (a unit with no position) falls
through to the named-date descriptor the ticket also carries.

Run: python tests/test_khoan_nhom5.py (from Backend).
Last line "DAT — 0 loi / N ca".
"""
import io
import os
import sys
from datetime import date, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import hieu_cau  # noqa: E402
from app.planner import kieu_thoi_gian as kt  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402

ERRORS = []
COUNT = [0]


def check(name, ok, detail=""):
    COUNT[0] += 1
    if not ok:
        ERRORS.append(name)
        print("SAI %s %s" % (name, detail))


def ticket(**over):
    base = {
        "loai_cau": "du_lieu", "cong_cu": "", "chi_so": [], "y_dinh": "",
        "nha_may": "", "nha_may_nguyen_van": "",
        "thoi_gian": {"kieu": "khong_co", "nguyen_van": "", "don_vi": "",
                      "vi_tri": "", "so_nguyen_van": "", "ngay_nguyen_van": "",
                      "thang_nguyen_van": "", "nam_nguyen_van": "", "bat_dau": "",
                      "ket_thuc": "", "gio_bat_dau_nguyen_van": "",
                      "gio_ket_thuc_nguyen_van": "", "ca_nguyen_van": "",
                      "tu_nguyen_van": "", "den_nguyen_van": ""},
        "doi_tuong": [], "pham_vi": [], "chia_theo": [],
        "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
        "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
        "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
        "tham_chieu": "khong", "thieu": [],
        "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": [],
    }
    base.update(over)
    return base


def _tg_ticket(**tg_over):
    tk = ticket(cong_cu="san_luong", chi_so=["actual_production_qty"],
                doi_tuong=[{"loai": "line", "nguyen_van": "CA01"}])
    tk["thoi_gian"].update(tg_over)
    return tk


def _ftg(tk):
    return (ta.to_legacy_obj(tk).get("khung") or {}).get("thoi_gian") or {}


# --- Rule 1: trong_ngay / today with no start mark gets the day-so-far marks
_f = _ftg(_tg_ticket(kieu="trong_ngay", nguyen_van="hnay", vi_tri="nay"))
check("today, both marks empty -> working-day start to now",
      _f.get("bat_dau") == "dau_ngay_lam_viec" and _f.get("ket_thuc") == "bay_gio"
      and _f.get("ngay") == {"vi_tri": "nay"}, _f)
_f = _ftg(_tg_ticket(kieu="trong_ngay", nguyen_van="hnay", vi_tri="nay",
                     ket_thuc="bay_gio"))
check("today, only end marked as now -> start completed",
      _f.get("bat_dau") == "dau_ngay_lam_viec" and _f.get("ket_thuc") == "bay_gio", _f)
_f = _ftg(_tg_ticket(kieu="trong_ngay", nguyen_van="tu 7h sang toi gio",
                     vi_tri="nay", bat_dau="gio", gio_bat_dau_nguyen_van="7h sang",
                     ket_thuc="bay_gio"))
check("today with an hour start is left as sent",
      _f.get("bat_dau") == "gio" and "dau_ngay_lam_viec" not in str(_f), _f)
_f = _ftg(_tg_ticket(kieu="trong_ngay", nguyen_van="hom qua", vi_tri="truoc"))
check("yesterday with no marks is NOT completed (no rule for a past day)",
      "bat_dau" not in _f and "ket_thuc" not in _f, _f)
_f = _ftg(_tg_ticket(kieu="trong_ngay", nguyen_van="hnay", vi_tri="nay",
                     ket_thuc="het_ca"))
check("today ending at end-of-shift is left as sent",
      "bat_dau" not in _f and _f.get("ket_thuc") == "het_ca", _f)
_kh = hieu_cau.kiem_khung(
    ta.to_legacy_obj(_tg_ticket(kieu="trong_ngay", nguyen_van="hnay", vi_tri="nay")),
    "san luong hnay cua line CA01", {})
check("kiem_khung keeps the completed today frame",
      isinstance(_kh, dict)
      and (_kh.get("thoi_gian") or {}).get("bat_dau") == "dau_ngay_lam_viec", _kh)
_today = date(2026, 11, 4)
_rg = kt.doi_moc({"kieu": "trong_ngay", "nguyen_van": "hnay",
                  "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ngay_lam_viec",
                  "ket_thuc": "bay_gio"},
                 _today, datetime(2026, 11, 4, 10, 30, tzinfo=kt.VN), "san_xuat")
check("the completed frame resolves to today",
      isinstance(_rg, dict) and str(_rg.get("from"))[:10] == "2026-11-04"
      and str(_rg.get("to"))[:10] == "2026-11-04", _rg)

# --- Rule 2: tu_moc_den_nay start anchor
_f = _ftg(_tg_ticket(kieu="tu_moc_den_nay", nguyen_van="từ đầu tháng 9 đến giờ",
                     don_vi="thang", thang_nguyen_van="tháng 9"))
check("unit without position falls through to the named-month descriptor",
      (_f.get("moc") or {}).get("kieu") == "ngay_ten", _f)
_f = _ftg(_tg_ticket(kieu="tu_moc_den_nay", nguyen_van="từ đầu tháng này đến giờ",
                     don_vi="thang", vi_tri="nay"))
check("start of the running month builds a ky_lich moc",
      (_f.get("moc") or {}).get("kieu") == "ky_lich"
      and (_f.get("moc") or {}).get("don_vi") == "thang", _f)
_f = _ftg(_tg_ticket(kieu="tu_moc_den_nay", nguyen_van="từ tháng trước tới nay",
                     don_vi="thang", vi_tri="truoc"))
check("whole past month anchor still builds its moc (control)",
      (_f.get("moc") or {}).get("kieu") == "ky_lich"
      and (_f.get("moc") or {}).get("vi_tri") == "truoc", _f)
_f = _ftg(_tg_ticket(kieu="tu_moc_den_nay", nguyen_van="từ đầu năm tới nay"))
check("no descriptor fields -> no moc (control)", "moc" not in _f, _f)
_f = _ftg(_tg_ticket(kieu="tu_moc_den_nay", nguyen_van="từ đầu tháng 9 đến giờ",
                     don_vi="thang", thang_nguyen_van="tháng 9"))
_rg = kt.doi_moc(_f, date.today(),
                 datetime.now(kt.VN).replace(hour=12, minute=0), "san_xuat")
check("the named-month moc resolves from that month's first day to today",
      isinstance(_rg, dict)
      and str(_rg.get("from"))[:10] == "%04d-09-01" % date.today().year
      and str(_rg.get("to"))[:10] == date.today().isoformat(), _rg)

# --- V2 rule 3 (H60, GS E100): a maintenance schedule names the NEXT
# occurrence of a named month; a production schedule keeps the nearest
# occurrence on either side. The axis for each entity is read from the
# ontology mapping itself; expectations are stated from the rule in words
# at a fixed reference day (2026-10-16, as in the measured round).
import yaml as _yaml  # noqa: E402

with open(os.path.join(BACKEND, "app", "config", "ontology.yaml"), encoding="utf-8") as _fh:
    _ONT = _yaml.safe_load(_fh)
_MAP = _ONT["khung"]["thoi_gian_loai_so"]
_REF = date(2026, 10, 16)
_BG = datetime(2026, 10, 16, 10, 30, tzinfo=kt.VN)


def _named_month(month_text, loai_so, ref=_REF):
    r = kt.doi_moc({"kieu": "ngay_ten", "nguyen_van": month_text,
                    "thang_nguyen_van": month_text},
                   ref, ref and datetime(ref.year, ref.month, ref.day, 10, 30, tzinfo=kt.VN), loai_so)
    return (str(r.get("from"))[:10], str(r.get("to"))[:10]) if isinstance(r, dict) else r


check("V2 maintenance axis is its own axis, production keeps ke_hoach",
      _MAP.get("maintenance_schedule") not in (None, "ke_hoach")
      and _MAP.get("production_schedule") == "ke_hoach", _MAP)
check("V2 maintenance: month 7 already passed in Oct -> month 7 next year",
      _named_month("tháng 7", _MAP["maintenance_schedule"]) == ("2027-07-01", "2027-07-31"),
      _named_month("tháng 7", _MAP["maintenance_schedule"]))
check("V2 maintenance: month 12 still ahead -> month 12 this year",
      _named_month("tháng 12", _MAP["maintenance_schedule"]) == ("2026-12-01", "2026-12-31"),
      _named_month("tháng 12", _MAP["maintenance_schedule"]))
check("V2 maintenance: the running month stays this year",
      _named_month("tháng 10", _MAP["maintenance_schedule"]) == ("2026-10-01", "2026-10-31"),
      _named_month("tháng 10", _MAP["maintenance_schedule"]))
check("V2 production schedule: month 7 in Oct stays the nearest (past) one",
      _named_month("tháng 7", _MAP["production_schedule"]) == ("2026-07-01", "2026-07-31"),
      _named_month("tháng 7", _MAP["production_schedule"]))
check("V2 actual figures: month 7 in Oct stays last occurrence (control)",
      _named_month("tháng 7", _MAP["production"]) == ("2026-07-01", "2026-07-31"),
      _named_month("tháng 7", _MAP["production"]))

# --- V2 rule 4 (GS E82): R3.8 reaches the LLM through the existing time
# schema — the thoi_gian.kieu field description of the ticket schema states
# that a present-tense data question with no period phrase is today
# (trong_ngay, vi_tri nay), not khong_co.
from app.planner import ticket_schema as _ts  # noqa: E402

_SCH = _ts.build_ticket_schema()
_KIEU_DESC = (((_SCH.get("properties") or {}).get("thoi_gian") or {}).get("properties") or {}).get("kieu", {}).get("description", "")
check("V2 time schema states present-tense = today, not khong_co",
      "present-tense" in _KIEU_DESC and "today" in _KIEU_DESC
      and "trong_ngay" in _KIEU_DESC and "khong_co" in _KIEU_DESC, _KIEU_DESC)

# --- V2 rule 5 (GS E82, measured shape): a present-tense ticket declares
# today (trong_ngay, vi_tri=nay) with NO period phrase at all — after the
# adapter completes the marks, the frame check must keep the frame: it
# anchors its period in its own fields. A past-day frame without a
# verbatim still drops (control), as does any other kind without one.
_f = _ftg(_tg_ticket(kieu="trong_ngay", vi_tri="nay"))
check("V2 present-tense today frame completed by the adapter",
      _f.get("bat_dau") == "dau_ngay_lam_viec" and _f.get("ket_thuc") == "bay_gio"
      and "nguyen_van" not in _f, _f)
_kh = hieu_cau.kiem_khung(
    ta.to_legacy_obj(_tg_ticket(kieu="trong_ngay", vi_tri="nay")),
    "nha may dang chay may line", {})
check("V2 kiem_khung keeps the verbatim-less today frame",
      isinstance(_kh, dict) and (_kh.get("thoi_gian") or {}).get("kieu") == "trong_ngay", _kh)
_kh = hieu_cau.kiem_khung(
    {"khung": {"kind": "data", "chu_the": "san_xuat", "tool": "san_luong", "args": {},
               "thoi_gian": {"kieu": "trong_ngay", "ngay": {"vi_tri": "truoc"},
                             "bat_dau": "dau_ngay_lam_viec", "ket_thuc": "bay_gio"}}},
    "nha may chay may line hom qua", {})
check("V2 a past-day frame without verbatim still drops (control)",
      not (isinstance(_kh, dict) and (_kh.get("thoi_gian") or {}).get("kieu")), _kh)

# --- V2 rule 6 (measured shape): a khoang ticket whose endpoints are a
# "start of <month>" start and an "until now" end is a tu_moc_den_nay in
# substance; the engine reads the whole phrase as one since-* span, so the
# adapter rebuilds it with the month as its moc. A plain khoang with two
# readable endpoints stays a khoang (control).
_f = _ftg(_tg_ticket(kieu="khoang", nguyen_van="từ đầu tháng 9 đến giờ",
                     tu_nguyen_van="đầu tháng 9", den_nguyen_van="đến giờ"))
check("V2 since-phrase khoang rebuilds as tu_moc_den_nay with a named-month moc",
      _f.get("kieu") == "tu_moc_den_nay" and (_f.get("moc") or {}).get("kieu") == "ngay_ten", _f)
_rg = kt.doi_moc(_f, date.today(),
                 datetime.now(kt.VN).replace(hour=12, minute=0), "san_xuat")
check("V2 the rebuilt frame resolves from that month's first day to today",
      isinstance(_rg, dict)
      and str(_rg.get("from"))[:10] == "%04d-09-01" % date.today().year
      and str(_rg.get("to"))[:10] == date.today().isoformat(), _rg)
_f = _ftg(_tg_ticket(kieu="khoang", nguyen_van="từ tuần trước đến tuần này",
                     tu_nguyen_van="tuần trước", den_nguyen_van="tuần này"))
check("V2 a plain khoang with readable endpoints stays a khoang (control)",
      _f.get("kieu") == "khoang" and (_f.get("tu") or {}).get("kieu") == "ky_lich"
      and (_f.get("den") or {}).get("kieu") == "ky_lich", _f)

if ERRORS:
    print("HONG — %d loi / %d ca" % (len(ERRORS), COUNT[0]))
    sys.exit(1)
print("DAT — 0 loi / %d ca" % COUNT[0])
