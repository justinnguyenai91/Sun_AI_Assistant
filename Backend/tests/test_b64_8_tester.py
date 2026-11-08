# -*- coding: utf-8 -*-
"""B64-8 tester — ca co tinh lam hong, TINH TAY (khong lay ket qua cua ham de so voi chinh no). 0 Groq / 0 MES.

  (1) ranh gio VN/UTC tai moi cho goi (admin _range, views/oee/wh/supply thieu ky, _ensure_time_range, TTL,
      bat_thuong, is_open, synthesis) voi bang dap an viet tay
  (2) so cu/moi: git archive 8e3c32c vao mkdtemp, chay CUNG driver tren ban cu va ban moi; chi duoc khac o 2 cho
      da cho phep (to cua ky mac dinh = hom nay; month_closed('9999-12') khong nem loi)
  (3) grep Backend/app: khong con tu tinh dau thang / cuoi thang / thang da qua bang tay
  (4) import tung module trong tien trinh moi (thu tu import)
Chay: python tests/test_b64_8_tester.py (tu thu muc Backend)."""
import contextlib
import asyncio
import datetime as dt
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REPO_ROOT = os.path.abspath(os.path.join(BACKEND, ".."))
sys.path.insert(0, BACKEND)
for k, v in (("BACKEND", "groq"), ("API_KEYS", "x"), ("RATE_LIMIT", "10"), ("ALLOW_ORIGINS", "x"), ("PORT", "1"),
             ("GROQ_API_KEY", ""), ("MES_BASE_URL", "http://127.0.0.1:9")):
    os.environ.setdefault(k, v)

from app.dw import gio_vn  # noqa: E402

UTC = dt.timezone.utc
_ORIG = gio_vn.bay_gio
fails = total = 0
BASE_COMMIT = "8e3c32c"


# BAI 54 v3 — ly do khai o file nay: ca ranh goi thang svc.execute(plan) / views_service.execute (khong qua /analyze, plan khong token) = che do dich vu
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


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def u(y, m, d, hh, mm):
    return dt.datetime(y, m, d, hh, mm, tzinfo=UTC)


def dat_gio(utc):
    gio_vn.bay_gio = lambda now=None: _ORIG(now if now is not None else utc)


# (gio UTC, hom nay VN, dau thang VN) — TINH TAY: VN = UTC+7
# B65-3d L2 v3: cac "to" cua o["note"] trong script con (tos[:12]) — dung cho mien hep ky mo theo ngay SX
_TOS_NOTE = ["2025-12-31", "2026-08-31", "2026-09-30", "2026-10-01", "2026-10-31", "2026-12-31", "2027-01-01",
             "2027-01-31", "2028-02-29", "2028-03-01", "", "abc"]

MOC = [
    (u(2026, 9, 30, 16, 59), "2026-09-30", "2026-09-01"),   # 23:59 30/09
    (u(2026, 9, 30, 17, 0), "2026-10-01", "2026-10-01"),    # 00:00 01/10
    (u(2026, 12, 31, 16, 59), "2026-12-31", "2026-12-01"),
    (u(2026, 12, 31, 17, 0), "2027-01-01", "2027-01-01"),
    (u(2027, 1, 1, 0, 0), "2027-01-01", "2027-01-01"),      # 07:00 01/01
    (u(2028, 2, 28, 16, 59), "2028-02-28", "2028-02-01"),
    (u(2028, 2, 28, 17, 0), "2028-02-29", "2028-02-01"),    # 29/02/2028 nhuan
    (u(2028, 2, 29, 16, 59), "2028-02-29", "2028-02-01"),
    (u(2028, 2, 29, 17, 0), "2028-03-01", "2028-03-01"),
]
# thang truoc cua hom nay (de kiem thang da dong / dang mo)
THANG_TRUOC = {"2026-09-30": "2026-08", "2026-10-01": "2026-09", "2026-12-31": "2026-11", "2027-01-01": "2026-12",
               "2028-02-28": "2028-01", "2028-02-29": "2028-01", "2028-03-01": "2028-02"}


