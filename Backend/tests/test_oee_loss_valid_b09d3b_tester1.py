# -*- coding: utf-8 -*-
"""B09d3b — tester vong 1: ca co tinh lam hong them (ngoai pham vi coder da kiem).

Kiem: lossTime la list/dict trong DUNG luong _load/execute (khong chi ham don); nha may la (khong co
trong factory_registry) van ra ghi chu khong vo; bang hoan toan rong cho ca hai nguon (dung line + dung
may) khong tao dong/ghi chu gia; chuoi so kieu VN "95,5" (phay thap phan) bi loai thay vi doc nham thanh
955 hoac 9,5; hai doan sai GIONG HET nhau (trung dong) van dem rieng, khong bi gop/khu trung oan.

0 luot MES / Groq: _fetch_all bi thay. Chay: python tests/test_oee_loss_valid_b09d3b_tester1.py (tu Backend).
"""
import contextlib
import asyncio
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ["DW_READ_ENABLED"] = "false"

from app.adapters import data_notes, oee_service  # noqa: E402
from app.adapters.oee_service import _Rows  # noqa: E402

fails = 0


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
EQUIP = [{"code": "E1", "name": "May 1", "equipmentLine": {"code": "L1"}, "equipmentProcess": {"code": "P1"}}]


def make(data):
    svc = oee_service.OeeService()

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


# 1. lossTime la list/dict qua DUNG luong _load/execute (khong chi ham don _loss_sec_ok) -> khong vo,
# bi loai dung (N tang, khong cong phut), dong hop le ben canh van con
D1 = {"/work-calendar/search": [cal("L1", "P1", D, 600)],
      "/production/search-v2": [lline("L1", "P1", D, 60), lline("L1", "P1", D, [1, 2]),
                                 lline("L1", "P1", D, {"a": 1})],
      "/loss-time/machine/search-v2": [], "/equipment-id/search-v2": EQUIP}
rows, snap = run(make(D1), "loss_line", ["line"])
t = {r["line"]: r for r in rows}
r1 = t.get("L1") or {}
check("list/dict lossTime: khong vo, dong L1 van co, chi tinh doan hop le 60s",
      r1.get("loss_count") == 1 and r1.get("loss_minutes") == 1.0, r1)
bn = bad_notes(snap)
check("list/dict lossTime: N=2 doan sai bi loai, 0 phut cong (khong doc duoc)",
      len(bn) == 1 and "Đã loại 2 đoạn dừng không hợp lệ" in bn[0][0] and "0 phút" in bn[0][0], bn)

# 2. Nha may la ("ZZ99") khong co trong factory_registry -> van chay, ghi chu dung ma tho, khong vo/khong rong
D2 = {"/work-calendar/search": [cal("L1", "P1", D, 600)],
      "/production/search-v2": [lline("L1", "P1", D, 60), lline("L1", "P1", D, -10)],
      "/loss-time/machine/search-v2": [], "/equipment-id/search-v2": EQUIP}
rows, snap = run(make(D2), "loss_line", ["line"], factory="ZZ99")
bn = bad_notes(snap)
check("nha may la: ghi chu mang dung ma ZZ99, khong vo, khong rong",
      len(bn) == 1 and bn[0][0].startswith("ZZ99: dừng line"), bn)

# 3. Bang hoan toan rong (ca hai nguon) -> khong dong, khong ghi chu, khong vo (ca ba view)
EMPTY = {"/work-calendar/search": [], "/production/search-v2": [], "/loss-time/machine/search-v2": [],
         "/equipment-id/search-v2": []}
for view, gb in (("loss_line", ["line"]), ("loss_machine", ["equipment"]), ("oee", ["line"])):
    rows, snap = run(make(EMPTY), view, gb)
    check("bang rong %s: 0 dong, khong ghi chu loai" % view, rows == [] and not bad_notes(snap),
          (rows, snap["notes"]))

# 4. Chuoi so kieu VN "95,5" (phay thap phan) -> phai bi LOAI (khong doc duoc), khong duoc hieu nham
# thanh 955 (bo dau phay) hay 9,5 (doi phay thanh cham sai huong)
D4 = {"/work-calendar/search": [cal("L1", "P1", D, 600)],
      "/production/search-v2": [lline("L1", "P1", D, 60), lline("L1", "P1", D, "95,5")],
      "/loss-time/machine/search-v2": [], "/equipment-id/search-v2": EQUIP}
rows, snap = run(make(D4), "loss_line", ["line"])
r1 = ({r["line"]: r for r in rows}).get("L1") or {}
check("VN '95,5': chi doan 60s hop le vao so (khong lan '95,5' thanh 955 hay 9,5 giay)",
      r1.get("loss_count") == 1 and r1.get("loss_minutes") == 1.0, r1)
bn = bad_notes(snap)
check("VN '95,5': bi dem la 1 doan loai, khong cong phut (khong doc duoc)",
      len(bn) == 1 and "Đã loại 1 đoạn dừng không hợp lệ" in bn[0][0] and "0 phút" in bn[0][0], bn)

# 5. Hai doan sai GIONG HET nhau (cung gia tri -60) -> dem rieng tung dong, khong khu trung / gop thanh 1
D5 = {"/work-calendar/search": [cal("L1", "P1", D, 600)],
      "/production/search-v2": [lline("L1", "P1", D, 60), lline("L1", "P1", D, -60), lline("L1", "P1", D, -60)],
      "/loss-time/machine/search-v2": [], "/equipment-id/search-v2": EQUIP}
rows, snap = run(make(D5), "loss_line", ["line"])
bn = bad_notes(snap)
check("trung dong -60 x2: dem N=2 (khong khu trung), tong -120 phut",
      len(bn) == 1 and "Đã loại 2 đoạn dừng không hợp lệ" in bn[0][0] and "-2 phút" in bn[0][0], bn)

print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
