# -*- coding: utf-8 -*-
"""B65-5 schema (tang 1) — cac truong khung con thieu theo _data/bao_cao/B65-5-bang-go-cong.md muc "Cho schema khung
chua co truong", moi truong mot hop dong (chuoi con, danh muc ontology.khung, khong so tu LLM):
A. pham_vi.ca theo ma ca MES (so ca phai dung so trong cau; "ca dem" khong so -> ca_dem, khong ca_2).
B. sap_xep tang / giam (chieu trong danh muc + nguyen_van chuoi con).
C. loai_cau khai_bao + doi_tuong cua_toi (co tu xung ho ngoi thu nhat, nguyen tu, khong lan "tới" thanh "toi").
D. loai_cau lenh_nguong + co ke_lai / ra_lenh; nguong doc tu DOAN THAT trong cau, khong doc so LLM.
E. hien_thi.an_cot (danh muc cot; vua hien vua an -> bo khoi an_cot).
F. pham_vi.dang_chay (lich_san_xuat; doi chieu views_service _RUNNING_RE + "Bắt đầu thực tế"; ghi chu ontology sai da sua).
G. pham_vi.nguon_ton / nguon_nhu_cau (doi chieu supply_service: line / supplier / closing report, shipping).
H. doi_tuong nhan / lo / serial: ma toan so chi khi tron mot cum so nguoi dung go, >= so_toi_thieu chu so.
I. Co HIEU_CAU_KHUNG thieu / tat -> payload giong TUNG BYTE ban goc f283844 (sha, git archive vao mkdtemp, tien trinh
   con) + plan y het; co bat -> prompt co truong moi.
J. Dot bien (ban sao mkdtemp) -> moi cai lam do it nhat mot ca.
LLM gia, 0 Groq / MES / DB. Chay: python tests/test_b65_5_schema.py (tu Backend)."""
import asyncio
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CAY = os.environ.get("B65_5_CAY") or BACKEND
ROOT = os.environ.get("B65_5_ROOT") or os.path.abspath(os.path.join(BACKEND, ".."))
DOT_BIEN_CON = bool(os.environ.get("B65_5_CAY"))
GOC = "f283844"
sys.path.insert(0, CAY)
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false",
                   "TRA_KHO_CHAT": ""})
os.environ.pop("HIEU_CAU_KHUNG", None)
import logging  # noqa: E402

logging.disable(logging.CRITICAL)
from app.planner import hieu_cau as hc  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:300])


def kk(khung, cau, tool="san_luong", args=None, **them):
    obj = {"kind": "data", "tool": tool, "args": args or {}, "khung": khung}
    obj.update(them)
    return hc.kiem_khung(obj, cau, {}) or {}


def pv(khoa, gia_tri, nv, cau, tool="san_luong"):
    return kk({"loai_cau": "data", "pham_vi": {khoa: {"gia_tri": gia_tri, "nguyen_van": nv}}}, cau, tool).get(
        "pham_vi", {}).get(khoa)


def dt(ds, cau, tool="truy_vet"):
    return kk({"loai_cau": "data", "doi_tuong": ds}, cau, tool).get("doi_tuong", [])


# ================================================================ A. ca
C = "sản lượng ca 2 hôm qua"
check("A1 ca_2 'ca 2' -> giu", pv("ca", "ca_2", "ca 2", C) == {"gia_tri": "ca_2", "nguyen_van": "ca 2"}, pv("ca", "ca_2", "ca 2", C))
check("A2 LLM doi ca 2 thanh ca_3 -> bo", pv("ca", "ca_3", "ca 2", C) is None, pv("ca", "ca_3", "ca 2", C))
check("A3 'ca đêm' gan ca_2 (so khong co trong cau) -> bo",
      pv("ca", "ca_2", "ca đêm", "sản lượng ca đêm hôm qua") is None)
check("A4 'ca đêm' -> ca_dem (chua quy ra ma) giu", (pv("ca", "ca_dem", "ca đêm", "sản lượng ca đêm hôm qua") or {}).get(
    "gia_tri") == "ca_dem")
check("A5 'ca 2 12h' -> ca_2_12h giu, ca_1_12h bo",
      pv("ca", "ca_2_12h", "ca 2 12h", "oee ca 2 12h hôm qua", "oee") is not None
      and pv("ca", "ca_1_12h", "ca 2 12h", "oee ca 2 12h hôm qua", "oee") is None)
check("A6 '2조' (ko) -> ca_2 giu", pv("ca", "ca_2", "2조", "어제 2조 생산량") is not None)
check("A7 cong cu khong co trong cong_cu cua ca (tra_kho) -> bo", pv("ca", "ca_2", "ca 2", C, "tra_kho") is None)
check("A8 gia_tri la ma MES (D001002) thay khoa danh muc -> bo", pv("ca", "D001002", "ca 2", C) is None)
check("A9 nguyen_van khong phai chuoi con -> bo", pv("ca", "ca_3", "ca 3", C) is None)
check("A10 nguyen_van keo so khac vao ('tháng 9 ca 2') -> bo (khong chac)",
      pv("ca", "ca_2", "tháng 9 ca 2", "sản lượng tháng 9 ca 2") is None)
check("A11 'tăng ca' -> tang_ca giu; 'ca 3' gan tang_ca -> bo",
      pv("ca", "tang_ca", "tăng ca", "sản lượng tăng ca hôm qua") is not None
      and pv("ca", "tang_ca", "ca 3", "sản lượng ca 3 hôm qua") is None)
check("A12 ca 8h khong so ('ca 2' khong thanh 'ca 12h' -> ca_1_12h)",
      pv("ca", "ca_1_12h", "ca 12h", "sản lượng ca 12h") is None)

# ================================================================ B. sap_xep
def sx(v, cau):
    return kk({"loai_cau": "data", "sap_xep": v}, cau).get("sap_xep")


check("B1 tang + 'thấp nhất' -> giu", sx({"chieu": "tang", "nguyen_van": "thấp nhất"}, "3 line thấp nhất tháng 9")
      == {"chieu": "tang", "nguyen_van": "thấp nhất"})
check("B2 giam + 'cao nhất' -> giu, GIAM chu hoa -> giam",
      (sx({"chieu": " GIAM ", "nguyen_van": "cao nhất"}, "top 3 line cao nhất") or {}).get("chieu") == "giam")
check("B3 chieu ngoai danh muc (asc) -> bo", sx({"chieu": "asc", "nguyen_van": "thấp nhất"}, "3 line thấp nhất") is None)
check("B4 thieu nguyen_van -> bo", sx({"chieu": "tang"}, "3 line thấp nhất") is None)
check("B5 nguyen_van khong co trong cau -> bo", sx({"chieu": "tang", "nguyen_van": "ít nhất"}, "3 line thấp nhất") is None)
check("B6 kieu sai (list / so) -> bo, khong nem loi", sx(["tang"], "x thấp nhất") is None
      and sx({"chieu": 1, "nguyen_van": "thấp nhất"}, "x thấp nhất") is None)
check("B7 'bottom 5' -> tang giu", sx({"chieu": "tang", "nguyen_van": "bottom"}, "bottom 5 lines by output") is not None)

# ================================================================ C. khai_bao + cua_toi
r = kk({"loai_cau": "khai_bao", "doi_tuong": [{"nguyen_van": "line của tôi", "loai": "cua_toi"}]},
       "line của tôi là CAS01")
check("C1 loai_cau khai_bao -> kind khai_bao + doi_tuong cua_toi",
      r.get("kind") == "khai_bao" and r.get("doi_tuong") == [{"nguyen_van": "line của tôi", "loai": "cua_toi"}], r)
check("C2 kiem_yeu_cau (duong cu) van tu choi khai_bao / lenh_nguong",
      hc.kiem_yeu_cau({"kind": "khai_bao"}, "x") is None and hc.kiem_yeu_cau({"kind": "lenh_nguong"}, "x") is None)
check("C3 'KHAI_BAO ' chu hoa / cach -> khai_bao", kk({"loai_cau": "KHAI_BAO "}, "tôi phụ trách line 3").get("kind") == "khai_bao")
check("C4 loai_cau la khac -> None", hc.kiem_khung({"kind": "data", "khung": {"loai_cau": "dat_lich"}}, "x", {}) is None)
check("C5 cua_toi khong co tu xung ho ('line của anh') -> bo",
      dt([{"nguyen_van": "line của anh", "loai": "cua_toi"}], "line của anh là gì") == [])
