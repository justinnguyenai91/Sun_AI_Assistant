#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""B65-5-L0: do "do day" cua he hieu cau tai mot revision git (khong checkout; chi doc bang git show).

  python Tools/do_b65_5.py [rev] [--json]       # chay o goc repo; rev mac dinh HEAD

Tang 1-2 = file .py trong Backend/app co ten (stem) thuoc TANG12 (hieu_cau, time_expressions, thuc_the,
domain_registry, dinh_tuyen, ten_goi_map). Chi dem .py. Moi so la DEM TINH bang heuristic, khong phai do hanh vi.

(a) re.compile: so lan chuoi `re.compile(` xuat hien trong text (giong grep, gom ca chu thich/chuoi) va so loi goi
    AST `re.compile(...)` (chinh xac hon). Tach trong / ngoai tang 1-2; liet ke file ngoai tang, giam dan.
(b) Diem doc CAU GOC ngoai tang 1-2 (heuristic AST):
    - HAM: ham co tham so ten thuoc {user_input, effective_input, raw_query, question, text, cau, query} VA trong than
      (khong tinh ham long ben trong) dung tham so do (hoac bien gan tu bieu thuc co tham so, theo thu tu 1 luot) trong:
      loi goi re.<x>(...), loi goi .search/.match/.fullmatch/.findall/.finditer/.sub/.subn/.split/.startswith/.endswith
      (tham so hoac receiver la bien do), hoac `"chuoi" in bien` / `bien in ("chuoi", ...)` / `"chuoi" not in bien`.
    - TRUY CAP: x["raw_query"] / x.get("raw_query") o bat ky dau ngoai tang 1-2; x["text"] / x.get("text") khi x la
      Name/Attribute co chu "plan" trong ten.
    So dong = so dong DUY NHAT co bang chung; so ham = so ham co it nhat 1 bang chung (truy cap tinh vao ham bao quanh).
    Gioi han: bien dan xuat qua nhieu buoc / qua thuoc tinh / qua ham khac KHONG theo vet (dem thieu); ham nhan cau
    qua ten khac (vd s, msg, prompt) bi bo; so khop chuoi tren hang so khong phai cau cung khong tinh.
(c) Diem goi LLM tinh: loi goi toi client Groq that: *.chat_async(...) / *.chat_sync(...) (app/ai/groq_keys.py la noi
    duy nhat post toi api.groq.com) va *.chat.completions.create(...). Lien ke file:dong:ham bao quanh. Rieng: loi goi
    toi lop boc (_groq_chat, _groq_call, call_llm, call_llm_online, route_llm, complete, groq_llm) liet ke o muc "gian tiep"
    (khong cong don vi cung diem goi truc tiep). KHONG khang dinh so luot goi toi da / cau — chi diem goi tinh.
(d) "Bo hieu cau" con ton tai: module (theo stem file) va ham (def ten, bat ky dau) theo muc 2.2 cua
    _data/bao_cao/de-xuat-B65-5-ngang-20261021.md. Chi bao co/khong.
