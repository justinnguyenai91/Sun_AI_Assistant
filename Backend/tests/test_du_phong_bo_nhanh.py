# -*- coding: utf-8 -*-
"""GS E525/E312: the raw-text routing fallback is removed.

app._dinh_tuyen_du_phong (with _tro_bang_cu / _followup_without_llm reading the
raw question) is gone. Routing now follows the ticket only:
  - no ticket (the selector failed) -> the 1B.6 branch answers llm_busy from
    select_failure, 0 planner calls, 0 MES calls;
  - a data ticket -> planner; a chat ticket -> chat; an about_result ticket
    with a table on screen -> about_result;
  - a question that mentions the table above / asks "what about X" but has NO
    ticket still gets llm_busy (proof the raw text is no longer read).
Static checks pin that app.py defines no fallback and that the only remaining
_followup_without_llm call is the rewriter allow_local decision.

The /analyze harness (fake Groq / planner / Redis) is reused from
test_dinh_tuyen_chung.py, the same way test_b65_4c.py reuses it. The cut
package lacks app/ai/groq_keys.py: run via the out-of-tree stub
/tmp/run_stub_groq.py (registers a fake groq_keys, never committed).

Run: python tests/test_du_phong_bo_nhanh.py (from Backend). 0 LLM, 0 MES.
"""
import copy
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
CUT = SRC.index("logging.disable(logging.NOTSET)")
NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:CUT], "test_dinh_tuyen_chung(head)", "exec"), NS)  # noqa: S102

