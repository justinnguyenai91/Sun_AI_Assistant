"""BAI 54 v5c: QUET DONG loi khai bao nguoi hoi — BAO DAM CHINH cua "loi khai bao -> MOT ham chung".

Vi sao bo nay (khong phai them luat AST): luat tinh R1-R6 (test_bai54_v5) kiem CHU cua ma; cung mot hanh vi nuot loi
viet duoc bang vo so hinh (getattr / partial / bien / lambda / dict / to_thread / suppress / gather / finally /
isinstance->return...) nen luat chu khong bao gio du (tester v5b: 24 hinh lot). Bo nay do HANH VI tai CHINH diem doc:

  Boc  than cua CHINH doi tuong ham auth_plan.token_nguoi_hoi (doi __code__, khong doi thuoc tinh module) -> MOI tham
       chieu (from-import, getattr, partial, bien, dict, closure, to_thread) deu qua moc. Khong co danh sach tay.
  Dem  hai so: (a) lan doc qua moc (+ vi tri goi trong app/, chi de bao do phu); (b) lan doc THO _NGUOI_HOI.get() qua
       proxy ContextVar. Moi lan doc tho phai thuoc mot ham doc da biet (tap ham doc lay TU DONG theo co_names trong
       auth_plan). DO khi: doc tho ngoai ham doc / ham doc moi chua phan loai / lan doc k khong duoc tiem / vi tri doc
       thay o luot nen chua duoc tiem.
  Tiem moi cau x moi k x {ChuaKhai, Tron, TokenHong co token, TokenHong che do dich vu}: ham chung
       app._tra_loi_loi_khai_bao duoc goi DUNG MOT LAN voi CHINH doi tuong loi da tiem; phan hoi no_permission /
       mes_unauthorized (200, cau khong rong) hoac 500 internal_error co request_id. Khong 500 tran, khong nuot, khong rong.
  Duong /analyze that (TestClient, MES gia ghi header), TMS + DJVN, vi/en/ko, kho tat + kho bat.
  Nen  token A -> moi luot MES mang A; khai hong that -> 0 luot MES (bat moi duong dung header khong qua khai bao).
  P    tham so token khong thang khai bao: authorization + _headers cua moi service co _headers (tim tu dong).
  M    dot bien (BAI54QD_DOT=1, chay sau commit, ban chep mkdtemp): moi hinh nuot gian tiep phai DO o bo nay.

Chia cau cho BAI54QD_SONG_SONG tien trinh con (mac dinh 4), moi tien trinh mot TestClient rieng.
Chay: cd Backend && ../.venv/bin/python tests/test_bai54_quet_dong.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CAY = os.environ.get("BAI54QD_CAY") or BACKEND
VIEC = os.environ.get("BAI54QD_VIEC")  # "i/n" -> tien trinh con thu i

# (cau, locale, nha may, kho bat): phu OEE / san luong (ghep OEE) / nhap kho / ton / loi / may / can doi vat tu, ca
# hai nha may, ba ngon ngu, them nhom doc kho bat (supply _dw_checked + token_ok chay song song).
JOBS = [
    ("OEE theo line TMS hôm qua", "vi", "TMS", False),
    ("sản lượng theo line TMS hôm qua", "vi", "TMS", False),
    ("nhập kho hôm qua", "vi", "TMS", False),
    ("tồn kho hiện tại", "vi", "TMS", False),
    ("lỗi tháng này theo line", "vi", "TMS", False),
    ("máy MC-01 hôm qua chạy thế nào", "vi", "TMS", False),
    ("cân đối vật tư tuần này", "vi", "TMS", False),
    ("OEE by line yesterday", "en", "DJVN", False),
    ("어제 OEE 라인별", "ko", "DJVN", False),
    ("inventory by line now", "en", "DJVN", False),
    ("goods receipt yesterday DJVN", "en", "DJVN", False),
    ("sản lượng theo line DJVN hôm qua", "vi", "DJVN", False),
    ("tồn kho tháng 9/2026", "vi", "TMS", True),
    ("inventory by line September 2026", "en", "DJVN", True),
    ("cân đối vật tư tháng 9/2026", "vi", "TMS", True),
]

fails = 0
total = 0
SAI_TEN = []


def check(name, cond, info=None):
    global fails, total
    total += 1
    if cond:
        print("ok  ", name)
    else:
        fails += 1
        SAI_TEN.append(name)
        print("SAI ", name, "" if info is None else "| %s" % (str(info)[:300],))


# ======================================================================= tien trinh con: quet dong that
def tien_trinh_con(idx, so):  # noqa: C901 - mot kich ban tuan tu, tach nho chi lam roi
    import asyncio
    import inspect
    import threading
    import traceback
    import types

    A = "NGUOIA-gia-b54qd-q1w2e3r4t5"
    B = "NGUOIB-gia-b54qd-y6u7i8o9p0"
    SVC = "DICHVU-gia-b54qd-a9s8d7f6g5"
    for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
            "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "EXTERNAL_API_FEATURE_CODE",
            "EXTERNAL_API_PREFIX", "MES_MAX_CONCURRENCY"]:
        os.environ.pop(_k, None)
    os.environ.update({
        "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
        "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                             "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
        "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
        "API_KEYS": "khoa-api-sun-b54qd", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
        "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "false", "DATABASE_ENABLED": "false",
        "DATABASE_URL": "postgresql://b54qd:x@127.0.0.1:1/khong_co", "EXTERNAL_API_RETRIES": "1",
        "PROD_TABLE_REAL_OEE": "true",
    })
    sys.path.insert(0, CAY)
    import httpx

    CAP = []

    async def _mes(req):
        CAP.append({"host": req.url.host, "path": req.url.path, "auth": req.headers.get("authorization")})
        return httpx.Response(200, json={"data": {"content": [{"itemCode": "X", "qty": 1}], "totalPages": 1,
                                                  "totalElements": 1}})

    _Goc = httpx.AsyncClient
    httpx.AsyncClient = lambda *a, **kw: _Goc(*a, **{**{k: v for k, v in kw.items() if k != "transport"},
                                                     "transport": httpx.MockTransport(_mes)})

    from fastapi.testclient import TestClient

    from app import app as appmod
    from app import history
    from app.adapters import auth_plan, mes_gateway, mes_token, oee_service, supply_service
    from app.ai import groq_keys, llm_router, synthesis

    CK, TRON, HONG = auth_plan.ChuaKhaiNguoiHoi, auth_plan.TronNguoiHoi, mes_token.TokenHong
    BA, BS = "Bearer " + A, "Bearer " + SVC

    def kq(ten, ok, info=None):
        print("KQ\t" + json.dumps({"ten": ten, "ok": bool(ok), "info": None if info is None else str(info)[:300]},
                                  ensure_ascii=False), flush=True)

    # --- khong Groq / DB / lich su that (chi do duong khai bao -> MES -> phan hoi)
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
        raise RuntimeError("b54qd: khong Groq")

    async def _intent(query):
        return {"intent": "statistic", "source": "b54qd"}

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
    supply_service.SupplyService._read_dw = staticmethod(_rd_none)  # kho bat: khong cham kho / DB that

    # ------------------------------------------------------------------ moc tai diem doc
    S = {}
    TL = threading.local()

    def _moi(k=0, exc=None):
        S.update(n=0, k=k, exc=exc, da_nem=False, vt=[], vt_nem=None, ngoai=[], doc={})

    _moi()

    def _ngan():
        st = getattr(TL, "st", None)
        if st is None:
            st = TL.st = []
        return st

    def _trong(ten, fn, *a, **k):
        st = _ngan()
        st.append(ten)
        try:
            return fn(*a, **k)
        finally:
            st.pop()

    def _vi_tri():
        # chi de BAO do phu (vi tri goi gan nhat trong app/, tru auth_plan); khong dung de quyet ai hoi
        for fr in reversed(traceback.extract_stack(limit=60)[:-2]):
            f = fr.filename.replace(os.sep, "/")
            if "/app/" in f and not f.endswith("/app/adapters/auth_plan.py"):
                return "%s:%s" % (f[f.rindex("/app/") + 1:], fr.name)
        return "?"

    class _CVDem:
        """Proxy ContextVar khai bao: dem lan doc THO; doc ngoai moi ham doc da biet = diem doc lot moc."""

        def __init__(self, cv):
            self._cv = cv

        def get(self, *a):
            st = _ngan()
            if st:
                S["doc"][st[-1]] = S["doc"].get(st[-1], 0) + 1
            else:
                S["ngoai"].append(_vi_tri())
            return self._cv.get(*a)

        def set(self, v):
            return self._cv.set(v)

        def reset(self, t):
            return self._cv.reset(t)

    def _ten_trong(code):
        s = set(code.co_names)
        for c in code.co_consts:
            if isinstance(c, types.CodeType):
                s |= _ten_trong(c)
        return s

    # Tap ham doc khai bao: TU DONG (moi ham cua auth_plan co ten _NGUOI_HOI trong ma). Phan loai: "tiem" = tra loi "ai
    # hoi" cho luot MES (tiem loi o day); "khai" = khai / ha / chu dong dich vu; "chon_cau" = ham chung chon cau tra loi.
    PHAN_LOAI = {"token_nguoi_hoi": "tiem", "gan_nguoi_hoi": "khai", "ha_nguoi_hoi": "khai", "dich_vu": "khai",
                 "nguoi_hoi_gui_token": "chon_cau"}
    DOC = {}
    for ten, obj in list(vars(auth_plan).items()):
        f = getattr(obj, "__wrapped__", obj)
        if (isinstance(f, types.FunctionType) and f.__module__ == auth_plan.__name__
                and "_NGUOI_HOI" in _ten_trong(f.__code__)):
            DOC[ten] = f
    kq("K tap ham doc khai bao (tu co_names) == tap da phan loai %s" % sorted(PHAN_LOAI), set(DOC) == set(PHAN_LOAI),
       {"moi_chua_phan_loai": sorted(set(DOC) - set(PHAN_LOAI)), "mat": sorted(set(PHAN_LOAI) - set(DOC))})

    def _boc_gen(ten, g):
        # generator cua contextmanager (dich_vu): moi buoc chay trong ngan "ten" de lan doc tho tinh dung ham
        try:
            v = _trong(ten, next, g)
        except StopIteration:
            return
        while True:
            try:
                x = yield v
            except GeneratorExit:
                g.close()
                raise
            except BaseException as e:  # noqa: BLE001 - chuyen nguyen loi vao generator goc
                try:
                    v = _trong(ten, g.throw, e)
                except StopIteration:
                    return
            else:
                try:
                    v = _trong(ten, g.send, x)
                except StopIteration:
                    return

    def _moc_tiem(than):
        def goi():
            S["n"] += 1
            vt = _vi_tri()
            S["vt"].append(vt)
            if S["k"] and S["n"] == S["k"]:
                S["da_nem"] = True
                S["vt_nem"] = vt
                raise S["exc"]
            return _trong("token_nguoi_hoi", than)
        return goi

    def _cau(*a, _b54qd=None, **k):  # ban dap: ma moi cua CHINH doi tuong ham doc khai bao
        return _b54qd(*a, **k)

    for ten, f in DOC.items():
        than = types.FunctionType(f.__code__, f.__globals__, f.__name__ + "_than", f.__defaults__, f.__closure__)
        than.__kwdefaults__ = f.__kwdefaults__
        if PHAN_LOAI.get(ten) == "tiem":
            goi = _moc_tiem(than)
        elif inspect.isgeneratorfunction(f):
            goi = (lambda _t, _n: (lambda *a, **k: _boc_gen(_n, _t(*a, **k))))(than, ten)
        else:
            goi = (lambda _t, _n: (lambda *a, **k: _trong(_n, _t, *a, **k)))(than, ten)
        f.__code__ = _cau.__code__
        f.__defaults__ = None
        f.__kwdefaults__ = {"_b54qd": goi}
    auth_plan._NGUOI_HOI = _CVDem(auth_plan._NGUOI_HOI)

    # Ham chung: ghi CHINH doi tuong loi di toi (handler ngoai cung goi qua ten module -> qua ban boc nay)
    GOI_CHUNG = []
    _goc_chung = appmod._tra_loi_loi_khai_bao

    async def _chung(e, **kw):
        GOI_CHUNG.append(e)
        return await _goc_chung(e, **kw)
    appmod._tra_loi_loi_khai_bao = _chung

    client = TestClient(appmod.app, raise_server_exceptions=False)
    HDR = {"Authorization": "Bearer " + os.environ["API_KEYS"]}

    def reset():
        CAP.clear()
        GOI_CHUNG.clear()
        mes_gateway._mem_cache.clear()
        mes_gateway._flight_locks.clear()
        mes_gateway._semaphore = None
        supply_service._token_cache.clear()
        if oee_service._service is not None:
            oee_service._service._cache.clear()

    def hoi(cau, loc, fc, them):
        ctx = {"locale": loc, "factoryCode": fc}
        ctx.update(them)
        r = client.post("/analyze", json={"input": cau, "context": ctx}, headers=HDR)
        try:
            return r.status_code, r.json()
        except Exception:  # noqa: BLE001
            return r.status_code, {}

    def dau_ra_dung(code, b, mong):
        if mong == "internal_error":
            return code == 500 and b.get("error") == "internal_error" and bool(b.get("request_id"))
        return (code == 200 and b.get("error") == mong and bool((b.get("chat_text") or "").strip())
                and "error_ly_do" not in b)

    VT_NEN, VT_TIEM = {}, {}
    TIEM = (("ChuaKhai", lambda: CK(), "nguoi"), ("Tron", lambda: TRON("b54qd tiem"), "nguoi"),
            ("TokenHong", lambda: HONG(), "nguoi"), ("TokenHong", lambda: HONG(), "dv"))

    def chay_cau(cau, loc, fc, dw):
        os.environ["DW_READ_ENABLED"] = "1" if dw else "0"
        nhan = "%s %s %s%s" % (fc, loc, cau[:24], " (kho bat)" if dw else "")
        nen = {}
        for che_do, them, dung in (("nguoi", {"mesToken": A}, BA), ("dv", {}, BS)):
            reset()
            _moi()
            code, b = hoi(cau, loc, fc, them)
            nen[che_do] = (S["n"], list(S["vt"]))
            for v in S["vt"]:
                VT_NEN[v] = VT_NEN.get(v, 0) + 1
            kq("N %s nen %s: 200 khong loi, moi luot MES mang dung %s, khong qua ham chung" % (
                nhan, che_do, "token A" if che_do == "nguoi" else "token dich vu"),
               code == 200 and not b.get("error") and all(c["auth"] == dung for c in CAP) and not GOI_CHUNG,
               (code, b.get("error"), sorted({str(c["auth"])[:14] for c in CAP}), len(GOI_CHUNG)))
            kq("N %s nen %s: doc khai bao >= 1 lan (%d), moi lan doc tho thuoc ham doc da biet" % (
                nhan, che_do, S["n"]), S["n"] >= 1 and not S["ngoai"], S["ngoai"][:5])
        reset()
        _moi()
        code, b = hoi(cau, loc, fc, {"mesToken": "a b"})
        kq("H %s: khai hong that -> 0 luot MES, no_permission qua ham chung (TokenHong)" % nhan,
           not CAP and len(GOI_CHUNG) == 1 and isinstance(GOI_CHUNG[0], HONG) and dau_ra_dung(code, b, "no_permission")
           and not S["ngoai"], (code, b.get("error"), len(CAP), [type(x).__name__ for x in GOI_CHUNG]))
        for ten, mk, che_do in TIEM:
            n, vts = nen[che_do]
            mong = "internal_error" if ten != "TokenHong" else ("no_permission" if che_do == "nguoi" else "mes_unauthorized")
            them = {"mesToken": A} if che_do == "nguoi" else {}
            khong_no, da_tiem = [], set()
            for k in range(1, n + 1):
                exc = mk()
                reset()
                _moi(k, exc)
                code, b = hoi(cau, loc, fc, them)
                if not S["da_nem"]:
                    khong_no.append(k)
                    continue
                da_tiem.add(S["vt_nem"])
                VT_TIEM[S["vt_nem"]] = VT_TIEM.get(S["vt_nem"], 0) + 1
                ok = (len(GOI_CHUNG) == 1 and GOI_CHUNG[0] is exc and dau_ra_dung(code, b, mong) and not S["ngoai"])
                kq("I %s k=%d/%d @%s: nem %s (%s) -> %s qua ham chung, khong nuot" % (
                    nhan, k, n, S["vt_nem"], ten, che_do, mong), ok,
                   (code, b.get("error"), [type(x).__name__ for x in GOI_CHUNG],
                    bool(GOI_CHUNG) and GOI_CHUNG[0] is exc, (b.get("chat_text") or "")[:40], S["ngoai"][:3]))
            kq("C %s %s (%s): moi lan doc k=1..%d deu duoc tiem" % (nhan, ten, che_do, n), not khong_no, khong_no)
            kq("C %s %s (%s): moi vi tri doc thay o luot nen (%d) deu duoc tiem" % (nhan, ten, che_do, len(set(vts))),
               set(vts) <= da_tiem, sorted(set(vts) - da_tiem))
        os.environ["DW_READ_ENABLED"] = "0"

    def tham_do_tham_so():
        # P: tham so token KHONG thang khai bao (duong /analyze luon truyen None nen M10 khong lo qua e2e)
        def _ket(ctx, fn):
            try:
                with auth_plan.nguoi_hoi(ctx):
                    return fn(), None
            except Exception as e:  # noqa: BLE001
                return None, e
        r, e = _ket({"mesToken": A}, lambda: auth_plan.authorization(SVC, B))
        kq("P khai A, authorization(dich vu, token=B) -> TronNguoiHoi", isinstance(e, TRON), (r, e))
        r, e = _ket({"mesToken": A}, lambda: auth_plan.authorization(SVC, None))
        kq("P khai A, authorization(dich vu, None) -> Bearer A", r == BA and e is None, (r, e))
        r, e = _ket({"mesToken": "a b"}, lambda: auth_plan.authorization(SVC, A))
        kq("P khai hong, authorization(dich vu, token=A) -> TokenHong (khong dung A)", isinstance(e, HONG), (r, e))
        r, e = _ket({}, lambda: auth_plan.authorization(SVC, B))
        kq("P khai khong token, authorization(dich vu, token=B) -> TronNguoiHoi", isinstance(e, TRON), (r, e))
        # moi service co _headers: tim tu dong (lop co _headers + ham get_* tra lop do) trong MOI module app/adapters co
        # "def _headers" (nap ca module chua duoc cau nao cua tien trinh nay cham toi -> khong phu thuoc chia viec)
        import importlib
        thu_muc = os.path.join(CAY, "app", "adapters")
        for fn_ in sorted(os.listdir(thu_muc)):
            if fn_.endswith(".py") and "def _headers" in open(os.path.join(thu_muc, fn_), encoding="utf-8").read():
                importlib.import_module("app.adapters." + fn_[:-3])
        svcs = []
        for mn in sorted(m for m in sys.modules if m.startswith("app.adapters.")):
            m = sys.modules[mn]
            lops = {v.__name__ for v in vars(m).values() if isinstance(v, type) and v.__module__ == mn
                    and "_headers" in vars(v)}
            for an, fn in sorted(vars(m).items()):
                tra = getattr(fn, "__annotations__", {}).get("return") if callable(fn) else None
                if an.startswith("get_") and getattr(tra, "__name__", tra) in lops:
                    svcs.append(("%s.%s" % (mn.rsplit(".", 1)[1], an), fn()))
        kq("P tim thay service co _headers: %s" % [s for s, _ in svcs], len(svcs) >= 1, [s for s, _ in svcs])
        for ten, s in svcs:
            r, e = _ket({"mesToken": A}, lambda: s._headers("/p", B))
            kq("P %s()._headers(path, token=B) duoi khai A -> TronNguoiHoi" % ten, isinstance(e, TRON), (r, e))
            r, e = _ket({"mesToken": A}, lambda: auth_plan.doc_header(s._headers("/p")))
            kq("P %s()._headers(path) duoi khai A -> Bearer A" % ten, r == BA and e is None, (r, e))

    for i, (cau, loc, fc, dw) in enumerate(JOBS):
        if i % so == idx:
            chay_cau(cau, loc, fc, dw)
    if idx == 0:
        tham_do_tham_so()
    print("VT\t" + json.dumps({"nen": VT_NEN, "tiem": VT_TIEM}, ensure_ascii=False), flush=True)
    print("XONG", flush=True)


# ======================================================================= dieu phoi: chia viec, gom ket qua
def dieu_phoi(cay):
    so = max(1, int(os.environ.get("BAI54QD_SONG_SONG") or 4))
    d = tempfile.mkdtemp(prefix="sun_b54qd_")
    try:
        procs = []
        for i in range(so):
            out, err = open(os.path.join(d, "%d.out" % i), "wb"), open(os.path.join(d, "%d.err" % i), "wb")
            env = {**os.environ, "BAI54QD_VIEC": "%d/%d" % (i, so), "BAI54QD_CAY": cay, "PYTHONIOENCODING": "utf-8"}
            env.pop("BAI54QD_DOT", None)
            procs.append((subprocess.Popen([sys.executable, os.path.join(cay, "tests", "test_bai54_quet_dong.py")],
                                           cwd=cay, env=env, stdout=out, stderr=err), out, err, i))
        vt_nen, vt_tiem = {}, {}
        for p, out, err, i in procs:
            p.wait(timeout=1500)
            out.close()
            err.close()
            txt = open(os.path.join(d, "%d.out" % i), encoding="utf-8", errors="replace").read()
            for ln in txt.splitlines():
                if ln.startswith("KQ\t"):
                    r = json.loads(ln[3:])
                    check(r["ten"], r["ok"], r["info"])
                elif ln.startswith("VT\t"):
                    v = json.loads(ln[3:])
                    for src, dst in ((v["nen"], vt_nen), (v["tiem"], vt_tiem)):
                        for k, c in src.items():
                            dst[k] = dst.get(k, 0) + c
            loi = open(os.path.join(d, "%d.err" % i), encoding="utf-8", errors="replace").read()
            check("tien trinh con %d/%d chay het (rc=0, co XONG)" % (i, so), p.returncode == 0 and "XONG" in txt,
                  (p.returncode, loi[-400:]))
        print("\nDO PHU: %d vi tri doc khai bao thay o luot nen (%d lan); %d vi tri da tiem (%d lan tiem)" % (
            len(vt_nen), sum(vt_nen.values()), len(vt_tiem), sum(vt_tiem.values())))
        for k in sorted(vt_nen):
            print("   %-60s nen %4d  tiem %4d" % (k, vt_nen[k], vt_tiem.get(k, 0)))
        check("C moi vi tri doc thay o luot nen deu duoc tiem (toan bo)", set(vt_nen) <= set(vt_tiem),
              sorted(set(vt_nen) - set(vt_tiem)))
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ======================================================================= M. dot bien san pham (BAI54QD_DOT=1, sau commit)
OEE_H = '            "Authorization": auth_plan.authorization(self._token, token),  # BAI 54 v4: MOT ham dung header\n'
OEE_H_MOI = '            "Authorization": _b54_h(self._token, token),\n'


def _oee_h(than):
    """Dot bien o oee._headers: ham _b54_h (than tuy hinh) thay loi goi authorization."""
    return [("app/adapters/oee_service.py", OEE_H, OEE_H_MOI),
            ("app/adapters/oee_service.py", "\nclass OeeService", "\ndef _b54_h(a, b):\n" + than + "\n\nclass OeeService")]


PL_LOI = ("        except _auth_plan.LOI_KHAI_BAO:\n"
          "            raise  # BAI 54 v4: chua khai / tron quyen la loi cua MA -> noi len, khong thanh ghi chu \"MES loi\"\n")
DOT = [
    ("D1 partial: functools.partial(authorization)() trong try/except Exception", _oee_h(
        "    import functools\n    try:\n        return functools.partial(auth_plan.authorization, a, b)()\n"
        "    except Exception:\n        return 'Bearer '\n")),
    ("D2 bien + lambda: lay = lambda: authorization(..); try: lay() except Exception", _oee_h(
        "    lay = lambda: auth_plan.authorization(a, b)  # noqa: E731\n    try:\n        return lay()\n"
        "    except Exception:\n        return 'Bearer '\n")),
    ("D3 contextlib.suppress(Exception) quanh authorization", _oee_h(
        "    import contextlib\n    h = 'Bearer '\n    with contextlib.suppress(Exception):\n"
        "        h = auth_plan.authorization(a, b)\n    return h\n")),
    ("D4 finally: return trong _headers", _oee_h(
        "    h = 'Bearer '\n    try:\n        h = auth_plan.authorization(a, b)\n    finally:\n        return h\n")),
    ("D5 asyncio.to_thread(self._headers) + except Exception o oee._fetch_all", [
        ("app/adapters/oee_service.py", "        headers = self._headers(path, token)\n",
         "        headers = await _b54_t(self._headers, path, token)\n"),
        ("app/adapters/oee_service.py", "\nclass OeeService",
         "\nasync def _b54_t(f, *a):\n    try:\n        return await asyncio.to_thread(f, *a)\n"
         "    except Exception:\n        return {}\n\n\nclass OeeService")]),
    ("D6 asyncio.gather(..., return_exceptions=True) o oee (loi -> [])", [
        ("app/adapters/oee_service.py", "        cal, loss_line, loss_mc, equip, po, pdef, scan = await asyncio.gather(\n",
         "        cal, loss_line, loss_mc, equip, po, pdef, scan = await _b54_g(\n"),
        ("app/adapters/oee_service.py", "\nclass OeeService",
         "\nasync def _b54_g(*cs):\n    rs = await asyncio.gather(*cs, return_exceptions=True)\n"
         "    return [[] if isinstance(r, BaseException) else r for r in rs]\n\n\nclass OeeService")]),
    ("D7 isinstance(e, LOI_KHAI_BAO) -> return response o planner._attach_real_oee", [
        ("app/planner/planner.py", PL_LOI,
         "        except Exception as _e_b54:\n            if isinstance(_e_b54, _auth_plan.LOI_KHAI_BAO):\n"
         "                return response\n            raise\n")]),
    ("D8 chu thu hai nhan loi qua __mro__ (khong ten TokenHong) o planner._attach_real_oee", [
        ("app/planner/planner.py", PL_LOI,
         "        except Exception as _e_b54:\n            if any(c.__name__.startswith('Token') or c.__name__.endswith('NguoiHoi')\n"
         "                   for c in type(_e_b54).__mro__):\n                return response\n            raise\n")]),
    ("D9 dict dispatch T['a']() + except Exception o oee._headers", _oee_h(
        "    T = {'a': auth_plan.authorization}\n    try:\n        return T['a'](a, b)\n"
        "    except Exception:\n        return 'Bearer '\n")),
    ("D10 bien cap module lay = auth_plan.token_nguoi_hoi, goi trong try/except Exception", _oee_h(
        "    try:\n        _b54_lay()\n    except Exception:\n        return 'Bearer '\n"
        "    return auth_plan.authorization(a, b)\n\n\n_b54_lay = auth_plan.token_nguoi_hoi\n")),
    ("M3 cu: getattr(auth_plan, 'authorization') + except Exception o oee._headers", _oee_h(
        "    try:\n        return getattr(auth_plan, 'authorization')(a, b)\n    except Exception:\n        return 'Bearer '\n")),
    ("M10 cu: tham so token thang khai bao (auth_plan.authorization)", [
        ("app/adapters/auth_plan.py",
         "    tok = token_nguoi_hoi()\n    if not mes_token.rong(token) and mes_token.clean(token) != tok:\n"
         "        raise TronNguoiHoi(\"token tham so khac nguoi hoi da khai\")\n",
         "    tok = token_nguoi_hoi() if mes_token.rong(token) else mes_token.clean(token)\n")]),
]


def chay_dot_bien():
    loc = os.environ.get("BAI54QD_LOC")

    def mot(m):
        ten, sua = m
        d = tempfile.mkdtemp(prefix="sun_b54qd_db_")
        try:
            dst = os.path.join(d, "Backend")
            shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "node_modules"))
            for f, cu, moi in sua:
                p = os.path.join(dst, f)
                s = open(p, encoding="utf-8").read()
                if s.count(cu) != 1:
                    return ten, None, "neo %d lan trong %s" % (s.count(cu), f)
                open(p, "w", encoding="utf-8").write(s.replace(cu, moi, 1))
            env = {k: v for k, v in os.environ.items() if not k.startswith("BAI54QD_")}
            env["BAI54QD_SONG_SONG"] = os.environ.get("BAI54QD_SONG_SONG_DOT") or "3"
            try:
                r = subprocess.run([sys.executable, os.path.join(dst, "tests", "test_bai54_quet_dong.py")], cwd=dst,
                                   env=env, capture_output=True, timeout=1800)
            except subprocess.TimeoutExpired:
                return ten, None, "qua 1800 s"
            out = r.stdout.decode("utf-8", "replace")
            sai = [ln for ln in out.splitlines() if ln.startswith("SAI ")]
            return ten, (r.returncode != 0 and len(sai) >= 1), "%d SAI; vi du: %s" % (len(sai), sai[0][:200] if sai else "-")
        finally:
            shutil.rmtree(d, ignore_errors=True)

    ds = [m for m in DOT if not loc or loc in m[0]]
    with ThreadPoolExecutor(int(os.environ.get("BAI54QD_DOT_SONG_SONG") or 3)) as ex:
        for ten, do, info in ex.map(mot, ds):
            check("M %s -> quet dong DO" % ten, bool(do), info)
            print("   dot bien %s: %s" % (ten.split()[0], info))


if __name__ == "__main__":
    if VIEC:
        i, n = (int(x) for x in VIEC.split("/"))
        tien_trinh_con(i, n)
        sys.exit(0)
    sys.stdout = __import__("io").TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    if os.environ.get("BAI54QD_DOT"):
        chay_dot_bien()
    else:
        dieu_phoi(CAY)
    print("\nTONG: %d ca, %d SAI" % (total, fails))
    for s in SAI_TEN:
        print("  SAI:", s)
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
