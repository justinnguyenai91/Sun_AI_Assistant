# -*- coding: utf-8 -*-
"""Offline probe for KHOAN-KO-MA-LATIN-HOI-LAI-KHOANH-V1 (read-only round).

Traces, for each failing Korean question, WHICH layer turns the turn into an
ask-back, using hand-written LLM ticket variants (stub LLM, 0 cost, no DB,
no network, no real MES). Layers per variant:
  L1 anchor   : hieu_cau._la_chuoi_con(nguyen_van, question)
  L2 frame    : hieu_cau.kiem_khung(legacy ticket, question) -> doi_tuong kept?
  L3 resolve  : node_resolver.resolve(frame items, hand-written fake KG index)
  L4 time     : time_expressions.find(question) (deterministic text reader)
Verdict: DATA when the frame keeps the object and resolve resolves it;
ASK-BACK when the frame is None, the object is dropped, or resolve misses.
Korean text uses unicode escapes only (BAI 59).
Run: python3 tests/probe_ko_ma_latin_hoi_lai.py   (from Backend/)
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import node_resolver  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402

LINE = "\ub77c\uc778"
TODAY = "\uc624\ub298"
OUTPUT = "\uc0dd\uc0b0\ub7c9"
TELL = "\uc54c\ub824\uc918"
HOWMUCH = "\uc5bc\ub9c8\uc57c"
SHOW = "\ubcf4\uc5ec\uc918"
EQUIP = "\uc124\ube44"
OBJ_P = "\ub97c"
SERIAL = "\uc2dc\ub9ac\uc5bc"
HOWMANY = "\uba87 \uac1c\uc57c"
PASSED = "\ud1b5\uacfc\ud55c"
FACTORY = "\uacf5\uc7a5"
TOPIC_P = "\uc740"

Q1 = "CA01" + LINE + " " + TODAY + " " + OUTPUT + " " + TELL
Q2 = TODAY + " CA01" + LINE + " " + OUTPUT + " " + HOWMUCH
Q3 = LINE + "CA01 " + TODAY + " " + OUTPUT + " " + SHOW
Q4 = TODAY + " PLASMA1" + EQUIP + OBJ_P + " " + PASSED + " " + SERIAL + " " + HOWMANY
C_FAC = "DJVN1" + FACTORY + " " + TODAY + " " + OUTPUT + " " + TELL
C_PART = "CA01" + LINE + TOPIC_P + " " + TODAY + " " + OUTPUT + " " + TELL
Q_VI = "S\u1ea3n l\u01b0\u1ee3ng line CA01 h\u00f4m nay l\u00e0 bao nhi\u00eau?"
Q_EN = "What is today's output for line CA01?"

FAKE_INDEX = {
    "TMS": {
        "factory": "TMS", "version": "fake-hoi-lai",
        "nodes": [
            {"node_type": "factory", "node_id": 1, "code": "TMS", "name": "TMS", "aliases": []},
            {"node_type": "line", "node_id": 20, "code": "CA01", "name": "CA01", "aliases": []},
            {"node_type": "equipment_id", "node_id": 30, "code": "PLASMA1", "name": "PLASMA1", "aliases": []},
        ],
        "edges": [
            {"rel": "chua", "src_type": "factory", "src_id": 1, "dst_type": "line", "dst_id": 20},
            {"rel": "chua", "src_type": "line", "src_id": 20, "dst_type": "equipment_id", "dst_id": 30},
        ],
    }
}


def load_b():
    try:
        import yaml
        from app.dw import mo_hinh_mien
        b = dict(mo_hinh_mien.nap_b())
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                               "app", "config", "ontology.yaml"), encoding="utf-8") as f:
            khung = (yaml.safe_load(f) or {}).get("khung") or {}
        b["doi_tuong_loai"] = dict(khung.get("doi_tuong_loai") or {})
        return b
    except Exception as e:  # noqa: BLE001
        print("B LOAD FAILED: %s: %s" % (type(e).__name__, e))
        return None


def anchor(value, question):
    hc._dat_cau_hoa(question)
    chuan = hc._chuan(question)
    return hc._la_chuoi_con(value, chuan, hc._bo_dau(chuan))


def run_variant(b, label, question, tool, nguyen_van, loai, ask_back=False):
    if ask_back:
        obj = {"kind": "clarify", "tool": None, "args": {},
               "khung": {"loai_cau": "hoi_lai", "missing": ["doi_tuong"]}}
        frame = hc.kiem_khung(obj, question, {})
        print("%-34s anchor=- frame=%s -> ASK-BACK (LLM ticket itself)" % (label, frame))
        return "ASK-BACK"
    if nguyen_van is None:
        khung = {"loai_cau": "data"}
    else:
        khung = {"loai_cau": "data", "doi_tuong": [{"nguyen_van": nguyen_van, "loai": loai}]}
    obj = {"kind": "data", "tool": tool, "args": {}, "khung": khung}
    frame = hc.kiem_khung(obj, question, {})
    kept = (frame or {}).get("doi_tuong") or []
    anch = anchor(nguyen_van, question) if nguyen_van is not None else "-"
    if frame is None:
        verdict = "ASK-BACK (frame None)"
    elif nguyen_van is not None and not kept:
        verdict = "ASK-BACK (object dropped at kiem_khung)"
    elif not kept:
        verdict = "NO-OBJECT (frame has no doi_tuong)"
    else:
        res = node_resolver.resolve(kept, FAKE_INDEX, "TMS", b) if b else {}
        if (res.get("resolved") or []):
            verdict = "DATA (resolved %s)" % (res["resolved"][0].get("code"))
        elif (res.get("ambiguous") or []):
            verdict = "ASK-BACK (resolve ambiguous)"
        else:
            verdict = "ASK-BACK (resolve not_found %s)" % (res.get("not_found"))
    print("%-34s anchor=%-28s kept=%-44s -> %s" % (label, repr(anch), repr(kept), verdict))
    return verdict


def main():
    b = load_b()
    for q in (Q1, Q2, Q3, Q4, C_FAC, C_PART, Q_VI, Q_EN):
        try:
            found = te.find(q)
        except Exception as e:  # noqa: BLE001
            found = "ERR %s" % type(e).__name__
        print("TIME %-30s -> %s" % (repr(q[:30]), found))
    print("-" * 100)
    rows = []
    for qname, q in (("Q1 head", Q1), ("Q2 mid", Q2), ("Q3 left", Q3)):
        rows.append((qname, run_variant(b, qname + " | nv=CA01", q, "san_luong", "CA01", "line")))
        rows.append((qname, run_variant(b, qname + " | nv=CA01+LINE", q, "san_luong", "CA01" + LINE, "line")))
        rows.append((qname, run_variant(b, qname + " | nv=CA01+LINE+sp", q, "san_luong", "CA01" + LINE + " ", "line")))
        rows.append((qname, run_variant(b, qname + " | nv=LINE+CA01", q, "san_luong", LINE + "CA01", "line")))
        rows.append((qname, run_variant(b, qname + " | no object (data)", q, "san_luong", None, None)))
        rows.append((qname, run_variant(b, qname + " | LLM ask-back", q, "san_luong", None, None, ask_back=True)))
    for variant, nv in (("clean", "PLASMA1"), ("glued noun", "PLASMA1" + EQUIP),
                        ("glued noun+particle", "PLASMA1" + EQUIP + OBJ_P)):
        rows.append(("Q4", run_variant(b, "Q4 | nv=" + variant, Q4, "dem_serial", nv, "may")))
    rows.append(("Q4", run_variant(b, "Q4 | no object (data)", Q4, "dem_serial", None, None)))
    rows.append(("Q4", run_variant(b, "Q4 | LLM ask-back", Q4, "dem_serial", None, None, ask_back=True)))
    rows.append(("C_PART", run_variant(b, "C_PART | nv=CA01+LINE", C_PART, "san_luong", "CA01" + LINE, "line")))
    rows.append(("C_PART", run_variant(b, "C_PART | nv=CA01", C_PART, "san_luong", "CA01", "line")))
    for fac_variant in ("DJVN1" + FACTORY, "DJVN1"):
        fobj = {"kind": "data", "tool": "san_luong", "args": {}, "khung": {
            "loai_cau": "data", "nha_may_nguyen_van": fac_variant}}
        fframe = hc.kiem_khung(fobj, C_FAC, {})
        print("%-34s anchor=%-28s frame_nha_may=%s chua_hieu=%s" % (
            "C_FAC | nmnv=" + ("glued" if fac_variant.endswith(FACTORY) else "clean"),
            repr(anchor(fac_variant, C_FAC)), (fframe or {}).get("nha_may"),
            (fframe or {}).get("chua_hieu")))
    rows.append(("C_VI", run_variant(b, "C_VI | nv=CA01", Q_VI, "san_luong", "CA01", "line")))
    rows.append(("C_EN", run_variant(b, "C_EN | nv=CA01", Q_EN, "san_luong", "CA01", "line")))
    print("-" * 100)
    for name, verdict in rows:
        print("ROW %-10s %s" % (name, verdict))


if __name__ == "__main__":
    main()


