# -*- coding: utf-8 -*-
"""Offline layer trace for KHOAN-KO-MA-LATIN-LOP-CHAN-KHOANH-V1 (read-only round).

Question: on the REAL POST /analyze path, at which layer does a Korean
question whose object code is glued to a Korean type noun / particle
(CA01+line-noun, PLASMA1+equipment-noun) first turn into an ask-back?

Method (0 cost, no LLM / MES / DB): the base tickets are the REAL LLM
tickets S2 measured, read verbatim from the DO result file
/srv/muse/cau_noi/ket_qua/s2-m3-lopchan-do-1711/luot.jsonl (field "llm").
Variants (a)-(f) are mutations of those real tickets only in the
labelled field; every other field stays byte-identical to the real
ticket. Each variant is pushed through the same stages app.py runs:
  S0 adapter : ticket_adapter.to_legacy_obj(ticket) -> legacy obj + args
  S1 anchor  : hieu_cau._la_chuoi_con(nguyen_van, question)
  S2 frame   : hieu_cau.kiem_khung(legacy, question) -> doi_tuong kept?
  S3 resolve : node_resolver.resolve(frame items, hand-written fake KG)
  S4 plan    : tool_selector.select(question, ctx, luot={obj, khung})
               (the exact entry select() uses with a pre-fetched turn;
               no LLM call happens because luot is supplied)
First blocking layer = first stage that loses the object or adds the
missing key that makes the app ask back.
Korean text uses unicode escapes only (BAI 59).
Run: python3 tests/probe_ko_ma_latin_lop_chan.py   (from Backend/)
"""
import asyncio
import copy
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

LUOT_PATH = "/srv/muse/cau_noi/ket_qua/s2-m3-lopchan-do-1711/luot.jsonl"

LINE = "\ub77c\uc778"
EQUIP = "\uc124\ube44"
OBJ_P = "\ub97c"

