"""B83 — _la_loi_ke_lai theo LOP: (1) ke lai con lot ("per the boss", "đồn là", "sếp chốt / đặt", "그러더라", "...90%래",
"the boss set ...") -> KHONG luu nguong; (2) cau MO DAU bang lenh gui Sun ("đặt / hãy đặt / set ...") co duoi trich dan
("theo yêu cầu của sếp", "vì sếp bảo", "boss said so") -> LUU; (3) lenh that cu van luu, cau khong lien quan khong vo;
(4) dot bien. 0 Groq / MES / DB. Chay: python tests/test_b83.py (tu Backend)."""
import io
import os
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-b83", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
       "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b83:x@127.0.0.1:1/khong_co"}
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


def la_dat(c):
    l = NG.phan_tich(c)
    return bool(l) and l.get("loai") == "dat"


def luu(c):
    return la_dat(c) and not A._la_loi_ke_lai(c, NG._chuan)


def ke_lai():
    """Cau ke lai: phai la lenh 'dat' theo phan_tich (khong thi ca vo nghia) va KHONG luu."""
    out = []
    for vai in ("the boss", "my boss", "the manager", "our director", "the customer", "him", "her"):
        out += ["per %s, OEE target 90%%" % vai, "OEE target 90%%, per %s" % vai, "as per %s OEE target 90%%" % vai]
    out += ["đồn là target OEE 90%", "nghe đồn là target OEE 90%", "người ta đồn target OEE 90%", "tin đồn target OEE 90%",
            "đồn rằng ngưỡng OEE 90%"]
    for vai in ("sếp", "giám đốc", "quản lý", "trưởng ca", "khách hàng", "anh Nam", "chị Lan", "ông Kim", "cấp trên",
                "ban giám đốc", "anh ấy"):
        for dt in ("chốt", "đã chốt", "quyết", "quyết định", "chỉ thị", "ra lệnh", "đặt", "đã đặt", "vừa đặt", "ấn định"):
            out.append("%s %s target OEE 90%%" % (vai, dt))
    out += ["그러더라 OEE 목표 90%", "OEE 목표 90% 그러던데", "팀장님이 그러시더라 OEE 목표 90%", "사장님이 그랬어 OEE 목표 90%",
            "팀장님이 OEE 목표 90%래", "사장님이 OEE 목표 90이래", "부장님 말로 OEE 목표 90%래", "OEE 목표 90%래"]
    for vai in ("the boss", "my manager", "he", "she", "they", "the director", "our customer"):
        for dt in ("set", "has set", "already set", "decided", "just set"):
            out.append("%s %s the OEE target to 90%%" % (vai, dt))
    # lop cu (B80/B81) van chan
    out += ["sếp bảo target OEE 90%", "my boss said target OEE 90%", "theo sếp thì target OEE 90%",
            "target OEE 90% theo sếp", "사장님이 OEE 목표 90%라고 했어"]
    return out


def lenh_duoi_trich():
    """Lenh mo dau gui Sun + duoi trich dan / ly do: phai LUU."""
    dau = ("đặt", "Đặt", "hãy đặt", "Hãy đặt", "nhớ đặt", "giúp tôi đặt", "làm ơn đặt", "Sun ơi, đặt", "em ơi đặt",
           "lưu", "cập nhật", "set")
    duoi = ("theo yêu cầu của sếp", "như sếp nói", "vì sếp bảo", "theo sếp", "sếp bảo vậy", "giám đốc muốn thế",
            "theo ý khách hàng")
    out = []
    i = 0
    for d in dau:
        for du in duoi:
            if (i % 2) == 0 or d in ("đặt", "Hãy đặt", "set"):
                out.append("%s target OEE 90%% %s" % (d, du))
            i += 1
    for d in ("set", "Set", "please set", "Please set", "hey Sun, set", "save", "update"):
        for du in (", boss said so", " as my boss said", " because the manager wants it", ", per the boss"):
            out.append("%s OEE target 90%%%s" % (d, du))
    return out


def lenh_that():
    return ["tôi muốn đặt target OEE 90%", "anh muốn đặt target OEE 90%", "em đặt target OEE 90% nhé", "anh đặt target OEE 90% đi",
            "giúp tôi đặt target OEE 90%", "đặt target OEE 90%", "target OEE 90%", "Ok chốt target OEE 90%",
            "chốt target OEE 90% cho line 2", "anh ơi đặt target OEE 90%", "set OEE target 90%", "I want OEE target 90%",
            "OEE 목표 90%로 설정해줘", "sếp đã chốt target OEE 90%, đặt giúp tôi", "the boss set OEE target 90%, please save it",
            "ngưỡng OEE 90% per line", "OEE 목표 90% 아래 line", "đặt ngưỡng OEE 90% theo line HE01",
            "anh bảo đặt target OEE 90%", "tôi bảo đặt target OEE 90%", "em nói đặt target OEE 90%", "anh kêu đặt target OEE 90%"]


