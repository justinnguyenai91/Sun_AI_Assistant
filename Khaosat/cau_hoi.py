# -*- coding: utf-8 -*-
"""Nap va kiem bo cau hoi khao sat (B44).

  load(path=None)                  -> dict tu cau-hoi.yaml (yaml.safe_load)
  validate(data, doc_codes=None)   -> list loi (rong = dat), khong bao gio nem; doc_codes tu codes_from_doc()
  check_raw(text)                  -> list loi cua van ban YAML (YAML hong, anchor/alias, khoa trung)
  count_for(job_title, level, product, data=None) -> (so cau, so giay) nguoi do phai tra loi
  danh_sach(data, job_title, level, product, lang) -> cau hien cho nguoi do, khoi 2 -> 1 -> 4, nhan dung ngon ngu;
                                     cau need3 kem "prompt" (loi dan meta.answer_types.need3.prompt)
  codes_from_doc(path=None)        -> {"SX": ["SX-01", ...], ...} doc tu docs/cau-hoi-theo-vai-tro.md

Luat loc (B45/B46 phai dung dung luat nay, vi gioi han 25 cau / 600 s duoc kiem theo no):
  mot cau hien voi (job_title, level) khi
    (job_title trong roles HOAC "*" trong roles) VA level trong levels
    HOAC level == Director VA (job_title trong roles_director HOAC "*" trong roles_director).
  repeat_for: top3 -> hoi lai cho tung cau trong 3 cau da chon o cau pick3 -> tinh 3 cau, 3 x seconds.
"""
import os
import re
import unicodedata

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
YAML_PATH = os.path.join(HERE, "cau-hoi.yaml")
DOC_PATH = os.path.join(os.path.dirname(HERE), "docs", "cau-hoi-theo-vai-tro.md")

LANGS = ("vi", "en", "ko")
DIRECTOR = "Director"
MAX_CAU = 25
MAX_GIAY = 600
REPEAT = {"top3": 3}
# Khoi 3 co trong ban thiet ke khao sat chung nhung khong hoi cho chatbox_ai; de lot vao thi nguoi dung
# gap cau khong lien quan va vuot 10 phut
KHOI_CAM = (3,)
TYPES_CO_OPTIONS = ("choice", "current_state")
# pick3 khong co options co dinh; B45 phai biet lay lua chon tu dau, thieu thi form rong
OPTIONS_FROM = ("need3_da_hien",)

_CODE_RX = re.compile(r"^\| ([A-Z]{2}-\d{2}) \|", re.M)
_SOURCE_RX = re.compile(r"^[A-Z]{2}-\d{2}$")
# id cau / lua chon la khoa luu tru cua B46: gioi han ky tu de dau ngoac kep sot, dau cach, chu co dau
# khong lot vao khoa (dung fullmatch: "$" cua re con khop truoc "\n" cuoi)
_QID_RX = re.compile(r"K[124]-[A-Z0-9-]+")
_OID_RX = re.compile(r"[a-z0-9_]+")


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


def _ids(items):
    return [x.get("id") for x in items or [] if isinstance(x, dict)]


def _list(x):
    # go nham chuoi thay danh sach thi "in" thanh tim chuoi con -> coi nhu rong (validate da bao loi)
    return x if isinstance(x, list) else []


def visible(q, job_title, level):
    roles = _list(q.get("roles"))
    if (job_title in roles or "*" in roles) and level in _list(q.get("levels")):
        return True
    rd = _list(q.get("roles_director"))
    return level == DIRECTOR and (job_title in rd or "*" in rd)


def questions_for(data, job_title, level, product):
    return [q for q in data.get("questions") or []
            if isinstance(q, dict) and q.get("product") == product and visible(q, job_title, level)]


def _cost(data, q):
    types = (data.get("meta") or {}).get("answer_types") or {}
    t, rf = q.get("type"), q.get("repeat_for")
    spec = types.get(t) if isinstance(t, str) and isinstance(types, dict) else None
    sec = spec.get("seconds") if isinstance(spec, dict) else 0
    if not _so_duong(sec):
        sec = 0
    k = REPEAT.get(rf, 1) if isinstance(rf, str) else 1
    return k, k * sec


