# -*- coding: utf-8 -*-
"""B65-7 luot 2b — luat chu SP 16/10 "Ma chi co o nha may khac" (docs/kho-du-lieu-MES.md muc "Ma nguoi dung go va
cau tra loi rong") + hai NEN SUA cua reviewer / tester luot 2.

A. tim_may: goi_y_nha_may chi gom nha may nguoi hoi CO QUYEN (None / rong / rac = khong quyen).
B. app._nha_may_co_quyen: dung supply_service._token_ok (co che quyen doc kho), khong token / token rong / MES tu
   choi / loi / tra khong phai True -> khong quyen; khong kiem chinh nha may dang hoi.
C. app._kiem_ma_go: ma / may chi co o nha may khac — co quyen -> goi y; khong token / token loi -> chi "khong thay o
   nha may dang dung", khong neu ten nha may khac, KHONG nap danh muc nha may do; ma o ca hai nha may -> chon,
   khong kiem quyen; vi / en / ko; cau rong; kiem quyen moi nha may toi da mot lan moi cau.
D. _co_the_la_ma: token bo doc thoi gian nhan la ky ("Q3-2026", "2026-W42", "T10-2026") khong bao "khong thay ma".
E. Ma go cach khoang ("<doan> <doan> <doan>") ghep lai khop dung mot ma -> chon; khong chac -> duong cu.
F. Grep: noi goi truyen token nguoi hoi vao _kiem_ma_go va ca_nhan.xu_ly_khai_bao.
I. eval H05.1: "may STA01-040 thang 8" -> dung 2 may (khong cat ten con "sta01" roi khop tien to).
H. ca_nhan nhieu_nha_may: chi liet ke nha may co quyen; con 1 -> nhanh mot nha may; 0 -> khong thay.
G. ca_nhan.xu_ly_khai_bao: ten line chi co o nha may khac — goi y chi khi co quyen; cache ket qua am ngan han (B).

Chay: python tests/test_b65_7_luot2b.py (tu Backend). 0 Groq, 0 MES, 0 DB. Khong ghi / xoa file nao.
"""
import asyncio
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
# env gia nhu test_b65_7_luot2_tester: MES / kho tro vao cong khong ton tai; _token_ok va danh muc deu bi thay
os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "true",
    "MES_FACTORY_BASE_URLS": '{"TMS": "http://127.0.0.1:1", "DJVN": "http://127.0.0.1:1"}',
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokTester", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co"})

from app import app as appmod  # noqa: E402
from app.adapters import supply_service  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402
from app.planner import thuc_the as tt  # noqa: E402
from _khai_auth import chay_khai  # noqa: E402 — BAI 54 v5: ai hoi = khai bao (bo tham so token o cac cua)

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


M = "G5592-RA0-CW"
CM_TMS = tt.tao_chi_muc_ma([("model", M), ("vat_tu", M), ("line", "CA01"), ("line", "X1Y2"), ("model", "X1Y2"),
                            ("model", "CHUNG-01"), ("may", "TMS-029-0001")])
CM_DJ = tt.tao_chi_muc_ma([("model", "G5095-A00-002"), ("line", "DA01"), ("model", "CHUNG-01")])
MAY_TMS = [{"factory": "FAC01", "equipment_code": "TMS-029-0001", "equipment_name": "CAS01-110 (Air Leak Test)",
            "equipment_class_name": "Air Leak Tester", "state": "RUNNING"}]
MAY_DJ = [{"factory": "DJVN1", "equipment_code": "DJ-001-0001", "equipment_name": "Press 1",
           "equipment_class_name": "Press", "state": "RUNNING"}]
DM_HAI = MAY_TMS + MAY_DJ
TOK = "tok-gia-b65-7"


class Kho:
    nap = []          # [(loai, ma API)] da nap
    ma = {"FAC01": CM_TMS, "DJVN1": CM_DJ}
    may = {"FAC01": MAY_TMS, "DJVN1": MAY_DJ}

    @staticmethod
    async def nap_ma(fac):
        Kho.nap.append(("ma", tt.api_code(fac)))
        return Kho.ma.get(tt.api_code(fac), tt.tao_chi_muc_ma([]))

    @staticmethod
    async def nap_may(fac):
        Kho.nap.append(("may", tt.api_code(fac)))
        return Kho.may.get(tt.api_code(fac), [])


class Mes:
    """_token_ok gia: quyen = {routing: True | False | "auth" | "loi" | gia tri khac}."""
    quyen = {}
    goi = []

    @staticmethod
    async def token_ok(self, factory, token, month):
        Mes.goi.append((factory, token, month))
        v = Mes.quyen.get(factory, False)
        if v == "auth":
            raise MesAuthError("/stock-closing-report/search", "403")
        if v == "loi":
            raise RuntimeError("mang")
        return v


