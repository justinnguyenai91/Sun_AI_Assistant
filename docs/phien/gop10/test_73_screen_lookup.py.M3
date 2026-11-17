# -*- coding: utf-8 -*-
"""Work 4.11: tests for app.mes_screens.screen_lookup.find_screens.

Expectations come from the task text, not from the product code: the
input is the verbatim screen span from the selector ticket (GS E278),
never the user's raw sentence; matching is exact (code, full menu
label, or a whole code token inside the span), with no I/O, no fuzzy
match and no guessing. The synthetic catalog below is hand-written.

Run: cd Backend && python tests/test_73_screen_lookup.py
"""
import importlib.util
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)

from app.mes_screens import catalog as cat  # noqa: E402
from app.mes_screens import screen_lookup as lookup  # noqa: E402

SRC = os.path.join(BACKEND, "app", "mes_screens", "screen_lookup.py")

fails = 0
total = 0
# True while chay() runs on a mutated module: its inner checks are
# expected to fail there, so they print DOT BIEN instead of SAI.
_IN_MUTATION = False


def check(name, cond, detail=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, detail)


def make_catalog():
    catalog = cat.Catalog()
    for fac, code, menu in (
            ("DJVN1", "PP02010401", "G/I Result"),
            ("FAC01", "PP02010401", "G/I Result"),
            ("DJVN1", "PP01010101", "Demand"),
            ("DJVN1", "MD01020101", "Material Master")):
        screen = cat.Screen(fac, code, menu, True, False)
        screen.apis = [cat.Api("GET", "/api/rest/v1/x/search", 10, 5, [])]
        catalog.screens[(fac, code)] = screen
    return catalog


def make_catalog_paths():
    """Catalog whose menus are full '>' paths (KHOAN-411D short names)."""
    catalog = cat.Catalog()
    for fac, code, menu in (
            ("DJVN1", "PP01020101",
             "PRODUCTION > Planning Management > Production Planning > Planning > Production Order"),
            ("DJVN1", "PP01020102",
             "PRODUCTION > Quality Management > Production Order"),
            ("FAC01", "PP01020101",
             "PRODUCTION > Planning Management > Production Planning > Planning > Production Order"),
            ("FAC01", "PP01020103",
             "PRODUCTION > Quality Management > Production Order"),
            ("DJVN1", "PP02010101",
             "PRODUCTION > Stock Management > Stock Report")):
        screen = cat.Screen(fac, code, menu, True, False)
        screen.apis = [cat.Api("GET", "/api/rest/v1/x/search", 10, 5, [])]
        catalog.screens[(fac, code)] = screen
    return catalog


def codes(found):
    return [(fac, scr.screen_code) for fac, scr in found]


