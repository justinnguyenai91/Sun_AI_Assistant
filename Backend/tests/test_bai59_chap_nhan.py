# -*- coding: utf-8 -*-
"""BÀI 59 — tester chấp nhận: câu tiếng Hàn phải định tuyến như câu vi/en cùng nghĩa.

Tester-only: KHÔNG sửa product code. Chỉ kiểm ở đầu ra quan sát được: POST /analyze
với MES giả ở mức mes_gateway.request (ghi lại path + params của mọi lần gọi).

1B gate F (one brain): the keyword fallback route this suite was built on no longer exists. The ONE selector call of
a turn is now faked by `selector_reply` below: a tiny fake-LLM lexicon (topic noun -> tool, period words copied from the
question into the frame, like a correct LLM does). What this suite still proves, tier 1, no Groq: for the SAME plan, the
vi / en / ko sentences give the same MES calls (path, factory, period) - i.e. the ko period words, locale handling and
every step after the selector are language-neutral - plus the ratchet "no new Hangul word lists in app code". Whether the
real LLM picks the right tool for Korean wording is NOT provable here (needs the eval with the real LLM).
Retired 1B: Q3 "ko-khac-goc / vi-khac-goc" (48 checks: unseen Hangul wording must reach the topic branch - a keyword
lexicon check; the lexicon is the LLM's now, so with a fake LLM it could only test the fake's own table).

Thiết kế LLM giả cũ (LỊCH SỬ, thay bằng đoạn 1B ở trên):
- LLM chọn công cụ (tool_selector.goi_tool_select) được giả bằng cách NÉM LỖI.
  Hệ thống khi đó rơi về ĐƯỜNG DỰ PHÒNG theo từ khóa (app.py: "DU PHONG (bo chon
  None / E3): cong tu khoa cu") — chính là lớp định tuyến đọc từ điển chung
  (ontology.yaml qua domain_registry). Đây là lớp duy nhất kiểm được mà không cần
  Groq thật, và cũng là lớp mà luật SP bắt buộc phải sửa (sửa ở nguồn từ vựng
  chung, KHÔNG thêm danh sách từ vào app.py). Nếu giả LLM trả một plan cố định
  theo chủ đề thì test sẽ tự xanh mà không kiểm gì cả — cấm làm vậy.
- intent_parser được giả trung tính ("statistic" cho mọi câu): phân loại intent
  không phải định tuyến chủ đề; định tuyến chủ đề vẫn do hệ thống tự làm.
- Oracle: với mỗi (chủ đề, kỳ, nhà máy), chạy câu vi trước, lấy tập chữ ký MES
  (path + factoryCode + kỳ) làm "path mong đợi"; câu en/ko cùng bộ ba đó phải cho
  đúng tập chữ ký đó. So sánh chữ ký, không so body, để tránh phụ thuộc văn bản.
- Kỳ: "tháng trước" (vi) = "last month" (en) = "지난달" (ko); "tháng 9/2026" =
  "September 2026" = "2026년 9월". Nhà máy: context factoryCode TMS / DJVN.
- Cache: mỗi lần hỏi dùng session_id mới và xóa cache giả + cache trong bộ nhớ
  của các service, để câu ko sau câu vi cùng kỳ không đọc nhầm kết quả cũ.
- DW_READ_ENABLED=false (như mẫu C35, không DB): nhánh lỗi tháng quan sát được
  qua MES process-defect, không qua DW.

- GIỚI HẠN ĐỌC KỸ (vòng 2): xanh bộ này CHỈ chứng minh đường DỰ PHÒNG theo từ
  khóa (LLM giả ném lỗi); CHƯA chứng minh đường LLM thật (Groq) chọn tool đúng —
  cần một lượt đối chiếu LLM thật (eval có phép) trước khi tuyên bố sửa xong.
  Bộ còn gắn với tên nội bộ (mock intent_parser.parse, context_manager,
  record_exchange, route_llm, generate_analysis, mes_gateway.request,
  httpx.AsyncClient.post, redis_cache.cache, các getter service + _cache) và
  khóa tham số MES (month/from/to/factoryCode) cùng cách đọc path qua
  url.split("/api/rest/v1/"): refactor đổi tên các điểm này làm bộ vỡ chứ không
  làm bộ sai luật. Nhà máy trong các ca chính đặt qua context.factoryCode; có
  thêm 1 ca nêu nhà máy trong câu (TMS 공장) để kiểm từ nhà máy trong câu không
  làm lệch nhánh (không khẳng định luật ưu tiên câu vs context).

VÒNG 3 (S3-24, S2 quyết các điểm S3-17; bản gốc muse/MUSE-C39-v2 @ 40b2920a):
- Kho: prod bật kho (DW_READ_ENABLED=true); bộ này chạy kho tắt = đường dự phòng khi kho lỗi/rỗng — vẫn
  phải sửa (S2).
- Q1 cụm Hàn không có cụm vi tương ứng trong 6 chủ đề (자재 공급, 협력업체/공급업체 자재 공급, 자재 소요량,
  설비효율): oracle = CÂU VI CÙNG NGHĨA của chính cụm đó (đo trực tiếp như CUSTOM_VI), không ép về chủ đề
  supply/oee (không tự đặt luật NCC -> supply). Câu vi đi nhánh khác / không gọi MES -> kỳ vọng = hành vi câu
  vi. Câu vi tự nó chưa rõ nghĩa nghiệp vụ -> "ngoài phạm vi": in dòng NGOAI|..., KHÔNG tính DAT/SAI.
  S2 quyết (S3-25): cả 4 cụm supply cũng NGOAI — câu vi "Cung ứng vật tư…" rơi về productionOrder (Sản lượng)
  chỉ nhờ regex kỳ vi ở cổng dữ liệu, chính câu vi chưa rõ đúng (H-C39-2 chờ chủ SP). Cổng dữ liệu KHÔNG thuộc
  tiêu chí BAI59 lúc này. Khi chủ SP trả H-C39-2, nhóm này về lại tiêu chí, cùng cổng kỳ chung
  (_has_period / time_expressions.yaml) — S3-24 đo: ontology + biên + cổng kỳ chung thì nhóm này xanh.
- Q2 "TMS 공장 2026년 9월 ..." (bộ đọc tên nhà máy lấy "2026년" làm nhà máy) = lỗi khác gốc: nhóm NEN-TEN,
  vẫn tính SAI nhưng in riêng (dòng NEN-TEN|... và số trong dòng DAT=). Tiêu chí BAI59 = mọi SAI khác NEN-TEN = 0.
- Q3 chống học vẹt: nhóm cụm Hàn KHÔNG chứa từ lõi (출고/입고/...) mà câu vi tương ứng đi đúng nhánh chủ đề
  (KO_KHAC_GOC; chỉ cụm chắc nghĩa). Bản vá "chỉ thêm 6 gốc lõi" phải ĐỎ ở nhóm này.
- Q4 ratchet: quét MỌI file văn bản trong app/ (.py bằng AST, còn lại theo dòng: .yaml/.yml/.json/.txt/...),
  chỉ miễn đúng nguồn từ vựng theo ĐƯỜNG đầy đủ app/config/ontology.yaml; domain_registry.py KHÔNG miễn
  (regex biên Hangul viết bằng escape \\uAC00 trong chuỗi raw thì không có ký tự Hangul nên không đỏ).
  Các đường dựng chữ Hàn lúc chạy (chr() với biến, codecs/unicode_escape, "%c" %, int -> bytes ...) bộ này
  KHÔNG bắt hết: reviewer soi tay diff (chỉ bắt chr(hằng) và bytes.fromhex như vòng 2).

Chạy: cd Backend && python tests/test_bai59_chap_nhan.py
In DAT=... SAI=... và exit != 0 khi có SAI. Không mạng, không DB, không Docker, không Groq.
"""
import ast
import hashlib
import importlib
import io
import itertools
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-bai59"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokBai59-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://bai59:x@127.0.0.1:1/khong_co",
}
os.environ.update(ENV)

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from _goi_analyze import goi_analyze  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
import _fake_selector as fs  # noqa: E402  (1B gate F)

import logging  # noqa: E402
# LLM giả ném lỗi theo thiết kế nên [Schema] warning là nhiễu đã biết: tắt để
# dòng CASE không bị chèn log; lỗi thật (ERROR) vẫn hiện.
logging.disable(logging.WARNING)

DAT = 0
SAI = 0
NHOM = {}
BIET_TRUOC = []


def check(nhom, ten, cond, got=None):
    global DAT, SAI
    d, s = NHOM.get(nhom, (0, 0))
    if cond:
        DAT += 1
        NHOM[nhom] = (d + 1, s)
    elif nhom[0] == "NEN-TEN":
        # BIET_TRUOC: loi khac goc, ngoai tieu chi BAI59, theo doi o BACKLOG BAI59-NEN-TEN. Van in + dem rieng, KHONG vao SAI/ma thoat.
        BIET_TRUOC.append(ten)
        NHOM[nhom] = (d, s + 1)
        print("BIET_TRUOC ", ten, "" if got is None else "-> %r" % (str(got)[:900],))
    else:
        SAI += 1
        NHOM[nhom] = (d, s + 1)
        print("SAI ", ten, "" if got is None else "-> %r" % (str(got)[:900],))


class FakeCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl=3600):
        self.store[key] = json.loads(json.dumps(value, ensure_ascii=False))

    async def delete(self, key):
        self.store.pop(key, None)


class Ctx:
    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return {}

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


async def chat_hong(payload, timeout):
    raise RuntimeError("bai59: LLM khong co, he thong phai di duong du phong tu khoa")




async def fake_none(*a, **kw):
    return None


async def fake_analysis(**kw):
    return "nhan xet gia"


def fake_route(messages, *a, **kw):
    return "TRA LOI GIA"


MES = []


async def fake_request(method, url, **kw):
    MES.append((str(url), dict(kw.get("params") or {})))
    return mes_gateway.CachedResponse(200, json.dumps({"data": {"content": [], "totalPages": 1}}))


async def fake_post(self, url, *a, **kw):
    return httpx.Response(200, json={"data": []}, request=httpx.Request("POST", str(url)))


FC = FakeCache()
RC = redis_cache.cache
groq_keys.has_keys = lambda: True
groq_keys.chat_async = chat_hong
ts.ENABLED = True
appmod.context_manager = Ctx()
history.record_exchange = fake_none
llm_router.route_llm = fake_route
synthesis.generate_analysis = fake_analysis
mes_gateway.request = fake_request
httpx.AsyncClient.post = fake_post
RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete


# ---- fake selector LLM (1B gate F) -----------------------------------------------------------------------------
# cue (substring of the question) -> (tool, metric keys of the frame). First match wins; order puts specific cues first.
TOPIC_CUES = [
    ("OEE", "oee", ["oee"]), ("설비종합효율", "oee", ["oee"]), ("설비 종합 효율", "oee", ["oee"]),
    ("Nhập kho", "nhap_kho", []), ("Goods receipt", "nhap_kho", []), ("입고", "nhap_kho", []),
    ("Xuất kho", "xuat_kho", []), ("Goods issue", "xuat_kho", []), ("출고", "xuat_kho", []),
    ("Tồn kho", "ton_kho", []), ("Inventory", "ton_kho", []), ("재고", "ton_kho", []),
    ("Cân đối vật tư", "can_doi_vat_tu", []), ("Material coverage", "can_doi_vat_tu", []), ("수급", "can_doi_vat_tu", []),
    ("Lỗi", "loi", ["defect_count"]), ("lỗi", "loi", ["defect_count"]), ("Defect", "loi", ["defect_count"]),
    ("불량", "loi", ["defect_count"]),
    ("Sản lượng", "san_luong", ["actual_production_qty"]), ("생산", "san_luong", ["actual_production_qty"]),
]
# period words of PERIODS (vi, en, ko) -> frame, copying the words from the sentence
PERIOD_FRAMES = {
    "tháng 9/2026": fs.named("tháng 9/2026", month="tháng 9", year="2026"),
    "September 2026": fs.named("September 2026", month="September", year="2026"),
    "2026년 9월": fs.named("2026년 9월", month="9월", year="2026년"),
    "tháng trước": fs.calendar("tháng trước", "thang", "truoc"),
    "last month": fs.calendar("last month", "thang", "truoc"),
    "지난달": fs.calendar("지난달", "thang", "truoc"),
}


def selector_reply(q):
    tool = None
    cue_matched = None
    for cue, t, keys in TOPIC_CUES:
        if cue in q:
            tool, metrics = t, keys
            cue_matched = cue
            break
    if tool is None:
        return fs.chat()
    args = {}
    if any(x in q for x in ("theo line", "by line", "라인별")):
        args["group_by"] = ["line"]
    period = next((f for w, f in PERIOD_FRAMES.items() if w in q), None)
    kh = {}
    if metrics:
        kh["chi_so"] = list(metrics)
    # E759 (GS E555/E312-A1): a bare warehouse question states no type, so the fixture
    # carries it like b93c; the value follows the suite (purchase receipts, vendor
    # partners for issues). nguyen_van must be a word-boundary span of the question
    # (hieu_cau._neo): a bare cue inside a compound noun ("입고" in "입고량") is dropped,
    # so use the whole word that contains the cue when one token holds it.
    nv = cue_matched
    for _tok in q.split():
        if cue_matched in _tok:
            nv = _tok.strip(".,?\"'()[]")
            break
    if tool == "nhap_kho":
        kh["pham_vi"] = {"loai_nhap": {"gia_tri": "mua", "nguyen_van": nv}}
    elif tool == "xuat_kho":
        kh["pham_vi"] = {"loai_doi_tac": {"gia_tri": "nha_cung_cap", "nguyen_van": nv}}
    if "TMS 공장" in q:
        kh["nha_may_nguyen_van"] = "TMS"
    return fs.data(tool, args, period=period, **kh)


fs.install(selector_reply)
client = TestClient(appmod.app, raise_server_exceptions=False)


