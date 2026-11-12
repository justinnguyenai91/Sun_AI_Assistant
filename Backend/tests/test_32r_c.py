# -*- coding: utf-8 -*-
"""MUSE-32R-c: a shift question blocked by B70a before tier 4 when the time
flag is on. Expectations come from de-bai MUSE-32R-c, not from product code:
a shift question whose final plan carries a time_window built by the time
tier (flag on) reaches production_intraday; flag off, no window, a non-shift
window, an incomplete window, or overtime (tang ca / overtime) stays blocked
with dh_huong_dan. No Groq / MES / DB / Redis: fake LLM, fake MES replay,
in-memory cache, fixed clock. Run from Backend: python3 tests/test_32r_c.py
MUSE-32S-V3C update: with several lines, each line counts from the start of
its own running shift (fixture calendar on Mes.lich); WANT, END_LATEST and
START_MENTIONS below are computed from that fixture, never copied from product
output.
"""
import os as _os_ga, sys as _sys_ga
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import io
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-32r-c"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok32r-c-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://x32rc:x@127.0.0.1:1/khong_co",
}
os.environ.update(ENV)
for _k in ("HIEU_CAU_KHUNG", "HIEU_CAU_THOI_GIAN"):
    os.environ.pop(_k, None)

import yaml  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import auth_plan, mes_gateway  # noqa: E402
from app.adapters.oee_service import SCAN_PATH, _Rows, get_oee_service  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import context_manager as cm_mod  # noqa: E402
from app.planner import dau_hieu_ca  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

import logging
logging.disable(logging.CRITICAL)

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:300],))
    else:
        print("DAT ", name)


def set_flag(on):
    if on:
        os.environ["HIEU_CAU_THOI_GIAN"] = "bat"
    else:
        os.environ.pop("HIEU_CAU_THOI_GIAN", None)


VN = timezone(timedelta(hours=7))
D = date(2026, 10, 21)
Y = D - timedelta(days=1)
NOW = datetime(2026, 10, 21, 10, 30, tzinfo=VN)


class Clock:
    real = gio_vn.bay_gio
    now = NOW

    @classmethod
    def on(cls, now=NOW):
        cls.now = now
        gio_vn.bay_gio = lambda n=None: cls.now if n is None else cls.real(n)

    @classmethod
    def off(cls):
        gio_vn.bay_gio = cls.real


def jtxt(obj):
    return json.dumps(obj, ensure_ascii=False)


def plan(window):
    args = {"time_window": window} if window is not None else {}
    return {"kind": "data", "tool": "san_luong", "args": args}


def gate(text, window, on):
    set_flag(on)
    try:
        return appmod._ly_do_chan_ca(text, plan(window), {}, "data")
    finally:
        set_flag(False)


def win_bay(day):
    return {"start": "dau_ca", "end": "bay_gio", "day": day, "detail": "trong_ngay:dau_ca", "phrase": ""}


def win_het(day):
    return {"start": "dau_ca", "end": "het_ca", "day": day, "detail": "trong_ngay:dau_ca-het_ca", "phrase": ""}


def win_ca(day):
    return {"start": day + "T06:00+07:00", "end": day + "T14:00+07:00", "day": day, "detail": "ca", "phrase": ""}


def day_of(text):
    low = text.lower()
    if "hôm qua" in low or "hom qua" in low or "yesterday" in low or "어제" in low:
        return Y.isoformat()
    return D.isoformat()


# The 14 ca_cu_the sentences of the 120-sentence set (de-bai): 2 dau_ca
# trong_ngay sentences plus 12 kieu ca sentences. Each gets the shift window
# its own time tier would build for it: dau_ca windows for the first two,
# a named-shift window (detail ca) for the rest. The gate table is
# conditional for the named ones exactly as de-bai states: pass only when
# the time tier did build such a window.
SENT14 = [
    ("sản lượng từ đầu ca tới giờ", win_bay(D.isoformat())),
    ("output since the start of the shift", win_bay(D.isoformat())),
    ("sản lượng ca đêm hôm qua", None),
    ("san luong ca 2 hom nay", None),
    ("sản lượng ca 2 hôm qua", None),
    ("sản lượng ca 1 hôm nay", None),
    ("sản lượng ca 2 hôm nay", None),
    ("đến giờ sản lượng ca 2 hôm qua bao nhiêu", None),
    ("output of the night shift yesterday", None),
    ("output of shift 2 yesterday", None),
    ("defects in shift 1 today", None),
    ("어제 야간 생산량", None),
    ("어제 2교대 생산량", None),
    ("오늘 1교대 불량", None),
]
SENT14 = [(t, w if w is not None else win_ca(day_of(t))) for t, w in SENT14]

