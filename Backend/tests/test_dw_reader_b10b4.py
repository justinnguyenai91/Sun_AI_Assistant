# -*- coding: utf-8 -*-
"""B10b4 — canh chu thich quanh wait_for(sem.acquire()) trong dw_reader.py.

Chay: python tests/test_dw_reader_b10b4.py (tu thu muc Backend).
Khong DB, khong Docker, khong import dw_reader (chi doc nguon + ast.parse).
Ky vong lay tu de B10b4: khoi chu thich ngay tren loi goi wait_for(sem.acquire())
khong con cau "Python >= 3.12:" tron (khong dieu kien), phai nhac 3.11 (prod) va ghi
"chua kiem" cho cho chua chac; loi goi wait_for acquire van con (khong doi logic).
"""
import ast
import os
import sys

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(BACKEND)
sys.path.insert(0, BACKEND)

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


DUONG = os.path.join(ROOT, "Backend", "app", "adapters", "dw_reader.py")
with open(DUONG, encoding="utf-8") as f:
    dong = f.read().splitlines()

vi_tri = [i for i, d in enumerate(dong) if "wait_for(sem.acquire()" in d]
check("B10b4: tim thay wait_for(sem.acquire())", len(vi_tri) >= 1)
if vi_tri:
    i = vi_tri[0]
    khoi = []
    j = i - 1
    while j >= 0 and dong[j].strip().startswith("#"):
        khoi.append(dong[j])
        j -= 1
    khoi = "\n".join(reversed(khoi))
    check("B10b4: co khoi chu thich ngay tren wait_for(sem.acquire())", bool(khoi))
    check("B10b4: khoi chu thich khong con cau 'Python >= 3.12:' tron (%r)" % khoi,
          "Python >= 3.12:" not in khoi)
    check("B10b4: khoi chu thich nhac 3.11", "3.11" in khoi)
    check("B10b4: khoi chu thich ghi 'chua kiem' cho cho chua chac", "chua kiem" in khoi.lower())

with open(DUONG, encoding="utf-8") as f:
    cay = ast.parse(f.read())


def _co_acquire(node):
    for nd in ast.walk(node):
        if isinstance(nd, ast.Await) and isinstance(nd.value, ast.Call):
            goi = nd.value.func
            if isinstance(goi, ast.Attribute) and goi.attr == "wait_for" and nd.value.args:
                arg = nd.value.args[0]
                if isinstance(arg, ast.Call) and isinstance(arg.func, ast.Attribute) and arg.func.attr == "acquire":
                    return True
    return False

ket_noi = [nd for nd in ast.walk(cay)
            if isinstance(nd, ast.AsyncFunctionDef) and nd.name == "_ket_noi"]
check("B10b4: AST van thay ham _ket_noi", len(ket_noi) == 1)
if ket_noi:
    check("B10b4: AST _ket_noi van goi wait_for(sem.acquire())", _co_acquire(ket_noi[0]))

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
