# -*- coding: utf-8 -*-
"""KHOAN-GAN-NHAT-V1 — "ngay gan nhat co du lieu" (GS E249, #3174/#3175).

Luat: "gan nhat" tran (khong so) = MOT ngay — ngay gan nhat CO BAN GHI khop dieu kien cua luot,
tim lui toi da 90 ngay; neu ngay do + tra ban ghi ngay do; khong co trong 90 ngay -> cau co dinh.

A. Don vi: time_expressions.find() / kieu_thoi_gian.doi_moc / dau_hieu_thoi_gian.co_tu_chi_ky /
   khung_tra_loi.cau (2 khoa moi, vi/en/ko).
B. /analyze (TestClient, MES gia, fake selector — mau test_b69_ke_thua_ky.py):
   B1 noi tiep #3175 sau luot #3174 (PQC TMS, ky 23/06~13/11): MES gia co ban ghi D-3 va D-40
      -> chi ban ghi D-3, cau tra loi neu ngay D-3, MES chi goi 1 lan cua so 90 ngay.
   B2 doc lap vi/en/ko: cung hanh vi.
   B3 rong 90 ngay (chi co ban ghi D-120) -> cau co dinh, 0 so (ngoai "90" trong chinh cau do).
   B4 "3 ngay gan nhat" / "last 30 days" / "최근 7일" -> giu nguyen ky N ngay, KHONG doi thanh latest_day.
C. Don vi loc: Planner._filter_latest_day (ngay lon nhat, fallback plan_date, khong cot ngay).

V2 (LOI 1): A20-A23 — marker lien sau don vi ky (ca/tuan/thang/quy/nam/nua nam; shift/week/
month/quarter/year; 주/달/월/분기/년) -> find None (bang goc), doi_moc hoi lai; "ngay gan nhat" /
"latest day" / "cho ket qua co gan nhat" (#3175) / "latest PQC result" van latest_day.

V3 (LOI 3): A24 — cau co MOT ky ghi ro + "gan nhat" -> ky ghi ro thang (find, doi_moc,
reconcile_with_text), chi khi khong co ky nao khac thi "gan nhat" = latest_day; bien the
en/ko + khong dau. LOI 4: dong ket qua cuoi "DAT — 0 loi / N ca" / "HONG — n loi / m ca".
V4 (GS E266): A24 doi lai — ky ghi ro + "gan nhat" -> latest_day, cua so = ky ghi ro cat toi
hom nay (find GIU key/cua so tho cua ky); rong trong ky -> cau moi no_matching_data_in_period.
B5 (moi): e2e MES gia — 2 ngay trong ky -> ngay lon hon; chi ngoai ky -> cau rong-trong-ky;
khong marker -> ca ky nhu goc (khong loc latest).

Chay:  python tests/test_latest_day_with_data.py   (tu thu muc Backend). Khong goi Groq / MES / Redis / DB that.
"""
import os as _os_ga, sys as _sys_ga
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import io
import json
import logging
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-gan-nhat"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokGN-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://gn:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import time_expressions  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.dau_hieu_thoi_gian import co_tu_chi_ky  # noqa: E402
from app.planner.kieu_thoi_gian import doi_moc  # noqa: E402
from app.planner.planner import Planner  # noqa: E402
import _fake_selector as fs  # noqa: E402
from datetime import datetime  # noqa: E402
from app.dw import gio_vn  # noqa: E402

# Pin the product clock to 10:00 VN on 2026-10-21 (mau test_b69): today = 2026-10-21,
# cua so 90 ngay = 2026-07-23..2026-10-21; D-3 = 2026-10-18, D-40 = 2026-09-11, D-120 = 2026-06-23.
_PINNED_NOW = datetime(2026, 10, 21, 10, 0, tzinfo=gio_vn.VN)
_real_bay_gio = gio_vn.bay_gio
_real_hom_nay = gio_vn.hom_nay
gio_vn.bay_gio = lambda now=None: _PINNED_NOW if now is None else _real_bay_gio(now)
gio_vn.hom_nay = lambda now=None: _PINNED_NOW.date() if now is None else _real_hom_nay(now)

TODAY = "2026-10-21"
WINDOW = ("2026-07-23", "2026-10-21")
D3 = "2026-10-18"
D40 = "2026-09-11"
D120 = "2026-06-23"

fails = 0
total = 0


def check(name, cond, extra=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)

