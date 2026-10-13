# -*- coding: utf-8 -*-
"""B12a — ngay bat thuong (app/dw/bat_thuong.py): nen 28 ngay, diem MAD, tran, CSV, --kiem doc lap.

Chay: python tests/test_bat_thuong.py (tu thu muc Backend). Khong Groq / MES / sun_dw.
  * Phan thuan: du lieu gia, run gia (sql_ngay tra dong gia; sql_kiem tra so tinh boi THAM CHIEU cua test —
    statistics.median, luat viet lai o day, khong goi ham cua bat_thuong).
  * Phan SQL: container tam sun_test_<ngau nhien> (image Postgres cua Sun), bang core.facts_daily_* gia, chay that
    sql_ngay / sql_kiem / sql_bo_qua qua run_psql; so tung (line, ngay, chi so) giua duong Python va percentile_cont.
    Xong `docker rm -f -v` dung ten do. Khong co docker -> BO QUA phan SQL (in ro).
  * Dot bien: moi dot bien phai lam it nhat mot ca hong; song sot = bo kiem khong bat duoc loi do.
"""
import datetime as dt
import io
import os
import random
import re
import secrets
import shutil
import statistics
import sys
import tempfile
import types
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.path.insert(0, HERE)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import bat_thuong as goc  # noqa: E402
from _fact_base import IMAGE, docker_ok, sh, wait_container  # noqa: E402

SRC_PATH = goc.__file__
D = dt.date
N = Decimal
HN = D(2026, 10, 6)
TU, DEN = D(2026, 6, 1), D(2026, 8, 31)
CS = ("san_luong", "ty_le_loi_tp", "dung_line_phut", "dung_may_phut", "loi_lk_lan")


# ---------------------------------------------------------------- du lieu gia
def _ngay_ds(a, b):
    d = a
    while d <= b:
        yield d
        d += dt.timedelta(days=1)


def dong(fac, lid, code, d, wm=480, loss=0, out=100, dq=1, night=False, may=None, lk=None, lk_qty=None):
    return {"factory": fac, "line_id": lid, "line_code": code, "date": d, "work_minutes": wm,
            "line_loss_minutes": loss, "out_qty": out, "defect_qty_manual": dq, "night_scan_no_calendar": night,
            "may": may, "lk": lk, "lk_qty": lk_qty}


def du_lieu():
    """Dac ta line x ngay (truoc khi thanh dong sql_ngay / bang gia). Moi chuoi phu mot nhom dau vao."""
    out = []
    # S1 FAC01 line 1 "L1": nen dao dong nho; cac ngay dac biet o ngoai le
    dac = {
        D(2026, 7, 20): dict(out="NaN"),                       # NaN -> bo khoi san luong / ty le
        D(2026, 7, 21): dict(loss=-5),                         # am -> bo, dem
        D(2026, 7, 25): dict(wm=None, out=0, may=999),         # nghi: khong vao nen, dung may ngay nghi khong tinh
        D(2026, 7, 26): dict(wm=None, out=0),
        D(2026, 8, 4): dict(wm=None, out=110),                 # khong lich ma co san luong
        D(2026, 8, 5): dict(out=400),                          # san luong tang
        D(2026, 8, 6): dict(out=0),                            # co lich, 0 sp -> giam
        D(2026, 8, 7): dict(loss=300),                         # dung line
        D(2026, 8, 8): dict(loss=0, may=600),                  # dung may (khong cong voi dung line)
        D(2026, 8, 9): dict(lk=20, lk_qty=99999),              # loi LK: luot, khong qty
        D(2026, 8, 10): dict(out=100, dq=50),                  # ty le loi tang
        D(2026, 8, 11): dict(out=20, dq=15),                   # out < 30 -> khong ty le
        D(2026, 8, 12): dict(out=40, dq=80),                   # ty le > 1 -> ghi chu
        D(2026, 8, 13): dict(loss=200, night=True),            # co quet dem khong lich
    }
    for i, d in enumerate(_ngay_ds(D(2026, 6, 1), D(2026, 8, 31))):
        kw = dict(out=[95, 100, 105, 98, 102][i % 5], loss=10 if i % 4 == 0 else 0,
                  may=20 if i % 4 == 1 else None, lk=(i % 3) or None)
        kw.update(dac.get(d, {}))
        out.append(dong("FAC01", 1, "L1", d, **kw))
    # S2 FAC01 line 2 "=X1": 9 ngay nen roi dot bien -> khong du nen; dung may chi 3 ngay khac 0 -> nen 0
    for i, d in enumerate(_ngay_ds(D(2026, 7, 20), D(2026, 7, 30))):
        kw = dict(out=100, may=50 if i in (1, 3, 5) else None)
        if d == D(2026, 7, 29):
            kw["out"] = 1000
        if d == D(2026, 7, 30):
            kw["may"] = 900
        out.append(dong("FAC01", 2, "=X1", d, **kw))
    # S3 DJVN1 line 1 (cung id voi S1, khac nha may) ma co dau phay + ngoac kep; thang 05 truoc go-live so lon
    for d in _ngay_ds(D(2026, 5, 4), D(2026, 5, 31)):
        out.append(dong("DJVN1", 1, 'D,"1', d, out=10000))
    for i, d in enumerate(_ngay_ds(D(2026, 6, 1), D(2026, 8, 31))):
        out.append(dong("DJVN1", 1, 'D,"1', d, out=5000 if d == D(2026, 8, 20) else 480 + (i * 7) % 41, dq=0))
    # S4 FAC01 line 3 "@M": phang 100 (MAD 0) -> san
    for d in _ngay_ds(D(2026, 6, 1), D(2026, 8, 31)):
        o = {D(2026, 8, 15): 112, D(2026, 8, 16): 160}.get(d, 100)
        out.append(dong("FAC01", 3, "@M", d, out=o, dq=0))
    return out


