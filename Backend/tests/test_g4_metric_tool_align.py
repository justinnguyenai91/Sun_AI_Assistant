# -*- coding: utf-8 -*-
"""G4 metric-to-tool alignment: the tool a frame metric set can answer.

Contract (MUSE-1B-G4v2): tools.yaml metrics is the single tool-to-metric
source; tool_selector._align_tool_with_frame_metrics switches a data plan
to the one tool covering the whole frame metric set only when the chosen
tool has metrics, covers none of the keys, and exactly one tool covers
them all; multi_metric._tool_for_metric picks the tool from the same
source (ontology entity preferred, else first in tools.yaml order) and
plan_metrics with runnable_entities reports a key whose tool has no
template as ask_separately while other runs still execute; dem_serial
_giai_may asks for the machine (HoiLai hoi_may) when the question names
no machine, keeps KhongThay when a named machine is not found, and keeps
HoiLai nhieu_may for ambiguous machines.

Run (from Backend): ../.venv/bin/python tests/test_g4_metric_tool_align.py
"""
import asyncio
import copy
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false"})
os.environ.pop("TRA_KHO_CHAT", None)

import logging  # noqa: E402

logging.disable(logging.CRITICAL)
fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:400],))


try:
    from app.planner import tool_selector as ts  # noqa: E402
    from app.planner.domain_registry import get_registry  # noqa: E402
    from app.planner.multi_metric import _tool_for_metric, plan_metrics  # noqa: E402
    from app.planner.query_builder import QueryBuilder  # noqa: E402
    from app.ai import khung_tra_loi as ktl  # noqa: E402
    ONTOLOGY = copy.deepcopy(get_registry()._doc)
    TOOLS = [dict(t) for t in ts.tools()]
    _SETUP_ERR = None
except Exception as e:  # noqa: E402,BLE001
    ONTOLOGY, TOOLS, _SETUP_ERR = {}, [], repr(e)
check("setup imports", _SETUP_ERR is None, _SETUP_ERR)


def plan(tool, keys_frame=None, group_by=None):
    p = {"kind": "data", "tool": tool, "entity": "x", "args": {}}
    if group_by is not None:
        p["args"]["group_by"] = list(group_by)
    return p


def aligned(tool, keys, group_by=None, extra_frame=None):
    frame = {"chi_so": list(keys)}
    if extra_frame:
        frame.update(extra_frame)
    return ts._align_tool_with_frame_metrics(plan(tool, group_by=group_by), frame)


# --- _align: switches (tool, entity, group_by dropped for dem_serial) ---
r = aligned("san_luong", ["so_serial"], group_by=["line"])
check("align san_luong+so_serial -> dem_serial, group_by dropped", r.get("tool") == "dem_serial" and r.get("entity") == "serial_count" and "group_by" not in r.get("args", {}), r)
for flag in (True, False):
    r = aligned("san_luong", ["so_serial"], extra_frame={"tham_chieu_cau_truoc": flag})
    check("align san_luong+so_serial tham_chieu=%s -> dem_serial" % flag, r.get("tool") == "dem_serial", r)
for tool, keys, want in (("san_luong", ["availability_rate"], "oee"), ("san_luong", ["downtime_hours"], "dung_may"), ("loi", ["oee"], "oee")):
    r = aligned(tool, keys)
    check("align %s+%s -> %s" % (tool, keys, want), r.get("tool") == want, r)
# --- _align: keeps ---
for tool, keys in (("dung_may", ["downtime_hours"]), ("oee", ["availability_rate"]), ("oee", ["quality_rate"]), ("loi", ["yield_rate"]), ("dem_serial", ["actual_production_qty"]), ("san_luong", ["defect_percent"]), ("lich_san_xuat", ["plan_qty"]), ("hoi_sau", ["defect_count"]), ("hoi_sau", ["so_serial"]), ("tra_kho", ["actual_production_qty"]), ("loi", ["actual_production_qty"]), ("san_luong", ["actual_production_qty", "so_serial"]), ("san_luong", ["khoa_la"]), ("san_luong", [])):
    r = aligned(tool, keys)
    check("align keep %s+%s" % (tool, keys), r.get("tool") == tool, r)
