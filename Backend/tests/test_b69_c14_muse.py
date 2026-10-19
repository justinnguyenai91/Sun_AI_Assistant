# -*- coding: utf-8 -*-
"""MUSE-C14 — dau_hieu_thoi_gian: bot bao nham "N ca qua <dong tu>", nhan "Last_Week"/"hum wa", don ma chet.

Lop 1 ("qua" nghia "di qua", BLACKLIST hep _QUA_DI_QUA 8 muc <= 15): mac dinh "N don vi qua"
VAN LA KY (nhu cu) de tranh LOT (True -> False = dung ky cu = so sai im lang). Chi False khi:
(a) ngay sau "qua" la "kiem tra" (khong kem tu hoi): "2 ca qua kiem tra";
(b) sau "qua" la TU DON (may, cong doan, tram, cong, khau, buoc, lo) + ten/ma khong phai tu hoi:
"5 ngay qua may ep", "2 ca qua tram kiem". "kiem" le khong tinh ("7 ngay qua kiem ke" True).
Ngoai le tu hoi _QUA_HOI (14 muc <= 25: nao, gi, hong, dung, may, cham, loi, moc, ra, sao, the,
nhu, duoc, bao) ap cho MOI tu trong tap ("tram/khau/buoc/lo nao ...", "lo hong may lan" True).
"truoc"/"trc" giu nhu cu ("3 ngay truoc kiem tra" van True). "tuan/thang/nam/quy/wk qua" va
"may ngay/hom/tuan/bua qua" giu Y NHU goc 1dae49b (luon tinh): "3 tuan qua cong doan han" True
nho mau "tuan qua" (an toan, tranh LOT).
Lop 2 ("_"): "_" la dau noi trong cum en ("Last_Week"); ranh gioi ngoai
van loai "line_A3"/"ma_last"/"lastname"/"last_known_good".
Lop 3 ("wa"): "wa" = "qua" viet tat, chi tinh theo cap dau "hom/hum/bua" x duoi
"qua/wa/nay" ("hum wa", "hom wa", "bua wa", "hum nay"); "wa" dung mot minh khong tinh.
Don ma chet: _TOI_DA va dinh nghia _ghep thu nhat (tra list) da duoc xoa
(ca chu thich mo coi cua _TOI_DA).

Chay:  python tests/test_b69_c14_muse.py   (tu thu muc Backend). Chi stdlib + app.
"""
import io
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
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


