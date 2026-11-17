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
from app.planner.query_builder import QueryBuilder as _QueryBuilder  # noqa: E402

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
# GS E158-D-V2: adapter keeps all dimensions; unsupported ones reported downstream.
check("group_by keeps all ticket dimensions", (out1.get("args") or {}).get("group_by") == ["line", "symptom"],
      out1.get("args"))
check("args top parsed", (out1.get("args") or {}).get("top") == 5, out1.get("args"))
# GS E158-D-V2 downstream: the kept [line, symptom] reaches QueryBuilder,
# which reports the unsupported dimension instead of silently dropping it.
_qb = _QueryBuilder()
check("downstream diagnose reports unsupported dimension",
      _qb.diagnose("production", ["statistic"], ["line", "symptom"],
                    ["actual_production_qty"]) == ["dimension"])
check("downstream diagnose accepts supported dimension",
      _qb.diagnose("production", ["statistic"], ["line"],
                    ["actual_production_qty"]) == [])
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

# Every thieu value of the ticket must reach the legacy missing list: an unmapped
# value is dropped silently and the validator's clarify branches never see it.
t4b = ticket(loai_cau="hoi_lai", thieu=["doi_tuong"])
check("missing doi_tuong from thieu", "doi_tuong" in (ta.to_legacy_obj(t4b).get("missing") or []),
      ta.to_legacy_obj(t4b).get("missing"))
t4c = ticket(loai_cau="hoi_lai", thieu=["chu_de"])
check("missing topic from thieu chu_de", "topic" in (ta.to_legacy_obj(t4c).get("missing") or []),
      ta.to_legacy_obj(t4c).get("missing"))
from app.planner import ticket_schema as _tsch  # noqa: E402
_thieu_enum = set(_tsch.ticket_enums().get("thieu") or [])
check("every thieu enum value is mapped", _thieu_enum <= set(ta._THIEU_TO_MISSING),
      str(sorted(_thieu_enum - set(ta._THIEU_TO_MISSING))))

t5 = ticket(loai_cau="khong_co_loai_nay")
check("unknown loai_cau passes through", ta.to_legacy_obj(t5) == t5)

t6 = ticket()
check("du_lieu without tool misses topic", "topic" in (ta.to_legacy_obj(t6).get("missing") or []))

# Mutation guard: dropping the tham_chieu branch must turn its check red.
_mut = copy.deepcopy(t2)
_mut["tham_chieu"] = "khong"
check("mutation: tham_chieu off loses the flag",
      (ta.to_legacy_obj(_mut).get("khung") or {}).get("tham_chieu_cau_truoc") is not True)

# --------------------------------- kiem_khung reads the converted legacy obj
# Conversion happens ONCE at the caller (tool_selector.goi_tool_select);
# kiem_khung itself only validates the legacy shape (REVIEW-GS-1 item 8).
from app.planner import hieu_cau  # noqa: E402

_cau = "sản lượng tháng 9 của line CA01"
_tk = ticket(cong_cu="san_luong", chi_so=["actual_production_qty"],
             doi_tuong=[{"loai": "line", "nguyen_van": "CA01"}])
_tk["thoi_gian"]["kieu"] = "ky_lich"
_tk["thoi_gian"]["nguyen_van"] = "tháng 9"
_tk["thoi_gian"]["thang_nguyen_van"] = "tháng 9"
_kh = hieu_cau.kiem_khung(ta.to_legacy_obj(copy.deepcopy(_tk)), _cau, {})
check("kiem_khung accepts a ticket", isinstance(_kh, dict), _kh)
check("kiem_khung frame metric", isinstance(_kh, dict)
      and "actual_production_qty" in (_kh.get("chi_so") or []), _kh)
check("kiem_khung hoi_lai ticket has no frame",
      hieu_cau.kiem_khung(ta.to_legacy_obj(ticket(loai_cau="hoi_lai")), "?", {}) is None)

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
_kh2 = hieu_cau.kiem_khung(
    ta.to_legacy_obj(_tg_ticket(kieu="trong_ngay", nguyen_van="từ sáng tới giờ",
                                vi_tri="nay", bat_dau="dau_ca", ket_thuc="bay_gio")),
    "sản lượng từ sáng tới giờ của line CA01", {})
check("kiem_khung keeps trong_ngay thoi_gian",
      isinstance(_kh2, dict)
      and (_kh2.get("thoi_gian") or {}).get("kieu") == "trong_ngay", _kh2)
