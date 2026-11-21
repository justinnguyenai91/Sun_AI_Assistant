# -*- coding: utf-8 -*-
"""KHOAN-NHOM-0811 group 1 (harvest): C1 bare-number dates, B2 new-day
session factory, C2 chart default (covered by test_chart_default.py), and
the danh_muc catalogue tool + guard.

All fixtures are hand-written for this test: a small fake KG, hand-made
questions and frames. No sentence or figure comes from the real chat
fixture. Run: python tests/test_khoan_nhom1.py (from Backend).
Last line "DAT — 0 loi / N ca".
"""
import asyncio
import io
import os
import sys
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import danh_muc_service as dms  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import context_manager as cm  # noqa: E402
from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import kieu_thoi_gian as kt  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

ERRORS = []
COUNT = [0]


def check(name, ok, detail=""):
    COUNT[0] += 1
    if not ok:
        ERRORS.append(name)
        print("SAI %s %s" % (name, detail))


def run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------- 1a: C1 bare numbers
check("C1 parse bare day", kt._parse_truong(23, "ngay") == {"ngay": 23}, kt._parse_truong(23, "ngay"))
check("C1 parse bare month", kt._parse_truong(9, "thang") == {"thang": 9}, kt._parse_truong(9, "thang"))
check("C1 parse bare year", kt._parse_truong(2026, "nam") == {"nam": 2026}, kt._parse_truong(2026, "nam"))
check("C1 parse integral float", kt._parse_truong(23.0, "ngay") == {"ngay": 23}, kt._parse_truong(23.0, "ngay"))
check("C1 parse fractional float rejected", kt._parse_truong(23.5, "ngay") == {}, kt._parse_truong(23.5, "ngay"))
check("C1 parse bool rejected", kt._parse_truong(True, "ngay") == {}, kt._parse_truong(True, "ngay"))
check("C1 parse out-of-range day rejected", kt._parse_truong(32, "ngay") == {}, kt._parse_truong(32, "ngay"))
check("C1 parse no role rejected", kt._parse_truong(23, None) == {}, kt._parse_truong(23, None))

_HN = date(2026, 10, 21)
check("C1 range bare numbers 23/9", kt._ngay_ten_range(
    {"kieu": "ngay_ten", "ngay_nguyen_van": 23, "thang_nguyen_van": 9}, _HN, False) == (date(2026, 9, 23), date(2026, 9, 23)))
check("C1 range 9/23 read month/day", kt._ngay_ten_range(
    {"kieu": "ngay_ten", "nguyen_van": "9/23"}, _HN, False) == (date(2026, 9, 23), date(2026, 9, 23)))
check("C1 range 23/9 stays day/month", kt._ngay_ten_range(
    {"kieu": "ngay_ten", "nguyen_van": "23/9"}, _HN, False) == (date(2026, 9, 23), date(2026, 9, 23)))
check("C1 range 9/10 ambiguous stays day/month", kt._ngay_ten_range(
    {"kieu": "ngay_ten", "nguyen_van": "9/10"}, _HN, False) == (date(2026, 10, 9), date(2026, 10, 9)))
check("C1 range invalid 31/2 is None", kt._ngay_ten_range(
    {"kieu": "ngay_ten", "ngay_nguyen_van": 31, "thang_nguyen_van": 2}, _HN, False) is None)

_k = hc.kiem_khung_thoi_gian({"kieu": "ngay_ten", "nguyen_van": "23/9", "ngay_nguyen_van": 23, "thang_nguyen_van": 9},
                             "San luong ngay 23/9 la bao nhieu")
check("C1 frame keeps bare numbers typed in the question",
      isinstance(_k, dict) and _k.get("ngay_nguyen_van") == 23 and _k.get("thang_nguyen_van") == 9, _k)
_k2 = hc.kiem_khung_thoi_gian({"kieu": "ngay_ten", "nguyen_van": "23/9", "ngay_nguyen_van": 24, "thang_nguyen_van": 9},
                              "San luong ngay 23/9 la bao nhieu")
check("C1 frame drops a bare number not typed in the question",
      isinstance(_k2, dict) and _k2.get("ngay_nguyen_van") != 24, _k2)

