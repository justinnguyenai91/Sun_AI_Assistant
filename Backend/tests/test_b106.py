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
  E. (B106 sua) cau hoi nha may / ky cua app.py co ban ko; nhan ky ko doc ra cung khoang voi gia tri vi.
  F. (B106 sua) duong loi cua /analyze: dung khoi hong / che bi mat hong van qua bat bien (notice internal_error +
     cau co dinh _PUBLIC_ERROR_DETAIL), lich su luu content khong rong.
0 Groq / MES / DB. Chay: python tests/test_b106.py (tu Backend).
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import ast
import importlib.util
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)

# Phan F nap app.app (TestClient): cau hinh gia TRUOC moi import app.* — khong Redis / DB / MES that.
API_KEY = "khoa-thu-b106"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "DW_READ_ENABLED": "false", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b106:x@127.0.0.1:1/khong_co",
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://khong-duoc-dung:2"}),
}
os.environ.update(ENV)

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
            # BAI56: cau cua app.py dung khung_tra_loi (ktl) -> cung cap ten ktl cho ham trich
            from app.ai import khung_tra_loi as _ktl
            ns = {"ktl": _ktl}
            exec(compile(ast.Module(body=[node], type_ignores=[]), "app.py", "exec"), ns)
            return ns[ten]
    raise LookupError(ten)


_hoi_nha_may = _ham_app("_hoi_nha_may")


_cau_hoi_ky = _ham_app("_hoi_ky")  # cau hoi ky THAT cua app.py (nhanh _needs_period_question)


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
    # B106 sua (ria): hai notice cung message -> MOT khoi text, ca hai tro toi no (dung lai khoi vua chen)
    hai = rb.bao_dam_khoi_text([{"type": "notice", "level": "warning", "message": "Thiếu số kỳ trước."},
                                {"type": "notice", "level": "info", "message": "Thiếu số kỳ trước."}], "", "vi")
    ck("B hai notice cung message -> 1 khoi text, 2 text_ref cung id",
       [b.get("type") for b in hai] == ["text", "notice", "notice"]
       and hai[1].get("text_ref") == hai[2].get("text_ref") == hai[0].get("id") is not None, hai)
    ck("B hai notice cung message: goi lai khong doi", rb.bao_dam_khoi_text(hai, "", "vi") == hai)
    khac = rb.bao_dam_khoi_text([{"type": "notice", "message": "A"}, {"type": "notice", "message": "B"}], "", "vi")
    ck("B hai notice khac message -> 2 khoi text rieng",
       [b.get("type") for b in khac] == ["text", "notice", "text", "notice"]
       and khac[1]["text_ref"] != khac[3]["text_ref"], khac)
    # B106 sua: tin ui_command cu luu content = nhan noi bo -> /history (chat_text = content) van ra mo ta lenh
    for loc in LOCALES:
        ui = rb.bao_dam_khoi_text([{"type": "ui_command", "command": {"type": "hide_column", "column": "Tên line"}}],
                                  "[Lệnh giao diện: hide_column Tên line]", loc)
        ck("B ui_command lich su cu (%s): mo ta lenh thang nhan noi bo" % loc,
           UI[loc] in chu(ui) and "[Lệnh giao diện" not in chu(ui), ui)
    # B106 sua 2: bao_dam_co_chu — quy tac 5 duoc BAO DAM (khong chi log). B106 sua 3: CHI khi khong con khoi nao co
    # noi dung -> loi noi bo, cau theo ngon ngu nguoi hoi (mot nguon CAU_THEO_MA; vi = PUBLIC_ERROR_DETAIL).
    for loc in LOCALES:
        loi_nb = LOI_NGON[loc]
        for ten, vao, ct in (("blocks [] + chat_text rong", [], ""),
                             ("khoi text rong + chat_text rong", [{"type": "text", "format": "markdown", "content": ""}],
                              ""),
                             ("chi bang khong cot khong dong, khong chu", [{"type": "table", "columns": [], "rows": []}],
                              "   ")):
            ra = rb.bao_dam_co_chu(vao, ct, loc)
            ck("B bao_dam_co_chu %s (%s): notice internal_error + text cau co dinh" % (ten, loc),
               [b.get("type") for b in ra] == ["text", "notice"] and ra[0].get("content") == loi_nb
               and ra[1].get("code") == "internal_error" and ra[1].get("level") == "error"
               and ra[1].get("message") == loi_nb and ra[1].get("text_ref") == ra[0].get("id") is not None, ra)
            ck("B bao_dam_co_chu %s (%s): goi lai khong doi" % (ten, loc), rb.bao_dam_co_chu(ra, "", loc) == ra)
        for ten, resp in (("hoi ky", {"needs_period": True, "chat_text": _cau_hoi_ky(loc)}),
                          ("chat", {"chat_text": "Xin chào.", "decision": {"mode": "chat"}}),
                          ("ui", {"chat_text": "", "decision": {"mode": "ui", "ui_command": {
                              "type": "hide_column", "column": "Tên line"}}})):
            bl = rb.build_blocks(resp, loc)
            ck("B bao_dam_co_chu %s (%s): da co chu -> khong doi" % (ten, loc),
               rb.bao_dam_co_chu(bl, resp.get("chat_text"), loc) == bl)
    kiem_sua3(rb, ck)
    return loi[0]


