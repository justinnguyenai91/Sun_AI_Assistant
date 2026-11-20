"""B111-t1 — test canh: moi file test goi POST /analyze phai qua helper tests/_goi_analyze.py (goi_analyze).

Vi sao: B111 (luat B1) — /analyze khong token MES cua nguoi hoi -> "can dang nhap MES", 0 luot MES. Sau B111, 23 bo tang 1
do vi tung test tu dung body /analyze va quen token. Gom ve MOT cho: goi_analyze mac dinh gop mesToken test; ca kiem
"khong token" phai tat TUONG MINH (khong_token=True). Test nay giu luat do:

  A. Quet AST moi tests/**/*.py: Call nao co doi so la duong /analyze (chuoi "/analyze", "/analyze?...", "http://x/analyze",
     hoac ghep chuoi / f-string ket thuc bang /analyze) ma KHONG phai goi_analyze(...) -> DO, tru file trong CHO_PHEP
     (duong day du tu Backend/ + ly do). E809: goi qua alias import ('from _goi_analyze import goi_analyze as X' ->
     X(...) ) cung la goi qua helper; nhap alias nhung goi thang thi van DO.
  B. Helper dung luat gop: them token khi thieu, KHONG de token test tu dat (ke ca rong/khoang trang), khong sua dict goc,
     khong_token=True giu nguyen, body/context khong phai dict giu nguyen; bo khoa token = mes_token.USER_TOKEN_KEYS.
  C. Dot bien (mkdtemp): file moi goi thang /analyze theo 5 kieu -> quet bat du 5; file qua helper -> 0; file trong
     CHO_PHEP nhung dat o thu muc khac -> van bi bat (cho phep theo duong day du, khong theo ten).

0 Groq / 0 MES / 0 DB. Chay: cd Backend && ../.venv/bin/python tests/test_canh_goi_analyze.py
"""
import ast
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, BACKEND)

import _goi_analyze as GA  # noqa: E402

# Duong day du (tuong doi Backend/) -> ly do. Chi cho file KHONG the / KHONG nen qua helper.
CHO_PHEP = {
    "tests/run_chat_tests.py": "chay chat THAT qua HTTP (urllib) toi server dang chay, khong phai TestClient; "
                               "tu gan token env SUN_EVAL_MES_TOKEN (B111) — khong thuoc tang 1",
    "tests/hoi_quy_chat_that.py": "hoi quy chat THAT qua HTTP (urllib, --chay can phep); tu gan token env "
                                  "SUN_EVAL_MES_TOKEN (B111) — khong thuoc tang 1",
    "tests/replay_real_turns.py": "phat lai cau THAT qua HTTP (urllib) toi container test, chay tay khi duoc "
                                  "phep; body/header nhu hoi_quy_chat_that._goi, tu gan token env "
                                  "SUN_EVAL_MES_TOKEN (B111) — khong thuoc tang 1",
    "tests/test_b53a_hoithoai.py": "httpx.Request('POST', 'http://gia/analyze') chi de dung doi tuong loi "
                                   "HTTPStatusError cho response gia — khong gui yeu cau nao toi /analyze",
    "tests/eval/run_eval.py": "eval THAT (httpx toi server dang chay, can phep); tu gan token theo ca: thieu "
                              "'mes_token' -> token test (env SUN_EVAL_MES_TOKEN), mes_token rong = ca co y khong token",
    "tests/test_feedback_pha2.py": "post() o day la curl BEN TRONG container nginx thu (backend tat, ky vong 502) — kiem "
                                   "dinh tuyen nginx, yeu cau khong toi app /analyze",
}
BO_QUA = {"tests/_goi_analyze.py", "tests/test_canh_goi_analyze.py"}

_DUONG = re.compile(r"^(https?://\S*)?/analyze(\?\S*)?$")
_DUOI = re.compile(r"/analyze(\?\S*)?$")

LOI = []
DAT = 0


def check(ten, ok, chi_tiet=""):
    global DAT
    if ok:
        DAT += 1
    else:
        LOI.append(ten)
        print("SAI  %s %s" % (ten, chi_tiet))


