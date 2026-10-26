# -*- coding: utf-8 -*-
"""MUSE-C16 tester S1 (0 MES/DB/Groq): khung_vat_ngay.doc_khung_vat_ngay theo LOP dau vao."""
import io, itertools, os, sys, time
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.path.insert(0, HERE)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.dw import gio_vn
from app.planner import time_expressions as te
from app.planner.khung_vat_ngay import doc_khung_vat_ngay as D

VN = gio_vn.VN
fails = n = 0


def chk(name, cond, got=None):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI", name, "->", repr(got)[:220])


def at(t, h=12):
    return datetime(t.year, t.month, t.day, h, tzinfo=VN)


def moc(r, f, gt, to, gd):
    return (isinstance(r, dict) and r.get("loai") == "moc" and r["from"] == f and r["to"] == to
            and r["gio_tu"] == gt and r["gio_den"] == gd and r["tu"].tzinfo is not None
            and r["tu"].utcoffset() == timedelta(hours=7))


def run(c, t, b=None):
    try:
        return D(c, t, b if b is not None else at(t))
    except Exception as ex:  # khong duoc van
        return ex


# 1. luoi hop le: today x (gio tu, gio den) x 3 ngon ngu -> dung hai ngay (gom 31/12-01/01, 28-29/02, cuoi thang)
TODAYS = [date(2026, 10, 20), date(2027, 1, 1), date(2026, 3, 1), date(2028, 3, 1)]
GIO = [(22, 6), (23, 7), (18, 2)]
for t in TODAYS:
    y = t - timedelta(days=1)
    for a, b in GIO:
        cs = [
            ("từ %dh hôm qua đến %dh sáng nay" % (a, b), "%02d:00" % a, "%02d:00" % b),
            ("từ %d giờ hôm qua đến %d giờ hôm nay" % (a, b), "%02d:00" % a, "%02d:00" % b),
            ("tu %dh hom qua den %dh hom nay" % (a, b), "%02d:00" % a, "%02d:00" % b),
            ("từ %02d:%02d hôm qua tới %02d:%02d hôm nay" % (a, 15, b, 45), "%02d:15" % a, "%02d:45" % b),
            ("%02d:00 yesterday to %02d:00 today" % (a, b), "%02d:00" % a, "%02d:00" % b),
            ("từ %dh hôm qua đến %dh hôm nay, nhà máy TMS" % (a, b), "%02d:00" % a, "%02d:00" % b),
            ("sản lượng từ %dh hôm qua đến %dh hôm nay" % (a, b), "%02d:00" % a, "%02d:00" % b),
            ("어제 %d시부터 오늘 %d시까지" % (a, b), "%02d:00" % a, "%02d:00" % b),
            ("어제 %d시~오늘 %d시" % (a, b), "%02d:00" % a, "%02d:00" % b),
            ("from %02d:00 on %02d/%02d to %02d:00 on %02d/%02d" % (a, y.day, y.month, b, t.day, t.month),
             "%02d:00" % a, "%02d:00" % b),
        ]
        for c, gt, gd in cs:
            r = run(c, t)
            chk("luoi %s %s" % (t, c), moc(r, y.isoformat(), gt, t.isoformat(), gd), r)

# 2. Han: buoi chieu/toi (12h-style) khong duoc sai 12 gio
for c, gt in [("어제 저녁 10시부터 오늘 아침 6시까지", "22:00"), ("어제 저녁 7시부터 오늘 6시까지", "19:00"),
              ("어제 저녁 11시부터 오늘 아침 7시까지", "23:00"), ("어제 오후 7시부터 오늘 새벽 2시까지", "19:00")]:
    r = run(c, date(2026, 10, 20))
    chk("han buoi toi " + c, isinstance(r, dict) and (r["loai"] == "hoi_lai" or r.get("gio_tu") == gt), r)

