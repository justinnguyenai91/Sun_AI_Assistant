# -*- coding: utf-8 -*-
"""B44 — bo cau hoi khao sat Khaosat/cau-hoi.yaml.

1. File that: nap duoc (yaml.safe_load), khong anchor/alias, validate() khong loi; in bang 36 to hop
   (job_title x level) so cau / so giay cho chatbox_ai, moi to hop 1..25 cau va <= 600 s.
2. Khoi 2 khop DU 70 ma doc tu docs/cau-hoi-theo-vai-tro.md (SX 12, KH 12, MH 12, QA 12, BT 10, KO 6, GD 6).
3. Dot bien trong bo nho (deepcopy, khong ghi file): trung id, thieu ko, en rong, role la, level la, khoi 3,
   26 cau, 601 s, mat SX-05, thieu ko_draft, anchor/alias -> deu phai bi bat, dung loi.
Ban nhap tieng Han (ko_draft: true) chi dem va in, khong lam hong.

Khong Docker, khong mang, khong ghi file. Chay: python tests/test_khaosat_yaml.py (tu thu muc Backend).
"""
import copy
import io
import os
import sys

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(BACKEND)
sys.path.insert(0, ROOT)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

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
PRODUCT = "chatbox_ai"
TITLES = [x["id"] for x in DATA["meta"]["job_titles"]]
LEVELS = [x["id"] for x in DATA["meta"]["levels"]]

# ============================================================================ 1. file that
check("nap duoc thanh dict", isinstance(DATA, dict) and isinstance(DATA.get("questions"), list))
check("khong anchor/alias: %s" % ch.check_raw(RAW), ch.check_raw(RAW) == [])
_loi = ch.validate(DATA, DOC)
for _x in _loi[:20]:
    print("  loi that:", _x)
check("file that: validate 0 loi (co %d)" % len(_loi), _loi == [])
check("9 job_titles", len(TITLES) == 9 and "IT/MES Admin" in TITLES and "Plant Manager" in TITLES)
check("4 levels", LEVELS == ["Staff", "Supervisor", "Manager", "Director"])
check("factories TMS/DJVN", [x["id"] for x in DATA["meta"]["factories"]] == ["TMS", "DJVN"])
_sec = {t: v["seconds"] for t, v in DATA["meta"]["answer_types"].items()}
check("seconds theo ke hoach %s" % _sec,
      _sec == {"need3": 10, "pick3": 40, "scale5": 10, "choice": 15, "text": 45, "current_state": 40})
check("khong co khoi 3", all(q.get("block") != 3 for q in DATA["questions"])
      and all(b["id"] != 3 for b in DATA["meta"]["blocks"]))

print("\n%-22s %-11s %5s %6s" % ("job_title", "level", "cau", "giay"))
_nang = (0, 0, "")
for t in TITLES:
    for lv in LEVELS:
        c, s = ch.count_for(t, lv, PRODUCT, DATA)
        print("%-22s %-11s %5d %6d" % (t, lv, c, s))
        check("%s/%s: 1..25 cau (%d)" % (t, lv, c), 1 <= c <= 25)
        check("%s/%s: <= 600 s (%d)" % (t, lv, s), s <= 600)
        if (s, c) > _nang[:2]:
            _nang = (s, c, "%s/%s" % (t, lv))
print("Nang nhat: %s — %d cau, %d s\n" % (_nang[2], _nang[1], _nang[0]))

# repeat_for top3 tinh 3 cau / 120 s
_ks = [q for q in DATA["questions"] if q.get("repeat_for") == "top3"]
check("mot cau repeat_for top3, current_state", len(_ks) == 1 and _ks[0]["type"] == "current_state")
# B49b (chu SP 28/09, mac dinh c): IT/MES Admin moi cap thay GD nhu Plant Manager -> 6 GD + K2-TOP3 + K2-THEM +
# K1-CACH-LAY (x3) + K1-THOI-GIAN + 3 khoi 4 = 15 cau, 355 s
_IT = sorted(["K2-GD-0%d" % i for i in range(1, 7)] + ["K2-TOP3", "K2-THEM", "K1-CACH-LAY", "K1-THOI-GIAN",
                                                       "K4-AI-LAM", "K4-GOP-Y", "K4-LO-NGAI"])
