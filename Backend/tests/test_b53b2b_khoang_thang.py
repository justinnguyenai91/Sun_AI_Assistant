# -*- coding: utf-8 -*-
"""B53b2b — doc KHOANG THANG (month_span) theo NHOM dau vao. Khong Groq / MES / Redis / DB.

Ma tran: {viet tat "T8", chu "thang 8", so "08/2026"} x {khong nam, nam o dau, nam o cuoi,
ca hai nam, "nam 2025"/"nam nay"/"nam ngoai" cuoi cum} x {moi dau noi chung trong macro
NOI_THANG, co/khong "tu", co/khong dau} x {thuan, cung thang, dao <= 6 (vat nam 12->1, 11->2),
dao > 6} + en/ko + "T1 nam nay". Luat:
  - ca hai dau ro nam      -> doi cho theo (nam, thang), tinh lai bien thang (khong hoan NGAY)
  - con dau phai suy nam   -> dao > 6 thang = mo ho -> None (hoi lai), MOI cach viet
  - mot dau co nam + cung thang ("T8/2025 den T8") -> None (1 hay 13 thang?)
Dot bien tren BAN CHEP trong tempfile.mkdtemp(): bo "->" khoi NOI_THANG, bo luat hoi lai,
bo sap xep (nam, thang) -> test phai bat duoc.

Chay:  python tests/test_b53b2b_khoang_thang.py   (tu thu muc Backend).
"""
import importlib.util
import io
import os
import re
import shutil
import sys
import tempfile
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


def ky(s, mod=te):
    r = mod.find(s, HN)
    return (r.get("key"), r.get("from"), r.get("to")) if r else None


def span(a, b):
    return ("month_span", a, b)


# Dau noi: ky hieu viet sat va co cach; chu luon co cach. "tu" o dau thu rieng.
NOI_KY_HIEU = ("-", "–", "—", "->", "→", "~", ",", "&")
NOI_CHU = ("đến", "den", "tới", "toi", "và", "va", "với", "so với")


# B65-8 (H34, chu SP 14/10): noi LIET KE hai thang KHONG lien ("T11 va T2", "T8/2025, T9/2026") = hai ky rieng,
# khong gop thanh khoang bao (truoc B65-8 ra 11..02, lay ca T12, T1 lang le). Tam thoi find() -> None (hoi lai),
# moi thang mot phan tu nhom "roi" (L4 moi lay rieng tung ky). Hai thang lien / cung thang van la mot khoang.
NOI_LIET = (",", "&", "và", "va", "với", "so với")


def mong_noi(noi, mong):
    if mong is None or noi.strip() not in NOI_LIET:
        return mong
    a, b = date.fromisoformat(mong[1]), date.fromisoformat(mong[2])
    return mong if (b.year - a.year) * 12 + b.month - a.month + 1 <= 2 else None


def check_noi(nhan, s, noi, mong):
    m2 = mong_noi(noi, mong)
    check("%s %r -> %s (%s)" % (nhan, s, m2, ky(s)), ky(s) == m2)
    if m2 is None and mong is not None:
        hs = te.hieu_thoi_gian(s, HN)
        roi = [x for x in hs if x.get("nhom") == "roi"]
        check("%s %r: 2 ky roi bao dung %s (%s)" % (nhan, s, mong, hs),
              len(roi) == 2 and min(x["from"] for x in roi) == mong[1] and max(x["to"] for x in roi) == mong[2])


def cac_noi():
    for n in NOI_KY_HIEU:
        yield n
        yield " %s " % n
    for n in NOI_CHU:
        yield " %s " % n


def viet(dang, m, y=None):
    if dang == "T":
        return "T%d" % m + ("/%d" % y if y else "")
    if dang == "thang":
        return "tháng %d" % m + ("/%d" % y if y else "")
    return "%02d/%d" % (m, y)                     # so tran: luon co nam


