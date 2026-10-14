# -*- coding: utf-8 -*-
"""B65-4b luot 1 — "dang chay hom qua", token MES khi about_result roi xuong planner, du phong bang cu co nhan dinh.

Hom nay co dinh 13/10/2026 (cho _keep_user_central_time / _khop_ky). 0 Groq, 0 MES, 0 Redis / DB that.
  B. "Liet ke PO dang chay hom qua/hom nay" x LLM viet lai ("thang 1/2026" / bo cum / chep dung): ky giu dung
     (hom qua = 12/10) — tren _keep_user_central_time rieng le VA ca chuoi bo gac nhu /analyze. Cau chi co "now"
     ("TMS dang chay may line") / rong / ky tu an / chi "dang" / chi "nay": _khop_ky giong het ban a2bc113.
  C. Qua /analyze (harness test_dinh_tuyen_chung): about_result + _tra_loi_bang_cu None + thieu token -> 502
     mes_missing_access_token, 0 luot MES, 0 planner; co token -> xuong planner; chat thieu token -> 200.
     Groq ban (LLM rong) + con bang -> chat_text co BAN NHAN DINH do ma tinh (nhan_dinh B65-1), khong 5xx.
  D. Grep gac: `_thieu_token(` co o ca 2 cho goi.

Chay:  python tests/test_b65_4b.py   (tu thu muc Backend).
"""
import io as _io
import os
import re
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
CUT = SRC.index("logging.disable(logging.NOTSET)")
NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:CUT], "test_dinh_tuyen_chung(phan dau)", "exec"), NS)  # noqa: S102

install = NS["install"]
restore = NS["restore"]
ask = NS["ask"]
TestClient = NS["TestClient"]
appmod = NS["appmod"]
Planner = NS["Planner"]
Dem = NS["Dem"]
NC_SX = NS["NC_SX"]
TIN_2 = NS["TIN_2"]
te = NS["te"]
llm_router = NS["llm_router"]
synthesis = NS["synthesis"]

TODAY = date(2026, 10, 13)
fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def _khop_ky_a2bc113(cau, ky, today):
    """Ban _khop_ky dong bang o a2bc113 — cau khong co moc khac "now" phai cho cung ket qua."""
    f = te.find(cau, today)
    if not f or (f["from"], f["to"]) != (ky["from"], ky["to"]):
        return False
    for x in te.hieu_thoi_gian(cau, today):
        if x["loai"] == "hoi_lai":
            return False
        if x["loai"] == "moc" and (x["from"], x["to"]) not in ((ky["from"], ky["to"]), (ky["to"], ky["to"])):
            return False
    return True


def _chuoi(o, r):
    """Thu tu bo gac nhu /analyze (app.py sau rewriter)."""
    e = appmod._keep_user_factory(o, r)
    e = appmod._keep_user_time(o, e)
    e = appmod._keep_user_period(o, e)
    e = appmod._keep_user_dates(o, e)
    return appmod._keep_user_central_time(o, e, TODAY)


def _ky(cau):
    f = te.find(cau, TODAY)
    return (f["from"], f["to"]) if f else None