for _lv in LEVELS:
    _ids = sorted(q["id"] for q in ch.questions_for(DATA, "IT/MES Admin", _lv, PRODUCT))
    check("B49b IT/MES Admin %s: dung bo GD + TOP3/THEM/CACH-LAY + chung (%s)" % (_lv, _ids), _ids == _IT)
    check("B49b IT/MES Admin %s: 15 cau, 355 s (%s)" % (_lv, ch.count_for("IT/MES Admin", _lv, PRODUCT, DATA)),
          ch.count_for("IT/MES Admin", _lv, PRODUCT, DATA) == (15, 355))
_dir = {q["source"] for q in ch.questions_for(DATA, "Line Leader", "Director", PRODUCT) if q.get("source")}
check("Line Leader cap Director thay du 6 cau GD (%s)" % sorted(_dir), _dir == set(DOC["GD"]))
_wk = {q["source"] for q in ch.questions_for(DATA, "Warehouse Keeper", "Director", PRODUCT) if q.get("source")}
check("KO khong hoi cap Director", not any(s.startswith("KO-") for s in _wk))
_pm = {q["source"][:2] for q in ch.questions_for(DATA, "Plant Manager", "Staff", PRODUCT) if q.get("source")}
check("Plant Manager cap Staff thay GD", _pm == {"GD"})

# khong con tu ky thuat trong loi nguoi dung
_bad = [q["id"] for q in DATA["questions"]
        if any(w in q["vi"].lower() for w in ("graph", "cạnh", "n1", "n15", "n16", "e3"))]
check("khong con graph/canh/N1 trong vi: %s" % _bad, _bad == [])

# ============================================================================ 2. khop 70 ma tai lieu
_dem = {k: len(v) for k, v in DOC.items()}
check("tai lieu: SX12 KH12 MH12 QA12 BT10 KO6 GD6 (%s)" % _dem,
      _dem == {"SX": 12, "KH": 12, "MH": 12, "QA": 12, "BT": 10, "KO": 6, "GD": 6})
_src = sorted(q["source"] for q in DATA["questions"] if q.get("type") == "need3")
check("khoi 2 = dung 70 ma tai lieu", _src == sorted(c for v in DOC.values() for c in v) and len(_src) == 70)
_sr = DATA["meta"]["source_roles"]
for _pre, _codes in DOC.items():
    for _c in _codes:
        _q = [q for q in DATA["questions"] if q.get("source") == _c]
        check("%s gan dung vai tro %s" % (_c, _sr.get(_pre)),
              len(_q) == 1 and set(_sr.get(_pre) or ["?"]) <= set(_q[0]["roles"]))


# ============================================================================ 3. dot bien
def _q(d, qid):
    return next(q for q in d["questions"] if q["id"] == qid)


def _bat(ten, sua, can, raw=None):
    """Sua ban sao; loi phai chua chuoi `can`."""
    d = copy.deepcopy(DATA)
    sua(d)
    loi = ch.validate(d, DOC)
    trung = [x for x in loi if can in x]
    check("dot bien %s: bat duoc '%s' (loi: %s)" % (ten, can, loi[:4]), bool(trung))


_bat("trung id", lambda d: _q(d, "K2-SX-02").update(id="K2-SX-01"), "id trung: K2-SX-01")
_bat("thieu ko", lambda d: _q(d, "K2-KH-03").pop("ko"), "cau K2-KH-03: thieu/rong 'ko'")
_bat("en rong", lambda d: _q(d, "K4-GOP-Y").update(en="  "), "cau K4-GOP-Y: thieu/rong 'en'")
_bat("ko lua chon rong", lambda d: _q(d, "K4-LO-NGAI")["options"][0].update(ko=""),
     "lua chon sai_so: thieu/rong 'ko'")
_bat("thieu ko_draft", lambda d: _q(d, "K2-MH-01").pop("ko_draft"), "cau K2-MH-01: thieu ko_draft")
_bat("role la", lambda d: _q(d, "K2-QA-01")["roles"].append("Chef"), "cau K2-QA-01: vai tro la 'Chef'")
_bat("level la", lambda d: _q(d, "K2-BT-01")["levels"].append("CEO"), "cau K2-BT-01: level la 'CEO'")
_bat("co khoi 3", lambda d: _q(d, "K4-GOP-Y").update(block=3), "cau K4-GOP-Y: thuoc khoi 3")
_bat("meta co khoi 3", lambda d: d["meta"]["blocks"].append(
    {"id": 3, "vi": "x", "en": "x", "ko": "x", "ko_draft": True}), "meta.blocks: co khoi 3")
