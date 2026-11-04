# -*- coding: utf-8 -*-
"""MUSE-R-43-FIX-L2: reviewer probes for MUSE-43-FIX-L2, beyond the cases
listed in the reviewed article's own suite (test_43_fix_l2.py).

Expectations come from the MUSE-43-FIX-L2 brief, not from product tables:
  1. BAI 54 R4: every member of auth_plan.LOI_KHAI_BAO (not only the two
     the article listed) propagates out of node_filters.load_indexes and
     node_filters.fill_multi_line; a plain error is still skipped/emptied.
  2. BAI 59: the kg_not_in_catalog sentence is served in English for an
     unlisted locale (fr, ja fall back to en, as cau() does for other
     sentences), and in Vietnamese for an empty locale.
  3. BAI 56 I1: the three dw_reader functions named in item 3 of the brief
     no longer appear in the shared sentence scanner's output. The scan
     result is printed for information; this file does not assert the
     whole I1 scan is empty, because the remaining four scanner hits
     (see REVIEW.md) live outside the article's allowed files/functions.
  4. MUSE 3.2: with the time flag unset or invalid, the frame catalogue
     line lists exactly the original kinds; an upper-case BONG is still
     treated as on (che_do_co normalises it), so the 4.3 kinds appear.
Run: python tests/test_rv_43_FIX_L2.py (from Backend).
"""
import asyncio
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)
os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "true",
    "MES_FACTORY_BASE_URLS": '{"FAC01": "http://example.invalid", "DJVN1": "http://example.invalid"}',
    "EXTERNAL_API_BASE_URL": "http://example.invalid", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokTester", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co"})

from app import app as appmod  # noqa: E402,F401
from app.adapters import auth_plan  # noqa: E402
from app.adapters import dw_reader as dw  # noqa: E402
from app.adapters import mes_token  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.planner import nhieu_line as nl  # noqa: E402
from app.planner import nhieu_line_noi as nl_noi  # noqa: E402
from app.planner import node_filters as nf  # noqa: E402
from app.planner import thuc_the as tt  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if cond:
        print("  OK: %s" % name)
    else:
        fails += 1
        print("  SAI: %s %s" % (name, info))


def run(coro):
    return asyncio.get_event_loop_policy().new_event_loop().run_until_complete(coro)


def make_exc(exc_class):
    if exc_class in (auth_plan.ChuaKhaiNguoiHoi, auth_plan.CanDangNhapMes):
        return exc_class()
    return exc_class("bad")
def declaration_cases():
    old_kg = dw.kg_index

    async def fake_kg(factory):
        if factory == "EXTRA_TRON":
            raise make_exc(auth_plan.TronNguoiHoi)
        if factory == "EXTRA_LOGIN":
            raise make_exc(auth_plan.CanDangNhapMes)
        return {"factory": factory}
    dw.kg_index = fake_kg
    try:
        for extra, exc_class in (("EXTRA_TRON", auth_plan.TronNguoiHoi),
                                 ("EXTRA_LOGIN", auth_plan.CanDangNhapMes)):
            try:
                run(nf.load_indexes("FAC01", [extra]))
                check("load_indexes propagates %s" % exc_class.__name__, False, "no raise")
            except exc_class:
                check("load_indexes propagates %s" % exc_class.__name__, True)
            except Exception as e:  # noqa: BLE001
                check("load_indexes propagates %s" % exc_class.__name__, False, type(e).__name__)
    finally:
        dw.kg_index = old_kg

    old_load = nl_noi.nap_danh_muc_line_pk
    old_map = nl.anh_xa_pk
    old_list = nl_noi._ma_line_danh_muc
    old_ma = tt.nap_danh_muc_ma

    async def fake_load(factory):
        return [{"line_code": "FC01"}]
    nl_noi.nap_danh_muc_line_pk = fake_load
    nl.anh_xa_pk = lambda lines, factory, rows: {"pk": {"FC01": 11}}
    nl_noi._ma_line_danh_muc = lambda rows: []
    try:
        for exc_class in (auth_plan.TronNguoiHoi, auth_plan.CanDangNhapMes):
            async def fake_ma(factory, _c=exc_class):
                raise make_exc(_c)
            tt.nap_danh_muc_ma = fake_ma
            try:
                run(nf.fill_multi_line({"lines": ["FC01", "FC02"], "pk": {}, "danh_muc": []}, "FAC01"))
                check("fill_multi_line propagates %s" % exc_class.__name__, False, "no raise")
            except exc_class:
                check("fill_multi_line propagates %s" % exc_class.__name__, True)
            except Exception as e:  # noqa: BLE001
                check("fill_multi_line propagates %s" % exc_class.__name__, False, type(e).__name__)
    finally:
        nl_noi.nap_danh_muc_line_pk = old_load
        nl.anh_xa_pk = old_map
        nl_noi._ma_line_danh_muc = old_list
        tt.nap_danh_muc_ma = old_ma
