# -*- coding: utf-8 -*-
"""Kiem tinh Backend/requirements.txt: SQLAlchemy ghim dong 2.0 va co greenlet (B10c).

Vi sao: `sqlalchemy==2.*` de pip keo SQLAlchemy 2.1.x khi build image moi; 2.1 khong con tu cai
greenlet nen sun_backend chet ngay luc import (`The SQLAlchemy asyncio module requires ... greenlet`).
Prod dang chay 2.0.54 + greenlet 3.5.6 -> ghim 2.0 va bat extra [asyncio] de build lai ra dung nhu prod.

Chay:  python tests/test_requirements_pin.py      (tu thu muc Backend). Khong docker, khong mang.
"""
import io
import os
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REQ = os.path.join(BACKEND, "requirements.txt")
DOCKERFILE = os.path.join(BACKEND, "Dockerfile")

fails = 0


def check(name, cond, got=None):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


# ten[extra,...] specifier ; ten package so sanh khong phan biet hoa thuong, '_' == '-' (PEP 503)
_LINE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[([^\]]*)\])?\s*(.*)$")


def parse(text):
    """Tra ve list (ten_chuan_hoa, set(extra), specifier) — bo dong trong / chu thich / tuy chon pip."""
    out = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        line = line.split(";", 1)[0].strip()  # bo marker moi truong
        m = _LINE.match(line)
        if not m:
            continue
        name = re.sub(r"[-_.]+", "-", m.group(1)).lower()
        extras = {e.strip().lower() for e in (m.group(2) or "").split(",") if e.strip()}
        out.append((name, extras, m.group(3).replace(" ", "")))
    return out


def pins_20(spec):
    """Specifier chi cho phep dong 2.0: ==2.0.*, ==2.0.N, hoac co can tren <2.1 kem can duoi >=2.0."""
    if re.fullmatch(r"==2\.0(\.\*|\.\d+)", spec):
        return True
    parts = spec.split(",")
    return "<2.1" in parts and any(re.fullmatch(r">=2\.0(\.\d+)?", p) for p in parts)


def loi(text):
    """Danh sach loi cua mot noi dung requirements (rong = dat). Tach ra de tu kiem ca hong ben duoi."""
    reqs = parse(text)
    sa = [r for r in reqs if r[0] == "sqlalchemy"]
    errs = []
    if len(sa) != 1:
        return ["can dung 1 dong sqlalchemy, co %d" % len(sa)]
    _, extras, spec = sa[0]
    has_greenlet = any(r[0] == "greenlet" for r in reqs)
    if "asyncio" not in extras and not has_greenlet:
        errs.append("sqlalchemy thieu extra [asyncio] va khong co dong greenlet")
    if not pins_20(spec):
        errs.append("sqlalchemy khong ghim dong 2.0: %r" % spec)
    return errs


# 1. File that cua repo
with open(REQ, "rb") as f:
    raw = f.read()
check("requirements.txt khong co byte dieu khien", not any(b < 32 and b not in (9, 10, 13) for b in raw))
text = raw.decode("utf-8")
check("requirements.txt that dat", loi(text) == [], loi(text))

# 2. Dockerfile van cai tu chinh file nay (neu doi duong dan thi kiem tren vo nghia)
with open(DOCKERFILE, encoding="utf-8") as f:
    df = [ln.strip() for ln in f if not ln.strip().startswith("#")]
check("Dockerfile cai requirements.txt",
      any(re.fullmatch(r"RUN pip install .*-r requirements\.txt", ln) for ln in df), df)

# 3. Tu kiem: cac ca hong phai bi bat (khong thi kiem 1 dat gia)
HONG = [
    ("sqlalchemy==2.*", "ban cu gay su co"),
    ("sqlalchemy[asyncio]==2.*", "co extra nhung tha noi len 2.1"),
    ("sqlalchemy==2.0.*", "ghim 2.0 nhung khong greenlet"),
    ("sqlalchemy[asyncio]", "khong ghim"),
    ("sqlalchemy[asyncio]>=2.0", "khong can tren"),
    ("SQLAlchemy[asyncio]==2.1.*", "dong 2.1"),
    ("asyncpg\n", "mat dong sqlalchemy"),
    ("sqlalchemy[asyncio]==2.0.*\nsqlalchemy==2.*", "hai dong sqlalchemy"),
    ("# greenlet\nsqlalchemy==2.0.*", "greenlet chi trong chu thich"),
]
for t, why in HONG:
    check("bat ca hong: %s" % why, loi(t) != [], t)

DAT = [
    ("sqlalchemy[asyncio]==2.0.*", "extra + 2.0.*"),
    ("SQLAlchemy[asyncio] == 2.0.54", "hoa thuong + ghim cung"),
    ("greenlet==3.*\nsqlalchemy==2.0.*", "greenlet rieng"),
    ("sqlalchemy[asyncio]>=2.0,<2.1", "khoang 2.0"),
]
for t, why in DAT:
    check("chap nhan: %s" % why, loi(t) == [], (t, loi(t)))

print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