FAKE_INDEX = {
    "TMS": {
        "factory": "TMS", "version": "fake-lop-chan",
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

# luot id -> (short name, glued nguyen_van, clean nguyen_van, other loai)
QUESTIONS = {
    "v_k1_ca01_line_today": ("S1", "CA01" + LINE, "CA01", "cong_doan"),
    "v_k2_ca01_line_eolma": ("S2", "CA01" + LINE, "CA01", "cong_doan"),
    "v_k4_plasma1_seolbi": ("S3", "PLASMA1" + EQUIP, "PLASMA1", "tram"),
    "v_k3_line_left_ca01": ("CTL", LINE + "CA01", "CA01", "cong_doan"),
}


def load_real():
    recs = {}
    with open(LUOT_PATH, encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r.get("id") in QUESTIONS:
                recs[r["id"]] = (r["cau"], json.loads(r["llm"]))
    return recs


def load_b():
    try:
        import yaml
        from app.dw import mo_hinh_mien
        b = dict(mo_hinh_mien.nap_b())
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                               "app", "config", "ontology.yaml"), encoding="utf-8") as fh:
            khung = (yaml.safe_load(fh) or {}).get("khung") or {}
        b["doi_tuong_loai"] = dict(khung.get("doi_tuong_loai") or {})
        return b
    except Exception as e:  # noqa: BLE001
        print("B LOAD FAILED: %s: %s" % (type(e).__name__, e))
        return None


def variants(ticket, glued, clean, other_loai):
    loai0 = (ticket.get("doi_tuong") or [{}])[0].get("loai") if ticket.get("doi_tuong") else "line"
    out = []
    out.append(("REAL", copy.deepcopy(ticket)))
    t = copy.deepcopy(ticket)
    t["doi_tuong"] = [{"loai": loai0, "nguyen_van": glued}]
    out.append(("(a) glued", t))
    if loai0 == "may":
        t = copy.deepcopy(ticket)
        t["doi_tuong"] = [{"loai": loai0, "nguyen_van": glued + OBJ_P}]
        out.append(("(a2) glued+particle", t))
    t = copy.deepcopy(ticket)
    t["doi_tuong"] = [{"loai": loai0, "nguyen_van": clean}]
    out.append(("(b) clean code", t))
    t = copy.deepcopy(ticket)
    t["doi_tuong"] = []
    out.append(("(c) no object", t))
    t = copy.deepcopy(ticket)
    t["doi_tuong"] = [{"loai": other_loai, "nguyen_van": clean}]
    out.append(("(d) other loai=" + other_loai, t))
    t = copy.deepcopy(ticket)
    t["doi_tuong"] = [{"loai": loai0, "nguyen_van": glued}]
    t["thoi_gian"] = {k: "" for k in (t.get("thoi_gian") or {})}
    out.append(("(e2) glued + no time", t))
    t = copy.deepcopy(ticket)
    t["loai_cau"] = "hoi_lai"
    t["thieu"] = ["doi_tuong"]
    out.append(("(f) LLM ask-back ticket", t))
    return out


def run_one(hc, ta, ts, nr, b, cau, label, ticket):
    nv_in = [i.get("nguyen_van") for i in (ticket.get("doi_tuong") or []) if isinstance(i, dict)]
    try:
        legacy = ta.to_legacy_obj(copy.deepcopy(ticket))
    except Exception as e:  # noqa: BLE001
        print("%-26s ADAPTER-ERR %s" % (label, type(e).__name__))
        return label, "ADAPTER-ERR"
    largs = (legacy.get("args") or {}) if isinstance(legacy, dict) else {}
    kh = hc.kiem_khung(legacy, cau, {})
    kept = (kh or {}).get("doi_tuong") or []
    anch = "-"
    if nv_in:
        hc._dat_cau_hoa(cau)
        chuan = hc._chuan(cau)
        anch = repr(hc._la_chuoi_con(nv_in[0], chuan, hc._bo_dau(chuan)))
    res = "-"
    if kept and b:
        r = nr.resolve(kept, FAKE_INDEX, "TMS", b)
        res = "resolved=%s not_found=%s" % (
            [x.get("code") for x in (r.get("resolved") or [])], r.get("not_found"))
    ts.ENABLED = True
    # goi_tool_select stores the checked frame in the turn ContextVar;
    # _drop_fabricated_ticket_spans reads the frame from there, so the
    # probe must set it exactly like the live path does.
    ts._khung_luot.set(kh)
    try:
        plan = asyncio.run(ts.select(cau, {"factory_code": "TMS"}, "ko",
                                     luot={"obj": legacy, "khung": kh}))
    except Exception as e:  # noqa: BLE001
        plan = "ERR %s: %s" % (type(e).__name__, e)
    if isinstance(plan, dict):
        pargs = {k: plan.get("args", {}).get(k) for k in ("line", "equipment", "factory", "group_by")
                 if isinstance(plan.get("args"), dict) and plan["args"].get(k) not in (None, "", [])}
        ptxt = "kind=%s tool=%s missing=%s args=%s" % (
            plan.get("kind"), plan.get("tool"), plan.get("missing"), pargs)
    else:
        ptxt = "plan=%r" % (plan,)
    if isinstance(plan, dict) and plan.get("kind") == "data" and not plan.get("missing"):
        block = "NONE -> DATA"
    elif kh is None:
        block = "FRAME-NONE (kiem_khung)"
    elif nv_in and not kept:
        block = "FRAME-DROP (kiem_khung doi_tuong)"
    elif isinstance(plan, dict) and "line" in (plan.get("missing") or []) and largs.get("line"):
        block = "VALIDATE line-shape (tool_selector _validate)"
    elif isinstance(plan, dict) and "may" in (plan.get("missing") or []) and kept and not ((plan.get("khung") or {}).get("doi_tuong")):
        block = "DROP-FABRICATED E296 (tool_selector _drop_fabricated_ticket_spans)"
    elif isinstance(plan, dict) and "may" in (plan.get("missing") or []):
        block = "VALIDATE requires_one may (tool_selector _validate)"
    elif isinstance(plan, dict) and plan.get("missing"):
        block = "PLAN missing=%s" % (plan.get("missing"),)
    else:
        block = "OTHER plan=%s" % (ptxt,)
    print("%-26s nv_in=%-22s largs=%-42s anchor=%-24s kept=%-40s resolve[%s] plan[%s] => %s" % (
        label, repr(nv_in), repr({k: largs.get(k) for k in ("line", "equipment") if largs.get(k)}),
        anch, repr(kept), res, ptxt, block))
    return label, block



def main():
    from app.planner import hieu_cau as hc
    from app.planner import node_resolver as nr
    from app.planner import ticket_adapter as ta
    from app.planner import tool_selector as ts
    b = load_b()
    try:
        recs = load_real()
    except Exception as e:  # noqa: BLE001
        print("REAL TICKETS NOT READABLE (%s: %s) - CAN-S2: S2 to re-run with luot.jsonl present"
              % (type(e).__name__, e))
        return
    rows = []
    for qid, (name, glued, clean, other) in QUESTIONS.items():
        if qid not in recs:
            print("MISSING real record %s" % qid)
            continue
        cau, ticket = recs[qid]
        print("=" * 120)
        print("%s %s" % (name, cau))
        for label, t in variants(ticket, glued, clean, other):
            rows.append((name + " " + label, run_one(hc, ta, ts, nr, b, cau, name + " " + label, t)[1]))
    print("=" * 120)
    for name, block in rows:
        print("ROW %-34s %s" % (name, block))


if __name__ == "__main__":
    main()

