"""B83 v2 tester — phan them eebeb9e: "anh bảo đặt target OEE 90%" (ngoi 1-2 + bao/noi/keu + lenh) phai LUU;
"anh Bảo chốt target 90%" (ten rieng Bao) KHONG luu; hoi quy B81/B83. 0 Groq / MES / DB.
Chay: python tests/test_b83v2_tester.py (tu Backend). Can ma B83 (9f10008) + eebeb9e."""
import io
import os
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-b83v2", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
       "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b83v2:x@127.0.0.1:1/khong_co"}
for _k, _v in ENV.items():
    os.environ.setdefault(_k, _v)

import app.app as A  # noqa: E402
from app.ai import nguong_gia_dinh as NG  # noqa: E402

fails = 0
n_ca = 0


def check(ten, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", ten, "->", repr(got)[:200])


def luu(c):
    r = NG.phan_tich(c)
    return bool(r) and r.get("loai") == "dat" and not A._la_loi_ke_lai(c, NG._chuan)


# lenh that: ngoi 1-2 + bao/noi/keu + lenh -> LUU
for c in ["anh bảo đặt target OEE 90%", "tôi bảo đặt target OEE 90%", "em bảo đặt target OEE 90%", "em nói đặt target OEE 90%",
          "anh kêu đặt target OEE 90%", "anh bao dat target OEE 90%", "sếp bảo anh đặt target OEE 90%", "anh bảo đặt target OEE 90%!",
          "Anh bảo đặt target OEE 90%", "ANH BẢO ĐẶT TARGET OEE 90%", "anh bảo đặt target OEE 90% cho line 2", "anh bảo set OEE target 90%"]:
    check("luu: %r" % c, luu(c), NG.phan_tich(c))
# ten rieng Bao (hoa) + chot -> KHONG luu
for c in ["anh Bảo chốt target 90%", "anh Bảo chốt target OEE 90%", "chị Bảo chốt target OEE 90%", "ông Bảo quyết target OEE 90%",
          "anh Bảo đã chốt target OEE 90%", "anh Nam bảo chốt target OEE 90%", "anh Bảo ra lệnh target OEE 90%"]:
    check("khong luu ten rieng: %r" % c, not luu(c), NG.phan_tich(c))
# ca mo ho ghi nhan (khong ep): ten rieng + dat. Cho phep luu hoac khong, chi ghi lai o bao cao
# hoi quy ke lai B81/B83
for c in ["sếp chốt target OEE 90%", "sếp bảo target OEE 90%", "anh Nam chốt target OEE 90%", "my boss said target OEE 90%",
          "đồn là target OEE 90%", "the boss set OEE target to 90%", "theo sếp thì target OEE 90%", "per the boss, OEE target 90%",
          "사장님이 OEE 목표 90%라고 했어", "OEE 목표 90%래", "anh ấy chốt target OEE 90%", "sếp đặt target OEE 90%"]:
    check("ke lai van chan: %r" % c, not luu(c), NG.phan_tich(c))
# S1 21/10: giu B81 — chu the ngoi 3 + bao + DAT = nguoi dung chuyen loi yeu cau dat toi Sun (cung cau truc
# "sep bao dat ..." da gop o B81) -> LUU. Truoc day ca nay o nhom "ke lai van chan" la oracle sai.
for c in ["giám đốc bảo đặt target OEE 90%", "anh Bảo bảo đặt target OEE 90%"]:
    check("chuyen loi dat toi Sun van luu (S1 21/10): %r" % c, luu(c), NG.phan_tich(c))
for c in ["đặt target OEE 90%", "Ok chốt target OEE 90%", "anh ơi đặt target OEE 90%", "set OEE target 90%",
          "sếp đã chốt target OEE 90%, đặt giúp tôi", "đặt target OEE 90% theo yêu cầu của sếp"]:
    check("lenh that van luu: %r" % c, luu(c), NG.phan_tich(c))
t = time.process_time()
for c in ["anh " + "bảo " * 5000 + "đặt target 90%", "anh Bảo" + " " * 20000 + "chốt target 90%", "anh bảo " * 3000]:
    A._la_loi_ke_lai(c, NG._chuan)
check("ReDoS < 1 s", time.process_time() - t < 1.0, time.process_time() - t)

print("DAT — 0 loi / %d ca" % n_ca if not fails else "HONG — %d loi / %d ca" % (fails, n_ca))
sys.exit(1 if fails else 0)
