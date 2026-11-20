# -*- coding: utf-8 -*-
"""KHOAN-3258-CHUANHAP-V1 (GS E264, warehouse law I.Q14): "ke hoach chua
nhap kho lan nao" = a planned GR document whose actual_qty is NULL or 0
(no receipt even once), EXCLUDING cancelled documents (status CANCELLED,
code D019006 in lookup.yaml prod_status). The PLANNED status is NOT a
criterion: on the real warehouse most PLANNED documents do have receipts.

Expectations are written from the brief (real chat #3258, 13/11), not from
product tables:
- Unit _view_grgi on fake MES rows: 2 actual null + 1 actual 0 count,
  1 CANCELLED with actual null and 1 received do not -> docs_not_received
  = 3, and the old columns (docs / plan_qty / actual_qty /
  fulfillment_pct) keep their old values exactly.
- /analyze with fake MES + a scripted LLM that chooses
  nhap_kho / unreceived_docs: question #3258 and its en/ko variants answer
  with the figure 3 and no "ask separately" sentence (the mistagged
  variance_qty companion of the old #3258 frame is dropped by
  plan_metrics, see test_mm_chosen_tool U2b).
- A plan that does not name the new metric returns the old payload
  byte-for-byte apart from the added docs_not_received column.
- V2: the /analyze chat_text must STATE the figure as the
  wh_unreceived_docs answer sentence (figure 3, one per locale), not
  only carry it in the table column; on V1 the sentence never fired
  because the single-metric path dropped the frame metrics before the
  execution plan (decision.metrics was null). Another tool through the
  same path (xuat_kho / plan_qty) keeps the root chat_text exactly.
- The summary line uses the em-dash form run_all parses
  ("DAT — 0 loi / N ca").
- V3 (S2 cham V2: SUA): the fix must NOT push frame metrics into
  params["metrics"] for every tool (that broke R-1BF Q3 and changed
  template/group_by/computed routing for loi/oee/san_luong/...).
  Instead DecisionEngine carries the frame's asked metrics in the
  execution plan's own "frame_metrics" field and wh_service reads
  metrics OR frame_metrics. The invariance block below pins, per tool
  frame, the ROOT 4370dca9 (metrics, template_id, group_by) measured
  with these exact selector-shaped semantic plans, plus
  frame_metrics == the frame's chi_so. Pushing frame_metrics into
  metrics turns this block red; a ghi_cau gate that ignores
  frame_metrics turns the three sentence checks above red.
- V3 loi B: wh.gi.default no longer provides unreceived_docs (the law
  names only NHAP plans; the gi docs_not_received column stays), so
  test_g4_metric_tool_align returns to its root 1/57.

Run (from Backend): python3 tests/test_unreceived_docs.py (the /analyze
part needs the usual groq_keys stub of the cut package, same as
test_mm_chosen_tool.py).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.path.insert(0, HERE)
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})

import logging  # noqa: E402

logging.disable(logging.CRITICAL)

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:500],))


def gr_raw(actual, status, plan=10, day="2026-11-05"):
    return {"planId": "P", "grNo": "G", "planDate": day, "planQty": plan,
            "actualQty": actual, "grStatus": status,
            "material": {"code": "M1", "name": "M1"},
            "supplier": {"code": "S1", "name": "S1", "type": {"name": "VENDOR"}}}


# The brief's 5 fake documents, plus a 6th cancelled by CODE only
# (MES status object carrying the code, no name) - same exclusion.
RAW_PURCHASE = [
    gr_raw(None, {"name": "PLANNED"}),
    gr_raw(None, {"name": "IN_PROGRESS"}),
    gr_raw(0, {"name": "PLANNED"}),
    gr_raw(None, {"name": "CANCELLED"}),
    gr_raw(None, {"code": "D019006"}),
    gr_raw(50, {"name": "COMPLETED"}),
]

try:
    from app.adapters.wh_service import WhService
    _ERR = None
except Exception as e:  # noqa: BLE001
    WhService, _ERR = None, repr(e)
check("setup: wh_service imports", _ERR is None, _ERR)

if WhService is not None:
    svc = WhService.__new__(WhService)
    rows = svc._norm_gr(RAW_PURCHASE, "PURCHASE")
    out = svc._view_grgi(rows, [], ["type", "month", "date", "material", "partner", "partner_type", "status"])
    check("unit: one PURCHASE/month group", len(out) == 1, out)
    row = out[0] if out else {}
    check("unit: docs_not_received = 3 (2 null + 1 zero, cancelled excluded)",
          row.get("docs_not_received") == 3, row)
    check("unit: old columns unchanged (docs 6, plan 60, actual 50, fulfillment 83.33)",
          row.get("docs") == 6 and row.get("plan_qty") == 60 and row.get("actual_qty") == 50
          and row.get("fulfillment_pct") == 83.33, row)
    old_row = {k: v for k, v in row.items() if k != "docs_not_received"}
    check("unit: payload without the new column is the old row byte-for-byte",
          old_row == {"type": "PURCHASE", "month": "2026-11", "docs": 6, "plan_qty": 60,
                      "actual_qty": 50, "fulfillment_pct": 83.33}, old_row)
    by_status = {r["status"]: r for r in svc._view_grgi(rows, ["status"], ["status", "month"])}
    check("unit: PLANNED group counts by actual (null + zero = 2)",
          by_status.get("PLANNED", {}).get("docs_not_received") == 2, by_status)
    check("unit: CANCELLED group counts 0",
          by_status.get("CANCELLED", {}).get("docs_not_received") == 0, by_status)
    gi_rows = svc._norm_gi([
        {"planId": "P", "giNo": "I1", "planDate": "2026-11-05", "planQty": 5, "actualQty": None,
         "giStatus": {"name": "PLANNED"}, "material": {"code": "M1"}, "supplier": {"code": "S1", "type": {"name": "CUSTOMER"}}},
        {"planId": "P", "giNo": "I2", "planDate": "2026-11-05", "planQty": 5, "actualQty": 5,
         "giStatus": {"name": "COMPLETED"}, "material": {"code": "M1"}, "supplier": {"code": "S1", "type": {"name": "CUSTOMER"}}},
    ])
    gi_out = svc._view_grgi(gi_rows, [], ["partner_type", "month", "date", "material", "partner", "status"])
    check("unit: gi docs_not_received = 1 of 2", len(gi_out) == 1 and gi_out[0].get("docs_not_received") == 1, gi_out)

try:
    from _mhm_p4p5_lib import LLM, hoi as _hoi_lib
    _E2E_ERR = None
except Exception as e:  # noqa: BLE001
    _E2E_ERR = repr(e)
check("e2e setup: harness imports", _E2E_ERR is None, _E2E_ERR)

if _E2E_ERR is None:
    from app.adapters import wh_service as _wh

    RAW_GI = [
        {"planId": "P", "giNo": "I1", "planDate": "2026-11-05", "planQty": 5, "actualQty": None,
         "giStatus": {"name": "PLANNED"}, "material": {"code": "M1"}, "supplier": {"code": "S1", "type": {"name": "CUSTOMER"}}},
        {"planId": "P", "giNo": "I2", "planDate": "2026-11-05", "planQty": 5, "actualQty": 5,
         "giStatus": {"name": "COMPLETED"}, "material": {"code": "M1"}, "supplier": {"code": "S1", "type": {"name": "CUSTOMER"}}},
    ]

    async def fake_fetch(self, factory, path, params, token=None):
        if path == "/gr/purchase/search":
            return [dict(r) for r in RAW_PURCHASE]
        if path == "/gi/shipping/search":
            return [dict(r) for r in RAW_GI]
        return []

    _wh.WhService._fetch = fake_fetch
    _hoi_lib("khoi tao")

    # GS E579 (E300): the ticket's thoi_gian nguyen_van is written in the
    # question's own language, so the real hieu_cau.kiem_khung inside the
    # selector can anchor it in the sentence (the old single Vietnamese
    # span was dropped for the en/ko questions and the period was lost).
    TG_THEO_LOCALE = {
        "vi": ({"kieu": "ky_lich", "nguyen_van": "thang 11", "don_vi": "thang", "vi_tri": "nay"}, "thang 11"),
        "en": ({"kieu": "ngay_ten", "nguyen_van": "November", "thang_nguyen_van": "November"}, "November"),
        "ko": ({"kieu": "ngay_ten", "nguyen_van": "11\uc6d4", "thang_nguyen_van": "11\uc6d4"}, "11\uc6d4"),
    }

    def scripted(metrics, tool="nhap_kho", tg=None, cum=None):
        if tg is None:
            tg, cum = TG_THEO_LOCALE["vi"]
        khung = {"loai_cau": "data", "chi_so": list(metrics), "cum_ky_nguyen_van": cum,
                 "thoi_gian": tg}
        if tool == "xuat_kho":
            # E759 (GS E555/E312-A1): loai_doi_tac has no ontology phrases, so the ticket
            # must carry it; "cho khách" is the question's own wording for the customer
            # partner (the fake GI rows are CUSTOMER, so the count stays 2/10/5).
            khung["pham_vi"] = {"loai_doi_tac": {"gia_tri": "khach_hang", "nguyen_van": "cho khách"}}
        return {"kind": "data", "tool": tool, "args": {}, "khung": khung}

    ASK_SEP = ("hỏi riêng", "ask separately", "별도 질문")

    # V2: the answer sentence stating the figure (key wh_unreceived_docs
    # in khung_tra_loi; figure 3 from the fake documents above), written
    # from the brief, one per locale.
    SENT = {"vi": "Có 3 kế hoạch chưa nhập kho lần nào.",
            "en": "There are 3 planned documents not yet received even once.",
            "ko": "아직 한 번도 입고되지 않은 계획 문서가 3건 있습니다."}

    def run_case(tag, marker, question):
        LLM.xoa()
        LLM.dat(marker, scripted(["unreceived_docs", "variance_qty"], tg=TG_THEO_LOCALE[tag][0], cum=TG_THEO_LOCALE[tag][1]))
        r = _hoi_lib(question, loc=tag, fac="TMS", khung="bat", sid="unreceived-" + tag)
        body = r.get("body") or {}
        text = str(body.get("chat_text") or "")
        data = ((body.get("planner_result") or {}).get("data")) or []
        check("e2e %s: status 200" % tag, r["status"] == 200, r["status"])
        check("e2e %s: data rows carry docs_not_received = 3" % tag,
              any(isinstance(d, dict) and d.get("docs_not_received") == 3 for d in data), data)
        import json as _json
        blocks = _json.dumps(body.get("blocks") or [], ensure_ascii=False)
        check("e2e %s: answer table carries docs_not_received = 3" % tag,
              '"docs_not_received": 3' in blocks, blocks[:300])
        check("e2e %s: no ask-separately sentence" % tag,
              not any(s in text.lower() for s in ASK_SEP), text[:300])
        check("e2e %s: chat_text states the figure (wh_unreceived_docs sentence)" % tag,
              SENT[tag] in text, text[:300])

    run_case("vi", "kế hoạch chưa nhập kho",
             "Tháng 11 purchase có bao nhiêu kế hoạch chưa nhập kho lần nào thế ?")
    run_case("en", "not been received",
             "How many purchase plans in November have not been received even once?")
    run_case("ko", "입고되지 않은",
             "11월 구매 계획 중 아직 한 번도 입고되지 않은 것은 몇 건입니까?")

    # V2 guard: another tool through the same single-metric path
    # (xuat_kho, frame metric plan_qty) keeps the root payload and
    # chat_text exactly — no unreceived-docs sentence rides along.
    LLM.xoa()
    LLM.dat("xuất kho cho khách", scripted(["plan_qty"], tool="xuat_kho"))
    r = _hoi_lib("Tháng 11 xuất kho cho khách có bao nhiêu kế hoạch thế ?",
                 loc="vi", fac="TMS", khung="bat", sid="unreceived-xuat")
    body = r.get("body") or {}
    text = str(body.get("chat_text") or "")
    data = ((body.get("planner_result") or {}).get("data")) or []
    check("e2e xuat: status 200", r["status"] == 200, r["status"])
    check("e2e xuat: data rows unchanged (docs 2, plan 10, actual 5)",
          any(isinstance(d, dict) and d.get("docs") == 2 and d.get("plan_qty") == 10
              and d.get("actual_qty") == 5 for d in data), data)
    check("e2e xuat: chat_text identical to root (no extra sentence)",
          text == "**Phiếu xuất kho** · TMS · 01/11/2025 – 30/11/2025\n\nnhan xet gia", text[:300])

    # E759 gate (GS E555/E312-A1): a bare receipt plan with no receipt type asks back
    # (wh_hoi_loai) and never reaches MES. The question states no purchase wording,
    # so no ontology phrase can supply the type either.
    LLM.xoa()
    LLM.dat("nhập kho", scripted(["plan_qty"], tool="nhap_kho"))
    r = _hoi_lib("Tháng 11 nhập kho có bao nhiêu kế hoạch thế ?",
                 loc="vi", fac="TMS", khung="bat", sid="unreceived-gate")
    body = r.get("body") or {}
    text = str(body.get("chat_text") or "")
    check("gate nhap khong loai: status 200", r["status"] == 200, r["status"])
    check("gate nhap khong loai: hoi lai loai (wh_hoi_loai)",
          "Chưa rõ loại nhập / xuất kho" in text, text[:200])
    check("gate nhap khong loai: no data rows", not ((body.get("planner_result") or {}).get("data") or []),
          body.get("planner_result"))

    # KHOAN-3258-TANG1-V2 law lock (item 1): a normal warehouse question
    # (frame asks plan_qty only, never unreceived_docs) behaves exactly
    # like root: no wh_unreceived_docs sentence, and the body decision
    # carries no frame_metrics key at all.
    _LOCK_TIEU_DE = {"vi": "**Phiếu nhập kho** · TMS · 01/11/2025 – 30/11/2025\n\nnhan xet gia",
                     "en": "**Goods receipts** · TMS · 01/11/2025 – 30/11/2025\n\nnhan xet gia"}

    def run_lock(tag, marker, question):
        LLM.xoa()
        LLM.dat(marker, scripted(["plan_qty"], tool="nhap_kho", tg=TG_THEO_LOCALE[tag][0], cum=TG_THEO_LOCALE[tag][1]))
        r = _hoi_lib(question, loc=tag, fac="TMS", khung="bat", sid="unreceived-lock-" + tag)
        body = r.get("body") or {}
        text = str(body.get("chat_text") or "")
        data = ((body.get("planner_result") or {}).get("data")) or []
        check("law-lock %s: status 200" % tag, r["status"] == 200, r["status"])
        check("law-lock %s: data rows unchanged (docs 6, plan 60, actual 50)" % tag,
              any(isinstance(d, dict) and d.get("docs") == 6 and d.get("plan_qty") == 60
                  and d.get("actual_qty") == 50 for d in data), data)
        check("law-lock %s: no unreceived-docs sentence" % tag,
              SENT[tag] not in text, text[:300])
        check("law-lock %s: body decision carries no frame_metrics key" % tag,
              "frame_metrics" not in (body.get("decision") or {}), body.get("decision"))
        if tag in _LOCK_TIEU_DE:
            check("law-lock %s: chat_text identical to root" % tag,
                  text == _LOCK_TIEU_DE[tag], text[:300])
        else:
            check("law-lock %s: chat_text ends with the fake analysis only" % tag,
                  text.endswith("nhan xet gia"), text[:300])

    run_lock("vi", "nhập kho mua hàng",
             "Tháng 11 nhập kho mua hàng có bao nhiêu kế hoạch thế ?")
    run_lock("en", "purchase plans",
             "How many purchase plans are there in November?")
    run_lock("ko", "구매 계획",
             "11월 구매 계획이 몇 건입니까?")

# ---- V3 invariance: metrics / template / group_by stay at root values ----
try:
    from app.planner.decision_engine import DecisionEngine
    _DE_ERR = None
except Exception as e:  # noqa: BLE001
    DecisionEngine, _DE_ERR = None, repr(e)
check("invariance setup: decision_engine imports", _DE_ERR is None, _DE_ERR)

if DecisionEngine is not None:
    INV = [
        ("loi", "defect", ["defect_count"], None, "quality.process_defect.raw", None),
        ("oee", "oee", ["oee"], None, "oee.default", None),
        ("san_luong", "production", ["plan_attainment_percent"], ["plan_attainment_percent"], "prod.achievement.month", ["month"]),
        ("dung_may", "loss_time", ["downtime_hours"], None, "loss.line.default", None),
        ("dem_serial", "serial_count", ["so_serial"], None, None, None),
        ("nhap_kho", "goods_receipt", ["unreceived_docs", "variance_qty"], None, "wh.gr.default", None),
    ]
    for tag, ent, fm, exp_m, exp_t, exp_gb in INV:
        sp = {"intent": "statistic", "entity": ent, "raw_query": "probe " + tag,
              "entity_locked": True, "_from_schema": True,
              "params": {"_frame_metrics": list(fm), "from": "2025-11-01", "to": "2025-11-30", "factory": "TMS"}}
        p = DecisionEngine().decide(sp)
        check("invariance %s: metrics = root" % tag, p.get("metrics") == exp_m, p.get("metrics"))
        check("invariance %s: template = root" % tag, p.get("template_id") == exp_t, p.get("template_id"))
        check("invariance %s: group_by = root" % tag, p.get("group_by") == exp_gb, p.get("group_by"))
        check("invariance %s: frame_metrics carries the asked metrics" % tag,
              p.get("frame_metrics") == fm, p.get("frame_metrics"))

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
