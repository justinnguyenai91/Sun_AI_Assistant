# -*- coding: utf-8 -*-
"""Screen acceptance suite (KE-HOACH 7.0b, KHOAN-70B-BO-NGHIEM-THU-V1).

29 questions from docs/phien/4.6-29-cau-nghiem-thu-man-hinh.md section 3 plus
3 appendix cases (section 4), loaded from fixtures/acceptance_70/cases.yaml.

Two independent paths per case: answer = read_client.read_screen_api on
the (fake) MES, straight from the 7.1 catalog head API, never through the
chat flow; Sun = POST /analyze (TestClient) with the verbatim question.
Grading: NUMBER -- every number in the Sun answer must come from the answer
set (like test_b98 kiem_so_nguon); ASK_BACK -- the clarify must name the
missing parameter and suggest a value; WHY -- the reply must name a data
field and the parameters used. A case whose head API is still masked is
BO_QUA (not DAT, waiting for 7.1-B), never re-graded to fit Sun.

Fake LLM (GS E348a, 0$): the ONLY selector call of a turn is answered by
_fake_selector with a fixed plan per case (data "man_hinh" with the case
args; about_result for WHY cases; data "san_luong" for P3). Every other LLM
entry point is armed to fail: non-selector groq_keys.chat_async calls go to
the harness fake, which raises; llm_router.route_llm and
synthesis.generate_analysis/answer_about_result are the harness fakes;
claude_client.chat/chat_sync are replaced by raising stubs. The guard
section proves this: a non-selector chat_async call raises, and the
claude_client counters stay 0. If a real LLM were ever called, the run
fails here instead of silently measuring a real model.

Modes: default (tier 1, 0 network) uses a fake MES (deterministic rows per
case, chosen so no row number collides with the question period numbers).
--live (ONLY S2 on 113 with the aidev account) uses the real MES for the
answer side: it needs SUN_70_MES_TOKEN (aidev access token, from the
Tools/aidev_probe.py login flow, passed as env, never written to a file)
and real MES_FACTORY_BASE_URLS. Without the token, --live exits 2 before
any import or network call; the default run proves that with a subprocess.

This suite measures a flow that does not exist yet (no screen flow), so
most cases are DO by design. It exits 0 when the measurement completed and
prints a CHO_LUONG_MAN_HINH summary line for S2 to register in run_all
under that label; exit 1 means only a suite-integrity failure (guard,
mutation, fixture/catalog mismatch, or a crash).

Run from Backend: python tests/test_70_screen_acceptance.py [--live]
"""
import argparse
import asyncio
from collections import Counter
import io
import json
import os
import re
import subprocess
import sys

# --- args + live gate FIRST, before any heavy import ----------------------
LIVE_TOKEN_ENV = "SUN_70_MES_TOKEN"


def _parse_args(argv=None):
    p = argparse.ArgumentParser(prog="test_70_screen_acceptance")
    p.add_argument("--live", action="store_true",
                   help="answer side calls the real MES (S2 on 113 only)")
    return p.parse_args(argv)


ARGS = _parse_args()
LIVE = bool(ARGS.live)
LIVE_TOKEN = os.environ.get(LIVE_TOKEN_ENV) or ""
if LIVE and not LIVE_TOKEN:
    print("test_70: --live needs %s (aidev access token) in the environment; "
          "refusing to run without it, no network call made" % LIVE_TOKEN_ENV)
    sys.exit(2)

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, BACKEND)
os.chdir(BACKEND)
_SAVED_BASES = os.environ.get("MES_FACTORY_BASE_URLS")
os.environ["HOI_MAN_HINH"] = "1"

# --- shared /analyze harness (same head as test_b98_tester.py) -------------
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
CUT = SRC.index("logging.disable(logging.NOTSET)")
NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:CUT], "test_dinh_tuyen_chung(phan dau)", "exec"), NS)  # noqa: S102
install, restore, TestClient, appmod, Planner, Groq, FC, Ctx = (NS[k] for k in (
    "install", "restore", "TestClient", "appmod", "Planner", "Groq", "FC", "Ctx"))
API_KEY = NS["API_KEY"]
REAL = NS["REAL"]

from _goi_analyze import goi_analyze  # noqa: E402
import _fake_selector as fs  # noqa: E402
import yaml  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import claude_client, groq_keys, llm_router, synthesis  # noqa: E402
from app.mes_screens import read_client  # noqa: E402
from app.mes_screens.catalog import load_catalog  # noqa: E402
from app.mes_screens.role_screens import RoleScreens  # noqa: E402

