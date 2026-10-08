# -*- coding: utf-8 -*-
"""B44 / B50 / B50c — bo cau hoi khao sat Khaosat/cau-hoi.yaml (khuon v2, bo cau v3 — docs/khao-sat-v2.md §12).

1. File that: nap duoc (yaml.safe_load), khong anchor/alias, validate() khong loi; in bang 36 to hop
   (job_title x level) so man hinh / so giay / so muc B1 cho chat_ai; moi to hop 1..25 man hinh va <= 600 s
   (truong hop xau nhat: C9 show_if tinh nhu luon hien, B2 du 3 muc -> B6 3 lan).
   Dung §12.1: bo cau v3 (A1, A3, A4, A5 / B1, B2, B6, B5 / C1..C11 / D2, D5, D3, D4), chot cat (khong D1-TIN-MES,
   khong C12-TOC-DO, C9 show_if C8), `cap` tung cau, thang 4 muc 3/2/1/0, exclusive (C5, D3), B2 min 3, C7 hint chi
   doc, C11 en, meta.capabilities 13 ma, {phut} o gioi thieu (so_phut = 7), khoa §9 + cap/show_if cua danh_sach.
2. role_items khop DU 70 ma tai lieu (SX 12, KH 12, MH 12, QA 12, BT 10, KO 6, GD 6) — vi NGUYEN VAN cau trong
   docs/cau-hoi-theo-vai-tro.md; IT-01..06 dung §4; muc theo vai tro + GD cho cap Director.
3. Dot bien trong bo nho (deepcopy, khong ghi file): moi luat validate phai bat dung loi.
4. Thu pha kieu tester (sua tay YAML hay gap): validate khong bao gio nem.
Ban nhap tieng Han (ko_draft: true) chi dem va in, khong lam hong.

Khong Docker, khong mang, khong ghi file. Chay: python tests/test_khaosat_yaml.py (tu thu muc Backend).
"""
import copy
import io
import os
import re
import sys
import unicodedata

import yaml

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


with open(ch.YAML_PATH, encoding="utf-8") as _f:
    RAW = _f.read()
DATA = ch.load()
DOC = ch.codes_from_doc()
PRODUCT = "chat_ai"
META = DATA["meta"]
TITLES = [x["id"] for x in META["job_titles"]]
LEVELS = [x["id"] for x in META["levels"]]
QS = {q["id"]: q for q in DATA["questions"]}


def _q(d, qid):
    return next(q for q in d["questions"] if q["id"] == qid)


def _opt(qid):
    return [(o["id"], o.get("value")) for o in QS[qid]["options"]]


# ============================================================================ 1. file that
check("nap duoc thanh dict", isinstance(DATA, dict) and isinstance(DATA.get("questions"), list))
check("khong anchor/alias: %s" % ch.check_raw(RAW), ch.check_raw(RAW) == [])
_loi = ch.validate(DATA, DOC)
for _x in _loi[:20]:
    print("  loi that:", _x)
check("file that: validate 0 loi (co %d)" % len(_loi), _loi == [])
check("meta.version 2", META["version"] == 2 == ch.VERSION)
check("9 job_titles giu nguyen", TITLES == ["Line Leader", "Production Supervisor", "Production Planner",
                                            "Purchasing Staff", "QC/QA Engineer", "Maintenance Engineer",
                                            "Warehouse Keeper", "Plant Manager", "IT/MES Admin"])
check("4 levels", LEVELS == ["Staff", "Supervisor", "Manager", "Director"])
check("factories TMS/DJVN (code FAC01/DJVN1)", [(x["id"], x["code"]) for x in META["factories"]]
      == [("TMS", "FAC01"), ("DJVN", "DJVN1")])
check("products: chat_ai mo, mes tat", [(p["id"], p["active"]) for p in META["products"]]
      == [("chat_ai", True), ("mes", False)])
check("product_default = chat_ai (1 san pham mo)", ch.product_default(DATA) == "chat_ai"
      and ch.active_products(DATA) == ["chat_ai"])
_d = copy.deepcopy(DATA)
_d["meta"]["products"][1]["active"] = True
check("2 san pham mo -> product_default None", ch.product_default(_d) is None)
check("intro du vi/en/ko, 3 ban khac nhau, so phut la {phut} (API dien)",
      len({META["intro"][lg] for lg in ch.LANGS}) == 3 and "{phut} phút" in META["intro"]["vi"]
      and "ẩn danh" in META["intro"]["vi"] and "{phut} minutes" in META["intro"]["en"]
      and "{phut}분" in META["intro"]["ko"])
# B50c §12.4: "khoang N phut" lay tu so_giay cua bo cau (lam tron len), khong go tay
check("B50c khong con so phut go tay (6 phut / 6 minutes / 6분) trong intro + gioi_thieu",
      not re.search(r"\b6 (?:phút|minutes)|6분", str(META.get("intro")) + str(META.get("gioi_thieu"))))
check("B50c so_phut = ceil(394 / 60) = 7", ch.so_phut(DATA) == 7)
check("B50c thay_phut: chuoi / dict / list, khoa giu, so khong doi",
      ch.thay_phut({"a": "khoảng **{phut} phút**", "b": ["{phut}", 5], "{phut}": None}, 7)
      == {"a": "khoảng **7 phút**", "b": ["7", 5], "{phut}": None})
_d = copy.deepcopy(DATA)
_d["meta"]["answer_types"]["text"]["seconds"] = 143
check("B50c so_phut theo so_giay xau nhat (600 s -> 10)", ch.so_phut(_d) == 10)
check("B50c so_phut khong co san pham mo -> 0, khong nem", ch.so_phut({"meta": {}}) == 0)
# B50b §10.1: 4 phan theo dung thu tu, cu phap dong giao dien hieu
_TD = {lg: [x[3:] for x in META["intro"][lg].splitlines() if x.startswith("## ")] for lg in ch.LANGS}
check("intro vi: 4 tieu de dung §10.1 (%s)" % _TD["vi"], _TD["vi"] == [
    "Sun là gì", "Khảo sát này để làm gì", "Cách làm", "Dữ liệu dùng thế nào"])
check("intro en/ko: 4 tieu de (%s)" % _TD, len(_TD["en"]) == 4 and len(_TD["ko"]) == 4)
for _lg in ch.LANGS:
    _iv = META["intro"][_lg]
    _dong = _iv.splitlines()
    check("intro %s: co gach dau dong '- ', dong trong ngat doan, co **dam**" % _lg,
          any(x.startswith("- ") for x in _dong) and "" in _dong and "**" in _iv)
    check("intro %s: khong dong trong o dau/cuoi, khong khoang trang cuoi dong" % _lg,
          _dong[0] and _dong[-1] and not any(x != x.rstrip() for x in _dong))
    check("intro %s: '**' chan tung dong" % _lg, all(x.count("**") % 2 == 0 for x in _dong))
_iv = META["intro"]["vi"]
check("intro vi du y §10.1 (TMS, DJVN, 3 ngon ngu, nguon, giai doan 1, % dung, Gui, khong danh gia ca nhan)",
      all(s in _iv for s in ("TMS", "DJVN", "tiếng Việt", "tiếng Anh", "tiếng Hàn", "nguồn", "giai đoạn 1",
                             "% câu trả lời đúng", "cần làm được gì", "tự lưu", "Gửi khảo sát",
                             "không ẩn danh", "nhóm phát triển sản phẩm", "đánh giá cá nhân")))
check("intro vi: khong con 'nháp' / TODO", not re.search(r"(?i)nháp|todo|xxx", _iv))
check("intro ko van danh dau nhap (ko_draft: true)", META["intro"].get("ko_draft") is True)
_ks = [b["ko"] for b in META["blocks"]]
check("intro ko: ten 4 phan khop nhan khoi ko %s" % _ks, all(k in META["intro"]["ko"] for k in _ks))
check("intro en: ten 4 phan khop nhan khoi en", all(b["en"] in META["intro"]["en"] for b in META["blocks"]))
check("intro vi: ten 4 phan khop nhan khoi vi", all(b["vi"] in _iv for b in META["blocks"]))
check("khoi A B C D dung nhan vi", [(b["id"], b["vi"]) for b in META["blocks"]]
      == [("A", "Hiện trạng"), ("B", "Nhu cầu"), ("C", "Mốc & kỳ vọng"), ("D", "Niềm tin")])

# B50c (§11.2): meta.gioi_thieu — vi NGUYEN VAN trang mau cua chu SP, en/ko du khuon, ko nhap
_GT = META.get("gioi_thieu") or {}
check("gioi_thieu co vi/en/ko + ko_draft true", all(isinstance(_GT.get(lg), dict) for lg in ch.LANGS)
      and _GT.get("ko_draft") is True)
check("gioi_thieu(): 3 ngon ngu, bo ko_draft", list(ch.gioi_thieu(DATA) or {}) == list(ch.LANGS))
check("gioi_thieu(): YAML khong co khoi -> None", ch.gioi_thieu({"meta": {}}) is None)
for _lg in ch.LANGS:
    _g = _GT.get(_lg) or {}
    _the = _g.get("the") or [{}] * 4
    check("gioi_thieu %s: 4 the 01..04" % _lg, [t.get("so") for t in _the] == ["01", "02", "03", "04"])
    check("gioi_thieu %s: 5 tinh nang / 4 chu de / 4 buoc / 4 cach lam / 4 luu y" % _lg,
          [len(_the[0].get("tinh_nang", [])), len(_the[1].get("chu_de", [])), len(_the[2].get("buoc", [])),
           len(_the[2].get("cach_lam", [])), len(_the[3].get("muc", []))] == [5, 4, 4, 4, 4])
    check("gioi_thieu %s: buoc = nhan meta.blocks" % _lg, _the[2].get("buoc") == [b[_lg] for b in META["blocks"]])
    check("gioi_thieu %s: chu de 02 = nhan meta.blocks" % _lg,
          [x.get("tieu_de") for x in _the[1].get("chu_de", [])] == [b[_lg] for b in META["blocks"]])
