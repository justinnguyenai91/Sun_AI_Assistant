# -*- coding: utf-8 -*-
# BAI59-dong e2e (GS E961): cau chat Han -> POST /analyze (TestClient, MES/LLM gia, token GIA).
# (1a) LLM HONG: moi cau -> llm_busy (dung), 0 goi MES demand. (1b) LLM CO phieu gia
# (one-brain, _fake_selector nhu test_b102b_chu_phien_e2e.py): 5 cau vat tu voi phieu
# can_doi_vat_tu (ten tool that trong tools.yaml) -> MES demand/supply hoac hoi ky;
# 6 cau con lai voi phieu ngoai pham vi -> KHONG goi demand. Dieu kien la_supply
# giu nguyen, KHONG them du phong tu khoa vao app/. Chay: cd Backend && python tests/test_bai59_dong_e2e.py
import ast
import hashlib
import importlib
import io
import itertools
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-bai59"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokBai59-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://bai59:x@127.0.0.1:1/khong_co",
}
os.environ.update(ENV)

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from _goi_analyze import goi_analyze  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
import _fake_selector as fs  # noqa: E402  # chi tra 1 lan goi selector o (1b)

import logging  # noqa: E402
# The fake LLM throws errors by design, so [Schema] warnings are known noise: disable them
# so CASE lines are not interleaved with logs; real errors (ERROR) still show.
logging.disable(logging.WARNING)

DAT = 0
SAI = 0
NHOM = {}


def check(nhom, ten, cond, got=None):
    global DAT, SAI
    d, s = NHOM.get(nhom, (0, 0))
    if cond:
        DAT += 1
        NHOM[nhom] = (d + 1, s)
    else:
        SAI += 1
        NHOM[nhom] = (d, s + 1)
        print("SAI ", ten, "" if got is None else "-> %r" % (str(got)[:900],))


class FakeCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl=3600):
        self.store[key] = json.loads(json.dumps(value, ensure_ascii=False))

    async def delete(self, key):
        self.store.pop(key, None)


class Ctx:
    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return {}

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


async def chat_hong(payload, timeout):
    raise RuntimeError("bai59: LLM khong co, he thong phai di duong du phong tu khoa")




async def fake_none(*a, **kw):
    return None


async def fake_analysis(**kw):
    return "nhan xet gia"


def fake_route(messages, *a, **kw):
    return "TRA LOI GIA"


MES = []


async def fake_request(method, url, **kw):
    MES.append((str(url), dict(kw.get("params") or {})))
    return mes_gateway.CachedResponse(200, json.dumps({"data": {"content": [], "totalPages": 1}}))


async def fake_post(self, url, *a, **kw):
    return httpx.Response(200, json={"data": []}, request=httpx.Request("POST", str(url)))


FC = FakeCache()
RC = redis_cache.cache
groq_keys.has_keys = lambda: True
groq_keys.chat_async = chat_hong
ts.ENABLED = True
appmod.context_manager = Ctx()
history.record_exchange = fake_none
llm_router.route_llm = fake_route
synthesis.generate_analysis = fake_analysis
mes_gateway.request = fake_request
httpx.AsyncClient.post = fake_post
RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete
client = TestClient(appmod.app, raise_server_exceptions=False)


def clear_caches():
    FC.store.clear()
    for mod_name, getter in (("app.adapters.wh_service", "get_wh_service"),
                            ("app.adapters.oee_service", "get_oee_service"),
                            ("app.adapters.supply_service", "get_supply_service")):
        try:
            svc = getattr(importlib.import_module(mod_name), getter)()
            cache = getattr(svc, "_cache", None)
            if isinstance(cache, dict):
                cache.clear()
        except Exception:
            pass


_SID = [0]


