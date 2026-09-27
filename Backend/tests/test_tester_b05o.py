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
if _m is None:
    # exec(None) se ra TypeError kho hieu; cac ca sau deu can ham nay nen dung han
    print("SAI  tim thay _co_mau_ket_qua trong test_run_all.py (doi ten / doi chu ky?)")
    print("HONG — 1 loi")
    sys.exit(1)
check("tim thay _co_mau_ket_qua trong test_run_all.py", True)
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
    with open(os.path.join(_backend, _hf), encoding="utf-8") as f:
        _hsrc = f.read()
    check("3b %s in 'HONG — n loi' o nhanh hong: _score doc ra so loi" % _hf,
          ra._score("HONG — 4 loi (9 ca)") == "4 lỗi" and co_mau(_hsrc))
print("GHI CHU  so file UNIT in 'HONG — n loi' o nhanh hong: %d" % len(_hong_files))

# 4. (B05p) gioi han cu cua kiem tinh da sua: f-string dung duoc nhan, mau chi trong chu thich bi loai
check("4a f-string dung duoc ca 17 nhan",
      co_mau('print(f"{\'DAT\' if not fails else \'CO LOI\'} — {fails} loi")'))
check("4b mau chi nam trong chu thich bi loai",
      not co_mau('# in "%s — %d loi" % ("DAT" if not fails else "CO LOI", fails)\nprint("KET QUA: DAT")'))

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

# 6. (vong 2) Chay that ra.main() voi bo gia: dong TONG HOP phai doc duoc so loi cua nhanh HONG
import contextlib  # noqa: E402

t6 = tempfile.mkdtemp(prefix="b05o6_")
try:
    def _bo(ten, noidung, ma):
        p = os.path.join(t6, ten + ".py")
        with open(p, "w", encoding="utf-8") as f:
            f.write("import sys\nprint(%r)\nsys.exit(%d)\n" % (noidung, ma))
        return p

    _cases6 = [
        ("GIA6 hong3", _bo("hong3", "HONG — 3 loi (7 ca)", 1)),          # thoat 1, in so loi
        ("GIA6 dat0ma1", _bo("dat0ma1", "DAT — 0 loi (5 ca)", 1)),        # noi DAT nhung thoat 1
        ("GIA6 hong3ma0", _bo("hong3ma0", "HONG — 3 loi (7 ca)", 0)),     # noi HONG nhung thoat 0
        ("GIA6 coloi2ma0", _bo("coloi2ma0", "CO LOI — 2 loi (4 ca)", 0)),  # noi CO LOI nhung thoat 0
        ("GIA6 hongam", _bo("hongam", "HONG — -3 loi", 1)),               # so am -> khong doc duoc
        ("GIA6 dat0ok", _bo("dat0ok", "DAT — 0 loi (5 ca)", 0)),          # doi chung: phai OK
    ]
    _old6 = (ra.UNIT, ra._sun_test_containers, sys.argv)
    _buf6 = io.StringIO()
    try:
        ra.UNIT = [(ti, [p], "") for ti, p in _cases6]
        ra._sun_test_containers = lambda: set()  # khong goi Docker that
        sys.argv = ["run_all.py", "--timeout", "1"]
        with contextlib.redirect_stdout(_buf6):
            _rc6 = ra.main()
    finally:
        ra.UNIT, ra._sun_test_containers, sys.argv = _old6
    _out6 = _buf6.getvalue()
    _tong = _out6.split("TONG HOP", 1)[-1]

    def _dong(ti):
        for ln in _tong.splitlines():
            if ti + " " in ln:
                return ln
        return ""

    check("6a 'HONG — 3 loi' thoat 1 -> TONG HOP 'HONG ... 3 lỗi': %r" % _dong("GIA6 hong3"),
          _dong("GIA6 hong3").startswith("HONG") and "3 lỗi" in _dong("GIA6 hong3"))
    check("6b 'DAT — 0 loi' thoat 1 -> HONG: %r" % _dong("GIA6 dat0ma1"),
          _dong("GIA6 dat0ma1").startswith("HONG"))
    check("6c 'HONG — 3 loi' thoat 0 -> van phai HONG (bo quen cong loi vao ma thoat): %r"
          % _dong("GIA6 hong3ma0"), _dong("GIA6 hong3ma0").startswith("HONG"))
    check("6d 'CO LOI — 2 loi' thoat 0 -> van phai HONG: %r" % _dong("GIA6 coloi2ma0"),
          _dong("GIA6 coloi2ma0").startswith("HONG"))
    check("6e 'HONG — -3 loi' -> HONG, khong bia so: %r" % _dong("GIA6 hongam"),
          _dong("GIA6 hongam").startswith("HONG") and "3 lỗi" not in _dong("GIA6 hongam"))
    check("6f doi chung 'DAT — 0 loi' thoat 0 -> OK 0 lỗi: %r" % _dong("GIA6 dat0ok"),
          _dong("GIA6 dat0ok").startswith("OK") and "0 lỗi" in _dong("GIA6 dat0ok"))
    check("6g main tra 1", _rc6 == 1)
    # _score truc tiep: dong cuoi thang (bo in nhieu lan), HONG sau DAT
    check("6h _score lay dong cuoi: 'DAT — 0 loi ... HONG — 5 loi' = 5 lỗi",
          ra._score("DAT — 0 loi\nHONG — 5 loi") == "5 lỗi")
    check("6i _score 'HONG — 0 loi' = 0 lỗi", ra._score("HONG — 0 loi") == "0 lỗi")
    check("6j _score 'hong — 3 loi' (chu thuong) khong bia -> ?", ra._score("hong — 3 loi") == "?")
