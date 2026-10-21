# -*- coding: utf-8 -*-
"""B75 tester — so_y_luoc (N cua "(đã lược N ý cho gọn)") co nguon that + moc_noi_tai.nhip lich loi.
Dot bien chay tren BAN SAO nguon (exec trong module tam), khong sua file that. 0 Groq, 0 MES, 0 file.
Chay: python tests/test_b75_tester.py (tu Backend)."""
import logging
import os
import random
import re
import sys
import types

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


def bang(n, dai=30):
    return [{"lineCode": "L%03d-" % i + "X" * dai, "totalPlanQty": 1000 + i * 37,
             "totalActualQty": random.Random(i).choice([0, 500, 1300, 999, 1500 + i]),
             "defect_percent": random.Random(i + 9).choice([0.5, 9.9, 55, 0, 12.25])} for i in range(n)]


def la(text, nd, rows=None):
    src = {"nhan_dinh": [nd]}
    if rows:
        src["rows"] = [rows]
    return [x["gia_tri"] for x in K.kiem(text, None, src)["so_la"]]


def so_cat(vb):
    m = _LUOC.search(vb)
    return int(m.group(1) or m.group(2)) if m else None


# 1. Kiem so ben nhan: N lon (137) khong the la so co san -> truoc B75 la lap lai bi bat, co so_y_luoc thi qua
nd0 = {"tong": {"x": 1}, "trang_thai": {"y": 2}}
for chu in ("- (đã lược 137 ý cho gọn)", "- (137 items omitted for length)"):
    check("1 khong nguon: %r bi bat" % chu, la(chu, nd0) != [], la(chu, nd0))
    check("1 co so_y_luoc [137]: %r khong la" % chu, la(chu, dict(nd0, so_y_luoc=[137])) == [], la(chu, dict(nd0, so_y_luoc=[137])))
    # N+1 sai nguon -> van bat
    check("1 so_y_luoc [138] khong cuu 137", la(chu, dict(nd0, so_y_luoc=[138])) != [])
    # N khac (bia) cung cau van bi bat
    check("1 so bia 4242 van la", la(chu + "\n- Tổng 4242 pcs.", dict(nd0, so_y_luoc=[137])) != [])

# 2. Chuoi that: van_ban ghi so_y_luoc dung N, ca vi/en, ca khi tran 1500 bi ha thap (N lon hon)
goc = N.VAN_BAN_TOI_DA
try:
    for lim in (1500, 700, 400, 250, 150):
        N.VAN_BAN_TOI_DA = lim
        for n_rows in (5, 14, 40, 90):
            nd = N.nhan_dinh(bang(n_rows), "production", ky=("2026-10-01", "2026-10-05"))
            for vi in (True, False):
                vb = N.van_ban(nd, vi)
                n = so_cat(vb)
                if n is None:
                    check("2 lim %d rows %d %s: khong cat -> khong so_y_luoc" % (lim, n_rows, vi),
                          not nd.get("so_y_luoc"), nd.get("so_y_luoc"))
                else:
                    check("2 lim %d rows %d %s: N=%d trong so_y_luoc" % (lim, n_rows, vi, n),
                          n in (nd.get("so_y_luoc") or []), nd.get("so_y_luoc"))
                    check("2 lim %d rows %d %s: khong so la" % (lim, n_rows, vi), la(vb, nd) == [], la(vb, nd))
finally:
    N.VAN_BAN_TOI_DA = goc

# 3. Bien dau vao cua van_ban / so_y_luoc co san
nd = N.nhan_dinh(bang(60, 60), "production", ky=("2026-10-01", "2026-10-05"))
nd["so_y_luoc"] = "rac"  # khong phai list -> thay bang list, khong vo
vb = N.van_ban(nd, True)
check("3 so_y_luoc chuoi rac: van ra van ban + list", isinstance(nd.get("so_y_luoc"), list) and so_cat(vb) in nd["so_y_luoc"], nd.get("so_y_luoc"))
nd = N.nhan_dinh(bang(60, 60), "production", ky=("2026-10-01", "2026-10-05"))
nd["so_y_luoc"] = [999]
vb = N.van_ban(nd, True)
check("3 so_y_luoc co san [999]: giu 999 va them N", 999 in nd["so_y_luoc"] and so_cat(vb) in nd["so_y_luoc"], nd["so_y_luoc"])
for xau in (None, 0, [], "", "x", [[]], True):
    check("3 van_ban(%r) = '' khong vo" % (xau,), N.van_ban(xau, True) == "" and N.van_ban(xau, False) == "")
