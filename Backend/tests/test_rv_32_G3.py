# -*- coding: utf-8 -*-
"""MUSE-R-32-G3 (M1, cham cheo MUSE-32-G3): bang kiem doc lap, 0 LLM / MES / DB / Redis.
Chay: python tests/test_rv_32_G3.py (tu Backend). Tren code cua bai, chi ca
'prompt bong: gioi han khung con' do (mat cau gioi han o goc); cac ca con lai xanh.
Ky vong lay tu de G3 + hanh vi goc (doi_moc truoc/sau, ma tran co, prompt tat = goc).
"""
import io
import os
import sys
from datetime import date, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:300])


from app.planner import kieu_thoi_gian as kt  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner import time_expressions  # noqa: E402
from app.dw import gio_vn  # noqa: E402

VN = gio_vn.VN
BG = datetime(2026, 10, 27, 10, 0, tzinfo=VN)


def doi(tg, hom):
    r = kt.doi_moc(tg, hom, BG, "san_xuat")
    return (r.get("from"), r.get("to"), r.get("gio_tu"), r.get("gio_den")) if isinstance(r, dict) else r


# (1) Thang: dau/cuoi thang, lui thang cuoi 31 -> 28 (nam thuong) / 29 (nam nhuan).
# E300 GS E541 Q2: direct gan_day frame is the counted N-units scope.
check("gan_day thang 2026-03-31", doi({"kieu": "gan_day", "don_vi": "thang", "so_nguyen_van": "1 thang"}, date(2026, 3, 31)) == ("2026-03-01", "2026-03-31", None, None))
check("gan_day thang 2024-03-31", doi({"kieu": "gan_day", "don_vi": "thang", "so_nguyen_van": "1 thang"}, date(2024, 3, 31)) == ("2024-03-01", "2024-03-31", None, None))
check("gan_day thang 2026-01-31", doi({"kieu": "gan_day", "don_vi": "thang", "so_nguyen_van": "1 thang"}, date(2026, 1, 31)) == ("2026-01-01", "2026-01-31", None, None))
check("ky_lich thang truoc", doi({"kieu": "ky_lich", "don_vi": "thang", "vi_tri": "truoc"}, date(2026, 3, 15)) == ("2026-02-01", "2026-02-28", None, None))
check("ky_lich quy truoc", doi({"kieu": "ky_lich", "don_vi": "quy", "vi_tri": "truoc"}, date(2026, 5, 15)) == ("2026-01-01", "2026-03-31", None, None))
check("gan_day gio 3", doi({"kieu": "gan_day", "don_vi": "gio", "so_nguyen_van": "3 gio"}, date(2026, 10, 27)) == ("2026-10-27", "2026-10-27", "07:00", "10:00"))
# (2) Ma tran co: bong/bat moi bat (hoa/thuong, khoang trang), con lai tat.
for val, want in [("bong", "bong"), ("BONG", "bong"), (" bat ", "bat"), ("BAT", "bat"), ("tat", "tat"), ("", "tat"), ("la", "tat")]:
    os.environ["HIEU_CAU_THOI_GIAN"] = val
    check("co %r" % val, ts.che_do_thoi_gian() == want, ts.che_do_thoi_gian())
os.environ.pop("HIEU_CAU_THOI_GIAN", None)
check("co thieu", ts.che_do_thoi_gian() == "tat", ts.che_do_thoi_gian())

# (3) Prompt: bong/bat dung 1 khoi, tat/la 0 khoi.
for val, want in [("bong", 1), ("bat", 1), ("tat", 0), ("la", 0)]:
    os.environ["HIEU_CAU_THOI_GIAN"] = val
    pr = ts._build_messages("san luong thang truoc", {}, "vi", khung=True)[0]["content"]
    check("prompt %s" % val, pr.count('"thoi_gian"') == want, pr.count('"thoi_gian"'))
os.environ.pop("HIEU_CAU_THOI_GIAN", None)

# (3b) LOI THAT: khoi thoi_gian o goc huong dan khung con cua khoang /
# tu_moc_den_nay chi la ky_lich hoac ngay_ten (doi_moc chi hieu 2 loai do,
# loai khac -> HoiLai moc_la/khoang_la). Tren code cua bai cau nay da mat.
os.environ["HIEU_CAU_THOI_GIAN"] = "bong"
pr_bong = ts._build_messages("san luong thang truoc", {}, "vi", khung=True)[0]["content"]
os.environ.pop("HIEU_CAU_THOI_GIAN", None)
seg = pr_bong[pr_bong.index('"thoi_gian"'):] if '"thoi_gian"' in pr_bong else ""
check("prompt bong: gioi han khung con", "ky_lich hoac ngay_ten" in seg, seg[:200])
# (4) Ca khong-module khoi phuc sys.modules; ca bat + module that dung moc.
_goc = sys.modules.get("app.planner.kieu_thoi_gian")
sys.modules["app.planner.kieu_thoi_gian"] = None
try:
    os.environ["HIEU_CAU_THOI_GIAN"] = "bat"
    ts._khung_luot.set({"thoi_gian": {"kieu": "ky_lich", "nguyen_van": "thang truoc", "don_vi": "thang", "vi_tri": "truoc"}})
    _t = ts.tool_by_name("san_luong")
    _ra = ts.reconcile_with_text({"kind": "data", "tool": "san_luong", "entity": _t["entity"], "args": {}}, "loi thang truoc", {})["args"]
    _cu = time_expressions.find("loi thang truoc")
    check("bat khong-module: duong cu", (_ra.get("from"), _ra.get("to")) == (_cu["from"], _cu["to"]), (_ra, _cu))
finally:
    if _goc is None:
        sys.modules.pop("app.planner.kieu_thoi_gian", None)
    else:
        sys.modules["app.planner.kieu_thoi_gian"] = _goc
check("khong-module: khoi phuc", sys.modules.get("app.planner.kieu_thoi_gian") is _goc)
os.environ["HIEU_CAU_THOI_GIAN"] = "bat"
from app.planner import kieu_thoi_gian as _kt_that  # noqa: E402
_tg = {"kieu": "gan_day", "nguyen_van": "3 thang gan day", "don_vi": "thang", "so_nguyen_van": "3 thang"}
ts._khung_luot.set({"thoi_gian": _tg})
_tt = ts.tool_by_name("san_luong")
_dem = ts.DEM_THOI_GIAN_BAT.get("dung_moc", 0)
_ra2 = ts.reconcile_with_text({"kind": "data", "tool": "san_luong", "entity": _tt["entity"], "args": {}}, "loi thang truoc", {})["args"]
_bg = gio_vn.bay_gio()
_moc = _kt_that.doi_moc(_tg, _bg.date(), _bg, "san_xuat")
check("bat + module that: dung moc", isinstance(_moc, dict) and (_ra2.get("from"), _ra2.get("to")) == (_moc["from"], _moc["to"]) and ts.DEM_THOI_GIAN_BAT.get("dung_moc", 0) > _dem, _ra2)
os.environ.pop("HIEU_CAU_THOI_GIAN", None)

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))  # result line for run_all (_SCORE_RES)
sys.exit(1 if fails else 0)