def _num(v):
    if v is None:
        return None
    return v if isinstance(v, str) else N(v)


def dong_sql_ngay(s):
    """Dac ta -> dong nhu sql_ngay tra (json, so Decimal, NaN la chuoi)."""
    return {"factory": s["factory"], "line_id": N(s["line_id"]), "line_code": s["line_code"],
            "date": s["date"].isoformat(), "work_minutes": _num(s["work_minutes"]),
            "line_loss_minutes": _num(s["line_loss_minutes"]), "out_qty": _num(s["out_qty"]),
            "defect_qty_manual": _num(s["defect_qty_manual"]), "night_scan_no_calendar": s["night_scan_no_calendar"],
            "may_co": N(1) if s["may"] is not None else None, "may_phut": _num(s["may"]),
            "lk_co": N(1) if s["lk"] is not None else None, "lk_lan": _num(s["lk"])}


# ---------------------------------------------------------------- tham chieu doc lap cho run gia
def _x(v):
    if v is None or v == "NaN":
        return None
    return N(v)


def ref_gt(s, cs):
    wm, oq = _x(s["work_minutes"]), _x(s["out_qty"])
    if not ((wm is not None and wm >= 0) or (oq is not None and oq > 0)):
        return None
    if cs == "san_luong":
        v = oq
    elif cs == "ty_le_loi_tp":
        v = _x(s["defect_qty_manual"]) / oq if oq is not None and oq >= 30 else None
    elif cs == "dung_line_phut":
        v = _x(s["line_loss_minutes"]) if wm is not None else None
    elif cs == "dung_may_phut":
        v = _x(s["may"]) if s["may"] is not None else N(0)
    else:
        v = _x(s["lk"]) if s["lk"] is not None else N(0)
    return v if v is not None and v >= 0 else None


def ref_kiem(spec, khoa):
    out = []
    for stt, fac, lc, d, cs in khoa:
        d = D.fromisoformat(d)
        ds = [s for s in spec if s["factory"] == fac and s["line_code"] == lc
              and not (fac == "DJVN1" and s["date"] < D(2026, 6, 1))]
        ids = {s["line_id"] for s in ds}
        by = {s["date"]: s for s in ds}
        x = ref_gt(by[d], cs) if d in by else None
        nen = [v for k in range(1, 29) for v in [ref_gt(by[d - dt.timedelta(days=k)], cs)
                                                  if d - dt.timedelta(days=k) in by else None] if v is not None]
        med = statistics.median(nen) if nen else None
        mad = statistics.median([abs(v - med) for v in nen]) if nen else None
        s = by.get(d)
        out.append({"stt": N(stt), "so_line": N(len(ids)), "gia_tri": x, "med": med, "mad": mad, "n": N(len(nen)),
                    "nz": N(sum(1 for v in nen if v != 0)),
                    "co_lich": s is not None and _x(s["work_minutes"]) is not None,
                    "night_scan_no_calendar": s["night_scan_no_calendar"] if s else None})
    return out


_KHOA_RX = re.compile(r"\((\d+), '((?:[^']|'')*)', '((?:[^']|'')*)', DATE '([0-9-]+)', '(\w+)'\)")


def run_gia(spec, ghi=None):
    """Run gia: tra dong theo loai cau. Loc go-live + cua so nhu SQL that (phan SQL kiem phan nay that)."""
    def run(sql):
        if ghi is not None:
            ghi.append(sql)
        if sql.startswith("WITH k("):
            khoa = [(int(a), b.replace("''", "'"), c.replace("''", "'"), d, e)
                    for a, b, c, d, e in _KHOA_RX.findall(sql)]
            return ref_kiem(spec, khoa)
        if sql.startswith("WITH o AS"):
            return []
        a, b = re.findall(r"BETWEEN DATE '([0-9-]+)' AND DATE '([0-9-]+)'", sql)[-1]
        return [dong_sql_ngay(s) for s in spec if a <= s["date"].isoformat() <= b
                and not (s["factory"] == "DJVN1" and s["date"] < D(2026, 6, 1))]
    return run


# ---------------------------------------------------------------- ky vong chung (thuan va SQL)
def _tim(rows, fac, ngay, lc, cs):
    return [r for r in rows if r["nha_may"] == fac and r["ngay"] == ngay and r["line_code"] == lc
            and r["chi_so"] == cs]


