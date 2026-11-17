# -*- coding: utf-8 -*-
"""B65-4d — hoi thoai 1859 (15/10): "thế còn TMS ?" bi hieu la Transportation, "chi tiết là lỗi gì thế ?" ra gop_y 0 dong.

A. HAM-CHET V1 (GS E516): ep_khoi_chat / _ep_khoi_chat removed, no production caller; section A
   called them directly and was removed with them. E5 now routes by ticket
   (route_chat_by_ticket), covered end to end in section D.
B. HAM-CHET V1 (GS E516): chinh_theo_bang_cu / _plan_chieu_moi / parse_chieu_hoi removed, no
   production caller; the direct cases were removed with them, keeping B0 (tool shape),
   B5 (parse_group_by) and B6 (reconcile_with_text), which go through live code.
C. Nhan gop_y: tin 2 H-437 van gop_y; cau hoi thong tin (gi / nao / chi tiet / co chieu) khong.
D. Qua /analyze (Groq / planner / Redis / DB gia): E5 -> planner; E4 -> planner co symptom, khong gop_y;
   moi luot luu DUNG 1 cau nguoi dung (nhanh hoi ky, chat, data).
E. Grep guard: BANG_UU_TIEN lists E5; app.py calls route_chat_by_ticket( once and never ep_khoi_chat( (dead E5 pin).

Chay: python tests/test_b65_4d.py (tu Backend). 0 Groq, 0 MES. Khong ghi / xoa file nao.
"""
import json
import os
import re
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
dt = NS["dt"]
te = NS["te"]
NC_SX = NS["NC_SX"]
TIN_2 = NS["TIN_2"]
HOM_NAY = NS["HOM_NAY"]
fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


CHAT = {"kind": "chat"}
AB = {"kind": "about_result"}
NC_DJ = {"factory_code": "DJVN", "last_entity": "defect", "last_group_by": ["line"],
         "last_time_from": HOM_NAY, "last_time_to": HOM_NAY}
NC_TMS = dict(NC_DJ, factory_code="TMS")
_HQ = te.find("hôm qua")
NC_LOI_HQ = {"factory_code": "TMS", "last_entity": "defect", "last_group_by": ["line"],
             "last_time_from": _HQ["from"], "last_time_to": _HQ["to"]}
COT_LOI_LINE = ["lineCode", "defect_count", "defect_percent"]


# HAM-CHET V1 (GS E516): ep_khoi_chat / _ep_khoi_chat removed, no production caller
# Section A called them directly; the live E5 path (route_chat_by_ticket) is
# covered end to end in section D.

def _tool_loi():
    return next((x for x in ts.tools() if x.get("entity") == "defect"), {})


def phan_b():
    tl = _tool_loi()
    check("B0 co cong cu loi chia theo symptom", "symptom" in (tl.get("group_by") or []))
    # HAM-CHET V1 (GS E516): chinh_theo_bang_cu / _plan_chieu_moi / parse_chieu_hoi removed, no production caller
    # B1-B4, B7 and B8 called them directly and were removed with them; the live E4
    # path (route_plan_by_prior_table) is covered end to end in section D.
    reg = ts_reg()
    check("B5 parse_group_by cau dau phien khong co symptom",
          "symptom" not in reg.parse_group_by("hôm qua TMS có lỗi gì không"))
    p = ts.reconcile_with_text({"kind": "data", "tool": tl.get("name"), "entity": "defect", "args": {"factory": "TMS"}},
                               "hôm qua TMS có lỗi gì không", {})
    check("B6 reconcile cau dau phien khong them symptom (%s)" % p.get("args"),
          "symptom" not in (p.get("args") or {}).get("group_by", []))


def ts_reg():
    from app.planner.domain_registry import get_registry
    return get_registry()


def phan_c():
    # E509/E312: gop_y label comes only from the LLM frame (was text cue)
    check("C1 tin 2 H-437 about_result -> van gop_y; cung cau khong khung -> khong gop_y",
          dt.dinh_tuyen(TIN_2, AB, {"loai_cau": "gop_y"}).get("gop_y") is True
          and dt.dinh_tuyen(TIN_2, AB).get("gop_y") is False)
    for cau in ("chi tiết là lỗi gì thế ?", "lỗi nào nhiều", "what defects?", "liệt kê giúp mình", "line này đẹp"):
        nc = {"chieu_cau": ts_reg().parse_group_by(cau)}
        check("C2 %r -> khong gop_y" % cau, dt.dinh_tuyen(cau, AB, nc).get("gop_y") is False)
    check("C3 chat khong bao gio gop_y", dt.dinh_tuyen(TIN_2, CHAT).get("gop_y") is False)
    for rac in ("", "\ud800", None, "a" * 20000):
        try:
            dt.hoi_thong_tin(rac, "x")
            ok = True
        except Exception:  # noqa: BLE001
            ok = False
        check("C4 hoi_thong_tin rac khong nem loi", ok)