check("gioi_thieu: 3 ban khac nhau", len({_GT.get(lg, {}).get("tieu_de") for lg in ch.LANGS}) == 3)
check("gioi_thieu: icon dung bo trang mau (tinh nang / chu de / luu y)",
      [[x["icon"] for x in _GT["vi"]["the"][i][k]] for i, k in ((0, "tinh_nang"), (1, "chu_de"), (3, "muc"))]
      == [["tim", "tong_hop", "hoi_dap", "nhanh", "lien_ket"], ["dong_ho", "muc_tieu", "mui_ten", "kim_cuong"],
          ["chu_y", "nguoi", "cam", "tai_lieu"]])
check("gioi_thieu: icon en/ko giong vi", all(
    [x["icon"] for x in _GT[lg]["the"][i][k]] == [x["icon"] for x in _GT["vi"]["the"][i][k]]
    for lg in ("en", "ko") for i, k in ((0, "tinh_nang"), (1, "chu_de"), (3, "muc"))))
_MAU = os.path.join(ROOT, "docs", "khao-sat-hero-mau.html")
check("co trang mau docs/khao-sat-hero-mau.html", os.path.isfile(_MAU))
if os.path.isfile(_MAU):
    import html as _html
    with open(_MAU, encoding="utf-8") as _f:
        _m = _f.read()
    # <br> la cho xuong dong trong mau (vd "Tra cứu<br>thông tin"); the khac (<b>) nam giua chu -> bo han
    _m = re.sub(r"<[^>]+>", "", re.sub(r"<br\s*/?>", " ", _m[_m.find("<body"):]))
    _m = re.sub(r"\s+", " ", _html.unescape(_m))

    def _chuoi(x, out):
        if isinstance(x, str):
            out.append(x)
        elif isinstance(x, dict):
            for k, v in x.items():
                if k != "icon":
                    _chuoi(v, out)
        elif isinstance(x, list):
            for v in x:
                _chuoi(v, out)
        return out
    # Trang mau ghi "6 phut"; YAML de {phut} cho API dien (B50c §12.4) -> so voi mau sau khi thay bang 6
    _thieu = [s for s in _chuoi(ch.thay_phut(_GT.get("vi"), 6), [])
              if re.sub(r"\s+", " ", s.replace("**", "")) not in _m]
    check("gioi_thieu vi: moi chuoi co NGUYEN VAN trong trang mau (khac: %s)" % _thieu[:3], not _thieu)
    check("gioi_thieu vi: chu dam dung mau ({phut} phut, uu tien phat trien, tieu chuan, Gui khao sat)",
          "**ưu tiên phát triển**" in _GT["vi"]["the"][1]["ket_qua"]
          and "**tiêu chuẩn đánh giá Sun**" in _GT["vi"]["the"][1]["ket_qua"]
          and "**Gửi khảo sát**" in _GT["vi"]["the"][2]["cach_lam"][3] and "**{phut} phút**" in _GT["vi"]["thoi_gian"])
_sec = {t: v["seconds"] for t, v in META["answer_types"].items()}
check("giay tung kieu dung §2 %s" % _sec, _sec == {"number": 12, "choice": 10, "multi": 15, "scale": 8,
                                                   "pick_list": 30, "rank": 25, "text": 40})
check("khong con kieu v1", not any(q["type"] in ("need3", "pick3", "current_state", "scale5")
                                   for q in DATA["questions"]))
check("moi cau product chat_ai", all(q["product"] == PRODUCT for q in DATA["questions"]))

_IDS = ["A1-PHUT-NGAY", "A3-THOI-GIAN-1-CAU", "A4-MAN-HINH", "A5-LECH-SO",
        "B1-CAU-CAN", "B2-TOP3", "B6-TRA-LOI", "B5-THEM",
        "C1-HOI-TIEP", "C2-XUYEN-MIEN", "C3-TRUY-XUAT", "C4-NGUON", "C5-HINH-THUC-NGUON", "C6-THOI-GIAN",
        "C7-SAU-PHAN-TICH", "C8-CANH-BAO", "C9-LOAI-CANH-BAO", "C10-CA-NHAN", "C11-DO-CHINH-XAC",
        "D2-YEU-TO-TIN", "D5-NGUYEN-NHAN", "D3-LO-NGAI", "D4-GOP-Y"]
check("bo cau dung §12.1 (thu tu A -> D, id dung bang)", [q["id"] for q in DATA["questions"]] == _IDS)
check("chot cat §12.1: khong D1-TIN-MES, khong C12-TOC-DO", "D1-TIN-MES" not in QS and "C12-TOC-DO" not in QS)
check("bo khoi v2: A2, A6, B3, B4, C1 rank M1..M7, C4 %, C5 lan/tuan, C6 dung thu, D2-DE-TIN",
      not set(QS) & {"A2-LAN-TUAN", "A6-CHAM-QUYET-DINH", "B3-TAN-SUAT", "B4-PHUT-MOI-LAN", "C1-UU-TIEN",
                     "C2-DO-CHINH-XAC", "C3-TOC-DO", "C4-GIAM-THOI-GIAN", "C5-LAN-DUNG", "C6-THU-NGHIEM",
                     "D2-DE-TIN"})
_TYPE = {"A1-PHUT-NGAY": "number", "A3-THOI-GIAN-1-CAU": "choice", "A4-MAN-HINH": "number", "A5-LECH-SO": "choice",
         "B1-CAU-CAN": "pick_list", "B2-TOP3": "rank", "B6-TRA-LOI": "multi", "B5-THEM": "text",
         "C1-HOI-TIEP": "choice", "C2-XUYEN-MIEN": "choice", "C3-TRUY-XUAT": "choice", "C4-NGUON": "choice",
         "C5-HINH-THUC-NGUON": "multi", "C6-THOI-GIAN": "multi", "C7-SAU-PHAN-TICH": "multi", "C8-CANH-BAO": "choice",
         "C9-LOAI-CANH-BAO": "multi", "C10-CA-NHAN": "choice", "C11-DO-CHINH-XAC": "choice",
         "D2-YEU-TO-TIN": "multi", "D5-NGUYEN-NHAN": "choice", "D3-LO-NGAI": "multi", "D4-GOP-Y": "text"}
check("kieu tung cau dung §12.1", {q["id"]: q["type"] for q in DATA["questions"]} == _TYPE)
_CAP = {"A1-PHUT-NGAY": [], "A3-THOI-GIAN-1-CAU": [], "A4-MAN-HINH": [], "A5-LECH-SO": ["08"], "B1-CAU-CAN": [],
        "B2-TOP3": [], "B6-TRA-LOI": ["06", "08", "10"], "B5-THEM": [], "C1-HOI-TIEP": ["02", "07"],
        "C2-XUYEN-MIEN": ["03"], "C3-TRUY-XUAT": ["05"], "C4-NGUON": ["08"], "C5-HINH-THUC-NGUON": ["08"],
        "C6-THOI-GIAN": ["12"], "C7-SAU-PHAN-TICH": ["06", "10"], "C8-CANH-BAO": ["09"], "C9-LOAI-CANH-BAO": ["09"],
        "C10-CA-NHAN": ["11"], "C11-DO-CHINH-XAC": [], "D2-YEU-TO-TIN": ["08"], "D5-NGUYEN-NHAN": ["06"],
        # reviewer B50c: cap 13 (quyen du lieu) do o D3 ("Lo du lieu nha may"), khong o D2
        "D3-LO-NGAI": ["13"], "D4-GOP-Y": []}
check("cap tung cau dung §12.1 (khai ro ca [] )", {q["id"]: q.get("cap") for q in DATA["questions"]} == _CAP)
check("meta.capabilities: dung 13 ma 01..13, ten ROADMAP 7.10",
      list(META["capabilities"]) == list(ch.CAPS) and META["capabilities"]["10"] == "Hành động / đề xuất"
      and META["capabilities"]["08"] == "Dẫn chứng / giải thích")
check("moi cau roles * va du 4 cap", all(q["roles"] == ["*"] and q["levels"] == LEVELS for q in DATA["questions"]))
check("khong bat buoc: B1, B5, D4", sorted(q["id"] for q in DATA["questions"] if q.get("required") is False)
      == ["B1-CAU-CAN", "B5-THEM", "D4-GOP-Y"])
for _qid, _mn, _mx, _st, _u in (("A1-PHUT-NGAY", 0, 480, 5, "phút"), ("A4-MAN-HINH", 0, 30, 1, "màn hình")):
    _qq = QS[_qid]
    check("%s: %s-%s step %s, don vi %s" % (_qid, _mn, _mx, _st, _u),
          (_qq["min"], _qq["max"], _qq["step"], _qq["unit"]["vi"]) == (_mn, _mx, _st, _u))
check("A4 nhac lai vi du cua A3 (ca 3 ngon ngu)", all(
    re.search(r"“[^”]+”", QS["A4-MAN-HINH"][lg]) and re.search(r"“[^”]+”", QS["A4-MAN-HINH"][lg]).group(0)
    in QS["A3-THOI-GIAN-1-CAU"][lg] for lg in ch.LANGS))
