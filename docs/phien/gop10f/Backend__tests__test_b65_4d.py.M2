# -*- coding: utf-8 -*-
"""B65-4d — hoi thoai 1859 (15/10): "thế còn TMS ?" bi hieu la Transportation, "chi tiết là lỗi gì thế ?" ra gop_y 0 dong.

A. E5 tool_selector.ep_khoi_chat (ham thuan): chat + phien co bang + cau doi nha may / ky / loai du lieu -> None
   (du phong); xa giao / cau nhac lai dung bang / phien chua co bang -> giu chat. Bien the dau / hoa / khoang trang,
   dau vao rac (rong, 20.000 ky tu, surrogate, ctx rac) khong nem loi.
B. E4 (chieu duoc hoi bang dang cau hoi, khoa ontology dimensions.*.dang_hoi): about_result tren bang loi theo line
   -> ke hoach data loi + symptom, nha may / ky ngu canh; bang da co symptom -> giu about_result; cau dau phien
   "hom qua TMS co loi gi khong" KHONG tu chia theo symptom.
C. Nhan gop_y: tin 2 H-437 van gop_y; cau hoi thong tin (gi / nao / chi tiet / co chieu) khong.
D. Via /analyze (fake Groq / planner / Redis / DB): E5 (LLM chat choice) stays chat, 0 planner (1B.5);
   E4 (detail question) -> chat at select, 0 planner, about 1, no symptom; each turn saves exactly
   1 user message (ask-back, chat, data branches).
E. Guards: E5 writes no hardcoded factory name; BANG_UU_TIEN has E5; E4 is a behaviour check
   (LLM chat stays chat, 0 planner) instead of the old source pin.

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


def _e5(cau, nc, plan=CHAT):
    """'du_phong' khi E5 tra None, 'chat' khi giu nguyen."""
    r = ts.ep_khoi_chat(dict(plan) if isinstance(plan, dict) else plan, cau, nc)
    return "du_phong" if r is None else str((r or {}).get("kind") if isinstance(r, dict) else r)


def phan_a():
    # Cau doi nha may / ky -> du phong (moi cach goi, dau / hoa / khoang trang)
    for cau, nc in (("thế còn TMS ?", NC_DJ), ("the con TMS ?", NC_DJ), ("THẾ CÒN tms ?", NC_DJ),
                    ("  thế   còn   TMS   ?  ", NC_DJ), ("TMS", NC_DJ), ("thế còn DJVN1?", NC_TMS),
                    ("dj vn thì sao", NC_TMS), ("DJVN", NC_TMS), ("hôm qua thì sao", NC_TMS),
                    ("thế hôm qua ?", NC_TMS), ("the hom qua ?", NC_DJ), ("ý mình là nhà máy TMS ấy", NC_DJ),
                    ("thế còn sản lượng?", NC_TMS), ("còn sản lượng thì sao", NC_TMS),
                    ("thế còn\xa0TMS ?", NC_DJ), ("​thế còn TMS﻿", NC_DJ), ("how about TMS?", NC_DJ),
                    ("what about yesterday?", NC_TMS),
                    ("thế còn TMS ?", {"last_time_from": HOM_NAY, "last_time_to": HOM_NAY})):
        check("A1 %r tren %s -> du phong (%s)" % (cau, nc.get("factory_code"), _e5(cau, nc)), _e5(cau, nc) == "du_phong")
    # Luat chu SP (E5a): cau co ten nha may KHAC + phien dang co bang -> khong bao gio la chat, ke ca cau trong nhu
    # hoi nghia / cam on (dieu phoi chot sau tester 15/10, khoa hanh vi co chu y)
    for cau in ("TMS là gì", "cảm ơn TMS nhé"):
        check("A1b %r tren bang DJVN -> du phong (luat: ten nha may + co bang = data)" % cau,
              _e5(cau, NC_DJ) == "du_phong")
    # Giu chat
    giu = [("cảm ơn", NC_DJ), ("thế còn bạn?", NC_DJ), ("may quá", NC_DJ), ("line này đẹp", NC_DJ),
           ("xin lỗi nhé", NC_SX), ("cảm ơn nhé", NC_TMS), ("Sun lỗi à?", NC_SX), ("máy chủ bị lỗi?", NC_SX),
           ("sản lượng thế nào rồi bạn ơi?", {"factory_code": "TMS", "last_entity": "defect",
                                              "last_time_from": HOM_NAY, "last_time_to": HOM_NAY}), ("ok", NC_TMS), ("bạn là ai?", NC_TMS),
           (TIN_2, NC_SX),                         # nhac lai dung bang dang xem: gop y, khong truy van
           ("thế còn TMS ?", NC_TMS),              # cung nha may voi bang
           ("hôm nay thì sao", NC_TMS),            # cung ky voi bang
           ("TMS là gì", {}), ("TMS là gì", None), ("thế còn TMS ?", {"factory_code": "DJVN"}),
           ("", NC_DJ), ("   ", NC_DJ), ("a" * 20000, NC_DJ), ("TMS " * 5000, NC_DJ), ("\ud800", NC_DJ),
           ("TMS \ud800 ?", {"x": 1}), ("😀" * 300, NC_DJ), ("thế còn TMS ?", "rac"), ("thế còn TMS ?", [])]
    for cau, nc in giu:
        try:
            k = _e5(cau, nc)
        except Exception as e:  # noqa: BLE001
            k = "NEM:" + type(e).__name__
        check("A2 %r ctx %r -> giu chat (%s)" % (cau[:30], str(nc)[:40], k), k == "chat")
    # Bo chon khong noi chat -> E5 khong dung
    for plan in (AB, {"kind": "data", "tool": "san_luong"}, None, "x", {"kind": None}):
        r = ts.ep_khoi_chat(plan, "thế còn TMS ?", NC_DJ)
        check("A3 plan %r -> tra nguyen" % (plan,), r == plan)
    # E3 (luot quet) khong doi o day
    cau_kho = "lượt quét hôm qua thì sao?"
    check("A4 chu de chi kho (%s) -> giu chat" % ts_reg().chu_de_chi_kho(cau_kho),
          ts_reg().chu_de_chi_kho(cau_kho) is not True or _e5(cau_kho, NC_DJ) == "chat")


def _tool_loi():
    return next((x for x in ts.tools() if x.get("entity") == "defect"), {})


def phan_b():
    tl = _tool_loi()
    check("B0 co cong cu loi chia theo symptom", "symptom" in (tl.get("group_by") or []))
    for cau in ("chi tiết là lỗi gì thế ?", "chi tiet la loi gi the ?", "lỗi gì vậy", "LỖI GÌ VẬY",
                "what defects?", "Which defects", "loại lỗi nào", "  chi  tiết là lỗi   gì thế ?  "):
        plan, ly_do = ts.chinh_theo_bang_cu(dict(AB), cau, NC_LOI_HQ, COT_LOI_LINE)
        a = (plan or {}).get("args") or {}
        ok = (isinstance(plan, dict) and plan.get("kind") == "data" and plan.get("entity") == "defect"
              and "symptom" in (a.get("group_by") or []) and a.get("factory") == "TMS"
              and (a.get("from"), a.get("to")) == (_HQ["from"], _HQ["to"]))
        check("B1 %r bang loi theo line -> loi + symptom, TMS, hom qua (%s %s)" % (cau, ly_do, plan), ok)
        # Ngu canh khong co cot (khong doc duoc bang) -> van theo last_group_by
        plan2, _ = ts.chinh_theo_bang_cu(dict(AB), cau, NC_LOI_HQ, None)
        check("B2 %r cot None -> data symptom" % cau,
              (plan2 or {}).get("kind") == "data" and "symptom" in ((plan2 or {}).get("args") or {}).get("group_by", []))
    # Giu chieu cu cua bang (chu SP: "loi theo symptom + line"), ten chieu hay ten cot deu duoc
    for nc, cot, muon in ((NC_LOI_HQ, COT_LOI_LINE, ["line", "symptom"]),
                          (dict(NC_LOI_HQ, last_group_by=["lineCode"]), None, ["line", "symptom"]),
                          (dict(NC_LOI_HQ, last_group_by="line"), None, ["line", "symptom"]),
                          (dict(NC_LOI_HQ, last_group_by=[]), ["lineCode", "defect_count"], ["line", "symptom"]),
                          (dict(NC_LOI_HQ, last_group_by=[]), ["defect_count", "defect_percent"], ["symptom"]),
                          (dict(NC_LOI_HQ, last_group_by=["date"]), None, ["symptom"]),
                          (dict(NC_LOI_HQ, last_group_by=["month", "line"]), None, ["line", "symptom"])):
        plan, _ = ts.chinh_theo_bang_cu(dict(AB), "chi tiết là lỗi gì thế ?", nc, cot)
        gb = ((plan or {}).get("args") or {}).get("group_by")
        check("B2b gb ngu canh %r cot %r -> %s (%s)" % (nc.get("last_group_by"), cot, muon, gb), gb == muon)
    # Bang da co symptom -> giu about_result
    for cot, nc in ((["symptom", "defect_count"], NC_LOI_HQ), (None, dict(NC_LOI_HQ, last_group_by=["symptom"]))):
        plan, ly_do = ts.chinh_theo_bang_cu(dict(AB), "chi tiết là lỗi gì thế ?", nc, cot)
        check("B3 bang co symptom -> about_result (%s %s)" % (plan, ly_do),
              (plan or {}).get("kind") == "about_result" and ly_do is None)
    # Bang dang loc line -> khong dung plan (luong cu)
    plan, ly_do = ts.chinh_theo_bang_cu(dict(AB), "lỗi gì vậy", dict(NC_LOI_HQ, line_codes=["MO01"]), COT_LOI_LINE)
    check("B4 bang dang loc line -> None (luong cu) (%s %s)" % (plan, ly_do), plan is None and ly_do == "chieu:symptom")
    # Cau dau phien: khong tu chia symptom (khoa dang_hoi tach khoi synonyms)
    reg = ts_reg()
    check("B5 parse_group_by cau dau phien khong co symptom",
          "symptom" not in reg.parse_group_by("hôm qua TMS có lỗi gì không"))
    p = ts.reconcile_with_text({"kind": "data", "tool": tl.get("name"), "entity": "defect", "args": {"factory": "TMS"}},
                               "hôm qua TMS có lỗi gì không", {})
    check("B6 reconcile cau dau phien khong them symptom (%s)" % p.get("args"),
          "symptom" not in (p.get("args") or {}).get("group_by", []))
    check("B7 parse_chieu_hoi", reg.parse_chieu_hoi("chi tiết là lỗi gì thế ?") == ["symptom"]
          and reg.parse_chieu_hoi("cảm ơn") == [] and reg.parse_chieu_hoi("") == [] and reg.parse_chieu_hoi(None) == [])
    for rac in ("", "\ud800", "a" * 20000, None):
        try:
            ts.chinh_theo_bang_cu(dict(AB), rac, NC_LOI_HQ, COT_LOI_LINE)
            ts._plan_chieu_moi("symptom", rac, NC_LOI_HQ)
            ts._plan_chieu_moi(None, "x", None)
            ok = True
        except Exception:  # noqa: BLE001
            ok = False
        check("B8 rac %r khong nem loi" % (str(rac)[:8],), ok)


def ts_reg():
    from app.planner.domain_registry import get_registry
    return get_registry()


def phan_c():
    # G2: expectation follows current rule (GS E500 pattern) — gop_y comes from khung.loai_cau.
    _c1 = dt.dinh_tuyen(TIN_2, AB)
    check("C1 tin 2 H-437 about_result -> tuyen about_result, gop_y False",
          _c1.get("tuyen") == "about_result" and _c1.get("gop_y") is False)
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
    code, b = ask(client, "thế còn TMS ?", CHAT, "4d1", saved=NC_DJ, bang=bang_loi)
    # 1B.5: expectation follows current rule (GS E500 pattern) — LLM choosing chat is chat
    # ('nothing overrides LLM'); ep_khoi_chat is never called, 0 planner, 0 about.
    check("D1 E5 -> chat, 0 planner, 0 about (%s %s)" % (code, b.get("intent")),
          code == 200 and not Planner.requests and Dem.about == 0
          and (b.get("intent") or {}).get("intent") == "chat"
          and (b.get("intent") or {}).get("source") == "rewriter"
          and (b.get("intent") or {}).get("tuyen") == "chat")
    code, b = ask(client, "cảm ơn nhé", CHAT, "4d2", saved=NC_DJ, bang=bang_loi)
    check("D2 cam on -> chat (%s)" % b.get("intent"), code == 200 and not Planner.requests)
    code, b = ask(client, "chi tiết là lỗi gì thế ?", AB, "4d3", saved=NC_LOI_HQ, bang=bang_loi)
    req = json.dumps(Planner.requests, ensure_ascii=False, default=str)
    # G2: expectation follows current rule (GS E500 pattern) — about_result with no table to answer
    # from is answered as chat at select: 0 planner, about 1, request carries no symptom.
    check("D3 E4 -> chat at select, 0 planner, about 1, no symptom (%s %s)" % (code, b.get("intent")),
          code == 200 and not Planner.requests and "symptom" not in req
          and (b.get("intent") or {}).get("gop_y") is not True and Dem.about == 1
          and (b.get("intent") or {}).get("intent") == "chat"
          and (b.get("intent") or {}).get("tuyen") == "about_result")
    code, b = ask(client, TIN_2, AB, "4d4", saved=NC_SX, bang=[{"lineCode": "L1", "qty": 5}])
    # G2: expectation follows current rule (GS E500 pattern) — same as C1: not gop_y, so no
    # [GopY] log; answered as chat at select, 0 planner, about 1.
    check("D4 tin 2 H-437 -> not gop_y, chat at select, 0 planner, about 1 (%s)" % b.get("intent"),
          code == 200 and not Planner.requests
          and not any(m.startswith("[GopY]") for m in BatLog.dong)
          and Dem.about == 1 and (b.get("intent") or {}).get("tuyen") == "about_result")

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
    e5 = _than(ts_src, "_ep_khoi_chat") + _than(ts_src, "ep_khoi_chat")
    code = "\n".join(ln.split("#")[0] for ln in e5.splitlines() if not ln.strip().startswith(("#", '"')))
    # B65-7 luot 2: ten nha may qua mot cua thuc_the (_ten_nha_may_trong) thay cho _ten_nha_may_re
    check("E1 E5 co than ham", "_ten_nha_may_re()" in e5 or "_ten_nha_may_trong(" in e5)
    check("E2 E5 khong viet cung TMS / DJVN / FAC01", not re.search(r"TMS|DJVN|FAC01", code))
    check("E3 BANG_UU_TIEN co E5", any(x.get("ma") == "E5" for x in dt.BANG_UU_TIEN))
    # E4 (1B.5, S2 decision): the old source pin is dropped; behaviour is checked instead — an
    # LLM chat choice stays chat with 0 planner calls (tuyen/planner count).
    _client = TestClient(appmod.app, raise_server_exceptions=False)
    _code, _b = ask(_client, "thế còn TMS ?", CHAT, "4e1", saved=NC_DJ,
                    bang=[{"lineCode": "L1", "defect_count": 3, "defect_percent": 1.2}])
    check("E4 1B.5 LLM chat stays chat, 0 planner (%s %s)" % (_code, _b.get("intent")),
          _code == 200 and not Planner.requests and (_b.get("intent") or {}).get("tuyen") == "chat")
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
    """Round 4: B70a gate (app._ly_do_chan_ca) on the LLM ticket — clock-window questions are
    blocked with reason chua_co_cong_cu:khung_gio (reply text from khung_tra_loi dh_khung_gio),
    single-shift questions with ca_chua_tach; questions with a tool, or served by dem_serial,
    reach the planner. G12 is HELD, see the note there."""
    from app.planner import domain_registry as DR
    from app.ai import synthesis as S
    from app.planner import dau_hieu_ca

    def f(cau, locale="vi"):
        # B70a: the live gate is app._ly_do_chan_ca (tool_selector.tra_loi_chua_co_cong_cu was
        # deleted, GS E405). It returns a reason code; the reply text comes from khung_tra_loi
        # via dau_hieu_ca, exactly like the live _tra_chan_ca path in app.py.
        ly_do = appmod._ly_do_chan_ca(cau, None, {}, None)
        if ly_do is None:
            return None
        khoa = ly_do.split(":", 1)[1] if ly_do.startswith("chua_co_cong_cu:") else ly_do
        if khoa == "khung_gio":
            return (khoa, dau_hieu_ca.cau_khung_gio(locale))
        return (khoa, dau_hieu_ca.cau_huong_dan(locale))
    H1860 = "kiểm tra giúp a máy airleak test 1 từ lúc 19h04 đến 20h04 có bao nhiêu số serial lên hệ thống"
    co = [
        # B70a: expectation follows current rule (GS E500 pattern) — a clock-window question is
        # blocked with khung_gio unless the ticket says dem_serial serves it (RULEONLY-V2);
        # dem_serial / thong_so_may alone are not clock windows, so the gate lets them through.
        (H1860, "khung_gio"),
        ("kiểm tra giúp a máy airleak test 1 từ lúc 19h04 đến 20h04 ngày 15/10/2026 có bao nhiêu số serial lên "
         "hệ thống", "khung_gio"),
        ("KIEM TRA MAY AIRLEAK CO BAO NHIEU SO SERIAL", None),
        ("how many serial numbers passed machine X today?", None),
        ("bao nhiêu serial", None), ("how many serials today", None),
        # co thuoc do loi nhung bo loc khung gio chua co -> van chan (lop filter khong bi bo qua)
        ("số lượng serial lỗi từ 8h đến 9h hôm qua", "khung_gio"),
        ("số lượt sản phẩm qua máy ép 2 hôm nay", None),
        ("dừng máy từ 13h đến 15h hôm qua", "khung_gio"),
        ("sản lượng line CA01 từ 8:00 - 17:30 hôm nay", "khung_gio"),
        ("sản lượng\xa0từ 19h04​ đến 20h04 hôm nay", "khung_gio"),
        ("output from 7pm to 9:00 today", "khung_gio"),  # B70a: the reader sees the window
        ("thông số máy ép 3 hôm nay", None),
        ("nhiệt độ của máy sấy 2 hôm qua", None),
        ("machine parameters of press 3", None),
    ]
    for cau, muon in co:
        r = f(cau, "vi")
        check("G1 %r -> %s (%s)" % (cau[:45], muon, r and r[0]), (r[0] if r else None) == muon)
        if r:
            # B70a: expectation follows current rule (GS E500 pattern) — the reply text is the
            # khung_tra_loi dh_khung_gio template (checked by key, never pinned verbatim).
            check("G2 %r: reason khung_gio, text from dh_khung_gio, no 'cung cấp dữ liệu'" % cau[:30],
                  r[0] == "khung_gio" and r[1] == dau_hieu_ca.cau_khung_gio("vi")
                  and "cung cấp" not in r[1])
    # B70a RULEONLY-V2: the same H1860 question is NOT blocked when the ticket says dem_serial
    # serves it — the dem_serial service reads the time window itself.
    check("G1b H1860 with dem_serial ticket -> None (exempt)",
          appmod._ly_do_chan_ca(H1860, {"tool": "dem_serial"}, {}, None) is None)
    # am: cau co cong cu (ca / ngay / truy vet / luot quet kho / thong so ky thuat da co luat rieng) khong bi chan
    for cau in ("sản lượng hôm nay TMS",
                "truy vết serial ABC123 có bao nhiêu", "có bao nhiêu lượt quét tem tháng 9",
                "ngày hôm nay 15/10/2026", "lỗi từ 1/10 đến 5/10", "sản lượng từ tháng 7 đến tháng 9",
                "OEE 24h qua", "thông số kỹ thuật máy ép", "máy quét hỏng bao nhiêu lần", "serial là gì",
                "xin chào", "từ 2025 đến 2026 sản lượng",
                # chu "serial" kem thuoc do cong cu hien co tra duoc (so loi / san luong) -> khong chan
                "số lượng serial lỗi hôm qua", "serial bị lỗi tuần này", "có bao nhiêu serial bị lỗi hôm qua",
                "sản lượng serial hôm nay bao nhiêu"):
        check("G3 co cong cu / khong chac -> None: %r (%s)" % (cau, f(cau)), f(cau) is None)
    # B70a: expectation follows current rule (GS E500 pattern) — a single-shift window the calendar
    # cannot split is blocked with ca_chua_tach.
    for cau in ("sản lượng ca 1 từ 6h đến 14h", "sản lượng ca1 từ 6h đến 14h", "sản lượng theo ca 06:00-14:00"):
        check("G3b single shift window -> ca_chua_tach: %r (%s)" % (cau, f(cau)),
              (f(cau) or (None,))[0] == "ca_chua_tach")
    for rac in (None, "", "   ", 123, ["serial"], "\ud800 bao nhiêu serial", "a" * 30000,
                "bao nhiêu serial " + "1h-" * 3000):
        try:
            r = f(rac)
            check("G4 rac %r khong nem (%s)" % (str(rac)[:12], r and r[0]), True)
        except Exception as e:  # noqa: BLE001
            check("G4 rac %r khong nem: %s" % (str(rac)[:12], e), False)
    # tieng Anh
    # B70a: expectation follows current rule (GS E500 pattern) — reason key checked, EN text is the
    # khung_tra_loi dh_khung_gio template (never pinned verbatim).
    r = f("output of line CA01 from 8:00 - 17:30 today", "en")
    check("G5 en: reason khung_gio, text from dh_khung_gio",
          bool(r) and r[0] == "khung_gio" and r[1] == dau_hieu_ca.cau_khung_gio("en"))
    # Theo lop, khong theo danh sach: cong cu ghi khoa trong ho_tro / group_by -> muc tu tat
    check("G6 da_co chua khoa -> None", DR.chua_co_cong_cu(H1860, {"dem_serial", "khung_gio"}) is None
          and DR.chua_co_cong_cu(H1860, {"dem_serial"})["khoa"] == "khung_gio")
    goc = ts.tools
    try:
        ts.tools = lambda: goc() + [{"name": "dem_serial_tool", "entity": "serial", "ho_tro": ["dem_serial"],
                                    "group_by": ["khung_gio"]}]
        # B70a: expectation follows current rule (GS E500 pattern) — the gate reads only the LLM
        # ticket, never the tool registry, so registering a tool does not lift the block.
        check("G7 extra dem_serial tool -> H1860 still blocked khung_gio (%s)" % (f(H1860),),
              (f(H1860) or (None,))[0] == "khung_gio")
        check("G7b group_by khung_gio -> still blocked khung_gio",
              (f("dừng máy từ 13h đến 15h hôm qua") or (None,))[0] == "khung_gio")
    finally:
        ts.tools = goc
    check("G8 khoa_cong_cu_da_co hien tai khong co 3 khoa lop",
          not ({"dem_serial", "khung_gio", "thong_so_may"} & ts.khoa_cong_cu_da_co()))
    # ReDoS: chuoi dai 2000 ky tu toan so / h
    import time as _t
    t0 = _t.time()
    f("19h" * 160 + " " + "1:" * 400 + " bao nhieu " * 30)
    check("G9 ReDoS < 1 s (%.2f)" % (_t.time() - t0), _t.time() - t0 < 1.0)
    # Luat tang 6: cam "cung cap du lieu" trong ca 5 prompt (VI + EN) va prompt chat
    check("G10 luat tang 6 VI cam cung cap du lieu", "KHÔNG BAO GIỜ đề nghị người dùng cung cấp dữ liệu"
          in S._LUAT_TANG_6_VI and "chưa hỗ trợ" in S._LUAT_TANG_6_VI)
    check("G10b luat tang 6 EN", "NEVER ask the user to provide data" in S._LUAT_TANG_6_EN)
    for ten in ("SYSTEM_PROMPT_VI", "QA_SYSTEM_PROMPT_VI"):
        check("G11 %s co cau cam" % ten, "cung cấp dữ liệu" in getattr(S, ten))
    for ten in ("SYSTEM_PROMPT_EN", "QA_SYSTEM_PROMPT_EN"):
        check("G11 %s co cau cam" % ten, "provide data" in getattr(S, ten))

    # Qua /analyze: 0 Groq, 0 planner, 0 MES; luu dung 1 cau nguoi dung; khong co bang
    # HELD (type B, S2 decision): expectation kept as-is; the LLM runs before the gate (Groq=1),
    # so these 3 cases still fail. Do not "fix" by changing the expectation.
    client = TestClient(appmod.app, raise_server_exceptions=False)
    ctx = appmod.context_manager
    goc_luu = ctx.save_message

    async def dem_luu(**kw):
        if kw.get("role") == "user":
            DemLuu.user += 1
        return None

    ctx.save_message = dem_luu
    try:
        KG = "sản lượng line CA01 từ 8:00 - 17:30 hôm nay"
        for cau, nc in ((KG, {}), (KG, NC_SX), ("thông số máy ép 3 hôm nay", NC_TMS)):
            DemLuu.user = 0
            NS["Groq"].goi = 0
            code, b = ask(client, cau, {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}, "4g", saved=nc)
            txt = str(b.get("chat_text") or "")
            check("G12 /analyze %r: chua ho tro, 0 Groq/planner/MES, 0 dong, luu 1 cau (%s %s %d %d %d)"
                  % (cau[:25], code, (b.get("abstain") or {}).get("reason"), NS["Groq"].goi, len(Planner.requests),
                     DemLuu.user),
                  code == 200 and "chưa hỗ trợ" in txt and "cung cấp dữ liệu" not in txt
                  and NS["Groq"].goi == 0 and not Planner.requests and Dem.mes == 0
                  and not (b.get("planner_result") or {}).get("data") and DemLuu.user == 1
                  and str((b.get("abstain") or {}).get("reason", "")).startswith("chua_co_cong_cu:"))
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
        phan_a()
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