r = ts._align_tool_with_frame_metrics({"kind": "chat", "tool": "san_luong", "args": {}}, {"chi_so": ["so_serial"]})
check("align keep kind chat", r.get("tool") == "san_luong", r)

# --- _tool_for_metric: ontology entity preferred, else first in order ---
check("tool_for availability_rate/production -> oee", _tool_for_metric(TOOLS, "availability_rate", "production") == "oee")
check("tool_for yield_rate/production -> san_luong", _tool_for_metric(TOOLS, "yield_rate", "production") == "san_luong")
check("tool_for defect_percent/defect -> loi", _tool_for_metric(TOOLS, "defect_percent", "defect") == "loi")
check("tool_for so_serial/no entity -> dem_serial", _tool_for_metric(TOOLS, "so_serial", None) == "dem_serial")
check("tool_for unknown -> None", _tool_for_metric(TOOLS, "khoa_la", "production") is None)


def period():
    return {"kieu": "ky_lich", "nguyen_van": "hom nay", "don_vi": "ngay", "vi_tri": "nay"}


def mm_frame(keys):
    return {"kind": "data", "chi_so": list(keys), "thoi_gian": period(), "cum_ky_nguyen_van": "hom nay"}


def runs_of(result):
    return [(r["metric"], r["tool"]) for r in result.get("runs", [])]


RUNNABLE = {str(t.get("entity")) for t in QueryBuilder()._mau() if isinstance(t, dict) and t.get("entity")}
check("runnable excludes serial_count", "serial_count" not in RUNNABLE, sorted(RUNNABLE))
r = plan_metrics(mm_frame(["actual_production_qty", "so_serial"]), ONTOLOGY, TOOLS, runnable_entities=RUNNABLE)
check("plan_metrics mixed -> san_luong run, so_serial ask_separately", runs_of(r) == [("actual_production_qty", "san_luong")] and r.get("unsupported") == [{"name": "so_serial", "reason": "ask_separately"}] and r.get("clarify") is None, r)
r = plan_metrics(mm_frame(["availability_rate", "oee"]), ONTOLOGY, TOOLS, runnable_entities=RUNNABLE)
check("plan_metrics availability+oee -> oee runs", runs_of(r) == [("availability_rate", "oee"), ("oee", "oee")], r)
r = plan_metrics(mm_frame(["downtime_hours"]), ONTOLOGY, TOOLS)
check("plan_metrics downtime_hours -> dung_may", runs_of(r) == [("downtime_hours", "dung_may")], r)

# --- config: metrics source covers every known key, and nothing else ---
_known = set(ONTOLOGY.get("metrics") or {}) | set((ONTOLOGY.get("khung") or {}).get("chi_so_them") or [])
_declared = set()
for _t in TOOLS:
    _declared.update(str(m) for m in (_t.get("metrics") or []))
check("config every known key has a tool", _known <= _declared, sorted(_known - _declared))
check("config every declared key is known", _declared <= _known, sorted(_declared - _known))
check("config chi_so_them not in ontology metrics", not (set((ONTOLOGY.get("khung") or {}).get("chi_so_them") or []) & set(ONTOLOGY.get("metrics") or {})))
_provides = {}
for _tpl in QueryBuilder()._mau():
    if isinstance(_tpl, dict) and _tpl.get("entity"):
        _provides.setdefault(str(_tpl["entity"]), set()).update(str(p) for p in (_tpl.get("provides") or []) if isinstance(p, str))
for _t in TOOLS:
    _ent = str(_t.get("entity") or "")
    if _ent in _provides:
        check("config tool %s metrics cover template provides" % _t.get("name"), (_provides[_ent] & _known) <= set(str(m) for m in (_t.get("metrics") or [])), sorted((_provides[_ent] & _known) - set(str(m) for m in (_t.get("metrics") or []))))