# 3. gio bien 24h / 24:00 / 0h: khong van; neu doc thi dung
for c in ["từ 22h hôm qua đến 24h hôm nay", "từ 24h hôm qua đến 6h hôm nay", "từ 22:00 hôm qua đến 24:00 hôm nay",
          "từ 22h hôm qua đến 24:00 hôm nay", "24:00 yesterday to 06:00 today", "어제 24시부터 오늘 6시까지",
          "từ 22h hôm qua đến 25h hôm nay", "từ 22h hôm qua đến 99:99 hôm nay", "từ 22h hôm qua đến -6h hôm nay",
          "từ 22h hôm qua đến 6h hôm nay 0h", "từ 0h hôm qua đến 0h hôm nay", "từ 0h hôm qua đến 24h hôm nay"]:
    r = run(c, date(2026, 10, 20))
    chk("khong van " + c, not isinstance(r, Exception), r)

# 4. hoi_lai / None theo lop
HL = ["22h-6h", "model 22H-6H", "từ 22h đến 6h", "từ 22h hôm qua đến 6h", "từ 22h đến 6h hôm qua",
      "from 22:00 to 06:00", "22:00 yesterday to 06:00", "어제 22시부터 6시까지", "từ 22h hôm qua đến 6h hôm nay, 1h-2h hôm qua",
      "từ 22h hôm kia đến 6h hôm nay", "từ 22h hôm qua đến 6h hôm kia", "từ 6h hôm nay đến 22h hôm qua",
      "từ 8h hôm qua đến 10h hôm nay", "từ 22h sáng hôm qua đến 6h hôm nay"]
for c in HL:
    r = run(c, date(2026, 10, 20))
    chk("hoi_lai/None khong moc " + c, not isinstance(r, Exception) and (r is None or r["loai"] == "hoi_lai"), r)
for c in ["22h-6h", "từ 22h hôm qua đến 6h", "từ 22h đến 6h hôm qua"]:
    r = run(c, date(2026, 10, 20))
    chk("thieu_ngay " + c, isinstance(r, dict) and r.get("ly_do") == "thieu_ngay", r)
for c in ["", "   ", "\n\t", "sản lượng line CA01 hôm qua", "sản lượng 7h-9h hôm qua", "từ 7h hôm nay đến 9h hôm nay",
          "từ 7h hôm qua đến 9h hôm qua", "7h-9h yesterday", "어제 7시~9시", "từ 22h hôm qua", "đến 6h hôm nay",
          "hôm qua hôm nay", "22h", "1h-2h", "hôm nay đến hôm qua", "from yesterday to today"]:
    r = run(c, date(2026, 10, 20))
    chk("None " + repr(c), r is None, r)
for v in [None, 123, 1.5, b"22h hom qua den 6h hom nay", [], {}, True, object()]:
    r = run(v, date(2026, 10, 20))
    chk("kieu la " + repr(v), r is None, r)

# 5. bay_gio
t = date(2026, 10, 20)
c = "từ 22h hôm qua đến 6h sáng nay"
r = D(c, t, datetime(2026, 10, 20, 3, tzinfo=VN))
chk("den_chua_toi True", isinstance(r, dict) and r["loai"] == "moc" and r["den_chua_toi"] is True, r)
r = D(c, t, datetime(2026, 10, 20, 6, 0, tzinfo=VN))
chk("den_chua_toi False khi bang", isinstance(r, dict) and r["den_chua_toi"] is False, r)
r = D(c, t, datetime(2026, 10, 19, 21, tzinfo=VN))
chk("gio_chua_toi", isinstance(r, dict) and r.get("ly_do") == "gio_chua_toi", r)
r = D(c, t, datetime(2026, 10, 19, 22, tzinfo=VN))
chk("tu == bay_gio duoc doc", isinstance(r, dict) and r["loai"] == "moc", r)
from datetime import timezone
r = D(c, t, datetime(2026, 10, 20, 3, tzinfo=VN).astimezone(timezone.utc))
chk("bay_gio UTC doi ve VN", isinstance(r, dict) and r["loai"] == "moc" and r["den_chua_toi"] is True, r)
r = D(c, t, datetime(2026, 10, 20, 3))
chk("bay_gio naive = VN", isinstance(r, dict) and r["loai"] == "moc" and r["den_chua_toi"] is True, r)
r = D(c, t)
chk("khong bay_gio khong van", not isinstance(r, Exception))

# 6. trong ngay: khong bao gio moc (corpus B65-8f + luoi)
try:
    import b65_8f_corpus
    qs = [q[0] if isinstance(q, (tuple, list)) else q for q in b65_8f_corpus.corpus()]
