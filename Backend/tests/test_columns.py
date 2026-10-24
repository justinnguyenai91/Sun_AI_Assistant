# -*- coding: utf-8 -*-
"""Kiem thu ten cot chuan (app/columns.py) + nhan hien thi + chi so tinh san.

Chay:  python tests/test_columns.py      (tu thu muc Backend). Khong goi LLM / MES.
"""
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.columns import standardize  # noqa: E402
from app.planner.metrics_insights import InsightsGenerator, MetricsComputer  # noqa: E402
from app.response_blocks import build_blocks, column_label  # noqa: E402

fails = 0


def check(name, cond, got=None):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


# 1. OEE "line" -> lineCode, giu thu tu cot
rows = standardize([{"line": "CA01", "oa_pct": 91.2, "oee_pct": 80.1}])
check("line -> lineCode", list(rows[0]) == ["lineCode", "oa_pct", "oee_pct"], list(rows[0]))

# 2. Ten cu theo ngon ngu -> ten chuan, gia tri so
rows = standardize([{"lineCode": "CA01", "Tỷ lệ đạt": "95.2%", "Lỗi %": "0.38%"},
                    {"lineCode": "CA02", "Achievement %": "88%", "Defect %": "1.5%"}])
check("vi -> chuan", rows[0] == {"lineCode": "CA01", "plan_attainment_percent": 95.2, "defect_percent": 0.38}, rows[0])
check("en -> chuan", rows[1] == {"lineCode": "CA02", "plan_attainment_percent": 88.0, "defect_percent": 1.5}, rows[1])

# 3. Co ca ten chuan va ten cu -> ten chuan thang, khong nhan doi cot
rows = standardize([{"lineCode": "CA01", "line": "XX", "plan_attainment_percent": 90.0, "Tỷ lệ đạt": "10%"}])
check("khong ghi de", rows[0] == {"lineCode": "CA01", "plan_attainment_percent": 90.0}, rows[0])

# 4. OEE ghep vao bang san xuat ("OA %") -> cung ten voi bang OEE rieng
rows = standardize([{"lineCode": "CA01", "OA %": 91.0, "OEE %": 70.5}])
check("OA % -> oa_pct", rows[0] == {"lineCode": "CA01", "oa_pct": 91.0, "oee_pct": 70.5}, rows[0])

# 5. "line" dang object
rows = standardize([{"line": {"code": "MO01", "name": "Molding"}}])
check("line object", rows[0] == {"lineCode": "MO01"}, rows[0])

# 6. Chi so tinh san: ten co dinh, gia tri so, KHONG doi theo ngon ngu
for loc in ("vi", "en"):
    r = MetricsComputer.enrich_rows([{"totalPlanQty": 200, "totalActualQty": 190, "totalDefectQty": 19}], locale=loc)[0]
    check("enrich %s" % loc, r.get("plan_attainment_percent") == 95.0 and r.get("defect_percent") == 10.0
          and r.get("yield_percent") == 90.0 and "Tỷ lệ đạt" not in r and "Achievement %" not in r, r)

# 7. Nhan hien thi theo ngon ngu
check("nhan vi", column_label("plan_attainment_percent", "vi") == "Tỷ lệ đạt %")
check("nhan en", column_label("plan_attainment_percent", "en") == "Achievement %")
check("nhan ko -> ko (BAI56 v5: co nhan ko)", column_label("lineCode", "ko") == "라인")
check("cot la -> giu khoa", column_label("Bắt đầu KH", "en") == "Bắt đầu KH")

# 8. Block bang dung nhan theo locale
payload = {"planner_result": {"data": [{"lineCode": "CA01", "plan_attainment_percent": 95.0}], "count": 1},
           "decision": {"entity": "production"}, "chat_text": "x"}
for loc, want in (("vi", "Tỷ lệ đạt %"), ("en", "Achievement %")):
    blocks = build_blocks(dict(payload), locale=loc)
    tbl = next((b for b in blocks if b.get("type") == "table"), None)
    lbl = {c["key"]: c["label"] for c in (tbl or {}).get("columns", [])}
    check("block %s" % loc, lbl.get("plan_attainment_percent") == want, lbl)

# 9. Insights: bang theo line -> xep hang dung ten line, KHONG noi xu huong
by_line = [{"lineCode": c, "plan_attainment_percent": v} for c, v in
           (("CA01", 99.0), ("CA02", 60.0), ("MO01", 85.0), ("SA01", 90.0), ("BA00", 88.0))]
ins = InsightsGenerator.generate_insights(by_line, locale="vi")
msgs = " | ".join(i["message"] for i in ins["insights"])
check("xep hang theo line", "CA01" in msgs and "CA02" in msgs, msgs)
check("khong xu huong khi khong co truc thoi gian", not any(i["type"] == "trend" for i in ins["insights"]), msgs)

# 10. Insights: bang theo ngay -> co xu huong, khong xep hang
# B65-1 (H42 b): xu huong la Σthuc te ÷ Σke hoach tung nua ky, nen bang can cot tu / mau; bang chi co cot % thi
# khong gop -> khong noi xu huong (khong lay trung binh cong %)
by_day = [{"date": "2026-09-%02d" % d, "lineCode": "CA01", "plan_attainment_percent": v,
           "totalActualQty": v, "totalPlanQty": 100}
          for d, v in ((1, 70.0), (2, 72.0), (3, 90.0), (4, 95.0))]
ins = InsightsGenerator.generate_insights(list(reversed(by_day)), locale="vi")
types = [i["type"] for i in ins["insights"]]
check("xu huong theo ngay", "trend" in types and "ranking" not in types, ins["insights"])

print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