# ---------------------------------------------------------------- gate table
def gate_checks():
    for text, window in SENT14:
        check("gate flag-on + shift window passes: %s" % text, gate(text, window, True) is None, gate(text, window, True))
        check("gate flag-off + shift window still blocked: %s" % text, gate(text, window, False) == "ca_chua_tach", gate(text, window, False))
        check("gate flag-on + no window still blocked: %s" % text, gate(text, None, True) == "ca_chua_tach", gate(text, None, True))
    het = [
        "sản lượng từ đầu ca đến hết ca hôm nay",
        "output from the start of the shift to the end of the shift today",
        "오늘 교대 시작부터 교대 끝까지 생산량",
    ]
    for text in het:
        check("gate flag-on + dau_ca to het_ca passes: %s" % text, gate(text, win_het(D.isoformat()), True) is None, gate(text, win_het(D.isoformat()), True))
    check("gate overtime vi + shift window still blocked", gate("sản lượng tăng ca hôm nay", win_bay(D.isoformat()), True) == "ca_chua_tach", gate("sản lượng tăng ca hôm nay", win_bay(D.isoformat()), True))
    check("gate overtime en + shift window still blocked", gate("overtime shift output today", win_bay(D.isoformat()), True) == "ca_chua_tach", gate("overtime shift output today", win_bay(D.isoformat()), True))
    check("gate overtime vi + no window still blocked", gate("sản lượng tăng ca hôm nay", None, True) == "ca_chua_tach", gate("sản lượng tăng ca hôm nay", None, True))
    plain = {"start": D.isoformat() + "T06:00+07:00", "end": "bay_gio", "day": D.isoformat(), "detail": "trong_ngay:gio", "phrase": ""}
    check("gate non-shift window still blocked", gate("sản lượng từ đầu ca tới giờ", plain, True) == "ca_chua_tach", gate("sản lượng từ đầu ca tới giờ", plain, True))
    missing_end = {"start": "dau_ca", "end": "", "day": D.isoformat(), "detail": "trong_ngay:dau_ca", "phrase": ""}
    check("gate incomplete window (no end) still blocked", gate("sản lượng từ đầu ca tới giờ", missing_end, True) == "ca_chua_tach", gate("sản lượng từ đầu ca tới giờ", missing_end, True))
    missing_day = {"start": D.isoformat() + "T06:00+07:00", "end": D.isoformat() + "T14:00+07:00", "detail": "ca", "phrase": ""}
    check("gate named window without day still blocked", gate("sản lượng ca 2 hôm nay", missing_day, True) == "ca_chua_tach", gate("sản lượng ca 2 hôm nay", missing_day, True))


# ---------------------------------------------------------------- fake LLM / MES
class Cache:
    def __init__(self):
        self.store, self.log = {}, []

    async def get(self, key):
        self.log.append(("get", key))
        return self.store.get(key)

    async def set(self, key, value, ttl=3600):
        self.log.append(("set", key))
        self.store[key] = json.loads(json.dumps(value, ensure_ascii=False))

    async def delete(self, key):
        self.store.pop(key, None)


class LLM:
    time_calls, tool_calls = [], []
    time_reply = None
    tool_reply = None

    @classmethod
    def reset(cls, time_reply=None, tool_reply=None):
        cls.time_calls, cls.tool_calls = [], []
        cls.time_reply, cls.tool_reply = time_reply, tool_reply

    @staticmethod
    async def chat_async(payload, timeout):
        sysm = str(((payload.get("messages") or [{}])[0]).get("content") or "")
        if "CONG CU:" in sysm:
            LLM.tool_calls.append(payload)
            fn = LLM.tool_reply
        else:
            LLM.time_calls.append(payload)
            fn = LLM.time_reply
        if fn is None:
            raise RuntimeError("32r-c: unexpected LLM call")
        out = fn(payload)
        if isinstance(out, Exception):
            raise out
        return {"choices": [{"message": {"content": out}, "finish_reason": "stop"}]}


def _utc(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m, tzinfo=VN).astimezone(timezone.utc)


