# -*- coding: utf-8 -*-
"""B42b vong 3 — kiem thu doc lap (tester): so khong huu han / so rat lon o moi truong KG_QUALITY.

  W1 _kg_quality: NaN / +-Infinity / 1e400 o nut, canh, mo_coi, bom -> None; int rat lon (10**400, huu han) -> khong
     duoc nem (math.isfinite(int qua lon) nem OverflowError).
  W2 trung_tam co bac NaN/Infinity -> khong luu so vo nghia.
  W3 _prev_kg_quality: jsonl cu co NaN/Infinity/10**400 -> khong nem, bo qua ban ghi do, lay moc dung dang.
  W4 Decimal / int rat lon huu han (10**30) / float 1e308 -> _kg_quality_lines + kg_quality_warn in duoc.
  W5 job.run that (python gia): KG_QUALITY co 10**400 -> job khong chet, khong luu, co canh_bao graph; jsonl cu
     (moc dem truoc) co 10**400 / Infinity -> job + write_report khong chet.
Thu muc tam bang tempfile.mkdtemp, xoa qua chinh bien do. Khong DB, khong Groq/MES.
Chay: python tests/test_b42b_tester3.py (tu Backend).
"""
import io
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime
from decimal import Decimal

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import job_dem as jd  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    print(("  DAT  " if cond else "  HONG ") + name)
    if not cond:
        fails += 1


def call(fn):
    try:
        return "ok", fn()
    except Exception as e:  # noqa: BLE001 — ca nay do chinh viec nem
        return "NEM %s: %s" % (type(e).__name__, e), None


def line(raw):
    return call(lambda: jd._kg_quality("2026-10-04 INFO KG_QUALITY: " + raw))


BIG = "1" + "0" * 400  # int huu han, json.loads tra int (khong phai float)
BASE = {"nut": {"FAC01": {"material": 1000}}, "canh": {"FAC01": {"chua": [2000, 100]}},
        "mo_coi": {"FAC01": {"material": [1000, 300]}}, "bom": {"FAC01": [1000, 70]}, "trung_tam": []}

# --------------------------------------------------------------------------- W1
for tok in ("NaN", "Infinity", "-Infinity", "1e400", "-1e400"):
    for field, raw in (("nut", '{"nut": {"FAC01": {"m": %s}}}'),
                       ("canh[1]", '{"canh": {"FAC01": {"r": [10, %s]}}}'),
                       ("mo_coi[0]", '{"nut": {"FAC01": {"m": 1}}, "mo_coi": {"FAC01": {"m": [%s, 1]}}}'),
                       ("bom[1]", '{"nut": {"FAC01": {"m": 1}}, "bom": {"FAC01": [10, %s]}}')):
        st, q = line(raw % tok)
        check("W1 %s = %s -> khong nem, None (%s)" % (field, tok, st), st == "ok" and q is None)
for field, raw in (("nut", '{"nut": {"FAC01": {"m": %s}}}'),
                   ("canh[0]", '{"canh": {"FAC01": {"r": [%s, 1]}}}'),
                   ("bom[0]", '{"nut": {"FAC01": {"m": 1}}, "bom": {"FAC01": [%s, 1]}}')):
    st, q = line(raw % BIG)
    check("W1 %s = 10**400 (int huu han) -> _kg_quality khong nem (%s)" % (field, st[:90]), st == "ok")

# --------------------------------------------------------------------------- W2 trung_tam
for tok in ("NaN", "Infinity"):
    st, q = line('{"nut": {"FAC01": {"m": 1}}, "trung_tam": [["FAC01", "m", 1, %s, "X"]]}' % tok)
    check("W2 trung_tam bac = %s -> khong luu so vo nghia (q=%s)" % (tok, q), st == "ok" and q is None)

