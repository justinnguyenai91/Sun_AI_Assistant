# -*- coding: utf-8 -*-
"""Reviewer tests for MUSE-B112-FIX (cross-check by a different lane).

Run: python tests/test_rv_B112_FIX.py (from Backend/). No LLM, MES, DB.
Behavior only: locale decisions for same-class sentences the fix author did
not list (names/codes taken from repo fixtures: TMS, DJVN, OEE, yield,
scrap, line), the month-name guard in other word orders, clear English
cuts that must still win, and dedup-key determinism for one request.
Expectations come from the brief: an ambiguous loanword-plus-code turn
follows the conversation/client locale; a clear English cut wins; a
month name before a 19xx/20xx year counts as English evidence.
"""
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.chong_gui_dup import khoa_dup, van_tay_ngu_canh  # noqa: E402
from app.locale_detect import effective_locale as detect  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("FAIL %s ->" % name, repr(got)[:200] if got is not None else "")


# --- Same class as B65-3b, sentences the author did not list ---
check("ambiguous target turn follows Korean prior", detect("target OEE 90%", "ko", "ko") == "ko", detect("target OEE 90%", "ko", "ko"))
check("target with factory code follows vi prior", detect("target DJVN 90%", "vi", "vi") == "vi", detect("target DJVN 90%", "vi", "vi"))
check("metric before target follows vi prior", detect("OEE target 90%", "vi", "vi") == "vi", detect("OEE target 90%", "vi", "vi"))
check("target plus line plus factory follows vi prior", detect("target line TMS", "vi", "vi") == "vi", detect("target line TMS", "vi", "vi"))
check("target yield follows vi prior", detect("target yield 90%", "vi", "vi") == "vi", detect("target yield 90%", "vi", "vi"))
check("target scrap follows vi prior", detect("target scrap 90%", "vi", "vi") == "vi", detect("target scrap 90%", "vi", "vi"))
check("target turn follows en prior", detect("target OEE 90%", "en", "en") == "en", detect("target OEE 90%", "en", "en"))
check("diacritic threshold change is vi on en client", detect("\u0111\u1ed5i target OEE th\u00e0nh 90%", "en", None) == "vi", detect("\u0111\u1ed5i target OEE th\u00e0nh 90%", "en", None))

# --- Clear English cuts must still win over a vi prior ---
check("full english target sentence wins", detect("change target OEE to 90%", "vi", "vi") == "en", detect("change target OEE to 90%", "vi", "vi"))
check("production orders cut wins", detect("production orders TMS August 2026", "vi", "vi") == "en", detect("production orders TMS August 2026", "vi", "vi"))
check("code pair cut wins without prior", detect("OEE TMS", "vi", None) == "en", detect("OEE TMS", "vi", None))

# --- Month-name guard in other word orders ---
check("month guard after metric word", detect("defect May 2026", "vi", None) == "en", detect("defect May 2026", "vi", None))
check("month guard at sentence start", detect("May 2026 downtime", "vi", None) == "en", detect("May 2026 downtime", "vi", None))
check("month guard with 19xx and codes", detect("May 1999 OEE TMS", "vi", None) == "en", detect("May 1999 OEE TMS", "vi", None))
check("month guard plain case", detect("PO status May 2026", "vi", None) == "en", detect("PO status May 2026", "vi", None))

# --- Dedup determinism: one request, one key, regardless of stored prior ---
ctx = {"session_id": "s-rv", "locale": "vi", "factoryCode": "TMS"}
loc = detect("target OEE 90%", "vi")
vt1 = van_tay_ngu_canh(ctx, loc, None, "Bearer token-rv")
vt2 = van_tay_ngu_canh(ctx, loc, None, "Bearer token-rv")
check("same request gives same dedup key", khoa_dup("s-rv", "user-a", "target OEE 90%", vt1) == khoa_dup("s-rv", "user-a", "target OEE 90%", vt2))
vt_other = van_tay_ngu_canh(dict(ctx, factoryCode="DJVN"), loc, None, "Bearer token-rv")
check("different factory gives different dedup key", khoa_dup("s-rv", "user-a", "target OEE 90%", vt1) != khoa_dup("s-rv", "user-a", "target OEE 90%", vt_other))

print("RV-B112-FIX %d/%d ca dung" % (total - fails, total))
print(("DAT — 0 loi" if not fails else "CO LOI — %d loi" % fails))
sys.exit(1 if fails else 0)
