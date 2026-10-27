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
  - B50b: dong dau "Da nop: n / Chua nop: m" theo cot submitted_at (file xuat cu khong co cot -> "khong ro").
    Muc 2 "Moc & chi so" tinh tren MOI bai co cau tra loi (ca bai chua nop), ghi ro so bai va so da nop.
  - v3 (B50c, §12.3 docs/khao-sat-v2.md): muc 2 "Moc & chi so" — M0 (trung vi / trung binh A1, A3, A4, A5), cau
    nghiep vu B1 -> B2 (diem xep hang 3/2/1), "Theo capability (ROADMAP 7.10)" (cau co `cap`: diem trung binh thang
    4 muc 0-3 + % Rat can + Can, % nguoi chon tung lua chon cua cau multi, xep hang capability theo diem), "Expected
    Answer" (vai tro x cau nghiep vu trong top 3 -> % chon tung dang tra loi o B6), chi tieu C11 (C12 neu YAML con)
    dat >= 80% nguoi, niem tin D2 / D5 / D3. Lua chon nhom tinh bang option.value trong YAML. Thang 4 muc = cau
    choice co value dung {0, 1, 2, 3} (Rat can 3 ... Khong can 0; C4-NGUON Luon luon 3 ... Khong can 0).
  - xep hang cau nghiep vu: diem top 3 giam dan -> so nguoi chon o B1 giam dan.
  - bo giua chung = da vao nhung chua tra loi cau bat buoc nao cua khoi cuoi (meta.blocks, v2: D).
    Khong dem theo "thieu cau bat buoc theo YAML hien tai": YAML doi giua vong thi nguoi lam xong theo bo cu se bi
    tinh sai la bo do.
  - cau tra loi vong 1 (v1: K2-..., need3...) va cau v2 da bo (A2, A6, B3, B4, C1-UU-TIEN..C6, D1, D2-DE-TIN) khong
    con trong YAML -> muc "Khong khop", khong loi, khong dem.
  - o factory "TMS,DJVN" dem vao ca hai cot nha may.
  - khong bao gio ghi ten nguoi tra loi: trich dan chi ghi vai tro + cap; HO TEN DAY DU (ca khi tu go vao o chu)
    -> [ten]. Go rieng ten goi thi khong che (gioi han chap nhan, xem CheTen).
