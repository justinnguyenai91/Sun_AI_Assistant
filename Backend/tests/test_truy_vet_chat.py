# -*- coding: utf-8 -*-
"""B10b-2c — noi truy vet (app/dw/truy_vet.py) vao chat: luat dinh tuyen, dw_reader.truy_vet (danh sach trang SQL),
truy_vet_service (cau tra loi dung bang ma, bang phang, do chac), POST /analyze THAT qua TestClient.

Chi thay: groq_keys / llm_router / intent_parser / generate_analysis (dem luot — duong truy vet phai 0 luot),
context_manager (bo nho), mes_gateway.request (kiem token: 200 / 403), dw_reader.snapshot_date, dw_reader.truy_vet
(goi tv.nguoc / tv.xuoi THAT tren kho gia cua tests/test_truy_vet.py -> moi so / ma tu thu vien).
Phu: lop cau (truy vet manh / yeu / "dung vao", ca am hoi_sau / tra_kho / cau thuong co chu "lo" / "nhan"), thieu ma
-> hoi lai, ma dieu khien / vo hinh / > 100 ky tu / danh sach, nhieu ma; SQL ngoai danh sach trang bi chan (ca dot
bien sql_* cua thu vien); "co the da dung" + cau NCC theo vat tu; bi_cat / khong_tim_thay / khong_noi_duoc (ly_do
nguyen van); FAC01 khong thay nhan DJVN1; cong kho hong -> duong cu + ghi chu, 0 SQL kho; 0 luot LLM.
Chay:  python tests/test_truy_vet_chat.py   (tu thu muc Backend). Khong goi Groq / MES / sun_dw / Redis / DB.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import contextlib
import io
import json
import logging
import os
import sys
import time
from datetime import date

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

PROD_TMS = "http://172.17.0.1:19083"
PROD_DJVN = "http://172.17.0.1:19084"
TEST_FAC = "http://113.test:9082"
TEST_DJVN = "http://113.test:9083"
BASES = {"TMS": PROD_TMS, "FAC01_PROD": PROD_TMS, "DJVN": PROD_DJVN, "DJVN1_PROD": PROD_DJVN,
         "FAC01": TEST_FAC, "FAC01_TEST": TEST_FAC, "FAC01_CLOUD": TEST_FAC,
         "DJVN1": TEST_DJVN, "DJVN1_TEST": TEST_DJVN, "DJVN1_CLOUD": TEST_DJVN}
USER_TOK = "tokB10b2c-Nguoi-Hoi-51ab"
SVC_TOK = "tokB10b2c-DichVu-0000"
API_KEY = "khoa-thu-b10b2c"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
    "DW_READER_PASSWORD": "Pw!b10b2c#x", "MES_FACTORY_BASE_URLS": json.dumps(BASES),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": SVC_TOK,
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b10b2c:x@127.0.0.1:1/khong_co",
}
POP = ("DW_READ_TIMEOUT_S", "MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN")
SAVED = {k: os.environ.get(k) for k in list(ENV) + list(POP)}
os.environ.update(ENV)
for _k in POP:
    os.environ.pop(_k, None)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app import response_blocks as rb  # noqa: E402
from app.adapters import dw_reader, mes_gateway  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters import truy_vet_service as tvs  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.dw import truy_vet as tv  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
import _fake_selector as fs  # noqa: E402  (1B gate F)


def _fixture():
    """Kho gia + kho_mau cua tests/test_truy_vet.py (chi phan dinh nghia, KHONG chay cac ca cua bo do)."""
    src = open(os.path.join(BACKEND, "tests", "test_truy_vet.py"), encoding="utf-8").read()
    src = src[:src.index("# ----------------------------------------------------------------------------- dau vao")]
    # Bo dong boc lai sys.stdout cua bo do: boc hai lan thi wrapper cu bi thu gom va dong luon buffer
    src = src.replace('sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")', "")
    ns = {"__name__": "fixture_truy_vet", "__file__": os.path.join(BACKEND, "tests", "test_truy_vet.py")}
    exec(compile(src, "test_truy_vet.py(fixture)", "exec"), ns)
    return ns["kho_mau"]


kho_mau = _fixture()

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ----------------------------------------------------------------------------- 1. hop dong phieu (E138-R5B)
# Ban cu kiem truy_vet_plan(q) — bo doc cau tho da bi bo o V1 (C5). Hop dong moi: ma / chieu / ten
# lay tu PHIEU cua LLM (doi_tuong + pham_vi huong) qua ticket_adapter; phieu khong co doi tuong thi
# hoi lai [ma], ke ca khi cau tho co chuoi giong ma. Bang phieu duoi day viet tay theo tung ca.
from app.planner import ticket_adapter as _ta  # noqa: E402


def _ticket(loai=None, ma=None, huong=None, nha_may="", cong_cu="truy_vet"):
    t = {"loai_cau": "du_lieu", "cong_cu": cong_cu, "chi_so": [], "y_dinh": "",
         "nha_may": nha_may, "nha_may_nguyen_van": nha_may,
         "thoi_gian": {"kieu": "khong_co", "nguyen_van": "", "don_vi": "", "vi_tri": "",
                       "so_nguyen_van": "", "ngay_nguyen_van": "", "thang_nguyen_van": "",
                       "nam_nguyen_van": "", "bat_dau": "", "ket_thuc": "",
                       "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "",
                       "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""},
         "doi_tuong": [], "pham_vi": [], "chia_theo": [],
         "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
         "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
         "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
         "tham_chieu": "khong", "thieu": [],
         "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}
    if loai is not None:
        t["doi_tuong"] = [{"loai": loai, "nguyen_van": ma}]
    if huong is not None:
        t["pham_vi"] = [{"khoa": "huong_truy_vet", "gia_tri": huong, "nguyen_van": ""}]
    return t


def plan_of(t, text=""):
    """Phieu -> plan qua dung duong select() dung (adapter -> normalize -> validate -> rule params).
    text chi la cau tho de doi chung: khong duoc doc de lay ma."""
    obj = ts._normalize_llm_obj(_ta.to_legacy_obj(t))
    plan = ts._validate(obj, {}, None, "")
    if plan is None:
        return None
    return ts._rule_tool_params(plan, text, {})


def dinh_tuyen():
    # Phieu nhan, khong pham_vi huong -> chieu nguoc, ten label_no
    for loai, ma, huong, ten, chieu in (
            ("nhan", "ABC123", None, "label_no", "nguoc"), ("nhan", "SP1", None, "label_no", "nguoc"),
            ("nhan", "SP-01.2", None, "label_no", "nguoc"), ("nhan", "ABC-12.3", None, "label_no", "nguoc"),
            ("serial", "778899", None, "serial_no", "serial"),  # KHOAN-412 contract (4.12)
            # Phieu lo -> chieu xuoi, ten lot_no; phieu nhan kem huong xuoi ("dung vao dau") -> xuoi
            ("lo", "L2026-01", None, "lot_no", "xuoi"), ("lo", "LOTA", None, "lot_no", "xuoi"),
            ("lo", "5566", None, "lot_no", "xuoi"),
            ("nhan", "M123", "xuoi", "label_no", "xuoi"), ("nhan", "VT1", "xuoi", "label_no", "xuoi"),
            # Huong o pham_vi thang huong mac dinh theo loai
            ("lo", "LOTA", "nguoc", "lot_no", "nguoc"), ("nhan", "SP9", "xuoi", "label_no", "xuoi")):
        p = plan_of(_ticket(loai, ma, huong))
        check("phieu %s %s huong=%s -> %s %s (%s)" % (loai, ma, huong, ten, chieu, p),
              p and "ma" not in (p.get("missing") or [])
              and p["args"].get("ma") == ma and p["args"].get("ten") == ten
              and p["args"].get("chieu") == chieu)
    # Nha may tren phieu (khong lay ma nhan lam nha may)
    p = plan_of(_ticket("nhan", "ABC123", nha_may="DJVN"))
    check("nha may DJVN tren phieu (%s)" % p, p and p["args"].get("factory") == "DJVN"
          and p["args"]["ma"] == "ABC123")
    # Phieu khong doi tuong -> hoi lai ma, KE CA khi cau tho co chuoi giong ma (khong doc cau tho)
    for text in ("truy vết nhãn ABC123", "trace label SP1", "lô LOTA dùng vào đâu", ""):
        p = plan_of(_ticket(), text)
        check("phieu rong + cau %r -> missing ma, khong bia ma (%s)" % (text, p),
              p and p.get("missing") == ["ma"] and not (p.get("args") or {}).get("ma"))
    # Phieu cong cu khac -> khong phai ke hoach truy_vet
    for cong_cu in ("san_luong", "hoi_sau", "tra_kho", ""):
        p = plan_of(_ticket("nhan", "SP1", cong_cu=cong_cu))
        check("phieu cong_cu=%r khong ra truy_vet (%s)" % (cong_cu, p),
              not (p and p.get("tool") == "truy_vet" and (p.get("args") or {}).get("ma") == "SP1"))
    # Truy vet manh khong ma nhung la cau hoi sau -> de hoi_sau (ham nay van con)
    check("E6 hoi_sau van la hoi_sau", (ts.hoi_sau_plan("vì sao lỗi line FC01 tháng 9/2026 tăng", {}) or {})
          .get("tool") == "hoi_sau")
    # Cau dai: duong phieu khong doc cau -> nhanh, khong vo
    plan_day = plan_of(_ticket("nhan", "A1"))
    for long_q in ("truy vết " + "nhãn " * 2000, "truy vết nhãn " + "A" * 10000, "lô " * 5000 + "dùng cho",
                   "truy vết " + "nhãn A1 " * 1500, "trace " + " " * 10000 + "label X1"):
        t0 = time.process_time()
        out = ts._rule_tool_params(dict(plan_day), long_q, {})
        d = time.process_time() - t0
        check("cau dai %d ky tu < 0.5 s, ma giu nguyen (%.3f)" % (len(long_q), d),
              d < 0.5 and (out.get("args") or {}).get("ma") == "A1")


# ----------------------------------------------------------------------------- 2. dw_reader.truy_vet (danh sach trang)
class FakeConn:
    """Ket noi asyncpg gia: fetch(sql, *params) -> kho gia (khong DB)."""

    def __init__(self, kho):
        self.kho = kho
        self.sql = []

    async def fetch(self, sql, *params):
        self.sql.append(sql)
        return self.kho.run(sql, list(params))


def dw_reader_part():
    check("danh sach trang = 10 cau sql_* cua thu vien", len(dw_reader.TRUY_VET_SQL) == 10)
    for s in dw_reader.TRUY_VET_SQL:
        check("cau trong danh sach trang chi loc factory = $1 va khong ';'", "$1" in s and ";" not in s)
    check("cau la bi chan", not dw_reader._sql_truy_vet_ok("SELECT 1"))
    check("cau trong danh sach + ';' bi chan", not dw_reader._sql_truy_vet_ok(tv.sql_po_info() + ";"))
    check("cau trong danh sach them duoi bi chan", not dw_reader._sql_truy_vet_ok(tv.sql_po_info() + " OR true"))
    check("khong phai chuoi bi chan", not dw_reader._sql_truy_vet_ok(None) and not dw_reader._sql_truy_vet_ok(b"x"))

    that_tv = REAL["truy_vet"]  # ham that (install() da thay dw_reader.truy_vet bang kho gia)
    kho = kho_mau()
    conn = FakeConn(kho)
    real_kn = dw_reader._ket_noi

    @contextlib.asynccontextmanager
    async def fake_kn():
        yield conn

    dw_reader._ket_noi = fake_kn
    try:
        out = asyncio.run(that_tv("FAC01", "nguoc", "SP1"))
        check("dw_reader.truy_vet nguoc SP1 ok + PO 500", out["trang_thai"] == "ok"
              and [x["id"] for x in out["po"]["nut"]] == [500])
        check("moi cau chay deu trong danh sach trang", all(s in dw_reader.TRUY_VET_SQL for s in conn.sql))
        out = asyncio.run(that_tv("FAC01", "xuoi", "LOTA", "lot_no"))
        check("xuoi lot LOTA -> PO 500, 501", sorted(x["id"] for x in out["po"]["nut"]) == [500, 501])
        # Dau vao xau -> DwUnavailable truoc SQL
        conn.sql = []
        for args in (("FAC01", "nguoc", "SP1", "lot_no"), ("FAC01", "ngang", "SP1"), ("TMS", "nguoc", "SP1"),
                     ("FAC01", "nguoc", "A\x00"), ("FAC01", "nguoc", "A" * 101), ("FAC01", "nguoc", "  "),
                     ("FAC01", "nguoc", 123)):
            try:
                asyncio.run(that_tv(*args))
                ok = False
            except dw_reader.DwUnavailable:
                ok = True
            check("dau vao xau %r -> DwUnavailable" % (args[:3],), ok)
        check("dau vao xau: 0 cau SQL", conn.sql == [])
        # Dot bien thu vien: sql_tim_nhan sinh cau khac -> bi chan, khong chay
        real = tv.sql_tim_nhan
        tv.sql_tim_nhan = lambda cot, v=tv.V: real(cot, v) + " OR 1=1"
        try:
            try:
                asyncio.run(that_tv("FAC01", "nguoc", "SP1"))
                ok = False
            except dw_reader.DwUnavailable as e:
                ok = "khong do truy_vet sinh" in str(e)
            check("dot bien SQL ngoai danh sach -> DwUnavailable", ok)
            check("dot bien: cau la khong toi ket noi", conn.sql == [])
        finally:
            tv.sql_tim_nhan = real
    finally:
        dw_reader._ket_noi = real_kn


# ----------------------------------------------------------------------------- 3. service thuan
def service_part():
    kho = kho_mau()
    out = tv.nguoc("FAC01", "SP1", kho.run)
    t = tvs.cau_tra_loi(out, "FAC01", date(2026, 10, 3), True)
    check("vi: co 'có thể đã dùng' (%r)" % t, "có thể đã dùng" in t)
    check("vi: moi 'đã dùng' deu sau 'có thể '", t.count("đã dùng") == t.count("có thể đã dùng"))
    check("vi: cau NCC theo vat tu", "NCC giao vật tư này, không biết lô nào" in t)
    check("vi: PO1, L01, MOD, LOTA, M1, PT60 tu du lieu", all(x in t for x in ("PO1", "L01", "MOD", "LOTA", "M1",
                                                                             "PT60", "PT61")))
    check("vi: nguon kho ban sao 03/10/2026", "kho bản sao 03/10/2026 (FAC01)" in t)
    check("vi: khong cat -> khong 'đã cắt'", "đã cắt" not in t)
    check("vi: so dem 3 nhan VT, 1 lo", "3 nhãn, 1 lô" in t)
    te = tvs.cau_tra_loi(out, "FAC01", None, False)
    check("en: 'may have been used' + supplier sentence + unknown date", "may have been used" in te
          and "which lot is unknown" in te and "unknown date" in te)
    rows = tvs.phang_hoa(out, True)
    secs = [r["section"] for r in rows]
    check("bang: du 6 section", set(secs) == {tvs.SEC_NHAN_SP, tvs.SEC_PO, tvs.SEC_LINE_MODEL, tvs.SEC_NHAN_VT,
                                              tvs.SEC_VAT_TU, tvs.SEC_NCC})
    vt = [r for r in rows if r["section"] == tvs.SEC_NHAN_VT]
    check("bang nhan VT: VT1..VT3, do chac qua_po", sorted(r["label_code"] for r in vt) == ["VT1", "VT2", "VT3"]
          and all("có thể đã dùng" in r["certainty"] for r in vt))
    ncc = [r for r in rows if r["section"] == tvs.SEC_NCC]
    check("bang NCC: M1->PT60 (3 dong nhap), M2->PT61 (3)", sorted((r["material_code"], r["supplier_code"], r["gr_rows"])
                                                                   for r in ncc) == [("M1", "PT60", 3), ("M2", "PT61", 3)])
    check("bang: ngay la chuoi ISO", all(isinstance(r.get("first_date"), (str, type(None))) for r in rows))
    json.dumps(rows)
    # bi_cat (tran 5): lo LOTA -> PO 500 co 12 nhan SP
    out = tv.xuoi("FAC01", kho.run, lot_no="LOTA", tran=5)
    t = tvs.cau_tra_loi(out, "FAC01", date(2026, 10, 3), True)
    check("xuoi bi_cat: 'đã cắt' + 'chỉ lấy 5' (%r)" % t, out["nhan_sp"]["bi_cat"] and "**đã cắt**: chỉ lấy 5" in t)
    check("xuoi: 'có thể đã dùng' o PO va nhan SP", t.count("có thể đã dùng") >= 2
          and t.count("đã dùng") == t.count("có thể đã dùng"))
    # liet ke > 10 -> "va N muc khac"
    s = tvs._liet_ke(["a%d" % i for i in range(13)], True)
    check("liet ke 13 -> 10 + 'và 3 mục khác'", s.endswith("và 3 mục khác (xem bảng)") and s.count(",") == 9)
    # Loi -> ly_do nguyen van
    out = tv.nguoc("FAC01", "VT1", kho.run)
    e = tvs._tra_loi_loi(out, ("label_no", "VT1"))
    check("khong_tim_thay: ly_do nguyen van + goi y xuoi", out["ly_do"] in e.vi and "dùng vào đâu" in e.vi
          and e.ly_do == "khong_tim_thay")
    out = tv.nguoc("FAC01", "SP2", kho.run)
    e = tvs._tra_loi_loi(out, ("label_no", "SP2"))
    check("khong_noi_duoc: ly_do LY_DO_KHONG_PO nguyen van", tv.LY_DO_KHONG_PO in e.vi and e.ly_do == "khong_noi_duoc")
    # bang khoi hien thi
    blocks = rb.build_blocks({"decision": {"mode": "table", "entity": "trace", "filters": {"factoryCode": "TMS"}},
                              "planner_result": {"data": tvs.phang_hoa(tv.nguoc("FAC01", "SP1", kho.run))},
                              "chat_text": "x"}, "vi")
    tb = [b for b in blocks if b.get("type") == "table"]
    check("blocks: 6 bang role trace, khong cot section", len(tb) == 6 and all(b["role"] == "trace" for b in tb)
          and all("section" not in [c["key"] for c in b["columns"]] for b in tb))
    check("blocks: nhan cot 'Độ chắc', khong nut CSV", any(c["label"] == "Độ chắc" for c in tb[1]["columns"])
          and not any(b.get("type") == "file" for b in blocks))
    # BAI56 v5: material_code nay co nhan chung (views/supply phat khoa nay); nhan bang truy vet van rieng
    check("nhan cot chung khong doi (material_code o bang khac)",
          rb.column_label("material_code", "en") == "Material code"
          and rb.column_label("material_code", "en", "truy_vet") == "Material")


# ----------------------------------------------------------------------------- 4. POST /analyze
class Mes:
    def __init__(self):
        self.reset()

    def reset(self):
        self.checks = []
        self.fetches = []
        self.status = 200

    async def request(self, method, url, *, params=None, headers=None, timeout=60, retries=3, cacheable=True, **kw):
        auth = (headers or {}).get("Authorization") or ""
        if url.endswith(ss.TOKEN_CHECK_PATH) and (params or {}).get("size") == 1:
            self.checks.append((url, auth, (params or {}).get("month")))
            if self.status != 200:
                return mes_gateway.CachedResponse(self.status, json.dumps({"error": "x"}))
            return mes_gateway.CachedResponse(200, json.dumps(
                {"data": [{"material": {"code": "M1", "name": "m1"}, "currentQty": 1}]}))
        self.fetches.append((url, auth))
        return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


class Kho:
    snap = date(2026, 10, 3)
    tran = tv.TRAN_MAC_DINH
    exc = None
    calls = []
    kho = None

    @staticmethod
    async def snapshot_date(factory):
        Kho.calls.append(("snap", factory))
        return Kho.snap

    @staticmethod
    async def truy_vet(factory, chieu, ma, ten="label_no", tran=tv.TRAN_MAC_DINH):
        Kho.calls.append(("truy_vet", factory, chieu, ma, ten))
        if Kho.exc:
            raise Kho.exc
        if chieu == "nguoc":
            return tv.nguoc(factory, ma, Kho.kho.run, Kho.tran)
        return tv.xuoi(factory, Kho.kho.run, tran=Kho.tran, **{ten: ma})


class Dem:
    groq = 0
    route = 0
    parse = 0
    analysis = 0
    route_text = "TRA LOI BANG CU GIA"


async def fake_chat_async(payload, timeout):
    Dem.groq += 1
    raise RuntimeError("b10b2c: truy vet khong duoc goi LLM")


def fake_route(messages, *a, **kw):
    Dem.route += 1
    return Dem.route_text


async def fake_intent(query):
    Dem.parse += 1
    return {"intent": "statistic", "source": "b10b2c"}


async def fake_analysis(**kw):
    Dem.analysis += 1
    raise RuntimeError("b10b2c: truy vet khong duoc goi generate_analysis")


async def fake_record(**kw):
    return None


class Ctx:
    saved = {}

    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return dict(Ctx.saved)

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


MES = Mes()
REAL = {
    "request": mes_gateway.request, "snapshot_date": dw_reader.snapshot_date, "truy_vet": dw_reader.truy_vet,
    "has_keys": groq_keys.has_keys, "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED,
    "parse": appmod.intent_parser.parse, "analysis": synthesis.generate_analysis,
    "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
}


# Phieu viet tay cho tung cau chat cua bo (E138-R5B): mot bo chon dung tra PHIEU truy_vet voi
# doi_tuong (loai + ma nguyen van) va nha_may doc tu cau; cau ma hong / khong ma -> phieu khong
# doi_tuong (he thong hoi lai, khong bia ma). Cau khong co trong bang -> hoi_sau / chat nhu cu.
_TV_PHIEU = {
    "truy vết nhãn SP1": ("nhan", "SP1", None, ""),
    "please trace product label SP1 for me": ("nhan", "SP1", None, ""),
    "truy vết nhãn DJ1": ("nhan", "DJ1", None, ""),
    "truy vết nhãn DJ1 ở DJVN": ("nhan", "DJ1", None, "DJVN"),
    "truy vết nhãn CHIDJ": ("nhan", "CHIDJ", None, ""),
    "lô LOTA đã dùng cho sản phẩm nào": ("lo", "LOTA", None, ""),
    "lô LOTA dùng vào đâu": ("lo", "LOTA", None, ""),
    "truy vết nhãn ABCXYZ999": ("nhan", "ABCXYZ999", None, ""),
    "truy vết nhãn SP2": ("nhan", "SP2", None, ""),
    "truy vết nhãn VT1": ("nhan", "VT1", None, ""),
    "nhãn VT VT1 dùng vào đâu": ("nhan", "VT1", "xuoi", ""),
    "truy vết nhãn SP1 ở DJVN1 và FAC01": ("nhan", "SP1", None, ""),
}


def selector_reply(q):
    """What a correct selector answers under the ticket contract (E138-R5B): a truy_vet TICKET whose
    object carries the code (ticket_adapter fills args.ma / ten / chieu), deep-why questions -> hoi_sau,
    anything else -> chat. A question the hand-written table does not cover but that names the trace
    tool in the suite's ask() cases gets a ticket WITHOUT an object (ask back, never invent a code)."""
    if q in _TV_PHIEU:
        loai, ma, huong, nha_may = _TV_PHIEU[q]
        return _ticket(loai, ma, huong, nha_may)
    if ts.hoi_sau_plan(q, {}):
        return fs.data("hoi_sau", {})
    if q.startswith(("truy vết", "trace")) or q == "truy vết":
        return _ticket()
    return fs.chat()


