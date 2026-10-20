# -*- coding: utf-8 -*-
"""B75 — (1) ghi chu cat dong "(đã lược N ý cho gọn)" / "(N items omitted for length)" cua nhan_dinh.van_ban: N la so
DEM tu chinh ban nhan dinh -> kiem_so phai coi la co nguon (truoc B75: so la -> KIEM_SO_CHAN bat co the viet lai/cau mau
oan). Cach lam: van_ban ghi N vao nd["so_y_luoc"] (tap_hop_le duyet moi so cua nd), KHONG bo qua bang regex.
(2) moc_noi_tai.nhip: lay lich ca LOI ({"_loi": "mes"|"quyen"}) -> ghi chu noi ro, khac "khong co lich ca" (lich rong).
0 Groq, 0 MES, 0 file. Chay: python tests/test_b75.py (tu Backend).
"""
import logging
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
os.environ.setdefault("BACKEND", "groq")
logging.disable(logging.CRITICAL)

from app.ai import kiem_so as K  # noqa: E402
from app.ai import moc_noi_tai as M  # noqa: E402
from app.ai import nhan_dinh as N  # noqa: E402

fails = total = 0
_LUOC = re.compile(r"đã lược (\d+) ý cho gọn|(\d+) items omitted for length")


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:200])


def bang(seed, n, dai):
    r = random.Random(seed)
    return [{"lineCode": "L%02d-" % i + "X" * dai, "totalPlanQty": 1000 + i * 37,
             "totalActualQty": r.choice([0, 500, 1300, 999, 2000 + i, 1500 + 3 * i]),
             "defect_percent": r.choice([0.5, 9.9, 55, 0, 12.25])} for i in range(n)]


# 1. Bang dai -> bi cat dong; N co nguon, khong so la; vi va en
co_cat = 0
for seed in range(40):
    rows = bang(seed, 20 + seed % 25, 30 + seed % 50)
    nd = N.nhan_dinh(rows, "production", ky=("2026-10-01", "2026-10-05"))
    for vi in (True, False):
        vb = N.van_ban(nd, vi)
        m = _LUOC.search(vb)
        if not m:
            continue
        co_cat += 1
        so = int(m.group(1) or m.group(2))
        check("1 seed %d %s: N=%d co trong nd['so_y_luoc']" % (seed, "vi" if vi else "en", so),
              so in (nd.get("so_y_luoc") or []), nd.get("so_y_luoc"))
        la = [x["gia_tri"] for x in K.kiem(vb, None, {"nhan_dinh": [nd]})["so_la"]]
        check("1 seed %d %s: khong so la (%s)" % (seed, "vi" if vi else "en", la[:4]), not la, la)
        # doi chung: so bia them vao van ban VAN bi bat (khong noi long kiem_so)
        la2 = [x["gia_tri"] for x in K.kiem(vb + "\n- Tổng 987654 pcs.", None, {"nhan_dinh": [nd]})["so_la"]]
        check("1 seed %d: so bia 987654 van la so la (%s)" % (seed, la2),
              any(str(x).replace(".", "").replace(",", "").strip() == "987654" for x in la2), la2)
check("1 co it nhat 20 ban bi cat dong de kiem (duoc %d)" % co_cat, co_cat >= 20, co_cat)

# 1b. Bang ngan -> khong cat -> khong co so_y_luoc
nd = N.nhan_dinh(bang(1, 3, 2), "production", ky=("2026-10-01", "2026-10-05"))
for vi in (True, False):
    vb = N.van_ban(nd, vi)
    check("1b bang ngan %s: khong ghi chu cat" % ("vi" if vi else "en"), not _LUOC.search(vb), vb[-120:])
check("1b bang ngan: khong co so_y_luoc", "so_y_luoc" not in nd, nd.get("so_y_luoc"))
# 1c. Goi van_ban nhieu lan khong nhan doi gia tri
rows = bang(7, 40, 60)
nd = N.nhan_dinh(rows, "production", ky=("2026-10-01", "2026-10-05"))
for _ in range(3):
    N.van_ban(nd, True)
    N.van_ban(nd, False)
check("1c goi lap: so_y_luoc khong trung (%s)" % nd.get("so_y_luoc"),
      len(nd.get("so_y_luoc") or []) == len(set(nd.get("so_y_luoc") or [])) and 1 <= len(nd.get("so_y_luoc") or []) <= 2)

# 2. moc_noi_tai.nhip: lich LOI vs lich rong
ds = [{"lineCode": "L1", "totalPlanQty": 1000, "totalActualQty": 400},
      {"lineCode": "L2", "totalPlanQty": 800, "totalActualQty": 500}]
ky = ("2026-10-20", "2026-10-20")
for loi, chu in (("mes", "MES lỗi"), ("quyen", "thiếu quyền"), ("la", "MES lỗi")):
    out = M.nhip(ds, {"_loi": loi}, "TMS", ky=ky)
    g = " | ".join(out.get("ghi_chu") or [])
    check("2 lich loi %r -> ghi chu '%s' (%s)" % (loi, chu, g), chu in g and "chưa lấy được lịch ca" in g, g)
    check("2 lich loi %r -> khong noi 'không có lịch ca'" % loi, "không có lịch ca" not in g, g)
    check("2 lich loi %r -> khong so nhip" % loi, not out.get("co") and not out.get("line"), out)
for rong in ({}, None):
    out = M.nhip(ds, rong, "TMS", ky=ky)
    g = " | ".join(out.get("ghi_chu") or [])
    check("2 lich rong %r -> 'không có lịch ca ngày SX này' (%s)" % (rong, g), "không có lịch ca ngày SX này" in g, g)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