# ============================================================================ A. don vi
def phan_a():
    f = time_expressions.find("kết quả kiểm tra PQC nhà máy TMS gần nhất")
    check("A1 find vi gan nhat", f is not None and f.get("key") == "latest_day_with_data"
          and (f.get("from"), f.get("to")) == WINDOW, str(f))
    f = time_expressions.find("show the latest PQC inspection results at TMS")
    check("A2 find en latest", f is not None and f.get("key") == "latest_day_with_data"
          and (f.get("from"), f.get("to")) == WINDOW, str(f))
    f = time_expressions.find("TMS 공장 최근 결과")
    check("A3 find ko 최근", f is not None and f.get("key") == "latest_day_with_data"
          and (f.get("from"), f.get("to")) == WINDOW, str(f))
    # B69 hoi quy: "최근 생산량" (recent production, mo) phai hoi lai, khong phai latest_day.
    check("A3b find ko 최근 생산량 None", time_expressions.find("최근 생산량") is None)
    f = time_expressions.find("최근 결과 보여줘")
    check("A3c find ko 최근 결과 보여줘", f is not None and f.get("key") == "latest_day_with_data", str(f))
    f = time_expressions.find("kết quả kiểm tra PQC 3 ngày gần nhất")
    check("A4 find 3 ngay gan nhat giu last_n", f is not None and f.get("key") == "last_n_days", str(f))
    f = time_expressions.find("kết quả kiểm tra PQC tuần gần nhất")
    check("A5 find tuan gan nhat giu last_week", f is not None and f.get("key") == "last_week", str(f))
    f = time_expressions.find("PQC results for the last 30 days")
    check("A6 find last 30 days giu last_n", f is not None and f.get("key") == "last_n_days", str(f))
    f = time_expressions.find("최근 7일 검사 결과")
    check("A7 find 최근 7일 giu last_n", f is not None and f.get("key") == "last_n_days", str(f))
    f = time_expressions.find("gần đây nhất là lô nào")
    check("A8 find gan day nhat khong phai latest_day", f is None or f.get("key") != "latest_day_with_data", str(f))
    from datetime import date as _date
    r = doi_moc({"kieu": "latest_day_with_data", "nguyen_van": "gần nhất"}, _date(2026, 10, 21), _PINNED_NOW, "san_xuat")
    check("A9 doi_moc latest_day", isinstance(r, dict) and (str(r.get("from"))[:10], str(r.get("to"))[:10]) == WINDOW
          and r.get("do_chi_tiet") == "latest_day_with_data", str(r))
    check("A10 co_tu_chi_ky gan nhat", bool(co_tu_chi_ky("kết quả gần nhất")))
    check("A11 co_tu_chi_ky gan day nhat van False", not co_tu_chi_ky("gần đây nhất là lô nào"))
    check("A12 co_tu_chi_ky most recent", bool(co_tu_chi_ky("the most recent results")))
    check("A13 co_tu_chi_ky most recently van False", not co_tu_chi_ky("most recently checked"))
    # _cau_safe: khoa chua co (base) -> None thay vi KeyError lam dung ca file (moi check ghi SAI rieng).
    def _cau_safe(ma, locale, **kw):
        try:
            return ktl.cau(ma, locale, **kw)
        except KeyError:
            return None
    check("A14 cau ngay vi", _cau_safe("nearest_day_with_data", "vi", day=D3) == "Ngày gần nhất có dữ liệu: %s." % D3)
    check("A15 cau ngay en", _cau_safe("nearest_day_with_data", "en", day=D3) == "Nearest day with data: %s." % D3)
    check("A16 cau ngay ko", "데이터가 있는 가장 최근 날짜: %s." % D3 == _cau_safe("nearest_day_with_data", "ko", day=D3))
    check("A17 cau rong vi", _cau_safe("no_matching_data_in_90_days", "vi") == "Không có dữ liệu khớp trong 90 ngày gần nhất.")
    check("A18 cau rong en", _cau_safe("no_matching_data_in_90_days", "en") == "No matching data in the last 90 days.")
    check("A19 cau rong ko", _cau_safe("no_matching_data_in_90_days", "ko") == "최근 90일 동안 일치하는 데이터가 없습니다.")
    # V4 (GS E266): cau rong TRONG ky ghi ro, %(ky)s = ten ky theo nhan_ky san co.
    check("A24 cau rong trong ky vi", _cau_safe("no_matching_data_in_period", "vi", ky="tháng 10") == "Không có dữ liệu khớp trong tháng 10.")
    check("A24 cau rong trong ky en", _cau_safe("no_matching_data_in_period", "en", ky="October 2026") == "No matching data in October 2026.")
    check("A24 cau rong trong ky ko", _cau_safe("no_matching_data_in_period", "ko", ky="2026년 10월") == "2026년 10월 안에 일치하는 데이터가 없습니다.")
    # KHOAN-GAN-NHAT-V2 (LOI 1): marker lien sau don vi ky -> KHONG latest_day, bang goc (None).
    for _cau_dv in ("tháng gần nhất", "thang gan nhat", "năm gần nhất", "quý gần nhất",
                    "ca gần nhất", "nửa năm gần nhất", "sản lượng tháng gần nhất của TMS",
                    "sản lượng tháng mới nhất của TMS", "latest month", "latest year",
                    "latest quarter", "latest shift", "most recent month", "most recent quarter",
                    "달 최근"):
        _f_dv = time_expressions.find(_cau_dv)
        check("A20 find don vi ky None: %s" % _cau_dv, _f_dv is None, str(_f_dv))
    # Doi chung duong: don vi la NGAY van la latest_day (ke ca #3175 va en).
    for _cau_ng in ("ngày gần nhất", "ngay gan nhat", "latest day", "cho kết quả có gần nhất",
                    "latest PQC result"):
        _f_ng = time_expressions.find(_cau_ng)
        check("A21 find ngay van latest_day: %s" % _cau_ng,
              _f_ng is not None and _f_ng.get("key") == "latest_day_with_data", str(_f_ng))
    # Duong frame LLM: doi_moc tu choi khung latest khi chinh nguyen_van la don vi ky + marker.
    from app.planner.kieu_thoi_gian import HoiLai as _HoiLai
    for _nv in ("tháng gần nhất", "latest month", "ca gần nhất"):
        _r_dv = doi_moc({"kieu": "latest_day_with_data", "nguyen_van": _nv},
                        _date(2026, 10, 21), _PINNED_NOW, "san_xuat")
        check("A22 doi_moc don vi ky hoi lai: %s" % _nv, isinstance(_r_dv, _HoiLai), str(_r_dv))
    for _nv in ("gần nhất", "ngày gần nhất", "latest"):
        _r_ng = doi_moc({"kieu": "latest_day_with_data", "nguyen_van": _nv},
                        _date(2026, 10, 21), _PINNED_NOW, "san_xuat")
        check("A23 doi_moc ngay van latest_day: %s" % _nv,
              isinstance(_r_ng, dict) and _r_ng.get("do_chi_tiet") == "latest_day_with_data", str(_r_ng))
    # KHOAN-GAN-NHAT-V3 (LOI 3) + V4: find GIU nguyen — cau co MOT ky ghi ro + "gan nhat"
    # -> ky ghi ro thang, bang goc (hom nay ghim 2026-10-21: tuan truoc = 12..18/10).
    # Chi doi_moc / reconcile doi sang latest_day o V4 (xem duoi).
    for _cau_ky, _key_ky, _ky in (
            ("kết quả kiểm tra gần nhất trong tháng 10", "month", ("2026-10-01", "2026-10-31")),
            ("latest result in October 2026", "month_year", ("2026-10-01", "2026-10-31")),
            ("lỗi gần nhất tuần trước", "last_week", ("2026-10-12", "2026-10-18")),
            ("sản lượng gần nhất năm 2025", "year", ("2025-01-01", "2025-12-31")),
            ("kết quả PQC gần nhất từ 01/09 đến 30/09", "date_range", ("2026-09-01", "2026-09-30")),
            ("latest production in October 2026", "month_year", ("2026-10-01", "2026-10-31")),
            ("최근 결과 2026년 10월", "month_year", ("2026-10-01", "2026-10-31")),
            ("ket qua kiem tra gan nhat trong thang 10", "month", ("2026-10-01", "2026-10-31")),
            ("loi gan nhat tuan truoc", "last_week", ("2026-10-12", "2026-10-18"))):
        _f_ky = time_expressions.find(_cau_ky)
        check("A24 find ky ghi ro thang: %s" % _cau_ky,
              _f_ky is not None and _f_ky.get("key") == _key_ky
              and (_f_ky.get("from"), _f_ky.get("to")) == _ky, str(_f_ky))
    # Duong frame LLM (V4, GS E266): nguyen_van la ca cau co ky ghi ro + "gan nhat" ->
    # doi_moc tra latest_day, cua so = ky ghi ro CAT TOI HOM NAY (goc 774275bd cua ky do:
    # thang 10 ghim 21/10 dang do nen 01..21/10; tuan truoc / nam 2025 / thang 9 da qua giu
    # nguyen; nam 2027 hoan toan tuong lai giu nguyen nhu _cat_mo cho ky thuong).
    for _nv_ky, _key_ky, _ky in (
            ("kết quả kiểm tra gần nhất trong tháng 10", "month", ("2026-10-01", "2026-10-21")),
            ("latest result in October 2026", "month_year", ("2026-10-01", "2026-10-21")),
            ("lỗi gần nhất tuần trước", "last_week", ("2026-10-12", "2026-10-18")),
            ("sản lượng gần nhất năm 2025", "year", ("2025-01-01", "2025-12-31")),
            ("kết quả PQC gần nhất từ 01/09 đến 30/09", "date_range", ("2026-09-01", "2026-09-30")),
            ("latest production in October 2026", "month_year", ("2026-10-01", "2026-10-21")),
            ("최근 결과 2026년 10월", "month_year", ("2026-10-01", "2026-10-21")),
            ("ket qua kiem tra gan nhat trong thang 10", "month", ("2026-10-01", "2026-10-21")),
            ("loi gan nhat tuan truoc", "last_week", ("2026-10-12", "2026-10-18")),
            ("sản lượng gần nhất năm 2027", "year", ("2027-01-01", "2027-12-31"))):
        _r_ky = doi_moc({"kieu": "latest_day_with_data", "nguyen_van": _nv_ky},
                        _date(2026, 10, 21), _PINNED_NOW, "san_xuat")
        check("A24 doi_moc latest trong ky: %s" % _nv_ky,
              isinstance(_r_ky, dict) and _r_ky.get("do_chi_tiet") == "latest_day_with_data"
              and _r_ky.get("latest_within") == _key_ky
              and (str(_r_ky.get("from"))[:10], str(_r_ky.get("to"))[:10]) == _ky, str(_r_ky))
    # Duong reconcile (V4, GS E266; KHOAN-BO-DOC-GIO-HOI-SAU E458): ky trong-ky
    # cua "gan nhat" chi lay tu phieu (nguyen_van cua khung) qua doi_moc, KHONG
    # doc cau tho. Phieu trich du ky -> latest_day, cua so = ky ghi ro cat toi
    # hom nay (thang 10 -> 01..21/10). Phieu chi trich cum ngan "gan nhat" ma cau
    # co ky ghi ro -> latest thuong, cua so 90 ngay (phieu sot ky, can vong M4
    # truong pham_vi; khong cuu bang find). Khong co ky khac thi van cua so 90 ngay.
    try:
        ts._thoi_gian_luot.set({"kieu": "latest_day_with_data",
                                "nguyen_van": "kết quả kiểm tra gần nhất trong tháng 10"})
        ts._khung_luot.set(None)
        _out = ts.reconcile_with_text({"kind": "data", "tool": "san_luong", "args": {}},
                                      "kết quả kiểm tra gần nhất trong tháng 10", {})
        _a = _out.get("args") or {}
        check("A24 reconcile latest trong ky (phieu du ky)",
              (_a.get("from"), _a.get("to")) == ("2026-10-01", "2026-10-21")
              and (_out.get("time_result") or {}).get("do_chi_tiet") == "latest_day_with_data"
              and (_out.get("time_result") or {}).get("latest_within") == "month", str(_out))
        ts._thoi_gian_luot.set({"kieu": "latest_day_with_data", "nguyen_van": "gần nhất"})
        _out1 = ts.reconcile_with_text({"kind": "data", "tool": "san_luong", "args": {}},
                                       "kết quả kiểm tra gần nhất trong tháng 10", {})
        _a1 = _out1.get("args") or {}
        check("A24 reconcile phieu sot ky -> latest thuong, khong doc cau",
              (_a1.get("from"), _a1.get("to")) == WINDOW
              and (_out1.get("time_result") or {}).get("do_chi_tiet") == "latest_day_with_data"
              and (_out1.get("time_result") or {}).get("latest_within") is None, str(_out1))
        _out2 = ts.reconcile_with_text({"kind": "data", "tool": "san_luong", "args": {}},
                                       "kết quả kiểm tra gần nhất", {})
        _a2 = _out2.get("args") or {}
        check("A24 reconcile khong ky khac van latest_day",
              (_a2.get("from"), _a2.get("to")) == WINDOW
              and (_out2.get("time_result") or {}).get("do_chi_tiet") == "latest_day_with_data", str(_out2))
    finally:
        ts._thoi_gian_luot.set(None)
        ts._khung_luot.set(None)


