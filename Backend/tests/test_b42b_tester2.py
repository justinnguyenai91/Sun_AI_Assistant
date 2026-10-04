# -*- coding: utf-8 -*-
"""B42b vong 2 — kiem thu doc lap (tester), ca co tinh lam hong quanh ban sua KG_QUALITY.

  V1 _kg_quality / _kg_shape_ok: thieu khoa (= rong) vs sai kieu (= hong); NaN / Infinity / so am / chuoi so / bool /
     so lon tran float; JSON khong phai dict; hai dong (dong cuoi thang).
  V2 kg_quality_warn / _kg_quality_lines voi so do lot qua kiem dang (so am, NaN, -Infinity) -> khong duoc nem.
  V3 _prev_kg_quality: jsonl co dong khong phai JSON, byte rac, kg_quality la list / sai dang moi hon ban dung dang.
  V4 nguong round 6: hieu 2,0000004 khong canh bao, 2,00001 canh bao.
  V5 job.run that (python gia): KG_QUALITY sai dang / JSON hong -> canh_bao "graph: ..." trong ban ghi tong, khong
     luu kg_quality, dem khong HONG; -Infinity khong lam chet job.
Thu muc tam bang tempfile.mkdtemp, xoa qua chinh bien do. Khong DB, khong Groq/MES.
Chay: python tests/test_b42b_tester2.py (tu Backend).
"""
import io
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime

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


def safe(fn):
    try:
        fn()
        return "ok"
    except Exception as e:  # noqa: BLE001 — ca nay do chinh viec nem
        return "%s: %s" % (type(e).__name__, e)


def line(raw):
    return jd._kg_quality("2026-10-04 INFO KG_QUALITY: " + raw)


BASE = {"nut": {"FAC01": {"material": 1000}}, "canh": {"FAC01": {"chua": [2000, 100]}},
        "mo_coi": {"FAC01": {"material": [1000, 300]}}, "bom": {"FAC01": [1000, 70]}, "trung_tam": []}

# --------------------------------------------------------------------------- V1 thieu khoa vs sai kieu
check("V1 dict rong {} -> chap nhan (thieu khoa = rong)", line("{}") == {})
check("V1 nut null -> chap nhan nhu thieu", line('{"nut": null, "canh": {"FAC01": {"r": [1, 0]}}}') is not None)
check("V1 chi co nut (thieu canh/mo_coi/bom/trung_tam) -> chap nhan", line('{"nut": {"FAC01": {"m": 3}}}') is not None)
for name, raw in (("nut la list rong", '{"nut": []}'),
                  ("canh la list", '{"canh": [[1, 2]]}'),
                  ("so la chuoi so", '{"nut": {"FAC01": {"m": "5"}}}'),
                  ("so la bool", '{"nut": {"FAC01": {"m": true}}}'),
                  ("nut long dict", '{"nut": {"FAC01": {"m": {"x": 1}}}}'),
                  ("canh cap la chuoi", '{"canh": {"FAC01": {"r": ["1", "0"]}}}'),
                  ("bom nha may null", '{"bom": {"FAC01": null}}'),
                  ("trung_tam co phan tu so", '{"trung_tam": [["FAC01", "m", 1, 2, "x"], 5]}'),
                  ("JSON la list", '[1, 2]'),
                  ("JSON la chuoi", '"abc"'),
                  ("JSON la null", 'null'),
                  ("JSON co rac phia sau", '{"nut": {}} rac')):
    check("V1 sai dang '%s' -> None" % name, line(raw) is None)

# So khong huu han: build_sun_core dem bang SQL nen khong the ra NaN/Infinity; lot vao thi bao cao hien 'nan'/'inf'
# va so sanh voi dem truoc im lang (NaN so sanh luon False) -> phai coi la sai dang.
for name, raw in (("NaN", '{"nut": {"FAC01": {"m": NaN}}}'),
                  ("Infinity", '{"nut": {"FAC01": {"m": Infinity}}}'),
                  ("-Infinity", '{"nut": {"FAC01": {"m": -Infinity}}}'),
                  ("1e400 tran float", '{"nut": {"FAC01": {"m": 1e400}}}'),
                  ("NaN trong cap canh", '{"canh": {"FAC01": {"r": [NaN, 0]}}}')):
    check("V1 so khong huu han '%s' -> None (khong luu so vo nghia)" % name, line(raw) is None)

two = "x KG_QUALITY: %s\ny KG_QUALITY: {\"nut\": 5}" % json.dumps(BASE)
check("V1 hai dong KG_QUALITY, dong cuoi sai dang -> None (khong lui ve dong truoc)", jd._kg_quality(two) is None)
check("V1 dong cuoi dung dang -> lay dong cuoi",
      jd._kg_quality("x KG_QUALITY: {\"nut\": 5}\ny KG_QUALITY: %s" % json.dumps(BASE)) == BASE)