class DemLuu:
    user = 0


def phan_d():
    client = TestClient(appmod.app, raise_server_exceptions=False)
    bang_loi = [{"lineCode": "L1", "defect_count": 3, "defect_percent": 1.2},
                {"lineCode": "L2", "defect_count": 1, "defect_percent": 0.4}]
    # E300: the real ticket carries the frame (kiem_khung keeps it); the
    # shared fake drops every chat frame field, so D1 alone rebuilds the
    # ticket with the E5 fields the plan states.
    _original_ticket = NS["_phieu"]

    def _d1_ticket(text, plan):
        t = _original_ticket(text, plan)
        if isinstance(plan, dict) and plan.get("kind") == "chat":
            t = NS["_tp"].to_ticket({"kind": "chat", "khung": {"chu_the": "khong_ro",
                "nha_may_nguyen_van": "TMS", "tham_chieu_cau_truoc": True}})
            t["loai_cau"] = NS["_loai_chat"](text)
        return t

    NS["_phieu"] = _d1_ticket
    try:
        code, b = ask(client, "thế còn TMS ?", CHAT, "4d1", saved=NC_DJ, bang=bang_loi)
    finally:
        NS["_phieu"] = _original_ticket
    check("D1 E5 -> planner (%s %s)" % (code, b.get("intent")), code == 200 and len(Planner.requests) >= 1)
    code, b = ask(client, "cảm ơn nhé", CHAT, "4d2", saved=NC_DJ, bang=bang_loi)
    check("D2 cam on -> chat (%s)" % b.get("intent"), code == 200 and not Planner.requests)
    # GS E509/E510: routed by LLM ticket fields only (was text cue / dead E5 pin).
    # The ticket carries group_by/chieu symptom + chi_so defect_count +
    # tham_chieu, so E4 demotes it (dimension_not_in_table:symptom) to a data
    # re-query loi group_by [line, symptom]; the bare ticket below proves the
    # fields are what demote it, not the question text.
    d3_ticket = {"kind": "about_result", "args": {"factory": "TMS", "group_by": ["symptom"]},
                 "khung": {"chi_so": ["defect_count"], "tham_chieu_cau_truoc": True}}
    code, b = ask(client, "chi tiết là lỗi gì thế ?", d3_ticket, "4d3", saved=NC_LOI_HQ, bang=bang_loi)
    req = json.dumps(Planner.requests, ensure_ascii=False, default=str)
    check("D3 E4 -> planner with symptom, no gop_y (%s %s)" % (code, b.get("intent")),
          code == 200 and len(Planner.requests) >= 1 and "symptom" in req
          and (b.get("intent") or {}).get("gop_y") is not True and Dem.about == 0)
    code, b = ask(client, "chi tiết là lỗi gì thế ?", AB, "4d3ctl", saved=NC_LOI_HQ, bang=bang_loi)
    check("D3ctl bare about_result ticket -> stays about_result, 0 planner (%s %s)" % (code, b.get("intent")),
          code == 200 and not Planner.requests and Dem.about == 1)
    # E509/E312: gop_y label comes only from the LLM frame (was text cue)
    _, b_ctl = ask(client, TIN_2, AB, "4d4ctl", saved=NC_SX, bang=[{"lineCode": "L1", "qty": 5}])
    code, b = ask(client, TIN_2, {"kind": "about_result", "khung": {"loai_cau": "gop_y"}}, "4d4",
                  saved=NC_SX, bang=[{"lineCode": "L1", "qty": 5}])
    check("D4 tin 2 H-437 -> van gop_y, 0 planner; cung cau khong khung -> khong gop_y (%s)" % b.get("intent"),
          code == 200 and not Planner.requests and (b.get("intent") or {}).get("gop_y") is True
          and (b_ctl.get("intent") or {}).get("gop_y") is not True)

    # Luu tin: moi luot DUNG 1 cau nguoi dung
    ctx = appmod.context_manager
    goc = ctx.save_message

    async def dem_luu(**kw):
        if kw.get("role") == "user":
            DemLuu.user += 1
        return None

    ctx.save_message = dem_luu
    try:
        for cau, plan, nc, ten in (
                ("sản lượng theo line", {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}, {},
                 "hoi ky"),
                ("cảm ơn nhé", CHAT, NC_SX, "chat"),
                ("sản lượng hôm nay theo line", {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}},
                 {}, "data"),
                ("cảm ơn nhé", None, {}, "chat du phong")):
            DemLuu.user = 0
            code, b = ask(client, cau, plan, "4d5" + ten.replace(" ", ""), saved=nc)
            check("D5 nhanh %s: dung 1 cau nguoi dung (%d, %s %s)" % (ten, DemLuu.user, code,
                                                                       (b.get("intent") or {}).get("intent")),
                  code == 200 and DemLuu.user == 1
                  and (ten != "hoi ky" or (b.get("intent") or {}).get("intent") == "clarify"))
    finally:
        ctx.save_message = goc


