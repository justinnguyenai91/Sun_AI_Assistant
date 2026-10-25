# -*- coding: utf-8 -*-
"""B10d vong 2 — kiem thu doc lap: pha cho `_token_ok` tu choi khi routing key prod thieu base rieng.

  (7) base gia tri ky: rong, chi khoang trang, khong phai chuoi (so/null/list/dict), "/" , MES_FACTORY_BASE_URLS
      la list/chuoi/so JSON -> khong kiem, khong vo, khong cache
  (8) khoa viet thuong / co khoang trang trong JSON env ("tms", " TMS ") -> khong kiem (khop _url: _url cung khong
      thay khoa do va se roi ve EXTERNAL_API_BASE_URL)
  (9) cau hinh sai: TMS tro thang vao base MES test (= EXTERNAL_API_BASE_URL / = base FAC01) -> GHI NHAN hanh vi
      (rui ro cau hinh, ma khong chan)
  (10) MES_FACTORY_BASE_URLS doi trong luc chay: _base_urls doc 1 lan luc khoi tao singleton get_supply_service()
  (11) WARNING duoc ghi, va lan sau co base thi kiem binh thuong (khong cache "False")
Khong goi Groq / MES / sun_dw.
"""
import contextlib
import asyncio
import json
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import test_dw_reader_b10d_kiemthu as k1  # noqa: E402
from test_dw_reader_b10d_kiemthu import (BASES, MES, PROD_TMS, TEST_FAC, TOKEN, Kho, env, from_dw,  # noqa: E402
                                         plan, run)

from app.adapters import dw_reader, mes_gateway  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402

fails = 0
total = 0
notes = []


from _khai_auth import chay_khai, hai_ca_v5  # noqa: E402 — BAI 54 v5: khai nguoi hoi TUONG MINH, khong doc frame


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def tok(factory="TMS", svc=None):
    ss._token_cache.clear()
    MES.reset(200)
    out = chay_khai((svc or ss.SupplyService())._token_ok(factory, TOKEN, "2026-12"), token=TOKEN)
    return out, list(MES.checks)


class Cap(logging.Handler):
    def __init__(self):
        super().__init__()
        self.msgs = []

    def emit(self, record):
        self.msgs.append(record.getMessage())


def case_bad_values():
    weird = {"rong": "", "khoang trang": "   ", "tab xuong dong": "\t\n", "null": None, "so": 19083,
             "list": [PROD_TMS], "dict": {"url": PROD_TMS}, "bool": True}
    for label, val in weird.items():
        b = dict(BASES)
        b["TMS"] = val
        env(bases=b)
        out, chk = tok("TMS")
        check("(7) TMS base %s -> False, 0 luot MES, khong cache (%r, %d)" % (label, out, len(chk)),
              out is False and not chk and not ss._token_cache)
        rows, chk, fet, asked = run(plan("TMS"))
        check("(7) TMS base %s -> execute khong tra so kho, khong kiem token (%s)" % (label, chk),
              not chk and not from_dw(rows))
        if isinstance(rows, Exception):
            # Co tu truoc B10d: _url goi .rstrip tren gia tri khong phai chuoi -> duong API vo (khong lo so kho)
            notes.append("(co tu truoc) TMS base %s -> duong API vo %r" % (label, rows))
        else:
            check("(7) TMS base %s -> bang API (3 _fetch)" % label, len(fet) == 3)
    for label, raw in (("JSON list", json.dumps([PROD_TMS])), ("JSON chuoi", json.dumps(PROD_TMS)),
                       ("JSON so", "19083"), ("JSON null", "null"), ("chuoi rong", "")):
        env(bases=raw)
        try:
            out, chk = tok("TMS")
            ok = out is False and not chk
        except Exception as e:  # noqa: BLE001
            ok, chk = False, repr(e)
        check("(7) MES_FACTORY_BASE_URLS %s -> _token_ok False, khong vo (%s)" % (label, chk), ok)
    # "/" : khong rong sau strip nhung _url rstrip("/") -> base rong -> URL tuong doi -> gateway loi -> False.
    b = dict(BASES)
    b["TMS"] = "/"
    env(bases=b)
    out, chk = tok("TMS")
    check("(7) TMS base '/' -> neu co kiem thi URL khong tro vao base test (%s)" % chk,
          all(not c[0].startswith(TEST_FAC) for c in chk))
    if chk:
        notes.append("base '/' van qua cua kiem (strip khac rong) -> gui URL tuong doi '%s'" % chk[0][0])


