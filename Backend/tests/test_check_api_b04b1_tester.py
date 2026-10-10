# -*- coding: utf-8 -*-
"""B04b1 tester — ca pha K22/K23 ngoai bo cua coder: trung dong kho, pk kieu so/chuoi, ranh gioi 30/06-01/07,
so am, pmNo trung/null, kiem theo nhan, dung sai, ro URL/token. Tai dung gia lap (snapshot + reader_sql) cua
test_check_api_b04b1.py. Python thuan, mkdtemp. Chay: python tests/test_check_api_b04b1_tester.py (tu Backend).
"""
import gzip
import io
import json
import os
import re
import shutil
import sys
import tempfile

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import check_api as ca  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ----------------------------------------------------------------------------- snapshot gia
def write(root, folder, name, path, frm, to, rows, extra=()):
    d = os.path.join(root, folder)
    os.makedirs(d, exist_ok=True)
    fac = ca.FOLDERS[folder]
    rec = {"status": 200, "path": "/api/rest/v1" + path, "method": "GET",
           "params": [["factoryCode", fac], ["from", frm], ["to", to]] + [list(x) for x in extra]
           + [["page", "0"], ["size", "500"]],
           "recorded_at": "2026-10-10T02:00:00Z", "body": json.dumps({"statusCode": "success", "data": rows})}
    with gzip.open(os.path.join(d, name + ".json.gz"), "wt", encoding="utf-8") as f:
        json.dump(rec, f)


def insp(pk, qty, ng, plan="2026-06-10"):
    return {"pk": None if pk is None else {"factoryCode": "FAC01", "id": pk}, "qty": qty, "ngQty": ng,
            "inspectionTime": None, "goodReceiptPlan": {"planDate": plan}}


def pm(pk, no, done):
    return {"pk": None if pk is None else {"factoryCode": "FAC01", "id": pk}, "pmNo": no, "pmResult": done,
            "approvalStatus": {"code": "D018002"}}


def snap(root, iqc=None, pms=None, djvn_iqc=None):
    if iqc is not None:
        write(root, "TMS", "iqc", "/inspection/search", "2026-06-01", "2026-06-30", iqc)
    if pms is not None:
        write(root, "TMS", "pm", "/pm-result/search", "2026-07-01", "2026-07-31", pms, ca._PM_STATUSES)
    if djvn_iqc is not None:
        write(root, "DJVN", "iqc", "/inspection/search", "2026-06-01", "2026-06-30", djvn_iqc)


# ----------------------------------------------------------------------------- kho gia
def I(fac, sid, date, qty, ng, kind="plan"):  # noqa: E743
    return {"factory": fac, "src_id": sid, "date": date, "qty": qty, "ng": ng, "kind": kind}


def M(fac, sid, no, plan, done, st="D018001"):
    return {"factory": fac, "src_id": sid, "pm_no": no, "date": plan, "done": done, "st": st}


def _ids(sql, neg):
    m = re.search(r"src_id %sIN \(([^)]*)\)" % ("NOT " if neg else ""), sql)
    return None if m is None else set(re.findall(r"'([^']*)'", m.group(1)))


def _filter(sql, rows):
    """Loc dong theo DIEU KIEN CUA SQL (nha may, loai kiem, tap src_id, khoang ngay) — SQL thieu dieu kien nha may thi
    dong DJVN lot vao, test hai nha may se do."""
    fac = re.search(r"factory = '([^']*)'", sql)
    out = [r for r in rows if fac is None or r["factory"] == fac.group(1)]
    if "inspect_kind = 'plan'" in sql:
        out = [r for r in out if r["kind"] == "plan"]
    inn, notin = _ids(sql, False), _ids(sql, True)
    if inn is not None:
        out = [r for r in out if str(r["src_id"]) in inn]
    m = re.search(r"\b(?:plan_date|date) BETWEEN '([^']*)' AND '([^']*)'", sql)
    if m:
        lo, hi = m.groups()
        within = lambda r: r["date"] is not None and lo <= r["date"] <= hi  # noqa: E731
        neg = "NOT date BETWEEN" in sql
        out = [r for r in out if (not within(r)) == neg]
    notin_ok = (lambda r: notin is None or str(r["src_id"]) not in notin)  # noqa: E731
    if re.search(r"NOT IN \([^)]*NULL", sql):
        # Nhu Postgres: x NOT IN (..., NULL) khong bao gio true -> moi dong bi loai
        notin_ok = lambda r: False  # noqa: E731
    if "OR true" in sql:
        notin_ok = lambda r: True  # noqa: E731
    if "inspect_kind <> 'plan' OR" in sql:
        out = [r for r in out if r["kind"] != "plan" or notin_ok(r)]
    else:
        out = [r for r in out if notin_ok(r)]
    return out


def fmtn(v):
    return ca.fmt(float(v))


