# -*- coding: utf-8 -*-
"""Ticket adapter + spec-mode wiring + tools.yaml contract lint
(M3-DIEU-PHOI-0611, SCHEMA-TONG-0611 items 2-4 and LUAT-TOM-TAT items 1-3).

Expectations are written from the spec: a ticket is the flat field list of
SCHEMA-TONG-0611 section 2, and the legacy shape it must become is the
PR-SCHEMA select shape {loai_cau, tool, args, missing, phep_tinh, khung}.
The hand-written tickets below are new sentences, not copied fixtures.

Run: python tests/test_ticket_adapter.py (from the Backend directory).
"""
import copy
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(TESTS_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

fails = 0
cases = 0


def check(name, cond, extra=""):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)
    else:
        print("DUNG", name)


def ticket(**over):
    base = {
        "loai_cau": "du_lieu", "cong_cu": "", "chi_so": [], "y_dinh": "",
        "nha_may": "", "nha_may_nguyen_van": "",
        "thoi_gian": {"kieu": "khong_co", "nguyen_van": "", "don_vi": "",
                      "vi_tri": "", "so_nguyen_van": "", "ngay_nguyen_van": "",
                      "thang_nguyen_van": "", "nam_nguyen_van": "", "bat_dau": "",
                      "ket_thuc": "", "gio_bat_dau_nguyen_van": "",
                      "gio_ket_thuc_nguyen_van": "", "ca_nguyen_van": "",
                      "tu_nguyen_van": "", "den_nguyen_van": ""},
        "doi_tuong": [], "pham_vi": [], "chia_theo": [],
        "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
        "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
        "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
        "tham_chieu": "khong", "thieu": [],
        "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": [],
    }
    base.update(over)
    return base


from app.planner import ticket_adapter as ta  # noqa: E402

# ---------------------------------------------------------------- adapter
t1 = ticket(cong_cu="san_luong", nha_may="TMS", nha_may_nguyen_van="TMS",
            chi_so=["actual_production_qty"],
            doi_tuong=[{"loai": "line", "nguyen_van": "CA01"}],
            chia_theo=["line", "symptom"],
            sap_xep={"chieu": "giam", "so_luong_nguyen_van": "top 5"})
check("is_ticket", ta.is_ticket(t1))
check("legacy shape not a ticket", not ta.is_ticket(
    {"loai_cau": "du_lieu", "tool": "san_luong", "args": {}, "khung": {}}))
check("kind shape not a ticket", not ta.is_ticket({"kind": "data", "khung": {}}))
out1 = ta.to_legacy_obj(t1)
check("tool carried", out1.get("tool") == "san_luong", out1.get("tool"))
check("args factory", (out1.get("args") or {}).get("factory") == "TMS", out1.get("args"))
check("args line from object", (out1.get("args") or {}).get("line") == "CA01", out1.get("args"))
check("group_by filtered to the tool", (out1.get("args") or {}).get("group_by") == ["line"],
      out1.get("args"))
check("args top parsed", (out1.get("args") or {}).get("top") == 5, out1.get("args"))
check("frame chi_so", (out1.get("khung") or {}).get("chi_so") == ["actual_production_qty"])
check("frame sap_xep", ((out1.get("khung") or {}).get("sap_xep") or {}).get("chieu") == "giam")

t2 = ticket(cong_cu="nhap_kho",
            pham_vi=[{"khoa": "loai_nhap", "gia_tri": "mua", "nguyen_van": "nhập mua"}],
            tham_chieu="ket_qua_tren_man")
out2 = ta.to_legacy_obj(t2)
check("frame scope kept", ((out2.get("khung") or {}).get("pham_vi") or {}).get(
    "loai_nhap", {}).get("gia_tri") == "mua", out2.get("khung"))
check("tham_chieu mapped", (out2.get("khung") or {}).get("tham_chieu_cau_truoc") is True)

t3 = ticket(cong_cu="loi", phep_tinh={"loai": "tong", "muc_tieu_nguyen_van": "80%"},
            nguong={"che_do": "ra_lenh", "nguyen_van": ["dưới 80%"]})
out3 = ta.to_legacy_obj(t3)
check("phep_tinh target parsed", (out3.get("phep_tinh") or {}).get("muc_tieu") == 80.0,
      out3.get("phep_tinh"))
