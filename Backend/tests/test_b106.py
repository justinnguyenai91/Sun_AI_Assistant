# -*- coding: utf-8 -*-
"""B106 — bat bien hop dong v2: doc RIENG cac khoi `text` la du y cau tra loi (hoi lai / loi / lenh giao dien...).

Bang chung goc: 14 ngay, 8 luot answer_kind=clarify, 0 luot co khoi text — build_blocks tra khoi clarify MOT MINH,
MES chua ve clarify va (tai lieu FE muc 4) bo qua loai khoi chua biet -> bong bong trang. Nhanh error cung chi co
notice. Sua o MOT cho: response_blocks.bao_dam_khoi_text (buoc cuoi build_blocks; notice chong gui dup va lich su cu
goi cung ham).

Kiem:
  A. MOI loai tra loi build_blocks dung duoc (needs_factory / period / name / profile, error, notice ky mac dinh,
     chat, abstain, data, chart, root_cause, trace, kpi vat tu, rong, ui_command) x vi/en/ko: loc chi giu khoi text
     -> co chu, chua cau hoi / thong diep chinh (va cac lua chon bang chu khi hoi lai).
  B. Cau truc: khoi clarify / notice co text_ref tro khoi text NGAY TRUOC, id khong trung, goi lai khong doi, khong
     sua danh sach vao, cau hoi lai that cua app.py (_hoi_nha_may, cau hoi ky) giu nguyen van trong khoi text.
  C. Notice dang_xu_ly (chong gui dup) va tin lich su cu (chi co clarify) cung theo bat bien; history goi ham.
  D. >= 4 dot bien tren ban sao response_blocks.py trong tempfile.mkdtemp() phai bi bat.
0 Groq / MES / DB. Chay: python tests/test_b106.py (tu Backend).
"""
import ast
import importlib.util
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)

from app import response_blocks as RB  # noqa: E402

fails = total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if info is None else repr(info)[:600])


LOCALES = ("vi", "en", "ko")


def _ham_app(ten):
    """Lay nguyen van mot ham thuan cua app/app.py (khong import app.app nang) — cau hoi lai THAT cua noi tao."""
    src = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.FunctionDef) and node.name == ten:
            ns = {}
            exec(compile(ast.Module(body=[node], type_ignores=[]), "app.py", "exec"), ns)
            return ns[ten]
    raise LookupError(ten)


_hoi_nha_may = _ham_app("_hoi_nha_may")


def _cau_hoi_ky(locale):
    """Cau hoi ky cua app.py (nhanh _needs_period_question) — doc tu ma nguon de khong lech."""
    src = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
    i = src.index("ask_p = (")
    j = src.index(")\n", i)
    _vi = str(locale or "vi").lower().startswith("vi")
    return eval(src[i + len("ask_p = "):j + 1], {"_vi": _vi})  # noqa: S307 — chi la bieu thuc chuoi cua app.py


MAC_DINH = {
    "factoryCode": {"vi": "nhà máy nào", "en": "Which factory", "ko": "공장"},
    "period": {"vi": "khoảng thời gian nào", "en": "Which period", "ko": "기간"},
    "ten_goi": {"vi": "mã nào", "en": "Which code", "ko": "코드"},
    "profile": {"vi": "hồ sơ cá nhân", "en": "profile", "ko": "프로필"},
}
KY = {"vi": ["Hôm nay", "Hôm qua", "Tuần này", "Tháng này", "Tháng trước"],
      "en": ["Today", "Yesterday", "This week", "This month", "Last month"],
      "ko": ["오늘", "어제", "이번 주", "이번 달", "지난달"]}
CON_LAI = {"vi": "và 4 mục khác", "en": "and 4 more", "ko": "외 4개"}
UI = {"vi": "Ẩn cột “Tên line”", "en": "Hide column “Tên line”", "ko": "“Tên line” 열 숨기기"}

ROWS = [{"lineCode": "BA01", "totalPlanQty": 100, "totalActualQty": 90},
        {"lineCode": "BA02", "totalPlanQty": 80, "totalActualQty": 85}]
DEC_DATA = {"mode": "data", "entity": "production", "viz": "table",
            "filters": {"factoryCode": "TMS", "from": "2026-10-01", "to": "2026-10-21"}}