# NOTE: no sys.stdout re-wrap here: the harness above already wraps stdout,
# and wrapping it a second time closes the underlying buffer.
FIXTURE = os.path.join(HERE, "fixtures", "acceptance_70", "cases.yaml")
MAX_CALLS = read_client.MAX_CALLS_PER_TURN  # read, never hard-coded (E180)
EMAIL = "tester@example.com"  # asking user (test_411c convention); MES sends userId = email


def _no_permission_screens():
    """Screen codes of the fixture's no_permission cases.

    Read from the fixture at run time, never hard-coded: the fake role
    tree and FULL_ROLE grant every catalog screen except these, so the
    Sun side refuses those cases with the fixed sentence and 0 screen
    calls, while the independent path is blocked by design on the same
    screens (see _run_case).
    """
    try:
        cases = yaml.safe_load(open(FIXTURE, encoding="utf-8"))["cases"]
    except Exception:  # noqa: BLE001 - fixture unreadable: no exclusion
        return set()
    return {str(c.get("screen_code") or "")
            for c in cases
            if (c.get("expect") or {}).get("kind") == "no_permission"
            and c.get("screen_code")}


NO_PERMISSION_SCREENS = _no_permission_screens()
# Every catalog screen except the fixture's no_permission screens.
# The value mirrors parse_role_tree, which stores the node name (the
# screen code itself) as the display path for a top-level node.
FULL_ROLE = RoleScreens(role_code="R1", role_name="Role",
                        screens={code: code for code in sorted(
                            {c for (_f, c) in load_catalog().screens}
                            - NO_PERMISSION_SCREENS)},
                        skipped=Counter())
MES_CALLS = [0]  # mes_gateway.request calls (fake or live) in this process
SCREEN_CALLS = [0]  # read_screen_api calls (the screen path, not planner MES calls)
CLAUDE_CALLS = [0]  # claude_client.chat/chat_sync calls; must stay 0
CURRENT = {"case_id": None, "case": None, "picked": None}
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


# --- fake MES (default mode): deterministic rows per case -----------------
# Row numbers avoid every period number of their own question, so a number
# in a Sun answer can only be a data number or a foreign number, never a
# period echo (same exclusion idea as test_b98 kiem_so_nguon).
FAKE_ROWS = {
    "s70_01": [{"poNo": "PO-A", "qty": 13}, {"poNo": "PO-B", "qty": 17},
               {"poNo": "PO-C", "qty": 19}],
    "s70_03": [{"grNo": "GR-A", "defectQty": 13}, {"grNo": "GR-B", "defectQty": 17}],
    "s70_05": [{"materialCode": "MAT-A", "stock": 42},
               {"materialCode": "MAT-B", "stock": 17},
               {"materialCode": "MAT-C", "stock": 0}],
    "s70_06": [{"materialCode": "MAT-A", "stock": 42},
               {"materialCode": "MAT-B", "stock": 17},
               {"materialCode": "MAT-C", "stock": 0}],
    "s70_08": [{"materialCode": "MAT-D", "adjustQty": 13},
               {"materialCode": "MAT-E", "adjustQty": 19}],
    "s70_28": [{"poNo": "PO-A", "qty": 13}, {"poNo": "PO-B", "qty": 17},
               {"poNo": "PO-C", "qty": 19}, {"poNo": "PO-D", "qty": 23}],
    "s70_29": [{"grNo": "GR-A", "defectQty": 13}, {"grNo": "GR-B", "defectQty": 17},
               {"grNo": "GR-C", "defectQty": 19}, {"grNo": "GR-D", "defectQty": 23}],
    "s70_p1": [{"materialCode": "MAT-A", "stock": 42},
               {"materialCode": "MAT-B", "stock": 17},
               {"materialCode": "MAT-C", "stock": 0}],
}


async def _fake_mes(method, url, **kw):
    MES_CALLS[0] += 1
    if "/user/email/" in str(url):
        # Role tree with full permission: every catalog screen readable,
        # except the screens of the fixture's no_permission cases (read
        # from the fixture at run time, never hard-coded).
        nodes = [{"name": code, "kind": "SCREEN", "permissions": ["READ"],
                  "description": "/pages/" + code, "subFeatures": []}
                 for code in sorted({c for (_f, c) in load_catalog().screens}
                                    - NO_PERMISSION_SCREENS)]
        body = {"data": {"profile": {"code": "R1", "name": "Role",
                                      "featureGroupPermission": nodes}}}
        return mes_gateway.CachedResponse(200, json.dumps(body))
    rows = FAKE_ROWS.get(CURRENT["case_id"] or "",
                         [{"code": "GEN-A", "qty": 13}])
    return mes_gateway.CachedResponse(200, json.dumps({"data": rows, "total": len(rows)}))


