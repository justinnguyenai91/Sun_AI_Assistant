# -*- coding: utf-8 -*-
"""B10s2b2b — sun-tester: ca pha them cho ky mo -> so MES API (dung lai ha tang gia cua bo coder).

Phu: ContextVar song song / huy giua chung / ngoai le; khoa cache khong doi khi khong an (cu thi nhu 2484bb9);
log khong lo token; ghi chu ky mo khong ro sang request sau; ten cong cu hoa/khoang trang; ngay ranh gioi
31/12-01/01 cua goi y tach ky; prompt thang dong cuoi (nam nhuan / the ky); co tat nhieu dang.
Chay:  python tests/test_tra_kho_ky_mo_api_tester.py  (tu thu muc Backend). 0 Groq / MES / sun_dw / Redis / DB.
"""
import contextlib
import asyncio
import hashlib
import io
import json
import logging
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_tra_kho_ky_mo_api as K  # noqa: E402  (dat env + stdout UTF-8; main() cua no khong chay)

from app.adapters import dw_reader, tra_kho_llm  # noqa: E402
from app.dw import gio_vn  # noqa: E402  (B61: 'hom nay' cua app la ngay VN)
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters import tra_kho_service as tks  # noqa: E402
from app.adapters.tra_kho_service import TraKhoVeDuongCu  # noqa: E402
from app.ai import groq_keys  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0


# BAI 54 v3 — ly do khai o file nay: goi thang tool_selector.select / tra_kho_service.chay / tra_kho_llm, khong qua /analyze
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


co = K.co


def song_song_cases():
    co("1")
    try:
        ket = {}

        async def a_loi(ev):
            tok = ts.an_tra_kho(True)
            try:
                ev.set()
                await asyncio.sleep(0)
                ket["a_thay"] = "tra_kho" in K.ten_cong_cu()
                raise ValueError("giua chung")
            finally:
                ts.bo_an_tra_kho(tok)

        async def b(ev):
            await ev.wait()
            await asyncio.sleep(0)
            ket["b_thay"] = "tra_kho" in K.ten_cong_cu()

        async def a_huy(ev):
            tok = ts.an_tra_kho(True)
            try:
                ev.set()
                await asyncio.sleep(10)
            finally:
                ts.bo_an_tra_kho(tok)

        async def chay():
            ev = asyncio.Event()
            r = await asyncio.gather(a_loi(ev), b(ev), return_exceptions=True)
            ket["r"] = [type(x).__name__ for x in r]
            ev2 = asyncio.Event()
            t = asyncio.ensure_future(a_huy(ev2))
            await ev2.wait()
            ket["giua_huy"] = "tra_kho" in K.ten_cong_cu()   # context goc khong thay
            t.cancel()
            try:
                await t
            except asyncio.CancelledError:
                ket["huy_ok"] = True
            ket["sau"] = "tra_kho" in K.ten_cong_cu()
            # task con sinh ra TRONG pham vi an thua huong (copy context) -> van an; task sinh truoc thi khong
            truoc = asyncio.ensure_future(asyncio.sleep(0, result="x"))
            tok = ts.an_tra_kho(True)
            try:
                async def con():
                    return "tra_kho" in K.ten_cong_cu()
                ket["con_trong"] = await asyncio.ensure_future(con())
            finally:
                ts.bo_an_tra_kho(tok)
            await truoc
            ket["sau2"] = "tra_kho" in K.ten_cong_cu()
        _chay_dich_vu(chay())
        check("ngoai le giua chung: A an, B xen van thay, ngoai le tra ve (%s)" % ket,
              ket.get("a_thay") is False and ket.get("b_thay") is True and ket["r"] == ["ValueError", "NoneType"])
        check("task khac dang an khong lam context goc mat tra_kho (%s)" % ket, ket.get("giua_huy") is True)
        check("huy task giua chung: finally reset, context goc nguyen (%s)" % ket,
              ket.get("huy_ok") and ket.get("sau") is True)
        check("task con sinh trong pham vi an thua huong; xong reset (%s)" % ket,
              ket.get("con_trong") is False and ket.get("sau2") is True)
        # reset hai lan / token cua context khac -> loi ro, khong am tham
        tok = ts.an_tra_kho(True)
        ts.bo_an_tra_kho(tok)
        try:
            ts.bo_an_tra_kho(tok)
            lap = "khong loi"
        except RuntimeError:
            lap = "RuntimeError"
        check("reset token hai lan -> RuntimeError (%s)" % lap, lap == "RuntimeError")
        # an long nhau: an(True) trong an(True), reset trong -> van an; reset ngoai -> hien lai
        t1 = ts.an_tra_kho(True)
        t2 = ts.an_tra_kho(True)
        ts.bo_an_tra_kho(t2)
        van_an = "tra_kho" not in K.ten_cong_cu()
        ts.bo_an_tra_kho(t1)
        check("an long nhau: reset trong van an, reset ngoai hien lai", van_an and "tra_kho" in K.ten_cong_cu())
    finally:
        co(None)