def km(text, fac="TMS", token=TOK, locale="vi", plan=None):
    return chay_khai(appmod._kiem_ma_go(text, fac, plan, None, locale), token=token)


def da_nap(loai, f):
    return (loai, f) in Kho.nap


# ============================================================================ A. tim_may
def phan_a():
    q = "dừng máy press 1 hôm qua"
    for quyen, ky in [(None, []), ([], []), ("DJVN1", ["DJVN"]), (["DJVN"], ["DJVN"]), (["DJVN1_PROD"], ["DJVN"]),
                      ([123, None], []), (["FAC01"], []), ({"DJVN1": 1}, []), (["FAC01", "DJVN1"], ["DJVN"])]:
        r = tt.tim_may(q, "TMS", DM_HAI, None, quyen)
        check("A tim_may quyen=%r -> goi_y %r (%s)" % (quyen, ky, r["goi_y_nha_may"]),
              r["khong_thay"] and r["goi_y_nha_may"] == ky and r["chon"] is None)
    r = tt.tim_may(q, "TMS", DM_HAI)
    check("A mac dinh (khong truyen quyen) -> khong goi y", r["khong_thay"] and r["goi_y_nha_may"] == [])
    nd = tt.nhan_dien(q, "TMS", DM_HAI)
    check("A nhan_dien mac dinh -> khong goi y", nd["may"]["goi_y_nha_may"] == [])
    nd = tt.nhan_dien(q, "TMS", DM_HAI, None, ["DJVN1"])
    check("A nhan_dien co quyen -> goi y DJVN", nd["may"]["goi_y_nha_may"] == ["DJVN"])
    r = tt.tim_may("dừng máy airleak test 1", "TMS", DM_HAI, None, None)
    check("A may o nha may dang hoi -> chon, khong lien quan quyen", (r["chon"] or {}).get("ma") == "TMS-029-0001")


# ============================================================================ B. _nha_may_co_quyen
def phan_b():
    Mes.quyen = {"DJVN": True}; tt._QUYEN_AM.clear()
    for tok in (None, "", "   "):
        Mes.goi = []; tt._QUYEN_AM.clear()
        r = chay_khai(appmod._nha_may_co_quyen("FAC01", None), token=tok)
        check("B token %r -> [] va 0 lan goi MES" % (tok,), r == [] and Mes.goi == [])
    # BAI 54 v5 (doi ky vong, S2 duyet muc 1): token nguoi hoi la KHAI BAO; khai token hong -> TokenHong noi len (cua
    # vao /analyze tra no_permission truoc moi luot MES), khong con "tham so hong -> [] im lang".
    for tok in (123, {"t": 1}, "Bearer "):
        Mes.goi = []; tt._QUYEN_AM.clear()
        try:
            r = chay_khai(appmod._nha_may_co_quyen("FAC01", None), token=tok)
        except Exception as e:  # noqa: BLE001
            r = e
        check("B khai token hong %r -> TokenHong noi len, 0 lan goi MES (%r)" % (tok, r),
              type(r).__name__ == "TokenHong" and Mes.goi == [])
    Mes.goi = []; tt._QUYEN_AM.clear()
    r = chay_khai(appmod._nha_may_co_quyen("FAC01", None), token=TOK)
    check("B co quyen DJVN -> [DJVN1] (%s)" % r, r == ["DJVN1"])
    check("B kiem bang routing production DJVN, khong kiem nha may dang hoi (%s)" % Mes.goi,
          [g[0] for g in Mes.goi] == ["DJVN"] and Mes.goi[0][1] == TOK)
    Mes.goi = []; tt._QUYEN_AM.clear()
    chay_khai(appmod._nha_may_co_quyen("FAC01", None), token="Bearer " + TOK)
    check("B 'Bearer x' -> token tran", Mes.goi and Mes.goi[0][1] == TOK)
    Mes.goi = []; tt._QUYEN_AM.clear()
    chay_khai(appmod._nha_may_co_quyen("FAC01", {"args": {"to": "2026-09-30"}}), token=TOK)
    check("B thang kiem theo ky cau hoi", Mes.goi and Mes.goi[0][2] == "2026-09")
    for v in (False, None, "auth", "loi", "yes", 1):
        Mes.quyen = {"DJVN": v}; tt._QUYEN_AM.clear()
        r = chay_khai(appmod._nha_may_co_quyen("FAC01", None), token=TOK)
        check("B _token_ok=%r -> khong quyen" % (v,), r == [])
    Mes.quyen = {"TMS": True, "DJVN": True}; tt._QUYEN_AM.clear()
    check("B tu DJVN co quyen TMS -> [FAC01]", chay_khai(appmod._nha_may_co_quyen("DJVN1", None), token=TOK) == ["FAC01"])
    check("B plan rac khong vo", chay_khai(appmod._nha_may_co_quyen("FAC01", {"args": "x"}), token=TOK) == ["DJVN1"])
    # cache ket qua am ngan han (lan dat do supply_service._token_cache nho): khong goi MES moi cau
    Mes.quyen = {"DJVN": False}; tt._QUYEN_AM.clear()
    Mes.goi = []
    for _ in range(5):
        chay_khai(tt.nha_may_co_quyen("FAC01"), token=TOK)
    check("B khong quyen: 5 cau lien -> 1 lan goi MES (%d)" % len(Mes.goi), len(Mes.goi) == 1)
    Mes.goi = []
    chay_khai(tt.nha_may_co_quyen("FAC01"), token=TOK + "-khac")
    check("B token khac -> kiem rieng", len(Mes.goi) == 1)
    Mes.quyen = {"DJVN": True}
    check("B con trong TTL am -> van khong quyen", chay_khai(tt.nha_may_co_quyen("FAC01"), token=TOK) == [])
    for k in list(tt._QUYEN_AM):
        tt._QUYEN_AM[k] = 0.0          # het han
    check("B het TTL am -> kiem lai, co quyen", chay_khai(tt.nha_may_co_quyen("FAC01"), token=TOK) == ["DJVN1"])
    check("B cache am khoa theo bam token, khong luu token tran",
          all(TOK not in str(k) for k in tt._QUYEN_AM))
    tt._QUYEN_AM.clear()


