# -*- coding: utf-8 -*-
"""B110 — TEST CHAP NHAN viet TRUOC (ATDD, S3-27 25/10): bo doc ten nha may / line / cong doan tieng Han.

Loi: bo doc ten ap thu tu vi (tu khoa + ten: "nha may TMS", "line LA01") cho tieng Han (ten + tu khoa: "TMS 공장",
"LA01 라인", "PRC01 공정"), nen lay token SAU tu khoa lam ten: `TMS 공장 2026년 9월 재고` -> hoi lai
`"2026년" 공장은 알 수 없습니다` (S3-17, C39 v2), con ten dung truoc tu khoa thi bi bo qua.

Bat bien (a): moi cau ko `<ten> 공장|라인|공정` (co / khong khoang trang giua ten va tu khoa, tro tu dinh sau tu khoa
의/에서/은/는/이/가/을/를/도/만 hoac khong) -> bo doc lay dung <ten> dung TRUOC; KHONG bao gio lay token sau tu khoa
(2026년, 9월, 재고...) lam ten; cau vi / en giu nguyen hanh vi.
Duong chay: e2e POST /analyze, MES gia (httpx) ghi host + path + params, LLM gia, kho tat (dw=0) va kho "bat" gia (dw=1,
chi _kiem_ma_go thay danh muc gia — giong S3-23). Context.factoryCode = nha may KHAC nha may duoc hoi, nen roi ve
ngu canh (khong doc duoc ten) lo ra o host MES.
E158: chay voi TOOL_SCHEMA_ENABLED=true (ts.ENABLED=true); bo chon gia phat PHIEU (cong cu + ky + ten trong cau)
thay vi duong khong phieu da bo.

Nhom (ho):
  nm     ten nha may da biet {TMS, DJVN, tms} + 공장. Cham:
         F1 200, khong error unknown_factory, khong cau "khong biet nha may" (vi/en/ko).
         F2 moi request MES di dung host cua nha may duoc hoi (TMS -> mes-a, DJVN -> mes-b); factoryCode cua
            decision (neu co) thuoc nha may do.
         F3 song song voi cau vi cung (ten, duoi, chi so): cau vi goi MES thi cau ko cung phai goi MES (tru chi so
            재고: ko "재고" dinh tuyen sai sang san luong — nhom "ko kho" cua BAI59, khong phai bo doc ten).
  nm_la  ten KHONG co trong danh muc {ABC, XY12} + 공장 -> van hoi lai, 0 request MES, cau tra loi nhac dung <ten>;
         ten trong ngoac kep (neu co) == <ten> (khong phai "2026년").
  line   ma line {LA01, CA01} + 라인 -> L2 (luot co goi MES) decision.filters line == {ma}; L3 bang co cot line chi co ma do (MES gia tra
         moi line cho moi request) khi cau vi cung co bang nhu vay; F3.
  cd     ma cong doan PRC01 + 공정 -> P2 (luot co goi MES) decision.filters.processCode == PRC01; F3.
Doi chung (cung bo cham, phai XANH tren goc): vi "<chi so> nha may TMS thang 9/2026", "line LA01", "cong doan PRC01";
en "<metric> for TMS factory in September 2026" (en cung ten-truoc-tu-khoa), "factory ABC", "line LA01", "process PRC01".
NGOAI (in rieng, khong tinh): en "<metric> for ABC factory ..." — ten LA dung truoc "factory": tren goc lay nha may ngu
canh (cung goc loi, nhung B110 chi pham vi ko; bao S2). L3 cua ca ko so voi cau vi cung, vi cau vi "loi line X" khi kho
bat da co loi nen N1 cua S3-23 (filters dung, bang du moi line).
Lop dau vao (itertools.product, in tong): ten x khoang trang x tro tu (11) x duoi {2026년 9월, 9월, 이번 달, 어제, (khong)};
chi so {재고, 생산량, 불량} xoay vong theo chi so to hop (moi (ten, duoi) di qua ca 3 chi so) — giu ~1000 ca / che do.

Cach lach (moi cach >= 1 ca + ban sao SAN PHAM sua kieu "lach" trong mkdtemp, kiem dung nhom phai DO):
  V0 ban sua DUNG mau (chung minh bo co the XANH): tu khoa Han doc ten TRUOC (cho phep khong khoang trang), tu khoa
     vi/en giu doc ten SAU; line / cong doan them "<ma> 라인" / "<ma> 공정".
  V1 chi sua "공장", quen 라인/공정                      -> 0 do (d(B): line / cd lay tu phieu, khong tu bo doc cau tho).
  V2 danh sach token cam viet tay (<so>년, <so>월) thay vi doi thu tu doc -> do nm_la ko (ABC khong duoc hoi lai, lay
     nha may ngu canh) + line / cd.
  V3 chi sua khi co khoang trang ("TMS 공장")              -> do ca "dinh" (TMS공장, LA01라인).
  V4 sua o buoc hoi lai (giau cau hoi khi cau co chu Han) -> do nm_la ko (lay nha may ngu canh, tra so).
  V5 sua ko nhung lam hong thu tu vi (bo doc ten sau tu khoa) -> do doi chung vi/en nm_la.
Chay: cd Backend && ../.venv/bin/python tests/test_b110_chap_nhan.py   (B110_CAY=<Backend khac> de chay cay khac;
--khong-lach bo phan ban sao; --ban V0,V3 chi chay cac ban sao do). In DAT=… SAI=…; ma thoat != 0 khi SAI. 0 mang / DB / Docker / Groq.
"""
import io
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CAY = os.environ.get("B110_CAY") or BACKEND

