# -*- coding: utf-8 -*-
"""B70a tester vong 3 — ca pha MOI (sau fda8f43). Dung lai khung gia cua test_b70a_ca.py.

Lop loi:
  S1  hoi_ca_truy_vet: cau so sanh / xep hang nguy trang ("lo nao ca nao loi nhieu") van chan; cau truy vet that qua.
  S2  khung gio: so do / ma line / ngay / phien ban KHONG phai khung; vi / en / ko / khong dau / NBSP / toan khu / U+2212 phai nhan.
  S3  ReDoS 30k ky tu moi regex moi < 0,5 s.
  S4  duong "which shift ..." co chieu shift: ra duong theo ca that (khong so ca ngay).
Chay: python tests/test_b70a_tester3.py (tu Backend). Khong goi Groq / MES / Redis / DB that.
"""
import os
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_src = open(os.path.join(_HERE, "test_b70a_ca.py"), encoding="utf-8").read().split("\nphan_a()\ninstall()")[0]
exec(compile(_src, "test_b70a_ca_head", "exec"))   # noqa: S102 — chi doc file test cung thu muc

from app.planner.domain_registry import chua_co_cong_cu  # noqa: E402


def src(body):
    return (body.get("intent") or {}).get("source")


def s1():
    TRUY_VET = ("lô LOT9 chạy máy nào, ca nào?", "lệnh WO123 chạy ca nào", "serial SN1 sản xuất ca nào?",
                "lô LOT9 chạy ca nào nhỉ", "lô LOT9 ca nào chạy, ai là tổ trưởng", "which machine and which shift produced lot LOT9?")
    for q in TRUY_VET:
        check("S1 truy vet that -> hoi_ca_truy_vet %r" % q, dau_hieu_ca.hoi_ca_truy_vet(q))
    SO_SANH = ("lô nào ca nào lỗi nhiều", "máy nào ca nào chạy kém", "lô LOT9 ca nào cao nhất", "lô LOT9 ca nào ít lỗi",
               "lô LOT9 ca nào tụt", "lô LOT9 ca nào lỗi nhiều hơn ca đêm", "lô LOT9 ca nào tệ nhất",
               "lot LOT9 which shift is worse", "lot LOT9 which shift is the best", "lot LOT9 which shift had the most defects",
               "lô LOT9 어느 교대 가장 많이", "lô LOT9 ca nào xếp hạng cao", "lô LOT9 ca đêm hay ca ngày nào cao hơn",
               "lô LOT9 ca nào chạy rồi ca đêm", "lot LOT9 which shift made the fewest",
               "lot LOT9 which shift was the biggest", "lot LOT9 which shift is slowest", "lot LOT9 which shift had bigger output",
               "lô LOT9 ca nào lớn nhất", "lô LOT9 ca nào chậm", "lô LOT9 ca nào sản xuất nhanh", "lô LOT9 ca nào vượt kế hoạch")
    for q in SO_SANH:
        check("S1 so sanh nguy trang KHONG truy vet %r" % q, not dau_hieu_ca.hoi_ca_truy_vet(q))
        code, body = ask(q, P("san_luong"))
        check("S1 chan %r [plan] (%s)" % (q, _mo_ta(code, body)), bi_chan(code, body))
        # 1B: no plan (selector failed) is "Sun is busy" with 0 MES, never a number (was: [none] -> shift gate)
        code, body = ask(q, None)
        check("S1 %r [busy] llm_busy, 0 MES (%s)" % (q, _mo_ta(code, body)),
              (body.get("intent") or {}).get("source") == "llm_busy" and not MES)
    for q in ("", "   ", None, 5, "ca nào", "lô LOT9", "which shift"):
        check("S1 dau vao la %r khong nem loi, khong truy vet" % (q,), dau_hieu_ca.hoi_ca_truy_vet(q) is False)