# (m1, y1, m2, y2, mong doi) — mong doi None = phai hoi lai
O_KHONG_NAM = (
    (8, None, 9, None, span("2026-08-01", "2026-09-30")),     # thuan
    (11, None, 12, None, span("2025-11-01", "2025-12-31")),   # thuan, chua toi -> nam truoc
    (8, None, 8, None, span("2026-08-01", "2026-08-31")),     # cung thang
    (12, None, 1, None, span("2025-12-01", "2026-01-31")),    # dao <= 6, vat nam
    (11, None, 2, None, span("2025-11-01", "2026-02-28")),    # dao <= 6, vat nam
    (9, None, 7, None, None),                                 # dao > 6 -> hoi lai
    (8, None, 3, None, None),
)
O_CO_NAM = (
    (8, 2025, 9, 2026, span("2025-08-01", "2026-09-30")),     # ca hai nam, thuan
    (9, 2026, 7, 2026, span("2026-07-01", "2026-09-30")),     # ca hai nam, viet nguoc
    (11, 2025, 2, 2026, span("2025-11-01", "2026-02-28")),    # ca hai nam, vat nam
    (2, 2027, 11, 2026, span("2026-11-01", "2027-02-28")),    # ca hai nam, nguoc + vat nam
    (8, 2026, 8, 2026, span("2026-08-01", "2026-08-31")),     # ca hai nam, cung thang
    (8, 2025, 9, None, span("2025-08-01", "2025-09-30")),     # nam o dau, thuan
    (11, 2025, 2, None, span("2025-11-01", "2026-02-28")),    # nam o dau, vat nam <= 6
    (8, 2026, 6, None, None),                                 # nam o dau, dao > 6 -> hoi lai
    (8, 2025, 8, None, None),                                 # nam o dau, cung thang: 1 hay 13?
    (8, None, 9, 2025, span("2025-08-01", "2025-09-30")),     # nam o cuoi, thuan
    (11, None, 2, 2026, span("2025-11-01", "2026-02-28")),    # nam o cuoi, vat nam <= 6
    (9, None, 7, 2026, None),                                 # nam o cuoi, dao > 6 -> hoi lai
)


def phan_ma_tran():
    for dang in ("T", "thang"):
        for m1, y1, m2, y2, mong in O_KHONG_NAM + O_CO_NAM:
            for noi in cac_noi():
                s = viet(dang, m1, y1) + noi + viet(dang, m2, y2)
                check_noi("MT", s, noi, mong)
            # co "tu" o dau + chu "den" (cach noi day du nhat)
            s = "từ " + viet(dang, m1, y1) + " đến " + viet(dang, m2, y2)
            check("MT tu %r -> %s (%s)" % (s, mong, ky(s)), ky(s) == mong)
            s = "Sản Lượng " + (viet(dang, m1, y1) + " ĐẾN " + viet(dang, m2, y2)).upper().replace("THÁNG", "Tháng")
            check("MT hoa %r -> %s (%s)" % (s, mong, ky(s)), ky(s) == mong)
    # so tran: chi khi ca hai dau co nam
    for m1, y1, m2, y2, mong in O_CO_NAM:
        if not (y1 and y2):
            continue
        for noi in cac_noi():
            s = viet("so", m1, y1) + noi + viet("so", m2, y2)
            check_noi("MS", s, noi, mong)
    for s in ("08/2026 đến 09", "08 đến 09/2026", "từ 08/2026 - 09"):
        check("MS thieu nam %r -> khong doan (%s)" % (s, ky(s)), ky(s) is None)


# Cach gan nam vao thang (coder2): truoc chi kiem "/", nen nhanh viet tat thieu "nam"/"-"
# ma khong ai thay. Moi cach o day phai doc nhu nhau o MOI dau, MOI nhanh (T / thang).
GAN_NAM = ("/", "-", " / ", " - ", " năm ", "năm", " nam ", "\xa0năm\xa0", "​-​", "​/​")


def viet_nam(dang, m, y, gan):
    s = ("T%d" if dang == "T" else "tháng %d") % m
    return s + ("%s%d" % (gan, y) if y else "")


