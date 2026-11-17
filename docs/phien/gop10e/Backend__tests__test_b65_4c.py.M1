# -*- coding: utf-8 -*-
"""B65-4c — about_result chi khi bang vua xem tra loi duoc (eval truoc deploy a2bc113, 15/10).

A. tool_selector.bang_cu_thieu / chinh_theo_bang_cu (ham thuan, khong I/O): chieu / chi so / nha may / ky khong co
   trong bang cu -> truy van lai; cau tach chieu kem chi so -> truy van lai; "bang vua roi" + bang du -> bang cu.
   Bien the khong dau, tieng Anh, tieng Han; chieu co / khong co trong bang; dau vao rac khong nem loi.
B. _dinh_tuyen_du_phong voi co bang_cu_khong_du: rewriter xep "hoi ve bang cu" khong keo lai ve bang cu.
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


def _ab(cau, nc, cot, tro=False):
    """Ket qua chinh_theo_bang_cu cho ke hoach about_result: 'giu' | 'ha'."""
    plan, ly_do = ts.chinh_theo_bang_cu(dict(AB), cau, nc, cot, tro)
    # B65-4d: thieu MOT chieu -> ke hoach data dung san (van la truy van lai, khong doc bang cu)
    if ly_do and (plan is None or (str(ly_do).startswith("chieu:") and (plan or {}).get("kind") == "data")):
        return "ha"
    return "giu" if (plan or {}).get("kind") == "about_result" and not ly_do else "la:%r" % ((plan, ly_do),)


def phan_a():
    # --- chieu khong co trong bang cu -> truy van lai (H11.2 + bien the)
    for cau in ("line nào bị lỗi nhiều nhất?", "line nao bi loi nhieu nhat", "LINE NÀO BỊ LỖI NHIỀU NHẤT?",
                "which line has the most defects?", "라인별 불량은?", "dây chuyền nào lỗi nhiều nhất?",
                "model nào lỗi nhiều nhất?"):
        check("A1 bang theo trieu chung, hoi chieu moi %r -> ha" % cau, _ab(cau, NC_LOI, COT_LOI) == "ha")
        check("A1b ly do la chieu %r" % cau,
              str(ts.bang_cu_thieu(cau, NC_LOI, COT_LOI)).startswith("chieu:"))
    # khong doc duoc bang (cot None) van ha theo chieu nhom cua ngu canh
    check("A2 cot None, chieu khong trong last_group_by -> ha", _ab("line nào bị lỗi nhiều nhất?", NC_LOI, None) == "ha")
    # --- chieu CO trong bang -> giu (DTH2.2, DTH4.3, chieu co qua cot)
    for cau, nc, cot in (("line nào thấp nhất?", NC_SX8, COT_SX), ("line nao thap nhat", NC_SX8, COT_SX),
                         ("which line is the lowest?", NC_SX8, COT_SX),
                         ("tỷ trọng line đứng đầu là bao nhiêu %?", NC_LOI_LINE, COT_LOI_LINE),
                         ("số này có vẻ sai, bạn kiểm lại cách tính đi", NC_LOI_LINE, COT_LOI_LINE),
                         ("kết quả trên có đúng không", NC_SX8, COT_SX),
                         ("line nào thấp nhất?", dict(NC_SX8, last_group_by=[]), COT_SX),
                         ("tỷ lệ đạt kế hoạch cao nhất là line nào?", NC_SX8, COT_SX),
                         ("thế còn TMS?", NC_SX8, COT_SX)):
        check("A3 bang du %r -> giu about_result" % cau, _ab(cau, nc, cot) == "giu")
    # chi so tinh lai duoc tu cot (depends_on) -> giu
    check("A4 ty le dat tinh lai tu totalPlanQty/totalActualQty -> giu",
          _ab("tỷ lệ đạt kế hoạch cao nhất là line nào?", NC_SX8, COT_SX[:4]) == "giu")
    # --- chi so khong co trong bang -> ha
    check("A5 bang san luong khong cot loi, hoi ty le loi -> ha",
          str(ts.bang_cu_thieu("tỷ lệ lỗi bao nhiêu?", NC_SX8, COT_SX)).startswith(("chi_so:", "thuc_the:")))
    check("A5b cot None, chi so thuoc loai du lieu khac -> ha", _ab("defect rate là bao nhiêu?", NC_SX8, None) == "ha")
    # --- tach chieu kem chi so = xin bang moi (H07.2, H08.2 + bien the)
    for cau in ("tỷ lệ đạt kế hoạch từng line thì sao?", "ty le dat ke hoach tung line thi sao?",
                "what about plan attainment per line?", "plan attainment by line?",
                "tỷ lệ đạt kế hoạch theo line", "Tỷ Lệ Đạt Kế Hoạch Mỗi Line?"):
        check("A6 tach chieu kem chi so %r -> ha" % cau, _ab(cau, NC_SX8, COT_SX) == "ha")
        check("A6b ly do tach_chieu %r" % cau, ts.bang_cu_thieu(cau, NC_SX8, COT_SX) == "tach_chieu")
    # ky tu trang la (NBSP / tab) giua tu tach chieu va chieu
    for cau in ("tỷ lệ đạt kế hoạch từng line?", "plan attainment per\tline"):
        check("A6c tach chieu voi ky tu trang la %r -> ha" % cau, _ab(cau, NC_SX8, COT_SX) == "ha")
    # ranh tu: 'theory' / 'super' khong phai tu tach chieu
    check("A6d 'theory line' khong la tach chieu",
          ts.bang_cu_thieu("plan attainment theory line", NC_SX8, COT_SX) != "tach_chieu")
    # ReDoS: chuoi dai ~2000 ky tu toan tu tach chieu chay nhanh
    import time
    t0 = time.process_time()
    for cau in ("theo " * 400, "tỷ lệ đạt kế hoạch " + "từng " * 400 + "line", "라인별" * 600):
        ts.bang_cu_thieu(cau, NC_SX8, COT_SX)
    check("A6e chuoi dai 2000 ky tu < 3 s (%.2f)" % (time.process_time() - t0), time.process_time() - t0 < 3)
    # tinh giup / ty trong (R0 about_result) khong ap luat tach chieu
    check("A7 'tinh giup ty trong san luong tung line' -> giu",
          _ab("tính giúp tỷ trọng sản lượng từng line", NC_SX8, COT_SX) == "giu")
    # --- nha may khac (DTH4.4)
    for cau in ("thế còn DJVN?", "the con DJVN", "what about DJVN?", "còn djvn thì sao"):
        check("A8 nha may khac %r -> ha" % cau, _ab(cau, NC_LOI_LINE, COT_LOI_LINE) == "ha")
    # vong sua 1: moi cach goi nha may ve cung ma API (khoa env chi co TMS / DJVN)
    nc_dj = dict(NC_LOI_LINE, factory_code="DJVN")
    for cau, nc, kq in (("thế còn DJVN1?", NC_LOI_LINE, "ha"), ("the con djvn1", NC_LOI_LINE, "ha"),
                        ("còn dj vn 1 thì sao?", NC_LOI_LINE, "ha"), ("DJVN1_PROD thì sao", NC_LOI_LINE, "ha"),
                        ("còn FAC01 thì sao?", nc_dj, "ha"), ("tms thì sao?", nc_dj, "ha"),
                        ("thế còn TMS?", nc_dj, "ha"), ("FAC01_CLOUD?", nc_dj, "ha"),
                        ("còn FAC01 thì sao?", NC_LOI_LINE, "giu"), ("thế còn DJVN1?", nc_dj, "giu"),
                        ("dj vn line nào lỗi nhiều nhất?", nc_dj, "giu"),
                        ("còn nhà máy kia thì sao?", NC_LOI_LINE, "ha"), ("nha may con lai thi sao", nc_dj, "ha"),
                        ("what about the other factory?", NC_LOI_LINE, "ha"), ("다른 공장은?", NC_LOI_LINE, "ha"),
                        ("còn nhà máy khác?", NC_LOI_LINE, "ha"),
                        ("items line nào lỗi nhiều nhất?", NC_LOI_LINE, "giu"),
                        ("line MO01 ổn không?", NC_LOI_LINE, "giu")):
        check("A8c %r bang %s -> %s" % (cau, nc.get("factory_code"), kq), _ab(cau, nc, COT_LOI_LINE) == kq)
    # bang khong ghi nha may -> giu hanh vi cu (khong co bang chung khac nha may)
    nc_0 = {k: v for k, v in NC_LOI_LINE.items() if k != "factory_code"}
    for cau in ("thế còn DJVN1?", "còn nhà máy kia thì sao?", "tms thì sao?"):
        check("A8d bang khong nha may %r -> giu" % cau, _ab(cau, nc_0, COT_LOI_LINE) == "giu")
    # --- ky khac
    check("A9 ky khac (thang 7) -> ha", _ab("còn tháng 7/2026 thì sao?", NC_SX8, COT_SX) == "ha")
    check("A9b cung ky (thang 8/2026) + chieu co -> giu",
          _ab("tháng 8/2026 line nào thấp nhất?", NC_SX8, COT_SX) == "giu")
    # --- H-437 (tin 13/10): 'dang' = now, cung thuc the -> giu
    nc437 = dict(NC_SX, last_group_by=["line"])
    check("A10 tin 13/10 gop y -> giu", _ab(TIN_2, nc437, COT_SX) == "giu")
    check("A10b tin 13/10 khong dau -> giu",
          _ab("sao ban lai phan dinh KPI khi dang dien ra san xuat ?", nc437, COT_SX) == "giu")
    # --- data + "bang vua roi" (DTH2.3)
    p, ly = ts.chinh_theo_bang_cu(dict(SL), "trong bảng vừa rồi line nào cao nhất", NC_SX8, COT_SX, True)
    check("A11 data + bang vua roi + bang du -> about_result (%r)" % (p,), (p or {}).get("kind") == "about_result")
    for cau, cot, tro in (("trong bảng vừa rồi model nào cao nhất", COT_SX, True),
                          ("trong bảng vừa rồi line nào cao nhất", None, True),
                          ("trong bảng vừa rồi line nào cao nhất", [], True),
                          ("line nào cao nhất", COT_SX, False),
                          ("trong bảng vừa rồi, DJVN line nào cao nhất", COT_SX, True)):
        p, ly = ts.chinh_theo_bang_cu(dict(SL), cau, NC_SX8, cot, tro)
        check("A12 data giu data %r cot=%r tro=%r" % (cau, cot, tro), (p or {}).get("kind") == "data")
    for tool in ("truy_vet", "hoi_sau"):
        p, ly = ts.chinh_theo_bang_cu({"kind": "data", "tool": tool}, "trong bảng vừa rồi line nào cao nhất",
                                      NC_SX8, COT_SX, True)
        check("A13 cong cu luat %s khong doi" % tool, (p or {}).get("tool") == tool)
    # --- dau vao rac
    for plan in (None, "x", 5, {}, {"kind": "chat"}, {"kind": None}):
        p, ly = ts.chinh_theo_bang_cu(plan, "line nào?", NC_SX8, COT_SX, False)
        check("A14 plan %r giu nguyen" % (plan,), p == plan and ly is None)
    for cau in ("", None, "\ud800", "a" * 5000, "😀" * 200, "'; DROP TABLE x;--"):
        for nc in (None, {}, "rac", NC_SX8):
            try:
                ts.bang_cu_thieu(cau, nc, COT_SX)
                ts.chinh_theo_bang_cu(dict(AB), cau, nc, ["x", 3, None], True)
                ok = True
            except Exception:  # noqa: BLE001
                ok = False
            check("A15 rac %r / %r khong nem loi" % (str(cau)[:8], str(nc)[:8]), ok)
    # loi bat ngo -> khong chac -> truy van lai
    import app.planner.domain_registry as dr
    goc = dr.get_registry
    dr.get_registry = lambda: (_ for _ in ()).throw(RuntimeError("hong"))
    try:
        check("A16 registry hong -> 'loi:' (truy van lai)",
              str(ts.bang_cu_thieu("line nào?", NC_SX8, COT_SX)).startswith("loi:"))
    finally:
        dr.get_registry = goc


def phan_b():
    dp = appmod._dinh_tuyen_du_phong
    rm_qa = {"rewritten": "x", "is_followup": True, "kind": "question_about_result"}
    r = dp("line nào bị lỗi nhiều nhất?", {"rewrite_meta": rm_qa})
    check("B1 khong co co -> about_result nhu 12273de (%s)" % r, r.get("tuyen") == "about_result")
    r = dp("line nào bị lỗi nhiều nhất?", {"rewrite_meta": rm_qa, "bang_cu_khong_du": True})
    check("B2 co bang_cu_khong_du + rewriter qa -> data (%s)" % r, r.get("tuyen") == "data")
    r = dp("trong bảng vừa rồi model nào cao nhất", {"rewrite_meta": None, "bang_cu_khong_du": True})
    check("B3 co + 'bang vua roi' -> data (%s)" % r, r.get("tuyen") == "data")
    r = dp("cảm ơn nhé", {"rewrite_meta": {"kind": "other"}, "needs_rewriter_ok": True, "bang_cu_khong_du": True})
    check("B4 co khong doi nhanh chat (%s)" % r, r.get("tuyen") == "chat")
    r = dp("line nào?", {"rewrite_meta": rm_qa, "bang_cu_khong_du": "true"})
    check("B5 co phai dung True (chuoi khong tinh)", r.get("tuyen") == "about_result")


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
    phan_a()
    phan_b()
    phan_c()
finally:
    restore()
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
