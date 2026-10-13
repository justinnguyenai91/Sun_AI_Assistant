# -*- coding: utf-8 -*-
"""B64-8 — mot luat ky mo (thang_da_qua / thang_dong / ky_con_chay) va ky mac dinh H27 b (dau thang VN -> HOM NAY VN)
o gio_vn. 0 Groq / 0 MES.

  (1) ca tinh tay 4 ham (ranh 00:00 VN = 17:00 UTC, 31/12 -> nam moi, 29/02 nhuan, thang hong)
  (2) so cu/moi: month_closed cu (chep nguyen van truoc B64-8) == dw_reader.month_closed moi tren luoi
      24 thang x 12 moc gio x 4 snap + chuoi thang la
  (3) cho goi: _ensure_time_range (to = hom nay, giu time_defaulted), admin _range, mes_gateway TTL,
      bat_thuong.kiem_ky, time_expressions.is_open
  (4) gac grep (XONG KHI cua ke hoach)
  (5) dot bien gio_vn (to ve cuoi thang, bo snap, >= thanh >, bo doi mui gio) -> bo ca (1) phai HONG

Chay:  python tests/test_b64_8.py   (tu thu muc Backend)
"""
import datetime as dt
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

from app.dw import gio_vn  # noqa: E402

fails = 0
total = 0
UTC = dt.timezone.utc
VN = dt.timezone(dt.timedelta(hours=7))
_ORIG = gio_vn.bay_gio
D = dt.date


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def dat_gio(utc):
    gio_vn.bay_gio = lambda now=None: _ORIG(now if now is not None else utc)


def u(y, m, d, hh=0, mm=0):
    return dt.datetime(y, m, d, hh, mm, tzinfo=UTC)


def v(y, m, d, hh=0, mm=0):
    return dt.datetime(y, m, d, hh, mm, tzinfo=VN)


# ---------------------------------------------------------------- (1) ca tinh tay (tham so g: module that hoac dot bien)
def ca_tay(g, chk):
    kmd = [
        (v(2026, 10, 13, 10), (D(2026, 10, 1), D(2026, 10, 13))),
        (v(2026, 10, 1, 0, 0), (D(2026, 10, 1), D(2026, 10, 1))),
        (v(2026, 12, 31, 23, 59), (D(2026, 12, 1), D(2026, 12, 31))),
        (u(2026, 12, 31, 17, 0), (D(2027, 1, 1), D(2027, 1, 1))),        # 00:00 VN nam moi
        (u(2026, 12, 31, 16, 59), (D(2026, 12, 1), D(2026, 12, 31))),     # 23:59 VN
        (v(2028, 2, 29, 12), (D(2028, 2, 1), D(2028, 2, 29))),
        (D(2026, 10, 13), (D(2026, 10, 1), D(2026, 10, 13))),             # date tran
    ]
    for now, mong in kmd:
        got = g.ky_mac_dinh(now)
        chk("ky_mac_dinh(%s) = %s (got %s)" % (now, mong, got), got == mong)
        chk("ky_mac_dinh(%s): to khong o tuong lai" % now, got[1] <= g._ngay_vn(now))

    tdq = [
        ("2026-09", v(2026, 9, 30, 23, 59), False),
        ("2026-09", v(2026, 10, 1, 0, 0), True),
        ("2026-09", u(2026, 9, 30, 16, 59), False),
        ("2026-09", u(2026, 9, 30, 17, 0), True),
        ("2026-10", v(2026, 10, 13, 9), False),
        ("2026-12", u(2026, 12, 31, 17, 0), True),
        ("2026-12", u(2026, 12, 31, 16, 59), False),
        ("2028-02", D(2028, 2, 29), False),
        ("2028-02", D(2028, 3, 1), True),
        ("2026-13", v(2027, 6, 1), False),
        ("2026-00", v(2027, 6, 1), False),
        ("", v(2027, 6, 1), False),
        (None, v(2027, 6, 1), False),
        ("2026-9", v(2027, 6, 1), False),
        ("9999-12", D(9999, 12, 31), False),       # khong co ngay 1 thang sau -> khong no
        (" 2026-09 ", v(2026, 10, 2), True),
        ("\xa02026-09", v(2026, 10, 2), True),      # NBSP bi strip nhu ham cu
        ("2026-09​", v(2026, 10, 2), False),   # zero-width khong phai khoang trang -> thang hong
    ]
    for m, now, mong in tdq:
        chk("thang_da_qua(%r, %s) = %s" % (m, now, mong), g.thang_da_qua(m, now) is mong)

    now13 = v(2026, 10, 13, 9)
    td = [
        ("2026-09", now13, D(2026, 10, 12), True),
        ("2026-09", now13, D(2026, 10, 1), True),
        ("2026-09", now13, D(2026, 9, 30), False),
        ("2026-09", now13, None, False),
        ("2026-12", v(2027, 1, 1, 0, 0), D(2027, 1, 1), True),
        ("2026-12", v(2026, 12, 31, 23, 59), D(2026, 12, 31), False),
        ("2026-12", v(2026, 12, 31, 23, 59), D(2027, 1, 1), False),        # snap moi ma dong ho chua qua thang
        ("2026-12", u(2026, 12, 31, 17, 0), D(2027, 1, 1), True),
        ("2026-10", now13, D(2026, 10, 12), False),
        ("2026-09", D(2026, 10, 13), D(2026, 10, 12), False),             # now phai la datetime (luat cu)
        ("2026-13", now13, D(2027, 1, 1), False),
    ]
    for m, now, snap, mong in td:
        chk("thang_dong(%r, %s, %s) = %s" % (m, now, snap, mong), g.thang_dong(m, now, snap) is mong)

    hn = D(2026, 10, 13)
    kcc = [
        (D(2026, 10, 13), True), (D(2026, 10, 12), False), (D(2026, 10, 31), True),
        ("2026-10-13", True), ("2026-10-12", False), ("2026-10-31", True),
        (dt.datetime(2026, 10, 13, 1), True), (None, False), ("", False),
    ]
    for to, mong in kcc:
        chk("ky_con_chay(%r, 13/10) = %s" % (to, mong), g.ky_con_chay(to, hn) is mong)