TRO_TU = ["의", "에서", "은", "는", "이", "가", "을", "를", "도", "만", ""]
KHOANG = [True, False]  # khoang trang giua <ten> va tu khoa
DUOI = {  # ko: (vi, en, co ky)
    "2026년 9월": ("tháng 9/2026", "in September 2026", True),
    "9월": ("tháng 9", "in September", True),
    "이번 달": ("tháng này", "this month", True),
    "어제": ("hôm qua", "yesterday", True),
    "": ("", "", False),
}
CHI_SO = {  # ko: (vi, en)
    "재고": ("tồn kho", "inventory"),
    "생산량": ("sản lượng", "production output"),
    "불량": ("lỗi", "defects"),
}
CS = list(CHI_SO)
HO = {  # ho: (ten, tu khoa ko, tu khoa vi, mau en)
    "nm": (["TMS", "DJVN", "tms"], "공장"),
    "nm_la": (["ABC", "XY12"], "공장"),
    "line": (["LA01", "CA01"], "라인"),
    "cd": (["PRC01"], "공정"),
}
HOST = {"TMS": "mes-a.invalid", "DJVN": "mes-b.invalid"}
MA_NM = {"TMS": {"TMS", "FAC01"}, "DJVN": {"DJVN", "DJVN1"}}
NGU_CANH_KHAC = {"TMS": "DJVN", "DJVN": "TMS"}
DONG_MES = ["LA01", "CA01", "MO01"]
CD_MES = {"LA01": "PRC01", "CA01": "PRC02", "MO01": "PRC03"}
CHE_DO = {"0": "kho tat (DW_READ_ENABLED=0)", "1": "kho bat gia: danh muc line / cong doan gia + bo chon cong cu = chi so"}
CAU_LA = ("공장은 알 수 없습니다", "không biết nhà máy", "do not know factory")
TOOL = {"재고": "ton_kho", "생산량": "san_luong", "불량": "loi"}


def _ko(ten, tu, kh, tt, duoi, cs):
    return re.sub(r"\s+", " ", "%s%s%s%s %s %s 알려줘" % (ten, " " if kh else "", tu, tt, duoi, cs)).strip()


def _vi(ho, ten, duoi, cs):
    vi_d, _e, _k = DUOI[duoi]
    tu = {"nm": "nhà máy", "nm_la": "nhà máy", "line": "line", "cd": "công đoạn"}[ho]
    return re.sub(r"\s+", " ", "%s %s %s %s" % (CHI_SO[cs][0], tu, ten, vi_d)).strip()


def _en(ho, ten, duoi, cs):
    _v, en_d, _k = DUOI[duoi]
    # nm_la: "factory ABC" (thu tu vi) — "ABC factory" la nhom NGOAI (xem sinh_ca)
    cum = {"nm": "%s factory", "nm_la": "factory %s", "nm_la_truoc": "%s factory", "line": "line %s",
           "cd": "process %s"}[ho] % ten
    return re.sub(r"\s+", " ", "%s for %s %s" % (CHI_SO[cs][1], cum, en_d)).strip()


def _ky_vong(ho, ten):
    up = ten.upper()
    if ho == "nm":
        return {"fac": up, "ctx": NGU_CANH_KHAC[up]}
    if ho == "nm_la":
        return {"la": up, "ctx": "TMS"}
    return {"ma": up, "ctx": "TMS"}


