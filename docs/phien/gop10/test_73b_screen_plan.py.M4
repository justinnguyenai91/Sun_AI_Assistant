# -*- coding: utf-8 -*-
"""Work 4.11: tests for app.mes_screens.screen_plan.plan_screen_read
and the catalog "hang" column.

Expectations come from the task text and doc 4.6, not from the product
code: the plan is pure (no I/O, no guessing, no time parsing); only
approved hang constants are filled, never a default; only the period
is ever asked for; a write path is never chosen and a non-GET API is
never chosen, never asked from, and never blocks the screen's GET
API; a shared lookup (no period, no pagination, nearly-always-sent
parameters only factory scope and state) is never the data API;
among the rest, the data API is the one that ranks first: a masked
API ranks only when its own factory row takes a period; every API
ranks on its own factory row's calls, masked or not, and no other
factory's calls are ever added. The fixture catalog is the 549-row CSV in
tests/fixtures/screen_29_fixture.csv (see its NOTES.md); the
synthetic catalogs below are hand-written.

Run: cd Backend && python tests/test_73b_screen_plan.py
"""
import csv
import importlib.util
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)

from app.mes_screens import catalog as cat  # noqa: E402
from app.mes_screens import screen_plan as plan  # noqa: E402

FIXTURE = os.path.join(HERE, "fixtures", "screen_29_fixture.csv")
SRC = os.path.join(BACKEND, "app", "mes_screens", "screen_plan.py")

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


def make_param(name, calls, api_calls, kind="code"):
    return cat.Param(name, [cat.ParamKind(kind, calls, 1)], False, api_calls)