def ca_tra_loi(loc):
    """(ten, resp, [chuoi phai co trong phan chu]) — moi loai tra loi build_blocks dung duoc."""
    ten12 = [{"value": "M%02d" % i, "label": "M%02d — MAIN BOX" % i, "group": "vật tư"} for i in range(12)]
    ten3 = ten12[:3]
    return [
        ("factory chat_text that", {"needs_factory": True, "chat_text": _hoi_nha_may(loc)},
         [_hoi_nha_may(loc)]),
        ("factory khong chat_text", {"needs_factory": True},
         [MAC_DINH["factoryCode"][loc], "TMS", "DJVN", "FAC01_CLOUD", "DJVN1_CLOUD"]),
        ("period chat_text that", {"needs_period": True, "chat_text": _cau_hoi_ky(loc)}, [_cau_hoi_ky(loc)]),
        ("period khong chat_text", {"needs_period": True}, [MAC_DINH["period"][loc]] + KY[loc]),
        ("ten_goi 3 ma chat_text", {"needs_name": True, "name_options": ten3,
                                    "chat_text": "“main box” → 3\n• **M00 — MAIN BOX**\n• **M01 — MAIN BOX**\n"
                                                 "• **M02 — MAIN BOX**"}, ["“main box” → 3", "M00", "M01", "M02"]),
        ("ten_goi 3 ma khong chat_text", {"needs_name": True, "name_options": ten3},
         [MAC_DINH["ten_goi"][loc], "M00 — MAIN BOX", "M01 — MAIN BOX", "M02 — MAIN BOX"]),
        ("ten_goi 12 ma khong chat_text (cat 8 + con lai)", {"needs_name": True, "name_options": ten12},
         [MAC_DINH["ten_goi"][loc]] + ["M%02d — MAIN BOX" % i for i in range(8)] + [CON_LAI[loc]]),
        ("profile chat_text", {"needs_profile": True, "profile_field": "line",
                               "chat_text": "Sun chưa biết chuyền của bạn. Gõ “chuyền tôi là BA01”."},
         ["Sun chưa biết chuyền của bạn. Gõ “chuyền tôi là BA01”."]),
        ("profile khong chat_text", {"needs_profile": True, "profile_field": "line"}, [MAC_DINH["profile"][loc]]),
        ("error no_permission", {"error": "no_permission", "chat_text": "Tài khoản của bạn không có quyền xem."},
         ["Tài khoản của bạn không có quyền xem."]),
        ("error mes_unreachable", {"error": "mes_unreachable", "chat_text": "Không kết nối được MES lúc này."},
         ["Không kết nối được MES lúc này."]),
        ("notice ky mac dinh dung dau", {"chat_text": "ℹ️ Không nêu kỳ: 2026-10-01 → 2026-10-21\n\nSản lượng TMS.",
                                         "time_note_first": True,
                                         "time_defaulted": {"from": "2026-10-01", "to": "2026-10-21"},
                                         "decision": DEC_DATA, "planner_result": {"data": ROWS}},
         ["Không nêu kỳ: 2026-10-01 → 2026-10-21", "Sản lượng TMS."]),
        ("notice ky mac dinh, khong con gi sau", {"chat_text": "ℹ️ Không nêu kỳ: 2026-10-01 → 2026-10-21",
                                                  "time_note_first": True,
                                                  "time_defaulted": {"from": "2026-10-01", "to": "2026-10-21"}},
         ["Không nêu kỳ: 2026-10-01 → 2026-10-21"]),
        ("chat", {"chat_text": "Xin chào, mình là Sun.", "decision": {"mode": "chat"}}, ["Xin chào, mình là Sun."]),
        ("abstain", {"chat_text": "Câu này ngoài phạm vi của Sun.", "decision": {"mode": "abstain"}},
         ["Câu này ngoài phạm vi của Sun."]),
        ("data", {"chat_text": "**Sản lượng** · TMS · tháng 10", "decision": DEC_DATA,
                  "planner_result": {"data": ROWS}}, ["**Sản lượng** · TMS · tháng 10"]),
        ("chart", {"chat_text": "Biểu đồ sản lượng theo line.",
                   "decision": dict(DEC_DATA, viz="chart",
                                    chart_spec={"type": "bar", "x": "lineCode", "y": ["totalActualQty"]}),
                   "planner_result": {"data": ROWS}}, ["Biểu đồ sản lượng theo line."]),
        ("kpi vat tu", {"chat_text": "Tháng 11 thiếu 1 mã.", "decision": dict(DEC_DATA, entity="material_coverage"),
                        "planner_result": {"data": [{"Mã": "A", "Kết luận": "Đủ"}, {"Mã": "B", "Kết luận": "Thiếu"}]}},
         ["Tháng 11 thiếu 1 mã."]),
        ("root_cause", {"chat_text": "Nghi phạm hàng đầu: BA01.", "decision": dict(DEC_DATA, entity="root_cause"),
                        "planner_result": {"data": [{"section": "nghi_pham_loi", "rank": 1, "code": "BA01"}]}},
         ["Nghi phạm hàng đầu: BA01."]),
        ("trace", {"chat_text": "Serial X đi qua 3 trạm.", "decision": dict(DEC_DATA, entity="trace"),
                   "planner_result": {"data": [{"section": "hanh_trinh", "Trạm": "S1"}]}},
         ["Serial X đi qua 3 trạm."]),
        ("rong", {"chat_text": "Không có dữ liệu sản lượng TMS kỳ này.", "decision": DEC_DATA,
                  "planner_result": {"data": []}}, ["Không có dữ liệu sản lượng TMS kỳ này."]),
        ("ui_command chat_text rong", {"chat_text": "", "decision": {"mode": "ui", "viz": "table", "ui_command":
                                       {"type": "hide_column", "column": "Tên line"}},
                                       "planner_result": {"data": []}}, [UI[loc]]),
    ]


