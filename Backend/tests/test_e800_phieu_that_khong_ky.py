# -*- coding: utf-8 -*-
"""KHOAN-E800-M3-E784-PHIEU-THAT-V1 (M3): the real ticket's pham_vi must
reach filters._scope on the no-period branch.

Brief (GS E800 / E798 hang A): on the candidate the LLM ticket is right:
cong_cu=nhap_kho, chi_so=[unreceived_docs], thoi_gian.kieu=khong_co,
pham_vi=[{khoa: loai_nhap, gia_tri: mua}] — yet the answer was
wh_hoi_loai, because the ticket item carries no nguyen_van span and
kiem_khung (_pham_vi in hieu_cau.py) dropped a catalogue-valid value
stated with no span, so wh_service never saw _scope.loai_nhap. The fix
keeps a ticket-stated catalogue code with an empty/missing span (the
value comes from the ticket, mapped through ontology gia_tri:
mua -> PURCHASE); a ticket with NO pham_vi still asks wh_hoi_loai
(E785(1) / GS E555).

Expectations are written from the brief, not from product tables.
Run (from Backend): python3 tests/test_e800_phieu_that_khong_ky.py
(the /analyze part needs the usual groq_keys stub of the cut package,
like test_e784). 0 Groq / MES / Redis / DB real.
"""

import json
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.path.insert(0, HERE)

API_KEY = "khoa-thu-mhm-p4p5"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok-e800-gia", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://e800:x@127.0.0.1:1/khong_co",
    "PROMPT_BUILD": "spec",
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


# ------------------------------------------------------- A. unit: tung buoc
try:
    from app.planner.decision_engine import DecisionEngine
    from app.planner.hieu_cau import kiem_khung
    from app.planner.ticket_adapter import to_legacy_obj
    from app.planner.tool_selector import frame_scope_params
    _ERR = None
except Exception as e:  # noqa: BLE001
    _ERR = repr(e)
check("setup: planner imports", _ERR is None, _ERR)

CASES = {
    "vi": ("phieu nhap mua hang nao kho chua nhan",
           "Co phieu nhap mua hang nao kho chua nhan khong?"),
    "en": ("purchase receipts not yet received",
           "Are there any purchase receipts not yet received?"),
    "ko": ("\uad6c\ub9e4 \uc785\uace0",
           "\uad6c\ub9e4 \uc785\uace0 \uc911 \uc544\uc9c1 \ud55c \ubc88\ub3c4 \uc785\uace0\ub418\uc9c0 \uc54a\uc740 \uacc4\ud68d \ubb38\uc11c\uac00 \uc788\uc2b5\ub2c8\uae4c?"),
}

TG_NONE = {"kieu": "khong_co"}
TG_T9 = {
    "vi": {"kieu": "ky_lich", "nguyen_van": "thang 9", "don_vi": "thang", "vi_tri": "nay"},
    "en": {"kieu": "ngay_ten", "nguyen_van": "September", "thang_nguyen_van": "September"},
    "ko": {"kieu": "ngay_ten", "nguyen_van": "9\uc6d4", "thang_nguyen_van": "9\uc6d4"},
}
Q_T9 = {
    "vi": "Thang 9 nhap kho mua hang co bao nhieu ke hoach chua nhap kho lan nao the?",
    "en": "How many purchase plans in September have not been received even once?",
    "ko": "9\uc6d4 \uad6c\ub9e4 \uacc4\ud68d \uc911 \uc544\uc9c1 \ud55c \ubc88\ub3c4 \uc785\uace0\ub418\uc9c0 \uc54a\uc740 \uac83\uc740 \uba87 \uac74\uc785\ub2c8\uae4c?",
}


def phieu(metrics, tg, pv=True, tool="nhap_kho"):
    t = {"loai_cau": "du_lieu", "cong_cu": tool, "chi_so": list(metrics), "thoi_gian": tg}
    if pv:
        t["pham_vi"] = [{"khoa": "loai_nhap", "gia_tri": "mua"}]
    return t


