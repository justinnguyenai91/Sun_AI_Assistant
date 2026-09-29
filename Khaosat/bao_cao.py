# -*- coding: utf-8 -*-
"""Bao cao mot vong khao sat (B48) tu file /xuat.json -> Markdown doc duoc.

  doc_tu_file(path=None)            -> {"SX-01": {"cau", "canh": ["N1", "E3"], "trang_thai": "✅"|"🔶"|"❌"|"❓"|"?",
                                        "tinh_trang": o goc}, ...} tu bang trong docs/cau-hoi-theo-vai-tro.md
  tao_bao_cao(rows, data, doc, luc=None) -> chuoi Markdown (rows = "rows" cua /xuat.json)

Chay tren server (can docs/ nen KHONG chay trong container sun_khaosat):
  python -m Khaosat.bao_cao --json <file xuat.json> [--ra Khaosat/ket-qua]
Ten file = round_name neu khop [a-z0-9-]+, khong thi vong-<round_id>. Khaosat/ket-qua/ bi .gitignore: file co
trich dan chu tu do cua nguoi tra loi (da che) -> khong commit.

Luat (ghi ca vao dau file bao cao):
  - xep hang cau nghiep vu (need3): so phieu rat_can giam dan -> co_thi_tot giam dan -> so lan vao top3 giam dan.
  - bo giua chung = da vao nhung chua tra loi cau bat buoc nao cua khoi 4 (khoi hien cuoi cung, thu tu 2 -> 1 -> 4).
    Khong dem theo "thieu cau bat buoc theo YAML hien tai": YAML doi giua vong (B49b them cau GD cho IT/MES Admin)
    thi nguoi lam xong theo bo cu se bi tinh sai la bo do.
  - o factory "TMS,DJVN" dem vao ca hai cot nha may.
  - khong bao gio ghi ten nguoi tra loi: trich dan chi ghi vai tro + cap; HO TEN DAY DU (ca khi tu go vao o chu)
    -> [ten]. Go rieng ten goi thi khong che (gioi han chap nhan, xem CheTen).
"""
import argparse
import json
import os
import re
import sys
import unicodedata
from collections import Counter, OrderedDict, defaultdict
from datetime import datetime, timedelta, timezone

from Khaosat import cau_hoi as ch
from Khaosat import db

GIO_VN = timezone(timedelta(hours=7))
TEN_FILE_RX = re.compile(r"[a-z0-9-]+")
NGUONG_O = 3
DAU_TEN = "[ten]"

# ❌ nang nhat: mot o "✅ TMS · 🔶 DJVN" la chua dung duoc o mot nha may -> tinh 🔶
_MUC_TRANG_THAI = ("❌", "❓", "🔶", "✅")
# "N1–N3" trong GD-06 la khoang -> N1, N2, N3
_CANH_RX = re.compile(r"(?<![A-Za-z0-9_])([NE])(\d{1,2})(?:\s*[–-]\s*[NE]?(\d{1,2}))?(?![A-Za-z0-9_])")


# ============================================================================ tai lieu vai tro

def doc_tu_file(path=None):
    """Cung regex dong voi cau_hoi.codes_from_doc() -> hai ben luon cung tap ma."""
    with open(path or ch.DOC_PATH, encoding="utf-8") as f:
        text = f.read()
    out = OrderedDict()
    for line in text.splitlines():
        m = ch._CODE_RX.match(line)
        if not m:
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        # Bang 4 hoac 5 cot; cot "Duong di" (bang 5 cot) khong chua ma canh, GD-06 lai de canh o cot thu 4
        # cua bang 4 cot -> lay moi o giua cau hoi va tinh trang
        canh = []
        for o in cells[2:-1]:
            for loai, a, b in _CANH_RX.findall(o):
                for k in range(int(a), int(b or a) + 1):
                    c = "%s%d" % (loai, k)
                    if c not in canh:
                        canh.append(c)
        tt = cells[-1]
        muc = next((s for s in _MUC_TRANG_THAI if s in tt), "?")
        out[m.group(1)] = {"cau": cells[1].replace("**", ""), "canh": canh, "trang_thai": muc, "tinh_trang": tt}
    return out


# ============================================================================ che ten

def _gap(c):
    """Mot ky tu -> dung MOT ky tu da bo dau + chu thuong, de vi tri tren chuoi gap trung vi tri chuoi goc."""
    if c in "đĐ":
        return "d"
    b = "".join(x for x in unicodedata.normalize("NFD", c) if unicodedata.category(x) != "Mn")
    if len(b) != 1:
        # Hangul NFD tach thanh 2-3 jamo -> giu nguyen (ten Han so khop nguyen ky tu)
        b = c
    lo = b.lower()
    return lo if len(lo) == 1 else b


