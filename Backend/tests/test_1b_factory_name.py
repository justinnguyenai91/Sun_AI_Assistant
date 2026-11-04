# -*- coding: utf-8 -*-
"""STT 9 (supervisor 04/11): a factory NAME written by the model is resolved, never silently dropped.

_validate kept args.factory only when it was a configured key; "DJVN" / "nhà máy TMS" in a deployment
whose keys are FAC01 / DJVN1 was dropped and the session factory taken -> a DJVN question got TMS numbers.
Fix: _factory_from_llm resolves the name through the one factory source; unknown -> ask back.

Production keys: TMS / DJVN route to production MES, FAC01 / DJVN1 to the test MES (deploy env), so a
production deployment must keep "DJVN" as written and never turn it into "DJVN1".

Zero Groq / MES / DB / Redis; URLs are fake 127.0.0.1 strings, nothing is called.
Cases:
  P1 production keys: "DJVN" / "TMS" kept as written (never mapped to the test keys)
  P2 production keys: "nhà máy DJVN" -> DJVN
  T1 test-only keys (FAC01 / DJVN1): "DJVN" -> DJVN1, "TMS" -> FAC01
  T2 test-only keys: "nhà máy TMS" -> FAC01
  U1 unknown name -> missing factory, no args.factory, session factory NOT used (both key sets)
  U2 no factory from the model -> session factory as before
  U3 configured key -> kept as before
  S1 several factories in one value -> no pick, no ask (multi-factory branch decides)
  E1 _validate on the reported turn "vậy lịch bảo trì tuần này ở nhà máy DJVN" with session TMS -> DJVN
  K1 routing prompt names every live factory (from factory_registry.LIVE_MAP), names only, no API code and says a factory name is never
     a model / line code (supervisor 04/11 L0: Haiku put "DJVN" in filters.model); a factory added to LIVE_MAP
     shows up without editing the prompt
  F1 args.factory empty but the frame names one factory (nha_may_nguyen_van "nhà máy DJVN", Haiku L0 04/11) ->
     that factory (DJVN on production keys, DJVN1 on test-only keys), never the session factory
  F2 frame factory list / same factory already set / unknown frame name / kind chat -> left as is
  F3 typed name this turn beats a context factory: "thế còn TMS ?" after DJVN, "DJVN thì sao ?" after TMS, args {}
     or {"group_by": []} + nha_may_nguyen_van (supervisor 04/11 13:4x); other args kept
  F4 the question names two factories ("sản lượng DJVN so với TMS") or no question -> args.factory kept (R-1BH5 q2)
  O1 the prompt sends an object no tool describes (purchase order) to chat, not to a look-alike tool
  C1 a factory name in args.model / line / equipment moves to factory (kept if set); "TMS100" stays a model
  H1 the prompt says hien_thi has no default (Haiku filled bieu_do=bar on greetings -> chart answers)
  M  mutation: unknown / name -> session factory (old behaviour) -> T1 / U1 / E1 go red
Run: python tests/test_1b_factory_name.py (from Backend, venv python). Last line "DAT — 0 loi / N ca"."""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

os.environ.update({
    "BACKEND": "groq", "API_KEYS": "test-key-fn", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false", "GROQ_API_KEYS": "gsk_fake_fn",
})
for k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL")]:
    os.environ.pop(k, None)

from app.planner import scope_filters as sf  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

ERRORS = []
COUNT = [0]

PROD_KEYS = {"TMS": "http://127.0.0.1:9/p1", "FAC01_PROD": "http://127.0.0.1:9/p1",
             "DJVN": "http://127.0.0.1:9/p2", "DJVN1_PROD": "http://127.0.0.1:9/p2",
             "FAC01": "http://127.0.0.1:9/t1", "DJVN1": "http://127.0.0.1:9/t2"}
TEST_KEYS = {"FAC01": "http://127.0.0.1:9/t1", "DJVN1": "http://127.0.0.1:9/t2"}


def check(name, ok, detail=""):
    COUNT[0] += 1
    if not ok:
        ERRORS.append(name)
        print("SAI %s %s" % (name, detail))


def use_keys(keys):
    os.environ["MES_FACTORY_BASE_URLS"] = json.dumps(keys)
    sf._FACTORY_CACHE = None


def validate(fac, session, text="lịch bảo trì tuần này"):
    args = {"from": "2026-11-02", "to": "2026-11-08"}
    if fac is not None:
        args["factory"] = fac
    return ts._validate({"kind": "data", "tool": "bao_tri", "args": args}, {"factory_code": session}) or {}


def fac_of(plan):
    return (plan.get("args") or {}).get("factory")


