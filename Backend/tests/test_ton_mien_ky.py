# -*- coding: utf-8 -*-
"""KHOAN-TON-MIEN-KY-SUA-V2: stock (ton kho) without a period needs no period
ONLY when the frame explicitly says so (thoi_gian kieu khong_co).

Law (kho-du-lieu-MES Q17/Q18, GS E439): a TON question with no period means the
CURRENT stock, never ask the period back; the answer frame stamps the server
time ("tinh den HH:MM", gio_vn.bay_gio, never the LLM). The exemption lives in
multi_metric.plan_metrics and reads ONE source: ontology.yaml entities.<name>
.period_optional (the same source app.py _PERIOD_OPTIONAL_ENTITIES reads).

SUA-V2 (S2): V1 exempted whenever the usable period was None, so a period
lost upstream (frame thoi_gian None — e.g. "cuoi thang 10" dropped by tier 1)
was silently answered as CURRENT stock. V2 exempts only a frame that
EXPLICITLY says khong_co; thoi_gian None / missing key / non-dict / khong_ro
still asks (no_period, or mixed_periods when a chua_hieu ky is present).
Follow-up: this turn khong_co + prior frame with no period -> exempt;
this turn None / missing key -> asks, even when the prior frame was khong_co.

Cases are hand-written from the brief (vi/en/ko x warehouse/line/supplier/code/
follow-up) plus controls (stock WITH a period, output without a period, mixed
stock+output without a period -> still asks, because output needs a period).
Frames use the shape tier 1 really produces: chi_so=[] for ton_kho (ton_kho is
not an ontology metric, so tier 1 drops it) with chosen_tool='ton_kho', whose
entity is inventory. No Groq / MES / DB. Hangul is written as \\u escapes (BAI 59).

Mutations (each must turn at least one case red):
  (a) remove inventory from the ontology source -> stock without a period asks again;
  (b) exempt EVERY entity in plan_metrics -> output without a period stops asking;
  (c) drop the dong_khung as-of branch -> the frame cases go red;
  (d) take the time from a fixed string instead of gio_vn -> the fixed-now cases go red;
  (f) exemption condition back to V1 ("period is None") -> the (a)/(b) cases
      below go red, and the 3 probe Oct-end cases stop asking (see XONG.txt).

Run (from Backend): python3 tests/test_ton_mien_ky.py
"""
import copy
import io
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu-ton-mien-ky", "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
    "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false", "DATABASE_ENABLED": "false",
})

# groq_keys.py is absent from this cut package (pre-existing; test_410a_knowledge_gap.py
# stubs it the same way). The stub only supplies import-time names; this suite makes
# no LLM call at all.
import types as _types


async def _stub_async(*a, **k):
    raise RuntimeError("ton_mien_ky: no LLM call expected")


_stub = _types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: True
_stub.chat_async = _stub_async
_stub.chat_sync = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("ton_mien_ky: no LLM call expected"))
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub
import app.ai as _ai_pkg  # noqa: E402

_ai_pkg.groq_keys = _stub

from app import app as appmod  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.planner import tool_selector as _ts  # noqa: E402
from app.planner.domain_registry import get_registry  # noqa: E402
from app.planner.multi_metric import plan_metrics  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:400],))


try:
    ONTOLOGY = copy.deepcopy(get_registry()._doc)
    TOOLS = [dict(t) for t in _ts.tools()]
    _SETUP_ERR = None
except Exception as e:  # noqa: BLE001 - a broken environment must show up as SAI lines, not a crash
    ONTOLOGY, TOOLS, _SETUP_ERR = {}, [], repr(e)

check("setup: ontology + tools load", _SETUP_ERR is None, _SETUP_ERR)

NO_PER = {"kieu": "khong_co"}
OCT_NAMED = {"kieu": "ngay_ten", "nguyen_van": "th\u00e1ng 10", "thang_nguyen_van": "th\u00e1ng 10"}
OCT_RANGE = {"kieu": "ky_lich", "from": "2026-10-01", "to": "2026-10-31"}


def frame(chi_so, per=None, chua=None):
    f = {"chi_so": list(chi_so)}
    if per is not None:
        f["thoi_gian"] = per
    if chua is not None:
        f["chua_hieu"] = chua
    return f


def pm(fr, chosen=None, prior=None, ontology=None, tools=None):
    return plan_metrics(fr, ONTOLOGY if ontology is None else ontology,
                        TOOLS if tools is None else tools,
                        prior_frame=prior, chosen_tool=chosen)


