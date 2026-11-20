# -*- coding: utf-8 -*-
"""KHOAN-E784-M4-TRANG-THAI-KHONG-KY-V1 (M4): a current-state metric needs
no period.

Brief (GS E784): a question asking for purchase receipts not yet
received, with no period stated, is a current state. The LLM ticket is
right: cong_cu=nhap_kho, chi_so=[unreceived_docs],
thoi_gian.kieu=khong_co. The old gate asked the period because the
entity goods_receipt is period-bound. The fix is metric-level: only
metrics.unreceived_docs is period_optional in ontology.yaml, read
through the domain registry like the entity flag.

Scope (decided): planned documents up to today still not received.
The executed scope is the existing default window (first day of the
current month to today, gio_vn.ky_mac_dinh), already used by
_ensure_time_range and by wh_service when from/to are missing; the
/analyze frame line states it. Plans before the 1st of the current
month fall outside that default window (CAN-S2: no configured earlier
'from' exists, and none is invented).

Expectations are written from the brief, not from product tables.
Run (from Backend): python3 tests/test_e784_trang_thai_khong_ky.py
(the /analyze part needs the usual groq_keys stub of the cut package,
like test_ton_khong_ky.py). 0 Groq / MES / Redis / DB real.
"""

import copy
import json
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.path.insert(0, HERE)

API_KEY = "khoa-thu-mhm-p4p5"  # phai khop key cua _mhm_p4p5_lib (hoi gui Bearer key nay)
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok-e784-gia", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://e784:x@127.0.0.1:1/khong_co",
}
os.environ.update(ENV)

logging.disable(logging.CRITICAL)

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:500],))


# ------------------------------------------------------------------ A. gate
try:
    import app.app as appmod
    from app.dw import gio_vn
    from app.planner import decision_engine as DE
    from app.planner import tool_selector as _ts
    from app.planner.domain_registry import get_registry
    from app.planner.multi_metric import plan_metrics
    _ERR = None
except Exception as e:  # noqa: BLE001
    appmod, _ERR = None, repr(e)
check("setup: app + planner import", _ERR is None, _ERR)

if appmod is not None:
    q = appmod._needs_period_question

    def plan_gate(metrics, kieu="khong_co", tool="nhap_kho", entity="goods_receipt"):
        khung = {"thoi_gian": {"kieu": kieu}, "chi_so": list(metrics)}
        return {"kind": "data", "tool": tool, "entity": entity, "args": {}, "khung": khung}

    check("A unreceived_docs khong_co -> khong hoi",
          q(plan_gate(["unreceived_docs"]), {}, time_result={}) is False)
    check("A plan_qty khong_co -> van hoi",
          q(plan_gate(["plan_qty"]), {}, time_result={}) is True)
    check("A [unreceived_docs, plan_qty] khong_co -> van hoi",
          q(plan_gate(["unreceived_docs", "plan_qty"]), {}, time_result={}) is True)
    check("A unreceived_docs khong_ro -> van hoi",
          q(plan_gate(["unreceived_docs"], kieu="khong_ro"), {}, time_result={}) is True)
    check("A unreceived_docs thoi_gian thieu -> van hoi",
          q({"kind": "data", "tool": "nhap_kho", "entity": "goods_receipt",
             "args": {}, "khung": {"chi_so": ["unreceived_docs"]}}, {}, time_result={}) is True)
    check("A ton khong_co -> khong hoi (nhu cu)",
          q(plan_gate([], tool="ton_kho", entity="inventory"), {}, time_result={}) is False)
    check("A unreceived_docs co from/to -> khong hoi",
          q({"kind": "data", "tool": "nhap_kho", "entity": "goods_receipt",
             "args": {"from": "2026-10-01", "to": "2026-10-21"},
             "khung": {"thoi_gian": {"kieu": "khong_co"}, "chi_so": ["unreceived_docs"]}},
            {}, time_result={}) is False)
    check("A metric set doc dung: unreceived_docs period_optional",
          "unreceived_docs" in appmod._PERIOD_OPTIONAL_METRICS
          and "plan_qty" not in appmod._PERIOD_OPTIONAL_METRICS,
          appmod._PERIOD_OPTIONAL_METRICS)

    dau, hn = gio_vn.ky_mac_dinh()
    p_gr = DE._ensure_time_range({"entity": "goods_receipt", "filters": {"factoryCode": "TMS"}})
    check("A _ensure nhap_kho khong ky -> van mac dinh thang-toi-nay",
          p_gr["filters"].get("from") == dau.isoformat()
          and p_gr["filters"].get("to") == hn.isoformat()
          and p_gr.get("time_defaulted") == {"from": dau.isoformat(), "to": hn.isoformat()}, p_gr)

    ONTOLOGY = copy.deepcopy(get_registry()._doc)
    TOOLS = [dict(t) for t in _ts.tools()]

    def frame_mm(metrics, kieu="khong_co"):
        return {"kind": "data", "chi_so": list(metrics), "thoi_gian": {"kieu": kieu}}

    p = plan_metrics(frame_mm(["unreceived_docs"]), ONTOLOGY, TOOLS, chosen_tool="nhap_kho")
    check("A plan_metrics [unreceived_docs] khong_co -> chay, khong clarify",
          p.get("clarify") is None
          and [(r.get("metric"), r.get("tool")) for r in p.get("runs") or []] == [("unreceived_docs", "nhap_kho")], p)
    p = plan_metrics(frame_mm(["plan_qty"]), ONTOLOGY, TOOLS, chosen_tool="nhap_kho")
    check("A plan_metrics [plan_qty] khong_co -> clarify no_period",
          p.get("clarify") == "no_period", p)
    p = plan_metrics(frame_mm(["unreceived_docs", "plan_qty"]), ONTOLOGY, TOOLS, chosen_tool="nhap_kho")
    check("A plan_metrics [unreceived_docs, plan_qty] khong_co -> clarify no_period",
          p.get("clarify") == "no_period", p)
    p = plan_metrics({"kind": "data", "chi_so": ["unreceived_docs"]}, ONTOLOGY, TOOLS, chosen_tool="nhap_kho")
    check("A plan_metrics [unreceived_docs] thoi_gian thieu -> clarify no_period",
          p.get("clarify") == "no_period", p)

