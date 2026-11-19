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
             ("GROQ_API_KEY", ""), ("MES_BASE_URL", "http://127.0.0.1:9"), ("TOOL_SCHEMA_ENABLED", "true")):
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
    g = lambda p, sc=None, tr=None, text="", rw="": appmod._needs_period_question(p, sc if sc is not None else {}, time_result=tr, text=text, rewritten=rw)  # noqa: E731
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
    check("D2i E158: phieu None + cau co ky ro + ky cu -> van hoi ky (khong doc cau; cu V3: khong hoi)",
          g(None, SC, text="sản lượng tháng 8/2026") is True)
    check("D2j V3: phieu None + cau khong ky, co entity -> hoi ky",
          g(None, text="sản lượng") is True)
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


def phan_y_dinh():
    # E138-R5C V2: y_dinh cua phieu di het duong toi tool_plan["khung"]
    # (ticket -> to_legacy_obj -> kiem_khung -> select()). Groq gia chi
    # tra phieu / cau cu da viet tay; ky tuong lai giai tu cau that.
    import asyncio as _asyncio
    import copy as _copy
    import json as _json
    from app.planner import ticket_adapter as _ta
    from app.planner.hieu_cau import kiem_khung as _kk
    from app.planner import tool_selector as _ts
    q = "k\u1ebf ho\u1ea1ch s\u1ea3n l\u01b0\u1ee3ng TMS n\u0103m sau"
    # E300 (E637): dot10 removed the intent parser that inferred the time kind from the
    # phrase, so the ticket must state its framed time kind (ky_lich/nam/sau); the live
    # path (to_legacy_obj -> kiem_khung -> select/doi_moc) then resolves 2027-01-01..2027-12-31.
    ticket = {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["san_luong"],
              "y_dinh": "kiem_tra_ke_hoach", "nha_may": "TMS",
              "thoi_gian": {"kieu": "ky_lich", "don_vi": "nam", "vi_tri": "sau", "nguyen_van": "n\u0103m sau"}, "doi_tuong": [], "pham_vi": [],
              "chia_theo": [], "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
              "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
              "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
              "tham_chieu": "khong", "thieu": [],
              "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}
    legacy = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"},
              "khung": {"y_dinh": "kiem_tra_ke_hoach",
                        "thoi_gian": {"kieu": "ky_lich", "don_vi": "nam", "vi_tri": "sau", "nguyen_van": "n\u0103m sau"}}}
    check("V2a adapter chep y_dinh vao khung",
          (_ta.to_legacy_obj(_copy.deepcopy(ticket)).get("khung") or {}).get("y_dinh") == "kiem_tra_ke_hoach")
    _tk = _copy.deepcopy(ticket)
    _tk.pop("y_dinh")
    check("V2b adapter khong y_dinh -> khung khong co",
          "y_dinh" not in (_ta.to_legacy_obj(_tk).get("khung") or {}))
    check("V2c kiem_khung giu y_dinh",
          (_kk(_ta.to_legacy_obj(_copy.deepcopy(ticket)), q, {}) or {}).get("y_dinh") == "kiem_tra_ke_hoach")
    check("V2d kiem_khung khong y_dinh -> frame khong co",
          "y_dinh" not in (_kk(_ta.to_legacy_obj(_tk), q, {}) or {}))
    _stub_chat = _stub.chat_async
    _stub_keys = _stub.has_keys

    async def _fake(payload, timeout=None):
        return {"choices": [{"message": {"content": _json.dumps(_fake.reply)}, "finish_reason": "stop"}]}

    _stub.chat_async = _fake
    _stub.has_keys = lambda: True

    def _sel(reply):
        _fake.reply = reply
        _ts._khung_luot.set(None)
        return _asyncio.new_event_loop().run_until_complete(_ts.select(q, {}, "vi"))

    try:
        p = _sel(_copy.deepcopy(ticket))
        check("V2e select(ticket) giu y_dinh",
              isinstance(p, dict) and (p.get("khung") or {}).get("y_dinh") == "kiem_tra_ke_hoach", p)
        check("V2f D1 khong chan phieu ke hoach",
              appmod._cau_ky_tuong_lai("vi", TODAY, p) is None,
              appmod._cau_ky_tuong_lai("vi", TODAY, p))
        p2 = _sel(_copy.deepcopy(legacy))
        check("V2g select(legacy) giu y_dinh",
              isinstance(p2, dict) and (p2.get("khung") or {}).get("y_dinh") == "kiem_tra_ke_hoach", p2)
        check("V2h D1 khong chan cau cu co y_dinh",
              appmod._cau_ky_tuong_lai("vi", TODAY, p2) is None)
        _tk2 = _copy.deepcopy(ticket)
        _tk2.pop("y_dinh")
        p3 = _sel(_tk2)
        check("V2i select(ticket khong y_dinh) -> khung khong co y_dinh",
              isinstance(p3, dict) and "y_dinh" not in (p3.get("khung") or {}), p3)
        _m3 = appmod._cau_ky_tuong_lai("vi", TODAY, p3)
        check("V2j D1 van chan khi khong co y_dinh",
              _m3 is not None and "ch\u01b0a" in _m3, _m3)
        _ts._khung_luot.set(None)
        _luot = {"obj": _copy.deepcopy(legacy),
                 "khung": {"kind": "data", "chu_the": "san_xuat", "tool": "san_luong", "args": {}}}
        p4 = _asyncio.new_event_loop().run_until_complete(_ts.select(q, {}, "vi", luot=_luot))
        check("V2k select(luot, frame loc thieu y_dinh) van giu y_dinh",
              isinstance(p4, dict) and (p4.get("khung") or {}).get("y_dinh") == "kiem_tra_ke_hoach", p4)
        _stale = {"kind": "data", "chu_the": "san_xuat", "y_dinh": "kiem_tra_ke_hoach"}
        _ts._khung_luot.set(_stale)
        _luot2 = {"obj": {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}}
        p5 = _asyncio.new_event_loop().run_until_complete(_ts.select(q, {}, "vi", luot=_luot2))
        check("V2l y_dinh cu khong ro sang plan moi",
              isinstance(p5, dict) and "y_dinh" not in (p5.get("khung") or {}), p5)
        check("V2m frame luot truoc khong bi sua",
              _stale.get("y_dinh") == "kiem_tra_ke_hoach", _stale)
        # E300 reverse: an empty y_dinh does not exempt the future-period block.
        _tk3 = _copy.deepcopy(ticket)
        _tk3["y_dinh"] = ""
        p6 = _sel(_tk3)
        _m6 = appmod._cau_ky_tuong_lai("vi", TODAY, p6)
        check("V2n D1 van chan khi y_dinh rong",
              _m6 is not None and "ch\u01b0a" in _m6, _m6)
    finally:
        _stub.chat_async = _stub_chat
        _stub.has_keys = _stub_keys
        _ts._khung_luot.set(None)


def main():
    phan_d1()
    phan_d2()
    phan_d3()
    phan_y_dinh()
    phan_ratchet()
    print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
