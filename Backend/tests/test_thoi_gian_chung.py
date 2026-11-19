# -*- coding: utf-8 -*-
"""B64-0 — trung tam thoi gian: hieu_thoi_gian / co_thoi_gian / bo_cum_thoi_gian (time_expressions.py).

Moi lop cua Sun (B64-1..8) se doc thoi gian qua day thay vi tu viet regex. Bang duoi la nen chung:
  (1) ~60 cau vi/en/ko, ngay tham chieu co dinh (04:19 VN 11/10/2026 = 21:19 UTC 10/10), ranh nam,
      thang 2 thuong / nhuan. Mong doi TINH TAY (lich: 11/10/2026 la chu nhat, tuan T2 05/10 - CN 11/10),
      khong chep dau ra cua find().
  (2) bat bien voi find(): find() khac None -> dung mot phan tu moc cung from/to/key/text.
  (3) 40 cau tester B10s2b2f vong 1-3: [key chia_nhom] (moc sau "theo <don vi>" khong phai xin chia).
  (4) co_thoi_gian / bo_cum_thoi_gian; dau vao rong / None / chi khoang trang.
  (5) today=None doc gio_vn.hom_nay (gia duoc), khong tu lay gio may.
  (6) grep: regex thoi gian ngoai time_expressions.py / dw/* khong duoc TANG (B64-1..8 giam dan).
  (7) ReDoS: cau dai < 0,5 s.
Khong goi Groq / MES. Chay:  python tests/test_thoi_gian_chung.py      (tu thu muc Backend).
"""
import io
import os
import re
import sys
import time
from datetime import date, datetime, timezone

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import gio_vn  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


# 04:19 sang VN 11/10/2026 = 21:19 UTC 10/10: may 113 chay UTC van phai ra ngay 11/10
D = gio_vn.hom_nay(datetime(2026, 10, 10, 21, 19, tzinfo=timezone.utc))
CUOI_NAM = date(2026, 12, 31)      # thu 5
DAU_NAM = date(2027, 1, 1)         # thu 6
THANG2 = date(2026, 2, 28)         # thu 7, nam thuong
NHUAN = date(2028, 2, 29)          # thu 3, nam nhuan

M, H, C = "moc", "hoi_lai", "chia_nhom"

