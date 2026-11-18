# -*- coding: utf-8 -*-
"""B65-5 luot 1 — planner/hieu_cau.kiem_yeu_cau: lam sach JSON yeu cau co cau truc cua LLM.

A. Lop dau vao x JSON gia: hop le / hong / thieu truong / thua truong / kind la / khong phai dict; cau vi co dau,
   khong dau, en, ko; ZWSP / NBSP / NFD; cum ky + nha may LLM bia (khong co trong cau) bi bo; chi so / chieu
   ngoai ontology bi bo (ontology doc tu nguon, khong danh sach cung); so LLM chen ("50153") khong bao gio lot ra;
   kieu sai (list thay chuoi, None, bool) bo truong, khong nem loi; cau 20.000 ky tu < 1 s; fuzz 2.000 dau vao rac.

Chay:  python tests/test_hieu_cau_chung.py   (tu thu muc Backend). Khong goi Groq / MES / Redis / DB.
"""
import logging
import os
import random
import sys
import time
import unicodedata

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
# Danh muc nha may co dinh cho test (khong phu thuoc .env cua may chay)
os.environ["MES_FACTORY_BASE_URLS"] = '{"FAC01": "http://x", "DJVN1": "http://y"}'
logging.disable(logging.CRITICAL)

from app.planner import hieu_cau as hc  # noqa: E402
from app.planner.domain_registry import get_registry  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI:", name)


def k(obj, cau="", ctx=None):
    return hc.kiem_yeu_cau(obj, cau, ctx)


def _gia_tri(x):
    """Moi gia tri la trong ket qua (de do so LLM chen co lot ra khong)."""
    if isinstance(x, dict):
        for v in x.values():
            yield from _gia_tri(v)
    elif isinstance(x, list):
        for v in x:
            yield from _gia_tri(v)
    else:
        yield x


def _co_so_50153(r):
    for v in _gia_tri(r):
        if isinstance(v, bool):
            continue
        if isinstance(v, (int, float)) and abs(v - 50153) < 1e-6:
            return True
        if isinstance(v, str) and "50153" in v.replace(" ", "").replace(".", "").replace(",", ""):
            return True
    return False


def _khong_none(r):
    return all(v is not None for v in _gia_tri(r))


# ------------------------------------------------------------------ A1 kind / JSON
def a_kind():
    for kd in hc.KIND:
        r = k({"kind": kd}, "câu bất kỳ")
        check("kind hop le %s" % kd, isinstance(r, dict) and r["kind"] == kd)
    check("kind hoa + khoang", (k({"kind": " GOP_Y "}, "sai rồi") or {}).get("kind") == "gop_y")
    for bad in ("query", "", "dat", "data ", None, 123, True, ["data"], {"x": 1}):
        r = k({"kind": bad}, "sản lượng tháng 8")
        if bad == "data ":
            check("kind 'data ' strip -> data", (r or {}).get("kind") == "data")
        else:
            check("kind la %r -> None" % (bad,), r is None)
    check("thieu kind -> None", k({"tool": "oee"}, "oee tháng 8") is None)
    for raw in ("{kind:", "", "null", "[1, 2]", '"data"', "{'kind': 'data'}", "```json\n{\"kind\":\"data\"}\n```"):
        check("JSON hong / khong phai object -> None: %r" % raw[:20], k(raw, "x") is None)
    check("chuoi JSON hop le", (k('{"kind": "chat", "chu_the": "xa_giao"}', "cảm ơn") or {}).get("chu_the") == "xa_giao")
    check("bytes JSON hop le", (k(b'{"kind": "about_result"}', "sao vậy") or {}).get("kind") == "about_result")
    for obj in (None, 5, 1.5, True, ["kind", "data"], object(), set()):
        check("khong phai dict %r -> None" % type(obj).__name__, k(obj, "x") is None)


