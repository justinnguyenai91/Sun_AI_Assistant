# -*- coding: utf-8 -*-
"""B56d — khoi "Rà soát sáng" tren /admin/usage: GET /admin/api/ra-soat?ngay=YYYY-MM-DD.

Doc <JOB_DEM_DIR>/ra_soat/<ngay>.json do job ra_soat ghi; tra DANH SACH TRANG truong (khong user_id / user_name /
session_id / phien / request_id / tra_loi), moi chuoi qua ra_soat.che() roi cat. Ten file fullmatch ngay, chi file
thuong (khong theo symlink, khong mo FIFO / thu muc), tran kich thuoc. Loi -> {"co": false, "ly_do"}, khong 500;
ngay sai -> 422. Can admin key nhu job-status (thieu ADMIN_API_KEY -> 503, sai / thieu key -> 403).
Kem: ra_soat.run ghi rep["phieu"] dem SAU tach_eval (cau eval khong keo 👍/👎); trang HTML chi textContent.

TestClient tren FastAPI nho chi gan admin_api.router. Chi thu muc mkdtemp (xoa bang bien do). Khong Docker, khong
MES, khong Groq. Chay: python tests/test_b56d.py (tu thu muc Backend).
"""
import datetime as dt
import inspect
import io
import json
import os
import re
import shutil
import sys
import tempfile
import threading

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


KEY = "khoa-thu-b56d"
app = FastAPI()
app.include_router(admin_api.router)
client = TestClient(app, raise_server_exceptions=False)
H = {"X-Admin-Key": KEY}

_env_cu = {k: os.environ.get(k) for k in ("ADMIN_API_KEY", "JOB_DEM_DIR")}
t = tempfile.mkdtemp(prefix="sun_b56d_")

# Quet doc lap voi ra_soat.EMAIL_RX / PHONE_RX: dot bien lam hong regex cua job thi test van bat
EMAIL_QUET = re.compile(r"[\w.+-]+(?:@|%40)[\w-]+\.[\w.-]+")
SDT_QUET = re.compile(r"(?:\+?84|\b0)[0-9][0-9 .\-]{7,12}[0-9]")
U1 = "an.nguyen@dongjin.vn"
TEN = "Nguyễn Văn An"
SDT = "0912 345 678"


def get(d, ngay=None, headers=H):
    os.environ["JOB_DEM_DIR"] = d
    url = "/admin/api/ra-soat" + ("?ngay=" + ngay if ngay is not None else "")
    return client.get(url, headers=headers)


def ghi(d, ten, obj=None, raw=None):
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, ten), "w", encoding="utf-8") as f:
        f.write(raw if raw is not None else json.dumps(obj, ensure_ascii=False))


def khong_lo(name, text):
    check(name + ": khong email", not EMAIL_QUET.search(text), EMAIL_QUET.findall(text)[:3])
    check(name + ": khong SDT", not SDT_QUET.search(text), SDT_QUET.findall(text)[:3])
    for bad in ("user_id", "user_name", "session_id", "phiên #", "request_id", "tra_loi", TEN, '"cau"'):
        check(name + ": khong co %r" % bad, bad not in text)


