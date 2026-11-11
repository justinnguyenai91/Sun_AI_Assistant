# -*- coding: utf-8 -*-
"""E138-R1 V3 — hai cong hoi lai (nha may / ky) o ca hai thu tu, vi/en/ko; luot hoi lai chi ghi o co span
trong phieu cua no; ca hai cong nha may dung chung mot ham quyet dinh (scope_filters.resolve_turn_factory).

Test E2E: TestClient /analyze nhieu luot cung phien (probe tests/_b102b_v3_probe.py, MES gia,
Planner + ContextManager that). Dot bien phai bi bat (ban sao trong mkdtemp, chay lai probe).
V8 (ao): phieu ghi nha may khong span / khong biet -> cong hoi lai, MES khong goi.

Chay: python tests/test_e138r1v3.py (tu Backend).
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
PROBE = os.path.join(HERE, "_b102b_v3_probe.py")
fails = total = 0


def check(name, cond, extra=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, ("| %s" % (extra,) if extra is not None else ""))


def chay_probe(backend, chon):
    r = subprocess.run([sys.executable, PROBE, backend, ",".join(chon)], cwd=backend, capture_output=True,
                       text=True, timeout=1500)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])["kq"]
    except Exception:  # noqa: BLE001
        print("GHI CHU probe %s loi: %s" % (backend, (r.stderr or "")[-1500:]))
        return {}


NAY = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
HQ = (NAY - timedelta(days=1)).isoformat()
T9 = "2026-09-01"
CHUOI = ["v3_nm_truoc_vi", "v3_ky_truoc_vi", "v3_span_only_vi", "v3_nm_truoc_en", "v3_ky_truoc_en",
         "v3_nm_truoc_ko", "v3_ky_truoc_ko", "v3_ao_nm"]


def L(kq, ten, i):
    try:
        return kq[ten][i]
    except Exception:  # noqa: BLE001
        return {}


def hosts(l):
    return sorted({g[0] for g in l.get("goi") or []})


def tu(l):
    return sorted({g[2] for g in l.get("goi") or [] if g[2]})


def ctx(l):
    return l.get("ctx") or {}


def kiem(kq, p=""):
    r = {}

    def c(ten, chuoi, cond, extra=None):
        check(p + ten, cond, extra)
        r.setdefault(chuoi, []).append(bool(cond))
    # Hai cong vi, nha may truoc roi ky (C1 goc).
    h = "v3_nm_truoc_vi"
    c("V1 luot 1 va 2 hoi lai, chua goi MES", h, L(kq, h, 0).get("goi") == [] and L(kq, h, 1).get("goi") == [])
    c("V1 (i) luot 1 'TMS' ghi factory_code vao ngu canh", h, ctx(L(kq, h, 1)).get("factory_code") == "TMS", ctx(L(kq, h, 1)))
    _v1 = L(kq, h, 2)
    c("V1 (a) luot 3 selector asked exactly 'thang 9/2026'", h, _v1.get("chon") == ["tháng 9/2026"], _v1.get("chon"))
    c("V1 (b) luot 3 selector history holds luot 2 'TMS'", h,
      any("Q: TMS" in (x or "") for x in (_v1.get("nhan") or [])), (_v1.get("nhan") or [""])[0][:200])
    c("V1 (c) luot 3 merged plan runs TMS Sep", h, hosts(_v1) == ["TMS"] and tu(_v1) == [T9], _v1.get("goi"))
    # Hai cong vi, ky truoc roi nha may (thu tu nguoc).
    h = "v3_ky_truoc_vi"
    c("V2 luot 1 hoi nha may, chua goi MES", h, L(kq, h, 0).get("goi") == [])
    c("V2 (i) luot 1 ghi ky thang 9 vao ngu canh", h, ctx(L(kq, h, 0)).get("last_time_from") == T9, ctx(L(kq, h, 0)))
    c("V2 (c) luot 2 'TMS' chay TMS Sep", h, hosts(L(kq, h, 1)) == ["TMS"] and tu(L(kq, h, 1)) == [T9], L(kq, h, 1).get("goi"))
    # Span-only: tra loi khong neu nha may -> khong ghi factory_code.
    h = "v3_span_only_vi"
    _s1 = L(kq, h, 1)
    c("V3 (span-only) 'hom qua' khong ghi factory_code", h, ctx(_s1).get("factory_code") in (None, ""), ctx(_s1))
    c("V3 (span-only) 'hom qua' ghi ky hom qua", h, ctx(_s1).get("last_time_from") == HQ, ctx(_s1))
    c("V3 luot 3 'TMS' chay TMS hom qua (khong phai thang 9)", h,
      hosts(L(kq, h, 2)) == ["TMS"] and tu(L(kq, h, 2)) == [HQ] and T9 not in tu(L(kq, h, 2)), L(kq, h, 2).get("goi"))
    # Hai cong en, ca hai thu tu.
    h = "v3_nm_truoc_en"
    c("V4 luot 1 va 2 hoi lai, chua goi MES", h, L(kq, h, 0).get("goi") == [] and L(kq, h, 1).get("goi") == [])
    _v4 = L(kq, h, 2)
    c("V4 (a) luot 3 selector asked exactly 'September 2026'", h, _v4.get("chon") == ["September 2026"], _v4.get("chon"))
    c("V4 (b) luot 3 selector history holds luot 2 'TMS'", h,
      any("Q: TMS" in (x or "") for x in (_v4.get("nhan") or [])), (_v4.get("nhan") or [""])[0][:200])
    c("V4 (c) luot 3 merged plan runs TMS Sep", h, hosts(_v4) == ["TMS"] and tu(_v4) == [T9], _v4.get("goi"))
    h = "v3_ky_truoc_en"
    c("V5 luot 2 'TMS' chay TMS Sep", h, hosts(L(kq, h, 1)) == ["TMS"] and tu(L(kq, h, 1)) == [T9], L(kq, h, 1).get("goi"))
    # Hai cong ko, ca hai thu tu.
    h = "v3_nm_truoc_ko"
    c("V6 luot 1 va 2 hoi lai, chua goi MES", h, L(kq, h, 0).get("goi") == [] and L(kq, h, 1).get("goi") == [])
    _v6 = L(kq, h, 2)
    c("V6 (a) luot 3 selector asked exactly '2026\uB144 9\uC6D4'", h, _v6.get("chon") == ["2026년 9월"], _v6.get("chon"))
    c("V6 (b) luot 3 selector history holds luot 2 'TMS'", h,
      any("Q: TMS" in (x or "") for x in (_v6.get("nhan") or [])), (_v6.get("nhan") or [""])[0][:200])
    c("V6 (c) luot 3 merged plan runs TMS Sep", h, hosts(_v6) == ["TMS"] and tu(_v6) == [T9], _v6.get("goi"))
    h = "v3_ky_truoc_ko"
    c("V7 luot 2 'TMS' chay TMS Sep", h, hosts(L(kq, h, 1)) == ["TMS"] and tu(L(kq, h, 1)) == [T9], L(kq, h, 1).get("goi"))
    # Ao: phieu ghi nha may (ma API FAC01 = TMS) nhung cau khong neu, khong span, phien khong biet
    # -> ham quyet dinh chung bo, cong hoi lai, MES khong goi. Chi khang dinh goi == []: viec luot
    # hoi lai nha may nay van ghi factory_code vao ngu canh qua duong tong hop (turn_record.save,
    # question_type "data" vi needs_factory khong nam trong dieu kien asked) la lo co san truoc V3,
    # ngoai pham vi hai quy tac cua de-bai -> ghi CAN-S2 trong XONG.txt, khong khang dinh o day.
    h = "v3_ao_nm"
    c("V8 (ao) nha may khong span khong duoc chay", h, L(kq, h, 0).get("goi") == [], L(kq, h, 0).get("goi"))
    return r


kq_moi = chay_probe(BACKEND, CHUOI)
check("probe cay hien tai chay duoc", bool(kq_moi))
kiem(kq_moi)

# ---------------------------------------------------------------- dot bien (ban sao trong mkdtemp)
SF, TR, APP = "app/planner/scope_filters.py", "app/planner/turn_record.py", "app/app.py"
DOT_BIEN = {
    # M1: ham quyet dinh chung giu moi ma hop le (bo bang chung span / da biet) -> chuoi ao chay FAC01 (V8 do).
    "ham chung giu moi ma": ([(SF, "if code and (span_present or code in known_codes):", "if code:")],
                          ["v3_ao_nm"]),
    # M2: bo ghi luot hoi lai -> luot 2 khong con nha may trong ngu canh (C1 (c) do).
    "bo ghi luot hoi lai": ([(TR, 'if isinstance(_kh_tc, dict) and _kh_tc.get("tham_chieu_cau_truoc") is True:', "if False:")],
                            ["v3_nm_truoc_vi"]),
    # M3: cong app khong dung ham chung -> cong hoi lai nha may (C1 (c) do).
    "cong app bo ham chung": ([(APP, "    return resolve_turn_factory(code, ok, known)", "    return None")],
                              ["v3_nm_truoc_vi"]),
}
for ten_db, (sua, chon) in DOT_BIEN.items():
    d = tempfile.mkdtemp(prefix="b102bv3_db_")
    try:
        ban = os.path.join(d, "Backend")
        shutil.copytree(BACKEND, ban, ignore=shutil.ignore_patterns(".env*", "__pycache__", "*.pyc"))
        ok = True
        for (fl, a, b, *n) in sua:
            pth = os.path.join(ban, fl)
            s = open(pth, encoding="utf-8").read()
            ok = ok and s.count(a) == (n[0] if n else 1)
            open(pth, "w", encoding="utf-8").write(s.replace(a, b))
        check("dot bien %r: chuoi goc co dung 1 lan" % ten_db, ok)
        kq_db = chay_probe(ban, chon)
        _in = sys.stdout
        sys.stdout = io.StringIO()
        f_truoc = fails
        res = kiem(kq_db, "DB ")
        sys.stdout = _in
        do = [c for c in chon if not all(res.get(c, [False]))]
        fails = f_truoc
        total -= sum(len(v) for v in res.values())
        check("dot bien %r bi bat (do %s)" % (ten_db, do), bool(do) and len(kq_db) == len(chon))
    finally:
        shutil.rmtree(d, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
