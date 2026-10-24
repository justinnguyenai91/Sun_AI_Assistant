# -*- coding: utf-8 -*-
"""B65-5 schema (BAI 40) — tester S1t doc lap cho sun/B65-5-schema-s3 @ 7db9096 (tang 1, LLM gia, 0 Groq / MES / DB).

Pha tung truong trong 8 truong moi cua khung (hieu_cau.kiem_khung):
A. pham_vi.ca: so ca / 12h / "ca đêm" / tang_ca / ma MES — LLM khong duoc them hay doi thong tin ca.
B. sap_xep: nguyen_van phai la cum CHI HUONG trong cau, khong nguoc huong.
C. khai_bao + doi_tuong cua_toi: tu xung ho nguyen tu; "to" (tớ bo dau, 2 ky tu) / ten "Minh" khong phai "của tôi".
D. lenh_nguong: "1.500" bo, so EN/VN, gia_tri LLM bo, so nguong la DUNG mot cum so (khong lay "line 2", khong ghep
   "80 90" thanh 8090).
E. hien_thi.an_cot trung cot. F. dang_chay. G. nguon_ton / nguon_nhu_cau.
H. ma nhan / lo / serial toan so: >= 5 chu so, khong la manh ("1.234567", "1,234,567", "24100-00012", "12345-A").
K. dau vao LLM kieu la (None / list / dict / so / bool / nan) -> khong nem loi, khong bo ca khung.
I. co HIEU_CAU_KHUNG thieu / tat / gia tri la -> payload giong TUNG BYTE f283844 VA 6d55e3a, plan y het; co bat ->
   plan nhu 6d55e3a; goi_tool_select (co bat) van loc thong tin LLM bia.
J. dot bien (ban sao Backend/app trong mkdtemp, chay lai file nay o tien trinh con) -> moi dot bien lam do >= 1 ca
   DANG DAT o ban goc.
Chay: python tests/test_b65_5_schema_tester.py (tu Backend)."""
import asyncio
import io
import json
import math
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CAY = os.environ.get("B655S1T_CAY") or BACKEND
ROOT = os.path.abspath(os.path.join(BACKEND, ".."))
CON = bool(os.environ.get("B655S1T_CAY"))   # tien trinh con cua dot bien: bo phan I nang + J
CHAY_I = os.environ.get("B655S1T_I") == "1" or not CON
sys.path.insert(0, CAY)
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false",
                   "TRA_KHO_CHAT": ""})
os.environ.pop("HIEU_CAU_KHUNG", None)
import logging  # noqa: E402

LOI_LOG = []


class _Bat(logging.Handler):
    def emit(self, r):
        if r.levelno >= logging.ERROR:
            LOI_LOG.append(r.getMessage())


logging.getLogger().addHandler(_Bat())
logging.getLogger().setLevel(logging.ERROR)
from app.planner import hieu_cau as hc  # noqa: E402

fails = total = 0
SAI_TEN = []


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        SAI_TEN.append(name)
        if not CON:
            print("SAI ", name, "->", repr(got)[:300])


def kk(khung, cau, tool="san_luong", **them):
    obj = {"kind": "data", "tool": tool, "args": {}, "khung": khung}
    obj.update(them)
    return hc.kiem_khung(obj, cau, {})


def pv(khoa, gia_tri, nv, cau, tool="san_luong"):
    r = kk({"loai_cau": "data", "pham_vi": {khoa: {"gia_tri": gia_tri, "nguyen_van": nv}}}, cau, tool) or {}
    return (r.get("pham_vi") or {}).get(khoa)


def dt(loai, nv, cau, tool="truy_vet", loai_cau="data"):
    r = kk({"loai_cau": loai_cau, "doi_tuong": [{"loai": loai, "nguyen_van": nv}]}, cau, tool) or {}
    return r.get("doi_tuong") or []


def sx(chieu, nv, cau):
    r = kk({"loai_cau": "data", "sap_xep": {"chieu": chieu, "nguyen_van": nv}}, cau) or {}
    return r.get("sap_xep")


def ln(cau, nguong, che_do="ra_lenh", nv=None, loai_cau="lenh_nguong", tool="oee"):
    r = kk({"loai_cau": loai_cau, "lenh_nguong": {"che_do": che_do, "nguyen_van": cau if nv is None else nv,
                                                  "nguong": nguong}}, cau, tool)
    return r


def gia_tri_nguong(cau, n):
    r = ln(cau, [{"nguyen_van": n, "gia_tri": 999}]) or {}
    return [x.get("gia_tri") for x in (r.get("lenh_nguong") or {}).get("nguong") or []]


# ================================================================ A. pham_vi.ca
C2 = "sản lượng ca 2 hôm qua"
check("A1 'ca 2' -> ca_2 giu", pv("ca", "ca_2", "ca 2", C2) == {"gia_tri": "ca_2", "nguyen_van": "ca 2"},
      pv("ca", "ca_2", "ca 2", C2))
check("A2 'ca 2' doi thanh ca_3 -> bo", pv("ca", "ca_3", "ca 2", C2) is None, pv("ca", "ca_3", "ca 2", C2))
check("A3 'ca 2' doi thanh ca_1 -> bo", pv("ca", "ca_1", "ca 2", C2) is None)
check("A4 'ca đêm' gan ca_3 -> bo", pv("ca", "ca_3", "ca đêm", "sản lượng ca đêm hôm qua") is None)
check("A5 'ca đêm' -> ca_dem giu", (pv("ca", "ca_dem", "ca đêm", "sản lượng ca đêm hôm qua") or {}).get("gia_tri")
      == "ca_dem")
