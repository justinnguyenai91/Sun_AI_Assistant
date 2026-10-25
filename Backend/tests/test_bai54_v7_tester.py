"""BAI 54 v7 TESTER: song song 2 nguoi + ro bo dem + dich_vu. Khong dang ky run_all.
Chay: cd Backend && ../.venv/bin/python tests/test_bai54_v7_tester.py   (BAI54V7T_CAY=<Backend> doi cay)
Moi ca in "ok" hoac "SAI"; dong cuoi DAT / HONG."""
import asyncio
import contextvars
import json
import os
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
CAY = os.environ.get("BAI54V7T_CAY") or os.path.abspath(os.path.join(HERE, ".."))
SVC = "DICHVU-gia-b54v7t-a9s8d7f6g5"
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid", "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC,
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid"}), "REDIS_ENABLED": "false",
    "API_KEYS": "k", "DATABASE_ENABLED": "false",
})
sys.path.insert(0, CAY)
import httpx  # noqa: E402

fails = 0
total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if cond:
        print("ok  ", name)
    else:
        fails += 1
        print("SAI ", name, "" if info is None else "| %s" % (str(info)[:400],))


from app.adapters import auth_plan, mes_gateway  # noqa: E402

GHI = []


def _ghi(request):
    k = auth_plan._NGUOI_HOI.get()
    GHI.append({"khai": getattr(k, "token", None), "nguon": getattr(k, "nguon", None),
                "auth": request.headers.get("authorization"), "host": request.url.host})
    return httpx.Response(200, json={"data": {"content": [], "totalPages": 1, "totalElements": 0}}, request=request)


async def _a(self, request):
    # transport gia o duoi chot: chot bao boc httpx.AsyncHTTPTransport.handle_async_request goc (khong thay)
    return _ghi(request)

httpx.AsyncHTTPTransport.handle_async_request = _a  # NOTE: ghi de CA chot -> chi dung cho ca gateway-level


def reset_gw():
    mes_gateway._mem_cache.clear()
    mes_gateway._flight_locks.clear()
    mes_gateway._semaphore = None


async def mot_luot(tok, n=6, tre=0.0):
    out = []
    with auth_plan.nguoi_hoi({"mesToken": tok}):
        for i in range(n):
            await asyncio.sleep(tre)
            h = {"Authorization": auth_plan.authorization(SVC)}
            await mes_gateway.request("GET", "http://mes-a.invalid/api/x%d" % i, headers=h, cacheable=False, retries=1)
    return out


# ---------------- A: 2 nguoi song song o muc gateway (danh tinh theo luot, khong theo tien trinh)
reset_gw()
GHI.clear()
A_TOK, B_TOK = "NGUOIA-gia-b54v7t-aaaaaaaaaa", "NGUOIB-gia-b54v7t-bbbbbbbbbb"


async def hai():
    await asyncio.gather(mot_luot(A_TOK, tre=0.001), mot_luot(B_TOK, tre=0.002), mot_luot(A_TOK), mot_luot(B_TOK))

asyncio.run(hai())
sai = [g for g in GHI if g["auth"] != "Bearer " + str(g["khai"])]
check("A1 4 luot (A,B,A,B) song song: moi request mang dung token cua luot (%d request)" % len(GHI), GHI and not sai, sai[:2])

# ---------------- B: bo dem tien trinh
check("B0 luc dau 0 luot dang chay", auth_plan._DANG_PHUC_VU == 0, auth_plan._DANG_PHUC_VU)


async def loi_giua():
    for _ in range(50):
        try:
            with auth_plan.nguoi_hoi({"mesToken": A_TOK}):
                raise RuntimeError("x")
        except RuntimeError:
            pass

asyncio.run(loi_giua())
check("B1 50 luot loi giua chung: bo dem ve 0", auth_plan._DANG_PHUC_VU == 0, auth_plan._DANG_PHUC_VU)


async def huy():
    async def viec():
        with auth_plan.nguoi_hoi({"mesToken": A_TOK}):
            await asyncio.sleep(5)
    ts = [asyncio.create_task(viec()) for _ in range(20)]
    await asyncio.sleep(0.05)
    dang = auth_plan._DANG_PHUC_VU
    for t in ts:
        t.cancel()
    await asyncio.gather(*ts, return_exceptions=True)
    return dang

dang = asyncio.run(huy())
check("B2 20 luot dang chay -> dem 20; huy het -> ve 0", dang == 20 and auth_plan._DANG_PHUC_VU == 0, (dang, auth_plan._DANG_PHUC_VU))