def ky_vong(rows, ten):
    """Cac ca theo nhom dau vao tren ket qua xuat (rows da chon)."""
    ca = []

    def c(n, ok):
        ca.append(("%s %s" % (ten, n), bool(ok)))
    one = lambda *k: _tim(rows, *k)  # noqa: E731
    r = one("FAC01", "2026-08-05", "L1", "san_luong")
    c("san luong tang 08-05", len(r) == 1 and r[0]["huong"] == "tăng" and r[0]["gia_tri"] == "400")
    r = one("FAC01", "2026-08-06", "L1", "san_luong")
    c("san luong 0 co lich -> giam (hai chieu)", len(r) == 1 and r[0]["huong"] == "giảm" and r[0]["gia_tri"] == "0")
    r = one("FAC01", "2026-08-07", "L1", "dung_line_phut")
    c("dung line 300 phut", len(r) == 1 and r[0]["gia_tri"] == "300" and r[0]["don_vi"] == "phút")
    c("dung may 600 -> chi dung_may, dung line ngay do khong bao",
      len(one("FAC01", "2026-08-08", "L1", "dung_may_phut")) == 1
      and one("FAC01", "2026-08-08", "L1", "dung_may_phut")[0]["gia_tri"] == "600"
      and not one("FAC01", "2026-08-08", "L1", "dung_line_phut"))
    r = one("FAC01", "2026-08-09", "L1", "loi_lk_lan")
    c("loi LK dem luot (20), khong qty 99999", len(r) == 1 and r[0]["gia_tri"] == "20"
      and r[0]["don_vi"] == "lượt ghi")
    c("ty le loi 0.5 ngay 08-10", [x["gia_tri"] for x in one("FAC01", "2026-08-10", "L1", "ty_le_loi_tp")] == ["0.5"])
    c("out 20 < 30 -> khong ty le 08-11", not one("FAC01", "2026-08-11", "L1", "ty_le_loi_tp"))
    r = one("FAC01", "2026-08-12", "L1", "ty_le_loi_tp")
    c("ty le 2 > 1 giu nguyen + ghi chu", len(r) == 1 and r[0]["gia_tri"] == "2" and "tỷ lệ > 1" in r[0]["ghi_chu"])
    r = one("FAC01", "2026-08-13", "L1", "dung_line_phut")
    c("quet dem khong lich -> ghi chu", len(r) == 1 and "quét đêm" in r[0]["ghi_chu"])
    c("NaN 07-20 / am 07-21 / nghi 07-25 khong co dong",
      not [x for x in rows if x["ngay"] in ("2026-07-20", "2026-07-21", "2026-07-25", "2026-07-26")
           and x["line_code"] == "L1"])
    c("S2 < 10 ngay nen / nen 0: khong dong", not [x for x in rows if x["line_code"] == "=X1"])
    r = one("FAC01", "2026-08-16", "@M", "san_luong")
    c("MAD 0 -> san: 112 khong bao, 160 bao diem 4.05",
      not one("FAC01", "2026-08-15", "@M", "san_luong") and len(r) == 1
      and (r[0]["trung_vi_nen"], r[0]["mad_nen"], r[0]["so_ngay_nen"], r[0]["diem"]) == ("100", "0", "28", "4.05"))
    r = one("DJVN1", "2026-08-20", 'D,"1', "san_luong")
    c("DJVN cung line_id khac nha may: tang 5000, nen rieng", len(r) == 1 and r[0]["gia_tri"] == "5000"
      and N(r[0]["trung_vi_nen"]) < 600)
    c("DJVN thang 06 khong giam (nen khong lan du lieu truoc go-live)",
      not [x for x in rows if x["nha_may"] == "DJVN1" and x["ngay"] < "2026-07-01"])
    r = one("FAC01", "2026-08-04", "L1", "san_luong")
    c("ngay khong lich: khong dung_line, co_lich 'không' neu co dong",
      not one("FAC01", "2026-08-04", "L1", "dung_line_phut")
      and all(x["co_lich"] == "không" and "không có lịch" in x["ghi_chu"] for x in r))
    c("chi chieu tang cho loi / dung", all(x["huong"] == "tăng" for x in rows if x["chi_so"] != "san_luong"))
    c("stt 1..n, xep theo nha may", [x["stt"] for x in rows] == [str(i) for i in range(1, len(rows) + 1)]
      and [x["nha_may"] for x in rows] == sorted((x["nha_may"] for x in rows), key=("FAC01", "DJVN1").index))
    return ca


