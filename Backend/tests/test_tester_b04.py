# -*- coding: utf-8 -*-
"""B04 — kiem thu doc lap check_api (tester). Python thuan: thay reader_sql bang ham gia, snapshot gia trong
mkdtemp (xoa qua dung bien do). Khong Docker, khong sun_dw, khong MES, khong Groq.

Cac ca "co tinh lam hong":
  * file snapshot hong theo nhieu kieu (gzip cut, JSON sai cau truc, params la dict, number la chu) -> ma 2 + dong
    `KET QUA: KHONG KIEM DUOC`, KHONG duoc traceback (traceback thoat 1 = trung ma "lech").
  * DW_PG_EXEC hong -> ma 2.
  * --cau go sai -> khong duoc `DAT 0/0` ma 0.
  * hai nhom snapshot chong ky, cung khoa that nhung so khac nhau -> lay nhom chup moi nhat (B04e): sua so o nhom
    moi hon -> SAI dung cau, o nhom cu hon -> DAT; chi khac dteLogU -> DAT; moi nhom thieu `from` -> ma 2 co ly do.
  * trang vuot totalPages, totalPages khong dong nhat, recorded_at thieu, ranh gioi nam 31/12-01/01, ma Han/Anh,
    so am, API 0 / kho 0, API 0 / kho co dong, DB `_loading` khong tinh la raw moi hon.
Chay: python tests/test_tester_b04.py (tu thu muc Backend).
"""
import gzip
import io
import json
import logging
import os
import shutil
import sys
import tempfile

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import check_api as ca  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def write_rec(root, folder, name, path, params, data, recorded="2026-09-18T02:00:00Z", status=200, raw=None,
              **extra):
    d = os.path.join(root, folder)
    os.makedirs(d, exist_ok=True)
    rec = {"status": status, "path": path, "method": "GET", "params": params, "recorded_at": recorded,
           "body": json.dumps({"statusCode": "success", "data": data})}
    rec.update(extra)
    if recorded is None:
        del rec["recorded_at"]
    with gzip.open(os.path.join(d, name + ".json.gz"), "wt", encoding="utf-8") as f:
        f.write(raw if raw is not None else json.dumps(rec))
    return os.path.join(d, name + ".json.gz")


def paged(rows, number=0, total_pages=1):
    return {"content": rows, "number": number, "totalPages": total_pages, "totalElements": len(rows)}


def period(frm, to, page=0, extra=()):
    return [["factoryCode", "x"], ["from", frm], ["to", to], ["page", str(page)], ["size", "500"]] + list(extra)


OK_NAMES = ["raw_djvn_20260920", "raw_tms_20260920", "sun_core"]
OK_COM = {"core_tms": "raw_tms_20260920", "core_djvn": "raw_djvn_20260920"}


def fake_reader(names=OK_NAMES, comments=OK_COM):
    def f(sql):
        if "pg_database" in sql:
            return list(names)
        if "obj_description" in sql:
            return ["%s|%s" % kv for kv in comments.items()]
        if "input_type" in sql and "information_schema" in sql:
            return ["1"]
        return []
    return f


def run_safe(snap, only=None):
    """ca.run nhung bat moi exception: exception = traceback o dong lenh = thoat 1 (trung ma 'lech')."""
    lines = []
    try:
        rc = ca.run(snap, only, out=lines.append)
    except Exception as e:  # noqa: BLE001
        return "EXC %s: %s" % (type(e).__name__, e), lines
    return rc, lines


real_reader = ca.reader_sql
PO = "/api/rest/v1/productionOrder/search"
LOSS = "/api/rest/v1/loss-time/machine/search-v2"


def po_row(i, d="2026-08-02", plan=10, line="L"):
    return {"pk": {"id": i}, "planDate": d, "planQty": plan, "actualQty": 5, "line": {"code": line}}


# ============================================================================ file hong -> ma 2, khong traceback
def good_base(t):
    write_rec(t, "TMS", "a", PO, period("2026-08-01", "2026-08-31"), [po_row(1)])


def cut(keep):
    def f(p):
        with open(p, "rb") as fh:
            b = fh.read()
        with open(p, "wb") as fh:
            fh.write(b[:keep(len(b))])
    return f


