# -*- coding: utf-8 -*-
"""B61 — "hom nay" cua app la ngay VN (+07), khong phai ngay cua may 113 (UTC). 0 Groq / 0 MES.

Su co: 21:19 UTC 10/10 = 04:19 VN 11/10 -> hoi "hom nay" (11/10) bi bao "Ky ... chua den" vi date.today() con 10/10;
prompt tong hop ghi "HOM NAY: 2026-10-10"; T04 ghi "tinh den 04:19 ngay 31-10" (lay d_to cua ky thay vi hom nay).

  (1) gio quanh moc: 16:59 / 17:00 / 23:59 UTC hom truoc va 00:00 UTC (= 23:59 / 00:00 / 06:59 / 07:00 VN)
  (2) _empty_result_message: ky = hom nay VN khong "chua den"; ky = mai VN van "chua den"; vi/en/ko; FAC01 + DJVN1
  (3) _qa_user_message: HOM NAY / TODAY = ngay VN
  (4) _open_period_note: "tinh den HH:MM ngay <hom nay VN>" (khong phai d_to), vi/en/ko; ky dong -> None
  (5) ranh nam 31/12 -> 01/01, ranh thang 30/09 -> 01/10, thang 2 nam nhuan: _ensure_time_range + query_builder
  (6) grep: app/ (ngoai app/dw) khong them date.today() / datetime.now() / utcnow() ngoai danh sach GIU

Chay:  python tests/test_b61_hom_nay_vn.py   (tu thu muc Backend)
"""
import datetime as dt
import os
import re
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
# app.app doc env luc import; dat gia de khong cham Groq / MES that
for k, v in (("BACKEND", "groq"), ("API_KEYS", "x"), ("RATE_LIMIT", "10"), ("ALLOW_ORIGINS", "x"), ("PORT", "1"),
             ("GROQ_API_KEY", ""), ("MES_BASE_URL", "http://127.0.0.1:9")):
    os.environ.setdefault(k, v)

from app.dw import gio_vn  # noqa: E402
from app.app import _empty_result_message as EMPTY  # noqa: E402
from app.ai import synthesis as S  # noqa: E402
from app.planner import decision_engine as DE  # noqa: E402
from app.planner.query_builder import QueryBuilder  # noqa: E402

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


def dat_gio(utc):
    """Gia 'bay gio' = moc UTC cho truoc; hom_nay() goi bay_gio() trong module nen cung theo."""
    gio_vn.bay_gio = lambda now=None: _ORIG(now if now is not None else utc)


def u(y, m, d, hh, mm):
    return dt.datetime(y, m, d, hh, mm, tzinfo=UTC)


def plan(frm, to, fac="FAC01", entity="defect"):
    return {"entity": entity, "filters": {"factoryCode": fac, "from": frm, "to": to}}


FUT = ("chưa đến", "in the future", "아직 오지 않아")  # BAI56: ko day du (truoc: ko ra cau tieng Anh)


def tuong_lai(msg):
    return any(x in msg for x in FUT)


# ---------------------------------------------------------------- (1)(2)(3)(4) moc gio
MOC = [
    # (UTC, ngay VN mong doi, HH:MM VN)
    (u(2026, 10, 10, 16, 59), "2026-10-10", "23:59"),
    (u(2026, 10, 10, 17, 0), "2026-10-11", "00:00"),
    (u(2026, 10, 10, 21, 19), "2026-10-11", "04:19"),   # dung luc su co
    (u(2026, 10, 10, 23, 59), "2026-10-11", "06:59"),
    (u(2026, 10, 11, 0, 0), "2026-10-11", "07:00"),
]


