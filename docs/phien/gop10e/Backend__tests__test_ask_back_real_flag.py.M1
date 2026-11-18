# -*- coding: utf-8 -*-
"""Ask-back reply with a REAL ticket flag (KHOAN-C4-HOI-LAI-PHIEU-THAT, M4 round 1).

Offline prediction table for the DO run: for each L2 turn of the variant
file (m4_c4_hoi_lai_phieu_that.yaml, 7 conversations x 2 turns), build the
scripted ticket the selector would plausibly produce, in two variants --
khung.tham_chieu_cau_truoc True, and the key absent -- and record what
cho_bo_sung.apply_ticket() returns plus the app path that follows.

App path (app.py, after _selector_turn): a merge runs the returned ticket
with the waiting question's machine; apply_ticket returning None runs the
ticket as-is, i.e. a new question. A G/C4 ticket run as-is names no machine,
so in the real run the data call still lacks the object (the consistent
outcome there is another ask-back for the machine); that downstream step is
NOT asserted here, only the apply_ticket verdict is.

Predictions (read the DO result against this table):
  G (window-only reply): flag True -> merge; flag absent -> new question.
  N (different question): new question in both variants (tool differs).
  C4 (ko window-only reply on EOLE 1): same as G -- flag True -> merge,
      flag absent -> new question. apply_ticket treats C4 exactly like G;
      if the DO run merges C4, the real ticket carried the flag; if it does
      not merge (ask-back for the machine, outcome (b)), the real ticket did
      not carry it. No apply_ticket change is proposed here.

No LLM, no MES, no DB, no network. Korean text uses \\u escapes (BAI 59).

Run: cd Backend && python3 tests/test_ask_back_real_flag.py
"""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.planner import cho_bo_sung as CB  # noqa: E402

VN = timezone(timedelta(hours=7))
L1_LUC = datetime(2026, 11, 17, 11, 0, 0, tzinfo=VN)
L2_LUC = datetime(2026, 11, 17, 11, 1, 0, tzinfo=VN)
FROM = "2026-11-17T08:00:00+07:00"
TO = "2026-11-17T09:30:00+07:00"
DAY_FROM = "2026-11-16"
DAY_TO = "2026-11-16"
# Korean L1 sentences (\\u escapes, BAI 59); the waiting item only needs
# cau_goc non-empty, the text itself is a label for the table.
KO_G = "Solder Printer\ub97c \ud1b5\uacfc\ud55c \uc2dc\ub9ac\uc5bc \uba87 \uac1c\uc57c"
KO_N = "Camera Tester 2\ub97c \ud1b5\uacfc\ud55c \uc2dc\ub9ac\uc5bc \uba87 \uac1c\uc57c"

LOI = []
SO_CA = [0]


def _kiem(ten, dk, got=None):
    SO_CA[0] += 1
    if dk:
        print("OK  ", ten)
    else:
        print("SAI ", ten, "->", repr(got))
        LOI.append(ten)


def _may(ten):
    return [{"nguyen_van": ten, "loai": "may"}]


def _muc(cau_goc):
    return {"tool": "dem_serial", "cau_goc": cau_goc, "thieu": "khung_gio",
            "luc": L1_LUC.isoformat()}


def _ticket(tool, flag, window):
    """Scripted L2 ticket. flag True sets tham_chieu_cau_truoc; flag None
    leaves the key absent. window is (from, to) or None."""
    khung = {}
    if flag is True:
        khung["tham_chieu_cau_truoc"] = True
    if window is not None:
        khung["thoi_gian"] = {"kieu": "time_window", "from": window[0],
                               "to": window[1]}
    else:
        khung["thoi_gian"] = {"kieu": "khong_co"}
    return {"kind": "data", "tool": tool, "args": {}, "missing": [],
            "khung": khung}