# --------------------------------------------------------------------------- V2 khong nem
NEG = {"nut": {"FAC01": {"m": -5}}, "canh": {"FAC01": {"r": [-10, 3]}}, "mo_coi": {"FAC01": {"m": [-4, 1]}},
       "bom": {"FAC01": [-1, -1]}}
r = [safe(lambda: jd.kg_quality_warn(NEG, BASE)), safe(lambda: jd.kg_quality_warn(BASE, NEG)),
     safe(lambda: jd._kg_quality_lines(NEG, BASE)), safe(lambda: jd._kg_quality_lines(BASE, NEG))]
check("V2 so am -> warn/lines khong nem %s" % r, r == ["ok"] * 4)
w = jd.kg_quality_warn(NEG, BASE)
check("V2 so am dem nay so voi dem truoc -> co canh bao giam nut (khong giau) %s" % w, any("nut giam" in x for x in w))
check("V2 so am van in dung so trong bang (-5)", any("| -5" in x for x in jd._kg_quality_lines(NEG, None)))
NINF = {"nut": {"FAC01": {"m": float("-inf")}}, "canh": {"FAC01": {"r": [10, 1]}}}
r = [safe(lambda: jd.kg_quality_warn(NINF, BASE)), safe(lambda: jd._kg_quality_lines(NINF, BASE))]
check("V2 nut = -Infinity (lot qua neu chap nhan) -> warn/lines khong nem %s" % r, r == ["ok"] * 2)
NAN = {"nut": {"FAC01": {"m": float("nan")}}, "canh": {"FAC01": {"r": [10, 1]}}}
r = [safe(lambda: jd.kg_quality_warn(NAN, BASE)), safe(lambda: jd._kg_quality_lines(NAN, BASE))]
check("V2 nut = NaN -> warn/lines khong nem %s" % r, r == ["ok"] * 2)
ODD = {"nut": {"FAC01": {"m": 1}}, "trung_tam": [["FAC01"], ["FAC01", "m", 1, "bac-chuoi", "a|b", "thua"], []]}
check("V2 trung_tam dong ngan/dai/rong -> lines khong nem %s" % safe(lambda: jd._kg_quality_lines(ODD, None)),
      safe(lambda: jd._kg_quality_lines(ODD, None)) == "ok")
check("V2 mo_coi nha may khong co trong nut/canh -> bo qua, khong nem",
      safe(lambda: jd._kg_quality_lines({"nut": {"FAC01": {"m": 1}}, "mo_coi": {"XXX9": {"m": [1, 1]}}}, None)) == "ok")

# --------------------------------------------------------------------------- V3 _prev_kg_quality
root = tempfile.mkdtemp(prefix="sun_test_b42b_tester2_")
try:
    good = dict(BASE)
    with open(os.path.join(root, "2026-10-01.jsonl"), "wb") as f:
        f.write(json.dumps({"run": "2026-10-01T01:30", "kg_quality": good}).encode() + b"\n")
        f.write(b"day khong phai json\n")
        f.write(b"\xff\xfe\x00rac nhi phan\n")
        f.write(b"[1, 2, 3]\n")
        f.write(b"\n")
    with open(os.path.join(root, "2026-10-02.jsonl"), "wb") as f:
        f.write(json.dumps({"run": "2026-10-02T01:30", "kg_quality": [1, 2]}).encode() + b"\n")
        f.write(json.dumps({"run": "2026-10-02T01:31", "kg_quality": {"nut": {"FAC01": 5}}}).encode() + b"\n")
        f.write(json.dumps({"run": "2026-10-02T01:32", "kg_quality": {"nut": {"FAC01": {"m": "7"}}}}).encode() + b"\n")
        f.write(b'{"run": "2026-10-02T01:33", "kg_quality": {"nut": {"FAC01": {"m": NaN}}}}\n')
        f.write(b'{"run": 20261002, "kg_quality": {"nut": {"FAC01": {"m": 9}}}}\n')
        f.write(b'{"run": "2026-10-02T01:3')  # dong cuoi cat cut (job chet giua luc ghi)
    got = jd._prev_kg_quality(root, "2026-10-03T01:30")
    check("V3 jsonl co dong rac / ban ghi sai dang moi hon -> lay ban dung dang gan nhat %s" % (got,),
          got == good or got == {"nut": {"FAC01": {"m": 9}}})
    check("V3 khong lay ban ghi NaN lam moc", not (isinstance(got, dict) and got.get("nut", {}).get("FAC01", {}).get("m")
                                                   != got.get("nut", {}).get("FAC01", {}).get("m")))
    check("V3 run_id truoc moi ban ghi -> None", jd._prev_kg_quality(root, "2026-09-30T00:00") is None)
    check("V3 thu muc khong ton tai -> None", jd._prev_kg_quality(os.path.join(root, "khong_co"), "z") is None)
finally:
    shutil.rmtree(root, ignore_errors=True)

# --------------------------------------------------------------------------- V4 nguong round 6


def mc(orph, nodes=1000000):
    return {"nut": {"FAC01": {"m": nodes}}, "canh": {"FAC01": {"r": [10, 10]}},
            "mo_coi": {"FAC01": {"m": [nodes, orph]}}}


