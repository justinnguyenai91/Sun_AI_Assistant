# -*- coding: utf-8 -*-
"""Raw user questions must never reach logs: length + short hash only.

The shared helper is time_expressions.safe_log_text: it returns
"len=<n> sha256=<8 hex chars>" — enough to correlate two log lines for the
same question, with no character of the question in it. Every logger call
that used to receive a raw user question (or a verbatim time phrase cut
from it) now receives that safe form instead.

Each driven path asserts two things: the safe form for the driven text IS
in the captured logs (the path really fired — a silent test is a broken
test), and no 4-or-more-character substring of the driven text survives
anywhere in the captured logs (a 4-gram check covers every longer
substring too).

The static scan at the end parses every module under Backend/app (except
app.py, owned by another lane this round) and fails on any logger call that
passes a raw user question (user_input, or a bare text / phrase / t, or
period["text"]) outside safe_log_text(...).

The kiem_so section drives kiem_so.ban_ghi (the [KiemSo] log line): the
logged copy of the record must carry the safe form of the question while
the returned record keeps the raw question unchanged, and the static scan
additionally flags a logger call in kiem_so.py that dumps the returned
record itself (json.dumps(rec)) — the shape the raw question used to leak
through, which the bare-name scan above cannot see.

Run: python tests/test_safe_log_question.py (from the Backend directory).
On the cut package (app/ai/groq_keys.py absent) run it through the stub:
python3 /tmp/run_stub_groq.py tests/test_safe_log_question.py
"""
import asyncio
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
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false",
                   "DATABASE_ENABLED": "false", "TRA_KHO_CHAT": ""})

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


from app.ai import groq_keys as _gk  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.ai import kiem_so as ks  # noqa: E402

SAFE_RE = re.compile(r"len=\d+ sha256=[0-9a-f]{8}")
LOGGERS = [logging.getLogger("app.planner.tool_selector"),
           logging.getLogger("app.planner.time_expressions"),
           logging.getLogger("app.planner.ticket_adapter"),
           logging.getLogger("app.ai.kiem_so")]


class _Cap(logging.Handler):
    def __init__(self):
        super().__init__()
        self.texts = []

    def emit(self, record):
        self.texts.append(record.getMessage())


def _grams(text, n=4):
    return {text[i:i + n] for i in range(len(text) - n + 1)}


def _leaks(question, logged, allowed=frozenset()):
    """True when a >=4-char substring of the question survives in the logs.

    Safe-form tokens are stripped first (their hash hex could in theory
    share a 4-gram with the question by chance). `allowed` holds 4-grams
    that come from fixed template words / registry values, not user
    content (used only for _ep_doi_chieu, whose log line legitimately
    contains the fixed phrase "theo line": template word + dimension).
    """
    clean = SAFE_RE.sub("", logged)
    return any(g in clean and g not in allowed for g in _grams(question))


def _capture():
    cap = _Cap()
    for lg in LOGGERS:
        lg.setLevel(logging.DEBUG)
        lg.addHandler(cap)
    return cap


def _release(cap):
    for lg in LOGGERS:
        lg.removeHandler(cap)


def _logged(cap):
    return "\n".join(cap.texts)


# ---------------------------------------------------------------- safe form
_Q = "So lieu may TMS-999-0001 thang 9 cua Nguyen Van An"
check("safe form has length and 8-hex hash",
      te.safe_log_text(_Q) == "len=%d sha256=%s" % (len(_Q), hashlib.sha256(_Q.encode("utf-8")).hexdigest()[:8]))
check("safe form is stable for the same question",
      te.safe_log_text(_Q) == te.safe_log_text(_Q))
check("safe form differs for another question",
      te.safe_log_text(_Q) != te.safe_log_text("may TMS-999-0002 thang 10"))
check("safe form leaks no 4-gram of the question",
      not _leaks(_Q, te.safe_log_text(_Q)))
check("safe form of empty text is len=0 with the empty hash",
      te.safe_log_text("") == "len=0 sha256=e3b0c442" and te.safe_log_text(None) == "len=0 sha256=e3b0c442")

# ---------------------------------------------------------------- select: 3642 + 2330
_LLM = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}


async def _fake_chat(payload, timeout=None):
    return {"choices": [{"message": {"content": json.dumps(_LLM, ensure_ascii=False)},
                         "finish_reason": "stop"}]}


_orig_keys = (_gk.has_keys, _gk.chat_async)
_gk.has_keys = lambda: True
_gk.chat_async = _fake_chat
try:
    cap = _capture()
    try:
        plan = asyncio.run(ts.select(_Q, {"factory_code": "TMS"}, "vi"))
    finally:
        _release(cap)
finally:
    _gk.has_keys, _gk.chat_async = _orig_keys
check("select builds a data plan for the driven question",
      isinstance(plan, dict) and plan.get("kind") == "data", plan)
