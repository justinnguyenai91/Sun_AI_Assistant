# -*- coding: utf-8 -*-
"""B106 tester S1T (doc lap voi coder) — bat bien hop dong v2: doc RIENG khoi `text` la du y.

Kiem tren response_blocks / chong_gui_dup / history THAT, khong goi Groq / MES / DB:
  A. Moi loai tra loi build_blocks dung duoc (hoi lai nha may / ky / ten goi / ho so, loi 5 ma, notice ky mac dinh
     3 cach tach, chat, abstain, du lieu co / khong dong, bieu do, kpi vat tu, tra kho, truy vet, hoi sau, lich SX,
     hang ve, ui_command an / hien) x locale vi / en / ko / ko-KR / en-US:
       - FE chi ve text: co chu, khong khoi text rong, chua thong diep chinh, dung ngon ngu (cau mac dinh, nhan ky,
         mo ta lenh);
       - FE ve du (VE_DUOC = clarify + notice, ma mau 9.2 cua tai lieu FE): khong hien hai lan;
       - moi khoi clarify / notice co chu -> text_ref tro khoi text CO THAT, NGAY TRUOC, cung noi dung; id khong trung;
         khoi text trung noi dung khoi khac ma khong co text_ref -> loi;
       - khong sua danh sach vao (deepcopy so sanh), goi lai tren ket qua khong doi (ca khi chat_text khac).
  B. value cua nut van la cum Sun doc lai: ky -> time_expressions.find + app._has_period (ham that), cung khoang voi
     nhan vi / en / ko; nha may -> app._first_factory_code (ham that, env 10 khoa nhu .env.docker); ten_goi -> giu ma.
  C. Notice dang_xu_ly (chong gui dup) x 8 locale; /history (get_conversation that, DB gia): tin cu chi clarify /
     chi notice loi / ui_command cu -> co khoi text; tin moi khong doi; response_json goc khong bi sua.
  D. Luot sau hoi lai giu ngu canh: history._assistant_text (= Message.content luc record_exchange) cua MOI ca bang
     dung ban 1bf3ef3 (response_blocks + history lay bang git show vao mkdtemp).
  E. 9 dot bien (ban sao trong tempfile.mkdtemp, nap bang importlib) phai bi bat.
0 Groq / MES / DB. Chay: python tests/test_b106_tester.py (tu Backend).
"""
import ast
import asyncio
import copy
import importlib.util
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import asynccontextmanager
from datetime import date
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
# Bo khoa nha may nhu .env.docker (URL gia, khong goi) — de _first_factory_code doc nut nha may nhu ban chay that
os.environ["MES_FACTORY_BASE_URLS"] = json.dumps({k: "http://127.0.0.1:1" for k in (
    "TMS", "DJVN", "FAC01_PROD", "DJVN1_PROD", "FAC01_CLOUD", "DJVN1_CLOUD", "FAC01", "DJVN1", "FAC01_TEST",
    "DJVN1_TEST")})
logging.disable(logging.WARNING)

from app import chong_gui_dup as CGD  # noqa: E402
from app import history as HIS  # noqa: E402
from app import response_blocks as RB  # noqa: E402
from app.models import database as DBMOD  # noqa: E402
from app.planner import time_expressions as TE  # noqa: E402

fails = total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if info is None else repr(info)[:700])


APP_SRC = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()


def ham_app(ten):
    """Nguyen van mot ham cua app/app.py (khong import app.app nang) — ham doc ky / nha may THAT cua Sun."""
    for node in ast.walk(ast.parse(APP_SRC)):
        if isinstance(node, ast.FunctionDef) and node.name == ten:
            # BAI56: cau cua app.py dung khung_tra_loi (ktl) -> cung cap ten ktl cho ham trich
            from app.ai import khung_tra_loi as _ktl
            ns = {"ktl": _ktl}
            exec(compile(ast.Module(body=[node], type_ignores=[]), "app.py", "exec"), ns)
            return ns[ten]
    raise LookupError(ten)


_hoi_nha_may = ham_app("_hoi_nha_may")
_has_period = ham_app("_has_period")
_first_factory_code = ham_app("_first_factory_code")


cau_hoi_ky = ham_app("_hoi_ky")  # B106 sua: ask_p tach thanh ham _hoi_ky (them ko)


LOCS = ("vi", "en", "ko", "ko-KR", "en-US")


def ngon(loc):
    s = str(loc or "vi").lower()
    return "vi" if s.startswith("vi") else ("ko" if s.startswith("ko") else "en")


HANGUL = lambda s: any("가" <= c <= "힣" for c in s)  # noqa: E731
VI_DAU = "ạảãáàâầấậẩẫăằắặẳẵđêềếệểễôồốộổỗơờớợởỡưừứựửữ"
CO_VI = lambda s: any(c in VI_DAU for c in s.lower())  # noqa: E731

