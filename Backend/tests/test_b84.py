"""B84 — nguong_gia_dinh.phan_tich: "đạt" (CON DAU) la dong tu KET QUA -> cau ke / hoi ket qua ("line 2 đạt target OEE 90%",
"đã đạt / chưa đạt / không đạt", "... không?") KHONG la lenh dat nguong. Giu: lenh ro (đặt / set / hãy), cau hoi dem / liet ke /
dieu kien dung nguong de cham (lop H53 / 7383), ten chi so "đạt kế hoạch", cau go khong dau ca cau (mo ho -> hanh vi cu).
0 Groq / MES / DB. Chay: python tests/test_b84.py (tu Backend)."""
import io
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.ai import nguong_gia_dinh as NG  # noqa: E402

fails = 0
n_ca = 0


def check(ten, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", ten, "->", repr(got)[:200])


def loai(c):
    r = NG.phan_tich(c)
    return (r or {}).get("loai")


def ke_ket_qua():
    out = []
    for chu in ("line 2", "Line HE01", "TMS", "tháng 9 TMS", "line L01 hôm qua", "ca 1", "DJVN tuần này", "nhà máy mình"):
        for dt in ("đạt", "đã đạt", "chưa đạt", "không đạt", "đạt được", "vẫn đạt", "đều đạt", "Đạt"):
            out.append("%s %s target OEE 90%%" % (chu, dt))
    for c in ("line 2 đạt target OEE 90% không?", "line 2 đạt target OEE 90% chưa?", "line 2 đạt target OEE 90% rồi",
              "line 2 đạt target OEE 90% đó", "đạt target OEE 90%", "ĐẠT TARGET OEE 90%", "line 2 đạt mục tiêu OEE 90%",
              "line 2 đạt ngưỡng OEE 90%", "line 2 đạt target yield 98%", "line 2 đạt target 90%", "line 2 đã đạt OEE target 90%",
              "line\u200b 2 đạt target OEE 90%", "line 2 đạt target OEE 90 %", "line 2 đạt target OEE ９０%",
              "line 2 achieved the OEE target 90%", "line 2 met OEE target 90%", "TMS reached the OEE target 90%",
              "line 2 missed the OEE target 90%", "2라인 OEE 목표 90% 달성", "2라인 OEE 목표 90% 달성했어"):
        out.append(c)
    return out


def van_dat():
    """Phai van la lenh 'dat' (khong doi)."""
    return ["đặt target OEE 90%", "target OEE 90%", "đặt target OEE đạt 90%", "hãy đặt target OEE 90% để xem line nào đạt",
            "set OEE target 90%", "giúp tôi đặt target OEE 90%, line 2 đạt chưa", "không đạt target OEE 95% có mấy line",
            "chưa đạt target OEE 95% có mấy line", "bao nhiêu line đạt target OEE 90%", "line nào đạt target OEE 90%",
            "những line đạt target OEE 90%", "liệt kê line đạt target OEE 90%", "theo ngưỡng OEE 90% thì line nào đạt",
            "nếu target OEE 90% thì mấy line đạt", "target OEE 95% thì bao nhiêu line không đạt",
            "target đạt kế hoạch 150%", "đặt kế hoạch đạt 95%", "target tỷ lệ đạt kế hoạch 95%", "đổi target OEE 85%",
            "chỉnh target OEE 88%", "OEE 목표 90%로 설정해 주세요", "line 2 dat target OEE 90%", "dat target OEE 90%",
            "which lines met the OEE target 90%", "how many lines reached OEE target 90%", "OEE 목표 90% 달성 몇 라인",
            "set OEE target 90%, then tell me whether line 2 achieved it", "달성률 목표 95%", "계획 달성률 목표 95%"]


def cases():
    for c in ke_ket_qua():
        check("ke ket qua %r khong la lenh dat / hoi lai" % c, loai(c) not in ("dat", "hoi_lai"), NG.phan_tich(c))
    for c in van_dat():
        check("van dat %r" % c, loai(c) == "dat", NG.phan_tich(c))
    # bo / xem / khong_cham khong bi doi
    for c, ky in (("bỏ ngưỡng OEE", "bo"), ("bỏ target, line 2 đạt chưa", "bo"), ("ngưỡng hiện tại là gì", "xem")):
        check("loai khac %r -> %s" % (c, ky), loai(c) == ky, NG.phan_tich(c))
    for c in (None, "", 123, "đạt", "đạt " * 50, "line 2 đạt", "OEE hôm qua bao nhiêu, mục tiêu 95% đạt chưa"):
        check("khong vo %r" % (c if not isinstance(c, str) else c[:20],), loai(c) != "dat", NG.phan_tich(c))


cases()

# ReDoS
for s in ("line " * 4000 + "đạt target OEE 90%", "đạt " * 6000, "tỷ lệ " * 5000 + "đạt", "đạt kế " * 5000 + "hoạch 90%"):
    t = time.process_time()
    NG.phan_tich(s[:NG.CAU_TOI_DA])
    NG._cau_ket_qua(s)
    check("ReDoS %r < 1s" % s[:10], time.process_time() - t < 1.0, time.process_time() - t)

# dot bien: bo lop B84 / xet tren chuoi bo dau -> test phai do
_g = (NG._cau_ket_qua, NG._DAT_KET_QUA_RE, NG._CHAM_NHIEU_RE)
for ten, ap in (("bo lop ket qua", lambda: setattr(NG, "_cau_ket_qua", lambda c: False)),
                ("xet tren chuoi bo dau", lambda: setattr(NG, "_DAT_KET_QUA_RE", __import__("re").compile(r"\bdat\b|đạt|đặt"))),
                ("bo ngoai le cau dem", lambda: setattr(NG, "_CHAM_NHIEU_RE", __import__("re").compile(r"(?!x)x")))):
    sv_f, sv_n = fails, n_ca
    ap()
    with __import__("contextlib").redirect_stdout(io.StringIO()):
        cases()
    do = fails - sv_f
    fails, n_ca = sv_f, sv_n
    NG._cau_ket_qua, NG._DAT_KET_QUA_RE, NG._CHAM_NHIEU_RE = _g
    check("DOT BIEN '%s' phai lam test do" % ten, do > 0, do)
f0 = fails
with __import__("contextlib").redirect_stdout(io.StringIO()):
    cases()
check("sau hoan nguyen: van xanh", fails == f0)

# GHI CHU (khong tinh loi): ngoai lop "đạt" con dau
for c in ("line 2 dat target OEE 90%", "line 2 hit the OEE target 90%"):
    if loai(c) == "dat":
        print("GHI CHU van coi la lenh dat (ngoai pham vi B84: khong dau mo ho / hit):", c)

print("DAT — 0 loi / %d ca" % n_ca if not fails else "HONG — %d loi / %d ca" % (fails, n_ca))
sys.exit(1 if fails else 0)
