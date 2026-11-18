# -*- coding: utf-8 -*-
"""E622 part B (GS E608): the dem_serial branch of app.py restores the
asked turn's objects through serial_pending_objects.

Every case calls the real app helper used by the branch
(app._restore_pending_serial_objects) with a hand-written previous
turn record and a hand-written this-turn frame; no real chat sentence
is used. The branch itself only runs the helper when this turn's
frame carries no doi_tuong of its own and the history read succeeded
(that part is unchanged from E201-1 and is guarded by source checks
below).

Shapes: 'may' answered keeps the E201-1 behaviour; 'khung_gio'
answered with a frame thoi_gian and 'factory' answered with a frame
nha_may_nguyen_van are the new behaviour; a frame naming its own
object, another tool, or no answered slot restores nothing.

Run: python tests/test_e622_serial_pending_wiring.py (from Backend).
Last line "DAT - 0 loi / N ca".
"""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import json  # noqa: E402

ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-e622", "RATE_LIMIT": "100000",
       "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
       "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
       "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "EXTERNAL_API_TOKEN": "tok-e622", "DATABASE_ENABLED": "false",
       "DATABASE_URL": "postgresql://e622:x@127.0.0.1:1/khong_co"}
os.environ.update(ENV)

# groq_keys.py holds live keys and is absent from this tree; only when
# the real module cannot be imported, register a minimal stub in
# sys.modules so the app module can load. The stub never calls an LLM.
import importlib as _il  # noqa: E402
import types as _types  # noqa: E402

try:
    _il.import_module("app.ai.groq_keys")
except ImportError:
    _stub = _types.ModuleType("app.ai.groq_keys")
    _stub.GROQ_URL = "http://khong-duoc-dung:1"
    _stub.has_keys = lambda: False

    async def _stub_chat_async(payload, timeout=None):
        raise RuntimeError("e622: real Groq must not be called")

    def _stub_chat_sync(payload, timeout=None):
        raise RuntimeError("e622: real Groq must not be called")

    _stub.chat_async = _stub_chat_async
    _stub.chat_sync = _stub_chat_sync
    _stub.soonest_wait = lambda: 0.0
    _stub.status = lambda: {}
    _stub.keys_overview = lambda: []
    sys.modules["app.ai.groq_keys"] = _stub

from app import app as appmod  # noqa: E402

FAILS = []
TOTAL = [0]


def check(name, got, want):
    TOTAL[0] += 1
    if got != want:
        FAILS.append("%s: got %r want %r" % (name, got, want))


MACHINE = {"loai": "may", "nguyen_van": "MAY-B"}
STATION = {"loai": "tram", "nguyen_van": "TRAM-A"}
WINDOW = {"kieu": "ky_lich", "from": "2026-11-18", "to": "2026-11-18"}
PLAN = {"kind": "data", "tool": "dem_serial"}


def rec(missing, objects, qtype="ask_back", tool="dem_serial"):
    out = {"question_type": qtype, "tool": tool, "asked_back_missing": list(missing)}
    if objects is not None:
        out["doi_tuong"] = objects
    return out


def run(record, frame, plan=None):
    frame = dict(frame)
    done = appmod._restore_pending_serial_objects(record, plan or PLAN, frame)
    return done, frame.get("doi_tuong")

CASES = [
    # name, record, frame, want_done, want_objects
    ("may-vi", rec(["may"], [MACHINE]), {}, True, [MACHINE]),
    ("may-en", rec(["may"], [MACHINE]), {"thoi_gian": WINDOW}, True, [MACHINE]),
    ("khung_gio-vi", rec(["khung_gio"], [STATION]), {"thoi_gian": WINDOW}, True, [STATION]),
    ("khung_gio-en", rec(["khung_gio"], [STATION]), {"thoi_gian": WINDOW}, True, [STATION]),
    ("khung_gio-ko", rec(["khung_gio"], [STATION]), {"thoi_gian": WINDOW}, True, [STATION]),
    ("factory-vi", rec(["factory"], [STATION]), {"nha_may_nguyen_van": "TMS"}, True, [STATION]),
    ("factory-en", rec(["factory"], [STATION]), {"nha_may_nguyen_van": "TMS"}, True, [STATION]),
    ("factory-ko", rec(["factory"], [STATION]), {"nha_may_nguyen_van": "TMS"}, True, [STATION]),
    ("multi-slot-one-answered", rec(["khung_gio", "factory"], [STATION]), {"thoi_gian": WINDOW}, True, [STATION]),
    ("own-object-not-overwritten", rec(["khung_gio"], [STATION]),
     {"thoi_gian": WINDOW, "doi_tuong": [MACHINE]}, False, [MACHINE]),
    ("other-tool-plan", rec(["khung_gio"], [STATION]), {"thoi_gian": WINDOW}, False, None),
    ("no-slot-khung_gio", rec(["khung_gio"], [STATION]), {}, False, None),
    ("no-slot-factory-only", rec(["khung_gio"], [STATION]), {"nha_may_nguyen_van": "TMS"}, False, None),
    ("no-slot-window-only", rec(["factory"], [STATION]), {"thoi_gian": WINDOW}, False, None),
    ("not-ask-back", rec(["may"], [MACHINE], qtype="data"), {}, False, None),
    ("record-tool-differs", rec(["may"], [MACHINE], tool="truy_vet"), {}, False, None),
    ("missing-empty", rec([], [STATION]), {"thoi_gian": WINDOW}, False, None),
    ("record-no-objects", rec(["khung_gio"], None), {"thoi_gian": WINDOW}, False, None),
]
for name, record, frame, want_done, want_objects in CASES:
    plan = {"kind": "data", "tool": "truy_vet"} if name == "other-tool-plan" else None
    done, objects = run(record, frame, plan)
    check(name + "-done", done, want_done)
    check(name + "-objects", objects, want_objects)

# The restored objects are copies: editing them leaves the record intact.
_rec = rec(["khung_gio"], [dict(STATION)])
_done, _objects = run(_rec, {"thoi_gian": WINDOW})
_objects[0]["loai"] = "doi"
check("restored-are-copies", _rec["doi_tuong"][0]["loai"], "tram")

# --- wiring + source guards -------------------------------------------
with open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8") as fh:
    _src = fh.read()
check("src-branch-calls-helper",
      "_restore_pending_serial_objects(_rec_ds, tool_plan, _kh_ds0)" in _src, True)
check("src-hand-condition-gone", '"may" in [str(_m)' not in _src, True)
check("src-frame-gate-kept",
      'not (_kh_ds0.get("doi_tuong") or [])' in _src, True)
check("src-history-read-kept", "_tr_ds.record_of(_hist_ds[-1])" in _src, True)
_seg = _src[_src.index("def _restore_pending_serial_objects"):
            _src.index("async def _nha_may_co_quyen")]
check("src-uses-adapter", "from app.adapters.serial_pending_objects import pending_objects" in _seg, True)
check("src-no-regex", "import re" not in _seg and "re." not in _seg, True)
check("src-no-question-text", "user_input" not in _seg and '"text"' not in _seg, True)

if FAILS:
    print("HONG — %d loi / %d ca" % (len(FAILS), TOTAL[0]))
    for fail in FAILS:
        print("  SAI: " + fail)
else:
    print("DAT — 0 loi / %d ca" % TOTAL[0])