def _gap_chuoi(s):
    return "".join(_gap(c) for c in s)


# ',' de ten dang ky kieu "Nguyễn, Văn Hùng" van tach dung tu
_TACH_TEN_RX = re.compile(r"[\s\-._,]+")
# Giua cac tu cua ho ten: cach, gach, cham, gach duoi ("Nguyen-Van-Hung", "nguyen_van_hung")
_NOI = r"[\s\-._]+"
# Ho ten ghep khong dau >= 8 ky tu: MOT mau, dau tach tuy chon giua MOI cap tu -> bat ca dang tron cach/lien
# ("Kim Chulsoo" voi ten "Kim Chul-soo", "Nguyễn VănHùng"). Am tiet Viet dai nhat 7 ky tu ("nghieng") -> ten ngan
# hon ("Chu Yến" = "chuyen") viet lien se trung tu thuong ("chuyền", "chuyển", "chương"...) -> bat buoc co dau tach
_LIEN_TOI_THIEU = 8
_NOI_TUY = r"[\s\-._]*"
# Ten Han (B48b): ho 이 trung tro tu chu ngu '이' -> cho khoang trang giua moi ky tu thi "이지연" che nham
# "생산이 지연되었습니다". Ten co chu Han, >= 2 tu -> hai nhanh:
#   A viet lien, KHONG bien ("팀장이지원", "이지원입니다" van che);
#   B co dau tach (cach moi loai / - . _) CHI o dung cho ten dang ky co dau tach, va phai co bien chu cai phia truoc
#     -> "시스템이 지원" (ten "이 지원") khong khop vi truoc '이' la chu '템'.
# Phan La-tinh cua ten tron ("Park 지원", "이 Jiwon") luon co bien chu cai o dau / cuoi ("carpark 지원" khong che).
# Bien chi xet CHU CAI (khong \w): "NguyenVanHung88", "nguyen_van_hung" van che; so / '_' dinh ten khong chan
_TRUOC = r"(?<![^\W\d_])"
_SAU = r"(?![^\W\d_])"
# db.che chi bat email phan truoc @ ASCII -> "hùng.nguyễn@x.vn" con lot "hùng.nguyễ"; bat ca chu co dau. Ten mien
# phai bat dau bang chu o moi nhan va duoi >= 2 chu cai: "5pcs@1.200đ", "QA@2025.10", "a@b.c", "lỗi@chuyền.A2"
# khong phai email. (?<!...) truoc phan ten: chi thu tu dau cum -> khong O(n^2) tren "aaaa...@b"
_EMAIL_UNI_RX = re.compile(r"(?<![\w.%+\-])[\w.%+\-]+@[^\W\d_][\w-]*(?:\.[^\W\d_][\w-]*)*\.[^\W\d_]{2,}(?![\w-])")