_kh3 = hieu_cau.kiem_khung(
    ta.to_legacy_obj(_tg_ticket(kieu="khoang", nguyen_van="từ 3/11 đến 9/11",
                                tu_nguyen_van="3/11", den_nguyen_van="9/11")),
    "sản lượng từ 3/11 đến 9/11 của line CA01", {})
check("kiem_khung keeps khoang thoi_gian",
      isinstance(_kh3, dict)
      and (_kh3.get("thoi_gian") or {}).get("kieu") == "khoang", _kh3)

# --------------------------- M3G-DIEU-PHOI-2: per-kind rebuild + parsed spans
# REVIEW-GS-1 items 1-3, 6: every time kind is rebuilt into ONLY the fields
# it owns; khoang endpoints and the tu_moc start point are parsed by the
# existing time engine from their own verbatim, never guessed from digits.
def _ftg(tk):
    return (ta.to_legacy_obj(tk).get("khung") or {}).get("thoi_gian") or {}


_f = _ftg(_tg_ticket(kieu="khoang", nguyen_van="từ tuần trước đến tuần này",
                     tu_nguyen_van="tuần trước", den_nguyen_van="tuần này"))
check("khoang relative endpoints become ky_lich",
      (_f.get("tu") or {}).get("kieu") == "ky_lich"
      and (_f.get("tu") or {}).get("don_vi") == "tuan"
      and (_f.get("tu") or {}).get("vi_tri") == "truoc"
      and (_f.get("den") or {}).get("kieu") == "ky_lich"
      and (_f.get("den") or {}).get("vi_tri") == "nay", _f)
_f = _ftg(_tg_ticket(kieu="khoang", nguyen_van="từ hôm qua đến hôm nay",
                     tu_nguyen_van="hôm qua", den_nguyen_van="hôm nay"))
check("khoang day endpoints become ky_lich ngay",
      (_f.get("tu") or {}).get("don_vi") == "ngay"
      and (_f.get("tu") or {}).get("vi_tri") == "truoc"
      and (_f.get("den") or {}).get("vi_tri") == "nay", _f)
_f = _ftg(_tg_ticket(kieu="khoang", nguyen_van="từ tháng 9 đến tháng 10",
                     tu_nguyen_van="tháng 9", den_nguyen_van="tháng 10"))
check("khoang named months become ngay_ten thang",
      (_f.get("tu") or {}).get("kieu") == "ngay_ten"
      and (_f.get("tu") or {}).get("thang_nguyen_van") == "tháng 9"
      and (_f.get("den") or {}).get("thang_nguyen_van") == "tháng 10", _f)
_f = _ftg(_tg_ticket(kieu="khoang", nguyen_van="từ quý 3 đến quý 4",
                     tu_nguyen_van="quý 3", den_nguyen_van="quý 4"))
check("khoang named quarter is not fabricated", "tu" not in _f and "den" not in _f, _f)
_f = _ftg(_tg_ticket(kieu="khoang", nguyen_van="từ đầu quý đến nay",
                     tu_nguyen_van="đầu quý", den_nguyen_van="hôm nay"))
check("khoang unreadable endpoint is left out, the other is kept",
      "tu" not in _f and (_f.get("den") or {}).get("kieu") == "ky_lich", _f)
_f = _ftg(_tg_ticket(kieu="tu_moc_den_nay", nguyen_van="từ tháng 9 đến nay",
                     thang_nguyen_van="tháng 9"))
check("tu_moc named-date moc carries its own verbatim",
      (_f.get("moc") or {}).get("kieu") == "ngay_ten"
      and (_f.get("moc") or {}).get("nguyen_van") == "tháng 9"
      and (_f.get("moc") or {}).get("thang_nguyen_van") == "tháng 9", _f)
_f = _ftg(_tg_ticket(kieu="tu_moc_den_nay", nguyen_van="từ đầu năm tới nay"))
check("tu_moc without descriptor fields builds no moc", "moc" not in _f, _f)
_f = _ftg(_tg_ticket(kieu="trong_ngay", nguyen_van="từ đầu ca tới giờ",
                     vi_tri="nay", bat_dau="dau_ca", ket_thuc="bay_gio",
                     tu_nguyen_van="3/11", den_nguyen_van="5/11", don_vi="tuan"))