# (cau, ngay tham chieu, [(loai, from, to, text, do_chi_tiet), ...] theo vi tri)
BANG = [
    # ---------------------------------------------------------------- tieng Viet
    ("sản lượng hôm nay", D, [(M, "2026-10-11", "2026-10-11", "hôm nay", "ngay")]),
    ("lỗi hôm qua", D, [(M, "2026-10-10", "2026-10-10", "hôm qua", "ngay")]),
    ("lỗi hôm kia", D, [(M, "2026-10-09", "2026-10-09", "hôm kia", "ngay")]),
    ("sản lượng tuần này", D, [(M, "2026-10-05", "2026-10-11", "tuần này", "tuan")]),
    ("san luong tuan nay", D, [(M, "2026-10-05", "2026-10-11", "tuan nay", "tuan")]),
    ("lỗi tuần trước", D, [(M, "2026-09-28", "2026-10-04", "tuần trước", "tuan")]),
    ("OEE tháng này", D, [(M, "2026-10-01", "2026-10-31", "tháng này", "thang")]),
    ("OEE tháng trước", D, [(M, "2026-09-01", "2026-09-30", "tháng trước", "thang")]),
    ("sản lượng quý này", D, [(M, "2026-10-01", "2026-12-31", "quý này", "quy")]),
    ("sản lượng quý trước", D, [(M, "2026-07-01", "2026-09-30", "quý trước", "quy")]),
    ("sản lượng năm nay", D, [(M, "2026-01-01", "2026-12-31", "năm nay", "nam")]),
    ("sản lượng năm ngoái", D, [(M, "2025-01-01", "2025-12-31", "năm ngoái", "nam")]),
    ("lỗi từ đầu năm đến giờ", D, [(M, "2026-01-01", "2026-10-11", "từ đầu năm", "khoang")]),
    ("sản lượng từ đầu tháng", D, [(M, "2026-10-01", "2026-10-11", "từ đầu tháng", "khoang")]),
    # 7 ngay ket thuc chu nhat 11/10 = tron tuan T2-CN
    ("lỗi 7 ngày gần nhất", D, [(M, "2026-10-05", "2026-10-11", "7 ngày gần nhất", "tuan")]),
    ("lỗi 3 tháng gần nhất", D, [(M, "2026-07-12", "2026-10-11", "3 tháng gần nhất", "khoang")]),
    ("sản lượng tháng 9", D, [(M, "2026-09-01", "2026-09-30", "tháng 9", "thang")]),
    ("sản lượng tháng 12", D, [(M, "2025-12-01", "2025-12-31", "tháng 12", "thang")]),   # chua toi -> nam truoc
    ("sản lượng T8/2026", D, [(M, "2026-08-01", "2026-08-31", "T8/2026", "thang")]),
    ("sản lượng quý 3 năm 2026", D, [(M, "2026-07-01", "2026-09-30", "quý 3 năm 2026", "quy")]),
    ("sản lượng quý 4", D, [(M, "2026-10-01", "2026-12-31", "quý 4", "quy")]),
    ("sản lượng ngày 15/8", D, [(M, "2026-08-15", "2026-08-15", "ngày 15/8", "ngay")]),
    ("lỗi từ 1/9 đến 15/9", D, [(M, "2026-09-01", "2026-09-15", "từ 1/9 đến 15/9", "khoang")]),
    ("lỗi từ tháng 3 đến tháng 5", D, [(M, "2026-03-01", "2026-05-31", "từ tháng 3 đến tháng 5", "khoang")]),
    ("lỗi từ tháng 11 đến tháng 2", D, [(M, "2025-11-01", "2026-02-28", "từ tháng 11 đến tháng 2", "khoang")]),
    ("so sánh T9-T7", D, [(H, None, None, "T9-T7", None)]),
    ("lỗi thứ 2 tuần trước", D, [(M, "2026-09-28", "2026-09-28", "thứ 2 tuần trước", "ngay")]),
    ("lỗi chủ nhật tuần trước", D, [(M, "2026-10-04", "2026-10-04", "chủ nhật tuần trước", "ngay")]),
    ("sản lượng năm 2025", D, [(M, "2025-01-01", "2025-12-31", "năm 2025", "nam")]),
    ("LỖI HÔM QUA", D, [(M, "2026-10-10", "2026-10-10", "HÔM QUA", "ngay")]),
    ("so sánh hôm qua với tuần trước", D, [(M, "2026-10-10", "2026-10-10", "hôm qua", "ngay"),
                                          (M, "2026-09-28", "2026-10-04", "tuần trước", "tuan")]),
    ("lỗi theo tuần tháng trước", D, [(C, None, None, "theo tuần", "tuan"),
                                      (M, "2026-09-01", "2026-09-30", "tháng trước", "thang")]),
    ("lỗi theo tháng trong năm 2026", D, [(C, None, None, "theo tháng", "thang"),
                                          (M, "2026-01-01", "2026-12-31", "năm 2026", "nam")]),
    # B64-5 H->M: "tuan ngoai" nay la moc tuan truoc (YAML last_week), don vi nam trong moc -> khong chia
    ("lỗi theo tuần ngoái", D, [(M, "2026-09-28", "2026-10-04", "tuần ngoái", "tuan")]),
    ("lỗi theo tuần thứ 2", D, [(H, None, None, "theo tuần thứ 2", None)]),
    # B64-5 H->M: tuan ISO 3/2026 = T2 12/01 - CN 18/01 (01/01/2026 la thu 5 -> tuan 1 bat dau 29/12/2025)
    ("lỗi theo tuần 3 năm 2026", D, [(M, "2026-01-12", "2026-01-18", "tuần 3 năm 2026", "tuan")]),
    # B64-5 H->M: "tuan hien tai" = tuan nay (T2 05/10 - CN 11/10), khong con la "theo tuan" + moc now
    ("lỗi theo tuần hiện tại", D, [(M, "2026-10-05", "2026-10-11", "tuần hiện tại", "tuan")]),
    ("lỗi theo quy trình", D, []),
    ("lỗi tuần sau", D, [(M, "2026-10-12", "2026-10-18", "tuần sau", "tuan")]),   # B65-8b: ky tuong lai doc duoc (truoc: [])
    # ---------------------------------------------------------------- tieng Anh
    ("output today", D, [(M, "2026-10-11", "2026-10-11", "today", "ngay")]),
    ("defects yesterday", D, [(M, "2026-10-10", "2026-10-10", "yesterday", "ngay")]),
    ("output this week", D, [(M, "2026-10-05", "2026-10-11", "this week", "tuan")]),
    ("defects last week", D, [(M, "2026-09-28", "2026-10-04", "last week", "tuan")]),
    ("OEE this month", D, [(M, "2026-10-01", "2026-10-31", "this month", "thang")]),
    ("OEE last month", D, [(M, "2026-09-01", "2026-09-30", "last month", "thang")]),
    ("output last quarter", D, [(M, "2026-07-01", "2026-09-30", "last quarter", "quy")]),
    ("output this year", D, [(M, "2026-01-01", "2026-12-31", "this year", "nam")]),
    ("output last year", D, [(M, "2025-01-01", "2025-12-31", "last year", "nam")]),
    ("defects last 7 days", D, [(M, "2026-10-05", "2026-10-11", "last 7 days", "tuan")]),
    ("defects past 2 weeks", D, [(M, "2026-09-28", "2026-10-11", "past 2 weeks", "khoang")]),
    ("output September 2026", D, [(M, "2026-09-01", "2026-09-30", "September 2026", "thang")]),
    ("output Q3 2026", D, [(M, "2026-07-01", "2026-09-30", "Q3 2026", "quy")]),
    ("defects from 1/9 to 15/9", D, [(M, "2026-09-01", "2026-09-15", "from 1/9 to 15/9", "khoang")]),
    ("output year to date", D, [(M, "2026-01-01", "2026-10-11", "year to date", "khoang")]),
    ("defects last Monday", D, [(M, "2026-09-28", "2026-09-28", "last Monday", "ngay")]),
    ("output in May", D, [(M, "2026-05-01", "2026-05-31", "in May", "thang")]),
    ("output between 2024 and 2025", D, [(M, "2024-01-01", "2025-12-31", "between 2024 and 2025", "khoang")]),
    ("defects by week", D, [(C, None, None, "by week", "tuan")]),
    ("defect by week last month", D, [(C, None, None, "by week", "tuan"),
                                      (M, "2026-09-01", "2026-09-30", "last month", "thang")]),
    # B64-5 v4 (dieu phoi 12/10): "<chia> of <moc ro>" = chia trong ky da noi ro (nhu 6cbb0e1), khong hoi thua
    ("defect by week of Sep 2026", D, [(C, None, None, "by week", "tuan"),
                                       (M, "2026-09-01", "2026-09-30", "Sep 2026", "thang")]),
    ("lỗi theo tuần của tháng 9/2026", D, [(C, None, None, "theo tuần", "tuan"),
                                           (M, "2026-09-01", "2026-09-30", "tháng 9/2026", "thang")]),
    ("by month of 2026", D, [(C, None, None, "by month", "thang"),
                             (M, "2026-01-01", "2026-12-31", "of 2026", "nam")]),
    # sau chu noi la tu mo ho / 'now' -> van hoi lai
    ("theo tuần của tuần 3", D, [(H, None, None, "theo tuần của", None), (H, None, None, "tuần 3", None)]),
    ("by week of now", D, [(H, None, None, "by week of", None), (M, "2026-10-11", "2026-10-11", "now", "ngay")]),
    # ---------------------------------------------------------------- tieng Han
    ("오늘 생산량", D, [(M, "2026-10-11", "2026-10-11", "오늘", "ngay")]),
    ("어제 불량", D, [(M, "2026-10-10", "2026-10-10", "어제", "ngay")]),
    ("그저께 불량", D, [(M, "2026-10-09", "2026-10-09", "그저께", "ngay")]),
    ("이번 주 생산량", D, [(M, "2026-10-05", "2026-10-11", "이번 주", "tuan")]),
    ("지난주 불량", D, [(M, "2026-09-28", "2026-10-04", "지난주", "tuan")]),
    ("이번 달 OEE", D, [(M, "2026-10-01", "2026-10-31", "이번 달", "thang")]),
    ("지난달 OEE", D, [(M, "2026-09-01", "2026-09-30", "지난달", "thang")]),
    ("올해 생산량", D, [(M, "2026-01-01", "2026-12-31", "올해", "nam")]),
    ("작년 생산량", D, [(M, "2025-01-01", "2025-12-31", "작년", "nam")]),
    ("2026년 3분기 생산량", D, [(M, "2026-07-01", "2026-09-30", "2026년 3분기", "quy")]),
    ("지난 분기 생산량", D, [(M, "2026-07-01", "2026-09-30", "지난 분기", "quy")]),
    ("9월 생산량", D, [(M, "2026-09-01", "2026-09-30", "9월", "thang")]),
    ("최근 7일 불량", D, [(M, "2026-10-05", "2026-10-11", "최근 7일", "tuan")]),
    ("주별 불량", D, [(C, None, None, "주별", "tuan")]),
    # ---------------------------------------------------------------- ranh nam (31/12/2026 thu 5)
    ("tuần này", CUOI_NAM, [(M, "2026-12-28", "2027-01-03", "tuần này", "tuan")]),
    ("hôm qua", CUOI_NAM, [(M, "2026-12-30", "2026-12-30", "hôm qua", "ngay")]),
    ("tháng 12", CUOI_NAM, [(M, "2026-12-01", "2026-12-31", "tháng 12", "thang")]),
    ("quý này", CUOI_NAM, [(M, "2026-10-01", "2026-12-31", "quý này", "quy")]),
    # 01/01/2027 thu 6
    ("hôm qua", DAU_NAM, [(M, "2026-12-31", "2026-12-31", "hôm qua", "ngay")]),
    ("tuần trước", DAU_NAM, [(M, "2026-12-21", "2026-12-27", "tuần trước", "tuan")]),
    ("tháng trước", DAU_NAM, [(M, "2026-12-01", "2026-12-31", "tháng trước", "thang")]),
    ("quý trước", DAU_NAM, [(M, "2026-10-01", "2026-12-31", "quý trước", "quy")]),
    ("năm ngoái", DAU_NAM, [(M, "2026-01-01", "2026-12-31", "năm ngoái", "nam")]),
    ("tháng 12", DAU_NAM, [(M, "2026-12-01", "2026-12-31", "tháng 12", "thang")]),
    ("7 ngày gần nhất", DAU_NAM, [(M, "2026-12-26", "2027-01-01", "7 ngày gần nhất", "khoang")]),
    # ---------------------------------------------------------------- thang 2 (28/02/2026, nam thuong)
    ("tháng này", THANG2, [(M, "2026-02-01", "2026-02-28", "tháng này", "thang")]),
    ("1 tháng gần nhất", THANG2, [(M, "2026-01-29", "2026-02-28", "1 tháng gần nhất", "khoang")]),
    ("ngày 29/2", THANG2, []),                     # 29/02/2026 khong ton tai -> khong co moc
    # 29/02/2028 (nam nhuan, thu 3)
    ("hôm nay", NHUAN, [(M, "2028-02-29", "2028-02-29", "hôm nay", "ngay")]),
    ("tháng này", NHUAN, [(M, "2028-02-01", "2028-02-29", "tháng này", "thang")]),
    ("ngày 29/2", NHUAN, [(M, "2028-02-29", "2028-02-29", "ngày 29/2", "ngay")]),
    ("tuần này", NHUAN, [(M, "2028-02-28", "2028-03-05", "tuần này", "tuan")]),
    ("1 năm gần nhất", NHUAN, [(M, "2027-03-01", "2028-02-29", "1 năm gần nhất", "khoang")]),
    # ---------------------------------------------------------------- B65-8 L1 (H34: ky lien = mot khoang; roi = hoi lai)
    ("sản lượng Q3 và Q4 năm 2026", D, [(M, "2026-07-01", "2026-12-31", "Q3 và Q4 năm 2026", "khoang")]),
    ("sản lượng quý 3 và quý 4", D, [(M, "2026-07-01", "2026-12-31", "quý 3 và quý 4", "khoang")]),
    ("quy 3 va quy 4 nam 2026", D, [(M, "2026-07-01", "2026-12-31", "quy 3 va quy 4 nam 2026", "khoang")]),
    ("Q3 and Q4 2026", D, [(M, "2026-07-01", "2026-12-31", "Q3 and Q4 2026", "khoang")]),
    ("2026년 3분기와 4분기", D, [(M, "2026-07-01", "2026-12-31", "2026년 3분기와 4분기", "khoang")]),
    ("lỗi Q1 và Q3 năm 2026", D, [(H, "2026-01-01", "2026-03-31", "Q1", "quy"),
                                 (H, "2026-07-01", "2026-09-30", "Q3 năm 2026", "quy")]),
    ("tháng 7 và tháng 8", D, [(M, "2026-07-01", "2026-08-31", "tháng 7 và tháng 8", "khoang")]),
    ("tháng 1 và tháng 3", D, [(H, "2026-01-01", "2026-01-31", "tháng 1", "thang"),
                              (H, "2026-03-01", "2026-03-31", "tháng 3", "thang")]),
    ("T8/2025 và T9/2026", D, [(H, "2025-08-01", "2025-08-31", "T8/2025", "thang"),
                              (H, "2026-09-01", "2026-09-30", "T9/2026", "thang")]),
    ("Q4 2025 và Q1 2026", D, [(M, "2025-10-01", "2026-03-31", "Q4 2025 và Q1 2026", "khoang")]),
    ("tháng 12 và tháng 1", D, [(M, "2025-12-01", "2026-01-31", "tháng 12 và tháng 1", "khoang")]),
    ("quý 4 và quý 1", D, [(H, None, None, "quý 4", None), (H, None, None, "quý 1", None)]),
    ("T2 T8 T3", D, [(H, None, None, "T2 T8 T3", None)]),
    ("between November and February", D, [(M, "2025-11-01", "2026-02-28", "between November and February", "khoang")]),
    ("quý 5 năm 2026", D, [(H, None, None, "quý 5", None), (M, "2026-01-01", "2026-12-31", "năm 2026", "nam")]),
    ("Q0 năm 2026", D, [(H, None, None, "Q0 năm 2026", None)]),
    ("3~4분기", D, [(H, None, None, "3~4분기", None)]),
    ("2026년 1분기에서 3분기까지", D, [(M, "2026-01-01", "2026-09-30", "2026년 1분기에서 3분기까지", "khoang")]),
    ("từ quý 3 tới hết quý 4 năm nay", D, [(M, "2026-07-01", "2026-12-31", "từ quý 3 tới hết quý 4 năm nay", "khoang")]),
    ("quý 3 đến hết quý 4 2026", D, [(M, "2026-07-01", "2026-12-31", "quý 3 đến hết quý 4 2026", "khoang")]),
    ("Q3 năm 2026 tới tháng 11", D, [(M, "2026-07-01", "2026-11-30", "Q3 năm 2026 tới tháng 11", "khoang")]),
    ("지난 0일간", D, [(H, None, None, "지난 0일간", None)]),
    ("đầu năm 2026", D, [(H, None, None, "đầu năm 2026", None)]),
    ("SN 3/9/2026-20/9/2026-001", D, []),
    ("lỗi mã Q1-Q2 ngày 5/10/2026", D, [(M, "2026-10-05", "2026-10-05", "ngày 5/10/2026", "ngay")]),
    ("31/12/2025 - 01/01/2026", D, [(M, "2025-12-31", "2026-01-01", "31/12/2025 - 01/01/2026", "khoang")]),
    ("T8​-​T9", D, [(M, "2026-08-01", "2026-09-30", "T8​-​T9", "khoang")]),
    ("3/9/2026−20/9/2026", D, [(M, "2026-09-03", "2026-09-20", "3/9/2026−20/9/2026", "khoang")]),
    ("lệnh 01-31/08/2026", D, [(M, "2026-08-01", "2026-08-31", "01-31/08/2026", "thang")]),
    # ------------------------------------------------ B65-8 L2: "nay" dung rieng + khung gio
    ("sản lượng TMS nay thế nào", D, [(M, "2026-10-11", "2026-10-11", "nay", "ngay")]),
    ("sản lượng TMS​nay​thế nào", D, [(M, "2026-10-11", "2026-10-11", "nay", "ngay")]),
    ("san luong TMS nay the nao", D, []),
    ("may nay loi gi", D, []),
    ("nay mai giao hàng", D, []),
    ("sản lượng từ nay", D, []),
    ("lỗi xưa nay", D, []),
    ("mấy nay lỗi gì", D, []),
    ("sản lượng từ 19h04 đến 20h04", D, [(M, "2026-10-11", "2026-10-11", "từ 19h04 đến 20h04", "ngay")]),
    ("lỗi 19:04–20:04 hôm qua", D, [(M, "2026-10-10", "2026-10-10", "19:04–20:04", "ngay"),
                                    (M, "2026-10-10", "2026-10-10", "hôm qua", "ngay")]),
    ("output from 7pm to 8pm", D, [(M, "2026-10-11", "2026-10-11", "from 7pm to 8pm", "ngay")]),
    ("19시~20시 생산량", D, [(M, "2026-10-11", "2026-10-11", "19시~20시", "ngay")]),
    ("từ 22h đến 2h", D, [(H, None, None, "từ 22h đến 2h", None)]),
    ("tháng 9 từ 7h đến 9h", D, [(M, "2026-09-01", "2026-09-30", "tháng 9", "thang"),
                                 (H, None, None, "từ 7h đến 9h", None)]),
]