check("A6 'ca ngày' -> ca_ngay giu", (pv("ca", "ca_ngay", "ca ngày", "oee ca ngày tuần này", "oee") or {}).get(
    "gia_tri") == "ca_ngay")
check("A7 gia_tri la ma MES 'D001002' (khong phai khoa danh muc) -> bo", pv("ca", "D001002", "ca 2", C2) is None)
check("A8 nguyen_van ma MES 'D001003' gan ca_2 -> bo", pv("ca", "ca_2", "D001003", "sản lượng ca D001003") is None)
check("A9 nguyen_van ma MES 'ca D001003' gan ca_2 -> bo", pv("ca", "ca_2", "ca D001003", "sản lượng ca D001003") is None)
check("A10 'ca 2' nhung nguyen_van bia 'ca 3' -> bo", pv("ca", "ca_3", "ca 3", C2) is None)
check("A11 'ca hai' (so chu) gan ca_2 -> khong doan (bo)", pv("ca", "ca_2", "ca hai", "sản lượng ca hai") is None)
check("A12 'ca 1.5' -> bo", pv("ca", "ca_1", "ca 1.5", "sản lượng ca 1.5") is None)
check("A13 cong cu ton_kho khong nhan ca -> bo", pv("ca", "ca_2", "ca 2", "tồn ca 2", "ton_kho") is None)
check("A14 'shift 2' (en) -> ca_2 giu", pv("ca", "ca_2", "shift 2", "output of shift 2 yesterday") is not None)
check("A15 '2조' (ko) -> ca_2 giu; ca_3 bo", pv("ca", "ca_2", "2조", "어제 2조 생산량") is not None
      and pv("ca", "ca_3", "2조", "어제 2조 생산량") is None)
# PHAI SUA: thong tin ca LLM them / doi ma khong co trong cau
check("A16 PHAI SUA: 'ca 2' (khong noi 12h) LLM them ca_2_12h (D001005) -> bo",
      pv("ca", "ca_2_12h", "ca 2", C2) is None, pv("ca", "ca_2_12h", "ca 2", C2))
check("A17 PHAI SUA: 'ca 2 12h' LLM bo 12h thanh ca_2 (D001002, ca 8h) -> bo",
      pv("ca", "ca_2", "ca 2 12h", "sản lượng ca 2 12h hôm qua") is None,
      pv("ca", "ca_2", "ca 2 12h", "sản lượng ca 2 12h hôm qua"))
check("A18 PHAI SUA: 'ca đêm' LLM gan tang_ca (D001008) -> bo",
      pv("ca", "tang_ca", "ca đêm", "sản lượng ca đêm hôm qua") is None,
      pv("ca", "tang_ca", "ca đêm", "sản lượng ca đêm hôm qua"))
check("A19 PHAI SUA: nguyen_van 'sản lượng' (khong co chu ca) gan tang_ca -> bo",
      pv("ca", "tang_ca", "sản lượng", C2) is None, pv("ca", "tang_ca", "sản lượng", C2))
check("A20 PHAI SUA: 'ca 2 line 3' LLM lay so cua line: ca_3 nguyen_van 'line 3' -> bo",
      pv("ca", "ca_3", "line 3", "sản lượng ca 2 line 3") is None, pv("ca", "ca_3", "line 3", "sản lượng ca 2 line 3"))
check("A21 PHAI SUA: 'ca đêm' LLM gan ca_ngay -> bo",
      pv("ca", "ca_ngay", "ca đêm", "sản lượng ca đêm hôm qua") is None)
check("A22 'tăng ca' -> tang_ca giu", (pv("ca", "tang_ca", "tăng ca", "sản lượng tăng ca hôm qua") or {}).get(
    "gia_tri") == "tang_ca")
check("A23 'ca 2 12h' -> ca_2_12h giu", pv("ca", "ca_2_12h", "ca 2 12h", "sản lượng ca 2 12h hôm qua") is not None)

# ================================================================ B. sap_xep
CT = "top 5 line sản lượng cao nhất tháng 9"
check("B1 giam + 'cao nhất' giu", sx("giam", "cao nhất", CT) == {"chieu": "giam", "nguyen_van": "cao nhất"},
      sx("giam", "cao nhất", CT))
check("B2 tang + 'thấp nhất' giu", (sx("tang", "thấp nhất", "3 line thấp nhất tháng 9") or {}).get("chieu") == "tang")
check("B3 tang + 'bottom 3' (en) giu", sx("tang", "bottom 3", "bottom 3 lines by output in September") is not None)
check("B4 nguyen_van bia ('thấp nhất' khong co trong cau) -> bo", sx("tang", "thấp nhất", CT) is None)
check("B5 chieu ngoai danh muc ('asc') -> bo", sx("asc", "cao nhất", CT) is None)
check("B6 chieu khong dau / hoa 'GIAM' -> giam", (sx(" GIAM ", "cao nhất", CT) or {}).get("chieu") == "giam")
check("B7 PHAI SUA: nguyen_van 'line' (khong chi huong) -> bo", sx("giam", "line", "5 line sản lượng tháng 9") is None,
      sx("giam", "line", "5 line sản lượng tháng 9"))
check("B8 PHAI SUA: nguyen_van 'tháng 9' (khong chi huong) -> bo", sx("tang", "tháng 9", CT) is None,
      sx("tang", "tháng 9", CT))
check("B9 PHAI SUA: tang + 'cao nhất' (nguoc huong) -> bo", sx("tang", "cao nhất", CT) is None, sx("tang", "cao nhất", CT))