def phan_nam_dong_bo():
    for dang in ("T", "thang"):
        for gan in GAN_NAM:
            for m1, y1, m2, y2, mong in O_CO_NAM:
                for noi in cac_noi():
                    s = viet_nam(dang, m1, y1, gan) + noi + viet_nam(dang, m2, y2, gan)
                    check_noi("ND", s, noi, mong)
                s = "từ " + viet_nam(dang, m1, y1, gan) + " đến " + viet_nam(dang, m2, y2, gan)
                check("ND tu %r -> %s (%s)" % (s, mong, ky(s)), ky(s) == mong)
    # 5 ca tester1 tim ra (nhanh viet tat roi ve month_year don)
    for s, mong in (
        ("T12 năm 2026 đến T1", span("2026-12-01", "2027-01-31")),
        ("T12-2026 đến T1", span("2026-12-01", "2027-01-31")),
        ("T8 năm 2025 đến T9", span("2025-08-01", "2025-09-30")),
        ("T11 năm 2025 đến T2", span("2025-11-01", "2026-02-28")),
        ("T9 năm 2026 và T7", None),                   # dao > 6, T7 phai suy nam -> hoi lai
        ("T12 đến T1-2027", span("2026-12-01", "2027-01-31")),
        ("T12 năm 2026 đến T1 năm 2027", span("2026-12-01", "2027-01-31")),
        ("T12năm2026 đến T1", span("2026-12-01", "2027-01-31")),
        ("T12 NĂM 2026 ĐẾN T1", span("2026-12-01", "2027-01-31")),
        ("Tháng 12 Năm 2026 Đến Tháng 1", span("2026-12-01", "2027-01-31")),
        ("t12 nam 2026 den t1 nam 2027", span("2026-12-01", "2027-01-31")),
    ):
        check("ND5 %r -> %s (%s)" % (s, mong, ky(s)), ky(s) == mong)
    # ReDoS tren chot chan khoang truot va macro nam
    import time
    for s in ("T8 năm 2025 " * 300, "tháng 13 đến " * 250, "T12 năm nay đến " * 200,
              "T8​-​" * 600 + "x"):
        t0 = time.process_time()
        te.find(s, HN)
        dt = time.process_time() - t0
        check("ND ReDoS %d ky tu xong < 1 s (%.3f s)" % (len(s), dt), dt < 1.0)


def phan_khoang_truot():
    # Cau DANG khoang ma month_span khong doc duoc: khong duoc tra MOT thang (sai ky im
    # lang) -> None de hoi lai.
    for s in ("T12 năm nay đến T1", "tháng 12 năm ngoái đến tháng 2", "tháng 13 đến tháng 9",
              "T8 đến T13", "tháng 12 năm 2026 đến T1", "T12 đến tháng 1", "từ T8 năm nay -> T9",
              "tháng 8 năm nay và 09/2026", "T8 năm ngoái so với T8 năm nay", "T0 đến T9"):
        check("KT1 %r khoang khong doc duoc -> None (%s)" % (s, ky(s)), ky(s) is None)
    # Ca am: khong phai khoang thang -> giu nhu cu
    for s, mong in (
        ("T8-100", ("month", "2026-08-01", "2026-08-31")),             # ma model
        ("sản lượng tháng 8 line 2 đến 6", ("month", "2026-08-01", "2026-08-31")),
        ("T8 top 3 - 5", ("month", "2026-08-01", "2026-08-31")),
        ("line 2 đến 6", None),
        ("top 3 - 5", None),
        ("tháng 8 - 2026", ("month_year", "2026-08-01", "2026-08-31")),
        ("T8 năm 2025", ("month_year", "2025-08-01", "2025-08-31")),
        ("tháng 8 năm ngoái", ("month_last_year", "2025-08-01", "2025-08-31")),
        ("sản lượng T8, line 3", ("month", "2026-08-01", "2026-08-31")),
    ):
        check("KT1 am %r -> %s (%s)" % (s, mong, ky(s)), ky(s) == mong)


def phan_nam_cuoi():
    for s, mong in (
        ("tháng 8 đến tháng 9 năm 2025", span("2025-08-01", "2025-09-30")),
        ("T8-T9 năm 2025", span("2025-08-01", "2025-09-30")),
        ("từ tháng 11 đến tháng 2 năm 2026", span("2025-11-01", "2026-02-28")),
        ("T12 và T1 năm 2026", span("2025-12-01", "2026-01-31")),
        ("tháng 9 đến tháng 7 năm 2026", None),
        ("T9-T7 năm 2026", None),
        ("T11-T12 năm nay", span("2026-11-01", "2026-12-31")),   # nam nay: khong lui nam
        ("tháng 8 đến tháng 9 năm ngoái", span("2025-08-01", "2025-09-30")),
        ("T8->T9 năm trước", span("2025-08-01", "2025-09-30")),
        ("từ tháng 3 đến tháng 9 năm 2025", span("2025-03-01", "2025-09-30")),
        ("so sánh sản lượng tháng 7 và tháng 8/2026 theo line", span("2026-07-01", "2026-08-31")),
        ("T8, T9 và T10", span("2026-08-01", "2026-10-31")),
        ("T8 -> T9 -> T10", span("2026-08-01", "2026-10-31")),
        ("tháng 8 tháng 9", span("2026-08-01", "2026-09-30")),
    ):
        check("NC %r -> %s (%s)" % (s, mong, ky(s)), ky(s) == mong)


