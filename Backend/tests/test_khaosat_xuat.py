# -*- coding: utf-8 -*-
"""B48 / B50 / B50c — bao cao vong khao sat Khaosat/bao_cao.py (tu /xuat.json -> Markdown), bo cau v3.

1. doc_tu_file(): 70 ma khop cau_hoi.codes_from_doc(); canh / trang thai mot so dong kho (SX-05 hai trang thai,
   GD-06 khoang "N1–N3", KO-05 khong canh).
2. Du lieu gia 30 nguoi v3 (rng co dinh, khong DB) + 1 nguoi tra loi kieu v1 (K2-/K1-/K4-) + cau v2 da bo (B3, C2,
   D1...): co nguoi chon "TMS,DJVN", nguoi vao roi bo (0 cau / chua toi khoi D), lua chon la, B6 hoi lai muc la,
   so ngoai khoang, nha may la -> tao_bao_cao khong loi, dem dung, cac muc co mat, cau v1 vao "khong khop".
3. Khong lot HO TEN DAY DU: tu go vao o chu (co/khong dau, chu thuong, viet lien, dinh so, ten Han) -> [ten];
   gioi han chap nhan B48 vong 3: go rieng ten goi / mot phan ten khong che;
   email / SDT che; trich dan chi vai tro + cap.
4. Muc 2 "Moc & chi so" tinh tay tren 4 nguoi: M0 trung vi / trung binh, diem top 3 (3/2/1), THEO CAPABILITY (diem
   TB thang 4 muc, % Rat can + Can, xep hang, % nguoi chon cau multi — B6 chi tinh muc trong top cua chinh nguoi do),
   EXPECTED ANSWER (vai tro x cau top 3 -> % luot chon dang tra loi), chi tieu C11 >= 80% nguoi, D2 / D5 / D3;
   canh xep theo diem top 3.
5. CLI: ten file theo round_name / vong-<id>; ghi vao thu muc mkdtemp (xoa bang dung bien).
6. .gitignore / .dockerignore co Khaosat/ket-qua/.
8. B50b: dong "Da nop: n / Chua nop: m" o dau (file cu khong cot submitted_at -> "khong ro"); muc 2 tinh tren moi
   bai co cau (so lieu khong doi khi co / khong co cot submitted_at), ghi so bai + so da nop.

Khong Docker, khong mang. Chay: python tests/test_khaosat_xuat.py (tu thu muc Backend).
"""
import contextlib
import copy
import io
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(BACKEND)
sys.path.insert(0, ROOT)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from Khaosat import bao_cao as bc  # noqa: E402
from Khaosat import cau_hoi as ch  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


DATA = ch.load()
DOC = bc.doc_tu_file()
LUC = datetime(2026, 9, 29, 3, 5, tzinfo=timezone.utc)

# ============================================================================ 1. tai lieu vai tro
_codes = [c for cs in ch.codes_from_doc().values() for c in cs]
check("doc_tu_file: 70 ma (%d)" % len(DOC), len(DOC) == 70)
check("doc_tu_file khop codes_from_doc", list(DOC) == _codes)
check("SX-01 canh N1,E3 ✅ (%s)" % DOC["SX-01"], DOC["SX-01"]["canh"] == ["N1", "E3"]
      and DOC["SX-01"]["trang_thai"] == "✅")
check("SX-05 '✅ TMS · 🔶 DJVN' -> 🔶", DOC["SX-05"]["trang_thai"] == "🔶")
check("SX-12 ❌, canh N15,N1 (bo **)", DOC["SX-12"]["trang_thai"] == "❌" and DOC["SX-12"]["canh"] == ["N15", "N1"])
check("GD-06 khoang N1–N3 + N11 (%s)" % DOC["GD-06"]["canh"], DOC["GD-06"]["canh"] == ["N1", "N2", "N3", "N11"])
check("KO-05 khong canh", DOC["KO-05"]["canh"] == [] and DOC["KO-05"]["trang_thai"] == "✅")
check("MH-06 E5,N4,N27", DOC["MH-06"]["canh"] == ["E5", "N4", "N27"])
check("moi ma co trang thai ✅/🔶/❌", all(v["trang_thai"] in ("✅", "🔶", "❌") for v in DOC.values()))
check("cau khong con **", all("**" not in v["cau"] for v in DOC.values()))

# ============================================================================ 2. du lieu gia 30 nguoi (v2)
TITLES = [x["id"] for x in DATA["meta"]["job_titles"]]
LEVELS = [x["id"] for x in DATA["meta"]["levels"]]
HO = ["Nguyễn", "Trần", "Lê", "Phạm", "Hoàng", "Vũ"]
DEM = ["Văn", "Thị", "Minh", "Đức", "Thu"]
TEN = ["Hùng", "Lan", "Tuấn", "Hương", "Dũng", "Quỳnh", "Phong", "Ngọc"]
QS = {q["id"]: q for q in DATA["questions"]}
T4 = ["rat_can", "can", "khong_quan_trong", "khong_can"]


def _val(qid, oid):
    return next(o.get("value") for o in QS[qid]["options"] if o["id"] == oid)


