# -*- coding: utf-8 -*-
"""Runner for the dot-14 prompt DO case list (KHOAN-E624-DO-DOT14-DS).

Dry mode (--kho, default): no LLM call. Validates the case list and
prints the per-group counts plus the token estimate per variant.
Real mode (--that): calls the real ticket analysis function used in
production, app.planner.tool_selector.goi_tool_select, one LLM call
per case, compares the returned ticket with each case ky_vong, and
prints a DAT/SAI table per group. Only the co_d5 variant can run on
this tree (it is the prompt this tree builds); for prod / khong_d5,
S2 checks out that prompt and re-runs this script there.

Run (from the Backend directory):
  python tests/do_dot14_chay.py --kho
  python tests/do_dot14_chay.py --that --bien-the co_d5
"""
import argparse
import asyncio
import json
import os
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)

NHOM = ("a_gon", "b_e92", "c_p1_p2", "d_bo_co_san")
NGON_NGU = ("vi", "en", "ko")
ALIASES = {"loai_cau": ("loai_cau", "kind"), "cong_cu": ("cong_cu", "tool"),
           "nha_may": ("nha_may", "factory_code", "factory"),
           "tham_chieu": ("tham_chieu",), "thieu": ("thieu",),
           "chia_theo": ("chia_theo", "group_by")}