def case_moc():
    for utc, ngay, hhmm in MOC:
        dat_gio(utc)
        tag = "%s UTC" % utc.strftime("%d/%m %H:%M")
        check("(1) %s: hom_nay = %s (%s)" % (tag, ngay, gio_vn.hom_nay()), gio_vn.hom_nay().isoformat() == ngay)
        mai = (dt.date.fromisoformat(ngay) + dt.timedelta(days=1)).isoformat()
        for fac in ("FAC01", "DJVN1"):
            for loc in ("vi", "en", "ko"):
                m = EMPTY(plan(ngay, ngay, fac), loc)
                check("(2) %s %s %s: ky hom nay VN khong 'chua den' (%s)" % (tag, fac, loc, m), not tuong_lai(m))
                check("(2) %s %s %s: ky hom nay van 'chua ket thuc'" % (tag, fac, loc),
                      ("chưa kết thúc" in m) if loc == "vi" else (("아직 끝나지 않았" in m) if loc == "ko" else ("still open" in m)))
                m = EMPTY(plan(mai, mai, fac), loc)
                check("(2) %s %s %s: ky ngay mai VN van 'chua den' (%s)" % (tag, fac, loc, m), tuong_lai(m))
        q = S._qa_user_message("hom nay?", [], True, None, "x", None)
        check("(3) %s vi: 'HÔM NAY: %s'" % (tag, ngay), q.startswith("HÔM NAY: " + ngay + "\n"))
        for is_vi_en in (False,):  # en va ko deu di nhanh is_vi=False
            q = S._qa_user_message("today?", [], is_vi_en, None, "x", None)
            check("(3) %s en/ko: 'TODAY: %s'" % (tag, ngay), q.startswith("TODAY: " + ngay + "\n"))
        src = {"from": "2026-10-01", "to": "2026-10-31"}   # moi moc trong MOC deu roi vao thang 10 VN
        for is_vi, mau in ((True, "tinh den %s ngay %s"), (False, "up to %s on %s")):
            n = S._open_period_note(src, is_vi) or ""
            check("(4) %s %s: '%s' (%s)" % (tag, "vi" if is_vi else "en/ko", mau % (hhmm, ngay), n[:90]),
                  (mau % (hhmm, ngay)) in n)
            check("(4) %s %s: khong lay d_to %s lam ngay" % (tag, "vi" if is_vi else "en/ko", src["to"]),
                  src["to"] == ngay or (mau % (hhmm, src["to"])) not in n)
        # ky trong ngay (from = to = hom nay VN) van la ky mo
        n = S._open_period_note({"from": ngay, "to": ngay}, True) or ""
        check("(4) %s: ky = hom nay VN -> co ghi chu ky mo" % tag, ("tinh den %s ngay %s" % (hhmm, ngay)) in n)
        # ky da dong (hom qua VN) -> None, cham KPI binh thuong. B65-3d L2: ngay SX 06:00->06:00 — truoc 06:00 VN
        # ngay SX hom qua con chay -> ky hom qua van MO (co ghi chu), tu 06:00 moi dong.
        hq = (dt.date.fromisoformat(ngay) - dt.timedelta(days=1)).isoformat()
        for is_vi in (True, False):
            n = S._open_period_note({"from": hq, "to": hq}, is_vi)
            if hhmm < "06:00":
                check("(4) %s: truoc 06:00 ngay SX %s con chay -> ky mo (%r)" % (tag, hq, n), n is not None)
            else:
                check("(4) %s: ky dong (to=%s) -> None" % (tag, hq), n is None)


# ---------------------------------------------------------------- (5) ranh nam / thang / nhuan
def mac_dinh_thang(entity="production", fac="FAC01"):
    p = DE._ensure_time_range({"entity": entity, "filters": {"factoryCode": fac}})
    return p["filters"]["from"], p["filters"]["to"]


