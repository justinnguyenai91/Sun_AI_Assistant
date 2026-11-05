"""1B-G6b (S2): ontology pham_vi.<key>.phrases fills a scope key the LLM left out.

Input classes: key absent + one matching value (filled), absent + no phrase (unset),
absent + two values matched (unset, not sure -> do not act), key stated by the LLM
(LLM value kept), tool outside cong_cu (unset), resolved phrase removed from chua_hieu.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app.planner.hieu_cau import kiem_khung  # noqa: E402

errors = []
total = 0


def check(name, ok):
    global total
    total += 1
    if not ok:
        errors.append(name)
        print("SAI:", name)


def frame(question, tool="nhap_kho", pham_vi=None, chua_hieu=None):
    obj = {"kind": "data", "tool": tool, "args": {}, "missing": [],
           "khung": {"loai_cau": "data", "chu_the": "he_thong", "pham_vi": pham_vi or {},
                     "chua_hieu": chua_hieu or [], "tham_chieu_cau_truoc": False}}
    return kiem_khung(obj, question, {}) or {}


def scope(k):
    return (k.get("pham_vi") or {}).get("loai_nhap")


k = frame("Tháng này tình hình mua hàng và nhập hàng thế nào?")
check("filled_vi", (scope(k) or {}).get("gia_tri") == "mua")
k = frame("purchase receipts this month")
check("filled_en", (scope(k) or {}).get("gia_tri") == "mua")
k = frame("이번 달 구매 입고")
check("filled_ko", (scope(k) or {}).get("gia_tri") == "mua")
k = frame("nhập kho tháng 10")
check("no_phrase_unset", scope(k) is None)
k = frame("mua hàng và nhập thành phẩm tháng 10")
check("two_values_unset", scope(k) is None)
k = frame("hàng sản xuất nhập kho, không tính mua hàng",
          pham_vi={"loai_nhap": {"gia_tri": "san_xuat", "nguyen_van": "hàng sản xuất"}})
check("llm_value_kept", (scope(k) or {}).get("gia_tri") == "san_xuat")
k = frame("xuất kho mua hàng tháng 10", tool="xuat_kho")
check("other_tool_unset", scope(k) is None)
k = frame("tình hình mua hàng tháng này", chua_hieu=[{"nguyen_van": "mua hàng", "loai": "doi_tuong"}])
check("chua_hieu_cleared", not k.get("chua_hieu") and (scope(k) or {}).get("gia_tri") == "mua")
k = frame("tình hình mua hàng tháng này, line CA01 là gì",
          chua_hieu=[{"nguyen_van": "line CA01", "loai": "doi_tuong"}])
check("other_chua_hieu_kept", len(k.get("chua_hieu") or []) == 1)

print("DAT - 0 loi / %d ca" % total if not errors else "HONG - %d loi / %d ca" % (len(errors), total))
sys.exit(1 if errors else 0)