def rut(x):
    return (x["loai"], x["from"], x["to"], x["text"], x["do_chi_tiet"])


def case_bang():
    for q, ref, want in BANG:
        got = te.hieu_thoi_gian(q, ref)
        check("(1) %s [%s]" % (q, ref), [rut(x) for x in got] == want, [rut(x) for x in got])
        # span tren cau goc, cau[span] == text; xep theo vi tri, khong chong
        cuoi = 0
        for x in got:
            a, b = x["span"]
            check("(1) span %s: %r" % (q, x["text"]), q[a:b] == x["text"] and a >= cuoi, x["span"])
            cuoi = b
        for (loai, _f, _t, text, _c), x in zip(want, got):
            i = q.find(text)
            check("(1) span tinh tay %s: %r" % (q, text), x["span"] == (i, i + len(text)), x["span"])


def case_bat_bien():
    for q, ref, _w in BANG + [(q, D, None) for q in CAU_B10]:
        f = te.find(q, ref)
        # B64-5 v3: co phan tu hoi_lai -> ca ky chua ro -> find() phai None (khong tra moc con lai)
        if any(x["loai"] == "hoi_lai" for x in te.hieu_thoi_gian(q, ref)):
            check("(2) co hoi_lai -> find() None: %s" % q, f is None, f)
        if f is None:
            continue
        cung = [x for x in te.hieu_thoi_gian(q, ref) if x["loai"] == "moc"
                and (x["from"], x["to"], x["key"], x["text"]) == (f["from"], f["to"], f["key"], f["text"])]
        check("(2) find() co moc tuong ung dung 1 lan: %s" % q, len(cung) == 1, (f, cung))
    # find() khong doi: vai ca co dinh (tinh tay)
    check("(2) find hôm nay", te.find("hôm nay", D)["from"] == "2026-10-11")
    check("(2) find uu tien YAML (tuan truoc truoc hom qua)",
          te.find("so sánh hôm qua với tuần trước", D)["key"] == "last_week")
    check("(2) find T9-T7 -> None", te.find("so sánh T9-T7", D) is None)


