# -*- coding: utf-8 -*-
"""B09d3b — duong API dung may / dung line (oee_service._load) loai doan dung khong hop le nhu kho B09d3.

Luat chu SP 20/09 (docs/kho-du-lieu-MES.md): lossTime am hoac dai hon 24 gio (> 86.400 giay) la loi he thong MES ->
loai khoi bao cao; dung 0 va dung 86.400 van hop le. None / rong / rac / NaN / inf cung loai (kho coi NULL la khong
hop le). Doan bi loai khong vao loss_minutes / loss_count / availability_pct / OA; ghi chu vi/en "Đã loại N đoạn
dừng không hợp lệ (âm hoặc dài hơn 24 giờ, X phút)" theo DUNG scope dang hoi, ten nha may dung, chi khi N > 0,
van con khi _fetch_all tra tu cache. Dot bien (ban sao trong tempfile.mkdtemp) bo nguong < 0 / > 86400 -> phai do.

0 luot MES / Groq: _fetch_all va mes_gateway.request deu bi thay. Chay: python tests/test_oee_loss_valid_b09d3b.py
(tu Backend).
"""
import contextlib
import asyncio
import importlib.util
import io
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
# Thang 09/2026 da dong -> view dung se thu kho; tat kho de chi kiem duong API
os.environ["DW_READ_ENABLED"] = "false"

from app.adapters import data_notes, mes_gateway, oee_service  # noqa: E402
from app.adapters.oee_service import _Rows, _loss_sec_ok  # noqa: E402

fails = 0
NAN, INF = float("nan"), float("inf")


