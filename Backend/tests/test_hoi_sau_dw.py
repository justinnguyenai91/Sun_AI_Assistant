# -*- coding: utf-8 -*-
"""B11b1 — dw_reader.hoi_sau: cau noi thread (phan_tich chay trong thread, fetch chay tren vong lap chinh, chung mot
ket noi), chi nhan SQL do hoi_sau sinh, line_code ra 0 / 2 nut -> DwLineKhongRo kem danh sach, qua gio -> DwUnavailable,
huy giua chung -> tra luot semaphore + dong ket noi, dau vao sai -> khong mo ket noi.

Chay:  python tests/test_hoi_sau_dw.py   (tu thu muc Backend). asyncpg.connect gia; khong DB / Groq / MES.
"""
import asyncio
import datetime as dt
import io
import os
import sys
import threading
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import dw_reader  # noqa: E402
from app.dw import hoi_sau as hs  # noqa: E402

D = dt.date
K0, K1 = D(2026, 6, 1), D(2026, 6, 7)
fails = 0
n = 0
MAIN = threading.main_thread()


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


class Kho:
    def __init__(self, line_ids=(41,), delay=None, fetch_exc=None):
        self.line_ids, self.delay, self.fetch_exc = list(line_ids), dict(delay or {}), fetch_exc
        self.connects = self.closed = self.terminated = 0
        self.sqls = []
        self.fetch_threads = set()
        self.dang_cho = None  # asyncio.Event, tao trong vong lap cua ca huy

    async def connect(self, dsn, **kw):
        self.connects += 1
        return Conn(self)


class Conn:
    def __init__(self, kho):
        self.kho = kho

    async def fetch(self, sql, *args):
        k = self.kho
        k.sqls.append((sql, args))
        k.fetch_threads.add(threading.current_thread())
        if k.fetch_exc is not None:
            raise k.fetch_exc
        loai = ("line" if sql == hs.sql_line_nut() else "cham" if sql.startswith("WITH den") else
                "lich" if "generate_series" in sql else "model" if "n.node_type = 'material' AND n.code" in sql else
                "bang" if sql.startswith("WITH wk1") else "?")
        if loai in k.delay:
            if k.dang_cho is not None:
                k.dang_cho.set()
            await asyncio.sleep(k.delay[loai])
        if loai == "line":
            return [(i,) for i in k.line_ids]
        if loai == "cham":
            return [("mau", None, None, True, 100, 7, 100), ("mau", None, None, False, 400, 28, 400),
                    ("tu", "symptom", "S1", True, 5, 2, None), ("tu", "part_material", "P1", True, 3, 1, None)]
        if loai == "model":
            return [(400,)]
        if loai == "bang":
            return [("symptom", 300, "S1", True, "loi_hien_tuong", "work_station", 200, 2, None, None, 12)]
        return []

    async def close(self):
        self.kho.closed += 1

    def terminate(self):
        self.kho.terminated += 1


REAL_CONNECT = dw_reader.asyncpg.connect
REAL_PHAN_TICH = hs.phan_tich
GOC = {k: getattr(dw_reader, k) for k in ("COMMAND_TIMEOUT_S", "HOI_SAU_CHO_THREAD_S")}
ENV = ("DW_READ_DSN", "DW_READER_PASSWORD", "DW_READ_TIMEOUT_S")


def dat(kho):
    dw_reader.asyncpg.connect = kho.connect
    dw_reader._sem = None


def sem_value():
    return None if dw_reader._sem is None else dw_reader._sem[1]._value


def goi(*a, **kw):
    """asyncio.run(hoi_sau(...)) -> (ket qua | ngoai le, gia tri semaphore sau khi xong)."""
    async def _go():
        try:
            r = await dw_reader.hoi_sau(*a, **kw)
        except BaseException as e:  # noqa: BLE001
            r = e
        return r, sem_value()
    return asyncio.run(_go())