# ============================================================================ C. loc (don vi)
def phan_c():
    if not hasattr(Planner, "_filter_latest_day"):  # base: chua co ham loc -> ca 4 check SAI, van chay tiep phan B
        for _n in ("C1 loc ve ngay lon nhat", "C2 fallback plan_date", "C3 khong cot ngay giu nguyen", "C4 rong -> ngay None"):
            check(_n, False, "khong co Planner._filter_latest_day")
        return
    rows, m = Planner._filter_latest_day({"data": [{"date": D40, "qty": 1}, {"date": D3, "qty": 2},
                                                   {"date": D3, "qty": 3}, {"date": D40, "qty": 4}], "count": 4})
    check("C1 loc ve ngay lon nhat", m.get("day") == D3 and len(rows["data"]) == 2
          and all(r["date"] == D3 for r in rows["data"]) and rows["count"] == 2, str(m))
    rows, m = Planner._filter_latest_day({"data": [{"plan_date": D40}, {"plan_date": D3}], "count": 2})
    check("C2 fallback plan_date", m.get("day") == D3 and len(rows["data"]) == 1, str(m))
    rows, m = Planner._filter_latest_day({"data": [{"qty": 1}, {"qty": 2}], "count": 2})
    check("C3 khong cot ngay giu nguyen", m.get("day") is None and m.get("no_date_column") is True
          and len(rows["data"]) == 2, str(m))
    rows, m = Planner._filter_latest_day({"data": [], "count": 0})
    check("C4 rong -> ngay None", m.get("day") is None and not m.get("no_date_column"), str(m))


