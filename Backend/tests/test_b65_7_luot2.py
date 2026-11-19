# -*- coding: utf-8 -*-
"""B65-7 luot 2 — noi thuc_the vao luong chinh; hoi thoai 1861 ("tong san luong g5592-ra0-cw tu dau thang 10" bi xep
LINE -> rong). Luat chu SP 16/10 "Ma nguoi dung go va cau tra loi rong" (docs/kho-du-lieu-MES.md).

A. thuc_the thuan: ma_go_trong_cau (hoa / thuong / co-khong gach, giua cau Viet / Anh / Han, toan khoang, ZWSP, rac,
   20.000 ky tu); phan_loai_ma_go (model + vat tu = model, trung hai loai -> mo_ho, chon "khoa=ma", khong thay ->
   cau neu danh muc + nha may, nha may khac -> goi y, tram / ma loi -> khong lam gi, "19h04"/"q3" khong bao,
   chi muc rong -> rong); nhan_dien "nha may ABC" -> hoi lai (reviewer a); cache chi muc may (reviewer b);
   ten_nha_may_go; nap_danh_muc_ma voi kho gia (mot danh muc hong, kho tat).
B. planner._ap_ma_go / _merge_ten_goi: lineCode = ma model -> bo, modelCode dat; list; >= 2 ma cung loai; khoa bo.
C. app._kiem_ma_go (danh muc gia): 1861, mo ho, nha may khac, khong thay, ten may + cong cu khong loc may -> chua ho
   tro (1860), cong cu co chieu may -> equipmentCode, kho tat -> {}.
D. Qua /analyze (Groq / planner / Redis gia — khung test_dinh_tuyen_chung): 1861 -> planner nhan _ma_go modelCode,
   ke hoach that (to_semantic_plan + _merge_ten_goi) khong con lineCode; bang rong -> neu bo loc + danh muc da tim,
   khong "chua nhap" / "cap quyen"; may + san_luong -> chua ho tro, 0 planner; danh muc nem loi -> duong cu.
E. _empty_result_message: dong bo loc (ca nhanh _empty_note), ky mo khong doan ly do; grep nhanh rong.
F. Grep gac: 0 vong re.findall nha may o app.py / semantic_resolver / data_freshness / tool_selector.

Chay: python tests/test_b65_7_luot2.py (tu Backend). 0 Groq, 0 MES, 0 DB. Khong ghi / xoa file nao.
"""
import asyncio
import contextlib
import copy
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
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
ts = NS["ts"]
HOM_NAY = NS["HOM_NAY"]

from app.planner import thuc_the as tt  # noqa: E402
from app.planner.planner import Planner as PlannerThat  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


_TG_TU_DAU_THANG_10 = {"kieu": "tu_moc_den_nay", "nguyen_van": "từ đầu tháng 10",
                        "don_vi": "thang", "thang_nguyen_van": "tháng 10"}


def _khung_that(tool, tg, text):
    """KHOAN-E674 (GS E312/E554): old-shape frame for a fake legacy LLM plan.
    Same real path as test_phep_tinh_noi._khung_that: the period comes from
    ticket_adapter.to_legacy_obj on an LLM-shaped ticket, validated by
    hieu_cau.kiem_khung on that legacy obj. The ticket's thoi_gian
    nguyen_van is in the question's own language. No hand-written thoi_gian.
    The raw adapter frame is carried (not the validated frame):
    hieu_cau._kiem_khung reads a legacy plan's period only when its khung
    carries loai_cau, and select() then validates it with kiem_khung.
    The loai_cau tag is the validated frame's own kind.
    The ticket's flat period fields are hoisted back onto thoi_gian: the
    adapter folds them into a nested moc, but the ticket schema carries
    them flat, and the fake-Groq round trip (to_ticket) copies only flat
    str fields -- without thang_nguyen_van the adapter cannot rebuild
    the moc and doi_moc answers HoiLai('moc_la')."""
    from app.planner import ticket_adapter as _ta
    from app.planner.hieu_cau import kiem_khung as _kk
    _ticket = {"loai_cau": "du_lieu", "cong_cu": tool, "chi_so": ["x"],
               "thoi_gian": copy.deepcopy(tg)}
    _legacy = _ta.to_legacy_obj(_ticket)
    _frame = _kk(_legacy, text, {})
    if not _frame:
        raise AssertionError("E674: ticket frame does not validate: %r" % (tg,))
    _khung = dict(_legacy.get("khung") or {})
    _khung["loai_cau"] = _frame["kind"]
    _tg = _khung.get("thoi_gian") if isinstance(_khung.get("thoi_gian"), dict) else {}
    for _f in ("don_vi", "vi_tri", "so_nguyen_van", "ngay_nguyen_van",
               "thang_nguyen_van", "nam_nguyen_van", "bat_dau", "ket_thuc",
               "tu_nguyen_van", "den_nguyen_van"):
        if isinstance(tg.get(_f), str) and tg[_f]:
            _tg[_f] = tg[_f]
    return _khung


