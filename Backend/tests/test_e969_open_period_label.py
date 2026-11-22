# -*- coding: utf-8 -*-
"""E969 — open-period label in kiem_so.kiem_ky (GS E969 (2), GS E970).

A ran period cut to today (H67) is still open: an answer naming the whole calendar
period (year / month / quarter) must not be flagged, while a label that does not start
at the ran period, or a ran period that is closed, must still be flagged.

Cases are hand-written from the ticket (no product table, list or regex is copied).
No LLM / MES / Redis / DB call.

Run: python tests/test_e969_open_period_label.py   (from the Backend directory).
"""

import asyncio
import copy
import io
import os
import sys
from datetime import date, datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.pop("KIEM_SO_CHAN", None)

from app.ai import chan_so, kiem_so, lich_ca, synthesis  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402

HOM_NAY = date(2026, 11, 21)
te.gio_vn.hom_nay = lambda: HOM_NAY
GIO_10H = datetime(2026, 11, 21, 10, 0, tzinfo=gio_vn.VN)
GIO_03H = datetime(2026, 11, 22, 3, 0, tzinfo=gio_vn.VN)

fails = 0
total = 0
IM = [False]


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        if not IM[0]:
            print("SAI ", name)


NAM = [(date(2026, 1, 1), date(2026, 11, 21))]
THANG = [(date(2026, 11, 1), date(2026, 11, 21))]
QUY = [(date(2026, 10, 1), date(2026, 11, 21))]
NAM25 = [(date(2025, 1, 1), date(2025, 12, 31))]
GIUA = [(date(2026, 11, 5), date(2026, 11, 21))]
THANG10_DONG = [(date(2026, 10, 1), date(2026, 10, 31))]


def _loai(text, ky, today=GIO_10H):
    return [x["loai"] for x in kiem_so.kiem_ky(text, ky, today=today)]


# ============================================================================ A. kiem_ky
def phan_a():
    # (a) year run, full calendar year label
    for text in ("Nam 2026: 1.500", "In 2026, output was 1,500.",
                 "2026\ub144 \uc0dd\uc0b0\ub7c9: 1,500\uac74"):
        check("A year label %r -> []" % text, _loai(text, NAM) == [])
    # (b) month run, month label (GS E970: a month label that carries the year
    # must not be mistaken for a year label)
    for text in ("th\u00e1ng 11/2026: 1.500", "November 2026: 1,500",
                 "11\uc6d4: 1,500\uac74", "th\u00e1ng 11 n\u0103m 2026: 1.500",
                 "2026\ub144 11\uc6d4: 1,500\uac74"):
        check("A month label %r -> []" % text, _loai(text, THANG) == [])
    # (c) quarter run
    for text in ("qu\u00fd 4/2026: 1.500", "Q4 2026: 1,500"):
        check("A quarter label %r -> []" % text, _loai(text, QUY) == [])
    # (d) still flagged
    check("D lone year label on a month run -> ngoai_ky",
          _loai("n\u0103m 2026: 1.500", THANG) == ["ngoai_ky"])
    check("D December label on a November run -> ngoai_ky",
          _loai("th\u00e1ng 12/2026: 1.500", THANG) == ["ngoai_ky"])
    check("D 2026 label on a closed 2025 run -> ngoai_ky",
          _loai("n\u0103m 2026: 1.500", NAM25) == ["ngoai_ky"])
    check("D month label on a run not starting at the month start -> ngoai_ky",
          _loai("th\u00e1ng 11/2026: 1.500", GIUA) == ["ngoai_ky"])
    # guards: bare-date today still works, closed month exact match, wrong month
    check("A bare-date today, year label -> []",
          _loai("Nam 2026: 1.500", NAM, today=HOM_NAY) == [])
    check("A closed October run, October label -> []",
          _loai("th\u00e1ng 10/2026: 1.500", THANG10_DONG) == [])
    check("D October label on a November run -> ngoai_ky",
          _loai("th\u00e1ng 10/2026: 1.500", THANG) == ["ngoai_ky"])
    # (e) 03:00 on 22/11 VN: the production day in progress is still 21/11
    check("E 03:00 22/11, month label on a run ending 21/11 -> []",
          _loai("th\u00e1ng 11/2026: 1.500", THANG, today=GIO_03H) == [])
    check("E 03:00 22/11, English month label -> []",
          _loai("November 2026: 1,500", THANG, today=GIO_03H) == [])


# ============================================================================ B. chan_so.xu_ly
BANG = [{"lineCode": "MO01", "symptom": "AH00004", "qty": 1000},
        {"lineCode": "MO01", "symptom": "MG00006", "qty": 500}]
QUYET_NAM = {"mode": "data", "entity": "defect",
             "filters": {"factoryCode": "FAC01", "from": "2026-01-01", "to": "2026-11-21"}}