def main():
    saved = {k: os.environ.get(k) for k in ENV}
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    os.environ["DW_READER_PASSWORD"] = "pw-bi-mat-B11b"
    os.environ.pop("DW_READ_TIMEOUT_S", None)
    try:
        cases()
        cases_tester()
    finally:
        dw_reader.asyncpg.connect = REAL_CONNECT
        hs.phan_tich = REAL_PHAN_TICH
        for k, v in GOC.items():
            setattr(dw_reader, k, v)
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        dw_reader._sem = None


def cases():
    full = dw_reader.DW_MAX_CONCURRENT

    # ---------------------------------------------------------------- 1. cau noi thread, mot ket noi
    kho = Kho(line_ids=[41])
    dat(kho)
    luong = []

    def boc(*a):
        luong.append(threading.current_thread())
        return REAL_PHAN_TICH(*a)
    hs.phan_tich = boc
    r, sv = goi("DJVN1", "loi", "L41", "M1", K0, K1)
    ok = isinstance(r, dict)
    check("1 ket qua dict: %r" % (r if not ok else "",), ok)
    if ok:
        check("line_id = id nut line tu kg_node (41), line_code giu", r["line_id"] == 41 and r["line_code"] == "L41")
        check("hai bang loi: S1 / P1", [x["ma"] for x in r["nghi_pham"]] == ["S1"]
              and [x["ma"] for x in r["nghi_pham_linh_kien"]] == ["P1"])
        check("bang chung qua cau noi: S1 id 300 toi", r["nghi_pham"][0]["id"] == [300]
              and r["walk"]["so_nut"] == 12 and r["walk"]["nut_dau"] == ["line:41", "material:400"])
    check("phan_tich chay trong thread khac vong lap", len(luong) == 1 and luong[0] is not MAIN)
    check("moi fetch chay tren thread vong lap (main)", kho.fetch_threads == {MAIN})
    check("mot ket noi, dong mot lan, tra luot: connects %d closed %d sem %s" % (kho.connects, kho.closed, sv),
          kho.connects == 1 and kho.closed == 1 and sv == full)
    check("5 cau: line, cham, lich, model, bang", len(kho.sqls) == 5 and kho.sqls[0][0] == hs.sql_line_nut()
          and kho.sqls[0][1] == ("DJVN1", "L41"))
    check("tham so cham diem dung line_id tu kg_node", kho.sqls[1][1][:3] == ("DJVN1", 41, "M1"))
    hs.phan_tich = REAL_PHAN_TICH
    # dung: mot bang
    kho = Kho()
    dat(kho)
    r, sv = goi("FAC01", "dung", "L41", None, K0, K1)
    check("dung: dict, khong bang linh kien", isinstance(r, dict) and "nghi_pham_linh_kien" not in r and sv == full)

    # ---------------------------------------------------------------- 2. SQL la bi tu choi
    hop_le = hs.sql_bang_chung("FAC01", [("line", 41)], K0, K1)
    la = ["SELECT * FROM core.kg_edge", "SELECT 1", hs.sql_lich() + "; DROP TABLE core.kg_node",
          hop_le + ";", hop_le.replace("LIMIT 3", "LIMIT 300000"), hop_le[:-5],
          "WITH wk1 AS (SELECT k FROM ((WITH RECURSIVE w(t, i, d) AS (SELECT 1)) SELECT * FROM core.dim_material",
          hs.sql_cham_diem("loi").replace("MANUAL", "AUTO"), hs.sql_line_nut(), "", None, b"SELECT 1"]
    for s in la:
        kho = Kho()
        dat(kho)

        def gia(f, c, lid, m, d0, d1, run, s=s):
            return run(s, [f])
        hs.phan_tich = gia
        r, sv = goi("FAC01", "loi", "L41", None, K0, K1)
        check("SQL la %r -> DwUnavailable, khong fetch, tra luot" % (str(s)[:50],),
              isinstance(r, dw_reader.DwUnavailable) and "hoi_sau sinh" in str(r) and len(kho.sqls) == 1
              and sv == full and kho.closed == 1)
    hs.phan_tich = REAL_PHAN_TICH
    check("bo loc nhan cau bang chung that (nut / ngay khac)",
          dw_reader._sql_hoi_sau_ok(hs.sql_bang_chung("DJVN1", [("line", 7), ("material", 9), ("material", 10)],
                                                      D(2025, 1, 1), D(2025, 12, 31))))
    check("bo loc nhan 4 cau hang so", all(dw_reader._sql_hoi_sau_ok(s) for s in (
        hs.sql_cham_diem("loi"), hs.sql_cham_diem("dung"), hs.sql_lich(), hs.sql_model_nut())))
    check("tien to bang chung khop cau that", hop_le.startswith(dw_reader.HOI_SAU_BANG_CHUNG_DAU))

    # ---------------------------------------------------------------- 3. line 0 / 2 id
    for ids in ([], [61, 60], [5, 5, 6]):
        kho = Kho(line_ids=ids)
        dat(kho)
        r, sv = goi("FAC01", "loi", "LX", None, K0, K1)
        uniq = sorted(set(ids))
        check("line %s -> DwLineKhongRo kem danh sach %s: %r" % (ids, uniq, r),
              isinstance(r, dw_reader.DwLineKhongRo) and isinstance(r, dw_reader.DwUnavailable)
              and r.ids == uniq and str(uniq) in str(r) and "'LX'" in str(r))
        check("line %s -> chi 1 cau, khong cham diem, tra luot, dong" % (ids,),
              len(kho.sqls) == 1 and sv == full and kho.closed == 1)
    kho = Kho(line_ids=[5, 5])
    dat(kho)
    r, _sv = goi("FAC01", "loi", "LX", None, K0, K1)
    check("hai dong cung id -> 1 id, chay tiep", isinstance(r, dict) and r["line_id"] == 5)
    # NBSP / khoang trang / chu thuong: giu nguyen, chi qua $2 (khop dung ma kg_node hay khong la viec cua kho)
    for lc in ("\xa0L41", " L41 ", "l41", "L41'; DROP TABLE core.kg_node; --"):
        kho = Kho()
        dat(kho)
        r, _sv = goi("FAC01", "loi", lc, None, K0, K1)
        check("line_code %r giu nguyen qua $2" % (lc,), isinstance(r, dict) and kho.sqls[0][1] == ("FAC01", lc)
              and lc not in kho.sqls[0][0])

    # ---------------------------------------------------------------- 4. qua gio -> DwUnavailable
    dw_reader.COMMAND_TIMEOUT_S = 0.2  # wait_for moi cau = 1.2 s
    for loai in ("line", "cham", "bang"):
        kho = Kho(delay={loai: 3})
        dat(kho)
        t0 = time.monotonic()
        r, sv = goi("FAC01", "loi", "L41", None, K0, K1)
        check("cau %s treo -> DwUnavailable qua thoi gian sau ~1.2 s (%.1f s): %r" % (loai, time.monotonic() - t0, r),
              isinstance(r, dw_reader.DwUnavailable) and "qua thoi gian" in str(r) and time.monotonic() - t0 < 2.5)
        check("cau %s treo -> tra luot, dong ket noi" % loai, sv == full and kho.closed + kho.terminated == 1)
    # Luoi an toan: thread cho qua HOI_SAU_CHO_THREAD_S (truoc wait_for) -> van DwUnavailable
    dw_reader.COMMAND_TIMEOUT_S = 5
    dw_reader.HOI_SAU_CHO_THREAD_S = 0.3
    kho = Kho(delay={"cham": 2})
    dat(kho)
    t0 = time.monotonic()
    r, sv = goi("FAC01", "loi", "L41", None, K0, K1)
    check("thread cho qua han -> DwUnavailable qua thoi gian (%.1f s): %r" % (time.monotonic() - t0, r),
          isinstance(r, dw_reader.DwUnavailable) and "qua thoi gian" in str(r) and time.monotonic() - t0 < 1.5
          and sv == full)
    for k, v in GOC.items():
        setattr(dw_reader, k, v)

    # ---------------------------------------------------------------- 5. huy giua chung -> tra luot
    kho = Kho(delay={"cham": 30})
    dat(kho)
    thread_loi = []

    def boc2(*a):
        try:
            return REAL_PHAN_TICH(*a)
        except BaseException as e:  # noqa: BLE001
            thread_loi.append(e)
            raise

    hs.phan_tich = boc2

    async def huy():
        kho.dang_cho = asyncio.Event()
        task = asyncio.ensure_future(dw_reader.hoi_sau("FAC01", "loi", "L41", None, K0, K1))
        await asyncio.wait_for(kho.dang_cho.wait(), 5)
        giua = sem_value()
        task.cancel()
        try:
            await task
            kq = "khong huy"
        except asyncio.CancelledError:
            kq = "huy"
        # Thread phai thoat ngay khi bi huy (cau dang cho bi huy theo), khi vong lap VAN CHAY — khong cho het 30 s hay
        # toi luc asyncio.run dong vong lap (luc do task fetch moi bi huy hang loat, che mat loi)
        t0 = time.monotonic()
        while not thread_loi and time.monotonic() - t0 < 3:
            await asyncio.sleep(0.02)
        return kq, giua, sem_value(), (time.monotonic() - t0) if thread_loi else None

    kq, giua, sau, thoat = asyncio.run(huy())
    check("huy: task bi huy (%s), luot giua %s -> sau %s" % (kq, giua, sau),
          kq == "huy" and giua == full - 1 and sau == full)
    check("huy: ket noi dong / terminate", kho.closed + kho.terminated == 1)
    check("huy: thread thoat trong 1 s sau huy (%s s, loi %s)" % (thoat, [type(e).__name__ for e in thread_loi]),
          len(thread_loi) == 1 and thoat is not None and thoat < 1.0)
    check("huy: khong cau nao sau cau dang treo", [s[:9] for s, _a in kho.sqls] == [hs.sql_line_nut()[:9], "WITH den "])

    # ---------------------------------------------------------------- 5b. B11b1v3: ep dung ke "kiem dong -> gui cau"
    # Thread da qua kiem dong, dung ngay truoc run_coroutine_threadsafe; luc do huy task (vong lap dong ket noi) roi moi
    # tha thread. Ma cu (kiem dong ngoai khoa, gui cau roi moi ghi vao cho): cau van duoc gui tren ket noi da dong,
    # khong ai huy -> thread treo voi cau 30 s. Ma moi giu khoa suot "kiem + gui + ghi": vong lap dung o `with khoa`
    # cho thread (vao khong bao gio duoc tha boi vong lap -> Event 2 s tu mo, khong khoa chet), roi huy cau truoc khi no
    # kip chay. Nguong 1 s / 3 s giu nhu ca 5.
    kho = Kho(delay={"cham": 30, "bang": 30, "lich": 30, "model": 30})
    dat(kho)
    del thread_loi[:]
    vao, di = threading.Event(), threading.Event()
    real_rct = asyncio.run_coroutine_threadsafe

    def rct(coro, lp):
        if threading.current_thread() is not MAIN and not vao.is_set():
            vao.set()
            di.wait(2)
        return real_rct(coro, lp)

    async def huy_ke():
        task = asyncio.ensure_future(dw_reader.hoi_sau("FAC01", "loi", "L41", None, K0, K1))
        t0 = time.monotonic()
        while not vao.is_set() and time.monotonic() - t0 < 5:
            await asyncio.sleep(0.01)
        task.cancel()
        try:
            await task
            kq = "khong huy"
        except asyncio.CancelledError:
            kq = "huy"
        dong_luc = kho.closed + kho.terminated
        di.set()
        t0 = time.monotonic()
        while not thread_loi and time.monotonic() - t0 < 3:
            await asyncio.sleep(0.02)
        # cho them mot nhip de cau lot (neu co) kip vao kho.sqls
        await asyncio.sleep(0.1)
        return kq, dong_luc, sem_value(), (time.monotonic() - t0) if thread_loi else None

    hs.phan_tich = boc2
    asyncio.run_coroutine_threadsafe = rct
    try:
        kq, dong_luc, sau, thoat = asyncio.run(huy_ke())
    finally:
        asyncio.run_coroutine_threadsafe = real_rct
        hs.phan_tich = REAL_PHAN_TICH
    check("5b ke: thread da dung truoc khi gui cau", vao.is_set())
    check("5b ke: task bi huy (%s), dong ket noi %s, luot %s" % (kq, dong_luc, sau),
          kq == "huy" and dong_luc == 1 and sau == full)
    check("5b ke: khong cau nao gui sau khi huy %s" % [s[:9] for s, _a in kho.sqls],
          [s[:9] for s, _a in kho.sqls] == [hs.sql_line_nut()[:9]])
    check("5b ke: thread thoat trong 1 s sau khi tha (%s s, loi %s)" % (thoat, [type(e).__name__ for e in thread_loi]),
          len(thread_loi) == 1 and thoat is not None and thoat < 1.0)
    hs.phan_tich = REAL_PHAN_TICH
    # sau huy van goi duoc DW_MAX_CONCURRENT + 1 lan song song (khong ro luot)
    kho = Kho()
    dat(kho)

    async def nhieu():
        rs = await asyncio.gather(*[dw_reader.hoi_sau("FAC01", "loi", "L41", None, K0, K1)
                                    for _ in range(full + 1)], return_exceptions=True)
        return rs, sem_value()
    rs, sv = asyncio.run(nhieu())
    check("song song %d cau: deu xong, luot day %s" % (full + 1, sv), all(isinstance(x, dict) for x in rs) and sv == full)

    # ---------------------------------------------------------------- 6. dau vao sai -> khong mo ket noi
    bad = [("TMS", "loi", "L41", None, K0, K1), ("FAC01", "oee", "L41", None, K0, K1),
           ("FAC01", "loi", "L41", "M\ud800", K0, K1), ("FAC01", "loi", "L41", "M\n", K0, K1),
           ("FAC01", "loi", "", None, K0, K1), ("FAC01", "loi", None, None, K0, K1), ("FAC01", "loi", 41, None, K0, K1),
           ("FAC01", "loi", "L\x00", None, K0, K1), ("FAC01", "loi", "L\udc00", None, K0, K1),
           ("FAC01", "loi", "L" * 101, None, K0, K1), ("FAC01", "loi", "L41", None, None, K1),
           ("FAC01", "loi", "L41", None, K1, K0)]
    for b in bad:
        kho = Kho()
        dat(kho)
        r, _sv = goi(*b)
        check("dau vao sai %r -> DwUnavailable, khong ket noi" % (b[:4],),
              isinstance(r, dw_reader.DwUnavailable) and kho.connects == 0)

    # ---------------------------------------------------------------- 7. loi driver -> DwUnavailable da che mat khau
    kho = Kho(fetch_exc=RuntimeError("auth that bai pw-bi-mat-B11b postgresql://u:pw-bi-mat-B11b@h/db"))
    dat(kho)
    r, sv = goi("FAC01", "loi", "L41", None, K0, K1)
    check("loi driver -> DwUnavailable, khong lo mat khau: %r" % (r,),
          isinstance(r, dw_reader.DwUnavailable) and "pw-bi-mat" not in str(r) and sv == full)
    os.environ["DW_READ_DSN"] = ""
    kho = Kho()
    dat(kho)
    r, _sv = goi("FAC01", "loi", "L41", None, K0, K1)
    check("DSN rong -> DwUnavailable", isinstance(r, dw_reader.DwUnavailable) and kho.connects == 0)
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"

    # ---------------------------------------------------------------- 8. _run cu van dung (doi sang _ket_noi)
    kho = Kho()
    dat(kho)
    snap = asyncio.run(dw_reader.snapshot_date("FAC01"))
    check("_run cu: snapshot_date qua _ket_noi, dong ket noi", kho.connects == 1 and kho.closed == 1 and snap is None)


