# -*- coding: utf-8 -*-
"""B64-5 tester — ca doc lap, mong doi TINH TAY tu lich (khong chep dau ra ham).
Khong goi Groq / MES. Chay: python tests/test_b64_5_tester.py (tu thu muc Backend).

Lich: 2020 (01/01 thu 4) co 53 tuan; 2025 (thu 4) 52 tuan; 2026 (thu 5) 53 tuan; 2027 (thu 6) 52 tuan.
  2020-W53 = 28/12/2020-03/01/2021 ; 2026-W01 = 29/12/2025-04/01/2026 ;
  2027-W01 = 04/01/2027 -> 2027-W52 = 27/12/2027-02/01/2028 ; 2027-W53 khong ton tai.
"""
import io
import os
import sys
from datetime import date

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import time_expressions as te  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def ft(q, d):
    r = te.find(q, d)
    return (r["from"], r["to"]) if r else None


def loai(q, d):
    return [x["loai"] for x in te.hieu_thoi_gian(q, d)]


D = date(2026, 10, 12)
# 1. tuan ISO vat nam
for q, want in (
    ("lỗi tuần 53 năm 2020", ("2020-12-28", "2021-01-03")),
    ("2020-W53", ("2020-12-28", "2021-01-03")),
    ("lỗi tuần 1 năm 2026", ("2025-12-29", "2026-01-04")),
    ("2026-W01", ("2025-12-29", "2026-01-04")),
    ("2026-W53", ("2026-12-28", "2027-01-03")),
    ("lỗi tuần 52 năm 2027", ("2027-12-27", "2028-01-02")),
    ("2027-W52", ("2027-12-27", "2028-01-02")),
    ("lỗi tuần 1 đến tuần 6 năm 2026", ("2025-12-29", "2026-02-08")),
    ("tuần 52 năm 2025", ("2025-12-22", "2025-12-28")),
):
    check("ISO %s" % q, ft(q, D) == want, ft(q, D))
for q in ("lỗi tuần 53 năm 2027", "2027-W53", "tuần 53 năm 2025", "tuần 53 năm 2021", "2025-W53"):
    check("W53 khong ton tai -> hoi lai %s" % q, ft(q, D) is None and "hoi_lai" in loai(q, D),
          (ft(q, D), loai(q, D)))

# 2. ky hien tai / ngoai / vua roi voi nhieu 'today'
CAC_NGAY = {
    date(2026, 10, 11): {"tuần này": ("2026-10-05", "2026-10-11"), "tuần ngoái": ("2026-09-28", "2026-10-04"),
                          "tháng hiện tại": ("2026-10-01", "2026-10-31"), "tháng vừa rồi": ("2026-09-01", "2026-09-30"),
                          "quý hiện tại": ("2026-10-01", "2026-12-31"), "quý vừa rồi": ("2026-07-01", "2026-09-30"),
                          "năm ngoái": ("2025-01-01", "2025-12-31")},
    date(2026, 10, 12): {"tuần hiện tại": ("2026-10-12", "2026-10-18"), "tuần vừa rồi": ("2026-10-05", "2026-10-11"),
                          "tuần vừa qua": ("2026-10-05", "2026-10-11"), "current week": ("2026-10-12", "2026-10-18")},
    date(2026, 12, 31): {"tuần hiện tại": ("2026-12-28", "2027-01-03"), "tháng hiện tại": ("2026-12-01", "2026-12-31"),
                          "quý ngoái": ("2026-07-01", "2026-09-30"), "năm hiện tại": ("2026-01-01", "2026-12-31"),
                          "tuần ngoái": ("2026-12-21", "2026-12-27")},
    date(2027, 1, 1): {"tuần hiện tại": ("2026-12-28", "2027-01-03"), "tuần ngoái": ("2026-12-21", "2026-12-27"),
                        "tháng ngoái": ("2026-12-01", "2026-12-31"), "quý ngoái": ("2026-10-01", "2026-12-31"),
                        "năm vừa rồi": ("2026-01-01", "2026-12-31"), "năm hiện tại": ("2027-01-01", "2027-12-31")},
    date(2028, 2, 29): {"tháng hiện tại": ("2028-02-01", "2028-02-29"), "tháng ngoái": ("2028-01-01", "2028-01-31"),
                         "tuần hiện tại": ("2028-02-28", "2028-03-05"), "tuần ngoái": ("2028-02-21", "2028-02-27"),
                         "quý ngoái": ("2027-10-01", "2027-12-31"), "năm ngoái": ("2027-01-01", "2027-12-31"),
                         "current month": ("2028-02-01", "2028-02-29")},
}
for d, tab in CAC_NGAY.items():
    for ky, want in tab.items():
        q = "lỗi " + ky
        check("ky %s @%s" % (ky, d), ft(q, d) == want, ft(q, d))
        check("ky %s @%s la moc, khong chia" % (ky, d), loai(q, d) == ["moc"], loai(q, d))