_bat("product la", lambda d: _q(d, "K2-KO-01").update(product="mes"), "cau K2-KO-01: product la 'mes'")
_bat("mat SX-05", lambda d: d["questions"].remove(_q(d, "K2-SX-05")), "khoi 2 thieu SX-05")
_bat("SX-05 mat vai tro", lambda d: _q(d, "K2-SX-05")["roles"].remove("Production Supervisor"),
     "SX-05: thieu vai tro Production Supervisor")
_bat("ma khong co trong tai lieu", lambda d: _q(d, "K2-SX-12").update(source="SX-13"),
     "khoi 2 co SX-13 nhung tai lieu vai tro khong co")


def _them(d, k, typ, role="Line Leader", level="Staff"):
    for i in range(k):
        d["questions"].append({"id": "K4-X-%s-%d" % (typ.upper(), i), "block": 4, "product": PRODUCT, "type": typ,
                               "roles": [role], "levels": [level], "vi": "x", "en": "x", "ko": "x",
                               "ko_draft": True})


# Line Leader/Staff = 21 cau 415 s -> +5 scale5 = 26 cau 465 s: chi loi so cau
_bat("26 cau", lambda d: _them(d, 5, "scale5"), "Line Leader / Staff: 26 cau > 25")


def _601(d):
    d["meta"]["answer_types"]["dai"] = {"seconds": 186}
    _them(d, 1, "dai")


_bat("601 s", _601, "Line Leader / Staff: 601 s > 600 s")
_d = copy.deepcopy(DATA)
_601(_d)
check("601 s: khong bao nham so cau", not any("cau >" in x for x in ch.validate(_d, DOC)))
_d = copy.deepcopy(DATA)
_d["meta"]["answer_types"]["dai"] = {"seconds": 185}
_them(_d, 1, "dai")
check("600 s dung bien: khong loi", ch.validate(_d, DOC) == [])
_d = copy.deepcopy(DATA)
_them(_d, 4, "scale5")
check("25 cau dung bien: khong loi", ch.validate(_d, DOC) == [])
# B49b: IT/MES Admin co them GD -> bo ca "IT/MES Admin" khoi roles moi dung lai to hop 0 cau
_bat("to hop 0 cau", lambda d: [q["roles"].remove(r) for q in d["questions"] for r in ("*", "IT/MES Admin")
                                if r in q["roles"] and (r != "*" or q["roles"] == ["*"])],
     "IT/MES Admin / Staff: khong co cau nao")
_bat("repeat_for khong pick3", lambda d: d["questions"].remove(_q(d, "K2-TOP3")),
     "co cau repeat_for top3 nhung khong co pick3")
_bat("khong phai mapping", lambda d: d.clear(), "thieu meta")

# B44b(1): loi dan need3 — du 3 ngon ngu, ko la ban nhap
_pr = DATA["meta"]["answer_types"]["need3"].get("prompt") or {}
check("need3.prompt vi/en dung ke hoach (%s)" % _pr,
      _pr.get("vi") == "Anh/chị có cần hỏi Sun câu này không?" and _pr.get("en") == "Would you ask Sun this question?")
check("need3.prompt co ko, ko_draft true", bool((_pr.get("ko") or "").strip()) and _pr.get("ko_draft") is True)
_bat("need3 mat prompt", lambda d: d["meta"]["answer_types"]["need3"].pop("prompt"),
     "meta.answer_types.need3: thieu prompt")
_bat("need3.prompt thieu ko", lambda d: d["meta"]["answer_types"]["need3"]["prompt"].pop("ko"),
     "meta.answer_types.need3.prompt: thieu/rong 'ko'")
_bat("need3.prompt en rong", lambda d: d["meta"]["answer_types"]["need3"]["prompt"].update(en=" "),
     "meta.answer_types.need3.prompt: thieu/rong 'en'")
_bat("need3.prompt la chuoi", lambda d: d["meta"]["answer_types"]["need3"].update(prompt="Cần không?"),
     "meta.answer_types.need3: thieu prompt")
_bat("need3.prompt thieu ko_draft", lambda d: d["meta"]["answer_types"]["need3"]["prompt"].pop("ko_draft"),
     "meta.answer_types.need3.prompt: thieu ko_draft")