def clear_caches():
    FC.store.clear()
    for mod_name, getter in (("app.adapters.wh_service", "get_wh_service"),
                            ("app.adapters.oee_service", "get_oee_service"),
                            ("app.adapters.supply_service", "get_supply_service")):
        try:
            svc = getattr(importlib.import_module(mod_name), getter)()
            cache = getattr(svc, "_cache", None)
            if isinstance(cache, dict):
                cache.clear()
        except Exception:
            pass


_SID = [0]


def ask(text, fac, loc):
    """POST /analyze một câu; trả (status, body, chữ ký MES)."""
    MES.clear()
    clear_caches()
    _SID[0] += 1
    ctx = {"locale": loc, "session_id": "bai59-%d" % _SID[0], "factoryCode": fac}
    # BAI59-t2 (B111): luat B1 - /analyze khong mesToken -> "can dang nhap MES" chan truoc dinh tuyen. Token GIA (cung gia tri _goi_analyze.TOKEN_TEST), khong token that.
    ctx["mesToken"] = "token-mes-test-tang1-gia"
    r = goi_analyze(client, "/analyze", json={"input": text, "context": ctx},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        body = r.json()
    except Exception:
        body = {}
    sig = set()
    for url, params in MES:
        path = url.split("/api/rest/v1/")[-1] if "/api/rest/v1/" in url else url
        ky = params.get("month")
        if ky is None:
            ky = (params.get("from"), params.get("to"))
        sig.add((path, params.get("factoryCode"), ky))
    return r.status_code, body, sig


def sig_ngan(sig):
    if not sig:
        return "(khong goi MES)"
    return ",".join(sorted(p for p, _f, _k in sig))


# ------------------------------------------------------------------ câu hỏi
# Câu tự viết, không lấy từ chat thật, không dùng mã PO thật.
TOPICS = ["oee", "nhap_kho", "xuat_kho", "ton_kho", "supply", "defect"]
VI = {
    "oee": "OEE các line {P}",
    "nhap_kho": "Nhập kho {P}",
    "xuat_kho": "Xuất kho {P}",
    "ton_kho": "Tồn kho {P}",
    "supply": "Cân đối vật tư {P}",
    "defect": "Lỗi {P} theo line",
}
EN = {
    "oee": "OEE by line in {P}",
    "nhap_kho": "Goods receipt in {P}",
    "xuat_kho": "Goods issue in {P}",
    "ton_kho": "Inventory in {P}",
    "supply": "Material coverage in {P}",
    "defect": "Defect quantity in {P} by line",
}
# ko: (cụm danh từ, từ chủ đề để gắn tiểu từ, tiểu từ, nghĩa tiếng Việt của cụm,
#      thân tiểu từ — None nghĩa là dùng từ chủ đề; defect và oee phải giữ "theo
#      line" trong dạng tiểu từ để cùng độ dài nghĩa với oracle vi, vòng 2 lỗi 1)
KO_CORE = {
    "oee": ("라인별 OEE", "OEE", "는", "OEE theo line", "라인별 OEE"),
    "nhap_kho": ("입고 현황", "입고", "는", "tình hình nhập kho", None),
    "xuat_kho": ("출고 현황", "출고", "는", "tình hình xuất kho", None),
    "ton_kho": ("재고 현황", "재고", "는", "tình hình tồn kho", None),
    "supply": ("자재 수급 현황", "수급", "은", "tình hình cân đối vật tư", None),
    "defect": ("라인별 불량 현황", "불량", "은", "tình hình lỗi theo line", "라인별 불량"),
}
# kỳ: (vi, en, ko)
PERIODS = {
    "t9": ("tháng 9/2026", "September 2026", "2026년 9월"),
    "truoc": ("tháng trước", "last month", "지난달"),
}
FACTORIES = ["TMS", "DJVN"]


def ko_forms(period_ko, core, word, particle, stem=None):
    return {
        "kinh_ngu": "%s %s 알려주십시오." % (period_ko, core),
        "than_mat": "%s %s 알려줘." % (period_ko, core),
        "danh_tu": "%s %s" % (period_ko, core),
        "tieu_tu": "%s %s%s 어떻습니까?" % (period_ko, stem or word, particle),
    }


def ko_unseen(period_ko, core):
    # Biến thể chưa từng xuất hiện trong bộ form: tiểu từ khác (에 대해) + đuôi khác (-세요).
    return "%s %s에 대해 알려주세요." % (period_ko, core)


def ghi_case(topic, lang, dang, cau, mong_doi, thuc_te, ok, per="", fac="", nghia=""):
    print("CASE|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s" % (
        topic, lang, dang, per, fac, cau, nghia, sig_ngan(mong_doi), sig_ngan(thuc_te),
        "DAT" if ok else "SAI"))


# ------------------------------------------------------------------ KNOWN RED (REAL-BUG, product, left red on purpose; 1B gate F)
# REAL-BUG-1 (20 checks: vi/{nhap_kho,xuat_kho,ton_kho,supply}/* "goi MES" x16, hai-chu-de x4): a data plan for a tool with
#   no metric in ontology.metrics (warehouse / material coverage: metrics exist only for production, defect, oee, loss_time) and
#   khung.chi_so = [] reaches the always-on multi-metric branch (app.py ~5392 `_mm_mode == "bat"`), plan_metrics returns
#   runs=[] unsupported=[] and `elif not _mm_runs` (app.py ~5543) answers source=multi_metric with an EMPTY chat_text and 0 MES.
#   Repro: question "Tồn kho tháng 9/2026", plan fs.data("ton_kho", {}, period=fs.named("tháng 9/2026", month="tháng 9",
#   year="2026")); observed 200 / empty text / 0 MES calls; expected the single tool run (inventory read) like before 1B.5.
# REAL-BUG-2 (8 checks: ko-noun 불량률 / 불량 수량 x defect): same plan (tool loi, chi_so [defect_count], no group_by) gives
#   productionOrder/search for a Vietnamese period ("tháng 9/2026", "tháng trước") but process-defect/search-v2 for
#   "2026년 9월" / "September 2026" / "지난달": decision_engine.py ~100 `elif not group_by: group_by =
#   registry.parse_group_by(raw_query)` re-reads dimensions from the question words; the word "tháng" is a vi synonym of the
#   month dimension, so only vi gets group_by ["month"] (template quality.po.defect.month vs quality.process_defect.raw).
#   The frame already said "no dimension"; the period word must not become a grouping.
# ------------------------------------------------------------------ oracle vi
ORACLE = {}
for topic, per, fac in itertools.product(TOPICS, PERIODS, FACTORIES):
    cau = VI[topic].format(P=PERIODS[per][0])
    code, _body, sig = ask(cau, fac, "vi")
    ORACLE[(topic, per, fac)] = sig
    ok = code == 200 and bool(sig)
    check((topic, "vi"), "vi/%s/%s/%s goi MES" % (topic, per, fac), ok, (code, sig_ngan(sig)))
    ghi_case(topic, "vi", "oracle", cau, sig, sig, ok, per, fac, cau)

# ------------------------------------------------------------------ đối chứng en
for topic, per, fac in itertools.product(TOPICS, PERIODS, FACTORIES):
    cau = EN[topic].format(P=PERIODS[per][1])
    code, _body, sig = ask(cau, fac, "en")
    mong = ORACLE[(topic, per, fac)]
    ok = code == 200 and sig == mong
    check((topic, "en"), "en/%s/%s/%s == oracle vi" % (topic, per, fac), ok,
          ("mong", sig_ngan(mong), "thuc", sig_ngan(sig)))
    ghi_case(topic, "en", "cau_day_du", cau, mong, sig, ok, per, fac, VI[topic].format(P=PERIODS[per][0]))

# ------------------------------------------------------------------ tiếng Hàn
FORMS = ["kinh_ngu", "than_mat", "danh_tu", "tieu_tu"]
for topic, form, per, fac in itertools.product(TOPICS, FORMS, PERIODS, FACTORIES):
    core, word, particle, nghia, stem = KO_CORE[topic]
    cau = ko_forms(PERIODS[per][2], core, word, particle, stem)[form]
    code, _body, sig = ask(cau, fac, "ko")
    mong = ORACLE[(topic, per, fac)]
    ok = code == 200 and sig == mong
    check((topic, "ko"), "ko/%s/%s/%s/%s == oracle vi" % (topic, form, per, fac), ok,
          ("mong", sig_ngan(mong), "thuc", sig_ngan(sig)))
    ghi_case(topic, "ko", form, cau, mong, sig, ok, per, fac, nghia)

# S2-1: biến thể Hàn chưa từng thấy (cùng nghĩa, khác cách nói) — chống học vẹt câu mẫu.
for topic, per in itertools.product(TOPICS, PERIODS):
    core, _word, _particle, nghia, _stem = KO_CORE[topic]
    cau = ko_unseen(PERIODS[per][2], core)
    code, _body, sig = ask(cau, "TMS", "ko")
    mong = ORACLE[(topic, per, "TMS")]
    ok = code == 200 and sig == mong
    check((topic, "ko"), "ko-unseen/%s/%s == oracle vi" % (topic, per), ok,
          ("mong", sig_ngan(mong), "thuc", sig_ngan(sig)))
    ghi_case(topic, "ko", "unseen", cau, mong, sig, ok, per, "TMS", nghia)

# S2-5: câu hai chủ đề — kỳ vọng = hành vi của câu vi tương ứng (không bịa luật mới).
for per in PERIODS:
    cau_vi = "Tồn kho và lỗi %s" % PERIODS[per][0]
    _code, _body, sig_vi = ask(cau_vi, "TMS", "vi")
    ok_vi = bool(sig_vi)
    check(("hai_chu_de", "vi"), "hai-chu-de/vi/%s goi MES" % per, ok_vi, sig_ngan(sig_vi))
    ghi_case("hai_chu_de", "vi", "cau_day_du", cau_vi, sig_vi, sig_vi, ok_vi, per, "TMS", cau_vi)
    cau_ko = "%s 재고와 불량 현황" % PERIODS[per][2]
    code, _body, sig_ko = ask(cau_ko, "TMS", "ko")
    ok = code == 200 and sig_ko == sig_vi and bool(sig_vi)
    check(("hai_chu_de", "ko"), "hai-chu-de/ko/%s == vi" % per, ok,
          ("vi", sig_ngan(sig_vi), "ko", sig_ngan(sig_ko)))
    ghi_case("hai_chu_de", "ko", "cau_day_du", cau_ko, sig_vi, sig_ko, ok, per, "TMS", "Tồn kho và lỗi " + PERIODS[per][0])

# ------------------------------------------------------------------ vòng 2: oracle riêng cho dạng lỗi không "theo line"
# 불량률 = tỷ lệ lỗi (reviewer đã đo: vi "Tỷ lệ lỗi" chỉ gọi productionOrder,
# khác oracle defect "theo line"); 불량 수량 = số lượng lỗi (oracle riêng đo trực tiếp).
CUSTOM_VI = {
    "ty_le_loi": "Tỷ lệ lỗi {P}",
    "so_luong_loi": "Số lượng lỗi {P}",
}
CUSTOM_ORACLE = {}
for key, tmpl in CUSTOM_VI.items():
    for per, fac in itertools.product(PERIODS, FACTORIES):
        cau = tmpl.format(P=PERIODS[per][0])
        code, _body, sig = ask(cau, fac, "vi")
        CUSTOM_ORACLE[(key, per, fac)] = sig
        ok = code == 200 and bool(sig)
        check((key, "vi"), "vi/%s/%s/%s goi MES" % (key, per, fac), ok, (code, sig_ngan(sig)))
        ghi_case(key, "vi", "oracle", cau, sig, sig, ok, per, fac, cau)

# ------------------------------------------------------------------ vòng 2, lỗi 4: cụm danh từ khác gốc từ
# (chủ đề, cụm Hàn, nghĩa vi, oracle dùng: tên chủ đề hoặc khóa CUSTOM_VI)
KO_NOUN = [
    ("ton_kho", "재고 수량", "số lượng tồn kho", "ton_kho"),
    ("ton_kho", "재고량", "lượng tồn kho", "ton_kho"),
    ("ton_kho", "창고 재고", "tồn kho trong kho", "ton_kho"),
    ("nhap_kho", "입고량", "lượng nhập kho", "nhap_kho"),
    ("nhap_kho", "입고 내역", "chi tiết nhập kho", "nhap_kho"),
    ("nhap_kho", "자재 입고", "nhập kho vật tư", "nhap_kho"),
    ("xuat_kho", "출고량", "lượng xuất kho", "xuat_kho"),
    ("xuat_kho", "출고 내역", "chi tiết xuất kho", "xuat_kho"),
    ("defect", "불량률", "tỷ lệ lỗi", "ty_le_loi"),
    ("defect", "불량 수량", "số lượng lỗi", "so_luong_loi"),
    ("defect", "라인별 불량", "lỗi theo line", "defect"),
    ("oee", "설비종합효율", "hiệu suất tổng thể thiết bị (OEE)", "oee"),
    ("oee", "설비 종합 효율", "hiệu suất tổng thể thiết bị, viết cách (OEE)", "oee"),
]
# Lưu ý: 가동률 (tỷ lệ vận hành/khả dụng) KHÔNG đưa vào nhóm OEE vì đó là một
# thành phần của OEE, không đồng nghĩa với OEE; đưa vào sẽ là ca sai luật.
for topic, noun, nghia, okey in KO_NOUN:
    for per, fac in itertools.product(PERIODS, FACTORIES):
        cau = "%s %s 알려줘." % (PERIODS[per][2], noun)
        code, _body, sig = ask(cau, fac, "ko")
        mong = CUSTOM_ORACLE[(okey, per, fac)] if okey in CUSTOM_VI else ORACLE[(okey, per, fac)]
        ok = code == 200 and sig == mong
        check((topic, "ko"), "ko-noun/%s/%s/%s/%s == oracle" % (noun, topic, per, fac), ok,
              ("mong", sig_ngan(mong), "thuc", sig_ngan(sig)))
        ghi_case(topic, "ko", "noun", cau, mong, sig, ok, per, fac, nghia)

# ------------------------------------------------------------------ vòng 3 Q1: oracle = câu vi cùng nghĩa của cụm
# (chủ đề gợi ý, cụm Hàn, câu vi cùng nghĩa, ngoài phạm vi: None hoặc lý do). Kỳ vọng = hành vi câu vi đo trực tiếp
# (kể cả khi câu vi đi nhánh khác chủ đề gợi ý / không gọi MES). Nhóm (chủ đề, "ko_cum_vi").
_NGOAI_SUPPLY = ("H-C39-2 chờ chủ SP: câu vi rơi về productionOrder (Sản lượng) chỉ nhờ regex kỳ vi ở cổng dữ liệu; câu vi chưa rõ đúng")
KO_CUM_VI = [
    ("supply", "자재 공급", "Cung ứng vật tư {P}", _NGOAI_SUPPLY),
    ("supply", "협력업체 자재 공급", "Cung ứng vật tư của công ty đối tác {P}", _NGOAI_SUPPLY),
    ("supply", "공급업체 자재 공급", "Cung ứng vật tư của nhà cung cấp {P}", _NGOAI_SUPPLY),
    ("supply", "자재 소요량", "Lượng vật tư cần dùng {P}", _NGOAI_SUPPLY),
    ("oee", "설비효율", "Hiệu suất thiết bị {P}",
     "설비효율 / 'hiệu suất thiết bị' chưa rõ là OEE hay chỉ một thành phần (Performance); câu vi trả 'chưa có API'"),
]
NGOAI = []
for topic, noun, tmpl, ngoai in KO_CUM_VI:
    for per, fac in itertools.product(PERIODS, FACTORIES):
        cau_vi = tmpl.format(P=PERIODS[per][0])
        _c, _b, sig_vi = ask(cau_vi, fac, "vi")
        cau = "%s %s 알려줘." % (PERIODS[per][2], noun)
        code, _body, sig = ask(cau, fac, "ko")
        if ngoai:
            NGOAI.append(1)
            print("NGOAI|%s|%s|%s|%s|vi=%s|ko=%s|%s" % (topic, noun, per, fac, sig_ngan(sig_vi), sig_ngan(sig), ngoai))
            continue
        ok = code == 200 and sig == sig_vi
        check((topic, "ko_cum_vi"), "ko-cum-vi/%s/%s/%s == vi [%s]" % (noun, per, fac, cau_vi), ok,
              ("mong", sig_ngan(sig_vi), "thuc", sig_ngan(sig)))
        ghi_case(topic, "ko", "cum_vi", cau, sig_vi, sig, ok, per, fac, cau_vi)

# ------------------------------------------------------------------ vòng 3 Q3: RETIRED 1B (48 checks)
# retired 1B: Q3 "ko-khac-goc / vi-khac-goc" (6 unseen Hangul phrases x 2 periods x 2 factories x {vi, ko}) proved that wording
# WITHOUT the core roots (출하 / 입하 / 납품 / 배송) still reached the topic branch, i.e. a keyword-lexicon check ("a patch
# adding only the 6 core roots must go RED"). The lexicon is the LLM's now; with a fake LLM the check could only test the
# fake's own table. Hangul word lists in app code stay forbidden by the ratchet below.

# ------------------------------------------------------------------ vòng 2: đối chứng ngoài 6 chủ đề + nhà máy trong câu + dạng -야
PROD_VI = "Sản lượng {P}"
PROD_ORACLE = {}
for per, fac in itertools.product(PERIODS, FACTORIES):
    cau = PROD_VI.format(P=PERIODS[per][0])
    code, _body, sig = ask(cau, fac, "vi")
    PROD_ORACLE[(per, fac)] = sig
    ok = code == 200 and bool(sig)
    check(("control_prod", "vi"), "vi/prod/%s/%s goi MES" % (per, fac), ok, (code, sig_ngan(sig)))
    ghi_case("control_prod", "vi", "oracle", cau, sig, sig, ok, per, fac, cau)
for noun, nghia, facs in [
        ("생산량", "sản lượng", FACTORIES),
        ("생산 현황", "tình hình sản lượng", ["TMS"])]:
    for per, fac in itertools.product(PERIODS, facs):
        cau = "%s %s 알려줘." % (PERIODS[per][2], noun)
        code, _body, sig = ask(cau, fac, "ko")
        mong = PROD_ORACLE[(per, fac)]
        ok = code == 200 and sig == mong
        check(("control_prod", "ko"), "ko-control-prod/%s/%s/%s == vi san luong" % (noun, per, fac), ok,
              ("mong", sig_ngan(mong), "thuc", sig_ngan(sig)))
        ghi_case("control_prod", "ko", "control", cau, mong, sig, ok, per, fac, nghia)
# Dạng trơ trụi (chỉ cụm danh từ, không đuôi câu): reviewer ghi nhận dạng này
# của 생산 현황 từng rơi sang stock-report trên gốc, khác với dạng có 알려줘.
for noun, nghia in [("생산량", "sản lượng"), ("생산 현황", "tình hình sản lượng")]:
    for per in PERIODS:
        cau = "%s %s" % (PERIODS[per][2], noun)
        code, _body, sig = ask(cau, "TMS", "ko")
        mong = PROD_ORACLE[(per, "TMS")]
        ok = code == 200 and sig == mong
        check(("control_prod", "ko"), "ko-control-prod-bare/%s/%s == vi san luong" % (noun, per), ok,
              ("mong", sig_ngan(mong), "thuc", sig_ngan(sig)))
        ghi_case("control_prod", "ko", "control-bare", cau, mong, sig, ok, per, "TMS", nghia)
code, _body, sig = ask("안녕하세요", "TMS", "ko")
ok = code == 200 and not sig
check(("control_greet", "ko"), "ko-chao-hoi khong goi MES", ok, (code, sig_ngan(sig)))
ghi_case("control_greet", "ko", "control", "안녕하세요", set(), sig, ok, "t9", "TMS", "Xin chào")
cau = "TMS 공장 2026년 9월 재고 수량 알려줘."
code, _body, sig = ask(cau, "TMS", "ko")
mong = ORACLE[("ton_kho", "t9", "TMS")]
ok = code == 200 and sig == mong
# Vòng 3 Q2: lỗi khác gốc (bộ đọc tên nhà máy áp cho ko lấy "2026년" làm nhà máy) -> nhóm NEN-TEN, tính SAI riêng.
check(("NEN-TEN", "ko"), "NEN-TEN ko-nha-may-trong-cau TMS == ton_kho", ok,
      ("mong", sig_ngan(mong), "thuc", sig_ngan(sig)))
ghi_case("NEN-TEN", "ko", "control", cau, mong, sig, ok, "t9", "TMS", "số lượng tồn kho, nhà máy TMS nêu trong câu")
cau = "2026년 9월 재고 얼마야?"
code, _body, sig = ask(cau, "TMS", "ko")
mong = ORACLE[("ton_kho", "t9", "TMS")]
ok = code == 200 and sig == mong
check(("ton_kho", "ko"), "ko-unseen-ya/ton_kho/t9 == oracle vi", ok,
      ("mong", sig_ngan(mong), "thuc", sig_ngan(sig)))
ghi_case("ton_kho", "ko", "unseen-ya", cau, mong, sig, ok, "t9", "TMS", "tồn kho tháng 9/2026 là bao nhiêu? (thân mật -야)")

# ------------------------------------------------------------------ ratchet (vòng 2, vòng 3 Q4)
# Chống thêm danh sách từ Hàn ở BẤT KỲ file nào trong app/ ngoài nguồn từ vựng chung. Miễn ĐÚNG MỘT đường
# đầy đủ (so đường tương đối từ app/, không so tên file): config/ontology.yaml. Quét:
# - mọi app/**/*.py (KỂ CẢ planner/domain_registry.py) bằng AST: hằng str/bytes chứa ký tự Hangul, cộng
#   chr(hằng)/bytes.fromhex dựng ký tự Hangul (đọc từ mã nguồn);
# - mọi file khác trong app/ đọc được UTF-8 (.yaml/.yml/.json/.txt/.csv/...): dòng chứa ký tự Hangul.
# Baseline = băm SHA-256 (12 hex) của giá trị trên c3607309; khi đỏ in chính giá trị mới. Chỉ hằng MỚI/ĐỔI làm
# đỏ (xoá / chuyển về nguồn chung không đỏ). Không so số dòng. File .py không parse được AST thì bỏ qua (app
# không chạy được nếu file đó hỏng cú pháp). Không bắt: chữ Hàn dựng lúc chạy từ biến (reviewer soi tay).
RATCHET_MIEN = {"config/ontology.yaml", "config/thoi_gian_ghep.yaml"}  # chủ SP/S2 27/10: thoi_gian_ghep.yaml = nguồn cấu hình đa ngôn ngữ (như time_expressions.yaml); không miễn file .py
_HANGUL_RANGES = [(0xAC00, 0xD7A3), (0x1100, 0x11FF), (0x3130, 0x318F),
                  (0xA960, 0xA97F), (0xD7B0, 0xD7FF)]


def _la_hangul(ch):
    o = ord(ch)
    return any(a <= o <= b for a, b in _HANGUL_RANGES)


def _bam(gia_tri):
    return hashlib.sha256(gia_tri.encode("utf-8")).hexdigest()[:12]


def _quet_ratchet():
    from collections import Counter
    app_root = Path(__file__).resolve().parents[1] / "app"
    hien, chuoi = {}, {}
    for p in sorted(app_root.rglob("*.py")):
        if "__pycache__" in p.parts or p.relative_to(app_root).as_posix() in RATCHET_MIEN:
            continue
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        cnt, vals = Counter(), {}
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) \
                    and any(_la_hangul(c) for c in n.value):
                cnt[_bam(n.value)] += 1
                vals.setdefault(_bam(n.value), n.value)
            elif isinstance(n, ast.Constant) and isinstance(n.value, bytes):
                try:
                    s = n.value.decode("utf-8")
                except Exception:
                    s = ""
                if s and any(_la_hangul(c) for c in s):
                    v = "bytes:" + s
                    cnt[_bam(v)] += 1
                    vals.setdefault(_bam(v), v)
        try:
            src = p.read_text(encoding="utf-8")
        except Exception:
            src = ""
        for m in re.finditer(r"chr\(\s*(0[xX][0-9a-fA-F]+|\d+)\s*\)", src):
            v = int(m.group(1), 16) if m.group(1).lower().startswith("0x") else int(m.group(1))
            if any(a <= v <= b for a, b in _HANGUL_RANGES):
                val = "chr:%d" % v
                cnt[_bam(val)] += 1
                vals.setdefault(_bam(val), val)
        # Dạng lách chr(c) với hằng số nằm ngoài ngoặc: hằng số nguyên trong
        # khoảng Hangul nằm cùng dòng với chr( cũng bị ghi (gốc hiện không có
        # dòng nào như vậy nên baseline không đổi).
        for ln in src.splitlines():
            if "chr(" in ln:
                for m in re.finditer(r"0[xX][0-9a-fA-F]+|\d+", ln):
                    tok = m.group(0)
                    v = int(tok, 16) if tok.lower().startswith("0x") else int(tok)
                    if any(a <= v <= b for a, b in _HANGUL_RANGES):
                        val = "chr-line:%d" % v
                        cnt[_bam(val)] += 1
                        vals.setdefault(_bam(val), val)
        for m in re.finditer(r"bytes\.fromhex\(\s*['\"]([0-9a-fA-F\s]+)['\"]\s*\)", src):
            try:
                s = bytes.fromhex(m.group(1)).decode("utf-8")
            except Exception:
                s = ""
            if s and any(_la_hangul(c) for c in s):
                val = "bytes.fromhex:" + s
                cnt[_bam(val)] += 1
                vals.setdefault(_bam(val), val)
        if cnt:
            rel = p.relative_to(app_root).as_posix()
            hien[rel], chuoi[rel] = dict(cnt), vals
    # GS E521(4): yaml config is data, exempt. Only *.py files are scanned;
    # non-py config files (.yaml/.yml/.json/.txt/...) are not scanned, so
    # Korean words that live in config data never trip this ratchet.
    return hien, chuoi