def case_tay():
    ca_tay(gio_vn, check)
    # Khong truyen now: theo dong ho gia (giong cach cac dich vu goi)
    dat_gio(u(2026, 10, 13, 3))
    check("ky_mac_dinh() 13/10 -> (10-01, 10-13)", gio_vn.ky_mac_dinh() == (D(2026, 10, 1), D(2026, 10, 13)))
    check("thang_da_qua('2026-09') 13/10", gio_vn.thang_da_qua("2026-09") is True)
    check("thang_da_qua('2026-10') 13/10", gio_vn.thang_da_qua("2026-10") is False)
    check("ky_con_chay('2026-10-13') 13/10", gio_vn.ky_con_chay("2026-10-13") is True)
    dat_gio(u(2026, 12, 31, 17, 0))
    check("ky_mac_dinh() 17:00 UTC 31/12 -> 01/01", gio_vn.ky_mac_dinh() == (D(2027, 1, 1), D(2027, 1, 1)))
    check("thang_da_qua('2026-12') 00:00 VN 01/01", gio_vn.thang_da_qua("2026-12") is True)


# ---------------------------------------------------------------- (2) so cu/moi month_closed
def _old_next_month_start(month):
    m = re.fullmatch(r"(\d{4})-(\d{2})", str(month or "").strip())
    if not m or not 1 <= int(m.group(2)) <= 12:
        return None
    y, mo = int(m.group(1)), int(m.group(2))
    return dt.date(y + 1, 1, 1) if mo == 12 else dt.date(y, mo + 1, 1)


def old_month_closed(month, now_vn, snap):
    """Chep nguyen van dw_reader.month_closed truoc B64-8."""
    nxt = _old_next_month_start(month)
    if nxt is None or snap is None or not isinstance(now_vn, dt.datetime):
        return False
    now_d = (now_vn.astimezone(VN) if now_vn.tzinfo else now_vn).date()
    return now_d >= nxt and snap >= nxt


def case_so_cu_moi():
    from app.adapters import dw_reader
    thang = ["%04d-%02d" % (y, m) for y in (2025, 2026) for m in range(1, 13)]
    moc = [
        u(2025, 1, 31, 16, 59), u(2025, 1, 31, 17, 0), u(2025, 6, 30, 17, 0), u(2025, 12, 31, 16, 59),
        u(2025, 12, 31, 17, 0), u(2026, 2, 28, 17, 0), u(2026, 9, 30, 16, 59), u(2026, 9, 30, 17, 0),
        v(2026, 10, 13, 9), dt.datetime(2026, 11, 1, 0, 0), dt.datetime(2026, 12, 31, 23, 59), u(2027, 1, 1, 0, 0),
    ]
    snaps = [None, D(2025, 6, 30), D(2026, 10, 1), D(2027, 1, 1)]
    n = lech = 0
    for m in thang:
        for t in moc:
            for s in snaps:
                n += 1
                if dw_reader.month_closed(m, t, s) != old_month_closed(m, t, s):
                    lech += 1
                    if lech <= 5:
                        print("   lech:", m, t, s)
    check("so cu/moi month_closed: %d to hop, lech %d" % (n, lech), n == 24 * 12 * 4 and lech == 0)
    la = ["", None, "2026-13", "2026-00", "2026-9", " 2026-09 ", "\xa02026-09", "2026-09-01", "abcd-ef", 202609,
          "２０２６-０９", "+026-09", "2026-+9", "2026_09", "2026-09\n", "-2026-09"]
    for m in la:
        for t in (v(2026, 10, 13, 9), D(2026, 10, 13), "2026-10-13", None):
            check("so cu/moi chuoi la %r / %r" % (m, t),
                  dw_reader.month_closed(m, t, D(2026, 10, 12)) == old_month_closed(m, t, D(2026, 10, 12)))
    # Ham cu no ValueError o 9999-12 (date(10000,...)); ham moi coi la mo — cai thien co chu dich
    check("9999-12 khong no, coi la mo", dw_reader.month_closed("9999-12", v(9999, 12, 31), D(9999, 12, 31)) is False)


