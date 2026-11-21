"""B80 — khoa loc deny-by-default: state/order khong con trung lap; phan trang chi trung lap khi trang dau + trang du.
Cung kiem phan con lai B65-3d (= NEN cua B65-3b): b1 cau noi giu "nguong anh dat", b2 "sep bao target" khong luu,
b3 chi_so_cua_cot khong phan biet hoa/thuong. Chay: python tests/test_b80.py (tu Backend). 0 Groq / MES / DB."""
import copy
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-b80", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
       "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b80:x@127.0.0.1:1/khong_co"}
for _k, _v in ENV.items():
    os.environ.setdefault(_k, _v)

import app.app as A  # noqa: E402
from app.ai import nguong_gia_dinh as NG  # noqa: E402
from app.ai import nhan_dinh as N  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import chi_so as CS  # noqa: E402

# E881B: fixed clock (same pattern as tests/test_32r_acceptance.py:123).
# The plan cases below ask for September, but with no frame reconcile drops
# the period and the engine defaults to the current month-to-date, which the
# open-period cut then trims at the working day (before 06:00 VN the working
# day is yesterday, so the cut marker _open_period_cut appears and the
# narrow-filter check fails). Pinning the shared clock after 06:00 keeps the
# working day equal to the calendar day, so no cut happens.
VN = timezone(timedelta(hours=7))
PINNED_NOW = datetime(2026, 11, 20, 10, 30, tzinfo=VN)


class Clock:
    """Fixed clock through the single shared source (gio_vn.bay_gio)."""

    real = gio_vn.bay_gio
    now = PINNED_NOW

    @classmethod
    def on(cls, now=PINNED_NOW):
        cls.now = now
        gio_vn.bay_gio = lambda n=None: cls.now if n is None else cls.real(n)

    @classmethod
    def off(cls):
        gio_vn.bay_gio = cls.real


Clock.on()

fails = 0
n_ca = 0
BASE = {"factoryCode": "FAC01", "from": "2026-09-01", "to": "2026-09-30"}


