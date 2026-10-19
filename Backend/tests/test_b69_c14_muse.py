# -*- coding: utf-8 -*-
"""MUSE-C14 / B69b — dau_hieu_thoi_gian: nhan "Last_Week"/"hum_wa"/"hum wa", don ma chet.

Quyet dinh S1 (B69b, sau 3 vong Muse): BO HAN luat "qua = di qua". "N <don vi> qua <may/cong doan/
kiem tra...>" vua co the la "di qua" vua la cach hoi ky rat thuong ("3 ngay qua may ep dung bao lau");
3 vong loai tru van LOT. Bo sot (True -> False) = Sun dung ky CU = so sai im lang, nang hon bao nham
(chi hoi lai thua) -> giu True nhu goc 1dae49b.
Lop 2 ("_"): "_" la dau noi trong cum en ("Last_Week") va giua hum/hom/bua + qua/wa/nay ("hum_wa");
ranh gioi ngoai van loai "line_A3"/"ma_last"/"lastname"/"last_known_good".
Lop 3 ("wa"): "wa" = "qua" go tat, chi tinh sau hum/hom/bua; "wa" dung mot minh khong tinh.
Don ma chet: _TOI_DA va dinh nghia _ghep thu nhat (tra list).

SO GOC: nap ban goc 1dae49b (git show -> mkdtemp -> importlib), so >= 300 cau (moi chuoi trong cac file
test B69 + bang o day + cau sinh "N ngay/tuan/ca qua <x>"). Chi duoc khac o cau co "_", tu "wa", dau cau
CJK — va chi theo chieu goc False -> moi True (ban moi phai la tap cha cua goc).

Chay:  python tests/test_b69_c14_muse.py   (tu thu muc Backend). Chi stdlib + app (+ git cho ban goc).
"""
import ast
import importlib.util
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

GOC = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, GOC)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner.dau_hieu_thoi_gian import co_tu_chi_ky  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# (cau, ky vong)
CASES = [
    # ---- "N don vi qua <x>": LUON True nhu goc (B69b bo luat "di qua") ----
    ("sản lượng 2 ca qua kiểm tra", True),
    ("5 ngày qua máy ép", True),
    ("2 ca qua kiem tra", True),
    ("2 ca qua trạm kiểm", True),
    ("3 ngày qua kiểm tra chất lượng", True),
    ("3 ngày qua máy hàn TIG", True),
    ("2 ca qua công đoạn X", True),
    ("3 ngày qua máy ép dừng bao lâu", True),
    ("3 ngày qua máy chạy thế nào", True),
    ("5 ngày qua máy ép 3 hỏng mấy lần", True),
    ("3 ngày qua trạm ép", True),
    ("3 ngày qua khâu X", True),
    ("3 ngày qua bước 3", True),
    ("3 ngày qua lò 2", True),
    ("3 ngày qua cổng B", True),
    ("3 ngày qua máy", True),
    ("3 ngày qua máy?", True),
    ("3 ngày qua máy móc", True),
    ("3 ngày qua máy ra sao", True),
    ("3 ngày qua công đoạn nào lỗi nhiều", True),
    ("3 ngày qua lò hỏng mấy lần", True),
    ("7 ngày qua kiểm kê", True),
    ("7 ngay qua kiem ke", True),
    ("tuần qua máy ép", True),
    ("tháng qua máy ép chạy sao", True),
    ("mấy ngày qua máy ép dừng bao lâu", True),
    ("tuần qua kiểm tra lỗi", True),
    ("mấy tuần qua công đoạn hàn", True),
    ("3 tuần qua công đoạn hàn", True),
    ("2 ca qua", True),
    ("3 ngày qua?", True),
    ("5 tuần qua line A", True),
    ("2 ca qua, lỗi nhiều nhất", True),
    ("3 ngày trước kiểm tra", True),
    ("3 ngày qua sản lượng thế nào", True),
    ("2 ca qua: lỗi nhiều", True),
    ("mười ngày qua", True),
    ("hai tuan qua", True),
    ("mấy ngày qua", True),
    ("3 ngày qua OEE thế nào", True),
    ("3 ngày qua FAC01", True),
    # ---- dau cau CJK sau tu ky ----
    ("2 ca qua。", True),
    ("2 ca qua）", True),
    ("hôm qua，sản lượng", True),
    # ---- Lop 2 True: "_" la dau noi ----
    ("hum_wa", True),
    ("hôm_qua", True),
    ("bữa_nay", True),
    ("Last_Week", True),
    ("LAST_MONTH oee", True),
    ("this_week", True),
    ("previous_quarter", True),
    ("prev_3_days", True),
    ("last_week output", True),
    ("prev_week", True),
    ("this__week", True),
    # ---- Lop 2 False: ranh gioi van phai co ----
    ("line_A3", False),
    ("ma_last", False),
    ("lastname", False),
    ("last_known_good", False),
    ("lastweek1", False),
    ("XLASTWEEK", False),
    ("x_hum_wa", False),
    # ---- Lop 3 True: dau hom/hum/bua x duoi qua/wa/nay ----
    ("hum wa", True),
    ("hôm wa", True),
    ("bữa wa", True),
    ("hum nay", True),
    ("HUM WA line A", True),
    ("bữa wa sản lượng", True),
    ("hom wa", True),
    ("bua wa", True),
    ("hum qua", True),
    # ---- Lop 3 False: "wa" dung mot minh / dinh lien tu khac ----
    ("wa", False),
    ("wafer", False),
    ("kiwa", False),
    ("wa line A", False),
    ("kawa sản lượng", False),
    ("humwafer", False),
    # ---- Khong lui ----
    ("3 tháng", False),
    ("line A3 2 ngày", False),
]