M1861 = "G5592-RA0-CW"
CAU_1861 = "tổng sản lượng g5592-ra0-cw từ đầu tháng 10"
# Danh muc ma gia cua TMS (FAC01) va DJVN (DJVN1): khong lay tu kho that
DM_TMS = [("model", M1861), ("vat_tu", M1861), ("vat_tu", "AB12-345"), ("line", "CA01"), ("line", "X1Y2"),
          ("model", "X1Y2"), ("may", "TMS-029-0001"), ("cong_doan", "PR01"), ("tram", "WS0101"), ("loi", "AE00006")]
DM_DJ = [("model", "G5095-A00-002"), ("line", "DA01")]
CM_TMS = tt.tao_chi_muc_ma(DM_TMS)
CM_DJ = tt.tao_chi_muc_ma(DM_DJ)
MAY_TMS = [
    {"factory": "FAC01", "equipment_code": "TMS-029-0001", "equipment_name": "CAS01-110 (Air Leak Test)",
     "equipment_class_name": "Air Leak Tester", "state": "RUNNING"},
    {"factory": "FAC01", "equipment_code": "TMS-030-0001", "equipment_name": "CAS01-110 (Air leak test 2)",
     "equipment_class_name": "Air Leak Tester", "state": "RUNNING"},
]


def pl(text, fac="TMS", cm=CM_TMS, khac=None, chon=None):
    return tt.phan_loai_ma_go(text, fac, cm, khac, chon=chon)