def cache_key_cases():
    """Khong an: khoa cache giong het cong thuc cu (2484bb9) -> co tat/khong an khong doi hanh vi."""
    cache = K.FakeCache()
    real = (redis_cache.cache, groq_keys.has_keys, groq_keys.chat_async, ts.ENABLED)
    redis_cache.cache = cache
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = K.Groq.chat_async
    ts.ENABLED = True
    q, ctx = "Thống kê sản lượng tháng 8/2026", {"factory_code": "TMS", "a": [1]}
    try:
        for flag in ("1", None):
            co(flag)
            K.Groq.reset()
            _chay_dich_vu(ts.select(q, ctx, "vi"))
            cu = "toolsel:" + hashlib.sha1((str(q) + "|" + json.dumps({k: ctx.get(k) for k in sorted(ctx)},
                                           ensure_ascii=False, default=str) + "|vi|" + gio_vn.hom_nay().isoformat())
                                           .encode("utf-8")).hexdigest()[:24]
            check("khong an (co=%r): khoa cache = cong thuc cu (%s)" % (flag, cache.get_keys[-1]),
                  cache.get_keys[-1] == cu)
        # co tat + an: tra_kho khong co trong prompt; khoa khac khoa thuong
        co(None)
        tok = ts.an_tra_kho(True)
        try:
            _chay_dich_vu(ts.select(q, ctx, "vi"))
            k_an = cache.get_keys[-1]
        finally:
            ts.bo_an_tra_kho(tok)
        check("co tat + an: khoa van khac (khong va cham cache co tat thuong)", k_an != cu)
    finally:
        redis_cache.cache, groq_keys.has_keys, groq_keys.chat_async, ts.ENABLED = real
        co(None)


