# -*- coding: utf-8 -*-
"""B54a1 — tester độc lập, vòng 1: thêm ca cố tình làm hỏng block source (ngoài ca planner/coder đã viết trong
tests/test_source_block_b54a1.py). Chỉ gọi build_blocks()/_method_for() trực tiếp (0 Groq/MES).

Ca thêm (lý do thêm — chưa có trong tests/test_source_block_b54a1.py):
  1. Metric lặp NGUYÊN VĂN ["defect_rate", "defect_rate"] -> method chỉ 1 phần tử (khử trùng theo khoá hỏi,
     không tạo 2 dòng cùng công thức).
  2. Hai cách hỏi khác nhau nhưng cùng công thức (["defect_rate", "defect_percent"]) -> KHÔNG bị khử trùng (khoá
     khử trùng theo chữ người hỏi dùng, không theo canonical) — ghi lại hành vi hiện tại để tránh hiểu nhầm là
     lỗi khi đọc code sau này.
  3. `pages`/`total_pages` là số nguyên ÂM (không phải NaN/chuỗi như coder đã test) -> None, không phải số âm.
  4. Danh sách scope đúng/vượt biên 50 phần tử (_SCOPE_MAX_ITEMS) -> giữ đúng 50, không rớt phần tử đầu.
  5. Chuỗi scope đúng/vượt biên 100 ký tự (_SCOPE_MAX_LEN), có dấu tiếng Việt nhiều byte -> cắt đúng 100 ký tự
     (không cắt giữa dấu làm hỏng UTF-8).
  6. Nhà máy lạ (không phải FAC01/DJVN1, vd "XYZ99") -> factory đi qua y nguyên, không bị chặn hay đổi.
  7. Tiếng Anh/Hàn trong scope (lineName "Line A", modelCode "모델1") -> giữ nguyên, không vỡ.
  8. Bảng có CỘT TRÙNG TÊN (hai khoá "lineCode" từ dict Python thì khoá sau thắng — mô phỏng bằng list record có
     cấu trúc lặp) -> build_blocks không crash, row_count vẫn đúng theo len(rows).
  9. decision.filters có cả "factoryCode" rỗng (chuỗi trắng) -> factory hiển thị None hay chuỗi trắng (ghi lại
     hành vi hiện tại, không bịa ra FAC01).

Chạy: python tests/test_source_block_b54a1_pha.py   (từ thư mục Backend). Không gọi Groq/MES.
"""
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.response_blocks import build_blocks, _method_for  # noqa: E402

fails = 0


def check(name, cond):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name)


ROWS = [{"lineCode": "L1", "qty": 5}, {"lineCode": "L2", "qty": 7}]


def resp(filters=None, ds=None, rows=ROWS, metrics=None):
    dec = {"entity": "production", "mode": "render", "filters": filters if filters is not None else
           {"factoryCode": "FAC01", "from": "2026-09-01", "to": "2026-09-30"}}
    if metrics is not None:
        dec["metrics"] = metrics
    r = {"decision": dec, "planner_result": {"data": rows}, "chat_text": "ok"}
    if ds is not None:
        r["data_source"] = ds
    return r


def src(r):
    b = [x for x in build_blocks(r) if x.get("type") == "source"]
    return b[0] if b else None


# 1. Metric lap nguyen van -> khu trung, 1 phan tu
m = _method_for(["defect_rate", "defect_rate"])
check("metric lap nguyen van -> 1 phan tu (%s)" % m, isinstance(m, list) and len(m) == 1
      and m[0]["metric"] == "defect_rate")

# 2. Hai ten khac nhau, cung cong thuc -> KHONG khu trung (ghi lai hanh vi hien tai)
m = _method_for(["defect_rate", "defect_percent"])
check("ten khac nhau cung cong thuc -> 2 phan tu, cung formula (%s)" % m,
      isinstance(m, list) and len(m) == 2 and m[0]["formula"] == m[1]["formula"]
      and {x["metric"] for x in m} == {"defect_rate", "defect_percent"})

