# -*- coding: utf-8 -*-
"""B112 fix regression tests: session safety, shared loanword, year guard, FE attach.

Run: python tests/test_b112_fix_security_locale.py (from Backend/). No LLM, MES, DB.
Expectations come from the task brief and from the older suites, not from
re-running product internals: a threshold command that is only a shared
loanword plus a metric code must not flip a Vietnamese turn to English;
a clear English cut must still win; the month-name guard must still work
for 19xx/20xx numbers and must not fire for other 4-digit numbers.
"""
import io
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.chong_gui_dup import khoa_dup, van_tay_ngu_canh  # noqa: E402
from app.locale_detect import effective_locale as detect  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
ROOT = os.path.dirname(BACKEND)

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("FAIL %s ->" % name, repr(got)[:200] if got is not None else "")


# --- B65-3b: shared loanword must not flip a Vietnamese threshold turn ---
check("threshold command with prior vi stays vi", detect("target OEE 90%", "vi", "vi") == "vi", detect("target OEE 90%", "vi", "vi"))
check("threshold command without prior stays vi on vi client", detect("target OEE 90%", "vi", None) == "vi", detect("target OEE 90%", "vi", None))
check("threshold command with prior en stays en", detect("target OEE 90%", "en", "en") == "en", detect("target OEE 90%", "en", "en"))

# --- B112 must still hold: clear English cuts win, ambiguous stays with prior ---
check("clear english cut wins over prior vi", detect("production orders TMS August 2026", "vi", "vi") == "en", detect("production orders TMS August 2026", "vi", "vi"))
check("short english cut wins without prior", detect("OEE TMS", "vi", None) == "en", detect("OEE TMS", "vi", None))
check("short english cut wins over prior vi", detect("downtime TMS", "vi", "vi") == "en", detect("downtime TMS", "vi", "vi"))
check("vietnamese without diacritics follows prior en", detect("san luong tms thang 9", "en", "en") == "en", detect("san luong tms thang 9", "en", "en"))
check("vietnamese without diacritics follows prior vi", detect("san luong tms thang 9", "en", "vi") == "vi", detect("san luong tms thang 9", "en", "vi"))

# --- B64-0: month-name guard without a time regex ---
check("month name before a 20xx number stays english", detect("PO status May 2026", "vi", None) == "en", detect("PO status May 2026", "vi", None))
check("month name before a 19xx number stays english", detect("PO status May 1999", "vi", None) == "en", detect("PO status May 1999", "vi", None))
check("month name before a non-year number does not fire the guard", detect("PO status May 3026", "vi", None) == "vi", detect("PO status May 3026", "vi", None))
ld_src = open(os.path.join(BACKEND, "app", "locale_detect.py"), encoding="utf-8").read()
check("no year regex constant remains in locale_detect", "_NAM_RE" not in ld_src, "_NAM_RE" in ld_src)

# --- B68: the dedup wrapper must not read stored session context ---
app_src = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
wrapper = app_src[app_src.index("async def analyze"):app_src.index("async def _analyze_chinh")]
check("wrapper never reads stored session context", "_ngu_canh_doc" not in wrapper and "_ngu_canh_key" not in wrapper, wrapper[:200])
check("wrapper never records a turn locale on state", "locale_luot" not in wrapper, wrapper[:200])
check("wrapper dedup locale uses declared locale only", "_effective_locale(_cau_chuan, str(_c.get(\"locale\") or \"vi\"))" in wrapper, wrapper[:200])
impl = app_src[app_src.index("async def _analyze_impl"):app_src.index("async def analyze")]
check("impl decides locale from its own session context", "_effective_locale(user_input, context.get(\"locale\", \"vi\"), _nc.get(\"locale\"))" in impl, impl[:200])
check("impl records its decision for the post-processing step", "request.state.locale_luot = locale" in impl, impl[:200])

# --- B68 dedup determinism: same request, same key, regardless of stored prior ---
ctx = {"session_id": "s-1", "locale": "vi", "factoryCode": "TMS"}
loc_dup = detect("target OEE 90%", "vi")
vt1 = van_tay_ngu_canh(ctx, loc_dup, None, "Bearer token-x")
vt2 = van_tay_ngu_canh(ctx, loc_dup, None, "Bearer token-x")
check("same request gives same context fingerprint", vt1 == vt2, (vt1, vt2))
check("same request gives same dedup key", khoa_dup("s-1", "user-a", "target OEE 90%", vt1) == khoa_dup("s-1", "user-a", "target OEE 90%", vt2))
vt_other = van_tay_ngu_canh(dict(ctx, factoryCode="DJVN"), loc_dup, None, "Bearer token-x")
check("different factory gives a different dedup key", khoa_dup("s-1", "user-a", "target OEE 90%", vt1) != khoa_dup("s-1", "user-a", "target OEE 90%", vt_other))

# --- B59 FE: reply still attaches request_id, turn locale is the answer locale ---
app_jsx = open(os.path.join(ROOT, "Frontend", "src", "App.jsx"), encoding="utf-8").read()
check("FE attaches request_id to the reply", "attachRequestId(normalizeAnalyzeResponseToMessages(text, data, nextLocale), data?.request_id)" in app_jsx)
check("FE turn locale becomes the backend answer locale", "nextLocale = answerLocale;" in app_jsx)
check("FE still syncs the global locale to the answer locale", "setLocale(answerLocale)" in app_jsx)

print("B112-FIX %d/%d ca dung" % (total - fails, total))
print(("DAT — 0 loi" if not fails else "CO LOI — %d loi" % fails))
sys.exit(1 if fails else 0)