check("threshold frame", ((out3.get("khung") or {}).get("lenh_nguong") or {}).get(
    "nguong", [{}])[0].get("nguyen_van") == "dưới 80%", out3.get("khung"))

t4 = ticket(loai_cau="hoi_lai", thieu=["nha_may"])
out4 = ta.to_legacy_obj(t4)
check("hoi_lai tool empty", out4.get("tool") is None)
check("missing factory from thieu", "factory" in (out4.get("missing") or []), out4.get("missing"))

t5 = ticket(loai_cau="khong_co_loai_nay")
check("unknown loai_cau passes through", ta.to_legacy_obj(t5) == t5)

t6 = ticket()
check("du_lieu without tool misses topic", "topic" in (ta.to_legacy_obj(t6).get("missing") or []))

# Mutation guard: dropping the tham_chieu branch must turn its check red.
_mut = copy.deepcopy(t2)
_mut["tham_chieu"] = "khong"
check("mutation: tham_chieu off loses the flag",
      (ta.to_legacy_obj(_mut).get("khung") or {}).get("tham_chieu_cau_truoc") is not True)

# ------------------------------------------------------- kiem_khung reads it
from app.planner import hieu_cau  # noqa: E402

_cau = "sản lượng tháng 9 của line CA01"
_tk = ticket(cong_cu="san_luong", chi_so=["actual_production_qty"],
             doi_tuong=[{"loai": "line", "nguyen_van": "CA01"}])
_tk["thoi_gian"]["kieu"] = "ky_lich"
_tk["thoi_gian"]["nguyen_van"] = "tháng 9"
_tk["thoi_gian"]["thang_nguyen_van"] = "tháng 9"
_kh = hieu_cau.kiem_khung(copy.deepcopy(_tk), _cau, {})
check("kiem_khung accepts a ticket", isinstance(_kh, dict), _kh)
check("kiem_khung frame metric", isinstance(_kh, dict)
      and "actual_production_qty" in (_kh.get("chi_so") or []), _kh)
check("kiem_khung hoi_lai ticket has no frame",
      hieu_cau.kiem_khung(ticket(loai_cau="hoi_lai"), "?", {}) is None)

# ------------------------------------------- nested time sub-frames rebuilt
# The legacy frame nests ngay/moc/tu/den sub-frames; the flat ticket
# cannot. The adapter must move the flat fields into the sub-frames, or
# hieu_cau drops the whole thoi_gian (bridge L0 0611: questions with a
# within-day start lost their time frame exactly this way).
def _tg_ticket(**tg_over):
    tk = ticket(cong_cu="san_luong", chi_so=["actual_production_qty"],
                doi_tuong=[{"loai": "line", "nguyen_van": "CA01"}])
    tk["thoi_gian"].update(tg_over)
    return tk


_o = ta.to_legacy_obj(_tg_ticket(kieu="trong_ngay", nguyen_van="từ sáng tới giờ",
                                 vi_tri="nay", bat_dau="dau_ca", ket_thuc="bay_gio"))
_ftg = (_o.get("khung") or {}).get("thoi_gian") or {}
check("trong_ngay ngay sub-frame", _ftg.get("ngay") == {"vi_tri": "nay"}
      and "vi_tri" not in _ftg, _ftg)
_o = ta.to_legacy_obj(_tg_ticket(kieu="tu_moc_den_nay",
                                 nguyen_van="từ tháng trước tới nay",
                                 don_vi="thang", vi_tri="truoc"))
_ftg = (_o.get("khung") or {}).get("thoi_gian") or {}
check("tu_moc moc sub-frame", (_ftg.get("moc") or {}).get("kieu") == "ky_lich"
      and (_ftg.get("moc") or {}).get("don_vi") == "thang"
      and "don_vi" not in _ftg, _ftg)
_o = ta.to_legacy_obj(_tg_ticket(kieu="khoang", nguyen_van="từ 3/11 đến 9/11",
                                 tu_nguyen_van="3/11", den_nguyen_van="9/11"))