# One row per variant-file conversation: id, L1 machine, L1 question,
# L2 ticket tool, L2 window, merge expected when the flag is True.
SCENARIOS = [
    ("v_g_vi", "m\u00e1y Air Leak Tester 1",
     "\u0110\u1ebfm s\u1ed1 serial \u0111i qua m\u00e1y Air Leak Tester 1",
     "dem_serial", (FROM, TO), True),
    ("v_g_en", "Camera Tester 1",
     "How many serials passed through Camera Tester 1",
     "dem_serial", (FROM, TO), True),
    ("v_g_ko", "Solder Printer", KO_G, "dem_serial", (FROM, TO), True),
    ("v_n_vi", "m\u00e1y Air Leak Tester 2",
     "\u0110\u1ebfm s\u1ed1 serial \u0111i qua m\u00e1y Air Leak Tester 2",
     "ton_kho", None, False),
    ("v_n_en", "Solder Printer",
     "How many serials passed through Solder Printer",
     "san_luong", (DAY_FROM, DAY_TO), False),
    ("v_n_ko", "Camera Tester 2", KO_N, "ton_kho", None, False),
    ("v_c4_ko", "m\u00e1y EOLE 1",
     "\u0110\u1ebfm s\u1ed1 serial \u0111i qua m\u00e1y EOLE 1",
     "dem_serial", (FROM, TO), True),
]

def _duong(r):
    """App path after the selector: merged ticket -> ghep; None -> cau moi."""
    return "ghep" if isinstance(r, dict) else "cau moi"


def main():
    print("id flag apply_ticket app-path")
    for sid, may, cau_goc, tool, window, ghep_khi_co in SCENARIOS:
        doi_tuong_cho = _may(may)
        for flag, nhan in ((True, "True"), (None, "absent")):
            t = _ticket(tool, flag, window)
            r = CB.apply_ticket(_muc(cau_goc), t, bay_gio=L2_LUC,
                                nha_may="TMS", nha_may_goc="TMS",
                                doi_tuong_cho=doi_tuong_cho)
            print("%-8s %-6s %-6s %s" % (sid, nhan,
                  "merged" if isinstance(r, dict) else "None", _duong(r)))
            if ghep_khi_co and flag is True:
                _kiem("%s flag True -> merge, waiting machine kept, window kept" % sid,
                      isinstance(r, dict) and r is not t
                      and r.get("tool") == "dem_serial"
                      and r["khung"].get("doi_tuong") == doi_tuong_cho
                      and r["khung"]["thoi_gian"] == {"kieu": "time_window",
                                                     "from": FROM, "to": TO}, r)
            elif ghep_khi_co:
                _kiem("%s flag absent -> new question (ticket as-is)" % sid,
                      r is None, r)
            else:
                _kiem("%s flag %s -> new question, tool %s kept as-is" % (sid, nhan, tool),
                      r is None, r)
    # Structural checks: explicit False behaves like absent (apply_ticket
    # only accepts `is True`); merge is deterministic and does not mutate
    # the input ticket.
    sid, may, cau_goc, tool, window, _ = SCENARIOS[0]
    _kiem("g-vi flag False behaves like absent -> new question",
          CB.apply_ticket(_muc(cau_goc), _ticket(tool, False, window),
                          bay_gio=L2_LUC, nha_may="TMS", nha_may_goc="TMS",
                          doi_tuong_cho=_may(may)) is None)
    t = _ticket("dem_serial", True, (FROM, TO))
    r1 = CB.apply_ticket(_muc(cau_goc), t, bay_gio=L2_LUC, nha_may="TMS",
                         nha_may_goc="TMS", doi_tuong_cho=_may(may))
    r2 = CB.apply_ticket(_muc(cau_goc), _ticket("dem_serial", True, (FROM, TO)),
                         bay_gio=L2_LUC, nha_may="TMS", nha_may_goc="TMS",
                         doi_tuong_cho=_may(may))
    _kiem("merge is deterministic", r1 == r2, (r1, r2))
    _kiem("merge does not mutate the input ticket",
          isinstance(r1, dict) and r1 is not t
          and "doi_tuong" not in t["khung"], t)
    print("%s — %d loi / %d ca" % ("DAT" if not LOI else "HONG", len(LOI), SO_CA[0]))
    sys.exit(1 if LOI else 0)


if __name__ == "__main__":
    main()