def cases_tester():
    """B11b1 tester (05/10): ca co tinh lam hong ngoai bo cua coder."""
    full = dw_reader.DW_MAX_CONCURRENT

    # T1. sun_core 05/10 (sun_reader, chi doc): DJVN1 line FC01 co 2 nut kg_node — 45 DELETED (0 dong facts) / 50 RUNNING
    # (153 dong loi, san luong toi 28/09); FAC01 SL01: 6 DELETED / 7 HIDDEN. Ca 13 nut line DELETED deu 0 dong facts.
    # Khong loc DELETED -> hoi sau line FC01 luon bi tu choi (DwLineKhongRo [45, 50]). Luat ca-bien muc 4: chon ban song.
    q = hs.sql_line_nut()
    check("T1 sql_line_nut bo nut DELETED (DJVN1 FC01: 45 DELETED / 50 RUNNING): %s" % q, "DELETED" in q)

    # T2. dau vao sai -> DwUnavailable, 0 ket noi, luot nguyen
    sai = [("djvn1", "loi", "L41", None, K0, K1), ("DJVN", "loi", "L41", None, K0, K1),
           (None, "loi", "L41", None, K0, K1), ("FAC01", "LOI", "L41", None, K0, K1),
           ("FAC01", None, "L41", None, K0, K1), ("FAC01", "loi", "L41", None, K1, K0),
           ("FAC01", "loi", "L41", "\ud800", K0, K1), ("FAC01", "loi", "\ud800", None, K0, K1),
           ("FAC01", "loi", "L" * 101, None, K0, K1), ("FAC01", "loi", None, None, K0, K1),
           ("FAC01", "loi", 41, None, K0, K1), ("FAC01", "loi", "L41", None, D(2025, 1, 1), D(2026, 1, 3)),
           ("FAC01", "loi", "L41", None, "2026-06-01", K1), ("FAC01", "loi", "L\x00", None, K0, K1)]
    for a in sai:
        kho = Kho()
        dat(kho)
        r, sv = goi(*a)
        check("T2 dau vao sai %r -> DwUnavailable, 0 ket noi: %r" % (a[:4], r),
              isinstance(r, dw_reader.DwUnavailable) and kho.connects == 0 and sv in (None, full))

    # T3. ky 31/12 -> 01/01 (qua nam), DJVN1 dung: tham so ngay dung, nen 28 ngay truoc, khong bang linh kien
    kho = Kho(line_ids=[50])
    dat(kho)
    r, sv = goi("DJVN1", "dung", "FC01", None, D(2025, 12, 31), D(2026, 1, 1))
    ok = isinstance(r, dict)
    check("T3 qua nam: dict %r" % (r if not ok else "",), ok and sv == full)
    if ok:
        check("T3 nen = [03/12/2025, 30/12/2025]", r["nen"] == [D(2025, 12, 3), D(2025, 12, 30)])
        check("T3 dung: khong khoa linh kien, line_code giu", "nghi_pham_linh_kien" not in r and r["line_code"] == "FC01")
        check("T3 moi cau sau line_nut mang factory DJVN1 o $1",
              all(a[0] == "DJVN1" for sq, a in kho.sqls[1:] if a))
        check("T3 bang chung (neu co) qua loc", all(dw_reader._sql_hoi_sau_ok(sq) for sq, _a in kho.sqls[1:]))

    # T4. phan_tich nem loi bat ky (ValueError / HoiSauError / KeyError) -> DwUnavailable, dong ket noi, tra luot
    for exc in (ValueError("hong"), hs.HoiSauError("du lieu la"), KeyError("x")):
        def no(*_a, _e=exc):
            raise _e
        hs.phan_tich = no
        kho = Kho()
        dat(kho)
        r, sv = goi("FAC01", "loi", "L41", None, K0, K1)
        check("T4 phan_tich nem %s -> DwUnavailable, dong, tra luot: %r" % (type(exc).__name__, r),
              isinstance(r, dw_reader.DwUnavailable) and kho.closed == 1 and sv == full)
    hs.phan_tich = REAL_PHAN_TICH

    # T5. kg_node tra node_id la (None / chuoi) -> DwUnavailable, khong treo, tra luot
    for ids in ([None], ["abc"]):
        kho = Kho(line_ids=ids)
        dat(kho)
        r, sv = goi("FAC01", "loi", "L41", None, K0, K1)
        check("T5 node_id hong %r -> DwUnavailable: %r" % (ids, r),
              isinstance(r, dw_reader.DwUnavailable) and kho.closed == 1 and sv == full)

    # T6. line_code zero-width / chi khoang trang: giu nguyen qua $2, 0 nut -> DwLineKhongRo [] (khong doan)
    for lc in ("\u200bL41", " ", "\ufeff"):
        kho = Kho(line_ids=[])
        dat(kho)
        r, sv = goi("FAC01", "loi", lc, None, K0, K1)
        check("T6 line_code %r -> DwLineKhongRo [] va $2 giu nguyen" % lc,
              isinstance(r, dw_reader.DwLineKhongRo) and r.ids == [] and kho.sqls[0][1] == ("FAC01", lc)
              and sv == full)

    # T7. hai hoi_sau song song tren hai ket noi rieng: khong lan ket qua / tham so
    kho = Kho(line_ids=[41])
    dat(kho)

    async def _hai():
        return await asyncio.gather(dw_reader.hoi_sau("FAC01", "loi", "A1", None, K0, K1),
                                    dw_reader.hoi_sau("FAC01", "dung", "B2", None, K0, K1))
    ra = asyncio.run(_hai())
    check("T7 song song: hai dict dung chi_so / line_code, 2 ket noi dong",
          [x["chi_so"] for x in ra] == ["loi", "dung"] and [x["line_code"] for x in ra] == ["A1", "B2"]
          and kho.connects == 2 and kho.closed == 2)


