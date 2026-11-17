# -*- coding: utf-8 -*-
"""3.2-G2 - HIEU_CAU_THOI_GIAN o tang 1. 0 LLM / MES / DB / Redis.
DO-SAN (GS E489, 1B.5/E509): retired: 1B.5 removed HIEU_CAU_* flags; the prompt always carries ONE thoi_gian block from the ontology source, so tat / bong / bat no longer change it.
- current: the prompt is identical for every HIEU_CAU_THOI_GIAN value and holds exactly one "khung":{"thoi_gian" block.
- bat khi import module tang 2 that bai (gia lap bang sys.modules=None, vi module nay da co): duong cu.
- bat + module tang 2 that: dung moc tang 2.
Chay: python tests/test_hieu_cau_thoi_gian.py (tu Backend, python cua .venv)."""
import copy
import importlib.util
import io
import logging
import os
import sys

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


from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner import time_expressions  # noqa: E402
from app.dw import gio_vn  # noqa: E402

CAU = "loi thang truoc"


def dat(khung, tg):
    os.environ["HIEU_CAU_KHUNG"] = khung
    os.environ["HIEU_CAU_THOI_GIAN"] = tg


# ---------------------------------------------------------------- tat
# retired: 1B.5 removed HIEU_CAU_* flags
# DO-SAN (GS E489, 1B.5/E509): the prompt is the same for every HIEU_CAU_THOI_GIAN value and always holds exactly one "khung":{"thoi_gian" block.
_prs = []
for _tg in ("tat", "bong", "bat"):
    dat("bong", _tg)
    _prs.append(ts._build_messages(CAU, {}, "vi", khung=True)[0]["content"])
check("current: prompt giong nhau moi che do, MOT khoi thoi_gian",
      len(set(_prs)) == 1 and _prs[0].count('"khung":{"thoi_gian"') == 1
      and ts.che_do_thoi_gian() == "bat" and ts.che_do_khung() == "bat", len(_prs[0]) if _prs else 0)
# luat kiem khong phu thuoc co: tat van giu thoi_gian hop le
o = {"kind": "data", "khung": {"loai_cau": "data", "chi_so": ["oee"], "cum_ky_nguyen_van": "thang truoc",
                         "thoi_gian": {"kieu": "ky_lich", "nguyen_van": "thang truoc", "don_vi": "thang", "vi_tri": "truoc"}}}
r = hc.kiem_khung(copy.deepcopy(o), CAU)
check("current: kiem_khung van giu thoi_gian hop le", r is not None and r.get("thoi_gian", {}).get("kieu") == "ky_lich", r)

# ---------------------------------------------------------------- bong
# retired: 1B.5 removed HIEU_CAU_* flags
# DO-SAN (GS E489, 1B.5/E509): the single-block count is now pinned by the current-state case above.
dat("bong", "bong")
pr_bong = ts._build_messages(CAU, {}, "vi", khung=True)[0]["content"]
check("bong: khoi lay kieu / gia tri tu ontology", "ky_lich" in pr_bong and "don_vi=ngay|tuan|thang|quy|nam" in pr_bong)


class _Thu(logging.Handler):
    def __init__(self):
        super().__init__()
        self.dong = []

    def emit(self, rec):
        self.dong.append(rec.getMessage())


thu = _Thu()
lg = logging.getLogger("app.planner.tool_selector")
lg.addHandler(thu)
lg.setLevel(logging.INFO)
# HAM-CHET V1 (GS E516): _log_so_sanh_thoi_gian removed, no production caller
# The two shadow-log checks called it directly and were removed with it.

def rec_ban(tg_env):
    dat("bong", tg_env)
    ts._khung_luot.set(None)
    t = ts.tool_by_name("san_luong")
    plan = {"kind": "data", "tool": "san_luong", "entity": t["entity"], "args": {}}
    return ts.reconcile_with_text(plan, CAU, {})["args"]


check("bong: tra loi giong tat (duong cu)", rec_ban("bong") == rec_ban("tat"), (rec_ban("bong"), rec_ban("tat")))

