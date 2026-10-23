# -*- coding: utf-8 -*-
"""B09d3 — ca pha doc lap cua tester vong 2 (sau sua reviewer v1: phut lich hop le am -> DwUnavailable).

(D) loss_range goi thang (kho gia): lich -0.0 (nhan, 0), -0.0001 / -1e-300 / "-480" / Decimal am (raise), chuoi
    "−480" (dau tru unicode) / "abc" / Decimal sNaN / 1e400 / Infinity (raise), lich NULL + bad_rows (bo khoa, dem
    cal_bad), lich am o khoa thu ba, lich am o cong doan KHONG co dung (van raise: ca cau ve API, bao thu).
(V) Qua execute that: lich -0.0 view line / view may -> kho, availability None; lich am o cong doan khac -> API;
    DJVN gia nhieu lich khong hop le (NULL + bad) -> kho, gio lam chi tinh doan hop le.
(L) Kho THAT (docker exec sun_dw, sun_reader, chi doc): TMS may / line 2026-09, DJVN may 2026-09 (thang co lich
    -720 is_valid false PR01 2026-09-16), TMS may 2025-07, TMS line 2026-04 -> so tung may/line voi SQL doc lap
    tren bang goc (dung lai ham cua bo tester vong 1). Ky nao co lich HOP LE am trong kho -> phai di API.
(M) Dot bien loss_range (inspect + exec, khong sua nhanh): bo chan / `m <= 0` / `m < -1` -> ca (D) phai do.
Khong goi MES / Groq that. Khong ghi gi ra dia.
"""
import contextlib
import asyncio
import inspect
import os
import sys
import textwrap
from datetime import date
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import test_dw_month_b09d3_tester as T  # noqa: E402  (dat env, boc stdout utf-8, MES gia)

dw_reader, oe, mes_gateway = T.dw_reader, T.oe, T.mes_gateway

fails = 0
total = 0


