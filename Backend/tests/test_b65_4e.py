# -*- coding: utf-8 -*-
"""B65-4e — hoi quy chan deploy 55b96f7 (H03.2): "so sanh tong san luong T7 va T8/2026" -> "giam bao nhieu?"
bi xep about_result, LLM doc bang cu va tinh "giam so voi KE HOACH" (5 253 / 1 492) thay vi T7 -> T8 (43 833).

A. tool_selector.hoi_muc_doi (lop cau): tang / giam / chenh / hon / kem bao nhieu — vi co / khong dau, en, ko;
   cau khong hoi muc ("line nao giam nhieu nhat", "giam dan", "tang ca") khong khop; rac khong nem loi.
B/C/D. HAM-CHET V1 (GS E516): chinh_theo_bang_cu / chenh_ky_can_truy_van removed, no production
   caller; sections B, C and D called them directly and were removed with them. The period-delta
   rule now lives in route_plan_by_prior_table (ticket phep_tinh loai=chenh_ky), covered in E.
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


# HAM-CHET V1 (GS E516): chinh_theo_bang_cu / chenh_ky_can_truy_van removed, no production caller
# Sections B, C and D called them directly; hoi_muc_doi (kept) stays in section A,
# the live E4 path stays in section E.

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
    phan_e()
    phan_f()
finally:
    restore()
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