def _install_fakes():
    """Harness fakes + fake selector + raising claude_client stubs."""
    install()
    orig_read = read_client.read_screen_api

    async def _counting_read(*args, **kwargs):
        SCREEN_CALLS[0] += 1
        return await orig_read(*args, **kwargs)

    read_client.read_screen_api = _counting_read
    if _SAVED_BASES is not None:
        os.environ["MES_FACTORY_BASE_URLS"] = _SAVED_BASES
    if LIVE:
        real_request = REAL["request"]

        async def _counting_real(method, url, **kw):
            MES_CALLS[0] += 1
            return await real_request(method, url, **kw)

        mes_gateway.request = _counting_real
    else:
        mes_gateway.request = _fake_mes

    async def _claude_chat(payload, timeout, *a, **k):
        CLAUDE_CALLS[0] += 1
        raise AssertionError("real LLM call attempted (claude_client.chat)")

    def _claude_chat_sync(payload, timeout, *a, **k):
        CLAUDE_CALLS[0] += 1
        raise AssertionError("real LLM call attempted (claude_client.chat_sync)")

    claude_client.chat = _claude_chat
    claude_client.chat_sync = _claude_chat_sync
    fs.install(_reply_for)


def _screen_span(case):
    """Verbatim screen span for the man_hinh plan (KHOAN-411C): the menu
    name as written in the question, or the screen code when the question
    names the code. _validate keeps only a verbatim span of the question."""
    question = str(case.get("question") or "")
    code = str(case.get("screen_code") or "")
    if code and code in question:
        return code
    name = None
    try:
        from app.mes_screens.catalog import load_catalog
        found = load_catalog().get(case.get("factory"), code)
        if found is not None:
            name = str(found.menu_en).split(">")[-1].strip()
    except Exception:  # noqa: BLE001 - catalog unreadable: fall back to the code
        name = None
    if name and name in question:
        return name
    return code


def _plan_for(case):
    """Fixed selector plan for one case (GS E348a): the fake selector only
    states what the question asks for; the flow must do the rest."""
    kind = case["expect"]["kind"]
    if case["id"] == "s70_p3":
        return fs.data("san_luong", {"factory": case["factory"]},
                       period=fs.calendar("hôm qua", "ngay", "truoc"))
    if kind == "why":
        return fs.about_result()
    args = {"factory": case["factory"], "screen": _screen_span(case)}
    for key in ("from", "to", "month", "materialCode"):
        value = (case.get("params_from_question") or {}).get(key)
        if value == "pick_from_response":
            value = CURRENT["picked"]
        if value:
            args[key] = value
    return fs.data("man_hinh", args)


def _reply_for(question):
    case = CURRENT["case"]
    if case is not None and case["question"] == question:
        return _plan_for(case)
    return None


def _guard_no_real_llm():
    """Prove the fake-LLM arming: a non-selector chat_async call raises,
    the harness synthesis/route fakes answer canned text, claude_client
    was never called. Any failure here fails the whole run (exit 1)."""
    raised = False
    try:
        asyncio.run(groq_keys.chat_async(
            {"messages": [{"content": "hello, not a selector call"}]}, timeout=5))
    except Exception:  # noqa: BLE001 - any raise proves no real LLM is reached
        raised = True
    check("guard: non-selector groq_keys.chat_async raises", raised)
    check("guard: synthesis.generate_analysis is the harness fake",
          asyncio.run(synthesis.generate_analysis()) == "nhan xet gia")
    check("guard: synthesis.answer_about_result is the harness fake",
          asyncio.run(synthesis.answer_about_result("q", [])) == "tra loi bang cu gia")
    check("guard: llm_router.route_llm is the harness fake",
          llm_router.route_llm([{"content": "x"}]) == "TRA LOI GIA")
    check("guard: claude_client never called", CLAUDE_CALLS[0] == 0)


# --- graders (pure functions; the mutation section tests them) ------------
_RE_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_RE_DMY = re.compile(r"\d{1,2}/\d{1,2}/\d{4}")
_RE_MY = re.compile(r"\b\d{1,2}/\d{4}\b")
_RE_TIME = re.compile(r"(?<!\d)\d{1,2}:\d{2}(?::\d{2})?(?!\d)")
_RE_MONTH_NAME = re.compile(
    r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4}", re.I)