def make_catalog():
    """Synthetic catalog: an exact tie, POST-only, a write-path GET,
    a lookup that outranks the data API, a POST that outranks the GET,
    and a detail-only screen."""
    catalog = cat.Catalog()
    two = cat.Screen("FAC01", "TWO", "Two Data", True, False)
    two.apis = [
        cat.Api("GET", "/api/rest/v1/two/first", 100, 5,
                [make_param("factoryCode", 100, 100),
                 make_param("from", 100, 100, "date"),
                 make_param("to", 100, 100, "date")]),
        cat.Api("GET", "/api/rest/v1/two/second", 100, 5,
                [make_param("factoryCode", 100, 100),
                 make_param("from", 100, 100, "date"),
                 make_param("to", 100, 100, "date")]),
    ]
    catalog.screens[("FAC01", "TWO")] = two
    post = cat.Screen("FAC01", "POSTONLY", "Post Only", True, False)
    post.apis = [cat.Api("POST", "/api/rest/v1/post/list", 100, 5,
                         [make_param("factoryCode", 100, 100)])]
    catalog.screens[("FAC01", "POSTONLY")] = post
    save = cat.Screen("FAC01", "SAVE", "Save All", True, False)
    save.apis = [cat.Api("GET", "/api/rest/v1/x/saveAll", 100, 5,
                         [make_param("factoryCode", 100, 100)])]
    catalog.screens[("FAC01", "SAVE")] = save
    look = cat.Screen("FAC01", "LOOKUP", "Lookup Wins", True, False)
    look.apis = [
        cat.Api("GET", "/api/rest/v1/partner/code/search", 10000, 50,
                [make_param("factoryCode", 4000, 10000),
                 make_param("state", 10000, 10000)]),
        cat.Api("GET", "/api/rest/v1/real/search", 100, 5,
                [make_param("factoryCode", 100, 100),
                 make_param("from", 100, 100, "date"),
                 make_param("to", 100, 100, "date")]),
    ]
    catalog.screens[("FAC01", "LOOKUP")] = look
    pmap = cat.Screen("FAC01", "PERIODMAP", "Period Map", True, False)
    pmap.apis = [cat.Api("GET", "/api/rest/v1/periodmap/search", 100, 5,
                         [make_param("factoryCode", 100, 100),
                          make_param("planDateFrom", 100, 100, "date"),
                          make_param("planDateTo", 100, 100, "date")])]
    catalog.screens[("FAC01", "PERIODMAP")] = pmap
    postfall = cat.Screen("FAC01", "POSTFALL", "Post Fallback", True, False)
    postfall.apis = [
        cat.Api("POST", "/api/rest/v1/post/list", 10000, 15,
                [make_param("factoryCode", 10000, 10000),
                 make_param("operationType", 10000, 10000)]),
        cat.Api("GET", "/api/rest/v1/list/get", 100, 5,
                [make_param("factoryCode", 100, 100),
                 make_param("from", 100, 100, "date"),
                 make_param("to", 100, 100, "date")]),
    ]
    catalog.screens[("FAC01", "POSTFALL")] = postfall
    detail = cat.Screen("FAC01", "DETAIL", "Detail Only", True, False)
    detail.apis = [cat.Api("GET", "/api/rest/v1/order/{x}", 100, 5,
                           [make_param("factoryCode", 100, 100),
                            make_param("planDate", 100, 100, "date")])]
    catalog.screens[("FAC01", "DETAIL")] = detail
    # MASKEDX: the masked path takes a period only at DJVN1, never at
    # FAC01; the unmasked rival takes a period at both factories.
    maskedx_fac = cat.Screen("FAC01", "MASKEDX", "Masked Other",
                             True, False)
    maskedx_fac.apis = [
        cat.Api("GET", "/api/rest/v1/mx/{x}/search", 9000, 5,
                [make_param("factoryCode", 9000, 9000)]),
        cat.Api("GET", "/api/rest/v1/mx/search", 500, 5,
                [make_param("factoryCode", 500, 500),
                 make_param("from", 500, 500, "date"),
                 make_param("to", 500, 500, "date")]),
    ]
    catalog.screens[("FAC01", "MASKEDX")] = maskedx_fac
    maskedx_dj = cat.Screen("DJVN1", "MASKEDX", "Masked Other",
                            True, False)
    maskedx_dj.apis = [
        cat.Api("GET", "/api/rest/v1/mx/{x}/search", 9000, 5,
                [make_param("factoryCode", 9000, 9000),
                 make_param("from", 9000, 9000, "date"),
                 make_param("to", 9000, 9000, "date")]),
        cat.Api("GET", "/api/rest/v1/mx/search", 500, 5,
                [make_param("factoryCode", 500, 500),
                 make_param("from", 500, 500, "date"),
                 make_param("to", 500, 500, "date")]),
    ]
    catalog.screens[("DJVN1", "MASKEDX")] = maskedx_dj
    # MASKEDC: the masked path takes a period at both factories, but
    # almost all its calls are at DJVN1; the unmasked rival is
    # more-called at FAC01 alone.
    maskedc_fac = cat.Screen("FAC01", "MASKEDC", "Masked Calls",
                             True, False)
    maskedc_fac.apis = [
        cat.Api("GET", "/api/rest/v1/mc/{x}/search", 100, 5,
                [make_param("factoryCode", 100, 100),
                 make_param("from", 100, 100, "date"),
                 make_param("to", 100, 100, "date")]),
        cat.Api("GET", "/api/rest/v1/mc/search", 500, 5,
                [make_param("factoryCode", 500, 500),
                 make_param("from", 500, 500, "date"),
                 make_param("to", 500, 500, "date")]),
    ]
    catalog.screens[("FAC01", "MASKEDC")] = maskedc_fac
    maskedc_dj = cat.Screen("DJVN1", "MASKEDC", "Masked Calls",
                            True, False)
    maskedc_dj.apis = [
        cat.Api("GET", "/api/rest/v1/mc/{x}/search", 100000, 5,
                [make_param("factoryCode", 100000, 100000),
                 make_param("from", 100000, 100000, "date"),
                 make_param("to", 100000, 100000, "date")]),
        cat.Api("GET", "/api/rest/v1/mc/search", 500, 5,
                [make_param("factoryCode", 500, 500),
                 make_param("from", 500, 500, "date"),
                 make_param("to", 500, 500, "date")]),
    ]
    catalog.screens[("DJVN1", "MASKEDC")] = maskedc_dj
    return catalog


