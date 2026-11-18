# -*- coding: utf-8 -*-
"""KHOAN-E624-TEST-GAN-TAY-LUOT-V1 (M3): the real-path counterpart of the
 hand-written previous-turn records audited in this round.

Lesson E624: a test that hand-writes a turn record can stay green while
the real record drifts (key name, value type, a key the writer always
sets and the hand copy omits). Every record below is therefore WRITTEN
by the real writer (turn_record.save / turn_record.build, the same
functions app.py uses) and only then READ by the real previous-turn
readers (frame_from_pending, frame_from_history,
pending_machine_candidates, describe_turn, record_of). No record dict
is written by hand in this file.

Expectations are stated from the brief, not copied from the writer:
  R1 an ask-back turn is read back as ask_back: the reader of a pending
     ask-back for a factory keeps the asked question's period frame;
     a pending ask-back for the period itself keeps none.
  R2 a data turn is read back as data: the frame reader returns the
     frame of the last data turn and skips a later chat turn.
  R3 a machine ask-back is read back with its candidates: the pending
     candidate reader returns exactly the candidates the writer kept,
     and the history description names the asked_back_missing slot.
  R4 shape contract of a real record: question_type is a string;
     asked_back_missing is a list of strings on an ask-back turn;
     a period, when present, is a dict carrying kind / from / to;
     doi_tuong, when present, is a list of {nguyen_van, loai} dicts.

Zero Groq / MES / DB / Redis: save() runs against an in-memory fake
context manager and cache, exactly like test_1b4_turn_record.
Run: python tests/test_e624_gan_tay_luot.py (from Backend)."""
import asyncio
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu-e624", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false", "GROQ_API_KEYS": "gsk_fake_e624",
})
os.environ.pop("ONE_BRAIN", None)

from app.planner import turn_record as tr  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


SAVED = []


class _FakeCM:
    async def extract_and_save_context(self, sid, sem, exe):
        SAVED.append(("extract", sid, exe))

    async def update_context(self, sid, upd):
        SAVED.append(("update", sid, upd))
        return True


class _FakeCache:
    async def set_chu_phien(self, sid, uid, ttl=None):
        SAVED.append(("owner", sid, uid))


import app.planner.context_manager as _cmmod  # noqa: E402
import app.cache.redis_cache as _rcmod  # noqa: E402
_cmmod.context_manager = _FakeCM()
_rcmod.cache = _FakeCache()

KY_FRAME = {"kieu": "ky_lich", "don_vi": "ngay", "vi_tri": "truoc", "nguyen_van": "hom qua"}


def ask_back_record(missing, frame=None):
    tr.begin()
    tr.note_session("s-e624", "u1")
    tr.note_plan({"kind": "data", "tool": "san_luong", "entity": "production",
                  "args": {"factory": "FAC01"}})
    if frame is not None:
        tr.note_frame(frame)
    SAVED.clear()
    return run(tr.save({"decision": {"mode": "clarify"}, "missing": missing,
                        "planner_result": {"data": [], "count": 0}}))


def as_turn(question, rec):
    return {"question": question, "answer": {"turn_record": rec}}


# R1: ask-back for a factory -> the pending reader keeps the frame.
rec_fac = ask_back_record(["factory"], KY_FRAME)
check("R1_record_is_ask_back", isinstance(rec_fac, dict) and rec_fac.get("question_type") == "ask_back", str(rec_fac))
check("R1_record_missing", (rec_fac or {}).get("asked_back_missing") == ["factory"], str(rec_fac))
fr = tr.frame_from_pending([as_turn("san luong hom qua", rec_fac)])
check("R1_pending_keeps_frame", isinstance(fr, dict) and fr.get("kieu") == "ky_lich", str(fr))

# R1b: ask-back for the period itself -> the pending reader keeps none.
rec_per = ask_back_record(["period"], KY_FRAME)
check("R1b_pending_period_no_frame", tr.frame_from_pending([as_turn("san luong TMS", rec_per)]) is None,
      str(rec_per))

# R2: a data turn written by save(), then a chat turn; the history frame
# reader must return the data turn's frame and skip the chat turn.
tr.begin()
tr.note_session("s-e624", "u1")
tr.note_plan({"kind": "data", "tool": "truy_vet", "entity": "trace",
              "args": {"factory": "FAC01", "from": "2026-11-03", "to": "2026-11-03"}})
