# -*- coding: utf-8 -*-
"""B78 tester — _open_period_note: ca HAI y (cum cam KPI + khong cham) o MOI nhanh ky mo, vi va en; ky dong -> None;
khong co so la; cau dau khong doi so voi 72aaef3 (oracle B64-8); dot bien (ban sao mktemp) bo cum KPI vi / en -> do.
0 Groq, 0 MES. Chay: python tests/test_b78_tester.py (tu Backend)."""
import datetime as dt
import importlib.util
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
os.environ.setdefault("BACKEND", "groq")
logging.disable(logging.CRITICAL)

from app.ai import synthesis as S  # noqa: E402
from app.dw import gio_vn  # noqa: E402

_GOC = gio_vn.bay_gio
loi = 0
ca = 0
CUM_VI = ("TUYET DOI khong ket luan 'dat / khong dat KPI'", "khong cham")
CUM_EN = ("NEVER conclude KPI 'met / not met'", "do not score")


def check(ten, cond, got=None):
    global loi, ca
    ca += 1
    if not cond:
        loi += 1
        print("SAI ", ten, "->", repr(got)[:200])


def ghim(y, mo, d, h, mi):
    now = dt.datetime(y, mo, d, h, mi, tzinfo=gio_vn.VN)
    gio_vn.bay_gio = lambda n=None, now=now: now if n is None else _GOC(n)
    return now


# (gio ghim, from, to, ky mo?)  — nhanh: 1 ngay, nhieu ngay, 00:00-05:59 hom qua, ranh thang/nam
KICH_BAN = (
    ((2026, 10, 21, 10, 0), "2026-10-21", "2026-10-21", True),     # 1 ngay hom nay
    ((2026, 10, 21, 10, 0), "2026-10-01", "2026-10-31", True),     # nhieu ngay, thang dang chay
    ((2026, 10, 21, 10, 0), "2026-10-15", "2026-10-21", True),
    ((2026, 10, 21, 0, 0), "2026-10-20", "2026-10-20", True),      # 00:00 ngay SX hom qua con chay
    ((2026, 10, 21, 5, 59), "2026-10-20", "2026-10-20", True),
    ((2026, 10, 21, 6, 0), "2026-10-20", "2026-10-20", False),     # 06:00 dong
    ((2026, 1, 1, 0, 30), "2025-12-01", "2025-12-31", True),       # 00:30 01/01 ky T12 van mo
    ((2026, 1, 1, 0, 30), "2025-12-31", "2025-12-31", True),
    ((2026, 1, 1, 6, 30), "2025-12-01", "2025-12-31", False),
    ((2026, 1, 1, 0, 30), "2025-12-30", "2025-12-30", False),
    ((2026, 3, 1, 0, 10), "2026-02-01", "2026-02-28", True),       # ranh thang
    ((2026, 10, 21, 23, 59), "2026-10-21", "2026-10-21", True),
    ((2026, 10, 21, 10, 0), "2026-09-01", "2026-09-30", False),    # thang da qua
)


def chay_bo(note_fn, nhan="thuc"):
    """Chay toan bo kich ban voi ham note_fn(source, is_vi); tra so loi cua bo nay (de dot bien)."""
    n = 0
    for gio, frm, to, mo in KICH_BAN:
        now = ghim(*gio)
        ten = "%s %s..%s" % (now.strftime("%d/%m %H:%M"), frm, to)
        src = {"from": frm, "to": to}
        vi, en = note_fn(src, True), note_fn(src, False)
        if not mo:
            n += not (vi is None and en is None)
            continue
        n += not (isinstance(vi, str) and all(y in vi for y in CUM_VI))
        n += not (isinstance(en, str) and all(y in en for y in CUM_EN))
    return n


