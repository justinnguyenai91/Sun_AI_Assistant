# -*- coding: utf-8 -*-
"""Work 4.11: tests for app.mes_screens.screen_service.

The 29-row table below is the acceptance table of doc 4.6 section 3:
each row records only {screen_ref = the span the LLM would copy,
provided = the ticket's resolved values} — never the full user
sentence as input (except the one mutation-(e) case, which proves the
sentence text is not parsed). SO (14) -> ready with the right screen
+ data API, including #9: its FAC01 masked data API takes no period
at FAC01, so it does not rank and the next API
(purchase-order/search) takes the provided period (S2 cross-checked
the real MES API — see CAN-S2-TRA-LOI). HOI (12) ->
ask/missing_params with the right missing names; VI SAO (3) -> ready
with evidence {api, params_used, fields}. Every ready result carries
unapplied == []; every blocked result carries the names that could
not be applied. The table itself is checked against doc 4.6 section 3
(parsed straight from the doc file, never hand-copied) by doc_46_rows.
The MES side is a stub returning fixed rows (total 5 for 2 rows, so
total is read from the data, never recomputed). Doc 4.6 section 4
extras: P1 (role without Stock Report) is S1 below; P2 (screen not in
the catalog) is the ABC123 case below; P3 names no screen and belongs
to slice A, not slice B, so it is only recorded, not tested here.

Run: cd Backend && python tests/test_73c_screen_service.py
"""
import asyncio
import importlib.util
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)

from app.adapters import mes_gateway  # noqa: E402
from app.adapters.auth_plan import ChuaKhaiNguoiHoi  # noqa: E402
from app.mes_screens import catalog as cat  # noqa: E402
from app.mes_screens import read_client as rc  # noqa: E402
from app.mes_screens import screen_service as svc  # noqa: E402
from app.mes_screens.role_screens import RoleScreens, RoleUnknown  # noqa: E402

FIXTURE = os.path.join(HERE, "fixtures", "screen_29_fixture.csv")
SRC = os.path.join(BACKEND, "app", "mes_screens", "screen_service.py")

CODES = ["PP01020101", "PP03010101", "PP05010101", "PP05010501",
         "MM01010201", "MM01010405", "PP02010401", "PP02010301",
         "PP01020103", "PP02010201", "PP02020203", "PP07010101",
         "HR01010101"]
EMAIL = "user@example.invalid"
HEADERS = {"Authorization": "Bearer USER-TOKEN"}
FROM = "2026-11-01"
TO = "2026-11-10"
MAT = "MAT001"
MON = "2026-10"
HANG_GI = {"binDisplay": "true", "labelDisplay": "true",
           "lotNoDisplay": "true", "stockStatusDisplay": "true",
           "supplierDisplay": "true"}
HANG_GI1 = {"binDisplay": "true", "labelDisplay": "true",
            "lotNoDisplay": "true", "supplierDisplay": "true"}
HANG_GR = {"binDisplay": "true", "labelDisplay": "true",
           "lotNoDisplay": "true", "supplierDisplay": "true"}
HANG_SM = {"binDisplay": "true", "labelDisplay": "true",
           "lotNoDisplay": "true", "pageName": "stock-movement",
           "stockStatusDisplay": "true", "supplierDisplay": "true"}
# The PP05010501 search-adjustment row has no stockStatusDisplay
# parameter (it has stockStatus instead), so its hang lacks it.
HANG_SM105 = {"binDisplay": "true", "labelDisplay": "true",
              "lotNoDisplay": "true", "pageName": "stock-movement",
              "supplierDisplay": "true"}


def role_all():
    return RoleScreens(role_code="OP", role_name="Operator",
                       screens={c: "menu" for c in CODES})


class StubMes:
    """Fake MES: records every call, returns fixed rows (total != len)."""

    def __init__(self):
        self.calls = []

    def __call__(self, factory, screen_code, path, params, headers, *,
                 catalog=None, role_screens=None):
        self.calls.append({"factory": factory, "screen": screen_code,
                           "path": path, "params": dict(params),
                           "headers": headers})
        return {"status": 200,
                "data": {"rows": [{"code": "R1", "value": 7},
                                  {"code": "R2", "value": 9}],
                         "total": 5},
                "path": path}