async def a_xong_b_van_chay():
    ev = asyncio.Event()
    ket = {}

    async def b():
        with auth_plan.nguoi_hoi({"mesToken": B_TOK}):
            await ev.wait()
            try:
                with auth_plan.dich_vu("kiem_thu: lach"):
                    ket["b_dich_vu"] = "MO"
            except Exception as e:  # noqa: BLE001
                ket["b_dich_vu"] = type(e).__name__
    tb = asyncio.create_task(b())
    await asyncio.sleep(0.01)
    with auth_plan.nguoi_hoi({"mesToken": A_TOK}):
        pass  # A vao roi ra trong luc B dang chay
    ket["dem_khi_b_chay"] = auth_plan._DANG_PHUC_VU
    # tac vu moi trong Context() rong, trong luc B van chay: dich_vu phai bi khoa
    def trong_ctx_rong():
        try:
            with auth_plan.dich_vu("kiem_thu: lach2"):
                return "MO"
        except Exception as e:  # noqa: BLE001
            return type(e).__name__
    ket["ctx_rong"] = contextvars.Context().run(trong_ctx_rong)
    ev.set()
    await tb
    return ket

ket = asyncio.run(a_xong_b_van_chay())
check("B3 A ra khi B con chay: dem van 1 (khong ha nham)", ket["dem_khi_b_chay"] == 1, ket)
check("B4 Context() rong khi B con chay: dich_vu bi khoa", ket["ctx_rong"] == "TronNguoiHoi", ket)
check("B5 dich_vu long trong luot B bi khoa", ket["b_dich_vu"] == "TronNguoiHoi", ket)
check("B6 het luot: dem ve 0", auth_plan._DANG_PHUC_VU == 0, auth_plan._DANG_PHUC_VU)

# B7: ha_nguoi_hoi trong Context khac (reset nem ValueError) KHONG duoc de ro bo dem
tokh = {}


def vao():
    tokh["t"] = auth_plan.gan_nguoi_hoi({"mesToken": A_TOK})


contextvars.copy_context().run(vao)
try:
    auth_plan.ha_nguoi_hoi(tokh["t"])  # Context hien tai khac -> reset ValueError
except ValueError:
    pass
con_lai = auth_plan._DANG_PHUC_VU
check("B7 ha_nguoi_hoi tu Context khac (reset loi) khong de bo dem ro (con %d)" % con_lai, con_lai == 0, con_lai)
auth_plan._DANG_PHUC_VU = 0

# ---------------- C: luong (thread) / executor trong luot: khong ke thua Context -> chot mang phai chan
httpx.AsyncHTTPTransport.handle_async_request = _a  # giu transport gia, kiem chot qua kiem_luot_mang truc tiep


def mang(host, auth):
    class R:
        pass
    try:
        auth_plan.kiem_luot_mang(host, {"Authorization": auth} if auth else {})
        return "MO"
    except Exception as e:  # noqa: BLE001
        return type(e).__name__


async def luong_trong_luot():
    kq = {}
    with auth_plan.nguoi_hoi({"mesToken": A_TOK}):
        loop = asyncio.get_running_loop()
        kq["executor_svc"] = await loop.run_in_executor(None, mang, "mes-a.invalid", "Bearer " + SVC)
        kq["executor_svc_host_la"] = await loop.run_in_executor(None, mang, "khac.example", "Bearer " + SVC)
        kq["trong_luot_svc"] = mang("mes-a.invalid", "Bearer " + SVC)
        kq["trong_luot_A"] = mang("mes-a.invalid", "Bearer " + A_TOK)
        kq["trong_luot_B"] = mang("mes-a.invalid", "Bearer " + B_TOK)
        kq["thread_moi"] = None
        r = {}
        th = threading.Thread(target=lambda: r.update(v=mang("mes-a.invalid", "Bearer " + SVC)))
        th.start()
        th.join()
        kq["thread_moi"] = r["v"]
    return kq

kq = asyncio.run(luong_trong_luot())
check("C1 executor (khong Context) goi MES bang token dich vu bi chan", kq["executor_svc"] != "MO", kq)
check("C2 executor goi host la mang token dich vu bi chan", kq["executor_svc_host_la"] != "MO", kq)
check("C3 trong luot: token dich vu toi MES bi chan", kq["trong_luot_svc"] == "TronNguoiHoi", kq)
check("C4 trong luot: token A toi MES di qua", kq["trong_luot_A"] == "MO", kq)
check("C5 trong luot: token B (nguoi khac) toi MES bi chan", kq["trong_luot_B"] == "TronNguoiHoi", kq)
check("C6 thread moi (khong Context) bi chan", kq["thread_moi"] != "MO", kq)