# ------------------------------------------------------------------ (1) cho goi
def case_ranh_cho_goi():
    from app import admin_api
    from app.adapters import mes_gateway
    from app.planner import decision_engine as DE
    from app.planner import time_expressions as TE
    from app.dw import bat_thuong
    os.environ["MES_CACHE_TTL_LIVE"] = "300"
    os.environ["MES_CACHE_TTL_CLOSED"] = "86400"
    for utc, hn, dau in MOC:
        dat_gio(utc)
        tag = utc.isoformat()
        check("admin _range %s" % tag, admin_api._range(None, None) == (dau, hn))
        p = DE._ensure_time_range({"entity": "production", "filters": {"factoryCode": "FAC01"}})
        check("_ensure_time_range %s -> %s..%s got %s" % (tag, dau, hn, p["filters"]),
              p["filters"].get("from") == dau and p["filters"].get("to") == hn)
        check("_ensure_time_range %s time_defaulted" % tag, p.get("time_defaulted") == {"from": dau, "to": hn})
        # co ky san thi khong dung
        q = DE._ensure_time_range({"entity": "production", "filters": {"from": "2026-01-01", "to": "2026-01-31"}})
        check("_ensure_time_range giu ky co san %s" % tag, q["filters"]["from"] == "2026-01-01" and q["filters"]["to"] == "2026-01-31")
        # is_open: to = hom nay mo; hom qua dong
        hom_qua = (dt.date.fromisoformat(hn) - dt.timedelta(days=1)).isoformat()
        ngay_mai = (dt.date.fromisoformat(hn) + dt.timedelta(days=1)).isoformat()
        check("is_open to=hom nay %s" % tag, TE.is_open({"to": hn}) is True)
        check("is_open to=ngay mai %s" % tag, TE.is_open({"to": ngay_mai}) is True)
        check("is_open to=hom qua %s" % tag, TE.is_open({"to": hom_qua}) is False)
        # TTL: ngay cuoi thang truoc = closed; ngay hom nay = live
        tt = THANG_TRUOC[hn]
        y, m = int(tt[:4]), int(tt[5:])
        cuoi_tt = (dt.date(y + (m == 12), (m % 12) + 1, 1) - dt.timedelta(days=1)).isoformat()
        check("ttl thang truoc %s (%s) closed" % (tag, cuoi_tt), mes_gateway._ttl_for({"to": cuoi_tt}) == 86400)
        check("ttl hom nay %s live" % tag, mes_gateway._ttl_for({"to": hn}) == 300)
        check("ttl cuoi thang hien tai %s live" % tag,
              mes_gateway._ttl_for({"to": (dt.date(int(hn[:4]) + (int(hn[5:7]) == 12), int(hn[5:7]) % 12 + 1, 1) - dt.timedelta(days=1)).isoformat()}) == 300)
        # bat_thuong: thang truoc OK, thang hien tai bi tu choi
        try:
            bat_thuong.kiem_ky(tt + "-01", cuoi_tt)
            ok_tt = True
        except bat_thuong.BatThuongError as e:
            ok_tt = "chua dong" not in str(e) and "thuoc thang" not in str(e)
        check("bat_thuong thang truoc %s khong bi chan vi 'chua dong'" % tag, ok_tt)
        try:
            bat_thuong.kiem_ky(dau, hn)
            ok_ht = False
        except bat_thuong.BatThuongError:
            ok_ht = True
        check("bat_thuong thang hien tai %s bi chan" % tag, ok_ht)


def _chay_execute(svc_getter, plan, ten_logger, view_hook=None):
    """Chay execute() voi ky thieu, thu loi log '...defaulting/lay thang hien tai' (khong goi MES that)."""
    ghi = []

    class H(logging.Handler):
        def emit(self, rec):
            ghi.append(rec.getMessage())

    lg = logging.getLogger(ten_logger)
    h = H()
    lg.addHandler(h)
    old_lv = lg.level
    lg.setLevel(logging.INFO)
    try:
        try:
            _chay_dich_vu(asyncio.wait_for(svc_getter().execute(plan), 8))
        except BaseException:
            pass
    finally:
        lg.removeHandler(h)
        lg.setLevel(old_lv)
    return ghi


