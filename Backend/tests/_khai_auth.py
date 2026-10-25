# -*- coding: utf-8 -*-
"""BAI 54 v4: helper cho test GOI THANG adapter / service voi token nguoi hoi.

Truoc v4 test dat token vao plan["auth"] (hoac _REQ_TOKEN cua service, hoac tham so token) roi boc auth_plan.dich_vu:
token trong plan thang khai bao. Nay khai bao la nguon DUY NHAT: test phai KHAI nguoi hoi nhu cua vao that
(_analyze_chinh / Planner.execute khai tu context cua yeu cau). Ham nay doi auth cu cua test thanh context tuong ung:
  {"mes_token": a, "token": b} -> {"mes_token": a, "externalApiToken": b} (cung thu tu ung vien cu: mes_token roi token);
  auth khong phai dict / khong token -> khai "khong token" (che do dich vu cua yeu cau) nhu luat cu "khong gui".
Chi dung trong test; KHONG doc plan trong ma san pham."""
import contextlib


def ctx_tu_auth(auth):
    if not isinstance(auth, dict):
        return {}
    ctx = {}
    if "mes_token" in auth:
        ctx["mes_token"] = auth.get("mes_token")
    if "token" in auth:
        ctx["externalApiToken"] = auth.get("token")
    return ctx


@contextlib.contextmanager
def khai_auth(auth):
    """Khai nguoi hoi tu auth kieu cu (dict / chuoi / None)."""
    from app.adapters import auth_plan
    with auth_plan.nguoi_hoi(ctx_tu_auth(auth)):
        yield


@contextlib.contextmanager
def khai_token(token):
    """Khai nguoi hoi co token (None / rong -> khai khong token = token dich vu)."""
    from app.adapters import auth_plan
    with auth_plan.nguoi_hoi({"mes_token": token} if token is not None else {}):
        yield


def chay_khai(coro, token=None, ctx=None, ly_do=None):
    """BAI 54 v5: MOT helper chay coroutine goi thang adapter / service trong khai bao TUONG MINH cua ca.

    Thay 30 ban chep `_khai_theo_loi_goi` (doc bien cuc bo cua coroutine roi khai token trong plan / tham so ->
    dung lai duong "plan mang token thi thang" ngay trong test: dot bien san pham ma 25-26/30 bo van xanh). Ham nay
    KHONG doc frame, KHONG doc plan: ca noi ro nguoi hoi.
      - token: chuoi (ke ca hong / "Bearer x") hoac gia tri bat ky khong rong -> nguoi_hoi({"mes_token": token});
      - ctx: context nhieu khoa (externalApiToken...) -> nguoi_hoi(ctx) khi co it nhat mot gia tri khong rong;
      - con lai (None / rong) -> dich_vu(ly_do): CHU DONG chay bang token dich vu nhu cac ban cu (khong phai "yeu cau
        khong token": Planner.execute long voi context co token van TronNguoiHoi).
    asyncio.run chay TRONG with: asyncio.run chep ngu canh luc goi -> moi luot MES ben trong thay khai bao."""
    import asyncio
    import inspect

    from app.adapters import auth_plan, mes_token
    if ctx is None and token is not None:
        ctx = {"mes_token": token}
    if not isinstance(ctx, dict) or all(mes_token.rong(v) for v in ctx.values()):
        if ly_do is None:
            ly_do = "test goi thang adapter"  # khong suy ten file goi (se phai doc frame)
        # B111: ly do phai thuoc auth_plan.LY_DO_DICH_VU -> ma "kiem_thu"
        cm = auth_plan.dich_vu(ly_do if str(ly_do).startswith("kiem_thu") else "kiem_thu: " + str(ly_do))
    else:
        cm = auth_plan.nguoi_hoi(ctx)
    with cm:
        return asyncio.run(coro() if inspect.iscoroutinefunction(coro) else coro)