def seg(line, tu, den, day):
    a, b = _utc(day, tu), _utc(day, den)
    if b <= a:
        b += timedelta(days=1)
    return {"workDate": day.isoformat(), "state": "RUNNING", "process": {"code": "P-" + line, "finalYn": "Y", "line": {"code": line}}, "shift": {"code": "S", "name": "SHIFT 1"}, "startDateTime": a.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "endDateTime": b.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "startTime": a.strftime("%H:%M:%S"), "endTime": b.strftime("%H:%M:%S"), "workTime": (b - a).total_seconds() / 60}


def scan(vn_hhmm, qty, line="L1", final="Y", day=D):
    h, m = int(vn_hhmm[:2]), int(vn_hhmm[3:5])
    t = datetime(day.year, day.month, day.day, h, m, tzinfo=VN).astimezone(timezone.utc)
    act = (day if (h, m) >= (6, 0) else day - timedelta(days=1)).isoformat()
    return {"factoryCode": "FAC01", "lineCode": line, "serialQty": qty, "finalYn": final, "reflect": "Y", "productionTime": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "actualDate": act}


SCANS = [scan("04:59", 7), scan("05:00", 11, "L2"), scan("05:59", 13), scan("06:00", 17), scan("08:15", 100), scan("09:00", 25, "L2"), scan("09:30", 400, final="N"), scan("10:29", 3), scan("10:30", 1000), scan("10:45", 5000)]
# WANT is no longer a hand-summed constant: it is computed independently
# from the fixture (SCANS + Mes.lich) by expected_total() below.


class Mes:
    def __init__(self, rows=SCANS):
        self.rows = rows
        self.lich = [seg("L1", "05:00", "14:00", D), seg("L2", "07:00", "15:00", D)]
        self.calls = []

    async def fetch(self, factory, path, params, token=None):
        self.calls.append((path, dict(params), token))
        if path == "/work-calendar/search":
            return _Rows(self.lich)
        if path == SCAN_PATH:
            out = _Rows(r for r in self.rows if params["from"] <= r["actualDate"] <= params["to"] and (params.get("finalYn") is None or r.get("finalYn", "Y") == params["finalYn"]))
            return out
        return _Rows()

    def scan_calls(self):
        return [c for c in self.calls if c[0] == SCAN_PATH]

    def install(self):
        svc = get_oee_service()
        self._saved = svc._fetch_all
        svc._fetch_all = self.fetch
        return self

    def uninstall(self):
        get_oee_service()._fetch_all = self._saved


def _instant(text):
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%S.000Z").replace(tzinfo=timezone.utc)


def _line_windows(lich):
    wins = {}
    for entry in lich:
        line = entry["process"]["line"]["code"]
        wins[line] = (_instant(entry["startDateTime"]), _instant(entry["endDateTime"]))
    return wins


def expected_total(rows, lich, now):
    """Independent expectation from the fixture alone (de-bai rule: each
    line counts from the start of ITS OWN running shift; the factory total
    is the sum over the lines). A row counts when it is final
    (finalYn == "Y") and its productionTime lies in [the line's shift
    start, the earlier of the line's shift end and `now`): a shift that is
    still running is counted up to now."""
    wins = _line_windows(lich)
    now_utc = now.astimezone(timezone.utc)
    total = 0
    for row in rows:
        if row.get("finalYn") != "Y":
            continue
        win = wins.get(row.get("lineCode"))
        if win is None:
            continue
        start, end = win
        if start <= _instant(row["productionTime"]) < min(end, now_utc):
            total += row["serialQty"]
    return total


_FIXTURE = Mes()
WANT = expected_total(SCANS, _FIXTURE.lich, NOW)
# Latest shift end in the fixture calendar (Vietnam time): the endmark a
# "to the end of the shift" answer must name.
END_LATEST = max(end for _, end in _line_windows(_FIXTURE.lich).values()).astimezone(VN).strftime("%H:%M")
def expected_start_mentions(lich):
    """Start times the answer must name, derived from the fixture calendar
    and the de-bai rule (the answer states the lines' DIFFERENT shift
    starts): with several distinct starts, one "line HH:MM" mention per
    line ("L1 05:00", "L2 07:00" on this fixture); with a single shared
    start, that one start time."""
    starts = {line: win[0].astimezone(VN).strftime("%H:%M") for line, win in _line_windows(lich).items()}
    if len(set(starts.values())) > 1:
        return ["%s %s" % (line, hhmm) for line, hhmm in sorted(starts.items())]
    return sorted(set(starts.values()))