# ============================================================================ A. thuc_the thuan
def phan_a():
    # ma go: lop dau vao
    for q in [CAU_1861, "tổng sản lượng G5592-RA0-CW từ đầu tháng 10", "total output of g5592-ra0-cw this month",
              "G5592-RA0-CW의 생산량 이번 달", "sản lượng ＧＡ５５９２-ＲＡ０-ＣＷ".replace("ＧＡ", "Ｇ"),
              "sản lượng (g5592-ra0-cw) tháng 10?", "sản lượng g5592-ra0-cw, tháng 10"]:
        r = pl(q)
        check("A1 1861 ra model: %r -> %s" % (q, r["chon"]),
              [(c["ma"], c["khoa"]) for c in r["chon"]] == [(M1861, "modelCode")] and not r["mo_ho"]
              and not r["khong_thay"])
    r = pl("sản lượng g5592ra0cw tháng 10")
    check("A2 khong gach van khop khoa", [c["ma"] for c in r["chon"]] == [M1861])
    r = pl("sản lượng g5592​-ra0-cw tháng 10")
    check("A3 ZWSP trong ma", [c["ma"] for c in r["chon"]] == [M1861])
    check("A4 vat tu thuan -> materialCode", [(c["ma"], c["khoa"]) for c in pl("nhập kho ab12-345 tháng 9")["chon"]]
          == [("AB12-345", "materialCode")])
    check("A5 line -> lineCode", [(c["ma"], c["khoa"]) for c in pl("sản lượng ca01 hôm qua")["chon"]]
          == [("CA01", "lineCode")])
    r = pl("sản lượng x1y2 hôm qua")
    check("A6 trung line + model -> mo_ho 2 lua chon, khong chon",
          not r["chon"] and len(r["mo_ho"]) == 1 and {u["khoa"] for u in r["mo_ho"][0]["lua_chon"]}
          == {"lineCode", "modelCode"})
    r = pl("sản lượng x1y2 hôm qua", chon=["modelCode=X1Y2"])
    check("A7 nguoi dung bam modelCode=X1Y2 -> chot", [(c["ma"], c["khoa"]) for c in r["chon"]]
          == [("X1Y2", "modelCode")] and not r["mo_ho"])
    r = pl("sản lượng zz99-1 tháng 10")
    check("A8 khong thay -> khong_thay", r["khong_thay"] == ["zz99-1"] and not r["chon"])
    cau = tt.cau_khong_thay_ma(r, True)
    check("A9 cau khong thay neu danh muc + nha may: %s" % cau,
          all(x in cau for x in ("zz99-1", "line", "model", "vật tư", "máy", "công đoạn", "TMS")))
    check("A9b tieng Anh", "TMS" in tt.cau_khong_thay_ma(r, False) and "line" in tt.cau_khong_thay_ma(r, False))
    r = pl("sản lượng g5095-a00-002 tháng 10", khac={"DJVN1": CM_DJ})
    check("A10 ma cua nha may khac -> goi y, khong chon",
          not r["chon"] and not r["khong_thay"] and r["nha_may_khac"]
          and r["nha_may_khac"][0]["nha_may"] == "DJVN" and r["nha_may_khac"][0]["loai"] == "model")
    c2 = tt.cau_ma_nha_may_khac(r, True)
    check("A11 cau goi y nha may khac khong tu doi: %s" % c2, "DJVN" in c2 and "không tự đổi" in c2)
    for q in ["lỗi AE00006 tháng 9", "trạm WS0101 hôm qua"]:
        r = pl(q)
        check("A12 ma tram / ma loi -> khong lam gi: %r" % q,
              not r["chon"] and not r["mo_ho"] and not r["khong_thay"])
    for q in ["sản lượng từ 19h04 đến 20h04", "sản lượng q3 2026", "sl t10", "sản lượng 8/2026", "OEE 95% FAC01",
              "sản lượng tms tháng 10", "sản lượng 100pcs", "top 5 line"]:
        r = pl(q)
        check("A13 khong phai ma -> khong bao: %r (%s)" % (q, r["khong_thay"]),
              not r["khong_thay"] and not r["mo_ho"] and not r["nha_may_khac"])
    for cm in (None, {}, tt.tao_chi_muc_ma([]), "rac", 5):
        r = pl(CAU_1861, cm=cm)
        check("A14 chi muc rong / rac -> rong (%r)" % (cm,),
              not r["chon"] and not r["mo_ho"] and not r["khong_thay"] and not r["nha_may_khac"])
    for q in [None, 5, "", "\ud800", "\ud800g5592-ra0-cw", ["x"]]:
        try:
            r = pl(q)
            ok = isinstance(r, dict)
        except Exception as e:  # noqa: BLE001
            ok, r = False, e
        check("A15 dau vao rac khong nem loi: %r" % (q,), ok)
    t0 = time.process_time()
    tt.ma_go_trong_cau("g5592-" * 4000 + "x")
    tt.ma_go_trong_cau("a1-" * 7000)
    pl("sản lượng " + "ab1-" * 5000)
    check("A16 20.000 ky tu < 0.2 s (%.3f)" % (time.process_time() - t0), time.process_time() - t0 < 0.2)
    # nha may: reviewer (a)
    r = tt.nhan_dien("sản lượng nhà máy ABC hôm qua", "TMS")
    check("A17 'nha may ABC' + ngu canh TMS -> khong dung TMS, hoi lai", r["factory"] == ""
          and r["hoi_lai_nha_may"] == ["ABC"])
    r = tt.nhan_dien("sản lượng hôm qua", "TMS")
    check("A18 cau khong neu nha may -> ngu canh", r["factory"] == "FAC01" and r["hoi_lai_nha_may"] == [])
    check("A19 ten_nha_may_go", tt.ten_nha_may_go("thế còn TMS ?") == ["TMS"] and tt.ten_nha_may_go("RA01") == []
          and tt.ten_nha_may_go("NXT-01") == [] and tt.ten_nha_may_go("TMS-029-0001") == []
          and tt.ten_nha_may_go("dj vn") == ["DJVN"] and tt.ten_nha_may_go(None) == [])
    check("A20 ten_nha_may_go giu ten khac nhau cung ma API", tt.ten_nha_may_go("TMS và FAC01") == ["TMS", "FAC01"])
    # cache chi muc may: reviewer (b)
    tt._CI_CACHE.clear()
    dm = list(MAY_TMS)
    a = tt._chia_danh_muc(dm, "FAC01", tt._cfg_load())
    b = tt._chia_danh_muc(dm, "FAC01", tt._cfg_load())
    c = tt._chia_danh_muc(list(MAY_TMS), "FAC01", tt._cfg_load())
    check("A21 chi muc may cache theo (danh muc, nha may)", a is b and c is not a)
    check("A22 tim_may dung cache van dung ket qua", (tt.tim_may("máy airleak test 1", "TMS", dm)["chon"] or {})
          .get("ma") == "TMS-029-0001")
    # nap_danh_muc_ma voi kho gia
    phan_a_kho()


class _Rec(dict):
    pass


