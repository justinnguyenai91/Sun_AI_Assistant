# -*- coding: utf-8 -*-
"""B62y (BAI 45) — probe cua test_b62y.py: dua MOT tap dang token qua MOI cua that lay token nguoi hoi, in ket qua.

Doi so 1 = thu muc Backend can chay (cay hien tai, ban 16eff9e giai nen, hay ban sao dot bien trong mkdtemp).
Moi cua chay that toi cho dau tien dung token roi dung bang moc (khong MES / kho / Groq / DB):
  - mes_api._execute_api (san luong / loi): mes_gateway.request moc doc header Authorization that gui;
  - 4 execute (views / oee / wh / supply): plan khong nha may -> ThieuNhaMay SAU khi dat _REQ_TOKEN -> doc _REQ_TOKEN;
  - supply._dw_checked: _token_ok gia ghi token (khong goi -> khong co token);
  - hoi_sau / truy_vet / tra_kho: get_supply_service gia, _token_ok nem _Moc(token);
  - dem_serial: doc_khung_gio gia (hom qua 08–09h), giai_may nem _Moc(token);
  - context /analyze: mes_token.pick_user_token({"mesToken": v}); header: OeeService._headers(path, v);
    khoa cache: auth_plan.khoa_token(v).
Ket qua moi o: "tok:<token MES that se gui>" | "hong" (TokenHong) | "none" (khong token nguoi hoi) | "loi:<ten>".
"tok:" la token SAU mes_token.clean (cai header that gui): ban cu giu "Bearer x" o _REQ_TOKEN, bearer() lam sach sau.
BAI 54 v4: khai bao nguoi hoi la nguon token DUY NHAT (plan["auth"] / _REQ_TOKEN khong con) -> tren cay v4 moi cua
chay trong KHAI nguoi hoi tu context tuong ung voi auth cua dang ({"mes_token": a, "token": b} -> {"mes_token": a,
"externalApiToken": b}; auth khong phai dict / khong auth -> {}), va 4 execute doc HEADER that dung sau ThieuNhaMay
(oee / wh / supply _headers; views qua supply) thay cho _REQ_TOKEN. Cay cu (goc 16eff9e) chay nhu truoc.
"""
import asyncio
import io
import json
import os
import sys
from datetime import timedelta

BACKEND = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else \
    os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, BACKEND)
for _k in ("MES_API_TOKEN", "OEE_API_TOKEN", "HIEU_CAU_KHUNG", "KIEM_SO_CHAN"):
    os.environ.pop(_k, None)
os.environ.update({"EXTERNAL_API_BASE_URL": "http://mes-gia.invalid", "EXTERNAL_API_TOKEN": "",
                   "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://a.invalid", "FAC01": "http://a.invalid"}),
                   "DW_READ_ENABLED": "1", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false",
                   "TRA_KHO_CHAT": "1", "TOOL_SCHEMA_ENABLED": "true"})
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import logging  # noqa: E402

logging.disable(logging.CRITICAL)


class _Moc(BaseException):
    # BaseException: tra_kho boc _token_ok bang `except Exception` -> moc Exception bi nuot thanh ok=False
    def __init__(self, token):
        super().__init__("moc")
        self.token = token


def _ai_hoi_v5():
    """BAI 54 v5: dem_serial.giai_may bo tham so token (ai hoi = khai bao) -> gia ghi token nguoi hoi DA KHAI thay cho
    tham so. Cay cu (con tham so) van ghi tham so; chua khai / hong / cay chua co auth_plan -> None."""
    try:
        from app.adapters import auth_plan as _a
        return _a.token_nguoi_hoi()
    except Exception:  # noqa: BLE001 — ca chi can biet token nao giai_may se dung, khong phai loai loi
        return None


