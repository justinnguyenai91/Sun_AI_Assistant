# -*- coding: utf-8 -*-
"""KHOAN-E312-APP-S3 (GS E312/E574): app.py reads meaning from ticket fields only.

A2: the unknown-factory guard runs after the selector and reads the checked
frame span (khung.nha_may_nguyen_van) / the ticket factoryCode fields; a
ticket that names no factory is not blocked even when the question text
names an unknown factory. Cases in vi / en / ko.
A4: _phep_tinh_cho_bang takes the spec only from plan["phep_tinh"]; no kind
is guessed from the raw question. cot / dong and bi_phu_dinh stay (P).
A6: _answer_from_rows_offline takes direction / metric from the checked
frame (khung.sap_xep.chieu / khung.chi_so); _chi_so_khong_la_tot no longer
scans the question. Threshold commands stay P (frame lenh_nguong carries
only threshold value spans, no metric key / comparison direction).

Every frame is built by the real conversion (ticket_adapter.to_legacy_obj +
hieu_cau.kiem_khung); no frame dict is written by hand. No LLM / MES / DB.
Run: python tests/test_e312_app_s3.py (from Backend).
"""
import os as _os_s3, sys as _sys_s3
_sys_s3.path.insert(0, _os_s3.path.dirname(_os_s3.path.abspath(__file__)))
import asyncio, copy, io, json, os, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-e312-s3", "RATE_LIMIT": "100000",
       "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
       "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
       "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "EXTERNAL_API_TOKEN": "tokE312-s3", "DATABASE_ENABLED": "false",
       "DATABASE_URL": "postgresql://e312:x@127.0.0.1:1/khong_co"}
os.environ.update(ENV)
import types as _types_s3
_stub = _types_s3.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: False
async def _nope_s3(*a, **k):
    raise RuntimeError("e312-s3: Groq must not be called")
_stub.chat_async = _nope_s3
_stub.chat_sync = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("e312-s3: Groq must not be called"))
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub
from app import app as appmod  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


