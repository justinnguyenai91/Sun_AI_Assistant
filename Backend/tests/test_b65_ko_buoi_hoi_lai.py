# -*- coding: utf-8 -*-
"""KHOAN-B65-KO-BUOI-HOILAI-V1: a bare ko hour range next to a day-part phrase
('7-9 오늘 오전') asks back instead of vanishing.

The V4/V5 guard drops the '오늘 오전' today match so the hour range is not
swallowed into a whole day, but hieu_thoi_gian left no trace, so the case
read as NONE (find None, no element). Now the drop leaves one time_window
hoi_lai on the day-part span, so find() stays None and the case reads ASK.
An anchor-bound day-part ('since this morning', '오늘 아침부터') is
unchanged: find() already returns None for it, so no trace is added there.

0 LLM / 0 MES: planner-only imports, fixed reference date.
Run: python tests/test_b65_ko_buoi_hoi_lai.py from Backend.
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.planner import time_expressions as te  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
import b65_8f_corpus as C  # noqa: E402

H = date(2026, 10, 18)
DAY = "2026-10-18"
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


# The 11 cases: 9 '<range> 오늘 <day-part>' + '1-3 분 오늘 오후' + '1-3 시간 오늘 오전'.
CASES = [("%s 오늘 %s" % (rng, part), "오늘 " + part)
         for rng in ("7-9", "1-3", "10-11") for part in ("오전", "오후", "저녁")]
CASES += [("1-3 분 오늘 오후", "오늘 오후"), ("1-3 시간 오늘 오전", "오늘 오전")]

for q, part in CASES:
    hs = te.hieu_thoi_gian(q, H)
    check("find None: %s" % q, te.find(q, H) is None, te.find(q, H))
    check("one hoi_lai trace: %s" % q,
          len(hs) == 1 and hs[0]["loai"] == "hoi_lai" and hs[0]["key"] == "time_window"
          and hs[0]["text"] == part and q[hs[0]["span"][0]:hs[0]["span"][1]] == part
          and hs[0]["from"] is None and hs[0]["to"] is None, hs)
    check("reads ASK: %s" % q, C.phan_loai(te, q, H) == "ASK", C.phan_loai(te, q, H))
    # Item 2: the new trace is never read as a date anchor.
    check("not a moc below: %s" % q, not te._co_moc_duoi(q, False), te._co_moc_duoi(q, False))
    check("not a moc below (moc only): %s" % q, not te._co_moc_duoi(q, True), te._co_moc_duoi(q, True))
    check("not a moc in the tail read: %s" % q, not te._doc_duoi_moc(q, len(q)), te._doc_duoi_moc(q, len(q)))

# Controls: a bare day-part still reads as today, a day-part before the
# range still wins the window, and a bare '오늘' after the range still reads today.
for q, text in [("오늘 오전", "오늘 오전"), ("오늘 오후", "오늘 오후")]:
    f = te.find(q, H)
    check("today kept: %s" % q, isinstance(f, dict) and f.get("from") == DAY and f.get("to") == DAY
          and f.get("key") == "today" and f.get("text") == text, f)
f = te.find("오전 7-9", H)
check("buoi before range still wins 07-09", isinstance(f, dict) and f.get("key") == "time_window"
      and f.get("gio_tu") == "07:00" and f.get("gio_den") == "09:00", f)
check("buoi before range reads WIN", C.phan_loai(te, "오전 7-9", H).startswith("WIN 07-09"),
      C.phan_loai(te, "오전 7-9", H))
f = te.find("7-9 오늘", H)
check("bare today after range still today", isinstance(f, dict) and f.get("key") == "today"
      and f.get("from") == DAY and f.get("to") == DAY, f)

# Anchors (V5) are unchanged: no trace is added for them.
f = te.find("since this morning", H)
hs = te.hieu_thoi_gian("since this morning", H)
check("anchor en still asks back", f is None, f)
check("anchor en gains no time_window trace",
      not any(x["key"] == "time_window" for x in hs), hs)
check("anchor ko still asks back", te.find("오늘 아침부터", H) is None, te.find("오늘 아침부터", H))
check("anchor ko gains no trace", te.hieu_thoi_gian("오늘 아침부터", H) == [],
      te.hieu_thoi_gian("오늘 아침부터", H))

# A recursive tail read is unchanged: the tail alone still reads as today.
check("tail alone still reads today", te._co_moc_duoi("오늘 오후", False), te._co_moc_duoi("오늘 오후", False))

# Ticket level: a stated day-part span is kept, a fabricated one is dropped;
# the trace never invents a whole-day window in the ticket args.
def _ticket(frame, args=None, missing=None):
    t = {"kind": "data", "tool": "dem_serial", "entity": "serial_count",
         "args": dict({"factory": "FAC01"}, **(args or {})),
         "missing": list(missing) if missing is not None else []}
    t["khung"] = frame
    return t

_Q = "7-9 오늘 오후 플라즈마 1호기 시리얼 몇 개"
_tk = _ticket({"doi_tuong": [{"nguyen_van": "플라즈마 1호기", "loai": "may"}],
               "thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "오늘 오후"}},
              args={"equipment": "PLASMA1"}, missing=[])
rp = ts._drop_fabricated_ticket_spans(_tk, _tk, _Q, {})
check("stated day-part span kept in frame", (rp.get("khung") or {}).get("thoi_gian") is not None, rp.get("khung"))
check("stated day-part invents no whole-day window",
      "from" not in (rp.get("args") or {}) and "to" not in (rp.get("args") or {}), rp.get("args"))
_tk2 = _ticket({"doi_tuong": [{"nguyen_van": "플라즈마 1호기", "loai": "may"}],
                "thoi_gian": {"kieu": "ky_lich", "nguyen_van": "어제"}},
               args={"equipment": "PLASMA1"}, missing=[])
rp2 = ts._drop_fabricated_ticket_spans(_tk2, _tk2, _Q, {})
check("fabricated time dropped from frame", "thoi_gian" not in (rp2.get("khung") or {}), rp2.get("khung"))
check("fabricated time asks back", (rp2.get("time_result") or {}).get("hoi_lai") == "khong_ro", rp2.get("time_result"))

print("DAT - 0 loi / %d ca" % total if not fails else "HONG - %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