# ============================================================================ G. ca_nhan.xu_ly_khai_bao
def phan_g():
    from app import ca_nhan as cn

    goc_doc = cn.doc

    async def doc_gia(uid):
        return True, None
    cn.doc = doc_gia
    try:
        for cau, loc in [("chuyền của tôi là ASSB ở TMS", "vi"), ("my line is ASSB at TMS", "en"),
                         ("chuyền của tôi là ASSB ở TMS", "ko")]:
            kb = cn.tach_khai_bao(cau)
            check("G tach duoc %r" % cau, bool(kb) and kb.get("loai") == "line")
            if not kb:
                continue
            for nhan, tok, q in [("khong token", None, {"DJVN": True}), ("token rong", " ", {"DJVN": True}),
                                 ("token bi tu choi", TOK, {"DJVN": "auth"}), ("loi mang", TOK, {"DJVN": "loi"}),
                                 ("MES khong xac nhan", TOK, {"DJVN": False})]:
                Mes.quyen, Mes.goi = q, []; tt._QUYEN_AM.clear()
                r = chay_khai(cn.xu_ly_khai_bao(kb, "u-b65-7", None, loc), token=tok)
                check("G %s (%s) -> khong neu DJVN (%s)" % (nhan, loc, r["text"][:90]),
                      r.get("clarify") and "DJVN" not in r["text"] and "TMS" in r["text"])
            Mes.quyen, Mes.goi = {"DJVN": True}, []; tt._QUYEN_AM.clear()
            r = chay_khai(cn.xu_ly_khai_bao(kb, "u-b65-7", None, loc), token=TOK)
            check("G co quyen DJVN (%s) -> goi y DJVN" % loc, r.get("clarify") and "DJVN" in r["text"])
        # mac dinh (noi goi cu khong truyen token) -> khong neu
        Mes.quyen = {"DJVN": True}; tt._QUYEN_AM.clear()
        r = chay_khai(cn.xu_ly_khai_bao(cn.tach_khai_bao("chuyền của tôi là ASSB ở TMS"), "u-b65-7", None, "vi"))
        check("G khong truyen token -> khong neu DJVN", "DJVN" not in r["text"])
        # ma co o nha may dang dung -> khong kiem quyen; ma khong o dau ca -> khong kiem quyen
        Mes.goi = []
        chay_khai(cn.xu_ly_khai_bao(cn.tach_khai_bao("chuyền của tôi là xyz ở TMS"), "u-b65-7", None, "vi"),
                  token=TOK)
        check("G ma khong o dau -> 0 lan kiem quyen", Mes.goi == [])
    finally:
        cn.doc = goc_doc
        tt._QUYEN_AM.clear()