"""
import argparse
import hashlib
import json
import math
import os
import re
import statistics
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


# ============================================================================ bao cao (v3)

# Chi tieu moc: muc dap ung yeu cau cua >= 80% nguoi tra loi (§6.4, giu o v3 cho C11 / C12)
NGUONG_DAT = 0.8
# Hang 1 = 3 diem, 2 = 2, 3 = 1 (§6.2); hang ngoai 3 (YAML doi max) khong cong diem
DIEM_HANG = (3, 2, 1)
# Thang 4 muc (§12.1): value 3/2/1/0; "muc cao" = value >= 2 (Rat can + Can; C4-NGUON: Luon luon + Thuong xuyen)
THANG4 = (0, 1, 2, 3)
MUC_CAO = 2

# Chi so gan voi Y NGHIA tung cau (phut, %, ...) nen tinh theo id; YAML doi id -> muc do ghi ro "khong co cau" thay vi
# tinh sai tren cau khac. Capability thi KHONG theo id: theo `cap` trong YAML (chu SP them cau la tu vao nhom).
Q_M0 = ("A1-PHUT-NGAY", "A3-THOI-GIAN-1-CAU", "A4-MAN-HINH", "A5-LECH-SO")
TEN_M0 = {"A1-PHUT-NGAY": "A1 phút/ngày", "A3-THOI-GIAN-1-CAU": "A3 phút/câu", "A4-MAN-HINH": "A4 màn hình",
          "A5-LECH-SO": "A5 lần lệch/tháng"}
Q_A1, Q_A3 = "A1-PHUT-NGAY", "A3-THOI-GIAN-1-CAU"
Q_B1, Q_TOP, Q_TRA_LOI = "B1-CAU-CAN", "B2-TOP3", "B6-TRA-LOI"
# C12 da cat khoi bo v3 (§12.1) — van tinh neu YAML co lai cau nay
Q_DUNG, Q_TOC_DO = "C11-DO-CHINH-XAC", "C12-TOC-DO"
Q_YEU_TO, Q_NGUYEN_NHAN, Q_LO_NGAI = "D2-YEU-TO-TIN", "D5-NGUYEN-NHAN", "D3-LO-NGAI"


def _so(x):
    """So cho nguoi doc: nguyen thi khong le, con lai 1 chu so le, dau phay thap phan (tieng Viet)."""
    if x is None:
        return "—"
    if abs(x - round(x)) < 0.05:
        return "%d" % round(x)
    return ("%.1f" % x).replace(".", ",")


def _tv_tb(vals):
    """'trung vi / trung binh (n)' hoac '—' khi khong ai tra loi."""
    if not vals:
        return "—"
    return "%s / %s (n=%d)" % (_so(statistics.median(vals)), _so(statistics.fmean(vals)), len(vals))


def _so_vao(v):
    # value_num tu /xuat.json: so, chuoi so (file sua tay), None; bool / nan / inf -> coi nhu khong co
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError, OverflowError):
        return None
    return f if math.isfinite(f) else None


class _Bo:
    """Gom YAML v2 ve dang tra cuu nhanh."""

    def __init__(self, data):
        meta = data.get("meta") or {}
        self.qs = OrderedDict((q["id"], q) for q in data.get("questions") or [] if isinstance(q, dict) and q.get("id"))
        self.titles = OrderedDict((x["id"], x.get("vi") or x["id"]) for x in meta.get("job_titles") or [])
        self.levels = OrderedDict((x["id"], x.get("vi") or x["id"]) for x in meta.get("levels") or [])
        self.factories = [x["id"] for x in meta.get("factories") or []]
        self.blocks = [b["id"] for b in meta.get("blocks") or [] if isinstance(b, dict)]
        ri = meta.get("role_items") or {}
        self.items = OrderedDict((x["id"], x.get("vi") or x["id"]) for x in ri.get("items") or []
                                 if isinstance(x, dict) and x.get("id"))
        caps = meta.get("capabilities") if isinstance(meta.get("capabilities"), dict) else {}
        self.caps = OrderedDict((c, caps.get(c) or "") for c in ch.CAPS)
        self.data = data

    def thang4(self, q):
        """Cau choice co value dung {0, 1, 2, 3} -> tinh diem thang 4 muc."""
        if q.get("type") != "choice":
            return False
        vs = sorted(_so_vao(self.gia_tri(q, x)) if _so_vao(self.gia_tri(q, x)) is not None else -1 for x in self.opts(q))
        return vs == list(THANG4)

    def opts(self, q):
        return OrderedDict((o["id"], o.get("vi") or o["id"]) for o in q.get("options") or [] if isinstance(o, dict))

    def gia_tri(self, q, oid):
        """option.value cua mot lua chon (None: khong co / null — vd 'Thuong khong lay duoc')."""
        for o in q.get("options") or []:
            if isinstance(o, dict) and o.get("id") == oid:
                v = o.get("value")
                return None if isinstance(v, bool) else v
        return None

    def hop_le(self, q):
        """Tap id duoc chon cho cau danh sach: pick_list / rank lay tu pick_list -> muc cau nghiep vu; con lai options."""
        t = q.get("type")
        if t == "pick_list" or (t == "rank" and q.get("options_from") != ch.FIXED):
            return self.items
        return self.opts(q)

    def nguon_lap(self, q):
        """Cau repeat_for -> tap muc hop le cho item (muc cua cau rank nguon)."""
        src = self.qs.get(q.get("repeat_for")) or {}
        return self.hop_le(src) if src else {}

    def thu_tu(self):
        order = self.blocks
        return sorted(self.qs.items(), key=lambda kv: order.index(kv[1].get("block")) if kv[1].get("block") in order
                      else len(order))


def tao_bao_cao(rows, data, doc, luc=None):
    bo = _Bo(data)
    luc = luc or datetime.now(GIO_VN)
    che = CheTen([r.get("name") for r in rows])
    khong_khop = []

    # ---- nguoi + cau tra loi
    nguoi = OrderedDict()
    tra = defaultdict(dict)  # rid -> {(qid, item): (value_num, value_text)}
    vong = OrderedDict()
    san_pham = Counter()
    # file xuat truoc B50b khong co cot submitted_at -> khong biet ai da nop; khong dem la "chua nop" (sai)
    co_cot_nop = any("submitted_at" in r for r in rows)
    for r in rows:
        rid = r.get("respondent_id")
        vong.setdefault(r.get("round_id"), r.get("round_name"))
        if rid not in nguoi:
            fs = [f for f in str(r.get("factory") or "").split(db.FACTORY_SEP) if f]
            # file xuat truoc B50 khong co cot product: bai do la chat_ai (mac dinh cua cot moi)
            nguoi[rid] = {"job_title": r.get("job_title"), "level": r.get("level"), "factories": fs,
                          "nop": bool(r.get("submitted_at"))}
            san_pham[str(r.get("product") or "chat_ai")] += 1
        qid = r.get("question_id")
        if qid is None:
            continue
        tra[rid][(qid, r.get("item") or "")] = (r.get("value_num"), r.get("value_text"))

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

    # ---- tach gia tri theo cau; cau / lua chon / muc la -> "Khong khop", khong dem
    # gt[qid][rid] = gia tri (so, id, list id, chu); lap[qid][item][rid] = gia tri cua cau repeat_for
    gt = defaultdict(dict)
    lap = defaultdict(lambda: defaultdict(dict))
    chi_cu = set(rid for rid in nguoi if tra.get(rid))
    for rid, ans in tra.items():
        for (qid, item), (vn, vtx) in ans.items():
            q = bo.qs.get(qid)
            if q is None:
                khong_khop.append("câu không còn trong YAML: %s (%s)" % (_o(che(str(qid))), _o(ai(rid))))
                continue
            chi_cu.discard(rid)
            t = q.get("type")
            rf = q.get("repeat_for")
            if rf:
                if item not in bo.nguon_lap(q):
                    khong_khop.append("%s hỏi lại cho mục lạ %s (%s)" % (_o(qid), _o(che(item)), _o(ai(rid))))
                    continue
            elif item:
                khong_khop.append("%s có item lạ %s (%s)" % (_o(qid), _o(che(item)), _o(ai(rid))))
                continue
            v = _doc_o(bo, q, t, vn, vtx, khong_khop, ai(rid))
            if v is None:
                continue
            if rf:
                lap[qid][item][rid] = v
            else:
                gt[qid][rid] = v

    # ---- dem chung
    co_cau = [rid for rid in nguoi if tra.get(rid)]
    cuoi = bo.blocks[-1] if bo.blocks else None
    bb_cuoi = [qid for qid, q in bo.qs.items() if q.get("block") == cuoi and q.get("required", True) is not False]
    xong = [rid for rid in nguoi if any(rid in gt.get(qid, {}) for qid in bb_cuoi)]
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
    vai_tro = [t for t in list(bo.titles) + sorted({p["job_title"] for p in nguoi.values()} - set(bo.titles), key=str)
               if any(p["job_title"] == t for p in nguoi.values())]

    L = []
    ten_vong = ", ".join("%s (id %s)" % (_o(che(str(v))), k) for k, v in vong.items()) or "(không có dòng nào)"
    L.append("# Báo cáo khảo sát — %s" % ten_vong)
    L.append("")
    da_nop = sum(1 for p in nguoi.values() if p["nop"])
    if co_cot_nop:
        L.append("- Đã nộp: **%d** / Chưa nộp: **%d** (chưa nộp = đã vào nhưng chưa bấm Gửi, kể cả bài chưa trả lời"
                 " câu nào)" % (da_nop, len(nguoi) - da_nop))
    else:
        L.append("- Đã nộp: **không rõ** — file xuất trước B50b, chưa có cột submitted_at (%d bài)" % len(nguoi))
    L.append("- Xuất lúc: %s (giờ VN, GMT+7)" % luc.astimezone(GIO_VN).strftime("%d/%m/%Y %H:%M"))
    if len(vong) > 1:
        L.append("- **Cảnh báo:** file gồm %d vòng — số dưới đây là gộp các vòng." % len(vong))
    L.append("- Bộ câu: YAML v%s; sản phẩm: %s" % (_o((data.get("meta") or {}).get("version")),
                                                ", ".join("%s (%d người)" % (_o(che(k)), n)
                                                          for k, n in sorted(san_pham.items())) or "—"))
    L.append("- Số người đã vào: **%d**" % len(nguoi))
    L.append("- Số người có ít nhất 1 câu: **%d**" % len(co_cau))
    L.append("- Số người bỏ giữa chừng: **%d** (đã vào nhưng chưa trả lời câu bắt buộc nào của khối %s — khối cuối;"
             " trong đó %d người chưa trả lời câu nào, %d người chỉ có câu không còn trong YAML — bộ câu cũ)"
             % (len(bo_do), _o(cuoi), len(nguoi) - len(co_cau), len(chi_cu)))
    L.append("- Luật xếp hạng câu nghiệp vụ: **điểm top 3** (hạng 1 = 3, hạng 2 = 2, hạng 3 = 1) giảm dần → số người"
             " chọn ở B1 giảm dần.")
    L.append("- Số liệu: trung vị / trung bình (n = số người có câu trả lời dùng được). Lựa chọn nhóm (vd \"5–15 phút\")"
             " tính bằng giá trị đại diện trong YAML (option.value); \"Thường không lấy được\" không có giá trị,"
             " đếm riêng. Thang 4 mức: Rất cần = 3, Cần = 2, Không quan trọng = 1, Không cần = 0.")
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
    # "Khong khop" con duoc them o muc 7 (ma tai lieu) -> bao o dau file sau khi dung xong

    # ---- 1. bang nguoi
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

    # ---- 2. moc & chi so
    L += ["", "## 2. Mốc & chỉ số", ""]
    # Tinh tren moi bai co cau tra loi, khong chi bai da nop: nguoi quen bam Gui van cho so lieu that; loc theo nop
    # se lam mat mau nho ma khong ai thay
    nop_co_cau = sum(1 for rid in co_cau if nguoi[rid]["nop"])
    L.append("Tính trên **mọi** bài có câu trả lời (đã nộp và chưa nộp): **%d** bài, trong đó %s đã nộp."
             % (len(co_cau), ("**%d**" % nop_co_cau) if co_cot_nop else "không rõ bao nhiêu"))
    L.append("")
    _m0(L, bo, gt, nguoi, vai_tro, vt)
    chi_phi = _chi_phi(bo, gt, set(nguoi))
    _bang_chi_phi(L, bo, doc, chi_phi)
    _capability(L, bo, gt, lap)
    _expected(L, bo, gt, lap, nguoi, vai_tro, vt)
    _chi_tieu(L, bo, gt)
    _niem_tin(L, bo, gt)

    # ---- 3. tung cau
    L += ["", "## 3. Từng câu", ""]
    so_muc = 0
    for qid, q in bo.thu_tu():
        t = q.get("type")
        if t == "text":
            continue
        so_muc += 1
        L += ["", "### 3.%d %s — %s" % (so_muc, _o(qid), _o(q.get("vi"))), ""]
        si = q.get("show_if")
        if isinstance(si, dict):
            L.append("Chỉ hỏi khi %s ∈ {%s}." % (_o(si.get("question")), _o(", ".join(map(str, si.get("in") or [])))))
        if q.get("repeat_for"):
            m = lap.get(qid) or {}
            vals = [v for d in m.values() for v in d.values()]
            L.append("n = %d người, %d lượt (hỏi lại cho từng mục trong %s của người đó)%s."
                     % (len({rid for d in m.values() for rid in d}), len(vals), _o(q["repeat_for"]),
                        "; chọn nhiều → tổng % có thể > 100" if t == "multi" else ""))
            # multi: moi luot la mot list -> dem tung lua chon, % tren so luot
            _bang_lua_chon(L, bo, q, [x for v in vals for x in v] if t == "multi" else vals, len(vals))
            continue
        d = gt.get(qid) or {}
        n = len(d)
        if t in ("number", "scale"):
            vals = list(d.values())
            L.append("n = %d người; trung vị / trung bình: %s; nhỏ nhất %s, lớn nhất %s" % (
                n, _tv_tb(vals), _so(min(vals)) if vals else "—", _so(max(vals)) if vals else "—"))
            if t == "scale" and isinstance(q.get("min"), int) and isinstance(q.get("max"), int):
                L += ["", "| Điểm | Số người |", "|---|---:|"]
                for k in range(q["min"], q["max"] + 1):
                    L.append("| %d | %s |" % (k, _pt(sum(1 for v in vals if v == k), n)))
        elif t == "choice":
            L.append("n = %d người" % n)
            _bang_lua_chon(L, bo, q, list(d.values()), n)
        elif t == "multi":
            L.append("n = %d người (chọn nhiều → tổng %% có thể > 100)" % n)
            _bang_lua_chon(L, bo, q, [x for v in d.values() for x in v], n)
        elif t == "pick_list":
            so_muc_chon = [len(v) for v in d.values()]
            L.append("n = %d người; số mục chọn trung vị / trung bình: %s; %d người không chọn mục nào."
                     " Chi tiết theo mục: mục 5." % (n, _tv_tb(so_muc_chon), sum(1 for v in so_muc_chon if not v)))
        elif t == "rank":
            if q.get("options_from") == ch.FIXED:
                L.append("n = %d người" % n)
                _bang_lua_chon(L, bo, q, [x for v in d.values() for x in v], n)
            else:
                L.append("n = %d người. Điểm xếp hạng: mục 2.2 và 5." % n)

    # ---- 4. trich dan
    L += ["", "## 4. Trích dẫn chữ tự do (đã che)", ""]
    co_tr = False
    for qid, q in bo.thu_tu():
        if q.get("type") != "text":
            continue
        ds = [(rid, v) for rid, v in (gt.get(qid) or {}).items() if (v or "").strip()]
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

    # ---- 5. theo vai tro
    L += ["", "## 5. Theo từng vai trò — câu nghiệp vụ", ""]
    L.append("Xếp theo: điểm top 3 ↓ → số người chọn ở B1 ↓. Trạng thái và cạnh lấy từ "
             "`docs/cau-hoi-theo-vai-tro.md`. Dạng trả lời mong muốn của từng câu: mục 2.4 Expected Answer.")
    for t in vai_tro:
        ng = [rid for rid, p in nguoi.items() if p["job_title"] == t]
        cap = Counter(nguoi[rid]["level"] for rid in ng)
        L += ["", "### %s — %d người (%s)%s" % (
            _o(vt(t)), len(ng),
            ", ".join("%s: %d" % (_o(cp(lv)), cap[lv]) for lv in sorted(cap, key=lambda x: thu_tu((t, x)))),
            " ⚠ dưới %d người" % NGUONG_O if len(ng) < NGUONG_O else ""), ""]
        bang = _chi_phi(bo, gt, set(ng))
        if not bang:
            L.append("(chưa ai trong vai trò này chọn câu nghiệp vụ)")
        else:
            _bang_chi_phi(L, bo, doc, bang, canh=True)

    # ---- 6. canh
    L += ["", "## 6. Cạnh N\\*/E\\* xếp theo điểm top 3", ""]
    canh = defaultdict(lambda: {"diem": 0, "cau": []})
    for x in chi_phi:
        for c in (doc.get(x["ma"]) or {}).get("canh", []):
            canh[c]["diem"] += x["diem"]
            if x["diem"]:
                canh[c]["cau"].append(x["ma"])
    canh = {k: v for k, v in canh.items() if v["diem"]}
    if not canh:
        L.append("(chưa có câu nghiệp vụ nào vào top 3)")
    else:
        L.append("| Cạnh | Điểm top 3 | Câu cần cạnh này (có trong top 3) |")
        L.append("|---|---:|---|")
        for c, v in sorted(canh.items(), key=lambda kv: (-kv[1]["diem"], kv[0][0], int(kv[0][1:]))):
            L.append("| %s | %d | %s |" % (c, v["diem"], ", ".join(v["cau"])))

    # ---- 7. khong khop
    L += ["", "## 7. Không khớp YAML / tài liệu", ""]
    nhom_doc = {c[:2] for c in doc}
    for ma in bo.items:
        if ma[:2] in nhom_doc and ma not in doc:
            khong_khop.append("mục %s không có trong docs/cau-hoi-theo-vai-tro.md" % ma)
    if not khong_khop:
        L.append("(không có)")
    else:
        for k, n in Counter(khong_khop).items():
            L.append("- %s%s" % (k, (" ×%d" % n) if n > 1 else ""))
        # dat canh bao len dau file (sau dong luat) — nguoi doc thay ngay co du lieu bi loai
        vt_canh_bao = next(i for i, x in enumerate(L) if x.startswith("## 1."))
        L[vt_canh_bao:vt_canh_bao] = ["> **Có %d chỗ không khớp YAML** — xem mục 7." % len(khong_khop), ""]
    L.append("")
    return "\n".join(L)


def _doc_o(bo, q, t, vn, vtx, khong_khop, ai):
    """Mot o tra loi -> gia tri da kiem theo YAML, hoac None (va ghi "Khong khop") neu khong dung duoc."""
    qid = q["id"]
    if t in ("number", "scale"):
        x = _so_vao(vn)
        if x is None:
            x = _so_vao(vtx)
        mn, mx = q.get("min"), q.get("max")
        if x is None or (isinstance(mn, (int, float)) and x < mn) or (isinstance(mx, (int, float)) and x > mx):
            khong_khop.append("giá trị lạ ở %s: %s (%s)" % (_o(qid), _o(vtx if vn is None else vn), _o(ai)))
            return None
        return x
    if t == "text":
        return "" if vtx is None else str(vtx)
    if t == "choice":
        if vtx not in bo.opts(q):
            khong_khop.append("lựa chọn lạ ở %s: %s (%s)" % (_o(qid), _o(vtx), _o(ai)))
            return None
        return vtx
    if t in ("multi", "pick_list", "rank"):
        ds = db.doc_list(vtx)
        hop = bo.hop_le(q)
        la = [x for x in ds if x not in hop]
        if la:
            khong_khop.append("lựa chọn lạ ở %s: %s (%s)" % (_o(qid), _o(db.LIST_SEP.join(la)), _o(ai)))
        return [x for x in ds if x in hop]
    khong_khop.append("kiểu câu lạ ở %s: %s" % (_o(qid), _o(t)))
    return None


def _bang_lua_chon(L, bo, q, vals, n):
    c = Counter(vals)
    L += ["", "| Lựa chọn | Giá trị | Số |", "|---|---:|---:|"]
    for x, nh in bo.opts(q).items():
        L.append("| %s | %s | %s |" % (_o(nh), _so(_so_vao(bo.gia_tri(q, x))), _pt(c.get(x, 0), n)))


def _gia_tri_chon(bo, qid, gt, rids):
    """{rid: option.value} cua cau choice (bo nguoi chon lua chon khong co gia tri)."""
    q = bo.qs.get(qid)
    if not q:
        return {}
    out = {}
    for rid, v in (gt.get(qid) or {}).items():
        if rid in rids:
            x = _so_vao(bo.gia_tri(q, v)) if q.get("type") == "choice" else v
            if x is not None:
                out[rid] = x
    return out


def _thieu(L, *qids_bo):
    qids, bo = qids_bo[:-1], qids_bo[-1]
    thieu = [x for x in qids if x not in bo.qs]
    if thieu:
        L.append("(YAML không có câu %s — bỏ qua chỉ số này)" % ", ".join(thieu))
    return bool(thieu)


def _m0(L, bo, gt, nguoi, vai_tro, vt):
    L += ["### 2.1 M0 — mốc nền (hiện trạng)", ""]
    cot = [x for x in Q_M0 if x in bo.qs]
    if not cot:
        L.append("(YAML không có câu khối A của §6)")
        return
    q3 = bo.qs.get(Q_A3)
    null3 = [x for x in (bo.opts(q3) if q3 else {}) if bo.gia_tri(q3, x) is None]
    L.append("Mỗi ô: trung vị / trung bình (n). %s" % (
        "Cột cuối: %% người chọn \"%s\" ở A3." % _o(bo.opts(q3)[null3[0]]) if null3 else ""))
    L.append("")
    L.append("| Nhóm | Người | " + " | ".join(TEN_M0.get(x, x) for x in cot) + (" | A3 không lấy được |" if null3
                                                                                  else " |"))
    L.append("|---|---:|" + "---|" * len(cot) + ("---:|" if null3 else ""))
    nhom = [("**Toàn bộ**", set(nguoi))] + [(_o(vt(t)), {r for r, p in nguoi.items() if p["job_title"] == t})
                                            for t in vai_tro]
    for ten, rids in nhom:
        cells = []
        for x in cot:
            cells.append(_tv_tb(list(_gia_tri_chon(bo, x, gt, rids).values())))
        dong = "| %s | %d%s | %s |" % (ten, len(rids), " ⚠" if len(rids) < NGUONG_O else "", " | ".join(cells))
        if null3:
            tl = [v for r, v in (gt.get(Q_A3) or {}).items() if r in rids]
            dong += " %s |" % _pt(sum(1 for v in tl if v in null3), len(tl))
        L.append(dong)


def _chi_phi(bo, gt, rids):
    """Moi muc cau nghiep vu (co trong B1 hoac B2 cua rids): so nguoi chon B1, vao top 3, diem, hang 1.
    v3 bo B3 / B4 (phut/thang) -> xep theo diem top 3 roi so nguoi chon B1."""
    out = {}

    def muc(ma):
        return out.setdefault(ma, {"ma": ma, "b1": 0, "top": 0, "diem": 0, "hang1": 0})

    for rid, ds in (gt.get(Q_B1) or {}).items():
        if rid in rids:
            for ma in ds:
                muc(ma)["b1"] += 1
    for rid, ds in (gt.get(Q_TOP) or {}).items():
        if rid not in rids:
            continue
        for i, ma in enumerate(ds):
            x = muc(ma)
            x["top"] += 1
            x["diem"] += DIEM_HANG[i] if i < len(DIEM_HANG) else 0
            x["hang1"] += 1 if i == 0 else 0
    bang = list(out.values())
    bang.sort(key=lambda x: (-x["diem"], -x["b1"], x["ma"]))
    return bang


def _trang_thai(doc, ma):
    d = doc.get(ma)
    if d:
        return d.get("tinh_trang") or "—", ", ".join(d.get("canh") or []) or "—"
    return "mục mới, chưa có trong tài liệu", "—"


def _bang_chi_phi(L, bo, doc, bang, canh=False):
    if not canh:
        L += ["", "### 2.2 Câu nghiệp vụ người dùng cần hỏi (B1 → B2 top 3)", ""]
        if _thieu(L, Q_B1, Q_TOP, bo):
            return
        L.append("Điểm: hạng 1 = 3, hạng 2 = 2, hạng 3 = 1. Dạng trả lời mong muốn cho từng câu: mục 2.4.")
        L.append("")
        if not bang:
            L.append("(chưa ai chọn câu nghiệp vụ)")
            return
    L.append("| # | Mã | Câu | Chọn ở B1 | Vào top 3 | Điểm | Hạng 1 | Trạng thái |" + (" Cạnh |" if canh else ""))
    L.append("|---:|---|---|---:|---:|---:|---:|---|" + ("---|" if canh else ""))
    for i, x in enumerate(bang, 1):
        tt, cc = _trang_thai(doc, x["ma"])
        L.append("| %d | %s | %s | %d | %d | %d | %d | %s |%s" % (
            i, _o(x["ma"]), _o(bo.items.get(x["ma"], x["ma"])), x["b1"], x["top"], x["diem"], x["hang1"], _o(tt),
            (" %s |" % _o(cc)) if canh else ""))


def _diem4(bo, q, gt):
    """Gia tri thang 4 muc (0..3) cua moi nguoi tra loi cau q."""
    out = []
    for v in (gt.get(q["id"]) or {}).values():
        x = _so_vao(bo.gia_tri(q, v))
        if x is not None:
            out.append(x)
    return out


def _tb(vals):
    return _so(statistics.fmean(vals)) if vals else "—"


def _ti_le_cao(vals):
    return _pt(sum(1 for v in vals if v >= MUC_CAO), len(vals)) if vals else "—"


def _nguoi_chon(bo, q, gt, lap):
    """Cau multi -> (so nguoi tra loi, Counter{lua chon: so NGUOI chon}). repeat_for: mot nguoi tra loi nhieu luot ->
    dem nguoi chon lua chon do o IT NHAT mot luot (de % theo nguoi, khong thoi phong boi so luot). Chi tinh luot co
    item nam trong cau rank nguon CUA CHINH nguoi do (giong muc Expected Answer)."""
    if q.get("repeat_for"):
        theo = defaultdict(set)
        nguon = gt.get(q["repeat_for"]) or {}
        for ma, d in (lap.get(q["id"]) or {}).items():
            for rid, v in d.items():
                if ma in (nguon.get(rid) or []):
                    theo[rid].update(v)
    else:
        theo = {rid: set(v) for rid, v in (gt.get(q["id"]) or {}).items()}
    c = Counter(x for s in theo.values() for x in s)
    return len(theo), c


def _capability(L, bo, gt, lap):
    """§12.3: moi capability 01..13 — cau do no (theo `cap` trong YAML); diem trung binh gop moi cau thang 4 muc cua
    capability (moi cau tra loi la mot luot) va % muc cao; cau multi: % nguoi chon tung lua chon. Xep hang theo diem;
    capability chua co cau thang 4 xep cuoi (khong co diem thi khong doan)."""
    L += ["", "### 2.3 Theo capability (ROADMAP 7.10)", ""]
    theo_cap = OrderedDict((c, [q for q in bo.qs.values() if c in (q.get("cap") or [])]) for c in bo.caps)
    hang = []
    for c, qs in theo_cap.items():
        vals = [v for q in qs if bo.thang4(q) for v in _diem4(bo, q, gt)]
        hang.append((c, qs, vals))
    hang.sort(key=lambda x: (not x[2], -(statistics.fmean(x[2]) if x[2] else 0),
                             -(sum(1 for v in x[2] if v >= MUC_CAO) / len(x[2]) if x[2] else 0), x[0]))
    L.append("Điểm trung bình gộp mọi câu thang 4 mức đo capability đó (0–3; mỗi câu trả lời một lượt); % mức cao ="
             " Rất cần + Cần (C4-NGUON: Luôn luôn + Thường xuyên). Xếp theo điểm ↓ → % mức cao ↓; capability chưa"
             " có câu thang 4 mức xếp cuối. Mục 3 có phân bố đủ từng câu.")
    L += ["", "| # | Mã | Capability | Câu đo | Điểm TB (0–3) | % Rất cần + Cần | n lượt |",
          "|---:|---|---|---|---:|---:|---:|"]
    for i, (c, qs, vals) in enumerate(hang, 1):
        L.append("| %d | %s | %s | %s | %s | %s | %d |" % (
            i, c, _o(bo.caps.get(c) or "—"), _o(", ".join(q["id"] for q in qs) or "chưa có câu đo"), _tb(vals),
            _ti_le_cao(vals), len(vals)))
    for c, qs, vals in hang:
        if not qs:
            continue
        L += ["", "#### %s %s" % (c, _o(bo.caps.get(c) or "")), ""]
        t4 = [q for q in qs if bo.thang4(q)]
        if t4:
            L += ["| Câu (thang 4 mức) | n | Điểm TB | % Rất cần + Cần |", "|---|---:|---:|---:|"]
            for q in t4:
                v = _diem4(bo, q, gt)
                L.append("| %s — %s | %d | %s | %s |" % (_o(q["id"]), _o(q.get("vi")), len(v), _tb(v), _ti_le_cao(v)))
        for q in qs:
            if q.get("type") != "multi":
                continue
            so, c_ = _nguoi_chon(bo, q, gt, lap)
            if L[-1] != "":
                L.append("")
            L += ["%s — %% người chọn (n = %d người%s; chọn nhiều)" % (
                _o(q["id"]), so, ", tính người chọn ở ít nhất 1 lượt" if q.get("repeat_for") else ""), "",
                "| Lựa chọn | Số người |", "|---|---:|"]
            for x, nh in bo.opts(q).items():
                L.append("| %s | %s |" % (_o(nh), _pt(c_.get(x, 0), so)))
        khac = [q["id"] for q in qs if not bo.thang4(q) and q.get("type") != "multi"]
        if khac:
            L += ["", "Câu khác đo capability này (không phải thang 4 mức / chọn nhiều): %s — xem mục 2.1 / 3."
                  % _o(", ".join(khac))]


def _expected(L, bo, gt, lap, nguoi, vai_tro, vt):
    """§12.3 Expected Answer: vai tro x cau nghiep vu NGUOI DO xep trong top 3 -> % luot chon tung dang tra loi (B6).
    Chi dem luot co item nam trong B2 cua chinh nguoi do (o B6 con sot cua muc da bo khoi top khong tinh)."""
    L += ["", "### 2.4 Expected Answer — dạng trả lời mong muốn (B6, theo vai trò × câu nghiệp vụ trong top 3)", ""]
    if _thieu(L, Q_TOP, Q_TRA_LOI, bo):
        return
    q = bo.qs[Q_TRA_LOI]
    opts = bo.opts(q)
    L.append("Mỗi ô: %% lượt chọn dạng đó (chọn nhiều → tổng > 100). ⚠ = dưới %d lượt. Dùng làm tiêu chí chấm"
             " Expected Answer trong eval (ROADMAP 7.10)." % NGUONG_O)
    L += ["", "| Vai trò | Mã | Câu | n | " + " | ".join(_o(nh) for nh in opts.values()) + " |",
          "|---|---|---|---:|" + "---:|" * len(opts)]
    co = False
    top = gt.get(Q_TOP) or {}
    for t in vai_tro:
        theo = defaultdict(list)
        for ma, d in (lap.get(Q_TRA_LOI) or {}).items():
            for rid, v in d.items():
                if nguoi[rid]["job_title"] == t and ma in (top.get(rid) or []):
                    theo[ma].append(v)
        for ma in sorted(theo, key=lambda m: (-len(theo[m]), m)):
            ds = theo[ma]
            c = Counter(x for v in ds for x in v)
            co = True
            L.append("| %s | %s | %s | %d%s | %s |" % (
                _o(vt(t)), _o(ma), _o(bo.items.get(ma, ma)), len(ds), " ⚠" if len(ds) < NGUONG_O else "",
                " | ".join(_pt(c.get(x, 0), len(ds)) for x in opts)))
    if not co:
        L.append("| (chưa có) | | | 0 |" + " |" * len(opts))


def _nguong(vals, muc, chieu):
    """Muc dat yeu cau >= NGUONG_DAT nguoi. chieu 'tren': Sun dat muc X thoa nguoi co yeu cau <= X (do chinh xac)
    -> muc NHO nhat du nguong; chieu 'duoi': Sun tra loi trong S giay thoa nguoi chap nhan >= S -> muc LON nhat."""
    n = len(vals)
    if not n:
        return None
    ok = []
    for x in muc:
        dat = sum(1 for v in vals if (v <= x if chieu == "tren" else v >= x))
        if dat >= NGUONG_DAT * n:
            ok.append(x)
    if not ok:
        return None
    return min(ok) if chieu == "tren" else max(ok)


def _chi_tieu(L, bo, gt):
    L += ["", "### 2.5 Chỉ tiêu cho mốc (C11 độ chính xác%s)" % (", C12 tốc độ" if Q_TOC_DO in bo.qs else ""), ""]
    if _thieu(L, Q_DUNG, bo):
        return
    kq = {}
    for qid, chieu, cot in ((Q_DUNG, "tren", "% người chấp nhận nếu Sun đạt độ chính xác này"),
                            (Q_TOC_DO, "duoi", "% người chấp nhận nếu Sun trả lời trong mức này")):
        if qid not in bo.qs:
            continue
        q = bo.qs[qid]
        vals = list(_gia_tri_chon(bo, qid, gt, set(r for r in gt.get(qid) or {})).values())
        muc = sorted({_so_vao(bo.gia_tri(q, x)) for x in bo.opts(q)} - {None})
        c = Counter(vals)
        L += ["%s — n = %d người" % (_o(qid), len(vals)), "", "| Mức | Số người chọn | %s |" % cot, "|---|---:|---:|"]
        for x, nh in bo.opts(q).items():
            v = _so_vao(bo.gia_tri(q, x))
            if v is None:
                continue
            dat = sum(1 for y in vals if (y <= v if chieu == "tren" else y >= v))
            L.append("| %s | %s | %s |" % (_o(nh), _pt(c.get(v, 0), len(vals)), _pt(dat, len(vals))))
        L.append("")
        kq[qid] = _nguong(vals, muc, chieu)
    d = kq.get(Q_DUNG)
    if d is None:
        L.append("**Chỉ tiêu mốc:** chưa đủ dữ liệu (cần câu trả lời %s)." % Q_DUNG)
        return
    cau = "đúng ≥ %s%%" % _so(d)
    if Q_TOC_DO in bo.qs:
        s = kq.get(Q_TOC_DO)
        cau += ", trả lời ≤ %s giây" % _so(s) if s is not None else ", tốc độ chưa đủ dữ liệu"
    L.append("**Chỉ tiêu mốc (đạt yêu cầu của ≥ %d%% người trả lời): %s.**" % (int(NGUONG_DAT * 100), cau))
    if Q_TOC_DO not in bo.qs:
        L.append("")
        L.append("(%s đã cắt khỏi bộ câu v3 — tốc độ đo khi chạy thử, không hỏi.)" % Q_TOC_DO)


def _niem_tin(L, bo, gt):
    L += ["", "### 2.6 Niềm tin (D2 yếu tố tin, D5 tách nguyên nhân, D3 lo ngại)", ""]
    if _thieu(L, Q_YEU_TO, Q_NGUYEN_NHAN, Q_LO_NGAI, bo):
        return
    d5 = _diem4(bo, bo.qs[Q_NGUYEN_NHAN], gt)
    L.append("- D5 cần tách \"có số liệu chứng minh\" / \"gợi ý theo kinh nghiệm\": điểm TB %s (0–3), Rất cần + Cần %s"
             " (n=%d)" % (_tb(d5), _ti_le_cao(d5), len(d5)))
    for qid in (Q_YEU_TO, Q_LO_NGAI):
        d = gt.get(qid) or {}
        L += ["", "%s — n = %d người (chọn nhiều)" % (_o(qid), len(d))]
        _bang_lua_chon(L, bo, bo.qs[qid], [x for v in d.values() for x in v], len(d))


# ============================================================================ CLI

def ten_file(rows):
    ids = OrderedDict()
    for r in rows:
        rid = r.get("round_id")
        # B48d: khoa gom ca kieu -> True/1/1.0/"1" la khoa khac nhau, khong gop;
        # cung kieu + cung gia tri van gop nhu cu (id lap chi tinh mot lan).
        khoa = (type(rid), rid)
        try:
            ton_tai = khoa in ids
        except TypeError:
            khoa = (type(rid), repr(rid))
            ton_tai = khoa in ids
        if not ton_tai:
            ids[khoa] = (rid, r.get("round_name"))
    if not ids:
        return "vong-rong.md"
    if len(ids) > 1:
        # B48c: ten co dinh "nhieu-vong.md" lam lan xuat sau ghi de lan truoc -> gan id vong; id la (tu /xuat.json
        # sua tay) thi khong dua vao ten file duoc, dung gio VN de van khong ghi de
        rids = [rid for rid, _ in ids.values()]
        if all(isinstance(k, int) and not isinstance(k, bool) for k in rids):
            sap = sorted(rids)
            ten = "nhieu-vong-%s.md" % "-".join(str(k) for k in sap)
            # /xuat.json khong loc vong tra MOI vong: ~84 vong la ten vuot 255 byte (OSError 36) -> rut gon
            if len(sap) > 5 or len(ten.encode()) > 100:
                # B48d: min/max/n khong du xac dinh tap (co khoang trong) thi hai tap khac nhau
                # trung ten rut gon -> them hash 6 hex tu tap id da sap xep (hashlib, on dinh).
                # Tap lien tuc hoac n == 2 thi min/max/n da xac dinh duy nhat tap -> khong the
                # trung, giu nguyen ten cu tung byte (test cu B48c van xanh).
                hash_tap = hashlib.sha256(",".join(str(k) for k in sap).encode()).hexdigest()[:6]
                if len(sap) == 2 or len(sap) == max(sap) - min(sap) + 1:
                    ten = "nhieu-vong-%d-den-%d-%dvong.md" % (min(sap), max(sap), len(sap))
                else:
                    ten = "nhieu-vong-%d-den-%d-%dvong-%s.md" % (min(sap), max(sap), len(sap), hash_tap)
                if len(ten.encode()) > 100:
                    ten = "nhieu-vong-%s-%dvong.md" % (hash_tap, len(sap))
            return ten
        return "nhieu-vong-%s.md" % datetime.now(GIO_VN).strftime("%Y%m%d-%H%M")
    rid, name = next(iter(ids.values()))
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
