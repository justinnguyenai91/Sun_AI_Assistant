# -*- coding: utf-8 -*-
"""Bo cham chat luong cau tra loi cua Sun.

Cham 5 mat moi cau: dung loai du lieu · dung tham so (nha may, ky, chieu nhom)
· SO KHOP dap an tinh doc lap · dung ngon ngu · tu choi/hoi lai dung luc.

Chay:
  python run_eval.py --cases cases_a.yaml                  # lop A (offline, phat lai)
  python run_eval.py --cases cases_b.yaml --live           # lop B (du lieu song)
  python run_eval.py --cases . --only A03
  python run_eval.py --cases cases_hoithoai.yaml --only H03   # B53a: ca mot chuoi hoi thoai

Ma thoat khac 0 khi diem duoi nguong -> dung duoc de chan release.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
import time
import unicodedata
import uuid
from datetime import datetime

import httpx
import yaml

import expected as exp

HERE = os.path.dirname(os.path.abspath(__file__))
REPORT_DIR = os.path.join(HERE, "reports")

_HANGUL = re.compile(r"[가-힣]")
_VI_ONLY = re.compile(r"[ăâđêôơưĂÂĐÊÔƠƯàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]")


def detect_lang(text: str) -> str:
    t = str(text or "")
    if _HANGUL.search(t):
        return "ko"
    if _VI_ONLY.search(t):
        return "vi"
    return "en"


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        s = v.strip().replace(",", "").rstrip("%")
        try:
            return float(s)
        except ValueError:
            return None
    return None


class Checker:
    """Moi phuong thuc tra ve danh sach loi (rong = dat)."""

    def __init__(self, case: dict, resp: dict):
        self.case = case
        self.resp = resp
        self.decision = resp.get("decision") or {}
        self.filters = self.decision.get("filters") or {}
        self.rows = ((resp.get("planner_result") or {}).get("data")) or []
        self.blocks = resp.get("blocks") or []
        self.text = resp.get("chat_text") or ""

    # --- tham so ---------------------------------------------------------
    def entity(self, want) -> list:
        got = self.decision.get("entity")
        want_list = want if isinstance(want, list) else [want]
        return [] if got in want_list else ["loai du lieu: can %s, nhan %s" % (want, got)]

    def group_by_contains(self, want) -> list:
        gb = self.decision.get("group_by")
        gb = gb if isinstance(gb, list) else ([gb] if gb else [])
        miss = [d for d in (want if isinstance(want, list) else [want]) if d not in gb]
        return ["thieu chieu nhom %s (nhan %s)" % (miss, gb)] if miss else []

    def period(self, want: dict) -> list:
        errs = []
        for k in ("from", "to"):
            if k in want and str(self.filters.get(k) or "") != str(want[k]):
                errs.append("ky %s: can %s, nhan %s" % (k, want[k], self.filters.get(k)))
        return errs

    def factory(self, want) -> list:
        got = self.filters.get("factoryCode")
        return [] if got == want else ["nha may: can %s, nhan %s" % (want, got)]

    def bo_loc(self, want: dict) -> list:
        """B07b: bo loc ma tu ten goi. Gia tri null = khoa do KHONG duoc co (1457 khong kem lineCode).
        Ten KHONG la `filters`: self.filters (dict bo loc) se che mat phuong thuc, getattr tra dict."""
        errs = []
        for k, v in (want or {}).items():
            got = self.filters.get(k)
            if v is None:
                if got not in (None, "", []):
                    errs.append("bo loc %s phai trong, nhan %s" % (k, got))
            elif str(got or "") != str(v):
                errs.append("bo loc %s: can %s, nhan %s" % (k, v, got))
        return errs

    def hoi_ten_goi(self, want) -> list:
        """B07b: ten goi nhieu ma -> needs_name, name_options DU dung cac ma (thieu / thua mot ma la sai), kem
        khoi clarify field=ten_goi cho FE."""
        if not self.resp.get("needs_name"):
            return ["can hoi lai ten goi (needs_name), nhan %s" % (self.resp.get("needs_name"),)]
        got = sorted(str(o.get("value")) for o in (self.resp.get("name_options") or []) if isinstance(o, dict))
        errs = []
        if got != sorted(str(x) for x in (want or [])):
            errs.append("lua chon ten goi: can %s, nhan %s" % (sorted(str(x) for x in want or []), got))
        if not any(b.get("type") == "clarify" and b.get("field") == "ten_goi" for b in self.blocks):
            errs.append("thieu khoi clarify field=ten_goi")
        return errs

    # --- hinh dang -------------------------------------------------------
    def min_rows(self, n) -> list:
        return [] if len(self.rows) >= n else ["can it nhat %s dong, nhan %d" % (n, len(self.rows))]

    def max_rows(self, n) -> list:
        return [] if len(self.rows) <= n else ["chi duoc toi da %s dong, nhan %d" % (n, len(self.rows))]

    def required_columns(self, cols) -> list:
        have = set()
        for r in self.rows:
            if isinstance(r, dict):
                have |= set(r.keys())
        miss = [c for c in cols if c not in have]
        return ["thieu cot %s" % miss] if miss else []

    def blocks_contain(self, types) -> list:
        got = {b.get("type") for b in self.blocks}
        miss = [t for t in types if t not in got]
        return ["thieu khoi %s (co %s)" % (miss, sorted(got))] if miss else []

    def text_contains_any(self, words) -> list:
        low = self.text.lower()
        return [] if any(str(w).lower() in low for w in words) else ["cau tra loi khong nhac toi %s" % words]

    def text_not_contains(self, words) -> list:
        low = self.text.lower()
        hit = [w for w in words if str(w).lower() in low]
        return ["cau tra loi khong duoc nhac %s" % hit] if hit else []

    def language(self, want) -> list:
        got = detect_lang(self.text)
        return [] if got == want else ["ngon ngu: can %s, nhan %s" % (want, got)]

    # --- hanh vi ---------------------------------------------------------
    def behavior(self, want) -> list:
        types = {b.get("type") for b in self.blocks}
        err = str(self.resp.get("error") or "")
        if want == "abstain":
            ok = (not self.rows) and (self.text.strip() != "")
            return [] if ok else ["can tu choi (khong do bang), nhan %d dong" % len(self.rows)]
        if want == "clarify":
            return [] if "clarify" in types or self.resp.get("needs_factory") else ["can hoi lai, nhan %s" % sorted(types)]
        if want == "no_permission":
            return [] if err == "no_permission" else ["can bao khong co quyen, nhan error=%s" % (err or "khong co")]
        if want == "data":
            return [] if self.rows else ["can co du lieu, nhan bang rong"]
        return ["khong hieu hanh vi can kiem: %s" % want]

    # --- so lieu ---------------------------------------------------------
    def numbers(self, spec: dict) -> list:
        # Lop B ghi du lieu ngay trong luc cham -> phai doc lai thu muc ban ghi,
        # khong dung ban da nho trong bo dem tu cau truoc.
        exp._INDEX.clear()
        # B53a: chuoi hoi thoai doi nha may giua chung ("con DJVN thi sao?") -> dap an theo nha may trong spec,
        # con context gui Sun van la nha may cua chuoi (FE khong tu doi nha may theo cau nguoi dung go).
        factory = spec.get("factory") or self.case.get("factory") or self.filters.get("factoryCode")
        want = exp.compute(spec["fn"], factory, spec.get("args") or {})
        key_col = spec.get("key_col")
        mapping = spec["map"]                      # ten trong dap an -> ten cot cua Sun
        tol = float(spec.get("tolerance", 0.5))
        top = int(spec.get("top", 0))              # chi kiem N khoa lon nhat
        errs = []

        if key_col is None:                        # tong toan bang
            got_row = {}
            for r in self.rows:
                for k, v in (r or {}).items():
                    n = _num(v)
                    if n is not None:
                        got_row[k] = got_row.get(k, 0.0) + n
            pairs = [(mapping[m], want["_total"][m], got_row.get(mapping[m])) for m in mapping]
        else:
            keys = list(want.keys())
            if top:
                first = list(mapping.keys())[0]
                keys = sorted(keys, key=lambda k: -want[k][first])[:top]
            pairs = []
            for k in keys:
                row = next((r for r in self.rows if str(r.get(key_col)) == str(k)), None)
                if row is None:
                    errs.append("thieu dong %s=%s" % (key_col, k))
                    continue
                for m, col in mapping.items():
                    pairs.append(("%s[%s]" % (col, k), want[k][m], _num(row.get(col))))

        for label, w, g in pairs:
            if g is None:
                errs.append("khong tim thay so cho %s (can %.2f)" % (label, w))
            elif abs(g - w) > max(tol, abs(w) * 0.001):
                errs.append("%s: can %.2f, nhan %.2f" % (label, w, g))
        return errs


def ask(base: str, key: str, case: dict, timeout: float, session_id: str | None = None,
        context_extra: dict | None = None) -> dict:
    """session_id: B53a — moi luot cua mot chuoi gui CUNG mot phien, Sun moi nho duoc cau truoc.
    context_extra: tron vao context nhu FE gui (vd ten_goi = danh sach ma nguoi dung bam o khoi clarify)."""
    ctx = {"session_id": session_id or case.get("session") or ("EV-%s-%s" % (case["id"], uuid.uuid4().hex[:4])),
           "locale": case.get("locale", "vi"),
           "userId": "eval@dongjin.vn", "userName": "Eval"}
    if case.get("factory"):
        ctx["factoryCode"] = case["factory"]
    if case.get("mes_token"):
        ctx["mesToken"] = case["mes_token"]
    if context_extra:
        ctx.update(context_extra)
    body = {"input": case["question"], "context": ctx}
    r = httpx.post(base + "/analyze", json=body, headers={"Authorization": "Bearer " + key}, timeout=timeout)
    r.raise_for_status()
    return r.json()


def _files(path: str) -> list:
    if os.path.isdir(path):
        return sorted(glob.glob(os.path.join(path, "cases_*.yaml")))
    return [path if os.path.isabs(path) else os.path.join(HERE, path)]


def load_suite(path: str) -> tuple:
    """(cases, chains). Chuoi (B53a): `chains: [{id, factory?, locale?, turns: [{question, context_extra?, expect}]}]`.
    Moi luot thanh mot dict giong mot cau cu (id = '<chuoi>.<so luot>') de dung lai nguyen Checker."""
    cases, chains = [], []
    for f in _files(path):
        with open(f, encoding="utf-8") as fh:
            doc = yaml.safe_load(fh) or {}
        meta = doc.get("meta") or {}
        for c in doc.get("cases") or []:
            c.setdefault("factory", meta.get("factory"))
            c["_file"] = os.path.basename(f)
            cases.append(c)
        for ch in doc.get("chains") or []:
            fac = ch.get("factory") or meta.get("factory")
            turns = []
            for i, t in enumerate(ch.get("turns") or [], 1):
                turn = dict(t)
                turn["id"] = "%s.%d" % (ch["id"], i)
                turn["factory"] = fac
                turn.setdefault("locale", ch.get("locale", "vi"))
                turn["_file"] = os.path.basename(f)
                turns.append(turn)
            chains.append({"id": ch["id"], "topic": ch.get("topic", ""), "factory": fac,
                           "_file": os.path.basename(f), "turns": turns})
    return cases, chains


def load_cases(path: str) -> list:
    return load_suite(path)[0]


MISSING_LOG = os.path.join(HERE, "snapshots", "missing.log")


def _missing_lines() -> int:
    try:
        with open(MISSING_LOG, encoding="utf-8") as f:
            return sum(1 for _ in f)
    except OSError:
        return 0


def _is_429(e: Exception | None, resp: dict) -> bool:
    if isinstance(e, httpx.HTTPStatusError) and e.response is not None and e.response.status_code == 429:
        return True
    err = str((resp or {}).get("error") or "")
    return "429" in err or "rate_limit" in err.lower()


def run_one(base: str, key: str, case: dict, timeout: float, session_id: str | None = None,
            context_extra: dict | None = None) -> dict:
    """Hoi + cham mot cau / mot luot. Tach rieng 'thieu ban ghi' (MES phat lai tra 599, them dong vao missing.log)
    va 429: hai loai nay la loi moi truong do, khong phai Sun tra loi sai -> bao cao phai dem rieng."""
    t0 = time.time()
    errs, resp, exc = [], {}, None
    miss0 = _missing_lines()
    try:
        resp = ask(base, key, case, timeout, session_id=session_id, context_extra=context_extra)
        ck = Checker(case, resp)
        for name, spec in (case.get("expect") or {}).items():
            fn = getattr(ck, name, None)
            if fn is None:
                errs.append("kiem tra khong ro: %s" % name)
                continue
            errs.extend(fn(spec))
    except Exception as e:
        exc = e
        errs.append("loi goi Sun: %s" % e)
    dt = time.time() - t0
    missing = _missing_lines() > miss0 or "599" in str((resp or {}).get("error") or "")
    return {"id": case["id"], "question": case["question"], "file": case.get("_file"),
            "ok": not errs, "errors": errs, "seconds": round(dt, 1),
            "missing": bool(missing), "rate_limited": _is_429(exc, resp),
            "entity": (resp.get("decision") or {}).get("entity"),
            "rows": len((resp.get("planner_result") or {}).get("data") or []),
            "usage": resp.get("usage")}


def run_chain(base: str, key: str, chain: dict, timeout: float, delay: float = 0.0, on_turn=None) -> dict:
    """Chay het cac luot voi CUNG session_id; luot truoc sai van chay tiep luot sau (do duoc tung luot)."""
    sid = "EVH-%s-%s" % (chain["id"], uuid.uuid4().hex[:6])
    out = []
    for turn in chain["turns"]:
        r = run_one(base, key, turn, timeout, session_id=sid, context_extra=turn.get("context_extra"))
        r["session_id"] = sid
        out.append(r)
        if on_turn:
            on_turn(r)
        if delay:
            time.sleep(delay)
    return {"id": chain["id"], "topic": chain.get("topic", ""), "session_id": sid, "turns": out,
            "ok": all(t["ok"] for t in out)}


def score_chains(chain_results: list) -> dict:
    """Diem theo luot, rieng luot 2-4 (can nho ngu canh), theo chuoi (moi luot dat), dem rieng thieu ban ghi / 429."""
    turns = [t for c in chain_results for t in c["turns"]]
    later = [t for c in chain_results for t in c["turns"][1:4]]

    def pct(a, b):
        return round(a / b * 100, 1) if b else 0.0

    tp = sum(1 for t in turns if t["ok"])
    lp = sum(1 for t in later if t["ok"])
    cp = sum(1 for c in chain_results if c["turns"] and all(t["ok"] for t in c["turns"]))
    return {"turns_passed": tp, "turns_total": len(turns), "turn_score": pct(tp, len(turns)),
            "later_passed": lp, "later_total": len(later), "later_score": pct(lp, len(later)),
            "chains_passed": cp, "chains_total": len(chain_results), "chain_score": pct(cp, len(chain_results)),
            "missing": sum(1 for t in turns if t.get("missing")),
            "rate_limited": sum(1 for t in turns if t.get("rate_limited"))}


def _print_result(r: dict) -> None:
    tag = "OK  " if r["ok"] else "SAI "
    note = (" [thieu ban ghi]" if r.get("missing") else "") + (" [429]" if r.get("rate_limited") else "")
    print("%s %-8s %-56s %4.1fs%s%s" % (tag, r["id"], r["question"][:56], r["seconds"], note,
                                       "" if r["ok"] else "\n      - " + "\n      - ".join(r["errors"])))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="cases_a.yaml")
    ap.add_argument("--base-url", default=os.getenv("SUN_BASE_URL", "http://localhost:18081"))
    ap.add_argument("--api-key", default=os.getenv("SUN_API_KEY", "mes-8a8fa367d533d6a79dbef0a481635052"))
    ap.add_argument("--only", default=None)
    ap.add_argument("--timeout", type=float, default=300)
    ap.add_argument("--delay", type=float, default=0.0)
    ap.add_argument("--min-score", type=float, default=0.0, help="duoi nguong nay -> ma thoat 1")
    args = ap.parse_args()

    cases, chains = load_suite(args.cases)
    if args.only:
        # --only nhan ca id cau le lan id chuoi (chay ca chuoi, khong cat le mot luot: luot 2 can luot 1)
        cases = [c for c in cases if c["id"] == args.only]
        chains = [c for c in chains if c["id"] == args.only]
    if not cases and not chains:
        print("khong co cau nao de cham")
        return 1

    os.makedirs(REPORT_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    results = []
    chain_results = []
    n_turns = sum(len(c["turns"]) for c in chains)
    print("Cham %d cau + %d chuoi (%d luot) tren %s\n" % (len(cases), len(chains), n_turns, args.base_url))

    for case in cases:
        r = run_one(args.base_url, args.api_key, case, args.timeout)
        results.append(r)
        _print_result(r)
        if args.delay:
            time.sleep(args.delay)

    for ch in chains:
        print("--- chuoi %s: %s" % (ch["id"], ch.get("topic", "")))
        cr = run_chain(args.base_url, args.api_key, ch, args.timeout, args.delay, on_turn=_print_result)
        chain_results.append(cr)
        results.extend(cr["turns"])

    passed = sum(1 for r in results if r["ok"])
    score = passed / len(results) * 100
    tok = sum((r.get("usage") or {}).get("total_tokens") or 0 for r in results)
    print("\nDIEM: %d/%d = %.1f%% · token: %d · thoi gian trung binh: %.1fs"
          % (passed, len(results), score, tok, sum(r["seconds"] for r in results) / len(results)))
    sc = score_chains(chain_results) if chain_results else None
    if sc:
        print("HOI THOAI: luot %d/%d = %.1f%% · luot 2-4 %d/%d = %.1f%% · chuoi dat het %d/%d = %.1f%%"
              % (sc["turns_passed"], sc["turns_total"], sc["turn_score"], sc["later_passed"], sc["later_total"],
                 sc["later_score"], sc["chains_passed"], sc["chains_total"], sc["chain_score"]))
        print("  luot thieu ban ghi (599/missing.log): %d · luot loi 429: %d" % (sc["missing"], sc["rate_limited"]))

    rep = {"time": stamp, "base_url": args.base_url, "score": score, "passed": passed,
           "total": len(results), "tokens": tok, "results": results}
    if sc:
        rep["chains"] = {"summary": sc, "results": [{k: v for k, v in c.items() if k != "turns"}
                                                    for c in chain_results]}
    with open(os.path.join(REPORT_DIR, "eval_%s.json" % stamp), "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    lines = ["# Ket qua eval %s" % stamp, "",
             "**Diem: %.1f%%** (%d/%d) · token %d" % (score, passed, len(results), tok), ""]
    if sc:
        lines += ["**Hoi thoai:** luot %.1f%% (%d/%d) · luot 2-4 %.1f%% (%d/%d) · chuoi %.1f%% (%d/%d) · "
                  "thieu ban ghi %d · 429 %d" % (sc["turn_score"], sc["turns_passed"], sc["turns_total"],
                                                 sc["later_score"], sc["later_passed"], sc["later_total"],
                                                 sc["chain_score"], sc["chains_passed"], sc["chains_total"],
                                                 sc["missing"], sc["rate_limited"]), "",
                  "| Chuoi | Chu de | Ket qua |", "|---|---|---|"]
        for c in chain_results:
            lines.append("| %s | %s | %s |" % (c["id"], c.get("topic", ""), "dat" if c["ok"] else "**sai**"))
        lines.append("")
    lines += ["| Cau | Hoi | Ket qua | Loi |", "|---|---|---|---|"]
    for r in results:
        flag = (" (thieu ban ghi)" if r.get("missing") else "") + (" (429)" if r.get("rate_limited") else "")
        lines.append("| %s | %s | %s%s | %s |" % (r["id"], r["question"][:60],
                                                  "dat" if r["ok"] else "**sai**", flag,
                                                  "<br>".join(r["errors"])[:300]))
    with open(os.path.join(REPORT_DIR, "eval_%s.md" % stamp), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("Bao cao: reports/eval_%s.md" % stamp)
    return 1 if score < args.min_score else 0


if __name__ == "__main__":
    sys.exit(main())
