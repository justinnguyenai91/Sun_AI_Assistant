# -*- coding: utf-8 -*-
"""B65-7b phan noi (P1) — cau neu >= 2 line o san_luong / loi / oee -> tung line mot (0 Groq / MES / DB).

A. app._kiem_ma_go (danh muc gia): "CA01 va RA01" -> nhieu_line + group_by line; thu tu PK theo cau; ko / "so voi" /
   "vs"; ZZ99 sau "line" -> hoi (khong nap PK); CA01-RA01 -> ghep_gach; line nha may khac co / khong quyen;
   nhieu_pk -> hoi liet ke id; khong co PK -> van tach, khong doan; 1 line giu duong cu; cong cu ngoai pham vi.
B. planner._merge_ten_goi: linePks dung thu tu, ghi chu (a) cho lineCode mat, modelCode van con.
C. nhieu_line_noi.ap_vao_ket_qua: chia theo line, line 0 dong / dong khong ro line -> ghi chu vi/en/ko, dong goc
   khong copy, khong cong chung.
D. Cau dai: cat 500 ky tu, 30k khoang trang < 0,5 s.
Chay: python tests/test_b65_7b_noi.py (tu Backend)."""
import asyncio
import logging
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "true",
    "MES_FACTORY_BASE_URLS": '{"TMS": "http://127.0.0.1:1", "DJVN": "http://127.0.0.1:1"}',
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokTester", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co"})

from app import app as appmod  # noqa: E402
from app.adapters import data_notes  # noqa: E402
from app.planner import nhieu_line_noi as nn  # noqa: E402
from app.planner import thuc_the as tt  # noqa: E402
from app.planner.planner import Planner  # noqa: E402
from app.planner.semantic_resolver import SemanticResolver  # noqa: E402

fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, info)


CM_TMS = tt.tao_chi_muc_ma([("line", x) for x in ("CA01", "RA01", "BA01", "BA02")] + [("model", "M-001"), ("model", "M-002")])
CM_DJ = tt.tao_chi_muc_ma([("line", "FC01")])
PK_TMS = [{"line_code": "CA01", "line_id": 101, "line_state": "RUNNING"},
          {"line_code": "RA01", "line_id": 202, "line_state": "RUNNING"},
          {"line_code": "BA01", "line_id": 303, "line_state": "RUNNING"},
          {"line_code": "BA02", "line_id": 7, "line_state": "RUNNING"},
          {"line_code": "BA02", "line_id": 8, "line_state": "RUNNING"}]


class Kho:
    ma = {"FAC01": CM_TMS, "DJVN1": CM_DJ}
    pk = {"FAC01": PK_TMS}
    quyen = []
    goi_pk = []

    @staticmethod
    async def nap_ma(fac):
        return Kho.ma.get(tt.api_code(fac), tt.tao_chi_muc_ma([]))

    @staticmethod
    async def nap_may(fac):
        return []

    @staticmethod
    async def nap_pk(fac):
        Kho.goi_pk.append(tt.api_code(fac))
        return Kho.pk.get(tt.api_code(fac), [])

    @staticmethod
    async def co_quyen(fac_api, tool_plan):
        return list(Kho.quyen)


def tp(tool="san_luong", gb=None):
    a = {"from": "2026-10-01", "to": "2026-10-31"}
    if gb is not None:
        a["group_by"] = gb
    return {"kind": "data", "entity": "production", "tool": tool, "args": a}


def km(text, tool="san_luong", gb=None, fac="TMS", locale="vi"):
    Kho.goi_pk = []
    plan = tp(tool, gb)
    r = asyncio.run(appmod._kiem_ma_go(text, fac, plan, None, locale))
    return r, plan