check("C6 cau khong dau 'line cua toi' -> giu",
      len(dt([{"nguyen_van": "line cua toi", "loai": "cua_toi"}], "line cua toi la CAS01")) == 1)
check("C7 'tới' co dau khong thanh 'toi' -> bo",
      dt([{"nguyen_van": "line tới", "loai": "cua_toi"}], "line tới hạn bảo trì") == [])
check("C8 '내 라인' giu; '제품' (제 dinh chu) -> bo",
      len(dt([{"nguyen_van": "내 라인", "loai": "cua_toi"}], "내 라인 생산량")) == 1
      and dt([{"nguyen_van": "제품", "loai": "cua_toi"}], "제품 생산량") == [])
r = kk({"loai_cau": "khai_bao"}, "tôi theo dõi mục tiêu 95% thì còn thiếu bao nhiêu",
       phep_tinh={"loai": "con_thieu_ke_hoach", "muc_tieu": 95})
r2 = kk({"loai_cau": "data"}, "tôi theo dõi mục tiêu 95% thì còn thiếu bao nhiêu",
        phep_tinh={"loai": "con_thieu_ke_hoach", "muc_tieu": 95})
check("C9 khai_bao kiem nhu chat: khong mang phep_tinh (cung JSON loai_cau data thi giu)",
      r.get("kind") == "khai_bao" and "phep_tinh" not in r and "phep_tinh" in r2, (r, r2))
_goc_onto = hc._khung_ontology
try:
    hc._khung_ontology = lambda: {k: v for k, v in _goc_onto().items() if k != "loai_cau_them"}
    check("C10 ontology khong liet ke loai_cau_them -> khai_bao bi tu choi (danh muc la ontology)",
          hc.kiem_khung({"kind": "data", "khung": {"loai_cau": "khai_bao"}}, "tôi phụ trách line 3", {}) is None)
    hc._khung_ontology = lambda: {k: v for k, v in _goc_onto().items() if k != "doi_tuong_toan_so"}
    check("C11 ontology khong co doi_tuong_toan_so -> ma lo toan so bo (luat cu)",
          dt([{"nguyen_van": "2410150001", "loai": "lo"}], "truy vết lô 2410150001") == [])
finally:
    hc._khung_ontology = _goc_onto

# ================================================================ D. lenh_nguong
CN = "báo khi OEE dưới 80%"


def ln(v, cau=CN, loai="lenh_nguong"):
    return kk({"loai_cau": loai, "lenh_nguong": v}, cau, "oee")


r = ln({"che_do": "ra_lenh", "nguyen_van": "báo khi", "nguong": [{"nguyen_van": "80%", "gia_tri": 99}]})
check("D1 ra_lenh + nguong '80%' -> gia_tri 80 tu cau (bo 99 cua LLM)",
      r.get("kind") == "lenh_nguong" and r.get("lenh_nguong") == {
          "che_do": "ra_lenh", "nguyen_van": "báo khi", "nguong": [{"nguyen_van": "80%", "gia_tri": 80.0}]}, r)
r = ln({"che_do": "ra_lenh", "nguyen_van": "báo khi", "nguong": [{"nguyen_van": "90%"}, {"nguyen_van": "dưới"},
                                                                  "80", {"gia_tri": 80}]})
check("D2 nguong khong co trong cau / khong so / sai kieu -> bo phan tu, giu co",
      r.get("lenh_nguong") == {"che_do": "ra_lenh", "nguyen_van": "báo khi"}, r)
check("D3 che_do ngoai danh muc -> bo ca truong",
      "lenh_nguong" not in ln({"che_do": "dat", "nguyen_van": "báo khi"}))
check("D4 thieu nguyen_van co -> bo", "lenh_nguong" not in ln({"che_do": "ra_lenh"}))
check("D5 loai_cau data mang lenh_nguong -> bo (co chi cho cau lenh_nguong)",
      "lenh_nguong" not in ln({"che_do": "ra_lenh", "nguyen_van": "báo khi"}, loai="data"))
r = ln({"che_do": "ke_lai", "nguyen_van": "sếp đặt ngưỡng", "nguong": [{"nguyen_van": "1.500"}]},
       "hôm qua sếp đặt ngưỡng 1.500 cái mỗi ca")
check("D6 ke_lai giu; nguong '1.500' (nghin VN hay 1,5 EN?) khong chac -> bo phan tu",
      r.get("lenh_nguong") == {"che_do": "ke_lai", "nguyen_van": "sếp đặt ngưỡng"}, r)
r = ln({"che_do": "ke_lai", "nguyen_van": "sếp đặt ngưỡng", "nguong": [{"nguyen_van": "1500"}, {"nguyen_van": "95,5%"}]},
       "hôm qua sếp đặt ngưỡng 1500 cái và 95,5% mỗi ca")
check("D6b '1500' -> 1500, '95,5%' -> 95.5", (r.get("lenh_nguong") or {}).get("nguong") == [
    {"nguyen_van": "1500", "gia_tri": 1500.0}, {"nguyen_van": "95,5%", "gia_tri": 95.5}], r)
r = kk({"loai_cau": "lenh_nguong"}, CN, "oee", phep_tinh={"loai": "so_muc_tieu", "chi_so": "oee", "muc_tieu": 85})
check("D7 lenh_nguong: phep_tinh.muc_tieu khong co trong cau van bo (hop dong cu)", "phep_tinh" not in r, r)

# ================================================================ E. an_cot
def ht(v, cau="sản lượng theo line bỏ cột model"):
    return kk({"loai_cau": "data", "hien_thi": v}, cau).get("hien_thi", {})


check("E1 an_cot model giu", ht({"an_cot": ["model"]}) == {"an_cot": ["model"]}, ht({"an_cot": ["model"]}))
check("E2 vua cot vua an_cot -> bo khoi an_cot", ht({"cot": ["line"], "an_cot": ["model", "line"]})
      == {"cot": ["line"], "an_cot": ["model"]}, ht({"cot": ["line"], "an_cot": ["model", "line"]}))
check("E3 khoa la / sai kieu -> bo", ht({"an_cot": ["cot_bia", 5]}) == {} and ht({"an_cot": "model"}) == {})

# ================================================================ F. dang_chay
CD = "PO đang chạy hôm qua"
check("F1 lich_san_xuat + 'đang chạy' -> da_bat_dau",
      pv("dang_chay", "da_bat_dau", "đang chạy", CD, "lich_san_xuat") == {"gia_tri": "da_bat_dau", "nguyen_van": "đang chạy"})
check("F2 cong cu khac (san_luong) -> bo", pv("dang_chay", "da_bat_dau", "đang chạy", CD, "san_luong") is None)
check("F3 gia_tri la (in_process) -> bo", pv("dang_chay", "in_process", "đang chạy", CD, "lich_san_xuat") is None)
check("F4 cau khong dau 'dang chay' -> giu", pv("dang_chay", "da_bat_dau", "dang chay", "po dang chay", "lich_san_xuat") is not None)
onto = open(os.path.join(CAY, "app", "config", "ontology.yaml"), encoding="utf-8").read()
vs = open(os.path.join(CAY, "app", "adapters", "views_service.py"), encoding="utf-8").read()
check("F5 ontology bo ghi chu sai 'dang chay khong phai bo loc o adapter nao -> khong co trong pham_vi'",
      "phai bo loc o adapter nao -> khong co trong pham_vi" not in onto and "\"dang chay\" LA bo loc o adapter" in onto)
# BAI 56 v5: khoa cot ky thuat — "Bắt đầu thực tế" -> actual_start (nhan vi/en/ko o columns.NHAN)
check("F6 doi chieu views_service: _RUNNING_RE loc actual_start (gia tri da_bat_dau = actualStartTime)",
      "if _RUNNING_RE.search(raw_query or \"\"):\n            rows = [x for x in rows if x[\"actual_start\"]]" in vs
      and "_local_ts(r.get(\"actualStartTime\"))" in vs)

# ================================================================ G. ton kho
check("G1 ton_kho tren_line / ncc / nxt giu",
      all(pv("nguon_ton", g, n, c, "ton_kho") for g, n, c in (
          ("tren_line", "trên line", "tồn trên line tháng 9"), ("ncc", "nhà cung cấp", "tồn ở nhà cung cấp tháng 9"),
          ("nxt", "nhập xuất tồn", "nhập xuất tồn tháng 9"))))