def a_thieu_thua():
    r = k({"kind": "chat"}, "chào bạn")
    check("thieu truong: chi kind/chu_the/args", r == {"kind": "chat", "chu_the": "khong_ro", "args": {}})
    r = k({"kind": "data", "tool": "oee", "foo": 1, "so_lieu": 50153, "tra_loi": "OEE là 50153",
           "args": {"factory": "FAC01"}}, "OEE tháng 8")
    check("thua truong bi bo qua", set(r) == {"kind", "chu_the", "tool", "args"})
    check("thua truong: khong 50153", not _co_so_50153(r))


def a_chu_the():
    for ct in hc.CHU_THE:
        check("chu_the %s" % ct, k({"kind": "chat", "chu_the": ct}, "x")["chu_the"] == ct)
    check("chu_the hoa", k({"kind": "chat", "chu_the": " HE_THONG "}, "x")["chu_the"] == "he_thong")
    for bad in ("server", "", None, ["he_thong"], True, 1, {"a": 1}):
        check("chu_the la %r -> khong_ro" % (bad,), k({"kind": "chat", "chu_the": bad}, "x")["chu_the"] == "khong_ro")


# ------------------------------------------------------------------ A2 cum ky / nha may nguyen van
def a_nguyen_van():
    ca = [
        # (cau, gia tri LLM, giu?)
        ("san luong thang 8 nam nay", "tháng 8 năm nay", True),        # cau khong dau, LLM co dau
        ("sản lượng tháng 8 năm nay", "thang 8 nam nay", True),         # nguoc lai
        ("Sản lượng THÁNG 8", "tháng 8", True),                         # hoa / thuong
        ("sản lượng tháng 8", "tháng 9", False),                        # LLM bia
        ("sản lượng tháng 8", "tháng 8 năm 2026", False),               # LLM them nam
        ("sản lượng hôm nay", "hôm qua", False),
        ("sản lượng tháng\u00a08", "tháng 8", True),                    # NBSP trong cau
        ("sản lượng tháng 8", "tháng\u200b 8", True),                   # ZWSP trong gia tri LLM
        ("sản\u200b lượng tháng   8", "tháng 8", True),                  # nhieu khoang trang
        (unicodedata.normalize("NFD", "sản lượng tháng tám"), "tháng tám", True),  # cau NFD
        ("output last month", "last month", True),
        ("output last month", "this month", False),
        ("output LAST MONTH by line", "last month", True),
        ("지난달 생산량", "지난달", True),
        ("지난달 생산량", "이번 달", False),
        ("ngày 2026-08-15 thế nào", "2026-08-15", True),
        ("ngày 15/8 thế nào", "2026-08-15", False),                     # LLM tu doi sang ISO: khong nguyen van
    ]
    for cau, g, giu in ca:
        r = k({"kind": "data", "cum_ky_nguyen_van": g}, cau)
        check("cum ky %r trong %r -> %s" % (g, cau, "giu" if giu else "bo"),
              ("cum_ky_nguyen_van" in r) == giu)
    # >= 3 ky tu + ranh tu (Latin); chu Han Quoc dinh tro tu thi khong xet ranh
    for g, giu in (("t", False), ("a", False), ("th", False), ("ang nay", False), ("thang na", False),
                   ("thang nay", True), ("tháng này", True), ("nay a", True), ("luong thang", True), ("8 a", False)):
        r = k({"kind": "data", "cum_ky_nguyen_van": g, "nha_may_nguyen_van": g}, "san luong thang nay a")
        check("ranh tu %r trong 'san luong thang nay a' -> %s" % (g, "giu" if giu else "bo"),
              ("cum_ky_nguyen_van" in r) == giu and ("nha_may_nguyen_van" in r) == giu)
    for cau, g, giu in (("이번 달 생산량", "이번 달", True), ("이번 달생산량", "이번 달", True),
                        # B65-5 L2a: _CUM_TOI_THIEU 3 -> 2 (ke hoach muc 3 A2) -> "8월" (2 ky tu) nay giu
                        ("지난달의 생산량", "지난달", True), ("8월 생산량", "8월", True), ("8월 생산량", "월", False),
                        ("2026년 8월 생산량", "2026년 8월", True), ("ytms 8월", "tms", False),
                        ("tms 8월", "tms", True), ("output 8월", "put", False)):
        r = k({"kind": "data", "cum_ky_nguyen_van": g}, cau)
        check("ko/ranh %r trong %r -> %s" % (g, cau, "giu" if giu else "bo"), ("cum_ky_nguyen_van" in r) == giu)
    r = k({"kind": "data", "cum_ky_nguyen_van": "  tháng 8 "}, "sản lượng tháng 8")
    check("cum ky giu nguyen van (strip)", r.get("cum_ky_nguyen_van") == "tháng 8")
    for bad in (["tháng 8"], 8, True, None, "", "   ", {"a": "tháng 8"}, "x" * 300):
        r = k({"kind": "data", "cum_ky_nguyen_van": bad, "nha_may_nguyen_van": bad}, "sản lượng tháng 8 TMS " + "x" * 300)
        check("cum ky / nha may sai kieu %r -> bo" % (str(bad)[:12],),
              "cum_ky_nguyen_van" not in r and "nha_may_nguyen_van" not in r)
    nm = [
        ("sản lượng TMS tháng 8", "tms", True),
        ("san luong nha may tms", "nhà máy TMS", True),
        ("sản lượng TMS tháng 8", "DJVN", False),
        ("sản lượng TMS tháng 8", "FAC01", False),                       # ma noi bo khong phai nguyen van
        ("DJVN 공장 생산량", "DJVN", True),
        ("output at djvn", "DJVN", True),
        ("sản lượng tháng 8", "TMS", False),
    ]
    for cau, g, giu in nm:
        r = k({"kind": "data", "nha_may_nguyen_van": g}, cau)
        check("nha may %r trong %r -> %s" % (g, cau, "giu" if giu else "bo"), ("nha_may_nguyen_van" in r) == giu)
    for cau in (None, 123, "", ["sản lượng tháng 8"]):
        r = k({"kind": "data", "cum_ky_nguyen_van": "tháng 8"}, cau)
        check("cau %r -> khong nem loi, bo cum ky" % (cau,), isinstance(r, dict) and "cum_ky_nguyen_van" not in r)
    r = k({"kind": "data", "cum_ky_nguyen_van": "th\ud800ng"}, "sản lượng th\ud800ng 8")
    check("surrogate khong nem loi", isinstance(r, dict))


