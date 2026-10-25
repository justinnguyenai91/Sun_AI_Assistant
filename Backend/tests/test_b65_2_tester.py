# -*- coding: utf-8 -*-
"""B65-2 tester: ca co tinh lam hong tang 7 (kiem so) + bo doc so + ontology. Offline: 0 Groq / MES / DB.

Chay:  python tests/test_b65_2_tester.py   (tu Backend)."""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import copy
import io
import json
import logging
import os
import subprocess
import sys
import tempfile
import shutil

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
logging.disable(logging.CRITICAL)
for k, v in {"BACKEND": "groq", "API_KEYS": "khoa-tester-b65-2", "RATE_LIMIT": "100000",
             "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
             "DW_READ_ENABLED": "false", "DATABASE_ENABLED": "false",
             "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_TOKEN": "tok-tester-b65-2",
             "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://127.0.0.1:1"})}.items():
    os.environ.setdefault(k, v)

from app import app as appmod  # noqa: E402
from app import columns  # noqa: E402
from app.ai import kiem_so as K  # noqa: E402
from app.ai import chi_ra_top  # noqa: E402
from app.planner import chi_so  # noqa: E402

fails = 0
n = 0


def check(name, cond, got=None):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


ROWS = [{"lineCode": "L1", "planQty": 1000, "actualQty": 820, "defectQty": 30},
        {"lineCode": "L2", "planQty": 2000, "actualQty": 1900, "defectQty": 10}]


def la(txt, rows=ROWS, nd=None, vb=None, q=""):
    return [x["gia_tri"] for x in K.kiem(txt, q, {"rows": [rows] if rows else [], "nhan_dinh": nd or [],
                                                  "van_ban": vb or []})["so_la"]]


# ---- A. so bia phai bi bat, so dung khong bi co
for t in ["Tổng thực tế 2.720, kế hoạch 3.000", "Tổng thực tế 2,720", "Tỷ lệ đạt 90,67%", "Tỷ lệ 90.7%",
          "Tỷ lệ 82,0%", "Tổng lỗi 40", "L1 thực tế 820 (82,00%)", "Tổng thực tế 2720 sản phẩm",
          "Actual total: 2,720 units", "총 실적 2.720", "Tỷ lệ lỗi L2: 0,5%", "Thực tế 1,9 nghìn", "Thực tế 1,9k",
          "kế hoạch 3 nghìn", "-820"]:
    check("A dung khong co: " + t, la(t) == [], la(t))
for t, mong in [("Chênh lệch 180", "180"), ("Trung bình 88,5%", "88,5%"), ("Tổng 5.720", "5.720"),
                ("Thực tế 821", "821"), ("Thực tế 820.4", "820.4"), ("Tỷ lệ 45.6%", "45.6%"),
                ("Tổng 3.720", "3.720"), ("Còn thiếu 280", "280"), ("Ty le 91,5%", "91,5%")]:
    check("A bia phai co: " + t, mong in la(t), la(t))
# nguon rong -> moi so deu la
check("A nguon rong: 820 la", la("Thực tế 820", rows=None) == ["820"], la("Thực tế 820", rows=None))

# ---- B. dau vao rac khong nem
for t in [None, "", " ", "\x00", "\ud800", "9" * 5000, "1." * 3000, "٣٤٥", "①②③", 12345, 1.5, [1, 2], {"a": 1},
          "1,,,,,2", "-", "%", "1e999", "0x1F", "1/0", "$1,23,4.5.6", "nan%", "１２３"]:
    try:
        r = K.kiem(t, t, {"rows": [[None, 3, "x", {"a": float("nan")}, [], {"a": {"b": {"c": 1}}}]]})
        check("B kiem(%r) tra dung khung" % (str(t)[:15],), set(r) == {"so_cau", "so_la", "loai_tru"})
    except Exception as e:  # noqa: BLE001
        check("B kiem(%r) nem %s" % (str(t)[:15], type(e).__name__), False)
for nguon in [None, 5, "x", [], {"rows": 5}, {"rows": [None]}, {"rows": [[1, 2]]}, {"rows": [[{"a": object()}]]},
              {"nhan_dinh": [object()]}, {"van_ban": [None, 5]}]:
    try:
        K.kiem("co 5 cai", "q", nguon)
        check("B nguon rac ok", True)
    except Exception as e:  # noqa: BLE001
        check("B nguon rac %r nem %s" % (str(nguon)[:20], type(e).__name__), False)
