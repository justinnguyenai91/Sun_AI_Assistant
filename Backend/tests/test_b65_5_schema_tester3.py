# -*- coding: utf-8 -*-
"""B65-5 schema (BAI 40 SUA 2) — tester S1t lan 3 doc lap cho sun/B65-5-schema-s3 @ 170dd61 (tang 1, LLM gia,
0 Groq / MES / DB that).

N. Nghia tren CA CAU: nguyen_van ngan / trung tinh LLM chon khong duoc di vong nghia cua cau (ca 12h, top, nguong
   cat cut so, cua_toi).
S. sap_xep_khong ("at least", "at most", "most recent", "không cao nhất") + 높은순 / 낮은순 / 많은순 / 적은순.
T. cua_toi cau khong dau: "anh minh", "ca toi" -> bo; "line cua toi" / "line cua minh" -> giu (ke ca khi cau co them
   moc "tuan toi" / ten "anh minh" o cho khac).
B. Ca bien moi: dau cau, viet hoa, xen Anh / Han, cau dai.
E. Dot bien (ban sao Backend/app trong mkdtemp, chay lai N/S/T/B o tien trinh con) -> moi dot bien lam do >= 1 ca
   DANG DAT o ban goc.
Ca ghi "PHAI SUA" la loi (HONG o 170dd61). Dong "NEN" in ra, khong tinh diem.
Chay: python tests/test_b65_5_schema_tester3.py (tu Backend)."""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CAY = os.environ.get("B655S1T3_CAY") or BACKEND
CON = bool(os.environ.get("B655S1T3_CAY"))
sys.path.insert(0, CAY)
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false",
                   "TRA_KHO_CHAT": ""})
os.environ.pop("HIEU_CAU_KHUNG", None)
import logging  # noqa: E402

logging.disable(logging.CRITICAL)
from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402

fails = total = 0
DAT_TEN = []
NEN = []


def check(name, cond, got=None):
    global fails, total
    total += 1
    if cond:
        DAT_TEN.append(name)
    else:
        fails += 1
        if not CON:
            print("SAI ", name, "->", repr(got)[:300])


def nen(name, cond, got=None):
    # Khong tinh diem: ghi lai de bao NEN
    if not cond:
        NEN.append("%s -> %r" % (name, got))


def kk(khung, cau, tool="san_luong"):
    return hc.kiem_khung({"kind": "data", "tool": tool, "args": {}, "khung": khung}, cau, {}) or {}


def pv(g, nv, cau, tool="san_luong"):
    return (kk({"loai_cau": "data", "pham_vi": {"ca": {"gia_tri": g, "nguyen_van": nv}}}, cau, tool).get(
        "pham_vi") or {}).get("ca")


def _tg(**kw):
    b = {"kieu": "khong_co", "nguyen_van": "", "don_vi": "", "vi_tri": "", "so_nguyen_van": "",
         "ngay_nguyen_van": "", "thang_nguyen_van": "", "nam_nguyen_van": "", "bat_dau": "", "ket_thuc": "",
         "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "", "ca_nguyen_van": "",
         "tu_nguyen_van": "", "den_nguyen_van": ""}
    b.update(kw)
    return b