def phan_nam_nay():
    for s, mong in (
        ("T1 năm nay", ("month_year", "2026-01-01", "2026-01-31")),
        ("sản lượng tháng 1 năm nay", ("month_year", "2026-01-01", "2026-01-31")),
        ("tháng 12 năm nay", ("month_year", "2026-12-01", "2026-12-31")),
        ("T5 năm nay", ("month_year", "2026-05-01", "2026-05-31")),
        ("August this year", ("month_year", "2026-08-01", "2026-08-31")),
        ("올해 8월", ("month_year", "2026-08-01", "2026-08-31")),
        ("sản lượng năm nay", ("this_year", "2026-01-01", "2026-12-31")),
        ("tháng 8 năm ngoái", ("month_last_year", "2025-08-01", "2025-08-31")),
        ("tháng 11", ("month", "2025-11-01", "2025-11-30")),     # khong "nam nay" van lui nam
    ):
        check("NN %r -> %s (%s)" % (s, mong, ky(s)), ky(s) == mong)


def phan_en_ko():
    for s, mong in (
        ("from August to September", span("2026-08-01", "2026-09-30")),
        ("August through September 2025", span("2025-08-01", "2025-09-30")),
        ("August–September", span("2026-08-01", "2026-09-30")),
        ("August 2025 to September 2026", span("2025-08-01", "2026-09-30")),
        ("between November and February", span("2025-11-01", "2026-02-28")),
        ("from September to July", None),
        ("3월부터 5월까지", span("2026-03-01", "2026-05-31")),
        ("8월~9월", span("2026-08-01", "2026-09-30")),
        ("9월~7월", None),
        ("2025년 11월 ~ 2026년 2월", span("2025-11-01", "2026-02-28")),
    ):
        check("EK %r -> %s (%s)" % (s, mong, ky(s)), ky(s) == mong)


def phan_khong_phai_khoang():
    # Khong duoc thanh khoang thang
    for s in ("T2-T6", "T2->T6", "T3 — T5", "từ T2 đến T6", "T9-T7", "T8 T3"):
        check("KP %r mo ho -> None (%s)" % (s, ky(s)), ky(s) is None)
    for s in ("LT8->LT9", "LT8-LT9"):
        check("KP ma line %r khong la thang (%s)" % (s, ky(s)), not ky(s) or ky(s)[0] != "month_span")
    check("KP 'tháng 8-2026' la thang 8/2026", ky("tháng 8-2026") == ("month_year", "2026-08-01", "2026-08-31"))
    check("KP 'tháng 8 - 2026' la thang 8/2026", ky("tháng 8 - 2026") == ("month_year", "2026-08-01", "2026-08-31"))
    check("KP 'T8 T9 tuần này' khong la khoang thang", (ky("T8 T9 tuần này") or ("",))[0] != "month_span")
    check("KP 'từ tháng 3 đến nay'", ky("từ tháng 3 đến nay") == ("since_month", "2026-03-01", "2026-10-06"))
    check("KP 'từ 11/08 đến 15/08' van la khoang ngay",
          ky("sản lượng từ 11/08 đến 15/08") == ("date_range", "2026-08-11", "2026-08-15"))
    check("KP 'từ 15/08/2026 đến 20/08/2026' van la khoang ngay",
          ky("từ 15/08/2026 đến 20/08/2026") == ("date_range", "2026-08-15", "2026-08-20"))


def phan_ky_tu_la():
    # Viet bang ma escape (quy tac 8), khong dan ky tu that
    for s in ("T8\xa0-\xa0T9", "tháng\xa08\xa0đến\xa0tháng\xa09", "T8​-​T9",
              "T8﻿->﻿T9", "  T8 - T9  ", "T8\t->\tT9"):
        check("KT %r -> 08-09 (%s)" % (s, ky(s)), ky(s) == span("2026-08-01", "2026-09-30"))
    for s in ("", "   ", "\x00", "\ud800", None):
        check("KT rong/la %r -> None, khong vang" % (s,), te.find(s, HN) is None)
    # ReDoS: chuoi ~2000-3000 ky tu lap dau noi phai xong nhanh
    import time
    for s in ("T8 " * 700, "T8-" * 700 + "x", "tháng 8 đến " * 200, "08/2026 - " * 250,
              "T8" + " " * 3000 + "x", "->" * 1500):
        t0 = time.process_time()
        te.find(s, HN)
        dt = time.process_time() - t0
        check("KT ReDoS %d ky tu xong < 1 s (%.3f s)" % (len(s), dt), dt < 1.0)