# Cau mac dinh (khi noi tao khong dua chat_text) — dau hieu ngon ngu
MD = {"factoryCode": {"vi": "nhà máy nào", "en": "Which factory", "ko": "공장"},
      "period": {"vi": "khoảng thời gian", "en": "Which period", "ko": "기간"},
      "ten_goi": {"vi": "mã nào", "en": "Which code", "ko": "코드"},
      "profile": {"vi": "hồ sơ", "en": "profile", "ko": "프로필"}}
NHAN_KY = {"vi": ["Hôm nay", "Hôm qua", "Tuần này", "Tháng này", "Tháng trước"],
           "en": ["Today", "Yesterday", "This week", "This month", "Last month"],
           "ko": ["오늘", "어제", "이번 주", "이번 달", "지난달"]}
UI_MT = {"hide_column": {"vi": "Ẩn cột “Tên line”", "en": "Hide column “Tên line”", "ko": "“Tên line” 열 숨기기"},
         "show_column": {"vi": "Hiện cột “Tên line”", "en": "Show column “Tên line”", "ko": "“Tên line” 열 표시"}}
CON = {"vi": "và 7 mục khác", "en": "and 7 more", "ko": "외 7개"}

ROWS = [{"lineCode": "BA01", "totalPlanQty": 100, "totalActualQty": 90},
        {"lineCode": "BA02", "totalPlanQty": 80, "totalActualQty": 85}]
F = {"factoryCode": "TMS", "from": "2026-10-01", "to": "2026-10-21"}
TD = {"from": "2026-10-01", "to": "2026-10-31"}
NOTE = "ℹ️ Câu hỏi không nêu mốc thời gian nên mình lấy tháng này (2026-10-01 → 2026-10-31)."


def dec(entity, **kw):
    d = {"mode": "data", "entity": entity, "viz": "table", "filters": F}
    d.update(kw)
    return d