# (cau, ky vong): moi dong mot ca (de-bai bat buoc + phu them)
CASES = [
    # ---- Lop 1 False: "qua kiem tra" / "qua TU-DON + ten/ma" (blacklist _QUA_DI_QUA) ----
    ("sản lượng 2 ca qua kiểm tra", False),
    ("5 ngày qua máy ép", False),
    ("2 ca qua kiem tra", False),
    ("2 ca qua trạm kiểm", False),
    ("3 ngày qua kiểm tra chất lượng", False),
    ("3 ngày qua máy hàn TIG", False),
    ("2 ca qua công đoạn X", False),
    # ---- Lop 1 True vong 3: dung cuoi cau / truoc dau cau / khong ten-ma ----
    ("3 ngày qua máy", True),
    ("3 ngày qua máy?", True),
    ("3 ngày qua máy móc", True),
    ("3 ngày qua máy ra sao", True),
    ("3 ngày qua cổng", True),
    ("3 ngày qua bước", True),
    # ---- Lop 1 True vong 3: tu hoi sau MOI tu di qua ----
    ("3 ngày qua công đoạn nào lỗi nhiều", True),
    ("3 ngày qua trạm nào dừng", True),
    ("3 ngày qua khâu nào chậm", True),
    ("3 ngày qua bước nào lỗi", True),
    ("3 ngày qua lò hỏng mấy lần", True),
    # ---- Lop 1 True vong 3: "kiem ke" kho (bo "kiem" le) ----
    ("7 ngày qua kiểm kê", True),
    ("7 ngay qua kiem ke", True),
    ("3 ngày qua kiểm", True),
    # ---- Lop 1 True vong 3: "tuan/thang/may ngay qua" nhu goc 1dae49b ----
    ("tuần qua máy ép", True),
    ("tháng qua máy ép chạy sao", True),
    ("mấy ngày qua máy ép dừng bao lâu", True),
    ("tuần qua kiểm tra lỗi", True),
    ("mấy tuần qua công đoạn hàn", True),
    ("3 tuần qua công đoạn hàn", True),
    # ---- Lop 1 True: het cau / dau cau / tu duoi cau ----
    ("2 ca qua", True),
    ("3 ngày qua?", True),
    ("3 ngày qua thì sao", True),
    ("5 tuần qua line A", True),
    ("2 ca qua, lỗi nhiều nhất", True),
    ("3 ngày trước kiểm tra", True),
    ("3 ngày qua sản lượng thế nào", True),
    ("3 ngày qua sản lượng", True),
    ("2 ca qua lỗi nhiều nhất", True),
    ("3 ngày qua có vấn đề gì", True),
    ("2 ca qua.", True),
    ("2 ca qua: lỗi nhiều", True),
    ("mười ngày qua", True),
    ("hai tuan qua", True),
    ("tuần qua", True),
    ("mấy ngày qua", True),
    ("tuần qua line A", True),
    ("3 ngày qua OEE thế nào", True),
    ("2 ca qua NG nhiều", True),
    ("3 ngày qua kế hoạch ra sao", True),
    ("3 ngày qua năng suất ra sao", True),
    ("3 ngày qua doanh thu", True),
    ("7 ngày qua hiệu suất", True),
    ("3 ngày qua downtime", True),
    ("3 ngày qua dừng máy bao nhiêu", True),
    ("3 ngày qua tồn kho", True),
    ("3 ngày qua kết quả", True),
    ("3 ngày qua tình hình", True),
    ("3 ngày qua báo cáo", True),
    ("3 ngày qua nhà máy TMS", True),
    ("3 ngày qua FAC01", True),
    ("3 ngày qua máy nào hỏng", True),
    ("3 ngày qua cho tôi xem", True),
    ("3 ngày qua sản xuất thế nào", True),
    ("tuần qua năng suất", True),
    ("tháng qua doanh thu", True),
    ("mấy ngày qua sản xuất thế nào", True),
    ("2 ca qua。", True),
    ("2 ca qua）", True),
    ("hum_wa", True),
    ("hôm_qua", True),
    # ---- Lop 2 True: "_" la dau noi ----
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
    # ---- Dot bien vong 3: (f) gan lai _SAU_QUA_XAU_RE vao mau "tuan qua" phai HONG;
    # (g) bo ngoai le tu hoi cho "tram" phai HONG — kiem bang cach chay truc tiep duoi main ----
    ("3 ngày qua trạm ép", False),
    ("3 ngày qua khâu X", False),
    ("3 ngày qua bước 3", False),
    ("3 ngày qua lò 2", False),
    ("3 ngày qua cổng B", False),
    # ---- Lop 3 True: dau hom/hum/bua x duoi qua/wa/nay ----
    ("hum wa", True),
    ("hôm wa", True),
    ("bữa wa", True),
    ("hum nay", True),
    ("HUM WA line A", True),
    ("hum wa line A", True),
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
    # ---- Khong lui: cau tran / kieu la ----
    ("3 tháng", False),
    ("wa", False),
]

for s, exp in CASES:
    check("C14 %r -> %s" % (s, exp), co_tu_chi_ky(s) is exp)
    if isinstance(s, str) and s:
        check("C14 NBSP+HOA %r -> %s" % (s, exp),
              co_tu_chi_ky(s.upper().replace(" ", "\xa0", 1)) is exp)

# Cau dai 100k ky tu toan "qua " / "_" / "hum " -> < 0,5 s (ReDoS)
for s in ("qua " * 25000, "_" * 100000, "hum " * 25000):
    t0 = time.monotonic()
    co_tu_chi_ky(s)
    check("C14 ReDoS %r < 0,5 s" % s[:6], time.monotonic() - t0 < 0.5)