class _Conn:
    def __init__(self, hong=()):
        self.hong = hong
        self.sql = []

    async def fetch(self, sql, *args):
        self.sql.append((sql, args))
        for h in self.hong:
            if h in sql:
                raise RuntimeError("cot khong co")
        if "dim_material" in sql and "model_code" in sql:
            return [_Rec(model_code=M1861)]
        if "dim_org" in sql and "line_code" in sql:
            return [_Rec(line_code="CA01")]
        return []


def phan_a_kho():
    from app.adapters import dw_reader

    goc = dw_reader._ket_noi
    conn = _Conn(hong=("dim_equipment",))

    @contextlib.asynccontextmanager
    async def kn():
        yield conn

    try:
        dw_reader._ket_noi = kn
        tt._MA_CACHE.clear()
        cm = asyncio.run(tt.nap_danh_muc_ma("TMS"))
        check("A23 nap: ma API $1 = FAC01, chi tham so $1", conn.sql and all(a == ("FAC01",) for _, a in conn.sql)
              and all("$2" not in s for s, _ in conn.sql))
        check("A24 nap: danh muc hong (may) khong vao da_tim, danh muc khac van co",
              "may" not in cm["da_tim"] and "model" in cm["da_tim"] and "line" in cm["da_tim"]
              and tt._khoa_ma(M1861) in cm["theo_khoa"])
        n = len(conn.sql)
        asyncio.run(tt.nap_danh_muc_ma("TMS"))
        check("A25 nap: cache (khong doc lai)", len(conn.sql) == n)

        @contextlib.asynccontextmanager
        async def kn_loi():
            raise dw_reader.DwUnavailable("tat")
            yield None  # noqa

        dw_reader._ket_noi = kn_loi
        tt._MA_CACHE.clear()
        cm = asyncio.run(tt.nap_danh_muc_ma("DJVN"))
        check("A26 kho tat -> chi muc rong, khong nem loi", cm == {"theo_khoa": {}, "da_tim": []})
        check("A27 nha may rong -> rong", asyncio.run(tt.nap_danh_muc_ma("")) == {"theo_khoa": {}, "da_tim": []})
    finally:
        dw_reader._ket_noi = goc
        tt._MA_CACHE.clear()
    for loai, sql in tt.SQL_DANH_MUC_MA:
        check("A28 SQL %s chi doc core.*, chi $1, khong ;" % loai,
              loai in tt.LOAI_MA and "core." in sql and ";" not in sql and "$2" not in sql and "$1" in sql
              and sql.lstrip().upper().startswith("SELECT"))


# ============================================================================ B. planner._ap_ma_go
def _merge(params, ma_go, bo=None, text=CAU_1861):
    plan = {"params": dict(params)}
    req = {"_ma_go": ma_go, "_ten_goi_bo": bo or {}, "original_input": text, "context": {"factoryCode": "TMS"}}
    PlannerThat._merge_ten_goi(plan, req)
    return plan["params"]


def phan_b():
    p = _merge({"factoryCode": "TMS", "lineCode": "G5592-RA0-CW"}, {M1861: "modelCode"})
    check("B1 1861: lineCode = ma model -> bo, modelCode dat (%s)" % p,
          "lineCode" not in p and p.get("modelCode") == M1861)
    p = _merge({"factoryCode": "TMS", "lineCode": "g5592-ra0-cw", "lineName": "x"}, {M1861: "modelCode"})
    check("B2 khac hoa / thuong van bo", "lineCode" not in p and p.get("modelCode") == M1861)
    p = _merge({"lineCodes": ["CA01", M1861]}, {M1861: "modelCode"})
    check("B3 list: chi bo ma model", p.get("lineCodes") == ["CA01"] and p.get("modelCode") == M1861)
    p = _merge({"lineCode": "CA01"}, {"CA01": "lineCode"})
    check("B4 loai dung giu nguyen", p.get("lineCode") == "CA01")
    p = _merge({}, {"AB12-345": "materialCode", "CD34-567": "materialCode"})
    check("B5 >= 2 ma cung loai -> khong lay mot", "materialCode" not in p)
    p = _merge({}, {M1861: "modelCode"}, bo={"modelCode": [M1861, "X1Y2"]})
    check("B6 khoa bo -> khong dat", "modelCode" not in p)
    p = _merge({"lineCode": "CA01"}, {"x": "khoa_la", 5: "modelCode", "": "lineCode"})
    check("B7 _ma_go rac khong nem loi, khong doi", p.get("lineCode") == "CA01")
    p = _merge({"equipment": "TMS-029-0001"}, {"TMS-029-0001": "equipmentCode"})
    check("B8 equipmentCode dat", p.get("equipmentCode") == "TMS-029-0001")
    # ke hoach schema that: LLM xep line -> to_semantic_plan -> merge
    plan = ts.to_semantic_plan({"kind": "data", "tool": "san_luong", "entity": "production",
                                "args": {"factory": "TMS", "line": M1861}}, CAU_1861)
    PlannerThat._merge_ten_goi(plan, {"_ma_go": {M1861: "modelCode"}, "_ten_goi_bo": {}, "original_input": CAU_1861,
                                      "context": {"factoryCode": "TMS"}})
    check("B9 ke hoach schema 1861: modelCode, khong lineCode (%s)" % plan["params"],
          plan["params"].get("modelCode") == M1861 and "lineCode" not in plan["params"])