START_MENTIONS = expected_start_mentions(_FIXTURE.lich)


class Ctx:
    saved, users = {}, []

    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        if kw.get("role") == "user":
            Ctx.users.append(kw.get("content"))

    async def get_context(self, session_id):
        return dict(Ctx.saved)

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


def nums(text):
    return {int(x) for x in re.findall(r"\d+", re.sub(r"(?<=\d)[.,](?=\d{3}\b)", "", str(text)))}


# ---------------------------------------------------------------- end to end
def frame(phrase, end):
    return {"kieu": "trong_ngay", "nguyen_van": phrase, "ngay": {"vi_tri": "nay"}, "bat_dau": "current_shift", "ket_thuc": end}


RUNS = [
    ("sản lượng từ đầu ca tới giờ", "vi", frame("từ đầu ca tới giờ", "bay_gio"), "10:30"),
    ("sản lượng từ đầu ca đến hết ca hôm nay", "vi", frame("từ đầu ca đến hết ca hôm nay", "het_ca"), END_LATEST),
    ("output since the start of the shift", "en", frame("since the start of the shift", "bay_gio"), "10:30"),
    ("output from the start of the shift to the end of the shift today", "en", frame("from the start of the shift to the end of the shift today", "het_ca"), END_LATEST),
    ("오늘 교대 시작부터 지금까지 생산량", "ko", frame("교대 시작부터 지금까지", "bay_gio"), "10:30"),
    ("오늘 교대 시작부터 교대 끝까지 생산량", "ko", frame("교대 시작부터 교대 끝까지", "het_ca"), END_LATEST),
]