def chay(mod):
    st = {"f": 0, "n": 0}

    def ck(name, cond, detail=""):
        st["n"] += 1
        if not cond:
            st["f"] += 1
            print(("DOT BIEN " if _IN_MUTATION else "SAI "), name, detail)

    c = make_catalog()
    ck("exact code", codes(mod.find_screens("PP02010401", c)) ==
       [("DJVN1", "PP02010401"), ("FAC01", "PP02010401")])
    ck("code case-insensitive + whitespace",
       codes(mod.find_screens("  pp02010401 ", c)) ==
       [("DJVN1", "PP02010401"), ("FAC01", "PP02010401")])
    ck("factory restricts to one",
       codes(mod.find_screens("PP02010401", c, "FAC01")) ==
       [("FAC01", "PP02010401")])
    ck("full menu label, case-insensitive",
       codes(mod.find_screens("g/i result", c)) ==
       [("DJVN1", "PP02010401"), ("FAC01", "PP02010401")])
    ck("menu label with extra spaces",
       codes(mod.find_screens("  G/I   Result ", c)) ==
       [("DJVN1", "PP02010401"), ("FAC01", "PP02010401")])
    ck("code as whole token inside a longer span",
       codes(mod.find_screens("man PP01010101 thang 10", c)) ==
       [("DJVN1", "PP01010101")])
    ck("code glued to other letters is not a token",
       mod.find_screens("PP01010101X", c) == [])
    ck("unknown code matches nothing",
       mod.find_screens("PP99999999", c) == [])
    ck("empty span matches nothing",
       mod.find_screens("", c) == [] and mod.find_screens("   ", c) == [])
    ck("partial menu label matches nothing",
       mod.find_screens("G/I", c) == [])
    ck("allowed_codes restricts to the role screens",
       codes(mod.find_screens("PP02010401", c,
                              allowed_codes={"PP01010101"})) == [])
    ck("allowed_codes keeps a permitted screen",
       codes(mod.find_screens("PP02010401", c, "DJVN1",
                              allowed_codes={"PP02010401"})) ==
       [("DJVN1", "PP02010401")])
    ck("two codes in one span are both returned, not guessed",
       codes(mod.find_screens("PP02010401 PP01010101", c)) ==
       [("DJVN1", "PP01010101"), ("DJVN1", "PP02010401"),
        ("FAC01", "PP02010401")])
    # Short names: the whole last segment of a '>' menu path (411D).
    c2 = make_catalog_paths()
    short_all = [("DJVN1", "PP01020101"), ("DJVN1", "PP01020102"),
                 ("FAC01", "PP01020101"), ("FAC01", "PP01020103")]
    ck("short name, case-insensitive, matches every screen with that last segment",
       codes(mod.find_screens("production order", c2)) == short_all)
    ck("short name with extra spaces",
       codes(mod.find_screens("  Production   Order ", c2)) == short_all)
    ck("short name duplicated in one factory is returned whole, not guessed",
       codes(mod.find_screens("Production Order", c2, "DJVN1")) ==
       [("DJVN1", "PP01020101"), ("DJVN1", "PP01020102")])
    ck("short name duplicated across factories, factory restricts",
       codes(mod.find_screens("Production Order", c2, "FAC01")) ==
       [("FAC01", "PP01020101"), ("FAC01", "PP01020103")])
    ck("part of the last segment matches nothing",
       mod.find_screens("Order", c2) == [])
    ck("middle segment of the path matches nothing",
       mod.find_screens("Planning Management", c2) == [])
    ck("full menu path still matches",
       codes(mod.find_screens(
           "PRODUCTION > Planning Management > Production Planning > Planning > Production Order",
           c2)) == [("DJVN1", "PP01020101"), ("FAC01", "PP01020101")])
    ck("short name of a single screen",
       codes(mod.find_screens("stock report", c2)) ==
       [("DJVN1", "PP02010101")])
    ck("allowed_codes restricts a short-name match",
       codes(mod.find_screens("Production Order", c2,
                              allowed_codes={"PP01020102"})) ==
       [("DJVN1", "PP01020102")])
    ck("part of a menu without '>' matches nothing",
       mod.find_screens("Result", c) == [])
    return st["f"], st["n"]


def dot_bien(ten, pairs):
    src = open(SRC, encoding="utf-8").read()
    for cu, _moi in pairs:
        if src.count(cu) != 1:
            print("DOT BIEN dot bien %s: khong tim thay dung 1 cho de sua: %r"
                  % (ten, cu[:40]))
            return -1
    for cu, moi in pairs:
        src = src.replace(cu, moi)
    d = tempfile.mkdtemp(prefix="sun_73lookup_db_")
    try:
        p = os.path.join(d, "lookup_dot_bien.py")
        with open(p, "w", encoding="utf-8") as f:
            f.write(src)
        spec = importlib.util.spec_from_file_location(
            "lookup_dot_bien_%d" % abs(hash(ten)), p)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        global _IN_MUTATION
        _IN_MUTATION = True
        try:
            f_, _ = chay(m)
        except Exception:
            f_ = 1
        finally:
            _IN_MUTATION = False
        return f_
    finally:
        shutil.rmtree(d)


fails, total = chay(lookup)
DOT_BIEN = [
    ("substring thay whole-token (PP01010101X cung khop)",
     [("elif code.upper() in span_tokens:",
       "elif code.upper() in span.upper():")]),
    ("bo loc theo role (allowed_codes bi lo)",
     [("if allowed is not None and code.upper() not in allowed:",
       "if False:")]),
    ("khop mot phan doan cuoi thay khop tron ('Order' cung khop)",
     [("elif last_label and last_label == span_label:",
       "elif last_label and span_label in last_label:")]),
]
for ten, pairs in DOT_BIEN:
    total += 1
    k = dot_bien(ten, pairs)
    if k <= 0:
        fails += 1
        print("DOT BIEN dot bien '%s' khong lam test HONG (%d loi)" % (ten, k))
    else:
        print("dot bien '%s': do %d ca" % (ten, k))
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