# --------------------------------------------------------------------------- W3 jsonl cu
root = tempfile.mkdtemp(prefix="sun_test_b42b_tester3_")
try:
    with open(os.path.join(root, "2026-10-01.jsonl"), "wb") as f:
        f.write(json.dumps({"run": "2026-10-01T01:30", "kg_quality": BASE}).encode() + b"\n")
    with open(os.path.join(root, "2026-10-02.jsonl"), "wb") as f:
        f.write(b'{"run": "2026-10-02T01:30", "kg_quality": {"canh": {"FAC01": {"r": [Infinity, 1]}}}}\n')
        f.write(b'{"run": "2026-10-02T01:31", "kg_quality": {"bom": {"FAC01": [10, NaN]}}}\n')
        f.write(b'{"run": "2026-10-02T01:32", "kg_quality": {"mo_coi": {"FAC01": {"m": [-Infinity, 1]}}}}\n')
    st, got = call(lambda: jd._prev_kg_quality(root, "2026-10-03T01:30"))
    check("W3 jsonl cu NaN/Infinity o canh/bom/mo_coi -> bo qua, lay dem 01 (%s)" % st, st == "ok" and got == BASE)
    with open(os.path.join(root, "2026-10-02.jsonl"), "ab") as f:
        f.write(('{"run": "2026-10-02T01:33", "kg_quality": {"nut": {"FAC01": {"m": %s}}}}\n' % BIG).encode())
    st, got = call(lambda: jd._prev_kg_quality(root, "2026-10-03T01:30"))
    check("W3 jsonl cu co nut 10**400 -> _prev_kg_quality khong nem (%s)" % st[:90], st == "ok")
finally:
    shutil.rmtree(root, ignore_errors=True)

# --------------------------------------------------------------------------- W4 in duoc
DEC = {"nut": {"FAC01": {"m": Decimal("12345678901234567890")}}, "canh": {"FAC01": {"r": [Decimal(10), Decimal(3)]}}}
st, ls = call(lambda: jd._kg_quality_lines(DEC, None))
# json.loads khong bao gio tra Decimal -> chi can khong nem (in bang hoac dong CANH BAO sai dang deu chap nhan)
check("W4 Decimal (khong den tu json) -> lines khong nem (%s)" % st, st == "ok" and ls)
H = {"nut": {"FAC01": {"m": 10 ** 30}}, "canh": {"FAC01": {"r": [10 ** 30, 3]}}}
st, q = line(json.dumps(H))
check("W4 10**30 qua _kg_quality -> chap nhan (%s)" % st, st == "ok" and q == H)
st, ls = call(lambda: jd._kg_quality_lines(H, {"nut": {"FAC01": {"m": 10 ** 31}}}))
check("W4 10**30 -> lines in du chu so (%s)" % st, st == "ok" and any("1" + ".000" * 10 in x for x in ls))
st, w = call(lambda: jd.kg_quality_warn(H, {"nut": {"FAC01": {"m": 10 ** 31}}}))
check("W4 10**31 -> 10**30 canh bao giam nut (%s %s)" % (st, w), st == "ok" and any("nut giam" in x for x in w))
F = {"nut": {"FAC01": {"m": 1e308}}, "canh": {"FAC01": {"r": [1e308, 1]}}}
st, q = line(json.dumps(F))
check("W4 float 1e308 (huu han) -> chap nhan, lines khong nem (%s)" % st,
      st == "ok" and q is not None and call(lambda: jd._kg_quality_lines(q, None))[0] == "ok")

