# -*- coding: utf-8 -*-
"""KHOAN-E681 (GS E681, GS E680(2)): a khoang whose start endpoint is a
now-word and whose end endpoint names the end of the current month.

The LLM ticket for "doi chieu nhu cau tu gio toi cuoi thang" carries
kieu khoang with tu_nguyen_van 'tu gio' and den_nguyen_van 'cuoi thang';
neither endpoint parses as a sub-frame, so doi_moc used to answer
HoiLai('khoang_la') and the user was told one end was unclear. GS E681:
the start is NOW when the ticket field matches the existing config
lists (tu_bay_gio / tu_hom_nay), the end is the last day of the current
month, and the open period follows the figure kind's axis (ontology
cat_ky_mo): plan / demand figures keep the whole period, actual figures
are cut back to today. A strange endpoint still asks back.

Expectations are hand-written from the brief and the calendar (stdlib
monthrange), never read back from the code under test.
Run: python tests/test_e681_tu_gio_cuoi_thang.py (from Backend).
Last line "DAT - 0 loi / N ca".
"""
import calendar, io, os, sys
from datetime import date, datetime, timezone, timedelta
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"BACKEND": "groq", "API_KEYS": "khoa-thu-e681", "REDIS_ENABLED": "false",
                   "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
                   "DW_READ_ENABLED": "false", "GROQ_API_KEYS": "gsk_fake_e681"})
for k in ("ONE_BRAIN", "CONTEXT_TURNS", "CONTEXT_TOKEN_CAP", "HIEU_CAU_KHUNG", "HIEU_CAU_THOI_GIAN"):
    os.environ.pop(k, None)
try:
    from app.ai import groq_keys  # noqa: E402
    _REAL_GROQ = True
except ImportError:
    # The stripped package has no app/ai/groq_keys.py (pre-existing);
    # install the same minimal stub the other select suites run with.
    import types as _types
    groq_keys = _types.ModuleType("app.ai.groq_keys")
    groq_keys.GROQ_URL = ""
    groq_keys.PROVIDER_COUNTS = {}
    groq_keys.has_keys = lambda: True
    async def _nochat(payload, timeout=None):
        return {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]}
    groq_keys.chat_async = _nochat
    groq_keys.chat_sync = lambda *a, **k: None
    groq_keys._is_claude_provider = lambda *a, **k: False
    groq_keys.soonest_wait = lambda *a, **k: 0
    groq_keys.status = lambda *a, **k: {}
    groq_keys.keys_overview = lambda *a, **k: {}
    sys.modules["app.ai.groq_keys"] = groq_keys
    _REAL_GROQ = False
from app.planner.kieu_thoi_gian import doi_moc, HoiLai  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.dw import gio_vn  # noqa: E402
ERRORS = []
COUNT = [0]
def check(name, ok, detail=""):
    COUNT[0] += 1
    if not ok:
        ERRORS.append(name)
        print("SAI %s %s" % (name, detail))
VN = timezone(timedelta(hours=7))
HN = date(2026, 10, 21)
BG = datetime(2026, 10, 21, 10, 30, tzinfo=VN)
FLAT = {"kieu": "khoang", "nguyen_van": "tu gio toi cuoi thang",
        "tu_nguyen_van": "tu gio", "den_nguyen_van": "cuoi thang"}
# (i) demand / plan figure: now (today, at the current time) .. month end
r = doi_moc(dict(FLAT), HN, BG, "ke_hoach")
check("i_plan_from_today", isinstance(r, dict) and r.get("from") == "2026-10-21", str(r))
check("i_plan_to_month_end", isinstance(r, dict) and r.get("to") == "2026-10-31", str(r))
check("i_plan_gio_tu_now", isinstance(r, dict) and r.get("gio_tu") == "10:30", str(r))
# the same endpoints carried as plain strings / as unresolvable sub-frames
r = doi_moc({"kieu": "khoang", "tu": "tu gio", "den": "cuoi thang"}, HN, BG, "ke_hoach")
check("i_str_fields", isinstance(r, dict) and r.get("from") == "2026-10-21" and r.get("to") == "2026-10-31", str(r))
r = doi_moc({"kieu": "khoang", "tu": {"kieu": "khong_ro", "nguyen_van": "tu gio"},
             "den": {"kieu": "khong_ro", "nguyen_van": "cuoi thang"}}, HN, BG, "ke_hoach")