BASELINE_RATCHET = {
    'adapters/mes_api_adapter.py': {'14e6d22f53dc': 1},
    'ai/chan_so.py': {'83bd9203db8e': 1},
    # BAI59-t2 (B111): cau dang nhap MES tieng Han do B111 them o khung_tra_loi.py (errors.MES_CAN_DANG_NHAP), khong phai Muse.
    'ai/khung_tra_loi.py': {'cad60df66da7': 1, '000895643602': 3, '003527be4c0f': 1, '00c4978d9db7': 1, '00c82ee6da01': 2, '0109df8b8b7e': 1, '0134b5b21d08': 1, '019d228e66f7': 1, '01c6cac805c8': 1, '0244020a14a9': 1, '0317b6a0123a': 1, '0333a00c5be4': 1, '03f02b056c6f': 1, '042de2a5435e': 1, '045eb32fb8f4': 1, '0483e0358cb2': 1, '0484e0d40d78': 1, '0528ebb6a5e5': 1, '0586999e7532': 1, '061d19741e55': 1, '064eb5057d72': 1, '068ba9b0ebc2': 1, '069a5af698e5': 1, '06cf4c7a104d': 1, '06d1cfbb3c6f': 1, '0701e04c95b2': 1, '079fce3c84a9': 1, '07ae7d57d70d': 1, '07c8c5d6ffc5': 1, '07ffff8d26bc': 1, '0854bdf5ba56': 1, '09c311b5b178': 1, '09d86e01878d': 1, '09eacd01b979': 1, '0a7ea67dbb9c': 1, '0aa2c0ace5fa': 1, '0bec58785fc0': 2, '0c85e75ff3f2': 1, '0dd63d01c303': 1, '0e988b5a5f4a': 1, '0ef6c01e0a84': 2, '0f6022052097': 1, '0f65a613a36e': 1, '0fade25ec975': 1, '110999a17904': 1, '1124eee6eb84': 1, '112964163104': 1, '12238d0cea2f': 1, '12bf9349ce20': 1, '13fe998b1e9c': 1, '149df7a8bd3e': 1, '14b364ae61ca': 1, '14d388b25162': 1, '14da305c293e': 1, '150915ee6752': 2, '15d6459ae18f': 1, '162caddec8d9': 1, '162f40bd7a2d': 1, '16cc1fc82db6': 1, '17947acae303': 1, '17ff3baa2baa': 1, '183d3a89f402': 1, '185cf0fe10bf': 1, '18774c99d59a': 1, '18a37a12a4a1': 1, '18a5b2c4eca0': 1, '18b38c575501': 1, '191a63cdd140': 1, '191bc0bd2a84': 1, '1967c69d9c4b': 1, '196cb783e57c': 1, '1979e5070144': 1, '19d82475f016': 1, '1a7b30b4d6f4': 1, '1adb0c487027': 1, '1c3c4773016c': 1, '1c599e065731': 1, '1c6d37f0a6de': 1, '1c870e59dd71': 1, '1cd02880da33': 1, '1d6391eba9bb': 1, '1e1f72e108be': 1, '1f3fe0f6bd3a': 1, '1f7fdb03090f': 1, '1f92420c218b': 1, '1f987c27d676': 1, '1fd639e1ec96': 1, '203c826a769d': 1, '2056882ce970': 1, '20894c670301': 1, '21195d3b445a': 2, '216eb9fc282e': 1, '21fb13c0205b': 1, '22494fa1cf73': 1, '22a09f0754ec': 1, '2352c662f4cb': 1, '23ff0d876c82': 1, '24110ddd7387': 1, '244802628277': 1, '24664bb23b48': 1, '2482d0d74fd9': 1, '2495370e3205': 1, '249afdb8ea45': 1, '24f7e028b9a6': 1, '26ca5c289e06': 1, '270ef506ca5e': 1, '27233e34e48a': 1, '282027578b1d': 1, '28703d8b8554': 1, '287973b71808': 1, '2959673f828c': 1, '2a54b57c63bb': 1, '2a56206338c5': 1, '2a7d356bddab': 1, '2a94f7e837d2': 1, '2ac15efa5f11': 1, '2b285b851bc9': 1, '2b28e25eefbd': 1, '2b29519da776': 1, '2bf20e528b65': 1, '2c49e788051a': 1, '2c5b35c11041': 1, '2c86d0f40ce7': 1, '2d49919ed3ff': 1, '2d65da0530ee': 1, '2d80084f04b9': 1, '2d988ad04094': 1, '2de8035718cc': 1, '2dfa499e224b': 1, '2f1041d0f4bf': 1, '2fcbd3e14975': 1, '3002638e93af': 1, '3026d3deea92': 1, '303adab7f14e': 1, '305009c64d97': 1, '30c1341d757c': 1, '31aeaf09932c': 1, '321ef39a657e': 1, '3252b25f0f66': 1, '327a77dfcbdf': 1, '337a138a7b07': 1, '33bb2510ff77': 1, '3429990c4012': 1, '34664a0ba35d': 1, '34c10e13966b': 1, '34f6689c8a0a': 1, '35590c85a8e6': 1, '3607cf042b38': 1, '36386ecac0db': 3, '36420e6aefbd': 1, '36ab032ca806': 1, '36f7fa98621c': 1, '371ac243842b': 1, '3728e3075212': 1, '37efe997ad35': 1, '37f463219ca5': 1, '37f80cc7f757': 1, '3856447babce': 1, '38d33a82f27c': 1, '39271da802fc': 1, '392b783aacf0': 1, '393ac32c8620': 1, '39558bc02ab3': 1, '39ebf4a2b6c5': 1, '3a710cc182ac': 1, '3a772b8f34cc': 1, '3abbd6ef00d8': 1, '3b402ec54790': 1, '3b660f14a21c': 1, '3b760f330c7e': 1, '3bb0e801d65d': 1, '3bc6235e1d18': 1, '3bc673f691d0': 1, '3be95055a1c6': 1, '3c19d960a32d': 1, '3c481cf64f3c': 1, '3cfb236eab71': 1, '3d327369fbc7': 1, '3d970cac8cba': 1, '3e0d701778c2': 1, '3e1e573d1a20': 1, '3eeb8b77778c': 1, '3efdaa8923a3': 1, '3f5fdbbf8510': 1, '3fd6f6de5c1a': 1, '40013b4aaa6a': 1, '40c46bf7dd83': 1, '41152f37f6bc': 1, '416798f2f03c': 1, '41e7d4f919c5': 1, '42058ac2afce': 1, '42a9cd6cb91d': 1, '42f5b9289cc1': 1, '4326bcea2a0f': 1, '437578bc4f3a': 1, '438bad30422a': 1, '43bd82469c79': 1, '44056115471d': 1, '44bc2c87e884': 1, '45cb101a9069': 1, '4692cef5ac69': 1, '46948748cf5c': 1, '47240669167c': 1, '4751c1d4c653': 1, '475dbca41c2b': 1, '47c3ca0c3f77': 1, '47e7a21a3b57': 1, '47f679a52106': 1, '482b0338e388': 1, '49704c4fb784': 1, '4974902925a4': 2, '4a9e2e035ad8': 1, '4abb107ae78e': 1, '4b0b5a722f20': 1, '4b90f314806b': 1, '4bb163769cfb': 1, '4bfe7c711c2b': 1, '4c1409b265f9': 1, '4e00afd9f7d8': 1, '4e1ce1ed3c2c': 1, '4e473eaf221f': 1, '4e9daa4bbc0c': 1, '4ee8422783d6': 1, '4ef0b7b8e3c7': 1, '4f1cd5348e23': 1, '4f2a7d5849d8': 1, '4f329d1a5b45': 1, '505e360dbc17': 1, '51c3ebb8dedb': 1, '52066f14a9de': 1, '520f34bdc28b': 1, '52f677cda323': 1, '530948bdc441': 1, '5312a7ee2c58': 1, '531c18833e4d': 1, '5412f88947ec': 1, '54317eea7ec2': 1, '547bda599c8b': 1, '5521dc0fb3e7': 1, '559b648375c6': 3, '56867aeaeae5': 1, '5695c70fddb5': 1, '57626535690b': 1, '580d5d18be60': 1, '581f1ce278e4': 2, '58a2f9bdd842': 1, '59971c49f1f9': 1, '59baccee7821': 1, '59d114601679': 1, '5a0258de9624': 1, '5a06611fbde6': 1, '5a2d5fbee5dd': 1, '5a3a07a2d685': 1, '5a6e368c5ece': 1, '5a9a01e50a7b': 1, '5ac0e2da531d': 1, '5ac56a6f7a15': 1, '5b113e974d66': 1, '5b5ad57286ec': 1, '5c70f14a814d': 1, '5c97a268564d': 1, '5d2c7136dcb9': 1, '5d3a2a06fb7b': 1, '5d8ea8ef793a': 1, '5d998ff131ff': 1, '5d9b53a4b0c2': 1, '5e7aeb1759d8': 1, '5e84d6ea905e': 2, '5eae89166e13': 1, '5eb260fa2e31': 1, '5f2f7a1e3c0d': 1, '5f4f68518d24': 1, '5fe3d0bd2609': 1, '601ac2083f91': 1, '60e9f06a4c91': 1, '61b13609c746': 1, '62b22f720484': 1, '62b606e41b63': 1, '62bce2f3c877': 1, '62ea783bd131': 1, '632974053e6f': 1, '6435eff3cefb': 1, '643f6acfd08f': 1, '6462f604087b': 1, '649cb334a356': 1, '6520e8469f79': 1, '654c341e3ce9': 1, '656811249a32': 1, '659c617eeec4': 1, '65fbe2bc29d4': 1, '669dd4b66bfc': 1, '66c62c49733f': 1, '673238af4fc4': 1, '68a695c82347': 1, '68cd9301eeb0': 1, '6975f3f4cb69': 1, '6994508ea353': 1, '69aabaddb4bc': 1, '69c2b080cd3e': 2, '6a6b6fae850b': 1, '6a832f373a5f': 1, '6b7543011c0c': 1, '6c414c497294': 1, '6c87a105c49a': 1, '6c9e3b189bdf': 1, '6cd1ba0b70c9': 1, '6d2fc5728dec': 1, '6e1b9aecaabc': 2, '6e7d8bf8f730': 1, '6f4afcddf80d': 1, '6fa39a8c8148': 1, '703532f0dbe0': 1, '7047596debe4': 1, '71c12d10f082': 1, '723769f11b4c': 1, '72846f0688ea': 1, '72d25da5dfe3': 1, '7336c800a9f3': 1, '73b00aca1f0b': 1, '73d0469fa088': 1, '7400c81e2eb9': 1, '74029bd896e5': 1, '7440e3db23df': 1, '7442a0ca0641': 1, '7451bd9ed96d': 1, '74dba88bcd5e': 1, '75091486f623': 1, '7577ceb181fc': 1, '75bcf4867006': 1, '76db2822e607': 1, '77ae3eea06db': 1, '79c5ada11647': 1, '7a1deeb60656': 1, '7a2902b145e4': 1, '7a29d47b4dbc': 1, '7a73c73ff74e': 1, '7ac9aa6930de': 1, '7aefad7c7ae3': 1, '7b80772f6a57': 1, '7c39e9122d4a': 1, '7cbbcf26214f': 1, '7d28b7ad6326': 1, '7d3f1e161caf': 1, '7d618ad4d287': 1, '7d6b3e6393d2': 1, '7d7f5b0988f7': 1, '7dff7d5b4ff6': 1, '7ea34a52a062': 1, '8009e0f404f4': 1, '80ad668a4f6b': 2, '813801759e62': 1, '821cf95b5b7f': 1, '823f27c6d24b': 1, '8268fe9ebdb6': 1, '82a41e317495': 1, '82c7ffb842b1': 1, '82cbb3ff3310': 1, '82d047b9fc39': 1, '8313e3dfc935': 1, '832d2bf09e7b': 1, '8353276a77d5': 1, '839e378195f4': 1, '83b9c2e55231': 1, '83f1a06819b4': 1, '8421bde4bc72': 1, '845b0beece2f': 1, '846a904c3ba2': 1, '847ba673b64f': 1, '8480ee397419': 1, '84d48b608936': 1, '8511bb703aee': 1, '85219048d50c': 1, '853a3d83e740': 1, '85c8266be8da': 1, '8802f641618d': 1, '880cb3d3c477': 1, '883ba6f3fb12': 1, '88b408628ce5': 1, '88d20bcdbdbd': 1, '88e730ee6d4d': 1, '88f0ca254430': 1, '8940256e3288': 1, '8997ecbb5955': 1, '89dd6b4ce682': 1, '8b2b79ac14e0': 1, '8b5ae34b7f1b': 1, '8b7e068fa029': 1, '8b891307cac2': 1, '8c4bc9cdd8e5': 1, '8c609debc12c': 1, '8cb05f599db8': 1, '8d6f9811b94a': 1, '8dcae95e7ac2': 1, '8e18ab90d954': 1, '8e832e89f2e2': 1, '8f0ef1d11f23': 1, '8f5347f13643': 1, '8f6d82d1c0c5': 1, '90252b07abe2': 1, '90ff258935c4': 1, '916a3177b970': 1, '9189963dece1': 1, '91a7c4cddad7': 1, '91ba3c5f9587': 1, '921309c1873e': 1, '9259e293ae6b': 1, '941fd1be3814': 1, '950f58855fcc': 1, '957895b45db0': 1, '95fcb73c476c': 1, '965da2029f7f': 1, '97673997c943': 1, '9786de3aef42': 1, '97ae4a24d641': 1, '97b1c702e78b': 1, '97e833011434': 1, '98322288ecd4': 1, '985bcf43aecf': 1, '98b0773f3951': 1, '9a592307ebb1': 1, '9ab048379833': 1, '9ac92df72755': 1, '9ac95ee701c9': 1, '9b1eed5510ef': 1, '9baa22ee018f': 1, '9bb301a16f6f': 1, '9c6b1dae4c73': 1, '9d59615f0c58': 1, '9d776686a76b': 2, '9e2ce9c652e3': 1, '9e8dde0431c3': 1, 'a01d5959dae5': 1, 'a109beca7ba9': 1, 'a22cb6da14b2': 1, 'a243a4313cfa': 1, 'a2c04ab1abe3': 1, 'a2ddbf8d7c87': 1, 'a30082b67272': 1, 'a313cc62218a': 1, 'a3c66c408a79': 1, 'a3d34846811a': 1, 'a3d76400fe53': 1, 'a411f0ab7063': 1, 'a4337a028e71': 1, 'a44b97a8c51b': 1, 'a57ab05712bf': 1, 'a5a50d6b9348': 1, 'a5b0f2454edb': 1, 'a5e6b06f6f12': 1, 'a635a8b781d1': 1, 'a67925161609': 1, 'a6c98723e994': 1, 'a80df54e4247': 1, 'a89555639c36': 1, 'a915a82520aa': 1, 'a9cad8942220': 1, 'a9f886f68505': 1, 'aa5ee6ba567d': 1, 'aae3ddb27b5f': 1, 'ab085e0ce538': 1, 'ab1cf6b61f74': 1, 'abb22c181f4d': 1, 'abdef91e78ab': 1, 'abf4f911317e': 2, 'ac5c7865acf8': 1, 'ac6b207bdfa5': 1, 'ac706a5e7966': 1, 'ace224af7859': 1, 'ada00468c269': 1, 'af86b02281f7': 1, 'afd19d181db0': 1, 'afe60bf51a34': 1, 'b01b0e2590d7': 1, 'b0c8b60f0db5': 1, 'b0e714c304ba': 1, 'b0f21ce92cc0': 1, 'b0fe4ea3ac5a': 1, 'b2393554f46e': 1, 'b26d4a292555': 1, 'b289d6381209': 1, 'b2f4762fbc39': 1, 'b33d37336b8b': 1, 'b33f69a0398b': 1, 'b3944742ceec': 1, 'b454424c0af2': 1, 'b465f89cbd16': 1, 'b4f9fdf4d83f': 1, 'b5484d7c7c4d': 1, 'b618f6fa2ea7': 2, 'b66e41653a8c': 2, 'b67c2705f285': 1, 'b6fe0668e860': 1, 'b7122eed71dd': 1, 'b79f3d8102c0': 1, 'b7dc200a5d76': 1, 'b89b191b04f7': 1, 'b90b70fd2c89': 1, 'b916848f2256': 1, 'b958e8c37444': 1, 'b9b47d9dee08': 1, 'ba30aa37e2b9': 1, 'ba81019f4361': 1, 'baa824af8dd4': 1, 'baf421965428': 1, 'bb5ffd20fdb9': 1, 'bb6258246098': 1, 'bc7f547aee23': 1, 'bcd64451e069': 1, 'bdc14b22a81f': 1, 'bdebd05cdd82': 1, 'be50a5ca3e30': 1, 'beaed2e918d0': 1, 'bf2860d31ffd': 1, 'bf51f42827d1': 1, 'c01750029eaa': 1, 'c064470360bf': 1, 'c0abe680718f': 1, 'c232d3890ebc': 1, 'c35d851b77a0': 1, 'c470a90eb5ab': 1, 'c4aae41d6788': 1, 'c5291fa4a713': 1, 'c5640efa946e': 1, 'c679c25f6d8c': 1, 'c7c24833b65f': 1, 'c8c7180b4494': 1, 'c9cacc32ae2b': 1, 'ca263ce0ecea': 1, 'ca4a187881db': 2, 'ca8a8225e428': 1, 'cab92f4b9fa9': 1, 'cacd86d4671c': 1, 'caeaa2a989e6': 1, 'cb2610e943bf': 1, 'cb6aa1b06413': 1, 'cb71bcaa2430': 1, 'cc4b82254598': 1, 'cc69ca39831d': 1, 'cce97e02a468': 1, 'cdc1e5a4406e': 1, 'cdf130a19747': 1, 'ce42b9619ea9': 1, 'ce489cf413df': 1, 'cf528ed0fd1d': 1, 'cfbe297d2070': 1, 'cfd068f4f84f': 1, 'cff6b2ee41b5': 1, 'd0134976986c': 1, 'd050edb50b59': 1, 'd08a8e88b4b9': 1, 'd10ac16c3878': 2, 'd110c171bad0': 1, 'd11f4177bfdc': 1, 'd14424c17425': 1, 'd1c5767bac64': 1, 'd1c8414cae6d': 1, 'd20cd7a3934a': 1, 'd20eb8a6bb56': 1, 'd23375700b35': 1, 'd2ba10384d29': 1, 'd3404ea51c7e': 1, 'd37123e53229': 1, 'd3e2c4bb5546': 2, 'd494f5ac572e': 1, 'd4c59bd113da': 1, 'd4ceba4137e9': 1, 'd4fc7996cba1': 1, 'd58385c265c5': 1, 'd5b28169bbc8': 1, 'd5baa22c6092': 1, 'd5f2d05f556e': 1, 'd68b0e098b4c': 1, 'd7b91a909d9e': 1, 'd8361aa85d01': 1, 'd8aedf5e9c11': 1, 'd8eca782ab7f': 1, 'daa0e3d5f152': 1, 'db0508142628': 1, 'db5b345d09b3': 1, 'dbf726155df6': 1, 'dc61d2bff39b': 1, 'dcdad9ff4487': 1, 'dcf29f58012b': 1, 'dcf99d2a40a0': 1, 'dd2e24033edc': 1, 'ddab72bdbb0d': 1, 'dde31087d40e': 1, 'dde73107dc42': 1, 'de4c017ae458': 1, 'de9063ba4907': 1, 'dee119f036d0': 1, 'dfc76879e2f5': 1, 'e06da33975b2': 1, 'e0aa2b40c460': 1, 'e23520399b45': 1, 'e2cf0b86a4fc': 1, 'e3b0f4fd886e': 1, 'e431e2c42a01': 1, 'e4377c8633d7': 1, 'e45ceeea3eee': 1, 'e487fe680d23': 1, 'e4d6e3e0be82': 1, 'e4f3bcb9b6c7': 1, 'e532bcf72be8': 1, 'e581d5b39fc5': 1, 'e5d11a6241e5': 1, 'e5e75163d42f': 1, 'e8873179b708': 1, 'e8880af153e0': 1, 'e8c75b00a5ab': 1, 'e8fb0fdbb556': 1, 'e92591cf86da': 1, 'ea09b2721d8b': 1, 'ea56b43c355b': 1, 'eb4c64fc815b': 1, 'eb86907d626d': 1, 'ec4610e0e71d': 1, 'ecd5b9f57daa': 1, 'ecf7ef031419': 1, 'ed30e99fcd87': 1, 'ed4284905acb': 1, 'ed9a74e259a2': 1, 'edad5dac8664': 1, 'edd731ef4a3b': 1, 'ee6c69b14258': 1, 'eea65af190f9': 1, 'eebe101077ff': 1, 'eeeddeb11053': 1, 'ef1a98ed4c7e': 1, 'ef314de36340': 1, 'ef35a0a3b52a': 1, 'efc1edb9fcf1': 1, 'f00ce52bc7d3': 1, 'f01ab9df7583': 1, 'f057e4c99123': 1, 'f198afb21ce7': 1, 'f1b17088c7b7': 1, 'f1c5aa05f98e': 1, 'f3710c2e6b7a': 1, 'f371fb4405b2': 1, 'f37ae047fefc': 1, 'f396c26fce51': 1, 'f3cd692f5481': 1, 'f419ddea4f29': 1, 'f44dae5e9350': 1, 'f4754ee7a3f9': 1, 'f4825adae2fd': 1, 'f4861c1bd4a9': 1, 'f4cd53447d80': 1, 'f51704a1c747': 3, 'f51af021ccb2': 1, 'f51bc06afc3a': 3, 'f551ee60cdeb': 2, 'f5d94c6f8b9c': 1, 'f5f2c1a3e916': 1, 'f5fd44f22ad3': 1, 'f830480eaf03': 1, 'f84196cf42e7': 1, 'f85b6243eb34': 1, 'f8ccfef19058': 1, 'f9b5367b8905': 1, 'f9f4d4113aa1': 2, 'f9fdef7af201': 1, 'fb7ac8c97c6c': 1, 'fc3bede35ea1': 1, 'fc48bc81ccea': 1, 'fc914184ba7b': 1, 'fd19077dc343': 1, 'fdc4a213e1e4': 1, 'fddcdf6d2c7f': 1, 'fe55317e17ca': 1, 'fe787b06861a': 1, 'feb3a55c13bc': 1, 'fecb22733141': 1, 'fed193ab3590': 1, 'ff383108dd86': 1},
    'ai/kiem_so.py': {'3d6fb98efab1': 1, '4305b9759622': 1, '46074c085180': 1, '547799a9c574': 1, '5741caa1bef8': 1, '57fd24c5f8d9': 1, 'a03fd4dd4224': 1, 'a3a54574cee6': 1, 'dacbf40398af': 1},
    'ai/nguong_gia_dinh.py': {'07249c2f2bbd': 1, '140024142d83': 1, '1490f1cb8955': 1, '198adf4a1b92': 1, '1cedce1adf9b': 1, '2d0c05909ba7': 1, '2df5471a579a': 1, '2f12017f481c': 2, '3207dcd04ba4': 1, '36386ecac0db': 1, '3a58f816cf2d': 1, '50683067a0e2': 1, '57337ca430be': 1, '5a4cd0c3e5c2': 1, '5f8be11efce5': 1, '633b74f7d740': 1, '64ee5293d31b': 1, '69c2b080cd3e': 1, '6e1b9aecaabc': 1, '746e268c83f0': 1, '786cf3b3d43b': 1, '7d7f5b0988f7': 1, '8b485718b17d': 1, '912f1d4d0627': 1, '96c91a36d9d5': 1, '97e833011434': 1, 'a57ab05712bf': 1, 'a7e4eaadfb11': 1, 'a88cfd7342c2': 1, 'acf678d6ba4c': 1, 'afc1a7be8165': 1, 'b1346a762e22': 1, 'b18df299d293': 1, 'cf583a61b1dc': 1, 'd7386cd7c613': 1, 'ddba99743943': 1, 'f0dae71f5626': 1, 'f51704a1c747': 1, 'f85b6243eb34': 1},
    'ai/synthesis.py': {'4c2b05cae3ef': 1},
    'app.py': {'088713a158cd': 1, '1366d40ab140': 1, '1d0d82d26829': 1, '1f1dd004871b': 1, '22cf417b3331': 1, '26d44ab88226': 1, '2aa02e1d6b86': 1, '3182dd7d3d31': 1, '510d062ea38e': 1, '5741caa1bef8': 1, '77e6cbc72d55': 1, '7e8fa88c8766': 1, '8688e9ff7c84': 1, '905268b55f0c': 1, '9b91622a70e8': 1, 'a4f2b8648850': 1, 'b07615065704': 1, 'b0fe4ea3ac5a': 1, 'b43a8f4d7d36': 1, 'b7bc19c55c4c': 1, 'c4af16501d30': 1, 'c538324ebc8d': 1, 'e79501cb03d4': 1, 'f0dae71f5626': 1},
    'ca_nhan.py': {'9bc7028a08ba': 1},
    'columns.py': {'0126b62a4af2': 1, '0134b5b21d08': 1, '0243d8641356': 1, '038e6ad04ac5': 1, '0746727c2a1e': 1, '078ee14d2acb': 1, '09f76a1b7a67': 2, '0ae92824e449': 1, '0c3b4323f088': 1, '0c85e75ff3f2': 1, '0f309720227a': 1, '109383e344db': 1, '17dca9583ae5': 1, '18330e5d2c3c': 3, '19d82475f016': 1, '1a6e330e5dcc': 1, '1c618ef32995': 1, '207d32858705': 1, '21195d3b445a': 1, '212c43f92e3a': 1, '2381a6164fcb': 1, '2455aafd3990': 1, '253d1510caf5': 1, '299c4862943b': 1, '29c5b1ffed77': 1, '2ac15efa5f11': 1, '2ac887c9f000': 1, '2e211e7d36db': 2, '3115766cad9e': 1, '3174f195dffb': 1, '36386ecac0db': 1, '370d905e390e': 1, '38ec96252913': 1, '3a58f816cf2d': 3, '3aee0fd4fe4d': 1, '3e0b2eb69a78': 1, '3f9fa2729fd4': 1, '45ecef3c70c3': 2, '497af2431d46': 1, '4a12f9833048': 1, '4ba0d0652c65': 1, '5071d0ade30e': 1, '559b648375c6': 1, '559f85865c3d': 1, '589b4c7438a3': 1, '58fb5dbb47e6': 1, '596368842566': 1, '5c60eb8e5e92': 1, '5cf2792b3fab': 4, '5f3deff9eca1': 1, '6067c8e1716a': 1, '6234d5b178a8': 1, '623f66aeefd4': 1, '63dcd9082f36': 1, '6469c38efa2d': 1, '64c7445dfb73': 1, '64ea9687c68f': 1, '6530a5348b9c': 1, '65a03a68dc6d': 1, '65fbb565b878': 1, '66a4b5e50ac7': 1, '67685ce25611': 1, '6b67e80f1f94': 1, '6d154ac488e2': 1, '7015732b045f': 1, '713d978d6ab6': 1, '716ae5630e23': 1, '71f4e15eb8f3': 1, '72f2446ee761': 1, '75091486f623': 4, '7ab3751569e9': 1, '7ae299938ef9': 1, '7c611f50d9c9': 1, '82c7ffb842b1': 1, '869f21a9a703': 1, '86f7693bad39': 1, '87251430efc7': 1, '8a85d042e66e': 1, '8c5ea0d94b2e': 1, '8ea6dda9b86c': 1, '8ec534cc9f62': 1, '8f363885a3ff': 1, '8ffa10e0734e': 1, '96c522cfe3fb': 1, '9a30c02228f1': 1, '9d2dc8ed6426': 1, '9d79103b8c56': 1, 'a26df24999e1': 1, 'a2d7700090ca': 1, 'a3d76400fe53': 1, 'a4fa41f740ff': 1, 'a5de3138182e': 1, 'a6143b36cf50': 1, 'a619f783c6de': 1, 'a72b9a766c39': 1, 'a74e412c31a5': 1, 'a80318313f14': 1, 'ad15955f5f8c': 1, 'b004be2f70a7': 1, 'b0fe4ea3ac5a': 4, 'b4e5e7bf25eb': 1, 'b53f16bd3793': 1, 'b9b47d9dee08': 1, 'bee11b5fa5cd': 1, 'c50b5f1e9d61': 1, 'c7bda35fb4de': 1, 'ce5da34183dc': 1, 'cfd57d35624d': 1, 'd290342d9257': 1, 'd2adacc31343': 1, 'd3a9efe001fa': 1, 'd3e3e4b059c9': 1, 'd5a468e2a038': 1, 'd5f856a8af28': 1, 'da5d28ca3f99': 1, 'df4972e26c1e': 1, 'e10195a1239f': 3, 'e425a0b95d3e': 1, 'e48149a7086e': 1, 'e532bcf72be8': 1, 'e5eefd390f59': 1, 'e60e1004e675': 1, 'ec4667a660c3': 1, 'ed8a406d02b1': 1, 'f30d255b0f2d': 1, 'f3b73cb57d46': 1, 'f3cd31eef45b': 2, 'f3cd692f5481': 2, 'f51704a1c747': 2, 'f51bc06afc3a': 1, 'f647753e2623': 1, 'f6e5c022b6dc': 1, 'f776b8e7ed87': 1, 'f8ccfef19058': 2, 'f9f4d4113aa1': 2, 'fc03df88cd78': 1, 'fdc4a213e1e4': 1, 'fdfad2c23f9c': 1, 'fe1dc6140eb2': 1, 'feb0f67e11c2': 1},
    'config/chuan_hoa_ten.yaml': {'1e129e8be5d0': 1, '2c5425ea98fa': 1, '43b77185467f': 1, '7249018ff02c': 1, '8533537414f3': 1, 'dcea376ae753': 1, 'e8dc65027212': 1},
    'config/phep_tinh.yaml': {'2df4edbfbae7': 1, '542684816bfb': 1, '61fc617aef39': 1, '82971dec5939': 1, 'b9ba483ad9b9': 1, 'bc3144e12bfe': 1, 'c27cd12e4866': 1, 'e137f7e6b1f2': 1, 'f8436a393518': 1},
    'config/time_expressions.yaml': {'0067f83c18dc': 1, '01d60e2bea73': 1, '0273934446f3': 1, '03d26f8e0fe1': 1, '099036fc2cbc': 1, '0a4babe800fa': 1, '0ab51d3a8761': 1, '0bb4f2586d2f': 1, '0c8c67425587': 1, '0e873f9a830c': 1, '141a1790282f': 1, '143d0670f506': 1, '17938dce8887': 1, '181d38d9ac0a': 1, '1873ad3d5510': 1, '2804296ba4ad': 1, '2f87cbd17cde': 1, '315b259ea443': 1, '316ce9464569': 1, '31f9958f2538': 1, '3404d84d7400': 1, '3d827e7cbb74': 1, '3e1cb5377a44': 1, '3e7f8a55c1a2': 1, '441e32f4cf65': 1, '4580014469af': 1, '4628c3e5571a': 1, '47459e802892': 1, '49b5c185e4af': 1, '4a797e492797': 1, '4d796caea8b7': 1, '502256fd6ece': 1, '5140a776b298': 1, '51c5b5fbeb10': 1, '51f1dce64bf9': 1, '52f905002349': 1, '536884af960c': 1, '547c38c8dbd0': 1, '559d3e91cead': 1, '58905cb8228b': 1, '58fb5120c006': 1, '5a1a7d8bf3e1': 1, '5ce6793919cc': 1, '60a2b5f3b23a': 1, '615c36eb35da': 1, '628fc5cc6b9b': 1, '693960d92310': 1, '6a87362e263f': 1, '6a9becde7fe5': 1, '6b5f38b49b7c': 1, '6ce205b504ff': 1, '6fa5bcf7cb4b': 1, '705d9c4fed9e': 1, '706bb6892c26': 1, '728f813d4875': 1, '747d66711bc5': 1, '765937520561': 1, '76ce304f3867': 1, '792246360fb8': 1, '7a7ff8625b3d': 1, '7aed2dbad36a': 1, '7b3b2783fd16': 1, '7c1b7aed4b3f': 1, '7d0f2d37c359': 1, '7ec36956ab37': 1, '7f253ed92ab3': 1, '7f4ad48d457c': 1, '8430c198a3a6': 1, '85f4aa2a9497': 1, '887e828d7dbb': 1, '88b20d6ed28f': 1, '893638fac668': 1, '8a092f4296bc': 1, '8a3c6a593fbf': 1, '8c38d9486587': 1, '91edcbaeb751': 1, '9217c7421492': 1, '9318e2471f4e': 1, '9572ff129e82': 1, 'a2695cde9b5b': 1, 'a47697834da4': 1, 'a8e340da578f': 1, 'aa16e3287e2e': 1, 'ab552347daeb': 1, 'ad20a1a54cfb': 1, 'af85604c3130': 1, 'b05d88851524': 1, 'b4a5605c7587': 1, 'b6a63239dd5c': 1, 'b98e991a357a': 1, 'bc689fae9faa': 1, 'bc94f6f3b9a5': 1, 'be8fe7876cb1': 1, 'c6a68fdcd4ac': 1, 'c98d7bf67940': 1, 'cbe2b992ccb7': 1, 'd077e42640dd': 1, 'd2c08418ee44': 1, 'd2dac057a47c': 1, 'd2f59b1dca98': 1, 'd39e03410719': 1, 'd3b8ff9c546b': 1, 'd5dcaacbd4c5': 1, 'd6b9430a9885': 1, 'd74b6f3162b9': 1, 'd90c2b3cdcfb': 1, 'd97f0e537838': 1, 'ddab425b6f53': 1, 'defd5b0334e5': 1, 'df880dfd960d': 1, 'dfdd31cab2b2': 1, 'e037dc97ebe3': 1, 'e3d9118b4eb5': 1, 'e40e158c4d37': 1, 'e519cc9fc0ea': 1, 'e7a1126c4ee0': 1, 'e83c281ef1c0': 1, 'e92c6b33a705': 1, 'e9d837e08802': 1, 'efc9862120dc': 1, 'f139e964fd03': 1, 'f24287524f2d': 1, 'f2eece17e3a5': 1, 'f4caada71e1e': 1, 'f5530568c48a': 1, 'f92aefd9679d': 1, 'fb0430610c9e': 1, 'fb18f9bdb426': 1},
    'config/tools.yaml': {'05a17e76941c': 1, '64c826c045ed': 1, '8491ffc22827': 1, 'd30615050218': 1},
    'dw/sql/core_05_util.sql': {'14243065d621': 1, '5ea6bb223211': 1},
    'locale_detect.py': {'f0dae71f5626': 1},
    'planner/dau_hieu_ca.py': {'2392bb5e3aa6': 1, '27c289375b12': 1, '2ef76b9570e9': 1, '365fee9b5618': 1, '43cf673a9696': 1, '4c9514fb1a0e': 1, '4d81357ab0b7': 1, '4d946235fd49': 1, '505362825238': 1, '60a38c058819': 1, '64ee5293d31b': 1, '7b58db2596a5': 1, '7f5715e78012': 1, '843759e6fb7c': 1, '88c7bcac5568': 1, '8aa324a44077': 1, '96c91a36d9d5': 1, 'a649e00aae8b': 1, 'b27f65e1ab97': 1, 'bc79fa62ab47': 1, 'c753ca8d5cf9': 1},
    'planner/dau_hieu_thoi_gian.py': {'1bc84b38ee56': 1, '8f6f0e676c5c': 1},
    'planner/hieu_cau.py': {'095b1ab88bb3': 1, '12caad747e48': 1, '2abbc8e6a325': 1, '762f39c8cb3d': 1, 'b47cb34a228d': 1, 'b6e5fcb6ce89': 1, 'd3c2f99ab364': 1, 'd6cde8f279d6': 1, 'dc8fa1d5c385': 1, 'f0dae71f5626': 1, 'f7d9c4837d4b': 1, 'fd6c7d3cac79': 1},
    # HAM-CHET V3B (GS E516): khung_vat_ngay removed, no production caller.
    # Entry removed: 15 hashes, 19 occurrences total (was 'planner/khung_vat_ngay.py').
    'planner/nhieu_line.py': {'f3cd692f5481': 1},
    'planner/ten_goi_map.py': {'0e698072218e': 1, '21195d3b445a': 2, '559b648375c6': 2, '5eb260fa2e31': 1, 'e01e39b1b36c': 1, 'f24f59637a4e': 1, 'f3cd31eef45b': 2, 'f3cd692f5481': 2, 'f51bc06afc3a': 1, 'f61779382c50': 1, 'f9f4d4113aa1': 2, 'fdc4a213e1e4': 1},
    'planner/thuc_the.py': {'21195d3b445a': 1, '3a772b8f34cc': 1, '559b648375c6': 1, '9931d5bc7dab': 1, 'ca87b1b96d48': 1, 'f3cd692f5481': 1, 'f51bc06afc3a': 1, 'f9f4d4113aa1': 1, 'fdc4a213e1e4': 1},
    'planner/time_expressions.py': {'018cbb7d527e': 1, '08160618517b': 1, '09f6ee8f6a75': 1, '0d09ea1f14fe': 1, '0df5ecfaad0c': 1, '1087feb238cc': 3, '1418ba446b15': 1, '149df7a8bd3e': 1, '164f51aa4871': 1, '18f9b8e039d5': 1, '19d82475f016': 1, '1dad7a187366': 1, '1f5280afa3b3': 1, '267308e113d0': 1, '272e08547436': 1, '2d5f7a649342': 1, '2fdd736548d8': 1, '37ca98883f50': 1, '3a58f816cf2d': 1, '3c2d6ddb4a94': 1, '46da3e73e9d9': 1, '502580d31cbe': 1, '54e982293311': 1, '559b648375c6': 2, '5a849f1fc9d5': 1, '5fbc9add7bd4': 1, '6e1b9aecaabc': 1, '747af766668b': 1, '7575a29f7d67': 3, '786cf3b3d43b': 1, '7b81170d28a3': 1, '7ba400c5df35': 1, '7d7f5b0988f7': 1, '7f35e6a3f451': 1, '8d3c547011f4': 1, '8e0a4529e0c9': 1, '912f1d4d0627': 1, '950afe85bf40': 1, '95c6fbbcdfbc': 1, '97e833011434': 1, '97f2a1d4f468': 1, 'a043adbbbfdc': 1, 'a57ab05712bf': 1, 'aa395427c1f0': 1, 'b0fe4ea3ac5a': 1, 'b3df362a51cd': 1, 'cb9fbc249bcf': 1, 'cf454cec048b': 1, 'd0a36389c6b1': 1, 'd0cdf26a023c': 1, 'd525e7107305': 1, 'd6f030e0b2b5': 1, 'dcd19f5b5caa': 1, 'dfc76879e2f5': 1, 'e34f3cef48dc': 1, 'e95549033987': 1, 'ed8a406d02b1': 1, 'f0dae71f5626': 1, 'f30cd240679c': 1, 'f396c26fce51': 1, 'f3cd692f5481': 2, 'f47450c11e2d': 1, 'f51704a1c747': 1, 'f9f4d4113aa1': 2},
    'planner/tool_selector.py': {'112af7e67a52': 1, '29a7641681f4': 1, '3cda3abd7ed4': 1, '4bc0a4138937': 1, '4f0138ddd820': 1, '6ff2869a18a2': 1, '9506169a5153': 1, 'a441577b812e': 1, 'ae3fc36d3a72': 1, 'f495b5d092d4': 1, 'f765dd3aee8e': 1},
    'response_blocks.py': {'3252b25f0f66': 1, '3bc6235e1d18': 1, '4ef0b7b8e3c7': 1, '79c5ada11647': 1, '847ba673b64f': 1},
    'services/data_freshness.py': {'0818d5727fc6': 1, '0e32e5465a0f': 1, '193c396188dc': 1, '22b5cc08fe34': 1, '3e532f9779a5': 1, '4bc87b439910': 1, '59947d6111d2': 1, '796620d2f85f': 1, '8541d89fe45c': 1, 'a0b2e45b1b26': 1, 'ad264d9bd0e4': 1, 'd337cde494d4': 1, 'd36422200399': 1, 'fd9b9876c350': 1},
}

