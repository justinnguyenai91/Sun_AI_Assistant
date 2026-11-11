# -*- coding: utf-8 -*-
"""B65-8b — thoi gian viet tat / ngay dang la / nua nam / ky tuong lai tuong doi (Muse Q1-Q5). 0 Groq / 0 MES.

Hom nay co dinh 15/10/2026 10:30 +07 (nhu test_muse_q1). Mot bo doc thoi gian duy nhat (time_expressions + YAML, B64-0).

  (1) 50 cau fixtures/muse_q1.csv dang cho_viec:B65-8b: khong con "Sun sai" (chay lai logic cham_sun cua test_muse_q1)
  (2) bang do: hqua / hom wa / tuan trc / sang nay (co + khong dau, co "line CA01"), 15.10 / ngay 15-10 / 20/9 tran,
      "ngay 5-9" hoi lai, nua dau/cuoi nam + 6 thang dau/cuoi nam + 상반기/하반기 = nam nay, "thang N toi" (nam dung),
      ngay mai / sang mai / ngay kia / tuan sau / thang sau (vi, en, ko) co tuong_lai, "7월 8월" va "hom nay va ngay mai" hoi lai
  (3) doi chung KHONG doi: version 15.10, 15.10 kg, H2O, line H1, 1/2 ca, ty le 3/4, ver 20.9, A20/9, 3/9/2026-001,
      "6 h qua", "3 thang toi", "tuan sau khi chot", "thang 12 nam nay", "nam sau", "toi nay muon xem"
  (4) app._cau_ky_tuong_lai: ky tuong lai tra "chua toi", khong goi MES; cau ke hoach tuan sau di duong cu
  (5) ReDoS 20k ky tu < 1 s

Chay:  python tests/test_b65_8b.py   (tu thu muc Backend)
"""
import os
import sys
import time
from datetime import date, datetime, timezone

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
for k, v in (("BACKEND", "groq"), ("API_KEYS", "x"), ("RATE_LIMIT", "10"), ("ALLOW_ORIGINS", "x"), ("PORT", "1"),
             ("GROQ_API_KEY", ""), ("MES_BASE_URL", "http://127.0.0.1:9")):
    os.environ.setdefault(k, v)

from app.dw import gio_vn  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402
import test_muse_q1 as MQ  # noqa: E402  (import khong chay main: chi lay doc_csv / cham_sun)

BAY_GIO = datetime(2026, 10, 15, 3, 30, tzinfo=timezone.utc)
T = date(2026, 10, 15)
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def doc(cau):
    """-> 'ASK' (co cum hoi lai) | None (khong moc) | (from, to, key, tuong_lai)."""
    r = te.find(cau, T)
    hs = te.hieu_thoi_gian(cau, T)
    if any(x["loai"] == "hoi_lai" for x in hs):
        check("find None khi hoi lai: %r" % cau, r is None, r)
        return "ASK"
    if r is None:
        check("khong moc thi hieu_thoi_gian khong co moc: %r" % cau, not any(x["loai"] == "moc" for x in hs), hs)
        return None
    return (r["from"], r["to"], r["key"], bool(r.get("tuong_lai")))


def khoang(cau):
    d = doc(cau)
    return d[:2] if isinstance(d, tuple) else d


# ------------------------------------------------------------------ (1) fixtures
# 50 dong muse_q1.csv tung la cho_viec:B65-8b. Nay 20 dong "dung", 30 dong "eval" (thoi gian da dung nhung ten line / loai
# cau khong kiem duoc offline -> test_muse_q1 khong cham), nen o day cham RIENG tang thoi gian cho ca 50 dong.
IDS_B65_8B = ("0006 0007 0011 0017 0019 0020 0030 0032 0033 0037 0043 0045 0046 0050 0056 0058 0059 0063 0069 0071 0076 "
              "0090 0096 0099 0113 0118 0122 0136 0142 0145 0159 0164 0165 0168 0182 0187 0188 0246 0247 0248 0252 0264 "
              "0265 0266 0270 0282 0283 0284 0288 0300").split()


