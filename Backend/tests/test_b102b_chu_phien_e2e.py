# -*- coding: utf-8 -*-
"""B102b (dieu kien 1a) — DAU-CUOI /analyze voi PLANNER THAT: khoa chu phien `session:<sid>:chu` co duoc ghi khong,
va B gui sid cua A co bi chuyen sang sid moi khong.

Khac test_b68_chu_phien (planner gia, khong chot ke hoach): o day planner THAT chay, MES gia o tang THAP NHAT cua httpx
(httpx.AsyncHTTPTransport.handle_async_request / HTTPTransport.handle_request, host *.invalid, nhu test_bai54_v7_chap_nhan)
tra >0 dong, LLM gia (khong Groq), Redis gia dang STORE (RC.get/set/delete), DB tat (nhanh `DB tat` cua phien_hop_le:
khong khoa chu thi B DUOC dung tiep sid cua A -> chi co khoa chu moi chan duoc B).

Bat bien kiem (moi cau trong CAU, luot A voi userId A):
  1  luot co dong > 0 va planner da chot ke hoach (khong loi): STORE co `session:<sid>:chu` = {"u": A}.
  2  B (userId B) gui sid cua A -> session_id tra ve != sid A, khong them khoa chu moi cho sid A (chu van la A).
  3  A gui lai sid cua minh -> van dung sid A.
  4  MES that su duoc goi (so request >0): neu stub khong kich hoat thi cau do bi bao SAI (khong im lang bo qua).
Dot bien (chay lai bat bien 1+2 tren ban sao mkdtemp): bo `_luu_ngu_canh_luot` khoi finally (khong ai ghi khoa chu) -> 1 va 2 DO.

Chay: cd Backend && ../.venv/bin/python tests/test_b102b_chu_phien_e2e.py   (BAI_CAY=<thu muc Backend khac> de chay cay khac)
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CAY = os.environ.get("B102B_CAY") or BACKEND
A, B = "nguoi.a@dongjin.vn", "nguoi.b@dongjin.vn"
CAU = [
    ("oee", "OEE theo line TMS hôm qua", "vi", "TMS"),
    ("nhapkho", "nhập kho hôm qua", "vi", "TMS"),
    ("tonkho", "tồn kho hiện tại", "vi", "TMS"),
    ("canbang", "cân đối vật tư tuần này", "vi", "TMS"),
    ("lich", "lịch sản xuất tuần này", "vi", "TMS"),
    ("oee_en", "OEE by line yesterday", "en", "DJVN"),
]


def con():
    """Tien trinh con: dung app trong CAY, chay tung cau, in 'Q\\t<json>'."""
    for k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
            "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "EXTERNAL_API_FEATURE_CODE",
            "EXTERNAL_API_PREFIX", "MES_MAX_CONCURRENCY"]:
        os.environ.pop(k, None)
    os.environ.update({
        "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
        "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                             "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
        "EXTERNAL_API_TOKEN": "dichvu-gia-b102b", "OEE_API_TOKEN": "dichvu-gia-b102b", "DW_READ_ENABLED": "0",
        "REDIS_ENABLED": "false", "API_KEYS": "khoa-api-sun-b102b", "RATE_LIMIT": "100000",
        "ALLOW_ORIGINS": "http://localhost", "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true",
        "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b102b:x@127.0.0.1:1/khong_co",
        "EXTERNAL_API_RETRIES": "1", "PROD_TABLE_REAL_OEE": "true",
    })
    sys.path.insert(0, CAY)
    # 1B gate F: the current tree has one brain (one faked selector call per question); an old tree (B102B_CAY) keeps
    # the legacy path
    if not os.path.exists(os.path.join(CAY, "app", "planner", "turn_record.py")):
        os.environ["TOOL_SCHEMA_ENABLED"] = "false"
    import _fake_selector as fs
    import httpx
    CAP = []

    def ghi(request):
        CAP.append(request.url.path)
        return httpx.Response(200, json={"data": {"content": [{"itemCode": "X", "qty": 1}], "totalPages": 1,
                                                  "totalElements": 1}}, request=request)

    async def _async(self, request):
        return ghi(request)

    def _sync(self, request):
        return ghi(request)
    httpx.AsyncHTTPTransport.handle_async_request = _async
    httpx.HTTPTransport.handle_request = _sync

    from fastapi.testclient import TestClient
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
        STORE[key] = json.loads(json.dumps(value))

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

    async def _cam(payload, timeout):
        if fs.is_selector_call(payload):
            print("UNPLANNED selector question: %r" % fs.question_of(payload), file=sys.stderr)
        raise RuntimeError("b102b: khong Groq")

    # The ticket a correct LLM returns per question (flat ticket shape of
    # test_e138r3v4_analyze_e2e.py; to_legacy_obj converts it before the
    # frame check and validation). Periods keep the verbatim substrings;
    # the factory comes from the request context unless the ticket names
    # it. Receipts need their scope: bare "nhap kho" is a purchase receipt
    # (pham_vi loai_nhap "mua", as in test_b62_token_gia.py), otherwise
    # the warehouse service asks back thieu_loai_nhap and no MES call runs.
    def ticket(tool, factory="", factory_words="", period=None, metrics=None, split=None, scope=None):
        return {"loai_cau": "du_lieu", "cong_cu": tool, "chi_so": list(metrics or []), "y_dinh": "",
                "nha_may": factory, "nha_may_nguyen_van": factory_words,
                "thoi_gian": dict(period or {"kieu": "", "nguyen_van": ""}),
                "doi_tuong": [], "pham_vi": list(scope or []), "chia_theo": list(split or []),
                "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
                "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
                "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
                "nguong": {"che_do": "", "nguyen_van": []},
                "tham_chieu": "khong", "thieu": [], "chua_hieu": []}

    _yesterday = fs.calendar("hôm qua", "ngay", "truoc")
    _this_week = fs.calendar("tuần này", "tuan", "nay")
    PLANS = {
        "OEE theo line TMS hôm qua": ticket("oee", "TMS", "TMS", _yesterday, ["oee"], ["line"]),
        "nhập kho hôm qua": ticket("nhap_kho", "", "", _yesterday, [], [],
                                   [{"khoa": "loai_nhap", "gia_tri": "mua", "nguyen_van": "nhập kho"}]),
        "tồn kho hiện tại": ticket("ton_kho", "", "", fs.calendar("hiện tại", "ngay", "nay"), ["ton_kho"]),
        "cân đối vật tư tuần này": ticket("can_doi_vat_tu", "", "", _this_week),
        "lịch sản xuất tuần này": ticket("lich_san_xuat", "", "", _this_week),
        "OEE by line yesterday": ticket("oee", "", "", fs.calendar("yesterday", "ngay", "truoc"), ["oee"], ["line"]),
    }


    async def _none(**kw):
        return None

    async def _pt(**kw):
        return "nhan xet gia"

    async def _rd_none(*a, **k):
        return None
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = _cam
    if os.environ["TOOL_SCHEMA_ENABLED"] == "true":
        fs.install(lambda q: PLANS.get(q))
    synthesis.generate_analysis = _pt
    appmod.context_manager = _Ctx()
    history.record_exchange = _none
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
    supply_service.SupplyService._read_dw = staticmethod(_rd_none)
    RC.get, RC.set, RC.delete = st_get, st_set, st_del
    ts.ENABLED = True  # one brain: the selector must run; False made select() return None
    client = TestClient(appmod.app, raise_server_exceptions=False)
    HDR = {"Authorization": "Bearer " + os.environ["API_KEYS"]}

    def hoi(sid, uid, cau, loc, fc):
        body = {"input": cau, "context": {"locale": loc, "factoryCode": fc, "mesToken": "tok-" + uid, "userId": uid}}
        if sid:
            body["context"]["session_id"] = sid
        r = goi_analyze(client, "/analyze", json=body, headers=HDR)
        try:
            return r.status_code, r.json()
        except Exception:  # noqa: BLE001
            return r.status_code, {}

    for nhan, cau, loc, fc in CAU:
        STORE.clear()
        mes_gateway._mem_cache.clear()
        mes_gateway._flight_locks.clear()
        mes_gateway._semaphore = None
        supply_service._token_cache.clear()
        if oee_service._service is not None:
            oee_service._service._cache.clear()
        CAP.clear()
        sid = "s-" + nhan
        code, b = hoi(sid, A, cau, loc, fc)
        n_mes = len(CAP)
        chu = STORE.get("session:%s:chu" % sid)
        code_b, bb = hoi(sid, B, cau, loc, fc)
        chu_sau_b = STORE.get("session:%s:chu" % sid)
        code_a2, ba2 = hoi(sid, A, cau, loc, fc)
        print("Q\t" + json.dumps({"nhan": nhan, "code": code, "error": b.get("error"), "n_mes": n_mes, "sid_tra_ve_a": b.get("session_id"),
                                  "chu": chu, "code_b": code_b, "sid_b": bb.get("session_id"), "chu_sau_b": chu_sau_b,
                                  "code_a2": code_a2, "sid_a2": ba2.get("session_id")}, ensure_ascii=False), flush=True)
    print("XONG", flush=True)


def chay(cay):
    env = dict(os.environ, B102B_CON="1", B102B_CAY=cay)
    p = subprocess.run([sys.executable, os.path.abspath(__file__)], env=env, capture_output=True, text=True, timeout=300)
    kq = {}
    for dong in p.stdout.splitlines():
        if dong.startswith("Q\t"):
            d = json.loads(dong[2:])
            kq[d["nhan"]] = d
    return kq, p


def cham(kq, ten):
    sai = 0
    for nhan, _c, _l, _f in CAU:
        d = kq.get(nhan)
        if d is None:
            print("SAI  %s %s: khong chay duoc" % (ten, nhan))
            sai += 1
            continue
        sid = "s-" + nhan
        ok = [
            ("4 MES that su duoc goi (n_mes>0)", d["n_mes"] > 0),
            ("0 luot A 200 khong loi", d["code"] == 200 and not d["error"]),
            ("1 khoa chu = {'u': A} sau luot A", d["chu"] == {"u": A}),
            ("2 B gui sid cua A -> sid tra ve != sid A", d["code_b"] == 200 and d["sid_b"] and d["sid_b"] != sid),
            ("2 chu sid A van la A sau luot B", d["chu_sau_b"] == {"u": A}),
            ("3 A gui lai sid cua minh -> van sid A", d["sid_a2"] == sid),
        ]
        for m, c in ok:
            if c:
                print("ok   %s %s: %s" % (ten, nhan, m))
            else:
                sai += 1
                print("SAI  %s %s: %s | %s" % (ten, nhan, m, json.dumps(d, ensure_ascii=False)[:400]))
    return sai


def main():
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    kq, p = chay(CAY)
    sai = cham(kq, "THAT")
    if not kq:
        print(p.stdout[-1500:], p.stderr[-1500:])
    # dot bien: bo viec ghi chu phien khoi finally -> bat bien 1+2 phai DO
    tmp = tempfile.mkdtemp(prefix="b102b_e2e_")
    try:
        cay = os.path.join(tmp, "Backend")
        shutil.copytree(CAY, cay, ignore=shutil.ignore_patterns("__pycache__", ".git", "tests", "*.pyc"))
        # the owner mark is written at two places under 1B.4 (turn_record.save and the table write in app.py): the mutant
        # drops every writer, so the invariant must go red for each question
        n = 0
        for rel in (("app", "app.py"), ("app", "planner", "turn_record.py")):
            f = os.path.join(cay, *rel)
            src = open(f, encoding="utf-8").read()
            k = src.count("set_chu_phien(")
            n += k
            open(f, "w", encoding="utf-8").write(src.replace("set_chu_phien(", "_b102b_khong_ghi("))
        print("info set_chu_phien( o app.py + turn_record.py:", n)
        kq2, _ = chay(cay)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    dot_do = [nhan for nhan, *_ in CAU if kq2.get(nhan) and kq2[nhan]["chu"] != {"u": A}]
    print("%s dot bien (bo ghi chu phien) lam bat bien do o: %s" % ("ok  " if len(dot_do) == len(CAU) else "SAI ", dot_do))
    if len(dot_do) != len(CAU):
        sai += 1
    print("%s — %d sai" % ("HONG" if sai else "DAT", sai))
    # GS E859: last line is the score run_all._verdict reads (unit=True).
    _tong = len(CAU) * 6 + 1  # 6 conditions per question + the built-in mutant check
    print("Passed: %d/%d" % (_tong - sai, _tong))
    return 1 if sai else 0


if __name__ == "__main__":
    if os.environ.get("B102B_CON"):
        con()
    else:
        sys.exit(main())
