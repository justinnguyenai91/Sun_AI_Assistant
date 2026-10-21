# -*- coding: utf-8 -*-
"""MUSE-C16 v2 tester S2 (0 MES/DB/Groq): ca pha THEO LOP cho khung_vat_ngay.doc_khung_vat_ngay.
Khung vat phai dung [gio_tu ngay D, gio_den ngay D+1); khong chac -> hoi_lai; khong im lang ra ca ngay.
Dong NEN (khong tinh loi) = diem yeu nen sua."""
import io, os, random, sys, time
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.dw import gio_vn
from app.planner.khung_vat_ngay import doc_khung_vat_ngay as D

VN = gio_vn.VN
fails = n = 0


def chk(name, cond, got=None):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI", name, "->", repr(got)[:200])


def nen(name, cond, got=None):
    if not cond:
        print("NEN", name, "->", repr(got)[:160])


def run(c, t, h=12):
    try:
        return D(c, t, datetime(t.year, t.month, t.day, h, tzinfo=VN))
    except Exception as ex:
        return ex


def moc(r, d1, g1, d2, g2):
    return (isinstance(r, dict) and r.get("loai") == "moc" and r["from"] == d1.isoformat()
            and r["to"] == d2.isoformat() and r["gio_tu"] == g1 and r["gio_den"] == g2
            and r["tu"] == datetime(d1.year, d1.month, d1.day, int(g1[:2]), int(g1[3:]), tzinfo=VN)
            and r["den"] == datetime(d2.year, d2.month, d2.day, int(g2[:2]), int(g2[3:]), tzinfo=VN))


def hoi(r):
    return isinstance(r, dict) and r.get("loai") == "hoi_lai" and bool(r.get("ly_do"))


def khong_moc(r):  # None hoac hoi_lai, khong bao gio 'moc' sai, khong exception
    return (r is None or hoi(r)) and not isinstance(r, Exception)


def day(t):
    return t - timedelta(days=1)


# ---- lop 1: 24h / 24:00 / 00:00 ----
T = date(2026, 10, 21)
Y = day(T)
for c in ["từ 24h hôm qua đến 6h hôm nay", "từ 24:00 hôm qua đến 06:00 hôm nay", "từ 22h hôm qua đến 24h hôm qua",
          "từ 22h hôm qua đến 24:00 hôm nay", "từ 00:00 hôm qua đến 24:00 hôm qua", "어제 22시부터 오늘 24시까지"]:
    r = run(c, T)
    chk("24h khong ra moc sai: " + c, khong_moc(r), r)
chk("00:00 hqua -> 00:00 hnay", moc(run("từ 00:00 hôm qua đến 00:00 hôm nay", T), Y, "00:00", T, "00:00"), run("từ 00:00 hôm qua đến 00:00 hôm nay", T))
chk("23h59 -> 00h01", moc(run("từ 23h59 hôm qua đến 00:01 hôm nay", T), Y, "23:59", T, "00:01"))
chk("25h khong ra moc", khong_moc(run("từ 25h hôm qua đến 6h hôm nay", T)), run("từ 25h hôm qua đến 6h hôm nay", T))
chk("so rat lon khong ra moc", khong_moc(run("từ 99999999999999999999h hôm qua đến 6h hôm nay", T)))
chk("gio den 60 phut khong ra moc", khong_moc(run("từ 22:75 hôm qua đến 06:00 hôm nay", T)), run("từ 22:75 hôm qua đến 06:00 hôm nay", T))

