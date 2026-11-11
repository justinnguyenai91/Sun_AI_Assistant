# -*- coding: utf-8 -*-
"""E138-R5C — cong hoi ky / bao chua toi / chan bang cu chi doc phieu (D1/D2/D3/D5/B11).

0 Groq / 0 MES. Hom nay co dinh 21/10/2026. Cac ham chi doc phieu (time_result / args /
khung.thoi_gian / khung.cum_ky_nguyen_van); phieu thieu truong -> hoi lai, khong doan,
khong doc lai cau tho. D5/B11 co ratchet chong doc lai cau tho tai diem quyet dinh.

Chay:  python tests/test_e138_r5c_tester.py   (tu thu muc Backend)
"""
import os
import sys
import types as _types
from datetime import date

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
for k, v in (("BACKEND", "groq"), ("API_KEYS", "x"), ("RATE_LIMIT", "10"), ("ALLOW_ORIGINS", "x"), ("PORT", "1"),
             ("GROQ_API_KEY", ""), ("MES_BASE_URL", "http://127.0.0.1:9")):
    os.environ.setdefault(k, v)

# groq_keys.py thieu trong goi cat (nhu e138r2): stub chi de import duoc; moi cuoc goi Groq that se no.
_stub = _types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: False


async def _nope(*a, **k):
    raise RuntimeError("r5c: Groq must not be called")


def _nope_sync(*a, **k):
    raise RuntimeError("r5c: Groq must not be called")


_stub.chat_async = _nope
_stub.chat_sync = _nope_sync
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub

from app import app as appmod  # noqa: E402

TODAY = date(2026, 10, 21)
SC = {"last_time_from": "2026-09-01", "last_time_to": "2026-09-30", "last_entity": "defect"}
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def _data(args=None, tr=None, tg=None, cum=None, kind="data", entity="production", tool=None, y_dinh=None):
    p = {"kind": kind, "entity": entity}
    if tool:
        p["tool"] = tool
    if args is not None:
        p["args"] = args
    if tr is not None:
        p["time_result"] = tr
    khung = {}
    if tg is not None:
        khung["thoi_gian"] = tg
    if cum is not None:
        khung["cum_ky_nguyen_van"] = cum
    if y_dinh is not None:
        khung["y_dinh"] = y_dinh
    if khung:
        p["khung"] = khung
    return p


def phan_d1():
    tl = lambda p, loc="vi": appmod._cau_ky_tuong_lai(loc, TODAY, p)  # noqa: E731
    fut = {"from": "2027-01-01", "to": "2027-12-31"}
    m = tl(_data(args=dict(fut), tg={"nguyen_van": "năm sau"}))
    check("D1a ky chi tuong lai -> bao chua toi", m is not None and "chưa" in m, m)
    check("D1b tron qua khu + tuong lai -> None",
          tl(_data(args={"from": "2026-01-01", "to": "2027-12-31"})) is None)
    check("D1c chi qua khu -> None", tl(_data(args={"from": "2026-09-01", "to": "2026-09-30"})) is None)
    m = tl(_data(tr={"hoi_lai": "tuong_lai", "phrase": "năm sau"}))
    check("D1d hoi_lai tuong_lai, khong from/to -> bao", m is not None and "chưa" in m, m)
    check("D1e kind chat + ky tuong lai -> None", tl(_data(args=dict(fut), kind="chat")) is None)
    check("D1f kind about_result -> None", tl(_data(args=dict(fut), kind="about_result")) is None)
    check("D1g tool lich_san_xuat + ky tuong lai -> None",
          tl(_data(args=dict(fut), tool="lich_san_xuat")) is None)
    check("D1h tool hang_dang_ve + ky tuong lai -> None", tl(_data(args=dict(fut), tool="hang_dang_ve")) is None)
    check("D1i tool_plan None -> None", appmod._cau_ky_tuong_lai("vi", TODAY, None) is None)
    m = tl(_data(args={"from": "2027-01-01", "to": "2027-01-31"}, tg={"nguyen_van": "2027년 1월"}), "ko")
    check("D1j ko ky tuong lai -> tieng Han", m is not None and "2027년 1월" in m and "아직" in m, m)
    m = tl(_data(args=dict(fut)), "en")
    check("D1k en ky tuong lai", m is not None and "2027" in m and "has not started" in m, m)
    check("D1l from == hom nay -> None", tl(_data(args={"from": "2026-10-21", "to": "2026-10-21"})) is None)
    check("D1m ky ket thuc hom nay -> None", tl(_data(args={"from": "2026-10-01", "to": "2026-10-21"})) is None)
    check("D1n y_dinh kiem_tra_ke_hoach + ky tuong lai -> None",
          tl(_data(args=dict(fut), y_dinh="kiem_tra_ke_hoach")) is None)