def chu(blocks):
    return "\n".join(str(b.get("content") or "") for b in blocks if b.get("type") == "text")


def kiem(rb, ghi=None):
    """Toan bo kiem A + B tren mot module response_blocks (that hoac dot bien). Tra so loi; ghi(name, cond, info)."""
    loi = [0]

    def ck(name, cond, info=None):
        if not cond:
            loi[0] += 1
        if ghi:
            ghi(name, cond, info)

    for loc in LOCALES:
        for ten, resp, phai_co in ca_tra_loi(loc):
            try:
                bl = rb.build_blocks(resp, locale=loc, session_id="s1", user_id="u@x")
            except Exception as e:  # noqa: BLE001
                ck("A %s (%s) build_blocks nem %s" % (ten, loc, type(e).__name__), False)
                continue
            c = chu(bl)
            b0, b1, bz = (bl[0] if bl else {}), (bl[1] if len(bl) > 1 else {}), (bl[-1] if bl else {})
            ck("A %s (%s): khoi text co chu" % (ten, loc), c.strip() != "", bl)
            thieu = [s for s in phai_co if s not in c]
            ck("A %s (%s): phan chu chua thong diep chinh" % (ten, loc), not thieu, (thieu, c))
            # B: khoi mang chu tro khoi text NGAY TRUOC, cung noi dung
            ids = [b.get("id") for b in bl if b.get("id") is not None]
            ck("B %s (%s): id khong trung" % (ten, loc), len(ids) == len(set(ids)), ids)
            for i, b in enumerate(bl):
                if b.get("type") in ("clarify", "notice"):
                    truoc = bl[i - 1] if i else {}
                    ck("B %s (%s): %s co text_ref tro khoi text ngay truoc" % (ten, loc, b["type"]),
                       truoc.get("type") == "text" and b.get("text_ref") == truoc.get("id") is not None, bl)
            ck("B %s (%s): goi lai bat bien khong doi" % (ten, loc),
               rb.bao_dam_khoi_text(bl, resp.get("chat_text"), loc) == bl)
            if resp.get("needs_factory") or resp.get("needs_period") or resp.get("needs_name") \
                    or resp.get("needs_profile"):
                ck("B %s (%s): dung 2 khoi text + clarify" % (ten, loc),
                   [b.get("type") for b in bl] == ["text", "clarify"], [b.get("type") for b in bl])
                if resp.get("chat_text"):
                    ck("B %s (%s): khoi text = nguyen van chat_text" % (ten, loc),
                       b0.get("content") == resp["chat_text"].strip(), b0)
                    ck("B %s (%s): question = dong dau chat_text (FE cu)" % (ten, loc),
                       b1.get("question") == (resp["chat_text"] if resp.get("needs_profile")
                                                 else resp["chat_text"].split("\n")[0]), b1)
            if resp.get("needs_period"):
                ck("B period (%s): nhan theo ngon ngu, value giu cum Sun doc" % loc,
                   [o.get("label") for o in b1.get("options") or []] == KY[loc]
                   and [o.get("value") for o in b1.get("options") or []] == ["hôm nay", "hôm qua", "tuần này", "tháng này",
                                                                  "tháng trước"], b1)
            if resp.get("error"):
                ck("B %s (%s): notice loi giu message + code" % (ten, loc),
                   bz.get("type") == "notice" and bz.get("code") == resp["error"]
                   and bz.get("message") == resp["chat_text"], bl)
            if resp.get("decision", {}).get("mode") == "ui":
                ck("B ui (%s): text mo ta + ui_command, khong text_ref" % loc,
                   [b.get("type") for b in bl] == ["text", "ui_command"]
                   and all("text_ref" not in b for b in bl), bl)
            if resp.get("planner_result", {}).get("data") and not resp.get("time_note_first"):
                ck("B %s (%s): tra loi thuong khong them khoi text / text_ref" % (ten, loc),
                   sum(b.get("type") == "text" for b in bl) == 1
                   and all("text_ref" not in b and "id" not in b for b in bl if b.get("type") == "text"), bl)

    # Khong sua danh sach vao; khoi text san co dung y het -> tro toi no, khong them khoi thu hai
    vao = [{"type": "clarify", "field": "period", "question": "Kỳ nào?", "options": []}]
    rb.bao_dam_khoi_text(vao, "Kỳ nào?", "vi")
    ck("B khong sua danh sach vao", vao == [{"type": "clarify", "field": "period", "question": "Kỳ nào?",
                                             "options": []}], vao)
    san = [{"type": "text", "format": "markdown", "content": "Kỳ nào?"}] + vao
    ra = rb.bao_dam_khoi_text(san, "Kỳ nào?", "vi")
    ck("B text san co cung noi dung -> tro toi, khong nhan doi",
       [b.get("type") for b in ra] == ["text", "clarify"] and ra[1].get("text_ref") == ra[0].get("id") is not None, ra)
    ck("B id moi khong trung id san co",
       rb.bao_dam_khoi_text([{"type": "table", "id": "txt1"}, {"type": "notice", "message": "m"}], "", "vi")[1]
       .get("id") not in (None, "txt1"))
    return loi[0]