def _than(src, ten):
    m = re.search(r"^def %s\(.*?(?=^\S)" % re.escape(ten), src + "\nZ", re.S | re.M)
    return m.group(0) if m else ""


def phan_e():
    goc = os.path.abspath(os.path.join(HERE, "..", "app"))
    ts_src = open(os.path.join(goc, "planner", "tool_selector.py"), encoding="utf-8").read()
    app_src = open(os.path.join(goc, "app.py"), encoding="utf-8").read()
    # HAM-CHET V1 (GS E516): ep_khoi_chat / _ep_khoi_chat removed, no production caller
    # E1/E2 read their bodies directly and were removed with them.
    check("E3 BANG_UU_TIEN co E5", any(x.get("ma") == "E5" for x in dt.BANG_UU_TIEN))
    # GS E509/E510: routed by LLM ticket fields only (was text cue / dead E5 pin).
    check("E4 app.py calls route_chat_by_ticket( once, never ep_khoi_chat(",
          app_src.count("route_chat_by_ticket(") == 1 and app_src.count("ep_khoi_chat(") == 0)
    check("E5 save_message role user chi qua co _da_luu_cau",
          all("_da_luu_cau" in app_src[max(0, m.start() - 300):m.start()]
              for m in re.finditer(r'role="user"', app_src)))


# ============================================================================ F. luot 2: tang 6 + kiem_ky_thuat
KHOA_THO = ("defect_count", "actual_production_qty", "defect_percent", "plan_attainment_percent", "op_pct",
            "lineCode", "oee_pct")


def _khoa_json(s):
    return set(re.findall(r'"([^"]+)"\s*:', s))