finally:
    shutil.rmtree(t6, ignore_errors=True)

# 7. (tester vong 3) _verdict truc tiep, ca bien cua luat "ma 0 ma N loi (N>0) -> HONG"
_v = ra._verdict
check("7a 'CO LOI — 12 loi' thoat 0 -> HONG 12 lỗi (hai chu so)",
      _v(0, "CO LOI — 12 loi", False, False) == (False, "12 lỗi"))
check("7b 'HONG — 3 loi' ma None (bo bi giet) -> HONG, giu 3 lỗi",
      _v(None, "HONG — 3 loi", False, False) == (False, "3 lỗi"))
check("7c 'HONG — 3 loi' ma 0 + qua gio -> QUA GIO",
      _v(0, "HONG — 3 loi", True, False) == (False, "QUA GIO"))
check("7d log rong ma 0 -> HONG ?", _v(0, "", False, False) == (False, "?"))
check("7e 'HONG — 3 loi' + dong 'SAI ' ma 0 -> HONG (SAI dem truoc)",
      _v(0, "SAI  x\nHONG — 3 loi", False, False)[0] is False)
check("7f 'DAT — 0 loi' ma 0 -> OK 0 lỗi (doi chung)",
      _v(0, "DAT — 0 loi (9 ca)", False, False) == (True, "0 lỗi"))
check("7g 'HONG — 3 loi' ma 0 + da dung -> HONG (khong thanh OK)",
      _v(0, "HONG — 3 loi", False, True)[0] is False)
check("7h ma 1 + 'DAT — 0 loi' + da dung -> DA DUNG",
      _v(1, "DAT — 0 loi", False, True) == (False, "DA DUNG"))
check("7i tieng Anh 'FAILED — 3 loi' ma 0 -> ? (khong bia)",
      _v(0, "FAILED — 3 loi", False, False) == (False, "?"))
# Ghi chu (khong tinh loi): lo luat moi o nhanh ti so / thu tu uu tien _SCORE_RES.
# Khong in nguyen van chuoi mau diem (vd "<a>/<b> ca dung"): run_all se doc nham dong GHI CHU nay lam diem cua bo
# (vong 3 tester: TONG HOP ghi "5/5" thay vi "0 lỗi" cho chinh bo nay). Viet "ca_dung" / "loi_" trong mo ta.
_R = "ca " + "dung"
# 8. (B05p) _score lay dong CUOI tren moi regex; UNIT: ti so a<b ma 0 -> HONG; EVAL giu OK
check("8a ti so 5/5 roi 'CO LOI 2 loi_' ma 0 -> HONG 2 lỗi (dong cuoi thang, khong theo thu tu regex)",
      _v(0, "5/5 " + _R + "\nCO LOI — 2 loi", False, False) == (False, "2 lỗi"))
check("8b 'CO LOI 2 loi_' roi ti so 5/5 -> doc 5/5 (dong cuoi)",
      ra._score("CO LOI — 2 loi\n5/5 " + _R) == "5/5")