check("trong_ngay drops fields of other kinds",
      _f.get("ngay") == {"vi_tri": "nay"} and _f.get("bat_dau") == "dau_ca"
      and "tu_nguyen_van" not in _f and "den_nguyen_van" not in _f
      and "don_vi" not in _f and "vi_tri" not in _f, _f)
_kh4 = hieu_cau.kiem_khung(
    ta.to_legacy_obj(_tg_ticket(kieu="trong_ngay", nguyen_van="từ 7 giờ tới giờ",
                                vi_tri="nay", bat_dau="gio", ket_thuc="bay_gio",
                                gio_bat_dau_nguyen_van="7 giờ", tu_nguyen_van="3/11")),
    "sản lượng từ 7 giờ tới giờ của line CA01", {})
check("kiem_khung keeps trong_ngay despite stray ticket fields",
      isinstance(_kh4, dict) and (_kh4.get("thoi_gian") or {}).get("kieu") == "trong_ngay", _kh4)
_f = _ftg(_tg_ticket(kieu="ca", nguyen_van="ca 2 hôm nay", vi_tri="nay",
                     ca_nguyen_van="ca 2", don_vi="tuan"))
check("ca keeps ca_nguyen_van and ngay, drops don_vi",
      _f.get("ca_nguyen_van") == "ca 2" and _f.get("ngay") == {"vi_tri": "nay"}
      and "don_vi" not in _f, _f)
_f = _ftg(_tg_ticket(kieu="ky_lich", nguyen_van="tháng trước", don_vi="thang",
                     vi_tri="truoc", bat_dau="dau_ca"))
check("ky_lich drops bat_dau", _f.get("don_vi") == "thang" and "bat_dau" not in _f, _f)
_f = _ftg(_tg_ticket(kieu="gan_day", nguyen_van="3 ngày qua", don_vi="ngay",
                     so_nguyen_van="3 ngày qua", thang_nguyen_van="tháng 9"))
check("gan_day keeps so_nguyen_van, drops thang_nguyen_van",
      _f.get("so_nguyen_van") == "3 ngày qua" and "thang_nguyen_van" not in _f, _f)
_f = _ftg(_tg_ticket(kieu="ngay_ten", nguyen_van="tháng 9",
                     thang_nguyen_van="tháng 9", don_vi="thang"))
check("ngay_ten drops don_vi", _f.get("thang_nguyen_van") == "tháng 9" and "don_vi" not in _f, _f)
_f = _ftg(_tg_ticket(kieu="khong_co", nguyen_van="", don_vi="thang"))
check("khong_co carries no descriptor fields", "don_vi" not in _f, _f)

# REVIEW-GS-1 item 6: ticket-only destinations go all the way to args.
_tt = ticket(cong_cu="truy_vet", nha_may="TMS",
             doi_tuong=[{"loai": "serial", "nguyen_van": "SN1"}],
             pham_vi=[{"khoa": "huong_truy_vet", "gia_tri": "xuoi", "nguyen_van": "xuôi"},
                      {"khoa": "cung_lo", "gia_tri": "co", "nguyen_van": "cùng lô"}])
_ot = ta.to_legacy_obj(_tt)
check("serial object goes to the code arg", (_ot.get("args") or {}).get("code") == "SN1", _ot.get("args"))
check("trace scope goes to huong/cung_lo args",
      (_ot.get("args") or {}).get("huong") == "xuoi"
      and (_ot.get("args") or {}).get("cung_lo") == "co", _ot.get("args"))
check("trace scope stays out of the frame",
      "huong_truy_vet" not in ((_ot.get("khung") or {}).get("pham_vi") or {}), _ot.get("khung"))
_tn = ticket(cong_cu="truy_vet", doi_tuong=[{"loai": "nhan", "nguyen_van": "LB7"}])
check("nhan object goes to the code arg",
      (ta.to_legacy_obj(_tn).get("args") or {}).get("code") == "LB7")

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
    # KHOAN-B16 B5: the format description goes only to channels that
    # cannot enforce the schema. Claude enforces it, so its first call
    # carries no description; Groq and the Claude retry after a 400 do.
    check("claude spec messages carry no format description (schema enforced)",
          describe_ticket_format() not in _spec_msgs[0]["content"])
    check("claude spec retry after a 400 carries the format description",
          describe_ticket_format() in ts._select_messages(
              "san luong hom nay?", {}, "vi", schema_rejected=True)[0]["content"])
    os.environ["LLM_PROVIDER"] = "groq"
    _groq_msgs = ts._select_messages("san luong hom nay?", {}, "vi")
    check("groq spec messages append the generated format description",
          describe_ticket_format() in _groq_msgs[0]["content"],
          len(_groq_msgs[0]["content"]) - len(_legacy_msgs[0]["content"]))
    os.environ.pop("PROMPT_BUILD", None)
    check("legacy messages carry no ticket description",
          describe_ticket_format() not in ts._select_messages(
              "san luong hom nay?", {}, "vi")[0]["content"])