except Exception as ex:
    qs = []
    chk("nap corpus", False, ex)
GIOS = ["7h-9h", "7-9h", "07:00-09:00", "1h-3h", "10h-11h", "7h đến 9h", "7am-9am", "7시~9시", "오전 7시~9시", "13h-15h"]
NG = ["hôm qua", "hôm nay", "yesterday", "today", "어제", "오늘", "ngày 15/10", "tuần trước", ""]
for g, ng in itertools.product(GIOS, NG):
    qs += ["%s %s" % (g, ng), "%s %s" % (ng, g), "sản lượng %s %s" % (g, ng)]
t0 = date(2026, 10, 20)
bad = 0
qs = qs[::max(1, len(qs) // 300)]  # moi goi ~0,1 s (khong cache yaml) -> lay mau deu
for q in qs:
    r = run(q, t0)
    if isinstance(r, Exception) or (isinstance(r, dict) and r["loai"] == "moc"):
        bad += 1
        if bad <= 8:
            print("SAI trong ngay thanh moc/van", repr(q), "->", repr(r)[:150])
chk("trong ngay %d cau khong moc/khong van" % len(qs), bad == 0, bad)

# 7. hieu_thoi_gian khong bi doi boi yaml moi (cac cau trong ngay giong nhau 2 lan goi, khong co key la)
for q in ["7h-9h hôm qua", "sản lượng sáng nay", "tối qua", "from 7:00 to 9:00 yesterday", "어제 22시"]:
    a, b = te.hieu_thoi_gian(q, t0), te.hieu_thoi_gian(q, t0)
    chk("hieu_thoi_gian on dinh " + q, a == b)

# 7b. hieu nang moi lan goi (khong cache yaml -> ~0,1 s/cau; muc tieu < 0,03 s)
D('x', t0)
t1 = time.process_time()
for _ in range(5):
    D('sản lượng hôm qua', t0)
chk('moi goi < 30 ms', (time.process_time() - t1) / 5 < 0.03, (time.process_time() - t1) / 5)

# 8. ReDoS / >1000 ky tu
for s in ["22h " * 25000, "từ 22h hôm qua đến " * 5000, "a" * 100000, "22h-" * 25000, "​" * 100000,
          "từ 22h hôm qua đến 6h hôm nay" + " " * 1000, "x" * 970 + "từ 22h hôm qua đến 6h hôm nay"]:
    t1 = time.process_time()
    r = run(s, t0)
    chk("redos %s" % s[:12].strip(), not isinstance(r, Exception) and time.process_time() - t1 < 0.5, (r, time.process_time() - t1))
chk("dai >1000 -> None", D("từ 22h hôm qua đến 6h hôm nay" + "x" * 1000, t0) is None)
for lo in range(5):  # sat nguong 1000
    s = "từ 22h hôm qua đến 6h hôm nay" + " " * (970 + lo * 10)
    r = run(s, t0)
    chk("sat nguong %d" % len(s), not isinstance(r, Exception) and (len(s) > 1000) == (r is None), r)

# 9. cau co 2 khung giua hai cum ngay, tu noi lan, rac
for c in ["từ 22h hôm qua đến 6h hôm nay và từ 22h hôm kia đến 6h hôm qua", "từ 22h hôm qua và 6h hôm nay",
          "22h hôm qua 6h hôm nay", "từ 22h hôm qua đến 6h hôm nay đến 8h hôm nay", "TỪ 22H HÔM QUA ĐẾN 6H SÁNG NAY",
          "từ 22h hôm qua​đến 6h hôm nay", "từ 22h hôm qua đến 6h hôm nay", "từ 22h hôm qua đến 6h hôm nay.",
          "từ ２２h hôm qua đến 6h hôm nay", "từ ٢٢h hôm qua đến 6h hôm nay", "từ 22h hôm qua đến 6h hôm nay\x00"]:
    r = run(c, t0)
    chk("rac khong van " + repr(c), not isinstance(r, Exception) and (r is None or r["loai"] in ("moc", "hoi_lai")), r)

print(("HONG — %d loi / %d ca" if fails else "DAT — %d loi / %d ca") % (fails, n))
sys.exit(1 if fails else 0)
