# -*- coding: utf-8 -*-
"""B74 tester S1T: (1) khung gio khong ngay khi khung hom nay CHUA toi -> hoi_ngay (khong thieu_khung), da qua/dang dien
ra -> hom nay, co ngay -> theo ngay; dem_serial khong co bo doc gio rieng; test b66_noi_b khong doc gio that;
(2) "loi loai nao" chi sau bang loi. Ghim gio_vn.bay_gio nhieu moc. 0 Groq, 0 MES, 0 file.
Chay: python tests/test_b74_tester.py (tu Backend)."""
import copy
import os
import re
import sys
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
os.environ.setdefault("BACKEND", "groq")

from app.adapters import dem_serial_service as D  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import tool_selector as TS  # noqa: E402

VN = timezone(timedelta(hours=7))
fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:200])


GOC = gio_vn.bay_gio
HNAY = "2026-10-20"


def ghim(h, m):
    t = datetime(2026, 10, 20, h, m, tzinfo=VN)
    gio_vn.bay_gio = lambda now=None: t if now is None else GOC(now)


def doc(c, args=None):
    # E300 (V2): a resolved window arrives through args, as in production;
    # the text is no longer re-parsed for it. Cases whose expectation is an
    # ask-back about the day keep args=None (the not-yet-arrived check reads
    # the text, unchanged). Expected outputs are unchanged.
    try:
        ng, a, b = D.doc_khung_gio(c, args)
        return ("OK", ng.isoformat(), a, b)
    except D.HoiLai as e:
        return ("HOI", e.ly_do, e)


try:
    # 1. khung KHONG ngay: vi / en / "7pm" theo moc gio (gio dau 19:04 / 19:00)
    CAU = (("đếm serial máy A 19:04–20:04", "19:04", "20:04"), ("serial 19h04 đến 20h04", "19:04", "20:04"),
           ("air leak serials from 19:04 to 20:04", "19:04", "20:04"), ("air leak serials between 19:04 and 20:04", "19:04", "20:04"),
           ("air leak serials between 7pm and 8pm", "19:00", "20:00"), ("air leak serials 7pm–8pm", "19:00", "20:00"))
    for h, m in ((0, 30), (1, 0), (5, 59), (6, 0), (12, 0), (19, 3), (19, 4), (19, 30), (20, 4), (20, 5), (23, 59)):
        ghim(h, m)
        hh = "%02d:%02d" % (h, m)
        for c, dau, den in CAU:
            r = doc(c) if dau > hh else doc(c, {"gio_tu": dau, "gio_den": den})
            if dau > hh:          # gio dau hom nay chua toi -> hoi NGAY, khong thieu_khung
                check("1 %s %r -> hoi_ngay" % (hh, c), r[0] == "HOI" and r[1] == "hoi_ngay", r[:2])
            else:                 # da toi / da qua / dang dien ra -> hom nay, dung khung
                check("1 %s %r -> hom nay" % (hh, c), r[0] == "OK" and r[1] == HNAY and r[2] == dau, r[:3])
    # 2. co ngay -> khong bi hoi_ngay (ngay khac); ngay hom nay chua toi -> hoi_ngay
    ghim(0, 30)
    for c, ng in (("serial 19:04–20:04 ngày 15/10", "2026-10-15"), ("serial 19:04–20:04 hôm qua", "2026-10-19"),
                  ("serial 19:04-20:04 yesterday", "2026-10-19"), ("serial 19:04–20:04 ngày 31/12", None)):
        r = doc(c, {"gio_tu": "19:04", "gio_den": "20:04", "ngay": ng or "2026-12-31"})
        check("2 0:30 %r" % c, (r[0] == "OK" and r[1] == ng) if ng else (r[0] == "HOI" and r[1] != "hoi_ngay" or r[0] == "OK"), r[:3])
    for c in ("serial 19:04–20:04 hôm nay", "serial 19:04–20:04 ngày 20/10"):
        r = doc(c)
        check("2 0:30 %r hom nay chua toi -> hoi_ngay" % c, r[0] == "HOI" and r[1] == "hoi_ngay", r[:2])
    # 2b. ranh gioi nam: 01/01, khung hom nay chua toi o 00:05
    t = datetime(2027, 1, 1, 0, 5, tzinfo=VN)
    gio_vn.bay_gio = lambda now=None: t if now is None else GOC(now)
    r = doc("serial 19:04–20:04 hôm qua", {"gio_tu": "19:04", "gio_den": "20:04", "ngay": "2026-12-31"})
    check("2b 01/01 00:05 'hom qua' -> 31/12/2026", r[0] == "OK" and r[1] == "2026-12-31", r[:3])
    r = doc("serial 19:04–20:04")
    check("2b 01/01 00:05 khong ngay -> hoi_ngay", r[0] == "HOI" and r[1] == "hoi_ngay", r[:2])
    # 3. qua nua dem / dao / ngay mai / rong -> khong thanh hoi_ngay gia, khong ra so
    ghim(0, 30)
    for c in ("serial 22:00–02:00", "serial 22h-2h", "serial 19:04–20:04 ngày mai", "", "serial hôm nay", "20:04–19:04 serial"):
        r = doc(c)
        check("3 %r khong ra khung hom nay hop le (%s)" % (c, r[:2]), r[0] == "HOI" and r[1] != "ngay_hong"
              and (r[1] != "hoi_ngay" or "19" in c or "20" in c), r[:2])
    for c in ("", "serial hôm nay", "dem serial", None):
        check("3b %r -> thieu_khung (khong hoi_ngay)" % (c,), doc(c)[:2] == ("HOI", "thieu_khung"), doc(c)[:2])
    # 4. thong bao: vi/en/ko, khong so serial, co khung + goi y ngay
    ghim(0, 30)
    e = doc("air leak serials from 19:04 to 20:04")[2]
    for ngon, s, kw in (("vi", e.vi if hasattr(e, "vi") else None, "ngày nào"),
                        ("en", e.en if hasattr(e, "en") else None, "Which day"),
                        ("ko", e.ko if hasattr(e, "ko") else None, "날짜")):
        if s is None:
            ks = [v for v in vars(e).values() if isinstance(v, str)]
            s = next((v for v in ks if kw in v), "")
        check("4 %s co %r va khung" % (ngon, kw), kw in s and "19:04" in s and "20:04" in s, s)
        check("4 %s khong co so serial/**N**" % ngon, not re.search(r"\*\*\d+\*\*|\d+\s*serial", s), s)
        check("4 %s khong noi 'thieu khung'" % ngon, "Cho mình khung" not in s and "Please give the time window" not in s, s)
    # 5. dem_serial khong co bo doc gio rieng: nguon chi dung key chua_toi, khong re gio
    src = open(os.path.join(HERE, "..", "app", "adapters", "dem_serial_service.py"), encoding="utf-8").read()
    seg = src[src.index("def _hoi_ngay_khung_chua_toi"):src.index("def _hoi_khung")]
    check("5 _hoi_ngay_khung_chua_toi khong re.", "re." not in seg and "strptime" not in seg and "\\d" not in seg, seg[:80])
    # 6. test b66_noi_b/_tester khong doc gio that (chi time.time dung do thoi gian)
    for f in ("test_b66_noi.py", "test_b66_noi_b.py", "test_b66_noi_b_tester.py"):
        s = open(os.path.join(HERE, f), encoding="utf-8").read()
        check("6 %s khong datetime.now/date.today" % f, "datetime.now" not in s and "date.today" not in s)