class CheTen:
    """Thay HO TEN DAY DU cua moi nguoi tra loi trong chu tu do bang [ten] (B48/B48b, chu SP chot don gian).
    So khop tren chuoi da bo dau + chu thuong; ten dang ky tach tu theo cach / '-' / '.' / '_'.
    - Ten dang ky >= 2 tu (La-tinh): che moi dang hoa/thuong, co/khong dau. Chuoi ghep khong dau >= 8 ky tu: giua
      MOI cap tu la cach, '-', '.', '_' hoac viet lien ("nguyenvanhung", "Nguyễn VănHùng", "Kim Chulsoo").
      Ngan hon 8: bat buoc co dau tach (viet lien trung am tiet Viet: "Chu Yến" -> "chuyen" = "chuyền").
      Bien chi xet chu cai -> "NguyenVanHung88" van che.
    - Ten co chu Han: khop viet lien, khong dat bien ("팀장김철수", "김철수입니다"); chi o DUNG cho ten dang ky co dau
      tach moi cho dau tach (cach moi loai, - . _), va khi do phai co bien chu cai phia truoc ("김 철수" <-> "김철수",
      "Kim 철수" <-> "kim철수"; ten "이 지원" khong che "시스템이 지원"). Phan La-tinh cua ten tron luon co bien.
    - Ten dang ky 1 tu (>= 2 ky tu): che dung tu do, chi khi chu dau trong van ban khong viet thuong (viet hoa, hoac
      chu Han).
    Gioi han chap nhan (lot, co y — che mot phan ten la nguon che nham "an toan", "hoan thanh", "chuyen"...):
      - go rieng ten goi ("Hùng", "철수"), ho + ten dem;
      - ten dem viet tat ("Nguyen V. Hung");
      - ho ten dao thu tu ("Hùng Nguyễn Văn");
      - ky tu vo hinh chen giua ten (U+200B...);
      - ten co dau nhay ("Nguyễn Văn Hùng's", "O'Brien" go "OBrien");
      - ho ten Han go khoang trang khac luc dang ky (dang ky "김철수", go "김 철수") — cho khoang trang giua moi ky tu
        se vat qua tro tu "이" va che nham cau thuong;
      - ho ten go ngan cach bang dau phay ("Nguyễn, Văn Hùng") — dau phay chi dung de tach ten DANG KY.
      Gap lo moi: GHI them vao danh sach nay, KHONG them nhanh regex (dieu phoi chot 29/09 theo reviewer B48) — moi
      nhanh them la mot nguon che nham moi, ma bao cao chi chu SP doc.
    Nguoc lai (che thua, chap nhan): chuoi trung DUNG ho ten day du da dang ky van bi che du la cau thuong
    ("이 지원 요청은" dau cau voi ten "이 지원", "Thanh Toán" viet hoa voi ten "Thanh Toán", "정해진 시간" voi ten
    "정 해진", "나 지원했어" voi ten "나 지원"); chu so / '_' dinh lien truoc ho Han cung khong chan nhanh co dau tach
    (bien chi xet chu cai) -> "라인3이 지원", "LOT_이 지원" voi ten "이 지원" bi che.
    Chap nhan vi bao cao chi chu SP doc va trich dan da ghi vai tro + cap thay cho ten."""

    def __init__(self, names):
        self._rx = []
        for name in sorted({n for n in names if isinstance(n, str)}, key=len, reverse=True):
            g = _gap_chuoi(unicodedata.normalize("NFC", name))
            toks = [t for t in _TACH_TEN_RX.split(g) if re.fullmatch(r"[^\W_]+", t)]
            if not toks or len("".join(toks)) < 2:
                continue
            ghep = "".join(toks)
            ascii_ = ghep.isascii()
            if len(toks) == 1:
                pat = re.escape(ghep)
            elif not ascii_:
                dau = _TRUOC if toks[0].isascii() else ""
                cuoi = _SAU if toks[-1].isascii() else ""
                lien = "".join(re.escape(t) for t in toks)
                tach = _NOI.join(re.escape(t) for t in toks)
                pat = "(?:%s%s%s)|(?:%s%s%s)" % (dau, lien, cuoi, _TRUOC, tach, cuoi)
            else:
                noi = _NOI_TUY if len(ghep) >= _LIEN_TOI_THIEU else _NOI
                pat = noi.join(re.escape(t) for t in toks)
            # ten Han dinh tro tu ("김철수입니다") -> bien chu cai lam lot; ten thuan Han / 1 tu Han khong dat bien
            if ascii_:
                pat = _TRUOC + pat + _SAU
            self._rx.append((re.compile(pat), len(toks) < 2))

    def __call__(self, text):
        if not text:
            return text
        text = unicodedata.normalize("NFC", text)
        text = db.che(_EMAIL_UNI_RX.sub("[email]", text))
        g = _gap_chuoi(text)
        spans = []
        for rx, can_hoa in self._rx:
            for m in rx.finditer(g):
                if can_hoa and text[m.start()].islower():
                    continue
                spans.append((m.start(), m.end()))
        if not spans:
            return text
        spans.sort()
        gop = [list(spans[0])]
        for a, b in spans[1:]:
            if a <= gop[-1][1]:
                gop[-1][1] = max(gop[-1][1], b)
            else:
                gop.append([a, b])
        for a, b in reversed(gop):
            text = text[:a] + DAU_TEN + text[b:]
        return text


def _o(s):
    """Mot o bang / mot dong Markdown: bo xuong dong, thoat '|' va '<' (khong de HTML nguoi dung go lot vao)."""
    s = "" if s is None else str(s)
    return (s.replace("\\", "\\\\").replace("|", "\\|").replace("<", "&lt;").replace("\r", " ").replace("\n", " ")
            .strip())


def _pt(k, n):
    # round() cua Python lam tron chan (12,5 -> 12); bao cao cho nguoi doc can lam tron nua len
    return "%d (%d%%)" % (k, int(100.0 * k / n + 0.5)) if n else str(k)


# ============================================================================ bao cao