# B46 tester vong 1 — pha need3.prompt: kieu la, validate khong nem, danh_sach khong nem
for _ten, _gt in (("None", None), ("list", ["vi"]), ("so", 3), ("dict rong", {})):
    _d = copy.deepcopy(DATA)
    _d["meta"]["answer_types"]["need3"]["prompt"] = _gt
    try:
        _l = ch.validate(_d, DOC)
        check("B46 pha: need3.prompt=%s -> validate bao loi prompt (%s)" % (_ten, _l[:2]),
              any("need3" in x and "prompt" in x for x in _l))
    except Exception as e:  # noqa: BLE001
        check("B46 pha: need3.prompt=%s -> validate khong nem (%r)" % (_ten, e), False)
_d = copy.deepcopy(DATA)
_d["meta"]["answer_types"]["need3"] = "x"
try:
    check("B46 pha: need3 la chuoi -> co loi", bool(ch.validate(_d, DOC)))
except Exception as e:  # noqa: BLE001
    check("B46 pha: need3 la chuoi -> validate khong nem (%r)" % e, False)
_jt, _lv = DATA["meta"]["job_titles"][0]["id"], DATA["meta"]["levels"][0]["id"]
try:
    _l = ch.danh_sach(DATA, _jt, _lv, "chatbox_ai", "fr")
    check("B46 pha: danh_sach lang la 'fr' -> prompt None, khong nem",
          all(q["prompt"] is None for q in _l))
except Exception as e:  # noqa: BLE001
    check("B46 pha: danh_sach lang 'fr' khong nem (%r)" % e, False)
_d = copy.deepcopy(DATA)
_d["meta"]["answer_types"]["need3"].pop("prompt")
try:
    _l = ch.danh_sach(_d, _jt, _lv, "chatbox_ai", "vi")
    check("B46 pha: danh_sach khi thieu prompt -> None, khong nem", all(q["prompt"] is None for q in _l))
except Exception as e:  # noqa: BLE001
    check("B46 pha: danh_sach thieu prompt khong nem (%r)" % e, False)
check("B46 pha: prompt 3 ngon ngu khac nhau (khong de nguyen tieng Viet)",
      len({DATA["meta"]["answer_types"]["need3"]["prompt"][lg] for lg in ch.LANGS}) == 3)

check("anchor bi bat", any("anchor &a" in x for x in ch.check_raw("a: &a [1]\nb: 2\n")))
check("alias bi bat", any("alias *a" in x for x in ch.check_raw("a: &a [1]\nb: *a\n")))

# ban nhap tieng Han: chi dem
_nhap = 0
_tong = 0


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


# ============================================================================ 4. tester vong 1 — thu pha
import re as _re  # noqa: E402
import unicodedata as _ud  # noqa: E402

import yaml as _yaml  # noqa: E402


def _an_toan(ten, sua, can=None):
    """validate() khong duoc nem ngoai le khi chu SP go sai kieu; neu `can` thi loi phai chua chuoi do."""
    d = copy.deepcopy(DATA)
    sua(d)
    try:
        loi = ch.validate(d, DOC)
    except Exception as e:  # noqa: BLE001
        check("pha %s: validate nem %s: %s" % (ten, type(e).__name__, e), False)
        return
    check("pha %s: bat duoc '%s' (loi: %s)" % (ten, can, loi[:3]), can is None or any(can in x for x in loi))


# BOM dau file: van nap duoc, khong anchor
check("BOM: nap duoc", isinstance(_yaml.safe_load("﻿" + RAW), dict) and ch.check_raw("﻿" + RAW) == [])
# tab thut dau dong: check_raw bao YAML hong (khong nem)
_tab = RAW.replace("    block: 2\n", "\tblock: 2\n", 1)
check("tab: check_raw bao YAML hong", any("YAML hong" in x for x in ch.check_raw(_tab)))
# rong / khong phai mapping
check("file rong -> loi, khong nem", ch.validate(_yaml.safe_load(""), DOC) == ["file khong phai mapping YAML"])
check("file la list -> loi", ch.validate([], DOC) == ["file khong phai mapping YAML"])
# level viet thuong, job_title theo nhan tieng Viet, job_title NFD
_an_toan("level viet thuong", lambda d: _q(d, "K2-BT-01")["levels"].__setitem__(0, "staff"),
         "cau K2-BT-01: level la 'staff'")
_an_toan("job_title la nhan vi", lambda d: _q(d, "K2-BT-01")["roles"].append("Thủ kho"),
         "cau K2-BT-01: vai tro la 'Thủ kho'")