# ---------------------------------------------------------------- phan thuan
def ca_thuan(bt):
    ca = []

    def c(n, ok):
        ca.append((n, bool(ok)))

    def loi(fn, *a):
        try:
            fn(*a)
        except bt.BatThuongError:
            return True
        except Exception as e:  # loi khac = lot
            print("     (%s: %s)" % (type(e).__name__, e))
            return False
        return False
    # gia tri
    for v in (None, "", "NaN", "Infinity", "-Infinity", "abc", True, N("NaN"), float("nan")):
        c("_so(%r) -> None" % (v,), bt._so(v) is None)
    c("_so('1.5')", bt._so("1.5") == N("1.5"))
    c("trung vi so chan [1,2,3,4] = 2.5", bt.trung_vi([N(4), N(1), N(3), N(2)]) == N("2.5"))
    c("trung vi le", bt.trung_vi([N(5), N(1), N(3)]) == 3 and bt.trung_vi([]) is None)
    r = dong_sql_ngay
    c("out 29 -> khong ty le", bt.gia_tri(r(dong("FAC01", 1, "L", D(2026, 7, 1), out=29, dq=1)), "ty_le_loi_tp") is None)
    c("out 30 -> ty le", bt.gia_tri(r(dong("FAC01", 1, "L", D(2026, 7, 1), out=30, dq=3)), "ty_le_loi_tp") == N("0.1"))
    kl = r(dong("FAC01", 1, "L", D(2026, 7, 1), wm=None, out=100, loss=50))
    c("khong lich: san luong co, dung line khong", bt.gia_tri(kl, "san_luong") == 100
      and bt.gia_tri(kl, "dung_line_phut") is None and bt.co_lich(kl) == "không")
    ng = r(dong("FAC01", 1, "L", D(2026, 7, 1), wm=None, out=0, may=99, lk=5))
    c("ngay nghi: moi chi so None", all(bt.gia_tri(ng, x) is None for x in CS))
    am = r(dong("FAC01", 1, "L", D(2026, 7, 1), loss=-5))
    c("am -> None + dem", bt.gia_tri(am, "dung_line_phut") is None and bt._am(am, "dung_line_phut"))
    c("am out_qty -> khong hoat dong neu khong lich",
      not bt.hoat_dong(r(dong("FAC01", 1, "L", D(2026, 7, 1), wm=None, out=-3))))
    c("dung may / loi LK khong co dong nguon -> 0",
      bt.gia_tri(r(dong("FAC01", 1, "L", D(2026, 7, 1))), "dung_may_phut") == 0
      and bt.gia_tri(r(dong("FAC01", 1, "L", D(2026, 7, 1))), "loi_lk_lan") == 0)
    c("loi LK lay luot, khong qty", bt.gia_tri(r(dong("FAC01", 1, "L", D(2026, 7, 1), lk=3, lk_qty=777)),
                                                "loi_lk_lan") == 3)
    c("chi so la -> loi", loi(bt.gia_tri, r(dong("FAC01", 1, "L", D(2026, 7, 1))), "tong_dung"))
    # nen
    c("nen 9 ngay -> khong cham", bt.cham_mot(N(500), [N(100)] * 9, "san_luong") is None)
    c("nen 10 ngay -> cham", bt.cham_mot(N(500), [N(100)] * 10, "san_luong") is not None)
    c("nen toan 0 -> khong cham", bt.cham_mot(N(50), [N(0)] * 20, "dung_may_phut") is None)
    c("trung vi 0, 4 ngay khac 0 -> khong cham", bt.cham_mot(N(50), [N(0)] * 7 + [N(5)] * 4, "dung_may_phut") is None)
    k = bt.cham_mot(N(50), [N(0)] * 7 + [N(5)] * 5, "dung_may_phut")
    c("trung vi 0, 5 ngay khac 0 -> cham, san 5", k is not None and k[1] == 0
      and k[0] == N(50) / (N("1.4826") * 5))
    k = bt.cham_mot(N(112), [N(100)] * 20, "san_luong")
    c("MAD 0 -> san max(10%% trung vi, san)", k is not None and k[2] == 0 and k[0] == N(12) / (N("1.4826") * 10))
    k = bt.cham_mot(N(10000), [N(1000 + 50 * i) for i in range(20)], "san_luong")
    c("MAD lon hon san -> dung MAD", k is not None and k[0] == (N(10000) - k[1]) / (N("1.4826") * k[2]))
    c("nguong 3.5 dung bang -> bao; san luong giam bao, dung giam khong",
      bt.la_bat_thuong(N("3.5"), "dung_line_phut") and bt.la_bat_thuong(N("-3.6"), "san_luong")
      and not bt.la_bat_thuong(N("-10"), "dung_line_phut") and not bt.la_bat_thuong(N("3.49"), "loi_lk_lan"))
    # ky
    c("thieu ky -> loi", loi(bt.kiem_ky, None, D(2026, 9, 30), HN) and loi(bt.kiem_ky, D(2026, 7, 1), None, HN))
    c("ngay sai dang -> loi", loi(bt.kiem_ky, "2026-13-01", "2026-09-30", HN))
    c("tu > den -> loi", loi(bt.kiem_ky, D(2026, 9, 2), D(2026, 9, 1), HN))
    c("thang mo -> loi", loi(bt.kiem_ky, D(2026, 9, 1), D(2026, 10, 1), HN)
      and loi(bt.kiem_ky, D(2026, 9, 1), D(2026, 9, 30), D(2026, 9, 30)))
    c("thang vua dong -> duoc", bt.kiem_ky("2026-09-01", "2026-09-30", D(2026, 10, 1)) == (D(2026, 9, 1), D(2026, 9, 30)))
    c("truoc go-live DJVN -> loi", loi(bt.kiem_ky, D(2026, 5, 31), D(2026, 7, 31), HN))
    c("ky > 366 ngay -> loi", loi(bt.kiem_ky, D(2026, 6, 1), D(2027, 6, 30), D(2027, 8, 1)))
    s = bt.sql_ngay(D(2026, 7, 1), D(2026, 9, 30))
    c("sql_ngay: cua so tu - 28, loc go-live DJVN", "DATE '2026-06-03'" in s and "DATE '2026-06-01'" in s
      and "DJVN1" in s)
    sk = bt.sql_kiem([(1, "FAC01", "L'1", "2026-08-01", "san_luong")])
    star = re.compile(r"select\s+(distinct\s+)?\*|\w\.\*", re.I)
    c("khong SELECT * trong moi SQL", not any(star.search(x) for x in (s, sk, bt.sql_bo_qua(TU, DEN))))
    c("sql_kiem boc nhay don", "'L''1'" in sk)
    c("sql_kiem chan ky tu dieu khien", loi(bt.sql_kiem, [(1, "FAC01", "L\x001", "2026-08-01", "san_luong")]))
    # tran
    uv = []
    for fac in ("FAC01", "DJVN1"):
        for j, cs in enumerate(CS):
            for i in range(15):
                uv.append({"nha_may": fac, "ngay": "2026-08-%02d" % (i + 1), "line_code": "L%d" % j, "chi_so": cs,
                           "_abs": N(1000 - i - 100 * j)})  # san luong cao nhat -> cham tran 12 truoc
    ch = bt.chon(uv)
    cnt = {}
    for x in ch:
        cnt[x["nha_may"]] = cnt.get(x["nha_may"], 0) + 1
        cnt[(x["nha_may"], x["chi_so"])] = cnt.get((x["nha_may"], x["chi_so"]), 0) + 1
    c("tran 30/NM, 12/NM x chi so, 60 tong", len(ch) == 60 and cnt["FAC01"] == 30 and cnt["DJVN1"] == 30
      and max(v for k, v in cnt.items() if isinstance(k, tuple)) == 12)
    c("tran: |diem| cao giu truoc", all(not (x["chi_so"] == "san_luong" and x["ngay"] > "2026-08-12") for x in ch))
    uv2 = list(uv)
    random.Random(7).shuffle(uv2)
    c("chon on dinh khi dao thu tu", bt.chon(uv2) == ch)
    c("tran tong 60 khi nhieu nha may", len(bt.chon(uv + [dict(u, nha_may="FAC01") for u in uv])) <= 60)
    # CSV
    mau = [{"stt": "1", "nha_may": "DJVN1", "ngay": "2026-08-20", "line_code": 'D,"1', "chi_so": "san_luong",
            "don_vi": "sp", "gia_tri": "5000", "trung_vi_nen": "500", "mad_nen": "10", "so_ngay_nen": "28",
            "diem": "-4.5", "huong": "giảm", "co_lich": "có", "nguon_sql": bt.NGUON["san_luong"],
            "ghi_chu": "a, b; \"c\"", "su_co_that": "", "ghi_chu_chu_sp": "=SUM(A1)"},
           {"stt": "2", "nha_may": "FAC01", "ngay": "2026-08-21", "line_code": "@M", "chi_so": "san_luong",
            "don_vi": "sp", "gia_tri": "1", "trung_vi_nen": "1", "mad_nen": "0", "so_ngay_nen": "10", "diem": "+4",
            "huong": "tăng", "co_lich": "có", "nguon_sql": "x", "ghi_chu": "", "su_co_that": "'co",
            "ghi_chu_chu_sp": "dòng\nhai"}]
    b = bt.csv_bytes(mau)
    h, rr, e = bt.doc_csv_bytes(b)
    c("CSV: BOM, LF, khong CRLF", b.startswith(b"\xef\xbb\xbf") and b"\r\n" not in b and b.endswith(b"\n"))
    c("CSV: doc lai dung moi o (phay, ngoac kep, xuong dong, = @ - + ')", h == bt.COLUMNS and rr == mau and not e)
    c("CSV: dung lai dung byte", bt.csv_bytes(rr) == b)
    c("CSV: o nguy hiem boc \"'\"", b"'=SUM(A1)" in b and b"'-4.5" in b and b"'@M" in b and b"'+4" in b
      and b"''co" in b)
    _h, _r, e = bt.doc_csv_bytes(b[3:])
    c("CSV khong BOM -> loi", any("BOM" in x for x in e))
    _h, _r, e = bt.doc_csv_bytes(bt.csv_bytes([dict(mau[0], line_code="L\x081")]))
    c("CSV ky tu dieu khien -> loi", any("dieu khien" in x for x in e))
    # xuat + kiem bang run gia (tham chieu doc lap)
    spec = du_lieu()
    rows, tk = bt.xuat(run_gia(spec), TU, DEN, HN)
    ca += ky_vong(rows, "thuan:")
    c("thuan: dem am >= 1 (07-21)", tk["am"] >= 1)
    e = bt.kiem_rows(rows, run_gia(spec), HN)
    c("thuan: kiem_rows tham chieu 0 loi %s" % e[:2], e == [])
    ghi = []
    bt.xuat(run_gia(spec, ghi), "2026-06-01", "2026-08-31", HN)
    c("xuat: 2 cau SQL (ngay, bo qua)", len(ghi) == 2)
    ghi = []
    c("xuat thang mo: 0 cau SQL", loi(bt.xuat, run_gia(spec, ghi), TU, D(2026, 10, 2), HN) and ghi == [])

    def sai(n, sua, can):
        rr = [dict(x) for x in rows]
        sua(rr)
        e = bt.kiem_rows(rr, run_gia(spec), HN)
        c("kiem bat: %s (%s)" % (n, e[:1]), any(can in x for x in e))
    i5 = next(i for i, x in enumerate(rows) if x["line_code"] == "L1" and x["ngay"] == "2026-08-05"
              and x["chi_so"] == "san_luong")
    i6 = next(i for i, x in enumerate(rows) if x["line_code"] == "L1" and x["ngay"] == "2026-08-06")
    sai("gia tri +1", lambda rr: rr[i5].update(gia_tri="401"), "gia_tri")
    sai("trung vi", lambda rr: rr[i5].update(trung_vi_nen=str(N(rr[i5]["trung_vi_nen"]) + 1)), "trung_vi_nen")
    sai("MAD", lambda rr: rr[i5].update(mad_nen=str(N(rr[i5]["mad_nen"]) + 1)), "mad_nen")
    sai("so ngay nen", lambda rr: rr[i5].update(so_ngay_nen="27"), "so_ngay_nen")
    sai("diem", lambda rr: rr[i5].update(diem=str(N(rr[i5]["diem"]) + N("0.01"))), "diem")
    sai("huong", lambda rr: rr[i6].update(huong="tăng"), "huong")
    sai("co_lich", lambda rr: rr[i5].update(co_lich="không"), "co_lich")
    sai("ghi_chu", lambda rr: rr[i5].update(ghi_chu="x"), "ghi_chu")
    sai("don_vi", lambda rr: rr[i5].update(don_vi="kg"), "don_vi")
    sai("nguon_sql", lambda rr: rr[i5].update(nguon_sql="x"), "nguon_sql")
    sai("su_co_that la", lambda rr: rr[i5].update(su_co_that="có lẽ"), "su_co_that")
    sai("stt", lambda rr: rr[i5].update(stt="99"), "stt")
    sai("trung khoa", lambda rr: rr.__setitem__(i6, dict(rr[i5], stt=rr[i6]["stt"])), "trung khoa")
    sai("thang mo", lambda rr: rr[i5].update(ngay="2026-10-01"), "chua dong")
    sai("dong khong du nen", lambda rr: rr[i5].update(line_code="=X1", ngay="2026-07-29"), "nen khong du")
    sai("ngay khong hoat dong", lambda rr: rr[i5].update(ngay="2026-07-25"), "khong co gia tri")
    sai("line khong co", lambda rr: rr[i5].update(line_code="ZZ"), "line_id")
    sai("diem duoi nguong", lambda rr: rr[i5].update(ngay="2026-08-03", gia_tri="102"), "nguong")
    sai("vuot tran tong", lambda rr: rr.extend(dict(rr[0], stt=str(len(rr) + k + 1), ngay="2026-08-%02d" % (k % 28 + 1))
                                               for k in range(61)), "tran")
    sai("so kieu VN '400,0'", lambda rr: rr[i5].update(gia_tri="400,0"), "gia_tri")
    sai("ngay hong", lambda rr: rr[i5].update(ngay="2026-02-30"), "ngay")
    sai("line_code rong", lambda rr: rr[i5].update(line_code=""), "line_code")
    e = bt.kiem_rows(rows, run_gia(spec + [dong("FAC01", 9, "L1", D(2026, 8, 1))]), HN)
    c("kiem bat: mot line_code hai line_id (%s)" % e[:1], any("2 line_id" in x for x in e))
    c("kiem: 0 dong -> loi", bt.kiem_rows([], run_gia(spec), HN) != [])
    c("_fmt: -0 -> '0', khong dang mu", bt._fmt(N("-0.001"), 2) == "0" and bt._fmt(N("1E+3"), 2) == "1000")
    rr = [dict(x) for x in rows]
    rr[i5]["su_co_that"] = "Có"
    rr[i6]["su_co_that"] = "không"
    c("su_co_that Có / không hop le", bt.kiem_rows(rr, run_gia(spec), HN) == [])
    # main (run gia, ghi trong mkdtemp)
    t = tempfile.mkdtemp(prefix="sun_b12a_")
    try:
        p = os.path.join(t, "a.csv")
        c("main thieu --tu -> 2", bt.main(["--xuat", p, "--den", "2026-08-31"], run=run_gia(spec), hom_nay=HN) == 2
          and not os.path.exists(p))
        c("main thang mo -> 2", bt.main(["--xuat", p, "--tu", "2026-06-01", "--den", "2026-10-31"],
                                        run=run_gia(spec), hom_nay=HN) == 2 and not os.path.exists(p))
        c("main --xuat -> 0", bt.main(["--xuat", p, "--tu", "2026-06-01", "--den", "2026-08-31"],
                                      run=run_gia(spec), hom_nay=HN) == 0)
        c("main --kiem --tu --den -> 0", bt.main(["--kiem", p, "--tu", "2026-06-01", "--den", "2026-08-31"],
                                                run=run_gia(spec), hom_nay=HN) == 0)
        raw = open(p, "rb").read()
        open(p, "wb").write(raw.replace(b"\n", b"\r\n"))
        c("main --kiem CRLF -> 1 (dung lai khong dung byte)", bt.main(["--kiem", p], run=run_gia(spec),
                                                                     hom_nay=HN) == 1)
        h, rr, _e = bt.doc_csv_bytes(raw)
        open(p, "wb").write(bt.csv_bytes(rr[:-1]))
        c("main --kiem thieu dong so --xuat -> 1", bt.main(["--kiem", p, "--tu", "2026-06-01", "--den", "2026-08-31"],
                                                          run=run_gia(spec), hom_nay=HN) == 1)
        c("main --kiem chi --tu -> 2", _exit(lambda: bt.main(["--kiem", p, "--tu", "2026-06-01"], run=run_gia(spec),
                                                           hom_nay=HN)) == 2)
    finally:
        shutil.rmtree(t)
    return ca


