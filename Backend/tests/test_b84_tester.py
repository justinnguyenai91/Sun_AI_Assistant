"""B84 tester — nguong_gia_dinh.phan_tich: cau KE KET QUA ("đạt / met / reached / 달성") khong thanh lenh dat nguong; cau ghep
"... đạt 90% rồi, giờ đặt 95%" khong BAO GIO luu 90; ca vi/en/ko, HOA, ky tu vo hinh, ReDoS. 0 Groq / MES / DB.
Chay: python tests/test_b84_tester.py (tu Backend)."""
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


def gia_tri(c):
    r = NG.phan_tich(c) or {}
    return [m.get("gia_tri") for m in (r.get("muc") or [])]


def khong_luu_so(c, so):
    """Khong bao gio luu `so` (loai 'dat' voi muc chua so do)."""
    return not (loai(c) == "dat" and so in gia_tri(c))


# 1. cau ke / hoi ket qua: khong la lenh
for c in ["target OEE 90% đạt chưa", "line 2 đạt target 90% chưa", "line 2 đạt target 90% chưa?", "target OEE 90% đạt chưa vậy",
          "LINE 2 ĐẠT TARGET OEE 90%", "Line 2 Đạt Target OEE 90%", "line 2 đ​ạt target OEE 90%", "line 2 đạt​ target OEE 90%",
          "line 2 ​đạt target OEE 90%", "line 2 đạt﻿ target OEE 90%", "line 2 đạt target OEE 90%​",
          "we met the 90% OEE target", "We met the OEE target 90%", "WE MET THE OEE TARGET 90%", "line 2 achieved OEE target 90%",
          "OEE 90% 달성했어", "OEE 목표 90% 달성했어", "OEE 목표 90% 달성", "line 2 đã đạt mục tiêu OEE 90% hôm qua"]:
    check("ket qua -> khong lenh: %r" % c, loai(c) is None, NG.phan_tich(c))

# 2. cau ghep: so ket qua (90) khong BAO GIO duoc luu; ve lenh (95) luu hoac hoi lai hoac None khong sao
for c in ["line 2 đạt target 90% rồi, giờ đặt 95%", "line 2 đạt target 90% rồi, giờ đặt 95", "line 2 đạt target 90% rồi, đặt lại 95%",
          "line 2 đạt target 90% rồi, set 95%", "line 2 đạt 90%, hãy đặt target 95%", "đã đạt 90% rồi, chốt target 95%",
          "line 2 đạt target 90% rồi, giờ nâng lên 95%", "Line 2 ĐẠT target OEE 90% rồi, GIỜ ĐẶT 95%",
          "line 2 đạt target 90% rồi, đặt target OEE 95%", "set OEE target to 95% since we hit 90%",
          "set OEE target to 95%, we met 90%", "we met the 90% OEE target, now set it to 95%",
          "line 2 reached OEE target 90%, set it to 95%", "line 2 reached OEE target 90%, please set 95%",
          "line 2 met OEE target 90%, now set 95%", "목표 95%로 설정해줘, 90%는 달성", "OEE 90% 달성했으니 목표 95%로 설정해줘"]:
    check("ghep khong luu 90: %r" % c, khong_luu_so(c, 90.0), NG.phan_tich(c))
# lenh ve sau phai con duoc nhan (luu 95 hoac hoi lai), khong nuot im lang
for c in ["line 2 đạt target 90% rồi, giờ đặt 95%", "set OEE target to 95% since we hit 90%",
          "line 2 reached OEE target 90%, set it to 95%", "line 2 đạt target 90% rồi, set 95%"]:
    check("ghep: ve lenh con duoc nhan %r" % c, loai(c) in ("dat", "hoi_lai"), NG.phan_tich(c))
# dong tu ket qua con thieu trong tu dien (hit / hit the target): khong luu so ket qua
for c in ["we hit the OEE target 90%", "line 2 hit the OEE target 90%", "TMS hit OEE target 90% yesterday",
          "line 2 surpassed the OEE target 90%", "we beat the OEE target 90%"]:
    check("en ket qua khac khong luu 90: %r" % c, khong_luu_so(c, 90.0), NG.phan_tich(c))

# 3. khong dau ca cau: mo ho. Chi yeu cau KHONG luu nham so ket qua khi co dong tu ket qua ro rang bang tieng Anh;
#    "dat target 90" (khong dau) = lenh hoac hoi lai deu chap nhan, KHONG duoc crash
for c in ["dat target 90", "line 2 dat target 90% roi", "dat target OEE 90%", "DAT TARGET OEE 90%"]:
    check("khong dau khong crash %r" % c, loai(c) in (None, "dat", "hoi_lai"), NG.phan_tich(c))

# [GHI NHAN/NEN] khong dau ca cau + khong dong tu lenh ro: nen hoi lai thay vi luu (khong lam file do)
for c in ["line 2 dat target OEE 90%", "line 2 dat target OEE 90% roi"]:
    if loai(c) == "dat":
        print("GHI NHAN/NEN khong dau van luu 90 (nen hoi lai):", c)

# 4. lenh that van la lenh
for c in ["đặt target OEE 90%", "Đặt target OEE 90%", "ĐẶT TARGET OEE 90%", "hãy đặt target OEE 90% cho line 2", "set OEE target 95%",
          "Set OEE target to 95%", "OEE 목표 90%로 설정해줘", "giúp tôi đặt target OEE 90%", "đặt target 90% nhé, line 2 đạt rồi",
          "dat target OEE 90%"]:
    check("lenh that van lenh: %r" % c, loai(c) in ("dat", "hoi_lai"), NG.phan_tich(c))
for c in ["line 2 đạt kế hoạch target OEE 90%", "tỷ lệ đạt target OEE 90% đặt giúp tôi"]:
    check("ten chi so khong chan lenh: %r" % c, loai(c) in ("dat", "hoi_lai", None), NG.phan_tich(c))

# 5. dot bien
for c in [None, "", "đạt", "đạt " * 3000, "达", "\x00đạt\x00", 123, "đạt target OEE", "đạt 90%", "met", "달성", "đạt  \t\n target OEE 90%"]:
    try:
        r = NG.phan_tich(c)
        check("dot bien %r" % str(c)[:10], r is None or isinstance(r, dict))
    except Exception as e:  # noqa: BLE001
        check("dot bien %r khong nem loi" % str(c)[:10], False, e)

# 6. ReDoS
t = time.process_time()
for c in ["đạt " * 5000 + "target OEE 90%", "a" * 20000 + " đạt target", "line 2 " + "đạt " * 4000 + "đặt 95%", "met " * 5000,
          "달성" * 8000 + " 목표 90%", "đạt" + " " * 20000 + "target OEE 90%", "đạt​" * 8000 + "target 90%"]:
    NG.phan_tich(c)
check("ReDoS 20k < 1 s", time.process_time() - t < 1.0, time.process_time() - t)

print("DAT — 0 loi / %d ca" % n_ca if not fails else "HONG — %d loi / %d ca" % (fails, n_ca))
sys.exit(1 if fails else 0)
