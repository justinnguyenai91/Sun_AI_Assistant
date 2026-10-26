# -*- coding: utf-8 -*-
"""B53b2b — tester vong 1, muc KHONG. Khong Groq / MES / Redis / DB that.

Kiem lai 2 ca T5 coder sua (dao chieu KHONG nam, vat <=6 thang: "tu thang 11 den thang 2" /
"thang 11 va thang 2" -> 11/2025-02/2026) theo luat dieu phoi da quyet, roi doi sang NHOM rong hon
quanh macro NOI_THANG / NAM_CUOI va nhanh viet tat (abbr) cua month_span.

T1. BUG MOI PHAT HIEN (PHAI SUA): nhanh viet tat (abbr, dong ~79-80 time_expressions.yaml) chi cho
    y1 bam qua dau "/" ("T8/2026"), KHONG cho "nam" hay "-" nhu nhanh chu day du (dong 80 vs dong
    56 da ho tro ca ba). "T12 nam 2026 den T1", "T12-2026 den T1", "T8 nam 2025 den T9" vi vay KHONG
    khop muc month_span abbr (NOI_THANG khong co "nam"), roi rung xuong muc "month_year" don (dong
    167-172 — cung mau "/|-|nam" nhung CHI mot thang) va IM LANG cat bo het phan "den T1"/"den T9":
    vd "T8 nam 2025 den T9" -> chi ra thang 8/2025 don, mat han "den T9" — sai ky, khong hoi lai.
    Dung sườn chinh cua B53b2b (doc khoang thang: khong duoc lang le ra sai ky).
T2. Doi chung voi T1 cho nhanh chu day du (phai DAT, lam chuan doi xung): "thang 12 nam 2026 den
    thang 1", "thang 12-2026 den thang 1" da dung tu dau (khong bi B53b2b lam hong).
T3. Ranh nam 31/12-01/01 (ca hai dau co nam, khong vat): "thang 12/2026 den thang 1/2027" phai la
    2026-12-01 .. 2027-01-31 (khong roi ve 31/12 don hay hoan ngay vo nghia).
T4. Am: chuoi co so KHONG phai thang khong duoc lang le thanh month_span: ma model "T8-100", "top 3
    - 5", "line 2 den 6", thang 0/13 ngoai [1,12].
T5. Hai ca T5 cu cua tester3 (B53b2b sua) theo quyet dinh dieu phoi: dao chieu KHONG nam, vat <= 6
    thang (11->2, 4 thang) phai vat nam (11/2025-02/2026), KHONG hoi lai; chi dao > 6 thang moi hoi
    lai. Khong noi rong gi khac ngoai 2 ca nay.

T6 (tester vong 2). range_guard moi (muc rule=month, ham _la_mot_dau_khoang trong
    time_expressions.py) khong duoc chan NHAM cau mot thang / ma so / mau hinh khac dang khoang da
    dung tu truoc: ma model dinh dau noi ("T8-100", "T8 va line 3"), chi so khac khong phai thang
    ("line 2 den 6", "top 3 - 5"), mot thang don co nam ("thang 8 - 2026", "T8 nam 2026"), so sanh
    hai thang DA la month_span tu truoc ("so sanh thang 8 voi thang 9"). Doi chung voi ban truoc
    coder2 (c702e23) — da xac nhan bang tay, ket qua giong nhau tung ca.
T7. Nhom gan nam con sot: khoang trang la (ZWSP) dong thoi ca hai dau, chu HOA toan cau, khong dau,
    "nam" DINH LIEN khong cach ("T12năm2026đếnT1") van phai ra dung khoang; dao > 6 thang ma nam
    dinh lien ca hai dau ("T9năm2026đếnT7") van phai hoi lai (khong duoc an nam dinh lien lam viec
    doi > 6 thang thanh khop tay). Kem kiem ReDoS: cau rat dai khong treo qua 1s.

Chay:  python tests/test_b53b2b_tester.py   (tu thu muc Backend).
"""
import io
import os
import sys
import time
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import time_expressions as te  # noqa: E402

HN = date(2026, 10, 6)
fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def ky(s):
    r = te.find(s, HN)
    return (r.get("key"), r.get("from"), r.get("to")) if r else None


