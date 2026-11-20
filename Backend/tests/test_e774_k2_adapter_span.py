# -*- coding: utf-8 -*-
"""KHOAN-E774 (GS E774): the three K2 evidence losses in ticket_adapter.

Each K2 case goes through the REAL path (ticket -> to_legacy_obj ->
kiem_khung -> doi_moc) at a fixed today, 2026-11-17. Sentences are
written for this test; expectations come from GS E721 / Q19 alone:
dropping a day or an hour would widen the period, so the answer is
khong_ro (ask back), never the wider period. Controls pin the opposite
direction: a clean calendar period keeps its month, and a morning span
that IS the asker's own words still becomes the shift start
(GS E714/E712). 0 LLM / MES / DB / Redis.

Run: python tests/test_e774_k2_adapter_span.py (from Backend, python3)."""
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


from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import kieu_thoi_gian as kt  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402

_HN = _dt.date(2026, 11, 17)
_BG = _dt.datetime(2026, 11, 17, 10, 0, tzinfo=_dt.timezone.utc)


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


def _ask_back(name, cau, tg):
    fr = _via_ticket(cau, _ticket(tg))
    check(name, isinstance(fr, dict) and fr.get("kieu") == "khong_ro"
          and isinstance(_moc(fr), kt.HoiLai), (fr, _moc(fr)))


_KY = {"kieu": "ky_lich", "don_vi": "thang", "vi_tri": "truoc"}

# --- K2-a: a nested named-day sub-frame on a calendar period ---------
_ask_back("K2-a vi: ky_lich + ngay sub-frame -> khong_ro",
          "so loi ngay 15/9 thang truoc",
          dict(_KY, nguyen_van="thang truoc",
               ngay={"kieu": "ngay_ten", "nguyen_van": "ngay 15/9",
                     "ngay_nguyen_van": "15", "thang_nguyen_van": "9"}))
_ask_back("K2-a en: ky_lich + ngay sub-frame -> khong_ro",
          "defects on October 21 last month",
          dict(_KY, nguyen_van="last month",
               ngay={"kieu": "ngay_ten", "nguyen_van": "October 21",
                     "ngay_nguyen_van": "October 21", "thang_nguyen_van": "October"}))
_ask_back("K2-a ko: ky_lich + ngay sub-frame -> khong_ro",
          "\uc9c0\ub09c\ub2ec 11\uc6d4 3\uc77c \ubd88\ub7c9",
          dict(_KY, nguyen_van="\uc9c0\ub09c\ub2ec",
               ngay={"kieu": "ngay_ten", "nguyen_van": "11\uc6d4 3\uc77c",
                     "ngay_nguyen_van": "3\uc77c", "thang_nguyen_van": "11\uc6d4"}))
_ask_back("K2-a vi: khoang + ngay sub-frame -> khong_ro",
          "san luong ngay 21/10",
          {"kieu": "khoang", "nguyen_van": "ngay 21/10",
           "ngay": {"kieu": "ngay_ten", "nguyen_van": "ngay 21/10",
                    "ngay_nguyen_van": "21", "thang_nguyen_van": "10"}})

# --- K2-b: flat named-day value fields on a calendar period ----------
# GS E818: a one-digit value anchors as its own digit token (no digit on
# either side), so '8'/'3' in '8/3' ask back instead of dropping silently.
_ask_back("K2-b vi: ky_lich + ngay/thang 1 chu so -> khong_ro",
          "loi ngay 8/3 thang truoc",
          dict(_KY, nguyen_van="thang truoc", ngay_nguyen_van="8", thang_nguyen_van="3"))
_ask_back("K2-b en: ky_lich + ngay 1 chu so -> khong_ro",
          "defects on March 8 last month",
          dict(_KY, nguyen_van="last month", ngay_nguyen_van="8"))
_ask_back("K2-b ko: ky_lich + ngay 1 chu so -> khong_ro",
          "\uc9c0\ub09c\ub2ec 3\uc6d4 8\uc77c \ubd88\ub7c9",
          dict(_KY, nguyen_van="\uc9c0\ub09c\ub2ec", ngay_nguyen_van="8"))
