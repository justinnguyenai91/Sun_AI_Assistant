# -*- coding: utf-8 -*-
"""Ghim goi (chu SP 07/10): moi dong trong requirements.txt phai ghim dung ban (==x.y.z, khong *, khong
>=), va python dang chay test (.venv) phai cai DUNG ban do — lech -> HONG (test xanh tren ban khac prod la
test sai).

Chay:  python tests/test_ghim_goi.py   (tu thu muc Backend, bang .venv/bin/python)
"""
import os
import re
import sys
from importlib import metadata

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REQ = os.path.join(BACKEND, "requirements.txt")

# ten[extras]==ban — ban khong chua * < > , ;
_DONG = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(\[[A-Za-z0-9_,.-]+\])?==([A-Za-z0-9.+!-]+)$")

fails = 0
total = 0


def check(name, cond, chi_tiet=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, chi_tiet)


def doc_ghim(path):
    """-> (list (ten, ban), list dong khong ghim dung)."""
    ghim, hong = [], []
    with open(path, encoding="utf-8") as f:
        for so, dong in enumerate(f, 1):
            s = dong.split("#", 1)[0].strip()
            if not s:
                continue
            m = _DONG.match(s)
            if not m:
                hong.append("%d: %s" % (so, s))
                continue
            ghim.append((m.group(1), m.group(3)))
    return ghim, hong


def ban_cai(ten):
    try:
        return metadata.version(ten)
    except metadata.PackageNotFoundError:
        return None


def lech(ghim, lay=ban_cai):
    return [(t, b, lay(t)) for t, b in ghim if lay(t) != b]


def main():
    # 1) bo phan tich dong: ca ghim dung / khong ghim
    for s, ok in [("asyncpg==0.32.0", True), ("uvicorn[standard]==0.30.6", True),
                  ("SQLAlchemy[asyncio]==2.0.54", True), ("python-dateutil==2.9.0.post0", True),
                  ("asyncpg", False), ("fastapi==0.115.*", False), ("pydantic>=2", False),
                  ("pandas==3.0.6; python_version>'3'", False), ("redis==5.*", False)]:
        check("dong %r ghim=%s" % (s, ok), bool(_DONG.match(s)) == ok)

    # 2) requirements.txt that: moi dong deu ghim dung
    ghim, hong = doc_ghim(REQ)
    check("requirements.txt co goi", len(ghim) >= 15, len(ghim))
    check("requirements.txt moi dong ghim ==ban", not hong, hong)
    ten = [t.lower().replace("_", "-") for t, _ in ghim]
    check("requirements.txt khong trung goi", len(ten) == len(set(ten)))
    for t in ("asyncpg", "websockets", "fastapi", "sqlalchemy", "uvicorn", "greenlet"):
        check("requirements.txt ghim %s" % t, t in ten)

    # 3) dot bien: ban cai khac ban ghim -> phai bao lech
    gia = {"asyncpg": "0.31.0", "websockets": "17.2"}
    l = lech([("asyncpg", "0.32.0"), ("websockets", "17.2")], lay=gia.get)
    check("dot bien: asyncpg 0.31 vs ghim 0.32 bi bat", l == [("asyncpg", "0.32.0", "0.31.0")], l)
    check("dot bien: goi chua cai bi bat", lech([("khong-co-goi-nay", "1.0")]) == [("khong-co-goi-nay", "1.0", None)])

    # 4) .venv dang chay khop ban ghim
    l = lech(ghim)
    for t, b, c in l:
        print("LECH %s: ghim %s, .venv %s" % (t, b, c))
    check(".venv khop requirements.txt (%s)" % sys.executable, not l, "%d goi lech" % len(l))

    print("%d/%d ca dung" % (total - fails, total))
    print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