# ============================================================================ C. app._kiem_ma_go
class Kho:
    ma = {"FAC01": CM_TMS, "DJVN1": CM_DJ}
    may = {"FAC01": MAY_TMS, "DJVN1": [{"factory": "DJVN1", "equipment_code": "DJ-001-0001",
                                         "equipment_name": "Press 1", "state": "RUNNING"}]}
    goi = 0
    loi = False

    @staticmethod
    async def nap_ma(fac):
        Kho.goi += 1
        if Kho.loi:
            raise RuntimeError("kho hong")
        return Kho.ma.get(tt.api_code(fac), tt.tao_chi_muc_ma([]))

    @staticmethod
    async def nap_may(fac):
        if Kho.loi:
            raise RuntimeError("kho hong")
        return Kho.may.get(tt.api_code(fac), [])


GOC = {"ma": tt.nap_danh_muc_ma, "may": tt.nap_danh_muc_may, "dw": os.environ.get("DW_READ_ENABLED")}


def kho_gia():
    tt.nap_danh_muc_ma = Kho.nap_ma
    tt.nap_danh_muc_may = Kho.nap_may
    os.environ["DW_READ_ENABLED"] = "true"


def kho_that():
    tt.nap_danh_muc_ma = GOC["ma"]
    tt.nap_danh_muc_may = GOC["may"]
    if GOC["dw"] is None:
        os.environ.pop("DW_READ_ENABLED", None)
    else:
        os.environ["DW_READ_ENABLED"] = GOC["dw"]


SX = {"kind": "data", "tool": "san_luong", "entity": "production", "args": {"factory": "TMS"}}
DM = {"kind": "data", "tool": "dung_may", "entity": "loss_time", "args": {"factory": "TMS"}}


def km(text, plan=None, fac="TMS", chon=None, quyen=None):
    """quyen: nha may khac nguoi hoi CO QUYEN (luot 2b, chu SP 16/10) — gia lap ket qua kiem token; None = khong
    quyen (mac dinh an toan). Kiem token that: tests/test_b65_7_luot2b.py."""
    import copy
    goc = appmod._nha_may_co_quyen

    async def _q(fac_api, tool_plan):
        return [x for x in (quyen or []) if x != fac_api]
    appmod._nha_may_co_quyen = _q
    try:
        return asyncio.run(appmod._kiem_ma_go(text, fac, copy.deepcopy(plan) if plan else plan, chon, "vi"))
    finally:
        appmod._nha_may_co_quyen = goc