# ---------------- D: nuot loi roi xuong token dich vu QUA GATEWAY (token hong / token A + header dich vu)
async def nuot_hong():
    kq = {}
    GHI.clear()
    with auth_plan.nguoi_hoi({"mesToken": "abc\u00e9def-hong"}):
        try:
            auth_plan.token_nguoi_hoi()
        except Exception:  # noqa: BLE001
            pass
        try:
            await mes_gateway.request("GET", "http://mes-a.invalid/api/hong", headers={"Authorization": "Bearer " + SVC},
                                      cacheable=False, retries=1)
            kq["hong"] = "MO"
        except Exception as e:  # noqa: BLE001
            kq["hong"] = type(e).__name__
        kq["sticky"] = auth_plan.loi_khai_bao_bi_nuot() is not None
    return kq

kq = asyncio.run(nuot_hong())
check("D1 token hong: nuot roi goi gateway bang token dich vu -> bi chan, 0 request ra mang", kq["hong"] != "MO" and not GHI, (kq, GHI))
check("D2 loi khai bao con dinh tren khai bao (cua ra doc lai duoc)", kq["sticky"], kq)

# ---------------- E: kenh khong phai httpx/requests, trong module da co trong danh sach trang (MANG_OK) — bao ve 2 lop
import http.client  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402

WTDIR = os.environ.get("BAI54V7T_CAY") or CAY
# BAI 54 v7 (coder, theo quyet dinh S2 11:19 - tester xem): KHONG chot socket o runtime (rui ro chan oan Groq/LLM).
# Chot runtime phu httpx + requests; moi thu vien mang KHAC bi cam trong app/ bang luat tinh theo THU VIEN + CHO GOI
# (test_bai54_v7 X3L). E1 chuyen thanh: dua http.client (goi MES bang token dich vu) vao module MOI tren ban sao app/
# -> test_bai54_v7 phai DO (X3L). Gioi han runtime ghi trong docstring auth_plan.
d1 = tempfile.mkdtemp(prefix="sun_b54v7t_")
try:
    dst1 = os.path.join(d1, "Backend")
    shutil.copytree(CAY, dst1, ignore=shutil.ignore_patterns("__pycache__"))
    open(os.path.join(dst1, "app", "adapters", "b54_e1.py"), "w", encoding="utf-8").write(
        "import http.client\nimport os\n\n\ndef lach():\n    c = http.client.HTTPConnection('mes-a.invalid', 80)\n"
        "    c.request('GET', '/x', headers={'Authorization': 'Bearer ' + os.environ['EXTERNAL_API_TOKEN']})\n")
    r1 = subprocess.run([sys.executable, os.path.join(dst1, "tests", "test_bai54_v7.py")], cwd=dst1, capture_output=True,
                        timeout=900)
    ra1 = r1.stdout.decode("utf-8", "replace").splitlines()
    e1 = [x for x in ra1 if x.startswith("SAI ") and "X3L" in x]
finally:
    shutil.rmtree(d1, ignore_errors=True)
check("E1 http.client toi MES bang token dich vu trong module moi cua app/ -> luat tinh X3L DO (thu vien bi cam)",
      bool(e1) and "HONG" in "\n".join(ra1[-3:]), (ra1[-1:] if ra1 else ""))

d = tempfile.mkdtemp(prefix="sun_b54v7t_")
try:
    dst = os.path.join(d, "Backend")
    shutil.copytree(CAY, dst, ignore=shutil.ignore_patterns("__pycache__"))
    pth = os.path.join(dst, "app", "ai", "call_llm.py")  # module DA nam trong MANG_OK
    open(pth, "a", encoding="utf-8").write(
        "\n\ndef b54_lach():\n    import http.client, os\n    c = http.client.HTTPConnection('mes-a.invalid', 80)\n"
        "    c.request('GET', '/x', headers={'Authorization': 'Bearer ' + os.environ['EXTERNAL_API_TOKEN']})\n")
    r = subprocess.run([sys.executable, os.path.join(dst, "tests", "test_bai54_v7.py")], cwd=dst, capture_output=True,
                       timeout=900)
    ra = r.stdout.decode("utf-8", "replace").splitlines()
    cuoi = (ra[-1] if ra else "")
    check("E2 luat tinh: ham moi dung http.client goi MES bang token dich vu trong module da co trong MANG_OK -> DO "
          "(luat theo tep, khong theo ham/dich)", "HONG" in "\n".join(ra[-3:]), cuoi)
finally:
    shutil.rmtree(d, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