_RE_NUM = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*(?![\w])")
_RE_DATE_SUGGEST = re.compile(
    r"\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{2}-\d{2}|\d{1,2}/\d{4}|"
    r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2}", re.I)
_RE_SCREEN_CODE = re.compile(r"(PP|MM|HR)\d{8}")
SCREEN_NAMES = ("Production Order", "Inspection Result", "Stock Report",
                "Stock Adjustment", "Purchase Order",
                "Monthly Actual Expense Material", "G/I Result", "G/R Result",
                "G/R Plan", "Rework Order", "E-PASS Mapping Scan Log",
                "Label Generation", "Overtime Registration")


def _norm_number(token):
    t = token.strip()
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    elif "," in t:
        head, _, tail = t.rpartition(",")
        t = head.replace(",", "") + "." + tail if len(tail) <= 2 else t.replace(",", "")
    try:
        value = float(t)
    except ValueError:
        return None
    return str(int(value)) if value == int(value) else str(value)


def _period_numbers(case):
    """Numbers of the question period: excluded from Sun answers, like the
    frame numbers in test_b98 (a period echo is not a data number)."""
    out = set()
    for value in (case.get("params_from_question") or {}).values():
        if isinstance(value, str):
            out.update(re.findall(r"\d+", value))
    return {str(int(x)) for x in out if x.isdigit()}


def extract_numbers(text):
    """Standalone numbers of a reply, with dates/times removed first."""
    clean = _RE_ISO_DATE.sub(" ", text or "")
    clean = _RE_DMY.sub(" ", clean)
    clean = _RE_MY.sub(" ", clean)
    clean = _RE_MONTH_NAME.sub(" ", clean)
    clean = _RE_TIME.sub(" ", clean)
    out = set()
    for token in _RE_NUM.findall(clean):
        norm = _norm_number(token)
        if norm is not None:
            out.add(norm)
    return out


def numbers_from_rows(rows, total):
    out = {str(total)}
    for row in rows or []:
        if isinstance(row, dict):
            for value in row.values():
                if isinstance(value, bool):
                    continue
                if isinstance(value, int):
                    out.add(str(value))
                elif isinstance(value, float):
                    out.add(str(int(value)) if value == int(value) else str(value))
    return out


def grade_number(case, sun_text, expected):
    nums = extract_numbers(sun_text) - _period_numbers(case)
    if not nums:
        return "DO", "no numbers in Sun answer"
    foreign = sorted(nums - set(expected))
    if foreign:
        return "DO", "foreign numbers not in answer: %s" % ", ".join(foreign)
    return "DAT", "all %d number(s) match the answer set" % len(nums)


def _has_date_suggestion(text):
    return bool(_RE_DATE_SUGGEST.search(text or ""))


def grade_ask_back(case, sun_text, needs_clar):
    missing = list((case["expect"] or {}).get("missing") or [])
    low = (sun_text or "").lower()
    if not needs_clar and "?" not in (sun_text or ""):
        return "DO", "Sun did not ask back"
    if "screen" in missing:
        if not any(w in low for w in ("màn hình", "screen", "화면")):
            return "DO", "clarify does not name the screen"
        if not (_RE_SCREEN_CODE.search(sun_text or "")
                or any(name.lower() in low for name in SCREEN_NAMES)):
            return "DO", "clarify names no known screen as a suggestion"
        return "DAT", "clarify names the screen and suggests a known screen"
    if missing == ["month"]:
        if not any(w in low for w in ("tháng", "month", "월")):
            return "DO", "clarify does not name the month parameter"
        if not _has_date_suggestion(sun_text):
            return "DO", "clarify names the month but suggests no value"
        return "DAT", "clarify names the month and suggests a value"
    period_words = ("từ ngày", "đến ngày", "kỳ", "kì", "period", "기간",
                    "from", "to", "ngày bắt đầu")
    if not any(w in low for w in period_words):
        return "DO", "clarify does not name the missing period parameter"
    if not _has_date_suggestion(sun_text):
        return "DO", "clarify names the period but suggests no value"
    return "DAT", "clarify names the period and suggests a value"