def kiem_sua3(rb, ck):
    """B106 sua 3 — ba diem cung goc o bao_dam_co_chu / khoi clarify. Ky vong lay tu bang co dinh trong test (va
    RB THAT), khong tu module dang kiem -> dot bien bang cau cung bi bat."""
    for loc in LOCALES:
        # (1) Thieu chu KHONG phai loi: khoi du lieu giu nguyen, them MOT cau toi thieu sinh tu du lieu
        bang = {"type": "table", "id": "t1", "columns": [{"key": "lineCode", "label": "Line"}],
                "rows": [{"lineCode": "BA01"}, {"lineCode": "BA02"}, {"lineCode": "BA03"}]}
        bd = {"type": "chart", "id": "c1", "data_ref": "t1", "chart_type": "bar", "x": "lineCode", "y": []}
        lk = {"type": "link", "items": [{"label": "Mở trên MES", "url": "http://mes/x"}]}
        for ten, vao, ct in (("bang + bieu do + link, text rong", [{"type": "text", "content": ""}, bang, bd, lk], ""),
                             ("tin cu chi bang, content rong", [bang], "")):
            ra = rb.bao_dam_co_chu(vao, ct, loc)
            ck("S3-1 %s (%s): giu moi khoi du lieu" % (ten, loc),
               [b for b in ra if b.get("type") != "text"] == [b for b in vao if b.get("type") != "text"], ra)
            ck("S3-1 %s (%s): MOT khoi text = cau toi thieu tu du lieu (3 dong)" % (ten, loc),
               [b.get("content") for b in ra if b.get("type") == "text"] == [TOI_THIEU[loc] % 3], ra)
            ck("S3-1 %s (%s): khong bien thanh loi" % (ten, loc),
               all(b.get("code") != "internal_error" for b in ra), ra)
            ck("S3-1 %s (%s): goi lai khong doi" % (ten, loc), rb.bao_dam_co_chu(ra, "", loc) == ra)
        ra = rb.bao_dam_co_chu([{"type": "table", "id": "t1", "columns": [{"key": "a", "label": "A"}], "rows": []}, lk],
                               "", loc)
        ck("S3-1 luot du lieu 0 dong, khong chu (%s): cau 'khong co dong' + giu bang / link" % loc,
           [b.get("type") for b in ra] == ["text", "table", "link"] and ra[0].get("content") == KHONG_DONG[loc], ra)
        # notice co code ma thieu message -> giu code, cau theo code + ngon ngu
        for code in ("no_permission", "mes_unreachable", "ma_la_xyz"):
            ra = rb.bao_dam_co_chu([{"type": "notice", "level": "error", "code": code, "message": ""}], "", loc)
            nt = [b for b in ra if b.get("type") == "notice"]
            ck("S3-1 notice %s thieu message (%s): giu ma goc" % (code, loc),
               len(nt) == 1 and nt[0].get("code") == code and nt[0].get("level") == "error", ra)
            ck("S3-1 notice %s thieu message (%s): message + text = cau theo ma, ngon ngu" % (code, loc),
               nt and nt[0].get("message") == RB.cau_theo_ma(code, loc) and chu(ra) == RB.cau_theo_ma(code, loc)
               and (code != "ma_la_xyz" or code in chu(ra)), ra)
            ck("S3-1 notice %s thieu message (%s): goi lai khong doi" % (code, loc), rb.bao_dam_co_chu(ra, "", loc) == ra)
        # (3) cau loi theo ngon ngu: en / ko khong phai cau vi
        ck("S3-3 cau internal_error (%s) dung ngon ngu" % loc,
           (LOI_NGON[loc] == LOI_VI) == (loc == "vi") and RB.cau_theo_ma("no_permission", loc) == QUYEN[loc])
        # (2) clarify: chu doc duoc MOI lua chon, khop nguyen tu
        o4 = [{"label": m, "value": m} for m in ("TMS", "DJVN", "FAC01_CLOUD", "DJVN1_CLOUD")]
        cl = {"type": "clarify", "field": "factoryCode", "question": "Q", "options": o4}
        ra = rb.bao_dam_khoi_text([cl], "Nhà máy nào?\n• **TMS** · **DJVN1_CLOUD** · **FAC01_CLOUD**", loc)
        ck("S3-2 bay DJVN / DJVN1_CLOUD (%s): DJVN duoc them dung MOT dong" % loc,
           chu(ra) == "Nhà máy nào?\n• **TMS** · **DJVN1_CLOUD** · **FAC01_CLOUD**\n• **DJVN**", ra)
        ck("S3-2 bay DJVN (%s): goi lai khong doi" % loc,
           rb.bao_dam_khoi_text(ra, "Nhà máy nào?\n• **TMS** · **DJVN1_CLOUD** · **FAC01_CLOUD**", loc) == ra)
        ob = [{"label": m, "value": m} for m in ("BA1", "BA10", "BA11")]
        ra = rb.bao_dam_khoi_text([dict(cl, field="ten_goi", options=ob)], "Mã nào?\n• **BA10**\n• **BA11**", loc)
        ck("S3-2 bay BA1 / BA10 (%s): BA1 duoc them" % loc, chu(ra) == "Mã nào?\n• **BA10**\n• **BA11**\n• **BA1**", ra)
        ra = rb.bao_dam_khoi_text([dict(cl, options=o4)], "TMS, DJVN, FAC01_CLOUD hay DJVN1_CLOUD?", loc)
        ck("S3-2 da du lua chon (%s): chu = nguyen van" % loc, chu(ra) == "TMS, DJVN, FAC01_CLOUD hay DJVN1_CLOUD?", ra)
        # cau da goi lua chon ky bang ten o ngon ngu khac (cung nguon nhan ky) -> khong them nhan lan nua
        hk = _cau_hoi_ky(loc)
        ra = rb.bao_dam_khoi_text([{"type": "clarify", "field": "period", "question": "Q", "options": [
            {"label": n, "value": v} for n, v in zip(KY["vi"], ["hôm nay", "hôm qua", "tuần này", "tháng này",
                                                             "tháng trước"])]}], hk, loc)
        ck("S3-2 hoi ky da ke nhan theo ngon ngu (%s): chu = nguyen van cau hoi ky" % loc, chu(ra) == hk, ra)
        # tin cu: content chi la dong cau hoi
        ra = rb.bao_dam_khoi_text([dict(cl, options=o4)], "Bạn muốn xem dữ liệu nhà máy nào?", loc)
        ck("S3-2 tin cu content = dong cau hoi (%s): du 4 nha may" % loc,
           chu(ra) == "Bạn muốn xem dữ liệu nhà máy nào?\n• **TMS** · **DJVN** · **FAC01_CLOUD** · **DJVN1_CLOUD**", ra)
        # > 8 lua chon: 8 dau + "va M muc khac"
        o10 = [{"label": "M%02d — MAIN BOX" % i, "value": "M%02d" % i} for i in range(10)]
        ra = rb.bao_dam_khoi_text([dict(cl, field="ten_goi", options=o10)], "“main box” → 10", loc)
        ck("S3-2 10 lua chon, chat_text khong ke (%s): 8 dau + con lai 2" % loc,
           chu(ra) == "“main box” → 10\n• " + " · ".join("**M%02d — MAIN BOX**" % i for i in range(8))
           + " · " + CON_LAI_2[loc], ra)
        ra = rb.bao_dam_khoi_text([dict(cl, field="ten_goi", options=o10)],
                                  "“main box” → 10\n" + "\n".join("• **M%02d**" % i for i in range(8)) + "\n"
                                  + CON_LAI_2[loc], loc)
        ra2 = rb.bao_dam_khoi_text([dict(cl, field="ten_goi", options=o10)],
                                   "\n".join("• **M%02d**" % i for i in range(8)) + "\nvà 2 mục khác", loc)
        ck("S3-2 10 lua chon, duoi da co o ngon ngu khac (%s): khong them duoi thu hai" % loc,
           chu(ra2) == "\n".join("• **M%02d**" % i for i in range(8)) + "\nvà 2 mục khác", ra2)
        ck("S3-2 10 lua chon da ke 8 + con lai (%s): khong them" % loc, CON_LAI_2[loc] in chu(ra)
           and chu(ra).count(CON_LAI_2[loc]) == 1 and "\n• **M" in chu(ra) and chu(ra).count("M00") == 1, ra)