_A3 = [("lt1", 0.5), ("p1_5", 3), ("p5_15", 10), ("p15_30", 22), ("p30_60", 45), ("gt60", 90), ("khong_lay_duoc", None)]
check("A3 bucket + value giu nhu v2", _opt("A3-THOI-GIAN-1-CAU") == _A3)
_LAN = [("n0", 0), ("n1_2", 1.5), ("n3_5", 4), ("n6_10", 8), ("gt10", 15)]
check("A5 value giu nhu v2", _opt("A5-LECH-SO") == _LAN)
check("C11 80/90/95/99/100 (nhu C2 v2)", [v for _, v in _opt("C11-DO-CHINH-XAC")] == [80, 90, 95, 99, 100])
check("C11 en dung cau chu SP", QS["C11-DO-CHINH-XAC"]["en"]
      == "What share of answers must Sun get right before you'd switch to it?")
_T4 = [("rat_can", 3), ("can", 2), ("khong_quan_trong", 1), ("khong_can", 0)]
_T4Q = ("C1-HOI-TIEP", "C2-XUYEN-MIEN", "C3-TRUY-XUAT", "C8-CANH-BAO", "C10-CA-NHAN", "D5-NGUYEN-NHAN")
for _qid in _T4Q:
    check("%s: thang 4 muc rat_can/can/khong_quan_trong/khong_can = 3/2/1/0" % _qid, _opt(_qid) == _T4
          and [o["vi"] for o in QS[_qid]["options"]] == ["Rất cần", "Cần", "Không quan trọng", "Không cần"])
check("C4 Luon luon 3 / Thuong xuyen 2 / Chi khi quan trong 1 / Khong can 0",
      _opt("C4-NGUON") == [("luon_luon", 3), ("thuong_xuyen", 2), ("khi_quan_trong", 1), ("khong_can", 0)]
      and [o["vi"] for o in QS["C4-NGUON"]["options"]] == ["Luôn luôn", "Thường xuyên", "Chỉ khi quan trọng",
                                                            "Không cần"])
_EXCL = {(q["id"], o["id"]) for q in DATA["questions"] for o in q.get("options") or [] if o.get("exclusive")}
# reviewer B50c: them B6 "Chi con so" va C7 "Chi dua thong tin" — chu "Chi" mau thuan khi chon kem lua chon khac
check("exclusive dung C5 'Khong can', D3 'Khong lo ngai gi', B6 'Chi con so', C7 'Chi dua thong tin' (%s)" % _EXCL,
      _EXCL == {("C5-HINH-THUC-NGUON", "khong_can"), ("D3-LO-NGAI", "khong_lo"), ("B6-TRA-LOI", "chi_so"),
                ("C7-SAU-PHAN-TICH", "chi_thong_tin")})
check("C9 show_if C8 in [rat_can, can]; chi C9 co show_if",
      QS["C9-LOAI-CANH-BAO"]["show_if"] == {"question": "C8-CANH-BAO", "in": ["rat_can", "can"]}
      and [q["id"] for q in DATA["questions"] if q.get("show_if")] == ["C9-LOAI-CANH-BAO"])
check("B2 rank tu B1, min 3, max 3", (QS["B2-TOP3"]["options_from"], QS["B2-TOP3"].get("min"), QS["B2-TOP3"]["max"])
      == ("B1-CAU-CAN", 3, 3))
check("B6 repeat_for B2-TOP3, co {item} ca 3 ngon ngu, 7 dang tra loi",
      QS["B6-TRA-LOI"]["repeat_for"] == "B2-TOP3" and all("{item}" in QS["B6-TRA-LOI"][lg] for lg in ch.LANGS)
      and [o["id"] for o in QS["B6-TRA-LOI"]["options"]] == ["chi_so", "nguyen_nhan", "phan_tich", "bieu_do",
                                                              "chi_tiet", "link_mes", "de_xuat"])
check("C7 hint: giai doan nay Sun chi doc, khong thao tac MES (vi/en/ko)",
      "chỉ đọc, không thao tác MES" in QS["C7-SAU-PHAN-TICH"]["hint"]["vi"]
      and "does not act in the MES" in QS["C7-SAU-PHAN-TICH"]["hint"]["en"] and QS["C7-SAU-PHAN-TICH"]["hint"]["ko"])
check("C7 6 lua chon, co 'Thao tac tren he thong'", len(QS["C7-SAU-PHAN-TICH"]["options"]) == 6
      and QS["C7-SAU-PHAN-TICH"]["options"][-1]["id"] == "thao_tac")
check("C5 5 / C6 7 / C9 6 / D2 8 / D3 6 lua chon",
      [len(QS[x]["options"]) for x in ("C5-HINH-THUC-NGUON", "C6-THOI-GIAN", "C9-LOAI-CANH-BAO", "D2-YEU-TO-TIN",
                                       "D3-LO-NGAI")] == [5, 7, 6, 8, 6])
check("multi khong co value so (chon nhieu, bao cao dem %)", all(o.get("value") is None for q in DATA["questions"]
                                                                  if q["type"] == "multi" for o in q["options"]))
check("cau vi co **dam**", all("**" in q["vi"] for q in DATA["questions"] if q["id"] not in ("B5-THEM", "D4-GOP-Y")))
check("YAML ghi ly do cat D1-TIN-MES / C12-TOC-DO / C9 show_if trong chu thich",
      all(re.search(r"#[^\n]*CẮT[^\n]*" + re.escape(x), RAW) for x in ("D1-TIN-MES", "C12-TOC-DO", "C8")))

print("\n%-22s %-11s %5s %6s %6s" % ("job_title", "level", "cau", "giay", "muc B1"))
_nang = (0, 0, "")
for t in TITLES:
    for lv in LEVELS:
        c, s = ch.count_for(t, lv, PRODUCT, DATA)
        m = len(ch.items_for(DATA, t, lv))
        print("%-22s %-11s %5d %6d %6d" % (t, lv, c, s, m))
        check("%s/%s: 1..25 cau (%d)" % (t, lv, c), 1 <= c <= 25)
        check("%s/%s: <= 600 s (%d)" % (t, lv, s), s <= 600)
        check("%s/%s: B1 co muc (%d)" % (t, lv, m), m >= 6)
        if (s, c) > _nang[:2]:
            _nang = (s, c, "%s/%s" % (t, lv))
print("Nang nhat: %s — %d cau, %d s (so_phut %d)\n" % (_nang[2], _nang[1], _nang[0], ch.so_phut(DATA)))
# §12.1 truong hop xau nhat: A 4 + B (B1, B2, 3xB6, B5) 6 + C 11 (co C9) + D 4 = 25
check("dem §12.1: 25 man hinh cho moi to hop (xau nhat)",
      {ch.count_for(t, lv, PRODUCT, DATA)[0] for t in TITLES for lv in LEVELS} == {25})
check("giay: A (12+10+12+10=44) + B (30+25+3x15+40=140) + C (7x10+4x15... =130) + D (15+10+15+40=80) = 394",
      {ch.count_for(t, lv, PRODUCT, DATA) for t in TITLES for lv in LEVELS} == {(25, 394)})
_d = copy.deepcopy(DATA)
del _q(_d, "C9-LOAI-CANH-BAO")["show_if"]
check("C9 show_if van duoc dem (bo show_if khong doi so cau / giay)",
      ch.count_for("Line Leader", "Staff", PRODUCT, _d) == ch.count_for("Line Leader", "Staff", PRODUCT, DATA))
check("count_for san pham tat (mes) -> 0", ch.count_for("Line Leader", "Staff", "mes", DATA) == (0, 0))

# danh_sach: khoa §9 + B50c cap / show_if, thu tu, nhan dung ngon ngu
_KEYS = {"id", "block", "type", "text", "hint", "options", "items", "unit", "min", "max", "step", "min_label",
         "max_label", "options_from", "repeat_for", "required", "cap", "show_if"}
for lg in ch.LANGS:
    _l = ch.danh_sach(DATA, "Line Leader", "Director", PRODUCT, lg)
    check("danh_sach %s: moi cau du khoa §9 + cap/show_if" % lg, all(set(q) == _KEYS for q in _l))
    check("danh_sach %s: thu tu A -> D, trong khoi theo YAML" % lg, [q["id"] for q in _l] == _IDS)
    check("danh_sach %s: text dung ngon ngu" % lg, all(q["text"] == QS[q["id"]][lg] for q in _l))
    check("danh_sach %s: moi option co exclusive bool" % lg, all(
        set(o) == {"id", "label", "value", "note", "exclusive"} and isinstance(o["exclusive"], bool)
        for q in _l for o in q["options"]))
_l = {q["id"]: q for q in ch.danh_sach(DATA, "Line Leader", "Staff", PRODUCT, "vi")}
check("danh_sach cap = YAML", {k: v["cap"] for k, v in _l.items()} == _CAP)
check("A1: unit/min/max/step, khong options/items, show_if null", (
    _l["A1-PHUT-NGAY"]["unit"], _l["A1-PHUT-NGAY"]["min"], _l["A1-PHUT-NGAY"]["max"], _l["A1-PHUT-NGAY"]["step"],
    _l["A1-PHUT-NGAY"]["options"], _l["A1-PHUT-NGAY"]["items"], _l["A1-PHUT-NGAY"]["hint"],
    _l["A1-PHUT-NGAY"]["show_if"]) == ("phút", 0, 480, 5, [], [], None, None))
check("A3: options id/label/value/exclusive", _l["A3-THOI-GIAN-1-CAU"]["options"][0] == {
    "id": "lt1", "label": "Dưới 1 phút", "value": 0.5, "note": None, "exclusive": False})
check("B1: items SX-01..12 nhan vi, required false", [x["id"] for x in _l["B1-CAU-CAN"]["items"]] == DOC["SX"]
      and _l["B1-CAU-CAN"]["required"] is False and _l["B1-CAU-CAN"]["options"] == [])
