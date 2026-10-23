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