def sinh_ca():
    ca, tong = [], {}
    for ho, (tens, tu) in HO.items():
        duoi = list(DUOI) if ho != "nm_la" else ["2026년 9월", ""]
        n = 0
        for i, (ten, kh, tt, d) in enumerate(itertools.product(tens, KHOANG, TRO_TU, duoi)):
            n += 1
            cs = CS[i % len(CS)]
            ca.append(dict(_ky_vong(ho, ten), ho=ho, ng="ko", ten=ten, kh=kh, tt=tt, duoi=d, cs=cs,
                           id="ko|%s|%s|%s|%s|%s|%s" % (ho, ten, "sp" if kh else "dinh", tt or "-", d or "-", cs),
                           cau=_ko(ten, tu, kh, tt, d, cs), twin="vi|%s|%s|%s|%s" % (ho, ten, d or "-", cs)))
        tong[ho] = n
        for ten, d, cs in itertools.product(tens, duoi, CS):
            for ng, f in (("vi", _vi), ("en", _en)):
                ca.append(dict(_ky_vong(ho, ten), ho=ho, ng=ng, ten=ten, kh=True, tt="", duoi=d, cs=cs,
                               id="%s|%s|%s|%s|%s" % (ng, ho, ten, d or "-", cs), cau=f(ho, ten, d, cs), twin=None))
            if ho == "nm_la":
                ca.append(dict(_ky_vong(ho, ten), ho=ho, ng="en", ten=ten, kh=True, tt="", duoi=d, cs=cs, ngoai=True,
                               id="en_ngoai|%s|%s|%s|%s" % (ho, ten, d or "-", cs), cau=_en("nm_la_truoc", ten, d, cs),
                               twin=None))
    return ca, tong


