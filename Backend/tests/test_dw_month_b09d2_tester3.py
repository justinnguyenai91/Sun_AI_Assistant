# -*- coding: utf-8 -*-
"""B09d2 tester vong 3 — pha cong tact moi (_dw_text_has_tact quet raw_query / order_by / metrics bang regex
ranh chu cai + tach camelCase). Khong Groq / MES / kho that: dung lai bo gia test_dw_month_b09d2.

  (1) cach viet Viet / Anh / Han: TACT, takt-time, tact/ca, tact_time, thoi gian tact, 택트타임, NBSP, ZWSP ngoai tu
  (2) tu chua "tact" ma khong phai tact: contact, intact, tactic, tactile, CONTACT-01; "tac" (tac nghen) tieng Viet
  (3) raw_query None / so / bool / bytes / list / dict / dict vong -> khong nem loi
  (4) duong day du qua adapter (H.run): cau tact -> API, cau thuong / contact -> kho
  (5) planner that (schema LLM): cach viet khac -> kho (B09d4b); cau thuong -> kho
  (6) filters co CONTACT: cung duong voi ma thuong (kho); modelId (tham so pham vi) van -> API
  (7) GHI NHAN (vat, khong tinh loi): cach viet regex chua bat — in ra de theo doi

Chay:  python tests/test_dw_month_b09d2_tester3.py   (tu thu muc Backend)
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

import test_dw_month_b09d2 as H  # noqa: E402  (boc lai sys.stdout utf-8)
import test_dw_month_b09d2_tester2 as T2  # noqa: E402
from app.adapters import dw_reader, mes_gateway  # noqa: E402
from app.adapters import mes_api_adapter as maa  # noqa: E402

fails = 0
total = 0
SNAP = "raw_tms_20261004"


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ---------------------------------------------------------------- (1)(2) don vi
KHOP = ("TACT", "Tact", "takt-time", "TAKT-TIME", "tact/ca", "tact_time", "TACT_TIME", "thời gian tact",
        "THỜI GIAN TACT", "택트타임", "택트 타임", "8월택트", "Tact-Time", "tact\xa0time", "\xa0TACT\xa0",
        "tact　time", "​tact", "tact​", "tact2", "2tact", "tacts", "takts", "TactTime", "sumTactTime",
        "avgTactTime", "line 3: tact?", "(tact)", "\"tact\"", "tact.", "tact,ca", "tact\n", "\ttakt")
KHONG = ("contact", "CONTACT", "Contact", "CONTACT-01", "intact", "INTACT", "tactic", "tactics", "tactical",
         "tactile", "kontakt", "Kontakt", "tắc", "tắc nghẽn", "line nào bị tắc tháng 8", "tác", "tạct", "tact" [:3],
         "t a c t", "cycle time", "nhịp sản xuất", "", " ", "\xa0", "{}", "[]", "contacts", "ContactLine",
         "contactTime")


def case_unit():
    for s in KHOP:
        check("(1) khop %r" % s, maa._dw_text_has_tact(s))
    for s in KHONG:
        check("(2) khong khop %r" % s, not maa._dw_text_has_tact(s))


# ---------------------------------------------------------------- (3) kieu raw_query
def case_types():
    vong = {"q": "tact"}
    vong["self"] = vong  # json.dumps -> ValueError (vong) -> str(v)
    cases = ((None, False), (5, False), (0, False), (False, False), (True, False), ("   ", False), (b"tact", True),
             (["TACT"], True), ({"q": "takt-time"}, True), ({"q": "contact"}, False), (("tact",), True),
             (vong, True), (3.5, False), ([], False), ({}, False))
    for v, want in cases:
        try:
            got = maa._dw_plan_needs_tact({"raw_query": v})
        except Exception as e:  # noqa: BLE001
            got = e
        check("(3) raw_query=%s -> %r (thuc: %r)" % (type(v).__name__, want, got), got is want)
    # khoa khac van quet nhu cu, khoa ngoai danh sach khong quet (aggregates cua template co avgTactTime)
    check("(3) aggregates avgTactTime khong tinh",
          not maa._dw_plan_needs_tact({"aggregates": [{"name": "avgTactTime"}], "raw_query": "san luong"}))
    check("(3) sort_by TactTime", maa._dw_plan_needs_tact({"sort_by": "TactTime"}))
    check("(3) having takt", maa._dw_plan_needs_tact({"having": {"takt_time": {">": 1}}}))


# ---------------------------------------------------------------- (4) duong day du qua adapter
def _plan_raw(q, extra=None):
    p = H.splan("prod.stat.line", "line", extra=extra)
    if q is not None:
        p["raw_query"] = q
    return p


def case_adapter():
    for q in ("TACT line nào cao nhất tháng 8/2026", "takt-time by line Aug 2026", "tact/ca theo line tháng 8",
              "2026년 8월 라인별 택트타임", "tact_time theo line", "thời gian\xa0tact theo line tháng 8"):
        r = H.run(_plan_raw(q), snap=SNAP)
        # B09d4b (doi co chu dich): kho co tu / mau tact -> cau tact doc kho
        check("(4) '%s' -> kho (B09d4b): %s" % (q, T2.po_path(r)), T2.po_path(r) == "kho")
        check("(4) ... doc kho (B09d4b)", r[3] != [])
    for q in (None, "", "sản lượng theo line tháng 8/2026", "line nào bị tắc nhiều nhất tháng 8",
              "intact orders by line August 2026", "contact line tháng 8", "tactic production by line Aug"):
        r = H.run(_plan_raw(q), snap=SNAP)
        check("(4) '%s' -> kho: %s" % (q, T2.po_path(r)), T2.po_path(r) == "kho")


# ---------------------------------------------------------------- (5) planner that
def case_planner():
    for q in ("TACT TIME theo line tháng 8/2026", "takt-time by line in August 2026", "2026년 8월 라인별 택트타임",
              "thời gian tact trung bình theo line tháng 8/2026"):
        ep = T2._decide_schema(q, ["line"])
        p = T2._as_dw_plan(ep)
        check("(5) schema giu raw_query '%s'" % q, (p.get("raw_query") or "").startswith(q))
        r = H.run(p, snap=SNAP)
        # B09d4b (doi co chu dich): kho co tu / mau tact -> cau tact thang dong doc kho
        check("(5) schema '%s' -> kho (B09d4b): %s" % (q, T2.po_path(r)), T2.po_path(r) == "kho")
        # E300 (E637): _decide_semantic retired with the deleted resolver (see tester2);
        # the schema path is the only live planner path, so the TMS-suffixed question
        # goes through it too and must still reach the warehouse (B09d4b).
        ep = T2._decide_schema(q + " TMS", ["line"])
        tid = ep.get("template_id") if ep.get("template_id") in maa.DW_PO_TEMPLATES else "prod.stat.month.line"
        r = H.run(T2._as_dw_plan(ep, tid, "line"), snap=SNAP)
        check("(5) schema TMS '%s' (tid=%s) -> kho (B09d4b): %s" % (q, ep.get("template_id"), T2.po_path(r)),
              T2.po_path(r) == "kho")
    for q in ("sản lượng theo line tháng 8/2026", "kế hoạch và thực tế theo line tháng 8/2026",
              "production by line in August 2026"):
        ep = T2._decide_schema(q, ["line"])
        r = H.run(T2._as_dw_plan(ep), snap=SNAP)
        check("(5) cau thuong '%s' -> kho: %s" % (q, T2.po_path(r)), T2.po_path(r) == "kho")


# ---------------------------------------------------------------- (6) filters CONTACT
def case_filters():
    a = H.run(_plan_raw("sản lượng theo line tháng 8", extra={"modelCode": "CONTACT"}), snap=SNAP)
    b = H.run(_plan_raw("sản lượng theo line tháng 8", extra={"modelCode": "ABC"}), snap=SNAP)
    check("(6) filters modelCode=CONTACT cung duong voi ABC: %s / %s" % (T2.po_path(a), T2.po_path(b)),
          T2.po_path(a) == T2.po_path(b))
    if T2.po_path(a) == "kho":
        check("(6) ... cung so dong / cung tong", a[0] == b[0])
    r = H.run(H.splan("prod.stat.line.model", ["line", "model"], extra={"modelId": "CONTACT"}), snap=SNAP)
    check("(6) modelId=CONTACT (tham so pham vi) -> api: %s" % T2.po_path(r), T2.po_path(r) == "api")
    sent = r[2] and str(r[2][0][1].get("modelId")) == "CONTACT"
    check("(6) ... MES nhan modelId=CONTACT", bool(sent))
    r = H.run(H.splan("prod.stat.line", "line", extra={"linePks": "TACT01"}), snap=SNAP)
    check("(6) linePks=TACT01 -> api (pham vi): %s" % T2.po_path(r), T2.po_path(r) == "api")


# ---------------------------------------------------------------- (7) ghi nhan vat
VAT = ("tacttime", "TACTTIME", "avgtacttime", "TACTTime", "Ｔａｃｔ", "ＴＡＣＴ ＴＩＭＥ", "ta​ct", "taktzeit",
       "タクト", "tact타임")


def case_vat():
    for s in VAT:
        if not maa._dw_text_has_tact(s):
            print("GHI NHAN (vat) khong bat %r" % s)


def main():
    mes_gateway.request = H.MES.request
    dw_reader._run = H.KHO.run
    try:
        H.env()
        for fn in (case_unit, case_types, case_adapter, case_planner, case_filters, case_vat):
            try:
                fn()
            except Exception as e:  # noqa: BLE001
                check("%s nem loi %r" % (fn.__name__, e), False)
    finally:
        mes_gateway.request = H.REAL["request"]
        dw_reader._run = H.REAL["_run"]
        for k, v in H.SAVED.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
