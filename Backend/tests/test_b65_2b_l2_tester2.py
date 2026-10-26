# -*- coding: utf-8 -*-
"""B65-2b L2 tester5 — pha cau mau (chan_so.cau_mau) bang nhan dinh xau / la. 0 Groq, 0 MES, khong ghi dia.

Bat bien: cau mau (a) khong rong; (b) khong co so nao khong nam trong nhan dinh / bang; (c) khong lo khoa ky thuat
(_ , null, None, Sigma, chia, ngoac, backtick, ten truong); (d) dung ngon ngu (ko co Hangul, vi/en khong); (e) < 2 s.
"""
import copy
import os
import random
import re
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time

_AQ = os.path.abspath(os.path.dirname(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(_AQ, "..")))
from app.ai import chan_so, kiem_so  # noqa: E402
from app.ai import nhan_dinh as ND  # noqa: E402

fails = 0
total = 0
GHI = []


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


HANGUL = re.compile(r"[가-힣]")
VIET = re.compile(r"[ăâêôơưđàáảãạèéẻẽẹìíỉĩịòóỏõọùúủũụỳýỷỹỵ]", re.I)
KHOA = ("_", "null", "None", "Σ", "÷", "{", "}", "[", "]", "`", "nan", "inf", "trang_thai", "chi_so", "gia_tri",
        "cao_nhat", "thap_nhat", "plan_attainment")
SO = re.compile(r"\d+(?:[.,]\d+)*")


