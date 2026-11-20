# -*- coding: utf-8 -*-
"""KHOAN-E796-M2-CONTRACT-SL-TRAM-V1: station/machine output routing (GS E796).

The 'output of one station or machine' question is answered by scan_count
(two sources + gap), not by dem_serial (one source: serials recorded) and
not by san_luong (no station dimension). Checks use key phrases from the
real built prompt (prompt_build), never a whole verbatim sentence.

Sizes (measured, not assumed): base total 23971 -> step 0 23960 (R3.7
restore +22, trims -11) -> contracts -2 (san_luong -15, scan_count +9,
dem_serial +4) -> total 23958; tool_contracts 10027 -> 10025; round
delta -13, cap 24100 kept. No Groq / MES / DB.
Run: python tests/test_e796_contract_sl_tram.py (from the Backend directory).
"""
import hashlib
import os
import re
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)

from app.planner import prompt_build as pb  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0
cases = 0


def check(name, cond, got=None):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def _sentences(name):
    c = str((ts.tool_by_name(name) or {}).get("contract") or "")
    return [s.strip().lower() for s in re.split(r"(?<=[.!?])\s+", c.strip()) if s.strip()]


PROMPT = pb.build_system_prompt()
STATS = pb.section_stats()

_sl = _sentences("san_luong")
check("san_luong contract has 4 sentences", len(_sl) == 4, len(_sl))
check("san_luong do-not-use excludes station/process output (no station dimension)",
      "output at a station or process" in _sl[2] and "no station dimension" in _sl[2], _sl[2][:90])
check("san_luong do-not-use points station output to scan_count",
      "scan_count reports output at a station instead" in _sl[2], _sl[2][:90])
check("san_luong no longer points station output to dem_serial",
      "dem_serial" not in " ".join(_sl), _sl[2][:90])
check("san_luong use-when keeps only + day or period plan",
      "only how the production plan of a day or a period stands" in _sl[1], _sl[1][:90])

_sc = _sentences("scan_count")
check("scan_count contract has 3 sentences", len(_sc) == 3, len(_sc))
check("scan_count first sentence allows produced/output at a named station or machine",
      "produced or output" in _sc[0] and "station or machine" in _sc[0], _sc[0][:90])
check("scan_count first sentence keeps the two sources and the gap",
      "station scans and raw device data" in _sc[0] and "how far apart they are" in _sc[0], _sc[0][:90])
check("scan_count contract names its boundaries, never tra_kho",
      "dem_serial" in " ".join(_sc) and "san_luong" in " ".join(_sc) and "tra_kho" not in " ".join(_sc))
check("scan_count do-not-use still bans serials and shift scans, scopes production quantity to factory-wide",
      "serials" in _sc[2] and "scans by shift" in _sc[2] and "factory-wide production quantity" in _sc[2], _sc[2][:90])

_dm = _sentences("dem_serial")
check("dem_serial contract has 4 sentences", len(_dm) == 4, len(_dm))
check("dem_serial use-when covers one machine or station in a time window",
      "one machine or station" in _dm[1] and "time window" in _dm[1], _dm[1][:90])
check("dem_serial do-not-use refuses output at a station",
      "output at a station" in _dm[2] and "scan_count" in _dm[2], _dm[2][:90])
check("dem_serial contract has no two-source wording",
      "two sources" not in " ".join(_dm) and "how far apart" not in " ".join(_dm))

check("real prompt carries the new station-output routing",
      "scan_count reports output at a station instead" in PROMPT
      and "produced or output" in PROMPT and "output at a station" in PROMPT)
check("tool_contracts 10025 = 10027 - 2", STATS["tool_contracts"]["chars"] == 10025, STATS["tool_contracts"])
check("total 23958 = 23971 - 13 (step 0 -11, contracts -2)", len(PROMPT) == 23958, len(PROMPT))
check("total <= 24100 cap", 0 < len(PROMPT) <= 24100, len(PROMPT))
check("no section is over budget", not any(s["over_budget"] for s in STATS.values()), STATS)
print("prompt sha256: %s" % hashlib.sha256(PROMPT.encode("utf-8")).hexdigest())

print(("DAT - 0 loi / %d ca" % cases) if not fails else ("HONG - %d loi / %d ca" % (fails, cases)))
sys.exit(1 if fails else 0)