def _exit(fn):
    try:
        return fn()
    except SystemExit as e:
        return e.code


# ---------------------------------------------------------------- phan SQL (container tam)
DDL = """CREATE SCHEMA core;
CREATE TABLE core.facts_daily_line_oee (factory text, line_id bigint, line_code text, date date, work_minutes numeric,
  line_loss_minutes numeric, out_qty numeric, defect_qty_manual numeric, fixed_shifts bigint, overlap boolean,
  night_scan_no_calendar boolean);
CREATE TABLE core.facts_daily_loss (factory text, date date, scope text, is_valid boolean, productivity varchar,
  line_id bigint, line_code varchar, workstation_code varchar, equipment_code varchar, rows bigint, minutes numeric);
CREATE TABLE core.facts_daily_defect (factory text, date date, level text, input_type text, line_id bigint,
  line_code varchar, model_code varchar, symptom_code varchar, part_material_code text, rows bigint, qty numeric,
  scrap_qty numeric);
"""


def _l(v):
    if v is None:
        return "NULL"
    if v == "NaN":
        return "'NaN'::numeric"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, N)):
        return str(v)
    return "'" + str(v).replace("'", "''") + "'"


def sql_nap(spec):
    out = [DDL]
    for s in spec:
        out.append("INSERT INTO core.facts_daily_line_oee VALUES (%s);" % ", ".join(_l(v) for v in (
            s["factory"], s["line_id"], s["line_code"], s["date"].isoformat(), s["work_minutes"],
            s["line_loss_minutes"], s["out_qty"], s["defect_qty_manual"], None, None, s["night_scan_no_calendar"])))
        if s["may"] is not None:
            # chia hai dong: sum phai cong
            for m in (N(s["may"]) / 2, N(s["may"]) - N(s["may"]) / 2):
                out.append("INSERT INTO core.facts_daily_loss VALUES (%s, %s, 'machine', true, 'Y', %s, %s, 'W', 'E', "
                           "1, %s);" % (_l(s["factory"]), _l(s["date"].isoformat()), s["line_id"], _l(s["line_code"]),
                                        m))
        if s["lk"] is not None:
            out.append("INSERT INTO core.facts_daily_defect VALUES (%s, %s, 'part', NULL, %s, %s, 'M', NULL, 'P1', %s, "
                       "%s, 0);" % (_l(s["factory"]), _l(s["date"].isoformat()), s["line_id"], _l(s["line_code"]),
                                    s["lk"], s["lk_qty"] if s["lk_qty"] is not None else 7))
    # nhieu khong duoc vao chi so nao: production scope, machine khong hop le, loi san pham, loi LK line NULL
    out.append("INSERT INTO core.facts_daily_loss VALUES ('FAC01', '2026-08-08', 'production', true, 'Y', 1, 'L1', "
               "'W', 'E', 1, 700), ('FAC01', '2026-08-01', 'machine', false, 'Y', 1, 'L1', 'W', 'E', 1, 500);")
    out.append("INSERT INTO core.facts_daily_defect VALUES ('FAC01', '2026-08-02', 'product', 'MANUAL', 1, 'L1', 'M', "
               "'S', NULL, 50, 50, 0), ('DJVN1', '2026-08-02', 'part', NULL, NULL, NULL, 'M', NULL, 'P2', 3, 9, 0);")
    return "\n".join(out) + "\n"


