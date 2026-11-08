# -*- coding: utf-8 -*-
"""B64-2 tester — ca co tinh lam hong, TINH TAY (dap an viet tay, khong lay ham de so voi chinh no). 0 Groq / 0 MES / 0 DB.

  (1) GIA DONG HO THAT: thay datetime.datetime bang lop gia TRUOC khi import app -> moi cach lay gio (gio_vn.bay_gio,
      datetime.now(tz), from-import) deu bi bat. Chay ham THAT: tks._bay_gio/_thang_kiem, khoa cache tra_kho_llm
      (sinh_va_chay), dw_reader.calendar_month_closed, mes_api_adapter._defect_from_dw/_po_from_dw,
      oee_service._load_dw/_load_dw_oee, app.py /analyze (cau 'so lieu den ngay nao'), mes_tunnel.kiem_mot_vong,
      response_blocks._fetched_at_vn, views_service._local_ts. Moc: 21:19 UTC (04:19 VN hom sau), 16:59/17:00 UTC,
      31/12 17:00 UTC, 29/02/2028.
  (2) SO CU/MOI: git worktree 493e6ae trong mkdtemp; cung driver, env lech gio = 7 (nhu prod): ket qua TRUNG 100%.
      Env khong dat: ban moi van ra ngay VN (bang tay); planner/admin so voi cong thuc cu viet lai.
  (3) grep Backend/app tim cho lay gio con sot ngoai bang GIU (dem theo file + dong), kiem ly do tung muc.
  (4) import rieng tung module da sua trong tien trinh moi (ke ca app.mes_tunnel).
Chay: python tests/test_b64_2_tester.py (tu thu muc Backend)."""
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REPO_ROOT = os.path.abspath(os.path.join(BACKEND, ".."))
BASE_COMMIT = "493e6ae"
fails = total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ------------------------------------------------------------------ driver chay trong tien trinh rieng
DRIVER = r'''
import sys, os, json, asyncio, datetime as D, io
back, moc_json = sys.argv[1], json.loads(sys.argv[2])
sys.path.insert(0, back)
REAL = D.datetime


class _M(type):
    def __instancecheck__(cls, o):
        return isinstance(o, REAL)

    def __subclasscheck__(cls, s):
        return issubclass(s, REAL)


class Fake(REAL, metaclass=_M):
    NOW = None  # REAL co mui gio UTC

    @classmethod
    def now(cls, tz=None):
        b = Fake.NOW
        if tz is None:
            return b.replace(tzinfo=None)  # may chay UTC
        return b.astimezone(tz)

    @classmethod
    def utcnow(cls):
        return Fake.NOW.replace(tzinfo=None)


D.datetime = Fake
KEY = "khoa-b64-2"
os.environ.update({"BACKEND": "groq", "API_KEYS": KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
                   "PORT": "8000", "REDIS_ENABLED": "false", "DW_READ_ENABLED": "true",
                   "DW_READ_DSN": "postgresql://sun_reader@127.0.0.1:1/x", "DW_READER_PASSWORD": "Pw!x1",
                   "MES_FACTORY_BASE_URLS": json.dumps({"FAC01": "http://127.0.0.1:9", "DJVN1": "http://127.0.0.1:9"}),
                   "EXTERNAL_API_BASE_URL": "http://127.0.0.1:9", "EXTERNAL_API_PREFIX": "/api/rest/v1",
                   "EXTERNAL_API_TOKEN": "t", "DATABASE_ENABLED": "false",
                   "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/x", "GROQ_API_KEY": ""})
out = {}


def rec(k, v):
    out[k] = v


def run(c):
    return asyncio.run(c)


from app.adapters import tra_kho_service as TKS, tra_kho_llm as TKL, dw_reader as DWR
from app.adapters import mes_api_adapter as MAA, oee_service as OEE, supply_service as SUP
from app.adapters import views_service as VS
from app import response_blocks as RB, mes_tunnel as MT, admin_api as ADM
from app.planner import planner as PL
from app.services import data_freshness as FR
from app.ai import groq_keys
from datetime import date

# --- mock kho / token
async def snap_far(f):
    return date(2100, 1, 1)
DWR.snapshot_date = snap_far


class Boom(Exception):
    pass


CAP = {}
class FakeSup:
    async def _dw_checked(self, *a, **k):
        CAP["reached"] = True
        return None
SUP.get_supply_service = lambda: FakeSup()

TKL._khoa_cache = lambda cau, factory, hom_nay, tu, den: (_ for _ in ()).throw(_Cap(hom_nay))
class _Cap(Exception):
    pass
groq_keys.has_keys = lambda: True

# --- app.py: giong test_b58_do_moi
from fastapi.testclient import TestClient
from app import app as appmod, history
from app.ai import llm_router
class Ctx:
    async def get_or_create_conversation(self, **kw): return None
    async def save_message(self, **kw): return None
    async def get_context(self, s): return {}
    async def update_context(self, *a, **kw): return None
    async def merge_context_with_request(self, s, r): return r
    async def extract_and_save_context(self, *a, **kw): return None
async def fake_record(**kw): return None
appmod.context_manager = Ctx()
history.record_exchange = fake_record
llm_router.route_llm = lambda *a, **k: "x"
NOWS = []
async def fake_answer(facs, locale, now, unknown=None):
    NOWS.append(now)
    return "ok"
FR.answer = fake_answer
client = TestClient(appmod.app, raise_server_exceptions=False)

PLAN_D = {"template_id": "quality.process_defect.raw", "action": "statistic", "group_by": ["line"],
          "filters": {"factoryCode": "FAC01"}}
PLAN_P = {"template_id": "prod.stat.line", "action": "statistic", "group_by": ["line"],
          "filters": {"factoryCode": "FAC01"}}
PLAN_O = {"filters": {"factoryCode": "FAC01"}}
PERIODS = [("2026-09-01", "2026-09-30"), ("2026-12-01", "2026-12-31"), ("2028-02-01", "2028-02-29"),
           ("2026-10-01", "2026-10-31"), ("2027-02-01", "2027-02-28")]
MONTHS = ["2026-09", "2026-10", "2026-12", "2027-02", "2028-02"]

maa = MAA.ApiDataAdapter.__new__(MAA.ApiDataAdapter)
oee = OEE.OeeService.__new__(OEE.OeeService)

for m in moc_json:
    Fake.NOW = REAL.fromisoformat(m.replace("Z", "+00:00"))
    p = "|" + m
    rec("tks_bay_gio" + p, TKS._bay_gio().isoformat())
    rec("tks_thang_kiem" + p, TKS._thang_kiem({}))
    rec("tks_thang_kiem_ky" + p, TKS._thang_kiem({"to": "2026-08-31"}))
    # khoa cache
    try:
        run(TKL.sinh_va_chay("doanh so thang 9", "FAC01", "2026-09", "2026-09-01", "2026-09-30"))
        rec("tkl_hom_nay" + p, "KHONG BAT DUOC")
    except _Cap as e:
        rec("tkl_hom_nay" + p, e.args[0])
    # thang dong theo kho (snapshot xa) -> chi phu thuoc dong ho
    for mo in MONTHS:
        rec("dw_month_closed_%s%s" % (mo, p), run(DWR.calendar_month_closed("FAC01", mo)))
        y, mm = int(mo[:4]), int(mo[5:])
        last = (date(y + (mm == 12), mm % 12 + 1, 1) - D.timedelta(days=1))
        r = run(DWR.calendar_range_closed("FAC01", date(y, mm, 1), last))
        rec("dw_range_closed_%s%s" % (mo, p), r is not None)
    # 4 ham tu kho cua adapter/oee: toi _dw_checked chua?
    for f, t in PERIODS:
        for ten, call in (
            ("maa_defect", lambda: maa._defect_from_dw(PLAN_D, {"from": f, "to": t})),
            ("maa_po", lambda: maa._po_from_dw(PLAN_P, {"from": f, "to": t})),
            ("oee_loss", lambda: oee._load_dw(PLAN_O, "FAC01", f, t, "loss_line", ["line"])),
            ("oee_oee", lambda: oee._load_dw_oee(PLAN_O, "FAC01", f, t, ["line"])),
        ):
            CAP.clear()
            try:
                run(call())
            except Exception as e:
                CAP["exc"] = type(e).__name__
            rec("%s_%s%s" % (ten, f[:7], p), bool(CAP.get("reached")) if "exc" not in CAP else "EXC:" + CAP["exc"])
    # app.py
    NOWS.clear()
    r = client.post("/analyze", json={"input": "Số liệu đến ngày nào?", "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": "b64"}},
                    headers={"Authorization": "Bearer " + KEY})
    rec("app_now" + p, NOWS[0].astimezone(D.timezone(D.timedelta(hours=7))).isoformat() if NOWS else "KHONG GOI (%s)" % r.status_code)
    # mes_tunnel
    MT._trang_thai.clear()
    MT.doc_cau_hinh = lambda: {"FAC01": ("127.0.0.1", 1)}
    async def mo_thu(h, pt, timeout=1): return True
    MT.mo_thu = mo_thu
    run(MT.kiem_mot_vong())
    rec("tunnel_tu_luc" + p, [v["tu_luc"].isoformat() for v in MT._trang_thai.values()])
    # ham thuan theo dau vao
    for ts in (0, 1, 1700000000, 1767225600, 1767286800, 4102444800, -1, 1e18, float("nan"), True, None, "x", 0.5):
        try:
            rec("rb_fetched_%r%s" % (ts, p), RB._fetched_at_vn(ts))
        except Exception as e:
            rec("rb_fetched_%r%s" % (ts, p), "EXC:" + type(e).__name__)
    for v in ("2026-10-10T21:19:00Z", "2026-12-31T17:00:00Z", "2026-12-31T16:59:59Z", "", None, "xyz", "2028-02-29T17:00:00+00:00",
              "2026-10-10T23:59:00+07:00", "2026-10-10T21:19:00", "2026-10-10T21:19:00.999999Z", "0001-01-01T00:00:00Z",
              "9999-12-31T23:59:59Z"):
        try:
            rec("vs_local_%r%s" % (v, p), VS._local_ts(v))
        except Exception as e:
            rec("vs_local_%r%s" % (v, p), "EXC:" + type(e).__name__)

# planner / admin: ham moi neu co, khong thi cong thuc cu viet lai (env luc nay do ben goi dat)
def planner_ngay(s):
    if hasattr(PL, "_iso_sang_ngay_vn"):
        return PL._iso_sang_ngay_vn(s)
    try:
        iso = s[:-1] + "+00:00" if s.endswith("Z") else s
        d = REAL.fromisoformat(iso)
        if d.tzinfo is None:
            d = d.replace(tzinfo=D.timezone.utc)
        off_raw = os.getenv("APP_TZ_OFFSET_HOURS") or os.getenv("LOCAL_TZ_OFFSET_HOURS") or "0"
        return d.astimezone(D.timezone(D.timedelta(hours=int(str(off_raw).strip())))).date().isoformat()
    except Exception:
        return None


for s in ("2026-10-10T21:19:00Z", "2026-10-10T16:59:59Z", "2026-10-10T17:00:00Z", "2026-12-31T17:00:00Z",
          "2026-12-31T16:59:59Z", "2028-02-29T17:00:00Z", "2028-02-28T17:00:00Z", "2026-10-10T23:59:00+07:00",
          "2026-10-10T21:19:00", "2026-10-10T21:19:00.5+00:00", "2026-13-01T00:00:00Z", "T", "", "2026-10-10T21:19:00+14:00"):
    out["planner|" + s] = planner_ngay(s)


def admin_lohi(d):
    if hasattr(ADM, "_dau_ngay_vn_utc"):
        return ADM._dau_ngay_vn_utc(d).isoformat()
    return (REAL.combine(d, REAL.min.time()) - D.timedelta(hours=7)).isoformat()


for d in (date(2026, 10, 11), date(2026, 1, 1), date(2026, 12, 31), date(2027, 1, 1), date(2028, 2, 29), date(2028, 3, 1),
          ADM._NGAY_MIN, ADM._NGAY_MAX, ADM._NGAY_MAX + D.timedelta(days=1), date(2026, 3, 8)):
    try:
        out["admin|" + d.isoformat()] = admin_lohi(d)
    except Exception as e:
        out["admin|" + d.isoformat()] = "EXC:" + type(e).__name__
print("@@JSON@@" + json.dumps(out, sort_keys=True))
'''