def _la_duong_analyze(node, bien=frozenset()):
    """node la bieu thuc chuoi tro toi /analyze (bien = ten bien trong file da gan duong /analyze)."""
    if isinstance(node, ast.Name):
        return node.id in bien
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return bool(_DUONG.match(node.value))
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        r = node.right if isinstance(node.op, ast.Add) else node.left
        if isinstance(r, ast.Constant) and isinstance(r.value, str) and _DUOI.search(r.value) \
                and " " not in r.value:
            return True
        return _la_duong_analyze(node.left, bien) or _la_duong_analyze(node.right, bien)
    if isinstance(node, ast.JoinedStr):
        hang = [v.value for v in node.values if isinstance(v, ast.Constant) and isinstance(v.value, str)]
        return bool(hang) and bool(_DUOI.search(hang[-1])) and " " not in hang[-1]
    return False


def _ten_ham(f):
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        return f.attr
    return ""


def quet_file(duong):
    """[(dong, ten ham)] cac cho goi /analyze KHONG qua goi_analyze."""
    try:
        with open(duong, encoding="utf-8") as fh:
            cay = ast.parse(fh.read(), filename=duong)
    except SyntaxError as e:
        return [(getattr(e, "lineno", 0), "SyntaxError")]
    # B111-t1 (S3): duong de trong bien (URL = "/analyze"; client.post(URL, ...)) cung la goi thang
    bien = set()
    for n in ast.walk(cay):
        if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None and _la_duong_analyze(n.value):
            for t in (n.targets if isinstance(n, ast.Assign) else [n.target]):
                if isinstance(t, ast.Name):
                    bien.add(t.id)
    # E809: `from _goi_analyze import goi_analyze as X` binds the helper under
    # the alias X, so X(...) is a helper call, not a direct /analyze call.
    # Only importing goi_analyze itself aliases it; importing any other name
    # does not whitelist the file, and a direct call in the same file is
    # still caught (see the C self-checks).
    helper = {"goi_analyze"}
    for n in ast.walk(cay):
        if isinstance(n, ast.ImportFrom) and (n.module or "").rsplit(".", 1)[-1] == "_goi_analyze":
            for a in n.names:
                if a.name == "goi_analyze" and a.asname:
                    helper.add(a.asname)
    out = []
    for n in ast.walk(cay):
        if not isinstance(n, ast.Call) or _ten_ham(n.func) in helper:
            continue
        doi = list(n.args) + [k.value for k in n.keywords]
        if any(_la_duong_analyze(a, bien) for a in doi):
            out.append((n.lineno, _ten_ham(n.func)))
    return out


def quet(goc, tien_to="tests"):
    """{duong tuong doi Backend/: [(dong, ham)]} cho moi file .py duoi goc vi pham (bo qua CHO_PHEP / BO_QUA)."""
    ket = {}
    for thu_muc, _, ten_file in os.walk(goc):
        for t in sorted(ten_file):
            if not t.endswith(".py"):
                continue
            p = os.path.join(thu_muc, t)
            rel = os.path.join(tien_to, os.path.relpath(p, goc)).replace(os.sep, "/")
            if rel in BO_QUA or rel in CHO_PHEP:
                continue
            vp = quet_file(p)
            if vp:
                ket[rel] = vp
    return ket


# ---------------------------------------------------------------- A. quet that
VP = quet(HERE)
for rel, ds in sorted(VP.items()):
    print("  goi /analyze khong qua helper: %s dong %s" % (rel, ", ".join("%d (%s)" % x for x in ds)))
check("A1 moi file test goi /analyze qua goi_analyze (vi pham: %d file)" % len(VP), not VP)
for rel in CHO_PHEP:
    check("A2 CHO_PHEP con ton tai: %s" % rel, os.path.isfile(os.path.join(BACKEND, rel)))
    check("A3 CHO_PHEP co ly do: %s" % rel, len(CHO_PHEP[rel].strip()) >= 20)
_so_file_helper = 0
for thu_muc, _, ten_file in os.walk(HERE):
    for t in ten_file:
        if t.endswith(".py") and t not in ("_goi_analyze.py", "test_canh_goi_analyze.py"):
            with open(os.path.join(thu_muc, t), encoding="utf-8") as fh:
                if "goi_analyze(" in fh.read():
                    _so_file_helper += 1
print("  so file test dung goi_analyze: %d" % _so_file_helper)
check("A4 quet thay file dung helper (>= 90; that: %d) — quet khong rong" % _so_file_helper, _so_file_helper >= 90)