# (n, screen_ref, factory, provided, kind, reason, api, params_used, missing)
# provided never holds factoryCode: the service adds it.
PO = "/api/rest/v1/productionOrder/search"
POS = "/api/rest/v1/purchase-order/search"
INSP = "/api/rest/v1/inspection/search"
SM = "/api/rest/v1/stock-movement/search-adjustment"
REC = "/api/rest/v1/recovered/search"
GI = "/api/rest/v1/gi/recovered/search"
GR = "/api/rest/v1/gr/recovered/search"
ROWS_29 = [
    (1, "PP01020101", "FAC01", {"from": FROM, "to": TO},
     "ready", "ok", PO,
     {"factoryCode": "FAC01", "factoryPks": "1",
      "from": FROM, "to": TO}, []),
    (2, "PP01020101", "DJVN1", {},
     "ask", "missing_params", PO,
     {"factoryCode": "DJVN1", "factoryPks": "2"}, ["from", "to"]),
    (3, "PP03010101", "DJVN1", {"from": FROM, "to": TO},
     "ready", "ok", INSP,
     {"factoryCode": "DJVN1", "factoryPks": "2",
      "from": FROM, "to": TO}, []),
    (4, "PP03010101", "FAC01", {},
     "ask", "missing_params", INSP,
     {"factoryCode": "FAC01", "factoryPks": "1"}, ["from", "to"]),
    (5, "PP05010101", "FAC01", {},
     "ready", "ok", SM,
     dict({"factoryCode": "FAC01", "factoryPks": "1"}, **HANG_SM), []),
    (6, "PP05010101", "DJVN1", {"materialCode": MAT},
     "ready", "ok", SM,
     dict({"factoryCode": "DJVN1", "factoryPks": "2",
           "materialCode": MAT}, **HANG_SM), []),
    (7, "PP05010501", "DJVN1", {},
     "ask", "missing_params", SM,
     dict({"factoryCode": "DJVN1", "factoryPks": "2"}, **HANG_SM105),
     ["from", "to"]),
    (8, "PP05010501", "FAC01", {"materialCode": MAT},
     "ready", "ok", SM,
     dict({"factoryCode": "FAC01", "factoryPks": "1",
           "materialCode": MAT}, **HANG_SM105), []),
    (9, "MM01010201", "FAC01", {"from": FROM, "to": TO},
     "ready", "ok", POS,
     {"factoryCode": "FAC01", "factoryPks": "1",
      "from": FROM, "to": TO}, []),
    (10, "MM01010201", "DJVN1", {},
     "ask", "missing_params", REC,
     {"factoryCode": "DJVN1", "factoryPks": "2"}, ["from", "to"]),
    (11, "MM01010405", "FAC01", {"month": MON},
     "ready", "ok", REC,
     {"factoryCode": "FAC01", "factoryPks": "1", "month": MON}, []),
    (12, "MM01010405", "DJVN1", {},
     "ask", "missing_params", REC,
     {"factoryCode": "DJVN1", "factoryPks": "2"}, ["month"]),
    (13, "PP02010401", "DJVN1", {"from": FROM, "to": TO},
     "ready", "ok", GI,
     dict({"factoryCode": "DJVN1", "factoryPks": "2",
           "from": FROM, "to": TO}, **HANG_GI), []),
    (14, "PP02010401", "FAC01", {},
     "ask", "missing_params", GI,
     dict({"factoryCode": "FAC01", "factoryPks": "1"}, **HANG_GI),
     ["from", "to"]),
    (15, "PP02010301", "FAC01", {"from": FROM, "to": TO},
     "ready", "ok", GR,
     dict({"factoryCode": "FAC01", "factoryPks": "1",
           "from": FROM, "to": TO}, **HANG_GR), []),
    (16, "PP02010301", "DJVN1", {},
     "ask", "missing_params", GR,
     dict({"factoryCode": "DJVN1", "factoryPks": "2"}, **HANG_GR),
     ["from", "to"]),
    (17, "PP01020103", "DJVN1", {"from": FROM, "to": TO},
     "ready", "ok", GR,
     {"factoryCode": "DJVN1", "factoryPks": "2",
      "from": FROM, "to": TO}, []),
    (18, "PP01020103", "FAC01", {},
     "ask", "missing_params", "/api/rest/v1/gr/{x}/search-v2",
     {"factoryCode": "FAC01", "factoryPks": "1",
      "page": "1", "size": "20"}, ["from", "to"]),
    (19, "PP02010201", "DJVN1", {"from": FROM, "to": TO},
     "ready", "ok", "/api/rest/v1/gi/recovered",
     dict({"factoryCode": "DJVN1", "factoryPks": "2",
           "from": FROM, "to": TO}, **HANG_GI1), []),
    (20, "PP02010201", "FAC01", {},
     "ask", "missing_params", "/api/rest/v1/gi/recovered",
     dict({"factoryCode": "FAC01", "factoryPks": "1"}, **HANG_GI1),
     ["from", "to"]),
    (21, "PP02020203", "FAC01", {"from": FROM, "to": TO},
     "ready", "ok", "/api/rest/v1/recovered/recovered/search-v2",
     {"factoryCode": "FAC01", "factoryPks": "1",
      "from": FROM, "to": TO, "page": "1", "size": "20"}, []),
    (22, "PP02020203", "DJVN1", {},
     "ask", "missing_params",
     "/api/rest/v1/recovered/recovered/search-v2",
     {"factoryCode": "DJVN1", "factoryPks": "2",
      "page": "1", "size": "20"}, ["from", "to"]),
    (23, "PP07010101", "DJVN1", {"from": FROM, "to": TO},
     "ready", "ok", REC,
     {"factoryCode": "DJVN1", "factoryPks": "2",
      "from": FROM, "to": TO}, []),
    (24, "PP07010101", "FAC01", {},
     "ask", "missing_params", REC,
     {"factoryCode": "FAC01", "factoryPks": "1"}, ["from", "to"]),
    (25, "HR01010101", "FAC01", {"from": FROM, "to": TO},
     "ready", "ok", REC,
     {"factoryCode": "FAC01", "factoryPks": "1",
      "from": FROM, "to": TO}, []),
    (26, "HR01010101", "DJVN1", {},
     "ask", "missing_params", REC,
     {"factoryCode": "DJVN1", "factoryPks": "2"}, ["from", "to"]),
    (27, "MM01010405", "FAC01", {"month": MON},
     "ready", "ok", REC,
     {"factoryCode": "FAC01", "factoryPks": "1", "month": MON}, []),
    (28, "PP01020101", "DJVN1", {"from": FROM, "to": TO},
     "ready", "ok", PO,
     {"factoryCode": "DJVN1", "factoryPks": "2",
      "from": FROM, "to": TO}, []),
    (29, "PP03010101", "FAC01", {"from": FROM, "to": TO},
     "ready", "ok", INSP,
     {"factoryCode": "FAC01", "factoryPks": "1",
      "from": FROM, "to": TO}, []),
]