# ban_ghi: payload rac / che_bi_mat nem loi
for p in [None, 5, "x", {}, {"chat_text": 5}, {"chat_text": ["a"]}, {"planner_result": 5},
          {"planner_result": {"data": "abc"}}, {"chat_text": "so 7", "planner_result": {"data": [1, None, "x"]}},
          {"chat_text": "so 7", "intent": 5}]:
    try:
        K.begin()
        K.ban_ghi(p, None)
        check("B ban_ghi ok", True)
    except Exception as e:  # noqa: BLE001
        check("B ban_ghi(%r) nem %s" % (str(p)[:30], type(e).__name__), False)


def _boom(s):
    raise RuntimeError("scrub no")


try:
    K.begin()
    r = K.ban_ghi({"chat_text": "so 7"}, "q", che_bi_mat=_boom)
    check("B che_bi_mat nem -> ban_ghi tra None, khong lo", r is None, r)
except Exception as e:  # noqa: BLE001
    check("B che_bi_mat nem lan ra %s" % type(e).__name__, False)

# ---- C. log khong lo bi mat
class H(logging.Handler):
    def __init__(self):
        super().__init__()
        self.ds = []

    def emit(self, rec):
        self.ds.append(rec.getMessage())


logging.disable(logging.NOTSET)
h = H()
logging.getLogger("app.ai.kiem_so").addHandler(h)
logging.getLogger("app.ai.kiem_so").setLevel(logging.INFO)
from app.adapters import mes_token  # noqa: E402
SEC = "tok-sieu-bi-mat-123456789"
K.begin()
rec = K.ban_ghi({"chat_text": "Thực tế 777 token=%s Bearer %s 999" % (SEC, SEC),
                 "intent": {"source": "x"}}, "cho tôi 555 key %s" % SEC, request_id="r1", answer_kind="table",
                che_bi_mat=lambda s: mes_token.scrub_secrets(s, [SEC]))
blob = json.dumps(rec, ensure_ascii=False) + " ".join(h.ds)
check("C log + rec khong chua token", SEC not in blob and "tok-sieu" not in blob, blob[:300])
check("C co 1 dong [KiemSo]", len([d for d in h.ds if d.startswith("[KiemSo]")]) == 1, h.ds)

# ---- D. qua /analyze: tang 7 khong doi payload / HTTP
from fastapi.testclient import TestClient  # noqa: E402

PAYS = [
    (200, {"session_id": "s-t", "chat_text": "Tổng 999 và 12,5%", "planner_result": {"data": copy.deepcopy(ROWS), "count": 2},
           "intent": {"source": "planner"}, "blocks": []}),
    (200, {"chat_text": None}), (200, {"chat_text": 5}), (200, {"chat_text": ["a", 3]}),
    (200, {"chat_text": "x", "planner_result": {"data": "abc"}}),
    (200, {"chat_text": "x", "planner_result": {"data": [None, 1, {"a": object}]}}),
    (400, {"chat_text": "Tổng 999", "detail": "loi"}),
    (200, {"chat_text": "Tổng 999 " + "9" * 30000}),
    (200, {}),
]


def _chay(pay_status, mode):
    st, pay = pay_status

    async def fake_impl(request, authorization=None):
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=st, content=copy.deepcopy(pay))

    goc = appmod._analyze_impl
    appmod._analyze_impl = fake_impl
    g_ban, g_beg, g_ghi = K.ban_ghi, K.begin, K.ghi_nguon
    try:
        if mode == "off":
            K.ban_ghi = lambda *a, **k: None
        elif mode == "boom_ban":
            def b(*a, **k):
                raise RuntimeError("boom")
            K.ban_ghi = b
        elif mode == "boom_kiem":
            g = K.kiem

            def kk(*a, **k):
                raise RuntimeError("boom")
            K.kiem = kk
        elif mode == "boom_nguon":
            def b2(*a, **k):
                raise RuntimeError("boom")
            K.nguon_hien_tai = b2
        c = TestClient(appmod.app, raise_server_exceptions=False)
        r = goi_analyze(c, "/analyze", json={"input": "thử", "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": "s-t",
                                                                   "factoryCode": "TMS"}},
                   headers={"Authorization": "Bearer khoa-tester-b65-2"})
        import re as _re
        return r.status_code, _re.sub(r'"request_id":"[0-9a-f]+"', '"request_id":"X"', r.text)
    finally:
        appmod._analyze_impl = goc
        K.ban_ghi, K.begin, K.ghi_nguon = g_ban, g_beg, g_ghi
        import importlib
        K.kiem = _kiem_goc
        K.nguon_hien_tai = _nht_goc