def run_cases(tag):
    got = {}
    use_keys(PROD_KEYS)
    got["P1_djvn"] = fac_of(validate("DJVN", "TMS"))
    got["P1_tms"] = fac_of(validate("TMS", "DJVN"))
    got["P2"] = fac_of(validate("nhà máy DJVN", "TMS"))
    p = validate("Dongjin Vietnam", "TMS")
    got["U1_prod"] = (fac_of(p), p.get("missing"))
    got["U2_prod"] = fac_of(validate(None, "TMS"))
    got["U3_prod"] = fac_of(validate("DJVN1", "TMS"))
    got["E1"] = fac_of(validate("DJVN", "TMS", "vậy lịch bảo trì tuần này ở nhà máy DJVN"))
    use_keys(TEST_KEYS)
    got["T1_djvn"] = fac_of(validate("DJVN", "FAC01"))
    got["T1_tms"] = fac_of(validate("TMS", "DJVN1"))
    got["T2"] = fac_of(validate("nhà máy TMS", "DJVN1"))
    p = validate("Dongjin Vietnam", "FAC01")
    got["U1_test"] = (fac_of(p), p.get("missing"))
    got["U2_test"] = fac_of(validate(None, "FAC01"))
    got["U3_test"] = fac_of(validate("DJVN1", "FAC01"))
    return got


WANT = {"P1_djvn": "DJVN", "P1_tms": "TMS", "P2": "DJVN", "U1_prod": (None, ["factory"]), "U2_prod": "TMS",
        "U3_prod": "DJVN1", "E1": "DJVN", "T1_djvn": "DJVN1", "T1_tms": "FAC01", "T2": "FAC01",
        "U1_test": (None, ["factory"]), "U2_test": "FAC01", "U3_test": "DJVN1"}

got = run_cases("fix")
for name, want in WANT.items():
    check(name, got[name] == want, "got %r want %r" % (got[name], want))

# P1 no production -> test mapping on its own, for every name the registry knows
use_keys(PROD_KEYS)
check("P1_never_test_key", all(ts._factory_from_llm(n)[0] == n for n in ("TMS", "DJVN")),
      str([ts._factory_from_llm(n) for n in ("TMS", "DJVN")]))
check("U1_non_string", ts._factory_from_llm(7) == ("", False) and ts._factory_from_llm(None) == ("", False))
# S1 several factories in one value: no pick, no ask here (multi-factory branch decides, old behaviour)
check("S1_several", ts._factory_from_llm("TMS, DJVN") == ("", False), str(ts._factory_from_llm("TMS, DJVN")))

# K1 the routing prompt teaches the factory names
from app.planner import factory_registry as fr  # noqa: E402

prompt = "\n".join(m.get("content", "") for m in ts._build_messages("DJVN thì sao ?", {"factory_code": "TMS"}, "vi")
                    if m.get("role") == "system")
check("K1_names_listed", all(n in prompt for n in fr.LIVE_MAP), prompt[:200])
check("K1_no_api_codes", not any(("ma %s" % a) in ts._factory_rule() or a in ts._factory_rule() for a in fr.LIVE_MAP.values()),
      ts._factory_rule()[:200])
check("K1_never_model", "KHONG BAO GIO la ma model / line" in prompt and "khong dua vao filters" in prompt)
_live = dict(fr.LIVE_MAP)
fr.LIVE_MAP["HNX"] = "HNX1"
check("K1_registry_driven", "HNX" in ts._factory_rule() and "HNX1" not in ts._factory_rule(), ts._factory_rule()[:120])
fr.LIVE_MAP.clear()
fr.LIVE_MAP.update(_live)

# F1 / F2 frame factory when args.factory is empty
def via_frame(obj, khung, session, question=None):
    if question is None and isinstance(khung, dict) and isinstance(khung.get("nha_may_nguyen_van"), str):
        question = "thế còn %s ?" % khung["nha_may_nguyen_van"]
    return ts._validate(ts._factory_from_frame(obj, khung, question), {"factory_code": session}) or {}


EMPTY = {"kind": "data", "tool": "bao_tri", "args": {}}
FRAME = {"nha_may_nguyen_van": "nhà máy DJVN"}
use_keys(PROD_KEYS)
check("F1_prod", fac_of(via_frame(dict(EMPTY), FRAME, "TMS")) == "DJVN", str(via_frame(dict(EMPTY), FRAME, "TMS")))
check("F1_unknown_asks", via_frame(dict(EMPTY), {"nha_may_nguyen_van": "nhà máy Hà Nội"}, "TMS").get("missing")
      == ["factory"])
use_keys(TEST_KEYS)
check("F1_test", fac_of(via_frame(dict(EMPTY), FRAME, "FAC01")) == "DJVN1")
use_keys(PROD_KEYS)
lst = {"nha_may_nguyen_van": ["TMS", "DJVN"]}
check("F2_list_untouched", ts._factory_from_frame(dict(EMPTY), lst) == EMPTY)
set_ = {"kind": "data", "tool": "bao_tri", "args": {"factory": "DJVN"}}
check("F2_same_untouched", ts._factory_from_frame(dict(set_), FRAME) == set_)
check("F2_unknown_name_keeps_set", ts._factory_from_frame(dict(set_), {"nha_may_nguyen_van": "nhà máy Hà Nội"}) == set_)