# ---------------------------------------------------------------- 1a2: C1 ticket chain (digit-string date fields)
# The full ticket chain keeps a named-date frame whose month arrives as a
# digit string after "/" ("23/9"); a digit string absent from the question
# still drops the frame.
def _chuoi_kiem(ngay, thang, cau):
    llm = {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["plan_qty"],
           "nha_may": "DJVN", "nha_may_nguyen_van": "DJVN",
           "thoi_gian": {"kieu": "ngay_ten", "nguyen_van": "23/9",
                         "ngay_nguyen_van": ngay, "thang_nguyen_van": thang,
                         "nam_nguyen_van": ""},
           "doi_tuong": [{"loai": "bo_phan", "nguyen_van": "bo phan ASS"}]}
    from app.planner import ticket_adapter, hieu_cau
    out = hieu_cau.kiem_khung(ticket_adapter.to_legacy_obj(llm), cau, {})
    return (out or {}).get("thoi_gian")


_CAU_239 = "ket qua san xuat cua 23/9 bo phan ASS nha may DJVN"
_tg = _chuoi_kiem("23", "9", _CAU_239)
check("C1 chain keeps ngay_ten frame for digit-string 23/9",
      bool(_tg) and _tg.get("ngay_nguyen_van") == "23" and _tg.get("thang_nguyen_van") == "9", _tg)
# GS E721: unresolvable day/month -> khong_ro
check("C1 chain returns khong_ro when the day digit is absent from the question",
      _chuoi_kiem("25", "9", _CAU_239) == {"kieu": "khong_ro", "nguyen_van": "23/9"},
      _chuoi_kiem("25", "9", _CAU_239))
check("C1 chain returns khong_ro when the month digit is absent from the question",
      _chuoi_kiem("23", "7", _CAU_239) == {"kieu": "khong_ro", "nguyen_van": "23/9"},
      _chuoi_kiem("23", "7", _CAU_239))

# ---------------------------------------------------------------- 1b: B2 new VN day
check("B2 _ngay_vn UTC-naive 16:30 stays same VN day", cm._ngay_vn("2026-09-18T16:30:00") == date(2026, 9, 18), cm._ngay_vn("2026-09-18T16:30:00"))
check("B2 _ngay_vn UTC-naive 17:30 is next VN day", cm._ngay_vn("2026-09-18T17:30:00") == date(2026, 9, 19), cm._ngay_vn("2026-09-18T17:30:00"))
check("B2 _ngay_vn aware +07 keeps its date", cm._ngay_vn(datetime(2026, 9, 18, 23, 0, tzinfo=gio_vn.VN)) == date(2026, 9, 18))
check("B2 _ngay_vn garbage is None", cm._ngay_vn("khong phai gio") is None and cm._ngay_vn(None) is None)

_today_vn = gio_vn.hom_nay()
_yesterday_noon_vn_as_utc = datetime(_today_vn.year, _today_vn.month, _today_vn.day) - timedelta(hours=19)  # yesterday 12:00 VN = 05:00 UTC
_ctx_old = {"factory_code": "TMS", "last_entity": "production", "nguong_gia_dinh": {"ap_dung": True},
            "updated_at": _yesterday_noon_vn_as_utc.isoformat()}
_dropped = cm._drop_if_stale(dict(_ctx_old))
check("B2 new day drops factory and topic, keeps only the threshold",
      _dropped == {"nguong_gia_dinh": {"ap_dung": True}}, _dropped)
_ctx_fresh = {"factory_code": "TMS", "last_entity": "production",
              "updated_at": (datetime.utcnow() - timedelta(hours=1)).isoformat()}
check("B2 fresh same-day context is kept whole", cm._drop_if_stale(dict(_ctx_fresh)) == _ctx_fresh, cm._drop_if_stale(dict(_ctx_fresh)))

check("B2 bo_sung fills a missing factory", cm.bo_sung_nha_may_phien({}, "DJVN") == {"factory_code": "DJVN"})
check("B2 bo_sung never overwrites", cm.bo_sung_nha_may_phien({"factory_code": "TMS"}, "DJVN") == {"factory_code": "TMS"})
check("B2 bo_sung with no session factory fills nothing", cm.bo_sung_nha_may_phien({}, None) == {} and cm.bo_sung_nha_may_phien({}, "") == {})
check("B2 bo_sung None ctx gives empty", cm.bo_sung_nha_may_phien(None, "TMS") == {})

# ------------------------------------------------- V3: window keeps the session's own turns
# NT09-B012 regression (bisect BIS1): B2 also filtered recent_turns to the
# real VN today, which emptied the selector window for any conversation
# whose turns are dated another day; a bare follow-up then lost the turn it
# confirmed. Fake DB rows dated 30 days before today must still come back.
import contextlib as _ctxlib


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class _FakeDB:
    def __init__(self, rows):
        self._rows = rows

    async def execute(self, _q):
        return _FakeResult(self._rows)