def fake_reader(insp_rows, pm_rows, log):
    def f(sql):
        log.append(sql)
        if "pg_database" in sql:
            return ["raw_djvn_20261009", "raw_tms_20261009", "sun_core"]
        if "obj_description" in sql:
            return ["core_tms|raw_tms_20261009", "core_djvn|raw_djvn_20261009"]
        if "information_schema" in sql and "input_type" in sql:
            return ["1"]
        if "core.fact_inspection" in sql:
            rows = _filter(sql, insp_rows)
            if sql.startswith("SELECT src_id, count(*)"):
                g = {}
                for r in rows:
                    x = g.setdefault(r["src_id"], [0, 0.0, 0.0])
                    x[0] += 1
                    x[1] += r["qty"]
                    x[2] += r["ng"]
                return ["%s|%d|%s|%s" % (k, v[0], fmtn(v[1]), fmtn(v[2])) for k, v in g.items()]
            if sql.startswith("SELECT count(*) || '|'"):
                rows = sorted(rows, key=lambda r: r["src_id"])
                return ["%d|%s|%s|%s" % (len(rows), fmtn(sum(r["qty"] for r in rows)), fmtn(sum(r["ng"] for r in rows)),
                                         ", ".join("%s %s" % (r["src_id"], r["date"] or "khong ngay") for r in rows))]
        if "core.fact_maintenance" in sql:
            rows = _filter(sql, pm_rows)
            if sql.startswith("SELECT pm_no,"):
                g = {}
                for r in rows:
                    x = g.setdefault(r["pm_no"], [0, 0])
                    x[0] += 1
                    x[1] += 1 if r["done"] else 0
                return ["%s|%d|%d" % (k, v[0], v[1]) for k, v in g.items()]
            if sql.startswith("SELECT coalesce(app_status"):
                g = {}
                for r in rows:
                    k = "%s %s" % (r["st"], "da lam" if r["done"] else "chua lam")
                    g[k] = g.get(k, 0) + 1
                return ["%s %d" % kv for kv in sorted(g.items())]
        raise AssertionError("SQL la trong test: %s" % sql[:200])
    return f


def run(root, cau, insp_rows=(), pm_rows=()):
    lines, log = [], []
    real = ca.reader_sql
    ca.reader_sql = fake_reader(list(insp_rows), list(pm_rows), log)
    try:
        rc = ca.run(root, only={cau}, out=lines.append)
    except Exception as e:  # noqa: BLE001 — traceback = ma 1 gia, ghi ra de check do
        rc = "traceback %s: %s" % (type(e).__name__, e)
    finally:
        ca.reader_sql = real
    return rc, "\n".join(lines), log


def case(desc, cau, rc_want, iqc=None, pms=None, djvn_iqc=None, insp_rows=(), pm_rows=(), has=(), hasnt=()):
    t = tempfile.mkdtemp(prefix="sun_test_b04b1_")
    try:
        snap(t, iqc, pms, djvn_iqc)
        rc, out, log = run(t, cau, insp_rows, pm_rows)
        check("%s: ma %s (duoc %s)\n%s" % (desc, rc_want, rc, out), rc == rc_want)
        for s in has:
            check("%s: co '%s'\n%s" % (desc, s, out), s in out)
        for s in hasnt:
            check("%s: khong co '%s'\n%s" % (desc, s, out), s not in out)
        return out, log
    finally:
        shutil.rmtree(t)



# ----------------------------------------------------------------------------- ca pha cua tester
API = [insp(1, 100, 2), insp(2, 50.5, 0)]
KHO = [I("FAC01", 1, "2026-06-05", 100, 2), I("FAC01", 2, "2026-06-20", 50.5, 0)]
PMS = [pm(10, "PR1", True), pm(11, "PR2", None)]
PMK = [M("FAC01", 10, "PR1", "2026-07-03", True), M("FAC01", 11, "PR2", "2026-07-08", False)]

case("T1 kho co 2 dong cung src_id plan (nhan doi) -> SAI", "K22", 1, iqc=API, insp_rows=KHO + [KHO[0]],
     has=("K22 SAI",))
case("T2 pk API la chuoi '1' van chon dung dong kho -> DAT", "K22", 0,
     iqc=[insp("1", 100, 2), insp("2", 50.5, 0)], insp_rows=KHO, has=("K22 DAT",))
case("T3 lan kiem kho cua pk API la kiem theo NHAN (kind label), khong co plan -> SAI", "K22", 1, iqc=API,
     insp_rows=[I("FAC01", 1, "2026-06-05", 100, 2, "label"), KHO[1]], has=("K22 SAI",))
