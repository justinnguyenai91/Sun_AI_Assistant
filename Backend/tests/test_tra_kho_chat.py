# -*- coding: utf-8 -*-
"""B10s2b1 — tra_kho vao chat sau co TRA_KHO_CHAT (mac dinh tat), quyen theo token nguoi hoi.

(a) tra_kho_service.chay truc tiep (gia: is_production / dw_reader.enabled / _token_ok / sinh_va_chay deu ghi vao
    SU_KIEN): thu tu co dinh nha may -> production -> kho -> token -> sinh_va_chay; moi cua chan thi 0 lan goi
    sinh_va_chay (= 0 luot LLM viet SQL, 0 cau kho). Lop dau vao: token rong/None/hong/bi tu choi/ngoai le; nha may
    thieu/thuong/FAC01_CLOUD/chuoi la/ky tu vo hinh/toan khổ; sinh_va_chay ok=False/hoi_lai (co so)/0 dong/>200 dong/
    nem/khong phai dict; giai_thich lan so; cot trung ten; Decimal/NaN.
(b) tool_selector: co tat -> danh sach cong cu = 16 cong cu cua e186a98, prompt y het yaml khong co muc tra_kho,
    _validate cua moi cong cu y het; co bat -> them tra_kho.
(c) POST /analyze THAT (TestClient): co bat + LLM chon tra_kho -> TMS ra so FAC01, DJVN ra so DJVN1, token qua MES
    prod gia; khong token / routing test / token 403 -> cau co dinh, 0 sinh_va_chay; co tat -> 0 sinh_va_chay va
    body y het chay voi yaml bo muc tra_kho.
(d) dot bien tren ban sao trong tempfile.mkdtemp(): bo kiem token, goi LLM truoc kiem token, bo loc co, lui FAC01;
    B10s2b2a: bo hoi lai thieu ky, bo chan ky mo, chi kiem thang dau ky, lich kho loi coi nhu dong, khong truyen
    han_thang, bo xu ly vuot_ky, doc lich kho truoc kiem token.
(e) B10s2b2a: cong ky (thieu / hong / dong / mo / vat moc / tuong lai / nam / nhieu thang / lich kho trong-loi-la /
    moc gio VN / giao nam), kiem_ky literal SQL (YYYY-MM, YYYY-MM-DD, BETWEEN, >=, <, IN, chuoi long, dd/mm/yyyy,
    YYYYMMDD, nam, extract, current_date, interval, cong tru ngay, bang fact khong chan tren), sinh_va_chay(han_thang)
    (SQL vuot -> khong chay, khong cho sua, ca SQL cache), template tra_kho.default an khi co tat, surrogate le o
    /analyze (dau / giua / cuoi / emoji giu nguyen) co bat va tat, POST /analyze ky mo -> duong cu.
Chay:  python tests/test_tra_kho_chat.py   (tu thu muc Backend). 0 Groq / MES / sun_dw / Redis / DB.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import contextlib
import asyncio
import copy
import io
import json
import logging
import math
import os
import re
import shutil
import sys
import tempfile
import types
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

PROD_TMS = "http://172.17.0.1:19083"
PROD_DJVN = "http://172.17.0.1:19084"
TEST_FAC = "http://113.test:9082"
TEST_DJVN = "http://113.test:9083"
BASES = {"TMS": PROD_TMS, "FAC01_PROD": PROD_TMS, "DJVN": PROD_DJVN, "DJVN1_PROD": PROD_DJVN,
         "FAC01": TEST_FAC, "FAC01_TEST": TEST_FAC, "FAC01_CLOUD": TEST_FAC,
         "DJVN1": TEST_DJVN, "DJVN1_TEST": TEST_DJVN, "DJVN1_CLOUD": TEST_DJVN}
USER_TOK = "tokB10s2b1-Nguoi-Hoi-31aa"
SVC_TOK = "tokB10s2b1-DichVu-0000"
API_KEY = "khoa-thu-b10s2b1"

ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
    "DW_READER_PASSWORD": "Pw!b10s2b1#x", "MES_FACTORY_BASE_URLS": json.dumps(BASES),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": SVC_TOK,
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b10s2b1:x@127.0.0.1:1/khong_co",
}
POP = ("DW_READ_TIMEOUT_S", "MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN", "TRA_KHO_CHAT",
       "MES_FACTORY_API_CODES")
SAVED = {k: os.environ.get(k) for k in list(ENV) + list(POP)}
os.environ.update(ENV)
for _k in POP:
    os.environ.pop(_k, None)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import data_notes, dw_reader, mes_gateway  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters import tra_kho_llm  # noqa: E402
from app.adapters import tra_kho_service as tks  # noqa: E402
from app.adapters.errors import MesAuthError, ThieuNhaMay  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.planner import factory_registry as fr  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0


def check(name, cond, out=None):
    global fails, total
    if out is not None:
        if not cond:
            out.append(name)
        return
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


BASELINE_TOOLS = ['san_luong', 'lich_san_xuat', 'loi', 'oee', 'dung_may', 'nhap_kho', 'xuat_kho', 'ton_kho',
                  'can_doi_vat_tu', 'nhu_cau', 'kiem_tra', 'bien_ban_kiem_tra', 'bao_tri', 'lich_bao_tri',
                  'hang_dang_ve', 'hoi_sau', 'truy_vet', 'danh_muc', 'scan_count', 'dem_serial']  # B10b-2c them truy_vet, B66 them dem_serial (truoc tra_kho trong yaml); KHOAN-NHOM-0811 them danh_muc, GS E69; KHOAN-SCAN-COUNT-CONG-CU-LLM-V1 them scan_count (truoc dem_serial trong yaml)


def co(on):
    if on is None:
        os.environ.pop("TRA_KHO_CHAT", None)
    else:
        os.environ["TRA_KHO_CHAT"] = on


# ============================================================================ (a) service truc tiep
SU_KIEN = []


class Gia:
    enabled = True
    token_kq = True          # gia tri tra ve, hoac Exception de nem
    sinh_kq = None           # dict / Exception / gia tri bat ky
    token_calls = []
    sinh_calls = []
    sinh_kw = []             # B10s2b2a: tham so them cua sinh_va_chay (han_thang)
    sinh_ky = []             # B64-3: (tu_ngay, den_ngay) tach rieng khoi sinh_kw
    # B10s2b2a: ban sao kho 01/10/2026, hom nay 10/10/2026 10:00 VN -> thang dong cuoi 2026-09
    snap = date(2026, 10, 1)  # gia tri tra ve, hoac Exception de nem
    now = datetime(2026, 10, 10, 10, 0, tzinfo=timezone(timedelta(hours=7)))
    snap_calls = []


def _sinh_mac_dinh(factory):
    so = {"FAC01": Decimal("111.5"), "DJVN1": Decimal("222")}.get(factory, Decimal("-1"))
    return {"ok": True, "sql": "SELECT ...", "cot": ["scope", "unit", "ton"],
            "dong": [["warehouse", "PCS", str(so)]], "so_dong": 1, "bang": ["core.fact_stock_month"],
            "co_the_bi_cat": False, "giai_thich": "Tồn chốt kỳ theo scope và đơn vị", "so_lan_goi_llm": 1,
            "lan_sua": 0, "tu_cache": False}


class FakeSvc:
    async def _token_ok(self, factory, token, month):
        SU_KIEN.append("token")
        Gia.token_calls.append((factory, token, month))
        if isinstance(Gia.token_kq, BaseException):
            raise Gia.token_kq
        return Gia.token_kq


async def fake_sinh(cau, factory, **kw):
    SU_KIEN.append("sinh")
    Gia.sinh_calls.append((cau, factory))
    Gia.sinh_ky.append((kw.pop("tu_ngay", None), kw.pop("den_ngay", None)))
    Gia.sinh_kw.append(kw)
    if isinstance(Gia.sinh_kq, BaseException):
        raise Gia.sinh_kq
    if Gia.sinh_kq is None:
        return _sinh_mac_dinh(factory)
    return copy.deepcopy(Gia.sinh_kq)


def fake_enabled():
    SU_KIEN.append("kho")
    return Gia.enabled


async def fake_snap(code):
    # Khong ghi vao SU_KIEN: giu nguyen kiem thu tu cu ["prod", "kho", "token", "sinh"]
    Gia.snap_calls.append(code)
    if isinstance(Gia.snap, BaseException):
        raise Gia.snap
    return Gia.snap


REAL_IS_PROD = fr.is_production


def fake_is_prod(k):
    SU_KIEN.append("prod")
    return REAL_IS_PROD(k)


REAL_A = {"enabled": dw_reader.enabled, "svc": ss.get_supply_service, "sinh": tra_kho_llm.sinh_va_chay,
          "is_prod": fr.is_production, "snap": dw_reader.snapshot_date, "bay_gio": tks._bay_gio}


def install_a(M=tks):
    dw_reader.enabled = fake_enabled
    dw_reader.snapshot_date = fake_snap
    M._bay_gio = lambda: Gia.now
    ss.get_supply_service = lambda: FakeSvc()
    tra_kho_llm.sinh_va_chay = fake_sinh
    fr.is_production = fake_is_prod


def restore_a():
    dw_reader.enabled = REAL_A["enabled"]
    ss.get_supply_service = REAL_A["svc"]
    tra_kho_llm.sinh_va_chay = REAL_A["sinh"]
    fr.is_production = REAL_A["is_prod"]
    dw_reader.snapshot_date = REAL_A["snap"]
    tks._bay_gio = REAL_A["bay_gio"]


NOW_MAC_DINH = Gia.now
SNAP_MAC_DINH = Gia.snap


from _khai_auth import chay_khai, ctx_tu_auth, hai_ca_v5  # noqa: E402 — BAI 54 v5: khai nguoi hoi TUONG MINH, khong doc frame


def chay_sv(M, factory="TMS", tok=USER_TOK, raw="Tồn kho cuối tháng 8/2026 theo loại?", auth=None, filters=None,
            enabled=True, token_kq=True, sinh_kq=None, flag="1", ky=None, snap=SNAP_MAC_DINH, now=NOW_MAC_DINH):
    """-> (kieu, gia tri, notes). kieu: 'rows' | 'tra_loi' | 've_duong_cu' | 'hoi_nha_may' | 'nem:<loai>'.
    ky = (from, to) thay ky mac dinh thang 8/2026 (B10s2b2a)."""
    co(flag)
    SU_KIEN.clear()
    Gia.enabled, Gia.token_kq, Gia.sinh_kq = enabled, token_kq, sinh_kq
    Gia.token_calls, Gia.sinh_calls, Gia.sinh_kw, Gia.snap_calls = [], [], [], []
    Gia.snap, Gia.now = snap, now
    M._bay_gio = lambda: Gia.now
    f = dict(filters) if filters is not None else {"from": "2026-08-01", "to": "2026-08-31"}
    if ky is not None:
        f.pop("from", None)
        f.pop("to", None)
        if ky[0] is not KHONG:
            f["from"] = ky[0]
        if ky[1] is not KHONG:
            f["to"] = ky[1]
    if factory is not None and filters is None:
        f["factoryCode"] = factory
    plan = {"adapter": "tra_kho", "raw_query": raw, "filters": f, "locale": "vi"}
    plan["auth"] = auth if auth is not None else ({"mes_token": tok} if tok is not None else {})
    data_notes.begin()

    async def run():
        return await M.chay(plan)
    try:
        rows = chay_khai(run(), ctx=ctx_tu_auth(plan.get("auth")))
        return "rows", rows, data_notes.snapshot().get("notes") or []
    except ThieuNhaMay:
        return "hoi_nha_may", None, []
    except M.TraKhoTraLoi as e:
        return "tra_loi", e, []
    except M.TraKhoVeDuongCu as e:
        return "ve_duong_cu", e, []
    except Exception as e:  # noqa: BLE001
        return "nem:%s" % type(e).__name__, e, []


KHONG = object()  # khoa from / to vang han (khac None)
VN = timezone(timedelta(hours=7))


def ky_cases(M, out=None):
    """B10s2b2a — cong ky: thieu / hong -> hoi lai (0 token 0 sinh); thang chua dong / lich kho khong doc duoc ->
    ve duong cu (0 sinh); thang da dong -> chay voi han_thang = thang dong cuoi. Hom nay 10/10/2026, ban sao 01/10."""
    # --- thang da dong / nhieu thang da dong / nam da dong / dang gio
    for ten, ky in (("thang 8/2026", ("2026-08-01", "2026-08-31")), ("thang 9/2026", ("2026-09-01", "2026-09-30")),
                    ("6-9/2026", ("2026-06-01", "2026-09-30")), ("nam 2025", ("2025-01-01", "2025-12-31")),
                    ("mot ngay", ("2026-09-30", "2026-09-30")), ("vat nam", ("2025-12-15", "2026-01-15")),
                    ("duoi gio T", ("2026-08-01T00:00:00", "2026-08-31T23:59:59+07:00")),
                    ("khoang trang", (" 2026-08-01 ", "2026-08-31"))):
        k, rows, _ = chay_sv(M, ky=ky)
        check("ky %s -> rows (%s %s)" % (ten, k, getattr(rows, "ly_do", "")), k == "rows", out)
        check("ky %s -> han_thang 2026-09 (%s)" % (ten, Gia.sinh_kw), Gia.sinh_kw == [{"han_thang": "2026-09"}], out)
        check("ky %s -> doc lich kho FAC01 1 lan (%s)" % (ten, Gia.snap_calls), Gia.snap_calls == ["FAC01"], out)
    k, _, _ = chay_sv(M, "DJVN")
    check("DJVN -> doc lich kho DJVN1 (%s)" % Gia.snap_calls, Gia.snap_calls == ["DJVN1"], out)
    # --- chua dong: thang dang chay, vat qua moc, tuong lai, nam co thang mo, nhieu thang co thang mo
    for ten, ky in (("thang 10/2026 dang chay", ("2026-10-01", "2026-10-31")), ("hom nay", ("2026-10-10", "2026-10-10")),
                    ("vat qua moc dong", ("2026-09-15", "2026-10-05")), ("tuong lai", ("2026-12-01", "2026-12-31")),
                    ("nam 2026", ("2026-01-01", "2026-12-31")), ("6-10/2026", ("2026-06-01", "2026-10-31")),
                    ("nam xa", ("2031-01-01", "2031-01-31"))):
        k, e, _ = chay_sv(M, ky=ky)
        check("ky %s -> ve duong cu ky_mo (%s %s)" % (ten, k, getattr(e, "ly_do", "")),
              k == "ve_duong_cu" and e.ly_do == "ky_mo", out)
        check("ky %s -> 0 sinh (%s)" % (ten, SU_KIEN), "sinh" not in SU_KIEN and not Gia.sinh_calls, out)
        check("ky %s -> cau noi het thang 09/2026 (%s)" % (ten, getattr(e, "vi", "")),
              k == "ve_duong_cu" and "09/2026" in e.vi and "09/2026" in e.en, out)
    # --- token van kiem truoc khi doc lich kho (lich kho la doc kho)
    k, e, _ = chay_sv(M, ky=("2026-10-01", "2026-10-31"), token_kq=False)
    check("ky mo + token bi tu choi -> tu choi token, 0 doc lich (%s %s)" % (k, Gia.snap_calls),
          k == "tra_loi" and e.ly_do == "token_chua_xac_nhan" and not Gia.snap_calls, out)
    # --- thieu / hong ky -> hoi lai, truoc moi cua (0 prod / kho / token / lich / sinh)
    for ten, ky in (("khong from", (KHONG, "2026-08-31")), ("khong to", ("2026-08-01", KHONG)),
                    ("khong ca hai", (KHONG, KHONG)), ("None", (None, None)), ("rong", ("", "")),
                    ("thang 13", ("2026-13-01", "2026-13-31")), ("30/02", ("2026-02-01", "2026-02-30")),
                    ("dd/mm/yyyy", ("01/08/2026", "31/08/2026")), ("chi thang", ("2026-08", "2026-08")),
                    ("so", (20260801, 20260831)), ("list", (["2026-08-01"], ["2026-08-31"])),
                    ("dao nguoc", ("2026-08-31", "2026-08-01")), ("chu", ("thang tam", "thang tam")),
                    ("ZWSP", ("2026-08-01", "2026​-08-31")), ("chu so toan kho", ("２０２６-08-01", "2026-08-31")),
                    ("chu so A Rap", ("٢٠٢٦-08-01", "2026-08-31")), ("surrogate", ("2026-08-01\ud800", "2026-08-31"))):
        k, e, _ = chay_sv(M, ky=ky)
        check("ky %s -> hoi lai thieu_ky (%s %s)" % (ten, k, getattr(e, "ly_do", "")),
              k == "tra_loi" and e.ly_do == "thieu_ky", out)
        check("ky %s -> 0 su kien, 0 lich (%s %s)" % (ten, SU_KIEN, Gia.snap_calls),
              SU_KIEN == [] and not Gia.snap_calls, out)
    # --- lich kho trong / khong doc duoc / la -> khong chac -> duong cu, 0 sinh
    for ten, snap in (("None", None), ("DwUnavailable", dw_reader.DwUnavailable("x")), ("RuntimeError", RuntimeError("y")),
                      ("chuoi", "2026-10-01"), ("so", 20261001)):
        k, e, _ = chay_sv(M, snap=snap)
        check("lich kho %s -> ve duong cu ky_khong_ro (%s %s)" % (ten, k, getattr(e, "ly_do", "")),
              k == "ve_duong_cu" and e.ly_do == "ky_khong_ro", out)
        check("lich kho %s -> 0 sinh" % ten, not Gia.sinh_calls, out)
    k, rows, _ = chay_sv(M, snap=datetime(2026, 10, 1, 3, 0))
    check("lich kho la datetime -> doi date, chay (%s)" % k, k == "rows" and Gia.sinh_kw == [{"han_thang": "2026-09"}],
          out)
    # --- ban sao chup GIUA thang 9 (30/09): thang 9 chua dong du hom nay da qua
    k, e, _ = chay_sv(M, ky=("2026-09-01", "2026-09-30"), snap=date(2026, 9, 30))
    check("ban sao 30/09 -> thang 9 mo (%s)" % k, k == "ve_duong_cu" and e.ly_do == "ky_mo" and "08/2026" in e.vi, out)
    k, _, _ = chay_sv(M, snap=date(2026, 9, 30))
    check("ban sao 30/09 -> thang 8 chay, han 2026-08 (%s)" % Gia.sinh_kw,
          k == "rows" and Gia.sinh_kw == [{"han_thang": "2026-08"}], out)
    # --- ban sao moi hon hom nay (lech gio may): van theo hom nay
    k, e, _ = chay_sv(M, ky=("2026-10-01", "2026-10-31"), snap=date(2026, 11, 2))
    check("ban sao 02/11 > hom nay -> thang 10 van mo", k == "ve_duong_cu" and e.ly_do == "ky_mo", out)
    # --- moc gio VN: 30/09 23:30 VN (= 16:30 UTC) thang 9 chua het; 01/10 00:10 VN thang 9 da het
    k, e, _ = chay_sv(M, ky=("2026-09-01", "2026-09-30"), now=datetime(2026, 9, 30, 16, 30, tzinfo=timezone.utc))
    check("30/09 23:30 VN -> thang 9 mo (%s)" % k, k == "ve_duong_cu", out)
    k, _, _ = chay_sv(M, ky=("2026-09-01", "2026-09-30"), now=datetime(2026, 9, 30, 17, 10, tzinfo=timezone.utc))
    check("01/10 00:10 VN -> thang 9 dong (%s)" % k, k == "rows", out)
    # --- giao nam: hom nay 05/01/2027, ban sao 02/01/2027 -> thang dong cuoi 2026-12
    k, _, _ = chay_sv(M, ky=("2026-12-01", "2026-12-31"), snap=date(2027, 1, 2), now=datetime(2027, 1, 5, 9, 0, tzinfo=VN))
    check("giao nam -> 12/2026 dong, han 2026-12 (%s %s)" % (k, Gia.sinh_kw),
          k == "rows" and Gia.sinh_kw == [{"han_thang": "2026-12"}], out)
    # --- SQL do LLM viet vuot thang dong (lop sau bao vuot_ky) -> duong cu, khong 'khong_ra_so'
    k, e, _ = chay_sv(M, sinh_kq={"ok": False, "vuot_ky": True, "ly_do": "ky 2026-10 chua dong", "so_lan_goi_llm": 1})
    check("sinh vuot_ky -> ve duong cu sql_vuot_ky (%s %s)" % (k, getattr(e, "ly_do", "")),
          k == "ve_duong_cu" and e.ly_do == "sql_vuot_ky" and "09/2026" in e.vi, out)
    check("sinh vuot_ky -> cau khong lo ly do ky thuat", k == "ve_duong_cu" and "chua dong" not in e.vi, out)


def service_cases(M, out=None):
    install_a(M)
    try:
        # --- duong dung: TMS -> FAC01, DJVN -> DJVN1 (ham co san api_code), thu tu co dinh
        k, rows, notes = chay_sv(M, "TMS")
        check("TMS ra rows (%s %s)" % (k, rows), k == "rows", out)
        check("TMS -> sinh_va_chay FAC01 (%s)" % Gia.sinh_calls,
              Gia.sinh_calls == [("Tồn kho cuối tháng 8/2026 theo loại?", "FAC01")], out)
        check("TMS so = so dong kho FAC01 (%s)" % rows, rows == [{"scope": "warehouse", "unit": "PCS", "ton": "111.5"}],
              out)
        check("thu tu prod -> kho -> token -> sinh (%s)" % SU_KIEN, SU_KIEN == ["prod", "kho", "token", "sinh"], out)
        check("token_ok(routing TMS, token nguoi hoi, thang ky 2026-08) (%s)" % Gia.token_calls,
              Gia.token_calls == [("TMS", USER_TOK, "2026-08")], out)
        check("ghi chu nguon kho FAC01 (TMS)", any("FAC01 (TMS)" in n[0] for n in notes), out)
        check("giai_thich sach -> ghi chu Cach tinh", any(n[0].startswith("Cách tính: Tồn chốt kỳ") for n in notes), out)
        k, rows, _ = chay_sv(M, "DJVN")
        check("DJVN -> DJVN1, so DJVN1 (%s %s)" % (Gia.sinh_calls, rows),
              k == "rows" and Gia.sinh_calls[0][1] == "DJVN1" and rows[0]["ton"] == "222", out)
        for fc, ma in (("tms", "FAC01"), (" djvn ", "DJVN1"), ("FAC01_PROD", "FAC01"), ("DJVN1_PROD", "DJVN1")):
            k, rows, _ = chay_sv(M, fc)
            check("routing %r -> %s (%s)" % (fc, ma, Gia.sinh_calls),
                  k == "rows" and [c[1] for c in Gia.sinh_calls] == [ma], out)
        # --- thieu / la nha may -> hoi lai, KHONG lui FAC01, 0 kiem token, 0 sinh
        for fc in (None, "", "   ", 0, 123, [], {}, "XYZ", "TMS​", "ＴＭＳ", "TMS;DROP", "T\u0000MS", "FAC01X"):
            k, _, _ = chay_sv(M, filters={"factoryCode": fc} if fc is not None else {})
            check("nha may %r -> hoi lai (%s)" % (fc, k), k == "hoi_nha_may", out)
            check("nha may %r -> 0 token 0 sinh (%s)" % (fc, SU_KIEN), "token" not in SU_KIEN
                  and "sinh" not in SU_KIEN, out)
        k, _, _ = chay_sv(M, filters=None, factory=None)
        check("filters khong co factoryCode -> hoi lai", k == "hoi_nha_may" and not Gia.sinh_calls, out)
        # --- routing test / cloud -> cau co dinh
        for fc in ("FAC01_CLOUD", "FAC01", "DJVN1_TEST", "djvn1_cloud", "FAC01_TEST"):
            k, e, _ = chay_sv(M, fc)
            check("routing test %s -> tu choi (%s)" % (fc, k), k == "tra_loi" and e.ly_do == "routing_test", out)
            check("routing test %s -> 0 kho/token/sinh (%s)" % (fc, SU_KIEN), SU_KIEN == ["prod"], out)
        # --- kho tat
        k, e, _ = chay_sv(M, enabled=False)
        check("kho tat -> tu choi kho_tat", k == "tra_loi" and e.ly_do == "kho_tat", out)
        check("kho tat -> 0 token 0 sinh (%s)" % SU_KIEN, SU_KIEN == ["prod", "kho"], out)
        # --- khong gui token -> khong_token; gui token ma hong -> TokenHong (nem lai cho app.py gan nhan)
        # HOA-e470fff, yeu cau moi lam bang chung: BAI 45 muc 3 (docs/phien/S3-viec.md:431-436): "hoi_sau/tra_kho/
        # truy_vet: token gui ma hong -> hien khong_token. S1 CHOT: phai ra TokenHong nhu moi cua" (ee5fbbaa:
        # auth_plan.token_nguoi_hoi = mes_token.chon_token). Truoc: ca 8 dang deu doi khong_token. Giu suc bat: dang
        # khong gui van phai khong_token (khong nem), dang hong van 0 kiem token 0 sinh, va phai nem DUNG TokenHong.
        for ten, auth in (("None", {"mes_token": None}), ("rong", {"mes_token": ""}), ("cach", {"mes_token": "   "}),
                          ("khong auth", {})):
            k, e, _ = chay_sv(M, auth=auth)
            check("token %s (khong gui) -> tu choi khong_token (%s)" % (ten, getattr(e, "ly_do", k)),
                  k == "tra_loi" and e.ly_do == "khong_token" and "MES token" in e.en, out)
            check("token %s -> 0 kiem token 0 sinh (%s)" % (ten, SU_KIEN), "token" not in SU_KIEN
                  and "sinh" not in SU_KIEN, out)
        for ten, auth in (("Bearer rong", {"mes_token": "Bearer "}), ("so", {"mes_token": 12345}),
                          ("list", {"mes_token": [USER_TOK]}), ("ZWSP", {"mes_token": "\u200b"})):
            k, e, _ = chay_sv(M, auth=auth)
            check("token %s (gui ma hong) -> nem TokenHong, khong phai khong_token (%s)" % (ten, k),
                  k == "nem:TokenHong", out)
            check("token %s -> 0 kiem token 0 sinh (%s)" % (ten, SU_KIEN), "token" not in SU_KIEN
                  and "sinh" not in SU_KIEN, out)
        k, e, _ = chay_sv(M, auth="khong phai dict")
        check("auth khong phai dict -> khong_token", k == "tra_loi" and e.ly_do == "khong_token" and not Gia.sinh_calls,
              out)
        k, _, _ = chay_sv(M, auth={"token": "Bearer " + USER_TOK})
        check("auth.token 'Bearer x' -> token x", k == "rows" and Gia.token_calls[0][1] == USER_TOK, out)
        for ten, kq, ly in (("False", False, "token_chua_xac_nhan"), ("None (401/403)", None, "token_tu_choi"),
                            ("MesAuthError", MesAuthError("/x", "403"), "token_tu_choi"),
                            ("RuntimeError", RuntimeError("mang"), "token_chua_xac_nhan"),
                            ("truthy khong phai True", "yes", "token_chua_xac_nhan"), ("1", 1, "token_chua_xac_nhan")):
            k, e, _ = chay_sv(M, token_kq=kq)
            check("token %s -> tu choi %s (%s)" % (ten, ly, getattr(e, "ly_do", k)),
                  k == "tra_loi" and e.ly_do == ly, out)
            check("token %s -> 0 sinh (%s)" % (ten, SU_KIEN), "sinh" not in SU_KIEN, out)
        # --- sinh_va_chay khong ra so
        k, e, _ = chay_sv(M, sinh_kq={"ok": False, "ly_do": "LLM khong viet duoc", "so_lan_goi_llm": 2})
        check("ok=False -> cau co dinh khong_ra_so", k == "tra_loi" and e.ly_do == "khong_ra_so", out)
        check("ok=False -> cau khong lo ly do ky thuat", "LLM khong viet" not in e.vi, out)
        k, e, _ = chay_sv(M, sinh_kq={"ok": False, "hoi_lai": "Bạn muốn xem kho nào?", "ly_do": "x"})
        check("hoi_lai sach -> in nguyen van", k == "tra_loi" and e.ly_do == "hoi_lai" and e.vi == "Bạn muốn xem kho nào?",
              out)
        for h in ("Tháng 8 hay tháng 9?", "Tồn ٨ hay ٩?", "Kho ２ hay kho ３?"):
            k, e, _ = chay_sv(M, sinh_kq={"ok": False, "hoi_lai": h})
            check("hoi_lai co chu so %r -> cau chung" % h,
                  k == "tra_loi" and e.vi == tra_kho_llm.HOI_LAI_CHUNG, out)
        k, e, _ = chay_sv(M, sinh_kq={"ok": False, "hoi_lai": "   "})
        check("hoi_lai rong -> khong_ra_so", k == "tra_loi" and e.ly_do == "khong_ra_so", out)
        k, e, _ = chay_sv(M, sinh_kq={"ok": False, "can_hoi": "factory"})
        check("can_hoi factory -> hoi lai nha may", k == "hoi_nha_may", out)
        for ten, kq in (("nem RuntimeError", RuntimeError("x")), ("nem KeyError", KeyError("y")),
                        ("None", "khong phai dict"), ("list", [1, 2]), ("dict rong", {})):
            k, e, _ = chay_sv(M, sinh_kq=kq)
            check("sinh_va_chay %s -> cau co dinh (%s)" % (ten, k), k == "tra_loi" and e.ly_do == "khong_ra_so", out)
        # --- dong
        base = _sinh_mac_dinh("FAC01")
        k, e, _ = chay_sv(M, sinh_kq=dict(base, dong=[], so_dong=0))
        check("0 dong -> cau co dinh, khong '0' (%s)" % getattr(e, "vi", k),
              k == "tra_loi" and e.ly_do == "0_dong" and "không có dòng nào" in e.vi, out)
        nhieu = [["warehouse", "PCS", str(i)] for i in range(250)]
        k, rows, notes = chay_sv(M, sinh_kq=dict(base, dong=nhieu, so_dong=250, co_the_bi_cat=True))
        check("250 dong -> cat 200 (%s)" % (len(rows) if rows else k), k == "rows" and len(rows) == 200
              and rows[-1]["ton"] == "199", out)
        check("250 dong -> ghi chu co the bi cat", any("bị cắt" in n[0] for n in notes), out)
        k, rows, notes = chay_sv(M, sinh_kq=dict(base, dong=[["w", "PCS", "1"]] * 200, so_dong=200,
                                                 co_the_bi_cat=True))
        check("200 dong co_the_bi_cat -> ghi chu", k == "rows" and any("bị cắt" in n[0] for n in notes), out)
        k, rows, notes = chay_sv(M, sinh_kq=dict(base, cot=["a", "a", "a_2"], dong=[[1, 2, 3]]))
        check("cot trung ten -> hau to, khong mat cot (%s)" % rows,
              k == "rows" and rows == [{"a": 1, "a_2": 2, "a_2_2": 3}], out)
        k, rows, _ = chay_sv(M, sinh_kq=dict(base, cot=["x", "y", "z"],
                                               dong=[[Decimal("NaN"), float("inf"), Decimal("12.50")]]))
        check("NaN/inf -> None, Decimal giu chuoi (%s)" % rows,
              k == "rows" and rows[0]["x"] is None and rows[0]["y"] is None and rows[0]["z"] == "12.50", out)
        for ten, kq in (("dong lech so cot", dict(base, dong=[["a", "b"]])), ("cot khong phai list", dict(base, cot="a")),
                        ("cot rong", dict(base, cot=[], dong=[[]])), ("cot so", dict(base, cot=[1, 2, 3])),
                        ("dong khong phai list", dict(base, dong="x")), ("dong la dict", dict(base, dong=[{"a": 1}]))):
            k, e, _ = chay_sv(M, sinh_kq=kq)
            check("%s -> khong hien, khong doan (%s)" % (ten, k), k == "tra_loi"
                  and str(e.ly_do).startswith("dong_sai_dang"), out)
        for gt in ("Tổng là 182340 sản phẩm", "Tồn ٤٢", "Tồn ２ tháng"):
            k, rows, notes = chay_sv(M, sinh_kq=dict(base, giai_thich=gt))
            check("giai_thich co so %r -> bo" % gt, k == "rows" and not any("Cách tính" in n[0] for n in notes), out)
            check("giai_thich co so %r -> khong lot vao ghi chu nao" % gt,
                  not any("182340" in n[0] or "٤٢" in n[0] for n in notes), out)
        k, rows, notes = chay_sv(M, sinh_kq=dict(base, giai_thich=["x"]))
        check("giai_thich khong phai chuoi -> bo", k == "rows" and not any("Cách tính" in n[0] for n in notes), out)
        # --- cau Unicode la di nguyen sang sinh_va_chay (no tu lam sach)
        for raw in ("Tồn kho​ tháng 8/2026?", "Tồn kho\ud800 tháng 8/2026", None, 123, "x" * 3000):
            k, _, _ = chay_sv(M, raw=raw)
            check("cau %r... -> chuyen nguyen (%s)" % (str(raw)[:15], Gia.sinh_calls),
                  k == "rows" and Gia.sinh_calls == [(raw, "FAC01")], out)
        # --- thang kiem token = thang cuoi ky
        check("thang kiem token = to ky (%s)" % Gia.token_calls, chay_sv(M)[0] == "rows"
              and Gia.token_calls[0][2] == "2026-08", out)
        # B10s2b2a doi hanh vi theo ke hoach: KHONG ky thi hoi lai (truoc day chay voi thang hien tai)
        k, e, _ = chay_sv(M, filters={"factoryCode": "TMS"})
        check("khong ky -> hoi lai thieu_ky, 0 token 0 sinh (%s %s)" % (k, SU_KIEN),
              k == "tra_loi" and e.ly_do == "thieu_ky" and not Gia.token_calls and not Gia.sinh_calls, out)
        ky_cases(M, out)
        # --- co tat: chan truoc moi cua
        for v in (None, "", "0", "false", "off", "no", " ", "2"):
            k, e, _ = chay_sv(M, flag=v)
            check("co %r -> tu choi co_tat, 0 su kien (%s)" % (v, SU_KIEN), k == "tra_loi" and e.ly_do == "co_tat"
                  and SU_KIEN == [], out)
        for v in ("1", "true", "TRUE", " on ", "yes"):
            k, _, _ = chay_sv(M, flag=v)
            check("co %r -> chay" % v, k == "rows", out)
    finally:
        restore_a()
        co(None)


# ============================================================================ (b) tool_selector
def selector_cases():
    import yaml

    doc = ts._doc()
    check("yaml co muc tra_kho", any(t.get("name") == "tra_kho" for t in doc.get("tools") or []))
    stripped = dict(doc, tools=[t for t in doc["tools"] if t.get("name") != "tra_kho"])
    real_doc = ts._doc

    def prompt():
        return ts._build_messages("Tồn kho tháng 8/2026?", {"factory_code": "TMS"}, "vi")

    def validate_all():
        out = []
        for t in BASELINE_TOOLS + ["tra_kho", "khong_co"]:
            out.append(ts._validate({"kind": "data", "tool": t, "args": {"factory": "TMS", "line": "fc01",
                                                                        "chi_so": "loi"}}, {}))
        return out
    try:
        ts._doc = lambda: stripped
        p_truoc, v_truoc = prompt(), validate_all()
        ts._doc = real_doc
        for v in (None, "", "0", "false", "False", "off", "2", "bat"):
            co(v)
            names = [t["name"] for t in ts.tools()]
            check("co %r: danh sach = 20 cong cu truoc (%s)" % (v, names), names == BASELINE_TOOLS)
            check("co %r: tool_by_name(tra_kho) None" % v, ts.tool_by_name("tra_kho") is None
                  and ts.tool_by_name("TRA_KHO") is None)
            check("co %r: prompt y het yaml khong tra_kho" % v, prompt() == p_truoc)
            check("co %r: _validate moi cong cu y het truoc" % v, validate_all() == v_truoc)
            check("co %r: warehouse_query khong trong supported_entities" % v,
                  "warehouse_query" not in ts.supported_entities())
        check("prompt truoc khong nhac tra_kho", "tra_kho" not in json.dumps(p_truoc, ensure_ascii=False))
        for v in ("1", "true", "On", " yes "):
            co(v)
            names = [t["name"] for t in ts.tools()]
            check("co %r: them tra_kho (%s)" % (v, names), names == BASELINE_TOOLS + ["tra_kho"])
            r = ts._validate({"kind": "data", "tool": "tra_kho", "args": {"factory": "TMS"}}, {})
            check("co %r: _validate tra_kho -> warehouse_query TMS (%s)" % (v, r),
                  r == {"kind": "data", "tool": "tra_kho", "entity": "warehouse_query", "args": {"factory": "TMS"}})
            check("co %r: prompt co tra_kho" % v, "- tra_kho:" in prompt()[0]["content"])
        # templates.yaml: entity -> adapter tra_kho
        with open(os.path.join(os.path.dirname(ts.__file__), "..", "config", "templates.yaml"), encoding="utf-8") as f:
            tpl = [t for t in yaml.safe_load(f)["templates"] if t.get("entity") == "warehouse_query"]
        check("template warehouse_query -> adapter tra_kho", len(tpl) == 1 and tpl[0]["adapter"] == "tra_kho")
    finally:
        ts._doc = real_doc
        co(None)


# ============================================================================ (c) /analyze that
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


def _phieu_tra_kho(cau):
    """Ticket a real LLM returns for a tra_kho question (E679 (a), GS E312/E574).

    The period comes ONLY from the words of the question itself: one month
    -> ngay_ten, two months joined by 'den' -> a flat khoang (tu/den as verbatim
    strings, the ticket shape _legacy_thoi_gian reads), no month -> khong_co.
    The ticket goes through the real path (goi_tool_select -> to_legacy_obj ->
    kiem_khung); this helper never builds a khung dict by hand.
    """
    text = str(cau or "")
    thang = re.findall(r"tháng\s+(\d{1,2})/(\d{4})", text, re.IGNORECASE)
    if len(thang) >= 2 and "đến" in text.lower():
        tg = {"kieu": "khoang",
              "nguyen_van": "từ tháng %s/%s đến tháng %s/%s" % (thang[0][0], thang[0][1], thang[1][0], thang[1][1]),
              "tu_nguyen_van": "tháng %s/%s" % thang[0],
              "den_nguyen_van": "tháng %s/%s" % thang[1]}
    elif len(thang) == 1:
        tg = {"kieu": "ngay_ten",
              "nguyen_van": "tháng %s/%s" % thang[0],
              "thang_nguyen_van": "tháng %s" % thang[0][0],
              "nam_nguyen_van": thang[0][1]}
    else:
        tg = {"kieu": "khong_co"}
    return {"loai_cau": "du_lieu", "cong_cu": Groq.tool, "chi_so": [], "thoi_gian": tg}


class Groq:
    calls = []
    tool = "tra_kho"

    @staticmethod
    async def chat_async(payload, timeout):
        sys_msg = str(((payload.get("messages") or [{}])[0]).get("content") or "")
        Groq.calls.append(sys_msg[:40])
        if "bo dinh tuyen" in sys_msg:
            msgs = payload.get("messages") or [{}, {}]
            usr = str((msgs[1] if len(msgs) > 1 else {}).get("content") or "")
            cau = usr.rsplit("CAU HOI: ", 1)[-1].strip() if "CAU HOI: " in usr else usr
            return {"choices": [{"message": {"content": json.dumps(_phieu_tra_kho(cau))}}]}
        raise RuntimeError("b10s2b1: chi duoc goi LLM chon cong cu")


class Ctx:
    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return {}

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None




async def fake_record(**kw):
    return None


async def fake_analysis(**kw):
    return "nhan xet gia"


def fake_route(messages, *a, **kw):
    return "TRA LOI GIA"


MES = Mes()
REAL_C = {
    "request": mes_gateway.request, "has_keys": groq_keys.has_keys, "chat_async": groq_keys.chat_async,
    "ENABLED": ts.ENABLED, "analysis": synthesis.generate_analysis,
    "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
    "sinh": tra_kho_llm.sinh_va_chay, "snap": dw_reader.snapshot_date, "bay_gio": tks._bay_gio,
}


def install_c():
    mes_gateway.request = MES.request
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    ts.ENABLED = True
    synthesis.generate_analysis = fake_analysis
    appmod.context_manager = Ctx()
    history.record_exchange = fake_record
    llm_router.route_llm = fake_route
    tra_kho_llm.sinh_va_chay = fake_sinh
    # B10s2b2a: lich kho gia (ban sao 01/10/2026), hom nay co dinh 10/10/2026 -> thang 8/2026 da dong
    dw_reader.snapshot_date = fake_snap
    tks._bay_gio = lambda: Gia.now
    Gia.snap, Gia.now = SNAP_MAC_DINH, NOW_MAC_DINH


def restore_c():
    mes_gateway.request = REAL_C["request"]
    groq_keys.has_keys = REAL_C["has_keys"]
    groq_keys.chat_async = REAL_C["chat_async"]
    ts.ENABLED = REAL_C["ENABLED"]
    synthesis.generate_analysis = REAL_C["analysis"]
    appmod.context_manager = REAL_C["ctx"]
    history.record_exchange = REAL_C["record"]
    llm_router.route_llm = REAL_C["route"]
    tra_kho_llm.sinh_va_chay = REAL_C["sinh"]
    dw_reader.snapshot_date = REAL_C["snap"]
    tks._bay_gio = REAL_C["bay_gio"]


client = TestClient(appmod.app, raise_server_exceptions=False)
# Cau KHONG co tu khoa uu tien (domain_registry.priority_entity): "ton kho" bi reconcile_with_text doi sang ton_kho
# (cong cu co san thang LLM) — dung nhu thiet ke, tra_kho la duong cuoi khi khong cong cu nao khop
Q = "Tháng 8/2026 mỗi ca quét bao nhiêu lượt?"


def ask(text=Q, factory="TMS", tok=USER_TOK, flag="1", mes_status=200, sinh_kq=None, sid="b10s2b1", locale="vi"):
    co(flag)
    ss._token_cache.clear()
    MES.reset()
    MES.status = mes_status
    Groq.calls = []
    Gia.sinh_calls, Gia.sinh_kq = [], sinh_kq
    SU_KIEN.clear()
    ctx = {"locale": locale, "session_id": sid}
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


def tables(body):
    return [b for b in (body.get("blocks") or []) if b.get("type") == "table"]


def _bo_bien(body):
    """Bo truong doi theo lan chay (request_id, thoi gian) truoc khi so hai body."""
    s = json.dumps(body, ensure_ascii=False, sort_keys=True, default=str)
    b = json.loads(s)
    for k in ("request_id", "elapsed_ms", "timing", "generated_at", "ts", "timestamp"):
        b.pop(k, None)
    return b


def analyze_cases():
    install_c()
    try:
        code, body = ask()
        t = tables(body)
        check("TMS: HTTP 200 (%s)" % code, code == 200)
        check("TMS: sinh_va_chay 1 lan voi FAC01 (%s)" % Gia.sinh_calls,
              [c[1] for c in Gia.sinh_calls] == ["FAC01"])
        check("TMS: cau goi = cau nguoi hoi (%s)" % Gia.sinh_calls, Gia.sinh_calls and Gia.sinh_calls[0][0] == Q)
        check("TMS: kiem token 1 lan qua PROD TMS bang token nguoi hoi (%s)" % MES.checks,
              len(MES.checks) == 1 and MES.checks[0][0].startswith(PROD_TMS) and MES.checks[0][1] == "Bearer " + USER_TOK)
        check("TMS: 0 goi API MES khac (%s)" % MES.fetches, not MES.fetches)
        check("TMS: bang co so FAC01 111.5 (%s)" % [x.get("rows") for x in t],
              # planner gan factoryCode (routing) vao moi dong nhu moi adapter; cot an trong bang
              len(t) == 1 and t[0]["rows"] == [{"scope": "warehouse", "unit": "PCS", "ton": "111.5",
                                                "factoryCode": "TMS"}])
        check("TMS: khong co so DJVN", "222" not in json.dumps(body, ensure_ascii=False))
        check("TMS: 1 luot LLM (chon cong cu) (%s)" % Groq.calls, len(Groq.calls) == 1)
        code, body = ask(factory="DJVN")
        t = tables(body)
        check("DJVN: sinh_va_chay DJVN1 (%s)" % Gia.sinh_calls, [c[1] for c in Gia.sinh_calls] == ["DJVN1"])
        check("DJVN: kiem token qua PROD DJVN (%s)" % MES.checks,
              len(MES.checks) == 1 and MES.checks[0][0].startswith(PROD_DJVN))
        check("DJVN: bang co so DJVN1 222, khong 111.5 (%s)" % [x.get("rows") for x in t],
              len(t) == 1 and t[0]["rows"][0]["ton"] == "222" and "111.5" not in json.dumps(body))
        # cac cua chan -> cau co dinh, 0 sinh_va_chay
        for ten, kw, chua in (("khong token", {"tok": None}, "token MES"),
                              ("routing test FAC01_CLOUD", {"factory": "FAC01_CLOUD"}, "production"),
                              ("token bi MES tu choi 403", {"mes_status": 403}, "không xác nhận"),
                              ("token MES 500", {"mes_status": 500}, "không xác nhận")):
            code, body = ask(**kw)
            check("%s: HTTP 200 (%s)" % (ten, code), code == 200)
            check("%s: 0 sinh_va_chay (%s)" % (ten, Gia.sinh_calls), not Gia.sinh_calls)
            if ten == "khong token":
                # B111 (luat B1): khong token -> cong chung _kiem_quyen_mes (sau dinh tuyen, truoc nhanh tra_kho) tra
                # cau co dinh "can dang nhap MES" (error mes_login_required), 0 luot MES; khong con cau "token MES"
                # rieng cua nhanh tra_kho (intent.source) -> kiem theo luat moi, giu 0 sinh_va_chay + khong bang.
                check("%s: cau co dinh can dang nhap MES (%s)" % (ten, str(body.get("chat_text"))[:80]),
                      "đăng nhập MES" in str(body.get("chat_text") or "")
                      and body.get("error") == "mes_login_required")
                check("%s: 0 luot MES (%s)" % (ten, MES.checks + MES.fetches), not MES.checks and not MES.fetches)
            else:
                check("%s: cau co dinh (%s)" % (ten, str(body.get("chat_text"))[:80]),
                      chua in str(body.get("chat_text") or "") and (body.get("intent") or {}).get("source") == "tra_kho")
            check("%s: khong bang" % ten, not tables(body))
        code, body = ask(sinh_kq={"ok": False, "hoi_lai": "Bạn muốn xem kho nào?"})
        check("hoi_lai -> chat_text = cau hoi lai", body.get("chat_text") == "Bạn muốn xem kho nào?")
        code, body = ask(sinh_kq=dict(_sinh_mac_dinh("FAC01"), dong=[], so_dong=0))
        check("0 dong -> cau co dinh, khong bang", "không có dòng nào" in str(body.get("chat_text"))
              and not tables(body))
        for la in (" \u200b", " \x00", "\u00a0"):
            code, body = ask(text=Q + la)
            check("cau co %r -> 200, sinh_va_chay nhan nguyen cau (%s)" % (la, code),
                  code == 200 and Gia.sinh_calls == [(Q + la, "FAC01")])
        # Surrogate le: duong chung /analyze 500 ca khi co tat (JSONResponse cua cau tra loi chinh, co tu truoc
        # B10s2b1 -> de-xuat-xu-ly-sau). O day chi kiem tra_kho khong lam khac di.
        code_on, _ = ask(text=Q + " \ud800")
        code_off, _ = ask(text=Q + " \ud800", flag=None)
        check("surrogate le: co bat cung ma HTTP voi co tat (%s/%s)" % (code_on, code_off), code_on == code_off)
        code, body = ask(sinh_kq=RuntimeError("x"))
        check("sinh_va_chay nem -> HTTP 200 cau co dinh (%s)" % code, code == 200
              and "Chưa tra được kho" in str(body.get("chat_text")))
        # co tat: tra_kho khong ton tai -> y het yaml khong co muc tra_kho
        real_doc = ts._doc
        doc = real_doc()
        stripped = dict(doc, tools=[x for x in doc["tools"] if x.get("name") != "tra_kho"])
        for v in (None, "0"):
            code1, body1 = ask(flag=v)
            check("co %r: 0 sinh_va_chay (%s)" % (v, Gia.sinh_calls), not Gia.sinh_calls)
            check("co %r: khong cau tra_kho" % v, (body1.get("intent") or {}).get("source") != "tra_kho")
            try:
                ts._doc = lambda: stripped
                code2, body2 = ask(flag="1")     # co bat nhung yaml khong co muc -> = truoc khi sua
            finally:
                ts._doc = real_doc
            check("co %r: body y het truoc khi sua (%s/%s)" % (v, code1, code2),
                  code1 == code2 and _bo_bien(body1) == _bo_bien(body2))
    finally:
        restore_c()
        co(None)


# ============================================================================ (e) B10s2b2a
def ask_raw(text, factory="TMS", tok=USER_TOK, flag="1", sid="b10s2b2a"):
    """Nhu ask nhung gui body JSON ma hoa ASCII (\\ud800 di nguyen dang escape nhu client that), khong qua httpx
    json= (httpx ma hoa UTF-8 truoc -> surrogate le vo ngay o client)."""
    co(flag)
    ss._token_cache.clear()
    MES.reset()
    Groq.calls = []
    Gia.sinh_calls, Gia.sinh_kw, Gia.sinh_kq = [], [], None
    SU_KIEN.clear()
    ctx = {"locale": "vi", "session_id": sid, "factoryCode": factory, "mesToken": tok}
    raw = json.dumps({"input": text, "context": ctx}, ensure_ascii=True).encode("ascii")
    r = goi_analyze(client, "/analyze", content=raw, headers={"Authorization": "Bearer " + API_KEY,
                                                      "Content-Type": "application/json"})
    try:
        body = r.json()
    except Exception:
        body = {}
    return r.status_code, body, r.content


def surrogate_cases():
    f = appmod._sua_surrogate
    for ten, vao, ra in (("dau", "\ud800abc", "?abc"), ("giua", "ab\udfffc", "ab?c"), ("cuoi", "abc\udbff", "abc?"),
                         ("chi surrogate", "\ud800", "?"), ("hai nua le", "\udc00\ud800", "??"),
                         ("cap hop le (emoji tach hai nua)", "a😀b", "a\U0001F600b"),
                         ("emoji san", "a\U0001F600b", "a\U0001F600b"), ("cap + le", "😀\ud83d", "\U0001F600?"),
                         ("khong surrogate", "Tồn kho tháng 8/2026", "Tồn kho tháng 8/2026"), ("rong", "", ""),
                         ("ZWSP giu (lop sau lo)", "a​b", "a​b")):
        kq = f(vao)
        check("_sua_surrogate %s -> %r (%r)" % (ten, ra, kq), kq == ra)
        check("_sua_surrogate %s -> ma hoa UTF-8 duoc" % ten, kq.encode("utf-8") is not None)
    check("_sua_surrogate khong phai chuoi -> giu", f(None) is None and f(5) == 5)
    install_c()
    try:
        for flag in ("1", None):
            for ten, text, sinh_nhan in (("dau", "\ud800" + Q, "?" + Q), ("giua", Q[:13] + "\ud800" + Q[13:],
                                                                         Q[:13] + "?" + Q[13:]),
                                         ("cuoi", Q + " \ud800", Q + " ?"), ("le thap", Q + " \udc00", Q + " ?"),
                                         ("emoji", Q + " \U0001F600", Q + " \U0001F600"),
                                         ("emoji escape cap", Q + " 😀", Q + " \U0001F600")):
                code, body, raw = ask_raw(text, flag=flag)
                check("surrogate %s co %r -> HTTP 200 (%s)" % (ten, flag, code), code == 200)
                check("surrogate %s co %r -> body UTF-8 hop le" % (ten, flag), _utf8(raw))
                ui = body.get("user_input")
                check("surrogate %s co %r -> user_input khong con surrogate (%r)" % (ten, flag, str(ui)[-6:]),
                      ui is None or not any(0xD800 <= ord(c) <= 0xDFFF for c in str(ui)))
                if flag == "1":
                    check("surrogate %s -> sinh_va_chay nhan cau da sach (%r)" % (ten, Gia.sinh_calls[:1]),
                          Gia.sinh_calls == [(sinh_nhan, "FAC01")])
                else:
                    check("surrogate %s co tat -> 0 sinh_va_chay" % ten, not Gia.sinh_calls)
        # Dot bien: bo lam sach o cua vao -> 500 tro lai (test nay that su bat loi B10s2b1x)
        goc = appmod._sua_surrogate
        try:
            appmod._sua_surrogate = lambda x: x
            logging.disable(logging.CRITICAL)  # 500 co chu y: khong in traceback ra ket qua test
            ma = [ask_raw(Q + " \ud800", flag=v)[0] for v in ("1", None)]
        finally:
            logging.disable(logging.NOTSET)
            appmod._sua_surrogate = goc
        check("dot bien 'bo _sua_surrogate' bi bat (%s)" % ma, any(m != 200 for m in ma))
    finally:
        restore_c()
        co(None)


def _utf8(b):
    try:
        b.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def analyze_ky_cases():
    install_c()
    try:
        # Thang dang chay (10/2026, hom nay gia 10/10): tra_kho KHONG doc kho, ve duong cu + ghi chu
        code, body = ask(text="Tháng 10/2026 mỗi ca quét bao nhiêu lượt?")
        check("ky mo /analyze: HTTP 200 (%s)" % code, code == 200)
        check("ky mo /analyze: 0 sinh_va_chay (%s)" % Gia.sinh_calls, not Gia.sinh_calls)
        check("ky mo /analyze: nguon tra_kho_ve_duong_cu (%s)" % body.get("intent"),
              (body.get("intent") or {}).get("source") == "tra_kho_ve_duong_cu")
        check("ky mo /analyze: ghi chu chua dong so (%s)" % str(body.get("chat_text"))[:120],
              "chưa đóng sổ" in str(body.get("chat_text") or "") and "09/2026" in str(body.get("chat_text")))
        check("ky mo /analyze: khong bang", not tables(body))
        # Vat moc: thang 9 (dong) -> 10 (mo): ca khoang ve duong cu, khong ghep kho + API
        code, body = ask(text="Từ tháng 9/2026 đến tháng 10/2026 mỗi ca quét bao nhiêu lượt?")
        check("vat moc /analyze: 0 sinh_va_chay, ve duong cu (%s %s)" % (Gia.sinh_calls, body.get("intent")),
              code == 200 and not Gia.sinh_calls
              and (body.get("intent") or {}).get("source") == "tra_kho_ve_duong_cu")
        # Lich kho khong doc duoc -> khong chac -> khong doc kho
        Gia.snap = dw_reader.DwUnavailable("x")
        try:
            code, body = ask()
        finally:
            Gia.snap = SNAP_MAC_DINH
        check("lich kho loi /analyze: 0 sinh_va_chay, ve duong cu (%s)" % body.get("intent"),
              code == 200 and not Gia.sinh_calls
              and (body.get("intent") or {}).get("source") == "tra_kho_ve_duong_cu")
        # Thang da dong van ra so (thang 8)
        code, body = ask()
        check("thang dong /analyze: sinh_va_chay voi han_thang 2026-09 (%s)" % Gia.sinh_kw,
              Gia.sinh_kw == [{"han_thang": "2026-09"}] and len(tables(body)) == 1)
        # Khong moc thoi gian -> app hoi lai ky TRUOC tra_kho
        code, body = ask(text="Thống kê số lượt quét mỗi ca")
        check("thieu ky /analyze: hoi lai ky, 0 sinh (%s %s)" % (body.get("needs_period"), Gia.sinh_calls),
              code == 200 and not Gia.sinh_calls and body.get("needs_period") is True)
    finally:
        restore_c()
        co(None)


def template_cases():
    from app.planner.query_builder import QueryBuilder

    qb = QueryBuilder()
    tat_ca = QueryBuilder._templates or []
    for v in (None, "", "0", "false", "off", "2"):
        co(v)
        check("co %r: find_template warehouse_query -> None" % v,
              qb.find_template("warehouse_query", "statistic", None) is None
              and qb.find_template_with_metrics("warehouse_query", "statistic", None, ["report_file"]) is None)
        check("co %r: get_template_by_id(tra_kho.default) -> None" % v, qb.get_template_by_id("tra_kho.default") is None)
        p = qb.build({"entity": "warehouse_query", "action": "statistic", "template_id": "tra_kho.default"})
        check("co %r: build ep template tra_kho -> khong adapter tra_kho (%s)" % (v, p.get("adapter")),
              p.get("adapter") != "tra_kho")
        check("co %r: chi bot dung template tra_kho" % v,
              len(qb._mau()) == len(tat_ca) - 1 and all(t.get("adapter") != "tra_kho" for t in qb._mau()))
        check("co %r: template khac y nguyen (inventory)" % v,
              (qb.find_template("inventory", "statistic", None) or {}).get("id") == "supply.stock.default")
    # Dot bien: bo loc trong _mau -> template tra_kho lot khi co tat
    goc = QueryBuilder.__dict__["_mau"]  # giu nguyen staticmethod khi tra lai
    try:
        QueryBuilder._mau = staticmethod(lambda: QueryBuilder._templates or [])
        co(None)
        check("dot bien 'bo loc template co tat' bi bat",
              qb.find_template("warehouse_query", "statistic", None) is not None)
    finally:
        QueryBuilder._mau = goc
    for v in ("1", "true", " on "):
        co(v)
        t = qb.find_template("warehouse_query", "statistic", None)
        check("co %r: find_template -> tra_kho.default" % v, (t or {}).get("id") == "tra_kho.default")
        check("co %r: du template" % v, len(qb._mau()) == len(tat_ca))
    co(None)


def kiem_ky_cases():
    k = tra_kho_llm.kiem_ky
    O = ["facts_daily_output"]
    S = ["fact_stock_month"]
    D = ["dim_material"]
    W = "SELECT SUM(qty) AS q FROM core.facts_daily_output WHERE "
    M = "SELECT scope, unit, SUM(closing_qty) AS t FROM core.fact_stock_month WHERE scope = 'warehouse' AND "
    CA = (  # (ten, sql, bang, han, phai_qua)
        ("thang = YYYY-MM dong", M + "month = '2026-08' GROUP BY scope, unit", S, "2026-08", True),
        ("thang = YYYY-MM mo", M + "month = '2026-09' GROUP BY scope, unit", S, "2026-08", False),
        ("IN nhieu thang dong", M + "month IN ('2026-06', '2026-07', '2026-08') GROUP BY scope, unit, month", S,
         "2026-08", True),
        ("IN co mot thang mo", M + "month IN ('2026-07', '2026-09') GROUP BY scope, unit, month", S, "2026-08", False),
        ("BETWEEN dong", W + "date BETWEEN '2026-08-01' AND '2026-08-31'", O, "2026-08", True),
        ("BETWEEN vat moc", W + "date BETWEEN '2026-08-01' AND '2026-09-02'", O, "2026-08", False),
        ("ngay = dong", W + "date = '2026-08-31'", O, "2026-08", True),
        ("ngay = mo", W + "date = '2026-09-01'", O, "2026-08", False),
        (">= dong va < dau thang sau", W + "date >= '2026-08-01' AND date < '2026-09-01'", O, "2026-08", True),
        (">= dong va <= dau thang sau", W + "date >= '2026-08-01' AND date <= '2026-09-01'", O, "2026-08", False),
        ("< giua thang sau", W + "date >= '2026-08-01' AND date < '2026-09-02'", O, "2026-08", False),
        ("chi >= (khong chan tren)", W + "date >= '2026-08-01'", O, "2026-08", False),
        ("chi > (khong chan tren)", W + "date > '2026-07-31'", O, "2026-08", False),
        ("literal <= cot (chan duoi)", W + "'2026-08-01' <= date", O, "2026-08", False),
        ("literal > cot (chan tren)", W + "'2026-09-01' > date AND date >= '2026-08-01'", O, "2026-08", True),
        (">= mo", W + "date >= '2026-09-01' AND date <= '2026-09-30'", O, "2026-08", False),
        ("DATE '..'", W + "date <= DATE '2026-08-31'", O, "2026-08", True),
        ("::date", W + "date <= '2026-08-31'::date", O, "2026-08", True),
        ("CAST mo", W + "date <= CAST('2026-09-30' AS date)", O, "2026-08", False),
        ("literal trong chuoi khac", W + "to_char(date, 'YYYY-MM') = 'ky 2026-09 nhe'", O, "2026-08", False),
        ("timestamp trong chuoi", W + "date <= '2026-08-31 23:59:59'", O, "2026-08", True),
        ("dd/mm/yyyy mo", W + "date <= to_date('01/09/2026', 'DD/MM/YYYY')", O, "2026-08", False),
        ("mm/yyyy mo", W + "to_char(date, 'MM/YYYY') = '09/2026'", O, "2026-08", False),
        ("YYYYMMDD gon mo", W + "to_char(date, 'YYYYMMDD') <= '20260901'", O, "2026-08", False),
        ("YYYYMM gon dong", W + "to_char(date, 'YYYYMM') = '202608'", O, "2026-08", True),
        ("nam tron chua dong", W + "to_char(date, 'YYYY') = '2026'", O, "2026-08", False),
        ("nam tron da dong", W + "to_char(date, 'YYYY') = '2025'", O, "2026-08", True),
        ("nam tron dong khi thang 12 dong", W + "to_char(date, 'YYYY') = '2026'", O, "2026-12", True),
        ("extract nam so", W + "extract(year from date) = 2026", O, "2026-08", False),
        ("make_date mo", W + "date <= make_date(2026, 9, 1)", O, "2026-08", False),
        ("so YYYYMM sai thang", W + "to_number(to_char(date, 'YYYYMM'), '999999') <= 202613", O, "2026-08", False),
        ("thang 13 trong chuoi", M + "month = '2026-13' GROUP BY scope, unit", S, "2026-08", False),
        ("ngay 30/02", W + "date <= '2026-02-30'", O, "2026-08", False),
        ("current_date", W + "date <= current_date", O, "2026-08", False),
        ("now()", W + "date <= now()", O, "2026-08", False),
        ("CURRENT_DATE hoa", W + "date >= '2026-08-01' AND date <= CURRENT_DATE", O, "2026-08", False),
        ("interval", W + "date <= DATE '2026-07-31' + interval '1 month'", O, "2026-08", False),
        ("cong ngay", W + "date <= DATE '2026-08-31' + 30", O, "2026-08", False),
        ("tru ngay", W + "date <= '2026-09-30'::date - 1", O, "2026-08", False),
        ("fact khong loc ky", "SELECT SUM(qty) AS q FROM core.facts_daily_output", O, "2026-08", False),
        ("literal chi o SELECT", "SELECT '2026-08' AS ky, SUM(qty) AS q FROM core.facts_daily_output", O, "2026-08",
         False),
        ("dim khong ky", "SELECT material_code FROM core.dim_material", D, "2026-08", True),
        ("so khong phai ngay (khong ham ngay)", W + "date <= '2026-08-31' AND qty > 2026", O, "2026-08", True),
        ("ma vat tu co cham so", W + "date <= '2026-08-31' AND model_code = 'A-1234.5'", O, "2026-08", True),
        ("LIMIT", W + "date <= '2026-08-31' LIMIT 200", O, "2026-08", True),
        ("giao nam dong", W + "date BETWEEN '2026-12-01' AND '2026-12-31'", O, "2026-12", True),
        ("< dau thang 1 nam sau", W + "date >= '2026-12-01' AND date < '2027-01-01'", O, "2026-12", True),
        ("han hong", W + "date = '2026-08-01'", O, "2026-8", False),
        ("han None", W + "date = '2026-08-01'", O, None, False),
        ("han thang 13", W + "date = '2026-08-01'", O, "2026-13", False),
        ("sql rong", "", O, "2026-08", False),
        ("sql khong tach duoc", "SELECT 'abc", O, "2026-08", False),
        # --- v2: chan tren theo cau truc (moi FROM core.<fact> co ve AND chan tren o WHERE cung tang)
        ("OR sau chan tren", W + "date <= '2026-08-31' OR qty > 0", O, "2026-08", False),
        ("OR truoc AND (uu tien AND)", W + "qty > 0 OR qty < 5 AND date <= '2026-08-31'", O, "2026-08", False),
        ("OR long trong ngoac", W + "date <= '2026-08-31' AND (qty > 0 OR qty < 0)", O, "2026-08", False),
        ("!= moc", W + "date != '2026-08-31'", O, "2026-08", False),
        ("NOT IN", W + "date <= '2026-08-31' AND line_code NOT IN ('A')", O, "2026-08", False),
        ("IS DISTINCT FROM", W + "date <= '2026-08-31' AND line_code IS DISTINCT FROM 'A'", O, "2026-08", False),
        ("IS NOT NULL van qua", W + "date <= '2026-08-31' AND line_code IS NOT NULL", O, "2026-08", True),
        ("IS NOT TRUE", W + "date <= '2026-08-31' IS NOT TRUE", O, "2026-08", False),
        ("chan tren IS NULL", W + "date <= '2026-08-31' IS NULL", O, "2026-08", False),
        ("(chan tren) = false", W + "(date <= '2026-08-31') = false", O, "2026-08", False),
        ("INTERSECT", W + "date <= '2026-08-31' INTERSECT SELECT SUM(qty) FROM core.facts_daily_output", O,
         "2026-08", False),
        ("CTE co chan tren",
         "WITH x AS (SELECT line_code, qty FROM core.facts_daily_output WHERE date <= '2026-08-31') "
         "SELECT line_code, SUM(qty) AS q FROM x GROUP BY line_code", O, "2026-08", True),
        ("CTE khong chan tren",
         "WITH x AS (SELECT line_code, qty FROM core.facts_daily_output WHERE qty > 0) "
         "SELECT line_code, SUM(qty) AS q FROM x WHERE line_code <= '2026-08-31' GROUP BY line_code", O, "2026-08",
         False),
        ("bang dan xuat co chan tren",
         "SELECT SUM(q) AS t FROM (SELECT qty AS q FROM core.facts_daily_output WHERE date <= '2026-08-31') s", O,
         "2026-08", True),
        ("bang dan xuat, chan o ngoai",
         "SELECT SUM(q) AS t FROM (SELECT qty AS q, date AS d FROM core.facts_daily_output) s WHERE d <= '2026-08-31'",
         O, "2026-08", False),
        ("truy van con o WHERE khong ky",
         W + "date <= '2026-08-31' AND qty > (SELECT AVG(qty) FROM core.facts_daily_output)", O, "2026-08", False),
        ("chan tren trong CASE", W + "CASE WHEN qty > 0 THEN date <= '2026-08-31' ELSE true END", O, "2026-08",
         False),
        ("so hoc ben cot", W + "date - 30 <= '2026-08-31'", O, "2026-08", False),
        ("to_char YYYY <= YYYY-MM (khac do dai)", W + "to_char(date, 'YYYY') <= '2026-08'", O, "2026-08", False),
        ("to_char YYYY-DD khong don dieu", W + "to_char(date, 'YYYY-DD') = '2026-08'", O, "2026-08", False),
        ("month < dau thang sau (chuoi ngan)", M + "month < '2026-09-01' GROUP BY scope, unit", S, "2026-08", False),
        ("month < YYYY-MM sau", M + "month < '2026-09' GROUP BY scope, unit", S, "2026-08", True),
        ("date_trunc year", W + "date_trunc('year', date) <= '2026-08-31'", O, "2026-08", False),
        ("date_trunc week", W + "date_trunc('week', date) <= '2026-08-31'", O, "2026-08", False),
        ("date_trunc month", W + "date_trunc('month', date) = '2026-08-01'", O, "2026-08", True),
        ("to_date ben moc (khong nhan)", W + "date <= to_date('31/08/2026', 'DD/MM/YYYY')", O, "2026-08", False),
        ("chan tren cot khac ky", W + "line_code <= '2026-08-31'", O, "2026-08", False),
        ("plan_date", "SELECT SUM(plan_qty) AS q FROM core.facts_daily_po WHERE plan_date <= '2026-08-31'",
         ["facts_daily_po"], "2026-08", True),
        ("bi danh bang q.date", "SELECT SUM(o.qty) AS q FROM core.facts_daily_output o WHERE o.date <= '2026-08-31'",
         O, "2026-08", True),
        ("BETWEEN SYMMETRIC", W + "date BETWEEN SYMMETRIC '2026-08-01' AND '2026-08-31'", O, "2026-08", False),
        ("IN co mot phan tu khong phai moc", M + "month IN ('2026-08', scope) GROUP BY scope, unit", S, "2026-08",
         False),
        ("bang=[] van nhan fact trong cau", W + "qty > 0", [], "2026-08", False),
        ("han toan kho", W + "date <= '2026-08-31'", O, "２０２６-08", False),
    )
    for ten, sql, bang, han, qua in CA:
        ly = k(sql, han, bang)
        check("kiem_ky %s -> %s (%s)" % (ten, "qua" if qua else "tu choi", ly[:90]), (ly == "") == qua)


class _GroqSql:
    def __init__(self, sqls):
        self.sqls = list(sqls)
        self.goi = 0

    async def chat_async(self, payload, timeout):
        self.goi += 1
        sql = self.sqls.pop(0) if self.sqls else ""
        return {"choices": [{"message": {"content": json.dumps({"sql": sql, "giai_thich": "Tổng theo loại"})}}]}


def sinh_han_cases():
    from app.adapters import tra_kho as tk

    real = {"has": groq_keys.has_keys, "chat": groq_keys.chat_async, "chay": tk.chay,
            "cg": tra_kho_llm._cache_get, "cs": tra_kho_llm._cache_set}
    chay_goi = []
    cache = {}

    async def fake_chay(sql, factory):
        chay_goi.append((sql, factory))
        return {"ok": True, "cot": ["scope", "unit", "t"], "dong": [["warehouse", "PCS", "5"]], "so_dong": 1,
                "bang": ["core.fact_stock_month"], "co_the_bi_cat": False}

    async def cg(key):
        return cache.get("hit")

    async def cs(key, val):
        return None

    dong = "SELECT scope, unit, SUM(closing_qty) AS t FROM core.fact_stock_month WHERE month = '%s' GROUP BY scope, unit"
    sinh = REAL_A["sinh"]
    try:
        groq_keys.has_keys = lambda: True
        tk.chay = fake_chay
        tra_kho_llm._cache_get = cg
        tra_kho_llm._cache_set = cs

        _BO_TRONG = object()

        def chay(sqls, han=_BO_TRONG, hit=None):
            g = _GroqSql(sqls)
            groq_keys.chat_async = g.chat_async
            chay_goi.clear()
            cache.clear()
            if hit:
                cache["hit"] = {"sql": hit, "giai_thich": ""}
            if han is _BO_TRONG:
                try:
                    r = asyncio.run(sinh("Tồn kho theo loại?", "FAC01"))
                except TypeError as e:
                    r = {"ok": False, "type_error": str(e)}
            else:
                r = asyncio.run(sinh("Tồn kho theo loại?", "FAC01", han_thang=han, tu_ngay="2026-08-01",
                                     den_ngay="2026-08-31"))
            return r, g.goi

        r, n = chay([dong % "2026-08"], "2026-09")
        check("sinh han: thang dong -> chay kho 1 lan (%s)" % r.get("ly_do"), r.get("ok") and len(chay_goi) == 1)
        r, n = chay([dong % "2026-10", dong % "2026-09"], "2026-09")
        check("sinh han: SQL vuot -> vuot_ky, KHONG chay kho (%s %s)" % (r.get("ly_do"), chay_goi),
              not r.get("ok") and r.get("vuot_ky") is True and not chay_goi)
        check("sinh han: SQL vuot -> 1 luot LLM, khong cho sua (%d)" % n, n == 1)
        for han in (None, "", "2026-9", "2026-13", 202609, "x"):
            r, n = chay([dong % "2026-08"], han)
            check("sinh han %r -> vuot_ky, 0 LLM 0 kho (%s %d)" % (han, r.get("ly_do"), n),
                  not r.get("ok") and r.get("vuot_ky") is True and n == 0 and not chay_goi)
        r, n = chay([dong % "2026-10"])
        # B10s2b2b: han_thang bat buoc -> bo trong la TypeError, khong con duong doc kho bo qua kiem ky
        check("sinh khong truyen han -> TypeError, 0 LLM 0 kho (%s)" % r, "han_thang" in str(r.get("type_error"))
              and n == 0 and not chay_goi)
        r, n = chay([dong % "2026-08"], "2026-09", hit=dong % "2026-10")
        check("sinh han: SQL cache vuot -> vuot_ky, 0 kho 0 LLM (%s %d)" % (chay_goi, n),
              r.get("vuot_ky") is True and not chay_goi and n == 0)
        r, n = chay([], "2026-09", hit=dong % "2026-08")
        check("sinh han: SQL cache dong -> chay tu cache", r.get("ok") and r.get("tu_cache") and len(chay_goi) == 1)
    finally:
        groq_keys.has_keys = real["has"]
        groq_keys.chat_async = real["chat"]
        tk.chay = real["chay"]
        tra_kho_llm._cache_get = real["cg"]
        tra_kho_llm._cache_set = real["cs"]


# ============================================================================ (d) dot bien
DOT_BIEN = (
    ("bo kiem token", "    if ok is not True:\n        raise _tu_choi(", "    if False:\n        raise _tu_choi("),
    ("bo kiem thieu token", "    if not token:\n        raise _tu_choi(", "    if False:\n        raise _tu_choi("),
    ("goi LLM truoc kiem token", "    # 4. quyen theo token nguoi hoi\n",
     "    # 4. quyen theo token nguoi hoi\n    await tra_kho_llm.sinh_va_chay(plan.get(\"raw_query\"), code)\n"),
    ("bo loc co trong service", "    if not tra_kho_chat_bat():\n", "    if False:\n"),
    ("lui FAC01 khi thieu nha may", "        raise ThieuNhaMay(\"tra_kho\")\n    routing = routing.strip().upper()",
     "        routing = \"TMS\"\n    routing = routing.strip().upper()"),
    ("bo kiem production", "    if not is_production(routing):\n", "    if False:\n"),
    ("bo kiem kho bat", "    if not dw_reader.enabled():\n", "    if False:\n"),
    ("bo loc so giai_thich", "and not _co_so(gt):", ":"),
    ("dung routing thay ma goc", "tra_kho_llm.sinh_va_chay(plan.get(\"raw_query\"), code, han_thang=han,",
     "tra_kho_llm.sinh_va_chay(plan.get(\"raw_query\"), routing, han_thang=han,"),
    # B10s2b2a
    ("bo hoi lai thieu ky", "    if ky is None:\n        raise _tu_choi(\"thieu_ky\",",
     "    if ky is None:\n        ky = (date(2026, 8, 1), date(2026, 8, 31))\n"
     "    if False:\n        raise _tu_choi(\"thieu_ky\","),
    ("bo chan ky mo", "    if han is None or not all(dw_reader.month_closed(m, now, snap)",
     "    if han is None or not any(dw_reader.month_closed(m, now, snap)"),
    # (chi kiem thang CUOI ky la dot bien tuong duong: dong ky co tinh don dieu) -> kiem thang DAU ky
    ("chi kiem thang dau ky", "for m in dw_reader.months_between(d0, d1)):",
     "for m in dw_reader.months_between(d0, d0)):"),
    ("lich kho loi coi nhu dong", "        snap = None\n    if isinstance(snap, datetime):",
     "        snap = date(2026, 10, 1)\n    if isinstance(snap, datetime):"),
    ("khong truyen han_thang", "code, han_thang=han, tu_ngay=d0, den_ngay=d1)", "code, tu_ngay=d0, den_ngay=d1)"),
    ("bo xu ly vuot_ky", "        if r.get(\"vuot_ky\"):\n", "        if False:\n"),
    ("doc lich kho truoc kiem token", "    # 4. quyen theo token nguoi hoi\n",
     "    # 4. quyen theo token nguoi hoi\n    await dw_reader.snapshot_date(code)\n"),
)


def _nap_ban_sao(src_path, thay):
    t = tempfile.mkdtemp(prefix="b10s2b1_db_")
    try:
        with open(src_path, encoding="utf-8") as f:
            src = f.read()
        if thay:
            assert thay[0] in src, "khong tim thay doan dot bien: %r" % thay[0]
            src = src.replace(thay[0], thay[1])
        p = os.path.join(t, "tra_kho_service_ban_sao.py")
        with open(p, "w", encoding="utf-8") as f:
            f.write(src)
        mod = types.ModuleType("app.adapters.tra_kho_service_ban_sao")
        mod.__file__ = src_path
        mod.__package__ = "app.adapters"
        with open(p, encoding="utf-8") as f:
            exec(compile(f.read(), p, "exec"), mod.__dict__)
        return mod
    finally:
        shutil.rmtree(t)


def mutation_cases():
    goc = tks.__file__
    sach = []
    service_cases(_nap_ban_sao(goc, None), sach)
    check("ban sao khong dot bien DAT (%s)" % sach[:3], not sach)
    for ten, a, b in DOT_BIEN:
        try:
            M = _nap_ban_sao(goc, (a, b))
        except AssertionError as e:
            check("dot bien %s: %s" % (ten, e), False)
            continue
        bat = []
        service_cases(M, bat)
        check("dot bien '%s' bi bat (%d ca hong)" % (ten, len(bat)), bool(bat))
    # Dot bien tool_selector: bo loc co -> danh sach co tra_kho khi tat
    real_tools = ts.tools
    try:
        ts.tools = lambda: [t for t in (ts._doc().get("tools") or []) if isinstance(t, dict) and t.get("name")]
        co(None)
        check("dot bien 'bo loc co tool_selector' bi bat",
              [t["name"] for t in ts.tools()] != BASELINE_TOOLS)
    finally:
        ts.tools = real_tools


logging.getLogger().setLevel(logging.WARNING)
# Ca loi co chu y (token loi, sinh_va_chay nem) in canh bao moi lan x 10 dot bien -> tat de doc duoc ket qua
logging.getLogger("app.adapters").setLevel(logging.ERROR)
try:
    service_cases(tks)
    selector_cases()
    analyze_cases()
    kiem_ky_cases()
    sinh_han_cases()
    template_cases()
    surrogate_cases()
    analyze_ky_cases()
    mutation_cases()
finally:
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

# BAI 54 v5: hai ca bat buoc cua bo (khai A + plan/tham so khong mang A -> MES nhan A; tham so B -> Tron)
for _t, _ok, _info in hai_ca_v5('supply'):
    check(_t, _ok)
print("%d/%d ca dung" % (total - fails, total))
print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