# ================================================================ C. khai_bao + cua_toi
CK = "tôi phụ trách line CAS01"
r = kk({"loai_cau": "khai_bao", "doi_tuong": [{"loai": "cua_toi", "nguyen_van": "tôi"}]}, CK, None) or {}
check("C1 khai_bao + cua_toi 'tôi' giu", r.get("kind") == "khai_bao" and r.get("doi_tuong") ==
      [{"nguyen_van": "tôi", "loai": "cua_toi"}], r)
check("C2 khai_bao khong mang phep_tinh (muc_tieu so trong cau)", "phep_tinh" not in (kk(
    {"loai_cau": "khai_bao"}, "mục tiêu của tôi là 95%", None, phep_tinh={"loai": "con_thieu_ke_hoach", "muc_tieu": 95})
    or {"phep_tinh": 1}))
check("C3 kiem_yeu_cau cu van tu choi khai_bao", hc.kiem_yeu_cau({"kind": "khai_bao"}, CK) is None)
check("C4 kiem_yeu_cau cu van tu choi lenh_nguong", hc.kiem_yeu_cau({"kind": "lenh_nguong"}, CK) is None)
for ten, nv, cau, giu in (
        ("'line cua toi' (go khong dau)", "cua toi", "line cua toi", True),
        ("'my line' (en)", "my line", "show my line output", True),
        ("'내 라인' (ko)", "내 라인", "내 라인 생산량", True),
        ("'của em'", "của em", "dữ liệu của em", True),
        ("'tới' khong la 'tôi'", "line tới", "line tới hạn", False),
        ("'내일' khong la '내'", "내일", "내일 생산량", False),
        ("'제품' khong la '제'", "제품", "제품 재고", False),
        ("'tem' khong la 'em'", "tem dán", "tem dán line A", False),
        ("'me' khong co trong danh sach", "me data", "show me data", False),
        ("nguyen_van bia", "của tôi", "line CAS01 hôm qua", False),
        ("PHAI SUA: 'to' (en) khop 'tớ' bo dau (cum 2 ky tu)", "to CAS01", "send report to CAS01", False),
        ("PHAI SUA: 'line to' (to = lon) khop 'tớ' bo dau", "line to", "line to nhất", False),
        ("PHAI SUA: ten 'Minh' trong cau CO dau khop 'mình'", "của anh Minh", "báo cáo line của anh Minh", False)):
    got = dt("cua_toi", nv, cau, None, "khai_bao")
    check("C5 cua_toi %s -> %s" % (ten, "giu" if giu else "bo"), bool(got) == giu, got)
check("C6 cua_toi o loai_cau data cung theo luat tu xung ho", not dt("cua_toi", "line", "line của tôi"))

# ================================================================ D. lenh_nguong
CN = "báo khi OEE dưới 80%"
r = ln(CN, [{"nguyen_van": "80%", "gia_tri": 75}]) or {}
check("D1 ra_lenh + '80%' -> 80 (bo gia_tri 75 cua LLM)", r.get("kind") == "lenh_nguong" and r.get("lenh_nguong") ==
      {"che_do": "ra_lenh", "nguyen_van": CN, "nguong": [{"nguyen_van": "80%", "gia_tri": 80.0}]}, r)
check("D2 chi gia_tri (khong nguyen_van) -> khong co nguong", "nguong" not in ((ln(CN, [{"gia_tri": 80}]) or {}).get(
    "lenh_nguong") or {}))
check("D3 nguong bia '90%' -> bo", "nguong" not in ((ln(CN, [{"nguyen_van": "90%"}]) or {}).get("lenh_nguong") or {}))
check("D4 nguong la so / None / dict so -> bo, khong loi", "nguong" not in ((ln(CN, [80, None, {"nguyen_van": 80},
                                                                                   "80%"]) or {}).get("lenh_nguong") or {}))
check("D5 loai_cau data -> khong giu lenh_nguong", "lenh_nguong" not in (ln(CN, [{"nguyen_van": "80%"}], loai_cau="data")
                                                                       or {"lenh_nguong": 1}))
check("D6 che_do ngoai danh muc -> bo lenh_nguong", "lenh_nguong" not in (ln(CN, [], che_do="xoa") or {"lenh_nguong": 1}))
check("D7 nguyen_van bia -> bo lenh_nguong", "lenh_nguong" not in (ln(CN, [], nv="khi OEE dưới 90%") or {"lenh_nguong": 1}))
check("D8 ke_lai giu", ((ln("hôm trước tôi đặt ngưỡng OEE 80%", [{"nguyen_van": "80%"}], "ke_lai",
                            "đặt ngưỡng OEE 80%") or {}).get("lenh_nguong") or {}).get("che_do") == "ke_lai")
for n, cau, mong in (("1.500", "báo khi sản lượng dưới 1.500 cái", []),
                     ("10.000", "báo khi tồn dưới 10.000", []),
                     ("95,5%", "báo khi OEE dưới 95,5%", [95.5]),
                     ("1.234.567", "báo khi sản lượng dưới 1.234.567", [1234567.0]),
                     ("2.000,5", "báo khi tồn dưới 2.000,5", [2000.5]),
                     ("12.50", "báo khi tồn dưới 12.50", [12.5]),
                     ("1,5", "báo khi tồn dưới 1,5", [1.5]),
                     ("1 500", "báo khi sản lượng dưới 1 500 cái", [1500.0]),
                     ("80 %", "báo khi OEE dưới 80 %", [80.0])):
    got = gia_tri_nguong(cau, n)
    check("D9 nguong %r -> %r" % (n, mong), got == mong, got)