def _so_duong(x):
    # bool la con cua int trong Python: "seconds: true" se thanh 1 s neu khong loai rieng
    return isinstance(x, int) and not isinstance(x, bool) and x > 0


def count_for(job_title, level, product="chatbox_ai", data=None):
    if data is None:
        data = load()
    n = giay = 0
    for q in questions_for(data, job_title, level, product):
        k, s = _cost(data, q)
        n += k
        giay += s
    return n, giay


# Khoi 1 hoi lai tung cau trong top3 chon o khoi 2 -> khoi 2 phai di truoc; khoi la (neu co) xep cuoi
THU_TU_KHOI = (2, 1, 4)


def _nhan(obj, lang):
    return {"id": obj["id"], "label": obj.get(lang)}


def danh_sach(data, job_title, level, product, lang):
    """Cau hien cho mot nguoi (B45 GET /cau-hoi), dung luat visible(), sap khoi 2 -> 1 -> 4, trong khoi giu thu tu
    YAML (sorted on dinh). Nhan chi o ngon ngu `lang`; need3 lay options chung o meta.answer_types.need3 vi tung cau
    need3 khong khai options rieng."""
    types = (data.get("meta") or {}).get("answer_types") or {}
    need3 = [_nhan(o, lang) for o in (types.get("need3") or {}).get("options") or []]
    prompt = ((types.get("need3") or {}).get("prompt") or {}).get(lang)
    qs = questions_for(data, job_title, level, product)
    qs = sorted(qs, key=lambda q: THU_TU_KHOI.index(q["block"]) if q.get("block") in THU_TU_KHOI
                else len(THU_TU_KHOI))
    out = []
    for q in qs:
        t = q.get("type")
        opts = need3 if t == "need3" else [_nhan(o, lang) for o in q.get("options") or []]
        out.append({
            "id": q["id"],
            "block": q.get("block"),
            "type": t,
            "text": q.get(lang),
            # loi dan chung cua need3 (B44b); cau khac None
            "prompt": prompt if t == "need3" else None,
            "source": q.get("source"),
            "options": opts,
            "repeat_for": q.get("repeat_for"),
            "options_from": q.get("options_from"),
            "multi": bool(q.get("multi", False)),
            "required": q.get("required", True) is not False,
        })
    return out


def _check_langs(obj, where, loi):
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


def _check_labels(items, where, loi):
    if not isinstance(items, list) or not items:
        loi.append("meta.%s: rong hoac khong phai danh sach" % where)
        return []
    ids = []
    for i, x in enumerate(items):
        if not isinstance(x, dict) or not x.get("id"):
            loi.append("meta.%s[%d]: thieu id" % (where, i))
            continue
        # khoi dung so (1, 2, 4), con lai la chuoi; list/dict lam id se lam hong so trung ben duoi
        if isinstance(x["id"], bool) or not isinstance(x["id"], (str, int)):
            loi.append("meta.%s[%d]: id phai la chuoi hoac so (%r)" % (where, i, x["id"]))
            continue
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
    ctx = {"products": [], "levels": [], "titles": [], "blocks": [], "types": {}, "source_roles": {}}
    _an_toan(loi, "meta", _v_meta, data["meta"], ctx, loi)
    qs = data.get("questions")
    if not isinstance(qs, list) or not qs:
        return loi + ["questions rong"]
    _an_toan(loi, "questions", _v_questions, qs, ctx, loi)
    if doc_codes is not None:
        r = _an_toan(loi, "doi chieu tai lieu vai tro", _check_doc, qs, doc_codes, ctx["source_roles"])
        loi += r or []
    r = _an_toan(loi, "dem so cau / giay", _check_combos, data, ctx["titles"], ctx["levels"], ctx["products"])
    loi += r or []
    return loi