# ---------------------------------------------------------------- (3) tester B10s2b2f vong 1-3
NHOM_MOC = (
    # vong 1: moc sau "theo <don vi>" -> khong xin chia
    "lỗi theo năm ngoái", "lỗi theo tuần ngoái", "lỗi theo tuần vừa rồi", "lỗi theo năm vừa qua",
    "lỗi theo tuần hiện tại", "lỗi theo tuần gần nhất", "lỗi theo tuần cuối", "lỗi theo tuần đầu tháng",
    "lỗi theo tuần thứ 2", "lỗi theo quý vừa rồi", "lỗi theo năm NGOAI",
    # vong 3
    "lỗi theo quý 3 năm 2026", "lỗi theo quý 3 năm nay", "lỗi theo quý 2 năm ngoái", "lỗi theo quý 1 năm 2025",
    "lỗi theo quý 4 năm 2025", "lỗi theo quý III năm 2025", "lỗi theo tuần 3 năm 2026",
    "lỗi theo tuần này", "lỗi theo tháng trước", "lỗi theo năm 2026 ở TMS", "lỗi theo quý 3", "lỗi theo tháng 9",
    "sản lượng theo ca 2 hôm qua", "lỗi theo tháng 9 năm 2026",
)
NHOM_TUAN = (
    "lỗi theo tuần", "lỗi mỗi tuần", "LOI THEO TUAN", "lỗi theo   tuần", "defects per week",
    "lỗi theo tuần ở TMS", "lỗi theo tuần của FAC01", "lỗi theo tuần cho DJVN",
    "defect by week this month", "defect by week last month", "defect by week last 3 months",
    "lỗi theo tuần 3 tháng gần nhất", "lỗi theo tuần ngày 5/9",
    # B64-5 v4: chuyen tu NHOM_MOC — "of <moc ro>" la chia trong ky (dieu phoi 12/10)
    "defect by week of Sep 2026", "lỗi theo tuần của tháng 9/2026", "theo tuần của năm nay",
    "loi theo tuan cua thang 9/2026", "DEFECT BY WEEK IN SEP 2026", "lỗi theo tuần trong tháng 9/2026",
    "lỗi theo tuần​ của tháng 9/2026", "lỗi theo tuần của năm ngoái",
)
CAU_B10 = NHOM_MOC + NHOM_TUAN + ("lỗi theo linh kiện",)