if _ERR is None:
    for _tag, (_marker, _q) in CASES.items():
        obj = to_legacy_obj(phieu(["unreceived_docs"], TG_NONE))
        check("A %s: to_legacy_obj giu pham_vi" % _tag,
              ((obj.get("khung") or {}).get("pham_vi") or {}).get("loai_nhap", {}).get("gia_tri") == "mua",
              obj.get("khung"))
        kh = kiem_khung(json.loads(json.dumps(obj)), _q, {})
        check("A %s: kiem_khung giu pham_vi (khong ky)" % _tag,
              ((kh or {}).get("pham_vi") or {}).get("loai_nhap", {}).get("gia_tri") == "mua", kh)
        check("A %s: frame_scope_params -> _scope PURCHASE" % _tag,
              frame_scope_params(kh, "nhap_kho").get("_scope") == {"loai_nhap": "PURCHASE"},
              frame_scope_params(kh, "nhap_kho"))
    obj = to_legacy_obj(phieu(["unreceived_docs"], TG_NONE))
    kh = kiem_khung(json.loads(json.dumps(obj)), CASES["vi"][1], {})
    sem = {"intent": "statistic", "entity": "goods_receipt", "raw_query": CASES["vi"][1],
           "params": dict(frame_scope_params(kh, "nhap_kho"), _frame_metrics=["unreceived_docs"], factoryCode="TMS")}
    plan = DecisionEngine().decide(sem)
    check("A decide: filters._scope.loai_nhap = PURCHASE",
          ((plan.get("filters") or {}).get("_scope") or {}).get("loai_nhap") == "PURCHASE", plan.get("filters"))
    obj = to_legacy_obj(phieu(["unreceived_docs"], TG_T9["vi"]))
    kh = kiem_khung(json.loads(json.dumps(obj)), Q_T9["vi"], {})
    check("A co ky: kiem_khung van giu pham_vi",
          ((kh or {}).get("pham_vi") or {}).get("loai_nhap", {}).get("gia_tri") == "mua", kh)
    obj = to_legacy_obj(phieu(["unreceived_docs"], TG_NONE, pv=False))
    kh = kiem_khung(json.loads(json.dumps(obj)), "Co phieu nhap kho nao chua nhan khong?", {})
    check("A khong pham_vi + cau khong cum loai: khong _scope (van hoi loai)",
          frame_scope_params(kh, "nhap_kho").get("_scope") is None, frame_scope_params(kh, "nhap_kho"))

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
    SENT = {"vi": "C\u00f3 3 k\u1ebf ho\u1ea1ch ch\u01b0a nh\u1eadp kho l\u1ea7n n\u00e0o.",
            "en": "There are 3 planned documents not yet received even once.",
            "ko": "\uc544\uc9c1 \ud55c \ubc88\ub3c4 \uc785\uace0\ub418\uc9c0 \uc54a\uc740 \uacc4\ud68d \ubb38\uc11c\uac00 3\uac74 \uc788\uc2b5\ub2c8\ub2e4."}
    HOI_LOAI = {"vi": "Ch\u01b0a r\u00f5 lo\u1ea1i nh\u1eadp / xu\u1ea5t kho",
                "en": "not clear which receipt / issue type",
                "ko": "\uc5b4\ub5a4 \uc785\uace0 / \ucd9c\uace0 \uc720\ud615"}

    def first_para(txt):
        return (txt or "").split("\n\n")[0]

    def is_clarify(body):
        return (body.get("decision") or {}).get("mode") == "clarify" or bool(body.get("needs_period"))

    # Phieu that khong ky, vi/en/ko.
    for _tag, (_marker, _q) in CASES.items():
        LLM.xoa()
        LLM.dat(_marker, phieu(["unreceived_docs"], TG_NONE))
        r = _hoi_lib(_q, loc=_tag, fac="TMS", khung="bat", sid="e800-" + _tag)
        body = r.get("body") or {}
        text = str(body.get("chat_text") or "")
        data = ((body.get("planner_result") or {}).get("data")) or []
        check("e2e %s: status 200" % _tag, r["status"] == 200, r["status"])
        check("e2e %s: khong hoi ky" % _tag, not is_clarify(body), body.get("decision"))
        check("e2e %s: khong wh_hoi_loai" % _tag, HOI_LOAI[_tag] not in text, text[:200])
        check("e2e %s: data docs_not_received = 3" % _tag,
              any(isinstance(d, dict) and d.get("docs_not_received") == 3 for d in data), data)
        check("e2e %s: chat_text ghi so (wh_unreceived_docs)" % _tag, SENT[_tag] in text, text[:300])
        check("e2e %s: dong khung ghi pham vi thang-toi-nay" % _tag, MTD in first_para(text), first_para(text)[:200])

    # Doi chung: phieu KHONG pham_vi, cau khong noi loai -> van wh_hoi_loai.
    LLM.xoa()
    LLM.dat("phieu nhap kho nao chua nhan", phieu(["unreceived_docs"], TG_NONE, pv=False))
    r = _hoi_lib("Co phieu nhap kho nao chua nhan khong?", loc="vi", fac="TMS", khung="bat", sid="e800-khong-pv")
    body = r.get("body") or {}
    text = str(body.get("chat_text") or "")
    check("e2e khong pham_vi: status 200", r["status"] == 200, r["status"])
    check("e2e khong pham_vi: van hoi loai (wh_hoi_loai)", HOI_LOAI["vi"] in text, text[:200])
    check("e2e khong pham_vi: khong phai hoi ky", not body.get("needs_period"), body.get("decision"))
    check("e2e khong pham_vi: no data rows", not ((body.get("planner_result") or {}).get("data") or []),
          body.get("planner_result"))

    # Doi chung: phieu plan_qty khong ky (co pham_vi) -> van hoi ky.
    LLM.xoa()
    LLM.dat("nhap kho mua hang co bao nhieu ke hoach", phieu(["plan_qty"], TG_NONE))
    r = _hoi_lib("Nhap kho mua hang co bao nhieu ke hoach the?", loc="vi", fac="TMS", khung="bat", sid="e800-planqty")
    body = r.get("body") or {}
    check("e2e plan_qty khong ky: van hoi ky", is_clarify(body) and body.get("needs_period") is True,
          (body.get("decision"), body.get("needs_period")))

    # Doi chung: phieu co ky + mua -> nhu cu (giu thang 9).
    for _tag in ("vi", "en", "ko"):
        LLM.xoa()
        LLM.dat({"vi": "thang 9 nhap kho mua hang", "en": "purchase plans in september",
                 "ko": "9\uc6d4 \uad6c\ub9e4 \uacc4\ud68d"}[_tag],
                phieu(["unreceived_docs"], TG_T9[_tag]))
        r = _hoi_lib(Q_T9[_tag], loc=_tag, fac="TMS", khung="bat", sid="e800-t9-" + _tag)
        body = r.get("body") or {}
        text = str(body.get("chat_text") or "")
        check("e2e thang 9 %s: khong hoi ky" % _tag, not is_clarify(body), body.get("decision"))
        check("e2e thang 9 %s: khung giu thang 9" % _tag, SEP in first_para(text), first_para(text)[:200])
        check("e2e thang 9 %s: chat_text ghi so" % _tag, SENT[_tag] in text, text[:300])

print("%s \u2014 %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