# --- plan_metrics: stock without a period is exempt (tier-1 frame shape) ---
for _ten, _fr, _chosen in [
    ("ton chung", frame([], NO_PER), "ton_kho"),
    ("ton chi_so ton_kho", frame(["ton_kho"], NO_PER), "ton_kho"),
    ("hang dang ve", frame([], NO_PER), "hang_dang_ve"),
    ("lich bao tri", frame([], NO_PER), "lich_bao_tri"),
    ("bien ban kiem tra", frame([], NO_PER), "bien_ban_kiem_tra"),
]:
    _r = pm(_fr, _chosen)
    check("plan %s khong ky -> khong clarify" % _ten, _r.get("clarify") is None, _r)

# --- plan_metrics: controls that must still ask ---
_r = pm(frame(["actual_production_qty"], NO_PER), "san_luong")
check("san luong khong ky -> van hoi no_period", _r.get("clarify") == "no_period", _r)
_r = pm(frame(["ton_kho", "actual_production_qty"], NO_PER), "ton_kho")
check("ton + san luong khong ky -> van hoi (co entity can ky)", _r.get("clarify") == "no_period", _r)
_r = pm(frame(["actual_production_qty"], NO_PER), "san_luong")
check("san luong (dang tier-1, ton bi luoc) khong ky -> van hoi", _r.get("clarify") == "no_period", _r)
_r = pm(frame([], NO_PER), "san_luong")
check("khong tin hieu entity -> van hoi (khong mien rong)", _r.get("clarify") == "no_period", _r)

# --- plan_metrics: stock WITH a readable period is unchanged ---
_r = pm(frame([], OCT_NAMED), "ton_kho")
check("ton thang 10 (ngay_ten) -> khong clarify", _r.get("clarify") is None, _r)
_r = pm(frame([], OCT_RANGE), "ton_kho")
check("ton thang 10 (ky_lich) -> khong clarify", _r.get("clarify") is None, _r)
_r = pm(frame([], NO_PER, chua=[{"nguyen_van": "thang 10", "loai": "ky"}]), "ton_kho")
check("ton khong ky nhung chua_hieu ky -> van mixed_periods", _r.get("clarify") == "mixed_periods", _r)
_r = pm(frame([], NO_PER), "ton_kho", prior=frame([], OCT_RANGE))
check("ton khong ky + khung truoc co ky -> ke thua, khong clarify", _r.get("clarify") is None, _r)

# --- SUA-V2: only an explicit khong_co exempts; a lost period still asks ---
KHONG_RO = {"kieu": "khong_ro", "nguyen_van": "cuoi thang 10"}
_r = pm({"chi_so": [], "thoi_gian": None}, "ton_kho")
check("(a) ton thoi_gian None + inventory -> hoi no_period", _r.get("clarify") == "no_period", _r)
_r = pm(frame([]), "ton_kho")
check("(b) ton khong co khoa thoi_gian -> hoi no_period", _r.get("clarify") == "no_period", _r)
_r = pm(frame([], "thang 10"), "ton_kho")
check("ton thoi_gian khong phai dict -> hoi no_period", _r.get("clarify") == "no_period", _r)
_r = pm(frame([], NO_PER), "ton_kho", prior=frame([], NO_PER))
check("follow-up khong_co + khung truoc khong_co -> mien", _r.get("clarify") is None, _r)
_r = pm(frame([], NO_PER), "ton_kho", prior=frame([]))
check("follow-up khong_co + khung truoc khong co khoa -> mien", _r.get("clarify") is None, _r)
_r = pm({"chi_so": [], "thoi_gian": None}, "ton_kho", prior=frame([], NO_PER))
check("follow-up thoi_gian None + khung truoc khong_co -> hoi", _r.get("clarify") == "no_period", _r)
_r = pm(frame([]), "ton_kho", prior=frame([], NO_PER))
check("follow-up khong co khoa + khung truoc khong_co -> hoi", _r.get("clarify") == "no_period", _r)
_r = pm(frame([]), "ton_kho", prior=frame([], OCT_RANGE))
check("follow-up khong co khoa + khung truoc co ky -> ke thua, khong clarify", _r.get("clarify") is None, _r)
_r = pm(frame([], None, chua=[{"nguyen_van": "thang 10", "loai": "ky"}]), "ton_kho")
check("ton thoi_gian None nhung chua_hieu ky -> van mixed_periods", _r.get("clarify") == "mixed_periods", _r)
_r = pm(frame([], KHONG_RO), "ton_kho")
check("(c) ton khong_ro (dang tier-1) -> giu hanh vi goc, khong clarify", _r.get("clarify") is None, _r)

