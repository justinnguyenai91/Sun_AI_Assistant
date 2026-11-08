# -*- coding: utf-8 -*-
"""B64-2 — moi cho tu lay gio / tu dat +7 trong Backend/app di qua app/dw/gio_vn. 0 Groq / 0 MES / 0 DB.

Truoc day: planner doi moc ISO sang ngay theo env APP_/LOCAL_ (thieu env -> lech 0 -> don 04:19 VN roi vao hom
truoc); tra_kho_service / tra_kho_llm / dw_reader / mes_api_adapter / oee_service / app.py goi datetime.now(+7) truc
tiep nen gia dong ho (gio_vn.bay_gio) khong an vao; 5 hang +7 viet tay o 5 file.

  (1) 3 moc gia: UTC 21:19 10/10 (= 04:19 VN 11/10), UTC 16:59 (= 23:59 VN), UTC 17:00 (= 00:00 VN)
      planner._iso_sang_ngay_vn (env = 0 / khong dat), tra_kho_service._bay_gio/_thang_kiem, khoa cache tra_kho_llm,
      dw_reader.calendar_month_closed/_range_closed, mes_tunnel.kiem_mot_vong, response_blocks/_fetched_at_vn,
      views_service._local_ts, admin_api._dau_ngay_vn_utc
  (2) gac grep tren Backend/app: GIU = {file: so cho}, thua hay thieu deu SAI
  (3) dot bien (exec ban sua cua module, khong ghi file): moi dot bien phai lam hong it nhat mot ca

Chay:  python tests/test_b64_2_mui_gio.py   (tu thu muc Backend)
"""
import asyncio
import datetime as dt
import importlib
import os
import re
import sys
import types

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
# app.* doc env luc import; dat gia de khong cham Groq / MES that
for k, v in (("BACKEND", "groq"), ("API_KEYS", "x"), ("RATE_LIMIT", "10"), ("ALLOW_ORIGINS", "x"), ("PORT", "1"),
             ("GROQ_API_KEY", ""), ("MES_BASE_URL", "http://127.0.0.1:9")):
    os.environ.setdefault(k, v)
# Env do lech cu dat = 0 TRUOC khi import: code moi phai bo qua (prod dat 7, may thieu env tung ra 0)
for k in ("APP_TZ_OFFSET_HOURS", "LOCAL_TZ_OFFSET_HOURS", "MES_TZ_OFFSET_HOURS"):
    os.environ[k] = "0"

from app.dw import gio_vn  # noqa: E402
from app.planner import planner as PL  # noqa: E402
from app.adapters import tra_kho_service as TKS  # noqa: E402
from app.adapters import tra_kho_llm as TKL  # noqa: E402
from app.adapters import dw_reader as DWR  # noqa: E402
from app.adapters import views_service as VS  # noqa: E402
from app.adapters import data_notes as DN  # noqa: E402
from app import response_blocks as RB  # noqa: E402
from app import mes_tunnel as MT  # noqa: E402
from app import admin_api as ADM  # noqa: E402
from app.ai import groq_keys  # noqa: E402

fails = 0
total = 0
UTC = dt.timezone.utc
_ORIG = gio_vn.bay_gio


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def u(y, m, d, hh, mm):
    return dt.datetime(y, m, d, hh, mm, tzinfo=UTC)


def dat_gio(utc):
    """Gia 'bay gio' = moc UTC; hom_nay() goi bay_gio() qua global cua module nen cung theo."""
    gio_vn.bay_gio = lambda now=None: _ORIG(now if now is not None else utc)


def tra_gio():
    gio_vn.bay_gio = _ORIG


# (UTC, ngay VN, HH:MM VN)
MOC = [
    (u(2026, 10, 10, 21, 19), "2026-10-11", "04:19"),
    (u(2026, 10, 10, 16, 59), "2026-10-10", "23:59"),
    (u(2026, 10, 10, 17, 0), "2026-10-11", "00:00"),
]