LOI_VI = RB.PUBLIC_ERROR_DETAIL["internal_error"]
LOI_NGON = {"vi": LOI_VI,
            "en": "Something went wrong while processing your question. Send the request_id to support if this keeps "
                  "happening.",
            "ko": "질문을 처리하는 중 오류가 발생했습니다. 계속 발생하면 request_id를 지원 담당자에게 보내 주세요."}
QUYEN = {"vi": "Tài khoản của bạn không có quyền xem dữ liệu này trên MES.",
         "en": "Your account does not have permission to view this data in MES.",
         "ko": "회원님의 계정에는 MES에서 이 데이터를 볼 권한이 없습니다."}
TOI_THIEU = {"vi": "Đã lấy %d dòng dữ liệu.", "en": "Fetched %d rows of data.", "ko": "데이터 %d행을 가져왔습니다."}
KHONG_DONG = {"vi": "Không có dòng dữ liệu nào cho câu hỏi này.", "en": "No data rows for this question.",
              "ko": "이 질문에 해당하는 데이터 행이 없습니다."}
CON_LAI_2 = {"vi": "và 2 mục khác", "en": "and 2 more", "ko": "외 2개"}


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

from app import history as HIS  # noqa: E402

def kiem_his(his, ghi=None):
    """/history: _blocks_hien_thi (messages) va _chu_hien_thi (last_message_preview) — MOT nguon, cung luat
    bao_dam_co_chu voi luc tra loi. Tra so loi."""
    loi = [0]

    def ck(name, cond, info=None):
        if not cond:
            loi[0] += 1
        if ghi:
            ghi(name, cond, info)

    q = _cau_hoi_ky("vi")
    cu_clarify = {"blocks": [{"type": "clarify", "field": "period", "question": q.split("\n")[0],
                              "options": [{"label": "Hôm nay", "value": "hôm nay"}]}]}
    ui_cu = {"blocks": [{"type": "ui_command", "command": {"type": "hide_column", "column": "Tên line"}}]}
    for loc in LOCALES:
        bl = his._blocks_hien_thi(q, cu_clarify, loc)
        ck("H tin cu chi clarify (%s): text = content + clarify" % loc,
           [b.get("type") for b in bl] == ["text", "clarify"] and bl[0].get("content") == q.strip(), bl)
        for ten, content, rj in (("che hong cu (blocks [], content rong)", "", {"response_version": 2, "blocks": []}),
                                 ("build_blocks hong cu (text rong, content rong)", "",
                                  {"response_version": 2, "blocks": [{"type": "text", "content": ""}]}),
                                 ("legacy content rong", "", None)):
            bl = his._blocks_hien_thi(content, rj, loc)
            ck("H %s (%s): notice internal_error + text cau co dinh theo ngon ngu" % (ten, loc),
               [b.get("type") for b in bl] == ["text", "notice"] and bl[0].get("content") == LOI_NGON[loc]
               and bl[1].get("code") == "internal_error", bl)
            ck("H %s (%s): preview = cau co dinh theo ngon ngu" % (ten, loc),
               his._chu_hien_thi(content, rj, loc) == LOI_NGON[loc])
        # B106 sua 3: tin cu CHI bang (content rong) -> giu bang + cau toi thieu, khong bien thanh loi
        bang = {"type": "table", "id": "t1", "columns": [{"key": "a", "label": "A"}], "rows": [{"a": 1}, {"a": 2}]}
        bl = his._blocks_hien_thi("", {"response_version": 2, "blocks": [bang]}, loc)
        ck("H tin cu chi bang (%s): giu bang + cau toi thieu" % loc,
           bl == [{"type": "text", "format": "markdown", "content": TOI_THIEU[loc] % 2}, bang], bl)
        ck("H preview tin cu chi bang (%s)" % loc,
           his._chu_hien_thi("", {"response_version": 2, "blocks": [bang]}, loc) == TOI_THIEU[loc] % 2)
        # B106 sua 3: tin cu clarify content = dong cau hoi -> du lua chon
        bl = his._blocks_hien_thi(q.split("\n")[0], cu_clarify, loc)
        ck("H tin cu clarify content dong dau (%s): co lua chon" % loc, "**Hôm nay**" in chu(bl), bl)
        bl = his._blocks_hien_thi("Chữ cũ.", None, loc)
        ck("H legacy co chu (%s): giu nguyen 1 khoi text" % loc,
           bl == [{"type": "text", "format": "markdown", "content": "Chữ cũ."}], bl)
        nhan = "[Lệnh giao diện: hide_column Tên line]"
        bl = his._blocks_hien_thi(nhan, ui_cu, loc)
        ck("H ui_command cu (%s): mo ta lenh, khong nhan noi bo" % loc,
           UI[loc] in chu(bl) and "[Lệnh giao diện" not in json.dumps(bl, ensure_ascii=False), bl)
        pv = his._chu_hien_thi(nhan, ui_cu, loc)
        ck("H preview ui_command cu (%s): mo ta lenh" % loc, UI[loc] in pv and "[Lệnh giao diện" not in pv, pv)
        moi = {"blocks": RB.build_blocks({"chat_text": "", "decision": {"mode": "ui", "ui_command": {
            "type": "hide_column", "column": "Tên line"}}}, loc)}
        pv = his._chu_hien_thi(nhan, moi, loc)
        ck("H preview ui_command moi (%s): mo ta lenh (content van la nhan noi bo)" % loc,
           UI[loc] in pv and "[Lệnh giao diện" not in pv, pv)
        ck("H tin moi (%s): blocks = luc tra loi" % loc, his._blocks_hien_thi(nhan, moi, loc) == moi["blocks"])
        ck("H preview tra loi thuong (%s) = chat_text" % loc,
           his._chu_hien_thi("Xin chào.", {"blocks": RB.build_blocks({"chat_text": "Xin chào."}, loc)}, loc)
           == "Xin chào.")
    return loi[0]