# The same 29 questions on the old catalog (no recoveries, no hang):
# (n, kind, reason, api, missing_names).
OLD_29 = {
    1: ("ready", "ok", PO, []),
    2: ("ask", "missing_params", PO, ["from", "to"]),
    3: ("ready", "ok", INSP, []),
    4: ("ask", "missing_params", INSP, ["from", "to"]),
    5: ("ready", "ok", SM, []),
    6: ("ready", "ok", SM, []),
    7: ("ask", "missing_params", SM, ["from", "to"]),
    8: ("ready", "ok", SM, []),
    9: ("ready", "ok", "/api/rest/v1/purchase-order/search", []),
    10: ("ask", "missing_params", "/api/rest/v1/{x}/search",
        ["from", "to"]),
    11: ("blocked", "data_api_masked", "/api/rest/v1/{x}/search", []),
    12: ("ask", "missing_params", "/api/rest/v1/{x}/search", ["month"]),
    13: ("blocked", "data_api_masked", "/api/rest/v1/gi/{x}/search", []),
    14: ("ask", "missing_params", "/api/rest/v1/gi/{x}/search",
        ["from", "to"]),
    15: ("blocked", "data_api_masked", "/api/rest/v1/gr/{x}/search", []),
    16: ("ask", "missing_params", "/api/rest/v1/gr/{x}/search",
        ["from", "to"]),
    17: ("blocked", "data_api_masked", "/api/rest/v1/gr/{x}/search", []),
    18: ("ask", "missing_params", "/api/rest/v1/gr/{x}/search-v2",
        ["from", "to"]),
    19: ("blocked", "data_api_masked", "/api/rest/v1/gi/{x}", []),
    20: ("ask", "missing_params", "/api/rest/v1/gi/{x}", ["from", "to"]),
    21: ("blocked", "data_api_masked", "/api/rest/v1/{x}/{x}/search-v2",
        []),
    22: ("ask", "missing_params", "/api/rest/v1/{x}/{x}/search-v2",
        ["from", "to"]),
    23: ("blocked", "data_api_masked", "/api/rest/v1/{x}/search", []),
    24: ("ask", "missing_params", "/api/rest/v1/{x}/search",
        ["from", "to"]),
    25: ("blocked", "data_api_masked", "/api/rest/v1/{x}/search", []),
    26: ("ask", "missing_params", "/api/rest/v1/{x}/search",
        ["from", "to"]),
    27: ("blocked", "data_api_masked", "/api/rest/v1/{x}/search", []),
    28: ("ready", "ok", PO, []),
    29: ("ready", "ok", INSP, []),
}