# ---------------------------------------------------------------- (1) tung cho DOI
def ca_planner(pl=PL):
    """Moc ISO -> ngay VN, khong phu thuoc env (= 0 hay khong dat)."""
    ok = True
    for env in ("0", None):
        for k in ("APP_TZ_OFFSET_HOURS", "LOCAL_TZ_OFFSET_HOURS"):
            if env is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = env
        for utc, ngay, _ in MOC:
            for s in (utc.strftime("%Y-%m-%dT%H:%M:%SZ"), utc.strftime("%Y-%m-%dT%H:%M:%S"),
                      utc.strftime("%Y-%m-%dT%H:%M:%S.123+00:00")):
                r = pl._iso_sang_ngay_vn(s)
                ok &= r == ngay
                check("(1) planner %s env=%s -> %s (thay %s)" % (s, env, ngay, r), r == ngay)
    for k in ("APP_TZ_OFFSET_HOURS", "LOCAL_TZ_OFFSET_HOURS"):
        os.environ[k] = "0"
    # Moc da co mui gio +07 giu nguyen ngay; chuoi hong -> None (nguoi goi lui ve s[:10] nhu cu)
    check("(1) planner moc +07 23:59 giu ngay", pl._iso_sang_ngay_vn("2026-10-10T23:59:00+07:00") == "2026-10-10")
    # Ranh nam / ranh thang / nhuan (ca bien muc 3)
    for s, mong in (("2026-12-31T17:30:00Z", "2027-01-01"), ("2026-12-31T16:59:59Z", "2026-12-31"),
                    ("2026-09-30T17:00:00Z", "2026-10-01"), ("2028-02-28T17:00:00Z", "2028-02-29")):
        r = pl._iso_sang_ngay_vn(s)
        check("(1) planner ranh %s -> %s (thay %s)" % (s, mong, r), r == mong)
    for bad in ("2026-13-01T00:00:00Z", "T", "xT", "2026-10-10Tabc"):
        check("(1) planner chuoi hong %r -> None" % bad, pl._iso_sang_ngay_vn(bad) is None)
    return ok


def ca_tra_kho_service(tks=TKS):
    ok = True
    for utc, ngay, hhmm in MOC:
        dat_gio(utc)
        try:
            b = tks._bay_gio()
            r = b.strftime("%Y-%m-%d %H:%M")
            ok &= r == ngay + " " + hhmm
            check("(1) tks._bay_gio %s -> %s %s (thay %s)" % (utc, ngay, hhmm, r), r == ngay + " " + hhmm)
        finally:
            tra_gio()
    # 00:00 VN 01/10 = 17:00 UTC 30/09: thang kiem la 2026-10
    dat_gio(u(2026, 9, 30, 17, 0))
    try:
        a, b = tks._bay_gio().strftime("%Y-%m"), tks._thang_kiem({})
        ok &= a == b == "2026-10"
        check("(1) 00:00 VN 01/10: _bay_gio/_thang_kiem = 2026-10 (thay %s/%s)" % (a, b), a == b == "2026-10")
        # Ky nguoi hoi van thang ky cua nguoi hoi
        check("(1) _thang_kiem giu ky nguoi hoi", tks._thang_kiem({"to": "2026-08-31"}) == "2026-08")
    finally:
        tra_gio()
    dat_gio(u(2026, 9, 30, 16, 59))
    try:
        r = tks._thang_kiem({})
        ok &= r == "2026-09"
        check("(1) 23:59 VN 30/09: _thang_kiem = 2026-09 (thay %s)" % r, r == "2026-09")
    finally:
        tra_gio()
    return ok


class _Dung(Exception):
    pass