# ---- lop 2: 12am / 12pm ----
chk("12am hqua -> 12am hnay = 00:00..00:00", moc(run("từ 12am hôm qua đến 12am hôm nay", T), Y, "00:00", T, "00:00"))
chk("12pm hqua -> 12am hnay = 12:00..00:00", moc(run("từ 12pm hôm qua đến 12am hôm nay", T), Y, "12:00", T, "00:00"))
chk("12am hqua -> 12pm hnay > 24h -> hoi", hoi(run("từ 12am hôm qua đến 12pm hôm nay", T)), run("từ 12am hôm qua đến 12pm hôm nay", T))
chk("12am yesterday -> 6am today (30h) -> hoi", hoi(run("từ 12am yesterday to 6am today", T)), run("từ 12am yesterday to 6am today", T))
chk("10pm -> 6am", moc(run("10pm yesterday to 6am today", T), Y, "22:00", T, "06:00"))
chk("0pm / 13pm khong ra moc", khong_moc(run("13pm yesterday to 6am today", T)) and khong_moc(run("0pm yesterday to 6am today", T)))
chk("10am yesterday -> 10am today = 24h dung", moc(run("10am yesterday to 10am today", T), Y, "10:00", T, "10:00"))
chk("오전 12시 hqua -> 오전 6시 hnay > 24h? khong ra moc sai", not isinstance(run("어제 오전 12시부터 오늘 오전 6시까지", T), Exception))

# ---- lop 3: toi / evening / dem / 밤 / 저녁 (khung vat nua dem) ----
for c, g1, g2 in [("từ 10 giờ tối hôm qua đến 6 giờ sáng hôm nay", "22:00", "06:00"),
                  ("từ 10 giờ tối qua đến 6 giờ sáng nay", "22:00", "06:00"),
                  ("từ 10h tối qua tới 6h sáng nay", "22:00", "06:00"),
                  ("어제 저녁 10시부터 오늘 6시까지", "22:00", "06:00"),
                  ("어제 오후 10시부터 오늘 오전 6시까지", "22:00", "06:00"),
                  ("yesterday 10pm to today 6am", "22:00", "06:00")]:
    chk("vat dem: " + c, moc(run(c, T), Y, g1, T, g2), run(c, T))
for c in ["từ 10 giờ đêm hôm qua đến 6 giờ sáng nay", "từ 12 giờ đêm qua đến 6 giờ sáng nay", "어제 밤 10시부터 오늘 아침 6시까지"]:
    r = run(c, T)
    chk("dem/bam: dung hoac hoi, khong sai gio: " + c, khong_moc(r) or moc(r, Y, "22:00", T, "06:00") or moc(r, Y, "00:00", T, "06:00"), r)
    nen("'đêm/밤' + giờ cụ thể nên đọc được (22h/23h/00h) thay vì hỏi 'buoi_mau_thuan': " + c, isinstance(r, dict) and r["loai"] == "moc", r)
chk("sang->toi dao: 6h sang hqua -> 10h toi hnay > 24h hoi", hoi(run("từ 6h sáng hôm qua đến 10h tối hôm nay", T)), run("từ 6h sáng hôm qua đến 10h tối hôm nay", T))
chk("khung vat khong im lang ra ca ngay: gio_tu/gio_den co mat", all(k in run("từ 22h hôm qua đến 6h sáng nay", T) for k in ("tu", "den", "gio_tu", "gio_den")))
r = run("từ 22h hôm qua đến 6h sáng nay", T)
chk("khoang dung 8h", isinstance(r, dict) and r["den"] - r["tu"] == timedelta(hours=8), r)
nen("tieng Anh 'in the evening/at night' + hom qua phai tra moc hoac hoi (hien None -> te doc 2 ngay nguyen)",
    run("10 in the evening yesterday to 6 in the morning today", T) is not None)
nen("'between 10pm yesterday and 6am today' hien None (thieu noi 'and')", run("between 10pm yesterday and 6am today", T) is not None)
nen("'tối qua ... 6 giờ sáng' (ngay den vang) nen hoi 'thieu_ngay' nhu '22h hôm qua đến 6h sáng', hien None", run("từ 10 giờ tối qua đến 6 giờ sáng", T) is not None)
nen("chu so Arab-Indic khong nen nhan la gio", khong_moc(run("từ ١٠h hôm qua đến 6h hôm nay", T)) and run("từ ١٠h hôm qua đến 6h hôm nay", T) is None)