# ============================================================================ B. /analyze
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


class FakeCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl=None):
        self.store[key] = value

    async def delete(self, key):
        self.store.pop(key, None)


class Groq:
    plan = None
    asked = []

    @staticmethod
    async def chat_async(payload, timeout):
        raise RuntimeError("gan-nhat: no LLM call besides the selector")


def _reply_for(question):
    Groq.asked.append(question)
    return Groq.plan if Groq.plan is not None else fs.BUSY


MES = []
ROWS = []  # ban ghi MES gia (raw /inspection/search); fake loc theo from/to nhu MES that


def _row(plan_date, qty=100, ng=2, gr="GR-1", plan_type="OTHER"):
    # plan_type PURCHASE -> IQC, khac -> PQC (wh_service._norm_inspection); 2 nhom tren cung 1 ngay
    # de dot bien "chi lay 1 ban ghi moi nhat" bi bat (chi lay 1 dong thi thieu 1 nhom).
    return {"goodReceiptPlan": {"grNo": gr, "material": {"code": "MAT1", "modelCode": "",
              "materialType": "RAW"}, "goodReceiptPlanType": plan_type, "planDate": plan_date},
            "qty": qty, "ngQty": ng, "sampleQty": 10, "qcResult": "PASS"}


async def fake_request(method, url, **kw):
    params = dict(kw.get("params") or {})
    MES.append((str(url), params, kw.get("json")))
    frm, to = (params.get("from") or "")[:10], (params.get("to") or "")[:10]
    giu = [r for r in ROWS if frm <= str((r.get("goodReceiptPlan") or {}).get("planDate") or "")[:10] <= to] \
        if frm and to else list(ROWS)
    return mes_gateway.CachedResponse(200, json.dumps({"data": {"content": giu, "totalPages": 1,
                                                                 "totalElements": len(giu)}}))