# ============================================================================ C. _kiem_ma_go
def phan_c():
    ma_dj = "sản lượng g5095-a00-002 tháng 10"
    # co quyen DJVN -> goi y
    Mes.quyen, Kho.nap, Mes.goi = {"DJVN": True}, [], []; tt._QUYEN_AM.clear()
    r = km(ma_dj)
    check("C1 co quyen -> hoi ma_go_nha_may_khac neu DJVN", r.get("hoi") and r["hoi"][0] == "ma_go_nha_may_khac"
          and "DJVN" in r["hoi"][1] and not r.get("ma_go"))
    # khong token / token rong / token bi tu choi / loi mang / MES khong xac nhan
    for nhan, tok, q in [("khong token", None, {"DJVN": True}), ("token rong", "  ", {"DJVN": True}),
                         ("token bi tu choi", TOK, {"DJVN": "auth"}), ("loi mang", TOK, {"DJVN": "loi"}),
                         ("MES khong xac nhan", TOK, {"DJVN": False})]:
        for loc in ("vi", "en", "ko"):
            Mes.quyen, Kho.nap, Mes.goi = q, [], []; tt._QUYEN_AM.clear()
            r = km(ma_dj, token=tok, locale=loc)
            kq = r.get("kq") or {}
            cau = tt.cau_khong_thay_ma(kq, loc == "vi")
            check("C2 %s (%s) -> khong hoi, khong_thay, khong neu DJVN (%s)" % (nhan, loc, cau),
                  not r.get("hoi") and kq.get("khong_thay") == ["g5095-a00-002"] and not kq.get("nha_may_khac")
                  and "DJVN" not in cau and "TMS" in cau and not r.get("ma_go"))
            check("C3 %s (%s) -> khong nap danh muc DJVN" % (nhan, loc), not da_nap("ma", "DJVN1"))
    # ma o ca hai nha may -> chon o nha may dang hoi, khong kiem quyen
    Mes.quyen, Kho.nap, Mes.goi = {"DJVN": True}, [], []; tt._QUYEN_AM.clear()
    r = km("sản lượng chung-01 tháng 10")
    check("C4 ma o ca hai nha may -> modelCode, 0 kiem quyen", r.get("ma_go") == {"CHUNG-01": "modelCode"}
          and Mes.goi == [] and not da_nap("ma", "DJVN1"))
    # ma o DJVN hoi tu DJVN -> chon (khong lien quan quyen)
    r = km(ma_dj, fac="DJVN")
    check("C5 ma DJVN hoi o DJVN -> chon", r.get("ma_go") == {"G5095-A00-002": "modelCode"})
    # may chi o DJVN
    q_may = "dừng máy press 1 hôm qua"
    for loc in ("vi", "en", "ko"):
        Mes.quyen, Kho.nap, Mes.goi = {"DJVN": True}, [], []; tt._QUYEN_AM.clear()
        r = km(q_may, locale=loc)
        check("C6 may DJVN, co quyen (%s) -> may_khong_thay goi y DJVN" % loc,
              r.get("hoi") and r["hoi"][0] == "may_khong_thay" and "DJVN" in r["hoi"][1])
        for tok in (None, ""):
            Mes.quyen, Kho.nap, Mes.goi = {"DJVN": True}, [], []; tt._QUYEN_AM.clear()
            r = km(q_may, token=tok, locale=loc)
            check("C7 may DJVN, khong token %r (%s) -> khong neu DJVN, khong nap danh muc may DJVN" % (tok, loc),
                  "DJVN" not in str(r.get("hoi") or "") and "Press" not in str(r.get("hoi") or "")
                  and "DJ-001" not in str(r.get("hoi") or "") and not da_nap("may", "DJVN1"))
    # co ca ma lan may can nha may khac -> moi nha may kiem toi da mot lan
    Mes.quyen, Kho.nap, Mes.goi = {"DJVN": False}, [], []; tt._QUYEN_AM.clear()
    km("dừng máy press 1 model zz99-xy1 hôm qua")
    check("C8 kiem quyen DJVN toi da 1 lan moi cau (%d)" % len(Mes.goi), len(Mes.goi) == 1)
    # cau rong / khong ma
    for t in ("", "   ", "​", "sản lượng tháng 10 của TMS", "생산량 이번 달", "output this month"):
        Mes.quyen, Kho.nap, Mes.goi = {"DJVN": True}, [], []; tt._QUYEN_AM.clear()
        r = km(t)
        check("C9 cau rong / khong ma %r -> khong hoi, 0 kiem quyen" % t, not r.get("hoi") and Mes.goi == [])