def ca(loc):
    """[(ten, resp, [phai co trong phan chu], ngon_ngu_kiem)] — ngon_ngu_kiem: None = chu cua noi tao (khong kiem)."""
    g = ngon(loc)
    ten15 = [{"value": "M%02d" % i, "label": "M%02d — MAIN BOX" % i, "group": "vật tư"} for i in range(15)]
    out = [
        ("hoi nha may (cau that)", {"needs_factory": True, "chat_text": _hoi_nha_may(g)}, [_hoi_nha_may(g)], None),
        ("hoi nha may khong chu", {"needs_factory": True},
         [MD["factoryCode"][g], "TMS", "DJVN", "FAC01_CLOUD", "DJVN1_CLOUD"], g),
        ("hoi ky (cau that)", {"needs_period": True, "chat_text": cau_hoi_ky(g)}, [cau_hoi_ky(g)], None),
        ("hoi ky khong chu", {"needs_period": True}, [MD["period"][g]] + NHAN_KY[g], g),
        ("ten goi 2 ma", {"needs_name": True, "name_options": ten15[:2],
                          "chat_text": "“main box” ứng với 2 mã khác nhau — bạn muốn xem mã nào?\n• **M00**\n• **M01**"},
         ["“main box” ứng với 2 mã", "M00", "M01"], None),
        ("ten goi 15 ma khong chu", {"needs_name": True, "name_options": ten15},
         [MD["ten_goi"][g]] + ["M%02d — MAIN BOX" % i for i in range(8)] + [CON[g]], g),
        ("ten goi khong ma khong chu", {"needs_name": True, "name_options": None}, [MD["ten_goi"][g]], g),
        ("ho so (cau that)", {"needs_profile": True, "profile_field": "line",
                              "chat_text": "Sun chưa biết chuyền của bạn.\nGõ “chuyền tôi là BA01”."},
         ["Sun chưa biết chuyền của bạn.\nGõ “chuyền tôi là BA01”."], None),
        ("ho so khong chu", {"needs_profile": True, "profile_field": "line"}, [MD["profile"][g]], g),
    ]
    for ma in ("no_permission", "mes_unauthorized", "mes_unreachable", "mes_http_error", "mes_du_lieu_hong"):
        msg = "Lỗi %s: thử lại sau." % ma
        out.append(("loi " + ma, {"error": ma, "chat_text": msg, "planner_result": {"data": [], "count": 0}},
                    [msg], None))
    out += [
        ("ky mac dinh co time_note_first", {"chat_text": NOTE + "\n\nSản lượng TMS tháng này.", "time_note_first": True,
                                            "time_defaulted": TD, "decision": dec("production"),
                                            "planner_result": {"data": ROWS}},
         [NOTE.replace("ℹ️", "").strip(), "Sản lượng TMS tháng này."], None),
        ("ky mac dinh khong co co (do chuoi)", {"chat_text": NOTE + "\n\nSản lượng TMS.", "time_defaulted": TD,
                                                "decision": dec("production"), "planner_result": {"data": ROWS}},
         [NOTE.replace("ℹ️", "").strip(), "Sản lượng TMS."], None),
        ("ky mac dinh, khong con than", {"chat_text": NOTE, "time_note_first": True, "time_defaulted": TD},
         [NOTE.replace("ℹ️", "").strip()], None),
        ("ky mac dinh dung sau (khong tach)", {"chat_text": "**Sản lượng** · TMS\n\n" + NOTE, "time_note_first": False,
                                               "time_defaulted": TD, "decision": dec("production"),
                                               "planner_result": {"data": ROWS}},
         ["**Sản lượng** · TMS", NOTE], None),
        ("chat", {"chat_text": "Xin chào, mình là Sun.", "decision": {"mode": "chat"}}, ["Xin chào, mình là Sun."], None),
        ("abstain", {"chat_text": "Câu này ngoài phạm vi.", "decision": {"mode": "abstain"}},
         ["Câu này ngoài phạm vi."], None),
        ("du lieu co dong", {"chat_text": "**Sản lượng** · TMS · tháng 10", "decision": dec("production"),
                             "planner_result": {"data": ROWS}}, ["**Sản lượng** · TMS · tháng 10"], None),
        ("du lieu khong dong", {"chat_text": "Không có dữ liệu kỳ này.", "decision": dec("production"),
                                "planner_result": {"data": []}}, ["Không có dữ liệu kỳ này."], None),
        ("bieu do", {"chat_text": "Biểu đồ sản lượng.", "decision": dec("production", viz="chart", chart_spec={
            "type": "bar", "x": "lineCode", "y": ["totalActualQty"]}), "planner_result": {"data": ROWS}},
         ["Biểu đồ sản lượng."], None),
        ("kpi vat tu", {"chat_text": "Tháng 11 thiếu 1 mã.", "decision": dec("material_coverage"),
                        "planner_result": {"data": [{"Mã": "A", "Kết luận": "Đủ"}, {"Mã": "B", "Kết luận": "Thiếu"}]}},
         ["Tháng 11 thiếu 1 mã."], None),
        ("tra kho", {"chat_text": "Tồn kho tháng 9: 3 vật tư.", "decision": dec("inventory"),
                     "planner_result": {"data": [{"Mã vật tư": "A", "Tồn kho": 5}]}}, ["Tồn kho tháng 9: 3 vật tư."],
         None),
        ("truy vet", {"chat_text": "Serial X đi qua 3 trạm.", "decision": dec("trace"),
                      "planner_result": {"data": [{"section": "hanh_trinh", "Trạm": "S1"}]}},
         ["Serial X đi qua 3 trạm."], None),
        ("hoi sau", {"chat_text": "Nghi phạm: BA01.", "decision": dec("root_cause"),
                     "planner_result": {"data": [{"section": "nghi_pham_loi", "rank": 1, "code": "BA01"}]}},
         ["Nghi phạm: BA01."], None),
        ("lich SX", {"chat_text": "Lịch sản xuất tuần này.", "decision": dec("production_schedule"),
                     "planner_result": {"data": [{"lineCode": "BA01", "Bắt đầu KH": "2026-10-20",
                                                  "Kết thúc KH": "2026-10-21"}]}}, ["Lịch sản xuất tuần này."], None),
        ("hang ve", {"chat_text": "Hàng đang về: 1 lô.", "decision": dec("inbound_delivery"),
                     "planner_result": {"data": [{"ETA": "2026-10-25", "Tên vật tư": "X"}]}}, ["Hàng đang về: 1 lô."],
         None),
    ]
    for lenh in ("hide_column", "show_column"):
        out.append(("ui " + lenh, {"chat_text": "", "decision": {"mode": "ui", "viz": "table", "ui_command": {
            "type": lenh, "column": "Tên line"}}, "planner_result": {"data": [], "count": 0}}, [UI_MT[lenh][g]], g))
    return out


VE_DUOC = {"clarify", "notice"}  # ma mau 9.2 cua tai lieu FE


def ve_day_du(bl):
    """FE ve du (quy tac 6): bo khoi text ma clarify / notice ve duoc da thay. Tra danh sach chuoi hien ra."""
    thay = {b.get("text_ref") for b in bl if b.get("text_ref") and b.get("type") in VE_DUOC}
    hien = []
    for b in bl:
        t = b.get("type")
        if t == "text" and not (b.get("id") and b["id"] in thay):
            hien.append(str(b.get("content") or ""))
        elif t == "clarify":
            hien.append(str(b.get("question") or ""))
        elif t == "notice":
            hien.append(str(b.get("message") or ""))
    return hien


