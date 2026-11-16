# -*- coding: utf-8 -*-
"""KHOAN-L5-APP-TRUYEN-MISSING-V1: the clarify branch of /analyze must pass
this turn's missing_phrases to ask_back_reply.compose.

Through a real /analyze with a fake selector (clarify plans scripted per
case, as the selector returns them) and a fake context manager whose
history holds one same-day ask-back turn missing ["may"].

The current turn's frame carries its own metric (oee: a new question) but
no machine object, so the frame fallback in _unresolved_phrases cannot
supply the phrase: only the explicit missing_phrases dict can name this
turn's missing phrase in the ask-back sentence.

Cases (expectations from the task brief, not from product tables):
  A  clarify with missing_phrases {"may": "1 may o line CA01"} -> the
     reply names that phrase (ask_back_khong_tim_thay) and the current
     turn, never the old question;
  B  clarify without missing_phrases -> the reply is byte-identical to
     compose() called without it (the pre-fix behaviour);
  C  clarify with missing_phrases {} or a non-dict value -> same as B;
  D  case A in English.
Mutation: not passing missing_phrases in app.py turns A and D red.
Run: python tests/test_l5_clarify_missing_phrases.py (from Backend).
On the cut package (app/ai/groq_keys.py absent) run it through the stub:
python3 /tmp/run_stub_groq.py tests/test_l5_clarify_missing_phrases.py
Last line "DAT - 0 loi / N ca"."""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-l5-missing"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "PORT": "8000",
    "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DW_READ_ENABLED": "false", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b:x@127.0.0.1:1/khong_co",
    "GROQ_API_KEYS": "gsk_fake_l5_missing",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-gia.invalid"}),
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
}
os.environ.update(ENV)

from fastapi.testclient import TestClient  # noqa: E402
from _goi_analyze import goi_analyze  # noqa: E402
import app.app as appmod  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.planner import ask_back_reply as abr  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner import turn_record as tr  # noqa: E402

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


TODAY = tr.today_vn()
OLD_Q = "san luong line BA01 hom qua"
HISTORY = [{"question": OLD_Q, "answer": {"turn_record": {
    "question_type": "ask_back", "asked_back_missing": ["may"], "day": TODAY}}}]
FRAME = {"tham_chieu_cau_truoc": False, "chi_so": ["oee"],
         "chua_hieu": [{"nguyen_van": "oee hom nay", "loai": "chi_so"}]}


class FakeCtx:
    async def get_or_create_conversation(self, **kw):
        return 1

    async def get_context(self, session_id, *a, **k):
        return {}

    async def update_context(self, session_id, updates=None, *a, **k):
        return None

    async def save_message(self, **kw):
        return None

    async def recent_turns(self, session_id, user_id=None, limit=3, *a, **k):
        return [dict(t) for t in HISTORY]


PLAN = {"plan": None, "frame": FRAME}


async def fake_select(user_input, ctx, locale="vi"):
    ts._khung_luot.set(PLAN["frame"])
    return PLAN["plan"]


async def _no_prior_table(session_id, token):
    return False


REAL_CTX = appmod.context_manager
REAL_SELECT = ts.select
REAL_PRIOR = tr.has_prior_table
appmod.context_manager = FakeCtx()
ts.select = fake_select
tr.has_prior_table = _no_prior_table
client = TestClient(appmod.app)


def ask(plan, locale="vi", session="s-l5-missing", text="dem serial 1 may hom nay", frame=None):
    PLAN["plan"] = plan
    PLAN["frame"] = frame if frame is not None else FRAME
    r = goi_analyze(client, "/analyze", json={"input": text,
                   "context": {"locale": locale, "factoryCode": "TMS", "session_id": session}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {"raw": r.text[:300]}

# A: the ask-back names this turn's missing phrase, not the old question.
code, js = ask({"kind": "clarify", "missing": ["may"],
                "missing_phrases": {"may": "1 may o line CA01"}})
txt = str(js.get("chat_text") or "")
check("A_http_200", code == 200, "%s %s" % (code, str(js)[:300]))
check("A_needs_clarification", js.get("needs_clarification") is True, str(js)[:300])
check("A_missing_field", js.get("missing") == ["may"], str(js.get("missing")))
check("A_names_current_phrase", ktl.cau("ask_back_khong_tim_thay", "vi", cum="1 may o line CA01") in txt, txt)
check("A_about_current_turn", "oee hom nay" in txt, txt)
check("A_no_old_question", OLD_Q not in txt, txt)

# B: no missing_phrases -> byte-identical to compose() without the argument.
code, js = ask({"kind": "clarify", "missing": ["may"]}, session="s-l5-missing-b")
txt_b = str(js.get("chat_text") or "")
check("B_http_200", code == 200, "%s %s" % (code, str(js)[:300]))
check("B_same_as_no_arg", txt_b == abr.compose("vi", FRAME, HISTORY), txt_b)
check("B_no_not_found", ktl.cau("ask_back_khong_tim_thay", "vi", cum="1 may o line CA01") not in txt_b, txt_b)

# C: empty dict / non-dict missing_phrases -> same as B.
for tag, val in (("C_empty_dict", {}), ("C_string", "1 may o line CA01"), ("C_list", ["may"])):
    code, js = ask({"kind": "clarify", "missing": ["may"], "missing_phrases": val},
                   session="s-l5-missing-" + tag)
    txt_c = str(js.get("chat_text") or "")
    check(tag + "_same_as_no_arg", code == 200 and txt_c == abr.compose("vi", FRAME, HISTORY), txt_c)

# D: English (the question itself is English, so the app answers in English).
FRAME_EN = {"tham_chieu_cau_truoc": False, "chi_so": ["oee"],
            "chua_hieu": [{"nguyen_van": "oee today", "loai": "chi_so"}]}
code, js = ask({"kind": "clarify", "missing": ["may"],
                "missing_phrases": {"may": "one machine on line CA01"}}, locale="en", session="s-l5-missing-en",
                text="count serials for one machine today", frame=FRAME_EN)
txt_d = str(js.get("chat_text") or "")
check("D_names_current_phrase", code == 200 and ktl.cau("ask_back_khong_tim_thay", "en", cum="one machine on line CA01") in txt_d, txt_d)
check("D_about_current_turn", "oee today" in txt_d, txt_d)
check("D_no_old_question", OLD_Q not in txt_d, txt_d)

appmod.context_manager = REAL_CTX
ts.select = REAL_SELECT
tr.has_prior_table = REAL_PRIOR
print("DAT - 0 loi / %d ca" % CA[0] if not LOI else "CO LOI - %d loi / %d ca: %s" % (len(LOI), CA[0], LOI))
