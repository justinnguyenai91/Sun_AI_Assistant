# -*- coding: utf-8 -*-
"""B64-0 tester — ca co tinh lam hong trung tam thoi gian (khong sua ma san pham).

  (1) mong doi TINH TAY: cuoi nam 31/12/2026, dau nam 01/01/2027, thang 2 thuong/nhuan, tuan T2-CN vat nam, quy
  (2) find() cu (7c7fb58, doc bang git show vao mkdtemp) == find() moi tren moi chuoi trong tests/ + tests/eval/
  (3) bat bien find <-> hieu_thoi_gian tren cung kho cau
  (4) chia nhom / hoi_lai: bat nham ("theo tuan tu", "moi ngay lam 2 ca"), bo sot, cum chong, nhieu cum, en/ko
  (5) bo_cum_thoi_gian giu dung phan con lai; span khop cau goc
  (6) CHO_PHEP: file moi / dong vuot muc BI BAT (chay tren ban sao trong mkdtemp, khong dong vao worktree)
  (7) ReDoS ky tu lap; today=None doc gio_vn.hom_nay (gia)
Khong goi Groq / MES. Chay:  python tests/test_thoi_gian_chung_tester.py   (tu thu muc Backend).
"""
import ast
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import importlib.util
from datetime import date

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import gio_vn  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def rut(cau, today):
    return [(x["loai"], x["from"], x["to"], x["do_chi_tiet"]) for x in te.hieu_thoi_gian(cau, today)]


M, H, C = "moc", "hoi_lai", "chia_nhom"
CN = date(2026, 12, 31)    # thu 5
DN = date(2027, 1, 1)      # thu 6
T2N = date(2028, 2, 29)    # thu 3, nam nhuan
T3N = date(2028, 3, 1)     # thu 4
T3T = date(2027, 3, 1)     # thu 2, nam thuong
TH2 = date(2026, 12, 28)   # thu 2
CN3 = date(2027, 1, 3)     # chu nhat

# (ngay, cau, [(loai, from, to, do_chi_tiet)]) — tinh tay tu lich
TAY = [
    (CN, "hôm qua", [(M, "2026-12-30", "2026-12-30", "ngay")]),
    (CN, "tuần này", [(M, "2026-12-28", "2027-01-03", "tuan")]),          # tuan vat nam T2 28/12 - CN 03/01
    (CN, "tuần trước", [(M, "2026-12-21", "2026-12-27", "tuan")]),
    (CN, "this week", [(M, "2026-12-28", "2027-01-03", "tuan")]),
    (CN, "tháng này", [(M, "2026-12-01", "2026-12-31", "thang")]),
    (CN, "tháng trước", [(M, "2026-11-01", "2026-11-30", "thang")]),
    (CN, "quý này", [(M, "2026-10-01", "2026-12-31", "quy")]),
    (CN, "quý trước", [(M, "2026-07-01", "2026-09-30", "quy")]),
    (CN, "năm nay", [(M, "2026-01-01", "2026-12-31", "nam")]),
    (CN, "năm ngoái", [(M, "2025-01-01", "2025-12-31", "nam")]),
    (CN, "7 ngày gần nhất", [(M, "2026-12-25", "2026-12-31", "khoang")]),
    (CN, "thứ 2 tuần này", [(M, "2026-12-28", "2026-12-28", "ngay")]),
    (CN, "tháng 2", [(M, "2026-02-01", "2026-02-28", "thang")]),
    (DN, "hôm qua", [(M, "2026-12-31", "2026-12-31", "ngay")]),
    (DN, "tuần này", [(M, "2026-12-28", "2027-01-03", "tuan")]),
    (DN, "tuần trước", [(M, "2026-12-21", "2026-12-27", "tuan")]),
    (DN, "tháng này", [(M, "2027-01-01", "2027-01-31", "thang")]),
    (DN, "tháng trước", [(M, "2026-12-01", "2026-12-31", "thang")]),
    (DN, "quý này", [(M, "2027-01-01", "2027-03-31", "quy")]),
    (DN, "quý trước", [(M, "2026-10-01", "2026-12-31", "quy")]),
    (DN, "last quarter", [(M, "2026-10-01", "2026-12-31", "quy")]),
    (DN, "năm nay", [(M, "2027-01-01", "2027-12-31", "nam")]),
    (DN, "năm ngoái", [(M, "2026-01-01", "2026-12-31", "nam")]),
    (DN, "last year", [(M, "2026-01-01", "2026-12-31", "nam")]),
    (DN, "7 ngày gần nhất", [(M, "2026-12-26", "2027-01-01", "khoang")]),
    (DN, "tháng 12", [(M, "2026-12-01", "2026-12-31", "thang")]),
    (CN3, "7 ngày gần nhất", [(M, "2026-12-28", "2027-01-03", "tuan")]),     # dung tron tuan T2-CN
    (CN3, "tuần này", [(M, "2026-12-28", "2027-01-03", "tuan")]),
    (TH2, "tuần này", [(M, "2026-12-28", "2027-01-03", "tuan")]),
    (TH2, "từ đầu tuần", [(M, "2026-12-28", "2026-12-28", "ngay")]),
    (T2N, "hôm qua", [(M, "2028-02-28", "2028-02-28", "ngay")]),
    (T2N, "tuần này", [(M, "2028-02-28", "2028-03-05", "tuan")]),
    (T2N, "tháng này", [(M, "2028-02-01", "2028-02-29", "thang")]),
    (T2N, "tháng trước", [(M, "2028-01-01", "2028-01-31", "thang")]),
    (T2N, "quý này", [(M, "2028-01-01", "2028-03-31", "quy")]),
    (T2N, "quý trước", [(M, "2027-10-01", "2027-12-31", "quy")]),
    (T2N, "7 ngày gần nhất", [(M, "2028-02-23", "2028-02-29", "khoang")]),
    (T2N, "tháng 12", [(M, "2027-12-01", "2027-12-31", "thang")]),
    (T3N, "hôm qua", [(M, "2028-02-29", "2028-02-29", "ngay")]),
    (T3N, "tháng trước", [(M, "2028-02-01", "2028-02-29", "thang")]),    # nhuan: 29 ngay
    (T3N, "last month", [(M, "2028-02-01", "2028-02-29", "thang")]),
    (T3T, "hôm qua", [(M, "2027-02-28", "2027-02-28", "ngay")]),
    (T3T, "tháng trước", [(M, "2027-02-01", "2027-02-28", "thang")]),    # thuong: 28 ngay
    (T3T, "tuần trước", [(M, "2027-02-22", "2027-02-28", "tuan")]),
    (T3T, "từ đầu tuần", [(M, "2027-03-01", "2027-03-01", "ngay")]),
    (CN, "tháng 2 năm 2100", [(M, "2100-02-01", "2100-02-28", "thang")]),  # 2100 khong nhuan
    (CN, "tháng 2 năm 2000", [(M, "2000-02-01", "2000-02-29", "thang")]),  # 2000 nhuan
    (CN, "ngày 29/02/2028", [(M, "2028-02-29", "2028-02-29", "ngay")]),
    (CN, "29/02/2100", []),
    (CN, "30/2/2028", []),
    (CN, "31/4/2026", []),
    (CN, "29/02/2026", []),
]


def case_tay():
    for d, cau, mong in TAY:
        got = rut(cau, d)
        check("(1) %s @ %s" % (cau, d), got == mong, got)


def case_bien_gioi_do_chi_tiet():
    # khoang vat nam khong duoc tron 'thang'/'nam'
    check("(1) do_chi_tiet 28/12-03/01 la tuan", te._do_chi_tiet(date(2026, 12, 28), date(2027, 1, 3)) == "tuan")
    check("(1) do_chi_tiet 01/01-31/01 la thang", te._do_chi_tiet(date(2027, 1, 1), date(2027, 1, 31)) == "thang")
    check("(1) do_chi_tiet 01/02-29/02/2028 la thang", te._do_chi_tiet(date(2028, 2, 1), date(2028, 2, 29)) == "thang")
    check("(1) do_chi_tiet 01/02-28/02/2028 la khoang", te._do_chi_tiet(date(2028, 2, 1), date(2028, 2, 28)) == "khoang")
    check("(1) do_chi_tiet 01/01-31/03 la quy", te._do_chi_tiet(date(2027, 1, 1), date(2027, 3, 31)) == "quy")
    check("(1) do_chi_tiet 01/01-30/06 la khoang", te._do_chi_tiet(date(2027, 1, 1), date(2027, 6, 30)) == "khoang")
    check("(1) do_chi_tiet 02/01-31/12 la khoang", te._do_chi_tiet(date(2027, 1, 2), date(2027, 12, 31)) == "khoang")
    check("(1) do_chi_tiet 29/12-04/01 (T3-T2) la khoang", te._do_chi_tiet(date(2026, 12, 29), date(2027, 1, 4)) == "khoang")
    check("(1) do_chi_tiet 01/01-31/12 la nam", te._do_chi_tiet(date(2028, 1, 1), date(2028, 12, 31)) == "nam")