def ca_tra_kho_llm(tkl=TKL):
    """Khoa cache chua ngay VN: bat tham so hom_nay cua _khoa_cache, dung truoc khi doc Redis / goi LLM."""
    ok = True
    saved = (tkl._khoa_cache, tkl._cache_get, groq_keys.has_keys, groq_keys.chat_async)
    seen = []

    def khoa(cau, factory, hom_nay, tu, den):
        seen.append(hom_nay)
        return saved[0](cau, factory, hom_nay, tu, den)

    async def cache_get(key):
        raise _Dung()

    async def khong_goi(*a, **k):
        raise AssertionError("khong duoc goi Groq")

    tkl._khoa_cache, tkl._cache_get = khoa, cache_get
    groq_keys.has_keys, groq_keys.chat_async = (lambda: True), khong_goi
    try:
        for utc, ngay, _ in MOC:
            seen.clear()
            dat_gio(utc)
            try:
                asyncio.run(tkl.sinh_va_chay("tong so loi thang 9", "FAC01", han_thang="2026-09",
                                             tu_ngay="2026-09-01", den_ngay="2026-09-30"))
            except _Dung:
                pass
            finally:
                tra_gio()
            r = seen[0] if seen else None
            ok &= r == ngay
            check("(1) khoa cache tra_kho_llm o %s chua %s (thay %s)" % (utc, ngay, r), r == ngay)
    finally:
        tkl._khoa_cache, tkl._cache_get, groq_keys.has_keys, groq_keys.chat_async = saved
    return ok


def ca_dw_reader(dwr=DWR):
    """Thang 09 dong khi gio VN qua 30/09 VA ban sao >= 01/10: 23:59 VN 30/09 -> mo; 00:00 VN 01/10 -> dong."""
    ok = True
    saved = dwr.snapshot_date

    async def snap(factory):
        return dt.date(2026, 10, 1)

    dwr.snapshot_date = snap
    try:
        for utc, mong in ((u(2026, 9, 30, 16, 59), False), (u(2026, 9, 30, 17, 0), True),
                          (u(2026, 9, 30, 21, 19), True)):
            dat_gio(utc)
            try:
                a = asyncio.run(dwr.calendar_month_closed("FAC01", "2026-09"))
                b = asyncio.run(dwr.calendar_range_closed("FAC01", dt.date(2026, 9, 1), dt.date(2026, 9, 30)))
            finally:
                tra_gio()
            ok &= a is mong and (b is not None) is mong
            check("(1) calendar_month_closed 2026-09 o %s = %s (thay %s)" % (utc, mong, a), a is mong)
            check("(1) calendar_range_closed 09 o %s = %s (thay %s)" % (utc, mong, b), (b is not None) is mong)
    finally:
        dwr.snapshot_date = saved
    return ok


def ca_mes_tunnel():
    saved = (MT.doc_cau_hinh, MT.mo_thu, dict(MT._trang_thai))

    async def mo(h, p, t=None):
        return True

    MT.doc_cau_hinh = lambda: {"FAC01": ("10.9.8.7", 8443)}
    MT.mo_thu = mo
    try:
        for utc, ngay, hhmm in MOC:
            MT._trang_thai.clear()
            dat_gio(utc)
            try:
                asyncio.run(MT.kiem_mot_vong())
            finally:
                tra_gio()
            tt = next(iter(MT._trang_thai.values()), {})
            r = tt.get("tu_luc").strftime("%Y-%m-%d %H:%M") if tt.get("tu_luc") else None
            check("(1) mes_tunnel tu_luc o %s = %s %s (thay %s)" % (utc, ngay, hhmm, r), r == ngay + " " + hhmm)
    finally:
        MT.doc_cau_hinh, MT.mo_thu = saved[0], saved[1]
        MT._trang_thai.clear()
        MT._trang_thai.update(saved[2])
    check("(1) mes_tunnel.VN la gio_vn.VN", MT.VN is gio_vn.VN)