check("select log carries the safe form of the question",
      te.safe_log_text(_Q) in _logged(cap), _logged(cap))
check("select log carries the safe form of the period text",
      te.safe_log_text("thang 9") in _logged(cap), _logged(cap))
check("select logs leak no 4-gram of the question",
      not _leaks(_Q, _logged(cap)), _logged(cap))

# ---------------------------------------------------------------- _ep_doi_chieu: 3901
_Q2 = "theo line thi sao"
cap = _capture()
try:
    out = ts._ep_doi_chieu({"kind": "about_result"}, _Q2,
                           {"last_entity": "production", "last_group_by": []})
finally:
    _release(cap)
check("ep_doi_chieu reroutes to a data plan by line",
      isinstance(out, dict) and out.get("kind") == "data", out)
check("ep_doi_chieu log carries the safe form of the question",
      te.safe_log_text(_Q2) in _logged(cap), _logged(cap))
check("ep_doi_chieu log leaks no user-only 4-gram of the question",
      not _leaks(_Q2, _logged(cap), allowed=_grams("theo line")), _logged(cap))

# ---------------------------------------------------------------- log_if_unmatched: 1407
_Q3 = "Nguyen Van An hoi may TMS-999-0001 luc 25 gio ngay 32 thang 13"
cap = _capture()
try:
    te.log_if_unmatched(_Q3)
finally:
    _release(cap)
check("log_if_unmatched logs the safe form of the question",
      te.safe_log_text(_Q3) in _logged(cap), _logged(cap))
check("log_if_unmatched leaks no 4-gram of the question",
      not _leaks(_Q3, _logged(cap)), _logged(cap))

# ---------------------------------------------------------------- ticket_adapter: 194 / 258 / 298
_orig_hieu = te.hieu_thoi_gian


def _boom(text, today=None):
    raise RuntimeError("probe boom")


te.hieu_thoi_gian = _boom
try:
    cap = _capture()
    try:
        ta._parse_time_span("ngay 6 thang 10")
    finally:
        _release(cap)
    check("parse_time_span failure logs the safe form",
          te.safe_log_text("ngay 6 thang 10") in _logged(cap), _logged(cap))
    check("parse_time_span failure leaks no 4-gram of the span",
          not _leaks("ngay 6 thang 10", _logged(cap)), _logged(cap))
    _PHRASE = "tu dau thang 10 den nay"
    cap = _capture()
    try:
        ta._moc_subframe({"nguyen_van": _PHRASE, "don_vi": "thang", "vi_tri": "nay"})
    finally:
        _release(cap)
    check("moc_subframe failure logs the safe form",
          te.safe_log_text(_PHRASE) in _logged(cap), _logged(cap))
    check("moc_subframe failure leaks no 4-gram of the phrase",
          not _leaks(_PHRASE, _logged(cap)), _logged(cap))
    _PHRASE2 = "tu dau nam 2026 den nay"
    cap = _capture()
    try:
        ta._khoang_moc_subframe({"nguyen_van": _PHRASE2, "tu_nguyen_van": "dau nam 2026"})
    finally:
        _release(cap)
    check("khoang_moc_subframe failure logs the safe form",
          te.safe_log_text(_PHRASE2) in _logged(cap), _logged(cap))
    check("khoang_moc_subframe failure leaks no 4-gram of the phrase",
          not _leaks(_PHRASE2, _logged(cap)), _logged(cap))
finally:
    te.hieu_thoi_gian = _orig_hieu

# ---------------------------------------------------------------- _legacy_thoi_gian khoang: 469
_TU = "ngay 6 gio 25"
_DEN = "ngay 7 gio 25"
cap = _capture()
try:
    out = ta._legacy_thoi_gian({"kieu": "khoang", "tu_nguyen_van": _TU, "den_nguyen_van": _DEN})
finally:
    _release(cap)
check("khoang endpoints that do not parse stay a khoang frame",
      isinstance(out, dict) and out.get("kieu") == "khoang", out)
check("khoang failure logs the safe form of both endpoints",
      te.safe_log_text(_TU) in _logged(cap) and te.safe_log_text(_DEN) in _logged(cap), _logged(cap))
check("khoang failure leaks no 4-gram of either endpoint",
      not _leaks(_TU, _logged(cap)) and not _leaks(_DEN, _logged(cap)), _logged(cap))