def phan_d2():
    g = lambda p, sc=None, tr=None: appmod._needs_period_question(p, sc if sc is not None else {}, time_result=tr)  # noqa: E731
    check("D2a time_result co from/to -> False", g(_data(), tr={"from": "2026-09-01", "to": "2026-09-30"}) is False)
    check("D2b args co from/to -> False", g(_data(args={"from": "2026-09-01", "to": "2026-09-30"})) is False)
    check("D2c args time_window bieu tuong -> False",
          g(_data(args={"time_window": {"start": "dau_ca", "end": "het_ca", "day": "2026-10-21"}})) is False)
    check("D2d time_result hoi_lai + ky cu -> True",
          g(_data(tr={"hoi_lai": "khong_ro", "phrase": "tuần 3"}), SC) is True)
    check("D2e khung khong_ro + ky cu -> True",
          g(_data(tg={"kieu": "khong_ro", "nguyen_van": "lỗi tuần 3"}), SC) is True)
    check("D2f khung khong_co, khong ky cu -> True", g(_data(tg={"kieu": "khong_co"})) is True)
    check("D2g khung khong_co + ky cu -> False", g(_data(tg={"kieu": "khong_co"}), SC) is False)
    check("D2h khung kieu cu the (trong_ngay) -> False",
          g(_data(tg={"kieu": "trong_ngay", "nguyen_van": "từ đầu ca tới hết ca"})) is False)
    check("D2i phieu None + ky cu -> True", g(None, SC) is True)
    check("D2j phieu None, khong ky cu -> True", g(None) is True)
    check("D2k data khong thoi gian, khong ky cu -> True", g(_data()) is True)
    check("D2l data khong thoi gian + ky cu -> False", g(_data(), SC) is False)
    check("D2m kind chat + ky cu -> False", g(_data(kind="chat"), SC) is False)
    check("D2n entity khong can ky -> False", g(_data(entity="inbound_delivery")) is False)
    check("D2o time_result hoi_lai + kind chat -> False",
          g(_data(kind="chat", tr={"hoi_lai": "khong_ro"})) is False)
    check("D2p khung loi -> True", g(_data(tg={"kieu": "trong_ngay", "loi": "khong_doc_duoc"}), SC) is True)
    check("D2q args chi co from (thieu to) -> True", g(_data(args={"from": "2026-09-01"})) is True)
    check("D2r time_result from/to + hoi_lai -> True",
          g(_data(), tr={"from": "2026-09-01", "to": "2026-09-30", "hoi_lai": "khong_ro"}) is True)


def phan_d3():
    c = lambda p: appmod._chan_bang_cu_vi_tu_ky(p)  # noqa: E731
    check("D3a cum ky, khong moc -> True", c(_data(cum="hôm qua")) is True)
    check("D3b cum ky + args from/to (args khong tinh) -> True",
          c(_data(args={"from": "2026-10-20", "to": "2026-10-20"}, cum="hôm qua")) is True)
    check("D3c cum ky + time_result from/to -> False",
          c(_data(tr={"from": "2026-10-20", "to": "2026-10-20"}, cum="hôm qua")) is False)
    check("D3d khong cum -> False", c(_data()) is False)
    check("D3e cum ky + time_result hoi_lai -> True",
          c(_data(tr={"from": "2026-09-01", "to": "2026-09-30", "hoi_lai": "khong_ro"}, cum="hôm qua")) is True)
    check("D3f chi thoi_gian.nguyen_van -> True", c(_data(tg={"nguyen_van": "hôm qua"})) is True)
    check("D3g phieu None -> False", c(None) is False)
    check("D3h cum rong -> False", c(_data(cum="  ")) is False)
    check("D3i cum ky + thoi_gian co bat_dau/ket_thuc -> False",
          c(_data(tg={"nguyen_van": "hôm qua", "bat_dau": "2026-10-20", "ket_thuc": "2026-10-20"})) is False)
    from app.planner import tool_selector as _ts_d3
    try:
        _ts_d3._khung_luot.set({"thoi_gian": {"nguyen_van": "hum qua", "kieu": "khong_ro"}})
        check("D3j phieu khong khung, khung_luot co cum khong doc duoc -> True",
              c({"kind": "about_result"}) is True)
        _ts_d3._khung_luot.set({"thoi_gian": {"nguyen_van": "hôm qua", "bat_dau": "2026-10-20",
                                               "ket_thuc": "2026-10-20"}})
        check("D3k phieu khong khung, khung_luot ky da giai -> False",
              c({"kind": "about_result"}) is False)
    finally:
        _ts_d3._khung_luot.set(None)


def phan_ratchet():
    src = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
    check("D5 khong doc lai cau tho tai diem quyet dinh", "_time_expressions_find(user_input)" not in src)
    check("B11 resolved_fc co fallback args.factory",
          '_fc_phieu = (tool_plan.get("args") or {}).get("factory")' in src
          and 'merged_ctx.get("factory")) or _fc_phieu' in src)


def main():
    phan_d1()
    phan_d2()
    phan_d3()
    phan_ratchet()
    print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