def ca_hang_va_admin():
    # Hang mui gio dung chung: mot nguon, MES_TZ_OFFSET_HOURS=0 khong con tac dung
    check("(1) tks._VN / tkl._VN / dw_reader.VN_TZ / data_notes._TZ / views_service._LOCAL_TZ la gio_vn.VN",
          all(x is gio_vn.VN for x in (TKS._VN, TKL._VN, DWR.VN_TZ, DN._TZ, VS._LOCAL_TZ)))
    for utc, ngay, hhmm in MOC:
        iso = utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        r = VS._local_ts(iso)
        mong = "%sT%s:00+07:00" % (ngay, hhmm)
        check("(1) views_service._local_ts %s -> %s (thay %s)" % (iso, mong, r), r == mong)
        r = RB._fetched_at_vn(utc.timestamp())
        check("(1) response_blocks._fetched_at_vn %s -> %s (thay %s)" % (utc, mong, r), r == mong)
    # admin: ngay D VN = [D-1 17:00, D 17:00) UTC — giong het "- timedelta(hours=7)" cu
    for d in (dt.date(2026, 10, 11), dt.date(2026, 1, 1), dt.date(2028, 2, 29), ADM._NGAY_MIN, ADM._NGAY_MAX,
              ADM._NGAY_MAX + dt.timedelta(days=1)):
        r = ADM._dau_ngay_vn_utc(d)
        cu = dt.datetime.combine(d, dt.datetime.min.time()) - dt.timedelta(hours=7)
        check("(1) admin _dau_ngay_vn_utc(%s) = %s (thay %s)" % (d, cu, r), r == cu and r.tzinfo is None)
    check("(1) admin lo ngay 11/10 = 10/10 17:00 UTC",
          ADM._dau_ngay_vn_utc(dt.date(2026, 10, 11)) == dt.datetime(2026, 10, 10, 17, 0))


# ---------------------------------------------------------------- (2) gac grep
MAU = re.compile(r"timedelta\(hours=|TZ_OFFSET|\.now\(|\.utcnow\(|\.today\(|fromtimestamp\(|time\.(localtime|gmtime)\(")
GIU = {
    # gio UTC luu DB / do tuoi — khong phai ngay nguoi dung
    "app/history.py": 2,                     # utcnow() updated_at / moc so voi DB UTC
    "app/planner/context_manager.py": 2,     # 2 utcnow() ghi updated_at; tuoi ngu canh doc tu gio_vn.bay_gio (KHOAN-NHOM-0811-V7, phan S2 08/11 20:35: bot mot cho lay gio)
    "app/ca_nhan.py": 1,                     # utcnow() so voi cot DB UTC
    "app/app.py": 1,                         # _started_at = utcnow(): moc uptime
    "app/ra_soat.py": 2,                     # :69 CUA_SO 24h (do dai cua so); :770 now(utc) so voi created_at UTC
    "app/planner/kieu_thoi_gian.py": 1,      # relative n-hour window on caller-supplied anchor, not timezone / current time
    "app/adapters/views_service.py": 1,      # now(utc) so voi gio MES "Z"
    # doi timestamp cho truoc sang gio VN — mui gio da la gio_vn.VN, khong phai "bay gio"
    "app/adapters/data_notes.py": 1,         # fromtimestamp(fetched, _TZ=gio_vn.VN)
    "app/response_blocks.py": 1,             # fromtimestamp(ts, gio_vn.VN)
    # ngay tinh cuoc: env USAGE_TZ_OFFSET_HOURS (mac dinh 7, prod dat 7) — chu SP giu env; con lai la now(utc)
    "app/usage/meter.py": 4,
    # ETL dem: dt.datetime.now() khong tz chi la dau thoi gian manifest/log (doi dinh dang co the vo job dem)
    "app/dw/drive_fetch.py": 4,
    "app/dw/load_eq.py": 4,
    "app/dw/load_raw.py": 5,
    "app/dw/chup_api.py": 2,                 # :228 UTC "Z"; :294 now(VN) cua gio_vn
    "app/dw/job_dem.py": 6,                  # dau thoi gian log/run_id; :569/:760/:833 now(VN); :841 STALE_HOURS do tuoi
}


def dem_grep():
    app_dir = os.path.join(BACKEND, "app")
    dem, dong = {}, []
    for goc, _dirs, files in os.walk(app_dir):
        rel_goc = os.path.relpath(goc, BACKEND).replace(os.sep, "/")
        for fn in files:
            if not fn.endswith(".py"):
                continue
            rel = rel_goc + "/" + fn
            if rel == "app/dw/gio_vn.py":
                continue  # chinh nguon gio VN
            with open(os.path.join(goc, fn), encoding="utf-8") as fh:
                for i, ln in enumerate(fh, 1):
                    if MAU.search(ln.split("#", 1)[0]):
                        dem[rel] = dem.get(rel, 0) + 1
                        dong.append((rel, i, ln.strip()))
    return dem, dong


