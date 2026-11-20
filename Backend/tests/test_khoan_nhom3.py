# -*- coding: utf-8 -*-
"""KHOAN-NHOM-0811 group 3 (V13, GS E87): output at a station is routed by
the TOOL CONTRACTS, not by a code gate.

Business rule, stated in words (org chart: line -> station -> machine):
the production aggregate has no station dimension, so output at a station
or a process, or split by station, is counted by serial scans. The LLM
learns this from the contracts in tools.yaml: san_luong says it has no
station dimension and points station/process output to dem_serial, and
dem_serial says it counts serials for one machine or station in a time
window (reworded KHOAN-SCAN-COUNT-CONG-CU-LLM-V2 V2 trim).
reconcile_with_text must NOT re-route the plan itself (1B.5: nothing there
overrides the LLM's tool choice) — the V11/V12 gate is gone.

All fixtures are hand-written for this test (invented station name, own
wordings). No sentence or figure comes from the real chat fixture.
Run: python tests/test_khoan_nhom3.py (from Backend).
Last line "DAT — 0 loi / N ca".
"""
import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import tool_selector as ts  # noqa: E402

ERRORS = []
COUNT = [0]


def check(name, ok, detail=""):
    COUNT[0] += 1
    if not ok:
        ERRORS.append(name)
        print("SAI %s %s" % (name, detail))


_NO_TG = {"kieu": "khong_co"}


def _plan(tool, chi=None, objs=None, dims=None):
    return {"kind": "data", "tool": tool,
            "entity": "production" if tool == "san_luong" else "serial_count",
            "args": {"factory": "TMS", "group_by": ["line"]},
            "khung": {"thoi_gian": _NO_TG, "chi_so": chi or [], "doi_tuong": objs or [],
                      "chia_theo": dims or []}}


_ST = [{"nguyen_van": "tram Han Day", "loai": "tram"}]

# --- no code gate: every shape the old gate re-routed keeps the LLM's tool
for _name, _plan_args, _text in [
    ("named station", dict(chi=["actual_production_qty"], objs=_ST), "san luong tram Han Day hom nay bao nhieu"),
    ("per-station text", dict(chi=["actual_production_qty"]), "hom nay cho xem san luong tung tram cua tung line"),
    ("per-station dims", dict(chi=["actual_production_qty"], dims=["line", "tram"]), "san luong hom nay theo line va tram"),
    ("english per station", dict(chi=["actual_production_qty"]), "today output per station please"),
    ("named process", dict(chi=["so_serial"], objs=[{"nguyen_van": "cong doan Han Day", "loai": "cong_doan"}]), "so serial cong doan Han Day hom nay"),
    ("split with plan companion", dict(chi=["actual_production_qty", "plan_qty"], dims=["line", "process"]), "sang nay san luong tung tram ra sao"),
    ("split with yield ratio", dict(chi=["actual_production_qty", "yield_rate"]), "sang nay san luong tung tram ra sao"),
]:
    _out = ts.reconcile_with_text(_plan("san_luong", **_plan_args), _text, {})
    check("no gate: %s keeps san_luong" % _name, _out.get("tool") == "san_luong", _out.get("tool"))
    check("no gate: %s keeps production entity" % _name, _out.get("entity") == "production", _out.get("entity"))
_out = ts.reconcile_with_text(_plan("san_luong", chi=["actual_production_qty"], objs=_ST),
                               "san luong tram Han Day hom nay bao nhieu", {})
check("no gate: production group_by preserved", _out.get("args", {}).get("group_by") == ["line"], _out.get("args"))
_out = ts.reconcile_with_text(_plan("dem_serial", chi=["so_serial"], objs=_ST),
                              "so serial tram Han Day hom nay", {})
check("no gate: dem_serial plan stays dem_serial", _out.get("tool") == "dem_serial", _out.get("tool"))
check("station split regex is gone", not hasattr(ts, "_STATION_SPLIT_RE"))
check("1B.5 sentence restored in reconcile docstring",
      "nothing here overrides the LLM's tool" in (ts.reconcile_with_text.__doc__ or ""))

# --- the contracts carry the rule instead
def _sentences(name):
    c = str((ts.tool_by_name(name) or {}).get("contract") or "")
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", c.strip()) if s.strip()]

_sl = _sentences("san_luong")
check("san_luong contract has 4 sentences", len(_sl) == 4, len(_sl))
_third = _sl[2].lower() if len(_sl) >= 3 else ""
check("san_luong do-not-use covers station or process output",
      "output at a station or process" in _third, _third[:90])
check("san_luong do-not-use names scan_count and the missing station dimension",
      "scan_count" in _third and "no station dimension" in _third, _third[:90])
# V14 (GS E88): the missing dimension is san_luong's own; dem_serial counts serials
# for one machine or station in a time window; scan_count reports how far apart its
# two sources are (KHOAN-SCAN-COUNT-CONG-CU-LLM-V2 V2 trim).
# KHOAN-E796 (GS E796): station output now points to scan_count, not dem_serial.
check("E796 san_luong do-not-use blames san_luong, scan_count reports station output",
      "because san_luong has no station dimension" in _third
      and "scan_count reports output at a station instead" in _third, _third[:90])
_second = _sl[1].lower() if len(_sl) >= 2 else ""
check("V14 san_luong use-when keeps only + day or period plan",
      "only how the production plan of a day or a period stands" in _second, _second[:90])
check("san_luong group_by has no station dimension",
      not ({"tram", "station"} & {str(x).lower() for x in ((ts.tool_by_name("san_luong") or {}).get("group_by") or [])}))
_dem = _sentences("dem_serial")
check("dem_serial contract has 4 sentences", len(_dem) == 4, len(_dem))
_second = _dem[1].lower() if len(_dem) >= 2 else ""
check("dem_serial use-when covers one machine or station", "one machine or station" in _second, _second[:90])
check("dem_serial use-when covers a time window", "time window" in _second, _second[:90])
check("dem_serial still names a station",
      "station" in str((ts.tool_by_name("dem_serial") or {}).get("contract") or ""))
_sc = _sentences("scan_count")
check("V14 scan_count reports how far apart its two sources are",
      "and reports how far apart they are" in (_sc[0].lower() if _sc else ""), (_sc[0][:90] if _sc else ""))
check("V14 parser principle restored in _rule_tool_params docstring",
      "A parser that finds nothing keeps the LLM tool and asks for the missing code instead of switching tools." in (ts._rule_tool_params.__doc__ or ""))
check("dem_serial metrics carry the production quantity",
      "actual_production_qty" in [str(x) for x in ((ts.tool_by_name("dem_serial") or {}).get("metrics") or [])])

n, fails = COUNT[0], len(ERRORS)
print(("DAT — 0 loi / %d ca" % n) if not fails else ("HONG — %d loi / %d ca" % (fails, n)))
sys.exit(1 if fails else 0)