check("i_subframe_verbatim", isinstance(r, dict) and r.get("from") == "2026-10-21" and r.get("to") == "2026-10-31", str(r))
# (ii) English endpoints; Korean endpoints (config carries both)
r = doi_moc({"kieu": "khoang", "nguyen_van": "from now to end of month",
             "tu_nguyen_van": "from now", "den_nguyen_van": "end of month"}, HN, BG, "ke_hoach")
check("ii_en", isinstance(r, dict) and r.get("from") == "2026-10-21" and r.get("to") == "2026-10-31", str(r))
r = doi_moc({"kieu": "khoang", "tu_nguyen_van": "\uc9c0\uae08\ubd80\ud130",
             "den_nguyen_van": "\uc6d4\ub9d0"}, HN, BG, "ke_hoach")
check("ii_ko", isinstance(r, dict) and r.get("from") == "2026-10-21" and r.get("to") == "2026-10-31", str(r))
# month end follows the current month itself (leap February)
r = doi_moc(dict(FLAT), date(2024, 2, 10), datetime(2024, 2, 10, 8, 0, tzinfo=VN), "ke_hoach")
check("i_leap_month_end", isinstance(r, dict) and r.get("to") == "2024-02-29", str(r))
# (iii) actual figures: the open period is cut back to today
r = doi_moc(dict(FLAT), HN, BG, "san_xuat")
check("iii_actual_cut", isinstance(r, dict) and r.get("from") == "2026-10-21" and r.get("to") == "2026-10-21", str(r))
r = doi_moc(dict(FLAT), HN, BG, "kho")
check("iii_kho_cut", isinstance(r, dict) and r.get("to") == "2026-10-21", str(r))
# (iv) a strange endpoint still asks back with khoang_la
r = doi_moc({"kieu": "khoang", "tu_nguyen_van": "moc la gi do", "den_nguyen_van": "cuoi thang"}, HN, BG, "ke_hoach")
check("iv_strange_start", isinstance(r, HoiLai) and r.ly_do == "khoang_la", str(getattr(r, "ly_do", r)))
r = doi_moc({"kieu": "khoang", "tu_nguyen_van": "tu gio", "den_nguyen_van": "giua thang"}, HN, BG, "ke_hoach")
check("iv_mid_month_end", isinstance(r, HoiLai) and r.ly_do == "khoang_la", str(getattr(r, "ly_do", r)))
r = doi_moc({"kieu": "khoang", "tu_nguyen_van": "tu gio", "den_nguyen_van": "dau thang"}, HN, BG, "ke_hoach")
check("iv_start_phrase_end", isinstance(r, HoiLai) and r.ly_do == "khoang_la", str(getattr(r, "ly_do", r)))
# ranges resolved from both sub-frames keep their existing behaviour
r = doi_moc({"kieu": "khoang", "nguyen_van": "from last week to this week",
             "tu": {"kieu": "ky_lich", "nguyen_van": "last week", "don_vi": "tuan", "vi_tri": "truoc"},
             "den": {"kieu": "ky_lich", "nguyen_van": "this week", "don_vi": "tuan", "vi_tri": "nay"}}, HN, BG, "ke_hoach")
check("guard_subframe_range", isinstance(r, dict) and r.get("from") == "2026-10-12" and r.get("to") == "2026-10-25" and "gio_tu" not in r, str(r))
r = doi_moc({"kieu": "khoang", "tu": {"kieu": "ngay_ten", "nguyen_van": "9/11", "ngay_nguyen_van": "9/11"},
             "den": {"kieu": "ngay_ten", "nguyen_van": "3/11", "ngay_nguyen_van": "3/11"}}, HN, BG, "ke_hoach")
check("guard_khung_dao", isinstance(r, HoiLai) and r.ly_do == "khung_dao", str(getattr(r, "ly_do", r)))
# select path: the turn frame reaches reconcile_with_text as the ticket
# fields (the pattern test_khoan_nhom2 uses for its turn frames); a
# material-demand plan resolves to today .. this month's last day.
_TG = {"kieu": "khoang", "nguyen_van": "tu gio toi cuoi thang", "tu_nguyen_van": "tu gio", "den_nguyen_van": "cuoi thang"}
_plan = {"kind": "data", "tool": "nhu_cau", "entity": "material_demand",
         "args": {"factory": "FAC01"},
         "khung": {"thoi_gian": _TG, "chi_so": [], "doi_tuong": [], "tham_chieu_cau_truoc": False}}