finally:
    os.environ.clear()
    os.environ.update(_env)

# --------------------------------- M3G-VONG-1: morning start + chart view
# A morning-only start of an intraday frame is the shift start, in every
# spelling the model uses for it; an explicit clock hour stays an hour.
_f = _ftg(_tg_ticket(kieu="trong_ngay", nguyen_van="từ sáng tới giờ",
                     vi_tri="nay", bat_dau="gio", ket_thuc="bay_gio",
                     gio_bat_dau_nguyen_van="sáng"))
check("morning hour-word start becomes dau_ca",
      _f.get("bat_dau") == "dau_ca" and "gio_bat_dau_nguyen_van" not in _f, _f)
_f = _ftg(_tg_ticket(kieu="trong_ngay", nguyen_van="từ sáng tới giờ",
                     vi_tri="nay", bat_dau="dau_ngay_lam_viec", ket_thuc="bay_gio"))
check("morning phrase with workday start becomes dau_ca",
      _f.get("bat_dau") == "dau_ca", _f)
_f = _ftg(_tg_ticket(kieu="trong_ngay", nguyen_van="sáng giờ",
                     vi_tri="nay", bat_dau="", ket_thuc="bay_gio"))
check("morning phrase with empty start becomes dau_ca",
      _f.get("bat_dau") == "dau_ca", _f)
_f = _ftg(_tg_ticket(kieu="trong_ngay", nguyen_van="từ 8 giờ sáng tới giờ",
                     vi_tri="nay", bat_dau="gio", ket_thuc="bay_gio",
                     gio_bat_dau_nguyen_van="8 giờ sáng"))
check("explicit morning hour keeps gio start",
      _f.get("bat_dau") == "gio" and _f.get("gio_bat_dau_nguyen_van") == "8 giờ sáng", _f)
_f = _ftg(_tg_ticket(kieu="trong_ngay", nguyen_van="từ chiều tới giờ",
                     vi_tri="nay", bat_dau="dau_ngay_lam_viec", ket_thuc="bay_gio"))
check("afternoon phrase keeps its start", _f.get("bat_dau") == "dau_ngay_lam_viec", _f)
_f = _ftg(_tg_ticket(kieu="trong_ngay", nguyen_van="hôm nay",
                     vi_tri="nay", bat_dau="", ket_thuc="bay_gio"))
# GS E105: nguyen_van 'hom nay' is itself the today basis, so the adapter
# completing the frame with the workday start is correct; the old pin
# (empty start kept) predates that ruling (S2-approved pin update, V5).
check("plain today fills the workday start (GS E105)",
      _f.get("bat_dau") == "dau_ngay_lam_viec", _f)
_kh4 = hieu_cau.kiem_khung(
    ta.to_legacy_obj(_tg_ticket(kieu="trong_ngay", nguyen_van="sáng giờ",
                                 vi_tri="nay", bat_dau="", ket_thuc="bay_gio")),
    "sáng giờ sản lượng của line CA01 thế nào", {})
check("kiem_khung keeps the canonicalized morning frame",
      isinstance(_kh4, dict)
      and (_kh4.get("thoi_gian") or {}).get("bat_dau") == "dau_ca", _kh4)

# A ticket that only asks for a chart of the result on screen is a result
# view, not a missing topic; a ticket naming its own tool stays du_lieu /
# hoi_lai exactly as the model classified it.
_tc = ticket(loai_cau="hoi_lai", thieu=["chu_de"],
             hien_thi={"ten_ma": "", "bieu_do": "bar", "an_cot": []})
_oc = ta.to_legacy_obj(_tc)
check("chart-only ticket becomes result view",
      _oc.get("loai_cau") == "ve_ket_qua" and not _oc.get("missing"), _oc)