_an_toan("job_title dau Han", lambda d: _q(d, "K2-BT-01")["roles"].append("창고 관리자"), "vai tro la '창고 관리자'")
_an_toan("levels rong", lambda d: _q(d, "K2-BT-01").update(levels=[]), "cau K2-BT-01: thieu levels")
_an_toan("options trung id", lambda d: _q(d, "K4-LO-NGAI")["options"].append(
    dict(_q(d, "K4-LO-NGAI")["options"][0])), "lua chon trung id sai_so")
_an_toan("repeat_for tro cho khong co", lambda d: _q(d, "K1-CACH-LAY").update(repeat_for="K2-XYZ"),
         "repeat_for la 'K2-XYZ'")
_an_toan("repeat_for tren choice", lambda d: _q(d, "K4-LO-NGAI").update(repeat_for="top3"),
         "repeat_for chi dung cho current_state")
_an_toan("seconds am", lambda d: d["meta"]["answer_types"]["text"].update(seconds=-5), "seconds phai la so nguyen > 0")
_an_toan("source viet thuong", lambda d: _q(d, "K2-SX-02").update(source="sx-02"), "need3 thieu source dang XX-NN")
_an_toan("source trung", lambda d: _q(d, "K2-SX-02").update(source="SX-01"), "source trung: SX-01")
_an_toan("meta mat Director", lambda d: d["meta"]["levels"].pop(), "meta.levels thieu Director")
_an_toan("questions None", lambda d: d.update(questions=None), "questions rong")
# Director cua moi vai tro, ke ca IT/MES Admin, deu thay 6 cau GD va <= 25 cau
for _t in TITLES:
    _g = {q["source"] for q in ch.questions_for(DATA, _t, "Director", PRODUCT) if q.get("source")}
    check("%s/Director thay du 6 GD" % _t, set(DOC["GD"]) <= _g)
# job_title / level la: count_for khong nem
check("count_for job_title la: chi cau '*'", ch.count_for("Chef", "Staff", PRODUCT, DATA)[0] >= 1)
check("count_for level la: 0 cau", ch.count_for("Line Leader", "staff", PRODUCT, DATA) == (0, 0))

# thuat ngu noi bo khong lo ra nguoi dung: vi + en, ca cau, lua chon, nhan meta
_NOI_BO = _re.compile(r"graph|cạnh|\bnode\b|\bedge\b|\b[NE]\d+\b|intent|sun_dw|\bSQL\b|fact_|dim_", _re.I)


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
check("khong thuat ngu noi bo trong vi/en (ca lua chon, nhan): %s" % _lo, _lo == [])
check("file that: toan bo NFC", _ud.normalize("NFC", RAW) == RAW)

# --- LO HONG tim thay (vong 1): validate nem ngoai le / nuot loi khi chu SP go sai
_an_toan("type la list", lambda d: _q(d, "K4-GOP-Y").update(type=["text"]), "type la")
_an_toan("repeat_for la list", lambda d: _q(d, "K1-CACH-LAY").update(repeat_for=["top3"]), "repeat_for la")
_an_toan("id so + id chu cung trung", lambda d: [_q(d, "K4-GOP-Y").update(id=7), _q(d, "K4-LO-NGAI").update(id=7),
                                                 _q(d, "K2-SX-02").update(id="K2-SX-01")], "id trung")
_an_toan("seconds: true (bool)", lambda d: d["meta"]["answer_types"]["text"].update(seconds=True),
         "meta.answer_types.text: seconds phai la so nguyen > 0")
# khoa trung trong mot mapping: PyYAML lay gia tri sau, lang im -> chu SP sua mot cho ma khong co tac dung
_dk = RAW.replace('    vi: "Góp ý thêm cho Sun (không bắt buộc)"\n',
                  '    vi: "Góp ý thêm cho Sun (không bắt buộc)"\n    vi: "Ghi de"\n', 1)
check("khoa trung (2 dong vi: trong K4-GOP-Y) bi check_raw bat: %s" % ch.check_raw(_dk)[:2],
      any("trung" in x for x in ch.check_raw(_dk)))