def check(ten, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", ten, "->", repr(got)[:200])


def hep(**kw):
    return A._khoa_loc_hep(dict(BASE, **kw))


def a_cases():
    # state / order: co gia tri la bo loc that
    for k, v in (("state", "CLOSED"), ("state", 3), ("order", "PO-2026-0001"), ("order", "12345")):
        check("A %s=%r -> thu hep" % (k, v), hep(**{k: v}) == [k], hep(**{k: v}))
    for k in ("state", "order"):
        for v in ("", None, [], "  "):
            check("A %s=%r rong -> khong thu hep" % (k, v), hep(**{k: v}) == [], hep(**{k: v}))
    # trang dau + trang du -> trung lap
    for loc in ({"page": 0}, {"page": 1}, {"page": "0"}, {"page": ""}, {"page": None}, {"pageNumber": 0},
                {"pageNumber": "1"}, {"offset": 0}, {"offset": ""}, {"offset": None}, {"offset": "0"},
                {"size": 1000, "page": 0}, {"pageSize": 1000, "pageNumber": 0}, {"size": 5000, "pageSize": 5000},
                {"limit": 1000}, {"limit": None, "size": ""}):
        check("A %r -> van so (trung lap)" % (loc,), hep(**loc) == [], hep(**loc))
    # trang sau / thu nho -> bang mot phan
    for loc in ({"page": 2}, {"page": "3"}, {"pageNumber": 5}, {"page": -1}, {"page": "x"}, {"offset": 500},
                {"offset": "10"}, {"limit": 10}, {"limit": 50}, {"size": 10}, {"pageSize": 999}, {"limit": 0},
                {"size": "abc"}, {"limit": True}, {"page": 1, "limit": 10}):
        kq = hep(**loc)
        check("A %r -> thu hep" % (loc,), len(kq) >= 1 and set(kq) <= set(loc), kq)
    # plan that dung offline (san luong / OEE / loi TMS thang 9): filters khong mang khoa phan trang/state -> van so
    from app.planner import tool_selector as TS
    from app.planner.decision_engine import DecisionEngine
    for ent, tool, txt in (("production", "san_luong", "sản lượng TMS tháng 9"), ("oee", "oee", "OEE TMS tháng 9"),
                           ("defect", "loi", "lỗi TMS tháng 9")):
        plan = {"kind": "data", "tool": tool, "entity": ent,
                "args": {"factory": "TMS", "group_by": ["line"], "from": "2026-09-01", "to": "2026-09-30"}}
        plan = TS.reconcile_with_text(plan, txt, {})
        ep = DecisionEngine().decide(copy.deepcopy(TS.to_semantic_plan(plan, txt)))
        check("A plan that %s: filters van trung lap" % ent, A._khoa_loc_hep(ep.get("filters")) == [], ep.get("filters"))
    # fixed_params cua moi template phan trang (pageSize/size 1000|5000, page 0) phai trung lap
    import yaml
    with open(os.path.join(os.path.dirname(__file__), "..", "app", "config", "templates.yaml"), encoding="utf-8") as f:
        tpl = yaml.safe_load(f)
    dem = 0
    for t in (tpl.get("templates") if isinstance(tpl, dict) and "templates" in tpl else tpl) or []:
        fp = t.get("fixed_params") if isinstance(t, dict) else None
        if isinstance(fp, dict) and any(k in fp for k in ("page", "size", "pageSize", "pageNumber")):
            dem += 1
            check("A template %s fixed_params phan trang -> trung lap" % t.get("id"), A._khoa_loc_hep(fp) == [], fp)
    check("A co template phan trang de kiem", dem >= 3, dem)


def b_cases():
    # b3: casefold
    for c in ("oee", "OEE", "Oee", " oee "):
        check("b3 chi_so_cua_cot(%r)" % c, CS.chi_so_cua_cot(c) == CS.chi_so_cua_cot("oee") != None, CS.chi_so_cua_cot(c))  # noqa: E711
    check("b3 cot la -> None", CS.chi_so_cua_cot("zzz_la") is None)
    check("b3 rong -> None", CS.chi_so_cua_cot("") is None and CS.chi_so_cua_cot(None) is None)
    for c in list(CS._COT_SO)[:30]:
        check("b3 %s hoa/thuong cung chi so" % c, CS.chi_so_cua_cot(c.upper()) in (CS.chi_so_cua_cot(c), None)
              and CS.chi_so_cua_cot(c.lower()) in (CS.chi_so_cua_cot(c), None), c)
    # b2: ke lai -> khong luu ; lenh dat -> luu
    def luu(cau):
        l = NG.phan_tich(cau)
        return bool(l and l.get("loai") == "dat" and not A._la_loi_ke_lai(cau, NG._chuan))
    for c in ("sếp bảo target OEE 90%", "Sếp bảo target OEE là 90%", "giám đốc nói target OEE 90%",
              "sep bao target OEE 90%", "trưởng phòng yêu cầu target OEE 90%"):
        check("b2 %r -> KHONG luu" % c, not luu(c))
    for c in ("đặt ngưỡng OEE 90%", "đặt target OEE 90%", "target OEE 90%", "sếp bảo đặt target OEE 90%",
              "anh muốn đặt target OEE 90%", "anh đặt target OEE 90%", "Sếp bảo, đặt target OEE 90%"):
        check("b2 %r -> van luu" % c, luu(c))
    src = open(os.path.join(os.path.dirname(__file__), "..", "app", "app.py"), encoding="utf-8").read()
    check("b2 noi vao luong tach lenh", "_la_loi_ke_lai(user_input, _ngd._chuan)" in src)
    # b1: cau noi ("the con TMS thang 8") giu nguong da dat: contextvar dat moi luot truoc moi nhan dinh
    R = [{"lineCode": "ARMC", "plan_qty": 1000, "actual_qty": 790, "defect_qty": 0, "work_minutes": 1980,
          "loss_minutes": 0, "operating_minutes": 1980, "ideal_minutes": 526.7, "oa_pct": 100.0, "op_pct": 26.6,
          "oq_pct": 100.0, "oee_pct": 26.6}]
    N.dat_nguong_luot({"oee": {"min": 90}})
    nd = N.nhan_dinh(copy.deepcopy(R), "oee", ky=("2026-08-01", "2026-08-31"), nha_may="FAC01", nguong={})
    check("b1 cau noi TMS thang 8: co 'nguong anh dat'", "ngưỡng anh đặt" in N.van_ban(nd, True), N.van_ban(nd, True)[:200])
    check("b1 en", "the threshold you set" in N.van_ban(nd, False))
    N.dat_nguong_luot(None)
    nd = N.nhan_dinh(copy.deepcopy(R), "oee", ky=("2026-08-01", "2026-08-31"), nha_may="FAC01", nguong={})
    check("b1 khong nguong dat -> khong noi 'nguong anh dat'", "ngưỡng anh đặt" not in N.van_ban(nd, True))
    check("b1 app dat nguong luot cho MOI luot (khong chi luot lenh)",
          src.find("_nd_ng.dat_nguong_luot(_gd_cu)") != -1
          and src.find("_nd_ng.dat_nguong_luot(_gd_cu)") < src.find("_lenh_ng = _ngd.phan_tich(user_input)"))


a_cases()
b_cases()

# ---- dot bien: hoan nguyen phai lam a_cases do
_f0 = fails
_goc = (A._KHOA_TRUNG_LAP, A._phan_trang_hep)
dot = 0
for ten, ap in (("state tro lai trung lap", lambda: setattr(A, "_KHOA_TRUNG_LAP", A._KHOA_TRUNG_LAP | {"state", "order"})),
                ("page bat ky trung lap", lambda: setattr(A, "_phan_trang_hep", lambda kl, v: False))):
    sv_f, sv_n = fails, n_ca
    ap()
    import contextlib
    with contextlib.redirect_stdout(io.StringIO()):
        a_cases()
    do = fails - sv_f
    fails, n_ca = sv_f, sv_n  # loi cua dot bien khong tinh vao ket qua that
    A._KHOA_TRUNG_LAP, A._phan_trang_hep = _goc
    check("DOT BIEN '%s' phai lam test do" % ten, do > 0, do)
check("sau hoan nguyen: van xanh", (a_cases(), fails)[1] == _f0)

Clock.off()
print("DAT — 0 loi / %d ca" % n_ca if not fails else "HONG — %d loi / %d ca" % (fails, n_ca))
sys.exit(1 if fails else 0)
