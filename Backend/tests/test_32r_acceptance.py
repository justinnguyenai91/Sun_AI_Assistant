# -*- coding: utf-8 -*-
"""3.2-R "sang gio" (ATDD, D2) - acceptance suite written BEFORE the product code.
Design: docs/phien/thiet-ke-3.2R-sang-gio.md (section 5A = the 8 groups below). Zero Groq / MES / DB / Redis:
fake LLM (groq_keys.chat_async), fake MES (OeeService._fetch_all replay), in-memory cache, fixed clock.

Groups (case names start with the group tag):
  G1 understand_time prompt is generated from ontology `examples` (no example text in .py, none in the 120-sentence set)
  G2 output checker: bare / wrapped / accent-folded enums / unknown enum / non-substring phrase / stray digits
  G3 flags: both off -> tool_select prompt + cache key byte-identical to main; time flag alone drops the frame block
  G4 selector + planner: args["time_window"] survives, symbols dau_ca / bay_gio kept, from/to stay dates
  G5 gate: valid window -> no question; HoiLai reason -> that reason's own question (vi/en/ko); tier 1 error -> old find path
  G6 intraday tool with a replay MES (calendar 05:00 / 06:00 / error / before shift, half-open edges, MANUAL qty, finalYn,
     5xx, truncated, group_by line, cross-check against OEE B08d, vi/en/ko)
  G7 MUTATIONS block (applied later by Muse / tester; this file only checks the block is well formed)
  G8 the three real sentences end to end (chat -> /analyze -> new branch)

CONTRACTS CHOSEN WHERE THE DESIGN IS SILENT (listed in the hand-off report, coder may NOT change this file to fit):
  C1 hieu_cau.kiem_khung_thoi_gian(obj, cau) -> dict, always a frame; bad input -> {"kieu": "khong_ro"}; accepts bare or
     {"thoi_gian": {...}}.
  C2 time_understanding.understand_time(text, locale) -> frame dict (or {"thoi_gian": frame}); failure -> {"loi": code};
     it calls groq_keys.chat_async (prompt read from the payload, so no builder name is assumed); cache key "timeu:*".
  C3 ontology: khung.thoi_gian_kieu.<kieu>.examples = [{text, frame}]; language inferred (Hangul -> ko, Vietnamese
     diacritics -> vi, else en) unless the entry has an explicit `lang`; required for all kinds except khong_co / khong_ro.
  C4 the selector reads the tier-1 frame from tool_selector._khung_luot (existing seam); plan["time_result"] holds
     doi_moc output or {"hoi_lai": reason, ...} (phrase under "nguyen_van" and "phrase").
  C5 gate: app._needs_period_question(plan, saved_ctx, time_result=None) and
     app._hoi_ky(locale, time_result=None) (the question text for the reason).
  C6 tool_selector.to_semantic_plan(plan, text)["params"]["time_window"] carries args["time_window"] untouched.
  C7 production_intraday.sum_window(rows, t0, t1, group_by) -> {"total": n, "groups": {key: n}};
     production_intraday.run(plan) -> {"chat_text", "rows"} (HoiLai / KhongThay raised exactly like dem_serial_service).
  C8 B08d cross-check: sum_window([06:00 D, 06:00 D+1)) equals OeeService._load(D, D)["scans"] total (production day).

Run: python tests/test_32r_acceptance.py (from Backend, venv python). Prints "SAI <name>" per red case."""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import copy
import hashlib
import io
import json
import logging
import os
import re
import sys
import unicodedata
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-32r"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok32r-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://x32r:x@127.0.0.1:1/khong_co",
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
from app.planner import domain_registry  # noqa: E402
from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

logging.disable(logging.CRITICAL)

# New modules / keys may not exist yet: import in try, every dependent case turns red with a clear name.
try:
    from app.planner import time_understanding as TU
except Exception as _e:  # noqa: BLE001
    TU, TU_ERR = None, "%s: %s" % (type(_e).__name__, _e)
try:
    from app.adapters import production_intraday as PI
except Exception as _e:  # noqa: BLE001
    PI, PI_ERR = None, "%s: %s" % (type(_e).__name__, _e)

fails = total = 0
NAMES = []


def check(name, cond, got=None):
    global fails, total
    total += 1
    NAMES.append(name)
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:300],))


def guarded(name, fn):
    """Run one case body; an exception from missing product code is a red case, never a crash of the suite."""
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        check(name + " [raised]", False, "%s: %s" % (type(e).__name__, e))


def run(coro):
    return asyncio.run(coro)


VN = timezone(timedelta(hours=7))
D = date(2026, 10, 21)                      # Wednesday
NOW = datetime(2026, 10, 21, 10, 30, tzinfo=VN)
SENT1 = "sáng giờ sản lượng TMS thế nào ?"   # real sentence #1945 (chief of product)
SENT2 = "sáng sớm tới giờ"
SENT3 = "Từ 6h sáng tới giờ"


class Clock:
    """Fixed clock through the single shared source (gio_vn.bay_gio)."""
    real = gio_vn.bay_gio
    now = NOW

    @classmethod
    def on(cls, now=NOW):
        cls.now = now
        gio_vn.bay_gio = lambda n=None: cls.now if n is None else cls.real(n)

    @classmethod
    def off(cls):
        gio_vn.bay_gio = cls.real


# ---------------------------------------------------------------- fake LLM / cache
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
    """Fake groq_keys.chat_async. A tool_select call carries 'CONG CU:' in the system prompt; anything else is the
    understand_time call. time_reply / tool_reply: callable(payload) -> str content, or an Exception instance to raise."""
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
            raise RuntimeError("32r: unexpected LLM call")
        out = fn(payload)
        if isinstance(out, Exception):
            raise out
        return {"choices": [{"message": {"content": out}, "finish_reason": "stop"}]}


def jtxt(obj):
    return json.dumps(obj, ensure_ascii=False)


FRAME_SANG_GIO = {"kieu": "trong_ngay", "nguyen_van": "sáng giờ", "ngay": {"vi_tri": "nay"},
                  "bat_dau": "dau_ca", "ket_thuc": "bay_gio"}
FRAME_SANG_SOM = {"kieu": "trong_ngay", "nguyen_van": "sáng sớm tới giờ", "ngay": {"vi_tri": "nay"},
                  "bat_dau": "dau_ca", "ket_thuc": "bay_gio"}
FRAME_6H = {"kieu": "trong_ngay", "nguyen_van": "Từ 6h sáng tới giờ", "ngay": {"vi_tri": "nay"},
            "bat_dau": "gio", "gio_bat_dau_nguyen_van": "6h", "ket_thuc": "bay_gio"}


def install_llm_cache():
    c = Cache()
    rc = redis_cache.cache
    saved = (rc.get, rc.set, rc.delete, groq_keys.chat_async, groq_keys.has_keys)
    rc.get, rc.set, rc.delete = c.get, c.set, c.delete
    groq_keys.chat_async, groq_keys.has_keys = LLM.chat_async, (lambda: True)
    return c, saved