def case_b10():
    def chia(q):
        return [x["key"] for x in te.hieu_thoi_gian(q, D) if x["loai"] == "chia_nhom"]
    for q in NHOM_MOC:
        check("(3) moc khong phai chia: " + q, chia(q) == [], chia(q))
    for q in NHOM_TUAN:
        check("(3) chia theo tuan: " + q, chia(q) == ["week"], chia(q))
    check("(3) theo linh kien khong phai thoi gian", chia("lỗi theo linh kiện") == [])
    # cac don vi khac, vi/en/ko
    for q, k in (("sản lượng theo ngày", "day"), ("lỗi từng tháng", "month"), ("doanh số theo quý", "quarter"),
                 ("output each year", "year"), ("output by month", "month"), ("월별 불량", "month"),
                 ("분기별 생산량", "quarter"), ("theo nam", "year")):
        check("(3) %s -> %s" % (q, k), chia(q) == [k], chia(q))
    check("(3) hai cum chia", chia("lỗi theo tuần và theo tháng") == ["week", "month"])
    check("(3) theo tuan tu khong phai chia", chia("làm theo tuần tự") == [])


# ---------------------------------------------------------------- (4) co_thoi_gian / bo_cum
def case_tien_ich():
    for q in ("", "   ", None, "\n\t"):
        check("(4) rong %r -> []" % (q,), te.hieu_thoi_gian(q, D) == [])
        check("(4) rong %r -> co_thoi_gian False" % (q,), te.co_thoi_gian(q, D) is False)
        check("(4) rong %r -> bo_cum ''" % (q,), te.bo_cum_thoi_gian(q, D) == "")
    for q, want in (("hôm nay", True), ("lỗi theo tuần", False), ("lỗi theo tuần ngoái", True),
                    ("T9-T7", True), ("lỗi theo linh kiện", False), ("defect by week last month", True)):
        check("(4) co_thoi_gian %s" % q, te.co_thoi_gian(q, D) is want)
    for q, want in (("lỗi theo tuần tháng trước ở TMS", "lỗi theo tuần ở TMS"),
                    ("  hôm nay   TMS  ", "TMS"),
                    # B64-5: "tuan ngoai" la moc, bo moc giu "theo" (giong "lỗi theo tháng 9" -> "lỗi theo")
                    ("lỗi theo tuần ngoái", "lỗi theo"),
                    ("so sánh hôm qua với tuần trước line 3", "so sánh với line 3"),
                    ("lỗi theo linh kiện", "lỗi theo linh kiện")):
        check("(4) bo_cum %r" % q, te.bo_cum_thoi_gian(q, D) == want, te.bo_cum_thoi_gian(q, D))
    # ky tu trang la (viet bang escape, quy tac 8): NBSP / tab / xuong dong la khoang trang;
    # ky tu rong 0 giua don vi va tu chi moc khong duoc bien "tuan ngoai" thanh chia
    def loai(q):
        return [(x["loai"], x["key"]) for x in te.hieu_thoi_gian(q, D)]
    check("(4) NBSP giua theo va tuan", loai("lỗi theo\xa0tuần") == [("chia_nhom", "week")], loai("lỗi theo\xa0tuần"))
    check("(4) tab/xuong dong", loai("lỗi\ttheo\ntuần") == [("chia_nhom", "week")], loai("lỗi\ttheo\ntuần"))
    # B64-5: "tuan<rong 0> ngoai" nay la moc tuan truoc (YAML cho phep ky tu rong 0 giua hai tu);
    # dieu can giu van la: KHONG thanh chia nhom. Ca hoi lai qua ky tu rong 0 kiem o "tuan<rong 0> thu 2".
    for zw in ("​", "﻿", "⁠"):
        q = "lỗi theo tuần" + zw + " ngoái"
        check("(4) rong 0 %r: tuan ngoai la moc, khong chia" % zw, loai(q) == [("moc", "last_week")], loai(q))
        q = "lỗi theo tuần" + zw + " thứ 2"
        check("(4) rong 0 %r truoc tu chi moc -> hoi lai" % zw, loai(q) == [("hoi_lai", "week")], loai(q))
    for q in ("hôm nay\ud800", "\x00hôm nay", "hôm nay\x07"):
        check("(4) Cc / surrogate le khong vo: %r" % q, [x["from"] for x in te.hieu_thoi_gian(q, D)] == ["2026-10-11"])
    # T2-T6 trong xuong la thu 2 den thu 6, khong phai thang (giong find)
    check("(4) T2-T6 khong la moc", te.hieu_thoi_gian("sản lượng T2-T6", D) == [], te.hieu_thoi_gian("sản lượng T2-T6", D))
    # khoang trang dau cau: span van tinh tren cau goc
    x = te.hieu_thoi_gian("   lỗi hôm qua", D)
    check("(4) span cau co khoang trang dau", x and x[0]["span"] == (7, 14), x and x[0]["span"])


