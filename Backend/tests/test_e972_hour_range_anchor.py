# -*- coding: utf-8 -*-
"""KHOAN-E972-M3-NEO-KHOANG-GIO-V1 (GS E973): hour-range cluster anchor.

Real tickets are read from docs/phien/PHIEU-THAT-E972.json (never rewritten
here) and replayed through the real path ticket -> to_legacy_obj ->
kiem_khung -> doi_moc (the resolver the select path runs), with the LLM
call replaced by the ticket itself. 0 LLM / MES / DB. Today is fixed at
2026-11-21 (VN), so 'yesterday' resolves to 2026-11-20.

(a) the real evening / am tickets whose hour spans copy the shared unit /
day-part onto both ends now resolve to their real windows; the Korean
ticket keeps its root bytes; the T7 ticket keeps its root state (its
start span depends on E962, not on this round - recorded, not pinned
green). Self-written tickets in the M4 shapes ('7'/'9h', '7h'/'9h' on the
evening question) resolve to the same window as the real ticket.
(b) anti-fabrication: an hour that is not a cluster end, a question with
no cluster, two clusters (ambiguous), and a day-part token from outside
the cluster all stay byte-identical to the root.
(c) hour spans that already anchor on the root stay byte-identical.

Run: PYTHONPATH=Backend python3 Backend/tests/test_e972_hour_range_anchor.py
Korean text arrives through the JSON file; synthetic strings use \\u escapes.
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
HN = date(2026, 11, 21)
BG = datetime(2026, 11, 21, 12, 0, tzinfo=VN)
PHIEU = json.load(open(os.path.join(BACKEND, "..", "docs", "phien",
                                    "PHIEU-THAT-E972.json"), encoding="utf-8"))
BY_Q = {p["question"]: p for p in PHIEU}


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


def mut(base_q, q, nv, start, end):
    t = copy.deepcopy(BY_Q[base_q]["ticket"])
    t["thoi_gian"]["nguyen_van"] = nv
    t["thoi_gian"]["gio_bat_dau_nguyen_van"] = start
    t["thoi_gian"]["gio_ket_thuc_nguyen_van"] = end
    return run(q, t)

Q_TOI = "s\u1ea3n l\u01b0\u1ee3ng TMS 7-9h t\u1ed1i h\u00f4m qua"
Q_T7 = "s\u1ea3n l\u01b0\u1ee3ng TMS T7-9h h\u00f4m qua"
Q_EN = "TMS output 7-9am yesterday"
Q_TRUOC = "s\u1ea3n l\u01b0\u1ee3ng TMS t\u1ed1i 7h-9h h\u00f4m qua"

# ---------------------------------------------------------------- (a) real
tg, moc = run(Q_TOI, BY_Q[Q_TOI]["ticket"])
check("a toi: giu khung", isinstance(tg, dict) and tg.get("kieu") == "trong_ngay", tg)
check("a toi: 19:00-21:00 hom qua", window(moc) == ("2026-11-20", "19:00", "21:00"), moc)
tg, moc = run(Q_EN, BY_Q[Q_EN]["ticket"])
check("a en: 07:00-09:00 hom qua", window(moc) == ("2026-11-20", "07:00", "09:00"), moc)
tg, moc = run(Q_TRUOC, BY_Q[Q_TRUOC]["ticket"])
check("a toi truoc: 19:00-21:00 hom qua", window(moc) == ("2026-11-20", "19:00", "21:00"), moc)
Q_KO = [q for q in BY_Q if BY_Q[q]["locale"] == "ko"][0]
tg, moc = run(Q_KO, BY_Q[Q_KO]["ticket"])
check("a ko: byte nhu goc (truong gio)", isinstance(tg, dict)
      and tg.get("gio_bat_dau_nguyen_van") == "7"
      and tg.get("gio_ket_thuc_nguyen_van") == "9\uc2dc", tg)
check("a ko: 07:00-09:00 hom qua", window(moc) == ("2026-11-20", "07:00", "09:00"), moc)
tg, moc = run(Q_T7, BY_Q[Q_T7]["ticket"])
# ung19 merge (S2): E962 (M4, GS E963) is now on the same tree and reads
# the 'T7' start span as the bare hour 7, so the T7 ticket resolves.
check("T7 after E962: 07:00-09:00 hom qua",
      isinstance(tg, dict) and tg.get("kieu") == "trong_ngay"
      and window(moc) == ("2026-11-20", "07:00", "09:00"), (tg, moc))

# ------------------------------------------------- (a) self-written (M4 shapes)
for s, e in (("7", "9h"), ("7h", "9h")):
    tg, moc = mut(Q_TOI, Q_TOI, "7-9h t\u1ed1i h\u00f4m qua", s, e)
    check("a tu viet %s/%s: cung khung phieu that 19:00-21:00" % (s, e),
          window(moc) == ("2026-11-20", "19:00", "21:00"), moc)

# ---------------------------------------------------------------- (b) anti
tg, moc = mut(Q_TOI, "s\u1ea3n l\u01b0\u1ee3ng TMS 7-9h h\u00f4m qua",
              "7-9h h\u00f4m qua", "8", "9h")
check("b '8' khong la dau cum: khong neo / hoi lai",
      isinstance(tg, dict) and tg.get("kieu") == "khong_ro", tg)
tg, moc = mut(Q_TOI, "s\u1ea3n l\u01b0\u1ee3ng TMS line 7 h\u00f4m qua",
              "h\u00f4m qua", "7", "9h")
check("b 'line 7' khong cum khoang gio: byte nhu goc (hoi lai)",
      isinstance(tg, dict) and tg.get("kieu") == "khong_ro", tg)
tg, moc = mut(Q_TOI, "s\u1ea3n l\u01b0\u1ee3ng TMS 7-9h t\u1ed1i v\u00e0 7-11h t\u1ed1i h\u00f4m qua",
              "7-9h t\u1ed1i v\u00e0 7-11h t\u1ed1i h\u00f4m qua", "7", "9h")
check("b hai cum toi: mo ho, byte nhu goc (hoi lai)",
      isinstance(tg, dict) and tg.get("kieu") == "khong_ro", tg)
tg, moc = mut(Q_TOI, "s\u1ea3n l\u01b0\u1ee3ng TMS 7-9h v\u00e0 7-11h h\u00f4m qua",
              "7-9h v\u00e0 7-11h h\u00f4m qua", "7", "9h")
# ung19 merge (S2): with E962 on the tree, two hour ranges in one frame
# ask back nhieu_moc_gio instead of keeping the first range (E962 law);
# the frame itself is still not anchored by this round.
check("b hai cum khong buoi: khung giu, E962 hoi lai nhieu_moc_gio",
      isinstance(tg, dict) and tg.get("gio_bat_dau_nguyen_van") == "7"
      and "nhieu_moc_gio" in repr(moc), (tg, moc))
tg, moc = mut(Q_TOI, Q_TOI, "7-9h t\u1ed1i h\u00f4m qua", "7h s\u00e1ng", "9h")
check("b '7h sang' buoi ngoai cum toi: byte nhu goc (hoi lai)",
      isinstance(tg, dict) and tg.get("kieu") == "khong_ro", tg)
t = copy.deepcopy(BY_Q[Q_TOI]["ticket"])
t["doi_tuong"] = [{"loai": "may", "nguyen_van": "7h t\u1ed1i"}]
khung = hc.kiem_khung(ta.to_legacy_obj(t), Q_TOI)
check("b truong khong phai gio: doi_tuong '7h toi' van bi bo",
      isinstance(khung, dict) and not khung.get("doi_tuong"), khung)

# ---------------------------------------------------------------- (c) root-anchored
tg, moc = mut(Q_TOI, "s\u1ea3n l\u01b0\u1ee3ng TMS 7h-9h h\u00f4m qua",
              "7h-9h h\u00f4m qua", "7h", "9h")
check("c khoang da neo tren goc: byte nhu goc",
      isinstance(tg, dict) and tg.get("gio_bat_dau_nguyen_van") == "7h"
      and tg.get("gio_ket_thuc_nguyen_van") == "9h"
      and window(moc) == ("2026-11-20", "07:00", "09:00"), (tg, moc))
tg, moc = mut(Q_TOI, "s\u1ea3n l\u01b0\u1ee3ng TMS t\u1eeb 7h \u0111\u1ebfn 9h h\u00f4m qua",
              "t\u1eeb 7h \u0111\u1ebfn 9h h\u00f4m qua", "7h", "9h")
check("c khoang tu-den da neo tren goc: byte nhu goc",
      isinstance(tg, dict) and tg.get("gio_bat_dau_nguyen_van") == "7h"
      and tg.get("gio_ket_thuc_nguyen_van") == "9h"
      and window(moc) == ("2026-11-20", "07:00", "09:00"), (tg, moc))

print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