# ---------------------------------------------------------------- (3) cho goi
def case_cho_goi():
    from app.planner import decision_engine as DE
    from app.planner import time_expressions as TE
    from app import admin_api
    from app.adapters import mes_gateway
    from app.dw import bat_thuong as BT

    for utc, f, t in [(u(2026, 10, 13, 3), "2026-10-01", "2026-10-13"),
                      (u(2026, 12, 31, 17, 0), "2027-01-01", "2027-01-01"),
                      (u(2026, 9, 30, 16, 59), "2026-09-01", "2026-09-30"),
                      (u(2028, 2, 28, 17, 0), "2028-02-01", "2028-02-29")]:
        dat_gio(utc)
        tag = utc.isoformat()
        p = DE._ensure_time_range({"entity": "production", "filters": {"factoryCode": "FAC01"}})
        check("_ensure_time_range %s -> %s..%s (got %s)" % (tag, f, t, p["filters"]),
              (p["filters"]["from"], p["filters"]["to"]) == (f, t))
        check("_ensure_time_range %s giu time_defaulted" % tag, p.get("time_defaulted") == {"from": f, "to": t})
        check("admin _range(None, None) %s -> (%s, %s)" % (tag, f, t), admin_api._range(None, None) == (f, t))
        # Ky nguoi goi gui du thi khong dung
        q = DE._ensure_time_range({"entity": "production", "filters": {"from": "2026-01-01", "to": "2026-01-31"}})
        check("_ensure_time_range ky co san khong doi %s" % tag,
              q["filters"] == {"from": "2026-01-01", "to": "2026-01-31"} and "time_defaulted" not in q)

    dat_gio(u(2026, 10, 13, 3))
    check("ttl to thang truoc -> closed", mes_gateway._ttl_for({"to": "2026-09-30"}) == 86400)
    check("ttl to hom nay -> live", mes_gateway._ttl_for({"to": "2026-10-13"}) == 300)
    check("ttl to 2026-9-30 (thang 1 so) -> closed nhu cu", mes_gateway._ttl_for({"to": "2026-9-30"}) == 86400)
    check("ttl to rac -> live", mes_gateway._ttl_for({"to": "2026-xx-01"}) == 300)

    hn = D(2026, 10, 13)
    try:
        BT.kiem_ky("2026-09-30", "2026-09-30", hn)
        ok = True
    except BT.BatThuongError as e:
        ok = "chua dong" not in str(e)
    check("bat_thuong: den 30/09 luc 13/10 la thang da dong", ok)
    for den in ("2026-10-01", "2026-10-13"):
        try:
            BT.kiem_ky(den, den, hn)
            msg = ""
        except BT.BatThuongError as e:
            msg = str(e)
        check("bat_thuong: den %s luc 13/10 -> chan thang chua dong" % den, "chua dong" in msg)
    try:
        BT.kiem_ky("2026-09-30", "2026-09-30", D(2026, 9, 30))
        msg = ""
    except BT.BatThuongError as e:
        msg = str(e)
    check("bat_thuong: den 30/09 luc 30/09 -> chan", "chua dong" in msg)

    check("is_open to = hom nay", TE.is_open({"to": "2026-10-13"}, hn) is True)
    check("is_open to = hom qua", TE.is_open({"to": "2026-10-12"}, hn) is False)
    check("is_open khong to", TE.is_open({"from": "2026-10-01"}, hn) is False)


# ---------------------------------------------------------------- (4) gac grep
def _src(rel):
    with open(os.path.join(BACKEND, rel), encoding="utf-8") as fh:
        return fh.read()


def _py_files():
    for goc, _d, files in os.walk(os.path.join(BACKEND, "app")):
        for fn in files:
            if fn.endswith(".py"):
                p = os.path.join(goc, fn)
                yield os.path.relpath(p, BACKEND).replace(os.sep, "/"), p


