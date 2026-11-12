# -*- coding: utf-8 -*-
"""KHOAN-B9-NHOM5-V1 (group 5): two time-frame completion rules in the
ticket adapter. Expectations are stated from the rules in words; all
tickets and sentences below are hand-written for this test.
V2 adds rule 3 (maintenance schedule = next occurrence of a named month,
H60) and rule 4 (present-tense = today stated in the time schema, GS E82).
V3 narrows rule 4 to the current-state rule (GS E104), gates the V1/V2
completion and the verbatim waiver on a basis (GS E105: the user's own
period phrase, or a ticket with no figure metric), and adds rule 7: an
intraday window with both hours named by the user is a complete period.
V7 adds rule 8: that exemption holds only when the phrase names no day;
when the sentence itself names today, a still-future named window asks
back — including when the frame is rebuilt from an empty verdict, where
the rebuilt phrase must keep the day word attached to the hour range.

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

# --- V3 rule 4 (GS E104, narrows E82), as amended by GS E107 (b) in V5:
# the NARROW rule lives in ONE place only, prompt_spec R3.8; the
# thoi_gian.kieu schema description is exactly the pointer sentence to
# R3.8 (the V3 verbatim copy in the schema is superseded).
from app.planner import ticket_schema as _ts  # noqa: E402

_SCH = _ts.build_ticket_schema()
_KIEU_DESC = (((_SCH.get("properties") or {}).get("thoi_gian") or {}).get("properties") or {}).get("kieu", {}).get("description", "")
check("V5 time schema description is the R3.8 pointer only (GS E107)",
      _KIEU_DESC == "Time kind from the time grammar; present tense and a missing period follow R3.8."
      and "current state" not in _KIEU_DESC and "hard rule 6" not in _KIEU_DESC, _KIEU_DESC)
import yaml as _yaml2  # noqa: E402

with open(os.path.join(BACKEND, "app", "config", "prompt_spec.yaml"), encoding="utf-8") as _fh:
    _SPEC = _yaml2.safe_load(_fh)
_R38 = ""
for _sec in _SPEC["sections"]:
    for _r in _sec.get("rules") or []:
        if _r.get("id") == "R3.8":
            _R38 = _r.get("text", "")
check("V3 prompt R3.8 states the narrowed current-state rule",
      "current state" in _R38 and "means today (owner Q2)" in _R38
      and "figure over time" in _R38 and "asked back (hard rule 6)" in _R38
      and "present-tense data question" not in _R38, _R38)

# --- V3 rule 5 (GS E105, measured shapes): a verbatim-less today frame
# is completed and kept ONLY with a basis. Basis A: the ticket carries
# no figure metric — the current-state shape (owner Q2). Basis B: the
# user's own period phrase (rule 1 above, a metric ticket WITH a
# verbatim, still completed). A figure ticket (a chi_so is present)
# with NO period phrase has no basis: the adapter completes nothing
# and the frame check drops the frame, so the period ask-back runs.
_tk_state = ticket(cong_cu="san_luong", chi_so=[],
                   doi_tuong=[{"loai": "line", "nguyen_van": "CA01"}])
_tk_state["thoi_gian"].update(kieu="trong_ngay", vi_tri="nay")
_f = _ftg(_tk_state)
check("V3 current-state today frame (no metric) completed by the adapter",
      _f.get("bat_dau") == "dau_ngay_lam_viec" and _f.get("ket_thuc") == "bay_gio"
      and "nguyen_van" not in _f, _f)
_kh = hieu_cau.kiem_khung(
    ta.to_legacy_obj(_tk_state),
    "nha may dang chay may line", {})
check("V3 kiem_khung keeps the verbatim-less current-state frame",
      isinstance(_kh, dict) and (_kh.get("thoi_gian") or {}).get("kieu") == "trong_ngay", _kh)
_f = _ftg(_tg_ticket(kieu="trong_ngay", vi_tri="nay"))
check("V3 figure today frame (metric, no phrase) is NOT completed",
      "bat_dau" not in _f and "ket_thuc" not in _f, _f)
_kh = hieu_cau.kiem_khung(
    ta.to_legacy_obj(_tg_ticket(kieu="trong_ngay", vi_tri="nay")),
    "san luong TMS the nao", {})
check("V3 kiem_khung drops the verbatim-less figure frame (ask-back)",
      not (isinstance(_kh, dict) and (_kh.get("thoi_gian") or {}).get("kieu")), _kh)
_kh = hieu_cau.kiem_khung(
    ta.to_legacy_obj(_tg_ticket(kieu="trong_ngay", vi_tri="nay",
                                bat_dau="dau_ngay_lam_viec", ket_thuc="bay_gio")),
    "san luong TMS the nao", {})
check("V3 a fully marked figure frame without verbatim still drops",
      not (isinstance(_kh, dict) and (_kh.get("thoi_gian") or {}).get("kieu")), _kh)
_tk_state2 = ticket(cong_cu="san_luong", chi_so=[],
                    doi_tuong=[{"loai": "line", "nguyen_van": "CA01"}])
_tk_state2["thoi_gian"].update(kieu="trong_ngay", vi_tri="nay",
                               bat_dau="dau_ngay_lam_viec", ket_thuc="bay_gio")
_kh = hieu_cau.kiem_khung(
    ta.to_legacy_obj(_tk_state2),
    "nha may dang chay may line", {})
check("V3 a fully marked current-state frame without verbatim is kept",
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

# --- V3 rule 6 (continuation + moc identity, measured shapes): a
# continuation ticket (tham_chieu=cau_truoc) mints no today basis even
# with no metric and a period phrase — it inherits its question from
# the turn it continues. And a moc matched by a relative span keeps
# the descriptor's own named field when the span carries no identity.
_tk_cont = ticket(cong_cu="nhu_cau", chi_so=[], tham_chieu="cau_truoc",
                  doi_tuong=[{"loai": "line", "nguyen_van": "CA01"}])
_tk_cont["thoi_gian"].update(kieu="trong_ngay", nguyen_van="hiện tại",
                             vi_tri="nay", ket_thuc="bay_gio")
_f = _ftg(_tk_cont)
check("V3 continuation today frame is NOT completed (no minted basis)",
      "bat_dau" not in _f, _f)
_kh = hieu_cau.kiem_khung(
    ta.to_legacy_obj(_tk_cont), "vay thi hien tai thi sao", {})
check("V3 kiem_khung drops the continuation today frame (ask-back)",
      not (isinstance(_kh, dict) and (_kh.get("thoi_gian") or {}).get("kieu")), _kh)
_today_bak = ta._today
ta._today = lambda: date(2026, 10, 20)
try:
    _moc = ta._moc_subframe({"nguyen_van": "từ đầu tháng 10 đến giờ",
                             "don_vi": "thang", "vi_tri": "",
                             "thang_nguyen_van": "tháng 10"})
finally:
    ta._today = _today_bak
check("V3 moc matched by a relative span keeps the named month field",
      (_moc or {}).get("kieu") == "ngay_ten"
      and (_moc or {}).get("thang_nguyen_van") == "tháng 10", _moc)
_rg = kt.doi_moc({"kieu": "tu_moc_den_nay", "nguyen_van": "từ đầu tháng 10 đến giờ",
                  "moc": _moc},
                 date(2026, 10, 20), datetime(2026, 10, 20, 12, 0, tzinfo=kt.VN), "san_xuat")
check("V3 that moc resolves from the named month's first day to today",
      isinstance(_rg, dict) and str(_rg.get("from"))[:10] == "2026-10-01"
      and str(_rg.get("to"))[:10] == "2026-10-20", _rg)

# --- V3 rule 8 (selector text path): the deictic "now" key is the
# only text-mined basis a continuation turn loses; an explicit period
# word keeps its own key. The guard itself is pinned as a contract on
# the selector source (the select() path needs the full app to run).
from app.planner import time_expressions as _te
check("V3 find() classifies the deictic follow-up wording as key 'now'",
      (_te.find("Vậy thì hiện tại thì sao") or {}).get("key") == "now")
check("V3 find() classifies an explicit today word as key 'today' (not 'now')",
      (_te.find("còn hôm nay thì sao") or {}).get("key") == "today")
from pathlib import Path as _Path
_ts_src = (_Path(__file__).resolve().parents[1] / "app" / "planner" / "tool_selector.py").read_text(encoding="utf-8")
check("V3 selector drops a 'now' text period for a continuation turn frame",
      'period.get("key") == "now" and isinstance(khung_luot(), dict) and khung_luot().get("tham_chieu_cau_truoc") is True' in _ts_src)
check("V3 that drop marks the period unclear (no saved-period inheritance, gate asks)",
      'time_result = time_result or {"hoi_lai": "khong_ro", "nguyen_van": period.get("text", ""), "phrase": period.get("text", "")}' in _ts_src)

# --- V3 rule 7 (SR07 shape): an intraday window whose BOTH hours the
# user named is a complete period on its day — it resolves at any
# current time. Controls: a window ending "now" whose named start is
# still ahead keeps its ask-back, and a reversed named window stays an
# ask-back (khung_dao).
_F_GIO = {"kieu": "trong_ngay", "nguyen_van": "tu luc 19h04 den 20h04",
          "ngay": {"vi_tri": "nay"}, "bat_dau": "gio", "ket_thuc": "gio",
          "gio_bat_dau_nguyen_van": "19h04", "gio_ket_thuc_nguyen_van": "20h04"}
_rg = kt.doi_moc(_F_GIO, date(2026, 10, 15),
                 datetime(2026, 10, 15, 15, 0, tzinfo=kt.VN), "san_xuat")
check("V3 both-hours-named window resolves before its start time",
      isinstance(_rg, dict) and _rg.get("gio_tu") == "19:04" and _rg.get("gio_den") == "20:04"
      and str(_rg.get("from"))[:10] == "2026-10-15", _rg)
_hl = kt.doi_moc({"kieu": "trong_ngay", "nguyen_van": "hôm nay từ 14h đến 16h",
                  "ngay": {"vi_tri": "nay"}, "bat_dau": "gio", "ket_thuc": "gio",
                  "gio_bat_dau_nguyen_van": "14h", "gio_ket_thuc_nguyen_van": "16h"},
                 date(2026, 10, 15), datetime(2026, 10, 15, 10, 0, tzinfo=kt.VN), "san_xuat")
check("V3 named window on an explicitly named today, still future, asks back (control)",
      not isinstance(_hl, dict), _hl)
_hl = kt.doi_moc({"kieu": "trong_ngay", "nguyen_van": "tu 19h04 den gio",
                  "ngay": {"vi_tri": "nay"}, "bat_dau": "gio", "ket_thuc": "bay_gio",
                  "gio_bat_dau_nguyen_van": "19h04"},
                 date(2026, 10, 15), datetime(2026, 10, 15, 15, 0, tzinfo=kt.VN), "san_xuat")
check("V3 window ending now with a future start still asks back (control)",
      not isinstance(_hl, dict), _hl)
_hl = kt.doi_moc({"kieu": "trong_ngay", "nguyen_van": "tu 20h04 den 19h04",
                  "ngay": {"vi_tri": "nay"}, "bat_dau": "gio", "ket_thuc": "gio",
                  "gio_bat_dau_nguyen_van": "20h04", "gio_ket_thuc_nguyen_van": "19h04"},
                 date(2026, 10, 15), datetime(2026, 10, 15, 15, 0, tzinfo=kt.VN), "san_xuat")
check("V3 reversed named window still asks back (control)", not isinstance(_hl, dict), _hl)

# --- V7 rule 8 (32r replay shape): the real model returned an empty
# verdict for a sentence naming today plus a still-future named window.
# The deterministic rebuild must keep the named day in the phrase, so the
# future guard asks back instead of resolving the window silently. A
# rebuilt window naming no day keeps the V3 exemption, and a rebuilt
# window on a named past day still resolves on that day.
# E158 change (cu -> moi, ly do): the old rebuild re-read the raw sentence
# behind the empty verdict (kiem_khung_thoi_gian's sentence fallback) — the
# no-ticket path E158 removed. The frame now comes from the ticket's own
# time fields, via the adapter (to_legacy_obj), exactly as prod builds it.
def _rebuild(nv, vi_tri, gio_tu, gio_den, bg):
    tk = _tg_ticket(kieu="trong_ngay", nguyen_van=nv, vi_tri=vi_tri,
                    bat_dau="gio", ket_thuc="gio",
                    gio_bat_dau_nguyen_van=gio_tu, gio_ket_thuc_nguyen_van=gio_den)
    fr = _ftg(tk)
    return fr, kt.doi_moc(fr, date(2026, 10, 15), bg, "san_xuat")

_bg10 = datetime(2026, 10, 15, 10, 0, tzinfo=kt.VN)
_fr, _r8 = _rebuild("hôm nay từ 18h đến 20h", "nay", "18h", "20h", _bg10)
check("V7 rebuilt phrase keeps the named today attached to the range",
      "hôm nay" in str(_fr.get("nguyen_van") or ""), _fr)
check("V7 rebuilt future window on a named today asks back",
      not isinstance(_r8, dict), _r8)
_fr, _r8 = _rebuild("từ 18h đến 20h hôm nay", "nay", "18h", "20h", _bg10)
check("V7 rebuilt future window with today after the range asks back",
      not isinstance(_r8, dict), _r8)
_fr, _r8 = _rebuild("từ 19h đến 20h", "nay", "19h", "20h",
                    datetime(2026, 10, 15, 15, 0, tzinfo=kt.VN))
check("V7 rebuilt window naming no day still resolves (V3 control)",
      isinstance(_r8, dict) and _r8.get("gio_tu") == "19:00" and _r8.get("gio_den") == "20:00", _r8)
_fr, _r8 = _rebuild("từ 8h đến 10h hôm qua", "truoc", "8h", "10h", _bg10)
check("V7 rebuilt window on a named past day resolves on that day",
      isinstance(_r8, dict) and str(_r8.get("from"))[:10] == "2026-10-14"
      and _r8.get("gio_tu") == "08:00" and _r8.get("gio_den") == "10:00", _r8)

print(("DAT — 0 loi / %d ca" % COUNT[0]) if not ERRORS else ("HONG — %d loi / %d ca" % (len(ERRORS), COUNT[0])))
sys.exit(1 if ERRORS else 0)
