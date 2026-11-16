# -*- coding: utf-8 -*-
"""Raw user questions must never reach logs from Backend/app/app.py.

app.py logs a user question (or a Rewriter variant of it) at the sites
listed in the round brief: the Rewriter helpers, [ChoBoSung], [HoiLai],
[Rerun], [GopY], [NgoaiPhamVi], [G3] (ask-again sentence), [Intent]
(raw_query) and [MultiMetric] (verbatim unrecognised names). Every one
of those now logs safe_log_text(...) instead: "len=<n> sha256=<8 hex>"
-- length plus a short hash, no character of the question.

Driven paths assert two things: the safe form of the driven text IS in
the captured logs (the path really fired), and no 4-or-more-character
substring of the driven text survives anywhere in the captured logs.
The static scan at the end parses app.py and fails on any logger call
that passes a raw question variable (the item-1 list) outside
safe_log_text(...); restoring one raw log site turns this test red.
Endpoint lines ([HoiLai]/[Rerun]/[ChoBoSung] inside _analyze_impl)
cannot be driven without a full request, so they are covered by that
scan, the same split the V1 test uses for app.py.

Run: python tests/test_log_question_app.py (from the Backend directory).
On the cut package (app/ai/groq_keys.py absent) run it through the stub:
python3 /tmp/run_stub_groq.py tests/test_log_question_app.py
"""
import ast
import hashlib
import io
import json
import logging
import os
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(TESTS_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

API_KEY = "khoa-thu-log-app"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "PORT": "8000",
    "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DW_READ_ENABLED": "false", "DATABASE_ENABLED": "false",
    "TRA_KHO_CHAT": "",
}
os.environ.update(ENV)

fails = 0
cases = 0


def check(name, cond, extra=""):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)
    else:
        print("DUNG", name)


from app import app as ap  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402

SAFE_RE = re.compile(r"len=\d+ sha256=[0-9a-f]{8}")
LOGGER = logging.getLogger("app.app")


class _Cap(logging.Handler):
    def __init__(self):
        super().__init__()
        self.texts = []

    def emit(self, record):
        self.texts.append(record.getMessage())


def _grams(text, n=4):
    return {text[i:i + n] for i in range(len(text) - n + 1)}


def _leaks(question, logged, allowed=frozenset()):
    clean = SAFE_RE.sub("", logged)
    return any(g in clean and g not in allowed for g in _grams(question))


def _capture():
    cap = _Cap()
    LOGGER.setLevel(logging.DEBUG)
    LOGGER.addHandler(cap)
    return cap


def _release(cap):
    LOGGER.removeHandler(cap)


def _logged(cap):
    return "\n".join(cap.texts)


# ---------------------------------------------------------------- safe form
_Q = "So lieu may TMS-999-0001 thang 9 cua Nguyen Van An"
check("safe form is len plus 8-hex hash",
      te.safe_log_text(_Q) == "len=%d sha256=%s" % (len(_Q), hashlib.sha256(_Q.encode("utf-8")).hexdigest()[:8]))
check("safe form leaks no 4-gram of the question",
      not _leaks(_Q, te.safe_log_text(_Q)))

# ------------------------------------------------- _keep_user_time: 3420
_TMPL_TIME = _grams("bo cum thoi gian tu bia")
for _name, _orig, _rw in (
    ("vi", "san luong may TMS-999-0001 cua Nguyen Van An",
     "san luong may TMS-999-0001 thang 9 cua Nguyen Van An"),
    ("en", "output of machine TMS-999-0001 for Nguyen Van An",
     "output of machine TMS-999-0001 last week for Nguyen Van An"),
    ("ko", "Nguyen Van An TMS-999-0001", "Nguyen Van An TMS-999-0001 \uc9c0\ub09c\uc8fc"),
):
    cap = _capture()
    try:
        out = ap._keep_user_time(_orig, _rw)
    finally:
        _release(cap)
    check("keep_user_time %s strips the invented period" % _name,
          out == _orig, out)
    check("keep_user_time %s logs the safe form of the rewrite" % _name,
          te.safe_log_text(_rw) in _logged(cap), _logged(cap))
    check("keep_user_time %s leaks no 4-gram of the rewrite" % _name,
          not _leaks(_rw, _logged(cap), allowed=_TMPL_TIME), _logged(cap))

# ------------------------------------------------ _keep_user_dates: 3454
_ORIG_D = "san luong ngay 15/09/2026 may TMS-999-0001 cua Nguyen Van An"
_RW_D = "san luong thang 9/2026 may TMS-999-0001 cua Nguyen Van An"
cap = _capture()
try:
    out = ap._keep_user_dates(_ORIG_D, _RW_D)
finally:
    _release(cap)
check("keep_user_dates restores the user day",
      "ngay 15/09/2026" in out, out)
check("keep_user_dates logs the safe forms of rewrite and fix",
      te.safe_log_text(_RW_D) in _logged(cap) and te.safe_log_text(out) in _logged(cap), _logged(cap))
check("keep_user_dates leaks no 4-gram of the rewrite",
      not _leaks(_RW_D, _logged(cap), allowed=_grams("giu moc ngay cua nguoi dung")), _logged(cap))