kiem_his(HIS, ghi=check)
hsrc = open(os.path.join(BACKEND, "app", "history.py"), encoding="utf-8").read()
# Law in code (history.py:115, :125, :482-485): /history messages build
# blocks via _blocks_hien_thi and the preview via _chu_hien_thi, locale
# resolved by _turn_locale -- the old identifiers (item["response"],
# conv.locale) were renamed in a refactor, the single-source rule stands.
check("C /history messages + preview cung dung _blocks_hien_thi / _chu_hien_thi",
      'out["blocks"] = _blocks_hien_thi(m.content, m.response_json, locale)' in hsrc
      and "_chu_hien_thi(last_msg[0], last_msg[2]," in hsrc
      and "_turn_locale(last_msg[2], last_question, cv.locale)" in hsrc)

# _assistant_text (luu tin assistant / ngu canh luot sau) khong doi: chat_text truoc, khong co thi cau hoi clarify

for loc in LOCALES:
    q = _hoi_nha_may(loc)
    pay = {"chat_text": q, "blocks": RB.build_blocks({"needs_factory": True, "chat_text": q}, loc)}
    check("C _assistant_text (%s) = chat_text" % loc, HIS._assistant_text(pay) == q)
    pay2 = {"blocks": RB.build_blocks({"needs_factory": True, "chat_text": q}, loc)}
    check("C _assistant_text (%s) khong chat_text -> cau hoi clarify nhu truoc" % loc,
          HIS._assistant_text(pay2) == q.split("\n")[0], HIS._assistant_text(pay2))
    # Message.content cua tin ui_command van la nhan noi bo (ngu canh luot sau khong doi); /history dua blocks qua
    # bao_dam_khoi_text nen FE thay mo ta lenh theo locale, khong thay nhan nay.
    pay3 = {"chat_text": "", "blocks": RB.build_blocks(
        {"chat_text": "", "decision": {"mode": "ui", "ui_command": {"type": "hide_column", "column": "Tên line"}}},
        loc)}
    nhan = HIS._assistant_text(pay3)
    check("C _assistant_text lenh giao dien (%s) giu nhan cu" % loc, nhan == "[Lệnh giao diện: hide_column Tên line]",
          nhan)
    lai = RB.bao_dam_khoi_text(pay3["blocks"], nhan, loc)
    check("C /history tin ui_command (%s): blocks luu + content nhan noi bo -> FE thay mo ta lenh" % loc,
          lai == pay3["blocks"] and UI[loc] in chu(lai) and "[Lệnh giao diện" not in chu(lai), lai)