def ranh_gioi_cases():
    now = datetime(2026, 1, 20, 10, 0, tzinfo=timezone(timedelta(hours=7)))
    real = (dw_reader.enabled, dw_reader.snapshot_date, ss.get_supply_service, tks._bay_gio)
    snapd = {"v": date(2026, 1, 1)}

    class Svc:
        async def _token_ok(self, f, t, m):
            return True

    async def snap(code):
        return snapd["v"]
    dw_reader.enabled, dw_reader.snapshot_date = (lambda: True), snap
    ss.get_supply_service, tks._bay_gio = (lambda: Svc()), (lambda: now)
    co("1")

    def chay(fac, d0, d1):
        plan = {"filters": {"factoryCode": fac, "from": d0, "to": d1}, "auth": {"mes_token": K.USER_TOK},
                "raw_query": "q"}
        try:
            _chay_dich_vu(tks.chay(plan))
        except TraKhoVeDuongCu as e:
            return e
        except Exception as ex:  # noqa: BLE001
            return ex
        return None
    try:
        e = chay("TMS", "2025-12-31", "2026-01-05")   # han = 2025-12
        check("31/12 -> 05/01: ky_mo + goi y tach toi 12/2025 (%s)" % (e and getattr(e, "vi", e)),
              isinstance(e, TraKhoVeDuongCu) and e.ly_do == "ky_mo" and "12/2025" in e.vi and "12/2025" in e.en)
        e = chay("TMS", "2026-01-01", "2026-01-05")
        check("01/01 -> 05/01 (ky mo tron): khong goi y tach (%s)" % (e and getattr(e, "vi", e)),
              isinstance(e, TraKhoVeDuongCu) and "hỏi tách" not in e.vi)
        e = chay("DJVN", "2025-12-31", "2025-12-31")   # ngay cuoi nam, ky dong -> khong ve duong cu
        check("31/12 mot ngay, ky dong: khong TraKhoVeDuongCu (%s)" % type(e).__name__,
              not isinstance(e, TraKhoVeDuongCu))
        e = chay("DJVN", "2025-12-31", "2026-01-01")
        check("hai nha may: DJVN1 vat moc 31/12-01/01 goi y tach, ten kho trong thong bao (%s)" % (e and e.vi),
              isinstance(e, TraKhoVeDuongCu) and "DJVN1" in e.vi and "hỏi tách" in e.vi)
        e = chay("TMS", "2026-01-05", "2025-12-01")      # from > to (dao nguoc)
        check("from > to: khong nem la (%s)" % type(e).__name__,
              e is None or isinstance(e, (TraKhoVeDuongCu, Exception)) and type(e).__name__ != "UnboundLocalError")
        snapd["v"] = date(2026, 2, 1)                    # han = 2026-01
        e = chay("TMS", "2026-01-31", "2026-02-01")
        check("han 2026-01, 31/01 -> 01/02: goi y tach toi 01/2026 (%s)" % (e and getattr(e, "vi", e)),
              isinstance(e, TraKhoVeDuongCu) and "01/2026" in e.vi)
    finally:
        dw_reader.enabled, dw_reader.snapshot_date, ss.get_supply_service, tks._bay_gio = real
        co(None)


def prompt_cases():
    for han, cuoi in (("2025-12", "2025-12-31"), ("2000-02", "2000-02-29"), ("2100-02", "2100-02-28"),
                      ("1900-02", "1900-02-28"), ("2026-04", "2026-04-30")):
        u = tra_kho_llm._build_messages("q", "FAC01", None, "2026-10-10", han)[1]["content"]
        check("prompt han %s -> date <= '%s'" % (han, cuoi), "date <= '%s'" % cuoi in u and "month = '%s'" % han in u)
    for han in ("2026-00", "2026-1", " 2026-09", "2026-09 ", "2026/09", "２０２６-０９"):
        try:
            u = tra_kho_llm._build_messages("q", "FAC01", None, "2026-10-10", han)[1]["content"]
            ok = "Kho có số tới" not in u
        except Exception as ex:  # noqa: BLE001
            ok = False
            u = type(ex).__name__
        check("prompt han la %r -> khong goi y, khong no (%s)" % (han, u[-40:] if isinstance(u, str) else u), ok)
    # han la qua sinh_va_chay -> vuot_ky, khong goi LLM
    for han in ("2026-00", " 2026-09", "2026-09 ", "２０２６-０９"):
        r = _chay_dich_vu(tra_kho_llm.sinh_va_chay("Tồn kho tháng 8/2026?", "FAC01", han, "2026-08-01", "2026-08-31"))
        check("sinh_va_chay han %r -> vuot_ky, 0 LLM (%s)" % (han, r),
              not r.get("ok") and r.get("vuot_ky") is True and r.get("so_lan_goi_llm") == 0)