def ca_sql(bt, exec_cmd):
    ca = []

    def c(n, ok):
        ca.append(("sql: " + n, bool(ok)))
    old = os.environ.get(bt.CORE_EXEC_ENV)
    os.environ[bt.CORE_EXEC_ENV] = exec_cmd
    try:
        spec = du_lieu()
        rows, tk = bt.xuat(bt.run_psql, TU, DEN, HN)
        ca += [("sql: " + n, ok) for n, ok in ky_vong(rows, "")]
        e = bt.kiem_rows(rows, bt.run_psql, HN)
        c("kiem_rows (percentile_cont) 0 loi %s" % e[:2], e == [])
        bq = {(x["factory"], x["chi_so"]): x for x in tk["bo_qua"]}
        c("bo qua: dung may ngay nghi FAC01 07-25 (999)", ("FAC01", "dung_may_phut") in bq
          and N(bq[("FAC01", "dung_may_phut")]["tong"]) == 999)
        c("bo qua: loi LK line NULL DJVN 3 luot", N(bq.get(("DJVN1", "loi_lk_line_null"), {}).get("tong", 0)) == 3)
        # moi (line, ngay, chi so) trong ky: Python (cham_mot) vs SQL (percentile_cont)
        sdong = bt.run_psql(bt.sql_ngay(TU, DEN))
        theo = {}
        for r in sdong:
            theo.setdefault((r["factory"], r["line_code"]), {})[D.fromisoformat(r["date"])] = r
        khoa, py = [], {}
        for (fac, lc), days in sorted(theo.items()):
            for d in sorted(days):
                if not TU <= d <= DEN:
                    continue
                for cs in CS:
                    x = bt.gia_tri(days[d], cs)
                    nen = [v for k in range(1, 29) for v in [bt.gia_tri(days[d - dt.timedelta(days=k)], cs)
                                                              if d - dt.timedelta(days=k) in days else None]
                           if v is not None]
                    khoa.append((len(khoa) + 1, fac, lc, d.isoformat(), cs))
                    py[len(khoa)] = (x, nen)
        kq = {int(x["stt"]): x for x in bt.run_psql(bt.sql_kiem(khoa))}
        lech, chan = [], 0
        for stt, (x, nen) in py.items():
            s = kq.get(stt)
            sx = bt._so(s["gia_tri"]) if s else None
            ok = s is not None and (x is None) == (sx is None) and (x is None or abs(x - sx) < N("1e-9"))
            if ok and x is not None:
                ok = int(s["n"]) == len(nen)
                if nen:
                    med = bt.trung_vi(nen)
                    mad = bt.trung_vi([abs(v - med) for v in nen])
                    ok = ok and abs(med - bt._so(s["med"])) < N("1e-6") and abs(mad - bt._so(s["mad"])) < N("1e-6")
                    chan += len(nen) % 2 == 0 and med not in nen
            if not ok:
                lech.append(khoa[stt - 1])
        c("Python == SQL tren %d khoa (lech %d: %s)" % (len(py), len(lech), lech[:2]), not lech and len(py) > 1000)
        c("co khoa trung vi so chan (trung binh 2 phan tu): %d" % chan, chan > 0)
        t = tempfile.mkdtemp(prefix="sun_b12a_")
        try:
            p = os.path.join(t, "b.csv")
            c("main --xuat qua psql -> 0", bt.main(["--xuat", p, "--tu", "2026-06-01", "--den", "2026-08-31"],
                                                   hom_nay=HN) == 0)
            c("main --kiem --tu --den qua psql -> 0", bt.main(["--kiem", p, "--tu", "2026-06-01", "--den",
                                                               "2026-08-31"], hom_nay=HN) == 0)
            raw = open(p, "rb").read()
            m = re.search(rb",L1,san_luong,sp,400,", raw)
            open(p, "wb").write(raw.replace(b",L1,san_luong,sp,400,", b",L1,san_luong,sp,401,"))
            c("main --kiem sua so -> 1", m is not None and bt.main(["--kiem", p], hom_nay=HN) == 1)
        finally:
            shutil.rmtree(t)
    finally:
        if old is None:
            os.environ.pop(bt.CORE_EXEC_ENV, None)
        else:
            os.environ[bt.CORE_EXEC_ENV] = old
    return ca


