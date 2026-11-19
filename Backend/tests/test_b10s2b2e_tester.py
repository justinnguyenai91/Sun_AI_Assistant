# -*- coding: utf-8 -*-
"""B10s2b2e tester — ca pha: _validate kind la/hong, tool an, desc sau doi, tools.yaml khong dup. 0 Groq/MES."""
import io
import os
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import yaml  # noqa: E402

from app.planner import tool_selector as ts  # noqa: E402

fails = 0
cases = 0


def chk(ten, ok):
    global fails, cases
    cases += 1
    if not ok:
        fails += 1
        print("  HONG:", ten)


def with_flag(v):
    if v is None:
        os.environ.pop("TRA_KHO_CHAT", None)
    else:
        os.environ["TRA_KHO_CHAT"] = v


old = os.environ.get("TRA_KHO_CHAT")
try:
    for k in ["", "xyz", None, 5, [], {}, "DATA ", "Data"]:
        for flag in (None, "1"):
            with_flag(flag)
            r = ts._validate({"kind": k, "tool": "san_luong"}, {})
            if str(k).strip().lower() == "data":
                chk("kind data %r" % k, r is not None and r["tool"] == "san_luong")
            else:
                chk("kind la %r -> None" % (k,), r is None)
    # tra_kho khi co tat: LLM de xuat van phai bi bo (None), khi bat thi nhan
    with_flag("0")
    chk("tra_kho tat -> None", ts._validate({"kind": "data", "tool": "tra_kho"}, {}) is None)
    chk("tool None -> None", ts._validate({"kind": "data", "tool": None}, {}) is None)
    with_flag("1")
    r = ts._validate({"kind": "data", "tool": "TRA_KHO ", "args": {"factory": "zzz", "group_by": ["shift"]}}, {})
    chk("tra_kho bat nhan", r is not None and r["entity"] == "warehouse_query")
    chk("tra_kho khong group_by", r is not None and "group_by" not in r["args"] or r["args"].get("group_by") in (None, []))
    chk("nha may la bi bo", r is not None and "factory" not in r["args"])
    # san_luong: group_by la bi loc, ngay dao nguoc duoc doi
    r = ts._validate({"kind": "data", "tool": "san_luong",
                      "args": {"from": "2026-12-31", "to": "2026-01-01", "group_by": ["xyz", "shift", "shift"]}}, {})
    # PR-S2 (E39): dates never come from the model, so a reversed pair is dropped, not swapped
    chk("ngay dao", "from" not in r["args"] and "to" not in r["args"])
    chk("group_by loc + khong trung", r["args"].get("group_by") == ["shift"])
    r = ts._validate({"kind": "data", "tool": "san_luong", "args": {"from": "2026-02-30", "to": "2026-03-01"}}, {})
    chk("ngay khong ton tai -> bo cap", "from" not in r["args"])
    # tools.yaml: ten khong trung, desc ASCII, khong rong
    doc = yaml.safe_load(open(os.path.join(BACKEND, "app", "config", "tools.yaml"), encoding="utf-8"))
    names = [t["name"] for t in doc["tools"]]
    chk("ten khong trung", len(names) == len(set(names)))
    for t in doc["tools"]:
        d = t.get("desc") or ""
        chk("desc ASCII %s" % t["name"], d.isascii() and len(d) > 10)
        chk("desc khong xuong dong %s" % t["name"], "\n" not in d)
    # prompt: luot quet khong lan sang cong cu khac ngoai san_luong/tra_kho/scan_count
    for t in doc["tools"]:
        # scan_count IS the scan-count tool (KHOAN-SCAN-COUNT-CONG-CU-LLM-V2): its desc legitimately says "LUOT QUET"
        if t["name"] not in ("san_luong", "tra_kho", "scan_count"):
            chk("luot quet chi o 3 tool: %s" % t["name"], "LUOT QUET" not in (t.get("desc") or ""))
        else:
            # GS E699 (a): candidate d10m-5 (prompt fingerprint 4011b08d89e0) rewrote the
            # scan_count desc to "SCAN COUNT tai MOT nut: ..." plus an English contract that
            # still states the scan counts at one named node; scan questions are rule-routed
            # (scan_count_triggers), not desc-routed. The marker word follows the new desc;
            # every other tool is still forbidden from carrying scan wording above.
            chk("luot quet o tool dung: %s" % t["name"], t["name"] != "scan_count" or "SCAN COUNT" in (t.get("desc") or ""))
finally:
    with_flag(old)

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "CO LOI", fails, cases))
sys.exit(1 if fails else 0)