def _v_meta(meta, ctx, loi):
    langs = meta.get("langs")
    if not isinstance(langs, list) or langs != list(LANGS):
        loi.append("meta.langs phai la %s" % list(LANGS))
    ctx["products"] = _check_labels(meta.get("products"), "products", loi)
    ctx["levels"] = _check_labels(meta.get("levels"), "levels", loi)
    _check_labels(meta.get("factories"), "factories", loi)
    ctx["titles"] = titles = _check_labels(meta.get("job_titles"), "job_titles", loi)
    ctx["blocks"] = _check_labels(meta.get("blocks"), "blocks", loi)
    if DIRECTOR not in ctx["levels"]:
        loi.append("meta.levels thieu %s (luat loc GD dua vao no)" % DIRECTOR)
    for b in ctx["blocks"]:
        if b in KHOI_CAM:
            loi.append("meta.blocks: co khoi %s" % b)

    types = meta.get("answer_types")
    if not isinstance(types, dict) or not types:
        loi.append("meta.answer_types rong hoac khong phai mapping")
        types = {}
    ctx["types"] = types
    for t, spec in types.items():
        if not isinstance(spec, dict) or not _so_duong(spec.get("seconds")):
            loi.append("meta.answer_types.%s: seconds phai la so nguyen > 0" % t)
    need3 = types.get("need3")
    _check_options(need3.get("options") if isinstance(need3, dict) else None, "meta.answer_types.need3", loi)
    # Thieu loi dan thi cau need3 hien tran "Ca nay chuyen CA01 ra bao nhieu?" — nguoi tra loi tuong Sun dang hoi
    # ho va tra loi con so thay vi danh gia co can hay khong
    if isinstance(need3, dict):
        pr = need3.get("prompt")
        if not isinstance(pr, dict):
            loi.append("meta.answer_types.need3: thieu prompt (vi/en/ko)")
        else:
            _check_langs(pr, "meta.answer_types.need3.prompt", loi)

    sr = meta.get("source_roles")
    if not isinstance(sr, dict):
        loi.append("meta.source_roles phai la mapping NHOM: [vai tro, ...] (%r)" % (sr,))
        sr = {}
    sach = {}
    for pre, rs in sr.items():
        if not isinstance(rs, list):
            loi.append("meta.source_roles.%s phai la danh sach (%r)" % (pre, rs))
            continue
        sach[pre] = rs
        for r in rs:
            if r not in titles:
                loi.append("meta.source_roles.%s: vai tro la '%s'" % (pre, r))
    ctx["source_roles"] = sach


def _v_questions(qs, ctx, loi):
    ids = []
    sources = []
    for i, q in enumerate(qs):
        if not isinstance(q, dict):
            loi.append("questions[%d]: khong phai mapping" % i)
            continue
        w = "cau %s" % (q.get("id") or "#%d" % i)
        # tung cau mot luoi: mot cau go hong khong che mat loi cua cac cau sau
        _an_toan(loi, w, _v_question, q, i, w, ctx, loi, ids, sources)
    for d in sorted({i for i in ids if ids.count(i) > 1}, key=str):
        loi.append("id trung: %s" % d)
    for d in sorted({s for s in sources if sources.count(s) > 1}):
        loi.append("source trung: %s" % d)


def _v_question(q, i, w, ctx, loi, ids, sources):
    types, titles, levels = ctx["types"], ctx["titles"], ctx["levels"]
    qid = q.get("id")
    if not qid:
        loi.append("%s: thieu id" % w)
    elif not isinstance(qid, str):
        # B46 luu cau tra loi theo id dang chuoi; id: 7 va id: "7" se thanh hai cau khac nhau
        loi.append("%s: id phai la chuoi (%r)" % (w, qid))
    else:
        if not _QID_RX.fullmatch(qid):
            loi.append("%s: id phai dang K1-/K2-/K4- + chu hoa, so, '-' (%r)" % (w, qid))
        ids.append(qid)
    _check_langs(q, w, loi)
    if q.get("block") in KHOI_CAM:
        loi.append("%s: thuoc khoi %s (khong hoi cho chatbox_ai)" % (w, q.get("block")))
    elif q.get("block") not in ctx["blocks"]:
        loi.append("%s: block la %r" % (w, q.get("block")))
    if q.get("product") not in ctx["products"]:
        loi.append("%s: product la %r" % (w, q.get("product")))
    t = q.get("type")
    if not isinstance(t, str) or t not in types:
        loi.append("%s: type la %r" % (w, t))
        t = None
    if t == "pick3" and q.get("options_from") not in OPTIONS_FROM:
        loi.append("%s: options_from la %r (can mot trong %s)" % (w, q.get("options_from"), list(OPTIONS_FROM)))
    roles = q.get("roles")
    if not isinstance(roles, list) or not roles:
        loi.append("%s: thieu roles" % w)
        roles = []
    rd = q.get("roles_director")
    if rd is not None and not isinstance(rd, list):
        # roles_director: "*" (quen ngoac vuong) thi visible() coi la rong -> Director mat cau ma khong ai biet
        loi.append("%s: roles_director phai la danh sach (%r)" % (w, rd))
        rd = []
    for r in roles + (rd or []):
        if r != "*" and r not in titles:
            loi.append("%s: vai tro la '%s'" % (w, r))
    lv = q.get("levels")
    if not isinstance(lv, list) or not lv:
        loi.append("%s: thieu levels" % w)
        lv = []
    for x in lv:
        if x not in levels:
            loi.append("%s: level la '%s'" % (w, x))
    if q.get("repeat_for") is not None:
        if not isinstance(q["repeat_for"], str) or q["repeat_for"] not in REPEAT:
            loi.append("%s: repeat_for la %r" % (w, q["repeat_for"]))
        if t != "current_state":
            loi.append("%s: repeat_for chi dung cho current_state" % w)
    if t in TYPES_CO_OPTIONS:
        _check_options(q.get("options"), w, loi)
    if t == "need3":
        src = q.get("source")
        if not isinstance(src, str) or not _SOURCE_RX.fullmatch(src):
            loi.append("%s: need3 thieu source dang XX-NN" % w)
        else:
            sources.append(src)


