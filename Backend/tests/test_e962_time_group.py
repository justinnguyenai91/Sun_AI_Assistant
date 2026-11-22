# -*- coding: utf-8 -*-
"""KHOAN-E962-M4-THOI-GIAN-GOM-V1 (M4, GS E962/E963): time group per E961.

(A) Production-day axis: 'N thang / tuan gan day' counts back to TODAY = the
currently running production day (06:00 day start, M6) on the production axis,
so at 03:00 on 22/11 the ranges are 2026-08-22..2026-11-21 (3 months) and
2026-11-08..2026-11-21 (2 weeks), via BOTH reconcile (ts.select) and direct
doi_moc (hom_nay = ngay_sx_cua(now)). Calendar-axis kinds (kho / mua_hang)
keep the calendar day (start 08-23 / 11-09 at 03:00; the E750 end cut to
11-21 is pre-existing and pinned as-is).

(B) Hour frame + explicit day (GS E963: Q4 applies only when NO day is
stated): the 4 'khung gio + hom qua' sentences are time_windows of
yesterday, never a silent whole day; a chain of >=3 hour marks asks back
(ly_do 'nhieu_moc_gio'); unaccented 'toi' right before the start hour or
right after the end hour reads both ends as PM (19-21); a pronoun ('cua
toi', 'cho toi', 'toi muon') never shifts the hours. The 'hieu la dd/mm
hh-hh' answer sentence has no existing key -> CAN-S2 (S2 adds at merge).

find() is NOT on the real path (ticket -> kiem_khung -> doi_moc), so the
b65 section-D expectations that stay red at find() level are recorded in
CAN-S2, not fixed here. A bare single-digit start span ('7' in 'T7-9h' or
'7-9h toi') is rejected by the frame check (hieu_cau.py, not owned) ->
ask-back, also CAN-S2; the (d)/(f) cases below use the verbatim token
spans ('T7', '7h') that pass the check.

(g) 27 currently-passing hour-frame sentences (g01-g27, measured on base)
are byte-identical to base.

0 real LLM / 0 MES. The clock is pinned by monkeypatching gio_vn.bay_gio
and gio_vn.hom_nay (only the None-arg call is pinned), at 21/11 10:00 and
22/11 03:00 VN like S2's probe. groq_keys.py is absent from this tree: the
stub lives in this file (sys.modules), never committed as a module.

Run: python3 Backend/tests/test_e962_time_group.py (from the ws root).
"""
import asyncio
import io
import json
import os
import sys
import types
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"BACKEND": "groq", "API_KEYS": "t-e962", "REDIS_ENABLED": "false",
                   "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
                   "DW_READ_ENABLED": "false", "GROQ_API_KEYS": "gsk_fake_e962"})
for _k in ("ONE_BRAIN", "CONTEXT_TURNS", "CONTEXT_TOKEN_CAP", "HIEU_CAU_KHUNG", "HIEU_CAU_THOI_GIAN"):
    os.environ.pop(_k, None)

REPLY = [None]
_stub = types.ModuleType("app.ai.groq_keys")
_stub.has_keys = lambda: True


async def _stub_chat_async(payload, timeout=None):
    return {"choices": [{"message": {"content": json.dumps(REPLY[0], ensure_ascii=False)}, "finish_reason": "stop"}]}


def _stub_chat_sync(payload, timeout=None):
    raise RuntimeError("groq_keys stub: no LLM in this test")


_stub.chat_async = _stub_chat_async
_stub.chat_sync = _stub_chat_sync
_stub.soonest_wait = lambda: 0.0
_stub.keys_overview = lambda: {"items": []}
_stub.status = lambda: {"keys": 0}
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
sys.modules.setdefault("app.ai.groq_keys", _stub)

from app.ai.lich_ca import ngay_sx_cua  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import hieu_cau as HC  # noqa: E402
from app.planner import kieu_thoi_gian as KT  # noqa: E402
from app.planner import ticket_adapter as TA  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