def ca_grep():
    dem, dong = dem_grep()
    for rel, i, ln in dong:
        if rel not in GIU:
            check("(2) %s:%d tu lay gio / tu dat mui gio, dung gio_vn: %s" % (rel, i, ln), False)
    for rel, n in GIU.items():
        check("(2) %s: %d cho GIU (thay %d)" % (rel, n, dem.get(rel, 0)), dem.get(rel, 0) == n)
    for mau in ("timedelta(hours=7)", "datetime.now(_VN)", 'os.getenv("LOCAL_TZ_OFFSET_HOURS")', "_dt.utcnow()",
                "date.today()", "datetime.fromtimestamp(ts)", "time.localtime()"):
        check("(2) mau grep bat duoc %s" % mau, bool(MAU.search(mau)))
    check("(2) mau grep khong bat gio_vn.bay_gio()", not MAU.search("gio_vn.bay_gio()"))


# ---------------------------------------------------------------- (3) dot bien
def dot_bien(modname, cu, moi):
    """Ban sao module voi `cu` -> `moi` (exec tu nguon, khong ghi file)."""
    mod = importlib.import_module(modname)
    with open(mod.__file__, encoding="utf-8") as fh:
        src = fh.read()
    assert src.count(cu) == 1, (modname, cu, src.count(cu))
    m = types.ModuleType(modname + "_dot_bien")
    m.__file__ = mod.__file__
    m.__package__ = modname.rpartition(".")[0]
    exec(compile(src.replace(cu, moi), mod.__file__, "exec"), m.__dict__)
    return m


def ca_dot_bien():
    global fails, total
    DOT = [
        ("planner doc env lech gio, mac dinh 0", "app.planner.planner", "dt.astimezone(gio_vn.VN)",
         'dt.astimezone(timezone(timedelta(hours=int(os.getenv("LOCAL_TZ_OFFSET_HOURS") or "0"))))', ca_planner),
        ("tra_kho_llm khoa cache theo now(utc)", "app.adapters.tra_kho_llm", "gio_vn.hom_nay().isoformat()",
         "datetime.now(timezone.utc).date().isoformat()", ca_tra_kho_llm),
        ("tra_kho_llm khoa cache bo qua dong ho gia (now(_VN) cu)", "app.adapters.tra_kho_llm",
         "gio_vn.hom_nay().isoformat()", "datetime.now(_VN).date().isoformat()", ca_tra_kho_llm),
        ("tra_kho_service _bay_gio now(utc)", "app.adapters.tra_kho_service", "    return gio_vn.bay_gio()\n",
         "    return datetime.now(timezone.utc)\n", ca_tra_kho_service),
        ("dw_reader calendar_month_closed now(VN_TZ) cu", "app.adapters.dw_reader",
         "now_vn or gio_vn.bay_gio(), await", "now_vn or datetime.now(VN_TZ), await", ca_dw_reader),
    ]
    for ten, modname, cu, moi, ca in DOT:
        m = dot_bien(modname, cu, moi)
        f0, t0 = fails, total
        ca(m)
        bat = fails > f0
        # Loi cua ban dot bien la mong doi: tra lai bo dem, chi tinh ket qua "bat duoc"
        fails, total = f0, t0
        check("(3) dot bien '%s' phai lam hong ca" % ten, bat)


CASES = (ca_planner, ca_tra_kho_service, ca_tra_kho_llm, ca_dw_reader, ca_mes_tunnel, ca_hang_va_admin, ca_grep)


def main():
    for c in CASES:
        c()
    # In cua ban dot bien bi nuot: chi in dong SAI cua chinh bo dot bien
    import contextlib
    import io
    buf = io.StringIO()
    f0 = fails
    with contextlib.redirect_stdout(buf):
        ca_dot_bien()
    if fails > f0:
        print("\n".join(x for x in buf.getvalue().splitlines() if x.startswith("SAI  (3)")))
    # Hai nhanh tren mot dong: test_run_all ca 17 doc tinh dong ket qua
    print("DAT — 0 loi (%d ca)" % total if not fails else "HONG — %d loi (%d ca)" % (fails, total))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