# ---------------------------------------------------------------- kiem_so.ban_ghi: the [KiemSo] log line
# The returned record is stored in response_json for internal review and
# keeps the raw question; only the log line changes to the safe form.
_KS_PAYLOAD = {"chat_text": "Ket qua: 424242 san pham.", "intent": {"source": "safe-log-test"}}
_KS_QUESTIONS = [
    ("vi", "Sản lượng máy TMS-999-0001 tháng 9 của Nguyễn Văn An"),
    ("en", "How many units did machine TMS-999-0002 make for Nguyen Van An"),
    ("ko", "Nguyen Van An의 기계 TMS-999-0003 9월 생산량은 얼마인가요"),
]
ks.begin()
for _lang, _q in _KS_QUESTIONS:
    cap = _capture()
    try:
        _rec = ks.ban_ghi(_KS_PAYLOAD, _q, request_id="safe-log-" + _lang, answer_kind="analysis")
    finally:
        _release(cap)
    _lines = [t for t in cap.texts if t.startswith("[KiemSo] {")]
    check("kiem_so %s: ban_ghi returns a record" % _lang, isinstance(_rec, dict), _rec)
    check("kiem_so %s: returned record keeps the raw question" % _lang,
          isinstance(_rec, dict) and _rec.get("cau_hoi") == _q, _rec)
    check("kiem_so %s: exactly one [KiemSo] log line" % _lang, len(_lines) == 1, cap.texts)
    _logged_rec = json.loads(_lines[0][len("[KiemSo] "):]) if _lines else {}
    check("kiem_so %s: log cau_hoi is the safe form (len= + sha256=)" % _lang,
          _logged_rec.get("cau_hoi") == te.safe_log_text(_q)
          and SAFE_RE.fullmatch(str(_logged_rec.get("cau_hoi") or "")) is not None, _lines)
    check("kiem_so %s: log keeps request_id for correlation" % _lang,
          _logged_rec.get("request_id") == "safe-log-" + _lang, _lines)
    check("kiem_so %s: log leaks no 4-gram of the question" % _lang,
          not _leaks(_q, _logged(cap)), _logged(cap))

# ---------------------------------------------------------------- static scan
import ast  # noqa: E402

# A bare `t` is left out on purpose: it is a common loop variable for
# non-user values (tunnel names in mes_tunnel.py, metric aliases in
# chi_so.py). The one `t` that did hold a user question (_ep_doi_chieu)
# is covered by the caplog case above, which goes red if the raw log returns.
_RAW_NAMES = {"user_input", "text", "phrase"}
_LOGGER_LEVELS = {"info", "debug", "warning", "error", "exception", "critical"}


def _is_safe_call(node):
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name):
        return func.id == "safe_log_text"
    return isinstance(func, ast.Attribute) and func.attr == "safe_log_text"


def _raw_name_in(node):
    """A raw user-question value inside `node`, outside safe_log_text(...)."""
    if _is_safe_call(node):
        return False
    if isinstance(node, ast.Name):
        return node.id in _RAW_NAMES
    if isinstance(node, ast.Subscript):
        value = node.value
        if isinstance(value, ast.Name) and value.id == "period":
            sl = node.slice
            if isinstance(sl, ast.Constant) and sl.value == "text":
                return True
    for child in ast.iter_child_nodes(node):
        if _raw_name_in(child):
            return True
    return False


def _dumps_returned_rec(node):
    """True when `node` contains json.dumps(rec): dumping the record that
    ban_ghi returns would put its raw cau_hoi into the log."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "dumps":
        if node.args and isinstance(node.args[0], ast.Name) and node.args[0].id == "rec":
            return True
    return any(_dumps_returned_rec(child) for child in ast.iter_child_nodes(node))


def _scan_file(path):
    tree = ast.parse(open(path, encoding="utf-8").read())
    hits = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not isinstance(func, ast.Attribute):
            continue
        if func.attr not in _LOGGER_LEVELS:
            continue
        if not isinstance(func.value, ast.Name):
            continue
        if func.value.id not in ("logger", "logging"):
            continue
        for arg in list(node.args) + [kw.value for kw in node.keywords]:
            if _raw_name_in(arg):
                hits.append("%s:%d raw user text in logger call" % (path, node.lineno))
                break
            if os.path.basename(path) == "kiem_so.py" and _dumps_returned_rec(arg):
                hits.append("%s:%d logger dumps the returned kiem_so record (raw cau_hoi)" % (path, node.lineno))
                break
    return hits


_APP_DIR = os.path.join(BACKEND_DIR, "app")
_bad = []
for _root, _dirs, _files in os.walk(_APP_DIR):
    _dirs[:] = [d for d in _dirs if d != "__pycache__"]
    for _f in sorted(_files):
        if not _f.endswith(".py") or _f == "app.py":
            continue
        _bad.extend(_scan_file(os.path.join(_root, _f)))
check("static scan: no logger in app/ (except app.py) passes raw user text",
      not _bad, _bad[:10])

print("TONG: %d kiem, %d sai" % (cases, fails))
print("DAT — 0 loi / %d ca" % cases if fails == 0 else "HONG — %d loi / %d ca" % (fails, cases))
sys.exit(1 if fails else 0)
