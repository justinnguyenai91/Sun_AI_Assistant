# -*- coding: utf-8 -*-
"""STT 9 (supervisor 04/11): the time frame has ONE place, khung.thoi_gian.

Haiku put thoi_gian in args / at the top level in 85 of 120 turns, gpt-oss in 19; the frame
check reads only khung.thoi_gian, so "since this morning" was lost and the turn asked for a
period. Fix: the prompt names the one place, and _extract_json moves a stray frame into khung
(structure only, no sentence text).

Zero Groq / MES / DB / Redis: fake groq_keys.chat_async returns a fixed JSON.
Cases:
  K1 frame already in khung -> read as before
  K2 frame in args.thoi_gian -> moved into khung, args keeps no thoi_gian
  K3 frame at the top level -> moved into khung
  K4 no khung object at all, frame in args -> khung created with loai_cau = kind
  K5 frame in khung AND in args -> khung wins, the stray copy is dropped
  K6 stray thoi_gian that is not an object -> no khung invented, key dropped
  K7 the prompt names the one place (khung.thoi_gian, never args / top level)
  K8 counter of moved frames grows per place
  K9 the 1B frame rules say present tense ('dang chay', 'hien tai', now) = today, not the context period
  M  mutation: _lift_time_frame returns its input -> K2/K3/K4 go red
Run: python tests/test_1b_time_frame_place.py (from Backend, venv python). Last line "DAT — 0 loi / N ca"."""
import asyncio
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

os.environ.update({
    "BACKEND": "groq", "API_KEYS": "test-key-tfp", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false", "GROQ_API_KEYS": "gsk_fake_tfp",
})
for k in ("ONE_BRAIN", "CONTEXT_TURNS", "CONTEXT_TOKEN_CAP", "HIEU_CAU_KHUNG", "HIEU_CAU_THOI_GIAN"):
    os.environ.pop(k, None)

from app.planner import tool_selector as ts  # noqa: E402
from app.ai import groq_keys  # noqa: E402
from datetime import datetime  # noqa: E402
from app.dw import gio_vn  # noqa: E402

# E138-GHIM-GIO: pin the product clock to 10:00 VN on 2026-10-21 (a weekday
# day shift, after the 06:00 shift start) so the shift-start frame does not
# depend on the real hour the suite runs at. Same pattern as the Clock in
# test_32r_acceptance: only a None argument is pinned, an explicit argument
# still goes through the real conversion.
_PINNED_NOW = datetime(2026, 10, 21, 10, 0, tzinfo=gio_vn.VN)
_real_bay_gio = gio_vn.bay_gio
_real_hom_nay = gio_vn.hom_nay
gio_vn.bay_gio = lambda now=None: _PINNED_NOW if now is None else _real_bay_gio(now)
gio_vn.hom_nay = lambda now=None: _PINNED_NOW.date() if now is None else _real_hom_nay(now)

ERRORS = []
COUNT = [0]
REPLY = [None]
CALLS = []

TEXT = "sản lượng từ đầu ca tới nay"
FRAME = {"kieu": "trong_ngay", "nguyen_van": "từ đầu ca tới nay", "ngay": {"vi_tri": "nay"},
         "bat_dau": "dau_ca", "ket_thuc": "bay_gio"}


def check(name, ok, detail=""):
    COUNT[0] += 1
    if not ok:
        ERRORS.append(name)
        print("SAI %s %s" % (name, detail))


async def fake_chat(payload, timeout=None):
    CALLS.append(payload)
    return {"choices": [{"message": {"content": json.dumps(REPLY[0], ensure_ascii=False)}, "finish_reason": "stop"}]}


groq_keys.chat_async = fake_chat
groq_keys.has_keys = lambda: True


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def frame_after(reply):
    """select() on TEXT with the given model reply -> the plan."""
    REPLY[0] = json.loads(json.dumps(reply))
    CALLS.clear()
    ts._khung_luot.set(None)
    return run(ts.select(TEXT, {"factory_code": "FAC01"}, "vi"))


def kind_of(plan):
    """Kind of the frame the plan was built from: the in-day window exists only when khung.thoi_gian was read."""
    tw = ((plan or {}).get("args") or {}).get("time_window") if isinstance(plan, dict) else None
    return "trong_ngay" if isinstance(tw, dict) and str(tw.get("detail") or "").startswith("trong_ngay") else None


BASE = {"kind": "data", "tool": "san_luong", "args": {"factory": "FAC01"}}


def cases():
    out = {}
    out["K1"] = kind_of(frame_after(dict(BASE, khung={"loai_cau": "data", "thoi_gian": FRAME})))
    out["K2"] = kind_of(frame_after(dict(BASE, args={"factory": "FAC01", "thoi_gian": FRAME},
                                         khung={"loai_cau": "data"})))
    out["K3"] = kind_of(frame_after(dict(BASE, thoi_gian=FRAME, khung={"loai_cau": "data"})))
    out["K4"] = kind_of(frame_after(dict(BASE, args={"factory": "FAC01", "thoi_gian": FRAME})))
    return out


got = cases()
for name in ("K1", "K2", "K3", "K4"):
    check(name, got[name] == "trong_ngay", "kieu=%r" % got[name])