def span(a, b):
    return ("month_span", a, b)


def phan_t1_bug_abbr_nam():
    # BUG: roi ve month_year DON, mat ve "den T1"/"den T9" — sai ky im lang.
    for s, mong in (
        ("T12 năm 2026 đến T1", span("2026-12-01", "2027-01-31")),
        ("T12-2026 đến T1", span("2026-12-01", "2027-01-31")),
        ("T8 năm 2025 đến T9", span("2025-08-01", "2025-09-30")),
        # coder2: mong doi cu (07..09/2026) trai luat dao > 6 thang khi con mot dau phai suy
        # nam -> hoi lai (doi xung "tháng 9 năm 2026 và tháng 7", ma tran (8, 2026, 6, None)
        # o test_b53b2b_khoang_thang). Dieu kien that cua ca: KHONG duoc ra month_year don.
        ("T9 năm 2026 và T7", None),
        ("T11 năm 2025 đến T2", span("2025-11-01", "2026-02-28")),
    ):
        r = ky(s)
        check("T1 %r phai la khoang %s, khong duoc roi ve month_year don cat mat dau cuoi (%s)"
              % (s, mong, r), r == mong)


def phan_t2_doi_chung_chu_day_du():
    for s, mong in (
        ("tháng 12 năm 2026 đến tháng 1", span("2026-12-01", "2027-01-31")),
        ("tháng 12-2026 đến tháng 1", span("2026-12-01", "2027-01-31")),
        ("tháng 12 năm 2026 và tháng 1", span("2026-12-01", "2027-01-31")),
    ):
        check("T2 %r (nhanh chu day du, lam chuan doi xung) phai la %s (%s)" % (s, mong, ky(s)),
              ky(s) == mong)


def phan_t3_ranh_nam_moi():
    for s, mong in (
        ("tháng 12/2026 đến tháng 1/2027", span("2026-12-01", "2027-01-31")),
        ("từ tháng 12/2026 đến tháng 01/2027", span("2026-12-01", "2027-01-31")),
        ("T12/2026 đến T1/2027", span("2026-12-01", "2027-01-31")),
    ):
        check("T3 ranh 31/12-01/01 %r phai la %s, khong duoc hoan ngay vo nghia (%s)"
              % (s, mong, ky(s)), ky(s) == mong)


def phan_t4_am():
    for s in ("T8-100", "sản phẩm T8-100 và T9-200", "top 3 - 5", "line 2 đến 6",
              "tháng 0 đến tháng 13", "T0 đến T13"):
        r = ky(s)
        check("T4 %r khong duoc la month_span (%s)" % (s, r), not r or r[0] != "month_span")


def phan_t5_quyet_dinh_dieu_phoi():
    # Dao chieu KHONG nam, vat <= 6 thang (11->2, 4 thang): phai vat nam, KHONG hoi lai.
    for s in ("từ tháng 11 đến tháng 2",):
        check("T5 %r vat nam 4 thang (<=6) -> 11/2025-02/2026 (%s)" % (s, ky(s)),
              ky(s) == span("2025-11-01", "2026-02-28"))
    # B65-8 (H34 chu SP 14/10): "tháng 11 và tháng 2" la LIET KE hai thang khong lien -> hai ky rieng (T11/2025,
    # T2/2026), khong con gop 11..02. find() None (tam hoi lai, L4 lay rieng tung ky).
    s = "tháng 11 và tháng 2"
    hs = te.hieu_thoi_gian(s, HN)
    check("T5 %r -> 2 ky roi T11/2025, T2/2026 (%s, %s)" % (s, ky(s), hs), ky(s) is None
          and [(x.get("nhom"), x["from"], x["to"]) for x in hs]
          == [("roi", "2025-11-01", "2025-11-30"), ("roi", "2026-02-01", "2026-02-28")])
    # Dao > 6 thang khong nam van phai hoi lai (khong bi quyet dinh tren noi rong qua).
    for s in ("từ tháng 9 đến tháng 7", "tháng 9 và tháng 7"):
        check("T5 %r dao > 6 thang khong nam phai hoi lai (%s)" % (s, ky(s)), ky(s) is None)