def t_fixtures():
    rows = {r["id"]: r for r in MQ.doc_csv(MQ.CSV_PATH)}
    check("du 50 dong", len(IDS_B65_8B) == 50 and all("Q1-" + i in rows for i in IDS_B65_8B), len(IDS_B65_8B))
    for i in IDS_B65_8B:
        r = rows.get("Q1-" + i)
        if r is None:
            continue
        check("%s khong con cho_viec:B65-8b" % r["id"], r["trang_thai"] in ("dung", "eval"), r["trang_thai"])
        v, tang, ra = MQ.cham_sun(r)
        check("%s thoi gian khong SUN_SAI | %s | %s" % (r["id"], r["cau"], ra), not (v == "SUN_SAI" and tang == "thoi_gian"))
        # khong dua vao cham_sun cho cau tuong lai: tu ngay/den ngay rong -> ky doc ra phai la tuong lai (o sau hom nay)
        if r["loai_cau"] == "chua_toi":
            d = doc(r["cau"])
            check("%s ky tuong lai co tuong_lai | %s" % (r["id"], r["cau"]), isinstance(d, tuple) and d[3] is True, d)


# ------------------------------------------------------------------ (2) bang do
HOM_QUA = ("2026-10-14", "2026-10-14")
TUAN_TRUOC = ("2026-10-05", "2026-10-11")
HOM_NAY = ("2026-10-15", "2026-10-15")