def phan_b():
    for goc, ky in (("Liệt kê PO đang chạy hôm qua", ("2026-10-12", "2026-10-12")),
                    ("Liệt kê PO đang chạy hôm nay", ("2026-10-13", "2026-10-13")),
                    ("liet ke PO dang chay hom qua", ("2026-10-12", "2026-10-12")),
                    ("Liệt kê PO đang chạy hôm qua, nhà máy TMS", ("2026-10-12", "2026-10-12"))):
        check("B0 cau goc %r doc ra ky %s" % (goc, ky), _ky(goc) == ky)
        o = te.find(goc, TODAY)
        check("B1 _khop_ky(cau goc) True — 'dang' khong la ky thu hai: %r" % goc,
              appmod._khop_ky(goc, o, TODAY) is True)
        for rw in (goc.replace("hôm qua", "tháng 1/2026").replace("hôm nay", "tháng 1/2026")
                   .replace("hom qua", "tháng 1/2026"),
                   re.sub(r"\s*(hôm qua|hôm nay|hom qua)", "", goc),
                   goc):
            for ten, f in (("rieng", lambda o_, r_: appmod._keep_user_central_time(o_, r_, TODAY)),
                           ("chuoi", _chuoi)):
                try:
                    kq = f(goc, rw)
                except Exception as e:  # noqa: BLE001
                    kq = "LOI %s" % type(e).__name__
                check("B2 %s %r <- LLM %r -> %r giu ky %s" % (ten, goc, rw, kq, ky), _ky(kq) == ky)
                if "tháng 1/2026" in rw:
                    check("B3 %s khong con 'thang 1/2026': %r" % (ten, kq), "tháng 1/2026" not in kq)
                if "hôm qua" in goc and ten == "rieng":
                    check("B4 rieng giu nguyen cum 'hom qua': %r" % kq, "hôm qua" in kq)
    # cau co ca "now" lan ky khac trong cau LLM: "dang" khong lam hong khop
    o = te.find("Liệt kê PO đang chạy hôm qua", TODAY)
    check("B5 cau LLM 'dang chay ... hom qua' khop", appmod._khop_ky("PO nào đang chạy hôm qua", o, TODAY))
    check("B6 cau LLM con ky khac that (thang 8/2026) -> khong khop",
          not appmod._khop_ky("PO đang chạy hôm qua và tháng 8/2026", o, TODAY))
    check("B7 cau co hoi_lai van khong khop",
          not appmod._khop_ky("PO đang chạy hôm qua dạo này", o, TODAY)
          or not any(x["loai"] == "hoi_lai" for x in te.hieu_thoi_gian("PO đang chạy hôm qua dạo này", TODAY)))
    # Cau chi co "now" / khong co moc khac: y het a2bc113
    caus = ["TMS đang chạy mấy line", "hàng đang về", "nay bạn thế nào", "đang", "nay", "", "   ", "​",
            "đang​ chạy", "﻿TMS đang chạy", "Liệt kê PO đang chạy", "now", "what is running now",
            "sản lượng hôm nay", "đang đang đang", "đang chạy hôm nay đang", "\x00\x07", "😀 đang"]
    kys = [{"from": "2026-10-13", "to": "2026-10-13"}, {"from": "2026-10-12", "to": "2026-10-12"},
           {"from": "2026-01-01", "to": "2026-01-31"}]
    for c in caus:
        for k in kys:
            try:
                moi = appmod._khop_ky(c, k, TODAY)
                cu = _khop_ky_a2bc113(c, k, TODAY)
            except Exception as e:  # noqa: BLE001
                moi, cu = "LOI %s" % type(e).__name__, None
            check("B8 chi 'now'/khong moc khac %r ky %s: giong a2bc113 (%s vs %s)" % (c, k["from"], moi, cu),
                  moi == cu)
        for rw in (c, "TMS đang chạy mấy line tháng 1/2026", ""):
            for ten, f in (("rieng", lambda o_, r_: appmod._keep_user_central_time(o_, r_, TODAY)),
                           ("chuoi", _chuoi)):
                try:
                    kq = f(c, rw)
                    ok = isinstance(kq, str)
                except Exception as e:  # noqa: BLE001
                    ok, kq = False, type(e).__name__
                check("B9 %s %r <- %r khong nem loi (%r)" % (ten, c, rw, kq), ok)
    # Hoa / NBSP / surrogate le / cau dai: khong nem loi; hoa va NBSP van giu ky hom qua
    hq = {"from": "2026-10-12", "to": "2026-10-12"}
    for c, giu in (("ĐANG CHẠY HÔM QUA", True), ("đang chạy\xa0hôm qua", True), ("\ud800 đang chạy hôm qua", False),
                   ("a" * 3000 + " đang chạy hôm qua", False), ("đang​chạy hôm qua", False)):
        try:
            k = appmod._khop_ky(c, hq, TODAY)
            kq = appmod._keep_user_central_time(c, "PO tháng 1/2026", TODAY)
            ok = isinstance(kq, str) and (not giu or (k is True and _ky(kq) == ("2026-10-12", "2026-10-12")))
        except Exception as e:  # noqa: BLE001
            ok, kq = False, type(e).__name__
        check("B11 %r -> khong nem loi%s (%r)" % (c[:25], ", giu hom qua" if giu else "", str(kq)[:40]), ok)
    # "TMS dang chay may line": cau chi co now — giu y het hanh vi cu (key now co theo hom nay hay khong)
    for rw in ("TMS đang chạy mấy line", "TMS có bao nhiêu line đang chạy", "TMS chạy mấy line tháng 1/2026"):
        moi = appmod._keep_user_central_time("TMS đang chạy mấy line", rw, TODAY)
        o = te.find("TMS đang chạy mấy line", TODAY)
        if not o or not te.ky_theo_hom_nay(o.get("key")) or not _khop_ky_a2bc113("TMS đang chạy mấy line", o, TODAY):
            check("B10 chi now, %r -> giu cau LLM nhu cu (%r)" % (rw, moi), moi == rw)
        else:
            check("B10 chi now, %r -> khong nem loi (%r)" % (rw, moi), isinstance(moi, str))