def e2e_checks():
    saved = {"chat_async": groq_keys.chat_async, "has_keys": groq_keys.has_keys, "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse, "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm, "analysis": synthesis.generate_analysis, "request": mes_gateway.request, "stale": cm_mod.CONTEXT_STALE_HOURS}
    cache = Cache()
    rc = redis_cache.cache
    rc_saved = (rc.get, rc.set, rc.delete)

    async def fake_none(*a, **kw):
        return None

    async def fake_intent(query):
        return {"intent": "statistic", "source": "32r-c"}

    async def fake_request(method, url, **kw):
        return mes_gateway.CachedResponse(200, json.dumps({"data": []}))

    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = LLM.chat_async
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    appmod.context_manager = Ctx()
    history.record_exchange = fake_none
    llm_router.route_llm = lambda messages, *a, **kw: "TRA LOI GIA"
    synthesis.generate_analysis = lambda **kw: fake_none()
    mes_gateway.request = fake_request
    rc.get, rc.set, rc.delete = cache.get, cache.set, cache.delete
    client = TestClient(appmod.app, raise_server_exceptions=False)
    try:
        for fac in ("TMS", "DJVN"):
            for idx, (sent, locale, fr, endmark) in enumerate(RUNS):
                tag = "%s %s" % (fac, sent[:20])
                cache.store.clear()
                Ctx.saved, Ctx.users = {}, []
                reply = jtxt({"thoi_gian": fr})
                LLM.reset(time_reply=lambda p, r=reply: r, tool_reply=lambda p: jtxt({"kind": "data", "tool": "san_luong", "args": {}, "missing": ["factory"]}))
                mes = Mes().install()
                set_flag(True)
                Clock.on()
                try:
                    r = goi_analyze(client, "/analyze", json={"input": sent, "context": {"locale": locale, "session_id": "32rc-%s-%d" % (fac, idx), "factoryCode": fac, "mesToken": "token-test-32r-c-gia"}}, headers={"Authorization": "Bearer " + API_KEY})
                    try:
                        body = r.json()
                    except Exception:
                        body = {}
                finally:
                    Clock.off()
                    mes.uninstall()
                    set_flag(False)
                txt = str(body.get("chat_text") or "")
                guide = dau_hieu_ca.cau_huong_dan(locale)
                check("e2e reaches intraday [%s]" % tag, r.status_code == 200 and len(mes.scan_calls()) == 1 and WANT in nums(txt) and all(s in txt for s in START_MENTIONS), (r.status_code, txt[:200], mes.scan_calls()[:1]))
                check("e2e correct end and no guidance [%s]" % tag, endmark in txt and body.get("abstain") is None and guide not in txt, (txt[:200], body.get("abstain")))

        cache.store.clear()
        Ctx.saved, Ctx.users = {}, []
        sent = "sản lượng từ đầu ca đến hết ca hôm nay"
        reply = jtxt({"thoi_gian": frame("từ đầu ca đến hết ca hôm nay", "het_ca")})
        LLM.reset(time_reply=lambda p, r=reply: r, tool_reply=lambda p: jtxt({"kind": "data", "tool": "san_luong", "args": {}, "missing": ["factory"]}))
        mes = Mes().install()
        set_flag(False)
        Clock.on()
        try:
            r = goi_analyze(client, "/analyze", json={"input": sent, "context": {"locale": "vi", "session_id": "32rc-off", "factoryCode": "TMS", "mesToken": "token-test-32r-c-gia"}}, headers={"Authorization": "Bearer " + API_KEY})
            try:
                body = r.json()
            except Exception:
                body = {}
        finally:
            Clock.off()
            mes.uninstall()
        check("e2e flag-off still blocked", (body.get("abstain") or {}).get("reason") == "ca_chua_tach" and len(mes.scan_calls()) == 0, (body.get("abstain"), mes.scan_calls()[:1]))
        cache.store.clear()
        Ctx.saved, Ctx.users = {}, []
        reply2 = jtxt({"kieu": "khong_ro", "nguyen_van": "từ đầu ca tới giờ"})
        LLM.reset(time_reply=lambda p, r=reply2: r, tool_reply=lambda p: jtxt({"kind": "data", "tool": "san_luong", "args": {}, "missing": ["factory"]}))
        mes = Mes().install()
        set_flag(True)
        Clock.on()
        try:
            r = goi_analyze(client, "/analyze", json={"input": "sản lượng từ đầu ca tới giờ", "context": {"locale": "vi", "session_id": "32rc-nowin", "factoryCode": "TMS", "mesToken": "token-test-32r-c-gia"}}, headers={"Authorization": "Bearer " + API_KEY})
            try:
                body = r.json()
            except Exception:
                body = {}
        finally:
            Clock.off()
            mes.uninstall()
            set_flag(False)
        check("e2e no window: no scan", len(mes.scan_calls()) == 0 and (body.get("abstain") or body.get("needs_period")), (body.get("abstain"), body.get("needs_period"), mes.scan_calls()[:1]))
        cache.store.clear()
        Ctx.saved, Ctx.users = {}, []
        reply3 = jtxt({"thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "tăng ca hôm nay", "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ca", "ket_thuc": "bay_gio"}})
        LLM.reset(time_reply=lambda p, r=reply3: r, tool_reply=lambda p: jtxt({"kind": "data", "tool": "san_luong", "args": {}, "missing": ["factory"]}))
        mes = Mes().install()
        set_flag(True)
        Clock.on()
        try:
            r = goi_analyze(client, "/analyze", json={"input": "sản lượng tăng ca hôm nay", "context": {"locale": "vi", "session_id": "32rc-ot", "factoryCode": "TMS", "mesToken": "token-test-32r-c-gia"}}, headers={"Authorization": "Bearer " + API_KEY})
            try:
                body = r.json()
            except Exception:
                body = {}
        finally:
            Clock.off()
            mes.uninstall()
            set_flag(False)
        check("e2e overtime still blocked", (body.get("abstain") or {}).get("reason") == "ca_chua_tach" and len(mes.scan_calls()) == 0, (body.get("abstain"), mes.scan_calls()[:1]))
    finally:
        groq_keys.chat_async, groq_keys.has_keys, ts.ENABLED = saved["chat_async"], saved["has_keys"], saved["ENABLED"]
        appmod.intent_parser.parse, appmod.context_manager = saved["parse"], saved["ctx"]
        history.record_exchange, llm_router.route_llm = saved["record"], saved["route"]
        synthesis.generate_analysis, mes_gateway.request = saved["analysis"], saved["request"]
        cm_mod.CONTEXT_STALE_HOURS = saved["stale"]
        rc.get, rc.set, rc.delete = rc_saved
        set_flag(False)


gate_checks()
e2e_checks()
print("TONG: %d kiem, %d sai" % (total, fails))
print("%d/%d ca dung" % (total - fails, total))
print("XANH" if not fails else "HONG")
raise SystemExit(1 if fails else 0)