def phan_a():
    r, plan = km("sản lượng CA01 và RA01 tháng 10")
    check("A1 nhieu_line + pk theo cau", r.get("nhieu_line") == {"lines": ["CA01", "RA01"],
          "pk": {"CA01": "FAC01-101", "RA01": "FAC01-202"},
                                                    "danh_muc": ["BA01", "BA02", "CA01", "RA01"]} and not r.get("hoi"), str(r))
    check("A1 group_by line", plan["args"].get("group_by") == ["line"], str(plan))
    r, plan = km("sản lượng RA01 và CA01", gb=["model", "line"])
    check("A1b thu tu cau RA01, CA01", r["nhieu_line"]["lines"] == ["RA01", "CA01"], str(r))
    check("A1b group_by line dung dau, toi da 2", plan["args"]["group_by"] == ["line", "model"], str(plan))
    for q in ("sản lượng CA01과 RA01", "sản lượng CA01 so với RA01", "sản lượng CA01 vs RA01", "lỗi CA01 hoặc RA01"):
        r, _ = km(q)
        check("A2 %s" % q, (r.get("nhieu_line") or {}).get("lines") == ["CA01", "RA01"], str(r))
    for tool in ("loi", "oee"):
        r, plan = km("CA01 và RA01 tháng 10", tool=tool)
        check("A2b tool %s" % tool, bool(r.get("nhieu_line")) and plan["args"]["group_by"] == ["line"], str(r))
    # (3) ZZ99 sau "line" -> hoi, khong nap PK (khong buoc nao toi MES)
    r, plan = km("sản lượng line ZZ99 và CA01")
    check("A3 hoi", r.get("hoi") and r["hoi"][0] == "nhieu_line_hoi_lai" and "ZZ99" in r["hoi"][1]
          and "nhieu_line" not in r, str(r))
    check("A3 khong nap PK, group_by khong doi", Kho.goi_pk == [] and "group_by" not in plan["args"])
    r, _ = km("line ZZ99 and CA01", locale="en")
    check("A3 en", r.get("hoi") and "ZZ99" in r["hoi"][1] and "could not find" in r["hoi"][1], str(r))
    # (4) CA01-RA01
    r, _ = km("sản lượng CA01-RA01")
    check("A4 ghep_gach hoi", r.get("hoi") and r["hoi"][0] == "nhieu_line_hoi_lai" and "CA01-RA01" in r["hoi"][1]
          and Kho.goi_pk == [], str(r))
    # (5) line nha may khac
    Kho.quyen = []
    r, _ = km("sản lượng line CA01 và line FC01")
    check("A5 khong quyen -> hoi, khong neu DJVN", r.get("hoi") and "DJVN" not in r["hoi"][1]
          and "nhieu_line" not in r and Kho.goi_pk == [], str(r))
    Kho.quyen = ["DJVN1"]
    r, _ = km("sản lượng line CA01 và line FC01")
    check("A5 co quyen -> hoi nha may khac (duong cu), khong chay", r.get("hoi") and "nhieu_line" not in r, str(r))
    Kho.quyen = []
    # (6) nhieu_pk -> hoi liet ke id, khong chon id nho nhat
    r, _ = km("sản lượng BA02 và CA01")
    check("A6 nhieu_pk hoi", r.get("hoi") and "7" in r["hoi"][1] and "8" in r["hoi"][1] and "BA02" in r["hoi"][1]
          and "nhieu_line" not in r, str(r))
    # khong co PK (kho khong tra) -> van tach, pk rong, khong doan
    Kho.pk = {}
    r, plan = km("sản lượng CA01 và RA01")
    check("A6 khong_co_pk -> van tach", (r.get("nhieu_line") or {}).get("lines") == ["CA01", "RA01"] and r["nhieu_line"]["pk"] == {}
          and plan["args"]["group_by"] == ["line"], str(r))
    Kho.pk = {"FAC01": PK_TMS}
    # (9) 1 line giu duong cu
    r, plan = km("sản lượng CA01 tháng 10")
    check("A9 1 line: khong nhieu_line, khong hoi, group_by khong doi",
          "nhieu_line" not in r and not r.get("hoi") and "group_by" not in plan["args"] and Kho.goi_pk == [], str(r))
    check("A9 1 line van ma_go", r.get("ma_go") == {"CA01": "lineCode"}, str(r))
    # (11) cong cu ngoai pham vi giu ghi chu (a)
    # NEN-N3v2 (chu SP 27/10): nhieu_line theo group_by cua tool (co 'line'), khong con allowlist 3 tool
    # -> dung_may (group_by co line) gio chay nhieu_line; lich_san_xuat (khong co line) van duong cu.
    for tool in ("lich_san_xuat",):
        r, plan = km("CA01 và RA01 tháng 10", tool=tool)
        check("A11 tool %s giu duong cu" % tool, "nhieu_line" not in r and not r.get("hoi")
              and "group_by" not in plan["args"] and Kho.goi_pk == [], str(r))
    r, plan = km("CA01 và RA01 tháng 10", tool="dung_may")
    check("A11 tool dung_may (NEN-N3v2) chay nhieu_line, 2 line, group_by co line",
          (r.get("nhieu_line") or {}).get("lines") == ["CA01", "RA01"] and "line" in plan["args"].get("group_by", []), str(r))
    r = asyncio.run(appmod._kiem_ma_go("sản lượng CA01 và RA01", "TMS", None, None, "vi"))
    check("A11 khong co tool_plan -> duong cu", "nhieu_line" not in r and bool(r.get("ma_go")))