class _Bo:
    """Gom YAML ve dang tra cuu nhanh."""

    def __init__(self, data):
        meta = data.get("meta") or {}
        self.qs = OrderedDict((q["id"], q) for q in data.get("questions") or [] if isinstance(q, dict) and q.get("id"))
        types = meta.get("answer_types") or {}
        self.need3_opts = OrderedDict((o["id"], o.get("vi") or o["id"])
                                      for o in (types.get("need3") or {}).get("options") or [])
        self.titles = OrderedDict((x["id"], x.get("vi") or x["id"]) for x in meta.get("job_titles") or [])
        self.levels = OrderedDict((x["id"], x.get("vi") or x["id"]) for x in meta.get("levels") or [])
        self.factories = [x["id"] for x in meta.get("factories") or []]
        self.need3 = [qid for qid, q in self.qs.items() if q.get("type") == "need3"]

    def opts(self, q):
        if q.get("type") == "need3":
            return self.need3_opts
        if q.get("type") == "pick3":
            return OrderedDict((x, x) for x in self.need3)
        return OrderedDict((o["id"], o.get("vi") or o["id"]) for o in q.get("options") or [])

    def ma(self, qid):
        q = self.qs.get(qid) or {}
        return q.get("source") or qid


def _chia(v):
    return [x for x in (v or "").split(db.LIST_SEP) if x]