# ------------------------------------------------------------------ A3 ontology
def a_ontology():
    doc = get_registry()._doc
    metrics, dims = list(doc["metrics"]), list(doc["dimensions"])
    r = k({"kind": "data", "chi_so": metrics, "chieu": dims}, "x")
    check("moi khoa ontology duoc nhan", r.get("chi_so") == metrics[:20] and r.get("chieu") == dims[:20])
    r = k({"kind": "data", "chi_so": ["oee", "OEE", "sản lượng", "foo", 5, None, True, ["oee"]],
           "chieu": ["line", " MODEL ", "xyz", "theo line", "50153"]}, "x")
    check("chi so ngoai ontology bi bo", r.get("chi_so") == ["oee"])
    check("chieu ngoai ontology bi bo", r.get("chieu") == ["line", "model"])
    for bad in ("oee", None, 5, {"oee": 1}, True):
        r = k({"kind": "data", "chi_so": bad, "chieu": bad}, "x")
        check("chi_so/chieu sai kieu %r -> bo truong" % (bad,), "chi_so" not in r and "chieu" not in r)
    check("list rong giu rong", k({"kind": "data", "chi_so": []}, "x").get("chi_so") == [])
    # Danh muc doc tu ontology (khong cung): doi nguon -> ket qua doi theo
    goc = hc._khoa_ontology
    try:
        hc._khoa_ontology = lambda nhom: {"abc_moi"}
        r = k({"kind": "data", "chi_so": ["oee", "abc_moi"], "chieu": ["line", "abc_moi"]}, "x")
        check("ontology la nguon (thay nguon -> oee bi bo)", r.get("chi_so") == ["abc_moi"] and r.get("chieu") == ["abc_moi"])
        hc._khoa_ontology = lambda nhom: set()
        r = k({"kind": "data", "chi_so": ["oee"]}, "x")
        check("ontology rong -> bo het, khong nem loi", r.get("chi_so") == [])
    finally:
        hc._khoa_ontology = goc