# 1.000.000 nut: 1 nut = 0,0001 diem. 20.000 -> 40.000 = dung 2 diem; +4 nut = 2,0004 diem
check("V4 tang dung 2 diem -> khong canh bao", not jd.kg_quality_warn(mc(40000), mc(20000)))
check("V4 tang 2,0004 diem -> canh bao", any("mo coi" in x for x in jd.kg_quality_warn(mc(40004), mc(20000))))
check("V4 giam 2 diem (mo coi tot hon) -> khong canh bao", not jd.kg_quality_warn(mc(20000), mc(40000)))

# --------------------------------------------------------------------------- V5 job.run that
FAKE = r'''import json, os, sys
cfg = json.loads(os.environ["B42B_T2_GIA"])
mod = sys.argv[2].rsplit(".", 1)[-1]
if mod == "build_sun_core" and "--check" in sys.argv:
    if cfg.get("raw") is not None:
        print("2026-10-04 INFO KG_QUALITY: " + cfg["raw"])
    print("2026-10-04 INFO KIEM: DAT")
else:
    print("2026-10-04 INFO KET QUA: gia")
'''
root = tempfile.mkdtemp(prefix="sun_test_b42b_tester2_job_")
saved = os.environ.get("B42B_T2_GIA")
try:
    dest = os.path.join(root, "backups")
    logs_dir = os.path.join(root, "job_dem")
    os.makedirs(dest)
    fake = os.path.join(root, "gia.py")
    with open(fake, "w", encoding="utf-8") as f:
        f.write(FAKE)
    py = os.path.join(root, "python_gia")
    with open(py, "w", encoding="utf-8") as f:
        f.write("#!/bin/sh\nexec %s %s \"$@\"\n" % (sys.executable, fake))
    os.chmod(py, 0o755)
    steps = (jd.Buoc("build_core", "build_core", ()), jd.Buoc("build_sun_core --check", "build_sun_core", ("--check",)))

    def job(day, raw):
        os.environ["B42B_T2_GIA"] = json.dumps({"raw": raw})
        try:
            rc = jd.run(logs_dir, dest, False, os.path.join(root, "khong_co_reader"), python=py, steps=steps,
                        out=lambda s: None, now=datetime(2026, 10, day, 1, 30, tzinfo=jd.VN))
        except Exception as e:  # noqa: BLE001
            return "NEM %s: %s" % (type(e).__name__, e)
        return rc

    def recs(day):
        p = os.path.join(logs_dir, "2026-10-%02d.jsonl" % day)
        if not os.path.exists(p):
            return []
        with open(p, encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]

    def tot(day):
        t = [r for r in recs(day) if r.get("buoc") == "(tong)"]
        return t[0] if t else {}

    def chk(day):
        t = [r for r in recs(day) if r.get("buoc") == "build_sun_core --check"]
        return t[0] if t else {}

    rc = job(1, json.dumps(BASE))
    check("V5 dem 01 dung dang -> rc 0, luu kg_quality %s" % (rc,), rc == 0 and "kg_quality" in chk(1))
    for day, name, raw in ((2, "chuoi so", json.dumps({"nut": {"FAC01": {"material": "1000"}}})),
                           (3, "JSON hong", '{"nut": {"FAC01"'),
                           (4, "NaN", '{"nut": {"FAC01": {"material": NaN}}}')):
        rc = job(day, raw)
        cb = [x for x in (tot(day).get("canh_bao") or []) if x.startswith("graph:")]
        check("V5 dem %02d KG_QUALITY %s -> rc 0, khong luu kg_quality, co canh_bao graph %s %s"
              % (day, name, rc, cb), rc == 0 and "kg_quality" not in chk(day) and len(cb) == 1)
    rc = job(5, json.dumps(dict(BASE, nut={"FAC01": {"material": 400}})))
    cb = [x for x in (tot(5).get("canh_bao") or []) if x.startswith("graph:")]
    check("V5 dem 05 so voi dem 01 (bo qua dem sai dang) -> canh bao giam nut 1000 -> 400 %s" % cb,
          rc == 0 and any("1000 -> 400" in x for x in cb))
    rc = job(6, '{"nut": {"FAC01": {"material": -Infinity}}, "canh": {"FAC01": {"chua": [10, 1]}}}')
    check("V5 dem 06 nut -Infinity -> job khong nem %s" % (rc,), not str(rc).startswith("NEM"))
    check("V5 bao-cao.md viet duoc sau cac dem tren %s" % safe(lambda: jd.write_report(logs_dir)),
          safe(lambda: jd.write_report(logs_dir)) == "ok")
finally:
    if saved is None:
        os.environ.pop("B42B_T2_GIA", None)
    else:
        os.environ["B42B_T2_GIA"] = saved
    shutil.rmtree(root, ignore_errors=True)

print("\n%s — %d loi (%d ca)" % ("DAT" if not fails else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