# ---------------------------------------------------------------- (5) today=None -> gio_vn
def case_hom_nay():
    goc = gio_vn.hom_nay
    try:
        gio_vn.hom_nay = lambda now=None: date(2026, 12, 31)
        x = te.hieu_thoi_gian("hôm nay")
        check("(5) today=None doc gio_vn.hom_nay", x and x[0]["from"] == "2026-12-31", x)
        check("(5) find today=None cung doc gio_vn", (te.find("hôm nay") or {}).get("from") == "2026-12-31")
        check("(5) today_vn = gio_vn", te.today_vn() == date(2026, 12, 31))
    finally:
        gio_vn.hom_nay = goc
    check("(5) 21:19 UTC 10/10 = 11/10 VN", D == date(2026, 10, 11))
    src = open(os.path.join(BACKEND, "app", "planner", "time_expressions.py"), encoding="utf-8").read()
    check("(5) khong chep mui gio rieng", "timezone(" not in src and "datetime.now" not in src)


# ---------------------------------------------------------------- (6) grep regex thoi gian ngoai trung tam
# Chup o 7c7fb58 (sun/job). B64-1..8 giam dan, KHONG duoc tang; file moi khong duoc them.
# Muon them regex thoi gian -> them cach noi vao config/time_expressions.yaml.
CHO_PHEP = {
    "app/adapters/dw_reader.py": 1,
    "app/adapters/tra_kho_llm.py": 3,
    "app/ai/chi_ra_top.py": 1,
    "app/app.py": 3,                            # B65-4b: gac thoi gian doc span trung tam (22 -> 5 -> 4); +1 B81 _LENH_KO_RE: "해 줘" (lam giup) bi dem nham la 해 (nam); KHOAN-NHOM-0811-V7: 5 -> 4 (SIET xuong, khong nang) — dong regex bieu do da roi khoi app.py tu thu hoach C2 (sang chart_spec, roi thay bang time_expressions o V6) nen dem that chi con 4; ha muc de check nhay "+1 dong -> vuot muc" cua tester lai bat duoc; GS E647 (E300): 4 -> 3 (TIGHTENED, not raised) — the candidate holds only 3 time regexes in app.py after the intent parser removal, so the tester "+1 line -> over budget" check bites again
    # B69: chi tra CO/KHONG co tu chi ky (khong tinh ky) — cum viet tat "hqua"/"tuần trc" ma bo doc khong nhan;
    # tach rieng vi time_expressions dang co viec khac sua (B65-8)
    # B69 v2 (4 -> 8): lop cau truc "N đơn vị trước / ago / 전", "last|this + đơn vị" thay cho danh sach cum co dinh
    "app/planner/dau_hieu_thoi_gian.py": 8,
    # B70a: KHONG doc ky — nhan biet CA: "주간" (ca ngay; bo khi chac la "tuan": 2주간 / 주간 보고) va loai "cả tháng /
    # cả tuần" go khong dau sau "trong ca / 3 ca". Ky van chi tu time_expressions.
    # B70a v2 (5 -> 6): "ca hôm qua / hôm nay" CO DAU = mot ca (khong doc ky; ban khong dau la "cả hôm qua")
    # B70a v3 (6 -> 7): khung gio mot dau — so tran dung truoc don vi dem / ky ("7h - 9 ngày") khong phai moc gio
    # (chi LOAI, khong doc ky)
    # B65-8c (7 -> 8): nhan biet khung gio con sot ("between 7 and 9 am", "T7-9h", "7.10-9.10 hôm qua") de HOI LAI — khong doc ky
    "app/planner/dau_hieu_ca.py": 8,
    "app/planner/semantic_resolver.py": 18,     # B64-5: bo tuan ISO / quy / thang ISO / truoc-sau (23 -> 18)
    "app/planner/tool_selector.py": 5,
    "app/response_blocks.py": 1,
    "app/services/data_freshness.py": 35,
}
_LOP = re.compile(r"\[([^\]\\])[^\]]*\]")          # tu[aầ]n -> tuan
_ESC = re.compile(r"\\[a-zA-Z]")                   # \s, \d -> khoang trang
_DONG_RE = re.compile(r"\bre\.|(?<![A-Za-z0-9_])[rR][bB]?[\"']")
_TU_TG = re.compile(r"(?<![a-z])(?:tuần|tháng|quý|năm|hôm|tuan|thang|quy|nam|hom)(?![a-zà-ỹ])"
                    r"|(?<![a-z])(?:week|month|quarter|year)|주|월|분기|년", re.I)


