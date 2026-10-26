# -*- coding: utf-8 -*-
"""CT4e-2 phan A (canh): nguong thoi gian CPU phai do bang process_time.

Quet AST dung danh sach file da doi. Mot loi goi gio-tuong (time.time /
time.perf_counter / time.monotonic va cac bien the _ns, qua BAT KY alias
cua module time rut ra tu import cua chinh file dang quet, ke ca dang
from-import) bi coi la vi pham khi no nuoi mot nguong: dung truc tiep
trong so sanh, gan cho bien thoi gian (t0/t/_t/dt/dt1/dt2/_dt/d) roi
bien do bi so sanh, hoac nam trong cung loi goi check() voi mot so sanh.
Trong 27 file nay,
moi loi goi gio-tuong tren goc deu da duoc khao sat va deu thuoc dang
tren, nen loi goi gio-tuong con lai du chua phan loai cung bi bao vi pham
(de khong lot luoi khi doi ca t0 lan dt). File trong DE_NGUYEN duoc bo
qua khoi quet, kem ly do.

Chay: python tests/test_ct4e2_A_canh.py (tu thu muc Backend).
"""
import ast
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

FILES = [
    "test_b07c1_ma_bi_cat.py",
    "test_b09d2h.py",
    "test_b53b1_ngu_canh.py",
    "test_b53b2b_khoang_thang.py",
    "test_b53b2b_tester.py",
    "test_b53b2_chi_ra_top.py",
    "test_b58_do_moi.py",
    "test_b58_moc_tuong_doi.py",
    "test_b64_1_tester.py",
    "test_b64_3_tester.py",
    "test_b64_5c.py",
    "test_b64_5_tuan_ky.py",
    "test_b64_5_v3.py",
    "test_b65_2b_l1_tester.py",
    "test_b65_2_vong_sua.py",
    "test_b65_3_tester.py",
    "test_b65_4c.py",
    "test_b65_7_luot2b.py",
    "test_b65_7_luot2.py",
    "test_b65_7_luot4_tester.py",
    "test_b65_7_thuc_the.py",
    "test_b65_8b_b.py",
    "test_b65_8b_b_tester.py",
    "test_b65_8b.py",
    "test_b65_8c_tester.py",
    "test_b65_8d.py",
    "test_b65_8e.py",
]

# File de nguyen (khong quet): hien RONG, vi khao sat cho thay moi loi goi
# gio-tuong trong 27 file tren deu la nguong CPU thuan (ReDoS/hieu nang),
# khong co cho nao la cho that (sleep/timeout/deadline) hay timestamp/seed.
DE_NGUYEN = {}

WALL_ATTRS = ("time", "perf_counter", "monotonic",
              "time_ns", "perf_counter_ns", "monotonic_ns")
CPU_ATTRS = ("process_time", "process_time_ns")


def collect_time_names(tree):
    """Lay alias module time va ten from-import tu CHINH file dang quet.

    modules: ten bound boi `import time [as X]` o bat ky cap nao, ke ca
    cuc bo trong ham. wall_names: ten bound boi `from time import
    <ham gio-tuong> [as Y]`. cpu_names: ten bound boi `from time import
    process_time[_ns] [as Y]`. Khong liet ke tay alias: moi ten deu rut
    ra tu import trong file. process_time va sleep khong phai gio-tuong.
    """
    modules = set()
    wall_names = set()
    cpu_names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name == "time":
                    modules.add(a.asname or a.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module == "time":
                for a in node.names:
                    bound = a.asname or a.name
                    if a.name in WALL_ATTRS:
                        wall_names.add(bound)
                    elif a.name in CPU_ATTRS:
                        cpu_names.add(bound)
    return modules, wall_names, cpu_names


def is_wall_call(node, modules, wall_names):
    if not isinstance(node, ast.Call):
        return False
    f = node.func
    if isinstance(f, ast.Attribute):
        return (isinstance(f.value, ast.Name) and f.value.id in modules
                and f.attr in WALL_ATTRS)
    if isinstance(f, ast.Name):
        return f.id in wall_names
    return False


def is_cpu_call(node, modules, cpu_names):
    if not isinstance(node, ast.Call):
        return False
    f = node.func
    if isinstance(f, ast.Attribute):
        return (isinstance(f.value, ast.Name) and f.value.id in modules
                and f.attr in CPU_ATTRS)
    if isinstance(f, ast.Name):
        return f.id in cpu_names
    return False


def contains_wall(node, modules, wall_names):
    return any(is_wall_call(n, modules, wall_names) for n in ast.walk(node))


def contains_timing_name(node, timing):
    return any(isinstance(n, ast.Name) and n.id in timing for n in ast.walk(node))


def assign_targets(node):
    out = []
    if isinstance(node, ast.Assign):
        targets = node.targets
    elif isinstance(node, ast.AnnAssign):
        targets = [node.target] if node.target is not None else []
    else:
        return out
    for t in targets:
        for n in ast.walk(t):
            if isinstance(n, ast.Name):
                out.append(n.id)
    return out


def main():
    fails = []
    cpu_total = 0
    for name in FILES:
        if name in DE_NGUYEN:
            continue
        path = os.path.join(HERE, name)
        if not os.path.exists(path):
            fails.append("%s: THIEU FILE" % name)
            continue
        with open(path, encoding="utf-8") as fh:
            src = fh.read()
        tree = ast.parse(src, filename=name)
        modules, wall_names, cpu_names = collect_time_names(tree)
        parent = {}
        for node in ast.walk(tree):
            for child in ast.iter_child_nodes(node):
                parent[child] = node
        cpu_total += sum(1 for n in ast.walk(tree) if is_cpu_call(n, modules, cpu_names))
        # Bien thoi gian: lan truyen qua phep gan (t0 = wall; dt = wall - t0).
        timing = set()
        changed = True
        while changed:
            changed = False
            for node in ast.walk(tree):
                if isinstance(node, (ast.Assign, ast.AnnAssign)):
                    value = node.value
                    if value is not None and (contains_wall(value, modules, wall_names) or contains_timing_name(value, timing)):
                        for t in assign_targets(node):
                            if t not in timing:
                                timing.add(t)
                                changed = True
        # Bien nao trong timing bi dung trong so sanh?
        compared = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Compare):
                for n in ast.walk(node):
                    if isinstance(n, ast.Name):
                        compared.add(n.id)
        for node in ast.walk(tree):
            if not is_wall_call(node, modules, wall_names):
                continue
            chain = []
            cur = node
            while cur in parent:
                cur = parent[cur]
                chain.append(cur)
            if any(isinstance(a, ast.Compare) for a in chain):
                kind = "so sanh truc tiep"
            elif any(isinstance(a, (ast.Assign, ast.AnnAssign)) and set(assign_targets(a)) & compared for a in chain):
                kind = "gan cho bien thoi gian roi so sanh"
            elif any(isinstance(a, ast.Call) and any(isinstance(x, ast.Compare) for x in ast.walk(a)) for a in chain):
                kind = "trong loi goi check() co so sanh"
            else:
                kind = "con lai (file da khao sat: moi loi goi gio-tuong deu la nguong)"
            fails.append("%s:%d: %s" % (name, node.lineno, kind))
    if fails:
        print("HONG - %d vi pham gio-tuong:" % len(fails))
        for f in fails:
            print("  " + f)
        print("process_time: %d loi goi" % cpu_total)
        return 1
    print("DAT - 0 vi pham gio-tuong / %d file / process_time: %d loi goi" % (len(FILES), cpu_total))
    return 0


if __name__ == "__main__":
    sys.exit(main())
