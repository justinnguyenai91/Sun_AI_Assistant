# -*- coding: utf-8 -*-
"""B56d — kiem thu doc lap vong 2 (tester): dem_phieu ranh gioi [tu, den) chinh xac, chon file moi nhat qua
ranh nam 31/12-01/01, thu muc ra_soat/ khong co quyen doc (PermissionError khac FileNotFoundError), so am /
kieu la trong phieu va dem qua endpoint thuc, vote kieu la (int/bool/dict/list/hoa thuong), va regression
cho _che_cat: email dung DNS (nhan <= 63 ky tu, tieu chuan RFC) khong bao gio lot ten dang nhap du cua so dem
(n+100) nho hay lon — tranh hoi quy neu sau nay co nguoi thu nho cua so.

Chi thu muc mkdtemp (xoa bang bien do). Khong Docker, khong MES, khong Groq. Chay tu thu muc Backend.
"""
import datetime as dt
import io
import json
import os
import sys
import tempfile

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import admin_api  # noqa: E402
from app import ra_soat as rs  # noqa: E402

fails = 0
n = 0


def check(name, cond, extra=""):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)


KEY = "khoa-thu-b56d-t1"
app = FastAPI()
app.include_router(admin_api.router)
client = TestClient(app, raise_server_exceptions=False)
H = {"X-Admin-Key": KEY}

_env_cu = {k: os.environ.get(k) for k in ("ADMIN_API_KEY", "JOB_DEM_DIR")}
os.environ["ADMIN_API_KEY"] = KEY
t = tempfile.mkdtemp(prefix="sun_b56d_t1_")


def get(d, ngay=None):
    os.environ["JOB_DEM_DIR"] = d
    url = "/admin/api/ra-soat" + ("?ngay=" + ngay if ngay else "")
    return client.get(url, headers=H)


def ghi(d, ten, obj):
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, ten), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)


try:
    # ================================================================ 1) dem_phieu: ranh [tu, den) chinh xac
    tu = dt.datetime(2026, 10, 3, 0, 0, 0)
    den = dt.datetime(2026, 10, 4, 0, 0, 0)
    rows = [
        {"created_at": tu, "vote": "up"},                                    # == tu -> tinh
        {"created_at": den, "vote": "down"},                                 # == den -> KHONG tinh
        {"created_at": den - dt.timedelta(microseconds=1), "vote": "down"},  # ngay truoc den -> tinh
        {"created_at": tu - dt.timedelta(microseconds=1), "vote": "up"},     # ngay truoc tu -> KHONG tinh
    ]
    ph = rs.dem_phieu(rows, tu, den)
    check("dem_phieu == tu (vao) / == den (loai) (%s)" % ph, ph == {"up": 1, "down": 1}, ph)

    # vote kieu la: int / bool / dict / list / hoa thuong khong duoc dem nham
    rows2 = [
        {"created_at": tu, "vote": 1}, {"created_at": tu, "vote": True},
        {"created_at": tu, "vote": {"v": "up"}}, {"created_at": tu, "vote": ["up"]},
        {"created_at": tu, "vote": "UP"}, {"created_at": tu, "vote": " up"}, {"created_at": tu, "vote": None},
    ]
    ph2 = rs.dem_phieu(rows2, tu, den)
    check("vote kieu la / hoa thuong / khoang trang bi bo qua het (%s)" % ph2, ph2 == {"up": 0, "down": 0}, ph2)

    # ================================================================ 2) chon file moi nhat qua ranh nam
    tyb = os.path.join(t, "nam")
    dyb = os.path.join(tyb, "ra_soat")
    for ten in ("2026-12-30.json", "2026-12-31.json", "2027-01-01.json"):
        ghi(dyb, ten, {"ket_qua": "DAT", "ly_do": ten})
    d = get(tyb).json()
    check("moi nhat qua ranh 31/12-01/01 la 2027-01-01 (%s)" % d.get("ngay"), d.get("ngay") == "2027-01-01")
    check("ngay chi dinh 2026-12-31 doc dung file (%s)" % d, get(tyb, "2026-12-31").json().get("ly_do")
          == "2026-12-31.json")
    check("ngay chi dinh 2027-01-01 doc dung file", get(tyb, "2027-01-01").json().get("ly_do") == "2027-01-01.json")
    check("29/2 nam khong nhay -> 422", get(tyb, "2026-02-29").status_code == 422)

    # ================================================================ 3) thu muc ra_soat khong co quyen doc
    tp = os.path.join(t, "quyen")
    dp = os.path.join(tp, "ra_soat")
    ghi(dp, "2026-10-01.json", {"ket_qua": "DAT"})
    os.chmod(dp, 0)
    try:
        r = get(tp)
        if os.geteuid() != 0:
            check("thu muc khong quyen doc -> co false, khong 500 (%s)" % r.text[:150], r.status_code == 200
                  and r.json()["co"] is False and dp not in r.text)
    finally:
        os.chmod(dp, 0o700)

    # ================================================================ 4) so am / kieu la trong phieu va dem
    tn = os.path.join(t, "am")
    dn = os.path.join(tn, "ra_soat")
    ghi(dn, "2026-10-01.json", {"ket_qua": "DAT", "phieu": {"up": -1, "down": 5},
                                "dem": {"down": -3, "loi": 2, "rong": "-1"}})
    d = get(tn).json()
    check("phieu co so am -> null het (khong chi mot ve) (%s)" % d.get("phieu"), d.get("phieu") is None, d)
    dem = {x["nhom"]: x["so_cau"] for x in d["dem"]}
    check("dem am -> null, dem duong giu, dem chuoi -> null (%s)" % dem,
          dem["down"] is None and dem["loi"] == 2 and dem["rong"] is None, dem)

    # ================================================================ 5) _che_cat: email RFC (nhan <=63) khong
    # bao gio lot ten dang nhap du cua so n nho (ket_qua/tu/den = 40) hay lon (ly_do/canh_bao = 300) — nhan dai toi
    # da DNS (63 ky tu) phai van duoc nhan dien o moi do dai cua so dang dung trong admin_api.
    local = "nguyen.van.an"
    nhan_toi_da = "x" * 63  # gioi han mot nhan DNS
    van_ban = "lh " + local + "@" + nhan_toi_da + ".dongjin.vn, cam on"
    for cua_so in (40, 120, 200, 300):
        ra = rs._che_cat(van_ban, cua_so)
        check("n=%d: email nhan DNS toi da khong lot ten dang nhap (%r)" % (cua_so, ra), local not in ra, ra)
        check("n=%d: email van duoc nhan dien thanh [email]" % cua_so, "[email]" in ra, ra)

    # qua endpoint thuc (truong ly_do, n=300 trong admin_api)
    te = os.path.join(t, "email")
    de = os.path.join(te, "ra_soat")
    ghi(de, "2026-10-01.json", {"ket_qua": "DAT", "ly_do": van_ban})
    d = get(te).json()
    check("qua endpoint: ly_do khong lo ten dang nhap (%s)" % d.get("ly_do"), local not in (d.get("ly_do") or ""),
          d.get("ly_do"))
finally:
    for k, v in _env_cu.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    import shutil
    shutil.rmtree(t, ignore_errors=True)

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
