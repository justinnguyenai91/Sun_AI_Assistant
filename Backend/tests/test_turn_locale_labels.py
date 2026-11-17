# -*- coding: utf-8 -*-
"""GS E452 hotfix 4: a reopened message took the conversation locale, not the locale of its own turn, and the serial
count table showed raw keys (may / so_serial / ...) as column titles.

  K. columns.NHAN declares vi / en / ko labels for every key of a dem_serial_service row, none equal to the key.
  R. A stored table whose column label is still its raw key (key now labelled) gets the label of the turn's locale
     through bao_dam_co_chu; a column with a real label or an unlabelled key keeps its label; idempotent.
  T. /history, conversation locale "en" (opened in English), a later turn:
       - stored without turn locale (message 12087 shape), Vietnamese question -> table labels vi, response locale vi;
       - same with an English / Korean question -> en / ko;
       - stored WITH turn locale (response_json.locale) -> that locale wins over question and conversation;
       - serial count table stored with raw key labels -> labels of the turn locale.
  M. Mutations: turn locale = conversation locale -> T red; raw-label relabel off -> R / T serial red.
  (the relabel mutation runs R + T only: K reads co_nhan directly)
0 real Groq / MES / DB (history through the in-memory harness of test_b106_tester2).
Run: python tests/test_turn_locale_labels.py (from Backend).
"""
import copy
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import test_b106_tester2 as T  # noqa: E402  (sets env + fakes, does not run its suite on import)
from test_table_scalar_cells import OLD_TABLE, LABELS, table_of  # noqa: E402

from app import columns as C  # noqa: E402

RB = T.RB
H = T.H
FAILS = []
TOTAL = [0]
QUIET = [False]
SERIAL_KEYS = ("may", "ngay", "gio_tu", "gio_den", "so_serial", "so_luot", "manual_dong", "manual_qty")
SERIAL_TABLE = {"type": "table", "id": "t1",
                "columns": [{"key": k, "label": k, "type": "text", "align": "left"} for k in SERIAL_KEYS],
                "rows": [{"may": "PLASMA1", "ngay": "2026-11-17", "gio_tu": "08:00", "gio_den": "10:00",
                          "so_serial": 412, "so_luot": 430, "manual_dong": 0, "manual_qty": 0}], "total_rows": 1}
QUESTIONS = {"vi": "Ok show vậy kết quả sản xuất sáng giờ của TMS đi",
             "en": "Show the production results of TMS this morning",
             "ko": "\uc624\ub298 \uc544\uce68 TMS \uc0dd\uc0b0 \uc2e4\uc801 \ubcf4\uc5ec\uc918"}
_N = [0]


def check(name, ok, info=None):
    TOTAL[0] += 1
    if not ok:
        FAILS.append(name)
        if not QUIET[0]:
            print("FAIL", name, "" if info is None else repr(info)[:600])
    return ok


def labels(t):
    return [c.get("label") for c in (t or {}).get("columns") or []]


def stored_turn(question, response_json, conv_loc="en"):
    """A conversation opened in `conv_loc` with one stored turn (question + assistant message) -> sid."""
    _N[0] += 1
    sid = "e452-%d" % _N[0]
    c = T.Conversation(session_id=sid, user_id="u@b106t2", factory_code="TMS", locale=conv_loc)
    T.KHO.add(c)
    T.KHO.add(T.Message(conversation_id=c.id, role="user", content=question, request_id="rq-e452-%d" % _N[0]))
    T.KHO.add(T.Message(conversation_id=c.id, role="assistant", content="x", response_json=response_json,
                        request_id="rq-e452-%d" % _N[0]))
    return sid


def reopened(sid):
    code, hist = T.lich_su(sid)
    items = [m for m in (hist.get("messages") or []) if m.get("role") == "assistant"]
    return items[0] if code == 200 and len(items) == 1 else None


def legacy_resp(table, extra=None):
    r = {"response_version": 2, "request_id": "r12087",
         "blocks": [{"type": "text", "format": "markdown", "content": "Sản lượng: 1158"}, copy.deepcopy(table)],
         "usage": None}
    r.update(extra or {})
    return r


