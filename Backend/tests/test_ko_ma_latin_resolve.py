# -*- coding: utf-8 -*-
"""KHOAN-KO-MA-LATIN-RESOLVE-SUA-V1: glued Latin|Hangul tokens in node_resolver.

A frame object whose raw text is ONE token glued at a Latin/digit | Hangul
script boundary (code + Korean type name, type name + code, code + type
name + object particle) must resolve to the same node as the bare code,
because the resolver adds a bare-code variant for that token. The Hangul
side may only be a type name from B (ten_loai) plus Korean particles from
the shared ontology source; anything else stays not_found, exactly as
before. Expectations are hand-written from the task brief; the fake KG
mirrors the scoping probe (line CA01 and equipment PLASMA1 under TMS,
line DJ01 under DJVN1). Korean text uses unicode escapes only (BAI 59).

Run: cd Backend && python3 tests/test_ko_ma_latin_resolve.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app.planner import node_resolver  # noqa: E402

LINE = "\ub77c\uc778"
EQUIP = "\uc124\ube44"
FACTORY = "\uacf5\uc7a5"
OBJ_P = "\ub97c"
TOPIC_P = "\uc740"
PERSON = "\uc778"
HON_P = "\uacb8\uc11c"  # honorific subject particle; ontology has only its short form

fails = 0
total = 0


def check(name, cond, detail=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, detail)


def load_b():
    import yaml
    from app.dw import mo_hinh_mien
    b = dict(mo_hinh_mien.nap_b())
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                           "app", "config", "ontology.yaml"), encoding="utf-8") as f:
        khung = (yaml.safe_load(f) or {}).get("khung") or {}
    b["doi_tuong_loai"] = dict(khung.get("doi_tuong_loai") or {})
    return b


B = load_b()
INDEXES = {
    "TMS": {
        "factory": "TMS", "version": "fake-resolve",
        "nodes": [
            {"node_type": "factory", "node_id": 1, "code": "TMS", "name": "TMS", "aliases": []},
            {"node_type": "line", "node_id": 20, "code": "CA01", "name": "CA01", "aliases": []},
            {"node_type": "equipment_id", "node_id": 30, "code": "PLASMA1", "name": "PLASMA1", "aliases": []},
        ],
        "edges": [
            {"rel": "chua", "src_type": "factory", "src_id": 1, "dst_type": "line", "dst_id": 20},
            {"rel": "chua", "src_type": "line", "src_id": 20, "dst_type": "equipment_id", "dst_id": 30},
        ],
    },
    "DJVN1": {
        "factory": "DJVN1", "version": "fake-resolve",
        "nodes": [
            {"node_type": "line", "node_id": 40, "code": "DJ01", "name": "DJ01", "aliases": []},
        ],
        "edges": [],
    },
}


def outcome(text, loai, factory="TMS"):
    res = node_resolver.resolve([{"nguyen_van": text, "loai": loai}], INDEXES, factory, B)
    if res["resolved"]:
        return "resolved:" + str(res["resolved"][0].get("code"))
    if res["ambiguous"]:
        return "ambiguous"
    return "not_found"


# Glued forms from the brief must resolve to the bare code's node.
check("glued right CA01+line", outcome("CA01" + LINE, "line") == "resolved:CA01")
check("glued right CA01+line+space", outcome("CA01" + LINE + " ", "line") == "resolved:CA01")
check("glued left line+CA01", outcome(LINE + "CA01", "line") == "resolved:CA01")
check("glued right PLASMA1+equip", outcome("PLASMA1" + EQUIP, "may") == "resolved:PLASMA1")
check("glued right PLASMA1+equip+particle", outcome("PLASMA1" + EQUIP + OBJ_P, "may") == "resolved:PLASMA1")
check("glued right CA01+line+topic particle", outcome("CA01" + LINE + TOPIC_P, "line") == "resolved:CA01")
# Controls: behaviour before the fix must not change.
check("control bare CA01", outcome("CA01", "line") == "resolved:CA01")
check("control spaced line CA01", outcome(LINE + " CA01", "line") == "resolved:CA01")
check("control vi line CA01", outcome("line CA01", "line") == "resolved:CA01")
check("control en equipment PLASMA1", outcome("equipment PLASMA1", "may") == "resolved:PLASMA1")
check("control bare PLASMA1", outcome("PLASMA1", "may") == "resolved:PLASMA1")
check("control DJVN1 bare DJ01", outcome("DJ01", "line", "DJVN1") == "resolved:DJ01")
check("control DJVN1 glued DJ01+line", outcome("DJ01" + LINE, "line", "DJVN1") == "resolved:DJ01")
check("control CA01 not in DJVN1", outcome("CA01" + LINE, "line", "DJVN1") == "not_found")
# Fabricated / non-type Hangul sides must stay not_found.
check("fabricated CA011+line stays not_found", outcome("CA011" + LINE, "line") == "not_found")
check("fabricated CA02+line stays not_found", outcome("CA02" + LINE, "line") == "not_found")
check("fabricated PLASMA2+equip stays not_found", outcome("PLASMA2" + EQUIP, "may") == "not_found")
check("type name plus non-particle stays not_found", outcome("CA01" + FACTORY + PERSON, "line") == "not_found")
check("Hangul inside code stays not_found", outcome("CA" + FACTORY + "01", "line") == "not_found")
check("particle inside token stays not_found", outcome("CA01" + OBJ_P + LINE, "line") == "not_found")
check("glued wrong kind stays not_found", outcome("CA01" + LINE, "may") == "not_found")


def outcome_with_ontology_particle(text, loai, extra):
    # Same resolve, but the shared ontology particle list (the one
    # hieu_cau._khung_ontology returns) is extended at runtime with one
    # extra particle. thuc_the caches by list content and the resolver
    # cache is reset, so no stale particle set can leak either way.
    from app.planner import hieu_cau
    original = hieu_cau._khung_ontology
    extended = dict(original())
    extended["tro_tu_han"] = list(extended.get("tro_tu_han") or []) + [extra]
    hieu_cau._khung_ontology = lambda: extended
    node_resolver._PARTICLE_NAMES = None
    try:
        return outcome(text, loai)
    finally:
        hieu_cau._khung_ontology = original
        node_resolver._PARTICLE_NAMES = None


# Single source (V2): HON_P is not in the ontology list today (only its
# short form is), so the glued token stays not_found; once the particle
# exists only in the ontology list, the same token resolves with no code
# change -- the resolver reads particles from that one source.
check("ontology-only particle recognised (single source)",
      outcome("CA01" + LINE + HON_P, "line") == "not_found"
      and outcome_with_ontology_particle("CA01" + LINE + HON_P, "line", HON_P) == "resolved:CA01")

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