tr.note_frame({"kieu": "trong_ngay", "bat_dau": "dau_ca", "ket_thuc": "bay_gio", "nguyen_van": "tu dau ca"})
rec_data = run(tr.save({"planner_result": {"data": [{"a": 1}, {"a": 2}], "count": 2}}))
check("R2_record_is_data", isinstance(rec_data, dict) and rec_data.get("question_type") == "data", str(rec_data))
tr.begin()
tr.note_session("s-e624", "u1")
tr.note_plan({"kind": "chat"})
rec_chat = run(tr.save({"chat_text": "chao ban"}))
check("R2_chat_record_type", isinstance(rec_chat, dict) and rec_chat.get("question_type") == "chat", str(rec_chat))
fr2 = tr.frame_from_history([as_turn("truy vet tu dau ca", rec_data), as_turn("chao", rec_chat)])
check("R2_history_frame_skips_chat", isinstance(fr2, dict) and fr2.get("kieu") == "trong_ngay", str(fr2))

# R3: a machine ask-back written by build() with noted candidates -> the
# pending candidate reader and the history description read it back.
tr.begin()
tr.note_plan({"kind": "data", "tool": "dem_serial", "args": {"factory": "TMS"}, "khung": {}})
tr.note_candidates([{"ma": "TMS-023-0001", "ten": "Plasma 1A", "tram": ""}])
rec_may = tr.build({"missing": ["may"], "decision": {"mode": "clarify"},
                    "planner_result": {"data": [], "count": 0}})
check("R3_record_is_ask_back_may", isinstance(rec_may, dict) and rec_may.get("question_type") == "ask_back"
      and rec_may.get("asked_back_missing") == ["may"], str(rec_may))
cands = tr.pending_machine_candidates([as_turn("dem serial", rec_may)])
check("R3_pending_candidates", cands == [{"ma": "TMS-023-0001", "ten": "Plasma 1A", "tram": ""}], str(cands))
desc = ts.describe_turn(as_turn("dem serial", rec_may)["answer"])
check("R3_describe_names_missing", "type=ask_back" in desc and "asked_back_missing=may" in desc, desc)
check("R3_record_of_roundtrip", tr.record_of(as_turn("dem serial", rec_may)) == rec_may)

# R4: shape contract of the real records above (brief item 3).
for tag, rec in (("fac", rec_fac), ("per", rec_per), ("data", rec_data)):
    check("R4_%s_question_type_str" % tag, isinstance((rec or {}).get("question_type"), str), str(rec))
    per = (rec or {}).get("period")
    check("R4_%s_period_keys" % tag, per is None or (isinstance(per, dict)
          and all(k in per for k in ("kind", "from", "to"))), str(per))
for tag, rec in (("fac", rec_fac), ("per", rec_per), ("may", rec_may)):
    miss = (rec or {}).get("asked_back_missing")
    check("R4_%s_missing_list_str" % tag, isinstance(miss, list) and all(isinstance(m, str) for m in miss), str(miss))

# R4b: a data turn whose validated frame names an object -> the record's
# doi_tuong is a list of {nguyen_van, loai} dicts, read back by record_of.
tr.begin()
tr.note_session("s-e624", "u1")
tr.note_plan({"kind": "data", "tool": "san_luong", "entity": "production",
              "args": {"factory": "FAC01"},
              "khung": {"doi_tuong": [{"nguyen_van": "line CA01", "loai": "line"}]}})
rec_obj = run(tr.save({"planner_result": {"data": [{}], "count": 1}}))
dt = (rec_obj or {}).get("doi_tuong")
check("R4b_doi_tuong_shape", dt == [{"nguyen_van": "line CA01", "loai": "line"}], str(dt))
check("R4b_record_of_doi_tuong", (tr.record_of(as_turn("q", rec_obj)) or {}).get("doi_tuong") == dt)

print("DAT - 0 loi / %d ca" % CA[0] if not LOI else "CO LOI - %d loi / %d ca" % (len(LOI), CA[0]))
sys.exit(1 if LOI else 0)