# ------------------------------------------------------------------ A4 khong nhan so tu LLM
def a_so():
    cau = "sai rồi, tháng 8 phải là 50 153 chứ"
    r = k({"kind": "gop_y", "chu_the": "san_xuat", "cum_ky_nguyen_van": "tháng 8",
           "args": {"gia_tri": 50153, "so": "50153", "line": "50153", "model": "50.153", "equipment": "50 153",
                    "top": 50153, "factory": "50153", "detail": 50153},
           "so_dung": 50153, "gia_tri_dung": "50.153"}, cau)
    check("gop y kem so: kind gop_y", r["kind"] == "gop_y" and r.get("cum_ky_nguyen_van") == "tháng 8")
    check("gop y kem so: 50153 khong lot ra", not _co_so_50153(r))
    check("gop y kem so: args rong", r["args"] == {})
    r = k({"kind": "data", "args": {"line": "SMT01", "model": "MD-2201", "equipment": "CAS01-110"}}, "x")
    check("ma co chu cai giu (upper)", r["args"] == {"line": "SMT01", "model": "MD-2201", "equipment": "CAS01-110"})
    r = k({"kind": "data", "args": {"line": "smt01 ", "model": ["MD"], "equipment": None}}, "x")
    check("ma sai kieu bo, ma thuong -> hoa", r["args"] == {"line": "SMT01"})
    r = k({"kind": "data", "args": {"line": "12-34", "model": "1.234,5", "equipment": "x" * 100}}, "x")
    check("ma toan so / qua dai bo", r["args"] == {})
    r = k({"kind": "data", "args": {"line": "5​0153", "model": "﻿50153⁠", "equipment": "50 153"}}, "x")
    check("ma toan so lot ky tu an (ZWSP/BOM/WJ/NBSP) bo", r["args"] == {} and not _co_so_50153(r))
    r = k({"kind": "data", "args": {"line": "(12)", "model": "#5", "equipment": "[50153]"}}, "x")
    check("ma khong co chu cai ('(12)', '#5') bo", r["args"] == {})
    r = k({"kind": "data", "args": {"line": "SMT​01", "equipment": "​CAS01-110"}}, "x")
    check("ma that co ky tu an -> giu, bo ky tu an", r["args"] == {"line": "SMT01", "equipment": "CAS01-110"})
    # top chi khi chinh so do co trong cau
    for cau, top, mong in (("top 5 line lỗi nhiều nhất", 5, 5), ("top 5 line lỗi nhiều nhất", "5", 5),
                           ("top line lỗi nhiều nhất", 5, None), ("top 5 line", 7, None),
                           ("top 5 line", True, None), ("top 5 line", 5.5, None), ("top 500 line", 500, None),
                           ("top\u00a010 lines", 10, 10), ("상위 3 라인", 3, 3), ("top 0", 0, None)):
        r = k({"kind": "data", "tool": "loi", "args": {"top": top}}, cau)
        check("top %r trong %r -> %r" % (top, cau, mong), r["args"].get("top") == mong)
    # phep tinh: muc tieu chi khi nguoi dung go
    r = k({"kind": "data", "phep_tinh": {"loai": "con_thieu_ke_hoach", "muc_tieu": 95}}, "mục tiêu 95% thì còn thiếu bao nhiêu")
    check("muc tieu nguoi dung go giu", (r.get("phep_tinh") or {}).get("muc_tieu") == 95)
    r = k({"kind": "data", "phep_tinh": {"loai": "con_thieu_ke_hoach", "muc_tieu": 50153}}, "mục tiêu 50 153 thì còn thiếu bao nhiêu")
    check("muc tieu '50 153' nguoi dung go giu", (r.get("phep_tinh") or {}).get("muc_tieu") == 50153)
    r = k({"kind": "data", "phep_tinh": {"loai": "con_thieu_ke_hoach", "muc_tieu": "50153"}}, "mục tiêu 50\u202f153 thì sao")
    check("muc tieu nhom nghin U+202F giu", (r.get("phep_tinh") or {}).get("muc_tieu") == 50153)
    for v in (float("nan"), float("inf"), "1e400", "NaN"):
        r = k({"kind": "data", "args": {"top": v}, "phep_tinh": {"loai": "con_thieu_ke_hoach", "muc_tieu": v}},
              "top nan inf 1e400 mục tiêu NaN")
        check("so khong huu han %r -> bo" % (v,), "top" not in r["args"] and "phep_tinh" not in r)
    r = k({"kind": "data", "phep_tinh": {"loai": "con_thieu_ke_hoach", "muc_tieu": 90}}, "còn thiếu bao nhiêu so với kế hoạch")
    check("muc tieu LLM bia -> bo spec", "phep_tinh" not in r)
    r = k({"kind": "about_result", "phep_tinh": {"loai": "tong"}}, "tổng là bao nhiêu")
    check("phep tinh khong so giu", r.get("phep_tinh") == {"loai": "tong"})
    for bad in ({"loai": "nhan_doi"}, "tong", ["tong"], None, {"loai": "tong", "muc_tieu": -1}):
        check("phep tinh rac %r -> bo" % (bad,), "phep_tinh" not in k({"kind": "data", "phep_tinh": bad}, "x -1"))
    check("chat khong mang phep tinh", "phep_tinh" not in k({"kind": "chat", "phep_tinh": {"loai": "tong"}}, "x"))