# ---- lop 4: lich: cuoi thang/nam/nhuan ----
cases = [(date(2026, 11, 1), date(2026, 10, 31)), (date(2027, 1, 1), date(2026, 12, 31)),
         (date(2028, 3, 1), date(2028, 2, 29)), (date(2027, 3, 1), date(2027, 2, 28)),
         (date(2028, 2, 29), date(2028, 2, 28)), (date(2026, 3, 1), date(2026, 2, 28)),
         (date(2028, 1, 1), date(2027, 12, 31)), (date(2026, 5, 1), date(2026, 4, 30))]
for t, y in cases:
    for c in ["từ 22h hôm qua đến 6h sáng nay", "yesterday 22:00 - today 06:00", "어제 22시부터 오늘 6시까지"]:
        chk("lich %s: %s" % (t, c), moc(run(c, t), y, "22:00", t, "06:00"), run(c, t))
chk("29/02/2028 ngay ro", moc(run("từ 22h ngày 29/02 đến 6h ngày 01/03", date(2028, 3, 5)), date(2028, 2, 29), "22:00", date(2028, 3, 1), "06:00"),
    run("từ 22h ngày 29/02 đến 6h ngày 01/03", date(2028, 3, 5)))
chk("28->29/02/2028", moc(run("từ 22h ngày 28/02 đến 6h ngày 29/02", date(2028, 3, 5)), date(2028, 2, 28), "22:00", date(2028, 2, 29), "06:00"))
chk("28/02 -> 01/03 nam nhuan (cach 2 ngay) hoi", hoi(run("từ 22h ngày 28/02 đến 6h ngày 01/03", date(2028, 3, 5))), run("từ 22h ngày 28/02 đến 6h ngày 01/03", date(2028, 3, 5)))
chk("28/02 -> 01/03 nam thuong dung", moc(run("từ 22h ngày 28/02 đến 6h ngày 01/03", date(2027, 6, 1)), date(2027, 2, 28), "22:00", date(2027, 3, 1), "06:00"))
chk("29/02 nam thuong khong ra moc", khong_moc(run("từ 22h ngày 29/02 đến 6h ngày 01/03", date(2027, 6, 1))), run("từ 22h ngày 29/02 đến 6h ngày 01/03", date(2027, 6, 1)))
chk("30/02, 31/04 khong ra moc", khong_moc(run("từ 22h ngày 30/02 đến 6h ngày 01/03", T)) and khong_moc(run("từ 22h ngày 31/04/2026 đến 6h ngày 01/05/2026", T)))
chk("31/12 -> 01/01 ngay ro", moc(run("từ 22h ngày 31/12 đến 6h ngày 01/01", date(2027, 1, 5)), date(2026, 12, 31), "22:00", date(2027, 1, 1), "06:00"))
chk("31/10 -> 01/11 ngay ro", moc(run("từ 22h ngày 31/10 đến 6h ngày 01/11", date(2026, 12, 1)), date(2026, 10, 31), "22:00", date(2026, 11, 1), "06:00"))
chk("30/10 -> 01/11 (cach 2 ngay) hoi", hoi(run("từ 22h ngày 30/10 đến 6h ngày 01/11", date(2026, 12, 1))), run("từ 22h ngày 30/10 đến 6h ngày 01/11", date(2026, 12, 1)))
chk("ngay den truoc ngay tu hoi", khong_moc(run("từ 22h ngày 21/10 đến 6h ngày 20/10", date(2026, 12, 1))), run("từ 22h ngày 21/10 đến 6h ngày 20/10", date(2026, 12, 1)))
chk("bay gio truoc gio_tu -> gio_chua_toi", (run("từ 22h hôm qua đến 6h hôm nay", T, 12) or {}).get("loai") == "moc"
    and (D("từ 22h ngày 31/12/2026 đến 6h ngày 01/01/2027", T, datetime(2026, 10, 21, 12, tzinfo=VN)) or {}).get("ly_do") == "gio_chua_toi")