def phan_f():
    from app.ai import kiem_so, nhan_dinh, synthesis as S
    from app.ai import llm_router

    for ten in ("SYSTEM_PROMPT_VI", "QA_SYSTEM_PROMPT_VI"):
        v = getattr(S, ten)
        check("F1 %s co luat tang 6, khong 'câu truy vấn'" % ten, S._LUAT_TANG_6_VI in v and "câu truy vấn" not in v)
    for ten in ("SYSTEM_PROMPT_EN", "QA_SYSTEM_PROMPT_EN"):
        v = getattr(S, ten)
        check("F1 %s co luat tang 6, khong 'next query'" % ten, S._LUAT_TANG_6_EN in v and "next query" not in v)
    src = open(S.__file__, encoding="utf-8").read()
    check("F2 synthesis.py 0 'câu truy vấn' / 'next query'", "câu truy vấn" not in src and "next query" not in src)
    than = _than(src, "_rows_for_prompt")
    check("F3 _rows_for_prompt: moi json.dumps qua _dumps_nhan", than and "json.dumps(" not in than
          and than.count("_dumps_nhan(") >= 5)
    rows = [{"lineCode": "L%02d" % i, "date": "2026-10-%02d" % (i % 28 + 1), "defect_count": i,
             "actual_production_qty": 100 + i, "defect_percent": 1.5, "plan_attainment_percent": 90.0, "op_pct": 95.0,
             "lineName": "Line so %d dai dai dai" % i, "productionStatusLabels": "Dang chay"} for i in range(300)]
    for vi in (True, False):
        for mc in (10 ** 7, 60000, 20000, 3000, 400):
            t, _note = S._rows_for_prompt([dict(r) for r in rows], mc, vi)
            k = _khoa_json(t)
            check("F4 _rows_for_prompt vi=%s max=%d khong khoa tho (%s)" % (vi, mc, sorted(k & set(KHOA_THO))),
                  not (k & set(KHOA_THO)))
    t, _ = S._rows_for_prompt([{"lineCode": "L1", "defect_count": 3}], 10 ** 6, True)
    check("F5 nhan VI + gia tri giu nguyen (%s)" % t, json.loads(t) == [{"Mã line": "L1", "Số lỗi": 3}])
    t, _ = S._rows_for_prompt([{"lineCode": "L1", "defect_count": 3}], 10 ** 6, False)
    check("F5b nhan EN (%s)" % t, json.loads(t) == [{"Line": "L1", "Defects": 3}])
    t, _ = S._rows_for_prompt([{"oa_pct": 1, "availability_pct": 2, "OA %": 3, "x_y": 4}], 10 ** 6, True)
    check("F6 nhan trung khong mat cot (%s)" % t, sorted(json.loads(t)[0].values()) == [1, 2, 3, 4])
    for rac in ([], None, [1, "a", None], [{"\ud800": 1}], [{}]):
        try:
            S._rows_for_prompt(rac, 1000, True)
            ok = True
        except Exception:  # noqa: BLE001
            ok = False
        check("F7 rows rac %r khong nem loi" % (rac,), ok)
    notes = "\n".join(S._column_notes([{"lineCode": "L1", "op_pct": 130, "oa_pct": 90, "loss_minutes": 5}], True))
    check("F8 _column_notes khong ten cot ky thuat (%s)" % notes[:200],
          not re.search(r"\b(op_pct|oa_pct|lineCode|loss_minutes|work_minutes)\b", notes) and "OP %" in notes)
    check("F9 nhan_dinh._nhan_cot", nhan_dinh._nhan_cot("lineCode", True) == "Mã line"
          and nhan_dinh._nhan_cot("lineCode", False) == "Line" and nhan_dinh._nhan_cot(None, True) == "None")

    # _chat_via_llm: prompt co luat tang 6 + ten nha may tu env
    bat = []

    def ghi(messages, *a, **kw):
        bat.append(messages)
        return "TRA LOI GIA"

    goc_route = llm_router.route_llm
    llm_router.route_llm = ghi
    try:
        client = TestClient(appmod.app, raise_server_exceptions=False)
        ask(client, "xin chào", CHAT, "4df1")
    finally:
        llm_router.route_llm = goc_route
    sp = str(bat[-1][0]["content"]) if bat else ""
    check("F10 prompt chat co luat tang 6 + ten nha may tu env (%s)" % sp[-300:],
          S._LUAT_TANG_6_EN in sp and re.search(r"Valid factory names[^\n]*DJVN[^\n]*TMS", sp) is not None)

    # kiem_ky_thuat
    kt = kiem_so.kiem_ky_thuat
    for cau in ("Bạn gõ:\n```sql\nSELECT * FROM t\n```", "thử SELECT line, qty FROM bang WHERE x", "``` SQL\nx"):
        check("F11 bat SQL %r" % cau[:30], kt(cau)["sql"] is True)
    r = kt("Line MO01 có defect_count cao, op_pct 95")
    check("F12 bat cot ky thuat (%s)" % r, r["cot"] == ["defect_count", "op_pct"] and r["sql"] is False)
    r = kt("OEE % của Line MO01 là 95. Please select a line from the list. Model A, Tháng 9.")
    check("F13 khong co 'OEE %%', 'Line', 'MO01', 'select ... from' thuong (%s)" % r, r == {"sql": False, "cot": []})
    r = kt("cột fooBar_x tăng", {"rows": [[{"fooBar_x": 1}]]})
    check("F14 khoa rows nguon (%s)" % r, r["cot"] == ["fooBar_x"])
    for rac in (None, "", 123, "\ud800", "a" * 30000, ["x"]):
        check("F15 rac %r -> rong" % (str(rac)[:8],), kt(rac, "rac") == {"sql": False, "cot": []}
              or kt(rac, "rac")["sql"] is False)
    kiem_so.begin()
    rec = kiem_so.ban_ghi({"chat_text": "defect_count là 3"}, "q", "r")
    check("F16 ban_ghi co ky_thuat (%s)" % (rec or {}).get("ky_thuat"),
          (rec or {}).get("ky_thuat") == {"sql": False, "cot": ["defect_count"]})


