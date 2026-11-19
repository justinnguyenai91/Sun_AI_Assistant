# -*- coding: utf-8 -*-
"""PR-S2 (GS-QUYET E39/E40): deterministic rules moved out of the prompt into code.

Zero LLM / MES / DB: calls the selector, frame and time functions directly.
Cases:
  H  how-to frame (chu_the=cach_dung) -> chat, whatever kind the model wrote
  D  from/to the model wrote are dropped by _validate; the LLM hoi_sau plan takes the period from the
     question, else from the table on screen
  C  shift key from the verbatim phrase: "ca 2" -> ca_2, "ca 2 12h" -> ca_2_12h, "ca đêm" -> ca_dem,
     "2조" -> ca_2, two numbers / two named shifts / no shift word -> None
  T  E40/H60: a named month ("Tháng 9", "9월") in a ky_lich or gan_day frame is that month, never the last
     9 months; counted spans ("9 tháng qua", "최근 9개월", "last 2 weeks") stay counted
  A  E40/H64: dem_serial new question with its own period and no machine -> data, no missing key;
     the same question with no period, or one naming "1 máy", still asks for the machine
Run: python tests/test_pr_s2_deterministic.py (from Backend, venv python). Last line "DAT — 0 loi / N ca"."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.planner import hieu_cau, kieu_thoi_gian, tool_selector  # noqa: E402

LOI = []
N = 0


def check(name, ok, detail=""):
    global N
    N += 1
    if not ok:
        LOI.append(name)
        print("  SAI %s %s" % (name, detail))


CTX = {"factory_code": "FAC01"}

# H: how-to frame -> chat
for kind in ("data", "about_result", "clarify"):
    obj = {"kind": kind, "tool": "san_luong", "args": {"factory": "TMS"}}
    out = tool_selector._validate(obj, dict(CTX), {"chu_the": "cach_dung"}, "cách tạo phiếu nhập kho")
    check("H-%s" % kind, out == {"kind": "chat"}, out)
out = tool_selector._validate({"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}, dict(CTX),
                              {"chu_the": "san_luong"}, "sản lượng hôm nay")
check("H-other-subject-stays-data", isinstance(out, dict) and out.get("kind") == "data", out)

# D: model dates dropped; hoi_sau period from code
obj = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS", "from": "2020-01-01", "to": "2020-01-31"}}
out = tool_selector._validate(obj, dict(CTX), {"chu_the": "san_luong"}, "sản lượng TMS")
args = (out or {}).get("args") or {}
check("D-validate-drops-dates", "from" not in args and "to" not in args, args)
plan = {"kind": "data", "tool": "hoi_sau", "args": {"from": "2020-01-01", "to": "2020-01-31", "chi_so": "loi"},
        "khung": {"thoi_gian": {"kieu": "ky_lich", "nguyen_van": "tháng 9 năm 2025", "don_vi": "thang"}}}
out = tool_selector._llm_hoi_sau_plan(plan, "vì sao lỗi tháng 9 năm 2025 cao", {})
check("D-hoi-sau-question-period", (out["args"].get("from"), out["args"].get("to")) == ("2025-09-01", "2025-09-30"),
      out["args"])
# KHOAN-BO-DOC-GIO-HOI-SAU (E458): khong khung, khong ngu canh -> khong tu bia ky tu cau.
tool_selector._khung_luot.set(None)
out = tool_selector._llm_hoi_sau_plan({"kind": "data", "tool": "hoi_sau", "args": {"chi_so": "loi"}},
                                     "vì sao lỗi tháng 9 năm 2025 cao", {})
check("D-hoi-sau-no-frame-no-period", "from" not in out["args"] and "to" not in out["args"], out["args"])
# KHOAN-BO-DOC-GIO-HOI-SAU (E458): hai ca ctx dung plan KHONG khung (plan tren da gan khung 9/2025).
plan_khong_khung = {"kind": "data", "tool": "hoi_sau", "args": {"chi_so": "loi"}}
out = tool_selector._llm_hoi_sau_plan(plan_khong_khung, "vì sao lỗi cao vậy", {"last_time_from": "2026-10-01",
                                                                             "last_time_to": "2026-10-31T23:59"})
check("D-hoi-sau-screen-period", (out["args"].get("from"), out["args"].get("to")) == ("2026-10-01", "2026-10-31"),
      out["args"])
out = tool_selector._llm_hoi_sau_plan(plan_khong_khung, "vì sao lỗi cao vậy", {})
check("D-hoi-sau-no-period", "from" not in out["args"] and "to" not in out["args"], out["args"])

# C: shift key from the verbatim phrase
dm = hieu_cau._khung_ontology()
cfg = dm.get("ca_dau_hieu")
values = ((dm.get("pham_vi") or {}).get("ca") or {}).get("gia_tri")
for phrase, question, want in [
    ("ca 2", "sản lượng ca 2 hôm nay", "ca_2"),
    ("ca 2 12h", "sản lượng ca 2 12h hôm nay", "ca_2_12h"),
    ("ca 2", "sản lượng ca 2 (ca 12 tiếng) hôm qua", "ca_2_12h"),
    ("ca đêm", "sản lượng ca đêm hôm qua", "ca_dem"),
    ("2조", "오늘 2조 생산량", "ca_2"),
    ("ca 1 và ca 2", "sản lượng ca 1 và ca 2", None),
    ("ca ngày ca đêm", "sản lượng ca ngày ca đêm", None),
    ("line 2", "sản lượng line 2", None),
    ("ca 9", "sản lượng ca 9", None),
]:
    got = hieu_cau._ca_from_phrase(phrase, hieu_cau._chuan(question), cfg, values)
    check("C-%s" % phrase, got == want, "want %r got %r" % (want, got))

# T: named month vs counted span (E40, H60)
today, now = dt.date(2026, 10, 22), dt.datetime(2026, 10, 22, 10, 0)
for kieu, nv, extra, want in [
    ("ky_lich", "Tháng 9", {"don_vi": "thang", "vi_tri": "truoc"}, ("2026-09-01", "2026-09-30")),
    ("ky_lich", "9월", {"don_vi": "thang", "vi_tri": "truoc"}, ("2026-09-01", "2026-09-30")),
    ("gan_day", "Tháng 9", {"don_vi": "thang", "so_nguyen_van": "Tháng 9"}, ("2026-09-01", "2026-09-30")),
    ("gan_day", "9월", {"don_vi": "thang", "so_nguyen_van": "9월"}, ("2026-09-01", "2026-09-30")),
    ("ky_lich", "tháng 9 năm 2025", {"don_vi": "thang", "vi_tri": "truoc"}, ("2025-09-01", "2025-09-30")),
    # E300 GS E541 Q2: counted ky_lich span gets the E483 +1 day
    ("ky_lich", "9 tháng qua", {"don_vi": "thang", "vi_tri": "truoc"}, ("2026-01-23", "2026-10-22")),
    ("ky_lich", "최근 9개월", {"don_vi": "thang", "vi_tri": "truoc"}, ("2026-01-23", "2026-10-22")),
    ("ky_lich", "last 2 weeks", {"don_vi": "tuan", "vi_tri": "truoc"}, ("2026-10-09", "2026-10-22")),
    ("ky_lich", "tháng trước", {"don_vi": "thang", "vi_tri": "truoc"}, ("2026-09-01", "2026-09-30")),
]:
    frame = dict(extra, kieu=kieu, nguyen_van=nv)
    r = kieu_thoi_gian.doi_moc(frame, today, now, "kho")
    got = (str(r.get("from"))[:10], str(r.get("to"))[:10]) if isinstance(r, dict) else getattr(r, "ly_do", r)
    check("T-%s-%s" % (kieu, nv), got == want, "want %r got %r" % (want, got))

# A: dem_serial aggregate by own period (E40, H64)
Q14 = "오늘 TMS에서 시리얼이 몇 개 스캔됐어?"
obj = {"kind": "clarify", "tool": "dem_serial", "missing": ["may"], "args": {"factory": "TMS"}}
frame = {"thoi_gian": {"kieu": "ky_lich", "nguyen_van": "오늘", "don_vi": "ngay", "vi_tri": "nay"}, "doi_tuong": []}
out = tool_selector._validate(dict(obj), dict(CTX), frame, Q14)
check("A-own-period-whole-factory", isinstance(out, dict) and out.get("kind") == "data" and not out.get("missing"), out)
out = tool_selector._validate(dict(obj), dict(CTX), dict(frame, thoi_gian={"kieu": "khong_co"}), "TMS 시리얼 몇 개?")
check("A-no-period-asks", isinstance(out, dict) and "may" in (out.get("missing") or []), out)
out = tool_selector._validate(dict(obj), dict(CTX), dict(frame, tham_chieu_cau_truoc=True), "còn hôm nay?")
check("A-follow-up-asks", isinstance(out, dict) and "may" in (out.get("missing") or []), out)
out = tool_selector._validate(dict(obj), dict(CTX), frame, "hôm nay 1 máy chạy bao nhiêu serial?")
check("A-one-unnamed-machine-asks", isinstance(out, dict) and "may" in (out.get("missing") or []), out)

print("DAT — 0 loi / %d ca" % N if not LOI else "HONG — %d loi / %d ca" % (len(LOI), N))