def restore_llm_cache(saved):
    rc = redis_cache.cache
    rc.get, rc.set, rc.delete, groq_keys.chat_async, groq_keys.has_keys = saved


def frame_of(r):
    if isinstance(r, dict) and isinstance(r.get("thoi_gian"), dict):
        return r["thoi_gian"]
    return r if isinstance(r, dict) else {}


# ================================================================= data files
def _norm_sentence(s):
    s = unicodedata.normalize("NFC", str(s)).strip().lower()
    return re.sub(r"\s+", " ", s)


with open(os.path.join(HERE, "du_lieu", "cau_kieu_thoi_gian.yaml"), encoding="utf-8") as _f:
    BO120 = yaml.safe_load(_f)
SET120 = {_norm_sentence(x["cau"]) for x in BO120}
check("G1-0 the 120-sentence set loads (guard for the overlap check)", len(BO120) == 120, len(BO120))
for _s in (SENT1, SENT2, SENT3):
    pass  # the real sentences are allowed to equal / sit inside the set; examples are what must not overlap

with open(os.path.join(BACKEND, "app", "config", "ontology.yaml"), encoding="utf-8") as _f:
    ONTO = yaml.safe_load(_f)
BANG = ((ONTO.get("khung") or {}).get("thoi_gian_kieu")) or {}

HANGUL = re.compile("[\\uac00-\\ud7af]")
VI_DIAC = re.compile("[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", re.I)


def lang_of(ex):
    if isinstance(ex, dict) and ex.get("lang") in ("vi", "en", "ko"):
        return ex["lang"]
    t = str((ex or {}).get("text") or "")
    return "ko" if HANGUL.search(t) else ("vi" if VI_DIAC.search(t) else "en")


def examples_of(bang):
    out = []
    for kieu, dac in bang.items():
        ex = dac.get("examples") if isinstance(dac, dict) else None
        for e in ex if isinstance(ex, list) else []:
            if isinstance(e, dict):
                out.append((kieu, e))
    return out


# ================================================================= G1 prompt from ontology
def g1():
    exs = examples_of(BANG)
    check("G1-1 ontology has khung.thoi_gian_kieu.<kieu>.examples", len(exs) > 0, "no `examples` key under any kind")
    kinds_need = [k for k in BANG if k not in ("khong_co", "khong_ro")]
    for k in kinds_need:
        langs = {lang_of(e) for kk, e in exs if kk == k}
        check("G1-2 kind %s has >=1 example per language vi/en/ko" % k, langs >= {"vi", "en", "ko"}, sorted(langs))
    check("G1-3 example exists for kind `ca` (the 'ca dem qua' failure)",
          any(kk == "ca" for kk, _ in exs))
    check("G1-4 example exists for trong_ngay with ngay.vi_tri=truoc",
          any(kk == "trong_ngay" and ((e.get("frame") or {}).get("ngay") or {}).get("vi_tri") == "truoc" for kk, e in exs))
    dup = [e.get("text") for _, e in exs if _norm_sentence(e.get("text")) in SET120]
    check("G1-5 no ontology example repeats a sentence of the 120-set", exs and not dup, dup or "no examples")
    # every example frame must itself pass the checker (the prompt must not teach what the checker rejects)
    if not hasattr(hc, "kiem_khung_thoi_gian"):
        check("G1-6 example frames pass hieu_cau.kiem_khung_thoi_gian", False, "kiem_khung_thoi_gian missing")
    else:
        bad = []
        for kk, e in exs:
            fr = e.get("frame")
            fr = fr.get("thoi_gian", fr) if isinstance(fr, dict) else fr
            r = frame_of(hc.kiem_khung_thoi_gian(fr, e.get("text")))
            if r.get("kieu") != (fr or {}).get("kieu"):
                bad.append(e.get("text"))
        check("G1-6 example frames pass hieu_cau.kiem_khung_thoi_gian", exs and not bad, bad or "no examples")
    # prompt follows the ontology
    if TU is None:
        for n in ("G1-7 prompt contains every ontology example", "G1-8 adding an example changes the prompt",
                  "G1-9 removing an example removes it from the prompt", "G1-10 no example / 120-set sentence is written in time_understanding.py",
                  "G1-11 call parameters: temperature 0, max_tokens 400, json_object, reasoning low"):
            check(n, False, "module app.planner.time_understanding missing: " + TU_ERR)
        return
    c, saved = install_llm_cache()
    Clock.on()
    try:
        def prompt_for(text):
            LLM.reset(time_reply=lambda p: jtxt(FRAME_SANG_GIO))
            c.store.clear()
            run(TU.understand_time(text, "vi"))
            p = LLM.time_calls[-1] if LLM.time_calls else {}
            return p, "\n".join(str(m.get("content")) for m in p.get("messages") or [])

        p, full = prompt_for("sáng giờ sản lượng")
        check("G1-7 prompt contains every ontology example", exs and all(str(e.get("text")) in full for _, e in exs),
              [e.get("text") for _, e in exs if str(e.get("text")) not in full][:3])
        check("G1-11 call parameters: temperature 0, max_tokens 400, json_object, reasoning low",
              p.get("temperature") == 0 and p.get("max_tokens") == 400
              and p.get("response_format") == {"type": "json_object"} and p.get("reasoning_effort") == "low", p)
        doc = getattr(domain_registry.get_registry(), "_doc", None) or {}
        tab = ((doc.get("khung") or {}).get("thoi_gian_kieu")) or {}
        if "ky_lich" in tab and isinstance(tab["ky_lich"], dict):
            marker = "xx-sentinel-example-32r"
            old = copy.deepcopy(tab["ky_lich"].get("examples"))
            try:
                tab["ky_lich"]["examples"] = list(old or []) + [{"text": marker, "frame": {"kieu": "ky_lich", "nguyen_van": marker,
                                                                                         "don_vi": "ngay", "vi_tri": "nay"}}]
                _, full2 = prompt_for("sáng giờ sản lượng")
                check("G1-8 adding an example changes the prompt", marker in full2 and marker not in full)
                if old:
                    tab["ky_lich"]["examples"] = [x for x in old][1:]
                    gone = str(old[0].get("text"))
                    _, full3 = prompt_for("sáng giờ sản lượng")
                    check("G1-9 removing an example removes it from the prompt", gone in full and gone not in full3, gone)
                else:
                    check("G1-9 removing an example removes it from the prompt", False, "ky_lich has no examples")
            finally:
                if old is None:
                    tab["ky_lich"].pop("examples", None)
                else:
                    tab["ky_lich"]["examples"] = old
        else:
            check("G1-8 adding an example changes the prompt", False, "ontology registry doc has no ky_lich")
            check("G1-9 removing an example removes it from the prompt", False, "ontology registry doc has no ky_lich")
        src = open(TU.__file__, encoding="utf-8").read()
        hard = [e.get("text") for _, e in exs if str(e.get("text")) in src] + [s for s in SET120 if len(s) > 12 and s in src.lower()]
        check("G1-10 no example / 120-set sentence is written in time_understanding.py", not hard, hard[:2])
    finally:
        Clock.off()
        restore_llm_cache(saved)