def dem_regex_thoi_gian():
    dem = {}
    for goc, _d, files in os.walk(os.path.join(BACKEND, "app")):
        for fn in files:
            if not fn.endswith(".py"):
                continue
            rel = os.path.relpath(os.path.join(goc, fn), BACKEND).replace(os.sep, "/")
            if rel == "app/planner/time_expressions.py" or rel.startswith("app/dw/"):
                continue
            with open(os.path.join(goc, fn), encoding="utf-8") as fh:
                for ln in fh:
                    if _DONG_RE.search(ln) and _TU_TG.search(_ESC.sub(" ", _LOP.sub(r"\1", ln))):
                        dem[rel] = dem.get(rel, 0) + 1
    return dem


def case_grep():
    dem = dem_regex_thoi_gian()
    for rel, n in sorted(dem.items()):
        check("(6) %s: %d dong regex thoi gian (toi da %d) — dung time_expressions.hieu_thoi_gian"
              % (rel, n, CHO_PHEP.get(rel, 0)), n <= CHO_PHEP.get(rel, 0))
    # mau grep bat duoc cach viet thuong gap
    for ln in ('X = re.compile(r"theo\\s+tu[aầ]n")', "re.search(r'\\bweeks?\\b', t)", 'P = r"th[aá]ng\\s*\\d"'):
        check("(6) mau grep bat: " + ln, bool(_DONG_RE.search(ln) and _TU_TG.search(_ESC.sub(" ", _LOP.sub(r"\1", ln)))))
    check("(6) mau grep bo qua 'name'", not _TU_TG.search('re.compile(r"name")'))