# 3. pages / total_pages la so nguyen AM -> None, khong phai -5
b = src(resp(ds={"origins": ["mes_api"], "truncated": [{"pages": -5, "total_pages": -1}]}))
check("pages am -> None (%s)" % b["coverage"], b["coverage"]["pages_read"] is None
      and b["coverage"]["total_pages"] is None and b["coverage"]["complete"] is False)

# 4. Scope: dung 50 phan tu -> giu nguyen 50, khong rot phan tu dau; 51 phan tu -> cat ve 50, GIU 50 PHAN TU DAU
items50 = ["M%02d" % i for i in range(50)]
items51 = ["M%02d" % i for i in range(51)]
b = src(resp(filters={"factoryCode": "FAC01", "modelCodes": items50}, ds={"origins": ["kho"]}))
check("scope 50 phan tu -> giu du 50 (%d)" % len(b["scope"]["modelCodes"]), b["scope"]["modelCodes"] == items50)
b = src(resp(filters={"factoryCode": "FAC01", "modelCodes": items51}, ds={"origins": ["kho"]}))
check("scope 51 phan tu -> cat ve 50, giu 50 dau (%d, dau=%s)"
      % (len(b["scope"]["modelCodes"]), b["scope"]["modelCodes"][:1]),
      b["scope"]["modelCodes"] == items50)

# 5. Chuoi scope dung/vuot bien 100 ky tu, co dau tieng Viet (nhieu byte UTF-8) -> cat dung 100 KY TU, khong vo UTF-8
s99 = "à" * 99
s100 = "à" * 100
s101 = "à" * 101
b = src(resp(filters={"factoryCode": "FAC01", "lineName": s99}, ds={"origins": ["kho"]}))
check("scope 99 ky tu dau -> giu du", b["scope"]["lineName"] == s99)
b = src(resp(filters={"factoryCode": "FAC01", "lineName": s100}, ds={"origins": ["kho"]}))
check("scope 100 ky tu dau -> giu du", b["scope"]["lineName"] == s100)
b = src(resp(filters={"factoryCode": "FAC01", "lineName": s101}, ds={"origins": ["kho"]}))
check("scope 101 ky tu dau -> cat ve 100, khong vo UTF-8 (%d)" % len(b["scope"]["lineName"]),
      b["scope"]["lineName"] == s100 and b["scope"]["lineName"].encode("utf-8"))

# 6. Nha may la (khong phai FAC01/DJVN1) -> di qua y nguyen, khong bi chan/doi
b = src(resp(filters={"factoryCode": "XYZ99", "from": "2026-09-01", "to": "2026-09-30"}, ds={"origins": ["kho"]}))
check("nha may la XYZ99 -> giu nguyen (%s)" % b["factory"], b["factory"] == "XYZ99")

# 7. Tieng Anh / Han trong scope -> giu nguyen, khong vo
b = src(resp(filters={"factoryCode": "FAC01", "lineName": "Line A", "modelCode": "모델1"}, ds={"origins": ["kho"]}))
check("tieng Anh giu nguyen (%r)" % b["scope"].get("lineName"), b["scope"].get("lineName") == "Line A")
check("tieng Han giu nguyen (%r)" % b["scope"].get("modelCode"), b["scope"].get("modelCode") == "모델1")

# 8. Bang co "cot trung ten" (mo phong: list rows voi dict dung chung khoa, khoa sau thang khi dung) -> khong crash
rows_dup_key_src = [{"lineCode": "L1", "lineCode ": "bo"}, {"lineCode": "L2"}]  # 2 khoa khac nhau that (co dau cach)
b = src(resp(rows=rows_dup_key_src, ds={"origins": ["kho"]}))
check("rows co khoa gan trung ten -> khong crash, row_count dung (%s)" % (b["row_count"] if b else None),
      b is not None and b["row_count"] == 2)

# 9. factoryCode la chuoi trang -> khong bia FAC01, ghi lai dung gia tri (chuoi trang hoac None)
b = src(resp(filters={"factoryCode": "   ", "from": "2026-09-01", "to": "2026-09-30"}, ds={"origins": ["kho"]}))
check("factoryCode chuoi trang -> khong bi doi thanh FAC01 (%r)" % (b["factory"] if b else None),
      b is not None and b["factory"] != "FAC01")

print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