def hai_ca_v5(*mien):
    """BAI 54 v5: hai ca bat buoc cua MOI bo da chuyen khoi `_khai_theo_loi_goi` (ke hoach muc 6, U4).

    Ly do: helper cu doan nguoi hoi tu plan / tham so cua chinh ca -> dot bien san pham "plan mang token thi thang" /
    "tham so token thang khai bao" van xanh o 25-26/30 bo. Hai ca nay lam bo do do khi san pham lai lay token tu
    plan / tham so:
      (1) khai A, duong chinh cua mien voi plan / tham so KHONG mang A (plan mang B, hoac token=None) -> MES nhan A;
      (2) khai A, ham tang thap cua mien voi tham so B != A -> TronNguoiHoi, 0 luot MES.
    `mien`: "api" (ApiDataAdapter._execute_api), "supply" (SupplyService._fetch / _token_ok), "oee"
    (OeeService._fetch_all / lich_hom_nay). Thay TAM mes_gateway.request (nhieu bo da thay no bang gia cua bo) bang
    bo ghi header, tra lai ban cua bo sau ca. Tra list (ten, ok, info) de bo goi check cua minh."""
    import asyncio
    import os
    import uuid

    from app.adapters import auth_plan, mes_gateway

    seen = []

    async def gia(method, url, **kw):
        seen.append((kw.get("headers") or {}).get("Authorization"))
        return mes_gateway.CachedResponse(200, '{"data": []}', url)

    def chay_ca(tok_khai, fn):
        seen.clear()
        try:
            with auth_plan.nguoi_hoi({"mes_token": tok_khai}):
                asyncio.run(fn())
            return None
        except Exception as e:  # noqa: BLE001 — ca can biet loai loi (TronNguoiHoi) va so luot
            return e

    out = []
    goc_req = mes_gateway.request
    goc_env = os.environ.get("EXTERNAL_API_BASE_URL")
    mes_gateway.request = gia
    if not goc_env:
        os.environ["EXTERNAL_API_BASE_URL"] = "http://mes-v5.invalid"
    try:
        for m in mien:
            a = "V5-A-" + uuid.uuid4().hex[:12]
            b = "V5-B-" + uuid.uuid4().hex[:12]
            if m == "api":
                from app.adapters import mes_api_adapter
                plan = {"entity": "production", "template_id": "v5", "viz": "table", "endpoint": "/v5/hai-ca",
                        "method": "GET", "filters": {"factoryCode": "FAC01"}, "auth": {"mes_token": b}}
                chinh = lambda: mes_api_adapter.ApiDataAdapter()._execute_api(dict(plan))  # noqa: E731
                thap = [("supply._fetch", lambda: _supply()._fetch("TMS", "/v5/x", {}, b))]
            elif m == "supply":
                chinh = lambda: _supply()._fetch("TMS", "/v5/x", {}, None)  # noqa: E731
                thap = [("_fetch", lambda: _supply()._fetch("TMS", "/v5/x", {}, b)),
                        ("_token_ok", lambda: _supply()._token_ok("TMS", b, "2026-07"))]
            elif m == "oee":
                chinh = lambda: _oee()._fetch_all("TMS", "/v5/x", {"v5": a}, None)  # noqa: E731
                thap = [("_fetch_all", lambda: _oee()._fetch_all("TMS", "/v5/x", {}, b)),
                        ("lich_hom_nay", lambda: _oee().lich_hom_nay("TMS", "2026-07-01", b, bao_loi=True))]
            else:
                raise ValueError(m)
            e = chay_ca(a, chinh)
            n = list(seen)
            out.append(("v5 %s: khai A, plan/tham so khong mang A -> MES nhan A" % m,
                        e is None and len(n) >= 1 and all(h == "Bearer " + a for h in n), (repr(e), n)))
            for ten, fn in thap:
                e = chay_ca(a, fn)
                out.append(("v5 %s: %s(token=B) khi khai A -> TronNguoiHoi, 0 luot" % (m, ten),
                            isinstance(e, auth_plan.TronNguoiHoi) and not seen, (repr(e), list(seen))))
    finally:
        mes_gateway.request = goc_req
        if not goc_env:
            os.environ.pop("EXTERNAL_API_BASE_URL", None)
    return out


def _supply():
    from app.adapters import supply_service
    svc = supply_service.SupplyService()
    svc._base_urls = {"TMS": "http://mes-v5.invalid"}  # routing prod co base -> _token_ok that su kiem
    return svc


def _oee():
    from app.adapters import oee_service
    svc = oee_service.OeeService()
    svc._base_urls = {"TMS": "http://mes-v5.invalid"}  # routing prod co base -> _token_ok that su kiem
    return svc