check("3 nd rong {} -> '' khong them so_y_luoc", N.van_ban({}, True) == "")
nd = {"tong": {}, "trang_thai": {}}
N.van_ban(nd, True)
check("3 nd toi thieu khong cat -> khong so_y_luoc", "so_y_luoc" not in nd, nd)
# json: so_y_luoc phai serializable
import json  # noqa: E402
nd = N.nhan_dinh(bang(60, 60), "production", ky=("2026-10-01", "2026-10-05"))
N.van_ban(nd, True)
check("3 nd sau van_ban van json hoa duoc", bool(json.dumps(nd, default=str)))

# 4. Dot bien tren ban sao nguon
SRC = open(os.path.join(HERE, "..", "app", "ai", "nhan_dinh.py"), encoding="utf-8").read()
DONG = '            nd["so_y_luoc"] = _l + [bo]'
check("4 tim thay dong ghi trong nguon", SRC.count(DONG) == 1, SRC.count(DONG))


def tai(src, ten):
    m = types.ModuleType("app.ai." + ten)
    m.__package__ = "app.ai"
    m.__file__ = N.__file__
    exec(compile(src, N.__file__, "exec"), m.__dict__)
    return m


def chay_chuoi(mod):
    """True neu: moi ban bi cat co N dung trong so_y_luoc va ban khong cat khong co so_y_luoc."""
    ok = True
    for n_rows in (2, 5, 40, 90):
        nd = mod.nhan_dinh(bang(n_rows, 60 if n_rows > 2 else 1), "production", ky=("2026-10-01", "2026-10-05"))
        for vi in (True, False):
            vb = mod.van_ban(nd, vi)
            n = so_cat(vb)
            if n is None:
                ok = ok and not nd.get("so_y_luoc")
            else:
                ok = ok and n > 0 and (n in (nd.get("so_y_luoc") or []))
    return ok


check("4 goc: chuoi dung", chay_chuoi(N))
DOT_BIEN = {
    "m1 bo ghi": SRC.replace(DONG, "            pass"),
    "m2 ghi N+1": SRC.replace(DONG, '            nd["so_y_luoc"] = _l + [bo + 1]'),
    "m3 ghi 0": SRC.replace(DONG, '            nd["so_y_luoc"] = _l + [0]'),
    "m4 ghi ca khi khong cat": SRC.replace("    if bo:\n        out.append(\"- (đã lược", "    if True:\n        out.append(\"- (đã lược"),
    "m5 ghi vao bien tam khong vao nd": SRC.replace(DONG, "            _l2 = _l + [bo]"),
}
for ten, s in DOT_BIEN.items():
    if s == SRC:
        check("4 %s: dot bien co ap dung" % ten, False)
        continue
    check("4 %s: test phai do" % ten, not chay_chuoi(tai(s, "nd_" + ten[:2])))

# 5. moc_noi_tai.nhip lich loi
ds = [{"lineCode": "L1", "totalPlanQty": 1000, "totalActualQty": 400},
      {"lineCode": "L2", "totalPlanQty": 800, "totalActualQty": 500}]
ky = ("2026-10-20", "2026-10-20")


def gc(out):
    return " | ".join(out.get("ghi_chu") or [])


for loi in ("mes", "quyen"):
    o = M.nhip(ds, {"_loi": loi, "L1": {"trong_ca": True, "da_qua": 100, "tong_ngay": 400}}, "TMS", ky=ky)
    check("5 _loi %s kem lich: uu tien noi loi, khong so nhip" % loi, "chưa lấy được lịch ca" in gc(o) and not o["line"], gc(o))