def chay(mod, cat_mod):
    st = {"f": 0, "n": 0}

    def ck(name, cond, detail=""):
        st["n"] += 1
        if not cond:
            st["f"] += 1
            print(("DOT BIEN " if _IN_MUTATION else "SAI "), name, detail)

    fx = cat_mod.load_catalog(FIXTURE, overrides_path="/tmp/no-overrides.yaml")
    full = {"factoryCode": "DJVN1", "from": "2026-11-01",
            "to": "2026-11-10", "materialCode": "MAT001"}
    r = mod.plan_screen_read("PP02010401", fx, "DJVN1", dict(full))
    ck("ready: data API, hang filled, nothing else",
       r.kind == "ready" and r.reason == "ok"
       and r.unapplied == []
       and r.api == "/api/rest/v1/gi/recovered/search"
       and r.params_used == dict(full, binDisplay="true",
                                 factoryPks="2",
                                 labelDisplay="true",
                                 lotNoDisplay="true",
                                 stockStatusDisplay="true",
                                 supplierDisplay="true")
       and r.missing == [], str(r))
    r = mod.plan_screen_read("PP02010401", fx, "DJVN1",
                             dict(full, binDisplay="false"))
    ck("hang constant wins over a provided value",
       r.params_used.get("binDisplay") == "true", str(r.params_used))
    r = mod.plan_screen_read("PP02010401", fx, "DJVN1",
                             dict(full, zzz="1"))
    ck("provided value outside the API is dropped",
       "zzz" not in r.params_used, str(r.params_used))
    r = mod.plan_screen_read("PP01020101", fx, "DJVN1",
                             {"factoryCode": "DJVN1",
                              "materialCode": "MAT001"})
    ck("materialCode is not a param of productionOrder/search: "
       "dropped, period still asked",
       r.kind == "ask" and r.reason == "missing_params"
       and r.api == "/api/rest/v1/productionOrder/search"
       and [m["name"] for m in r.missing] == ["from", "to"]
       and "materialCode" not in r.params_used, str(r))
    r = mod.plan_screen_read("PP05010101", fx, "DJVN1",
                             {"factoryCode": "DJVN1",
                              "materialCode": "MAT001"})
    ck("materialCode bounds the question: ready, no period asked",
       r.kind == "ready" and r.reason == "ok"
       and r.api == "/api/rest/v1/stock-movement/search-adjustment"
       and r.params_used.get("materialCode") == "MAT001"
       and r.missing == [], str(r))
    r = mod.plan_screen_read("PP05010501", fx, "DJVN1",
                             {"factoryCode": "DJVN1"})
    ck("POST stock-movement never chosen: ask period on the GET",
       r.kind == "ask" and r.reason == "missing_params"
       and r.api == "/api/rest/v1/stock-movement/search-adjustment"
       and [m["name"] for m in r.missing] == ["from", "to"], str(r))
    # V6: at FAC01 the masked gr/{x}/search-v2 (5837 own calls, with
    # from/to) outranks gr/recovered/search (5318) on own-row calls
    # alone - the DJVN1 calls (24003) are never added - so with the
    # period provided the masked top blocks instead of answering,
    # and with no period the period is asked on it. The shared
    # lookup (11918 calls) still never becomes the data API.
    r = mod.plan_screen_read("PP01020103", fx, "FAC01",
                             {"factoryCode": "FAC01", "from": "2026-11-01",
                              "to": "2026-11-10"})
    ck("masked search-v2 outranks the recovered search at FAC01: "
       "blocked, lookup still never chosen",
       r.kind == "blocked" and r.reason == "data_api_masked"
       and r.api == "/api/rest/v1/gr/{x}/search-v2"
       and r.unapplied == [], str(r))
    r = mod.plan_screen_read("PP01020103", fx, "FAC01",
                             {"factoryCode": "FAC01"})
    ck("lookup partner/code/search never the data API",
       r.kind == "ask" and r.reason == "missing_params"
       and r.api == "/api/rest/v1/gr/{x}/search-v2"
       and [m["name"] for m in r.missing] == ["from", "to"]
       and r.params_used == {"factoryCode": "FAC01",
                             "factoryPks": "1", "page": "1",
                             "size": "20"}, str(r))
    r = mod.plan_screen_read("MM01010201", fx, "FAC01",
                             {"factoryCode": "FAC01", "from": "2026-11-01",
                              "to": "2026-11-10"})
    ck("FAC01 masked row has no period of its own: it does not rank, "
       "the next API takes the period",
       r.kind == "ready" and r.reason == "ok"
       and r.api == "/api/rest/v1/purchase-order/search"
       and r.params_used == {"factoryCode": "FAC01",
                             "factoryPks": "1", "from": "2026-11-01",
                             "to": "2026-11-10"}
       and r.unapplied == [], str(r))
    r = mod.plan_screen_read("MM01010405", fx, "DJVN1",
                             {"factoryCode": "DJVN1", "from": "2026-11-01",
                              "to": "2026-11-10"})
    ck("month-only API given from/to: period_not_supported",
       r.kind == "blocked" and r.reason == "period_not_supported"
       and r.api == "/api/rest/v1/recovered/search"
       and r.unapplied == ["from", "to"], str(r))
    r = mod.plan_screen_read("PP01020101", fx, "DJVN1",
                             {"factoryCode": "DJVN1", "month": "2026-10"})
    ck("from/to API given a month: period_not_supported",
       r.kind == "blocked" and r.reason == "period_not_supported"
       and r.api == "/api/rest/v1/productionOrder/search"
       and r.unapplied == ["month"], str(r))
    r = mod.plan_screen_read("PP01020101", fx, "DJVN1",
                             {"factoryCode": "DJVN1", "from": "2026-11-01",
                              "to": "2026-11-10", "materialCode": "MAT001"})
    ck("filter the API does not take: filter_not_supported",
       r.kind == "blocked" and r.reason == "filter_not_supported"
       and r.api == "/api/rest/v1/productionOrder/search"
       and r.unapplied == ["materialCode"], str(r))
    r = mod.plan_screen_read("PP01020101", fx, "DJVN1",
                             {"factoryCode": "DJVN1", "from": "2026-11-01",
                              "to": "2026-11-10", "lineCode": "CA01"})
    ck("lineCode the API does not take: filter_not_supported",
       r.kind == "blocked" and r.reason == "filter_not_supported"
       and r.api == "/api/rest/v1/productionOrder/search"
       and r.unapplied == ["lineCode"], str(r))
    r = mod.plan_screen_read("MM01010405", fx, "DJVN1",
                             {"factoryCode": "DJVN1"})
    ck("masked data API: missing month asked first",
       r.kind == "ask" and r.reason == "missing_params"
       and r.api == "/api/rest/v1/recovered/search"
       and [m["name"] for m in r.missing] == ["month"], str(r))
    r = mod.plan_screen_read("MM01010405", fx, "DJVN1",
                             {"factoryCode": "DJVN1", "month": "2026-10"})
    ck("recovered data API: ready when month is provided",
       r.kind == "ready" and r.reason == "ok"
       and r.api == "/api/rest/v1/recovered/search"
       and r.params_used == {"factoryCode": "DJVN1",
                             "factoryPks": "2", "month": "2026-10"},
       str(r))
    r = mod.plan_screen_read("MM01010405",
                             cat_mod.load_catalog(
                                 os.path.join(BACKEND, "app",
                                              "mes_screens",
                                              "screen_api_catalog.csv"),
                                 overrides_path="/tmp/no-overrides.yaml"),
                             "DJVN1",
                             {"factoryCode": "DJVN1", "month": "2026-10"})
    ck("old CSV, still masked: blocked data_api_masked when complete",
       r.kind == "blocked" and r.reason == "data_api_masked"
       and r.api == "/api/rest/v1/{x}/search", str(r))
    r = mod.plan_screen_read("MM01010201",
                             cat_mod.load_catalog(
                                 os.path.join(BACKEND, "app",
                                              "mes_screens",
                                              "screen_api_catalog.csv"),
                                 overrides_path="/tmp/no-overrides.yaml"),
                             "FAC01",
                             {"factoryCode": "FAC01", "from": "2026-11-01",
                              "to": "2026-11-10"})
    ck("old CSV, masked path with no period at FAC01: the next API "
       "takes the period",
       r.kind == "ready" and r.reason == "ok"
       and r.api == "/api/rest/v1/purchase-order/search"
       and r.params_used == {"factoryCode": "FAC01",
                             "from": "2026-11-01", "to": "2026-11-10"}
       and r.unapplied == [], str(r))
    r = mod.plan_screen_read("PP99999999", fx, "DJVN1", {})
    ck("unknown screen asked, no suggestions without a role",
       r.kind == "ask" and r.reason == "unknown_screen"
       and r.candidates == [], str(r))
    r = mod.plan_screen_read("PP02010401", fx, None, dict(full))
    ck("same code in two factories without factory: ambiguous",
       r.kind == "ask" and r.reason == "ambiguous_screen"
       and len(r.candidates) == 2, str(r))
    r = mod.plan_screen_read("PP02010401", fx, "DJVN1", dict(full),
                             allowed_codes={"PP01010101"})
    ck("screen outside the role: ask unknown_screen with the role "
       "screens as suggestions",
       r.kind == "ask" and r.reason == "unknown_screen"
       and r.candidates == ["PP01010101"], str(r))
    syn = make_catalog()
    r = mod.plan_screen_read("TWO", syn, "FAC01",
                             {"factoryCode": "FAC01"})
    ck("two data APIs tied: ask pick_api, never guess",
       r.kind == "ask" and r.reason == "pick_api"
       and r.candidates == ["/api/rest/v1/two/first",
                            "/api/rest/v1/two/second"], str(r))
    r = mod.plan_screen_read("POSTONLY", syn, "FAC01",
                             {"factoryCode": "FAC01"})
    ck("only a POST API: blocked not_get",
       r.kind == "blocked" and r.reason == "not_get", str(r))
    r = mod.plan_screen_read("SAVE", syn, "FAC01",
                             {"factoryCode": "FAC01"})
    ck("GET write path: blocked write_path",
       r.kind == "blocked" and r.reason == "write_path", str(r))
    r = mod.plan_screen_read("LOOKUP", syn, "FAC01",
                             {"factoryCode": "FAC01", "from": "2026-11-01",
                              "to": "2026-11-10"})
    ck("lookup outranked 100:1: the real data API is chosen",
       r.kind == "ready" and r.api == "/api/rest/v1/real/search",
       str(r))
    r = mod.plan_screen_read("POSTFALL", syn, "FAC01",
                             {"factoryCode": "FAC01"})
    ck("POST outranked 100:1: never chosen, ask period on the GET",
       r.kind == "ask" and r.reason == "missing_params"
       and r.api == "/api/rest/v1/list/get"
       and [m["name"] for m in r.missing] == ["from", "to"], str(r))
    r = mod.plan_screen_read("DETAIL", syn, "FAC01",
                             {"factoryCode": "FAC01"})
    ck("detail-only screen (no period anywhere): blocked masked",
       r.kind == "blocked" and r.reason == "data_api_masked", str(r))
    r = mod.plan_screen_read("PERIODMAP", syn, "FAC01",
                             {"factoryCode": "FAC01", "from": "2026-11-01",
                              "to": "2026-11-10"})
    ck("period maps into a differently-named date group",
       r.kind == "ready" and r.reason == "ok"
       and r.api == "/api/rest/v1/periodmap/search"
       and r.params_used == {"factoryCode": "FAC01",
                             "planDateFrom": "2026-11-01",
                             "planDateTo": "2026-11-10"}
       and r.unapplied == [], str(r))
    r = mod.plan_screen_read("MASKEDX", syn, "FAC01",
                             {"factoryCode": "FAC01", "from": "2026-11-01",
                              "to": "2026-11-10"})
    ck("masked path with a period only at the other factory: excluded "
       "here, the next API answers",
       r.kind == "ready" and r.reason == "ok"
       and r.api == "/api/rest/v1/mx/search"
       and r.params_used == {"factoryCode": "FAC01",
                             "from": "2026-11-01", "to": "2026-11-10"}
       and r.unapplied == [], str(r))
    r = mod.plan_screen_read("MASKEDX", syn, "DJVN1",
                             {"factoryCode": "DJVN1"})
    ck("same masked path with a period at this factory: it ranks, "
       "period asked first",
       r.kind == "ask" and r.reason == "missing_params"
       and r.api == "/api/rest/v1/mx/{x}/search"
       and [m["name"] for m in r.missing] == ["from", "to"], str(r))
    r = mod.plan_screen_read("MASKEDC", syn, "FAC01",
                             {"factoryCode": "FAC01", "from": "2026-11-01",
                              "to": "2026-11-10"})
    ck("masked path counts only this factory's calls: the more-called "
       "unmasked API wins here",
       r.kind == "ready" and r.reason == "ok"
       and r.api == "/api/rest/v1/mc/search"
       and r.params_used == {"factoryCode": "FAC01",
                             "from": "2026-11-01", "to": "2026-11-10"}
       and r.unapplied == [], str(r))
    r = mod.plan_screen_read("MASKEDC", syn, "DJVN1",
                             {"factoryCode": "DJVN1", "from": "2026-11-01",
                              "to": "2026-11-10"})
    ck("same masked path, most calls at this factory: it ranks first",
       r.kind == "blocked" and r.reason == "data_api_masked"
       and r.api == "/api/rest/v1/mc/{x}/search"
       and r.unapplied == [], str(r))
    r = mod.plan_screen_read("MASKEDC", syn, "DJVN1",
                             {"factoryCode": "DJVN1"})
    ck("same masked path, period missing: asked first, not blocked",
       r.kind == "ask" and r.reason == "missing_params"
       and r.api == "/api/rest/v1/mc/{x}/search"
       and [m["name"] for m in r.missing] == ["from", "to"], str(r))
    r = mod.plan_screen_read("cho xem man PP01020101 thang 10", fx,
                             "DJVN1", {"factoryCode": "DJVN1",
                                       "materialCode": "MAT001"})
    ck("full sentence in screen_ref: period asked, never read from text",
       r.kind == "ask" and r.reason == "missing_params"
       and [m["name"] for m in r.missing] == ["from", "to"]
       and "month" not in r.params_used, str(r))
    old = cat_mod.load_catalog(
        os.path.join(BACKEND, "app", "mes_screens",
                     "screen_api_catalog.csv"),
        overrides_path="/tmp/no-overrides.yaml")
    ck("old CSV without hang: every constant empty",
       all(not a.constant for s in old.screens.values() for a in s.apis))
    # Old-catalog #20 (PP02010201 FAC01, no parameters): the asked
    # factory's own calls rank gi/{x} (97, with from/to) above
    # stock-movement/search-adjustment (5) - the other factory's
    # calls are never added - so the period is asked, not answered
    # from the unfiltered rival. Counts from the brief (S2); the
    # probe on the loaded catalogs confirms 97 vs 5.
    r = mod.plan_screen_read("PP02010201", old, "FAC01",
                             {"factoryCode": "FAC01"})
    ck("old catalog #20: own factory's calls rank gi/{x} first, ask",
       r.kind == "ask" and r.reason == "missing_params"
       and r.api == "/api/rest/v1/gi/{x}"
       and [m["name"] for m in r.missing] == ["from", "to"], str(r))
    d = tempfile.mkdtemp(prefix="sun_73hang_")
    try:
        p = os.path.join(d, "bad.csv")
        with open(p, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(cat_mod.COLUMNS + ["hang"])
            w.writerow(["DJVN1", "SCR1", "Menu", "Y", "GET",
                        "/api/rest/v1/x/search",
                        "factoryCode=ma:100:47;page=so:20:5",
                        "100", "47", "N", "page=1234"])
        try:
            cat_mod.load_catalog(p, overrides_path="/tmp/no-overrides.yaml")
            ck("hang value 1234 rejected", False)
        except ValueError:
            ck("hang value 1234 rejected", True)
        with open(p, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(cat_mod.COLUMNS + ["hang"])
            w.writerow(["DJVN1", "SCR1", "Menu", "Y", "GET",
                        "/api/rest/v1/x/search",
                        "factoryCode=ma:100:9",
                        "100", "9", "N", "pageName=daily-report"])
        try:
            cat_mod.load_catalog(p, overrides_path="/tmp/no-overrides.yaml")
            ck("hang value with only 9 users rejected", False)
        except ValueError:
            ck("hang value with only 9 users rejected", True)
        with open(p, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(cat_mod.COLUMNS + ["hang"])
            w.writerow(["DJVN1", "SCR1", "Menu", "Y", "GET",
                        "/api/rest/v1/x/search",
                        "factoryCode=ma:100:47;page=so:20:5",
                        "100", "47", "N", "page=1"])
            w.writerow(["DJVN1", "SCR1", "Menu", "Y", "GET",
                        "/api/rest/v1/x/search",
                        "factoryCode=ma:100:47",
                        "100", "47", "N"])
        try:
            cat_mod.load_catalog(p, overrides_path="/tmp/no-overrides.yaml")
            ck("short row with a hang column: ValueError naming line 3",
               False)
        except ValueError as exc:
            ck("short row with a hang column: ValueError naming line 3",
               "line=3" in str(exc), str(exc))
    finally:
        shutil.rmtree(d)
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
    d = tempfile.mkdtemp(prefix="sun_73plan_db_")
    try:
        p = os.path.join(d, "plan_dot_bien.py")
        with open(p, "w", encoding="utf-8") as f:
            f.write(src)
        spec = importlib.util.spec_from_file_location(
            "plan_dot_bien_%d" % abs(hash(ten)), p)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        global _IN_MUTATION
        _IN_MUTATION = True
        try:
            f_, _ = chay(m, cat)
        except Exception:
            f_ = 1
        finally:
            _IN_MUTATION = False
        return f_
    finally:
        shutil.rmtree(d)


fails, total = chay(plan, cat)
DOT_BIEN = [
    ("(c) dien gia tri khong co trong cot hang cho from",
     [("    for name, value in (api.constant or {}).items():",
       "    params_used.setdefault(\"from\", \"hom nay\")\n"
       "    for name, value in (api.constant or {}).items():")]),
    # (d) of V4 ranked by each factory's own calls instead of the
    # screen total — that IS the V6 rule now, so it cannot catch
    # anything and is retired. (a) replaces it: restoring the V4
    # rule (masked on its own calls, unmasked summed across
    # factories) must go red, on old-catalog #20 first.
    ("(a) [V6] cong luot nha may khac vao duong khong che (luat V4)",
     [("    return api.calls",
       "    if api.blocked_reason == \"masked_path\":\n"
       "        return api.calls\n"
       "    return sum(o.calls for (_ff, _cc), _ss in catalog.screens.items()\n"
       "               if _cc == code for o in _ss.apis\n"
       "               if o.path_template == api.path_template)")]),
    ("(f) cho POST lam fallback (bo loc GET va bo yeu cau co ky)",
     [("        if api.method != \"GET\":\n            continue",
       "        if api.method not in (\"GET\", \"POST\"):\n            continue"),
      ("        if api.blocked_reason == \"masked_path\" and not _date_groups(api):\n            continue",
       "        if False:\n            continue")]),
    ("(h) drop the unapplied check",
     [("    if chosen is not None and any(name in _PERIOD_PARAMS",
       "    if False and any(name in _PERIOD_PARAMS"),
      ("    if unapplied:\n        # Every other provided filter",
       "    if False:\n        # Every other provided filter")]),
    ("(g) bo loai tra cuu dung chung",
     [("        if _is_lookup(api):\n            continue",
       "        if False:\n            continue")]),
    ("(j) dung lai bang chung ky o nha may khac (cua V3)",
     [("        if api.blocked_reason == \"masked_path\" and not _date_groups(api):\n            continue",
        "        if api.blocked_reason == \"masked_path\" and not any(\n"
        "                _date_groups(o) for (_ff, _cc), _ss in catalog.screens.items()\n"
        "                for o in _ss.apis\n"
        "                if _cc == screen.screen_code\n"
        "                and o.path_template == api.path_template):\n"
        "            continue")]),
    ("(k) cong luot duong che qua nha may",
     [("    cands.sort(key=lambda a: -_rank_calls(\n"
       "        catalog, screen.screen_code, a))",
       "    cands.sort(key=lambda a: -sum(\n"
       "        o.calls for (_ff, _cc), _ss in catalog.screens.items()\n"
       "        if _cc == screen.screen_code for o in _ss.apis\n"
       "        if o.path_template == a.path_template))")]),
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