def case_lower_keys():
    # Ung vien 2510 (BAI 54 v7, mes_cau_hinh = MOT nguon URL MES): khoa JSON duoc chuan hoa (strip + upper) cho MOI cua,
    # nhu mes_api_adapter va chup_api (nguon ban sao kho) da lam tu truoc e4f9f174. Truoc v7 rieng supply doc JSON tho:
    # khoa "tms" -> duong API goi MES production TMS nhung supply tu choi kho cung base do (hai cua hieu khac nhau).
    # Bat bien B10d giu nguyen: kiem token CHI qua base production (khong bao gio base test), bang token NGUOI HOI (B1),
    # factoryCode ma goc; ket qua y het khoa 'TMS' chuan.
    hdr = []
    _goc = mes_gateway.request

    async def _ghi_hdr(method, url, *, headers=None, **kw):
        if url.endswith(ss.TOKEN_CHECK_PATH):
            hdr.append((headers or {}).get("Authorization"))
        return await _goc(method, url, headers=headers, **kw)

    mes_gateway.request = _ghi_hdr
    try:
        for label, b in (("tms viet thuong", {"tms": PROD_TMS, "FAC01": TEST_FAC}),
                         ("' TMS ' co khoang trang", {" TMS ": PROD_TMS, "FAC01": TEST_FAC}),
                         ("Tms tron", {"Tms": PROD_TMS, "FAC01": TEST_FAC})):
            env(bases=b)
            for key in ("TMS", "tms", " Tms "):
                hdr.clear()
                out, chk = tok(key)
                check("(8) khoa JSON %s, hoi %r -> True, 1 lan kiem qua base PROD, khong base test (%s)" % (label, key, chk),
                      out is True and len(chk) == 1 and chk[0][0].startswith(PROD_TMS)
                      and not any(c[0].startswith(TEST_FAC) for c in chk))
                check("(8) khoa JSON %s, hoi %r -> kiem bang token NGUOI HOI, factoryCode FAC01 (%s)" % (label, key, hdr),
                      hdr == ["Bearer " + TOKEN] and chk and chk[0][1].get("factoryCode") == "FAC01")
                rows, chk, fet, asked = run(plan(key))
                check("(8) khoa JSON %s, hoi %r -> doc kho nhu khoa 'TMS' chuan (1 kiem PROD, 0 luot API)" % (label, key),
                      from_dw(rows) and len(chk) == 1 and chk[0][0].startswith(PROD_TMS) and fet == [])
    finally:
        mes_gateway.request = _goc
    # Khoa viet hoa dung -> van kiem binh thuong qua base prod
    env()
    out, chk = tok("tms")
    check("(8) khoa JSON 'TMS' dung, hoi 'tms' -> True qua base prod (%s)" % chk,
          out is True and len(chk) == 1 and chk[0][0].startswith(PROD_TMS))


def case_misconfig_test_base():
    """TMS -> 9082 (base MES test). Ma khong co cach phan biet URL nao la prod -> ghi nhan, khong ky vong chan."""
    for label, b in (("TMS = EXTERNAL_API_BASE_URL", dict(BASES, TMS=TEST_FAC)),
                     ("TMS = base FAC01 (them '/')", dict(BASES, TMS=TEST_FAC + "/"))):
        env(bases=b, external=TEST_FAC)
        rows, chk, fet, asked = run(plan("TMS"))
        hit_test = [c[0] for c in chk if c[0].startswith(TEST_FAC)]
        if hit_test and from_dw(rows):
            notes.append("RUI RO CAU HINH: %s -> token kiem o MES test (%s) va tra so kho production"
                         % (label, hit_test[0]))
        check("(9) %s -> khong vo (%s)" % (label, type(rows).__name__), not isinstance(rows, Exception))