# ------------------------------------------------------------------ B. e2e
try:
    from _mhm_p4p5_lib import BAY_GIO, LLM, hoi as _hoi_lib
    _E2E_ERR = None
except Exception as e:  # noqa: BLE001
    _E2E_ERR = repr(e)
check("e2e setup: harness imports", _E2E_ERR is None, _E2E_ERR)

if _E2E_ERR is None:
    from app.adapters import wh_service as _wh

    def gr_raw(actual, status, plan=10, day="2026-10-05"):
        return {"planId": "P", "grNo": "G", "planDate": day, "planQty": plan,
                "actualQty": actual, "grStatus": status,
                "material": {"code": "M1", "name": "M1"},
                "supplier": {"code": "S1", "type": {"name": "PURCHASE"}}}

    RAW_PURCHASE = [
        gr_raw(None, {"name": "PLANNED"}),
        gr_raw(None, {"name": "IN_PROGRESS"}),
        gr_raw(0, {"name": "PLANNED"}),
        gr_raw(None, {"name": "CANCELLED"}),
        gr_raw(50, {"name": "COMPLETED"}),
    ]

    async def fake_fetch(self, factory, path, params, token=None):
        if path == "/gr/purchase/search":
            return [dict(r) for r in RAW_PURCHASE]
        return []

    _wh.WhService._fetch = fake_fetch
    _hoi_lib("khoi tao")

    MTD = "01/%s \u2013 %s" % (BAY_GIO.strftime("%m/%Y"), BAY_GIO.strftime("%d/%m/%Y"))
    SEP = "01/09/2026 \u2013 30/09/2026"
    TG_NONE = {"kieu": "khong_co"}
    TG_T9 = {
        "vi": ({"kieu": "ky_lich", "nguyen_van": "th\u00e1ng 9", "don_vi": "thang", "vi_tri": "nay"}, "th\u00e1ng 9"),
        "en": ({"kieu": "ngay_ten", "nguyen_van": "September", "thang_nguyen_van": "September"}, "September"),
        "ko": ({"kieu": "ngay_ten", "nguyen_van": "9\uc6d4", "thang_nguyen_van": "9\uc6d4"}, "9\uc6d4"),
    }

    def scripted(metrics, tool="nhap_kho", tg=None, cum=None):
        if tg is None:
            tg, cum = TG_NONE, None
        khung = {"loai_cau": "data", "chi_so": list(metrics), "cum_ky_nguyen_van": cum,
                 "thoi_gian": tg}
        return {"kind": "data", "tool": tool, "args": {}, "khung": khung}

    SENT = {"vi": "C\u00f3 3 k\u1ebf ho\u1ea1ch ch\u01b0a nh\u1eadp kho l\u1ea7n n\u00e0o.",
            "en": "There are 3 planned documents not yet received even once.",
            "ko": "\uc544\uc9c1 \ud55c \ubc88\ub3c4 \uc785\uace0\ub418\uc9c0 \uc54a\uc740 \uacc4\ud68d \ubb38\uc11c\uac00 3\uac74 \uc788\uc2b5\ub2c8\ub2e4."}

    def first_para(txt):
        return (txt or "").split("\n\n")[0]

    def is_clarify(body):
        return (body.get("decision") or {}).get("mode") == "clarify" or bool(body.get("needs_period"))

    CASES = {
        "vi": ("phi\u1ebfu nh\u1eadp mua h\u00e0ng n\u00e0o kho ch\u01b0a nh\u1eadn",
               "C\u00f3 phi\u1ebfu nh\u1eadp mua h\u00e0ng n\u00e0o kho ch\u01b0a nh\u1eadn kh\u00f4ng?"),
        "en": ("purchase receipts not yet received",
               "Are there any purchase receipts not yet received?"),
        "ko": ("\uad6c\ub9e4 \uc785\uace0",
               "\uad6c\ub9e4 \uc785\uace0 \uc911 \uc544\uc9c1 \ud55c \ubc88\ub3c4 \uc785\uace0\ub418\uc9c0 \uc54a\uc740 \uacc4\ud68d \ubb38\uc11c\uac00 \uc788\uc2b5\ub2c8\uae4c?"),
    }

    def run_case(tag):
        marker, question = CASES[tag]
        LLM.xoa()
        LLM.dat(marker, scripted(["unreceived_docs"], tg=TG_NONE, cum=None))
        r = _hoi_lib(question, loc=tag, fac="TMS", khung="bat", sid="e784-" + tag)
        body = r.get("body") or {}
        text = str(body.get("chat_text") or "")
        data = ((body.get("planner_result") or {}).get("data")) or []
        check("e2e %s: status 200" % tag, r["status"] == 200, r["status"])
        check("e2e %s: khong hoi ky" % tag, not is_clarify(body), body.get("decision"))
        check("e2e %s: data docs_not_received = 3" % tag,
              any(isinstance(d, dict) and d.get("docs_not_received") == 3 for d in data), data)
        check("e2e %s: chat_text ghi so (wh_unreceived_docs)" % tag, SENT[tag] in text, text[:300])
        check("e2e %s: khung ghi pham vi thang-toi-nay" % tag, MTD in first_para(text), first_para(text)[:200])

    for _tag in ("vi", "en", "ko"):
        run_case(_tag)

    # GS E800: the REAL ticket (spec shape, pham_vi item with no
    # nguyen_van span) must answer the same way: the scope comes from
    # the ticket, not from the question wording.
    LLM.xoa()
    LLM.dat("phieu nhap mua hang nao chua nhan",
            {"loai_cau": "du_lieu", "cong_cu": "nhap_kho", "chi_so": ["unreceived_docs"],
             "thoi_gian": {"kieu": "khong_co"},
             "pham_vi": [{"khoa": "loai_nhap", "gia_tri": "mua"}]})
    r = _hoi_lib("Co phieu nhap mua hang nao chua nhan khong?",
                 loc="vi", fac="TMS", khung="bat", sid="e784-phieu-that")
    body = r.get("body") or {}
    text = str(body.get("chat_text") or "")
    data = ((body.get("planner_result") or {}).get("data")) or []
    check("e2e phieu that: status 200", r["status"] == 200, r["status"])
    check("e2e phieu that: khong hoi ky", not is_clarify(body), body.get("decision"))
    check("e2e phieu that: data docs_not_received = 3",
          any(isinstance(d, dict) and d.get("docs_not_received") == 3 for d in data), data)
    check("e2e phieu that: chat_text ghi so (wh_unreceived_docs)", SENT["vi"] in text, text[:300])
    check("e2e phieu that: khung ghi pham vi thang-toi-nay", MTD in first_para(text), first_para(text)[:200])


    # E785(1): no period + no receipt type -> still asks back wh_hoi_loai.
    LLM.xoa()
    LLM.dat("nh\u1eadp kho", scripted(["unreceived_docs"], tg=TG_NONE, cum=None))
    r = _hoi_lib("C\u00f3 phi\u1ebfu nh\u1eadp kho n\u00e0o ch\u01b0a nh\u1eadn kh\u00f4ng?",
                 loc="vi", fac="TMS", khung="bat", sid="e784-khong-loai")
    body = r.get("body") or {}
    text = str(body.get("chat_text") or "")
    check("e2e khong loai: status 200", r["status"] == 200, r["status"])
    check("e2e khong loai: van hoi loai (wh_hoi_loai)",
          "Ch\u01b0a r\u00f5 lo\u1ea1i nh\u1eadp / xu\u1ea5t kho" in text, text[:200])
    check("e2e khong loai: khong phai hoi ky", not body.get("needs_period"), body.get("decision"))
    check("e2e khong loai: no data rows", not ((body.get("planner_result") or {}).get("data") or []),
          body.get("planner_result"))

    # Doi chung: nhap_kho luong nhap (plan_qty) khong ky -> VAN hoi ky.
    LLM.xoa()
    LLM.dat("nh\u1eadp kho mua h\u00e0ng", scripted(["plan_qty"], tg=TG_NONE, cum=None))
    r = _hoi_lib("Nh\u1eadp kho mua h\u00e0ng c\u00f3 bao nhi\u00eau k\u1ebf ho\u1ea1ch th\u1ebf?",
                 loc="vi", fac="TMS", khung="bat", sid="e784-luong-nhap")
    body = r.get("body") or {}
    check("e2e luong nhap khong ky: van hoi ky", is_clarify(body) and body.get("needs_period") is True,
          (body.get("decision"), body.get("needs_period")))

    # Doi chung: unreceived_docs + thang 9 ro (thang da qua) -> giu thang 9.
    Q_T9 = {
        "vi": ("th\u00e1ng 9 nh\u1eadp kho mua h\u00e0ng", "Th\u00e1ng 9 nh\u1eadp kho mua h\u00e0ng c\u00f3 bao nhi\u00eau k\u1ebf ho\u1ea1ch ch\u01b0a nh\u1eadp kho l\u1ea7n n\u00e0o th\u1ebf?"),
        "en": ("purchase plans in September", "How many purchase plans in September have not been received even once?"),
        "ko": ("9\uc6d4 \uad6c\ub9e4 \uacc4\ud68d", "9\uc6d4 \uad6c\ub9e4 \uacc4\ud68d \uc911 \uc544\uc9c1 \ud55c \ubc88\ub3c4 \uc785\uace0\ub418\uc9c0 \uc54a\uc740 \uac83\uc740 \uba87 \uac74\uc785\ub2c8\uae4c?"),
    }
    for _tag in ("vi", "en", "ko"):
        _marker, _q = Q_T9[_tag]
        LLM.xoa()
        LLM.dat(_marker, scripted(["unreceived_docs"], tg=TG_T9[_tag][0], cum=TG_T9[_tag][1]))
        r = _hoi_lib(_q, loc=_tag, fac="TMS", khung="bat", sid="e784-t9-" + _tag)
        body = r.get("body") or {}
        text = str(body.get("chat_text") or "")
        check("e2e thang 9 %s: khong hoi ky" % _tag, not is_clarify(body), body.get("decision"))
        check("e2e thang 9 %s: khung giu thang 9" % _tag, SEP in first_para(text), first_para(text)[:200])
        check("e2e thang 9 %s: chat_text ghi so" % _tag, SENT[_tag] in text, text[:300])

