# -*- coding: utf-8 -*-
"""E622 part A (GS E609): the scan_count branch of app.py applies the
follow-up dims merge before the service runs.

Every case calls the real app helper used by the branch
(app._scan_count_follow_up_group_by) with a hand-written plan frame
and a hand-written saved context; no real chat sentence is used.
The helper returns the merged group_by for a follow-up frame stating
dims_mode 'add', and None for every other turn (None = the branch
leaves the plan args exactly as today, so replace / missing mode /
first turn keep the ticket dimensions verbatim).

Dimension names come from the brief's shape: the screen table is
grouped by [line]; the follow-up ticket asks for one more dimension.
'hour' is not a dimension of the tools.yaml / ontology vocabulary on
this root, so it is the invalid-dimension case (dropped in 'add').

Run: python tests/test_e622_scan_count_dims.py (from Backend).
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


def plan(locale, follow_up, mode, ticket_dims):
    frame = {"loai_cau": "du_lieu", "locale": locale}
    if follow_up:
        frame["tham_chieu_cau_truoc"] = True
    if mode is not None:
        frame["dims_mode"] = mode
    return {"kind": "data", "tool": "scan_count", "entity": "scan_count",
            "args": {"group_by": list(ticket_dims)}, "khung": frame}


CASES = [
    # name, locale, follow_up, mode, ticket_dims, screen_dims, want
    ("add-vi", "vi", True, "add", ["shift"], ["line"], ["line", "shift"]),
    ("add-en", "en", True, "add", ["model"], ["line"], ["line", "model"]),
    ("add-ko", "ko", True, "add", ["symptom"], ["shift"], ["shift", "symptom"]),
    ("add-screen-full", "vi", True, "add", ["shift"], ["line", "model"], ["line", "model"]),
    ("add-invalid-screen-dim", "en", True, "add", ["shift"], ["line", "no_such_dim"], ["line", "shift"]),
    ("add-invalid-ticket-dim", "ko", True, "add", ["hour"], ["line"], ["line"]),
    ("add-no-screen", "vi", True, "add", ["shift"], [], ["shift"]),
    ("replace-vi", "vi", True, "replace", ["shift"], ["line"], None),
    ("replace-en", "en", True, "replace", ["model"], ["line"], None),
    ("replace-ko", "ko", True, "replace", ["symptom"], ["shift"], None),
    ("missing-mode-vi", "vi", True, None, ["shift"], ["line"], None),
    ("empty-mode-en", "en", True, "", ["shift"], ["line"], None),
    ("first-turn-add-vi", "vi", False, "add", ["shift"], ["line"], None),
    ("first-turn-add-ko", "ko", False, "add", ["symptom"], ["shift"], None),
]
for name, locale, follow_up, mode, ticket_dims, screen_dims, want in CASES:
    got = appmod._scan_count_follow_up_group_by(plan(locale, follow_up, mode, ticket_dims),
                                                {"last_group_by": list(screen_dims)})
    check(name, got, want)

# No frame at all -> None (the branch keeps today's behaviour).
check("no-frame", appmod._scan_count_follow_up_group_by(
    {"kind": "data", "tool": "scan_count", "args": {"group_by": ["shift"]}},
    {"last_group_by": ["line"]}), None)
# Ticket dims carried on the frame args are honoured the same way.
_frame_args_plan = plan("vi", True, "add", [])
_frame_args_plan["args"] = {}
_frame_args_plan["khung"]["args"] = {"group_by": ["shift"]}
check("add-frame-args", appmod._scan_count_follow_up_group_by(
    _frame_args_plan, {"last_group_by": ["line"]}), ["line", "shift"])

# --- wiring + source guards -------------------------------------------
with open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8") as fh:
    _src = fh.read()
check("src-branch-calls-helper",
      "_gb_sc = _scan_count_follow_up_group_by(tool_plan, saved_ctx)" in _src, True)
check("src-helper-before-service",
      _src.index("_scan_count_follow_up_group_by(tool_plan, saved_ctx)")
      < _src.index("_kq_sc = await _scs.chay"), True)
_seg = _src[_src.index("def _scan_count_follow_up_group_by"):
            _src.index("def _restore_pending_serial_objects")]
check("src-no-regex", "import re" not in _seg and "re." not in _seg, True)
check("src-no-question-text", "user_input" not in _seg and '"text"' not in _seg, True)
check("src-allowed-from-registry", "_ts_sc.tools()" in _seg, True)
check("src-gate-follow-up-add",
      'frame.get("tham_chieu_cau_truoc") is not True' in _seg
      and 'read_dims_mode(frame) != "add"' in _seg, True)

if FAILS:
    print("HONG — %d loi / %d ca" % (len(FAILS), TOTAL[0]))
    for fail in FAILS:
        print("  SAI: " + fail)
else:
    print("DAT — 0 loi / %d ca" % TOTAL[0])