def phan_c():
    kho_gia()
    try:
        r = km(CAU_1861, SX)
        check("C1 1861 -> ma_go modelCode, khong hoi (%s)" % r, r.get("ma_go") == {M1861: "modelCode"}
              and not r.get("hoi"))
        r = km("sản lượng x1y2 hôm qua", SX)
        check("C2 trung loai -> hoi lai co lua chon khoa=ma", r.get("hoi") and r["hoi"][0] == "ma_go_mo_ho"
              and {o["value"] for o in r["hoi"][2]} == {"lineCode=X1Y2", "modelCode=X1Y2"})
        r = km("sản lượng x1y2 hôm qua", SX, chon=["lineCode=X1Y2"])
        check("C3 bam lua chon -> chot line", r.get("ma_go") == {"X1Y2": "lineCode"} and not r.get("hoi"))
        r = km("sản lượng g5095-a00-002 tháng 10", SX, quyen=["FAC01", "DJVN1"])
        check("C4 ma cua DJVN hoi trong TMS -> goi y, khong tu doi (%s)" % (r.get("hoi") or ("",))[0],
              r.get("hoi") and r["hoi"][0] == "ma_go_nha_may_khac" and "DJVN" in r["hoi"][1] and not r.get("ma_go"))
        r = km("sản lượng zz99-1 tháng 10", SX)
        check("C5 khong thay -> khong chan, kq.khong_thay", not r.get("hoi") and r["kq"]["khong_thay"] == ["zz99-1"])
        r = km("sản lượng máy airleak test 1 hôm qua", SX)
        check("C6 1860: may + san_luong -> chua ho tro, neu ten may (%s)" % (r.get("hoi") or ("", ""))[1][:120],
              r.get("hoi") and r["hoi"][0] == "may_chua_ho_tro" and "TMS-029-0001" in r["hoi"][1]
              and "CAS01-110 (Air Leak Test)" in r["hoi"][1] and "chưa hỗ trợ" in r["hoi"][1])
        plan = {"kind": "data", "tool": "dung_may", "entity": "loss_time", "args": {"factory": "TMS"}}
        r = asyncio.run(appmod._kiem_ma_go("dừng máy airleak test 1 hôm qua", "TMS", plan, None, "vi"))
        check("C7 may + dung_may -> equipmentCode + args.equipment", r.get("ma_go") == {"TMS-029-0001": "equipmentCode"}
              and plan["args"].get("equipment") == "TMS-029-0001" and not r.get("hoi"))
        r = km("dừng máy air leak test hôm qua", DM)
        check("C8 ten may mo ho -> hoi lai 2 may", r.get("hoi") and r["hoi"][0] == "may_mo_ho" and len(r["hoi"][2]) == 2)
        r = km("dừng máy TMS-029-0001 hôm qua", DM)
        check("C9 ma may go thang -> equipmentCode", r.get("ma_go") == {"TMS-029-0001": "equipmentCode"})
        r = km("dừng máy air leak test 7 hôm qua", DM)
        check("C10 so may khong co -> hoi lai, khong doan", r.get("hoi") and r["hoi"][0] == "may_khong_thay")
        r = km("dừng máy airleak test 1 hôm qua", DM, fac="DJVN", quyen=["FAC01", "DJVN1"])
        check("C11 may TMS hoi o DJVN -> goi y TMS, khong tu doi", r.get("hoi") and r["hoi"][0] == "may_khong_thay"
              and "TMS" in r["hoi"][1] and not r.get("ma_go"))
        r = km("dừng máy airleak test 1 và máy air leak test 2 hôm qua", DM)
        check("C12 >= 2 may + cong cu co may -> khong lay mot (duong cu)", not r.get("ma_go") and not r.get("hoi"))
        r = km("sản lượng hôm qua", SX)
        check("C13 cau khong ma / may -> rong", not r.get("ma_go") and not r.get("hoi"))
        r = km(CAU_1861, None)
        check("C14 khong ke hoach (bo chon None) -> van dat ma_go", r.get("ma_go") == {M1861: "modelCode"})
        r = km(CAU_1861, SX, fac=None)
        check("C15 nha may chua ro -> {}", r == {})
        os.environ["DW_READ_ENABLED"] = "false"
        n = Kho.goi
        r = km(CAU_1861, SX)
        check("C16 doc kho tat -> {} va khong goi kho", r == {} and Kho.goi == n)
    finally:
        kho_that()