def case_ranh_dich_vu():
    from app.adapters import oee_service, wh_service, supply_service, views_service
    for utc, hn, dau in MOC:
        dat_gio(utc)
        tag = utc.isoformat()
        plan = {"filters": {"factoryCode": "FAC01"}, "fixed_params": {}, "raw_query": ""}
        g = _chay_execute(oee_service.get_oee_service, dict(plan), "app.adapters.oee_service")
        check("oee thieu ky %s -> %s..%s log=%r" % (tag, dau, hn, [x for x in g if "defaulting" in x]),
              any(("%s..%s" % (dau, hn)) in x for x in g))
        g = _chay_execute(wh_service.get_wh_service, dict(plan), "app.adapters.wh_service")
        check("wh thieu ky %s -> %s..%s" % (tag, dau, hn), any(("%s..%s" % (dau, hn)) in x for x in g))
        g = _chay_execute(supply_service.get_supply_service, dict(plan), "app.adapters.supply_service")
        check("supply thieu ky %s -> from %s" % (tag, dau), any(dau in x and "thang hien tai" in x for x in g))
        # views: bat _schedule
        cap = {}

        async def fake_sched(self, factory, common, d_from, d_to, raw_query="", scope=None):
            cap["r"] = (d_from, d_to)
            return []
        orig = views_service.ViewsService._schedule
        views_service.ViewsService._schedule = fake_sched
        try:
            try:
                _chay_dich_vu(asyncio.wait_for(views_service.get_views_service().execute(
                    {"filters": {"factoryCode": "FAC01"}, "fixed_params": {"view": "schedule"}}), 8))
            except BaseException:
                pass
        finally:
            views_service.ViewsService._schedule = orig
        check("views thieu ky %s -> %s" % (tag, (dau, hn)), cap.get("r") == (dau, hn))
        # chi thieu 'to' -> to = hom nay ; chi thieu 'from' -> dau thang
        cap.clear()
        views_service.ViewsService._schedule = fake_sched
        try:
            try:
                _chay_dich_vu(asyncio.wait_for(views_service.get_views_service().execute(
                    {"filters": {"factoryCode": "FAC01", "from": "2020-02-03"}, "fixed_params": {"view": "schedule"}}), 8))
            except BaseException:
                pass
        finally:
            views_service.ViewsService._schedule = orig
        check("views chi from %s -> (2020-02-03,%s)" % (tag, hn), cap.get("r") == ("2020-02-03", hn))