check("prompt tool lines hide metrics", "metrics" not in ts._tool_lines(), ts._tool_lines()[:200])
_lines = ts._tool_lines().split("\n")
_expected = []
for _t in TOOLS:
    _gb = ", ".join(_t.get("group_by") or []) or "khong"
    _extra = " | ".join("%s: %s" % (k, v) for k, v in (_t.get("extra") or {}).items())
    _suffix = (" | " + _extra) if _extra else ""
    _req = ", ".join(str(x) for x in (_t.get("requires_one") or []) if str(x).strip())
    if _req:  # 1B-G1 prints requires_one on the tool line
        _suffix += " | requires_one: " + _req
    _expected.append("- %s: %s | group_by cho phep: %s%s" % (_t["name"], _t.get("desc") or "", _gb, _suffix))
check("prompt tool lines built only from desc/group_by/extra/requires_one", _lines == _expected)


# --- giai_may: no machine named / named but not found / ambiguous ---
try:
    from app.adapters import dem_serial_service as _dss  # noqa: E402
    from app.planner import thuc_the as _tt  # noqa: E402
    _GM_ERR = None
except Exception as e:  # noqa: E402,BLE001
    _dss, _tt, _GM_ERR = None, None, repr(e)
check("giai_may imports", _GM_ERR is None, _GM_ERR)
if _dss is not None:
    _DM = [{"equipment_code": "TMS-029-0001", "equipment_name": "Air Leak Test 1", "factory": "FAC01"}]

    async def _nap(fac):
        return list(_DM)

    async def _quyen(fac_api):
        return []

    def _tim_factory(result):
        def _tim(text, fac, dm, nha_may_co_quyen=None):
            return dict(result)
        return _tim

    _orig_nap, _orig_tim, _orig_quyen = _tt.nap_danh_muc_may, _tt.tim_may, _tt.nha_may_co_quyen
    _tt.nap_danh_muc_may = _nap
    _tt.nha_may_co_quyen = _quyen
    try:
        _tt.tim_may = _tim_factory({"chon": None, "mo_ho": [], "nhieu": [], "khong_thay": False, "goi_y_nha_may": []})
        try:
            asyncio.run(_dss.giai_may("bao nhieu serial hom nay", "FAC01"))
            check("giai_may no machine -> HoiLai hoi_may", False, "no exception")
        except _dss.HoiLai as e:
            check("giai_may no machine -> HoiLai hoi_may", e.ly_do == "hoi_may" and ktl.cau(e.ma, "vi") and ktl.cau(e.ma, "en") and ktl.cau(e.ma, "ko"), (e.ly_do, e.ma))
        except Exception as e:  # noqa: BLE001
            check("giai_may no machine -> HoiLai hoi_may", False, type(e).__name__)
        _tt.tim_may = _tim_factory({"chon": None, "mo_ho": [], "nhieu": [], "khong_thay": True, "goi_y_nha_may": []})
        try:
            asyncio.run(_dss.giai_may("may XYZ999 hom nay bao nhieu serial", "FAC01"))
            check("giai_may named not found -> KhongThay", False, "no exception")
        except _dss.KhongThay as e:
            check("giai_may named not found -> KhongThay", e.ly_do == "khong_thay_may", e.ly_do)
        except Exception as e:  # noqa: BLE001
            check("giai_may named not found -> KhongThay", False, type(e).__name__)
        _tt.tim_may = _tim_factory({"chon": None, "mo_ho": [{"ma": "M1", "ten": "May 1"}, {"ma": "M2", "ten": "May 2"}], "nhieu": [], "khong_thay": False, "goi_y_nha_may": []})
        try:
            asyncio.run(_dss.giai_may("may airleak hom nay bao nhieu serial", "FAC01"))
            check("giai_may ambiguous -> HoiLai nhieu_may", False, "no exception")
        except _dss.HoiLai as e:
            check("giai_may ambiguous -> HoiLai nhieu_may", e.ly_do == "nhieu_may", e.ly_do)
        except Exception as e:  # noqa: BLE001
            check("giai_may ambiguous -> HoiLai nhieu_may", False, type(e).__name__)
    finally:
        _tt.nap_danh_muc_may, _tt.tim_may, _tt.nha_may_co_quyen = _orig_nap, _orig_tim, _orig_quyen

