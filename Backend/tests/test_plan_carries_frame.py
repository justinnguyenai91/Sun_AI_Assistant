# -*- coding: utf-8 -*-
"""M3G-VONG-6: a data plan carries its own validated frame.

Rule under test (stated in words, fixtures hand-written): the name/code
display mode a user sets for the result on screen is a conversation
setting. A later data turn that continues the same scope inherits it
into its validated frame, and the executed (semantic) plan must show
it as _display — even when the planner runs where the turn ContextVar
(khung_luot) no longer holds that frame, which is how the setting was
lost before: select() kept the frame only in the ContextVar and the
plan itself carried none, so to_semantic_plan found no display block.

Zero Groq / MES / DB / Redis: fake cache, plans fed via select(luot=).
Run: python tests/test_plan_carries_frame.py (from Backend).
Last line "DAT - 0 loi / N ca"."""
import asyncio
import io
import json
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu-v6", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false", "GROQ_API_KEYS": "gsk_fake_v6",
})
for k in ("ONE_BRAIN", "CONTEXT_TURNS", "CONTEXT_TOKEN_CAP", "HIEU_CAU_KHUNG", "HIEU_CAU_THOI_GIAN"):
    os.environ.pop(k, None)
try:
    from app.ai import groq_keys  # noqa: F401

except Exception:  # the module is not part of every tree; select(luot=) never calls it
    _g = types.ModuleType("app.ai.groq_keys")
    _g.has_keys = lambda: True
    _g.soonest_wait = lambda: 999.0
    async def _chat(payload, timeout=None):
        return {"choices": [{"message": {"content": json.dumps({"kind": "chat"})}, "finish_reason": "stop"}]}
    _g.chat_async = _chat
    sys.modules["app.ai.groq_keys"] = _g
    import app.ai as _ai_pkg
    _ai_pkg.groq_keys = _g
from app.planner import tool_selector as ts  # noqa: E402
from app.planner import turn_record as tr  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402
from app.planner.ticket_adapter import to_legacy_obj  # noqa: E402
from app.cache import redis_cache as rcm  # noqa: E402

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


class FakeCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl=None):
        self.store[key] = value


FAKE_CACHE = FakeCache()
rcm.cache = FAKE_CACHE


def select_with_luot(text, ctx, obj, khung):
    FAKE_CACHE.store.clear()
    return run(ts.select(text, dict(ctx), "vi", luot={"obj": obj, "khung": khung}))


def turn(question, qtype, rows=None, dm=None):
    rec = {"question_type": qtype}
    if rows is not None:
        rec["rows"] = rows
    if dm is not None:
        rec["display_mode"] = dm
    return {"question": question, "answer": {"turn_record": rec}}


# --- the display turn: user switches the table on screen to names -----
HIST = [turn("phieu nhap thang 9", "data", rows=4)]
KH_DISP = {"loai_cau": "ve_ket_qua", "hien_thi": {"ten_ma": "ten"}, "tham_chieu_cau_truoc": True,
           "doi_tuong": [], "chi_so": [], "pham_vi": {}}
tr.begin(); tr.note_session("sv6", "u")
_p = select_with_luot("doi sang xem ten nha cung cap di", {"factory_code": "FAC01", "history": HIST},
                      {"kind": "about_result", "khung": dict(KH_DISP)}, dict(KH_DISP)) or {}
check("A_display_turn_about_result", _p.get("kind") == "about_result", str(_p))
check("A_selector_notes_mode", (tr._holder() or {}).get("display_mode") == "ten", str(tr._holder()))
check("A2_about_plan_carries_frame", (_p.get("khung") or {}).get("hien_thi", {}).get("ten_ma") == "ten", str(_p.get("khung")))

# --- the follow-up data turn inherits the mode into its frame ---------
CTX2 = {"factory_code": "FAC01", "last_entity": "goods_receipt",
        "last_scope_frame": {"pham_vi": {"loai_nhap": {"gia_tri": "mua"}}, "hien_thi": {"ten_ma": "ten"}},
        "history": HIST + [turn("doi sang xem ten nha cung cap di", "about_result", dm="ten")]}