def case_runtime_change():
    # Singleton nhu prod
    env(bases=None)
    ss._service = None
    svc = ss.get_supply_service()
    out, chk = tok("TMS", svc)
    check("(10) singleton tao khi thieu env -> False", out is False and not chk)
    os.environ["MES_FACTORY_BASE_URLS"] = json.dumps(BASES)
    out, chk = tok("TMS", svc)
    check("(10) env them TMS sau khi singleton da tao -> van False (doc 1 lan luc khoi tao) (%r)" % out,
          out is False and not chk)
    check("(10) get_supply_service() tra cung instance", ss.get_supply_service() is svc)
    # Chieu nguy hiem: singleton tao khi co base prod, sau do env doi TMS -> base test. Instance giu base cu (prod).
    ss._service = None
    env()
    svc = ss.get_supply_service()
    os.environ["MES_FACTORY_BASE_URLS"] = json.dumps(dict(BASES, TMS=TEST_FAC))
    out, chk = tok("TMS", svc)
    check("(10) env doi TMS -> base test giua chung: instance van kiem o base prod luc khoi tao (%s)" % chk,
          out is True and chk and chk[0][0].startswith(PROD_TMS))
    # _token_ok va _url cung doc self._base_urls -> khong lech nhau giua cua kiem va URL that su goi
    svc._base_urls = {"TMS": PROD_TMS}
    os.environ["EXTERNAL_API_BASE_URL"] = TEST_FAC
    out, chk = tok("TMS", svc)
    check("(10) cua kiem va _url cung nguon (self._base_urls) -> URL kiem = base prod",
          out is True and chk[0][0].startswith(PROD_TMS))
    # Bi xoa khoa sau khi khoi tao (vd code khac sua dict) -> cua kiem chan ngay
    svc._base_urls.pop("TMS")
    out, chk = tok("TMS", svc)
    check("(10) khoa TMS bi go khoi _base_urls luc chay -> False, 0 luot MES", out is False and not chk)
    svc._base_urls = None
    out, chk = tok("TMS", svc)
    check("(10) _base_urls = None luc chay -> False, khong vo", out is False and not chk)
    ss._service = None


def case_warning_and_no_neg_cache():
    cap = Cap()
    lg = logging.getLogger(ss.__name__)
    lg.addHandler(cap)
    old = lg.level
    lg.setLevel(logging.WARNING)
    try:
        env(bases={k: v for k, v in BASES.items() if k != "DJVN"})
        out, chk = tok("DJVN")
        check("(11) thieu DJVN -> WARNING co 'khong co base production' va 'DJVN' (%s)" % cap.msgs[-1:],
              out is False and any("khong co base production" in m and "DJVN" in m for m in cap.msgs))
        check("(11) WARNING khong lo token", not any(TOKEN in m for m in cap.msgs))
        # Khong cache am: dat lai base -> lan sau kiem binh thuong
        env()
        MES.reset(200)
        out = chay_khai(ss.SupplyService()._token_ok("DJVN", TOKEN, "2026-12"), token=TOKEN)
        check("(11) co lai base DJVN -> kiem 1 lan va True", out is True and len(MES.checks) == 1)
        # Token da cache o TMS (base prod) roi base TMS bi go (instance moi) -> cua kiem chan TRUOC cache
        env()
        ss._token_cache.clear()
        MES.reset(200)
        chay_khai(ss.SupplyService()._token_ok("TMS", TOKEN, "2026-12"), token=TOKEN)
        env(bases={k: v for k, v in BASES.items() if k != "TMS"})
        MES.reset(200)
        out = chay_khai(ss.SupplyService()._token_ok("TMS", TOKEN, "2026-12"), token=TOKEN)
        check("(11) cache con hieu luc nhung TMS mat base -> van False (cua kiem dung truoc cache)",
              out is False and not MES.checks)
    finally:
        lg.removeHandler(cap)
        lg.setLevel(old)


def main():
    saved = dict(k1.SAVED)
    mes_gateway.request = MES.request
    dw_reader.closed_period = Kho.closed_period
    dw_reader.stock_month = Kho.stock_month
    try:
        case_bad_values()
        case_lower_keys()
        case_misconfig_test_base()
        case_runtime_change()
        case_warning_and_no_neg_cache()
    finally:
        mes_gateway.request = k1.REAL["request"]
        dw_reader.closed_period = k1.REAL["closed_period"]
        dw_reader.stock_month = k1.REAL["stock_month"]
        ss._token_cache.clear()
        ss._service = None
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    for n in notes:
        print("GHI NHAN", n)
    # BAI 54 v5: hai ca bat buoc cua bo (khai A + plan/tham so khong mang A -> MES nhan A; tham so B -> Tron)
    for _t, _ok, _info in hai_ca_v5('supply'):
        check(_t, _ok)
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