check("B2: rank tu B1, min 3, max 3, options []", (_l["B2-TOP3"]["options_from"], _l["B2-TOP3"]["min"],
                                                   _l["B2-TOP3"]["max"], _l["B2-TOP3"]["options"])
      == ("B1-CAU-CAN", 3, 3, []))
check("B6: repeat_for B2-TOP3, multi, cap 06/08/10", _l["B6-TRA-LOI"]["repeat_for"] == "B2-TOP3"
      and "{item}" in _l["B6-TRA-LOI"]["text"] and _l["B6-TRA-LOI"]["cap"] == ["06", "08", "10"]
      and _l["B6-TRA-LOI"]["min"] is None)
check("C5: 'Khong can' exclusive, cac lua chon khac khong",
      [(o["id"], o["exclusive"]) for o in _l["C5-HINH-THUC-NGUON"]["options"]][-1] == ("khong_can", True)
      and not any(o["exclusive"] for o in _l["C5-HINH-THUC-NGUON"]["options"][:-1]))
check("C7: hint vi", _l["C7-SAU-PHAN-TICH"]["hint"] == QS["C7-SAU-PHAN-TICH"]["hint"]["vi"])
check("C9: show_if {question, in}", _l["C9-LOAI-CANH-BAO"]["show_if"] == {"question": "C8-CANH-BAO",
                                                                         "in": ["rat_can", "can"]})
check("C1: thang 4 muc, value 3..0", [(o["id"], o["value"]) for o in _l["C1-HOI-TIEP"]["options"]] == _T4)
check("D4: text required false", _l["D4-GOP-Y"]["required"] is False and _l["D4-GOP-Y"]["max"] is None)
_ko = {q["id"]: q for q in ch.danh_sach(DATA, "Line Leader", "Staff", PRODUCT, "ko")}
check("ko: nhan muc B1 tieng Han", _ko["B1-CAU-CAN"]["items"][0]["label"] == META["role_items"]["items"][0]["ko"])
check("lang la 'fr' -> nhan None, khong nem", all(q["text"] is None for q in ch.danh_sach(DATA, "Line Leader", "Staff",
                                                                                        PRODUCT, "fr")))
# show_if_dung: luat an/hien dung chung cho API (luu, /nop) va giao dien
_C9 = QS["C9-LOAI-CANH-BAO"]
check("show_if_dung: C8 rat_can / can -> hien; khong_can / khong_quan_trong / chua tra loi -> an",
      ch.show_if_dung(_C9, ["rat_can"]) and ch.show_if_dung(_C9, ["can"])
      and not ch.show_if_dung(_C9, ["khong_can"]) and not ch.show_if_dung(_C9, ["khong_quan_trong"])
      and not ch.show_if_dung(_C9, []) and not ch.show_if_dung(_C9, None))
check("show_if_dung: cau khong show_if -> luon hien", ch.show_if_dung(QS["C8-CANH-BAO"], []))

# ============================================================================ 2. role_items khop tai lieu
_dem = {k: len(v) for k, v in DOC.items()}
check("tai lieu: SX12 KH12 MH12 QA12 BT10 KO6 GD6 (%s)" % _dem,
      _dem == {"SX": 12, "KH": 12, "MH": 12, "QA": 12, "BT": 10, "KO": 6, "GD": 6})
_RI = {x["id"]: x for x in META["role_items"]["items"]}
_codes = [c for v in DOC.values() for c in v]
check("role_items = 70 ma tai lieu + IT-01..06", sorted(_RI) == sorted(_codes + ["IT-0%d" % i for i in range(1, 7)]))
_TL = bc.doc_tu_file()
_lech = [c for c in _codes if _RI[c]["vi"] != _TL[c]["cau"]]
check("vi NGUYEN VAN cau trong tai lieu (bo **) — lech: %s" % _lech, _lech == [])
_IT = {"IT-01": "Cùng một chỉ số mà các màn hình / báo cáo MES ra số khác nhau — vì sao, lệch ở đâu?",
       "IT-02": "Con số trên màn hình này lấy từ bảng nào, lọc theo điều kiện gì?",
       "IT-03": "Tuần này người dùng gặp lỗi gì nhiều nhất, ở màn hình nào?",
       "IT-04": "Màn hình / chức năng MES nào ít người dùng, cái nào dùng nhiều nhất?",
       "IT-05": "Dữ liệu nhập sai / thiếu ở đâu (dừng máy không ghi nguyên nhân, lịch ca chồng giờ…)?",
       "IT-06": "Đồng bộ dữ liệu đêm qua có lỗi không, bảng nào lệch?"}
check("IT-01..06 vi dung §4", all(_RI[k]["vi"] == v for k, v in _IT.items()))
check("groups dung §4", META["role_items"]["groups"] == {
    "SX": ["Line Leader", "Production Supervisor"], "KH": ["Production Planner"], "MH": ["Purchasing Staff"],
    "QA": ["QC/QA Engineer"], "BT": ["Maintenance Engineer"], "KO": ["Warehouse Keeper"], "GD": ["Plant Manager"],
    "IT": ["IT/MES Admin"]} and META["role_items"]["director_groups"] == ["GD"])


def _muc(t, lv):
    return [x["id"] for x in ch.items_for(DATA, t, lv)]


check("Line Leader/Staff: SX-01..12", _muc("Line Leader", "Staff") == DOC["SX"])
check("Line Leader/Director: SX + GD", _muc("Line Leader", "Director") == DOC["SX"] + DOC["GD"])
check("Plant Manager/Director: GD mot lan", _muc("Plant Manager", "Director") == DOC["GD"])
check("IT/MES Admin/Manager: chi IT (khong GD nhu v1)", _muc("IT/MES Admin", "Manager") == sorted(_IT))
check("IT/MES Admin/Director: IT + GD", _muc("IT/MES Admin", "Director") == sorted(_IT) + DOC["GD"])
check("Warehouse Keeper/Supervisor: KO", _muc("Warehouse Keeper", "Supervisor") == DOC["KO"])
check("job_title la -> khong muc, khong nem", _muc("Chef", "Staff") == [])

# thuat ngu noi bo khong lo ra nguoi dung: vi + en, ca cau, lua chon, nhan meta
_NOI_BO = re.compile(r"graph|cạnh|\bnode\b|\bedge\b|\b[NE]\d+\b|intent|sun_dw|\bSQL\b|fact_|dim_", re.I)


def _chu(x, out):
    if isinstance(x, dict):
        for k, v in x.items():
            if k in ("vi", "en") and isinstance(v, str):
                out.append((x.get("id"), k, v))
            else:
                _chu(v, out)
    elif isinstance(x, list):
        for v in x:
            _chu(v, out)
    return out


_lo = [(i, k) for i, k, v in _chu(DATA, []) if _NOI_BO.search(v)]
check("khong thuat ngu noi bo trong vi/en: %s" % _lo, _lo == [])
check("file that: toan bo NFC", unicodedata.normalize("NFC", RAW) == RAW)
check("file that: khong byte dieu khien la", not any(ord(c) < 32 and c not in "\n" for c in RAW))


# ============================================================================ 3. dot bien
def _bat(ten, sua, can):
    """Sua ban sao; loi phai chua chuoi `can`, validate khong duoc nem."""
    d = copy.deepcopy(DATA)
    sua(d)
    try:
        loi = ch.validate(d, DOC)
    except Exception as e:  # noqa: BLE001
        check("dot bien %s: validate nem %s: %s" % (ten, type(e).__name__, e), False)
        return
    check("dot bien %s: bat duoc '%s' (loi: %s)" % (ten, can, loi[:4]), any(can in x for x in loi))


def _ri(d):
    return d["meta"]["role_items"]


def _it(d, ma):
    return next(x for x in _ri(d)["items"] if x["id"] == ma)


def _sc(d):
    """v3 khong con cau scale (D1 da cat) -> them mot cau scale hop le vao ban sao (mot lan) de lam hong luat scale."""
    for q in d["questions"]:
        if q["id"] == "D9-X-SCALE-0":
            return q
    q = {"id": "D9-X-SCALE-0", "block": "D", "product": PRODUCT, "type": "scale", "roles": ["Line Leader"],
         "levels": ["Staff"], "vi": "x", "en": "x", "ko": "x", "ko_draft": True, "min": 1, "max": 5,
         "min_label": {"vi": "a", "en": "a", "ko": "a", "ko_draft": True},
         "max_label": {"vi": "b", "en": "b", "ko": "b", "ko_draft": True}}
    d["questions"].append(q)
    return q


def _rf(d):
    """v3 khong con rank fixed (C1 M1..M7 da bo) -> doi C6-THOI-GIAN (multi, 7 lua chon) thanh rank fixed max 3."""
    q = _q(d, "C6-THOI-GIAN")
    q.update(type="rank", options_from="fixed", max=3)
    return q


_bat("version 1", lambda d: d["meta"].update(version=1), "meta.version phai la 2")
_bat("trung id", lambda d: _q(d, "A4-MAN-HINH").update(id="A1-PHUT-NGAY"), "id trung: A1-PHUT-NGAY")
_bat("thieu ko", lambda d: _q(d, "A4-MAN-HINH").pop("ko"), "cau A4-MAN-HINH: thieu/rong 'ko'")
_bat("en rong", lambda d: _q(d, "D4-GOP-Y").update(en="  "), "cau D4-GOP-Y: thieu/rong 'en'")
_bat("thieu ko_draft", lambda d: _q(d, "C3-TRUY-XUAT").pop("ko_draft"), "cau C3-TRUY-XUAT: thieu ko_draft")
_bat("ko lua chon rong", lambda d: _q(d, "D3-LO-NGAI")["options"][0].update(ko=""),
     "lua chon sai_so: thieu/rong 'ko'")