# ------------------------------------------------------------------ A5 args khac
def a_args():
    r = k({"kind": "data", "tool": "OEE", "args": {"factory": "fac01", "from": "2026-08-01", "to": "2026-08-31",
                                                  "group_by": "line", "detail": "yes", "chi_so": "LOI"}}, "oee fac01")
    check("tool chuan hoa", r.get("tool") == "oee")
    check("args hop le giu, from/to LLM bo", r["args"] == {"factory": "FAC01", "group_by": ["line"], "detail": True,
                                                          "chi_so": "loi"})
    # B65-8 la chu doc ky: from/to LLM bo han ke ca khi hop le
    for a in ({"from": "2026-01-01", "to": "2026-01-31"}, {"from": "2026-08-31", "to": "2026-08-01"}):
        r = k({"kind": "data", "args": a}, "san luong")
        check("from/to LLM %r -> bo" % (a,), r["args"] == {})
    r = k({"kind": "data", "args": {"from": "2026-08-01", "to": "2026-08-31"}}, "sản lượng 2026-08-01 đến 2026-08-31")
    check("from/to bo ca khi cau co ngay (chi mang cum ky)", "from" not in r["args"] and "to" not in r["args"])
    # factory: chi khi cau neu nha may do (ten / ma, co / khong dau) hoac trung ngu canh
    for fac, cau, ctx, giu in (("DJVN1", "san luong TMS thang nay", None, False),
                               ("FAC01", "san luong TMS thang nay", None, True),
                               ("FAC01", "sản lượng tms tháng này", None, True),
                               ("DJVN1", "nha may djvn thang nay", None, True),
                               ("DJVN1", "DJVN 공장 생산량", None, True),
                               ("FAC01", "sản lượng tháng này", None, False),
                               ("FAC01", "sản lượng tháng này", {"factory_code": "FAC01"}, True),
                               ("FAC01", "sản lượng tháng này", {"factory_code": "TMS"}, True),
                               ("DJVN1", "sản lượng tháng này", {"factory_code": "FAC01"}, False),
                               ("DJVN1", "san luong TMS", {"factory_code": "FAC01"}, False),
                               ("FAC01", "sản lượng tháng này", {"factory_code": 5}, False),
                               ("FAC01", "sản lượng tháng này", "FAC01", False)):
        r = hc.kiem_yeu_cau({"kind": "data", "args": {"factory": fac}}, cau, ctx)
        check("factory %s / %r / ctx %r -> %s" % (fac, cau, ctx, "giu" if giu else "bo"),
              ("factory" in r["args"]) == giu)
    # Non-dict ctx is treated as no context: same result as ctx=None, never None.
    for cau_ctx, ctx_xau in (("sản lượng tháng này", "FAC01"),
                             ("output this month", 5),
                             ("\uc774\ub2ec \uc0dd\uc0b0\ub7c9", ["FAC01"])):
        r_xau = hc.kiem_yeu_cau({"kind": "data", "args": {"factory": "FAC01"}}, cau_ctx, ctx_xau)
        r_khong = hc.kiem_yeu_cau({"kind": "data", "args": {"factory": "FAC01"}}, cau_ctx, None)
        check("non-dict ctx %r -> same as ctx=None, not None" % (ctx_xau,),
              r_xau is not None and r_xau == r_khong)
    for a in ({"from": "2026-13-01", "to": "2026-12-31"}, {"from": "2026-08-01"}, {"from": 20260801, "to": 20260831},
              {"from": ["2026-08-01"], "to": "2026-08-31"}, {"from": "1999-01-01", "to": "1999-01-31"},
              {"from": "0000-01-01", "to": "2026-08-31"}, {"from": "2026-08-01", "to": "10000-01-01"},
              {"from": "2026-02-30", "to": "2026-03-01"}):
        check("ngay sai %r -> bo" % (a,), "from" not in k({"kind": "data", "args": a}, "x 2026")["args"])
    for fac in ("XYZ", "ABC12", 1, None, ["FAC01"], ""):
        check("nha may sai %r -> bo" % (fac,), "factory" not in k({"kind": "data", "args": {"factory": fac}}, "x")["args"])
    r = k({"kind": "data", "args": {"group_by": ["line", "model", "month", "foo"]}}, "x")
    check("group_by toi da 2, trong ontology", r["args"]["group_by"] == ["line", "model"])
    for gb in (["foo"], 5, None, {"line": 1}):
        check("group_by sai %r -> bo" % (gb,), "group_by" not in k({"kind": "data", "args": {"group_by": gb}}, "x")["args"])
    for det in ("no", 0, None, [True]):
        check("detail %r -> bo" % (det,), "detail" not in k({"kind": "data", "args": {"detail": det}}, "x")["args"])
    for cs in ("abc", ["loi"], 1):
        check("chi_so arg %r -> bo" % (cs,), "chi_so" not in k({"kind": "data", "args": {"chi_so": cs}}, "x")["args"])
    for a in (None, [], "factory=FAC01", 5):
        check("args sai kieu %r -> {}" % (a,), k({"kind": "data", "args": a}, "x")["args"] == {})
    for t in ("xyz", ["oee"], None, 5, ""):
        check("tool sai %r -> bo" % (t,), "tool" not in k({"kind": "data", "tool": t}, "x"))
    check("tham chieu True giu", k({"kind": "about_result", "tham_chieu_cau_truoc": True}, "x").get("tham_chieu_cau_truoc") is True)
    check("tham chieu False giu", k({"kind": "data", "tham_chieu_cau_truoc": False}, "x").get("tham_chieu_cau_truoc") is False)
    for tc in ("true", 1, None, [True]):
        check("tham chieu %r -> bo" % (tc,), "tham_chieu_cau_truoc" not in k({"kind": "data", "tham_chieu_cau_truoc": tc}, "x"))