def app_cases():
    K.install_e()
    try:
        q = K.Q % "tháng này"
        # (1) log khong lo token nguoi dung / khoa API / token dich vu o duong chon lai (ca thanh cong lan loi)
        buf = io.StringIO()
        h = logging.StreamHandler(buf)
        h.setLevel(logging.DEBUG)
        root = logging.getLogger()
        goc_lv = root.level
        root.addHandler(h)
        root.setLevel(logging.DEBUG)
        try:
            for kw in ({}, {"lan2": "chat"}, {"lan2": "loi"}, {"api_kq": ValueError("co " + K.USER_TOK)}):
                K.ask(q, **kw)
        finally:
            root.removeHandler(h)
            root.setLevel(goc_lv)
        log = buf.getvalue()
        check("log chon lai co dau vet (%d byte)" % len(log), "chon lai" in log)
        check("log khong lo token nguoi dung / khoa API / token dich vu",
              K.USER_TOK not in log and K.API_KEY not in log and "tokB10s2b2b-DichVu" not in log
              and "Pw!b10s2b2b" not in log)
        # (2) ghi chu 'so tu MES' khong ro sang request sau (ky dong ngay sau / ky mo that bai ngay sau)
        K.ask(q)
        code, body = K.ask(K.Q % K.THANG_TRUOC)
        check("sau ky mo ra API: ky dong khong mang ghi chu MES, co so kho",
              K.GHI_CHU_API not in str(body.get("chat_text")) and K.SO_KHO["FAC01"] in json.dumps(K.tables(body)))
        K.ask(q)
        code, body = K.ask(q, lan2="chat")
        check("sau ky mo ra API: ky mo chon lai that bai khong mang ghi chu 'so tu MES'",
              K.GHI_CHU_API not in str(body.get("chat_text")) and not K.tables(body))
        # (3) ten cong cu o luot chon lai: hoa / khoang trang / tra_kho bien the
        for ten in ("TRA_KHO", " tra_kho ", "Tra_Kho", "HOI_SAU", "tra_kho\n"):
            code, body = K.ask(q, lan2=ten)
            check("chon lai ra %r -> duong cu, 0 SQL kho, 0 API, 0 bang (%s)" % (ten, K.nguon(body)),
                  K.nguon(body) == "tra_kho_ve_duong_cu" and not K.Gia.sinh_calls and not K.Gia.api_calls
                  and not K.tables(body) and len(K.Groq.router) <= 2)
        # (4) co bat nhieu dang
        for v in ("true", "YES", " on ", "1"):
            code, body = K.ask(q, flag=v)
            check("co %r bat: ra API + ghi chu (%s)" % (v, K.Groq.router),
                  K.Groq.router == [True, False] and len(K.Gia.api_calls) == 1 and K.GHI_CHU_API in str(body.get("chat_text")))
        for v in ("", "false", "no", "off", "2"):
            code, body = K.ask(q, flag=v)
            check("co %r tat: 1 dinh tuyen khong tra_kho, khong ghi chu MES (%s)" % (v, K.Groq.router),
                  K.Groq.router == [False] and K.GHI_CHU_API not in str(body.get("chat_text")))
        # (5) khong ghep: API tra rong lan 2 -> khong so kho, khong 0; hai nha may xen ke
        for fac in ("TMS", "DJVN", "TMS"):
            code, body = K.ask(q, factory=fac)
            s = json.dumps(body, ensure_ascii=False)
            other = K.SO_API["DJVN" if fac == "TMS" else "TMS"]
            check("xen ke %s: dung so nha may, khong so kia, khong so kho" % fac,
                  str(K.SO_API[fac]) in s and str(other) not in s and not K.chua_so_kho(body))
        # (6) cau tieng Anh / Han / rong o ky mo
        for cau in ("Production count per shift this month", "이번 달 생산량 통계", "   "):
            code, body = K.ask(cau)
            check("cau %r: khong 500, khong so kho (%s)" % (cau[:24], code), code < 500 and not K.chua_so_kho(body))
        # (7) bang rong lan 2 khong co 'so 0' va khong rot ve so kho
        code, body = K.ask(q, api_kq=[])
        check("API rong: khong ghi chu 'so tu MES' neu khong co so? (ghi nhan) va khong so kho",
              code == 200 and not K.chua_so_kho(body))
    finally:
        K.restore_e()
        co(None)


def main():
    song_song_cases()
    cache_key_cases()
    ranh_gioi_cases()
    prompt_cases()
    app_cases()
    print("%d/%d ca dung" % (total - fails, total))
    if fails:
        print("CO LOI — %d loi" % fails)
        sys.exit(1)
    print("DAT — 0 loi")


if __name__ == "__main__":
    main()
