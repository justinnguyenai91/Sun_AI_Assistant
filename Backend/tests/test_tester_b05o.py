# -*- coding: utf-8 -*-
"""Kiem thu doc lap B05o: ca 17 cua test_run_all (moi bo UNIT phai in dong _SCORE_RES nhan).

Chay:  python tests/test_tester_b05o.py   (tu thu muc Backend). Python thuan, file gia trong mkdtemp.
Chay lai test_run_all.py mot lan (~25 s) voi UNIT them 3 bo gia de xem ca 17 bat gi.
"""
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import run_all as ra  # noqa: E402

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# Lay dung ham _co_mau_ket_qua trong test_run_all.py (khong chep lai) de thu truc tiep
with open(os.path.join(HERE, "test_run_all.py"), encoding="utf-8") as f:
    _src = f.read()
_m = re.search(r"^def _co_mau_ket_qua\(src\):\n(?:    .*\n)+", _src, re.M)
check("tim thay _co_mau_ket_qua trong test_run_all.py", _m is not None)
_ns = {"re": re, "ra": ra}
exec(_m.group(0), _ns)
co_mau = _ns["_co_mau_ket_qua"]

# 1. In qua bien (mau dinh dang nam trong bien) -> van phai nhan
check("1 in qua bien MAU % (...) duoc nhan",
      co_mau('MAU = "%s — %d loi"\nprint(MAU % ("DAT" if not fails else "CO LOI", fails))'))

# 2. Dong cu b05m va cac bien the sai -> phai loai
check("2a 'KET QUA: %s (%d/%d)' bi loai", not co_mau('print("KET QUA: %s (%d/%d)" % ("DAT", 1, 1))'))
check("2b 'DAT - %d loi' (gach ngang thuong) bi loai", not co_mau('print("DAT - %d loi" % fails)'))
check("2c file rong bi loai", not co_mau(""))

# 3. Nhanh hong in "HONG — n loi": _SCORE_RES chi nhan DAT|CO LOI -> bang TONG HOP ghi "?" khi bo HONG.
#    Ca 17 chi thay %s -> DAT nen van cho qua. Ky vong: hoac _score doc duoc, hoac ca 17 loai.
_hong_src = 'print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))'
_score_hong = ra._score("HONG — 2 loi (5 ca)")
check("3 bo in 'HONG — 2 loi' khi hong: _score=%r, ca 17 nhan=%s -> mot trong hai phai bat"
      % (_score_hong, co_mau(_hong_src)),
      _score_hong != "?" or not co_mau(_hong_src))

# 3b. Dem file UNIT that dang in "HONG" o nhanh hong (khi bo do hong, TONG HOP ghi "?")
_backend = os.path.dirname(HERE)
_hong_files = []
for _t, _argv, _g in ra.UNIT:
    _p = os.path.join(_backend, _argv[0])
    if os.path.isfile(_p):
        with open(_p, encoding="utf-8") as f:
            if re.search(r'"%s — %d loi[^"]*" % \("DAT" if not fails else "HONG"', f.read()):
                _hong_files.append(_argv[0])
# Vong 2 (dieu phoi chon cach a): giu cac bo in HONG, _score doc duoc HONG -> moi bo nhu vay phai ra so loi
for _hf in _hong_files:
    check("3b %s in 'HONG — n loi' o nhanh hong: _score doc ra so loi" % _hf,
          ra._score("HONG — 4 loi (9 ca)") == "4 lỗi" and co_mau(open(os.path.join(_backend, _hf),
                                                                     encoding="utf-8").read()))
print("GHI CHU  so file UNIT in 'HONG — n loi' o nhanh hong: %d" % len(_hong_files))

# 4. Ghi chu (khong tinh loi): gioi han cua kiem tinh
_fstr = co_mau('print(f"{\'DAT\' if not fails else \'CO LOI\'} — {fails} loi")')
_cmt = co_mau('# in "DAT — 0 loi"\nprint("KET QUA: DAT")')
print("GHI CHU  f-string dung van bi ca 17 loai (bao dong gia): %s" % (not _fstr))
print("GHI CHU  mau chi nam trong chu thich van duoc ca 17 nhan (lot luoi): %s" % _cmt)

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
    r = subprocess.run([sys.executable, wrap], cwd=_backend, capture_output=True, timeout=300)
    out = r.stdout.decode("utf-8", "replace")
    check("5a thieu file -> SAI 17 khong thay file", "SAI  17 GIA thieu: khong thay file" in out)
    check("5b in sai mau -> SAI 17 khong in dong", "SAI  17 GIA sai: khong in dong" in out)
    check("5c test_run_all thoat 1 khi co bo gia hong", r.returncode == 1)
    check("5d chi 2 dong SAI (khong lam hong ca khac): %r"
          % [ln for ln in out.splitlines() if ln.startswith("SAI")],
          len([ln for ln in out.splitlines() if ln.startswith("SAI")]) == 2)
    # bo_hong khong bi ca 17 bat (xem ca 3) -> chi ghi lai
    print("GHI CHU  ca 17 bat bo in HONG o nhanh hong: %s" % ("SAI  17 GIA hong" in out))
finally:
    shutil.rmtree(t, ignore_errors=True)

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