def t_bang():
    for c, want in (
        ("hôm wa line CA01 lỗi nhiều ko", HOM_QUA), ("hom wa ARMC loi nhieu ko", HOM_QUA), ("HÔM WA line CA01", HOM_QUA),
        ("hqua stator a chạy được nhiêu ko", HOM_QUA), ("hqua line CA01 OEE", HOM_QUA), ("HQUA ASSD chay duoc nhieu ko", HOM_QUA),
        ("tuần trc line CA01 oee", TUAN_TRUOC), ("tuan trc ca01 oee bao nhieu", TUAN_TRUOC),
        ("tuần trc ASSB oee", TUAN_TRUOC), ("thứ 2 tuần trc line CA01", ("2026-10-05", "2026-10-05")),
        ("sang nay PR01 oee bao nhieu", HOM_NAY), ("sáng nay line CA01 OEE", HOM_NAY), ("chiều nay line CA01", HOM_NAY),
        ("chieu nay line CA01 oee", HOM_NAY), ("trưa nay line CA01", HOM_NAY), ("sang nay line CA01 oee", HOM_NAY),
        ("15.10 ARMA oee bao nhieu", HOM_NAY), ("15.10 line CA01 OEE", HOM_NAY), ("ngày 15.10 line CA01", HOM_NAY),
        ("ngày 15-10 ASSD lỗi mấy con", HOM_NAY), ("ngay 15-10 line CA01 loi", HOM_NAY), ("ngày 15/10 line CA01", HOM_NAY),
        ("20/9 stator a lỗi nhiều ko", ("2026-09-20", "2026-09-20")), ("20/9 line CA01 loi", ("2026-09-20", "2026-09-20")),
        ("lỗi ngày 20.9 line CA01", ("2026-09-20", "2026-09-20")), ("20.9 BA01 loi nhieu ko", ("2026-09-20", "2026-09-20")),
        ("ngày 20-9 line CA01", ("2026-09-20", "2026-09-20")),
        ("nửa đầu năm line CA01 sản lượng sao", ("2026-01-01", "2026-06-30")),
        ("nua dau nam ca01 san luong sao", ("2026-01-01", "2026-06-30")),
        ("nửa cuối năm line CA01", ("2026-07-01", "2026-12-31")), ("nua cuoi nam line CA01", ("2026-07-01", "2026-12-31")),
        ("6 tháng đầu năm line CA01", ("2026-01-01", "2026-06-30")), ("6 thang dau nam line CA01", ("2026-01-01", "2026-06-30")),
        ("6 tháng cuối năm line CA01", ("2026-07-01", "2026-12-31")),
        ("상반기 CA01 생산량", ("2026-01-01", "2026-06-30")), ("하반기 CA01 생산량", ("2026-07-01", "2026-12-31")),
        ("nửa đầu năm ngoái line CA01", ("2025-01-01", "2025-06-30")), ("H1 2026 line CA01", ("2026-01-01", "2026-06-30")),
        ("tháng 12 tới line CA01", ("2026-12-01", "2026-12-31")), ("tháng 11 tới line CA01", ("2026-11-01", "2026-11-30")),
        ("thang 12 sap toi line CA01", ("2026-12-01", "2026-12-31")), ("tháng 12 sắp tới", ("2026-12-01", "2026-12-31")),
        ("tháng 10 tới line CA01", ("2027-10-01", "2027-10-31")), ("tháng 10 sau line CA01", ("2027-10-01", "2027-10-31")),
        ("tháng 3 tới line CA01", ("2027-03-01", "2027-03-31")), ("tháng 12 năm nay line CA01", ("2026-12-01", "2026-12-31")),
        ("ngày mai line CA01 làm được nhiêu ko", ("2026-10-16", "2026-10-16")),
        ("ngay mai ca01 lam duoc nhieu ko", ("2026-10-16", "2026-10-16")),
        ("sáng mai ARMC chạy sao", ("2026-10-16", "2026-10-16")), ("sang mai line CA01 chay sao", ("2026-10-16", "2026-10-16")),
        ("chiều mai line CA01", ("2026-10-16", "2026-10-16")), ("tối mai line CA01", ("2026-10-16", "2026-10-16")),
        ("tomorrow line CA01 output", ("2026-10-16", "2026-10-16")), ("내일 CA01 생산량", ("2026-10-16", "2026-10-16")),
        ("모레 CA01 생산량", ("2026-10-17", "2026-10-17")), ("ngày kia line CA01", ("2026-10-17", "2026-10-17")),
        ("ngày mốt line CA01", ("2026-10-17", "2026-10-17")), ("the day after tomorrow line CA01", ("2026-10-17", "2026-10-17")),
        ("sản lượng tuần sau của line CA01", ("2026-10-19", "2026-10-25")), ("san luong tuan sau cua ARMB", ("2026-10-19", "2026-10-25")),
        ("tuần tới line CA01", ("2026-10-19", "2026-10-25")), ("next week CA01 output", ("2026-10-19", "2026-10-25")),
        ("다음 주 CA01 생산량", ("2026-10-19", "2026-10-25")),
        ("tháng sau line CA01", ("2026-11-01", "2026-11-30")), ("thang toi line CA01", ("2026-11-01", "2026-11-30")),
        ("next month CA01 output", ("2026-11-01", "2026-11-30")), ("다음 달 CA01 생산량", ("2026-11-01", "2026-11-30")),
    ):
        check("bang %r" % c, khoang(c) == want, doc(c))
    # ky tuong lai co co tuong_lai; ky da qua / dang chay thi khong
    for c in ("ngày mai line CA01", "sáng mai line CA01", "tuần sau line CA01", "tháng sau line CA01", "tháng 12 tới",
              "tháng 10 tới", "ngày kia line CA01", "내일 CA01", "next week CA01", "tomorrow CA01"):
        d = doc(c)
        check("tuong_lai %r" % c, isinstance(d, tuple) and d[3] is True, d)
    for c in ("hqua line CA01", "tuần trc line CA01", "sáng nay line CA01", "20/9 line CA01", "nửa đầu năm line CA01"):
        d = doc(c)
        check("khong tuong_lai %r" % c, isinstance(d, tuple) and d[3] is False, d)
    # hoi lai: D <= M voi dau gach, nua nam sau, 7월 8월, hom nay va ngay mai (H70)
    for c in ("ngày 5-9 line CA01", "ngay 10-12 line CA01", "ngày 9-9 line CA01", "nửa năm sau line CA01",
              "7월 8월 CA01 생산량", "hôm nay và ngày mai line CA01", "ngày mai và hôm nay line CA01",
              "hôm nay, sáng mai line CA01", "today and tomorrow CA01", "오늘과 내일 CA01", "tháng 7 với tháng 9 line CA01"):
        check("ASK %r" % c, doc(c) == "ASK", doc(c))
    # "sap toi" khong so van khong ra ky (H70: hoi lai o lop tren, o day khong doan)
    for c in ("tháng sắp tới line CA01", "sắp tới line CA01 sản lượng"):
        d = doc(c)
        check("sap toi tran khong ra ky %r" % c, d is None or d == "ASK", d)