# ---------------------------------------------------------------- bat, import tang 2 that bai (gia lap)
# Module tang 2 nay da co trong goi, nen gia lap import that bai bang
# sys.modules = None (ImportError) co khoi phuc, thay vi find_spec is None.
dat("bong", "bat")
_mod_goc = sys.modules.get("app.planner.kieu_thoi_gian")
sys.modules["app.planner.kieu_thoi_gian"] = None
try:
    ts._khung_luot.set({"thoi_gian": {"kieu": "ky_lich", "nguyen_van": "thang truoc", "don_vi": "thang", "vi_tri": "truoc"}})
    t = ts.tool_by_name("san_luong")
    plan = {"kind": "data", "tool": "san_luong", "entity": t["entity"], "args": {}}
    ra = ts.reconcile_with_text(plan, CAU, {})["args"]
    cu = time_expressions.find(CAU)
    check("bat khong tang 2: duong cu (time_expressions)", (ra.get("from"), ra.get("to")) == (cu["from"], cu["to"]), (ra, cu))
finally:
    if _mod_goc is None:
        sys.modules.pop("app.planner.kieu_thoi_gian", None)
    else:
        sys.modules["app.planner.kieu_thoi_gian"] = _mod_goc

# ---------------------------------------------------------------- G2v2: kiem truong theo kieu (ontology)
def _kk_v2(cau, tg, cum=None):
    k = {"loai_cau": "data", "chi_so": ["oee"]}
    if cum is not None:
        k["cum_ky_nguyen_van"] = cum
    k["thoi_gian"] = tg
    return hc.kiem_khung(copy.deepcopy({"kind": "data", "khung": k}), cau)


def _bo_v2(ten, cau, tg, cum=None):
    r = _kk_v2(cau, tg, cum)
    check(ten, r is not None and "thoi_gian" not in r, r.get("thoi_gian") if r else None)


_ky = {"kieu": "ky_lich", "nguyen_van": "thang truoc", "don_vi": "thang", "vi_tri": "truoc"}

# ------------------------------------------------- SUA-V3 (GS E502): foreign-field classes
# Hand-written expectations from the rule, not from code output:
# class (1) verbatim copy (*_nguyen_van) -> drop the field, keep the rest of
# the frame, period unchanged; class (2) time-value field (ngay in ky_lich /
# khoang) -> ask back (khong_ro), NEVER the whole month of the named day.
# Today is fixed explicitly for every doi_moc call below: 2026-11-17.
import datetime as _dt_v3

from app.planner import kieu_thoi_gian as _kt_v3

_HN_V3 = _dt_v3.date(2026, 11, 17)
_BG_V3 = _dt_v3.datetime(2026, 11, 17, 10, 0, tzinfo=_dt_v3.timezone.utc)


def _giu_v3(ten, cau, tg, cum, kieu, ky=None):
    r = _kk_v2(cau, tg, cum)
    fr = r.get("thoi_gian") if r else None
    ok = isinstance(fr, dict) and fr.get("kieu") == kieu and "ca_nguyen_van" not in fr
    if ky is not None and isinstance(fr, dict):
        moc = _kt_v3.doi_moc(fr, _HN_V3, _BG_V3, "san_xuat")
        ok = ok and isinstance(moc, dict) and (moc.get("from"), moc.get("to")) == ky
    check(ten, ok, fr)


def _hoi_lai_v3(ten, cau, tg, cum):
    r = _kk_v2(cau, tg, cum)
    fr = r.get("thoi_gian") if r else None
    check(ten, isinstance(fr, dict) and fr.get("kieu") == "khong_ro", fr)


_giu_v3("v3: ky_lich + ca_nguyen_van loai 1 -> giu ky_lich, ky = thang truoc",
        "loi ca 2 thang truoc", dict(_ky, ca_nguyen_van="ca 2"), "thang truoc",
        "ky_lich", ("2026-10-01", "2026-10-31"))
_giu_v3("v3: gan_day + ca_nguyen_van loai 1 -> giu gan_day, ky = 3 ngay toi hom nay",
        "loi ca 2 3 ngay gan day",
        {"kieu": "gan_day", "nguyen_van": "3 ngay gan day", "don_vi": "ngay", "so_nguyen_van": "3 ngay", "ca_nguyen_van": "ca 2"},
        "3 ngay gan day", "gan_day", ("2026-11-15", "2026-11-17"))
_hoi_lai_v3("v3: ky_lich + ngay=ngay_ten loai 2 -> HoiLai, khong bao gio ca thang 10",
            "loi ngay 21/10 thang truoc",
            dict(_ky, ngay={"kieu": "ngay_ten", "nguyen_van": "ngay 21/10", "ngay_nguyen_van": "21", "thang_nguyen_van": "10"}), "thang truoc")