def tao_bao_cao(rows, data, doc, luc=None):
    bo = _Bo(data)
    luc = luc or datetime.now(GIO_VN)
    che = CheTen([r.get("name") for r in rows])
    khong_khop = []

    # ---- nguoi + cau tra loi
    nguoi = OrderedDict()
    tra = defaultdict(dict)  # rid -> {(qid, item): value_text/value_num}
    vong = OrderedDict()
    for r in rows:
        rid = r.get("respondent_id")
        vong.setdefault(r.get("round_id"), r.get("round_name"))
        if rid not in nguoi:
            fs = [f for f in str(r.get("factory") or "").split(db.FACTORY_SEP) if f]
            nguoi[rid] = {"job_title": r.get("job_title"), "level": r.get("level"), "factories": fs}
        qid = r.get("question_id")
        if qid is None:
            continue
        v = r.get("value_text")
        if v is None and r.get("value_num") is not None:
            v = str(r.get("value_num"))
        tra[rid][(qid, r.get("item") or "")] = v

    # Nhan tu YAML khong qua che ten: "Thu" (ten dem) viet hoa se che mat "Thủ kho". Chi gia tri la (khong co
    # trong YAML, co the la chu nguoi dung) moi qua che.
    def vt(t):
        return bo.titles[t] if t in bo.titles else che(str(t))

    def cp(lv):
        return bo.levels[lv] if lv in bo.levels else che(str(lv))

    def nm(f):
        return f if f in bo.factories else che(str(f))

    def ai(rid):
        p = nguoi[rid]
        return "%s, %s" % (vt(p["job_title"]), cp(p["level"]))

    for rid, p in nguoi.items():
        la = [f for f in p["factories"] if f not in bo.factories]
        if la or not p["factories"]:
            khong_khop.append("nhà máy lạ %s — %s" % (_o(che(",".join(la) or "(rỗng)")), _o(ai(rid))))
        if p["job_title"] not in bo.titles:
            khong_khop.append("vai trò lạ %s" % _o(vt(p["job_title"])))
        if p["level"] not in bo.levels:
            khong_khop.append("cấp lạ %s — %s" % (_o(cp(p["level"])), _o(vt(p["job_title"]))))

    # ---- tach gia tri theo cau, loc cau / lua chon la
    # sach[qid][rid] = list gia tri (item '' ) ; cach_lay[item][rid] = list gia tri
    sach = defaultdict(dict)
    cach_lay = defaultdict(dict)
    for rid, ans in tra.items():
        for (qid, item), v in ans.items():
            q = bo.qs.get(qid)
            if q is None:
                khong_khop.append("câu không còn trong YAML: %s (%s)" % (_o(che(qid)), _o(ai(rid))))
                continue
            t = q.get("type")
            if t == "text":
                sach[qid][rid] = [v or ""]
                continue
            if t == "scale5":
                sach[qid][rid] = [v]
                continue
            vals = _chia(v) if (t == "pick3" or q.get("multi")) else [v]
            hop = bo.opts(q)
            la = [x for x in vals if x not in hop]
            if la:
                khong_khop.append("lựa chọn lạ ở %s: %s (%s)" % (_o(qid), _o(che(db.LIST_SEP.join(map(str, la)))),
                                                                 _o(ai(rid))))
            vals = [x for x in vals if x in hop]
            if q.get("repeat_for"):
                if item not in bo.need3:
                    khong_khop.append("%s hỏi lại cho câu lạ %s (%s)" % (_o(qid), _o(che(item)), _o(ai(rid))))
                    continue
                if vals:
                    cach_lay[item][rid] = vals
                continue
            if vals:
                sach[qid][rid] = vals

    top3 = {}
    for qid, q in bo.qs.items():
        if q.get("type") == "pick3":
            for rid, vs in (sach.get(qid) or {}).items():
                top3.setdefault(rid, []).extend(vs)

    # ---- dem chung
    co_cau = [rid for rid in nguoi if tra.get(rid)]
    k4 = [qid for qid, q in bo.qs.items() if q.get("block") == 4 and q.get("required", True) is not False]
    xong = [rid for rid in nguoi if any((qid, "") in tra.get(rid, {}) for qid in k4)]
    bo_do = [rid for rid in nguoi if rid not in xong]

    # o job_title x level x nha may
    o = Counter()
    ca_hai = Counter()
    for rid, p in nguoi.items():
        for f in p["factories"]:
            o[(p["job_title"], p["level"], f)] += 1
        if len([f for f in p["factories"] if f in bo.factories]) > 1:
            ca_hai[(p["job_title"], p["level"])] += 1
    cot_nm = list(bo.factories) + sorted({k[2] for k in o} - set(bo.factories))
    def thu_tu(k):
        return (list(bo.titles).index(k[0]) if k[0] in bo.titles else 99,
                list(bo.levels).index(k[1]) if k[1] in bo.levels else 99, str(k))

    to_hop = sorted({(p["job_title"], p["level"]) for p in nguoi.values()}, key=thu_tu)
    it = [(k, o[k]) for tv in to_hop for k in [tv + (f,) for f in cot_nm] if 0 < o.get(k, 0) < NGUONG_O]

    L = []
    ten_vong = ", ".join("%s (id %s)" % (_o(che(str(v))), k) for k, v in vong.items()) or "(không có dòng nào)"
    L.append("# Báo cáo khảo sát — %s" % ten_vong)
    L.append("")
    L.append("- Xuất lúc: %s (giờ VN, GMT+7)" % luc.astimezone(GIO_VN).strftime("%d/%m/%Y %H:%M"))
    if len(vong) > 1:
        L.append("- **Cảnh báo:** file gồm %d vòng — số dưới đây là gộp các vòng." % len(vong))
    L.append("- Số người đã vào: **%d**" % len(nguoi))
    L.append("- Số người có ít nhất 1 câu: **%d**" % len(co_cau))
    L.append("- Số người bỏ giữa chừng: **%d** (đã vào nhưng chưa trả lời câu bắt buộc nào của khối 4 — khối cuối;"
             " trong đó %d người chưa trả lời câu nào)" % (len(bo_do), len(nguoi) - len(co_cau)))
    L.append("- Luật xếp hạng câu nghiệp vụ: số phiếu **Rất cần** giảm dần → **Có thì tốt** giảm dần → "
             "**số lần vào top 3** giảm dần.")
    L.append("- Người chọn cả hai nhà máy (TMS,DJVN) được đếm vào cả hai cột nhà máy.")
    L.append("- Trích dẫn chỉ ghi vai trò và cấp; họ tên đầy đủ của người trả lời (kể cả tự gõ vào ô chữ) thay bằng %s"
             ", email / số điện thoại đã che. Giới hạn chấp nhận — KHÔNG che: tên gọi riêng / họ + tên đệm,"
             " tên đệm viết tắt (\"Nguyen V. Hung\"), họ tên đảo thứ tự, họ tên chen ký tự vô hình, tên có dấu nháy,"
             " họ tên Hàn gõ khoảng trắng khác lúc đăng ký (đăng ký viết liền, gõ có dấu cách),"
             " họ tên gõ ngăn cách bằng dấu phẩy. Ngược lại, chuỗi trùng đúng họ tên đầy đủ đã đăng ký vẫn bị che"
             " dù là câu thường."
             % DAU_TEN)
    if it:
        L.append("")
        L.append("> **Cảnh báo — ô dưới %d người** (dễ đoán ra ai trả lời, và quá ít để kết luận):" % NGUONG_O)
        for (t, lv, f), n in it:
            L.append("> - %s × %s × %s: %d người" % (_o(vt(t)), _o(cp(lv)), _o(nm(f)), n))
    if khong_khop:
        L.append("")
        L.append("> **Có %d chỗ không khớp YAML** — xem mục 7." % len(khong_khop))

    # ---- (b) bang nguoi
    L += ["", "## 1. Người trả lời theo vai trò × cấp × nhà máy", ""]
    L.append("| Vai trò | Cấp | " + " | ".join(_o(nm(f)) for f in cot_nm) + " | cả hai | Tổng người |")
    L.append("|---|---|" + "---:|" * (len(cot_nm) + 2))
    tong_nm = Counter()
    for t, lv in to_hop:
        so = sum(1 for p in nguoi.values() if (p["job_title"], p["level"]) == (t, lv))
        cells = []
        for f in cot_nm:
            n = o.get((t, lv, f), 0)
            tong_nm[f] += n
            cells.append(("%d ⚠" % n) if 0 < n < NGUONG_O else str(n))
        L.append("| %s | %s | %s | %d | %d |" % (_o(vt(t)), _o(cp(lv)), " | ".join(cells),
                                                ca_hai.get((t, lv), 0), so))
    L.append("| **Tổng** | | %s | %d | %d |" % (" | ".join(str(tong_nm[f]) for f in cot_nm),
                                                 sum(ca_hai.values()), len(nguoi)))
    L.append("")
    L.append("Dòng **cả hai**: %d người chọn cả TMS lẫn DJVN — đã nằm trong cả hai cột nhà máy, nên tổng các cột"
             " nhà máy lớn hơn tổng người. ⚠ = ô dưới %d người." % (sum(ca_hai.values()), NGUONG_O))

    # ---- (c) tung cau
    L += ["", "## 2. Từng câu", ""]
    L.append("### 2.1 Khối 2 — câu nghiệp vụ (Anh/chị có cần hỏi Sun câu này không?)")
    L.append("")
    nhan3 = list(bo.need3_opts.items())
    L.append("| Mã | Câu | n | " + " | ".join(_o(v) for _, v in nhan3) + " |")
    L.append("|---|---|---:|" + "---:|" * len(nhan3))
    chua = []
    for qid in bo.need3:
        d = sach.get(qid) or {}
        if not d:
            chua.append(bo.ma(qid))
            continue
        c = Counter(v for vs in d.values() for v in vs)
        L.append("| %s | %s | %d | %s |" % (_o(bo.ma(qid)), _o(bo.qs[qid].get("vi")), len(d),
                                           " | ".join(_pt(c.get(k, 0), len(d)) for k, _ in nhan3)))
    L.append("")
    L.append("Câu nghiệp vụ chưa ai trả lời: %d/%d%s" % (len(chua), len(bo.need3),
                                                      (" (" + ", ".join(chua) + ")") if chua else ""))
    so_muc = 1
    for qid, q in sorted(((k, v) for k, v in bo.qs.items() if v.get("type") != "need3"),
                         key=lambda kv: ch.THU_TU_KHOI.index(kv[1]["block"])
                         if kv[1].get("block") in ch.THU_TU_KHOI else 9):
        so_muc += 1
        L += ["", "### 2.%d %s — %s" % (so_muc, _o(qid), _o(q.get("vi"))), ""]
        t = q.get("type")
        if q.get("repeat_for"):
            d = cach_lay
            n_ng = len({rid for m in d.values() for rid in m})
            L.append("n = %d người, %d lượt (mỗi người hỏi lại cho từng câu trong top 3 của mình). "
                     "Chọn nhiều → %% tính trên số lượt." % (n_ng, sum(len(m) for m in d.values())))
            _bang_cach_lay(L, bo, q, d)
            continue
        d = sach.get(qid) or {}
        n = len(d)
        if t == "text":
            L.append("n = %d người ghi (trích dẫn ở mục 3)." % sum(1 for vs in d.values() if (vs[0] or "").strip()))
            continue
        L.append("n = %d người%s" % (n, " (chọn nhiều → tổng % có thể > 100)" if (q.get("multi") or t == "pick3")
                                      else ""))
        c = Counter(v for vs in d.values() for v in vs)
        L.append("")
        L.append("| Lựa chọn | Số người |")
        L.append("|---|---:|")
        if t == "pick3":
            for x, k in sorted(c.items(), key=lambda kv: (-kv[1], kv[0])):
                L.append("| %s — %s | %s |" % (_o(bo.ma(x)), _o((bo.qs.get(x) or {}).get("vi")), _pt(k, n)))
        elif t == "scale5":
            for k in range(1, 6):
                L.append("| %d | %s |" % (k, _pt(sum(1 for vs in d.values() if str(vs[0]).split(".")[0] == str(k)),
                                                n)))
        else:
            for x, nh in bo.opts(q).items():
                L.append("| %s | %s |" % (_o(nh), _pt(c.get(x, 0), n)))

    # ---- (d) trich dan
    L += ["", "## 3. Trích dẫn chữ tự do (đã che)", ""]
    co_tr = False
    for qid, q in bo.qs.items():
        if q.get("type") != "text":
            continue
        ds = [(rid, vs[0]) for rid, vs in (sach.get(qid) or {}).items() if (vs[0] or "").strip()]
        if not ds:
            continue
        co_tr = True
        L += ["### %s — %s" % (_o(qid), _o(q.get("vi"))), ""]
        for rid, v in ds:
            L.append("> %s" % _o(che(v)))
            L.append(">")
            L.append("> — *%s*" % _o(ai(rid)))
            L.append("")
    if not co_tr:
        L.append("(chưa có ai ghi)")

    # ---- (e) theo vai tro
    L += ["", "## 4. Theo từng vai trò — câu nghiệp vụ xếp hạng", ""]
    L.append("Xếp theo: Rất cần ↓ → Có thì tốt ↓ → số lần vào top 3 ↓. Trạng thái và cạnh lấy từ "
             "`docs/cau-hoi-theo-vai-tro.md`.")
    for t in list(bo.titles) + sorted({p["job_title"] for p in nguoi.values()} - set(bo.titles), key=str):
        ng = [rid for rid, p in nguoi.items() if p["job_title"] == t]
        if not ng:
            continue
        cap = Counter(nguoi[rid]["level"] for rid in ng)
        L += ["", "### %s — %d người (%s)%s" % (
            _o(vt(t)), len(ng),
            ", ".join("%s: %d" % (_o(cp(lv)), cap[lv]) for lv in sorted(cap, key=lambda x: thu_tu((t, x)))),
            " ⚠ dưới %d người" % NGUONG_O if len(ng) < NGUONG_O else ""), ""]
        bang = _xep_hang(bo, sach, top3, set(ng))
        if not bang:
            L.append("(chưa ai trong vai trò này trả lời câu nghiệp vụ)")
        else:
            _bang_xep(L, bo, doc, bang)
        cl = {item: {rid: v for rid, v in m.items() if rid in ng} for item, m in cach_lay.items()}
        cl = {k: v for k, v in cl.items() if v}
        if cl and "K1-CACH-LAY" in bo.qs:
            L += ["", "Cách lấy số hiện nay (K1-CACH-LAY, gom theo câu trong top 3):"]
            _bang_cach_lay(L, bo, bo.qs["K1-CACH-LAY"], cl)

    # ---- (f) rat can ma chua dung duoc
    L += ["", "## 5. Câu \"Rất cần\" mà dữ liệu chưa sẵn sàng (❌ / 🔶)", ""]
    bang = _xep_hang(bo, sach, top3, set(nguoi))
    ton = [x for x in bang if x["rat_can"] and (doc.get(bo.ma(x["qid"])) or {}).get("trang_thai") in ("❌", "🔶")]
    L.append("- Câu nghiệp vụ có ít nhất 1 phiếu Rất cần: **%d**" % sum(1 for x in bang if x["rat_can"]))
    L.append("- Trong đó đang ❌ hoặc 🔶: **%d câu**, **%d phiếu Rất cần** (❌: %d câu, 🔶: %d câu)" % (
        len(ton), sum(x["rat_can"] for x in ton),
        sum(1 for x in ton if doc[bo.ma(x["qid"])]["trang_thai"] == "❌"),
        sum(1 for x in ton if doc[bo.ma(x["qid"])]["trang_thai"] == "🔶")))
    if ton:
        L.append("")
        _bang_xep(L, bo, doc, ton)
    L += ["", "## 6. Cạnh N\\*/E\\* xếp theo số phiếu Rất cần", ""]
    canh = defaultdict(lambda: {"phieu": 0, "cau": []})
    for x in bang:
        for c in (doc.get(bo.ma(x["qid"])) or {}).get("canh", []):
            canh[c]["phieu"] += x["rat_can"]
            canh[c]["cau"].append(bo.ma(x["qid"]))
    canh = {k: v for k, v in canh.items() if v["phieu"]}
    if not canh:
        L.append("(chưa có phiếu Rất cần nào)")
    else:
        L.append("| Cạnh | Phiếu Rất cần | Câu cần cạnh này (có ≥1 phiếu Rất cần) |")
        L.append("|---|---:|---|")
        for c, v in sorted(canh.items(), key=lambda kv: (-kv[1]["phieu"], kv[0][0], int(kv[0][1:]))):
            cau = [m for m in v["cau"] if any(bo.ma(x["qid"]) == m and x["rat_can"] for x in bang)]
            L.append("| %s | %d | %s |" % (c, v["phieu"], ", ".join(cau)))

    # ---- khong khop
    L += ["", "## 7. Không khớp YAML / tài liệu", ""]
    for qid in bo.need3:
        if bo.ma(qid) not in doc:
            khong_khop.append("câu %s (mã %s) không có trong docs/cau-hoi-theo-vai-tro.md" % (qid, bo.ma(qid)))
    if not khong_khop:
        L.append("(không có)")
    else:
        for k, n in Counter(khong_khop).items():
            L.append("- %s%s" % (k, (" ×%d" % n) if n > 1 else ""))
    L.append("")
    return "\n".join(L)