# F3 the turn's typed name beats a context factory (supervisor 04/11 13:4x L0 turns)
after_djvn = {"kind": "data", "tool": "san_luong", "args": {"factory": "DJVN", "group_by": ["line"]}}
p = via_frame(dict(after_djvn), {"nha_may_nguyen_van": "TMS"}, "DJVN")
check("F3_tms_after_djvn", fac_of(p) == "TMS" and (p.get("args") or {}).get("group_by") == ["line"], str(p))
check("F3_djvn_after_tms", fac_of(via_frame({"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}},
                                            {"nha_may_nguyen_van": "DJVN"}, "TMS")) == "DJVN")
for a in ({}, {"group_by": []}):
    check("F3_empty_args_%d" % len(a), fac_of(via_frame({"kind": "data", "tool": "san_luong", "args": dict(a)},
                                                        {"nha_may_nguyen_van": "TMS"}, "DJVN")) == "TMS")
cmp_ = {"kind": "data", "tool": "san_luong", "args": {"factory": "DJVN"}}
check("F4_compare_keeps_subject", fac_of(via_frame(dict(cmp_), {"nha_may_nguyen_van": "TMS"}, "TMS",
                                                   "sản lượng DJVN so với TMS")) == "DJVN")
check("F4_no_question_no_override", ts._factory_from_frame(dict(cmp_), {"nha_may_nguyen_van": "TMS"}) == cmp_)
use_keys(TEST_KEYS)
check("F3_test_keys", fac_of(via_frame({"kind": "data", "tool": "san_luong", "args": {"factory": "DJVN1"}},
                                       {"nha_may_nguyen_van": "TMS"}, "DJVN1")) == "FAC01")
use_keys(PROD_KEYS)
check("F2_chat_untouched", ts._factory_from_frame({"kind": "chat"}, FRAME) == {"kind": "chat"})
check("F2_no_frame", ts._factory_from_frame(dict(EMPTY), None) == EMPTY)

# O1 an object no tool describes goes to chat, never to a look-alike tool (L0 "purchase order cua TMS" -> san_luong)
# 1B-G1 removed the hand-written purchase-order line (purchase = nhap_kho default purchase, tools.yaml desc)
check("O1_no_lookalike_tool", "purchase order" not in ts._RULES and "kind=chat, KHONG doi sang" in ts._RULES)

# C1 a factory name the model put in args.model / line / equipment becomes the factory (MUSE-R-1BH4 q2)
use_keys(PROD_KEYS)
p = ts._validate({"kind": "data", "tool": "bao_tri", "args": {"model": "DJVN"}}, {"factory_code": "TMS"}) or {}
check("C1_model_name_to_factory", fac_of(p) == "DJVN" and "model" not in p.get("args", {}), str(p))
p = ts._validate({"kind": "data", "tool": "bao_tri", "args": {"factory": "TMS", "line": "DJVN"}}, {"factory_code": "TMS"}) or {}
check("C1_set_factory_kept", fac_of(p) == "TMS" and "line" not in p.get("args", {}), str(p))
p = ts._validate({"kind": "data", "tool": "bao_tri", "args": {"model": "TMS100"}}, {"factory_code": "DJVN"}) or {}
check("C1_real_code_kept", fac_of(p) == "DJVN" and p.get("args", {}).get("model") == "TMS100", str(p))

# H1 hien_thi has no default
check("H1_no_default_display", "KHONG co gia tri mac dinh" in ts._RULES_KHUNG and "BO HAN truong hien_thi"
      in ts._RULES_KHUNG)

# M mutation: the old rule (not a configured key -> dropped, session factory used)
_real = ts._factory_from_llm
ts._factory_from_llm = lambda raw: ((str(raw).strip().upper(), False) if sf.is_factory_code(str(raw or "").strip().upper())
                                    else ("", False))
mut = run_cases("mutation")
ts._factory_from_llm = _real
check("M", mut["T1_djvn"] != "DJVN1" and mut["U1_prod"] != (None, ["factory"]) and mut["U1_test"] != (None, ["factory"]),
      "mutation not caught: %s" % {k: mut[k] for k in ("T1_djvn", "U1_prod", "U1_test")})

os.environ.pop("MES_FACTORY_BASE_URLS", None)
sf._FACTORY_CACHE = None
print("%s — %d loi / %d ca" % ("DAT" if not ERRORS else "HONG", len(ERRORS), COUNT[0]))
sys.exit(1 if ERRORS else 0)
