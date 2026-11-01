# -*- coding: utf-8 -*-
"""MUSE-N9-B93C round 3: lock migration for the two tester suites whose
files are not in this package (muse_loai.txt group A: test_b93b.py and
test_b102_tester.py need git history, so S2 holds them).

What this file carries, so S2 can paste it verbatim into those suites:
  * old_to_new_b93c_b93b / old_to_new_b93c_b102: named conversions that
    map the OLD lock of exactly the affected Vietnamese single-month cases
    to the NEW behaviour. Reason, recorded on every conversion: MUSE-N9-B93C
    (a single-bucket month filter is not a grouping dimension).
  * _check_old_to_new_b93c_b93b / _check_old_to_new_b93c_b102: self-checks
    of those conversions on hand-written old/new fixtures (the fixtures are
    the values measured with the package probes on the pre-fix tree, see
    XONG.txt; they are not copied from the product code).

Scope guard: each conversion only transforms its named cases and returns
any other case unchanged. No lock is broadened, no case is deleted, no
question is changed. The conversions touch only month-derived fields:
  * b93b: decision.group_by loses 'month'; loss.machine.month becomes
    loss.machine (same template family, month column dropped). Everything
    else (http, error, chat_text, filters) is identical old vs new.
  * b102: ctx.last_group_by loses 'month'; the month filler line
    disappears from chat_text. Everything else (http, error, MES calls,
    time range) is identical.

Live checks run the package probes in subprocesses (fake MES, 0 real data):
  * _b93b_hanh_vi.py for dung_vi_ok_user / loi_vi_ok_user.
  * _n9_b93c_v3_b102_chains.py for b_nhom_ok / g_rong.

Run from Backend: python tests/test_n9_b93c_v3.py
"""
import copy
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))

# Affected case names, exactly as named in PHAN-HOI-v3. Reason: MUSE-N9-B93C.
B93B_CASES = ("dung_vi_ok_user", "loi_vi_ok_user")
B102_CHAINS = ("b_nhom_ok", "g_rong")
_MONTH_FILLER = re.compile(
    r"^.*Tháng \d{4}-\d{2} không có dữ liệu — dòng chỉ điền cho đủ khoảng, không phải số đo\.\n",
    re.MULTILINE)


def old_to_new_b93c_b93b(old, case_name):
    """Map an old test_b93b lock to the new lock. MUSE-N9-B93C: only the
    named Vietnamese single-month cases change; all others pass through."""
    out = copy.deepcopy(old)
    if case_name not in B93B_CASES:
        return out
    decision = out.get("decision") or {}
    group_by = decision.get("group_by")
    if isinstance(group_by, list):
        decision["group_by"] = [g for g in group_by if g != "month"]
    if decision.get("template_id") == "loss.machine.month":
        decision["template_id"] = "loss.machine"
    return out


def old_to_new_b93c_b102(old_turn, chain_name):
    """Map an old test_b102_tester turn lock to the new lock. MUSE-N9-B93C:
    only the named chains change; all other turns pass through."""
    out = copy.deepcopy(old_turn)
    if chain_name not in B102_CHAINS:
        return out
    ctx = out.get("ctx") or {}
    group_by = ctx.get("last_group_by")
    if isinstance(group_by, list):
        ctx["last_group_by"] = [g for g in group_by if g != "month"]
    chat = out.get("chat_text")
    if isinstance(chat, str):
        out["chat_text"] = _MONTH_FILLER.sub("", chat)
    return out


fails = total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("FAIL %s: %r" % (name, info))


def _check_old_to_new_b93c_b93b():
    old_dung = {"http": 200, "error": None,
                "decision": {"entity": "loss_time", "group_by": ["month", "equipment"],
                             "template_id": "loss.machine.month",
                             "filters": {"factoryCode": "TMS", "from": "2026-09-01", "to": "2026-09-30"}},
                "chat_text": "loss time TMS September 2026"}
    new_dung = old_to_new_b93c_b93b(old_dung, "dung_vi_ok_user")
    check("b93b dung group_by", new_dung["decision"]["group_by"] == ["equipment"], new_dung)
    check("b93b dung template", new_dung["decision"]["template_id"] == "loss.machine", new_dung)
    check("b93b dung untouched", new_dung["http"] == 200 and new_dung["error"] is None
          and new_dung["decision"]["filters"] == old_dung["decision"]["filters"]
          and new_dung["chat_text"] == old_dung["chat_text"], new_dung)
    old_loi = {"http": 200, "error": None,
               "decision": {"entity": "defect", "group_by": ["line", "month"], "template_id": None,
                            "filters": {"factoryCode": "TMS", "from": "2026-09-01", "to": "2026-09-30"}},
               "chat_text": "defect TMS September 2026"}
    new_loi = old_to_new_b93c_b93b(old_loi, "loi_vi_ok_user")
    check("b93b loi group_by", new_loi["decision"]["group_by"] == ["line"], new_loi)
    check("b93b loi template unchanged", new_loi["decision"]["template_id"] is None, new_loi)
    check("b93b loi untouched", new_loi["http"] == 200 and new_loi["error"] is None
          and new_loi["chat_text"] == old_loi["chat_text"], new_loi)
    check("b93b out of scope unchanged",
          old_to_new_b93c_b93b(old_dung, "dung_en_ok_user") == old_dung, old_dung)
    check("b93b conversion idempotent on new",
          old_to_new_b93c_b93b(new_dung, "dung_vi_ok_user") == new_dung, new_dung)
    check("b93b conversion does not mutate input",
          old_dung["decision"]["group_by"] == ["month", "equipment"], old_dung)