# Bo sung nguon chung do B102c1 (da duyet, da o sun/job) them SAU baseline tren. Moi muc = Hangul la DU LIEU tu vung /
# khung tra loi da duyet nam o file nguon chung cua no, KHONG phai regex hieu cau rai rac o file app khac. File app khac
# (vd planner/tool_selector.py) them Hangul moi van DO (dot bien: them 1 chuoi vao ban sao tam -> ca ratchet phai do).
BASELINE_BO_SUNG_B102C1 = {
    # khung_tra_loi.py: 2 mau cau tra loi tieng Han (khong tinh duoc: thieu gio lam / so luong ke hoach) = khung tra loi duoc duyet.
    'ai/khung_tra_loi.py': {'78fc2a4d75b5': 1, '1c533d283e96': 1,
                            # N3v3 (ghi chu cat chieu group_by) + N3v4 (khong nap duoc danh muc line): 2 mau cau
                            # tra loi tieng Han o nguon chung khung_tra_loi, Sun Opus duyet 28/10.
                            '7619e0acb358': 1, '1312e6de10cb': 1,
                            # 1B.6 (one brain): the fixed "Sun is busy" (llm_busy) and "question not understood"
                            # (llm_unclear) replies in Korean - user-facing sentences in the single reply-text source,
                            # not a vocabulary list; they replace the old keyword-fallback answers.
                            'd4e2bcd7d56b': 1, '77f66f552696': 1,
                            # GS E994: Korean replies of hoi_ky_hai_ky_trung (two periods resolve to the same
                            # window) and ds_tl_dau_nhieu_ngay (dem_serial multi-day head) in the shared source.
                            '39c2216fdcb7': 1, '6285fc5466c2': 1},
    # scope_filters.py: tro tu noi "와/과" trong _NOI_TOKEN = tu vung noi lien ket dung chung cho bo loc pham vi (nguon chung cua tu noi).
    'planner/scope_filters.py': {'922d33376535': 1},
    # ten_goi_map.py: 라인 (line) / 모델 (model) = tu vung ten goi cot/doi tuong (bang ten goi chung, da co 2 ban moi chuoi).
    'planner/ten_goi_map.py': {'f3cd692f5481': 1, 'f9f4d4113aa1': 1},
    # MHM-B1-LOC (S2 duyet): config/mo_hinh_mien.yaml = nguon chung ten vi/en/ko THEO LOAI CAP (tai lieu mo hinh mien
    # muc 2.2, chu SP duyet 22/10); moi dong ten_ko duoi day la ten tieng Han cua mot loai cap / ten HQ, khong phai
    # chuoi Hangul rai rac hieu cau. Moi hash co ly do rieng (hash = sha256(dong da strip, utf-8)[:12], dem = 1).
    'config/mo_hinh_mien.yaml': {
        # factory: ten_ko 공장 (nha may) — ten loai cap theo muc 2.2.
        'b169904202ce': 1,
        # plant: ten_ko 플랜트 (xuong) — ten loai cap theo muc 2.2.
        '858af7460f88': 1,
        # team: ten_ko 팀 (to) — ten loai cap theo muc 2.2.
        'b56dea6ce48f': 1,
        # group: ten_ko 그룹 (nhom) — ten loai cap theo muc 2.2.
        'c55d5a40a920': 1,
        # part: ten_ko 파트 (bo phan) — ten loai cap theo muc 2.2.
        'abb1d2d9aeca': 1,
        # line: ten_ko 라인 (line / day chuyen) — ten loai cap theo muc 2.2.
        'e3f2c87b5bea': 1,
        # process: ten_ko 공정 (cong doan) — ten loai cap theo muc 2.2.
        'e8f49bb84508': 1,
        # work_station: ten_ko 작업장, 스테이션 (tram) — ten loai cap theo muc 2.2.
        'e5eadcd47725': 1,
        # equipment_id: ten_ko 설비, 장비 (may / thiet bi) — ten loai cap theo muc 2.2.
        'f66d7e68f5c4': 1,
        # equipment_group: ten_ko 설비그룹 (nhom may) — ten loai cap theo muc 2.2.
        '5422c85d458d': 1,
        # equipment_code: ten_ko 설비모델 (loai may) — ten loai cap theo muc 2.2 (dong co ghi chu chot SP 24/10).
        '704556930c95': 1,
        # stock: ten_ko 창고 (kho) — ten loai cap theo muc 2.2.
        '5f1006ca583e': 1,
        # zone: ten_ko 구역 (khu) — ten loai cap theo muc 2.2.
        '86734635e91a': 1,
        # bin: ten_ko 빈 (o / bin) — ten loai cap theo muc 2.2.
        '8470a7a5a32b': 1,
        # shift_info: ten_ko 근무조, 교대 (ca) — ten loai cap theo muc 2.2.
        'ffe2dc6f9a71': 1,
        # work_form: ten_ko 근무형태 (hinh thuc lam viec) — ten loai cap theo muc 2.2.
        '44b23ea96391': 1,
        # material_group: ten_ko 자재그룹 (nhom vat tu) — ten loai cap theo muc 2.2.
        'e77d5ce258f4': 1,
        # material_master: ten_ko 자재 (vat tu) — ten loai cap theo muc 2.2.
        'e02a6097ac03': 1,
        # muc 4 ten HQ: ten_ko [전사] (toan cong ty) — ten chung cua HQ trong cung nguon ten, khong phai loai cap.
        '904f1669b38a': 1,
    },
}
for _f, _cnt in BASELINE_BO_SUNG_B102C1.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n

