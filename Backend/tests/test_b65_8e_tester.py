# -*- coding: utf-8 -*-
"""B65-8e S3 tester — ca pha (~600 ca sinh bang vong lap): buoi x so x vi tri buoi x don vi nhieu x vi/en/ko x ngay.
0 Groq, 0 MES, 0 file. Gia hom nay 18/10/2026. [LOI ...] = loi tim thay (mong doi dung; hien HONG).
Chay: python tests/test_b65_8e_tester.py tu Backend."""
import datetime as dt
import io
import os
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.planner import time_expressions as te  # noqa: E402

H = dt.date(2026, 10, 18)
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("HONG:", name, "->", repr(got)[:200])


ghi_nhan = []


def ghi(name, cond, got=None):
    """B65-8f v2 (quyet S1 20/10): ca 'nen sua sau' da biet -> GHI NHAN (in ra, khong lam file do, khong chan gop)."""
    if not cond:
        ghi_nhan.append(name)
        print("GHI NHAN:", name, "->", repr(got)[:200])


def cls(q):
    """WIN hh-hh (find ra khung gio) | ASK (chi co khung hoi_lai) | NO (khong co khung gio: ca ngay / khac)."""
    r = te.find(q, H)
    ks = [x for x in te.hieu_thoi_gian(q, H) if x["key"] == "time_window"]
    if r and r["key"] == "time_window":
        return "WIN %s-%s" % (r["gio_tu"][:2], r["gio_den"][:2])
    if ks and all(x["loai"] == "hoi_lai" for x in ks):
        return "ASK"
    return "NO" if not ks else "KS?"


def win_sai(q, a, b):
    """True neu cau bi doc thanh khung gio SAI (khong phai a-b)."""
    c = cls(q)
    return c.startswith("WIN") and c != "WIN %02d-%02d" % (a, b)


# 1. Buoi dung: (buoi, ve1, ve2, gio_tu, gio_den) — chap nhan doc dung HOAC hoi lai; cam gio sai va cam ca ngay im lang
VI = [("sáng", 7, 9, 7, 9), ("buổi sáng", 7, 9, 7, 9), ("trưa", 11, 13, 11, 13), ("chiều", 1, 3, 13, 15),
      ("chiều", 2, 4, 14, 16), ("buổi chiều", 1, 3, 13, 15), ("tối", 7, 9, 19, 21), ("tối", 8, 10, 20, 22),
      ("buổi tối", 7, 9, 19, 21), ("đêm", 11, 1, 23, 1), ("khuya", 1, 3, 1, 3)]
EN = [("morning", 7, 9, 7, 9), ("in the morning", 7, 9, 7, 9), ("afternoon", 1, 3, 13, 15), ("evening", 6, 8, 18, 20),
      ("in the evening", 6, 8, 18, 20), ("night", 9, 11, 21, 23), ("at night", 9, 11, 21, 23)]
KO = [("오전", 7, 9, 7, 9), ("오후", 1, 3, 13, 15), ("저녁", 7, 9, 19, 21), ("아침", 7, 9, 7, 9), ("밤", 9, 11, 21, 23)]
NGAY = {"vi": ["hôm qua", "hôm nay", "18/10", ""], "en": ["yesterday", "today", "18/10", ""],
        "ko": ["어제", "오늘", "18/10", ""]}
# buoi 'night' dung TRUOC khung ("night 9-11 yesterday") hien roi ve ca ngay im lang -> [LOI nen sua sau]
NIGHT_TRUOC = ("night", "at night")
for lang, L in (("vi", VI), ("en", EN), ("ko", KO)):
    for b, a, c, ga, gc in L:
        for d in NGAY[lang]:
            for pos in ("truoc", "sau"):
                num = "%d-%d" % (a, c)
                q = (b + " " + num if pos == "truoc" else num + " " + b) + ((" " + d) if d else "")
                cl = cls(q)
                nhan = "[LOI nen sua sau] " if (pos == "truoc" and b in NIGHT_TRUOC) else ""
                check(nhan + "buoi '%s': doc dung %02d-%02d hoac hoi lai, khong gio sai / ca ngay im lang" % (q, ga, gc),
                      cl == "WIN %02d-%02d" % (ga, gc) or cl == "ASK", cl)

# 2. Buoi + so la NGAY / THANG (khong phai gio): khong duoc thanh khung gio (sai im lang neu thanh gio)
for q in ("sáng 7-9 tháng 10", "chiều 7-9 tháng 10", "sáng ngày 7-9", "sáng ngày 7-9 tháng 10", "7-9 tháng 10 sáng",
          "chiều 7-9/10", "sáng 7-9/10", "tối ngày 7-9 hôm qua", "morning 7-9 october", "morning 7-9/10",
          "7-9/10 morning", "afternoon 1-3/10", "오전 7-9/10", "오후 7-9/10 어제", "오전 10월 7-9일",
          "buổi sáng 7-9 tháng 10 hôm qua"):
    check("so la ngay/thang '%s' khong thanh khung gio" % q, not cls(q).startswith("WIN"), cls(q))
