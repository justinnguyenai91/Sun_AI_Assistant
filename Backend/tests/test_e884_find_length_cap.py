# -*- coding: utf-8 -*-
"""E884 — find() length cap (MAX_TIME_SCAN_CHARS, default 2000).

(a) A question exactly at the cap still reads its anchor like the short
    question; cap+1 reads nothing; 20.000 chars reads nothing in < 0,05 s.
    Short strings are pinned bit-for-bit, so the cap changes nothing <= cap.
(b) An overlong question carrying an anchor, through the real path
    to_legacy_obj -> kiem_khung -> doi_moc, asks back and yields no range.

Run:  python tests/test_e884_find_length_cap.py   (from Backend)
No Groq / MES. Last line prints 'Passed: <ok>/<total>' (run_all._SCORE_RES).
"""
import copy
import io
import os
import subprocess
import sys
import time
from datetime import date, datetime, timezone

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import time_expressions as te  # noqa: E402
from app.planner import hieu_cau  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner.kieu_thoi_gian import HoiLai, doi_moc  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


REF = date(2026, 10, 13)
NOW = datetime(2026, 10, 13, 9, 0, tzinfo=timezone.utc)
CAP = te.MAX_TIME_SCAN_CHARS


def pad_to(text, n):
    # Pad with filler AFTER the anchor; filler words carry no anchor.
    out = text
    while len(out) < n:
        out += " x"
    return out[:n]


def pair(q):
    f = te.find(q, REF)
    return (f["from"], f["to"]) if f else None


# ------------------------------------------------------------------ (a)
check("cap default is 2000", CAP == 2000, CAP)
short = "s\u1ea3n l\u01b0\u1ee3ng th\u00e1ng 9"
check("short month reads", pair(short) == ("2026-09-01", "2026-09-30"), pair(short))
check("short month pinned", te.find(short, REF) == {
    "from": "2026-09-01", "to": "2026-09-30", "key": "month",
    "lang": "vi", "text": "th\u00e1ng 9"}, te.find(short, REF))
check("short yesterday pinned",
      pair("s\u1ea3n l\u01b0\u1ee3ng h\u00f4m qua") == ("2026-10-12", "2026-10-12"),
      pair("s\u1ea3n l\u01b0\u1ee3ng h\u00f4m qua"))
check("short today pinned",
      pair("s\u1ea3n l\u01b0\u1ee3ng h\u00f4m nay") == ("2026-10-13", "2026-10-13"),
      pair("s\u1ea3n l\u01b0\u1ee3ng h\u00f4m nay"))
at_cap = pad_to(short, CAP)
check("at cap length is cap", len(at_cap) == CAP, len(at_cap))
check("at cap reads like short", pair(at_cap) == ("2026-09-01", "2026-09-30"), pair(at_cap))
over = pad_to(short, CAP + 1)
check("cap+1 length", len(over) == CAP + 1, len(over))
check("cap+1 reads nothing", te.find(over, REF) is None, te.find(over, REF))
long_q = pad_to(short, 20000)
t0 = time.process_time()
got_long = te.find(long_q, REF)
dt = time.process_time() - t0
check("20000 chars reads nothing", got_long is None, got_long)
check("20000 chars under 0.05 s", dt < 0.05, round(dt, 4))
# The single constant is honoured: shrinking it shrinks what find() reads.
old_cap = te.MAX_TIME_SCAN_CHARS
try:
    te.MAX_TIME_SCAN_CHARS = 10
    check("smaller cap reads nothing", te.find(short, REF) is None, te.find(short, REF))
finally:
    te.MAX_TIME_SCAN_CHARS = old_cap
# Env override, end to end in a fresh interpreter.
code = ("import sys; sys.path.insert(0, %r); from datetime import date; "
        "from app.planner import time_expressions as te; "
        "print(te.find('s\u1ea3n l\u01b0\u1ee3ng th\u00e1ng 9', date(2026, 10, 13)))") % BACKEND