def case_ranh():
    qb = QueryBuilder.__new__(QueryBuilder)
    BIEN = [
        # (UTC, ngay VN, from thang, to) — B64-8 / H27 b: to = HOM NAY VN, khong con la cuoi thang
        (u(2026, 12, 31, 16, 59), "2026-12-31", "2026-12-01", "2026-12-31"),
        (u(2026, 12, 31, 17, 0), "2027-01-01", "2027-01-01", "2027-01-01"),
        (u(2026, 9, 30, 18, 0), "2026-10-01", "2026-10-01", "2026-10-01"),
        (u(2026, 9, 30, 16, 59), "2026-09-30", "2026-09-01", "2026-09-30"),
        (u(2028, 2, 28, 17, 0), "2028-02-29", "2028-02-01", "2028-02-29"),
        (u(2028, 2, 29, 17, 0), "2028-03-01", "2028-03-01", "2028-03-01"),
        (u(2027, 2, 28, 17, 0), "2027-03-01", "2027-03-01", "2027-03-01"),
        (u(2026, 10, 13, 3, 0), "2026-10-13", "2026-10-01", "2026-10-13"),
    ]
    for utc, ngay, f, t in BIEN:
        dat_gio(utc)
        tag = "%s UTC" % utc.strftime("%d/%m/%Y %H:%M")
        check("(5) %s: hom_nay %s" % (tag, ngay), gio_vn.hom_nay().isoformat() == ngay)
        for fac in ("FAC01", "DJVN1"):
            got = mac_dinh_thang(fac=fac)
            check("(5) %s %s: thang mac dinh %s..%s (%r)" % (tag, fac, f, t, got), got == (f, t))
        r = qb._time_range_to_from_to({"value": 1, "unit": "month"})
        check("(5) %s: query_builder 1 thang -> to %s (%r)" % (tag, ngay, r), bool(r) and r.get("to") == ngay)
        m = EMPTY(plan(ngay, ngay), "vi")
        check("(5) %s: hoi 'hom nay' %s khong 'chua den'" % (tag, ngay), not tuong_lai(m))
        n = S._open_period_note({"from": f, "to": t}, True) or ""
        check("(5) %s: ghi chu ky mo lay ngay %s" % (tag, ngay), (" ngay %s." % ngay) in n)
        # ky thang truoc (theo ngay VN) da dong — B65-3d L2: truoc 06:00 VN ngay SX cuoi thang truoc con chay -> mo
        truoc = (dt.date.fromisoformat(f) - dt.timedelta(days=1))
        n = S._open_period_note({"from": truoc.replace(day=1).isoformat(), "to": truoc.isoformat()}, True)
        if (utc + dt.timedelta(hours=7)).hour < 6 and truoc == dt.date.fromisoformat(ngay) - dt.timedelta(days=1):
            check("(5) %s: truoc 06:00 ngay SX %s con chay -> thang truoc mo (%r)" % (tag, truoc, n), n is not None)
        else:
            check("(5) %s: thang truoc %s da dong" % (tag, truoc), n is None)


# ---------------------------------------------------------------- (6) grep chan cho moi
# Moi lan doi danh sach nay phai co ly do: con lai deu la moc luu DB / tuoi ngu canh (UTC nhat quan), khong phai "hom nay".
GIU = {
    "app/history.py": 2,                     # utcnow() updated_at / moc so sanh trong DB
    "app/planner/context_manager.py": 2,     # 2 utcnow() ghi updated_at; tuoi ngu canh doc tu gio_vn.bay_gio (KHOAN-NHOM-0811-V7, phan S2 08/11 20:35: bot mot cho lay gio)
    "app/ca_nhan.py": 1,                     # utcnow() so voi cot DB UTC
    # B64-5: semantic_resolver bo nhanh truoc/sau ngay (date.today() +/- 100 / 10 nam) -> khong con cho GIU
    # B64-8: admin_api feedback_list bo (utcnow() + 7h).date() -> gio_vn.ky_mac_dinh() -> khong con cho GIU
    "app/app.py": 1,                         # _started_at = utcnow(): moc uptime, khong phai ngay
}
MAU = re.compile(r"\.today\(\)|\bdate\.today\b|\.now\(\s*\)|\.utcnow\(\)|\btime\.localtime\(")


def case_grep():
    app_dir = os.path.join(BACKEND, "app")
    dem = {}
    for goc, _dirs, files in os.walk(app_dir):
        rel_goc = os.path.relpath(goc, BACKEND).replace(os.sep, "/")
        if rel_goc == "app/dw" or rel_goc.startswith("app/dw/"):
            continue  # job dem: tu dung gio_vn / datetime.now(VN)
        for fn in files:
            if not fn.endswith(".py"):
                continue
            rel = rel_goc + "/" + fn
            with open(os.path.join(goc, fn), encoding="utf-8") as fh:
                for i, ln in enumerate(fh, 1):
                    code = ln.split("#", 1)[0]
                    if MAU.search(code):
                        dem[rel] = dem.get(rel, 0) + 1
                        if rel not in GIU:
                            check("(6) %s:%d dung ngay/gio cua may, dung gio_vn: %s" % (rel, i, ln.strip()), False)
    for rel, n in GIU.items():
        check("(6) %s: %d cho GIU (thay %d) — them cho moi thi dung gio_vn" % (rel, n, dem.get(rel, 0)),
              dem.get(rel, 0) == n)
    check("(6) mau grep bat duoc ca 'date.today()' lan '_dt.utcnow()' va 'datetime.now()'",
          all(MAU.search(x) for x in ("date.today()", "_dt.utcnow()", "datetime.now()", "_date.today()")))
    check("(6) mau grep khong bat datetime.now(VN) co mui gio", not MAU.search("datetime.now(VN)"))


CASES = (case_moc, case_ranh, case_grep)


def main():
    for fn in CASES:
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            check("%s vo %r" % (fn.__name__, e), False)
        finally:
            gio_vn.bay_gio = _ORIG
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