# ------------------------------------------------------------------ A5b parent span (E138-R3 law 5)
def a_parent():
    # parent is kept only when it is a span of the user's own question, and
    # the kept value is the span as written in the question, not the model's.
    for cau, parent, kept in (
        ("liệt kê các trạm của line CA01", "line CA01", "line CA01"),
        ("list the stations of line CA01", "line CA01", "line CA01"),
        ("CA01 \uB77C\uC778\uC758 \uC124\uBE44 \uBAA9\uB85D", "CA01 \uB77C\uC778", "CA01 \uB77C\uC778"),
        # accented parent against an unaccented question: matches through the
        # accent-stripped form and keeps the question's own span
        ("liet ke cac tram cua day chuyen CA01", "dây chuyền CA01", "day chuyen CA01"),
        # unaccented parent against an accented question
        ("liệt kê các trạm của dây chuyền CA01", "day chuyen CA01", "dây chuyền CA01"),
    ):
        r = k({"kind": "data", "args": {"list": "tram", "parent": parent}}, cau)
        check("parent in question kept %r / %r" % (cau, parent), r["args"].get("parent") == kept)
    # a parent the user never typed (an invented number) is dropped, not kept
    r = k({"kind": "data", "args": {"list": "tram", "parent": "50153"}}, "liệt kê các trạm của line CA01")
    check("parent number not in question dropped", "parent" not in r["args"] and not _co_so_50153(r))
    r = k({"kind": "data", "args": {"list": "tram", "parent": "line 50153"}}, "liệt kê các trạm của line CA01")
    check("parent phrase not in question dropped", "parent" not in r["args"] and not _co_so_50153(r))