# ============================================================================ D. thoi gian khong la ma
def phan_d():
    for q in ("sản lượng Q3-2026 của TMS", "output Q3-2026", "sản lượng 2026-W42", "sản lượng T10-2026",
              "Q3-2026의 생산량"):
        r = tt.phan_loai_ma_go(q, "TMS", CM_TMS)
        check("D ky %r khong bao khong thay ma (%s)" % (q, r["khong_thay"]), not r["khong_thay"])
    for tok in ("Q3-2026", "2026-W42", "T10-2026"):
        check("D _co_the_la_ma(%r) = False" % tok, not tt._co_the_la_ma(tok))
    # "Q3-" + nam 0000 ghep luc chay: test_thoi_gian_chung_tester quet chuoi trong file test qua find cu (nem loi)
    for tok in ("Q3-" + "0" * 4, "Q9-2026", "W99-2026", "T13-2026"):
        check("D ky vo ly %r khong nem loi" % tok, tt._co_the_la_ma(tok) in (True, False))
    for tok in ("AB12-CD34", "zz99-xy1", "TMS-029-0001", "QA-2026"):
        check("D ma that %r van la ung vien" % tok, tt._co_the_la_ma(tok))
    r = tt.phan_loai_ma_go("sản lượng zz99-xy1 Q3-2026", "TMS", CM_TMS)
    check("D ky + ma la -> chi bao ma (%s)" % r["khong_thay"], r["khong_thay"] == ["zz99-xy1"])
    r = tt.phan_loai_ma_go("sản lượng g5592-ra0-cw Q3-2026", "TMS", CM_TMS)
    check("D ky + 1861 -> model, khong khong_thay", [c["ma"] for c in r["chon"]] == [M] and not r["khong_thay"])


# ============================================================================ E. ma cach khoang
def phan_e():
    for q in ("tổng sản lượng G5592 RA0 CW từ đầu tháng 10", "tổng sản lượng g5592 ra0 cw tháng 10",
              "total output of G5592 RA0 CW this month", "G5592 RA0 CW의 생산량", "sản lượng G5592-RA0 CW tháng 10",
              "sản lượng G5592  RA0\tCW"):
        r = tt.phan_loai_ma_go(q, "TMS", CM_TMS)
        check("E %r -> model %s, khong khong_thay %s" % (q, [c["ma"] for c in r["chon"]], r["khong_thay"]),
              [(c["ma"], c["khoa"]) for c in r["chon"]] == [(M, "modelCode")] and not r["khong_thay"]
              and not r["mo_ho"])
    # khong chac -> bo
    cm_mh = tt.tao_chi_muc_ma([("line", "AB12"), ("model", "AB12")])
    r = tt.phan_loai_ma_go("sản lượng AB 12", "TMS", cm_mh)
    check("E ghep ra 2 loai -> khong chon", not r["chon"])
    cm_manh = tt.tao_chi_muc_ma([("model", M), ("line", "RA0")])
    r = tt.phan_loai_ma_go("sản lượng G5592 RA0 CW", "TMS", cm_manh)
    check("E manh tu co trong danh muc -> khong ghep (%s)" % r["chon"], all(c["ma"] != M for c in r["chon"]))
    cm_ds = tt.tao_chi_muc_ma([("line", "CA01"), ("line", "DA01"), ("model", "CA01DA01")])
    r = tt.phan_loai_ma_go("sản lượng CA01 DA01", "TMS", cm_ds)
    check("E liet ke hai ma da biet -> giu hai line, khong ghep (%s)" % r["chon"],
          sorted(c["ma"] for c in r["chon"]) == ["CA01", "DA01"])
    r = tt.phan_loai_ma_go("sản lượng G5592\xa0RA0\xa0CW", "TMS", CM_TMS)
    check("E NBSP giua manh -> ghep", [c["ma"] for c in r["chon"]] == [M])
    r = tt.phan_loai_ma_go("sản lượng G5592\nRA0 CW", "TMS", CM_TMS)
    check("E xuong dong giua manh van la khoang trang -> ghep", [c["ma"] for c in r["chon"]] == [M])
    # manh dau la tu thuong cua mien / khong co so -> khong ghep (tester luot 2b: "ca 01" -> CA01 la loc sai)
    cm_mien = tt.tao_chi_muc_ma([("line", "CA01"), ("line", "LINE12"), ("model", "SHIFT01"), ("model", "WEEK42"),
                                 ("line", "KIP01"), ("model", "MODEL12"), ("line", "CHUYEN1"), ("model", "NO12"),
                                 ("model", "X12CA"), ("model", "10106-C04")])
    for q in ("sản lượng ca 01 hôm qua", "sản lượng CA 01 hôm qua", "sản lượng Ca 01", "output line 1 2",
              "sản lượng line 1 2 tháng 10", "output shift 01 yesterday", "output week 42", "sản lượng kip 01",
              "model 12 생산량", "sản lượng chuyen 1", "sản lượng no 12", "sản lượng X12 ca"):
        r = tt.phan_loai_ma_go(q, "TMS", cm_mien)
        check("E tu mien / manh dau khong so %r -> khong ghep (%s)" % (q, r["chon"]), not r["chon"])
    r = tt.phan_loai_ma_go("sản lượng model 10106 C04 tháng 10", "TMS", cm_mien)
    check("E 'model 10106 C04' -> ghep tu manh co so", [c["ma"] for c in r["chon"]] == ["10106-C04"])
    r = tt.phan_loai_ma_go("sản lượng G5592/RA0/CW", "TMS", CM_TMS)
    check("E noi bang '/' khong ghep", all(c["ma"] != M for c in r["chon"]))
    r = tt.phan_loai_ma_go("sản lượng G5592 RA0 tháng 10", "TMS", CM_TMS)
    check("E ghep khong khop -> duong cu", not r["chon"] and not r["khong_thay"])
    r = tt.phan_loai_ma_go("sản lượng tháng 10", "TMS", CM_TMS)
    check("E cau khong ma -> rong", not r["chon"] and not r["khong_thay"])
    for t in ("", None, 123, "   "):
        check("E rong %r" % (t,), tt._ma_cach_khoang(t, CM_TMS) == [])
    check("E chi muc rong", tt._ma_cach_khoang("G5592 RA0 CW", {}) == [])
    Mes.quyen, Kho.nap, Mes.goi = {}, [], []; tt._QUYEN_AM.clear()
    r = km("tổng sản lượng g5592 ra0 cw từ đầu tháng 10")
    check("E qua _kiem_ma_go -> ma_go modelCode", r.get("ma_go") == {M: "modelCode"} and not r.get("hoi"))
    import time
    t0 = time.perf_counter()
    tt._ma_cach_khoang("a1 " * 7000, CM_TMS)
    check("E 21000 ky tu < 1 s", time.perf_counter() - t0 < 1.0)


