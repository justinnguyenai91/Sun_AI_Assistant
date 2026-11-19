# -*- coding: utf-8 -*-
"""B65-2b L2 tester (tester4) — ca lam hong theo lop, dung lai khung test_b65_2b_l2 (exec phan khung, 0 Groq that).

1. Co TAT: payload / ban ghi byte-y-het tren nhieu nhanh /analyze (bang, hoi lai, chat, loi, bang rong), 0 goi viet lai.
2. Co BAT: cau DUNG khong bi thay (so khop du lieu, H57 dem/tong nhan, ngay/gio/ky, ten line/model/ma lo, % co san,
   vi/en/ko); cau SAI (so bia, hieu / ty le tu tinh) bi thay; viet lai them so moi -> cau mau.
3. ContextVar llm_viet khong ro giua request (gather 2 task; 6 request /analyze song song).
4. Cau mau: 0 so la, khong nhan noi bo (Σ, ÷, khoa JSON, loi dan cho LLM), dung ngon ngu.
5. Khong lo prompt / token / van ban cau trong log + ban ghi.
6. Hoi thoai: cau sau chan duoc luu vao lich su.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import copy
import json
import os
import re
import sys
import threading

_AQ = os.path.abspath(os.path.dirname(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(_AQ, "..")))
_src = open(os.path.join(_AQ, "test_b65_2b_l2.py"), encoding="utf-8").read()
_src = _src[:_src.index("logging.disable(logging.NOTSET)")]
_ns = {"__file__": os.path.join(_AQ, "test_b65_2b_l2.py"), "__name__": "khung_l2"}
exec(compile(_src, "khung_l2", "exec"), _ns)
globals().update({k: v for k, v in _ns.items() if not k.startswith("__")})
import logging  # noqa: E402

HANGUL = re.compile(r"[가-힣]")
NHAN_NOI_BO = ("Σ", "÷", "nhan_dinh", "trang_thai", "BẢN NHẬN ĐỊNH", "NHẬN ĐỊNH", "state the figures only",
               "chỉ nêu số", "draw no good/bad", "không kết luận", "{", "}", "[{", "```", "KIEM_SO",
               "kiem_so", "null")

ROWS = [{"lineCode": "Line 12", "model": "DT04", "lotNo": "4PP03030101", "qty": 150, "ngay": "2026-10-15",
         "ok": 120, "ng": 30, "rate": 80.0, "status": "Dừng"},
        {"lineCode": "Line 3", "model": "DT05", "lotNo": "4PP03030102", "qty": 50, "ngay": "2026-10-16",
         "ok": 50, "ng": 0, "rate": 100.0, "status": "Chạy"}]
Q = "sản lượng theo line tháng 10"


def r2(text, tra=None, llm=True, **kw):
    kw.setdefault("nd", False)
    kw.setdefault("rows", ROWS)
    kw.setdefault("cau_hoi", Q)
    return _chay(text, tra=tra, llm=llm, **kw)


# ------------------------------------------------------------------ 2. cau dung khong bi thay
def phan_dung():
    dung = [
        "Line 12 làm 150 sản phẩm, model DT04, lô 4PP03030101.",
        "Ngày 15/10/2026 Line 12 đạt 80%.",
        "Từ 31/12/2025 đến 01/01/2026 không có dữ liệu.",
        "Lúc 08:30 và 14h45 Line 12 dừng.",
        "Tổng 200 sản phẩm, 2 line (Line 12 và Line 3).",
        "Tháng 10 năm 2026, tuần 42, quý 4.",
        "Có 1 line đang Dừng, 1 line đang Chạy.",
        "Line 12 produced 150 units; DT04; 4PP03030101.",
        "Line 12는 150개를 생산했습니다.",
        "2026년 10월 15일 Line 12 80%",
        "OK 120, NG 30, tổng 150.",
        "Top 1 là Line 12; ca 1, ca 2.",
        "Line 3 (DT05) làm 50, lô 4PP03030102, đạt 100%.",
        "**Line 12**: 150 (80%)\n\n| Line | SL |\n|---|---|\n| Line 12 | 150 |\n| Line 3 | 50 |",
        "Line 12: 150; Line 3: 50 — tổng 200 (ngày 15/10 và 16/10).",
    ]
    for t in dung:
        rec, p, ngoi, log, n = r2(t, tra="X 999")
        check("DUNG giu nguyen: %r -> %r" % (t[:50], rec), rec and rec["hanh_dong"] == "giu" and p["chat_text"] == t
              and ngoi == 0)
    # dau vao rong / khoang trang: giu nguyen, khong goi
    for t in ("", "  ", "\n"):
        rec, p, ngoi, log, n = r2(t, tra="X 5")
        check("RONG %r bo qua, 0 goi" % t, rec and rec["hanh_dong"] == "bo_qua" and ngoi == 0 and p["chat_text"] == t)
    # cau SAI bi thay (llm=True)
    sai = ["Line 12 làm 777 sản phẩm.", "Line 12 đạt 75%.", "Tỉ lệ lỗi Line 12 là 20%.", "Có 3 line đang chạy.",
           "Giảm 12% so với tuần trước.", "Line 12 làm 150, Line 3 làm 50, chênh 37.",
           "Line 12 made 150 units, up 33% on last week.", "Line 12는 999개를 생산했습니다.",
           "Tháng 10 có 31 ngày, sản lượng 12345."]
    for t in sai:
        rec, p, ngoi, log, n = r2(t, tra=None)
        ok = bool(rec) and rec["hanh_dong"] in ("cau_mau", "cau_co_dinh") and not _la(p["chat_text"], n, Q)
        check("SAI bi thay: %r -> %r" % (t[:50], rec), ok and p["chat_text"] != t)
    # viet lai them so moi / giu nguyen cau sai / doi sang cau sai khac
    for tra in ("Line 12 làm 150, tăng 5%.", "Line 12 làm 777.", "Line 12 làm 150 (trung bình 91.7).",
                "Line 12 làm 150 và Line 3 làm 50, tổng 250."):
        rec, p, ngoi, log, n = r2("Line 12 đạt 75%.", tra=tra)
        check("VIET LAI them so moi %r -> cau mau/co dinh, 0 so la" % tra[:30],
              rec and rec["hanh_dong"] in ("cau_mau", "cau_co_dinh") and not _la(p["chat_text"], n, Q)
              and ngoi == 1)
    # viet lai bo het chu so (sach) -> dung cau viet lai
    rec, p, ngoi, log, n = r2("Line 12 đạt 75%.", tra="Line 12 làm 150 sản phẩm.")
    check("VIET LAI sach -> dung (%r)" % rec, rec and rec["hanh_dong"] == "viet_lai"
          and p["chat_text"] == "Line 12 làm 150 sản phẩm.")
    # viet lai sach nhung toan chu "toi khong biet" van duoc dung (khong goi lai) - chi 1 luot
    rec, p, ngoi, log, n = r2("Line 12 đạt 75%.", tra="Không có thông tin.")
    check("VIET LAI chu khong so -> dung, 1 goi", rec and rec["hanh_dong"] == "viet_lai" and ngoi == 1)
    # cau tat dinh (khong LLM) co so la: giu nguyen
    rec, p, ngoi, log, n = r2("Line 12 đạt 75%.", tra="Y 1", llm=False)
    check("TAT DINH so la: chi log (%r)" % rec, rec and rec["hanh_dong"] == "chi_log"
          and p["chat_text"] == "Line 12 đạt 75%." and ngoi == 0)
    # cau LLM co ca so DUNG lan SAI: so sai het sau viet lai, cau khong con 75%
    rec, p, ngoi, log, n = r2("Line 12 làm 150 (đạt 75%), Line 3 làm 50.", tra="Line 12 làm 150, Line 3 làm 50.")
    check("DUNG+SAI -> viet lai giu so dung", rec and rec["hanh_dong"] == "viet_lai" and "75" not in p["chat_text"])


# ------------------------------------------------------------------ 4/5. cau mau
def phan_cau_mau():
    for loc in ("vi", "en", "ko", "ko-KR", "en-GB", "fr", "", None, "VI"):
        rec, p, ngoi, log, n = _chay(BIA, tra=BIA, locale=loc)
        ct = p["chat_text"]
        check("MAU %r hanh dong (%r)" % (loc, rec), rec and rec["hanh_dong"] in ("cau_mau", "cau_co_dinh"))
        check("MAU %r 0 so la" % (loc,), not _la(ct, n))
        for nhan in NHAN_NOI_BO:
            check("MAU %r khong lo nhan noi bo %r (%r)" % (loc, nhan, ct[:90]), nhan not in ct)
        if str(loc or "").lower().startswith("ko"):
            body = ct.split("\n", 1)[1] if "\n" in ct else ""
            check("MAU ko: noi dung dung tieng Han, khong tieng Anh tron (%r)" % body[:60],
                  (not body) or HANGUL.search(body))
        if str(loc or "").lower().startswith("en"):
            check("MAU en: khong tieng Viet", not re.search(r"[ăâêôơưđáàảãạ]", ct))
    # cau mau khong trung nguyen cau goc / cau viet lai sai
    rec, p, ngoi, log, n = _chay(BIA, tra="Chênh 23 sản phẩm tăng 5%.")
    check("MAU khong chua cau goc / cau viet lai", "Chênh 23" not in p["chat_text"] and "chênh 23" not in p["chat_text"]
          and "5%" not in p["chat_text"])
    # nhan dinh co chuoi "so la" cai vao ten: dong mau khong duoc co so la
    for _ in range(3):
        rec, p, ngoi, log, n = _chay(BIA, tra=BIA, cau_hoi="chênh bao nhiêu 20")
        check("MAU cau hoi chua so 20: kiem lai 0 so la (%r)" % rec, not _la(p["chat_text"], n, "chênh bao nhiêu 20"))
    # nhan_dinh hu: khong nem, ra cau co dinh
    for nd_hong in ([{"tong": "x"}], [None], "chuoi", [{"trang_thai": 5}], [[[[[[{"tong": 1}]]]]]]):
        _dat_co("1")
        GiaLLM.tra = BIA
        BatLog.dong = []

        async def _f():
            kiem_so.begin()
            kiem_so.ghi_nguon(nhan_dinh=nd_hong)
            kiem_so.danh_dau_llm()
            p = {"chat_text": BIA, "planner_result": {"data": copy.deepcopy(BANG)}}
            return await chan_so.xu_ly(p, Q, "vi"), p
        try:
            rec, p = asyncio.run(_f())
            ok = rec is not None and not CHU_SO.search(p["chat_text"]) or (
                rec and rec["hanh_dong"] in ("cau_mau", "viet_lai"))
        except Exception:  # noqa: BLE001
            ok = False
        _dat_co(None)
        check("MAU nhan_dinh hu %r khong nem" % (str(nd_hong)[:30],), ok)


# ------------------------------------------------------------------ 5. khong lo prompt / van ban cau trong log
def phan_ro_ri():
    bi_mat = "Sản lượng L1 là 4242, chênh 7373 sản phẩm."
    rec, p, ngoi, log, n = _chay(bi_mat, tra="Nội dung viết lại 5151 " + TOKEN_DV)
    tat_ca = "\n".join(log) + json.dumps(rec, ensure_ascii=False) + p["chat_text"]
    for x in ("4242", "7373", "5151", TOKEN_DV, "You correct a factory", "QUESTION:", "DATA:", "NOT add"):
        check("RO RI khong lo %r trong log/ban ghi/cau mau" % x, x not in tat_ca)
    # exception mang noi dung nhay cam: ly_do chi la ten lop
    class Loi(Exception):
        pass
    rec, p, ngoi, log, n = _chay(BIA, tra=Loi("Bearer " + TOKEN_DV + " system prompt"))
    tat_ca = "\n".join(log) + json.dumps(rec, ensure_ascii=False) + p["chat_text"]
    check("RO RI exception nhay cam khong vao log/ban ghi", TOKEN_DV not in tat_ca and "system prompt" not in tat_ca)
    # prompt gui di viet lai: khong chua khoa API / token cau hinh (chi cau hoi + cau + du lieu)
    rec, p, ngoi, log, n = _chay(BIA, tra=SACH, cau_hoi="sản lượng tháng 10")
    msg = json.dumps(GiaLLM.goi[0] if GiaLLM.goi else [], ensure_ascii=False)
    check("RO RI prompt viet lai khong mang token dich vu / API_KEY (%d)" % ngoi,
          TOKEN_DV not in msg and API_KEY not in msg and 'groq' not in msg.lower())


# ------------------------------------------------------------------ 3. ContextVar khong ro
def phan_contextvar():
    _dat_co("1")
    GiaLLM.tra = SACH
    GiaLLM.goi = []
    ket = {}

    async def llm_req():
        kiem_so.begin()
        kiem_so.ghi_nguon(nhan_dinh=[_nd(), None])
        await asyncio.sleep(0.02)
        kiem_so.danh_dau_llm()
        await asyncio.sleep(0.05)
        p = {"chat_text": BIA, "planner_result": {"data": copy.deepcopy(BANG)}}
        ket["llm"] = (await chan_so.xu_ly(p, Q, "vi"), p)

    async def tat_dinh_req():
        kiem_so.begin()
        kiem_so.ghi_nguon(nhan_dinh=[_nd(), None])
        await asyncio.sleep(0.04)
        p = {"chat_text": BIA, "planner_result": {"data": copy.deepcopy(BANG)}}
        ket["td"] = (await chan_so.xu_ly(p, Q, "vi"), p)
        await asyncio.sleep(0.05)
        ket["td_sau"] = kiem_so.llm_viet()

    async def main():
        await asyncio.gather(asyncio.create_task(llm_req()), asyncio.create_task(tat_dinh_req()),
                             asyncio.create_task(tat_dinh_req()))
    try:
        asyncio.run(main())
    finally:
        _dat_co(None)
    check("CTX LLM request: viet lai (%r)" % (ket["llm"][0],), ket["llm"][0]["hanh_dong"] == "viet_lai")
    check("CTX request tat dinh song song khong ro llm_viet (%r)" % (ket["td"][0],),
          ket["td"][0]["hanh_dong"] == "chi_log" and ket["td"][1]["chat_text"] == BIA and ket["td_sau"] is False)
    # request moi sau request LLM trong CUNG context cha: begin() dat lai
    async def tuan_tu():
        kiem_so.begin()
        kiem_so.danh_dau_llm()
        kiem_so.begin()
        return kiem_so.llm_viet()
    check("CTX begin() lai xoa co llm_viet", asyncio.run(tuan_tu()) is False)
    # to_thread: danh dau trong thread cua request -> thay trong request (nhu route_llm to_thread)
    async def thr():
        kiem_so.begin()
        await asyncio.to_thread(kiem_so.danh_dau_llm)
        return kiem_so.llm_viet()
    check("CTX danh dau trong to_thread thay duoc o request", asyncio.run(thr()) is True)
    # 6 request /analyze song song qua thread: 3 LLM (cau sai) + 3 tat dinh (cau co so la, khong LLM)
    client = TestClient(appmod.app, raise_server_exceptions=False)
    ket2 = []
    khoa = threading.Lock()
    goc_an = synthesis.generate_analysis

    async def an_theo_cau(**kw):
        q = str(kw.get("question") or kw.get("user_input") or kw.get("query") or "")
        await asyncio.sleep(0.05)
        if "LLMX" in json.dumps(kw, ensure_ascii=False, default=str):
            kiem_so.danh_dau_llm()
        return BIA

    synthesis.generate_analysis = an_theo_cau
    Groq.plan = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"},
                 "khung": {"loai_cau": "data", "thoi_gian": {"kieu": "ky_lich", "nguyen_van": "hôm nay", "don_vi": "ngay", "vi_tri": "nay"}}}
    GiaLLM.tra = SACH
    _dat_co("1")

    def chay(i):
        llm = (i % 2 == 0)
        r = goi_analyze(client, "/analyze", json={"input": ("LLMX " if llm else "") + "sản lượng hôm nay theo line",
                                          "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": "ss%d" % i,
                                                      "factoryCode": "TMS"}},
                        headers={"Authorization": "Bearer " + API_KEY})
        with khoa:
            ket2.append((llm, r.status_code, (r.json() or {}).get("chat_text")))
    try:
        ths = [threading.Thread(target=chay, args=(i,)) for i in range(6)]
        for t in ths:
            t.start()
        for t in ths:
            t.join(60)
    finally:
        synthesis.generate_analysis = goc_an
        _dat_co(None)
    check("CTX 6 request song song hoan tat (%d)" % len(ket2), len(ket2) == 6)
    # luu y: neu kwargs khong mang cau hoi thi "LLMX" khong xuat hien -> tat ca tat dinh; chi kiem khong ro
    for llm, code, ct in ket2:
        if not llm:
            check("CTX song song: request tat dinh khong bi thay cau (%r)" % (ct,), code == 200 and _ns["bo_khung"](ct) == BIA)


# ------------------------------------------------------------------ 1/6. co TAT tren nhieu nhanh /analyze + lich su
def _hoi2(client, text, plan, sid="s_t4", plan_exec=None):
    Groq.plan = plan
    GiaLLM.tra = SACH
    GiaLLM.goi = []
    FC.store.clear()
    RECORDS.clear()
    BatLog.dong = []
    goc = appmod.planner
    if plan_exec is not None:
        appmod.planner = plan_exec
    try:
        r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": sid,
                                                                        "factoryCode": "TMS"}},
                        headers={"Authorization": "Bearer " + API_KEY})
    finally:
        appmod.planner = goc
    try:
        b = r.json()
    except Exception:  # noqa: BLE001
        b = {}
    logs = [json.loads(m[len("[KiemSo] "):]) for m in BatLog.dong if m.startswith("[KiemSo] {")]
    return r.status_code, b, logs, list(RECORDS), len(GiaLLM.goi)


class PlanRong:
    @staticmethod
    async def execute(request):
        dec = {"entity": "production", "action": "statistic", "group_by": ["line"], "order_by": None, "limit": None,
               "metrics": None, "template_id": "x", "adapter": "oee", "viz": "table",
               "filters": {"factoryCode": "TMS", "from": HOM_NAY, "to": HOM_NAY}}
        return {"data": [], "count": 0, "_execution_plan": dec, "_semantic_plan": None}


class PlanLoi:
    @staticmethod
    async def execute(request):
        raise RuntimeError("b65-2b-l2-tester: planner hong " + TOKEN_DV)


def phan_nhanh_tat():
    client = TestClient(appmod.app, raise_server_exceptions=False)
    nhanh = [
        ("bang", "sản lượng hôm nay theo line", {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}, None),
        ("chat", "xin chào Sun", {"kind": "chat"}, None),
        ("hoi_lai", "truy vết mã", {"kind": "data", "tool": "truy_vet", "entity": "trace", "args": {},
                                    "missing": ["ma"]}, None),
        ("bang_rong", "sản lượng hôm nay theo line", {"kind": "data", "tool": "san_luong",
                                                      "args": {"factory": "TMS"}}, PlanRong),
        ("loi", "sản lượng hôm nay theo line", {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}},
         PlanLoi),
        ("about", "giải thích bảng vừa rồi", {"kind": "about_result"}, None),
        ("rong", "", {"kind": "chat"}, None),
        ("ko", "오늘 라인별 생산량", {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}, None),
        ("en", "production today by line", {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}, None),
    ]
    goc_xl = chan_so.xu_ly

    async def _khong(*a, **k):
        return None
    for ten, q, plan, pe in nhanh:
        chan_so.xu_ly = _khong
        try:
            c0, b0, l0, r0, g0 = _hoi2(client, q, plan, plan_exec=pe)
        finally:
            chan_so.xu_ly = goc_xl
        for co in (None, "0", "off", "rác"):
            _dat_co(co)
            try:
                c, b, lg, rc, g = _hoi2(client, q, plan, plan_exec=pe)
            finally:
                _dat_co(None)
            check("TAT[%s] %r: body giong ban truoc L2" % (ten, co), c == c0 and _bo_bien(b) == _bo_bien(b0))
            check("TAT[%s] %r: lich su giong" % (ten, co), _bo_bien_rec(rc) == _bo_bien_rec(r0))
            check("TAT[%s] %r: log khong co chan, 0 goi" % (ten, co),
                  all("chan" not in x for x in lg) and g == g0 == 0 or ten in ("chat", "rong"))
        # co BAT tren nhanh khong phai LLM viet: cau khong co so la -> body y het (tru nhanh bang, ban ghi them chan)
        _dat_co("1")
        try:
            c, b, lg, rc, g = _hoi2(client, q, plan, plan_exec=pe)
        finally:
            _dat_co(None)
        if ten in ("chat", "hoi_lai", "bang_rong", "loi", "about", "rong", "ko", "en", "bang"):
            check("BAT[%s]: code giong, <=1 goi viet lai (chi nhanh bang LLM), khong lo token" % ten,
                  c == c0 and g <= (1 if ten in ("bang", "ko", "en") else 0)
                  and TOKEN_DV not in json.dumps(b, ensure_ascii=False))
            if ten in ("chat", "hoi_lai", "bang_rong", "loi", "rong"):
                check("BAT[%s]: chat_text giu y het (cau khong phai LLM viet)" % ten,
                      b.get("chat_text") == b0.get("chat_text"))


def phan_lich_su():
    # B65-3d L2: nd["moc"] hop le hoa chenh L1-L2 = 20 -> so la dung "chenh 23" (khong suy ra tu bang)
    client = TestClient(appmod.app, raise_server_exceptions=False)
    _dat_co("1")
    luu = []

    class CtxLuu(Ctx):
        async def save_message(self, **kw):
            luu.append(kw)
    goc = appmod.context_manager
    appmod.context_manager = CtxLuu()
    try:
        for tra, hd in (("Chênh 23 sản phẩm.", "cau_mau"), (SACH, "viet_lai")):
            luu.clear()
            c, b, lg, rc, g = _hoi2(client, "sản lượng hôm nay theo line", {"kind": "data", "tool": "san_luong",
                                                                           "args": {"factory": "TMS"}})
            GiaLLM.tra = tra
            c, b, lg, rc, g = (lambda: (lambda r: r)(_hoi2_tra(client, tra)))()
            ct = b.get("chat_text")
            check("LICH SU %s: ban ghi lich su = cau da chan" % hd,
                  rc and rc[0]["payload"].get("chat_text") == ct and "chênh 23" not in (ct or "").lower()
                  and "65%" not in json.dumps(rc[0]["payload"], ensure_ascii=False))
            tin = json.dumps(luu, ensure_ascii=False, default=str)
            check("LICH SU %s: save_message khong mang so bia 65%% / chenh 23" % hd,
                  "65%" not in tin and "hênh 23" not in tin)
    finally:
        appmod.context_manager = goc
        _dat_co(None)


def _hoi2_tra(client, tra):
    Groq.plan = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}
    GiaLLM.tra = tra
    FC.store.clear()
    RECORDS.clear()
    BatLog.dong = []
    r = goi_analyze(client, "/analyze", json={"input": "sản lượng hôm nay theo line",
                                      "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": "s_ls", "factoryCode": "TMS"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    b = r.json()
    return r.status_code, b, [], list(RECORDS), len(GiaLLM.goi)


# ------------------------------------------------------------------ dot bien
def phan_dot_bien():
    # thay luon cau dung -> test phai do
    goc = chan_so.kiem_so.kiem

    def _luon_la(text, *a, **k):
        r = goc(text, *a, **k)
        return dict(r, so_la=[{"gia_tri": "9", "ly_do": "x"}])

    def _chay_dung():
        rec, p, ngoi, log, n = r2("Line 12 làm 150 sản phẩm.", tra="X 999")
        check("E cau dung khong bi thay", rec and rec["hanh_dong"] == "giu")
    _dot_bien("moi cau deu bi coi la so la", lambda: setattr(chan_so.kiem_so, "kiem", _luon_la),
              lambda: setattr(chan_so.kiem_so, "kiem", goc), _chay_dung)
    # bo qua co llm_viet: cau tat dinh bi chan
    goc_l = kiem_so.llm_viet

    def _chay_td():
        rec, p, ngoi, log, n = r2("Line 12 đạt 75%.", tra=SACH, llm=False)
        check("E cau tat dinh chi log", rec and rec["hanh_dong"] == "chi_log")
    _dot_bien("llm_viet luon True", lambda: setattr(kiem_so, "llm_viet", lambda: True),
              lambda: setattr(kiem_so, "llm_viet", goc_l), _chay_td)


logging.disable(logging.NOTSET)
_h = BatLog()
logging.getLogger().addHandler(_h)
logging.getLogger().setLevel(logging.INFO)
install()
try:
    phan_dung()
    phan_cau_mau()
    phan_ro_ri()
    phan_contextvar()
    phan_nhanh_tat()
    phan_lich_su()
    phan_dot_bien()
finally:
    restore()
    logging.getLogger().removeHandler(_h)

fails, total = _ns["fails"], _ns["total"]
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
