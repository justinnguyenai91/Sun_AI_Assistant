# -*- coding: utf-8 -*-
"""Nap va kiem bo cau hoi khao sat (khuon v2 B50, bo cau v3 B50c — dac ta docs/khao-sat-v2.md §9, §12).

  load(path=None)                  -> dict tu cau-hoi.yaml (yaml.safe_load)
  validate(data, doc_codes=None)   -> list loi (rong = dat), khong bao gio nem; doc_codes tu codes_from_doc()
  check_raw(text)                  -> list loi cua van ban YAML (YAML hong, anchor/alias, khoa trung)
  count_for(job_title, level, product, data=None) -> (so man hinh, so giay) nguoi do phai tra loi
  danh_sach(data, job_title, level, product, lang) -> cau hien cho nguoi do theo thu tu khoi, dung dang §9
  items_for(data, job_title, level) -> muc cau nghiep vu (meta.role_items) cho cau pick_list cua nguoi do
  active_products(data) / product_default(data) -> san pham dang mo / san pham mac dinh (None neu >= 2 mo)
  gioi_thieu(data)                 -> {"vi": {...}, "en": {...}, "ko": {...}} cua meta.gioi_thieu (§11.2, bo ko_draft)
                                      hoac None khi YAML khong co khoi nay
  codes_from_doc(path=None)        -> {"SX": ["SX-01", ...], ...} doc tu docs/cau-hoi-theo-vai-tro.md
  so_phut(data)                    -> so phut (lam tron len) cua to hop vai tro x cap dai nhat, moi san pham mo
  thay_phut(x, phut)               -> ban sao x (chuoi / dict / list) voi moi "{phut}" thay bang so phut
  show_if_dung(q, chon)            -> True neu cau q hien: khong co show_if, hoac `chon` (list id lua chon DA LUU cua
                                      cau nguon) co mot id trong show_if.in

Luat loc (API va giao dien dung dung luat nay, vi gioi han 25 man hinh / 600 s duoc kiem theo no):
  mot cau hien voi (job_title, level) khi (job_title trong roles HOAC "*" trong roles) VA level trong levels.
  Muc cua pick_list: cac nhom trong role_items.groups co job_title; cap Director them role_items.director_groups.
  repeat_for: <id cau rank> -> hoi lai cho tung muc da xep -> tinh `max` cua cau rank do (man hinh va giay).
  show_if: cau van duoc dem nhu luon hien (truong hop xau nhat) — gioi han 25 / 600 phai dung ca khi cau hien.
"""
import math
import os
import re
import unicodedata

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
YAML_PATH = os.path.join(HERE, "cau-hoi.yaml")
DOC_PATH = os.path.join(os.path.dirname(HERE), "docs", "cau-hoi-theo-vai-tro.md")

VERSION = 2
LANGS = ("vi", "en", "ko")
DIRECTOR = "Director"
MAX_CAU = 25
MAX_GIAY = 600
TYPES = ("number", "choice", "multi", "scale", "pick_list", "rank", "text")
TYPES_CO_OPTIONS = ("choice", "multi")
ITEMS_FOR = ("role",)
FIXED = "fixed"
# 13 capability ROADMAP 7.10 — ma co dinh; bao cao gom cau theo ma, go "6" thay "06" la mat cau khoi nhom ma khong ai
# thay -> validator chan
CAPS = tuple("%02d" % i for i in range(1, 14))
# show_if chi tro cau mot lan tra loi, chon tu lua chon co san: number/text khong co id de so "in"
TYPES_NGUON_AN = ("choice", "multi")
# pick_list / rank la nguon cua cau khac (xoa day chuyen theo muc): an chung theo dieu kien se thanh hai luat xoa
# chong nhau -> chi cho an cau "la"
TYPES_DUOC_AN = ("number", "choice", "multi", "scale", "text")
# So phut o man gioi thieu: chu SP go tay "6 phut" roi doi bo cau -> lech; API thay bang so tinh tu bo cau
PHUT_MARK = "{phut}"
# Mau cau lap lai: hoi lai cau nay cho tung muc; giao dien thay {item} bang nhan muc dang hoi
ITEM_MARK = "{item}"
# meta.intro (§10.1): Sun la gi / de lam gi / cach lam / du lieu dung the nao
INTRO_TIEU_DE = "## "
INTRO_SO_PHAN = 4
# meta.gioi_thieu (§11.2): giao dien ve dung bo cuc trang mau -> so muc moi khung la co dinh, icon phai co trong bo
# SVG cua giao dien (ten la -> o tron trong, chu SP khong biet vi sao)
GT_ICONS = ("dong_ho", "phan", "tim", "tong_hop", "hoi_dap", "nhanh", "lien_ket", "muc_tieu", "mui_ten", "kim_cuong",
            "chu_y", "nguoi", "cam", "tai_lieu", "sun")
GT_CHU = ("nhan", "tieu_de", "phu_de", "thoi_gian_nhan", "thoi_gian", "so_phan", "cau_mau", "cta_tieu_de", "cta_chu",
          "cta_nut")
# Tung the theo thu tu 01..04: (khoa chuoi, {khoa danh sach: (so muc, khoa cua moi muc hoac None = chuoi tron)})
GT_THE = (
    (("so", "tieu_de", "doan", "tinh_nang_tieu_de", "ghi_chu_dam", "ghi_chu"), {"tinh_nang": (5, ("icon", "chu"))}),
    (("so", "tieu_de", "doan", "ket_qua"), {"chu_de": (4, ("icon", "tieu_de", "chu"))}),
    (("so", "tieu_de", "doan", "tong_thoi_gian", "cach_lam_tieu_de"), {"buoc": (4, None), "cach_lam": (4, None)}),
    (("so", "tieu_de"), {"muc": (4, ("icon", "tieu_de", "chu"))}),
)