# ghi nhan, khong chan
_d = copy.deepcopy(DATA)
_q(_d, "K2-BT-01")["vi"] = _ud.normalize("NFD", _q(_d, "K2-BT-01")["vi"])
print("GHI NHAN  vi dang NFD co bi validate bat: %s" % bool(ch.validate(_d, DOC)))
_d = copy.deepcopy(DATA)
_q(_d, "K2-TOP3").pop("options_from")
print("GHI NHAN  pick3 mat options_from co bi validate bat: %s" % bool(ch.validate(_d, DOC)))
_d = copy.deepcopy(DATA)
_o = _q(_d, "K4-LO-NGAI")["options"]
_o.append(dict(_o[0], id="sai_so2"))
print("GHI NHAN  2 lua chon khac id cung nhan co bi validate bat: %s" % bool(ch.validate(_d, DOC)))

# vong 2: ba ghi nhan tren nay la loi that, kiem dung thong bao
_an_toan("vi dang NFD", lambda d: _q(d, "K2-BT-01").update(vi=_ud.normalize("NFD", _q(d, "K2-BT-01")["vi"])),
         "cau K2-BT-01: 'vi' khong o dang NFC")
_an_toan("pick3 mat options_from", lambda d: _q(d, "K2-TOP3").pop("options_from"), "cau K2-TOP3: options_from la None")
_an_toan("pick3 options_from la", lambda d: _q(d, "K2-TOP3").update(options_from="tat_ca"),
         "cau K2-TOP3: options_from la 'tat_ca'")
_an_toan("2 lua chon cung nhan", lambda d: _q(d, "K4-LO-NGAI")["options"].append(
    dict(_q(d, "K4-LO-NGAI")["options"][0], id="sai_so2")), "lua chon sai_so va sai_so2 cung nhan vi")
_an_toan("id lua chon la so", lambda d: _q(d, "K4-LO-NGAI")["options"][0].update(id=5), "id phai la chuoi (5)")
_an_toan("id meta la list", lambda d: d["meta"]["job_titles"][0].update(id=["x"]), "id phai la chuoi hoac so")
_an_toan("roles la chuoi", lambda d: _q(d, "K2-SX-01").update(roles="Line Leader"), "cau K2-SX-01: thieu roles")
check("khoa trung bao dung ten khoa va dong",
      any(_re.fullmatch(r"khoa trung 'vi' \(dong \d+\)", x) for x in ch.check_raw(_dk)))
check("khoa trung o meta cung bi bat",
      any("khoa trung 'langs'" in x for x in ch.check_raw(RAW.replace("  version: 1\n", "  version: 1\n  langs: []\n", 1))))

# ============================================================================ 5. tester vong 2 — thu pha
# (a) go sai kieu o meta / roles_director: validate khong duoc nem
_an_toan("roles_director la so", lambda d: _q(d, "K2-GD-01").update(roles_director=5), "roles_director")
_an_toan("meta.langs la so", lambda d: d["meta"].update(langs=3), "meta.langs phai la")
_an_toan("meta.source_roles la list", lambda d: d["meta"].update(source_roles=["SX"]), "source_roles")
_an_toan("meta.source_roles.SX la so", lambda d: d["meta"]["source_roles"].update(SX=5), "source_roles")
_an_toan("answer_types.need3 la list", lambda d: d["meta"]["answer_types"].update(need3=[10]),
         "meta.answer_types.need3: seconds phai la so nguyen > 0")
_an_toan("answer_types.need3 la chuoi", lambda d: d["meta"]["answer_types"].update(need3="10"),
         "meta.answer_types.need3: seconds phai la so nguyen > 0")
# (b) roles_director: "*" (quen ngoac vuong) — validate lot (list("*") == ["*"]) nhung visible() coi la rong
#     -> Director cua 8 vai tro mat K2-GD-01 ma khong ai biet
_an_toan("roles_director chuoi '*'", lambda d: _q(d, "K2-GD-01").update(roles_director="*"),
         "cau K2-GD-01: roles_director")
_an_toan("roles_director chuoi vai tro", lambda d: _q(d, "K2-GD-01").update(roles_director="Plant Manager"),
         "cau K2-GD-01: roles_director")
_d = copy.deepcopy(DATA)
_q(_d, "K2-GD-01")["roles_director"] = "*"
check("roles_director '*' chuoi: validate va count_for phai nhat quan (validate %s, Line Leader/Director %s -> %s)"
      % (ch.validate(_d, DOC)[:1], ch.count_for("Line Leader", "Director", PRODUCT, DATA),
         ch.count_for("Line Leader", "Director", PRODUCT, _d)),
      bool(ch.validate(_d, DOC)) or ch.count_for("Line Leader", "Director", PRODUCT, _d)
      == ch.count_for("Line Leader", "Director", PRODUCT, DATA))