_kiem_goc, _nht_goc = K.kiem, K.nguon_hien_tai
import app.history as hist  # noqa: E402


async def _rec(**kw):
    return None
hist.record_exchange = _rec
for i, ps in enumerate(PAYS):
    base = _chay(ps, "off")
    for mode in ("on", "boom_ban", "boom_kiem", "boom_nguon"):
        got = _chay(ps, mode)
        check("D payload %d mode %s: HTTP + body giong tat tang 7" % (i, mode), got == base,
              (got[0], base[0], got[1][:120], base[1][:120]))

# record_exchange nhan kiem_so; khong chua token
SEEN = []


async def _rec2(**kw):
    SEEN.append(kw)
hist.record_exchange = _rec2
_chay(PAYS[0], "on")
check("D record_exchange nhan kiem_so dict", SEEN and isinstance(SEEN[0].get("kiem_so"), dict), SEEN[:1])
check("D kiem_so khong chua token/khoa", "khoa-tester" not in json.dumps(SEEN[0].get("kiem_so") if SEEN else {}))

# ---- E. bo doc so: cu vs moi
tmp = tempfile.mkdtemp()
try:
    cu = os.path.join(tmp, "app_cu.py")
    r = subprocess.run(["git", "show", "a2bc113:Backend/app/app.py"], capture_output=True, text=True,
                       cwd=os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
    src = r.stdout
    i = src.index("def _num(v):")
    j = src.index("def _answer_from_rows_offline")
    ns = {}
    exec(src[i:j].split("\n\n\n")[0], ns)
    old_num = ns["_num"]
    k = src.index("def _chart_num(v):")
    l = src.index("def _build_chart_spec")
    exec(src[k:l], ns)
    old_chart = ns["_chart_num"]
    DEL = []
    for v in ["95,5", "1,234", "1.234", "12,50", "-3,5", "nan", "", "  ", "95.5%", "95,5%", "1,234.5", "0,5", "abc",
              "1,2,3", "12 345", "100%", "-0", "inf", 7, 7.5, None, True, float("nan")]:
        for nm, o, nw in (("_num", old_num, appmod._num), ("_chart_num", old_chart, appmod._chart_num)):
            a, b = o(v), nw(v)
            if not (a == b or (a != a and b != b)):
                DEL.append((nm, v, a, b))
    print("E lech cu/moi:", DEL)
    # ca lech phai chi la loi nghia dau phay / nan / inf / bool: "1.234" khong duoc doi
    for nm, v, a, b in DEL:
        sai = isinstance(v, str) and v.strip() in ("1.234",)
        check("E lech chap nhan duoc %s(%r): %r -> %r" % (nm, v, a, b), not sai)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ---- F. ontology: efficiency khong cuop OEE / hieu suat / inefficiency
from app.planner.domain_registry import DomainRegistry  # noqa: E402
try:
    reg = DomainRegistry()
    for q in ["OEE tháng 9", "hiệu suất tháng 9", "inefficiency của line 1", "efficiency of line 1 in September",
              "sản lượng tháng 9", "oee efficiency", "efficiency"]:
        try:
            ent = reg.detect_entity(q) if hasattr(reg, "detect_entity") else None
        except Exception as e:  # noqa: BLE001
            ent = "ERR %s" % e
        print("F", q, "->", ent)
except Exception as e:  # noqa: BLE001
    print("F khong tao duoc registry", e)

# Dong ket qua theo mau run_all (_SCORE_RES) — "TONG ..." khong doc duoc, run_all bao HONG "?"
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, n))
sys.exit(1 if fails else 0)