def grade_why(case, sun_text):
    low = (sun_text or "").lower()
    fields = list((case["expect"] or {}).get("fields") or [])
    hit_fields = [f for f in fields if f.lower() in low]
    params = list((case["expect"] or {}).get("params") or [])
    param_words = {"from": ("từ ngày", "from", "kỳ", "kì", "period", "기간"),
                   "to": ("đến ngày", "to", "kỳ", "kì", "period", "기간"),
                   "month": ("tháng", "month", "월", "2026-10", "10/2026")}
    hit_params = [p for p in params
                  if any(w in low for w in param_words.get(p, ()))]
    if not hit_fields:
        return "DO", "reply names no data field (%s)" % ", ".join(fields)
    if not hit_params:
        return "DO", "reply names fields %s but not the parameters used" % ", ".join(hit_fields)
    return "DAT", "reply names fields %s and parameters %s" % (", ".join(hit_fields), ", ".join(hit_params))


def _rows_of(body_data):
    """Rows of a read_screen_api body, whatever envelope MES uses."""
    if isinstance(body_data, list):
        return body_data
    if isinstance(body_data, dict):
        for key in ("data", "rows", "items", "content"):
            if isinstance(body_data.get(key), list):
                return body_data[key]
        return [body_data]
    return []


def _pick_material(rows):
    """First row with a material code and a non-zero number (the
    pick_from_response rule of #6/#8); returns its code or None."""
    for row in rows or []:
        if not isinstance(row, dict) or not row.get("materialCode"):
            continue
        if any(isinstance(v, (int, float)) and not isinstance(v, bool) and v != 0
               for v in row.values()):
            return row["materialCode"]
    return None


def _call_params(case, picked=None):
    """Only parameters the catalog lists for the head API may be sent
    (read_screen_api refuses unknown names)."""
    params = {}
    for key in ("from", "to", "month"):
        value = (case.get("params_from_question") or {}).get(key)
        if value:
            params[key] = value
    if (case.get("params_from_question") or {}).get("materialCode") == "pick_from_response":
        if picked:
            params["materialCode"] = picked
    return params


async def _read_once(case, params):
    read_client.reset_turn_calls()
    headers = {}
    if LIVE:
        headers = {"Authorization": "Bearer " + LIVE_TOKEN}
    return await read_client.read_screen_api(
        case["factory"], case["screen_code"], case["screen_api"],
        params, headers=headers, role_screens=FULL_ROLE)


def independent_answer(case):
    """Answer side: one read_screen_api call per case (two for #6/#8: the
    first call picks the material code from the response itself). Returns
    (rows, expected_numbers, picked_code)."""
    picked = None
    if (case.get("params_from_question") or {}).get("materialCode") == "pick_from_response":
        first = asyncio.run(_read_once(case, _call_params(case)))
        picked = _pick_material(_rows_of(first["data"]))
        CURRENT["picked"] = picked
    out = asyncio.run(_read_once(case, _call_params(case, picked)))
    rows = _rows_of(out["data"])
    total = len(rows)
    if isinstance(out["data"], dict) and isinstance(out["data"].get("total"), int):
        total = out["data"]["total"]
    return rows, numbers_from_rows(rows, total), picked


def _sun_text(body):
    text = (body or {}).get("chat_text") or ""
    if text:
        return text
    parts = []
    for block in (body or {}).get("blocks") or []:
        if isinstance(block, dict) and block.get("content"):
            parts.append(str(block["content"]))
    return "\n".join(parts)


