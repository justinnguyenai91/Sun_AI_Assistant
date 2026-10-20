# -*- coding: utf-8 -*-
"""B52 tester — ca co tinh lam hong: event loop, lifespan, khoa test, URL la, endpoint, ro ri, XSS, chi TCP.
Khong MES, khong Groq, khong Docker. Socket 127.0.0.1 cong tam. Khong xoa file.
Chay: python tests/test_b52_tester.py (tu thu muc Backend).
"""
import asyncio
import inspect
import io
import json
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
_open_cu = asyncio.open_connection

TOKEN = "SECRETTOKEN123"


def reset():
    mt._trang_thai.clear()
    mt._cau_hinh.clear()


def cfg(d):
    os.environ["MES_FACTORY_BASE_URLS"] = json.dumps(d)


class Bat(logging.Handler):
    def __init__(self):
        super().__init__()
        self.dong = []

    def emit(self, r):
        self.dong.append(r.getMessage())


bat = Bat()
lg = logging.getLogger("app.mes_tunnel")
lg.addHandler(bat)
lg.setLevel(logging.DEBUG)


def chay(c):
    return asyncio.run(c)


try:
    # ---- 1. vong kiem khong chan event loop: 20 khoa/dich treo, do do tre cua tick 50 ms
    async def treo(*a, **k):
        await asyncio.sleep(3600)

    async def ca_loop_khong_chan():
        asyncio.open_connection = treo
        cfg({"TMS": "http://10.9.9.1:80", "DJVN": "http://10.9.9.2:80", "FAC01_PROD": "http://10.9.9.3:80",
             "DJVN1_PROD": "http://10.9.9.4:80"})
        reset()
        tre = []

        async def nhip():
            t = time.monotonic()
            for _ in range(10):
                await asyncio.sleep(0.05)
                now = time.monotonic()
                tre.append(now - t - 0.05)
                t = now

        t0 = time.monotonic()
        kq, _ = await asyncio.gather(mt.kiem_mot_vong(timeout=0.5), nhip())
        dt = time.monotonic() - t0
        return kq, max(tre), dt

    kq, tre_max, dt = chay(ca_loop_khong_chan())
    check("treo: moi dich chet", len(kq) == 4 and not any(kq.values()), kq)
    check("treo: song song (khong cong don 4x0.5s)", dt < 1.2, dt)
    check("treo: event loop khong bi chan", tre_max < 0.2, tre_max)
    asyncio.open_connection = _open_cu

    # ---- 2. cong nhan connect nhung khong dap (listen khong accept): van song, khong ket qua gio
    s = socket.socket(); s.bind(("127.0.0.1", 0)); s.listen(1); p = s.getsockname()[1]
    cfg({"TMS": "http://127.0.0.1:%d" % p})
    reset()
    t0 = time.monotonic()
    kq = chay(mt.kiem_mot_vong())
    check("khong accept: song, nhanh", list(kq.values()) == [True] and time.monotonic() - t0 < 2.5, (kq, time.monotonic() - t0))

    # ---- 3. khong gui byte nao (chi TCP): server accept va doc
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(4); srv.settimeout(3)
    p2 = srv.getsockname()[1]
    cfg({"TMS": "http://127.0.0.1:%d/api?token=%s" % (p2, TOKEN)})
    reset()
    chay(mt.kiem_mot_vong())
    c, _ = srv.accept(); c.settimeout(1)
    try:
        du = c.recv(100)
    except socket.timeout:
        du = b"?"
    check("khong gui byte HTTP nao (nhan %r)" % du, du == b"", du)
    c.close(); srv.close()
    src = inspect.getsource(mt)
    for tu in ("httpx", "aiohttp", "requests", "urllib.request", "http.client", "urlopen"):
        check("mes_tunnel khong dung " + tu, tu not in src)

    # ---- 4. khoa test khong lot vao
    cfg({"FAC01": "http://10.1.1.1:80", "DJVN1": "http://10.1.1.2:80", "FAC01_CLOUD": "http://x:1",
         "FAC01_TEST": "http://x:2", "tms": "http://10.1.1.3:80"})
    d = mt.doc_cau_hinh()
    check("khoa test bi loai, tms (thuong) vao", set(d) == {"TMS"}, d)
    cfg({"FAC01": "http://10.1.1.1:80"})
    check("chi khoa test -> khong bat task", mt.co_url_production() is False)

    async def khong_cau_hinh_khong_task():
        os.environ.pop("MES_FACTORY_BASE_URLS", None)
        mt._task = None
        ok = mt.start_background()
        return ok, mt._task

    ok, tk = chay(khong_cau_hinh_khong_task())
    check("khong cau hinh -> khong tu bat task", ok is False and tk is None, (ok, tk))
    cfg({"FAC01": "http://10.1.1.1:80"})
    ok, tk = chay(khong_cau_hinh_khong_task())
    check("env xoa -> khong task", tk is None)

    # ---- 5. URL la
    for url, mong in [
        ("http://[fe80::1%25eth0]:9000", None),  # zone id: chap nhan hoac bo deu duoc, nhung khong duoc crash
        ("https://[2001:db8::1]", ("2001:db8::1", 443)),
        ("http://[::1", None),
        ("http://:80", None),
        ("http://h:-1", None),
        ("http://h:65536", None),
        ("http://h:65535", ("h", 65535)),
        ("//h:80", None),
        ("HTTP://H", ("h", 80)),
        ("http://h.vn.:80", ("h.vn.", 80)),
        ("javascript:alert(1)", None),
        ("file:///etc/passwd", None),
        ("http://h:80\n", ("h", 80)),
        ("http://a\nb:80", ("ab", 80)),  # urlsplit tu bo \n (hanh vi CPython), host van sach
        ("http://‮h:80", None),
        ("​http://h:80", None),
        ([], None), ({}, None), (True, None),
    ]:
        try:
            r = mt.tach_dich(url)
        except Exception as e:
            check("tach_dich(%r) khong nem loi" % (url,), False, type(e).__name__)
            continue
        if url == "http://[fe80::1%25eth0]:9000":
            check("zone id khong crash", r is None or r[1] == 9000, r)
        else:
            check("tach_dich(%r)" % (url,), r == mong, r)
    check("ten dich IPv6 co ngoac", mt._ten_dich("::1", 80) == "[::1]:80")

    # ---- 6. MES_TUNNEL_CHECK_S la
    for raw, mong in [("-inf", 300.0), ("+inf", 300.0), ("NaN", 300.0), ("0x10", 300.0), ("1_0", 10.0), ("٣", 3.0),
                      ("  ", 300.0), ("1e-9", 1e-9), ("5\n", 5.0)]:
        os.environ["MES_TUNNEL_CHECK_S"] = raw
        try:
            v = mt.chu_ky()
        except Exception as e:
            check("chu_ky(%r) khong nem loi" % raw, False, type(e).__name__)
            continue
        # ca 1e-9 / 1_0 / digit la: chap nhan neu la so huu han duong; khong bao gio inf/nan/<=0
        check("chu_ky(%r) huu han > 0" % raw, v > 0 and v != float("inf") and v == v, v)
    os.environ.pop("MES_TUNNEL_CHECK_S", None)
    # chu ky cuc nho 1e-9 co the khien vong lap quay nong (busy loop) -> ghi nhan ca nay
    os.environ["MES_TUNNEL_CHECK_S"] = "0.000001"
    check("chu_ky 1e-6 van huu han > 0 (NEN SUA SAU: khong co san duoi)", mt.chu_ky() > 0)
    os.environ.pop("MES_TUNNEL_CHECK_S", None)

    # ---- 7. lifespan tat khong treo, ke ca khi dang giua vong kiem treo
    async def tat_khi_treo():
        asyncio.open_connection = treo
        cfg({"TMS": "http://10.9.9.1:80"})
        reset()
        mt._task = None
        os.environ["MES_TUNNEL_CHECK_S"] = "0.05"
        assert mt.start_background()
        await asyncio.sleep(0.2)
        t0 = time.monotonic()
        await mt.stop_background()
        dt = time.monotonic() - t0
        return dt

    dt = chay(tat_khi_treo())
    check("stop khi vong kiem dang treo < 1 s", dt < 1.0, dt)
    asyncio.open_connection = _open_cu
    os.environ.pop("MES_TUNNEL_CHECK_S", None)

    async def tat_hai_lan():
        await mt.stop_background(); await mt.stop_background()
        return True

    check("stop khi khong co task / goi 2 lan khong loi", chay(tat_hai_lan()) is True)

    async def start_hai_lan():
        cfg({"TMS": "http://127.0.0.1:%d" % p})
        mt._task = None
        os.environ["MES_TUNNEL_CHECK_S"] = "0.05"
        a = mt.start_background(); t1 = mt._task
        b = mt.start_background(); t2 = mt._task
        await mt.stop_background()
        return a, b, t1 is t2

    a, b, same = chay(start_hai_lan())
    check("start 2 lan khong sinh task thu hai", a and b and same, (a, b, same))
    os.environ.pop("MES_TUNNEL_CHECK_S", None)

    # vong lap song sot khi mot vong nem loi
    async def vong_loi():
        cfg({"TMS": "http://127.0.0.1:%d" % p})
        reset(); mt._task = None
        goc = mt.kiem_mot_vong
        dem = {"n": 0}

        async def hong(*a, **k):
            dem["n"] += 1
            raise RuntimeError("boom " + TOKEN)

        mt.kiem_mot_vong = hong
        os.environ["MES_TUNNEL_CHECK_S"] = "0.05"
        try:
            mt.start_background()
            await asyncio.sleep(0.4)
            song = not mt._task.done()
        finally:
            await mt.stop_background()
            mt.kiem_mot_vong = goc
        return dem["n"], song

    bat.dong.clear()
    nl, song = chay(vong_loi())
    check("vong loi: task van song, chay lai >=3 lan", song and nl >= 3, (nl, song))
    check("log vong loi khong lo noi dung loi", not any(TOKEN in x for x in bat.dong), bat.dong)
    os.environ.pop("MES_TUNNEL_CHECK_S", None)

    # ---- 8. ro ri: log, dong, endpoint
    bat.dong.clear()
    cport = None
    ss = socket.socket(); ss.bind(("127.0.0.1", 0)); cport = ss.getsockname()[1]; ss.close()
    cfg({"TMS": "http://user:%s@127.0.0.1:%d/p?token=%s" % (TOKEN, cport, TOKEN), "DJVN": "https://[::1]:%d/x?t=%s" % (cport, TOKEN),
         "FAC01_PROD": "http://baduser:%s@h:zz" % TOKEN})
    reset()
    chay(mt.kiem_mot_vong(timeout=1.0))
    chay(mt.kiem_mot_vong(timeout=1.0))
    tt = mt.tom_tat()
    log_all = "\n".join(bat.dong)
    check("log khong co token", TOKEN not in log_all, log_all)
    check("log khong co user:pw / query", "user:" not in log_all and "token=" not in log_all and "baduser" not in log_all, log_all)
    check("log chi khi doi (2 vong -> 2 dich x 1 dong)", len(bat.dong) == 2, bat.dong)
    check("dong khong host/token/cong", all(x not in tt["dong"] for x in ("127.0.0.1", "::1", TOKEN, str(cport), "http", "baduser")), tt)
    check("muc do khi co dich chet (uu tien hon vang URL hong)", tt["muc"] == "do", tt)

    # ---- 9. endpoint
    app = FastAPI(); app.include_router(admin_api.router)
    cl = TestClient(app)
    os.environ.pop("ADMIN_API_KEY", None)
    r = cl.get("/admin/api/mes-tunnel")
    check("chua cau hinh ADMIN_API_KEY -> 503", r.status_code == 503, r.status_code)
    r = cl.get("/admin/api/mes-tunnel", headers={"X-Admin-Key": ""})
    check("chua cau hinh + key rong -> 503 (khong lot)", r.status_code == 503, r.status_code)
    os.environ["ADMIN_API_KEY"] = "k-dung"
    for h, mong in [({}, 403), ({"X-Admin-Key": "sai"}, 403), ({"X-Admin-Key": ""}, 403), ({"Authorization": "Bearer sai"}, 403),
                    ({"Authorization": "Basic k-dung"}, 403), ({"X-Admin-Key": "k-dung"}, 200),
                    ({"Authorization": "Bearer k-dung"}, 200), ({"X-Admin-Key": "K-DUNG"}, 403)]:
        r = cl.get("/admin/api/mes-tunnel", headers=h)
        check("endpoint %s -> %s" % (list(h.items()), mong), r.status_code == mong, r.status_code)
        if mong != 200:
            check("403/503 khong chua du lieu tunnel", "muc" not in r.text and "dong" not in r.text)
    r = cl.get("/admin/api/mes-tunnel", headers={"X-Admin-Key": "k-dung"})
    body = r.text
    check("endpoint khong lo token/host/cong", not any(x in body for x in (TOKEN, "127.0.0.1", str(cport), "baduser")), body)
    check("endpoint chi muc+dong", set(r.json()) == {"muc", "dong"}, r.json())
    r = cl.post("/admin/api/mes-tunnel", headers={"X-Admin-Key": "k-dung"})
    check("POST khong duoc (405)", r.status_code == 405, r.status_code)

    # endpoint la async va khong mo ket noi theo request
    check("handler la coroutine (khong chan threadpool)", inspect.iscoroutinefunction(admin_api.mes_tunnel_status))
    asyncio.open_connection = treo  # neu endpoint tu mo ket noi se treo
    t0 = time.monotonic()
    cl.get("/admin/api/mes-tunnel", headers={"X-Admin-Key": "k-dung"})
    check("endpoint doc RAM, khong mo ket noi", time.monotonic() - t0 < 1.0)
    asyncio.open_connection = _open_cu

    # ---- 10. bang trang / cau hinh thay doi
    os.environ.pop("MES_FACTORY_BASE_URLS", None)
    reset()
    check("bang trang -> vang", mt.tom_tat()["muc"] == "vang")
    chay(mt.kiem_mot_vong())
    check("env bi xoa sau vong -> vang, state sach", mt.tom_tat()["muc"] == "vang" and not mt._trang_thai)
    cfg({"TMS": "http://127.0.0.1:%d" % cport})
    chay(mt.kiem_mot_vong(timeout=1))
    check("do khi chet", mt.tom_tat()["muc"] == "do")
    cfg({"TMS": "http://127.0.0.1:%d" % p})
    chay(mt.kiem_mot_vong(timeout=1))
    check("dich doi sang song -> xanh", mt.tom_tat()["muc"] == "xanh", mt.tom_tat())
    cfg({"TMS": "{hong", "DJVN": 5})
    chay(mt.kiem_mot_vong())
    check("URL hong het -> vang, khong crash", mt.tom_tat()["muc"] == "vang", mt.tom_tat())
    cfg({"TMS ": "http://127.0.0.1:%d" % p, "tms": "http://127.0.0.1:%d" % cport})
    chay(mt.kiem_mot_vong(timeout=1))
    check("khoa trung sau chuan hoa khong crash", mt.tom_tat()["muc"] in ("xanh", "do"), mt.tom_tat())
    cfg({1: 2})  # json khoa luon la chuoi; bao dam khong crash
    check("khoa so -> khong crash", isinstance(mt.doc_cau_hinh(), dict))
    s.close()

    # ---- 11. HTML tinh
    html = open(os.path.join(BACKEND, "app", "static", "usage_report.html"), encoding="utf-8").read()
    m = re.search(r"async function loadTunnel\(\) \{.*?\n  \}\n", html, re.S)
    check("co loadTunnel", bool(m))
    blk = m.group(0) if m else ""
    check("loadTunnel khong innerHTML/outerHTML/insertAdjacentHTML/document.write/eval",
          not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(", blk), blk)
    check("loadTunnel dung textContent", "textContent" in blk)
    check("class tu danh sach co dinh (khong ghep tu server)", re.search(r'"jobban " \+ \(d\.muc === "do" \? "do" : "vang"\)', blk) is not None or "d.muc ===" in blk, blk)
    check("dong chua dat vao className", "className = d.dong" not in blk)
    check("co the tunnelBanner an san", re.search(r'id="tunnelBanner" class="jobban hide"', html) is not None)
    check("khong bo sung innerHTML nao co 'tunnel'", not re.search(r"innerHTML[^\n]*[tT]unnel", html))
    check("khong co key trong URL (query) khi goi tunnel", "mes-tunnel?" not in html)

    # ---- 12. app.py: try bao quanh, tat sau start
    ap = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
    i1 = ap.find("mes_tunnel.start_background()")
    i2 = ap.find("await mes_tunnel.stop_background()")
    check("lifespan co start va stop (stop sau start)", 0 < i1 < i2, (i1, i2))
    check("start/stop boc try/except", ap[:i1].rsplit("try:", 1)[1].count("except") == 0 and "except Exception" in ap[i1:i1 + 300])
    check("start sau yield? (khong)", ap.find("yield") > i1)
    check("stop truoc cleanup_db", i2 < ap.find("cleanup_db()"))
    check("run_all co test_b52", "test_b52" in open(os.path.join(BACKEND, "tests", "run_all.py"), encoding="utf-8").read())
finally:
    asyncio.open_connection = _open_cu
    for k, v in _env_cu.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

print(("DAT — %d loi / %d ca" if not fails else "HONG — %d loi / %d ca") % (fails, n))
sys.exit(1 if fails else 0)