# 3. quy / khoang thang
for q, want in (("lỗi 2025-Q1", ("2025-01-01", "2025-03-31")), ("lỗi 2025-q4", ("2025-10-01", "2025-12-31")),
                ("lỗi từ 2026-01 đến 2026-03", ("2026-01-01", "2026-03-31")),
                ("defects from 2026-01 to 2026-03", ("2026-01-01", "2026-03-31")),
                ("from 10/2025 to 01/2026", ("2025-10-01", "2026-01-31")),
                ("từ 2028-01 đến 2028-02", ("2028-01-01", "2028-02-29"))):
    check("khoang %s" % q, ft(q, D) == want, ft(q, D))
for q in ("lỗi 2025-Q5", "lỗi 2025-Q0"):
    check("quy sai %s khong ra Q hop le" % q, ft(q, D) != ("2025-01-01", "2025-03-31"), ft(q, D))
# danh sach thang ISO khong duoc gop thanh khoang
check("liet ke 2020-01, 2026-05 khong gop khoang", ft("lỗi 2020-01, 2026-05", D) != ("2020-01-01", "2026-05-31"),
      ft("lỗi 2020-01, 2026-05", D))

# 4. tan suat khong chia, chia that van chia
for q in ("mỗi ngày làm 2 ca", "mỗi tuần một lần bảo trì", "each day shift", "mỗi ngày chạy 3 ca", "per week twice",
          "mỗi tuần hai lần kiểm tra"):
    check("tan suat khong chia %r" % q, "chia_nhom" not in loai(q, D), loai(q, D))
for q in ("sản lượng mỗi ngày tháng 9", "mỗi tháng quét bao nhiêu lượt", "lỗi theo tuần", "defects per day last month",
          "sản lượng mỗi tuần trong tháng 9"):
    check("chia that %r" % q, "chia_nhom" in loai(q, D), loai(q, D))

# 5. hoi lai
# B64-5b (chu SP 12/10/2026): "tuan gan nhat" (H30 b) va "sau ngay X" (H29 a) khong con hoi lai ->
# chuyen xuong duoi voi ngay tinh tay; "truoc ngay X" (H28 a) van hoi lai.
for q in ("lỗi tuần 3", "lỗi tuần 3 tháng 9", "lỗi trước ngày 5/9",
          "lỗi trước ngày 01/01", "lỗi tuần 1 và tuần 6 năm 2026"):
    check("hoi_lai %r" % q, ft(q, D) is None and "hoi_lai" in loai(q, D), (ft(q, D), loai(q, D)))
# D = T2 12/10/2026: tuan da xong gan nhat 05/10-11/10; 5/9 -> 06/09..12/10; 31/12 chua toi -> 31/12/2025.
for q, want in (("lỗi tuần gần nhất", ("2026-10-05", "2026-10-11")), ("lỗi sau ngày 5/9", ("2026-09-06", "2026-10-12")),
                ("lỗi sau ngày 31/12", ("2026-01-01", "2026-10-12"))):
    check("B64-5b %r" % q, ft(q, D) == want and loai(q, D) == ["moc"], (ft(q, D), loai(q, D)))