_ask_back("K2-b ko: ky_lich + ngay '8\uc77c' -> khong_ro",
          "\uc9c0\ub09c\ub2ec 3\uc6d4 8\uc77c \ubd88\ub7c9",
          dict(_KY, nguyen_van="\uc9c0\ub09c\ub2ec", ngay_nguyen_van="8\uc77c"))
# Controls: a 1-char value that is not its own digit token is dropped
# silently like V2, and the calendar frame is kept.
_fr_18 = _via_ticket("loi ngay 18/3 thang truoc",
                      _ticket(dict(_KY, nguyen_van="thang truoc", ngay_nguyen_van="8")))
_m_18 = _moc(_fr_18)
check("K2-b vi: '8' dinh '1' trong '18/3' -> ky_lich giu nguyen",
      isinstance(_fr_18, dict) and _fr_18.get("kieu") == "ky_lich" and isinstance(_m_18, dict)
      and (_m_18.get("from"), _m_18.get("to")) == ("2026-10-01", "2026-10-31"), (_fr_18, _m_18))
_fr_no8 = _via_ticket("loi thang truoc",
                       _ticket(dict(_KY, nguyen_van="thang truoc", ngay_nguyen_van="8")))
_m_no8 = _moc(_fr_no8)
check("K2-b vi: cau khong co so 8 -> gia tri '8' bia, ky_lich giu nguyen",
      isinstance(_fr_no8, dict) and _fr_no8.get("kieu") == "ky_lich" and isinstance(_m_no8, dict)
      and (_m_no8.get("from"), _m_no8.get("to")) == ("2026-10-01", "2026-10-31"), (_fr_no8, _m_no8))
# GS E819: a one-digit value is NOT its own digit token when a digit
# follows it ('8' in '81'/'82'/'83' is part of a longer number), so it
# is dropped silently like V2 and the calendar frame is kept.
_fr_81 = _via_ticket("loi ngay 81 khu A thang truoc",
                      _ticket(dict(_KY, nguyen_van="thang truoc", ngay_nguyen_van="8")))
_m_81 = _moc(_fr_81)
check("K2-b vi: '8' dinh '1' ben phai trong '81' -> ky_lich giu nguyen",
      isinstance(_fr_81, dict) and _fr_81.get("kieu") == "ky_lich" and isinstance(_m_81, dict)
      and (_m_81.get("from"), _m_81.get("to")) == ("2026-10-01", "2026-10-31"), (_fr_81, _m_81))
_fr_82 = _via_ticket("defects in lot 82 last month",
                      _ticket(dict(_KY, nguyen_van="last month", ngay_nguyen_van="8")))
_m_82 = _moc(_fr_82)
check("K2-b en: '8' dinh '2' ben phai trong '82' -> ky_lich giu nguyen",
      isinstance(_fr_82, dict) and _fr_82.get("kieu") == "ky_lich" and isinstance(_m_82, dict)
      and (_m_82.get("from"), _m_82.get("to")) == ("2026-10-01", "2026-10-31"), (_fr_82, _m_82))
_fr_83 = _via_ticket("\uc9c0\ub09c\ub2ec \ud638\uae30 83\uc77c \ubd88\ub7c9",
                      _ticket(dict(_KY, nguyen_van="\uc9c0\ub09c\ub2ec", ngay_nguyen_van="8")))
_m_83 = _moc(_fr_83)
check("K2-b ko: '8' dinh '3' ben phai trong '83' -> ky_lich giu nguyen",
      isinstance(_fr_83, dict) and _fr_83.get("kieu") == "ky_lich" and isinstance(_m_83, dict)
      and (_m_83.get("from"), _m_83.get("to")) == ("2026-10-01", "2026-10-31"), (_fr_83, _m_83))
