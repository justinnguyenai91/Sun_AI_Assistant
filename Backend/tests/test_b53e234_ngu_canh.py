# -*- coding: utf-8 -*-
"""B53e234 — giu ngu canh hoi thoai: "may do" (e2), doi chieu sau khi doi nha may (e3), giu tieng Anh "why?" (e4).

A. locale_detect.effective_locale(locale_truoc): "why?" / "ok?" / "Hi" giu ngon ngu luot truoc; khong co / la -> nhu cu;
   cau ro ngon ngu (co dau, tieng Han, >= 3 tu tieng Anh) van theo cau.
B. chi_ra_top.doi_tuong_top: cung luat tra_loi / tra_loi_chi_so; hoa, NaN, 0 dong, hai nha may, may tren 2 line, ma la.
C. app._thay_tham_chieu: may/line do/nay/ay, that/this machine|line, khong dau, viet hoa; loai khong khop, khong top,
   "do" dung mot minh, "may đo" (co dau), top hong.
D. app._top_sau_luot_du_lieu: top moi thang; top cu chi giu khi luot loc dung ma; doi chu de / nha may -> xoa.
E. tool_selector: reconcile buoc 1c (ma may tu cau) + to_semantic_plan -> equipmentCode (bo loc dong) dau-cuoi;
   ma LLM tu bia khong loc; 2 ma -> khong doan; bang khong co chieu may -> khong dat.
F. hoi_sau_plan dung line cua may top (H10.4); khong top / top khong line / khac nha may / cau khong nhac ma -> hoi line.
G. ep_doi_chieu (H07.4): ep khi chac; chieu khong cho phep / da co / khong last_entity / cau hoi ve bang / co ma /
   dang loc line / plan data -> giu nguyen.
H. Qua /analyze (Groq / planner / Redis gia): chuoi H10 (top -> "may do" -> hoi sau khong hoi line -> doi chu de xoa
   top), H08 "why?" giu en, H07.4 ep chieu; Redis tat / Redis loi -> nhu cu.

Chay:  python tests/test_b53e234_ngu_canh.py   (tu thu muc Backend). Khong goi Groq / MES / Redis / DB that.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import copy
import io
import json
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b53e234"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokB53e234-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b53e234:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import chi_ra_top as crt  # noqa: E402
from app.planner import hieu_cau as _hc  # noqa: E402

_TOOL = {"production": "san_luong", "loss_time": "dung_may", "defect": "loi", "oee": "oee"}


def _khung(cau, chi_so, chieu=None, nguyen_van=None, entity="production"):
    # Frame as the LLM would fill it for this question, validated by kiem_khung (E574).
    khung = {"loai_cau": "data"}
    if chi_so:
        khung["chi_so"] = list(chi_so)
    if chieu:
        khung["sap_xep"] = {"chieu": chieu, "nguyen_van": nguyen_van}
    return _hc.kiem_khung({"kind": "data", "tool": _TOOL.get(entity, "san_luong"), "args": {},
                           "khung": khung}, cau, {}) or {}


def _spec(mod, cau, chi_so, chieu, nguyen_van, entity="production", group_by=None):
    plan = {"khung": _khung(cau, chi_so, chieu, nguyen_van, entity)}
    if group_by:
        plan["args"] = {"group_by": list(group_by)}
    return mod.nhan_dien_tu_phieu(plan, entity)
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.locale_detect import effective_locale  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ============================================================================ A. locale
def phan_a():
    ca = [
        # (cau, giao dien, locale_truoc, mong doi)
        ("why?", "en", "en", "en"),
        ("why?", "en", None, "vi"),            # khong co luot truoc -> nhu cu (giao dien en ha ve vi)
        ("why?", "vi", "en", "en"),
        ("ok?", "en", "en", "en"),
        ("ok?", "vi", "vi", "vi"),
        ("Hi", "en", "en", "en"),
        ("Hi", "en", "vi", "vi"),
        ("Hi", "vi", None, "vi"),
        ("WHY?", "en", "EN", "en"),             # viet hoa
        ("why?", "en", "fr", "vi"),            # locale_truoc la -> bo qua
        ("why?", "en", "", "vi"),
        ("why?", "ko", "ko", "ko"),
        ("tại sao?", "en", "en", "vi"),         # co dau -> theo cau
        ("sản lượng line CA01 why?", "en", "en", "vi"),  # hon hop Viet-Anh: co dau -> vi
        ("what is the production by line", "vi", "vi", "en"),  # cau tieng Anh ro -> en du luot truoc vi
        ("왜?", "en", "en", "ko"),
    ]
    for cau, gd, lt, mong in ca:
        got = effective_locale(cau, gd, lt)
        check("A %r gd=%s truoc=%r -> %s (duoc %s)" % (cau, gd, lt, mong, got), got == mong)
    # khong truyen tham so -> y het truoc
    for cau, gd in (("why?", "en"), ("Hi", "vi"), ("TMS line 2", "ko"), ("show me the output by line", "vi")):
        check("A khong tham so %r" % cau, effective_locale(cau, gd) == effective_locale(cau, gd, None))


# ============================================================================ B. doi_tuong_top
LOSS = [
    {"equipment": "TMS-022-0001", "equipment_name": "Ep A", "line": "MO01", "loss_minutes": 1841.2, "loss_count": 12},
    {"equipment": "TMS-024-0001", "equipment_name": "Ep B", "line": "CA01", "loss_minutes": 900.0, "loss_count": 20},
    {"equipment": "TMS-030-0001", "equipment_name": "Ep C", "line": "?", "loss_minutes": 10.0, "loss_count": 1},
]
SP_MAY = {"kind": "equipment", "order": "desc", "metric": "loss_minutes", "entity": "loss_time"}


def phan_b():
    top = crt.doi_tuong_top(SP_MAY, copy.deepcopy(LOSS))
    check("B1 may dung lau nhat (%s)" % top, top == {"loai": "equipment", "ma": "TMS-022-0001", "line": "MO01"})
    # cung ma voi cau tra loi
    txt = crt.tra_loi_chi_so(SP_MAY, copy.deepcopy(LOSS), "vi")
    check("B1 cung doi tuong voi cau tra loi", "TMS-022-0001" in txt)
    sp_lan = dict(SP_MAY, metric="loss_count")
    check("B2 dung nhieu lan nhat -> TMS-024-0001", (crt.doi_tuong_top(sp_lan, LOSS) or {}).get("ma") == "TMS-024-0001")
    hoa = [dict(LOSS[0]), dict(LOSS[1], loss_minutes=1841.2)]
    check("B3 hoa -> None", crt.doi_tuong_top(SP_MAY, hoa) is None)
    check("B4 0 dong -> None", crt.doi_tuong_top(SP_MAY, []) is None)
    check("B4 rows khong phai list -> None", crt.doi_tuong_top(SP_MAY, None) is None)
    nan = [dict(LOSS[0], loss_minutes=float("nan")), LOSS[1]]
    check("B5 NaN bo dong -> may con lai", (crt.doi_tuong_top(SP_MAY, nan) or {}).get("ma") == "TMS-024-0001")
    check("B5 toan NaN -> None", crt.doi_tuong_top(SP_MAY, [dict(LOSS[0], loss_minutes=None)]) is None)
    # may khong biet line ("?") -> khong co khoa line
    top = crt.doi_tuong_top(SP_MAY, [LOSS[2]])
    check("B6 line '?' -> khong co line (%s)" % top, top == {"loai": "equipment", "ma": "TMS-030-0001"})
    hai_line = [dict(LOSS[0], loss_minutes=1000), dict(LOSS[0], line="CA01", loss_minutes=900), LOSS[1]]
    top = crt.doi_tuong_top(SP_MAY, hai_line)
    check("B7 may tren 2 line -> khong chon line (%s)" % top, top and top["ma"] == "TMS-022-0001" and "line" not in top)
    # hai nha may tron: ma trung -> khoa gom nha may
    tron = [dict(LOSS[0], factoryCode="TMS", loss_minutes=100), dict(LOSS[0], factoryCode="DJVN", loss_minutes=200)]
    top = crt.doi_tuong_top(SP_MAY, tron)
    check("B8 hai nha may -> DJVN (%s)" % top, top and top.get("nha_may") == "DJVN" and top["ma"] == "TMS-022-0001")
    tron_hoa = [dict(LOSS[0], factoryCode="TMS"), dict(LOSS[0], factoryCode="DJVN")]
    check("B8 hai nha may hoa -> None", crt.doi_tuong_top(SP_MAY, tron_hoa) is None)
    check("B8 mot nha may co cot -> nha_may",
          (crt.doi_tuong_top(SP_MAY, [dict(LOSS[0], factoryCode="TMS")]) or {}).get("nha_may") == "TMS")
    # ma la (khoang trang / ky tu la) -> khong nho (se bi chen vao cau nguoi dung)
    check("B9 ma la -> None", crt.doi_tuong_top(SP_MAY, [dict(LOSS[0], equipment="TMS 022; DROP")]) is None)
    # line (tra_loi san luong) va OEE
    sp_line = _spec(crt, "line nào có sản lượng thực tế cao nhất?", ["actual_production_qty"], "giam", "cao nhất")
    rows_sl = [{"lineCode": "CA01", "totalActualQty": 100}, {"lineCode": "MO01", "totalActualQty": 300}]
    check("B10 line san luong cao nhat (%s)" % sp_line,
          crt.doi_tuong_top(sp_line, rows_sl) == {"loai": "line", "ma": "MO01"})
    rows_hoa = [{"lineCode": "CA01", "totalActualQty": 300}, {"lineCode": "MO01", "totalActualQty": 300}]
    check("B10 line hoa -> None", crt.doi_tuong_top(sp_line, rows_hoa) is None)
    sp_giam = _spec(crt, "line nào giảm sản lượng nhiều nhất?", ["variance_qty"], "giam", "nhiều nhất")
    rows_g = [{"lineCode": "CA01", "month": "2026-07", "totalActualQty": 100},
              {"lineCode": "CA01", "month": "2026-08", "totalActualQty": 10},
              {"lineCode": "MO01", "month": "2026-07", "totalActualQty": 100},
              {"lineCode": "MO01", "month": "2026-08", "totalActualQty": 90}]
    check("B11 giam nhieu nhat -> CA01",
          (crt.doi_tuong_top(sp_giam, rows_g, ky=("2026-07-01", "2026-08-31")) or {}).get("ma") == "CA01")
    check("B11 ky 1 thang (tra loi khong chi ra line) -> None",
          crt.doi_tuong_top(sp_giam, rows_g, ky=("2026-08-01", "2026-08-31")) is None)
    sp_oee = {"kind": "line", "order": "asc", "metric": "oee_pct", "entity": "oee"}
    check("B12 OEE thap nhat", (crt.doi_tuong_top(sp_oee, [{"line": "CA01", "oee_pct": 70},
                                                            {"line": "MO01", "oee_pct": 80}]) or {}).get("ma") == "CA01")
    check("B13 spec la -> None", crt.doi_tuong_top({"kind": "x"}, LOSS) is None and crt.doi_tuong_top(None, LOSS) is None)


# ============================================================================ C. thay tham chieu
TOP_MAY = {"loai": "equipment", "ma": "TMS-022-0001", "line": "MO01", "nha_may": "TMS"}
TOP_LINE = {"loai": "line", "ma": "MO01"}


def phan_c():
    t = appmod._thay_tham_chieu
    ca = [
        ("máy đó dừng bao nhiêu lần?", TOP_MAY, "máy TMS-022-0001 dừng bao nhiêu lần?"),
        ("tại sao máy đó dừng nhiều vậy?", TOP_MAY, "tại sao máy TMS-022-0001 dừng nhiều vậy?"),
        ("máy này thì sao", TOP_MAY, "máy TMS-022-0001 thì sao"),
        ("máy ấy dừng mấy lần", TOP_MAY, "máy TMS-022-0001 dừng mấy lần"),
        ("Máy Đó dừng bao nhiêu lần?", TOP_MAY, "Máy TMS-022-0001 dừng bao nhiêu lần?"),
        ("MÁY ĐÓ dừng bao nhiêu lần?", TOP_MAY, "MÁY TMS-022-0001 dừng bao nhiêu lần?"),
        ("thiết bị đó dừng bao lâu", TOP_MAY, "thiết bị TMS-022-0001 dừng bao lâu"),
        ("may do dung bao nhieu lan", TOP_MAY, "may TMS-022-0001 dung bao nhieu lan"),
        ("how many stops did that machine have?", TOP_MAY, "how many stops did machine TMS-022-0001 have?"),
        ("why did This Machine stop?", TOP_MAY, "why did Machine TMS-022-0001 stop?"),
        ("line đó lỗi gì?", TOP_LINE, "line MO01 lỗi gì?"),
        ("dây chuyền này sản lượng bao nhiêu", TOP_LINE, "line MO01 sản lượng bao nhiêu"),
        ("chuyền đó thì sao", TOP_LINE, "line MO01 thì sao"),
        ("line nay san luong bao nhieu", TOP_LINE, "line MO01 san luong bao nhieu"),
        ("what about that line?", TOP_LINE, "what about line MO01?"),
        # loai khong khop -> giu nguyen
        ("line đó lỗi gì?", TOP_MAY, "line đó lỗi gì?"),
        ("máy đó dừng bao nhiêu lần?", TOP_LINE, "máy đó dừng bao nhiêu lần?"),
        ("that machine?", TOP_LINE, "that machine?"),
        # khong top / top hong -> giu nguyen
        ("máy đó dừng bao nhiêu lần?", None, "máy đó dừng bao nhiêu lần?"),
        ("máy đó dừng bao nhiêu lần?", {"loai": "equipment", "ma": "a b"}, "máy đó dừng bao nhiêu lần?"),
        ("máy đó dừng bao nhiêu lần?", {"loai": "may", "ma": "X1"}, "máy đó dừng bao nhiêu lần?"),
        ("máy đó dừng bao nhiêu lần?", "TMS-022-0001", "máy đó dừng bao nhiêu lần?"),
        # "do" dung mot minh / khong theo sau danh tu -> khong phai tham chieu
        ("đó là máy nào?", TOP_MAY, "đó là máy nào?"),
        ("do đó dừng nhiều", TOP_MAY, "do đó dừng nhiều"),
        ("máy nào nhiều nhất?", TOP_MAY, "máy nào nhiều nhất?"),
        ("máy đóng gói dừng bao lâu", TOP_MAY, "máy đóng gói dừng bao lâu"),
        # cau co dau ma "may do" = "máy đo"? khong dau mot phan -> khong thay
        ("máy đo dừng bao lâu", TOP_MAY, "máy đo dừng bao lâu"),
        ("tháng này máy do dừng bao lâu", TOP_MAY, "tháng này máy do dừng bao lâu"),
        ("hom nay may chay tot", TOP_MAY, "hom nay may chay tot"),
        ("", TOP_MAY, ""),
    ]
    for cau, top, mong in ca:
        got = t(cau, top)
        check("C %r top=%s -> %r (duoc %r)" % (cau, (top or {}).get("ma") if isinstance(top, dict) else top, mong, got),
              got == mong)
    # NFD (go tu ban phim Mac) van nhan
    import unicodedata
    nfd = unicodedata.normalize("NFD", "máy đó dừng bao nhiêu lần?")
    check("C NFD -> thay", "TMS-022-0001" in t(nfd, TOP_MAY))
    check("C cau qua dai -> giu nguyen", t("máy đó " + "x" * 3000, TOP_MAY).startswith("máy đó"))
    check("C NBSP giua danh tu va chi thi -> thay", "TMS-022-0001" in t("máy\xa0đó dừng bao lâu", TOP_MAY))
    check("C ZWSP dinh lien -> khong chac, giu nguyen", t("máy​đó dừng", TOP_MAY) == "máy​đó dừng")
    import time
    dai = "máy " * 495 + "đó"
    t0 = time.time()
    out = t(dai, TOP_MAY)
    check("C ~2000 ky tu 'may may ...' chay nhanh (%.3fs)" % (time.time() - t0), time.time() - t0 < 1.0
          and out.endswith("máy TMS-022-0001"))


# ============================================================================ D. top sau luot du lieu
def phan_d():
    f = appmod._top_sau_luot_du_lieu
    moi = {"loai": "line", "ma": "CA01"}
    check("D1 top moi thang", f(TOP_MAY, moi, {}) == moi)
    check("D2 loc dung may top -> giu", f(TOP_MAY, None, {"factoryCode": "TMS", "equipmentCode": "tms-022-0001"}) == TOP_MAY)
    check("D3 loc may khac -> xoa", f(TOP_MAY, None, {"equipmentCode": "TMS-024-0001"}) is None)
    check("D4 doi chu de (khong loc) -> xoa", f(TOP_MAY, None, {"factoryCode": "TMS", "from": "2026-08-01"}) is None)
    check("D5 doi nha may -> xoa", f(TOP_MAY, None, {"factoryCode": "DJVN", "equipmentCode": "TMS-022-0001"}) is None)
    check("D6 line top + lineCode -> giu", f(TOP_LINE, None, {"lineCode": "MO01"}) == TOP_LINE)
    check("D6 line top + lineCodes 1 ma -> giu", f(TOP_LINE, None, {"lineCodes": ["mo01"]}) == TOP_LINE)
    check("D6 line top + 2 line -> xoa", f(TOP_LINE, None, {"lineCodes": ["MO01", "CA01"]}) is None)
    check("D7 khong top cu -> None", f(None, None, {"lineCode": "MO01"}) is None)
    check("D7 filters hong -> None", f(TOP_LINE, None, None) is None)
    check("D8 top moi hong -> khong luu rac", f(None, {"loai": "x", "ma": "?"}, {}) is None)


# ============================================================================ E. reconcile 1c + to_semantic_plan
def _rec(text, tool="dung_may", args=None, ctx=None):
    t = ts.tool_by_name(tool)
    plan = {"kind": "data", "tool": t["name"], "entity": t["entity"],
            "args": dict({"factory": "TMS", "group_by": ["equipment"] if tool == "dung_may" else ["line"]}, **(args or {}))}
    return ts.reconcile_with_text(plan, text, dict({"last_time_from": "2026-07-01", "last_time_to": "2026-08-31"},
                                                   **(ctx or {})))


def phan_e():
    p = _rec("máy TMS-022-0001 dừng bao nhiêu lần?")
    check("E1 ma may tu cau -> args.equipment (%s)" % p["args"], p["args"].get("equipment") == "TMS-022-0001")
    sp = ts.to_semantic_plan(p, "máy TMS-022-0001 dừng bao nhiêu lần?")
    check("E1 dau-cuoi: params.equipmentCode cho bo loc dong (%s)" % sp["params"],
          sp["params"].get("equipmentCode") == "TMS-022-0001")
    # loc that bang apply_scope_filters
    from app.planner.scope_filters import apply_scope_filters
    rows = apply_scope_filters(copy.deepcopy(LOSS), dict(sp["params"]))
    check("E1 bo loc dong con dung 1 may (%s)" % [r.get("equipment") for r in rows],
          [r.get("equipment") for r in rows] == ["TMS-022-0001"])
    p = _rec("how many stops did machine tms-022-0001 have?")
    check("E2 tieng Anh + viet thuong -> UPPER", p["args"].get("equipment") == "TMS-022-0001")
    p = _rec("máy TMS-022-0001 và máy TMS-024-0001 dừng bao lâu")
    check("E3 hai ma may -> khong doan (%s)" % p["args"], "equipment" not in p["args"])
    p = _rec("sản lượng máy TMS-022-0001", tool="san_luong")
    check("E4 bang khong co chieu may -> khong dat", "equipment" not in p["args"])
    # LLM tu bia ma khong co trong cau: args giu (hanh vi cu) nhung KHONG thanh bo loc dong
    p = _rec("dừng máy theo máy", args={"equipment": "TMS-999-0001"})
    sp = ts.to_semantic_plan(p, "dừng máy theo máy")
    check("E5 ma LLM bia -> khong equipmentCode (%s)" % sp["params"], "equipmentCode" not in sp["params"])
    sp = ts.to_semantic_plan(p, "máy TMS-999-00012 dừng")
    check("E5 ma la tien to cua ma dai hon -> khong loc", "equipmentCode" not in sp["params"])
    p = _rec("thời gian dừng máy theo máy")
    check("E6 khong ma -> khong equipment", "equipment" not in p["args"])


# ============================================================================ F. hoi_sau_plan + top
def phan_f():
    ctx = {"factory_code": "TMS", "last_time_from": "2026-07-01", "last_time_to": "2026-08-31",
           "doi_tuong_top": TOP_MAY}
    p = ts.hoi_sau_plan("tại sao máy TMS-022-0001 dừng nhiều vậy?", ctx)
    check("F1 dung line cua may top (%s)" % p, p and p["args"].get("line") == "MO01" and not p.get("missing"))
    p = ts.hoi_sau_plan("tại sao máy TMS-022-0001 dừng nhiều vậy?", dict(ctx, doi_tuong_top=None))
    check("F2 khong top -> hoi line (%s)" % p, p and p.get("missing") == ["line"])
    p = ts.hoi_sau_plan("tại sao máy TMS-022-0001 dừng nhiều vậy?",
                        dict(ctx, doi_tuong_top={"loai": "equipment", "ma": "TMS-022-0001"}))
    check("F3 top khong biet line -> hoi line", p and p.get("missing") == ["line"])
    p = ts.hoi_sau_plan("tại sao máy TMS-024-0001 dừng nhiều vậy?", ctx)
    check("F4 cau nhac may khac -> hoi line", p and p.get("missing") == ["line"])
    p = ts.hoi_sau_plan("tại sao máy TMS-022-0001 dừng nhiều vậy?", dict(ctx, factory_code="DJVN"))
    check("F5 khac nha may -> hoi line", p and p.get("missing") == ["line"])
    p = ts.hoi_sau_plan("tại sao line CA01 máy TMS-022-0001 dừng nhiều?", ctx)
    check("F6 cau go line ro -> line cau thang", p and p["args"].get("line") == "CA01")
    p = ts.hoi_sau_plan("tại sao máy TMS-022-00011 dừng nhiều vậy?", ctx)
    check("F7 ma dai hon chua ma top -> khong dung top", p and p.get("missing") == ["line"])
    p = ts.hoi_sau_plan("tại sao line đó dừng nhiều?", dict(ctx, doi_tuong_top=TOP_LINE))
    check("F8 top la line -> khong dung o day (app.py da thay 'line do')", p and p.get("missing") == ["line"])
    p = ts.hoi_sau_plan("why did machine TMS-022-0001 stop so much?", ctx)
    check("F9 tieng Anh", p and p["args"].get("line") == "MO01")


# ============================================================================ G. ep_doi_chieu
CTX_DJ = {"factory_code": "DJVN", "last_entity": "production", "last_group_by": ["line"],
          "last_time_from": "2026-07-01", "last_time_to": "2026-07-31"}


def phan_g():
    ep = ts.ep_doi_chieu
    for cau in ("theo model thì sao?", "theo model thi sao", "Theo Model?", "còn theo model thì sao?",
                "by model?", "what about by model?", "từng model thì sao"):
        p = ep({"kind": "about_result"}, cau, CTX_DJ)
        check("G1 %r -> du lieu theo model DJVN T7 (%s)" % (cau, p),
              p and p.get("kind") == "data" and p.get("tool") == "san_luong" and p["args"].get("group_by") == ["model"]
              and p["args"].get("factory") == "DJVN" and p["args"].get("from") == "2026-07-01"
              and p["args"].get("to") == "2026-07-31")
    p = ep({"kind": "chat"}, "theo model thì sao?", CTX_DJ)
    check("G2 plan chat cung ep", p and p.get("kind") == "data")
    giu = [
        ("G3 chieu khong cho phep (oee x model)", {"kind": "about_result"}, "theo model thì sao?",
         dict(CTX_DJ, last_entity="oee")),
        ("G4 chieu da co", {"kind": "about_result"}, "theo line thì sao?", CTX_DJ),
        ("G5 khong last_entity", {"kind": "about_result"}, "theo model thì sao?", dict(CTX_DJ, last_entity=None)),
        ("G6 cau hoi ve bang (_ABOUT_RESULT_RE)", {"kind": "about_result"}, "nếu theo model thì sao?", CTX_DJ),
        ("G6b tai sao", {"kind": "about_result"}, "tại sao theo model thấp?", CTX_DJ),
        ("G7 co ma", {"kind": "about_result"}, "theo model CA01 thì sao?", CTX_DJ),
        ("G7b co ky", {"kind": "about_result"}, "theo model tháng 8 thì sao?", CTX_DJ),
        ("G8 dang loc line", {"kind": "about_result"}, "theo model thì sao?", dict(CTX_DJ, line_codes=["CA01"])),
        ("G9 cau dai / them y", {"kind": "about_result"}, "theo model thì sao, model nào thấp nhất?", CTX_DJ),
        ("G10 khong 'theo'", {"kind": "about_result"}, "model thì sao?", CTX_DJ),
        ("G11 nha may khong phai chieu", {"kind": "about_result"}, "theo nhà máy thì sao?", CTX_DJ),
        ("G12 hai chieu", {"kind": "about_result"}, "theo model và ca thì sao?", CTX_DJ),
    ]
    for ten, plan, cau, ctx in giu:
        p = ep(copy.deepcopy(plan), cau, ctx)
        check("%s -> giu nguyen (%s)" % (ten, p), p == plan)
    data = {"kind": "data", "tool": "san_luong", "entity": "production", "args": {"group_by": ["line"]}}
    check("G13 plan data -> giu nguyen", ep(copy.deepcopy(data), "theo model thì sao?", CTX_DJ) == data)
    check("G14 plan None -> None", ep(None, "theo model thì sao?", CTX_DJ) is None)
    check("G15 ctx hong -> giu", ep({"kind": "chat"}, "theo model thì sao?", None) == {"kind": "chat"})
    p = ep({"kind": "about_result"}, "theo model thì sao?", dict(CTX_DJ, last_time_from=None, last_time_to=None))
    check("G16 khong ky -> data khong from/to (app.py hoi ky)", p and p.get("kind") == "data" and "from" not in p["args"])
    p = ep({"kind": "about_result"}, "theo máy thì sao?", dict(CTX_DJ, last_entity="loss_time"))
    check("G17 dung may theo may", p and p.get("tool") == "dung_may" and p["args"].get("group_by") == ["equipment"])
    p = ep({"kind": "about_result"}, "theo model thì sao?", dict(CTX_DJ, last_group_by="line"))
    check("G18 last_group_by la chuoi", p and p.get("kind") == "data")


# ============================================================================ H. qua /analyze
class FakeCache:
    def __init__(self):
        self.store, self.ttl = {}, {}
        self.hong = False

    async def get(self, key):
        if self.hong:
            raise RuntimeError("redis hong")
        return copy.deepcopy(self.store.get(key))

    async def set(self, key, value, ttl=3600):
        if self.hong:
            raise RuntimeError("redis hong")
        self.store[key] = json.loads(json.dumps(value, ensure_ascii=False))
        self.ttl[key] = ttl

    async def delete(self, key):
        if self.hong:
            raise RuntimeError("redis hong")
        self.store.pop(key, None)


class Ctx:
    saved = {}
    users = []

    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        if kw.get("role") == "user":
            Ctx.users.append(kw.get("content"))

    async def get_context(self, session_id):
        return dict(Ctx.saved)

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


class Groq:
    plan = None
    asked = []

    @staticmethod
    async def chat_async(payload, timeout):
        msgs = payload.get("messages") or []
        if msgs and "CONG CU:" in str(msgs[0].get("content")) and Groq.plan is not None:
            Groq.asked.append(str(msgs[-1].get("content")))
            return {"choices": [{"message": {"content": json.dumps(Groq.plan)}}]}
        raise RuntimeError("b53e234: khong goi LLM ngoai chon cong cu")


class Planner:
    rows = []
    decision = None
    requests = []

    @staticmethod
    async def execute(request):
        Planner.requests.append(request)
        return {"data": copy.deepcopy(Planner.rows), "count": len(Planner.rows),
                "_execution_plan": copy.deepcopy(Planner.decision), "_semantic_plan": None}


async def fake_request(method, url, **kw):
    return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


async def fake_intent(query):
    return {"intent": "statistic", "source": "b53e234"}


async def fake_none(*a, **kw):
    return None


async def fake_analysis(**kw):
    return "nhan xet gia"


async def fake_about(*a, **kw):
    return "tra loi bang cu gia"


def fake_route(messages, *a, **kw):
    return "TRA LOI GIA"


FC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
        "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse,
        "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
        "analysis": synthesis.generate_analysis, "about": synthesis.answer_about_result,
        "request": mes_gateway.request, "planner": appmod.planner}


def cache_gia(on=True):
    if on:
        RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete
    else:
        RC.get, RC.set, RC.delete = REAL["get"], REAL["set"], REAL["delete"]


def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    appmod.context_manager = Ctx()
    history.record_exchange = fake_none
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    synthesis.answer_about_result = fake_about
    mes_gateway.request = fake_request
    appmod.planner = Planner
    cache_gia(True)


def restore():
    cache_gia(False)
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    appmod.intent_parser.parse = REAL["parse"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    synthesis.generate_analysis = REAL["analysis"]
    synthesis.answer_about_result = REAL["about"]
    mes_gateway.request = REAL["request"]
    appmod.planner = REAL["planner"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def ask(client, text, plan, sid, saved=None, factory="TMS", locale="vi"):
    Groq.plan, Groq.asked = plan, []
    for k in [k for k in FC.store if k.startswith("toolsel:")]:
        FC.store.pop(k, None)
    Ctx.saved, Ctx.users = dict(saved or {}), []
    Planner.requests = []
    ctx = {"locale": locale, "session_id": sid}
    if factory:
        ctx["factoryCode"] = factory
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", **(ctx or {})}}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


def _dec(entity, group_by, factory="TMS", frm="2026-07-01", to="2026-08-31", **filters):
    f = {"factoryCode": factory, "from": frm, "to": to}
    f.update(filters)
    return {"entity": entity, "action": "statistic", "filters": f, "group_by": group_by, "order_by": None,
            "limit": None, "metrics": None, "template_id": "x", "adapter": "oee", "viz": "table"}


SAVED_LOSS = {"factory_code": "TMS", "last_entity": "loss_time", "last_group_by": ["equipment"],
              "last_time_from": "2026-07-01", "last_time_to": "2026-08-31"}
P_LOSS = {"kind": "data", "tool": "dung_may", "args": {"group_by": ["equipment"]}}


def _top(sid):
    return (FC.store.get("ngu_canh:" + sid) or {}).get("top")


def phan_h():
    client = TestClient(appmod.app, raise_server_exceptions=False)
    FC.store.clear()
    # ---- H10: luot 2 hoi tren bang cu -> tra loi tat dinh + nho top
    sid = "b53e234-h10"
    FC.store["session:%s:last_result" % sid] = copy.deepcopy(LOSS)
    FC.store["session:%s:last_result_cat" % sid] = False
    code, body = ask(client, "máy nào nhiều nhất?", {"kind": "about_result"}, sid, saved=SAVED_LOSS)
    txt = str(body.get("chat_text") or "")
    check("H1 tra loi tat dinh TMS-022-0001 (%s %s)" % (code, txt[:120]), code == 200 and "TMS-022-0001" in txt)
    check("H1 nho top kem line + nha may (%s)" % _top(sid),
          _top(sid) == {"loai": "equipment", "ma": "TMS-022-0001", "line": "MO01", "nha_may": "TMS"})
    # ---- luot 3 "may do" -> ma may, bo loc may, lich su giu cau goc, top con
    Planner.rows = [dict(LOSS[0])]
    Planner.decision = _dec("loss_time", ["equipment"], equipmentCode="TMS-022-0001")
    code, body = ask(client, "máy đó dừng bao nhiêu lần?", P_LOSS, sid, saved=SAVED_LOSS)
    check("H2 LLM chon cong cu nhan cau da thay (%s)" % Groq.asked,
          Groq.asked and Groq.asked[0].endswith("CAU HOI: máy TMS-022-0001 dừng bao nhiêu lần?"))
    rq = Planner.requests[-1] if Planner.requests else {}
    check("H2 planner nhan ma may (%s)" % (rq.get("_tool_plan") or {}).get("args"),
          ((rq.get("_tool_plan") or {}).get("args") or {}).get("equipment") == "TMS-022-0001"
          and rq.get("original_input") == "máy TMS-022-0001 dừng bao nhiêu lần?")
    sp = ts.to_semantic_plan(rq.get("_tool_plan") or {}, rq.get("original_input") or "")
    check("H2 ke hoach schema -> equipmentCode", sp["params"].get("equipmentCode") == "TMS-022-0001")
    check("H2 lich su luu cau go that (%s)" % Ctx.users, Ctx.users[:1] == ["máy đó dừng bao nhiêu lần?"])
    check("H2 loc dung may top -> top con (%s)" % _top(sid), (_top(sid) or {}).get("ma") == "TMS-022-0001")
    # ---- luot 4 hoi sau: khong hoi lai "line nao"
    code, body = ask(client, "tại sao máy đó dừng nhiều vậy?", {"kind": "chat"}, sid,
                     saved=dict(SAVED_LOSS, line_codes=[]))
    txt = str(body.get("chat_text") or "")
    check("H3 hoi sau khong hoi line (%s | %s)" % (code, txt[:160]),
          code == 200 and "line nào" not in txt.lower() and not body.get("needs_line"))
    # ---- doi chu de: luot du lieu khac -> xoa top
    Planner.rows = [{"lineCode": "CA01", "totalActualQty": 10}]
    Planner.decision = _dec("production", ["line"], frm="2026-08-01", to="2026-08-31")
    code, body = ask(client, "sản lượng theo line tháng 8/2026", {"kind": "data", "tool": "san_luong",
                                                                   "args": {"group_by": ["line"]}}, sid)
    check("H4 doi chu de -> xoa top (%s)" % _top(sid), code == 200 and _top(sid) is None)
    code, body = ask(client, "máy đó dừng bao nhiêu lần?", P_LOSS, sid, saved=SAVED_LOSS)
    check("H5 khong top -> cau giu nguyen (%s)" % Groq.asked,
          Groq.asked and Groq.asked[0].endswith("CAU HOI: máy đó dừng bao nhiêu lần?"))
    # ---- top rac trong Redis -> bo qua
    FC.store["ngu_canh:" + sid] = {"top": {"loai": "equipment", "ma": "x y z"}, "locale": 5}
    code, body = ask(client, "máy đó dừng bao nhiêu lần?", P_LOSS, sid, saved=SAVED_LOSS)
    check("H6 top rac -> nhu cu (%s)" % code,
          code == 200 and Groq.asked and Groq.asked[0].endswith("CAU HOI: máy đó dừng bao nhiêu lần?"))
    # ---- hai nha may: top DJVN, luot TMS loc cung ma -> xoa
    sid2 = "b53e234-hai-nm"
    FC.store["ngu_canh:" + sid2] = {"top": {"loai": "equipment", "ma": "TMS-022-0001", "nha_may": "DJVN"}}
    Planner.rows = [dict(LOSS[0])]
    Planner.decision = _dec("loss_time", ["equipment"], equipmentCode="TMS-022-0001")
    ask(client, "máy đó dừng bao nhiêu lần?", P_LOSS, sid2, saved=SAVED_LOSS)
    check("H7 top nha may khac -> xoa sau luot du lieu (%s)" % _top(sid2), _top(sid2) is None)

    # ---- H08: "why?" giu tieng Anh
    sid = "b53e234-h08"
    Planner.rows = [{"lineCode": "CA01", "totalActualQty": 10, "totalPlanQty": 12}]
    Planner.decision = _dec("production", ["line"], frm="2026-08-01", to="2026-08-31")
    saved_sl = {"factory_code": "TMS", "last_entity": "production", "last_group_by": ["line"],
                "last_time_from": "2026-08-01", "last_time_to": "2026-08-31"}
    ask(client, "production by line in August 2026", {"kind": "data", "tool": "san_luong",
                                                      "args": {"group_by": ["line"]}}, sid, locale="en")
    check("H8 luu locale en (%s)" % FC.store.get("ngu_canh:" + sid),
          (FC.store.get("ngu_canh:" + sid) or {}).get("locale") == "en")
    ask(client, "why?", {"kind": "about_result"}, sid, saved=saved_sl, locale="en")
    check("H8 'why?' giu en (%s)" % Groq.asked, Groq.asked and "NGON NGU: en" in Groq.asked[0])
    ask(client, "ok?", {"kind": "chat"}, sid, saved=saved_sl, locale="en")
    check("H8 'ok?' giu en", Groq.asked and "NGON NGU: en" in Groq.asked[0])
    ask(client, "why?", {"kind": "about_result"}, "b53e234-moi", saved=saved_sl, locale="en")
    check("H9 phien moi 'why?' -> nhu cu vi (%s)" % Groq.asked, Groq.asked and "NGON NGU: vi" in Groq.asked[0])
    ask(client, "còn line CA01 thì sao?", {"kind": "about_result"}, sid, saved=saved_sl, locale="en")
    check("H10 cau co dau -> vi (%s)" % Groq.asked, Groq.asked and "NGON NGU: vi" in Groq.asked[0])
    check("H10 doi locale luu vi", (FC.store.get("ngu_canh:" + sid) or {}).get("locale") == "vi")

    # ---- H07.4: theo model sau khi doi DJVN -> ep truy van du lieu
    sid = "b53e234-h07"
    Planner.rows = [{"modelCode": "M1", "totalActualQty": 5}, {"modelCode": "M2", "totalActualQty": 7}]
    Planner.decision = _dec("production", ["model"], factory="DJVN", frm="2026-07-01", to="2026-07-31")
    code, body = ask(client, "theo model thì sao?", {"kind": "about_result"}, sid, saved=CTX_DJ)
    tp = (Planner.requests[-1] if Planner.requests else {}).get("_tool_plan") or {}
    check("H11 ep thanh du lieu theo model DJVN T7 (%s %s)" % (code, tp),
          code == 200 and tp.get("tool") == "san_luong" and tp["args"].get("group_by") == ["model"]
          and tp["args"].get("factory") == "DJVN" and tp["args"].get("from") == "2026-07-01")
    check("H11 tra bang 2 dong", len((body.get("planner_result") or {}).get("data") or []) == 2)

    # ---- Redis tat / loi -> nhu cu
    for ten, bat in (("tat", lambda: cache_gia(False)), ("loi", lambda: setattr(FC, "hong", True))):
        bat()
        try:
            code, body = ask(client, "máy đó dừng bao nhiêu lần?", P_LOSS, "b53e234-redis-" + ten, saved=SAVED_LOSS)
            check("H12 Redis %s -> 200, cau giu nguyen (%s %s)" % (ten, code, Groq.asked),
                  code == 200 and Groq.asked and Groq.asked[0].endswith("CAU HOI: máy đó dừng bao nhiêu lần?"))
            ask(client, "why?", {"kind": "about_result"}, "b53e234-redis-" + ten, saved=SAVED_LOSS, locale="en")
            check("H12 Redis %s -> 'why?' nhu cu vi" % ten, Groq.asked and "NGON NGU: vi" in Groq.asked[0])
        finally:
            FC.hong = False
            cache_gia(True)


async def _don_vi_redis():
    """_ngu_canh_doc / _ghi: khoa la, cache None, gia tri khong phai dict."""
    fc = FakeCache()
    check("I1 session la -> khong khoa", appmod._ngu_canh_key("ab\ncd") is None and appmod._ngu_canh_key("") is None)
    check("I2 khoa co user", appmod._ngu_canh_key("s1", "a@b") == "ngu_canh:a%40b:s1")
    check("I3 cache None -> {}", await appmod._ngu_canh_doc("ngu_canh:x", None) == {})
    fc.store["ngu_canh:x"] = ["rac"]
    check("I4 gia tri khong phai dict -> {}", await appmod._ngu_canh_doc("ngu_canh:x", fc) == {})
    nc = {}
    await appmod._ngu_canh_luu_top("ngu_canh:y", fc, nc, {"loai": "line", "ma": "MO01"}, "tms")
    check("I5 luu top bu nha may (%s)" % fc.store.get("ngu_canh:y"),
          fc.store.get("ngu_canh:y") == {"top": {"loai": "line", "ma": "MO01", "nha_may": "TMS"}})
    await appmod._ngu_canh_luu_top("ngu_canh:y", fc, nc, None)
    check("I6 top None -> xoa khoa top", fc.store.get("ngu_canh:y") == {})
    fc.hong = True
    await appmod._ngu_canh_luu_top("ngu_canh:y", fc, nc, {"loai": "line", "ma": "CA01"})
    check("I7 Redis loi khi ghi -> khong nem loi", True)


logging.disable(logging.CRITICAL)
install()
try:
    phan_a()
    phan_b()
    phan_c()
    phan_d()
    phan_e()
    phan_f()
    phan_g()
    phan_h()
    asyncio.new_event_loop().run_until_complete(_don_vi_redis())
finally:
    restore()
    logging.disable(logging.NOTSET)

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