# Names the chosen API could not take, per row (default []): none —
# every ready row applies its period, and no row blocks on unapplied
# names.
UNAPPLIED_29 = {}

DOC_46 = os.path.join(os.path.dirname(BACKEND), "docs", "phien",
                      "4.6-29-cau-nghiem-thu-man-hinh.md")
# Doc 4.6 section 3 answers #9 with SO, and the plan now agrees: the
# fixture's FAC01 masked row takes no date parameter at all (verified
# from the fixture row: factoryCode, factoryPks, materialCode,
# partnerCode, quotationType, state, status — no from/to, no month, no
# other date group), so it does not rank and purchase-order/search
# takes the October period. S2 (V4) cross-checked the real MES API
# (CAN-S2-TRA-LOI). No override remains: the table matches doc 4.6
# section 3 row for row.
DOC_46_OVERRIDE = {}


def doc_46_rows():
    """Parse the doc 4.6 section 3 table straight from the doc file.

    Returns {n: (screen_code, factory, [param names], kind, reason)}.
    Nothing is hand-copied: any drift between ROWS_29 above and the
    doc fails the test (flip a factory in ROWS_29 and this check goes
    red). Factory words map TMS -> FAC01, DJVN -> DJVN1; a dash in the
    parameter column means no parameter was given.
    """
    text = open(DOC_46, encoding="utf-8").read()
    rows = {}
    in_table = False
    for line in text.splitlines():
        if line.startswith("## 3."):
            in_table = True
            continue
        if in_table and line.startswith("## "):
            break
        if not in_table or not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 7 or not cells[0].isdigit():
            continue
        n = int(cells[0])
        code = cells[1].split()[0]
        factory = {"TMS": "FAC01", "DJVN": "DJVN1"}[cells[3]]
        raw = cells[5]
        params = [] if raw.startswith("\u2013") else \
            [p.strip() for p in raw.split(",")]
        answer = cells[6]
        if answer.startswith("S\u1ed0") or answer.startswith("V\u00cc SAO"):
            kind, reason = "ready", "ok"
        elif answer.startswith("H\u1eceI"):
            kind, reason = "ask", "missing_params"
        else:
            raise ValueError("unknown answer in doc 4.6 row %d: %r"
                             % (n, answer))
        rows[n] = (code, factory, params, kind, reason)
    return rows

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