check("D10 PHAI SUA: nguong 'line 2 OEE dưới 80%' khong duoc doc ra 2",
      2.0 not in gia_tri_nguong("báo khi line 2 OEE dưới 80%", "line 2 OEE dưới 80%"),
      gia_tri_nguong("báo khi line 2 OEE dưới 80%", "line 2 OEE dưới 80%"))
check("D11 PHAI SUA: nguong '80 90' khong duoc ghep thanh 8090 (so khong co trong cau)",
      8090.0 not in gia_tri_nguong("báo khi OEE dưới 80 90", "80 90"), gia_tri_nguong("báo khi OEE dưới 80 90", "80 90"))
check("D12 PHAI SUA: nguong 'ca 2 dưới 1500' khong doc ra 2",
      2.0 not in gia_tri_nguong("báo khi sản lượng ca 2 dưới 1500", "ca 2 dưới 1500"))

# ================================================================ E. hien_thi.an_cot
r = kk({"loai_cau": "data", "hien_thi": {"cot": ["line"], "an_cot": ["line", "model", "bia", "MODEL"]}},
       "sản lượng theo line") or {}
check("E1 an_cot trung cot bi bo, cot bia bo, trung lap bo", r.get("hien_thi") == {"cot": ["line"], "an_cot": ["model"]},
      r.get("hien_thi"))
for w in ("model", {"model": 1}, None, 5, [None, 3]):
    r = kk({"loai_cau": "data", "hien_thi": {"an_cot": w, "cot": ["line"]}}, "sản lượng theo line") or {}
    check("E2 an_cot %r kieu la -> bo an_cot, giu cot" % (w,), r.get("hien_thi") == {"cot": ["line"]}, r.get("hien_thi"))
r = kk({"loai_cau": "data", "hien_thi": {"an_cot": ["model"]}}, "sản lượng theo line") or {}
check("E3 chi an_cot (khong cot) giu", r.get("hien_thi") == {"an_cot": ["model"]}, r.get("hien_thi"))

# ================================================================ F. dang_chay
check("F1 'đang chạy' lich_san_xuat giu", pv("dang_chay", "da_bat_dau", "đang chạy", "PO đang chạy hôm nay",
                                            "lich_san_xuat") == {"gia_tri": "da_bat_dau", "nguyen_van": "đang chạy"})
check("F2 'dang chay' khong dau giu", pv("dang_chay", "da_bat_dau", "dang chay", "PO dang chay hom nay",
                                        "lich_san_xuat") is not None)
check("F3 'running' (en) giu", pv("dang_chay", "da_bat_dau", "running", "running POs today", "lich_san_xuat") is not None)
check("F4 tool san_luong -> bo", pv("dang_chay", "da_bat_dau", "đang chạy", "line đang chạy", "san_luong") is None)
check("F5 nguyen_van bia -> bo", pv("dang_chay", "da_bat_dau", "đang chạy", "PO hôm nay", "lich_san_xuat") is None)
check("F6 gia_tri 'actualStartTime' (ma adapter, khong phai khoa) -> bo",
      pv("dang_chay", "actualStartTime", "đang chạy", "PO đang chạy", "lich_san_xuat") is None)
vs = open(os.path.join(CAY, "app", "adapters", "views_service.py"), encoding="utf-8").read()
check("F7 views_service van loc _RUNNING_RE -> actual_start (doi chieu ontology; BAI56 v5: khoa ky thuat)",
      'if _RUNNING_RE.search(raw_query or ""):' in vs and 'rows = [x for x in rows if x["actual_start"]]' in vs
      and '"actual_start": _local_ts(r.get("actualStartTime"))' in vs)

# ================================================================ G. nguon_ton / nguon_nhu_cau
for khoa, g, nv, cau, tool, giu in (
        ("nguon_ton", "tren_line", "trên line", "tồn trên line tháng 9", "ton_kho", True),
        ("nguon_ton", "ncc", "NCC", "tồn NCC tháng 9", "ton_kho", True),
        ("nguon_ton", "nxt", "nhập xuất tồn", "nhập xuất tồn tháng 9", "ton_kho", True),
        ("nguon_ton", "ncc", "NCC", "tồn NCC tháng 9", "nhu_cau", False),
        ("nguon_ton", "kho_ngoai", "NCC", "tồn NCC tháng 9", "ton_kho", False),
        ("nguon_ton", "ncc", "nhà cung cấp", "tồn NCC tháng 9", "ton_kho", False),
        ("nguon_nhu_cau", "giao_hang", "giao hàng", "nhu cầu giao hàng tuần này", "nhu_cau", True),
        ("nguon_nhu_cau", "giao_hang", "khách hàng", "cân đối vật tư cho khách hàng", "can_doi_vat_tu", True),
        ("nguon_nhu_cau", "giao_hang", "giao hàng", "tồn giao hàng", "ton_kho", False),
        ("nguon_nhu_cau", "shipping", "giao hàng", "nhu cầu giao hàng", "nhu_cau", False)):
    check("G %s=%s %r tool %s -> %s" % (khoa, g, nv, tool, "giu" if giu else "bo"),
          (pv(khoa, g, nv, cau, tool) is not None) == giu, pv(khoa, g, nv, cau, tool))
ss = open(os.path.join(CAY, "app", "adapters", "supply_service.py"), encoding="utf-8").read()
check("G doi chieu supply_service: 3 bao cao ton + shipping", all(x in ss for x in (
    '"/line-stock-report/search"', '"searchType": "line"', '"/supplier-stock-report/search"',
    '"/stock-closing-report/search"', '"/shipping/search-v2"', "use_shipping")))