_hoi_lai_v3("v3: khoang + ngay=ngay_ten loai 2 -> HoiLai, khong bao gio ca thang",
            "san luong ngay 21/10",
            {"kieu": "khoang", "nguyen_van": "ngay 21/10", "ngay": {"kieu": "ngay_ten", "nguyen_van": "ngay 21/10", "ngay_nguyen_van": "21"}}, "ngay 21/10")
_giu_v3("v3: trong_ngay + ca_nguyen_van loai 1 -> giu trong_ngay, ky = hom nay",
        "san luong ca 2 sang gio",
        {"kieu": "trong_ngay", "nguyen_van": "sang gio", "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ca", "ket_thuc": "bay_gio", "ca_nguyen_van": "ca 2"},
        "sang gio", "trong_ngay", ("2026-11-17", "2026-11-17"))
_giu_v3("v3 en: ky_lich + ca_nguyen_van loai 1 -> giu, ky = last month",
        "defects in shift 2 last month",
        {"kieu": "ky_lich", "nguyen_van": "last month", "don_vi": "thang", "vi_tri": "truoc", "ca_nguyen_van": "shift 2"},
        "last month", "ky_lich", ("2026-10-01", "2026-10-31"))
_giu_v3("v3 ko: gan_day + ca_nguyen_van loai 1 -> giu, ky = 3 ngay toi hom nay",
        "\uad50\ub300 2 3\uc77c \uc804 \ubd88\ub7c9",
        {"kieu": "gan_day", "nguyen_van": "3\uc77c \uc804", "don_vi": "ngay", "so_nguyen_van": "3\uc77c", "ca_nguyen_van": "\uad50\ub300 2"},
        "3\uc77c \uc804", "gan_day", ("2026-11-15", "2026-11-17"))
_hoi_lai_v3("v3 en: ky_lich + ngay=ngay_ten loai 2 -> HoiLai",
            "output on 21/10 last month",
            {"kieu": "ky_lich", "nguyen_van": "last month", "don_vi": "thang", "vi_tri": "truoc",
             "ngay": {"kieu": "ngay_ten", "nguyen_van": "on 21/10", "ngay_nguyen_van": "21", "thang_nguyen_van": "10"}}, "last month")
_hoi_lai_v3("v3 ko: ky_lich + ngay=ngay_ten loai 2 -> HoiLai",
            "10\uc6d4 21\uc77c \uc9c0\ub09c\ub2ec \ubd88\ub7c9",
            {"kieu": "ky_lich", "nguyen_van": "\uc9c0\ub09c\ub2ec", "don_vi": "thang", "vi_tri": "truoc",
             "ngay": {"kieu": "ngay_ten", "nguyen_van": "10\uc6d4 21\uc77c", "ngay_nguyen_van": "21\uc77c", "thang_nguyen_van": "10\uc6d4"}}, "\uc9c0\ub09c\ub2ec")
r = _kk_v2("san luong ca 2", {"kieu": "khoang", "nguyen_van": "ca 2", "ca_nguyen_van": "ca 2"}, "ca 2")
_fr_khoang = r.get("thoi_gian") if r else None
_moc_khoang = _kt_v3.doi_moc(_fr_khoang, _HN_V3, _BG_V3, "san_xuat") if isinstance(_fr_khoang, dict) else None
check("v3: khoang thieu tu/den sau khi bo loai 1 -> doi_moc HoiLai khoang_la (duong san co)",
      isinstance(_fr_khoang, dict) and _fr_khoang.get("kieu") == "khoang"
      and isinstance(_moc_khoang, _kt_v3.HoiLai) and str(_moc_khoang) == "khoang_la",
      (_fr_khoang, _moc_khoang))
r = _kk_v2("san luong ca 2 hom qua", {"kieu": "ca", "nguyen_van": "ca 2 hom qua", "ca_nguyen_van": "ca 2", "ngay": {"vi_tri": "truoc"}}, "ca 2 hom qua")
check("v2: GIU ca + ca_nguyen_van", r is not None and r.get("thoi_gian", {}).get("kieu") == "ca", r)
r = _kk_v2("loi ngay 21/10", {"kieu": "ngay_ten", "nguyen_van": "ngay 21/10", "ngay_nguyen_van": "21", "thang_nguyen_van": "10"}, "ngay 21/10")
check("v2: GIU ngay_ten + ngay/thang_nguyen_van", r is not None and r.get("thoi_gian", {}).get("kieu") == "ngay_ten", r)

