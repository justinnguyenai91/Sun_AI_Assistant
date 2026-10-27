# -*- coding: utf-8 -*-
# CT4e-2 phan B — CANH: nguong thoi gian trong cac file duoc giao phai do bang CPU
# (time.process_time), khong do bang dong ho tuong (time.time / perf_counter / monotonic).
# Chay: cd Backend && /srv/muse/venv/bin/python tests/test_ct4e2_B_canh.py
# Viet TRUOC code sua: phai DO tren goc, xanh sau khi doi. Dot bien: doi 1 nguong
# sang perf_counter -> canh nay DO.
# Quy tac canh (theo de bai): mot loi goi time.time / perf_counter / monotonic bi bat khi
# (a) no dung truc tiep trong bieu thuc so sanh, hoac (b) no gan cho mot bien (t0, dt)
# ma bien do xuat hien trong mot phep so sanh, hoac (c) no duoc append vao mot danh sach
# (ts) ma danh sach do xuat hien trong mot phep so sanh (vd min(ts) <= 0.05), hoac
# (d) no dung trong cung mot cau lenh chua phep so sanh (vd doi so t0 cua lambda ReDoS).
# Loi goi process_time khong bi bat. Chu thich / chuoi ky tu khong bi bat (chi quet AST).
import ast
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

FILES = [
    "test_b65_8e_tester.py", "test_b65_8f_v2.py", "test_b65_8g_tester.py",
    "test_b65_8_l2.py", "test_b65_8_l2_tester2.py", "test_b65_8_l2_tester.py",
    "test_b65_8.py", "test_b66v2_dinh_tuyen_tester.py", "test_b69b_s3_tester.py",
    "test_b69_ke_thua_ky.py", "test_b69_tester.py", "test_b69_v2.py",
    "test_b70a_ca.py", "test_b70a_tester3.py", "test_b70b_vat_ngay_muse.py",
    "test_b74_tester.py", "test_b76_tester.py",
    "test_b79b.py", "test_b79b_tester.py", "test_b79v2_tester.py",
    "test_b79v3_tester.py", "test_b79v4.py", "test_b79v4_tester.py",
    "test_b81_tester.py", "test_b81v2_tester.py",
    "test_b83.py", "test_b83_tester.py", "test_b83v2_tester.py",
]

# DE_NGUYEN: file -> ly do de nguyen (khong quet file do). O phan B nay: RONG —
# ca 28 file deu doi het nguong CPU sang process_time, khong file nao de nguyen vi
# cho that / khong chac. Cac mock dong ho san pham (gio_vn.bay_gio) va datetime
# trong cac file nay khong phai loi goi time.time/perf_counter/monotonic nen khong can
# mien tru; chu thich nhac time.time o test_b74_tester.py:103 cung khong bi AST bat.
DE_NGUYEN = {}

CAM = {"time", "perf_counter", "monotonic"}


def _la_loi_goi_cam(node, time_aliases, perf_names):
    if not isinstance(node, ast.Call):
        return False
    f = node.func
    if isinstance(f, ast.Attribute) and f.attr in CAM and isinstance(f.value, ast.Name):
        return f.value.id in time_aliases
    if isinstance(f, ast.Name) and f.id in perf_names:
        return True
    return False


def _ten_trong_cay(node):
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def _kiem_file(path):
    src = open(path, encoding="utf-8").read()
    tree = ast.parse(src, filename=path)
    time_aliases = {"time"}
    perf_names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name == "time":
                    time_aliases.add(a.asname or "time")
        elif isinstance(node, ast.ImportFrom) and node.module == "time":
            for a in node.names:
                if a.name in ("perf_counter", "monotonic", "time"):
                    perf_names.add(a.asname or a.name)
    parent = {}
    for node in ast.walk(tree):
        for ch in ast.iter_child_nodes(node):
            parent[ch] = node
    ten_trong_so_sanh = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare):
            ten_trong_so_sanh |= _ten_trong_cay(node)
    # Dong chay nguoc: bien duoc gan tu bieu thuc chua bien da so sanh thi cung
    # la bien do (vd t0 -> dtm -> so sanh); lap den khi on dinh de bat ca truong
    # hop tron process_time voi perf_counter (chi doi dt ma quen t0).
    phu_thuoc = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            val = node.value
            if val is not None:
                for t in targets:
                    for nm in _ten_trong_cay(t):
                        phu_thuoc.setdefault(nm, set()).update(_ten_trong_cay(val))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("append", "extend"):
            if isinstance(node.func.value, ast.Name):
                for arg in node.args:
                    phu_thuoc.setdefault(node.func.value.id, set()).update(_ten_trong_cay(arg))
    doi = True
    while doi:
        doi = False
        for var in list(ten_trong_so_sanh):
            for dep in phu_thuoc.get(var, set()):
                if dep not in ten_trong_so_sanh:
                    ten_trong_so_sanh.add(dep)
                    doi = True
    loi = []
    for node in ast.walk(tree):
        if not _la_loi_goi_cam(node, time_aliases, perf_names):
            continue
        trong_so_sanh = False
        p = parent.get(node)
        while p is not None:
            if isinstance(p, ast.Compare):
                trong_so_sanh = True
                break
            p = parent.get(p)
        if trong_so_sanh:
            loi.append(node.lineno)
            continue
        gan = None
        p = parent.get(node)
        while p is not None:
            if isinstance(p, (ast.Assign, ast.AnnAssign)):
                gan = p
                break
            if isinstance(p, (ast.Expr, ast.Return, ast.If, ast.While, ast.For)):
                break
            p = parent.get(p)
        if gan is not None:
            targets = gan.targets if isinstance(gan, ast.Assign) else [gan.target]
            if any(nm in ten_trong_so_sanh for t in targets for nm in _ten_trong_cay(t)):
                loi.append(node.lineno)
                continue
        ap = None
        p = parent.get(node)
        while p is not None:
            if isinstance(p, ast.Call) and isinstance(p.func, ast.Attribute) and p.func.attr in ("append", "extend"):
                ap = p
                break
            if isinstance(p, (ast.Expr, ast.Return, ast.If, ast.While, ast.For)):
                break
            p = parent.get(p)
        if ap is not None and isinstance(ap.func.value, ast.Name) and ap.func.value.id in ten_trong_so_sanh:
            loi.append(node.lineno)
            continue
        stmt = None
        p = parent.get(node)
        while p is not None:
            if isinstance(p, ast.stmt):
                stmt = p
                break
            p = parent.get(p)
        if stmt is not None and any(isinstance(n, ast.Compare) for n in ast.walk(stmt)):
            loi.append(node.lineno)
            continue
    return sorted(set(loi))


def main():
    fails = 0
    for f in FILES:
        if f in DE_NGUYEN:
            print("BO QUA (de nguyen): %s — %s" % (f, DE_NGUYEN[f]))
            continue
        p = os.path.join(HERE, f)
        if not os.path.exists(p):
            print("SAI  %s: khong thay file" % f)
            fails += 1
            continue
        loi = _kiem_file(p)
        if loi:
            fails += 1
            print("SAI  %s: dong ho tuong cho nguong CPU tai dong %s" % (f, loi))
        else:
            print("DAT  %s" % f)
    print("%s — %d loi (file sai / %d file)" % ("DAT" if not fails else "HONG", fails, len(FILES)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
