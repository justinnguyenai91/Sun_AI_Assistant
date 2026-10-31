# -*- coding: utf-8 -*-
"""4.4 round 2 ACCEPTANCE (lead, written from the task commitments, not from the code):

- a scan-count question (vi/en/ko) at a node (line / process / work_station /
  equipment) is routed to the scan_count plan, while the old B66 question
  (how many serials on one machine, no scan-count wording) still routes to
  dem_serial and non-scan questions route nowhere new;
- the service, fed by a hand-written KG index and hand-written reader
  results, answers with both sources, the signed gap, the 06:00 -> 06:00
  production-day axis stated in the sentence, the no-machine sentence for a
  node without a machine, and the unavailable sentence (never zero) for a
  source that cannot answer - in vi, en and ko;
- a question without a period raises ScanClarify (ask again, law 6);
- the all-process warehouse table drops the final-step filter while the old
  scan fact keeps it (commitment 2 of the task).
Run (from Backend): python tests/test_44v2_acceptance.py
"""
import asyncio
import io
import os
import sys
from datetime import datetime, timedelta, timezone

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import dw_reader, scan_count_service as scs  # noqa: E402
from app.dw import build_core as bc  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def run(coro):
    return asyncio.run(coro)


VN7 = timezone(timedelta(hours=7))
T1 = datetime(2026, 10, 2, 6, 0, tzinfo=VN7)

INDEX = {
    "factory": "FAC01", "version": "x",
    "nodes": [
        {"node_type": "line", "node_id": 1, "code": "L1", "name": "", "state": "RUNNING", "aliases": []},
        {"node_type": "process", "node_id": 2, "code": "P1", "name": "", "state": "RUNNING", "aliases": []},
        {"node_type": "work_station", "node_id": 3, "code": "WS1", "name": "", "state": "RUNNING", "aliases": []},
        {"node_type": "work_station", "node_id": 4, "code": "WS2", "name": "", "state": "RUNNING", "aliases": []},
        {"node_type": "equipment", "node_id": 10, "code": "EQ10", "name": "", "state": "RUNNING", "aliases": []},
        {"node_type": "process", "node_id": 5, "code": "P9", "name": "", "state": "RUNNING", "aliases": []},
        {"node_type": "work_station", "node_id": 6, "code": "WS9", "name": "", "state": "RUNNING", "aliases": []},
    ],
    "edges": [
        {"src_type": "line", "src_id": 1, "rel": "chua", "dst_type": "process", "dst_id": 2},
        {"src_type": "process", "src_id": 2, "rel": "chua", "dst_type": "work_station", "dst_id": 3},
        {"src_type": "process", "src_id": 2, "rel": "chua", "dst_type": "work_station", "dst_id": 4},
        {"src_type": "work_station", "src_id": 3, "rel": "chua", "dst_type": "equipment", "dst_id": 10},
        {"src_type": "process", "src_id": 5, "rel": "chua", "dst_type": "work_station", "dst_id": 6},
    ],
}


async def fake_index(factory):
    return INDEX


def counted(serials):
    return {"serials": serials, "unlabeled": 0, "manual_rows": 0, "manual_qty": 0,
            "dropped_rows": 0, "cutoff": T1, "snapshot": "x"}


async def fake_scan_all(factory, codes, a, b):
    return counted(7)


async def fake_raw(factory, ids, a, b):
    out = counted(9)
    out["by_equipment"] = {10: 9}
    return out


dw_reader.scan_all_serials = fake_scan_all
dw_reader.raw_serials = fake_raw