# ------------------------------------------------------------------ (3) doi chung
def t_doi_chung():
    for c in ("version 15.10", "version 15.10 line CA01", "15.10 kg line CA01", "15.10kg", "H2O line CA01", "line H1 oee",
              "H1 oee", "H2 oee", "1/2 ca line CA01", "tỷ lệ 3/4 line CA01", "ver 20.9 line CA01", "ver 20.9", "A20/9 line CA01",
              "3/9/2026-001", "SN 3/9/2026-20/9/2026-001", "model 15.10", "20.9 mm line CA01", "20.9 ver", "1/2 ca",
              "tiến độ 3/4", "tỷ lệ 15.10%", "line CA01 6 h qua", "6h qua line CA01", "6 h qua", "3 tháng tới line CA01",
              "vài tuần tới line CA01", "2 tuần sau line CA01", "những tháng tới line CA01", "hai tháng sau line CA01",
              "tuần sau khi chốt line CA01", "tháng sau khi chốt line CA01", "thứ 2 tuần sau line CA01",
              "tháng 9 sau khi chốt line CA01", "tháng 11 tới nay line CA01", "15.10 - 20.10 line CA01",
              "15.10 đến 20.10 line CA01", "ngày 15-10-2026 line CA01 loi", "ngay 15 - 20 line CA01", "toi nay muon xem",
              "H2 line CA01", "nửa line CA01", "15.10.2026", "15.10.26", "line CA01 v15.10"):
        d = doc(c)
        check("doi chung khong thanh moc moi %r" % c, d is None or d == "ASK" or d[2] in (
            "date_range", "day_full", "month", "bare", "now", "time_window", "year", "month_year", "quarter"), d)
        if isinstance(d, tuple):
            check("doi chung khong thanh key B65-8b %r" % c, d[2] not in (
                "day_month", "day_month_gach", "month_next", "tomorrow", "day_after_tomorrow", "next_week", "next_month",
                "today", "yesterday", "last_week"), d)
    # so tran co don vi dem / tien dung sau + ngay khong ton tai -> khong phai ngay
    for c in ("3.5 triệu sản phẩm line CA01", "2.5 nghìn USD line CA01", "15.10 giờ line CA01", "31.2 line CA01", "30.2 line CA01",
              "ngày 31-2 line CA01", "29.2 line CA01", "32.10 line CA01", "15.13 line CA01", "0.5 line CA01"):
        d = doc(c)
        check("so tran khong phai ngay %r" % c, d is None or d == "ASK" or d[2] not in ("day_month", "day_month_gach"), d)
    # dau gach Unicode khac (en/em dash, minus) sau "ngay": khong doc im lang ky khac — None / hoi lai, khong ra ngay sai
    for c in ("ngày 15\u201310 line CA01", "ngày 15\u201410 line CA01", "ngày 15\u221210 line CA01", "ngày 15\u201010 line CA01"):
        d = doc(c)
        check("gach la khong ra ngay sai %r" % c, d is None or d == "ASK" or d[:2] in (HOM_NAY, ("2026-10-15", "2026-10-15")), d)
    # ky tu trang la / hoa thuong / rac: khong 500, van doc
    for c, want in (("ngày\xa0mai line CA01", ("2026-10-16", "2026-10-16")), ("NGÀY MAI line CA01", ("2026-10-16", "2026-10-16")),
                    ("SÁNG MAI line CA01", ("2026-10-16", "2026-10-16")), ("HÔM\xa0WA line CA01", HOM_QUA),
                    ("TUẦN\tTRC line CA01", TUAN_TRUOC), ("\ufeff15.10 line CA01", HOM_NAY), ("15.10\xa0line CA01", HOM_NAY),
                    ("tháng\xa012\xa0tới", ("2026-12-01", "2026-12-31"))):
        got = khoang(c)
        check("trang la / hoa thuong %r" % c, got == want or (c.startswith("\ufeff") and got in (want, None)), got)
    for c in ("\x00", "\ud800", "ngày mai\x00", "15.10\x00", "\ud800 hqua", "tháng 12 tới\ud800"):
        try:
            te.find(c, T)
            te.hieu_thoi_gian(c, T)
            check("rac khong 500 %r" % c, True)
        except Exception as e:  # noqa: BLE001
            check("rac khong 500 %r -> %r" % (c, e), False)
    # khong dinh chu khac: "hqua"/"hom wa" la token rieng
    for c in ("xhqua", "hquax", "ahom wa", "hom way", "tuan trcx"):
        d = doc(c)
        check("token rieng %r" % c, d is None or (isinstance(d, tuple) and d[2] not in ("yesterday", "last_week")), d)
    # giu nguyen
    check("tháng 12 năm nay = 12/2026", khoang("tháng 12 năm nay") == ("2026-12-01", "2026-12-31"), doc("tháng 12 năm nay"))
    check("năm sau = 2027", khoang("năm sau") == ("2027-01-01", "2027-12-31"), doc("năm sau"))
    check("tháng 9 = thang 9/2026 (lan gan nhat)", khoang("tháng 9 line CA01") == ("2026-09-01", "2026-09-30"))
    check("tháng 12 (khong 'toi') = 12/2025", khoang("tháng 12 line CA01") == ("2025-12-01", "2025-12-31"))
    check("hôm qua", khoang("hôm qua line CA01") == HOM_QUA)
    check("tuần trước", khoang("tuần trước line CA01") == TUAN_TRUOC)
    check("từ 15/9 đến 20/9", khoang("từ 15/9 đến 20/9 line CA01") == ("2026-09-15", "2026-09-20"))
    check("3/9/2026 la ngay day du", khoang("3/9/2026 line CA01") == ("2026-09-03", "2026-09-03"))
    check("H1 2026 giu", khoang("H1 2026") == ("2026-01-01", "2026-06-30"))
    check("first half of the year van hoi lai", doc("first half of the year") == "ASK", doc("first half of the year"))
    check("first 6 months of the year (en) van hoi lai", doc("first 6 months of the year") == "ASK")
    # hom nay va hom qua van nhu cu (chi cap hom nay + ngay mai bi hoi lai)
    d = doc("hôm qua và hôm nay line CA01")
    check("hom qua va hom nay khong bi ASK moi", d != "ASK", d)
    # thang hien tai khong lui: dang thang 10, "thang 10 toi" la 10/2027 (khong phai 10/2026 dang chay)
    check("thang 10 toi (dang thang 10) != thang nay", khoang("tháng 10 tới") == ("2027-10-01", "2027-10-31"))
    # nam khac: today 2027-01-05 -> "thang 12 toi" = 12/2027? khong: 12 > 1 nen nam nay 2027
    r = te.find("tháng 12 tới", date(2027, 1, 5))
    check("thang 12 toi luc 5/1/2027 = 12/2027", r and r["from"] == "2027-12-01", r)
    r = te.find("tháng 12 tới", date(2026, 12, 3))
    check("thang 12 toi luc 3/12/2026 = 12/2027", r and r["from"] == "2027-12-01", r)
    r = te.find("nửa cuối năm", date(2027, 2, 3))
    check("nua cuoi nam luc 2/2027 = nam nay 2027 (tuong lai)", r and r["from"] == "2027-07-01" and r.get("tuong_lai"), r)