def kiem_tat_ca(bt, exec_cmd=None):
    ca = ca_thuan(bt)
    if exec_cmd:
        ca += ca_sql(bt, exec_cmd)
    return ca


# ---------------------------------------------------------------- dot bien
DOT_BIEN = [
    ("bo san MAD", "thang = MAD_K * max(mad, MAD_TUONG_DOI * med, SAN[cs])\n    return",
     "thang = MAD_K * max(mad, MAD_TUONG_DOI * med)\n    return"),
    ("nen < 10 van cham", "len(nen) < NEN_MIN", "len(nen) < 1"),
    ("nen 0 van cham", "if not (med > 0 or sum(1 for v in nen if v != 0) >= NEN_KHAC0_MIN):\n        return None",
     "if False:\n        return None"),
    ("ngay khong hoat dong vao nen", "    if not hoat_dong(r):\n        return None\n    oq",
     "    if False:\n        return None\n    oq"),
    ("ty le khong can out >= 30", "x = dq / oq if oq is not None and oq >= OUT_MIN", "x = dq / oq if oq is not None and oq > 0"),
    ("loi LK cong qty (SQL xuat)", "CASE WHEN count(rows) = count(*) THEN sum(rows) END AS lan\n           FROM {v}.facts_daily_defect\n",
     "CASE WHEN count(rows) = count(*) THEN sum(qty) END AS lan\n           FROM {v}.facts_daily_defect\n"),
    ("cong hai scope dung (SQL xuat)", "WHERE scope = 'machine' AND is_valid AND date BETWEEN DATE '{a}' AND DATE '{b}' AND line_id",
     "WHERE is_valid AND date BETWEEN DATE '{a}' AND DATE '{b}' AND line_id"),
    ("bo loc go-live SQL", "    return \" AND \".join(parts) or \"TRUE\"", "    return \"TRUE\""),
    ("bo chan go-live o ky", "if g and d0 < datetime.date.fromisoformat(g):", "if False:"),
    ("nhan thang mo", "if not gio_vn.thang_da_qua(\"%04d-%02d\" % (d1.year, d1.month), hn):", "if False:"),
    ("san luong mot chieu", "HAI_CHIEU = (\"san_luong\",)", "HAI_CHIEU = ()"),
    ("trung vi chan lay phan tu tren", "(s[n // 2 - 1] + s[n // 2]) / 2", "s[n // 2]"),
    ("bo tran NM x chi so", "or nmcs.get(k, 0) >= TRAN_NM_CS", "or False"),
    ("CSV khong BOM", "return codecs.BOM_UTF8 + buf.getvalue()", "return buf.getvalue()"),
    ("CSV CRLF", "lineterminator=\"\\n\"", "lineterminator=\"\\r\\n\""),
    ("khong boc o", "w.writerow([boc_o(r.get(c, \"\")) for c in COLUMNS])", "w.writerow([r.get(c, \"\") for c in COLUMNS])"),
    ("kiem bo so gia tri", "if not _gan(r.get(\"gia_tri\"), x, le):", "if False:"),
    ("kiem bo su_co_that", "not in SU_CO_HOP_LE", "not in (_bo_dau(r.get(\"su_co_that\", \"\")),)"),
    ("am vao nen", "return x if x is not None and x >= 0 else None", "return x"),
    ("NaN vao nen (SQL kiem)", "WHERE x.v IS NOT NULL AND x.v >= 0 AND x.v <> 'NaN'::numeric",
     "WHERE x.v IS NOT NULL AND x.v >= 0"),
    ("kiem bo so trung vi", "if not _gan(r.get(\"trung_vi_nen\"), med, le):", "if False:"),
    ("kiem bo dung lai byte", "if lai != raw:", "if False:"),
]