# Dau vao None, "", so, bytes -> False, khong vang
for s in (None, 5, b"hqua", "", "   "):
    try:
        check("C14 kieu la %r -> False" % (s,), co_tu_chi_ky(s) is False)
    except Exception as e:  # noqa: BLE001
        check("C14 kieu la %r khong vang (%s)" % (s, e), False)

# Dot bien: moi dot bien phai lam test HONG (kiem truc tiep, khong doi ham that)
import re as _re
import unicodedata as _ud
import app.planner.dau_hieu_thoi_gian as _M


def _hong_voi(pat):
    rx = _re.compile(r"(?<!\w)(?=\w)(?:%s)(?!\w)" % pat)
    n = 0
    for s, exp in CASES:
        if not isinstance(s, str) or not s:
            continue
        got = bool(rx.search(_M._bo_vo_hinh(_ud.normalize("NFC", s).lower())))
        if got is not exp:
            n += 1
    return n


def _doi_vi_moi(vi_moi):
    return "|".join(vi_moi + _M._EN)


# (a) bo luat rieng cho "qua" (ve nhu cu: "N don vi qua" luon tinh)
_alt_a = _re.sub(r"\(\?!.*$", "", _M._SO_DV_QUA)
check("C14 dot bien (a) bo luat qua -> HONG", _hong_voi(
    _doi_vi_moi([_alt_a if v == _M._SO_DV_QUA else v for v in _M._VI])) > 0)
# (b) bo "_" khoi _NOI (Last_Week lot)
_noi_b = _M._NOI.replace("_", "")
_en_b = [e.replace(_M._NOI, _noi_b) for e in _M._EN]
check("C14 dot bien (b) bo _ khoi _NOI -> HONG", _hong_voi("|".join(_M._VI + _en_b)) > 0)
# (c) bo lop "wa" (hum wa lot)
_vi_c = [v for v in _M._VI if v not in (
    _M._ghep(["hum"], ["qua", "wa", "nay"], r"[\s\-_]{0,3}"),
    _M._ghep(["hôm"], ["qua", "nay", "kia", "wa", "trước", "trc", "bữa", "vừa rồi", "vừa qua"], r"[\s\-_]{0,3}"),
    _M._ghep(["bữa"], ["qua", "wa", "nay", "trước", "hổm"], r"[\s\-_]{0,3}"))]
check("C14 dot bien (c) bo lop wa -> HONG", _hong_voi(_doi_vi_moi(_vi_c)) > 0)
# (d) cho "wa" dung mot minh thanh tu ky (wafer/wa nham)
check("C14 dot bien (d) wa don thanh ky -> HONG", _hong_voi(_doi_vi_moi(_M._VI + ["wa"])) > 0)
# (f) gan lai _SAU_QUA_XAU_RE vao mau "tuan qua" ("tuan qua may ep" lot)
_goc_tuan = _M._ghep(["tuần", "wk", "tháng", "năm", "quý"],
                     ["trước", "trc", "rồi", "này", "sau", "tới", "ngoái", "kia", "qua", "vừa rồi", "vừa qua"], _M._S1)
_ghep_chan = _M._ghep(["tuần", "wk", "tháng", "năm", "quý"], ["qua"], _M._S1) + _M._SAU_QUA_XAU_RE
_vi_f = [v for v in _M._VI if v != _goc_tuan] + [_ghep_chan]
check("C14 dot bien (f) chan tuan-qua -> HONG", _hong_voi(_doi_vi_moi(_vi_f)) > 0)
# (g) bo ngoai le tu hoi cho "tram" ("3 ngay qua tram nao dung" lot)
_sau_g = _M._SAU_QUA_XAU_RE.replace(_M._cum("nào", _M._S1) + "|", "")
_vi_g = [v.replace(_M._SAU_QUA_XAU_RE, _sau_g) for v in _M._VI]
check("C14 dot bien (g) bo ngoai le tram -> HONG", _hong_voi(_doi_vi_moi(_vi_g)) > 0)

print("test_b69_c14_muse: %d ca, %d sai" % (total, fails))
print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
