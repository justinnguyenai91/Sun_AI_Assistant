# -*- coding: utf-8 -*-
"""B102 (BAI 47 G2) — luot gap loi MES (599/404/500/ConnectTimeout/401) SAU khi planner da chot ke hoach van luu ngu
canh da hieu (nha may, ky, chu de) qua context_manager.extract_and_save_context; cau tiep ke thua dung luot loi.

Cau eval goc: H1859.1->.3 ("Thế còn DJVN thì sao ?" sau "sản lượng TMS nay" bi 599), H1859.1->.5 (ty le defect theo
line), H1859.9->.10 ("thế hôm qua ?" 599 roi "chi tiết là lỗi gì thế ?" phai la hom qua, khong phai thang 8),
H7383.5->.6 (OEE DJVN hom nay 599 roi "sản lượng theo line" phai la hom nay, khong phai thang 7). Bien the vi/en/ko
khong co trong eval: 404 tuan nay, 500 thang 9, ConnectTimeout hom qua, 401 thang 8, en/ko 599.

"Chua co so" (S1 07:58): ngu canh ghi o nhanh loi danh dau chua co so (redis_cache.danh_dau_chua_co_so) -> bang vua
xem (so ky CU) khong ve bieu do / doc nhu so ky moi den khi co bang moi; hoi so -> truy van lai ky moi.

Ban goc 16eff9e (git archive vao mkdtemp) phai tai hien loi; 7 dot bien (ban sao trong mkdtemp) phai bi bat.
0 Groq, 0 MES, 0 DB. Chay: python tests/test_b102.py (tu Backend). Doi ban goc bang bien B102_GOC.
GHI CHU: nha may cau tiep o h7383 / vi_401_t8 la TMS vi request gui factoryCode=TMS thang ngu canh (BAI 47 G5, cho
chu SP quyet) — test nay KHONG kiem nha may o hai chuoi do, chi kiem ky + chu de.
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
PROBE = os.path.join(HERE, "_b102_hanh_vi.py")
GOC = os.environ.get("B102_GOC", "16eff9e")

sys.path.insert(0, BACKEND)
from app.dw import gio_vn  # noqa: E402

# E881B: fixed clock (same pattern as tests/test_32r_acceptance.py:123).
# The expectations below (NAY/HQ/TUAN) used to read datetime.now directly,
# while the probe subprocess resolved "today" through the app's shared clock
# (gio_vn.bay_gio). Before 06:00 VN the working day is yesterday, so the
# open-period cut trimmed the week-to-date period one day early and the
# vi_404_tuan chain failed. Pinning the shared clock after 06:00 keeps the
# working day equal to the calendar day, so no cut happens; NAY/HQ/TUAN are
# derived from the pinned clock, and the probe subprocess gets the same
# pinned clock through the launcher wrapper in chay_probe.
VN = timezone(timedelta(hours=7))
PINNED_NOW = datetime(2026, 11, 20, 10, 30, tzinfo=VN)


class Clock:
    """Fixed clock through the single shared source (gio_vn.bay_gio)."""

    real = gio_vn.bay_gio
    now = PINNED_NOW

    @classmethod
    def on(cls, now=PINNED_NOW):
        cls.now = now
        gio_vn.bay_gio = lambda n=None: cls.now if n is None else cls.real(n)

    @classmethod
    def off(cls):
        gio_vn.bay_gio = cls.real


Clock.on()

fails = total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# E881B: launch the probe with the same pinned clock. The probe is a separate
# process, so the in-process Clock above cannot reach it; the wrapper pins
# gio_vn.bay_gio in the child before running the probe file (the probe file
# itself and the app are untouched). argv stays [backend, chains] for the probe.
_PROBE_WRAPPER = (
    "import sys; sys.path.insert(0, sys.argv[1]); "
    "from datetime import datetime as _dt; "
    "from app.dw import gio_vn as _gv; "
    "_f = _dt.fromisoformat(%r); _r = _gv.bay_gio; "
    "_gv.bay_gio = lambda n=None, _f=_f, _r=_r: _f if n is None else _r(n); "
    "import runpy; runpy.run_path(%r, run_name='__main__')"
) % (PINNED_NOW.isoformat(), PROBE)


def chay_probe(backend, chon=None):
    args = [sys.executable, "-c", _PROBE_WRAPPER, backend] + ([",".join(chon)] if chon else [])
    r = subprocess.run(args, cwd=BACKEND, capture_output=True, text=True, timeout=1500)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        print("GHI CHU probe %s loi: %s" % (backend, (r.stderr or "")[-2000:]))
        return {"kq": {}, "log": ""}


NAY = Clock.now.date()  # E881B: from the pinned clock, never datetime.now
HN = NAY.isoformat()
HQ = (NAY - timedelta(days=1)).isoformat()
T2 = NAY - timedelta(days=NAY.weekday())
# 1B: a current calendar period runs from its start to today (kieu_thoi_gian.doi_moc), not to the end of the week
TUAN = (T2.isoformat(), NAY.isoformat())
T7, T8, T9 = ("2026-07-01", "2026-07-31"), ("2026-08-01", "2026-08-31"), ("2026-09-01", "2026-09-30")
HOI_KY = "khoảng thời gian nào"

# ten -> [(chi so luot, ctx mong doi {khoa: gia tri} sau luot, (nha may|None, from, to)|None la lan goi MES mong doi,
#          error mong doi)]. Luot loi: ctx phai la ke hoach cua CHINH luot loi.
KY_VONG = {
    "h1859_dj": [(0, {"factory_code": "TMS", "last_time_from": HN, "last_entity": "production"}, None,
                  "mes_http_error"),
                 (1, {"factory_code": "DJVN", "last_time_from": HN}, ("DJVN", HN, HN), None)],
    "h1859_tl": [(0, {"last_time_from": HN, "last_entity": "production"}, None, "mes_http_error"),
                 (1, {"last_time_from": HN, "last_entity": "defect"}, ("TMS", HN, HN), None)],
    "h1859_hq": [(0, {"last_time_from": T8[0], "last_entity": "defect"}, None, None),
                 (1, {"last_time_from": HQ, "last_time_to": HQ, "last_entity": "defect"}, None, "mes_http_error"),
                 (2, {"last_time_from": HQ, "last_entity": "defect"}, ("TMS", HQ, HQ), None)],
    "h7383": [(0, {"factory_code": "DJVN", "last_time_from": T7[0], "last_entity": "oee"}, None, None),
              (1, {"factory_code": "DJVN", "last_time_from": HN, "last_entity": "oee"}, None, "mes_http_error"),
              (2, {"last_time_from": HN, "last_entity": "production"}, (None, HN, HN), None)],
    "vi_404_tuan": [(0, {"factory_code": "TMS", "last_time_from": TUAN[0], "last_time_to": TUAN[1]}, None,
                     "mes_http_error"),
                    (1, {"factory_code": "DJVN", "last_entity": "production"}, ("DJVN",) + TUAN, None)],
    "vi_500_t9": [(0, {"last_time_from": T9[0], "last_entity": "production"}, None, "mes_http_error"),
                  (1, {"last_time_from": T9[0], "last_entity": "production"}, ("TMS",) + T9, None)],
    "vi_ct_homqua": [(0, {"factory_code": "TMS", "last_time_from": HQ, "last_entity": "loss_time"}, None,
                      "mes_unreachable"),
                     (1, {"factory_code": "DJVN", "last_entity": "loss_time"}, ("DJVN", HQ, HQ), None)],
    # B111: luot gui token nguoi hoi -> MES 401 = no_permission (truoc B111 khong token = che do dich vu -> mes_unauthorized)
    "vi_401_t8": [(0, {"factory_code": "DJVN", "last_time_from": T8[0], "last_entity": "production"}, None,
                   "no_permission"),
                  (1, {"last_time_from": T8[0], "last_entity": "production"}, (None,) + T8, None)],
    "en_599": [(0, {"factory_code": "TMS", "last_time_from": T9[0]}, None, "mes_http_error"),
               (1, {"factory_code": "DJVN", "last_time_from": T9[0]}, ("DJVN",) + T9, None)],
    "ko_599": [(0, {"factory_code": "TMS", "last_time_from": T9[0]}, None, "mes_http_error"),
               (1, {"factory_code": "DJVN", "last_time_from": T9[0]}, ("DJVN",) + T9, None)],
    "dc_ok": [(0, {"factory_code": "TMS", "last_time_from": T9[0]}, None, None),
              (1, {"factory_code": "DJVN", "last_time_from": T9[0]}, ("DJVN",) + T9, None)],
    "loi_ke_thua": [(0, {"factory_code": "TMS", "last_time_from": T9[0], "last_entity": "production"}, None, None),
                    (1, {"factory_code": "TMS", "last_time_from": T9[0], "last_time_to": T9[1],
                         "last_entity": "production"}, ("TMS",) + T9, "mes_http_error")],
    # "chua co so" (S1 07:58): luot loi danh dau; bang cu (thang 7/9) khong duoc ve / doc nhu so hom nay; bang moi xoa dau
    "so_cu_vi": [(0, {"factory_code": "DJVN", "last_time_from": T7[0]}, None, None, {"chua_co_so": None}),
                 (1, {"last_time_from": HN, "last_entity": "production"}, None, "mes_http_error",
                  {"chua_co_so": HN}),
                 (2, {"last_time_from": HN}, (None, HN, HN), None, {"chua_co_so": None})],
    "so_cu_ko": [(1, {"last_time_from": HN}, None, "mes_http_error", {"chua_co_so": HN}),
                 (2, {"last_time_from": HN}, (None, HN, HN), None, {"chua_co_so": None})],
    "so_cu_bd": [(1, {"last_time_from": HN}, None, "mes_http_error", {"chua_co_so": HN}),
                 (2, {"last_time_from": HN}, None, None, {"chart": False, "chua_co_so": HN, "bang": True})],
    "so_cu_bd_en": [(1, {"last_time_from": HN}, None, "mes_http_error", {"chua_co_so": HN}),
                    (2, {"last_time_from": HN}, None, None, {"chart": False, "chua_co_so": HN})],
    "so_moi": [(1, {"last_time_from": HN}, None, "mes_http_error", {"chua_co_so": HN}),
               (2, {"last_time_from": T8[0]}, ("TMS",) + T8, None, {"chua_co_so": None}),
               (3, {"last_time_from": T8[0]}, None, None, {"chart": True, "chua_co_so": None})],
}


def dat(ten, kq_ten, in_sai=False):
    """True khi chuoi `ten` dung moi ky vong; in_sai -> in tung dong sai qua check."""
    ok = True
    ls = kq_ten or []
    for i, ctx, goi, err, *them in KY_VONG[ten]:
        v = ls[i] if i < len(ls) else {}
        c = v.get("ctx") or {}
        dong = [("%s.%d: http 200 (duoc %s)" % (ten, i, v.get("http")), v.get("http") == 200),
                ("%s.%d: error %s (duoc %s)" % (ten, i, err, v.get("error")), v.get("error") == err)]
        for k, gt in ctx.items():
            dong.append(("%s.%d: ctx %s = %s (duoc %s)" % (ten, i, k, gt, c.get(k)), c.get(k) == gt))
        if goi is not None:
            fc, f, t = goi
            gs = v.get("goi") or []
            dong.append(("%s.%d: goi MES %s %s..%s (duoc %s)" % (ten, i, fc or "*", f, t, gs[:3]),
                         any((fc is None or g[0] == fc) and g[2] == f and g[3] == t for g in gs)))
        for k, gt in (them[0] if them else {}).items():
            thuc = v.get(k)
            if k == "chua_co_so":
                thuc = (thuc or {}).get("last_time_from") if isinstance(thuc, dict) else thuc
            dong.append(("%s.%d: %s = %s (duoc %s)" % (ten, i, k, gt, thuc), thuc == gt))
        if err is None:
            dong.append(("%s.%d: khong hoi lai ky" % (ten, i), HOI_KY not in (v.get("chat_text") or "")))
        for nhan, d in dong:
            ok = ok and d
            if in_sai:
                check(nhan, d)
    return ok


# ---------------------------------------------------------------- 1. hanh vi tren cay hien tai
out = chay_probe(BACKEND, list(KY_VONG))
kq, log = out.get("kq") or {}, out.get("log") or ""
check("probe tra du %d chuoi (duoc %d)" % (len(KY_VONG), len(kq)), set(kq) == set(KY_VONG))
for ten in KY_VONG:
    dat(ten, kq.get(ten), in_sai=True)
check("log khong co 'Failed to save context after MES error'", "Failed to save context after MES error" not in log)

# ---------------------------------------------------------------- 2. ban goc tai hien loi
# ---------------------------------------------------------------- 1b. tang cache: dau "chua co so" (khong qua /analyze)
import asyncio  # noqa: E402

sys.path.insert(0, BACKEND)
from app.cache import redis_cache as RC  # noqa: E402


class _R:
    def __init__(self, loi_exists=False):
        self.d, self.loi_exists = {}, loi_exists

    async def get(self, k):
        return self.d.get(k)

    async def setex(self, k, ttl, v):
        self.d[k] = v

    async def delete(self, k):
        self.d.pop(k, None)

    async def exists(self, k):
        if self.loi_exists:
            raise ConnectionError("b102 redis loi")
        return int(k in self.d)


async def _cache_ca():
    c = RC.RedisCache()
    c.enabled, c.redis_client = True, _R()
    await c.set_last_result("s", [{"a": 1}])
    check("cache: bang doc duoc khi chua danh dau", await c.get_last_result("s") == [{"a": 1}])
    await c.danh_dau_chua_co_so("s", {"last_time_from": "2026-10-22"})
    check("cache: danh dau -> get_last_result None", await c.get_last_result("s") is None)
    check("cache: dau luu ky da ghi", json.loads(c.redis_client.d.get(RC.khoa_chua_co_so("s")) or "null") ==
          {"last_time_from": "2026-10-22"})
    check("cache: phien khac khong bi an", (await c.get_last_result("s2")) is None and "s2" not in str(c.redis_client.d))
    check("cache: khoa_phien co khoa chua_co_so (xoa phien xoa ca dau)", RC.khoa_chua_co_so("s") in RC.khoa_phien("s"))
    await c.set_last_result("s", [{"a": 2}])
    check("cache: bang moi -> het dau, doc bang moi", await c.get_last_result("s") == [{"a": 2}]
          and RC.khoa_chua_co_so("s") not in c.redis_client.d)
    c.redis_client = _R(loi_exists=True)
    await c.redis_client.setex("session:s:last_result", 1, json.dumps([{"a": 3}]))
    check("cache: Redis loi khi kiem dau -> None (khong lo bang)", await c.get_last_result("s") is None)


asyncio.run(_cache_ca())

LOI_GOC = ["h1859_dj", "h1859_tl", "h1859_hq", "h7383", "vi_404_tuan", "vi_500_t9", "vi_ct_homqua", "vi_401_t8",
           "en_599", "ko_599"]
tmp = tempfile.mkdtemp(prefix="b102_goc_")
try:
    g = subprocess.run(["git", "-C", os.path.dirname(BACKEND), "archive", GOC, "Backend"], capture_output=True,
                       timeout=120)
    ok_goc = g.returncode == 0 and g.stdout
    check("tao duoc ban %s de so (git archive)" % GOC, bool(ok_goc))
    if ok_goc:
        with tarfile.open(fileobj=io.BytesIO(g.stdout)) as tf:
            tf.extractall(tmp, filter="data")
        kq_cu = chay_probe(os.path.join(tmp, "Backend"), list(KY_VONG)).get("kq") or {}
        check("ban %s tra du chuoi" % GOC, set(kq_cu) == set(KY_VONG))
        for ten in LOI_GOC:
            check("ban %s tai hien loi o %s" % (GOC, ten), not dat(ten, kq_cu.get(ten)))
        for ten in ("dc_ok", "loi_ke_thua"):
            check("ban %s: doi chung %s dat nhu nhau" % (GOC, ten), dat(ten, kq_cu.get(ten)))
        # H1859.10 / H7383.6 tren ban goc: cau tiep ke thua luot THANH CONG cu (thang 8 / thang 7)
        hq = (kq_cu.get("h1859_hq") or [{}] * 3)[-1].get("goi") or []
        check("ban %s: h1859_hq.2 doc nham thang 8 (tai hien H1859.10)" % GOC, any(x[2] == T8[0] for x in hq))
        oe = (kq_cu.get("h7383") or [{}] * 3)[-1].get("goi") or []
        check("ban %s: h7383.2 doc nham thang 7 (tai hien H7383.6)" % GOC, any(x[2] == T7[0] for x in oe))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ---------------------------------------------------------------- 3. dot bien (ban sao trong mkdtemp)
CHON_DB = ["h1859_dj", "h1859_hq", "vi_ct_homqua", "vi_401_t8", "so_cu_bd", "so_moi"]
# 1B.4: the exit helper only NOTES the settled plan for the single save (turn_record.save); dropping the note = no save
LUU = "            _tr_nc.note_planner_plan(*ke_hoach)\n"
DOT_BIEN = {
    # 1B.4: one save point (turn_record.save) at the turn exit; drop it, or drop the notes it saves from
    "bo luu ngu canh khi MES loi": [("app/planner/turn_record.py",
                                      "            await context_manager.extract_and_save_context(sid, *planner)\n",
                                      "            pass\n")],
    "luot khong ghi ke hoach (ca hai noi ghi)": [("app/app.py", LUU, "            pass\n"),
                                                  ("app/app.py", "        _tr_sel.note_plan(tool_plan)\n", ""),
                                                  ("app/app.py", "            _tr_once.note_plan(_sel_once[\"plan\"])\n",
                                                   "            pass\n")],
    "khong danh dau chua co so": [("app/planner/context_manager.py", "            await cache.danh_dau_chua_co_so(session_id, {",
                                   "            await cache.set(\"khac\", {")],
    "get_last_result bo qua dau": [("app/cache/redis_cache.py",
                                    "await self.redis_client.exists(khoa_chua_co_so(session_id)):", "False:")],
    # a new table clears the mark in two places (set_last_result and the turn-exit save after the table write): drop both
    "bang moi khong xoa dau": [("app/cache/redis_cache.py",
                                "        await self.delete(khoa_chua_co_so(session_id))\n", ""),
                               ("app/planner/turn_record.py",
                                "                await _rc.delete(khoa_chua_co_so(sid))\n", "                pass\n")],
}
for ten_db, sua in DOT_BIEN.items():
    d = tempfile.mkdtemp(prefix="b102_db_")
    try:
        ban = os.path.join(d, "Backend")
        shutil.copytree(BACKEND, ban, ignore=shutil.ignore_patterns("tests", ".env*", "__pycache__", "*.pyc"))
        ok = True
        for f, a, b in sua:
            p = os.path.join(ban, f)
            s = open(p, encoding="utf-8").read()
            ok = ok and s.count(a) == 1
            open(p, "w", encoding="utf-8").write(s.replace(a, b))
        check("dot bien %r: chuoi goc co dung 1 lan" % ten_db, ok)
        kq_db = chay_probe(ban, CHON_DB).get("kq") or {}
        do = [t for t in CHON_DB if not dat(t, kq_db.get(t))]
        check("dot bien %r bi bat (%d chuoi do)" % (ten_db, len(do)), len(kq_db) == len(CHON_DB) and bool(do))
    finally:
        shutil.rmtree(d, ignore_errors=True)

Clock.off()
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