QUYET_THANG = {"mode": "data", "entity": "defect",
               "filters": {"factoryCode": "FAC01", "from": "2026-11-01", "to": "2026-11-21"}}


class GiaLLM:
    tra = None
    goi = []

    @staticmethod
    async def chat(messages, max_tokens=None):
        GiaLLM.goi.append(copy.deepcopy(messages))
        if isinstance(GiaLLM.tra, BaseException):
            raise GiaLLM.tra
        return GiaLLM.tra


synthesis._groq_chat = GiaLLM.chat


def _chay(text, tra=None, quyet=QUYET_NAM):
    os.environ["KIEM_SO_CHAN"] = "1"
    GiaLLM.tra, GiaLLM.goi = tra, []

    async def _f():
        kiem_so.begin()
        kiem_so.danh_dau_llm()
        p = {"chat_text": text, "planner_result": {"data": copy.deepcopy(BANG)},
             "intent": {"source": "x"}, "decision": copy.deepcopy(quyet)}
        rec = await chan_so.xu_ly(p, "n\u0103m nay ?", "vi")
        return rec, p

    try:
        rec, p = asyncio.run(_f())
    finally:
        os.environ.pop("KIEM_SO_CHAN", None)
    return rec, p, GiaLLM.goi


def phan_b():
    # (f) open-period labels are kept, no rewrite call
    rec, p, goi = _chay("Nam 2026: 1.500 l\u1ed7i.", quyet=QUYET_NAM)
    check("F year label -> giu", rec["hanh_dong"] == "giu" and p["chat_text"].startswith("Nam 2026"))
    check("F year label -> 0 rewrite calls", not goi and "ky_lech_truoc" not in rec)
    rec, p, goi = _chay("th\u00e1ng 11/2026: 1.500 l\u1ed7i.", quyet=QUYET_THANG)
    check("F month label -> giu", rec["hanh_dong"] == "giu")
    check("F month label -> 0 rewrite calls", not goi and "ky_lech_truoc" not in rec)
    # (f) a still-flagged label is rewritten exactly once, as before
    rec, p, goi = _chay("n\u0103m 2026: 1.500 l\u1ed7i.",
                       tra="th\u00e1ng 11/2026: 1.500 l\u1ed7i.", quyet=QUYET_THANG)
    check("F lone year label -> viet_lai",
          rec["hanh_dong"] == "viet_lai"
          and p["chat_text"] == "th\u00e1ng 11/2026: 1.500 l\u1ed7i.")
    check("F lone year label -> 1 rewrite call", len(goi) == 1 and rec.get("ky_lech_truoc") == 1)


# ============================================================================ C. mutations
def _dot_bien(ten, doi, tra_lai):
    global fails, total
    f0, t0 = fails, total
    IM[0] = True
    try:
        doi()
        phan_a()
        phan_b()
    finally:
        tra_lai()
        IM[0] = False
    bat = fails - f0
    fails, total = f0, t0
    check("C mutation %s is caught (%d cases fail)" % (ten, bat), bat > 0)


def phan_c():
    goc_kiem_ky = kiem_so.kiem_ky
    goc_nhan = kiem_so._nhan_ky_mo
    goc_ngay_sx = lich_ca.ngay_sx_cua
    _dot_bien("1 drop ra == a",
              lambda: setattr(kiem_so, "_nhan_ky_mo",
                              lambda a, b, ds, cuoi_mo: any(rb in cuoi_mo and a <= rb <= b
                                                            for _ra, rb in ds)),
              lambda: setattr(kiem_so, "_nhan_ky_mo", goc_nhan))
    _dot_bien("2 accept any label containing a ran period",
              lambda: setattr(kiem_so, "_nhan_ky_mo",
                              lambda a, b, ds, cuoi_mo: any(a <= ra and rb <= b
                                                            for ra, rb in ds)),
              lambda: setattr(kiem_so, "_nhan_ky_mo", goc_nhan))
    _dot_bien("3 calendar today only (no production day)",
              lambda: setattr(lich_ca, "ngay_sx_cua", lambda now: None),
              lambda: setattr(lich_ca, "ngay_sx_cua", goc_ngay_sx))
    _dot_bien("4 kiem_ky always []",
              lambda: setattr(kiem_so, "kiem_ky", lambda *a, **k: []),
              lambda: setattr(kiem_so, "kiem_ky", goc_kiem_ky))


if __name__ == "__main__":
    phan_a()
    phan_b()
    if fails == 0:
        phan_c()
    else:
        print("bo qua dot bien vi ban goc SAI")
    print("Passed: %d/%d" % (total - fails, total))
    sys.exit(1 if fails else 0)
