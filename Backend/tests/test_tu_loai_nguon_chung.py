# -*- coding: utf-8 -*-
"""KHOAN-TU-LOAI-KO-NGUON-SUA-V1 — object-type words from the shared source.

Expectations (de-bai, in words, no product list copied):
- The type words in tool_selector._phrase_has_name come from the same
  source hieu_cau._object_type_phrases reads (ontology khung.doi_tuong_loai
  -> mo_hinh_mien ten_loai). A Korean station word the old hardcoded list
  missed is now generic, so a dem_serial turn naming only it asks back
  missing [may]; vi/en station words behave as before.
- A code (TMS-022-0001) and a real station name holding a type word stay
  data (they name an object).
- A generic object for a tool with no requires_one (san_luong) is the
  whole factory (E484 a): data, no missing may, for 'kho' and 'line'.
- Grammar is untouched: 'mot may' / 'which machine' still ask back.
- The shared set covers the old vi/en type words (may, tram, thiet bi,
  cong doan, machine(s), station(s), equipment, process).

Run: python tests/test_tu_loai_nguon_chung.py (from Backend). 0 LLM.
Must FAIL on base (the two Korean station cases return data, no missing).
"""
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


CTX = {"factory_code": "FAC01"}


def _plan(tool, phrase, loai, missing):
    obj = {"kind": "data", "tool": tool, "args": {"factory": "FAC01"},
           "missing": list(missing)}
    frame = {"doi_tuong": [{"loai": loai, "nguyen_van": phrase}]}
    return ts._validate(obj, dict(CTX), frame) or {}


# --- 1. Generic station, dem_serial -> ask back missing [may] (vi/en/ko) ---
CASES_ASK = [
    ("ko seuteisyeon", "\uc2a4\ud14c\uc774\uc158", "tram"),
    ("ko jageopjang", "\uc791\uc5c5\uc7a5", "tram"),
    ("vi tram", "tr\u1ea1m", "tram"),
    ("en station", "station", "tram"),
    ("ko seolbi", "\uc124\ube44", "may"),
    ("ko gigye", "\uae30\uacc4", "may"),
]
for _name, _phrase, _loai in CASES_ASK:
    _p = _plan("dem_serial", _phrase, _loai, ["may"])
    check("%s: missing [may]" % _name, _p.get("missing") == ["may"], _p)
    check("%s: missing_phrases names the phrase" % _name,
          (_p.get("missing_phrases") or {}).get("may") == _phrase, _p)

# --- 2. Controls: a code and a real station name stay data ------------------
_p = _plan("dem_serial", "m\u00e1y TMS-022-0001", "may", ["may"])
check("code TMS-022-0001: data, no missing may", "may" not in (_p.get("missing") or []), _p)
_p = _plan("dem_serial", "tr\u1ea1m FINAL INSPECTION MOTOR", "tram", ["may"])
check("named station: data, no missing may", "may" not in (_p.get("missing") or []), _p)
_p = _plan("dem_serial", "TMS-022-0001 \uae30\uacc4", "may", ["may"])
check("code + ko gigye: data, no missing may", "may" not in (_p.get("missing") or []), _p)

# --- 3. E484 (a): generic object, tool with no requires_one -> whole factory -
for _name, _phrase, _loai in [("kho", "kho", "kho"), ("line", "line", "line")]:
    _p = _plan("san_luong", _phrase, _loai, [])
    check("%s san_luong: data, no missing may" % _name,
          _p.get("kind") == "data" and "may" not in (_p.get("missing") or []), _p)

# --- 4. Grammar untouched: count/determiner + type still asks back ---------
check("grammar mot may: no name", ts._phrase_has_name("m\u1ed9t m\u00e1y") is False)
check("grammar which machine: no name", ts._phrase_has_name("which machine") is False)
check("grammar this machine: no name", ts._phrase_has_name("this machine") is False)

# --- 5. Shared source: the set is the ontology union (+ English plurals) ---
_shared = set()
_mapping = ts._ontology_khung().get("doi_tuong_loai") or {}
for _loai in _mapping:
    _shared.update(hc._object_type_phrases(_loai))
# getattr so the test reports clean failures (not a crash) on a base
# without the shared-source helper.
_got = set(getattr(ts, "_generic_object_type_phrases", lambda: ())())
check("shared source: every ontology phrase is in the set", _shared <= _got,
      sorted(_shared - _got))


def _plural_base(phrase):
    # Reverse of the regular plural rule: strip 's', or 'es' when the
    # base ends in s/x/ch/sh (so 'machines' -> 'machine', not 'machin').
    if not phrase or not phrase[-1].endswith("s"):
        return None
    for cut in (1, 2):
        cand = phrase[:-1] + (phrase[-1][:-cut],)
        if cand in _shared:
            return cand
    return None


_extra = _got - _shared
check("shared source: nothing in the set but ontology phrases and plurals",
      all(_plural_base(_p) in _shared for _p in _extra), sorted(_extra))

# Old vi/en type words (de-bai examples) are still generic.
for _word in ["may", "tram", "machine", "machines", "station", "stations",
              "equipment", "process"]:
    check("old vi/en type word still generic: %s" % _word,
          ts._phrase_has_name(_word) is False)
for _phrase in ["thiet bi", "cong doan"]:
    check("old vi/en type phrase still generic: %s" % _phrase,
          ts._phrase_has_name(_phrase) is False)

# --- 6. KHOAN-KO-GIGYE: gigye is a generic Korean machine word -------------
_gigye = "\uae30\uacc4"
check("ko gigye in shared ontology set", (_gigye,) in _shared, sorted(_shared))
check("ko gigye in generic set", (_gigye,) in _got, sorted(_got))
check("ko gigye is generic (no name)", ts._phrase_has_name(_gigye) is False)

print("TU_LOAI_NGUON_CHUNG: %d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
