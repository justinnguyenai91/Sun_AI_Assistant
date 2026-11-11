# -*- coding: utf-8 -*-
"""B53b2 — kiem thu doc lap VONG 3 (sau sua v2). Khong Groq / MES / Redis / DB that.

Tap trung vao month_span (viet tat T.. va day du "thang ..") theo app/planner/time_expressions.py
+ app/config/time_expressions.yaml. Kiem theo NHOM dau vao (moi noi, hoa/thuong, co/khong nam,
co/khong so 0, lien ke T1/T8..T12, vat nam, ky tu la) va kiem luong HOI LAI thuc su duoc goi khi
find() tra None (_needs_period_question / _has_period trong app.py).

T1. Cap/ba/bon thang VIET TAT voi moi noi ("-", "en dash", "den", "toi", "->", "va", ",", "/", cach
    trang), co/khong nam, co/khong so 0, hoa/thuong — da DAT tu tester2 (giu lai vai ca chinh, khong
    lap het).
T2. Dang day du "thang X den/toi/- thang Y" KHONG co "tu" dau cau: tester2/v2 chi sua nhanh viet tat,
    nhanh "thang" day du van mat ve (chi lay thang dau, im lang) — PHAI SUA.
T3. Noi "->" (ASCII arrow) duoc ho tro o date_range nhung KHONG duoc ho tro o month_span (viet tat) —
    PHAI SUA (tester duoc giao ro "->" la mot noi phai kiem).
T4. Vat nam / dao chieu CO nam ro rang ("thang 9/2026 den thang 7/2026", "T9/2026-T7/2026"): swap
    (a, b) theo NGAY thay vi tinh lai bien thang -> ra khoang vo nghia (vd 31/07-01/09) — PHAI SUA.
T5. Dao chieu KHONG nam, cach > 6 thang, nhanh "thang" DAY DU (khong abbr): v2 chi gan _HOI_LAI cho
    nhanh viet tat (params.get("abbr")); nhanh day du van tinh lang thanh khoang 11 thang vat nam,
    khong hoi lai — PHAI SUA (bat doi xung voi fix v2 cho "T9-T7").
T6. find() tra None (cac ca mo ho) -> _needs_period_question/_has_period trong app.py phai thuc su
    hoi lai (khong co nhanh am tham bo qua).
M. Dot bien tren BAN CHEP trong tempfile.mkdtemp(): bo guard chong "T2..T7 mo ho" trong ban chep ->
    "T2-T6" phai thanh thang (xac nhan ca T1 khong phai PASS vo can).

Chay:  python tests/test_b53b2_tester3.py   (tu thu muc Backend).
"""
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

API_KEY = "khoa-thu-b53b2t3"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokB53b2t3-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b53b2t3:x@127.0.0.1:1/khong_co",
}
os.environ.update(ENV)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import time_expressions as te  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def nen(name, cond):
    if not cond:
        print("NEN ", name)


HN = date(2026, 10, 6)


def ky(s):
    r = te.find(s, HN)
    return (r.get("key"), r.get("from"), r.get("to")) if r else None


def la_thang(r):
    return bool(r) and str(r[0]).startswith("month")


# ============================================================================ T1. viet tat, moi noi
def phan_t1():
    NOI_RO = ("-", "–", "đến", "tới", "->", "và", ",", "/", " ")
    for noi in NOI_RO:
        s = "T8%sT9" % noi if noi != "/" else "T8 đến T9"  # "/" danh cho nam, bo qua o day
        r = ky(s)
        check("T1 noi %r giua T8..T9 van la thang 08-09 (%s)" % (noi, r),
              r == ("month_span", "2026-08-01", "2026-09-30"))
    # co nam, co so 0, hoa/thuong
    check("T1b 'T02-T06' co so 0 -> thang", ky("T02-T06") == ("month_span", "2026-02-01", "2026-06-30"))
    check("T1c 't8-t9' thuong -> thang", ky("t8-t9") == ("month_span", "2026-08-01", "2026-09-30"))
    check("T1d 'T2/2026-T6/2026' co nam -> thang", ky("T2/2026-T6/2026") == ("month_span", "2026-02-01", "2026-06-30"))
    check("T1e liet ke 4 thang 'T8,T9,T10,T11' lay du", ky("T8,T9,T10,T11") == ("month_span", "2026-08-01", "2026-11-30"))
    # T2..T7 tran khong nam/so 0 -> mo ho -> hoi lai (khong la thang), moi kieu noi
    for noi in ("-", "–", "đến", "tới", "và", ",", " "):
        s = "T2%sT6" % noi
        r = ky(s)
        check("T1f noi %r giua T2..T6 (mo ho thu) khong tu thanh thang (%s)" % (noi, r), not la_thang(r))


# ============================================================================ T2. "thang X den thang Y" day du, khong "tu"
def phan_t2():
    for s in ("tháng 2 đến tháng 6", "tháng 2 tới tháng 6", "tháng 2 - tháng 6", "tháng 2 – tháng 6",
              "Tháng 2 Đến Tháng 6", "tháng 2 đến tháng 6 năm 2026", "tháng 2/2026 đến tháng 6/2026"):
        r = ky(s)
        check("T2 %r phai la khoang 02-06, khong duoc chi lay thang 2 (%s)" % (s, r),
              r is not None and r[0] == "month_span" and r[2] not in (r[1],) and r[2].endswith("06-30"))


# ============================================================================ T3. "->" ASCII arrow
def phan_t3():
    for s in ("T8->T9", "T8 -> T9", "sản lượng T8 -> T9"):
        r = ky(s)
        check("T3 %r noi '->' phai la khoang 08-09, khong duoc roi rung ve T8 don (%s)" % (s, r),
              r == ("month_span", "2026-08-01", "2026-09-30"))