# ------------------------------------------------------------------ E. cau hoi lai cua app.py co ban ko
from app.planner import time_expressions as TE  # noqa: E402

for loc in LOCALES:
    hn, hk = _hoi_nha_may(loc), _cau_hoi_ky(loc)
    check("E _hoi_nha_may (%s) dong dau = cau mac dinh factoryCode" % loc,
          loc == "vi" or hn.split("\n")[0] == RB._CAU_HOI_MAC_DINH["factoryCode"][loc], hn)
    check("E _hoi_ky (%s) dong dau = cau mac dinh period" % loc,
          loc == "vi" or hk.split("\n")[0] == RB._CAU_HOI_MAC_DINH["period"][loc], hk)
    check("E _hoi_nha_may (%s) du 4 ma nha may" % loc, all(m in hn for m in ("TMS", "DJVN", "FAC01_CLOUD", "DJVN1_CLOUD")))
    check("E _hoi_ky (%s) du 5 nhan ky theo ngon ngu" % loc, all("**%s**" % n in hk for n in KY[loc]), hk)
for loc, mong in (("ko", "어느"), ("ko-KR", "어느"), ("en", "Which"), ("vi", "Bạn muốn")):
    check("E locale %s -> dung ngon ngu" % loc, _hoi_nha_may(loc).startswith(mong) and _cau_hoi_ky(loc).startswith(mong))