# ================================================================ H. ma nhan / lo / serial toan so
for ten, loai, nv, cau, giu in (
        ("lo 12345", "lo", "12345", "truy vết lô 12345", True),
        ("nhan 2410150001", "nhan", "2410150001", "truy vết nhãn 2410150001", True),
        ("serial cuoi cau '12345.'", "serial", "12345", "serial 12345.", True),
        ("lo co gach tron '24100-00012'", "lo", "24100-00012", "lô 24100-00012", True),
        ("4 chu so", "lo", "1234", "truy vết lô 1234", False),
        ("manh '1.234567'", "lo", "234567", "lô 1.234567", False),
        ("manh '1,234,567'", "lo", "234567", "lô 1,234,567", False),
        ("so luong '1,234,567'", "lo", "1,234,567", "lô 1,234,567", False),
        ("so luong '1.234.567'", "lo", "1.234.567", "lô 1.234.567", False),
        ("manh dau '012345'", "lo", "12345", "lô 012345", False),
        ("manh '12345678'", "lo", "12345", "lô 12345678", False),
        ("manh '12345.5'", "lo", "12345", "lô 12345.5", False),
        ("manh 'A12345'", "lo", "12345", "lô A12345", False),
        ("manh '12345_1'", "lo", "12345", "lô 12345_1", False),
        ("so 50 153 ghep", "lo", "50153", "sản lượng 50 153 cái", False),
        ("loai may khong nhan toan so", "may", "12345", "máy 12345", False),
        ("loai line khong nhan toan so", "line", "12345", "line 12345", False),
        ("nguyen_van la so int", "nhan", 12345, "nhãn 12345", False),
        ("ma bia khong co trong cau", "lo", "54321", "lô 12345", False),
        ("PHAI SUA: manh dau cua ma gach '24100-00012'", "lo", "24100", "lô 24100-00012", False),
        ("PHAI SUA: manh cuoi cua ma gach '24100-00012'", "lo", "00012", "lô 24100-00012", False),
        ("PHAI SUA: manh so cua ma '12345-A'", "lo", "12345", "lô 12345-A", False)):
    got = dt(loai, nv, cau)
    check("H %s -> %s" % (ten, "giu" if giu else "bo"), bool(got) == giu, got)

# ================================================================ K. dau vao LLM kieu la
WEIRD = [None, [], {}, 5, 5.5, True, "x", ["a"], {"a": 1}, [None], [{"chieu": "tang"}], float("nan"), b"x"]
CAU_K = "line CAS01 cao nhất"
for f in ("sap_xep", "lenh_nguong", "pham_vi", "hien_thi", "doi_tuong", "chua_hieu"):
    for w in WEIRD:
        k = {"loai_cau": "data", "doi_tuong": [{"loai": "line", "nguyen_van": "CAS01"}],
             "sap_xep": {"chieu": "giam", "nguyen_van": "cao nhất"}}
        k[f] = w
        try:
            r = kk(k, CAU_K)
            ok = r is not None and (r.get("doi_tuong") or r.get("sap_xep"))
        except Exception as e:  # pragma: no cover
            r, ok = e, False
        check("K1 %s=%r -> khong nem loi, khung con lai giu" % (f, w), bool(ok), r)
for w in WEIRD + [{"gia_tri": ["ca_2"], "nguyen_van": "ca 2"}, {"gia_tri": "ca_2", "nguyen_van": ["ca 2"]},
                  {"gia_tri": 2, "nguyen_van": "ca 2"}, {"gia_tri": None, "nguyen_van": None}]:
    k = {"loai_cau": "data", "pham_vi": {"ca": w}, "doi_tuong": [{"loai": "line", "nguyen_van": "CAS01"}]}
    r = kk(k, "sản lượng ca 2 line CAS01")
    check("K2 pham_vi.ca=%r -> khong loi, bo ca, giu doi_tuong" % (w,), r is not None and r.get("doi_tuong")
          and "ca" not in (r.get("pham_vi") or {}), r)
for lc in ("lenh_nguong", "khai_bao"):
    for w in WEIRD:
        r = kk({"loai_cau": lc, "lenh_nguong": w, "doi_tuong": w, "sap_xep": w, "hien_thi": w}, CN, "oee")
        check("K3 loai_cau %s + truong %r -> van co khung" % (lc, w), r is not None and r.get("kind") == lc, r)
for lc in (None, 5, ["khai_bao"], {"x": 1}, True):
    check("K4 loai_cau %r -> None" % (lc,), kk({"loai_cau": lc}, CK, None) is None)
check("K5 loai_cau ' KHAI_BAO ' chuan hoa", (kk({"loai_cau": " KHAI_BAO "}, CK, None) or {}).get("kind") == "khai_bao")
for obj in (None, 5, [], "null", "[]", '{"khung": 5}', b"\xff\xfe", {"khung": None}):
    check("K6 obj %r -> None" % (obj,), hc.kiem_khung(obj, CK, {}) is None)
for cau in (None, 12345, ["x"], {"a": 1}, ""):
    r = hc.kiem_khung({"kind": "data", "tool": "oee", "khung": {"loai_cau": "lenh_nguong", "lenh_nguong": {
        "che_do": "ra_lenh", "nguyen_van": "80%", "nguong": [{"nguyen_van": "80%"}]}, "doi_tuong": [
        {"loai": "lo", "nguyen_van": "12345"}]}}, cau, {})
    check("K7 cau %r -> khong loi, khong giu truong nguyen_van" % (cau,), isinstance(r, dict) and "lenh_nguong" not in r
          and "doi_tuong" not in r, r)