def case_grep():
    cho_phep = {"app/dw/gio_vn.py", "app/planner/time_expressions.py", "app/adapters/tra_kho_llm.py"}
    for rel, p in _py_files():
        with open(p, encoding="utf-8") as fh:
            for i, ln in enumerate(fh, 1):
                code = ln.split("#", 1)[0]
                if "replace(day=1)" in code and rel not in cho_phep:
                    check("replace(day=1) moi: %s:%d %s — dung gio_vn.ky_mac_dinh" % (rel, i, ln.strip()), False)
                if re.search(r"month_closed\(.*_date\.max", code):
                    check("month_closed(..., _date.max): %s:%d — dung gio_vn.thang_da_qua" % (rel, i), False)
                if re.search(r"utcnow\(\)\s*\+\s*timedelta\(hours=7\)", code):
                    check("utcnow()+7h: %s:%d — dung gio_vn" % (rel, i), False)
    check("decision_engine khong monthrange", "monthrange" not in _src("app/planner/decision_engine.py"))
    for rel in ("app/adapters/supply_service.py", "app/adapters/mes_gateway.py"):
        check("%s khong strftime(\"%%Y-%%m\")" % rel, 'strftime("%Y-%m")' not in _src(rel))
    dr = _src("app/adapters/dw_reader.py")
    check("dw_reader.month_closed goi gio_vn.thang_dong",
          re.search(r"def month_closed\([^)]*\)[^:]*:(?:.|\n){0,400}?return gio_vn\.thang_dong\(", dr) is not None)
    te = _src("app/planner/time_expressions.py")
    check("time_expressions.is_open goi gio_vn.ky_con_chay",
          re.search(r"def is_open\((?:.|\n){0,300}?gio_vn\.ky_con_chay\(", te) is not None)
    check("decision_engine dung gio_vn.ky_mac_dinh", "gio_vn.ky_mac_dinh()" in _src("app/planner/decision_engine.py"))
    for rel in ("app/admin_api.py", "app/adapters/oee_service.py", "app/adapters/wh_service.py",
                "app/adapters/views_service.py", "app/adapters/supply_service.py"):
        check("%s dung gio_vn.ky_mac_dinh" % rel, "gio_vn.ky_mac_dinh()" in _src(rel))
    # Chi datetime (khong ca re): drive_fetch nap gio_vn voi stdlib toi thieu (test_drive_fetch 7l)
    check("gio_vn chi import datetime",
          re.findall(r"^\s*((?:from|import)\s+\S+)", _src("app/dw/gio_vn.py"), re.M) == ["import datetime"])
    check("dw_reader khong nhac toi tra_kho (gac B10s1)", "tra_kho" not in _src("app/adapters/dw_reader.py"))
    # Mau grep bat duoc dang da xoa (tu kiem)
    check("mau grep bat utcnow()+7h", re.search(r"utcnow\(\)\s*\+\s*timedelta\(hours=7\)",
                                                "(datetime.utcnow() + timedelta(hours=7)).date()") is not None)


# ---------------------------------------------------------------- (5) dot bien
DOT_BIEN = [
    ("to ve cuoi thang", "return d.replace(day=1), d",
     "return d.replace(day=1), d.replace(day=__import__('calendar').monthrange(d.year, d.month)[1])"),
    ("bo snap", "return thang_da_qua(month, now_vn) and snap >= nxt", "return thang_da_qua(month, now_vn)"),
    ("thang_da_qua > thay >=", "_ngay_vn(now) >= nxt", "_ngay_vn(now) > nxt"),
    ("ky_con_chay > thay >=", "return to >= t", "return to > t"),
    ("bo doi mui gio", "(now.astimezone(VN) if now.tzinfo is not None else now).date()", "now.date()"),
    ("ky_mac_dinh lay ngay may", "d = _ngay_vn(now)", "d = dt.date.today()"),
]


def case_dot_bien():
    src = _src("app/dw/gio_vn.py")
    for ten, cu, moi in DOT_BIEN:
        if src.count(cu) != 1:
            check("dot bien '%s': chuoi goc xuat hien %d lan (can 1)" % (ten, src.count(cu)), False)
            continue
        mod = types.ModuleType("gio_vn_dot_bien")
        exec(compile(src.replace(cu, moi), "gio_vn_dot_bien", "exec"), mod.__dict__)
        loi = []
        try:
            ca_tay(mod, lambda _n, c: loi.append(1) if not c else None)
        except Exception:  # noqa: BLE001 — dot bien lam no cung tinh la bat duoc
            loi.append(1)
        check("dot bien '%s' bi bat (%d ca sai)" % (ten, len(loi)), len(loi) > 0)


CASES = (case_tay, case_so_cu_moi, case_cho_goi, case_grep, case_dot_bien)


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