# ---------------------------------------------------------------- B. luat gop cua helper
from app.adapters import mes_token as MT  # noqa: E402

check("B0 helper khong khai lai danh sach khoa (khong co _KHOA_TOKEN)", not hasattr(GA, "_KHOA_TOKEN"))
check("B0 helper doc khoa tu cung module mes_token", GA.mes_token is MT)
check("B1 token test la hang gia ro rang", "gia" in GA.TOKEN_TEST and "test" in GA.TOKEN_TEST)
_b = {"input": "x"}
_o = GA.them_token(_b)
check("B2 thieu context -> context {mesToken: test}", _o.get("context") == {"mesToken": GA.TOKEN_TEST}, repr(_o))
check("B3 khong sua body goc (thieu context)", _b == {"input": "x"})
_ctx = {"locale": "vi", "session_id": "s"}
_b = {"input": "x", "context": _ctx}
_o = GA.them_token(_b)
check("B4 context thieu token -> gop mesToken, giu khoa khac",
      _o["context"] == {"locale": "vi", "session_id": "s", "mesToken": GA.TOKEN_TEST}, repr(_o))
check("B5 khong sua context goc", _ctx == {"locale": "vi", "session_id": "s"} and _b["context"] is _ctx)
for k in MT.USER_TOKEN_KEYS:
    for v in ("tok-rieng", "", "   ", None, "Bearer x"):
        _o = GA.them_token({"input": "x", "context": {k: v}})
        check("B6 test tu dat %s=%r -> giu nguyen, khong de" % (k, v), _o["context"] == {k: v}, repr(_o))
# Fake key case: monkeypatch USER_TOKEN_KEYS with a key the helper never knew.
# The helper must respect it at call time; a hand re-declared list (or a
# binding captured at import time) fails this case.
_FAKE_KEY = "fakeGuardTokenKey"
_goc_keys = MT.USER_TOKEN_KEYS
try:
    MT.USER_TOKEN_KEYS = _goc_keys + (_FAKE_KEY,)
    _o = GA.them_token({"input": "x", "context": {_FAKE_KEY: "tok-fake"}})
    check("B6f fake key added to USER_TOKEN_KEYS is respected, no mesToken injected",
          _o["context"] == {_FAKE_KEY: "tok-fake"}, repr(_o))
finally:
    MT.USER_TOKEN_KEYS = _goc_keys
check("B6f USER_TOKEN_KEYS restored after fake key case", tuple(MT.USER_TOKEN_KEYS) == tuple(_goc_keys))
_b = {"input": "x", "context": {}}
check("B7 khong_token=True -> giu nguyen (cung doi tuong)", GA.them_token(_b, khong_token=True) is _b)
for hong in ("chuoi", None, 5, ["a"]):
    check("B8 body khong phai dict (%r) -> giu nguyen" % (hong,), GA.them_token(hong) is hong)
for ctx_hong in ("chuoi", 5, ["a"]):
    _b = {"input": "x", "context": ctx_hong}
    check("B9 context khong phai dict (%r) -> giu nguyen" % (ctx_hong,), GA.them_token(_b)["context"] is ctx_hong)


class _ClientGia:
    def __init__(self):
        self.goi = []

    def post(self, path, **kw):
        self.goi.append((path, kw))
        return ("resp", path)


_c = _ClientGia()
r = GA.goi_analyze(_c, json={"input": "q", "context": {"locale": "en"}}, headers={"X-API-Key": "k"})
check("B10 goi_analyze -> client.post('/analyze', json gop token, giu headers)",
      r == ("resp", "/analyze") and _c.goi[-1] == ("/analyze", {"json": {"input": "q", "context": {
          "locale": "en", "mesToken": GA.TOKEN_TEST}}, "headers": {"X-API-Key": "k"}}), repr(_c.goi[-1]))
GA.goi_analyze(_c, "/analyze?session_id=s", json={"input": "q"}, khong_token=True)
check("B11 duong co query + khong_token=True -> body nguyen", _c.goi[-1] == ("/analyze?session_id=s", {"json": {"input": "q"}}))
GA.goi_analyze(_c, content=b"{hong")
check("B12 khong json (content tho) -> chuyen nguyen", _c.goi[-1] == ("/analyze", {"content": b"{hong"}))