def _xep_hang(bo, sach, top3, ng):
    out = []
    for qid in bo.need3:
        d = {rid: vs for rid, vs in (sach.get(qid) or {}).items() if rid in ng}
        c = Counter(v for vs in d.values() for v in vs)
        t3 = sum(1 for rid, vs in top3.items() if rid in ng and qid in vs)
        if not d and not t3:
            continue
        out.append({"qid": qid, "n": len(d), "rat_can": c.get("rat_can", 0), "co_thi_tot": c.get("co_thi_tot", 0),
                    "khong_can": c.get("khong_can", 0), "top3": t3})
    out.sort(key=lambda x: (-x["rat_can"], -x["co_thi_tot"], -x["top3"], x["qid"]))
    return out


def _bang_xep(L, bo, doc, bang):
    L.append("| # | Mã | Câu | n | Rất cần | Có thì tốt | Không cần | Top 3 | Trạng thái | Cạnh |")
    L.append("|---:|---|---|---:|---:|---:|---:|---:|---|---|")
    for i, x in enumerate(bang, 1):
        ma = bo.ma(x["qid"])
        dd = doc.get(ma) or {}
        L.append("| %d | %s | %s | %d | %d | %d | %d | %d | %s | %s |" % (
            i, _o(ma), _o(bo.qs[x["qid"]].get("vi")), x["n"], x["rat_can"], x["co_thi_tot"], x["khong_can"],
            x["top3"], _o(dd.get("tinh_trang") or "không có trong tài liệu"), ", ".join(dd.get("canh") or []) or "—"))