REAL_POST = httpx.AsyncClient.post


async def fake_post(self, url, *a, **kw):
    MES.append((str(url), {}, kw.get("json")))
    return httpx.Response(200, json={"data": []}, request=httpx.Request("POST", str(url)))


async def fake_intent(query):
    return {"intent": "statistic", "source": "gan-nhat"}


async def fake_none(*a, **kw):
    return None


async def fake_analysis(**kw):
    return "nhan xet gia"


def fake_route(messages, *a, **kw):
    return "TRA LOI GIA"


FC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
        "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse,
        "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
        "analysis": synthesis.generate_analysis, "request": mes_gateway.request}


def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    fs.install(_reply_for)
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    appmod.context_manager = Ctx()
    history.record_exchange = fake_none
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    mes_gateway.request = fake_request
    httpx.AsyncClient.post = fake_post
    RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete


def restore():
    RC.get, RC.set, RC.delete = REAL["get"], REAL["set"], REAL["delete"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    appmod.intent_parser.parse = REAL["parse"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    synthesis.generate_analysis = REAL["analysis"]
    mes_gateway.request = REAL["request"]
    httpx.AsyncClient.post = REAL_POST
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


client = TestClient(appmod.app, raise_server_exceptions=False)
SID = "gan-nhat-phien"
SV_3174 = {"last_time_from": "2026-06-23", "last_time_to": "2026-11-13", "factory_code": "TMS",
           "last_entity": "inspection", "last_group_by": ["qc_type"]}


def P(period, **args):
    return fs.data("kiem_tra", dict({"group_by": ["qc_type"]}, **args), period=period)


def ask(text, plan, saved=None, rows=None):
    global ROWS
    Groq.plan, Groq.asked = plan, []
    MES.clear()
    ROWS = list(rows) if rows is not None else []
    for k in [k for k in FC.store if k.startswith("toolsel:")]:
        FC.store.pop(k, None)
    Ctx.saved = dict(saved or {})
    ctx = {"locale": "vi", "session_id": SID, "factoryCode": "TMS"}
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", **ctx}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


def _ky_mes(c):
    url, params, js = c
    src = dict(params)
    if isinstance(js, dict):
        src.update(js)
    f = src.get("from") or src.get("fromDate") or src.get("startDate") or src.get("dateFrom")
    t = src.get("to") or src.get("toDate") or src.get("endDate") or src.get("dateTo")
    return (str(f)[:10] if f else None, str(t)[:10] if t else None)


def _goi_inspection():
    return [c for c in MES if "inspection" in c[0]]


def phan_b():
    install()
    try:
        rows_day = [_row(D3, qty=100, ng=2, gr="GR-D3a"), _row(D3, qty=50, ng=1, gr="GR-D3b", plan_type="PURCHASE"),
                    _row(D40, qty=80, ng=0, gr="GR-D40")]  # D-3: 2 nhom (PQC + IQC), D-40: 1 nhom PQC
        # B1a: luot #3174 — ky cu the 23/06~13/11, MES tra ca 2 ngay (fake loc theo ky goi)
        khoang = {"kieu": "khoang", "nguyen_van": "từ 23/06/2026 đến 13/11/2026",
                  "tu": {"kieu": "ngay_ten", "nguyen_van": "23/06/2026", "ngay_nguyen_van": "23/06/2026"},
                  "den": {"kieu": "ngay_ten", "nguyen_van": "13/11/2026", "ngay_nguyen_van": "13/11/2026"}}
        st, b = ask("Cho xem kết quả kiểm tra PQC nhà máy TMS trong khoảng thời gian từ 23/06/2026 ~ 13/11/2026",
                    P(khoang), saved={}, rows=rows_day)
        check("B1a luot 3174 chay", st == 200 and isinstance(b.get("planner_result"), dict), "%s %s" % (st, str(b)[:300]))
        # B1b: noi tiep #3175 — "cho ket qua co gan nhat" (khung LLM: latest_day_with_data)
        st, b = ask("Vậy thì cho kết quả có gần nhất",
                    P({"kieu": "latest_day_with_data", "nguyen_van": "gần nhất"}),
                    saved=SV_3174, rows=rows_day)
        chat = b.get("chat_text") or ""
        data = (b.get("planner_result") or {}).get("data") or []
        check("B1b luot 3175 chay", st == 200, "%s %s" % (st, str(b)[:300]))
        check("B1c chi ban ghi D-3", len(data) == 2 and all(r.get("date") == D3 for r in data)
              and {r.get("qc_type") for r in data} == {"PQC", "IQC"}, str(data))
        check("B1d khong con ban ghi D-40", all(r.get("date") != D40 for r in data), str(data))
        check("B1e cau neu ngay D-3", "Ngày gần nhất có dữ liệu: %s." % D3 in chat, chat[:500])
        check("B1f khong neu ngay D-40", D40 not in chat, chat[:500])
        gi = _goi_inspection()
        check("B1g MES 1 lan goi inspection", len(gi) == 1, str(MES))
        check("B1h cua so MES <= 90 ngay", len(gi) == 1 and _ky_mes(gi[0]) == WINDOW, str(gi))
        check("B1i khong ke thua ky cu", len(gi) == 1 and _ky_mes(gi[0]) != ("2026-06-23", "2026-11-13"), str(gi))
        # B2: doc lap vi/en/ko (cau neu ngay theo ngon ngu cua cau hoi)
        for ten, cau, nv, cau_ngay in (("vi", "kết quả kiểm tra PQC gần nhất của nhà máy TMS", "gần nhất",
                                        "Ngày gần nhất có dữ liệu: %s." % D3),
                                       ("en", "latest PQC inspection results at TMS", "latest",
                                        "Nearest day with data: %s." % D3),
                                       ("ko", "TMS 공장 최근 PQC 검사 결과", "최근",
                                        "데이터가 있는 가장 최근 날짜: %s." % D3)):
            st, b = ask(cau, P({"kieu": "latest_day_with_data", "nguyen_van": nv}), saved={}, rows=rows_day)
            chat = b.get("chat_text") or ""
            data = (b.get("planner_result") or {}).get("data") or []
            # Cau hoi co chu "PQC" -> he thong loc qc_type=PQC (dung): chi 1 dong PQC ngay D-3.
            check("B2-%s chi D-3" % ten, st == 200 and len(data) == 1 and data[0].get("date") == D3
                  and data[0].get("qc_type") == "PQC", "%s %s" % (st, str(data)))
            check("B2-%s neu ngay" % ten, cau_ngay in chat, chat[:400])
        # B3: rong 90 ngay — chi co ban ghi D-120 (ngoai cua so) -> cau co dinh, 0 so
        st, b = ask("kết quả kiểm tra PQC gần nhất của nhà máy TMS",
                    P({"kieu": "latest_day_with_data", "nguyen_van": "gần nhất"}),
                    saved={}, rows=[_row(D120, qty=70, ng=0, gr="GR-D120")])
        chat = b.get("chat_text") or ""
        data = (b.get("planner_result") or {}).get("data") or []
        check("B3a rong 90 ngay chay", st == 200, "%s %s" % (st, str(b)[:300]))
        check("B3b cau rong", chat.strip() == "Không có dữ liệu khớp trong 90 ngày gần nhất.", repr(chat))
        check("B3c 0 so (ngoai 90 cua cau)", re.findall(r"\d+", chat) == ["90"], repr(chat))
        check("B3d bang rong", data == [], str(data))
        # B4: ky N ngay giu nguyen — khong doi thanh latest_day, khong co cau neu ngay
        # GS E472 #2: N ngay qua tinh ca hom nay = (hom nay - (N-1), hom nay); chi can giu nguyen, khong doi thanh latest_day.
        for ten, cau, period, ky in (("3ngay", "kết quả kiểm tra PQC 3 ngày gần nhất",
                                      {"kieu": "gan_day", "nguyen_van": "3 ngày gần nhất",
                                       "so_nguyen_van": "3 ngày", "don_vi": "ngay"}, ("2026-10-19", "2026-10-21")),
                                     ("30days", "PQC results for the last 30 days",
                                      {"kieu": "gan_day", "nguyen_van": "last 30 days",
                                       "so_nguyen_van": "30 days", "don_vi": "ngay"}, ("2026-09-22", "2026-10-21")),
                                     ("7il", "최근 7일 검사 결과",
                                      {"kieu": "gan_day", "nguyen_van": "최근 7일",
                                       "so_nguyen_van": "7일", "don_vi": "ngay"}, ("2026-10-15", "2026-10-21"))):
            st, b = ask(cau, P(period), saved={}, rows=rows_day)
            chat = b.get("chat_text") or ""
            gi = _goi_inspection()
            check("B4-%s giu ky N ngay" % ten, st == 200 and len(gi) == 1 and _ky_mes(gi[0]) == ky,
                  "%s %s %s" % (st, str(gi), str(b)[:200]))
            check("B4-%s khong cau latest_day" % ten, "Ngày gần nhất có dữ liệu" not in chat, chat[:300])
        # B5 (V4, GS E266): latest TRONG thang 10 — MES gia 2 ngay trong ky (05/10, 18/10)
        # + 1 ngay ngoai ky (11/09, trong 90 ngay nhung ngoai thang 10).
        rows_oct = [_row("2026-10-05", qty=80, ng=0, gr="GR-O05"),
                    _row(D3, qty=100, ng=2, gr="GR-D3a"),
                    _row(D3, qty=50, ng=1, gr="GR-D3b", plan_type="PURCHASE"),
                    _row(D40, qty=70, ng=0, gr="GR-D40")]
        st, b = ask("kết quả kiểm tra gần nhất trong tháng 10 của nhà máy TMS",
                    P({"kieu": "latest_day_with_data",
                       "nguyen_van": "kết quả kiểm tra gần nhất trong tháng 10"}),
                    saved={}, rows=rows_oct)
        chat = b.get("chat_text") or ""
        data = (b.get("planner_result") or {}).get("data") or []
        gi = _goi_inspection()
        check("B5a latest trong thang 10 chay", st == 200, "%s %s" % (st, str(b)[:300]))
        check("B5b MES goi thang 10 cat toi hom nay", len(gi) == 1 and _ky_mes(gi[0]) == ("2026-10-01", "2026-10-21"),
              str(gi))
        check("B5c chi ban ghi D-3 (18/10)", len(data) == 2 and all(r.get("date") == D3 for r in data)
              and {r.get("qc_type") for r in data} == {"PQC", "IQC"}, str(data))
        check("B5d khong con 05/10 hay 11/09", all(r.get("date") not in ("2026-10-05", D40) for r in data), str(data))
        check("B5e cau neu ngay D-3", "Ngày gần nhất có dữ liệu: %s." % D3 in chat, chat[:500])
        # B5f: chi co ban ghi NGOAI ky (11/09 trong 90 ngay nhung truoc thang 10, va 02/11
        # sau thang 10) -> rong trong ky, khong lay ngay ngoai ky (ca 2 phai bi loai).
        st, b = ask("kết quả kiểm tra gần nhất trong tháng 10 của nhà máy TMS",
                    P({"kieu": "latest_day_with_data",
                       "nguyen_van": "kết quả kiểm tra gần nhất trong tháng 10"}),
                    saved={}, rows=[_row(D40, qty=70, ng=0, gr="GR-D40"),
                                   _row("2026-11-02", qty=60, ng=0, gr="GR-N02")])
        chat = b.get("chat_text") or ""
        data = (b.get("planner_result") or {}).get("data") or []
        check("B5f rong trong ky chay", st == 200, "%s %s" % (st, str(b)[:300]))
        check("B5g cau rong trong ky", chat.strip() == "Không có dữ liệu khớp trong 01/10/2026 – 21/10/2026.",
              repr(chat))
        check("B5h bang rong", data == [], str(data))
        # B5i: khong marker — "ket qua kiem tra thang 10" -> ca thang nhu goc, khong loc latest
        st, b = ask("kết quả kiểm tra tháng 10 của nhà máy TMS",
                    P({"kieu": "ky_lich", "don_vi": "thang", "vi_tri": "nay", "nguyen_van": "tháng 10"}),
                    saved={}, rows=rows_oct)
        chat = b.get("chat_text") or ""
        data = (b.get("planner_result") or {}).get("data") or []
        gi = _goi_inspection()
        check("B5i khong marker chay", st == 200, "%s %s" % (st, str(b)[:300]))
        check("B5j khong marker giu ca thang", len(gi) == 1 and _ky_mes(gi[0]) == ("2026-10-01", "2026-10-21"),
              str(gi))
        check("B5k khong marker giu ca 2 ngay trong thang",
              len(data) >= 2 and all((r.get("date") in ("2026-10-05", D3)) for r in data if r.get("date")),
              str(data))
        check("B5l khong marker khong cau latest_day", "Ngày gần nhất có dữ liệu" not in chat, chat[:500])
    finally:
        restore()


phan_a()
phan_c()
phan_b()

# LOI 4 (V3): dong ket qua theo mau run_all _SCORE_RES "DAT — 0 loi / N ca" /
# "HONG — n loi / m ca" (em-dash U+2014); dang cu "DAT 76/76" run_all khong doc duoc.
# KHOAN-GANNHAT-TANG1-V1: mot dong hai nhanh — _co_mau_ket_qua (test_run_all ca 17) chi nhan
# dong in co ca hai nhanh DAT/HONG; noi dung in ra khong doi.
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)

