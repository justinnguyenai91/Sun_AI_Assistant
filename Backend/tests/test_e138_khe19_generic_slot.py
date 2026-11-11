# -*- coding: utf-8 -*-
"""KHOAN-E138-KHE19-V1 (GS E131/E156) — a ticket whose object slot holds
only a type name plus a determiner (a generic phrase, GS E118) and which
the session data topic cannot fill with a specific object of the same
type counts as an EMPTY object slot: the plan must ask back for the
object, in every language, and a filled slot must not keep the generic
phrase in the derived args.

Expectations (brief, stated in words; questions and names hand-written,
no product word list or regex copied):
- Generic phrase, no topic (vi / en / ko) -> the end plan asks back for
  the object: a dem_serial plan missing [may], and through select() the
  plan equals the same ticket with an empty object slot.
- Topic holds a specific object of the SAME type -> the slot is filled
  with it (frame data), and no arg still carries the generic phrase.
- Topic holds an object of a DIFFERENT type -> no fill, ask back.
- A proper name keeps the old path (data plan, args keep the name).

Run: python tests/test_e138_khe19_generic_slot.py (from Backend). Must be
RED on the base (Korean generic phrases slip through as named objects
and return a total; a filled slot keeps the generic phrase as the
equipment arg).
"""
import asyncio
import copy
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import tool_selector as ts  # noqa: E402
from app.planner.hieu_cau import kiem_khung as _kk  # noqa: E402
from app.planner.ticket_adapter import to_legacy_obj  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


MAY_NV = [{"nguyen_van": "may CA01-M3", "loai": "may"}]
LINE_NV = [{"nguyen_van": "line CA01", "loai": "line"}]
CTX_KHONG = {"factory_code": "TMS"}
CTX_MAY = {"factory_code": "TMS",
           "data_topic": {"last_entity": "serial_count", "doi_tuong": MAY_NV}}
CTX_LINE = {"factory_code": "TMS",
            "data_topic": {"last_entity": "serial_count", "doi_tuong": LINE_NV}}


def _ticket(doi_tuong=None, tham_chieu="cau_truoc", tool="dem_serial", chi_so=None):
    return {"loai_cau": "du_lieu", "cong_cu": tool,
            "chi_so": chi_so if chi_so is not None else ["so_serial"],
            "doi_tuong": doi_tuong or [], "tham_chieu": tham_chieu, "thieu": []}


def _plan(ticket, cau, ctx):
    legacy = to_legacy_obj(copy.deepcopy(ticket))
    kh = _kk(legacy, cau, dict(ctx))
    plan = ts._validate(ts._normalize_llm_obj(copy.deepcopy(legacy)), dict(ctx), kh, cau)
    return legacy, kh, plan


def _plan_select(ticket, cau, ctx):
    legacy = to_legacy_obj(copy.deepcopy(ticket))
    kh = _kk(legacy, cau, dict(ctx))
    luot = {"obj": copy.deepcopy(legacy), "loi": None}
    if kh:
        luot["khung"] = kh
    _old_enabled = ts.ENABLED
    _old_khung = ts.khung_luot()
    ts.ENABLED = True
    ts._khung_luot.set(kh)
    try:
        return asyncio.run(ts.select(cau, dict(ctx), luot=luot))
    finally:
        ts.ENABLED = _old_enabled
        ts._khung_luot.set(_old_khung)

# --- 1. Generic phrase, no topic -> plan asks back for the object --------
CASES_ASK = [
    ("vi may", "máy đó hôm nay quét được bao nhiêu serial ?",
     [{"nguyen_van": "máy đó", "loai": "may"}]),
    ("vi line", "line này hôm nay quét được bao nhiêu serial ?",
     [{"nguyen_van": "line này", "loai": "line"}]),
    ("en machine", "how many serials did this machine scan today ?",
     [{"nguyen_van": "this machine", "loai": "may"}]),
    ("en station", "how many serials did that station scan today ?",
     [{"nguyen_van": "that station", "loai": "tram"}]),
    ("ko geu", "그 설비가 오늘 스캔한 시리얼은 몇 개예요 ?",
     [{"nguyen_van": "그 설비", "loai": "may"}]),
    ("ko i", "이 설비가 오늘 스캔한 시리얼은 몇 개예요 ?",
     [{"nguyen_van": "이 설비", "loai": "may"}]),
]
for _name, _cau, _dt in CASES_ASK:
    _legacy, _kh, _p = _plan(_ticket(doi_tuong=_dt), _cau, CTX_KHONG)
    check("%s: phieu ghi lai hoi_lai thieu doi_tuong" % _name,
          _legacy.get("loai_cau") == "hoi_lai" and _legacy.get("missing") == ["doi_tuong"], _legacy)
    check("%s: plan khong phai data chay du lieu" % _name,
          bool(_p) and not (_p.get("kind") == "data" and not _p.get("missing")), _p)
    if _dt[0]["loai"] in ("may", "tram"):
        check("%s: plan data thieu [may]" % _name, bool(_p) and _p.get("missing") == ["may"], _p)