try:
    # 1+2: ca that
    for gio, frm, to, mo in KICH_BAN:
        now = ghim(*gio)
        ten = "%s %s..%s" % (now.strftime("%d/%m %H:%M"), frm, to)
        src = {"from": frm, "to": to}
        vi, en = S._open_period_note(src, True), S._open_period_note(src, False)
        if not mo:
            check(ten + " dong -> None", vi is None and en is None, (vi, en))
            continue
        for y in CUM_VI:
            check(ten + " vi " + y, isinstance(vi, str) and y in vi, vi)
        for y in CUM_EN:
            check(ten + " en " + y, isinstance(en, str) and y in en, en)
    # dau vao rac van an toan
    ghim(2026, 10, 21, 10, 0)
    for rac in (None, {}, {"to": ""}, "x", []):
        check("rac %r" % (rac,), S._open_period_note(rac, True) is None and S._open_period_note(rac, False) is None)
    # locale ko / en / vi qua _build_user_message: ko roi ve nhanh en (is_vi False), vi co cum vi
    src = {"from": "2026-10-21", "to": "2026-10-21"}
    rows = [{"lineCode": "L1", "qty": 5}]
    for loc, cum in (("vi", CUM_VI), ("en", CUM_EN), ("ko", CUM_EN), ("ko-KR", CUM_EN), (None, CUM_VI)):
        try:
            msg = S._build_user_message("hom nay", rows, "x", loc, None, source=src)
            check("build locale %s co cum" % loc, all(y in msg for y in cum), msg[-300:])
        except Exception as e:  # noqa: BLE001
            check("build locale %s khong nem loi" % loc, False, repr(e))

    # 3: khong so la — bo gio/ngay hom nay ra, ghi chu khong con chu so nao
    now = ghim(2026, 10, 21, 4, 46)
    for iv in (True, False):
        t = S._open_period_note({"from": "2026-10-21", "to": "2026-10-21"}, iv) or ""
        sach = t.replace("04:46", "").replace("2026-10-21", "")
        check("khong so la (vi=%s)" % iv, not re.search(r"\d", sach), re.findall(r".{10}\d.{10}", sach))
        t2 = S._open_period_note({"from": "2026-10-01", "to": "2026-10-31"}, iv) or ""
        check("ky thang khong ngay 31 (vi=%s)" % iv, "31" not in t2 and "10-31" not in t2, t2[:120])

    # 4: cau dau khong doi so voi 72aaef3
    tmp = tempfile.mkdtemp()
    try:
        goc = subprocess.run(["git", "-C", BACKEND, "show", "72aaef3:Backend/app/ai/synthesis.py"],
                             capture_output=True, text=True, encoding="utf-8")
        check("git show 72aaef3", goc.returncode == 0, goc.stderr[:100])
        p_cu = os.path.join(tmp, "synthesis_cu.py")
        with open(p_cu, "w", encoding="utf-8") as f:
            f.write(goc.stdout)

        def nap(duong, ten):
            sp = importlib.util.spec_from_file_location(ten, duong)
            m = importlib.util.module_from_spec(sp)
            sp.loader.exec_module(m)
            return m
        cu = nap(p_cu, "synthesis_cu")
        ghim(2026, 10, 21, 4, 46)
        for iv, cat in ((True, "VI VAY"), (False, "Therefore")):
            for frm, to in (("2026-10-21", "2026-10-21"), ("2026-10-01", "2026-10-31")):
                s = {"from": frm, "to": to}
                a, b = cu._open_period_note(s, iv), S._open_period_note(s, iv)
                check("phan dau giong 72aaef3 (%s,%s)" % (iv, frm), a and b and a.split(cat)[0] == b.split(cat)[0], (a, b))
                check("phan sau chi them cum cam (%s)" % iv, b and len(b) > len(a))
        # 5: dot bien tren ban sao mktemp
        mon = open(os.path.join(BACKEND, "app", "ai", "synthesis.py"), encoding="utf-8").read()
        dot = {
            "bo cum KPI vi": ("TUYET DOI khong ket luan 'dat / khong dat KPI'; ", ""),
            "bo cum KPI en": ("NEVER conclude KPI 'met / not met' \"\n        \"(pass/fail); ", ""),
            "bo khong cham vi": ("khong cham, ", ""),
            "bo do not score en": ("do not score, never ", "never "),
        }
        # cum en nam tren 2 dong chuoi: dung muc tieu don gian hon
        dot["bo cum KPI en"] = ("NEVER conclude KPI 'met / not met'", "XX")
        check("ban that sach (chay_bo)", chay_bo(S._open_period_note) == 0)
        for ten, (a, b) in dot.items():
            check("dot bien tim thay muc tieu: " + ten, a in mon, a)
            if a not in mon:
                continue
            p = os.path.join(tmp, "mut_%d.py" % (abs(hash(ten)) % 10**8))
            with open(p, "w", encoding="utf-8") as f:
                f.write(mon.replace(a, b, 1))
            try:
                m = nap(p, "synthesis_mut_%d" % (abs(hash(ten)) % 10**8))
                check("dot bien '%s' -> bo test DO" % ten, chay_bo(m._open_period_note) > 0)
            except Exception as e:  # noqa: BLE001
                check("dot bien nap duoc " + ten, False, repr(e))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
finally:
    gio_vn.bay_gio = _GOC

print("%s — %d loi / %d ca" % ("DAT" if not loi else "HONG", loi, ca))
sys.exit(1 if loi else 0)
