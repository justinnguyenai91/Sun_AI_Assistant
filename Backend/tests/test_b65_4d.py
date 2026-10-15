# -*- coding: utf-8 -*-
"""B65-4d — hoi thoai 1859 (15/10): "thế còn TMS ?" bi hieu la Transportation, "chi tiết là lỗi gì thế ?" ra gop_y 0 dong.

A. E5 tool_selector.ep_khoi_chat (ham thuan): chat + phien co bang + cau doi nha may / ky / loai du lieu -> None
   (du phong); xa giao / cau nhac lai dung bang / phien chua co bang -> giu chat. Bien the dau / hoa / khoang trang,
   dau vao rac (rong, 20.000 ky tu, surrogate, ctx rac) khong nem loi.
B. E4 (chieu duoc hoi bang dang cau hoi, khoa ontology dimensions.*.dang_hoi): about_result tren bang loi theo line
   -> ke hoach data loi + symptom, nha may / ky ngu canh; bang da co symptom -> giu about_result; cau dau phien
   "hom qua TMS co loi gi khong" KHONG tu chia theo symptom.
C. Nhan gop_y: tin 2 H-437 van gop_y; cau hoi thong tin (gi / nao / chi tiet / co chieu) khong.
D. Qua /analyze (Groq / planner / Redis / DB gia): E5 -> planner; E4 -> planner co symptom, khong gop_y;
   moi luot luu DUNG 1 cau nguoi dung (nhanh hoi ky, chat, data).
E. Grep gac: E5 khong viet cung ten nha may; BANG_UU_TIEN co E5; app.py goi ep_khoi_chat mot lan.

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
                    ("thế còn TMS ?", {"last_time_from": HOM_NAY, "last_time_to": HOM_NAY})):
        check("A1 %r tren %s -> du phong (%s)" % (cau, nc.get("factory_code"), _e5(cau, nc)), _e5(cau, nc) == "du_phong")
    # Giu chat
    giu = [("cảm ơn", NC_DJ), ("thế còn bạn?", NC_DJ), ("may quá", NC_DJ), ("line này đẹp", NC_DJ),
           ("xin lỗi nhé", NC_SX), ("cảm ơn nhé", NC_TMS), ("ok", NC_TMS), ("bạn là ai?", NC_TMS),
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
    check("C1 tin 2 H-437 about_result -> van gop_y", dt.dinh_tuyen(TIN_2, AB).get("gop_y") is True)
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
    check("D1 E5 -> planner (%s %s)" % (code, b.get("intent")), code == 200 and len(Planner.requests) >= 1)
    code, b = ask(client, "cảm ơn nhé", CHAT, "4d2", saved=NC_DJ, bang=bang_loi)
    check("D2 cam on -> chat (%s)" % b.get("intent"), code == 200 and not Planner.requests)
    code, b = ask(client, "chi tiết là lỗi gì thế ?", AB, "4d3", saved=NC_LOI_HQ, bang=bang_loi)
    req = json.dumps(Planner.requests, ensure_ascii=False, default=str)
    check("D3 E4 -> planner co symptom, khong gop_y (%s %s)" % (code, b.get("intent")),
          code == 200 and len(Planner.requests) >= 1 and "symptom" in req
          and (b.get("intent") or {}).get("gop_y") is not True and Dem.about == 0)
    code, b = ask(client, TIN_2, AB, "4d4", saved=NC_SX, bang=[{"lineCode": "L1", "qty": 5}])
    check("D4 tin 2 H-437 -> van gop_y, 0 planner (%s)" % b.get("intent"),
          code == 200 and not Planner.requests and (b.get("intent") or {}).get("gop_y") is True)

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
    check("E1 E5 co than ham", "_ten_nha_may_re()" in e5)
    check("E2 E5 khong viet cung TMS / DJVN / FAC01", not re.search(r"TMS|DJVN|FAC01", code))
    check("E3 BANG_UU_TIEN co E5", any(x.get("ma") == "E5" for x in dt.BANG_UU_TIEN))
    check("E4 app.py goi ep_khoi_chat( mot lan", app_src.count("ep_khoi_chat(") == 1)
    check("E5 save_message role user chi qua co _da_luu_cau",
          all("_da_luu_cau" in app_src[max(0, m.start() - 300):m.start()]
              for m in re.finditer(r'role="user"', app_src)))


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
    finally:
        restore()
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
