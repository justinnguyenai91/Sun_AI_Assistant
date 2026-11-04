# -*- coding: utf-8 -*-
"""MUSE-43-FIX-L2: regression pins for the four ratchet fixes.

Expectations come from the task brief and the designs of 4.3 / BAI 54 /
BAI 56 / BAI 59 / MUSE 3.2, not from product tables:
  1. BAI 54 R4: a declaration error (auth_plan.LOI_KHAI_BAO) raised while
     loading an extra factory index or a code catalogue must propagate out
     of node_filters; a plain error is still skipped / emptied as before.
  2. BAI 59: the kg_not_in_catalog answer sentence (vi/en/ko) is served from
     the common text source (ontology khung.cau_chung); its Korean text is
     not a literal in khung_tra_loi.py any more, and the served strings are
     byte-identical to the designed sentence.
  3. BAI 56 I1: the three dw_reader B-catalogue functions hold no user
     sentence (the shared scanner counts zero candidates there), while
     still raising DwUnavailable on unreadable / empty / undeclared data.
  4. MUSE 3.2: with HIEU_CAU_THOI_GIAN off, the frame catalogue line of
     the prompt lists exactly the original object kinds; the 4.3 kinds
     appear only when the flag is on (bong/bat).
Run: python tests/test_43_fix_l2.py (from Backend).
"""
import ast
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


def declaration_cases():
    old_kg = dw.kg_index

    async def fake_kg(factory):
        if factory == "EXTRA_KB":
            raise auth_plan.ChuaKhaiNguoiHoi()
        if factory == "EXTRA_TOK":
            raise mes_token.TokenHong("bad token")
        if factory == "EXTRA_PLAIN":
            raise ValueError("plain failure")
        return {"factory": factory, "nodes": [], "edges": []}

    dw.kg_index = fake_kg
    try:
        out = run(nf.load_indexes("FAC01", ["EXTRA_PLAIN"]))
        check("load_indexes skips a plain error on an extra factory",
              set(out) == {"FAC01"}, str(out))
        for extra, exc in (("EXTRA_KB", auth_plan.ChuaKhaiNguoiHoi), ("EXTRA_TOK", mes_token.TokenHong)):
            try:
                run(nf.load_indexes("FAC01", [extra]))
                check("load_indexes propagates declaration error (%s)" % extra, False, "no raise")
            except exc:
                check("load_indexes propagates declaration error (%s)" % extra, True)
            except Exception as e:  # noqa: BLE001
                check("load_indexes propagates declaration error (%s)" % extra, False, type(e).__name__)
    finally:
        dw.kg_index = old_kg

    old_load = nl_noi.nap_danh_muc_line_pk
    old_map = nl.anh_xa_pk
    old_list = nl_noi._ma_line_danh_muc
    old_ma = tt.nap_danh_muc_ma
    state = {"exc": auth_plan.ChuaKhaiNguoiHoi()}

    async def fake_load(factory):
        return [{"line_code": "FC01"}]

    async def fake_ma(factory):
        raise state["exc"]

    nl_noi.nap_danh_muc_line_pk = fake_load
    nl.anh_xa_pk = lambda lines, factory, rows: {"pk": {"FC01": 11}}
    nl_noi._ma_line_danh_muc = lambda rows: []
    tt.nap_danh_muc_ma = fake_ma
    try:
        try:
            run(nf.fill_multi_line({"lines": ["FC01", "FC02"], "pk": {}, "danh_muc": []}, "FAC01"))
            check("fill_multi_line propagates declaration error", False, "no raise")
        except auth_plan.ChuaKhaiNguoiHoi:
            check("fill_multi_line propagates declaration error", True)
        state["exc"] = ValueError("plain failure")
        out = run(nf.fill_multi_line({"lines": ["FC01", "FC02"], "pk": {}, "danh_muc": []}, "FAC01"))
        check("fill_multi_line still empties on a plain error", out.get("danh_muc") == [], str(out))
    finally:
        nl_noi.nap_danh_muc_line_pk = old_load
        nl.anh_xa_pk = old_map
        nl_noi._ma_line_danh_muc = old_list
        tt.nap_danh_muc_ma = old_ma