check("8c UNIT: ti so 3/5 ma 0 -> HONG 3/5", _v(0, "3/5 " + _R, False, False, unit=True) == (False, "3/5"))
check("8d EVAL (mac dinh): ti so 3/5 ma 0 -> OK 3/5", _v(0, "3/5 " + _R, False, False) == (True, "3/5"))
check("8e UNIT: 5/5 ma 0 -> OK", _v(0, "5/5 " + _R, False, False, unit=True) == (True, "5/5"))
check("8f UNIT: Passed 0/10 ma 0 -> HONG", _v(0, "Passed: 0/10", False, False, unit=True)[0] is False)
check("8g UNIT: 3/5 ma 1 -> HONG (khong doi)", _v(1, "3/5 " + _R, False, False, unit=True)[0] is False)
print("GHI CHU  Passed 0/10 ma 0, nhom EVAL -> ok=%s" % _v(0, "Passed: 0/10", False, False)[0])
print("GHI CHU  'HONG 3 loi_' roi 'DAT 0 loi_' ma 0 -> ok=%s (lay dong cuoi)"
      % _v(0, "HONG — 3 loi\nDAT — 0 loi", False, False)[0])
print("GHI CHU  'HONG 0 loi_' ma 0 -> ok=%s" % _v(0, "HONG — 0 loi", False, False)[0])

# 9. (tester B05p) ca co tinh lam hong _score / _verdict(unit) / bo loc ca 17
check("9a _score chuoi rong -> ?", ra._score("") == "?")
check("9b UNIT so sanh so nguyen, khong so sanh chuoi: 10/100 -> HONG",
      _v(0, "10/100 " + _R, False, False, unit=True) == (False, "10/100"))
check("9c UNIT 100/99 (a>b) khong bi coi la a<b", _v(0, "100/99 " + _R, False, False, unit=True)[0] is True)
check("9d UNIT 'DIEM: 2/5' ma 0 -> HONG; nhom EVAL giu OK",
      _v(0, "DIEM: 2/5", False, False, unit=True) == (False, "2/5") and _v(0, "DIEM: 2/5", False, False)[0] is True)
check("9e UNIT sai=0 truyen vao (log dai) van HONG ti so 3/5",
      _v(0, "3/5 " + _R, False, False, 0, True) == (False, "3/5"))
check("9f cung mot dong: ti so roi 'HONG n loi_' -> lay cai dung sau",
      ra._score("3/3 " + _R + " — HONG — 2 loi") == "2 lỗi")
check("9g UNIT dong ket 'DAT 0 loi_' roi ghi chu co ti so 1/2 -> dong cuoi thang (HONG)",
      _v(0, "DAT — 0 loi\nGHI CHU 1/2 " + _R, False, False, unit=True)[0] is False)
check("9h UNIT 3/5 + da dung -> HONG giu diem", _v(0, "3/5 " + _R, False, True, unit=True) == (False, "3/5"))
check("9i UNIT tieng Anh '3/5 passed' ma 0 -> ? (khong bia)", _v(0, "3/5 passed", False, False, unit=True) == (False, "?"))
check("9j f-string {fails:d} van duoc nhan",
      co_mau('print(f"{\'DAT\' if not fails else \'CO LOI\'} — {fails:d} loi")'))
check("9k f-string nhay don, chu trong ngoac kep",
      co_mau("print(f'{\"DAT\" if not fails else \"HONG\"} — {fails} loi')"))
check("9l f-string khong co nhanh DAT bi loai",
      not co_mau('print(f"{\'HONG\' if fails else \'CO LOI\'} — {fails} loi")'))
check("9m chu thich thut le bi loai",
      not co_mau('    # print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))'))
check("9n .format() (khong phai f-string) khong duoc nhan nham", not co_mau(
    'print("{} — {} loi".format("DAT" if not fails else "CO LOI", fails))'))
check("9o 'elif\"' khong bi coi la f-string", not co_mau('x = elif"{\'DAT\'} — {n} loi"'))
# Gioi han con lai (ghi chu, khong tinh loi)
print("GHI CHU  rf/F/fr-string dung bi ca 17 loai (bao dong gia): %s" % (not any(co_mau(
    'print(%s"{\'DAT\' if not fails else \'CO LOI\'} — {fails} loi")' % p) for p in ("rf", "F", "fr"))))
print("GHI CHU  mau chi nam trong chu thich CUOI dong code van duoc nhan (lot luoi): %s" % co_mau(
    'print("KET QUA")  # "%s — %d loi" % ("DAT" if not fails else "CO LOI", n)'))
print("GHI CHU  UNIT ti so 0/0 (khong chay ca nao) ma 0 -> ok=%s" % _v(0, "0/0 " + _R, False, False, unit=True)[0])

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
