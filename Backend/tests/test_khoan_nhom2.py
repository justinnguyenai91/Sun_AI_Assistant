# -*- coding: utf-8 -*-
"""KHOAN-NHOM-0811 group 2: ask back when a required piece is missing.
Decision places: _validate decides the factory piece,
reconcile_with_text decides period inheritance, and the ONE period
ask-back gate is app._needs_period_question (B69). Since V7, select()
never turns a plan into a period clarify itself: an unresolvable frame
period with no resolved dates only sets time_result.hoi_lai on the
data plan, which is exactly what the app gate reads.
Class cases (hand-written fixtures, fake LLM):
  A factory: none anywhere -> missing; from args / session -> data;
    two factories named in the question -> multi-factory, never asked.
  B inheritance: stated-but-unresolvable frame period (khong_ro) never
    inherits the saved period; no period stated (khong_co) still does.
  C select(): khong_ro / stated-unresolved frame + saved period in ctx
    -> data plan carrying time_result.hoi_lai (the app gate's signal).
  D present tense: on the ticket path (GS E680(5)) the ticket carries a
    trong_ngay frame at vi_tri nay whose verbatim is the real LLM field
    ('currently' / jigeum): a status question (no chi_so) keeps it as
    today, and a figure question with the user's own period phrase is
    kept too (basis B); a bare status verb with no "now" marker stays
    period-less.
Run: python tests/test_khoan_nhom2.py (from Backend).
Last line "DAT — 0 loi / N ca".
"""
import asyncio, calendar, io, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"BACKEND": "groq", "API_KEYS": "khoa-thu-nhom2", "REDIS_ENABLED": "false",
                   "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
                   "DW_READ_ENABLED": "false", "GROQ_API_KEYS": "gsk_fake_nhom2"})
for k in ("ONE_BRAIN", "CONTEXT_TURNS", "CONTEXT_TOKEN_CAP", "HIEU_CAU_KHUNG", "HIEU_CAU_THOI_GIAN"):
    os.environ.pop(k, None)
from app.planner import tool_selector as ts  # noqa: E402
from app.planner import hieu_cau  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.ai import groq_keys  # noqa: E402
from app.cache import redis_cache as rcm  # noqa: E402
from app.dw import gio_vn  # noqa: E402
ERRORS = []
COUNT = [0]
def check(name, ok, detail=""):
    COUNT[0] += 1
    if not ok:
        ERRORS.append(name)
        print("SAI %s %s" % (name, detail))
def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)
class FakeCache:
    def __init__(self): self.store = {}
    async def get(self, key): return self.store.get(key)
    async def set(self, key, value, ttl=None): self.store[key] = value
rcm.cache = FakeCache()
QUEUE = []
async def fake_chat(payload, timeout=None):
    reply = QUEUE.pop(0) if QUEUE else {"kind": "chat"}
    return {"choices": [{"message": {"content": json.dumps(reply)}, "finish_reason": "stop"}]}
groq_keys.chat_async = fake_chat
groq_keys.has_keys = lambda: True
TODAY = gio_vn.hom_nay().isoformat()
SAVED = {"last_time_from": "2026-10-05", "last_time_to": "2026-10-07"}
# A: factory
p = ts._validate({"kind": "data", "tool": "san_luong", "args": {}}, {"history": []}, None, "san luong hom nay") or {}
check("A_no_factory_anywhere_asks", p.get("missing") == ["factory"], str(p))
p = ts._validate({"kind": "data", "tool": "loi", "args": {}}, {"history": []}, None, "loi va dung may tu sang toi gio") or {}
check("A_defect_no_factory_asks", p.get("missing") == ["factory"], str(p))
p = ts._validate({"kind": "data", "tool": "san_luong", "args": {"factory": "FAC01"}}, {"history": []}, None, "san luong hom nay") or {}
check("A_factory_from_args_data", p.get("kind") == "data" and not p.get("missing"), str(p))
p = ts._validate({"kind": "data", "tool": "san_luong", "args": {}}, {"history": [], "factory_code": "TMS"}, None, "nha may chay may line") or {}
check("A_factory_from_session_data", p.get("kind") == "data" and p["args"].get("factory") == "TMS" and not p.get("missing"), str(p))
p = ts._validate({"kind": "data", "tool": "san_luong", "args": {}}, {"history": []}, None, "hom nay TMS va DJVN co san xuat khong") or {}
check("A_two_factories_named_not_asked", not p.get("missing"), str(p))
p = ts._validate({"kind": "data", "tool": "san_luong", "args": {"factory": "XXX"}}, {"history": []}, None, "san luong hom nay") or {}
check("A_unknown_factory_still_asks", p.get("missing") == ["factory"], str(p))
# B: inheritance
def _plan(tg):
    return {"kind": "data", "tool": "san_luong", "entity": "production", "args": {"factory": "TMS"},
            "khung": {"thoi_gian": tg, "chi_so": ["actual_production_qty"], "doi_tuong": [], "tham_chieu_cau_truoc": False}}
