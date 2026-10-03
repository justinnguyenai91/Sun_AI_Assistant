# -*- coding: utf-8 -*-
"""Bo cham chat luong cau tra loi cua Sun.

Cham 5 mat moi cau: dung loai du lieu · dung tham so (nha may, ky, chieu nhom)
· SO KHOP dap an tinh doc lap · dung ngon ngu · tu choi/hoi lai dung luc.

Chay:
  python run_eval.py --cases cases_a.yaml                  # lop A (offline, phat lai)
  python run_eval.py --cases cases_b.yaml --live           # lop B (du lieu song)
  python run_eval.py --cases . --only A03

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
        factory = self.case.get("factory") or self.filters.get("factoryCode")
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


def ask(base: str, key: str, case: dict, timeout: float) -> dict:
    ctx = {"session_id": case.get("session") or ("EV-%s-%s" % (case["id"], uuid.uuid4().hex[:4])),
           "locale": case.get("locale", "vi"),
           "userId": "eval@dongjin.vn", "userName": "Eval"}
    if case.get("factory"):
        ctx["factoryCode"] = case["factory"]
    if case.get("mes_token"):
        ctx["mesToken"] = case["mes_token"]
    body = {"input": case["question"], "context": ctx}
    r = httpx.post(base + "/analyze", json=body, headers={"Authorization": "Bearer " + key}, timeout=timeout)
    r.raise_for_status()
    return r.json()


def load_cases(path: str) -> list:
    files = []
    if os.path.isdir(path):
        files = sorted(glob.glob(os.path.join(path, "cases_*.yaml")))
    else:
        files = [path if os.path.isabs(path) else os.path.join(HERE, path)]
    cases = []
    for f in files:
        with open(f, encoding="utf-8") as fh:
            doc = yaml.safe_load(fh) or {}
        for c in doc.get("cases") or []:
            c.setdefault("factory", (doc.get("meta") or {}).get("factory"))
            c["_file"] = os.path.basename(f)
            cases.append(c)
    return cases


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

    cases = load_cases(args.cases)
    if args.only:
        cases = [c for c in cases if c["id"] == args.only]
    if not cases:
        print("khong co cau nao de cham")
        return 1

    os.makedirs(REPORT_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    results = []
    print("Cham %d cau tren %s\n" % (len(cases), args.base_url))

    for i, case in enumerate(cases, 1):
        t0 = time.time()
        errs, resp = [], {}
        try:
            resp = ask(args.base_url, args.api_key, case, args.timeout)
            ck = Checker(case, resp)
            for name, spec in (case.get("expect") or {}).items():
                fn = getattr(ck, name, None)
                if fn is None:
                    errs.append("kiem tra khong ro: %s" % name)
                    continue
                errs.extend(fn(spec))
        except Exception as e:
            errs.append("loi goi Sun: %s" % e)
        dt = time.time() - t0
        ok = not errs
        results.append({"id": case["id"], "question": case["question"], "file": case.get("_file"),
                        "ok": ok, "errors": errs, "seconds": round(dt, 1),
                        "entity": (resp.get("decision") or {}).get("entity"),
                        "rows": len((resp.get("planner_result") or {}).get("data") or []),
                        "usage": resp.get("usage")})
        print("%s %-6s %-58s %4.1fs%s" % ("OK  " if ok else "SAI ", case["id"], case["question"][:58], dt,
                                          "" if ok else "\n      - " + "\n      - ".join(errs)))
        if args.delay:
            time.sleep(args.delay)

    passed = sum(1 for r in results if r["ok"])
    score = passed / len(results) * 100
    tok = sum((r.get("usage") or {}).get("total_tokens") or 0 for r in results)
    print("\nDIEM: %d/%d = %.1f%% · token: %d · thoi gian trung binh: %.1fs"
          % (passed, len(results), score, tok, sum(r["seconds"] for r in results) / len(results)))

    rep = {"time": stamp, "base_url": args.base_url, "score": score, "passed": passed,
           "total": len(results), "tokens": tok, "results": results}
    with open(os.path.join(REPORT_DIR, "eval_%s.json" % stamp), "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    lines = ["# Ket qua eval %s" % stamp, "",
             "**Diem: %.1f%%** (%d/%d) · token %d" % (score, passed, len(results), tok), "",
             "| Cau | Hoi | Ket qua | Loi |", "|---|---|---|---|"]
    for r in results:
        lines.append("| %s | %s | %s | %s |" % (r["id"], r["question"][:60],
                                                "dat" if r["ok"] else "**sai**",
                                                "<br>".join(r["errors"])[:300]))
    with open(os.path.join(REPORT_DIR, "eval_%s.md" % stamp), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("Bao cao: reports/eval_%s.md" % stamp)
    return 1 if score < args.min_score else 0


if __name__ == "__main__":
    sys.exit(main())
