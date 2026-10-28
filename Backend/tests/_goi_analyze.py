"""B111-t1 — helper DUY NHAT de test goi POST /analyze.

Luat B1 (B111): /analyze khong co token MES cua nguoi hoi -> KHONG goi MES, tra "Ban can dang nhap MES" (mes_login_required).
Vi vay test hanh vi (tra kho, truy vet, OEE...) phai gui token nguoi hoi; test kiem "khong token" phai tat TUONG MINH.

    from _goi_analyze import goi_analyze
    r = goi_analyze(client, json={"input": "...", "context": {...}})                 # mac dinh: gop mesToken test
    r = goi_analyze(client, json={"input": "...", "context": {}}, khong_token=True)  # ca kiem khong token
    r = await goi_analyze(ac, json=...)                                               # AsyncClient: tra coroutine
    r = goi_analyze(client, "/analyze?session_id=s", json=...)                        # duong co query

Quy tac gop (them_token):
  - body la dict: chep NONG body + context (khong sua dict cua test); context thieu -> {"mesToken": TOKEN_TEST};
    context la dict va CHUA co khoa token nao (mes_token.USER_TOKEN_KEYS) -> them mesToken. Test da tu dat token
    (ke ca "" / "   " / gia tri hong) -> GIU NGUYEN, khong de.
  - body khong phai dict, hoac context khong phai dict (ca body/ngu canh hong co y) -> giu nguyen.
  - khong_token=True -> giu nguyen body.

TOKEN_TEST la hang GIA ro rang, KHONG doc env SUN_EVAL_MES_TOKEN: tang 1 phai 0 MES that; neu doc env, may co token that
trong env se dua token that vao test (lo log / goi MES that). Eval/hoi quy that dung env rieng (run_chat_tests.py,
hoi_quy_chat_that.py).
Test canh: tests/test_canh_goi_analyze.py (file test goi /analyze khong qua helper -> DO).
"""

TOKEN_TEST = "token-mes-test-tang1-gia"

# Single source of truth: token key names come from app.adapters.mes_token,
# never re-declared here, so a new key added there is respected automatically.
# The module is imported lazily, at call time only: importing it while this
# helper loads would pin whichever copy of mes_token is first on sys.path
# into sys.modules, and a later copy (for example a mutated one loaded by a
# tester child suite) would then never be seen by the code under test.
def _mes_token_module():
    """Return the app.adapters.mes_token module as currently loaded."""
    try:
        from app.adapters import mes_token
    except ImportError:  # caller only put tests/ on sys.path, not Backend/
        import os as _os
        import sys as _sys
        _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
        from app.adapters import mes_token
    return mes_token


def __getattr__(name):
    # PEP 562: expose mes_token lazily, so helper.mes_token still resolves to
    # the shared module without importing it when this helper is loaded.
    if name == "mes_token":
        return _mes_token_module()
    raise AttributeError("module %r has no attribute %r" % (__name__, name))


def them_token(body, khong_token=False, token=TOKEN_TEST):
    """Body /analyze da gop token test theo quy tac o docstring. Khong sua body goc."""
    if khong_token or not isinstance(body, dict):
        return body
    out = dict(body)
    ctx = out.get("context")
    if ctx is None:
        out["context"] = {"mesToken": token}
    elif isinstance(ctx, dict) and not any(k in ctx for k in _mes_token_module().USER_TOKEN_KEYS):
        ctx = dict(ctx)
        ctx["mesToken"] = token
        out["context"] = ctx
    return out


def goi_analyze(client, path="/analyze", *, khong_token=False, json=None, **kw):
    """client.post(path, json=<body da gop token>, **kw). Tra nguyen gia tri cua client.post (Response hoac coroutine)."""
    if json is not None:
        kw["json"] = them_token(json, khong_token)
    return client.post(path, **kw)
