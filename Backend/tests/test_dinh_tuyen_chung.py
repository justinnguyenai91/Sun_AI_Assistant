# -*- coding: utf-8 -*-
"""B65-4 luot 1 — mot ham dinh tuyen (planner/dinh_tuyen.py): bo chon da quyet thi regex khong duoc de.

A. dinh_tuyen thuan: kind hop le -> tuyen = kind, KHONG goi du_phong; None / kind la / JSON la -> du_phong;
   du_phong thieu / nem loi / tra rac -> tuyen None, khong nem loi; cau rong / ky tu dac biet / surrogate.
   gop_y chi khi about_result + cau khong hoi so. BANG_UU_TIEN co R0/E2/E3/E4/E5, moi muc co ly do + viec goc.
B. chon=None: _dinh_tuyen_du_phong ra DUNG tuyen + nguon nhu ba cong regex cua 12273de (ban chep lai o day)
   tren luoi cau x rewrite_meta x needs_rewriter_ok x strength.
C. E2 thu hep (tool_selector.select, Groq gia): select giu about_result khi ctx khong co history;
   ha chi o lop bang khi co history. _RULES co dong gop y / phan bien.
D. Qua /analyze (Groq / planner / Redis gia): 3 tin 13/10 + "theo model thi sao?" (E1) + "cam on nhe" + chon None;
   select that bai -> 200 llm_busy / llm_unclear, tuyen chat, 0 planner; log [GopY]; intent.tuyen.
E. Grep gac: regex cu chi trong ham du phong; khong con _names_data( trong tool_selector; duong song E5 la route_chat_by_ticket.
F. Luot 2: bo chon chay TRUOC cong tu khoa (T15 toi duoc bo chon; xa giao phien moi +1 luot select — dem in
   ra); select None / loi / timeout / khong khoa Groq -> 200 llm_busy, 0 planner; R0 (do moi B58v, hoi sau)
   truoc bo chon; B11b2v2(2) may chu / Sun loi; token MES chi cho tuyen data; H44=b answer_kind gop_y.
G. Eval dinh tuyen offline: cases_dinh_tuyen.yaml nap duoc, run_eval tuyen_nhan / behavior tuyen / score_tuyen.
H. ra_soat nhom gop_y (che du lieu, md, payload LLM, uu tien sau nhom cu) + admin hien thi / bao cao cu.

Chay:  python tests/test_dinh_tuyen_chung.py   (tu thu muc Backend). Khong goi Groq / MES / Redis / DB that.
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
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b65-4"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokB65-4-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b654:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import dinh_tuyen as dt  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
import _fake_selector as fs  # noqa: E402
import _ticket as tk  # noqa: E402
import _ticket_plan as _tp  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


TIN_1 = "tình hình sản xuất hôm nay"
TIN_2 = "Sao bạn lại phán định KPI khi đang diễn ra sản xuất ?"
TIN_3 = "Thống kê theo model đi"


# ============================================================================ A. dinh_tuyen thuan
def phan_a():
    goi = []

    def dp(cau, nc):
        goi.append(cau)
        return {"tuyen": "data", "ly_do": "x"}

    for k in ("data", "about_result", "chat", " CHAT ", "About_Result"):
        goi.clear()
        r = dt.dinh_tuyen(TIN_2, {"kind": k}, {}, dp)
        check("A1 kind %r -> tuyen %s, khong goi du phong" % (k, k.strip().lower()),
              r["tuyen"] == k.strip().lower() and not goi and r["ly_do"].startswith("bo_chon"))
    for chon in (None, {}, {"kind": None}, {"kind": "query"}, {"kind": 3}, {"kind": ["chat"]}, "chat", 5, [],
                 {"tool": "san_luong"}):
        goi.clear()
        r = dt.dinh_tuyen(TIN_2, chon, {}, dp)
        check("A2 chon %r -> du phong" % (chon,), r["tuyen"] == "data" and goi == [TIN_2]
              and r["ly_do"].startswith("du_phong"))

    def dp_loi(cau, nc):
        raise ValueError("hong")

    for f, ten in ((None, "thieu"), (dp_loi, "loi"), (lambda c, n: "data", "chuoi"),
                   (lambda c, n: {"tuyen": "planner"}, "tuyen la"), (lambda c, n: None, "None"), ("x", "khong goi duoc")):
        r = dt.dinh_tuyen("abc", None, None, f)
        check("A3 du phong %s -> tuyen None, khong nem loi" % ten, isinstance(r, dict) and r["tuyen"] is None)
    for cau in ("", "   ", "???!!!", "\x00\x07", "\ud800abc", None, 123, "a" * 20000, "🙂🙂"):
        try:
            r = dt.dinh_tuyen(cau, None, None, appmod._dinh_tuyen_du_phong)
            r2 = dt.dinh_tuyen(cau, {"kind": "about_result"}, None, None)
            check("A4 cau %r -> khong nem loi" % (str(cau)[:12],), r["tuyen"] in dt.TUYEN + (None,)
                  and r2["tuyen"] == "about_result")
        except Exception as e:  # noqa: BLE001
            check("A4 cau %r nem %s" % (str(cau)[:12], type(e).__name__), False)
    # ngu canh thieu khoa / None / sai kieu
    for nc in (None, {}, {"rewrite_meta": "x"}, {"rewrite_meta": {"kind": None}}, [], "abc"):
        r = dt.dinh_tuyen("cảm ơn nhé", None, nc, appmod._dinh_tuyen_du_phong)
        check("A5 ngu canh %r -> khong nem loi" % (nc,), r["tuyen"] in dt.TUYEN + (None,))
    # gop y: about_result tu cau khong hoi so
    # 1B-G2: gop_y comes only from the turn frame, never from the text.
    check("A6 tin 13/10 la gop y", dt.dinh_tuyen(TIN_2, {"kind": "about_result"}, {"loai_cau": "gop_y"})["gop_y"] is True)
    for c in ("bao nhiêu % là lỗi?", "line nào thấp nhất?", "tính giúp tỷ trọng", "how many lines?",
              "có 3 line thôi à", "tổng là bao nhiêu"):
        check("A7 hoi so khong phai gop y: %s" % c, dt.dinh_tuyen(c, {"kind": "about_result"})["gop_y"] is False)
    check("A8 chat khong gop y", dt.dinh_tuyen(TIN_2, {"kind": "chat"})["gop_y"] is False)
    # ReDoS: regex tro bang cu tren chuoi ~2000-20000 ky tu
    import time as _time
    for xau in ("bao " * 3000, "may " * 3000, "ty " * 3000 + "!", "bảng " * 2000 + "vừa", "a​" * 5000,
                "tinh" * 4000, " " * 20000 + "x"):
        t0 = _time.process_time()
        dt.dinh_tuyen(xau, {"kind": "about_result"})
        dt.dinh_tuyen(xau, None, {"needs_rewriter_ok": True}, appmod._dinh_tuyen_du_phong)
        check("A15 ReDoS %r... < 1s" % xau[:12], _time.process_time() - t0 < 1.0)
    # ky tu trang la / hoa thuong / khong dau
    check("A16 ZWSP / NBSP / hoa thuong khong doi gop y",
          dt.dinh_tuyen("SAO\xa0BẠN​ LẠI phán định", {"kind": "about_result"}, {"loai_cau": "gop_y"})["gop_y"] is True
          and dt.dinh_tuyen("BAO NHIÊU line", {"kind": "about_result"})["gop_y"] is False
          and dt.dinh_tuyen("bao nhieu line", {"kind": "about_result"})["gop_y"] is False)
    # bang uu tien
    ma = [m.get("ma") for m in dt.BANG_UU_TIEN]
    check("A10 BANG_UU_TIEN = R0, E1, E2, E3, E4 (B65-4c), E5 (B65-4d)", ma == ["R0", "E2", "E3", "E4", "E5"])
    check("A11 moi muc co ly do + viec goc + o dau",
          all(str(m.get(k) or "").strip() for m in dt.BANG_UU_TIEN for k in ("ly_do", "viec_goc", "o_dau", "ten")))
    # E3: chat + chu de chi kho (luot quet) -> du phong (khoi B10s2b2g); chi True dung kieu moi tinh
    goi.clear()
    r = dt.dinh_tuyen("số lượt quét tháng 9 theo line", {"kind": "chat"}, {"chu_de_chi_kho": True}, dp)
    check("A12 E3 chat + chi kho -> du phong", r["tuyen"] == "data" and goi and r["ly_do"].startswith("du_phong"))
    for v in (False, None, 1, "true", [True]):
        goi.clear()
        r = dt.dinh_tuyen("cảm ơn nhé", {"kind": "chat"}, {"chu_de_chi_kho": v}, dp)
        check("A13 E3 co %r (khong phai True) -> chat" % (v,), r["tuyen"] == "chat" and not goi)
    for k in ("data", "about_result"):
        r = dt.dinh_tuyen("số lượt quét", {"kind": k}, {"chu_de_chi_kho": True}, dp)
        check("A14 E3 chi ap cho chat (%s giu)" % k, r["tuyen"] == k)


# ============================================================================ B. chon=None == 12273de
_CU_RE = re.compile(
    r"(bảng|kết\s*quả|số\s*liệu|dữ\s*liệu|danh\s*sách|list|table|result)\s*"
    r"(vừa\s*(rồi|xem|nãy)|trên|ở\s*trên|này|đó|above|previous)"
    r"|(vừa\s*rồi|vừa\s*xem|ở\s*trên|bên\s*trên|table\s+above)")


def _cu(cau, rewrite_meta, needs, strength):
    """Chep y nguyen ba cong app.py:1885-1951 cua 12273de -> (tuyen, source)."""
    if _CU_RE.search(str(cau).lower()):
        rewrite_meta = dict(rewrite_meta or {})
        rewrite_meta["kind"] = "question_about_result"
    struct = appmod._followup_without_llm(cau)
    if needs and struct:
        needs = False
    if needs and (not rewrite_meta or str(rewrite_meta.get("kind") or "") not in
                  ("data_query", "question_about_result")):
        return "chat", "gate"
    if rewrite_meta and rewrite_meta.get("kind") == "other" and not struct and strength != "strong":
        return "chat", "rewriter"
    if rewrite_meta and rewrite_meta.get("kind") == "question_about_result":
        return "about_result", None
    return "data", None


def phan_b():
    caus = [TIN_1, TIN_2, TIN_3, "theo model thì sao?", "Liệt kê PO đang chạy hôm qua", "cảm ơn nhé",
            "trong bảng vừa rồi line nào cao nhất", "kết quả trên có đúng không", "tuần này nhé",
            "thế còn TMS?", "con chat luong thi sao?", "xin chào", "vì sao lỗi line FC01 tháng 9 tăng?",
            "tại sao máy chủ lỗi", "dữ liệu mới nhất là ngày nào?",
            "từ 5/9 đến 20/9 mỗi ca quét bao nhiêu lượt", "lượt quét tháng 9 theo PO", "", "???"]
    rms = [None, {"kind": "data_query"}, {"kind": "question_about_result"}, {"kind": "other"},
           {"kind": "other", "rewritten": "x", "is_followup": True}, {}]
    n = 0
    for c in caus:
        for rm in rms:
            for needs in (True, False):
                for st in ("strong", "weak", "followup", ""):
                    r = dt.dinh_tuyen(c, None, {"rewrite_meta": copy.deepcopy(rm), "needs_rewriter_ok": needs,
                                                "strength": st}, appmod._dinh_tuyen_du_phong)
                    cu = _cu(c, copy.deepcopy(rm), needs, st)
                    moi = (r["tuyen"], r.get("nguon"))
                    n += 1
                    check("B chon=None giong 12273de: %r rm=%r needs=%s st=%s -> %r (cu %r)"
                          % (c[:30], rm, needs, st, moi, cu), moi == cu)
    check("B luoi du lon (%d ca)" % n, n >= 800)


# ============================================================================ C. E2 thu hep
class FakeCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return copy.deepcopy(self.store.get(key))

    async def set(self, key, value, ttl=3600):
        self.store[key] = json.loads(json.dumps(value, ensure_ascii=False))

    async def delete(self, key):
        self.store.pop(key, None)


class Groq:
    plan = None
    goi = 0

    @staticmethod
    async def chat_async(payload, timeout):
        msgs = payload.get("messages") or []
        if msgs and "CONG CU:" in str(msgs[0].get("content")):
            Groq.goi += 1
            if isinstance(Groq.plan, str):
                return {"choices": [{"message": {"content": Groq.plan}}]}
            if Groq.plan is None:
                raise RuntimeError("Groq 429 gia")
            return {"choices": [{"message": {"content": json.dumps(Groq.plan)}}]}
        raise RuntimeError("b65-4: khong goi LLM ngoai chon cong cu")


HOM_NAY = te.today_vn().isoformat()
NC_SX = {"factory_code": "TMS", "last_entity": "production", "last_time_from": HOM_NAY, "last_time_to": HOM_NAY}


def _loai_chat(text):
    t = (text or "").lower()
    if ("cảm ơn" in t or "xin chào" in t or "hello" in t or "bạn là ai" in t
            or t.strip() in ("ok",)):
        return "chao_hoi"
    return "ngoai_pham_vi"


_ISO_NGAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _ky_cu(plan):
    """(from, to) ISO dates the old plan already carries, else (None, None).
    Sources in order: args.from/to, time_result.from/to, khung.thoi_gian
    from/to (the multi-metric prior-frame shape). No text is read: the
    period comes from the plan itself, never from the question words."""
    for nguon in (plan.get("args"), plan.get("time_result"),
                   (plan.get("khung") or {}).get("thoi_gian")):
        if not isinstance(nguon, dict):
            continue
        frm = str(nguon.get("from") or "")[:10]
        to = str(nguon.get("to") or "")[:10]
        if _ISO_NGAY.match(frm) and _ISO_NGAY.match(to):
            return frm, to
    return None, None


def _phieu(text, plan):
    """E158 V4: bo chon tra phieu (ticket) thay ke hoach cu; chi doi phan dung dau vao.
    D3/F9 (about_result + khung.loai_cau=gop_y): phieu gop_y (loai_cau don) — LLM that phan
    loai cau che / gop y ve ket qua truoc (khong neu doi tuong moi) thanh gop_y; tuyen chat,
    intent.gop_y True, log [GopY]. Khang dinh hanh vi gop_y giu, khong giu tuyen about_result.
    E182 V2: to_ticket copies only khung.thoi_gian, so a period the old plan
    carries in args.from/to was dropped and the app asked the period back
    (luot2 D1/D2/D3/D5/D8). The ticket now carries that period as a named
    range (tk.range_); the keyword fallback below only fires when the ticket
    still has no period at all (e.g. D1: the plan carries none, only the
    text names "hom nay")."""
    if plan is None or isinstance(plan, str) or not isinstance(plan, dict):
        return plan
    khung = plan.get("khung") if isinstance(plan.get("khung"), dict) else {}
    if plan.get("kind") == "about_result" and khung.get("loai_cau") == "gop_y":
        t = _tp.to_ticket({"kind": "chat", "khung": {"chu_the": "khong_ro"}})
        t["loai_cau"] = "gop_y"
        return t
    if plan.get("kind") == "data" and not khung.get("y_dinh") and any(
            p in (text or "").lower()
            for p in ("năm sau", "năm tới", "tháng sau", "tuần sau", "ngày mai")):
        # Ky tuong lai tuong doi: phieu khong bieu dien duoc (ontology vi_tri chi co
        # nay/truoc/truoc_nua; _ky_lich_range khong co "sau"; probe: du co "sau" thi
        # kiem_khung van cat thoi_gian) -> giu ke hoach cu de giu chan period_future; S2 quyet.
        return plan
    if plan.get("kind") == "chat":
        t = _tp.to_ticket({"kind": "chat", "khung": {"chu_the": "khong_ro"}})
        t["loai_cau"] = _loai_chat(text)
        return t
    try:
        t = _tp.to_ticket(plan)
    except ValueError:
        # Ke hoach la / khong hop le (vd C10 kind hoi_lai): de bo chon tu loai, nhu cu.
        return plan
    if plan.get("kind") == "data":
        # E182 V2: the old plan's own period rides on the ticket first.
        _frm, _to = _ky_cu(plan)
        if _frm and _to and t["thoi_gian"].get("kieu") in (None, "", "khong_co"):
            t["thoi_gian"] = tk.range_(_frm, _to)
        # Ky da neu trong cau hoi, phieu van khong_co: thoi_gian khong_co
        # kich hoi lai ky (bai hoc ksc) — chi khi phieu van chua co ky.
        if t["thoi_gian"].get("kieu") in (None, "", "khong_co"):
            low = (text or "").lower()
            if "hôm nay" in low:
                t["thoi_gian"] = dict(t["thoi_gian"], **fs.calendar("hôm nay", "ngay", "nay"))
            elif "hôm qua" in low:
                t["thoi_gian"] = dict(t["thoi_gian"], **fs.calendar("hôm qua", "ngay", "truoc"))
            elif "tuần này" in low:
                t["thoi_gian"] = dict(t["thoi_gian"], **fs.calendar("tuần này", "tuan", "nay"))
            elif " nay " in (" " + low + " "):
                t["thoi_gian"] = dict(t["thoi_gian"], **fs.calendar("nay", "ngay", "nay"))
    return t


def _sel(cau, ctx, plan):
    Groq.plan = _phieu(cau, plan)
    for k in [k for k in FC.store if k.startswith("toolsel:")]:
        FC.store.pop(k, None)
    return asyncio.new_event_loop().run_until_complete(ts.select(cau, copy.deepcopy(ctx), "vi"))


def phan_c():
    ab = {"kind": "about_result"}
    r = _sel(TIN_2, NC_SX, ab)
    check("C1 tin 13/10 (thuc the production, 'dang'=now) -> giu about_result", (r or {}).get("kind") == "about_result")
    # G2-0411: expectation follows current rule (GS E500 pattern).
    check("C2 'PO dang chay hom qua' -> giu about_result (khong history)",
          (_sel("Liệt kê PO đang chạy hôm qua", NC_SX, ab) or {}).get("kind") == "about_result")
    # G2-0411: expectation follows current rule (GS E500 pattern).
    check("C3 'san luong hom qua' (ky khac) -> giu about_result (khong history)",
          (_sel("sản lượng hôm qua thấp vậy sao?", NC_SX, ab) or {}).get("kind") == "about_result")
    check("C4 'san luong hom nay thap vay sao' (dung bang) -> giu",
          (_sel("sản lượng hôm nay thấp vậy sao?", NC_SX, ab) or {}).get("kind") == "about_result")
    # G2-0411: expectation follows current rule (GS E500 pattern).
    check("C5 'loi hom nay' (thuc the khac) -> giu about_result (khong history)",
          (_sel("lỗi hôm nay thì sao, có cao không", NC_SX, ab) or {}).get("kind") == "about_result")
    check("C6 ngu canh ky dang ISO co gio van so khop 10 ky tu",
          (_sel("sản lượng hôm nay thấp vậy sao?", dict(NC_SX, last_time_from=HOM_NAY + "T00:00:00",
                                                         last_time_to=HOM_NAY + " 23:59"), ab) or {}).get("kind")
          == "about_result")
    # G2-0411: expectation follows current rule (GS E500 pattern).
    check("C7 thieu last_entity (con ky) -> giu about_result (khong history)",
          (_sel(TIN_2, {"last_time_from": HOM_NAY, "last_time_to": HOM_NAY}, ab) or {}).get("kind")
           == "about_result")
    # G2-0411: expectation follows current rule (GS E500 pattern).
    check("C8 ngu canh rong -> giu about_result (khong history)",
          (_sel(TIN_2, {}, ab) or {}).get("kind") == "about_result")
    check("C9 Groq tra JSON hong -> None", _sel(TIN_2, NC_SX, "khong phai json") is None)
    check("C10 Groq tra kind la -> None", _sel(TIN_2, NC_SX, {"kind": "hoi_lai"}) is None)
    # C11 (KHOAN-BO-DOC-GIO-HOI-SAU #4) da xoa cung ham chet _khac_ngu_canh.
    # 1B-G2: the prompt now states the about_result rule (gop y / che)
    # and the XEM-so-lieu -> data rule, without the old feedback example.
    check("C12 _RULES co dong gop y / che -> about_result, XEM -> data",
          re.search(r"gop\s*y\s*/\s*che", ts._RULES) is not None
          and "Xin XEM so lieu" in ts._RULES
          and "sao ban lai ket luan" not in ts._RULES)
    # C13 (KHOAN-BO-DOC-GIO-HOI-SAU #4) da xoa cung ham chet _names_data.


# ============================================================================ D. qua /analyze
class Ctx:
    saved = {}

    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return dict(Ctx.saved)

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


class Planner:
    requests = []

    @staticmethod
    async def execute(request):
        Planner.requests.append(request)
        dec = {"entity": "production", "action": "statistic", "group_by": ["line"], "order_by": None,
               "limit": None, "metrics": None, "template_id": "x", "adapter": "oee", "viz": "table",
               "filters": {"factoryCode": "TMS", "from": HOM_NAY, "to": HOM_NAY}}
        return {"data": [{"lineCode": "L1", "qty": 5}], "count": 1, "_execution_plan": dec, "_semantic_plan": None}


class Dem:
    route = 0
    about = 0
    mes = 0


async def fake_request(method, url, **kw):
    Dem.mes += 1
    return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


async def fake_intent(query):
    return {"intent": "statistic", "source": "b65-4"}


async def fake_none(*a, **kw):
    return None


async def fake_analysis(**kw):
    return "nhan xet gia"


async def fake_about(*a, **kw):
    Dem.about += 1
    return "tra loi bang cu gia"


def fake_route(messages, *a, **kw):
    Dem.route += 1
    return "TRA LOI GIA"


class BatLog(logging.Handler):
    dong = []

    def emit(self, record):
        try:
            BatLog.dong.append(record.getMessage())
        except Exception:  # noqa: BLE001
            pass


FC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
        "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse,
        "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
        "analysis": synthesis.generate_analysis, "about": synthesis.answer_about_result,
        "request": mes_gateway.request, "planner": appmod.planner}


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
    RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete


def restore():
    RC.get, RC.set, RC.delete = REAL["get"], REAL["set"], REAL["delete"]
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


def ask(client, text, plan, sid, saved=None, bang=None):
    Groq.plan = _phieu(text, plan)
    for k in [k for k in FC.store if k.startswith("toolsel:") or k.startswith("session:")]:
        FC.store.pop(k, None)
    if bang is not None:
        FC.store["session:%s:last_result" % sid] = copy.deepcopy(bang)
    Ctx.saved = dict(saved or {})
    Planner.requests = []
    Dem.route = Dem.about = Dem.mes = 0
    BatLog.dong = []
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": sid,
                                                                    "factoryCode": "TMS"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


def _intent(b):
    return (b or {}).get("intent") or {}


def phan_d():
    client = TestClient(appmod.app, raise_server_exceptions=False)
    bang = [{"lineCode": "L1", "qty": 100}, {"lineCode": "L2", "qty": 80}]
    nc_model = dict(NC_SX, last_group_by=["line"])
    # Tin 1: cau du lieu moi -> planner
    code, b = ask(client, TIN_1, {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}, "d1")
    check("D1 tin 1 -> planner (%s)" % code, code == 200 and len(Planner.requests) >= 1)
    # Tin 2: selector chat -> 0 planner, 0 MES (loi 13/10 duong a)
    code, b = ask(client, TIN_2, {"kind": "chat"}, "d2", saved=NC_SX, bang=bang)
    check("D2 tin 2 chon chat -> chat, 0 planner / MES (%s %s)" % (code, _intent(b)),
          code == 200 and not Planner.requests and Dem.mes == 0 and _intent(b).get("tuyen") == "chat"
          and b.get("chat_text") == "TRA LOI GIA")
    # Tin 2: gop_y (thach thuc cau tra loi truoc, khong neu doi tuong moi) -> phieu gop_y (E158 V4,
    # de-bai (B)): tuyen chat, intent.gop_y True, log [GopY] (D4), 0 planner / 0 MES.
    # Khong con tuyen about_result / bang cu nhu duong ke-hoach-cu.
    code, b = ask(client, TIN_2, {"kind": "about_result", "khung": {"loai_cau": "gop_y"}}, "d3", saved=NC_SX, bang=bang)
    check("D3 tin 2 phieu gop_y -> chat gop_y, 0 planner / MES (%s %s)" % (code, _intent(b)),
          code == 200 and not Planner.requests and Dem.mes == 0 and _intent(b).get("tuyen") == "chat"
          and _intent(b).get("gop_y") is True and bool(b.get("chat_text")))
    check("D4 tin 2 -> log [GopY]", any(m.startswith("[GopY]") for m in BatLog.dong))
    # about_result khong bang cu -> giu hanh vi cu: tra loi hoi thoai, khong planner
    code, b = ask(client, TIN_2, {"kind": "about_result"}, "d5", saved=NC_SX)
    check("D5 about_result khong bang -> chat, 0 planner (%s)" % _intent(b),
          code == 200 and not Planner.requests and b.get("chat_text") == "TRA LOI GIA")
    # Tin 3: theo model, bang moi -> planner
    code, b = ask(client, TIN_3, {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS", "group_by": ["model"]}},
                  "d6", saved=nc_model, bang=bang)
    check("D6 tin 3 -> planner (%s)" % code, code == 200 and len(Planner.requests) >= 1)
    # E158 V4: "theo model thi sao?" la XEM chieu moi -> LLM that phat phieu du_lieu (khong phai
    # about_result; E1 ep_doi_chieu da duoc 1B.5 go co chu y). Dau vao sua thanh phieu du_lieu.
    code, b = ask(client, "theo model thì sao?", {"kind": "data", "tool": "san_luong",
                                                  "args": {"factory": "TMS", "group_by": ["model"]}},
              "d7", saved=nc_model, bang=bang)
    check("D7 'theo model thi sao?' phieu du_lieu -> planner (%s)" % code,
          code == 200 and len(Planner.requests) >= 1 and Dem.about == 0)
    # cam on -> chat
    code, b = ask(client, "cảm ơn nhé", {"kind": "chat"}, "d8", saved=NC_SX, bang=bang)
    check("D8 cam on -> chat (%s)" % _intent(b), code == 200 and not Planner.requests
          and _intent(b).get("tuyen") == "chat" and not any(m.startswith("[GopY]") for m in BatLog.dong))
    # 1B.6: expectation follows current rule (GS E500 pattern).
    code, b = ask(client, "cảm ơn nhé", None, "d9", saved=NC_SX, bang=bang)
    check("D9 chon None + cam on -> 200 llm_busy, tuyen chat, 0 planner (%s)" % _intent(b),
          code == 200 and not Planner.requests and _intent(b).get("source") == "llm_busy"
          and _intent(b).get("intent") == "chat" and bool(b.get("chat_text"))
          and isinstance(b.get("retry_in"), int) and b.get("retry_in") >= 5)
    # 1B.6: expectation follows current rule (GS E500 pattern).
    code, b = ask(client, "trong bảng vừa rồi line nào ổn định", None, "d10", saved=NC_SX, bang=bang)
    check("D10 chon None + 'bang vua roi' -> 200 llm_busy, tuyen chat, khong bang cu (%s)" % _intent(b),
          code == 200 and not Planner.requests and Dem.about == 0
          and _intent(b).get("source") == "llm_busy" and _intent(b).get("intent") == "chat")
    # 1B.6: expectation follows current rule (GS E500 pattern).
    code, b = ask(client, TIN_2, None, "d11", saved=NC_SX, bang=bang)
    check("D11 chon None + tin 2 -> 200 llm_busy, tuyen chat, 0 planner (%s)" % _intent(b),
          code == 200 and not Planner.requests and _intent(b).get("source") == "llm_busy"
          and _intent(b).get("intent") == "chat")
    # Chon data + 'bang vua roi': bo chon da quyet -> regex khong de
    code, b = ask(client, "liệt kê bảng vừa rồi theo model", {"kind": "data", "tool": "san_luong",
                                                              "args": {"factory": "TMS", "group_by": ["model"]}},
                  "d12", saved=nc_model, bang=bang)
    check("D12 chon data + 'bang vua roi' -> van data (%s)" % code, code == 200 and len(Planner.requests) >= 1)
    # Selector JSON hong / kind la -> nhu None
    # 1B.6: expectation follows current rule (GS E500 pattern). json_hong is not in
    # BUSY_CODES (tool_selector.py:321), so a broken selector JSON is llm_unclear,
    # not llm_busy; see CAN-S2 in XONG.txt (KHOANH table lumped it as llm_busy).
    code, b = ask(client, "cảm ơn nhé", "{khong json", "d13", saved=NC_SX, bang=bang)
    check("D13 JSON hong -> 200 llm_unclear, tuyen chat, khong 500 (%s)" % _intent(b),
          code == 200 and _intent(b).get("source") == "llm_unclear"
          and _intent(b).get("intent") == "chat" and b.get("needs_clarification") is True
          and "retry_in" not in b)
    for cau in ("???", "!!!", "​"):
        code, b = ask(client, cau, {"kind": "chat"}, "d14", saved=NC_SX)
        check("D14 cau %r -> khong 500 (%s)" % (cau, code), code in (200, 400, 422))
    # E158 V4: "the con TMS ?" doi nha may -> LLM that phat phieu du_lieu nha may TMS (khong phai
    # chat; E5 da duoc 1B.5 go co chu y). Dau vao sua thanh phieu du_lieu; xa giao cung bang -> chat.
    nc_dj = dict(NC_SX, factory_code="DJVN")
    code, b = ask(client, "thế còn TMS ?", {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}},
              "d15", saved=nc_dj, bang=bang)
    check("D15 'the con TMS ?' phieu du_lieu TMS tren bang DJVN -> planner (%s)" % _intent(b),
          code == 200 and len(Planner.requests) >= 1)
    code, b = ask(client, "cảm ơn nhé", {"kind": "chat"}, "d16", saved=nc_dj, bang=bang)
    check("D16 E5 'cam on nhe' tren bang DJVN -> van chat (%s)" % _intent(b),
          code == 200 and not Planner.requests and _intent(b).get("tuyen") == "chat")


# ============================================================================ E. grep gac
def _than_ham(src, ten):
    m = re.search(r"^def %s\(.*?(?=^\S)" % re.escape(ten), src, re.S | re.M)
    return m.group(0) if m else ""


def phan_e():
    goc = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app"))
    app_src = open(os.path.join(goc, "app.py"), encoding="utf-8").read()
    ts_src = open(os.path.join(goc, "planner", "tool_selector.py"), encoding="utf-8").read()
    dt_src = open(os.path.join(goc, "planner", "dinh_tuyen.py"), encoding="utf-8").read()
    dp = _than_ham(app_src, "_dinh_tuyen_du_phong")
    ngoai = app_src.replace(dp, "")
    check("E1 ham du phong ton tai", "_followup_without_llm(" in dp and "_refers_to_last_table" in dp)
    check("E2 _refers_to_last_table chi trong du phong", "_refers_to_last_table" not in ngoai)
    goi_fw = [ln for ln in ngoai.splitlines() if "_followup_without_llm(" in ln and "def _followup_without_llm" not in ln]
    # Ngoai le duy nhat: rewriter quyet dinh co cho model local khong (khong phai cong dinh tuyen)
    check("E3 _followup_without_llm( ngoai du phong chi o allow_local cua rewriter (%d)" % len(goi_fw),
          len(goi_fw) == 1 and "allow_local" in goi_fw[0])
    check("E4 khong con _struct_followup / cong 'other' trong app.py",
          "_struct_followup" not in app_src and 'rewrite_meta.get("kind") == "other"' not in app_src)
    # KHOAN-BO-DOC-GIO-HOI-SAU #4: _names_data da xoa; E5 gio ghim duong song route_chat_by_ticket (dinh_tuyen E5).
    goi_nd = [ln for ln in ts_src.splitlines() if "_names_data(" in ln]
    check("E5 khong con _names_data( trong tool_selector; duong song la route_chat_by_ticket",
          not goi_nd and "def route_chat_by_ticket(" in ts_src)
    # 1B.6 / D7: expectation follows current rule (GS E500 pattern).
# HAM-CHET V1 (GS E516): ep_doi_chieu removed, no production caller
# E6 called it directly and was removed with it; the live path is covered by D7.

    check("E7 dinh_tuyen goi mot lan trong app.py", app_src.count("_dinh_tuyen(user_input, tool_plan") == 1)
    check("E8 dinh_tuyen.py thuan (khong I/O / mang / LLM)",
          not re.search(r"^\s*(import|from)\s+(os|httpx|requests|asyncio|socket|app\.|\.\.?\w)", dt_src, re.M)
          and "open(" not in dt_src)
    _i = app_src.find("[GopY]")
    _quanh = "\n".join(ln for ln in app_src[_i - 600:_i + 400].splitlines() if not ln.strip().startswith("#"))
    check("E9 [GopY] chi ghi log, khong ghi message_feedback / DB",
          _i > 0 and not re.search(r"message_feedback|INSERT|execute\(|record_feedback", _quanh))


# ============================================================================ F. luot 2: bo chon truoc cong tu khoa
T15 = "Tra trong kho dữ liệu: từ 5/9 đến 20/9/2026 mỗi ca quét"
XA_GIAO = ("cảm ơn nhé", "xin chào", "bạn là ai", "ok", "hello")


class HangDoi:
    """Thay meter._QUEUE: bat dong request_log (answer_kind) ma khong can DB."""
    dong = []
    hong = False

    def put(self, item):
        if HangDoi.hong:
            raise RuntimeError("request_log ghi loi gia")
        HangDoi.dong.append(item)


def _kind_log():
    ks = [r.get("answer_kind") for loai, r in HangDoi.dong if loai == "request"]
    return ks[-1] if ks else None


def phan_f():
    from app.response_blocks import answer_kind
    from app.services import data_freshness
    from app.usage import meter

    client = TestClient(appmod.app, raise_server_exceptions=False)
    bang = [{"lineCode": "L1", "qty": 100}, {"lineCode": "L2", "qty": 80}]

    # F1 xa giao phien moi: +1 luot tool_select so voi 12273de (0 select + 1 chat), 0 planner / MES
    them = 0
    for cau in XA_GIAO:
        Groq.goi = 0
        code, b = ask(client, cau, {"kind": "chat"}, "f1")
        them += Groq.goi
        check("F1 %r phien moi chon chat -> chat, 1 select + 1 chat LLM, 0 planner (%s goi=%d route=%d)"
              % (cau, _intent(b), Groq.goi, Dem.route),
              code == 200 and Groq.goi == 1 and Dem.route == 1 and not Planner.requests and Dem.mes == 0
              and _intent(b).get("tuyen") == "chat")
    print("F1 DEM: %d cau xa giao phien moi -> them %d luot tool_select (12273de: 0)" % (len(XA_GIAO), them))
    # cung cau, cung ngay, cung ngu canh -> cache cua bo chon: lan 2 khong goi LLM chon
    Groq.goi = 0
    Groq.plan = _phieu("cảm ơn bạn", {"kind": "chat"})
    goi_analyze(client, "/analyze", json={"input": "cảm ơn bạn", "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": "f1b",
                                                                    "factoryCode": "TMS"}},
                headers={"Authorization": "Bearer " + API_KEY})
    goi_analyze(client, "/analyze", json={"input": "cảm ơn bạn", "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": "f1b",
                                                                    "factoryCode": "TMS"}},
                headers={"Authorization": "Bearer " + API_KEY})
    check("F1b cau xa giao lap lai -> cache, chi 1 luot select (%d)" % Groq.goi, Groq.goi == 1)

    # 1B.6: expectation follows current rule (GS E500 pattern).
    Groq.goi = 0
    code, b = ask(client, "cảm ơn nhé", None, "f2")
    check("F2 chon None phien moi -> 200 llm_busy, tuyen chat, 0 planner (%s)" % _intent(b),
          code == 200 and _intent(b).get("source") == "llm_busy" and _intent(b).get("intent") == "chat"
          and not Planner.requests and Dem.route == 0
          and isinstance(b.get("retry_in"), int) and b.get("retry_in") >= 5)
    # 1B.6: expectation follows current rule (GS E500 pattern). khong_key is in BUSY_CODES.
    groq_keys.has_keys = lambda: False
    try:
        Groq.goi = 0
        code, b = ask(client, "xin chào", {"kind": "data", "tool": "san_luong"}, "f2b")
        check("F2b khong khoa Groq -> 200 llm_busy, 0 select (%s goi=%d)" % (_intent(b), Groq.goi),
              code == 200 and _intent(b).get("source") == "llm_busy" and Groq.goi == 0 and not Planner.requests)
        # 1B.6: expectation follows current rule (GS E500 pattern).
        code, b = ask(client, "sản lượng hôm nay theo line", None, "f2c")
        check("F2c khong khoa Groq + cau du lieu -> 200 llm_busy, 0 planner (%s)" % _intent(b),
              code == 200 and not Planner.requests and _intent(b).get("source") == "llm_busy"
              and _intent(b).get("intent") == "chat")
    finally:
        groq_keys.has_keys = lambda: True

    # 1B.6: expectation follows current rule (GS E500 pattern).
    real_select = ts.select

    async def sel_loi(*a, **kw):
        raise RuntimeError("bo chon hong")

    async def sel_timeout(*a, **kw):
        raise asyncio.TimeoutError()

    try:
        for f, ten in ((sel_loi, "loi"), (sel_timeout, "timeout")):
            ts.select = f
            code, b = ask(client, "cảm ơn nhé", None, "f3")
            check("F3 select %s -> 200 llm_busy, tuyen chat, khong 500 (%s %s)" % (ten, code, _intent(b)),
                  code == 200 and _intent(b).get("source") == "llm_busy"
                  and _intent(b).get("intent") == "chat" and not Planner.requests)
            code, b = ask(client, TIN_1, None, "f3b")
            check("F3b select %s + cau du lieu -> 200 llm_busy, 0 planner (%s)" % (ten, _intent(b)),
                  code == 200 and not Planner.requests and _intent(b).get("source") == "llm_busy"
                  and _intent(b).get("intent") == "chat")
    finally:
        ts.select = real_select

    # F4 T15 toi duoc bo chon (truoc day cong tu khoa chan: _data_request_strength = "")
    Groq.goi = 0
    code, b = ask(client, T15, {"kind": "chat"}, "f4")
    check("F4 T15 phien moi -> qua bo chon (goi=%d), khong router (%s)" % (Groq.goi, _intent(b)),
          code == 200 and Groq.goi == 1 and _intent(b).get("source") != "router")
    nc_e3 = {"rewrite_meta": {"kind": "other"}, "needs_rewriter_ok": True, "strength": "", "chu_de_chi_kho": True}
    r = dt.dinh_tuyen(T15, {"kind": "chat"}, dict(nc_e3), appmod._dinh_tuyen_du_phong)
    check("F4b T15 E3 + co ky -> data (%s)" % r, r["tuyen"] == "data" and "e3_chi_kho_co_ky" in r["ly_do"])
    for cau in ("lượt quét là gì", "hướng dẫn quét tem", "đang quét tem"):
        r = dt.dinh_tuyen(cau, {"kind": "chat"}, dict(nc_e3), appmod._dinh_tuyen_du_phong)
        check("F4c E3 khong ky %r -> chat nhu cu (%s)" % (cau, r), r["tuyen"] == "chat")
    r = dt.dinh_tuyen(T15, {"kind": "chat"}, dict(nc_e3, chu_de_chi_kho=False), appmod._dinh_tuyen_du_phong)
    check("F4d T15 nhung khong phai E3 -> bo chon chat thang", r["tuyen"] == "chat")
    # X01 / cau du lieu thuong: bo chon data -> planner, cong tu khoa khong chay
    code, b = ask(client, "sản lượng hôm qua theo line", {"kind": "data", "tool": "san_luong",
                                                          "args": {"factory": "TMS"}}, "f4e")
    check("F4e chon data -> planner (%s)" % code, code == 200 and len(Planner.requests) >= 1)

    # F5 R0 chay truoc bo chon: do moi (B58v, is_freshness_question) va hoi sau (B11b2) -> 0 luot select
    real_ans = data_freshness.answer

    async def fake_fresh(*a, **kw):
        return "do moi gia"

    data_freshness.answer = fake_fresh
    try:
        for cau in ("dữ liệu mới nhất là ngày nào?", "số liệu cập nhật đến ngày nào"):
            Groq.goi = 0
            code, b = ask(client, cau, {"kind": "chat"}, "f5")
            check("F5 R0 do moi %r -> tra loi do moi, 0 select (%s goi=%d)" % (cau, _intent(b), Groq.goi),
                  code == 200 and Groq.goi == 0 and b.get("chat_text") == "do moi gia")
    finally:
        data_freshness.answer = real_ans
    # E300 (E312/E554): hoi_sau selection is ticket-first. The F5b/F6/F6b/F6c
    # cases below hand the ticket the LLM would emit for each question to
    # _rule_tool_params and keep the same business expectations; the raw
    # text is only the varying input (hoi_sau_plan stays as the
    # hoi_sau_service chi_so fallback, off this path).
    def _hs_ticket(items, chi_so):
        return {"kind": "data", "tool": "hoi_sau", "entity": "root_cause", "args": {},
                "khung": {"chi_so": chi_so,
                          "doi_tuong": [{"loai": k, "nguyen_van": v} for k, v in items]}}
    check("F5b R0 hoi sau: 'vì sao lỗi line FC01 tháng 9 tăng?' -> phieu, khong LLM",
          (ts._rule_tool_params(_hs_ticket((("line", "FC01"),), ["defect_count"]),
                                 "vì sao lỗi line FC01 tháng 9 tăng?", {}) or {}).get("tool") == "hoi_sau")
    # B11b2v2(2): may chu / may tinh / Sun loi khong phai hoi sau -> the
    # ticket for those turns names no hoi_sau tool, so this path builds
    # no hoi_sau plan for them.
    for cau in ("tại sao máy chủ lỗi", "tại sao máy chủ lỗi hôm qua", "vì sao máy tính bị lỗi tháng 9",
                "tại sao Sun lỗi hôm qua?", "tai sao sun bi loi", "Vì sao SUN báo lỗi hôm nay", "vì sao server down hôm qua"):
        check("F6 %r -> khong phai hoi sau" % cau,
              ts._rule_tool_params({"kind": "chat", "args": {}}, cau, {}) is None)
    for cau, items, chi_so in (("tại sao máy CA01 dừng nhiều tháng 9", (("may", "CA01"),), ["downtime_hours"]),
                               ("tai sao dung may chuyen CA01 thang 9", (("line", "CA01"),), ["downtime_hours"]),
                               ("vì sao Sun báo lỗi line FC01 tháng 9", (("line", "FC01"),), ["defect_count"]),
                               ("vì sao máy chủ lực line FC01 lỗi tháng 9", (("line", "FC01"),), ["defect_count"]),
                               ("tại sao máy lỗi nhiều hôm qua", (), ["defect_count"])):
        check("F6b %r -> van la hoi sau" % cau,
              (ts._rule_tool_params(_hs_ticket(items, chi_so), cau, {}) or {}).get("tool") == "hoi_sau")
    import time as _time
    for xau in ("vì sao lỗi " + "sun bị " * 600 + "x", "tại sao lỗi " + "máy " * 1500 + "chủ",
                "vì sao dừng " + "máy chủ " * 800, "tại sao lỗi " + "sun " * 1500 + "lỗi" + "​" * 300):
        t0 = _time.process_time()
        ts._rule_tool_params(_hs_ticket((("line", "FC01"),), ["defect_count"]), xau, {})
        check("F6c ReDoS hoi sau %r... < 1s" % xau[:20], _time.process_time() - t0 < 1.0)

    # F7 thieu token MES: chat / about_result khong can MES -> 200; data -> 502 nhu cu
    luu = {k: os.environ.get(k) for k in ("EXTERNAL_API_TOKEN", "MES_API_TOKEN")}
    for k in luu:
        os.environ.pop(k, None)
    try:
        code, b = ask(client, "cảm ơn nhé", {"kind": "chat"}, "f7")
        check("F7 thieu token + chat -> 200 (%s)" % code, code == 200 and _intent(b).get("tuyen") == "chat")
        code, b = ask(client, TIN_2, {"kind": "about_result"}, "f7b", saved=NC_SX, bang=bang)
        check("F7b thieu token + about_result -> 200 bang cu (%s)" % code, code == 200 and Dem.about == 1)
        code, b = ask(client, TIN_1, {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}, "f7c")
        # B111 (luat B1): /analyze khong con dung token dich vu env -> thieu env KHONG anh huong luot co token nguoi
        # hoi (ask gui mesToken gia). Truoc B111: thieu env + khong token nguoi hoi -> 502 mes_missing_access_token;
        # nay luot khong token nguoi hoi -> mes_login_required, 0 MES (test_b111_khong_token).
        check("F7c thieu token dich vu env + data, co token nguoi hoi -> 200 (%s %s)" % (code, b.get("error")),
              code == 200 and b.get("error") != "mes_missing_access_token")
        code, b = ask(client, "sản lượng hôm nay theo line", None, "f7d")
        check("F7d thieu token dich vu env + chon None + cau du lieu, co token nguoi hoi -> 200 (%s)" % code,
              code == 200)
    finally:
        for k, v in luu.items():
            if v is not None:
                os.environ[k] = v

    # F8 cau rong / qua dai / ky tu an / phien moi khong ngu canh -> khong 500
    for cau in ("", "   ", "a" * 5000, "​​", "cảm ơn‮", "\x00\x07", "lượt quét " + "x" * 3000):
        for plan in ({"kind": "chat"}, None, {"kind": "about_result"}):
            code, b = ask(client, cau, plan, "f8")
            check("F8 cau %r plan %s -> khong 500 (%s)" % (cau[:10], plan, code), code in (200, 400, 422))

    # F9 H44=b: gop y -> intent.gop_y + request_log.answer_kind "gop_y"; hoi so tren bang -> khong
    real_q = meter._QUEUE
    meter._QUEUE = HangDoi()
    try:
        HangDoi.dong = []
        code, b = ask(client, TIN_2, {"kind": "about_result", "khung": {"loai_cau": "gop_y"}}, "f9", saved=NC_SX, bang=bang)
        check("F9 tin 13/10 about_result -> intent.gop_y, answer_kind gop_y (%s %s)" % (_intent(b), _kind_log()),
              code == 200 and _intent(b).get("gop_y") is True and _kind_log() == "gop_y")
        HangDoi.dong = []
        code, b = ask(client, "line nào thấp nhất?", {"kind": "about_result"}, "f9b", saved=NC_SX, bang=bang)
        check("F9b hoi so tren bang -> khong gop_y (%s)" % _kind_log(),
              code == 200 and "gop_y" not in _intent(b) and _kind_log() == "chat")
        HangDoi.dong = []
        code, b = ask(client, TIN_2, {"kind": "chat"}, "f9c", saved=NC_SX, bang=bang)
        check("F9c chon chat -> khong gop_y (%s)" % _kind_log(), code == 200 and _kind_log() == "chat")
        # request_log ghi loi -> van tra loi
        HangDoi.hong = True
        code, b = ask(client, TIN_2, {"kind": "about_result"}, "f9d", saved=NC_SX, bang=bang)
        check("F9d request_log ghi loi -> van 200 (%s)" % code, code == 200 and b.get("chat_text"))
    finally:
        HangDoi.hong = False
        meter._QUEUE = real_q
    check("F10 answer_kind: gop_y chi khi True dung kieu + mode chat",
          answer_kind({"intent": {"gop_y": True}, "decision": {"mode": "chat"}}) == "gop_y"
          and answer_kind({"intent": {"gop_y": "true"}, "decision": {"mode": "chat"}}) == "chat"
          and answer_kind({"intent": {"gop_y": True}, "decision": {"mode": "data"},
                           "planner_result": {"data": [1]}}) == "data"
          and answer_kind({"intent": {"gop_y": True}, "needs_period": True}) == "clarify"
          and answer_kind({"intent": {"gop_y": True}, "error": "x"}) == "error")

    # F11/F11b: 1B.6: expectation follows current rule (GS E500 pattern). The source
    # pins are dropped: _data_request_strength only runs when the selector is off
    # (app.py:4573-4581) and select is called via aliases, not tool_selector.select(.
    # Behaviour is checked live here, as in D9-D13/F2/F3.
    app_src = open(os.path.join(os.path.dirname(__file__), "..", "app", "app.py"), encoding="utf-8").read()
    code, b = ask(client, "cảm ơn nhé", None, "f11")
    check("F11 select that bai -> 200 llm_busy, tuyen chat, 0 planner (%s)" % _intent(b),
          code == 200 and not Planner.requests and _intent(b).get("source") == "llm_busy"
          and _intent(b).get("intent") == "chat")
    code, b = ask(client, "sản lượng hôm nay theo line", None, "f11b")
    check("F11b select that bai + cau du lieu -> 200 llm_busy, 0 planner (%s)" % _intent(b),
          code == 200 and not Planner.requests and _intent(b).get("source") == "llm_busy"
          and _intent(b).get("intent") == "chat")
    i_dt = app_src.find("_dinh_tuyen(user_input, tool_plan")
    # ma loi khai o errors.py (HOA): app.py tra bang hang errors.MES_MISSING_ACCESS_TOKEN, chuoi tho cung tinh
    # B111: cong kiem token (_kiem_quyen_mes -> auth_plan.token_nguoi_hoi) thay nhanh 502 mes_missing_access_token cu;
    # lan goi dau tien phai nam sau dinh tuyen (chat / about_result khong can MES)
    i_tok = [m.start() for m in re.finditer(r"\n\s+_kiem_quyen_mes\(\)", app_src)]
    # F11c: the old i_sel pin (tool_selector.select() call site) is gone with F11/F11b;
    # only the order (token check after dinh_tuyen) is kept.
    check("F11c kiem token MES chi sau dinh tuyen (%s)" % i_tok, len(i_tok) >= 1 and i_tok[0] > i_dt
          and "mes_missing_access_token" not in app_src)


# ============================================================================ G. eval dinh tuyen (offline, 0 Groq)
def phan_g():
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "eval"))
    import run_eval as ev

    cases, chains = ev.load_suite("cases_dinh_tuyen.yaml")
    luot = cases + [t for c in chains for t in c["turns"]]
    check("G1 cases_dinh_tuyen nap duoc: %d cau + %d chuoi = %d luot (~40)" % (len(cases), len(chains), len(luot)),
          35 <= len(luot) <= 50 and len(chains) >= 3)
    check("G2 moi luot co expect.behavior tuyen hop le",
          all(ev._tuyen_muon(t) in ev.TUYEN for t in luot))
    check("G3 du ca ba tuyen + T15", {ev._tuyen_muon(t) for t in luot} == set(ev.TUYEN)
          and any(T15 == t["question"] for t in luot))
    check("G4 id khong trung", len({t["id"] for t in luot}) == len(luot))
    # tuyen_nhan: intent.tuyen > co dong > hoi lai / nguon du lieu > None
    C = lambda resp: ev.Checker({"id": "x", "question": "q"}, resp)  # noqa: E731
    check("G5 intent.tuyen", C({"intent": {"tuyen": "about_result"}, "planner_result": {"data": [1]}}).tuyen_nhan()
          == "about_result")
    check("G6 khong tuyen + co dong = data", C({"planner_result": {"data": [{"a": 1}]}}).tuyen_nhan() == "data")
    check("G7 hoi ky = data", C({"needs_period": True}).tuyen_nhan() == "data"
          and C({"blocks": [{"type": "clarify"}]}).tuyen_nhan() == "data")
    check("G8 nguon kho = data", C({"intent": {"source": "chu_de_chi_kho"}}).tuyen_nhan() == "data")
    check("G9 khong doc duoc -> None (khong doan)", C({}).tuyen_nhan() is None
          and C({"intent": {"tuyen": "planner", "source": "data"}}).tuyen_nhan() is None
          and C({"intent": "x", "blocks": ["x"]}).tuyen_nhan() is None)
    check("G10 behavior tuyen dung / sai / la",
          C({"intent": {"tuyen": "chat"}}).behavior("tuyen:chat") == []
          and len(C({"intent": {"tuyen": "chat"}}).behavior("tuyen:data")) == 1
          and "khong hieu" in C({}).behavior("tuyen:abc")[0])
    # score_resp + score_tuyen: luot cua chuoi da gop vao results khong bi dem hai lan
    case = {"id": "a", "question": "q", "expect": {"behavior": "tuyen:chat"}}
    check("G11 score_resp cham tuyen", ev.score_resp(case, {"intent": {"tuyen": "chat"}}) == []
          and ev.score_resp(case, {"intent": {"tuyen": "data"}}) != [])
    r1 = {"id": "a", "tuyen_muon": "chat", "tuyen_nhan": "chat"}
    r2 = {"id": "b.1", "tuyen_muon": "data", "tuyen_nhan": None}
    r3 = {"id": "c", "tuyen_muon": None}
    check("G12 score_tuyen bo trung + luot loi tinh sai",
          ev.score_tuyen([r1, r2, r3], [{"turns": [r2]}]) == (2, 1) and ev.score_tuyen([], []) == (0, 0))
    # run_all: tran rieng test_b64_5c_tester 600 s (chi nang tran, --timeout van ghi de)
    import run_all as ra

    u = [x for x in ra.UNIT if x[1] == ["tests/test_b64_5c_tester.py"]]
    check("G13 b64_5c_tester tran 600 s, nhom khac giu 300 s, --timeout ghi de",
          len(u) == 1 and ra._tran(ra.TIMEOUTS, u[0][1], u[0][2]) == 600
          and ra._tran(ra.TIMEOUTS, ["tests/test_dinh_tuyen_chung.py"], "") == 300
          and ra._tran({"": 60}, u[0][1], u[0][2]) == 60 and ra._tran(ra.TIMEOUTS, [], "") == 300)


# ============================================================================ H. ra_soat nhom gop_y (H44=b)
def phan_h():
    import datetime as _d

    from app import admin_api
    from app import ra_soat as rs

    cu = ("down", "loi", "hoi_lai_cung_y", "cham", "rong", "clarify_bo", "ngoai_pham_vi")
    # KHOAN-410A: expectation follows current rule (GS E500 pattern).
    check("H1 NHOM giu thu tu cu, gop_y roi chua_co_tri_thuc",
          rs.NHOM[:7] == cu and rs.NHOM[7:] == ("gop_y", "chua_co_tri_thuc")
          and "gop_y" in rs.NHAN and "chua_co_tri_thuc" in rs.NHAN)
    check("H2 luat_don gop_y", rs.luat_don({"answer_kind": "gop_y"}) == {"gop_y"})
    for k in ("chat", "data", "empty", "abstain", "clarify", None, "", "GOP_Y"):
        check("H3 answer_kind %r khong vao gop_y" % (k,), "gop_y" not in rs.luat_don({"answer_kind": k}))
    t0 = _d.datetime(2026, 10, 14, 1, 0)
    rows = [
        {"id": 1, "created_at": t0, "request_id": "g1", "session_id": "s", "user_id": "u@x.vn", "answer_kind": "gop_y",
         "question": "Sao bạn lại phán định KPI?", "tra_loi": "Bạn nói đúng", "status_code": 200, "latency_ms": 100,
         "tra_loi_truoc": "KPI không đạt — gọi 0912345678 hoặc u@x.vn"},
        {"id": 2, "created_at": t0 + _d.timedelta(hours=1), "request_id": "g2", "session_id": "s2", "user_id": "v",
         "answer_kind": "empty", "question": "lịch bảo trì", "status_code": 200, "latency_ms": 100},
    ]
    flagged, dem, tong = rs.phan_loai(rows, t0, t0 + _d.timedelta(hours=5), t0 + _d.timedelta(hours=6))
    check("H4 dem: gop_y 1, rong 1, nhom cu khong doi (%s)" % dem,
          dem["gop_y"] == 1 and dem["rong"] == 1 and sum(dem.values()) == 2 and tong == 2)
    recs = rs.an_danh(rs.xep_uu_tien(flagged), rows)
    check("H5 xep uu tien: rong (nhom cu) truoc gop_y", [r["nhom"][0] for r in recs] == ["rong", "gop_y"])
    g = [r for r in recs if r["nhom"] == ["gop_y"]][0]
    check("H6 tra_loi_truoc da che sdt / email", g["tra_loi_truoc"] and "0912345678" not in g["tra_loi_truoc"]
          and "u@x.vn" not in g["tra_loi_truoc"])
    check("H7 payload LLM co cau tra loi truoc", "tra_loi_truoc_bi_gop_y" in rs._tin_nhan(g)
          and "tra_loi_truoc_bi_gop_y" not in rs._tin_nhan([r for r in recs if r["nhom"] == ["rong"]][0]))
    rep = {"ket_qua": "DAT", "ngay": "2026-10-14", "tu": "a", "den": "b", "tong_cau": 2, "che_do": "khong_llm",
           "llm": {"so_luot": 0, "toi_da": 0}, "loai_eval": 0, "phieu": None, "canh_bao": [], "dem": dem,
           "so_cau_dinh": 2, "cau": recs}
    md = rs._md(rep)
    check("H8 md: bang dem co gop_y + muc gop_y kem cau tra loi truoc",
          "| Góp ý / phản biện (`gop_y`) | 1 |" in md and "Sun trả lời trước đó: KPI không đạt" in md)
    g2 = dict(g, tra_loi_truoc=None)
    md2 = rs._md(dict(rep, cau=[g2]))
    check("H9 md: khong tim thay cau truoc -> ghi ro, khong loi", "Sun trả lời trước đó: (không tìm thấy)" in md2)
    # admin: hien thi loai moi; bao cao CU (khong co khoa gop_y) khong hong
    tt = admin_api._rs_tom_tat(rep, "2026-10-14", rs)
    check("H10 admin dem co gop_y", {"nhom": "gop_y", "nhan": rs.NHAN["gop_y"], "so_cau": 1} in tt["dem"])
    cu_rep = dict(rep, dem={k: 0 for k in cu})
    tt2 = admin_api._rs_tom_tat(cu_rep, "2026-10-14", rs)
    # KHOAN-410A: expectation follows current rule (GS E500 pattern).
    check("H11 admin bao cao cu (khong khoa gop_y) -> so_cau None, nhom cu giu",
          [x["so_cau"] for x in tt2["dem"]] == [0] * 7 + [None, None])


logging.disable(logging.NOTSET)
_h = BatLog()
logging.getLogger().addHandler(_h)
logging.getLogger().setLevel(logging.INFO)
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
finally:
    restore()
    logging.getLogger().removeHandler(_h)

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