VN = timezone(timedelta(hours=7))
D10 = datetime(2026, 11, 21, 10, 0, tzinfo=VN)
N03 = datetime(2026, 11, 22, 3, 0, tzinfo=VN)
D2130 = datetime(2026, 11, 21, 21, 30, tzinfo=VN)
PINNED = [D10]
_real_bay, _real_hom = gio_vn.bay_gio, gio_vn.hom_nay
gio_vn.bay_gio = lambda now=None: PINNED[0] if now is None else _real_bay(now)
gio_vn.hom_nay = lambda now=None: PINNED[0].date() if now is None else _real_hom(now)

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def flat(**kw):
    t = {"kieu": "khong_co", "nguyen_van": "", "don_vi": "", "vi_tri": "", "so_nguyen_van": "",
         "ngay_nguyen_van": "", "thang_nguyen_van": "", "nam_nguyen_van": "", "bat_dau": "",
         "ket_thuc": "", "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "",
         "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""}
    t.update(kw)
    return t


def ticket(tool, tg):
    return {"loai_cau": "du_lieu", "cong_cu": tool, "chi_so": [], "y_dinh": "", "nha_may": "TMS",
            "nha_may_nguyen_van": "", "thoi_gian": tg, "doi_tuong": [], "pham_vi": [], "chia_theo": [],
            "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""}, "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
            "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []}, "tham_chieu": "khong", "thieu": [],
            "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}


def TR(nv, b, e, vi="truoc"):
    return flat(kieu="trong_ngay", nguyen_van=nv, vi_tri=vi, bat_dau="gio",
                gio_bat_dau_nguyen_van=b, ket_thuc="gio", gio_ket_thuc_nguyen_van=e)


def KY(nv, don_vi, so):
    return flat(kieu="ky_lich", nguyen_van=nv, don_vi=don_vi, vi_tri="truoc", so_nguyen_van=so)


def sel(q, tk):
    """Reconcile path: (from, to, time_window dict or None, hoi_lai or None)."""
    ts._khung_luot.set(None)
    ts._thoi_gian_luot.set(None)
    REPLY[0] = tk
    plan = run(ts.select(q, {"factory_code": "FAC01"}, "vi"))
    a = plan.get("args") if isinstance(plan, dict) else {}
    tr = plan.get("time_result") if isinstance(plan, dict) else {}
    return (a or {}).get("from"), (a or {}).get("to"), (a or {}).get("time_window"), (tr or {}).get("hoi_lai")


def doi(q, tk, hom_nay, now, loai):
    """Direct doi_moc on the checked legacy frame: ('win', from, to, gio_tu,
    gio_den) or ('hoi', ly_do) or ('EXC', ...)."""
    legacy = TA.to_legacy_obj(tk, question=q)
    khung = HC.kiem_khung(legacy, q)
    tg = (khung or {}).get("thoi_gian") if isinstance(khung, dict) else None
    if not isinstance(tg, dict):
        return None
    try:
        r = KT.doi_moc(tg, hom_nay, now, loai)
    except KT.HoiLai as e:
        return ("hoi", e.ly_do)
    except Exception as e:
        return ("EXC", repr(e)[:120])
    if isinstance(r, KT.HoiLai):
        return ("hoi", r.ly_do)
    if isinstance(r, dict):
        return ("win", r.get("from"), r.get("to"), r.get("gio_tu"), r.get("gio_den"))
    return ("other", repr(r)[:120])


def check_win(name, q, tk, now, loai, day, tu, den):
    f, t, tw, hoi = sel(q, tk)
    check(name + " select",
          (f, t, (tw or {}).get("start"), (tw or {}).get("end"), hoi)
          == (day, day, "%sT%s+07:00" % (day, tu), "%sT%s+07:00" % (day, den), None),
          (f, t, tw, hoi))
    r = doi(q, tk, now.date(), now, loai)
    check(name + " doi", r == ("win", day, day, tu, den), r)


def check_hoi(name, q, tk, now, loai, sel_hoi, doi_hoi):
    f, t, tw, hoi = sel(q, tk)
    check(name + " select", (f, t, tw, hoi) == (None, None, None, sel_hoi), (f, t, tw, hoi))
    r = doi(q, tk, now.date(), now, loai)
    check(name + " doi", r == ("hoi", doi_hoi), r)


BO_QUA = []  # (name, tag, state): real-path cases recorded, never pinned


def check_skip(name, tag, q, tk, now, loai):
    """Record the live real-path state of a case the hieu_cau span gate
    still asks back on (M3 area): not counted, never pinned as pass/fail."""
    f, t, tw, hoi = sel(q, tk)
    r = doi(q, tk, now.date(), now, loai)
    state = "select hoi=%r doi=%r" % (hoi, r)
    BO_QUA.append((name, tag, state))


A3 = KY("3 th\u00e1ng g\u1ea7n \u0111\u00e2y", "thang", "3")
A2 = KY("2 tu\u1ea7n g\u1ea7n \u0111\u00e2y", "tuan", "2")

# (a) 21/11 10:00: both paths give the same ranges.
PINNED[0] = D10
for _label, _tg, _exp, _q in (
        ("a3", A3, ("2026-08-22", "2026-11-21"), "s\u1ea3n l\u01b0\u1ee3ng 3 th\u00e1ng g\u1ea7n \u0111\u00e2y"),
        ("a2", A2, ("2026-11-08", "2026-11-21"), "s\u1ea3n l\u01b0\u1ee3ng 2 tu\u1ea7n g\u1ea7n \u0111\u00e2y")):
    _f, _t, _tw, _hoi = sel(_q, ticket("san_luong", _tg))
    check(_label + " select", (_f, _t, _tw, _hoi) == (_exp[0], _exp[1], None, None), (_f, _t, _tw, _hoi))
    _r = doi(_q, ticket("san_luong", _tg), date(2026, 11, 21), D10, "san_xuat")
    check(_label + " doi", _r == ("win", _exp[0], _exp[1], None, None), _r)

# (b) 22/11 03:00: the running production day is still 21/11.
PINNED[0] = N03
check("b ngay_sx_cua(03:00 22/11) == 21/11", ngay_sx_cua(N03) == date(2026, 11, 21), ngay_sx_cua(N03))
for _label, _tg, _exp, _q in (
        ("b3", A3, ("2026-08-22", "2026-11-21"), "s\u1ea3n l\u01b0\u1ee3ng 3 th\u00e1ng g\u1ea7n \u0111\u00e2y"),
        ("b2", A2, ("2026-11-08", "2026-11-21"), "s\u1ea3n l\u01b0\u1ee3ng 2 tu\u1ea7n g\u1ea7n \u0111\u00e2y")):
    _f, _t, _tw, _hoi = sel(_q, ticket("san_luong", _tg))
    check(_label + " select", (_f, _t, _tw, _hoi) == (_exp[0], _exp[1], None, None), (_f, _t, _tw, _hoi))
    _r = doi(_q, ticket("san_luong", _tg), date(2026, 11, 21), N03, "san_xuat")
    check(_label + " doi", _r == ("win", _exp[0], _exp[1], None, None), _r)
    check(_label + " select == doi", (_f, _t) == (_r[1], _r[2]), (_f, _t, _r))

# (c) 22/11 03:00, calendar axis: kho / mua_hang keep the calendar day
# (start 08-23 / 11-09); the E750 end cut to 11-21 is pre-existing.
PINNED[0] = N03
_f, _t, _tw, _hoi = sel("nh\u1eadp kho 3 th\u00e1ng g\u1ea7n \u0111\u00e2y", ticket("nhap_kho", A3))
check("c nhap_kho 3th select", (_f, _t, _tw, _hoi) == ("2026-08-23", "2026-11-21", None, None), (_f, _t, _tw, _hoi))
_r = doi("nh\u1eadp kho 3 th\u00e1ng g\u1ea7n \u0111\u00e2y", ticket("nhap_kho", A3), date(2026, 11, 22), N03, "kho")
check("c nhap_kho 3th doi truc lich", _r == ("win", "2026-08-23", "2026-11-22", None, None), _r)
_f, _t, _tw, _hoi = sel("nh\u1eadp kho 2 tu\u1ea7n g\u1ea7n \u0111\u00e2y", ticket("nhap_kho", A2))
check("c nhap_kho 2t select", (_f, _t, _tw, _hoi) == ("2026-11-09", "2026-11-21", None, None), (_f, _t, _tw, _hoi))
_f, _t, _tw, _hoi = sel("t\u1ed3n kho 3 th\u00e1ng g\u1ea7n \u0111\u00e2y", ticket("ton_kho", A3))
check("c ton_kho 3th select", (_f, _t, _tw, _hoi) == ("2026-08-23", "2026-11-21", None, None), (_f, _t, _tw, _hoi))
_f, _t, _tw, _hoi = sel("h\u00e0ng \u0111ang v\u1ec1 3 th\u00e1ng g\u1ea7n \u0111\u00e2y", ticket("hang_dang_ve", A3))
check("c hang_dang_ve 3th select", (_f, _t, _tw, _hoi) == ("2026-08-23", "2026-11-21", None, None), (_f, _t, _tw, _hoi))
_r = doi("h\u00e0ng \u0111ang v\u1ec1 3 th\u00e1ng g\u1ea7n \u0111\u00e2y", ticket("hang_dang_ve", A3), date(2026, 11, 22), N03, "mua_hang")
check("c hang_dang_ve 3th doi truc lich", _r == ("win", "2026-08-23", "2026-11-22", None, None), _r)
_f, _t, _tw, _hoi = sel("h\u00e0ng \u0111ang v\u1ec1 2 tu\u1ea7n g\u1ea7n \u0111\u00e2y", ticket("hang_dang_ve", A2))
check("c hang_dang_ve 2t select", (_f, _t, _tw, _hoi) == ("2026-11-09", "2026-11-21", None, None), (_f, _t, _tw, _hoi))

# (d) Hour frame + 'hom qua' / 'yesterday' -> yesterday's time_window, no ask-back.
PINNED[0] = D10
check_win("d en", "output from 7 to 9 yesterday",
          ticket("san_luong", TR("from 7 to 9 yesterday", "7", "9")), D10, "san_xuat",
          "2026-11-20", "07:00", "09:00")
check_win("d 710", "s\u1ea3n l\u01b0\u1ee3ng 7.10-9.10 h\u00f4m qua",
          ticket("san_luong", TR("7.10-9.10 h\u00f4m qua", "7.10", "9.10")), D10, "san_xuat",
          "2026-11-20", "07:10", "09:10")
check_win("d T7", "s\u1ea3n l\u01b0\u1ee3ng T7-9h h\u00f4m qua",
          ticket("san_luong", TR("T7-9h h\u00f4m qua", "T7", "9h")), D10, "san_xuat",
          "2026-11-20", "07:00", "09:00")
check_win("d fullwidth", "s\u1ea3n l\u01b0\u1ee3ng \uff17\uff48\uff0d\uff19\uff48 h\u00f4m qua",
          ticket("san_luong", TR("\uff17\uff48\uff0d\uff19\uff48 h\u00f4m qua", "\uff17\uff48", "\uff19\uff48")), D10, "san_xuat",
          "2026-11-20", "07:00", "09:00")

# (e) A chain of >=3 hour marks asks back, never swallows a mark.
check_hoi("e 3moc", "s\u1ea3n l\u01b0\u1ee3ng 7h~9h~11h h\u00f4m qua",
          ticket("san_luong", TR("7h~9h~11h h\u00f4m qua", "7h", "9h")), D10, "san_xuat",
          "nhieu_moc_gio", "nhieu_moc_gio")
check_hoi("e 3moc-dash", "s\u1ea3n l\u01b0\u1ee3ng 7h-9h~11h h\u00f4m qua",
          ticket("san_luong", TR("7h-9h~11h h\u00f4m qua", "7h", "9h")), D10, "san_xuat",
          "nhieu_moc_gio", "nhieu_moc_gio")

# (f) Unaccented 'toi' before / after the frame reads both ends as PM.
check_win("f toi truoc", "s\u1ea3n l\u01b0\u1ee3ng toi 7h-9h hom qua",
          ticket("san_luong", TR("toi 7h-9h hom qua", "7h", "9h")), D10, "san_xuat",
          "2026-11-20", "19:00", "21:00")
check_win("f toi truoc span", "s\u1ea3n l\u01b0\u1ee3ng toi 7h-9h hom qua",
          ticket("san_luong", TR("toi 7h-9h hom qua", "toi 7h", "9h")), D10, "san_xuat",
          "2026-11-20", "19:00", "21:00")
check_win("f toi sau", "s\u1ea3n l\u01b0\u1ee3ng 7h-9h toi hom qua",
          ticket("san_luong", TR("7h-9h toi hom qua", "7h", "9h")), D10, "san_xuat",
          "2026-11-20", "19:00", "21:00")
# ung19 merge (S2): E972 (M3, GS E973) anchors the bare-digit start span
# against the one hour-range cluster, so this frame now resolves.
check_win("f toi sau span tran", "s\u1ea3n l\u01b0\u1ee3ng 7-9h toi hom qua",
          ticket("san_luong", TR("7-9h toi hom qua", "7", "9h")), D10, "san_xuat",
          "2026-11-20", "19:00", "21:00")
# Pronouns never shift the hours.
check_win("f dai tu cua toi", "s\u1ea3n l\u01b0\u1ee3ng c\u1ee7a t\u00f4i 7h-9h",
          ticket("san_luong", TR("7h-9h", "7h", "9h")), D10, "san_xuat",
          "2026-11-20", "07:00", "09:00")
check_win("f dai tu cua toi k dau", "s\u1ea3n l\u01b0\u1ee3ng c\u1ee7a toi 7h-9h hom qua",
          ticket("san_luong", TR("c\u1ee7a toi 7h-9h hom qua", "7h", "9h")), D10, "san_xuat",
          "2026-11-20", "07:00", "09:00")
check_win("f dai tu cho toi", "s\u1ea3n l\u01b0\u1ee3ng cho toi 7h-9h hom qua",
          ticket("san_luong", TR("cho toi 7h-9h hom qua", "7h", "9h")), D10, "san_xuat",
          "2026-11-20", "07:00", "09:00")
check_win("f dai tu cua toi sau", "s\u1ea3n l\u01b0\u1ee3ng 7h-9h cua toi hom qua",
          ticket("san_luong", TR("7h-9h cua toi hom qua", "7h", "9h")), D10, "san_xuat",
          "2026-11-20", "07:00", "09:00")
check_win("f dai tu toi muon", "s\u1ea3n l\u01b0\u1ee3ng t\u00f4i mu\u1ed1n xem 7h-9h h\u00f4m qua",
          ticket("san_luong", TR("7h-9h h\u00f4m qua", "7h", "9h")), D10, "san_xuat",
          "2026-11-20", "07:00", "09:00")

# (g) 27 currently-passing hour-frame sentences, byte-identical to base.
# Row: (name, now, question, frame, expected) with expected ('win', day,
# gio_tu, gio_den) or ('hoi', sel_hoi, doi_hoi). Korean is written as
# \u escapes per the repo rule (code/comments 100% English).
G08 = flat(kieu="trong_ngay", nguyen_van="7h toi den gio", vi_tri="nay", bat_dau="gio",
           gio_bat_dau_nguyen_van="7h toi", ket_thuc="bay_gio")
G = [
    ("g01", D10, "s\u1ea3n l\u01b0\u1ee3ng 7-9h h\u00f4m qua", TR("7-9h h\u00f4m qua", "7", "9h"),
     ("win", "2026-11-20", "07:00", "09:00")),
    ("g02", D10, "s\u1ea3n l\u01b0\u1ee3ng 7.10-9.10 h\u00f4m qua", TR("7.10-9.10 h\u00f4m qua", "7.10", "9.10"),
     ("win", "2026-11-20", "07:10", "09:10")),
    ("g03", D10, "s\u1ea3n l\u01b0\u1ee3ng \uff17\uff48\uff0d\uff19\uff48 h\u00f4m qua", TR("\uff17\uff48\uff0d\uff19\uff48 h\u00f4m qua", "\uff17\uff48", "\uff19\uff48"),
     ("win", "2026-11-20", "07:00", "09:00")),
    ("g04", D10, "s\u1ea3n l\u01b0\u1ee3ng 7h-9h h\u00f4m nay", TR("7h-9h h\u00f4m nay", "7h", "9h", vi="nay"),
     ("win", "2026-11-21", "07:00", "09:00")),
    ("g05", D10, "s\u1ea3n l\u01b0\u1ee3ng 7h-9h", TR("7h-9h", "7h", "9h", vi="nay"),
     ("win", "2026-11-21", "07:00", "09:00")),
    ("g06", D10, "s\u1ea3n l\u01b0\u1ee3ng t\u1eeb 19h04 \u0111\u1ebfn 20h04", TR("t\u1eeb 19h04 \u0111\u1ebfn 20h04", "19h04", "20h04", vi="nay"),
     ("win", "2026-11-21", "19:04", "20:04")),
    ("g07", D10, "s\u1ea3n l\u01b0\u1ee3ng 7 gio - 9 gio chieu hom qua",
     TR("7 gio - 9 gio chieu hom qua", "7 gio", "9 gio chieu"),
     ("win", "2026-11-20", "19:00", "21:00")),
    # g08 is checked separately below: select's time_window keeps the open
    # end 'bay_gio', while doi_moc resolves it to 21:30.
    ("g09", D10, "\uc624\ub298 \uc624\ud6c4 7\uc2dc~9\uc2dc",
     TR("\uc624\ub298 \uc624\ud6c4 7\uc2dc~9\uc2dc", "\uc624\ud6c4 7\uc2dc", "9\uc2dc", vi="nay"),
     ("hoi", "khung_dao", "khung_dao")),
    ("g10", D10, "\uc624\ud6c4 1\uc2dc\ubd80\ud130 4\uc2dc\uae4c\uc9c0",
     TR("\uc624\ud6c4 1\uc2dc\ubd80\ud130 4\uc2dc\uae4c\uc9c0", "\uc624\ud6c4 1\uc2dc", "4\uc2dc"),
     ("hoi", "khung_dao", "khung_dao")),
    ("g11", D10, "between 2 and 5 in the afternoon today",
     TR("between 2 and 5 in the afternoon today", "2", "5 in the afternoon", vi="nay"),
     ("hoi", "khong_ro", "kieu_la")),
    ("g12", D10, "6 ca 8 gi\u1edd t\u1ed1i nay", TR("6 ca 8 gi\u1edd t\u1ed1i nay", "6 gi\u1edd t\u1ed1i", "8 gi\u1edd t\u1ed1i", vi="nay"),
     ("hoi", "khong_ro", "kieu_la")),
    ("g13", D10, "s\u1ea3n l\u01b0\u1ee3ng 7h-9h h\u00f4m qua", TR("7h-9h h\u00f4m qua", "7h", "9h"),
     ("win", "2026-11-20", "07:00", "09:00")),
    ("g14", D10, "s\u1ea3n l\u01b0\u1ee3ng t\u1eeb 7h \u0111\u1ebfn 9h", TR("t\u1eeb 7h \u0111\u1ebfn 9h", "7h", "9h", vi="nay"),
     ("win", "2026-11-21", "07:00", "09:00")),
    ("g15", D10, "output from 7 to 9 yesterday", TR("from 7 to 9 yesterday", "7", "9"),
     ("win", "2026-11-20", "07:00", "09:00")),
    ("g16", D10, "s\u1ea3n l\u01b0\u1ee3ng 8h-10h h\u00f4m qua", TR("8h-10h h\u00f4m qua", "8h", "10h"),
     ("win", "2026-11-20", "08:00", "10:00")),
    ("g17", D10, "s\u1ea3n l\u01b0\u1ee3ng 18h-20h h\u00f4m qua", TR("18h-20h h\u00f4m qua", "18h", "20h"),
     ("win", "2026-11-20", "18:00", "20:00")),
    ("g18", D10, "s\u1ea3n l\u01b0\u1ee3ng 12h-13h h\u00f4m qua", TR("12h-13h h\u00f4m qua", "12h", "13h"),
     ("win", "2026-11-20", "12:00", "13:00")),
    ("g19", D10, "s\u1ea3n l\u01b0\u1ee3ng 7h30-9h30 h\u00f4m qua", TR("7h30-9h30 h\u00f4m qua", "7h30", "9h30"),
     ("win", "2026-11-20", "07:30", "09:30")),
    ("g20", D10, "s\u1ea3n l\u01b0\u1ee3ng 7:30-9:30 h\u00f4m qua", TR("7:30-9:30 h\u00f4m qua", "7:30", "9:30"),
     ("win", "2026-11-20", "07:30", "09:30")),
    ("g21", D10, "s\u1ea3n l\u01b0\u1ee3ng 9h-11h s\u00e1ng h\u00f4m qua", TR("9h-11h s\u00e1ng h\u00f4m qua", "9h", "11h"),
     ("win", "2026-11-20", "09:00", "11:00")),
    ("g22", D10, "s\u1ea3n l\u01b0\u1ee3ng c\u1ee7a t\u00f4i 7h-9h", TR("7h-9h", "7h", "9h", vi="nay"),
     ("win", "2026-11-21", "07:00", "09:00")),
    ("g23", D10, "s\u1ea3n l\u01b0\u1ee3ng 7h-9h c\u1ee7a t\u00f4i", TR("7h-9h c\u1ee7a t\u00f4i", "7h", "9h", vi="nay"),
     ("win", "2026-11-21", "07:00", "09:00")),
    ("g24", D10, "s\u1ea3n l\u01b0\u1ee3ng 7h~9h h\u00f4m qua", TR("7h~9h h\u00f4m qua", "7h", "9h"),
     ("win", "2026-11-20", "07:00", "09:00")),
    ("g25", D10, "s\u1ea3n l\u01b0\u1ee3ng t\u1ed1i 7h-9h h\u00f4m qua", TR("t\u1ed1i 7h-9h h\u00f4m qua", "7h", "9h"),
     ("win", "2026-11-20", "19:00", "21:00")),
    ("g26", D10, "s\u1ea3n l\u01b0\u1ee3ng 7h-9h t\u1ed1i nay", TR("7h-9h t\u1ed1i nay", "7h", "9h", vi="nay"),
     ("win", "2026-11-21", "19:00", "21:00")),
    ("g27", D10, "s\u1ea3n l\u01b0\u1ee3ng 22h-23h h\u00f4m qua", TR("22h-23h h\u00f4m qua", "22h", "23h"),
     ("win", "2026-11-20", "22:00", "23:00")),
]
# g08: '7h toi den gio' at 21:30 \u2014 select keeps the open end 'bay_gio'
# in the time_window; doi_moc resolves it to 21:30.
PINNED[0] = D2130
_f, _t, _tw, _hoi = sel("s\u1ea3n l\u01b0\u1ee3ng 7h toi den gio", ticket("san_luong", G08))
check("g08 select",
      (_f, _t, (_tw or {}).get("start"), (_tw or {}).get("end"), _hoi)
      == ("2026-11-21", "2026-11-21", "2026-11-21T19:00+07:00", "bay_gio", None),
      (_f, _t, _tw, _hoi))
_r = doi("s\u1ea3n l\u01b0\u1ee3ng 7h toi den gio", ticket("san_luong", G08), date(2026, 11, 21), D2130, "san_xuat")
check("g08 doi", _r == ("win", "2026-11-21", "2026-11-21", "19:00", "21:30"), _r)
for _name, _now, _q, _tg, _exp in G:
    PINNED[0] = _now
    _tk = ticket("san_luong", _tg)
    if _exp[0] == "win":
        check_win(_name, _q, _tk, _now, "san_xuat", _exp[1], _exp[2], _exp[3])
    else:
        check_hoi(_name, _q, _tk, _now, "san_xuat", _exp[1], _exp[2])

if fails:
    print("SAI %d/%d" % (fails, total))
else:
    print("DAT %d/%d" % (total, total))
# Real path (2): flat ticket -> to_legacy_obj -> kiem_khung -> doi_moc /
# reconcile, for the sentences whose bare spans the hieu_cau span gate
# still rejects (M3). Verbatim spans pass; bare spans are recorded with
# a NAMED skip ('cho M3 span'), never pinned as pass or fail.
PINNED[0] = D10
check_win("r-t7-verbatim", "s\u1ea3n l\u01b0\u1ee3ng T7-9h h\u00f4m qua",
          ticket("san_luong", TR("T7-9h h\u00f4m qua", "T7", "9h")),
          D10, "san_xuat", "2026-11-20", "07:00", "09:00")
check_win("r-toi-bare", "s\u1ea3n l\u01b0\u1ee3ng toi 7h-9h hom qua",
          ticket("san_luong", TR("toi 7h-9h hom qua", "7h", "9h")),
          D10, "san_xuat", "2026-11-20", "19:00", "21:00")
check_win("r-toi-accent", "s\u1ea3n l\u01b0\u1ee3ng t\u1ed1i 7h-9h h\u00f4m qua",
          ticket("san_luong", TR("t\u1ed1i 7h-9h h\u00f4m qua", "7h", "9h")),
          D10, "san_xuat", "2026-11-20", "19:00", "21:00")
check_win("r-toi-accent-after", "s\u1ea3n l\u01b0\u1ee3ng 7h-9h t\u1ed1i nay",
          ticket("san_luong", TR("7h-9h t\u1ed1i nay", "7h", "9h", vi="nay")),
          D10, "san_xuat", "2026-11-21", "19:00", "21:00")
check_skip("r-t7-bare", "cho M3 span", "s\u1ea3n l\u01b0\u1ee3ng T7-9h h\u00f4m qua",
           ticket("san_luong", TR("T7-9h h\u00f4m qua", "7", "9h")), D10, "san_xuat")
check_skip("r-7toi-bare", "cho M3 span", "s\u1ea3n l\u01b0\u1ee3ng 7-9h toi hom qua",
           ticket("san_luong", TR("7-9h toi hom qua", "7", "9h")), D10, "san_xuat")
check_skip("r-7toi-h", "cho M3 span", "s\u1ea3n l\u01b0\u1ee3ng 7-9h toi hom qua",
           ticket("san_luong", TR("7-9h toi hom qua", "7h", "9h")), D10, "san_xuat")
for _n, _t, _s in BO_QUA:
    print("BO QUA", _n, "[" + _t + "]", "->", _s)
print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