_old_day = datetime.combine(gio_vn.hom_nay() - timedelta(days=30), datetime.min.time()) + timedelta(hours=3)
_fake_rows = [
    ("assistant", "table", "req-9", "data", "production", {"factory": "DJVN1"}, 7, {}, _old_day),
    ("user", "output of the other factory please", "req-9", None, None, None, None, None, _old_day),
]


@_ctxlib.asynccontextmanager
async def _fake_session():
    yield _FakeDB(_fake_rows)


_orig_gds = cm.get_db_session
cm.get_db_session = _fake_session
try:
    _turns = run(cm.ContextManager().recent_turns("sess-v3", None, limit=3))
finally:
    cm.get_db_session = _orig_gds
check("V3 recent_turns keeps turns dated another VN day",
      len(_turns) == 1 and _turns[0].get("question") == "output of the other factory please"
      and (_turns[0].get("answer") or {}).get("entity") == "production", _turns)

# ---------------------------------------------------------------- 1d: danh_muc service on a fake KG
def _node(ntype, code, name):
    return {"node_type": ntype, "node_id": code, "code": code, "name": name, "state": "RUNNING", "aliases": []}


def _edge(parent, child):
    return {"rel": "chua", "src_type": parent["node_type"], "src_id": parent["node_id"],
            "dst_type": child["node_type"], "dst_id": child["node_id"]}


_LA = _node("line", "LA01", "Line Alpha")
_LB = _node("line", "LB01", "Line Beta")
_PA = _node("process", "PAL", "Assembly Alpha")
_S1 = _node("work_station", "SA1", "Dong Goi")
_S2 = _node("work_station", "SA2", "Kiem Tra")
_S3 = _node("work_station", "SB1", "Dong Goi")
_M1 = _node("equipment_id", "ALP-001-0001", "May Han Mot")
_INDEX = {"factory": "TMS", "version": 1,
          "nodes": [_LA, _LB, _PA, _S1, _S2, _S3, _M1],
          "edges": [_edge(_LA, _PA), _edge(_PA, _S1), _edge(_PA, _S2), _edge(_LB, _S3), _edge(_S1, _M1)]}


async def _loader(factory):
    return _INDEX


# E312/E300: the plan carries khung.doi_tuong in the real ticket form
# ([{"loai": ..., "nguyen_van": ...}]); the question text stays in the
# plan but the service never reads it. objs=None means an empty frame.
def _dm(text, factory="TMS", args=None, objs=None):
    return run(dms.chay({"filters": {"factoryCode": factory}, "args": args or {}, "text": text, "locale": "vi",
                         "khung": {"doi_tuong": objs or []}},
                        index_loader=_loader))


def _dm_raises(text, factory="TMS", objs=None):
    try:
        _dm(text, factory, objs=objs)
    except dms.DmClarify as e:
        return e
    return None


_r = _dm("tram Dong Goi thuoc line nao", objs=[{"loai": "tram", "nguyen_van": "Dong Goi"}])
check("DM same-name stations grouped by their lines",
      all(x in _r["chat_text"] for x in ("SA1", "LA01", "SB1", "LB01")) and len(_r["rows"]) == 2, _r["chat_text"])
_r = _dm("tram Kiem Tra thuoc line nao", objs=[{"loai": "tram", "nguyen_van": "Kiem Tra"}])
check("DM single station -> its line", "SA2" in _r["chat_text"] and "LA01" in _r["chat_text"] and len(_r["rows"]) == 1, _r["chat_text"])
_r = _dm("line LA01 co nhung tram nao", objs=[{"loai": "line", "nguyen_van": "LA01"}])
check("DM line -> its stations", {x["code"] for x in _r["rows"]} == {"SA1", "SA2"}, _r["rows"])
_r = _dm("may May Han Mot dat o tram nao", objs=[{"loai": "may", "nguyen_van": "May Han Mot"}])
check("DM machine -> its station and line", "SA1" in _r["chat_text"] and "LA01" in _r["chat_text"], _r["chat_text"])
_r = _dm("nhà máy có mấy line")
check("DM no node -> factory lines", {x["code"] for x in _r["rows"] if x.get("kind") == "line"} == {"LA01", "LB01"}, _r["rows"])
_e = _dm_raises("tram Tram Khong Co thuoc line nao", objs=[{"loai": "tram", "nguyen_van": "Tram Khong Co"}])
check("DM unknown named station -> clarify not_found", _e is not None and _e.reason == "node_not_found", _e)
_e = _dm_raises("tram Dong Goi thuoc line nao", factory="", objs=[{"loai": "tram", "nguyen_van": "Dong Goi"}])
check("DM no factory -> clarify missing_factory", _e is not None and _e.reason == "missing_factory", _e)