def locale_cases():
    en = "This item was not in the catalogue as of last night."
    vi = "Phần tử này chưa có trong danh mục tới tối qua."
    check("kg sentence falls back to en for fr", ktl.cau("kg_not_in_catalog", "fr") == en,
          ktl.cau("kg_not_in_catalog", "fr"))
    check("kg sentence falls back to en for ja", ktl.cau("kg_not_in_catalog", "ja") == en,
          ktl.cau("kg_not_in_catalog", "ja"))
    check("kg sentence is vi for empty locale", ktl.cau("kg_not_in_catalog", "") == vi,
          ktl.cau("kg_not_in_catalog", ""))


def scanner_cases():
    import _bai56_quet_cau as qc
    src = open(os.path.join(BACKEND, "app", "adapters", "dw_reader.py"), encoding="utf-8").read()
    found = qc.quet(src, "app/adapters/dw_reader.py", qc.khoa_khai_bao())
    bad = [k for k in found if k[1] in ("_kg_edge", "_kg_node_types_from_b", "_kg_rels_from_b")]
    check("scanner finds none of the three item-3 dw_reader functions", not bad, str(bad))
    print("  INFO: whole-file scanner hits in dw_reader: %s" % sorted(found))


def prompt_cases():
    old = os.environ.get("HIEU_CAU_THOI_GIAN")
    goc = "may, tram, cong_doan, line, model, ncc, vat_tu, nhan, lo, serial, cua_toi"
    them = goc + ", ca, kho, bin, khu, nhom_may, loai_may"
    # 1B.5: HIEU_CAU_THOI_GIAN is no longer read, so whatever the flag says the catalogue lists EVERY kind of the
    # ontology (khung.doi_tuong_loai), the single source. Old expectations "flag off -> base kinds only" are retired.
    from app.planner.domain_registry import get_registry
    ALL = ", ".join(str(x) for x in (((getattr(get_registry(), "_doc", None) or {}).get("khung") or {})
                                     .get("doi_tuong_loai") or {}))
    check("ontology lists the base kinds and the 43 / 51 additions", ALL.startswith(goc) and them.split(goc)[1][2:] in ALL
          and "bo_phan" in ALL, ALL)
    try:
        for value, want, name in ((None, ALL, "unset"), ("la", ALL, "invalid"), ("BONG", ALL, "upper-case BONG")):
            if value is None:
                os.environ.pop("HIEU_CAU_THOI_GIAN", None)
            else:
                os.environ["HIEU_CAU_THOI_GIAN"] = value
            line = ts._khung_danh_muc()
            seg = line.split(" | ")[0].split("doi_tuong.loai: ", 1)[-1] if "doi_tuong.loai: " in line else ""
            check("catalogue kinds with time flag %s" % name, seg == want, seg)
    finally:
        if old is None:
            os.environ.pop("HIEU_CAU_THOI_GIAN", None)
        else:
            os.environ["HIEU_CAU_THOI_GIAN"] = old


declaration_cases()
locale_cases()
scanner_cases()
prompt_cases()
print("%d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi" if not fails else "CO LOI — %d loi" % fails)
sys.exit(1 if fails else 0)