def main(dang):
    from app.adapters import (auth_plan, dem_serial_service, dw_reader, hoi_sau_service, mes_token, oee_service,
                              supply_service, tra_kho_service, truy_vet_service, views_service, wh_service)
    from app.dw import gio_vn

    def chuan(v):
        if v is None or (isinstance(v, str) and not v.strip()):
            return "none"
        s = mes_token.clean(v) if isinstance(v, str) else None
        return ("tok:" + s) if s else "loi:token_khong_sach:%r" % (v,)

    class _SupGia:
        async def _token_ok(self, factory, token, month):
            raise _Moc(token)

    dw_reader.enabled = lambda: True
    supply_service.get_supply_service = lambda: _SupGia()

    def _ket(e):
        if isinstance(e, _Moc):
            return chuan(e.token)
        if isinstance(e, mes_token.TokenHong):
            return "hong"
        if type(e).__name__ == "CanDangNhapMes":
            return "can_dang_nhap"  # B111: luot hoi khong token -> can dang nhap MES, khong goi MES
        ly = getattr(e, "ly_do", None) or getattr(e, "code", None)
        if ly == "khong_token":
            return "none"
        return "loi:%s:%s" % (type(e).__name__, ly)

    V4 = hasattr(auth_plan, "authorization")  # BAI 54 v4: MOT ham header + khai bao la nguon duy nhat

    def ctx_tu_auth(a):
        ctx = {}
        if isinstance(a, dict):
            if "mes_token" in a:
                ctx["mes_token"] = a.get("mes_token")
            if "token" in a:
                ctx["externalApiToken"] = a.get("token")
        return ctx

    def chay_cua(coro_fn, plan=None):
        async def _c():
            try:
                return await coro_fn()
            except _Moc as e:
                return _ket(e)
            except Exception as e:  # noqa: BLE001
                return _ket(e)
        # BAI 54 v3: probe goi thang tung cua (ngoai /analyze) -> khai dich vu; ca 'khong gui token' ky vong token
        # dich vu. Cay cu chua co auth_plan.dich_vu -> khong khai.
        if V4:  # khai nguoi hoi tu auth cua dang (nhu cua vao yeu cau khai tu context)
            with auth_plan.nguoi_hoi(ctx_tu_auth((plan or {}).get("auth"))):
                return asyncio.run(_c())
        _dv = getattr(auth_plan, "dich_vu", None)
        if _dv is None:
            return asyncio.run(_c())
        with _dv("kiem_thu: _b62y_cua: goi thang cua"):
            return asyncio.run(_c())

    def header_that(mod_req):
        """Token header MES that gui (sau mes_token.clean) — v4: _headers cua dich vu (views qua supply)."""
        svc = {oee_service: oee_service.OeeService, wh_service: wh_service.WhService,
               supply_service: supply_service.SupplyService}[mod_req]()
        h = svc._headers("/x")["Authorization"]
        return chuan(h[len("Bearer "):]) if h.startswith("Bearer ") else "loi:header:%r" % h

    def execute(getter, mod_req):
        def _f(plan):
            async def _c():
                p = dict(plan)
                p["filters"] = {}
                p.pop("factoryCode", None)
                try:
                    await getter().execute(p)
                    return "loi:khong_dung"
                except mes_token.TokenHong:
                    return "hong"
                except Exception as e:  # noqa: BLE001 — ThieuNhaMay sau khi dat _REQ_TOKEN
                    if type(e).__name__ == "CanDangNhapMes":
                        return "can_dang_nhap"  # B111
                    if type(e).__name__ != "ThieuNhaMay":
                        return "loi:%s" % type(e).__name__
                    if V4:
                        try:
                            return header_that(mod_req)
                        except mes_token.TokenHong:
                            return "hong"
                    return chuan(mod_req._REQ_TOKEN.get())
            return chay_cua(_c, plan)
        return _f

    def dw_checked(plan):
        ghi = []

        async def _ok(self, factory, token, month):
            ghi.append(token)
            return False

        async def _doc(self, *a, **k):
            return None
        S = supply_service.SupplyService
        cu = (S._token_ok, S._read_dw)
        S._token_ok, S._read_dw = _ok, _doc
        try:
            async def _c():
                await supply_service.SupplyService()._dw_checked(plan, "TMS", "2026-08")
                return chuan(ghi[0]) if ghi else "none"
            return chay_cua(_c, plan)
        finally:
            S._token_ok, S._read_dw = cu

    hq = gio_vn.hom_nay() - timedelta(days=1)

    def hoi_sau(plan):
        p = dict(plan, filters={"factoryCode": "TMS", "chiSo": "loi", "lineCode": "L01", "from": "2026-08-03",
                                "to": "2026-08-05"})
        return chay_cua(lambda: hoi_sau_service.chay(p), p)

    def truy_vet(plan):
        p = dict(plan, filters={"factoryCode": "TMS"}, args={"chieu": "nguoc", "ten": "label_no", "ma": "ABC123"})
        return chay_cua(lambda: truy_vet_service.chay(p), p)

    def tra_kho(plan):
        p = dict(plan, filters={"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-31"})
        return chay_cua(lambda: tra_kho_service.chay(p), p)

    def dem_serial(plan):
        dem_serial_service.doc_khung_gio = lambda text, args=None: (hq, "08:00", "09:00")

        async def _gm(text, fac, token=None):
            raise _Moc(token if token is not None else _ai_hoi_v5())
        dem_serial_service.giai_may = _gm
        p = dict(plan, filters={"factoryCode": "TMS"}, args={}, text="đếm serial máy M1", locale="vi")
        return chay_cua(lambda: dem_serial_service.chay(p), p)

    # B62y SUA (tester fb63103): cua san luong / loi ApiDataAdapter._execute_api — bao cao BAI 45 sot cua nay. Token
    # dich vu gia DICH_VU tren adapter: header gui DICH_VU = "none" (khong token nguoi hoi, che do dich vu).
    from app.adapters import mes_api_adapter, mes_gateway
    DICH_VU = "TOKGIA-B62Y-DICHVU"

    async def _req_moc(method, url, *, headers=None, **k):
        h = str((headers or {}).get("Authorization") or "")
        raise _Moc(None if h == "Bearer " + DICH_VU else (h[len("Bearer "):] if h.startswith("Bearer ") else h))
    mes_gateway.request = _req_moc

    def execute_api(plan):
        a = mes_api_adapter.ApiDataAdapter()
        a.bearer = DICH_VU
        p = dict(plan, method="GET", endpoint="/b62y-gia", filters={"factoryCode": "TMS"})
        return chay_cua(lambda: a._execute_api(p), p)

    CUA_PLAN = {
        "mes_api._execute_api": execute_api,
        "views.execute": execute(views_service.get_views_service, supply_service),
        "oee.execute": execute(oee_service.get_oee_service, oee_service),
        "wh.execute": execute(wh_service.get_wh_service, wh_service),
        "supply.execute": execute(supply_service.SupplyService, supply_service),  # get_supply_service da thay = gia
        "supply._dw_checked": dw_checked,
        "hoi_sau": hoi_sau, "truy_vet": truy_vet, "tra_kho": tra_kho, "dem_serial": dem_serial,
    }

    def pick(v):
        try:
            return chuan(mes_token.pick_user_token({"mesToken": v}))
        except mes_token.TokenHong:
            return "hong"

    def header(v):
        try:
            if V4:  # header doc khai bao: khai nguoi hoi v, tham so v chi la khang dinh
                with auth_plan.nguoi_hoi({"mesToken": v}):
                    h = oee_service.OeeService()._headers("/x", v)["Authorization"]
            else:
                h = oee_service.OeeService()._headers("/x", v)["Authorization"]
        except mes_token.TokenHong:
            return "hong"
        except Exception as e:  # noqa: BLE001
            if type(e).__name__ == "CanDangNhapMes":
                return "can_dang_nhap"  # B111: khai nguoi hoi khong token -> header khong dung duoc
            raise
        return chuan(h[len("Bearer "):]) if h.startswith("Bearer ") else "loi:header:%r" % h

    def khoa(v):
        return auth_plan.khoa_token(v)

    CUA_GIA_TRI = {"pick_user_token": pick, "oee._headers": header}
    out = {"plan": {}, "gia_tri": {}, "khoa": {}}
    for ten, d in dang.items():
        if "auth_tho" in d:
            plan = {"auth": d["auth_tho"]}
        elif "khong_auth" in d:
            plan = {}
        else:
            plan = {"auth": d["auth"]}
        out["plan"][ten] = {c: f(plan) for c, f in CUA_PLAN.items()}
        if d.get("mot_gia_tri"):
            v = d["auth"]["mes_token"]
            out["gia_tri"][ten] = {c: f(v) for c, f in CUA_GIA_TRI.items()}
            out["khoa"][ten] = khoa(v)
    return out


if __name__ == "__main__":
    dang = json.loads(sys.stdin.read())
    # JSON khong chuyen duoc surrogate le / so / bool / list dung nguyen kieu -> ma hoa {"$py": "repr"}
    import ast

    def giai(x):
        if isinstance(x, dict) and set(x) == {"$py"}:
            return ast.literal_eval(x["$py"])
        if isinstance(x, dict):
            return {k: giai(v) for k, v in x.items()}
        return x
    print("KQ=" + json.dumps(main({k: giai(v) for k, v in dang.items()}), ensure_ascii=False, sort_keys=True))