guarded("G1", g1)

# ================================================================= G2 output checker
def g2():
    # --- hieu_cau.kiem_khung_thoi_gian
    K = getattr(hc, "kiem_khung_thoi_gian", None)
    # 3.2-R v4 (S2 02/11): a rejected model frame keeps nothing of itself and
    # gets the same sentence-only deterministic fallback as an empty frame, so
    # "rejected" means: result == what {"kieu": "khong_ro"} gives for the same
    # sentence (khong_ro when the sentence holds no certain phrase).
    def _empty(cau):
        return frame_of(K({"kieu": "khong_ro"}, cau)) if K is not None else {"kieu": "khong_ro"}
    E1, E3 = _empty(SENT1), _empty(SENT3)
    cases = [
        ("G2-1 bare frame accepted", SENT1, FRAME_SANG_GIO, lambda r: r.get("kieu") == "trong_ngay" and r.get("bat_dau") == "dau_ca"),
        ("G2-2 wrapped {thoi_gian:{...}} accepted", SENT1, {"thoi_gian": FRAME_SANG_GIO},
         lambda r: r.get("kieu") == "trong_ngay" and r.get("ket_thuc") == "bay_gio"),
        ("G2-3 'trong_ngày' / 'bay_giờ' folded to ontology keys", SENT1,
         dict(FRAME_SANG_GIO, kieu="trong_ngày", ket_thuc="bay_giờ"),
         lambda r: r.get("kieu") == "trong_ngay" and r.get("ket_thuc") == "bay_gio"),
        ("G2-4 upper case + accent in nested ngay.vi_tri folded", SENT1,
         dict(FRAME_SANG_GIO, bat_dau="Đầu_Ca", ngay={"vi_tri": "Nay"}),
         lambda r: r.get("bat_dau") == "dau_ca" and (r.get("ngay") or {}).get("vi_tri") == "nay"),
        ("G2-5 unknown kind -> khong_ro", SENT1, dict(FRAME_SANG_GIO, kieu="luc_nao_do"), lambda r: r == E1),
        ("G2-6 unknown enum value (ket_thuc) -> khong_ro", SENT1, dict(FRAME_SANG_GIO, ket_thuc="luc_xe_chieu"),
         lambda r: r == E1),
        ("G2-7 unknown ngay.vi_tri -> khong_ro", SENT1, dict(FRAME_SANG_GIO, ngay={"vi_tri": "tuong_lai"}),
         lambda r: r == E1),
        ("G2-8 nguyen_van not a substring of the sentence -> khong_ro", SENT1, dict(FRAME_SANG_GIO, nguyen_van="chieu hom qua"),
         lambda r: r == E1 and "chieu hom qua" not in json.dumps(r, ensure_ascii=False)),
        ("G2-9 gio_bat_dau_nguyen_van not in sentence -> khong_ro", SENT3, dict(FRAME_6H, gio_bat_dau_nguyen_van="7h"),
         lambda r: r == E3 and "7h" not in json.dumps(r, ensure_ascii=False)),
        ("G2-10 digits outside *_nguyen_van (bat_dau='06:00') -> khong_ro", SENT3, dict(FRAME_6H, bat_dau="06:00"),
         lambda r: r == E3 and "06:00" not in json.dumps(r, ensure_ascii=False)),
        ("G2-11 model-invented from/to -> khong_ro", SENT1, dict(FRAME_SANG_GIO, **{"from": "2026-10-21"}),
         lambda r: r == E1 and "2026-10-21" not in json.dumps(r, ensure_ascii=False)),
        ("G2-12 valid hour frame keeps the copied phrase", SENT3, FRAME_6H,
         lambda r: r.get("kieu") == "trong_ngay" and r.get("gio_bat_dau_nguyen_van") == "6h"),
        ("G2-13 non-dict garbage -> khong_ro, no raise", SENT1, "not json at all", lambda r: r.get("kieu") == "khong_ro"),
        ("G2-14 khong_co passes through", "san luong", {"kieu": "khong_co"}, lambda r: r.get("kieu") == "khong_co"),
    ]
    for name, cau, obj, ok in cases:
        if K is None:
            check(name, False, "hieu_cau.kiem_khung_thoi_gian missing")
            continue
        try:
            r = frame_of(K(copy.deepcopy(obj), cau))
        except Exception as e:  # noqa: BLE001
            check(name, False, "raised %s: %s" % (type(e).__name__, e))
            continue
        check(name, ok(r), r)
    # --- understand_time end to end with the fake LLM
    TCASES = [
        ("G2-15 understand_time: bare model output", lambda p: jtxt(FRAME_SANG_GIO), SENT1,
         lambda r: frame_of(r).get("kieu") == "trong_ngay" and frame_of(r).get("bat_dau") == "dau_ca"),
        ("G2-16 understand_time: wrapped model output", lambda p: jtxt({"thoi_gian": FRAME_SANG_GIO}), SENT1,
         lambda r: frame_of(r).get("kieu") == "trong_ngay"),
        ("G2-17 understand_time: accented enum folded", lambda p: jtxt(dict(FRAME_SANG_GIO, kieu="trong_ngày", ket_thuc="bay_giờ")), SENT1,
         lambda r: frame_of(r).get("kieu") == "trong_ngay" and frame_of(r).get("ket_thuc") == "bay_gio"),
        ("G2-18 understand_time: invented enum -> khong_ro", lambda p: jtxt(dict(FRAME_SANG_GIO, bat_dau="luc_nao")), SENT1,
         lambda r: frame_of(r) == E1),
        ("G2-19 understand_time: model copies a phrase not in the sentence -> khong_ro",
         lambda p: jtxt(dict(FRAME_SANG_GIO, nguyen_van="chieu qua")), SENT1,
         lambda r: frame_of(r) == E1 and "chieu qua" not in json.dumps(frame_of(r), ensure_ascii=False)),
        ("G2-20 understand_time: 429 -> {'loi': code}, no raise", lambda p: RuntimeError("HTTP 429 Too Many Requests"), SENT1,
         lambda r: isinstance(r, dict) and bool(r.get("loi"))),
        ("G2-21 understand_time: broken JSON -> {'loi': code}", lambda p: "{not json", SENT1,
         lambda r: isinstance(r, dict) and bool(r.get("loi"))),
    ]
    for name, reply, cau, ok in TCASES:
        if TU is None:
            check(name, False, "module app.planner.time_understanding missing: " + TU_ERR)
            continue
        c, saved = install_llm_cache()
        Clock.on()
        try:
            LLM.reset(time_reply=reply)
            check(name, ok(run(TU.understand_time(cau, "vi"))))
        except Exception as e:  # noqa: BLE001
            check(name, False, "raised %s: %s" % (type(e).__name__, e))
        finally:
            Clock.off()
            restore_llm_cache(saved)
    # --- cache: success cached under timeu:, errors never cached
    if TU is None:
        for n in ("G2-22 success cached under timeu: (second call, 0 LLM)", "G2-23 error is not cached (next call asks the LLM again)"):
            check(n, False, "module app.planner.time_understanding missing")
        return
    c, saved = install_llm_cache()
    Clock.on()
    try:
        LLM.reset(time_reply=lambda p: jtxt(FRAME_SANG_GIO))
        run(TU.understand_time(SENT1, "vi"))
        run(TU.understand_time(SENT1, "vi"))
        check("G2-22 success cached under timeu: (second call, 0 LLM)",
              len(LLM.time_calls) == 1 and any(str(k).startswith("timeu:") for k in c.store), (len(LLM.time_calls), list(c.store)))
        c.store.clear()
        LLM.reset(time_reply=lambda p: RuntimeError("timeout"))
        run(TU.understand_time(SENT2, "vi"))
        run(TU.understand_time(SENT2, "vi"))
        check("G2-23 error is not cached (next call asks the LLM again)",
              len(LLM.time_calls) == 2 and not any(str(k).startswith("timeu:") for k in c.store), (len(LLM.time_calls), list(c.store)))
    finally:
        Clock.off()
        restore_llm_cache(saved)