check("G2 ton_kho + giao_hang (khoa nguon_nhu_cau) / cong cu sai -> bo",
      pv("nguon_ton", "giao_hang", "giao hàng", "tồn giao hàng", "ton_kho") is None
      and pv("nguon_ton", "tren_line", "trên line", "tồn trên line", "can_doi_vat_tu") is None)
check("G3 can_doi_vat_tu / nhu_cau + giao_hang giu; ton_kho -> bo",
      pv("nguon_nhu_cau", "giao_hang", "giao cho khách", "đủ hàng giao cho khách không", "can_doi_vat_tu")
      and pv("nguon_nhu_cau", "giao_hang", "giao hàng", "nhu cầu giao hàng tháng 10", "nhu_cau")
      and pv("nguon_nhu_cau", "giao_hang", "giao hàng", "tồn giao hàng", "ton_kho") is None)
ss = open(os.path.join(CAY, "app", "adapters", "supply_service.py"), encoding="utf-8").read()
check("G4 doi chieu supply_service: line-stock-report searchType line, supplier-stock-report, stock-closing-report, shipping",
      all(x in ss for x in ('"/line-stock-report/search", {**common, "month": month, "searchType": "line"}',
                            '"/supplier-stock-report/search"', '"/stock-closing-report/search"',
                            '"/shipping/search-v2"', "if self._stock_inout(raw):")))

# ================================================================ H. nhan / lo / serial
CL = "truy vết lô 2410150001 máy 50153"
check("H1 lo toan so 10 chu so la tron cum trong cau -> giu; may toan so van bo",
      dt([{"nguyen_van": "2410150001", "loai": "lo"}, {"nguyen_van": "50153", "loai": "may"}], CL)
      == [{"nguyen_van": "2410150001", "loai": "lo"}], dt([{"nguyen_van": "2410150001", "loai": "lo"}], CL))
check("H2 lo 4 chu so (< so_toi_thieu) -> bo", dt([{"nguyen_van": "1234", "loai": "lo"}], "lô 1234 đi đâu") == [])
check("H3 lo khong co trong cau (so bia) -> bo", dt([{"nguyen_van": "2410150009", "loai": "lo"}], CL) == [])
check("H4 lo la manh cua so co dau cham ('234567' trong '1.234567') -> bo",
      dt([{"nguyen_van": "234567", "loai": "lo"}], "nhập 1.234567 cái lô") == [])
check("H5 lo co gach '2410-0001' giu; '1,234,567' (so luong) bo",
      len(dt([{"nguyen_van": "2410-0001", "loai": "lo"}], "lô 2410-0001 ở đâu")) == 1
      and dt([{"nguyen_van": "1,234,567", "loai": "lo"}], "lô 1,234,567") == [])
check("H6 serial chu+so (SN12345) giu nhu ma thuong; nhan toan so 6 chu so giu",
      len(dt([{"nguyen_van": "SN12345", "loai": "serial"}], "serial SN12345")) == 1
      and len(dt([{"nguyen_van": "100245", "loai": "nhan"}], "nhãn 100245 quét ở trạm nào")) == 1)
check("H7 manh cuoi cua so dai ('0153' trong '50153') -> bo", dt([{"nguyen_van": "10153", "loai": "lo"}],
                                                                  "lô 410153 xuất chưa") == [])
check("H8 lo toan so trong cum so lien dau cach ('50 153' -> '153 00' khong tron cum) -> bo",
      dt([{"nguyen_van": "15300", "loai": "lo"}], "lô 15300.5") == [])

# ================================================================ S. BAI 40 SUA (tester e9da1e9)
# 1. ca: loai ca dung voi cach noi
check("S1 'ca 2' (khong noi 12h) gan ca_2_12h -> bo", pv("ca", "ca_2_12h", "ca 2", C) is None)
check("S2 'ca 2 12h' gan ca_2 (8h) -> bo", pv("ca", "ca_2", "ca 2 12h", "sản lượng ca 2 12h hôm qua") is None)
check("S3 'ca đêm' gan tang_ca / ca_ngay -> bo", pv("ca", "tang_ca", "ca đêm", "sản lượng ca đêm hôm qua") is None
      and pv("ca", "ca_ngay", "ca đêm", "sản lượng ca đêm hôm qua") is None)
check("S4 nguyen_van khong co chu ca ('line 3') gan ca_3 -> bo", pv("ca", "ca_3", "line 3", "sản lượng ca 2 line 3") is None)
check("S5 'shift 1 12h' -> ca_1_12h giu", pv("ca", "ca_1_12h", "shift 1 12h", "output shift 1 12h yesterday") is not None)
# 2. sap_xep: cum chi huong dung chieu
check("S6 giam + 'line' (khong chi huong) -> bo", sx({"chieu": "giam", "nguyen_van": "line"}, "5 line sản lượng") is None)
check("S7 tang + 'cao nhất' (nguoc huong) -> bo", sx({"chieu": "tang", "nguyen_van": "cao nhất"}, "3 line cao nhất") is None)
check("S8 giam + 'top cao nhất' giu; 'top thấp nhất' (hai chieu) -> bo",
      sx({"chieu": "giam", "nguyen_van": "top 3 cao nhất"}, "top 3 cao nhất tháng 9") is not None
      and sx({"chieu": "giam", "nguyen_van": "top 3 thấp nhất"}, "top 3 thấp nhất tháng 9") is None)
check("S9 '가장 높은' (ko) -> giam giu", sx({"chieu": "giam", "nguyen_van": "가장 높은"}, "가장 높은 라인 3개") is not None)
# 3. cua_toi
check("S10 'to' (en, cau khong dau) khong la 'tớ'", dt([{"nguyen_van": "to CAS01", "loai": "cua_toi"}],
                                                    "send report to CAS01") == [])
check("S11 'Minh' trong cau co dau khong la 'mình'", dt([{"nguyen_van": "của anh Minh", "loai": "cua_toi"}],
                                                       "báo cáo line của anh Minh") == [])
check("S12 cau khong dau 'line cua minh' -> giu", len(dt([{"nguyen_van": "line cua minh", "loai": "cua_toi"}],
                                                          "line cua minh hom qua")) == 1)
# 4. lenh_nguong: dung mot cum so
def gtn(cau, n):
    r = ln({"che_do": "ra_lenh", "nguyen_van": cau, "nguong": [{"nguyen_van": n}]}, cau)
    return [x.get("gia_tri") for x in (r.get("lenh_nguong") or {}).get("nguong") or []]


check("S13 'line 2 OEE dưới 80%' -> 80", gtn("báo khi line 2 OEE dưới 80%", "line 2 OEE dưới 80%") == [80.0],
      gtn("báo khi line 2 OEE dưới 80%", "line 2 OEE dưới 80%"))
check("S14 '80 90' -> bo", gtn("báo khi OEE dưới 80 90", "80 90") == [], gtn("báo khi OEE dưới 80 90", "80 90"))
check("S14b hai cum deu sau tu so sanh ('dưới 80 hoặc dưới 90') -> bo",
      gtn("báo khi dưới 80 hoặc dưới 90", "dưới 80 hoặc dưới 90") == [])
check("S15 '1,500' mo ho -> bo; '1 500' -> 1500", gtn("báo khi dưới 1,500 cái", "1,500") == []
      and gtn("báo khi dưới 1 500 cái", "1 500") == [1500.0])
check("S16 ko '80% 미만' (tu so sanh sau) -> 80", gtn("라인 2 OEE 80% 미만이면 알려줘", "라인 2 OEE 80% 미만") == [80.0],
      gtn("라인 2 OEE 80% 미만이면 알려줘", "라인 2 OEE 80% 미만"))
# 5. ma toan so: gach la ranh, ngay khong la ma
check("S17 manh '24100' cua '24100-00012' -> bo; ca ma giu",
      dt([{"nguyen_van": "24100", "loai": "lo"}], "lô 24100-00012") == []
      and len(dt([{"nguyen_van": "24100-00012", "loai": "lo"}], "lô 24100-00012")) == 1)