# ------------------------------------------------------------------ C. dot bien
if appmod is not None and _E2E_ERR is None:
    goc = set(appmod._PERIOD_OPTIONAL_METRICS)
    try:
        appmod._PERIOD_OPTIONAL_METRICS = set()
        for _tag in ("vi", "en", "ko"):
            _marker, _q = CASES[_tag]
            LLM.xoa()
            LLM.dat(_marker, scripted(["unreceived_docs"], tg=TG_NONE, cum=None))
            r = _hoi_lib(_q, loc=_tag, fac="TMS", khung="bat", sid="e784-dotbien-" + _tag)
            body = r.get("body") or {}
            check("C bo co metric -> %s lai hoi ky" % _tag,
                  is_clarify(body) and body.get("needs_period") is True,
                  (body.get("decision"), body.get("needs_period")))
    finally:
        appmod._PERIOD_OPTIONAL_METRICS = goc
    LLM.xoa()
    LLM.dat(CASES["vi"][0], scripted(["unreceived_docs"], tg=TG_NONE, cum=None))
    r = _hoi_lib(CASES["vi"][1], loc="vi", fac="TMS", khung="bat", sid="e784-khoiphuc")
    body = r.get("body") or {}
    check("C khoi phuc co -> vi lai khong hoi", not is_clarify(body), body.get("decision"))

    onto2 = copy.deepcopy(ONTOLOGY)
    onto2.get("metrics", {}).get("unreceived_docs", {}).pop("period_optional", None)
    p = plan_metrics(frame_mm(["unreceived_docs"]), onto2, TOOLS, chosen_tool="nhap_kho")
    check("C plan_metrics bo co -> clarify no_period", p.get("clarify") == "no_period", p)

print("%s \u2014 %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)

