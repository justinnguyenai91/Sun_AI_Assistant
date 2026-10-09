# -*- coding: utf-8 -*-
"""B52 — bang do /admin/usage khi tunnel MES production chet: app/mes_tunnel.py + GET /admin/api/mes-tunnel.

Socket that tren 127.0.0.1 cong tam (listen -> song, dong -> chet). Timeout / DNS loi gia lap bang cach thay
asyncio.open_connection (khong goi mang ngoai). Khong Docker, khong MES, khong Groq.
Chay: python tests/test_b52.py (tu thu muc Backend).
"""
import asyncio
import io
import logging
import os
import re
import socket
import sys
import time

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import admin_api, mes_tunnel as mt  # noqa: E402

fails = 0
n = 0


def check(name, cond, extra=""):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)


_ENV = ("MES_FACTORY_BASE_URLS", "MES_TUNNEL_CHECK_S", "ADMIN_API_KEY")
_env_cu = {k: os.environ.get(k) for k in _ENV}


def reset():
    mt._trang_thai.clear()
    mt._cau_hinh.clear()


def nghe():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(8)
    return s, s.getsockname()[1]


def cong_dong():
    # Lay cong tu do roi dong -> connect bi tu choi ngay
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Bat(logging.Handler):
    def __init__(self):
        super().__init__()
        self.dong = []

    def emit(self, r):
        self.dong.append(r.getMessage())


bat = Bat()
logging.getLogger("app.mes_tunnel").addHandler(bat)
logging.getLogger("app.mes_tunnel").setLevel(logging.INFO)


def chay(coro):
    return asyncio.run(coro)