check("S18 manh '12345' cua '12345-A' -> bo", dt([{"nguyen_van": "12345", "loai": "lo"}], "lô 12345-A") == [])
check("S19 'lô ngày 2024-10-21' -> bo", dt([{"nguyen_van": "2024-10-21", "loai": "lo"}], "lô ngày 2024-10-21") == [])

# ================================================================ T. BAI 40 SUA 2 (tester2 ae16ce2): nghia tren CA CAU
# 2. ca: cau noi 12h, nv ngan "ca 2" -> khong thanh ca 8h; "đến 12h" la moc gio
for nv, cau in (("ca 2", "sản lượng ca 2 12h hôm qua"), ("shift 2", "shift 2 12-hour output yesterday"),
                ("2조", "2조 12시간 생산량")):
    check("T1 %r noi 12h, nv %r -> ca_2 bo" % (cau, nv), pv("ca", "ca_2", nv, cau) is None, pv("ca", "ca_2", nv, cau))
for nv, cau in (("ca 1", "sản lượng ca 1 đến 12h"), ("ca 1", "sản lượng ca 1 hôm nay 8h-12h"),
                ("ca 2", "sản lượng ca 2 hôm qua")):
    check("T2 %r (12h la moc gio / khong 12h) -> ca giu" % cau, pv("ca", nv.replace(" ", "_"), nv, cau) is not None,
          pv("ca", nv.replace(" ", "_"), nv, cau))
# 3. "주간" = hang tuan, "2교대" = che do ca
check("T3 '이번 주간 생산량' + ca_ngay '주간' -> bo", pv("ca", "ca_ngay", "주간", "이번 주간 생산량") is None)
check("T4 '주간조 생산량' -> ca_ngay giu", pv("ca", "ca_ngay", "주간조", "주간조 생산량") is not None)
check("T5 '2교대' / '3교대' -> bo", pv("ca", "ca_2", "2교대", "2교대 생산량") is None
      and pv("ca", "ca_3", "3교대", "3교대 근무 생산량") is None)
check("T6 '2조' van -> ca_2", pv("ca", "ca_2", "2조", "어제 2조 생산량") is not None)
# 4. sap_xep: nv trung tinh "top" khong di nguoc cau; "at least" / "most recent" / "không cao nhất" khong la huong
for c, nv, cau, giu in (("giam", "top", "top 3 line thấp nhất", False), ("giam", "top", "top 5 lowest lines", False),
                        ("tang", "thấp nhất", "top 3 line thấp nhất", True), ("giam", "Top", "Top 5 model", True),
                        ("tang", "least", "line with at least 100 defects", False),
                        ("giam", "most", "most recent output", False),
                        ("giam", "cao nhất", "line OEE không cao nhất", False),
                        ("giam", "높은순", "OEE 높은순 라인", True), ("tang", "적은순", "불량 적은순", True),
                        # nv phai tu noi huong (cau dung huong chua du) / nv co cum chieu nguoc (ke ca cum yeu "top")
                        ("giam", "line", "3 line cao nhất", False), ("tang", "top 3 thấp nhất", "top 3 thấp nhất", False)):
    r = sx({"chieu": c, "nguyen_van": nv}, cau)
    check("T7 sap_xep %s %r trong %r -> %s" % (c, nv, cau, "giu" if giu else "bo"), bool(r) == giu, r)
# 5-7. lenh_nguong
for cau, nv, mong in (("báo khi OEE line 2 dưới mức 80%", "OEE line 2 dưới mức 80%", [80.0]),
                      ("báo khi OEE line 2 thấp hơn ngưỡng 80%", "OEE line 2 thấp hơn ngưỡng 80%", [80.0]),
                      ("alert if OEE of line 2 below the 80% target", "line 2 below the 80% target", [80.0]),
                      ("bao khi OEE line 2 qua muc 80%", "line 2 qua muc 80%", [80.0]),
                      ("báo khi OEE line 3 100% trở xuống", "line 3 100%", []),
                      ("báo khi line 1 100 cái trở xuống", "line 1 100 cái", []),
                      ("báo khi sản lượng dưới 1 500", "1 500", [1500.0]),
                      ("생산량 1 500 미만", "1 500", [1500.0]),
                      ("báo khi sản lượng dưới 2k", "2k", []), ("báo khi sản lượng dưới 1.5k", "1.5k", []),
                      ("báo khi sản lượng dưới 2 nghìn", "2 nghìn", []), ("báo khi tồn dưới 1 triệu", "1 triệu", []),
                      ("alert when output under 2 million", "2 million", []), ("생산량 1천 미만이면", "1천", []),
                      ("báo khi nhiệt độ dưới -5", "-5", []), ("báo khi dưới 1500 cái", "dưới 1500 cái", [1500.0]),
                      ("báo khi OEE dưới 80 %", "dưới 80 %", [80.0])):
    check("T8 nguong %r nv %r -> %s" % (cau, nv, mong), gtn(cau, nv) == mong, gtn(cau, nv))
# 8. ma toan so: gach dai / "/" / ":" la ranh; dd-mm-yyyy la ngay
for nv, cau, giu in (("12345", "truy vết lô 12345–6", False), ("12345", "truy vết lô 12345—A", False),
                     ("12345", "truy vết lô 12345/6", False), ("12345", "truy vết lô 12345:6", False),
                     ("21-10-2024", "truy vết lô ngày 21-10-2024", False), ("32-10-2024", "lô 32-10-2024", True),
                     ("12345", "truy vết lô 12345", True)):
    r = dt([{"nguyen_van": nv, "loai": "lo"}], cau)
    check("T9 lo %r trong %r -> %s" % (nv, cau, "giu" if giu else "bo"), bool(r) == giu, r)
# NEN: cua_toi cau khong dau
for nv, cau, giu in (("minh", "line cua anh minh", False), ("toi", "san luong ca toi", False),
                     ("toi", "line cua toi", True), ("line cua minh", "line cua minh hom qua", True)):
    r = kk({"loai_cau": "khai_bao", "doi_tuong": [{"loai": "cua_toi", "nguyen_van": nv}]}, cau).get("doi_tuong")
    check("T10 cua_toi %r trong %r -> %s" % (nv, cau, "giu" if giu else "bo"), bool(r) == giu, r)

# ================================================================ U. BAI 40 SUA 3 (tester3 02cbba0): nv NEO vao cau goc
# nguong: cum so tach tren CA CAU; nv cat cut -> bo; nv khong canh tu so sanh khi cau co cum canh tu so sanh -> bo
for cau, nv in (("dưới 2 nghìn cái", "dưới 2"), ("below 2 thousand units", "below 2"), ("dưới 2,5 triệu", "dưới 2,5"),
                ("sản lượng dưới 1 500 cái", "dưới 1"), ("1 500 미만", "500 미만"), ("dưới 80.000 cái", "dưới 80"),
                ("OEE line 2 dưới 80%", "line 2"), ("alert when line 2 is below 80%", "line 2"),
                ("OEE ca 3 dưới 80%", "ca 3"), ("dưới – 5", "dưới – 5")):
    check("U1 %r nv %r -> bo" % (cau, nv), gtn(cau, nv) == [], gtn(cau, nv))
for cau, nv, v in (("OEE line 2 dưới 80%", "80%", 80.0), ("sản lượng dưới 1 500 cái", "dưới 1 500", 1500.0),
                   ("line 3 dưới 100%", "line 3 dưới 100%", 100.0), ("line 2 OEE<80%", "OEE<80%", 80.0),
                   ("báo khi dưới 80% và trên 90%", "trên 90%", 90.0),
                   ("sản lượng line 2 500 cái, báo khi dưới 1 500", "dưới 1 500", 1500.0),
                   ("hôm qua sếp đặt ngưỡng 1500 cái", "1500", 1500.0)):
    check("U2 %r nv %r -> %s" % (cau, nv, v), gtn(cau, nv) == [v], gtn(cau, nv))
# nv lap lai trong cau: moi vi tri phai cho cung mot so
check("U3 nv 'dưới 2' lap ('dưới 2% ... dưới 2 nghìn') -> bo", gtn("dưới 2% hoặc dưới 2 nghìn cái", "dưới 2") == [],
      gtn("dưới 2% hoặc dưới 2 nghìn cái", "dưới 2"))