for s, exp in CASES:
    check("C14 %r -> %s" % (s, exp), co_tu_chi_ky(s) is exp)
    check("C14 NBSP+HOA %r -> %s" % (s, exp), co_tu_chi_ky(s.upper().replace(" ", "\xa0", 1)) is exp)

# Cau dai 100k ky tu toan "qua " / "_" / "hum_" -> < 0,5 s (ReDoS)
for s in ("qua " * 25000, "_" * 100000, "hum_" * 25000, "3 ngày qua " * 9000):
    t0 = time.monotonic()
    co_tu_chi_ky(s)
    check("C14 ReDoS %r < 0,5 s" % s[:6], time.monotonic() - t0 < 0.5)

for s in (None, 5, b"hqua", "", "   "):
    try:
        check("C14 kieu la %r -> False" % (s,), co_tu_chi_ky(s) is False)
    except Exception as e:  # noqa: BLE001
        check("C14 kieu la %r khong vang (%s)" % (s, e), False)

# Ma chet da don
import app.planner.dau_hieu_thoi_gian as _M  # noqa: E402
check("C14 _TOI_DA da xoa", not hasattr(_M, "_TOI_DA"))
_src = open(_M.__file__, encoding="utf-8").read()
check("C14 chi con mot dinh nghia _ghep", _src.count("def _ghep(") == 1)
check("C14 khong con blacklist 'qua di qua'", "_QUA_DI_QUA" not in _src and "_SAU_QUA_XAU_RE" not in _src)

# Dot bien: bo "_" khoi _NOI / bo "wa" / cho "wa" don -> bang CASES phai HONG
import unicodedata as _ud  # noqa: E402


def _hong_voi(pat):
    rx = re.compile(r"(?<!\w)(?=\w)(?:%s)(?!\w)" % pat)
    return sum(1 for s, exp in CASES
               if bool(rx.search(_M._bo_vo_hinh(_ud.normalize("NFC", s).lower()))) is not exp)


check("C14 ban that khop bang", _hong_voi("|".join(_M._VI + _M._EN)) == 0)
_en_b = [e.replace(_M._NOI, _M._NOI.replace("_", "")) for e in _M._EN]
check("C14 dot bien bo _ khoi _NOI -> HONG", _hong_voi("|".join(_M._VI + _en_b)) > 0)
_vi_c = [v.replace(_M._cum("wa", _M._S1) + "|", "").replace("|" + _M._cum("wa", _M._S1), "") for v in _M._VI]
check("C14 dot bien bo wa -> HONG", _hong_voi("|".join(_vi_c + _M._EN)) > 0)
check("C14 dot bien wa don -> HONG", _hong_voi("|".join(_M._VI + ["wa"] + _M._EN)) > 0)
_vi_e = [v.replace(_M._NOI_HUM, _M._S0) for v in _M._VI]
check("C14 dot bien bo _ khoi hum/hom/bua -> HONG", _hong_voi("|".join(_vi_e + _M._EN)) > 0)


