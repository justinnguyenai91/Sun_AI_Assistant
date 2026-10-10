# -*- coding: utf-8 -*-
"""B04b1 — check_api K22 (kiem nhap IQC TMS 06) va K23 (bao tri PM TMS 07).

K22: API /inspection/search loc theo ngay ke hoach nhap, kho theo ngay kiem -> so theo TUNG lan kiem (pk API = src_id,
     inspect_kind 'plan'); dong pk null (ke hoach chua kiem) bo khoi phep so; kiem khac thang / kho ngoai tap API chi
     ghi chu. K23: pmNo khong duy nhat trong kho -> chon theo pk (src_id); phieu kho ngoai tap API chi ghi chu (H20).

Lop dau vao: khop; pk null; kiem thang truoc / thang sau; kho du (ke hoach thang khac, kiem theo nhan); API thieu
trong kho; lech qty / NG / so phieu / da lam -> SAI (ma 1); snapshot rong -> SAI (khong DAT gia), thieu -> ma 2;
hai nha may: dong DJVN cung src_id va snapshot DJVN khong lan vao TMS.

Python thuan: snapshot gia trong mkdtemp (xoa qua dung bien do), reader_sql gia loc dong theo dieu kien cua SQL.
Khong docker, khong MES, khong Groq. Chay: python tests/test_check_api_b04b1.py (tu thu muc Backend).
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


# ----------------------------------------------------------------------------- tinh
check("23 cau K01..K23", [c.code for c in ca.CAU] == ["K%02d" % i for i in range(1, 24)])
check("K22 = TMS 06, K23 = TMS 07", ca.CAU[21].period == ca.TMS06 == ("FAC01", "2026-06-01", "2026-06-30")
      and ca.CAU[22].period == ca.TMS07)
check("YEU_CAU_CHUP co /inspection/search TMS 06 va /pm-result/search TMS 07 kem approvalStatuses",
      ca.YeuCau("TMS", "/inspection/search", (("from", "2026-06-01"), ("to", "2026-06-30"))) in ca.YEU_CAU_CHUP
      and ca.YeuCau("TMS", "/pm-result/search", (("from", "2026-07-01"), ("to", "2026-07-31"))
                    + tuple(("approvalStatuses", "D01800%d" % i) for i in range(1, 5))) in ca.YEU_CAU_CHUP)

API = [insp(1, 100, 2), insp(2, 50.5, 0), insp(None, 0, 0)]
KHO = [I("FAC01", 1, "2026-06-05", 100, 2), I("FAC01", 2, "2026-06-20", 50.5, 0)]

# ---- K22
out, log = case("K22 khop + 1 dong pk null", "K22", 0, iqc=API, insp_rows=KHO,
                has=("K22 DAT", "2 khoa", "qty kho 150.5 / API 150.5", "API 1 dong pk null",
                     "0 lan kiem API kiem ngoai 2026-06", "kho 0 lan kiem trong 2026-06 ngoai tap API"))
check("K22: SQL kho chon theo pk API + nha may FAC01 + inspect_kind plan",
      any("src_id IN ('1', '2')" in s and "factory = 'FAC01'" in s and "inspect_kind = 'plan'" in s for s in log))
case("K22 pk null mang so (qty 7) -> van bo khoi phep so, in so", "K22", 0,
     iqc=API[:2] + [insp(None, 7, 1)], insp_rows=KHO, has=("K22 DAT", "API 1 dong pk null (ke hoach chua kiem, qty 7, NG 1)"))
case("K22 lan kiem API kiem thang SAU (07-03) va thang TRUOC (05-28) -> DAT, ghi chu ca hai", "K22", 0,
     iqc=API, insp_rows=[I("FAC01", 1, "2026-05-28", 100, 2), I("FAC01", 2, "2026-07-03", 50.5, 0)],
     has=("K22 DAT", "2 lan kiem API kiem ngoai 2026-06 (qty 150.5, NG 2): 1 2026-05-28, 2 2026-07-03"))
case("K22 lan kiem kho khong ngay -> ghi chu 'khong ngay'", "K22", 0,
     iqc=API, insp_rows=[I("FAC01", 1, None, 100, 2), KHO[1]], has=("1 lan kiem API kiem ngoai 2026-06", "1 khong ngay"))
case("K22 kho du: ke hoach thang khac kiem trong thang + kiem theo nhan -> DAT, ghi chu", "K22", 0,
     iqc=API, insp_rows=KHO + [I("FAC01", 9, "2026-06-09", 12, 0), I("FAC01", 1, "2026-06-11", 5, 1, "label"),
                               I("FAC01", 8, "2026-07-02", 3, 0)],
     has=("K22 DAT", "kho 2 lan kiem trong 2026-06 ngoai tap API", "qty 17, NG 1): 1 2026-06-11, 9 2026-06-09"))
case("K22 lech qty -> SAI ma 1", "K22", 1, iqc=API, insp_rows=[I("FAC01", 1, "2026-06-05", 101, 2), KHO[1]],
     has=("K22 SAI", "LECH K22 khoa=1 cot=qty kho=101 API=100"))
case("K22 lech NG -> SAI ma 1", "K22", 1, iqc=API, insp_rows=[KHO[0], I("FAC01", 2, "2026-06-20", 50.5, 3)],
     has=("LECH K22 khoa=2 cot=ng kho=3 API=0",))
case("K22 lan kiem API thieu trong kho -> SAI", "K22", 1, iqc=API, insp_rows=KHO[:1],
     has=("LECH K22 khoa=2 cot=dong kho=0 API=1",))
case("K22 snapshot rong ma kho co lan kiem trong thang -> SAI (khong DAT gia)", "K22", 1, iqc=[], insp_rows=KHO,
     has=("K22 SAI", "kho 2 lan kiem trong 2026-06 ngoai tap API"))
case("K22 snapshot chi co pk null ma kho co lan kiem -> SAI", "K22", 1, iqc=[insp(None, 0, 0)], insp_rows=KHO,
     has=("K22 SAI",))
case("K22 snapshot rong, kho rong -> DAT", "K22", 0, iqc=[], insp_rows=[], has=("K22 DAT",))
case("K22 thieu snapshot /inspection -> KHONG KIEM DUOC ma 2", "K22", 2, pms=[], insp_rows=KHO,
     has=("KHONG KIEM DUOC",))
case("K22 dong API ke hoach ngoai thang (nhom chup rong) bi bo; ke hoach null giu", "K22", 0,
     iqc=API + [insp(5, 9, 9, plan="2026-07-01")], insp_rows=KHO, has=("K22 DAT", "2 khoa"))
case("K22 trung pk khac noi dung -> ma 2", "K22", 2, iqc=API + [insp(1, 99, 2)], insp_rows=KHO,
     has=("snapshot mau thuan",))
case("K22 qty API 'NaN' -> KHONG KIEM DUOC ma 2 (khong DAT gia, khong doc thanh 0)", "K22", 2,
     iqc=[insp(1, "NaN", 2), API[1]], insp_rows=KHO, has=("khong huu han",))
case("K22 NG API chuoi hong -> ma 2", "K22", 2, iqc=[insp(1, 100, "1,5"), API[1]], insp_rows=KHO,
     has=("khong doc duoc",))
# pk la chuoi co dau nhay: phai di qua lr._lit (nhan doi nhay), khong cat ngang SQL
out, log = case("K22 pk chuoi co dau nhay -> SQL escape", "K22", 1, iqc=[insp("7'); DROP TABLE x; --", 1, 0)],
                insp_rows=KHO)
check("K22: pk co dau nhay duoc nhan doi trong SQL",
      any("'7''); DROP TABLE x; --'" in s for s in log) and not any("'7'); DROP" in s for s in log))
# Hai nha may: kho DJVN cung src_id khac so, snapshot DJVN cung pk khac so -> K22 TMS van DAT
case("K22 TMS khong lan DJVN (kho + snapshot)", "K22", 0, iqc=API, djvn_iqc=[insp(1, 999, 99)],
     insp_rows=KHO + [I("DJVN1", 1, "2026-06-05", 777, 7), I("DJVN1", 3, "2026-06-06", 5, 5)],
     has=("K22 DAT", "qty kho 150.5 / API 150.5", "kho 0 lan kiem trong 2026-06 ngoai tap API"))

# ---- K23
PMS = [pm(10, "PR1", True), pm(11, "PR2", None)]
PMK = [M("FAC01", 10, "PR1", "2026-07-03", True), M("FAC01", 11, "PR2", "2026-07-08", False)]
out, log = case("K23 khop + kho du 1 phieu D018001 chua lam (chi ghi chu)", "K23", 0, pms=PMS,
                pm_rows=PMK + [M("FAC01", 12, "PR3", "2026-07-08", False)],
                has=("K23 DAT", "2 khoa", "lam kho 1 / API 1",
                     "kho them 1 phieu ke hoach 2026-07 ngoai tap API (D018001 chua lam 1) — KHONG vao phep so, cho H20"))
check("K23: SQL kho chon theo src_id (khong theo pm_no) + nha may",
      any("src_id IN ('10', '11')" in s and "factory = 'FAC01'" in s for s in log if s.startswith("SELECT pm_no")))
case("K23 pm_no dung lai o thang khac (src khac) -> khong cong vao", "K23", 0, pms=PMS,
     pm_rows=PMK + [M("FAC01", 5, "PR1", "2026-06-03", True)], has=("K23 DAT", "kho them 0 phieu"))
case("K23 phieu API thieu trong kho -> SAI", "K23", 1, pms=PMS, pm_rows=PMK[:1],
     has=("LECH K23 khoa=PR2 cot=phieu kho=0 API=1",))
case("K23 lech da lam -> SAI", "K23", 1, pms=PMS, pm_rows=[PMK[0], M("FAC01", 11, "PR2", "2026-07-08", True)],
     has=("LECH K23 khoa=PR2 cot=lam kho=1 API=0",))
case("K23 pk null -> ghi chu, bo khoi phep so", "K23", 0, pms=PMS + [pm(None, "PR9", True)], pm_rows=PMK,
     has=("API 1 phieu pk null",))
case("K23 snapshot rong ma kho co phieu ke hoach thang -> SAI", "K23", 1, pms=[], pm_rows=PMK,
     has=("K23 SAI", "kho them 2 phieu"))
case("K23 thieu snapshot /pm-result -> ma 2", "K23", 2, iqc=[], pm_rows=PMK, has=("KHONG KIEM DUOC",))
case("K23 DJVN cung src_id khong lan", "K23", 0, pms=PMS,
     pm_rows=PMK + [M("DJVN1", 10, "PR1", "2026-07-03", False), M("DJVN1", 40, "PX", "2026-07-03", False)],
     has=("K23 DAT", "kho them 0 phieu"))

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