# ============================================================================ D. qua /analyze
def phan_d():
    client = TestClient(appmod.app, raise_server_exceptions=False)
    goc_exec = Planner.execute
    kho_gia()
    try:
        p1861 = {"kind": "data", "tool": "san_luong", "entity": "production",
                 "args": {"factory": "TMS", "line": M1861, "from": "2026-10-01", "to": HOM_NAY},
                 "khung": _khung_that("san_luong", _TG_TU_DAU_THANG_10, CAU_1861)}
        code, b = ask(client, CAU_1861, p1861, "b657a")
        req = Planner.requests[0] if Planner.requests else {}
        check("D1 1861 qua /analyze -> planner nhan _ma_go modelCode (%s %s)" % (code, req.get("_ma_go")),
              code == 200 and req.get("_ma_go") == {M1861: "modelCode"})
        tp = req.get("_tool_plan") or p1861
        plan = ts.to_semantic_plan(tp, CAU_1861)
        PlannerThat._merge_ten_goi(plan, req)
        check("D2 ke hoach that 1861: modelCode, khong lineCode (%s)" % plan["params"],
              plan["params"].get("modelCode") == M1861 and "lineCode" not in plan["params"])

        # bang rong: neu bo loc, khong doan ly do
        async def rong(request):
            Planner.requests.append(request)
            dec = {"entity": "production", "action": "statistic", "group_by": [], "template_id": "x",
                   "adapter": "oee", "viz": "table",
                   "filters": {"factoryCode": "TMS", "from": "2026-10-01", "to": "2026-10-05", "modelCode": M1861}}
            return {"data": [], "count": 0, "_execution_plan": dec, "_semantic_plan": None}

        Planner.execute = staticmethod(rong)
        code, b = ask(client, CAU_1861, p1861, "b657b")
        txt = str(b.get("chat_text") or b.get("analysis") or "")
        allt = str(b)
        check("D3 bang rong neu bo loc: nha may, ky, model, chi so (%s)" % txt[:300],
              code == 200 and "Bộ lọc đã dùng" in allt and M1861 in allt and "TMS" in allt and "sản lượng" in allt)
        check("D4 bang rong khong doan 'chua nhap' / 'cap quyen'",
              "chưa nhập" not in allt and "cấp quyền" not in allt and "nhập đủ" not in allt)
        pz = dict(p1861, args=dict(p1861["args"], line="ZZ99-1"))
        code, b = ask(client, "tổng sản lượng zz99-1 từ đầu tháng 10", pz, "b657c")
        allt = str(b)
        check("D5 ma khong co trong danh muc nao -> cau rong neu danh muc + nha may",
              code == 200 and "zz99-1" in allt and "danh mục" in allt and "công đoạn" in allt)
        Planner.execute = goc_exec
        # may + san_luong -> chua ho tro, 0 planner
        code, b = ask(client, "sản lượng máy airleak test 1 hôm qua", dict(SX, args={"factory": "TMS"}), "b657d")
        check("D6 1860 may + san_luong -> chua ho tro, 0 planner, 0 MES (%s)" % str(b.get("chat_text"))[:100],
              code == 200 and not Planner.requests and Dem.mes == 0 and "chưa hỗ trợ" in str(b.get("chat_text"))
              and "TMS-029-0001" in str(b.get("chat_text"))
              and (b.get("abstain") or {}).get("reason") == "may_chua_ho_tro")
        code, b = ask(client, "sản lượng x1y2 hôm qua", dict(SX, args={"factory": "TMS"}), "b657e")
        check("D7 trung loai -> needs_name, 0 planner", code == 200 and b.get("needs_name") and not Planner.requests
              and len(b.get("name_options") or []) == 2)
        # danh muc nem loi -> duong cu (planner van chay, khong _ma_go)
        Kho.loi = True
        code, b = ask(client, CAU_1861, p1861, "b657f")
        check("D8 danh muc nem loi -> duong cu (%s)" % code, code == 200 and len(Planner.requests) >= 1
              and "_ma_go" not in Planner.requests[0])
        Kho.loi = False
    finally:
        Planner.execute = goc_exec
        Kho.loi = False
        kho_that()


# ============================================================================ E. _empty_result_message
def phan_e():
    E = appmod._empty_result_message
    p = {"entity": "production", "filters": {"factoryCode": "TMS", "from": "2026-10-01", "to": "2026-10-05",
                                              "modelCode": M1861}}
    m = E(p, "vi")
    check("E1 dong bo loc vi: %s" % m, "Bộ lọc đã dùng" in m and "model %s" % M1861 in m and "nhà máy TMS" in m
          and "chỉ số" in m)
    m = E(p, "en")
    check("E2 dong bo loc en", "Filters used" in m and M1861 in m)
    m = E(dict(p, _empty_note="Bảng nhu cầu tháng này chưa duyệt."), "vi")
    check("E3 nhanh _empty_note van neu bo loc", m.startswith("Bảng nhu cầu") and "Bộ lọc đã dùng" in m)
    p2 = {"entity": "defect", "filters": {"factoryCode": "TMS", "from": HOM_NAY, "to": HOM_NAY,
                                           "lineCode": "CA01", "equipmentCode": "TMS-029-0001"}}
    m = E(p2, "vi")
    check("E4 ky mo: khong doan 'nhap du', van noi chua ket thuc: %s" % m,
          "nhập đủ" not in m and "chưa kết thúc" in m and "line CA01" in m and "máy TMS-029-0001" in m)
    check("E5 en ky mo khong doan", "fully entered" not in E(p2, "en") and "still open" in E(p2, "en"))
    check("E6 ke hoach rac khong nem loi", isinstance(E(None, "vi"), str) and isinstance(E({"filters": 5}, "vi"), str))
    src = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
    i = src.index("if isinstance(result, list) and len(result) == 0:\n            # An honest empty answer")
    nhanh = src[i:src.index("if isinstance(result, list) and len(result) > 0:", i)]
    fn = src[src.index("def _empty_result_message"):src.index("def _dong_bo_loc")]
    for bad in ("chưa nhập", "cấp quyền", "nhập đủ", "fully entered", "cannot access"):
        check("E7 grep nhanh rong / _empty_result_message khong co %r" % bad, bad not in nhanh and bad not in fn)