# ----------------------------------------------- _keep_user_period: 3490
_ORIG_P = "san luong tuan truoc may TMS-999-0001 cua Nguyen Van An"
_RW_P = "san luong tu ngay 3/11 den ngay 9/11 may TMS-999-0001 cua Nguyen Van An"
cap = _capture()
try:
    out = ap._keep_user_period(_ORIG_P, _RW_P)
finally:
    _release(cap)
check("keep_user_period restores the relative period",
      out.endswith("tuan truoc"), out)
check("keep_user_period logs the safe forms of phrase, rewrite and fix",
      te.safe_log_text("tuan truoc") in _logged(cap) and te.safe_log_text(_RW_P) in _logged(cap)
      and te.safe_log_text(out) in _logged(cap), _logged(cap))
check("keep_user_period leaks no 4-gram of the rewrite",
      not _leaks(_RW_P, _logged(cap), allowed=_grams("doi ky thanh moc khac da khoi phuc")), _logged(cap))

# ---------------------------------------- _keep_user_central_time: 3612
_ORIG_C = "san luong tu dau nam may TMS-999-0001"
_RW_C = "san luong tu thang 1 den thang 10/2026 may TMS-999-0001"
_TMPL_C = _grams("ky theo hom nay bi doi da tra nguyen van sua khong duoc dung cau goc")
cap = _capture()
try:
    out = ap._keep_user_central_time(_ORIG_C, _RW_C)
finally:
    _release(cap)
check("keep_user_central_time restores the year-to-date period",
      "tu dau nam" in out and out != _RW_C, out)
check("keep_user_central_time logs the safe forms of phrase, rewrite and fix",
      te.safe_log_text("tu dau nam") in _logged(cap) and te.safe_log_text(_RW_C) in _logged(cap)
      and te.safe_log_text(out) in _logged(cap), _logged(cap))
check("keep_user_central_time leaks no 4-gram of the rewrite",
      not _leaks(_RW_C, _logged(cap), allowed=_TMPL_C), _logged(cap))

# ---------------------------------------- _keep_user_central_time: 3609
# The fix cannot be recovered only when the repaired sentence still does
# not match the period, so force that branch by controlling the matcher:
# original matches, rewrite does not, repaired sentence does not either.
_calls = iter([True, False, False])
_orig_khop = ap._khop_ky
ap._khop_ky = lambda *a, **k: next(_calls)
cap = _capture()
try:
    out = ap._keep_user_central_time(_ORIG_C, _RW_C)
finally:
    _release(cap)
    ap._khop_ky = _orig_khop
check("keep_user_central_time falls back to the original question",
      out == _ORIG_C, out)
check("keep_user_central_time unrecoverable branch logs safe forms",
      te.safe_log_text("tu dau nam") in _logged(cap) and te.safe_log_text(_RW_C) in _logged(cap), _logged(cap))
check("keep_user_central_time unrecoverable branch leaks nothing",
      not _leaks(_RW_C, _logged(cap), allowed=_TMPL_C), _logged(cap))


# ---------------------------------------------------------------- static scan
_RAW = {"user_input", "effective_input", "rewritten", "cleaned", "fixed",
        "phrase", "cum", "_ghep_cho", "_rerun_question", "_ten", "_g3_hoi",
        "rewrite_meta", "intent"}
_LOGGER_LEVELS = {"info", "debug", "warning", "error", "exception", "critical"}
_SAFE_LABEL_KEYS = {"intent", "source"}


def _is_safe_call(node):
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name):
        return func.id == "safe_log_text"
    return isinstance(func, ast.Attribute) and func.attr == "safe_log_text"


def _raw_in(node):
    """A raw question value inside `node`, outside safe_log_text(...)."""
    if _is_safe_call(node):
        return False
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "isinstance":
        return False
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get" and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "intent" and node.args
            and isinstance(node.args[0], ast.Constant)
            and node.args[0].value in _SAFE_LABEL_KEYS):
        return False
    if isinstance(node, ast.Name):
        return node.id in _RAW
    return any(_raw_in(c) for c in ast.iter_child_nodes(node))


def _scan_app_py():
    path = os.path.join(BACKEND_DIR, "app", "app.py")
    src = open(path, encoding="utf-8").read()
    tree = ast.parse(src)
    hits = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not isinstance(func, ast.Attribute):
            continue
        if func.attr not in _LOGGER_LEVELS:
            continue
        if not isinstance(func.value, ast.Name) or func.value.id != "logger":
            continue
        for arg in list(node.args) + [kw.value for kw in node.keywords]:
            if _raw_in(arg):
                hits.append("app.py:%d raw user text in logger call" % node.lineno)
                break
    return hits, "from app.planner.time_expressions import safe_log_text" in src


_hits, _has_import = _scan_app_py()
check("app.py imports safe_log_text from time_expressions", _has_import)
check("static scan: no logger in app.py passes raw user text", not _hits, _hits[:10])

print("TONG: %d kiem, %d sai" % (cases, fails))
print("DAT — 0 loi / %d ca" % cases if fails == 0 else "HONG — %d loi / %d ca" % (fails, cases))
sys.exit(1 if fails else 0)