# ---------------------------------------------------------------- G2v2: bat + tang 2 (stub dung hop dong)
import datetime as _dt
import types as _types


class _HoiLaiV2(Exception):
    pass


def _doi_moc_v2(tg, hom_nay, bay_gio, loai_so, lich=None):
    if not isinstance(bay_gio, _dt.datetime) or loai_so not in ("san_xuat", "kho", "mua_hang", "ke_hoach"):
        return _HoiLaiV2("tham_so_khong_hop_le")
    ngay = hom_nay.isoformat() if hasattr(hom_nay, "isoformat") else str(hom_nay)
    return {"from": ngay, "to": ngay}


_stub = _types.ModuleType("app.planner.kieu_thoi_gian")
_stub.doi_moc = _doi_moc_v2
sys.modules["app.planner.kieu_thoi_gian"] = _stub
dat("bong", "bat")
ts._khung_luot.set({"thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "sang gio", "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ca", "ket_thuc": "bay_gio"}})
_t = ts.tool_by_name("san_luong")
_plan = {"kind": "data", "tool": "san_luong", "entity": _t["entity"], "args": {}}
_ra = ts.reconcile_with_text(_plan, "san luong sang gio", {})["args"]
_hn = gio_vn.hom_nay().isoformat()
check("v2: bat + tang 2 cho moc ngay hom nay", (_ra.get("from"), _ra.get("to")) == (_hn, _hn), _ra)
check("v2: bat + tang 2 ghi dem dung_moc", ts.DEM_THOI_GIAN_BAT.get("dung_moc", 0) >= 1, ts.DEM_THOI_GIAN_BAT)
_truoc = ts.DEM_THOI_GIAN_BAT.get("thieu_loai_so", 0)
_plan2 = {"kind": "data", "tool": "hoi_sau", "entity": "root_cause", "args": {}}
ts._khung_luot.set({"thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "sang gio", "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ca", "ket_thuc": "bay_gio"}})
ts.reconcile_with_text(_plan2, "san luong sang gio", {})
check("v2: bat thieu loai_so -> ghi dem", ts.DEM_THOI_GIAN_BAT.get("thieu_loai_so", 0) > _truoc, ts.DEM_THOI_GIAN_BAT)
del sys.modules["app.planner.kieu_thoi_gian"]

# ---------------------------------------------------------------- bat + module that (tang 2)
# Khung gan_day 3 thang: moc tang 2 (tu 3 thang truoc den hom nay) khac han
# duong cu time_expressions cho cau "loi thang truoc" (thang truoc tron thang).
dat("bong", "bat")
from app.planner import kieu_thoi_gian as _kt_that
_tg_that = {"kieu": "gan_day", "nguyen_van": "3 thang gan day", "don_vi": "thang", "so_nguyen_van": "3 thang"}
ts._khung_luot.set({"thoi_gian": _tg_that})
_tt = ts.tool_by_name("san_luong")
_pl = {"kind": "data", "tool": "san_luong", "entity": _tt["entity"], "args": {}}
_dem_truoc = ts.DEM_THOI_GIAN_BAT.get("dung_moc", 0)
_ra_that = ts.reconcile_with_text(_pl, CAU, {})["args"]
_bg_that = gio_vn.bay_gio()
_moc_that = _kt_that.doi_moc(_tg_that, _bg_that.date(), _bg_that, "san_xuat")
_cu_that = time_expressions.find(CAU)
check("bat + module that: dung moc tang 2", isinstance(_moc_that, dict) and (_ra_that.get("from"), _ra_that.get("to")) == (_moc_that["from"], _moc_that["to"]) and ts.DEM_THOI_GIAN_BAT.get("dung_moc", 0) > _dem_truoc, _ra_that)
check("bat + module that: khac duong cu", (_ra_that.get("from"), _ra_that.get("to")) != (_cu_that["from"], _cu_that["to"]), (_ra_that, _cu_that))

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))  # result line for run_all (_SCORE_RES)
sys.exit(1 if fails else 0)