# K2 stray copy gone from args
o = ts._lift_time_frame({"kind": "data", "args": {"factory": "FAC01", "thoi_gian": dict(FRAME)}, "khung": {"loai_cau": "data"}})
check("K2_args_clean", "thoi_gian" not in o["args"] and o["khung"]["thoi_gian"]["kieu"] == "trong_ngay", str(o))

# K4 khung created from kind
o = ts._lift_time_frame({"kind": "data", "args": {"thoi_gian": dict(FRAME)}})
check("K4_created", o.get("khung") == {"loai_cau": "data", "thoi_gian": FRAME}, str(o))

# K5 khung wins
mine = {"kieu": "ky_lich", "don_vi": "ngay", "vi_tri": "truoc", "nguyen_van": "hom qua"}
o = ts._lift_time_frame({"kind": "data", "args": {"thoi_gian": dict(FRAME)}, "thoi_gian": dict(FRAME),
                         "khung": {"loai_cau": "data", "thoi_gian": dict(mine)}})
check("K5_khung_wins", o["khung"]["thoi_gian"] == mine and "thoi_gian" not in o["args"] and "thoi_gian" not in o, str(o))

# K6 non-object stray
o = ts._lift_time_frame({"kind": "data", "args": {"thoi_gian": "sang gio"}})
check("K6_no_invented_khung", "khung" not in o and "thoi_gian" not in o["args"], str(o))
o = ts._lift_time_frame({"kind": "chat"})
check("K6_untouched", o == {"kind": "chat"}, str(o))

# K7 prompt
frame_after(dict(BASE, khung={"loai_cau": "data", "thoi_gian": FRAME}))
sysm = CALLS[0]["messages"][0]["content"] if CALLS else ""
check("K7_one_place", "ONLY inside \"khung\" (khung.thoi_gian), never in args, never at the top level" in sysm)
check("K7_schema_nested", "\"khung\":{\"thoi_gian\":{\"kieu\"" in sysm)

# K8 counters
before = dict(ts.DEM_THOI_GIAN_LECH)
ts._lift_time_frame({"kind": "data", "args": {"thoi_gian": dict(FRAME)}})
ts._lift_time_frame({"kind": "data", "thoi_gian": dict(FRAME)})
check("K8_counts", ts.DEM_THOI_GIAN_LECH["args"] == before["args"] + 1
      and ts.DEM_THOI_GIAN_LECH["top"] == before["top"] + 1, str(ts.DEM_THOI_GIAN_LECH))

# K10 a ticket-shaped answer is not a stray copy: its top-level thoi_gian
# is the ticket's own field, so the lift leaves the object untouched
_tk = {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": [],
       "thoi_gian": dict(FRAME)}
o = ts._lift_time_frame(dict(_tk))
check("K10_ticket_untouched", o == _tk and "khung" not in o, str(o))

# M mutation
_real = ts._lift_time_frame
ts._lift_time_frame = lambda obj: obj
mut = cases()
ts._lift_time_frame = _real
check("M", all(mut[n] != "trong_ngay" for n in ("K2", "K3", "K4")), "mutation not caught: %s" % mut)

# K9 present tense without another time phrase = today, never the context period (gate F replay 6166)
check("K9_present_is_today", "thoi_gian thi hien tai" in ts._RULES_KHUNG and "KHONG lay ky cua ngu canh" in ts._RULES_KHUNG)

# K10 the verbatim-field list is metadata: rendered as "key=a|b" the model wrote it back as a key or
# inside ngay, and the strict frame check dropped the whole time frame (L0 'Sang gio ...', 2/20 live)
from app.planner.domain_registry import get_registry  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

block = ts._khoi_thoi_gian_prompt()
bang = ((getattr(get_registry(), "_doc", None) or {}).get("khung") or {}).get("thoi_gian_kieu") or {}
check("K10_no_metadata_key", "nguyen_van_cho_phep" not in block, block[:300])
check("K10_text_lists_from_ontology", bool(bang) and all(
    ("%s: " % k in block) and (", ".join(v["nguyen_van_cho_phep"])) in block
    for k, v in bang.items() if isinstance(v, dict) and isinstance(v.get("nguyen_van_cho_phep"), list))
      and "text:" not in block, block[:600])
check("K10_ngay_only_listed", "ngay has only its listed keys" in block)
q = "Sáng giờ sản lượng line của TMS nào năng suất nhất nhỉ ?"
good = {"kieu": "trong_ngay", "nguyen_van": "Sáng giờ", "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ngay_lam_viec", "ket_thuc": "bay_gio"}

def kept_time(tg):
    obj = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"},
           "khung": {"loai_cau": "data", "cum_ky_nguyen_van": "Sáng giờ", "thoi_gian": tg}}
    return (kiem_khung(obj, q, {}) or {}).get("thoi_gian")


check("K10_good_frame_kept", (kept_time(good) or {}).get("kieu") == "trong_ngay", str(kept_time(good)))
for name, extra in (("text_in_ngay", {"nguyen_van": "Sáng giờ"}), ("metadata_in_ngay", {"nguyen_van_cho_phep": "nguyen_van"})):
    bad = dict(good, ngay=dict(good["ngay"], **extra))
    # the selector's frame check stays strict (fail-safe: ask back); the fix is in the prompt
    check("K10_strict_" + name, kept_time(bad) is None, str(kept_time(bad)))

print("%s — %d loi / %d ca" % ("DAT" if not ERRORS else "HONG", len(ERRORS), COUNT[0]))
sys.exit(1 if ERRORS else 0)