def gia(so=30, seed=50):
    """Du lieu dung dang /xuat.json, bo cau v3: choice -> value_text = id, value_num = option.value (nhu API luu);
    number -> value_num; multi / pick_list / rank -> value_text JSON (B6 lap theo item = ma cau nghiep vu)."""
    rng = random.Random(seed)
    rows = []
    names = []
    for i in range(so):
        rid = 100 + i
        t = TITLES[i % len(TITLES)]
        lv = LEVELS[(i // len(TITLES)) % len(LEVELS)]
        fac = ["TMS", "DJVN", "TMS,DJVN"][i % 3]
        name = "%s %s %s" % (HO[i % len(HO)], DEM[i % len(DEM)], TEN[i % len(TEN)])
        if i == 29:
            name = "김철수"
        names.append(name)
        base = {"round_id": 2, "round_name": "vong-2", "respondent_id": rid, "name": name, "job_title": t,
                "level": lv, "factory": fac, "lang": "vi", "product": "chat_ai",
                "created_at": "2026-10-01T10:00:00+00:00"}

        def them(qid, num=None, text=None, item=""):
            rows.append(dict(base, question_id=qid, item=item, value_num=num, value_text=text,
                             answered_at="2026-10-01T10:05:00+00:00"))

        def chon(qid, oid, item=""):
            them(qid, _val(qid, oid), oid, item)

        def ds(qid, lst, item=""):
            them(qid, None, json.dumps(lst, ensure_ascii=False), item)

        if i in (3, 17):  # vao roi di, khong cau nao
            rows.append(dict(base, question_id=None, item=None, value_num=None, value_text=None, answered_at=None))
            continue
        them("A1-PHUT-NGAY", rng.choice([10, 30, 45, 60, 120]))
        chon("A3-THOI-GIAN-1-CAU", rng.choice(["p1_5", "p5_15", "p15_30", "khong_lay_duoc"]))
        them("A4-MAN-HINH", rng.choice([2, 3, 5]))
        chon("A5-LECH-SO", rng.choice(["n0", "n1_2", "n3_5"]))
        muc = [x["id"] for x in ch.items_for(DATA, t, lv)]
        b1 = rng.sample(muc, min(len(muc), rng.choice([3, 4, 6])))
        ds("B1-CAU-CAN", b1)
        top = b1[:3]
        ds("B2-TOP3", top)
        for x in top:
            ds("B6-TRA-LOI", rng.sample(["chi_so", "nguyen_nhan", "bieu_do", "link_mes", "de_xuat"], 2), x)
        them("B5-THEM", None, "Em là %s, cần xem tồn kho nhanh. Gọi 0912 345 678 hoặc a.b@dongjin.vn" % name
             if i == 1 else "")
        if i in (5, 22):  # bo giua chung: xong A, B roi thoi
            continue
        for qid in ("C1-HOI-TIEP", "C2-XUYEN-MIEN", "C3-TRUY-XUAT", "C10-CA-NHAN"):
            chon(qid, rng.choice(T4))
        chon("C4-NGUON", rng.choice(["luon_luon", "thuong_xuyen", "khi_quan_trong"]))
        ds("C5-HINH-THUC-NGUON", rng.choice([["khong_can"], ["link_mes", "bang_chi_tiet"]]))
        ds("C6-THOI-GIAN", ["hom_nay", "ca_truoc"])
        ds("C7-SAU-PHAN-TICH", ["nguyen_nhan", "de_xuat"])
        c8 = rng.choice(T4)
        chon("C8-CANH-BAO", c8)
        if c8 in ("rat_can", "can"):
            ds("C9-LOAI-CANH-BAO", ["loi_tang"])
        chon("C11-DO-CHINH-XAC", rng.choice(["p90", "p95", "p99"]))
        ds("D2-YEU-TO-TIN", ["du_lieu_nguon", "cach_tinh"])
        chon("D5-NGUYEN-NHAN", rng.choice(T4[:2]))
        ds("D3-LO-NGAI", ["sai_so"])
        gy = {0: "Tôi tên %s, mong Sun trả lời đúng số." % name,
              4: "Ý kiến của %s: an toàn là trên hết, thị trường ổn." % name.split()[-1],
              29: "저는 %s입니다. 좋아요 <b>x</b> | cot" % name}.get(i)
        if gy:
            them("D4-GOP-Y", None, gy)
    return rows, names


def _khong_dau(s):
    return bc._gap_chuoi(s)


ROWS, NAMES = gia()
# nguoi 2 tu go ten khong dau chu thuong; nguoi 6 go ho + ten dem (2 tu)
ROWS.append(dict([r for r in ROWS if r["respondent_id"] == 102][0], question_id="D4-GOP-Y", item="", value_num=None,
                 value_text="%s gop y: can bao cao ca." % _khong_dau(NAMES[2]).lower()))
ROWS.append(dict([r for r in ROWS if r["respondent_id"] == 106][0], question_id="B5-THEM", item="", value_num=None,
                 value_text="Hỏi %s về tồn." % " ".join(NAMES[6].split()[:2])))
_r0 = [r for r in ROWS if r["respondent_id"] == 107][0]
ROWS.append(dict(_r0, question_id="A9-KHONG-CO", item="", value_num=None, value_text="x"))     # cau khong con
ROWS.append(dict(_r0, question_id="A5-LECH-SO", item="", value_num=None, value_text="ca_ngay"))  # lua chon la
ROWS.append(dict(_r0, question_id="B6-TRA-LOI", item="ZZ-01", value_num=None, value_text='["chi_so"]'))  # muc la
# cau v2 da bo o v3 (vong thu) -> "Khong khop", khong loi
for _qid, _vn, _vt, _it in (("C2-DO-CHINH-XAC", 95, "p95", ""), ("B3-TAN-SUAT", 22, "hang_ngay", "SX-01"),
                            ("D1-TIN-MES", 4, None, ""), ("C1-UU-TIEN", None, '["M1","M2"]', "")):
    ROWS.append(dict(_r0, question_id=_qid, item=_it, value_num=_vn, value_text=_vt))
ROWS.append(dict(_r0, question_id="A1-PHUT-NGAY", item="", value_num=9999, value_text=None))  # ngoai [0, 480]
for r in ROWS:
    if r["respondent_id"] == 108:
        r["factory"] = "TMS,FAC99"
# 1 nguoi tra loi kieu v1 (vong 1): moi cau khong con trong YAML v2 -> "Khong khop", khong loi, khong dem
_V1 = {"round_id": 2, "round_name": "vong-2", "respondent_id": 199, "name": "Đặng Văn Cũ", "job_title": "IT/MES Admin",
       "level": "Manager", "factory": "TMS", "lang": "vi", "created_at": "2026-09-28T10:00:00+00:00"}
for _qid, _item, _v in (("K2-GD-01", "", "khong_can"), ("K2-TOP3", "", "K2-GD-01,K2-GD-02"),
                        ("K1-CACH-LAY", "K2-GD-01", "excel,hoi_nguoi"), ("K1-THOI-GIAN", "", "15_30p"),
                        ("K4-GOP-Y", "", "trả lời lan man, không đúng trọng tâm")):
    ROWS.append(dict(_V1, question_id=_qid, item=_item, value_num=None, value_text=_v))
NAMES.append(_V1["name"])

_out = io.StringIO()
try:
    with contextlib.redirect_stdout(_out):
        MD = bc.tao_bao_cao(ROWS, DATA, DOC, luc=LUC)
    ok = True
except Exception as e:  # noqa: BLE001
    ok = False
    MD = ""
    import traceback
    traceback.print_exc()
check("tao_bao_cao 30 nguoi + 1 nguoi v1 khong loi", ok and isinstance(MD, str) and len(MD) > 1000)
check("tao_bao_cao khong in gi ra stdout", _out.getvalue() == "")
check("dau file: ten vong", "vong-2" in MD.splitlines()[0])
check("gio VN 29/09/2026 10:05", "29/09/2026 10:05 (giờ VN" in MD)
check("da vao 31 (30 + 1 v1)", "Số người đã vào: **31**" in MD)
check("co it nhat 1 cau 29", "Số người có ít nhất 1 câu: **29**" in MD)
check("bo giua chung 5 (2 khong cau + 2 chua toi khoi D + 1 chi co cau v1)", "Số người bỏ giữa chừng: **5**" in MD
      and "trong đó 2 người chưa trả lời câu nào, 1 người chỉ có câu không còn trong YAML" in MD)
# nguoi v1 khong co cot product (file xuat truoc B50) -> tinh la chat_ai (mac dinh cua cot moi)
check("dong san pham", "sản phẩm: chat_ai (31 người)" in MD and "YAML v2" in MD)
check("luat xep hang o dau file", "**điểm top 3** (hạng 1 = 3, hạng 2 = 2, hạng 3 = 1) giảm dần" in MD
      and "Thang 4 mức: Rất cần = 3" in MD)
check("canh bao o duoi 3 nguoi", "Cảnh báo — ô dưới 3 người" in MD)
for muc in ("## 1. Người trả lời", "## 2. Mốc & chỉ số", "### 2.1 M0", "### 2.2 Câu nghiệp vụ",
            "### 2.3 Theo capability (ROADMAP 7.10)", "### 2.4 Expected Answer", "### 2.5 Chỉ tiêu",
            "### 2.6 Niềm tin", "## 3. Từng câu", "## 4. Trích dẫn", "## 5. Theo từng vai trò", "## 6. Cạnh",
            "## 7. Không khớp"):
    check("co muc %s" % muc, muc in MD)

# bang nguoi: tong cot TMS/DJVN, ca hai
_tong = [ln for ln in MD.splitlines() if ln.startswith("| **Tổng** | |")][0]
_hdr = [ln for ln in MD.splitlines() if ln.startswith("| Vai trò | Cấp |")][0]
_cot = [c.strip() for c in _hdr.strip("|").split("|")]
_val_t = [c.strip() for c in _tong.strip("|").split("|")]
_m = dict(zip(_cot, _val_t))
# i%3: 0 TMS (10), 1 DJVN (10), 2 ca hai (10); nguoi 108 doi thanh TMS,FAC99; nguoi v1 TMS
check("tong TMS = 21 (%s)" % _m, _m.get("TMS") == "21")
check("tong DJVN = 19 (%s)" % _m, _m.get("DJVN") == "19")
check("ca hai = 9", _m.get("cả hai") == "9")
check("tong nguoi 31", _m.get("Tổng người") == "31")
check("cot nha may la FAC99 hien rieng", _m.get("FAC99") == "1")

# muc 2 co so, muc 3 nhan tieng Viet
check("M0 dong Toan bo co trung vi / trung binh", re.search(r"^\| \*\*Toàn bộ\*\* \| 31 \| [\d,]+ / [\d,]+ \(n=27\)",
                                                            MD, re.M) is not None)
check("M0 cot A3 khong lay duoc", "| A3 không lấy được |" in MD)
check("chi tieu moc co cau ket", "**Chỉ tiêu mốc (đạt yêu cầu của ≥ 80% người trả lời): đúng ≥ " in MD)
check("choice co nhan vi + gia tri", "| 5–15 phút | 10 |" in MD)
_cap = MD.split("### 2.3", 1)[1].split("### 2.4", 1)[0]
check("capability: bang xep hang du 13 ma 01..13", sorted(re.findall(r"^\| \d+ \| (\d\d) \|", _cap, re.M))
      == ["%02d" % i for i in range(1, 14)])
check("capability: 01, 04 chua co cau do, xep cuoi", re.search(r"\| 01 \| Hỏi bằng ngôn ngữ tự nhiên \| chưa có câu đo \| — \|",
                                                              _cap) is not None)
_ea = MD.split("### 2.4", 1)[1].split("### 2.5", 1)[0]
check("Expected Answer: cot = 7 dang tra loi B6, co dong theo vai tro", "| Vai trò | Mã | Câu | n | Chỉ con số |" in _ea
      and "| Đề xuất xử lý |" in _ea and "| Tổ trưởng chuyền | SX-" in _ea and "| Giám đốc nhà máy | GD-" in _ea)
check("Expected Answer: muc la ZZ-01 khong vao bang", "ZZ-01" not in _ea)
check("muc 3: B6 multi lap dem theo luot", re.search(r"B6-TRA-LOI — .*\n\nn = \d+ người, \d+ lượt", MD) is not None)
check("muc 3: C9 ghi dieu kien hien", "Chỉ hỏi khi C8-CANH-BAO ∈ {rat_can, can}." in MD)
check("muc 5: IT/MES Admin co muc IT-xx, ghi muc moi", re.search(r"\| IT-0\d \| .* \| mục mới, chưa có trong tài liệu \|",
                                                                  MD) is not None)

# khong khop
_kk = MD.split("## 7. Không khớp", 1)[-1]
check("cau A9-KHONG-CO vao khong khop", "câu không còn trong YAML: A9-KHONG-CO" in _kk)
check("lua chon la ca_ngay", "lựa chọn lạ ở A5-LECH-SO: ca_ngay" in _kk)
check("B6 muc la ZZ-01", "B6-TRA-LOI hỏi lại cho mục lạ ZZ-01" in _kk)
for _qid in ("C2-DO-CHINH-XAC", "B3-TAN-SUAT", "D1-TIN-MES", "C1-UU-TIEN"):
    check("cau v2 da bo %s -> khong khop, khong loi" % _qid, "câu không còn trong YAML: %s" % _qid in _kk)
check("A1 9999 ngoai khoang", "giá trị lạ ở A1-PHUT-NGAY: 9999" in _kk)
check("nha may la FAC99", "nhà máy lạ FAC99" in _kk)
for _qid in ("K2-GD-01", "K2-TOP3", "K1-CACH-LAY", "K1-THOI-GIAN", "K4-GOP-Y"):
    check("v1 %s -> khong khop" % _qid, "câu không còn trong YAML: %s (Quản trị IT / MES, Trưởng bộ phận / quản lý)"
          % _qid in _kk)
check("v1: chu tu do cua cau v1 khong duoc trich dan", "lan man, không đúng trọng tâm" not in MD)
check("dau file bao co khong khop", "chỗ không khớp YAML" in MD.split("## 1.", 1)[0])

# ============================================================================ 3. khong lot ten
_g = bc._gap_chuoi(MD)
for i, nm in enumerate(NAMES):
    check("khong co ten nguoi %d (ca ten)" % i, nm not in MD)
    check("khong co ten nguoi %d (khong dau)" % i, bc._gap_chuoi(nm) not in _g)
# Gioi han chap nhan B48 vong 3: chi che HO TEN DAY DU; go rieng ten goi / ho + ten dem thi khong che
check("gioi han B48 v3: ten goi rieng khong che ('Ý kiến của %s')" % TEN[4 % len(TEN)],
      "Ý kiến của %s:" % TEN[4 % len(TEN)] in MD)
check("chu thuong 'an toàn', 'thị trường' khong bi che nat", "an toàn là trên hết, thị trường ổn" in MD)
check("ten Han dinh tro tu bi che", "저는 [ten]입니다" in MD)
check("gioi han B48 v3: ho + ten dem (khong du ho ten) khong che",
      "Hỏi %s về tồn." % " ".join(NAMES[6].split()[:2]) in MD)
check("khong dau chu thuong bi che", "[ten] gop y" in MD)
check("SDT che", "[so-dien-thoai]" in MD and "0912 345 678" not in MD)
check("email che", "[email]" in MD and "@dongjin.vn" not in MD)
check("HTML / '|' trong o chu da thoat", "<b>" not in MD and "&lt;b>" in MD and "\\| cot" in MD)
_tr = MD.split("## 4. Trích dẫn", 1)[1].split("## 5.", 1)[0]
check("trich dan ghi vai tro + cap", "> — *Tổ trưởng chuyền, Nhân viên*" in _tr)
check("khong co respondent_id trong trich dan", not re.search(r"\b1[0-9]\d\b", _tr))


# ============================================================================ 4. so lieu muc 2 (tinh tay)
def _r(rid, qid, num=None, text=None, item=""):
    return {"round_id": 9, "round_name": "Vòng thử!", "respondent_id": rid, "name": "Người %d" % rid,
            "job_title": "Plant Manager", "level": "Manager", "factory": "TMS", "lang": "vi", "product": "chat_ai",
            "question_id": qid, "item": item, "value_num": num, "value_text": text}


def _c(rid, qid, oid, item=""):
    return _r(rid, qid, _val(qid, oid), oid, item)


def _l(rid, qid, lst, item=""):
    return _r(rid, qid, None, json.dumps(lst), item)


_x = []
for rid, a1, a3 in ((1, 10, "lt1"), (2, 20, "p5_15"), (3, 30, "khong_lay_duoc"), (4, 100, "p5_15")):
    _x += [_r(rid, "A1-PHUT-NGAY", a1), _c(rid, "A3-THOI-GIAN-1-CAU", a3)]
_x += [_l(1, "B1-CAU-CAN", ["GD-01", "GD-02", "GD-03"]), _l(2, "B1-CAU-CAN", ["GD-01", "GD-02"]),
       _l(3, "B1-CAU-CAN", ["GD-02"]), _l(4, "B1-CAU-CAN", []),
       _l(1, "B2-TOP3", ["GD-01", "GD-02", "GD-03"]), _l(2, "B2-TOP3", ["GD-02", "GD-01"]), _l(3, "B2-TOP3", ["GD-02"])]
# diem top 3: GD-01 3 + 2 = 5, GD-02 2 + 3 + 3 = 8, GD-03 1 -> GD-02, GD-01, GD-03
# B6: r3 co o GD-01 nhung GD-01 KHONG trong top cua r3 (o sot) -> khong tinh vao Expected Answer / capability
for rid, ma, ds_ in ((1, "GD-01", ["chi_so", "bieu_do"]), (1, "GD-02", ["nguyen_nhan"]), (1, "GD-03", ["chi_so"]),
                     (2, "GD-02", ["chi_so", "link_mes"]), (2, "GD-01", ["chi_so"]),
                     (3, "GD-02", ["nguyen_nhan", "de_xuat"]), (3, "GD-01", ["chi_tiet"])):
    _x.append(_l(rid, "B6-TRA-LOI", ds_, ma))
# thang 4 muc: C1 3/2/0/3 (TB 2, cao 3/4); C2 2/2/1/- (TB 1,7, cao 2/3); C3 0/1/0/3 (TB 1, cao 1/4);
# C4 3/2/1/0 (TB 1,5, cao 2/4); C8 3/2/0/3 (TB 2, cao 3/4); C10 3/3/3/3 (TB 3, cao 4/4); D5 3/3/2/2 (TB 2,5, cao 4/4)
for rid, c1, c2, c3, c4, c8, c10, d5, c11 in (
        (1, "rat_can", "can", "khong_can", "luon_luon", "rat_can", "rat_can", "rat_can", "p90"),
        (2, "can", "can", "khong_quan_trong", "thuong_xuyen", "can", "rat_can", "rat_can", "p95"),
        (3, "khong_can", "khong_quan_trong", "khong_can", "khi_quan_trong", "khong_can", "rat_can", "can", "p99"),
        (4, "rat_can", None, "rat_can", "khong_can", "rat_can", "rat_can", "can", "p95")):
    _x += [_c(rid, "C1-HOI-TIEP", c1), _c(rid, "C3-TRUY-XUAT", c3), _c(rid, "C4-NGUON", c4), _c(rid, "C8-CANH-BAO", c8),
           _c(rid, "C10-CA-NHAN", c10), _c(rid, "D5-NGUYEN-NHAN", d5), _c(rid, "C11-DO-CHINH-XAC", c11),
           _l(rid, "D2-YEU-TO-TIN", ["du_lieu_nguon"] + (["link_mes"] if rid == 1 else [])),
           _l(rid, "D3-LO-NGAI", ["khong_lo"] if rid == 4 else ["sai_so"])]
    if c2:
        _x.append(_c(rid, "C2-XUYEN-MIEN", c2))
# C5 multi (cap 08): r1 [link_mes, bang_chi_tiet], r2 [khong_can], r3 [link_mes]; C9 (cap 09, chi khi C8 cao)
_x += [_l(1, "C5-HINH-THUC-NGUON", ["link_mes", "bang_chi_tiet"]), _l(2, "C5-HINH-THUC-NGUON", ["khong_can"]),
       _l(3, "C5-HINH-THUC-NGUON", ["link_mes"]),
       _l(1, "C9-LOAI-CANH-BAO", ["loi_tang", "lenh_tre"]), _l(2, "C9-LOAI-CANH-BAO", ["loi_tang"]),
       _l(4, "C9-LOAI-CANH-BAO", ["may_bat_thuong"])]
MD2 = bc.tao_bao_cao(_x, DATA, DOC, luc=LUC)
_m0 = MD2.split("### 2.1", 1)[1].split("### 2.2", 1)[0]
check("M0: A1 10/20/30/100 -> trung vi 25, trung binh 40 (n=4)",
      re.search(r"^\| \*\*Toàn bộ\*\* \| 4 \| 25 / 40 \(n=4\) \|", _m0, re.M) is not None)
check("M0: A3 0,5/10/10 -> trung vi 10, trung binh 6,8 (n=3); khong lay duoc 1/4 = 25%",
      re.search(r"\| 10 / 6,8 \(n=3\) \|.* \| 1 \(25%\) \|$", _m0, re.M) is not None)
check("M0: chi A1, A3, A4, A5 (v3 bo A2, A6)", "| A1 phút/ngày | A3 phút/câu | A4 màn hình | A5 lần lệch/tháng |" in _m0
      and "A2" not in _m0 and "A6" not in _m0)
_cp = MD2.split("### 2.2", 1)[1].split("### 2.3", 1)[0]
_hang = re.findall(r"^\| \d+ \| (GD-\d\d) \|", _cp, re.M)
check("cau nghiep vu: xep theo diem GD-02 (8) -> GD-01 (5) -> GD-03 (1) (%s)" % _hang,
      _hang == ["GD-02", "GD-01", "GD-03"])
check("GD-02: B1 3, top 3, diem 8, hang1 2", re.search(r"\| 1 \| GD-02 \| .* \| 3 \| 3 \| 8 \| 2 \| ", _cp) is not None)
check("GD-01: B1 2, top 2, diem 5, hang1 1", re.search(r"\| 2 \| GD-01 \| .* \| 2 \| 2 \| 5 \| 1 \| ", _cp) is not None)
check("GD-03: B1 1, top 1, diem 1, hang1 0", re.search(r"\| 3 \| GD-03 \| .* \| 1 \| 1 \| 1 \| 0 \| ", _cp) is not None)
check("khong con cot phut/thang (B3 x B4 da bo)", "Phút/tháng" not in MD2)
# ---- 2.3 theo capability
_cap = MD2.split("### 2.3", 1)[1].split("### 2.4", 1)[0]
_xh = re.findall(r"^\| \d+ \| (\d\d) \|", _cap, re.M)[:13]
check("capability: xep hang 11 (3) > 06 (2,5) > 02 = 07 = 09 (2; 75%%) > 03 (1,7) > 08 (1,5) > 05 (1) > chua co diem"
      " 01 04 10 12 13 (%s)" % _xh,
      _xh == ["11", "06", "02", "07", "09", "03", "08", "05", "01", "04", "10", "12", "13"])
for _dong in ("| 1 | 11 | Cá nhân hoá | C10-CA-NHAN | 3 | 4 (100%) | 4 |",
              "| 2 | 06 | Phân tích nguyên nhân | B6-TRA-LOI, C7-SAU-PHAN-TICH, D5-NGUYEN-NHAN | 2,5 | 4 (100%) | 4 |",
              "| 3 | 02 | Hội thoại theo ngữ cảnh | C1-HOI-TIEP | 2 | 3 (75%) | 4 |",
              "| 5 | 09 | Chủ động cảnh báo | C8-CANH-BAO, C9-LOAI-CANH-BAO | 2 | 3 (75%) | 4 |",
              "| 6 | 03 | Tìm xuyên miền | C2-XUYEN-MIEN | 1,7 | 2 (67%) | 3 |",
              "| 7 | 08 | Dẫn chứng / giải thích | A5-LECH-SO, B6-TRA-LOI, C4-NGUON, C5-HINH-THUC-NGUON, D2-YEU-TO-TIN | 1,5 |"
              " 2 (50%) | 4 |",
              "| 8 | 05 | Truy xuất nguồn gốc | C3-TRUY-XUAT | 1 | 1 (25%) | 4 |",
              "| 9 | 01 | Hỏi bằng ngôn ngữ tự nhiên | chưa có câu đo | — | — | 0 |",
              "| 11 | 10 | Hành động / đề xuất | B6-TRA-LOI, C7-SAU-PHAN-TICH | — | — | 0 |"):
    check("capability dong: %s" % _dong, _dong in _cap)
_c08 = _cap.split("#### 08", 1)[1].split("####", 1)[0]
check("cap 08: C4 thang 4 muc n 4, TB 1,5, cao 2 (50%)", re.search(r"\| C4-NGUON — .* \| 4 \| 1,5 \| 2 \(50%\) \|", _c08)
      is not None)
_c5 = _c08.split("C5-HINH-THUC-NGUON —", 1)[1].split("\n\n", 2)[1]
check("cap 08: C5 % nguoi chon (n = 3): link_mes 2 (67%), bang 1 (33%), khong_can 1 (33%), ds_record 0",
      "| Link mở đúng màn hình MES | 2 (67%) |" in _c5 and "| Bảng chi tiết | 1 (33%) |" in _c5
      and "| Không cần | 1 (33%) |" in _c5 and "| Danh sách bản ghi (record) | 0 (0%) |" in _c5)
check("cap 08: B6 % nguoi (n = 3; chi muc trong top cua chinh nguoi do -> 'Du lieu chi tiet' cua r3 o GD-01 khong tinh)",
      "B6-TRA-LOI — % người chọn (n = 3 người, tính người chọn ở ít nhất 1 lượt; chọn nhiều)" in _c08
      and "| Chỉ con số | 2 (67%) |" in _c08 and "| Nguyên nhân chính | 2 (67%) |" in _c08
      and "| Dữ liệu chi tiết | 0 (0%) |" in _c08 and "| Đề xuất xử lý | 1 (33%) |" in _c08)
check("cap 08: A5 (khong thang 4 / multi) ghi tro sang muc 3", "Câu khác đo capability này" in _c08
      and "A5-LECH-SO" in _c08.split("Câu khác", 1)[1])
_c09 = _cap.split("#### 09", 1)[1].split("####", 1)[0]
check("cap 09: C9 (show_if) % nguoi n = 3: loi_tang 2 (67%), lenh_tre 1, may 1",
      "C9-LOAI-CANH-BAO — % người chọn (n = 3 người; chọn nhiều)" in _c09 and "| Tỷ lệ lỗi tăng | 2 (67%) |" in _c09
      and "| Lệnh có nguy cơ trễ | 1 (33%) |" in _c09 and "| Máy chạy bất thường | 1 (33%) |" in _c09)
# ---- 2.4 Expected Answer
_ea = MD2.split("### 2.4", 1)[1].split("### 2.5", 1)[0]
_eah = re.findall(r"^\| Giám đốc nhà máy \| (GD-\d\d) \| .* \| (\d+)( ⚠)? \|", _ea, re.M)
check("Expected: GD-02 (3 luot) -> GD-01 (2, r3 sot khong tinh) -> GD-03 (1) (%s)" % _eah,
      [(m, k) for m, k, _ in _eah] == [("GD-02", "3"), ("GD-01", "2"), ("GD-03", "1")])
check("Expected GD-02: chi_so 1/3, nguyen_nhan 2/3, link_mes 1/3, de_xuat 1/3",
      re.search(r"\| GD-02 \| .* \| 3 \| 1 \(33%\) \| 2 \(67%\) \| 0 \(0%\) \| 0 \(0%\) \| 0 \(0%\) \| 1 \(33%\) \|"
                r" 1 \(33%\) \|", _ea) is not None)
check("Expected GD-01: 2 luot ⚠, chi_so 2/2, bieu_do 1/2, chi_tiet 0 (o sot r3)",
      re.search(r"\| GD-01 \| .* \| 2 ⚠ \| 2 \(100%\) \| 0 \(0%\) \| 0 \(0%\) \| 1 \(50%\) \| 0 \(0%\) \| 0 \(0%\) \|"
                r" 0 \(0%\) \|", _ea) is not None)
# ---- 2.5 chi tieu
_ct = MD2.split("### 2.5", 1)[1].split("### 2.6", 1)[0]
check("chi tieu: C11 [90,95,99,95] -> 99%% (%s)" % _ct.strip().splitlines()[-3:],
      "**Chỉ tiêu mốc (đạt yêu cầu của ≥ 80% người trả lời): đúng ≥ 99%.**" in _ct)
check("chi tieu: 95% dap ung 3/4 (75%)", re.search(r"^\| 95% \| 2 \(50%\) \| 3 \(75%\) \|", _ct, re.M) is not None)
check("chi tieu: ghi ro C12 da cat", "C12-TOC-DO đã cắt khỏi bộ câu v3" in _ct)
_d12 = copy.deepcopy(DATA)
_d12["questions"].append({"id": "C12-TOC-DO", "block": "C", "type": "choice", "product": "chat_ai", "roles": ["*"],
                          "levels": LEVELS, "vi": "Chờ tối đa?",
                          "options": [{"id": "s5", "vi": "5 giây", "value": 5}, {"id": "s30", "vi": "30 giây",
                                                                                 "value": 30}]})
_ct12 = bc.tao_bao_cao(_x + [_r(i, "C12-TOC-DO", 30, "s30") for i in (1, 2, 3)] + [_r(4, "C12-TOC-DO", 5, "s5")],
                       _d12, DOC, luc=LUC).split("### 2.5", 1)[1].split("### 2.6", 1)[0]
check("chi tieu: YAML co lai C12 -> tinh ca toc do (30,30,30,5 -> <= 5 giay)",
      "đúng ≥ 99%, trả lời ≤ 5 giây.**" in _ct12 and "đã cắt" not in _ct12)
# ---- 2.6 niem tin
_nt = MD2.split("### 2.6", 1)[1].split("## 3.", 1)[0]
check("D5 3/3/2/2 -> TB 2,5, Rat can + Can 4 (100%)", "điểm TB 2,5 (0–3), Rất cần + Cần 4 (100%) (n=4)" in _nt)
check("D2 du_lieu_nguon 4/4, link_mes 1/4", "| Có dữ liệu nguồn | — | 4 (100%) |" in _nt
      and "| Có link về MES | — | 1 (25%) |" in _nt)
check("D3 khong_lo 1/4", "| Không lo ngại gì | — | 1 (25%) |" in _nt)
check("khong khop rong", "## 7. Không khớp YAML / tài liệu\n\n(không có)" in MD2)
check("bo giua chung 0 (ca 4 tra D2/D3/D5)", "Số người bỏ giữa chừng: **0**" in MD2)
_vt = MD2.split("## 5.", 1)[1].split("## 6.", 1)[0]
check("muc 5 co trang thai + canh tai lieu", re.search(r"\| GD-01 \|.*\| ✅ \| N1, N3, N10, N2 \|", _vt) is not None)
_e = MD2.split("## 6.", 1)[1].split("## 7.", 1)[0]
_canh = re.findall(r"^\| ([NE]\d+) \| (\d+) \|", _e, re.M)
# GD-01 (5 diem): N1,N3,N10,N2; GD-02 (8): N3; GD-03 (1): N2,N27 -> N3 13, N2 6
check("muc 6: canh theo diem top 3, N3 dau (%s)" % _canh[:3], _canh[:2] == [("N3", "13"), ("N2", "6")])
check("ban 4 nguoi Plant Manager: khong canh bao o", "Cảnh báo — ô dưới" not in MD2)
check("rows rong khong loi", "Số người đã vào: **0**" in bc.tao_bao_cao([], DATA, DOC, luc=LUC))
_dnc = copy.deepcopy(DATA)
del _dnc["meta"]["capabilities"]
check("YAML khong co meta.capabilities -> bao cao van chay, ghi ma", "| 1 | 11 | — | C10-CA-NHAN |"
      in bc.tao_bao_cao(_x, _dnc, DOC, luc=LUC))
# /xuat.json cu (truoc B50) khong co cot product -> van chay, tinh la chat_ai
_x_cu = [{k: v for k, v in r.items() if k != "product"} for r in _x]
check("file xuat khong cot product -> van chay, chat_ai",
      "sản phẩm: chat_ai (4 người)" in bc.tao_bao_cao(_x_cu, DATA, DOC, luc=LUC))
# value_num dang chuoi (file sua tay) / rac khong nem
_rac = [_r(1, "A1-PHUT-NGAY", "15"), _r(2, "A1-PHUT-NGAY", "abc"), _r(3, "A1-PHUT-NGAY", True),
        _r(4, "B1-CAU-CAN", None, "{khong phai json"), _r(5, "C5-HINH-THUC-NGUON", None, "[1, 2]"),
        _r(6, "B6-TRA-LOI", None, '["chi_so"]', item=""), _r(7, "C1-HOI-TIEP", None, "rat-can"),
        _r(8, "C9-LOAI-CANH-BAO", None, '{"a": 1}'), _r(9, "B2-TOP3", None, '["GD-01"]')]
try:
    _md_rac = bc.tao_bao_cao(_rac, DATA, DOC, luc=LUC)
    check("o rac khong nem; '15' dung duoc, 'abc'/True vao khong khop",
          "15 / 15 (n=1)" in _md_rac and "giá trị lạ ở A1-PHUT-NGAY: abc" in _md_rac
          and "giá trị lạ ở A1-PHUT-NGAY: True" in _md_rac)
    check("B6 thieu item -> khong khop", "B6-TRA-LOI hỏi lại cho mục lạ" in _md_rac)
    check("C1 lua chon la 'rat-can' -> khong khop", "lựa chọn lạ ở C1-HOI-TIEP: rat-can" in _md_rac)
except Exception as e:  # noqa: BLE001
    check("o rac khong nem (%r)" % e, False)

# ============================================================================ 5. CLI + ten file
check("ten file theo round_name", bc.ten_file(ROWS) == "vong-2.md")
check("round_name co dau -> vong-<id>", bc.ten_file(_x) == "vong-9.md")
check("round_name '../x' -> vong-<id>", bc.ten_file([dict(_x[0], round_name="../x")]) == "vong-9.md")
check("nhieu vong -> nhieu-vong-<id tang dan>", bc.ten_file(ROWS + _x) == "nhieu-vong-2-9.md")
check("nhieu vong nguoc thu tu, id lap -> nhieu-vong-1-9.md",
      bc.ten_file(_x + [dict(ROWS[0], round_id=1)] + _x) == "nhieu-vong-1-9.md")
_la = bc.ten_file(ROWS + [dict(_x[0], round_id="9")])
check("nhieu vong co id khong phai int -> nhieu-vong-<gio VN> (%s)" % _la,
      re.fullmatch(r"nhieu-vong-\d{8}-\d{4}\.md", _la) is not None)
check("LIST_SEP chi dinh nghia o db", bc.db.LIST_SEP == "," and not hasattr(bc, "LIST_SEP"))
# B48c kiem thu doc lap: ten_file nhieu vong — co tinh lam hong
_R = lambda i, nm="vong-x": {"round_id": i, "round_name": nm}  # noqa: E731
_ok = lambda s: isinstance(s, str) and s.endswith(".md") and "/" not in s and "\\" not in s and len(s.encode()) <= 255  # noqa: E731,E501
check("B48c: 1 vong lap nhieu lan -> ten vong, khong nhieu-vong (%s)" % bc.ten_file([_R(5, "vong-5")] * 10),
      bc.ten_file([_R(5, "vong-5")] * 10) == "vong-5.md")
check("B48c: id trung + id khac -> moi id mot lan (%s)" % bc.ten_file([_R(3), _R(3), _R(2)]),
      bc.ten_file([_R(3), _R(3), _R(2)]) == "nhieu-vong-2-3.md")
_t = bc.ten_file([_R(None), _R(2)])
check("B48c: id None + int -> gio VN (%s)" % _t, re.fullmatch(r"nhieu-vong-\d{8}-\d{4}\.md", _t) is not None)
_t = bc.ten_file([_R(False), _R(2)])
check("B48c: id bool + int -> gio VN (%s)" % _t, re.fullmatch(r"nhieu-vong-\d{8}-\d{4}\.md", _t) is not None)
_t = bc.ten_file([_R(-1), _R(2)])
check("B48c: id am -> ten an toan, khac 1 vong (%s)" % _t, _ok(_t) and _t.startswith("nhieu-vong-"))
_t = bc.ten_file([_R(1.0), _R(2)])
check("B48c: id float -> gio VN (%s)" % _t, re.fullmatch(r"nhieu-vong-\d{8}-\d{4}\.md", _t) is not None)
check("B48c: rows rong -> vong-rong.md", bc.ten_file([]) == "vong-rong.md")
# B48c tester vong 2: bien rut gon (> 5 id hoac > 100 byte)
check("B48c v2: dung 5 id -> liet ke", bc.ten_file([_R(i) for i in range(1, 6)]) == "nhieu-vong-1-2-3-4-5.md")
check("B48c v2: 6 id -> rut gon", bc.ten_file([_R(i) for i in range(1, 7)]) == "nhieu-vong-1-den-6-6vong.md")
_d = 10 ** 27
_t = bc.ten_file([_R(_d + j) for j in range(3)])  # 11 + 3*28 + 2 + 3 = 100 byte -> van liet ke
check("B48c v2: dung 100 byte -> liet ke (%d)" % len(_t), len(_t) == 100 and "-den-" not in _t)
_t = bc.ten_file([_R(10 ** 20 + j) for j in range(4)])  # 11 + 4*21 + 3 + 3 = 101 byte -> rut gon
check("B48c v2: 101 byte -> rut gon (%s)" % _t, _t == "nhieu-vong-%d-den-%d-4vong.md" % (10 ** 20, 10 ** 20 + 3))
_t = bc.ten_file([_R(2147483647 - j) for j in range(300)])  # id serial toi da
check("B48c v2: id serial toi da, 300 vong -> ten ngan (%s)" % _t, _ok(_t) and len(_t) < 60)
check("B48c v2: id am + 0 rut gon an toan", _ok(bc.ten_file([_R(i) for i in (-5, -1, 0, 3, 9, 12)])))
# /xuat.json khong round_id tra MOI vong: so vong lon dan theo thoi gian -> ten file khong duoc vuot 255 byte
_t = bc.ten_file([_R(i) for i in range(1, 120)])
check("B48c: 119 vong -> ten file <= 255 byte (dai %d)" % len(_t), _ok(_t))
t = tempfile.mkdtemp()
try:
    js = os.path.join(t, "nhieu.json")
    with open(js, "w", encoding="utf-8") as f:
        json.dump({"rows": [dict(ROWS[0], round_id=i) for i in range(1, 120)]}, f, ensure_ascii=False)
    _o = io.StringIO()
    try:
        with contextlib.redirect_stdout(_o):
            rc = bc.main(["--json", js, "--ra", os.path.join(t, "ra")])
        _e = None
    except Exception as ex:  # noqa: BLE001
        rc, _e = None, ex
    check("B48c: CLI xuat 119 vong ghi duoc file (rc=%s, loi=%r)" % (rc, _e), rc == 0 and _e is None)
finally:
    shutil.rmtree(t)
t = tempfile.mkdtemp()
try:
    js = os.path.join(t, "x.json")
    with open(js, "w", encoding="utf-8") as f:
        json.dump({"so_dong": len(ROWS), "rows": ROWS}, f, ensure_ascii=False)
    ra = os.path.join(t, "ket-qua")
    _o = io.StringIO()
    with contextlib.redirect_stdout(_o):
        rc = bc.main(["--json", js, "--ra", ra])
    check("CLI ma 0", rc == 0)
    check("CLI ghi vong-2.md", os.path.isfile(os.path.join(ra, "vong-2.md")))
    check("CLI khong in ten", not any(nm in _o.getvalue() for nm in NAMES))
    with open(os.path.join(ra, "vong-2.md"), encoding="utf-8") as f:
        _md = f.read()
    check("file .md khong co ten", not any(nm in _md for nm in NAMES))
    p = subprocess.run([sys.executable, "-m", "Khaosat.bao_cao", "--json", js, "--ra", ra], cwd=ROOT,
                       capture_output=True, text=True)
    check("python -m Khaosat.bao_cao chay (%s)" % p.stderr[-200:], p.returncode == 0)
finally:
    shutil.rmtree(t)

# ============================================================================ 6. ignore
p = subprocess.run(["git", "check-ignore", "-q", "Khaosat/ket-qua/vong-1.md"], cwd=ROOT)
check(".gitignore bo Khaosat/ket-qua/", p.returncode == 0)
with open(os.path.join(ROOT, ".dockerignore"), encoding="utf-8") as f:
    _di = [x.strip() for x in f.read().splitlines()]
check(".dockerignore loai Khaosat/ket-qua sau !Khaosat",
      "Khaosat/ket-qua" in _di and _di.index("Khaosat/ket-qua") > _di.index("!Khaosat"))

# ============================================================================ 7. tester B48: co tinh lam hong
# Ten deu la ten gia. Moi ca: (ten dang ky, chu go vao) -> ky vong.
def _che(names, text):
    return bc.CheTen(names)(text)


# 7a. phai che (lot ten = loi)
check("T: chu HOA khong dau ca ten", _che(["Nguyễn Văn Hùng"], "NGUYEN VAN HUNG noi") == "[ten] noi")
check("T: NFD (dau tach) ca ten", "Hu" not in _che(["Nguyễn Văn Hùng"], "Nguyễn Văn Hùng noi"))
check("T: ten noi gach '-'", "Hùng" not in _che(["Nguyễn Văn Hùng"], "Nguyễn-Văn-Hùng"))
# gioi han chap nhan B48 vong 3: ten dem viet tat / ten goi rieng khong phai ho ten day du -> khong che
check("T: gioi han B48 v3: ten viet tat dem 'Nguyen V. Hung' khong che",
      _che(["Nguyễn Văn Hùng"], "Nguyen V. Hung") == "Nguyen V. Hung")
check("T: gioi han B48 v3: ten goi rieng 'Lan' khong che",
      _che(["Nguyễn Văn Hùng", "Trần Thị Lan"], "Hỏi chị Lan kho") == "Hỏi chị Lan kho")
check("T: ho ten day du nguoi khac trong K2-THEM",
      _che(["Nguyễn Văn Hùng", "Trần Thị Lan"], "Hỏi chị Trần Thị Lan kho") == "Hỏi chị [ten] kho")
check("T: email ASCII chua ten", "hung" not in _che(["Nguyễn Văn Hùng"], "mail hung.nguyen@dongjin.vn"))
check("T: ten Han dang ky lien, go lien + tro tu", _che(["김철수"], "저는 김철수입니다") == "저는 [ten]입니다")
check("T: gioi han B48 v3: ten Han dang ky '김 철수', chi go ten goi '철수입니다' khong che",
      _che(["김 철수"], "철수입니다") == "철수입니다")
check("T: ten Han dang ky '김 철수', go lien '김철수' (lot)", "철수" not in _che(["김 철수"], "저는 김철수입니다"))
# gioi han chap nhan B48b: ten Han dang ky lien, go cach -> khong che (\s* giua ky tu vat qua tro tu '이')
check("T: gioi han B48b: ten Han dang ky '김철수', go cach '김 철수' khong che",
      _che(["김철수"], "김 철수 입니다") == "김 철수 입니다")
check("T: gioi han B48 v3: ten goi 'Min-jun' rieng khong che", _che(["Kim Min-jun"], "Min-jun here") == "Min-jun here")
check("T: ho ten La-tinh co gach 'Kim Min-jun' moi dang",
      _che(["Kim Min-jun"], "KIM MIN JUN, kim_min-jun, KimMinJun") == "[ten], [ten], [ten]")
check("T: ca ten viet lien 'nguyenvanhung' (lot)", "nguyenvanhung" not in _che(["Nguyễn Văn Hùng"],
                                                                                 "zalo nguyenvanhung"))
check("T: email co dau 'hùng.nguyễn@' (lot mot phan)",
      "hùng" not in _che(["Nguyễn Văn Hùng"], "mail hùng.nguyễn@dongjin.vn"))
check("T: ten 1 ky tu 'A' khong loi", _che(["A"], "A nói") == "A nói")
check("T: ten rong / None khong loi", _che(["", "  ", None], "x") == "x")

# 7b. khong duoc che qua tay lam hong noi dung
check("T: ten 1 chu 'An' khong che 'an toàn', 'dự án' (che qua tay)",
      "an toàn" in _che(["An"], "an toàn, dự án") and "dự án" in _che(["An"], "an toàn, dự án"))
check("T: ten 1 chu 'Tâm' khong che 'tạm thời' (che qua tay)", "tạm thời" in _che(["Tâm"], "tạm thời"))
check("T: ten 1 chu 'Anh' khong che 'anh chị' (che qua tay)", "anh chị" in _che(["Anh"], "anh chị cần"))
check("T: 'Nguyễn Thanh Toán' khong che 'thanh toán' chu thuong (che qua tay)",
      "thanh toán" in _che(["Nguyễn Thanh Toán"], "thanh toán chậm"))
check("T: 'Trần Tiến Độ' khong che 'tiến độ' chu thuong (che qua tay)",
      "tiến độ" in _che(["Trần Tiến Độ"], "tiến độ sản xuất trễ"))
check("T: 'Nguyễn Văn An' khong che 'an toàn' chu thuong", "an toàn" in _che(["Nguyễn Văn An"], "an toàn"))

# 7c. so dem
_T0, _L0 = TITLES[0], LEVELS[0]


def _q(rid, fac, qid, num=None, text=None, item=""):
    return {"round_id": 7, "round_name": "vong-7", "respondent_id": rid, "name": "Người thử %d" % rid,
            "job_title": _T0, "level": _L0, "factory": fac, "question_id": qid, "item": item,
            "value_num": num, "value_text": text}


_y = []
for rid, fac in ((1, "TMS,DJVN"), (2, "TMS"), (3, "DJVN"), (4, "TMS,DJVN")):
    _y.append(_q(rid, fac, "A1-PHUT-NGAY", 30))
    _y.append(_q(rid, fac, "D5-NGUYEN-NHAN", 2, "can"))
_y.append(_q(1, "TMS,DJVN", "B2-TOP3", None, '["SX-01","SX-02","SX-03"]'))
_y.append(_q(2, "TMS", "B2-TOP3", None, '["SX-01"]'))
_y.append(_q(1, "TMS,DJVN", "B6-TRA-LOI", None, '["chi_so"]', "SX-01"))
_y.append(_q(1, "TMS,DJVN", "B6-TRA-LOI", None, '["chi_so","bieu_do"]', "SX-02"))
_y.append(_q(2, "TMS", "B6-TRA-LOI", None, '["bieu_do"]', "SX-01"))
MD3 = bc.tao_bao_cao(_y, DATA, DOC, luc=LUC)
_h = [ln for ln in MD3.splitlines() if ln.startswith("| Vai trò |")][0]
_t = [ln for ln in MD3.splitlines() if ln.startswith("| **Tổng** | |")][0]
_m3 = dict(zip([c.strip() for c in _h.strip("|").split("|")], [c.strip() for c in _t.strip("|").split("|")]))
check("S: TMS,DJVN -> TMS 3, DJVN 3, ca hai 2, nguoi 4 (%s)" % _m3,
      (_m3.get("TMS"), _m3.get("DJVN"), _m3.get("cả hai"), _m3.get("Tổng người")) == ("3", "3", "2", "4"))
_b6 = MD3.split("## 3. Từng câu", 1)[1].split("B6-TRA-LOI —", 1)[1].split("###", 1)[0]
check("S: B6 hoi lai (multi): 2 nguoi, 3 luot; Chi con so 2/3 (67%%), Bieu do 2/3 (%s)" % _b6.strip().splitlines()[0],
      "n = 2 người, 3 lượt" in _b6 and "| Chỉ con số | — | 2 (67%) |" in _b6 and "| Biểu đồ | — | 2 (67%) |" in _b6
      and "| Đề xuất xử lý | — | 0 (0%) |" in _b6)
check("S: SX-01 diem 3+3=6, hang 1 x2, khong chon o B1",
      re.search(r"^\| 1 \| SX-01 \| .* \| 0 \| 2 \| 6 \| 2 \| ", MD3, re.M) is not None)
check("S: bo giua chung 0 (ca 4 tra D5)", "Số người bỏ giữa chừng: **0**" in MD3)
check("S: %% lam tron nua len 1/8 -> 13%% (%s; round() lam tron chan)" % bc._pt(1, 8), bc._pt(1, 8) == "1 (13%)")
check("S: % 3/8 -> 38%", bc._pt(3, 8) == "3 (38%)")
check("S: % n=0 khong chia 0", bc._pt(0, 0) == "0")
check("S: _so 12.5 -> '12,5', 30.0 -> '30', None -> '—'", (bc._so(12.5), bc._so(30.0), bc._so(None)) == ("12,5", "30", "—"))

# 7d. YAML doi giua vong
_D2 = copy.deepcopy(DATA)
_D2["questions"].append({"id": "D6-MOI", "block": "D", "type": "choice", "options": [{"id": "a", "vi": "A"}],
                         "product": "chat_ai", "roles": ["*"], "levels": LEVELS})
_D2["questions"] = [q for q in _D2["questions"] if q["id"] != "A4-MAN-HINH"]
_z = [_q(1, "TMS", "A4-MAN-HINH", 5), _q(1, "TMS", "D5-NGUYEN-NHAN", 2, "can"),  # lam xong bo cu
      _q(2, "TMS", "A1-PHUT-NGAY", 5), _q(2, "TMS", "D6-MOI", None, "a"),        # vao sau, chi tra cau moi o khoi D
      _q(3, "TMS", "A1-PHUT-NGAY", 5), _q(3, "TMS", "C6-THOI-GIAN", None, '["hom_nay","xyz"]')]
MD4 = bc.tao_bao_cao(_z, _D2, DOC, luc=LUC)
check("Y: bo cu + bo moi deu xong, nguoi 3 bo do -> 1", "Số người bỏ giữa chừng: **1**" in MD4)
_kk4 = MD4.split("## 7.", 1)[1]
check("Y: cau bi bo khoi YAML vao khong khop", "câu không còn trong YAML: A4-MAN-HINH" in _kk4)
check("Y: multi co lua chon la xyz -> lua chon la, hom_nay van dem", "lựa chọn lạ ở C6-THOI-GIAN: xyz" in _kk4
      and "| Hôm nay | — | 1 (100%) |" in MD4.split("## 3. Từng câu", 1)[1].split("C6-THOI-GIAN —", 1)[1].split("###", 1)[0])
# bo muc khoi role_items giua vong: muc B1 cu vao khong khop
_D3 = copy.deepcopy(DATA)
_D3["meta"]["role_items"]["items"] = [x for x in _D3["meta"]["role_items"]["items"] if x["id"] != "SX-02"]
MD5 = bc.tao_bao_cao([_q(1, "TMS", "B1-CAU-CAN", None, '["SX-01","SX-02"]')], _D3, DOC, luc=LUC)
check("Y: muc SX-02 bo khoi role_items -> lua chon la", "lựa chọn lạ ở B1-CAU-CAN: SX-02" in MD5)
_D3["meta"]["role_items"]["items"].append({"id": "SX-13", "vi": "Mục thử", "en": "x", "ko": "x", "ko_draft": True})
check("Y: muc SX-13 khong co trong tai lieu -> khong khop",
      "mục SX-13 không có trong docs/cau-hoi-theo-vai-tro.md" in bc.tao_bao_cao([], _D3, DOC, luc=LUC))

# ============================================================================ 7e. tester B48 vong 2: luat che moi
# 7e-1. van phai che
# B48b: ten dang ky co dau cach -> khop moi loai khoang trang (NBSP, U+3000) o dung cho do, hoac viet lien;
# ten dang ky viet lien, go cach -> gioi han chap nhan B48b (khong che)
check("T2: ten Han dang ky '김 철수', go NBSP / U+3000 / lien",
      _che(["김 철수"], "김 철수 입니다 김　철수 김철수") == "[ten] 입니다 [ten] [ten]")
check("T2: gioi han B48b: ten Han dang ky lien '김철수', go NBSP / U+3000 khong che",
      _che(["김철수"], "김 철수 김　철수") == "김 철수 김　철수")
check("T2: email co dau truoc @", "hùng" not in _che(["Nguyễn Văn Hùng"], "mail hùng.nguyễn@dongjin.vn"))
check("T2: ho ten + SDT dinh lien hai phia",
      _che(["Nguyễn Văn Hùng"], "Nguyễn Văn Hùng0912345678 / 0912345678Nguyễn Văn Hùng")
      == "[ten][so-dien-thoai] / [so-dien-thoai][ten]")
check("T2: gioi han B48 v3: ten goi rieng dinh SDT -> chi che SDT",
      _che(["Nguyễn Văn Hùng"], "Hùng0912345678 / 0912345678Hùng") == "Hùng[so-dien-thoai] / [so-dien-thoai]Hùng")
check("T2: ten dang ky co cham 'N.V.Hùng'", "hung" not in _che(["N.V.Hùng"], "n.v.hung noi").lower())
check("T2: ho ten day du dinh so 'NguyenVanHung88' (lot: (?!\\w) sau ten gap chu so)",
      "NguyenVanHung88" not in _che(["Nguyễn Văn Hùng"], "zalo NguyenVanHung88"))
check("T2: gioi han B48 v3: ten goi rieng dinh so 'Hùng2024' khong che",
      _che(["Nguyễn Văn Hùng"], "nick Hùng2024") == "nick Hùng2024")
check("T2: ho ten day du dinh so 'Nguyễn Văn Hùng2024'",
      _che(["Nguyễn Văn Hùng"], "nick Nguyễn Văn Hùng2024") == "nick [ten]2024")
check("T2: ten dang ky 1 chu 'Hùng' dinh so, viet hoa -> che", _che(["Hùng"], "nick Hùng2024") == "nick [ten]2024")
check("T2: email: '5pcs@1.200đ', 'QA@2025.10' khong phai email",
      _che(["Nguyễn Văn Hùng"], "5pcs@1.200đ, QA@2025.10") == "5pcs@1.200đ, QA@2025.10")
check("T2: ho ten noi gach duoi 'nguyen_van_hung' (lot: '_' khong trong _NOI)",
      "nguyen_van_hung" not in _che(["Nguyễn Văn Hùng"], "user nguyen_van_hung"))

# 7e-2. khong che qua tay
check("T2: chu Viet khong bi \\s* tung ky tu: 'H ù n g' giu nguyen",
      _che(["Nguyễn Văn Hùng"], "H ù n g nói") == "H ù n g nói")
check("T2: 'hùng vĩ' viet thuong giu nguyen", "hùng vĩ" in _che(["Nguyễn Văn Hùng"], "hùng vĩ"))
check("T2: ho ten Han 1 tu khong che trong tu dai '하나하나'", "하나하나" in _che(["최하나"], "하나하나 확인"))
check("T2: ten Han khong che vat qua dau cach '보내지 원인' (che qua tay: \\s* giua tung ky tu)",
      "보내지 원인" in _che(["박 지원"], "요청을 보내지 원인 분석"))
check("T2: 'Hồ An' viet lien khong che 'hoàn thành' (che qua tay)",
      "hoàn thành" in _che(["Hồ An"], "hoàn thành đơn hàng"))
check("T2: 'Tô An' viet lien khong che 'toàn bộ' (che qua tay)", "toàn bộ" in _che(["Tô An"], "toàn bộ chuyền"))
check("T2: 'Đỗ An' viet lien khong che 'dự đoán' (che qua tay)", "dự đoán" in _che(["Đỗ An"], "dự đoán"))
check("T2: 'Lê An' viet lien khong che 'lean' (che qua tay)", "lean" in _che(["Lê An"], "áp dụng lean"))

# 7e-3. hieu nang: 320 ten, o chu 5.000 ky tu kieu xau
import time as _time  # noqa: E402
_rg = random.Random(7)
_nm = ["%s %s %s" % (_rg.choice(HO), _rg.choice(DEM), _rg.choice(TEN)) for _ in range(300)] + ["김철수", "박 지원"] * 10
_a = _time.time()
_ct = bc.CheTen(_nm)
for _s in (("an toàn thị trường Nguyễn " * 250)[:5000], ("김 철 수 지 원 " * 500)[:5000], "김" + " " * 4998 + "x",
           "nguyen" + "-. " * 1660 + "x", "." * 5000, "0" * 5000, "a" * 4990 + "@b", ("ù" * 2500 + ".") * 2):
    _ct(_s)
_dt = _time.time() - _a
check("T2: 320 ten x 8 o 5.000 ky tu < 10 s (%.1f s)" % _dt, _dt < 10)

# ============================================================================ 7f. tester B48 vong 3: chi che ho ten day du
# 7f-1. ho ten day du phai che o moi dang
check("T3: ho ten cach bang '·' / nhieu khoang trang / xuong dong",
      _che(["Nguyễn Văn Hùng"], "Nguyễn·Văn·Hùng, Nguyễn  Văn\n\tHùng") == "[ten], [ten]")
check("T3: ho ten trong email gia '(at)' / ' @ '", "nguyen" not in _che(
    ["Nguyễn Văn Hùng"], "nguyen.van.hung(at)gmail.com, nguyen van hung @ gmail . com"))
check("T3: ten Han dang ky La-tinh + Han 'Kim 철수'", _che(["Kim 철수"], "Kim 철수 / kim철수") == "[ten] / [ten]")
check("T3: ho ten Han La-tinh ten goi viet lien 'Kim Chulsoo' (lot: tach tung tu nhung khong nhan tron cach/lien)",
      "Chulsoo" not in _che(["Kim Chul-soo"], "Kim Chulsoo noi"))
check("T3: 'Kim Minjun' voi ten dang ky 'Kim Min-jun' (lot)", "Minjun" not in _che(["Kim Min-jun"], "Kim Minjun here"))

# 7f-2. khong che nham tu thuong
check("T3: 'Chu Yến' viet lien 6 ky tu khong che 'chuyền' (che qua tay: 'chuyen' = am tiet Viet)",
      "chuyền 3 dừng" in _che(["Chu Yến"], "chuyền 3 dừng"))
check("T3: ten Han 1 tu 2 ky tu '지원' khong vat qua dau cach '보내지 원인' (che qua tay)",
      "보내지 원인" in _che(["지원"], "요청을 보내지 원인 분석"))

# 7f-3. hieu nang: 515 ten, o 5.000 ky tu kieu email xau
_rg = random.Random(3)
_nm = ["%s %s %s" % (_rg.choice(HO), _rg.choice(DEM), _rg.choice(TEN)) for _ in range(500)] + ["김철수", "지원"] * 5
_a = _time.time()
_ct = bc.CheTen(_nm)
for _s in ("a" * 4990 + "@b", ("a" * 50 + "@") * 98, "a@" + "b." * 2499, "nguyen" + "-._ " * 1250 + "x"):
    _ct(_s)
_dt = _time.time() - _a
check("T3: 510 ten x 4 o 5.000 ky tu kieu email xau < 10 s (%.1f s)" % _dt, _dt < 10)

# ============================================================================ 7g. tester B48b: nguong 8, ten Han \s*, email
# 7g-1. ho ten day du phai che
check("T4: 'Hoàng Anh' ghep dung 8 ky tu: lien / cham / HOA",
      _che(["Hoàng Anh"], "hoanganh, Hoàng.Anh, HOANG ANH") == "[ten], [ten], [ten]")
check("T4: 'Đỗ Văn Anh' viet lien 'dovananh' (8 ky tu)", _che(["Đỗ Văn Anh"], "zalo dovananh") == "zalo [ten]")
check("T4: tron cach/lien 'le.vanhung', hashtag '#nguyenvanhung'",
      _che(["Lê Văn Hùng", "Nguyễn Văn Hùng"], "le.vanhung #nguyenvanhung") == "[ten] #[ten]")
check("T4: cach bang NBSP / khoang trang CJK U+3000",
      _che(["Nguyễn Văn Hùng"], "Nguyễn Văn Hùng; Nguyễn　Văn Hùng") == "[ten]; [ten]")
check("T4: email Unicode duoi 2 chu cai che, duoi 1 chu cai khong",
      _che(["X Y"], "hùng@dongjin.com.vn, x@y.co, a@b.c") == "[email], [email], a@b.c")

# 7g-2. khong che nham: nguong 8 voi tu Anh / Viet khong dau
_nm8 = ["Hoàng Anh", "Trần Thanh", "Lê Văn Hùng", "Phạm Minh", "Kim Min-jun", "Park Sung-ho", "Mai Lan", "Lâm Tâm"]
_txt8 = "maintenance, leadership, transport, thanh toan, hoan thanh, chuyen hang, kiem tra, mainland, lamtam"
check("T4: nguong 8 khong che tu thuong Anh / Viet khong dau", _che(_nm8, _txt8) == _txt8)
# 7g-3. ten Han 1 tu 3 ky tu: \s* vat qua dau cach sau tro tu '이' (ho 이 = tro tu chu ngu '이') -> che nham cau thuong
for _nm_h, _t_h in (("이지연", "생산이 지연되었습니다"), ("이지원", "시스템이 지원하지 않는 기능"),
                    ("이수정", "파일이 수정되면 알림"), ("정해진", "일정 해진 시간"), ("이진우", "LOT이 진우")):
    check("T4: ten Han '%s' khong che cau thuong '%s' (che qua tay: \\s* vat qua dau cach)" % (_nm_h, _t_h),
          _che([_nm_h], _t_h) == _t_h)
# gioi han chap nhan B48b: "저는 이 지연입니다" (go cach khac luc dang ky) khong che
check("T4: ten Han '이지연' go lien che; go cach (gioi han B48b) khong che",
      _che(["이지연"], "이지연 대리, 저는 이 지연입니다") == "[ten] 대리, 저는 이 지연입니다")
check("T4: ten Han dinh chu truoc '팀장김철수' van che", _che(["김철수"], "팀장김철수 확인") == "팀장[ten] 확인")
check("T4: ten dang ky co ',' tach dung tu", _che(["Nguyễn, Văn Hùng"], "Nguyễn Văn Hùng noi") == "[ten] noi")

# 7g-4. hieu nang: 300 ten Han + 300 ten La-tinh, o 5.000 ky tu kieu xau
_rg = random.Random(11)
_sy = "김이박최정강조윤장임지원수철민준영현우서연"
_nm = ["".join(_rg.choice(_sy) for _ in range(3)) for _ in range(300)] + \
      ["%s %s %s" % (_rg.choice(HO), _rg.choice(DEM), _rg.choice(TEN)) for _ in range(300)]
_a = _time.time()
_ct = bc.CheTen(_nm)
for _s in (("이 지 원 수 철 " * 1000)[:5000], "이" + " \t" * 2500 + "x", "a." * 2499 + "@b", "a@" + "b-" * 2499 + "!",
           ("a.b@c." * 900)[:5000], "@" * 5000, "ù." * 2499 + "@ù"):
    _ct(_s)
_dt = _time.time() - _a
check("T4: 600 ten x 7 o 5.000 ky tu < 10 s (%.1f s)" % _dt, _dt < 10)

# ============================================================================ 7h. tester B48b vong 2: ten dang ky co dau tach
# 7h-1. ten Han dang ky CO dau cach: \s* tai cho tach, khong bien -> van vat qua tro tu '이' (che nham cau thuong)
for _nm_h, _t_h in (("이 지원", "시스템이 지원하지 않는 기능"), ("이 수정", "파일이 수정되면 알림"),
                    ("정 해진", "일정 해진 시간"), ("이-지연", "생산이 지연되었습니다")):
    check("T5: ten Han dang ky '%s' khong che cau thuong '%s' (che qua tay)" % (_nm_h, _t_h),
          _che([_nm_h], _t_h) == _t_h)
check("T5: ten Han dang ky '이 지원' go lien / go cach / dinh tro tu van che",
      _che(["이 지원"], "저는 이지원입니다, 이 지원입니다") == "저는 [ten]입니다, [ten]입니다")
check("T5: ten Han dang ky lien '이지원' khong che '시스템이 지원'",
      _che(["이지원"], "시스템이 지원하지 않는 기능") == "시스템이 지원하지 않는 기능")
# 7h-2. ten tron La-tinh + Han: phan La-tinh phai co bien chu cai
check("T5: 'Park 지원' khong che trong 'carpark 지원' (che qua tay: phan La-tinh khong co bien)",
      _che(["Park 지원"], "carpark 지원 확대") == "carpark 지원 확대")
check("T5: '이 Jiwon' khong che '시스템이 jiwon' (che qua tay)",
      _che(["이 Jiwon"], "시스템이 jiwon 확인") == "시스템이 jiwon 확인")
check("T5: 'Kim 철수' moi dang van che", _che(["Kim 철수"], "Kim 철수 / kim철수 / KIM  철수") == "[ten] / [ten] / [ten]")
check("T5: 'Lee 지원' khong che 'employee 지원'", _che(["Lee 지원"], "employee 지원") == "employee 지원")
# 7h-3. ten dang ky co ','
check("T5: dang ky 'Nguyễn, Văn Hùng' / 'Nguyễn Văn Hùng,' / 'Nguyễn,,Văn Hùng' che du ho ten",
      _che(["Nguyễn, Văn Hùng"], "Nguyễn Văn Hùng nói") == "[ten] nói"
      and _che(["Nguyễn Văn Hùng,"], "nguyen van hung") == "[ten]"
      and _che(["Nguyễn,,Văn Hùng"], "NguyenVanHung") == "[ten]")
check("T5: dang ky '김,철수' che lien / cach, khong che rieng '철수'",
      _che(["김,철수"], "김철수, 김 철수, 철수") == "[ten], [ten], 철수")

# ============================================================================ 7i. tester B48b vong 3: nhanh B, bien truoc, ten tron 3 chu
# 7i-1. nhanh B (co dau tach + bien truoc) voi tro tu khac dinh lien truoc ho
for _p in "가은는을를의에이":
    check("T6: ten '이 지원' khong che '시스템%s 지원하지'" % _p,
          _che(["이 지원"], "시스템%s 지원하지" % _p) == "시스템%s 지원하지" % _p)
# 7i-2. bien truoc: so / '_' dinh lien truoc ho Han (tro tu '이' sau so: "라인3이" doc "삼이") -> che nham
# gioi han B48b: so/_ lien truoc ho Han — che thua (khong lot ten; _TRUOC chi xet chu cai)
check("T6: gioi han B48b: ten '이 지원', '라인3이 지원 안 됨' bi che (so lien truoc ho Han — che thua)",
      _che(["이 지원"], "라인3이 지원 안 됨") == "라인3[ten] 안 됨")
check("T6: gioi han B48b: ten '이 지원', 'LOT_이 지원' bi che ('_' lien truoc ho Han — che thua)",
      _che(["이 지원"], "LOT_이 지원") == "LOT_[ten]")
check("T6: dau cau / ngoac / so thu tu truoc ten van che",
      _che(["이 지원"], "(이 지원), 1. 이 지원 건") == "([ten]), 1. [ten] 건")
# 7i-3. ten tron 3 chu La-tinh + Han
check("T6: 'Kim Min 철수' moi dang che, khong che 'skim min 철수'",
      _che(["Kim Min 철수"], "Kim Min 철수, kimmin철수, skim min 철수, Kim Min 철수님")
      == "[ten], [ten], skim min 철수, [ten]님")
check("T6: '이 Ji Won' che, khong che '시스템이 ji won' / 'ji wonder'",
      _che(["이 Ji Won"], "이 Ji Won, 이jiwon, 시스템이 ji won, 이 ji wonder")
      == "[ten], [ten], 시스템이 ji won, 이 ji wonder")
check("T6: 'Kim 철 Soo' che, khong che 'Kim 철 Sook'", _che(["Kim 철 Soo"], "Kim 철 Soo, kim철soo, Kim 철 Sook")
      == "[ten], [ten], Kim 철 Sook")
check("T6: gioi han: 'Park 지 원' go 'Park 지원' (tron cach/lien khac dang ky) khong che",
      _che(["Park 지 원"], "Park 지원님") == "Park 지원님")
# 7i-4. hieu nang
_a = _time.time()
_ct = bc.CheTen(["이 지원", "Kim Min 철수"] * 200)
for _s in ("이 " * 2500, "이" + "　" * 4999, "kim " * 1250):
    _ct(_s)
_dt = _time.time() - _a
check("T6: 400 ten tron x 3 o 5.000 ky tu < 10 s (%.1f s)" % _dt, _dt < 10)

# ============================================================================ 8. B50b da nop / chua nop
# File xuat cu (khong cot submitted_at): khong duoc bao "chua nop: 31" (sai) -> "khong ro"


def _muc(md, so):
    """Than muc "## <so>." (tach theo dau dong: "### 2.1" cung chua chuoi "## 2.")."""
    return md.split("\n## %d. " % so, 1)[1].split("\n## %d. " % (so + 1), 1)[0]


_dau = MD.split("\n## 1. ")[0]
check("B50b file cu: dong da nop 'khong ro', khong doan so",
      "Đã nộp: **không rõ** — file xuất trước B50b" in _dau and "Chưa nộp:" not in _dau)
check("B50b dong da nop o dau file (dong bullet dau tien)", MD.splitlines()[2].startswith("- Đã nộp:"))
check("B50b file cu: muc 2 ghi ro tinh tren moi bai co cau (29), khong ro so da nop",
      "Tính trên **mọi** bài có câu trả lời (đã nộp và chưa nộp): **29** bài, trong đó không rõ bao nhiêu đã nộp"
      in _muc(MD, 2))
# File moi: moi dong co cot submitted_at (None = chua nop, nhu /xuat.json). Nop: 100, 101, 102 + 103 (0 cau)
_NOP = {100: "2026-10-01T10:30:00+00:00", 101: "2026-10-01T10:31:00+00:00", 102: "2026-10-01T11:00:00+00:00",
        103: "2026-10-01T10:02:00+00:00"}
_rows2 = [dict(r, submitted_at=_NOP.get(r["respondent_id"])) for r in ROWS]
with contextlib.redirect_stdout(io.StringIO()):
    _md2 = bc.tao_bao_cao(_rows2, DATA, DOC, luc=LUC)
check("B50b: 'Đã nộp: 4 / Chưa nộp: 27' o dau", "- Đã nộp: **4** / Chưa nộp: **27**" in _md2.split("\n## 1. ")[0])
check("B50b: muc 2 tinh tren 29 bai co cau, 3 da nop (103 nop ma 0 cau khong tinh)",
      "(đã nộp và chưa nộp): **29** bài, trong đó **3** đã nộp." in _muc(_md2, 2))
# So lieu muc 2 giong het file khong co cot submitted_at: chua nop van duoc tinh (khong loc). Bo dong "Tinh tren"
_m2a = _muc(MD, 2).split("\n", 3)[3]
_m2b = _muc(_md2, 2).split("\n", 3)[3]
check("B50b: so lieu muc 2 khong doi khi co cot submitted_at (tinh tren moi bai, %d ky tu)" % len(_m2a),
      _m2a == _m2b and len(_m2a) > 500 and "Tính trên" not in _m2a)
check("B50b: muc 3 tro di khong doi", MD.split("\n## 3. ")[1] == _md2.split("\n## 3. ")[1])
# Mot so dong co cot, dong khac khong (file ghep tay): van coi la co cot; dong thieu = chua nop
_rows3 = [dict(r, submitted_at="2026-10-01T10:30:00+00:00") if r["respondent_id"] == 100 else r for r in ROWS]
with contextlib.redirect_stdout(io.StringIO()):
    _md3 = bc.tao_bao_cao(_rows3, DATA, DOC, luc=LUC)
check("B50b: file ghep co mot phan cot -> 1 / 30", "- Đã nộp: **1** / Chưa nộp: **30**" in _md3)
# Khong dong nao (vong rong)
with contextlib.redirect_stdout(io.StringIO()):
    _md4 = bc.tao_bao_cao([], DATA, DOC, luc=LUC)
check("B50b: file rong khong loi", "Đã nộp: **không rõ**" in _md4 and "**0** bài" in _md4)

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