def sentence_cases():
    check("kg_not_in_catalog vi is the designed sentence",
          ktl.cau("kg_not_in_catalog", "vi") == "Phần tử này chưa có trong danh mục tới tối qua.",
          ktl.cau("kg_not_in_catalog", "vi"))
    check("kg_not_in_catalog en is the designed sentence",
          ktl.cau("kg_not_in_catalog", "en") == "This item was not in the catalogue as of last night.",
          ktl.cau("kg_not_in_catalog", "en"))
    check("kg_not_in_catalog ko is the designed sentence",
          ktl.cau("kg_not_in_catalog", "ko") == "이 항목은 어젯밤 기준으로 목록에 없었습니다.",
          ktl.cau("kg_not_in_catalog", "ko"))
    src = open(os.path.join(BACKEND, "app", "ai", "khung_tra_loi.py"), encoding="utf-8").read()
    literals = [n.value for n in ast.walk(ast.parse(src))
                if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    check("korean kg sentence is not a literal in khung_tra_loi.py",
          "이 항목은 어젯밤 기준으로 목록에 없었습니다." not in literals)
    import yaml
    doc = yaml.safe_load(open(os.path.join(BACKEND, "app", "config", "ontology.yaml"), encoding="utf-8"))
    entry = ((doc.get("khung") or {}).get("cau_chung") or {}).get("kg_not_in_catalog") or {}
    check("common text source holds the kg sentence",
          entry.get("ko") == "이 항목은 어젯밤 기준으로 목록에 없었습니다."
          and entry.get("vi") == "Phần tử này chưa có trong danh mục tới tối qua.", str(entry))


def dw_cases():
    import _bai56_quet_cau as qc
    src = open(os.path.join(BACKEND, "app", "adapters", "dw_reader.py"), encoding="utf-8").read()
    found = qc.quet(src, "app/adapters/dw_reader.py", qc.khoa_khai_bao())
    bad = [k for k in found if k[1] in ("_kg_edge", "_kg_node_types_from_b", "_kg_rels_from_b")]
    check("scanner counts no sentence in the three dw_reader functions", not bad, str(bad))

    row = {"src_id": 1, "dst_id": 2, "rel": "bogus", "src_type": "line", "dst_type": "line"}
    try:
        dw._kg_edge(row, rels=("known",))
        check("kg edge with undeclared rel raises", False, "no raise")
    except dw.DwUnavailable:
        check("kg edge with undeclared rel raises", True)
    ok = dw._kg_edge({**row, "rel": "known"}, rels=("known",))
    check("kg edge with declared rel passes", ok.get("rel") == "known", str(ok))

    from app.dw import mo_hinh_mien as mhm
    old_nap_b = mhm.nap_b
    try:
        mhm.nap_b = lambda: (_ for _ in ()).throw(RuntimeError("B unreadable"))
        for fn, name in ((dw._kg_node_types_from_b, "node types"), (dw._kg_rels_from_b, "edge rels")):
            try:
                fn()
                check("B unreadable -> DwUnavailable (%s)" % name, False, "no raise")
            except dw.DwUnavailable:
                check("B unreadable -> DwUnavailable (%s)" % name, True)
        mhm.nap_b = lambda: {"kg": {"ten_loai_kg": {}, "rel": {}}, "ten_loai": {}}
        for fn, name in ((dw._kg_node_types_from_b, "node types"), (dw._kg_rels_from_b, "edge rels")):
            try:
                fn()
                check("B empty -> DwUnavailable (%s)" % name, False, "no raise")
            except dw.DwUnavailable:
                check("B empty -> DwUnavailable (%s)" % name, True)
    finally:
        mhm.nap_b = old_nap_b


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
        for value, want, name in (("tat", ALL, "off"), ("bong", ALL, "bong"), ("bat", ALL, "bat")):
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
sentence_cases()
dw_cases()
prompt_cases()
print("%s — %d loi / %d ca" % ("HONG" if fails else "DAT", fails, total))
sys.exit(1 if fails else 0)