# ---------------------------------------------------------------- kho cau that + so find cu
def _chuoi_tu_cay(obj, out):
    if isinstance(obj, str):
        out.add(obj)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _chuoi_tu_cay(k, out)
            _chuoi_tu_cay(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _chuoi_tu_cay(v, out)


KHO_CAU_FILE = os.path.join(BACKEND, "tests", "fixtures", "kho_cau_thoi_gian_16eff9e.json")


def kho_cau():
    """Kho cau CO DINH (HOA-e470fff). Truoc: moi chuoi 3..300 ky tu trong tests/*.py + yaml -> kho DOI moi khi ai them
    test (8afa3d8 them 'TOKDV-SVC-T2-0000' -> find cu 7c7fb58 nem ValueError nam 0, find moi/prod tra None: khong phai
    loi san pham). Nay doc tu file du lieu: chinh tap chuoi do doan cu sinh tai 16eff9e (ban chay DAT cuoi cung cua bo
    nay). File thieu / hong -> loi to (khong im lang roi xuong kho rong). Them cau moi vao `them` o case_find_cu_moi,
    hoac sinh file moi CO CHU Y: python tests/test_thoi_gian_chung_tester.py --tao-kho <duong_dan.json>."""
    with open(KHO_CAU_FILE, encoding="utf-8") as fh:
        kho = json.load(fh)
    assert isinstance(kho, list) and all(isinstance(x, str) for x in kho), "kho cau hong"
    return kho


def _quet_kho_tu_tests():
    """Dung CHI de sinh file kho cau (--tao-kho): quet tests/ nhu ban cu."""
    import yaml
    out = set()
    td = os.path.join(BACKEND, "tests")
    for goc, _d, files in os.walk(td):
        for fn in files:
            p = os.path.join(goc, fn)
            try:
                if fn.endswith(".py") and fn != os.path.basename(__file__):
                    tree = ast.parse(open(p, encoding="utf-8").read())
                    for n in ast.walk(tree):
                        if isinstance(n, ast.Constant) and isinstance(n.value, str):
                            out.add(n.value)
                elif fn.endswith((".yaml", ".yml")):
                    _chuoi_tu_cay(yaml.safe_load(open(p, encoding="utf-8")), out)
            except Exception:  # noqa: BLE001
                continue
    return sorted(s for s in out if 3 <= len(s) <= 300 and "\x00" not in s)


def nap_find_cu(tmp):
    """Nap time_expressions.py + yaml o 7c7fb58 qua git show (chi doc) vao thu muc tam."""
    os.makedirs(os.path.join(tmp, "app", "planner"))
    os.makedirs(os.path.join(tmp, "app", "config"))
    for rel, dst in (("Backend/app/planner/time_expressions.py", "app/planner/time_expressions.py"),
                     ("Backend/app/config/time_expressions.yaml", "app/config/time_expressions.yaml")):
        r = subprocess.run(["git", "show", "7c7fb58:" + rel], capture_output=True, cwd=BACKEND)
        if r.returncode != 0:
            return None
        with open(os.path.join(tmp, dst), "wb") as fh:
            fh.write(r.stdout)
    spec = importlib.util.spec_from_file_location("te_cu_7c7fb58", os.path.join(tmp, "app", "planner", "time_expressions.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# B64-5 doi find() CO CHU DICH (ke hoach B64-5-planner.md): tuan ISO, "<ky> hien tai / ngoai / vua roi",
# "2025-Q1", khoang thang ISO / MM/YYYY tieng Anh; "truoc/sau ngay X", "tuan 3" tran -> hoi lai (None).
# Chi tha cac khac biet DO chinh cac muc nay sinh ra; khac biet nao khac van tinh la loi.
_B64_5_KY = re.compile(r"hi[eệ]n|current|ngoái|v[uừ]a", re.I)


_CHIA_CUA = re.compile(r"^(?:theo|by|per|m[oỗ]i|each|every)\s+\S+\s+(?:c[uủ]a|of|trong|in)$", re.I)


def _chia_cua_moc_ro(x, ds):
    # "<tu dan> <don vi> cua" ngay truoc mot moc ro (khong phai 'now'): day la chia trong ky da noi ro
    if not _CHIA_CUA.match(x["text"].strip()):
        return False
    e = x["span"][1]
    return any(y["loai"] == "moc" and y["key"] != "now" and 0 <= y["span"][0] - e <= 2 for y in ds)


# B64-5c doi find() CO CHU DICH (ke hoach B64-5c-planner.md). Mien tru HEP: chi khoa moi, chi khi cum
# khop TRON dang da duyet, va ky cu thuoc dung loai da biet (ca nam / None / cung khoang ma cum hep hon /
# mot thang nuot hai dau ngay). Khac biet nao khac van la loi.
_B64_5C_NAM_TRUOC = re.compile(
    r"(?:n[aă]m|c[uủ]a|tr[oò]ng|year|in|of)\W*\d{4}\W*"
    r"(?:th[aá]ng\W*\d{1,2}|qu[yý]\W*(?:[1-4]|i{1,3}|iv)|month\W*\d{1,2}|q[1-4]|quarter\W*[1-4]|[a-z]{3,9})", re.I)
_B64_5C_KHOANG_NGAY = re.compile(
    r"(?:t[uừ]\s*)?(?:ng[aà]y\s*)?\d{1,2}\s*th[aá]ng\s*\d{1,2}(?:\s*(?:/|n[aă]m)\s*\d{4})?\s*\S{1,3}\s*"
    r"(?:ng[aà]y\s*)?\d{1,2}\s*th[aá]ng\s*\d{1,2}(?:\s*(?:/|n[aă]m)\s*\d{4})?", re.I)
_B64_5C_N_THANG = re.compile(
    r"\d{1,2}\s*th[aá]ng\s*(?:[dđ][aầ]u|cu[oố]i)\s*(?:c[uủ]a\s*)?n[aă]m\s*\d{4}"
    r"|(?:first|last)\s+\d{1,2}\s+months?\s+(?:of|in)\s+(?:(?:the\s+)?year\s+)?\d{4}", re.I)
_B64_5C_TIEN_TO = r"(?:n[aă]m|c[uủ]a|tr[oò]ng)\s*(?:19|20)\d{2}\s*(?:[-–,]\s*)?"
_B64_5C_NAM_TRUOC_NGAY = re.compile(_B64_5C_TIEN_TO + r"th[aá]ng\s*\d{1,2}\s*(?:,\s*)?ng[aà]y\s*\d{1,2}", re.I)
_B64_5C_NAM_TRUOC_KHOANG = re.compile(_B64_5C_TIEN_TO + r"(?:t[uừ]\s*)?th[aá]ng\s*\d{1,2}\s*\D{1,12}?\d{1,2}", re.I)


def _b64_5c_doi_co_chu_dich(a, b):
    # ky tu rong 0 giua cac tu (dan tu Zalo/Excel): mau YAML nhan qua @KT@, \s o day thi khong
    k, t = b["key"], re.sub("[​-‍⁠﻿]", " ", b["text"])
    if k in ("month_year", "quarter_year") and _B64_5C_NAM_TRUOC.fullmatch(t):
        # cu: ca nam / None; thang/quy TRAN bo qua nam nguoi dung ghi ("thang 9" trong "cua 2026 thang 9" ->
        # 9/2027 khi hom nay 29/02/2028); hoac CUNG khoang ma cum hep hon ("2025 Q3" trong "in 2025 Q3")
        return a is None or a["key"] == "year" or (
            a["key"] in ("month", "quarter") and not re.search(r"\d{4}", a["text"])) or (
            a["key"] == "quarter_year" and (a["from"], a["to"]) == (b["from"], b["to"]))
    if k == "date_range" and _B64_5C_KHOANG_NGAY.fullmatch(t):
        # cu: mot thang / mot ngay / khoang thang lech ("thang 12 nam 2025 den 5") — nuot hai dau ngay
        return a is None or a["key"] in ("month", "month_year", "day_text", "month_span")
    if k == "month_span" and _B64_5C_N_THANG.fullmatch(t):
        # cu: hoi lai "N thang" tran (None), ca nam (7c7fb58 chua co bare_n_period), hoac "last N months"
        # bo mat "of <nam>"
        return a is None or a["key"] in ("year", "last_n_months")
    if k.startswith("last_n_") and t.startswith("지난"):
        return a is None
    # B64-5c vong 2 (tester B64-5c): cac cach viet duoi day truoc mat nam / mat ky / dao khoang
    if k == "quarter_year" and re.fullmatch(r"q[1-4]\s*n[aă]m\s*\d{4}", t, re.I):
        return a is None or a["key"] == "year"          # "Q3 nam 2026": cu ra ca nam
    if k == "day_text" and _B64_5C_NAM_TRUOC_NGAY.fullmatch(t):
        return a is None or a["key"] == "year"          # "nam 2026 thang 9 ngay 5": cu ra ca nam
    if k == "month_span" and _B64_5C_NAM_TRUOC_KHOANG.fullmatch(t):
        # cu: "thang 9 den thang 12" bo mat nam dung truoc -> cung thang, nam bat ky
        return a is None or (a["key"] == "month_span" and (a["from"][5:], a["to"][5:]) == (b["from"][5:], b["to"][5:]))
    if k == "date_range" and re.search(r"[a-z]\s+(?:to|until|through|thru)\s+\d|\d\s+(?:to|until|through|thru)\s+[a-z]", t, re.I):
        # "3 September to 20 September": cu lay ca thang (ten thang dau) hoac mot ngay ("September 20, 2025")
        return a is None or a["key"] in ("month", "month_year", "day_text")
    # B64-5c vong 3: "3/9/2026 - 20/9/2026" khong "tu" — cu chi lay ngay dau (day_full); "nam 2026 quy 3 den
    # quy 4" — cu ra ca nam / mot quy
    if k == "date_range" and re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}\s*\S{1,3}\s*\d{1,2}/\d{1,2}/\d{4}", t):
        # S1 21/10 (lo ra khi test_b87 them cau co HAI ky "Thang 9/2026 ...; ky 01/10/2026 – 07/10/2026"): chinh
        # 7587483 (vong 3 nay) them mau khoang D/M/Y, mau nay dung truoc month_year trong YAML nen cau co ca hai
        # thi moi lay khoang, cu lay thang (bisect 335e823 -> 7587483). Co chu dich cua vong 3, khong phai hoi quy;
        # cau nhieu ky thuoc khung tang 1 (B102), find() chi tra mot ky.
        return a is None or (a["key"] == "day_full" and a["from"] == a["to"] == b["from"]) or (
            a["key"] == "month_year" and a["text"] not in b["text"])
    # vong 4 (reviewer): moi dang khoang quy co nam ("Q3 den Q4 nam 2026", "Q3 2025 den Q4 2026") — cu mot quy / ca nam
    # vong 5: them dang Han "2026년 3분기 ~ 4분기" (cu chi ra 3분기) — dung hai dau 분기
    if k == "month_span" and (len(re.findall(r"(?:qu[yý]|(?<![a-z0-9])q)\s*(?:[1-4]|iv|i{1,3})\b", t, re.I)) == 2
                              or len(re.findall(r"\d\s*분기", t)) == 2
                              or re.fullmatch(_B64_5C_TIEN_TO + r"qu[yý]\s*\w+\s*\D{1,12}?\s*\w+", t, re.I)):
        return a is None or a["key"] in ("year", "quarter", "quarter_year")
    if k == "date_range" and a is not None and a["key"] == "date_range" and int(b["from"][:4]) + 1 == int(b["to"][:4]):
        # "tu 20/12 den 5/1": cu tu dao thanh 05/01-20/12 cung nam (hoac 01/01-31/12); moi vat nam
        return a["from"][:4] == a["to"][:4] and a["from"][5:] == b["to"][5:] and a["to"][5:] == b["from"][5:]
    return False


_B65_8_GACH = "\\-\u2010-\u2015\u2212~\uff5e\u301c"


def _b65_8_doi_co_chu_dich(s, a, b):
    # B65-8 L2 (dieu phoi 17/10): find() them co "tuong_lai": True khi ca ky sau hom nay -> phan con lai phai y het cu
    if b is not None and b.get("tuong_lai") is True:
        b0 = {k: v for k, v in b.items() if k != "tuong_lai"}
        if a == b0 or _b65_8_doi_co_chu_dich(s, a, b0):
            return True
    # L2: khung gio ("tu 19h04 den 20h04", "7pm to 8pm") = mot ngay + gio_tu/gio_den; cu khong doc (None) hoac doc
    # ngay chua khung do (vd "hom qua")
    if b is not None and b["key"] == "time_window" and b.get("gio_tu") and (
            a is None or a["from"] <= b["from"] <= a["to"]):
        return True
    # L2: "nay" giua cau co dau = hom nay (cu None); "nay mai" dau cau khong con la hom nay
    if b is not None and a is None and b["key"] == "today" and b["text"].lower() == "nay":
        return True
    if b is None and a is not None and a["key"] == "today" and a["text"].lower() == "nay" \
            and re.match(r"\s*nay\W*mai\b", s, re.I):
        return True
    # B65-8 L1 (planner 16/10/2026): ngay DINH trong ma chu-so ("3/9/2026-5", "LOT-2026-10-04-A123", "PO 20/9/2026-001")
    # bo qua -> None, khong con lay ngay cua ma.
    if b is None and a is not None and a["key"] == "day_full" and a["text"] in s:
        i = s.index(a["text"])
        truoc, sau = s[max(0, i - 2):i], s[i + len(a["text"]):i + len(a["text"]) + 2]
        return bool(re.fullmatch(r"[a-z0-9][%s]" % _B65_8_GACH, truoc, re.I)
                    or re.match(r"[%s]?[a-z0-9]" % _B65_8_GACH, sau, re.I))
    # "01-31/08/2026" (gon hai ngay chung thang): truoc chi ra ngay cuoi 31/08 (thu hep), nay ca khoang
    if b is not None and a is not None and a["key"] == "day_full" and b["key"] == "date_range":
        return a["from"] == b["to"] and b["from"][:7] == b["to"][:7]
    # "tu quy 3 toi het quy 4 nam nay": truoc ra ca nam nay (mat "quy 3 .. quy 4"), nay Q3..Q4
    if b is not None and a is not None and a["key"] == "this_year" and b["key"] == "month_span" \
            and a["from"] <= b["from"] and b["to"] <= a["to"]:
        return True
    # H34 ky lien: "2026년 7월과 8월", "thang 9 va quy 4 nam 2026": truoc chi lay MOT ky (mat ky con lai), nay gop
    # thanh mot khoang lien (nhom lien) chua ky cu va trung mot dau
    if b is not None and a is not None and b["key"] == "month_span" and \
            a["key"] in ("month", "month_year", "quarter", "quarter_year"):
        return (b["from"] <= a["from"] and a["to"] <= b["to"] and (a["from"], a["to"]) != (b["from"], b["to"])
                and (a["from"] == b["from"] or a["to"] == b["to"]) and bool(re.search(r"[과와,]|và|and", s, re.I)))
    # "quy 03 nam 2026" (so 0 dung dau), "Q3 nam 2026 toi thang 11": truoc chi doc "nam 2026" (ca nam, nuot ky
    # nho hon), nay doc ky nho nam TRONG nam do va cum moi chua nguyen cum "nam 2026" cu
    # vong 2: + thang / nua nam ghep voi nam tuong doi ("3월 올해", "nua nam dau nam nay")
    if b is not None and a is not None and a["key"] in ("year", "this_year", "last_year") and b["key"] in (
            "quarter_year", "month_span", "month_year", "month_last_year", "half_year") \
            and a["from"] <= b["from"] and b["to"] <= a["to"] and a["text"] in b["text"]:
        return True
    # dieu phoi 16/10: cach noi truoc khong doc duoc — quy so thu tu ("3rd quarter", "quarter 3"), nua nam (H1/H2,
    # nua dau/cuoi nam, first half, 상/하반기). Truoc None hoac ca nam chua no -> nay dung ky nho do.
    if b is not None and _B65_8_MOI.search(b["text"]) and (a is None or (a["from"] <= b["from"] and b["to"] <= a["to"])):
        return True
    # B65-8 L1 vong 2 (tester): nam sau / nam kia la muc MOI. Truoc: cum nam khong doc (None) hoac "작년" trong
    # "재작년" ra nam ngoai; ky nho kem nam sau/kia ("quy 4 nam sau", "내년 1분기") truoc lay ky do cua NAM NAY.
    if b is not None and b["key"] in ("next_year", "year_before_last"):
        return a is None or (b["key"] == "year_before_last" and a["key"] == "last_year" and a["text"] in b["text"])
    if b is not None and a is not None and _B65_8_NAM_TD.search(b["text"]) and a["text"] in b["text"] \
            and a["key"] in ("month", "quarter", "half_year", "month_span", "last_year", "month_last_year", "quarter_year"):
        return True
    # "6 thang dau nam sau": truoc hoi lai (N thang khong nam) -> nay N thang cua nam do
    if b is not None and a is None and b["key"] in ("month_span", "half_year") and _B65_8_NAM_TD.search(b["text"]):
        return True
    # "quy 4 nam ngoai va quy 1 nam nay": truoc ca "nam nay", nay gop hai ky lien qua nam (H34)
    if b is not None and a is not None and a["key"] in ("this_year", "last_year") and b["key"] == "month_span":
        return a["text"] in b["text"] and bool(re.search(r"\b(?:và|va|and)\b|,", b["text"], re.I))
    return False


_B65_8_NAM_TD = re.compile(r"n[aă]m\s*(?:sau|t[oớ]i|kia|tr[uư][oớ]c\s*n[uữ]a)|sang\s+n[aă]m|next\s+year|year\s+before\s+last"
                           r"|내년|명년|재작년|지지난해", re.I)
_B65_8_MOI = re.compile(r"\b(?:[1-4](?:st|nd|rd|th)|first|second|third|fourth)\s+quarter\b|\bquarter\s+[1-4]\b"
                        r"|(?<![a-z0-9])h[12](?![a-z0-9])|n[uửứ]a\s+(?:[dđ][aầ]u|cu[oố]i|sau)|\bhalf\b|[상하]반기", re.I)


# B65-8b (Muse Q1-Q5): cach noi truoc khong doc duoc (None / ky sai) nay co moc. Chi tha khi chinh cum moi khop dung dang da
# duyet (viet tat hqua / hom wa / tuan trc, sang-chieu-trua nay, ngay tran D.M / D/M / "ngay D-M", nua nam + 6 thang dau-cuoi
# nam khong nam = nam nay, ngay mai / sang mai / ngay kia / tuan sau / thang sau / 내일 / 다음 주..., "thang N toi").
_B65_8B_MOI = re.compile(
    r"\bhqua\b|\bh[oô]m\s*wa\b|tu[aầ]n\s*trc\b|(?:s[aáâ]ng|chi[eề]u|tr[uư]a)\s*nay\b"
    r"|^(?:\d{1,2}[/.]\d{1,2})$|^ng[aà]y\s*\d{1,2}\s*[-/.]\s*\d{1,2}$|^(?:h[oô]m|v[aà]o|on)\s*\d{1,2}[/.]\d{1,2}$"
    r"|ng[aà]y\s*(?:mai|kia|m[ố]t)|(?:s[aáâ]ng|chi[eề]u|t[ốồ]i)\s*mai|\btomorrow\b|내일|모레|day\s+after\s+tomorrow"
    r"|tu[aầ]n\s*(?:sau|t[oớ]i)|th[aá]ng\s*(?:sau|t[oớ]i)|\bnext\s+(?:week|month)\b|다음\s*(?:주|달)"
    r"|^n[uửứ]a\s*(?:[dđ][aầ]u|cu[oố]i|sau)\s*n[aă]m$|^[상하]반기$"
    r"|^th[aá]ng\s*\d{1,2}\s*(?:s[aắ]p\s*)?(?:t[oớ]i|sau)$"
    r"|^\d{1,3}\s*th[aá]ng\s*(?:[dđ][aầ]u|cu[oố]i)\s*n[aă]m$", re.I)
_B65_8B_KEY = frozenset({"yesterday", "last_week", "today", "day_month", "day_month_gach", "half_year", "month_span", "month_next",
                         "tomorrow", "day_after_tomorrow", "next_week", "next_month", "weekday_last_week"})


def _b65_8b_doi_co_chu_dich(s, a, b):
    if b is None:
        return False
    b0 = {k: v for k, v in b.items() if k != "tuong_lai"}
    if a == b0:
        return True
    if b["key"] not in _B65_8B_KEY or not _B65_8B_MOI.search(b["text"].strip()):
        return False
    # cu: khong doc (None), hoac ra ky KHAC cho cung cum ("thang 12 toi" cu = 12/2025 key month; "nua dau nam" cu hoi lai)
    # Hoac cau co NHIEU cum thoi gian (cum cu van con trong cau): find lay cum dung dau theo thu tu YAML nen cum moi doc
    # duoc ("tuan trc") co the dung truoc cum cu ("어제") — da la hanh vi cua find, khong phai loi moi.
    return a is None or a["key"] in ("month", "now", "month_year", "year", "today") or (
        a["key"] == b["key"]) or a["text"] in s


_THANG_EN = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]


def _b65_8bb_doi_co_chu_dich(s, d, a, b):
    """B65-8b-b (HEP, theo key + mau + moc): (1) 'tu DAU thang N toi nay' / 'since early|the beginning|start of <Thang>' /
    'from early .. to now' / 'N월 초부터 지금' : cu month_to_date(01 thang nay) | month | month_year -> moi since_month
    ngay 1 thang N den hom nay. (2) 'tu dau thang 13' / 'thang 0' : cu month_to_date -> moi None. (3) 'tuan' tieng Han dinh
    chu khac: 이번 주요 / 지난 주문 : cu this_week/last_week -> moi None."""
    a_key = a.get("key") if isinstance(a, dict) else None
    if b is None:
        # B79 v2: + so thang 3+ chu so ("tu dau thang 100", cau trong test_b79_tester) — cung lop thang khong hop le
        if a_key == "month_to_date" and re.search(r"t[uừ]\s*[dđ][aầ]u\s*th[aá]ng\s*(?:0+|1[3-9]|[2-9]\d|\d{3,})\b", s, re.I):
            return True
        if a_key in ("this_week", "last_week") and re.search(r"(?:이번|지난|저번)\s*주(?:요|문)", s):
            return True
        return False
    if b.get("key") != "since_month" or a_key not in ("month_to_date", "month", "month_year"):
        return False
    if b["to"] != d.isoformat() or not b["from"].endswith("-01"):
        return False
    m = None
    mv = re.search(r"t[uừ]\s*[dđ][aầ]u\s*th[aá]ng\s*(1[0-2]|0?[1-9])\b", s, re.I) if a_key == "month_to_date" else None
    if mv:
        m = int(mv.group(1))
    me = re.search(r"\b(?:since|from)\s+(?:early|the\s+(?:beginning|start)\s+of)\s+(" + "|".join(_THANG_EN) + r")\b", s, re.I)
    if me and a_key in ("month", "month_year"):
        m = _THANG_EN.index(me.group(1).lower()) + 1
    # B79 (QUYET S1 21/10): "N월 초부터" KHONG "지금" cung = tu ngay 1 thang N toi hom nay (cu: CA thang N, ke ca ngay
    # chua toi) — cung luat hep o tren (since_month, from ngay 1, to hom nay, dung thang).
    # cu co the doc "9월초부터" (dinh lien) thanh month_to_date "월초부터" (bo so thang) -> cung tha nhu nhanh vi
    mk = (re.search(r"(1[0-2]|0?[1-9])\s*월\s*초\s*부터(?:\s*(?:지금|현재))?", s)
          if a_key in ("month", "month_year", "month_to_date") else None)
    if mk:
        m = int(mk.group(1))
    return m is not None and int(b["from"][5:7]) == m


def _b58tg_doi_co_chu_dich(s, d, a, b):
    """KHOAN-B58-THOIGIAN-V3 (HEP: key moi + key cu + dang text, moi lop 1 ly do).
    D1 moi=day_text cu=month (en): "14 October" — cu chi doc thang, mat ngay; dang ngay + ten thang day du, khong nam, cung thang voi cu.
    D2 moi=day_text cu=month_year (en): "14 Oct 2026" — cu chi doc thang+nam, mat ngay; dang ngay + thang (day du/viet tat) + nam, cung thang/nam voi cu.
    E  moi=day_full cu=month_year (ko): "2026nyeon 10wol 15il" — cu chi doc thang+nam, mat ngay; dang Han nam-thang-ngay day du, cung nam/thang voi cu.
    F  moi=day_text cu=year (vi): "nam 2026 thang 9 ngay 5" — cu lay ca nam, im lang mat ngay; cau co nam+thang+ngay ro va ngay moi dung ngay do.
    G  moi=day_month cu=None (en): "Copy until 13/10" — cu khong doc D/M sau gioi tu en; dang gioi tu + D/M dung trong text moi.
    Lop H (YYYY/MM/DD) KHONG dang ky: mau da bo khoi trung tam (gia tri du lieu) nen moi == cu == None.
    Lop A/B/C ("may" tran = may tieng Viet) KHONG dang ky: loi that, da sua tan goc o trung tam.
    KHOAN-B58-THOIGIAN-V4 classes (narrow: new key + old key + text shape, one reason each):
    R4 new=date_range, old=None/month/month_year/day_text (en): the text states a day range with
       full or abbreviated month names (both ends named, or one shared month); the old reader
       kept only one end or only the month, silently narrowing the period the user stated.
    V4 new=day_text, old=None (en): the matched text is exactly an abbreviated month name
       (jan..dec, sept, optional dot) plus a day (optional st/nd/rd/th) plus an optional year,
       outside any range/since structure, and the new day is exactly that date; the old reader
       did not read abbreviated month names at all, so the day was lost.
    T4 new=month, old=day_text (en): the day digits in the text are the integer part of a
       decimal number ("October 14.5 hours"), not a day; the old reader invented day 14, the
       new one keeps only the month the text actually names.
    S4 new=month, old=day_text (en): "since <day>" ("since 5 October") is not a single day;
       the new reader drops the invented day and keeps only the month.
    N4 new=None, old=day_text (en): the old single day sat inside a since phrase, a decimal
       number, or a JS Date.toString value (hh:mm:ss + GMT offset); all three are removals
       required by V4 groups S/T/U, so the new reader returns None.
    KHOAN-B58-THOIGIAN-V5 classes (narrow: new key + old key + text shape, one reason each):
    W5 new=day_text, old=year (vi): the string states a year ("nam/cua/trong YYYY", with or
       without diacritics, only spaces/comma/dash between) right before "thang M ngay D";
       the old reader kept only the year and silently lost the stated day, so the new one
       returns exactly that day (from == to) in the stated year, and the date must exist.
    J5 new=date_range, old=month (mixed): the string states an EN day range with an
       explicit year BEFORE a separate VI "thang M" phrase; the old reader kept only that
       later month, the new one returns the range stated first, with ends matching the
       days/months/year written in the range text.
    W5b new=None, old=year (vi): same year-first phrase as W5 but the day carries a
       second, different year tail ("/YYYY", "-YYYY" or "nam YYYY"); two stated years
       conflict, so the new reader asks back (the centre's month_year_mo_ho rule)
       instead of silently keeping one day, while the old reader kept the first year."""
    if b is None:
        # W5b: old kept the first stated year; the phrase also states a conflicting
        # second year right after the day, so the new reader asks back (None).
        if isinstance(a, dict) and a.get("key") == "year":
            m = re.search(r"(?:n[a\u0103]m|c[u\u1EE7]a|tr[o\u00F2]ng)\s*((?:19|20)\d{2})\s*(?:[-\u2013,]\s*)?th[a\u00E1]ng\s*(?:1[0-2]|0?[1-9])\s*(?:,\s*)?ng[a\u00E0]y\s*\d{1,2}\s*(?:/|-|n[a\u0103]m\s*)((?:19|20)\d{2})\b", s, re.I)
            if m and m.group(2) != m.group(1) and a["from"] == "%s-01-01" % m.group(1):
                return True
        # N4: narrow removals only (see docstring): old key day_text, and its span in s is
        # right after "since", or right before a decimal tail, or the string is a JS date value.
        if not isinstance(a, dict) or a.get("key") != "day_text":
            return False
        at = a.get("text") or ""
        idx = s.find(at) if at else -1
        if idx < 0:
            return False
        if s[:idx].rstrip().lower().endswith("since"):
            return True
        tail = s[idx + len(at):idx + len(at) + 2]
        if len(tail) == 2 and tail[0] in ".," and tail[1].isdigit():
            return True
        return bool(re.search(r"\d{1,2}:\d{2}:\d{2}\s+GMT[+-]\d{2}:?\d{2}", s))
    bk = b.get("key")
    ak = a.get("key") if isinstance(a, dict) else None
    t = b.get("text") or ""
    thang_en = {name: i + 1 for i, name in enumerate(_THANG_EN)}
    thang_en.update({"jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7,
                     "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12})

    def _thang_tu_ten(text):
        m = re.search(r"\b(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\b", text, re.I)
        return thang_en.get(m.group(1).lower()) if m else None

    if bk == "day_text" and ak == "month":
        if b["from"] != b["to"] or re.search(r"\d{4}", t):
            return False
        m = _thang_tu_ten(t)
        return (m is not None and re.search(r"\d{1,2}", t) is not None
                and int(b["from"][5:7]) == m and int(a["from"][5:7]) == m)
    if bk == "day_text" and ak == "month_year":
        if b["from"] != b["to"]:
            return False
        m = _thang_tu_ten(t)
        y = re.search(r"(?:19|20)\d{2}", t)
        return (m is not None and y is not None and int(b["from"][5:7]) == m
                and int(a["from"][5:7]) == m and b["from"][:4] == y.group(0) == a["from"][:4])
    if bk == "day_full" and ak == "month_year":
        return bool(re.fullmatch(r"\s*(?:19|20)\d{2}\s*\uB144\s*(?:1[0-2]|0?[1-9])\s*\uC6D4\s*\d{1,2}\s*\uC77C\s*", t)) and b["from"][:7] == a["from"][:7]
    if bk == "day_text" and ak == "year":
        # W5 (V5, checked before the looser class F below): a stated year right before
        # "thang M ngay D"; old is exactly that whole year, new is exactly that day.
        m = re.search(r"(?:n[a\u0103]m|c[u\u1EE7]a|tr[o\u00F2]ng)\s*((?:19|20)\d{2})\s*(?:[-\u2013,]\s*)?th[a\u00E1]ng\s*(1[0-2]|0?[1-9])\s*(?:,\s*)?ng[a\u00E0]y\s*(\d{1,2})\b", s, re.I)
        if m:
            yy, mm, dd = int(m.group(1)), int(m.group(2)), int(m.group(3))
            try:
                date(yy, mm, dd)
            except ValueError:
                return False
            idx = s.find(t) if t else -1
            return (a["from"] == "%04d-01-01" % yy and a["to"] == "%04d-12-31" % yy
                    and b["from"] == b["to"] == "%04d-%02d-%02d" % (yy, mm, dd)
                    and idx >= m.start() and idx + len(t) <= m.end())
        m = re.search(r"n[a\u0103]m\s*((?:19|20)\d{2})\s*th[a\u00E1]ng\s*(1[0-2]|0?[1-9])\s*ng[a\u00E0]y\s*(\d{1,2})\b", s, re.I)
        return bool(m) and b["from"] == "%s-%02d-%02d" % (m.group(1), int(m.group(2)), int(m.group(3)))
    if bk == "day_month" and a is None:
        return bool(re.fullmatch(r"\s*(?:on|for|by|before|after|since|until|from)\s+\d{1,2}/\d{1,2}\s*", t, re.I))
    if bk == "date_range" and ak == "month":
        # J5 (V5): the old month is a faithful read of a separate VI "thang M" phrase
        # stated AFTER the new EN range in the same string; the range carries an
        # explicit year and its ends match the days/months/year written in its text.
        at = a.get("text") or ""
        ib, ia = (s.find(t) if t else -1), (s.find(at) if at else -1)
        if 0 <= ib < ia:
            am = re.search(r"th[a\u00E1]ng\s*(1[0-2]|0?[1-9])\b", at, re.I)
            months = [thang_en[x.lower()] for x in re.findall(
                r"\b(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\b", t, re.I)]
            years = re.findall(r"(?:19|20)\d{2}", t)
            day_nums = [int(x) for x in re.findall(r"(?<!\d)(\d{1,2})(?:st|nd|rd|th)?(?!\d)", t, re.I)]
            if (am and int(am.group(1)) == int(a["from"][5:7]) and years
                    and len(months) in (1, 2) and len(day_nums) >= 2):
                y0 = int(years[-1])
                y1 = y0 + 1 if months[-1] < months[0] else y0
                if (b["from"] == "%04d-%02d-%02d" % (y0, months[0], day_nums[0])
                        and b["to"] == "%04d-%02d-%02d" % (y1, months[-1], day_nums[-1])):
                    return True
    if bk == "date_range" and ak in (None, "month", "month_year", "day_text"):
        # R4: both stated days and month(s) must be exactly the new range ends.
        if not re.search(r"\u2013|\u2014|->|\u2192|\b(?:to|until|through|thru)\b|\d\s*-\s*\d", t):
            return False
        months = [thang_en[x.lower()] for x in re.findall(
            r"\b(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\b", t, re.I)]
        years = re.findall(r"(?:19|20)\d{2}", t)
        # 1-2 digit numbers bounded by non-digits: a 4-digit year can never match
        # (its inner digits are digit-bounded), so these are exactly the day numbers.
        day_nums = [int(x) for x in re.findall(r"(?<!\d)(\d{1,2})(?:st|nd|rd|th)?(?!\d)", t, re.I)]
        if len(months) not in (1, 2) or len(day_nums) < 2:
            return False
        m1, m2 = months[0], months[-1]
        d1, d2 = day_nums[0], day_nums[-1]
        if not (int(b["from"][5:7]) == m1 and int(b["from"][8:10]) == d1
                and int(b["to"][5:7]) == m2 and int(b["to"][8:10]) == d2):
            return False
        if years and not (b["from"][:4] == years[-1] and b["to"][:4] in (years[-1], str(int(years[-1]) + 1))):
            return False
        if ak == "day_text":
            # the old single day is one stated end of the range (month/day; its year was
            # guessed by the nearest-past rule, the range states the real one)
            return a["from"] == a["to"] and (int(a["from"][5:7]), int(a["from"][8:10])) in ((m1, d1), (m2, d2))
        if ak == "month":
            return int(a["from"][5:7]) == m1
        if ak == "month_year":
            return int(a["from"][5:7]) == m1 and bool(years) and a["from"][:4] == years[-1]
        return True
    if bk == "day_text" and a is None:
        # V4: the whole matched text is abbreviated-month + day [+ year], exact date.
        if b["from"] != b["to"]:
            return False
        idx = s.lower().find(t.lower())
        if idx > 0 and s[:idx].rstrip().lower().endswith("since"):
            return False
        mm = re.fullmatch(r"\s*(jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:\s*,?\s*((?:19|20)\d{2}))?\s*", t, re.I)
        if mm:
            month, day, year = thang_en[mm.group(1).lower()], int(mm.group(2)), mm.group(3)
        else:
            mm = re.fullmatch(r"\s*(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\.?(?:\s*,?\s*((?:19|20)\d{2}))?\s*", t, re.I)
            if not mm:
                return False
            day, month, year = int(mm.group(1)), thang_en[mm.group(2).lower()], mm.group(3)
        if int(b["from"][5:7]) != month or int(b["from"][8:10]) != day:
            return False
        return b["from"][:4] == year if year else b["from"][:4] in (str(d.year), str(d.year - 1))
    if bk == "month" and ak == "day_text":
        # S4: "since <old day span>" -> not a single day; new keeps the same month only.
        at = a.get("text") or ""
        idx = s.find(at) if at else -1
        if idx > 0 and s[:idx].rstrip().lower().endswith("since") and a["from"][5:7] == b["from"][5:7]:
            return True
        # T4: month name + day digits immediately followed by [.,] and a digit (a decimal).
        if a["from"] != a["to"] or a["from"][5:7] != b["from"][5:7]:
            return False
        names = r"(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)"
        m = re.search(r"\b" + names + r"\.?\s+(\d{1,2})[.,]\d", s, re.I)
        if m:
            return thang_en[m.group(1).lower()] == int(b["from"][5:7]) and int(m.group(2)) == int(a["from"][8:10])
        m = re.search(r"\b(\d{1,2})[.,]\d+\s+(?:of\s+)?" + names + r"\b", s, re.I)
        return bool(m) and int(m.group(1)) == int(a["from"][8:10]) and thang_en[m.group(2).lower()] == int(b["from"][5:7])
    return False


# GS E313: intended KOEN changes, exact strings only (any other diff stays red).
# A - KOEN V3 step 3: a day-part phrase that is the whole time anchor reads as today.
_KOEN_DAY_PART_TODAY = {
    "this morning": "this morning", "this morning output": "this morning",
    "this afternoon": "this afternoon", "this afternoon output": "this afternoon",
    "this evening output": "this evening",
}
# B - KOEN V5 item 1: a day-part bound by an anchor word asks back instead of the whole day.
_KOEN_ANCHORED_ASK_BACK = {
    "설비 EOLE 1 오늘 아침부터 지금까지 시리얼 몇 개", "오늘 아침부터 지금까지 생산량", "오늘 아침부터 정지",
}


def _koen_doi_co_chu_dich(s, a, b):
    if s in _KOEN_DAY_PART_TODAY:
        return a is None and b is not None and b["key"] == "today" and b["text"] == _KOEN_DAY_PART_TODAY[s]
    if s in _KOEN_ANCHORED_ASK_BACK:
        return a is not None and a["key"] == "today" and a["text"] == "오늘" and b is None
    # C - same day, the span now covers the whole phrase.
    if s == "오늘 아침":
        return (a is not None and b is not None and a["text"] == "오늘" and b["text"] == "오늘 아침"
                and (a["from"], a["to"], a["key"]) == (b["from"], b["to"], b["key"]))
    return False


def _b64_5_doi_co_chu_dich(s, d, a, b):
    if _koen_doi_co_chu_dich(s, a, b):
        return True
    if _b58tg_doi_co_chu_dich(s, d, a, b):
        return True
    if _b65_8bb_doi_co_chu_dich(s, d, a, b):
        return True
    if _b65_8_doi_co_chu_dich(s, a, b):
        return True
    if _b65_8b_doi_co_chu_dich(s, a, b):
        return True
    if b is not None and _b64_5c_doi_co_chu_dich(a, b):
        return True
    if b is None:
        # B64-5 v3 (dieu phoi 12/10/2026): cau co BAT KY phan tu hoi_lai -> ca ky chua ro -> find() None,
        # ke ca khi cu tra moc cua cum con lai ("T9-T7 ... thang 09/2025-07/2026"). Chi tha khi that su
        # co phan tu hoi_lai; None vi ly do khac van la loi.
        # B64-5 v4 (SIET): hoi_lai kieu "chia nhom + cua/of/trong/in + moc ro" ("by month of 2026") KHONG
        # duoc tha — nguoi dung da noi ro ky, hoi lai la hoi thua va mat chuc nang so voi 6cbb0e1. Ban v3
        # tha moi hoi_lai nen che dung loi nay.
        ds = te.hieu_thoi_gian(s, d)
        return any(x["loai"] == "hoi_lai" and not _chia_cua_moc_ro(x, ds) for x in ds)
    # Q11/GAN-NHAT (P7 brief, 15/11/2026): a bare "moi nhat / gan nhat / latest /
    # most recent" cluster with no other explicit period is the most recent day
    # with matching records, at most 90 days back. The old find (7c7fb58) has no
    # latest_day_with_data entry so it returns None; the new find returns the Q11
    # period. Exempt only when the old result is None (so no old period is hidden)
    # and the new one is latest_day_with_data.
    if a is None and b is not None and b["key"] == "latest_day_with_data":
        return True
    k, t = b["key"], b["text"]
    if k in ("week_iso", "week_iso_range"):
        return True
    if k == "quarter_year":
        return bool(re.search(r"\d{4}\s*[/-]?\s*q[1-4]", t, re.I))
    if k == "month_span":
        return bool(re.search(r"\d{4}-\d|\b(?:to|until|through|thru)\b", t, re.I))
    # B64-5 v5 (dieu phoi 12/10/2026, luat 1): thang ISO mot minh "2026-08" = thang 8/2026. Cu khong
    # doc duoc (None) hoac chi lay "of 2026" (ca nam, nuot thang). Chi tha dung dang YYYY-MM.
    if k == "month_year" and re.fullmatch(r"\d{4}-\d{1,2}", t) and (a is None or a["key"] == "year"):
        return True
    # B64-5 v6 (dieu phoi 12/10/2026, luat 3): "cua 2026" = ca nam 2026, thong nhat voi "of 2026".
    # Cu khong doc duoc (None). Chi tha dung dang "cua <nam 4 chu so>"; "cua 3" van hoi_lai.
    if k == "year" and a is None and re.fullmatch(r"c[uủ]a\s+\d{4}", t, re.I):
        return True
    # dieu phoi 13/10 luat B: "trong 2026" = ca nam, thong nhat voi "in 2026". Cu None. Chi dung dang nay.
    if k == "year" and a is None and re.fullmatch(r"tr[oò]ng\s+\d{4}", t, re.I):
        return True
    # B64-5b (chu SP 12/10/2026): H29 a "sau ngay X" = X+1 -> hom nay; H30 b "tuan gan nhat" = tuan truoc.
    # Tha chi khi cum bat dau bang sau/after va ket thuc dung hom nay; ngay tinh tay o test_b64_5_tester.
    if k == "after_day":
        return bool(re.match(r"(?:sau|after)\b", t, re.I)) and b["to"] == d.isoformat()
    if k == "last_week" and re.search(r"g[aầ]n\W*nh[aấ]t|recent|latest|full|complete", t, re.I):
        return True
    if k in ("this_week", "this_month", "this_quarter", "this_year",
             "last_week", "last_month", "last_quarter", "last_year"):
        return bool(_B64_5_KY.search(t))
    return False


def case_find_cu_moi():
    tmp = tempfile.mkdtemp()
    try:
        cu = nap_find_cu(tmp)
        kho = kho_cau()
        check("(2) kho cau du lon (>=300 chuoi)", len(kho) >= 300, len(kho))
        check("(2) kho cau CO DINH (71132 chuoi, khong doi khi tests/ doi)", len(kho) == 71132, len(kho))
        if cu is None:
            print("BO QUA (2): khong doc duoc 7c7fb58 bang git show")
            return
        # cau co chua thoi gian: nhan them cau tay de chac co ca co ket qua
        them = ["lỗi hôm qua", "sản lượng tuần này", "so sánh T9-T7", "from 1/9 to 15/9", "3 tháng gần nhất",
                "다음 주 생산량", "지난달 불량", "tháng 12", "q3 2026", "theo tháng trong năm 2026", "by week last month"]
        ngay = [date(2026, 10, 11), CN, DN, T2N, date(2026, 3, 31), date(2026, 1, 1)]
        khac = 0
        co_ket_qua = 0
        for s in kho + them:
            for d in ngay:
                a, b = cu.find(s, d), te.find(s, d)
                if b:
                    co_ket_qua += 1
                if a != b and not _b64_5_doi_co_chu_dich(s, d, a, b):
                    khac += 1
                    if khac <= 5:
                        print("SAI  (2) find cu != moi:", repr(s), d, a, b)
        check("(2) find cu == find moi tren %d chuoi x %d ngay (%d ket qua), khac %d" % (len(kho) + len(them), len(ngay), co_ket_qua, khac), khac == 0)
        check("(2) kho co it nhat 50 lan find ra moc", co_ket_qua >= 50, co_ket_qua)
        kha = 0
        for s in kho + them:
            if cu.mentions_time(s) != te.mentions_time(s):
                kha += 1
        check("(2) mentions_time cu == moi", kha == 0, kha)
        check("(2) anchors cu == moi", cu.anchors(date(2026, 10, 11)) == te.anchors(date(2026, 10, 11)))
        for p in ({"from": "2026-10-01", "to": "2026-10-31"}, {"from": "2026-09-01", "to": "2026-09-30"}, None, {}):
            check("(2) is_open cu == moi %r" % (p,), cu.is_open(p, date(2026, 10, 11)) == te.is_open(p, date(2026, 10, 11)))
        # bat bien find <-> hieu_thoi_gian tren kho
        sai = 0
        for s in kho + them:
            for d in (date(2026, 10, 11), CN, T2N):
                f = te.find(s, d)
                if not f:
                    continue
                hs = [x for x in te.hieu_thoi_gian(s, d) if x["loai"] == "moc"
                      and (x["from"], x["to"], x["key"], x["text"]) == (f["from"], f["to"], f["key"], f["text"])]
                if len(hs) < 1:
                    sai += 1
                    if sai <= 5:
                        print("SAI  (3) find co ma hieu_thoi_gian khong co phan tu moc tuong ung:", repr(s), d, f, te.hieu_thoi_gian(s, d))
        check("(3) bat bien find <-> hieu_thoi_gian tren kho: %d vi pham" % sai, sai == 0)
        # span khop cau goc va khong chong nhau tren moi cau
        bad = 0
        for s in kho + them:
            ps = te.hieu_thoi_gian(s, date(2026, 10, 11))
            last = 0
            for x in ps:
                a, b = x["span"]
                if s[a:b] != x["text"] or a < last or b <= a:
                    bad += 1
                    if bad <= 5:
                        print("SAI  (3) span:", repr(s), x)
                last = b
        check("(3) span khop cau goc, tang dan, khong chong tren kho: %d vi pham" % bad, bad == 0)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- chia nhom / hoi lai
D = date(2026, 10, 11)
LOAI_KEY = [
    # (cau, [(loai, key, text)])
    ("lỗi theo tuần tự", []),
    ("làm việc theo quy trình", []),
    ("thống kê theo nam nu", []),
    ("năm nay theo tháng", [(M, "this_year", "năm nay"), (C, "month", "theo tháng")]),
    ("theo tháng năm nay", [(C, "month", "theo tháng"), (M, "this_year", "năm nay")]),
    ("theo ngày tuần trước", [(C, "day", "theo ngày"), (M, "last_week", "tuần trước")]),
    ("by day last week", [(C, "day", "by day"), (M, "last_week", "last week")]),
    ("per quarter this year", [(C, "quarter", "per quarter"), (M, "this_year", "this year")]),
    ("each month last year", [(C, "month", "each month"), (M, "last_year", "last year")]),
    ("theo tuần thứ 2", [(H, "week", "theo tuần thứ 2")]),
    ("theo tuần 3", [(H, "week", "theo tuần 3")]),
    # B64-5: "tuần ngoái" (co dau) la moc tuan truoc; "tuan ngoai" khong dau van hoi lai (co the la "ngoai")
    ("theo tuần ngoái", [(M, "last_week", "tuần ngoái")]),
    ("theo tuan ngoai", [(H, "week", "theo tuan ngoai")]),
    ("theo tuần hiện tại", [(M, "this_week", "tuần hiện tại")]),      # B64-5: = tuan nay
    ("theo tháng này", [(M, "this_month", "theo tháng này")] if False else None),   # kiem rieng ben duoi
    ("theo tuần ở TMS", [(C, "week", "theo tuần")]),
    ("theo tuần, theo tháng", [(C, "week", "theo tuần"), (C, "month", "theo tháng")]),
    ("mỗi tuần", [(C, "week", "mỗi tuần")]),
    ("từng quý", [(C, "quarter", "từng quý")]),
    ("tung quy", [(C, "quarter", "tung quy")]),
    ("THEO TUẦN", [(C, "week", "THEO TUẦN")]),
    ("lỗi theo tuần​ ngoái", None),
    ("주별 불량", [(C, "week", "주별")]),
    ("월별 2026년", [(C, "month", "월별"), (M, "year", "2026년")]),
    ("일별", [(C, "day", "일별")]),
    ("분기별", [(C, "quarter", "분기별")]),
    ("년별", [(C, "year", "년별")]),
    ("per day each day by day", [(C, "day", "per day"), (C, "day", "each day"), (C, "day", "by day")]),
    ("theo tuần-theo tháng", [(C, "week", "theo tuần"), (C, "month", "theo tháng")]),
    ("theotuần", []),
    ("subway tuần", []),
    ("theo tháng 9", [(M, "month", "tháng 9")]),      # 'theo' khong thanh chia nhom khi don vi la moc
    ("by month of 2026", None),
]


def case_loai_key():
    for cau, mong in LOAI_KEY:
        if mong is None:
            continue
        got = [(x["loai"], x["key"], x["text"]) for x in te.hieu_thoi_gian(cau, D)]
        check("(4) %r" % cau, got == mong, got)
    # hoi_lai khong lot sang chia khi co ky tu rong 0 / NBSP / tab
    for sep in ("​ ", " ", "\t", "  ", "​​"):
        cau = "lỗi theo tuần%sngoái" % sep
        got = [x["loai"] for x in te.hieu_thoi_gian(cau, D)]
        check("(4) khoang la %r: khong thanh chia_nhom" % sep, C not in got, got)
    # moi cum hoi_lai/chia khong co from/to; moc co from <= to
    for cau in ("theo tuần ngoái", "theo tuần", "T9-T7", "tháng 9"):
        for x in te.hieu_thoi_gian(cau, D):
            if x["loai"] == "moc":
                check("(4) moc co from<=to %r" % cau, x["from"] <= x["to"])
            else:
                check("(4) %s khong co from/to %r" % (x["loai"], cau), x["from"] is None and x["to"] is None)
    # cac cau 'tuan 3 nam 2026' khong co tu dan: ghi nhan hanh vi hien tai (B64-5 se sua)
    r = te.hieu_thoi_gian("tuần 3 năm 2026", D)
    check("(4) 'tuan 3 nam 2026' (khong tu dan): it nhat khong bao la ky tuan 05/10-11/10", all(not (x["from"] == "2026-10-05") for x in r), r)


def case_nhieu_cum():
    r = te.hieu_thoi_gian("so sánh tuần này với tuần trước và tháng 9 theo ngày", D)
    check("(4) 4 cum theo vi tri", [x["loai"] for x in r] == [M, M, M, C], [(x["text"], x["loai"]) for x in r])
    check("(4) 4 cum: text", [x["text"] for x in r] == ["tuần này", "tuần trước", "tháng 9", "theo ngày"], [x["text"] for x in r])
    r = te.hieu_thoi_gian("output last week vs this week by day", D)
    check("(4) en nhieu cum", [x["text"] for x in r] == ["last week", "this week", "by day"], [x["text"] for x in r])
    r = te.hieu_thoi_gian("지난 주 대비 이번 주 일별", D)
    check("(4) ko nhieu cum", [x["loai"] for x in r].count(M) == 2 and r[-1]["loai"] == C and r[-1]["text"] == "일별",
          [(x["text"], x["loai"]) for x in r])
    # cum chong: '3 thang gan nhat' khong sinh them 'thang' rieng; 'tuan nay' khong sinh them chia
    r = te.hieu_thoi_gian("3 tháng gần nhất", D)
    check("(4) '3 thang gan nhat' dung 1 cum", len(r) == 1, r)
    r = te.hieu_thoi_gian("từ tháng 3 đến tháng 5", D)
    check("(4) 'tu thang 3 den thang 5' dung 1 cum", len(r) == 1 and r[0]["do_chi_tiet"] == "khoang", r)
    r = te.hieu_thoi_gian("lỗi hom nay", D)
    check("(4) khong dau 'hom nay'", len(r) == 1 and r[0]["from"] == "2026-10-11", r)
    # khong dau day du
    r = te.hieu_thoi_gian("san luong theo thang nam 2026", D)
    check("(4) khong dau 'theo thang nam 2026'", [(x["loai"], x["text"]) for x in r] == [(C, "theo thang"), (M, "nam 2026")],
          [(x["loai"], x["text"]) for x in r])


def case_bo_cum():
    cases = [
        ("lỗi hôm qua ở TMS", "lỗi ở TMS"),
        ("lỗi theo tuần ở TMS", "lỗi theo tuần ở TMS"),
        ("lỗi theo tuần tháng trước", "lỗi theo tuần"),
        ("tuần này theo ngày", "theo ngày"),
        ("  lỗi   hôm qua   line 1  ", "lỗi line 1"),
        ("hôm nay", ""),
        ("", ""),
        ("   ", ""),
        ("lỗi line 3 máy 5", "lỗi line 3 máy 5"),
        ("defects last week on line 2", "defects on line 2"),
        ("theo tuần ngoái", "theo"),       # B64-5: moc "tuần ngoái" bi bo, "theo" o lai (nhu "theo tháng 9")
    ]
    for cau, mong in cases:
        got = te.bo_cum_thoi_gian(cau, D)
        check("(5) bo_cum %r" % cau, " ".join(got.split()) == " ".join(mong.split()), got)
    for bad in (None, 0, 12, [], b""):
        try:
            r = te.hieu_thoi_gian(bad, D)
            ok = isinstance(r, list)
        except Exception as e:  # noqa: BLE001
            ok = False
            r = e
        check("(5) dau vao la %r khong no" % (bad,), ok, r)
        check("(5) co_thoi_gian(%r) la bool" % (bad,), te.co_thoi_gian(bad, D) in (True, False))
    check("(5) co_thoi_gian chi chia -> False", te.co_thoi_gian("lỗi theo tuần", D) is False)
    check("(5) co_thoi_gian hoi_lai -> True", te.co_thoi_gian("theo tuần ngoái", D) is True)
    check("(5) co_thoi_gian khong thoi gian -> False", te.co_thoi_gian("lỗi line 3", D) is False)
    # khong dong vao cau goc
    s = "lỗi hôm qua"
    te.bo_cum_thoi_gian(s, D)
    check("(5) chuoi goc nguyen", s == "lỗi hôm qua")


# ---------------------------------------------------------------- CHO_PHEP bat duoc regex thoi gian gia
def nap_bang_chung():
    p = os.path.join(BACKEND, "tests", "test_thoi_gian_chung.py")
    src = open(p, encoding="utf-8").read()
    src = src.replace("sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding=\"utf-8\")", "pass")
    ns = {"__name__": "tg_chung_nap", "__file__": p}
    exec(compile(src, p, "exec"), ns)  # noqa: S102
    return ns


def case_cho_phep():
    ns = nap_bang_chung()
    tmp = tempfile.mkdtemp()
    try:
        shutil.copytree(os.path.join(BACKEND, "app"), os.path.join(tmp, "app"),
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.csv", "*.json", "*.sqlite*", "*.db", "*.parquet"))
        ns["BACKEND"] = tmp
        base = ns["dem_regex_thoi_gian"]()
        check("(6) ban sao sach = bang CHO_PHEP", all(n <= ns["CHO_PHEP"].get(r, 0) for r, n in base.items()), base)
        # file moi ngoai danh sach
        with open(os.path.join(tmp, "app", "planner", "fake_tg.py"), "w", encoding="utf-8") as fh:
            fh.write('import re\nX = re.compile(r"theo\\s+tu[aầ]n")\n')
        d = ns["dem_regex_thoi_gian"]()
        check("(6) file moi co regex 'tuan' bi dem", d.get("app/planner/fake_tg.py") == 1, d)
        check("(6) file moi vuot CHO_PHEP (0)", d.get("app/planner/fake_tg.py", 0) > ns["CHO_PHEP"].get("app/planner/fake_tg.py", 0))
        for dong, nhan in (("P = r'th[aá]ng\\s*\\d'", "thang"), ("Q = re.compile(r'\\bweeks?\\b')", "week"),
                           ("R = re.compile(r'n[aă]m\\s+\\d{4}')", "nam"), ("S = re.compile(r'\\bhom\\s+qua\\b')", "hom qua"),
                           ("T = re.compile(r'qu[yý]\\s*\\d')", "quy"), ("U = re.compile('주별')", "ko")):
            with open(os.path.join(tmp, "app", "planner", "fake_tg.py"), "w", encoding="utf-8") as fh:
                fh.write(dong + "\n")
            d = ns["dem_regex_thoi_gian"]()
            check("(6) mau regex %s bi bat" % nhan, d.get("app/planner/fake_tg.py") == 1, d)
        os.remove(os.path.join(tmp, "app", "planner", "fake_tg.py"))   # file do chinh test tao trong mkdtemp
        # tang 1 dong trong file duoc phep
        f = os.path.join(tmp, "app", "app.py")
        with open(f, "a", encoding="utf-8") as fh:
            fh.write('\n_X = re.compile(r"theo\\s+tu[aầ]n")\n')
        d = ns["dem_regex_thoi_gian"]()
        check("(6) tang 1 dong trong app/app.py -> vuot muc", d.get("app/app.py", 0) > ns["CHO_PHEP"]["app/app.py"], d.get("app/app.py"))
        # file trong dw/ va chinh time_expressions.py duoc mien
        with open(os.path.join(tmp, "app", "dw", "fake_dw.py"), "w", encoding="utf-8") as fh:
            fh.write('import re\nX = re.compile(r"tu[aầ]n")\n')
        d = ns["dem_regex_thoi_gian"]()
        check("(6) app/dw/* duoc mien", not any(k.startswith("app/dw/") for k in d), d)
        # dong khong phai regex (chuoi thuong chua 'tuan') khong bi dem
        with open(os.path.join(tmp, "app", "planner", "fake_tg2.py"), "w", encoding="utf-8") as fh:
            fh.write('MSG = "Tuần này lỗi nhiều"\nlogger.info("tháng 9")\n')
        d = ns["dem_regex_thoi_gian"]()
        check("(6) chuoi thuong khong bi dem", "app/planner/fake_tg2.py" not in d, d)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- ReDoS, today=None
def case_redos():
    mau = ["theo tuần ", "by week of ", "a", "tuần ", "của ", "theo tuần của tháng ", "tháng 1/", "1/", "từ ", "từ tháng 3 đến ",
           "​", " ", "theo " , "mỗi ", "last ", "T9-", "Q", "20", "ngày ", "~", "theo tuần thứ "]
    for m in mau:
        for n in (2000, 20000):
            L = (m * (n // len(m) + 1))[:n]
            for f in (lambda s: te.hieu_thoi_gian(s, D), lambda s: te.find(s, D), te.mentions_time, lambda s: te.bo_cum_thoi_gian(s, D)):
                t0 = time.time()
                f(L)
                dt = time.time() - t0
                check("(7) %r x%d < 1 s" % (m, n), dt < 1.0, round(dt, 3))


def case_today_none():
    goc = gio_vn.hom_nay
    try:
        gio_vn.hom_nay = lambda *a, **k: date(2026, 12, 31)
        r = te.hieu_thoi_gian("tuần này")
        check("(7) today=None doc gio_vn.hom_nay (31/12/2026)", [(x["from"], x["to"]) for x in r] == [("2026-12-28", "2027-01-03")], r)
        check("(7) find(today=None) cung ngay", (te.find("hôm nay") or {}).get("from") == "2026-12-31", te.find("hôm nay"))
        gio_vn.hom_nay = lambda *a, **k: date(2028, 2, 29)
        r = te.hieu_thoi_gian("tháng trước")
        check("(7) doi ngay gia -> doi ket qua (khong cache ngay)", [(x["from"], x["to"]) for x in r] == [("2028-01-01", "2028-01-31")], r)
        check("(7) bo_cum today=None", te.bo_cum_thoi_gian("lỗi hôm nay") == "lỗi")
        check("(7) co_thoi_gian today=None", te.co_thoi_gian("hôm nay") is True)
    finally:
        gio_vn.hom_nay = goc
    check("(7) hom_nay da khoi phuc", gio_vn.hom_nay is goc)


def main():
    for fn in (case_tay, case_bien_gioi_do_chi_tiet, case_find_cu_moi, case_loai_key, case_nhieu_cum, case_bo_cum,
               case_cho_phep, case_redos, case_today_none):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            check("%s vo %r" % (fn.__name__, e), False)
    print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, total))
    return 1 if fails else 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--tao-kho":
        with open(sys.argv[2], "w", encoding="utf-8") as fh:
            json.dump(_quet_kho_tu_tests(), fh, ensure_ascii=True, indent=0)
        sys.exit(0)
    sys.exit(main())