# ============================================================================ T4. vat nam / dao chieu CO nam
def phan_t4():
    for s in ("tháng 9/2026 đến tháng 7/2026", "T9/2026-T7/2026", "T9/2026 đến T7/2026",
              "T8/2026 đến T6"):
        r = ky(s)
        # dung: hoac hoi lai (None), hoac THUC SU la khoang thang (key=month_span) dung thu tu ngay
        # (mung-1 thang dau den cuoi-thang thang cuoi) — khong duoc "troi" ve mot moc don (month/month_year)
        # roi vo tinh thoa dieu kien ngay dep.
        ok = r is None or (r[0] == "month_span" and len(r[1]) == 10 and len(r[2]) == 10 and r[1] <= r[2]
                            and r[1].endswith("-01") and r[2][-2:] in ("28", "29", "30", "31"))
        check("T4 %r dao chieu co nam khong duoc ra khoang ngay vo nghia / troi ve moc don (%s)" % (s, r), ok)


# ============================================================================ T5. dao chieu KHONG nam, day du (khong abbr)
def phan_t5():
    for s in ("từ tháng 9 đến tháng 7", "tháng 9 và tháng 7"):
        r = ky(s)
        check("T5 %r dao chieu >6 thang khong nam (dang day du) phai hoi lai nhu nhanh viet tat (%s)"
              % (s, r), r is None)
    # B53b2b: 11 -> 2 chi vat 4 thang (<= 6), cung luat "T12 va T1"/"T11-T2" (chi_ra_top H5c) va
    # test_time_expressions ("tu thang 11 den thang 2" -> 11/2025-02/2026). Ban dau ghi None la nham.
    for s in ("từ tháng 11 đến tháng 2",):
        r = ky(s)
        check("T5 %r vat nam 4 thang (<=6) -> 11/2025-02/2026 (%s)" % (s, r),
              r == ("month_span", "2025-11-01", "2026-02-28"))
    # B65-8 (H34 chu SP 14/10): "va" giua hai thang khong lien = hai ky rieng, find() None (tam hoi lai)
    s = "tháng 11 và tháng 2"
    hs = te.hieu_thoi_gian(s, HN)
    check("T5 %r -> 2 ky roi (%s, %s)" % (s, ky(s), hs), ky(s) is None
          and [x.get("nhom") for x in hs] == ["roi", "roi"] and hs[0]["from"] == "2025-11-01" and hs[1]["to"] == "2026-02-28")


# ============================================================================ T6. find() None -> luong hoi lai thuc su
def phan_t6():
    import app.app as appmod
    for s in ("T2-T6", "T9-T7", "từ T2 đến T6", "sản lượng theo line"):
        assert te.find(s, HN) is None, "ca %r phai find()=None de kiem luong hoi lai" % s
        # cum chi thu trong tuan khong neo duoc vao tuan cu the: phieu khong co moc giai duoc (khong_co) nen
        # theo luat ke thua ky cu (T6b), khac khong_ro (hoi lai ke ca co ky cu).
        plan = {"kind": "data", "entity": "san_luong",
                "khung": {"thoi_gian": {"kieu": "khong_co", "nguyen_van": s}}}
        check("T6 %r -> _needs_period_question=True (hoi lai thuc su, khong am tham bo qua)" % s,
              appmod._needs_period_question(plan, {}) is True)
    # co ngu canh ky cu -> khong hoi lai nua (ke thua)
    check("T6b co last_time_from/to trong ngu canh -> khong hoi lai",
          appmod._needs_period_question({"kind": "data", "entity": "san_luong",
                                         "khung": {"thoi_gian": {"kieu": "khong_co", "nguyen_van": "T2-T6"}}},
                                         {"last_time_from": "2026-08-01", "last_time_to": "2026-08-31"}) is False)


# ============================================================================ M. dot bien tren ban chep (tempfile.mkdtemp)
def phan_m():
    src_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # .../Backend
    py_src = os.path.join(src_dir, "app", "planner", "time_expressions.py")
    yaml_src = os.path.join(src_dir, "app", "config", "time_expressions.yaml")
    tmp = tempfile.mkdtemp(prefix="b53b2_tester3_")
    try:
        os.makedirs(os.path.join(tmp, "app", "planner"))
        os.makedirs(os.path.join(tmp, "app", "config"))
        shutil.copy(yaml_src, os.path.join(tmp, "app", "config", "time_expressions.yaml"))
        code = open(py_src, encoding="utf-8").read()
        mutant, n = re.subn(
            r'\n[ \t]*if not any\(s\.startswith\("0"\) or int\(s\) == 1 or int\(s\) >= 8 for s in ends\):'
            r'\n[ \t]*return None',
            "", code, count=1)
        check("M0 tim thay dong guard de dot bien (guard doi dang -> sua lai regex dot bien)", n == 1)
        dst_py = os.path.join(tmp, "app", "planner", "time_expressions.py")
        with open(dst_py, "w", encoding="utf-8") as f:
            f.write(mutant)
        spec = importlib.util.spec_from_file_location("b53b2_tester3_mutant_te", dst_py)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        r = mod.find("T2-T6", HN)
        check("M1 dot bien bo guard -> 'T2-T6' thanh thang (xac nhan T1f khong PASS vo can) (%s)" % (r,),
              r is not None and r.get("key") == "month_span")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    phan_t1()
    phan_t2()
    phan_t3()
    phan_t4()
    phan_t5()
    phan_t6()
    phan_m()
except AssertionError as e:
    print("SAI  loi dung (assert):", e)
    fails += 1
    total += 1

print("%d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi" if fails == 0 else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