# cua_toi: ten / moc xet tai vi tri tu xung ho trong nv, khong khap cau
for nv, cau in (("line cua toi", "san luong line cua toi tuan toi"), ("line cua toi", "ke hoach line cua toi thang toi"),
                ("line cua minh", "san luong line cua minh, anh minh hoi")):
    check("U4 %r trong %r -> giu" % (nv, cau), len(dt([{"nguyen_van": nv, "loai": "cua_toi"}], cau, "san_luong")) == 1,
          dt([{"nguyen_van": nv, "loai": "cua_toi"}], cau, "san_luong"))
check("U5 'toi' sau 'tuan' van bo", dt([{"nguyen_van": "toi", "loai": "cua_toi"}], "san luong tuan toi",
                                         "san_luong") == [])
# ma toan so: gach co khoang trang van la ranh; moi vi tri cua nv phai tron cum
for nv, cau in (("24100", "lô 24100 - 00012"), ("00012", "lô 24100 - 00012"), ("24100", "lô 24100 /00012"),
                ("24100", "lô 24100 đi đâu, lô 24100-7 nữa")):
    check("U6 manh %r trong %r -> bo" % (nv, cau), dt([{"nguyen_van": nv, "loai": "lo"}], cau) == [],
          dt([{"nguyen_van": nv, "loai": "lo"}], cau))
check("U7 '24100' tron cum, lap hai lan -> giu", len(dt([{"nguyen_van": "24100", "loai": "lo"}],
                                                        "lô 24100 đi đâu, lô 24100 nữa")) == 1)

# ================================================================ V. BAI 40 SUA 4 (tester4 d193451)
# C: MOT luat tu so sanh, xet tai vi tri tung cum tren cau — nv co hai cum canh tu so sanh (trong hay ngoai nv) -> bo
for cau, nv in (("OEE dưới 80% hoặc trên 95%", "80% hoặc trên 95%"), ("line 2 dưới 80%, line 3 dưới 70%", "80%, line 3 dưới 70%"),
                ("OEE 80% 미만 또는 95% 초과", "80% 미만 또는 95%"), ("OEE 80 90", "80 90"), ("dưới 80 90", "80 90")):
    check("V1 %r nv %r -> bo" % (cau, nv), gtn(cau, nv) == [], gtn(cau, nv))
for cau, nv, v in (("dưới 80% line 2", "80% line 2", 80.0), ("OEE 80% 미만 또는 95% 초과", "80% 미만", 80.0),
                   ("OEE dưới 80% hoặc trên 95%", "trên 95%", 95.0)):
    check("V2 %r nv %r -> %s" % (cau, nv, v), gtn(cau, nv) == [v], gtn(cau, nv))
# L: nv lap, cac vi tri khac don vi (80 / 80%) -> bo; cung don vi -> giu
check("V3 'dưới 80' khop 'dưới 80' va 'dưới 80%' -> bo", gtn("dưới 80 line 1 rồi dưới 80% line 2", "dưới 80") == [],
      gtn("dưới 80 line 1 rồi dưới 80% line 2", "dưới 80"))
check("V3b 'dưới 80%' lap hai lan -> 80", gtn("dưới 80% line 1 rồi dưới 80% line 2", "dưới 80%") == [80.0],
      gtn("dưới 80% line 1 rồi dưới 80% line 2", "dưới 80%"))
# H: "tr" / "tr." = triệu (S1 chot)
for cau, nv in (("dưới 2.5 tr cái", "dưới 2.5"), ("dưới 2,5tr", "dưới 2,5"), ("dưới 3 tr. cái", "dưới 3")):
    check("V4 %r nv %r -> bo (don vi nhan)" % (cau, nv), gtn(cau, nv) == [], gtn(cau, nv))
check("V4b 'trên 3 trạm' khong la don vi -> 3", gtn("báo khi trên 3 trạm dừng", "trên 3") == [3.0],
      gtn("báo khi trên 3 trạm dừng", "trên 3"))
# Dau ngan cach: mot dinh nghia (_GACH / _RANH_MA) cho ma va nguong
for cau, nv in (("dưới 80 90", "dưới 80"), ("OEE 80 90 미만", "90 미만"), ("dưới 80% 90%", "dưới 80%")):
    check("V1b %r nv %r: cum canh sat cum so khac -> mo ho -> bo" % (cau, nv), gtn(cau, nv) == [], gtn(cau, nv))
check("V1c 'line 2 dưới 80%' (2 khong sat 80) -> 80", gtn("line 2 dưới 80%", "line 2 dưới 80%") == [80.0],
      gtn("line 2 dưới 80%", "line 2 dưới 80%"))
check("V5 'OEE: 80%' (':' khong la dau am) -> 80", gtn("OEE: 80%", "80%") == [80.0], gtn("OEE: 80%", "80%"))
for nv, cau in (("24100", "lô 24100−00012"), ("24100", "lô 24100 − 00012")):
    check("V6 manh %r trong %r (dau tru unicode) -> bo" % (nv, cau), dt([{"nguyen_van": nv, "loai": "lo"}], cau) == [],
          dt([{"nguyen_van": nv, "loai": "lo"}], cau))
# W (BAI 40 SUA 4 bo sung): cum 2 am tiet tieng Han khop dau eojeol, duoi la chuoi tro tu (ontology.khung.tro_tu_han)


def ck(cum, cau):
    return (hc.kiem_yeu_cau({"kind": "data", "cum_ky_nguyen_van": cum}, cau, {}) or {}).get("cum_ky_nguyen_van")


for cum, cau, kv in (
        ("어제", "어제는 생산량 알려줘", "어제"), ("오늘", "오늘은 불량 몇 개?", "오늘"), ("지난주", "지난주에 OEE", "지난주"),
        ("어제", "어제부터는 불량", "어제"), ("오늘", "오늘의 OEE", "오늘"), ("어제", "어제 생산량", "어제"),
        ("생산", "생산량 알려줘", None), ("산량", "생산량 알려줘", None), ("라인", "라인별 생산량", None),
        ("어제", "그어제는 생산량", None), ("어제", "어제는요", "어제"), ("어제", "어제는x 생산량", None),
        ("hôm qua", "sản lượng hôm qua", "hôm qua"), ("t9", "sản lượng t9 nhé", "t9"), ("t9", "sản lượng t9x", None),
        ("q3", "output Q3 please", "Q3"), ("q3", "output Q3x please", None), ("ca", "sản lượng cả ngày", None)):
    check("W %r trong %r -> %r" % (cum, cau, kv), ck(cum, cau) == kv, ck(cum, cau))
# R: tuyen tinh — cau 60k ky tu < 0,5 s (bo nay trong TUAN_TU cua run_all); bo qua khi chay ban dot bien
if not DOT_BIEN_CON:
    import time  # noqa: E402

    def gtn_l(cau, n):
        # lenh_nguong.nguyen_van ngan (ca cau > _CUM_TOI_DA thi ca lenh bi bo)
        r = ln({"che_do": "ra_lenh", "nguyen_van": n, "nguong": [{"nguyen_van": n}]}, cau)
        return [x.get("gia_tri") for x in (r.get("lenh_nguong") or {}).get("nguong") or []]

    def _tg(f):
        f()  # lan dau nap module (time_expressions, ontology) khong tinh
        t = time.perf_counter()
        r = f()
        return time.perf_counter() - t, r

    for ten, f, kv in (
            ("cua_toi 'toi' lap 4000 (36k)", lambda: dt([{"nguyen_van": "toi", "loai": "cua_toi"}],
                                                       "toi minh " * 4000 + "line cua toi", "san_luong"), None),
            ("lo '24100' lap 10000 (60k)", lambda: dt([{"nguyen_van": "24100", "loai": "lo"}], "24100 " * 10000), None),
            ("lo '24100 - ' lap 7500 (60k)", lambda: dt([{"nguyen_van": "24100", "loai": "lo"}], "24100 - " * 7500), []),
            ("nguong 'dưới 80%' + 20000 so (60k)", lambda: gtn_l("1, " * 20000 + "báo khi dưới 80%", "dưới 80%"), [80.0]),
            ("nguong 'dưới 80' lap 7500 (60k)", lambda: gtn_l("dưới 80 " * 7500, "dưới 80"), [80.0]),
            ("nguong 'dưới mức ' lap 7500 + 80% (60k)", lambda: gtn_l("dưới mức " * 7000 + "80%", "80%"), [80.0]),
    ):
        s, r = _tg(f)
        check("V7 %s < 0,5 s (%.3f s)" % (ten, s), s < 0.5 and (kv is None or r == kv), (round(s, 3), r))