# --------------------------------------------------------------------------- W5 job.run that
FAKE = r'''import json, os, sys
cfg = json.loads(os.environ["B42B_T3_GIA"])
mod = sys.argv[2].rsplit(".", 1)[-1]
if mod == "build_sun_core" and "--check" in sys.argv:
    if cfg.get("raw") is not None:
        print("2026-10-04 INFO KG_QUALITY: " + cfg["raw"])
    print("2026-10-04 INFO KIEM: DAT")
else:
    print("2026-10-04 INFO KET QUA: gia")
'''
root = tempfile.mkdtemp(prefix="sun_test_b42b_tester3_job_")
saved = os.environ.get("B42B_T3_GIA")
try:
    dest = os.path.join(root, "backups")
    logs_dir = os.path.join(root, "job_dem")
    os.makedirs(dest)
    os.makedirs(logs_dir)
    fake = os.path.join(root, "gia.py")
    with open(fake, "w", encoding="utf-8") as f:
        f.write(FAKE)
    py = os.path.join(root, "python_gia")
    with open(py, "w", encoding="utf-8") as f:
        f.write("#!/bin/sh\nexec %s %s \"$@\"\n" % (sys.executable, fake))
    os.chmod(py, 0o755)
    steps = (jd.Buoc("build_core", "build_core", ()), jd.Buoc("build_sun_core --check", "build_sun_core", ("--check",)))

    def job(day, raw):
        os.environ["B42B_T3_GIA"] = json.dumps({"raw": raw})
        try:
            return jd.run(logs_dir, dest, False, os.path.join(root, "khong_co_reader"), python=py, steps=steps,
                          out=lambda s: None, now=datetime(2026, 10, day, 1, 30, tzinfo=jd.VN))
        except Exception as e:  # noqa: BLE001
            return "NEM %s: %s" % (type(e).__name__, e)

    def recs(day):
        p = os.path.join(logs_dir, "2026-10-%02d.jsonl" % day)
        if not os.path.exists(p):
            return []
        with open(p, encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]

    def pick(day, buoc):
        t = [r for r in recs(day) if r.get("buoc") == buoc]
        return t[0] if t else {}

    rc = job(1, json.dumps(BASE))
    check("W5 dem 01 dung dang -> rc 0 (%s)" % (rc,), rc == 0)
    rc = job(2, '{"nut": {"FAC01": {"material": Infinity}}}')
    cb = [x for x in (pick(2, "(tong)").get("canh_bao") or []) if x.startswith("graph:")]
    check("W5 dem 02 KG_QUALITY Infinity -> rc 0, khong luu, canh_bao graph (%s %s)" % (rc, cb),
          rc == 0 and "kg_quality" not in pick(2, "build_sun_core --check") and len(cb) == 1)
    # jsonl cu (ban job truoc ban sua) da luu so khong huu han lam moc
    with open(os.path.join(logs_dir, "2026-10-02.jsonl"), "ab") as f:
        f.write(b'{"run": "2026-10-02T23:00", "buoc": "build_sun_core --check", "kg_quality": '
                b'{"nut": {"FAC01": {"material": Infinity}}, "canh": {"FAC01": {"chua": [NaN, 1]}}}}\n')
    rc = job(3, json.dumps(dict(BASE, nut={"FAC01": {"material": 400}})))
    cb = [x for x in (pick(3, "(tong)").get("canh_bao") or []) if x.startswith("graph:")]
    check("W5 dem 03 moc cu Infinity/NaN bi bo qua -> so voi dem 01: 1000 -> 400 (%s %s)" % (rc, cb),
          rc == 0 and any("1000 -> 400" in x for x in cb))
    with open(os.path.join(logs_dir, "2026-10-03.jsonl"), "ab") as f:
        f.write(('{"run": "2026-10-03T23:00", "buoc": "build_sun_core --check", "kg_quality": '
                 '{"nut": {"FAC01": {"material": %s}}}}\n' % BIG).encode())
    rc = job(4, json.dumps(BASE))
    check("W5 dem 04 moc cu co 10**400 trong jsonl -> job khong chet (%s)" % (str(rc)[:90],), rc == 0)
    rc = job(5, '{"nut": {"FAC01": {"material": %s}}}' % BIG)
    cb = [x for x in (pick(5, "(tong)").get("canh_bao") or []) if x.startswith("graph:")]
    # 10**400 la int huu han: luu (in duoc) hoac coi sai dang co canh bao — ca hai chap nhan, chi cam chet job
    check("W5 dem 05 KG_QUALITY nut 10**400 -> job khong chet, luu hoac co canh_bao graph (%s %s)"
          % (str(rc)[:90], cb), rc == 0 and ("kg_quality" in pick(5, "build_sun_core --check") or len(cb) == 1))
    st, _ = call(lambda: jd.write_report(logs_dir))
    check("W5 write_report sau cac dem tren khong chet (%s)" % st[:90], st == "ok")
finally:
    if saved is None:
        os.environ.pop("B42B_T3_GIA", None)
    else:
        os.environ["B42B_T3_GIA"] = saved
    shutil.rmtree(root, ignore_errors=True)

print("\n%s — %d loi (%d ca)" % ("DAT" if not fails else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