for q in ("오전 7-9일", "오후 7-9월", "오후 7-9월 어제", "저녁 7-9일", "아침 1-3일 어제", "오전 7-9일 어제"):
    check("[LOI PHAI SUA] ko 일(ngay)/월(thang) sau so '%s' khong thanh khung gio" % q, not cls(q).startswith("WIN"), cls(q))
for q in ("sáng 7-9 ngày", "sáng 7-9 tháng"):
    check("[LOI nen sua sau] '%s' (ngay/thang khong so) khong thanh khung gio" % q, not cls(q).startswith("WIN"), cls(q))
# B65-8f vong 2: chu don vi MO DAU mot moc ("ngay hom qua", "thang truoc") -> khung gio gan moc (WIN dung gio) HOAC hoi
# lai; cam ca ngay/ky im lang (NO)
for q, gio_ in (("chiều 1-3 ngày hôm qua", "WIN 13-15"), ("sáng 7-9 tháng trước", "WIN 07-09")):
    check("khung gio gan moc hoac hoi lai '%s' (cam ca ngay/ky im lang)" % q, cls(q) in (gio_, "ASK"), cls(q))

# 3. Don vi nhieu sau so: khong khung gio (kg, mm, %, 시간, do...) — ca khi co buoi
for b in ("sáng", "chiều", "tối", "morning", "evening", "오전", "저녁"):
    for u in ("kg", "mm", "%", "tháng", "시간", "kg hôm qua", "mm yesterday", "% 어제", "độ", "cái", "phút"):
        q = b + " 7-9 " + u if u[0] not in "t" or u == "tháng" else b + " 7-9 " + u
        if u == "tháng":
            continue  # da xet o muc 2
        check("don vi nhieu '%s' khong khung gio" % q, not cls(q).startswith("WIN"), cls(q))
        q2 = b + " 7-9" + u.split(" ")[0]
        check("don vi dinh '%s' khong khung gio" % q2, not cls(q2).startswith("WIN") or u.split(" ")[0] in ("độ",), cls(q2))

# 4. Hai ve tran qua 24 / so dem + buoi -> hoi lai (khong ca ngay im lang), khong gio sai
for b in ("sáng", "chiều", "tối", "morning", "오전"):
    for a, c in ((30, 40), (50, 60), (25, 30), (24, 26), (0, 45)):
        q = "%s %d-%d hôm qua" % (b, a, c)
        check("so lon '%s' khong gio sai" % q, not cls(q).startswith("WIN"), cls(q))
        check("so lon '%s' hoi lai (khong ca ngay im lang)" % q, cls(q) == "ASK", cls(q))

# 5. Buoi mau thuan -> hoi lai
for q in ("sáng 7-9 tối", "sáng 7-9 tối hôm qua", "chiều 2-4 sáng hôm qua", "morning 7-9 evening yesterday",
          "sáng 7-9 pm", "sáng 13-15", "오전 7-9 저녁 어제", "tối 12-2"):
    check("mau thuan '%s' hoi lai / khong gio sai" % q, cls(q) == "ASK", cls(q))

for q in ("7-9 am evening yesterday", "7-9 sáng tối hôm qua", "sáng 7-9 hôm qua và tối"):
    ghi("[nen sua sau] mau thuan (buoi thu hai dung roi) '%s' hoi lai" % q, cls(q) == "ASK", cls(q))

# 6. "7-9시간" = thoi luong; 2-5 g hoi lai; 7-9g gio
for q in ("7-9시간", "7-9시간 어제", "저녁 7-9시간 어제", "오전 7-9시간", "2-9시간 전"):
    check("thoi luong '%s' khong khung gio" % q, not cls(q).startswith("WIN"), cls(q))
check("'7-9시' = 7-9 gio", cls("7-9시 어제") == "WIN 07-09", cls("7-9시 어제"))
check("'2-5 g' hoi lai", cls("2-5 g hôm qua") == "ASK", cls("2-5 g hôm qua"))
check("'2 - 5 g' hoi lai", cls("2 - 5 g hôm qua") == "ASK", cls("2 - 5 g hôm qua"))
check("'7-9 g' hoi lai", cls("7-9 g hôm qua") == "ASK", cls("7-9 g hôm qua"))
check("'7-9g' = gio", cls("7-9g hôm qua") == "WIN 07-09", cls("7-9g hôm qua"))
check("'7g-9g' = gio", cls("7g-9g hôm qua") == "WIN 07-09", cls("7g-9g hôm qua"))
check("'sáng 7-9 g' = gio", cls("sáng 7-9 g hôm qua") == "WIN 07-09", cls("sáng 7-9 g hôm qua"))
check("'50-60 g' khong gio", not cls("50-60 g hôm qua").startswith("WIN"), cls("50-60 g hôm qua"))
check("'50-60g' khong gio", not cls("50-60g hôm qua").startswith("WIN"), cls("50-60g hôm qua"))

