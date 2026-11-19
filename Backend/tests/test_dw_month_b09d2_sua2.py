# -*- coding: utf-8 -*-
"""B09d2 vong sua 2 — cong tact phai bat ca khi planner that KHONG dat order_by / metrics (chi raw_query mang chu
tact). Khong Groq / MES / kho that: dung lai bo gia test_dw_month_b09d2.

  (a) don vi _dw_text_has_tact: tact / takt / takt_time / avgTactTime / tieng Han; "contact" / "tactical" khong khop
  (b) ke hoach THAT (tool_selector.to_semantic_plan -> DecisionEngine) voi cau Viet / Anh / Han
      -> kho (B09d4b); cau thuong -> kho
  (c) dot bien: bo phan quet raw_query thi cau Viet / Anh / Han quay ve kho (chung minh (b) bat duoc loi)

Chay:  python tests/test_dw_month_b09d2_sua2.py   (tu thu muc Backend)
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

import test_dw_month_b09d2 as H  # noqa: E402  (boc lai sys.stdout utf-8)
import test_dw_month_b09d2_tester2 as T2  # noqa: E402  (dung lai po_path / _decide_* / _as_dw_plan)
from app.adapters import dw_reader, mes_gateway  # noqa: E402
from app.adapters import mes_api_adapter as maa  # noqa: E402

fails = 0
total = 0
SNAP = "raw_tms_20261004"

CAU_TACT = (
    ("vi", "line nào tact cao nhất tháng 8/2026"),
    ("en", "which line has the highest takt time in August 2026"),
    ("ko", "2026년 8월 택트 타임이 가장 높은 라인은?"),
)


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def case_unit():
    for s in ("tact", "Tact", "TACT", "tacts", "takt", "takt_time", "tact_time", "takt-time", "avgTactTime",
              "tactTime", '{"metric": "takt_time"}', "line nào tact cao nhất", "택트 타임", "8월택트"):
        check("(a) khop %r" % s, maa._dw_text_has_tact(s))
    for s in ("contact", "CONTACT", "Contact", "tactical", "intact", "kontakt", "", "san luong theo line",
              '{"model": "CONTACT-01"}'):
        check("(a) khong khop %r" % s, not maa._dw_text_has_tact(s))
    check("(a) raw_query don le du bat", maa._dw_plan_needs_tact({"raw_query": "line nào tact cao nhất"}))
    check("(a) metrics takt_time", maa._dw_plan_needs_tact({"metrics": ["takt_time"]}))
    check("(a) order_by avgTactTime", maa._dw_plan_needs_tact({"order_by": {"field": "avgTactTime"}}))
    check("(a) ke hoach rong -> False", not maa._dw_plan_needs_tact({"raw_query": None, "order_by": None}))
    check("(a) raw_query khong phai chuoi van quet", maa._dw_plan_needs_tact({"raw_query": ["tact"]}))
    # vi tri dau / cuoi / ke ky tu trang la
    for s in ("tact cao nhat", "line nao cao nhat theo tact", "\xa0tact\xa0", "tact?", "(takt)"):
        check("(a) khop vi tri %r" % s, maa._dw_text_has_tact(s))
    # ReDoS: chuoi dai ~2000 ky tu khong co / co tact o cuoi phai xong ngay
    import time
    t0 = time.process_time()
    check("(a) 2000 'conta' khong khop", not maa._dw_text_has_tact("conta" * 400 + "contact"))
    check("(a) 2000 'aT' + tact cuoi khop", maa._dw_text_has_tact("aT" * 1000 + " tact"))
    check("(a) ReDoS < 0.5s", time.process_time() - t0 < 0.5)


def _plans(q):
    """Hai ke hoach that cho cung mot cau: duong schema LLM, cau goc va cau them TMS."""
    out = []
    ep = T2._decide_schema(q, ["line"])
    out.append(("schema", T2._as_dw_plan(ep)))
    # E300 (E637): _decide_semantic retired with the deleted resolver (see tester2);
    # the second live plan is the same schema path on the TMS-suffixed question.
    ep = T2._decide_schema(q + " TMS", ["line"])
    out.append(("schema-tms", T2._as_dw_plan(ep, ep.get("template_id") or "prod.stat.month.line",
                                             ep.get("group_by") or "line")))
    return out


def case_planner():
    for lang, q in CAU_TACT:
        for duong, p in _plans(q):
            check("(b) %s/%s: raw_query planner giu nguyen cau goc" % (lang, duong), p.get("raw_query") == q
                  or (p.get("raw_query") or "").startswith(q))
            r = H.run(p, snap=SNAP)
            # B09d4b (doi co chu dich): kho co tu / mau tact -> cau tact thang dong doc kho. Template ngoai
            # DW_PO_TEMPLATES (vd semantic Han -> prod.po.actual.month) van API vi template, khong vi tact.
            want = "kho" if p.get("template_id") in maa.DW_PO_TEMPLATES else "api"
            check("(b) %s/%s '%s' (tid=%s) -> %s (B09d4b): %s" % (lang, duong, q, p.get("template_id"), want,
                                                                T2.po_path(r)), T2.po_path(r) == want)
    for q in ("thống kê sản xuất theo line tháng 8/2026", "production by line in August 2026"):
        ep = T2._decide_schema(q, ["line"])
        r = H.run(T2._as_dw_plan(ep), snap=SNAP)
        check("(b) cau thuong '%s' -> kho: %s" % (q, T2.po_path(r)), T2.po_path(r) == "kho")


def case_mutant():
    goc = maa._dw_plan_needs_tact

    def dot_bien(ep):
        return goc({k: v for k, v in ep.items() if k != "raw_query"})

    maa._dw_plan_needs_tact = dot_bien
    try:
        for lang, q in CAU_TACT:
            p = _plans(q)[0][1]
            r = H.run(p, snap=SNAP)
            check("(c) dot bien bo raw_query: %s -> kho (test (b) se HONG): %s" % (lang, T2.po_path(r)),
                  T2.po_path(r) == "kho")
    finally:
        maa._dw_plan_needs_tact = goc


def main():
    mes_gateway.request = H.MES.request
    dw_reader._run = H.KHO.run
    try:
        H.env()
        for fn in (case_unit, case_planner, case_mutant):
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
    if fails:
        print("HONG — %d loi" % fails)
        sys.exit(1)
    print("DAT — 0 loi")


if __name__ == "__main__":
    main()