def chay(svc_mod, rc_mod):
    st = {"f": 0, "n": 0}

    def ck(name, cond, detail=""):
        st["n"] += 1
        if not cond:
            st["f"] += 1
            print(("DOT BIEN " if _IN_MUTATION else "SAI "), name, detail)

    fx = cat.load_catalog(FIXTURE, overrides_path="/tmp/no-overrides.yaml")
    stub = StubMes()
    results = []
    for row in ROWS_29:
        n, ref, fac, prov, kind, reason, api, params_used, missing = row
        r = asyncio.run(svc_mod.answer_screen_question(
            ref, fac, EMAIL, dict(prov), HEADERS,
            catalog=fx, mes=stub, get_role=role_all()))
        results.append((n, r))
        ok = (r.get("kind") == kind and r.get("reason") == reason
              and r.get("api") == api
              and r.get("params_used") == params_used
              and r.get("unapplied") == UNAPPLIED_29.get(n, []))
        if kind == "blocked":
            ok = ok and r.get("mes_calls") == 0
        if kind == "ask":
            ok = ok and r.get("missing_names") == missing \
                and r.get("mes_calls") == 0
        if kind == "ready":
            ok = ok and r.get("rows") == [{"code": "R1", "value": 7},
                                           {"code": "R2", "value": 9}] \
                and r.get("total") == 5 and r.get("mes_calls") == 1 \
                and r.get("fields") == ["code", "value"]
            if n in (27, 28, 29):
                ok = ok and r.get("evidence") == {
                    "api": api, "params_used": params_used,
                    "fields": ["code", "value"]}
        print("%2d %-5s %s/%s %s" % (n, kind, r.get("kind"),
                                     r.get("reason"), r.get("api")))
        ck("row %d" % n, ok, str(r))
    ck("stub MES called exactly once per ready row (17)",
       len(stub.calls) == 17, str(len(stub.calls)))
    # The 29-row table against doc 4.6 section 3, parsed from the doc
    # file itself (see doc_46_rows): screen, factory, parameters given
    # and answer kind must match the doc, except #9 (DOC_46_OVERRIDE).
    doc = doc_46_rows()
    ck("doc 4.6 section 3 parses to 29 rows", len(doc) == 29,
       str(len(doc)))
    for row in ROWS_29:
        n, ref, fac, prov, kind, reason, _api, _pu, _miss = row
        want = doc[n]
        want_kind, want_reason = DOC_46_OVERRIDE.get(
            n, (want[3], want[4]))
        ck("doc 4.6 row %d" % n,
           ref == want[0] and fac == want[1]
           and sorted(prov) == sorted(want[2])
           and (kind, reason) == (want_kind, want_reason),
           "test=%r doc=%r" % (row, want))
    ck("every stub call forwarded the caller's own headers object",
       all(c["headers"] is HEADERS for c in stub.calls))
    ck("no question used more than 3 MES calls",
       all(r.get("mes_calls", 0) <= 3 for _n, r in results))
    # P1 (doc 4.6 section 4): role without Stock Report -> question
    # #5 is refused, API name never shown, 0 MES calls.
    stub2 = StubMes()
    role_without = RoleScreens(
        role_code="OP", role_name="Operator",
        screens={c: "menu" for c in CODES if c != "PP05010101"})
    r = asyncio.run(svc_mod.answer_screen_question(
        "PP05010101", "FAC01", EMAIL, {}, HEADERS,
        catalog=fx, mes=stub2, get_role=role_without))
    ck("P1 role without Stock Report: blocked/no_permission, no API name",
       r["kind"] == "blocked" and r["reason"] == "no_permission"
       and "api" not in r and r["screen"] == "PP05010101"
       and len(stub2.calls) == 0, str(r))
    # S2: RoleUnknown -> blocked/role_unknown.
    def raising_role(factory, email, headers):
        raise RoleUnknown("http_403")
    stub3 = StubMes()
    r = asyncio.run(svc_mod.answer_screen_question(
        "PP02010401", "DJVN1", EMAIL,
        {"from": FROM, "to": TO, "materialCode": MAT}, HEADERS,
        catalog=fx, mes=stub3, get_role=raising_role))
    ck("RoleUnknown: blocked/role_unknown",
       r["kind"] == "blocked" and r["reason"] == "role_unknown"
       and len(stub3.calls) == 0, str(r))
    # S3 (E180, stub path): a used-up counter is reset at the new turn.
    stub4 = StubMes()

    async def e180_stub():
        rc_mod._TURN_CALLS.set(3)
        r = await svc_mod.answer_screen_question(
            "PP02010401", "DJVN1", EMAIL,
            {"from": FROM, "to": TO, "materialCode": MAT}, HEADERS,
            catalog=fx, mes=stub4, get_role=role_all())
        return r, rc_mod.turn_calls()
    r, calls_after = asyncio.run(e180_stub())
    ck("E180: new turn resets the 3-call counter (stub path)",
       r["kind"] == "ready" and len(stub4.calls) == 1
       and calls_after == 0, str(r) + " calls=" + str(calls_after))
    # S5: MES error -> blocked, no numbers.
    def boom(*a, **k):
        raise RuntimeError("boom")
    r = asyncio.run(svc_mod.answer_screen_question(
        "PP02010401", "DJVN1", EMAIL,
        {"from": FROM, "to": TO, "materialCode": MAT}, HEADERS,
        catalog=fx, mes=boom, get_role=role_all()))
    ck("MES error: blocked/mes_error, no rows/total",
       r["kind"] == "blocked" and r["reason"] == "mes_error"
       and "rows" not in r and "total" not in r
       and r.get("detail") == "RuntimeError", str(r))
    # S6 (e): full sentence as screen_ref; the period is never read.
    stub6 = StubMes()
    r = asyncio.run(svc_mod.answer_screen_question(
        "cho xem man PP01020101 thang 10", "DJVN1", EMAIL,
        {"materialCode": MAT}, HEADERS,
        catalog=fx, mes=stub6, get_role=role_all()))
    ck("(e) full sentence, no period provided: ask from/to",
       r["kind"] == "ask" and r["reason"] == "missing_params"
       and r.get("missing_names") == ["from", "to"]
       and len(stub6.calls) == 0, str(r))
    # Part 2 supplies no materialCode: productionOrder/search does not
    # take one, and the unapplied rule blocks a question whose filter
    # the API cannot apply. The sentence-not-parsed property is still
    # proven here (the period comes from the ticket, never from the
    # "thang 10" words) and in part 1 above (materialCode present,
    # period still asked, month never read).
    r = asyncio.run(svc_mod.answer_screen_question(
        "cho xem man PP01020101 thang 10", "DJVN1", EMAIL,
        {"from": FROM, "to": TO}, HEADERS,
        catalog=fx, mes=stub6, get_role=role_all()))
    ck("(e) same sentence, period provided: ready (month is ticket data)",
       r["kind"] == "ready"
       and r.get("params_used", {}).get("from") == FROM
       and len(stub6.calls) == 1, str(r))
    # S7 (LOI 3a): a role error other than RoleUnknown/LOI_KHAI_BAO is
    # blocked as role_error; LOI_KHAI_BAO still propagates.
    def failing_role(factory, email, headers):
        raise RuntimeError("boom")
    stub7 = StubMes()
    r = asyncio.run(svc_mod.answer_screen_question(
        "PP05010101", "FAC01", EMAIL, {}, HEADERS,
        catalog=fx, mes=stub7, get_role=failing_role))
    ck("role error other than RoleUnknown: blocked/role_error, no crash",
       r["kind"] == "blocked" and r["reason"] == "role_error"
       and r.get("detail") == "RuntimeError"
       and len(stub7.calls) == 0, str(r))

    def khai_bao_role(factory, email, headers):
        raise ChuaKhaiNguoiHoi()  # takes no arguments (auth_plan.py)
    try:
        asyncio.run(svc_mod.answer_screen_question(
            "PP05010101", "FAC01", EMAIL, {}, HEADERS,
            catalog=fx, mes=StubMes(), get_role=khai_bao_role))
        ck("LOI_KHAI_BAO from the role lookup propagates", False)
    except ChuaKhaiNguoiHoi:
        ck("LOI_KHAI_BAO from the role lookup propagates", True)
    # P2 (doc 4.6 section 4): a screen not in the catalog at all is
    # asked back, with the role's screens as suggestions.
    stub_p2 = StubMes()
    r = asyncio.run(svc_mod.answer_screen_question(
        "man hinh ABC123", "DJVN1", EMAIL, {}, HEADERS,
        catalog=fx, mes=stub_p2, get_role=role_all()))
    ck("P2 unknown screen: ask/unknown_screen with role screens",
       r["kind"] == "ask" and r["reason"] == "unknown_screen"
       and r.get("candidates") == sorted(CODES)
       and len(stub_p2.calls) == 0, str(r))
    # S4 (E180, real path): with the counter used up, the question's
    # read still goes through exactly once, as GET, with the caller's
    # headers — because the service resets the counter first.
    class FakeResponse:
        def __init__(self, status_code, text):
            self.status_code = status_code
            self.text = text

    class FakeGateway:
        def __init__(self):
            self.calls = []

        async def request(self, method, url, *, params=None, headers=None,
                          **kw):
            self.calls.append({"method": method, "url": url,
                               "params": params, "headers": headers})
            return FakeResponse(
                200, json.dumps({"rows": [{"code": "R1", "value": 7}],
                                 "total": 1}))
    old_request = mes_gateway.request
    old_flag = os.environ.get("HOI_MAN_HINH")
    old_env = {k: os.environ.get(k) for k in
               ("MES_FACTORY_BASE_URLS", "EXTERNAL_API_PREFIX")}
    fake_gw = FakeGateway()
    try:
        mes_gateway.request = fake_gw.request
        os.environ["HOI_MAN_HINH"] = "1"
        os.environ["MES_FACTORY_BASE_URLS"] = json.dumps(
            {"FAC01": "http://fac01.example.invalid",
             "DJVN1": "http://djvn1.example.invalid"})
        os.environ["EXTERNAL_API_PREFIX"] = ""

        async def e180_real():
            rc_mod._TURN_CALLS.set(3)
            r = await svc_mod.answer_screen_question(
                "PP02010401", "DJVN1", EMAIL,
                {"from": FROM, "to": TO, "materialCode": MAT}, HEADERS,
                catalog=fx, mes=None, get_role=role_all())
            return r, rc_mod.turn_calls()
        r, calls_after = asyncio.run(e180_real())
        ck("E180 real path: used-up counter, read still succeeds once",
           r["kind"] == "ready" and len(fake_gw.calls) == 1
           and calls_after == 1,
           str(r) + " calls=" + str(calls_after))
        ck("real path: exactly one GET with the caller's headers",
           bool(fake_gw.calls)
           and fake_gw.calls[0]["method"] == "GET"
           and "/api/rest/v1/gi/recovered/search" in fake_gw.calls[0]["url"]
           and fake_gw.calls[0]["headers"] is HEADERS,
           str(fake_gw.calls))
    finally:
        mes_gateway.request = old_request
        if old_flag is None:
            os.environ.pop("HOI_MAN_HINH", None)
        else:
            os.environ["HOI_MAN_HINH"] = old_flag
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    # Supplementary table on the old catalog (comparison only): the
    # same 29 questions, no recoveries and no hang. Every API ranks
    # on its own factory row's calls only, so #9 answers ready on
    # purchase-order/search, #18 still asks but on gr/{x}/search-v2
    # (5837 FAC01 calls against 5318 for gr/recovered/search),
    # and #20 asks for from/to on gi/{x}:
    # its FAC01 row has 97 calls with from/to against 5 for
    # stock-movement/search-adjustment, and no other factory's calls
    # are ever added; the other masked ones block when the period is
    # provided and ask first when it is missing.
    from collections import Counter
    from app.mes_screens.screen_plan import plan_screen_read
    old = cat.load_catalog()
    counts = Counter()
    for row in ROWS_29:
        n, code, fac, prov, _kind, _reason, _api, _pu, _miss = row
        p = plan_screen_read(code, old, fac,
                             dict(prov, factoryCode=fac))
        counts[(p.kind, p.reason)] += 1
        want_kind, want_reason, want_api, want_miss = OLD_29[n]
        ok = (p.kind == want_kind and p.reason == want_reason
              and p.api == want_api
              and [m["name"] for m in p.missing] == want_miss)
        ck("old catalog row %d" % n, ok, str(p))
        print("old %2d %s/%s %s" % (n, p.kind, p.reason, p.api))
    print("old-catalog table: %s" % dict(counts))
    ck("old catalog: ready 8, ask/missing_params 12, "
       "blocked/data_api_masked 9",
       counts[("ready", "ok")] == 8
       and counts[("ask", "missing_params")] == 12
       and counts[("blocked", "data_api_masked")] == 9, str(dict(counts)))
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
    d = tempfile.mkdtemp(prefix="sun_73svc_db_")
    try:
        p = os.path.join(d, "svc_dot_bien.py")
        with open(p, "w", encoding="utf-8") as f:
            f.write(src)
        spec = importlib.util.spec_from_file_location(
            "svc_dot_bien_%d" % abs(hash(ten)), p)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        global _IN_MUTATION
        _IN_MUTATION = True
        try:
            f_, _ = chay(m, rc)
        except Exception:
            f_ = 1
        finally:
            _IN_MUTATION = False
        return f_
    finally:
        shutil.rmtree(d)


fails, total = chay(svc, rc)
DOT_BIEN = [
    ("(a) bo reset bo dem dau luot",
     [("    reset_turn_calls()\n", "")]),
    ("(b) bo loc theo role",
     [("    allowed = set(role.screens)", "    allowed = None")]),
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
