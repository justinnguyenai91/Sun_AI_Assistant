# -*- coding: utf-8 -*-
"""E938 — ReDoS guards for the May day patterns (P1) and the abbreviated
month_span list (P2), and removal of the dead _DON_VI_TG (P4).

(a) The pinned questions keep their exact base values through find() and
hieu_thoi_gian(), pinned on 13/10/2026. One pinned value CHANGED from the
base on purpose and is recorded here, not hidden: 'May 5,2026' read as
nothing on the base (the (?![.,]\\d) lookahead after the day blocked the
comma-year), while the brief requires it to read as 2026-05-05, so the
month-first May pattern also narrows that lookahead to 1-3 digits not
followed by a digit. Decimals ('May 5.2', 'May 5,2') still read as nothing.
(b) The two attack strings are timed directly on the compiled patterns
(the length guard alone would hide a slow pattern there): 'May 5' + N
spaces + '!' and 'T1 ' x N + 'T13', N = 2000 / 4000 / 8000. Each read
must stay under 0.5 s and grow about linearly (t8000/t4000 < 3).
(c) _DON_VI_TG is gone from time_expressions (P4: no caller in the repo).

No Groq / MES calls. Run:  python tests/test_e938_redos_p1_p2.py
(from the Backend directory).
"""
import io
import os
import sys
import time
from datetime import date

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import time_expressions as te  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


D13 = date(2026, 10, 13)

# (question, from, to, key) — find text is the question itself.
PINNED_MOC = [
    ("May 5 2026", "2026-05-05", "2026-05-05", "day_text"),
    ("May 5, 2026", "2026-05-05", "2026-05-05", "day_text"),
    ("May 5,2026", "2026-05-05", "2026-05-05", "day_text"),
    ("5 May 2026", "2026-05-05", "2026-05-05", "day_text"),
    ("5th of May, 2026", "2026-05-05", "2026-05-05", "day_text"),
    ("T8 T9 T10", "2026-08-01", "2026-10-31", "month_span"),
    ("T1 T2 T3 T4 T5 T6 T7 T8 T9 T10 T11 T12",
     "2026-01-01", "2026-12-31", "month_span"),
]


def _ft(q):
    f = te.find(q, D13)
    return (f["from"], f["to"], f["key"], f["text"]) if f else None


def _hs(q):
    return [(x["from"], x["to"], x["key"], x["loai"], x["text"])
            for x in te.hieu_thoi_gian(q, D13)]


def case_pinned():
    for q, frm, to, key in PINNED_MOC:
        want = (frm, to, key, q)
        check("pinned find %r" % q, _ft(q) == want, _ft(q))
        check("pinned hieu %r" % q, _hs(q) == [(frm, to, key, "moc", q)], _hs(q))
    check("pinned find T2 T8 T3 hoi lai",
          te.find("T2 T8 T3", D13) is None, te.find("T2 T8 T3", D13))
    check("pinned hieu T2 T8 T3 hoi lai",
          _hs("T2 T8 T3") == [(None, None, "month_span", "hoi_lai", "T2 T8 T3")],
          _hs("T2 T8 T3"))
    check("pinned find T13 none", te.find("T13", D13) is None, te.find("T13", D13))
    check("pinned hieu T13 none", _hs("T13") == [], _hs("T13"))
    for q in ("May 5.2", "May 5,2"):
        check("decimal still unread %r" % q,
              te.find(q, D13) is None and _hs(q) == [],
              (te.find(q, D13), _hs(q)))


def _target_patterns():
    cfg = te._load()
    may = [rx for e in cfg["entries"] if e["key"] == "day_text"
           for lang, rx in e["patterns"]
           if lang == "en" and "(?P<month_name>may)" in rx.pattern
           and rx.pattern.find("month_name") < rx.pattern.find("(?P<day>")]
    span = [rx for e in cfg["entries"] if e["key"] == "month_span"
            for lang, rx in e["patterns"] if "giua" in rx.pattern]
    return may, span


def case_redos():
    may, span = _target_patterns()
    check("one May month-first pattern", len(may) == 1, len(may))
    check("one month_span list pattern", len(span) == 1, len(span))
    if len(may) != 1 or len(span) != 1:
        return
    for label, rx, mk in (
            ("May", may[0], lambda n: "May 5" + " " * n + "!"),
            ("month_span", span[0], lambda n: "T1 " * n + "T13")):
        ts = {}
        for n in (2000, 4000, 8000):
            t0 = time.process_time()
            r = rx.search(mk(n))
            dt = time.process_time() - t0
            ts[n] = dt
            check("%s n=%d < 0.5s, no match" % (label, n),
                  dt < 0.5 and r is None, round(dt, 4))
        ratio = ts[8000] / ts[4000] if ts[4000] > 0 else 99.0
        check("%s ratio t8000/t4000 < 3" % label, ratio < 3, round(ratio, 2))


def case_p4():
    check("no _DON_VI_TG", not hasattr(te, "_DON_VI_TG"))


def main():
    for fn in (case_pinned, case_redos, case_p4):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            check("%s vo %r" % (fn.__name__, e), False)
    print("Passed: %d/%d" % (total - fails, total))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