def _ticket(**kw):
    b = {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["actual_production_qty"], "y_dinh": "",
         "nha_may": "", "nha_may_nguyen_van": "", "thoi_gian": _tg(), "doi_tuong": [], "pham_vi": [],
         "chia_theo": [], "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
         "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
         "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []}, "tham_chieu": "khong", "thieu": [],
         "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}
    b.update(kw)
    return b


def sx(c, nv, cau):
    # (a) GS E675/E567: sort cases go through the ticket path, once here at
    # the shared helper: the ticket carries khung.sap_xep (chieu +
    # so_luong_nguyen_van) -> ticket_adapter.to_legacy_obj -> kiem_khung.
    # c / nv are the fields the LLM would really write for this question.
    t = _ticket(sap_xep={"chieu": c, "so_luong_nguyen_van": nv})
    return (hc.kiem_khung(ta.to_legacy_obj(copy.deepcopy(t)), cau, {}) or {}).get("sap_xep")


def dt(loai, nv, cau, tool="truy_vet", lc="data"):
    return kk({"loai_cau": lc, "doi_tuong": [{"loai": loai, "nguyen_van": nv}]}, cau, tool).get("doi_tuong") or []


def ng(cau, nv):
    r = kk({"loai_cau": "lenh_nguong", "lenh_nguong": {"che_do": "ra_lenh", "nguyen_van": cau,
                                                      "nguong": [{"nguyen_van": nv, "gia_tri": 999}]}}, cau, "oee")
    return [x.get("gia_tri") for x in (r.get("lenh_nguong") or {}).get("nguong") or []]


def giu_ca(g, nv, cau, giu):
    r = pv(g, nv, cau)
    return (r is not None and r.get("gia_tri") == g) if giu else r is None, r


def giu_sx(c, nv, cau, giu):
    r = sx(c, nv, cau)
    return ((r or {}).get("chieu") == c) if giu else not r, r


# ================================================================ N1. ca — cau noi 12h, nv ngan
for g, nv, cau, giu in (
        ("ca_2", "ca 2", "SẢN LƯỢNG CA 2 12H HÔM QUA", False),
        ("ca_2", "ca 2", "sản lượng ca 2 (12h) hôm qua", False),
        ("ca_2", "ca 2", "sản lượng ca 2, 12h, hôm qua?", False),
        ("ca_2", "Shift 2", "Shift 2 12-Hour output", False),
        ("ca_2", "2조", "2조(12시간) 생산량", False),
        ("ca_2", "ca 2", "ca 2 hôm qua, ca 12h tuần trước", False),
        ("ca_2_12h", "ca 2 12h", "sản lượng ca 2 12h hôm qua", True),
        ("ca_2_12h", "CA 2 12H", "SẢN LƯỢNG CA 2 12H", True),
        # 12h la MOC GIO -> ca 8h giu
        ("ca_1", "ca 1", "sản lượng ca 1 đến 12h", True),
        ("ca_1", "ca 1", "sản lượng ca 1 8h-12h", True),
        ("ca_1", "ca 1", "sản lượng ca 1 8h - 12h", True),
        ("ca_1", "ca 1", "sản lượng ca 1 8h~12h", True),
        ("ca_1", "ca 1", "sản lượng ca 1 lúc 12h", True),
        ("ca_1", "shift 1", "output shift 1 until 12h", True),
        ("ca_2", "ca 2", "sản lượng ca 2 từ 0h đến 12h", True),
        # 주간 / 교대
        ("ca_ngay", "주간조", "주간조 생산량", True),
        ("ca_ngay", "주간", "주간조 생산량", False),
        ("ca_ngay", "주간", "이번 주간 생산량은?", False),
        ("ca_2", "2교대", "2교대 2조 생산량", False),
        ("ca_2", "2조", "2교대 2조 생산량", True),
        ("ca_3", "3교대", "3교대 근무 생산량", False),
        ("ca_ngay", "Day Shift", "Day Shift output this week", True)):
    ok, r = giu_ca(g, nv, cau, giu)
    check("N1 ca %s %r trong %r -> %s" % (g, nv, cau, "giu" if giu else "bo"), ok, r)
for g, nv, cau in (("ca_1", "ca 1", "sản lượng ca 1 trước 12h"), ("ca_1", "ca 1", "sản lượng ca 1 sau 12h"),
                   ("ca_1", "shift 1", "output shift 1 before 12h")):
    ok, r = giu_ca(g, nv, cau, True)
    nen("N1 ca %r trong %r: 12h la moc gio (trước/sau/before chua co trong moc_gio_truoc) -> nen giu" % (nv, cau),
        ok, r)

# ================================================================ N2. sap_xep — nv "top" trong cau co huong ro
for c, nv, cau, giu in (
        # (a) GS E675: the LLM writes the question's real direction (lowest /
        # least / ascending = tang) and the count span as typed; code keeps it.
        ("tang", "top 5", "top 5 lowest lines", True),
        ("tang", "TOP 5", "TOP 5 LOWEST LINES", True),
        ("tang", "Top 5", "Top 5 line THẤP NHẤT", True),
        ("tang", "top 5", "top 5 line, lowest OEE", True),
        ("tang", "TOP 5", "TOP 5 LINE OEE THẤP NHẤT TUẦN NÀY", True),
        ("tang", "top 5", "top 5 line OEE thap nhat", True),
        ("tang", "top 5", "top 5 line \uac00\uc7a5 \ub0ae\uc740 OEE", True),
        ("tang", "top 5", "top 5 line \ud558\uc704", True),
        ("tang", "top 3", "top 3 line \ubd88\ub7c9 \uc801\uc740\uc21c", True),
        ("tang", "top 5", "top 5 lines with the least defects", True),
        ("tang", "top 5", "top 5 line, sắp xếp tăng dần", True),
        ("giam", "top", "top 3 line 불량 많은순", True),
        ("giam", "top", "top 5 line", True),
        ("tang", "bottom", "bottom 3 lines", True)):
    ok, r = giu_sx(c, nv, cau, giu)
    check("N2 sap_xep %s %r trong %r -> %s" % (c, nv, cau, "giu" if giu else "bo"), ok, r)
for c, nv, cau in (("giam", "top", "top 5 line ít lỗi nhất"), ("giam", "top", "top 5 line OEE kém nhất")):
    ok, r = giu_sx(c, nv, cau, False)
    nen("N2 sap_xep giam nv 'top' trong %r: cau noi it / kem nhat (cum khong lien) -> nen bo" % cau, ok, r)

# ================================================================ N3. lenh_nguong — nv cat cut so cua cau
for cau, nv, mong in (
        ("OEE LINE 2 DƯỚI MỨC 80%", "LINE 2 DƯỚI MỨC 80%", [80.0]),
        ("báo khi OEE line 2 dưới mức 80%.", "line 2 dưới mức 80%", [80.0]),
        ("alert when Line 2 is BELOW THE 80% target", "Line 2 is BELOW THE 80% target", [80.0]),
        ("line 2 dưới ngưỡng là 80%", "line 2 dưới ngưỡng là 80%", [80.0]),
        ("line 2: dưới 80%", "line 2: dưới 80%", [80.0]),
        ("line 2 (dưới 80%)", "line 2 (dưới 80%)", [80.0]),
        ("line 2 OEE<80%", "OEE<80%", [80.0]),
        ("2라인 OEE 80% 미만이면 알려줘", "2라인 OEE 80% 미만", [80.0]),
        ("line 2 under the 80% mark", "line 2 under the 80% mark", [80.0]),
        ("line 3 100%", "line 3 100%", []),
        ("line 3 dưới 100%", "line 3 dưới 100%", [100.0]),
        ("sản lượng dưới 1 500 cái", "dưới 1 500", [1500.0]),
        ("dưới 2K", "dưới 2K", []),
        ("below 2 Million", "below 2 Million", []),
        ("dưới 2 Nghìn", "dưới 2 Nghìn", []),
        ("dưới 2 nghìn cái", "dưới 2 nghìn cái", []),
        ("1천 미만", "1천 미만", []),
        ("dưới −5", "dưới −5", []),
        ("dưới -5 độ", "5", []),
        ("below 2k units", "below 2", []),
        ("dưới 80% và trên 90%", "trên 90%", [90.0])):
    r = ng(cau, nv)
    check("N3 nguong %r nv %r -> %r" % (cau, nv, mong), r == mong, r)
# PHAI SUA: nv ngan cat cut cum so cua CA CAU -> so sai (nguyen tac chung + muc 6 / 7)
for cau, nv in (("dưới 2 nghìn cái", "dưới 2"), ("cảnh báo khi dưới 2 Nghìn sản phẩm", "dưới 2"),
                ("below 2 million units", "below 2"), ("below 2 thousand units", "below 2"),
                ("dưới 2 tỷ", "dưới 2"), ("dưới 10 nghìn", "dưới 10"), ("dưới 2,5 triệu", "dưới 2,5"),
                ("sản lượng dưới 1 500 cái", "dưới 1"), ("1 500 미만", "500 미만"),
                ("dưới 80.000 cái", "dưới 80"), ("dưới 80 000 cái", "dưới 80")):
    r = ng(cau, nv)
    check("N3 PHAI SUA nguong %r nv %r (cat cut so cua cau) -> bo" % (cau, nv), r == [], r)
# PHAI SUA: nv chi chua so KHONG gan tu so sanh nao trong cau (muc 5: "không được ra 2") -> phai bo
for cau, nv in (("OEE line 2 dưới 80%", "line 2"), ("báo khi OEE line 2 dưới mức 80%", "line 2"),
                ("alert when line 2 is below 80%", "line 2"), ("OEE ca 3 dưới 80%", "ca 3")):
    r = ng(cau, nv)
    check("N3 PHAI SUA nguong %r nv %r (so khong gan tu so sanh) -> bo" % (cau, nv), r == [], r)
for cau, nv, mong in (("OEE line 2 dưới 80%", "80%", [80.0]), ("2라인 OEE 80% 미만", "2라인", [])):
    r = ng(cau, nv)
    check("N3 nguong %r nv %r -> %r" % (cau, nv, mong), r == mong, r)
nen("N3 'dưới – 5' (gach ngang co khoang trang) -> nen bo nhu '-5'", ng("dưới – 5", "dưới – 5") == [],
    ng("dưới – 5", "dưới – 5"))

# ================================================================ S. sap_xep_khong + 높은순...
for c, nv, cau, giu in (
        # (a) GS E675: no sort is asked (recency / at-least / at-most), so the
        # LLM writes no sap_xep at all and the frame keeps none.
        ("", "", "line with the most recent defects", False),
        ("", "", "most recent lines", False),
        ("", "", "the most recent 3 lines", False),
        ("", "", "lines with at least 3 defects", False),
        ("", "", "at least 3 lines", False),
        ("", "", "at most 3 lines", False),
        # (a) GS E675: the question does sort (lowest / highest / negated
        # highest); the LLM writes that direction, code keeps it (GS E567).
        ("tang", "", "lines with at least 3 defects, lowest OEE", True),
        ("giam", "3", "most recent 3 lines, highest OEE", True),
        ("tang", "", "line OEE không cao nhất", True),
        ("tang", "", "line OEE KHÔNG CAO NHẤT", True),
        ("tang", "", "line OEE khong cao nhat", True),
        ("tang", "", "line OEE chưa cao nhất", True),
        ("giam", "top", "top 5 line OEE không cao nhất", True),
        ("giam", "most", "line with the most defects, most recent first", True),
        ("tang", "least", "lines with the least defects, at least 3 stops", True),
        ("giam", "most", "At least 3 lines with the MOST defects", True),
        ("giam", "most", "at most 3 lines with most defects", True),
        ("giam", "높은순", "OEE 높은순 라인", True),
        ("tang", "낮은순", "OEE 낮은순 라인", True),
        ("giam", "많은순", "불량 많은순", True),
        ("tang", "적은순", "불량 적은순", True),
        # (a) GS E675: the LLM writes the Korean direction as stated
        # (\u1102\u3161\uc740\uc21c = giam, \ub0ae\uc740\uc21c = tang); code keeps it.
        ("giam", "", "OEE \ub192\uc740\uc21c \ub77c\uc778", True),
        ("tang", "", "OEE \ub0ae\uc740\uc21c", True),
        ("giam", "", "OEE \ub192\uc740\uc21c, \ub0ae\uc740\uc21c \uc544\ub2d8", True),
        ("giam", "highest", "highest OEE lines?", True),
        ("giam", "Highest", "Highest OEE lines!", True)):
    ok, r = giu_sx(c, nv, cau, giu)
    check("S sap_xep %s %r trong %r -> %s" % (c, nv, cau, "giu" if giu else "bo"), ok, r)
nen("S 'line OEE không phải cao nhất' + giam nv 'cao nhất' -> nen bo (phu dinh 'không phải' chua co)",
    not sx("giam", "cao nhất", "line OEE không phải cao nhất"), sx("giam", "cao nhất", "line OEE không phải cao nhất"))

# ================================================================ T. cua_toi cau khong dau
for nv, cau, giu in (
        ("minh", "san luong line cua anh minh", False),
        ("anh minh", "san luong line cua anh minh", False),
        ("minh", "SAN LUONG LINE CUA ANH MINH", False),
        ("Minh", "san luong line cua anh Minh", False),
        ("minh", "san luong line cua chi minh?", False),
        ("minh", "san luong line cua anh   minh", False),
        ("minh", "ong minh muon xem san luong", False),
        ("minh", "line cua ban minh", False),
        ("toi", "san luong ca toi", False),
        ("ca toi", "san luong ca toi", False),
        ("toi", "san luong ca toi, line 3", False),
        ("toi", "san luong tuan toi", False),
        ("line cua toi", "san luong line cua toi", True),
        ("line cua minh", "san luong line cua minh", True),
        ("LINE CUA TOI", "SAN LUONG LINE CUA TOI", True),
        ("line cua minh", "line cua minh co bao nhieu loi?", True),
        ("line cua toi", "line cua toi va anh minh", True),
        ("toi", "toi muon xem san luong line 3", True),
        ("line của tôi", "sản lượng line của tôi", True),
        ("line của tôi", "kế hoạch line của tôi tháng tới", True),
        ("my line", "output of my line", True),
        ("내 라인", "내 라인 생산량", True)):
    r = dt("cua_toi", nv, cau)
    check("T cua_toi %r trong %r -> %s" % (nv, cau, "giu" if giu else "bo"),
          (len(r) == 1 and r[0].get("loai") == "cua_toi") if giu else not r, r)
# PHAI SUA: "line cua toi" ro rang bi bo chi vi o CHO KHAC trong cau co moc "tuan toi" / ten "anh minh"
for nv, cau in (("line cua toi", "san luong line cua toi tuan toi"),
                ("line cua toi", "san luong line cua toi ngay toi"),
                ("line cua toi", "ke hoach line cua toi thang toi"),
                ("line cua minh", "san luong line cua minh, anh minh hoi")):
    r = dt("cua_toi", nv, cau)
    check("T PHAI SUA cua_toi %r trong %r -> giu (moc / ten o cho khac)" % (nv, cau),
          len(r) == 1 and r[0].get("loai") == "cua_toi", r)
nen("T 'line 3 cua Minh' (M hoa, ten rieng) -> nen bo", not dt("cua_toi", "Minh", "line 3 cua Minh"),
    dt("cua_toi", "Minh", "line 3 cua Minh"))

# ================================================================ B. ma toan so + bien
for nv, cau, giu in (
        ("24100", "truy vết lô 24100–00012", False),
        ("24100", "truy vết lô 24100/00012", False),
        ("24100", "truy vết lô 24100:00012", False),
        ("21-10-2024", "LÔ NGÀY 21-10-2024!", False),
        ("21-10-2024", "lô ngày 21-10-2024", False),
        ("1-10-2024", "lô 1-10-2024", False),
        ("2024", "lô 21-10-2024", False),
        ("21-10", "lô 21-10-2024", False),
        ("24100-00012", "truy vết lô 24100-00012.", True),
        ("24100-00012", "Lot 24100-00012?", True),
        ("24100", "lô (24100)", True),
        ("2410000012", "로트 2410000012 추적", True),
        ("32-10-2024", "lô 32-10-2024", True)):
    r = dt("lo", nv, cau)
    check("B lo %r trong %r -> %s" % (nv, cau, "giu" if giu else "bo"), bool(r) == giu, r)
nen("B 'lô 24100 - 00012' (gach co khoang trang) -> nen bo manh '24100'", not dt("lo", "24100", "lô 24100 - 00012"),
    dt("lo", "24100", "lô 24100 - 00012"))
nen("B 'lô 10-21-2024' (mm-dd-yyyy) -> nen la ngay", not dt("lo", "10-21-2024", "lô 10-21-2024"),
    dt("lo", "10-21-2024", "lô 10-21-2024"))
# Cau dai, xen ngon ngu: tung truong doc lap van dung
DAI = ("Cho tôi xem báo cáo sản lượng ca 2 hôm qua của line 3, sắp xếp top 5 model có tỉ lệ lỗi thấp nhất, "
       "và cảnh báo khi OEE dưới mức 80% — please also show 2조 data, 감사합니다!")
check("B cau dai: ca_2 nv 'ca 2' giu", (pv("ca_2", "ca 2", DAI) or {}).get("gia_tri") == "ca_2", pv("ca_2", "ca 2", DAI))
check("B cau dai: tang nv 'top 5' giu (cau noi thap nhat)", (sx("tang", "top 5", DAI) or {}).get("chieu") == "tang",
      sx("tang", "top 5", DAI))
check("B cau dai: tang nv 'thấp nhất' giu", (sx("tang", "thấp nhất", DAI) or {}).get("chieu") == "tang",
      sx("tang", "thấp nhất", DAI))
check("B cau dai: nguong 'dưới mức 80%' -> 80", ng(DAI, "dưới mức 80%") == [80.0], ng(DAI, "dưới mức 80%"))
check("B PHAI SUA cau dai: nguong nv 'line 3' -> bo", ng(DAI, "line 3") == [], ng(DAI, "line 3"))
check("B cau dai: cua_toi nv 'tôi' giu", len(dt("cua_toi", "tôi", DAI)) == 1, dt("cua_toi", "tôi", DAI))
DAI12 = DAI.replace("ca 2 hôm qua", "ca 2 12 tiếng hôm qua")
check("B cau dai co 12 tiếng: ca_2 nv 'ca 2' bo", pv("ca_2", "ca 2", DAI12) is None, pv("ca_2", "ca 2", DAI12))
DAI_KD = "cho toi xem san luong line cua toi tuan nay, khong phai line cua anh minh"
check("B cau dai khong dau: 'line cua toi' giu", len(dt("cua_toi", "line cua toi", DAI_KD)) == 1,
      dt("cua_toi", "line cua toi", DAI_KD))
check("B cau dai khong dau: 'minh' (anh minh) bo", not dt("cua_toi", "minh", DAI_KD), dt("cua_toi", "minh", DAI_KD))
# Gia tri la / sai kieu khong vo
for khung in ({"loai_cau": "data", "pham_vi": {"ca": {"gia_tri": "ca_2", "nguyen_van": ["ca 2"]}}},
              {"loai_cau": "lenh_nguong", "lenh_nguong": {"che_do": "ra_lenh", "nguong": [{"nguyen_van": 80}]}},
              {"loai_cau": "data", "doi_tuong": [{"loai": "cua_toi", "nguyen_van": {"x": 1}}]}):
    try:
        r = kk(khung, "top 5 line ca 2 dưới 80% của tôi")
        ok = not r.get("sap_xep") and not (r.get("pham_vi") or {}).get("ca") and not (
            r.get("lenh_nguong") or {}).get("nguong") and not r.get("doi_tuong")
    except Exception as e:  # noqa: BLE001
        ok, r = False, e
    check("B kieu la %r -> khong vo, khong giu" % (khung,), ok, r)
# (c) GS E567: a non-string sap_xep span no longer drops the direction;
# _sap_xep keeps the LLM direction and drops only the span (same law as
# test_e312_sap_xep_llm: nguyen_van None -> keep chieu).
for khung in ({"loai_cau": "data", "sap_xep": {"chieu": "giam", "nguyen_van": None}},
              {"loai_cau": "data", "sap_xep": {"chieu": "giam", "nguyen_van": 5}}):
    try:
        r = kk(khung, "top 5 line ca 2 dưới 80% của tôi")
        ok = r.get("sap_xep") == {"chieu": "giam"}
    except Exception as e:  # noqa: BLE001
        ok, r = False, e
    check("B kieu la %r -> khong vo, giu chieu (GS E567)" % (khung,), ok, r)

if CON:
    print(json.dumps(DAT_TEN, ensure_ascii=False))
    sys.exit(0)

# ================================================================ E. dot bien
HC = "app/planner/hieu_cau.py"
ONT = "app/config/ontology.yaml"
DOT_BIEN = [
    # (c) GS E675/E676: the five sap_xep entries that pointed at the removed
    # keyword machinery (sap_xep_khong list, _cau_dung_huong,
    # _bo_cum_khong_huong) are replaced once, here at the shared table, by
    # mutations on the current path (GS E567): the direction category and
    # _sap_xep keeping the LLM-written direction.
    ("sap_xep danh muc rong", ONT, "  sap_xep: [tang, giam]", "  sap_xep: []"),
    ("_sap_xep bo chieu", HC, '    out: Dict[str, str] = {"chieu": c}', '    out: Dict[str, str] = {}'),
    ("bo goi _ten_hay_moc", HC, 'if loai == "cua_toi" and cau_chuan == cau_bo_dau and _ten_hay_moc(',
     'if False and _ten_hay_moc('),
    ("bo 'ca' khoi tham_chieu_toi_khong_truoc", ONT, "thay, di, ca, tuan,", "thay, di, tuan,"),
    ("bo 'anh' khoi tham_chieu_toi_khong_truoc", ONT, "tham_chieu_toi_khong_truoc: [anh, ",
     "tham_chieu_toi_khong_truoc: ["),
    # KHOAN-DON-DO-V3: moc theo ma moi (kiem 12h da chuyen vao _ca_from_phrase, PR-S2 E39;
    # nhanh kiem cu o _pham_vi da chet vi khoa ca duoc suy ra truoc), y nghia dot bien giu nguyen
    ("bo kiem cau noi 12h", HC, "twelve = _cau_noi_12h(c, cfg) or _cau_noi_12h(cau, cfg)", "twelve = False"),
    ("moc_gio_truoc rong", ONT, "    moc_gio_truoc: [đến,", "    moc_gio_truoc: []\n    moc_gio_truoc_x: [đến,"),
    ("tra lai '주간' tron", ONT, 'day shift, "주간조",', 'day shift, "주간", "주간조",'),
    ("tra lai '교대'", ONT, 'tu_ca: [ca, shift, "조"]', 'tu_ca: [ca, shift, "조", "교대"]'),
    ("tu_dem rong", ONT, "    tu_dem: [mức,", "    tu_dem: []\n    tu_dem_x: [mức,"),
    ("don_vi_nhan rong", ONT, "    don_vi_nhan: [k,", "    don_vi_nhan: []\n    don_vi_nhan_x: [k,"),
    # BAI 40 SUA 4 (S3): moc theo ma moi, y nghia dot bien giu nguyen
    ("bo kiem dau am", HC, "if _GACH_TRUOC.search(n, max(0, m.start() - _CUA_SO), m.start()):", "if False:"),
    ("bo luoi _CUM_DON", HC, "        cum = list(_CUM_DON.finditer(n))", "        pass"),
    # BAI 40 SUA 4 (S3): moc theo ma moi, y nghia dot bien giu nguyen
    ("_RANH_MA rong", HC, '_RANH_MA = frozenset(_DAU_RANH_MA)', '_RANH_MA = frozenset("")'),
    ("bo strptime dd-mm-yyyy", HC, 'datetime.strptime(nv, "%d-%m-%Y")', 'datetime.strptime(nv, "%d-%m-%Y#")'),
]
GOC = set(DAT_TEN)
tmp = tempfile.mkdtemp(prefix="sun_b655s1t3_db_")
try:
    for ten, f, cu, moi in DOT_BIEN:
        d = os.path.join(tmp, "c")
        if os.path.exists(d):
            shutil.rmtree(d)
        shutil.copytree(os.path.join(BACKEND, "app"), os.path.join(d, "app"))
        p = os.path.join(d, f)
        with open(p, encoding="utf-8") as fh:
            s = fh.read()
        if s.count(cu) != 1:
            check("E dot bien %r: moc khong duy nhat (%d)" % (ten, s.count(cu)), False, cu)
            continue
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(s.replace(cu, moi, 1))
        env = dict(os.environ, B655S1T3_CAY=d)
        r = subprocess.run([sys.executable, os.path.abspath(__file__)], cwd=d, capture_output=True, text=True,
                           timeout=300, env=env)
        try:
            dat = set(json.loads(r.stdout.strip().splitlines()[-1]))
        except Exception:  # noqa: BLE001
            dat = set()
        do = sorted(GOC - dat)
        check("E dot bien %r bi bat (%d ca do)" % (ten, len(do)), len(do) >= 1, r.stderr[-300:])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

for x in NEN:
    print("NEN ", x)
print("GHI CHU  E dot bien bi bat %d/%d, NEN %d (khong tinh diem)" % (
    sum(1 for t in DAT_TEN if t.startswith("E dot bien")), len(DOT_BIEN), len(NEN)))
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
