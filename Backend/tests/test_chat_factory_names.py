# -*- coding: utf-8 -*-
"""KHOAN-CHAT-NHAMAY-V1 — chat prompt lists only user-facing live factories.

The "Valid factory names" line in _chat_via_llm must come from the single
live source factory_registry.user_facing_factories(live_factories())
(LIVE_MAP), never from known_factory_codes() (MES URL env keys, which
include internal / test / cloud codes such as FAC01, DJVN1, *_CLOUD).

Run: python tests/test_chat_factory_names.py (from Backend). 0 Groq, 0 MES.
Writes / deletes no files.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
CUT = SRC.index("logging.disable(logging.NOTSET)")
NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:CUT], "test_dinh_tuyen_chung(phan dau)", "exec"), NS)  # noqa: S102

install = NS["install"]
restore = NS["restore"]
ask = NS["ask"]
TestClient = NS["TestClient"]
appmod = NS["appmod"]
CHAT = {"kind": "chat"}

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def _factory_line(prompt):
    m = re.search(r"Valid factory names[^\n]*", prompt or "")
    return m.group(0) if m else ""


def _chat_prompt(sid):
    """System prompt _chat_via_llm sends to the LLM for a greeting."""
    from app.ai import llm_router

    captured = []

    def record(messages, *a, **kw):
        captured.append(messages)
        return "FAKE REPLY"

    old_route = llm_router.route_llm
    llm_router.route_llm = record
    try:
        client = TestClient(appmod.app, raise_server_exceptions=False)
        ask(client, "xin ch\u00e0o", CHAT, sid)
    finally:
        llm_router.route_llm = old_route
    if not captured:
        return ""
    return str(captured[-1][0]["content"])


def _with_fake_known(codes, fn):
    from app.planner import scope_filters as sf

    old = sf.known_factory_codes
    sf.known_factory_codes = lambda: set(codes)
    try:
        return fn()
    finally:
        sf.known_factory_codes = old


def _with_live_map(mapping, fn):
    from app.planner import factory_registry as fr

    saved = dict(fr.LIVE_MAP)
    try:
        fr.LIVE_MAP.clear()
        fr.LIVE_MAP.update(mapping)
        return fn()
    finally:
        fr.LIVE_MAP.clear()
        fr.LIVE_MAP.update(saved)


def test_live_names_only():
    # 1. Env keys include internal / test / cloud codes: prompt shows only DJVN, TMS.
    line = _with_fake_known(
        {"FAC01", "DJVN1", "FAC01_CLOUD", "DJVN1_CLOUD", "TMS", "DJVN"},
        lambda: _factory_line(_chat_prompt("cfn1")))
    check("env keys with internal codes: line lists DJVN, TMS sorted (%s)" % line,
          "DJVN, TMS" in line)
    for bad in ("FAC01", "DJVN1", "Cloud", "(Cloud/Test)"):
        check("env keys with internal codes: line has no %s (%s)" % (bad, line),
              bad not in line)
    # 2. Empty env keys: the list still comes from LIVE_MAP, not from env.
    line = _with_fake_known(set(), lambda: _factory_line(_chat_prompt("cfn2")))
    check("empty env keys: line still lists DJVN, TMS (%s)" % line, "DJVN, TMS" in line)
    # 3. A third live factory in LIVE_MAP appears without any hardcoding.
    line = _with_live_map(
        {"TMS": "FAC01", "DJVN": "DJVN1", "NEWCO": "FAC99"},
        lambda: _with_fake_known(set(), lambda: _factory_line(_chat_prompt("cfn3"))))
    check("third live factory: line lists DJVN, NEWCO, TMS sorted (%s)" % line,
          "DJVN, NEWCO, TMS" in line)
    # 4. F10 still holds with the real env keys: DJVN before TMS on one line.
    line = _factory_line(_chat_prompt("cfn4"))
    check("F10 kept: Valid factory names line has DJVN before TMS (%s)" % line,
          re.search(r"Valid factory names[^\n]*DJVN[^\n]*TMS", line) is not None)


if __name__ == "__main__":
    import logging

    logging.disable(logging.CRITICAL)
    install()
    try:
        test_live_names_only()
    finally:
        restore()
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
