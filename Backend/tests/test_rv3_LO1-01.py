# -*- coding: utf-8 -*-
"""REVIEW LO1-01: canh A lot alias gio-tuong khong phai time/_time.

Chay tren ban DA AP patch LO1-01:  python tests/test_rv3_LO1-01.py (tu Backend).
Ky vong: canh phai bao HONG khi mot nguong dung tm.time() hoac time()
from-import, vi do la gio-tuong. Thuc te tren ban bi cham: canh DAT rc=0
ca hai truong hop -> test nay DO (exit 1), chung to canh lot luoi.
Test chi quet AST bang canh co san, khong chay file muc tieu; sau moi
truong hop file muc tieu duoc khoi phuc nguyen van trong finally.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TARGET = os.path.join(HERE, "test_b65_8e.py")
CANH = os.path.join(HERE, "test_ct4e2_A_canh.py")


def run_canh():
    r = subprocess.run([sys.executable, CANH], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return r.returncode


def main():
    if not os.path.exists(CANH):
        print("CANH THIEU: chay test nay tren ban da ap patch LO1-01")
        return 1
    with open(TARGET, encoding="utf-8") as fh:
        goc = fh.read()
    old_import = "import time  # noqa: E402"
    old_t0 = "t0 = time.process_time()"
    if old_import not in goc or old_t0 not in goc:
        print("MAU KHONG KHOP: test_b65_8e.py khong dung dang du kien")
        return 1
    cases = [
        ("tm alias", goc.replace(old_import, "import time as tm  # noqa: E402", 1)
         .replace(old_t0, "t0 = tm.time()", 1)),
        ("from-import time", goc.replace(old_import, "from time import time", 1)
         .replace(old_t0, "t0 = time()", 1)),
    ]
    lot = []
    for ten, mutated in cases:
        try:
            with open(TARGET, "w", encoding="utf-8") as fh:
                fh.write(mutated)
            rc = run_canh()
            print("%s: canh rc=%d" % (ten, rc))
            if rc == 0:
                lot.append(ten)
        finally:
            with open(TARGET, "w", encoding="utf-8") as fh:
                fh.write(goc)
    with open(TARGET, encoding="utf-8") as fh:
        khoi_phuc = fh.read() == goc
    print("khoi phuc file muc tieu: %s" % khoi_phuc)
    if lot:
        print("DO: canh lot %s" % ", ".join(lot))
        return 1
    print("DAT: canh bat duoc moi alias")
    return 0


if __name__ == "__main__":
    sys.exit(main())
