# -*- coding: utf-8 -*-
"""One-brain ask-back reply (KHOAN-MOT-BO-NAO-CHO-BO-SUNG-B, M4 round 1).

The merge / new-question decision for a reply to an ask-back turn is made
AFTER the selector, from that turn's ticket (cho_bo_sung.apply_ticket).
The LLM is stubbed here as a ready-made ticket: no LLM call, no MES, no DO.

Cases:
 (a) waiting dem_serial/khung_gio + same-tool ticket naming no different
     object -> run dem_serial with the waiting question's machine + the
     new window.
 (b) ticket for a different tool (san_luong) -> new question, no merge.
 (c) ticket kind chat/clarify -> no merge.
 (d) a ko/en reply that only carries a time window -> same as (a): the
     decision reads the ticket, never the reply words.
 (e) expired / different factory -> no merge (as before).
 (f) the selector receives the reply verbatim: no "<cau_goc> <loi_dap>"
     rewrite exists anywhere in app.py; thu_ghep and _la_cau_moi_du_y
     are gone from cho_bo_sung.py.
Case C4 (a new question on a DIFFERENT machine while waiting) is NOT
covered here, per GS E405.

Run: cd Backend && python3 tests/test_one_brain_ask_back_reply.py
"""
import inspect
import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.planner import cho_bo_sung as CB  # noqa: E402

VN = timezone(timedelta(hours=7))
BAY_GIO = datetime(2026, 10, 21, 15, 20, 40, tzinfo=VN)
CAU_GOC = "Đếm số serial đi qua máy EOLE 1"
EOLE = [{"nguyen_van": "máy EOLE 1", "loai": "may"}]
PLASMA = [{"nguyen_van": "máy plasma 1", "loai": "may"}]
FROM = "2026-10-21T08:00:00+07:00"
TO = "2026-10-21T09:30:00+07:00"
# Korean reply "8..9..30.." and English reply "from 8am to 9:30am" as labels
# only — apply_ticket never receives reply text. Korean written with \u
# escapes (BAI 59: no Hangul in .py files).
KO_REPLY = "8\uc2dc\ubd80\ud130 9\uc2dc 30\ubd84\uae4c\uc9c0"
EN_REPLY = "from 8am to 9:30am"

LOI = []
SO_CA = [0]


def _kiem(ten, dk, got=None):
    SO_CA[0] += 1
    if dk:
        print("OK  ", ten)
    else:
        print("SAI ", ten, "->", repr(got))
        LOI.append(ten)


def _muc(**kw):
    d = {"tool": "dem_serial", "cau_goc": CAU_GOC, "thieu": "khung_gio",
         "luc": BAY_GIO.isoformat()}
    d.update(kw)
    return d


def _ticket(tool="dem_serial", kind="data", tham_chieu=True, window=True,
            doi_tuong=None, missing=None, args=None):
    khung = {"tham_chieu_cau_truoc": tham_chieu}
    if window:
        khung["thoi_gian"] = {"kieu": "time_window", "from": FROM, "to": TO}
    else:
        khung["thoi_gian"] = {"kieu": "khong_co"}
    if doi_tuong is not None:
        khung["doi_tuong"] = doi_tuong
    return {"kind": kind, "tool": tool, "args": dict(args or {}),
            "missing": list(missing or []), "khung": khung}


def _hop(**kw):
    return CB.apply_ticket(_muc(), _ticket(**kw), bay_gio=BAY_GIO,
                           nha_may="TMS", nha_may_goc="TMS", doi_tuong_cho=EOLE)