check("chart-only ticket references the screen result",
      (_oc.get("khung") or {}).get("tham_chieu_cau_truoc") is True
      and ((_oc.get("khung") or {}).get("hien_thi") or {}).get("bieu_do") == "bar", _oc)
_tc2 = ticket(loai_cau="hoi_lai", thieu=["chu_de"], cong_cu="san_luong",
              hien_thi={"ten_ma": "", "bieu_do": "bar", "an_cot": []})
check("chart ticket naming a tool keeps model kind",
      ta.to_legacy_obj(_tc2).get("loai_cau") == "hoi_lai")
_tc3 = ticket(loai_cau="hoi_lai", thieu=["doi_tuong"],
              hien_thi={"ten_ma": "", "bieu_do": "bar", "an_cot": []})
check("chart ticket missing an object keeps model kind",
      ta.to_legacy_obj(_tc3).get("loai_cau") == "hoi_lai")

# The selector reads the model's raw answer through _extract_json before
# the adapter ever sees it. A ticket's top-level thoi_gian is the ticket's
# own field (SCHEMA-TONG-0611), so the legacy stray-field lift must not
# move it into a khung the adapter never reads: after extraction the
# ticket must still carry its time frame at the top level, and the
# converted legacy khung must carry it too.
import json as _json  # noqa: E402

_raw = ts._extract_json(_json.dumps(_tg_ticket(
    kieu="trong_ngay", nguyen_van="từ sáng tới giờ", vi_tri="nay",
    bat_dau="dau_ngay_lam_viec", ket_thuc="bay_gio")))
check("extracted ticket keeps its top-level time frame",
      isinstance(_raw, dict)
      and (_raw.get("thoi_gian") or {}).get("kieu") == "trong_ngay"
      and "khung" not in _raw, _raw)
check("extracted ticket still converts with its time frame",
      ta.is_ticket(_raw)
      and ((ta.to_legacy_obj(_raw).get("khung") or {}).get("thoi_gian") or {}).get("bat_dau") == "dau_ca")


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

# ------------------------------------- E45 (e): unreadable config is an error
# An unreadable or empty tools/ontology config stops the conversion with a
# clear error instead of converting against {} (which silently drops args,
# scope and time frame); the selector turns it into the busy reply.
import asyncio  # noqa: E402

from app.ai import groq_keys as _gk  # noqa: E402


def _raises_config_error(fn):
    try:
        fn()
    except ta.TicketConfigError:
        return True
    except Exception:  # noqa: BLE001 - any other error is a wrong failure
        return False
    return False


_orig_doc = ts._doc


def _doc_boom():
    raise OSError("tools.yaml missing")


ts._doc = _doc_boom
check("tools config unreadable raises TicketConfigError", _raises_config_error(ta._tools_doc))
check("ticket conversion stops on unreadable tools config",
      _raises_config_error(lambda: ta.to_legacy_obj(ticket(cong_cu="san_luong"))))
ts._doc = lambda: {}
check("empty tools config raises TicketConfigError", _raises_config_error(ta._tools_doc))
ts._doc = _orig_doc
check("readable tools config still loads", isinstance(ta._tools_doc(), dict) and ta._tools_doc())

_orig_onto = ta._ontology_doc
_orig_keys = (_gk.has_keys, _gk.chat_async)


def _onto_boom():
    raise ta.TicketConfigError("ontology.yaml unreadable: test")


async def _fake_chat(payload, timeout):
    body = _json.dumps(ticket(cong_cu="san_luong", chi_so=["actual_production_qty"]))
    return {"choices": [{"message": {"content": body}, "finish_reason": "stop"}]}


ta._ontology_doc = _onto_boom
_gk.has_keys = lambda: True
_gk.chat_async = _fake_chat
try:
    _kq = asyncio.run(ts.goi_tool_select("e45 config fault probe", {"factory_code": "FAC01", "history": []}))
finally:
    ta._ontology_doc = _orig_onto
    _gk.has_keys, _gk.chat_async = _orig_keys
check("selector reports cau_hinh_hong on a config fault", _kq.get("loi") == "cau_hinh_hong", _kq)
check("cau_hinh_hong is a busy code (busy reply, not an ask-back)", "cau_hinh_hong" in ts.BUSY_CODES)

print("TONG: %d kiem, %d sai" % (cases, fails))
print("DAT — 0 loi / %d ca" % cases if fails == 0 else "HONG — %d loi / %d ca" % (fails, cases))
sys.exit(1 if fails else 0)