# ============================================================================ H. ca_nhan nhieu_nha_may
def phan_h():
    """Khai khong neu nha may, ten co o ca hai nha may (ten_goi.yaml that: 'base' = BA00 o TMS, BA01/BA02 o DJVN;
    model 10106-C04 o ca hai): chi liet ke nha may co quyen; con mot -> nhanh mot nha may; khong con -> khong thay."""
    from app import ca_nhan as cn

    goc = (cn.doc, cn.ghi)
    luu = []

    async def doc_gia(uid):
        return True, None

    async def ghi_gia(uid, hs):
        luu.append(dict(hs))
        return True
    cn.doc, cn.ghi = doc_gia, ghi_gia

    def khai(cau, tok, q, loc="vi"):
        Mes.quyen, Mes.goi = q, []
        tt._QUYEN_AM.clear()
        del luu[:]
        return chay_khai(cn.xu_ly_khai_bao(cn.tach_khai_bao(cau), "u-b65-7h", None, loc), token=tok)
    try:
        for loc, cau in (("vi", "chuyền của tôi là base"), ("en", "my line is base"), ("ko", "chuyền của tôi là base")):
            r = khai(cau, TOK, {"TMS": True, "DJVN": True}, loc)
            check("H base, quyen ca hai (%s) -> hoi nha may, liet ke ca hai" % loc,
                  r["clarify"] and "DJVN" in r["text"] and "TMS" in r["text"] and not luu)
            r = khai(cau, TOK, {"TMS": True, "DJVN": "auth"}, loc)
            check("H base, chi quyen TMS (%s) -> luu BA00 o TMS, khong neu DJVN / BA01 (%s)" % (loc, r["text"][:80]),
                  not r["clarify"] and luu and luu[-1].get("line_code") == "BA00"
                  and "DJVN" not in r["text"] and "BA01" not in r["text"])
            r = khai(cau, TOK, {"DJVN": True}, loc)
            check("H base, chi quyen DJVN (%s) -> nhanh DJVN: mo ho BA01/BA02 van hoi, khong neu TMS / BA00" % loc,
                  r["clarify"] and "BA01" in r["text"] and "BA02" in r["text"] and "TMS" not in r["text"]
                  and "BA00" not in r["text"] and not luu)
            for nhan, tok, q in [("khong token", None, {"TMS": True, "DJVN": True}),
                                 ("token rong", "  ", {"TMS": True, "DJVN": True}),
                                 ("token bi tu choi", TOK, {"TMS": "auth", "DJVN": "auth"}),
                                 ("loi mang", TOK, {"TMS": "loi", "DJVN": "loi"}),
                                 ("MES khong xac nhan", TOK, {"TMS": False, "DJVN": False})]:
                r = khai(cau, tok, q, loc)
                check("H base, %s (%s) -> khong thay, khong neu nha may / ma (%s)" % (nhan, loc, r["text"][:80]),
                      r["clarify"] and not luu and all(s not in r["text"] for s in ("TMS", "DJVN", "BA0")))
        # ten chi o MOT nha may, chua biet nha may nao: chi luu / neu khi co quyen o do
        for loc, cau in (("vi", "chuyền của tôi là ASSB"), ("en", "my line is ASSB"), ("ko", "chuyền của tôi là ASSB")):
            r = khai(cau, TOK, {"DJVN": True}, loc)
            check("H ASSB chi DJVN, co quyen (%s) -> luu o DJVN" % loc, not r["clarify"] and luu
                  and luu[-1].get("line_code") == "ASSB" and luu[-1].get("factory_code") in ("DJVN", "DJVN1"))
            for nhan, tok, q in [("khong token", None, {"DJVN": True}), ("quyen TMS thoi", TOK, {"TMS": True}),
                                 ("token bi tu choi", TOK, {"DJVN": "auth"}), ("loi mang", TOK, {"DJVN": "loi"})]:
                r = khai(cau, tok, q, loc)
                check("H ASSB chi DJVN, %s (%s) -> khong thay, khong luu, khong neu DJVN (%s)" % (nhan, loc, r["text"][:80]),
                      r["clarify"] and not luu and "DJVN" not in r["text"])
        r = khai("chuyền của tôi là rotor a", None, {"TMS": True})
        check("H rotor a (chi TMS), khong token -> khong luu, khong neu TMS / RA01",
              r["clarify"] and not luu and "TMS" not in r["text"] and "RA01" not in r["text"])
        r = khai("chuyền của tôi là rotor a", TOK, {"TMS": True})
        check("H rotor a, co quyen TMS -> luu RA01", not r["clarify"] and luu and luu[-1].get("line_code") == "RA01")
        r = khai("model của tôi là 10106-C04", TOK, {"DJVN": True})
        check("H model o ca hai, chi quyen DJVN -> luu o DJVN",
              not r["clarify"] and luu and luu[-1].get("model_code") == "10106-C04"
              and luu[-1].get("factory_code") in ("DJVN", "DJVN1") and "TMS" not in r["text"])
        r = khai("chuyền của tôi là base ở TMS", None, {})
        check("H co nha may trong cau -> khong kiem quyen", Mes.goi == [] and luu and luu[-1].get("line_code") == "BA00")
    finally:
        cn.doc, cn.ghi = goc
        tt._QUYEN_AM.clear()