# ------------------------------------------------------------------ ca hong ham moi
def case_ham_hong():
    dat_gio(u(2026, 12, 31, 17, 0))  # 01/01/2027 VN
    for bad in (None, "", " ", "2026-13", "2026-00", "26-12", "2026/12", "abc", "2026-1", "-2026-12", 202612, "2026-12-01",
                "2026-１２"[:7] if False else "2026-12 "):
        r = gio_vn.thang_da_qua(bad)
        if bad == "2026-12 ":
            check("thang_da_qua 'YYYY-MM ' (strip nhu cu) 01/01/2027 -> True", r is True)
        else:
            check("thang_da_qua(%r) hong -> False" % (bad,), r is False)
    check("thang_da_qua 9999-12 -> False, khong nem", gio_vn.thang_da_qua("9999-12") is False)
    check("thang_da_qua 0000-05 -> False, khong nem", gio_vn.thang_da_qua("0000-05") is False)
    check("thang_da_qua 2026-12 luc 01/01/2027 -> True", gio_vn.thang_da_qua("2026-12") is True)
    check("thang_da_qua 2027-01 luc 01/01/2027 -> False", gio_vn.thang_da_qua("2027-01") is False)
    check("thang_da_qua thang rat cu 1900-01 -> True", gio_vn.thang_da_qua("1900-01") is True)
    # thang_dong
    now_vn = dt.datetime(2027, 1, 1, 0, 0, tzinfo=gio_vn.VN)
    check("thang_dong 12/2026 snap 01/01/2027 -> True", gio_vn.thang_dong("2026-12", now_vn, dt.date(2027, 1, 1)) is True)
    check("thang_dong snap 31/12 -> False (ban sao chup trong thang)", gio_vn.thang_dong("2026-12", now_vn, dt.date(2026, 12, 31)) is False)
    check("thang_dong snap None -> False", gio_vn.thang_dong("2026-12", now_vn, None) is False)
    check("thang_dong now la date tran -> False (nhu cu)", gio_vn.thang_dong("2026-12", dt.date(2027, 1, 1), dt.date(2027, 1, 1)) is False)
    check("thang_dong now None -> False", gio_vn.thang_dong("2026-12", None, dt.date(2027, 1, 1)) is False)
    check("thang_dong thang hong -> False", gio_vn.thang_dong("2026-13", now_vn, dt.date(2030, 1, 1)) is False)
    now_utc = dt.datetime(2026, 12, 31, 16, 59, tzinfo=UTC)  # = 23:59 VN 31/12
    check("thang_dong 16:59 UTC 31/12 chua dong", gio_vn.thang_dong("2026-12", now_utc, dt.date(2027, 1, 5)) is False)
    check("thang_dong 17:00 UTC 31/12 dong", gio_vn.thang_dong("2026-12", dt.datetime(2026, 12, 31, 17, 0, tzinfo=UTC), dt.date(2027, 1, 5)) is True)
    # datetime khong mui gio coi la gio VN (nhu cu)
    check("thang_dong now naive 01/01 00:00 -> dong", gio_vn.thang_dong("2026-12", dt.datetime(2027, 1, 1, 0, 0), dt.date(2027, 1, 1)) is True)
    check("thang_dong now naive 31/12 23:59 -> mo", gio_vn.thang_dong("2026-12", dt.datetime(2026, 12, 31, 23, 59), dt.date(2027, 1, 1)) is False)
    # ky_mac_dinh
    check("ky_mac_dinh 01/01 2027", gio_vn.ky_mac_dinh() == (dt.date(2027, 1, 1), dt.date(2027, 1, 1)))
    check("ky_mac_dinh datetime UTC 31/12 16:59", gio_vn.ky_mac_dinh(dt.datetime(2026, 12, 31, 16, 59, tzinfo=UTC)) == (dt.date(2026, 12, 1), dt.date(2026, 12, 31)))
    check("ky_mac_dinh datetime naive", gio_vn.ky_mac_dinh(dt.datetime(2028, 2, 29, 23, 59)) == (dt.date(2028, 2, 1), dt.date(2028, 2, 29)))
    check("ky_mac_dinh date tran", gio_vn.ky_mac_dinh(dt.date(2028, 3, 1)) == (dt.date(2028, 3, 1), dt.date(2028, 3, 1)))
    d, t = gio_vn.ky_mac_dinh(dt.date(2026, 10, 15))
    check("ky_mac_dinh khong bao gio tuong lai (from<=to)", d <= t)
    # ky_con_chay
    t0 = dt.date(2027, 1, 1)
    check("ky_con_chay to=hom nay", gio_vn.ky_con_chay("2027-01-01", t0) is True)
    check("ky_con_chay to=hom qua", gio_vn.ky_con_chay("2026-12-31", t0) is False)
    check("ky_con_chay date", gio_vn.ky_con_chay(dt.date(2027, 1, 1), t0) is True)
    check("ky_con_chay datetime", gio_vn.ky_con_chay(dt.datetime(2026, 12, 31, 23, 59), t0) is False)
    for bad in (None, "", 0):
        check("ky_con_chay(%r) khong nem" % (bad,), gio_vn.ky_con_chay(bad, t0) in (False, True))
    check("ky_con_chay None/'' -> False", gio_vn.ky_con_chay(None, t0) is False and gio_vn.ky_con_chay("", t0) is False)


