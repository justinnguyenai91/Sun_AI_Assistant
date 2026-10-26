# -*- coding: utf-8 -*-
"""CT4e-2 phan C (canh): nguong thoi gian CPU phai do bang process_time.

Quet AST dung danh sach file duoc giao. Mot loi goi gio-tuong
(time.time / time.perf_counter / time.monotonic va cac bien the _ns,
qua BAT KY alias cua module time rut ra tu import cua chinh file
dang quet, ke ca dang from-import) chi bi coi la vi pham khi no
nuoi mot nguong:
(a) dung truc tiep trong mot so sanh, (b) gan cho mot bien thoi gian
ma bien do sau do (dong lon hon) duoc dung trong mot so sanh,
(c) nam trong cung loi goi check()/chk() voi mot so sanh.
Loi goi chi in thoi gian, khong nuoi so sanh, khong bi bat.
File trong DE_NGUYEN duoc bo qua khoi quet, kem ly do.

Chay: python tests/test_ct4e2_C_canh.py (tu thu muc Backend).
"""
import ast
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

FILES = [
    "test_b84b_tester.py",
    "test_b84.py",
    "test_b84_tester.py",
    "test_b84v2_tester.py",
    "test_b84v3_tester.py",
    "test_b87.py",
    "test_c16v2_tester.py",
    "test_c18v2_tester.py",
    "test_defect_note_b57_tester.py",
    "test_dinh_tuyen_chung.py",
    "test_dw_month_b09d2_sua2.py",
    "test_fill_thang_b09d2d.py",
    "test_hieu_cau_chung.py",
    "test_moc_ngay_muse.py",
    "test_muse_c15_v3_tester.py",
    "test_muse_c16_tester.py",
    "test_nguong_gia_dinh.py",
    "test_phep_tinh_chung.py",
    "test_phep_tinh_noi.py",
    "test_ra_soat_phan_loai_pha2.py",
    "test_scrub_b54s.py",
    "test_thoi_gian_chung.py",
    "test_tra_kho_khop_ky.py",
    "test_truy_vet_chat.py",
]

# File de nguyen (khong quet):
# test_defect_note_b57_tester.py: diem duy nhat (343-347) goi _run THAT
# voi DSN tro vao 127.0.0.1:1, timeout 1s, cho DwUnavailable - do la
# thoi gian cho that (cho ket noi that bai), khong phai CPU thuan,
# nen theo luat de KHONG DOI.
DE_NGUYEN = {
    "test_defect_note_b57_tester.py": "cho that: _run that voi DSN 127.0.0.1:1, timeout 1s, cho DwUnavailable",
}

# Diem de nguyen TRONG file (khong phai ca file, canh khong bat vi
# khong nuoi so sanh): test_muse_c15_v3_tester.py dong 48-51 chi
# print thoi gian (GHI NEN SUA SAU), khong co nguong, nen de nguyen.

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
        # (name, lineno) cua moi bien duoc dung trong mot so sanh.
        compared = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Compare):
                for n in ast.walk(node):
                    if isinstance(n, ast.Name):
                        compared.append((n.id, node.lineno))
        # Danh sach phep gan theo thu tu dong, de truyen bien thoi gian.
        assignments = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                assignments.append((node.lineno, assign_targets(node), node.value))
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
            elif any(isinstance(a, ast.Call) and any(isinstance(x, ast.Compare) for x in ast.walk(a)) for a in chain):
                kind = "trong loi goi check()/chk() co so sanh"
            else:
                kind = None
                expanded = set()
                for a in chain:
                    if isinstance(a, (ast.Assign, ast.AnnAssign)):
                        expanded.update(assign_targets(a))
                changed = True
                while changed:
                    changed = False
                    for alineno, atargets, avalue in assignments:
                        if alineno > node.lineno and avalue is not None:
                            if any(isinstance(n, ast.Name) and n.id in expanded for n in ast.walk(avalue)):
                                for t in atargets:
                                    if t not in expanded:
                                        expanded.add(t)
                                        changed = True
                if any(cname in expanded and clineno > node.lineno for cname, clineno in compared):
                    kind = "gan cho bien thoi gian roi so sanh sau do" 
            if kind:
                fails.append("%s:%d: %s" % (name, node.lineno, kind))
    if fails:
        print("HONG - %d vi pham gio-tuong:" % len(fails))
        for f in fails:
            print("  " + f)
        print("process_time: %d loi goi" % cpu_total)
        return 1
    print("DAT - 0 vi pham gio-tuong / %d file quet / process_time: %d loi goi" % (len(FILES) - len(DE_NGUYEN), cpu_total))
    return 0


if __name__ == "__main__":
    sys.exit(main())