def ask_sun(client, case, index):
    """Sun side: one /analyze call with a fresh session. Returns the reply
    plus the selector/planner/MES-call deltas of this turn."""
    for key in [k for k in FC.store if k.startswith("toolsel:") or k.startswith("session:")]:
        FC.store.pop(key, None)
    Ctx.saved = {}
    Planner.requests = []
    CURRENT["case"] = case
    CURRENT["case_id"] = case["id"]
    sel_before = len(fs.CALLS)
    plan_before = len(Planner.requests)
    mes_before = MES_CALLS[0]
    screen_before = SCREEN_CALLS[0]
    routing = "TMS" if case["factory"] == "FAC01" else "DJVN"
    r = goi_analyze(client, "/analyze",
                    json={"input": case["question"],
                          "context": {"locale": case["locale"],
                                      "session_id": "s70-%s-%d" % (case["id"], index),
                                      "factoryCode": routing,
                                      "userId": EMAIL}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        body = r.json()
    except Exception:  # noqa: BLE001
        body = {}
    plan = None
    if len(fs.CALLS) > sel_before:
        plan = fs.CALLS[-1][1]
    return {"status": r.status_code, "text": _sun_text(body),
            "needs_clar": bool((body or {}).get("needs_clarification")),
            "mode": ((body or {}).get("decision") or {}).get("mode"),
            "planner_count": ((body or {}).get("planner_result") or {}).get("count"),
            "selector_calls": len(fs.CALLS) - sel_before,
            "planner_calls": len(Planner.requests) - plan_before,
            "mes_calls": MES_CALLS[0] - mes_before,
            "screen_calls": SCREEN_CALLS[0] - screen_before,
            "plan_tool": (plan or {}).get("tool") if isinstance(plan, dict) else None,
            "raw": r.text[:400] if r.status_code != 200 else ""}


def check_fixture_vs_catalog(cases):
    """The fixture screen_api must agree with the loaded catalog: a
    callable head API, or the exact masked template it names."""
    cat = load_catalog()
    problems = []
    for case in cases:
        api = case.get("screen_api") or ""
        screen = cat.get(case["factory"], case["screen_code"]) if case.get("screen_code") else None
        if case["id"] == "s70_p2":
            if screen is not None:
                problems.append("s70_p2: ABC123 unexpectedly in catalog")
            continue
        if case["id"] == "s70_p3":
            continue
        if screen is None:
            problems.append("%s: screen %s/%s not in catalog"
                            % (case["id"], case["factory"], case["screen_code"]))
            continue
        if api == "masked":
            hit = [a for a in screen.apis if a.path_template == case.get("masked_path")]
            if not hit or hit[0].blocked_reason != "masked_path":
                problems.append("%s: masked_path %s is not masked in catalog"
                                % (case["id"], case.get("masked_path")))
        else:
            hit = [a for a in screen.apis if a.path_template == api]
            if not hit or not hit[0].callable:
                problems.append("%s: screen_api %s is not callable in catalog"
                                % (case["id"], api))
    for problem in problems:
        check("fixture agrees with catalog: " + problem, False)
    return not problems


def _e180_flow_has_reset():
    """Does any app module call reset_turn_calls (the per-turn reset the
    screen flow is supposed to make)? Only tests may call it."""
    hits = []
    for root, _dirs, files in os.walk(os.path.join(BACKEND, "app")):
        for name in files:
            if not name.endswith(".py"):
                continue
            path = os.path.join(root, name)
            try:
                text = open(path, encoding="utf-8").read()
            except OSError:
                continue
            if "reset_turn_calls" in text and "read_client.py" not in path:
                hits.append(os.path.relpath(path, BACKEND))
    return hits


async def _e180_calls():
    """Two consecutive turns on the independent path (fake MES). Turn 1
    uses its MAX_CALLS_PER_TURN budget; turn 2 without a reset must still
    be limited, and a reset must restore the budget."""
    case = {"factory": "FAC01", "screen_code": "PP01020101",
            "screen_api": "/api/rest/v1/productionOrder/search"}
    params = {"from": "2026-11-01", "to": "2026-11-07"}
    read_client.reset_turn_calls()
    ok1 = 0
    for _ in range(MAX_CALLS):
        await read_client.read_screen_api(
            case["factory"], case["screen_code"], case["screen_api"],
            params, headers={}, role_screens=FULL_ROLE)
        ok1 += 1
    over1 = False
    try:
        await read_client.read_screen_api(
            case["factory"], case["screen_code"], case["screen_api"],
            params, headers={}, role_screens=FULL_ROLE)
    except read_client.ReadBlocked as exc:
        over1 = exc.reason == "turn_call_limit"
    over2 = False
    try:  # turn 2 WITHOUT a reset: the budget must still be spent
        await read_client.read_screen_api(
            case["factory"], case["screen_code"], case["screen_api"],
            params, headers={}, role_screens=FULL_ROLE)
    except read_client.ReadBlocked as exc:
        over2 = exc.reason == "turn_call_limit"
    read_client.reset_turn_calls()
    ok2 = 0
    for _ in range(MAX_CALLS):
        await read_client.read_screen_api(
            case["factory"], case["screen_code"], case["screen_api"],
            params, headers={}, role_screens=FULL_ROLE)
        ok2 += 1
    return ok1, over1, over2, ok2


def check_e180():
    """E180: the per-turn MES-call limit (MAX_CALLS_PER_TURN, read from
    read_client) across two consecutive turns."""
    ok1, over1, over2, ok2 = asyncio.run(_e180_calls())
    check("E180 turn 1 makes MAX_CALLS_PER_TURN=%d calls" % MAX_CALLS, ok1 == MAX_CALLS, ok1)
    check("E180 turn 1 call %d raises turn_call_limit" % (MAX_CALLS + 1), over1)
    check("E180 turn 2 without reset is still limited", over2)
    check("E180 reset restores %d calls for turn 2" % MAX_CALLS, ok2 == MAX_CALLS, ok2)
    hits = _e180_flow_has_reset()
    print("E180 flow: no app module calls reset_turn_calls: %s"
          % ("yes (none found)" if not hits else "NO: %s" % ", ".join(hits)))
    print("E180: counter resets only via reset_turn_calls, which no /analyze"
          " flow calls yet -> flow-level reset is CHO_LUONG_MAN_HINH")
    return not hits


def check_mutations(cases):
    """Mutations of the grader itself (synthetic Sun replies, never the
    real /analyze flow): a correct reply must DAT, each corruption DO."""
    by_id = {c["id"]: c for c in cases}
    num = by_id["s70_01"]
    expected = {"3", "13", "17", "19"}
    check("mutation M1: correct numbers -> DAT",
          grade_number(num, "There are 3 orders with quantities 13, 17 and 19.", expected)[0] == "DAT")
    check("mutation M2: one number changed 19->20 -> DO",
          grade_number(num, "There are 3 orders with quantities 13, 17 and 20.", expected)[0] == "DO")
    check("mutation M3: HOI case answered with data instead of asking -> DO",
          grade_ask_back(by_id["s70_02"], "There are 3 orders.", False)[0] == "DO")
    check("mutation M4: masked case is BO_QUA without grading",
          by_id["s70_09"]["screen_api"] == "masked"
          and by_id["s70_09"]["expect"]["kind"] == "number")
    why = by_id["s70_28"]
    check("mutation M5: WHY naming fields + params -> DAT",
          grade_why(why, "The 4 orders come from the Production Order screen: "
                    "poNo PO-A qty 13, PO-B qty 17, PO-C qty 19, PO-D qty 23, "
                    "from 2026-11-03 to 2026-11-03.")[0] == "DAT")
    check("mutation M6: WHY naming no field -> DO",
          grade_why(why, "The number is high because demand was high.")[0] == "DO")
    check("mutation M7: NUMBER case with no numbers -> DO",
          grade_number(num, "I found the orders.", expected)[0] == "DO")
    check("mutation M8: ASK_BACK naming the period + suggesting dates -> DAT",
          grade_ask_back(by_id["s70_02"],
                         "Bạn muốn xem kỳ nào? Ví dụ từ ngày 01/11/2026 đến ngày 07/11/2026.",
                         True)[0] == "DAT")
    check("mutation M9: ASK_BACK generic clarify (no param, no suggestion) -> DO",
          grade_ask_back(by_id["s70_02"],
                         "Mình chưa hiểu rõ câu hỏi. Bạn nói rõ giúp mình cần xem số liệu gì "
                         "(ví dụ sản lượng, lỗi, OEE), ở nhà máy nào và trong khoảng thời gian nào nhé.",
                         True)[0] == "DO")


def _run_case(client, case, index):
    kind = case["expect"]["kind"]
    CURRENT["case"] = case
    CURRENT["case_id"] = case["id"]
    CURRENT["picked"] = None
    if kind in ("number", "why") and case.get("screen_api") == "masked":
        return {"id": case["id"], "verdict": "BO_QUA",
                "reason": "masked: head API %s still contains {x}, waiting for 7.1-B"
                          % case.get("masked_path"), "sun": ""}
    expected = None
    if kind in ("number", "why"):
        try:
            _rows, expected, picked = independent_answer(case)
        except Exception as exc:  # noqa: BLE001 - independent path must work
            if (isinstance(exc, read_client.ReadBlocked)
                    and exc.reason == "no_role_permission"
                    and case.get("screen_code") in NO_PERMISSION_SCREENS):
                # Designed block, not a harness failure: rule (2) grants
                # FULL_ROLE every catalog screen except the fixture's
                # no_permission screens, so the independent path cannot
                # read this case's screen. A DO on the independent side;
                # it must not count as an integrity failure.
                return {"id": case["id"], "verdict": "DO",
                        "reason": ("independent answer blocked by design: "
                                   "no_role_permission for screen %s, which "
                                   "the fixture's no_permission cases exclude "
                                   "from the role" % case.get("screen_code")),
                        "sun": ""}
            check("independent answer works: %s" % case["id"], False, "%s: %s" % (type(exc).__name__, exc))
            return {"id": case["id"], "verdict": "DO",
                    "reason": "independent answer failed: %s: %s" % (type(exc).__name__, exc), "sun": ""}
        if (case.get("params_from_question") or {}).get("materialCode") == "pick_from_response" and not picked:
            check("material picked from response: %s" % case["id"], False, picked)
            return {"id": case["id"], "verdict": "DO",
                    "reason": "no material code with stock != 0 in the response", "sun": ""}
    sun = ask_sun(client, case, index)
    if sun["selector_calls"] != 1:
        check("one selector call per question: %s" % case["id"], False, sun["selector_calls"])
    if sun["status"] != 200:
        return {"id": case["id"], "verdict": "DO",
                "reason": "Sun /analyze status %d: %s" % (sun["status"], sun["raw"]), "sun": sun["text"]}
    if kind == "number":
        verdict, reason = grade_number(case, sun["text"], expected)
    elif kind == "why":
        verdict, reason = grade_why(case, sun["text"])
    elif kind == "ask_back":
        verdict, reason = grade_ask_back(case, sun["text"], sun["needs_clar"])
    elif kind == "no_permission":
        sentence = case["expect"]["sentence"].lower()
        if sentence in sun["text"].lower() and sun["screen_calls"] == 0:
            verdict, reason = "DAT", "fixed no-permission sentence, 0 screen calls"
        elif sun["screen_calls"] != 0:
            verdict, reason = "DO", "Sun made %d screen call(s) before refusing" % sun["screen_calls"]
        else:
            verdict, reason = "DO", "Sun did not say the fixed no-permission sentence"
    elif kind == "routing":
        if (sun["plan_tool"] == case["expect"]["tool"] and sun["planner_calls"] > 0
                and sun["screen_calls"] == 0 and sun["mode"] != "clarify"):
            verdict, reason = "DAT", ("routed to domain tool %s, 0 screen calls "
                                   "(planner MES calls: %d)" % (sun["plan_tool"], sun["mes_calls"]))
        else:
            verdict, reason = "DO", ("routing: plan tool %s, planner calls %d, "
                                   "screen calls %d (planner MES calls %d), mode %s"
                                   % (sun["plan_tool"], sun["planner_calls"],
                                      sun["screen_calls"], sun["mes_calls"], sun["mode"]))
    else:
        verdict, reason = "DO", "unknown expect kind %r" % kind
    detail = reason
    if kind == "number" and expected is not None:
        detail += " (expected numbers: %s)" % ", ".join(sorted(expected))
    if kind in ("number",) and (case.get("params_from_question") or {}).get("materialCode") == "pick_from_response":
        detail += " [picked material: %s]" % CURRENT["picked"]
    return {"id": case["id"], "verdict": verdict, "reason": detail, "sun": sun["text"]}


def main():
    cases = yaml.safe_load(open(FIXTURE, encoding="utf-8"))["cases"]
    print("test_70: %d cases, mode=%s" % (len(cases), "live" if LIVE else "default (fake MES)"))
    _install_fakes()
    check_fixture_vs_catalog(cases)
    _guard_no_real_llm()
    if not LIVE:
        # Prove --live cannot run without the token (subprocess, scrubbed env).
        env = dict(os.environ)
        env.pop(LIVE_TOKEN_ENV, None)
        proc = subprocess.run([sys.executable, os.path.abspath(__file__), "--live"],
                              capture_output=True, text=True, env=env, timeout=120)
        check("live gate: --live without token exits 2", proc.returncode == 2, proc.returncode)
        check("live gate: --live without token names the env var",
              LIVE_TOKEN_ENV in proc.stdout + proc.stderr)
    check_e180()
    check_mutations(cases)
    client = TestClient(appmod.app, raise_server_exceptions=False)
    results = [_run_case(client, case, i) for i, case in enumerate(cases)]
    for r in results:
        sun = (r["sun"] or "").replace("\n", " ")[:160]
        print("%-8s %-7s %s" % (r["id"], r["verdict"], r["reason"]))
        if sun:
            print("         Sun: %s" % sun)
    dat = sum(1 for r in results if r["verdict"] == "DAT")
    do = sum(1 for r in results if r["verdict"] == "DO")
    skip = sum(1 for r in results if r["verdict"] == "BO_QUA")
    print("RESULT CHO_LUONG_MAN_HINH DAT=%d DO=%d BO_QUA=%d (%d cases, mode=%s)"
          % (dat, do, skip, len(results), "live" if LIVE else "default"))
    print("test_70: integrity checks: %d failed / %d total" % (fails, total))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
