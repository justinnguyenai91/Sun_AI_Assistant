# -*- coding: utf-8 -*-
"""B65-2b L2 — tang 7 bat chan so la sau co KIEM_SO_CHAN (app/ai/chan_so.py + cam vao analyze()).

A. Co: "0/false/off/rong/khong dat/rac" = tat, "1/true/yes/on" = bat (hoa thuong, khoang trang).
B. synthesis._groq_call tra chu -> kiem_so.llm_viet() True; tra rong / loi -> van False.
C. chan_so.xu_ly (LLM gia = monkeypatch synthesis._groq_chat, 0 Groq that):
   tat -> None + payload giong tung byte + 0 lan goi; sach -> giu; cau tat dinh co so la -> chi log;
   viet lai sach -> dung; viet lai van sai / them so moi / loi / het gio / rong / None / khong phai chuoi ->
   cau mau (kiem(cau mau) = 0) hoac cau co dinh khong chu so; vi / en / ko; so trong bang markdown;
   H57 = a (dem theo nhan giu, hieu tu tinh chan); khong lo token trong log / cau mau / ban ghi.
D. Qua /analyze (Groq / planner / Redis gia): co tat -> body + ban ghi kiem_so giong ban khong co L2 (so JSON);
   co bat -> blocks + lich su mang cau da chan, dong [KiemSo] co "chan".
E. Dot bien: bo kiem lai -> do; co tat ma van chan -> do.

Chay: python tests/test_b65_2b_l2.py   (tu thu muc Backend). Khong goi Groq / MES / Redis / DB that.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import copy
import io
import json
import logging
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b65-2b-l2"
TOKEN_DV = "tokB652bL2-DichVu-1a2b3c4d5e6f"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": TOKEN_DV, "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b652bl2:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in list(ENV) + ["KIEM_SO_CHAN"]}
os.environ.update(ENV)
os.environ.pop("KIEM_SO_CHAN", None)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import chan_so, groq_keys, kiem_so, llm_router, nhan_dinh, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0
IM = [False]  # dang chay dot bien: SAI la mong doi, khong in
CHU_SO = re.compile(r"\d")


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        if not IM[0]:
            print("SAI ", name)


def bo_khung(ct):
    """B98+B101: moi cau co du lieu mo dau bang dong KHUNG do ma gan ("**Sản lượng** · TMS · hôm nay …"), roi moi toi
    cau tra loi chinh. Test nay kiem cau tra loi chinh (cau LLM / cau mau) -> bo doan khung dau (chi khi co " · ")."""
    ct = ct if isinstance(ct, str) else ""
    dau, _, sau = ct.partition("\n\n")
    return sau if sau and " · " in dau else ct


class BatLog(logging.Handler):
    dong = []

    def emit(self, record):
        try:
            BatLog.dong.append(record.getMessage())
        except Exception:  # noqa: BLE001
            pass


def _dat_co(v):
    if v is None:
        os.environ.pop("KIEM_SO_CHAN", None)
    else:
        os.environ["KIEM_SO_CHAN"] = v


# ============================================================================ A. co
def phan_a():
    for v in (None, "", "0", "false", "FALSE", "off", " Off ", "no", "rác", "2", "tắt", "  ", "truee", "0n"):
        _dat_co(v)
        check("A co %r -> tat" % (v,), kiem_so.bat_chan() is False)
    for v in ("1", "true", "TRUE", "True", "on", "ON", " on ", "\t1\n", "yes"):
        _dat_co(v)
        check("A co %r -> bat" % (v,), kiem_so.bat_chan() is True)
    _dat_co(None)


# ============================================================================ B. danh dau llm_viet
def phan_b():
    goc = groq_keys.chat_async

    async def _tra(chu):
        async def f(payload, timeout):
            return {"choices": [{"message": {"content": chu}, "finish_reason": "stop"}]}
        groq_keys.chat_async = f
        kiem_so.begin()
        try:
            await synthesis._groq_call([{"role": "user", "content": "x"}])
        except Exception:  # noqa: BLE001
            pass
        return kiem_so.llm_viet()

    async def _loi():
        async def f(payload, timeout):
            raise RuntimeError("429 gia")
        groq_keys.chat_async = f
        kiem_so.begin()
        await REAL["groq_chat"]([{"role": "user", "content": "x"}])
        return kiem_so.llm_viet()

    try:
        check("B _groq_call tra chu -> llm_viet", asyncio.run(_tra("L1 làm 100.")) is True)
        check("B _groq_call tra rong -> khong llm_viet", asyncio.run(_tra("   ")) is False)
        check("B _groq_call tra None -> khong llm_viet", asyncio.run(_tra(None)) is False)
        check("B Groq loi -> khong llm_viet", asyncio.run(_loi()) is False)
    finally:
        groq_keys.chat_async = goc
    kiem_so.begin()
    check("B begin() -> llm_viet False", kiem_so.llm_viet() is False)
    kiem_so._state.set(None)
    kiem_so.danh_dau_llm()  # chua begin -> khong nem
    check("B chua begin -> llm_viet False, khong nem", kiem_so.llm_viet() is False)


# ============================================================================ C. chan_so.xu_ly
BANG = [{"lineCode": "L1", "totalPlanQty": 200, "totalActualQty": 100},
        {"lineCode": "L2", "totalPlanQty": 100, "totalActualQty": 80}]
SACH = "Sản lượng L1 là 100, L2 là 80; tổng 180 sản phẩm."
# B65-3d L2: nd["moc"] (moc noi tai) hop le hoa chenh L1-L2 = 20 -> so la dung 23 (khong suy ra tu BANG)
BIA = "Sản lượng L1 là 100, L2 là 80; chênh 23 sản phẩm, trung bình đạt 65% kế hoạch."


class GiaLLM:
    tra = None      # chuoi / None / Exception / "SLEEP"
    goi = []

    @staticmethod
    async def chat(messages, max_tokens=None):
        GiaLLM.goi.append(copy.deepcopy(messages))
        t = GiaLLM.tra
        if isinstance(t, BaseException):
            raise t
        if t == "SLEEP":
            await asyncio.sleep(5)
            return SACH
        return t


def _nd():
    return nhan_dinh.nhan_dinh(copy.deepcopy(BANG), "production", ("2026-10-01", "2026-10-15"),
                               {"factory": "TMS", "from": "2026-10-01", "to": "2026-10-15"}, "TMS")


def _chay(text, tra=None, llm=True, co="1", nd=True, bang=True, locale="vi", cau_hoi="sản lượng tháng 10 theo line",
          rows=None, payload_them=None):
    """Mot request gia: begin + ghi nguon nhu synthesis + LLM gia -> (rec, payload, so lan goi, log)."""
    _dat_co(co)
    GiaLLM.tra = tra
    GiaLLM.goi = []
    BatLog.dong = []
    r = copy.deepcopy(rows if rows is not None else BANG)

    async def _f():
        kiem_so.begin()
        if nd:
            kiem_so.ghi_nguon(nhan_dinh=[_nd(), None])
        if llm:
            kiem_so.danh_dau_llm()
        p = {"chat_text": text, "planner_result": {"data": r if bang else []}, "intent": {"source": "x"}}
        p.update(payload_them or {})
        rec = await chan_so.xu_ly(p, cau_hoi, locale)
        return rec, p, kiem_so.nguon_payload(p)

    rec, p, n = asyncio.run(_f())
    _dat_co(None)
    return rec, p, len(GiaLLM.goi), list(BatLog.dong), n


def _la(text, n, q="sản lượng tháng 10 theo line"):
    return [x["gia_tri"] for x in kiem_so.kiem(text, q, n)["so_la"]]


def phan_c_tat():
    """Co tat: None, payload giong tung byte, 0 lan goi LLM (moi gia tri tat)."""
    for co in (None, "0", "off", "", "rác"):
        p0 = {"chat_text": BIA, "planner_result": {"data": copy.deepcopy(BANG)}, "intent": {"source": "x"}}
        truoc = json.dumps(p0, ensure_ascii=False, sort_keys=True)
        rec, p, ngoi, _log, _n = _chay(BIA, tra=SACH, co=co, payload_them=None)
        check("C tat %r: tra None" % (co,), rec is None)
        check("C tat %r: chat_text giu nguyen" % (co,), p.get("chat_text") == BIA)
        check("C tat %r: payload giong tung byte" % (co,), json.dumps(p, ensure_ascii=False, sort_keys=True) == truoc)
        check("C tat %r: 0 lan goi LLM" % (co,), ngoi == 0)


def phan_c_bat():
    # sach -> giu, khong goi
    rec, p, ngoi, _l, n = _chay(SACH, tra="X 999")
    check("C sach: giu (%r)" % rec, rec and rec["hanh_dong"] == "giu" and p["chat_text"] == SACH and ngoi == 0)
    # cau tat dinh co so la -> chi log
    rec, p, ngoi, log, n = _chay(BIA, tra=SACH, llm=False)
    check("C tat dinh co so la: chi_log, khong sua, 0 goi (%r)" % rec,
          rec and rec["hanh_dong"] == "chi_log" and p["chat_text"] == BIA and ngoi == 0 and rec["so_la_truoc"] == 2)
    check("C tat dinh: co dong log chi_log", any("chi ghi log" in m for m in log))
    # viet lai sach -> dung
    rec, p, ngoi, log, n = _chay(BIA, tra=SACH)
    check("C viet lai sach: dung cau moi (%r)" % rec,
          rec and rec["hanh_dong"] == "viet_lai" and p["chat_text"] == SACH and rec.get("so_la_sau") == 0)
    check("C viet lai: dung 1 lan goi (%d)" % ngoi, ngoi == 1)
    msg = json.dumps(GiaLLM.goi[0] if GiaLLM.goi else [], ensure_ascii=False)
    check("C prompt viet lai neu so la + cau goc + du lieu", '\\"23\\"' in msg and '\\"65%\\"' in msg
          and "chênh 23" in msg and "L1" in msg and "NOT add" in msg)
    # viet lai van sai -> cau mau tu nhan dinh, 0 so la, van 1 lan goi
    rec, p, ngoi, log, n = _chay(BIA, tra="Sản lượng L1 là 100; chênh 23 sản phẩm.")
    check("C van sai: cau_mau (%r)" % rec, rec and rec["hanh_dong"] == "cau_mau" and rec.get("ly_do") == "van_con_so_la")
    check("C van sai: kiem(cau mau) = 0 (%r)" % _la(p["chat_text"], n), not _la(p["chat_text"], n))
    check("C van sai: cau mau co so tu nhan dinh + dau tieng Viet (%r)" % p["chat_text"],
          p["chat_text"].startswith("Tóm tắt từ dữ liệu") and CHU_SO.search(p["chat_text"])
          and "BẢN NHẬN ĐỊNH" not in p["chat_text"] and "23 sản phẩm" not in p["chat_text"])
    check("C van sai: chi 1 lan goi (%d)" % ngoi, ngoi == 1)
    # viet lai them so moi
    rec, p, ngoi, log, n = _chay(BIA, tra="Sản lượng L1 là 100, L2 là 80, tăng 12% so với tháng trước.")
    check("C them so moi: cau_mau (%r)" % rec, rec and rec["hanh_dong"] == "cau_mau" and not _la(p["chat_text"], n)
          and "12%" not in p["chat_text"])
    # Groq loi / het gio / rong / None / khong phai chuoi
    goc_to = chan_so.TIMEOUT_VIET_LAI
    chan_so.TIMEOUT_VIET_LAI = 0.05
    try:
        for ten, tra, ly in (("loi", RuntimeError("Groq 500 " + TOKEN_DV), "loi_RuntimeError"),
                             ("het_gio", "SLEEP", "het_gio"), ("rong", "", "rong"), ("trang", "  \n ", "rong"),
                             ("None", None, "rong"), ("so", 123, "rong"), ("dict", {"a": 1}, "rong")):
            rec, p, ngoi, log, n = _chay(BIA, tra=tra)
            check("C Groq %s: cau_mau, ly_do %s (%r)" % (ten, ly, rec),
                  rec and rec["hanh_dong"] == "cau_mau" and rec.get("ly_do") == ly and not _la(p["chat_text"], n))
            check("C Groq %s: 1 lan goi" % ten, ngoi == 1)
            check("C Groq %s: khong lo token/khoa trong log + cau + ban ghi" % ten,
                  TOKEN_DV not in "\n".join(log) + p["chat_text"] + json.dumps(rec, ensure_ascii=False))
    finally:
        chan_so.TIMEOUT_VIET_LAI = goc_to
    # _groq_chat that (bat loi -> None) voi _groq_call nem loi -> "rong", khong nem ra ngoai
    goc_chat, goc_call = REAL["groq_chat"], synthesis._groq_call

    async def _nem(*a, **k):
        raise RuntimeError("Bearer " + TOKEN_DV)
    synthesis._groq_chat = goc_chat
    synthesis._groq_call = _nem
    try:
        rec, p, ngoi, log, n = _chay(BIA)
        check("C _groq_call nem loi qua _groq_chat that: cau_mau (%r)" % rec,
              rec and rec["hanh_dong"] == "cau_mau" and not _la(p["chat_text"], n))
    finally:
        synthesis._groq_call = goc_call
        synthesis._groq_chat = GiaLLM.chat
    # khong co nhan dinh -> cau co dinh khong so, co bang -> "bảng"; khong bang -> hoi lai
    rec, p, ngoi, log, n = _chay(BIA, tra=None, nd=False)
    check("C khong nhan dinh + bang: cau_co_dinh khong chu so, 'bảng' (%r)" % p["chat_text"],
          rec and rec["hanh_dong"] == "cau_co_dinh" and not CHU_SO.search(p["chat_text"]) and "bảng" in p["chat_text"])
    rec, p, ngoi, log, n = _chay("Có 7 line đang chạy.", tra=None, nd=False, bang=False, rows=[])
    check("C khong nhan dinh, khong bang: cau co dinh hoi lai (%r)" % p["chat_text"],
          rec and rec["hanh_dong"] == "cau_co_dinh" and not CHU_SO.search(p["chat_text"])
          and "hỏi lại" in p["chat_text"])
    # vi / en / ko
    for loc, dau, co_dinh in (("en", "Summary from the data", "table below"), ("ko", "데이터 요약", "표"),
                              ("en-US", "Summary from the data", "table below"), ("ko-KR", "데이터 요약", "표")):
        rec, p, ngoi, log, n = _chay("L1 made 100, L2 made 80; gap 23 units.", tra="L1 made 100, gap 23.", locale=loc,
                                     cau_hoi="production by line")
        check("C %s cau mau: dau dung ngon ngu, 0 so la (%r)" % (loc, p["chat_text"][:60]),
              rec and rec["hanh_dong"] == "cau_mau" and p["chat_text"].startswith(dau)
              and not _la(p["chat_text"], n, "production by line"))
        sys_msg = GiaLLM.goi[0][0]["content"] if GiaLLM.goi else ""
        check("C %s prompt viet lai dung ngon ngu" % loc,
              ("Korean" in sys_msg) if loc.startswith("ko") else ("English" in sys_msg))
        rec, p, ngoi, log, n = _chay("L1 made 100; gap 23.", tra=None, nd=False, locale=loc, cau_hoi="production")
        check("C %s cau co dinh khong so (%r)" % (loc, p["chat_text"]),
              rec["hanh_dong"] == "cau_co_dinh" and co_dinh in p["chat_text"] and not CHU_SO.search(p["chat_text"]))
    rec, p, ngoi, log, n = _chay(BIA, tra="Sản lượng L1 là 100.")
    check("C vi viet lai giu tieng Viet trong prompt", "tiếng Việt" in GiaLLM.goi[0][0]["content"])
    # cac cau co dinh khong co chu so (moi ngon ngu)
    for d in (chan_so._DAU_MAU, chan_so._CO_DINH_BANG, chan_so._CO_DINH_KHONG_BANG):
        check("C cau co dinh / dau cau mau 0 chu so (%r)" % list(d), not any(CHU_SO.search(v) for v in d.values()))
    # so trong bang markdown + markdown dam
    md = "**Tổng hợp**\n\n| Line | Sản lượng |\n|---|---|\n| L1 | **100** |\n| L2 | 999 |\n"
    rec, p, ngoi, log, n = _chay(md, tra="| Line | Sản lượng |\n|---|---|\n| L1 | **100** |\n| L2 | **80** |")
    check("C bang markdown: 999 bi bat, viet lai sach dung (%r)" % rec,
          rec and rec["so_la_truoc"] == 1 and rec["hanh_dong"] == "viet_lai" and "999" not in p["chat_text"])
    rec, p, ngoi, log, n = _chay(md, tra="| L2 | 999 |")
    check("C bang markdown viet lai van 999: cau mau", rec and rec["hanh_dong"] == "cau_mau"
          and "999" not in p["chat_text"])
    # payload co bang + chu: bang (planner_result) khong bi dung, chi chat_text doi
    rec, p, ngoi, log, n = _chay(BIA, tra=None)
    check("C payload bang + chu: planner_result giu nguyen", p["planner_result"]["data"] == BANG)
    # H57 = a: dem theo nhan (2 line Dung) giu; hieu LLM tu tinh (chenh 3) chan
    tt = [{"lineCode": "L1", "status": "Dừng", "qty": 25}, {"lineCode": "L2", "status": "Dừng", "qty": 9},
          {"lineCode": "L3", "status": "Chạy", "qty": 40}]
    rec, p, ngoi, log, n = _chay("Có 2 line đang Dừng (tổng 34), 1 line đang Chạy.", tra=None, nd=False, rows=tt)
    check("C H57 dem / tong theo nhan khop: giu (%r)" % rec, rec and rec["hanh_dong"] == "giu" and ngoi == 0)
    rec, p, ngoi, log, n = _chay("L1 làm 25, L2 làm 9, chênh 16.", tra=None, nd=False, rows=tt)
    check("C H57 hieu LLM tu tinh: chan (%r)" % rec, rec and rec["so_la_truoc"] == 1
          and rec["hanh_dong"] == "cau_co_dinh")
    # token trong cau hoi / cau goc: khong vao log, cau mau, ban ghi
    rec, p, ngoi, log, n = _chay(BIA + " " + TOKEN_DV, tra=None, cau_hoi="token " + TOKEN_DV + " sản lượng")
    check("C token: khong lo trong log / cau mau / ban ghi",
          TOKEN_DV not in "\n".join(log) + p["chat_text"] + json.dumps(rec, ensure_ascii=False))
    # dau vao rac: khong nem
    for pl in (None, [], "x", {"chat_text": None}, {"chat_text": 5}, {"chat_text": "   "}, {}):
        _dat_co("1")
        try:
            r = asyncio.run(chan_so.xu_ly(copy.deepcopy(pl), None, None))
            ok = r is not None and r["hanh_dong"] == "bo_qua"
        except Exception:  # noqa: BLE001
            ok = False
        _dat_co(None)
        check("C payload rac %r -> bo_qua, khong nem" % (pl,), ok)
    # loi giua chung (kiem lai nem) -> cau co dinh, khong nem
    goc_k = kiem_so.kiem
    dem = [0]

    def _kiem_nem(*a, **k):
        dem[0] += 1
        if dem[0] >= 2:
            raise RuntimeError("hong")
        return goc_k(*a, **k)
    chan_so.kiem_so.kiem = _kiem_nem
    try:
        rec, p, ngoi, log, n = _chay(BIA, tra=SACH)
    finally:
        chan_so.kiem_so.kiem = goc_k
    check("C kiem lai nem: cau co dinh, khong nem (%r)" % rec,
          rec and rec["hanh_dong"] == "cau_co_dinh" and not CHU_SO.search(p["chat_text"]))


def phan_c_mau():
    """Vong sua 1 (tester4): cau mau dung tu so lieu co cau truc theo ngon ngu, khong chep van ban danh cho LLM."""
    noi_bo = ("Σ", "÷", "chỉ nêu số", "không kết luận", "state the figures", "draw no", "BẢN NHẬN ĐỊNH",
              "ASSESSMENT", "{", "_")
    nd_gia = {"tong": {"plan_attainment": {"gop": True, "gia_tri": 60.0},
                       "defect": {"gop": True, "gia_tri": float("nan")},
                       "yield": {"gop": False, "ly_do": "x"}},
              "co_nguong": True,
              "trang_thai": [{"chi_so": "plan_attainment", "trang_thai": "đạt", "ten": "L2", "gia_tri": 80},
                             {"chi_so": "plan_attainment", "trang_thai": "không đạt", "ten": "L1", "gia_tri": 50}],
              "xep_hang": [{"chi_so": "plan_attainment", "khoa": "lineCode", "cao_nhat": [["L2", 80.0]],
                            "thap_nhat": [["L1", 50.0]]},
                           {"chi_so": "plan_attainment", "khoa": "x", "cao_nhat": [["L_9", 80.0]],
                            "thap_nhat": [["L1", 50.0]]}]}
    for loc in ("vi", "en", "ko", "ko-KR", "fr", None, ""):
        for nd in (None, nd_gia):
            kiem_so.begin()
            kiem_so.ghi_nguon(rows=copy.deepcopy(BANG), nhan_dinh=[nd or _nd(), None])
            n = kiem_so.nguon_payload({"planner_result": {"data": BANG}})
            cau, loai = chan_so.cau_mau(n, "sản lượng", loc, True)
            ten = "%r/%s" % (loc, "that" if nd is None else "gia")
            check("CM %s: cau_mau (%r)" % (ten, cau), loai == "cau_mau")
            check("CM %s: 0 so la" % ten, not _la(cau, n, "sản lượng"))
            check("CM %s: khong nhan noi bo / loi dan LLM (%r)" % (ten, cau), not any(k in cau for k in noi_bo))
            body = cau.split("\n", 1)[1] if "\n" in cau else ""
            if str(loc or "").startswith("ko"):
                check("CM %s: moi dong than tieng Han (%r)" % (ten, body),
                      body and all(re.search(r"[가-힣]", d) for d in body.split("\n")))
            elif loc in ("en", "fr"):
                # BAI56 (luat C24L, yeu cau dieu phoi): locale la ("fr", "ja"...) -> tieng Anh, chi rong / None -> tieng Viet
                check("CM %s: khong tieng Viet" % ten, not re.search(r"[ăâêôơưđáàảãạệịọụ]", cau))
            else:
                check("CM %s: locale la/rong -> tieng Viet (%r)" % (ten, cau[:30]), cau.startswith("Tóm tắt"))
            check("CM %s: dong NaN / khong gop / ten co '_' bi bo" % ten,
                  "nan" not in cau.lower() and "L_9" not in cau)


# ============================================================================ D. qua /analyze
class FakeCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return copy.deepcopy(self.store.get(key))

    async def set(self, key, value, ttl=3600):
        self.store[key] = json.loads(json.dumps(value, ensure_ascii=False))

    async def delete(self, key):
        self.store.pop(key, None)


class Groq:
    plan = None

    @staticmethod
    async def chat_async(payload, timeout):
        msgs = payload.get("messages") or []
        if msgs and "CONG CU:" in str(msgs[0].get("content")):
            return {"choices": [{"message": {"content": json.dumps(Groq.plan)}}]}
        raise RuntimeError("b65-2b-l2: khong goi LLM ngoai chon cong cu")


HOM_NAY = te.today_vn().isoformat()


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


class Planner:
    @staticmethod
    async def execute(request):
        dec = {"entity": "production", "action": "statistic", "group_by": ["line"], "order_by": None,
               "limit": None, "metrics": None, "template_id": "x", "adapter": "oee", "viz": "table",
               "filters": {"factoryCode": "TMS", "from": HOM_NAY, "to": HOM_NAY}}
        rows = copy.deepcopy(BANG)
        return {"data": rows, "count": len(rows), "_execution_plan": dec, "_semantic_plan": None}


class LLMa:
    analysis = BIA


async def fake_intent(query):
    return {"intent": "statistic", "source": "b65-2b-l2"}


async def fake_analysis(**kw):
    # nhu generate_analysis that: chu do LLM tra -> danh dau (o _groq_call)
    kiem_so.danh_dau_llm()
    return LLMa.analysis


async def fake_request(method, url, **kw):
    raise RuntimeError("b65-2b-l2: khong goi MES")


RECORDS = []


async def fake_record(**kw):
    RECORDS.append(kw)


FC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
        "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse,
        "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
        "analysis": synthesis.generate_analysis, "request": mes_gateway.request, "planner": appmod.planner,
        "groq_chat": synthesis._groq_chat}


def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    appmod.context_manager = Ctx()
    history.record_exchange = fake_record
    llm_router.route_llm = lambda *a, **k: "Chào bạn."
    synthesis.generate_analysis = fake_analysis
    synthesis._groq_chat = GiaLLM.chat
    mes_gateway.request = fake_request
    appmod.planner = Planner
    RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete


def restore():
    RC.get, RC.set, RC.delete = REAL["get"], REAL["set"], REAL["delete"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    appmod.intent_parser.parse = REAL["parse"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    synthesis.generate_analysis = REAL["analysis"]
    synthesis._groq_chat = REAL["groq_chat"]
    mes_gateway.request = REAL["request"]
    appmod.planner = REAL["planner"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def _hoi(client, text, sid, tra=None):
    Groq.plan = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}
    GiaLLM.tra = tra
    GiaLLM.goi = []
    FC.store.clear()
    RECORDS.clear()
    BatLog.dong = []
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": sid,
                                                                    "factoryCode": "TMS"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        b = r.json()
    except Exception:  # noqa: BLE001
        b = {}
    logs = [json.loads(m[len("[KiemSo] "):]) for m in BatLog.dong if m.startswith("[KiemSo] {")]
    return r.status_code, b, logs, list(RECORDS), len(GiaLLM.goi)


def _bo_bien(b):
    """Bo truong doi theo moi request (request_id, usage do thoi gian) truoc khi so JSON."""
    b = copy.deepcopy(b)
    b.pop("request_id", None)
    b.pop("usage", None)
    return json.dumps(b, ensure_ascii=False, sort_keys=True)


def _bo_bien_rec(recs):
    out = []
    for r in recs:
        r = dict(r)
        r.pop("started_at", None)
        r.pop("request_id", None)
        p = copy.deepcopy(r.get("payload") or {})
        p.pop("request_id", None)
        p.pop("usage", None)
        r["payload"] = p
        k = dict(r.get("kiem_so") or {})
        k.pop("request_id", None)
        r["kiem_so"] = k
        out.append(json.dumps(r, ensure_ascii=False, sort_keys=True, default=str))
    return out


def phan_d():
    client = TestClient(appmod.app, raise_server_exceptions=False)
    q = "sản lượng hôm nay theo line"
    # ban "truoc L2": chan_so.xu_ly khong lam gi
    goc_xl = chan_so.xu_ly

    async def _khong(*a, **k):
        return None
    chan_so.xu_ly = _khong
    try:
        code0, b0, logs0, recs0, _g = _hoi(client, q, "s_l2", tra=SACH)
    finally:
        chan_so.xu_ly = goc_xl
    check("D goc: 200 + chat_text la cau LLM (%r)" % b0.get("chat_text"), code0 == 200 and bo_khung(b0.get("chat_text")) == BIA)
    for co in (None, "0", "false", "off", "", "rác"):
        _dat_co(co)
        code, b, logs, recs, ngoi = _hoi(client, q, "s_l2", tra=SACH)
        _dat_co(None)
        check("D tat %r: body JSON giong ban truoc L2" % (co,), code == code0 and _bo_bien(b) == _bo_bien(b0))
        check("D tat %r: record_exchange giong (khong co 'chan')" % (co,),
              _bo_bien_rec(recs) == _bo_bien_rec(recs0) and "chan" not in (recs[0].get("kiem_so") or {}))
        check("D tat %r: dong [KiemSo] khong co 'chan', 0 lan goi viet lai" % (co,),
              len(logs) == 1 and "chan" not in logs[0] and ngoi == 0)
    # bat: viet lai sach -> blocks + lich su mang cau moi
    _dat_co("1")
    try:
        code, b, logs, recs, ngoi = _hoi(client, q, "s_l2", tra=SACH)
        blk = json.dumps(b.get("blocks"), ensure_ascii=False)
        check("D bat viet lai: chat_text + blocks = cau moi (%r)" % b.get("chat_text"),
              # B98+B101 (S1 22/10): chan chi thay CAU CHINH; dong khung do ma gan van dung dau
              code == 200 and bo_khung(b.get("chat_text")) == SACH and b.get("chat_text") != SACH
              and SACH in blk and "chênh 23" not in blk)
        check("D bat viet lai: 1 lan goi", ngoi == 1)
        rk = recs[0].get("kiem_so") if recs else {}
        check("D bat viet lai: ban ghi kiem_so co chan viet_lai + so_la 0 tren cau moi (%r)" % rk,
              (rk or {}).get("chan", {}).get("hanh_dong") == "viet_lai" and rk.get("so_la_tong") == 0
              and len(logs) == 1 and logs[0].get("chan", {}).get("hanh_dong") == "viet_lai")
        check("D bat viet lai: lich su luu cau moi", recs and bo_khung(recs[0]["payload"].get("chat_text")) == SACH)
        check("D bat: body khong co kiem_so / chan", '"kiem_so"' not in json.dumps(b) and "chan" not in b)
        # bat: viet lai van sai -> cau mau (app.py ghi nhan dinh cua bang planner) , 0 so la tren nguon that
        code, b, logs, recs, ngoi = _hoi(client, q, "s_l2", tra="Chênh 23 sản phẩm.")
        blk = json.dumps(b.get("blocks"), ensure_ascii=False)
        rk = (recs[0].get("kiem_so") or {}) if recs else {}
        check("D bat van sai: cau mau, khong con 23/65%%, kiem lai 0 so la (%r)" % b.get("chat_text"),
              code == 200 and rk.get("chan", {}).get("hanh_dong") == "cau_mau" and rk.get("so_la_tong") == 0
              and "hênh 23" not in blk and "65%" not in blk
              and json.dumps(b.get("chat_text") or "x", ensure_ascii=False)[1:-1] in blk)
        check("D bat van sai: bang van con (planner_result)", (b.get("planner_result") or {}).get("data") == BANG)
        check("D bat van sai: khong lo token dich vu trong body / log",
              TOKEN_DV not in json.dumps(b, ensure_ascii=False) and TOKEN_DV not in "\n".join(BatLog.dong))
        # bat: cau LLM sach -> giu, khong goi
        LLMa.analysis = SACH
        code, b, logs, recs, ngoi = _hoi(client, q, "s_l2", tra="X 999")
        check("D bat cau sach: giu, 0 goi", bo_khung(b.get("chat_text")) == SACH and ngoi == 0
              and (recs[0].get("kiem_so") or {}).get("chan", {}).get("hanh_dong") == "giu")
    finally:
        LLMa.analysis = BIA
        _dat_co(None)


# ============================================================================ E. dot bien
def _dot_bien(ten, sua, tra_lai, chay):
    global fails, total
    f0, t0 = fails, total
    IM[0] = True
    sua()
    try:
        chay()
    finally:
        tra_lai()
        IM[0] = False
    do = fails - f0
    fails, total = f0, t0
    check("E dot bien '%s' -> test do (%d ca sai)" % (ten, do), do > 0)


def phan_e():
    goc_k = kiem_so.kiem
    dem = [0]

    def _khong_kiem_lai(*a, **k):
        # lan kiem thu 2 trong cung request (kiem lai cau viet lai) luon "sach" = bo buoc kiem lai
        dem[0] += 1
        r = goc_k(*a, **k)
        if dem[0] == 2:
            r = dict(r, so_la=[])
        return r

    def _chay_kiem_lai():
        for tra in ("Sản lượng L1 là 100; chênh 23 sản phẩm.", "L1 100, tăng 12%."):
            dem[0] = 0
            rec, p, ngoi, log, n = _chay(BIA, tra=tra)
            check("E van sai -> cau mau", rec and rec["hanh_dong"] == "cau_mau" and not _la(p["chat_text"], n))

    def _sua1():
        chan_so.kiem_so.kiem = _khong_kiem_lai

    def _tra1():
        chan_so.kiem_so.kiem = goc_k
    _dot_bien("bo kiem lai", _sua1, _tra1, _chay_kiem_lai)

    goc_b = kiem_so.bat_chan

    def _sua2():
        kiem_so.bat_chan = lambda: True

    def _tra2():
        kiem_so.bat_chan = goc_b
    _dot_bien("co tat ma van chan", _sua2, _tra2, phan_c_tat)


def phan_g():
    goc = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app"))
    src = open(os.path.join(goc, "app.py"), encoding="utf-8").read()
    m = re.search(r"^async def analyze\(.*?(?=^@app\.)", src, re.S | re.M)
    than = m.group(0) if m else ""
    i_chan, i_blk = than.find("chan_so.xu_ly("), than.find("build_blocks(payload")
    check("G analyze(): dung 1 lan chan_so.xu_ly, TRUOC build_blocks", than.count("chan_so.xu_ly(") == 1
          and 0 <= i_chan < i_blk and src.count("chan_so.xu_ly(") == 1)
    check("G ban_ghi nhan chan=_chan", "chan=_chan" in than)
    cs = open(os.path.join(goc, "ai", "chan_so.py"), encoding="utf-8").read()
    imps = set(re.findall(r"^\s*(?:from|import)\s+([\w.]+)", cs, re.M))
    la = {i for i in imps if i.split(".")[0] not in sys.stdlib_module_names and not i.startswith("app")
          and i != "__future__"}
    check("G chan_so.py chi stdlib + module Sun (%s)" % la, not la)
    check("G chan_so.py khong goi groq_keys truc tiep (1 lan qua synthesis._groq_chat)",
          "groq_keys" not in cs and cs.count("_groq_chat(") == 1)


logging.disable(logging.NOTSET)
_h = BatLog()
logging.getLogger().addHandler(_h)
logging.getLogger().setLevel(logging.INFO)
install()
try:
    phan_a()
    phan_b()
    phan_c_tat()
    phan_c_bat()
    phan_c_mau()
    phan_d()
    phan_e()
    phan_g()
finally:
    restore()
    logging.getLogger().removeHandler(_h)

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