# ---------------------------------------------------------------- dot bien tren ban chep
def _ban_chep(tmp, sua_py=None, sua_yaml=None):
    goc = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    py = open(os.path.join(goc, "app", "planner", "time_expressions.py"), encoding="utf-8").read()
    ym = open(os.path.join(goc, "app", "config", "time_expressions.yaml"), encoding="utf-8").read()
    n = 1
    if sua_py:
        # tham so thu 3 (neu co) = so cho phai sua: chot co the nam o nhieu lop
        py, n = re.subn(sua_py[0], sua_py[1], py, count=sua_py[2] if len(sua_py) > 2 else 1)
    if sua_yaml:
        ym, n = re.subn(sua_yaml[0], sua_yaml[1], ym, count=1)
    os.makedirs(os.path.join(tmp, "app", "planner"))
    os.makedirs(os.path.join(tmp, "app", "config"))
    with open(os.path.join(tmp, "app", "config", "time_expressions.yaml"), "w", encoding="utf-8") as f:
        f.write(ym)
    dst = os.path.join(tmp, "app", "planner", "time_expressions.py")
    with open(dst, "w", encoding="utf-8") as f:
        f.write(py)
    spec = importlib.util.spec_from_file_location("b53b2b_dot_bien_%d" % abs(hash(tmp)), dst)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, n


def phan_dot_bien():
    ca = (
        ("bo '->' khoi NOI_THANG", None, (r"(NOI_THANG: '[^'\n]*?)-\+>\|", r"\1"),
         "T8->T9", span("2026-08-01", "2026-09-30")),
        ("bo luat dao > 6 hoi lai", (r"\n[ \t]*if m1 > m2 and 12 - m1 \+ m2 \+ 1 > 6:\n[ \t]*return _HOI_LAI", ""),
         None, "từ tháng 9 đến tháng 7", None),
        ("bo sap xep (nam, thang)", (r"d1, d2 = sorted\(\(\(y1, m1\), \(y2, m2\)\)\)", "d1, d2 = (y1, m1), (y2, m2)"),
         None, "T9/2026-T7/2026", span("2026-07-01", "2026-09-30")),
        # "$" (MULTILINE qua (?m)): muc range cung co "y1 = _year4(g.get("y1")) or y2" phia tren
        ("nam cuoi gan ca hai dau", (r"(?m)y1 = _year4\(g.get\(\"y1\"\)\)$", "y1 = _year4(g.get(\"y1\")) or _year4(g.get(\"y\"))"),
         None, "từ tháng 11 đến tháng 2 năm 2026", span("2025-11-01", "2026-02-28")),
        ("NAM_DAU bo 'nam'", None, (r"(NAM_DAU: '[^'\n]*?)\|n\[aă\]m", r"\1"),
         "T12 năm 2026 đến T1", span("2026-12-01", "2027-01-31")),
        # B64-5 v3: find() goi hieu_thoi_gian truoc (hoi_lai -> None) nen chot nam o CA HAI ham;
        # bo mot cho thi cho kia van chan -> dot bien phai bo ca hai (2 cho).
        # B65-8: lop thu ba _gop_ky_rieng (chuoi ky le noi "den") cung chan cau nay -> dot bien bo ca ba cho
        # (thay bang "False": hop le ca trong "if ...:" lan cau lenh dung rieng)
        ("bo chot chan khoang truot", (r"e\[\"rule\"\] == \"month\" and _la_mot_dau_khoang\(guard, t, m\)"
                                       r"|_gop_ky_rieng\(t, lead, out, phu, bat_dau\)", "False", 3),
         None, "T12 năm nay đến T1", None),
    )
    for ten, sua_py, sua_yaml, s, mong in ca:
        tmp = tempfile.mkdtemp(prefix="b53b2b_")
        try:
            mod, n = _ban_chep(tmp, sua_py, sua_yaml)
            check("DB %s: tim thay cho sua" % ten, n == (sua_py[2] if sua_py and len(sua_py) > 2 else 1))
            check("DB %s: ban goc dung %r" % (ten, s), ky(s) == mong)
            check("DB %s: ban dot bien phai SAI %r (%s)" % (ten, s, ky(s, mod)), ky(s, mod) != mong)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


try:
    phan_ma_tran()
    phan_nam_dong_bo()
    phan_khoang_truot()
    phan_nam_cuoi()
    phan_nam_nay()
    phan_en_ko()
    phan_khong_phai_khoang()
    phan_ky_tu_la()
    phan_dot_bien()
except Exception as e:  # loi bat ngo van phai in dong ket qua cho run_all
    print("SAI  loi bat ngo:", repr(e))
    fails += 1
    total += 1

print("%d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi" if fails == 0 else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