for (v, nhan) in zip(["hôm nay", "hôm qua", "tuần này", "tháng này", "tháng trước"], KY["ko"]):
    a, b = TE.find(v), TE.find(nhan)
    check("E nhan ky ko %r doc ra cung khoang voi %r" % (nhan, v),
          a and b and (a["from"], a["to"]) == (b["from"], b["to"]), (a, b))
_vd = TE.find("2026년 8월")
check("E vi du ko '2026년 8월' doc duoc", _vd and (_vd["from"], _vd["to"]) == ("2026-08-01", "2026-08-31"), _vd)

# ------------------------------------------------------------------ F. duong loi cua /analyze qua bat bien
import asyncio  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app import app as APP  # noqa: E402
from app.adapters import mes_token as MT  # noqa: E402

LOI = APP._PUBLIC_ERROR_DETAIL["internal_error"]
GHI = []
TRA = {}


async def _impl_gia(request, authorization):
    return dict(TRA)


async def _record_gia(**kw):
    GHI.append({"payload": kw.get("payload"), "content": HIS._assistant_text(kw.get("payload") or {})})


def _bb_hong(*a, **k):
    raise RuntimeError("build_blocks hong")


def _che_hong(*a, **k):
    raise RuntimeError("che hong")


THAT = {"impl": APP._analyze_impl, "record": HIS.record_exchange, "bb": RB.build_blocks, "che": MT.scrub_secrets}
CAU = {"vi": "sản lượng hôm nay", "en": "show me the output for today", "ko": "오늘 생산량"}


def goi(loc, tra, hong_bb=False, hong_che=False):
    TRA.clear()
    TRA.update(tra, session_id="s-b106-%s" % loc)
    GHI.clear()
    APP._analyze_impl, HIS.record_exchange = _impl_gia, _record_gia
    RB.build_blocks = _bb_hong if hong_bb else THAT["bb"]
    MT.scrub_secrets = _che_hong if hong_che else THAT["che"]
    try:
        r = goi_analyze(TestClient(APP.app, raise_server_exceptions=False),  # B111-t1: qua helper
            "/analyze", json={"input": CAU[loc], "context": {"mesToken": "token-test-b111-gia", "locale": loc, "session_id": "s-b106-%s" % loc,
                                                              "userId": "u@b106"}},
            headers={"Authorization": "Bearer " + API_KEY})
    finally:
        APP._analyze_impl, HIS.record_exchange = THAT["impl"], THAT["record"]
        RB.build_blocks, MT.scrub_secrets = THAT["bb"], THAT["che"]
    return r


def _la_loi_noi_bo(bl, cau=LOI):
    return ([b.get("type") for b in bl] == ["text", "notice"] and bl[0].get("content") == cau
            and bl[1].get("code") == "internal_error" and bl[1].get("message") == cau
            and bl[1].get("text_ref") == bl[0].get("id") is not None)