check("K8 khong log ERROR nao (khong roi vao nhanh except)", not LOI_LOG, LOI_LOG[:3])

# ================================================================ L. thong tin LLM bia (khong co trong cau) bi bo
r = kk({"loai_cau": "lenh_nguong", "doi_tuong": [{"loai": "lo", "nguyen_van": "99999"}],
        "pham_vi": {"ca": {"gia_tri": "ca_3", "nguyen_van": "ca 3"}},
        "sap_xep": {"chieu": "giam", "nguyen_van": "cao nhất"},
        "lenh_nguong": {"che_do": "ra_lenh", "nguyen_van": CN, "nguong": [{"nguyen_van": "75%", "gia_tri": 75}]},
        "hien_thi": {"an_cot": ["cot_bia"]}}, CN, "oee") or {}
check("L1 moi truong bia bi bo, chi giu lenh_nguong khong nguong", r.get("kind") == "lenh_nguong" and r.get(
    "lenh_nguong") == {"che_do": "ra_lenh", "nguyen_van": CN} and not any(
    f in r for f in ("doi_tuong", "pham_vi", "sap_xep", "hien_thi")), r)
check("L2 nan / inf trong cau khong thanh nguong", all(math.isfinite(x) for x in gia_tri_nguong(
    "báo khi OEE dưới nan%", "nan%")))

# ================================================================ I. co HIEU_CAU_KHUNG
CAU_I = ["sản lượng ca 2 hôm qua line CAS01", "sản lượng ca đêm hôm qua", "3 line thấp nhất tháng 9",
         "tôi phụ trách line CAS01", "send report to CAS01", "báo khi OEE dưới 1.500", "báo khi line 2 OEE dưới 80%",
         "ẩn cột model sản lượng tháng 9", "PO đang chạy hôm qua", "tồn trên line tháng 9", "nhu cầu giao hàng tuần này",
         "truy vết lô 24100-00012", "truy vết lô 1.234567", "어제 2조 생산량", "my line output last week"]
LLM_I = [
    {"kind": "data", "tool": "san_luong", "args": {"line": "CAS01"},
     "khung": {"loai_cau": "data", "pham_vi": {"ca": {"gia_tri": "ca_2_12h", "nguyen_van": "ca 2"}}}},
    {"kind": "data", "tool": "san_luong", "args": {}, "khung": {"loai_cau": "data", "pham_vi": {
        "ca": {"gia_tri": "tang_ca", "nguyen_van": "ca đêm"}}}},
    {"kind": "data", "tool": "san_luong", "args": {"group_by": "line", "top": 3},
     "khung": {"loai_cau": "data", "sap_xep": {"chieu": "giam", "nguyen_van": "line"}}},
    {"kind": "chat", "khung": {"loai_cau": "khai_bao", "doi_tuong": [{"loai": "cua_toi", "nguyen_van": "tôi"}]}},
    {"kind": "chat", "khung": {"loai_cau": "khai_bao", "doi_tuong": [{"loai": "cua_toi", "nguyen_van": "to CAS01"}]}},
    {"kind": "data", "tool": "oee", "args": {}, "khung": {"loai_cau": "lenh_nguong", "lenh_nguong": {
        "che_do": "ra_lenh", "nguyen_van": "dưới 1.500", "nguong": [{"nguyen_van": "1.500", "gia_tri": 1500}]}}},
    {"kind": "data", "tool": "oee", "args": {}, "khung": {"loai_cau": "lenh_nguong", "lenh_nguong": {
        "che_do": "ra_lenh", "nguyen_van": "line 2 OEE dưới 80%", "nguong": [{"nguyen_van": "line 2 OEE dưới 80%"}]}}},
    {"kind": "data", "tool": "san_luong", "args": {}, "khung": {"loai_cau": "data", "hien_thi": {"an_cot": ["model"]}}},
    {"kind": "data", "tool": "lich_san_xuat", "args": {}, "khung": {"loai_cau": "data", "pham_vi": {
        "dang_chay": {"gia_tri": "da_bat_dau", "nguyen_van": "đang chạy"}}}},
    {"kind": "data", "tool": "ton_kho", "args": {}, "khung": {"loai_cau": "data", "pham_vi": {
        "nguon_ton": {"gia_tri": "tren_line", "nguyen_van": "trên line"}}}},
    {"kind": "data", "tool": "nhu_cau", "args": {}, "khung": {"loai_cau": "data", "pham_vi": {
        "nguon_nhu_cau": {"gia_tri": "giao_hang", "nguyen_van": "giao hàng"}}}},
    {"kind": "data", "tool": "truy_vet", "args": {}, "khung": {"loai_cau": "data", "doi_tuong": [
        {"loai": "lo", "nguyen_van": "24100"}]}},
    {"kind": "data", "tool": "truy_vet", "args": {}, "khung": {"loai_cau": "data", "doi_tuong": [
        {"loai": "lo", "nguyen_van": "234567"}]}},
    {"kind": "data", "tool": "san_luong", "args": {}, "khung": None},
    {"kind": "data", "tool": "san_luong", "args": {}, "khung": [1, 2]}]