# ------------------------------------------------------------------ A6 cau mau theo lop (JSON gia nhu LLM se tra)
def a_cau_mau():
    ca = [
        ("tại sao máy chủ lỗi", {"kind": "chat", "chu_the": "he_thong"}, "chat", "he_thong"),
        ("tai sao Sun loi hom qua?", {"kind": "chat", "chu_the": "he_thong", "cum_ky_nguyen_van": "hôm qua"},
         "chat", "he_thong"),
        ("server down?", {"kind": "chat", "chu_the": "he_thong"}, "chat", "he_thong"),
        ("왜 서버 오류?", {"kind": "chat", "chu_the": "he_thong"}, "chat", "he_thong"),
        ("계산이 틀렸어요", {"kind": "gop_y", "chu_the": "san_xuat"}, "gop_y", "san_xuat"),
        ("sao lại tính trung bình cộng?", {"kind": "gop_y", "chu_the": "san_xuat"}, "gop_y", "san_xuat"),
        ("STATOR chưa xong ca mà", {"kind": "gop_y", "chu_the": "san_xuat"}, "gop_y", "san_xuat"),
        ("số này không đúng", {"kind": "gop_y", "chu_the": "san_xuat"}, "gop_y", "san_xuat"),
        ("tốt lắm, cảm ơn", {"kind": "chat", "chu_the": "xa_giao"}, "chat", "xa_giao"),
        ("tính thế nào ra 95%?", {"kind": "about_result", "chu_the": "san_xuat", "tham_chieu_cau_truoc": True},
         "about_result", "san_xuat"),
        ("sai rồi, cho xem OEE tháng 9", {"kind": "data", "chu_the": "san_xuat", "tool": "oee", "chi_so": ["oee"],
                                          "cum_ky_nguyen_van": "tháng 9"}, "data", "san_xuat"),
        ("tại sao máy CAS01-110 lỗi tháng 9", {"kind": "data", "chu_the": "san_xuat", "tool": "hoi_sau",
                                               "args": {"equipment": "CAS01-110", "chi_so": "loi"},
                                               "cum_ky_nguyen_van": "tháng 9"}, "data", "san_xuat"),
    ]
    for cau, obj, kd, ct in ca:
        r = k(obj, cau)
        check("cau mau %r -> %s/%s" % (cau, kd, ct), r and r["kind"] == kd and r["chu_the"] == ct and _khong_none(r))
    r = k(ca[1][1], ca[1][0])
    # B65-5 sua tester (muc 5): tra doan that trong cau ("hom qua" khong dau), khong phai chu LLM
    check("'hôm qua' khop cau khong dau", r.get("cum_ky_nguyen_van") == "hom qua")
    r = k(ca[-1][1], ca[-1][0])
    check("hoi sau giu may + chi so", r.get("tool") == "hoi_sau" and r["args"] == {"equipment": "CAS01-110", "chi_so": "loi"})
    r = k(ca[-2][1], ca[-2][0])
    check("data + gop y: oee thang 9", r.get("tool") == "oee" and r.get("chi_so") == ["oee"]
          and r.get("cum_ky_nguyen_van") == "tháng 9")