PHIEU2 = {"loai_cau": "du_lieu", "cong_cu": "nhap_kho", "chi_so": [], "doi_tuong": [],
          "tham_chieu": "cau_truoc", "thieu": [], "nha_may": "TMS",
          "thoi_gian": {"kieu": "khong_co"}, "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []}}
_kh2 = kiem_khung(to_legacy_obj(dict(PHIEU2)), "xem lai nhap kho di", dict(CTX2),
                  khung_truoc=ts._scope_frame_with_history_display(CTX2))
check("B_frame_inherits_mode", isinstance(_kh2, dict) and (_kh2.get("hien_thi") or {}).get("ten_ma") == "ten", str(_kh2))
_plan2 = select_with_luot("xem lai nhap kho di", CTX2,
                          {"kind": "data", "tool": "nhap_kho", "entity": "goods_receipt",
                           "args": {"factory": "TMS", "from": "2026-09-01", "to": "2026-09-30"}}, _kh2) or {}
check("B_plan_is_data", _plan2.get("kind") == "data", str(_plan2))
check("B_plan_carries_frame", (_plan2.get("khung") or {}).get("hien_thi", {}).get("ten_ma") == "ten", str(_plan2.get("khung")))

# --- the planner may run where khung_luot no longer holds the frame ---
ts._khung_luot.set(None)
_sp = ts.to_semantic_plan(_plan2, "nhap kho thang 9 thi sao")
check("C_semantic_display_without_turn_frame",
      ((_sp.get("params") or {}).get("_display") or {}).get("name_code") == "ten", str(_sp.get("params")))

# --- controls: no mode set anywhere -> no display is invented ----------
PHIEU3 = dict(PHIEU2, tham_chieu="khong")
_kh3 = kiem_khung(to_legacy_obj(PHIEU3), "xem lai nhap kho di", {"last_entity": "goods_receipt"}, khung_truoc={})
_plan3 = select_with_luot("xem lai nhap kho di", {"factory_code": "FAC01", "last_entity": "goods_receipt", "history": HIST},
                          {"kind": "data", "tool": "nhap_kho", "entity": "goods_receipt",
                           "args": {"factory": "TMS", "from": "2026-09-01", "to": "2026-09-30"}}, _kh3) or {}
ts._khung_luot.set(None)
_sp3 = ts.to_semantic_plan(_plan3, "nhap kho thang 9 thi sao")
check("D_no_mode_no_display", "_display" not in (_sp3.get("params") or {}), str(_sp3.get("params")))

# --- controls on the helper itself --------------------------------------
_pwf = getattr(ts, "_plan_with_frame", None)
check("E_helper_exists", _pwf is not None)
if _pwf is not None:
    _own = {"kind": "data", "khung": {"hien_thi": {"ten_ma": "ma"}}}
    check("E_own_frame_kept", _pwf(_own, {"hien_thi": {"ten_ma": "ten"}}) is _own)
    check("E_non_data_untouched", _pwf({"kind": "chat"}, {"hien_thi": {"ten_ma": "ten"}}) == {"kind": "chat"})
    check("E_about_result_gets_frame", ((_pwf({"kind": "about_result"}, {"hien_thi": {"ten_ma": "ten"}}).get("khung") or {}).get("hien_thi") or {}).get("ten_ma") == "ten")
    check("E_no_frame_untouched", _pwf({"kind": "data"}, None) == {"kind": "data"})


# --- F: the executed plan of the display turn also carries the mode ----
def turn_exec(question, qtype, rows=None, disp=None):
    rec = {"question_type": qtype}
    if rows is not None:
        rec["rows"] = rows
    ans = {"turn_record": rec}
    if disp is not None:
        ans["execution_plan"] = {"entity": "goods_receipt", "filters": {"_display": {"name_code": disp}}}
    return {"question": question, "answer": ans}

CTX_F = {"factory_code": "FAC01", "last_entity": "goods_receipt",
         "last_scope_frame": {"pham_vi": {"loai_nhap": {"gia_tri": "mua"}}},
         "history": HIST + [turn_exec("doi sang xem ten nha cung cap di", "about_result", disp="ten")]}
_merged_f = ts._scope_frame_with_history_display(CTX_F)
check("F_exec_plan_mode_merged", (_merged_f.get("hien_thi") or {}).get("ten_ma") == "ten", str(_merged_f))
check("F_scope_kept", ((_merged_f.get("pham_vi") or {}).get("loai_nhap") or {}).get("gia_tri") == "mua", str(_merged_f))
_kh_f = kiem_khung(to_legacy_obj(dict(PHIEU2)), "xem lai nhap kho di", dict(CTX_F), khung_truoc=_merged_f)
check("F_frame_inherits_from_exec_plan", isinstance(_kh_f, dict) and (_kh_f.get("hien_thi") or {}).get("ten_ma") == "ten", str(_kh_f))
CTX_F2 = {"last_scope_frame": {}, "history": [turn_exec("doi cach hien thi di", "about_result", disp="khong_ro")]}
check("F_bad_mode_ignored", "hien_thi" not in ts._scope_frame_with_history_display(CTX_F2))


# --- G: save() merges the mode build() derived, not only a holder note -
from app.planner import context_manager as _cm_g

async def _fake_get_context_g(sid):
    return {"last_scope_frame": {"pham_vi": {"loai_nhap": {"gia_tri": "mua"}}}}
_cm_g.context_manager.get_context = _fake_get_context_g
tr.begin(); tr.note_session("sv6g", "u"); tr.note_plan({"kind": "about_result"})
ts._khung_luot.set({"kind": "data", "hien_thi": {"ten_ma": "ten"}})
_rec_g = run(tr.save({}))
_h_g = tr._holder() or {}
check("G_save_merge_uses_record_mode", ((_h_g.get("updates") or {}).get("last_scope_frame") or {}).get("hien_thi", {}).get("ten_ma") == "ten", str(_h_g.get("updates")))
check("G_scope_preserved_in_merge", (((_h_g.get("updates") or {}).get("last_scope_frame") or {}).get("pham_vi") or {}).get("loai_nhap", {}).get("gia_tri") == "mua", str(_h_g.get("updates")))
ts._khung_luot.set(None)


# --- H: save() also reads the mode from the plan this turn executed with -
tr.begin(); tr.note_session("sv6h", "u"); tr.note_plan({"kind": "about_result"})
ts._khung_luot.set(None)
tr.note_planner_plan({"params": {"_display": {"name_code": "ten"}}}, {"entity": "goods_receipt", "filters": {"_display": {"name_code": "ten"}}})
_rec_h = run(tr.save({}))
_h_h = tr._holder() or {}
check("H_save_merge_uses_planner_mode", ((_h_h.get("updates") or {}).get("last_scope_frame") or {}).get("hien_thi", {}).get("ten_ma") == "ten", str(_h_h.get("updates")))


# --- I: record_display_mode writes the mode into the stored scope frame -
_rd_updates = []
_rd_state = {"last_scope_frame": {"pham_vi": {"loai_nhap": {"gia_tri": "mua"}}}}
async def _fake_get_context_i(sid):
    return _rd_state
async def _fake_update_context_i(sid, updates):
    _rd_updates.append((sid, updates))
    return True
_cm_g.context_manager.get_context = _fake_get_context_i
_cm_g.context_manager.update_context = _fake_update_context_i
_rd_fn = getattr(tr, "record_display_mode", None)
check("I_helper_exists", _rd_fn is not None)
if _rd_fn is not None:
    run(_rd_fn("sv6i", {"kind": "data", "hien_thi": {"ten_ma": "ten"}}))
    _u = _rd_updates[-1][1] if _rd_updates else {}
    check("I_mode_written_merged", ((_u.get("last_scope_frame") or {}).get("hien_thi") or {}).get("ten_ma") == "ten" and (((_u.get("last_scope_frame") or {}).get("pham_vi") or {}).get("loai_nhap") or {}).get("gia_tri") == "mua", str(_rd_updates))
    _n0 = len(_rd_updates)
    run(_rd_fn("sv6i", {"kind": "data"}))
    check("I_no_mode_no_write", len(_rd_updates) == _n0)
    _rd_state["last_scope_frame"]["hien_thi"] = {"ten_ma": "ten"}
    run(_rd_fn("sv6i", {"kind": "data", "hien_thi": {"ten_ma": "ten"}}))
    check("I_same_mode_no_rewrite", len(_rd_updates) == _n0)


# --- J: the frame of the turn just before is also an inheritance source -
ts._khung_luot.set({"kind": "about_result", "hien_thi": {"ten_ma": "ten"}})
CTX_J = {"factory_code": "FAC01", "last_entity": "goods_receipt", "last_scope_frame": {"pham_vi": {"loai_nhap": {"gia_tri": "mua"}}}}
_merged_j = ts._scope_frame_with_history_display(CTX_J)
check("J_prev_frame_mode_merged", (_merged_j.get("hien_thi") or {}).get("ten_ma") == "ten", str(_merged_j))
_kh_j = kiem_khung(to_legacy_obj(dict(PHIEU2)), "xem lai nhap kho di", dict(CTX_J), khung_truoc=_merged_j)
check("J_frame_inherits_from_prev_frame", isinstance(_kh_j, dict) and (_kh_j.get("hien_thi") or {}).get("ten_ma") == "ten", str(_kh_j))
ts._khung_luot.set({"kind": "data", "pham_vi": {"loai_nhap": {"gia_tri": "mua"}}})
check("J_prev_frame_without_mode_ignored", "hien_thi" not in ts._scope_frame_with_history_display(CTX_J))
ts._khung_luot.set(None)

print("DAT - 0 loi / %d ca" % CA[0] if not LOI else "HONG - %d loi / %d ca: %s" % (len(LOI), CA[0], ", ".join(LOI)))