PROBE = r'''
import asyncio, hashlib, json, os, sys, logging
logging.disable(logging.CRITICAL)
sys.path.insert(0, os.getcwd())
from app.ai import groq_keys
from app.planner import tool_selector as ts
inp = json.load(sys.stdin)
PAY = []
async def fake(payload, timeout=None):
    PAY.append(payload)
    return {"choices": [{"message": {"content": json.dumps(inp["llm"][(len(PAY) - 1) % len(inp["llm"])],
                                                           ensure_ascii=False)}, "finish_reason": "stop"}]}
groq_keys.chat_async = fake
groq_keys.has_keys = lambda: True
ctx = {"factory_code": "TMS", "last_entity": "production", "last_time_from": "2026-09-01"}
plans = []
for c in inp["cau"]:
    for loc in ("vi", "en"):
        plans.append(asyncio.run(ts.select(c, dict(ctx), loc)))
s = json.dumps(PAY, ensure_ascii=False, sort_keys=True)
print(json.dumps({"sha": hashlib.sha256(s.encode("utf-8")).hexdigest(), "n": len(PAY),
                  "sys0": PAY[0]["messages"][0]["content"] if PAY else "", "plans": plans}, ensure_ascii=False,
                 default=str))
'''


def chay_probe(cay, khung=None):
    env = dict(os.environ)
    env.pop("HIEU_CAU_KHUNG", None)
    if khung is not None:
        env["HIEU_CAU_KHUNG"] = khung
    r = subprocess.run([sys.executable, "-c", PROBE], cwd=cay, input=json.dumps({"cau": CAU_I, "llm": LLM_I}),
                       capture_output=True, text=True, timeout=600, env=env)
    if r.returncode != 0 or not r.stdout.strip():
        print("probe loi (%s, %s): %s" % (cay, khung, r.stderr[-600:]))
        return {}
    return json.loads(r.stdout.strip().splitlines()[-1])


def cay_goc(tmp, rev):
    arc = subprocess.run(["git", "archive", "--format=tar", rev, "Backend/app"], cwd=ROOT, capture_output=True).stdout
    d = os.path.join(tmp, rev)
    os.makedirs(d)
    with tarfile.open(fileobj=io.BytesIO(arc)) as tf:
        tf.extractall(d)
    return os.path.join(d, "Backend")


if CHAY_I:
    tmp = tempfile.mkdtemp(prefix="sun_b655s1t_")
    try:
        goc = {rev: chay_probe(cay_goc(tmp, rev)) for rev in ("f283844", "6d55e3a")}
        for rev, g in goc.items():
            check("I0 probe %s chay" % rev, g.get("n", 0) > 0, g.get("n"))
        check("I0 hai ban goc giong nhau khi co tat", goc["f283844"].get("sha") == goc["6d55e3a"].get("sha"))
        for che_do in (None, "tat", "", "0", "false", "off", "TAT", "bat_", "b a t"):
            moi = chay_probe(CAY, che_do)
            for rev, g in goc.items():
                check("I1 co %r: payload giong tung byte %s" % (che_do, rev), moi.get("sha") == g.get("sha") and
                      moi.get("sha"), (moi.get("sha"), g.get("sha")))
                check("I2 co %r: plan y het %s" % (che_do, rev), moi.get("plans") == g.get("plans"))
            check("I3 co %r: prompt khong co truong moi" % (che_do,), not any(
                x in (moi.get("sys0") or "") for x in ("lenh_nguong", "an_cot", "sap_xep", "\"khung\"")),
                  (moi.get("sys0") or "")[-300:])
        cu_bat = chay_probe(os.path.join(tmp, "6d55e3a", "Backend"), "bat")
        for che_do in ("bat", " BAT ", "bong"):
            moi = chay_probe(CAY, che_do)
            check("I4 co %r: plan y het 6d55e3a cung co (khung chua doi hanh vi)" % (che_do,),
                  bool(moi.get("plans")) and moi.get("plans") == cu_bat.get("plans"),
                  [(a, b) for a, b in zip(moi.get("plans") or [], cu_bat.get("plans") or []) if a != b][:2])
            check("I5 co %r: prompt co truong moi" % (che_do,), all(x in (moi.get("sys0") or "") for x in (
                "khai_bao|lenh_nguong", "\"an_cot\"", "\"sap_xep\"", "dang_chay=da_bat_dau")))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # co bat, trong tien trinh: goi_tool_select van loc thong tin LLM bia (hop dong tang 1 qua duong that)
    from app.ai import groq_keys  # noqa: E402
    from app.planner import tool_selector as ts  # noqa: E402

    HANG = []

    async def _fake(payload, timeout=None):
        return {"choices": [{"message": {"content": json.dumps(HANG[0], ensure_ascii=False)}, "finish_reason": "stop"}]}

    groq_keys.chat_async, groq_keys.has_keys = _fake, (lambda: True)
    os.environ["HIEU_CAU_KHUNG"] = "bat"
    try:
        for i, (cau, obj, khong_co) in enumerate((
                ("sản lượng ca 2 hôm qua", LLM_I[0], ("pham_vi",)),
                ("báo khi OEE dưới 1.500", LLM_I[5], ("nguong",)),
                ("truy vết lô 1.234567", LLM_I[12], ("doi_tuong",)),
                ("3 line thấp nhất tháng 9", {"kind": "data", "tool": "san_luong", "args": {}, "khung": {
                    "loai_cau": "data", "sap_xep": {"chieu": "tang", "nguyen_van": "thấp nhất bia"},
                    "hien_thi": {"cot": ["line"], "an_cot": ["line"]}}}, ("sap_xep", "an_cot")))):
            HANG[:] = [obj]
            kq = asyncio.run(ts.goi_tool_select(cau + " #%d" % i, {}, "vi"))
            kh = ts.khung_luot() or kq.get("khung") or {}
            s = json.dumps(kh, ensure_ascii=False)
            check("I6 (PHAI SUA o ca dau = A16) co bat, goi_tool_select %r: khung co, khong con %s" % (cau, khong_co),
                  bool(kh) and not any('"%s"' % x in s for x in khong_co), kh)
    finally:
        os.environ.pop("HIEU_CAU_KHUNG", None)