"""
import ast
import json
import os
import re
import subprocess
import sys
from collections import Counter

TANG12 = {"hieu_cau", "time_expressions", "thuc_the", "domain_registry", "dinh_tuyen", "ten_goi_map"}
THAM_SO_CAU = {"user_input", "effective_input", "raw_query", "question", "text", "cau", "query"}
METHOD_KHOP = {"search", "match", "fullmatch", "findall", "finditer", "sub", "subn", "split", "startswith", "endswith"}
GOI_LLM = {"chat_async", "chat_sync"}
LOP_BOC = {"_groq_chat", "_groq_call", "call_llm", "call_llm_online", "route_llm", "complete", "groq_llm"}
MODULE_BO_HIEU = ["intent_pipeline", "query_rewriter", "llm_intent_parser", "semantic_resolver", "decision_engine",
                  "hieu_cau", "dinh_tuyen", "tool_selector", "intent_parser"]
HAM_BO_HIEU = ["select", "reconcile_with_text", "_dinh_tuyen_du_phong", "_data_request_strength"]


def git(*a):
    return subprocess.run(["git"] + list(a), capture_output=True, check=True).stdout


def doc_ma(rev):
    ds = git("ls-tree", "-r", "--name-only", rev, "Backend/app").decode("utf-8").split("\n")
    out = {}
    for p in ds:
        if p.endswith(".py"):
            out[p] = git("show", "%s:%s" % (rev, p)).decode("utf-8", "replace")
    return out


def stem(p):
    return os.path.splitext(os.path.basename(p))[0]


def _ten(n):
    if isinstance(n, ast.Name):
        return n.id
    if isinstance(n, ast.Attribute):
        return n.attr
    return ""


def _dung(node, tap):
    return any(isinstance(x, ast.Name) and x.id in tap for x in ast.walk(node))


def _ham_con(fn):
    """Cac node trong than ham, khong di vao ham/lop long ben trong."""
    st = list(fn.body)
    while st:
        n = st.pop()
        yield n
        for c in ast.iter_child_nodes(n):
            if not isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
                st.append(c)


def _bang_chung_ham(fn, ten_cau):
    tap = set(ten_cau)
    nodes = sorted(_ham_con(fn), key=lambda n: (getattr(n, "lineno", 0), getattr(n, "col_offset", 0)))
    for n in nodes:  # 1 luot: bien gan tu bieu thuc co tham so thi cung la "cau"
        if isinstance(n, ast.Assign) and _dung(n.value, tap):
            for t in n.targets:
                for x in ast.walk(t):
                    if isinstance(x, ast.Name):
                        tap.add(x.id)
    dong = set()
    for n in nodes:
        if isinstance(n, ast.Call):
            f = n.func
            la_re = isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == "re"
            if la_re or (isinstance(f, ast.Attribute) and f.attr in METHOD_KHOP):
                if any(_dung(a, tap) for a in list(n.args) + [k.value for k in n.keywords]) or \
                        (isinstance(f, ast.Attribute) and _dung(f.value, tap) and not la_re):
                    dong.add(n.lineno)
        elif isinstance(n, ast.Compare):
            for op, comp in zip(n.ops, n.comparators):
                if isinstance(op, (ast.In, ast.NotIn)):
                    if isinstance(n.left, ast.Constant) and isinstance(n.left.value, str) and _dung(comp, tap):
                        dong.add(n.lineno)
                    elif _dung(n.left, tap) and isinstance(comp, (ast.Tuple, ast.List, ast.Set)) and comp.elts \
                            and all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in comp.elts):
                        dong.add(n.lineno)
    return dong


def _truy_cap(tree):
    """(dong, ten_khoa) cho x["raw_query"], x.get("raw_query"), plan["text"], plan.get("text")."""
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Subscript):
            k = n.slice
            if isinstance(k, ast.Constant) and isinstance(k.value, str):
                if k.value == "raw_query" or (k.value == "text" and "plan" in _ten(n.value).lower()):
                    out.append((n.lineno, k.value))
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get" and n.args:
            a = n.args[0]
            if isinstance(a, ast.Constant) and isinstance(a.value, str):
                if a.value == "raw_query" or (a.value == "text" and "plan" in _ten(n.func.value).lower()):
                    out.append((n.lineno, a.value))
    return out


def _ham_bao_quanh(tree):
    """Danh sach (dau, cuoi, ten) cua moi ham, de tim ham bao quanh mot dong (ham hep nhat)."""
    return [(n.lineno, getattr(n, "end_lineno", n.lineno), n.name) for n in ast.walk(tree)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]


def _bao_quanh(hams, dong):
    c = [h for h in hams if h[0] <= dong <= h[1]]
    return min(c, key=lambda h: h[1] - h[0])[2] if c else "<module>"


def do(rev):
    ma = doc_ma(rev)
    kq = {"rev": rev, "so_file_py": len(ma)}
    tang = {p for p in ma if stem(p) in TANG12}
    kq["tang12_file"] = sorted(tang)
    # (a)
    txt, ast_ = {}, {}
    cay = {}
    for p, s in ma.items():
        txt[p] = len(re.findall(r"\bre\.compile\(", s))
        try:
            cay[p] = ast.parse(s)
        except SyntaxError:
            cay[p] = None
            ast_[p] = 0
            continue
        ast_[p] = sum(1 for n in ast.walk(cay[p]) if isinstance(n, ast.Call) and _ten(n.func) == "compile"
                      and isinstance(n.func, ast.Attribute) and _ten(n.func.value) == "re")
    kq["a_re_compile"] = {
        "text_tong": sum(txt.values()), "text_tang12": sum(v for p, v in txt.items() if p in tang),
        "text_ngoai": sum(v for p, v in txt.items() if p not in tang),
        "ast_tong": sum(ast_.values()), "ast_tang12": sum(v for p, v in ast_.items() if p in tang),
        "ast_ngoai": sum(v for p, v in ast_.items() if p not in tang),
        "ngoai_theo_file": sorted(((p, v) for p, v in txt.items() if p not in tang and v), key=lambda x: (-x[1], x[0])),
    }
    # (b)
    dong_b, ham_b, loi_parse = [], set(), []
    for p, t in sorted(cay.items()):
        if p in tang:
            continue
        if t is None:
            loi_parse.append(p)
            continue
        hams = _ham_bao_quanh(t)
        for fn in ast.walk(t):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                a = fn.args
                ten = [x.arg for x in a.posonlyargs + a.args + a.kwonlyargs if x.arg in THAM_SO_CAU]
                if ten:
                    for d in _bang_chung_ham(fn, ten):
                        dong_b.append((p, d, "ham:%s" % fn.name))
                        ham_b.add((p, fn.name, fn.lineno))
        for d, k in _truy_cap(t):
            dong_b.append((p, d, "truy_cap:%s" % k))
            ham_b.add((p, _bao_quanh(hams, d), 0))
    uniq = sorted({(p, d) for p, d, _ in dong_b})
    kq["b_doc_cau_goc"] = {
        "so_dong": len(uniq), "so_ham": len({(p, h) for p, h, _ in ham_b}),
        "tu_ham": len({(p, d) for p, d, k in dong_b if k.startswith("ham:")}),
        "tu_truy_cap": len({(p, d) for p, d, k in dong_b if k.startswith("truy_cap:")}),
        "dong": ["%s:%d" % (p.replace("Backend/", ""), d) for p, d in uniq],
        "loi_parse": loi_parse,
    }
    # (c)
    truc, gian = [], []
    for p, t in sorted(cay.items()):
        if t is None:
            continue
        hams = _ham_bao_quanh(t)
        for n in ast.walk(t):
            if not isinstance(n, ast.Call):
                continue
            f = n.func
            ten = _ten(f)
            creat = (isinstance(f, ast.Attribute) and f.attr == "create"
                     and _ten(f.value) == "completions")
            if (isinstance(f, ast.Attribute) and ten in GOI_LLM) or creat:
                truc.append("%s:%d:%s" % (p.replace("Backend/", ""), n.lineno, _bao_quanh(hams, n.lineno)))
            elif ten in LOP_BOC:
                gian.append("%s:%d:%s -> %s" % (p.replace("Backend/", ""), n.lineno, _bao_quanh(hams, n.lineno), ten))
    # Noi POST that: x.post(GROQ_URL | "...chat/completions...", ...) — doc tu ma: groq_keys.py (Groq) va call_llm.py (model noi bo)
    http = []
    for p, t in sorted(cay.items()):
        if t is None:
            continue
        hams = _ham_bao_quanh(t)
        for n in ast.walk(t):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "post":
                for a in n.args[:1]:
                    la_url = any((isinstance(x, ast.Name) and x.id == "GROQ_URL") or
                                 (isinstance(x, ast.Constant) and isinstance(x.value, str) and "chat/completions" in x.value)
                                 for x in ast.walk(a))
                    if la_url:
                        http.append("%s:%d:%s" % (p.replace("Backend/", ""), n.lineno, _bao_quanh(hams, n.lineno)))
    kq["c_goi_llm"] = {"so_truc_tiep": len(truc), "truc_tiep": sorted(truc), "so_gian_tiep": len(gian),
                       "gian_tiep": sorted(gian), "noi_post_http": sorted(http)}
    # (d)
    stems = {stem(p) for p in ma}
    ham = set()
    for t in cay.values():
        if t:
            ham.update(n.name for n in ast.walk(t) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))
    # tool_selector.select: def select nam trong file stem tool_selector
    ts_select = any(t and stem(p) == "tool_selector" and any(
        isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "select" for n in ast.walk(t))
        for p, t in cay.items())
    # hieu_cau co duoc import ngoai tests khong (Backend/**.py tru Backend/tests/ va chinh file hieu_cau)
    nhap = []
    for p in git("ls-tree", "-r", "--name-only", rev, "Backend").decode("utf-8").split("\n"):
        if not p.endswith(".py") or p.startswith("Backend/tests/") or stem(p) == "hieu_cau":
            continue
        s = ma.get(p)
        if s is None:
            s = git("show", "%s:%s" % (rev, p)).decode("utf-8", "replace")
        try:
            t = ast.parse(s)
        except SyntaxError:
            continue
        for n in ast.walk(t):
            if isinstance(n, ast.ImportFrom) and ((n.module or "").split(".")[-1] == "hieu_cau" or
                                                  any(a.name == "hieu_cau" for a in n.names)):
                nhap.append("%s:%d" % (p, n.lineno))
            elif isinstance(n, ast.Import) and any(a.name.split(".")[-1] == "hieu_cau" for a in n.names):
                nhap.append("%s:%d" % (p, n.lineno))
    kq["d_bo_hieu_cau"] = {"module": {m: (m in stems) for m in MODULE_BO_HIEU},
                           "ham": {h: (h in ham) for h in HAM_BO_HIEU},
                           "tool_selector.select": ts_select, "hieu_cau_import_ngoai_tests": sorted(nhap)}
    return kq


def in_ra(kq):
    a, b, c, d = kq["a_re_compile"], kq["b_doc_cau_goc"], kq["c_goi_llm"], kq["d_bo_hieu_cau"]
    print("== B65-5-L0 do @ %s (%d file .py) ==" % (kq["rev"], kq["so_file_py"]))
    print("tang 1-2 co mat (%d file): %s" % (len(kq["tang12_file"]), ", ".join(stem(p) for p in kq["tang12_file"])))
    print("(a) re.compile  text: tong %d | tang1-2 %d | ngoai %d   (AST: tong %d | tang1-2 %d | ngoai %d)" % (
        a["text_tong"], a["text_tang12"], a["text_ngoai"], a["ast_tong"], a["ast_tang12"], a["ast_ngoai"]))
    for p, v in a["ngoai_theo_file"]:
        print("    %4d  %s" % (v, p.replace("Backend/", "")))
    print("(b) diem doc cau goc ngoai tang 1-2: %d dong / %d ham (tu ham %d dong, tu truy cap %d dong)" % (
        b["so_dong"], b["so_ham"], b["tu_ham"], b["tu_truy_cap"]))
    if b["loi_parse"]:
        print("    khong parse duoc: %s" % b["loi_parse"])
    for x in b["dong"]:
        print("    " + x)
    print("(c) diem goi LLM tinh: %d truc tiep (chat_async/chat_sync/completions.create); %d qua lop boc" % (
        c["so_truc_tiep"], c["so_gian_tiep"]))
    for x in c["truc_tiep"]:
        print("    " + x)
    print("    noi POST HTTP that (%d; moi noi lap theo key khi 429, khong phai so luot/cau):" % len(c["noi_post_http"]))
    for x in c["noi_post_http"]:
        print("    " + x)
    print("    gian tiep (khong cong don):")
    for x in c["gian_tiep"]:
        print("    " + x)
    print("(d) bo hieu cau con ton tai:")
    print("    module: " + ", ".join("%s=%s" % (k, "co" if v else "khong") for k, v in d["module"].items()))
    print("    ham   : " + ", ".join("%s=%s" % (k, "co" if v else "khong") for k, v in d["ham"].items()))
    print("    tool_selector.select=%s" % ("co" if d["tool_selector.select"] else "khong"))
    print("    hieu_cau import ngoai tests: %s" % (", ".join(d["hieu_cau_import_ngoai_tests"]) or "khong"))


def main(argv):
    js = "--json" in argv
    rest = [a for a in argv if a != "--json"]
    rev = rest[0] if rest else "HEAD"
    try:
        kq = do(rev)
    except subprocess.CalledProcessError as e:
        print("git loi (rev %r co dung khong? chay o goc repo): %s" % (rev, (e.stderr or b"").decode("utf-8", "replace")[:200]))
        return 2
    if js:
        print(json.dumps(kq, ensure_ascii=False, indent=1))
    else:
        in_ra(kq)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