def phan_g():
    """Luot 4: cau can cong cu CHUA CO -> abstain chua_co_cong_cu + cau template, Groq <= 1 (select chay truoc gate), 0 planner, 0 MES; cau co cong cu giu nguyen."""
    from app.planner import domain_registry as DR
    from app.ai import synthesis as S
    # GS E405: pre-LLM no-tool gate retired; ts.tra_loi_chua_co_cong_cu was deleted (see the note in
    # tool_selector.py) because the live B70a gate in app.py reads the LLM ticket instead (E326).
    # Removal pin, same as test_ko_unsupported_reply.py: the attribute must stay absent.
    check("G0 retired gate tra_loi_chua_co_cong_cu is absent", not hasattr(ts, "tra_loi_chua_co_cong_cu"))
    H1860 = "kiểm tra giúp a máy airleak test 1 từ lúc 19h04 đến 20h04 có bao nhiêu số serial lên hệ thống"
    # Retired: the old G1 / G2 / G3 / G5 cases called the deleted gate directly (measure keys dem_serial /
    # thong_so_may, the fixed vi / en "not supported yet" reply text, and the negative table). Those keys
    # and that fixed text have no live equivalent: a serial question without a machine and a machine-
    # parameter question now flow through the LLM ticket and the services (guarded end to end in
    # test_b66_noi.py and test_ko_unsupported_reply.py). The khung_gio part of G1 does survive in the
    # live B70a gate, so it is re-asserted here on that path (E320 / E326: only a dem_serial ticket
    # exempts a time-window question; no ticket or another tool's ticket is still blocked).
    check("G1a B70a: H1860 khong phieu -> chan khung_gio (%s)" % (appmod._ly_do_chan_ca(H1860, None, {}),),
          appmod._ly_do_chan_ca(H1860, None, {}) == "chua_co_cong_cu:khung_gio")
    check("G1b B70a: H1860 phieu dem_serial -> khong chan",
          appmod._ly_do_chan_ca(H1860, {"tool": "dem_serial"}, {}) is None)
    check("G1c B70a: H1860 phieu san_luong -> van chan khung_gio",
          appmod._ly_do_chan_ca(H1860, {"tool": "san_luong"}, {}) == "chua_co_cong_cu:khung_gio")
    check("G1d B70a: san luong khung gio -> chan", appmod._ly_do_chan_ca(
        "sản lượng line CA01 từ 8:00 - 17:30 hôm nay", None, {}) == "chua_co_cong_cu:khung_gio")
    check("G1e B70a: dung may khung gio -> chan", appmod._ly_do_chan_ca(
        "dừng máy từ 13h đến 15h hôm qua", None, {}) == "chua_co_cong_cu:khung_gio")
    check("G1f B70a: san luong ca ngay -> khong chan",
          appmod._ly_do_chan_ca("sản lượng hôm nay TMS", None, {}) is None)
    # G4 kept on the live registry classifier the deleted gate was built on: garbage input must not raise.
    for rac in (None, "", "   ", 123, ["serial"], "\ud800 bao nhiêu serial", "a" * 30000,
                "bao nhiêu serial " + "1h-" * 3000):
        try:
            r = DR.chua_co_cong_cu(rac)
            check("G4 rac %r khong nem (%s)" % (str(rac)[:12], (r or {}).get("khoa") if isinstance(r, dict) else r), True)
        except Exception as e:  # noqa: BLE001
            check("G4 rac %r khong nem: %s" % (str(rac)[:12], e), False)
    # Theo lop, khong theo danh sach: cong cu ghi khoa trong ho_tro / group_by -> muc tu tat
    check("G6 da_co chua khoa -> None", DR.chua_co_cong_cu(H1860, {"dem_serial", "khung_gio"}) is None
          and DR.chua_co_cong_cu(H1860, {"dem_serial"})["khoa"] == "khung_gio")
    # G7 / G7b kept on the live key registry: khoa_cong_cu_da_co reads tools(), so a tool that supports
    # dem_serial and groups by khung_gio adds both keys (the deleted gate consulted the same set).
    goc = ts.tools
    try:
        ts.tools = lambda: goc() + [{"name": "dem_serial_tool", "entity": "serial", "ho_tro": ["dem_serial"],
                                    "group_by": ["khung_gio"]}]
        check("G7 them cong cu ho_tro dem_serial + group_by khung_gio -> khoa da co co ca hai",
              {"dem_serial", "khung_gio"} <= ts.khoa_cong_cu_da_co())
    finally:
        ts.tools = goc
    check("G8 khoa_cong_cu_da_co hien tai khong co 3 khoa lop",
          not ({"dem_serial", "khung_gio", "thong_so_may"} & ts.khoa_cong_cu_da_co()))
    # ReDoS: chuoi dai 2000 ky tu toan so / h, do tren bo phan loai registry con song (cung dau vao cong da xoa dung)
    import time as _t
    t0 = _t.time()
    DR.chua_co_cong_cu("19h" * 160 + " " + "1:" * 400 + " bao nhieu " * 30, ts.khoa_cong_cu_da_co())
    check("G9 ReDoS < 1 s (%.2f)" % (_t.time() - t0), _t.time() - t0 < 1.0)
    # Luat tang 6: cam "cung cap du lieu" trong ca 5 prompt (VI + EN) va prompt chat
    check("G10 luat tang 6 VI cam cung cap du lieu", "KHÔNG BAO GIỜ đề nghị người dùng cung cấp dữ liệu"
          in S._LUAT_TANG_6_VI and "chưa hỗ trợ" in S._LUAT_TANG_6_VI)
    check("G10b luat tang 6 EN", "NEVER ask the user to provide data" in S._LUAT_TANG_6_EN)
    for ten in ("SYSTEM_PROMPT_VI", "QA_SYSTEM_PROMPT_VI"):
        check("G11 %s co cau cam" % ten, "cung cấp dữ liệu" in getattr(S, ten))
    for ten in ("SYSTEM_PROMPT_EN", "QA_SYSTEM_PROMPT_EN"):
        check("G11 %s co cau cam" % ten, "provide data" in getattr(S, ten))

    # Qua /analyze (live B70a gate): abstain chua_co_cong_cu:khung_gio, 0 planner, 0 MES; luu dung 1 cau
    # nguoi dung; khong co bang.
    # GS E300 (G12a/b): one-brain select runs before the gate (E320); reply from cau_khung_gio template.
    # The selector runs first, so exactly one Groq call (the select) is the correct design, not 0.
    # The expected text is rendered from the shared template, never a hardcoded string: the live gate
    # prepends the B76 "khung chua toi" prefix (dau_hieu_ca.cau_khung_chua_toi) when the window has
    # not arrived yet, so the expectation renders that prefix plus the template, as the gate does.
    # The thong_so_may entry of the old loop is retired: no live gate blocks a machine-parameter
    # question any more, it reaches the planner like the G13 case below.
    client = TestClient(appmod.app, raise_server_exceptions=False)
    ctx = appmod.context_manager
    goc_luu = ctx.save_message

    async def dem_luu(**kw):
        if kw.get("role") == "user":
            DemLuu.user += 1
        return None

    ctx.save_message = dem_luu
    try:
        from app.planner import dau_hieu_ca
        KG = "sản lượng line CA01 từ 8:00 - 17:30 hôm nay"
        for cau, nc in ((KG, {}), (KG, NC_SX)):
            DemLuu.user = 0
            NS["Groq"].goi = 0
            _ct = dau_hieu_ca.cau_khung_chua_toi(cau, "vi")
            _mau = (_ct + "\n" + dau_hieu_ca.cau_khung_gio("vi")) if _ct else dau_hieu_ca.cau_khung_gio("vi")
            code, b = ask(client, cau, {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}, "4g", saved=nc)
            txt = str(b.get("chat_text") or "")
            check("G12 /analyze %r: B70a chan khung gio, abstain chua_co_cong_cu:khung_gio, Groq <= 1, 0 planner/MES, 0 dong, luu 1 cau (%s %s %d %d %d)"
                  % (cau[:25], code, (b.get("abstain") or {}).get("reason"), NS["Groq"].goi, len(Planner.requests),
                     DemLuu.user),
                  code == 200 and txt == _mau
                  and (b.get("abstain") or {}).get("reason") == "chua_co_cong_cu:khung_gio"
                  and NS["Groq"].goi <= 1
                  and not Planner.requests and Dem.mes == 0
                  and not (b.get("planner_result") or {}).get("data") and DemLuu.user == 1)
        # am qua /analyze: cau co cong cu van toi planner
        code, b = ask(client, "sản lượng hôm nay TMS", {"kind": "data", "tool": "san_luong",
                                                         "args": {"factory": "TMS"}}, "4g2")
        check("G13 cau co cong cu van toi planner (%s)" % code, code == 200 and len(Planner.requests) >= 1)
    finally:
        ctx.save_message = goc_luu


if __name__ == "__main__":
    import logging

    logging.disable(logging.CRITICAL)
    install()
    try:
        phan_b()
        phan_c()
        phan_d()
        phan_e()
        phan_f()
        phan_g()
    finally:
        restore()
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