_ftg = (_o.get("khung") or {}).get("thoi_gian") or {}
check("khoang tu/den sub-frames",
      (_ftg.get("tu") or {}).get("ngay_nguyen_van") == "3/11"
      and (_ftg.get("den") or {}).get("ngay_nguyen_van") == "9/11"
      and "tu_nguyen_van" not in _ftg, _ftg)
_kh2 = hieu_cau.kiem_khung(_tg_ticket(kieu="trong_ngay",
                                      nguyen_van="từ sáng tới giờ", vi_tri="nay",
                                      bat_dau="dau_ca", ket_thuc="bay_gio"),
                           "sản lượng từ sáng tới giờ của line CA01", {})
check("kiem_khung keeps trong_ngay thoi_gian",
      isinstance(_kh2, dict)
      and (_kh2.get("thoi_gian") or {}).get("kieu") == "trong_ngay", _kh2)
_kh3 = hieu_cau.kiem_khung(_tg_ticket(kieu="khoang", nguyen_van="từ 3/11 đến 9/11",
                                      tu_nguyen_van="3/11", den_nguyen_van="9/11"),
                           "sản lượng từ 3/11 đến 9/11 của line CA01", {})
check("kiem_khung keeps khoang thoi_gian",
      isinstance(_kh3, dict)
      and (_kh3.get("thoi_gian") or {}).get("kieu") == "khoang", _kh3)

# ------------------------------------------------------------------- wiring
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.select_schema import build_single_kind_schema  # noqa: E402
from app.planner.ticket_schema import build_ticket_schema, describe_ticket_format  # noqa: E402

_env = dict(os.environ)
try:
    os.environ["LLM_PROVIDER"] = "claude"
    os.environ.pop("PROMPT_BUILD", None)
    check("legacy format is the single-kind schema",
          ts._select_response_format().get("json_schema", {}).get("schema")
          == build_single_kind_schema())
    os.environ["PROMPT_BUILD"] = "spec"
    _fmt = ts._select_response_format()
    check("spec format is the ticket schema",
          _fmt.get("json_schema", {}).get("schema") == build_ticket_schema(),
          _fmt.get("json_schema", {}).get("name"))
    _legacy_msgs = ts._build_messages("san luong hom nay?", {}, "vi")
    _spec_msgs = ts._select_messages("san luong hom nay?", {}, "vi")
    check("spec messages append the generated format description",
          _spec_msgs[0]["content"].startswith(_legacy_msgs[0]["content"])
          and describe_ticket_format() in _spec_msgs[0]["content"],
          len(_spec_msgs[0]["content"]) - len(_legacy_msgs[0]["content"]))
    os.environ.pop("PROMPT_BUILD", None)
    check("legacy messages carry no ticket description",
          describe_ticket_format() not in ts._select_messages(
              "san luong hom nay?", {}, "vi")[0]["content"])
finally:
    os.environ.clear()
    os.environ.update(_env)

# ------------------------------------------------------------- tools lint
# LUAT-TOM-TAT item 3: tool-contract extra descriptions are English, with
# no forced all-caps words and no em-dash choice lists (the two root texts
# named by the supervisor are the regression cases this lint must catch).
import re as _re  # noqa: E402

import yaml as _yaml  # noqa: E402

_CAPS_OK = {"IQC", "PQC", "OQC", "ETA", "PDF", "MES", "OEE", "PO"}
_tools_doc = _yaml.safe_load(open(os.path.join(
    BACKEND_DIR, "app", "config", "tools.yaml"), encoding="utf-8"))
_bad = []
for _t in _tools_doc.get("tools") or []:
    for _k, _v in ((_t.get("extra") or {}).items()):
        _text = str(_v)
        for _w in _re.findall(r"[A-Za-z]{4,}", _text):
            if _w.isupper() and _w not in _CAPS_OK:
                _bad.append("%s.%s caps %s" % (_t.get("name"), _k, _w))
        if "\u2014" in _text or "hoi nguyen nhan" in _text or "nguoi dung" in _text:
            _bad.append("%s.%s not english: %s" % (_t.get("name"), _k, _text[:40]))
check("tools.yaml extras are english without forced caps", not _bad, _bad)

print("TONG: %d kiem, %d sai" % (cases, fails))
print("DAT" if fails == 0 else "HONG")
sys.exit(1 if fails else 0)