# ------------------------------------------------------------------ A + B tren module that
kiem(RB, ghi=check)

# answer_kind khong doi (ra_soat / bao cao su dung dem clarify)
for k, r in (("clarify", {"needs_period": True}), ("clarify", {"needs_factory": True}),
             ("error", {"error": "no_permission"}), ("ui", {"decision": {"mode": "ui"}})):
    check("answer_kind %s giu nguyen" % k, RB.answer_kind(r) == k)

# ------------------------------------------------------------------ C. chong gui dup + lich su
from app import chong_gui_dup as CGD  # noqa: E402

for loc in LOCALES:
    p = CGD._notice_payload(loc, None, "sid")
    bl = p["blocks"]
    check("C dang_xu_ly (%s): text + notice, text = chat_text" % loc,
          [b.get("type") for b in bl] == ["text", "notice"] and bl[0]["content"] == p["chat_text"]
          and bl[1].get("code") == "dang_xu_ly" and bl[1].get("text_ref") == bl[0].get("id"), bl)

# Tin lich su cu (truoc B106): response_json chi co clarify, content = chat_text luc do (8 luot that)
cu = [{"type": "clarify", "field": "period", "question": "Bạn muốn xem số liệu của khoảng thời gian nào?",
       "options": [{"label": "Hôm nay", "value": "hôm nay"}]}]
noi_dung = _cau_hoi_ky("vi")
ra = RB.bao_dam_khoi_text(cu, noi_dung, "vi")
check("C lich su cu: them khoi text = content cua tin", [b.get("type") for b in ra] == ["text", "clarify"]
      and ra[0]["content"] == noi_dung.strip(), ra)
check("C lich su cu: khoi clarify giu nguyen field / options / question",
      all(ra[1].get(k) == cu[0][k] for k in ("field", "options", "question")), ra)
