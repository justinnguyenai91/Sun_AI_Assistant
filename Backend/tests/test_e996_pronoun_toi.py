# -*- coding: utf-8 -*-
"""KHOAN-E996-M3-TOI-DAI-TU-V1 (GS E996/E997): the hour-range anchor must
not read the pronoun 'toi' (accented 't\u00f4i') as the evening day-part.

Real path only: ticket -> to_legacy_obj -> kiem_khung -> doi_moc, 0 LLM /
MES / DB. Today is fixed at 2026-11-22 (VN), now 22:00 VN, so 'today'
windows are never future and 'yesterday' resolves to 2026-11-21.

(a2) The four real tickets of docs/phien/PHIEU-THAT-E996.json (GS E997,
read verbatim, never rewritten here): the pronoun row resolves to the
morning window, the dateless row asks back (never an evening window),
and the accented-evening / pm rows keep their evening windows.
(c) Self-written tickets in the same shapes: a pronoun before the range
('cua toi' accented, 'cho toi' unaccented) never shifts the hours; an
accented evening word before or after the range does; an English pm
carried by the other end anchors the bare end; the Korean shape keeps
its root window.

Run: PYTHONPATH=Backend python3 Backend/tests/test_e996_pronoun_toi.py
"""
import copy
import io
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})

from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import kieu_thoi_gian as kt  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:300])


VN = timezone(timedelta(hours=7))
HN = date(2026, 11, 22)
BG = datetime(2026, 11, 22, 22, 0, tzinfo=VN)
PHIEU = json.load(open(os.path.join(BACKEND, "..", "docs", "phien",
                                    "PHIEU-THAT-E996.json"), encoding="utf-8"))
ROWS = PHIEU["rows"]


def run(q, ticket):
    legacy = ta.to_legacy_obj(copy.deepcopy(ticket))
    khung = hc.kiem_khung(legacy, q)
    tg = khung.get("thoi_gian") if isinstance(khung, dict) else None
    moc = None
    if isinstance(tg, dict) and tg.get("kieu") not in (None, "khong_ro"):
        try:
            moc = kt.doi_moc(tg, HN, BG, "san_xuat")
        except Exception as e:  # HoiLai and friends: recorded as its str
            moc = str(e)
    return tg, moc


def window(moc):
    if not isinstance(moc, dict):
        return None
    return (moc.get("from"), moc.get("gio_tu"), moc.get("gio_den"))


def mk(nv, start, end, vi="truoc"):
    t = copy.deepcopy(ROWS[0]["ticket"])
    t["doi_tuong"] = []
    tg = t["thoi_gian"]
    tg["nguyen_van"] = nv
    tg["gio_bat_dau_nguyen_van"] = start
    tg["gio_ket_thuc_nguyen_van"] = end
    tg["vi_tri"] = vi
    return t


# ------------------------------------------------------------- (a2) real
tg, moc = run(ROWS[0]["question"], ROWS[0]["ticket"])
check("a2 row0 pronoun 'cua toi' today: 07:00-09:00 22/11",
      window(moc) == ("2026-11-22", "07:00", "09:00"), (tg, moc))
tg, moc = run(ROWS[1]["question"], ROWS[1]["ticket"])
check("a2 row1 'cho toi' no date: ask back, never 19:00",
      isinstance(tg, dict) and tg.get("kieu") == "khong_ro"
      and window(moc) != ("2026-11-22", "19:00", "21:00"), (tg, moc))
tg, moc = run(ROWS[2]["question"], ROWS[2]["ticket"])
check("a2 row2 accented evening spans: 19:00-21:00 22/11",
      window(moc) == ("2026-11-22", "19:00", "21:00"), (tg, moc))
tg, moc = run(ROWS[3]["question"], ROWS[3]["ticket"])
check("a2 row3 en pm spans: 19:00-21:00 22/11",
      window(moc) == ("2026-11-22", "19:00", "21:00"), (tg, moc))

# ------------------------------------------------------- (c) self-written
Q = "s\u1ea3n l\u01b0\u1ee3ng c\u1ee7a t\u00f4i 7h-9h h\u00f4m qua"
tg, moc = run(Q, mk("7h-9h h\u00f4m qua", "7h", "9h"))
check("c pronoun accented: 07:00-09:00 hom qua",
      window(moc) == ("2026-11-21", "07:00", "09:00"), (tg, moc))