def kiem_cau_truc(rb, bl, chat_text, loc, tag, ck):
    """Cac bat bien cau truc tren mot danh sach khoi da qua bao_dam_khoi_text."""
    texts = [b for b in bl if b.get("type") == "text"]
    chu = "\n".join(str(b.get("content") or "") for b in texts)
    ck(tag + ": FE chi ve text -> co chu", chu.strip() != "", bl)
    ck(tag + ": khong khoi text rong", all(str(b.get("content") or "").strip() for b in texts), bl)
    ids = [b.get("id") for b in bl if b.get("id") is not None]
    ck(tag + ": id khong trung", len(ids) == len(set(ids)), ids)
    refs = {}
    for i, b in enumerate(bl):
        if b.get("type") not in ("clarify", "notice"):
            ck(tag + ": %s khong mang text_ref" % b.get("type"), "text_ref" not in b, b)
            continue
        co_chu = b.get("type") == "clarify" or str(b.get("message") or "").strip()
        if not co_chu:
            continue
        r = b.get("text_ref")
        dich = [x for x in bl if x.get("type") == "text" and x.get("id") == r and r is not None]
        ck(tag + ": %s text_ref tro khoi text co that" % b["type"], len(dich) == 1, (r, bl))
        truoc = bl[i - 1] if i else {}
        ck(tag + ": %s text_ref = khoi text NGAY TRUOC" % b["type"],
           truoc.get("type") == "text" and truoc.get("id") == r, bl)
        refs[r] = b
        if dich and b["type"] == "notice":
            ck(tag + ": khoi text cua notice = message", str(dich[0].get("content")).strip()
               == str(b.get("message")).strip(), (dich[0], b))
        if dich and b["type"] == "clarify":
            c = str(dich[0].get("content") or "")
            q = str(b.get("question") or "")
            ck(tag + ": khoi text cua clarify chua cau hoi", q.split("\n")[0] in c, (q, c))
    # Khoi text trung noi dung khoi khac ma khong co text_ref
    for t in texts:
        ct = str(t.get("content") or "").strip()
        trung = [x for x in bl if x is not t and (
            (x.get("type") == "text" and str(x.get("content") or "").strip() == ct)
            or (x.get("type") == "notice" and str(x.get("message") or "").strip() == ct))]
        if trung:
            ck(tag + ": khoi text trung noi dung phai la chu cua khoi co text_ref",
               t.get("id") is not None and t.get("id") in refs, (t, trung))
    # FE ve du: khong hien hai lan
    hien = ve_day_du(bl)
    for b in bl:
        if b.get("type") == "notice" and str(b.get("message") or "").strip():
            m = str(b["message"]).strip()
            ck(tag + ": FE ve du -> message notice hien dung 1 lan",
               sum(1 for h in hien if h.strip() == m) == 1, hien)
        if b.get("type") == "clarify" and b.get("question"):
            q = str(b["question"]).split("\n")[0]
            text_hien = [str(x.get("content") or "") for x in bl if x.get("type") == "text"
                         and not (x.get("id") and x["id"] in refs)]
            ck(tag + ": FE ve du -> cau hoi khong lap o khoi text", not any(q in h for h in text_hien), text_hien)
    # Goi lai: khong doi (ca khi chat_text khac — vd /history dua content da chan)
    for ct in (chat_text, "", "chuoi khac hoan toan"):
        ck(tag + ": goi lai voi chat_text=%r khong doi" % (ct[:10] if isinstance(ct, str) else ct),
           rb.bao_dam_khoi_text(bl, ct, loc) == bl)
    return chu


