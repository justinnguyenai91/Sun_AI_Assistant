# -*- coding: utf-8 -*-
"""KHOAN-E646-TS-MHM-LOADER-V1 — tool_selector must not touch the
domain-model file (GS E646): only the shared source
hieu_cau._object_type_phrases reads it.

Expectations (de-bai, in words, no product list copied):
- tool_selector.py holds no reference to the domain-model file at all
  (no path, no stat, no mention in code or comments), so the
  test_mhm_p1_v4_tester guard (normalize/casefold only in the loader)
  passes on it.
- The type-phrase set is unchanged: exactly the shared-source union
  over ontology khung.doi_tuong_loai plus regular English plurals.
- The cache still works: one uncached build, then cached calls return
  the same tuple fast; an ontology stamp change rebuilds it.
- Mutation (i): a temp copy with the yaml stat put back is flagged by
  the guard predicate. Mutation (ii): a temp yaml with one extra type
  name is picked up (after a cache clear) and the original set returns
  when the yaml is restored.

Run: python tests/test_ts_mhm_loader.py (from Backend). 0 LLM.
"""
import hashlib
import io
import os
import sys
import time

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


BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
TS_PATH = os.path.join(BACKEND, "app", "planner", "tool_selector.py")
YAML_PATH = os.path.join(BACKEND, "app", "config", "mo_hinh_mien.yaml")
TS_SRC = open(TS_PATH, encoding="utf-8").read()


def _clear_cache():
    ts._TYPE_PHRASES_CACHE_KEY = None
    ts._TYPE_PHRASES_CACHE = ()


def _shared_union():
    shared = set()
    mapping = ts._ontology_khung().get("doi_tuong_loai") or {}
    for loai in mapping:
        shared.update(hc._object_type_phrases(loai))
    return shared


def _plural_base(phrase, shared):
    if not phrase or not phrase[-1].endswith("s"):
        return None
    for cut in (1, 2):
        cand = phrase[:-1] + (phrase[-1][:-cut],)
        if cand in shared:
            return cand
    return None


def _guard_violation(text):
    # test_mhm_p1_v4_tester:232-235 predicate: a file that normalizes
    # Unicode/casefolds AND mentions the domain-model file violates it.
    return ("unicodedata.normalize" in text or ".casefold()" in text) \
        and "mo_hinh_mien" in text


# --- 1. No reference to the domain-model file in tool_selector ----------
check("no domain-model filename in tool_selector",
      "mo_hinh_mien" not in TS_SRC,
      [l for l in TS_SRC.splitlines() if "mo_hinh_mien" in l])
check("no domain-model path constant in tool_selector",
      "_MO_HINH_MIEN_PATH" not in TS_SRC)
check("guard predicate passes on tool_selector", not _guard_violation(TS_SRC))

# --- 2. Phrase set == shared union + regular English plurals -----------
_clear_cache()
got = set(ts._generic_object_type_phrases())
shared = _shared_union()
check("shared union is in the set", shared <= got, sorted(shared - got))
extra = got - shared
check("nothing but shared phrases and plurals",
      all(_plural_base(p, shared) in shared for p in extra), sorted(extra))
print("PHRASES N=%d HASH=%s" % (len(got), hashlib.sha256(repr(sorted(got)).encode()).hexdigest()))

# --- 3. Cache: uncached build, fast cached calls, ontology stamp -------
_clear_cache()
t0 = time.perf_counter()
first = ts._generic_object_type_phrases()
t1 = time.perf_counter()
second = ts._generic_object_type_phrases()
t2 = time.perf_counter()
print("TIME uncached %.3fs cached %.3fs" % (t1 - t0, t2 - t1))
check("cached call returns the same tuple", first == second)
check("cached call is fast", (t2 - t1) < 0.1, t2 - t1)
key_before = ts._TYPE_PHRASES_CACHE_KEY
ont = os.path.join(BACKEND, "app", "config", "ontology.yaml")
st = os.stat(ont)
try:
    os.utime(ont, ns=(st.st_atime_ns, st.st_mtime_ns + 10 ** 9))
    rebuilt = ts._generic_object_type_phrases()
    check("ontology stamp change rebuilds the cache",
          ts._TYPE_PHRASES_CACHE_KEY != key_before,
          (key_before, ts._TYPE_PHRASES_CACHE_KEY))
    check("rebuilt set is the same", set(rebuilt) == got)
finally:
    os.utime(ont, ns=(st.st_atime_ns, st.st_mtime_ns))
    _clear_cache()

# --- 4. Mutation (i): stat put back in a temp copy -> guard flags it ----
mut = TS_SRC.replace("_TYPE_PHRASES_CACHE_KEY = None", "_MO_HINH_MIEN_PATH = Path(__file__).resolve().parents[1] / \"config\" / \"mo_hinh_mien.yaml\"\n_TYPE_PHRASES_CACHE_KEY = None", 1)
check("mutation (i) fixture: path line re-added", "_MO_HINH_MIEN_PATH" in mut)
old_stamp = "        _st = _ONTOLOGY.stat()\n        stamp = (_st.st_mtime_ns, _st.st_size)"
new_stamp = ("        stamp = (\n"
             "            _ONTOLOGY.stat().st_mtime_ns, _ONTOLOGY.stat().st_size,\n"
             "            _MO_HINH_MIEN_PATH.stat().st_mtime_ns, _MO_HINH_MIEN_PATH.stat().st_size,\n"
             "        )")
mut2 = mut.replace(old_stamp, new_stamp)
check("mutation (i) fixture: stat re-added", "_MO_HINH_MIEN_PATH.stat()" in mut2)
check("mutation (i): guard flags the temp copy", _guard_violation(mut2))

# --- 5. Mutation (ii): one extra type name in a temp yaml ---------------
orig_yaml = open(YAML_PATH, "rb").read()
anchor = "ten_en: [machine, equipment]"
check("mutation (ii) fixture: anchor found once",
      orig_yaml.decode("utf-8").count(anchor) == 1)
try:
    new_yaml = orig_yaml.decode("utf-8").replace(
        anchor, "ten_en: [machine, equipment, zqxmachine]", 1)
    open(YAML_PATH, "w", encoding="utf-8").write(new_yaml)
    _clear_cache()
    mutated = set(ts._generic_object_type_phrases())
    check("mutation (ii): new type name is picked up", ("zqxmachine",) in mutated)
    check("mutation (ii): its plural is picked up", ("zqxmachines",) in mutated)
    check("mutation (ii): new name is generic", ts._phrase_has_name("zqxmachine") is False)
finally:
    open(YAML_PATH, "wb").write(orig_yaml)
    _clear_cache()
restored = set(ts._generic_object_type_phrases())
check("mutation (ii): original set returns after restore", restored == got, (len(restored), len(got)))
check("mutation (ii): new name is gone after restore", ("zqxmachine",) not in restored)

print("TS_MHM_LOADER: %d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)