# 6. dau vao rac khong vo
for q in ("", "   ", "tuần", "tuần 99999999999999999999 năm 2026", "W53", "2026-W", "tuần -3 năm 2026", "tuần 0"):
    try:
        te.hieu_thoi_gian(q, D)
        te.find(q, D)
        check("khong vo %r" % q, True)
    except Exception as e:  # noqa: BLE001
        check("khong vo %r" % q, False, repr(e))

# 7. semantic_resolver.resolve sau khi xoa phan trung: cau trung tam bao hoi_lai thi KHONG duoc
#    de nhanh "X nam / X thang" (fallback) nuot con so cua cum tuan thanh cua so tuong doi "53 nam gan nhat".
from app.planner.semantic_resolver import SemanticResolver  # noqa: E402


def tr(q):
    sp = SemanticResolver().resolve({"intent": {"raw_query": q}, "user_input": q, "context": {"factoryCode": "FAC01"}})
    return (sp.get("params") or {}).get("time_range")


for q in ("lỗi tuần 53 năm 2027", "lỗi tuần 54 năm 2026", "lỗi tuần 3 tháng 9", "lỗi tuần 1 và tuần 6 năm 2026",
          "lỗi tuần 53 năm 2025"):
    t = tr(q)
    check("resolver hoi_lai khong thanh cua so tuong doi %r" % q, not (t and t.get("unit")), t)
for q, want in (("lỗi tuần 3 năm 2026", {"from": "2026-01-12", "to": "2026-01-18"}),
                ("lỗi 2025-Q1", {"from": "2025-01-01", "to": "2025-03-31"}),
                ("lỗi tuần 1 đến tuần 6 năm 2026", {"from": "2025-12-29", "to": "2026-02-08"})):
    check("resolver %r" % q, tr(q) == want, tr(q))
t = tr("lỗi trước ngày 5/9")
check("resolver truoc ngay khong bia khoang", not t or not t.get("from"), t)
# H29 a: "sau ngay 5/9" = 06/09 -> hom nay (gio VN, khong so co dinh: resolve khong nhan today)
_hn = te.today_vn()
_x = date(_hn.year, 9, 5) if date(_hn.year, 9, 5) <= _hn else date(_hn.year - 1, 9, 5)
_want = None if _x == _hn else {"from": date.fromordinal(_x.toordinal() + 1).isoformat(), "to": _hn.isoformat()}
check("resolver sau ngay 5/9 = X+1..hom nay", tr("lỗi sau ngày 5/9") == _want, tr("lỗi sau ngày 5/9"))

# ---------------------------------------------------------------- VONG 2 (B64-5 + B64-5b), tinh tay tu lich
# 11/10/2026 CN, 12/10/2026 T2, 01/01/2027 T6 (tuan chua 01/01 la 28/12-03/01 chua xong -> tuan xong gan nhat 21/12-27/12),
# 01/01/2026 T5 (tuan xong gan nhat 22/12/2025-28/12/2025), 29/02/2028 T3 (tuan xong gan nhat 21/02-27/02).
for q, d, want in (
    ("tuần gần nhất", date(2026, 10, 12), ("2026-10-05", "2026-10-11")),
    ("tuần gần nhất", date(2026, 10, 11), ("2026-09-28", "2026-10-04")),
    ("tuần gần nhất", date(2027, 1, 1), ("2026-12-21", "2026-12-27")),
    ("tuần gần nhất", date(2026, 1, 1), ("2025-12-22", "2025-12-28")),
    ("tuần gần nhất", date(2028, 2, 29), ("2028-02-21", "2028-02-27")),
    # sau ngay X: X = hom qua -> chi hom nay; X = hom nay / ngay mai -> hoi lai
    ("lỗi sau ngày 11/10", date(2026, 10, 12), ("2026-10-12", "2026-10-12")),
    ("lỗi sau ngày 31/12/2025", date(2026, 1, 1), ("2026-01-01", "2026-01-01")),
    ("lỗi sau ngày 31/12", date(2027, 1, 1), ("2027-01-01", "2027-01-01")),
    ("lỗi sau ngày 29/02", date(2028, 3, 5), ("2028-03-01", "2028-03-05")),
    ("lỗi sau ngày 29/02/2028", date(2028, 3, 5), ("2028-03-01", "2028-03-05")),
):
    check("v2 %r @%s" % (q, d), ft(q, d) == want, ft(q, d))