# BAI 54 v3 — ly do khai o file nay: goi thang adapter / dw_reader / service (khong qua /analyze, file khong co ca /analyze), plan khong token = che do dich vu, token trong plan van thang
def _dich_vu(ly_do):
    """BAI 54 v3: goi THANG adapter / Planner (khong qua cua vao yeu cau /analyze) phai KHAI che do chay; plan khong
    token -> token dich vu TUONG MINH (truoc: lui im lang khi chua khai). Cay cu chua co auth_plan.dich_vu -> khong khai."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f(ly_do) if f else contextlib.nullcontext()


def _khai_theo_loi_goi(coro):
    """BAI 54 v4: plan["auth"] / tham so token KHONG con la nguon token nguoi hoi (chi khai bao). Ca goi thang adapter
    voi plan mang token (hoac tham so token=) = nguoi hoi CO token -> KHAI nguoi hoi nhu cua vao that, tu auth cua plan
    / tham so ma ca truyen vao coroutine (doc doi so da gan: cr_frame.f_locals truoc lan chay dau). Khong token ->
    khai dich vu nhu v3. Cay truoc v4 (plan con la nguon) -> giu khai dich vu."""
    ly_do = os.path.basename(__file__) + ": goi thang adapter"
    try:
        from app.adapters import auth_plan as _ap, mes_token as _mt
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    if not hasattr(_ap, "authorization"):
        return _dich_vu(ly_do)
    loc = getattr(getattr(coro, "cr_frame", None), "f_locals", None) or {}
    pl = loc.get("plan", loc.get("execution_plan"))
    a = pl.get("auth") if isinstance(pl, dict) else None
    ctx = {}
    if isinstance(a, dict):
        if "mes_token" in a:
            ctx["mes_token"] = a.get("mes_token")
        if "token" in a:
            ctx["externalApiToken"] = a.get("token")
    if not ctx and loc.get("token") is not None:
        ctx["mes_token"] = loc.get("token")
    if all(_mt.rong(v) for v in ctx.values()):
        return _dich_vu(ly_do)
    return _ap.nguoi_hoi(ctx)


def _chay_dich_vu(coro):
    """asyncio.run trong khai bao cua ca (asyncio.run chep ngu canh luc goi -> moi luot MES ben trong thay khai bao)."""
    with _khai_theo_loi_goi(coro):
        return asyncio.run(coro)


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


D = date
PLAN_M = ("loss_machine", "equipment", "TMS", "2026-08-01", "2026-08-31")
PLAN_L = ("loss_line", "line", "TMS", "2026-08-01", "2026-08-31")


def cal(m, pc="P1", line="L1", d=D(2026, 8, 3), shift="S1", bad=0):
    return {"process_code": pc, "line_code": line, "date": d, "shift": shift, "minutes": m, "bad_rows": bad}


def direct(fn_ns, cal_rows, loss=None):
    """Goi loss_range (ban that hoac ban dot bien) voi kho gia. -> ('ok', ket qua) | ('raise', ly do)."""
    k = T.Kho(T.BASE_LOSS if loss is None else loss, cal_rows)
    old = fn_ns["_run"]
    fn_ns["_run"] = k.run
    try:
        return "ok", _chay_dich_vu(fn_ns["loss_range"]("FAC01", "machine", D(2026, 8, 1), D(2026, 8, 31)))
    except dw_reader.DwUnavailable as e:
        return "raise", str(e)
    finally:
        fn_ns["_run"] = old


GOOD = cal(Decimal("480"))
# (ten, lich, ky vong 'raise' | ham kiem ket qua)
DIRECT = (
    ("lich -0.0 (Decimal) -> nhan, 0 phut", [cal(Decimal("-0.0"))],
     lambda r: len(r["cal"]) == 1 and r["cal"][0]["minutes"] == 0),
    ("lich -0.0 (float) -> nhan", [cal(-0.0)], lambda r: len(r["cal"]) == 1 and r["cal"][0]["minutes"] == 0),
    ("lich 0 -> nhan", [cal(Decimal("0"))], lambda r: r["cal"][0]["minutes"] == 0.0),
    ("lich -0.0001", [cal(Decimal("-0.0001"))], "raise"),
    ("lich -1e-300 (float)", [cal(-1e-300)], "raise"),
    ("lich -0.5", [cal(Decimal("-0.5"))], "raise"),
    ("lich chuoi '-480'", [cal("-480")], "raise"),
    ("lich chuoi dau tru unicode '−480'", [cal("−480")], "raise"),
    ("lich chuoi 'abc'", [cal("abc")], "raise"),
    ("lich Decimal sNaN", [cal(Decimal("sNaN"))], "raise"),
    ("lich Decimal 1e400 (tran float)", [cal(Decimal("1e400"))], "raise"),
    ("lich Decimal Infinity", [cal(Decimal("Infinity"))], "raise"),
    ("lich -Infinity float", [cal(float("-inf"))], "raise"),
    ("lich am o khoa thu ba (hai khoa dau tot)",
     [GOOD, cal(Decimal("300"), d=D(2026, 8, 4)), cal(Decimal("-1"), d=D(2026, 8, 5))], "raise"),
    ("lich am o cong doan khong co dung (P9) -> van raise (ca cau ve API)",
     [GOOD, cal(Decimal("-60"), pc="P9", line="L9")], "raise"),
    ("lich NULL + bad_rows 4 -> bo khoa, cal_bad 4, khong raise",
     [GOOD, cal(None, d=D(2026, 8, 6), bad=4)],
     lambda r: len(r["cal"]) == 1 and r["cal_bad"] == 4),
    ("lich NULL truoc lich am -> van raise", [cal(None, bad=1), cal(Decimal("-5"), d=D(2026, 8, 7))], "raise"),
    ("lich 1440 (bien tren) -> nhan", [cal(Decimal("1440"))], lambda r: r["cal"][0]["minutes"] == 1440.0),
)


def run_direct(fn_ns, tag, record=True):
    bad = 0
    for name, rows, want in DIRECT:
        kind, res = direct(fn_ns, rows)
        if want == "raise":
            ok = kind == "raise"
        else:
            ok = kind == "ok" and bool(want(res))
        if not ok:
            bad += 1
        if record:
            check("(D%s) %s -> %s %r" % (tag, name, kind, res if kind == "raise" else ""), ok)
    return bad


def case_views():
    # -0.0 view line / view may -> kho, availability None, khong chia 0
    for view in (PLAN_L, PLAN_M):
        p = T.plan(*view)
        rows, _n, _k = T.fake(p, cal=[T.crow("P1", "L1", D(2026, 8, 3), "S1", -0.0)])
        check("(V) %s lich -0.0 -> kho, work 0, availability None %r" % (view[0], rows),
              isinstance(rows, list) and p.get("dw_source") == "sun_core" and rows
              and rows[0]["work_minutes"] == 0 and rows[0]["availability_pct"] is None)
    # lich am o cong doan khac (P9) -> ca cau API (bao thu, dung huong)
    for view in (PLAN_L, PLAN_M):
        p = T.plan(*view)
        c = [T.crow("P1", "L1", D(2026, 8, 3), "S1", 480), T.crow("P9", "L9", D(2026, 8, 3), "S1", -60)]
        rows, _n, _k = T.fake(p, cal=c)
        check("(V) %s lich am o P9 -> API" % view[0],
              isinstance(rows, list) and not p.get("dw_source") and T.MES.fetches)
    # DJVN gia: nhieu doan lich khong hop le (NULL + bad), mot doan hop le -> kho, gio lam = doan hop le
    c = [T.crow("P1", "L1", D(2026, 8, 3), "S1", 480, bad=2), T.crow("P1", "L1", D(2026, 8, 4), "S1", None, bad=3),
         T.crow("P1", "L1", D(2026, 8, 5), "S2", None, bad=5)]
    for view in (("loss_machine", "equipment", "DJVN", "2026-08-01", "2026-08-31"),
                 ("loss_line", "line", "DJVN", "2026-08-01", "2026-08-31")):
        p = T.plan(*view)
        rows, notes, _k = T.fake(p, cal=c, snap="raw_djvn_20261004")
        check("(V) DJVN %s lich invalid nhieu -> kho, work 480 %r" % (view[0], rows),
              isinstance(rows, list) and p.get("dw_source") == "sun_core" and rows
              and rows[0]["work_minutes"] == 480.0 and not T.MES.fetches)
    # lich am lon (-1e9) view may -> API, khong availability > 100
    p = T.plan(*PLAN_M)
    rows, _n, _k = T.fake(p, cal=[T.crow("P1", "L1", D(2026, 8, 3), "S1", -1e9)])
    check("(V) view may lich -1e9 -> API", isinstance(rows, list) and not p.get("dw_source")
          and all((r.get("availability_pct") or 0) <= 100 for r in rows))


LIVE2 = (
    ("TMS may 2026-09", "TMS", "FAC01", "2026-09-01", "2026-09-30", "loss_machine"),
    ("TMS line 2026-09", "TMS", "FAC01", "2026-09-01", "2026-09-30", "loss_line"),
    ("DJVN may 2026-09 (lich -720 is_valid false)", "DJVN", "DJVN1", "2026-09-01", "2026-09-30", "loss_machine"),
    ("TMS may 2025-07", "TMS", "FAC01", "2025-07-01", "2025-07-31", "loss_machine"),
    ("TMS line 2026-04", "TMS", "FAC01", "2026-04-01", "2026-04-30", "loss_line"),
)


def case_live():
    try:
        ok = T.psql("SELECT 1") == "1"
    except Exception as e:  # noqa: BLE001
        print("BO QUA (L) kho that: %s" % str(e)[:120])
        return
    if not ok:
        return
    dw_reader._run = T.live_run
    try:
        n_inv = T.psql("SELECT count(*) FROM core.fact_work_calendar WHERE factory = 'DJVN1' AND NOT is_valid "
                       "AND minutes < 0 AND date BETWEEN '2026-09-01' AND '2026-09-30'")
        check("(L) DJVN 2026-09 that su co lich am is_valid false (%s doan)" % n_inv, int(n_inv) >= 1)
        for code, fac, kfac, frm, to, view in LIVE2:
            neg = int(T.psql("SELECT count(*) FROM core.fact_work_calendar WHERE factory = '%s' AND is_valid "
                             "AND minutes < 0 AND date BETWEEN '%s' AND '%s' AND process_code IS NOT NULL"
                             % (kfac, frm, to)))
            gb = "equipment" if view == "loss_machine" else "line"
            p = T.plan(view, gb, fac, frm, to)
            rows, notes = T.execute(p)
            if not isinstance(rows, list):
                check("(L) %s chay duoc %r" % (code, rows), False)
                continue
            if neg:
                check("(L) %s co %d doan lich hop le am -> API" % (code, neg),
                      not p.get("dw_source") and T.MES.fetches)
                continue
            check("(L) %s di kho, 0 luot MES (%d)" % (code, len(T.MES.fetches)),
                  p.get("dw_source") == "sun_core" and not T.MES.fetches)
            ind = T.indep_machine(kfac, frm, to) if view == "loss_machine" else T.indep_line(kfac, frm, to)
            got = {r[gb]: r for r in rows}
            with_loss = {k for k, r in got.items() if r["loss_count"]}
            check("(L) %s cung tap %s co dung (%d / %d)" % (code, gb, len(with_loss), len(ind)), with_loss == set(ind))
            bad = []
            for k, (cn, cm, cw) in ind.items():
                r = got.get(k)
                if r is None:
                    continue
                if r["loss_count"] != cn or abs(r["loss_minutes"] - round(cm, 1)) > 0.1 + 1e-9 \
                        or r["work_minutes"] != round(cw, 1) or (r["availability_pct"] is None) != (not cw):
                    bad.append((k, r["loss_count"], r["loss_minutes"], r["work_minutes"], (cn, cm, cw)))
            check("(L) %s tung %s khop SQL goc %r" % (code, gb, bad[:3]), not bad)
            over = [r for r in rows if r["availability_pct"] is not None and r["availability_pct"] > 100]
            check("(L) %s khong availability > 100 %r" % (code, over[:2]), not over)
            check("(L) %s khong gio lam am" % code, all(r["work_minutes"] >= 0 for r in rows))
            print("    %s: %d dong, %d doan, %.2f phut dung, gio lam %.1f" % (
                code, len(rows), sum(r["loss_count"] for r in rows), sum(r["loss_minutes"] for r in rows),
                sum(r["work_minutes"] for r in rows)))
        # DJVN 2026-09: lich -720 (is_valid false) phai bi loai khoi mau so, khong day ca cau ve API
        p = T.plan("loss_machine", "equipment", "DJVN", "2026-09-01", "2026-09-30")
        T.execute(p)
        check("(L) DJVN may 2026-09 van doc kho du co lich -720 khong hop le", p.get("dw_source") == "sun_core")
    finally:
        dw_reader._run = T.REAL["_run"]


def mutant(old, new):
    src = textwrap.dedent(inspect.getsource(dw_reader.loss_range))
    assert old in src, old
    ns = dict(vars(dw_reader))
    exec(compile(src.replace(old, new, 1), "<dot bien>", "exec"), ns)
    return ns


def case_mutation():
    guard = ("        if m < 0:\n            # Mau so phai bi chan dung nhu tu so (phut dung am o tren): lich am lam "
             "availability > 100 %\n            raise DwUnavailable(\"phut lich hop le am\")\n")
    src = textwrap.dedent(inspect.getsource(dw_reader.loss_range))
    check("(M) tim thay khoi chan lich am trong ma", guard.replace("        ", "    ", 1) in src or guard in src)
    g = guard if guard in src else guard.replace("        ", "    ", 1)
    for name, old, new, min_bad in (
            ("bo chan lich am", g, "", 7),
            ("m <= 0 (chan ca lich 0)", "if m < 0:\n            # Mau so", "if m <= 0:\n            # Mau so", 3),
            ("m < -1 (bo lot am nho)", "if m < 0:\n            # Mau so", "if m < -1:\n            # Mau so", 3)):
        # chu y: "if m < 0:" dau tien la chan phut DUNG; neo bang dong chu thich cua chan lich
        n = run_direct(mutant(old, new), "-dot bien", record=False)
        check("(M) dot bien '%s' -> %d ca (D) do (can >= %d)" % (name, n, min_bad), n >= min_bad)
    # dot chung: ban that qua cung duong mutant (khong doi gi) -> 0 ca do
    check("(M) ban that chep qua exec -> 0 ca do", run_direct(mutant("if m < 0:\n", "if m < 0:\n"), "", False) == 0)


def main():
    mes_gateway.request = T.MES.request
    try:
        T.env()
        run_direct(vars(dw_reader), "")
        case_views()
        case_mutation()
        case_live()
    finally:
        mes_gateway.request = T.REAL["request"]
        dw_reader._run = T.REAL["_run"]
        for k, v in T.SAVED.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