# ================================================================ I. co tat = goc (tung byte) / co bat = prompt moi
CAU_SO = ["sản lượng ca 2 hôm qua line CAS01", "3 line thấp nhất tháng 9", "tôi phụ trách line CAS01",
          "báo khi OEE dưới 80%", "PO đang chạy hôm qua", "tồn trên line tháng 9", "truy vết lô 2410150001"]
LLM_JSON = [{"kind": "data", "tool": "san_luong", "args": {"line": "CAS01"},
             "khung": {"loai_cau": "data", "pham_vi": {"ca": {"gia_tri": "ca_2", "nguyen_van": "ca 2"}}}},
            {"kind": "data", "tool": "san_luong", "args": {"group_by": "line", "top": 3},
             "khung": {"loai_cau": "data", "sap_xep": {"chieu": "tang", "nguyen_van": "thấp nhất"}}},
            {"kind": "chat", "khung": {"loai_cau": "khai_bao"}},
            {"kind": "data", "tool": "oee", "args": {}, "khung": {"loai_cau": "lenh_nguong"}},
            {"kind": "data", "tool": "lich_san_xuat", "args": {}},
            {"kind": "data", "tool": "ton_kho", "args": {}},
            {"kind": "data", "tool": "truy_vet", "args": {}}] * 2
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
    return {"choices": [{"message": {"content": json.dumps(inp["llm"][len(PAY) - 1], ensure_ascii=False)},
                         "finish_reason": "stop"}]}
groq_keys.chat_async = fake
groq_keys.has_keys = lambda: True
ctx = {"factory_code": "TMS", "last_entity": "production", "last_time_from": "2026-09-01"}
plans = [asyncio.run(ts.select(c, dict(ctx), "vi")) for c in inp["cau"]]
s = json.dumps(PAY, ensure_ascii=False, sort_keys=True)
print(json.dumps({"sha": hashlib.sha256(s.encode("utf-8")).hexdigest(), "n": len(PAY),
                  "max_tokens": sorted({p.get("max_tokens") for p in PAY}),
                  "sys0": PAY[0]["messages"][0]["content"] if PAY else "", "plans": plans}, ensure_ascii=False, default=str))
'''


def chay_single(cay, khung=None):
    env = dict(os.environ)
    env.pop("HIEU_CAU_KHUNG", None)
    if khung is not None:
        env["HIEU_CAU_KHUNG"] = khung
    r = subprocess.run([sys.executable, "-c", PROBE], cwd=cay, input=json.dumps({"cau": CAU_SO, "llm": LLM_JSON}),
                       capture_output=True, text=True, timeout=300, env=env)
    if r.returncode != 0 or not r.stdout.strip():
        print("probe loi (%s, %s): %s" % (cay, khung, r.stderr[-600:]))
        return {}
    return json.loads(r.stdout.strip().splitlines()[-1])


PROBE_BATCH = r'''
import asyncio, hashlib, json, os, sys, logging
logging.disable(logging.CRITICAL)
sys.path.insert(0, os.getcwd())
from app.ai import groq_keys
from app.planner import tool_selector as ts
inp = json.load(sys.stdin)
PAY = []
async def fake(payload, timeout=None):
    PAY.append(payload)
    return {"choices": [{"message": {"content": json.dumps(inp["llm"][len(PAY) - 1], ensure_ascii=False)},
                         "finish_reason": "stop"}]}
groq_keys.chat_async = fake
groq_keys.has_keys = lambda: True
ctx = {"factory_code": "TMS", "last_entity": "production", "last_time_from": "2026-09-01"}
results = []
for flag in inp["flags"]:
    if flag is None:
        os.environ.pop("HIEU_CAU_KHUNG", None)
    else:
        os.environ["HIEU_CAU_KHUNG"] = flag
    PAY.clear()
    try:
        ts.DEM_KHUNG.update({"length": 0, "co_khung": 0, "khong_khung": 0})
    except Exception:
        pass
    try:
        ts._khung_luot.set(None)
    except Exception:
        pass
    plans = [asyncio.run(ts.select(c, dict(ctx), "vi")) for c in inp["cau"]]
    s = json.dumps(PAY, ensure_ascii=False, sort_keys=True)
    results.append({"sha": hashlib.sha256(s.encode("utf-8")).hexdigest(), "n": len(PAY),
                    "max_tokens": sorted({p.get("max_tokens") for p in PAY}),
                    "sys0": PAY[0]["messages"][0]["content"] if PAY else "", "plans": plans})