def plan_merge(nhieu, bo, params, text="CA01 va RA01"):
    data_notes.begin()
    plan = {"params": dict(params)}
    req = {"_ten_goi_bo": bo, "context": {"factoryCode": "FAC01"}, "user_input": text, "original_input": text,
           "_ma_go": {"CA01": "lineCode", "RA01": "lineCode"}}
    if nhieu:
        req["_nhieu_line"] = nhieu
    Planner._merge_ten_goi(plan, req)
    return plan["params"], " | ".join(str(n) for n in data_notes.snapshot()["notes"])


def phan_b():
    n = {"lines": ["CA01", "RA01"], "pk": {"CA01": "FAC01-101", "RA01": "FAC01-202"}}
    p, notes = plan_merge(n, {"lineCode": ["CA01", "RA01"]}, {"lineCode": "CA01", "factoryCode": "FAC01"})
    check("B1 linePks theo thu tu cau", p.get("linePks") == "FAC01-101,FAC01-202" and "lineCode" not in p, str(p))
    check("B1 lineCodes", p.get("lineCodes") == ["CA01", "RA01"], str(p))
    check("B1 khong ghi chu 'chua tach' cho line", notes == "", notes)
    n2 = {"lines": ["RA01", "CA01"], "pk": {"CA01": "FAC01-101", "RA01": "FAC01-202"}}
    p, _ = plan_merge(n2, {"lineCode": ["RA01", "CA01"]}, {"lineCode": "RA01", "factoryCode": "FAC01"})
    check("B2 dao thu tu -> linePks dao", p.get("linePks") == "FAC01-202,FAC01-101", str(p))
    n3 = {"lines": ["CA01", "RA01"], "pk": {"CA01": "FAC01-101"}}
    p, _ = plan_merge(n3, {"lineCode": ["CA01", "RA01"]}, {"lineCode": "CA01", "linePks": "FAC01-9"})
    check("B3 thieu PK -> khong linePks (khong doan, khong giu PK cu)", "linePks" not in p and p["lineCodes"] == ["CA01", "RA01"], str(p))
    # (8) modelCode van ghi chu, lineCode bien mat
    bo = {"lineCode": ["CA01", "RA01"], "modelCode": ["M-001", "M-002"]}
    p, notes = plan_merge(n, bo, {"lineCode": "CA01", "modelCode": "M-001", "factoryCode": "FAC01"}, "CA01 va RA01 M-001 va M-002")
    check("B8 modelCode van ghi chu", "M-001" in notes and "model" in notes.lower(), notes)
    check("B8 lineCode khong con trong ghi chu 'chua tach theo'", "chưa tách theo CA01" not in notes
          and "chưa tách theo CA01, RA01" not in notes, notes)
    # doi chung: khong _nhieu_line -> ghi chu (a) cu van co
    p, notes = plan_merge(None, {"lineCode": ["CA01", "RA01"]}, {"lineCode": "CA01", "factoryCode": "FAC01"})
    check("B8 doi chung: khong nhieu_line -> ghi chu (a) cu", "CA01, RA01" in notes and "lineCode" not in p, notes)


R_CA = {"lineCode": "CA01", "qty": 5}
R_CA2 = {"lineCode": "CA01", "qty": 7}
R_RA = {"lineCode": "RA01", "qty": 11}
R_BA = {"lineCode": "BA01", "qty": 1}
R_KHONG = {"qty": 99}


def notes_text():
    return " | ".join(str(n) for n in data_notes.snapshot()["notes"])