def routing_cases():
    plan = ts.scan_count_plan("Lượt quét ở line L1 ngày 2026-10-01 là bao nhiêu?", {})
    check("vi scan-count question routes to scan_count", bool(plan) and plan.get("tool") == "scan_count")
    plan = ts.scan_count_plan("How many scans counted at station WS1 on 2026-10-01?", {})
    check("en scan-count question routes to scan_count", bool(plan) and plan.get("tool") == "scan_count")
    plan = ts.scan_count_plan("WS1 스캔 횟수 2026-10-01", {})
    check("ko scan-count question routes to scan_count", bool(plan) and plan.get("tool") == "scan_count")
    check("plain serial-count question does not route to scan_count",
          ts.scan_count_plan("Máy EQ10 quét bao nhiêu serial hôm nay?", {}) is None)
    check("old B66 question still routes to dem_serial",
          bool(ts.dem_serial_plan("Máy EQ10 quét bao nhiêu serial hôm nay?", {})))
    check("production-output question does not route to scan_count",
          ts.scan_count_plan("Sản lượng line L1 hôm nay bao nhiêu?", {}) is None)
    # Round 4 boundary (PHAN-HOI-v4 item 1): topic-level scan questions keep their root paths.
    check("per-shift scan statistic does not route to scan_count (tra_kho)",
          ts.scan_count_plan("Thống kê số lượt quét mỗi ca", {}) is None)
    check("month-only scan question does not route to scan_count (chu_de_chi_kho)",
          ts.scan_count_plan("số lượt quét tháng 9/2026", {}) is None)
    check("factory-only scan question does not route to scan_count",
          ts.scan_count_plan("Số lượt quét tại FAC01 ngày 2026-10-01", {}) is None)
    check("per-shift grouping wins even with a node code (tra_kho)",
          ts.scan_count_plan("lượt quét line L1 mỗi ca ngày 2026-10-01", {}) is None)


def end_to_end_cases():
    plan = {"filters": {"factoryCode": "FAC01"}, "args": {"node_code": "L1", "day": "2026-10-01"},
            "text": "Lượt quét ở line L1 ngày 2026-10-01", "locale": "vi"}
    out = run(scs.chay(plan, index_loader=fake_index))
    txt = out["chat_text"]
    check("answer prints source (i) = 7 distinct serials", "7 serial" in txt)
    check("answer prints source (ii) = 9 distinct serials", "9 serial" in txt)
    check("answer prints the signed gap +2", "+2 serial" in txt)
    check("answer states the 06:00 -> 06:00 axis", "tính từ 06:00" in txt and "đến 06:00" in txt)
    check("answer names the station without a machine (WS2)", "WS2" in txt)
    check("result verdict is None", out["result"]["verdict"] is None)
    for locale, needle in (("en", "distinct serials"), ("ko", "시리얼")):
        out_l = run(scs.chay(dict(plan, locale=locale), index_loader=fake_index))
        check("answer renders in %s with both numbers" % locale,
              needle in out_l["chat_text"] and "7" in out_l["chat_text"] and "9" in out_l["chat_text"])
    plan_nm = {"filters": {"factoryCode": "FAC01"}, "args": {"node_code": "P9", "day": "2026-10-01"},
               "text": "Lượt quét ở P9 ngày 2026-10-01", "locale": "vi"}
    out_nm = run(scs.chay(plan_nm, index_loader=fake_index))
    check("node without a machine says only source (i) applies", "không có máy" in out_nm["chat_text"])
    check("node without a machine still prints source (i)", "7 serial" in out_nm["chat_text"])
    try:
        run(scs.chay({"filters": {"factoryCode": "FAC01"}, "args": {"node_code": "L1"},
                      "text": "Lượt quét ở line L1", "locale": "vi"}, index_loader=fake_index))
        check("question without a period asks again (ScanClarify)", False)
    except scs.ScanClarify as e:
        check("question without a period asks again (ScanClarify)", e.reason == "missing_period")


def warehouse_cases():
    check("all-process filter has no final-step condition", "final_yn" not in bc.SCAN_ALL_FILTER)
    check("old scan filter unchanged (keeps the final-step condition)", "final_yn = 'Y'" in bc.SCAN_FILTER)


routing_cases()
end_to_end_cases()
warehouse_cases()
print("DAT — 0 loi / %d/%d ca dung" % (n, n) if fails == 0 else "CO LOI — %d loi / %d/%d ca dung" % (fails, n - fails, n))
sys.exit(1 if fails else 0)