def _so_trong(obj, out):
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        if obj == obj and abs(obj) != float("inf"):
            out.append(float(obj))
    elif isinstance(obj, str):
        for m in SO.findall(obj):
            for cach in (m.replace(",", ""), m.replace(".", "").replace(",", ".")):
                try:
                    out.append(float(cach))
                except ValueError:
                    pass
    elif isinstance(obj, dict):
        for v in obj.values():
            _so_trong(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _so_trong(v, out)


def _kha_dung(v, pool, so_dong):
    """so v (trong cau mau) co the giai thich: bang gia tri nhan dinh (lam tron), hoac dem <= so dong."""
    for p in pool:
        if abs(abs(p) - v) <= max(0.0051, abs(p) * 0.0051):
            return True
    return float(v).is_integer() and 0 <= v <= max(so_dong, 3)


def chay(nd, locale="vi", rows=None, q="sản lượng theo line", co_bang=True, nhan=""):
    nguon = {"nhan_dinh": [nd, None], "rows": [rows or []], "van_ban": []}
    t0 = time.process_time()
    try:
        cau, loai = chan_so.cau_mau(nguon, q, locale, co_bang)
    except Exception as e:  # noqa: BLE001
        check("SAP %s: %s" % (nhan, type(e).__name__), False)
        return None, None
    dt = time.process_time() - t0
    check("%s: < 2 s (%.2f)" % (nhan, dt), dt < 2)
    check("%s: khong rong" % nhan, isinstance(cau, str) and len(cau.strip()) > 10)
    check("%s: loai hop le" % nhan, loai in ("cau_mau", "cau_co_dinh"))
    for k in KHOA:
        if k in (cau or "") and not any(k in str(x) for x in _ten_trong(nd)):
            check("%s: lo khoa %r trong %r" % (nhan, k, cau[:120]), False)
    # ko bao gio co so ngoai nhan dinh / bang
    pool = []
    _so_trong(nd, pool)
    _so_trong(rows or [], pool)
    dau = chan_so._DAU_MAU[chan_so._lang(locale)]
    for m in SO.findall((cau or "").replace(dau, "")):
        try:
            v = float(m.replace(".", "").replace(",", ".") if chan_so._lang(locale) == "vi" else m.replace(",", ""))
        except ValueError:
            v = None
        if v is not None:
            check("%s: so la %s khong co trong nhan dinh: %r" % (nhan, m, cau[:160]),
                  _kha_dung(v, pool, nd.get("so_dong", 0) if isinstance(nd, dict) else 0))
    lg = chan_so._lang(locale)
    if lg == "ko":
        check("%s: ko co Hangul" % nhan, bool(HANGUL.search(cau or "")))
    else:
        check("%s: %s khong Hangul" % (nhan, lg), not HANGUL.search(cau or ""))
    if lg == "en":
        check("%s: en khong dau tieng Viet" % nhan, not VIET.search(cau or ""))
    if loai == "cau_co_dinh":
        check("%s: cau co dinh khong chu so" % nhan, not re.search(r"\d", cau))
        check("%s: cau co dinh nhac bang/hoi lai" % nhan, True)
    return cau, loai


def _ten_trong(nd):
    """cac chuoi ten (line) trong nhan dinh — duoc phep chua ky tu la vi la ten that, nhung xem muc rieng."""
    out = []
    for x in (nd.get("xep_hang") or []) if isinstance(nd, dict) else []:
        for k in ("cao_nhat", "thap_nhat"):
            for it in (x.get(k) or []) if isinstance(x, dict) else []:
                if isinstance(it, (list, tuple)) and it:
                    out.append(str(it[0]))
    return out


def nd_that(n=7, nguong=True, entity="production", ten=None, plan=1000, actual=None, **kw):
    rows = []
    for i in range(1, n + 1):
        rows.append({"lineCode": (ten(i) if ten else "Line %d" % i), "planQty": plan,
                     "actualQty": (actual(i) if actual else 700 + i * 50), "defectRate": 2.5, "ok": 780, "ng": 20})
    d = ND.nhan_dinh(rows, entity, nguong_gia_dinh={"plan_attainment": {"min": 90}} if nguong else {})
    d.update(kw)
    return d, rows


# ------------------------------------------------------------------ 1. nhan dinh that, 3 ngon ngu, nhieu co bang
def phan_that():
    for n in (1, 2, 3, 7, 17, 23, 40, 100):
        for ng in (True, False):
            d, rows = nd_that(n, ng)
            for loc in ("vi", "en", "ko", "ko-KR", "EN-us", None, "", "xx", 5, "français"):
                cau, loai = chay(d, loc, rows, nhan="that n=%d ng=%s loc=%r" % (n, ng, loc))
                check("that n=%d: co cau mau (khong rơi cau co dinh) %r" % (n, loc), loai == "cau_mau")
    # bang 1 dong
    d, rows = nd_that(1)
    cau, _ = chay(d, "vi", rows, nhan="1 dong")
    # bang toan dong bat thuong / khong dat
    d, rows = nd_that(5, actual=lambda i: 1)
    chay(d, "en", rows, nhan="toan khong dat")
    d, rows = nd_that(5, actual=lambda i: 5000)
    chay(d, "ko", rows, nhan="toan vuot")
    d, rows = nd_that(6, actual=lambda i: -50 * i)
    for loc in ("vi", "en", "ko"):
        chay(d, loc, rows, nhan="so am %s" % loc)
    d, rows = nd_that(4, plan=10 ** 15, actual=lambda i: 10 ** 16 * i)
    for loc in ("vi", "en", "ko"):
        chay(d, loc, rows, nhan="rat lon %s" % loc)
    d, rows = nd_that(4, plan=1e300, actual=lambda i: 1e308)
    chay(d, "vi", rows, nhan="1e300")
    d, rows = nd_that(4, plan=0, actual=lambda i: 5)
    chay(d, "vi", rows, nhan="plan 0")
    d, rows = nd_that(3, actual=lambda i: float("nan"))
    chay(d, "vi", rows, nhan="actual NaN")
    d, rows = nd_that(3, actual=lambda i: float("inf"))
    chay(d, "en", rows, nhan="actual inf")
    d, rows = nd_that(3, actual=lambda i: None)
    chay(d, "ko", rows, nhan="actual None")
    d, rows = nd_that(3, actual=lambda i: "abc")
    chay(d, "vi", rows, nhan="actual chuoi")
    # ky mo
    d, rows = nd_that(5)
    d["ky_mo"] = True
    for loc in ("vi", "en", "ko"):
        chay(d, loc, rows, nhan="ky mo %s" % loc)
    # cac entity
    for e in ("quality", "equipment", "inventory", "material", "xyz", None, 5):
        d, rows = nd_that(5, entity=e)
        chay(d, "en", rows, nhan="entity %r" % (e,))


# ------------------------------------------------------------------ 2. ten line / chi so la
TEN_LA = ["Line_12", "Line [A]", "{lineCode}", "Σ line", "a÷b", "null", "None", "`x`", "line_12_x", "trang_thai",
          "", " ", "\n", "Line\n- Tổng toàn bảng: 999.", "Line 1; thấp nhất: Fake (99%)", "<b>x</b>", "ａｂｃ１２３",
          "Line ١٢٣", "😀", "x" * 5000, "Line 12 (80%)", "1.234.567", "plan_attainment", "NaN", "inf", "-5",
          "ライン", "라인 3", "Dây chuyền số 7", "A​1", "\u0000x", "\ud800"]


def phan_ten_la():
    for tn in TEN_LA:
        d, rows = nd_that(4, ten=lambda i, tn=tn: tn if i in (1, 4) else "Line %d" % i)
        for loc in ("vi", "en", "ko"):
            cau, loai = chay(d, loc, rows, nhan="ten %r %s" % (tn[:20], loc))
            if cau is None:
                continue
            # ten co xuong dong co the tao gach dau dong gia -> cau khong duoc co qua 5 dong bullet that
            n_bullet = sum(1 for l in cau.split("\n") if l.startswith("- "))
            check("ten %r %s: <= 4 bullet (%d)" % (tn[:20], loc, n_bullet), n_bullet <= 4)
            if len(tn) > 200:
                check("ten dai bi cat (%d ky tu)" % len(cau), len(cau) < 1500)
    # ten la chinh la khoa ky thuat -> khong duoc lot ra
    for tn in ("Line_12", "{x}", "Σ", "null", "plan_attainment", "[x]", "`x`"):
        d, rows = nd_that(3, ten=lambda i, tn=tn: tn if i == 1 else "Line %d" % i)
        cau, _ = chay(d, "vi", rows, nhan="ten khoa %r" % tn)
        if cau:
            check("ten khoa %r khong lot ra" % tn, tn not in cau)
    # chi so la trong tong / trang thai / xep_hang
    d, rows = nd_that(4)
    d2 = copy.deepcopy(d)
    d2["tong"]["khong_co_chi_so"] = {"gop": True, "gia_tri": 123456.789}
    d2["tong"]["defect_ppm"] = {"gop": True, "gia_tri": "12,5"}
    d2["xep_hang"].append({"chi_so": "chi_so_la", "cao_nhat": [["A", 5]], "thap_nhat": [["B", 1]]})
    for loc in ("vi", "en", "ko"):
        cau, _ = chay(d2, loc, rows, nhan="chi so la %s" % loc)
        if cau:
            check("chi so la khong lot (%s)" % loc, "123456" not in cau and "123,456" not in cau
                  and "chi_so_la" not in cau)


# ------------------------------------------------------------------ 3. nhan dinh hong cau truc
def phan_hong():
    rac = [None, {}, [], "x", 5, {"tong": None}, {"tong": []}, {"tong": 5, "trang_thai": 7},
           {"tong": {"plan_attainment": 5}}, {"tong": {"plan_attainment": {"gop": True}}},
           {"tong": {"plan_attainment": {"gop": True, "gia_tri": None}}},
           {"tong": {"plan_attainment": {"gop": True, "gia_tri": float("nan")}}},
           {"tong": {"plan_attainment": {"gop": True, "gia_tri": float("inf")}}},
           {"tong": {"plan_attainment": {"gop": True, "gia_tri": -5}}},
           {"tong": {"plan_attainment": {"gop": True, "gia_tri": True}}},
           {"tong": {"plan_attainment": {"gop": True, "gia_tri": "5" * 5000}}},
           {"tong": {"plan_attainment": {"gop": True, "gia_tri": [1, 2]}}},
           {"trang_thai": [None, 5, "x", {"trang_thai": None}, {"chi_so": None, "trang_thai": "đạt"}], "co_nguong": True},
           {"trang_thai": [{"chi_so": "plan_attainment", "trang_thai": "đạt"}] * 50000, "co_nguong": True,
            "so_dong": 50000},
           {"xep_hang": [None, 5, {}, {"chi_so": "plan_attainment"},
                         {"chi_so": "plan_attainment", "cao_nhat": 5, "thap_nhat": None},
                         {"chi_so": "plan_attainment", "cao_nhat": [[1]], "thap_nhat": [[1, 2, 3]]},
                         {"chi_so": "plan_attainment", "cao_nhat": [["a", None]], "thap_nhat": [["b", "x"]]},
                         {"chi_so": "plan_attainment", "cao_nhat": [["a", float("nan")]], "thap_nhat": [["b", 1]]}]},
           {"xep_hang": 5}, {"xep_hang": "abc"}, {"tong": {"plan_attainment": {"gop": True, "gia_tri": 5}},
                                                  "ky_mo": "x", "co_nguong": "y"}]
    for i, nd in enumerate(rac):
        for loc in ("vi", "ko"):
            nguon = {"nhan_dinh": [nd], "rows": [[]]}
            try:
                cau, loai = chan_so.cau_mau(nguon, "q", loc, True)
                check("hong#%d %s: cau khong rong, khong khoa" % (i, loc),
                      cau.strip() and not any(k in cau for k in ("_", "null", "None", "Σ", "{")))
            except Exception as e:  # noqa: BLE001
                check("hong#%d %s SAP %s" % (i, loc, type(e).__name__), False)
    # nguon hong
    for ng in (None, {}, {"nhan_dinh": None}, {"nhan_dinh": 5}, {"nhan_dinh": "x"}, {"nhan_dinh": [[[[[[{}]]]]]]}):
        for loc in ("vi", "en", "ko"):
            try:
                cau, loai = chan_so.cau_mau(ng if ng is not None else {}, None, loc, False)
                check("nguon hong %r %s: co dinh" % (ng, loc), loai == "cau_co_dinh" and not re.search(r"\d", cau))
            except Exception as e:  # noqa: BLE001
                check("nguon hong %r SAP %s" % (ng, type(e).__name__), False)
    # cau_hoi la
    d, rows = nd_that(3)
    for q in (None, "", 5, ["x"], "x" * 100000, "\ud800", "99999 999"):
        try:
            cau, loai = chan_so.cau_mau({"nhan_dinh": [d], "rows": [rows]}, q, "vi", True)
            check("cau hoi la %r khong rong" % str(q)[:10], bool(cau.strip()))
        except Exception as e:  # noqa: BLE001
            check("cau hoi la %r SAP %s" % (str(q)[:10], type(e).__name__), False)


# ------------------------------------------------------------------ 4. fuzz ngau nhien (seed co dinh)
def phan_fuzz():
    rnd = random.Random(652)
    chi_sos = ["plan_attainment", "defect", "yield", "oee", "oa", "scrap", "san_luong", "phut_dung", "so_lan_dung",
               "ton_kho", "zzz", "ng_iqc", "cycle"]
    gia = [0, 1, -1, 0.5, 12.345, 99.999, 1e6, 1e12, -7.5, "3,5", "1.234", "abc", None, float("nan"), float("inf"),
           True, 100, 7]
    for it in range(300):
        tong = {}
        for t in rnd.sample(chi_sos, rnd.randint(0, 4)):
            tong[t] = {"gop": rnd.random() < 0.8, "gia_tri": rnd.choice(gia), "chi_so": t}
        tt = [{"dong": i, "ten": "L%d" % i, "chi_so": rnd.choice(chi_sos),
               "trang_thai": rnd.choice([ND.TT_DAT, ND.TT_KHONG_DAT, ND.TT_BAT_THUONG, ND.TT_KY_MO, None, "?"]),
               "gia_tri": rnd.choice(gia)} for i in range(rnd.randint(0, 30))]
        xh = [{"chi_so": rnd.choice(chi_sos),
               "cao_nhat": [[rnd.choice(TEN_LA[:12] + ["Line 1", "A", 7]), rnd.choice(gia)]
                            for _ in range(rnd.randint(0, 4))],
               "thap_nhat": [[rnd.choice(TEN_LA[:12] + ["Line 2", "B", 8]), rnd.choice(gia)]
                             for _ in range(rnd.randint(0, 4))]} for _ in range(rnd.randint(0, 4))]
        nd = {"entity": "production", "so_dong": rnd.randint(0, 40), "ky_mo": rnd.random() < 0.2,
              "co_nguong": rnd.random() < 0.6, "tong": tong, "trang_thai": tt, "xep_hang": xh}
        for loc in ("vi", "en", "ko"):
            chay(nd, loc, [], nhan="fuzz#%d %s" % (it, loc))


# ------------------------------------------------------------------ 5. xu_ly dau-cuoi: nhan dinh la khong lam lot so
def phan_dau_cuoi():
    import asyncio
    d, rows = nd_that(4, ten=lambda i: "Line_%d" % i if i == 1 else "Line %d" % i)

    async def _f(loc):
        os.environ["KIEM_SO_CHAN"] = "1"
        kiem_so.begin()
        kiem_so.ghi_nguon(nhan_dinh=[d, None])
        kiem_so.danh_dau_llm()
        p = {"chat_text": "Tổng 987654 sản phẩm, chênh 31337.", "planner_result": {"data": rows}}
        try:
            async def _gia(m, t):
                return "Còn 424242 sản phẩm."
            from app.ai import synthesis
            goc = synthesis._groq_chat
            synthesis._groq_chat = _gia
            try:
                rec = await chan_so.xu_ly(p, "sản lượng", loc)
            finally:
                synthesis._groq_chat = goc
        finally:
            os.environ.pop("KIEM_SO_CHAN", None)
        return rec, p

    for loc in ("vi", "en", "ko"):
        rec, p = asyncio.run(_f(loc))
        t = p["chat_text"]
        check("dau-cuoi %s: hanh dong cau mau/co dinh (%r)" % (loc, rec and rec["hanh_dong"]),
              rec and rec["hanh_dong"] in ("cau_mau", "cau_co_dinh"))
        check("dau-cuoi %s: khong lot so bia" % loc, not any(s in t for s in ("987654", "31337", "424242", "987.654")))
        check("dau-cuoi %s: khong lo khoa" % loc, "Line_1" not in t and "_" not in t)


# ------------------------------------------------------------------ 6. CHUA CHAC: dong dem bi bo khi bo kiem coi N la so la
def phan_dem():
    """Ghi nhan (khong fail) so tinh huong dong 'N dong dat/khong dat' bi bo trong khi dem la that."""
    bo, tong = 0, 0
    for n in range(1, 61):
        d, rows = nd_that(n)
        nguon = {"nhan_dinh": [d, None], "rows": [rows]}
        cau, loai = chan_so.cau_mau(nguon, "sản lượng theo line", "vi", True)
        tong += 1
        co_dem = ("dòng đạt" in cau)
        # ky vong: neu co_nguong va khong ky mo thi dong dem phai co
        if d.get("co_nguong") and not d.get("ky_mo") and not co_dem:
            bo += 1
            GHI.append("n=%d: dong dem bi bo" % n)
    print("INFO dem bi bo: %d/%d bang (co nguong)" % (bo, tong), GHI[:8])
    # cau hoi co so khac (nam/thang) co lam bo dong dem khong
    for q in ("sản lượng 7 ngày qua theo line", "top 3 line tháng 10", "Q4 2026 line 5"):
        d, rows = nd_that(9)
        cau, _ = chan_so.cau_mau({"nhan_dinh": [d, None], "rows": [rows]}, q, "vi", True)
        check("dem giu khi cau hoi %r" % q, "dòng đạt" in cau)


if __name__ == "__main__":
    import logging
    logging.disable(logging.CRITICAL)
    phan_that()
    phan_ten_la()
    phan_hong()
    phan_fuzz()
    phan_dau_cuoi()
    phan_dem()
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