# ================================================================ J. dot bien
DOT_BIEN = [
    ("bo kiem '1.500' mo ho", "app/planner/hieu_cau.py",
     "so = _cs.so(t) if t and not _SO_MO_HO.fullmatch(t) else None", "so = _cs.so(t) if t else None"),
    ("doc gia_tri LLM cho nguong", "app/planner/hieu_cau.py",
     'nguong.append({"nguyen_van": n, "gia_tri": so})',
     'nguong.append({"nguyen_van": n, "gia_tri": x.get("gia_tri", so)})'),
    ("an_cot khong bo phan tu trung cot", "app/planner/hieu_cau.py",
     "if x not in (cot or [])]", "]"),
    ("ma toan so bo ranh trai (manh '1.234567')", "app/planner/hieu_cau.py",
     'r"(?<![\\w.,])" + re.escape(nv)', 'r"" + re.escape(nv)'),
    ("ma toan so bo so_toi_thieu", "app/planner/hieu_cau.py",
     "sum(c.isdigit() for c in nv) < toi_thieu", "sum(c.isdigit() for c in nv) < 1"),
    ("cua_toi khop chuoi con khong ranh tu", "app/planner/hieu_cau.py",
     'return re.search(r"(?<!\\w)" + re.escape(t) + r"(?!\\w)", c) is not None', "return t in c"),
    ("lenh_nguong giu ca khi loai_cau data", "app/planner/hieu_cau.py",
     'if out["kind"] == "lenh_nguong" else {})', "if True else {})"),
    ("so ca khong doi chieu", "app/planner/hieu_cau.py",
     "return set(_SO_KHOA.findall(g)) == set(_SO_LE.findall(_chuan(nv)))", "return True"),
    ("sap_xep khong can chuoi con", "app/planner/hieu_cau.py",
     'if c not in _chuoi_list(danh_muc) or not nv:\n        return {}\n    return {"chieu": c, "nguyen_van": nv}',
     'if c not in _chuoi_list(danh_muc):\n        return {}\n    return {"chieu": c, "nguyen_van": nv or "x"}'),
    ("khai_bao chuyen qua data (mang phep_tinh)", "app/planner/hieu_cau.py",
     '_KIND_THAY = {"khai_bao": "chat"', '_KIND_THAY = {"khai_bao": "data"'),
    ("dang_chay mo cho san_luong", "app/config/ontology.yaml",
     "dang_chay:     {cong_cu: [lich_san_xuat]", "dang_chay:     {cong_cu: [lich_san_xuat, san_luong]"),
    ("nguon_ton them gia tri bia", "app/config/ontology.yaml",
     "nxt: stock-closing-report}", "nxt: stock-closing-report, kho_ngoai: x}"),
    ("bat ngoai le trong kiem_khung -> None nhung log", "app/planner/hieu_cau.py",
     'out["sap_xep"] = _sap_xep(k.get("sap_xep"), dm.get("sap_xep"), cau_chuan, cau_bo_dau)',
     'out["sap_xep"] = _sap_xep(k.get("sap_xep"), dm.get("sap_xep"), cau_chuan, cau_bo_dau)\n'
     '    if isinstance(k.get("sap_xep"), float): raise ValueError("x")'),
    ("co tat van them prompt khung", "app/planner/tool_selector.py",
     'return v if v in ("bong", "bat") else "tat"', 'return v if v in ("bong", "bat") else "bong"'),
]

if not CON:
    goc_sai = set(SAI_TEN)
    tmp = tempfile.mkdtemp(prefix="sun_b655s1t_db_")
    try:
        for ten, f, cu, moi_txt in DOT_BIEN:
            d = os.path.join(tmp, "cay")
            shutil.rmtree(d, ignore_errors=True)
            shutil.copytree(os.path.join(BACKEND, "app"), os.path.join(d, "app"),
                            ignore=shutil.ignore_patterns("__pycache__"))
            p = os.path.join(d, f)
            txt = open(p, encoding="utf-8").read()
            if txt.count(cu) != 1:
                check("J dot bien %r: mau co dung 1 lan" % ten, False, txt.count(cu))
                continue
            open(p, "w", encoding="utf-8").write(txt.replace(cu, moi_txt))
            env = dict(os.environ)
            env["B655S1T_CAY"] = d
            env["B655S1T_I"] = "1" if "co tat" in ten else ""
            r = subprocess.run([sys.executable, os.path.abspath(__file__)], cwd=BACKEND, capture_output=True,
                               text=True, timeout=900, env=env)
            dong = [x for x in r.stdout.splitlines() if x.startswith("SAI_TEN ")]
            sai_con = set(json.loads(dong[-1][8:])) if dong else None
            moi_sai = (sai_con - goc_sai) if sai_con is not None else set()
            check("J dot bien %r bi bat (ca moi do)" % ten, bool(moi_sai), r.stderr[-300:] if sai_con is None else
                  sorted(sai_con)[:3])
            if moi_sai:
                print("  dot bien %-45s bat boi: %s" % (ten, sorted(moi_sai)[0]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

if CON:
    print("SAI_TEN " + json.dumps(SAI_TEN, ensure_ascii=False))
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))  # BAI 40 SUA 2: dang _SCORE_RES
sys.exit(0 if fails == 0 else 1)