# ---------------- SO VOI GOC 1dae49b ----------------
def _nap_goc():
    """Ban goc lay tu git (khong chep tay than ham: chep tay co the lech goc ma khong ai thay)."""
    try:
        r = subprocess.run(["git", "show", "1dae49b:Backend/app/planner/dau_hieu_thoi_gian.py"], cwd=GOC,
                           capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as e:
        print("khong chay duoc git:", e)
        return None
    if r.returncode != 0:
        print("git show 1dae49b loi:", r.stderr.decode("utf-8", "replace")[:200])
        return None
    t = tempfile.mkdtemp()
    try:
        p = os.path.join(t, "dau_hieu_goc.py")
        with open(p, "wb") as fh:
            fh.write(r.stdout)
        spec = importlib.util.spec_from_file_location("dau_hieu_goc_1dae49b", p)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m.co_tu_chi_ky
    finally:
        shutil.rmtree(t)


def _chuoi_trong(path):
    """Moi hang chuoi trong file test (cau test + ca thong diep — cang nhieu cau cang tot)."""
    with open(path, encoding="utf-8") as fh:
        cay = ast.parse(fh.read())
    return [n.value for n in ast.walk(cay)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and 0 < len(n.value) <= 300]


_CJK_DAU = re.compile(r"[　-〿＀-￯]")
_WA = re.compile(r"(?<!\w)wa(?!\w)")


def _duoc_khac(s):
    low = s.lower()
    return "_" in s or bool(_WA.search(low)) or bool(_CJK_DAU.search(s))


goc = _nap_goc()
check("C14 nap duoc ban goc 1dae49b", goc is not None)
if goc is not None:
    cau = [s for s, _ in CASES]
    for f in ("test_b69_v2.py", "test_b69_tester.py", "test_b69_c14_tester.py", "test_b69_c14_v3_tester.py"):
        cau += _chuoi_trong(os.path.join(GOC, "tests", f))
    sinh = []
    for so in ("2", "3", "5", "24", "hai", "mấy", "ba", "muoi"):
        for dv in ("ngày", "ngay", "tuần", "ca", "hôm", "bữa", "tháng", "giờ"):
            for duoi in ("", "máy ép", "máy", "kiểm tra", "kiem tra", "công đoạn hàn", "trạm ép", "lò 2", "khâu X",
                         "máy ép dừng bao lâu", "máy chạy thế nào", "máy ép 3 hỏng mấy lần", "sản lượng",
                         "line A", "OEE?"):
                sinh.append(("%s %s qua %s" % (so, dv, duoi)).strip())
                sinh.append(("sản lượng %s %s qua %s" % (so, dv, duoi)).strip())
    cau += sinh
    cau = list(dict.fromkeys(cau))
    khac = [s for s in cau if co_tu_chi_ky(s) is not goc(s)]
    ngoai = [s for s in khac if not _duoc_khac(s)]
    nguoc = [s for s in khac if goc(s) is True]
    for s in ngoai[:20]:
        print("  khac goc ngoai danh sach cho phep: %r goc=%s moi=%s" % (s, goc(s), co_tu_chi_ky(s)))
    for s in nguoc[:20]:
        print("  goc True -> moi False (LOT): %r" % s)
    print("so goc 1dae49b: %d cau, khac %d (deu thuoc '_'/'wa'/CJK: %s)" % (len(cau), len(khac), not ngoai))
    check("C14 so goc >= 300 cau", len(cau) >= 300)
    check("C14 khac goc chi o cau co '_'/'wa'/CJK", not ngoai)
    check("C14 khong cau nao goc True -> moi False", not nguoc)
    # "N don vi qua <x>" (S1: mo ho) -> moi cau sinh phai True o CA hai ban
    lot = [s for s in sinh if co_tu_chi_ky(s) is not True]
    for s in lot[:20]:
        print("  LOT 'N don vi qua': %r" % s)
    check("C14 moi cau 'N don vi qua <x>' True (%d cau)" % len(sinh), not lot)

print("test_b69_c14_muse: %d ca, %d sai" % (total, fails))
print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