# ---------------------------------------------------------------- C. dot bien: file moi goi thang /analyze -> do
_tmp = tempfile.mkdtemp(prefix="canh_ga_")
_mau = {
    "dot_post.py": 'r = client.post("/analyze", json={"input": "x"})\n',
    "dot_testclient.py": 'from fastapi.testclient import TestClient\nr = TestClient(app).post(\n    "/analyze", json={})\n',
    "dot_query.py": 'async def f(ac):\n    return await ac.post("/analyze?session_id=s", json={})\n',
    "dot_ghep.py": 'import requests\nr = requests.post(BASE + "/analyze", json={})\n',
    "dot_fstr.py": 'import httpx\nr = httpx.post(f"{BASE}/analyze", json={})\n',
    "sach_helper.py": 'from _goi_analyze import goi_analyze\nr = goi_analyze(client, json={"input": "x"})\n'
                      'r2 = goi_analyze(client, "/analyze?s=1", json={}, khong_token=True)\n'
                      'check("ten ca co /analyze trong chuoi", True)\n',
    "test_b53a_hoithoai.py": 'r = client.post("/analyze", json={})\n',
    "dot_bien_ten.py": 'URL = "/analyze"\nr = client.post(URL, json={"input": "x"})\n',
    "dot_bien_ghep.py": 'DUONG = BASE + "/analyze"\nr = client.request("POST", url=DUONG, json={})\n',
    "sach_bien_helper.py": 'from _goi_analyze import goi_analyze\nURL = "/analyze"\nr = goi_analyze(client, URL, json={})\n'
                           'H = "/history"\nr2 = client.post(H, json={})\n',
    # E809: alias import (test_e722: from _goi_analyze import goi_analyze as _goi_e722).
    "sach_alias.py": 'from _goi_analyze import goi_analyze as X\nr = X(client, "/analyze", json={"input": "x"})\n',
    # E809: alias import alone does NOT whitelist the file: a direct call is still caught.
    "dot_alias_goi_thang.py": 'from _goi_analyze import goi_analyze as X\nr = client.post("/analyze", json={"input": "x"})\n',
}
for ten, ma in _mau.items():
    with open(os.path.join(_tmp, ten), "w", encoding="utf-8") as fh:
        fh.write(ma)
_vp = quet(_tmp, tien_to="khac")
for ten in ("dot_post.py", "dot_testclient.py", "dot_query.py", "dot_ghep.py", "dot_fstr.py", "dot_bien_ten.py",
            "dot_bien_ghep.py", "dot_alias_goi_thang.py"):
    check("C1 dot bien %s -> canh bat" % ten, "khac/" + ten in _vp, repr(sorted(_vp)))
check("C2 file qua helper (va chuoi ten ca co '/analyze') -> khong bi bat", "khac/sach_helper.py" not in _vp, repr(_vp.get("khac/sach_helper.py")))
check("C2b duong trong bien nhung goi qua helper / bien duong khac -> khong bi bat", "khac/sach_bien_helper.py" not in _vp,
      repr(_vp.get("khac/sach_bien_helper.py")))
check("C2c file dung alias import (goi_analyze as X; X(...) ) -> khong bi bat", "khac/sach_alias.py" not in _vp,
      repr(_vp.get("khac/sach_alias.py")))
check("C3 trung TEN file cho phep nhung khac duong -> van bi bat", "khac/test_b53a_hoithoai.py" in _vp)
# dot bien that trong thu muc tests (ban sao): them file goi thang -> quet tests do
_tmp2 = tempfile.mkdtemp(prefix="canh_ga_tests_")
with open(os.path.join(_tmp2, "test_moi_goi_thang.py"), "w", encoding="utf-8") as fh:
    fh.write('r = client.post("/analyze", json={"input": "x", "context": {}})\n')
check("C4 them file test moi goi thang /analyze vao thu muc tests -> do",
      "tests/test_moi_goi_thang.py" in quet(_tmp2))
import shutil  # noqa: E402

for _d in (_tmp, _tmp2):  # chi xoa thu muc mkdtemp cua chinh test nay
    shutil.rmtree(_d, ignore_errors=True)

print("DAT=%d SAI=%d" % (DAT, len(LOI)))
print("%s — %d loi / %d ca" % ("DAT" if not LOI else "HONG", len(LOI), DAT + len(LOI)))
sys.exit(1 if LOI else 0)