_CODE_RX = re.compile(r"^\| ([A-Z]{2}-\d{2}) \|", re.M)
_ITEM_RX = re.compile(r"[A-Z]{2}-\d{2}")
_GROUP_RX = re.compile(r"[A-Z]{2}")
# id cau / lua chon la khoa luu tru: gioi han ky tu de dau ngoac kep sot, dau cach, chu co dau khong lot vao khoa
# (fullmatch: "$" cua re con khop truoc "\n" cuoi)
_QID_RX = re.compile(r"[A-Z]\d+(?:-[A-Z0-9]+)+")
# M1..M7 cua C1 viet hoa -> cho phep hoa; trung khac hoa bi bat rieng (casefold) de khong co hai khoa "gan giong"
_OID_RX = re.compile(r"[A-Za-z0-9_]+")
_PID_RX = re.compile(r"[a-z][a-z0-9_]*")
_BID_RX = re.compile(r"[A-Z]")


def load(path=None):
    with open(path or YAML_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


def check_raw(text):
    """Chu SP tu sua file bang tay: anchor/alias lam mot cho sua lan sang cho khac ma khong thay -> cam."""
    loi = []
    try:
        for ev in yaml.parse(text, Loader=yaml.SafeLoader):
            if isinstance(ev, yaml.AliasEvent):
                loi.append("co alias *%s (dong %d)" % (ev.anchor, ev.start_mark.line + 1))
            elif getattr(ev, "anchor", None):
                loi.append("co anchor &%s (dong %d)" % (ev.anchor, ev.start_mark.line + 1))
    except yaml.YAMLError as e:
        loi.append("YAML hong: %s" % e)
        return loi
    # Khoa trung: safe_load lay gia tri sau va lang im -> chu SP sua dong tren ma khong co tac dung
    try:
        root = yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError as e:
        return loi + ["YAML hong: %s" % e]
    seen = set()
    stack = [root] if root is not None else []
    while stack:
        node = stack.pop()
        if id(node) in seen:
            continue
        seen.add(id(node))
        if isinstance(node, yaml.MappingNode):
            keys = {}
            for k, v in node.value:
                if isinstance(k, yaml.ScalarNode):
                    # so theo (tag, value): `1:` (int) va `'1':` (str) la hai khoa khac nhau sau safe_load
                    kk = (k.tag, k.value)
                    if kk in keys:
                        loi.append("khoa trung '%s' (dong %d)" % (k.value, k.start_mark.line + 1))
                    keys[kk] = True
                stack += [k, v]
        elif isinstance(node, yaml.SequenceNode):
            stack += list(node.value)
    return loi


def codes_from_doc(path=None):
    with open(path or DOC_PATH, encoding="utf-8") as f:
        text = f.read()
    out = {}
    for code in _CODE_RX.findall(text):
        out.setdefault(code[:2], []).append(code)
    return out


def _list(x):
    # go nham chuoi thay danh sach thi "in" thanh tim chuoi con -> coi nhu rong (validate da bao loi)
    return x if isinstance(x, list) else []


def _dict(x):
    return x if isinstance(x, dict) else {}


def _so(x):
    # bool la con cua int trong Python: "min: true" se thanh 1 neu khong loai rieng; nan/inf lam hong so sanh
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _so_nguyen(x):
    return isinstance(x, int) and not isinstance(x, bool)


def _so_duong(x):
    return _so_nguyen(x) and x > 0


# ============================================================================ tra cuu

def _meta(data):
    return _dict(_dict(data).get("meta"))


def visible(q, job_title, level):
    roles = _list(q.get("roles"))
    return (job_title in roles or "*" in roles) and level in _list(q.get("levels"))


def questions_for(data, job_title, level, product):
    return [q for q in _list(_dict(data).get("questions"))
            if isinstance(q, dict) and q.get("product") == product and visible(q, job_title, level)]


def active_products(data):
    return [p["id"] for p in _list(_meta(data).get("products"))
            if isinstance(p, dict) and p.get("id") and p.get("active") is True]


def product_default(data):
    """Mot san pham dang mo -> id do (giao dien khong hoi); >= 2 -> None (giao dien hien man chon san pham)."""
    a = active_products(data)
    return a[0] if len(a) == 1 else None


def gioi_thieu(data):
    """Man gioi thieu cho /danh-muc: ko_draft la co cho nguoi duyet ban dich, giao dien khong can."""
    gt = _meta(data).get("gioi_thieu")
    if not isinstance(gt, dict):
        return None
    return {lang: gt.get(lang) for lang in LANGS}


def so_phut(data):
    """So phut ghi o man gioi thieu: lay to hop vai tro x cap DAI NHAT (so_giay xau nhat) cua moi san pham dang mo,
    lam tron len — /danh-muc goi truoc khi biet vai tro, noi "khoang 7 phut" ma nguoi dai nhat mat 7 phut van dung."""
    meta = _meta(data)
    titles = [x.get("id") for x in _list(meta.get("job_titles")) if isinstance(x, dict)]
    levels = [x.get("id") for x in _list(meta.get("levels")) if isinstance(x, dict)]
    giay = [count_for(t, lv, p, data)[1] for p in active_products(data) for t in titles for lv in levels]
    return int(math.ceil(max(giay) / 60.0)) if giay else 0


def thay_phut(x, phut):
    """Ban sao voi moi PHUT_MARK thay bang so phut; khoa / gia tri khong phai chuoi giu nguyen."""
    if isinstance(x, str):
        return x.replace(PHUT_MARK, str(phut))
    if isinstance(x, dict):
        return {k: thay_phut(v, phut) for k, v in x.items()}
    if isinstance(x, list):
        return [thay_phut(v, phut) for v in x]
    return x


def show_if_dung(q, chon):
    """Cau q co hien khong, voi `chon` = list id lua chon DA LUU cua cau nguon (choice: [id], multi: list; chua tra
    loi: []). Khong co show_if -> luon hien."""
    si = q.get("show_if")
    if not isinstance(si, dict):
        return True
    return any(c in _list(si.get("in")) for c in chon or [])


def items_for(data, job_title, level):
    """Muc cau nghiep vu (dict YAML) cho pick_list cua mot nguoi: nhom cua vai tro (thu tu groups trong YAML), cap
    Director them director_groups (khong lap nhom da co — Plant Manager cap Director khong thay GD hai lan)."""
    ri = _dict(_meta(data).get("role_items"))
    groups = _dict(ri.get("groups"))
    nhom = [g for g, roles in groups.items() if job_title in _list(roles)]
    if level == DIRECTOR:
        nhom += [g for g in _list(ri.get("director_groups")) if g not in nhom]
    items = [x for x in _list(ri.get("items")) if isinstance(x, dict) and isinstance(x.get("id"), str)]
    return [x for g in nhom for x in items if x["id"][:3] == "%s-" % g]


def _qmap(data):
    return {q["id"]: q for q in _list(_dict(data).get("questions")) if isinstance(q, dict) and isinstance(q.get("id"),
                                                                                                          str)}


def so_lan(q, qmap):
    """So man hinh cua mot cau: repeat_for -> max cua cau rank nguon (hoi lai cho tung muc da xep)."""
    rf = q.get("repeat_for")
    if rf is None:
        return 1
    src = qmap.get(rf) if isinstance(rf, str) else None
    k = src.get("max") if isinstance(src, dict) else None
    return k if _so_duong(k) else 1


def _giay(data, t):
    spec = _dict(_dict(_meta(data).get("answer_types")).get(t)) if isinstance(t, str) else {}
    sec = spec.get("seconds")
    return sec if _so_duong(sec) else 0


def count_for(job_title, level, product="chat_ai", data=None):
    if data is None:
        data = load()
    qmap = _qmap(data)
    n = giay = 0
    for q in questions_for(data, job_title, level, product):
        k = so_lan(q, qmap)
        n += k
        giay += k * _giay(data, q.get("type"))
    return n, giay


def block_order(data):
    return [b.get("id") for b in _list(_meta(data).get("blocks")) if isinstance(b, dict)]


def _nhan(obj, lang):
    return obj.get(lang) if isinstance(obj, dict) else None


def danh_sach(data, job_title, level, product, lang):
    """Cau hien cho mot nguoi (GET /cau-hoi) theo hop dong §9: moi cau du khoa, khoa khong dung = None / [].
    Thu tu: khoi theo meta.blocks, trong khoi giu thu tu YAML (sorted on dinh)."""
    order = block_order(data)
    qs = questions_for(data, job_title, level, product)
    qs = sorted(qs, key=lambda q: order.index(q.get("block")) if q.get("block") in order else len(order))
    out = []
    for q in qs:
        t = q.get("type")
        opts = []
        if t in TYPES_CO_OPTIONS or (t == "rank" and q.get("options_from") == FIXED):
            opts = [{"id": o.get("id"), "label": o.get(lang), "value": o.get("value"), "note": _nhan(o.get("note"), lang),
                     "exclusive": o.get("exclusive") is True}
                    for o in _list(q.get("options")) if isinstance(o, dict)]
        si = q.get("show_if")
        items = []
        if t == "pick_list":
            items = [{"id": x["id"], "label": x.get(lang)} for x in items_for(data, job_title, level)]
        so = t in ("number", "scale")
        out.append({
            "id": q["id"],
            "block": q.get("block"),
            "type": t,
            "text": q.get(lang),
            "hint": _nhan(q.get("hint"), lang),
            "options": opts,
            "items": items,
            "unit": _nhan(q.get("unit"), lang) if t == "number" else None,
            # rank: min = so muc toi thieu phai xep (hop le khi >= min(min, so lua chon dang co)); None = 1
            "min": q.get("min") if (so or t == "rank") else None,
            # rank dung "max" = so muc duoc xep; number/scale = gia tri lon nhat (mot khoa, theo §9)
            "max": q.get("max") if (so or t == "rank") else None,
            "step": q.get("step") if t == "number" else None,
            "min_label": _nhan(q.get("min_label"), lang) if t == "scale" else None,
            "max_label": _nhan(q.get("max_label"), lang) if t == "scale" else None,
            "options_from": q.get("options_from") if t == "rank" else None,
            "repeat_for": q.get("repeat_for"),
            "required": q.get("required", True) is not False,
            "cap": [c for c in _list(q.get("cap")) if isinstance(c, str)],
            "show_if": ({"question": si.get("question"), "in": list(_list(si.get("in")))}
                        if isinstance(si, dict) else None),
        })
    return out


# ============================================================================ kiem

def _check_langs(obj, where, loi):
    if not isinstance(obj, dict):
        loi.append("%s: phai la mapping vi/en/ko (%r)" % (where, obj))
        return
    for lang in LANGS:
        v = obj.get(lang)
        if not isinstance(v, str) or not v.strip():
            loi.append("%s: thieu/rong '%s'" % (where, lang))
        elif unicodedata.normalize("NFC", v) != v:
            # go tren Mac / dan tu PDF hay ra NFD: nhin giong het nhung so chuoi, tim kiem, thong ke deu lech
            loi.append("%s: '%s' khong o dang NFC" % (where, lang))
        elif v.startswith('"') or v.endswith('"') or v.count('"') % 2:
            # sua tay mat mot dau ngoac kep: YAML van nap (chuoi tran) nhung nguoi dung thay dau " thua
            loi.append("%s: '%s' co dau \" le / o dau-cuoi (quen ngoac kep?)" % (where, lang))
    # ko la ban may dich: phai khai ro con nhap hay da duyet, khong duoc lang im
    if not isinstance(obj.get("ko_draft"), bool):
        loi.append("%s: thieu ko_draft (true/false)" % where)


def _check_labels(items, where, loi, rx=None):
    if not isinstance(items, list) or not items:
        loi.append("meta.%s: rong hoac khong phai danh sach" % where)
        return []
    ids = []
    for i, x in enumerate(items):
        if not isinstance(x, dict) or not x.get("id"):
            loi.append("meta.%s[%d]: thieu id" % (where, i))
            continue
        if not isinstance(x["id"], str):
            loi.append("meta.%s[%d]: id phai la chuoi (%r)" % (where, i, x["id"]))
            continue
        if rx is not None and not rx.fullmatch(x["id"]):
            loi.append("meta.%s[%d]: id sai mau (%r)" % (where, i, x["id"]))
        _check_langs(x, "meta.%s %s" % (where, x["id"]), loi)
        ids.append(x["id"])
    for d in sorted({i for i in ids if ids.count(i) > 1}, key=str):
        loi.append("meta.%s: id trung %s" % (where, d))
    return ids


def _an_toan(loi, phan, fn, *args):
    """Luoi an toan: validate KHONG BAO GIO nem. Chu SP go sai kieu o cho chua luong truoc thi van ra
    mot dong loi doc duoc thay vi traceback (va cac phan kiem khac van chay)."""
    try:
        return fn(*args)
    except Exception as e:  # noqa: BLE001
        loi.append("cau truc YAML sai o %s: %s: %s" % (phan, type(e).__name__, e))
        return None


def validate(data, doc_codes=None):
    if not isinstance(data, dict):
        return ["file khong phai mapping YAML"]
    if not isinstance(data.get("meta"), dict):
        return ["thieu meta"]
    loi = []
    ctx = {"products": [], "levels": [], "titles": [], "blocks": [], "items": {}, "groups": {}}
    _an_toan(loi, "meta", _v_meta, data["meta"], ctx, loi)
    qs = data.get("questions")
    if not isinstance(qs, list) or not qs:
        return loi + ["questions rong"]
    _an_toan(loi, "questions", _v_questions, qs, ctx, loi)
    if doc_codes is not None:
        r = _an_toan(loi, "doi chieu tai lieu vai tro", _check_doc, ctx["items"], ctx["groups"], doc_codes)
        loi += r or []
    r = _an_toan(loi, "dem so cau / giay", _check_combos, data, ctx)
    loi += r or []
    return loi


def _v_meta(meta, ctx, loi):
    if meta.get("version") != VERSION or isinstance(meta.get("version"), bool):
        loi.append("meta.version phai la %d (%r)" % (VERSION, meta.get("version")))
    langs = meta.get("langs")
    if not isinstance(langs, list) or langs != list(LANGS):
        loi.append("meta.langs phai la %s" % list(LANGS))
    ctx["products"] = _check_labels(meta.get("products"), "products", loi, _PID_RX)
    for p in _list(meta.get("products")):
        if isinstance(p, dict) and p.get("id") and not isinstance(p.get("active"), bool):
            loi.append("meta.products %s: active phai la true/false (%r)" % (p.get("id"), p.get("active")))
    if ctx["products"] and not any(isinstance(p, dict) and p.get("active") is True for p in meta["products"]):
        loi.append("meta.products: khong co san pham nao active")
    # Man gioi thieu (§10.1): du 3 ngon ngu, moi ban du 4 phan
    _check_langs(meta.get("intro"), "meta.intro", loi)
    _check_intro(meta.get("intro"), loi)
    # Man gioi thieu dang trang (§11.2): khong bat buoc (khong co -> giao dien ve intro), co thi phai dung khuon
    if "gioi_thieu" in meta:
        _an_toan(loi, "meta.gioi_thieu", _check_gioi_thieu, meta.get("gioi_thieu"), meta.get("blocks"), loi)
    ctx["levels"] = _check_labels(meta.get("levels"), "levels", loi)
    _check_labels(meta.get("factories"), "factories", loi)
    for f in _list(meta.get("factories")):
        # "TMS,DJVN" luu mot o noi phay -> id co dau phay se tach sai
        if isinstance(f, dict) and isinstance(f.get("id"), str) and "," in f["id"]:
            loi.append("meta.factories: id co dau phay (%r)" % f["id"])
    ctx["titles"] = _check_labels(meta.get("job_titles"), "job_titles", loi)
    ctx["blocks"] = _check_labels(meta.get("blocks"), "blocks", loi, _BID_RX)
    # Ten capability cho bao cao (§12.3): khong co -> bao cao ghi ma tran; co thi phai du dung 13 ma ROADMAP 7.10
    if "capabilities" in meta:
        caps = meta.get("capabilities")
        if not isinstance(caps, dict) or sorted(caps, key=str) != list(CAPS):
            loi.append("meta.capabilities: can mapping dung 13 ma \"01\"..\"13\" (co %s)"
                       % (sorted(map(str, caps)) if isinstance(caps, dict) else type(caps).__name__))
        else:
            for k, v in caps.items():
                if not isinstance(v, str) or not v.strip():
                    loi.append("meta.capabilities.%s: ten rong" % k)
    if DIRECTOR not in ctx["levels"]:
        loi.append("meta.levels thieu %s (luat director_groups dua vao no)" % DIRECTOR)

    types = meta.get("answer_types")
    if not isinstance(types, dict) or not types:
        loi.append("meta.answer_types rong hoac khong phai mapping")
        types = {}
    for t in TYPES:
        if t not in types:
            loi.append("meta.answer_types thieu %s" % t)
    for t, spec in types.items():
        if t not in TYPES:
            loi.append("meta.answer_types: kieu la %r (v2 chi co %s)" % (t, ", ".join(TYPES)))
        elif not isinstance(spec, dict) or not _so_duong(spec.get("seconds")):
            loi.append("meta.answer_types.%s: seconds phai la so nguyen > 0" % t)
    _an_toan(loi, "meta.role_items", _v_role_items, meta.get("role_items"), ctx, loi)


def _check_intro(intro, loi):
    """Chu SP sua tay: mat mot phan (vd xoa nham "## Du lieu dung the nao") thi nguoi tra loi khong con biet bai
    khong an danh / khong dung de danh gia -> chan. "**" le -> giao dien in nguyen dau sao ra man hinh."""
    for lang in LANGS:
        v = _dict(intro).get(lang)
        if not isinstance(v, str):
            continue  # _check_langs da bao
        tieu_de = [x for x in v.splitlines() if x.startswith(INTRO_TIEU_DE)]
        if len(tieu_de) < INTRO_SO_PHAN:
            loi.append("meta.intro '%s': can du %d tieu de '## ' (co %d)" % (lang, INTRO_SO_PHAN, len(tieu_de)))
        for i, dong in enumerate(v.splitlines(), 1):
            if dong.count("**") % 2:
                loi.append("meta.intro '%s' dong %d: '**' le (thieu dau dong dam)" % (lang, i))


def _gt_chu(v, w, loi):
    if not isinstance(v, str) or not v.strip():
        loi.append("%s: thieu/rong" % w)
    elif unicodedata.normalize("NFC", v) != v:
        loi.append("%s: khong o dang NFC" % w)
    elif v.count("**") % 2:
        loi.append("%s: '**' le (thieu dau dong dam)" % w)


def _check_gioi_thieu(gt, blocks, loi):
    """Chu SP sua tay: giao dien ve theo vi tri (the 01..04, 5 tinh nang, 4 buoc...) -> thieu khoa / sai so muc thi
    mat mot khung ma khong ai thay. buoc phai trung nhan meta.blocks: nguoi tra loi thay ten phan o day roi gap lai
    tren thanh tien do."""
    w0 = "meta.gioi_thieu"
    if not isinstance(gt, dict):
        loi.append("%s: phai la mapping vi/en/ko (%s)" % (w0, type(gt).__name__))
        return
    if not isinstance(gt.get("ko_draft"), bool):
        loi.append("%s: thieu ko_draft (true/false)" % w0)
    nhan_khoi = {lang: [_dict(b).get(lang) for b in _list(blocks)] for lang in LANGS}
    for lang in LANGS:
        g = gt.get(lang)
        wl = "%s.%s" % (w0, lang)
        if not isinstance(g, dict):
            loi.append("%s: thieu hoac khong phai mapping" % wl)
            continue
        for k in GT_CHU:
            _gt_chu(g.get(k), "%s.%s" % (wl, k), loi)
        the = g.get("the")
        if not isinstance(the, list) or len(the) != len(GT_THE):
            loi.append("%s.the: can %d the 01..%02d (co %s)" % (wl, len(GT_THE), len(GT_THE),
                                                                 len(the) if isinstance(the, list) else "khong"))
            continue
        for i, (t, (khoa, ds)) in enumerate(zip(the, GT_THE)):
            wt = "%s.the[%d]" % (wl, i)
            if not isinstance(t, dict):
                loi.append("%s: khong phai mapping" % wt)
                continue
            for k in khoa:
                _gt_chu(t.get(k), "%s.%s" % (wt, k), loi)
            if t.get("so") != "%02d" % (i + 1):
                loi.append("%s.so: phai la \"%02d\" (%r)" % (wt, i + 1, t.get("so")))
            for k, (so_muc, khoa_muc) in ds.items():
                muc = t.get(k)
                wk = "%s.%s" % (wt, k)
                if not isinstance(muc, list) or len(muc) != so_muc:
                    loi.append("%s: can %d muc (co %s)" % (wk, so_muc, len(muc) if isinstance(muc, list) else "khong"))
                    continue
                for j, m in enumerate(muc):
                    wm = "%s[%d]" % (wk, j)
                    if khoa_muc is None:
                        _gt_chu(m, wm, loi)
                        continue
                    if not isinstance(m, dict):
                        loi.append("%s: khong phai mapping" % wm)
                        continue
                    for km in khoa_muc:
                        if km != "icon":
                            _gt_chu(m.get(km), "%s.%s" % (wm, km), loi)
                        elif not isinstance(m.get("icon"), str) or m["icon"] not in GT_ICONS:
                            loi.append("%s.icon: la %r (bo icon: %s)" % (wm, m.get("icon"), ", ".join(GT_ICONS)))
                if k == "buoc" and muc != nhan_khoi[lang]:
                    loi.append("%s: khong khop nhan meta.blocks '%s' %s" % (wk, lang, nhan_khoi[lang]))


def _v_role_items(ri, ctx, loi):
    if not isinstance(ri, dict):
        loi.append("meta.role_items phai la mapping groups / director_groups / items (%r)" % (ri,))
        return
    groups = ri.get("groups")
    if not isinstance(groups, dict) or not groups:
        loi.append("meta.role_items.groups phai la mapping NHOM: [vai tro, ...] (%r)" % (groups,))
        groups = {}
    sach = {}
    for g, roles in groups.items():
        if not isinstance(g, str) or not _GROUP_RX.fullmatch(g):
            loi.append("meta.role_items.groups: nhom sai mau %r (can 2 chu hoa)" % (g,))
            continue
        if not isinstance(roles, list) or not roles:
            loi.append("meta.role_items.groups.%s phai la danh sach vai tro (%r)" % (g, roles))
            continue
        sach[g] = roles
        for r in roles:
            if r not in ctx["titles"]:
                loi.append("meta.role_items.groups.%s: vai tro la '%s'" % (g, r))
    ctx["groups"] = sach
    dg = ri.get("director_groups")
    if not isinstance(dg, list):
        loi.append("meta.role_items.director_groups phai la danh sach (%r)" % (dg,))
        dg = []
    for g in dg:
        if g not in sach:
            loi.append("meta.role_items.director_groups: nhom la %r" % (g,))
    items = ri.get("items")
    if not isinstance(items, list) or not items:
        loi.append("meta.role_items.items rong hoac khong phai danh sach")
        items = []
    ids = []
    for i, x in enumerate(items):
        if not isinstance(x, dict) or not isinstance(x.get("id"), str) or not _ITEM_RX.fullmatch(x["id"]):
            loi.append("meta.role_items.items[%d]: id phai dang XX-NN (%r)" % (i, x.get("id") if isinstance(x, dict)
                                                                              else x))
            continue
        ids.append(x["id"])
        _check_langs(x, "muc %s" % x["id"], loi)
        if x["id"][:2] not in sach:
            loi.append("muc %s: nhom %s khong co trong role_items.groups" % (x["id"], x["id"][:2]))
    for d in sorted({i for i in ids if ids.count(i) > 1}):
        loi.append("meta.role_items.items: id trung %s" % d)
    ctx["items"] = {x["id"]: x for x in items if isinstance(x, dict) and x.get("id") in ids}
    # Vai tro khong co nhom nao -> pick_list rong, B2..B4 bi bo ma nguoi do khong biet vi sao
    for t in ctx["titles"]:
        if not any(t in roles for roles in sach.values()):
            loi.append("meta.role_items: vai tro '%s' khong co nhom cau nao" % t)


def _v_questions(qs, ctx, loi):
    ids = []
    ctx["seen"] = {}
    for i, q in enumerate(qs):
        if not isinstance(q, dict):
            loi.append("questions[%d]: khong phai mapping" % i)
            continue
        w = "cau %s" % (q.get("id") or "#%d" % i)
        # tung cau mot luoi: mot cau go hong khong che mat loi cua cac cau sau
        _an_toan(loi, w, _v_question, q, w, ctx, loi, ids)
        if isinstance(q.get("id"), str):
            ctx["seen"].setdefault(q["id"], q)
    for d in sorted({i for i in ids if ids.count(i) > 1}, key=str):
        loi.append("id trung: %s" % d)


def _v_question(q, w, ctx, loi, ids):
    qid = q.get("id")
    if not qid:
        loi.append("%s: thieu id" % w)
    elif not isinstance(qid, str):
        # API luu cau tra loi theo id dang chuoi; id: 7 va id: "7" se thanh hai cau khac nhau
        loi.append("%s: id phai la chuoi (%r)" % (w, qid))
    else:
        if not _QID_RX.fullmatch(qid):
            loi.append("%s: id phai dang <KHOI><so>-<CHU HOA> vd A1-PHUT-NGAY (%r)" % (w, qid))
        elif qid[0] != q.get("block"):
            loi.append("%s: chu dau id khac block %r" % (w, q.get("block")))
        ids.append(qid)
    _check_langs(q, w, loi)
    if q.get("block") not in ctx["blocks"]:
        loi.append("%s: block la %r" % (w, q.get("block")))
    if q.get("product") not in ctx["products"]:
        loi.append("%s: product la %r" % (w, q.get("product")))
    t = q.get("type")
    if not isinstance(t, str) or t not in TYPES:
        loi.append("%s: type la %r" % (w, t))
        t = None
    roles = q.get("roles")
    if not isinstance(roles, list) or not roles:
        loi.append("%s: thieu roles" % w)
        roles = []
    for r in roles:
        if r != "*" and r not in ctx["titles"]:
            loi.append("%s: vai tro la '%s'" % (w, r))
    lv = q.get("levels")
    if not isinstance(lv, list) or not lv:
        loi.append("%s: thieu levels" % w)
        lv = []
    for x in lv:
        if x not in ctx["levels"]:
            loi.append("%s: level la '%s'" % (w, x))
    if "required" in q and not isinstance(q["required"], bool):
        loi.append("%s: required phai la true/false (%r)" % (w, q["required"]))
    if q.get("hint") is not None:
        _check_langs(q["hint"], "%s / hint" % w, loi)

    if t == "number":
        _check_langs(q.get("unit"), "%s / unit" % w, loi)
        mn, mx, st = q.get("min"), q.get("max"), q.get("step")
        if not (_so(mn) and _so(mx) and mn < mx):
            loi.append("%s: number can min < max la so (%r, %r)" % (w, mn, mx))
        if not (_so(st) and st > 0):
            loi.append("%s: number can step > 0 (%r)" % (w, st))
    elif t == "scale":
        mn, mx = q.get("min"), q.get("max")
        if not (_so_nguyen(mn) and _so_nguyen(mx) and mn < mx):
            loi.append("%s: scale can min < max la so nguyen (%r, %r)" % (w, mn, mx))
        _check_langs(q.get("min_label"), "%s / min_label" % w, loi)
        _check_langs(q.get("max_label"), "%s / max_label" % w, loi)
    elif t in TYPES_CO_OPTIONS:
        _check_options(q.get("options"), w, loi, exclusive=(t == "multi"))
    elif t == "pick_list":
        if q.get("items_for") not in ITEMS_FOR:
            loi.append("%s: items_for la %r (can mot trong %s)" % (w, q.get("items_for"), list(ITEMS_FOR)))
    elif t == "rank":
        mx = q.get("max")
        if not _so_duong(mx):
            loi.append("%s: rank can max la so nguyen > 0 (%r)" % (w, mx))
        mn = q.get("min")
        if mn is not None and not (_so_duong(mn) and (not _so_duong(mx) or mn <= mx)):
            loi.append("%s: rank min phai la so nguyen 1..max (%r)" % (w, mn))
        of = q.get("options_from")
        if of == FIXED:
            _check_options(q.get("options"), w, loi, note=True)
            if _so_duong(mx) and len(_list(q.get("options"))) < mx:
                loi.append("%s: rank co it lua chon hon max %d" % (w, mx))
        else:
            src = ctx["seen"].get(of) if isinstance(of, str) else None
            if not isinstance(src, dict) or src.get("type") != "pick_list":
                # nguon phai dung TRUOC: giao dien hoi lan luot, rank khong the lay muc tu cau chua hoi
                loi.append("%s: options_from la %r (can \"fixed\" hoac id cau pick_list dung truoc)" % (w, of))
            elif src.get("product") != q.get("product"):
                loi.append("%s: options_from %s khac san pham" % (w, of))
            if q.get("options"):
                loi.append("%s: rank lay muc tu %s thi khong khai options" % (w, of))
    if t != "rank" and q.get("options_from") is not None:
        loi.append("%s: options_from chi dung cho rank" % w)
    if t != "pick_list" and q.get("items_for") is not None:
        loi.append("%s: items_for chi dung cho pick_list" % w)
    if t not in ("rank", "number", "scale") and q.get("min") is not None:
        loi.append("%s: min chi dung cho number / scale / rank" % w)
    _check_cap(q.get("cap"), w, loi)
    if q.get("show_if") is not None:
        _check_show_if(q, t, w, ctx, loi)

    rf = q.get("repeat_for")
    co_mark = [lang for lang in LANGS if isinstance(q.get(lang), str) and ITEM_MARK in q[lang]]
    if rf is not None:
        src = ctx["seen"].get(rf) if isinstance(rf, str) else None
        if not isinstance(src, dict) or src.get("type") != "rank":
            loi.append("%s: repeat_for la %r (can id cau rank dung truoc)" % (w, rf))
        elif src.get("product") != q.get("product"):
            loi.append("%s: repeat_for %s khac san pham" % (w, rf))
        if t in ("rank", "pick_list"):
            # lap cau chon nhieu muc cho tung muc -> day chuyen xoa 3 tang, giao dien khong ve duoc
            loi.append("%s: repeat_for khong dung cho %s" % (w, t))
        for lang in LANGS:
            if lang not in co_mark:
                loi.append("%s: '%s' thieu %s (giao dien thay bang muc dang hoi)" % (w, lang, ITEM_MARK))
    elif co_mark:
        loi.append("%s: co %s nhung khong co repeat_for" % (w, ITEM_MARK))


def _check_cap(cap, w, loi):
    """cap khong bat buoc (thieu = []); co thi la list ma ROADMAP 7.10, khong trung. 6 (so) / "6" (thieu so 0) la loi:
    bao cao gom theo dung chuoi ma."""
    if cap is None:
        return
    if not isinstance(cap, list):
        loi.append("%s: cap phai la danh sach ma \"01\"..\"13\" (%r)" % (w, cap))
        return
    for c in cap:
        if not isinstance(c, str) or c not in CAPS:
            loi.append("%s: cap la %r (can \"01\"..\"13\")" % (w, c))
    if len(set(map(str, cap))) != len(cap):
        loi.append("%s: cap trung ma" % w)


def _check_show_if(q, t, w, ctx, loi):
    """show_if: {question: <id cau choice/multi DUNG TRUOC, cung san pham>, in: [<id lua chon co that>, ...]}.
    Nguon dung truoc: giao dien hoi lan luot, cau an phai biet dieu kien luc toi no. Nguon khong duoc repeat_for (tra
    loi theo tung muc -> khong co mot gia tri de so)."""
    si = q.get("show_if")
    if not isinstance(si, dict) or set(si) != {"question", "in"}:
        loi.append("%s: show_if can dung hai khoa question / in (%r)" % (w, si))
        return
    if t is not None and t not in TYPES_DUOC_AN:
        loi.append("%s: show_if khong dung cho %s" % (w, t))
    if q.get("repeat_for") is not None:
        loi.append("%s: show_if khong dung chung voi repeat_for" % w)
    src_id = si.get("question")
    src = ctx["seen"].get(src_id) if isinstance(src_id, str) else None
    if not isinstance(src, dict) or src.get("type") not in TYPES_NGUON_AN or src.get("repeat_for") is not None:
        loi.append("%s: show_if.question la %r (can id cau choice / multi dung truoc, khong repeat_for)" % (w, src_id))
        return
    if src.get("product") != q.get("product"):
        loi.append("%s: show_if.question %s khac san pham" % (w, src_id))
    vao = si.get("in")
    if not isinstance(vao, list) or not vao:
        loi.append("%s: show_if.in phai la danh sach id lua chon khong rong (%r)" % (w, vao))
        return
    oids = [o.get("id") for o in _list(src.get("options")) if isinstance(o, dict)]
    for x in vao:
        if not isinstance(x, str) or x not in oids:
            loi.append("%s: show_if.in co %r khong phai lua chon cua %s" % (w, x, src_id))
    if len(set(map(str, vao))) != len(vao):
        loi.append("%s: show_if.in trung" % w)


def _check_options(opts, where, loi, note=False, exclusive=False):
    if not isinstance(opts, list) or not opts:
        loi.append("%s: thieu options" % where)
        return
    oids = []
    nhan = {lang: {} for lang in LANGS}
    for j, o in enumerate(opts):
        if not isinstance(o, dict) or not o.get("id"):
            loi.append("%s: lua chon #%d thieu id" % (where, j))
            continue
        if not isinstance(o["id"], str):
            loi.append("%s: lua chon #%d id phai la chuoi (%r)" % (where, j, o["id"]))
            continue
        if not _OID_RX.fullmatch(o["id"]):
            loi.append("%s: lua chon id phai la A-Z, a-z, 0-9, '_' (%r)" % (where, o["id"]))
        oids.append(o["id"])
        _check_langs(o, "%s / lua chon %s" % (where, o["id"]), loi)
        if "value" in o and o["value"] is not None and not _so(o["value"]):
            loi.append("%s / lua chon %s: value phai la so hoac null (%r)" % (where, o["id"], o["value"]))
        if note and o.get("note") is not None:
            _check_langs(o["note"], "%s / lua chon %s / note" % (where, o["id"]), loi)
        if "exclusive" in o:
            # choice da chon mot; rank lam exclusive thi thu tu xep vo nghia -> chi multi
            if not exclusive:
                loi.append("%s / lua chon %s: exclusive chi dung cho multi" % (where, o["id"]))
            elif not isinstance(o["exclusive"], bool):
                loi.append("%s / lua chon %s: exclusive phai la true/false (%r)" % (where, o["id"], o["exclusive"]))
        # hai lua chon cung nhan: nguoi tra loi khong phan biet duoc, thong ke chia doi mot y
        for lang in LANGS:
            v = o.get(lang)
            if isinstance(v, str) and v.strip():
                k = unicodedata.normalize("NFC", v).strip().casefold()
                if k in nhan[lang]:
                    loi.append("%s: lua chon %s va %s cung nhan %s '%s'" % (where, nhan[lang][k], o["id"], lang, v))
                else:
                    nhan[lang][k] = o["id"]
    for d in sorted({i for i in oids if oids.count(i) > 1}, key=str):
        loi.append("%s: lua chon trung id %s" % (where, d))
    cf = [i.casefold() for i in oids]
    for d in sorted({i for i in oids if cf.count(i.casefold()) > 1 and oids.count(i) == 1}, key=str):
        loi.append("%s: lua chon id trung khac hoa thuong %s" % (where, d))


def _check_doc(items, groups, doc_codes):
    """role_items phai co DU cac ma trong tai lieu vai tro (vi dung la cau nguoi dung se chon), dung nhom."""
    loi = []
    for pre, codes in sorted(doc_codes.items()):
        if pre not in groups:
            loi.append("meta.role_items.groups thieu nhom %s" % pre)
        for c in codes:
            if c not in items:
                loi.append("role_items thieu %s" % c)
        for c in sorted(i for i in items if i[:2] == pre and i not in codes):
            loi.append("role_items co %s nhung tai lieu vai tro khong co" % c)
    return loi


def _check_combos(data, ctx):
    loi = []
    qmap = _qmap(data)
    active = set(active_products(data))
    for p in ctx["products"]:
        if not any(isinstance(q, dict) and q.get("product") == p for q in _list(data.get("questions"))):
            if p in active:
                loi.append("san pham %s dang active nhung khong co cau nao" % p)
            continue
        for t in ctx["titles"]:
            for lv in ctx["levels"]:
                qs = questions_for(data, t, lv, p)
                ids = {q.get("id") for q in qs}
                n, giay = count_for(t, lv, p, data)
                w = "%s / %s / %s" % (p, t, lv)
                if n < 1:
                    loi.append("%s: khong co cau nao" % w)
                if n > MAX_CAU:
                    loi.append("%s: %d cau > %d" % (w, n, MAX_CAU))
                if giay > MAX_GIAY:
                    loi.append("%s: %d s > %d s" % (w, giay, MAX_GIAY))
                for q in qs:
                    # nguon khong hien voi nguoi nay -> cau phu thuoc khong bao gio tra loi duoc
                    si = q.get("show_if")
                    for k, src in (("repeat_for", q.get("repeat_for")), ("options_from", q.get("options_from")),
                                   ("show_if", si.get("question") if isinstance(si, dict) else None)):
                        if isinstance(src, str) and src in qmap and src not in ids:
                            loi.append("%s: %s %s tro toi %s khong hien" % (w, q.get("id"), k, src))
                    if q.get("type") == "pick_list" and not items_for(data, t, lv):
                        loi.append("%s: %s khong co muc nao" % (w, q.get("id")))
    return loi