# ------------------------------------------------------------------ (2b) S2: "toi" = den; so do dau cau khong la ngay
def t_s2():
    """Vong 2: (a) 'tu thang 9 toi hom nay' khong thanh 9/2027; (b) '3.5 tan' dau cau khong thanh ngay 3/5."""
    def keys(c):
        return [x["key"] for x in te.hieu_thoi_gian(c, T) if x["loai"] == "moc"]
    for c in ("từ tháng 9 tới hôm nay", "tháng 9 tới hôm qua", "từ tháng 8 tới hqua", "từ tháng 8 tới tuần trc",
              "tháng 8 tới cuối tháng", "tháng 9 tới hiện tại", "tháng 9 tới bây giờ", "tháng 9 tới today", "từ tháng 9 tới",
              "since tháng 9 tới"):
        check("S2 'toi' = den, khong month_next %r" % c, "month_next" not in keys(c), keys(c))
        for x in te.hieu_thoi_gian(c, T):
            check("S2 khong ky 2027 %r" % c, not str(x.get("from")).startswith("2027"), x)
    # doi chung: 'thang N toi' that su la tuong lai van doc
    check("S2 thang 12 toi giu", khoang("tháng 12 tới") == ("2026-12-01", "2026-12-31"))
    check("S2 thang 9 sau (khong tu) giu 2027", khoang("tháng 9 sau") == ("2027-09-01", "2027-09-30"))
    for so in ("3.5", "12.5", "20.9"):
        for dv in ("tấn", "tan", "tr", "độ", "ngày", "tuần", "tháng", "năm", "tiếng", "hours", "units", "pieces", "kW",
                   "kV", "bar", "lít", "tấn hôm qua"):
            c = "%s %s" % (so, dv)
            check("S2 so do khong la ngay %r" % c, "day_month" not in keys(c), keys(c))
    # doi chung: ngay tran dau cau van doc khi het cau / dau cau / doi tuong MES / ma co so
    for c, want in (("15.10", HOM_NAY), ("15.10?", HOM_NAY), ("15.10 line CA01", HOM_NAY), ("20/9 line CA01", ("2026-09-20", "2026-09-20")),
                    ("20.9 BA01 loi nhieu ko", ("2026-09-20", "2026-09-20")), ("15.10 ARMA oee bao nhieu", HOM_NAY),
                    ("ngày 15-10", HOM_NAY), ("ngày 3.5 tấn", ("2026-05-03", "2026-05-03")),
                    ("vào 12.5 tiếng", ("2026-05-12", "2026-05-12")), ("20/9 sản lượng", ("2026-09-20", "2026-09-20"))):
        check("S2 ngay tran van doc %r" % c, khoang(c) == want, doc(c))