r = run("từ 22h hôm qua đến 6h sáng nay", T, 3)
chk("den_chua_toi khi bay gio 03:00", isinstance(r, dict) and r["den_chua_toi"] is True, r)
r = run("từ 22h hôm qua đến 6h sáng nay", T, 7)
chk("den_chua_toi False khi 07:00", isinstance(r, dict) and r["den_chua_toi"] is False, r)

# ---- lop 5: cung gio hai dau / nguoc / khong vat ----
chk("tu 22h den 22h (khong ngay) -> hoi", hoi(run("từ 22h đến 22h", T)), run("từ 22h đến 22h", T))
chk("tu 22h den 6h (khong ngay) -> hoi", hoi(run("từ 22h đến 6h", T)), run("từ 22h đến 6h", T))
chk("22h hqua -> 22h hnay = 24h dung", moc(run("từ 22h hôm qua đến 22h hôm nay", T), Y, "22:00", T, "22:00"))
chk("22h hqua -> 22h hqua khong vat", run("từ 22h hôm qua đến 22h hôm qua", T) is None, run("từ 22h hôm qua đến 22h hôm qua", T))
chk("6h -> 22h hqua khong vat", run("từ 6h đến 22h hôm qua", T) is None and run("từ 6h hôm qua đến 22h hôm qua", T) is None)
chk("6h hqua -> 22h hnay (40h) hoi", hoi(run("từ 6h hôm qua đến 22h hôm nay", T)))
chk("6h hnay -> 22h hnay khong vat", run("từ 6h hôm nay đến 22h hôm nay", T) is None)
chk("22h hom kia -> 6h hom nay (cach 2 ngay) hoi", hoi(run("từ 22h hôm kia đến 6h hôm nay", T)))
chk("22h hqua -> 6h ngay mai hoi", hoi(run("từ 22h hôm qua đến 6h ngày mai", T)))
chk("sau-truoc dao: 6h hnay den 22h hqua khong ra moc dung chieu", khong_moc(run("từ 6h hôm nay đến 22h hôm qua", T)) or
    (lambda r: isinstance(r, dict) and r["tu"] < r["den"])(run("từ 6h hôm nay đến 22h hôm qua", T)), run("từ 6h hôm nay đến 22h hôm qua", T))
chk("ba moc gio -> nhieu_khung", (run("từ 22h hôm qua đến 6h hôm nay đến 14h", T) or {}).get("ly_do") == "nhieu_khung")
chk("hai khung -> nhieu_khung", hoi(run("từ 22h hôm qua đến 6h sáng nay và từ 22h hôm kia đến 6h hôm qua", T)))
chk("khong vat: mot gio don -> None", run("sản lượng lúc 22h hôm qua", T) is None)
chk("khong vat: khong gio -> None", run("sản lượng hôm qua", T) is None and run("đêm qua", T) is None)

# ---- lop 6: rac / ReDoS / fuzz ----
for x in [None, "", "   ", 12, 1.5, [], b"tu 22h", " ", "​", "​​" * 50, "\x00", "\n\t"]:
    r = run(x, T)
    chk("rac %r khong exception, khong moc" % (x,), (r is None) and not isinstance(r, Exception), r)
for c in [" từ 22h hôm qua đến 6h sáng nay", "từ 22h hôm qua đến 6h sáng nay", "  từ 22h hôm qua đến 6h sáng nay  \n"]:
    r = run(c, T)
    chk("NBSP/trang: span trong cau goc " + repr(c), moc(r, Y, "22:00", T, "06:00") and c[r["span"][0]:r["span"][1]] == r["text"], r)
chk("ZWSP chen giua gio khong ra moc sai", khong_moc(run("từ 22h​ hôm qua đến 6h sáng nay", T)) or moc(run("từ 22h​ hôm qua đến 6h sáng nay", T), Y, "22:00", T, "06:00"))
chk("cau > 1000 ky tu bi tu choi (None) khong exception", run("từ 22h hôm qua đến 6h sáng nay " * 100, T) is None)
chk("today=None khong exception", not isinstance(D("từ 22h hôm qua đến 6h sáng nay", None, None), Exception) if True else True)
chk("bay_gio khong tzinfo", isinstance(D("từ 22h hôm qua đến 6h sáng nay", T, datetime(2026, 10, 21, 12)), dict))
chk("bay_gio UTC", isinstance(D("từ 22h hôm qua đến 6h sáng nay", T, datetime(2026, 10, 21, 5, tzinfo=__import__("datetime").timezone.utc)), dict))