class _Logs(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.msgs = []

    def emit(self, record):
        self.msgs.append(record.getMessage())


def main():
    # (a) merge: same tool, refers to the previous question, concrete window.
    t = _ticket()
    r = CB.apply_ticket(_muc(), t, bay_gio=BAY_GIO, nha_may="TMS", nha_may_goc="TMS", doi_tuong_cho=EOLE)
    _kiem("a1 merge: ticket kept, waiting machine filled, window kept",
          isinstance(r, dict) and r is not t and r.get("tool") == "dem_serial"
          and r["khung"].get("doi_tuong") == EOLE
          and r["khung"]["thoi_gian"] == {"kieu": "time_window", "from": FROM, "to": TO}, r)
    _kiem("a1 input ticket not mutated (no doi_tuong added to it)",
          "doi_tuong" not in t["khung"], t)
    t2 = _ticket()
    del t2["khung"]["thoi_gian"]
    t2["args"] = {"from": FROM, "to": TO}
    r2 = CB.apply_ticket(_muc(), t2, bay_gio=BAY_GIO, nha_may="TMS", nha_may_goc="TMS", doi_tuong_cho=EOLE)
    _kiem("a2 merge: window from args only",
          isinstance(r2, dict) and r2["khung"].get("doi_tuong") == EOLE, r2)
    r3 = _hop(doi_tuong=EOLE)
    _kiem("a3 merge: ticket already names the same object, kept as-is",
          isinstance(r3, dict) and r3["khung"].get("doi_tuong") == EOLE, r3)
    # (b) different tool -> new question.
    _kiem("b different tool san_luong -> new question",
          _hop(tool="san_luong") is None)
    # (c) chat / clarify -> new question.
    _kiem("c1 kind chat -> new question", _hop(kind="chat") is None)
    _kiem("c2 kind clarify -> new question", _hop(kind="clarify") is None)
    # (d) the reply language cannot change the decision: the same ticket
    # merges whether the selector built it from the ko reply or the en reply.
    r_ko = _hop()
    r_en = _hop()
    _kiem("d1 ko reply, window only -> merge", isinstance(r_ko, dict) and bool(KO_REPLY), r_ko)
    _kiem("d2 en reply, window only -> merge, same ticket as ko",
          r_en == r_ko and bool(EN_REPLY), r_en)
    # (e) expired / different factory -> no merge (as before).
    _kiem("e1 expired 30 min -> new question",
          CB.apply_ticket(_muc(), _ticket(), bay_gio=BAY_GIO + timedelta(minutes=30),
                          nha_may="TMS", nha_may_goc="TMS", doi_tuong_cho=EOLE) is None)
    _kiem("e2 different factory DJVN vs TMS -> new question",
          CB.apply_ticket(_muc(), _ticket(), bay_gio=BAY_GIO,
                          nha_may="DJVN", nha_may_goc="TMS", doi_tuong_cho=EOLE) is None)
    # (f) the selector receives the verbatim reply: no pre-selector rewrite.
    app_src = (Path(__file__).resolve().parents[1] / "app" / "app.py").read_text(encoding="utf-8")
    _kiem("f1 app.py has no thu_ghep call, no _ghep_cho, no user_input rewrite",
          "thu_ghep" not in app_src and "_ghep_cho" not in app_src
          and "user_input = _ghep_cho" not in app_src and "apply_ticket" in app_src, None)
    _kiem("f2 thu_ghep and _la_cau_moi_du_y are gone",
          not hasattr(CB, "thu_ghep") and not hasattr(CB, "_la_cau_moi_du_y"), None)
    cb_src = (Path(__file__).resolve().parents[1] / "app" / "planner" / "cho_bo_sung.py").read_text(encoding="utf-8")
    _kiem("f3 cho_bo_sung.py has no dem_serial_plan / tool_selector import / thu_ghep",
          "dem_serial_plan" not in cb_src and "import tool_selector" not in cb_src
          and "thu_ghep" not in cb_src and "_la_cau_moi_du_y" not in cb_src, None)
    # (g) E300 (GS E529, KHOAN-4203): this case pins exactly the window-only
    # shape — same tool, kind data, a concrete window for the waiting
    # khung_gio slot and NO object named — so it now merges: the waiting
    # question's object is filled in and tham_chieu_cau_truoc is NOT
    # rewritten (GS E544). Wider shapes stay new questions: a different
    # tool (b), a non-data kind (c), a different object (h).
    _g = _ticket(tham_chieu=False)
    _gr = CB.apply_ticket(_muc(), _g, bay_gio=BAY_GIO, nha_may="TMS", nha_may_goc="TMS", doi_tuong_cho=EOLE)
    _kiem("g window-only ticket without tham_chieu -> merge, waiting object filled, flag kept False",
          isinstance(_gr, dict) and _gr["khung"].get("doi_tuong") == EOLE
          and _gr["khung"].get("tham_chieu_cau_truoc") is False
          and "doi_tuong" not in _g["khung"], _gr)
    # (h) ticket refers to the previous question but names a different object.
    _kiem("h different object (plasma 1) -> new question",
          _hop(doi_tuong=PLASMA) is None)
    # (i) no concrete window -> new question.
    _kiem("i ticket with kieu khong_co, no window -> new question",
          _hop(window=False) is None)
    # (j) window still listed in missing -> new question.
    _kiem("j window listed in missing -> new question",
          _hop(missing=["thoi_gian"]) is None)
    # (k) malformed inputs -> new question.
    _kiem("k1 missing parameter other than khung_gio -> new question",
          CB.apply_ticket(_muc(thieu="may"), _ticket(), bay_gio=BAY_GIO,
                          nha_may="TMS", nha_may_goc="TMS", doi_tuong_cho=EOLE) is None)
    _kiem("k2 muc None -> new question",
          CB.apply_ticket(None, _ticket(), bay_gio=BAY_GIO) is None)
    _kiem("k3 ticket None -> new question",
          CB.apply_ticket(_muc(), None, bay_gio=BAY_GIO) is None)
    _kiem("k4 ticket without kind -> new question",
          CB.apply_ticket(_muc(), {"tool": "dem_serial", "khung": {"tham_chieu_cau_truoc": True,
                          "thoi_gian": {"kieu": "time_window", "from": FROM, "to": TO}}},
                          bay_gio=BAY_GIO) is None)

    # (l) zero LLM calls: no LLM name in the module, no reply-text parameter,
    # deterministic pure function.
    _kiem("l1 cho_bo_sung.py calls no LLM",
          all(s not in cb_src for s in ("chat_async", "chat_sync", "groq", "llm_router", "call_llm")), None)
    _kiem("l2 apply_ticket takes no reply text",
          set(inspect.signature(CB.apply_ticket).parameters) ==
          {"muc", "ticket", "bay_gio", "nha_may", "nha_may_goc", "doi_tuong_cho"}, None)
    _kiem("l3 deterministic: same inputs, same ticket out",
          _hop() == _hop(), None)
    # (m) ghi() kept contract.
    m = CB.ghi("dem_serial", CAU_GOC, "khung_gio", luc=BAY_GIO)
    _kiem("m ghi: 4 keys kept", set(m) == {"tool", "cau_goc", "thieu", "luc"}
          and m["tool"] == "dem_serial" and m["luc"] == BAY_GIO.isoformat(), m)
    # (n) expiry logs, ticket-based.
    lg = logging.getLogger("app.planner.cho_bo_sung")
    h = _Logs()
    lg.addHandler(h)
    old_lv = lg.level
    lg.setLevel(logging.DEBUG)
    try:
        h.msgs.clear()
        CB.apply_ticket(_muc(), _ticket(), bay_gio=BAY_GIO + timedelta(minutes=30),
                        nha_may="TMS", nha_may_goc="TMS", doi_tuong_cho=EOLE)
        _kiem("n1 expired: logs wait expired + has_time_window=True",
              any("wait expired" in s for s in h.msgs) and any("has_time_window=True" in s for s in h.msgs), h.msgs)
        h.msgs.clear()
        CB.apply_ticket(_muc(), _ticket(window=False), bay_gio=BAY_GIO + timedelta(minutes=30),
                        nha_may="TMS", nha_may_goc="TMS", doi_tuong_cho=EOLE)
        _kiem("n2 expired, ticket without window: has_time_window=False",
              any("has_time_window=False" in s for s in h.msgs), h.msgs)
    finally:
        lg.removeHandler(h)
        lg.setLevel(old_lv)
    print("%s — %d loi / %d ca" % ("DAT" if not LOI else "HONG", len(LOI), SO_CA[0]))
    sys.exit(1 if LOI else 0)


if __name__ == "__main__":
    main()