# ------------------------------------------------------------------ A7 hieu nang + fuzz
def a_nang():
    rnd = random.Random(65)
    chu = "aăâbcdđeêghiklmnoôơpqrstuưvxy 0123456789.,%\u00a0\u200b"
    dai = "".join(rnd.choice(chu) for _ in range(20000))
    obj = {"kind": "data", "tool": "oee", "cum_ky_nguyen_van": "tháng chín năm ngoái", "nha_may_nguyen_van": "TMS",
           "chi_so": ["oee"] * 50, "args": {"top": 7, "line": "SMT01"},
           "phep_tinh": {"loai": "con_thieu_ke_hoach", "muc_tieu": 123456789}}
    t0 = time.process_time()
    r = k(obj, dai)
    dt = time.process_time() - t0
    check("cau 20.000 ky tu < 1 s (%.3f s)" % dt, dt < 1.0 and isinstance(r, dict))
    t0 = time.process_time()
    r = k({"kind": "data", "args": {"top": 5}, "cum_ky_nguyen_van": "1 " * 99}, "1 " * 10000)
    dt = time.process_time() - t0
    check("cau 20.000 ky tu toan so < 1 s (%.3f s)" % dt, dt < 1.0 and isinstance(r, dict))
    t0 = time.process_time()
    r = k({"kind": "data", "cum_ky_nguyen_van": "x" * 199}, "1," * 10000)
    dt = time.process_time() - t0
    check("cau '1,1,1...' < 1 s (%.3f s)" % dt, dt < 1.0 and isinstance(r, dict))

    rac = [None, True, False, 0, -1, 50153, 1e308, float("nan"), "", " ", "50153", "\ud800", "x" * 5000, [], {},
           ["oee"], {"a": [1, {"b": None}]}, "tháng 8", "FAC01", "2026-08-01", "line", "oee", "data", "gop_y"]
    khoa = ["kind", "chu_the", "tool", "args", "chi_so", "chieu", "cum_ky_nguyen_van", "nha_may_nguyen_van",
            "phep_tinh", "tham_chieu_cau_truoc", "foo"]
    khoa_args = list(hc._KHOA_ARGS) + ["gia_tri", "so"]
    loi = 0
    for _ in range(2000):
        obj = {rnd.choice(khoa): rnd.choice(rac) for _ in range(rnd.randint(0, 8))}
        if rnd.random() < 0.7:
            obj["kind"] = rnd.choice(list(hc.KIND) + ["la"])
        if rnd.random() < 0.5:
            obj["args"] = {rnd.choice(khoa_args): rnd.choice(rac) for _ in range(rnd.randint(0, 6))}
        cau = rnd.choice(["", "sản lượng tháng 8 TMS", "top 5", None, "x" * 3000, "\ud800 lỗi"])
        try:
            r = k(obj, cau)
        except Exception as e:  # noqa: BLE001
            loi += 1
            print("  nem loi:", type(e).__name__, repr(obj)[:120])
            continue
        if r is None:
            continue
        if r["kind"] not in hc.KIND or r["chu_the"] not in hc.CHU_THE or not _khong_none(r) or _co_so_50153(r):
            loi += 1
            print("  ket qua sai:", repr(obj)[:120], "->", repr(r)[:120])
    check("fuzz 2.000 dau vao rac: khong nem loi, kind/chu_the hop le, khong None, khong 50153", loi == 0)


a_kind()
a_thieu_thua()
a_chu_the()
a_nguyen_van()
a_ontology()
a_so()
a_args()
a_parent()
a_cau_mau()
a_nang()

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
