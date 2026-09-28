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

# repeat_for top3 tinh 3 cau / 120 s; IT/MES Admin cap Staff chi khoi 1 chung + khoi 4
_ks = [q for q in DATA["questions"] if q.get("repeat_for") == "top3"]
check("mot cau repeat_for top3, current_state", len(_ks) == 1 and _ks[0]["type"] == "current_state")
check("IT/MES Admin Staff: 4 cau (K1-THOI-GIAN + 3 khoi 4)",
      sorted(q["id"] for q in ch.questions_for(DATA, "IT/MES Admin", "Staff", PRODUCT))
      == ["K1-THOI-GIAN", "K4-AI-LAM", "K4-GOP-Y", "K4-LO-NGAI"])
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
        d["questions"].append({"id": "X-%s-%d" % (typ, i), "block": 4, "product": PRODUCT, "type": typ,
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
_bat("to hop 0 cau", lambda d: [q["roles"].remove("*") for q in d["questions"]
                                if q["roles"] == ["*"]], "IT/MES Admin / Staff: khong co cau nao")
_bat("repeat_for khong pick3", lambda d: d["questions"].remove(_q(d, "K2-TOP3")),
     "co cau repeat_for top3 nhung khong co pick3")
_bat("khong phai mapping", lambda d: d.clear(), "thieu meta")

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

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