# ============================================================================ I. eval H05.1 (STA01-040)
# Ma / ten may TMS dung nhu danh muc kho ban sao (log eval deploy-9869cda: loai_tru cua [HoiLai] may_mo_ho).
STA = [("TMS-013-0001", "STA01-010"), ("TMS-020-0001", "STA01-040"), ("TMS-020-0002", "STA01-030"),
       ("TMS-021-0001", "STA01-040"), ("TMS-031-0001", "STA01-020"), ("TMS-032-0001", "STA01-030")]
DM_STA = [{"factory": "FAC01", "equipment_code": c, "equipment_name": n, "equipment_class_name": "Station",
           "state": "RUNNING"} for c, n in STA] + MAY_TMS


def phan_i():
    hai = ["TMS-020-0001", "TMS-021-0001"]
    for q in ("thời gian dừng máy STA01-040 tháng 8/2026", "thời gian dừng máy sta01-040 tháng 8/2026",
              "dừng máy STA01 040 tháng 8/2026", "downtime of machine STA01-040 in August 2026",
              "STA01-040 설비 정지 시간 8월", "dừng máy STA01-040 2 ngày qua", "dừng máy STA01-040 3 ca gần nhất",
              "dừng máy STA01-040"):
        r = tt.tim_may(q, "TMS", DM_STA)
        check("I %r -> hoi lai dung 2 may STA01-040 (%s)" % (q, [o["ma"] for o in r["mo_ho"]]),
              [o["ma"] for o in r["mo_ho"]] == hai and r["chon"] is None)
    for q in ("thời gian dừng máy STA01-010 tháng 8/2026", "dừng máy sta01-010 tháng 8", "máy STA01 010 tháng 8"):
        r = tt.tim_may(q, "TMS", DM_STA)
        check("I %r -> chon TMS-013-0001 (%s)" % (q, r["chon"]), (r["chon"] or {}).get("ma") == "TMS-013-0001")
    r = tt.tim_may("dừng máy sta01-40 tháng 8/2026", "TMS", DM_STA)
    check("I 'sta01-40' (khong co ten nay) -> khong chon, khong lay ca nhom STA01 (%s)" % [o["ma"] for o in r["mo_ho"]],
          r["chon"] is None and len(r["mo_ho"]) <= 2 and not r["nhieu"])
    # so luong that van la so luong
    r = tt.tim_may("dừng máy airleak test 2 ngày qua", "TMS", DM_STA)
    check("I '... test 2 ngay' -> so luong, khong la may so 2", (r["chon"] or {}).get("ma") != "TMS-030-0001")
    # reviewer 18067af: so 0 dau chi mien khi token truoc tron chu + so; khong chac -> hoi lai, khong tu chon
    dm = DM_STA + [{"factory": "FAC01", "equipment_code": c, "equipment_name": n, "equipment_class_name": "X",
                    "state": "RUNNING"} for c, n in (("T1", "Air Leak Test 1"), ("T2", "Air Leak Test 2"),
                                                     ("T5", "Air Leak Test 5"), ("L1", "Line 1"), ("L7", "Line 7"))]
    for q, mo in (("dừng máy air leak test 05 ngày qua", ["T1", "T2", "T5"]), ("dừng máy line 07 ngày qua", ["L1", "L7"])):
        r = tt.tim_may(q, "TMS", dm)
        check("I %r -> hoi lai %s, khong tu chon (%s)" % (q, mo, r["chon"]),
              r["chon"] is None and set(mo) <= {o["ma"] for o in r["mo_ho"]})
    for q, ma in (("STA01-010 08 giờ qua", "TMS-013-0001"), ("dừng máy STA01-010 08 giờ qua", "TMS-013-0001"),
                  ("dừng máy line 1 02 ngày qua", "L1"), ("dừng máy STA01-040 tháng 8/2026", None)):
        r = tt.tim_may(q, "TMS", dm)
        check("I %r -> chon %s (%s)" % (q, ma, r["chon"]), (r["chon"] or {}).get("ma") == ma)
    # qua _kiem_ma_go: hoi lai 2 lua chon
    Mes.quyen, Kho.nap, Mes.goi = {}, [], []; tt._QUYEN_AM.clear()
    goc = Kho.may["FAC01"]
    Kho.may["FAC01"] = DM_STA
    try:
        r = km("thời gian dừng máy STA01-040 tháng 8/2026",
               plan={"kind": "data", "tool": "dung_may", "entity": "loss_time", "args": {"factory": "TMS"}})
        check("I _kiem_ma_go H05.1 -> may_mo_ho 2 lua chon (%s)" % [o["value"] for o in (r.get("hoi") or ("", "", []))[2] or []],
              r.get("hoi") and r["hoi"][0] == "may_mo_ho" and [o["value"] for o in r["hoi"][2]] == hai)
    finally:
        Kho.may["FAC01"] = goc