def load_ds(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def validate(ds):
    errs = []
    cases = ds.get("cases")
    if not isinstance(cases, list) or not cases:
        return ["cases is empty or not a list"]
    seen = set()
    for i, c in enumerate(cases):
        tag = c.get("id", "#%d" % i)
        if c.get("id") in seen:
            errs.append("%s: duplicate id" % tag)
        seen.add(c.get("id"))
        for k in ("id", "nhom", "cau", "ngon_ngu", "ky_vong", "nguon"):
            if not c.get(k):
                errs.append("%s: missing %s" % (tag, k))
        if c.get("nhom") not in NHOM:
            errs.append("%s: unknown nhom %r" % (tag, c.get("nhom")))
        if c.get("ngon_ngu") not in NGON_NGU:
            errs.append("%s: unknown ngon_ngu %r" % (tag, c.get("ngon_ngu")))
        if not isinstance(c.get("ky_vong"), dict) or not c.get("ky_vong"):
            errs.append("%s: ky_vong is empty" % tag)
    return errs


def token_vao(system_chars, ticket_chars, user_chars):
    return int(round((system_chars + ticket_chars + user_chars) / 4.0))


def print_cost(ds):
    u = ds["uoc_tinh_token"]
    n = len(ds["cases"])
    print("cases=%d variants=%d calls=%d" % (n, len(ds["bien_the"]), n * len(ds["bien_the"])))
    for v in ds["bien_the"]:
        tin = token_vao(v["system_chars"], ds["ticket_fmt_chars"], ds["user_block_chars_uoc"])
        print("%-9s in/call=%d in_total=%d out_total=%d" % (
            v["id"], tin, tin * n, u["token_ra_moi_luot_uoc"] * n))
    print("total tokens all variants=%d" % u["token_tong"])
    g = ds.get("gia") or {}
    if g.get("usd_per_million_input") is None:
        print("USD: n/a (no Groq rate in repo; CAN-S2) — 0.40 USD target "
              "holds iff blended rate <= 0.20 USD/1M tokens")
    else:
        tot = (u["token_vao_tong"] * g["usd_per_million_input"]
               + u["token_ra_tong"] * g["usd_per_million_output"]) / 1e6
        print("USD total=%.3f" % tot)

def _scopes(obj):
    out = [obj]
    for k in ("args", "ticket", "phieu"):
        if isinstance(obj.get(k), dict):
            out.append(obj[k])
    return out


def _get(obj, key):
    if key == "thoi_gian_kieu":
        for s in _scopes(obj):
            t = s.get("thoi_gian")
            if isinstance(t, dict) and t.get("kieu") is not None:
                return t.get("kieu")
            if s.get("thoi_gian_kieu") is not None:
                return s.get("thoi_gian_kieu")
        return None
    if key in ("thoi_gian_tu", "thoi_gian_den"):
        want = ("tu", "from", "tu_ngay") if key.endswith("tu") else ("den", "to", "den_ngay")
        for s in _scopes(obj):
            t = s.get("thoi_gian")
            if isinstance(t, dict):
                for w in want:
                    if t.get(w) is not None:
                        return t.get(w)
            if s.get(key) is not None:
                return s.get(key)
        return None
    parts = key.split(".")
    for name in ALIASES.get(parts[0], (parts[0],)):
        for s in _scopes(obj):
            cur = s.get(name)
            ok = cur is not None
            for p in parts[1:]:
                cur = cur.get(p) if isinstance(cur, dict) else None
                ok = cur is not None
            if ok:
                return cur
    return None


def _match(key, exp, obj):
    if key.endswith("_khac"):
        return _get(obj, key[:-5]) != exp
    got = _get(obj, key)
    if exp is None:
        return got in (None, "", [], {})
    if key == "doi_tuong" and isinstance(exp, list):
        got = got or []
        return all(any(e.get("nguyen_van", "") in str(g.get("nguyen_van", ""))
                       for g in got if isinstance(g, dict)) for e in exp)
    if isinstance(exp, list):
        return sorted(map(str, got or [])) == sorted(map(str, exp))
    if isinstance(exp, str) and isinstance(got, str):
        return exp in got
    return got == exp


def compare(obj, ky_vong):
    bad = [k for k, v in ky_vong.items() if not _match(k, v, obj)]
    return bad


def build_ctx(case):
    hist = []
    for t in case.get("lich_su") or []:
        hist.append({"question": t.get("cau", ""),
                     "answer": {"kind": t.get("loai_cau"), "tool": t.get("cong_cu")}})
    ctx = {"history": hist}
    fac = (case.get("lich_su") or [{}])[-1].get("nha_may") or case.get("ky_vong", {}).get("nha_may")
    if fac:
        ctx["factory_code"] = fac
    return ctx


async def run_real(ds, cases, variant):
    from app.ai import groq_keys
    from app.planner import tool_selector as ts
    if not groq_keys.has_keys():
        print("STUB: no Groq keys in this workspace; S2 runs --that on host 113")
        return 2
    fails = 0
    per = {g: [0, 0] for g in NHOM}
    for c in cases:
        r = await ts.goi_tool_select(c["cau"], build_ctx(c), c["ngon_ngu"])
        obj = r.get("obj") or {}
        bad = compare(obj, c["ky_vong"]) if not r.get("loi") else ["llm_loi=%s" % r.get("loi")]
        per[c["nhom"]][1] += 1
        if bad:
            fails += 1
            print("SAI %s %s -> %s (got %s)" % (c["id"], bad, c["ky_vong"], obj))
        else:
            per[c["nhom"]][0] += 1
    for g in NHOM:
        print("%-11s DAT %d/%d" % (g, per[g][0], per[g][1]))
    print("TOTAL DAT %d/%d variant=%s" % (len(cases) - fails, len(cases), variant))
    return 1 if fails else 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--ds", default=os.path.join(os.path.dirname(__file__), "do_dot14_ds.json"))
    ap.add_argument("--kho", action="store_true", default=True)
    ap.add_argument("--that", dest="kho", action="store_false")
    ap.add_argument("--bien-the", default="co_d5", choices=["prod", "khong_d5", "co_d5"])
    ap.add_argument("--chi-ids", default="")
    a = ap.parse_args(argv)
    ds = load_ds(a.ds)
    errs = validate(ds)
    if errs:
        print("DS INVALID:")
        [print(" - " + e) for e in errs]
        return 1
    cases = ds["cases"]
    if a.chi_ids:
        want = set(a.chi_ids.split(","))
        cases = [c for c in cases if c["id"] in want]
    print("groups: " + ", ".join("%s=%d" % (g, sum(1 for c in cases if c["nhom"] == g)) for g in NHOM))
    if a.kho:
        print_cost(ds)
        print("DRY OK — no LLM call")
        return 0
    if a.bien_the != "co_d5":
        print("STUB: variant %s needs its own prompt checkout; S2 checks out that prompt and re-runs --that" % a.bien_the)
        return 2
    return asyncio.run(run_real(ds, cases, a.bien_the))


if __name__ == "__main__":
    sys.exit(main())