_bat("role la", lambda d: _q(d, "A1-PHUT-NGAY")["roles"].append("Chef"), "cau A1-PHUT-NGAY: vai tro la 'Chef'")
_bat("level la", lambda d: _q(d, "A1-PHUT-NGAY")["levels"].append("CEO"), "cau A1-PHUT-NGAY: level la 'CEO'")
_bat("block la", lambda d: _q(d, "D4-GOP-Y").update(block="E"), "cau D4-GOP-Y: chu dau id khac block")
_bat("block khong co trong meta", lambda d: [_q(d, "D4-GOP-Y").update(block="E", id="E1-GOP-Y")],
     "cau E1-GOP-Y: block la 'E'")
_bat("product la", lambda d: _q(d, "A1-PHUT-NGAY").update(product="xyz"), "cau A1-PHUT-NGAY: product la 'xyz'")
_bat("kieu v1 need3", lambda d: _q(d, "A5-LECH-SO").update(type="need3"), "cau A5-LECH-SO: type la 'need3'")
_bat("answer_types co kieu v1", lambda d: d["meta"]["answer_types"].update(need3={"seconds": 10}),
     "meta.answer_types: kieu la 'need3'")
_bat("answer_types thieu rank", lambda d: d["meta"]["answer_types"].pop("rank"), "meta.answer_types thieu rank")
_bat("seconds am", lambda d: d["meta"]["answer_types"]["text"].update(seconds=-5), "seconds phai la so nguyen > 0")
_bat("seconds bool", lambda d: d["meta"]["answer_types"]["text"].update(seconds=True), "seconds phai la so nguyen > 0")
_bat("khong san pham mo", lambda d: d["meta"]["products"][0].update(active=False),
     "meta.products: khong co san pham nao active")
_bat("active chuoi", lambda d: d["meta"]["products"][0].update(active="yes"), "active phai la true/false")
_bat("mes mo nhung khong co cau", lambda d: d["meta"]["products"][1].update(active=True),
     "san pham mes dang active nhung khong co cau nao")
_bat("product id chu hoa", lambda d: d["meta"]["products"][0].update(id="Chat_AI"), "meta.products[0]: id sai mau")
_bat("intro thieu ko", lambda d: d["meta"]["intro"].pop("ko"), "meta.intro: thieu/rong 'ko'")
_bat("intro la chuoi", lambda d: d["meta"].update(intro="Xin chào"), "meta.intro: phai la mapping")
# B50b: chu SP xoa nham mot phan / quen dau dong dam
_bat("intro vi mat mot tieu de", lambda d: d["meta"]["intro"].update(
    vi=d["meta"]["intro"]["vi"].replace("## Dữ liệu dùng thế nào", "Dữ liệu dùng thế nào")),
    "meta.intro 'vi': can du 4 tieu de '## ' (co 3)")
_bat("intro en tieu de khong dau cach", lambda d: d["meta"]["intro"].update(
    en=d["meta"]["intro"]["en"].replace("## Why", "##Why")), "meta.intro 'en': can du 4 tieu de")
_bat("intro ko mot dong", lambda d: d["meta"]["intro"].update(ko="Sun 설문"), "meta.intro 'ko': can du 4 tieu de")
_bat("intro vi '**' le", lambda d: d["meta"]["intro"].update(
    vi=d["meta"]["intro"]["vi"].replace("**{phut} phút**", "**{phut} phút")), "meta.intro 'vi' dong")
_bat("intro thieu ko_draft", lambda d: d["meta"]["intro"].pop("ko_draft"), "meta.intro: thieu ko_draft")
# B50c (§11.2): chu SP sua tay meta.gioi_thieu
_GV = lambda d: d["meta"]["gioi_thieu"]  # noqa: E731
_bat("gioi_thieu thieu cta_nut", lambda d: _GV(d)["vi"].pop("cta_nut"), "meta.gioi_thieu.vi.cta_nut: thieu/rong")
_bat("gioi_thieu thieu ko", lambda d: _GV(d).pop("ko"), "meta.gioi_thieu.ko: thieu hoac khong phai mapping")
_bat("gioi_thieu thieu ko_draft", lambda d: _GV(d).pop("ko_draft"), "meta.gioi_thieu: thieu ko_draft")
_bat("gioi_thieu la chuoi", lambda d: d["meta"].update(gioi_thieu="Xin chào"), "meta.gioi_thieu: phai la mapping")
_bat("gioi_thieu the 01 thieu ghi_chu", lambda d: _GV(d)["en"]["the"][0].pop("ghi_chu"),
     "meta.gioi_thieu.en.the[0].ghi_chu: thieu/rong")
_bat("gioi_thieu chi 3 the", lambda d: _GV(d)["vi"]["the"].pop(), "meta.gioi_thieu.vi.the: can 4 the")
_bat("gioi_thieu the doi cho 01 <-> 02", lambda d: _GV(d)["vi"]["the"].reverse(), "meta.gioi_thieu.vi.the[0]")
_bat("gioi_thieu icon la", lambda d: _GV(d)["vi"]["the"][0]["tinh_nang"][0].update(icon="kinh_lup"),
     "meta.gioi_thieu.vi.the[0].tinh_nang[0].icon: la 'kinh_lup'")
_bat("gioi_thieu icon thieu", lambda d: _GV(d)["ko"]["the"][3]["muc"][1].pop("icon"),
     "meta.gioi_thieu.ko.the[3].muc[1].icon: la None")
_bat("gioi_thieu icon la list", lambda d: _GV(d)["vi"]["the"][1]["chu_de"][0].update(icon=["tim"]),
     "meta.gioi_thieu.vi.the[1].chu_de[0].icon")
_bat("gioi_thieu 4 tinh nang", lambda d: _GV(d)["vi"]["the"][0]["tinh_nang"].pop(),
     "meta.gioi_thieu.vi.the[0].tinh_nang: can 5 muc (co 4)")
_bat("gioi_thieu luu y la chuoi", lambda d: _GV(d)["vi"]["the"][3].update(muc="Lưu ý"),
     "meta.gioi_thieu.vi.the[3].muc: can 4 muc (co khong)")
_bat("gioi_thieu buoc lech blocks vi", lambda d: _GV(d)["vi"]["the"][2]["buoc"].__setitem__(2, "Mốc và kỳ vọng"),
     "meta.gioi_thieu.vi.the[2].buoc: khong khop nhan meta.blocks 'vi'")
_bat("gioi_thieu buoc dung khi doi nhan blocks en", lambda d: d["meta"]["blocks"][3].update(en="Confidence"),
     "meta.gioi_thieu.en.the[2].buoc: khong khop nhan meta.blocks 'en'")
_bat("gioi_thieu '**' le", lambda d: _GV(d)["vi"]["the"][1].update(
    ket_qua=_GV(d)["vi"]["the"][1]["ket_qua"].replace("**ưu tiên phát triển**", "**ưu tiên phát triển")),
    "meta.gioi_thieu.vi.the[1].ket_qua: '**' le")
_bat("gioi_thieu cach lam '**' le", lambda d: _GV(d)["en"]["the"][2]["cach_lam"].__setitem__(3, "Press **Submit"),
     "meta.gioi_thieu.en.the[2].cach_lam[3]: '**' le")
_bat("gioi_thieu chu NFD", lambda d: _GV(d)["vi"].update(tieu_de=unicodedata.normalize("NFD", "Khảo sát về Sun")),
     "meta.gioi_thieu.vi.tieu_de: khong o dang NFC")
_bat("gioi_thieu so la so", lambda d: _GV(d)["vi"]["the"][0].update(so=1), "meta.gioi_thieu.vi.the[0].so")
_d = copy.deepcopy(DATA)
del _d["meta"]["gioi_thieu"]
check("gioi_thieu khong co -> khong loi (giao dien ve intro)", ch.validate(_d, DOC) == [])
for _ten, _sua in [("the la dict", lambda d: _GV(d)["vi"].update(the={"so": "01"})),
                   ("the[0] la chuoi", lambda d: _GV(d)["vi"]["the"].__setitem__(0, "01")),
                   ("tinh_nang[0] la chuoi", lambda d: _GV(d)["vi"]["the"][0]["tinh_nang"].__setitem__(0, "tim")),
                   ("blocks la chuoi", lambda d: d["meta"].update(blocks="A")),
                   ("gioi_thieu None", lambda d: d["meta"].update(gioi_thieu=None))]:
    _d = copy.deepcopy(DATA)
    _sua(_d)
    try:
        _l = ch.validate(_d, DOC)
        check("pha gioi_thieu %s: co loi, khong nem (%s)" % (_ten, _l[:1]), bool(_l)
              and not any("cau truc YAML sai o meta.gioi_thieu" in x for x in _l))
    except Exception as e:  # noqa: BLE001
        check("pha gioi_thieu %s: nem %s: %s" % (_ten, type(e).__name__, e), False)