# BAI 54 v3 — ly do khai o file nay: run() goi thang OeeService.execute, plan khong token
def _dich_vu(ly_do):
    """BAI 54 v3: goi THANG adapter / Planner (khong qua cua vao yeu cau /analyze) phai KHAI che do chay; plan khong
    token -> token dich vu TUONG MINH (truoc: lui im lang khi chua khai). Cay cu chua co auth_plan.dich_vu -> khong khai."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f("kiem_thu: " + ly_do) if f else contextlib.nullcontext()


def _chay_dich_vu(coro):
    """asyncio.run trong khai dich vu (asyncio.run chep ngu canh luc goi -> moi luot MES ben trong thay khai bao)."""
    with _dich_vu(os.path.basename(__file__) + ": goi thang adapter"):
        return asyncio.run(coro)


def check(name, cond, got=None):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def cal(line, proc, day, minutes):
    return {"workCalendarSummaryItem": [{"process": {"code": proc, "line": {"code": line}}, "workDate": day,
                                         "shift": {"name": "SHIFT 1"}, "workTime": minutes}]}


def lline(line, proc, day, sec):
    return {"workStation": {"process": {"code": proc, "line": {"code": line}}}, "lossDate": day,
            "shift": {"name": "SHIFT 1"}, "lossTime": sec, "lossCause": {"productivity": "Y"}}


def lmc(eq, day, sec):
    return {"equipmentID": {"code": eq, "name": eq + "-ten"}, "lossDate": day, "shift": {"name": "SHIFT 1"},
            "lossTime": sec}


D = "2026-09-02"
EQUIP = [{"code": "E1", "name": "May 1", "equipmentLine": {"code": "L1"}, "equipmentProcess": {"code": "P1"}},
         {"code": "E2", "name": "May 2", "equipmentLine": {"code": "L1"}, "equipmentProcess": {"code": "P1"}}]
# Dung line L1: hop le 600 + 0 + 86400 + "120" = 87120 s = 1452 phut, 4 doan. Khong hop le: -60, 86460 (doc duoc,
# tong 86400 s), None, "abc", NaN, inf (khong doc duoc, khong cong phut). L2 khong lich, chi co doan sai (-600).
# => N line = 7, phut loai = (86400 - 600) / 60 = 1430
LINE_LOSS = [lline("L1", "P1", D, 600), lline("L1", "P1", D, 0), lline("L1", "P1", D, 86400),
             lline("L1", "P1", D, "120"), lline("L1", "P1", D, -60), lline("L1", "P1", D, 86460),
             lline("L1", "P1", D, None), lline("L1", "P1", D, "abc"), lline("L1", "P1", D, NAN),
             lline("L1", "P1", D, INF), lline("L2", "P2", D, -600)]
# Dung may: E1 hop le 300 s (5 phut), E1 -30 sai; E2 chi co 90000 sai -> N may = 2, phut loai = 89970/60 = 1499,5
MC_LOSS = [lmc("E1", D, 300), lmc("E1", D, -30), lmc("E2", D, 90000)]
BASE = {"/work-calendar/search": [cal("L1", "P1", D, 600)], "/production/search-v2": LINE_LOSS,
        "/loss-time/machine/search-v2": MC_LOSS, "/equipment-id/search-v2": EQUIP}


def make(data, mod=oee_service):
    svc = mod.OeeService()

    async def fake(factory, path, params, token=None):
        return _Rows(data.get(path, []))

    svc._fetch_all = fake
    return svc


def run(svc, view, group_by, factory="FAC01", raw=""):
    async def go():
        data_notes.begin()
        rows = await svc.execute({"filters": {"factoryCode": factory, "from": D, "to": D},
                                  "group_by": list(group_by), "fixed_params": {"view": view}, "raw_query": raw})
        return rows, data_notes.snapshot()
    return _chay_dich_vu(go())


def bad_notes(snap):
    return [n for n in snap["notes"] if "đoạn dừng không hợp lệ" in n[0]]


# 1. Ham _loss_sec_ok theo lop dau vao
for v, want in ((-1, None), (-0.001, None), (0, 0.0), (86400, 86400.0), (86400.0, 86400.0), (86400.001, None),
                (86401, None), ("120", 120.0), (" 60 ", 60.0), ("86401", None), ("-5", None), (None, None),
                ("", None), ("abc", None), (NAN, None), (INF, None), (-INF, None), ("nan", None), ("inf", None),
                (True, None), (False, None), (10 ** 400, None), ([], None), ({}, None), (1, 1.0)):
    got = _loss_sec_ok(v)
    check("_loss_sec_ok(%r) = %r" % (v, want), got == want and (got is None) == (want is None), got)

# 2. View dung line: chi doan hop le vao so; L2 chi co doan sai -> khong hien dong 0 gia
rows, snap = run(make(BASE), "loss_line", ["line"])
t = {r["line"]: r for r in rows}
r1 = t.get("L1") or {}
check("line: L1 loss_count = 4 (bien 0 / 86400 / chuoi so hop le)", r1.get("loss_count") == 4, r1)
check("line: L1 loss_minutes = 1452", r1.get("loss_minutes") == 1452.0, r1)
check("line: L1 availability tu doan hop le", r1.get("availability_pct") == round((600 - 1452) / 600 * 100, 2), r1)
check("line: L2 chi co doan sai -> khong co dong", "L2" not in t, sorted(t))
bn = bad_notes(snap)
check("line: mot ghi chu loai", len(bn) == 1, snap["notes"])
vi, en = bn[0] if bn else ("", "")
check("line: ghi chu vi dung", vi == "FAC01 (Cloud/Test): dừng line (sản xuất) — Đã loại 7 đoạn dừng không hợp lệ "
      "(âm hoặc dài hơn 24 giờ, 1430 phút).", vi)
check("line: ghi chu en dung", en == "FAC01 (Cloud/Test): line (production) stops — Excluded 7 invalid stop "
      "segment(s) (negative or longer than 24 hours, 1430 min).", en)
check("line: khong lan ghi chu dung may", not any("dừng máy" in n[0] for n in bn), bn)

# 3. View dung may: tach scope, E2 chi co doan sai -> khong dong; phut le dung dau thap phan vi/en
rows, snap = run(make(BASE), "loss_machine", ["equipment"], raw="dung may")
t = {r["equipment"]: r for r in rows}
e1 = t.get("E1") or {}
check("may: E1 count 1, 5 phut", e1.get("loss_count") == 1 and e1.get("loss_minutes") == 5.0, e1)
check("may: E2 chi co doan sai -> khong dong", "E2" not in t, sorted(t))
bn = bad_notes(snap)
check("may: mot ghi chu, dung N / phut vi",
      len(bn) == 1 and "dừng máy — Đã loại 2 đoạn dừng" in bn[0][0] and "1499,5 phút" in bn[0][0], bn)
check("may: ban en dau cham", len(bn) == 1 and "machine stops — Excluded 2 invalid" in bn[0][1]
      and "1499.5 min" in bn[0][1], bn)

# 4. View oee: OA chi tru doan dung line hop le (1 phut); doan -3000 bi loai
OEE = {"/work-calendar/search": [cal("L1", "P1", D, 600)],
       "/production/search-v2": [lline("L1", "P1", D, 60), lline("L1", "P1", D, -3000)],
       "/loss-time/machine/search-v2": [lmc("E1", D, 99999)], "/equipment-id/search-v2": EQUIP}
rows, snap = run(make(OEE), "oee", ["line"])
r = rows[0] if rows else {}
check("oee: loss_minutes 1, OA 99,83", r.get("loss_minutes") == 1.0 and r.get("oa_pct") == 99.83, r)
bn = bad_notes(snap)
check("oee: ghi chu dung line (1 doan, -50 phut), khong ghi chu dung may",
      len(bn) == 1 and "dừng line" in bn[0][0] and "Đã loại 1 đoạn" in bn[0][0] and "-50 phút" in bn[0][0], bn)

# 5. N = 0 -> khong ghi chu
OK = {"/work-calendar/search": [cal("L1", "P1", D, 600)],
      "/production/search-v2": [lline("L1", "P1", D, 0), lline("L1", "P1", D, 86400)],
      "/loss-time/machine/search-v2": [lmc("E1", D, 60)], "/equipment-id/search-v2": EQUIP}
for view, gb in (("loss_line", ["line"]), ("loss_machine", ["equipment"]), ("oee", ["line"])):
    rows, snap = run(make(OK), view, gb)
    check("N=0 %s: khong ghi chu loai" % view, not bad_notes(snap), snap["notes"])
    check("N=0 %s: co dong" % view, bool(rows), rows)

# 6. Hai nha may: ten hien thi dung, ghi chu cua nha may nao ra ten nha may do
for fac, name in (("TMS", "TMS"), ("DJVN", "DJVN"), ("DJVN1", "DJVN1 (Cloud/Test)")):
    rows, snap = run(make(BASE), "loss_line", ["line"], factory=fac)
    bn = bad_notes(snap)
    check("%s: ghi chu mang ten %s" % (fac, name), len(bn) == 1 and bn[0][0].startswith(name + ": dừng line")
          and bn[0][1].startswith(name + ": line"), bn)

# 7. Cache: _fetch_all that, mes_gateway.request gia; lan 2 tra tu cache (0 luot goi them) van con ghi chu
class Resp:
    def __init__(self, body):
        self.status_code, self._b, self.text = 200, body, ""

    def json(self):
        return self._b

    def raise_for_status(self):
        pass


sent = []


async def fake_req(method, url, params=None, headers=None, timeout=None):
    sent.append(url)
    for path, rows in BASE.items():
        if url.endswith(path):
            return Resp({"data": list(rows)})
    return Resp({"data": []})


_old = mes_gateway.request
mes_gateway.request = fake_req
try:
    svc = oee_service.OeeService()
    rows1, snap1 = run(svc, "loss_line", ["line"])
    n1 = len(sent)
    rows2, snap2 = run(svc, "loss_line", ["line"])
    check("cache: lan 2 khong goi MES them", n1 > 0 and len(sent) == n1, (n1, len(sent)))
    check("cache: ghi chu con o lan 2", bad_notes(snap2) == bad_notes(snap1) and len(bad_notes(snap2)) == 1,
          snap2["notes"])
    check("cache: so giong nhau", rows1 == rows2, (rows1, rows2))
finally:
    mes_gateway.request = _old


# 8. Dot bien: bo nguong < 0 hoac > 86400 trong ban sao -> test phai bat duoc
def mutant(tmp, old, new, tag):
    src = open(oee_service.__file__, encoding="utf-8").read()
    if old not in src:
        check("dot bien %s: tim thay chuoi goc" % tag, False, old)
        return None
    path = os.path.join(tmp, "oee_mut_%s.py" % tag)
    with open(path, "w", encoding="utf-8") as f:
        f.write(src.replace(old, new, 1))
    spec = importlib.util.spec_from_file_location("app.adapters._oee_mut_%s" % tag, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tmp = tempfile.mkdtemp(prefix="b09d3b_mut_")
try:
    for tag, old, new in (("am", "f < 0 or ", ""), ("tren24h", " or f > _LOSS_MAX_SEC", "")):
        mod = mutant(tmp, old, new, tag)
        if mod is None:
            continue
        rows, snap = run(make(BASE, mod), "loss_line", ["line"])
        r1 = {r["line"]: r for r in rows}.get("L1") or {}
        caught = r1.get("loss_count") != 4 or r1.get("loss_minutes") != 1452.0
        check("dot bien %s bi bat" % tag, caught, r1)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