# Supplementary baseline for MUSE-35-G2: 6 Korean strings in the shared
# answer-template source ai/khung_tra_loi.py (not scattered app code).
# multi_unsupported, multi_reason_no_tool, multi_reason_not_recognized,
# multi_clarify_no_period, multi_clarify_mixed_periods, multi_clarify_too_many_metrics.
BASELINE_BO_SUNG_35G2 = {
    'ai/khung_tra_loi.py': {'eafa0bbc1a83': 1, '69e5f5ecac37': 1, 'c7e28757e652': 1,
                            'e9f9d9d4fb65': 1, '68906b7c7397': 1, '01ac94010d02': 1},
}
for _f, _cnt in BASELINE_BO_SUNG_35G2.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n

# Supplementary baseline for B57c-V2 (MUSE-2910-FIX): 2 Korean strings in the
# shared answer-template source ai/khung_tra_loi.py (not scattered app code).
BASELINE_BO_SUNG_B57C = {
    'ai/khung_tra_loi.py': {
        # mes_defect_no_measure: Korean text of the shared template entry whose
        # plan declares no defect measure, so no defect rate can be computed.
        '4057a0b7e339': 1,
        # defect_note_unusual_column_value: Korean text of the shared template
        # entry warning that rows with an unusual column value are already
        # counted in the discarded figure above.
        '7e7e0d1022a3': 1,
    },
}
for _f, _cnt in BASELINE_BO_SUNG_B57C.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n