_bat("meta mat Director", lambda d: d["meta"]["levels"].pop(), "meta.levels thieu Director")
_bat("factory co dau phay", lambda d: d["meta"]["factories"][0].update(id="TMS,X"), "meta.factories: id co dau phay")
# number
_bat("number min >= max", lambda d: _q(d, "A1-PHUT-NGAY").update(min=500), "cau A1-PHUT-NGAY: number can min < max")
_bat("number max chuoi", lambda d: _q(d, "A1-PHUT-NGAY").update(max="480"), "number can min < max")
_bat("number max nan", lambda d: _q(d, "A1-PHUT-NGAY").update(max=float("nan")), "number can min < max")
_bat("number step 0", lambda d: _q(d, "A1-PHUT-NGAY").update(step=0), "cau A1-PHUT-NGAY: number can step > 0")
_bat("number thieu unit", lambda d: _q(d, "A1-PHUT-NGAY").pop("unit"), "cau A1-PHUT-NGAY / unit: phai la mapping")
_bat("number unit thieu en", lambda d: _q(d, "A1-PHUT-NGAY")["unit"].pop("en"), "A1-PHUT-NGAY / unit: thieu/rong 'en'")
# scale
_bat("scale min float", lambda d: _sc(d).update(min=1.5), "cau D9-X-SCALE-0: scale can min < max")
_bat("scale thieu min_label", lambda d: _sc(d).pop("min_label"), "D9-X-SCALE-0 / min_label")
# choice / multi
_bat("choice thieu options", lambda d: _q(d, "A3-THOI-GIAN-1-CAU").pop("options"),
     "cau A3-THOI-GIAN-1-CAU: thieu options")
_bat("value chuoi", lambda d: _q(d, "A3-THOI-GIAN-1-CAU")["options"][0].update(value="0.5"),
     "lua chon lt1: value phai la so hoac null")
_bat("value bool", lambda d: _q(d, "C11-DO-CHINH-XAC")["options"][0].update(value=True),
     "lua chon p80: value phai la so hoac null")
_bat("value inf", lambda d: _q(d, "C1-HOI-TIEP")["options"][0].update(value=float("inf")),
     "lua chon rat_can: value phai la so hoac null")
_bat("options trung id", lambda d: _q(d, "D3-LO-NGAI")["options"].append(dict(_q(d, "D3-LO-NGAI")["options"][0])),
     "lua chon trung id sai_so")
_bat("2 lua chon cung nhan", lambda d: _q(d, "D3-LO-NGAI")["options"].append(
    dict(_q(d, "D3-LO-NGAI")["options"][0], id="sai_so2")), "lua chon sai_so va sai_so2 cung nhan vi")
_bat("id lua chon trung khac hoa", lambda d: _q(d, "D3-LO-NGAI")["options"].append(
    dict(_q(d, "D3-LO-NGAI")["options"][0], id="SAI_SO", vi="khác", en="other", ko="기타")),
     "lua chon id trung khac hoa thuong")
_bat("id lua chon co dau", lambda d: _q(d, "D3-LO-NGAI")["options"][0].update(id="sai_số"), "lua chon id phai la")
_bat("id lua chon la so", lambda d: _q(d, "D3-LO-NGAI")["options"][0].update(id=5), "id phai la chuoi (5)")
# pick_list / rank / repeat_for
_bat("pick_list thieu items_for", lambda d: _q(d, "B1-CAU-CAN").pop("items_for"), "cau B1-CAU-CAN: items_for la None")
_bat("items_for tren choice", lambda d: _q(d, "A5-LECH-SO").update(items_for="role"),
     "items_for chi dung cho pick_list")
_bat("rank max 0", lambda d: _q(d, "B2-TOP3").update(max=0), "cau B2-TOP3: rank can max la so nguyen > 0")
_bat("rank options_from la", lambda d: _q(d, "B2-TOP3").update(options_from="tat_ca"),
     "cau B2-TOP3: options_from la 'tat_ca'")
_bat("rank options_from tro cau choice", lambda d: _q(d, "B2-TOP3").update(options_from="A3-THOI-GIAN-1-CAU"),
     "cau B2-TOP3: options_from la 'A3-THOI-GIAN-1-CAU'")
_bat("rank options_from tro cau dung sau", lambda d: d["questions"].insert(0, d["questions"].pop(_IDS.index("B2-TOP3"))),
     "cau B2-TOP3: options_from la 'B1-CAU-CAN'")
_bat("rank fixed it lua chon hon max", lambda d: _rf(d).update(options=_rf(d)["options"][:2]),
     "cau C6-THOI-GIAN: rank co it lua chon hon max 3")
_bat("rank fixed note thieu ko", lambda d: _rf(d)["options"][0].update(note={"vi": "GĐ 1", "en": "P1", "ko_draft": True}),
     "lua chon hom_nay / note: thieu/rong 'ko'")
_bat("options_from tren choice", lambda d: _q(d, "A5-LECH-SO").update(options_from="fixed"),
     "options_from chi dung cho rank")
_bat("repeat_for tro cau khong co", lambda d: _q(d, "B6-TRA-LOI").update(repeat_for="B9-XYZ"),
     "cau B6-TRA-LOI: repeat_for la 'B9-XYZ'")
_bat("repeat_for tro pick_list", lambda d: _q(d, "B6-TRA-LOI").update(repeat_for="B1-CAU-CAN"),
     "cau B6-TRA-LOI: repeat_for la 'B1-CAU-CAN'")
_bat("repeat_for la list", lambda d: _q(d, "B6-TRA-LOI").update(repeat_for=["B2-TOP3"]), "repeat_for la")
_bat("repeat_for tren rank", lambda d: _rf(d).update(repeat_for="B2-TOP3"),
     "cau C6-THOI-GIAN: repeat_for khong dung cho rank")
_bat("repeat_for thieu {item}", lambda d: _q(d, "B6-TRA-LOI").update(en="How?"),
     "cau B6-TRA-LOI: 'en' thieu {item}")
_bat("{item} khong co repeat_for", lambda d: _q(d, "A5-LECH-SO").update(vi="{item} lệch?"),
     "cau A5-LECH-SO: co {item} nhung khong co repeat_for")
_bat("required chuoi", lambda d: _q(d, "D4-GOP-Y").update(required="no"), "cau D4-GOP-Y: required phai la true/false")
_bat("hint thieu ko", lambda d: _q(d, "A1-PHUT-NGAY").update(hint={"vi": "x", "en": "x", "ko_draft": True}),
     "cau A1-PHUT-NGAY / hint: thieu/rong 'ko'")
# B50c v3: cap / exclusive / show_if / rank.min / meta.capabilities
_C9 = lambda d: _q(d, "C9-LOAI-CANH-BAO")  # noqa: E731
_bat("cap ma la '99'", lambda d: _q(d, "C1-HOI-TIEP").update(cap=["02", "99"]), "cau C1-HOI-TIEP: cap la '99'")
_bat("cap go '6' thieu 0", lambda d: _q(d, "D5-NGUYEN-NHAN").update(cap=["6"]), "cau D5-NGUYEN-NHAN: cap la '6'")
_bat("cap la so 6", lambda d: _q(d, "D5-NGUYEN-NHAN").update(cap=[6]), "cau D5-NGUYEN-NHAN: cap la 6")
_bat("cap trung", lambda d: _q(d, "C1-HOI-TIEP").update(cap=["02", "02"]), "cau C1-HOI-TIEP: cap trung ma")
_bat("cap la chuoi", lambda d: _q(d, "C1-HOI-TIEP").update(cap="02"), "cau C1-HOI-TIEP: cap phai la danh sach")
_bat("capabilities thieu 13", lambda d: d["meta"]["capabilities"].pop("13"),
     "meta.capabilities: can mapping dung 13 ma")
_bat("capabilities ma so 1", lambda d: d["meta"]["capabilities"].update({1: "x"}), "meta.capabilities: can mapping")
_bat("capabilities ten rong", lambda d: d["meta"]["capabilities"].update({"05": " "}), "meta.capabilities.05: ten rong")
_bat("exclusive chuoi", lambda d: _q(d, "D3-LO-NGAI")["options"][5].update(exclusive="yes"),
     "cau D3-LO-NGAI / lua chon khong_lo: exclusive phai la true/false")
_bat("exclusive tren choice", lambda d: _q(d, "C4-NGUON")["options"][3].update(exclusive=True),
     "cau C4-NGUON / lua chon khong_can: exclusive chi dung cho multi")
_bat("exclusive tren rank fixed", lambda d: _rf(d)["options"][0].update(exclusive=True),
     "cau C6-THOI-GIAN / lua chon hom_nay: exclusive chi dung cho multi")
_bat("show_if tro cau dung sau", lambda d: _q(d, "C5-HINH-THUC-NGUON").update(
    show_if={"question": "C8-CANH-BAO", "in": ["can"]}), "cau C5-HINH-THUC-NGUON: show_if.question la 'C8-CANH-BAO'")
_bat("show_if tro chinh no", lambda d: _C9(d)["show_if"].update(question="C9-LOAI-CANH-BAO"),
     "show_if.question la 'C9-LOAI-CANH-BAO'")
_bat("show_if tro cau number", lambda d: _C9(d)["show_if"].update(question="A1-PHUT-NGAY"),
     "show_if.question la 'A1-PHUT-NGAY'")
_bat("show_if tro cau repeat_for", lambda d: _C9(d)["show_if"].update({"question": "B6-TRA-LOI", "in": ["chi_so"]}),
     "show_if.question la 'B6-TRA-LOI'")
_bat("show_if tro cau khong co", lambda d: _C9(d)["show_if"].update(question="C8-CANH-BA0"),
     "show_if.question la 'C8-CANH-BA0'")
_bat("show_if.in lua chon la", lambda d: _C9(d)["show_if"].update({"in": ["rat_can", "rat-can"]}),
     "cau C9-LOAI-CANH-BAO: show_if.in co 'rat-can' khong phai lua chon cua C8-CANH-BAO")
