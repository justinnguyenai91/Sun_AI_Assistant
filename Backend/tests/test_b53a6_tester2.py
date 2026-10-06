# -*- coding: utf-8 -*-
"""B53a6 — kiem thu doc lap vong 2 (tester): ky tu Unicode vo hinh (Cf), U+FFFD, chu toan khoang chen GIUA url,
productionOrder khong pk ma khong co khoang ngay, missing.log rong / chi dong hong, tom_tat.

Khong goi Sun / Groq / MES. Moi file ghi nam trong tempfile.mkdtemp(), xoa dung bien do o cuoi.
Snapshot that chi DOC (neu co), khong ghi. Chay: python tests/test_b53a6_tester2.py (tu thu muc Backend).
"""
import contextlib
import io
import os
import shutil
import sys
import tempfile

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(BACKEND, "tests", "eval"))

import mes_recorder as mr  # noqa: E402
import nap_thieu as nap  # noqa: E402

PO = "/api/rest/v1/productionOrder/search"
IN = "/api/rest/v1/inspection/search"
Q46 = "from=2026-08-01&to=2026-08-31&featureCode=user.create"
KHOA_TG46 = "f2d059f66cac03b7657f"
fails = 0
cases = 0


def check(name, cond):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name)
    else:
        print("DUNG", name)


def chay(fn, *a, **kw):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rv = fn(*a, **kw)
    return rv, buf.getvalue()


