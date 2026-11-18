# -*- coding: utf-8 -*-
"""KHOAN-KO-KHOANG-GIO-CHIEU-KHOANH-V1 (M4, vong khoanh, 0$): probe the
afternoon/evening hour-range day-part loss.

Rule under test (Q16, chu SP 17/11): an hour range joined to an
afternoon/evening day-part ("7-9 <today> <afternoon>", "7-9 this
evening", "7-9h chieu nay") with an hour < 12 reads +12: 19:00-21:00.
No question is asked back. This probe only READS the current behaviour;
it changes no product code and calls no LLM / MES / DB.

Layers probed, in pipeline order:
  D  deterministic read: time_expressions.find / hieu_thoi_gian
  T1 ticket check: hieu_cau.kiem_khung_thoi_gian (flat model frame, then
     the legacy frame the adapter builds from it)
  T2 ticket -> legacy frame: ticket_adapter._legacy_thoi_gian
  T3 legacy frame -> MES window: kieu_thoi_gian._doi_trong_ngay;
     its {"from", "to", "gio_tu", "gio_den"} is what the stub MES
     records as the params that would be sent.

Two hand-written stub tickets per sentence, as the real LLM would write
them (ontology.yaml:1396: the hour span carries its day-part word whole):
  (a) WITH day-part: an hour span carries the day-part word;
  (b) BARE: only the hours, day-part dropped.
The stub MES only records params; it never calls a service.

Run by hand (BAI 59: Korean text is written with \\u escapes):
  PYTHONPATH=Backend python3 Backend/tests/probe_ko_khoang_gio_chieu.py
Prints one JSON object per sentence on stdout. Exit code is always 0:
this is a probe, not a test; it reports, it does not assert.
"""

import json
import os
import sys
from datetime import date, datetime

BACKEND = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, BACKEND)

from app.planner import hieu_cau, kieu_thoi_gian, ticket_adapter, time_expressions as te

# Fixed "now": 2026-11-17 22:30, so no hour in the probe is in the future
# (_doi_trong_ngay raises HoiLai("tuong_lai") for a named window that has
# not started yet when its phrase names today; that guard is out of scope
# here and must not mask the day-part reading).
TODAY = date(2026, 11, 17)
BAY_GIO = datetime(2026, 11, 17, 22, 30)

# Freeze "now" for the DETERMINISTIC read as well: it reads the wall clock
# through gio_vn.bay_gio in _gan_ngay_khung ("window has not started yet"
# ask-back, B74 chua_toi). At the real now of the first run (12:09 VN)
# every 19:00-21:00 window asked back with chua_toi instead, which would
# mask the day-part reading; that interaction is recorded in XONG.txt.
from app.dw import gio_vn as _gio_vn
te.gio_vn.bay_gio = lambda now=None: datetime(2026, 11, 17, 22, 30, tzinfo=_gio_vn.VN)

# Stub MES: only records the params the query would be sent with.
MES_CALLS = []


def mes_stub(params):
    MES_CALLS.append(dict(params))
    return params


# (id, sentence, expected "HH-HH", period phrase, start_a, end_a, start_b, end_b)
# (a) = stub ticket WITH the day-part word on an hour span;
# (b) = stub ticket BARE (hours only, day-part dropped).
CASES = [
    ("ko1", "7-9 \uc624\ub298 \uc624\ud6c4 \uc0dd\uc0b0\ub7c9", "19-21",
     "7-9 \uc624\ub298 \uc624\ud6c4",
     "\uc624\ud6c4 7\uc2dc", "9\uc2dc", "7\uc2dc", "9\uc2dc"),
    ("ko2", "\uc624\ub298 \uc624\ud6c4 7-9\uc2dc", "19-21",
     "\uc624\ub298 \uc624\ud6c4 7-9\uc2dc",
     "\uc624\ud6c4 7\uc2dc", "9\uc2dc", "7\uc2dc", "9\uc2dc"),
    ("ko3", "\uc624\ub298 \uc624\ud6c4 7\uc2dc\ubd80\ud130 9\uc2dc\uae4c\uc9c0", "19-21",
     "\uc624\ub298 \uc624\ud6c4 7\uc2dc\ubd80\ud130 9\uc2dc\uae4c\uc9c0",
     "\uc624\ud6c4 7\uc2dc", "9\uc2dc", "7\uc2dc", "9\uc2dc"),
    ("ko4", "7\uc2dc-9\uc2dc \uc624\ud6c4", "19-21",
     "7\uc2dc-9\uc2dc \uc624\ud6c4",
     "7\uc2dc", "9\uc2dc \uc624\ud6c4", "7\uc2dc", "9\uc2dc"),
    ("ko5", "7-9 \uc624\ub298 \uc624\uc804", "07-09",
     "7-9 \uc624\ub298 \uc624\uc804",
     "\uc624\uc804 7\uc2dc", "9\uc2dc", "7\uc2dc", "9\uc2dc"),
    ("ko6", "13-15 \uc624\ub298 \uc624\ud6c4", "13-15",
     "13-15 \uc624\ub298 \uc624\ud6c4",
     "\uc624\ud6c4 13\uc2dc", "15\uc2dc", "13\uc2dc", "15\uc2dc"),
    ("ko7", "11-1 \uc624\ud6c4", "11-13",
     "11-1 \uc624\ud6c4",
     "\uc624\ud6c4 11\uc2dc", "1\uc2dc", "11\uc2dc", "1\uc2dc"),
    ("ko8", "\uc624\ud6c4 7\uc2dc\ubd80\ud130 9\uc2dc", "19-21",
     "\uc624\ud6c4 7\uc2dc\ubd80\ud130 9\uc2dc",
     "\uc624\ud6c4 7\uc2dc", "9\uc2dc", "7\uc2dc", "9\uc2dc"),
    ("vi1", "7-9h chi\u1ec1u nay", "19-21", "7-9h chi\u1ec1u nay",
     "7h", "9h chi\u1ec1u", "7h", "9h"),
    ("vi2", "t\u1eeb 7 \u0111\u1ebfn 9 gi\u1edd t\u1ed1i nay", "19-21",
     "t\u1eeb 7 \u0111\u1ebfn 9 gi\u1edd t\u1ed1i nay",
     "7 gi\u1edd", "9 gi\u1edd t\u1ed1i", "7 gi\u1edd", "9 gi\u1edd"),
    ("vi3", "7-9h s\u00e1ng nay", "07-09", "7-9h s\u00e1ng nay",
     "7h", "9h s\u00e1ng", "7h", "9h"),
    ("en1", "7-9 this evening", "19-21", "7-9 this evening",
     "7 pm", "9 pm", "7", "9"),
    ("en2", "from 7 to 9 pm today", "19-21", "from 7 to 9 pm today",
     "7", "9 pm", "7", "9"),
    ("en3", "7-9 this morning", "07-09", "7-9 this morning",
     "7 am", "9 am", "7", "9"),
]

