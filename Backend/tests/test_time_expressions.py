# -*- coding: utf-8 -*-
"""Kiem thu bo doc moc thoi gian (app/planner/time_expressions.py).

Chay:  python tests/test_time_expressions.py      (tu thu muc Backend)
Khong goi LLM, khong goi MES -> chay bao nhieu lan cung duoc, khong ton quota.
Moi lan sua config/time_expressions.yaml phai chay lai va dat 100% moi deploy.

Ngay tham chieu mac dinh: 19/09/2026 (thu 7). Cac ca ranh gioi dat ngay rieng.
"""
import io
import os
import sys
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import time_expressions as te  # noqa: E402

REF = date(2026, 9, 19)
NONE = None

# (cau, (tu, den) hoac None, ngay tham chieu)
CASES = [
    # ---------------------------------------------------------- tieng Viet
    ("nay nhà máy TMS chạy mấy line", ("2026-09-19", "2026-09-19"), REF),
    ("hôm nay nhà máy TMS chạy mấy line", ("2026-09-19", "2026-09-19"), REF),
    ("bữa nay sản lượng sao rồi", ("2026-09-19", "2026-09-19"), REF),
    ("sản lượng hôm qua", ("2026-09-18", "2026-09-18"), REF),
    ("lỗi hôm kia", ("2026-09-17", "2026-09-17"), REF),
    ("sản lượng tuần này", ("2026-09-14", "2026-09-20"), REF),
    ("lỗi tuần trước", ("2026-09-07", "2026-09-13"), REF),
    ("OEE tháng này", ("2026-09-01", "2026-09-30"), REF),
    ("OEE tháng trước", ("2026-08-01", "2026-08-31"), REF),
    ("sản lượng quý này", ("2026-07-01", "2026-09-30"), REF),
    ("sản lượng quý trước", ("2026-04-01", "2026-06-30"), REF),
    ("sản lượng năm nay", ("2026-01-01", "2026-12-31"), REF),
    ("sản lượng năm ngoái", ("2025-01-01", "2025-12-31"), REF),
    ("lỗi từ đầu năm đến giờ", ("2026-01-01", "2026-09-19"), REF),
    ("sản lượng từ đầu tháng", ("2026-09-01", "2026-09-19"), REF),
    ("sản lượng từ đầu tuần", ("2026-09-14", "2026-09-19"), REF),
    ("sản lượng từ đầu quý", ("2026-07-01", "2026-09-19"), REF),
    ("sản lượng 7 ngày qua", ("2026-09-13", "2026-09-19"), REF),
    ("lỗi 2 tuần gần đây", ("2026-09-06", "2026-09-19"), REF),
    ("lỗi 3 tháng gần nhất", ("2026-06-20", "2026-09-19"), REF),
    ("sản lượng tháng 8", ("2026-08-01", "2026-08-31"), REF),
    ("sản lượng tháng 9", ("2026-09-01", "2026-09-30"), REF),
    ("sản lượng tháng 10", ("2025-10-01", "2025-10-31"), REF),
    ("sản lượng tháng 8/2026", ("2026-08-01", "2026-08-31"), REF),
    ("sản lượng tháng 08/2025", ("2025-08-01", "2025-08-31"), REF),
    ("sản lượng tháng 8 năm 2025", ("2025-08-01", "2025-08-31"), REF),
    ("sản lượng tháng 8 năm ngoái", ("2025-08-01", "2025-08-31"), REF),
    ("sản lượng quý 3", ("2026-07-01", "2026-09-30"), REF),
    ("sản lượng quý 4", ("2025-10-01", "2025-12-31"), REF),
    ("sản lượng quý 2/2025", ("2025-04-01", "2025-06-30"), REF),
    ("sản lượng quý III", ("2026-07-01", "2026-09-30"), REF),
    ("sản lượng ngày 15/9", ("2026-09-15", "2026-09-15"), REF),
    ("sản lượng ngày 25/12", ("2025-12-25", "2025-12-25"), REF),
    ("sản lượng ngày 15/08/2026", ("2026-08-15", "2026-08-15"), REF),
    ("sản lượng từ 11/08 đến 15/08", ("2026-08-11", "2026-08-15"), REF),
    ("sản lượng từ ngày 11/08/2026 đến ngày 15/08/2026", ("2026-08-11", "2026-08-15"), REF),
    ("lỗi từ tháng 3 đến tháng 9", ("2026-03-01", "2026-09-30"), REF),
    ("thống kê lỗi từ tháng 1/2026 đến tháng 8/2026 theo line", ("2026-01-01", "2026-08-31"), REF),
    ("từ tháng 3 đến tháng 9 năm 2025", ("2025-03-01", "2025-09-30"), REF),
    ("so sánh sản lượng tháng 7 và tháng 8/2026 theo line", ("2026-07-01", "2026-08-31"), REF),
    ("so sánh tháng 7, tháng 8", ("2026-07-01", "2026-08-31"), REF),
    ("từ tháng 11 đến tháng 2", ("2025-11-01", "2026-02-28"), REF),
    ("sản lượng năm 2025", ("2025-01-01", "2025-12-31"), REF),
    ("lỗi từ năm 2020 đến năm 2025", ("2020-01-01", "2025-12-31"), REF),
    ("lỗi 2 năm gần nhất", ("2024-09-20", "2026-09-19"), REF),
    ("sản lượng ngày 15 tháng 8", ("2026-08-15", "2026-08-15"), REF),
    ("sản lượng ngày 15 tháng 8 năm 2025", ("2025-08-15", "2025-08-15"), REF),
    ("sản lượng tháng 8 năm 2025", ("2025-08-01", "2025-08-31"), REF),
    ("lỗi từ tháng 1/2020 đến giờ", ("2020-01-01", "2026-09-19"), REF),
    ("lỗi từ tháng 3 đến nay", ("2026-03-01", "2026-09-19"), REF),
    ("thống kê lỗi từ 2026-08-24 đến 2026-08-30", ("2026-08-24", "2026-08-30"), REF),
    ("sản lượng ngày 2026-08-22", ("2026-08-22", "2026-08-22"), REF),
    ("sản lượng thứ 7 tuần trước", ("2026-09-12", "2026-09-12"), REF),
    ("sản lượng thứ 2 tuần này", ("2026-09-14", "2026-09-14"), REF),
    ("sản lượng chủ nhật tuần trước", ("2026-09-13", "2026-09-13"), REF),
    ("TMS đang chạy mấy line", ("2026-09-19", "2026-09-19"), REF),
    ("hiện tại line nào dừng", ("2026-09-19", "2026-09-19"), REF),
    ("bây giờ line nào dừng", ("2026-09-19", "2026-09-19"), REF),
    # khong co moc -> phai hoi lai
    ("nhà máy TMS chạy mấy line", NONE, REF),
    ("sản lượng theo line", NONE, REF),
    ("dạo này sản lượng thế nào", NONE, REF),
    ("máy nào chạy nhiều nhất", NONE, REF),
    ("top 5 lỗi", NONE, REF),
    ("line 2 thế nào", NONE, REF),
    ("tồn kho", NONE, REF),

    # ---------------------------------------------------------- tieng Anh
    ("production today", ("2026-09-19", "2026-09-19"), REF),
    ("production yesterday", ("2026-09-18", "2026-09-18"), REF),
    ("defects this week", ("2026-09-14", "2026-09-20"), REF),
    ("defects last week", ("2026-09-07", "2026-09-13"), REF),
    ("OEE this month", ("2026-09-01", "2026-09-30"), REF),
    ("OEE last month", ("2026-08-01", "2026-08-31"), REF),
    ("defects year to date", ("2026-01-01", "2026-09-19"), REF),
    ("ytd defects", ("2026-01-01", "2026-09-19"), REF),
    ("output last 7 days", ("2026-09-13", "2026-09-19"), REF),
    ("production in August 2026", ("2026-08-01", "2026-08-31"), REF),
    ("production by line in August", ("2026-08-01", "2026-08-31"), REF),
    ("output in May 2026", ("2026-05-01", "2026-05-31"), REF),
    ("may i see the output", NONE, REF),
    ("output Q3", ("2026-07-01", "2026-09-30"), REF),
    ("output from March to August 2026", ("2026-03-01", "2026-08-31"), REF),
    ("output last Saturday", ("2026-09-12", "2026-09-12"), REF),
    ("defects since March", ("2026-03-01", "2026-09-19"), REF),
    ("output in 2025", ("2025-01-01", "2025-12-31"), REF),
    ("output from 2023 to 2025", ("2023-01-01", "2025-12-31"), REF),
    ("output past 2 years", ("2024-09-20", "2026-09-19"), REF),
    ("output on August 15, 2026", ("2026-08-15", "2026-08-15"), REF),
    ("line 2025 output", NONE, REF),
    ("output from 2026-08-24 to 2026-08-30", ("2026-08-24", "2026-08-30"), REF),
    ("what is running right now", ("2026-09-19", "2026-09-19"), REF),
    ("production by line", NONE, REF),

    # ---------------------------------------------------------- tieng Han
    ("오늘 생산량", ("2026-09-19", "2026-09-19"), REF),
    ("어제 생산량", ("2026-09-18", "2026-09-18"), REF),
    ("그제 불량", ("2026-09-17", "2026-09-17"), REF),
    ("이번 주 생산량", ("2026-09-14", "2026-09-20"), REF),
    ("지난주 불량", ("2026-09-07", "2026-09-13"), REF),
    ("이번 달 OEE", ("2026-09-01", "2026-09-30"), REF),
    ("지난달 OEE", ("2026-08-01", "2026-08-31"), REF),
    ("올해 생산량", ("2026-01-01", "2026-12-31"), REF),
    ("작년 생산량", ("2025-01-01", "2025-12-31"), REF),
    ("2026년 8월 생산량", ("2026-08-01", "2026-08-31"), REF),
    ("8월 생산량", ("2026-08-01", "2026-08-31"), REF),
    ("3분기 생산량", ("2026-07-01", "2026-09-30"), REF),
    ("최근 7일 불량", ("2026-09-13", "2026-09-19"), REF),
    ("3월부터 8월까지 생산량", ("2026-03-01", "2026-08-31"), REF),
    ("연초부터 불량", ("2026-01-01", "2026-09-19"), REF),
    ("지금 가동 중인 라인", ("2026-09-19", "2026-09-19"), REF),
    ("3월부터 지금까지 불량", ("2026-03-01", "2026-09-19"), REF),
    ("2025년 생산량", ("2025-01-01", "2025-12-31"), REF),
    ("2023년부터 2025년 생산량", ("2023-01-01", "2025-12-31"), REF),
    ("최근 2년 불량", ("2024-09-20", "2026-09-19"), REF),
    ("라인별 생산량", NONE, REF),

    # ---------------------------------------------------------- ngay ranh gioi
    ("tháng trước", ("2025-12-01", "2025-12-31"), date(2026, 1, 5)),
    ("tuần trước", ("2025-12-29", "2026-01-04"), date(2026, 1, 5)),
    ("quý trước", ("2025-10-01", "2025-12-31"), date(2026, 1, 5)),
    ("tháng 12", ("2025-12-01", "2025-12-31"), date(2026, 1, 2)),
    ("tháng 1", ("2026-01-01", "2026-01-31"), date(2026, 12, 31)),
    ("tháng trước", ("2024-02-01", "2024-02-29"), date(2024, 3, 1)),       # nam nhuan
    ("hôm qua", ("2024-02-29", "2024-02-29"), date(2024, 3, 1)),
    ("1 tháng gần nhất", ("2026-03-01", "2026-03-31"), date(2026, 3, 31)),  # 31/3 lui 1 thang = 28/2
    ("tuần này", ("2026-09-14", "2026-09-20"), date(2026, 9, 14)),          # thu 2
    ("tuần này", ("2026-09-14", "2026-09-20"), date(2026, 9, 20)),          # chu nhat
    ("thứ 7 tuần trước", ("2026-09-12", "2026-09-12"), date(2026, 9, 14)),
    ("quý này", ("2026-07-01", "2026-09-30"), date(2026, 7, 1)),
    ("năm nay", ("2026-01-01", "2026-12-31"), date(2026, 12, 31)),
    ("ngày 29/2", ("2024-02-29", "2024-02-29"), date(2024, 3, 1)),
    # KHOAN-B58-THOIGIAN-V1: extra day forms added in the centre (B58 reads its date/month values here)
    ("production on October 6", ("2025-10-06", "2025-10-06"), REF),
    ("production on October 6th", ("2025-10-06", "2025-10-06"), REF),
    ("production on 6 October", ("2025-10-06", "2025-10-06"), REF),
    ("production on 6th October", ("2025-10-06", "2025-10-06"), REF),
    ("production on Oct 6", ("2025-10-06", "2025-10-06"), REF),
    ("production on Oct 6, 2026", ("2026-10-06", "2026-10-06"), REF),
    ("production on 6 Oct 2026", ("2026-10-06", "2026-10-06"), REF),
    ("sản lượng tháng 10 ngày 6", ("2025-10-06", "2025-10-06"), REF),
    ("2026년 10월 6일 생산량", ("2026-10-06", "2026-10-06"), REF),
    # Raw ISO timestamps are data/log values, not a spoken period: the centre
    # must NOT read them (find() invariant, KHOAN-B58-THOIGIAN-V2). The B58
    # guard still reads the date in a reply by splitting the "T" itself.
    ("2026-10-06T14:30:00", NONE, REF),
    ("2026-10-19T12:00:00Z", NONE, REF),
    ("  2026-10-19T12:00:00Z  ", NONE, REF),
    # YYYY/MM/DD removed from the centre in KHOAN-B58-THOIGIAN-V3: like a raw
    # ISO timestamp it is a data/log value, not a spoken period. The B58 guard
    # still reads it in a reply by rewriting the slashes itself, guard-side.
    ("2026/10/06", NONE, REF),
    # KHOAN-B58-THOIGIAN-V3: folded Vietnamese "may" = machine, NOT the month
    # May. A bare "N may" / "may N" must never read as May N / N May; "may"
    # names the month only with an explicit year.
    ("5 may hom qua", ("2026-09-18", "2026-09-18"), REF),
    ("may 3 hom qua", ("2026-09-18", "2026-09-18"), REF),
    ("dem 3 may hom nay", ("2026-09-19", "2026-09-19"), REF),
    ("dung 2 may 81", NONE, REF),
    ("cho 1 may thi sao", NONE, REF),
    ("production on May 6, 2026", ("2026-05-06", "2026-05-06"), REF),
    ("production on 6 May 2026", ("2026-05-06", "2026-05-06"), REF),
    ("output for 6/10", ("2026-10-06", "2026-10-06"), date(2026, 11, 15)),
    ("배치잡 6/10 적재", ("2026-10-06", "2026-10-06"), date(2026, 11, 15)),
    ("output for 3/4 of the lines", NONE, REF),
    # KHOAN-B58-THOIGIAN-V4: a single-day pattern must not eat one end of a
    # range. Abbreviated month names take the same range patterns as full
    # names, including the shared-month forms (month written once).
    ("Period Nov 1 \u2013 Nov 7, 2026: 5.", ("2026-11-01", "2026-11-07"), date(2026, 10, 11)),
    ("Period: Oct 1 \u2013 Oct 7, 2026 \u2014 5 defects.", ("2026-10-01", "2026-10-07"), date(2026, 10, 11)),
    ("Week Oct 19\u201325, 2026 (period still open)", ("2026-10-19", "2026-10-25"), date(2026, 10, 11)),
    ("Week October 19\u201325, 2026", ("2026-10-19", "2026-10-25"), date(2026, 10, 11)),
    ("production of line CA01 from 7 to 9 Oct", ("2026-10-07", "2026-10-09"), date(2026, 10, 11)),
    ("production of line CA01 from 7 to 9 October", ("2026-10-07", "2026-10-09"), date(2026, 10, 11)),
    # "since <day>" is not a single day (the full-name form reads as None too).
    ("since Oct 15", NONE, date(2026, 10, 11)),
    ("since Oct 5th", NONE, date(2026, 10, 11)),
    ("since October 15", NONE, date(2026, 10, 11)),
    # A decimal fraction is not a day: "14.5" must not read as day 14. The
    # full-name form keeps only its month reading, like any bare month name.
    ("Oct 14.5 hours", NONE, date(2026, 10, 11)),
    ("October 14.5 hours", ("2026-10-01", "2026-10-31"), date(2026, 10, 11)),
    # A JS Date.toString value is a data value, not a spoken period.
    ("Mon Jun 30 2025 00:00:00 GMT+0700 (GMT+07:00)", NONE, date(2026, 10, 11)),
    # Abbreviated month names still read as their exact single day.
    ("Oct 14, 2026", ("2026-10-14", "2026-10-14"), date(2026, 10, 11)),
    ("Sept. 9th", ("2026-09-09", "2026-09-09"), date(2026, 10, 11)),
    ("on Dec 1 2026", ("2026-12-01", "2026-12-01"), date(2026, 10, 11)),
    # KHOAN-B58-THOIGIAN-V5 (W): a stated year right before "thang M ngay D"
    # supplies the day's year at EVERY run date; the nearest-past guess must
    # not override the year the user stated.
    ("năm 2026 tháng 9 ngày 5", ("2026-09-05", "2026-09-05"), date(2026, 3, 31)),
    ("năm 2026 tháng 9 ngày 5", ("2026-09-05", "2026-09-05"), date(2026, 1, 1)),
    ("năm 2026 tháng 9 ngày 5", ("2026-09-05", "2026-09-05"), date(2028, 2, 29)),
    ("nam 2026 thang 9 ngay 5", ("2026-09-05", "2026-09-05"), date(2028, 2, 29)),
    # Feb 29 does not exist in the stated year 2026: no single day may be
    # invented in another year, and no broader period either; a day that does
    # not exist asks back, one rule for every impossible day (GS E333, E300;
    # V5 item 2a, same as 31/9 in test_b64_5c_tester).
    ("năm 2026 tháng 2 ngày 29", NONE, date(2028, 2, 29)),
    # The year-after form already read with the stated year; keep it pinned.
    ("tháng 9 ngày 5 năm 2026", ("2026-09-05", "2026-09-05"), date(2026, 3, 31)),
]


def main() -> int:
    fails = 0
    for text, want, ref in CASES:
        got = te.find(text, ref)
        got_pair = (got["from"], got["to"]) if got else None
        ok = got_pair == (tuple(want) if want else None)
        fails += 0 if ok else 1
        if not ok:
            print("SAI  %-50s (ngay %s) can %s, nhan %s%s" % (
                text, ref, want, got_pair, (" [" + got["key"] + "]") if got else ""))
    print("\n%d/%d ca dung" % (len(CASES) - fails, len(CASES)))

    # Cac moc dua vao loi nhac phai khop dung ham tinh
    a = {x["label"].split(" / ")[0]: (x["from"], x["to"]) for x in te.anchors(REF)}
    assert a["hôm nay"] == ("2026-09-19", "2026-09-19"), a
    assert a["tháng trước"] == ("2026-08-01", "2026-08-31"), a
    print("moc cho loi nhac: %d moc, dung" % len(a))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