def _bang_cach_lay(L, bo, q, d):
    opts = bo.opts(q)
    L.append("")
    L.append("| Câu (trong top 3) | lượt | " + " | ".join(_o(v) for v in opts.values()) + " |")
    L.append("|---|---:|" + "---:|" * len(opts))
    tong = Counter()
    n_tong = 0
    for item in sorted(d, key=lambda k: bo.need3.index(k) if k in bo.need3 else 9999):
        m = d[item]
        c = Counter(v for vs in m.values() for v in vs)
        tong.update(c)
        n_tong += len(m)
        L.append("| %s | %d | %s |" % (_o(bo.ma(item)), len(m), " | ".join(_pt(c.get(k, 0), len(m)) for k in opts)))
    if len(d) > 1:
        L.append("| **Tổng** | %d | %s |" % (n_tong, " | ".join(_pt(tong.get(k, 0), n_tong) for k in opts)))


# ============================================================================ CLI

def ten_file(rows):
    ids = OrderedDict()
    for r in rows:
        ids.setdefault(r.get("round_id"), r.get("round_name"))
    if not ids:
        return "vong-rong.md"
    if len(ids) > 1:
        # B48c: ten co dinh "nhieu-vong.md" lam lan xuat sau ghi de lan truoc -> gan id vong; id la (tu /xuat.json
        # sua tay) thi khong dua vao ten file duoc, dung gio VN de van khong ghi de
        if all(isinstance(k, int) and not isinstance(k, bool) for k in ids):
            ten = "nhieu-vong-%s.md" % "-".join(str(k) for k in sorted(ids))
            # /xuat.json khong loc vong tra MOI vong: ~84 vong la ten vuot 255 byte (OSError 36) -> rut gon
            if len(ids) > 5 or len(ten.encode()) > 100:
                ten = "nhieu-vong-%d-den-%d-%dvong.md" % (min(ids), max(ids), len(ids))
            return ten
        return "nhieu-vong-%s.md" % datetime.now(GIO_VN).strftime("%Y%m%d-%H%M")
    rid, name = next(iter(ids.items()))
    if isinstance(name, str) and TEN_FILE_RX.fullmatch(name):
        return name + ".md"
    return "vong-%s.md" % (rid if isinstance(rid, int) and not isinstance(rid, bool) else "khong-ro")


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m Khaosat.bao_cao", description="Bao cao vong khao sat tu /xuat.json")
    p.add_argument("--json", required=True, help="file /xuat.json")
    p.add_argument("--ra", default=os.path.join(ch.HERE, "ket-qua"), help="thu muc ghi .md")
    a = p.parse_args(argv)
    with open(a.json, encoding="utf-8") as f:
        body = json.load(f)
    rows = body.get("rows") if isinstance(body, dict) else body
    if not isinstance(rows, list):
        print("LOI: file khong co danh sach rows", file=sys.stderr)
        return 2
    md = tao_bao_cao(rows, ch.load(), doc_tu_file())
    os.makedirs(a.ra, exist_ok=True)
    ra = os.path.join(a.ra, ten_file(rows))
    with open(ra, "w", encoding="utf-8") as f:
        f.write(md)
    # Khong in ten nguoi / noi dung: chi duong dan va so dong
    print("da ghi %s (%d dong xuat)" % (ra, len(rows)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
