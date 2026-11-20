# -*- coding: utf-8 -*-
"""KHOAN-E866-M3-K-NGOAC-TOKEN-V1: brackets/quotes glued INSIDE a token
are token boundaries in tool_selector._phrase_tokens (GS E866).

Bug (real factory typing): the KO question writes the machine name as
'<hangul noun>(Plasma 1)' - the '(' sits in the middle of a token and
')' glues the following particle to the number, so _phrase_tokens never
produced the contiguous span tokens ('plasma', '1'); the E296 gate
(_drop_fabricated_ticket_spans) then dropped a REAL span, the frame
lost doi_tuong and dem_serial asked back for the machine in general.

Cases (expectations from the ticket, not from product tables):
(a) the KO question above keeps span 'Plasma 1' through the real drop;
(b) VI 'may(Plasma 1) ...' and EN 'machine(Plasma 1) ...' keep it too,
    and the '"name"' / '[name]' glued forms tokenize the same way;
(c) '08:00', 'BA-01', '1.5', 'PLASMA-1B' are NOT split (one token each);
(d) a fabricated span (not in the question) is still dropped (E296).
Mutation: removing the bracket/quote split makes (a) and (b) fail.
Run: python tests/test_e866_k_paren_token.py (from Backend)."""
import io, os, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import _groq_keys_fallback as _gkf  # noqa: E402
_gkf.install_if_missing()
from app.planner.tool_selector import (  # noqa: E402
    _contains_tokens, _drop_fabricated_ticket_spans, _phrase_tokens)

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if cond:
        print("OK  ", name)
    else:
        fails += 1
        print("SAI ", name)


KO_Q = ("\ud50c\ub77c\uc988\ub9c8 1\ubc88 \uae30\uacc4(Plasma 1)\ub97c "
        "\ud1b5\uacfc\ud55c \uc2dc\ub9ac\uc5bc\uc774 \uba87 \uac1c\uc57c?")
VI_Q = "may(Plasma 1) chay bao nhieu serial"
EN_Q = "machine(Plasma 1) ran how many serials"


def _drop(question, span):
    plan = {"khung": {"doi_tuong": [{"loai": "may", "nguyen_van": span}]}}
    result = {"args": {"equipment": "PLASMA-1"}, "missing": []}
    return _drop_fabricated_ticket_spans(result, plan, question, {})


def _kept(out, span):
    if "may" in (out.get("missing") or []):
        return False
    if "equipment" not in (out.get("args") or {}):
        return False
    frame = out.get("khung") or {}
    items = frame.get("doi_tuong")
    if items is not None:
        return any(isinstance(it, dict) and it.get("nguyen_van") == span for it in items)
    return True  # unchanged result: the input frame rides on the plan


# (a) KO: span tokens contiguous in the question + real drop keeps it.
check("(a) KO span tokens contiguous in question tokens",
      _contains_tokens(_phrase_tokens(KO_Q), _phrase_tokens("Plasma 1")))
check("(a) KO real span 'Plasma 1' kept by the E296 drop",
      _kept(_drop(KO_Q, "Plasma 1"), "Plasma 1"))
# (b) VI / EN parenthesised forms + quoted / bracketed glued forms.
check("(b) VI span tokens contiguous in question tokens",
      _contains_tokens(_phrase_tokens(VI_Q), _phrase_tokens("Plasma 1")))
check("(b) VI real span 'Plasma 1' kept by the E296 drop",
      _kept(_drop(VI_Q, "Plasma 1"), "Plasma 1"))
check("(b) EN real span 'Plasma 1' kept by the E296 drop",
      _kept(_drop(EN_Q, "Plasma 1"), "Plasma 1"))
check("(b) quoted form '\"Plasma 1\"' tokenizes as the bare span",
      _contains_tokens(_phrase_tokens('may "Plasma 1" chay bao nhieu serial'),
                       _phrase_tokens("Plasma 1")))
check("(b) bracketed form '[Plasma 1]' tokenizes as the bare span",
      _contains_tokens(_phrase_tokens("may [Plasma 1] chay bao nhieu serial"),
                       _phrase_tokens("Plasma 1")))
# (c) Codes / hour marks / decimals stay whole single tokens.
for raw, want in (("08:00", ("08:00",)), ("BA-01", ("ba-01",)),
                  ("1.5", ("1.5",)), ("PLASMA-1B", ("plasma-1b",))):
    check("(c) %r stays one token %r" % (raw, want), _phrase_tokens(raw) == want)
check("(c) hour mark inside a sentence stays whole",
      _contains_tokens(_phrase_tokens("tu 08:00 den gio"), _phrase_tokens("08:00")))
# (d) Fabricated span still dropped (E296 unchanged).
out_d = _drop(KO_Q, "Plasma 9")
check("(d) fabricated span 'Plasma 9' dropped: missing gains 'may'",
      "may" in (out_d.get("missing") or []))
check("(d) fabricated span dropped: equipment removed and frame item removed",
      "equipment" not in (out_d.get("args") or {})
      and not ((out_d.get("khung") or {}).get("doi_tuong") or []))
print("%s - %d loi / %d ca" % ("CO LOI" if fails else "DAT", fails, total))
print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