ts._thoi_gian_luot.set(_TG)
ts._khung_luot.set(_plan["khung"])
try:
    out = ts.reconcile_with_text(_plan, "doi chieu nhu cau tu gio toi cuoi thang", {"history": [], "factory_code": "FAC01"}) or {}
finally:
    ts._thoi_gian_luot.set(None)
    ts._khung_luot.set(None)
_today = gio_vn.hom_nay()
_last = date(_today.year, _today.month, calendar.monthrange(_today.year, _today.month)[1])
check("select_nhu_cau_period", (out.get("args") or {}).get("from") == _today.isoformat()
      and (out.get("args") or {}).get("to") == _last.isoformat()
      and not (out.get("time_result") or {}).get("hoi_lai"), str(out.get("args")) + " " + str(out.get("time_result")))
# real ticket path (GS E690): the whole chain in one case -- a ticket built
# by tests/_ticket.py, answered through _fake_selector, then the real
# tool_selector.select (adapter -> kiem_khung -> kieu_thoi_gian). No frame
# is placed by hand. Expected period: today .. this month's last day.
import asyncio as _asyncio  # noqa: E402
import _ticket as _tk  # noqa: E402
import _fake_selector as _fs  # noqa: E402
def _run(coro):
    return _asyncio.new_event_loop().run_until_complete(coro)
def _khoang_tf(nv, tu, den):
    return _tk.time_frame(kieu="khoang", nguyen_van=nv, tu_nguyen_van=tu, den_nguyen_van=den)
_TODAY = gio_vn.hom_nay()
_LAST = date(_TODAY.year, _TODAY.month, calendar.monthrange(_TODAY.year, _TODAY.month)[1])
_CASES = {
    "doi chieu nhu cau tu gio toi cuoi thang": _tk.ticket(
        tool="nhu_cau", tf=_khoang_tf("tu gio toi cuoi thang", "tu gio", "cuoi thang")),
    "material demand from now to the end of the month": _tk.ticket(
        tool="nhu_cau", tf=_khoang_tf("from now to the end of the month", "now", "the end of the month")),
    "doi chieu vat tu tu gio toi cuoi thang": _tk.ticket(
        tool="can_doi_vat_tu", tf=_khoang_tf("tu gio toi cuoi thang", "tu gio", "cuoi thang")),
    "doi chieu nhu cau tu XYZ toi cuoi thang": _tk.ticket(
        tool="nhu_cau", tf=_khoang_tf("tu XYZ toi cuoi thang", "XYZ", "cuoi thang")),
}
_fs.install(lambda q: _CASES.get(q))
def _sel(q, lang="vi"):
    # fresh context: the can_doi case must NOT inherit a saved period (C2)
    return _run(ts.select(q, {"history": [], "factory_code": "FAC01"}, lang)) or {}
_p = _sel("doi chieu nhu cau tu gio toi cuoi thang")
check("path_vi_nhu_cau", (_p.get("args") or {}).get("from") == _TODAY.isoformat()
      and (_p.get("args") or {}).get("to") == _LAST.isoformat()
      and not (_p.get("time_result") or {}).get("hoi_lai"), str(_p.get("args")) + " " + str(_p.get("time_result")))
_p = _sel("material demand from now to the end of the month", "en")
check("path_en_nhu_cau", (_p.get("args") or {}).get("from") == _TODAY.isoformat()
      and (_p.get("args") or {}).get("to") == _LAST.isoformat()
      and not (_p.get("time_result") or {}).get("hoi_lai"), str(_p.get("args")) + " " + str(_p.get("time_result")))
_p = _sel("doi chieu vat tu tu gio toi cuoi thang")
check("path_vi_can_doi_no_inherit", (_p.get("args") or {}).get("from") == _TODAY.isoformat()
      and (_p.get("args") or {}).get("to") == _LAST.isoformat()
      and not (_p.get("time_result") or {}).get("hoi_lai"), str(_p.get("args")) + " " + str(_p.get("time_result")))
_p = _sel("doi chieu nhu cau tu XYZ toi cuoi thang")
check("path_strange_start_khoang_la", (_p.get("time_result") or {}).get("hoi_lai") == "khoang_la"
      and not (_p.get("args") or {}).get("from"), str(_p.get("time_result")))
n, fails = COUNT[0], len(ERRORS)
print(("DAT - 0 loi / %d ca" % n) if not fails else ("HONG - %d loi / %d ca" % (fails, n)))
sys.exit(1 if fails else 0)