def _check_options(opts, where, loi):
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
            loi.append("%s: lua chon id phai la a-z, 0-9, '_' (%r)" % (where, o["id"]))
        oids.append(o["id"])
        _check_langs(o, "%s / lua chon %s" % (where, o["id"]), loi)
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


def _check_doc(qs, doc_codes, source_roles):
    """Khoi 2 cua moi vai tro phai co DU cac ma trong tai lieu vai tro, gan dung vai tro."""
    loi = []
    if not isinstance(source_roles, dict):
        source_roles = {}
    need = [q for q in qs if isinstance(q, dict) and q.get("type") == "need3"
            and isinstance(q.get("source"), str)]
    for pre, codes in sorted(doc_codes.items()):
        want_roles = source_roles.get(pre)
        if not isinstance(want_roles, list) or not want_roles:
            loi.append("meta.source_roles thieu nhom %s" % pre)
            continue
        got = {q["source"]: q for q in need if q["source"].startswith(pre + "-")}
        for c in codes:
            if c not in got:
                loi.append("khoi 2 thieu %s" % c)
            else:
                thieu = [r for r in want_roles if r not in _list(got[c].get("roles"))]
                if thieu:
                    loi.append("%s: thieu vai tro %s" % (c, ", ".join(thieu)))
        for c in sorted(set(got) - set(codes)):
            loi.append("khoi 2 co %s nhung tai lieu vai tro khong co" % c)
    for q in need:
        pre = q["source"][:2]
        if pre and pre not in doc_codes:
            loi.append("cau %s: nhom %s khong co trong tai lieu vai tro" % (q.get("id"), pre))
    return loi


def _check_combos(data, titles, levels, products):
    loi = []
    for p in products:
        for t in titles:
            for lv in levels:
                qs = questions_for(data, t, lv, p)
                n, giay = count_for(t, lv, p, data)
                w = "%s / %s / %s" % (p, t, lv)
                if n < 1:
                    loi.append("%s: khong co cau nao" % w)
                if n > MAX_CAU:
                    loi.append("%s: %d cau > %d" % (w, n, MAX_CAU))
                if giay > MAX_GIAY:
                    loi.append("%s: %d s > %d s" % (w, giay, MAX_GIAY))
                # current_state lap theo 3 cau chon o pick3: thieu pick3 hay duoi 3 cau need3 thi khong co gi de lap
                n_need = sum(1 for q in qs if q.get("type") == "need3")
                n_pick = sum(1 for q in qs if q.get("type") == "pick3")
                if n_pick and n_need < 3:
                    loi.append("%s: co pick3 nhung chi %d cau need3" % (w, n_need))
                if n_pick > 1:
                    loi.append("%s: %d cau pick3" % (w, n_pick))
                if any(q.get("repeat_for") == "top3" for q in qs) and not n_pick:
                    loi.append("%s: co cau repeat_for top3 nhung khong co pick3" % w)
    return loi