# ------------------------------------------------------------------ (2) so cu/moi
DRIVER = r'''
import sys, os, json, datetime as dt, asyncio
BACK = sys.argv[1]
sys.path.insert(0, BACK)
for k, v in (("BACKEND", "groq"), ("API_KEYS", "x"), ("RATE_LIMIT", "10"), ("ALLOW_ORIGINS", "x"), ("PORT", "1"),
             ("GROQ_API_KEY", ""), ("MES_BASE_URL", "http://127.0.0.1:9"), ("MES_CACHE_TTL_LIVE", "300"), ("MES_CACHE_TTL_CLOSED", "86400")):
    os.environ.setdefault(k, v)
from app.dw import gio_vn, bat_thuong
from app import admin_api
from app.adapters import mes_gateway, dw_reader
from app.planner import decision_engine as DE, time_expressions as TE
from app.ai import synthesis as S
UTC = dt.timezone.utc
ORIG = gio_vn.bay_gio
MOC = json.loads(sys.argv[2])
out = {}
def tr(f):
    try:
        r = f()
        return r if isinstance(r, (bool, int, str, type(None), list, dict, tuple)) else repr(r)
    except BaseException as e:
        return "EXC:" + type(e).__name__
for tag in MOC:
    y, mo, d, h, mi = MOC[tag]
    utc = dt.datetime(y, mo, d, h, mi, tzinfo=UTC)
    gio_vn.bay_gio = (lambda u: (lambda now=None: ORIG(now if now is not None else u)))(utc)
    o = {}
    o["range"] = tr(lambda: list(admin_api._range(None, None)))
    o["range2"] = tr(lambda: list(admin_api._range("2026-05-02", "2026-05-01")))
    o["ensure"] = tr(lambda: DE._ensure_time_range({"entity": "production", "filters": {"factoryCode": "FAC01"}}))
    o["ensure_co_ky"] = tr(lambda: DE._ensure_time_range({"entity": "production", "filters": {"from": "2026-01-01", "to": "2026-01-31"}}))
    tos = ["2025-12-31", "2026-08-31", "2026-09-30", "2026-10-01", "2026-10-31", "2026-12-31", "2027-01-01", "2027-01-31", "2028-02-29",
           "2028-03-01", "", "abc", "2026-13-01", "9999-12-31", "0001-01-01", None]
    o["ttl"] = [tr(lambda t=t: mes_gateway._ttl_for({"to": t})) for t in tos]
    o["is_open"] = [tr(lambda t=t: TE.is_open({"to": t})) for t in tos]
    o["kiem_ky"] = [tr(lambda a=a, b=b: str(bat_thuong.kiem_ky(a, b)))[:60] for a, b in
                    (("2026-08-01", "2026-08-31"), ("2026-09-01", "2026-09-30"), ("2026-12-01", "2026-12-31"), ("2028-01-01", "2028-01-31"),
                     ("2028-02-01", "2028-02-29"), ("2026-10-01", "2026-10-11"), ("2027-01-01", "2027-01-01"), (None, "2026-08-31"))]
    o["note"] = [tr(lambda t=t: S._open_period_note({"from": "2026-09-01", "to": t}, True)) for t in tos[:12]]
    mons = ["2025-12", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12", "2027-01", "2028-01", "2028-02", "2028-03", "9999-12",
            "0000-05", "2026-13", "2026-00", "", "abc", "2026-9", None]
    snaps = [None, dt.date(2026, 9, 30), dt.date(2026, 10, 1), dt.date(2027, 1, 1), dt.date(2028, 3, 1)]
    nows = [utc, utc.astimezone(dt.timezone(dt.timedelta(hours=7))).replace(tzinfo=None), None, dt.date(2027, 1, 1)]
    o["month_closed"] = [tr(lambda m=m, n=n, s=s: dw_reader.month_closed(m, n, s)) for m in mons for n in nows for s in snaps]
    out[tag] = o
print("@@" + json.dumps(out, default=str))
'''