finally:
    gio_vn.bay_gio = GOC

# 7. (2) "loi loai nao": chi sau bang loi
CTXL = {"last_entity": "defect", "last_group_by": ["line"], "factory_code": "TMS",
        "last_time_from": "2026-10-19", "last_time_to": "2026-10-19"}


def gb_sau(q, ctx):
    plan = {"kind": "data", "tool": "loi", "entity": "defect",
            "args": {"factory": "TMS", "group_by": ["line"], "from": "2026-10-19", "to": "2026-10-19"}}
    plan = TS.reconcile_with_text(plan, q, copy.deepcopy(ctx))
    return (plan.get("args") or {}).get("group_by") or []


for q in ("lỗi loại nào", "Lỗi thuộc loại nào?", "LỖI LOẠI NÀO", "thế lỗi thuộc loại nào vậy", "loi loai nao", "loi thuoc loai nao"):
    check("7 sau bang loi %r -> symptom" % q, "symptom" in gb_sau(q, CTXL), gb_sau(q, CTXL))
    check("7 dau phien %r -> khong symptom" % q, "symptom" not in gb_sau(q, {}), gb_sau(q, {}))
    for ent in ("production", "output", "scan", None):
        check("7 sau bang %s %r -> khong symptom" % (ent, q), "symptom" not in gb_sau(q, dict(CTXL, last_entity=ent)),
              gb_sau(q, dict(CTXL, last_entity=ent)))
for q, ky in (("lỗi loại nàoxyz", False), ("lỗi loại", False), ("tỷ lệ lỗi theo loại máy nào", False),
              ("lỗi thuộc loạt nào", False), ("lỗi\tloại\nnào", True), ("máy lỗi loại nào", True), ("", False)):
    check("7b regex %r -> %s" % (q, ky), bool(TS._SYMPTOM_ASK_NOI.search(q)) is ky)
# ReDoS nhe
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time  # noqa: E402
t0 = time.process_time()
TS._SYMPTOM_ASK_NOI.search("lỗi " + " " * 50000 + "x")
TS._SYMPTOM_ASK_NOI.search("lỗi thuộc " + "loại " * 20000)
check("7c ReDoS < 2s", time.process_time() - t0 < 2.0, time.process_time() - t0)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