def phan_t6_range_guard_khong_chan_nham():
    # Ma model / chi so khac thang dinh dau noi: giu nhu truoc coder2 (muc rule=month van tra ve).
    for s, mong in (
        ("T8-100", ("month", "2026-08-01", "2026-08-31")),
        ("sản phẩm T8-100 và T9-200", ("month", "2026-08-01", "2026-08-31")),
        ("T8 và line 3", ("month", "2026-08-01", "2026-08-31")),
        ("T8, line 3", ("month", "2026-08-01", "2026-08-31")),
        ("tháng 8 line 2 đến 6", ("month", "2026-08-01", "2026-08-31")),
    ):
        r = ky(s)
        check("T6 %r khong duoc bi range_guard chan nham thanh None (%s, mong %s)"
              % (s, r, mong), r == mong)
    # Chi so khac thang (khong co tu "thang"/"T<so>" o ve kia) van phai None nhu truoc.
    for s in ("line 2 đến 6", "top 3 - 5"):
        check("T6 %r van phai None (chi so, khong phai khoang thang) (%s)" % (s, ky(s)),
              ky(s) is None)
    # Mot thang don co nam / so sanh hai thang da la month_span — khong duoc doi.
    check("T6 'tháng 8 - 2026' phai giu month_year (%s)" % (ky("tháng 8 - 2026"),),
          ky("tháng 8 - 2026") == ("month_year", "2026-08-01", "2026-08-31"))
    check("T6 'T8 năm 2026' phai giu month_year (%s)" % (ky("T8 năm 2026"),),
          ky("T8 năm 2026") == ("month_year", "2026-08-01", "2026-08-31"))
    check("T6 'so sánh tháng 8 với tháng 9' phai giu month_span (%s)"
          % (ky("so sánh tháng 8 với tháng 9"),),
          ky("so sánh tháng 8 với tháng 9") == span("2026-08-01", "2026-09-30"))
    # Mot thang thuong, khong co gi o ve kia: van phai ra month binh thuong.
    check("T6 'tháng 8' don phai giu month (%s)" % (ky("tháng 8"),),
          ky("tháng 8") == ("month", "2026-08-01", "2026-08-31"))


def phan_t7_nam_dinh_bien():
    for s, mong in (
        ("T12 NĂM 2026 ĐẾN T1", span("2026-12-01", "2027-01-31")),
        ("t12 nam 2026 den t1", span("2026-12-01", "2027-01-31")),
        ("T12​​năm​2026​đến​T1", span("2026-12-01", "2027-01-31")),
        ("T12năm2026đếnT1", span("2026-12-01", "2027-01-31")),
        ("THÁNG 12 NĂM 2026 ĐẾN THÁNG 1", span("2026-12-01", "2027-01-31")),
        ("T12 Năm 2026 Đến T1", span("2026-12-01", "2027-01-31")),
    ):
        r = ky(s)
        check("T7 %r (khoang trang la / hoa / khong dau / nam dinh lien) phai la %s (%s)"
              % (s, mong, r), r == mong)
    # Dao > 6 thang: nam dinh lien KHONG duoc "an" luat hoi lai.
    check("T7 'T9năm2026đếnT7' dao > 6 thang van phai hoi lai du nam dinh lien (%s)"
          % (ky("T9năm2026đếnT7"),), ky("T9năm2026đếnT7") is None)
    # ReDoS: cau rat dai khong duoc treo.
    long_s = ("T1 T2 T3 T4 " * 2000) + "T5 đến"
    t0 = time.process_time()
    te.find(long_s, HN)
    dt = time.process_time() - t0
    check("T7 ReDoS: cau dai (%d ky tu) phai xu ly duoi 1s (mat %.3fs)" % (len(long_s), dt),
          dt < 1.0)


try:
    phan_t1_bug_abbr_nam()
    phan_t2_doi_chung_chu_day_du()
    phan_t3_ranh_nam_moi()
    phan_t4_am()
    phan_t5_quyet_dinh_dieu_phoi()
    phan_t6_range_guard_khong_chan_nham()
    phan_t7_nam_dinh_bien()
except Exception as e:  # loi bat ngo van phai in dong ket qua cho run_all
    print("SAI  loi bat ngo:", repr(e))
    fails += 1
    total += 1

print("%d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi" if fails == 0 else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