# ---------------------------------------------------------------- 1d: guard in reconcile_with_text
_NO_TG = {"kieu": "khong_co", "nguyen_van": ""}


def _plan(tool, chi=None, follow=False, objs=None):
    return {"kind": "data", "tool": tool, "entity": "catalogue" if tool == "danh_muc" else "production",
            "args": {"factory": "TMS"},
            "khung": {"thoi_gian": _NO_TG, "chi_so": chi or [], "doi_tuong": objs or [],
                      "tham_chieu_cau_truoc": follow}}


# GS E243 1B.5, guard removed per KHOAN-DANHMUC-GUARD: a metric in the frame does not rewrite the LLM's danh_muc tool.
check("DM guard metric keeps danh_muc", ts.reconcile_with_text(
    _plan("danh_muc", chi=["actual_production_qty"]), "san luong theo line", {}).get("tool") == "danh_muc")
_r = ts.reconcile_with_text(_plan("danh_muc"), "san luong hom nay theo line", {})
# GS E243 1B.5, guard removed per KHOAN-DANHMUC-GUARD: a period in the text does not rewrite the LLM's danh_muc tool, and no period is written into a catalogue turn's args.
check("DM guard period keeps danh_muc without from/to", _r.get("tool") == "danh_muc" and "from" not in _r.get("args", {}) and "to" not in _r.get("args", {}), _r)
_r = ts.reconcile_with_text(
    _plan("danh_muc", follow=True), "con theo line thi sao",
    {"factory_code": "TMS", "last_entity": "production", "last_time_from": "2026-09-18", "last_time_to": "2026-09-18"})
# GS E243 1B.5, guard removed per KHOAN-DANHMUC-GUARD: a bare follow-up of a production table does not rewrite the LLM's danh_muc tool, and no period is inherited into a catalogue turn's args.
check("DM guard production follow-up keeps danh_muc without from/to", _r.get("tool") == "danh_muc" and "from" not in _r.get("args", {}) and "to" not in _r.get("args", {}), _r)
check("DM guard genuine catalogue stays", ts.reconcile_with_text(
    _plan("danh_muc"), "tram Dong Goi thuoc line nao", {}).get("tool") == "danh_muc")
check("DM guard follow-up naming a station stays", ts.reconcile_with_text(
    _plan("danh_muc", follow=True, objs=[{"nguyen_van": "tram Dong Goi", "loai": "tram"}]), "tram Dong Goi thi sao",
    {"factory_code": "TMS", "last_entity": "production", "last_time_from": "2026-09-18", "last_time_to": "2026-09-18"}).get("tool") == "danh_muc")

_dm_tool = ts.tool_by_name("danh_muc")
check("DM tool registered with the catalogue grouping (E151)", _dm_tool is not None and list(_dm_tool.get("group_by") or []) == ["line", "work_station", "equipment"], _dm_tool)
check("DM contract states quantity and period boundary",
      _dm_tool is not None and "quantity" in _dm_tool["contract"] and "period" in _dm_tool["contract"], _dm_tool)
# E69 ceiling is 9000 + 450 for the added danh_muc contract (GS E83) + 100 for the V8 tool-choice boundaries (GS E85) = 9550, + 50 granted by GS E88 (V14) so the restored contract wording keeps its full meaning = 9600, + 10 granted by GS E89 (V15) so the restored wording (doc block 9605) fits without cutting meaning = 9610, not the raw block size.
# GS E101 (KHOAN-B9-NHOM5-V2): ceiling 9610 + 170 = 9780 for the ton_kho / nhap_kho boundary sentences only.
# GS E207 (KHOAN-412 V4, approved fingerprint 5b1b495875b4): 9854 = this block with the truy_vet serial-contract sentence.
# GS E838: van tay 2fdbf504d03c (cay dot13): DM contract block 9854 -> exactly 10164 (exact size measured on this tree, no range; E942 +2).
check("DM contract block is 10163 chars (GS E838, GS E957)", len(ts.tool_contract_block()) == 10163, len(ts.tool_contract_block()))

n, fails = COUNT[0], len(ERRORS)
print(("DAT — 0 loi / %d ca" % n) if not fails else ("HONG — %d loi / %d ca" % (fails, n)))
sys.exit(1 if fails else 0)

