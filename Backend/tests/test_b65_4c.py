# -*- coding: utf-8 -*-
"""B65-4c — about_result chi khi bang vua xem tra loi duoc (eval truoc deploy a2bc113, 15/10).

A. HAM-CHET V1 (GS E516): bang_cu_thieu / chinh_theo_bang_cu removed, no production caller;
   section A called them directly and was removed with them. E4 now routes by ticket
   (route_plan_by_prior_table), covered live in section C.
B. GS E525/E312: raw-text branch removed — _dinh_tuyen_du_phong da xoa; rewrite_meta/bang_cu_khong_du
   mot minh khong con dinh tuyen (tuyen None khi khong phieu / khong du phong); duong E4 song o phan C.
C. Through /analyze (fake Groq / planner / Redis, reused from test_dinh_tuyen_chung):
   the ticket carries the fields E4 routes on (GS E509/E510: E4 routes by LLM ticket
   fields only, never the question text). H11.2, H07.2, H08.2, DTH4.4 carry a full
   about_result ticket -> E4 demotes to data (planner); DTH2.3 carries a full data
   ticket -> E4 flips to about_result; an empty ticket keeps about_result (control
   cases); the 13/10 three-message chain (H-437) stays, with TIN_2 filed as gop_y.
   The cut package lacks app/ai/groq_keys.py: run via the out-of-tree stub
   /tmp/run_stub_groq.py (registers a fake groq_keys, never committed).

Chay: python tests/test_b65_4c.py (tu Backend). 0 Groq, 0 MES. Khong ghi / xoa file nao.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
CUT = SRC.index("logging.disable(logging.NOTSET)")
NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:CUT], "test_dinh_tuyen_chung(phan dau)", "exec"), NS)  # noqa: S102

install = NS["install"]
restore = NS["restore"]
ask = NS["ask"]
TestClient = NS["TestClient"]
appmod = NS["appmod"]
Planner = NS["Planner"]
Dem = NS["Dem"]
BatLog = NS["BatLog"]
ts = NS["ts"]
NC_SX = NS["NC_SX"]
TIN_1 = NS["TIN_1"]
TIN_2 = NS["TIN_2"]
TIN_3 = NS["TIN_3"]
fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


T8 = {"last_time_from": "2026-08-01", "last_time_to": "2026-08-31"}
# Bang "top 5 loi thang 8" (theo trieu chung) va "san luong thang 8 theo line"
NC_LOI = dict(T8, factory_code="TMS", last_entity="defect", last_group_by=["symptom"])
COT_LOI = ["symptom", "defect_count", "defect_percent"]
NC_SX8 = dict(T8, factory_code="TMS", last_entity="production", last_group_by=["line"])
COT_SX = ["lineCode", "lineName", "totalPlanQty", "totalActualQty", "plan_attainment_percent"]
NC_LOI_LINE = dict(T8, factory_code="TMS", last_entity="defect", last_group_by=["line"])
COT_LOI_LINE = ["lineCode", "defect_count", "defect_percent"]
AB = {"kind": "about_result"}
SL = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS", "group_by": ["line"]}}


# GS E509/E510: E4 routes by LLM ticket fields only (was text cue). Each builder
# returns a fresh ticket: an empty ticket proves no difference, so E4 keeps
# about_result, while a full ticket demotes (C1) or flips (C2).
def _ab_line():
    return {"kind": "about_result", "args": {"group_by": ["line"]},
            "khung": {"chi_so": ["defect_count"]}}


def _ab_split():
    return {"kind": "about_result", "args": {"group_by": ["line"]},
            "khung": {"chi_so": ["plan_attainment_percent"]}}


def _ab_djvn():
    return {"kind": "about_result", "khung": {"nha_may_nguyen_van": "DJVN"}}


def _ab_gopy():
    return {"kind": "about_result", "khung": {"loai_cau": "gop_y"}}


def _sl_day():
    # Full DTH2.3 ticket: prior-question reference + metric + Aug 2026 + TMS.
    return {"kind": "data", "tool": "san_luong", "entity": "production",
            "args": {"factory": "TMS", "group_by": ["line"], "from": "2026-08-01", "to": "2026-08-31"},
            "khung": {"chi_so": ["plan_attainment_percent"], "tham_chieu_cau_truoc": True,
                      "thoi_gian": {"from": "2026-08-01", "to": "2026-08-31"}}}


def _sl_no_tham_chieu():
    # Same fields minus the prior-question reference: E4 must not flip it.
    ticket = _sl_day()
    del ticket["khung"]["tham_chieu_cau_truoc"]
    return ticket


# HAM-CHET V1 (GS E516): chinh_theo_bang_cu / bang_cu_thieu removed, no production caller
# Section A called them directly; the live E4 path is covered by sections B and C.

def phan_b():
    # GS E525/E312: raw-text branch removed — _dinh_tuyen_du_phong is deleted, so
    # the five contexts that used to pin its bang_cu_khong_du behaviour now pin
    # the new law: rewrite_meta / the flag alone never routes; dinh_tuyen with
    # chon=None and no fallback returns tuyen None (no ticket -> no route; at
    # /analyze level a real about_result ticket is routed by E4, see phan_c).
    from app.planner import dinh_tuyen as _dt
    check("B0 fallback removed", not hasattr(appmod, "_dinh_tuyen_du_phong"))
    rm_qa = {"rewritten": "x", "is_followup": True, "kind": "question_about_result"}
    r = _dt.dinh_tuyen("line nào bị lỗi nhiều nhất?", None, {"rewrite_meta": rm_qa})
    check("B1 khong co co -> tuyen None (%s)" % r, r.get("tuyen") is None)
    r = _dt.dinh_tuyen("line nào bị lỗi nhiều nhất?", None, {"rewrite_meta": rm_qa, "bang_cu_khong_du": True})
    check("B2 co bang_cu_khong_du + rewriter qa -> tuyen None (%s)" % r, r.get("tuyen") is None)
    r = _dt.dinh_tuyen("trong bảng vừa rồi model nào cao nhất", None, {"rewrite_meta": None, "bang_cu_khong_du": True})
    check("B3 co + 'bang vua roi' -> tuyen None (%s)" % r, r.get("tuyen") is None)
    r = _dt.dinh_tuyen("cảm ơn nhé", None, {"rewrite_meta": {"kind": "other"}, "needs_rewriter_ok": True, "bang_cu_khong_du": True})
    check("B4 co khong doi nhanh chat -> tuyen None (%s)" % r, r.get("tuyen") is None)
    r = _dt.dinh_tuyen("line nào?", None, {"rewrite_meta": rm_qa, "bang_cu_khong_du": "true"})
    check("B5 co phai dung True (chuoi khong tinh) -> tuyen None", r.get("tuyen") is None)


def _intent(b):
    return (b or {}).get("intent") or {}


BANG_LOI = [{"symptom": "NG luc", "defect_count": 313}, {"symptom": "Tray xuoc", "defect_count": 120}]
BANG_SX = [{"lineCode": "MO01", "totalPlanQty": 100, "totalActualQty": 82, "plan_attainment_percent": 82.0},
           {"lineCode": "CA01", "totalPlanQty": 100, "totalActualQty": 93, "plan_attainment_percent": 93.0}]
BANG_LOI_LINE = [{"lineCode": "MO01", "defect_count": 313}, {"lineCode": "CA01", "defect_count": 99}]


def phan_c():
    c = TestClient(appmod.app, raise_server_exceptions=False)
    for ma, cau, nc, bang, phieu in (
            ("H11.2", "line nào bị lỗi nhiều nhất?", NC_LOI, BANG_LOI, _ab_line()),
            ("H07.2", "tỷ lệ đạt kế hoạch từng line thì sao?", NC_SX8, BANG_SX, _ab_split()),
            ("H08.2", "what about plan attainment per line?", NC_SX8, BANG_SX, _ab_split()),
            ("DTH4.4", "thế còn DJVN?", NC_LOI_LINE, BANG_LOI_LINE, _ab_djvn()),
            ("H11.2 khong dau", "line nao bi loi nhieu nhat", NC_LOI, BANG_LOI, _ab_line())):
        code, b = ask(c, cau, phieu, "c-" + ma, saved=nc, bang=bang)
        check("C1 %s full ticket -> planner, 0 table answer (%s %s)" % (ma, code, _intent(b)),
              code == 200 and len(Planner.requests) >= 1 and Dem.about == 0)
        check("C1b %s log [E4] route about_result -> data" % ma,
              any("[E4] route about_result -> data" in m for m in BatLog.dong))
        # Control: the same question with the empty ticket keeps about_result.
        code, b = ask(c, cau, dict(AB), "c-ctrl-" + ma, saved=nc, bang=bang)
        check("C1c %s empty ticket -> keep about_result (%s %s)" % (ma, code, _intent(b)),
              code == 200 and not Planner.requests and Dem.about == 1
              and _intent(b).get("tuyen") == "about_result")
    # DTH2.3: full data ticket, question refers to the table on screen -> about_result.
    code, b = ask(c, "trong bảng vừa rồi line nào cao nhất", _sl_day(), "c-dth23", saved=NC_SX8, bang=BANG_SX)
    check("C2 DTH2.3 -> about_result, 0 planner (%s %s)" % (code, _intent(b)),
          code == 200 and not Planner.requests and Dem.about == 1 and _intent(b).get("tuyen") == "about_result")
    # Control: same fields minus the prior-question reference stay data.
    code, b = ask(c, "trong bảng vừa rồi line nào cao nhất", _sl_no_tham_chieu(), "c-dth23-ctrl",
                  saved=NC_SX8, bang=BANG_SX)
    check("C2c DTH2.3 ticket without tham_chieu -> keep data, planner (%s %s)" % (code, _intent(b)),
          code == 200 and len(Planner.requests) >= 1 and Dem.about == 0)
    # DTH2.2: bang du -> giu about_result
    code, b = ask(c, "line nào thấp nhất?", dict(AB), "c-dth22", saved=NC_SX8, bang=BANG_SX)
    check("C3 DTH2.2 -> about_result (%s)" % _intent(b),
          code == 200 and not Planner.requests and _intent(b).get("tuyen") == "about_result")
    # No rewriter mock: the schema layer already classified the ticket, so the
    # rewriter never runs (app.py logs "[Rewriter] bo qua: lop schema da xu ly").
    # The demotion is proven through E4 (log + planner). It also sets
    # _bang_cu_khong_du (app.py:4442), the flag the app.py:4850 guard reads
    # before letting a question_about_result rewrite_meta pull the turn back.
    code, b = ask(c, "line nào bị lỗi nhiều nhất?", _ab_line(), "c-rw", saved=NC_LOI, bang=BANG_LOI)
    check("C4 full ticket, no rewriter mock -> planner (%s %s)" % (code, _intent(b)),
          code == 200 and len(Planner.requests) >= 1 and Dem.about == 0
          and any("[E4] route about_result -> data" in m for m in BatLog.dong)
          and any("[Rewriter] bo qua" in m for m in BatLog.dong))
    # Control: empty ticket + sufficient table -> keep about_result.
    code, b = ask(c, "line nào thấp nhất?", dict(AB), "c-rw2", saved=NC_SX8, bang=BANG_SX)
    check("C4b bang du -> bang cu", not Planner.requests and Dem.about == 1)
    # Chuoi 3 tin 13/10 (H-437): tin 1 data, tin 2 gop y -> bang cu + [GopY], tin 3 theo model -> planner
    nc437 = dict(NC_SX, last_group_by=["line"])
    code, b = ask(c, TIN_1, {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}, "c-437")
    check("C5 tin 1 -> planner (%s)" % code, code == 200 and len(Planner.requests) >= 1)
    # TIN_2 filed as gop_y: _phieu turns it into a chat ticket (dinh_tuyen_chung
    # D3), so the route is chat with gop_y, not about_result. The [GopY] label
    # comes only from khung.loai_cau (dinh_tuyen.py:148-150), never the text.
    code, b = ask(c, TIN_2, _ab_gopy(), "c-437", saved=nc437, bang=BANG_SX)
    check("C6 tin 2 gop_y ticket -> chat, gop_y, 0 planner, 0 MES (%s %s)" % (code, _intent(b)),
          code == 200 and not Planner.requests and Dem.mes == 0 and Dem.about == 0
          and _intent(b).get("tuyen") == "chat" and _intent(b).get("gop_y") is True
          and bool(b.get("chat_text")))
    check("C6b tin 2 -> log [GopY], no demotion log",
          any(m.startswith("[GopY]") for m in BatLog.dong) and not any("bang cu khong du" in m for m in BatLog.dong))
    # Control: the same message with the empty ticket keeps about_result.
    code, b = ask(c, TIN_2, dict(AB), "c-437-ctrl", saved=nc437, bang=BANG_SX)
    check("C6c tin 2 empty ticket -> keep about_result (%s %s)" % (code, _intent(b)),
          code == 200 and not Planner.requests and Dem.about == 1
          and _intent(b).get("tuyen") == "about_result")
    code, b = ask(c, TIN_3, {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS", "group_by": ["model"]}},
                  "c-437", saved=nc437, bang=BANG_SX)
    check("C7 tin 3 theo model -> planner (%s)" % code, code == 200 and len(Planner.requests) >= 1)
    # Bo chon chat khong bi dong vao
    code, b = ask(c, TIN_2, {"kind": "chat"}, "c-chat", saved=nc437, bang=BANG_SX)
    check("C8 chat giu chat", code == 200 and not Planner.requests and _intent(b).get("tuyen") == "chat")


import io as _io  # noqa: E402

import logging  # noqa: E402

sys.stdout = _io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8") if not isinstance(sys.stdout, _io.TextIOWrapper) else sys.stdout
logging.disable(logging.NOTSET)
logging.getLogger().addHandler(BatLog())
logging.getLogger().setLevel(logging.INFO)
install()
try:
    phan_b()
    phan_c()
finally:
    restore()
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
