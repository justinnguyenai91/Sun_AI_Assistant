# -*- coding: utf-8 -*-
"""E915 — ReDoS on English day_text patterns and the length guard.

(1) 30 English day strings keep the exact base values (from/to/key/text)
    through find() and hieu_thoi_gian(), pinned on 13/10/2026 (values read
    from the base commit before the fix, hand-checked against the calendar).
(2) 6 attack strings are each read in under 1 s (find + hieu_thoi_gian
    together, like test_b64_5c case_redos); the two space-padded ones are
    also timed directly on the compiled day_text en patterns, because the
    length guard alone would hide a slow pattern there.
(3) One real sentence per language (vi/en/ko) is unchanged.
(4) Guard boundary: a 2000-char input is still read, a 2001-char input
    with the same date up front is not read at all (no head truncation).

No Groq / MES calls. Run:  python tests/test_e915_redos_day_en.py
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

# (question, from, to) — all day_text, text is the question itself.
PINNED = [
    ("3 September 2026", "2026-09-03", "2026-09-03"),
    ("September 3, 2026", "2026-09-03", "2026-09-03"),
    ("September 3 2026", "2026-09-03", "2026-09-03"),
    ("3 September", "2026-09-03", "2026-09-03"),
    ("September 3", "2026-09-03", "2026-09-03"),
    ("3rd September 2026", "2026-09-03", "2026-09-03"),
    ("September 3rd, 2026", "2026-09-03", "2026-09-03"),
    ("3 Sep 2026", "2026-09-03", "2026-09-03"),
    ("Sep 3, 2026", "2026-09-03", "2026-09-03"),
    ("3 Sept 2026", "2026-09-03", "2026-09-03"),
    ("Sept 3 2026", "2026-09-03", "2026-09-03"),
    ("3 September, 2026", "2026-09-03", "2026-09-03"),
    ("September 3, 2025", "2025-09-03", "2025-09-03"),
    ("3 of September 2026", "2026-09-03", "2026-09-03"),
    ("3 September 2025", "2025-09-03", "2025-09-03"),
    ("15 January 2026", "2026-01-15", "2026-01-15"),
    ("January 15, 2026", "2026-01-15", "2026-01-15"),
    ("15 Jan 2026", "2026-01-15", "2026-01-15"),
    ("Jan 15 2026", "2026-01-15", "2026-01-15"),
    ("31 December 2026", "2026-12-31", "2026-12-31"),
    ("December 31, 2026", "2026-12-31", "2026-12-31"),
    ("1 February 2026", "2026-02-01", "2026-02-01"),
    ("February 1, 2026", "2026-02-01", "2026-02-01"),
    ("29 February 2028", "2028-02-29", "2028-02-29"),
    ("February 29, 2028", "2028-02-29", "2028-02-29"),
    ("May 3, 2026", "2026-05-03", "2026-05-03"),
    ("3 May 2026", "2026-05-03", "2026-05-03"),
    ("May 3 2026", "2026-05-03", "2026-05-03"),
    ("3rd May, 2026", "2026-05-03", "2026-05-03"),
    ("20 September 2026", "2026-09-20", "2026-09-20"),
]


def _ft(q):
    f = te.find(q, D13)
    return (f["from"], f["to"], f["key"], f["text"]) if f else None


def _hs_moc(q):
    return [(x["from"], x["to"], x["key"], x["text"])
            for x in te.hieu_thoi_gian(q, D13) if x["loai"] == "moc"]


def case_pinned():
    for q, frm, to in PINNED:
        want = (frm, to, "day_text", q)
        check("pinned find %r" % q, _ft(q) == want, _ft(q))
        check("pinned hieu %r" % q, _hs_moc(q) == [want], _hs_moc(q))

def case_redos():
    attacks = [
        "3 September " * 20013,
        "September 3 " * 20013,
        "3 September " + " " * 20000 + "x",
        "September 3 " + " " * 20000 + "x",
        "3 September, " * 20013,
        "September 3, " * 20013,
    ]
    for s in attacks:
        t0 = time.process_time()
        f = te.find(s, D13)
        h = te.hieu_thoi_gian(s, D13)
        dt = time.process_time() - t0
        check("ReDoS %r x%d < 1s, unread" % (s[:15], len(s)),
              dt < 1.0 and f is None and h == [], (round(dt, 3), f, h))
    # The rewritten year group alone (guard bypassed): the space-padded
    # strings took 5.05 s / 5.06 s per day_text en pattern on the base.
    cfg = te._load()
    for s in attacks[2:4]:
        for e in cfg["entries"]:
            if e["key"] != "day_text":
                continue
            for lang, rx in e["patterns"]:
                if lang != "en":
                    continue
                t0 = time.process_time()
                n = sum(1 for _ in rx.finditer(s))
                dt = time.process_time() - t0
                check("pattern day_text en %r < 1s" % s[:15], dt < 1.0, round(dt, 3))


def case_real_sentences():
    cases = [
        ("ng\u00e0y 3 th\u00e1ng 9 n\u0103m 2026",
         ("2026-09-03", "2026-09-03", "day_text", "ng\u00e0y 3 th\u00e1ng 9 n\u0103m 2026")),
        ("sales on 3 September 2026",
         ("2026-09-03", "2026-09-03", "day_text", "3 September 2026")),
        ("2026\ub144 9\uc6d4 3\uc77c",
         ("2026-09-03", "2026-09-03", "day_full", "2026\ub144 9\uc6d4 3\uc77c")),
    ]
    for q, want in cases:
        check("real find %r" % q, _ft(q) == want, _ft(q))
        check("real hieu %r" % q, _hs_moc(q) == [want], _hs_moc(q))


def case_guard_boundary():
    head = "3 September 2026"
    inside = head + "x" * (te.MAX_TIME_SCAN_CHARS - len(head))
    check("guard at MAX still read", len(inside) == te.MAX_TIME_SCAN_CHARS
          and _ft(inside) is not None and _ft(inside)[0] == "2026-09-03"
          and _hs_moc(inside) != [], (_ft(inside), _hs_moc(inside)))
    outside = head + "x" * (te.MAX_TIME_SCAN_CHARS - len(head) + 1)
    check("guard over MAX unread", len(outside) == te.MAX_TIME_SCAN_CHARS + 1
          and te.find(outside, D13) is None
          and te.hieu_thoi_gian(outside, D13) == [],
          (te.find(outside, D13), te.hieu_thoi_gian(outside, D13)))


def main():
    for fn in (case_pinned, case_redos, case_real_sentences, case_guard_boundary):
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