# (c) sua tay van ban YAML hay gap: phai co loi (check_raw hoac validate), khong lot im
def _sua_tay(ten, cu, moi, can=None):
    check("sua tay %s: chuoi goc co trong file" % ten, cu in RAW)
    t = RAW.replace(cu, moi, 1)
    loi = ch.check_raw(t)
    if not any("YAML hong" in x for x in loi):
        try:
            loi = loi + ch.validate(_yaml.safe_load(t), DOC)
        except Exception as e:  # noqa: BLE001
            check("sua tay %s: validate nem %s" % (ten, type(e).__name__), False)
            return
    check("sua tay %s: bi bat%s (loi: %s)" % (ten, " '%s'" % can if can else "", [x[:80] for x in loi[:2]]),
          bool(loi) and (can is None or any(can in x for x in loi)))


_SX03_EN = '    en: "Which production order is my line running now, and how many units are left to finish it?"'
_SX03_KO = '몇 개 남았나요?"\n    ko_draft: true'
_sua_tay("mat ngoac kep cuoi vi", 'bao nhiêu con nữa thì xong?"', "bao nhiêu con nữa thì xong?", "YAML hong")
_sua_tay("mat ngoac kep trong roles", '["Line Leader", "Production Supervisor"]\n    levels: ["Staff", "Supervisor", '
         '"Manager"]\n    vi: "Chuyền tôi', '["Line Leader", "Production Supervisor]\n    levels: ["Staff", '
         '"Supervisor", "Manager"]\n    vi: "Chuyền tôi', "YAML hong")
_sua_tay("en thut thieu 1", _SX03_EN, _SX03_EN[1:], "YAML hong")
_sua_tay("en thut thua 1", _SX03_EN, " " + _SX03_EN, "YAML hong")
_sua_tay("ko_draft thut thua 1", _SX03_KO, _SX03_KO.replace("\n    ", "\n     "), "YAML hong")
_sua_tay("lua chon en thut thieu 1", '        en: "The AI gives wrong numbers"', '       en: "The AI gives wrong numbers"',
         "YAML hong")
_sua_tay("lua chon mat dong ko", '        ko: "AI가 틀린 수치를 답함"\n', "", "lua chon sai_so: thieu/rong 'ko'")
_sua_tay("lua chon ko: (rong)", '        ko: "AI가 틀린 수치를 답함"', "        ko:", "lua chon sai_so: thieu/rong 'ko'")
_sua_tay("roles [*] khong ngoac kep", 'roles: ["*"]', "roles: [*]", "YAML hong")
_sua_tay("en: No khong ngoac (thanh false)", _SX03_EN, "    en: No", "cau K2-SX-03: thieu/rong 'en'")
_sua_tay("xoa dau '-' truoc id (nhap 2 cau)", '  - id: "K2-SX-03"', '    id: "K2-SX-03"', "khoa trung 'id'")
_sua_tay("block: \"2\" (chuoi)", '  - id: "K2-SX-03"\n    block: 2', '  - id: "K2-SX-03"\n    block: "2"',
         "cau K2-SX-03: block la '2'")
# mat MOT ngoac kep o id -> id thanh 'K2-SX-03"' (dinh dau ngoac) ma validate 0 loi: B46 mat khop du lieu cu
_sua_tay("mat ngoac kep dau id", '  - id: "K2-SX-03"', '  - id: K2-SX-03"', "K2-SX-03")
# mat ngoac kep dau vi -> nguoi dung thay dau " thua cuoi cau
_sua_tay("mat ngoac kep dau vi", '    vi: "Chuyền tôi đang chạy', "    vi: Chuyền tôi đang chạy", "K2-SX-03")

# vong 3 (coder): id theo mau, dau ngoac kep, khoa theo tag, luoi an toan
_an_toan("id cau sai mau", lambda d: _q(d, "K2-SX-02").update(id="k2-sx-02"), "id phai dang K1-/K2-/K4-")
_an_toan("id cau khoi 3", lambda d: _q(d, "K2-SX-02").update(id="K3-SX-02"), "id phai dang K1-/K2-/K4-")
_an_toan("id cau co xuong dong cuoi", lambda d: _q(d, "K2-SX-02").update(id="K2-SX-02\n"), "id phai dang")
_an_toan("id lua chon chu hoa", lambda d: _q(d, "K4-LO-NGAI")["options"][0].update(id="Sai_so"),
         "lua chon id phai la a-z, 0-9, '_' ('Sai_so')")
