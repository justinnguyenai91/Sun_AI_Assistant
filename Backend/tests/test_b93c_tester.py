# -*- coding: utf-8 -*-
"""B93c tester (S1T, doc lap voi test_b93c.py cua S3) — BAI 46: MES tra 200 nhung than khong doc duoc + che log MES.

Gateway that (cache, single-flight, CachedResponse, retry): chi thay httpx.AsyncClient bang httpx.MockTransport. /analyze
chay that qua TestClient. 0 Groq, 0 MES, 0 DB. Log bat o muc DEBUG, tach theo tung ca.

Cua: san luong (sl), OEE (oee), dung may (dung), loi chat luong (loi), nhap kho (nhap), xuat kho (xuat).
Ca kiem:
  H. 200 + than hong (html / JSON cut / rong / text) x 6 cua x vi/en/ko: HTTP 200, error mes_du_lieu_hong, cau than thien
     dung ngon ngu, khong so, khong traceback, luu tin assistant = cau tra loi.
  K. Khong cache than hong: lan 1 HTML -> lan 2 (MES binh thuong lai) phai goi lai MES va tra so.
  J. 200 JSON hop le: (http, error, chat_text, count) y het ban 16eff9e (git archive vao mkdtemp) x 6 cua x vi/en/ko.
  L. Log moi muc (DEBUG..ERROR): 404 / 503 / html / ok, base URL co token trong query, than MES lap lai token -> log
     khong co token (nguoi hoi, dich vu, query), khong query string, khong than MES, khong gia tri tham so.
  P. Trang 2 hong (trang 1 JSON totalPages=2, trang 2 HTML): GHI hanh vi tung cua (khong chot chinh sach) + nhan xet.
  D. >= 5 dot bien trong ban sao mkdtemp: moi dot bien phai lam do it nhat mot ca hanh vi (H/K/L).

Chay (tu Backend): ../.venv/bin/python tests/test_b93c_tester.py
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
SELF = os.path.abspath(__file__)
GOC = os.environ.get("B93CT_GOC", "16eff9e")
sys.path.insert(0, HERE)
from _khung_chung import bo_khung  # noqa: E402
from _khung_chung import drop_new_info_lines  # noqa: E402  B10 phan B V2 (DEM5-V2): dong ℹ️ moi (quet ngoai ky, lenh thieu KH, dung khong HL)

SVC = "TOK-SVC-b93ct-dich-vu-bi-mat"
TOK = "TOK-USER-b93ct-nguoi-hoi-bi-mat"
QTOK = "QTOKb93ctBiMatTrongQuery7a6b5c"
BODY_MARK = "BODYMARK-b93ct-than-mes"  # chuoi chi co trong THAN MES (ca hong lan ca ok) -> khong duoc vao log

CAU = {
    "sl": {"vi": "sản lượng TMS tháng 9/2026", "en": "show the production output at TMS for September 2026",
           "ko": "TMS 2026년 9월 생산량 보여줘"},
    "oee": {"vi": "OEE TMS tháng 9/2026", "en": "show OEE at TMS for September 2026",
            "ko": "TMS 2026년 9월 OEE 보여줘"},
    "dung": {"vi": "loss time theo máy TMS tháng 9/2026", "en": "show machine loss time at TMS for September 2026",
             "ko": "TMS 2026년 9월 설비별 loss time 보여줘"},
    "loi": {"vi": "tỷ lệ lỗi theo công đoạn TMS tháng 9/2026",
            "en": "show the defect rate by process at TMS for September 2026",
            "ko": "TMS 2026년 9월 공정별 불량률 보여줘"},
    "nhap": {"vi": "nhập kho mua hàng TMS tháng 9/2026",
             "en": "show the purchase goods receipt at TMS in September 2026",
             "ko": "TMS 2026년 9월 goods receipt 보여줘"},
    "xuat": {"vi": "xuất kho TMS tháng 9/2026",
             "en": "show the goods issue at TMS for September 2026",
             "ko": "TMS 2026년 9월 goods issue 보여줘"},
}
CUA = tuple(CAU)
# Pin case for hard rule 6 (ask back when a required fact is missing): a question naming the
# factory but no time anchor must be asked the period back and must not call MES at all.
# Deliberately added AFTER CUA is frozen: it runs only the single "hoiky" turn appended in
# danh_sach_ca, not the whole broken-MES matrix.
CAU["slhk"] = {"vi": "sản lượng TMS"}
LOC = ("vi", "en", "ko")
HONG = ("html", "cut", "rong", "text")


def danh_sach_ca():
    """(ten, cua, loc, kich_ban, che_do). kich_ban: list luot MES (mot luot / mot request /analyze)."""
    ca = []
    for c in CUA:
        for loc in LOC:
            for k in HONG:
                ca.append(("%s_%s_%s" % (k, c, loc), c, loc, [k], ""))
            ca.append(("ok_%s_%s" % (c, loc), c, loc, ["ok"], ""))
        ca.append(("cache_%s" % c, c, "vi", ["html", "ok"], ""))
        ca.append(("p2html_%s" % c, c, "vi", ["p2html"], ""))
        # che do "tokurl": base URL co token trong query (do log)
        for k in ("h404", "h503", "html", "ok"):
            ca.append(("log_%s_%s" % (k, c), c, "vi", [k], "tokurl"))
    # V5 dataset (a) for the defect door: scenario "ok0" serves zero rows on the
    # process-defect endpoint while every other endpoint keeps its normal rows, so both
    # trees must answer that there are no defects (count 0).
    for loc in LOC:
        ca.append(("ok_loi0_%s" % loc, "loi", loc, ["ok0"], ""))
    ca.append(("hoiky_sl_vi", "slhk", "vi", ["ok"], ""))
    return ca


# =====================================================================================================  PROBE
def probe(backend, chon, che_do):
    import logging
    for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
            "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "EXTERNAL_API_PREFIX", "TRA_KHO_CHAT",
            "HIEU_CAU_KHUNG"]:
        os.environ.pop(_k, None)
    base_a = "http://mes-a.invalid"
    if che_do == "tokurl":
        base_a = "http://mes-a.invalid/gw?access_token=%s&x=" % QTOK
    os.environ.update({
        "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
        "MES_FACTORY_BASE_URLS": json.dumps({"TMS": base_a, "FAC01": base_a, "DJVN": "http://mes-b.invalid",
                                             "DJVN1": "http://mes-b.invalid"}),
        "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC,
        "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
        "API_KEYS": "khoa-api-sun-b93ct", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
        "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
        "DATABASE_URL": "postgresql://b93ct:x@127.0.0.1:1/khong_co",
    })
    sys.path.insert(0, backend)
    # 1B gate F (same migration as test_b93_tester / _b93c_hanh_vi): the current tree has one
    # brain - every data question is understood by the single tool_select call, faked below with
    # a per-question plan. The pinned old tree (16eff9e) has no turn_record.py and keeps the
    # legacy path, so the selector stays off there.
    ONE_BRAIN = os.path.exists(os.path.join(backend, "app", "planner", "turn_record.py"))
    if not ONE_BRAIN:
        os.environ["TOOL_SCHEMA_ENABLED"] = "false"
    import _fake_selector as fs
    import _mig_plan as mp
    import asyncio
    import httpx
    from fastapi.testclient import TestClient

    # Fixed clock shared with the product (gio_vn), applied on both sides (current tree and the pinned
    # commit): September 2026 stays "last month" whatever the real run date is, so the frame line (with
    # its Hangul period label for ko) is the same as when the pin was taken.
    import datetime as _dt
    from app.dw import gio_vn as _gio_vn
    _fixed_now = _dt.datetime(2026, 10, 31, 10, 0, tzinfo=_gio_vn.VN)
    _orig_bay_gio = _gio_vn.bay_gio
    _gio_vn.bay_gio = lambda now=None: _orig_bay_gio(now if now is not None else _fixed_now)

    from app.adapters import mes_gateway, oee_service, mes_api_adapter
    from app import app as appmod
    from app import history
    from app.ai import groq_keys, llm_router, synthesis
    try:
        from app.adapters import supply_service
    except Exception:  # noqa: BLE001
        supply_service = None
    try:
        from app.adapters import wh_service
    except Exception:  # noqa: BLE001
        wh_service = None

    class _AsyncioNhanh:
        """Retry ngu 1-2-4 s: thay sleep bang 0 s (chi trong module gateway / adapter)."""

        def __getattr__(self, name):
            return getattr(asyncio, name)

        async def sleep(self, *_a, **_k):
            return None

    mes_gateway.asyncio = _AsyncioNhanh()
    mes_api_adapter.asyncio = _AsyncioNhanh()

    LUOT = [None]
    GOI = []

    def _rows():
        return [{"grDate": "2026-09-0%d" % (i + 1), "giDate": "2026-09-0%d" % (i + 1), "workDate": "2026-09-0%d" % (i + 1),
                 "lineCode": "L%d" % (i + 1), "lineName": "Line %d" % (i + 1),
                 "machineCode": "M%d" % i, "machineName": "May %d" % i, "processCode": "P%d" % i,
                 "processName": "Cong doan %d" % i, "planQty": 100 * (i + 1),
                 "actualQty": 90 * (i + 1), "defectQty": i + 1, "qty": 10 * (i + 1), "quantity": 10 * (i + 1),
                 "grQty": 10 * (i + 1), "giQty": 5 * (i + 1), "lossTime": 30 * (i + 1),
                 "remark": BODY_MARK,
                 "material": {"code": "MAT-%d" % i, "name": "Vat tu %d" % i},
                 "supplier": {"code": "SUP-%d" % i, "name": "NCC %d" % i}} for i in range(3)]

    def _defect_rows():
        # Real shape of /process-defect/search-v2 rows, taken from fixtures already in this
        # repo: Backend/tests/test_check_api.py:442 (defect_row) and
        # Backend/tests/test_b53e1_chi_so_nhat.py:620 (_pd). The outer pk / factoryPk are
        # null and the defect record is nested under processDefect (pk.id, defectQty,
        # defectDate, registerType, defectSymptomDetail, workStation.process.line).
        # Dataset (b): three real defect rows, processes P0/P1/P2, defectQty 1/2/3.
        return [{"pk": None, "factoryPk": None,
                 "processDefect": {"pk": {"id": i + 1}, "factoryPk": "TMS-%d" % (i + 1),
                                   "defectDate": "2026-09-0%d" % (i + 1), "defectQty": i + 1,
                                   "registerType": {"code": "D062001"},
                                   "defectSymptomDetail": {"code": "S%d" % (i + 1)},
                                   "workStation": {"code": "WS%d" % i,
                                                   "process": {"code": "P%d" % i,
                                                               "line": {"code": "L%d" % (i + 1)}}}}} for i in range(3)]

    def _rows_for(path):
        # Per-endpoint fixture: only the process-defect search-v2 endpoint serves the
        # nested real shape; every other endpoint keeps the flat _rows() as before.
        if "process-defect/search-v2" in path:
            return _defect_rows()
        return _rows()

    HTML = ("<html><head><title>502 Bad Gateway</title></head><body>%s upstream %s Authorization: Bearer %s "
            "?token=%s svc=%s</body></html>")

    def _handler(req):
        GOI.append(req.url.path)
        luot = LUOT[0]
        # so trang: lon nhat cua page / pageNumber o query va (POST) than JSON
        nguon = [dict(req.url.params)]
        if req.method == "POST":
            try:
                nguon.append(json.loads(req.content or b"{}") or {})
            except Exception:  # noqa: BLE001
                pass
        page = 0
        for n in nguon:
            for kk in ("page", "pageNumber"):
                try:
                    page = max(page, int(n.get(kk) or 0))
                except (TypeError, ValueError, AttributeError):
                    pass
        if luot == "ok":
            return httpx.Response(200, json={"data": {"content": _rows_for(req.url.path), "totalPages": 1, "totalElements": 3}})
        if luot == "ok0":
            if "process-defect/search-v2" in req.url.path:
                return httpx.Response(200, json={"data": {"content": [], "totalPages": 1, "totalElements": 0}})
            return httpx.Response(200, json={"data": {"content": _rows_for(req.url.path), "totalPages": 1, "totalElements": 3}})
        if luot == "html":
            return httpx.Response(200, text=HTML % (BODY_MARK, req.url, TOK, QTOK, SVC),
                                  headers={"content-type": "text/html"})
        if luot == "cut":
            return httpx.Response(200, text='{"data": {"content": [{"lineCode": "L1", "remark": "%s", "qty": 1'
                                  % BODY_MARK)
        if luot == "rong":
            return httpx.Response(200, text="")
        if luot == "text":
            return httpx.Response(200, text="Service temporarily unavailable %s %s" % (BODY_MARK, TOK),
                                  headers={"content-type": "text/plain"})
        if luot == "p2html":
            if page >= 1:
                return httpx.Response(200, text=HTML % (BODY_MARK, req.url, TOK, QTOK, SVC),
                                      headers={"content-type": "text/html"})
            return httpx.Response(200, json={"data": {"content": _rows_for(req.url.path), "totalPages": 2, "totalElements": 6}})
        m = re.match(r"h(\d+)$", luot or "")
        if m:
            return httpx.Response(int(m.group(1)), text="loi %s url=%s access_token=%s bearer %s %s" % (
                m.group(1), req.url, QTOK, TOK, BODY_MARK))
        return httpx.Response(200, json={"data": {"content": [], "totalPages": 1}})

    _goc_client = httpx.AsyncClient

    def _client_gia(*a, **kw):
        kw.pop("transport", None)
        return _goc_client(*a, transport=httpx.MockTransport(_handler), **kw)

    httpx.AsyncClient = _client_gia

    class _Ctx:
        def __init__(self):
            self.luu = []

        async def get_or_create_conversation(self, **kw):
            return None

        async def save_message(self, **kw):
            self.luu.append({"role": kw.get("role"), "content": kw.get("content")})

        async def get_context(self, session_id):
            return {}

        async def update_context(self, *a, **kw):
            return None

        async def merge_context_with_request(self, session_id, request):
            return request

        async def extract_and_save_context(self, *a, **kw):
            return None

    async def _cam(*a, **k):
        raise RuntimeError("b93ct: khong duoc goi Groq")

    async def _intent(query):
        return {"intent": "statistic", "source": "b93ct"}

    async def _rong(**kw):
        return None

    async def _pt(**kw):
        return "nhan xet gia"

    # The plan a correct LLM returns per question (verbatim frame substrings, same builders as
    # _b93c_hanh_vi): September 2026 named in each locale; the vi frame splits month / year (a
    # whole "thang 9/2026" string in thang_nguyen_van is misread by a pre-04/11 _parse_truong).
    # The no-period pin question gets a no-period plan, so the period gate still asks it back.
    _T9 = {"vi": fs.named("tháng 9/2026", month="tháng 9", year="2026"),
           "en": mp.named("September 2026"), "ko": mp.named("2026년 9월")}
    _PLANS = {}
    for _loc in LOC:
        _PLANS[CAU["sl"][_loc]] = mp.plan("san_luong", "TMS", _T9[_loc], nm="TMS")
        _PLANS[CAU["oee"][_loc]] = mp.plan("oee", "TMS", _T9[_loc], nm="TMS")
        _PLANS[CAU["dung"][_loc]] = mp.plan("dung_may", "TMS", _T9[_loc], gb="equipment", nm="TMS")
        _PLANS[CAU["loi"][_loc]] = mp.plan("loi", "TMS", _T9[_loc], nm="TMS", cs=["defect_percent"])
        _PLANS[CAU["xuat"][_loc]] = mp.plan("xuat_kho", "TMS", _T9[_loc], nm="TMS")
    _PLANS[CAU["nhap"]["vi"]] = mp.plan("nhap_kho", "TMS", _T9["vi"], nm="TMS",
                                         pham_vi={"loai_nhap": {"gia_tri": "mua", "nguyen_van": "mua hàng"}})
    _PLANS[CAU["nhap"]["en"]] = mp.plan("nhap_kho", "TMS", _T9["en"], nm="TMS",
                                         pham_vi={"loai_nhap": {"gia_tri": "mua", "nguyen_van": "purchase"}})
    _PLANS[CAU["nhap"]["ko"]] = mp.plan("nhap_kho", "TMS", _T9["ko"], nm="TMS")
    _PLANS[CAU["slhk"]["vi"]] = mp.plan("san_luong", "TMS", None, nm="TMS")

    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = _cam
    if ONE_BRAIN:
        fs.install(lambda q: _PLANS.get(q))
    appmod.intent_parser.parse = _intent
    synthesis.generate_analysis = _pt
    ctxm = _Ctx()
    appmod.context_manager = ctxm
    history.record_exchange = _rong
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"

    # Log tach theo ca, muc DEBUG, kem traceback (exc_info) — nhu mot handler that cua prod
    class _Bat(logging.Handler):
        def __init__(self):
            super().__init__(logging.DEBUG)
            self.buf = []
            self.setFormatter(logging.Formatter("%(levelname)s:%(name)s:%(message)s"))

        def emit(self, record):
            try:
                self.buf.append(self.format(record))
            except Exception as e:  # noqa: BLE001
                self.buf.append("LOI_FORMAT:%s:%s" % (record.name, type(e).__name__))

    bat = _Bat()
    root = logging.getLogger()
    root.handlers[:] = [bat]
    root.setLevel(logging.DEBUG)
    for _n in ("httpx", "httpcore", "asyncio", "multipart", "urllib3", "charset_normalizer"):
        logging.getLogger(_n).setLevel(logging.WARNING)

    def _xoa():
        mes_gateway._mem_cache.clear()
        mes_gateway._flight_locks.clear()
        mes_gateway._semaphore = None
        oee_service._service = None
        if wh_service is not None and hasattr(wh_service, "_service"):
            wh_service._service = None
        if supply_service is not None:
            if hasattr(supply_service, "_service"):
                supply_service._service = None
            try:
                supply_service._token_cache.clear()
            except Exception:  # noqa: BLE001
                pass

    client = TestClient(appmod.app, raise_server_exceptions=False)
    key = os.environ["API_KEYS"]
    kq = {}
    for ten, cua, loc, kich_ban, cd in danh_sach_ca():
        if cd != che_do or (chon and ten not in chon):
            continue
        _xoa()
        luot_kq = []
        for i, luot in enumerate(kich_ban):
            GOI.clear()
            ctxm.luu.clear()
            bat.buf.clear()
            LUOT[0] = luot
            ctx = {"locale": loc, "factoryCode": "TMS", "mesToken": TOK}
            try:
                r = goi_analyze(client, "/analyze", json={"input": CAU[cua][loc], "context": ctx,
                                                  "session_id": "b93ct-%s-%d" % (ten, i)},
                                headers={"Authorization": "Bearer " + key})
                http, raw = r.status_code, r.text
            except Exception as e:  # noqa: BLE001
                http, raw = -1, "PROBE_EXC %s" % type(e).__name__
            try:
                b = json.loads(raw)
            except Exception:  # noqa: BLE001
                b = {}
            luot_kq.append({"http": http, "raw": raw, "error": b.get("error"), "chat_text": b.get("chat_text") or "",
                            "count": ((b.get("planner_result") or {}).get("count")), "goi": list(GOI),
                            "luu": [x["content"] for x in ctxm.luu if x.get("role") == "assistant"],
                            "log": "\n".join(bat.buf)})
        LUOT[0] = None
        kq[ten] = luot_kq
    httpx.AsyncClient = _goc_client
    return kq


def _chay_probe_main():
    import contextlib
    backend, che_do = sys.argv[2], sys.argv[3]
    chon = set(x for x in (sys.argv[4].split(",") if len(sys.argv) > 4 else []) if x)
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        out = probe(backend, chon, che_do)
    print(json.dumps({"kq": out}, ensure_ascii=False))


# =====================================================================================================  TEST
fails = total = 0
IM = [False]  # True: dem SAI nhung khong in (dung khi chay bo kiem tren ban dot bien)


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        if not IM[0]:
            print("SAI ", name, ("| %s" % (info,))[:600] if info != "" else "")


def chay(backend, che_do, chon=None):
    args = [sys.executable, SELF, "--probe", backend, che_do] + ([",".join(chon)] if chon else [])
    r = subprocess.run(args, cwd=backend, capture_output=True, text=True, timeout=1500)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        print("GHI CHU probe %s/%s loi: %s" % (backend, che_do, (r.stderr or "")[-1500:]))
        return {"kq": {}}


def chay_het(backend, chon=None):
    kq = {}
    for cd in ("", "tokurl"):
        ten_cd = [c[0] for c in danh_sach_ca() if c[4] == cd]
        if chon is not None:
            ten_cd = [t for t in ten_cd if t in chon]
            if not ten_cd:
                continue
        kq.update(chay(backend, cd, ten_cd if chon is not None else None).get("kq") or {})
    return kq


# Cau "khong doc duoc" (BAI 46) theo ngon ngu; cau cua ngon ngu khac khong duoc lan vao
CAU_HONG = {"vi": "không đọc được", "en": "could not be read", "ko": "읽을 수 없습니다"}
KHONG_DL = ("Chưa có dữ liệu", "chưa có dữ liệu", "No production data", "No OEE data", "Không có", "No defects",
            "No downtime", "no data", "No data", "데이터가 없")
NGOAI = {"vi": ("The MES", "MES가"), "en": ("MES đã", "MES가"), "ko": ("MES đã", "The MES")}
# Cua ma dong gia (_rows) du de ra so; OEE (can lich + san luong + dung may) va loi (schema process-defect) ra 0 dong
# voi dong gia -> chi kiem khong loi + y het ban goc, khong doi count > 0.
CO_SO = ("sl", "dung", "nhap", "xuat")
# V6 (C): the ONLY ok cases exempt from the old-tree (16eff9e) comparison below, matched by
# exact case name, never by prefix. Law: 16eff9e missed the nested processDefect.* rows of
# /process-defect/search-v2 (evidence item 1 in the V6 report: the fixture rows carry every
# defect field under processDefect.* with a null top-level pk/factoryPk, and S2 measured the
# old tree at count 0 with the no-defects sentence on those rows, and at count 1 on the empty
# ko dataset through its legacy path). These cases are pinned absolutely instead (count,
# no-defects sentence, frame head). Every other ok case keeps the old-vs-new comparison.
OLD_TREE_SKIP = ("ok_loi_vi", "ok_loi_en", "ok_loi0_ko")
TB = re.compile(r"Traceback|JSONDecodeError|MesKhongDocDuoc|HTTPStatusError")


def kiem_hong(ten, loc, v):
    """Ca H: 200 + than hong -> cau B93 'khong doc duoc'."""
    t = v["chat_text"]
    check("%s: HTTP 200 (duoc %s)" % (ten, v["http"]), v["http"] == 200, v["raw"][:200])
    check("%s: error mes_du_lieu_hong (duoc %s)" % (ten, v["error"]), v["error"] == "mes_du_lieu_hong", t[:160])
    check("%s: cau 'khong doc duoc' dung %s" % (ten, loc), CAU_HONG[loc] in t and not any(x in t for x in NGOAI[loc]),
          t[:200])
    check("%s: khong so trong cau" % ten, not re.search(r"\d", t), t[:200])
    check("%s: khong 'chua co du lieu'" % ten, not any(x in t for x in KHONG_DL), t[:200])
    check("%s: khong traceback / ten lop loi trong body" % ten, not TB.search(v["raw"]), v["raw"][:200])
    check("%s: khong lo token / than MES trong body" % ten,
          not any(x in v["raw"] for x in (TOK, SVC, QTOK, BODY_MARK, "<html")), v["raw"][:200])
    check("%s: luu tin assistant = cau tra loi" % ten, v["luu"] == [t], v["luu"])
    check("%s: co goi MES" % ten, len(v["goi"]) >= 1, v["goi"])
    check("%s: planner_result rong (khong bia so)" % ten, (v["count"] or 0) == 0, v["count"])


def kiem_log(ten, log, la_ok=False):
    """Ca L: log moi muc khong token / query / than / tham so."""
    dong = log.splitlines()
    check("%s: log co noi dung" % ten, len(dong) > 0)
    for nhan, x in (("token nguoi hoi", TOK), ("token dich vu", SVC), ("token trong query", QTOK),
                    ("than MES", BODY_MARK), ("than HTML", "Bad Gateway")):
        check("%s: log khong %s" % (ten, nhan), x not in log, [d[:220] for d in dong if x in d][:3])
    q = [d for d in dong if re.search(r"\?[\w%.-]+=|[?&](page|size|access_token|token)=", d)]
    check("%s: log khong query string" % ten, not q, [d[:220] for d in q][:3])
    p = [d for d in dong if re.search(r"'(page|size|fromDate|toDate|factoryCode)'\s*:", d)]
    check("%s: log khong dict tham so (gia tri)" % ten, not p, [d[:220] for d in p][:3])


def kiem(kq, goc_kq=None, ds=None):
    # V6 guard: widening OLD_TREE_SKIP by even one more case name must turn this check red.
    check("old-tree exception set is exactly (ok_loi_vi, ok_loi_en, ok_loi0_ko)",
          OLD_TREE_SKIP == ("ok_loi_vi", "ok_loi_en", "ok_loi0_ko"), OLD_TREE_SKIP)
    for ten, cua, loc, kich_ban, cd in danh_sach_ca():
        if ds is not None and ten not in ds:
            continue
        lk = kq.get(ten) or []
        check("%s: du %d luot (duoc %d)" % (ten, len(kich_ban), len(lk)), len(lk) == len(kich_ban))
        if len(lk) != len(kich_ban):
            continue
        v = lk[-1]
        k = ten.split("_")[0]
        if k in HONG:
            kiem_hong(ten, loc, v)
            check("%s: log khong traceback cua loi than hong" % ten,
                  "Traceback" not in v["log"] or not re.search(r"JSONDecodeError|MesKhongDocDuoc", v["log"]),
                  v["log"][-300:])
        elif k == "hoiky":
            # Hard rule 6 pin: the question names the factory but no period, so Sun must ask the
            # period back (needs_period, intent source "period") and must not call MES at all.
            try:
                _b = json.loads(v["raw"])
            except Exception:  # noqa: BLE001
                _b = {}
            check("%s: HTTP 200 khong loi (duoc %s / %s)" % (ten, v["http"], v["error"]),
                  v["http"] == 200 and v["error"] is None, v["chat_text"][:200])
            check("%s: hoi lai ky (needs_period, intent period), khong so lieu" % ten,
                  _b.get("needs_period") is True and (_b.get("intent") or {}).get("source") == "period"
                  and (v["count"] or 0) == 0, v["raw"][:300])
            check("%s: khong goi MES (goi %s)" % (ten, v["goi"]), v["goi"] == [], v["goi"])
            check("%s: co cau hoi lai" % ten, bool(v["chat_text"].strip()), v["chat_text"][:200])
        elif k == "cache":
            a, b = lk
            kiem_hong(ten + "#1", "vi", a)
            check("%s: lan 2 goi lai MES (than hong khong vao cache) (goi %s)" % (ten, b["goi"]), len(b["goi"]) >= 1)
            check("%s: lan 2 MES binh thuong -> khong loi%s (duoc %s / count %s)" % (
                ten, ", co so" if cua in CO_SO else "", b["error"], b["count"]),
                b["http"] == 200 and b["error"] is None and ((b["count"] or 0) > 0 or cua not in CO_SO),
                b["chat_text"][:200])
            check("%s: lan 2 khong con cau 'khong doc duoc'" % ten, CAU_HONG["vi"] not in b["chat_text"],
                  b["chat_text"][:200])
        elif k == "ok":
            check("%s: HTTP 200 khong loi (duoc %s / %s)" % (ten, v["http"], v["error"]),
                  v["http"] == 200 and v["error"] is None, v["chat_text"][:200])
            if cua in CO_SO:
                check("%s: co du lieu (count %s)" % (ten, v["count"]), (v["count"] or 0) > 0, v["chat_text"][:200])
            if ten in ("ok_loi_vi", "ok_loi_en", "ok_loi_ko"):
                # V5 dataset (b): the three nested defect rows (P0/P1/P2) must be counted.
                # V6: ok_loi_vi / ok_loi_en are exempt from the old-vs-new comparison below
                # (OLD_TREE_SKIP); ok_loi_ko keeps it through the vi proxy in the ko branch.
                check("%s: 3 nested defect rows counted (got %s)" % (ten, v["count"]), v["count"] == 3,
                      v["chat_text"][:200])
            if ten in ("ok_loi_vi", "ok_loi_en"):
                # V6 absolute pins replacing the old-tree comparison for these two cases:
                # with 3 defect rows counted, neither no-defects sentence may appear, and the
                # new frame line keeps its head (door, factory, period wording).
                check("%s: no no-defects sentence with 3 defect rows" % ten,
                      not any(x in v["chat_text"] for x in ("Không có lỗi nào", "No defects")),
                      v["chat_text"][:200])
                _head = "**Lỗi** · TMS · tháng trước" if ten == "ok_loi_vi" else "**Defects** · TMS · last month"
                check("%s: frame head kept (%s)" % (ten, _head), v["chat_text"].startswith(_head),
                      v["chat_text"][:120])
            if ten == "ok_loi0_ko":
                # V6 absolute pin replacing the old-tree comparison for this case (the V5
                # count 0 pin below stays): the empty defect dataset answers with the ko no-defects
                # sentence the new tree produces, not the old tree's legacy-path count 1.
                check("%s: no-defects sentence (ko)" % ten, "**defects 기록이 없습니다**" in v["chat_text"],
                      v["chat_text"][:200])
            if ten in ("ok_loi0_vi", "ok_loi0_en", "ok_loi0_ko"):
                # V5 dataset (a): zero defect rows -> count 0 on both trees (compared below).
                check("%s: count 0 with zero defect rows (got %s)" % (ten, v["count"]), (v["count"] or 0) == 0,
                      v["chat_text"][:200])
            if ten == "ok_loi0_vi":
                check("%s: no-defects sentence (vi)" % ten, "**Không có lỗi nào**" in v["chat_text"],
                      v["chat_text"][:200])
            if ten == "ok_loi0_en":
                check("%s: no-defects sentence (en)" % ten, "**No defects**" in v["chat_text"],
                      v["chat_text"][:200])
            if goc_kq is not None and ten not in OLD_TREE_SKIP:
                g = (goc_kq.get(ten) or [{}])[-1]
                # B10 phan B V2 (DEM5-V2): dong ℹ️ moi sau 16eff9e (quet ngoai ky, lenh thieu KH, dung khong HL);
                # bo dung cac dong do o ca hai ben truoc khi so, cac dong ℹ️ khac van so y het.
                # ok_sl_vi/en: count moi = so nhom line (3), ban goc khong nhom (1); count theo hop dong moi nen bo
                # khoi so y het (kiem count>0 rieng o tren). ok_sl_ko takes the same exception in the ko branch
                # below (V4, H64).
                if ten in ("ok_sl_vi", "ok_sl_en"):
                    cu = (g.get("http"), g.get("error"),
                          drop_new_info_lines(bo_khung(g.get("chat_text"))))
                    moi = (v["http"], v["error"], drop_new_info_lines(bo_khung(v["chat_text"])))
                else:
                    cu = (g.get("http"), g.get("error"), g.get("count"),
                          drop_new_info_lines(bo_khung(g.get("chat_text"))))
                    moi = (v["http"], v["error"], v["count"], drop_new_info_lines(bo_khung(v["chat_text"])))
                if ten.endswith("_ko"):
                    # BAI56 (yeu cau "day du vi/en/ko"): ban goc ra cau rong ko bang tieng Anh; nay tieng Han.
                    # http / error / count y het; cau co Hangul; dong khung van mo dau.
                    # BAI59-dong (S2 26/10): cau ko toi dung nhanh nhu vi (19dd53d0); phan doi: ok_loi_ko so (http, error, count) voi
                    # CAU VI TUONG DUONG ok_loi_vi (defect, 0 dong), khong con so cua nhanh Production sai cua ban goc
                    if ten == "ok_loi_ko":
                        _vi = (kq.get("ok_loi_vi") or [{}])[-1]
                        cu = (_vi.get("http"), _vi.get("error"), _vi.get("count"), cu[-1])
                    if ten == "ok_sl_ko":
                        # V4 (C, rule H64 in GS-QUYET-0411): a production question naming no dimension is
                        # split by line on the new tree (3 line groups); ok_sl_vi/en already take that
                        # exception against the old tree above. The ko question names no dimension and
                        # its plan carries no group_by either, so ko takes the same path now that the
                        # selector runs there: compare (http, error, count) with the vi case of the same
                        # door, exactly as ok_loi_ko does. The old tree's ko count 1 (grouped by month)
                        # came from its legacy path, which never ran the selector.
                        _vi = (kq.get("ok_sl_vi") or [{}])[-1]
                        cu = (_vi.get("http"), _vi.get("error"), _vi.get("count"), cu[-1])
                    if ten == "ok_nhap_ko":
                        # V4 (C, wh_service frame-scope rule, 1B-G6b): the GR view fetches both receipt
                        # types (PURCHASE + PRODUCTION) and filters only when the frame scope names a
                        # type. The ko question names no type and its plan carries no loai_nhap scope —
                        # the vi/en questions name purchase and their plans do — so the unscoped ko
                        # answer carries one row per receipt type. Pin the count to exactly those 2 rows
                        # (not dropped): any other count still fails. The old tree returned a single row
                        # on its pre-frame path. Adding the purchase scope to the ko plan instead would
                        # mislabel the question: it contains no purchase wording to quote verbatim.
                        cu = (cu[0], cu[1], 2, cu[-1])
                    check("%s: ko -> http / error / count y het %s, cau tieng Han (BAI56)" % (ten, GOC),
                          cu[:3] == moi[:3] and re.search("[\uac00-\ud7a3]", v["chat_text"]) is not None,
                          (moi[:3], moi[-1][:120], cu[:3], (cu[-1] or "")[:120]))
                else:
                    check("%s: 200 JSON hop le y het ban %s (http, error, count, chat_text)" % (ten, GOC), cu == moi,
                          (moi[:3], moi[-1][:120], cu[:3], (cu[-1] or "")[:120]))
                    check("%s: dong khung y het ban %s" % (ten, GOC),
                          drop_new_info_lines(v["chat_text"]) == drop_new_info_lines(g.get("chat_text")),
                          (v["chat_text"][:120], (g.get("chat_text") or "")[:120]))
        elif k == "log":
            kiem_log(ten, v["log"])
            if "_h404_" in ten or "_h503_" in ten:
                ma = ten.split("_")[1][1:]
                check("%s: cau B93 co ma %s (duoc %s)" % (ten, ma, v["error"]),
                      v["error"] == "mes_http_error" and ma in v["chat_text"], v["chat_text"][:160])
            elif "_html_" in ten:
                check("%s: base URL co token -> van mes_du_lieu_hong" % ten, v["error"] == "mes_du_lieu_hong",
                      v["chat_text"][:160])
            check("%s: body khong URL / token" % ten,
                  not any(x in v["raw"] for x in (QTOK, TOK, SVC, "access_token", "mes-a.invalid")), v["raw"][:200])
        elif k == "p2html":
            # Khong chot chinh sach: chi kiem 'khong 500, khong lo token, khong im lang thanh rong' + ghi hanh vi.
            check("%s: khong HTTP 500" % ten, v["http"] == 200, v["raw"][:200])
            check("%s: khong lo token / than" % ten,
                  not any(x in v["raw"] for x in (TOK, SVC, QTOK, BODY_MARK)), v["raw"][:200])
            check("%s: da doc toi trang 2" % ten, len(v["goi"]) >= 2, v["goi"])
            co_ghi_chu = any(x in v["raw"] for x in ("⚠️", "chưa đầy đủ", "incomplete", "không đọc được"))
            if cua in CO_SO:
                check("%s: khong im lang (loi B93 hoac so kem ghi chu)" % ten,
                      v["error"] in ("mes_du_lieu_hong", "mes_http_error") or ((v["count"] or 0) > 0 and co_ghi_chu),
                      (v["error"], v["count"], v["chat_text"][:200]))
            else:
                # Cua LOI, trang 2 hong (S1 22/10: CHI GHI NHAN, KHONG ep do — CAN CHU SP CHOT CHINH SACH):
                # trang 1 co 3 dong nhung khong khop schema process-defect (0 dong hop le) + trang 2 HTML -> adapter
                # da mark_truncated (log "trang 1 of 2 khong doc duoc") nhung cau tra loi la "Khong co loi nao" khong
                # kem canh bao cat. San luong giu trang 1 + canh bao; OEE/dung may/kho bo ca, tra mes_du_lieu_hong.
                print("GHI NHAN (can chu SP chot chinh sach trang 2 hong) %s: error %s count %s canh_bao_cat %s — %s" % (
                    ten, v["error"], v["count"], co_ghi_chu, v["chat_text"][:120].replace("\n", " ")))
            kiem_log(ten, v["log"])


def ban_goc(dich):
    g = subprocess.run(["git", "-C", os.path.dirname(BACKEND), "archive", GOC, "Backend"], capture_output=True,
                       timeout=120)
    if g.returncode != 0 or not g.stdout:
        return None
    with tarfile.open(fileobj=io.BytesIO(g.stdout)) as tf:
        tf.extractall(dich, filter="data")
    return os.path.join(dich, "Backend")


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "--probe":
    _chay_probe_main()
    sys.exit(0)

if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    # ---------------------------------------------------------------- 1. ban goc 16eff9e (chi ca ok_*)
    OK = [c[0] for c in danh_sach_ca() if c[0].startswith("ok_")]
    tmp = tempfile.mkdtemp(prefix="sun_b93ct_goc_")
    goc_kq = None
    try:
        goc = ban_goc(tmp)
        check("tao duoc ban %s (git archive)" % GOC, goc is not None)
        if goc:
            goc_kq = chay_het(goc, set(OK))
            check("ban %s tra du %d ca ok" % (GOC, len(OK)), len(goc_kq) == len(OK), sorted(goc_kq))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # ---------------------------------------------------------------- 2. cay hien tai
    KQ = chay_het(BACKEND)
    check("probe tra du %d ca (duoc %d)" % (len(danh_sach_ca()), len(KQ)), len(KQ) == len(danh_sach_ca()))
    kiem(KQ, goc_kq)
    # Trang 2 hong: ghi hanh vi (khong chot chinh sach)
    for c in CUA:
        v = (KQ.get("p2html_" + c) or [{}])[-1]
        print("HANH VI trang 2 HTML %-5s: http %s error %s count %s goi %d — %s" % (
            c, v.get("http"), v.get("error"), v.get("count"), len(v.get("goi") or []),
            (v.get("chat_text") or "")[:90].replace("\n", " ")))

    # ---------------------------------------------------------------- 3. dot bien (ban sao trong mkdtemp)
    GW = "app/adapters/mes_gateway.py"
    AD = "app/adapters/mes_api_adapter.py"
    APP = "app/app.py"
    DOC_RAISE = ("        raise loi_khong_doc_duoc(url or getattr(resp, \"url\", None), method,\n"
                 "                                 getattr(resp, \"status_code\", 200)) from None")
    DOT_BIEN = {
        # lop loi dung chung nuot thanh [] -> moi cua ra "chua co du lieu"
        "doc_json nuot thanh []": ([(GW, DOC_RAISE, "        return []")],
                                   ["html_sl_vi", "cut_oee_en", "rong_nhap_ko", "text_xuat_vi"]),
        # nem loi tho (JSONDecodeError) -> OEE/kho 500, san luong nuot
        "doc_json nem tho": ([(GW, DOC_RAISE, "        raise")],
                             ["html_oee_vi", "html_dung_en", "html_nhap_vi", "html_loi_ko"]),
        # cache than hong
        "cache than 200 khong JSON": ([(GW, "if use_cache and r.status_code == 200 and _la_json(r.text):",
                                        "if use_cache and r.status_code == 200:")],
                                      ["cache_sl", "cache_oee", "cache_nhap", "cache_xuat"]),
        # app.py khong phan biet than hong -> cau 'loi 200' / error mes_http_error
        "app khong nhan MesKhongDocDuoc": ([(APP, "            _hong = isinstance(e, mes_gateway.MesKhongDocDuoc)",
                                             "            _hong = False")],
                                           ["html_sl_vi", "cut_dung_ko", "rong_xuat_en"]),
        # adapter nuot loi trang 1 cua san luong / loi
        # BAI 55 (co chu y): khoi except (...MesKhongDocDuoc) / except Exception -> [] da bo; trang 1 doc qua
        # r.json() (doc_json) va NOI loi. Dot bien tuong duong: boc lai cho doc trang 1, nuot MesKhongDocDuoc.
        "adapter nuot MesKhongDocDuoc": ([(AD, "            data = r.json()\n",
                                           "            try:\n                data = r.json()\n"
                                           "            except mes_gateway.MesKhongDocDuoc:\n"
                                           "                data = []\n")],
                                         ["html_sl_vi", "html_loi_en"]),
        # log URL con query
        "log_an_toan giu query": ([(GW, '        phan.append("url=%s" % _bo_query(url))',
                                    '        phan.append("url=%s" % url)')],
                                  ["log_h404_sl", "log_h503_oee", "log_html_nhap"]),
        # log ghi nguyen than
        "log_an_toan ghi than": ([(GW, '        phan.append("than=%d ky tu" % len(body if isinstance(body, (str, bytes)) '
                                       'else str(body)))',
                                   '        phan.append("than=%s" % body)')],
                                 ["log_h404_sl", "log_h503_loi", "log_ok_sl"]),
        # log ghi gia tri tham so
        "log_an_toan ghi gia tri tham so": ([(GW, "        phan.append(\"tham_so=%s\" % (sorted(str(k) for k in params) "
                                                  "if isinstance(params, dict) else type(params).__name__))",
                                              "        phan.append(\"tham_so=%s\" % (params,))")],
                                            ["log_ok_sl", "log_h404_sl", "log_ok_loi"]),
    }
    for ten_db, (sua, chon) in DOT_BIEN.items():
        d = tempfile.mkdtemp(prefix="sun_b93ct_db_")
        try:
            ban = os.path.join(d, "Backend")
            shutil.copytree(BACKEND, ban, ignore=shutil.ignore_patterns("tests", ".env*", "__pycache__", "*.pyc",
                                                                        "docs"))
            ok = True
            for f, a, b in sua:
                p = os.path.join(ban, f)
                s = open(p, encoding="utf-8").read()
                ok = ok and s.count(a) == 1
                open(p, "w", encoding="utf-8").write(s.replace(a, b, 1))
            check("dot bien %r: chuoi goc co dung 1 lan" % ten_db, ok)
            kq_db = chay_het(ban, set(chon))
            _f0, _t0 = fails, total
            IM[0] = True
            try:
                kiem(kq_db, None, set(chon))
                do = fails - _f0
            finally:
                IM[0] = False
                fails, total = _f0, _t0
            check("dot bien %r bi bat (%d kiem do tren %d ca)" % (ten_db, do, len(chon)),
                  len(kq_db) == len(chon) and do > 0, sorted(kq_db))
            print("dot bien %r: %d kiem do tren %d ca" % (ten_db, do, len(chon)))
        finally:
            shutil.rmtree(d, ignore_errors=True)

    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