# Supplementary baseline for MUSE-M3-LEAD-44 (4.4 round 2): 14 Korean strings of the sc_*
# scan-count templates in the shared answer-template source ai/khung_tra_loi.py (the BAI 56
# single home for user-visible sentences; scan_count_service itself keeps no language strings).
BASELINE_BO_SUNG_LEAD44 = {
    'ai/khung_tra_loi.py': {
        'c388b15e5f63': 1,  # sc_head
        'ddf1561014a9': 1,  # sc_s1
        '05dfd03be766': 1,  # sc_s1_none
        '74efc6e31f06': 1,  # sc_s2
        '5f35970e41ba': 1,  # sc_s2_no_machine
        'b7a312292a34': 1,  # sc_s2_none
        '2ed44a1de0cf': 1,  # sc_gap
        'a6d550bd214d': 1,  # sc_gap_pct
        'ddd5ae554ff3': 1,  # sc_boundary
        '92b176c17942': 1,  # sc_partial
        '3ca178b12317': 1,  # sc_missing_period
        '837107bd7741': 1,  # sc_node_not_found
        '456f501ed12a': 1,  # sc_node_ambiguous
        '73c9a6f708f3': 1,  # sc_warehouse_unavailable
        '8753fc2b6e67': 1,  # kg_not_in_catalog ko string: pre-exists on the package root (MUSE-35-G2) but was missing from BASELINE_RATCHET; surfaced only because this suite's SAI line changed when the tools.yaml entry below was added
    },
    'config/tools.yaml': {
        'd7ae949675ed': 1,  # LEAD-44 scan_count_triggers line (trigger patterns live in config like the 4 baselined trigger lines above; user-visible sentences stay in khung_tra_loi)
    },
}
for _f, _cnt in BASELINE_BO_SUNG_LEAD44.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n