_bat("show_if.in rong", lambda d: _C9(d)["show_if"].update({"in": []}), "show_if.in phai la danh sach")
_bat("show_if.in trung", lambda d: _C9(d)["show_if"].update({"in": ["can", "can"]}), "show_if.in trung")
_bat("show_if thieu in", lambda d: _C9(d)["show_if"].pop("in"), "show_if can dung hai khoa question / in")
_bat("show_if khoa la", lambda d: _C9(d)["show_if"].update(neu="x"), "show_if can dung hai khoa question / in")
_bat("show_if tren rank", lambda d: _q(d, "B2-TOP3").update(show_if={"question": "A3-THOI-GIAN-1-CAU", "in": ["lt1"]}),
     "cau B2-TOP3: show_if khong dung cho rank")
_bat("show_if tren pick_list", lambda d: _q(d, "B1-CAU-CAN").update(
    show_if={"question": "A3-THOI-GIAN-1-CAU", "in": ["lt1"]}), "cau B1-CAU-CAN: show_if khong dung cho pick_list")
_bat("show_if + repeat_for", lambda d: _q(d, "B6-TRA-LOI").update(
    show_if={"question": "A5-LECH-SO", "in": ["n0"]}), "cau B6-TRA-LOI: show_if khong dung chung voi repeat_for")
_bat("show_if khac san pham", lambda d: _C9(d).update(product="mes"), "show_if.question C8-CANH-BAO khac san pham")
_bat("rank min 0", lambda d: _q(d, "B2-TOP3").update(min=0), "cau B2-TOP3: rank min phai la so nguyen 1..max (0)")
_bat("rank min > max", lambda d: _q(d, "B2-TOP3").update(min=4), "cau B2-TOP3: rank min phai la so nguyen 1..max (4)")
_bat("rank min bool", lambda d: _q(d, "B2-TOP3").update(min=True), "rank min phai la so nguyen 1..max (True)")
_bat("min tren multi", lambda d: _q(d, "D3-LO-NGAI").update(min=1), "cau D3-LO-NGAI: min chi dung cho number")
_d = copy.deepcopy(DATA)
del _d["meta"]["capabilities"]
check("meta.capabilities khong co -> khong loi (bao cao ghi ma tran)", ch.validate(_d, DOC) == [])
_d = copy.deepcopy(DATA)
del _q(_d, "C1-HOI-TIEP")["cap"]
check("cap khong co -> khong loi (coi nhu [])", ch.validate(_d, DOC) == []
      and {q["id"]: q for q in ch.danh_sach(_d, "Line Leader", "Staff", PRODUCT, "vi")}["C1-HOI-TIEP"]["cap"] == [])
_d = copy.deepcopy(DATA)
_C9(_d)["show_if"] = {"question": "C5-HINH-THUC-NGUON", "in": ["khong_can"]}
check("show_if tro cau multi dung truoc -> hop le", ch.validate(_d, DOC) == [])
# chuoi show_if D6 -> C9 -> C8 (bo D4 de giu 25 man hinh)
_d = copy.deepcopy(DATA)
_d["questions"] = [q for q in _d["questions"] if q["id"] != "D4-GOP-Y"]
_d["questions"].append(dict(copy.deepcopy(_C9(_d)), id="D6-CHUOI", block="D",
                            show_if={"question": "C9-LOAI-CANH-BAO", "in": ["loi_tang"]}))
check("show_if chuoi (D6 theo C9 theo C8), 25 cau -> hop le (%s)" % ch.validate(_d, DOC)[:2],
      ch.validate(_d, DOC) == [])
_d = copy.deepcopy(DATA)
_q(_d, "B2-TOP3").pop("min")
check("rank khong min -> hop le, danh_sach min None", ch.validate(_d, DOC) == []
      and {q["id"]: q for q in ch.danh_sach(_d, "Line Leader", "Staff", PRODUCT, "vi")}["B2-TOP3"]["min"] is None)
# id cau
_bat("id cau sai mau", lambda d: _q(d, "A4-MAN-HINH").update(id="a4-man-hinh"), "id phai dang <KHOI><so>-<CHU HOA>")
_bat("id cau kieu v1", lambda d: _q(d, "A4-MAN-HINH").update(id="K1-MAN-HINH"), "chu dau id khac block")
_bat("id cau co xuong dong", lambda d: _q(d, "A4-MAN-HINH").update(id="A4-MAN-HINH\n"), "id phai dang")
_bat("id cau la so", lambda d: _q(d, "A4-MAN-HINH").update(id=7), "id phai la chuoi (7)")
# role_items
_bat("mat SX-05", lambda d: _ri(d)["items"].remove(_it(d, "SX-05")), "role_items thieu SX-05")
_bat("ma khong co trong tai lieu", lambda d: _it(d, "SX-12").update(id="SX-13"),
     "role_items co SX-13 nhung tai lieu vai tro khong co")
_bat("muc id sai mau", lambda d: _it(d, "SX-12").update(id="sx-12"), "id phai dang XX-NN ('sx-12')")
_bat("muc trung", lambda d: _ri(d)["items"].append(dict(_it(d, "SX-01"))), "meta.role_items.items: id trung SX-01")
_bat("muc thieu ko", lambda d: _it(d, "KH-03").pop("ko"), "muc KH-03: thieu/rong 'ko'")
_bat("muc nhom khong co", lambda d: _ri(d)["items"].append({"id": "ZZ-01", "vi": "x", "en": "x", "ko": "x",
                                                            "ko_draft": True}),
     "muc ZZ-01: nhom ZZ khong co trong role_items.groups")
_bat("nhom tai lieu mat", lambda d: _ri(d)["groups"].pop("KO"), "meta.role_items.groups thieu nhom KO")
_bat("vai tro khong nhom", lambda d: _ri(d)["groups"].pop("IT"), "vai tro 'IT/MES Admin' khong co nhom cau nao")
_bat("nhom vai tro la", lambda d: _ri(d)["groups"]["SX"].append("Chef"), "meta.role_items.groups.SX: vai tro la 'Chef'")
_bat("nhom la chuoi", lambda d: _ri(d)["groups"].update(SX="Line Leader"), "meta.role_items.groups.SX phai la danh sach")
_bat("director_groups la", lambda d: _ri(d).update(director_groups=["XX"]),
     "meta.role_items.director_groups: nhom la 'XX'")
_bat("director_groups chuoi", lambda d: _ri(d).update(director_groups="GD"),
     "meta.role_items.director_groups phai la danh sach")
_bat("role_items la list", lambda d: d["meta"].update(role_items=[]), "meta.role_items phai la mapping")
_bat("role_items.items rong", lambda d: _ri(d).update(items=[]), "meta.role_items.items rong")
_bat("khong phai mapping", lambda d: d.clear(), "thieu meta")


def _them(d, k, typ, level="Staff"):
    for i in range(k):
        d["questions"].append({"id": "D9-X-%s-%d" % (typ.upper().replace("_", ""), i), "block": "D",
                               "product": PRODUCT, "type": typ, "roles": ["Line Leader"], "levels": [level],
                               "vi": "x", "en": "x", "ko": "x", "ko_draft": True, "min": 1, "max": 5,
                               "min_label": {"vi": "a", "en": "a", "ko": "a", "ko_draft": True},
                               "max_label": {"vi": "b", "en": "b", "ko": "b", "ko_draft": True}})


# 25 man hinh da la tran -> them 1 scale la vuot so cau (402 s chua vuot giay)
_bat("26 cau", lambda d: _them(d, 1, "scale"), "chat_ai / Line Leader / Staff: 26 cau > 25")
_d = copy.deepcopy(DATA)
_d["questions"] = [q for q in _d["questions"] if q["id"] != "D4-GOP-Y"]
_them(_d, 1, "scale")
check("25 cau dung bien (bo D4, them 1 scale): khong loi (%s)" % ch.validate(_d, DOC)[:2], ch.validate(_d, DOC) == [])


def _giay(d, s):
    d["meta"]["answer_types"]["text"]["seconds"] = s


# 394 s voi text 40 s (B5, D4): text 143 s -> 394 + 2 x 103 = 600 (bien), 144 -> 602
_d = copy.deepcopy(DATA)
_giay(_d, 143)
check("600 s dung bien: khong loi (%s)" % ch.validate(_d, DOC)[:2], ch.validate(_d, DOC) == [])
_bat("602 s", lambda d: _giay(d, 144), "chat_ai / Line Leader / Staff: 602 s > 600 s")
_bat("B2 max 4 -> repeat_for B6 tinh 4 lan -> 26 cau", lambda d: _q(d, "B2-TOP3").update(max=4),
     "chat_ai / Line Leader / Staff: 26 cau > 25")
# C9 show_if van tinh: them 1 cau show_if theo C8 -> 26 (khong duoc coi cau an la 0 man hinh)
_bat("them cau show_if -> 26 cau (tinh xau nhat)", lambda d: d["questions"].append(dict(
    copy.deepcopy(_q(d, "C9-LOAI-CANH-BAO")), id="C12-THEM")), "chat_ai / Line Leader / Staff: 26 cau > 25")
_bat("to hop 0 cau", lambda d: [q.update(roles=["Line Leader"]) for q in d["questions"]],
     "chat_ai / IT/MES Admin / Staff: khong co cau nao")
_bat("nguon rank khong hien", lambda d: _q(d, "B1-CAU-CAN").update(levels=["Staff"]),
     "chat_ai / Line Leader / Director: B2-TOP3 options_from tro toi B1-CAU-CAN khong hien")
_bat("nguon repeat khong hien", lambda d: _q(d, "B2-TOP3").update(roles=["Line Leader"]),
     "chat_ai / Plant Manager / Staff: B6-TRA-LOI repeat_for tro toi B2-TOP3 khong hien")