def _verdict_window(kq):
    """_ket_qua dict -> 'HH-HH' / 'CA-NGAY' (whole day, no hours)."""
    if not isinstance(kq, dict):
        return None
    if kq.get("gio_tu") and kq.get("gio_den"):
        return "%s-%s" % (kq["gio_tu"][:2], kq["gio_den"][:2])
    return "CA-NGAY"


def _det(sentence):
    """Deterministic layer D: find() plus the raw elements behind it."""
    try:
        found = te.find(sentence, TODAY)
    except Exception as exc:  # noqa: BLE001 - probe must not die on one sentence
        return {"find": None, "error": repr(exc), "elements": []}
    try:
        elements = [
            {"loai": x.get("loai"), "key": x.get("key"), "text": x.get("text"),
             "gio_tu": x.get("gio_tu"), "gio_den": x.get("gio_den")}
            for x in te.hieu_thoi_gian(sentence, TODAY)
        ]
    except Exception as exc:  # noqa: BLE001
        elements = [{"error": repr(exc)}]
    if found is None:
        return {"find": None, "verdict": "HOI-LAI", "elements": elements}
    if found.get("gio_tu") and found.get("gio_den"):
        verdict = "%s-%s" % (found["gio_tu"][:2], found["gio_den"][:2])
    else:
        verdict = "CA-NGAY"
    return {"find": found, "verdict": verdict, "elements": elements}


def _ticket(sentence, phrase, start, end):
    """Ticket layers T1-T3 for one stub ticket. Returns a report dict."""
    flat = {"kieu": "trong_ngay", "nguyen_van": phrase, "vi_tri": "nay",
            "bat_dau": "gio", "gio_bat_dau_nguyen_van": start,
            "ket_thuc": "gio", "gio_ket_thuc_nguyen_van": end}
    try:
        kiem_flat = hieu_cau.kiem_khung_thoi_gian({"thoi_gian": flat}, sentence)
    except Exception as exc:  # noqa: BLE001
        kiem_flat = {"error": repr(exc)}
    try:
        legacy = ticket_adapter._legacy_thoi_gian(flat, ticket_adapter._ontology_doc())
    except Exception as exc:  # noqa: BLE001
        return {"ticket": flat, "kiem_flat": kiem_flat, "error": repr(exc),
                "verdict": "HOI-LAI", "mes": None}
    try:
        kiem_legacy = hieu_cau.kiem_khung_thoi_gian({"thoi_gian": legacy}, sentence)
    except Exception as exc:  # noqa: BLE001
        kiem_legacy = {"error": repr(exc)}
    if not isinstance(kiem_legacy, dict) or kiem_legacy.get("kieu") in ("khong_ro", "khong_co"):
        return {"ticket": flat, "kiem_flat": kiem_flat, "legacy": legacy,
                "kiem_legacy": kiem_legacy, "verdict": "HOI-LAI", "mes": None}
    try:
        kq = kieu_thoi_gian._doi_trong_ngay(kiem_legacy, TODAY, BAY_GIO, lich=None, cat=False)
    except kieu_thoi_gian.HoiLai as exc:
        return {"ticket": flat, "kiem_flat": kiem_flat, "legacy": legacy,
                "kiem_legacy": kiem_legacy, "verdict": "HOI-LAI",
                "hoi_lai": str(exc), "mes": None}
    except Exception as exc:  # noqa: BLE001
        return {"ticket": flat, "kiem_flat": kiem_flat, "legacy": legacy,
                "kiem_legacy": kiem_legacy, "error": repr(exc),
                "verdict": "HOI-LAI", "mes": None}
    params = {"from": kq.get("from"), "to": kq.get("to"),
              "gio_tu": kq.get("gio_tu"), "gio_den": kq.get("gio_den")}
    mes_stub(params)
    return {"ticket": flat, "kiem_flat": kiem_flat, "legacy": legacy,
            "kiem_legacy": kiem_legacy, "verdict": _verdict_window(kq), "mes": params}


def main():
    for cid, sentence, expected, phrase, sa, ea, sb, eb in CASES:
        det = _det(sentence)
        with_day = _ticket(sentence, phrase, sa, ea)
        bare = _ticket(sentence, phrase, sb, eb)
        print(json.dumps({"id": cid, "sentence": sentence, "expected": expected,
                          "det": det, "ticket_with_daypart": with_day,
                          "ticket_bare": bare},
                         ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()