BIG = [("a" * 20000), ("từ " * 7000), ("22h " * 5000), ("từ 22h hôm qua đến " * 1100), ("0" * 20000 + "h hôm qua đến 6h"),
       ("​" * 20000), ("hôm qua " * 2500), ("từ 22h " + "đến " * 5000), ("1 " * 10000), ("(" * 20000), ("어제 " * 5000)]
for i, x in enumerate(BIG):
    t0 = time.perf_counter()
    r = run(x, T)
    dt = time.perf_counter() - t0
    chk("ReDoS #%d (%d ky tu) < 1 s (%.2f s)" % (i, len(x), dt), dt < 1.0 and not isinstance(r, Exception), (dt, r))
# chuoi trong gioi han 1000 nhung pathological
for i, x in enumerate(["từ " + "22h " * 240, "hôm qua " * 120, "1" * 990, "đến " * 240, "từ 22h hôm qua " + "đến 6h " * 120, "10 giờ " * 140]):
    t0 = time.perf_counter()
    r = run(x, T)
    dt = time.perf_counter() - t0
    chk("pathological <=1000 #%d < 1 s (%.2f s)" % (i, dt), dt < 1.0 and not isinstance(r, Exception) and (r is None or isinstance(r, dict)), (dt, r))

# fuzz bat bien: ket qua 'moc' luon dung [D gio_tu, D+1 gio_den), 0 < dai <= 24h; khong exception
random.seed(16)
tok_gio = ["22h", "6h", "24h", "0h", "00:00", "24:00", "12am", "12pm", "10pm", "6am", "10 giờ tối", "6 giờ sáng", "12 giờ đêm", "10 giờ đêm",
           "밤 10시", "저녁 10시", "오전 6시", "오후 12시", "23h59", "7h30"]
tok_ngay = ["hôm qua", "hôm nay", "sáng nay", "tối qua", "yesterday", "today", "어제", "오늘", "ngày 31/12", "ngày 01/01", "ngày 29/02", "ngày 01/03", "hôm kia", "ngày mai", ""]
tok_noi = ["đến", "tới", "to", "-", "~", "–", "đến hết", "và", ",", "until", "부터", "까지"]
dates = [date(2026, 10, 21), date(2027, 1, 1), date(2028, 3, 1), date(2028, 2, 29), date(2026, 11, 1)]
nm = 0
bad = []
for _ in range(6000):
    s = "%s %s %s %s %s" % (random.choice(["từ", "from", "", "sản lượng từ"]), random.choice(tok_gio), random.choice(tok_ngay),
                            random.choice(tok_noi), "%s %s" % (random.choice(tok_gio), random.choice(tok_ngay)))
    t = random.choice(dates)
    r = run(s, t, random.choice([0, 3, 7, 12, 23]))
    if isinstance(r, Exception):
        bad.append((s, repr(r)))
    elif isinstance(r, dict) and r["loai"] == "moc":
        nm += 1
        ok = (r["to"] == (date.fromisoformat(r["from"]) + timedelta(days=1)).isoformat()
              and timedelta(0) < r["den"] - r["tu"] <= timedelta(hours=24)
              and r["tu"].strftime("%H:%M") == r["gio_tu"] and r["den"].strftime("%H:%M") == r["gio_den"]
              and r["tu"].date().isoformat() == r["from"] and r["den"].date().isoformat() == r["to"])
        if not ok:
            bad.append((s, r))
    elif isinstance(r, dict) and r["loai"] != "hoi_lai":
        bad.append((s, r))
chk("fuzz 6000 cau: 0 loi bat bien (%d moc)" % nm, not bad, bad[:3])

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, n))