_bat("nguon show_if khong hien", lambda d: _q(d, "C8-CANH-BAO").update(levels=["Staff"]),
     "chat_ai / Line Leader / Director: C9-LOAI-CANH-BAO show_if tro toi C8-CANH-BAO khong hien")

# ============================================================================ 4. thu pha (sua tay YAML hay gap)
check("anchor bi bat", any("anchor &a" in x for x in ch.check_raw("a: &a [1]\nb: 2\n")))
check("alias bi bat", any("alias *a" in x for x in ch.check_raw("a: &a [1]\nb: *a\n")))
check("BOM: nap duoc", isinstance(yaml.safe_load("﻿" + RAW), dict) and ch.check_raw("﻿" + RAW) == [])
_tab = RAW.replace('    block: "A"\n', '\tblock: "A"\n', 1)
check("tab: check_raw bao YAML hong", any("YAML hong" in x for x in ch.check_raw(_tab)))
check("file rong -> loi, khong nem", ch.validate(yaml.safe_load(""), DOC) == ["file khong phai mapping YAML"])
check("file la list -> loi", ch.validate([], DOC) == ["file khong phai mapping YAML"])
_bat("questions None", lambda d: d.update(questions=None), "questions rong")
_bat("level viet thuong", lambda d: _q(d, "A1-PHUT-NGAY")["levels"].__setitem__(0, "staff"),
     "cau A1-PHUT-NGAY: level la 'staff'")
_bat("job_title theo nhan vi", lambda d: _q(d, "A1-PHUT-NGAY")["roles"].append("Thủ kho"), "vai tro la 'Thủ kho'")
_bat("levels rong", lambda d: _q(d, "A1-PHUT-NGAY").update(levels=[]), "cau A1-PHUT-NGAY: thieu levels")
_bat("roles la chuoi", lambda d: _q(d, "A1-PHUT-NGAY").update(roles="*"), "cau A1-PHUT-NGAY: thieu roles")
_bat("type la list", lambda d: _q(d, "D4-GOP-Y").update(type=["text"]), "type la")
_bat("vi dang NFD", lambda d: _q(d, "A1-PHUT-NGAY").update(vi=unicodedata.normalize("NFD", _q(d, "A1-PHUT-NGAY")["vi"])),
     "cau A1-PHUT-NGAY: 'vi' khong o dang NFC")
_bat("en ngoac kep le", lambda d: _q(d, "D4-GOP-Y").update(en='Any "other comments'), "cau D4-GOP-Y: 'en' co dau \" le")
_bat("meta.langs la so", lambda d: d["meta"].update(langs=3), "meta.langs phai la")
_bat("id meta la list", lambda d: d["meta"]["job_titles"][0].update(id=["x"]), "id phai la chuoi")
_d = copy.deepcopy(DATA)
_q(_d, "D4-GOP-Y")["en"] = 'Say "hi" to Sun'
check("ngoac kep chan giua cau: khong loi", ch.validate(_d, DOC) == [])
for _ten, _sua in [("vi co “Sun” giua cau", lambda d: _q(d, "D4-GOP-Y").update(vi="Bạn muốn “Sun” làm gì thêm?")),
                   ("lua chon co ngoac cong", lambda d: _q(d, "D3-LO-NGAI")["options"][0].update(vi="AI trả “sai số”"))]:
    _d = copy.deepcopy(DATA)
    _sua(_d)
    check("ngoac cong khong loi oan: %s (%s)" % (_ten, ch.validate(_d, DOC)[:1]), ch.validate(_d, DOC) == [])
_goc = ch._check_labels
try:
    def _no(*a, **k):
        raise RuntimeError("gia lap")
    ch._check_labels = _no
    _l = ch.validate(copy.deepcopy(DATA), DOC)
    check("luoi an toan: loi bat ngo -> 'cau truc YAML sai o meta' (%s)" % _l[:1],
          any(x.startswith("cau truc YAML sai o meta: RuntimeError: gia lap") for x in _l))
finally:
    ch._check_labels = _goc
# go sai kieu o cho chua luong truoc: khong nem
for _ten, _sua in [("role_items.items la chuoi", lambda d: _ri(d).update(items="SX-01")),
                   ("muc la chuoi", lambda d: _ri(d)["items"].append("SX-99")),
                   ("options la dict", lambda d: _q(d, "A3-THOI-GIAN-1-CAU").update(options={"a": 1})),
                   ("lua chon la chuoi", lambda d: _q(d, "A3-THOI-GIAN-1-CAU")["options"].append("x")),
                   ("unit la list", lambda d: _q(d, "A1-PHUT-NGAY").update(unit=["phút"])),
                   ("note la chuoi", lambda d: _rf(d)["options"][0].update(note="GĐ 1")),
                   ("show_if la chuoi", lambda d: _q(d, "C9-LOAI-CANH-BAO").update(show_if="C8-CANH-BAO")),
                   ("show_if.in la chuoi", lambda d: _q(d, "C9-LOAI-CANH-BAO")["show_if"].update({"in": "rat_can"})),
                   ("show_if.in co dict", lambda d: _q(d, "C9-LOAI-CANH-BAO")["show_if"].update({"in": [{"a": 1}]})),
                   ("cap la dict", lambda d: _q(d, "C1-HOI-TIEP").update(cap={"02": 1})),
                   ("cap co list", lambda d: _q(d, "C1-HOI-TIEP").update(cap=[["02"]])),
                   ("capabilities la list", lambda d: d["meta"].update(capabilities=["01"])),
                   ("exclusive la list", lambda d: _q(d, "D3-LO-NGAI")["options"][5].update(exclusive=[1])),
                   ("rank min la chuoi", lambda d: _q(d, "B2-TOP3").update(min="3")),
                   ("answer_types la list", lambda d: d["meta"].update(answer_types=[1])),
                   ("products la dict", lambda d: d["meta"].update(products={"id": "chat_ai"})),
                   ("blocks id so", lambda d: d["meta"]["blocks"][0].update(id=1))]:
    _d = copy.deepcopy(DATA)
    _sua(_d)
    try:
        _l = ch.validate(_d, DOC)
        check("pha %s: co loi, khong nem (%s)" % (_ten, _l[:1]), bool(_l))
        ch.count_for("Line Leader", "Staff", PRODUCT, _d)
        ch.danh_sach(_d, "Line Leader", "Staff", PRODUCT, "vi")
    except Exception as e:  # noqa: BLE001
        check("pha %s: nem %s: %s" % (_ten, type(e).__name__, e), False)


def _sua_tay(ten, cu, moi, can=None):
    check("sua tay %s: chuoi goc co trong file" % ten, cu in RAW)
    t = RAW.replace(cu, moi, 1)
    loi = ch.check_raw(t)
    if not any("YAML hong" in x for x in loi):
        try:
            loi = loi + ch.validate(yaml.safe_load(t), DOC)
        except Exception as e:  # noqa: BLE001
            check("sua tay %s: validate nem %s" % (ten, type(e).__name__), False)
            return
    check("sua tay %s: bi bat%s (loi: %s)" % (ten, " '%s'" % can if can else "", [x[:80] for x in loi[:2]]),
          bool(loi) and (can is None or any(can in x for x in loi)))


_A4_EN = '    en: "For that same question (e.g. “yesterday\'s output of line X”), **how many screens / files** do you open to get the number?"'
_sua_tay("mat ngoac kep cuoi vi", 'mới có con số?"', "mới có con số?",
         "YAML hong")
_sua_tay("en thut thieu 1", _A4_EN, _A4_EN[1:], "YAML hong")
_sua_tay("en thut thua 1", _A4_EN, " " + _A4_EN, "YAML hong")
_sua_tay("roles [*] khong ngoac kep", 'roles: ["*"]', "roles: [*]", "YAML hong")
_sua_tay("en: No khong ngoac (thanh false)", _A4_EN, "    en: No", "cau A4-MAN-HINH: thieu/rong 'en'")
_sua_tay("xoa dau '-' truoc id (nhap 2 cau)", '  - id: "A4-MAN-HINH"', '    id: "A4-MAN-HINH"', "khoa trung 'id'")
_sua_tay("value: '10' (chuoi)", "        value: 10\n", '        value: "10"\n', "value phai la so hoac null")
_sua_tay("value: khong (thanh chuoi)", "        value: null\n", "        value: khong\n", "value phai la so hoac null")
_sua_tay("max: 480 go thanh 48O", "    max: 480\n", "    max: 48O\n", "number can min < max")
_sua_tay("active: yes (YAML 1.1 -> True, chap nhan) / active: 'no' chuoi",
         "      active: true\n", "      active: \"no\"\n", "active phai la true/false")
_sua_tay("khoa trung vi trong D4", '    vi: "Góp ý thêm (không bắt buộc)"\n',
         '    vi: "Góp ý thêm (không bắt buộc)"\n    vi: "Ghi de"\n', "khoa trung 'vi'")
_sua_tay("mat ngoac kep dau id", '  - id: "A4-MAN-HINH"', '  - id: A4-MAN-HINH"', "A4-MAN-HINH")
_sua_tay("muc SX-05 bi xoa", '      - id: "SX-05"\n', '      - id: "SX-5"\n', "SX-5")

# ban nhap tieng Han: chi dem
_nhap = _tong = 0


def _dem_nhap(x):
    global _nhap, _tong
    if isinstance(x, dict):
        if "ko" in x:
            _tong += 1
            _nhap += x.get("ko_draft") is True
        for v in x.values():
            _dem_nhap(v)
    elif isinstance(x, list):
        for v in x:
            _dem_nhap(v)


_dem_nhap(DATA)
print("Tieng Han ban nhap (ko_draft: true): %d / %d cho co ko" % (_nhap, _tong))

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