env = dict(os.environ)
env["MAX_TIME_SCAN_CHARS"] = "5"
out = subprocess.run([sys.executable, "-c", code], capture_output=True,
                     text=True, env=env, timeout=120)
check("env override 5 reads nothing", out.stdout.strip() == "None", out.stdout.strip())
env["MAX_TIME_SCAN_CHARS"] = "not-a-number"
out = subprocess.run([sys.executable, "-c", code], capture_output=True,
                     text=True, env=env, timeout=120)
check("bad env keeps default 2000", "2026-09-01" in out.stdout, out.stdout.strip())
# ------------------------------------------------------------------ (b)
def ticket(**over):
    base = {
        "loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["actual_production_qty"],
        "y_dinh": "", "nha_may": "", "nha_may_nguyen_van": "",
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


LONG_NV = ("ng\u00e0y g\u1ea7n nh\u1ea5t c\u00f3 d\u1eef li\u1ec7u " + "x " * 10000)[:20000]
CAU_LONG = "s\u1ea3n l\u01b0\u1ee3ng line CA01 " + LONG_NV
tk = ticket(doi_tuong=[{"loai": "line", "nguyen_van": "CA01"}])
tk["thoi_gian"].update({"kieu": "latest_day_with_data", "nguyen_van": LONG_NV})
legacy = ta.to_legacy_obj(copy.deepcopy(tk))
frame = (legacy.get("khung") or {}).get("thoi_gian") or {}
check("legacy keeps long frame",
      frame.get("kieu") == "latest_day_with_data"
      and len(frame.get("nguyen_van") or "") == 20000, len(frame.get("nguyen_van") or ""))
kh = hieu_cau.kiem_khung(legacy, CAU_LONG, {})
check("kiem_khung drops overlong frame (ask back, no range)",
      not ((kh or {}).get("thoi_gian") or {}).get("kieu"), (kh or {}).get("thoi_gian"))
# The cap inside doi_moc itself, on the frame to_legacy_obj built: on the
# base this returns the 90-day window; with the cap it asks back. In
# production kiem_khung drops such a frame first (its own pre-existing
# 200-char verbatim rule, hieu_cau._CUM_TOI_DA), so this step verifies the
# cap at kieu_thoi_gian.py:2397 rather than the production path.
# doi_moc returns a HoiLai value (tool_selector checks hasattr(raw,
# "ly_do")); it may also raise one, so both shapes count as ask-back.
try:
    out_long = doi_moc(frame, REF, NOW, "kho")
except HoiLai as e:
    out_long = e
check("doi_moc long frame asks back",
      isinstance(out_long, HoiLai) and out_long.ly_do == "kieu_la", out_long)
# Control: the same chain with a short phrase returns a range, so the
# ask-back above is caused by the length, not by the frame kind.
SHORT_NV = "ng\u00e0y g\u1ea7n nh\u1ea5t c\u00f3 d\u1eef li\u1ec7u"
CAU_SHORT = "s\u1ea3n l\u01b0\u1ee3ng line CA01 " + SHORT_NV
tk2 = ticket(doi_tuong=[{"loai": "line", "nguyen_van": "CA01"}])
tk2["thoi_gian"].update({"kieu": "latest_day_with_data", "nguyen_van": SHORT_NV})
legacy2 = ta.to_legacy_obj(copy.deepcopy(tk2))
kh2 = hieu_cau.kiem_khung(legacy2, CAU_SHORT, {})
frame2 = (kh2 or {}).get("thoi_gian") or {}
check("kiem_khung keeps short frame", frame2.get("kieu") == "latest_day_with_data", frame2)
try:
    out2 = doi_moc(frame2, REF, NOW, "kho")
except HoiLai as e:
    out2 = {"hoi_lai": getattr(e, "ly_do", None)}
check("doi_moc short frame returns window",
      isinstance(out2, dict) and out2.get("from") == "2026-07-15"
      and out2.get("to") == "2026-10-13", out2)


def main():
    print("Passed: %d/%d" % (total - fails, total))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
