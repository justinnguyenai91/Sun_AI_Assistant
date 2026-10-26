# -*- coding: utf-8 -*-
"""B65-8b-b tester — ca co tinh lam hong. 0 Groq / 0 MES / 0 file. Hom nay co dinh 20/10/2026.
Chay: python tests/test_b65_8b_b_tester.py   (tu thu muc Backend)
"""
import os
import sys
import time
from datetime import date

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
for k, v in (("BACKEND", "groq"), ("API_KEYS", "x"), ("RATE_LIMIT", "10"), ("ALLOW_ORIGINS", "x"), ("PORT", "1"),
             ("GROQ_API_KEY", ""), ("MES_BASE_URL", "http://127.0.0.1:9")):
    os.environ.setdefault(k, v)

from app.planner import time_expressions as te  # noqa: E402

T = date(2026, 10, 20)
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def kq(cau, hom_nay=T):
    r = te.find(cau, hom_nay)
    return None if r is None else (r["from"], r["to"], r["key"], r.get("gio_tu"), r.get("gio_den"))


def main():
    # (1) tu dau thang N toi nay
    dung = {
        "từ đầu tháng 9 tới nay": ("2026-09-01", "2026-10-20", "since_month"),
        "Từ Đầu Tháng 9 Tới Nay": ("2026-09-01", "2026-10-20", "since_month"),
        "tu dau thang 9 toi nay": ("2026-09-01", "2026-10-20", "since_month"),
        "từ đầu tháng 09 đến hiện tại": ("2026-09-01", "2026-10-20", "since_month"),
        "từ đầu tháng 9 đến giờ": ("2026-09-01", "2026-10-20", "since_month"),
        "từ đầu tháng 9 năm 2025 tới nay": ("2025-09-01", "2026-10-20", "since_month"),
        "từ đầu tháng 9/2025 đến nay": ("2025-09-01", "2026-10-20", "since_month"),
        "từ đầu tháng 10 tới nay": ("2026-10-01", "2026-10-20", "since_month"),
        "từ đầu tháng 9 tới nay theo ngày": ("2026-09-01", "2026-10-20", "since_month"),
        "since early September": ("2026-09-01", "2026-10-20", "since_month"),
        "since the beginning of September 2025": ("2025-09-01", "2026-10-20", "since_month"),
        "from early September until today": ("2026-09-01", "2026-10-20", "since_month"),
        "9월 초부터 지금": ("2026-09-01", "2026-10-20", "since_month"),
        "2025년 9월 초부터 현재": ("2025-09-01", "2026-10-20", "since_month"),
        # khong doi: thang nay
        "từ đầu tháng tới nay": ("2026-10-01", "2026-10-20", "month_to_date"),
        "từ đầu tháng": ("2026-10-01", "2026-10-20", "month_to_date"),
        "월초부터": ("2026-10-01", "2026-10-20", "month_to_date"),
    }
    for q, e in dung.items():
        r = kq(q)
        check("ky %r" % q, r is not None and r[:3] == e, r)
    # tuyet doi khong ra ky thang nay (01/10) cho cau co so thang khac 10
    for q in ("từ đầu tháng 9 tới nay", "từ đầu tháng 8 tới nay", "từ đầu tháng 12 tới nay", "từ đầu tháng 1 tới nay"):
        r = kq(q)
        check("khong 01/10 %r" % q, r is None or r[0] != "2026-10-01", r)
    # ranh gioi nam: hom nay 01/01 va 31/12
    r = kq("từ đầu tháng 12 tới nay", date(2027, 1, 1))
    check("31/12->01/01 since dau thang 12", r and r[:2] == ("2026-12-01", "2027-01-01"), r)
    r = kq("từ đầu tháng 1 tới nay", date(2027, 1, 1))
    check("since dau thang 1 vao 01/01", r and r[:2] == ("2027-01-01", "2027-01-01"), r)
    r = kq("since early January", date(2026, 12, 31))
    check("since early January vao 31/12", r and r[:2] == ("2026-01-01", "2026-12-31"), r)
    # thang tuong lai (hom nay 20/10): khong ra ky tuong lai co so; hanh vi hien tai = nam truoc (giong 'tu thang 11 toi nay')
    r = kq("từ đầu tháng 11 tới nay")
    check("dau thang 11 khong ky tuong lai", r is None or r[1] <= "2026-10-20", r)
    check("dau thang 11 giong 'tu thang 11 toi nay'", kq("từ đầu tháng 11 tới nay")[:2] == kq("từ tháng 11 tới nay")[:2])
    # khong doc: thang 13, giua/cuoi, khong 'toi nay', khoang dong
    for q in ("từ đầu tháng 13", "từ đầu tháng 13 tới nay", "từ đầu tháng 0 tới nay", "từ giữa tháng 9 tới nay",
              "từ cuối tháng 9 tới nay", "đầu tháng 9",
              "từ đầu tháng 9 đến cuối tháng 9", "since late September", "since mid September",
              "from early September to end of September", "9월 말부터 지금", "since early Sep"):
        check("khong doc %r" % q, kq(q) is None, kq(q))
    # B79 (QUYET S1 21/10): "tu DAU thang N" / "N월초부터" khong "toi nay/지금" = 01/N -> hom nay (truoc: khong doc)
    for q in ("từ đầu tháng 9", "từ đầu tháng 9 ca sáng", "9월초부터"):
        r = kq(q)
        check("B79 doc %r = 01/09 -> hom nay" % q, r is not None and r[:3] == ("2026-09-01", "2026-10-20", "since_month"), r)
    # (2) ngay tran + khung gio
    for q, e in {
        "31/12 8.30-9.30": ("2025-12-31", "08:30", "09:30"),
        "15/10 8.30-9.30": ("2026-10-15", "08:30", "09:30"),
        "15/10 8h30-9h30": ("2026-10-15", "08:30", "09:30"),
        "15/10 8:30-9:30": ("2026-10-15", "08:30", "09:30"),
        "15/10 8.30-9.30 line A": ("2026-10-15", "08:30", "09:30"),
    }.items():
        r = kq(q)
        check("khung %r" % q, r is not None and (r[0], r[3], r[4]) == e, r)
    check("khung 31/12 vao 01/01/2027", (kq("31/12 8.30-9.30", date(2027, 1, 1)) or ("",))[0] == "2026-12-31")
    for q in ("8.30-9.30 kg", "version 15.10 8.30-9.30", "8.30-9.30 15/10", "15/10 25.30-9.30", "15/10 9.30-8.30",
              "15/10 8.30-8.30", "7h-9h 10/10"):
        r = kq(q)
        check("khung khong gio sai %r" % q, r is None or r[3] is None, r)
    r = kq("31/12 8.30-9.30 kg")
    check("31/12 8.30-9.30 kg: ngay dung, khong khung", r is not None and r[0] == "2025-12-31" and r[3] is None, r)
    check("15/10 8.30-9.30 kg: khong khung", (kq("15/10 8.30-9.30 kg") or ("", "", "", None))[3] is None)
    # (3) ca
    for q, d in (("20/9 ca sáng", "2026-09-20"), ("20/9 ca chiều", "2026-09-20"), ("20/9 ca tối", "2026-09-20"),
                 ("20/9 ca đêm", "2026-09-20"), ("20/9 ca 1", "2026-09-20"), ("20/9 ca 2", "2026-09-20"),
                 ("20/9 ca 3", "2026-09-20"), ("20/9 ca sáng nay", "2026-09-20")):
        r = kq(q)
        check("ca %r" % q, r is not None and r[0] == d, r)
    for q in ("20/9 ca", "20/9 ca 4", "20/9 ca 12", "20/9 ca trước", "1/2 ca", "1/2 ca trước", "1/2 ca 4", "3/4 ca"):
        check("ca khong doc %r" % q, kq(q) is None, kq(q))
    # (4) may / NG
    for q in ("2.5 máy chạy", "5/5 máy", "10.5 NG", "3.5 máy", "12.5 ng", "1/2 máy lỗi", "2.5 NG"):
        check("khong la ngay %r" % q, kq(q) is None, kq(q))
    for q in ("15/10 máy nào lỗi", "20/9 máy nào lỗi", "15.10 máy chạy"):  # chap nhan: hoi lai ky, khong ra so sai
        r = kq(q)
        check("ngay+may khong ra ngay khac %r" % q, r is None or r[0] in ("2026-10-15", "2026-09-20"), r)
    for q, e in (("ngày 15/10 máy nào lỗi", "2026-10-15"), ("hôm 20/9 máy nào lỗi", "2026-09-20")):
        r = kq(q)
        check("co 'ngay/hom' van doc %r" % q, r is not None and r[0] == e, r)
    # (5) han
    for q in ("다음 주요", "다음 주문", "이번 주요 라인", "이번 주문", "지난 주문", "지난 주요", "저번 주문"):
        check("han khong la tuan %r" % q, kq(q) is None, kq(q))
    for q, k in (("다음 주 생산량", "next_week"), ("다음 주는", "next_week"), ("이번 주 불량", "this_week"),
                 ("지난 주 불량", "last_week"), ("지난 주에", "last_week"), ("다음 주", "next_week")):
        r = kq(q)
        check("han van doc %r" % q, r is not None and r[2] == k, r)
    # hieu_thoi_gian: khong ra ky co so cho cau hoi lai
    for q in ("từ giữa tháng 9 tới nay", "từ đầu tháng 13 tới nay"):
        hs = te.hieu_thoi_gian(q, T)
        check("khong ky co so %r" % q, not any(x.get("tu") == "2026-10-01" for x in hs if isinstance(x, dict)), hs)
    # ReDoS 50k
    N = 50000
    for s in ("từ" + " " * N + "đầu tháng 9 tới", "từ đầu tháng 9" + " " * N + "tới nay", "since" + " " * N + "early september",
              "from early september" + " " * N + "to", "15/10 " + "8.30-" * (N // 5), "15/10" + " " * N + "8.30-9.30",
              "20/9 " + "ca " * (N // 3), "9월" + " " * N + "초부터", "다음 주" + " " * N + "요", "từ đầu tháng " * (N // 13)):
        t = time.process_time()
        te.find(s, T)
        dt = time.process_time() - t
        check("ReDoS %r %.2fs" % (s[:20], dt), dt < 3.0, dt)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        check("vo %r" % e, False)
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
