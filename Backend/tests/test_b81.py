"""B81 — ke lai loi nguoi khac (ngoi ba: sep / anh ay / boss / he / 사장님 ...) vi/en/ko -> KHONG luu nguong;
lenh that van luu. Chay: python tests/test_b81.py (tu Backend). 0 Groq / MES / DB."""
import contextlib
import io
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-b81", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
       "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b81:x@127.0.0.1:1/khong_co"}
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


def luu(cau):
    l = NG.phan_tich(cau)
    return bool(l and l.get("loai") == "dat" and not A._la_loi_ke_lai(cau, NG._chuan))


KE_LAI = [
    # 6 cau de bai
    "my boss said target OEE 90%", "my boss wants OEE target 90%", "the boss told me the OEE target is 90%",
    "anh ấy nói target OEE 90%", "theo sếp thì target OEE 90%", "사장님이 OEE 목표 90%라고 했어",
    # bien the vi (co/khong dau, hoa/thuong, dau cau)
    "Anh ấy nói target OEE 90%.", "ANH ẤY NÓI TARGET OEE 90%", "anh ay noi target OEE 90%", "chị ấy bảo target OEE là 90%",
    "Theo sếp, target OEE 90%", "theo sep thi target OEE 90%", "Theo giám đốc thì target OEE 90%!", "họ yêu cầu target OEE 90%",
    "ông ấy muốn target OEE 90%", "khách nói target OEE 90%", "sếp bảo target OEE 90%",
    # bien the en
    "My boss said target OEE 90%.", "MY BOSS SAID TARGET OEE 90%", "the manager wants OEE target 90%", "he said the OEE target is 90%",
    "She told me OEE target 90%", "they asked for OEE target 90%", "the customer requires OEE target 90%",
    "according to my boss, OEE target is 90%", "my boss said the target is set to 90% OEE",
    # bien the ko
    "사장님이 OEE 목표 90%라고 했어요", "사장님이 OEE 목표 90%래요", "부장님이 OEE 목표 90%라고 하더라", "팀장님은 OEE 목표를 90%로 원하세요",
    "고객이 OEE 목표 90%라고 했습니다", "사장님이 OEE 목표 90%라고 했어.", "우리 사장님이 OEE 목표 90%대요",
]
LENH = [
    "đặt ngưỡng OEE 90%", "Đặt target OEE 90%", "dat nguong OEE 90%", "target OEE 90%", "sếp bảo anh đặt target OEE 90%",
    "sếp nói: đặt target OEE 90%", "anh đặt target OEE 90%", "anh ấy bảo đặt target OEE 90%", "theo sếp thì đặt target OEE 90%",
    "Set OEE target to 90%", "set OEE target 90%", "please set the OEE target to 90%", "my boss said set OEE target to 90%",
    "my boss said: set OEE target 90%", "OEE 목표를 90%로 설정", "OEE 목표 90%로 설정해 줘", "OEE 목표를 90%로 설정해줘",
    "사장님이 OEE 목표를 90%로 설정하라고 했어", "OEE 목표 90%로 저장해 주세요",
]
KHONG_LIEN_QUAN = [  # khong co so / khong phai nguong: khong doi
    "sếp bảo xem OEE", "my boss said show OEE", "사장님이 OEE 보여달래요", "OEE tháng 8 là bao nhiêu",
]


def cases():
    for c in KE_LAI:
        check("ke lai %r -> KHONG luu" % c, not luu(c))
    for c in LENH:
        check("lenh %r -> luu" % c, luu(c))
    for c in ("sếp bảo target OEE 90%", "Sếp bảo target OEE là 90%", "giám đốc nói target OEE 90%",
              "trưởng phòng yêu cầu target OEE 90%"):
        check("B80 cu %r khong luu" % c, not luu(c))
    for c in ("sếp bảo đặt target OEE 90%", "anh muốn đặt target OEE 90%", "Sếp bảo, đặt target OEE 90%"):
        check("B80 cu %r luu" % c, luu(c))
    for c in KHONG_LIEN_QUAN:
        l = NG.phan_tich(c)
        check("doi chung %r khong thanh lenh dat" % c, not (l and l.get("loai") == "dat"), l)
        check("doi chung %r _la_loi_ke_lai khong vo" % c, isinstance(A._la_loi_ke_lai(c, NG._chuan), bool))
    check("rong / None khong vo", A._la_loi_ke_lai(None, NG._chuan) is False and A._la_loi_ke_lai("", NG._chuan) is False)


cases()

# dot bien: moi lan phai lam test do, roi hoan nguyen
_goc = (A._KE_LAI_EN_RE, A._KE_LAI_KO_RE, A._la_loi_ke_lai)
NEVER = re.compile(r"(?!)")
for ten, ap in (("bo nhanh en", lambda: setattr(A, "_KE_LAI_EN_RE", NEVER)),
                ("bo nhanh ko", lambda: setattr(A, "_KE_LAI_KO_RE", NEVER)),
                ("moi cau co sep = ke lai",
                 lambda: setattr(A, "_la_loi_ke_lai", lambda c, ch: "sep" in ch(str(c)))),
                ("khong bao gio ke lai", lambda: setattr(A, "_la_loi_ke_lai", lambda c, ch: False))):
    sv_f, sv_n = fails, n_ca
    ap()
    with contextlib.redirect_stdout(io.StringIO()):
        cases()
    do = fails - sv_f
    fails, n_ca = sv_f, sv_n
    A._KE_LAI_EN_RE, A._KE_LAI_KO_RE, A._la_loi_ke_lai = _goc
    check("DOT BIEN '%s' phai lam test do" % ten, do > 0, do)
f0 = fails
cases()
check("sau hoan nguyen: van xanh", fails == f0)

print("DAT — 0 loi / %d ca" % n_ca if not fails else "HONG — %d loi / %d ca" % (fails, n_ca))
sys.exit(1 if fails else 0)