def phan_c():
    nh = {"lines": ["RA01", "CA01"], "pk": {}}
    data_notes.begin()
    rows = [R_CA, R_RA, R_CA2, R_BA]
    out = nn.ap_vao_ket_qua(rows, nh)
    check("C1 thu tu theo cau, dong goc", out == [R_RA, R_CA, R_CA2] and out[0] is R_RA and out[1] is R_CA
          and out[2] is R_CA2, str(out))
    check("C1 khong dong nao doi / khong dong tong", R_CA == {"lineCode": "CA01", "qty": 5} and len(out) == 3
          and all("tong" not in r and "total" not in r for r in out))
    check("C1 line du (BA01) bi bo, khong ghi chu", notes_text() == "", notes_text())
    # (7) line 0 dong
    data_notes.begin()
    out = nn.ap_vao_ket_qua([R_CA, R_CA2], {"lines": ["CA01", "RA01"], "pk": {}})
    snap = notes_text()
    check("C2 0 dong -> ghi chu vi", out == [R_CA, R_CA2] and "RA01" in snap and "không có dòng dữ liệu" in snap, snap)
    check("C2 ghi chu en", "no rows in the result" in snap, snap)
    ko = " ".join(data_notes.warnings(False, False, lang="ko"))
    check("C2 ghi chu ko", "RA01" in ko and "라인" in ko, ko)
    # khong_ma > 0
    data_notes.begin()
    out = nn.ap_vao_ket_qua([R_CA, R_RA, R_KHONG, dict(R_KHONG)], {"lines": ["CA01", "RA01"], "pk": {}})
    snap = notes_text()
    check("C3 dong khong ro line -> ghi chu, khong vao so", out == [R_CA, R_RA] and "2 dòng" in snap and "không ghi rõ line" in snap, snap)
    # dong chi co id (lineId) -> theo PK
    data_notes.begin()
    r_id = {"lineId": 202, "qty": 3}
    out = nn.ap_vao_ket_qua([R_CA, r_id], {"lines": ["CA01", "RA01"], "pk": {"CA01": "FAC01-101", "RA01": "FAC01-202"}})
    check("C4 dong theo lineId", out == [R_CA, r_id] and notes_text() == "", notes_text())
    # khong phai danh sach / khong nhieu_line -> nguyen
    check("C5 nguyen khi khong nhieu_line", nn.ap_vao_ket_qua(rows, None) is rows and nn.ap_vao_ket_qua(rows, {"lines": ["CA01"]}) is rows)
    check("C5 khong phai list", nn.ap_vao_ket_qua({"a": 1}, nh) == {"a": 1})


def phan_d():
    t0 = time.perf_counter()
    r = asyncio.run(nn.chuan_bi(" " * 30000 + "CA01 và RA01", "FAC01", CM_TMS, None, True))
    d = time.perf_counter() - t0
    check("D1 30k khoang trang + 2 line < 0,5 s", d < 0.5, str(d))
    check("D1 ma sau ky tu 500 khong loc", r == {}, str(r))
    t0 = time.perf_counter()
    r, plan = km(" " * 30000 + "CA01 và RA01")
    check("D1b qua _kiem_ma_go < 0,5 s, khong tach", time.perf_counter() - t0 < 0.5 and "nhieu_line" not in r, str(r))
    r = asyncio.run(nn.chuan_bi("CA01 và " + " " * 600 + "RA01", "FAC01", CM_TMS, None, True))
    check("D2 RA01 sau 500 ky tu -> chi 1 line -> duong cu", r == {}, str(r))
    r = asyncio.run(nn.chuan_bi("CA01 và " + " " * 100 + "RA01", "FAC01", CM_TMS, None, True))
    Kho.goi_pk = []
    check("D3 trong 500 ky tu van tach", r.get("lines") == ["CA01", "RA01"], str(r))
    # phan sau ky tu 500 khong duoc quet (nhanh quet gach cua tim_cac_line khong tu cat)
    r = asyncio.run(nn.chuan_bi("CA01 và RA01" + " " * 600 + "CA01-RA01", "FAC01", CM_TMS, None, True))
    check("D5 ghep gach sau ky tu 500 khong hoi", r.get("lines") == ["CA01", "RA01"] and not r.get("hoi"), str(r))
    r = asyncio.run(nn.chuan_bi("", "FAC01", CM_TMS, None, True))
    check("D4 rong", r == {})


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    goc = (tt.nap_danh_muc_ma, tt.nap_danh_muc_may, nn.nap_danh_muc_line_pk, appmod._nha_may_co_quyen,
           os.environ.get("DW_READ_ENABLED"))
    tt.nap_danh_muc_ma, tt.nap_danh_muc_may = Kho.nap_ma, Kho.nap_may
    nn.nap_danh_muc_line_pk = Kho.nap_pk
    appmod._nha_may_co_quyen = Kho.co_quyen
    os.environ["DW_READ_ENABLED"] = "true"
    try:
        phan_a()
        phan_b()
        phan_c()
        phan_d()
    finally:
        tt.nap_danh_muc_ma, tt.nap_danh_muc_may, nn.nap_danh_muc_line_pk, appmod._nha_may_co_quyen = goc[:4]
        if goc[4] is None:
            os.environ.pop("DW_READ_ENABLED", None)
        else:
            os.environ["DW_READ_ENABLED"] = goc[4]
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