try:
    # ---------------------------------------------------------------- chu ky
    for raw, mong in [(None, 300.0), ("", 300.0), ("abc", 300.0), ("0", 300.0), ("-5", 300.0), ("nan", 300.0),
                      ("inf", 300.0), ("1e400", 300.0), (" 60 ", 60.0), ("0.1", 0.1)]:
        if raw is None:
            os.environ.pop("MES_TUNNEL_CHECK_S", None)
        else:
            os.environ["MES_TUNNEL_CHECK_S"] = raw
        check("chu_ky(%r) = %s" % (raw, mong), mt.chu_ky() == mong, mt.chu_ky())
    os.environ.pop("MES_TUNNEL_CHECK_S", None)

    # ---------------------------------------------------------------- tach URL
    for url, mong in [
        ("http://10.0.0.5:8080/api", ("10.0.0.5", 8080)),
        ("https://mes.vn", ("mes.vn", 443)),
        ("http://mes.vn", ("mes.vn", 80)),
        ("HTTPS://MES.vn:8443", ("mes.vn", 8443)),
        ("  http://u:pw@h.vn:81/x?token=abc  ", ("h.vn", 81)),
        ("http://[::1]:9000", ("::1", 9000)),
        ("", None), ("   ", None), (None, None), (123, None), ("mes.vn:8080", None), ("ftp://h:21", None),
        ("http://", None), ("http://h:abc", None), ("http://h:99999", None), ("http://h:0", None),
        ("http://h​.vn:80", None), ("http://h .vn:80", None), ("http://h\x00:80", None),
    ]:
        check("tach_dich(%r)" % (url,), mt.tach_dich(url) == mong, mt.tach_dich(url))

    # ---------------------------------------------------------------- doc cau hinh
    os.environ.pop("MES_FACTORY_BASE_URLS", None)
    check("env thieu -> {}", mt.doc_cau_hinh() == {})
    check("env thieu -> khong co URL prod", mt.co_url_production() is False)
    for raw in ("{hong", "[1,2]", "null", "\"x\"", ""):
        os.environ["MES_FACTORY_BASE_URLS"] = raw
        check("JSON %r -> {}" % raw, mt.doc_cau_hinh() == {})
    os.environ["MES_FACTORY_BASE_URLS"] = (
        '{"FAC01": "http://test:1", "DJVN1": "http://test:2", "FAC01_CLOUD": "http://t:3", '
        '" tms ": "http://a:10", "FAC01_PROD": "http://a:10", "DJVN": "khong-phai-url"}')
    cfg = mt.doc_cau_hinh()
    check("khoa test bi bo", set(cfg) == {"TMS", "FAC01_PROD", "DJVN"}, cfg)
    check("khoa ' tms ' strip+upper", cfg.get("TMS") == ("a", 10), cfg)
    check("URL hong -> None", "DJVN" in cfg and cfg["DJVN"] is None, cfg)
    os.environ["MES_FACTORY_BASE_URLS"] = '{"FAC01": "http://test:1"}'
    check("chi khoa test -> khong bat", mt.co_url_production() is False)

    # ---------------------------------------------------------------- mo_thu: song / chet / timeout / DNS
    s, p = nghe()
    check("cong dang nghe -> song", chay(mt.mo_thu("127.0.0.1", p, 2.0)) is True)
    s.close()
    check("cong vua dong -> chet", chay(mt.mo_thu("127.0.0.1", p, 2.0)) is False)
    check("cong khong ai nghe -> chet", chay(mt.mo_thu("127.0.0.1", cong_dong(), 2.0)) is False)

    _goc = asyncio.open_connection

    async def _treo(*a, **k):
        await asyncio.sleep(30)

    async def _dns(*a, **k):
        raise socket.gaierror(-2, "Name or service not known")

    async def _la(*a, **k):
        raise RuntimeError("la")

    try:
        asyncio.open_connection = _treo
        t0 = time.monotonic()
        r = chay(mt.mo_thu("127.0.0.1", 1, 0.2))
        check("timeout -> chet", r is False)
        check("timeout khong treo (< 2 s)", time.monotonic() - t0 < 2, time.monotonic() - t0)
        asyncio.open_connection = _dns
        check("DNS loi -> chet", chay(mt.mo_thu("khong-co.invalid", 80, 1.0)) is False)
        asyncio.open_connection = _la
        check("loi la -> chet, khong ném", chay(mt.mo_thu("h", 80, 1.0)) is False)
    finally:
        asyncio.open_connection = _goc

    # ---------------------------------------------------------------- moi host:port mot lan / vong
    s, p = nghe()
    p2 = cong_dong()
    os.environ["MES_FACTORY_BASE_URLS"] = (
        '{"TMS": "http://127.0.0.1:%d/a?token=bimat123", "FAC01_PROD": "http://127.0.0.1:%d/b", '
        '"DJVN": "https://u:matkhau@127.0.0.1:%d", "FAC01": "http://127.0.0.1:%d"}' % (p, p, p2, p))
    dem = []

    async def _dem(host, port, *a, **k):
        dem.append((host, port))
        return await _goc(host, port, *a, **k)

    reset()
    bat.dong.clear()
    try:
        asyncio.open_connection = _dem
        kq = chay(mt.kiem_mot_vong(1.0))
    finally:
        asyncio.open_connection = _goc
    check("2 dich (TMS+FAC01_PROD gop, FAC01 test bo)", sorted(dem) == sorted([("127.0.0.1", p), ("127.0.0.1", p2)]),
          dem)
    check("ket qua vong", kq == {"127.0.0.1:%d" % p: True, "127.0.0.1:%d" % p2: False}, kq)
    check("log lan dau: 2 dong (song + chet)", len(bat.dong) == 2, bat.dong)
    log_txt = " ".join(bat.dong)
    check("log khong token / mat khau / URL", not re.search(r"bimat|matkhau|token|http|/a|/b", log_txt), log_txt)
    check("log co host:port + gio VN", "127.0.0.1:%d" % p2 in log_txt and "gio VN" in log_txt, log_txt)
    tt = mt.tom_tat()
    check("DJVN chet -> do", tt["muc"] == "do", tt)
    check("dong co ten nha may DJVN + 'chết từ'", "DJVN chết từ" in tt["dong"], tt)
    check("dong khong lo host / token / URL", not re.search(r"127\.0|bimat|matkhau|http|token|:%d" % p2, tt["dong"]),
          tt)
    check("dong khong nhac TMS (dang song)", "TMS" not in tt["dong"], tt)

    # Vong 2 cung trang thai -> khong log them
    bat.dong.clear()
    chay(mt.kiem_mot_vong(1.0))
    check("cung trang thai -> khong log", bat.dong == [], bat.dong)
    tu_luc_cu = mt._trang_thai["127.0.0.1:%d" % p2]["tu_luc"]
    check("tu_luc giu nguyen khi van chet", tu_luc_cu is not None)

    # Bat lai cong p2 -> song -> xanh, log 1 dong
    s2 = socket.socket()
    s2.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s2.bind(("127.0.0.1", p2))
    s2.listen(8)
    bat.dong.clear()
    chay(mt.kiem_mot_vong(1.0))
    check("song lai -> 1 dong log SONG", len(bat.dong) == 1 and "SONG" in bat.dong[0], bat.dong)
    check("song lai -> xanh", mt.tom_tat()["muc"] == "xanh", mt.tom_tat())

    # TMS chet (dong s) -> do, dong gop TMS mot lan (TMS + FAC01_PROD cung dich)
    s.close()
    bat.dong.clear()
    chay(mt.kiem_mot_vong(1.0))
    tt = mt.tom_tat()
    check("TMS chet -> do", tt["muc"] == "do", tt)
    check("TMS hien mot lan", tt["dong"].count("TMS") == 1, tt)
    check("doi trang thai TMS -> 1 dong log", len(bat.dong) == 1 and "CHET" in bat.dong[0], bat.dong)
    s2.close()

    # URL hong cho khoa production -> vang (khong do gia, khong im lang)
    os.environ["MES_FACTORY_BASE_URLS"] = '{"TMS": "khong-phai-url"}'
    reset()
    chay(mt.kiem_mot_vong(1.0))
    tt = mt.tom_tat()
    check("URL prod hong -> vang", tt["muc"] == "vang" and "TMS" in tt["dong"], tt)
    check("URL hong -> khong lo URL", "khong-phai-url" not in tt["dong"], tt)

    # Chua kiem / khong cau hinh -> vang
    reset()
    check("chua kiem -> vang", mt.tom_tat()["muc"] == "vang")

    # Dich bo khoi cau hinh -> trang thai cu bi xoa
    mt._trang_thai["1.2.3.4:5"] = {"song": False, "tu_luc": None, "kiem_cuoi": None}
    os.environ["MES_FACTORY_BASE_URLS"] = "{}"
    chay(mt.kiem_mot_vong(1.0))
    check("dich cu bi bo khi het cau hinh", "1.2.3.4:5" not in mt._trang_thai, mt._trang_thai)

    # ---------------------------------------------------------------- khong chan event loop
    async def _do_tre():
        s3, p3 = nghe()
        os.environ["MES_FACTORY_BASE_URLS"] = '{"TMS": "http://127.0.0.1:%d", "DJVN": "http://127.0.0.1:%d"}' % (
            p3, cong_dong())
        nhip = []
        dung = asyncio.Event()

        async def tim():
            while not dung.is_set():
                t = time.monotonic()
                await asyncio.sleep(0.02)
                nhip.append(time.monotonic() - t)

        tk = asyncio.create_task(tim())
        await mt.kiem_mot_vong(1.0)
        dung.set()
        await tk
        s3.close()
        return max(nhip) if nhip else 0

    reset()
    tre = chay(_do_tre())
    check("vong kiem khong chan event loop > 0,5 s", tre < 0.5, tre)

    # ---------------------------------------------------------------- task nen bat/tat
    async def _sb():
        return mt.start_background()

    os.environ["MES_FACTORY_BASE_URLS"] = '{"FAC01": "http://127.0.0.1:1"}'
    check("chi khoa test -> start_background False", chay(_sb()) is False)
    os.environ.pop("MES_FACTORY_BASE_URLS", None)
    check("env thieu -> start_background False", chay(_sb()) is False)

    async def _vong_doi():
        s4, p4 = nghe()
        os.environ["MES_FACTORY_BASE_URLS"] = '{"TMS": "http://127.0.0.1:%d"}' % p4
        os.environ["MES_TUNNEL_CHECK_S"] = "0.1"
        ok = mt.start_background()
        await asyncio.sleep(0.15)
        song1 = mt.tom_tat()["muc"]
        s4.close()
        await asyncio.sleep(0.35)  # >= 2 chu ky -> da thay chet
        chet = mt.tom_tat()["muc"]
        t0 = time.monotonic()
        await mt.stop_background()
        return ok, song1, chet, time.monotonic() - t0, mt._task

    reset()
    ok, song1, chet, t_tat, task = chay(asyncio.wait_for(_vong_doi(), 10))
    check("co URL prod -> bat task", ok is True)
    check("task nen: song -> xanh", song1 == "xanh", song1)
    check("task nen: dong cong -> do trong vai chu ky", chet == "do", chet)
    check("tat task khong treo (< 1 s)", t_tat < 1, t_tat)
    check("tat xong _task = None", task is None)
    os.environ.pop("MES_TUNNEL_CHECK_S", None)

    # Lifespan app.py goi start/stop trong try (khong import ca app nang — kiem tinh)
    src = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
    m = re.search(r"async def lifespan\(.*?\n\n\n", src, re.S)
    body = m.group(0) if m else ""
    check("lifespan bat mes_tunnel.start_background trong try",
          re.search(r"try:\s*\n\s*from app import mes_tunnel\s*\n\s*mes_tunnel\.start_background\(\)", body) is not None)
    check("lifespan tat mes_tunnel.stop_background trong try",
          re.search(r"try:\s*\n\s*from app import mes_tunnel\s*\n\s*await mes_tunnel\.stop_background\(\)", body)
          is not None)

    # ---------------------------------------------------------------- endpoint
    KEY = "khoa-thu-b52"
    app = FastAPI()
    app.include_router(admin_api.router)
    client = TestClient(app, raise_server_exceptions=False)
    os.environ.pop("ADMIN_API_KEY", None)
    check("chua cau hinh ADMIN_API_KEY -> 503", client.get("/admin/api/mes-tunnel").status_code == 503)
    os.environ["ADMIN_API_KEY"] = KEY
    check("thieu key -> 403", client.get("/admin/api/mes-tunnel").status_code == 403)
    check("sai key -> 403", client.get("/admin/api/mes-tunnel", headers={"X-Admin-Key": "sai"}).status_code == 403)
    reset()
    mt._cau_hinh.update({"DJVN": "10.9.8.7:8443"})
    mt._trang_thai["10.9.8.7:8443"] = {"song": False, "tu_luc": mt.datetime(2026, 10, 10, 7, 5, tzinfo=mt.VN),
                                       "kiem_cuoi": None}
    r = client.get("/admin/api/mes-tunnel", headers={"X-Admin-Key": KEY})
    d = r.json() if r.status_code == 200 else {}
    check("key dung -> 200", r.status_code == 200, r.status_code)
    check("tra dung 2 khoa muc/dong", set(d) == {"muc", "dong"}, d)
    check("do + 'DJVN chết từ 07:05'", d.get("muc") == "do" and "DJVN chết từ 07:05" in d.get("dong", ""), d)
    check("endpoint khong lo host", "10.9.8.7" not in r.text and "8443" not in r.text, r.text)
    r = client.get("/admin/api/mes-tunnel", headers={"Authorization": "Bearer " + KEY})
    check("Bearer key -> 200", r.status_code == 200)

    # ---------------------------------------------------------------- HTML
    html = open(os.path.join(BACKEND, "app", "static", "usage_report.html"), encoding="utf-8").read()
    check("HTML co div tunnelBanner", 'id="tunnelBanner"' in html)
    m = re.search(r"async function loadTunnel\(\)\s*\{.*?\n  \}\n", html, re.S)
    fn = m.group(0) if m else ""
    check("co ham loadTunnel", bool(fn))
    check("loadTunnel dung textContent", "textContent" in fn)
    check("loadTunnel khong innerHTML / insertAdjacentHTML / outerHTML",
          fn and not re.search(r"innerHTML|outerHTML|insertAdjacentHTML", fn))
    check("loadTunnel goi /admin/api/mes-tunnel", "/admin/api/mes-tunnel" in fn)
    check("loadTunnel duoc goi khi tai trang", html.count("loadTunnel();") >= 2)
finally:
    for k, v in _env_cu.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

print("DAT — 0 loi (%d ca)" % n if fails == 0 else "HONG — %d loi / %d ca" % (fails, n))
sys.exit(1 if fails else 0)