def suite_k():
    for k in SERIAL_KEYS:
        check("K %s has a label" % k, C.co_nhan(k))
        for loc in ("vi", "en", "ko"):
            lb = C.nhan(k, loc)
            check("K %s [%s] label is not the raw key" % (k, loc), lb and lb != k, lb)
        check("K %s labels differ per language (vi != ko)" % k, C.nhan(k, "vi") != C.nhan(k, "ko"))


def suite_r():
    for loc in ("vi", "en", "ko"):
        out = RB.bao_dam_co_chu([copy.deepcopy(SERIAL_TABLE)], "x", loc)
        t = table_of(out)
        check("R [%s]: raw serial keys relabelled" % loc,
              labels(t) == [C.nhan(k, loc) for k in SERIAL_KEYS], labels(t))
        again = RB.bao_dam_co_chu(copy.deepcopy(out), "x", loc)
        check("R [%s]: idempotent" % loc, labels(table_of(again)) == labels(t))
    kept = {"type": "table", "id": "t2", "columns": [
        {"key": "so_serial", "label": "Serial đã đếm", "type": "number", "align": "right"},
        {"key": "zz_unknown", "label": "zz_unknown", "type": "text", "align": "left"}],
        "rows": [{"so_serial": 1, "zz_unknown": "a"}], "total_rows": 1}
    t = table_of(RB.bao_dam_co_chu([copy.deepcopy(kept)], "x", "en"))
    check("R: real label and unlabelled key kept", labels(t) == ["Serial đã đếm", "zz_unknown"], labels(t))


def suite_t():
    for loc in ("vi", "en", "ko"):
        m = reopened(stored_turn(QUESTIONS[loc], legacy_resp(OLD_TABLE)))
        if not check("T [%s q, en conv]: /history 200 + 1 assistant message" % loc, m is not None):
            continue
        t = table_of(m.get("blocks") or [])
        check("T [%s q, en conv]: table labels in the turn language" % loc,
              t and labels(t)[:2] == list(LABELS[loc][:2]), labels(t))
        check("T [%s q, en conv]: locale = turn language" % loc, m.get("locale") == loc, m.get("locale"))
        check("T [%s q, en conv]: response.blocks same labels" % loc,
              labels(table_of((m.get("response") or {}).get("blocks") or [])) == labels(t))
    m = reopened(stored_turn(QUESTIONS["vi"], legacy_resp(OLD_TABLE, {"locale": "ko"})))
    t = table_of((m or {}).get("blocks") or [])
    check("T stored turn locale ko wins over vi question + en conv", t and labels(t)[:2] == list(LABELS["ko"][:2]),
          labels(t))
    m = reopened(stored_turn(QUESTIONS["vi"], legacy_resp(SERIAL_TABLE)))
    t = table_of((m or {}).get("blocks") or [])
    check("T serial table stored with raw keys -> vi labels", labels(t) == [C.nhan(k, "vi") for k in SERIAL_KEYS],
          labels(t))


def run_all_suites():
    suite_k()
    suite_r()
    suite_t()


def mutation(name, mod, patches, suites=None):
    saved = {k: getattr(mod, k) for k in patches}
    before = len(FAILS)
    QUIET[0] = True
    for k, v in patches.items():
        setattr(mod, k, v)
    try:
        for suite in suites or (run_all_suites,):
            suite()
    finally:
        for k, v in saved.items():
            setattr(mod, k, v)
        QUIET[0] = False
    caught = len(FAILS) - before
    del FAILS[before:]
    check("M %s -> suite turns red (%d checks)" % (name, caught), caught > 0)


def main():
    T.cai_gia()
    try:
        run_all_suites()
        n_real = TOTAL[0]
        mutation("turn locale = conversation locale", H,
                 {"_turn_locale": lambda resp, question, conv_locale: str(conv_locale or "")})
        real_co_nhan = C.co_nhan
        mutation("raw-label relabel off", C, {"co_nhan": lambda k: False if k in SERIAL_KEYS else real_co_nhan(k)},
                 suites=(suite_r, suite_t))
        TOTAL[0] = n_real + 2
    finally:
        T.go_gia()
    print("%s — %d loi / %d ca" % ("DAT" if not FAILS else "HONG", len(FAILS), TOTAL[0]))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