# --- wiring: select() calls _align after _validate, before _rule_tool_params ---
_src = open(os.path.join(BACKEND, "app", "planner", "tool_selector.py"), encoding="utf-8").read()
_i_val = _src.find("_validate(_factory_from_frame")
_i_align = _src.find("plan = _align_tool_with_frame_metrics(plan", _i_val)
_i_rule = _src.find("rule_plan = _rule_tool_params(plan", _i_align)
check("select wiring validate < align < rule", 0 <= _i_val < _i_align < _i_rule, (_i_val, _i_align, _i_rule))

# --- prompt: same 1b3 C2 shape, total size after the two desc changes ---
try:
    from app.ai import groq_keys  # noqa: E402
    from app.planner import time_understanding as _tu  # noqa: E402
    _CALLS = []

    async def _fake_chat(payload, timeout=None):
        _CALLS.append(payload)
        return {"choices": [{"message": {"content": json.dumps({"kind": "data", "tool": "san_luong", "args": {"factory": "FAC01"}, "khung": {"thoi_gian": {"kieu": "ky_lich", "don_vi": "ngay", "vi_tri": "truoc", "nguyen_van": "hom qua"}}})}, "finish_reason": "stop"}]}

    async def _fake_time(text, locale="vi"):
        return {"kieu": "khong_co"}

    _orig_chat, _orig_keys, _orig_time = groq_keys.chat_async, groq_keys.has_keys, _tu.understand_time
    groq_keys.chat_async, groq_keys.has_keys, _tu.understand_time = _fake_chat, lambda: True, _fake_time
    _turns = [{"question": "san luong TMS hom qua", "answer": {"query_type": "report", "entity": "production", "execution_plan": {"entity": "production", "filters": {"factoryCode": "FAC01", "from": "2026-11-02", "to": "2026-11-02"}}, "result_rows": 4}}, {"question": "xin chao", "answer": {"query_type": None, "entity": None, "execution_plan": None, "result_rows": None}}, {"question": "theo tung line", "answer": {"query_type": "report", "entity": "production", "execution_plan": {"entity": "production", "group_by": ["line"], "filters": {"factoryCode": "FAC01", "from": "2026-11-02", "to": "2026-11-02"}}, "result_rows": 12}}, {"question": "con defect thi sao", "answer": {"query_type": "report", "entity": "defect", "execution_plan": {"turn_record": {"question_type": "data", "tool": "loi", "entity": "defect", "factory": "FAC01", "period": {"kind": "ky_lich", "from": "2026-11-02", "to": "2026-11-02"}, "rows": 7}}, "result_rows": 7}}]
    asyncio.run(ts.select("san luong hom qua", {"factory_code": "FAC01", "history": _turns}, "vi"))
    groq_keys.chat_async, groq_keys.has_keys, _tu.understand_time = _orig_chat, _orig_keys, _orig_time
    _size = len(_CALLS[0]["messages"][0]["content"]) + len(_CALLS[0]["messages"][1]["content"]) if _CALLS else -1
    print("PROMPT chars=%d" % _size)
    # (b) KHOAN-DON-DO-V3, GS E60: bo ca ghim co prompt nay — bo do prompt LEGACY
    # (ts.select khong dat PROMPT_BUILD), duong legacy se xoa; khong ghim co legacy nua.
except Exception as e:  # noqa: BLE001
    print("PROMPT do loi (bo qua, ca ghim co da bo theo GS E60): %r" % (e,))

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)