Q = "s\u1ea3n l\u01b0\u1ee3ng cho toi 7h-9h h\u00f4m qua"
tg, moc = run(Q, mk("cho toi 7h-9h h\u00f4m qua", "7h", "9h"))
check("c pronoun unaccented: 07:00-09:00 or ask back, never 19:00",
      window(moc) == ("2026-11-21", "07:00", "09:00")
      or (isinstance(tg, dict) and tg.get("kieu") == "khong_ro"), (tg, moc))
Q = "s\u1ea3n l\u01b0\u1ee3ng t\u1ed1i 7h-9h h\u00f4m qua"
tg, moc = run(Q, mk("t\u1ed1i 7h-9h h\u00f4m qua", "7h", "9h"))
check("c evening before range: 19:00-21:00 hom qua",
      window(moc) == ("2026-11-21", "19:00", "21:00"), (tg, moc))
Q = "s\u1ea3n l\u01b0\u1ee3ng 7-9h t\u1ed1i h\u00f4m qua"
tg, moc = run(Q, mk("7-9h t\u1ed1i h\u00f4m qua", "7h", "9h"))
check("c evening after range: 19:00-21:00 hom qua",
      window(moc) == ("2026-11-21", "19:00", "21:00"), (tg, moc))
tg, moc = run(Q, mk("7-9h t\u1ed1i h\u00f4m qua", "7h t\u1ed1i", "9h t\u1ed1i"))
check("c evening copied onto both spans: 19:00-21:00 hom qua",
      window(moc) == ("2026-11-21", "19:00", "21:00"), (tg, moc))
tg, moc = run("TMS output 7-9pm yesterday", mk("7-9pm yesterday", "7", "9pm"))
check("c en bare start + pm other end: 19:00-21:00 yesterday",
      window(moc) == ("2026-11-21", "19:00", "21:00"), (tg, moc))
Q = "s\u1ea3n l\u01b0\u1ee3ng t\u1ed1i 7h-9h h\u00f4m qua"
tg, moc = run(Q, mk("7h-9h h\u00f4m qua", "7h", "9h"))
check("c rule1: evening in sentence only, ticket carries none: 07:00-09:00",
      window(moc) == ("2026-11-21", "07:00", "09:00"), (tg, moc))
Q = "s\u1ea3n l\u01b0\u1ee3ng c\u1ee7a t\u00f4i 7h-9h h\u00f4m qua"
tg, moc = run(Q, mk("7h-9h h\u00f4m qua", "7h t\u1ed1i", "9h t\u1ed1i"))
check("c rule2: evening copied onto spans of a pronoun question: ask back",
      isinstance(tg, dict) and tg.get("kieu") == "khong_ro", (tg, moc))
# S2 21/12: the accented hour word is a unit like 'h' (E996 V1 read the
# cluster on the accented sentence but only knew the folded unit, so every
# '<a>-<b> gi\u1edd' cluster stopped anchoring).
Q = "s\u1ea3n l\u01b0\u1ee3ng 7-9 gi\u1edd t\u1ed1i h\u00f4m qua"
tg, moc = run(Q, mk("7-9 gi\u1edd t\u1ed1i h\u00f4m qua", "7", "9 gi\u1edd t\u1ed1i"))
check("c accented hour unit + evening: 19:00-21:00 hom qua",
      window(moc) == ("2026-11-21", "19:00", "21:00"), (tg, moc))
Q = "cho t\u00f4i s\u1ea3n l\u01b0\u1ee3ng 7-9 gi\u1edd h\u00f4m qua"
tg, moc = run(Q, mk("7-9 gi\u1edd h\u00f4m qua", "7", "9 gi\u1edd"))
check("c accented hour unit + pronoun: 07:00-09:00 hom qua",
      window(moc) == ("2026-11-21", "07:00", "09:00"), (tg, moc))
Q_KO = "\uc5b4\uc81c \uc624\ud6c4 7-9\uc2dc \uc0dd\uc0b0\ub7c9"
tg, moc = run(Q_KO, mk("\uc5b4\uc81c \uc624\ud6c4 7-9\uc2dc", "7", "9\uc2dc"))
check("c ko shape: byte as root (07:00-09:00 hom qua)",
      window(moc) == ("2026-11-21", "07:00", "09:00"), (tg, moc))

print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