def nap_dot_bien(cu, moi):
    src = open(SRC_PATH, encoding="utf-8").read()
    if cu not in src:
        return None
    mod = types.ModuleType("bat_thuong_dot_bien")
    mod.__file__ = SRC_PATH
    exec(compile(src.replace(cu, moi, 1), SRC_PATH, "exec"), mod.__dict__)
    return mod


def main():
    import logging
    logging.disable(logging.CRITICAL)  # main() cua module bat log INFO; test chi can ma thoat
    tong, sai = 0, 0
    cname = exec_cmd = None
    if docker_ok():
        cname = "sun_test_" + secrets.token_hex(4)
        r = sh(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw",
                "-e", "POSTGRES_PASSWORD=" + secrets.token_hex(12), "-e", "POSTGRES_DB=sun_dw", IMAGE])
        if r.returncode != 0 or not wait_container(cname):
            print("SAI  khong chay duoc container tam %s: %s" % (cname, r.stderr.strip()[-200:]))
            sai += 1
            tong += 1
        else:
            p = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", "sun_dw", "-X", "-q",
                    "-v", "ON_ERROR_STOP=1", "-f", "-"], stdin=None, input=sql_nap(du_lieu()))
            if p.returncode != 0:
                print("SAI  nap du lieu gia: %s" % p.stderr.strip()[-300:])
                sai += 1
                tong += 1
            else:
                exec_cmd = "docker exec -i %s psql -U sun_dw -d sun_dw" % cname
    else:
        print("BO QUA phan SQL — khong co docker (hoac khong co image %s)" % IMAGE)
    try:
        for ten, ok in kiem_tat_ca(goc, exec_cmd):
            tong += 1
            if not ok:
                sai += 1
                print("SAI  " + ten)
        for ten, cu, moi in DOT_BIEN:
            tong += 1
            mod = nap_dot_bien(cu, moi)
            if mod is None:
                sai += 1
                print("SAI  dot bien '%s': khong tim thay doan ma de sua (ma da doi?)" % ten)
                continue
            try:
                do = [t for t, ok in kiem_tat_ca(mod, exec_cmd) if not ok]
            except Exception as e:  # dot bien lam vo bo kiem cung la bi bat
                do = ["%s: %s" % (type(e).__name__, e)]
            if not do:
                sai += 1
                print("SAI  dot bien '%s' SONG SOT — bo kiem khong bat" % ten)
    finally:
        if cname:
            sh(["docker", "rm", "-f", "-v", cname])
    print("%d/%d ca dung" % (tong - sai, tong))
    print("DAT — 0 loi" if not sai else "HONG — %d loi" % sai)
    return 1 if sai else 0


if __name__ == "__main__":
    sys.exit(main())