# ---------------------------------------------------------------- (7) ReDoS
def case_redos():
    for L in ("theo tuần " * 1000, "a" * 10000, "lỗi theo tuần " * 700, "hôm nay " * 2500):
        for f in (te.hieu_thoi_gian, te.find):
            t0 = time.process_time()
            f(L, D)
            dt = time.process_time() - t0
            check("(7) %s %d ky tu < 0,5 s" % (f.__name__, len(L)), dt < 0.5, round(dt, 3))
    # B65-4b: hai bo lap khoang trang ke nhau ("@KT@[?.!]*@KT@$", "@KT@(?:of)?@KT@") la O(n^2) khi cum
    # khop dau roi gap nhieu khoang trang va mot chu thua. Moi mau ky_mo_ho phai co mot cau mau o day
    # (kiem ben duoi) de mau moi them vao cung bi do thoi gian.
    mau_ky = ["dạo này", "gần đây", "ngày vừa qua", "vừa qua", "cuối tháng", "đầu năm", "ngày mai",
              "ngày thứ 2", "thứ 2", "chủ nhật", "since", "so far", "tomorrow", "past week"]
    ky = next(e for e in te._load()["entries"] if e["key"] == "ky_mo_ho")
    for _, p in ky["patterns"]:
        check("(7) mau ky_mo_ho co cau mau do ReDoS: " + p.pattern[:50], any(p.search(m) for m in mau_ky))
    for a in mau_ky + ["week 5", "wk 5", "month 13", "weeks 3 to 5"]:
        L = a + " " * 10000 + "x"
        for f in (te.hieu_thoi_gian, te.find):
            t0 = time.process_time()
            f(L, D)
            dt = time.process_time() - t0
            check("(7) %s %r+10000 khoang trang+x < 0,5 s" % (f.__name__, a), dt < 0.5, round(dt, 3))
    # Gop duoi cau vao mot lop khong duoc doi nghia: van khop khi het cau, khong khop khi con chu
    for cau, ky_vong in (("vừa qua", True), ("vừa qua ?", True), ("số liệu vừa qua.", True),
                         ("thứ 2 ?!", True), ("thứ 2", True), ("vừa qua QC", False), ("thứ 2 line nào", False)):
        check("(7) ky_mo_ho %r -> %s" % (cau, ky_vong), any(p.search(cau) for _, p in ky["patterns"]) == ky_vong)


def main():
    for fn in (case_bang, case_bat_bien, case_b10, case_tien_ich, case_hom_nay, case_grep, case_redos):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            check("%s vo %r" % (fn.__name__, e), False)
    print("%s — %d loi (%d ca, %d cau bang)" % ("DAT" if not fails else "HONG", fails, total, len(BANG)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
