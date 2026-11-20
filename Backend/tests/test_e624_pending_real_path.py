# -*- coding: utf-8 -*-
"""KHOAN-E624-PENDING-DUONG-THAT-V1: criteria #4202-4204 on the REAL path.

#4202-4204 (Sun asks for a time window, the user answers, Sun must not
ask for the machine again when the machine was already named in the
turn before) were only proven on hand-made pending_objects records
(test_e312_serial_pending_objects, test_e622_serial_pending_wiring).
This suite proves them on the real chain, with scripted fake LLM
tickets (E54: no real chat, no LLM, no MES):

- Turn 1: a dem_serial question naming a machine and no period. Its
  fake ticket (dem_serial, one machine object, no time) goes through
  the real chain; Sun asks back for the window, and the turn record is
  built by the real turn_record.build (asked_back_missing khung_gio).
- Turn 2: the user answers with only a window ("from 8h to 10h" in
  vi/en/ko). Its fake ticket carries only thoi_gian, no doi_tuong.
  Real chain for turn 2, in production order:
  ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung ->
  tool_selector.select (reconcile inside _validate) ->
  serial_pending_objects.pending_objects
  (Backend/app/adapters/serial_pending_objects.py:71), the real restore
  helper. app.py has no _restore_pending_serial_objects (it never existed
  in app.py); the only app.py restore is the inline 'may'-slot block at
  app.py:5534-5550, which does not cover a khung_gio ask-back.
  No object is ever attached to the turn-2 frame by hand; the only
  way the machine can appear in the turn-2 plan frame is the restore.

select() is fed the goi_tool_select result through its luot argument
(the documented reuse path: goi_tool_select already ran for this
turn). goi_tool_select also publishes the validated frame in the
khung_luot ContextVar; the chain helper mirrors that single
assignment, exactly as goi_tool_select does it, so _validate reads
this turn's frame and not a stale one.

pending_objects is the pure helper unit-tested by
test_e312_serial_pending_objects (29/29 on this base); it returns the kept
objects or None and never mutates the frame, so restore() below assigns
the result to the plan frame. The groq_keys stub here is this file's own
(lines 77-101); the stub never calls an LLM. The helper itself refuses
when the turn frame carries doi_tuong of its own; restore() below keeps
the same gate. Note: pending_objects has no production caller on this
base (only the unit test imports it) and test_e622_serial_pending_wiring
named in the brief does not exist in this tree; wiring it into the app.py
dem_serial branch is M1 app.py work, recorded in CAN-S2.

Expectation (from the brief, not from the code): the turn-2 plan is a
data dem_serial plan whose frame carries the turn-1 machine plus the
08:00-10:00 window, and nothing asks for the machine again. Reverse:
a turn 1 of another tool restores nothing; a turn 2 naming its own
new machine keeps that machine; a turn 1 that was not an ask-back
restores nothing.

Run: python tests/test_e624_pending_real_path.py (from Backend).
Last line "DAT - 0 loi / N ca".
"""
import asyncio
import copy
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-e624", "RATE_LIMIT": "100000",
       "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
       "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
       "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083"}),
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "EXTERNAL_API_TOKEN": "tok-e624", "DATABASE_ENABLED": "false",
       "DATABASE_URL": "postgresql://e624:x@127.0.0.1:1/khong_co"}
os.environ.update(ENV)

# groq_keys.py holds live keys and is absent from this tree; only when
# the real module cannot be imported, register a minimal stub in
# sys.modules so the app module can load. The stub never calls an LLM.
import importlib as _il  # noqa: E402
import types as _types  # noqa: E402

try:
    _il.import_module("app.ai.groq_keys")
except ImportError:
    _stub = _types.ModuleType("app.ai.groq_keys")
    _stub.GROQ_URL = "http://khong-duoc-dung:1"
    _stub.has_keys = lambda: False

    async def _stub_chat_async(payload, timeout=None):
        raise RuntimeError("e624: real Groq must not be called")

    def _stub_chat_sync(payload, timeout=None):
        raise RuntimeError("e624: real Groq must not be called")

    _stub.chat_async = _stub_chat_async
    _stub.chat_sync = _stub_chat_sync
    _stub.soonest_wait = lambda: 0.0
    _stub.status = lambda: {}
    _stub.keys_overview = lambda: []
    sys.modules["app.ai.groq_keys"] = _stub

from app.adapters.serial_pending_objects import pending_objects  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner import turn_record as tr  # noqa: E402

FAILS = []
TOTAL = [0]


def check(name, cond, got=None):
    TOTAL[0] += 1
    if not cond:
        FAILS.append("%s -> %r" % (name, got))