def _tg(**kw):
    base = {"kieu": "khong_co", "nguyen_van": "", "don_vi": "", "vi_tri": "",
            "so_nguyen_van": "", "ngay_nguyen_van": "", "thang_nguyen_van": "",
            "nam_nguyen_van": "", "bat_dau": "", "ket_thuc": "",
            "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "",
            "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""}
    base.update(kw)
    return base


def _tk(**kw):
    base = {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["actual_production_qty"],
            "y_dinh": "", "nha_may": "", "nha_may_nguyen_van": "", "thoi_gian": _tg(),
            "doi_tuong": [], "pham_vi": [], "chia_theo": [],
            "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
            "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
            "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
            "tham_chieu": "khong", "thieu": [],
            "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}
    base.update(kw)
    return base


def _frame(ticket, cau):
    return kiem_khung(ta.to_legacy_obj(copy.deepcopy(ticket)), cau, {}) or {}


def _plan(ticket, cau):
    obj = ta.to_legacy_obj(copy.deepcopy(ticket))
    obj["khung"] = _frame(ticket, cau)
    return obj


# ---------------------------------------------------------------- A2
_fr = _frame(_tk(nha_may_nguyen_van="nha may ABC"), "san luong nha may ABC thang 9")
check("A2_frame_carries_span", _fr.get("nha_may_nguyen_van") == "nha may ABC", repr(_fr))
check("A2_vi_unknown_in_frame", appmod._unknown_factory_in_plan({"khung": _fr}) == "ABC")
_fr_en = _frame(_tk(nha_may_nguyen_van="factory XYZ"), "production of factory XYZ in september")
check("A2_en_unknown_in_frame", appmod._unknown_factory_in_plan({"khung": _fr_en}) == "XYZ", repr(_fr_en))
_fr_ko = _frame(_tk(nha_may_nguyen_van="\uacf5\uc7a5 XYZ"), "9\uc6d4 \uacf5\uc7a5 XYZ \uc0dd\uc0b0\ub7c9")
check("A2_ko_unknown_in_frame", appmod._unknown_factory_in_plan({"khung": _fr_ko}) == "XYZ", repr(_fr_ko))
_fr_ok = _frame(_tk(nha_may="TMS", nha_may_nguyen_van="nha may TMS"), "san luong nha may TMS thang 9")
check("A2_known_factory_passes", appmod._unknown_factory_in_plan({"khung": _fr_ok}) is None, repr(_fr_ok))
_fr_none = _frame(_tk(), "san luong nha may ABC thang 9")
check("A2_no_factory_in_ticket_not_blocked", appmod._unknown_factory_in_plan({"khung": _fr_none}) is None,
      repr(_fr_none))
check("A2_filters_unknown_code", appmod._unknown_factory_in_plan(
    {"khung": _fr_none, "filters": {"factoryCode": "ABC"}}) == "ABC")
check("A2_filters_known_code", appmod._unknown_factory_in_plan(
    {"khung": _fr_none, "filters": {"factoryCode": "TMS"}}) is None)
check("A2_args_unknown_code", appmod._unknown_factory_in_plan(
    {"khung": _fr_none, "args": {"factoryCode": "ABC"}}) == "ABC")
check("A2_no_plan", appmod._unknown_factory_in_plan(None) is None
      and appmod._unknown_factory_in_plan({}) is None)
_src = open(os.path.join(os.path.dirname(__file__), "..", "app", "app.py"), encoding="utf-8").read()
check("A2_guard_after_selector", _src.index("_unknown_factory_in_plan(tool_plan)")
      > _src.index("await _selector_turn()"))
check("A2_text_scan_only_when_selector_off", _src.count("_unknown_factory_in_text(user_input)") == 1
      and "None if _ts_guard.ENABLED else _unknown_factory_in_text(user_input)" in _src)

# ---------------------------------------------------------------- A4
ROWS_KY = [{"month": "2026-08", "actual_production_qty": 100},
           {"month": "2026-09", "actual_production_qty": 130}]
ROWS_LINE = [{"line": "L1", "actual_production_qty": 10},
             {"line": "L2", "actual_production_qty": 15}]
SRC_PT = {"from": "2026-08-01", "to": "2026-09-30", "factory": "TMS"}


def _pt(ticket, cau, rows):
    plan = _plan(ticket, cau)
    return asyncio.run(appmod._phep_tinh_cho_bang(plan, cau, rows, SRC_PT, "vi", False))


_kq = _pt(_tk(phep_tinh={"loai": "chenh_ky", "muc_tieu_nguyen_van": ""}), "bang nay the nao", ROWS_KY)
check("A4_field_kind_on_period_table", bool(_kq) and _kq.get("loai") == "chenh_ky"
      and not _kq.get("khong_tinh_duoc"), repr(_kq))
_kq = _pt(_tk(), "tong san luong la bao nhieu", ROWS_LINE)
check("A4_no_field_no_guess", _kq is None, repr(_kq))
_kq = _pt(_tk(phep_tinh={"loai": "tong", "muc_tieu_nguyen_van": ""}),
          "chenh lech giua cac line la bao nhieu", ROWS_LINE)
check("A4_field_wins_over_wording", bool(_kq) and _kq.get("loai") == "tong"
      and not _kq.get("khong_tinh_duoc")
      and abs((_kq.get("ket_qua") or [{}])[0].get("gia_tri", 0) - 25) < 1e-9, repr(_kq))
_kq = _pt(_tk(phep_tinh={"loai": "chenh_ky", "muc_tieu_nguyen_van": ""}), "tong la bao nhieu", ROWS_LINE)
check("A4_period_kind_on_line_table_dropped", _kq is None, repr(_kq))
_kq = _pt(_tk(phep_tinh={"loai": "khac", "muc_tieu_nguyen_van": ""}),
          "giam bao nhieu so voi ky truoc", ROWS_KY)
check("A4_khac_not_upgraded_by_wording", _kq is None or _kq.get("loai") != "chenh_ky", repr(_kq))
_plan_mt = _plan(_tk(phep_tinh={"loai": "tong", "muc_tieu_nguyen_van": "200"}), "tong san luong muc tieu 200")
check("A4_target_from_field", (_plan_mt.get("phep_tinh") or {}).get("muc_tieu") == 200.0,
      repr(_plan_mt.get("phep_tinh")))

# ---------------------------------------------------------------- A6
ROWS_OFF = [{"line": "L1", "actual_production_qty": 10},
            {"line": "L2", "actual_production_qty": 30},
            {"line": "L3", "actual_production_qty": 20}]
_fr_giam = _frame(_tk(sap_xep={"chieu": "giam", "so_luong_nguyen_van": "top 1"}), "top 1 line san luong")
check("A6_frame_carries_sort", (_fr_giam.get("sap_xep") or {}).get("chieu") == "giam", repr(_fr_giam))
_ans = appmod._answer_from_rows_offline("cho xem bang nay", ROWS_OFF, "vi", khung=_fr_giam)
check("A6_frame_desc_picks_highest", bool(_ans) and "L2" in _ans, repr(_ans))
_fr_tang = _frame(_tk(sap_xep={"chieu": "tang", "so_luong_nguyen_van": "thap nhat"}), "line nao thap nhat")
_ans = appmod._answer_from_rows_offline("cho xem bang nay", ROWS_OFF, "vi", khung=_fr_tang)
check("A6_frame_asc_picks_lowest", bool(_ans) and "L1" in _ans, repr((_fr_tang, _ans)))
_ans = appmod._answer_from_rows_offline("cho xem bang nay", ROWS_OFF, "vi", khung={})
check("A6_no_frame_no_direction_no_answer", _ans is None, repr(_ans))
ROWS_TWO = [{"line": "L1", "rate": 99, "actual_production_qty": 5},
            {"line": "L2", "rate": 1, "actual_production_qty": 50}]
_ans = appmod._answer_from_rows_offline("cho xem bang nay", ROWS_TWO, "vi", khung=_fr_giam)
check("A6_frame_metric_wins", bool(_ans) and "L2" in _ans and "actual_production_qty" in _ans, repr(_ans))
check("A6_bad_metric_by_column", appmod._chi_so_khong_la_tot("ng_qty", khung={}) is True
      and appmod._chi_so_khong_la_tot("loi_qty", khung={}) is True)
check("A6_question_words_do_not_flip", appmod._chi_so_khong_la_tot(
    "actual_production_qty", "loi hong dung may defect error") is False)
check("A6_frame_good_metric_stays_good", appmod._chi_so_khong_la_tot(
    "actual_production_qty", khung=_fr_giam) is False)

print("E312-APP-S3: %d ca, SAI %d" % (CA[0], len(LOI)))
if LOI:
    print("LOI:", LOI)
    sys.exit(1)
print("DAT")