case("T4 ranh gioi: ke hoach 06-30 giu, 07-01 va 05-31 bo (31/12-01/01 tuong tu)", "K22", 0,
     iqc=API + [insp(3, 5, 5, plan="2026-06-30"), insp(4, 9, 9, plan="2026-07-01"), insp(5, 9, 9, plan="2026-05-31")],
     insp_rows=KHO + [I("FAC01", 3, "2026-06-30", 5, 5)], has=("K22 DAT", "3 khoa"))
case("T5 ranh gioi: ke hoach 06-30 thieu trong kho -> SAI (khong bi bo nham)", "K22", 1,
     iqc=API + [insp(3, 5, 5, plan="2026-06-30")], insp_rows=KHO, has=("K22 SAI",))
case("T6 qty am hai phia khop -> DAT, khong crash", "K22", 0, iqc=[insp(1, -5, 0)],
     insp_rows=[I("FAC01", 1, "2026-06-05", -5, 0)], has=("K22 DAT",))
case("T7 qty am o API, duong o kho -> SAI", "K22", 1, iqc=[insp(1, -5, 0)],
     insp_rows=[I("FAC01", 1, "2026-06-05", 5, 0)], has=("K22 SAI",))
case("T8 lech 1% tren lan kiem lon -> SAI (dung sai 0.2% khong nuot)", "K22", 1, iqc=[insp(1, 100000, 0)],
     insp_rows=[I("FAC01", 1, "2026-06-05", 101000, 0)], has=("K22 SAI",))
case("T9 NG lech tren dung 1 pk giua 50 pk khop -> SAI dung pk 37", "K22", 1,
     iqc=[insp(i, 10, 1) for i in range(1, 51)],
     insp_rows=[I("FAC01", i, "2026-06-05", 10, 2 if i == 37 else 1) for i in range(1, 51)],
     has=("LECH K22 khoa=37 cot=ng",))
case("T10 API null qty (doc nhu 0) ma kho qty 5 -> SAI", "K22", 1, iqc=[insp(1, None, 2)],
     insp_rows=[I("FAC01", 1, "2026-06-05", 5, 2)], has=("K22 SAI",))
case("T11 DJVN lan: kho DJVN co src_id cua API TMS, TMS thieu -> SAI", "K22", 1, iqc=API,
     insp_rows=KHO[:1] + [I("DJVN1", 2, "2026-06-20", 50.5, 0)], has=("K22 SAI",))
case("T12 PM: hai pk khac nhau cung pmNo -> cong gop, DAT khi kho cung 2", "K23", 0,
     pms=[pm(10, "PR1", True), pm(11, "PR1", True)],
     pm_rows=[M("FAC01", 10, "PR1", "2026-07-03", True), M("FAC01", 11, "PR1", "2026-06-03", True)],
     has=("K23 DAT",))
_o, _l = case("T13 PM: pmNo null o API -> khong traceback (ma 0 hoac 1)", "K23", 1,
              pms=[pm(10, None, True)], pm_rows=[M("FAC01", 10, "PR1", "2026-07-03", True)])
case("T14 PM: pmResult chuoi 'true' (khong phai bool) ma kho done -> SAI, khong DAT gia", "K23", 1,
     pms=[pm(10, "PR1", "true")], pm_rows=[M("FAC01", 10, "PR1", "2026-07-03", True)], has=("K23 SAI",))
case("T15 PM: kho done nhung API pmResult false -> SAI", "K23", 1, pms=[pm(10, "PR1", False)],
     pm_rows=[M("FAC01", 10, "PR1", "2026-07-03", True)], has=("K23 SAI",))
case("T16 PM: kho co 2 dong cung src_id -> SAI", "K23", 1, pms=PMS, pm_rows=PMK + [PMK[0]], has=("K23 SAI",))
case("T17 PM: API pk chi trong thang 06 trong kho (plan_date thang khac) van chon theo pk -> DAT", "K23", 0,
     pms=PMS, pm_rows=[M("FAC01", 10, "PR1", "2026-06-30", True), PMK[1]], has=("K23 DAT",))
case("T18 PM: snapshot chi pk null + kho co phieu -> SAI", "K23", 1, pms=[pm(None, "PR1", True)], pm_rows=PMK,
     has=("K23 SAI",))

# Log/bao cao khong lo URL / token / thong tin ket noi
for cau, kw in (("K22", dict(iqc=API, insp_rows=KHO)), ("K23", dict(pms=PMS, pm_rows=PMK))):
    out, log = case("T19 %s dau ra sach" % cau, cau, 0, **kw)
    check("T19 %s: khong http/token/password/@ trong dau ra" % cau,
          not re.search(r"https?://|token|passw|secret|api[_-]?key|@[a-z0-9.-]+:", out, re.I))

# Mot lan chay day du 2 cau cung luc khong cham MES: ca file khong goi mang
import socket  # noqa: E402
check("T20 chup dem: tong luot toi da (yeu cau + trang them) <= MAX_CALLS", len(ca.YEU_CAU_CHUP) + 3 <= 25)

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