print(json.dumps(results, ensure_ascii=False, default=str))
'''


def chay_batch(cay, flags):
    # One subprocess for many flag values; the flag is read on every call by
    # tool_selector._che_do_co, and PAY is cleared per flag, reproducing a
    # fresh process per flag (Redis is disabled in this test, so no cache leaks).
    r = subprocess.run([sys.executable, "-c", PROBE_BATCH], cwd=cay,
                       input=json.dumps({"cau": CAU_SO, "llm": LLM_JSON, "flags": list(flags)}),
                       capture_output=True, text=True, timeout=300)
    if r.returncode != 0 or not r.stdout.strip():
        print("probe_batch loi (%s): %s" % (cay, r.stderr[-600:]))
        return [{} for _ in flags]
    try:
        out = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        print("probe_batch parse loi: %s" % r.stdout[-300:])
        return [{} for _ in flags]
    if not isinstance(out, list) or len(out) != len(flags):
        print("probe_batch length mismatch: %s vs %s" % (len(out) if isinstance(out, list) else type(out), len(flags)))
        return [{} for _ in flags]
    return out


_CHAY_BATCH_CACHE = {}
_ALL_CHE_DO = (None, "tat", "bat")


def chay(cay, khung=None):
    # Batched version used by section I: the first call for a tree runs one
    # probe_batch process for all three flag values and caches the results.
    # The base tree still uses chay_single, and the comparison case below also uses it.
    if cay not in _CHAY_BATCH_CACHE:
        _CHAY_BATCH_CACHE[cay] = dict(zip(_ALL_CHE_DO, chay_batch(cay, list(_ALL_CHE_DO))))
    return _CHAY_BATCH_CACHE[cay].get(khung, {})


def _env_diff_path():
    # Path from B65_5_BASE_DIFF, as given or relative to the repo root; None if unset.
    p = os.environ.get("B65_5_BASE_DIFF")
    if not p:
        return None
    if os.path.exists(p):
        return p
    cand = os.path.join(ROOT, p)
    return cand if os.path.exists(cand) else p


def _any_diff_path():
    p = _env_diff_path()
    if p and os.path.exists(p):
        return p
    cand = os.path.join(ROOT, "kem", "goc_f283844_app.diff")
    return cand if os.path.exists(cand) else None


def _root_commit():
    # First commit of this package (the package base); app/ is untouched by this work,
    # so its Backend/app tree is the package-base tree the diff was computed from.
    r = subprocess.run(["git", "rev-list", "--max-parents=0", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    lines = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
    return lines[0] if lines else "HEAD"


def _extract_base_tree(dest, method, diff_path=None):
    # Build the f283844 Backend tree under dest and return dest/Backend.
    # method "archive": git archive f283844 (full repo). method "diff": git archive the
    # package-base commit, then git apply -R the f283844->base diff (package fallback).
    if method == "archive":
        arc = subprocess.run(["git", "archive", "--format=tar", GOC, "Backend/app"], cwd=ROOT, capture_output=True).stdout
        if not arc:
            raise RuntimeError("git archive base produced no output")
        with tarfile.open(fileobj=io.BytesIO(arc)) as tf:
            tf.extractall(dest)
    else:
        diff = diff_path if diff_path is not None else _env_diff_path()
        if not diff or not os.path.exists(diff):
            raise RuntimeError("base diff not found: %r" % (diff,))
        arc = subprocess.run(["git", "archive", "--format=tar", _root_commit(), "Backend/app"], cwd=ROOT, capture_output=True).stdout
        if not arc:
            raise RuntimeError("git archive package base produced no output")
        with tarfile.open(fileobj=io.BytesIO(arc)) as tf:
            tf.extractall(dest)
        r = subprocess.run(["git", "apply", "-R", diff], cwd=dest, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError("git apply -R base diff failed: " + r.stderr[-600:])
    return os.path.join(dest, "Backend")


def _trees_equal(a, b):
    # Compare Backend/app file lists and bytes (permissions and order ignored).
    import hashlib
    def listing(root):
        out = {}
        base = os.path.join(root, "app")
        for cur, _dirs, files in os.walk(base):
            for fn in files:
                p = os.path.join(cur, fn)
                out[os.path.relpath(p, base)] = hashlib.sha256(open(p, "rb").read()).hexdigest()
        return out
    la, lb = listing(a), listing(b)
    if la != lb:
        only = sorted(set(la) ^ set(lb))[:3]
        diff = sorted(k for k in set(la) & set(lb) if la[k] != lb[k])[:3]
        print("base tree mismatch: only=%s diff=%s" % (only, diff))
        return False
    return True


def _base_object_exists():
    return subprocess.run(["git", "cat-file", "-e", GOC], cwd=ROOT, capture_output=True).returncode == 0


# Targeted mutant runs: the parent sets B65_5_SKIP_I only for mutants whose
# baseline first failing case is in sections A-H. Section I runs after A-H
# in separate subprocesses and cannot change A-H outcomes, so skipping it
# cannot hide those catches; it only avoids rebuilding the base tree and
# running the probes again for every mutant. The main run never sets it.
_skip_i = bool(os.environ.get("B65_5_SKIP_I"))
if _skip_i:
    _check_orig = check
    _extract_orig = _extract_base_tree
    _chay_orig = chay
    _chay_single_orig = chay_single
    check = lambda *a, **k: None
    _extract_base_tree = lambda dest, method: os.path.join(dest, "Backend")
    chay = lambda cay, khung=None: {}
    chay_single = lambda cay, khung=None: {}
    print("SKIP section I in mutant run")
tmp = tempfile.mkdtemp(prefix="sun_b655s_")
try:
    base_method = "diff" if os.environ.get("B65_5_BASE_DIFF") else "archive"
    base_dir = _extract_base_tree(tmp, base_method)
    alt_method = "archive" if base_method == "diff" else "diff"
    if _base_object_exists() and (alt_method == "archive" or _any_diff_path()):
        alt_tmp = tempfile.mkdtemp(prefix="sun_b655s_alt_")
        try:
            alt_dir = _extract_base_tree(alt_tmp, alt_method, _any_diff_path() if alt_method == "diff" else None)
            check("I0 base tree by both methods is identical", _trees_equal(base_dir, alt_dir))
        finally:
            shutil.rmtree(alt_tmp, ignore_errors=True)
    else:
        print("SKIP base tree equivalence: base object or diff unavailable")
    goc = chay_single(base_dir)
    check("I1 probe ban goc chay", bool(goc) and goc.get("n", 0) > 0, goc.get("n"))
    for che_do in (None, "tat"):
        moi = chay(CAY, che_do)
        check("I2 co %r: payload giong tung byte ban goc %s (sha)" % (che_do, GOC), moi.get("sha") == goc.get("sha"),
              (moi.get("sha"), goc.get("sha")))
        check("I3 co %r: plan y het ban goc" % (che_do,), moi.get("plans") == goc.get("plans"),
              [(a, b) for a, b in zip(moi.get("plans") or [], goc.get("plans") or []) if a != b][:2])
        check("I4 co %r: prompt khong co truong moi" % (che_do,), "lenh_nguong" not in (moi.get("sys0") or ""))
    moi = chay(CAY, "bat")
    s0 = moi.get("sys0") or ""
    check("I5 co bat: plan nhu ban goc (khung chua doi hanh vi)", moi.get("plans") == goc.get("plans"),
          [(a, b) for a, b in zip(moi.get("plans") or [], goc.get("plans") or []) if a != b][:2])
    check("I6 co bat: prompt co loai_cau khai_bao / lenh_nguong, sap_xep, an_cot, danh muc ca / dang_chay / nguon_ton",
          all(x in s0 for x in ("khai_bao|lenh_nguong", "\"sap_xep\"", "\"an_cot\"", "ke_lai|ra_lenh",
                                "ca=ca_1/ca_2/ca_3", "dang_chay=da_bat_dau", "nguon_ton=tren_line/ncc/nxt",
                                "loai_cau them: khai_bao, lenh_nguong", "nhan, lo, serial")), s0[-600:])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

if _skip_i:
    check = _check_orig
    _extract_base_tree = _extract_orig
    chay = _chay_orig
    chay_single = _chay_single_orig
if not DOT_BIEN_CON:
    _cmp_flags = ("tat", "bat")
    _cmp_batched = chay_batch(CAY, list(_cmp_flags))
    _cmp_bad = []
    for _f, _b in zip(_cmp_flags, _cmp_batched):
        _s = chay_single(CAY, _f)
        if not (_s.get("sha") == _b.get("sha") and _s.get("plans") == _b.get("plans") and _s.get("max_tokens") == _b.get("max_tokens") and _s.get("sys0") == _b.get("sys0")):
            _cmp_bad.append(_f)
    check("I7 batched vs single probe: same sha/plans/max_tokens/sys0 for tat and bat", not _cmp_bad, _cmp_bad)

# ================================================================ J. dot bien
if not DOT_BIEN_CON:
    H, T = "app/planner/hieu_cau.py", "app/planner/tool_selector.py"
    DOT_BIEN = {
        "ca: bo kiem so ca": (H, "        if nv and not _so_khop(g, nv, muc.get(\"gia_tri\")):\n            continue\n", ""),
        "lo: bo ranh cum so": (H, "re.finditer(r\"(?<![\\w.,])\" + re.escape(nv) + r\"(?!\\w|[.,]\\d)\", cau_chuan)",
                               "re.finditer(re.escape(nv), cau_chuan)"),
        # BAI 40 SUA
        "lo: gach khong la ranh": (H, '_GACH = "-−–—"', '_GACH = "−–—"'),
        "lo: nhan ngay ISO": (H, "\n    return not _la_ngay(nv)\n", "\n    return True\n"),
        "ca: bo _ca_khop": (H, '        if nv and khoa == "ca" and not _ca_khop(g, nv, ca_cfg):', "        if False:"),
        "ca: bo dieu kien 12h": (H, '    return g.endswith("_12h") == noi_12h', "    return True"),
        "sap_xep: bo kiem huong": (H, '    if nv and not _dung_huong(c, nv, _khung_ontology().get("sap_xep_tu")):',
                                   "    if False:"),
        "sap_xep: bo kiem chieu nguoc": (H, "    return not any(_co_cum(p, n) for k in tu if k != c for p in _chuoi_list(tu.get(k)))",
                                         "    return True"),
        "nguong: ghep moi cum (khong can mot cum)": (H, '    return _so_cum(cum[0]) if len(cum) == 1 else ""',
                                                      '    return _so_cum(cum[0]) if cum else ""'),
        "nguong: '1,500' khong mo ho": (H, '_SO_MO_HO = re.compile(r"\\d{1,3}[.,]\\d{3}")',
                                        '_SO_MO_HO = re.compile(r"\\d{1,3}\\.\\d{3}")'),
        "lo: bo so_toi_thieu": (H, "sum(c.isdigit() for c in nv) < toi_thieu", "False"),
        "lo: moi loai nhan toan so": (H, "if not isinstance(cfg, dict) or loai not in _chuoi_list(cfg.get(\"loai\")):",
                                      "if not isinstance(cfg, dict):"),
        "nguong: doc so LLM": (H, "so = _cs.so(t) if t and not _SO_MO_HO.fullmatch(t) else None",
                               "so = _cs.so(x.get(\"gia_tri\")) if isinstance(x, dict) else None"),
        "nguong: doan 1.500": (H, "if t and not _SO_MO_HO.fullmatch(t) else None", "if t else None"),
        "sap_xep: khong can nguyen_van": (H, "if c not in _chuoi_list(danh_muc) or not nv:", "if c not in _chuoi_list(danh_muc):"),
        "cua_toi: bo kiem tu xung ho": (H, "        if loai == \"cua_toi\" and not _co_tu_toi(nv, toi or [], cau_chuan != cau_bo_dau):\n            continue\n", ""),
        # (BAI 40 SUA: bo dot bien "so ca ban bo dau cua nguyen_van" — gio chi so ban bo dau khi cau KHONG dau, nen
        # nguyen_van = ban bo dau cua no: dot bien tuong duong)
        # BAI 40 SUA
        "cua_toi: cau co dau van so ban bo dau": (H, "if not cau_co_dau and b != t", "if b != t"),
        "cua_toi: nhan ban bo dau 2 ky tu": (H, "and len(b) > 2 and", "and"),
        "kiem_yeu_cau nhan khai_bao": (H, 'KIND = ("data", "about_result", "gop_y", "chat")',
                                       'KIND = ("data", "about_result", "gop_y", "chat", "khai_bao", "lenh_nguong")'),
        "loai_cau_them khong doc ontology": (H, " and lc in _chuoi_list(dm.get(\"loai_cau_them\"))", ""),
        "khai_bao kiem nhu data": (H, '_KIND_THAY = {"khai_bao": "chat"', '_KIND_THAY = {"khai_bao": "data"'),
        "lenh_nguong moi loai cau": (H, 'if out["kind"] == "lenh_nguong" else {})', 'if True else {})'),
        "an_cot: khong bo mau thuan": (H, " if x not in (cot or [])]", "]"),
        "co tat: prompt doi": (T, 'if khung else "")', 'if khung else " ")'),
        "ontology: ghi chu sai con": ("app/config/ontology.yaml", "\"dang chay\" LA bo loc o adapter",
                                      "\"dang chay\" khong phai bo loc o adapter"),
        # BAI 40 SUA 2
        "ca: bo kiem 12h tren ca cau": (H, "and _cau_noi_12h(cau_chuan, ca_cfg):", "and False:"),
        "ca: 'đến 12h' cung la 12h": (H, "if not any(tu == w or (not w[:1].isalnum() and truoc.endswith(w)) for w in moc):",
                                      "if True:"),
        "ca: '주간' tron la ca ngay": ("app/config/ontology.yaml", '"주간조", "주간 근무"', '"주간", "주간 근무"'),
        "ca: '교대' la chu ca": ("app/config/ontology.yaml", 'tu_ca: [ca, shift, "조"]', 'tu_ca: [ca, shift, "조", "교대"]'),
        "sap_xep: bo kiem huong ca cau": (H, "if nv and not _cau_dung_huong(", "if False and not _cau_dung_huong("),
        "sap_xep: 'top' la cum ro": ("app/config/ontology.yaml", "sap_xep_yeu: [top]", "sap_xep_yeu: []"),
        "sap_xep: khong bo 'at least'": (H, "            n = n[:i] + \" | \" + n[i + len(_chuan(p)):]", "            pass"),
        "nguong: tu so sanh tieng Han dung truoc so": (H, "    ss_truoc = tuple(p for p in ss if not _hau_to(p))\n    ss_sau = tuple(p for p in ss if _hau_to(p))",
                                                    "    ss_truoc = tuple(ss)\n    ss_sau = ()"),
        "nguong: bo tu dem": (H, "        w = next((d for d in dem if n.endswith(d, 0, j) and _ranh_truoc_vt(n, j - len(d), d)), None)",
                              "        w = None"),
        "nguong: luon ghep nhom nghin": (H, "if any(\" \" in m.group(1) and not _canh_so_sanh(", "if False and any(\" \" in m.group(1) and not _canh_so_sanh("),
        # BAI 40 SUA 3
        "neo: bo kiem cat cut": (H, "        return \"\"  # nv cat cut", "        pass  # nv cat cut"),
        "neo: bo loc cum canh tu so sanh": (H, "    if canh or cc.co_canh:\n        chon = canh", "    if False:\n        chon = canh"),
        # BAI 40 SUA 4: luat "tu so sanh trong nv" bo co chu y (MOT luat tai vi tri cum); dot bien C = chon mot trong hai
        "C: hai cum canh chon cum dau": (H, "canh = [i for i in chon if cc.canh[i]]", "canh = [i for i in chon if cc.canh[i]][:1]"),
        "neo: tach moi nhom nghin": (H, "        gop = [m for m in cum if \" \" in m.group(1) and _canh_so_sanh(m, n, ss_truoc, ss_sau, dem)]",
                                       "        gop = []"),
        "neo: chi lay vi tri dau": (H, "for vt in neo.vi_tri} if neo else", "for vt in neo.vi_tri[:1]} if neo else"),
        "neo: ten_hay_moc khap cau": (H, "for m in re.finditer(r\"(?<!\\w)\" + re.escape(b) + r\"(?!\\w)\", cau_bo_dau[dau:cuoi])]",
                                      "for m in re.finditer(r\"(?<!\\w)\" + re.escape(b) + r\"(?!\\w)\", cau_bo_dau)]"),
        "neo: ma so bo ranh co khoang trang": (H, "if not _RANH_MA_CACH_SAU.match(", "if True or not _RANH_MA_CACH_SAU.match("),
        "neo: ma so chi xet vi tri dau": (H, "for m in (tron[vt] for vt in neo.vi_tri):",
                                         "for m in (tron[vt] for vt in neo.vi_tri[:1]):"),
        "nguong: bo gach tach / dau am": (H, "    if _GACH_TRUOC.search(n, max(0, m.start() - _CUA_SO), m.start()):", "    if False:"),
        "nguong: bo kiem don vi nhan / dau am": (H, "if len(cum) == 1 and not _so_tron(cum[0], n, cfg):", "if False:"),
        "ma so: gach dai khong la ranh": (H, '_RANH_MA = frozenset(_DAU_RANH_MA)', '_RANH_MA = frozenset()'),
        "ma so: dau tru unicode khong la ranh": (H, '_DAU_RANH_MA = _GACH + "/:"', '_DAU_RANH_MA = _GACH.replace("−", "") + "/:"'),
        "C: bo kiem cum sat cum so khac": (H, "    if len(chon) == 1 and cc.mo_ho[chon[0]]:", "    if False:"),
        "L: bo don vi khi doi chieu vi tri": (H, '    return m.group(1) + ("%" if m.group(0).endswith("%") else "")',
                                              "    return m.group(1)"),
        "H: bo 'tr' khoi don_vi_nhan": ("app/config/ontology.yaml", "trieu, tr, tr., tỷ", "trieu, tỷ"),
        # BAI 40 SUA 4 bo sung: tro tu tieng Han
        "W: bo ranh tro tu": (H, '        phai = r"(?=%s(?!\\w))" % tro if tro else phai', "        pass"),
        "W: tro tu khong can het eojeol": (H, '        phai = r"(?=%s(?!\\w))" % tro if tro else phai',
                                           '        phai = r"(?=%s)" % tro if tro else phai'),
        "W: tro tu khong ghep": (H, '    return "(?:%s)*" % "|".join(', '    return "(?:%s)?" % "|".join('),
        "W: bo '는' khoi tro_tu_han": ("app/config/ontology.yaml", "tro_tu_han: [은, 는, 이,", "tro_tu_han: [은, 이,"),
        "ma so: bo ngay dd-mm-yyyy": (H, '        datetime.strptime(nv, "%d-%m-%Y")\n        return True',
                                      '        return False'),
        "cua_toi: bo kiem ten / moc": (H, "and cau_chuan == cau_bo_dau and _ten_hay_moc(", "and False and _ten_hay_moc("),
    }
    for ten, (f, a, b) in DOT_BIEN.items():
        d = tempfile.mkdtemp(prefix="sun_b655s_db_")
        try:
            shutil.copytree(os.path.join(BACKEND, "app"), os.path.join(d, "app"))
            p = os.path.join(d, f)
            src = open(p, encoding="utf-8").read()
            if src.count(a) != 1:
                check("J dot bien %s: chuoi goc co dung 1 lan" % ten, False, src.count(a))
                continue
            open(p, "w", encoding="utf-8").write(src.replace(a, b))
            env = dict(os.environ, B65_5_CAY=d, B65_5_ROOT=ROOT)
            if ten != "co tat: prompt doi":
                env["B65_5_SKIP_I"] = "1" 
            r = subprocess.run([sys.executable, os.path.abspath(__file__)], cwd=d, env=env, capture_output=True,
                               text=True, timeout=600)
            check("J dot bien %s -> test do" % ten, r.returncode != 0 and "SAI " in r.stdout,
                  (r.returncode, r.stdout[-300:], r.stderr[-300:]))
            sai = [ln for ln in r.stdout.splitlines() if ln.startswith("SAI ")]
            if sai:
                print("     bat boi: %s" % sai[0])
        finally:
            shutil.rmtree(d, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
