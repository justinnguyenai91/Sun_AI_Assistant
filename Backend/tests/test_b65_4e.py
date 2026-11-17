# -*- coding: utf-8 -*-
"""B65-4e — hoi quy chan deploy 55b96f7 (H03.2): "so sanh tong san luong T7 va T8/2026" -> "giam bao nhieu?"
bi xep about_result, LLM doc bang cu va tinh "giam so voi KE HOACH" (5 253 / 1 492) thay vi T7 -> T8 (43 833).

A. tool_selector.hoi_muc_doi (lop cau): tang / giam / chenh / hon / kem bao nhieu — vi co / khong dau, en, ko;
   cau khong hoi muc ("line nao giam nhieu nhat", "giam dan", "tang ca") khong khop; rac khong nem loi.
B. chinh_theo_bang_cu voi BANG CU THAT cua eval (2 dong month x Ke hoach / Thuc te): about_result -> data san_luong
   group_by month, TMS, 2026-07-01..2026-08-31 (nhu prod 5e95880). Khong doc duoc bang / bang nhieu dong moi ky ->
   truy van lai.
C. Ca duong: bang co dung hai ky va chi so ro (khong co cot ke hoach, hoac cau neu chi so co trong bang), cau tu noi
   "so voi ke hoach" -> giu about_result.
D. Ca am: cau about_result khong hoi muc, bang khong phai so sanh ky -> giu about_result; ctx / rows rac.
E. Qua /analyze (Groq / planner / Redis gia): H03.2 -> planner co month, 0 about_result; ca duong -> bang cu.
F. Eval cases_hoithoai H03 luot 2 van kiem muc giam theo ky (prod_drop_total, metric drop).

Chay: python tests/test_b65_4e.py (tu Backend). 0 Groq, 0 MES. Khong ghi / xoa file nao.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
CUT = SRC.index("logging.disable(logging.NOTSET)")
NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:CUT], "test_dinh_tuyen_chung(phan dau)", "exec"), NS)  # noqa: S102

install = NS["install"]
restore = NS["restore"]
ask = NS["ask"]
TestClient = NS["TestClient"]
appmod = NS["appmod"]
Planner = NS["Planner"]
Dem = NS["Dem"]
BatLog = NS["BatLog"]
ts = NS["ts"]
fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


AB = {"kind": "about_result"}
# Ngu canh + bang cu dung nhu eval deploy 55b96f7 (eval_20261016_014535.json, luot H03.1)
NC_H03 = {"factory_code": "TMS", "last_entity": "production", "last_group_by": ["month"],
          "last_time_from": "2026-07-01", "last_time_to": "2026-08-31"}
BANG_H03 = [
    {"month": "2026-08", "totalPlanQty": 55406.0, "totalActualQty": 50153.0, "totalDefectQty": 383.0,
     "avgTactTime": 43.541818181818186, "plan_attainment_percent": 90.52, "defect_percent": 0.76,
     "yield_percent": 99.24, "factoryCode": "TMS"},
    {"month": "2026-07", "totalPlanQty": 95478.0, "totalActualQty": 93986.0, "totalDefectQty": 320.0,
     "avgTactTime": 41.86027027027027, "plan_attainment_percent": 98.44, "defect_percent": 0.34,
     "yield_percent": 99.66, "factoryCode": "TMS"},
]
COT_H03 = sorted({k for r in BANG_H03 for k in r})
# Bang hai ky KHONG co cot ke hoach -> "giam bao nhieu" chi co mot nghia
BANG_2KY = [{"month": "2026-07", "totalActualQty": 93986.0}, {"month": "2026-08", "totalActualQty": 50153.0}]
COT_2KY = ["month", "totalActualQty"]

HOI_MUC = ["giảm bao nhiêu?", "giam bao nhieu?", "GIẢM BAO NHIÊU", "  giảm   bao   nhiêu ?  ", "tăng bao nhiêu",
           "chênh lệch bao nhiêu?", "chenh lech la bao nhieu", "chênh nhau bao nhiêu", "hơn bao nhiêu?",
           "kém bao nhiêu", "giảm đi bao nhiêu vậy", "giảm được bao nhiêu", "sụt bao nhiêu", "giảm bn",
           "how much did it drop?", "How much lower?", "by how much did output decrease?",
           "what's the difference?", "what is the change", "giảm\xa0bao nhiêu", "\u200bgiảm bao nhiêu\ufeff",
           "giảm\tbao\nnhiêu", "얼마나 줄었어?", "차이가 얼마야?", "얼마나 증가했나요"]
KHONG_HOI_MUC = ["line nào giảm nhiều nhất?", "tại sao?", "sắp xếp giảm dần", "tăng ca bao nhiêu người",
                 "bao nhiêu line?", "tổng là bao nhiêu?", "how many lines?", "why?", "어느 라인이 가장 많이 줄었어?",
                 "", "   ", None, 123, "a" * 20000, "\ud800", "😀" * 300]


def phan_a():
    for cau in HOI_MUC:
        check("A1 %r -> hoi muc doi" % cau, ts.hoi_muc_doi(cau) is True)
    for cau in KHONG_HOI_MUC:
        try:
            r = ts.hoi_muc_doi(cau)
        except Exception as e:  # noqa: BLE001
            r = "NEM:" + type(e).__name__
        check("A2 %r -> khong hoi muc (%s)" % (str(cau)[:30], r), r is False)


def _la_truy_van_month(plan):
    a = (plan or {}).get("args") or {} if isinstance(plan, dict) else {}
    return (isinstance(plan, dict) and plan.get("kind") == "data" and plan.get("tool") == "san_luong"
            and "month" in (a.get("group_by") or []) and a.get("factory") == "TMS"
            and (a.get("from"), a.get("to")) == ("2026-07-01", "2026-08-31"))


def phan_b():
    # Bang cu that: dung hai ky nhung co ca cot ke hoach, cau khong neu chi so -> mo ho -> truy van lai
    for cau in HOI_MUC:
        plan, ly_do = ts.chinh_theo_bang_cu(dict(AB), cau, NC_H03, COT_H03, False, rows=BANG_H03)
        check("B1 %r bang H03 -> san_luong theo month (%s %s)" % (cau, ly_do, plan), _la_truy_van_month(plan))
    # Khong doc duoc bang (rows None) -> khong chac -> truy van lai
    plan, ly_do = ts.chinh_theo_bang_cu(dict(AB), "giảm bao nhiêu?", NC_H03, COT_H03)
    check("B2 khong doc duoc dong bang -> truy van lai (%s)" % ly_do, _la_truy_van_month(plan))
    plan, ly_do = ts.chinh_theo_bang_cu(dict(AB), "giảm bao nhiêu?", NC_H03, None)
    check("B2b khong doc duoc ca cot -> truy van lai (%s)" % ly_do, _la_truy_van_month(plan))
    # Bang theo line x month (nhieu dong moi ky) -> khong co san dung hai gia tri -> truy van lai, giu line + month
    nc_lm = dict(NC_H03, last_group_by=["line", "month"])
    bang_lm = [{"lineCode": l, "month": m, "totalActualQty": 1.0} for l in ("L1", "L2") for m in ("2026-07", "2026-08")]
    plan, ly_do = ts.chinh_theo_bang_cu(dict(AB), "giảm bao nhiêu?", nc_lm, ["lineCode", "month", "totalActualQty"],
                                        rows=bang_lm)
    g = ((plan or {}).get("args") or {}).get("group_by") or []
    check("B3 bang line x month -> truy van lai giu line + month (%s %s)" % (ly_do, plan),
          isinstance(plan, dict) and plan.get("kind") == "data" and "line" in g and "month" in g)
    # Bang tong T7+T8 (khong chieu thoi gian, ky 2 thang) -> truy van lai, them month
    nc_tong = dict(NC_H03, last_group_by=[])
    plan, ly_do = ts.chinh_theo_bang_cu(dict(AB), "giảm bao nhiêu?", nc_tong, ["totalPlanQty", "totalActualQty"],
                                        rows=[{"totalPlanQty": 1.0, "totalActualQty": 2.0}])
    check("B4 bang tong 2 thang -> truy van theo month (%s %s)" % (ly_do, plan), _la_truy_van_month(plan))
    # Nha may thu hai: giu DJVN cua ngu canh (khong roi ve TMS)
    plan, ly_do = ts.chinh_theo_bang_cu(dict(AB), "giảm bao nhiêu?", dict(NC_H03, factory_code="DJVN"), COT_H03,
                                        rows=BANG_H03)
    check("B4b ngu canh DJVN -> truy van DJVN (%s)" % plan,
          isinstance(plan, dict) and ((plan.get("args") or {}).get("factory") == "DJVN"))
    # Bang dang loc line -> khong dung ke hoach rieng (mat bo loc), ve luong cu (None) nhung VAN khong about_result
    plan, ly_do = ts.chinh_theo_bang_cu(dict(AB), "giảm bao nhiêu?", dict(NC_H03, line_codes=["MO01"]), COT_H03,
                                        rows=BANG_H03)
    check("B5 bang loc line -> luong cu, khong about_result (%s %s)" % (ly_do, plan), plan is None and ly_do)


def phan_c():
    # Bang hai ky, khong cot ke hoach -> tinh tu bang
    for cau in ("giảm bao nhiêu?", "how much did it drop?", "얼마나 줄었어?"):
        plan, ly_do = ts.chinh_theo_bang_cu(dict(AB), cau, NC_H03, COT_2KY, rows=BANG_2KY)
        check("C1 %r bang 2 ky khong ke hoach -> about_result (%s %s)" % (cau, ly_do, plan),
              plan == AB and ly_do is None)
    # Cau neu chi so co trong bang -> tinh tu bang
    plan, ly_do = ts.chinh_theo_bang_cu(dict(AB), "tỷ lệ lỗi tăng bao nhiêu?", NC_H03, COT_H03, rows=BANG_H03)
    check("C2 'ty le loi tang bao nhieu' bang co defect_percent -> about_result (%s %s)" % (ly_do, plan),
          plan == AB and ly_do is None)
    # Nguoi dung tu noi so voi ke hoach -> khong phai so ky
    for cau in ("giảm bao nhiêu so với kế hoạch?", "kế hoạch giảm bao nhiêu", "how much lower than plan?",
                "계획 대비 얼마나 줄었어?"):
        plan, ly_do = ts.chinh_theo_bang_cu(dict(AB), cau, NC_H03, COT_H03, rows=BANG_H03)
        check("C3 %r -> giu about_result (%s %s)" % (cau, ly_do, plan), plan == AB and ly_do is None)


def phan_d():
    # Cau about_result khong hoi muc tren bang H03 -> giu
    for cau in ("tổng là bao nhiêu?", "tháng nào cao hơn?", "giải thích bảng trên", "tại sao?"):
        plan, ly_do = ts.chinh_theo_bang_cu(dict(AB), cau, NC_H03, COT_H03, rows=BANG_H03)
        check("D1 %r -> giu about_result (%s %s)" % (cau, ly_do, plan), plan == AB and ly_do is None)
    # Khong phai so sanh ky: bang theo line mot thang
    nc_t8 = {"factory_code": "TMS", "last_entity": "production", "last_group_by": ["line"],
             "last_time_from": "2026-08-01", "last_time_to": "2026-08-31"}
    bang = [{"lineCode": "MO01", "totalPlanQty": 100, "totalActualQty": 82},
            {"lineCode": "CA01", "totalPlanQty": 100, "totalActualQty": 93}]
    plan, ly_do = ts.chinh_theo_bang_cu(dict(AB), "chênh bao nhiêu?", nc_t8, sorted(bang[0]), rows=bang)
    check("D2 bang line 1 thang -> giu about_result (%s %s)" % (ly_do, plan), plan == AB and ly_do is None)
    # Plan khac about_result khong dong vao
    sl = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS", "group_by": ["month"]}}
    plan, ly_do = ts.chinh_theo_bang_cu(dict(sl), "giảm bao nhiêu?", NC_H03, COT_H03, rows=BANG_H03)
    check("D3 data giu nguyen", plan == sl and ly_do is None)
    plan, ly_do = ts.chinh_theo_bang_cu({"kind": "chat"}, "giảm bao nhiêu?", NC_H03, COT_H03, rows=BANG_H03)
    check("D3b chat giu nguyen", plan == {"kind": "chat"} and ly_do is None)
    # Rac
    for nc, rows in ((None, BANG_H03), ("rac", BANG_H03), ([], None), (NC_H03, "rac"), (NC_H03, [1, 2]),
                     (NC_H03, [{}, {}]), ({"last_entity": "production", "last_group_by": "month"}, BANG_H03),
                     ({"last_entity": "khong_co", "last_group_by": ["month"]}, None)):
        try:
            plan, ly_do = ts.chinh_theo_bang_cu(dict(AB), "giảm bao nhiêu?", nc, COT_H03, rows=rows)
            ok = plan is None or isinstance(plan, dict)
        except Exception as e:  # noqa: BLE001
            ok, ly_do = False, "NEM:" + type(e).__name__
        check("D4 rac ctx=%r rows=%r khong nem (%s)" % (str(nc)[:20], str(rows)[:20], ly_do), ok)
    for cau in ("", "   ", None, "\ud800", "giảm bao nhiêu " * 3000):
        try:
            ts.chenh_ky_can_truy_van(cau, NC_H03, COT_H03, BANG_H03)
            ok = True
        except Exception:  # noqa: BLE001
            ok = False
        check("D5 cau rac %r khong nem" % str(cau)[:20], ok)


def phan_e():
    # GS E509/E510: routed by LLM ticket fields only (was text cue / dead E5 pin).
    # E4 picks data here, not about_result: the ticket states the month split
    # (group_by/chieu month) and a metric the table holds
    # (actual_production_qty via totalActualQty), so E4's split_with_metric
    # rule re-queries san_luong by month (period from context 2026-07-01..2026-08-31).
    # The bare ticket below is the control: with no ticket fields E4 proves no
    # difference and keeps about_result.
    e1_ticket = {"kind": "about_result", "args": {"factory": "TMS", "group_by": ["month"]},
                 "khung": {"chi_so": ["actual_production_qty"], "tham_chieu_cau_truoc": True}}
    c = TestClient(appmod.app, raise_server_exceptions=False)
    code, b = ask(c, "giảm bao nhiêu?", e1_ticket, "4e1", saved=NC_H03, bang=BANG_H03)
    req = json.dumps(Planner.requests, ensure_ascii=False, default=str)
    check("E1 H03.2 -> planner by month, 0 about_result (%s %s)" % (code, b.get("intent")),
          code == 200 and len(Planner.requests) >= 1 and "month" in req and Dem.about == 0
          and (b.get("intent") or {}).get("tuyen") != "about_result")
    code, b = ask(c, "giảm bao nhiêu?", AB, "4e1ctl", saved=NC_H03, bang=BANG_H03)
    check("E1ctl bare about_result ticket -> stays about_result, 0 planner (%s %s)" % (code, b.get("intent")),
          code == 200 and not Planner.requests and Dem.about == 1
          and (b.get("intent") or {}).get("tuyen") == "about_result")
    code, b = ask(c, "giảm bao nhiêu?", AB, "4e2", saved=NC_H03, bang=BANG_2KY)
    check("E2 bang 2 ky khong ke hoach -> bang cu, 0 planner (%s %s)" % (code, b.get("intent")),
          code == 200 and not Planner.requests and Dem.about == 1)


def phan_f():
    import yaml

    p = os.path.join(HERE, "eval", "cases_hoithoai.yaml")
    d = yaml.safe_load(open(p, encoding="utf-8"))
    cases = d.get("chains") if isinstance(d, dict) else d
    h03 = next((x for x in (cases or []) if isinstance(x, dict) and x.get("id") == "H03"), None)
    t2 = ((h03 or {}).get("turns") or [{}, {}])[1]
    e = t2.get("expect") or {}
    s = e.get("so_trong_tra_loi") or {}
    check("F1 eval H03.2 kiem muc giam theo ky (%s)" % s,
          t2.get("question") == "giảm bao nhiêu?" and s.get("fn") == "prod_drop_total" and s.get("metric") == "drop")


import io as _io  # noqa: E402

import logging  # noqa: E402

sys.stdout = _io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8") if not isinstance(sys.stdout, _io.TextIOWrapper) else sys.stdout
logging.disable(logging.NOTSET)
logging.getLogger().addHandler(BatLog())
logging.getLogger().setLevel(logging.INFO)
install()
try:
    phan_a()
    phan_b()
    phan_c()
    phan_d()
    phan_e()
    phan_f()
finally:
    restore()
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