def _rec(tg, text, ctx):
    # reconcile reads the frame time from the turn ContextVars, as select() sets them
    ts._thoi_gian_luot.set(tg)
    ts._khung_luot.set({"thoi_gian": tg, "chi_so": ["actual_production_qty"], "doi_tuong": [], "tham_chieu_cau_truoc": False})
    try:
        return ts.reconcile_with_text(_plan(tg), text, ctx)
    finally:
        ts._thoi_gian_luot.set(None)
        ts._khung_luot.set(None)
_ctx = dict(SAVED, history=[], factory_code="TMS")
out = _rec({"kieu": "khong_ro", "nguyen_van": "tu gio toi cuoi thang"}, "doi chieu nhu cau tu gio toi cuoi thang", dict(_ctx))
check("B_khong_ro_no_inherit", not (out.get("args") or {}).get("from"), str(out.get("args")))
out = _rec({"kieu": "khong_co"}, "thong ke theo model di", dict(_ctx))
check("B_khong_co_inherits", (out.get("args") or {}).get("from") == "2026-10-05" and (out.get("args") or {}).get("to") == "2026-10-07", str(out.get("args")))
out = _rec({"kieu": "khong_ro", "nguyen_van": "sang gio"}, "loi sang gio the nao", dict(_ctx))
check("B_khong_ro_time_result_hoi_lai", (out.get("time_result") or {}).get("hoi_lai") == "khong_ro", str(out.get("time_result")))
# C: select marks the unresolved period (V7: the app gate asks)
_TG = {"kieu": "khong_ro", "nguyen_van": "tu gio toi cuoi thang", "don_vi": "", "vi_tri": "", "so_nguyen_van": "", "ngay_nguyen_van": "", "thang_nguyen_van": "", "nam_nguyen_van": "", "bat_dau": "", "ket_thuc": "", "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "", "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""}
_FRAME = {"loai_cau": "du_lieu", "cong_cu": "nhu_cau", "chi_so": [], "y_dinh": "kiem_tra_ke_hoach", "nha_may": "", "nha_may_nguyen_van": "", "thoi_gian": _TG, "doi_tuong": [], "pham_vi": [], "chia_theo": [], "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""}, "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""}, "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []}, "tham_chieu": "khong", "thieu": [], "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}
QUEUE.append(_FRAME)
plan = run(ts.select("doi chieu nhu cau voi ke hoach tu gio toi cuoi thang", dict(SAVED, history=[], factory_code="FAC01"), "vi")) or {}
check("C_khong_ro_select_marks_hoi_lai", plan.get("kind") == "data" and (plan.get("time_result") or {}).get("hoi_lai") == "khong_ro", str(plan)[:300])
# C2: a stated period that never resolves (khoang with unusable bounds).
# GS E808: both endpoints stay outside the GS E681 fallback -- the start
# is no now/today word and the end does not name this month's end -- so a
# stated khoang with these bounds still asks back instead of resolving.
_TG2 = dict(_TG, kieu="khoang", nguyen_van="tu moc la toi giua thang", tu_nguyen_van="moc la", den_nguyen_van="giua thang")
QUEUE.append(dict(_FRAME, thoi_gian=_TG2, cong_cu="can_doi_vat_tu"))
plan = run(ts.select("doi chieu vat tu tu moc la toi giua thang", dict(SAVED, history=[], factory_code="FAC01"), "vi")) or {}
check("C2_stated_unresolved_marks_hoi_lai", plan.get("kind") == "data" and (plan.get("time_result") or {}).get("hoi_lai") in ("khong_ro", "khoang_la"), str(plan)[:300])
# C2b (GS E681, pinned by GS E808): the now-to-month-end khoang DOES
# resolve -- from today (read from this test's own today helper, never a
# pinned date) to the last day of the current month (stdlib monthrange),
# with no ask-back and no inheritance of the saved period.
_TG2B = dict(_TG, kieu="khoang", nguyen_van="tu gio toi cuoi thang", tu_nguyen_van="tu gio", den_nguyen_van="cuoi thang")
QUEUE.append(dict(_FRAME, thoi_gian=_TG2B, cong_cu="can_doi_vat_tu"))
plan = run(ts.select("doi chieu vat tu tu gio toi cuoi thang", dict(SAVED, history=[], factory_code="FAC01"), "vi")) or {}
_TD = gio_vn.hom_nay()
_LAST = _TD.replace(day=calendar.monthrange(_TD.year, _TD.month)[1]).isoformat()
check("C2b_now_to_month_end_resolves_e681", plan.get("kind") == "data" and (plan.get("args") or {}).get("from") == TODAY and (plan.get("args") or {}).get("to") == _LAST and not (plan.get("time_result") or {}).get("hoi_lai"), str(plan)[:300])
# C3: a stated period that resolves stays data
_TG3 = dict(_TG, kieu="ngay_ten", nguyen_van="hom nay", vi_tri="nay")
QUEUE.append(dict(_FRAME, thoi_gian=_TG3, cong_cu="san_luong", chi_so=["actual_production_qty"]))
plan = run(ts.select("san luong hom nay", dict(history=[], factory_code="TMS"), "vi")) or {}
check("C3_stated_resolved_data", plan.get("kind") == "data" and (plan.get("args") or {}).get("from") == TODAY and (plan.get("args") or {}).get("to") == TODAY, str(plan)[:300])
# C3 control (GS E679): another bare named-day frame keeps the old behaviour
_TG3B = dict(_TG, kieu="ngay_ten", nguyen_van="thu hai", vi_tri="nay")
QUEUE.append(dict(_FRAME, thoi_gian=_TG3B, cong_cu="san_luong", chi_so=["actual_production_qty"]))
plan = run(ts.select("san luong thu hai", dict(history=[], factory_code="TMS"), "vi")) or {}
check("C3_other_named_day_keeps_old_behaviour", plan.get("kind") == "data" and not (plan.get("args") or {}).get("from") and not (plan.get("args") or {}).get("to"), str(plan)[:300])
# C3 shared-table (GS E679/E675): a bare named-day frame (no vi_tri) whose
# verbatim is a shared-table today word in another language normalizes to
# the calendar-day frame, so select() resolves it to today in that language.
_TG3C = dict(_TG, kieu="ngay_ten", nguyen_van="today")
QUEUE.append(dict(_FRAME, thoi_gian=_TG3C, cong_cu="san_luong", chi_so=["actual_production_qty"]))
plan = run(ts.select("production output today", dict(history=[], factory_code="TMS"), "en")) or {}
check("C3_bare_named_day_today_en_resolves", plan.get("kind") == "data" and (plan.get("args") or {}).get("from") == TODAY and (plan.get("args") or {}).get("to") == TODAY, str(plan)[:300])
_TG3D = dict(_TG, kieu="ngay_ten", nguyen_van="\uc624\ub298")
QUEUE.append(dict(_FRAME, thoi_gian=_TG3D, cong_cu="san_luong", chi_so=["actual_production_qty"]))
plan = run(ts.select("\uc624\ub298 \uc0dd\uc0b0\ub7c9", dict(history=[], factory_code="TMS"), "ko")) or {}
check("C3_bare_named_day_today_ko_resolves", plan.get("kind") == "data" and (plan.get("args") or {}).get("from") == TODAY and (plan.get("args") or {}).get("to") == TODAY, str(plan)[:300])
# C3 negatives (GS E679/E675): 'this' / 'the' sit in tu_hom_nay but NOT in
# ngay_tuong_doi.nay, so a bare frame carrying them must NOT normalize.
_TG3E = dict(_TG, kieu="ngay_ten", nguyen_van="this")
QUEUE.append(dict(_FRAME, thoi_gian=_TG3E, cong_cu="san_luong", chi_so=["actual_production_qty"]))
plan = run(ts.select("production output this", dict(history=[], factory_code="TMS"), "en")) or {}
check("C3_bare_named_day_this_not_normalized", plan.get("kind") == "data" and not (plan.get("args") or {}).get("from") and not (plan.get("args") or {}).get("to"), str(plan)[:300])
_TG3F = dict(_TG, kieu="ngay_ten", nguyen_van="the")
QUEUE.append(dict(_FRAME, thoi_gian=_TG3F, cong_cu="san_luong", chi_so=["actual_production_qty"]))
plan = run(ts.select("production output the", dict(history=[], factory_code="TMS"), "en")) or {}
check("C3_bare_named_day_the_not_normalized", plan.get("kind") == "data" and not (plan.get("args") or {}).get("from") and not (plan.get("args") or {}).get("to"), str(plan)[:300])