def case_so_cu_moi():
    tmp = tempfile.mkdtemp(prefix="b64_8_tester_")
    try:
        cu = os.path.join(tmp, "cu")
        os.makedirs(cu)
        arc = subprocess.run(["git", "-C", REPO_ROOT, "archive", BASE_COMMIT, "Backend/app"], capture_output=True)
        if arc.returncode != 0:
            check("git archive %s: %s" % (BASE_COMMIT, arc.stderr[:200]), False)
            return
        subprocess.run(["tar", "-x", "-C", cu], input=arc.stdout, check=True)
        drv = os.path.join(tmp, "driver.py")
        with open(drv, "w", encoding="utf-8") as f:
            f.write(DRIVER)
        moc = {u_.isoformat(): [u_.year, u_.month, u_.day, u_.hour, u_.minute] for u_, _h, _d in MOC}
        res = {}
        for ten, back in (("cu", os.path.join(cu, "Backend")), ("moi", BACKEND)):
            env = dict(os.environ)
            p = subprocess.run([sys.executable, drv, back, json.dumps(moc)], capture_output=True, text=True, cwd=tmp,
                               timeout=300, env=env)
            line = [x for x in p.stdout.splitlines() if x.startswith("@@")]
            if not line:
                check("driver %s khong ra ket qua: %s" % (ten, p.stderr[-300:]), False)
                return
            res[ten] = json.loads(line[0][2:])
        so_khac = 0
        for tag in moc:
            a, b = res["cu"][tag], res["moi"][tag]
            for k in a:
                if a[k] == b[k]:
                    continue
                if k == "ensure":
                    # cho phep duy nhat: filters.to (cuoi thang -> hom nay) va time_defaulted.to
                    fa, fb = json.loads(json.dumps(a[k])), json.loads(json.dumps(b[k]))
                    for x in (fa, fb):
                        x.get("filters", {}).pop("to", None)
                        if isinstance(x.get("time_defaulted"), dict):
                            x["time_defaulted"].pop("to", None)
                    if fa == fb:
                        continue
                if k == "note":
                    # B65-1 (H38 a) doi co y cau chu ghi chu ky mo (bo "uoc tinh kha nang hoan thanh", bo cham KPI);
                    # luat B64-8 can giu: CUNG ky nao co ghi chu, CUNG cau dau "... tinh den HH:MM ngay X"
                    def _dau(v):
                        return v if not isinstance(v, str) else v.split(". ", 1)[0]
                    # B65-3d L2 v3 (QUYET S1 21/10): ky mo theo NGAY SX (06:00). Mien HEP: chi khi gio VN thuoc
                    # [00:00, 06:00) VA to = ngay SX dang chay (ngay lich - 1): cu None, moi co "KY NAY CHUA KET THUC".
                    # Moi phan tu khac van phai cu == moi (cau dau).
                    _vn = dt.datetime.fromisoformat(tag).astimezone(dt.timezone(dt.timedelta(hours=7)))
                    _sx = (_vn.date() - dt.timedelta(days=1)).isoformat() if _vn.hour < 6 else None
                    _ok = len(a[k]) == len(b[k]) == len(_TOS_NOTE)
                    for _t, x, y_ in zip(_TOS_NOTE, a[k], b[k]):
                        if _dau(x) == _dau(y_):
                            continue
                        if not (_sx and _t == _sx and x is None and isinstance(y_, str)
                                and y_.startswith("KY NAY CHUA KET THUC")):
                            _ok = False
                    if _ok:
                        continue
                if k == "month_closed":
                    # cho phep duy nhat: thang '9999-12' / '0000-05' (cu nem ValueError, moi False)
                    mons_n = 18
                    nn = len(a[k]) // mons_n
                    ok = True
                    for i, (x, y_) in enumerate(zip(a[k], b[k])):
                        if x != y_:
                            m_idx = i // nn
                            if not (m_idx in (10, 11) and str(x).startswith("EXC") and y_ is False):
                                ok = False
                                print("   month_closed lech tai %s idx %d: cu=%r moi=%r" % (tag, i, x, y_))
                    if ok:
                        continue
                if k == "ttl":
                    # thang 13 (2026-13-01): da biet (coder ghi); bo qua phan tu do
                    la = [x for i, x in enumerate(a[k]) if i != 12]
                    lb = [x for i, x in enumerate(b[k]) if i != 12]
                    if la == lb:
                        continue
                so_khac += 1
                check("cu/moi khac o %s [%s]: cu=%s | moi=%s" % (tag, k, json.dumps(a[k], default=str)[:300],
                                                               json.dumps(b[k], default=str)[:300]), False)
        check("so cu/moi: co chay du %d moc" % len(moc), len(res["cu"]) == len(moc) == len(res["moi"]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------------ (3) grep
def case_grep():
    pat = [
        (r"replace\(day=1\)", {"dw/gio_vn.py", "planner/time_expressions.py", "adapters/tra_kho_llm.py"}),
        (r"monthrange", {"planner/time_expressions.py", "adapters/tra_kho_llm.py", "adapters/supply_service.py", "app.py"}),
        (r"utcnow\(\)\s*\+\s*(timedelta|_td)", set()),
        (r"month_closed\(.*date\.max", set()),
        (r"_date\.max", set()),
    ]
    for rx, cho_phep in pat:
        for root, _d, files in os.walk(os.path.join(BACKEND, "app")):
            for fn in files:
                if not fn.endswith(".py"):
                    continue
                p = os.path.join(root, fn)
                rel = os.path.relpath(p, os.path.join(BACKEND, "app")).replace(os.sep, "/")
                for i, ln in enumerate(open(p, encoding="utf-8"), 1):
                    if ln.lstrip().startswith("#"):
                        continue
                    if re.search(rx, ln) and rel not in cho_phep:
                        check("grep %s con o %s:%d: %s" % (rx, rel, i, ln.strip()[:90]), False)


# ------------------------------------------------------------------ (4) thu tu import
def case_import():
    mods = ["app.dw.gio_vn", "app.dw.bat_thuong", "app.adapters.dw_reader", "app.adapters.mes_gateway",
            "app.adapters.oee_service", "app.adapters.wh_service", "app.adapters.views_service",
            "app.adapters.supply_service", "app.adapters.mes_api_adapter", "app.planner.decision_engine",
            "app.planner.time_expressions", "app.ai.synthesis", "app.admin_api", "app.app"]
    env = dict(os.environ)
    for m in mods:
        p = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, %r); import %s" % (BACKEND, m)],
                           capture_output=True, text=True, timeout=120, env=env, cwd=tempfile.gettempdir())
        check("import rieng %s: %s" % (m, p.stderr.strip().splitlines()[-1][:150] if p.returncode else ""), p.returncode == 0)
    # gio_vn chi phu thuoc stdlib (test_drive_fetch 7l)
    p = subprocess.run([sys.executable, "-c",
                        "import sys; sys.path.insert(0, %r); import app.dw.gio_vn; "
                        "bad=[m for m in sys.modules if m.startswith('app.') and m not in ('app.dw','app.dw.gio_vn','app')]; "
                        "sys.exit(1 if bad else 0)" % BACKEND],
                       capture_output=True, text=True, timeout=60, env=env, cwd=tempfile.gettempdir())
    check("gio_vn khong keo module app khac", p.returncode == 0)


for f in (case_ham_hong, case_ranh_cho_goi, case_ranh_dich_vu, case_so_cu_moi, case_grep, case_import):
    try:
        f()
    except Exception as e:
        import traceback
        traceback.print_exc()
        check("%s nem %s: %s" % (f.__name__, type(e).__name__, e), False)
gio_vn.bay_gio = _ORIG
print(("DAT — 0 loi (%d ca)" % total) if not fails else ("CO LOI — %d loi (%d ca)" % (fails, total)))
sys.exit(1 if fails else 0)