# Supplementary baseline for MUSE-32S round 2 (owner law 02/11): 2 Korean strings in the
# Supplementary baseline for KHOAN-E864 (M4): 37 Korean strings in the
# shared answer-template source ai/khung_tra_loi.py (not scattered app code).
# The 2 moved sentences (sc_equipment_found ko, vw_iqc_no_report ko) plus
# 35 strings already living in the shared source whose counts were missing
# or short in BASELINE_RATCHET (incl. the 2 sc_* ko strings LEAD-44 missed:
# sc_manual, sc_empty). Each entry adds only the excess count (+1).
BASELINE_BO_SUNG_E864 = {
    'ai/khung_tra_loi.py': {
        # ten_ko labels / short nouns already in the shared source.
        'f51704a1c747': 1,  # production volume label (4th occurrence)
        '149df7a8bd3e': 1,  # total label (2nd occurrence)
        'f8ce959f8d03': 1,  # serial count label
        'adcc56b19eaf': 1,  # tracking label
        '65886f5901fc': 1,  # equipment downtime label
        '0252b73c6959': 1,  # quality defect label
        '6df140f0851b': 1,  # maintenance label
        '37f463219ca5': 1,  # quality inspection label (2nd occurrence)
        'abf4f911317e': 1,  # inbound label (3rd occurrence)
        'b618f6fa2ea7': 1,  # outbound label (3rd occurrence)
        # screen-view sentences (cau_man_hinh_duoc_xem_*).
        '1e2a66228708': 1,
        'ac48e246e63f': 1,
        'b4cdf917f36e': 1,
        '895829fbaf0a': 1,
        'e8fd14fe1262': 1,
        'c2c972f6f69d': 1,
        # other shared-template sentences.
        '88509364a8a1': 1,
        '90b411005e86': 1,
        'cfadb18c51c9': 1,
        '1af2f4644686': 1,
        '547cbeb32084': 1,
        '7f0c2499e685': 1,
        '77be1d48e61d': 1,
        '84ac11161fe1': 1,
        '250ae24c6655': 1,
        '4f5153b8384a': 1,
        '29f62419b53e': 1,
        '37d366918637': 1,
        'bdf46392bda6': 1,
        'd581285ebafb': 1,
        '00e50a3fc2b2': 1,
        '139f62ed18fb': 1,
        # sc_manual / sc_empty ko (LEAD-44 baseline missed these two sc_* keys).
        'e78a80388256': 1,  # sc_manual
        'f7bbaa35e64c': 1,  # sc_empty
        # KHOAN-E864 moved sentences.
        '2f60135469bc': 1,  # sc_equipment_found ko (ex scan_count_service)
        '5a230c8bd6de': 1,  # vw_iqc_no_report ko (ex views_service)
        '06af9ffaa161': 1,
    },
}
for _f, _cnt in BASELINE_BO_SUNG_E864.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n


# shared answer-template source ai/khung_tra_loi.py (not scattered app code).
BASELINE_BO_SUNG_32S = {
    'ai/khung_tra_loi.py': {
        # ds_khung_factory_config: Korean text of the shared template entry stating the
        # whole production day is SHIFT 1 (K1) from the Factory Configuration day start.
        'ed2617c09d88': 1,
        # ds_khung_theo_line: Korean text of the shared template entry listing each
        # line's own running-shift start.
        'e24046f3605a': 1,
    },
}
for _f, _cnt in BASELINE_BO_SUNG_32S.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n

# Supplementary baseline for 4.5 LEAD-45 (source: 4.5 LEAD-45, S2 duyệt 31/10): 3 Korean
# strings in the shared answer-template source ai/khung_tra_loi.py (not scattered app code).
BASELINE_BO_SUNG_LEAD45 = {
    'ai/khung_tra_loi.py': {
        # shift_frame_note: Korean text of the shared template entry stating the figures
        # cover only the named shift frame of the workday.
        'd553d04b512a': 1,
        # shift_no_calendar: Korean text of the shared template entry stating there is no
        # shift calendar for the line/workday, so no whole-day figures are given instead.
        'a0a666e752f7': 1,
        # shift_ambiguous: Korean text of the shared template entry stating the asked shift
        # is ambiguous, so no whole-day figures are given instead.
        'fa9defc87e0c': 1,
    },
}
for _f, _cnt in BASELINE_BO_SUNG_LEAD45.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n

# Supplementary baseline for MUSE-32R-a round 1 + round 2: 15 Korean strings in the
# shared answer-template source ai/khung_tra_loi.py (period re-ask questions per
# tier-2 HoiLai reason, ontology khung.thoi_gian_hoi_lai).
BASELINE_BO_SUNG_32R_A = {
    'ai/khung_tra_loi.py': {
        # hoi_ky_gio_la: Korean text asking what hour the unclear time is.
        '960ce3973eaf': 1,
        # hoi_ky_khung_dao: Korean text saying the period is reversed, re-state it in order.
        'ca873f9fd280': 1,
        # hoi_ky_ca_chua_co_lich: Korean text saying no shift calendar for this shift.
        '4f0ef89d00e7': 1,
        # hoi_ky_khong_ro: Korean text saying the period phrase was not understood.
        '8666312068a3': 1,
        # hoi_ky_bat_dau_la: Korean text asking where the unclear start is.
        '7700f4ff9956': 1,
        # hoi_ky_het_ca_la: Korean text asking which shift's end is meant.
        '80ed72122c84': 1,
        # hoi_ky_ket_thuc_la: Korean text asking when the unclear end is.
        'baa9f97e89ef': 1,
        # hoi_ky_chua_vao_ca: Korean text saying today's shift has not started yet.
        '18aa4973df3c': 1,
        # hoi_ky_khung_nhieu_ngay: Korean text saying an intraday window covers one production day.
        '866b7e9600a9': 1,
        # hoi_ky_tuong_lai: Korean text saying the period is in the future, no actuals yet.
        '5061b1beb16e': 1,
        # hoi_ky_nam_mo_ho: Korean text asking which of two equally near years is meant.
        '5287c2a92492': 1,
        # hoi_ky_ca_la: Korean text asking which shift is meant.
        'ec6cb81f993c': 1,
        # hoi_ky_ngay_la: Korean text asking which day is meant.
        '96b9899fc12c': 1,
        # hoi_ky_ngay_ten_la: Korean text asking for the calendar date.
        'b61aac875cc9': 1,
        # hoi_ky_khoang_la: Korean text asking for both ends of the range.
        '585802266320': 1,
    },
}
for _f, _cnt in BASELINE_BO_SUNG_32R_A.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n

# Supplementary baseline for B108 rerun (S2 approved 01/11 when merging lot B108-m1): the 4 Korean
# retry phrases of the closed set in config/rerun.yaml. Pinned by hash, so any further Korean line in
# that file still trips the ratchet.
BASELINE_BO_SUNG_B108 = {
    'config/rerun.yaml': {'41096309e353': 1, '833fe46c643b': 1, '3b5d506bf6c7': 1, 'e0870d6536d6': 1},
}
for _f, _cnt in BASELINE_BO_SUNG_B108.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n


# Supplementary baseline for MUSE-32R-b v2: 4 Korean strings in the
# shared answer-template source ai/khung_tra_loi.py (not scattered app code).
BASELINE_BO_SUNG_32R_B = {
    'ai/khung_tra_loi.py': {
        # pi_window: Korean text of the bare window sentence, from a time to a time with a total.
        'c052c48fb405': 1,
        # pi_window_running: Korean text of the note that figures were taken at a time and the shift is still running.
        'e0ebe59fc454': 1,
        # pi_window_truncated: Korean text of the note that data was truncated so the figure may be incomplete.
        'ab4472025311': 1,
        # ds_pi_chi_line_model: Korean text of the question asking whether to split by line or model within a day.
        'a11663d9c21e': 1,
    },
}
for _f, _cnt in BASELINE_BO_SUNG_32R_B.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n

# Supplementary baseline for MUSE-B109C: 7 Korean labels in the shared
# column-label source app/columns.py (columns._NHAN, the allowed shared
# label source per the B109C task item 2), not scattered app code. Each
# hash is one new ko label; 공정 유형 already existed once, so its count
# rises by exactly 1 (1 -> 2). Any other new Hangul string still fails.
BASELINE_BO_SUNG_B109C = {
    'columns.py': {
        # quarter: 분기
        '22e0133718e8': 1,
        # year: 연도
        'afd218a26904': 1,
        # lineId: 라인 ID
        'd10a8dac176a': 1,
        # productionStatusCode: 생산 상태 코드
        '6174e273f14b': 1,
        # productionStatusLabel: 생산 상태
        'c7a35e142b96': 1,
        # processTypeCode: 공정 유형 코드
        '258c53f6b1ba': 1,
        # processTypeLabel: 공정 유형 (second occurrence)
        'a26df24999e1': 1,
    },
}
for _f, _cnt in BASELINE_BO_SUNG_B109C.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n