def ask(text, fac, loc):
    """POST one question to /analyze; return (status, body, [MES paths called])."""
    MES.clear()
    clear_caches()
    _SID[0] += 1
    ctx = {"locale": loc, "session_id": "bai59-%d" % _SID[0], "factoryCode": fac}
    # BAI59-t2 (B111): luat B1 - /analyze khong mesToken -> "can dang nhap MES" chan truoc dinh tuyen. Token GIA (cung gia tri _goi_analyze.TOKEN_TEST), khong token that.
    ctx["mesToken"] = "token-mes-test-tang1-gia"
    r = goi_analyze(client, "/analyze", json={"input": text, "context": ctx},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        body = r.json()
    except Exception:
        body = {}
    paths = sorted({url.split("/api/rest/v1/")[-1] if "/api/rest/v1/" in url else url
                    for url, _params in MES})
    return r.status_code, body, paths


def la_demand(paths):
    # can_doi_vat_tu goi MES demand dau tien (/demand/detail/search-v2).
    return any(p.startswith("demand/") for p in paths)


def la_llm_busy(body):
    return (body.get("intent") or {}).get("source") == "llm_busy"


def la_supply(body, paths):
    # Old la_supply condition, NOT loosened: call MES demand OR ask for the period when the question has no period.
    return la_demand(paths) or (body.get("chat_text") or "").startswith("\uc5b4\ub290 \uae30\uac04")


CAU = ["\uc790\uc7ac \uc218\uae09 \ud604\ud669", "3\uc6d4 \uc790\uc7ac \uc218\uae09 \ud604\ud669", "\uc62c\ud574 \uc18c\ubaa8\ud488 \uc218\uae09", "\uae08\uc8fc \uc218\uae09", "\ubd84\uae30 \uc218\uae09", "\uc778\ub825 \uc218\uae09", "\uc62c\ud574 \uc778\ub825 \uc218\uae09",
       "3\uc6d4 \uc778\ub825 \uc218\uae09", "\uc774\ubc88\uc8fc \uc778\ub825 \uc218\uae09", "\uc624\ub298 \uc300 \uc218\uae09", "2026\ub144 \uc778\ub825\uc218\uae09"]
VAT_TU = CAU[:5]

# (1a) LLM HONG (fake chat_hong o tren): moi cau -> llm_busy, 0 goi MES demand.
for c in CAU:
    code, body, paths = ask(c, "TMS", "ko")
    print("1a", c, code, paths[:2], str(body.get("chat_text") or "")[:40])
    check(("1a", "ko"), "%s: LLM hong -> llm_busy, 0 MES demand" % c,
          code == 200 and la_llm_busy(body) and not la_demand(paths), (code, paths, body.get("chat_text")))

# (1b) LLM CO phieu gia (one-brain: _fake_selector chi tra 1 lan goi selector, moi thu sau do that).
# (GS E961) LLM co phan loai dung 'nhan luc'/'gao' hay khong la viec DO that, ngoai test nay.
# Bare "3\uc6d4" (no year): a yearless named month is read as 3/2027 (future), so no MES call;
# theo tien le test_bai59_chap_nhan, tu ky khong co trong bang -> phieu khong mang thoi_gian, app hoi lai ky.
_KY = {"\uc62c\ud574 \uc18c\ubaa8\ud488 \uc218\uae09": fs.calendar("\uc62c\ud574", "nam", "nay"),
        "\uae08\uc8fc \uc218\uae09": fs.calendar("\uae08\uc8fc", "tuan", "nay"),
        "\ubd84\uae30 \uc218\uae09": fs.calendar("\ubd84\uae30", "quy", "nay")}


def _phieu(cau):
    if cau in VAT_TU:
        return fs.data("can_doi_vat_tu", period=_KY.get(cau))
    return fs.chat()  # nhan luc / gao: khong co tool trong tools.yaml -> phieu ngoai pham vi


fs.install(lambda q: _phieu(q.strip()) if q.strip() in CAU else None)
for c in CAU:
    code, body, paths = ask(c, "TMS", "ko")
    print("1b", c, code, paths[:2], str(body.get("chat_text") or "")[:40])
    if c in VAT_TU:
        check(("1b", "ko"), "%s: phieu can_doi_vat_tu -> MES demand hoac hoi ky" % c,
              code == 200 and la_supply(body, paths), (code, paths, body.get("chat_text")))
    else:
        check(("1b", "ko"), "%s: phieu ngoai pham vi -> 0 MES demand" % c,
              code == 200 and not la_demand(paths), (code, paths, body.get("chat_text")))
print("Passed: %d/%d" % (DAT, DAT + SAI))
sys.exit(1 if SAI else 0)