def kiem(rb, cgd, his, ghi=None):
    """Toan bo kiem tren bo module (that / dot bien). Tra so loi; ghi(name, cond, info) cho ban that."""
    loi = [0]

    def ck(name, cond, info=None):
        if not cond:
            loi[0] += 1
        if ghi:
            ghi(name, cond, info)

    # ---------------------------------------------------------------- A. moi loai tra loi x locale
    for loc in LOCS:
        g = ngon(loc)
        for ten, resp, phai_co, ngon_kiem in ca(loc):
            tag = "A %s [%s]" % (ten, loc)
            vao = copy.deepcopy(resp)
            try:
                bl = rb.build_blocks(resp, locale=loc, session_id="s1", user_id="u@x")
            except Exception as e:  # noqa: BLE001
                ck(tag + ": build_blocks nem %s" % type(e).__name__, False)
                continue
            ck(tag + ": khong sua resp vao", resp == vao)
            chu = kiem_cau_truc(rb, bl, resp.get("chat_text"), loc, tag, ck)
            thieu = [s for s in phai_co if s not in chu]
            ck(tag + ": phan chu chua thong diep chinh", not thieu, (thieu, chu))
            if ngon_kiem == "ko":
                ck(tag + ": ko -> chu tieng Han, khong lot tieng Viet", HANGUL(chu) and not CO_VI(
                    chu.replace("Tên line", "")), chu)
            elif ngon_kiem == "en":
                ck(tag + ": en -> khong lot tieng Viet / Han", not HANGUL(chu) and not CO_VI(
                    chu.replace("Tên line", "")), chu)
            elif ngon_kiem == "vi":
                ck(tag + ": vi -> khong lot tieng Han / Anh mac dinh", not HANGUL(chu) and "Which" not in chu, chu)
            # khong sua danh sach vao cua bao_dam_khoi_text (goi truc tiep tren khoi tho cua nhanh)
            tho = rb._dung_khoi(copy.deepcopy(resp), loc, "s1", "u@x")
            tho_goc = copy.deepcopy(tho)
            ra = rb.bao_dam_khoi_text(tho, resp.get("chat_text"), loc)
            ck(tag + ": bao_dam_khoi_text khong sua danh sach / khoi vao", tho == tho_goc, tho)
            ck(tag + ": build_blocks = bao_dam_khoi_text(_dung_khoi)", ra == bl)
            if any(resp.get(k) for k in ("needs_factory", "needs_period", "needs_name", "needs_profile")):
                ck(tag + ": hoi lai = [text, clarify]", [b.get("type") for b in bl] == ["text", "clarify"], bl)
                if resp.get("chat_text"):
                    ck(tag + ": khoi text = nguyen van chat_text (cau + lua chon cua noi tao)",
                       bl[0].get("content") == resp["chat_text"].strip(), bl[0])
            if resp.get("error"):
                ck(tag + ": loi = [text, notice] dung code", [b.get("type") for b in bl] == ["text", "notice"]
                   and bl[1].get("code") == resp["error"] and bl[1].get("level") == "error", bl)

    # ---------------------------------------------------------------- B. value cua nut doc lai duoc
    D = date(2026, 10, 22)
    for loc in LOCS:
        g = ngon(loc)
        for chat in (None, cau_hoi_ky(g)):
            bl = rb.build_blocks({"needs_period": True, "chat_text": chat}, loc)
            cl = next((b for b in bl if b.get("type") == "clarify"), {})
            opts = cl.get("options") or []
            ck("B ky [%s]: 5 nut" % loc, len(opts) == 5, opts)
            for o, nhan_vi in zip(opts, NHAN_KY["vi"]):
                v = str(o.get("value"))
                pv = TE.find(v, D)
                pl = TE.find(str(o.get("label")), D)
                pvi = TE.find(nhan_vi, D)
                ck("B ky [%s] %r: app._has_period(value)" % (loc, v), _has_period(v), v)
                ck("B ky [%s] %r: cau hoi ke tiep '%s' van co ky" % (loc, v, "sản lượng TMS " + v),
                   _has_period("sản lượng TMS " + v))
                ck("B ky [%s] %r: value cung khoang voi nhan vi '%s'" % (loc, v, nhan_vi),
                   pv and pvi and (pv["from"], pv["to"]) == (pvi["from"], pvi["to"]), (pv, pvi))
                ck("B ky [%s] %r: nhan '%s' (nguoi dung go lai) cung khoang voi value" % (loc, v, o.get("label")),
                   pv and pl and (pv["from"], pv["to"]) == (pl["from"], pl["to"]), (pv, pl))
                ck("B ky [%s]: nhan dung ngon ngu" % loc, o.get("label") in NHAN_KY[g], o)
        bl = rb.build_blocks({"needs_factory": True, "chat_text": _hoi_nha_may(g)}, loc)
        cl = next((b for b in bl if b.get("type") == "clarify"), {})
        for o in cl.get("options") or []:
            v = str(o.get("value"))
            ck("B nha may [%s] %r: app._first_factory_code(value) = value" % (loc, v), _first_factory_code(v) == v,
               _first_factory_code(v))
            ck("B nha may [%s] %r: trong cau hoi ke tiep" % (loc, v),
               _first_factory_code("sản lượng hôm nay " + v) == v)
            ck("B nha may [%s] %r: ten nha may co trong khoi text" % (loc, v), v in bl[0].get("content", ""), bl[0])
        ten = [{"value": "T695201-PB1-A", "label": "T695201-PB1-A — MAIN BOX", "group": "vật tư"},
               {"value": "06S1", "label": None, "group": "công đoạn"}]
        bl = rb.build_blocks({"needs_name": True, "name_options": ten}, loc)
        cl = next((b for b in bl if b.get("type") == "clarify"), {})
        ck("B ten_goi [%s]: value giu nguyen ma" % loc,
           [o.get("value") for o in cl.get("options") or []] == ["T695201-PB1-A", "06S1"], cl)
        ck("B ten_goi [%s]: khoi text liet ke ma" % loc, "T695201-PB1-A" in bl[0].get("content", "")
           and "06S1" in bl[0].get("content", ""), bl[0])

    # ---------------------------------------------------------------- C1. notice dang_xu_ly
    for loc in ("vi", "en", "ko", "ko-KR", "EN-us", "fr", None, ""):
        p = cgd._notice_payload(loc, "rid-cu", "sid")
        bl = p.get("blocks") or []
        tag = "C notice dang_xu_ly [%r]" % (loc,)
        ck(tag + ": [text, notice]", [b.get("type") for b in bl] == ["text", "notice"], bl)
        kiem_cau_truc(rb, bl, p.get("chat_text"), loc or "vi", tag, ck)
        ck(tag + ": text = chat_text = message", bl and bl[0].get("content") == p.get("chat_text")
           == (bl[1].get("message") if len(bl) > 1 else None), p)
        # BAI56 C24L: locale la chuoi khac (fr...) -> en (truoc do chong_gui_dup roi ve vi)
        mong = {"ko": "처리", "en": "working"}.get(ngon(loc) if loc in ("ko", "ko-KR", "EN-us", "en", "fr") else "vi",
                                                   "đang xử lý")
        ck(tag + ": dung ngon ngu (%s)" % mong, mong in str(p.get("chat_text")), p.get("chat_text"))

    # ---------------------------------------------------------------- C2. /history (get_conversation that, DB gia)
    q_vi = cau_hoi_ky("vi")
    moi = rb.build_blocks({"needs_period": True, "chat_text": q_vi}, "vi")
    tin = [
        # (ten, content, response_json, locale cuoc, ham kiem(blocks))
        ("tin cu chi clarify ky", q_vi, {"blocks": [{"type": "clarify", "field": "period",
                                                     "question": q_vi.split("\n")[0],
                                                     "options": [{"label": "Hôm nay", "value": "hôm nay"}]}]}, "vi",
         lambda bl: [b["type"] for b in bl] == ["text", "clarify"] and bl[0]["content"] == q_vi.strip()),
        ("tin cu chi clarify, content rong, cuoc ko", "", {"blocks": [{"type": "clarify", "field": "factoryCode",
                                                                       "question": "", "options": [
                                                                           {"label": "TMS", "value": "TMS"}]}]}, "ko",
         lambda bl: [b["type"] for b in bl] == ["text", "clarify"] and "TMS" in bl[0]["content"]),
        ("tin cu chi notice loi", "Không kết nối được MES.", {"blocks": [
            {"type": "notice", "level": "error", "code": "mes_unreachable", "message": "Không kết nối được MES."}]},
         "vi", lambda bl: [b["type"] for b in bl] == ["text", "notice"]
         and bl[0]["content"] == "Không kết nối được MES."),
        ("tin cu ky mac dinh + than", "x", {"blocks": [
            {"type": "notice", "level": "info", "code": "time_defaulted", "message": "Lấy tháng này.",
             "period": TD}, {"type": "text", "format": "markdown", "content": "Thân."}]}, "vi",
         lambda bl: [b["type"] for b in bl] == ["text", "notice", "text"] and bl[0]["content"] == "Lấy tháng này."),
        ("tin moi (da co bat bien) khong doi", q_vi, {"blocks": copy.deepcopy(moi)}, "vi", lambda bl: bl == moi),
    ]
    for ten, content, rj, cloc, ok in tin:
        rj_goc = copy.deepcopy(rj)
        try:
            out = chay_history(his, [SimpleNamespace(id=2, role="assistant", content=content, created_at=None,
                                                     request_id="r1", response_json=rj)], cloc)
            bl = out["messages"][0]["response"]["blocks"]
        except Exception as e:  # noqa: BLE001
            ck("C /history %s: nem %s" % (ten, type(e).__name__), False, repr(e))
            continue
        ck("C /history %s: khoi dung" % ten, ok(bl), bl)
        kiem_cau_truc(rb, bl, content, cloc, "C /history " + ten, ck)
        ck("C /history %s: response_json trong DB khong bi sua" % ten, rj == rj_goc, rj)
    out = chay_history(his, [SimpleNamespace(id=3, role="assistant", content="Chữ cũ.", created_at=None,
                                             request_id=None, response_json=None)], "vi")
    # GS E435 (E300): a legacy message now comes back in the /analyze frame (history.LEGACY_FRAME), chat_text = its
    # text, blocks still rebuilt from that text; the old {"legacy": True} marker is not an /analyze key.
    _leg = out["messages"][0]["response"]
    ck("C /history tin rat cu (khong blocks): khung /analyze, chu giu nguyen",
       set(_leg) == set(his.LEGACY_FRAME) and _leg.get("chat_text") == "Chữ cũ."
       and _leg.get("blocks") == [{"type": "text", "format": "markdown", "content": "Chữ cũ."}], out["messages"][0])

    # ---------------------------------------------------------------- D. ngu canh luot sau = 1bf3ef3
    if CU:
        for loc in LOCS:
            for ten, resp, _p, _n in ca(loc):
                for bo_chat in (False, True):
                    p_cu = dict(resp, blocks=CU["rb"].build_blocks(resp, locale=loc))
                    p_moi = dict(resp, blocks=rb.build_blocks(resp, locale=loc))
                    if bo_chat:  # record_exchange voi payload chat_text rong (duong ui / blocks la nguon duy nhat)
                        p_cu["chat_text"] = p_moi["chat_text"] = ""
                    a, b = CU["his"]._assistant_text(p_cu), his._assistant_text(p_moi)
                    tag = "D %s [%s]%s" % (ten, loc, " chat_text rong" if bo_chat else "")
                    hoi = any(resp.get(k) for k in ("needs_factory", "needs_period", "needs_name", "needs_profile"))
                    if hoi and not resp.get("chat_text") and ngon(loc) != "vi":
                        # Chu y cua B106: cau hoi lai MAC DINH (chi khi noi tao khong dua chat_text — app.py moi nhanh
                        # deu dua) nay theo ngon ngu thay vi luon tieng Viet -> content doi co chu dich, kiem ngon ngu
                        ck(tag + ": cau hoi mac dinh theo ngon ngu (1bf3ef3 luon vi)",
                           b and (HANGUL(b) if ngon(loc) == "ko" else not CO_VI(b)) and CO_VI(a), (a, b))
                    else:
                        ck(tag + ": Message.content (_assistant_text) = 1bf3ef3", a == b, (a, b))
    return loi[0]