for loc in LOCALES:
    # B106 sua 2: LLM tra content rong (gpt-oss het max_tokens) -> build_blocks KHONG hong nhung khong co chu
    # B106 sua 3: cau theo ngon ngu cua luot (effective_locale cua cau hoi) — mot nguon CAU_THEO_MA
    cau_ngon = LOI_NGON[APP._effective_locale(CAU[loc], loc)[:2]]
    r = goi(loc, {"chat_text": "", "decision": {"mode": "chat"}})
    bl = (r.json() or {}).get("blocks") or []
    check("F LLM tra rong (%s): 200, notice internal_error + text cau co dinh theo ngon ngu (khong blocks [])" % loc,
          r.status_code == 200 and _la_loi_noi_bo(bl, cau_ngon), (r.status_code, bl))
    check("F LLM tra rong (%s): lich su content = cau co dinh theo ngon ngu" % loc,
          len(GHI) == 1 and GHI[0]["content"] == cau_ngon, GHI)
    r = goi(loc, {"chat_text": "", "decision": {"mode": "chat"}}, hong_bb=True)
    bl = (r.json() or {}).get("blocks") or []
    check("F build_blocks hong + chat_text rong (%s): 200, notice internal_error + text cau co dinh" % loc,
          r.status_code == 200 and _la_loi_noi_bo(bl), (r.status_code, bl))
    check("F build_blocks hong + chat_text rong (%s): lich su content = cau co dinh" % loc,
          len(GHI) == 1 and GHI[0]["content"] == LOI, GHI)
    r = goi(loc, {"chat_text": "Sản lượng TMS hôm nay: 90.", "decision": {"mode": "chat"}}, hong_bb=True)
    bl = (r.json() or {}).get("blocks") or []
    # B54 round 2 (deliberate): the answer has a number, so the shared choke point adds exactly one source block
    check("F build_blocks hong + co chat_text (%s): khoi text = chat_text, khong bao loi gia, dung 1 khoi source" % loc,
          r.status_code == 200 and [b.get("type") for b in bl if b.get("type") != "source"] == ["text"]
          and [b.get("type") for b in bl].count("source") == 1
          and bl[0].get("content") == "Sản lượng TMS hôm nay: 90.", bl)
    check("F build_blocks hong + co chat_text (%s): lich su content = chat_text" % loc,
          len(GHI) == 1 and GHI[0]["content"] == "Sản lượng TMS hôm nay: 90.", GHI)
    r = goi(loc, {"chat_text": "Bí mật tokXYZ", "decision": {"mode": "chat"}}, hong_che=True)
    j = r.json() or {}
    check("F che bi mat hong (%s): 200, error internal_error, blocks qua bat bien" % loc,
          r.status_code == 200 and j.get("error") == "internal_error" and _la_loi_noi_bo(j.get("blocks") or []),
          (r.status_code, j))
    check("F che bi mat hong (%s): khong lot noi dung goc" % loc, "tokXYZ" not in json.dumps(j, ensure_ascii=False))
    check("F che bi mat hong (%s): lich su luu content khong rong (cau co dinh)" % loc,
          len(GHI) == 1 and GHI[0]["content"] == LOI and "tokXYZ" not in json.dumps(GHI, ensure_ascii=False), GHI)
r = goi("vi", {"chat_text": "Xin chào.", "decision": {"mode": "chat"}})
check("F duong thuong khong doi: 1 khoi text = chat_text",
      r.status_code == 200 and [b.get("type") for b in r.json().get("blocks") or []] == ["text"]
      and GHI and GHI[0]["content"] == "Xin chào.", r.json())

# ------------------------------------------------------------------ D. dot bien (ban sao trong mkdtemp)
GOC = os.path.join(BACKEND, "app", "response_blocks.py")
import logging  # noqa: E402