try:
    # ======================================================================== quyen + kieu ham
    os.environ.pop("ADMIN_API_KEY", None)
    check("thieu ADMIN_API_KEY -> 503", get(t).status_code == 503)
    os.environ["ADMIN_API_KEY"] = KEY
    check("thieu key -> 403", get(t, headers={}).status_code == 403)
    check("sai key -> 403", get(t, headers={"X-Admin-Key": "sai"}).status_code == 403)
    check("Bearer dung key -> 200", get(t, headers={"Authorization": "Bearer " + KEY}).status_code == 200)
    check("thieu key + ngay sai -> 403 (quyen truoc)", get(t, "2026-13-40", headers={}).status_code == 403)
    check("endpoint la def (khong async)", not inspect.iscoroutinefunction(admin_api.ra_soat_sang))

    # ======================================================================== khong co bao cao
    r = get(os.path.join(t, "khong_co"))
    check("khong thu muc -> 200 co false (%s)" % r.text, r.status_code == 200 and r.json()["co"] is False
          and "chưa có" in r.json()["ly_do"])
    rong = os.path.join(t, "rong")
    os.makedirs(os.path.join(rong, "ra_soat"))
    r = get(rong)
    check("thu muc rong -> co false", r.status_code == 200 and r.json()["co"] is False)
    la_file = os.path.join(t, "la_file")
    os.makedirs(la_file)
    open(os.path.join(la_file, "ra_soat"), "w").close()
    r = get(la_file)
    check("ra_soat la file -> co false, khong 500 (%s)" % r.status_code, r.status_code == 200 and not r.json()["co"])
    r = get(rong, "2026-10-04")
    check("ngay chua co file -> co false + ngay", r.status_code == 200 and r.json() == {
        "co": False, "ngay": "2026-10-04", "ly_do": "chưa có báo cáo rà soát cho ngày này"}, r.text)

    # ======================================================================== ngay sai -> 422
    for bad in ("2026-13-40", "2026-02-30", "../x", "..%2Fx", "2026-10-04.json", "20261004", "2026-10-4",
                "２０２６-10-04", "2026-10-04%00", "2026-W40-1", "x" * 300):
        r = get(rong, bad)
        check("ngay sai %r -> 422 (%s)" % (bad[:20], r.status_code), r.status_code == 422)
    check("ngay rong = moi nhat (khong 422)", get(rong, "").status_code == 200)

    # ======================================================================== JSON that tu ra_soat.run
    jd = os.path.join(t, "job_dem")
    out = os.path.join(jd, "ra_soat")
    NOW = dt.datetime(2026, 10, 3, 18, 30)
    H1 = dt.timedelta(hours=1)
    _id = [0]

    def row(tg, q, sess="s1", user=U1, **kw):
        _id[0] += 1
        r = {"id": _id[0], "created_at": tg, "request_id": "req%d" % _id[0], "session_id": sess, "user_id": user,
             "user_name": TEN, "factory_code": "FAC01", "channel": "web", "question": q, "answer_kind": "data",
             "entity": "production", "result_rows": 3, "status_code": 200, "error_code": None, "latency_ms": 1200,
             "tra_loi": "Sản lượng là 12 cái", "vote": None, "ly_do": None}
        r.update(kw)
        return r

    rows = [
        row(NOW - 5 * H1, "sản lượng của %s gọi %s" % (U1, SDT), vote="down", sess="sA"),
        row(NOW - 4 * H1, "sản lượng chuyền 3 của %s" % TEN, vote="down", sess="sB", status_code=500),
        row(NOW - 3 * H1, "lương tháng này", answer_kind="abstain", sess="sC"),
        row(NOW - 2 * H1, "tồn kho kho A", answer_kind="empty", latency_ms=16000, sess="sD", vote="up"),
        row(NOW - 2 * H1, "OEE hôm qua", sess="sE", vote="up"),
        # eval: vote up / down KHONG duoc vao phieu
        row(NOW - 2 * H1, "eval 1", user="eval@dongjin.vn", sess="E", vote="up"),
        row(NOW - 2 * H1, "eval 2", user="EVAL@dongjin.vn ", sess="E", vote="down"),
        # ngoai cua so (doc them toi het_han) -> khong dem phieu o lan nay
        row(NOW - dt.timedelta(minutes=10), "câu sau mốc", sess="sF", vote="up"),
    ]
    ma_theo_cau = {"sản lượng": "y_dinh_sai", "lương": "ngoai_pham_vi", "tồn kho": "thieu_du_lieu"}

    def llm(payload):
        cau = json.loads(payload["messages"][1]["content"])["cau_hoi"]
        ma = next((m for k, m in ma_theo_cau.items() if cau.startswith(k)), "loi_ma")
        return {"choices": [{"message": {"content": json.dumps({"nguyen_nhan": ma, "giai_thich": "do %s" % U1})}}]}

    goc = rs.doc_du_lieu
    rs.doc_du_lieu = lambda dsn, tu, den: ([dict(x) for x in rows], [])
    try:
        rc = rs.run(out, toi_da=10, dsn="x", llm=llm, now=NOW, out=lambda s: None)
    finally:
        rs.doc_du_lieu = goc
    check("ra_soat.run ma 0", rc == 0, rc)
    ngay = "2026-10-04"
    rep = json.load(open(os.path.join(out, ngay + ".json"), encoding="utf-8"))
    check("rep.phieu dem sau tach_eval, trong cua so (%s)" % rep.get("phieu"),
          rep.get("phieu") == {"up": 2, "down": 2})
    md = open(os.path.join(out, ngay + ".md"), encoding="utf-8").read()
    check("md co dong phieu", "Phiếu: 👍 2 · 👎 2" in md)

    r = get(jd)
    d = r.json()
    check("moi nhat -> 200 co true (%s)" % r.text[:200], r.status_code == 200 and d.get("co") is True)
    check("ngay = ten file", d.get("ngay") == ngay)
    check("ket_qua / che_do", d.get("ket_qua") == "DAT" and d.get("che_do") == "llm")
    check("tong cau / loai eval (%s %s)" % (d.get("tong_cau"), d.get("loai_eval")),
          d.get("tong_cau") == 5 and d.get("loai_eval") == 2)
    dem = {x["nhom"]: x["so_cau"] for x in d.get("dem", [])}
    check("dem du 7 nhom theo thu tu NHOM", [x["nhom"] for x in d.get("dem", [])] == list(rs.NHOM))
    check("dem dung (%s)" % dem, dem["down"] == 2 and dem["loi"] == 1 and dem["ngoai_pham_vi"] == 1
          and dem["rong"] == 1 and dem["cham"] == 1)
    check("nhan nhom", d["dem"][0]["nhan"] == rs.NHAN["down"])
    check("phieu + ti le (%s)" % d.get("phieu"), d.get("phieu") == {"up": 2, "down": 2, "ti_le_down": 50.0})
    top = d.get("top_nguyen_nhan")
    check("top nguyen nhan (%s)" % top, top and top[0] == {"ma": "y_dinh_sai", "so_cau": 2}
          and {x["ma"] for x in top} == {"y_dinh_sai", "ngoai_pham_vi", "thieu_du_lieu"} and len(top) <= 5)
    # Hai cau "sản lượng" khong du giong de gom cum -> hai viec, moi viec 1 cau
    check("viec sinh (%s)" % d.get("viec"), len(d.get("viec", [])) == 2
          and all(v["nguyen_nhan"] == "y_dinh_sai" and v["so_cau"] == 1 and v["cau_mau"]
                  and v["tieu_de"] == rs.TIEU_DE["y_dinh_sai"] for v in d["viec"]))
    check("cau mau da che", d["viec"][0]["cau_mau"] == "sản lượng của [email] gọi [sđt]", d["viec"][0]["cau_mau"])
    check("cau cho chu SP (%s)" % d.get("hoi"), len(d.get("hoi", [])) == 1
          and d["hoi"][0]["nguyen_nhan"] == "thieu_du_lieu" and d["hoi"][0]["lua_chon"])
    check("so cau CAM", d.get("so_cau_cam") == 1)
    check("khong co truong ngoai danh sach trang", set(d) == {
        "co", "ngay", "ket_qua", "ly_do", "che_do", "tu", "den", "tong_cau", "loai_eval", "so_cau_dinh", "dem",
        "phieu", "top_nguyen_nhan", "pham_vi", "viec", "hoi", "so_cau_cam", "canh_bao"}, sorted(d))
    khong_lo("JSON that", r.text)
    check("ngay chi dinh = moi nhat", get(jd, ngay).json() == d)

    # ======================================================================== JSON la: chuoi tho co email / SDT / ten
    bad = os.path.join(t, "bad")
    dbad = os.path.join(bad, "ra_soat")
    BAN = "liên hệ %s hoặc %s / +84 912 345 678 <script>alert(1)</script>" % (U1, SDT)
    tho = {"ket_qua": "DAT " + U1, "ly_do": BAN, "che_do": "llm", "tu": "x", "den": "y",
           "tong_cau": 3, "loai_eval": True, "so_cau_dinh": -1,
           "dem": {"down": 1, "loi": "2", "x_la": 9},
           "phieu": {"up": 0, "down": 0},
           "canh_bao": [BAN, 5, None],
           "pham_vi": {"tu_lam": 1, "hoi": 1, "cam": 0, "chua_phan_loai": 0, "user_id": U1},
           "cau": [{"phien": "phiên #1", "request_id": "r1", "user_id": U1, "session_id": "sX", "user_name": TEN,
                    "cau_hoi": BAN, "tra_loi": BAN, "chan_doan": {"nguyen_nhan": "y_dinh_sai"}},
                   {"chan_doan": {"nguyen_nhan": "<b>ma la</b>"}}, "chuoi", None],
           "de_xuat": {"viec": [{"tieu_de": BAN, "nguyen_nhan": "y_dinh_sai", "so_cau": 1, "cau_hoi": BAN,
                                 "request_ids": ["r1"], "ca_eval": {"question": BAN}}] * 15,
                       "hoi": [{"nguyen_nhan": U1, "so_cau": "2", "cau_hoi": BAN, "lua_chon": BAN, "de_xuat": BAN}],
                       "cam": {"ngoai_pham_vi": {"so_cau": 4}, "x": "khong phai dict"}}}
    ghi(dbad, "2026-10-01.json", tho)
    r = get(bad)
    d = r.json()
    check("JSON la -> 200 co true (%s)" % r.text[:200], r.status_code == 200 and d.get("co") is True)
    khong_lo("JSON la", r.text)
    check("che email trong ket_qua (%s)" % d.get("ket_qua"), d.get("ket_qua") == "DAT [email]")
    check("so khong hop le -> null (bool, am, chuoi)", d["loai_eval"] is None and d["so_cau_dinh"] is None
          and {x["nhom"]: x["so_cau"] for x in d["dem"]}["loi"] is None)
    check("viec cat <= 10", len(d["viec"]) == 10)
    check("ma nguyen nhan la -> null", d["hoi"][0]["nguyen_nhan"] is None and d["hoi"][0]["so_cau"] is None)
    check("top bo ma la", d["top_nguyen_nhan"] == [{"ma": "y_dinh_sai", "so_cau": 1}])
    check("canh bao chi chuoi", len(d["canh_bao"]) == 1)
    check("pham_vi chi khoa biet", set(d["pham_vi"]) == {"tu_lam", "hoi", "cam", "chua_phan_loai"})
    check("phieu 0/0 -> ti le null", d["phieu"] == {"up": 0, "down": 0, "ti_le_down": None})
    check("so cau CAM bo muc khong phai dict", d["so_cau_cam"] == 4)
    check("<script> giu nguyen la chu (HTML dat bang textContent)", "<script>" in d["ly_do"])
    check("cat do dai", len(d["ly_do"]) <= 300 and all(len(v["cau_mau"]) <= 300 for v in d["viec"]))
    # NaN / Infinity: json.loads nhan; lot ra thi JSONResponse (allow_nan=False) 500
    ghi(dbad, "2026-10-03.json", raw='{"tong_cau": NaN, "loai_eval": 1e400, "so_cau_dinh": 10000000000000000000000,'
                                     ' "phieu": {"up": Infinity, "down": 1}, "dem": {"down": -Infinity},'
                                     ' "canh_bao": ["khoá gsk_abcdefgh1234567890 lộ", "\\u0000\\ud800 rac"]}')
    r = get(bad, "2026-10-03")
    check("NaN / Infinity -> null, khong 500 (%s)" % r.text[:200], r.status_code == 200 and r.json()["co"] is True
          and r.json()["tong_cau"] is None and r.json()["loai_eval"] is None and r.json()["phieu"] is None
          and r.json()["dem"][0]["so_cau"] is None)
    check("int rat lon giu nguyen (so that)", r.status_code == 200 and r.json()["so_cau_dinh"] == 10 ** 22)
    check("khoa gsk_ bi che", "gsk_" not in r.text and "[khoá]" in r.json()["canh_bao"][0])
    ghi(dbad, "2026-10-02.json", {"ly_do": "x" * 5000 + " " + U1})
    r = get(bad, "2026-10-02")
    check("chuoi dai: cat, khong lo (%d)" % len(r.json().get("ly_do") or ""), len(r.json()["ly_do"]) <= 300
          and "@" not in r.text)

    # ======================================================================== JSON cu / khong_llm / hong
    cu = os.path.join(t, "cu")
    dcu = os.path.join(cu, "ra_soat")
    ghi(dcu, "2026-10-01.json", {"ngay": "2026-10-01", "ket_qua": "DAT", "che_do": "khong_llm", "tong_cau": 4,
                                 "loai_eval": 0, "dem": {g: 0 for g in rs.NHOM}, "canh_bao": [], "so_cau_dinh": 0,
                                 "cau": []})
    d = get(cu).json()
    check("JSON cu thieu phieu / de_xuat -> phieu null, khong 500 (%s)" % d, d.get("co") is True
          and d["phieu"] is None and d["viec"] == [] and d["hoi"] == [] and d["so_cau_cam"] is None
          and d["top_nguyen_nhan"] == [] and d["pham_vi"] is None and d["che_do"] == "khong_llm")
    ghi(dcu, "2026-10-02.json", {"phieu": {"up": "1", "down": None}})
    check("phieu kieu la -> null", get(cu, "2026-10-02").json()["phieu"] is None)
    for ten, raw, ly in (("2026-10-03.json", "", "hỏng"), ("2026-10-04.json", "{khong phai json", "hỏng"),
                         ("2026-10-05.json", "[1, 2]", "hỏng"), ("2026-10-06.json", "\xff\xfe rac", "hỏng"),
                         ("2026-10-07.json", "null", "hỏng")):
        ghi(dcu, ten, raw=raw)
        r = get(cu, ten[:-5])
        check("%s hong -> co false (%s)" % (ten, r.text[:120]), r.status_code == 200 and r.json()["co"] is False
              and ly in r.json()["ly_do"])
    with open(os.path.join(dcu, "2026-10-08.json"), "wb") as f:
        f.write(b"\xff\xfe\x00rac")
    r = get(cu, "2026-10-08")
    check("byte khong UTF-8 -> co false", r.status_code == 200 and r.json()["co"] is False)
    # HONG (doc DB loi): job ghi phieu null
    rs.doc_du_lieu = lambda dsn, tu, den: (_ for _ in ()).throw(RuntimeError("db"))
    try:
        hong = os.path.join(t, "hong", "ra_soat")
        rs.run(hong, khong_llm=True, dsn="x", now=NOW, out=lambda s: None)
    finally:
        rs.doc_du_lieu = goc
    d = get(os.path.join(t, "hong")).json()
    check("bao cao HONG -> phieu null, ket_qua HONG (%s)" % d, d.get("co") is True and d["phieu"] is None
          and d["ket_qua"] == "HONG")
    check("md HONG phieu —", "Phiếu: 👍 — · 👎 —" in open(os.path.join(hong, "2026-10-04.md"), encoding="utf-8").read())

    # ======================================================================== ten file / loai file
    lf = os.path.join(t, "loai_file")
    dl = os.path.join(lf, "ra_soat")
    ghi(dl, "2026-10-01.json", {"ket_qua": "DAT", "tong_cau": 1})
    ghi(dl, "2026-13-40.json", {"ket_qua": "SAI_NGAY"})
    ghi(dl, "20261009.json", {"ket_qua": "SAI_TEN"})
    ghi(dl, "2026-10-09.json.bak", {"ket_qua": "SAI_DUOI"})
    ghi(dl, "zz.json", {"ket_qua": "SAI_TEN2"})
    os.makedirs(os.path.join(dl, "2026-10-10.json"))
    os.mkfifo(os.path.join(dl, "2026-10-11.json"))
    ngoai = os.path.join(t, "ngoai.json")
    ghi(t, "ngoai.json", {"ket_qua": "NGOAI", "ly_do": "doc qua symlink"})
    os.symlink(ngoai, os.path.join(dl, "2026-10-12.json"))
    os.symlink(os.path.join(dl, "2026-10-01.json"), os.path.join(dl, "2026-10-13.json"))
    d = get(lf).json()
    check("moi nhat bo ten la / thu muc / FIFO / symlink (%s)" % d, d.get("co") is True and d["ngay"] == "2026-10-01"
          and d["ket_qua"] == "DAT")
    for ng, mo_ta in (("2026-10-10", "thu muc"), ("2026-10-12", "symlink ra ngoai"), ("2026-10-13", "symlink trong")):
        r = get(lf, ng)
        check("%s -> co false 'không phải file thường' (%s)" % (mo_ta, r.text[:150]), r.status_code == 200
              and r.json()["co"] is False and r.json()["ly_do"] == "báo cáo không phải file thường"
              and "NGOAI" not in r.text)
    kq = {}

    def goi_fifo():
        kq["r"] = get(lf, "2026-10-11")

    th = threading.Thread(target=goi_fifo, daemon=True)
    th.start()
    th.join(5)
    check("FIFO khong treo (<= 5 s)", not th.is_alive())
    if "r" in kq:
        check("FIFO -> co false 'không phải file thường' (%s)" % kq["r"].text[:150], kq["r"].status_code == 200
              and kq["r"].json()["ly_do"] == "báo cáo không phải file thường")
    if th.is_alive():
        # Mo dau ghi de giai phong luong dang cho (neu dot bien bo O_NONBLOCK)
        fd = os.open(os.path.join(dl, "2026-10-11.json"), os.O_WRONLY | os.O_NONBLOCK)
        os.close(fd)
    big = os.path.join(t, "lon")
    dbig = os.path.join(big, "ra_soat")
    os.makedirs(dbig)
    with open(os.path.join(dbig, "2026-10-01.json"), "wb") as f:
        f.truncate(admin_api._RS_MAX_BYTES + 1)
    r = get(big)
    check("file > tran -> co false 'quá lớn' (%s)" % r.text[:120], r.status_code == 200 and r.json()["co"] is False
          and "quá lớn" in r.json()["ly_do"])
    khong_quyen = os.path.join(t, "kq")
    ghi(os.path.join(khong_quyen, "ra_soat"), "2026-10-01.json", {"ket_qua": "DAT"})
    os.chmod(os.path.join(khong_quyen, "ra_soat", "2026-10-01.json"), 0)
    try:
        r = get(khong_quyen)
        if os.geteuid() != 0:
            check("khong quyen doc -> co false, khong 500 (%s)" % r.text[:120], r.status_code == 200
                  and r.json()["co"] is False and t not in r.text)
    finally:
        os.chmod(os.path.join(khong_quyen, "ra_soat", "2026-10-01.json"), 0o600)

    # ======================================================================== HTML + compose
    html = open(os.path.join(BACKEND, "app", "static", "usage_report.html"), encoding="utf-8").read()
    m = re.search(r"async function loadRaSoat\(\)(.*?)\n  \$\(\"rsLoad\"\)", html, re.S)
    check("HTML co loadRaSoat", m is not None)
    if m:
        fn = m.group(1) + html[html.index("function el(tag"):html.index("async function loadRaSoat")]
        for cam in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "createContextualFragment"):
            check("loadRaSoat khong dung %s" % cam, cam not in fn)
        check("loadRaSoat goi /admin/api/ra-soat", "/admin/api/ra-soat" in fn)
        check("phan hoi cu khong de len lan bam moi", "if (lan !== rsLan) return;" in fn)
        check("phieu null -> '—'", 'ph ? `${fmt(ph.up)} / ${fmt(ph.down)}` : "—"' in fn)
    check("HTML co khoi Rà soát sáng", 'id="rsBody"' in html and "Rà soát sáng" in html)
    check("loadRaSoat goi khi luu key va luc mo trang",
          html.count("loadJob(); loadUsers(); loadAll(); loadRaSoat();") == 2)
    comp = open(os.path.join(BACKEND, "..", "docker-compose.yml"), encoding="utf-8").read()
    check("compose mount CA THU MUC job_dem (gom ra_soat/) chi doc",
          re.search(r"^\s*- \$\{SUN_JOB_DEM_DIR:-\./_data/job_dem\}:/job_dem:ro\s*$", comp, re.M) is not None
          and "JOB_DEM_DIR=/job_dem" in comp)
    check("thu muc ra mac dinh cua job = <job_dem>/ra_soat",
          rs.DEFAULT_OUT_DIR == "/home/sun_agent/sun/_data/job_dem/ra_soat")
finally:
    for k, v in _env_cu.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    shutil.rmtree(t)

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