def install():
    mes_gateway.request = MES.request
    dw_reader.snapshot_date = Kho.snapshot_date
    dw_reader.truy_vet = Kho.truy_vet
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = fake_chat_async
    # 1B: the ONE selector call of the turn is faked with the plan a correct LLM returns; everything after it (rule
    # parser args, token check, warehouse read, fixed answer) stays real. Any OTHER LLM call still raises (Dem.groq).
    fs.install(selector_reply)
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    synthesis.generate_analysis = fake_analysis
    appmod.context_manager = Ctx()
    history.record_exchange = fake_record
    llm_router.route_llm = fake_route
    logging.getLogger().setLevel(logging.CRITICAL)


def restore():
    mes_gateway.request = REAL["request"]
    dw_reader.snapshot_date = REAL["snapshot_date"]
    dw_reader.truy_vet = REAL["truy_vet"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    appmod.intent_parser.parse = REAL["parse"]
    synthesis.generate_analysis = REAL["analysis"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


client = TestClient(appmod.app, raise_server_exceptions=False)


def ask(text, factory="TMS", tok=USER_TOK, saved=None, locale="vi"):
    ss._token_cache.clear()
    MES.reset()
    Kho.calls, Kho.exc, Kho.tran, Kho.kho = [], None, tv.TRAN_MAC_DINH, kho_mau()
    Dem.groq = Dem.route = Dem.parse = Dem.analysis = 0
    Ctx.saved = dict(saved or {})
    ctx = {"locale": locale, "session_id": "b10b2c"}
    if factory:
        ctx["factoryCode"] = factory
    if tok is not None:
        ctx["mesToken"] = tok
    r = goi_analyze(client, "/analyze", khong_token=tok is None, json={"input": text, "context": ctx}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        body = r.json()
    except Exception:
        body = {}
    return r.status_code, body


def text_of(body):
    return str(body.get("chat_text") or "")


def src(body):
    return (body.get("intent") or {}).get("source")


def tv_calls():
    return [c for c in Kho.calls if c[0] == "truy_vet"]


def llm0(tag):
    check("%s: 0 luot LLM (groq %d, route %d, intent %d, analysis %d)" % (tag, Dem.groq, Dem.route, Dem.parse,
                                                                           Dem.analysis),
          Dem.groq == 0 and Dem.route == 0 and Dem.parse == 0 and Dem.analysis == 0)


def chat_part():
    # E1: TMS nguoc
    code, body = ask("truy vết nhãn SP1")
    t = text_of(body)
    check("E1 HTTP 200, source truy_vet (%s %s)" % (code, src(body)), code == 200 and src(body) == "truy_vet")
    llm0("E1")
    check("E1 doc kho FAC01 nguoc SP1 (%s)" % tv_calls(), tv_calls() == [("truy_vet", "FAC01", "nguoc", "SP1",
                                                                          "label_no")])
    check("E1 1 lan kiem token qua base PROD TMS, token nguoi hoi", len(MES.checks) == 1
          and MES.checks[0][0].startswith(PROD_TMS) and MES.checks[0][1] == "Bearer " + USER_TOK)
    check("E1 0 goi API MES khac", not MES.fetches)
    check("E1 chu: PO1 / L01 / co the da dung / NCC theo vat tu (%r)" % t[:300],
          "PO1" in t and "L01" in t and "có thể đã dùng" in t and "NCC giao vật tư này, không biết lô nào" in t)
    check("E1 chu: khong 'đã dùng' tran", t.count("đã dùng") == t.count("có thể đã dùng"))
    tb = [b for b in (body.get("blocks") or []) if b.get("type") == "table"]
    check("E1 blocks: 6 bang role trace", len(tb) == 6 and all(b.get("role") == "trace" for b in tb))
    check("E1 khong lo token trong body", USER_TOK not in json.dumps(body, ensure_ascii=False))
    # E1 en
    # cau ngan "trace label SP1" bi locale_detect xep vi (luat cu) -> dung cau tieng Anh ro
    code, body = ask("please trace product label SP1 for me", locale="en")
    check("E1en: tieng Anh, may have been used", code == 200 and "may have been used" in text_of(body))
    llm0("E1en")
    # E2: DJVN -> DJVN1, khong lan nhan FAC01
    code, body = ask("truy vết nhãn DJ1", factory="DJVN")
    t = text_of(body)
    check("E2 DJVN -> kho DJVN1 (%s)" % tv_calls(), tv_calls() == [("truy_vet", "DJVN1", "nguoc", "DJ1", "label_no")])
    check("E2 PO DJPO1, khong PO1 cua FAC01 (%r)" % t[:200], "DJPO1" in t and "`DJ1`" in t and " PO1" not in t)
    llm0("E2")
    # Nha may trong cau thang nha may request
    code, body = ask("truy vết nhãn DJ1 ở DJVN", factory="TMS")
    check("nha may trong cau (DJVN) thang request (TMS)", [c[1] for c in tv_calls()] == ["DJVN1"])
    # FAC01 khong thay nhan chi co o DJVN1
    code, body = ask("truy vết nhãn CHIDJ")
    t = text_of(body)
    check("CHIDJ o TMS -> khong tim thay, khong nhac DJVN (%r)" % t, src(body) == "truy_vet"
          and "khong co nhan SP 'CHIDJ' o FAC01" in t and "DJVN" not in t and "DJ" not in t.replace("CHIDJ", ""))
    llm0("CHIDJ")
    # E3 xuoi lot + bi_cat
    code, body = ask("lô LOTA đã dùng cho sản phẩm nào")
    check("E3 xuoi lot (%s)" % tv_calls(), tv_calls() == [("truy_vet", "FAC01", "xuoi", "LOTA", "lot_no")])
    check("E3 chu: PO1, PO2, nhan SP, co the da dung", all(x in text_of(body) for x in ("PO1", "PO2", "Nhãn SP",
                                                                                      "có thể đã dùng")))
    llm0("E3")
    # bi_cat qua /analyze: tran nho
    real_tv = Kho.truy_vet

    async def tv_tran5(factory, chieu, ma, ten="label_no", tran=500):
        Kho.tran = 5
        return await real_tv(factory, chieu, ma, ten, tran)

    dw_reader.truy_vet = tv_tran5
    try:
        code, body = ask("lô LOTA dùng vào đâu")
        check("bi_cat qua /analyze: 'đã cắt' (%r)" % text_of(body)[:400], "**đã cắt**: chỉ lấy 5" in text_of(body))
    finally:
        dw_reader.truy_vet = Kho.truy_vet
    # E4: khong tim thay
    code, body = ask("truy vết nhãn ABCXYZ999")
    t = text_of(body)
    check("E4 khong tim thay: ly_do nguyen van (%r)" % t, code == 200 and src(body) == "truy_vet"
          and "khong co nhan SP 'ABCXYZ999' o FAC01" in t)
    check("E4 khong bang", not [b for b in (body.get("blocks") or []) if b.get("type") == "table"])
    llm0("E4")
    # khong_noi_duoc
    code, body = ask("truy vết nhãn SP2")
    check("SP2 khong noi duoc: LY_DO_KHONG_PO", tv.LY_DO_KHONG_PO in text_of(body))
    # nhan VT hoi chieu nguoc -> goi y xuoi, khong tu doi chieu
    code, body = ask("truy vết nhãn VT1")
    check("VT1 nguoc -> goi y xuoi, chi 1 lan doc kho chieu nguoc (%s)" % tv_calls(),
          "dùng vào đâu" in text_of(body) and [c[2] for c in tv_calls()] == ["nguoc"])
    # E5 thieu ma -> hoi lai, 0 kho / token
    for q in ("truy vết giúp tôi", "truy vết nhãn A\x0012", "truy vết nhãn " + "B7" * 51, "truy vết nhãn A1 và nhãn B2"):
        code, body = ask(q)
        check("E5 %r: hoi lai truy_vet_ma (%s)" % (q[:30], src(body)), code == 200 and src(body) == "truy_vet_ma"
              and "mã" in text_of(body))
        check("E5 %r: 0 SQL kho, 0 kiem token" % q[:30], not Kho.calls and not MES.checks)
        llm0("E5 %r" % q[:20])
    # thieu nha may -> hoi nha may
    code, body = ask("truy vết nhãn SP1", factory=None)
    check("thieu nha may -> needs_factory, 0 SQL kho", body.get("needs_factory") is True and not Kho.calls)
    # nha may tu phien
    code, body = ask("truy vết nhãn SP1", factory=None, saved={"factory_code": "TMS"})
    check("nha may tu phien TMS -> FAC01", [c[1] for c in tv_calls()] == ["FAC01"])
    # Cong hong -> duong cu + ghi chu, 0 SQL kho
    for tag, kw, chu in (("khong token", {"tok": None}, "token MES"), ("FAC01 (MES test)", {"factory": "FAC01"},
                                                                      "production"),
                         ("DJVN1_CLOUD", {"factory": "DJVN1_CLOUD"}, "production")):
        code, body = ask("truy vết nhãn SP1", **kw)
        if tag == "khong token":
            # B111 (luat B1): khong token -> cong chung _kiem_quyen_mes (sau dinh tuyen) tra cau co dinh "can dang
            # nhap MES" (error mes_login_required), 0 luot MES; khong con "duong cu + ghi chu token MES" cua nhanh
            # truy vet (duong cu do goi MES bang token dich vu). Kiem theo luat moi, giu 0 SQL kho / 0 luot MES.
            check("cong %s: can dang nhap MES (%s %r)" % (tag, body.get("error"), text_of(body)[:120]),
                  code == 200 and body.get("error") == "mes_login_required" and "đăng nhập MES" in text_of(body))
            check("cong %s: 0 SQL kho, 0 luot MES" % tag, not Kho.calls and not MES.checks and not MES.fetches)
            continue
        check("cong %s: duong cu + ghi chu (%s %r)" % (tag, src(body), text_of(body)[:120]),
              code == 200 and src(body) == "truy_vet_ve_duong_cu" and chu in text_of(body)
              and "Truy vết" in text_of(body))
        check("cong %s: 0 SQL kho, 0 kiem token" % tag, not Kho.calls and not MES.checks)
    ss._token_cache.clear()
    MES.reset()
    MES.status = 403
    Kho.calls = []
    r = goi_analyze(client, "/analyze", json={"input": "truy vết nhãn SP1", "context": {"factoryCode": "TMS", "mesToken": USER_TOK,
                                                                               "session_id": "b10b2c"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    body = r.json()
    check("token 403: duong cu + 'MES không xác nhận quyền', 0 SQL kho (%r)" % text_of(body)[:120],
          src(body) == "truy_vet_ve_duong_cu" and "MES không xác nhận quyền" in text_of(body) and not Kho.calls)
    os.environ["DW_READ_ENABLED"] = "0"
    try:
        code, body = ask("truy vết nhãn SP1")
        check("DW tat: duong cu, 0 SQL kho", src(body) == "truy_vet_ve_duong_cu" and not Kho.calls
              and "Không đọc được kho" in text_of(body) and Dem.groq == 0)  # B10b-2d: cau co dinh, 0 LLM
    finally:
        os.environ["DW_READ_ENABLED"] = "true"
    # Kho loi giua chung
    ss._token_cache.clear()
    MES.reset()
    Kho.calls, Kho.kho = [], kho_mau()
    Kho.exc = dw_reader.DwUnavailable("qua gio")
    r = goi_analyze(client, "/analyze", json={"input": "truy vết nhãn SP1", "context": {"factoryCode": "TMS", "mesToken": USER_TOK,
                                                                               "session_id": "b10b2c"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    body = r.json()
    Kho.exc = None
    check("kho loi: duong cu + 'Không đọc được kho' (%r)" % text_of(body)[:120],
          src(body) == "truy_vet_ve_duong_cu" and "Không đọc được kho" in text_of(body))
    # E6 hoi_sau van la hoi_sau (khong vao truy_vet)
    code, body = ask("vì sao lỗi line FC01 tháng 9/2026 tăng?")
    check("E6 khong vao truy vet (%s)" % src(body), src(body) not in ("truy_vet", "truy_vet_ma", "truy_vet_ve_duong_cu")
          and not tv_calls())


try:
    install()
    dinh_tuyen()
    dw_reader_part()
    service_part()
    chat_part()
finally:
    restore()

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
