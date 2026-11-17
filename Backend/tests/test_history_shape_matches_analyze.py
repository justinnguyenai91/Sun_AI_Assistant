# -*- coding: utf-8 -*-
"""GS E435 hotfix: GET /history/conversations/{sid} returns each assistant message's "response" with the same
top-level keys (and values) POST /analyze returned for that turn, so the MES FE can render a reopened conversation
with its live-answer renderer. Messages stored before the hotfix get the same frame with missing values empty.

Real POST /analyze + real record_exchange + real get_conversation, through the in-memory DB / fake Groq / fake MES
harness of test_b106_tester2 (0 real Groq, 0 real MES, 0 real DB).

  R. Round trip x vi / en / ko x (factory ask-back, period ask-back, data with factory, chat, UI command):
     history response keys AND message-level keys == /analyze keys (GS E437); every value equal; no internal key (kiem_so, turn_record, marker).
  L. Legacy messages (response_json None / blocks only / blocks + kiem_so + turn_record): keys == LEGACY_FRAME
     keys, chat_text = text the blocks show, user_input = question before it, session_id / locale from the conversation,
     blocks non-empty, no internal key.
  S. Storage: record_exchange still stores turn_record / kiem_so for the selector window and review (1B.4, B65-2).
Run: python tests/test_history_shape_matches_analyze.py (from Backend).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import test_b106_tester2 as T  # noqa: E402  (sets env + fakes, does not run its suite on import)

H = T.H
INTERNAL = ("kiem_so", "turn_record", "_full_payload")
# /history message metadata around the /analyze keys (GS E437)
MESSAGE_META = ("id", "role", "created_at", "feedback", "response")
FAILS = []
TOTAL = [0]


def check(name, ok, info=None):
    TOTAL[0] += 1
    if not ok:
        FAILS.append(name)
        print("FAIL", name, "" if info is None else repr(info)[:600])


def assistant_items(hist):
    return [m for m in (hist.get("messages") or []) if m.get("role") == "assistant"]


def round_trip(tag, question, loc, extra=None):
    code, body, sid, stored = T.hoi(question, loc, them=extra)
    check(tag + ": /analyze 200", code == 200, code)
    hcode, hist = T.lich_su(sid)
    items = assistant_items(hist)
    check(tag + ": /history 200 + 1 assistant message", hcode == 200 and len(items) == 1, (hcode, hist))
    if not items:
        return
    resp = items[0].get("response") or {}
    check(tag + ": same top-level keys as /analyze", set(resp) == set(body),
          {"only_analyze": sorted(set(body) - set(resp)), "only_history": sorted(set(resp) - set(body))})
    diff = [k for k in body if k in resp and resp[k] != body[k]]
    check(tag + ": every value equal to /analyze", not diff, {k: (body[k], resp[k]) for k in diff})
    check(tag + ": no internal key", not any(k in resp for k in INTERNAL), sorted(resp))
    check(tag + ": DB still holds the internal record", bool(stored) and isinstance(stored[0].response_json, dict))
    # GS E437: the MES FE reads the message itself like an /analyze payload
    msg = {k: v for k, v in items[0].items() if k not in MESSAGE_META}
    check(tag + ": message-level keys == /analyze keys", set(msg) == set(body),
          {"only_analyze": sorted(set(body) - set(msg)), "only_message": sorted(set(msg) - set(body))})
    mdiff = [k for k in body if k in msg and msg[k] != body[k]]
    check(tag + ": message-level values (blocks included) equal /analyze", not mdiff, mdiff)


def legacy(tag, content, response_json, loc):
    sid = T.tin_cu(content, response_json, loc)
    hcode, hist = T.lich_su(sid)
    items = assistant_items(hist)
    check(tag + ": /history 200 + 1 assistant message", hcode == 200 and len(items) == 1, (hcode, hist))
    if not items:
        return
    resp = items[0].get("response") or {}
    msg = {k: v for k, v in items[0].items() if k not in MESSAGE_META}
    check(tag + ": message-level keys == LEGACY_FRAME keys, values == response", set(msg) == set(H.LEGACY_FRAME)
          and all(msg[k] == resp.get(k) for k in msg), sorted(msg))
    check(tag + ": keys == LEGACY_FRAME keys (the /analyze data-answer keys)", set(resp) == set(H.LEGACY_FRAME),
          sorted(resp))
    check(tag + ": chat_text = text of the display blocks", resp.get("chat_text") == content, resp.get("chat_text"))
    check(tag + ": user_input = question before it", resp.get("user_input") == T._OLD_QUESTION[loc],
          resp.get("user_input"))
    check(tag + ": session_id / locale from conversation",
          resp.get("session_id") == sid and resp.get("locale") == loc, (resp.get("session_id"), resp.get("locale")))
    check(tag + ": request_id = message request_id", resp.get("request_id") == items[0].get("request_id"))
    bl = resp.get("blocks") or []
    check(tag + ": blocks non-empty text", bool(bl) and any(b.get("type") == "text" and b.get("content") for b in bl),
          bl)
    check(tag + ": empty values have the /analyze types",
          isinstance(resp.get("intent"), dict) and isinstance(resp.get("decision"), dict)
          and isinstance(resp.get("planner_result"), dict) and isinstance(resp.get("insights"), dict)
          and isinstance(resp.get("data_warnings"), list) and isinstance(resp.get("chat_backend"), dict), resp)
    check(tag + ": no internal key", not any(k in resp for k in INTERNAL), sorted(resp))


def run_suite():
    for loc in T.LOCS:
        round_trip("R factory ask-back [%s]" % loc, T.CAU_NHA_MAY[loc], loc)
        round_trip("R period ask-back [%s]" % loc, T.CAU_KY[loc], loc, {"factoryCode": "TMS"})
        round_trip("R data with factory [%s]" % loc, T.CAU_NHA_MAY[loc], loc, {"factoryCode": "TMS"})
        round_trip("R chat [%s]" % loc, T.CAU_CHAT[loc], loc)
        round_trip("R UI command [%s]" % loc, T.CAU_UI[loc], loc, {"factoryCode": "TMS"})
    text = "Sản lượng hôm qua: 120."
    blocks = [{"type": "text", "format": "markdown", "content": text}]
    for loc in T.LOCS:
        legacy("L none [%s]" % loc, text, None, loc)
        legacy("L blocks only [%s]" % loc, text, {"response_version": 2, "request_id": "x", "blocks": blocks,
                                                   "usage": {"total_tokens": 3}}, loc)
        legacy("L blocks + internal [%s]" % loc, text,
               {"response_version": 2, "blocks": blocks, "usage": None, "kiem_so": {"lech": []},
                "turn_record": {"kind": "data"}}, loc)
        # an old ui_command message stored an internal label as its text: chat_text must not carry it (B106 P3)
        label = "[Lệnh giao diện: hide_column Tên line]"
        sid = T.tin_cu(label, {"response_version": 2, "blocks": [
            {"type": "ui_command", "command": {"type": "hide_column", "column": "Tên line"}}]}, loc)
        items = assistant_items(T.lich_su(sid)[1])
        resp = (items[0].get("response") if items else None) or {}
        check("L ui_command label [%s]: chat_text = command description, no internal label" % loc,
              resp.get("chat_text") == T.RB._MO_TA_UI["hide_column"][loc] % "Tên line"
              and "[Lệnh" not in T.json.dumps(resp, ensure_ascii=False), resp.get("chat_text"))
    src = open(os.path.join(HERE, "..", "app", "history.py"), encoding="utf-8").read()
    check("S record_exchange still stores turn_record", 'stored["turn_record"] = turn_record' in src)
    check("S record_exchange still stores kiem_so", "stored[KHOA_KIEM_SO] = kiem_so" in src)


def main():
    T.cai_gia()
    try:
        run_suite()
    finally:
        T.go_gia()
    print("%s \u2014 %d loi / %d ca" % ("DAT" if not FAILS else "HONG", len(FAILS), TOTAL[0]))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