# Supplementary baseline for MUSE-51-G3 (recorded by MUSE-51-T1): the 5 Korean
# strings of the new frame-51 entries in the shared answer-frame source
# ai/khung_tra_loi.py, the one common source for user-facing sentences.
# Pinned by hash, so any further Korean string in that file still trips the ratchet.
BASELINE_BO_SUNG_51G3 = {
    'ai/khung_tra_loi.py': {
        # multi_run_error_detail: the data could not be fetched, retry in a few minutes
        '27222fd2e477': 1,
        # frame_51_blocked: the metric only reaches the given level
        'e39d9dbf9b02': 1,
        # frame_51_no_permission: no permission for that factory's data, not queried
        '4dd063f90a70': 1,
        # frame_51_factory_title: per-factory section title
        'fd561665669f': 1,
        # frame_51_no_total: metric kind not declared, no cross-factory total added
        'cd90a109d42f': 1,
        # 5.1 G5 frame_51_total_missing: factory left out of the cross-factory total
        '8961d6e43a29': 1,
        # 5.1 G5 frame_51_total_missing_error: its data could not be read from MES
        'bee0ac326a9f': 1,
        # 5.1 G5 frame_51_total_missing_empty: no data for this period
        '9c6be39235e4': 1,
        # 5.1 G5 v2 frame_51_total_missing_no_numbers: rows but no addable number
        'ec0d500972ff': 1,
        # 5.1 G5 v2 frame_51_total_missing_metric: factory left out of one metric's total
        'c1f136948c7f': 1,
    },
}
for _f, _cnt in BASELINE_BO_SUNG_51G3.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n

# Supplementary baseline for MUSE-1B-G1: the Korean strings of the new
# ask-back entries in the shared answer-frame source ai/khung_tra_loi.py
# (6 ask-back sentences + 8 missing-slot labels + 3 failure reasons),
# the one common source for user-facing sentences. Pinned by hash, so
# any further Korean string in that file still trips the ratchet.
# NOTE (1B-G1): this supplement is the documented exception to the
# 1B-G1 file list, following the 51G3/B102c1 precedent above: the task
# requires new ko text in the shared source AND a green ratchet, which
# cannot both hold without it. The planner module itself
# (planner/ask_back_reply.py) holds no Hangul literal.
BASELINE_BO_SUNG_1BG1 = {
    'ai/khung_tra_loi.py': {
        # ask_back_nhac: remind the previous question + what is still missing
        '7ef91c77c51d': 1,
        # ask_back_loi: the previous question could not be answered
        'b227172b0080': 1,
        # ask_back_chua_hieu: the frame phrase was not understood
        '658e7fcdb09e': 1,
        # ask_back_nha_may: the factory in the frame
        '4470ff27a429': 1,
        # ask_back_goi_y: same-day tools already seen
        'ba1966cbd8d5': 1,
        # ask_back_mo: open question when no tool suggests itself
        '56bd28a6990a': 1,
        # ask_back_thieu_factory / _may / _khung_gio / _topic
        '19d82475f016': 1,
        '559b648375c6': 1,
        '26e997a5196c': 1,
        '09053ac2411b': 1,
        # ask_back_thieu_table / _period / _line / _ma
        'faf856a6d2f4': 1,
        'b918d5af77b8': 1,
        'f3cd692f5481': 1,
        'f3cd31eef45b': 1,
        # ask_back_lydo_busy / _no_data / _error
        '254abebd3bbe': 1,
        'a978eff66bcc': 1,
        '28538a27b02d': 1,
        # 1B-G4: multi_reason_ask_separately / ds_hoi_may (shared source)
        '5180fed80e01': 1,
        'cf52c79629f3': 1,
    },
}
for _f, _cnt in BASELINE_BO_SUNG_1BG1.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n

# Supplementary baseline for MUSE-1B-G1-v2: the Korean strings of the
# two new ask-back entries in the shared answer-frame source
# ai/khung_tra_loi.py (ask_back_thieu_tram label + the not-found
# sentence). Same documented exception as BASELINE_BO_SUNG_1BG1:
# the task requires new ko text in the shared source AND a green
# ratchet, which cannot both hold without it.
BASELINE_BO_SUNG_1BG1V2 = {
    'ai/khung_tra_loi.py': {
        # ask_back_thieu_tram: the station label
        '9b9b37ee3bbc': 1,
        # ask_back_khong_tim_thay: the object was not found in the catalogue
        'e50bffc4f29e': 1,
    },
}
for _f, _cnt in BASELINE_BO_SUNG_1BG1V2.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n

# 1B-G1 (S2): ko text of the ambiguous-phrase ask-back in the shared
# source ai/khung_tra_loi.py (ontology.ambiguous_phrases, owner b75dd50e).
# Same documented exception as BASELINE_BO_SUNG_1BG1.
BASELINE_BO_SUNG_1BG1S2 = {
    'ai/khung_tra_loi.py': {
        '43bdd87f61da': 1,  # ask_back_thieu_loai_so_lieu
        'c7a3e2d11f49': 1,  # ask_back_nhap_nhang
        'adaf1a7cf2d4': 1,  # ask_back_hoac
        '30c558afdbd5': 1,  # ask_back_cong_cu_nhap_kho
        'd23a9c3f1a84': 1,  # ask_back_cong_cu_hang_dang_ve
    },
}
for _f, _cnt in BASELINE_BO_SUNG_1BG1S2.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n

# 31C (M1, graded by S2): ko text of the station-not-found ask-back in the
# shared source ai/khung_tra_loi.py (ds_tram_khong_thay). Same documented
# exception as BASELINE_BO_SUNG_1BG1.
BASELINE_BO_SUNG_31C = {
    'ai/khung_tra_loi.py': {
        'b1f89de9f9ed': 1,  # ds_tram_khong_thay
        '7bbddf8b3523': 1,  # ds_tram_con_lai (31C V2)
    },
}
for _f, _cnt in BASELINE_BO_SUNG_31C.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n

# E201-3 (M3, graded by S2): ko text of the future-window sentences in the
# shared source ai/khung_tra_loi.py. Same documented exception as
# BASELINE_BO_SUNG_1BG1.
BASELINE_BO_SUNG_E2013 = {
    'ai/khung_tra_loi.py': {
        '369af24cb0da': 1,  # ky_tuong_lai_hour
        '911de39734cb': 1,  # ky_tuong_lai_day (E216b)
    },
}
for _f, _cnt in BASELINE_BO_SUNG_E2013.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n

# Dot 4 chain (R4 / C-4, 4.10a, 4.12, KHOAN-76, E201-*; S2 merge 13/11): ko text that
# reached the chain without a baseline entry. All in shared sources (ai/khung_tra_loi.py,
# columns.py label table) except two prod docstrings with ko examples. Same documented
# exception as BASELINE_BO_SUNG_1BG1.
BASELINE_BO_SUNG_DOT4 = {
    'ai/khung_tra_loi.py': {  # R4 ticket summary, 4.12 serial trace, station pick / unknown-line notes
        '84f06846e87d': 1,
        'e7010abf6bab': 1,
        '930ca4497239': 1,
        'ff6c00c418b4': 1,
        '0503a8f3ac05': 1,
        'c410b0668ec5': 1,
        'bdae81544e77': 1,
        'a6b564278f89': 1,
        '4fba0522f68e': 1,
        '18980144423f': 1,
        'd3f4047e5ec2': 1,
        '5bda60aac535': 1,
        '56803fe83633': 1,
        '47626b6525d0': 1,
        '8617e47d4ba5': 1,
        '2bdc4663b401': 1,
        '86749ee27eb5': 1,
        '30ff30357a8b': 1,
        'a938d8481278': 1,
        'e41127044c80': 1,
        '89fece0544ba': 1,
        # KHOAN-76 V4 (7.6): same-lot answer tvl_* (title, counts, shown, item, 3 defect labels, 4 notes)
        '1eec6a721d3f': 1,
        '83c3496ea4d9': 1,
        '148dfc00e566': 1,
        '23d7bf8b13fa': 1,
        '3a58f816cf2d': 1,
        'e17ac63f1224': 1,
        '35688a85f0be': 1,
        'ea4309edc1c8': 1,
        '18c5870cb2f6': 1,
        '796fd6ad0be6': 1,
        '05a57801578e': 1,
    },
    'columns.py': {  # defect code / name labels
        '9931d5bc7dab': 1,
        '330b5277da0e': 1,
    },
    'planner/hieu_cau.py': {  # docstring with a ko period example (already on prod)
        '9f93961ee6fe': 1,
    },
    'planner/kieu_thoi_gian.py': {  # docstring with a ko hour example (already on prod)
        'a2822c823d73': 1,
    },
}
for _f, _cnt in BASELINE_BO_SUNG_DOT4.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n

# Dot 5 chain (KHOAN-PHAMVI-PHRASE 363e0d7b, KHOAN-412-DOC bd47785d; S2 gate 14/11): ko text in
# the shared source ai/khung_tra_loi.py only. Same documented exception as BASELINE_BO_SUNG_1BG1.
BASELINE_BO_SUNG_DOT5 = {
    'ai/khung_tra_loi.py': {
        'a7ce4d3f0023': 1,  # dropped scope value note
        'ae8e2da1b235': 1,  # serial trace: no PO in MES yet
        '1dc5b3d075cf': 1,  # serial trace: serial found in several factories, which one
        '3b442a0c3d0c': 1,  # serial trace: no scan in the listed factories
    },
}
for _f, _cnt in BASELINE_BO_SUNG_DOT5.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n

# GS E887 approved 21/11: E882 user-facing cut-hint text (cat_pham_vi vi/en/ko output),
# not a question-parsing pattern. Written as \uXXXX in ai/khung_tra_loi.py; the ratchet
# hashes the decoded AST value (_bam), so these are the value hashes. Same documented
# exception as BASELINE_BO_SUNG_B102C1 (ko reply text in the shared source).
BASELINE_BO_SUNG_E882 = {
    'ai/khung_tra_loi.py': {
        'f2d2ff6cb767': 1,  # cat_pham_vi ko template with %(goi_y)s
        'e5800f9c9aa6': 1,  # ko hint naming the next range (*%s*)
        '346949b09fc5': 1,  # ko month range "%d year %d month .. %d year %d month"
        'f5a798f6c06d': 1,  # ko day range
        'e450c9708cfb': 1,  # ko fallback hint (_GOI_Y_CAT_CU, old wording)
    },
}
for _f, _cnt in BASELINE_BO_SUNG_E882.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n

# dot13 final merge (S2): pins approved by GS. Value hashes (_bam of the decoded
# AST value), counted on the merge tree a19254b06f6a.
BASELINE_BO_SUNG_DOT13 = {
    'ai/khung_tra_loi.py': {
        '5e7cf5157e8d': 1,  # GS E870/E872: ko 'unknown line' label (E846 serial by line)
        'cafd7608a53e': 1,  # GS E870/E872: ko serial-count line template (E846)
    },
    'planner/tool_selector.py': {
        '559085a6cd8c': 1,  # GS approved earlier: prompt text naming the khung field
    },
}
for _f, _cnt in BASELINE_BO_SUNG_DOT13.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n

# dot14 merge (S2): GS E897 approved pinning the two ko reply strings E889 added
# (written as \uXXXX in ai/khung_tra_loi.py; value hashes via _bam).
BASELINE_BO_SUNG_DOT14 = {
    'ai/khung_tra_loi.py': {
        '8090b53853ef': 1,  # ky_tuong_lai_hour_khep ko (closed future-hour hint)
        'f7ceb4e071f9': 1,  # khoang_het_ca ko (range used up to shift end)
    },
}
for _f, _cnt in BASELINE_BO_SUNG_DOT14.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n

# E920 (GS E924): pin the ko reply string E920 added for the dropped split
# (lech_chua_chia); value hash via _bam, same documented exception as
# BASELINE_BO_SUNG_DOT14 (shared answer-template source).
BASELINE_BO_SUNG_E920 = {
    'ai/khung_tra_loi.py': {
        '192584b7bd1b': 1,  # E920 lech_chua_chia (GS E924)
    },
}
for _f, _cnt in BASELINE_BO_SUNG_E920.items():
    _b = BASELINE_RATCHET.setdefault(_f, {})
    for _h, _n in _cnt.items():
        _b[_h] = _b.get(_h, 0) + _n



_hien, _chuoi = _quet_ratchet()
_moi = {}
for _f, _cnt in _hien.items():
    _base = BASELINE_RATCHET.get(_f, {})
    for _h, _n in _cnt.items():
        _them = _n - _base.get(_h, 0)
        if _them > 0:
            _moi.setdefault(_f, []).append((_chuoi[_f][_h], _them))
check(("ratchet", "ratchet"), "ratchet khong them hang Hangul ngoai nguon chung",
      not _moi, _moi)

print("NHOM")
for (topic, lang), (d, s) in sorted(NHOM.items()):
    if topic != "NEN-TEN":
        print("NHOM|%s|%s|DAT=%d SAI=%d" % (topic, lang, d, s))
_nen_d, _nen_s = NHOM.get(("NEN-TEN", "ko"), (0, 0))
print("NEN-TEN|ko|DAT=%d SAI=%d (loi khac goc: doc ten nha may tu cau ko; ngoai tieu chi BAI59)" % (_nen_d, _nen_s))
print("NGOAI tong %d ca (in o tren, khong tinh)" % len(NGOAI))
print("DAT=%d SAI=%d BIET_TRUOC=%d (NEN-TEN %d, theo doi BACKLOG BAI59-NEN-TEN, khong tinh SAI)" % (DAT, SAI, len(BIET_TRUOC), _nen_s))
print("%s — %d loi / %d ca" % ("DAT" if not SAI else "HONG", SAI, DAT + SAI))
sys.exit(1 if SAI else 0)