# ============================================================================ F. grep gac
def phan_f():
    # E300B: app/planner/semantic_resolver.py da xoa, bo khoi danh sach gac.
    for f in ("app/app.py", "app/services/data_freshness.py",
              "app/planner/tool_selector.py"):
        s = open(os.path.join(BACKEND, f), encoding="utf-8").read()
        check("F1 %s: 0 vong re.findall [A-Z][A-Z0-9_]{1,15}" % f,
              not re.search(r"re\.findall\(r\"\[A-Z\]\[A-Z0-9_\]\{1,15\}", s))
    for f, ham in (("app/app.py", "def _first_factory_code"), ("app/app.py", "def _unknown_factory_in_text"),
                   ("app/services/data_freshness.py", "def factories_in"),
                   ("app/planner/tool_selector.py", "def _ten_nha_may_trong"), ("app/ca_nhan.py", "def _la_nha_may")):
        s = open(os.path.join(BACKEND, f), encoding="utf-8").read()
        i = s.index(ham)
        check("F2 %s %s goi thuc_the" % (f, ham), "thuc_the" in s[i:i + 1500])
    s = open(os.path.join(BACKEND, "app", "planner", "thuc_the.py"), encoding="utf-8").read().lower()
    for bad in ("leak", "cas01", "tms-0", "airleak", "fac01", "djvn", "g5592"):
        check("F3 thuc_the.py khong co %r" % bad, bad not in s)


# ============================================================================ G. ca bien: regex cu vs mot cua
def _first_cu(text):
    """Ban chep _first_factory_code truoc B65-7 luot 2 (de so tung cau)."""
    from app.planner.scope_filters import is_factory_code
    for cand in re.findall(r"[A-Z][A-Z0-9_]{1,15}(?!-)", str(text or "").upper()):
        if is_factory_code(cand):
            return cand
    return None


def phan_g():
    # ca-bien 1.34: gom regex rai rac ve mot cua -> chay ban cu va ban moi tren cung danh sach cau, so tung cau
    cau = ["sản lượng TMS hôm nay", "DJVN tháng 9", "tms", "line CA01 của TMS", "thế còn DJVN?", "xtms tháng 9",
           "TMS, DJVN", "sản lượng hôm qua", "TMS​ tháng 9", " tms ", "nhà máy TMS", "factory DJVN output",
           "DJVN 공장 생산량", "RA01 hôm qua", "OEE 95% line FC01", None, "", "\ud800TMS"]
    for q in cau:
        check("G1 _first_factory_code moi == cu: %r (%s / %s)" % (q, appmod._first_factory_code(q), _first_cu(q)),
              appmod._first_factory_code(q) == _first_cu(q))
    # lech co chu dich (ghi ro): ma may "TMS-..." khong con la nha may; "dj vn" (cach) nay nhan
    check("G2 lech co chu dich: 'TMS-029-0001' cu ra %r, moi None" % _first_cu("TMS-029-0001"),
          appmod._first_factory_code("máy TMS-029-0001") is None)
    check("G3 lech co chu dich: 'dj vn' moi ra DJVN", appmod._first_factory_code("sản lượng dj vn") == "DJVN")
    check("G4 nha may la van hoi", appmod._unknown_factory_in_text("sản lượng nhà máy ABC") == "ABC"
          and appmod._unknown_factory_in_text("sản lượng nhà máy TMS") is None
          and appmod._unknown_factory_in_text("nhà máy nào nhiều lỗi") is None
          and appmod._unknown_factory_in_text(None) is None)
    # ca-bien 2.39 / 2.53: NBSP quanh ma giu; Cc chen GIUA ma khong gop thanh ma hop le
    r = pl("sản lượng\xa0g5592-ra0-cw\xa0tháng 10")
    check("G5 NBSP quanh ma van khop", [c["ma"] for c in r["chon"]] == [M1861])
    for q in ["sản lượng g5592\x00-ra0-cw", "sản lượng g5592\x0b-ra0-cw", "sản lượng g5592�-ra0-cw"]:
        r = pl(q)
        check("G6 Cc / U+FFFD giua ma khong gop thanh %s: %r" % (M1861, q), M1861 not in [c["ma"] for c in r["chon"]])


if __name__ == "__main__":
    import logging

    logging.disable(logging.CRITICAL)
    install()
    try:
        phan_a()
        phan_b()
        phan_c()
        phan_d()
        phan_e()
        phan_f()
        phan_g()
    finally:
        restore()
        kho_that()
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
