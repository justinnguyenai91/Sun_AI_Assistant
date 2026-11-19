# -*- coding: utf-8 -*-
"""KHOAN-E688-M4-CA-CHAT-THAT-V1 (GS E688): real-chat cases CT-1911-04 / CT-1911-05.

Write-up + diagnosis only: ONE new test file, no app / prompt / yaml change.
Path under test: fake selector ticket (tests/_ticket.py) -> to_legacy_obj
-> kiem_khung -> POST /analyze, with _fake_selector answering the ONE
selector call. No LLM / MES / DB / docker. Harness is the head of
test_e201_ask_back_context (exec'd below, the pattern test_4203_cum_ten
uses); the xfail list follows the test_b65_7_luot2_tester pattern.

Assumptions, stated so a later round can replace them (E54: real chat
never reaches this lane; the fake material code stands in for the real one):
- The question wordings are reconstructions with the SAME meaning and the
  SAME lengths as the prod logs (CT-1911-04: 47 chars, CT-1911-05: 29).
- The tickets use ONLY the true prod routes (clarify / chat); every other
  field is minimal, and the ticket itself is an assumption.
- KNOWLEDGE_GAP_ENABLED=1 is the prod setting (prod answers the fixed
  chua_co_tri_thuc sentence for CT-1911-05).

CT-1911-04 (EN, DJVN, asks the PRODUCTION DATE of ONE material by its
material code, fake code '9XY100B'): prod selector -> clarify, Sun
answered 'Please tell me which data you would like to see.' (ask_back,
0 rows). Current behaviour reproduced exactly here: HTTP 200, intent
clarify / source ask_back, that exact sentence, 0 rows, 1 selector call.
The user had ALREADY stated the data (production date) and the object
(material code), so asking 'which data' is a REDUNDANT ask-back.
Diagnosis: UNDECIDED (c) -- the real ticket is not in the prod log, so
(a) vs (b) cannot be concluded from the assumed ticket (GS E689).
Candidates: (a) the selector picked hoi_lai/clarify although data +
object are explicit; (b) code: app.py:4374-4401 takes the clarify plan
to ask_back_reply.compose, which at ask_back_reply.py:222-236 falls back
to ask_back_mo ('which data') without looking at the frame doi_tuong
(the material code is IN the frame, see the to_legacy_obj check below).
Law: docs/kho-du-lieu-MES.md Q5 -- ask back only when the question is
not understood, with precise suggestions; and the line-191 pattern
('Sun chua doc duoc ...') when no tool exists. tools.yaml: truy_vet
needs a label / lot code; a material code is not a lot. The expectation
check below (DO, xfail) asserts the law: the reply must NOT ask which
data. CAN-S2: DO 1 sentence to capture the real ticket; ask chu SP in
one line what Sun should answer for production-date-by-material-code.

CT-1911-05 (VI, all caps, asks HOW TO do a task quickly, abbreviation
'GI' = goods issue): prod selector -> chat, Sun answered the fixed
chua_co_tri_thuc sentence. Current behaviour reproduced exactly here
and GREEN as a permanent control (GS E689): it is CORRECT under the
chu SP 08/11 law (no knowledge -> fixed 'dang cap nhat' sentence + log)
IF the guidance base has no GI / quick goods-issue entry. The missing
knowledge item (GI quick goods issue) goes to CAN-S2; no knowledge is
written here.

Controls (rule 4): CTRL-04 asks the same production-date question with
a REAL lot code -> truy_vet route is kept (not clarify). CTRL-05 is a
greeting -> chat, never chua_co_tri_thuc.

Run: cd Backend && python3 tests/test_e688_chat_that_1911.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
SRC = open(os.path.join(HERE, "test_e201_ask_back_context.py"), encoding="utf-8").read()
CUT = SRC.index("\ntry:\n    logging")
NS = {"__name__": "e201ctx688", "__file__": os.path.join(HERE, "test_e201_ask_back_context.py")}
exec(compile(SRC[:CUT], "test_e201_ask_back_context(head)", "exec"), NS)  # noqa: S102

import _ticket as tk  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402

ask = NS["ask"]
fs = NS["fs"]
_reset = NS["_reset"]

# Reconstructions (same meaning, same lengths as the prod logs).
Q04 = "What is the production date of material 9XY100B"  # len 47, prod len=47
Q05 = "L\u00c0M TH\u1ebe N\u00c0O \u0110\u1ec2 XU\u1ea4T GI NHANH?"  # len 29, prod len=29
ASK_BACK_MO_EN = "Please tell me which data you would like to see."
FIXED_VI = "N\u1ed9i dung n\u00e0y \u0111ang \u0111\u01b0\u1ee3c c\u1eadp nh\u1eadt, Sun s\u1ebd tr\u1ea3 l\u1eddi b\u1ea1n sau."

fails = 0
total = 0
xfail = []


def check(name, cond, detail="", xf=False):
    global fails, total
    total += 1
    if cond:
        print("OK  ", name)
    elif xf:
        xfail.append(name)
        print("XFAIL", name, detail)
    else:
        fails += 1
        print("SAI ", name, detail)


def _ask(text, plan, sid, factory="DJVN", locale="vi"):
    _reset(sid)
    code, body = ask(text, plan, sid, factory=factory, locale=locale)
    return code, body, len(fs.CALLS)


def _ticket_04():
    # Assumed ticket on the true prod route (clarify, loai_cau hoi_lai);
    # the material code rides in doi_tuong exactly as the user stated it.
    return tk.ticket(None, sentence_kind="hoi_lai",
                     objects=[{"loai": "vat_tu", "nguyen_van": "9XY100B"}],
                     factory="DJVN")

def ct_1911_04():
    """CT-1911-04: redundant ask-back for data + object already stated."""
    check("CT-1911-04 question length matches prod log (47)", len(Q04) == 47)
    legacy = ta.to_legacy_obj(_ticket_04())
    check("CT-1911-04 frame keeps the material code as doi_tuong",
          legacy.get("khung", {}).get("doi_tuong") == [{"nguyen_van": "9XY100B", "loai": "vat_tu"}])
    code, body, sel = _ask(Q04, _ticket_04(), "e688-04", locale="en")
    text = str(body.get("chat_text") or "")
    intent = body.get("intent") or {}
    check("CT-1911-04 HTTP 200", code == 200)
    check("CT-1911-04 intent clarify / source ask_back (prod)",
          intent.get("intent") == "clarify" and intent.get("source") == "ask_back", repr(intent))
    check("CT-1911-04 prod reply reproduced verbatim", text == ASK_BACK_MO_EN, repr(text))
    check("CT-1911-04 0 rows", body.get("planner_result") == {"data": [], "count": 0})
    check("CT-1911-04 needs_clarification", body.get("needs_clarification") is True)
    check("CT-1911-04 missing topic", body.get("missing") == ["topic"], repr(body.get("missing")))
    check("CT-1911-04 one selector call, no other LLM", sel == 1, repr(sel))
    # DO (law: Q5 + line-191 pattern): data + object already stated, so the
    # reply must NOT ask which data. Red today -> xfail with reason.
    check("CT-1911-04 EXPECTED: must not ask which data (already stated)",
          "which data you would like to see" not in text, repr(text), xf=True)


def ct_1911_05():
    """CT-1911-05: how-to with no knowledge -> fixed sentence (GREEN control)."""
    check("CT-1911-05 question length matches prod log (29)", len(Q05) == 29)
    plan = tk.ticket(None, sentence_kind="huong_dan", factory="DJVN")
    code, body, sel = _ask(Q05, plan, "e688-05", locale="vi")
    text = str(body.get("chat_text") or "")
    intent = body.get("intent") or {}
    check("CT-1911-05 HTTP 200", code == 200)
    check("CT-1911-05 fixed chua_co_tri_thuc sentence (prod)", text == FIXED_VI, repr(text))
    check("CT-1911-05 intent source chua_co_tri_thuc",
          intent.get("source") == "chua_co_tri_thuc", repr(intent))
    check("CT-1911-05 decision mode chat",
          (body.get("decision") or {}).get("mode") == "chat", repr(body.get("decision")))
    check("CT-1911-05 0 rows", body.get("planner_result") == {"data": [], "count": 0})
    check("CT-1911-05 one selector call, no other LLM", sel == 1, repr(sel))


def ctrl_04_lot():
    """CTRL-04: same question with a REAL lot code keeps the truy_vet route."""
    plan = tk.ticket("truy_vet", objects=[{"loai": "lo", "nguyen_van": "L01"}], factory="DJVN")
    code, body, sel = _ask("What is the production date of lot L01?", plan,
                           "e688-04c", locale="en")
    text = str(body.get("chat_text") or "")
    intent = body.get("intent") or {}
    check("CTRL-04 HTTP 200", code == 200)
    check("CTRL-04 route kept (truy_vet, not clarify)",
          str(intent.get("source") or "").startswith("truy_vet"), repr(intent))
    check("CTRL-04 never asks which data", "which data" not in text, repr(text))
    check("CTRL-04 one selector call", sel == 1, repr(sel))


def ctrl_05_hello():
    """CTRL-05: a greeting stays chat, never chua_co_tri_thuc."""
    code, body, sel = _ask("Xin ch\u00e0o", tk.chitchat("chao_hoi"), "e688-05c", locale="vi")
    text = str(body.get("chat_text") or "")
    intent = body.get("intent") or {}
    check("CTRL-05 HTTP 200", code == 200)
    check("CTRL-05 never chua_co_tri_thuc",
          intent.get("source") != "chua_co_tri_thuc", repr(intent))
    check("CTRL-05 not the fixed gap sentence", text != FIXED_VI, repr(text))
    check("CTRL-05 one selector call", sel == 1, repr(sel))


def main():
    import logging
    logging.getLogger().setLevel(logging.WARNING)
    saved_flag = os.environ.get("KNOWLEDGE_GAP_ENABLED")
    os.environ["KNOWLEDGE_GAP_ENABLED"] = "1"  # prod answers chua_co_tri_thuc
    NS["install"]()
    try:
        ct_1911_04()
        ct_1911_05()
        ctrl_04_lot()
        ctrl_05_hello()
    finally:
        NS["restore"]()
        if saved_flag is None:
            os.environ.pop("KNOWLEDGE_GAP_ENABLED", None)
        else:
            os.environ["KNOWLEDGE_GAP_ENABLED"] = saved_flag
    print("XFAIL (TO FIX LATER): %d" % len(xfail))
    print("%s - %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