# ============================================================================ F. grep noi goi
def phan_f():
    s = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
    # BAI 54 v5 (doi ky vong, S2 duyet muc 2): _kiem_ma_go / xu_ly_khai_bao BO tham so token — ai hoi = khai bao cua
    # yeu cau (token_nguoi_hoi), noi goi khong con truyen token (truoc: token=_mes_user_token, hai nguon cho mot su that).
    check("F noi goi _kiem_ma_go khong truyen token (ai hoi = khai bao)",
          "token" not in s.split("_r_mg = await _kiem_ma_go(", 1)[1].split(")", 1)[0])
    check("F khai bao ca nhan khong truyen token (ai hoi = khai bao)",
          "token" not in s.split("_cn.xu_ly_khai_bao(", 1)[1].split(")", 1)[0])
    c = open(os.path.join(BACKEND, "app", "ca_nhan.py"), encoding="utf-8").read()
    check("F ca_nhan dung chung thuc_the.nha_may_co_quyen (khong nhan doi logic)",
          "nha_may_co_quyen(" in c and "_token_ok" not in c)


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    goc = (tt.nap_danh_muc_ma, tt.nap_danh_muc_may, supply_service.SupplyService._token_ok,
           os.environ.get("DW_READ_ENABLED"))
    tt.nap_danh_muc_ma, tt.nap_danh_muc_may = Kho.nap_ma, Kho.nap_may
    supply_service.SupplyService._token_ok = Mes.token_ok
    os.environ["DW_READ_ENABLED"] = "true"
    try:
        phan_a()
        phan_b()
        phan_c()
        phan_d()
        phan_e()
        phan_f()
        phan_g()
        phan_h()
        phan_i()
    finally:
        tt.nap_danh_muc_ma, tt.nap_danh_muc_may, supply_service.SupplyService._token_ok = goc[:3]
        if goc[3] is None:
            os.environ.pop("DW_READ_ENABLED", None)
        else:
            os.environ["DW_READ_ENABLED"] = goc[3]
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