HONG = {
    "gzip cut 20 byte": cut(lambda n: 20),
    "gzip cut nua (EOFError)": cut(lambda n: n // 2),
    "file rong 0 byte": cut(lambda n: 0),
}
try:
    ca.reader_sql = fake_reader()
    for name, spoil in HONG.items():
        t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
        try:
            good_base(t)
            p = write_rec(t, "TMS", "z", PO, period("2026-08-01", "2026-08-31"),
                          [po_row(i, line="L%d" % (i * 7919 % 1000)) for i in range(2, 400)])
            spoil(p)
            rc, lines = run_safe(t)
            check("%s -> ma 2 + KET QUA KHONG KIEM DUOC (rc=%s, %s)" % (name, rc, lines[-1:]),
                  rc == 2 and lines and lines[-1].startswith("KET QUA: KHONG KIEM DUOC"))
        finally:
            shutil.rmtree(t, ignore_errors=True)

    STRUCT = {
        "JSON la mang": "[1, 2]",
        "JSON la so": "42",
        "params la dict": json.dumps({"status": 200, "path": PO, "params": {"from": "2026-08-01", "to": "2026-08-31"},
                                      "recorded_at": "2026-09-18T02:00:00Z",
                                      "body": json.dumps({"data": [po_row(3)]})}),
        "data.number la chu": json.dumps({"status": 200, "path": LOSS, "params": period("2026-08-01", "2026-08-31"),
                                          "recorded_at": "2026-09-18T02:00:00Z",
                                          "body": json.dumps({"data": {"content": [], "number": "abc",
                                                                       "totalPages": 1}})}),
        "totalPages la chu": json.dumps({"status": 200, "path": LOSS, "params": period("2026-08-01", "2026-08-31"),
                                         "recorded_at": "2026-09-18T02:00:00Z",
                                         "body": json.dumps({"data": {"content": [], "number": 0,
                                                                      "totalPages": "x"}})}),
        "body la chuoi khong phai JSON": json.dumps({"status": 200, "path": PO, "params": [],
                                                     "recorded_at": "2026-09-18", "body": "<html>502</html>"}),
    }
    for name, raw in STRUCT.items():
        t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
        try:
            good_base(t)
            write_rec(t, "TMS", "z", PO, [], [], raw=raw)
            rc, lines = run_safe(t)
            check("%s -> ma 2 + KET QUA KHONG KIEM DUOC, khong traceback (rc=%s, %s)" % (name, rc, lines[-1:]),
                  rc == 2 and lines and lines[-1].startswith("KET QUA: KHONG KIEM DUOC"))
        finally:
            shutil.rmtree(t, ignore_errors=True)
finally:
    ca.reader_sql = real_reader

# ============================================================================ DW_PG_EXEC hong -> ma 2
old = os.environ.get("DW_PG_EXEC")
t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
try:
    good_base(t)
    os.environ["DW_PG_EXEC"] = 'docker exec -i "sun_dw'
    rc, lines = run_safe(t)
    check("DW_PG_EXEC thieu nhay dong -> ma 2, khong traceback (rc=%s)" % (rc,), rc == 2)
    os.environ["DW_PG_EXEC"] = "/khong/co/lenh/nay"
    rc, lines = run_safe(t)
    check("DW_PG_EXEC tro lenh khong co -> ma 2 (rc=%s)" % (rc,), rc == 2)
finally:
    if old is None:
        os.environ.pop("DW_PG_EXEC", None)
    else:
        os.environ["DW_PG_EXEC"] = old
    shutil.rmtree(t, ignore_errors=True)

# ============================================================================ --cau go sai
try:
    ca.reader_sql = fake_reader()
    t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
    try:
        good_base(t)
        for bad in ({"K99"}, {"k01"}, {""}):
            rc, lines = run_safe(t, only=bad)
            check("--cau %s -> khong duoc DAT 0/0 ma 0 (rc=%s, %s)" % (sorted(bad), rc, lines[-1:]),
                  not (rc == 0 and lines and "DAT 0/0" in lines[-1]))
    finally:
        shutil.rmtree(t, ignore_errors=True)
finally:
    ca.reader_sql = real_reader

# ============================================================================ nhieu nhom chong ky: lay nhom moi nhat
# B04e: moi cau / ky chi dung MOT nhom (du trang, phu kin ky, recorded_at moi nhat) -> khong con mau thuan gia giua
# nhom khi job dem chup chong ky ma MES doi truong phu.
def loss(i, secs, **extra):
    r = {"pk": {"id": i}, "lossDate": "2026-08-05", "lossTime": secs, "equipmentID": {"code": "M1"}}
    r.update(extra)
    return r


def two_groups(t, old_secs, new_secs, old_extra=None, new_extra=None, swap_names=False):
    """Nhom 07..08 chup SOM (01:00), nhom 08 chup MUON (05:00), cung pk 7. swap_names: ten file nhom moi dung truoc
    -> ket qua khong duoc phu thuoc thu tu file."""
    names = ("b_0708", "a_08") if swap_names else ("a_0708", "b_08")
    write_rec(t, "TMS", names[0], LOSS, period("2026-07-01", "2026-08-31"),
              paged([loss(7, old_secs, **(old_extra or {}))]), recorded="2026-09-18T01:00:00Z")
    write_rec(t, "TMS", names[1], LOSS, period("2026-08-01", "2026-08-31"),
              paged([loss(7, new_secs, **(new_extra or {}))]), recorded="2026-09-18T05:00:00Z")
    return names


def k11_reader(sql):
    """Kho: may M1 dung 20 phut (= 1200 giay API)."""
    if "fact_loss_time" in sql and "GROUP BY" in sql:
        return ["M1|1|20"]
    if "fact_loss_time" in sql:
        return ["0"]
    return fake_reader()(sql)


for swap in (False, True):
    t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
    try:
        two_groups(t, 600, 1200, swap_names=swap)
        try:
            rows = ca.api_loss(ca.Snapshots(t), "FAC01", "/loss-time/machine/search-v2", "2026-08-01", "2026-08-31")
            secs = [r["lossTime"] for r in rows]
            check("hai nhom cung pk.id, so khac -> lay nhom chup moi nhat (swap=%s, lay %s)" % (swap, secs),
                  secs == [1200])
        except ca.CantCheck as e:
            check("hai nhom so khac -> phai lay nhom moi nhat, khong CantCheck (swap=%s): %s" % (swap, e), False)
    finally:
        shutil.rmtree(t, ignore_errors=True)

try:
    ca.reader_sql = k11_reader
    for name, old_s, new_s, want_rc in (("sua so o nhom CU hon -> DAT", 999, 1200, 0),
                                        ("sua so o nhom MOI hon -> SAI dung K11", 1200, 999, 1)):
        t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
        try:
            names = two_groups(t, old_s, new_s)
            rc, lines = run_safe(t, only={"K11"})
            sai = [ln[:3] for ln in lines if ln[:1] == "K" and ln[1:3].isdigit() and " SAI " in ln]
            check("%s (rc=%s, %s)" % (name, rc, lines[-3:]), rc == want_rc and sai == (["K11"] if want_rc else []))
            check("%s: in nhom da chon (file + recorded_at) %s" % (name, [ln for ln in lines if "nhom:" in ln]),
                  any("nhom:" in ln and "TMS/%s.json.gz" % names[1] in ln and "2026-09-18T05:00:00Z" in ln
                      for ln in lines))
        finally:
            shutil.rmtree(t, ignore_errors=True)

    t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
    try:
        two_groups(t, 1200, 1200, old_extra={"dteLogU": "2026-09-01 08:00", "version": 1},
                   new_extra={"dteLogU": "2026-09-18 04:59", "version": 2})
        rc, lines = run_safe(t, only={"K11"})
        check("hai nhom chi khac dteLogU / version -> DAT (rc=%s, %s)" % (rc, lines[-1:]),
              rc == 0 and lines[-1].startswith("KET QUA: DAT 1/1"))
    finally:
        shutil.rmtree(t, ignore_errors=True)

    t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
    try:
        # moi nhom cua K11 thieu `from` -> ma 2, ghi chu ly do tung nhom
        write_rec(t, "TMS", "nofrom1", LOSS, [["factoryCode", "x"], ["to", "2026-08-31"]], paged([loss(7, 1200)]))
        write_rec(t, "TMS", "nofrom2", LOSS, [["factoryCode", "y"]], paged([loss(7, 1200)]))
        rc, lines = run_safe(t, only={"K11"})
        check("moi nhom thieu from -> ma 2 + ghi chu 'thieu tham so from' ca hai file (rc=%s, %s)" % (rc, lines[-1:]),
              rc == 2 and lines[-1].startswith("KET QUA: KHONG KIEM DUOC") and lines[-1].count("thieu tham so from") == 2
              and "TMS/nofrom1.json.gz" in lines[-1] and "TMS/nofrom2.json.gz" in lines[-1])
    finally:
        shutil.rmtree(t, ignore_errors=True)
finally:
    ca.reader_sql = real_reader

# ============================================================================ cung tham so, chup hai dem (B05)
# Nhom = (duong dan, tham so, LAN CHUP). Recorder dat ten file = bam(tham so gom page) nen dem sau GHI DE trang cung so,
# trang dem truoc con sot lai -> khong bao gio duoc tron trang hai dem.
N1, N2 = "2026-09-18T02:00:00Z", "2026-09-19T02:00:00Z"
P8 = lambda page: period("2026-08-01", "2026-08-31", page)  # noqa: E731


def ids_of(t):
    s = ca.Snapshots(t)
    rows = ca.api_po(s, "FAC01", "2026-08-01", "2026-08-31")
    return sorted((r["pk"]["id"], r["planQty"]) for r in rows), s.used


for overwrite in (False, True):
    t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
    try:
        write_rec(t, "TMS", "n1_p0", PO, P8(0), paged([po_row(1)], 0, 2), recorded=N1)
        write_rec(t, "TMS", "n1_p1", PO, P8(1), paged([po_row(2)], 1, 2), recorded=N1)
        # dem sau: totalPages 1; overwrite = ghi de file trang 0 nhu recorder, trang 1 dem truoc con lai
        write_rec(t, "TMS", "n1_p0" if overwrite else "n2_p0", PO, P8(0), paged([po_row(1), po_row(3)], 0, 1),
                  recorded=N2)
        try:
            got, used = ids_of(t)
            check("cung tham so 2 dem, dem sau totalPages khac -> lay dem sau (ghi de=%s, %s)" % (overwrite, got),
                  got == [(1, 10), (3, 10)] and len(used) == 1 and N2 in used[0] and "n1_p1" not in used[0])
        except ca.CantCheck as e:
            check("dem sau totalPages khac -> khong duoc CantCheck (ghi de=%s): %s" % (overwrite, e), False)
    finally:
        shutil.rmtree(t, ignore_errors=True)

t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
try:
    # dem truoc du (1 trang); dem sau thieu trang 1/2 -> dung ca lan chup dem truoc, ghi ro da bo qua dem sau
    write_rec(t, "TMS", "n1_p0", PO, P8(0), paged([po_row(1)], 0, 1), recorded=N1)
    write_rec(t, "TMS", "n2_p0", PO, P8(0), paged([po_row(1, plan=77)], 0, 2), recorded=N2)
    try:
        got, used = ids_of(t)
        check("dem sau thieu trang -> dung dem truoc du trang, ghi chu bo qua (%s, %s)" % (got, used),
              got == [(1, 10)] and len(used) == 1 and N1 in used[0] and "thieu trang" in used[0]
              and "n2_p0" in used[0])
    except ca.CantCheck as e:
        check("dem sau thieu trang -> phai dung dem truoc: %s" % e, False)
finally:
    shutil.rmtree(t, ignore_errors=True)

t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
try:
    # dem sau chi chup trang 1 (so khac) -> KHONG duoc ghep trang 0 dem truoc + trang 1 dem sau
    write_rec(t, "TMS", "n1_p0", PO, P8(0), paged([po_row(1)], 0, 2), recorded=N1)
    write_rec(t, "TMS", "n1_p1", PO, P8(1), paged([po_row(2)], 1, 2), recorded=N1)
    write_rec(t, "TMS", "n2_p1", PO, P8(1), paged([po_row(2, plan=99)], 1, 2), recorded=N2)
    try:
        got, used = ids_of(t)
        check("khong tron trang hai dem: ca hai trang cua dem truoc (%s)" % got, got == [(1, 10), (2, 10)])
    except ca.CantCheck as e:
        check("khong tron trang hai dem -> phai dung dem truoc: %s" % e, False)
    # trang cua cung lan chup cach nhau vai phut van la MOT lan chup
    t2 = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
    try:
        write_rec(t2, "TMS", "a", PO, P8(0), paged([po_row(1)], 0, 2), recorded="2026-09-18T02:00:00Z")
        write_rec(t2, "TMS", "b", PO, P8(1), paged([po_row(2)], 1, 2), recorded="2026-09-18T02:14:00.123456Z")
        got, _ = ids_of(t2)
        check("hai trang cach 14 phut -> cung lan chup, du trang (%s)" % got, got == [(1, 10), (2, 10)])
    finally:
        shutil.rmtree(t2, ignore_errors=True)
    # dem sau phan trang sai (trang vuot totalPages) -> ma 2, khong lang le lui ve dem truoc
    write_rec(t, "TMS", "n3_p0", PO, P8(0), paged([po_row(1)], 0, 1), recorded="2026-09-20T02:00:00Z")
    write_rec(t, "TMS", "n3_p5", PO, P8(5), paged([po_row(5)], 5, 1), recorded="2026-09-20T02:00:01Z")
    try:
        ids_of(t)
        check("lan chup moi nhat phan trang sai -> CantCheck", False)
    except ca.CantCheck as e:
        check("lan chup moi nhat phan trang sai -> CantCheck neu ro (%s)" % e, "phan trang sai" in str(e))
finally:
    shutil.rmtree(t, ignore_errors=True)

# ---- tester B04e: job chay lai trong <= 60 phut roi chet do (ghi de trang 0, trang 1 con cua lan truoc)
D0 = lambda rows, page, total: paged(rows, page, total)  # noqa: E731
for keep_old in (False, True):
    t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
    try:
        if keep_old:  # dem 18/09 du trang, ten file rieng
            write_rec(t, "TMS", "n1_p0", PO, P8(0), D0([po_row(1)], 0, 2), recorded=N1)
            write_rec(t, "TMS", "n1_p1", PO, P8(1), D0([po_row(2)], 1, 2), recorded="2026-09-18T02:00:03Z")
        write_rec(t, "TMS", "p0", PO, P8(0), D0([po_row(1)], 0, 2), recorded=N2)
        write_rec(t, "TMS", "p1", PO, P8(1), D0([po_row(2)], 1, 2), recorded="2026-09-19T02:00:03Z")
        # chay lai 02:30: MES chen dong 9 len dau -> trang 0 moi day dong 2 sang trang 1, roi chet (ghi de p0)
        write_rec(t, "TMS", "p0", PO, P8(0), D0([po_row(9), po_row(1)], 0, 2), recorded="2026-09-19T02:30:00Z")
        try:
            got, used = ids_of(t)
            check("chay lai 30' chet do: khong tron trang 0 moi + trang 1 cu (keep_old=%s, lay %s %s)"
                  % (keep_old, got, used), keep_old and got == [(1, 10), (2, 10)] and N1 in used[0]
                  and "khong tin duoc" in used[0])
        except ca.CantCheck as e:
            check("chay lai 30' chet do, khong con dem cu -> ma 2 neu ly do (keep_old=%s): %s" % (keep_old, e),
                  not keep_old and "khong tin duoc" in str(e))
    finally:
        shutil.rmtree(t, ignore_errors=True)

# ---- thu muc con theo dem: <root>/<nha may>/<YYYY-MM-DD>/ = mot lan chup (du chup cach nhau < 60 phut)
t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
try:
    write_rec(t, "TMS/2026-09-18", "k0", PO, P8(0), D0([po_row(1)], 0, 2), recorded="2026-09-18T02:00:00Z")
    write_rec(t, "TMS/2026-09-18", "k1", PO, P8(1), D0([po_row(2)], 1, 2), recorded="2026-09-18T02:00:05Z")
    write_rec(t, "TMS/2026-09-19", "k0", PO, P8(0), D0([po_row(1), po_row(3)], 0, 1), recorded="2026-09-18T02:10:00Z")
    try:
        got, used = ids_of(t)
        check("thu muc theo dem: moi thu muc mot lan chup, lay dem 19 (%s %s)" % (got, used),
              got == [(1, 10), (3, 10)] and "TMS/2026-09-19/k0.json.gz" in used[0])
    except ca.CantCheck as e:
        check("thu muc theo dem -> phai doc duoc: %s" % e, False)
    # dem 19 chup do (thieu trang) -> dung dem 18 nguyen ven
    write_rec(t, "TMS/2026-09-19", "k0", PO, P8(0), D0([po_row(1, plan=55)], 0, 2), recorded="2026-09-18T02:10:00Z")
    try:
        got, used = ids_of(t)
        check("thu muc dem 19 thieu trang -> dem 18 nguyen ven (%s %s)" % (got, used),
              got == [(1, 10), (2, 10)] and "TMS/2026-09-18/k0.json.gz" in used[0] and "thieu trang" in used[0])
    except ca.CantCheck as e:
        check("thu muc dem 19 thieu trang -> phai dung dem 18: %s" % e, False)
finally:
    shutil.rmtree(t, ignore_errors=True)

# ---- run_id trong ban ghi: cung run_id = mot lan chup (bo phang, ten file rieng, cach nhau < 60 phut)
t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
try:
    write_rec(t, "TMS", "r1_p0", PO, P8(0), D0([po_row(1)], 0, 2), recorded=N1, run_id="r1")
    write_rec(t, "TMS", "r1_p1", PO, P8(1), D0([po_row(2)], 1, 2), recorded="2026-09-18T02:00:04Z", run_id="r1")
    write_rec(t, "TMS", "r2_p0", PO, P8(0), D0([po_row(1), po_row(3)], 0, 1), recorded="2026-09-18T02:20:00Z",
              run_id="r2")
    try:
        got, used = ids_of(t)
        check("run_id: r2 la lan chup rieng, du trang, moi nhat (%s %s)" % (got, used),
              got == [(1, 10), (3, 10)] and "r2_p0" in used[0])
    except ca.CantCheck as e:
        check("run_id -> phai tach lan chup: %s" % e, False)
finally:
    shutil.rmtree(t, ignore_errors=True)

# ---- POST cung duong dan / tham so, KHAC body (ten file co bam body) -> hai nhom, khong ghep trang
t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
try:
    q = [["from", "2026-08-01"], ["to", "2026-08-31"]]
    write_rec(t, "TMS", "postA", PO, q, D0([po_row(1)], 0, 2), method="POST")
    write_rec(t, "TMS", "postB", PO, q, D0([po_row(2)], 1, 2), method="POST")
    try:
        got, used = ids_of(t)
        check("POST khac body bi ghep thanh mot nhom du trang (%s)" % got, False)
    except ca.CantCheck as e:
        check("POST khac body -> hai nhom rieng, thieu trang -> ma 2 (%s)" % e, "thieu trang" in str(e))
finally:
    shutil.rmtree(t, ignore_errors=True)

# ============================================================================ phan trang bat thuong
t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
try:
    write_rec(t, "TMS", "p0", PO, period("2026-08-01", "2026-08-31", 0), paged([po_row(1)], 0, 1))
    write_rec(t, "TMS", "p5", PO, period("2026-08-01", "2026-08-31", 5), paged([po_row(99, plan=1e6)], 5, 1))
    s = ca.Snapshots(t)
    try:
        ids = [r["pk"]["id"] for r in ca.api_po(s, "FAC01", "2026-08-01", "2026-08-31")]
        check("trang 5 vuot totalPages=1 -> khong duoc cong vao (lay %s)" % ids, ids == [1])
    except ca.CantCheck:
        check("trang vuot totalPages -> CantCheck (chap nhan)", True)
finally:
    shutil.rmtree(t, ignore_errors=True)

t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
try:
    write_rec(t, "TMS", "p0", PO, period("2026-08-01", "2026-08-31", 0), paged([po_row(1)], 0, 2))
    write_rec(t, "TMS", "p1", PO, period("2026-08-01", "2026-08-31", 1), paged([po_row(2)], 1, 3))
    try:
        ca.api_po(ca.Snapshots(t), "FAC01", "2026-08-01", "2026-08-31")
        check("totalPages 2 vs 3 giua cac trang -> CantCheck", False)
    except ca.CantCheck:
        check("totalPages khong dong nhat -> CantCheck", True)
finally:
    shutil.rmtree(t, ignore_errors=True)

# ============================================================================ recorded_at, ranh gioi nam
t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
try:
    write_rec(t, "TMS", "norec", PO, period("2026-08-01", "2026-08-31"), [po_row(1)], recorded=None)
    try:
        ca.api_po(ca.Snapshots(t), "FAC01", "2026-08-01", "2026-08-31")
        check("thieu recorded_at -> CantCheck (khong biet chup sau ky)", False)
    except ca.CantCheck:
        check("thieu recorded_at -> CantCheck", True)
finally:
    shutil.rmtree(t, ignore_errors=True)

t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
try:
    write_rec(t, "TMS", "dec", PO, period("2026-12-01", "2026-12-31"), [po_row(1, "2026-12-31"), po_row(2, "2027-01-01")],
              recorded="2027-01-01T01:00:00Z")
    got = [r["pk"]["id"] for r in ca.api_po(ca.Snapshots(t), "FAC01", "2026-12-01", "2026-12-31")]
    check("ky 12/2026 chup 01/01/2027 -> dung, loc bo dong 01/01 (%s)" % got, got == [1])
    write_rec(t, "TMS", "dec", PO, period("2026-12-01", "2026-12-31"), [po_row(1, "2026-12-31")],
              recorded="2026-12-31T23:00:00Z")
    try:
        ca.api_po(ca.Snapshots(t), "FAC01", "2026-12-01", "2026-12-31")
        check("chup 31/12 cho ky den 31/12 -> CantCheck", False)
    except ca.CantCheck:
        check("chup trong ngay cuoi ky -> CantCheck", True)
    write_rec(t, "TMS", "st", "/api/rest/v1/stock-closing-report/search", [["month", "2026-12"]],
              [{"material": {"code": "M"}, "closingQty": 5}], recorded="2027-01-02T00:00:00Z")
    check("ton thang 2026-12 chup 2027-01 -> dung",
          len(ca.Snapshots(t).month("FAC01", "/stock-closing-report/search", "2026-12")) == 1)
finally:
    shutil.rmtree(t, ignore_errors=True)

# ============================================================================ ma Han / Anh, so am, 0/0
t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
try:
    write_rec(t, "TMS", "ko", PO, period("2026-08-01", "2026-08-31"),
              [po_row(1, line="라인1"), po_row(2, line="Line A"), po_row(3, line="라인1", plan=-4)])
    g = ca.group(ca.api_po(ca.Snapshots(t), "FAC01", "2026-08-01", "2026-08-31"), lambda r: r["line"]["code"],
                 ca.PO_COLS)
    check("ma line tieng Han / Anh giu nguyen, so am cong dung (%s)" % dict(g),
          g["라인1"]["plan"] == 6 and g["라인1"]["lenh"] == 2 and g["Line A"]["plan"] == 10)
finally:
    shutil.rmtree(t, ignore_errors=True)

check("API -5 / kho 5 -> SAI", ca.compare({"k": {"x": -5.0}}, {"k": {"x": 5.0}}) != [])
check("API -5 / kho -5,01 -> DAT (dung sai 0,01)", ca.compare({"k": {"x": -5.0}}, {"k": {"x": -5.01}}) == [])
check("API 0 dong / kho 0 dong -> DAT", ca.compare(ca._add_total(ca.OrderedDict(), ["dong"]),
                                                   ca._add_total(ca.OrderedDict(), ["dong"])) == [])
check("API 0 dong / kho 3 dong -> SAI",
      ca.compare(ca._add_total(ca.OrderedDict(), ["dong"]),
                 ca._add_total(ca.OrderedDict([("L1", {"dong": 3.0})]), ["dong"])) != [])
# dung sai bien voi so lon that (K02 plan 12.413.110): x = API*(1+0,2%) phai DAT, them 1 don vi phai SAI
for api in (12413110.0, 331901.44, 1024806.564, 0.5):
    # dung bien tuyet doi lech 1 ulp do dau phay dong (ghi nhan, khong tinh loi) -> thu sat bien 1e-12 tuong doi
    edge = api + ca.tol(api) * (1 - 1e-12)
    check("dung sai sat bien %s -> DAT" % api, ca.compare({"k": {"x": api}}, {"k": {"x": edge}}) == [])
    check("dung sai bien %s + 1e-3 -> SAI" % api,
          ca.compare({"k": {"x": api}}, {"k": {"x": edge + max(1e-3, api * 1e-9)}}) != [])

# ============================================================================ sun_core cu: _loading khong tinh
try:
    ca.reader_sql = fake_reader(OK_NAMES + ["raw_tms_20260925_loading", "raw_tms_20261399"])
    src = ca.source_of_core()
    check("raw_tms_..._loading / ngay khong co that khong lam sun_core 'cu' (%s)" % src, src == OK_COM)
    ca.reader_sql = fake_reader(OK_NAMES + ["raw_djvn_20260921"])
    try:
        ca.source_of_core()
        check("raw DJVN moi hon -> CantCheck", False)
    except ca.CantCheck as e:
        check("raw DJVN moi hon -> CantCheck neu ro core_djvn (%s)" % e, "core_djvn" in str(e))
finally:
    ca.reader_sql = real_reader

# ============================================================================ thu muc la, data None
t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
try:
    write_rec(t, "XYZ", "a", PO, period("2026-08-01", "2026-08-31"), [po_row(1)])
    try:
        ca.Snapshots(t)
        check("chi co thu muc nha may la -> CantCheck (khong file nao)", False)
    except ca.CantCheck:
        check("thu muc nha may la bi bo qua -> CantCheck", True)
    write_rec(t, "TMS", "n", PO, period("2026-08-01", "2026-08-31"), None)
    try:
        ca.api_po(ca.Snapshots(t), "FAC01", "2026-08-01", "2026-08-31")
        check("data null -> CantCheck", False)
    except ca.CantCheck:
        check("data null khong tinh la snapshot -> CantCheck", True)
finally:
    shutil.rmtree(t, ignore_errors=True)

# ============================================================================ B04f: bo cuc job dem (chup_api)
# Thu muc '.<ngay>.*.tmp' = lan chup dang ghi / chet do: nhom trong do phan trang sai ma duoc doc thi ma 2 vinh vien
t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
try:
    write_rec(os.path.join(t, "TMS"), "2026-09-19", "a", PO, period("2026-08-01", "2026-08-31"),
              paged([po_row(1)]), recorded="2026-09-19T01:00:00Z")
    tmp_dir = os.path.join("TMS", ".2026-09-26.abc.tmp")
    write_rec(t, tmp_dir, "p0", PO, period("2026-08-01", "2026-08-31"), paged([po_row(1)], 0, 1),
              recorded="2026-09-26T01:00:00Z")
    write_rec(t, tmp_dir, "p5", PO, period("2026-08-01", "2026-08-31", page=5), paged([po_row(9)], 5, 1),
              recorded="2026-09-26T01:00:01Z")
    write_rec(t, "TMS", ".an", PO, period("2026-08-01", "2026-08-31"), paged([po_row(7)], 0, 1),
              recorded="2026-09-26T01:00:00Z")
    try:
        s = ca.Snapshots(t)
        rows = ca.api_po(s, "FAC01", "2026-08-01", "2026-08-31")
        check("B04f thu muc/file '.' bi bo qua: 1 file, dung lan chup 19/09 (%d file, %s)" % (s.files, s.used),
              s.files == 1 and [r["pk"]["id"] for r in rows] == [1] and "2026-09-19" in s.used[0])
    except ca.CantCheck as e:
        check("B04f thu muc '.' khong duoc gay ma 2: %s" % e, False)
    # '.' trong thu muc lan chup cung bo qua
    write_rec(os.path.join(t, "TMS", "2026-09-19"), ".con", "x", PO, period("2026-08-01", "2026-08-31"),
              paged([po_row(8)], 3, 1))
    try:
        check("B04f thu muc '.' long trong lan chup bi bo qua", ca.Snapshots(t).files == 1)
    except ca.CantCheck as e:
        check("B04f thu muc '.' long trong lan chup khong gay ma 2: %s" % e, False)
    # Long hai cap (khong '.') -> ma 2, neu ro duong dan
    write_rec(os.path.join(t, "TMS", "2026-09-19"), "con", "x", PO, period("2026-08-01", "2026-08-31"),
              paged([po_row(8)]))
    try:
        ca.Snapshots(t)
        check("B04f long hai cap -> CantCheck", False)
    except ca.CantCheck as e:
        check("B04f long hai cap -> CantCheck neu ro thu muc (%s)" % e, "long hai cap" in str(e) and "con" in str(e))
    ca.reader_sql = fake_reader()
    rc, lines = run_safe(t, ["K01"])
    check("B04f long hai cap -> run ma 2 + KET QUA KHONG KIEM DUOC (%s, %s)" % (rc, lines[-1:]),
          rc == 2 and lines[-1].startswith("KET QUA: KHONG KIEM DUOC") and "long hai cap" in lines[-1])
finally:
    ca.reader_sql = real_reader
    shutil.rmtree(t, ignore_errors=True)


# Canh bao nhom chup cu hon raw (OK_COM: raw 20/09) qua N ngay — chi canh bao, ma giu nguyen
def _stale_case(recorded, **kw):
    t = tempfile.mkdtemp(prefix="sun_test_tester_b04_")
    try:
        write_rec(os.path.join(t, "TMS"), recorded[:10], "a", PO, period("2026-08-01", "2026-08-31"),
                  paged([po_row(1)]), recorded=recorded)
        ca.reader_sql = fake_reader()
        lines = []
        try:
            rc = ca.run(t, ["K01"], out=lines.append, **kw)
        except Exception as e:  # noqa: BLE001
            rc = "EXC %s: %s" % (type(e).__name__, e)
        return rc, lines
    finally:
        ca.reader_sql = real_reader
        shutil.rmtree(t, ignore_errors=True)


rc, lines = _stale_case("2026-09-10T01:00:00Z")
warn = [x for x in lines if "CANH BAO" in x and not x.startswith("KET QUA")]
# kho gia rong -> K01 SAI (ma 1); canh bao khong duoc doi ma
check("B04f chup 10/09, raw 20/09 (10 ngay > 8) -> dong CANH BAO + KET QUA co CANH BAO K01, ma 1 giu nguyen "
      "(%s, %s, %s)" % (rc, warn, lines[-1:]),
      rc == 1 and len(warn) == 1 and "10 ngay" in warn[0] and "FAC01" in warn[0]
      and "CANH BAO snapshot cu hon raw > 8 ngay: K01" in lines[-1])
rc, lines = _stale_case("2026-09-12T01:00:00Z")
check("B04f chup 12/09 (dung 8 ngay) -> khong canh bao (%s)" % lines[-1:],
      rc == 1 and not [x for x in lines if "CANH BAO" in x])
rc, lines = _stale_case("2026-09-25T01:00:00Z")
check("B04f chup sau raw -> khong canh bao", rc == 1 and not [x for x in lines if "CANH BAO" in x])
rc, lines = _stale_case("2026-09-10T01:00:00Z", warn_days=20)
check("B04f --canh-bao-ngay 20 -> khong canh bao (%s)" % lines[-1:],
      rc == 1 and not [x for x in lines if "CANH BAO" in x])
check("B04f raw_days bo ten DB la", ca.raw_days({"core_tms": "raw_tms_2026091x", "core_djvn": "raw_djvn_20260920"})
      == {"DJVN1": ca.datetime(2026, 9, 20).date()})

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
