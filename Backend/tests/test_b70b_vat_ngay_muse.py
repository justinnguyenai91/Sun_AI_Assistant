# -*- coding: utf-8 -*-
"""B70b (trimmed): ReDoS guard for the kept time_window_vat_ngay YAML section.

HAM-CHET V3B (GS E516): khung_vat_ngay removed, no production caller.
All cases that called khung_vat_ngay.doc_khung_vat_ngay were deleted with
the module. Only the YAML ReDoS section survives: it never calls
khung_vat_ngay, it compiles the kept time_window_vat_ngay patterns from
app/config/time_expressions.yaml and checks they stay fast on long inputs
(2 cases). Run: python tests/test_b70b_vat_ngay_muse.py (from Backend).
Prints DAT/HONG, exits 1 on failure.
"""
import io
import os
import re
import sys
import time

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


# --- ReDoS: kept time_window_vat_ngay YAML patterns stay fast ---
import yaml as _yaml
from pathlib import Path as _Path
_doc = _yaml.safe_load(_Path(BACKEND, "app", "config", "time_expressions.yaml").read_text(encoding="utf-8"))
_mac = {str(k): str(v) for k, v in (_doc.get("macros") or {}).items()}
_vat = _doc.get("time_window_vat_ngay") or {}
_pats = []
for _lang in ("vi", "en", "ko"):
    for _p in ((_vat.get("noi") or {}).get(_lang) or []):
        _s = str(_p)
        for _k, _v in _mac.items():
            _s = _s.replace("@%s@" % _k, _v)
        _pats.append(re.compile(_s, re.IGNORECASE))
for _nb in _vat.get("ngay_buoi") or []:
    _s = str(_nb.get("mau") or "")
    for _k, _v in _mac.items():
        _s = _s.replace("@%s@" % _k, _v)
    _pats.append(re.compile(_s, re.IGNORECASE))
for _big, _ten in [("a" * 100000, "yaml a dai"), ("22h " * 25000, "yaml 22h")]:
    _t0 = time.process_time()
    for _pp in _pats:
        _pp.search(_big)
    _dt = time.process_time() - _t0
    check("redos yaml %s < 0.5s (%0.2fs)" % (_ten, _dt), _dt < 0.5, _dt)

print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(0 if fails == 0 else 1)
