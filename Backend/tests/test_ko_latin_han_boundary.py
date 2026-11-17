# -*- coding: utf-8 -*-
"""Latin|Hangul script-change boundary in hieu_cau anchoring (KHOAN-KO-MA-LATIN-DANH-TU-HAN-SUA-V1).

A Latin/digit code glued to a following Korean noun that is NOT an ontology
particle (line / process / equipment / machine-no / material / counter /
factory) must still anchor: the script change itself is the boundary.
Fabricated, longer or Latin-glued codes must stay lost (E296). The left
boundary is symmetric (GS E433): a code glued after a Hangul noun anchors,
but a longer code after it does not. Korean text uses unicode escapes only
(BAI 59). No LLM, no DB, no network.
"""
import os, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ["MES_FACTORY_BASE_URLS"] = '{"FAC01": "http://x", "DJVN1": "http://y"}'
import logging; logging.disable(logging.CRITICAL)
from app.planner import hieu_cau as hc

fails = 0; total = 0
def check(n, c):
    global fails, total
    total += 1
    if not c:
        fails += 1; print("SAI:", n)

LINE = "\ub77c\uc778"
TODAY = "\uc624\ub298"
OUTPUT = "\uc0dd\uc0b0\ub7c9"
PROCESS = "\uacf5\uc815"
EQUIP = "\uc124\ube44"
HO_GI = "\ud638\uae30"
MATERIAL = "\uc790\uc7ac"
BEON = "\ubc88"
FACTORY = "\uacf5\uc7a5"
YEST = "\uc5b4\uc81c"
PROD = "\uc0dd\uc0b0"
P_ESEO = "\uc5d0\uc11c"
P_EUN = "\uc740"
P_GA = "\uac00"
P_NEUN = "\ub294"
TAIL = " " + TODAY + " " + OUTPUT

def anchor(value, question):
    hc._dat_cau_hoa(question)
    chuan = hc._chuan(question)
    return hc._la_chuoi_con(value, chuan, hc._bo_dau(chuan))

# 10 cases lost before the fix, kept under the script-change boundary
KEEP_NEW = [
    ("code+noun line glued", "CA01", "CA01" + LINE + TAIL),
    ("code+noun+particle", "CA01", "CA01" + LINE + P_EUN + TAIL),
    ("code+noun process", "PRC07", "PRC07" + PROCESS + TAIL),
    ("factory+noun equipment", "DJVN", "DJVN" + EQUIP + TAIL),
    ("code+noun machine-no", "CA01", "CA01" + HO_GI + TAIL),
    ("code+noun material", "TMS1", "TMS1" + MATERIAL + TAIL),
    ("digits+noun machine-no", "153", "153" + HO_GI + TAIL),
    ("digits+noun counter", "153", "153" + BEON + TAIL),
    ("machine name+noun equip", "PLASMA1", "PLASMA1" + EQUIP + TAIL),
    ("code+noun factory", "DJVN1", "DJVN1" + FACTORY + TAIL),
]
# 7 controls already kept before the fix
KEEP_OLD = [
    ("code+noun line spaced", "CA01", "CA01 " + LINE + TAIL),
    ("code+particle esoe", "PRC07", "PRC07" + P_ESEO + TAIL),
    ("factory+particle eun", "DJVN", "DJVN" + P_EUN + TAIL),
    ("vi spaced", "CA01", "CA01 line hom nay san luong"),
    ("en spaced", "CA01", "CA01 line output today"),
    ("hangul 2char+particle", YEST, YEST + P_NEUN + " " + OUTPUT),
    ("code+particle ga", "CA01", "CA01" + P_GA + TAIL),
]
# 6 cases that must stay lost (E296)
LOSE = [
    ("latin glued to latin A1B", "A1", "A1B" + TAIL),
    ("digit extends code CA011", "CA01", "CA011" + LINE + TAIL),
    ("left latin XCA01", "CA01", "XCA01" + LINE + TAIL),
    ("fabricated code CA02", "CA02", "CA01" + LINE + TAIL),
    ("longer code CA011 absent", "CA011", "CA01" + LINE + TAIL),
    ("hangul 2char inside noun", PROD, OUTPUT + " " + TODAY),
]
for label, value, q in KEEP_NEW + KEEP_OLD:
    check("GIU %s" % label, anchor(value, q) is not None)
for label, value, q in LOSE:
    check("MAT %s" % label, anchor(value, q) is None)
# Left boundary (GS E433): noun glued before the code keeps it; a longer code after the noun stays lost
check("GIU left noun+code", anchor("CA01", LINE + "CA01" + TAIL) is not None)
check("MAT left noun+longer code", anchor("CA01", LINE + "CA011" + TAIL) is None)
# The fix is the boundary, not a bigger particle list: the noun is not an ontology particle
check("ontology tro_tu_han unchanged (no line noun)", LINE not in hc._chuoi_list(hc._khung_ontology().get("tro_tu_han")))

def khung(obj, cau):
    return hc.kiem_khung(obj, cau, {}) or {}

def ticket(doi_tuong=None, nha_may=None):
    k = {"loai_cau": "data", "doi_tuong": doi_tuong or []}
    if nha_may is not None:
        k["nha_may_nguyen_van"] = nha_may
    return {"kind": "data", "tool": "san_luong", "args": {}, "khung": k}

r = khung(ticket(doi_tuong=[{"loai": "line", "nguyen_van": "CA01"}]), "CA01" + LINE + TAIL)
check("kiem_khung line CA01 glued noun kept", any(x.get("nguyen_van") == "CA01" for x in r.get("doi_tuong") or []))
r = khung(ticket(doi_tuong=[{"loai": "may", "nguyen_van": "PLASMA1"}]), "PLASMA1" + EQUIP + TAIL)
check("kiem_khung may PLASMA1 glued noun kept", any(x.get("nguyen_van") == "PLASMA1" for x in r.get("doi_tuong") or []))
r = khung(ticket(nha_may=["DJVN1"]), "DJVN1" + FACTORY + TAIL)
check("kiem_khung factory DJVN1 glued noun kept",
      r.get("nha_may_nguyen_van") == ["DJVN1"] or bool(r.get("nha_may"))
      or any(x.get("nguyen_van") == "DJVN1" for x in r.get("chua_hieu") or []))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