guarded("G2", g2)

# ================================================================= G3 flags
# Hashes measured on main (commit 454866e8) with both flags off, clock fixed at NOW.
H_PAYLOAD_OFF = "748e2a173b0017f990c9b3df8352b890efc153636bf9d3fd2213643a3f6249ed"
H_KEY_OFF = "98292571ab0a192e11fadfca"
H_MSGS_OFF = "ffb35c0318a3d88f7dfd472ba55008dee39e92b5b24bb2508afb899a6eb36945"
CTX3 = {"factory_code": "TMS"}
MARK_TIME_BLOCK = "\"thoi_gian\":{\"kieu\":\"<kieu>\"}"      # first line of ts._khoi_thoi_gian_prompt()


def with_flags(khung=None, thoi=None):
    for k, v in (("HIEU_CAU_KHUNG", khung), ("HIEU_CAU_THOI_GIAN", thoi)):
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def g3():
    Clock.on()
    c, saved = install_llm_cache()
    try:
        with_flags()
        LLM.reset(tool_reply=lambda p: jtxt({"kind": "data", "tool": "san_luong", "args": {}}),
                  time_reply=lambda p: jtxt(FRAME_SANG_GIO))
        c.store.clear()
        r = run(ts.goi_tool_select(SENT1, dict(CTX3), "vi"))
        pay = LLM.tool_calls[0] if LLM.tool_calls else {}
        h = hashlib.sha256(json.dumps(pay, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
        check("G3-1 both flags off: tool_select payload byte-identical to main (hash)", h == H_PAYLOAD_OFF, h)
        check("G3-2 both flags off: tool_select cache key identical to main", r.get("cache_key") == "toolsel:" + H_KEY_OFF, r.get("cache_key"))
        h2 = hashlib.sha256(json.dumps(ts._build_messages(SENT1, dict(CTX3), "vi", khung=False), sort_keys=True,
                                       ensure_ascii=False).encode("utf-8")).hexdigest()
        check("G3-3 both flags off: _build_messages identical to main (hash)", h2 == H_MSGS_OFF, h2)
        check("G3-4 both flags off: no understand_time LLM call", len(LLM.time_calls) == 0, len(LLM.time_calls))
        # time flag alone
        with_flags(thoi="bat")
        LLM.reset(tool_reply=lambda p: jtxt({"kind": "data", "tool": "san_luong", "args": {}}),
                  time_reply=lambda p: jtxt(FRAME_SANG_GIO))
        c.store.clear()
        run(ts.goi_tool_select(SENT1, dict(CTX3), "vi"))
        sys1 = str(((LLM.tool_calls[0] if LLM.tool_calls else {}).get("messages") or [{}])[0].get("content"))
        check("G3-5 only HIEU_CAU_THOI_GIAN=bat: tool_select prompt has no frame / time block",
              bool(LLM.tool_calls) and MARK_TIME_BLOCK not in sys1, sys1[:80])
        # both flags on: the time block must leave the tool_select prompt (it moves to understand_time)
        with_flags(khung="bat", thoi="bat")
        LLM.reset(tool_reply=lambda p: jtxt({"kind": "data", "tool": "san_luong", "args": {}}),
                  time_reply=lambda p: jtxt(FRAME_SANG_GIO))
        c.store.clear()
        run(ts.goi_tool_select(SENT1, dict(CTX3), "vi"))
        sys2 = str(((LLM.tool_calls[0] if LLM.tool_calls else {}).get("messages") or [{}])[0].get("content"))
        check("G3-6 frame flag + time flag: time block is NOT in the tool_select prompt", LLM.tool_calls and MARK_TIME_BLOCK not in sys2,
              "block still in prompt" if MARK_TIME_BLOCK in sys2 else "no tool_select call")
        with_flags(khung="bat")
        check("G3-7 frame flag alone: prompt unchanged by this work (still has no time block)",
              MARK_TIME_BLOCK not in ts._build_messages(SENT1, dict(CTX3), "vi", khung=True)[0]["content"])
        # time flag on -> exactly one understand_time call, run next to tool_select (both happen)
        with_flags(thoi="bat")
        LLM.reset(tool_reply=lambda p: jtxt({"kind": "data", "tool": "san_luong", "args": {}}),
                  time_reply=lambda p: jtxt(FRAME_SANG_GIO))
        c.store.clear()
        if TU is None:
            check("G3-8 time flag on: exactly one understand_time call per data question", False, "module missing: " + TU_ERR)
        else:
            run(TU.understand_time(SENT1, "vi"))
            check("G3-8 time flag on: exactly one understand_time call per data question", len(LLM.time_calls) == 1, len(LLM.time_calls))
        # the old cache key suffix must not leak into flags-off behaviour
        with_flags()
        c.store.clear()
        k_off = ts._khoa_cache(SENT1, dict(CTX3), "vi")
        with_flags(thoi="bat")
        check("G3-9 time flag on changes the tool_select cache key (plans from the two modes never mix)",
              ts._khoa_cache(SENT1, dict(CTX3), "vi") != k_off)
    finally:
        with_flags()
        Clock.off()
        restore_llm_cache(saved)


guarded("G3", g3)

# ================================================================= G4 selector + planner
def reconcile(text, tg, tool="san_luong", flags_thoi="bat"):
    with_flags(thoi=flags_thoi)
    Clock.on()
    try:
        ts._khung_luot.set({"thoi_gian": tg})
        t = ts.tool_by_name(tool)
        plan = {"kind": "data", "tool": tool, "entity": t["entity"], "args": {"factory": "TMS"}}
        return ts.reconcile_with_text(plan, text, {})
    finally:
        ts._khung_luot.set(None)
        with_flags()
        Clock.off()


def g4():
    day = D.isoformat()
    p = reconcile(SENT1, FRAME_SANG_GIO)
    a = p.get("args") or {}
    check("G4-1 time_window kept for trong_ngay dau_ca", a.get("time_window") == {
        "start": "dau_ca", "end": "bay_gio", "day": day, "detail": "trong_ngay:dau_ca", "phrase": "sáng giờ"}, a.get("time_window"))
    check("G4-2 dau_ca / bay_gio stay SYMBOLS (not frozen to a clock time)",
          (a.get("time_window") or {}).get("start") == "dau_ca" and (a.get("time_window") or {}).get("end") == "bay_gio")
    check("G4-3 from / to stay plain dates", (a.get("from"), a.get("to")) == (day, day), (a.get("from"), a.get("to")))
    a3 = reconcile(SENT3, FRAME_6H).get("args") or {}
    check("G4-4 explicit hour: start is ISO with +07:00, end stays 'bay_gio'",
          (a3.get("time_window") or {}).get("start") == day + "T06:00+07:00" and (a3.get("time_window") or {}).get("end") == "bay_gio"
          and (a3.get("time_window") or {}).get("phrase") == "Từ 6h sáng tới giờ", a3.get("time_window"))
    fr = dict(FRAME_SANG_GIO, ket_thuc="het_ca", nguyen_van="sáng giờ")
    a4 = reconcile(SENT1, fr).get("args") or {}
    check("G4-5 ket_thuc het_ca kept as symbol", (a4.get("time_window") or {}).get("end") == "het_ca", a4.get("time_window"))
    # calendar-day invariants: no time_window outside trong_ngay / ca
    wk = {"kieu": "ky_lich", "nguyen_van": "tuần trước", "don_vi": "tuan", "vi_tri": "truoc"}
    a5 = reconcile("lỗi tuần trước", wk, tool="loi").get("args") or {}
    check("G4-6 ky_lich (week): no time_window, from/to week as before", "time_window" not in a5 and a5.get("from") == "2026-10-12"
          and a5.get("to") == "2026-10-18", a5)
    a6 = reconcile("sản lượng tháng này", {"kieu": "ky_lich", "nguyen_van": "tháng này", "don_vi": "thang", "vi_tri": "nay"}).get("args") or {}
    check("G4-7 ky_lich (month): no time_window", "time_window" not in a6 and a6.get("from") == "2026-10-01", a6)
    # time_result for the gate
    pc = reconcile("sản lượng ca đêm qua", {"kieu": "ca", "nguyen_van": "ca đêm qua", "ca_nguyen_van": "ca đêm", "ngay": {"vi_tri": "truoc"}})
    tr = pc.get("time_result")
    check("G4-8 ca without calendar: plan['time_result'] carries hoi_lai=ca_chua_co_lich",
          isinstance(tr, dict) and tr.get("hoi_lai") == "ca_chua_co_lich", tr)
    pw = reconcile(SENT1, FRAME_SANG_GIO)
    tr = pw.get("time_result")
    check("G4-9 valid window: plan['time_result'] is the doi_moc mark (no hoi_lai)",
          isinstance(tr, dict) and not tr.get("hoi_lai") and tr.get("from") == day, tr)
    # byte-identical survival through the planner seam (to_semantic_plan -> Planner._semantic_phase)
    tw = (pw.get("args") or {}).get("time_window")
    sem = ts.to_semantic_plan(pw, SENT1) if tw else {}
    check("G4-10 to_semantic_plan keeps time_window byte-identical",
          tw and json.dumps((sem.get("params") or {}).get("time_window"), sort_keys=True, ensure_ascii=False)
          == json.dumps(tw, sort_keys=True, ensure_ascii=False), (sem.get("params") or {}).keys() if sem else "no time_window to carry")
    try:
        from app.planner.planner import Planner
        pl = Planner.__new__(Planner)
        req = {"_tool_plan": pw, "user_input": SENT1, "original_input": SENT1, "context": {"factoryCode": "TMS"}}
        out = pl._semantic_phase(req)
        check("G4-11 Planner._semantic_phase keeps time_window byte-identical",
              tw and (out.get("params") or {}).get("time_window") == tw, (out.get("params") or {}).keys())
    except Exception as e:  # noqa: BLE001
        check("G4-11 Planner._semantic_phase keeps time_window byte-identical", False, "%s: %s" % (type(e).__name__, e))
    # flag off: reconcile exactly as before (no time_window even for a trong_ngay frame in the lane)
    aoff = reconcile(SENT1, FRAME_SANG_GIO, flags_thoi=None).get("args") or {}
    check("G4-12 HIEU_CAU_THOI_GIAN off: no time_window (old path untouched)", "time_window" not in aoff, aoff)


guarded("G4", g4)

# ================================================================= G5 gate
PLAN_SL = {"kind": "data", "tool": "san_luong", "entity": "production", "args": {}}
TR_OK = {"from": D.isoformat(), "to": D.isoformat(), "gio_tu": "06:00", "gio_den": "10:30",
         "do_chi_tiet": "trong_ngay:dau_ca", "nguon": "mac_dinh"}


def g5():
    f = appmod._needs_period_question
    # R5C: D2 chi doc phieu (text khong con la tham so); phieu khong ky -> hoi lai.
    base = f(PLAN_SL, {})
    check("G5-0 guard: without time_result the ticket without period still asks (R5C: gate reads only the ticket)",
          base is True, base)
    def call(text, tr, plan=PLAN_SL, saved=None):
        # text kept for readability; the gate does not read it (R5C).
        try:
            return f(plan, saved or {}, time_result=tr)
        except TypeError as e:
            return "TypeError: " + str(e)
    check("G5-1 valid window -> no question", call(SENT1, TR_OK) is False, call(SENT1, TR_OK))
    check("G5-2 valid window for a second phrasing -> no question", call("sản lượng sáng sớm tới giờ của TMS", TR_OK) is False)
    check("G5-3 HoiLai(gio_la) -> asks", call(SENT1, {"hoi_lai": "gio_la"}) is True, call(SENT1, {"hoi_lai": "gio_la"}))
    check("G5-4 tier 1 error -> R5C: no text fallback, ticket without period asks",
          call("sản lượng tháng 10", {"loi": "429"}) is True, call("sản lượng tháng 10", {"loi": "429"}))
    check("G5-5 tier 1 error -> same verdict as no time_result for an unreadable sentence",
          call(SENT1, {"loi": "timeout"}) == base, call(SENT1, {"loi": "timeout"}))
    check("G5-6 khong_co with inherited period -> old inherit path (no question)",
          call("thế còn DJVN thì sao", None, saved={"last_time_from": "2026-10-01", "last_time_to": "2026-10-20"}) is False)
    check("G5-7 khong_ro asks", call(SENT1, {"hoi_lai": "khong_ro", "nguyen_van": "sáng giờ", "phrase": "sáng giờ"}) is True)
    # the question text per reason
    hk = getattr(appmod, "_hoi_ky", None)

    def q(locale, tr):
        try:
            return hk(locale, time_result=tr)
        except TypeError as e:
            return "TypeError: " + str(e)

    gen = {lc: hk(lc) for lc in ("vi", "en", "ko")}
    reasons = ("gio_la", "khung_dao", "ca_chua_co_lich")
    for lc in ("vi", "en", "ko"):
        txt = {r: q(lc, {"hoi_lai": r}) for r in reasons}
        ok = all(isinstance(v, str) and v.strip() and not v.startswith("TypeError") and v != gen[lc] for v in txt.values())
        check("G5-8 %s: each reason has its own question (not the generic period menu)" % lc, ok, txt.get("gio_la"))
        check("G5-9 %s: the three reasons ask three different things" % lc, ok and len(set(txt.values())) == 3)
    vi, en, ko = (q(lc, {"hoi_lai": "gio_la"}) for lc in ("vi", "en", "ko"))
    check("G5-10 gio_la question differs by language", len({vi, en, ko}) == 3 and not any(x.startswith("TypeError") for x in (vi, en, ko)))
    qr = q("vi", {"hoi_lai": "khong_ro", "nguyen_van": "sáng giờ", "phrase": "sáng giờ"})
    check("G5-11 khong_ro question echoes the copied phrase", isinstance(qr, str) and "sáng giờ" in qr, qr)


guarded("G5", g5)

# ================================================================= G6 intraday tool, replay MES
def _utc(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m, tzinfo=VN).astimezone(timezone.utc)


def seg(line, ca_ma, ca_ten, tu, den, day):
    a, b = _utc(day, tu), _utc(day, den)
    if b <= a:
        b += timedelta(days=1)
    return {"workDate": day.isoformat(), "state": "RUNNING",
            "process": {"code": "P-" + line, "finalYn": "Y", "line": {"code": line}},
            "shift": {"code": ca_ma, "name": ca_ten},
            "startDateTime": a.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "endDateTime": b.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startTime": a.strftime("%H:%M:%S"), "endTime": b.strftime("%H:%M:%S"),
            "workTime": (b - a).total_seconds() / 60}


def lich_items(first="05:00"):
    """L1 starts at `first`, L2 starts later (factory-level 'dau ca' = the earliest, Q-R1)."""
    return [seg("L1", "D001001", "SHIFT 1", first, "14:00", D), seg("L2", "D001001", "SHIFT 1", "07:00", "15:00", D)]


def scan(vn_hhmm, qty, line="L1", final="Y", day=D, actual=None):
    h, m = int(vn_hhmm[:2]), int(vn_hhmm[3:5])
    t = datetime(day.year, day.month, day.day, h, m, tzinfo=VN).astimezone(timezone.utc)
    # MES production day starts 06:00 VN: scans before 06:00 belong to the previous day
    act = actual or (day if (h, m) >= (6, 0) else day - timedelta(days=1)).isoformat()
    return {"factoryCode": "FAC01", "lineCode": line, "serialQty": qty, "finalYn": final, "reflect": "Y",
            "productionTime": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "actualDate": act}


SCANS = [
    scan("04:59", 7), scan("05:00", 11, "L2"), scan("05:59", 13), scan("06:00", 17),
    scan("08:15", 100), scan("09:00", 25, "L2"),            # 25 = MANUAL scan, serialQty > 1
    scan("09:30", 400, final="N"),                           # not final: must never be counted
    scan("10:29", 3), scan("10:30", 1000), scan("10:45", 5000),
]
# expected sums
S_0500, S_0600 = 11 + 13 + 17 + 100 + 25 + 3, 17 + 100 + 25 + 3         # 169 / 145
S_L1_0600, S_L2_0600 = 17 + 100 + 3, 25


class Mes:
    def __init__(self, rows=SCANS, lich=None, lich_err=False, scan_err=None, truncated=0):
        self.rows, self.lich = rows, lich_items() if lich is None else lich
        self.lich_err, self.scan_err, self.truncated = lich_err, scan_err, truncated
        self.calls = []

    async def fetch(self, factory, path, params, token=None):
        self.calls.append((path, dict(params), token))
        if path == "/work-calendar/search":
            if self.lich_err:
                raise RuntimeError("calendar 500")
            return _Rows(self.lich)
        if path == SCAN_PATH:
            if self.scan_err:
                raise self.scan_err
            out = _Rows(r for r in self.rows if params["from"] <= r["actualDate"] <= params["to"]
                        and (params.get("finalYn") is None or r.get("finalYn", "Y") == params["finalYn"]))
            out.truncated = self.truncated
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


def window(start="dau_ca", end="bay_gio", detail="trong_ngay:dau_ca", phrase="sáng giờ"):
    return {"start": start, "end": end, "day": D.isoformat(), "detail": detail, "phrase": phrase}


def run_tool(mes, args=None, locale="vi", fac="TMS", now=NOW):
    """Returns (chat_text, rows, raised_exception_or_None). HoiLai / KhongThay carry their own .text(locale)."""
    mes.install()
    Clock.on(now)
    try:
        plan = {"filters": {"factoryCode": fac}, "args": args if args is not None else {"time_window": window()},
                "text": SENT1, "locale": locale}
        with auth_plan.nguoi_hoi({"mes_token": "tok-gia"}):
            try:
                r = run(PI.run(plan))
                return r.get("chat_text") or "", r.get("rows") or [], None
            except Exception as e:  # noqa: BLE001
                txt = e.text(locale) if hasattr(e, "text") else ""
                return txt, [], e
    finally:
        Clock.off()
        mes.uninstall()


def nums(text):
    return {int(x) for x in re.findall(r"\d+", re.sub(r"(?<=\d)[.,](?=\d{3}\b)", "", str(text)))}


def tot(r):
    if isinstance(r, dict):
        return r.get("total")
    return r


def g6():
    names = ["G6-1 calendar 05:00: sum over [05:00, now) = %d" % S_0500, "G6-2 calendar 05:00: text names 05:00 and 10:30",
             "G6-3 calendar 06:00: 05:59 out, 06:00 in = %d" % S_0600, "G6-4 calendar 05:00: from = D-1 (before-06:00 start)",
             "G6-5 calendar 06:00: from = D-1 (MES files early scans under the previous date, S2 02/11)", "G6-6 calendar error: default 06:00 and the answer says the calendar was unreadable",
             "G6-7 before shift (04:30 < 05:00): no scan call, no number", "G6-8 half-open end: scan at 10:30 not counted",
             "G6-9 MANUAL serialQty>1 summed", "G6-10 finalYn=N never counted; params displayType=actual finalYn=Y reflect=Y",
             "G6-11 MES 5xx: error text, no number", "G6-12 truncated: stated in the answer",
             "G6-13 group_by line: per-line numbers", "G6-14 group_by shift/process: asks, 0 scan call",
             "G6-15 explicit hour start (06:00 ISO) ignores the calendar", "G6-16 no % rate in the answer (Q-R2)",
             "G6-17 en answer", "G6-18 ko answer", "G6-19 earliest start across lines (L2 07:00 is not 'dau ca')",
             "G6-20 token of the asker reaches the MES calls"]
    if PI is None:
        for n in names + ["G6-21 sum_window half-open edges", "G6-22 sum_window groups by lineCode", "G6-23 sum_window skips unreadable time",
                          "G6-24 sum_window empty", "G6-25 cross-check == OEE B08d on the same replay"]:
            check(n, False, "module app.adapters.production_intraday missing: " + PI_ERR)
        return
    t_05 = run_tool(Mes())
    check(names[0], S_0500 in nums(t_05[0]) and not t_05[2], t_05[0])
    check(names[1], "05:00" in t_05[0] and "10:30" in t_05[0], t_05[0])
    m06 = Mes(lich=lich_items("06:00"))
    t_06 = run_tool(m06)
    check(names[2], S_0600 in nums(t_06[0]) and S_0500 not in nums(t_06[0]), t_06[0])
    m05 = Mes()
    run_tool(m05)
    check(names[3], m05.scan_calls() and m05.scan_calls()[0][1].get("from") == "2026-10-20", m05.scan_calls())
    check(names[4], m06.scan_calls() and m06.scan_calls()[0][1].get("from") == "2026-10-20", m06.scan_calls())
    me = Mes(lich_err=True)
    t_e = run_tool(me)
    check(names[5], S_0600 in nums(t_e[0]) and "06:00" in t_e[0] and t_e[0] != t_06[0], t_e[0])
    mb = Mes()
    t_b = run_tool(mb, now=datetime(2026, 10, 21, 4, 30, tzinfo=VN))
    check(names[6], len(mb.scan_calls()) == 0 and not (nums(t_b[0]) & {S_0500, S_0600, 0 + 7}), (len(mb.scan_calls()), t_b[0]))
    check(names[7], 1000 not in nums(t_05[0]) and 1169 not in nums(t_05[0]) and 5000 not in nums(t_05[0]), t_05[0])
    check(names[8], 25 <= S_0600 and S_0600 in nums(t_06[0]), t_06[0])
    sp = (m06.scan_calls() or [(None, {}, None)])[0][1]
    check(names[9], 400 not in nums(t_06[0]) and sp.get("displayType") == "actual" and sp.get("finalYn") == "Y" and sp.get("reflect") == "Y", sp)
    m5 = Mes(scan_err=RuntimeError("HTTP 503"))
    t_5 = run_tool(m5)
    check(names[10], not (nums(t_5[0]) & {S_0500, S_0600}) and bool(t_5[0].strip()) and not t_5[1], t_5[0])
    mt = Mes(truncated=5)
    t_t = run_tool(mt)
    check(names[11], t_t[0] != t_05[0] and S_0500 in nums(t_t[0]), t_t[0])
    t_g = run_tool(Mes(lich=lich_items("06:00")), args={"time_window": window(), "group_by": ["line"]})
    check(names[12], {S_L1_0600, S_L2_0600} <= nums(t_g[0]) and "L1" in t_g[0] and "L2" in t_g[0], t_g[0])
    mg = Mes()
    t_x = run_tool(mg, args={"time_window": window(), "group_by": ["shift"]})
    check(names[13], len(mg.scan_calls()) == 0 and not (nums(t_x[0]) & {S_0500, S_0600}) and bool(t_x[0].strip()), t_x[0])
    mh = Mes()
    t_h = run_tool(mh, args={"time_window": window(start=D.isoformat() + "T06:00+07:00", detail="trong_ngay:gio", phrase="Từ 6h sáng tới giờ")})
    check(names[14], S_0600 in nums(t_h[0]) and "06:00" in t_h[0], t_h[0])
    check(names[15], "%" not in t_05[0], t_05[0])
    t_en = run_tool(Mes(lich=lich_items("06:00")), locale="en")
    t_ko = run_tool(Mes(lich=lich_items("06:00")), locale="ko")
    check(names[16], S_0600 in nums(t_en[0]) and t_en[0] != t_06[0] and not HANGUL.search(t_en[0]) and "06:00" in t_en[0], t_en[0])
    check(names[17], S_0600 in nums(t_ko[0]) and HANGUL.search(t_ko[0]) and t_ko[0] != t_en[0], t_ko[0])
    check(names[18], "05:00" in t_05[0] and "07:00" not in t_05[0], t_05[0])
    check(names[19], all(c[2] == "tok-gia" for c in m05.calls) and m05.calls, [c[2] for c in m05.calls])
    # pure function
    t0, t1 = datetime(2026, 10, 21, 6, 0, tzinfo=VN), datetime(2026, 10, 21, 10, 30, tzinfo=VN)
    r = PI.sum_window(copy.deepcopy(SCANS), t0, t1, [])
    check("G6-21 sum_window half-open edges ([06:00,10:30): 05:59 out, 06:00 in, 10:30 out)", tot(r) == S_0600 + 400, r)
    rg = PI.sum_window(copy.deepcopy(SCANS), t0, t1, ["line"])
    grp = rg.get("groups") if isinstance(rg, dict) else None
    check("G6-22 sum_window groups by lineCode", isinstance(grp, dict) and grp.get("L1") == S_L1_0600 + 400 and grp.get("L2") == S_L2_0600, rg)
    junk = copy.deepcopy(SCANS) + [{"productionTime": "garbage", "serialQty": 9, "lineCode": "L1"}, {"serialQty": 9, "lineCode": "L1"}]
    check("G6-23 sum_window skips unreadable time without raising", tot(PI.sum_window(junk, t0, t1, [])) == S_0600 + 400)
    check("G6-24 sum_window empty", tot(PI.sum_window([], t0, t1, [])) == 0)
    # cross-check with OEE B08d (production day D = [06:00 D, 06:00 D+1))
    day_rows = copy.deepcopy(SCANS) + [scan("23:30", 31), scan("00:30", 41, day=D + timedelta(days=1)),
                                       scan("06:00", 59, day=D + timedelta(days=1))]
    mm = Mes(rows=day_rows).install()
    try:
        load = run(get_oee_service()._load("TMS", D.isoformat(), D.isoformat()))
        b08d = sum(s["qty"] for s in load.get("scans") or [])
    except Exception as e:  # noqa: BLE001
        b08d = "OEE _load raised %s: %s" % (type(e).__name__, e)
    finally:
        mm.uninstall()
    d0 = datetime(2026, 10, 21, 6, 0, tzinfo=VN)
    d1 = datetime(2026, 10, 22, 6, 0, tzinfo=VN)
    fin = [r for r in day_rows if r.get("finalYn") == "Y"]
    check("G6-25 cross-check: sum_window over the production day == OEE B08d actual_qty (one definition of output)",
          tot(PI.sum_window(fin, d0, d1, [])) == b08d, (tot(PI.sum_window(fin, d0, d1, [])), b08d))


guarded("G6", g6)

# ================================================================= G7 mutations (applied later by Muse / tester)
MUTATIONS = {
    "M1 put the [:10] cut back in tool_selector.reconcile_with_text (drop time_window)": ["G4-1", "G4-4", "G4-10", "G8 e2e"],
    "M2 gate reads only find (ignore time_result)": ["G5-1", "G5-2", "G5-8", "G8 e2e"],
    "M3 hard-code 06:00 instead of the calendar": ["G6-1", "G6-2", "G6-4", "G6-19", "G8 e2e"],
    "M4 filter by actualDate instead of productionTime": ["G6-1", "G6-3", "G6-21", "G6-25"],
    "M5 drop the flag split (time block returns to the tool_select prompt under both flags)": ["G3-6"],
    "M6 treat finalYn=N as final (drop finalYn=Y param and filter)": ["G6-10"],
    "M7 close the end edge (include scans at 'now')": ["G6-8", "G6-21"],
    "M8 drop the checker's accent folding": ["G2-3", "G2-4", "G2-17"],
    "M9 drop the substring check on nguyen_van": ["G2-8", "G2-9", "G2-19"],
    "M10 cache errors from understand_time": ["G2-23"],
    "M11 flags off but prompt / cache key changed": ["G3-1", "G3-2", "G3-3"],
}


def g7():
    for mut, prefixes in MUTATIONS.items():
        missing = [p for p in prefixes if not any(n.startswith(p) for n in NAMES)]
        check("G7 mutation block is well formed: %s" % mut[:40], not missing and prefixes, missing)


# ================================================================= G8 three real sentences, chat -> /analyze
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


def g8():
    # tier 1 unit part: the three sentences give the expected symbols through understand_time + the selector
    expect = {
        SENT1: (jtxt({"thoi_gian": FRAME_SANG_GIO}), "dau_ca", "bay_gio"),
        SENT2: (jtxt(dict(FRAME_SANG_SOM, kieu="trong_ngày")), "dau_ca", "bay_gio"),
        SENT3: (jtxt(FRAME_6H), D.isoformat() + "T06:00+07:00", "bay_gio"),
    }
    for sent, (reply, st, en) in expect.items():
        tag = sent[:12]
        if TU is None:
            check("G8 [%s] understand_time frame trong_ngay" % tag, False, "module app.planner.time_understanding missing")
        else:
            c, saved = install_llm_cache()
            Clock.on()
            try:
                LLM.reset(time_reply=lambda p, r=reply: r)
                fr = frame_of(run(TU.understand_time(sent, "vi")))
                check("G8 [%s] understand_time frame trong_ngay" % tag, fr.get("kieu") == "trong_ngay", fr)
            finally:
                Clock.off()
                restore_llm_cache(saved)
            fr = fr if fr.get("kieu") == "trong_ngay" else {}
        tw = (reconcile(sent, json.loads(reply).get("thoi_gian", json.loads(reply)) if sent != SENT2 else FRAME_SANG_SOM).get("args") or {}).get("time_window") or {}
        check("G8 [%s] time_window start -> end = %s -> %s" % (tag, st, en), (tw.get("start"), tw.get("end")) == (st, en), tw)

    # end to end: /analyze with fake LLM (tool_select + understand_time) and replay MES
    saved = {"chat_async": groq_keys.chat_async, "has_keys": groq_keys.has_keys, "ENABLED": ts.ENABLED,
             "parse": appmod.intent_parser.parse, "ctx": appmod.context_manager, "record": history.record_exchange,
             "route": llm_router.route_llm, "analysis": synthesis.generate_analysis, "request": mes_gateway.request,
             "stale": cm_mod.CONTEXT_STALE_HOURS}
    cache = Cache()
    rc = redis_cache.cache
    rc_saved = (rc.get, rc.set, rc.delete)

    async def fake_none(*a, **kw):
        return None

    async def fake_intent(query):
        return {"intent": "statistic", "source": "32r"}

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
    with_flags(thoi="bat")
    try:
        # (sentence, understand_time reply, expected sum, expected start text, calendar start)
        runs = [(SENT1, jtxt({"thoi_gian": FRAME_SANG_GIO}), S_0500, "05:00"),
                (SENT2, jtxt(dict(FRAME_SANG_SOM, kieu="trong_ngày")), S_0500, "05:00"),
                (SENT3, jtxt(FRAME_6H), S_0600, "06:00")]
        for fac in ("TMS", "DJVN"):
            for sent, reply, want, start in runs:
                tag = "%s %s" % (fac, sent[:14])
                cache.store.clear()
                Ctx.saved, Ctx.users = {}, []
                LLM.reset(time_reply=lambda p, r=reply: r,
                          tool_reply=lambda p: jtxt({"kind": "data", "tool": "san_luong", "args": {}, "missing": ["factory"]}))
                mes = Mes().install()
                Clock.on()
                try:
                    r = goi_analyze(client, "/analyze", json={"input": sent, "context": {
                        "locale": "vi", "session_id": "32r-" + fac, "factoryCode": fac, "mesToken": "token-test-32r-gia"}},
                        headers={"Authorization": "Bearer " + API_KEY})
                    try:
                        body = r.json()
                    except Exception:  # noqa: BLE001
                        body = {}
                finally:
                    Clock.off()
                    mes.uninstall()
                txt = str(body.get("chat_text") or "")
                check("G8 e2e [%s] no period question / no menu" % tag,
                      r.status_code == 200 and not body.get("needs_period") and not body.get("needs_factory"), (r.status_code, txt[:120]))
                check("G8 e2e [%s] one understand_time call ran next to tool_select" % tag, len(LLM.time_calls) == 1 and len(LLM.tool_calls) == 1,
                      (len(LLM.time_calls), len(LLM.tool_calls)))
                check("G8 e2e [%s] answer says 'from shift start HH:MM to 10:30' and the number = replay sum" % tag,
                      start in txt and "10:30" in txt and want in nums(txt), txt[:200])
                sc = mes.scan_calls()
                check("G8 e2e [%s] one scan call, narrow: single day window, finalYn=Y" % tag,
                      len(sc) == 1 and sc[0][1].get("finalYn") == "Y" and sc[0][1]["to"] == D.isoformat(), sc[:1])
    finally:
        with_flags()
        groq_keys.chat_async, groq_keys.has_keys, ts.ENABLED = saved["chat_async"], saved["has_keys"], saved["ENABLED"]
        appmod.intent_parser.parse, appmod.context_manager = saved["parse"], saved["ctx"]
        history.record_exchange, llm_router.route_llm = saved["record"], saved["route"]
        synthesis.generate_analysis, mes_gateway.request = saved["analysis"], saved["request"]
        cm_mod.CONTEXT_STALE_HOURS = saved["stale"]
        rc.get, rc.set, rc.delete = rc_saved


guarded("G8", g8)
guarded("G7", g7)

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