tmp = tempfile.mkdtemp(prefix="b53a6t2_")
try:
    snap = os.path.join(tmp, "snap")
    os.makedirs(os.path.join(snap, "DJVN"))
    os.makedirs(os.path.join(snap, "TMS"))

    # --- 1. Ky tu vo hinh khong phai khoang trang / Cc (Cf, U+FFFD, chu toan khoang) chen GIUA url ---
    # Sun goi qua httpx: request line toi proxy luon la ASCII (khong ASCII da ma hoa %XX). Ky tu khong ASCII
    # trong url cua missing.log = log hong / chep tay -> khong duoc gui toi MES that.
    la = {
        "ZWJ U+200D": "\u200d", "ZWNJ U+200C": "\u200c", "WJ U+2060": "\u2060", "SHY U+00AD": "\u00ad",
        "RLO U+202E": "\u202e", "LRM U+200E": "\u200e", "FFFD": "\ufffd", "slash toan khoang U+FF0F": "\uff0f",
    }
    for ten, c in la.items():
        ln = "DJVN GET /api/rest/v1/inspec%stion/search?factoryPks=DJVN1-13&from=2026-08-01" % c
        r = nap.loc([ln], snap)
        check("T1.1 %s giua path -> khong vao 'can'" % ten, r["can"] == [])
        ln = "DJVN GET %s?from=2026-08-01%s&to=2026-08-31" % (PO, c)
        r = nap.loc([ln], snap)
        check("T1.2 %s giua query -> khong vao 'can'" % ten, r["can"] == [])

    # Byte UTF-8 hong trong file log (ghi do): doc_log errors="replace" -> U+FFFD giua path
    lp = os.path.join(tmp, "hong.log")
    with open(lp, "wb") as f:
        f.write(b"DJVN GET /api/rest/v1/inspec\xfftion/search?factoryPks=DJVN1-13\n")
    r = nap.loc(nap.doc_log([lp]), snap)
    check("T1.3 byte UTF-8 hong giua path (doc_log replace) -> khong vao 'can'", r["can"] == [])

    # --- 2. productionOrder khong pk: mien tru chi hop le khi co khoang ngay (khong thi MES tra toan bo) ---
    for ten, q in (("khong query", ""), ("chi '?'", "?"), ("chi featureCode", "?featureCode=user.create"),
                   ("thieu to", "?from=2026-08-01"), ("thieu from", "?to=2026-08-31"),
                   ("from rong", "?from=&to=2026-08-31")):
        r = nap.loc(["DJVN GET " + PO + q], snap)
        check("T2.1 GET productionOrder khong pk, %s -> khong vao 'can'" % ten, r["can"] == [])
    r = nap.loc(["DJVN GET %s?%s" % (PO, Q46)], snap)
    check("T2.2 TG46 van vao 'can' voi khoa %s (DJVN)" % KHOA_TG46,
          [(i["factory"], i["key"]) for i in r["can"]] == [("DJVN", KHOA_TG46)])
    r = nap.loc(["\ufeffDJVN GET %s?%s" % (PO, Q46), "DJVN\u3000GET\u3000%s?%s" % (PO, Q46)], snap)
    check("T2.3 BOM dau dong / U+3000 giua truong: TG46 van 1 dong, dung khoa",
          [i["key"] for i in r["can"]] == [KHOA_TG46])

    # --- 3. Cung dong cho DJVN va TMS: 2 khoa, khu trung trong tung nha may ---
    r = nap.loc(["DJVN GET %s?%s" % (PO, Q46), "TMS GET %s?%s" % (PO, Q46), "DJVN GET %s?%s" % (PO, Q46),
                 "FAC01 GET %s?%s" % (PO, Q46), "DJVN1 GET %s?%s" % (PO, Q46)], snap)
    ks = [(i["factory"], i["key"]) for i in r["can"]]
    check("T3.1 DJVN + TMS cung query -> 2 khoa khac nhau, trung DJVN bi gop",
          len(ks) == 2 and ks[0] == ("DJVN", KHOA_TG46) and ks[1][0] == "TMS" and ks[1][1] != KHOA_TG46)
    check("T3.2 tien to FAC01 / DJVN1 bi bo (sai dang)", r["bo"].get("dong rong / sai dang") == 2)
    r = nap.loc(["DJVN GET %s?factoryPk=FAC01-6&%s" % (PO, Q46), "TMS GET %s?factoryPk=DJVN1-13&%s" % (PO, Q46)],
                snap)
    check("T3.3 pk cheo nha may (FAC01-6 tren DJVN, DJVN1-13 tren TMS) -> bo", r["can"] == [])

    # --- 4. missing.log rong / chi dong hong / khong ton tai: khong no, rc 0, can 0 ---
    rong = os.path.join(tmp, "rong.log")
    open(rong, "w").close()
    rc, out = chay(nap.main, ["--snap-dir", snap, "--log", rong])
    check("T4.1 missing.log rong -> rc 0, 'GET can nap: 0'", rc == 0 and "GET can nap: 0" in out)
    hong = os.path.join(tmp, "chi_hong.log")
    with open(hong, "w", encoding="utf-8") as f:
        f.write("\x00\x00\n   \n\u00a0\nDJVN\nDJVN GET\nDJVN GET /api/a b\nDJVN GET /api/rest/v1/x\x01y?factoryPks=DJVN1-13\n")
    rc, out = chay(nap.main, ["--snap-dir", snap, "--log", hong])
    check("T4.2 missing.log chi dong hong -> rc 0, 'GET can nap: 0'", rc == 0 and "GET can nap: 0" in out)
    rc, out = chay(nap.main, ["--snap-dir", snap, "--log", os.path.join(tmp, "khong_co.log")])
    check("T4.3 missing.log khong ton tai -> canh bao, rc 0", rc == 0 and "canh bao" in out)
    dai = "DJVN GET %s?%s&x=%s" % (PO, Q46, "a" * 200000)
    r = nap.loc([dai], snap)
    t = nap.tom_tat(r["can"][0]) if r["can"] else ""
    check("T4.4 dong 200k ky tu: tom_tat khong in gia tri x (do dai < 200)", len(t) < 200 and "aaaa" not in t)

    # --- 5. tom_tat che token o moi vi tri ---
    for q in ("from=2026-08-01&gsk_abcdef=1", "from=eyJhbGciOiJIUzI1NiJ9", "to=2026-08-31%20eyJabc",
              "%65yJhbGci=1", "Authorization=Bearer%20gsk_abc", "from=2026-08-01+Bearer", "BEARER_x=1",
              "factoryPk=DJVN1-13eyJ", "from=2026-08-01\u0660"):
        t = nap.tom_tat({"factory": "DJVN", "path": PO, "query": q})
        check("T5.1 tom_tat %r khong lo Bearer/eyJ/gsk_" % q,
              not any(b.lower() in t.lower() for b in ("Bearer", "eyJ", "gsk_")))

    # --- 6. Hoi quy snapshot that (chi doc): TG46 da co ban ghi DJVN, khong co o TMS ---
    that = mr.SNAP_DIR
    if os.path.isdir(os.path.join(that, "DJVN")):
        r = nap.loc(["DJVN GET %s?%s" % (PO, Q46)], that)
        check("T6.1 snapshot that: TG46 'da co' (can 0, da_co 1)", r["can"] == [] and r["da_co"] == 1)
        check("T6.2 snapshot that: khoa TG46 khong nam o TMS/",
              not os.path.exists(os.path.join(that, "TMS", KHOA_TG46 + ".json.gz")))
    else:
        print("BO QUA T6 (khong co snapshot that o %s)" % that)
finally:
    shutil.rmtree(tmp)

print("%d ca" % cases)
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