def chay_history(his, msgs, cloc):
    """Goi get_conversation THAT cua module his voi DB gia (khong Postgres)."""
    class _Kq:
        def __init__(self, v):
            self.v = v

        def scalars(self):
            return self

        def all(self):
            return list(self.v)

    class _DB:
        async def execute(self, *_a, **_k):
            return _Kq(msgs)

    @asynccontextmanager
    async def _phien():
        yield _DB()

    async def _own(db, sid, uid):
        return SimpleNamespace(id=1, session_id=sid, factory_code="TMS", locale=cloc, created_at=None, updated_at=None)

    async def _votes(db, uid, rids):
        return {}

    goc = (DBMOD.get_db_session, his.owned_conversation, his._votes_for, his._require_key)
    DBMOD.get_db_session, his.owned_conversation, his._votes_for, his._require_key = (
        _phien, _own, _votes, lambda a: None)
    try:
        return asyncio.new_event_loop().run_until_complete(his.get_conversation("sid", "u@x", "Bearer x"))
    finally:
        DBMOD.get_db_session, his.owned_conversation, his._votes_for, his._require_key = goc


def nap(path, ten):
    spec = importlib.util.spec_from_file_location(ten, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ------------------------------------------------------------------ ban 1bf3ef3 (git show) de so ngu canh
CU = {}
_d_cu = tempfile.mkdtemp(prefix="b106t_cu_")
try:
    for f, k in (("Backend/app/response_blocks.py", "rb"), ("Backend/app/history.py", "his")):
        r = subprocess.run(["git", "show", "1bf3ef3:" + f], cwd=BACKEND, capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(r.stderr[:200])
        p = os.path.join(_d_cu, "cu_%s.py" % k)
        open(p, "w", encoding="utf-8").write(r.stdout)
        CU[k] = nap(p, "b106t_cu_" + k)
except Exception as e:  # noqa: BLE001
    CU = {}
    check("nap ban 1bf3ef3 (git show) de so ngu canh", False, repr(e))
finally:
    shutil.rmtree(_d_cu, ignore_errors=True)

# ------------------------------------------------------------------ chay tren ban that
kiem(RB, CGD, HIS, ghi=check)
check("answer_kind clarify / error khong doi", RB.answer_kind({"needs_period": True}) == "clarify"
      and RB.answer_kind({"error": "mes_unreachable"}) == "error"
      and RB.answer_kind({"decision": {"mode": "ui"}}) == "ui")

# ------------------------------------------------------------------ E. dot bien (ban sao trong mkdtemp)
APP = os.path.join(BACKEND, "app")
DOT_BIEN = [
    # B54 round 3 (deliberate): build_blocks now assigns `blocks = bao_dam_khoi_text(...)` before the
    # single-source guard; same mutation idea (the period-question branch returns early, skipping the invariant)
    ("nhanh hoi ky return som, bo bat bien", "response_blocks.py", [(
        "    blocks = bao_dam_khoi_text(_dung_khoi(resp, locale, session_id, user_id), resp.get(\"chat_text\"), locale)",
        "    if resp.get(\"needs_period\"):\n        return _dung_khoi(resp, locale, session_id, user_id)\n"
        "    blocks = bao_dam_khoi_text(_dung_khoi(resp, locale, session_id, user_id), resp.get(\"chat_text\"), locale)")]),
    ("text_ref tro sai id", "response_blocks.py", [('        b["text_ref"] = san["id"]', '        b["text_ref"] = "txt0"')]),
    ("khoi text chen vao rong", "response_blocks.py", [("                    san = _khoi_text(chu)\n",
                                                       "                    san = _khoi_text(\"\")\n")]),
    ("locale ko roi ve vi", "response_blocks.py", [(
        "    return _NGON[khung_tra_loi.ngon_ngu(locale)]", "    return _NGON[min(khung_tra_loi.ngon_ngu(locale), 1)]")]),
    ("sua danh sach vao", "response_blocks.py", [(
        "    src = [dict(b) for b in (blocks or []) if isinstance(b, dict)]",
        "    src = [b for b in (blocks or []) if isinstance(b, dict)]")]),
    ("goi lai them khoi text (bo kiem text_ref + tai dung)", "response_blocks.py", [
        ("            co_ref = ref is not None and any(", "            co_ref = False and any("),
        ('                            and str(x.get("content") or "").strip() == chu), None)',
         '                            and False), None)')]),
    ("khoi text dat SAU khoi mang chu", "response_blocks.py", [(
        "                    san = _khoi_text(chu)\n                    out.append(san)\n",
        "                    san = _khoi_text(chu)\n                    src.append(san)\n")]),
    ("mo ta ui_command luon tieng Viet", "response_blocks.py", [(
        "    return (mau[ngon] % col) if mau and col else \"\"", "    return (mau[\"vi\"] % col) if mau and col else \"\"")]),
    ("/history bo bat bien cho tin cu", "history.py", [(
        # S1T3 (chấm 3ce173c): bất biến /history dời vào history._blocks_hien_thi (một nguồn cho messages +
        # preview). Cùng ý đột biến: nhánh tin CÓ blocks lưu trả nguyên blocks lưu, không qua bất biến.
        '        return bao_dam_co_chu(resp["blocks"], content, locale)',
        '        return list(resp["blocks"])')]),
    ("notice dang_xu_ly bo bat bien", "chong_gui_dup.py", [(
        '        "blocks": bao_dam_khoi_text([{"type": "notice", "level": "info", "code": "dang_xu_ly", "message": msg}],',
        '        "blocks": (lambda b, *_: b)([{"type": "notice", "level": "info", "code": "dang_xu_ly", "message": msg}],')]),
]
GOC_RB = sys.modules["app.response_blocks"]
for ten_db, tep, sua in DOT_BIEN:
    d = tempfile.mkdtemp(prefix="b106t_db_")
    try:
        p = os.path.join(d, tep)
        shutil.copyfile(os.path.join(APP, tep), p)
        s = open(p, encoding="utf-8").read()
        ok = all(s.count(a) == 1 for a, _ in sua)
        for a, b in sua:
            s = s.replace(a, b)
        open(p, "w", encoding="utf-8").write(s)
        check("dot bien %r: chuoi goc co dung 1 lan" % ten_db, ok)
        mod = nap(p, "b106t_db_%d" % abs(hash(ten_db)))
        rb, cgd, his = RB, CGD, HIS
        if tep == "response_blocks.py":
            rb = mod
            sys.modules["app.response_blocks"] = mod  # chong_gui_dup / history import ham luc goi
        elif tep == "history.py":
            his = mod
        else:
            cgd = mod
        try:
            so = kiem(rb, cgd, his)
        except Exception as e:  # noqa: BLE001 — dot bien lam vo kiem cung la bi bat
            so = 1
            print("  (dot bien %r lam vo kiem: %s)" % (ten_db, type(e).__name__))
        finally:
            sys.modules["app.response_blocks"] = GOC_RB
        check("dot bien %r bi bat (%d loi)" % (ten_db, so), so > 0)
    finally:
        shutil.rmtree(d, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