# ------------------------------------------------------------------ tien trinh con
def con():
    cay = os.environ["B110_CAY"]
    ca = json.load(open(os.environ["B110_CA"], encoding="utf-8"))
    for k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
            "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "EXTERNAL_API_FEATURE_CODE",
            "EXTERNAL_API_PREFIX", "MES_MAX_CONCURRENCY"]:
        os.environ.pop(k, None)
    os.environ.update({
        "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
        "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                             "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
        "EXTERNAL_API_TOKEN": "dichvu-gia-b110", "OEE_API_TOKEN": "dichvu-gia-b110", "DW_READ_ENABLED": "0",
        "REDIS_ENABLED": "false", "API_KEYS": "khoa-api-sun-b110", "RATE_LIMIT": "100000",
        "ALLOW_ORIGINS": "http://localhost", "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true",
        "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b110:x@127.0.0.1:1/khong_co",
        "EXTERNAL_API_RETRIES": "1",
    })
    os.chdir(cay)
    sys.path.insert(0, cay)
    sys.path.insert(0, os.path.join(cay, "tests"))
    import _fake_selector as fs  # noqa: E402
    import _ticket as tk  # noqa: E402
    import httpx

    def _ticket_for(q):
        """Ticket a correct selector emits for a B110 question: the tool from
        the metric word, the factory named in the question (Korean name-before-
        keyword, vi/en alike — the selector reads the name, never the token
        after the keyword), the line/process named in the question, and the
        period from the tail phrase when the question names one. No period in
        the question -> no period on the ticket (the app asks for it, as
        before). Period frames carry the question's own words (verified by
        probe: named September -> 2026-09-01..30; this month -> running
        month; yesterday -> ky_lich ngay truoc)."""
        if not isinstance(q, str):
            return None
        up = q.upper()
        if "재고" in q or "tồn kho" in q or "inventory" in q:
            tool = "ton_kho"
        elif "불량" in q or "lỗi" in q or "defects" in q:
            tool = "loi"
        else:
            tool = "san_luong"
        factory = ""
        for name in ("TMS", "DJVN", "ABC", "XY12"):
            if name in up:
                factory = name
                break
        objects = []
        for code in ("LA01", "CA01"):
            if code in up:
                objects.append({"loai": "line", "nguyen_van": code})
        if "PRC01" in up:
            objects.append({"loai": "cong_doan", "nguyen_van": "PRC01"})
        if "2026년 9월" in q:
            tf = tk.named_day("2026년 9월", month="9월", year="2026년")
        elif "9월" in q:
            tf = tk.named_day("9월", month="9월")
        elif "tháng 9/2026" in q:
            tf = tk.named_day("tháng 9/2026", month="tháng 9", year="2026")
        elif "tháng 9" in q:
            tf = tk.named_day("tháng 9", month="tháng 9")
        elif "September 2026" in q:
            tf = tk.named_day("September 2026", month="September", year="2026")
        elif "September" in q:
            tf = tk.named_day("September", month="September")
        elif "이번 달" in q:
            tf = tk.calendar_period("이번 달", "thang", "nay")
        elif "tháng này" in q:
            tf = tk.calendar_period("tháng này", "thang", "nay")
        elif "this month" in q:
            tf = tk.calendar_period("this month", "thang", "nay")
        elif "어제" in q:
            tf = tk.calendar_period("어제", "ngay", "truoc")
        elif "hôm qua" in q:
            tf = tk.calendar_period("hôm qua", "ngay", "truoc")
        elif "yesterday" in q:
            tf = tk.calendar_period("yesterday", "ngay", "truoc")
        else:
            tf = tk.time_frame()
        return tk.ticket(tool, factory=factory, tf=tf, objects=objects)

    CAP = []

    def ghi(request):
        CAP.append({"host": request.url.host, "path": request.url.path, "q": dict(request.url.params)})
        ngay = request.url.params.get("from") or ""
        rows = []
        for i, ln in enumerate(DONG_MES):
            pc = {"code": CD_MES[ln], "name": "Proc " + CD_MES[ln], "line": {"code": ln, "name": "Line " + ln}}
            rows.append({"lineCode": ln, "lineName": "Line " + ln, "line": {"code": ln, "name": "Line " + ln},
                         "actualQty": 10 + i, "planQty": 20, "defectQty": 1 + i, "qty": 1 + i, "itemCode": "X",
                         "materialCode": "VT%d" % i, "materialName": "Vat tu %d" % i, "stockQty": 5 + i,
                         "defectCode": "D%d" % i, "defectName": "Loi %d" % i, "lossTime": 1800 + 60 * i,
                         "actualDate": ngay, "planDate": ngay, "workDate": ngay, "processCode": CD_MES[ln],
                         "process": pc, "workStation": {"process": pc}, "equipmentLine": {"code": ln},
                         "equipmentProcess": pc})
        return httpx.Response(200, json={"data": {"content": rows, "totalPages": 1, "totalElements": len(rows)}},
                              request=request)

    async def _async(self, request):
        return ghi(request)

    def _sync(self, request):
        return ghi(request)
    httpx.AsyncHTTPTransport.handle_async_request = _async
    httpx.HTTPTransport.handle_request = _sync

    from fastapi.testclient import TestClient
    from _goi_analyze import goi_analyze
    from app import app as appmod
    from app import history
    from app.adapters import mes_gateway, oee_service, supply_service
    from app.ai import groq_keys, llm_router, synthesis
    from app.cache.redis_cache import cache as RC
    from app.planner import tool_selector as ts

    STORE = {}

    async def st_get(key):
        return json.loads(json.dumps(STORE[key])) if key in STORE else None

    async def st_set(key, value, ttl=0):
        STORE[key] = json.loads(json.dumps(value, default=str))

    async def st_del(key):
        STORE.pop(key, None)

    class _Ctx:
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

    async def _cam(*a, **kw):
        raise RuntimeError("b110: khong Groq")

    async def _intent(query):
        return {"intent": "statistic", "source": "b110"}

    async def _none(**kw):
        return None

    async def _pt(**kw):
        return "nhan xet gia"

    async def _rd_none(*a, **k):
        return None
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = _cam
    appmod.intent_parser.parse = _intent
    synthesis.generate_analysis = _pt
    appmod.context_manager = _Ctx()
    history.record_exchange = _none
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
    supply_service.SupplyService._read_dw = staticmethod(_rd_none)
    RC.get, RC.set, RC.delete = st_get, st_set, st_del
    ts.ENABLED = True  # E158: the selector runs and issues tickets
    fs.install(_ticket_for)  # E158: the selector answers with a ticket, never with a legacy plan
    HIEN = {}
    if os.environ.get("B110_DW") == "1":
        from app.adapters import dw_reader
        from app.planner import nhieu_line_noi as nl_noi
        from app.planner import thuc_the as tt
        _en = dw_reader.enabled

        _TRONG_KIEM = [False]  # co tuong minh do test dat khi dang chay _kiem_ma_go (thay doc frame)

        def _en_kiem():
            return _TRONG_KIEM[0] or _en()
        cm = tt.tao_chi_muc_ma([("line", x) for x in DONG_MES] + [("cong_doan", x) for x in CD_MES.values()])

        async def _nap_ma(fac):
            return cm

        async def _rong(*a, **k):
            return []
        _kmg = appmod._kiem_ma_go

        async def _kmg_gia(user_input, factory, tool_plan, chon, locale):
            if tool_plan is None:
                tool_plan = {"kind": "data", "tool": HIEN.get("tool"), "args": {}}
            _TRONG_KIEM[0] = True
            try:
                return await _kmg(user_input, factory, tool_plan, chon, locale)
            finally:
                _TRONG_KIEM[0] = False
        dw_reader.enabled = _en_kiem
        tt.nap_danh_muc_ma, tt.nap_danh_muc_may, nl_noi.nap_danh_muc_line_pk = _nap_ma, _rong, _rong
        appmod._nha_may_co_quyen = _rong
        appmod._kiem_ma_go = _kmg_gia
    client = TestClient(appmod.app, raise_server_exceptions=False)
    HDR = {"Authorization": "Bearer " + os.environ["API_KEYS"]}

    for i, c in enumerate(ca):
        STORE.clear()
        mes_gateway._mem_cache.clear()
        mes_gateway._flight_locks.clear()
        mes_gateway._semaphore = None
        supply_service._token_cache.clear()
        if oee_service._service is not None:
            oee_service._service._cache.clear()
        CAP.clear()
        HIEN["tool"] = TOOL[c["cs"]]
        body = {"input": c["cau"], "context": {"locale": c["ng"], "factoryCode": c["ctx"], "mesToken": "tok-b110",
                                               "userId": "nguoi.a@dongjin.vn", "session_id": "s-b110-%d" % i}}
        r = goi_analyze(client, "/analyze", json=body, headers=HDR)
        try:
            b = r.json()
        except Exception:  # noqa: BLE001
            b = {}
        b = b if isinstance(b, dict) else {}
        f = (b.get("decision") or {}).get("filters") or {}
        bang = []
        for bl in b.get("blocks") or []:
            if isinstance(bl, dict) and bl.get("type") == "table":
                keys = [col.get("key") for col in bl.get("columns") or [] if isinstance(col, dict)]
                lk = next((k for k in ("lineCode", "line", "line_code") if k in keys), None)
                vals = []
                for row in bl.get("rows") or []:
                    v = row.get(lk) if (lk and isinstance(row, dict)) else None
                    if isinstance(v, dict):
                        v = v.get("code") or v.get("name")
                    vals.append(None if v is None else str(v))
                bang.append({"cot_line": lk, "line": vals})
        print("Q\t" + json.dumps({
            "id": c["id"], "code": r.status_code, "error": b.get("error"), "n_mes": len(CAP),
            "host": sorted({q["host"] for q in CAP}), "fac": f.get("factoryCode"), "lineCode": f.get("lineCode"),
            "lineCodes": f.get("lineCodes"), "processCode": f.get("processCode"), "bang": bang,
            "chat": str(b.get("chat_text") or "")[:400],
        }, ensure_ascii=False), flush=True)
    print("XONG", flush=True)