def phan_c():
    c = TestClient(appmod.app, raise_server_exceptions=False)
    route_cu = llm_router.route_llm
    about_cu = synthesis.answer_about_result
    tok = {k: os.environ.pop(k, None) for k in ("EXTERNAL_API_TOKEN", "MES_API_TOKEN")}
    try:
        # LLM tra rong (Groq ban, model du phong khong tra) -> _tra_loi_bang_cu None (khong bang cu)
        llm_router.route_llm = lambda *a, **k: ""
        code, b = ask(c, TIN_2, {"kind": "about_result"}, "c1", saved=NC_SX)
        check("C1 about_result + bang_cu None + thieu token -> 502 mes_missing_access_token (%s %s)"
              % (code, b.get("error")),
              code == 502 and b.get("error") == "mes_missing_access_token" and Dem.mes == 0 and not Planner.requests)
        check("C1b 502 khong lo token / khoa", "tokB65-4" not in str(b) and NS["API_KEY"] not in str(b))
        for k_tok in ("   ", "​"):
            os.environ["EXTERNAL_API_TOKEN"] = k_tok
            code, b = ask(c, TIN_2, {"kind": "about_result"}, "c1c", saved=NC_SX)
            check("C1c token env chi khoang trang %r -> 502 (%s)" % (k_tok, code),
                  code == 502 if not k_tok.strip() else code in (200, 502))
            os.environ.pop("EXTERNAL_API_TOKEN", None)
        code, b = ask(c, "cảm ơn nhé", {"kind": "chat"}, "c3", saved=NC_SX)
        check("C3 chat thieu token -> 200, 0 MES (%s)" % code, code == 200 and Dem.mes == 0)
        llm_router.route_llm = route_cu
        code, b = ask(c, TIN_2, {"kind": "about_result"}, "c4", saved=NC_SX)
        check("C4 about_result tra loi duoc (chat) thieu token -> 200 nhu cu, 0 planner (%s)" % code,
              code == 200 and not Planner.requests and Dem.mes == 0)
        code, b = ask(c, "sản lượng hôm nay", {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}, "c5")
        check("C5 data thieu token -> 502 nhu cu (%s)" % code, code == 502 and Dem.mes == 0)
    finally:
        llm_router.route_llm = route_cu
        for k, v in tok.items():
            if v is not None:
                os.environ[k] = v
    try:
        llm_router.route_llm = lambda *a, **k: ""
        code, b = ask(c, TIN_2, {"kind": "about_result"}, "c2", saved=NC_SX)
        check("C2 about_result + bang_cu None + co token -> xuong planner (%s)" % code,
              code == 200 and len(Planner.requests) >= 1)
        # Groq ban nhung con bang: answer_about_result None, LLM rong -> du phong cuoi + ban nhan dinh
        async def about_none(*a, **k):
            return None
        synthesis.answer_about_result = about_none
        bang = [{"lineCode": "L1", "planQty": 100, "actualQty": 90, "plan_attainment_percent": 90.0},
                {"lineCode": "L2", "planQty": 200, "actualQty": 100, "plan_attainment_percent": 50.0}]
        code, b = ask(c, TIN_2, {"kind": "about_result"}, "c6", saved=NC_SX, bang=bang)
        txt = str(b.get("chat_text") or "")
        from app.ai import nhan_dinh as _nd
        mong = _nd.van_ban(_nd.nhan_dinh(bang, "production", ky=(NC_SX["last_time_from"], NC_SX["last_time_to"]),
                                         nguon={"factory": "TMS", "from": NC_SX["last_time_from"],
                                                "to": NC_SX["last_time_to"], "entity": "production"}), True)
        check("C6 Groq ban + con bang -> 200, chat_text co cau 'Bang gan nhat' + ban nhan dinh (%s)" % code,
              code == 200 and "Bảng gần nhất có 2 dòng" in txt and mong and mong in txt
              and "190" in txt and "300" in txt and "63,33%" in txt and not Planner.requests)
        bang2 = [{"lineCode": "L1", "qty": 100}]
        code, b = ask(c, TIN_2, {"kind": "about_result"}, "c7", saved=NC_SX, bang=bang2)
        txt = str(b.get("chat_text") or "")
        check("C7 bang khong chi so -> chi cau cu, khong 'BAN NHAN DINH' (%s)" % code,
              code == 200 and "Bảng gần nhất có 1 dòng" in txt and "NHẬN ĐỊNH" not in txt)
        for bang3 in ([{"lineCode": "L1", "plan_attainment_percent": float("nan")}], [{"x": 10 ** 400}], ["rac", 3]):
            code, b = ask(c, TIN_2, {"kind": "about_result"}, "c8", saved=NC_SX, bang=bang3)
            check("C8 bang rac %r -> khong 5xx (%s)" % (str(bang3)[:30], code), code in (200, 502))
    finally:
        llm_router.route_llm = route_cu
        synthesis.answer_about_result = about_cu


def phan_d():
    src = open(os.path.join(HERE, "..", "app", "app.py"), encoding="utf-8").read()
    goi = [m.start() for m in re.finditer(r"(?<!def )_thieu_token\(", src)]
    check("D1 `_thieu_token(` co o 2 cho goi (%d)" % len(goi), len(goi) == 2)
    check("D2 dinh nghia _thieu_token mot lan", src.count("def _thieu_token(") == 1)
    i_qa = src.find("_qa_resp = await _tra_loi_bang_cu()")
    i_int = src.find("intent = await intent_parser.parse(effective_input)")
    check("D3 mot cho goi nam giua _tra_loi_bang_cu() va intent parser (truoc planner)",
          any(i_qa < g < i_int for g in goi))


sys.stdout = _io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8") if not isinstance(sys.stdout, _io.TextIOWrapper) else sys.stdout
phan_b()
install()
try:
    phan_c()
finally:
    restore()
phan_d()
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