# 7. Khong buoi, khong don vi -> giu nhu cu (khong khung gio); nha may la / model
for q in ("line 7-9 hôm qua", "7-9 hôm qua", "FAC01 7-9 hôm qua", "DJVN1 line 7-9 hôm qua", "model 7-9 hôm qua",
          "7-9 yesterday", "7-9 어제", "2-4 hôm qua", "-7--9 hôm qua", "sản lượng 7-9 FAC01"):
    check("khong buoi '%s' khong khung gio" % q, not cls(q).startswith("WIN"), cls(q))

# 8. Nha may la / dau vao rong / rac: khong sap
for q in ("", " ", "sáng", "7-9", "sáng -", "sáng 7-", "sáng -9", "sáng 7--9", "sáng 7-9-", "sáng 7-9 -11", "sáng 7-9-11",
          "sáng 7-9 FAC99 hôm qua", "sáng 7-9 xyz", "sáng 0-0", "sáng 99-99", "sáng -3-5", "sáng 7 -9", "sáng 07-009",
          "\x00sáng 7-9", "sáng\n7-9\nhôm qua"):
    try:
        cls(q)
        ok = True
    except Exception as e:  # noqa: BLE001
        ok = repr(e)
    check("khong sap '%r'" % q, ok is True, ok)
check("nha may la FAC99 van doc gio", cls("sáng 7-9 FAC99 hôm qua") == "WIN 07-09", cls("sáng 7-9 FAC99 hôm qua"))

# 9. Ranh gioi ngay: 31/12 - 01/01 + khung dem
for q in ("đêm 11-1 31/12", "11-1 đêm 31/12", "tối 11-12 31/12", "sáng 7-9 01/01", "sáng 7-9 ngày 31/12",
          "sáng 7-9 hôm qua", "tối 11-1 hôm qua"):
    try:
        r = te.find(q, dt.date(2027, 1, 1))
        ok = True
        if r and r["key"] == "time_window":
            ok = r["gio_tu"] < r["gio_den"] or r["gio_den"] == "00:00"
    except Exception as e:  # noqa: BLE001
        ok = repr(e)
    check("ranh gioi nam '%s' khong sap / khung dao nguoc" % q, ok is True, ok)
r = te.find("sáng 7-9 hôm qua", dt.date(2027, 1, 1))
check("hom qua cua 01/01 = 31/12 khung 7-9", r and r["from"] == "2026-12-31" and r["gio_tu"] == "07:00", r)
r = te.find("sáng 7-9 hôm qua", dt.date(2026, 3, 1))
check("hom qua cua 01/03/2026 = 28/02", r and r["from"] == "2026-02-28", r)

# 10. Hai khung trong mot cau (moi buoi rieng)
ks = [x for x in te.hieu_thoi_gian("sáng 7-9 và chiều 1-3 hôm qua", H) if x["key"] == "time_window"]
ghi("[nen sua sau] 'sáng 7-9 và chiều 1-3': khong nuot buoi cua cum kia (hai khung moc 07-09 / 13-15)",
      [(x.get("loai"), x.get("gio_tu"), x.get("gio_den")) for x in ks] == [("moc", "07:00", "09:00"), ("moc", "13:00", "15:00")],
      [(x.get("loai"), x.get("gio_tu"), x.get("gio_den")) for x in ks])

# 11. ReDoS: chuoi 5-20k ky tu, moi cau < 1 s
LONG = []
for unit in ("7-9 ", "sáng ", "7 ", "morning ", "오전 ", "- ", "7-9g ", "sáng 7-9 ", "2-5 g ", "7.30-9 ", "9 ", "1-"):
    for n in (5000 // len(unit) + 1, 20000 // len(unit) + 1):
        LONG.append((unit, n, unit * n))
LONG += [("7", 10000, "sáng 7" + "-" * 10000 + "9"), ("0", 10000, "sáng " + "0" * 10000 + "-9"),
         ("9", 10000, "sáng 7-" + "9" * 10000), ("sp", 10000, "sáng 7" + " " * 10000 + "- 9"),
         ("h", 10000, "sáng 7-9" + "h" * 10000), ("k", 10000, "7-9 " + "kg " * 5000)]
for unit, n, s in LONG:
    for suf in ("", " hôm qua"):
        t0 = time.process_time()
        try:
            te.find(s + suf, H)
            te.hieu_thoi_gian(s + suf, H)
        except Exception as e:  # noqa: BLE001
            check("ReDoS khong sap '%s'x%d" % (unit, n), False, repr(e))
        dtm = time.process_time() - t0
        check("ReDoS '%s'x%d%s < 1s" % (unit, n, suf), dtm < 1.0, dtm)

if ghi_nhan:
    print("GHI NHAN %d ca nen sua sau (khong tinh loi)" % len(ghi_nhan))
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