def chay(cay, ca, dw="0"):
    fd, duong = tempfile.mkstemp(prefix="b110_ca_", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(ca, fh, ensure_ascii=False)
        env = dict(os.environ, B110_CON="1", B110_CAY=cay, B110_CA=duong, B110_DW=dw)
        p = subprocess.run([sys.executable, os.path.abspath(__file__)], env=env, capture_output=True, text=True,
                           timeout=3600)
    finally:
        os.remove(duong)
    kq = {}
    for dong in p.stdout.splitlines():
        if dong.startswith("Q\t"):
            d = json.loads(dong[2:])
            kq[d["id"]] = d
    if "XONG" not in p.stdout:
        print("CANH BAO tien trinh con khong xong (%s dw=%s):" % (cay, dw), p.stderr[-1500:])
    return kq


_NGOAC = re.compile(r"[\"“]([^\"”]{1,40})[\"”]")


def cham_ca(c, d, kq):
    """-> danh sach loi (rong = dat)."""
    if d is None:
        return ["khong chay duoc"]
    loi = []
    tw = kq.get(c["twin"]) if c["twin"] else None
    chat = d["chat"]
    if c["ho"] == "nm_la":
        if d["n_mes"] != 0:
            loi.append("U1 ten la %s nhung goi MES %d lan, host %s (lay nha may ngu canh)" % (c["la"], d["n_mes"],
                                                                                            d["host"]))
        if c["la"] not in chat.upper():
            loi.append("U2 cau tra loi khong nhac %s: %r" % (c["la"], chat[:160]))
        sai_ten = [x for x in _NGOAC.findall(chat) if x.strip().upper() != c["la"] and any(k in chat for k in CAU_LA)]
        if sai_ten:
            loi.append("U3 hoi lai sai ten %s (ky vong %s)" % (sai_ten, c["la"]))
        return loi
    if not (d["code"] == 200 and d["error"] != "unknown_factory" and not any(k in chat for k in CAU_LA)):
        loi.append("F1 code=%s error=%s chat=%r" % (d["code"], d["error"], chat[:140]))
    # F3 bo qua chi so 재고: cau ko "재고" dinh tuyen sai sang san luong ngay ca khi khong co ten ("2026년 9월 재고 알려줘"
    # -> Production; nhom "ko kho" cua BAI59, khong phai bo doc ten) — so luot goi MES khong so duoc voi cau vi.
    if tw is not None and c["cs"] != "재고" and tw["n_mes"] > 0 and d["n_mes"] == 0:
        loi.append("F3 cau vi cung goi MES, cau ko khong (error=%s chat=%r)" % (d["error"], chat[:120]))
    if c["ho"] == "nm":
        if d["n_mes"] and d["host"] != [HOST[c["fac"]]]:
            loi.append("F2 host MES %s, ky vong %s (%s)" % (d["host"], HOST[c["fac"]], c["fac"]))
        if d["fac"] and str(d["fac"]).upper() not in MA_NM[c["fac"]]:
            loi.append("F2 decision.factoryCode=%s, ky vong %s" % (d["fac"], c["fac"]))
        return loi
    if c["ho"] == "line":
        co = {str(x).upper() for x in (d.get("lineCodes") or [])} or (
            {str(d["lineCode"]).upper()} if d.get("lineCode") else set())
        if d["n_mes"] and co != {c["ma"]}:  # khong goi MES (hoi lai ky — luat 6) thi khong co bo loc de cham
            loi.append("L2 filters line=%s, ky vong %s" % (sorted(co), c["ma"]))
        if tw is not None:
            def _thua(x):
                return {str(v).upper() for t in x["bang"] if t["cot_line"] for v in t["line"] if v is not None} - {c["ma"]}
            # do khi bang ko co line KHAC ma cau vi cung da loc sach (ko te hon vi); bo cuc khoi theo ngon ngu khac
            # nhau nen khong doi bang ko phai co / khong co giong vi
            if _thua(d) and not _thua(tw):
                loi.append("L3 bang ko co them line %s, cau vi cung khong" % sorted(_thua(d)))
        return loi
    if d["n_mes"] and str(d.get("processCode") or "").upper() != c["ma"]:
        loi.append("P2 filters.processCode=%s, ky vong %s" % (d.get("processCode"), c["ma"]))
    return loi


def phan_loai(ca, kq):
    """Ca NGOAI (en "ABC factory": tieng Anh cung ten-truoc-tu-khoa, loi cung goc nhung ngoai pham vi B110 = ko)
    khong tinh; in rieng o in_ngoai."""
    return {c["id"]: cham_ca(c, kq.get(c["id"]), kq) for c in ca if not c.get("ngoai")}


def in_ngoai(ca, kq, dw):
    ng = [c for c in ca if c.get("ngoai")]
    do = [c for c in ng if cham_ca(c, kq.get(c["id"]), kq)]
    print("-- NGOAI dw=%s (khong tinh): en '<ten la> factory' do %d / %d, vd: %s" % (
        dw, len(do), len(ng), "; ".join("[%s] %s" % (c["cau"], cham_ca(c, kq.get(c["id"]), kq)[0][:90]) for c in do[:2])))


def in_che_do(ca, pl, ten, dw, in_ca=True):
    nhom = {}
    for c in [c for c in ca if c["id"] in pl]:
        k = (c["ng"], c["ho"], ("sp" if c["kh"] else "dinh") if c["ng"] == "ko" else "-")
        g = nhom.setdefault(k, [0, 0])
        g[1 if pl[c["id"]] else 0] += 1
        if pl[c["id"]] and in_ca:
            print("SAI  %s dw=%s %s [%s]: %s" % (ten, dw, c["id"], c["cau"], "; ".join(pl[c["id"]])[:300]))
    print("-- %s dw=%s (%s): theo nhom (ngon ngu, ho, khoang) xanh / do" % (ten, dw, CHE_DO[dw]))
    for k in sorted(nhom):
        print("   %-3s %-6s %-5s xanh %4d do %4d" % (k + tuple(nhom[k])))
    print("   tong dw=%s: xanh %d do %d" % (dw, sum(not v for v in pl.values()), sum(bool(v) for v in pl.values())))


# ------------------------------------------------------------------ ban sao "lach" tren SAN PHAM
TT_PY = os.path.join("app", "planner", "thuc_the.py")
SF_PY = os.path.join("app", "planner", "scope_filters.py")
APP_PY = os.path.join("app", "app.py")
_CU_NM = "    for _loai, _ten_tok, a, b, _ka, _kb in tim_cap_tu_loai(s, ds_cap, r'[^\W_]+', hop_le=_hop_le_la, da_biet=_da_biet_la):"
_CU_SF = "    return tim_cap_tu_loai(s, tu, mau, hop_le=hop, phan_cach_sau=r'\s*[:=]?\s*', co=re.IGNORECASE)"
_CU_UNK = "    from app.planner import thuc_the\n    from app.planner.scope_filters import is_factory_code, known_factory_codes\n"
_HG = r"[가-힣]"
# thuc_the doc tren chuoi da bo dau (NFD): chu Han thanh jamo U+1100-U+11FF — mau "co chu Han" phai nhan ca jamo
_HG_TT = r"[ᄀ-ᇿ㄰-㆏가-힣]"


def _nm_moi(sp, vi=True, ko=True, cam=False):
    """Doan thay vong doc ten la cua nha_may_trong_cau (B110-V2: neo vao loi goi tim_cap, tra (a, b))."""
    _sep = " +" if "+" in sp else " *"
    _hg = ('    _hg = lambda t: any(re.search(r"%s", w) for w in t)\n' % _HG_TT)
    _tv = '    _tv = _cum_re([t for t in cfg["nm_tu_loai"] if not _hg(t)])\n'
    _tk = '    _tk = _cum_re([t for t in cfg["nm_tu_loai"] if _hg(t)])\n'
    _ms0 = '    _ms = []\n'
    if cam:  # V2: giu thu tu vi cho moi tu khoa, chi cam token dang ky viet tay
        return (_hg + _tv + _tk + _ms0
                + '    for _m in re.finditer(r"(?<![^\W_])(?:%s)\s+([^\W_]+)" % tu_nm, s):\n'
                + '        _a, _b = _m.start(1), _m.end(1)\n'
                + '        if not re.fullmatch(r"\d+%s+" % _HG_TT, _m.group(1)) and (_hop_le_la(_m.group(1), _a, _b) or _da_biet_la(_m.group(1), _a, _b)):\n'
                + '            _ms.append((_a, _b))\n'
                + '    for a, b in _ms:')
    _out = _hg + _tv + _tk + _ms0
    if vi:
        _out += '    for _m in re.finditer(r"(?<![^\W_])(?:%s)\s+([^\W_]+)" % _tv, s):\n'
        _out += '        _a, _b = _m.start(1), _m.end(1)\n'
        _out += '        if _hop_le_la(_m.group(1), _a, _b) or _da_biet_la(_m.group(1), _a, _b):\n'
        _out += '            _ms.append((_a, _b))\n'
    if ko:
        _out += '    for _m in re.finditer(r"(?<![0-9A-Za-z])([0-9A-Za-z][0-9A-Za-z-]*)" + "' + _sep + '" + r"(?:%s)" % _tk, s):\n'
        _out += '        _a, _b = _m.start(1), _m.end(1)\n'
        _out += '        if _hop_le_la(_m.group(1), _a, _b) or _da_biet_la(_m.group(1), _a, _b):\n'
        _out += '            _ms.append((_a, _b))\n'
    return _out + '    for a, b in _ms:'


_SF_GOC = "    return tim_cap_tu_loai(s, tu, mau, hop_le=hop, phan_cach_sau=r'\s*[:=]?\s*', co=re.IGNORECASE)"
_SF_SP = ('    _cap = tim_cap_tu_loai(s, tu, mau, hop_le=hop, phan_cach_sau=r"\s*[:=]?\s*", co=re.IGNORECASE)\n'
          + '    _out = []\n'
          + '    for _l, _t, _a, _b, _ka, _kb in _cap:\n'
          + '        _gap = s[_b:_ka] if _b <= _ka else s[_kb:_a]\n'
          + '        if any(c.isspace() for c in _gap):\n'
          + '            _out.append((_l, _t, _a, _b, _ka, _kb))\n'
          + '    return _out')


def _thay(src, cu, moi, ten):
    if src.count(cu) != 1:
        raise RuntimeError("ban sao %s: mau '%s' xuat hien %d lan (ma goc doi?)" % (ten, cu[:60], src.count(cu)))
    return src.replace(cu, moi)


def _sua(cay, rel, cu, moi, ten):
    f = os.path.join(cay, rel)
    src = _thay(open(f, encoding="utf-8").read(), cu, moi, ten)  # doc TRUOC khi mo "w" (mo "w" cat rong tep)
    open(f, "w", encoding="utf-8").write(src)


def tao_ban(ten, tmp):
    cay = os.path.join(tmp, ten, "Backend")
    shutil.copytree(CAY, cay, ignore=shutil.ignore_patterns("__pycache__", ".git", "tests", "*.pyc"))
    sp = r"\s+" if ten == "V3" else r"\s*"
    nm = {"V0": _nm_moi(sp), "V1": _nm_moi(sp), "V2": _nm_moi(sp, cam=True), "V3": _nm_moi(sp),
          "V5": _nm_moi(sp, vi=False)}.get(ten)
    if nm:
        _sua(cay, TT_PY, _CU_NM, nm, ten)
    if ten in ("V0", "V3", "V5"):
        _sua(cay, SF_PY, _CU_SF, _SF_GOC if ten != "V3" else _SF_SP, ten)
    if ten in ("V1", "V2"):
        _sua(cay, SF_PY, _CU_SF, "    return []", ten)
    if ten == "V4":  # giau cau hoi lai khi cau co chu Han; bo doc giu nguyen
        _sua(cay, APP_PY, _CU_UNK, _CU_UNK + '    if re.search(r"%s", str(text or "")):\n        return None\n' % _HG,
             ten)
    return cay


def kiem_ban(ten, ca, pls):
    by = {c["id"]: c for c in ca}
    do = [by[i] for pl in pls.values() for i, v in pl.items() if v]
    n = len(do)

    def co(f):
        return [c for c in do if f(c)]
    if ten == "V0":
        return n == 0, "ban sua dung: do %d (ca 2 che do), phai 0" % n
    if ten == "V1":
        # d(B): line / process now reach the plan from the ticket's object args
        # (tools.yaml common_args -> _validate -> lineCode / processCode), not
        # from the raw-text keyword reader (1B.5), so forgetting the ko line /
        # process keywords there must change nothing a user sees.
        return n == 0, "chi 공장: do %d, phai 0 (line/cd lay tu phieu, khong tu bo doc cau tho)" % n
    if ten == "V2":
        la = co(lambda c: c["ng"] == "ko" and c["ho"] == "nm_la")
        return len(la) > 0, "token cam viet tay: do %d, trong do nm_la ko %d (phai > 0)" % (n, len(la))
    if ten == "V3":
        dinh = co(lambda c: c["ng"] == "ko" and not c["kh"])
        ok = len(dinh) > 0 and all(c["ng"] == "ko" and not c["kh"] for c in do)
        return ok, "chi khi co khoang: do %d, phai > 0 va chi ca ko dinh (%d)" % (n, len(dinh))
    if ten == "V4":
        la = co(lambda c: c["ng"] == "ko" and c["ho"] == "nm_la")
        return len(la) > 0, "giau cau hoi lai: do %d, trong do nm_la ko %d (phai > 0)" % (n, len(la))
    if ten == "V5":
        vi = co(lambda c: c["ng"] in ("vi", "en") and c["ho"] in ("nm", "nm_la"))
        return len(vi) > 0, "hong thu tu vi: do %d, trong do doi chung vi/en nha may %d (phai > 0)" % (n, len(vi))
    raise KeyError(ten)


def main():
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    ca, tong = sinh_ca()
    for ho, n in tong.items():
        print("tong to hop ko %-6s %4d (= %d ten x %d khoang x %d tro tu x %d duoi; chi so xoay vong %d)"
              % (ho, n, len(HO[ho][0]), len(KHOANG), len(TRO_TU), n // (len(HO[ho][0]) * 2 * len(TRO_TU)), len(CS)))
    print("doi chung vi/en %d (+ NGOAI %d); tong ca %d x %d che do"
          % (sum(c["ng"] != "ko" and not c.get("ngoai") for c in ca), sum(bool(c.get("ngoai")) for c in ca), len(ca),
             len(CHE_DO)))
    dat = sai = 0
    with ThreadPoolExecutor(max_workers=2) as ex:
        kqs = dict(zip(CHE_DO, ex.map(lambda dw: chay(CAY, ca, dw), CHE_DO)))
    for dw in CHE_DO:
        pl = phan_loai(ca, kqs[dw])
        in_che_do(ca, pl, "THAT", dw)
        in_ngoai(ca, kqs[dw], dw)
        dat += sum(not v for v in pl.values())
        sai += sum(bool(v) for v in pl.values())
    sai_lach = 0
    if "--khong-lach" not in sys.argv:
        tmp = tempfile.mkdtemp(prefix="b110_lach_")
        try:
            bans = {}
            chon = sys.argv[sys.argv.index("--ban") + 1].split(",") if "--ban" in sys.argv else None
            for ten in [x for x in ("V0", "V1", "V2", "V3", "V4", "V5") if not chon or x in chon]:
                try:
                    bans[ten] = tao_ban(ten, tmp)
                except RuntimeError as e:
                    print("SAI  ban sao %s: %s" % (ten, e))
                    sai_lach += 1
            viec = [(ten, dw) for ten in bans for dw in CHE_DO]
            with ThreadPoolExecutor(max_workers=6) as ex:
                kq = dict(zip(viec, ex.map(lambda v: chay(bans[v[0]], ca, v[1]), viec)))
            for ten in bans:
                pls = {dw: phan_loai(ca, kq[(ten, dw)]) for dw in CHE_DO}
                ok, ly = kiem_ban(ten, ca, pls)
                print("%s ban sao %s: %s" % ("ok  " if ok else "SAI ", ten, ly))
                if not ok:
                    sai_lach += 1
                    for dw in CHE_DO:
                        in_che_do(ca, pls[dw], ten, dw, in_ca=(ten == "V0"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print("DAT=%d SAI=%d (%d ca x %d che do, cay %s); ban sao lach sai %d"
          % (dat, sai, len(ca), len(CHE_DO), CAY, sai_lach))
    print("%s — %d loi (%d ca)" % ("CO LOI" if (sai or sai_lach) else "DAT", sai + sai_lach, dat + sai))
    return 1 if (sai or sai_lach) else 0


if __name__ == "__main__":
    if os.environ.get("B110_CON"):
        con()
    else:
        sys.exit(main())