# --- plan_metrics: a real run on a period-optional entity proceeds without a period ---
_ont2 = copy.deepcopy(ONTOLOGY)
_ont2.setdefault("metrics", {})["ton_qty_test"] = {"canonical": "ton_qty_test", "entity": "inventory"}
_tools2 = [dict(t) for t in TOOLS] + [{"name": "ton_kho", "entity": "inventory", "metrics": ["ton_qty_test"]}]
_r = pm(frame(["ton_qty_test"], NO_PER), None, ontology=_ont2, tools=_tools2)
check("run ton (entity inventory) khong ky -> chay, args rong", _r.get("clarify") is None and _r.get("runs") == [{"metric": "ton_qty_test", "tool": "ton_kho", "args": {}}], _r)
_ont3 = copy.deepcopy(ONTOLOGY)
_ont3.setdefault("metrics", {})["ton_qty_test"] = {"canonical": "ton_qty_test", "entity": "production"}
_r = pm(frame(["ton_qty_test"], NO_PER), None, ontology=_ont3, tools=_tools2)
check("run san luong (entity production) khong ky -> van hoi", _r.get("clarify") == "no_period", _r)
_r = pm({"chi_so": ["ton_qty_test"], "thoi_gian": None}, None, ontology=_ont2, tools=_tools2)
check("(a) run ton thoi_gian None -> hoi no_period", _r.get("clarify") == "no_period", _r)
_r = pm({"chi_so": ["ton_qty_test"]}, None, ontology=_ont2, tools=_tools2)
check("(b) run ton khong co khoa thoi_gian -> hoi no_period", _r.get("clarify") == "no_period", _r)
_r = pm(frame(["ton_qty_test"], KHONG_RO), None, ontology=_ont2, tools=_tools2)
check("(c) run ton khong_ro -> khong mien: ky theo args", _r.get("clarify") is None and _r.get("runs") == [{"metric": "ton_qty_test", "tool": "ton_kho", "args": {"thoi_gian": KHONG_RO}}], _r)

# --- one source: ontology.yaml entities.<name>.period_optional ---
_ents = ONTOLOGY.get("entities") or {}
for _name in ("inventory", "inbound_delivery", "maintenance_schedule", "inspection_report"):
    check("ontology entities.%s.period_optional is True" % _name, isinstance(_ents.get(_name), dict) and _ents[_name].get("period_optional") is True, (_ents.get(_name) or {}).get("period_optional"))
check("ontology entities.production khong period_optional", (_ents.get("production") or {}).get("period_optional") is not True)
check("app _PERIOD_OPTIONAL_ENTITIES doc tu ontology", set(getattr(appmod, "_PERIOD_OPTIONAL_ENTITIES", set())) == {"inventory", "inbound_delivery", "maintenance_schedule", "inspection_report"}, getattr(appmod, "_PERIOD_OPTIONAL_ENTITIES", None))

# --- app gate: _needs_period_question ---
for _ent, _want in [("inventory", False), ("inbound_delivery", False), ("maintenance_schedule", False), ("inspection_report", False), ("production", True), ("defect", True)]:
    _got = appmod._needs_period_question({"kind": "data", "entity": _ent}, {})
    check("_needs_period_question %s khong ky -> %s" % (_ent, _want), _got is _want, _got)

# --- dong_khung: no from/to = current stock, stamped with the server time ---
_now = datetime(2026, 11, 17, 12, 45)
check("dong_khung vi khong ky", ktl.dong_khung("t\u1ed3n kho", "TMS", None, None, "vi", now=_now) == "**T\u1ed3n kho** \u00b7 TMS \u00b7 hi\u1ec7n t\u1ea1i l\u00fac 12:45 ng\u00e0y 17/11", ktl.dong_khung("t\u1ed3n kho", "TMS", None, None, "vi", now=_now))
check("dong_khung en khong ky", ktl.dong_khung("inventory", "TMS", None, None, "en", now=_now) == "**Inventory** \u00b7 TMS \u00b7 current, as of 12:45 on 17/11", ktl.dong_khung("inventory", "TMS", None, None, "en", now=_now))
_ko = ktl.dong_khung("inventory", "TMS", None, None, "ko", now=_now)
check("dong_khung ko khong ky", _ko == "**Inventory** \u00b7 TMS \u00b7 \ud604\uc7ac, 17/11 12:45 \uae30\uc900", _ko)
check("dong_khung lay gio tu now (khong phai chuoi co dinh)", "08:05" in ktl.dong_khung("t\u1ed3n kho", "TMS", None, None, "vi", now=datetime(2026, 11, 17, 8, 5)) and "12:45" not in ktl.dong_khung("t\u1ed3n kho", "TMS", None, None, "vi", now=datetime(2026, 11, 17, 8, 5)))
_khung_t10 = ktl.dong_khung("t\u1ed3n kho", "TMS", "2026-10-01", "2026-10-31", "vi", now=_now)
check("dong_khung ton thang 10 giu khung cu", "hi\u1ec7n t\u1ea1i l\u00fac" not in _khung_t10 and "01/10/2026 \u2013 31/10/2026" in _khung_t10, _khung_t10)

print("DAT %d / %d, SAI %d" % (total - fails, total, fails))
print("%d/%d ca dung" % (total - fails, total))
raise SystemExit(1 if fails else 0)