for falsy in (None, "", 0, False):
    o = M.nhip(ds, {"_loi": falsy}, "TMS", ky=ky)
    check("5 _loi=%r (rong) -> nhu lich rong: 'không có lịch ca'" % (falsy,), "không có lịch ca ngày SX này" in gc(o), gc(o))
for la_ in (123, ["mes"], {"a": 1}, "MES"):
    try:
        o = M.nhip(ds, {"_loi": la_}, "TMS", ky=ky)
        check("5 _loi la %r khong vo, noi 'chưa lấy được lịch ca'" % (la_,), "chưa lấy được lịch ca" in gc(o), gc(o))
    except Exception as e:  # noqa: BLE001
        check("5 _loi la %r khong nem %s" % (la_, type(e).__name__), False)
# thu tu uu tien: DJVN / ky nhieu ngay / bang rong / khong co cot line van truoc "_loi"
o = M.nhip(ds, {"_loi": "mes"}, "DJVN", ky=ky)
check("5 DJVN + _loi: noi 'chưa có lịch ca sạch'", "chưa có lịch ca sạch" in gc(o) and "lấy được" not in gc(o), gc(o))
o = M.nhip(ds, {"_loi": "mes"}, "TMS", ky=("2026-10-14", "2026-10-20"))
check("5 ky nhieu ngay + _loi: noi 'kỳ nhiều ngày'", "kỳ nhiều ngày" in gc(o) and "lấy được" not in gc(o), gc(o))
o = M.nhip([], {"_loi": "mes"}, "TMS", ky=ky)
check("5 bang rong + _loi: khong ghi chu loi lich", "lấy được" not in gc(o), gc(o))
o = M.nhip([{"x": 1, "totalPlanQty": 5, "totalActualQty": 2}], {"_loi": "mes"}, "TMS", ky=ky)
check("5 bang khong cot line + _loi: noi 'không có cột line'", "không có cột line" in gc(o), gc(o))
o = M.nhip(ds, {"_loi": "quyen"}, "TMS", ky=ky)
check("5 _loi quyen khac mes (khong gop chung)", gc(o) != gc(M.nhip(ds, {"_loi": "mes"}, "TMS", ky=ky)) and "thiếu quyền" in gc(o), gc(o))
# tinh_moc end-to-end: chi khi nhan_dinh da co tham so nhip_line (nhanh L2 sun/B65-3d2-s2); ban chua gop -> bo qua
import inspect  # noqa: E402
if "nhip_line" in inspect.signature(N.nhan_dinh).parameters:
    # ky co dinh 20/10 -> giu dong ho o 14:00 20/10 VN de ky con mo (khong hong khi qua ngay)
    import datetime as _dt  # noqa: E402
    from app.dw import gio_vn as _G  # noqa: E402
    _goc = _G.bay_gio
    _G.bay_gio = lambda now=None: _goc(now) if now is not None else _dt.datetime(2026, 10, 20, 14, 0, tzinfo=_G.VN)
    try:
        nd = N.nhan_dinh(ds, "production", ky=ky, nguon={"factory": "FAC01", "from": ky[0], "to": ky[1]},
                         nhip_line={"_loi": "quyen"})
    finally:
        _G.bay_gio = _goc
    nh = ((nd.get("moc") or {}).get("nhip")) or {}
    check("5 nhan_dinh(nhip_line={'_loi':'quyen'}) -> moc.nhip.ghi_chu co 'thiếu quyền' (%s)" % nh.get("ghi_chu"),
          any("thiếu quyền" in g for g in nh.get("ghi_chu") or []), nh)
    vb = N.van_ban(nd, True)
    check("5 van_ban khong in so la tu ghi chu loi lich", la(vb, nd, ds) == [], la(vb, nd, ds))

print(("DAT — 0 loi / %d ca" % total) if not fails else ("HONG — %d loi / %d ca" % (fails, total)))
sys.exit(1 if fails else 0)