install = NS["install"]
restore = NS["restore"]
TestClient = NS["TestClient"]
appmod = NS["appmod"]
Planner = NS["Planner"]
Dem = NS["Dem"]
BatLog = NS["BatLog"]
FC = NS["FC"]
Ctx = NS["Ctx"]
Groq = NS["Groq"]
_phieu = NS["_phieu"]
goi_analyze = NS["goi_analyze"]
API_KEY = NS["API_KEY"]
dt = NS["dt"]
NC_SX = NS["NC_SX"]

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def ask_loc(client, text, plan, sid, locale="vi", saved=None, bang=None):
    Groq.plan = _phieu(text, plan)
    for k in [k for k in FC.store if k.startswith("toolsel:") or k.startswith("session:")]:
        FC.store.pop(k, None)
    if bang is not None:
        FC.store["session:%s:last_result" % sid] = copy.deepcopy(bang)
    Ctx.saved = dict(saved or {})
    Planner.requests = []
    Dem.route = Dem.about = Dem.mes = 0
    BatLog.dong = []
    r = goi_analyze(client, "/analyze",
                    json={"input": text, "context": {"mesToken": "token-test-b111-gia",
                                                    "locale": locale, "session_id": sid,
                                                    "factoryCode": "TMS"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {}


def _intent(b):
    return (b or {}).get("intent") or {}

BANG = [{"lineCode": "MO01", "totalPlanQty": 100, "totalActualQty": 82, "plan_attainment_percent": 82.0},
        {"lineCode": "CA01", "totalPlanQty": 100, "totalActualQty": 93, "plan_attainment_percent": 93.0}]
NC_BANG = dict(NC_SX, last_group_by=["line"])
DATA = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS", "group_by": ["line"]}}

# Per-locale questions. Korean is written with \u escapes (file rule).
Q_DATA = {"vi": "sản lượng TMS hôm nay", "en": "TMS output today",
          "ko": "\uc624\ub298 TMS \uc0dd\uc0b0\ub7c9"}
Q_PLAIN = {"vi": "sản lượng TMS hôm qua", "en": "TMS output yesterday",
           "ko": "\uc5b4\uc81c TMS \uc0dd\uc0b0\ub7c9"}
Q_BAIT = {"vi": "trong bảng trên, line nào cao nhất?", "en": "which line is highest in the table above?",
          "ko": "\uc704 \ud45c\uc5d0\uc11c \uc5b4\ub290 \ub77c\uc778\uc774 \uac00\uc7a5 \ub192\uc544\uc694?"}
Q_CHAT = {"vi": "cảm ơn nhé", "en": "thank you", "ko": "\uac10\uc0ac\ud569\ub2c8\ub2e4"}
Q_ABOUT = {"vi": "line nào thấp nhất?", "en": "which line is the lowest?",
           "ko": "\uc5b4\ub290 \ub77c\uc778\uc774 \uac00\uc7a5 \ub0ae\uc544\uc694?"}


def phan_tinh():
    src = open(os.path.join(HERE, "..", "app", "app.py"), encoding="utf-8").read()
    check("S1 no fallback function defined", "def _dinh_tuyen_du_phong" not in src
          and not hasattr(appmod, "_dinh_tuyen_du_phong"))
    check("S2 no _tro_bang_cu left", "def _tro_bang_cu" not in src and "_tro_bang_cu(" not in src
          and "_TRO_BANG_CU_RE =" not in src and not hasattr(appmod, "_tro_bang_cu"))
    goi_fw = [ln for ln in src.splitlines() if "_followup_without_llm(" in ln
              and "def _followup_without_llm" not in ln]
    check("S3 _followup_without_llm( only at the rewriter allow_local call (%d)" % len(goi_fw),
          len(goi_fw) == 1 and "allow_local" in goi_fw[0])
    for loc, q in (("vi", Q_BAIT["vi"]), ("vi2", "thế còn TMS thì sao?"),
                   ("en", Q_BAIT["en"]), ("ko", Q_BAIT["ko"])):
        r = dt.dinh_tuyen(q, None, {"rewrite_meta": {"kind": "question_about_result"},
                                    "needs_rewriter_ok": True})
        check("S4 no ticket + bait text (%s) -> tuyen None" % loc, r["tuyen"] is None)


def phan_analyze():
    c = TestClient(appmod.app, raise_server_exceptions=False)
    for loc in ("vi", "en", "ko"):
        code, b = ask_loc(c, Q_PLAIN[loc], None, "dp-none-" + loc, locale=loc)
        check("A1 no ticket -> llm_busy, 0 planner, 0 MES (%s: %s %s)" % (loc, code, _intent(b)),
              code == 200 and _intent(b).get("source") == "llm_busy"
              and not Planner.requests and Dem.mes == 0 and Dem.about == 0)
        code, b = ask_loc(c, Q_BAIT[loc], None, "dp-bait-" + loc, locale=loc,
                          saved=NC_BANG, bang=BANG)
        check("A2 bait text, no ticket -> still llm_busy (%s: %s %s)" % (loc, code, _intent(b)),
              code == 200 and _intent(b).get("source") == "llm_busy"
              and not Planner.requests and Dem.mes == 0 and Dem.about == 0)
        code, b = ask_loc(c, Q_DATA[loc], dict(DATA), "dp-data-" + loc, locale=loc, saved=NC_SX)
        check("A3 data ticket -> planner (%s: %s)" % (loc, code),
              code == 200 and len(Planner.requests) >= 1)
        code, b = ask_loc(c, Q_CHAT[loc], {"kind": "chat"}, "dp-chat-" + loc, locale=loc)
        check("A4 chat ticket -> chat (%s: %s %s)" % (loc, code, _intent(b)),
              code == 200 and not Planner.requests and _intent(b).get("tuyen") == "chat")
        code, b = ask_loc(c, Q_ABOUT[loc], {"kind": "about_result"}, "dp-about-" + loc,
                          locale=loc, saved=NC_BANG, bang=BANG)
        check("A5 about_result ticket + table -> about_result (%s: %s %s)" % (loc, code, _intent(b)),
              code == 200 and not Planner.requests and Dem.about == 1
              and _intent(b).get("tuyen") == "about_result")
    code, b = ask_loc(c, "thế còn TMS thì sao?", None, "dp-bait-vi2", saved=NC_BANG, bang=BANG)
    check("A6 'con X thi sao', no ticket -> llm_busy (%s %s)" % (code, _intent(b)),
          code == 200 and _intent(b).get("source") == "llm_busy"
          and not Planner.requests and Dem.mes == 0 and Dem.about == 0)


import io as _io  # noqa: E402
import logging  # noqa: E402

sys.stdout = _io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8") if not isinstance(sys.stdout, _io.TextIOWrapper) else sys.stdout
logging.disable(logging.NOTSET)
logging.getLogger().addHandler(BatLog())
logging.getLogger().setLevel(logging.INFO)
install()
try:
    phan_tinh()
    phan_analyze()
finally:
    restore()
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