# ------------------------------------------------------------------ (4) app: ky chua toi
def t_app():
    try:
        from app.app import _cau_ky_tuong_lai as KTL, _HOI_KE_HOACH
    except Exception as e:  # noqa: BLE001
        print("(bo qua muc 4: khong import duoc app.app: %r)" % (e,))
        return

    def _phieu(c):
        # Phieu tuong duong cau tho: khoang = span cac moc; cum ke hoach -> y_dinh=kiem_tra_ke_hoach (D1 mien).
        _hs = [x for x in te.hieu_thoi_gian(c, T) if x.get("loai") == "moc" and x.get("from") and x.get("to")]
        _p = {"kind": "data", "entity": "production", "khung": {"thoi_gian": {"nguyen_van": c}}}
        if _hs:
            _p["args"] = {"from": min(x["from"] for x in _hs), "to": max(x["to"] for x in _hs)}
        if _HOI_KE_HOACH.search(c):
            _p["khung"]["y_dinh"] = "kiem_tra_ke_hoach"
        return KTL("vi", T, _p)
    for c in ("sản lượng ngày mai của line CA01", "sản lượng tuần sau của line CA01", "sản lượng sáng mai", "sản lượng tháng sau",
              "sản lượng tháng 12 tới", "tomorrow output of line CA01", "다음 주 생산량", "sản lượng ngày kia"):
        kq = _phieu(c)
        check("chua toi %r" % c, kq is not None and ("chưa" in kq or "아직" in kq or "not" in kq.lower() or "yet" in kq.lower()), kq)
    for c in ("sản lượng hôm qua", "sản lượng tuần trc", "sản lượng sáng nay", "sản lượng hôm nay và ngày mai",
              "sản lượng nửa đầu năm", "kế hoạch tuần sau của line CA01", "mục tiêu tuần sau của ca01"):
        check("khong chan 'chua toi' %r" % c, _phieu(c) is None, _phieu(c))


# ------------------------------------------------------------------ (5) ReDoS
def t_redos():
    N = 20000
    mau = [" " * N + "15.10", "15.10" + " " * N, "hôm " * (N // 4), "15." * (N // 3), "1" * N + ".10", "tháng 12 " * (N // 9),
           "tháng 12 tới " * (N // 12), "tuần " * (N // 5), "sáng " * (N // 5), "nửa đầu " * (N // 8), "7월 " * (N // 3),
           "ngày 15-" * (N // 7), "h" * N + "qua", "hqua " * (N // 5), "tuần sắp " * (N // 9), "tháng sắp tới " * (N // 14),
           "​" * N + "ngày mai", "ngày mai​" * (N // 9), "15.10 " * (N // 6), "ngày 5-9 " * (N // 9)]
    for s in mau:
        t0 = time.process_time()
        te.find(s, T)
        dt1 = time.process_time() - t0
        t0 = time.process_time()
        te.hieu_thoi_gian(s, T)
        dt2 = time.process_time() - t0
        check("ReDoS find %.2fs hieu %.2fs | %r" % (dt1, dt2, s[:24]), dt1 < 1.0 and dt2 < 1.0)


def main():
    goc_hn, goc_bg = gio_vn.hom_nay, gio_vn.bay_gio
    gio_vn.hom_nay = lambda now=None: goc_hn(now or BAY_GIO)
    gio_vn.bay_gio = lambda now=None: goc_bg(now or BAY_GIO)
    try:
        check("hom nay co dinh 15/10/2026", MQ.T == T, MQ.T)
        for fn in (t_fixtures, t_bang, t_doi_chung, t_s2, t_app, t_redos):
            try:
                fn()
            except Exception as e:  # noqa: BLE001
                import traceback
                traceback.print_exc()
                check("%s vo %r" % (fn.__name__, e), False)
    finally:
        gio_vn.hom_nay, gio_vn.bay_gio = goc_hn, goc_bg
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