# D: present tense, on the ticket path (GS E680(5)): the ticket carries
# a trong_ngay frame at vi_tri nay whose verbatim is the real LLM field
# ('currently' / jigeum); a status question (no chi_so) keeps it as
# today, and a figure question whose ticket carries the user's own
# period phrase is kept too (basis B). reconcile_with_text never reads
# the raw text for a period (E312-TS-S2).
def _ticket(**over):
    base = {"loai_cau": "du_lieu", "cong_cu": "", "chi_so": [], "y_dinh": "",
            "nha_may": "", "nha_may_nguyen_van": "",
            "thoi_gian": {"kieu": "khong_co", "nguyen_van": "", "don_vi": "", "vi_tri": "", "so_nguyen_van": "", "ngay_nguyen_van": "", "thang_nguyen_van": "", "nam_nguyen_van": "", "bat_dau": "", "ket_thuc": "", "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "", "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""},
            "doi_tuong": [], "pham_vi": [], "chia_theo": [], "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""}, "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""}, "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []}, "tham_chieu": "khong", "thieu": [], "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}
    base.update(over)
    return base
_tk = _ticket(cong_cu="san_luong", chi_so=[], doi_tuong=[{"loai": "line", "nguyen_van": "CA01"}])
_tk["thoi_gian"].update(kieu="trong_ngay", vi_tri="nay", nguyen_van="currently")
_kh = hieu_cau.kiem_khung(ta.to_legacy_obj(_tk), "which lines are currently running", {})
check("D_currently_is_today", isinstance(_kh, dict) and (_kh.get("thoi_gian") or {}).get("kieu") == "trong_ngay" and (_kh.get("thoi_gian") or {}).get("bat_dau") == "dau_ngay_lam_viec" and (_kh.get("thoi_gian") or {}).get("ket_thuc") == "bay_gio", _kh)
_tk = _ticket(cong_cu="san_luong", chi_so=[], doi_tuong=[{"loai": "line", "nguyen_van": "CA01"}])
_tk["thoi_gian"].update(kieu="trong_ngay", vi_tri="nay", nguyen_van="\uc9c0\uae08")
_kh = hieu_cau.kiem_khung(ta.to_legacy_obj(_tk), "\uc9c0\uae08 \uba87 \uac1c \ub77c\uc778\uc774 \uac00\ub3d9 \uc911\uc778\uac00\uc694", {})
check("D_jigeum_is_today", isinstance(_kh, dict) and (_kh.get("thoi_gian") or {}).get("kieu") == "trong_ngay" and (_kh.get("thoi_gian") or {}).get("bat_dau") == "dau_ngay_lam_viec" and (_kh.get("thoi_gian") or {}).get("ket_thuc") == "bay_gio", _kh)
_tk = _ticket(cong_cu="san_luong", chi_so=["actual_production_qty"], doi_tuong=[{"loai": "line", "nguyen_van": "CA01"}])
_tk["thoi_gian"].update(kieu="trong_ngay", vi_tri="nay", nguyen_van="currently")
_kh = hieu_cau.kiem_khung(ta.to_legacy_obj(_tk), "what is the production output currently", {})
check("D_figure_with_user_phrase_kept", isinstance(_kh, dict) and (_kh.get("thoi_gian") or {}).get("kieu") == "trong_ngay", _kh)
out = _rec({"kieu": "khong_co"}, "nha may chay may line", dict(history=[]))
check("D_bare_status_verb_no_period", not (out.get("args") or {}).get("from"), str(out.get("args")))
out = _rec({"kieu": "khong_co"}, "running total this month", dict(history=[]))
check("D_running_total_not_now", (out.get("time_result") or {}).get("nguon") != "hieu_la_hom_nay", str(out.get("time_result")))
n, fails = COUNT[0], len(ERRORS)
print(("DAT — 0 loi / %d ca" % n) if not fails else ("HONG — %d loi / %d ca" % (fails, n)))
sys.exit(1 if fails else 0)