# --- scripted fake tickets (the full ticket shape of test_ticket_adapter) ---
_TIME_KEYS = ("kieu", "nguyen_van", "don_vi", "vi_tri", "so_nguyen_van",
              "ngay_nguyen_van", "thang_nguyen_van", "nam_nguyen_van", "bat_dau",
              "ket_thuc", "gio_bat_dau_nguyen_van", "gio_ket_thuc_nguyen_van",
              "ca_nguyen_van", "tu_nguyen_van", "den_nguyen_van")
EMPTY_TIME = {k: "" for k in _TIME_KEYS}


def make_ticket(doi_tuong, thoi_gian):
    return {"loai_cau": "du_lieu", "cong_cu": "dem_serial", "chi_so": ["so_serial"],
            "y_dinh": "", "nha_may": "", "nha_may_nguyen_van": "",
            "thoi_gian": thoi_gian, "doi_tuong": doi_tuong, "pham_vi": [],
            "chia_theo": [], "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
            "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
            "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
            "tham_chieu": "khong", "thieu": [],
            "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}


def no_time():
    return dict(EMPTY_TIME, kieu="khong_co")


def hours_time(phrase, start_words, end_words):
    # A window inside today: the kind the adapter rebuilds from the
    # hour verbatims (trong_ngay, bat_dau/ket_thuc = gio).
    return dict(EMPTY_TIME, kieu="trong_ngay", nguyen_van=phrase, vi_tri="nay",
                bat_dau="gio", ket_thuc="gio",
                gio_bat_dau_nguyen_van=start_words,
                gio_ket_thuc_nguyen_van=end_words)


MACHINE = {"loai": "may", "nguyen_van": "Plasma Cleaning 1"}
NEW_MACHINE = {"loai": "may", "nguyen_van": "Plasma Cleaning 2"}
CTX = {"factory_code": "TMS"}

# Turn 1 (vi): "count serials of machine Plasma Cleaning 1", no period.
Q1 = "\u0111\u1ebfm serial m\u00e1y Plasma Cleaning 1"

# Turn 2: only the window, in vi / en / ko.
TURN2 = [
    ("vi", "t\u1eeb 8h \u0111\u1ebfn 10h", "8h", "10h"),
    ("en", "from 8:00 to 10:00", "8:00", "10:00"),
    ("ko", "8\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0", "8\uc2dc", "10\uc2dc"),
]


async def chain(question, ticket, locale):
    """The real turn chain: adapter -> frame check -> selector.

    Returns (legacy_obj, validated_frame, plan). The khung_luot
    assignment mirrors goi_tool_select, which publishes the frame it
    validated before select() validates the plan.
    """
    legacy = ta.to_legacy_obj(copy.deepcopy(ticket))
    frame = hc.kiem_khung(legacy, question, dict(CTX))
    ts._khung_luot.set(frame)
    plan = await ts.select(question, dict(CTX), locale,
                           luot={"obj": legacy, "khung": frame})
    return legacy, frame, plan


def run_chain(question, ticket, locale):
    return asyncio.run(chain(question, ticket, locale))


def make_record(plan, payload):
    """A turn record built by the real turn_record.build."""
    tr.begin()
    tr.note_plan(plan)
    return tr.build(payload)


def restore(record, plan):
    """The real restore helper + the frame gate, as the app branch gates it.

    pending_objects(record, tool, frame) is pure: it returns the kept
    objects or None and never mutates the frame, so this helper assigns
    the result to the plan frame. The gate (frame carries no doi_tuong of
    its own) mirrors the app.py dem_serial branch gate at app.py:5535.
    """
    frame = plan.get("khung") if isinstance(plan, dict) else None
    if not isinstance(frame, dict) or (frame.get("doi_tuong") or []):
        return False
    kept = pending_objects(record, plan.get("tool") if isinstance(plan, dict) else None, frame)
    if kept is None:
        return False
    frame["doi_tuong"] = kept
    return True



# --- turn 1: the machine is named, the window is asked back -----------------
_leg1, _fr1, plan1 = run_chain(Q1, make_ticket([MACHINE], no_time()), "vi")
check("turn1 plan is data dem_serial",
      isinstance(plan1, dict) and plan1.get("kind") == "data" and plan1.get("tool") == "dem_serial", plan1)
check("turn1 frame carries the machine, no window",
      isinstance(_fr1, dict) and _fr1.get("doi_tuong") == [MACHINE]
      and (_fr1.get("thoi_gian") or {}).get("kieu") == "khong_co", _fr1)
rec1 = make_record(plan1, {"needs_clarification": True, "missing": ["khung_gio"]})
check("turn1 record is an ask_back", isinstance(rec1, dict) and rec1.get("question_type") == "ask_back", rec1)
check("turn1 record asked for khung_gio", isinstance(rec1, dict) and rec1.get("asked_back_missing") == ["khung_gio"], rec1)
check("turn1 record keeps the machine", isinstance(rec1, dict) and rec1.get("doi_tuong") == [MACHINE], rec1)
check("turn1 record tool is dem_serial", isinstance(rec1, dict) and rec1.get("tool") == "dem_serial", rec1)

TODAY = gio_vn.bay_gio().date().isoformat()

# --- turn 2: only the window is answered, in vi / en / ko -------------------
for locale, question, start_words, end_words in TURN2:
    _leg, _fr, plan = run_chain(question, make_ticket([], hours_time(question, start_words, end_words)), locale)
    tag = "turn2-" + locale
    check(tag + " plan is data dem_serial",
          isinstance(plan, dict) and plan.get("kind") == "data" and plan.get("tool") == "dem_serial", plan)
    frame = plan.get("khung") if isinstance(plan, dict) else None
    check(tag + " frame starts with no object of its own",
          isinstance(frame, dict) and not (frame.get("doi_tuong") or []), frame)
    tres = plan.get("time_result") if isinstance(plan, dict) else None
    check(tag + " window resolved to 08:00-10:00",
          isinstance(tres, dict) and tres.get("gio_tu") == "08:00" and tres.get("gio_den") == "10:00"
          and not tres.get("hoi_lai"), tres)
    win = (plan.get("args") or {}).get("time_window") if isinstance(plan, dict) else None
    check(tag + " args time_window is today 08:00-10:00",
          isinstance(win, dict) and win.get("start") == TODAY + "T08:00+07:00"
          and win.get("end") == TODAY + "T10:00+07:00", win)
    done = restore(rec1, plan)
    check(tag + " restore ran", done is True, done)
    check(tag + " plan frame now carries the turn-1 machine",
          isinstance(frame, dict) and frame.get("doi_tuong") == [MACHINE], frame)
    check(tag + " nothing asks for the machine again",
          isinstance(plan, dict) and not plan.get("missing"), plan.get("missing") if isinstance(plan, dict) else plan)


# --- reverse: turn 1 was another tool -> nothing is restored ----------------
rec_other_tool = make_record(dict(plan1, tool="truy_vet"),
                             {"needs_clarification": True, "missing": ["khung_gio"]})
_loc, _q, _a, _b = TURN2[0][0], TURN2[0][1], TURN2[0][2], TURN2[0][3]
_leg, _fr, plan = run_chain(_q, make_ticket([], hours_time(_q, _a, _b)), _loc)
done = restore(rec_other_tool, plan)
check("reverse other-tool: restore does not run", done is False, done)
check("reverse other-tool: frame stays without object",
      isinstance(plan, dict) and not ((plan.get("khung") or {}).get("doi_tuong") or []), plan)

# --- reverse: turn 2 names its own new machine -> the new one wins ----------
q_new = "t\u1eeb 8h \u0111\u1ebfn 10h m\u00e1y Plasma Cleaning 2"
_leg, _fr, plan = run_chain(q_new, make_ticket([NEW_MACHINE], hours_time("t\u1eeb 8h \u0111\u1ebfn 10h", "8h", "10h")), "vi")
frame = plan.get("khung") if isinstance(plan, dict) else None
check("reverse new-object: frame carries the new machine",
      isinstance(frame, dict) and frame.get("doi_tuong") == [NEW_MACHINE], frame)
done = restore(rec1, plan)
check("reverse new-object: restore does not overwrite", done is False, done)
check("reverse new-object: frame still carries the new machine",
      isinstance(frame, dict) and frame.get("doi_tuong") == [NEW_MACHINE], frame)

# --- reverse: turn 1 was not an ask-back -> nothing is restored -------------
rec_data = make_record(plan1, {})
check("reverse not-ask-back: record is a data turn",
      isinstance(rec_data, dict) and rec_data.get("question_type") == "data", rec_data)
_leg, _fr, plan = run_chain(_q, make_ticket([], hours_time(_q, _a, _b)), _loc)
done = restore(rec_data, plan)
check("reverse not-ask-back: restore does not run", done is False, done)
check("reverse not-ask-back: frame stays without object",
      isinstance(plan, dict) and not ((plan.get("khung") or {}).get("doi_tuong") or []), plan)

if FAILS:
    print("HONG \u2014 %d loi / %d ca" % (len(FAILS), TOTAL[0]))
    for fail in FAILS:
        print("  SAI: " + fail)
else:
    print("DAT \u2014 0 loi / %d ca" % TOTAL[0])
sys.exit(1 if FAILS else 0)