def that():
    """B11b2: ca sun_core THAT (chi doc, sun_reader). DSN lay tu DW_READ_DSN_THAT (+ DW_READER_PASSWORD_THAT neu co);
    khong co bien hoac khong noi duoc -> BO QUA (khong tinh la loi). DJVN1 line FC01, 7 ngay truoc ban sao."""
    import math
    dsn = (os.environ.get("DW_READ_DSN_THAT") or "").strip()
    if not dsn:
        print("BO QUA ca sun_core that: khong co bien DW_READ_DSN_THAT")
        return
    saved = {k: os.environ.get(k) for k in ENV}
    os.environ["DW_READ_DSN"] = dsn
    os.environ["DW_READ_TIMEOUT_S"] = "30"
    pw = os.environ.get("DW_READER_PASSWORD_THAT")
    if pw:
        os.environ["DW_READER_PASSWORD"] = pw
    else:
        os.environ.pop("DW_READER_PASSWORD", None)
    dw_reader.asyncpg.connect = REAL_CONNECT
    dw_reader._sem = None
    try:
        try:
            snap = asyncio.run(dw_reader.snapshot_date("DJVN1"))
        except dw_reader.DwUnavailable as e:
            print("BO QUA ca sun_core that: khong noi duoc kho (%s)" % type(e).__name__)
            return
        if snap is None:
            print("BO QUA ca sun_core that: DJVN1 chua co ngay ban sao")
            return
        d1 = snap - dt.timedelta(days=1)
        d0 = d1 - dt.timedelta(days=6)
        try:
            out = asyncio.run(dw_reader.hoi_sau("DJVN1", "loi", "FC01", None, d0, d1))
        except dw_reader.DwUnavailable as e:
            check("that: hoi_sau DJVN1 FC01 %s..%s khong loi (%s)" % (d0, d1, type(e).__name__), False)
            return
        check("that: line FC01 -> nut 50 (%s)" % out.get("line_id"), out.get("line_id") == 50)
        check("that: co nghi pham (%d)" % len(out.get("nghi_pham") or []), bool(out.get("nghi_pham")))
        so = []
        for x in (out.get("nghi_pham") or []) + (out.get("nghi_pham_linh_kien") or []):
            so += [x.get(k) for k in ("so_ky", "so_nen", "ty_le_ky", "ty_le_nen", "chenh_lech", "he_so")]
        check("that: moi so huu han hoac None", all(v is None or (isinstance(v, (int, float)) and math.isfinite(v))
                                                   for v in so))
        print("ca sun_core that: ban sao %s, ky %s..%s, %d nghi pham" % (snap, d0, d1, len(out.get("nghi_pham"))))
    finally:
        dw_reader._sem = None
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


if __name__ == "__main__":
    main()
    that()
    print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, n))
    sys.exit(1 if fails else 0)