logging.disable(logging.WARNING)  # ban dot bien log "[B106] khong co khoi text" — dung, nhung lam roi log
DOT_BIEN = {
    "build_blocks bo buoc bat bien": [(
        "    blocks = bao_dam_khoi_text(_dung_khoi(resp, locale, session_id, user_id), resp.get(\"chat_text\"), locale)",
        "    blocks = _dung_khoi(resp, locale, session_id, user_id)")],
    "clarify khong con la khoi mang chu": [('_KHOI_MANG_CHU = ("clarify", "notice")', '_KHOI_MANG_CHU = ("notice",)')],
    "notice khong con la khoi mang chu": [('_KHOI_MANG_CHU = ("clarify", "notice")', '_KHOI_MANG_CHU = ("clarify",)')],
    "dat text_ref nhung khong chen khoi text": [("                    san = _khoi_text(chu)\n                    out.append(san)\n",
                                                 "                    san = _khoi_text(chu)\n")],
    "clarify bo chat_text, chi ghep cau hoi": [("        if chat_text:\n            return _du_lua_chon(chat_text, b, ngon)\n",
                                                "        if False:\n            return chat_text\n")],
    "ko roi ve vi": [("    return _NGON[khung_tra_loi.ngon_ngu(locale)]",  # BAI56: quyet dinh ngon ngu nam o ktl.ngon_ngu
                      "    return _NGON[min(khung_tra_loi.ngon_ngu(locale), 1)]")],
    "khong mo ta ui_command": [("    return (mau[ngon] % col) if mau and col else \"\"", "    return \"\"")],
    "khong dung lai khoi text vua chen": [("for x in out + src if x.get(\"type\") == \"text\"",
                                           "for x in src if x.get(\"type\") == \"text\"")],
    "chat_text thang mo ta ui_command": [(
        "        chu = next((m for m in (_mo_ta_ui(x, ngon) for x in out if x.get(\"type\") == \"ui_command\") if m), \"\") "
        "or chinh",
        "        chu = chinh or next((m for m in (_mo_ta_ui(x, ngon) for x in out if x.get(\"type\") == \"ui_command\") "
        "if m), \"\")")],
    "bao_dam_co_chu chi ghi log, khong du phong": [("    if co_khoi_text_co_chu(out):\n        return out\n",
                                                    "    return out\n")],
    # B106 sua 3 — (1) thieu chu khong phai loi
    "thieu chu = loi (bo cau toi thieu, mat bang)": [("    if cau:\n        return [{\"type\": \"text\"",
                                                     "    if False:\n        return [{\"type\": \"text\"")],
    "notice thieu message khong dien theo ma": [("            b = dict(b, message=cau_theo_ma(b.get(\"code\"), ngon))\n",
                                                 "            pass\n")],
    "dem dong sai (moi bang tinh 1)": [("    n = sum(len(b.get(\"rows\") or []) for b in blocks if b.get(\"type\") == \"table\")",
                                        "    n = sum(1 for b in blocks if b.get(\"type\") == \"table\")")],
    # (2) clarify du lua chon, nguyen tu, P3(d)
    "clarify tin chat_text, khong bu lua chon": [("            return _du_lua_chon(chat_text, b, ngon)\n",
                                                  "            return chat_text\n")],
    "khop chuoi con thay nguyen tu": [(
        "    return bool(ten) and re.search(r\"(?<![\\w-])%s(?![\\w-])\" % re.escape(ten), chu, re.IGNORECASE) is not None",
        "    return bool(ten) and ten.lower() in chu.lower()")],
    "bo ten lua chon ky o ngon ngu khac": [(" + list((ky.get(str(o.get(\"value\") or \"\")) or {}).values())", "")],
    ">8 khong them con lai": [("    duoi = cau_muc_khac(len(opts) - HOI_LAI_TOI_DA, ngon) if len(opts) > HOI_LAI_TOI_DA else \"\"",
                               "    duoi = \"\"")],
    "bu het lua chon, khong cat 8": [("for o in opts[:HOI_LAI_TOI_DA]", "for o in opts")],
    # (3) cau loi theo ngon ngu
    "internal_error cua bao_dam_co_chu chi tieng Viet": [(
        "    return bao_dam_khoi_text([notice_loi_noi_bo(ngon)], \"\", locale)",
        "    return bao_dam_khoi_text([notice_loi_noi_bo()], \"\", locale)")],
    "cau theo ma luon ban vi": [("    return khung_tra_loi.cau_theo_ma(code, _ngon(locale))",  # BAI56: cau o ktl, response_blocks chi chuyen
                                 "    return khung_tra_loi.cau_theo_ma(code, \"vi\")")],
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

# Dot bien history.py (ban sao trong mkdtemp, nap bang importlib; ham goi response_blocks THAT)
GOC_H = os.path.join(BACKEND, "app", "history.py")
DOT_BIEN_H = {
    "/history bo luat (tra blocks luu nguyen)": [("        return bao_dam_co_chu(resp[\"blocks\"], content, locale)",
                                                  "        return list(resp[\"blocks\"])")],
    "/history tin legacy rong khong qua luat": [(
        "    return bao_dam_co_chu([{\"type\": \"text\", \"format\": \"markdown\", \"content\": content or \"\"}], \"\", locale)",
        "    return [{\"type\": \"text\", \"format\": \"markdown\", \"content\": content or \"\"}]")],
    "preview lay Message.content": [("    return \"\\n\\n\".join(", "    return str(content or \"\") or \"\\n\\n\".join(")],
}
for ten_db, sua in DOT_BIEN_H.items():
    d = tempfile.mkdtemp(prefix="b106_dbh_")
    try:
        p = os.path.join(d, "history_db.py")
        shutil.copyfile(GOC_H, p)
        s = open(p, encoding="utf-8").read()
        ok = all(s.count(a) == 1 for a, _ in sua)
        for a, b in sua:
            s = s.replace(a, b)
        open(p, "w", encoding="utf-8").write(s)
        check("dot bien history %r: chuoi goc co dung 1 lan" % ten_db, ok)
        spec = importlib.util.spec_from_file_location("his_db_%d" % abs(hash(ten_db)), p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        so_loi = kiem_his(mod)
        check("dot bien history %r bi bat (%d loi)" % (ten_db, so_loi), so_loi > 0)
    finally:
        shutil.rmtree(d, ignore_errors=True)

print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
