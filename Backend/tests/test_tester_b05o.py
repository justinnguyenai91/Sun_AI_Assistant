# -*- coding: utf-8 -*-
"""Kiem thu doc lap B05o: ca 17 cua test_run_all (moi bo UNIT phai in dong _SCORE_RES nhan), kiem cheo
tu BEN NGOAI — chay test_run_all.py that trong tien trinh con voi UNIT them 3 bo gia.

Chay:  python tests/test_tester_b05o.py   (tu thu muc Backend). Python thuan, file gia trong mkdtemp. ~25 s.
B05q: cac ca kiem truc tiep _score / _verdict / bo loc tinh / ra.main da chuyen vao test_run_all.py (ca 18,
19, 20) — truoc day o day cat than _co_mau_ket_qua ra khoi ma nguon bang regex roi chay rieng, doi ten
ham la vo.
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# 5. Chay that test_run_all.py voi UNIT them 3 bo gia: thieu file, in sai mau, in HONG o nhanh hong
t = tempfile.mkdtemp(prefix="b05o_")
try:
    p_sai = os.path.join(t, "bo_sai.py")
    with open(p_sai, "w", encoding="utf-8") as f:
        f.write('print("KET QUA: %s (%d/%d)" % ("DAT", 1, 1))\n')
    p_hong = os.path.join(t, "bo_hong.py")
    with open(p_hong, "w", encoding="utf-8") as f:
        f.write('fails = 0\n' + 'print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))\n')
    wrap = os.path.join(t, "wrap.py")
    with open(wrap, "w", encoding="utf-8") as f:
        f.write(
            "import sys, runpy\n"
            "sys.path.insert(0, %r)\n"
            "import run_all as ra\n"
            "ra.UNIT = ra.UNIT + [('GIA thieu', ['tests/khong_co_b05o.py'], ''),\n"
            "                     ('GIA sai', [%r], ''), ('GIA hong', [%r], '')]\n"
            "runpy.run_path(%r, run_name='__main__')\n"
            % (HERE, p_sai, p_hong, os.path.join(HERE, "test_run_all.py")))
    r = subprocess.run([sys.executable, wrap], cwd=BACKEND, capture_output=True, timeout=300)
    out = r.stdout.decode("utf-8", "replace")
    check("5a thieu file -> SAI 17 khong thay file", "SAI  17 GIA thieu: khong thay file" in out)
    check("5b in sai mau -> SAI 17 khong in dong", "SAI  17 GIA sai: khong in dong" in out)
    check("5c test_run_all thoat 1 khi co bo gia hong", r.returncode == 1)
    check("5d chi 2 dong SAI (khong lam hong ca khac): %r"
          % [ln for ln in out.splitlines() if ln.startswith("SAI")],
          len([ln for ln in out.splitlines() if ln.startswith("SAI")]) == 2)
    # bo_hong in HONG o nhanh hong: _score doc duoc HONG nen ca 17 khong bat -> chi ghi lai
    print("GHI CHU  ca 17 bat bo in HONG o nhanh hong: %s" % ("SAI  17 GIA hong" in out))
finally:
    shutil.rmtree(t, ignore_errors=True)

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