_an_toan("id lua chon co dau", lambda d: _q(d, "K4-LO-NGAI")["options"][0].update(id="sai_số"),
         "lua chon id phai la a-z")
_an_toan("en ngoac kep le giua cau", lambda d: _q(d, "K4-GOP-Y").update(en='Any "other comments'),
         "cau K4-GOP-Y: 'en' co dau \" le")
_d = copy.deepcopy(DATA)
_q(_d, "K4-GOP-Y")["en"] = 'Say "hi" to Sun'
check("ngoac kep chan giua cau: khong loi", ch.validate(_d, DOC) == [])
check("khoa 1 va '1' khac nhau: khong bao trung", ch.check_raw("a:\n  1: x\n  '1': y\n") == [])
check("khoa 'a' va a: trung", any("khoa trung 'a'" in x for x in ch.check_raw("m:\n  a: 1\n  'a': 2\n")))
_goc = ch._check_labels
try:
    def _no(*a):
        raise RuntimeError("gia lap")
    ch._check_labels = _no
    _l = ch.validate(copy.deepcopy(DATA), DOC)
    check("luoi an toan: loi bat ngo -> 'cau truc YAML sai o meta' (%s)" % _l[:1],
          any(x.startswith("cau truc YAML sai o meta: RuntimeError: gia lap") for x in _l))
finally:
    ch._check_labels = _goc

# ============================================================================ 6. tester vong 3 — thu pha
# (a) ngoac kep cong “ ” / ‘ ’ la dau cau hop le (go tu Word/dien thoai): khong duoc bao loi oan
for _ten, _sua in [
        ("vi co “Sun” giua cau", lambda d: _q(d, "K4-GOP-Y").update(vi="Bạn muốn “Sun” làm gì thêm?")),
        ("en/ko co ngoac cong", lambda d: _q(d, "K4-GOP-Y").update(en="Say “hi” to Sun", ko="“Sun” 에게 한마디")),
        ("vi bat dau/ket thuc bang ngoac cong", lambda d: _q(d, "K4-GOP-Y").update(vi="“Sun” là gì?”")),
        ("vi co ngoac don cong ‘ ’", lambda d: _q(d, "K4-GOP-Y").update(vi="Tôi ‘thích’ Sun")),
        ("lua chon co ngoac cong", lambda d: _q(d, "K4-LO-NGAI")["options"][0].update(vi="AI trả “sai số”"))]:
    _d = copy.deepcopy(DATA)
    _sua(_d)
    _l = ch.validate(_d, DOC)
    check("ngoac cong khong loi oan: %s (%s)" % (_ten, _l[:1]), _l == [])
check("check_raw: chuoi tran co ngoac cong khong loi", ch.check_raw("a: “x”\n") == [])
# (b) id dung mau nhung trung khac hoa thuong: mau chi cho mot kieu hoa -> ban sai hoa phai bi bat
_an_toan("id cau trung khac hoa", lambda d: d["questions"].append(dict(copy.deepcopy(_q(d, "K4-GOP-Y")), id="k4-gop-y")),
         "id phai dang K1-/K2-/K4-")
_an_toan("id lua chon trung khac hoa",
         lambda d: _q(d, "K4-LO-NGAI")["options"].append(dict(_q(d, "K4-LO-NGAI")["options"][0], id="SAI_SO",
                                                             vi="khac", en="other", ko="기타")),
         "lua chon id phai la a-z")
# (c) ghi nhan (khong tinh hong): quyet dinh thiet ke / ngoai pham vi
_d = copy.deepcopy(DATA)
_q(_d, "K4-GOP-Y")["vi"] = '"Tồn kho" nghĩa là gì?'
print("GHI NHAN  vi hop le bat dau bang ngoac kep ASCII bi bao loi (chu y thiet ke): %s" % bool(ch.validate(_d, DOC)))
_d = copy.deepcopy(DATA)
_jt = _d["meta"]["job_titles"][0]
_d["meta"]["job_titles"].append(dict(_jt, id=_jt["id"].lower()))
print("GHI NHAN  meta.job_titles trung khac hoa ('%s' / '%s') co bi bat: %s"
      % (_jt["id"], _jt["id"].lower(), bool(ch.validate(_d, DOC))))
print("GHI NHAN  khoa 1 va 01 (cung int 1 sau safe_load) co bi bat: %s" % bool(ch.check_raw("a:\n  1: x\n  01: y\n")))

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
