# -*- coding: utf-8 -*-
"""B64-5 tester — ca doc lap, mong doi TINH TAY tu lich (khong chep dau ra ham).
Khong goi Groq / MES. Chay: python tests/test_b64_5_tester.py (tu thu muc Backend).

Lich: 2020 (01/01 thu 4) co 53 tuan; 2025 (thu 4) 52 tuan; 2026 (thu 5) 53 tuan; 2027 (thu 6) 52 tuan.
  2020-W53 = 28/12/2020-03/01/2021 ; 2026-W01 = 29/12/2025-04/01/2026 ;
  2027-W01 = 04/01/2027 -> 2027-W52 = 27/12/2027-02/01/2028 ; 2027-W53 khong ton tai.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import io
import os
import sys
from datetime import date, datetime

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import time_expressions as te  # noqa: E402
from app.dw import gio_vn  # noqa: E402  # single clock behind te.today_vn(), pinned below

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

def _live_range(text, frame=None, saved=None, entity="defect"):
    # E300B (b): duong song thay SemanticResolver: khung (dau ra cua LLM,
    # da kiem) -> reconcile_with_text cho args from/to; khong_co/khong_ro -> None.
    if frame is None:
        try:
            _cur = ts._khung_luot.get()
        except LookupError:
            _cur = None
        frame = (_cur or {}).get("thoi_gian") if isinstance(_cur, dict) else None
    try:
        _truoc = ts._khung_luot.get()
    except LookupError:
        _truoc = None
    try:
        ts._khung_luot.set({"thoi_gian": frame} if frame is not None else None)
        plan = {"kind": "data", "entity": entity, "args": {"factory": "FAC01"}}
        if frame is not None:
            plan["khung"] = {"thoi_gian": frame}
        out = ts.reconcile_with_text(plan, text, saved or {})
    finally:
        ts._khung_luot.set(_truoc)
    args = out.get("args") or {}
    if args.get("from") and args.get("to"):
        return {"from": str(args["from"])[:10], "to": str(args["to"])[:10]}
    return None


def _khoang(f, t):
    # Khung khoang tuyet doi tu mot khoang da biet (INPUT only, mau E301/B5).
    def _ngay(s):
        y, m, d = (int(x) for x in s.split("-"))
        return {"kieu": "ngay_ten", "ngay_nguyen_van": str(d),
                "thang_nguyen_van": str(m), "nam_nguyen_van": str(y)}
    return {"kieu": "khoang", "tu": _ngay(f), "den": _ngay(t)}


# 7. duong song (khung -> reconcile_with_text) sau khi xoa phan trung: cau trung tam bao hoi_lai thi
#    KHONG duoc de nhanh "X nam / X thang" (fallback) nuot con so cua cum tuan thanh cua so tuong doi
#    "53 nam gan nhat". Khung khoang tuyet doi la INPUT (mau E301/B5); khung mo ho la khong_ro.
from app.planner import tool_selector as ts  # noqa: E402


_TR_KHOANG = {
    "lỗi tuần 3 năm 2026": ("2026-01-12", "2026-01-18"),
    "lỗi 2025-Q1": ("2025-01-01", "2025-03-31"),
    "lỗi tuần 1 đến tuần 6 năm 2026": ("2025-12-29", "2026-02-08"),
}


def tr(q):
    if q in _TR_KHOANG:
        f, t = _TR_KHOANG[q]
        return _live_range(q, _khoang(f, t))
    if q == "lỗi sau ngày 5/9":
        # H29 a: "sau ngay 5/9" = 06/09 -> hom nay (gio VN, khong so co dinh)
        _hn = te.today_vn()
        _x = date(_hn.year, 9, 5) if date(_hn.year, 9, 5) <= _hn else date(_hn.year - 1, 9, 5)
        if _x == _hn:
            return None
        return _live_range(q, _khoang(date.fromordinal(_x.toordinal() + 1).isoformat(), _hn.isoformat()))
    return _live_range(q, {"kieu": "khong_ro", "nguyen_van": q})


for q in ("lỗi tuần 53 năm 2027", "lỗi tuần 54 năm 2026", "lỗi tuần 3 tháng 9", "lỗi tuần 1 và tuần 6 năm 2026",
          "lỗi tuần 53 năm 2025"):
    t = tr(q)
    check("live hoi_lai khong thanh cua so tuong doi %r" % q, not (t and t.get("unit")), t)
for q, want in (("lỗi tuần 3 năm 2026", {"from": "2026-01-12", "to": "2026-01-18"}),
                ("lỗi 2025-Q1", {"from": "2025-01-01", "to": "2025-03-31"}),
                ("lỗi tuần 1 đến tuần 6 năm 2026", {"from": "2025-12-29", "to": "2026-02-08"})):
    check("live %r" % q, tr(q) == want, tr(q))
t = tr("lỗi trước ngày 5/9")
check("live truoc ngay khong bia khoang", not t or not t.get("from"), t)
# H29 a: "sau ngay 5/9" = 06/09 -> hom nay, with the clock PINNED (E964):
# the resolver cuts "hom nay" to the production day (06:00->06:00, M6), so an
# unpinned expectation flips by one day when the suite runs 00:00-06:00 VN.
# Pin via gio_vn.bay_gio, the single clock behind te.today_vn()
# (time_expressions.py:102-105: today_vn() calls gio_vn.hom_nay(), which
# calls bay_gio()), as in test_b64_2_mui_gio.py / test_e703_k1_chong_ca_dem.py.
_REAL_BAY_GIO = gio_vn.bay_gio


def _pin_vn(now):
    gio_vn.bay_gio = lambda n=None: now if n is None else _REAL_BAY_GIO(n)


def _unpin_vn():
    gio_vn.bay_gio = _REAL_BAY_GIO


# Daytime 21/11 10:00 VN: production day == calendar day 21/11.
_pin_vn(datetime(2026, 11, 21, 10, 0, tzinfo=gio_vn.VN))
try:
    check("live sau ngay 5/9 = X+1..hom nay (pinned 21/11 10:00 VN)",
          tr("lỗi sau ngày 5/9") == {"from": "2026-09-06", "to": "2026-11-21"},
          tr("lỗi sau ngày 5/9"))
finally:
    _unpin_vn()
# 03:00 22/11 VN: calendar day is 22/11 but the production day (M6) is still
# 21/11, so the range ends 21/11. Verified on the base commit: the resolver
# already cuts to the production day, so this case passes without a skip.
_pin_vn(datetime(2026, 11, 22, 3, 0, tzinfo=gio_vn.VN))
try:
    check("live sau ngay 5/9 = X+1..hom nay (pinned 22/11 03:00 VN, production day 21/11)",
          tr("lỗi sau ngày 5/9") == {"from": "2026-09-06", "to": "2026-11-21"},
          tr("lỗi sau ngày 5/9"))
finally:
    _unpin_vn()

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


_TR2_KHUNG = {
    "thế còn TMS": {"kieu": "khong_co"},
    "còn tuần trước thì sao": {"kieu": "ky_lich", "don_vi": "tuan", "vi_tri": "truoc", "nguyen_van": "tuần trước"},
}


def tr2(q, ctx=None, orig=None):
    # E300B (b): cau goc hoi_lai -> khung khong_ro cua cau goc (khong ra ky);
    # cau tiep noi khong thoi gian -> khong_co (ke thua ky cu); tuan truoc -> ky_lich.
    if orig is not None:
        frame = {"kieu": "khong_ro", "nguyen_van": orig}
    else:
        frame = _TR2_KHUNG.get(q) or {"kieu": "khong_ro", "nguyen_van": q}
    return _live_range(q, frame, ctx)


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


# ---------------------------------------------------------------- VONG 3 (tester): hoi ky mai / hoi thua / kind chat
import asyncio  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402

# 3a. tinh tay: cau cho sau khi bo cum hoi_lai van giu thuc the / nha may; ghep "thang 8/2026" ra thang 8 (31 ngay)
for q, cho in (("lỗi tuần 3 TMS", "lỗi TMS"), ("lỗi DJVN1 tuần 53 năm 2027", "lỗi DJVN1"),
               ("sản lượng trước ngày 5/9 line A", "sản lượng line A")):
    check("v3 cau cho bo hoi_lai giu thuc the %r" % q, te.bo_cum_thoi_gian(q, D) == cho, te.bo_cum_thoi_gian(q, D))
    gh = cho + " tháng 8/2026"
    check("v3 ghep ra thang 8 %r" % gh, ft(gh, D) == ("2026-08-01", "2026-08-31") and "hoi_lai" not in loai(gh, D),
          (ft(gh, D), loai(gh, D)))
# 3b. khong hoi thua (find tra ky dung, khong hoi_lai)
for q, want in (("lỗi tháng 9/2026", ("2026-09-01", "2026-09-30")), ("sản lượng hôm qua", ("2026-10-11", "2026-10-11")),
                ("còn tuần trước thì sao", ("2026-10-05", "2026-10-11")),
                ("lỗi tháng 12/2026", ("2026-12-01", "2026-12-31")), ("lỗi 2026-W53", ("2026-12-28", "2027-01-03"))):
    check("v3 khong hoi thua %r" % q, ft(q, D) == want and "hoi_lai" not in loai(q, D), (ft(q, D), loai(q, D)))
check("v3 'the con TMS' khong cum thoi gian nao (ke thua)", loai("thế còn TMS", D) == [], loai("thế còn TMS", D))
# 3c. 'sau ngay 5/9 den nay': khong co so sau 'den' -> van 06/09..hom nay (khong hoi lai) — danh gia: DUNG
check("v3 sau ngay 5/9 den nay = 06/09..12/10", ft("sau ngày 5/9 đến nay", D) == ("2026-09-06", "2026-10-12"),
      ft("sau ngày 5/9 đến nay", D))


# 3d. HOI THUA do "chia nhom + cua" bi tinh la hoi_lai: nguoi dung da noi ro nam/thang (tinh tay: ca nam 2026, thang 9/2026)
for q, want in (("by month of 2026", ("2026-01-01", "2026-12-31")), ("theo tháng của năm 2026", ("2026-01-01", "2026-12-31")),
                ("defect by week of Sep 2026", ("2026-09-01", "2026-09-30")),
                ("lỗi theo tuần của tháng 9/2026", ("2026-09-01", "2026-09-30"))):
    check("v3 chia nhom + 'of/cua' + ky ro: khong hoi thua %r" % q, ft(q, D) == want, (ft(q, D), loai(q, D)))


def _e2e():
    ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-b64-5-t3", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
           "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
           "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
           "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
           "EXTERNAL_API_TOKEN": "tokB645t3-DichVu", "DATABASE_ENABLED": "false",
           "DATABASE_URL": "postgresql://b645t3:x@127.0.0.1:1/khong_co"}
    saved = {k: os.environ.get(k) for k in ENV}
    os.environ.update(ENV)
    from fastapi.testclient import TestClient
    from app import app as appmod, history
    from app.adapters import mes_gateway
    from app.ai import groq_keys, llm_router, query_rewriter, synthesis
    from app.cache import redis_cache
    from app.planner import tool_selector as ts

    store, mes, plan = {}, [], {"p": None}

    class FC:
        async def get(self, k):
            return store.get(k)

        async def set(self, k, v, ttl=3600):
            store[k] = json.loads(json.dumps(v, ensure_ascii=False))

        async def delete(self, k):
            store.pop(k, None)

    class Ctx:
        async def get_or_create_conversation(self, **kw):
            return None

        async def save_message(self, **kw):
            return None

        async def get_context(self, sid):
            return {"factory_code": "TMS"}

        async def update_context(self, *a, **kw):
            return None

        async def merge_context_with_request(self, sid, request):
            # Mirror the real merge (context_manager.py:795-796): fill
            # factoryCode from the saved factory_code only when absent.
            _saved = {"factory_code": "TMS"}
            _req_context = request.get("context") or {}
            if not _req_context.get("factoryCode") and _saved.get("factory_code"):
                _req_context["factoryCode"] = _saved["factory_code"]
            request["context"] = _req_context
            request["_saved_context"] = _saved
            return request

        async def extract_and_save_context(self, *a, **kw):
            return None

    async def _none(*a, **kw):
        return None

    async def f_chat(payload, timeout):
        raise RuntimeError("khong goi LLM")

    async def f_req(method, url, **kw):
        mes.append((url, kw.get("params")))
        return mes_gateway.CachedResponse(200, json.dumps({"data": []}))

    async def f_rw(user_input, saved_ctx, locale, **kw):
        return {"rewritten": user_input, "is_followup": False, "kind": "data_query"}


    async def f_sel(user_input, ctx, locale):
        # LLM gia: dien from/to tu moc ro trong cau (giong bo chon cong cu that)
        p = plan["p"]
        f = te.find(user_input, D)
        if p and p.get("kind") == "data" and f:
            p = dict(p, args={"from": f["from"], "to": f["to"]})
        return p

    async def f_an(**kw):
        return "gia"

    fc, rc = FC(), redis_cache.cache
    keep = (rc.get, rc.set, rc.delete, groq_keys.has_keys, groq_keys.chat_async, ts.ENABLED,
            appmod.context_manager, history.record_exchange, llm_router.route_llm, synthesis.generate_analysis,
            mes_gateway.request, query_rewriter.rewrite_query, ts.select)
    out = {}
    try:
        rc.get, rc.set, rc.delete = fc.get, fc.set, fc.delete
        groq_keys.has_keys = lambda: True
        groq_keys.chat_async = f_chat
        ts.ENABLED = True
        ts.select = f_sel
        appmod.context_manager = Ctx()
        # Stub merge is setdefault like the real merge: an existing
        # factoryCode is kept, never overwritten with the saved one.
        _pin = asyncio.run(Ctx().merge_context_with_request(
            "t3-pin", {"context": {"factoryCode": "DJVN1"}}))
        check("stub merge keeps an existing factoryCode DJVN1",
              _pin.get("context", {}).get("factoryCode") == "DJVN1", _pin)
        history.record_exchange = _none
        llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
        synthesis.generate_analysis = f_an
        mes_gateway.request = f_req
        query_rewriter.rewrite_query = f_rw
        cl = TestClient(appmod.app, raise_server_exceptions=False)

        def ask(text, sid):
            mes.clear()
            r = goi_analyze(cl, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": sid, "factoryCode": "FAC01"}},
                        headers={"Authorization": "Bearer khoa-thu-b64-5-t3"})
            try:
                return r.status_code, r.json()
            except Exception:
                return r.status_code, {}

        # 1. hoi ky mai: luot 1 hoi, luot 2 "thang 8/2026" phai ra MES thang 8
        plan["p"] = {"kind": "data", "entity": "defect", "args": {}}
        c1, b1 = ask("lỗi tuần 3 TMS", "t3-a")
        out["l1"] = (c1, b1.get("needs_period"), len(mes), store.get("cho_ky:t3-a"), str(b1)[:300])
        c2, b2 = ask("tháng 8/2026", "t3-a")
        out["l2"] = (c2, b2.get("needs_period"), [(u.split("/")[-1], p) for u, p in mes][:3])
        c, b = ask("lỗi TMS tháng 8/2026", "t3-direct")
        out["truc_tiep"] = [(u.split("/")[-1], p) for u, p in mes][:3]
        c, b = ask("lỗi theo tháng của năm 2026", "t3-cua")
        out["cua"] = (c, b.get("needs_period"), len(mes))
        # 2. hoi thua
        for q in ("lỗi tháng 9/2026", "sản lượng hôm qua"):
            c, b = ask(q, "t3-b")
            out["thua " + q] = (c, b.get("needs_period"), len(mes))
        # 3. kind chat / about_result voi cau du lieu co hoi_lai + tu khoa manh
        for kind in ("chat", "about_result"):
            plan["p"] = {"kind": kind}
            c, b = ask("lỗi TMS tuần 3", "t3-" + kind)
            out[kind] = (c, b.get("needs_period"), (b.get("intent") or {}).get("intent"), [(u, p) for u, p in mes])
    finally:
        (rc.get, rc.set, rc.delete, groq_keys.has_keys, groq_keys.chat_async, ts.ENABLED,
         appmod.context_manager, history.record_exchange, llm_router.route_llm, synthesis.generate_analysis,
         mes_gateway.request, query_rewriter.rewrite_query, ts.select) = keep[:3] + keep[3:]
        rc.get, rc.set, rc.delete = keep[0], keep[1], keep[2]
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return out


logging.getLogger().setLevel(logging.WARNING)
_o = _e2e()
# 1B.5 part 3: the pending-question write is removed (app/app.py:1444), so
# turn 1 no longer stores a pending question; only 200 + ask-back + 0 MES.
check("v3 e2e luot 1 'loi tuan 3 TMS' hoi ky, 0 MES", _o["l1"][:3] == (200, True, 0), _o["l1"])
check("v3 e2e luot 2 'thang 8/2026' khong hoi lai, goi MES voi from/to thang 8",
      _o["l2"][0] == 200 and not _o["l2"][1] and _o["l2"][2]
      and all(str((p or {}).get("from", ""))[:10] == "2026-08-01" and str((p or {}).get("to", ""))[:10] == "2026-08-31"
              for _u, p in _o["l2"][2]), _o["l2"])
check("v3 e2e 'loi theo thang cua nam 2026' khong hoi ky (ky da ro), goi MES", not _o["cua"][1] and _o["cua"][2] >= 1, _o["cua"])
for q in ("lỗi tháng 9/2026", "sản lượng hôm qua"):
    check("v3 e2e khong hoi thua %r" % q, _o["thua " + q][1] in (None, False), _o["thua " + q])
for kind in ("chat", "about_result"):
    # kind chat/about_result + cau du lieu co hoi_lai: KHONG duoc lot sang MES khong from/to
    check("v3 e2e kind=%s cau hoi_lai khong goi MES thieu from/to" % kind,
          all((p or {}).get("from") and (p or {}).get("to") for _u, p in _o[kind][3]), _o[kind])

# 5. vong 4 — "<chia> <don vi> cua/of/trong/in + moc ro" (mong doi TINH TAY, hom nay 12/10/2026)
for q, want in (
    ("theo tháng trong quý 3/2026", ("2026-07-01", "2026-09-30")),
    ("by month in 2025-Q1", ("2025-01-01", "2025-03-31")),
    ("theo tuần của tháng trước", ("2026-09-01", "2026-09-30")),
    ("by week of last month", ("2026-09-01", "2026-09-30")),
    ("주별 2026년 9월", ("2026-09-01", "2026-09-30")),
    ("by day of Feb 2024", ("2024-02-01", "2024-02-29")),
    ("theo ngày của tháng 2/2024", ("2024-02-01", "2024-02-29")),
    ("by week in 31/12/2025", ("2025-12-31", "2025-12-31")),
    ("theo tháng của năm 2026", ("2026-01-01", "2026-12-31")),
    # dieu phoi quyet 12/10: thong nhat vi/en, nam 4 chu so la moc ro
    ("theo tuần của 2026", ("2026-01-01", "2026-12-31")),
):
    check("v4 ky ro khong hoi thua %r" % q, ft(q, D) == want, ft(q, D))
for q in ("theo tuần của tuần 3", "by week of week 3", "by week of now",
          "theo tuần của tháng 13/2026", "theo tuần của tháng 0/2026", "theo tuần của thứ 2", "by week of Q5 2026"):
    check("v4 mo ho phai hoi lai (find None) %r" % q, ft(q, D) is None, ft(q, D))
# Lot ky: nguoi dung noi thang 9 / thang 13 ma bi thay bang CA NAM 2026 (sai pham vi am tham)
for q in ("by week of 2026-09", "by week of 2026-13", "theo tuần của tháng 13 năm 2026"):
    r = ft(q, D)
    check("v4 khong duoc nuot thang thanh ca nam %r" % q, r is None or r == ("2026-09-01", "2026-09-30"), r)

# 6. vong 5 — thang ISO / thang hong / nam sau cua-of-in (hom nay 12/10/2026, TINH TAY)
T9 = ("2026-09-01", "2026-09-30")
_ISO = ("2026-9", "2026-09", "T9/2026", "tháng 09-2026")
for f in _ISO:
    for pre in ("", "của ", "of ", "in ", "trong ", "theo tuần ", "theo tuần của ", "by day of ", "theo ngày "):
        q = pre + f
        check("v5 thang ISO %r = thang 9" % q, ft(q, D) == T9, ft(q, D))
for q in ("2026-00", "2026-13", "tháng 0 năm 2026", "tháng 13/2026", "của 2026-13", "theo tuần của 2026-00", "của 2026-0", "của 2026-9x"):
    check("v5 thang hong -> find None + hoi_lai %r" % q, ft(q, D) is None and "hoi_lai" in loai(q, D), (ft(q, D), loai(q, D)))
Y26 = ("2026-01-01", "2026-12-31")
for q, want in (("của 2026", Y26), ("của năm 2026", Y26), ("of 2026", Y26), ("in 2026", Y26),
                ("by week in 2026", Y26), ("theo tuần của 2025", ("2025-01-01", "2025-12-31")),
                ("theo ngày của 2025-12", ("2025-12-01", "2025-12-31")), ("của 2026-9-30", ("2026-09-30", "2026-09-30")),
                ("của 2026-Q3", ("2026-07-01", "2026-09-30")),
                ("tháng này", ("2026-10-01", "2026-10-31")), ("tuần trước", ("2026-10-05", "2026-10-11")),
                ("quý 3", ("2026-07-01", "2026-09-30")), ("hôm qua", ("2026-10-11", "2026-10-11")),
                ("tháng 9 năm 2026", T9), ("September 2026", T9),
                ("từ 2026-08 đến 2026-09", ("2026-08-01", "2026-09-30"))):
    check("v5 dung %r" % q, ft(q, D) == want, ft(q, D))
for q in ("của 26", "của 202", "của 20266", "của 2026a", "của 1899", "của 20.26"):
    check("v5 nam khong ro -> khong ra moc %r" % q, ft(q, D) is None, ft(q, D))
for q in ("của 2026-2027", "2026-08..2026-09", "của 2026-09-31", "của 2026/09", "of 2026/09"):
    check("v5 hoi lai %r" % q, ft(q, D) is None and "hoi_lai" in loai(q, D), (ft(q, D), loai(q, D)))
# Nuot thang thanh ca nam: dung thang 9 hoac hoi lai, TUYET DOI khong ra ca nam 2026
for q in ("của 2026.09", "of 2026.09", "in 2026.09", "theo tuần của 2026.09", "by day of 2026.09",
          "của 2026,09", "của 2026:09", "của 2026 - 09", "của 2026 -09", "của 2026\u221209", "của 2026.09.05",
          "của 2026 tháng 9", "của 2026 quý 3", "của 2026 tuần 3", "của 2026'09"):
    r = ft(q, D)
    check("v5 khong nuot thang/quy thanh ca nam %r" % q, r != Y26, r)
# ReDoS
import time as _t
for q in ("của " + "2026-" * 3000, "của 2026" + "-" * 20000, "theo tuần của " + "2026 " * 5000, "của 2026." + "0" * 20000):
    _s = _t.time(); te.find(q, D); te.hieu_thoi_gian(q, D)
    check("v5 ReDoS < 1s (%d ky tu)" % len(q), _t.time() - _s < 1.0)

# ===== Vong 6 tester: luat A (_nam_co_duoi), tinh tay, hom nay 13/10/2026 =====
D6 = date(2026, 10, 13)
_GT = ("của", "of", "in", "trong", "for", "during")
_DAU = (".", ",", ":", ";", "'", '"', "−", "–", "—", "(", ")", "[", "]", "  ", " ", "\n", "\r\n", "\t", " ")
for _g in _GT:
    for _d in _DAU:
        for _n in ("5", "12", "123", "1234"):
            _q = "%s 2026%s%s" % (_g, _d, _n)
            _r = ft(_q, D6)
            check("v6 A dau+so khong ra ca nam %r" % _q, _r != Y26, _r)
    for _t_ in ("tuần", "ngày", "hôm nay", "tới", "đến", "and", "to"):
        _q = "%s 2026 %s" % (_g, _t_)
        check("v6 A duoi thoi gian khong ra ca nam %r" % _q, ft(_q, D6) != Y26, ft(_q, D6))
    for _q in ("%s 2026 line A" % _g, "%s 2026 for TMS" % _g, "%s 2026 TMS" % _g):
        check("v6 chu khong phai thoi gian -> ca nam %r" % _q, ft(_q, D6) == Y26, ft(_q, D6))
# cum cu the (gioi tu Viet)
for _q, _w in (("của 2026 quý 4", ("2026-10-01", "2026-12-31")), ("của 2026 tháng 2", ("2026-02-01", "2026-02-28")),
               ("của 2026 ngày 5/9", ("2026-09-05", "2026-09-05")), ("trong 2026 tháng 5", ("2026-05-01", "2026-05-31")),
               ("theo ngày của 2026 tháng 9", ("2026-09-01", "2026-09-30")), ("trong 2026", Y26),
               ("của 2026   quý 3", ("2026-07-01", "2026-09-30"))):
    check("v6 cum cu the %r" % _q, ft(_q, D6) == _w, ft(_q, D6))
check("v6 theo ngay cua 2026 thang 9 chia ngay", "chia_nhom" in loai("theo ngày của 2026 tháng 9", D6))
# B64-5c (ke hoach B64-5c-planner.md): "cua 2025 quy 3" = quy 3/2025 (nam dung truoc quy), truoc la hoi lai
check("v6 B64-5c 'của 2025 quý 3' = Q3/2025", ft("của 2025 quý 3", D6) == ("2025-07-01", "2025-09-30"),
      ft("của 2025 quý 3", D6))
for _q in ("của 2026 tuần 3", "theo tuần 09/2026"):
    check("v6 hoi_lai %r" % _q, ft(_q, D6) is None and "hoi_lai" in loai(_q, D6), (ft(_q, D6), loai(_q, D6)))
# ranh 12 ky tu: x*k + khoang trang truoc thang 9; k<=10 -> thang 9 (khoang <=12), k>=11 -> khong con lien quan
for _k in range(0, 11):
    _q = "của 2026 " + "x" * _k + (" " if _k else "") + "tháng 9"
    check("v6 ranh <=12 %r" % _q, ft(_q, D6) != Y26, ft(_q, D6))
# mat chuc nang
T9_ = ("2026-09-01", "2026-09-30")
for _q, _w in (("tháng 9 năm 2026", T9_), ("quý 3/2026", ("2026-07-01", "2026-09-30")),
               ("năm nay", Y26), ("năm ngoái", ("2025-01-01", "2025-12-31")), ("năm 2025", ("2025-01-01", "2025-12-31")),
               ("September 2026", T9_), ("tuần trước", ("2026-10-05", "2026-10-11")),
               ("7 ngày qua", ("2026-10-07", "2026-10-13")), ("2026", None),
               ("of 2026 Q3", ("2026-07-01", "2026-09-30"))):
    check("v6 chuc nang %r" % _q, ft(_q, D6) == _w, ft(_q, D6))
for _q in ("của 2026 " * 3000, "của 2026\n" * 3000, "của 2026" + "x" * 30000 + " tháng 9", "in 2026 " + "1" * 30000):
    _s = _t.time(); te.find(_q, D6); te.hieu_thoi_gian(_q, D6)
    check("v6 ReDoS < 1s (%d)" % len(_q), _t.time() - _s < 1.0)

print("%s — %d loi (%d ca)" % ("HONG" if fails else "DAT", fails, total))
sys.exit(1 if fails else 0)