# Control: a lone '8' anchors, so it asks back.
_ask_back("K2-b vi: ky_lich + ngay 8 dung rieng -> khong_ro",
          "loi ngay 8 thang truoc",
          dict(_KY, nguyen_van="thang truoc", ngay_nguyen_van="8"))
# A Korean case with only the day (no month in the question), so the
# day alone must anchor: a letter-boundary mutation must turn it red.
_ask_back("K2-b ko: ky_lich + chi ngay 8 (khong thang) -> khong_ro",
          "\uc9c0\ub09c\ub2ec 8\uc77c \ubd88\ub7c9",
          dict(_KY, nguyen_van="\uc9c0\ub09c\ub2ec", ngay_nguyen_van="8"))
_ask_back("K2-b vi: ky_lich + ngay 2 chu so -> khong_ro",
          "loi ngay 18/3 thang truoc",
          dict(_KY, nguyen_van="thang truoc", ngay_nguyen_van="18", thang_nguyen_van="3"))
_ask_back("K2-b en: ky_lich + ngay/thang flat -> khong_ro",
          "defects on March 8 last month",
          dict(_KY, nguyen_van="last month", ngay_nguyen_van="March 8", thang_nguyen_van="March"))
_ask_back("K2-b ko: ky_lich + ngay/thang flat -> khong_ro",
          "\uc9c0\ub09c\ub2ec 11\uc6d4 14\uc77c \ubd88\ub7c9",
          dict(_KY, nguyen_van="\uc9c0\ub09c\ub2ec", ngay_nguyen_van="14\uc77c", thang_nguyen_van="11\uc6d4"))

# --- K2-c: a morning hour span that is not in the sentence -----------
_ask_back("K2-c vi: trong_ngay + 'sang' la -> khong_ro",
          "san luong hom nay",
          {"kieu": "trong_ngay", "nguyen_van": "hom nay",
           "gio_bat_dau_nguyen_van": "sang", "ket_thuc": "bay_gio"})
_ask_back("K2-c en: trong_ngay + 'morning' la -> khong_ro",
          "output today",
          {"kieu": "trong_ngay", "nguyen_van": "today",
           "gio_bat_dau_nguyen_van": "morning", "ket_thuc": "bay_gio"})
_ask_back("K2-c ko: trong_ngay + morning span la -> khong_ro",
          "\uc624\ub298 \uc0dd\uc0b0\ub7c9",
          {"kieu": "trong_ngay", "nguyen_van": "\uc624\ub298",
           "gio_bat_dau_nguyen_van": "\uc544\uce68", "ket_thuc": "bay_gio"})

# --- Controls: no stray evidence -> the period is kept ---------------
for _name, _cau, _nv in (("vi", "loi thang truoc", "thang truoc"),
                         ("en", "defects last month", "last month")):
    _fr = _via_ticket(_cau, _ticket(dict(_KY, nguyen_van=_nv)))
    _m = _moc(_fr)
    check("control %s: clean ky_lich keeps last month" % _name,
          isinstance(_fr, dict) and _fr.get("kieu") == "ky_lich" and isinstance(_m, dict)
          and (_m.get("from"), _m.get("to")) == ("2026-10-01", "2026-10-31"), (_fr, _m))

for _name, _cau, _nv, _gio in (("vi", "san luong sang nay", "sang nay", "sang"),
                               ("en", "output this morning", "this morning", "morning")):
    _fr = _via_ticket(_cau, _ticket(
        {"kieu": "trong_ngay", "nguyen_van": _nv,
         "gio_bat_dau_nguyen_van": _gio, "ket_thuc": "bay_gio"}))
    _m = _moc(_fr)
    check("control %s: real morning span -> dau_ca..bay_gio" % _name,
          isinstance(_fr, dict) and _fr.get("bat_dau") == "dau_ca" and isinstance(_m, dict)
          and (_m.get("from"), _m.get("to"), _m.get("gio_tu"), _m.get("gio_den"))
          == ("2026-11-17", "2026-11-17", "06:00", "17:00"), (_fr, _m))

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT \u2014 0 loi / %d ca" % total if fails == 0 else "HONG \u2014 %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