def s2():
    KHONG = ("line 7-9", "line 7-9h", "ca 1-2", "ca 1-2h", "ngày 7-9/10", "sản lượng 7-9/10", "2-5kg", "2-5 kg", "v7-9h",
             "3-5 lần", "lô 3-4h", "tháng 7-9", "quý 7-9", "25-27h", "7h-9 line", "sản lượng 7h - 9 ngày qua", "1.5-2h",
             "thứ 2-3h", "số 5-6h", "ca 2 - 3h", "sản lượng 15-20 hôm qua", "ca 1 - ca 2", "line 3-4 hôm qua",
             "từ 5g đến 10g trọng lượng", "mất 1h-2h")
    for q in KHONG:
        check("S2 KHONG phai khung gio %r" % q, not dau_hieu_ca.co_khung_gio(q))
    CO = ("sản lượng 7-9h hôm qua", "san luong 7-9 gio hom qua", "sản lượng 7 – 9h hôm qua", "sản lượng 7−9h hôm qua",
          "sản lượng 7‒9h hôm qua", "sản lượng ７－９h hôm qua", "sản lượng 7 - 9h hôm qua", "sản lượng 7～9h",
          "7시-9시 생산량 어제", "7시부터 9시 생산량", "7시~9 생산량", "7-9 giờ chiều", "từ 7 đến 9h", "from 7 to 9am",
          "7am-9", "7 to 9 pm", "1-2h hôm qua", "10-12 giờ", "7h-9", "07-09h", "07:00-09", "từ 6h đến 14h",
          "tu 6h den 14 hom nay", "7h - 9 hôm nay", "SẢN LƯỢNG 7-9H SÁNG NAY")
    for q in CO:
        check("S2 la khung gio %r" % q, dau_hieu_ca.co_khung_gio(q))
        code, body = ask("sản lượng line MO01 " + q, P("san_luong"))
        check("S2 khong ra so ca ngay %r (%s)" % (q, _mo_ta(code, body)), code == 200 and not MES)
    # ontology khong lech python o cau thuong gap (ontology chi la bo loc som)
    for q in ("sản lượng 7-9h hôm qua", "từ 7 đến 9 giờ sáng nay", "7:30~9 hôm nay", "from 7 to 9am"):
        o = chua_co_cong_cu(q, (), ())
        check("S2b ontology cung nhan khung gio %r" % q, bool(o and o.get("khoa") == "khung_gio"))


def s3():
    for s in ("7" * 30000, "7h " * 10000, "7-" * 15000, "7h" + " " * 30000 + "-", "7 h - " * 5000, "7h" + "-" * 30000,
              "7h " + "1" * 30000, "7h " + "a " * 15000 + "- 9", "7h" + " 1" * 15000, "ca " * 10000,
              "which shift " * 3000 + "lot", "lô 1 " * 6000, "ca nào " * 5000, "7h-" * 10000, "lô 9 ca nào " * 2500,
              "7" + " " * 30000 + "9h"):
        t = time.process_time()
        dau_hieu_ca.co_khung_gio(s)
        dau_hieu_ca.hoi_ca_truy_vet(s)
        dau_hieu_ca.loai_ca(s)
        chua_co_cong_cu(s, (), ())
        dt = time.process_time() - t
        check("S3 ReDoS %r... %.2fs" % (s[:12], dt), dt < 0.5)


def s4():
    # cau "which shift ..." co chieu shift: ke hoach CO shift thi qua, KHONG co thi chan; khong bao gio ra so cua ca ngay
    for q in ("which shift had the most output yesterday", "어느 교대가 가장 많아? 어제"):
        code, body = ask(q, P("san_luong"))
        check("S4 khong shift -> chan %r (%s)" % (q, _mo_ta(code, body)), bi_chan(code, body))
        code, body = ask(q, P("san_luong", ["shift"]))
        check("S4 co shift -> khong ca_chua_tach (nhom theo shift o planner, MES khong co tham so shift) %r (%s)" % (q, _mo_ta(code, body)),
              code == 200 and src(body) != "ca_chua_tach")


install()
try:
    for fn in (s1, s2, s3, s4):
        fn()
finally:
    restore()
print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