def _check_old_to_new_b93c_b102():
    sep = {"http": 200, "error": None, "chat_text": "production TMS September 2026",
           "ctx": {"factory_code": "TMS", "last_time_from": "2026-09-01", "last_time_to": "2026-09-30",
                   "last_entity": "production", "last_group_by": ["line", "month"]}}
    new_sep = old_to_new_b93c_b102(sep, "b_nhom_ok")
    check("b102 sep ctx", new_sep["ctx"]["last_group_by"] == ["line"], new_sep)
    check("b102 sep chat unchanged", new_sep["chat_text"] == sep["chat_text"], new_sep)
    check("b102 sep time range unchanged",
          new_sep["ctx"]["last_time_from"] == "2026-09-01"
          and new_sep["ctx"]["last_time_to"] == "2026-09-30", new_sep)
    jul_chat = ("production TMS July 2026\n\nnote\n\n"
                "ℹ️ Tháng 2026-07 không có dữ liệu — dòng chỉ điền cho đủ khoảng, không phải số đo.\n"
                "ℹ️ TMS: other note.")
    jul = {"http": 200, "error": None, "chat_text": jul_chat,
           "ctx": {"factory_code": "TMS", "last_time_from": "2026-07-01", "last_time_to": "2026-07-31",
                   "last_entity": "production", "last_group_by": ["line", "month"]}}
    new_jul = old_to_new_b93c_b102(jul, "g_rong")
    check("b102 jul ctx", new_jul["ctx"]["last_group_by"] == ["line"], new_jul)
    check("b102 jul filler removed",
          "2026-07 không có dữ liệu" not in new_jul["chat_text"]
          and new_jul["chat_text"].endswith("ℹ️ TMS: other note."), new_jul)
    check("b102 out of scope unchanged",
          old_to_new_b93c_b102(sep, "dc_ok") == sep, sep)
    check("b102 conversion idempotent on new",
          old_to_new_b93c_b102(new_sep, "b_nhom_ok") == new_sep, new_sep)


_check_old_to_new_b93c_b93b()
_check_old_to_new_b93c_b102()

# Live: b93b probe, current tree.
_proc = subprocess.run([sys.executable, os.path.join(HERE, "_b93b_hanh_vi.py"), ".",
                        "dung_vi_ok_user,loi_vi_ok_user"],
                       cwd=BACKEND, capture_output=True, text=True, timeout=300)
check("b93b probe runs", _proc.returncode == 0, _proc.stdout[-500:] + _proc.stderr[-500:])
_live = json.loads(_proc.stdout)["kq"]
for _case in B93B_CASES:
    _raw = json.loads(_live[_case]["raw"])
    _dec = _raw.get("decision") or {}
    check("b93b live %s http/error" % _case, _live[_case].get("http") == 200 and _raw.get("error") is None, _raw.get("error"))
    check("b93b live %s conversion identity on new" % _case,
          old_to_new_b93c_b93b(_raw, _case)["decision"]["group_by"] == _dec.get("group_by"), _dec)
check("b93b live dung group_by", json.loads(_live["dung_vi_ok_user"]["raw"])["decision"]["group_by"] == ["equipment"], _live)
check("b93b live dung template", json.loads(_live["dung_vi_ok_user"]["raw"])["decision"]["template_id"] == "loss.machine", _live)
check("b93b live loi group_by", json.loads(_live["loi_vi_ok_user"]["raw"])["decision"]["group_by"] == ["line"], _live)

# Live: b102 chains, current tree.
with tempfile.TemporaryDirectory(prefix="n9b93c_v3_") as _d:
    _out = os.path.join(_d, "b102.json")
    _proc2 = subprocess.run([sys.executable, os.path.join(HERE, "_n9_b93c_v3_b102_chains.py"),
                             BACKEND, _out], cwd=BACKEND, capture_output=True, text=True, timeout=300)
    check("b102 chains run", _proc2.returncode == 0, _proc2.stdout[-500:] + _proc2.stderr[-500:])
    _chains = json.load(open(_out, encoding="utf-8"))["kq"]
    for _turn in _chains["b_nhom_ok"]:
        check("b102 live b_nhom_ok ctx", _turn["ctx"]["last_group_by"] == ["line"], _turn["ctx"])
        check("b102 live b_nhom_ok http/error", _turn["http"] == 200 and _turn["error"] is None, _turn)
    for _turn in _chains["g_rong"]:
        check("b102 live g_rong ctx", _turn["ctx"]["last_group_by"] == ["line"], _turn["ctx"])
        check("b102 live g_rong no month filler", "không có dữ liệu — dòng chỉ điền" not in _turn["chat_text"], _turn["chat_text"])
        check("b102 live g_rong http/error", _turn["http"] == 200 and _turn["error"] is None, _turn)

print("%d/%d ca dung" % (total - fails, total))
raise SystemExit(1 if fails else 0)

