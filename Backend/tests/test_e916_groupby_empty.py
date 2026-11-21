# -*- coding: utf-8 -*-
"""E916 — _validate drops group_by when the tool declares group_by: [].

Cases (from the ticket, not from product tables): a tool whose config
declares an empty group_by list drops a group_by the model wrote; a tool
with a non-empty allowed list keeps it (E158-D-V2); a tool that does not
declare group_by at all keeps the old behaviour. 0 Groq/MES."""
import io
import os
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import tool_selector as ts  # noqa: E402

fails = 0
cases = 0


def chk(ten, ok):
    global fails, cases
    cases += 1
    if not ok:
        fails += 1
        print("  HONG:", ten)


old_flag = os.environ.get("TRA_KHO_CHAT")
os.environ["TRA_KHO_CHAT"] = "1"
try:
    # 1. Tool declares group_by: [] (tra_kho) + args group_by ['shift'] -> dropped.
    r = ts._validate({"kind": "data", "tool": "tra_kho", "args": {"group_by": ["shift"]}}, {})
    chk("empty group_by drops shift", r is not None and "group_by" not in r["args"])
    # 2. Tool allows 'shift' (san_luong) -> kept (E158-D-V2 unchanged).
    r = ts._validate({"kind": "data", "tool": "san_luong", "args": {"group_by": ["shift"]}}, {})
    chk("non-empty allowed keeps shift", r is not None and r["args"].get("group_by") == ["shift"])
    # 3. Tool does not declare group_by at all -> old behaviour (kept).
    orig = ts.tool_by_name
    try:
        def _no_key(name):
            t = dict(orig(name))
            t.pop("group_by", None)
            return t
        ts.tool_by_name = _no_key
        r = ts._validate({"kind": "data", "tool": "san_luong", "args": {"group_by": ["shift"]}}, {})
        chk("undeclared keeps shift (old behaviour)", r is not None and r["args"].get("group_by") == ["shift"])
    finally:
        ts.tool_by_name = orig
    # 4. String form is dropped too for an empty-declaring tool.
    r = ts._validate({"kind": "data", "tool": "tra_kho", "args": {"group_by": "shift"}}, {})
    chk("empty group_by drops string shift", r is not None and "group_by" not in r["args"])
finally:
    if old_flag is None:
        os.environ.pop("TRA_KHO_CHAT", None)
    else:
        os.environ["TRA_KHO_CHAT"] = old_flag

print("Passed: %d/%d" % (cases - fails, cases))
sys.exit(1 if fails else 0)