for q, d in (("lỗi sau ngày 12/10", date(2026, 10, 12)), ("lỗi sau ngày 13/10/2026", date(2026, 10, 12)),
             ("lỗi sau ngày 31/12/2025", date(2025, 12, 31)), ("lỗi sau ngày 1/1", date(2027, 1, 1)),
             ("lỗi sau ngày 29/02/2027", date(2026, 10, 12)), ("lỗi sau ngày 29/02", date(2026, 3, 5))):
    check("v2 hoi lai %r @%s" % (q, d), ft(q, d) is None and "hoi_lai" in loai(q, d), (ft(q, d), loai(q, d)))
# cum co hoi_lai di kem mot moc: khong duoc tra ky cua moc con lai (nuot hoi_lai) — thu ca hai thu tu
for q in ("lỗi sau ngày 5/9 trước ngày 20/9", "lỗi trước ngày 20/9 và sau ngày 5/9", "sau ngày 5/9 và trước ngày 20/9"):
    check("v2 moc + hoi_lai khong nuot hoi_lai %r" % q, ft(q, D) is None, ft(q, D))
# can tren cua khoang bi bo: "sau ngay 5/9 den 20/9" khong duoc thanh 06/09..hom nay
for q in ("lỗi sau ngày 5/9 đến 20/9", "lỗi từ sau ngày 5/9 đến 20/9", "after 5/9 until 20/9"):
    r = ft(q, D)
    check("v2 can tren 20/9 khong bi bo %r" % q, r is None or r[1] <= "2026-09-20", r)
# resolver: ke thua ky cu van hoat dong cho cau tiep noi KHONG co hoi_lai
_sc = {"last_time_from": "2026-09-01", "last_time_to": "2026-09-30"}


def tr2(q, ctx=None, orig=None):
    rq = {"intent": {"raw_query": q}, "user_input": q, "context": {"factoryCode": "FAC01"}}
    if ctx:
        rq["_saved_context"] = ctx
    if orig:
        rq["original_input"] = orig
    return (SemanticResolver().resolve(rq).get("params") or {}).get("time_range")


check("v2 'thế còn TMS' ke thua ky cu", tr2("thế còn TMS", _sc) == {"from": "2026-09-01", "to": "2026-09-30"}, tr2("thế còn TMS", _sc))
_tt = tr2("còn tuần trước thì sao", _sc)
check("v2 'con tuan truoc' khong bi ky cu de", _tt and _tt.get("from") != "2026-09-01", _tt)
for q in ("lỗi tuần 3", "lỗi trước ngày 5/9", "lỗi tuần 53 năm 2027"):
    check("v2 hoi_lai + ky cu -> None %r" % q, tr2(q, _sc) is None, tr2(q, _sc))
# DUONG APP: cau GOC hoi_lai, bo viet lai (is_followup) sinh moc -> raw_query la ban viet lai, original_input la cau goc.
# Mong doi: cau goc hoi_lai thi khong duoc ra ky bia / ky cu.
for orig, rw in (("lỗi tuần 53 năm 2027", "lỗi 53 năm gần nhất"), ("lỗi tuần 3", "lỗi 3 tháng gần nhất"),
                 ("lỗi trước ngày 5/9", "lỗi 6 tháng gần nhất"), ("lỗi tuần 3", "lỗi tháng 9 năm 2026")):
    r = tr2(rw, _sc, orig)
    check("v2 app: goc hoi_lai %r, viet lai %r khong duoc ra ky" % (orig, rw), r is None, r)

print("%s — %d loi (%d ca)" % ("HONG" if fails else "DAT", fails, total))
sys.exit(1 if fails else 0)
