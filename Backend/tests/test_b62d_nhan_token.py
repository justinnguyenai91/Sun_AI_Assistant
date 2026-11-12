# -*- coding: utf-8 -*-
"""B62d — moi cho nuot MesAuthError o tang dich vu phai NEM LAI khi la loi TOKEN (401/601/TokenHong) de app.py gan nhan
(no_permission:token_het_han / token_hong); 403 (thieu quyen that) giu cach xu ly cu.

Truoc B62d 10 cho (hoi_sau x2, truy_vet x2, tra_kho, oee x2, defect, po, dem_serial) bat MesAuthError roi doi thanh "kho
loi" / "token bi tu choi" / roi lui ve API -> nguoi dung token het han khong duoc nhan het_han. truy_vet va dem_serial
chay NGOAI khoi try cua planner.execute nen raise thang se thanh 500: app.py gom khoi tra loi MesAuthError thanh closure
_tra_loi_mes_auth va goi tu ca 3 noi.

A. 10 cho x {401, 601 detail khac, TokenHong, 601 featureCode, 403}: 4 dau -> raise MesAuthError; 403 -> hanh vi cu.
B. /analyze (TestClient) cho truy_vet va dem_serial (+ planner): nhan trong error_code, khong 500, khong lo token.
C. Cho phu (lich ca, nha_may_co_quyen, ghep OEE): giu nuot + log co nhan, khong lo token.
D. Dot bien tren ban sao mkdtemp phai lam test nay DO.

0 Groq / 0 MES / 0 DB that. Chay: python tests/test_b62d_nhan_token.py (tu Backend).
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import contextlib
import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))

SVC = "TOK-OK-b62d-dich-vu-hop-le"
TOK_OK = "TOK-GIA-b62d-hop-le"
CAM = ("TOK-GIA-b62d", "TOK-OK-b62d")

for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + ["MES_FACTORY_ROUTES",
                                                                              "MES_FACTORY_API_CODES",
                                                                              "MES_API_TOKEN"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC,
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "TRA_KHO_CHAT": "1",
    "API_KEYS": "khoa-api-sun-b62d-khong-phai-mes", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b62d:x@127.0.0.1:1/khong_co",
})
sys.path.insert(0, BACKEND)

fails = 0
total = 0
SAI = []


def check(name, cond, muc=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        SAI.append((muc or name.split()[0], name))


def _chay_chinh():
    from fastapi.testclient import TestClient

    nhat_ky = io.StringIO()
    h = logging.StreamHandler(nhat_ky)
    h.setLevel(logging.DEBUG)
    logging.getLogger().addHandler(h)
    logging.getLogger().setLevel(logging.DEBUG)
    out_buf, err_buf = io.StringIO(), io.StringIO()

    from app.adapters import (dem_serial_service as dss, dw_reader, errors, mes_api_adapter, mes_token, oee_service,
                              supply_service, truy_vet_service as tvs)
    from app.adapters import hoi_sau_service, tra_kho_service
    from app import app as appmod
    from app import history
    from app.ai import groq_keys, llm_router, synthesis
    from app.planner import tool_selector as ts
    from app.usage import meter
    import _fake_selector as fs
    import _ticket as tk

    MesAuthError, TokenHong = errors.MesAuthError, mes_token.TokenHong

    # ---- bien the loi: (nhan, exception, la_token)
    def _bien_the():
        return [
            ("401", MesAuthError("/x", "unauthorized_invalid_token", status=401), True),
            ("601 detail khac", MesAuthError("/x", "token expired", status=601), True),
            ("TokenHong", TokenHong(), True),
            ("601 featureCode", MesAuthError("/x", "unauthorized_missing_feature_code", status=601), True),
            ("403", MesAuthError("/x", "forbidden", status=403), False),
        ]

    class _Svc:
        """supply_service gia: _token_ok / _dw_checked tra hoac nem tuy ca."""

        def __init__(self, tok=True, dw=None, nem_tok=None, nem_dw=None):
            self.tok, self.dw, self.nem_tok, self.nem_dw = tok, dw, nem_tok, nem_dw

        async def _token_ok(self, routing, token, thang):
            if self.nem_tok:
                raise self.nem_tok
            return self.tok

        async def _dw_checked(self, plan, routing, thang, read, period):
            if self.nem_dw:
                raise self.nem_dw
            return self.dw

    goc_get = supply_service.get_supply_service
    goc_enabled = dw_reader.enabled

    def _dat_svc(svc):
        supply_service.get_supply_service = lambda: svc
        dw_reader.enabled = lambda: True

    def _go_svc():
        supply_service.get_supply_service = goc_get
        dw_reader.enabled = goc_enabled

    def _chay(coro):
        lp = asyncio.new_event_loop()
        try:
            # BAI 54 v4: khai bao la nguon token DUY NHAT (plan["auth"] khong con thang) -> goi thang tung cho nhan loi
            # token = KHAI nguoi hoi TOK_OK (moi ke hoach o day deu mang TOK_OK nhu yeu cau co token)
            from app.adapters import auth_plan as _ap
            with _ap.nguoi_hoi({"mes_token": TOK_OK}):
                return lp.run_until_complete(coro)
        finally:
            lp.close()

    # ---- ke hoach toi thieu cho tung cho
    def plan_hs():
        return {"filters": {"factoryCode": "TMS", "chiSo": "loi", "lineCode": "LINE1",
                            "from": "2026-08-01", "to": "2026-08-02"},
                "auth": {"mes_token": TOK_OK}, "locale": "vi"}

    def plan_tv():
        return {"filters": {"factoryCode": "TMS"}, "args": {"chieu": "nguoc", "ten": "label_no", "ma": "ABC123"},
                "auth": {"mes_token": TOK_OK}, "locale": "vi"}

    def plan_tk():
        return {"filters": {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-02"},
                "auth": {"mes_token": TOK_OK}, "locale": "vi", "sql": "select 1"}

    def plan_oee():
        return {"filters": {"factoryCode": "TMS"}, "auth": {"mes_token": TOK_OK}}

    def ep_defect():
        return ({"template_id": "quality.process_defect.raw", "action": "statistic", "group_by": ["line"],
                 "filters": {"factoryCode": "TMS"}, "auth": {"mes_token": TOK_OK}},
                {"from": "2026-08-01", "to": "2026-08-02"})

    def ep_po():
        return ({"template_id": "prod.stat.line", "action": "statistic", "group_by": ["line"],
                 "filters": {"factoryCode": "TMS"}, "auth": {"mes_token": TOK_OK}},
                {"from": "2026-08-01", "to": "2026-08-02"})

    def _ket(coro_fn):
        """-> ('raise', exc) | ('ok', ket qua) | ('khac', exc)."""
        try:
            return "ok", _chay(coro_fn())
        except MesAuthError as e:
            return "raise", e
        except Exception as e:  # noqa: BLE001
            return "khac", e

    def _ten_loi(kq):
        return getattr(kq[1], "ly_do", None) if kq[0] == "khac" else None

    with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
        # ================= A. 10 cho =================
        adapter = mes_api_adapter.ApiDataAdapter()
        oee = oee_service.get_oee_service()

        # (nhan cho, muc, ham chay(svc) -> ket qua, ham xet hanh vi 403 (kq))
        def cho_1(exc):
            _dat_svc(_Svc(nem_tok=exc))
            return _ket(lambda: hoi_sau_service.chay(plan_hs()))

        def cho_2(exc):
            _dat_svc(_Svc(tok=True, nem_dw=exc))
            return _ket(lambda: hoi_sau_service.chay(plan_hs()))

        def cho_3(exc):
            _dat_svc(_Svc(nem_tok=exc))
            return _ket(lambda: tvs.chay(plan_tv()))

        def cho_4(exc):
            _dat_svc(_Svc(tok=True, nem_dw=exc))
            return _ket(lambda: tvs.chay(plan_tv()))

        def cho_5(exc):
            _dat_svc(_Svc(nem_tok=exc))
            return _ket(lambda: tra_kho_service.chay(plan_tk()))

        def cho_6(exc):
            _dat_svc(_Svc(nem_dw=exc))
            return _ket(lambda: oee._load_dw(plan_oee(), "TMS", "2026-08-01", "2026-08-02", "loss_machine", ["line"]))

        def cho_7(exc):
            _dat_svc(_Svc(nem_dw=exc))
            return _ket(lambda: oee._load_dw_oee(plan_oee(), "TMS", "2026-08-01", "2026-08-02", ["line"]))

        def cho_8(exc):
            _dat_svc(_Svc(nem_dw=exc))
            ep, ef = ep_defect()
            return _ket(lambda: adapter._defect_from_dw(ep, ef))

        def cho_9(exc):
            _dat_svc(_Svc(nem_dw=exc))
            ep, ef = ep_po()
            return _ket(lambda: adapter._po_from_dw(ep, ef))

        def cho_10(exc):
            # dem_serial: tai dung harness cua test_b66 (thay moi diem ra ngoai, 0 MES)
            ns = _b66()
            e = ns["Env"](ns["TRONG"], find=ns["tw"](), loi=exc)
            try:
                return "ok", e.run()
            except MesAuthError as x:
                return "raise", x
            except Exception as x:  # noqa: BLE001
                return "khac", x

        def _b66():
            src = open(os.path.join(HERE, "test_b66_dem_serial.py"), encoding="utf-8").read()
            src = src[:src.index("# ---- du lieu chuan")]
            src = src.replace('sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")', "")
            ns = {"__name__": "fixture_b66", "__file__": os.path.join(HERE, "test_b66_dem_serial.py")}
            exec(compile(src, "test_b66_dem_serial.py(fixture)", "exec"), ns)
            m = re.search(r"^TRONG = .*$", open(os.path.join(HERE, "test_b66_dem_serial.py"), encoding="utf-8").read(),
                          re.M)
            ns["TRONG"] = [ns["row"]("2026-10-19T12:04:00.000000Z"), ns["row"]("2026-10-19T12:30:00Z")]
            return ns

        def xet_403(muc, kq):
            """hanh vi cu khi 403."""
            if muc in ("1", "3", "5"):
                return kq[0] == "khac" and _ten_loi(kq) in ("token_tu_choi",)
            if muc in ("2", "4"):
                return kq[0] == "khac" and _ten_loi(kq) == "kho_loi"
            if muc in ("6", "7", "8", "9"):
                return kq == ("ok", None)
            if muc == "10":
                return kq[0] == "ok" and "chưa có quyền" in kq[1]["chat_text"] and kq[1]["rows"] == []
            return False

        CHO = [("1", cho_1), ("2", cho_2), ("3", cho_3), ("4", cho_4), ("5", cho_5),
               ("6", cho_6), ("7", cho_7), ("8", cho_8), ("9", cho_9), ("10", cho_10)]
        for muc, fn in CHO:
            for nhan, exc, la_tok in _bien_the():
                kq = fn(exc)
                _go_svc()
                if nhan == "TokenHong":
                    # BAI 54 v5 (doi ky vong, S2 duyet muc 1): TokenHong chi sinh tu KHAI BAO (MES that khong nem),
                    # thuoc LOI_KHAI_BAO -> noi len, khong lui API / khong nuot thanh log
                    check("A cho%s TokenHong -> noi len (duoc %s %r)" % (muc, kq[0], str(kq[1])[:40]),
                          kq[0] == "raise" and isinstance(kq[1], TokenHong), "A" + muc)
                    continue
                if la_tok and muc in ("6", "7", "8", "9"):
                    # B62d2: cho 6-9 la kiem token cho DUONG KHO co duong lui API (luat B09d): token bi tu choi thi bo
                    # ket qua kho va tra None de di duong API; API moi la noi bao nhan token_het_han that su.
                    # (B62d lam raise o day -> phan gia, vi API co the van nhan token nay.)
                    check("A cho%s %s -> lui duong API (None), khong raise (duoc %s %r)" % (muc, nhan, kq[0], str(kq[1])[:40]),
                          kq == ("ok", None), "A" + muc)
                elif la_tok:
                    check("A cho%s %s -> raise MesAuthError (duoc %s %s)" % (muc, nhan, kq[0], type(kq[1]).__name__),
                          kq[0] == "raise", "A" + muc)
                else:
                    check("A cho%s %s -> hanh vi cu (duoc %s %r)" % (muc, nhan, kq[0], str(kq[1])[:60]),
                          xet_403(muc, kq), "A" + muc)

        # helper
        e403 = MesAuthError("/x", "f", status=403)
        check("A helper la_loi_token: 403 / None / loi khac = False",
              not errors.la_loi_token(e403) and not errors.la_loi_token(MesAuthError("/x", "f"))
              and not errors.la_loi_token(ValueError("x")), "Ah")
        check("A helper la_loi_token: 401 / 601 / TokenHong = True",
              all(errors.la_loi_token(x) for x in (MesAuthError("/x", status=401), MesAuthError("/x", status=601),
                                                    TokenHong())), "Ah")
        check("A helper la_loi_cau_hinh: featureCode / feature_code", errors.la_loi_cau_hinh(
            MesAuthError("/x", "missing FeatureCode", status=601)) and errors.la_loi_cau_hinh(
            MesAuthError("/x", "unauthorized_missing_feature_code", status=601))
            and not errors.la_loi_cau_hinh(MesAuthError("/x", "invalid", status=401)), "Ah")

        # ================= B. /analyze =================
        LUU = []

        class _Ctx:
            async def get_or_create_conversation(self, **kw):
                return None

            async def save_message(self, **kw):
                LUU.append((kw.get("role"), kw.get("content")))

            async def get_context(self, session_id):
                return {}

            async def update_context(self, *a, **kw):
                return None

            async def merge_context_with_request(self, session_id, request):
                return request

            async def extract_and_save_context(self, *a, **kw):
                return None

        async def _cam(*a, **k):
            if a and fs.is_selector_call(a[0]):
                print("UNPLANNED selector question: %r" % fs.question_of(a[0]), file=sys.stderr)
            raise RuntimeError("b62d: khong duoc goi Groq")

        async def _intent(query):
            return {"intent": "statistic", "source": "b62d"}

        async def _rong(**kw):
            return None

        async def _pt(**kw):
            return "nhan xet gia"

        groq_keys.has_keys = lambda: True
        groq_keys.chat_async = _cam
        # 1B gate F: the plan a correct LLM returns for the two questions of block B (label trace; serial count of
        # one machine in an hour window). Codes / hours are read from the question by the services, not by the plan.
        # E158: phieu dung dang prod (truoc day la ke hoach legacy cua _mig_plan: truy_vet khong con
        # duong doc ma tu cau tho nen ke hoach cu khong toi duoc nhanh dich vu).
        fs.install(lambda q: {
            "truy vết nhãn SP1": tk.ticket("truy_vet", objects=[{"loai": "nhan", "nguyen_van": "SP1"}]),
            "máy airleak test 1 từ lúc 19h04 đến 20h04 có bao nhiêu số serial lên hệ thống":
                tk.ticket("dem_serial", metrics=["so_serial"], objects=[{"loai": "may", "nguyen_van": "airleak test 1"}]),
        }.get(q))
        appmod.intent_parser.parse = _intent
        synthesis.generate_analysis = _pt
        appmod.context_manager = _Ctx()
        history.record_exchange = _rong
        llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
        ts.ENABLED = True
        # Tai commit nay tools.yaml chua co ho_tro: dem_serial nen cau dem serial bi chan "chua co cong cu" truoc khi toi
        # nhanh dem_serial cua app.py. Test nay chi can toi nhanh do -> bao dem_serial + khung_gio la da co.
        _kcc_goc = ts.khoa_cong_cu_da_co
        ts.khoa_cong_cu_da_co = lambda: set(_kcc_goc()) | {"dem_serial", "khung_gio"}

        FINISH = []
        _fin_goc = meter.finish_request

        def _fin(**fields):
            FINISH.append(dict(fields))
            return _fin_goc(**fields)

        meter.finish_request = _fin
        client = TestClient(appmod.app, raise_server_exceptions=False)
        KEY = os.environ["API_KEYS"]
        RESP = []
        SEQ = [0]
        NEM = [None]

        async def _chay_nem(*a, **k):
            raise NEM[0]

        tvs_goc, dss_goc = tvs.chay, dss.chay
        tvs.chay, dss.chay = _chay_nem, _chay_nem

        def _hoi(cau, tok, exc):
            FINISH.clear()
            LUU.clear()
            NEM[0] = exc
            SEQ[0] += 1
            ctx = {"locale": "vi", "factoryCode": "TMS", "session_id": "b62d-%d" % SEQ[0]}
            if tok:
                ctx["mesToken"] = tok
            r = goi_analyze(client, "/analyze", khong_token=not tok, json={"input": cau, "context": ctx},
                            headers={"Authorization": "Bearer " + KEY})
            RESP.append(r.text)
            try:
                return r.status_code, r.json()
            except Exception:
                return r.status_code, {}

        def _codes():
            return [f.get("error_code") for f in FINISH]

        CAU_TV = "truy vết nhãn SP1"
        CAU_DS = "máy airleak test 1 từ lúc 19h04 đến 20h04 có bao nhiêu số serial lên hệ thống"
        for muc, cau in (("Btv", CAU_TV), ("Bds", CAU_DS)):
            # token nguoi dung
            for nhan, exc, ky_vong in (
                    ("401", MesAuthError("/x", "unauthorized_invalid_token", status=401), "no_permission:token_het_han"),
                    ("601 detail khac", MesAuthError("/x", "token expired", status=601), "no_permission:token_het_han"),
                    ("TokenHong", TokenHong(), "no_permission:token_hong"),
                    ("403", MesAuthError("/x", "forbidden", status=403), "no_permission"),
                    ("601 featureCode", MesAuthError("/x", "unauthorized_missing_feature_code", status=601),
                     "mes_unauthorized")):
                st, b = _hoi(cau, TOK_OK, exc)
                check("%s %s -> %s, HTTP 200 (duoc %s %s %s)" % (muc, nhan, ky_vong, st, _codes(), b.get("error")),
                      st == 200 and _codes() == [ky_vong], muc)
                check("%s %s khong lo error_ly_do ra body" % (muc, nhan),
                      "error_ly_do" not in RESP[-1], muc)
            # B111 (doi ky vong, chu SP 25/10): khong mesToken -> KHONG con token dich vu; luot bi chan o auth_plan ->
            # mes_login_required (truoc: token dich vu 401 -> mes_unauthorized khong nhan)
            st, b = _hoi(cau, None, MesAuthError("/x", "unauthorized_invalid_token", status=401))
            check("%s khong token -> mes_login_required (duoc %s %s)" % (muc, st, _codes()),
                  st == 200 and _codes() == ["mes_login_required"], muc)
        tvs.chay, dss.chay = tvs_goc, dss_goc

        # ================= C. cho phu =================
        thuc_the = sys.modules.get("app.planner.thuc_the") or __import__("app.planner.thuc_the", fromlist=["x"])
        # 11 lich ca
        for nhan, exc, la_tok in _bien_the():
            n0 = len(nhat_ky.getvalue())

            async def _fa(*a, **k):
                raise exc

            sv = oee._fetch_all
            oee._fetch_all = _fa
            try:
                r = _chay(oee.lich_hom_nay("TMS", "2026-10-19", token=TOK_OK))
            except Exception as e:  # noqa: BLE001
                r = e
            finally:
                oee._fetch_all = sv
            moi = nhat_ky.getvalue()[n0:]
            nhan_log = "(token)" if la_tok else "(quyen)"
            # B82 (4000e2a) doi hop dong co chu y: 601 thieu FeatureCode la loi cau hinh Sun -> lich ca ghi "(mes)",
            # khong phai token het han (test_b82 / test_b77_tester da theo); cac cho khac van nem lai nhu token
            if nhan == "601 featureCode":
                nhan_log = "(mes)"
            if nhan == "TokenHong":
                # BAI 54 v5 (doi ky vong, S2 duyet muc 1): TokenHong chi sinh tu KHAI BAO (MES that khong nem),
                # thuoc LOI_KHAI_BAO -> noi len, khong lui API / khong nuot thanh log
                check("C11 lich ca TokenHong -> noi len (duoc %r)" % str(r)[:40], isinstance(r, TokenHong), "C11")
                continue
            check("C11 lich ca %s -> None + log %s (duoc %r)" % (nhan, nhan_log, str(r)[:40]),
                  r is None and "[LichCa] TMS: MES tu choi %s" % nhan_log in moi, "C11")
        # 12 nha_may_co_quyen
        for nhan, exc, la_tok in _bien_the():
            n0 = len(nhat_ky.getvalue())
            thuc_the._QUYEN_AM.clear()
            _dat_svc(_Svc(nem_tok=exc))
            try:
                r = _chay(thuc_the.nha_may_co_quyen("FAC01", {"to": "2026-08-02"}))  # BAI 54 v5: ai hoi = khai bao
            except Exception as e:  # noqa: BLE001
                r = e
            finally:
                _go_svc()
            moi = nhat_ky.getvalue()[n0:]
            nhan_log = "(token)" if la_tok else "(quyen)"
            if nhan == "TokenHong":
                # BAI 54 v5 (doi ky vong, S2 duyet muc 1): TokenHong chi sinh tu KHAI BAO (MES that khong nem),
                # thuoc LOI_KHAI_BAO -> noi len, khong lui API / khong nuot thanh log
                check("C12 nha_may_co_quyen TokenHong -> noi len (duoc %r)" % str(r)[:40], isinstance(r, TokenHong), "C12")
                continue
            check("C12 nha_may_co_quyen %s -> [] + log %s (duoc %r)" % (nhan, nhan_log, str(r)[:40]),
                  r == [] and nhan_log in moi and "MES tu choi" in moi, "C12")
        # 13 ghep OEE
        from app.planner.planner import Planner
        pl = Planner.__new__(Planner)
        for nhan, exc, la_tok in _bien_the():
            n0 = len(nhat_ky.getvalue())

            class _O:
                async def execute(self, plan):
                    raise exc

            sv = oee_service.get_oee_service
            oee_service.get_oee_service = lambda: _O()
            resp = {"data": [{"lineCode": "L1", "actualQty": 5}]}
            ep = {"entity": "production", "filters": {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-02"}}
            try:
                r = _chay(pl._attach_real_oee(resp, ep))
            except Exception as e:  # noqa: BLE001
                r = e
            finally:
                oee_service.get_oee_service = sv
            moi = nhat_ky.getvalue()[n0:]
            nl = "oee_token" if la_tok else "oee_quyen"
            if nhan == "TokenHong":
                # BAI 54 v5 (doi ky vong, S2 duyet muc 1): TokenHong chi sinh tu KHAI BAO (MES that khong nem),
                # thuoc LOI_KHAI_BAO -> noi len, khong lui API / khong nuot thanh log
                check("C13 ghep OEE TokenHong -> noi len (duoc %r)" % str(r)[:50], isinstance(r, TokenHong), "C13")
                continue
            check("C13 ghep OEE %s -> bang giu nguyen + log %s (duoc %r)" % (nhan, nl, str(r)[:50]),
                  isinstance(r, dict) and r.get("data") == [{"lineCode": "L1", "actualQty": 5}]
                  and "[OEE] ghep OEE that: MES tu choi (%s)" % nl in moi, "C13")

    # ---- log / body khong lo token
    log_all = nhat_ky.getvalue() + out_buf.getvalue() + err_buf.getvalue()
    body_all = "\n".join(RESP)
    for t in CAM:
        check("D khong lo '%s' trong log" % t, t not in log_all, "D")
        check("D khong lo '%s' trong body" % t, t not in body_all, "D")


_F = "app/adapters/"
MUT = {
    "m1 bo raise hoi_sau (cho1+2)": ([(_F + "hoi_sau_service.py", "if la_loi_token(e):", "if False:")], "A1"),
    "m2 bo raise truy_vet (cho3+4)": ([(_F + "truy_vet_service.py", "if la_loi_token(e):", "if False:")], "A3"),
    "m3 bo raise tra_kho (cho5)": ([(_F + "tra_kho_service.py", "if la_loi_token(e):", "if False:")], "A5"),
    "m4 duong kho oee raise lai (cho6+7)": ([(_F + "oee_service.py", 'nhan = "token" if la_loi_token(e) else "quyen"\n', "raise\n")], "A6"),
    "m5 bo raise dem_serial (cho10)": ([(_F + "dem_serial_service.py", "if la_loi_token(e):", "if False:")], "A10"),
    "m6 duong kho defect+po raise lai (cho8+9)": ([(_F + "mes_api_adapter.py", 'nhan = "token" if la_loi_token(e) else "quyen"\n', "raise\n")], "A8"),
    "m7 chi 401": ([(_F + "errors.py", "in (401, 601)", "in (401,)")], "A"),
    "m8 la_loi_token True cho 403": ([(_F + "errors.py", "in (401, 601)", "in (401, 403, 601)")], "A"),
    "m9 go closure truy_vet": ([("app/app.py", "                return await _tra_loi_mes_auth(e)\n            except _tvs.TruyVetTraLoi",
                                 "                raise\n            except _tvs.TruyVetTraLoi")], "Btv"),
    "m10 go closure dem_serial": ([("app/app.py", "                return await _tra_loi_mes_auth(e)\n            except (_dss.HoiLai",
                                    "                raise\n            except (_dss.HoiLai")], "Bds"),
    "m11 bo log nhan lich ca": ([(_F + "oee_service.py", '"token" if la_loi_token(e) else "quyen"', '"quyen"')], "C11"),
    # BAI 54 v5b: nhan token_hong dat o MOT cho (app._tra_loi_loi_khai_bao). Ung vien 2510: gop job e4f9f174 doi
    # "no_permission" -> errors.NO_PERMISSION o chinh cho nay (cung gia tri) -> neo theo cau chu moi, pha y nhu cu
    "m12 TokenHong khong nhan": ([("app/app.py", '"error": errors.NO_PERMISSION, "error_ly_do": "token_hong",',
                                   '"error": errors.NO_PERMISSION,')], "Btv"),
}


def _dot_bien(ds):
    tmp = tempfile.mkdtemp(prefix="b62d_mut_")
    try:
        for d in ("app", "models", "semantic"):
            shutil.copytree(os.path.join(BACKEND, d), os.path.join(tmp, "Backend", d),
                            ignore=shutil.ignore_patterns("__pycache__"))
        os.makedirs(os.path.join(tmp, "Backend", "tests"))
        shutil.copy(os.path.abspath(__file__), os.path.join(tmp, "Backend", "tests"))
        # B111-t1: test nay import helper _goi_analyze -> ban sao dot bien can co helper
        shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), "_goi_analyze.py"),
                    os.path.join(tmp, "Backend", "tests"))
        shutil.copy(os.path.join(HERE, "test_b66_dem_serial.py"), os.path.join(tmp, "Backend", "tests"))
        # 1B gate F: the mutant copy needs the selector fake and the plan builders too
        # E158: them _ticket.py (bo dung phieu thay _mig_plan cho bo nay).
        for _h in ("_fake_selector.py", "_mig_plan.py", "_ticket.py"):
            shutil.copy(os.path.join(HERE, _h), os.path.join(tmp, "Backend", "tests"))
        for rel, old, new in ds:
            p = os.path.join(tmp, "Backend", rel)
            with open(p, encoding="utf-8") as f:
                s = f.read()
            if old not in s:
                return None, "khong tim thay mau trong %s" % rel
            with open(p, "w", encoding="utf-8") as f:
                f.write(s.replace(old, new))
        env = dict(os.environ, B62D_MUT="1")
        r = subprocess.run([sys.executable, os.path.join(tmp, "Backend", "tests", os.path.basename(__file__))],
                           cwd=os.path.join(tmp, "Backend"), capture_output=True, timeout=900, env=env)
        out = r.stdout.decode("utf-8", "replace")
        return (r.returncode, re.findall(r"^SAI\s+(\w+)", out, re.M)), out[-200:]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    _chay_chinh()
    if os.environ.get("B62D_MUT") != "1":
        kq, ghi = _dot_bien([])
        check("doi chung: ban sao nguyen ven DAT (%s)" % (kq and kq[0]), kq is not None and kq[0] == 0, "z")
        for nhan, (ds, muc) in MUT.items():
            kq, ghi = _dot_bien(ds)
            if kq is None:
                check("%s: %s" % (nhan, ghi), False, "z")
            else:
                check("%s -> DO (ma thoat %s, muc SAI %s)" % (nhan, kq[0], sorted(set(kq[1]))),
                      kq[0] != 0 and any(m.startswith(muc) for m in kq[1]), "z")
    for m, t in SAI:
        print("SAI %s %s" % (m, t))
    print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
    sys.exit(1 if fails else 0)
