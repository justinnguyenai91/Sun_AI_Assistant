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
(d) dot bien tren ban sao trong tempfile.mkdtemp(): bo kiem token, goi LLM truoc kiem token, bo loc co, lui FAC01.
Chay:  python tests/test_tra_kho_chat.py   (tu thu muc Backend). 0 Groq / MES / sun_dw / Redis / DB.
"""
import asyncio
import copy
import io
import json
import logging
import math
import os
import shutil
import sys
import tempfile
import types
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
                  'hang_dang_ve', 'hoi_sau']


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


async def fake_sinh(cau, factory):
    SU_KIEN.append("sinh")
    Gia.sinh_calls.append((cau, factory))
    if isinstance(Gia.sinh_kq, BaseException):
        raise Gia.sinh_kq
    if Gia.sinh_kq is None:
        return _sinh_mac_dinh(factory)
    return copy.deepcopy(Gia.sinh_kq)


def fake_enabled():
    SU_KIEN.append("kho")
    return Gia.enabled


REAL_IS_PROD = fr.is_production


def fake_is_prod(k):
    SU_KIEN.append("prod")
    return REAL_IS_PROD(k)


REAL_A = {"enabled": dw_reader.enabled, "svc": ss.get_supply_service, "sinh": tra_kho_llm.sinh_va_chay,
          "is_prod": fr.is_production}


def install_a(M=tks):
    dw_reader.enabled = fake_enabled
    ss.get_supply_service = lambda: FakeSvc()
    tra_kho_llm.sinh_va_chay = fake_sinh
    fr.is_production = fake_is_prod


def restore_a():
    dw_reader.enabled = REAL_A["enabled"]
    ss.get_supply_service = REAL_A["svc"]
    tra_kho_llm.sinh_va_chay = REAL_A["sinh"]
    fr.is_production = REAL_A["is_prod"]


def chay_sv(M, factory="TMS", tok=USER_TOK, raw="Tồn kho cuối tháng 8/2026 theo loại?", auth=None, filters=None,
            enabled=True, token_kq=True, sinh_kq=None, flag="1"):
    """-> (kieu, gia tri, notes). kieu: 'rows' | 'tra_loi' | 'hoi_nha_may' | 'nem:<loai>'."""
    co(flag)
    SU_KIEN.clear()
    Gia.enabled, Gia.token_kq, Gia.sinh_kq = enabled, token_kq, sinh_kq
    Gia.token_calls, Gia.sinh_calls = [], []
    f = dict(filters) if filters is not None else {"from": "2026-08-01", "to": "2026-08-31"}
    if factory is not None and filters is None:
        f["factoryCode"] = factory
    plan = {"adapter": "tra_kho", "raw_query": raw, "filters": f, "locale": "vi"}
    plan["auth"] = auth if auth is not None else ({"mes_token": tok} if tok is not None else {})
    data_notes.begin()

    async def run():
        return await M.chay(plan)
    try:
        rows = asyncio.run(run())
        return "rows", rows, data_notes.snapshot().get("notes") or []
    except ThieuNhaMay:
        return "hoi_nha_may", None, []
    except M.TraKhoTraLoi as e:
        return "tra_loi", e, []
    except Exception as e:  # noqa: BLE001
        return "nem:%s" % type(e).__name__, e, []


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
        # --- token rong / hong
        for ten, auth in (("None", {"mes_token": None}), ("rong", {"mes_token": ""}), ("cach", {"mes_token": "   "}),
                          ("Bearer rong", {"mes_token": "Bearer "}), ("so", {"mes_token": 12345}),
                          ("list", {"mes_token": [USER_TOK]}), ("ZWSP", {"mes_token": "​"}),
                          ("khong auth", {})):
            k, e, _ = chay_sv(M, auth=auth)
            check("token %s -> tu choi khong_token (%s)" % (ten, getattr(e, "ly_do", k)),
                  k == "tra_loi" and e.ly_do == "khong_token" and "MES token" in e.en, out)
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
        # --- thang kiem token
        k, _, _ = chay_sv(M, filters={"factoryCode": "TMS"})
        check("khong ky -> thang kiem dang YYYY-MM", k == "rows" and len(Gia.token_calls[0][2]) == 7, out)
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
            check("co %r: danh sach = 16 cong cu truoc (%s)" % (v, names), names == BASELINE_TOOLS)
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


class Groq:
    calls = []
    tool = "tra_kho"

    @staticmethod
    async def chat_async(payload, timeout):
        sys_msg = str(((payload.get("messages") or [{}])[0]).get("content") or "")
        Groq.calls.append(sys_msg[:40])
        if "bo dinh tuyen" in sys_msg:
            obj = {"kind": "data", "tool": Groq.tool, "args": {}}
            return {"choices": [{"message": {"content": json.dumps(obj)}}]}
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


async def fake_intent(query):
    return {"intent": "statistic", "source": "b10s2b1"}


async def fake_record(**kw):
    return None


async def fake_analysis(**kw):
    return "nhan xet gia"


def fake_route(messages, *a, **kw):
    return "TRA LOI GIA"


MES = Mes()
REAL_C = {
    "request": mes_gateway.request, "has_keys": groq_keys.has_keys, "chat_async": groq_keys.chat_async,
    "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse, "analysis": synthesis.generate_analysis,
    "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
    "sinh": tra_kho_llm.sinh_va_chay,
}


def install_c():
    mes_gateway.request = MES.request
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    synthesis.generate_analysis = fake_analysis
    appmod.context_manager = Ctx()
    history.record_exchange = fake_record
    llm_router.route_llm = fake_route
    tra_kho_llm.sinh_va_chay = fake_sinh


def restore_c():
    mes_gateway.request = REAL_C["request"]
    groq_keys.has_keys = REAL_C["has_keys"]
    groq_keys.chat_async = REAL_C["chat_async"]
    ts.ENABLED = REAL_C["ENABLED"]
    appmod.intent_parser.parse = REAL_C["parse"]
    synthesis.generate_analysis = REAL_C["analysis"]
    appmod.context_manager = REAL_C["ctx"]
    history.record_exchange = REAL_C["record"]
    llm_router.route_llm = REAL_C["route"]
    tra_kho_llm.sinh_va_chay = REAL_C["sinh"]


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
    r = client.post("/analyze", json={"input": text, "context": ctx}, headers={"Authorization": "Bearer " + API_KEY})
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
    ("dung routing thay ma goc", "tra_kho_llm.sinh_va_chay(plan.get(\"raw_query\"), code)",
     "tra_kho_llm.sinh_va_chay(plan.get(\"raw_query\"), routing)"),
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
    mutation_cases()
finally:
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

print("%d/%d ca dung" % (total - fails, total))
print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