cu_rong = RB.bao_dam_khoi_text(cu, "", "vi")
check("C lich su cu content rong: van co cau hoi + lua chon bang chu",
      "khoảng thời gian nào" in chu(cu_rong) and "Hôm nay" in chu(cu_rong), cu_rong)

hsrc = open(os.path.join(BACKEND, "app", "history.py"), encoding="utf-8").read()
check("C /history dua blocks luu qua bao_dam_khoi_text",
      'bao_dam_khoi_text(resp["blocks"], m.content, conv.locale)' in hsrc)

# _assistant_text (luu tin assistant / ngu canh luot sau) khong doi: chat_text truoc, khong co thi cau hoi clarify
from app import history as HIS  # noqa: E402

for loc in LOCALES:
    q = _hoi_nha_may(loc)
    pay = {"chat_text": q, "blocks": RB.build_blocks({"needs_factory": True, "chat_text": q}, loc)}
    check("C _assistant_text (%s) = chat_text" % loc, HIS._assistant_text(pay) == q)
    pay2 = {"blocks": RB.build_blocks({"needs_factory": True, "chat_text": q}, loc)}
    check("C _assistant_text (%s) khong chat_text -> cau hoi clarify nhu truoc" % loc,
          HIS._assistant_text(pay2) == q.split("\n")[0], HIS._assistant_text(pay2))
pay3 = {"chat_text": "", "blocks": RB.build_blocks(
    {"chat_text": "", "decision": {"mode": "ui", "ui_command": {"type": "hide_column", "column": "X"}}})}
check("C _assistant_text lenh giao dien giu nhan cu", HIS._assistant_text(pay3) == "[Lệnh giao diện: hide_column X]",
      HIS._assistant_text(pay3))

# ------------------------------------------------------------------ D. dot bien (ban sao trong mkdtemp)
GOC = os.path.join(BACKEND, "app", "response_blocks.py")
import logging  # noqa: E402

logging.disable(logging.WARNING)  # ban dot bien log "[B106] khong co khoi text" — dung, nhung lam roi log
DOT_BIEN = {
    "build_blocks bo buoc bat bien": [(
        "    return bao_dam_khoi_text(_dung_khoi(resp, locale, session_id, user_id), resp.get(\"chat_text\"), locale)",
        "    return _dung_khoi(resp, locale, session_id, user_id)")],
    "clarify khong con la khoi mang chu": [('_KHOI_MANG_CHU = ("clarify", "notice")', '_KHOI_MANG_CHU = ("notice",)')],
    "notice khong con la khoi mang chu": [('_KHOI_MANG_CHU = ("clarify", "notice")', '_KHOI_MANG_CHU = ("clarify",)')],
    "dat text_ref nhung khong chen khoi text": [("                    san = _khoi_text(chu)\n                    out.append(san)\n",
                                                 "                    san = _khoi_text(chu)\n")],
    "clarify bo chat_text, chi ghep cau hoi": [("        if chat_text:\n            return chat_text\n",
                                                "        if False:\n            return chat_text\n")],
    "ko roi ve vi": [('    return "vi" if lg.startswith("vi") else ("ko" if lg.startswith("ko") else "en")',
                      '    return "vi" if lg.startswith("vi") else "en"')],
    "khong mo ta ui_command": [("    return (mau[ngon] % col) if mau and col else \"\"", "    return \"\"")],
}
for ten_db, sua in DOT_BIEN.items():
    d = tempfile.mkdtemp(prefix="b106_db_")
    try:
        p = os.path.join(d, "response_blocks_db.py")
        shutil.copyfile(GOC, p)
        s = open(p, encoding="utf-8").read()
        ok = all(s.count(a) == 1 for a, _ in sua)
        for a, b in sua:
            s = s.replace(a, b)
        open(p, "w", encoding="utf-8").write(s)
        check("dot bien %r: chuoi goc co dung 1 lan" % ten_db, ok)
        spec = importlib.util.spec_from_file_location("rb_db_%d" % abs(hash(ten_db)), p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        so_loi = kiem(mod)
        check("dot bien %r bi bat (%d loi)" % (ten_db, so_loi), so_loi > 0)
    finally:
        shutil.rmtree(d, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