# Through select(): the generic ticket never plans as clean data (the
# ask-back the hieu_cau rewrite carries must survive the selector).
for _name, _cau, _dt in CASES_ASK:
    _p = _plan_select(_ticket(doi_tuong=_dt), _cau, CTX_KHONG)
    check("%s: plan qua select khong phai data tron" % _name,
          bool(_p) and not (_p.get("kind") == "data" and not _p.get("missing")), _p)
    if _dt[0]["loai"] in ("may", "tram"):
        check("%s: plan qua select thieu [may] hoac clarify" % _name,
              _p.get("missing") == ["may"] or _p.get("kind") == "clarify", _p)

# --- 2. Same-type topic fills; no arg keeps the generic phrase -----------
for _name, _cau, _dt in [
        ("vi", "máy đó hôm nay quét được bao nhiêu serial ?",
         [{"nguyen_van": "máy đó", "loai": "may"}]),
        ("ko", "그 설비가 오늘 스캔한 시리얼은 몇 개예요 ?",
         [{"nguyen_van": "그 설비", "loai": "may"}])]:
    _legacy, _kh, _p = _plan(_ticket(doi_tuong=_dt), _cau, CTX_MAY)
    check("dien %s: khung data chua may cua chu de" % _name,
          bool(_kh) and _kh.get("kind") == "data" and _kh.get("doi_tuong") == MAY_NV, _kh)
    check("dien %s: phieu giu du_lieu" % _name, _legacy.get("loai_cau") == "du_lieu", _legacy)
    check("dien %s: args khong con cum chung lam equipment" % _name,
          "equipment" not in (_legacy.get("args") or {}), _legacy.get("args"))
    check("dien %s: plan data khong missing, equipment khong phai cum chung" % _name,
          bool(_p) and _p.get("kind") == "data" and not _p.get("missing")
          and (_p.get("args") or {}).get("equipment") not in ("MÁY ĐÓ", "그 설비"), _p)

# --- 3. Different-type topic -> no fill, ask back -------------------------
for _name, _cau, _dt in [
        ("vi may/ctx line", "máy đó hôm nay quét được bao nhiêu serial ?",
         [{"nguyen_van": "máy đó", "loai": "may"}]),
        ("ko may/ctx line", "그 설비가 오늘 스캔한 시리얼은 몇 개예요 ?",
         [{"nguyen_van": "그 설비", "loai": "may"}])]:
    _legacy, _kh, _p = _plan(_ticket(doi_tuong=_dt), _cau, CTX_LINE)
    check("%s: khung None (hoi_lai)" % _name, _kh is None, _kh)
    check("%s: plan data thieu [may]" % _name, bool(_p) and _p.get("missing") == ["may"], _p)

# --- 4. Proper name keeps the old path ------------------------------------
_legacy, _kh, _p = _plan(_ticket(doi_tuong=[{"nguyen_van": "máy CNC-05", "loai": "may"}]),
                         "máy CNC-05 hôm nay quét được bao nhiêu serial ?", CTX_KHONG)
check("ten rieng: khung data, phieu du_lieu", bool(_kh) and _kh.get("kind") == "data"
      and _legacy.get("loai_cau") == "du_lieu", (_kh, _legacy))
check("ten rieng: args giu equipment, plan data khong missing",
      (_legacy.get("args") or {}).get("equipment") == "máy CNC-05"
      and bool(_p) and _p.get("kind") == "data" and not _p.get("missing"), (_legacy, _p))

print("E138_KHE19_GENERIC_SLOT: %d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