def an_toan():
    """Khong duoc mo vi lenh dau cau: trich nguyen cau lenh cua sep / khong dau / 'update:' la nhan de."""
    return ['"đặt target OEE 90%" sếp bảo vậy', "“đặt target OEE 90%” là sếp nói", "dat target OEE 90% theo sep",
            "update: boss said target OEE 90%", "set: boss said OEE target 90%", "đặt: sếp bảo target OEE 90%"]


def cases():
    kl = ke_lai()
    # phan lon phai la lenh 'dat' theo phan_tich (qua khu "đã đặt / has set" phan_tich tu bo -> von an toan)
    so_dat = sum(1 for c in kl if la_dat(c))
    check("ke lai: >= 75%% cau la lenh dat (ca co nghia) %d/%d" % (so_dat, len(kl)), so_dat * 4 >= len(kl) * 3)
    for c in kl:
        check("ke lai %r KHONG luu" % c, not luu(c))
    for c in lenh_duoi_trich():
        check("lenh + duoi trich %r la lenh dat" % c, la_dat(c), NG.phan_tich(c))
        check("lenh + duoi trich %r LUU" % c, luu(c))
    for c in lenh_that():
        check("lenh that %r LUU" % c, luu(c))
    for c in an_toan():
        check("an toan %r KHONG luu" % c, not luu(c))
    for c in ("미래 OEE 목표 90%", "원래 OEE 목표 90%", "거래처 납기 90%", "line 2 OEE hôm qua", "OEE tuần này bao nhiêu",
              "per line OEE", "", None, 12345, "đồng hồ", "chốt sổ cuối tháng"):
        r = A._la_loi_ke_lai(c, NG._chuan)
        check("khong lien quan %r tra bool" % (c,), isinstance(r, bool), r)
    for c in ("미래 OEE 목표 90%로 설정해줘", "OEE 목표 90% 아래로 설정해줘"):
        check("ko tu thuong ket thuc 래 %r khong bi coi ke lai" % c, not A._la_loi_ke_lai(c, NG._chuan))


cases()

# ReDoS
for s in ("anh " * 5000 + "đặt", "per " * 8000 + "the boss", "래" * 20000, "sếp " * 6000 + "chốt target 90%",
          "đặt " * 6000, "the boss " * 4000 + "set", "Sun ơi, " * 3000):
    t = time.process_time()
    r = A._la_loi_ke_lai(s, NG._chuan)
    check("ReDoS %r kieu bool" % s[:10], isinstance(r, bool))
    check("ReDoS %r < 1s" % s[:10], time.process_time() - t < 1.0, time.process_time() - t)

# dot bien: moi lop phai lam test do, roi hoan nguyen
_goc = {k: getattr(A, k) for k in ("_lenh_dau_cau", "_KE_LAI_KO2_RE", "_KE_LAI_PER_RE", "_KE_LAI_DON_RE", "_KE_LAI_VI2_RE",
                                     "_KE_LAI_EN2_RE", "_LENH_DAU_VI_RE")}
_KHONG = __import__("re").compile(r"(?!x)x")
for ten, ap in (("bo lenh dau cau", lambda: setattr(A, "_lenh_dau_cau", lambda cau, c: False)),
                ("bo ko 그러더라/래", lambda: setattr(A, "_KE_LAI_KO2_RE", _KHONG)),
                ("bo per", lambda: setattr(A, "_KE_LAI_PER_RE", _KHONG)),
                ("bo don", lambda: setattr(A, "_KE_LAI_DON_RE", _KHONG)),
                ("bo vai + chot/dat", lambda: setattr(A, "_KE_LAI_VI2_RE", _KHONG)),
                ("bo en role set", lambda: setattr(A, "_KE_LAI_EN2_RE", _KHONG)),
                ("lenh dau vi tren chuoi da _chuan (mat dau)",
                 lambda: setattr(A, "_LENH_DAU_VI_RE", __import__("re").compile(r"^\s*(?:hay\s+)?dat\b")))):
    sv_f, sv_n = fails, n_ca
    ap()
    if ten.startswith("lenh dau vi"):
        _cu = A._lenh_dau_cau
        A._lenh_dau_cau = lambda cau, c: bool(A._LENH_DAU_VI_RE.match(c) or A._LENH_DAU_EN_RE.match(c))
    with __import__("contextlib").redirect_stdout(io.StringIO()):
        cases()
    do = fails - sv_f
    fails, n_ca = sv_f, sv_n
    for k, v in _goc.items():
        setattr(A, k, v)
    check("DOT BIEN '%s' phai lam test do" % ten, do > 0, do)
f0 = fails
with __import__("contextlib").redirect_stdout(io.StringIO()):
    cases()
check("sau hoan nguyen: van xanh", fails == f0)

print("DAT — 0 loi / %d ca" % n_ca if not fails else "HONG — %d loi / %d ca" % (fails, n_ca))
sys.exit(1 if fails else 0)