def chay_driver(tree_backend, env_off, tmp, moc):
    env = {k: v for k, v in os.environ.items() if not k.endswith("TZ_OFFSET_HOURS")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["TZ"] = "UTC"
    if env_off is not None:
        for k in ("APP_TZ_OFFSET_HOURS", "LOCAL_TZ_OFFSET_HOURS", "MES_TZ_OFFSET_HOURS", "USAGE_TZ_OFFSET_HOURS"):
            env[k] = str(env_off)
    drv = os.path.join(tmp, "driver.py")
    with open(drv, "w", encoding="utf-8") as f:
        f.write(DRIVER)
    p = subprocess.run([sys.executable, drv, tree_backend, json.dumps(moc)], capture_output=True, text=True, timeout=300,
                       env=env, cwd=tmp)
    for line in p.stdout.splitlines():
        if line.startswith("@@JSON@@"):
            return json.loads(line[8:]), ""
    return None, (p.stderr or p.stdout)[-600:]


MOC = ["2026-10-10T21:19:00Z", "2026-10-10T16:59:00Z", "2026-10-10T17:00:00Z", "2026-09-30T16:59:00Z",
       "2026-09-30T17:00:00Z", "2026-12-31T16:59:00Z", "2026-12-31T17:00:00Z", "2028-02-28T17:00:00Z",
       "2028-02-29T16:59:00Z", "2028-02-29T17:00:00Z", "2027-02-28T16:59:00Z", "2027-02-28T17:00:00Z"]
# (moc UTC, gio VN iso) — TINH TAY: VN = UTC + 7
VN_TAY = {
    "2026-10-10T21:19:00Z": "2026-10-11T04:19:00+07:00",
    "2026-10-10T16:59:00Z": "2026-10-10T23:59:00+07:00",
    "2026-10-10T17:00:00Z": "2026-10-11T00:00:00+07:00",
    "2026-09-30T16:59:00Z": "2026-09-30T23:59:00+07:00",
    "2026-09-30T17:00:00Z": "2026-10-01T00:00:00+07:00",
    "2026-12-31T16:59:00Z": "2026-12-31T23:59:00+07:00",
    "2026-12-31T17:00:00Z": "2027-01-01T00:00:00+07:00",
    "2028-02-28T17:00:00Z": "2028-02-29T00:00:00+07:00",
    "2028-02-29T16:59:00Z": "2028-02-29T23:59:00+07:00",
    "2028-02-29T17:00:00Z": "2028-03-01T00:00:00+07:00",
    "2027-02-28T16:59:00Z": "2027-02-28T23:59:00+07:00",
    "2027-02-28T17:00:00Z": "2027-03-01T00:00:00+07:00",
}
# thang kiem (YYYY-MM cua gio VN) — tay
THANG_TAY = {m: v[:7] for m, v in VN_TAY.items()}
# (moc, ky 'YYYY-MM') -> da toi _dw_checked chua = thang da qua het theo gio VN — tay
REACH_TAY = {
    ("2026-09-30T16:59:00Z", "2026-09"): False, ("2026-09-30T17:00:00Z", "2026-09"): True,
    ("2026-12-31T16:59:00Z", "2026-12"): False, ("2026-12-31T17:00:00Z", "2026-12"): True,
    ("2028-02-29T16:59:00Z", "2028-02"): False, ("2028-02-29T17:00:00Z", "2028-02"): True,
    ("2027-02-28T16:59:00Z", "2027-02"): False, ("2027-02-28T17:00:00Z", "2027-02"): True,
    ("2026-10-10T21:19:00Z", "2026-09"): True, ("2026-10-10T21:19:00Z", "2026-10"): False,
    ("2026-10-10T17:00:00Z", "2026-10"): False, ("2026-10-10T16:59:00Z", "2026-09"): True,
    # 28/02/2028 17:00 UTC = 00:00 29/02 VN: nam nhuan, thang 2 CHUA het
    ("2028-02-28T17:00:00Z", "2028-02"): False,
}
UTC_Z = "+00:00"


def case_ham_that(kq):
    """(1) bang tay tren ban moi, moi ham THAT."""
    for m in MOC:
        p = "|" + m
        check("1 tks._bay_gio %s -> %s (thay %s)" % (m, VN_TAY[m], kq.get("tks_bay_gio" + p)), kq.get("tks_bay_gio" + p) == VN_TAY[m])
        check("1 tks._thang_kiem %s -> %s (thay %s)" % (m, THANG_TAY[m], kq.get("tks_thang_kiem" + p)),
              kq.get("tks_thang_kiem" + p) == THANG_TAY[m])
        check("1 tks._thang_kiem co ky giu ky (%s)" % m, kq.get("tks_thang_kiem_ky" + p) == "2026-08")
        check("1 khoa cache tra_kho_llm %s -> ngay VN %s (thay %s)" % (m, VN_TAY[m][:10], kq.get("tkl_hom_nay" + p)),
              kq.get("tkl_hom_nay" + p) == VN_TAY[m][:10])
        check("1 app.py /analyze now %s -> %s (thay %s)" % (m, VN_TAY[m], kq.get("app_now" + p)), kq.get("app_now" + p) == VN_TAY[m])
        check("1 mes_tunnel tu_luc %s -> %s (thay %s)" % (m, VN_TAY[m], kq.get("tunnel_tu_luc" + p)),
              kq.get("tunnel_tu_luc" + p) == [VN_TAY[m]])
        # calendar_month_closed: thang M dong <=> ngay VN >= ngay 1 thang M+1 (kho xa)
        for mo in ("2026-09", "2026-10", "2026-12", "2027-02", "2028-02"):
            y, mm = int(mo[:4]), int(mo[5:])
            nxt = "%04d-%02d-01" % (y + (mm == 12), mm % 12 + 1)
            mong = VN_TAY[m][:10] >= nxt
            for ten in ("dw_month_closed", "dw_range_closed"):
                check("1 %s %s tai %s -> %s (thay %s)" % (ten, mo, m, mong, kq.get("%s_%s%s" % (ten, mo, p))),
                      kq.get("%s_%s%s" % (ten, mo, p)) is mong)
    for (m, mo), mong in REACH_TAY.items():
        for ten in ("maa_defect", "maa_po", "oee_loss", "oee_oee"):
            k = "%s_%s|%s" % (ten, mo, m)
            check("1 %s ky %s tai %s toi _dw_checked=%s (thay %s)" % (ten, mo, m, mong, kq.get(k)), kq.get(k) is mong)
    # ham thuan: hand
    p = "|2026-10-10T21:19:00Z"
    check("1 RB._fetched_at_vn(0) -> None (ts <= 0 la khong co)", kq["rb_fetched_0" + p] is None)
    check("1 RB._fetched_at_vn(1) = 07:00:01 01/01/1970", kq["rb_fetched_1" + p] == "1970-01-01T07:00:01+07:00")
    check("1 RB._fetched_at_vn(1700000000) = 05:13:20 15/11/2023 VN", kq["rb_fetched_1700000000" + p] == "2023-11-15T05:13:20+07:00")
    check("1 RB._fetched_at_vn(1767225600) = 07:00 01/01/2026", kq["rb_fetched_1767225600" + p] == "2026-01-01T07:00:00+07:00")
    check("1 RB._fetched_at_vn(1767286800) = 00:00 02/01/2026 (31/12 17:00 UTC ranh nam)",
          kq["rb_fetched_1767286800" + p] == "2026-01-02T00:00:00+07:00")
    for bad in ("-1", "1e+18", "nan", "True", "None", "'x'"):
        check("1 RB._fetched_at_vn(%s) -> None, khong nem loi (%r)" % (bad, kq.get("rb_fetched_%s%s" % (bad, p))),
              kq.get("rb_fetched_%s%s" % (bad, p)) is None)
    check("1 RB._fetched_at_vn(0.5) khong nem loi", str(kq["rb_fetched_0.5" + p]).startswith("1970-01-01T07:00:00"))
    check("1 RB._fetched_at_vn(4102444800)=2100-01-01T07:00", kq["rb_fetched_4102444800" + p] == "2100-01-01T07:00:00+07:00")
    L = lambda v: kq["vs_local_%r%s" % (v, p)]
    check("1 views._local_ts 21:19Z -> 04:19 VN hom sau", L("2026-10-10T21:19:00Z") == "2026-10-11T04:19:00+07:00")
    check("1 views._local_ts 31/12 17:00Z -> 01/01 00:00", L("2026-12-31T17:00:00Z") == "2027-01-01T00:00:00+07:00")
    check("1 views._local_ts 16:59:59Z giu ngay 31/12", L("2026-12-31T16:59:59Z") == "2026-12-31T23:59:59+07:00")
    check("1 views._local_ts 29/02/2028 17:00Z", L("2028-02-29T17:00:00+00:00") == "2028-03-01T00:00:00+07:00")
    check("1 views._local_ts +07 giu nguyen", L("2026-10-10T23:59:00+07:00") == "2026-10-10T23:59:00+07:00")
    check("1 views._local_ts khong mui gio = UTC", L("2026-10-10T21:19:00") == "2026-10-11T04:19:00+07:00")
    check("1 views._local_ts bo micro", L("2026-10-10T21:19:00.999999Z") == "2026-10-11T04:19:00+07:00")
    check("1 views._local_ts rong/None -> None", L("") is None and L(None) is None)
    check("1 views._local_ts chuoi hong tra nguyen chuoi", L("xyz") == "xyz")
    check("1 views._local_ts 9999-12-31 khong lam sap (%r)" % L("9999-12-31T23:59:59Z"),
          str(L("9999-12-31T23:59:59Z")).startswith(("EXC:", "9999")))
    # planner (env = 7 hay khong dat: ban moi luon ra ngay VN)
    for s, mong in (("2026-10-10T21:19:00Z", "2026-10-11"), ("2026-10-10T16:59:59Z", "2026-10-10"),
                    ("2026-10-10T17:00:00Z", "2026-10-11"), ("2026-12-31T17:00:00Z", "2027-01-01"),
                    ("2026-12-31T16:59:59Z", "2026-12-31"), ("2028-02-29T17:00:00Z", "2028-03-01"),
                    ("2028-02-28T17:00:00Z", "2028-02-29"), ("2026-10-10T23:59:00+07:00", "2026-10-10"),
                    ("2026-10-10T21:19:00", "2026-10-11"), ("2026-10-10T21:19:00.5+00:00", "2026-10-11"),
                    ("2026-13-01T00:00:00Z", None), ("T", None), ("", None),
                    ("2026-10-10T21:19:00+14:00", "2026-10-10")):
        check("1 planner %r -> %r (thay %r)" % (s, mong, kq.get("planner|" + s)), kq.get("planner|" + s) == mong)
    # admin: 00:00 VN ngay D = D-1 17:00 UTC
    for d, mong in (("2026-10-11", "2026-10-10T17:00:00"), ("2026-01-01", "2025-12-31T17:00:00"),
                    ("2026-12-31", "2026-12-30T17:00:00"), ("2027-01-01", "2026-12-31T17:00:00"),
                    ("2028-02-29", "2028-02-28T17:00:00"), ("2028-03-01", "2028-02-29T17:00:00"),
                    ("0001-01-02", "0001-01-01T17:00:00"), ("9999-12-30", "9999-12-29T17:00:00"),
                    ("9999-12-31", "9999-12-30T17:00:00"), ("2026-03-08", "2026-03-07T17:00:00")):
        check("1 admin lo(%s) -> %s (thay %s)" % (d, mong, kq.get("admin|" + d)), kq.get("admin|" + d) == mong)


def case_so_cu_moi():
    tmp = tempfile.mkdtemp(prefix="b64_2_tester_")
    cu_dir = os.path.join(tmp, "cu")
    added = False
    try:
        r = subprocess.run(["git", "-C", REPO_ROOT, "worktree", "add", "--detach", cu_dir, BASE_COMMIT],
                           capture_output=True, text=True)
        if r.returncode != 0:
            check("git worktree add %s: %s" % (BASE_COMMIT, r.stderr[:200]), False)
            return
        added = True
        moi7, e1 = chay_driver(BACKEND, 7, tmp, MOC)
        cu7, e2 = chay_driver(os.path.join(cu_dir, "Backend"), 7, tmp, MOC)
        moi_n, e3 = chay_driver(BACKEND, None, tmp, MOC)
        cu_n, e4 = chay_driver(os.path.join(cu_dir, "Backend"), None, tmp, MOC)
        check("driver ban moi env=7 chay duoc: %s" % e1, moi7 is not None)
        check("driver ban cu env=7 chay duoc: %s" % e2, cu7 is not None)
        check("driver ban moi env khong dat chay duoc: %s" % e3, moi_n is not None)
        check("driver ban cu env khong dat chay duoc: %s" % e4, cu_n is not None)
        if None in (moi7, cu7, moi_n):
            return
        case_ham_that(moi7)
        case_ham_that(moi_n)  # khong dat env: van ra dung bang tay
        # env=7: trung 100% voi ban cu (tru khoa khong co o ban cu = khong co)
        khac = [k for k in sorted(set(moi7) | set(cu7)) if moi7.get(k) != cu7.get(k)]
        check("so cu/moi env=7: %d khoa, khac %d: %s" % (len(moi7), len(khac),
              "; ".join("%s cu=%r moi=%r" % (k, cu7.get(k), moi7.get(k)) for k in khac[:6])), not khac and len(moi7) > 300)
        # env khong dat: ban cu SAI o planner (lech 0) — xac nhan loi cu that va ban moi da het; cac khoa khac van trung
        if cu_n is not None:
            khac2 = sorted(k for k in set(moi_n) | set(cu_n) if moi_n.get(k) != cu_n.get(k))
            ngoai = [k for k in khac2 if not k.startswith("planner|")]
            check("env khong dat: chi planner khac ban cu (ngoai le: %s)" % ngoai[:5], not ngoai)
            check("env khong dat: ban cu lech planner 21:19Z (xac nhan loi that), ban moi dung",
                  cu_n.get("planner|2026-10-10T21:19:00Z") == "2026-10-10" and moi_n.get("planner|2026-10-10T21:19:00Z") == "2026-10-11")
        # env sai (0) tren ban moi: khong doi ket qua
        moi0, e5 = chay_driver(BACKEND, 0, tmp, MOC)
        check("env=0 ban moi: ket qua giong env=7 (%s)" % e5, moi0 == moi7)
    finally:
        if added:
            subprocess.run(["git", "-C", REPO_ROOT, "worktree", "remove", "--force", cu_dir], capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------------ (3) grep
MAU = re.compile(r"timedelta\(hours=|TZ_OFFSET|\.now\(|\.utcnow\(|\.today\(|fromtimestamp\(|time\.(localtime|gmtime)\(|"
                 r"utcfromtimestamp|ZoneInfo|timezone\(timedelta")
# {file: (so cho, ly do, doan chung minh ly do trong dong/ngu canh)}
# KHOAN-NHOM-0811-V7: planner/context_manager.py 3 -> 2 — tuoi ngu canh doc
# tu gio_vn.bay_gio thay datetime.utcnow (phan S2 08/11 20:35).
GIU = {
    "history.py": 2, "planner/context_manager.py": 2, "ca_nhan.py": 1, "app.py": 1, "ra_soat.py": 2,
    "adapters/views_service.py": 1, "usage/meter.py": 4, "adapters/data_notes.py": 1, "response_blocks.py": 1,
    "dw/chup_api.py": 2, "dw/check_api.py": 0, "dw/job_dem.py": 6, "dw/drive_fetch.py": 4, "dw/load_eq.py": 4,
    "dw/load_raw.py": 5, "dw/gio_vn.py": 3, "dw/don_dep.py": 0,
    "planner/kieu_thoi_gian.py": 1,
}


def case_grep():
    app_dir = os.path.join(BACKEND, "app")
    dem, dong = {}, {}
    for root, _d, files in os.walk(app_dir):
        for fn in files:
            if not fn.endswith(".py"):
                continue
            path = os.path.join(root, fn)
            rel = os.path.relpath(path, app_dir).replace(os.sep, "/")
            with open(path, encoding="utf-8") as f:
                for i, line in enumerate(f, 1):
                    code = line.split("#", 1)[0]
                    if MAU.search(code):
                        dem[rel] = dem.get(rel, 0) + 1
                        dong.setdefault(rel, []).append((i, line.strip()))
    cho_phep = {k: v for k, v in GIU.items() if v}
    for k in sorted(set(dem) | set(cho_phep)):
        if k == "dw/gio_vn.py":
            continue  # nguon duy nhat
        check("grep %s: %d cho (GIU %d) %s" % (k, dem.get(k, 0), cho_phep.get(k, 0), dong.get(k, [])[:3]),
              dem.get(k, 0) == cho_phep.get(k, 0))

    def noidung(rel, n):
        return dong.get(rel, [(0, "")] * (n + 1))[n][1]
    # Ly do tung muc GIU: dong that su la gio UTC luu DB / do tuoi / cung dong ho may / ngay cuoc / doi moc co san
    for rel in ("history.py", "planner/context_manager.py", "ca_nhan.py"):
        check("GIU %s: moi cho la datetime.utcnow() (gio UTC luu cot DB naive / do tuoi)" % rel,
              all("utcnow()" in l for _i, l in dong.get(rel, [])))
    check("GIU app.py: chi _started_at utcnow (uptime/started_at UTC DB)", all("utcnow()" in l for _i, l in dong["app.py"]))
    check("GIU views_service :now(timezone.utc) so voi gio MES Z", "datetime.now(timezone.utc)" in noidung("adapters/views_service.py", 0))
    # kieu_thoi_gian: the only hit is a relative n-hour lookback subtracted from the caller-supplied anchor (bg), not a timezone
    check("GIU kieu_thoi_gian: every hit is a relative n-hour window (timedelta(hours=n), subtracted from bg), not a timezone",
          len(dong["planner/kieu_thoi_gian.py"]) == 1
          and all("timedelta(hours=n)" in l and "bg -" in l for _i, l in dong["planner/kieu_thoi_gian.py"]))
    for _i, l in dong["ra_soat.py"]:
        check("GIU ra_soat dong %r la cua so 24h hoac now(utc) so created_at" % l, "timedelta(hours=24)" in l or "timezone.utc" in l)
    check("GIU usage/meter: ngay cuoc theo USAGE_TZ_OFFSET_HOURS, con lai now(utc)",
          sum("USAGE_TZ_OFFSET_HOURS" in l for _i, l in dong["usage/meter.py"]) == 1
          and sum("timezone.utc" in l for _i, l in dong["usage/meter.py"]) == 3)
    for rel in ("adapters/data_notes.py", "response_blocks.py"):
        check("GIU %s: fromtimestamp(ts, VN) doi moc CO SAN sang VN (khong lay gio hien tai)" % rel,
              all("fromtimestamp(" in l and ("_TZ" in l or "gio_vn.VN" in l) for _i, l in dong[rel]))
    for rel in ("dw/chup_api.py",):
        check("GIU %s: now(utc)+'Z' va now(VN)" % rel, sum("timezone.utc" in l for _i, l in dong[rel]) == 1
              and sum("now(VN)" in l for _i, l in dong[rel]) == 1)
    # TRAP: moc 'bat dau' (job_dem._now, naive) so voi 'at' / 'finished_at' ghi boi load_raw/load_eq/drive_fetch (cung naive):
    # phai CUNG dong ho — doi mot ben sang VN la hong so sanh chuoi
    for rel in ("dw/load_raw.py", "dw/load_eq.py", "dw/drive_fetch.py"):
        check("GIU %s: moi dau thoi gian la datetime.now() KHONG mui gio (cung dong ho voi job_dem._now)" % rel,
              all(re.search(r"datetime\.now\(\)\.isoformat", l) or "TZ_OFFSET" in l for _i, l in dong[rel]))
    naive = {r: sum(1 for _i, l in dong[r] if "datetime.now()" in l) for r in ("dw/load_raw.py", "dw/load_eq.py", "dw/drive_fetch.py")}
    check("GIU ETL: so dau thoi gian naive load_raw 5 / load_eq 4 / drive_fetch 4 (%s)" % naive,
          naive == {"dw/load_raw.py": 5, "dw/load_eq.py": 4, "dw/drive_fetch.py": 4})
    jd = dong["dw/job_dem.py"]
    check("GIU job_dem: 2 now() naive (_now, run_id) + 3 now(VN) + 1 timedelta tuoi (%s)" % [l for _i, l in jd],
          sum("datetime.now()" in l for _i, l in jd) == 2 and sum("now(VN)" in l for _i, l in jd) == 3
          and sum("STALE_HOURS" in l for _i, l in jd) == 1)
    # khong con env cu trong code (ngoai meter)
    for rel in dem:
        if rel == "usage/meter.py":
            continue
        for _i, l in dong[rel]:
            check("khong con doc env lech gio cu o %s: %s" % (rel, l[:80]),
                  not re.search(r"(APP|LOCAL|MES)_TZ_OFFSET_HOURS", l))
    # Quet them: ten env o BAT KY dong nao, ke ca chuoi / f-string
    for root, _d, files in os.walk(app_dir):
        for fn in files:
            if fn.endswith(".py"):
                with open(os.path.join(root, fn), encoding="utf-8") as f:
                    for i, l in enumerate(f, 1):
                        if re.search(r"(APP|LOCAL|MES)_TZ_OFFSET_HOURS", l) and not l.lstrip().startswith("#") \
                                and not ('"""' in l or "B64-2" in l):
                            check("env lech gio cu con trong %s:%d: %s" % (fn, i, l.strip()[:80]), False)
    # Bay: 'time.strftime' / 'time.localtime' / 'date.fromtimestamp' / 'datetime.now' qua alias
    for root, _d, files in os.walk(app_dir):
        for fn in files:
            if fn.endswith(".py"):
                with open(os.path.join(root, fn), encoding="utf-8") as f:
                    for i, l in enumerate(f, 1):
                        code = l.split("#", 1)[0]
                        if re.search(r"time\.strftime\(|time\.ctime\(|date\.fromtimestamp|_dt\.now\(|_dt_now|dt\.now\(", code):
                            check("lay gio qua cach la o %s:%d: %s" % (fn, i, l.strip()[:80]), False)


# ------------------------------------------------------------------ (4) import rieng
def case_import():
    mods = ["app.dw.gio_vn", "app.mes_tunnel", "app.planner.planner", "app.adapters.tra_kho_service",
            "app.adapters.tra_kho_llm", "app.adapters.dw_reader", "app.adapters.mes_api_adapter",
            "app.adapters.oee_service", "app.adapters.views_service", "app.adapters.data_notes",
            "app.response_blocks", "app.admin_api", "app.app"]
    env = dict(os.environ)
    env.update({"BACKEND": "groq", "API_KEYS": "x", "RATE_LIMIT": "10", "ALLOW_ORIGINS": "x", "PORT": "1",
                "GROQ_API_KEY": "", "MES_BASE_URL": "http://127.0.0.1:9", "PYTHONDONTWRITEBYTECODE": "1"})
    for k in list(env):
        if k.endswith("TZ_OFFSET_HOURS"):
            del env[k]
    for m in mods:
        p = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, %r); import %s" % (BACKEND, m)],
                           capture_output=True, text=True, timeout=120, env=env, cwd=tempfile.gettempdir())
        check("import rieng %s: %s" % (m, p.stderr.strip().splitlines()[-1][:150] if p.returncode else ""), p.returncode == 0)
    # mes_tunnel nhe: import khong keo kho / DB / planner (chay o tien trinh rieng truoc khi backend khoi dong day du)
    p = subprocess.run([sys.executable, "-c",
                        "import sys; sys.path.insert(0, %r); import app.mes_tunnel; "
                        "bad=[m for m in sys.modules if m.startswith('app.') and m not in "
                        "('app.mes_tunnel','app.dw','app.dw.gio_vn','app.planner','app.planner.factory_registry')]; "
                        "print(bad); sys.exit(1 if bad else 0)" % BACKEND],
                       capture_output=True, text=True, timeout=60, env=env, cwd=tempfile.gettempdir())
    check("import app.mes_tunnel chi keo gio_vn + factory_registry nhu truoc (thay %s)" % p.stdout.strip()[:200], p.returncode == 0)
    p = subprocess.run([sys.executable, "-c",
                        "import sys; sys.path.insert(0, %r); import app.dw.gio_vn; "
                        "bad=[m for m in sys.modules if m.startswith('app.') and m not in ('app.dw','app.dw.gio_vn','app')]; "
                        "sys.exit(1 if bad else 0)" % BACKEND],
                       capture_output=True, text=True, timeout=60, env=env, cwd=tempfile.gettempdir())
    check("gio_vn chi phu thuoc stdlib", p.returncode == 0)


for f in (case_so_cu_moi, case_grep, case_import):
    try:
        f()
    except Exception as e:
        import traceback
        traceback.print_exc()
        check("%s nem %s: %s" % (f.__name__, type(e).__name__, e), False)
print(("DAT — 0 loi (%d ca)" % total) if not fails else ("CO LOI — %d loi (%d ca)" % (fails, total)))
sys.exit(1 if fails else 0)
